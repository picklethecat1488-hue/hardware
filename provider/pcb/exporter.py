"""Manufacturing artifacts, BOM, Pick-and-Place, and vector schematic exporter for PCBs."""

import csv
import io
import json
import math
import os
import re
import shutil
import subprocess
import uuid
import zipfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Any
from xml.sax.saxutils import escape as xml_escape

import jinja2
from build123d import Box, BuildPart, Compound, Part, Solid, export_step
from model.pcb import BoardType, CapacitiveElectrodeModel, PCBConfig, PCBDesignRulesModel, StackupModel
from model.wiring import Wiring, FootprintModel, NetModel
from provider.pcb.capacitive import CapacitiveSensingGenerator
from provider.pcb.footprint import is_footprint_bottom, transform_footprint_pin
from provider.pcb.silkscreen import find_empty_space_for_label


SCH_PIN_LEN_MM: float = 5.08
SCH_PIN_SPACING_MM: float = 5.08
SCH_BOX_MIN_HALF_H_MM: float = 10.16
SCH_BOX_MIN_HALF_W_MM: float = 15.24

# DFM thermal pad paste mask window-paning (~55% coverage prevents QFN/WSON reflow floating & voids)
EP_PASTE_MIN_SIDE_MM: float = 0.8
EP_PASTE_MIN_LONG_MM: float = 1.2
EP_PASTE_CELL_SCALE: float = 0.74
EP_PASTE_SPLIT_THRESHOLD_MM: float = 1.5
EP_PASTE_MIN_WEB_MM: float = 0.2

# Global SMT optical fiducials (1.0mm Cu / 2.0mm mask opening, rigid boards >= 50x50mm)
FIDUCIAL_MIN_BOARD_MM: float = 50.0
FIDUCIAL_PAD_MM: float = 1.0
FIDUCIAL_MASK_MM: float = 2.0
FIDUCIAL_EDGE_INSET_MM: float = 4.0
FIDUCIAL_CLEARANCE_MM: float = 2.0


def _compute_ep_paste_apertures(cx: float, cy: float, w: float, h: float) -> List[Dict[str, float]]:
    """Compute segmented stencil paste apertures (~55% coverage) for an exposed thermal pad."""
    nx = 2 if w >= EP_PASTE_SPLIT_THRESHOLD_MM else 1
    ny = 2 if h >= EP_PASTE_SPLIT_THRESHOLD_MM else 1
    cell_w = w / nx
    cell_h = h / ny
    aw = min(cell_w * EP_PASTE_CELL_SCALE, cell_w - EP_PASTE_MIN_WEB_MM)
    ah = min(cell_h * EP_PASTE_CELL_SCALE, cell_h - EP_PASTE_MIN_WEB_MM)
    if aw < 0.25 or ah < 0.25:
        return []
    apertures: List[Dict[str, float]] = []
    for ix in range(nx):
        for iy in range(ny):
            ax = cx + (ix - (nx - 1) / 2.0) * cell_w
            ay = cy + (iy - (ny - 1) / 2.0) * cell_h
            apertures.append({"x_mm": round(ax, 4), "y_mm": round(ay, 4), "w_mm": round(aw, 4), "h_mm": round(ah, 4)})
    return apertures


class PCBExporter:
    """Orchestrates generation of manufacturing packages, supplier BOM/CPL, schematics, and 3D STEP models."""

    def __init__(
        self,
        pcb_config: PCBConfig,
        wiring: Optional[Wiring] = None,
        subassembly: Optional[str] = None,
        design_rules: Optional[PCBDesignRulesModel] = None,
    ):
        """Initialize the exporter with PCB stackup configuration and netlist."""
        self.config = pcb_config
        self.wiring = wiring
        self.subassembly = subassembly or (
            pcb_config.shape_ref if getattr(pcb_config, "board_type", None) == BoardType.FLEX else None
        )
        self.is_flex = (
            (self.subassembly == "flex_tail")
            or (self.config.name == "flex_tail")
            or (getattr(self.config, "board_type", None) == BoardType.FLEX)
        )
        self.design_rules = design_rules or getattr(pcb_config, "design_rules", None) or PCBDesignRulesModel()
        self.jinja_env = jinja2.Environment(
            loader=jinja2.FileSystemLoader(str(Path(__file__).parent.parent / "templates")),
            trim_blocks=True,
            lstrip_blocks=True,
        )

    def export_kicad_pcb(self, output_file: str | Path, refill_zones: bool = True) -> Path:
        """Render and save KiCad 7/8 compatible .kicad_pcb file using Jinja2 template."""
        out_path = Path(output_file).resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)

        template = self.jinja_env.get_template("kicad_pcb.j2")
        w, l, _ = self.config.dimensions_mm
        half_w, half_l = w / 2.0, l / 2.0

        # Build net mapping
        nets = []
        net_name_to_idx = {"": 0}
        existing_net_names = set()
        if self.wiring:
            for idx, n in enumerate(self.wiring.nets, start=1):
                net_name_to_idx[n.name] = idx
                nets.append({"idx": idx, "name": n.name})
                existing_net_names.add(n.name)

        for sensor in getattr(self.config, "capacitive_sensors", []):
            for s_net in (sensor.tx_pin, sensor.rx_pin, "CAP_SHIELD"):
                if s_net and s_net not in existing_net_names:
                    idx = len(nets) + 1
                    net_name_to_idx[s_net] = idx
                    nets.append({"idx": idx, "name": s_net})
                    existing_net_names.add(s_net)

        # Process component footprints and pads (centered on drawing sheet)
        footprints_data = []
        fps_to_process = self.get_footprints_for_board()

        # Collect board perimeter and obstacle circles for silkscreen placement
        w_board, l_board, _ = self.config.dimensions_mm
        board_bounds = (-w_board / 2.0, -l_board / 2.0, w_board / 2.0, l_board / 2.0)
        circ_obstacles: List[Tuple[float, float, float]] = []
        for mh in getattr(self.config, "mounting_holes", []):
            circ_obstacles.append((mh.position_mm[0], mh.position_mm[1], mh.drill_diameter_mm / 2.0))
        for v in getattr(self.config, "vias", []):
            circ_obstacles.append((v.position_mm[0], v.position_mm[1], v.pad_diameter_mm / 2.0))
        for tp_obs in getattr(self.config, "test_points", []):
            circ_obstacles.append((tp_obs.position_mm[0], tp_obs.position_mm[1], tp_obs.pad_diameter_mm / 2.0))
        placed_component_label_boxes: List[Tuple[float, float, float, float]] = []
        for fp_obs in fps_to_process:
            rot_deg = fp_obs.rotation[2] if hasattr(fp_obs, "rotation") and len(fp_obs.rotation) >= 3 else 0.0
            obs_is_bottom = is_footprint_bottom(fp_obs)
            for p_obs in getattr(fp_obs, "pins", []):
                rx, ry = transform_footprint_pin(p_obs.position[0], p_obs.position[1], rot_deg, is_bottom=obs_is_bottom)
                pad_s = getattr(p_obs, "pad_size_mm", (0.5, 0.5))
                circ_obstacles.append((fp_obs.position[0] + rx, fp_obs.position[1] + ry, max(pad_s) / 2.0))

        for fp in fps_to_process:
            fp_is_bottom = is_footprint_bottom(fp)
            fp_layer = "B.Cu" if fp_is_bottom else "F.Cu"
            silk_layer = "B.SilkS" if fp_is_bottom else "F.SilkS"
            fab_layer = "B.Fab" if fp_is_bottom else "F.Fab"
            paste_layer = "B.Paste" if fp_is_bottom else "F.Paste"
            mask_layer = "B.Mask" if fp_is_bottom else "F.Mask"
            fp_pins = []
            for p in fp.pins:
                # Find net connected to this pin
                net_name = ""
                if self.wiring:
                    for net in self.wiring.nets:
                        for comp_name, pin_name in net.pins:
                            if comp_name == fp.name and pin_name == p.name:
                                net_name = net.name
                                break
                        if net_name:
                            break

                net_idx = net_name_to_idx.get(net_name, 0)
                pad_type = getattr(p, "pad_type", None)
                drill_dia = getattr(p, "drill_dia_mm", None)
                drill_size = getattr(p, "drill_size_mm", None)
                pad_size = getattr(p, "pad_size_mm", None)
                pad_shape = getattr(p, "pad_shape", None)

                # Default connectors to through-hole if not otherwise specified
                if fp.name.startswith("J") or "KEY-M" in fp.package.upper() or "FPC" in fp.package.upper():
                    pad_type = pad_type or "thru_hole"
                    drill_dia = drill_dia or 0.70
                    pad_shape = pad_shape or "circle"
                    pad_size = pad_size or (1.2, 1.2)
                else:
                    pkg_upper = fp.package.upper()
                    if "0402" in pkg_upper:
                        pad_type = pad_type or "smd"
                        pad_shape = pad_shape or "roundrect"
                        pad_size = pad_size or (0.60, 0.50)
                    elif "0603" in pkg_upper:
                        pad_type = pad_type or "smd"
                        pad_shape = pad_shape or "roundrect"
                        pad_size = pad_size or (0.80, 0.80)
                    elif "SOT-23" in pkg_upper or "SOT23" in pkg_upper:
                        pad_type = pad_type or "smd"
                        pad_shape = pad_shape or "roundrect"
                        pad_size = pad_size or (0.60, 1.00)
                    elif "QFN" in pkg_upper:
                        pad_type = pad_type or "smd"
                        pad_shape = pad_shape or "roundrect"
                        side = getattr(p, "side", None)
                        if side in ("top", "bottom"):
                            pad_size = pad_size or (0.25, 0.60)
                        else:
                            pad_size = pad_size or (0.60, 0.25)
                    elif "BGA" in pkg_upper:
                        pad_type = pad_type or "smd"
                        pad_shape = pad_shape or "circle"
                        pad_size = pad_size or (0.35, 0.35)
                    else:
                        pad_type = pad_type or "smd"
                        pad_shape = pad_shape or "circle"
                        pad_size = pad_size or (0.5, 0.5)

                pad_local_x = -p.position[0] if fp_is_bottom else p.position[0]
                is_ep_pad = (
                    pad_type == "smd"
                    and (p.name == "EP" or p.name.startswith("EP_"))
                    and min(pad_size) >= EP_PASTE_MIN_SIDE_MM
                    and max(pad_size) >= EP_PASTE_MIN_LONG_MM
                )
                paste_apertures = (
                    _compute_ep_paste_apertures(pad_local_x, p.position[1], pad_size[0], pad_size[1])
                    if is_ep_pad
                    else []
                )
                fp_pins.append(
                    {
                        "name": p.name,
                        "x_mm": round(pad_local_x, 4),
                        "y_mm": round(p.position[1], 4),
                        "pad_type": pad_type,
                        "pad_shape": pad_shape,
                        "pad_size_x": round(pad_size[0], 4),
                        "pad_size_y": round(pad_size[1], 4),
                        "drill_dia_mm": round(drill_dia, 4) if drill_dia else None,
                        "drill_size_x": round(drill_size[0], 4) if drill_size else None,
                        "drill_size_y": round(drill_size[1], 4) if drill_size else None,
                        "net_idx": net_idx,
                        "net_name": net_name,
                        "paste_apertures": paste_apertures,
                    }
                )

            dim_w = fp.dimensions[0] if fp.dimensions else 4.0
            dim_h = fp.dimensions[1] if fp.dimensions else 4.0
            w_half = round(dim_w / 2.0 + 0.4, 4)
            h_half = round(dim_h / 2.0 + 0.4, 4)
            rot_deg = fp.rotation[2] if hasattr(fp, "rotation") and len(fp.rotation) >= 3 else 0.0

            pad_max_x = w_half
            pad_max_y = h_half
            if hasattr(fp, "pins") and fp.pins:
                pad_xs = []
                pad_ys = []
                for p in fp.pins:
                    rx, ry = transform_footprint_pin(p.position[0], p.position[1], rot_deg, is_bottom=fp_is_bottom)
                    p_s = getattr(p, "pad_size_mm", (0.35, 1.2))
                    pad_xs.append(abs(rx) + max(p_s) / 2.0)
                    pad_ys.append(abs(ry) + max(p_s) / 2.0)
                pad_max_x = max(pad_max_x, max(pad_xs))
                pad_max_y = max(pad_max_y, max(pad_ys))
            val_y = round(pad_max_y + 1.2, 4)

            is_round = (
                getattr(fp, "shape", None) == "circle"
                or "PIEZO" in fp.package.upper()
                or "SPK" in fp.name.upper()
                or "SPEAKER" in fp.package.upper()
            )
            radius = round((fp.dimensions[0] / 2.0) if fp.dimensions else 6.0, 4)

            # Edge-aware direction preference to keep designators within board boundaries
            pref_dir = "north"
            if fp.position[0] > (w_board / 2.0 - 15.0):
                pref_dir = "west"
            elif fp.position[0] < (-w_board / 2.0 + 15.0):
                pref_dir = "east"
            elif fp.position[1] < (-l_board / 2.0 + 12.0):
                pref_dir = "south"
            elif fp.position[1] > (l_board / 2.0 - 12.0):
                pref_dir = "north"

            omitted_designators = set(getattr(self.config, "omitted_silkscreen_designators", []))
            # Find empty space for component reference label clear of all pins and courtyards
            ref_w = len(fp.name) * 0.7 + 0.4
            ref_h = 1.0 + 0.4
            ref_off_x, ref_off_y = find_empty_space_for_label(
                base_x=fp.position[0],
                base_y=fp.position[1],
                label_w=ref_w,
                label_h=ref_h,
                circular_obstacles=circ_obstacles,
                bounding_boxes=placed_component_label_boxes,
                board_bounds=board_bounds,
                clearance=0.30,
                preferred_direction=pref_dir,
                step_multiplier=1.0,
                min_dist_x=pad_max_x + 0.35,
                min_dist_y=pad_max_y + 0.35,
            )
            cand_ref_x = fp.position[0] + ref_off_x
            cand_ref_y = fp.position[1] + ref_off_y
            if self.is_flex or getattr(fp, "shape_ref", None) == "flex_tail":
                cand_ref_x = fp.position[0]
                cand_ref_y = fp.position[1]
                ref_off_x = 0.0
                ref_off_y = 0.0
            if fp.name not in omitted_designators:
                placed_component_label_boxes.append(
                    (
                        cand_ref_x - ref_w / 2.0,
                        cand_ref_y - ref_h / 2.0,
                        cand_ref_x + ref_w / 2.0,
                        cand_ref_y + ref_h / 2.0,
                    )
                )

            # Un-rotate world offset into footprint local coordinate frame for KiCad Y-down
            local_ref_x, local_ref_y = transform_footprint_pin(ref_off_x, ref_off_y, -rot_deg, is_bottom=False)

            tick_w = round(min(1.0, max(0.2, w_half * 0.4)), 4)
            tick_h = round(min(1.0, max(0.2, h_half * 0.4)), 4)
            local_pad_max_x = max(
                (abs(p.position[0]) + (p.pad_size_mm[0] / 2.0) for p in fp.pins),
                default=0.0,
            )
            local_pad_max_y = max(
                (abs(p.position[1]) + (p.pad_size_mm[1] / 2.0) for p in fp.pins),
                default=0.0,
            )
            silk_w = round(max(w_half, local_pad_max_x + 0.25), 4)
            silk_h = round(max(h_half, local_pad_max_y + 0.25), 4)
            alignment_lines = [
                {"x1": -silk_w, "y1": -silk_h, "x2": round(-silk_w + tick_w, 4), "y2": -silk_h},
                {"x1": -silk_w, "y1": -silk_h, "x2": -silk_w, "y2": round(-silk_h + tick_h, 4)},
                {"x1": silk_w, "y1": -silk_h, "x2": round(silk_w - tick_w, 4), "y2": -silk_h},
                {"x1": silk_w, "y1": -silk_h, "x2": silk_w, "y2": round(-silk_h + tick_h, 4)},
                {"x1": -silk_w, "y1": silk_h, "x2": round(-silk_w + tick_w, 4), "y2": silk_h},
                {"x1": -silk_w, "y1": silk_h, "x2": -silk_w, "y2": round(silk_h - tick_h, 4)},
                {"x1": silk_w, "y1": silk_h, "x2": round(silk_w - tick_w, 4), "y2": silk_h},
                {"x1": silk_w, "y1": silk_h, "x2": silk_w, "y2": round(silk_h - tick_h, 4)},
            ]
            pin1_sign = 1.0 if fp_is_bottom else -1.0
            pin1_dot = {
                "cx": round(pin1_sign * (silk_w + 0.5), 4),
                "cy": round(-silk_h - 0.5, 4),
                "ex": round(pin1_sign * (silk_w + 0.25), 4),
                "ey": round(-silk_h - 0.5, 4),
            }

            fp_x = round(self.config.sheet_center_x_mm + fp.position[0], 4)
            fp_y = round(self.config.sheet_center_y_mm + fp.position[1], 4)

            footprints_data.append(
                {
                    "name": fp.name,
                    "package": fp.package,
                    "value": fp.label.text if fp.label else fp.package,
                    "uuid": str(uuid.uuid4()),
                    "x_mm": fp_x,
                    "y_mm": fp_y,
                    "rotation": fp.rotation if hasattr(fp, "rotation") and fp.rotation else None,
                    "layer": fp_layer,
                    "silk_layer": silk_layer,
                    "fab_layer": fab_layer,
                    "paste_layer": paste_layer,
                    "mask_layer": mask_layer,
                    "ref_x": round(local_ref_x, 4),
                    "ref_y": round(local_ref_y, 4),
                    "cand_ref_x": round(cand_ref_x, 4),
                    "cand_ref_y": round(cand_ref_y, 4),
                    "val_y": val_y,
                    "is_round": is_round,
                    "radius": radius,
                    "alignment_lines": alignment_lines,
                    "pin1_dot": pin1_dot,
                    "pins": fp_pins,
                }
            )

        copper_inners = (
            [l for l in self.config.stackup.copper_layers[1:-1]]
            if self.config.stackup and hasattr(self.config.stackup, "copper_layers")
            else []
        )

        existing_silk_names = {st.text for st in self.config.silkscreen_texts}
        silkscreen_data = []
        for st in self.config.silkscreen_texts:
            silkscreen_data.append(
                {
                    "text": st.text,
                    "layer": st.layer,
                    "x_mm": round(self.config.sheet_center_x_mm + st.position[0], 4),
                    "y_mm": round(self.config.sheet_center_y_mm + st.position[1], 4),
                    "font_size": st.font_size,
                    "thickness": st.thickness,
                    "rotation": st.rotation,
                    "mirror": st.mirror or (st.layer == "B.SilkS"),
                }
            )

        omitted_designators = set(getattr(self.config, "omitted_silkscreen_designators", []))
        # Ensure all placed components have a visible silkscreen designator unless omitted
        for fp_data in footprints_data:
            fp_name = fp_data["name"]
            if fp_name in omitted_designators:
                continue
            if fp_name not in existing_silk_names and "cand_ref_x" in fp_data:
                silkscreen_data.append(
                    {
                        "text": fp_name,
                        "layer": fp_data["silk_layer"],
                        "x_mm": round(self.config.sheet_center_x_mm + fp_data["cand_ref_x"], 4),
                        "y_mm": round(self.config.sheet_center_y_mm + fp_data["cand_ref_y"], 4),
                        "font_size": 0.8,
                        "thickness": 0.12,
                        "rotation": 0.0,
                        "mirror": fp_data["silk_layer"] == "B.SilkS",
                    }
                )

        silkscreen_graphics_data = []
        for sg in getattr(self.config, "silkscreen_graphics", []):
            cx = round(self.config.sheet_center_x_mm + sg.position[0], 4)
            cy = round(self.config.sheet_center_y_mm + sg.position[1], 4)
            w, h = sg.dimensions
            x1 = round(cx - w / 2.0, 4)
            y1 = round(cy - h / 2.0, 4)
            x2 = round(cx + w / 2.0, 4)
            y2 = round(cy + h / 2.0, 4)
            pts_data = []
            if sg.points:
                pts_data = [
                    (
                        round(self.config.sheet_center_x_mm + pt[0], 4),
                        round(self.config.sheet_center_y_mm + pt[1], 4),
                    )
                    for pt in sg.points
                ]
                if sg.shape == "line" and len(pts_data) >= 2:
                    x1, y1 = pts_data[0]
                    x2, y2 = pts_data[1]
            silkscreen_graphics_data.append(
                {
                    "shape": sg.shape,
                    "layer": sg.layer,
                    "x1": x1,
                    "y1": y1,
                    "x2": x2,
                    "y2": y2,
                    "thickness": sg.thickness,
                    "fill": sg.fill,
                    "points": pts_data,
                }
            )

        mounting_holes_data = []
        if not self.is_flex:
            for mh in self.config.mounting_holes:
                net_name = mh.net or ""
                net_idx = net_name_to_idx.get(net_name, 0)
                pad_dia = mh.pad_diameter_mm or (mh.drill_diameter_mm + 1.2 if mh.plated else mh.drill_diameter_mm)
                mh_x = round(self.config.sheet_center_x_mm + mh.position_mm[0], 4)
                mh_y = round(self.config.sheet_center_y_mm + mh.position_mm[1], 4)
                mounting_holes_data.append(
                    {
                        "name": mh.name,
                        "x_mm": mh_x,
                        "y_mm": mh_y,
                        "drill_mm": round(mh.drill_diameter_mm, 4),
                        "pad_mm": round(pad_dia, 4),
                        "plated": mh.plated,
                        "net_idx": net_idx,
                        "net_name": net_name,
                    }
                )
                circ_obstacles.append((mh.position_mm[0], mh.position_mm[1], pad_dia / 2.0))

        # Global asymmetric SMT optical fiducials (1.0mm Cu / 2.0mm mask opening) for rigid boards >= 50x50mm
        fiducials_data = []
        if not self.is_flex and w_board >= FIDUCIAL_MIN_BOARD_MM and l_board >= FIDUCIAL_MIN_BOARD_MM:
            has_bottom_comps = any(fp_d["layer"] == "B.Cu" for fp_d in footprints_data)
            fid_layers = (
                [("", "F.Cu", "F.Mask"), ("B", "B.Cu", "B.Mask")] if has_bottom_comps else [("", "F.Cu", "F.Mask")]
            )
            # 3 asymmetric corners (TL, TR, BL), shifted inward if near a mounting hole or pad
            corners = [
                (-w_board / 2.0 + FIDUCIAL_EDGE_INSET_MM, -l_board / 2.0 + FIDUCIAL_EDGE_INSET_MM, 1.0, 1.0),
                (w_board / 2.0 - FIDUCIAL_EDGE_INSET_MM, -l_board / 2.0 + FIDUCIAL_EDGE_INSET_MM + 2.0, -1.0, 1.0),
                (-w_board / 2.0 + FIDUCIAL_EDGE_INSET_MM, l_board / 2.0 - FIDUCIAL_EDGE_INSET_MM, 1.0, -1.0),
            ]
            chosen_fids: List[Tuple[float, float]] = []
            for base_x, base_y, dx_s, dy_s in corners:
                fx, fy = base_x, base_y
                for step in range(8):
                    cx = base_x + dx_s * (step * 1.5)
                    cy = base_y + dy_s * (step * 1.0)
                    if all(math.hypot(cx - ox, cy - oy) >= r + FIDUCIAL_CLEARANCE_MM for ox, oy, r in circ_obstacles):
                        fx, fy = cx, cy
                        break
                chosen_fids.append((fx, fy))
            for prefix, cu_layer, mk_layer in fid_layers:
                for idx, (fx, fy) in enumerate(chosen_fids, start=1):
                    fiducials_data.append(
                        {
                            "name": f"{prefix}FID{idx}",
                            "layer": cu_layer,
                            "mask_layer": mk_layer,
                            "x_mm": round(self.config.sheet_center_x_mm + fx, 4),
                            "y_mm": round(self.config.sheet_center_y_mm + fy, 4),
                            "pad_mm": FIDUCIAL_PAD_MM,
                            "mask_mm": FIDUCIAL_MASK_MM,
                        }
                    )

        segments_data = []
        vias_data = []
        zones_data = []

        for tr in self.config.traces:
            net_idx = net_name_to_idx.get(tr.net, 0)
            segments_data.append(
                {
                    "x1": round(self.config.sheet_center_x_mm + tr.start_mm[0], 4),
                    "y1": round(self.config.sheet_center_y_mm + tr.start_mm[1], 4),
                    "x2": round(self.config.sheet_center_x_mm + tr.end_mm[0], 4),
                    "y2": round(self.config.sheet_center_y_mm + tr.end_mm[1], 4),
                    "width": tr.width_mm,
                    "layer": tr.layer,
                    "net_idx": net_idx,
                }
            )

        for v in self.config.vias:
            net_idx = net_name_to_idx.get(v.net, 0)
            l1, l2 = v.layer_start, v.layer_end
            if l1 == "B.Cu" and l2 == "F.Cu":
                l1, l2 = "F.Cu", "B.Cu"
            vias_data.append(
                {
                    "x": round(self.config.sheet_center_x_mm + v.position_mm[0], 4),
                    "y": round(self.config.sheet_center_y_mm + v.position_mm[1], 4),
                    "dia": round(v.pad_diameter_mm, 4),
                    "drill": round(v.drill_diameter_mm, 4),
                    "layer1": l1,
                    "layer2": l2,
                    "net_idx": net_idx,
                }
            )

        for z in self.config.copper_regions:
            net_idx = net_name_to_idx.get(z.net, 0)
            pts = [
                {
                    "x": round(self.config.sheet_center_x_mm + pt[0], 4),
                    "y": round(self.config.sheet_center_y_mm + pt[1], 4),
                }
                for pt in z.polygon_points_mm
            ]
            zones_data.append(
                {
                    "net_idx": net_idx,
                    "net_name": z.net,
                    "layer": z.layer,
                    "priority": z.priority,
                    "clearance_mm": z.clearance_mm,
                    "pts": pts,
                }
            )

        # Process capacitive sensors (scoped to this board's shape_ref)
        target_shape = getattr(self.config, "shape_ref", None)
        capacitive_sensors = [
            sensor
            for sensor in self.config.capacitive_sensors
            if getattr(sensor, "shape_ref", None) == target_shape
            or (self.is_flex and not getattr(sensor, "shape_ref", None))
        ]
        for idx, sensor in enumerate(capacitive_sensors):
            center = getattr(sensor, "center_mm", None)
            if center is None:
                default_centers = {
                    0: (0.0, -12.0),
                    1: (0.0, -0.5),
                    2: (0.0, 11.0),
                    3: (0.0, 20.5),
                }
                center = default_centers.get(idx, (0.0, 0.0))

            gen = CapacitiveSensingGenerator(sensor, center=center)
            geom = gen.generate()

            tx_net = getattr(sensor, "tx_pin", f"CAP_TX{idx}")
            rx_net = getattr(sensor, "rx_pin", f"CAP_RX{idx}")
            tx_net_idx = net_name_to_idx.get(tx_net, 0)
            rx_net_idx = net_name_to_idx.get(rx_net, 0)
            shield_net_idx = net_name_to_idx.get("CAP_SHIELD", net_name_to_idx.get("GND", 0))

            # Helper to emit polyline fingers/busbars as copper trace segments
            def _poly_to_segments(poly: List[Tuple[float, float]], net_idx: int) -> None:
                xs = [p[0] for p in poly]
                ys = [p[1] for p in poly]
                min_x, max_x = min(xs), max(xs)
                min_y, max_y = min(ys), max(ys)
                dx = max_x - min_x
                dy = max_y - min_y
                if dx >= dy:
                    # Horizontal finger
                    y_mid = (min_y + max_y) / 2.0
                    w = max(0.15, dy)
                    # Semicircular end caps extend by w/2 beyond track endpoints.
                    # Inset the free (unconnected) end by w/2 so copper does not violate gap_mm to opposing busbar.
                    tx_on_west = not getattr(sensor, "mirror_x", False)
                    if (net_idx == tx_net_idx) == tx_on_west:
                        seg_x1 = min_x
                        seg_x2 = max_x - w / 2.0
                    else:
                        seg_x1 = min_x + w / 2.0
                        seg_x2 = max_x
                    segments_data.append(
                        {
                            "x1": round(self.config.sheet_center_x_mm + seg_x1, 4),
                            "y1": round(self.config.sheet_center_y_mm + y_mid, 4),
                            "x2": round(self.config.sheet_center_x_mm + seg_x2, 4),
                            "y2": round(self.config.sheet_center_y_mm + y_mid, 4),
                            "width": round(w, 4),
                            "layer": "F.Cu",
                            "net_idx": net_idx,
                        }
                    )
                else:
                    # Vertical busbar
                    x_mid = (min_x + max_x) / 2.0
                    w = max(0.15, dx)
                    segments_data.append(
                        {
                            "x1": round(self.config.sheet_center_x_mm + x_mid, 4),
                            "y1": round(self.config.sheet_center_y_mm + min_y + w / 2.0, 4),
                            "x2": round(self.config.sheet_center_x_mm + x_mid, 4),
                            "y2": round(self.config.sheet_center_y_mm + max_y - w / 2.0, 4),
                            "width": round(w, 4),
                            "layer": "F.Cu",
                            "net_idx": net_idx,
                        }
                    )

            # TX comb fingers / self pad
            for poly in geom.tx_fingers:
                pts = [
                    {
                        "x": round(self.config.sheet_center_x_mm + pt[0], 4),
                        "y": round(self.config.sheet_center_y_mm + pt[1], 4),
                    }
                    for pt in poly
                ]
                active_net_idx = tx_net_idx if sensor.shape == "interdigital" else rx_net_idx
                active_net_name = tx_net if sensor.shape == "interdigital" else rx_net
                if sensor.shape == "interdigital":
                    _poly_to_segments(poly, active_net_idx)
                else:
                    # Emit solid touch pad as copper zone
                    zones_data.append(
                        {
                            "net_idx": active_net_idx,
                            "net_name": active_net_name,
                            "layer": "F.Cu",
                            "priority": 2,
                            "clearance_mm": 0.20,
                            "pts": pts,
                        }
                    )
                    # Fill self-cap touch pad with solid copper trace strips
                    pad_w, pad_l = sensor.area_mm
                    pad_cx, pad_cy = center
                    y_c = pad_cy - pad_l / 2.0 + 0.15
                    while y_c <= (pad_cy + pad_l / 2.0):
                        segments_data.append(
                            {
                                "x1": round(self.config.sheet_center_x_mm + pad_cx - pad_w / 2.0, 4),
                                "y1": round(self.config.sheet_center_y_mm + y_c, 4),
                                "x2": round(self.config.sheet_center_x_mm + pad_cx + pad_w / 2.0, 4),
                                "y2": round(self.config.sheet_center_y_mm + y_c, 4),
                                "width": 0.25,
                                "layer": "F.Cu",
                                "net_idx": active_net_idx,
                            }
                        )
                        y_c += 0.30

            # RX comb fingers (interdigital tracks)
            for poly in geom.rx_fingers:
                _poly_to_segments(poly, rx_net_idx)

            # Back layer 45-degree cross-hatch ground fill
            for hl in geom.hatch_lines:
                segments_data.append(
                    {
                        "x1": round(self.config.sheet_center_x_mm + hl.start[0], 4),
                        "y1": round(self.config.sheet_center_y_mm + hl.start[1], 4),
                        "x2": round(self.config.sheet_center_x_mm + hl.end[0], 4),
                        "y2": round(self.config.sheet_center_y_mm + hl.end[1], 4),
                        "width": hl.width_mm,
                        "layer": "B.Cu",
                        "net_idx": 0,
                    }
                )

        # Test Points (carrier board only)
        test_points_data = []
        if not self.is_flex:
            placed_label_boxes: List[Tuple[float, float, float, float]] = []
            for tp in self.config.test_points:
                net_idx = net_name_to_idx.get(tp.net, 0)
                silk_layer = "B.SilkS" if tp.layer == "B.Cu" else "F.SilkS"
                mask_layer = "B.Mask" if tp.layer == "B.Cu" else "F.Mask"
                preferred = "north" if tp.position_mm[1] >= 0 else "south"
                lbl_w = 0.8
                lbl_h = len(tp.name) * 0.5 + 0.6
                lbl_off_x, lbl_off_y = find_empty_space_for_label(
                    base_x=tp.position_mm[0],
                    base_y=tp.position_mm[1],
                    label_w=lbl_w,
                    label_h=lbl_h,
                    circular_obstacles=circ_obstacles,
                    bounding_boxes=placed_label_boxes,
                    board_bounds=board_bounds,
                    clearance=0.35,
                    preferred_direction=preferred,
                    step_multiplier=1.4,
                )
                cand_x = tp.position_mm[0] + lbl_off_x
                cand_y = tp.position_mm[1] + lbl_off_y
                placed_label_boxes.append(
                    (cand_x - lbl_w / 2.0, cand_y - lbl_h / 2.0, cand_x + lbl_w / 2.0, cand_y + lbl_h / 2.0)
                )
                test_points_data.append(
                    {
                        "name": tp.name,
                        "x_mm": round(self.config.sheet_center_x_mm + tp.position_mm[0], 4),
                        "y_mm": round(self.config.sheet_center_y_mm + tp.position_mm[1], 4),
                        "dia_mm": round(tp.pad_diameter_mm, 4),
                        "drill_mm": round(tp.drill_diameter_mm, 4),
                        "label_x": round(lbl_off_x, 4),
                        "label_y": round(lbl_off_y, 4),
                        "label_angle": 90,
                        "mirror": tp.layer == "B.Cu",
                        "layer": tp.layer,
                        "silk_layer": silk_layer,
                        "mask_layer": mask_layer,
                        "net_idx": net_idx,
                        "net_name": tp.net,
                    }
                )

        poly_segments = []
        if getattr(self.config, "outline_polygon", None):
            poly_pts = [
                (
                    round(self.config.sheet_center_x_mm + pt[0], 4),
                    round(self.config.sheet_center_y_mm + pt[1], 4),
                )
                for pt in self.config.outline_polygon
            ]
            for idx, p1 in enumerate(poly_pts):
                p2 = poly_pts[(idx + 1) % len(poly_pts)]
                poly_segments.append({"x1": p1[0], "y1": p1[1], "x2": p2[0], "y2": p2[1]})

        rendered = template.render(
            board=self.config,
            copper_inner_layers=copper_inners,
            nets=nets,
            footprints=footprints_data,
            silkscreen_texts=silkscreen_data,
            silkscreen_graphics=silkscreen_graphics_data,
            mounting_holes=mounting_holes_data,
            fiducials=fiducials_data,
            test_points=test_points_data,
            segments=segments_data,
            vias=vias_data,
            zones=zones_data,
            outline={
                "x1": round(self.config.sheet_center_x_mm - half_w, 4),
                "y1": round(self.config.sheet_center_y_mm - half_l, 4),
                "x2": round(self.config.sheet_center_x_mm + half_w, 4),
                "y2": round(self.config.sheet_center_y_mm + half_l, 4),
                "corner_radius": round(
                    getattr(self.config, "corner_radius", 0.0) or (6.0 if not self.is_flex else 0.0), 4
                ),
                "polygon_segments": poly_segments,
            },
        )

        with open(out_path, "w", encoding="utf-8") as f:
            f.write(rendered)

        # Emit accompanying .kicad_pro project configuration so headless KiCad DRC applies matching design rules
        pro_path = out_path.with_suffix(".kicad_pro")
        pro_data = self.design_rules.to_kicad_pro_dict(net_classes=getattr(self.config, "net_classes", None))
        with open(pro_path, "w", encoding="utf-8") as f:
            json.dump(pro_data, f, indent=2)

        # Automatically compute zone fill geometries and thermal reliefs so inner planes are never empty
        if refill_zones and getattr(self.config, "copper_regions", None):
            from provider.pcb.kicad_cli import KiCadCLI

            cli = KiCadCLI(design_rules=self.design_rules)
            if cli.is_available:
                cli.refill_zones(out_path)

        return out_path

    def export_kicad_sch(self, output_file: str | Path) -> Path:
        """Render and save KiCad 8 .kicad_sch schematic file using Jinja2 template."""
        out_path = Path(output_file).resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)

        template = self.jinja_env.get_template("kicad_sch.j2")
        lib_symbols_dict: Dict[str, Any] = {}

        def sort_footprints(fp: Any) -> tuple[int, str]:
            order = {"J1": 0, "U1": 1, "U2": 2, "J2": 3}
            return (order.get(fp.name, 99), fp.name)

        sorted_fps = sorted(self.get_footprints_for_board(), key=sort_footprints) if self.wiring else []

        for fp in sorted_fps:
            pkg = fp.package
            if pkg not in lib_symbols_dict:
                left_pins = [p for p in fp.pins if getattr(p, "side", None) == "left"]
                right_pins = [p for p in fp.pins if getattr(p, "side", None) == "right"]
                top_pins = [p for p in fp.pins if getattr(p, "side", None) == "top"]
                bottom_pins = [p for p in fp.pins if getattr(p, "side", None) == "bottom"]
                other_pins = [p for p in fp.pins if getattr(p, "side", None) not in ("left", "right", "top", "bottom")]
                for idx, p in enumerate(other_pins):
                    if idx % 2 == 0:
                        left_pins.append(p)
                    else:
                        right_pins.append(p)

                n_v = max(len(left_pins), len(right_pins), 1)
                n_h = max(len(top_pins), len(bottom_pins), 1)
                half_h = round(max(SCH_BOX_MIN_HALF_H_MM, (n_v + 1) * SCH_PIN_SPACING_MM / 2.0), 2)
                half_w = round(max(SCH_BOX_MIN_HALF_W_MM, (n_h + 1) * SCH_PIN_SPACING_MM / 2.0), 2)

                pins_meta = []
                start_y = (len(left_pins) - 1) * SCH_PIN_SPACING_MM / 2.0
                for i, p in enumerate(left_pins):
                    pins_meta.append(
                        {
                            "name": p.name,
                            "number": p.name,
                            "x": round(-half_w - SCH_PIN_LEN_MM, 2),
                            "y": round(start_y - i * SCH_PIN_SPACING_MM, 2),
                            "angle": 0,
                            "length": SCH_PIN_LEN_MM,
                            "side": "left",
                        }
                    )
                start_y = (len(right_pins) - 1) * SCH_PIN_SPACING_MM / 2.0
                for i, p in enumerate(right_pins):
                    pins_meta.append(
                        {
                            "name": p.name,
                            "number": p.name,
                            "x": round(half_w + SCH_PIN_LEN_MM, 2),
                            "y": round(start_y - i * SCH_PIN_SPACING_MM, 2),
                            "angle": 180,
                            "length": SCH_PIN_LEN_MM,
                            "side": "right",
                        }
                    )
                start_x = -(len(top_pins) - 1) * SCH_PIN_SPACING_MM / 2.0
                for i, p in enumerate(top_pins):
                    pins_meta.append(
                        {
                            "name": p.name,
                            "number": p.name,
                            "x": round(start_x + i * SCH_PIN_SPACING_MM, 2),
                            "y": round(-half_h - SCH_PIN_LEN_MM, 2),
                            "angle": 270,
                            "length": SCH_PIN_LEN_MM,
                            "side": "top",
                        }
                    )
                start_x = -(len(bottom_pins) - 1) * SCH_PIN_SPACING_MM / 2.0
                for i, p in enumerate(bottom_pins):
                    pins_meta.append(
                        {
                            "name": p.name,
                            "number": p.name,
                            "x": round(start_x + i * SCH_PIN_SPACING_MM, 2),
                            "y": round(half_h + SCH_PIN_LEN_MM, 2),
                            "angle": 90,
                            "length": SCH_PIN_LEN_MM,
                            "side": "bottom",
                        }
                    )

                prefix = "U" if pkg.startswith(("BGA", "QFN", "SOIC", "TSSOP")) else "J"
                lib_symbols_dict[pkg] = {
                    "package": pkg,
                    "prefix": prefix,
                    "half_w": half_w,
                    "half_h": half_h,
                    "pins": pins_meta,
                }

        net_map: Dict[tuple[str, str], str] = {}
        if self.wiring and getattr(self.wiring, "nets", None):
            for net in self.wiring.nets:
                for fp_pin in net.pins:
                    if len(fp_pin) == 2:
                        net_map[(fp_pin[0], fp_pin[1])] = net.name

        layout_slots = {
            "J1": (65.0, 65.0),
            "U1": (130.0, 105.0),
            "U2": (185.0, 65.0),
            "J2": (65.0, 145.0),
        }

        symbols_data = []
        labels_data = []

        for idx, fp in enumerate(sorted_fps):
            pkg = fp.package
            lib_sym = lib_symbols_dict[pkg]
            sym_x, sym_y = layout_slots.get(
                fp.name,
                (round(65.0 + (idx % 3) * 75.0, 2), round(65.0 + (idx // 3) * 75.0, 2)),
            )

            sym_pins = []
            for p_def in lib_sym["pins"]:
                sym_pins.append({"number": p_def["number"], "uuid": str(uuid.uuid4())})
                net_name = net_map.get((fp.name, p_def["number"]))
                if net_name:
                    side = p_def["side"]
                    pin_tip_x = round(sym_x + p_def["x"], 2)
                    pin_tip_y = round(sym_y + p_def["y"], 2)
                    match side:
                        case "left":
                            lbl_x = pin_tip_x - 1.0
                            lbl_y = pin_tip_y
                            angle = 0
                            justify = "right"
                        case "right":
                            lbl_x = pin_tip_x + 1.0
                            lbl_y = pin_tip_y
                            angle = 0
                            justify = "left"
                        case "top":
                            lbl_x = pin_tip_x
                            lbl_y = pin_tip_y - 1.0
                            angle = 90
                            justify = "right"
                        case "bottom" | _:
                            lbl_x = pin_tip_x
                            lbl_y = pin_tip_y + 1.0
                            angle = 90
                            justify = "left"

                    labels_data.append(
                        {
                            "text": net_name,
                            "x": lbl_x,
                            "y": lbl_y,
                            "angle": angle,
                            "justify": justify,
                            "uuid": str(uuid.uuid4()),
                        }
                    )

            symbols_data.append(
                {
                    "package": pkg,
                    "name": fp.name,
                    "value": getattr(fp, "value", None)
                    or getattr(fp, "mpn", None)
                    or (fp.label.text if fp.label else pkg),
                    "mpn": getattr(fp, "mpn", None) or "",
                    "uuid": str(uuid.uuid4()),
                    "x": sym_x,
                    "y": sym_y,
                    "half_w": lib_sym["half_w"],
                    "half_h": lib_sym["half_h"],
                    "pins": sym_pins,
                }
            )

        rendered = template.render(
            board=self.config,
            sch_uuid=str(uuid.uuid4()),
            lib_symbols=list(lib_symbols_dict.values()),
            symbols=symbols_data,
            wires=[],
            labels=labels_data,
        )

        with open(out_path, "w", encoding="utf-8") as f:
            f.write(rendered)

        return out_path

    def get_footprints_for_board(self) -> List[FootprintModel]:
        """Return the list of footprints belonging to this board target (filtering by shape_ref)."""
        fps = list(self.wiring.footprints) if self.wiring else []
        target_ref = getattr(self.config, "shape_ref", None)
        if target_ref:
            return [
                fp
                for fp in fps
                if getattr(fp, "shape_ref", None) == target_ref
                or (not getattr(fp, "shape_ref", None) and not self.is_flex)
            ]
        return fps

    def export_bom_csv(self, output_file: str | Path) -> Path:
        """Export Bill of Materials (BOM) in CSV format for component procurement and assembly."""
        out_path = Path(output_file).resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)

        fieldnames = [
            "Id",
            "Designator",
            "Package",
            "Quantity",
            "Designation",
            "MPN",
            "Supplier_PN",
        ]

        # Group components by package and MPN to aggregate quantities
        rows = []
        fps_to_process = [
            fp
            for fp in self.get_footprints_for_board()
            if not getattr(fp, "dnp", False) and not getattr(fp, "unconnected", False) and getattr(fp, "in_bom", True)
        ]
        if not fps_to_process:
            for idx, fp in enumerate(
                [
                    f
                    for f in self.get_footprints_for_board()
                    if not getattr(f, "unconnected", False) and getattr(f, "in_bom", True)
                ],
                start=1,
            ):
                rows.append(
                    {
                        "Id": idx,
                        "Designator": fp.name,
                        "Package": fp.package,
                        "Quantity": 0,
                        "Designation": getattr(fp, "value", None) or "Do Not Populate (DNP)",
                        "MPN": fp.mpn or "N/A",
                        "Supplier_PN": fp.supplier_pn or "DNP",
                    }
                )
        else:
            for idx, fp in enumerate(fps_to_process, start=1):
                rows.append(
                    {
                        "Id": idx,
                        "Designator": fp.name,
                        "Package": fp.package,
                        "Quantity": 1,
                        "Designation": getattr(fp, "value", None) or (fp.label.text if fp.label else fp.package),
                        "MPN": fp.mpn or f"GENERIC-{fp.package.upper()}",
                        "Supplier_PN": fp.supplier_pn or "N/A",
                    }
                )

        with open(out_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)

        return out_path

    @staticmethod
    def _infer_component_manufacturer(fp: Any) -> str:
        """Infer component manufacturer name from footprint properties, MPN prefix, or package."""
        if getattr(fp, "manufacturer", None):
            return str(fp.manufacturer)
        mpn = str(getattr(fp, "mpn", "") or "")
        pkg = str(getattr(fp, "package", "") or "")
        name = str(getattr(fp, "name", "") or "")

        if "Mating Tab" in mpn or "Male" in mpn or name == "J4":
            return "N/A (Bare Flex PCB)"

        mpn_upper = mpn.upper()
        if mpn_upper.startswith("MCX"):
            return "NXP Semiconductors"
        if mpn_upper.startswith("STM32"):
            return "STMicroelectronics"
        if mpn_upper.startswith("IQS"):
            return "Azoteq"
        if mpn_upper.startswith("MAX"):
            return "Analog Devices"
        if mpn_upper.startswith("PKM"):
            return "Murata"
        if mpn_upper.startswith(("CPT", "CUI")):
            return "CUI Devices"
        if mpn_upper.startswith("BSS"):
            return "onsemi"
        if mpn_upper.startswith("ECS"):
            return "ECS Inc"
        if mpn_upper.startswith(("NINA", "U-BLOX")):
            return "u-blox"
        if mpn_upper.startswith("PTS"):
            return "C&K"
        if mpn_upper.startswith(("FH12", "FH34", "FH35", "HIROSE")):
            return "Hirose Electric"
        if mpn_upper.startswith("TYPE-C"):
            return "USB-IF / Standard"
        if mpn_upper.startswith("W25"):
            return "Winbond Electronics"
        if mpn_upper.startswith("FT232"):
            return "FTDI Chip"
        if mpn_upper.startswith(("BQ", "LP50", "TLV")):
            return "Texas Instruments"
        if mpn_upper.startswith("CLV"):
            return "Cree LED"
        if mpn_upper.startswith(("FTSH", "TSW", "SAM")):
            return "Samtec"
        if mpn_upper.startswith(("22-28", "MOLEX")):
            return "Molex"
        if mpn_upper.startswith(("B6B", "S2B", "SM04", "JST")):
            return "JST"
        if mpn_upper.startswith(("GRM", "MURATA")):
            return "Murata"
        if mpn_upper.startswith(("ERJ", "PANASONIC")):
            return "Panasonic"
        if mpn_upper.startswith(("AP2112", "DIODES")):
            return "Diodes Inc"
        if mpn_upper.startswith("PKCELL"):
            return "PKCELL"

        if name.startswith("R"):
            return "Panasonic"
        if name.startswith("C"):
            return "Murata"
        if name.startswith("D") and "LED" in pkg:
            return "Cree LED"
        if name.startswith("J"):
            return "Hirose Electric" if "FPC" in pkg else "JST"
        if name.startswith("U"):
            return "Generic IC"
        return "Generic"

    @staticmethod
    def _infer_component_type(fp: Any) -> str:
        """Infer mounting type ('SMD', 'thru-hole', or 'DNS') matching PCBWay BOM template schema."""
        if getattr(fp, "dnp", False):
            return "DNS"
        if getattr(fp, "thru_hole", False):
            return "thru-hole"
        pkg = str(getattr(fp, "package", "") or "")
        th_indicators = ("pin_header", "JST-PH", "TSW-", "thru-hole", "TH", "piezo_speaker")
        if any(ind in pkg for ind in th_indicators):
            return "thru-hole"
        return "SMD"

    def export_bom_excel(self, output_file: str | Path, title: Optional[str] = None) -> Path:
        """Export Bill of Materials (BOM) in Excel (.xlsx) format matching PCBWay's template schema."""
        out_path = Path(output_file).resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)

        if not title:
            title_prefix = f"{self.config.name} {self.subassembly or ''}".strip()
            title = f"{title_prefix} BOM  (Sample Bill of Materials)"

        fps_to_process = [
            fp
            for fp in self.get_footprints_for_board()
            if not getattr(fp, "unconnected", False) and getattr(fp, "in_bom", True)
        ]

        def natural_sort_key(s: str) -> list[Any]:
            return [int(text) if text.isdigit() else text.lower() for text in re.split(r"(\d+)", s)]

        # Group components by MPN, Package, Value, Type, Manufacturer, Supplier_PN, and DNP
        groups: dict[tuple, list[Any]] = {}
        for fp in fps_to_process:
            pkg = getattr(fp, "package", "") or ""
            val = getattr(fp, "value", None) or (fp.label.text if fp.label else pkg)
            mpn = getattr(fp, "mpn", None) or f"GENERIC-{pkg.upper()}"
            supp_pn = getattr(fp, "supplier_pn", None) or "N/A"
            comp_type = self._infer_component_type(fp)
            mfg = self._infer_component_manufacturer(fp)
            is_dnp = getattr(fp, "dnp", False)
            key = (mpn, pkg, val, comp_type, mfg, supp_pn, is_dnp)
            groups.setdefault(key, []).append(fp)

        # Sort groups by the first designator in natural sort order
        sorted_groups = sorted(
            groups.items(),
            key=lambda item: natural_sort_key(sorted((f.name for f in item[1]), key=natural_sort_key)[0]),
        )

        rows: list[dict[str, Any]] = []
        for idx, (key, grp_fps) in enumerate(sorted_groups, start=1):
            mpn, pkg, val, comp_type, mfg, supp_pn, is_dnp = key
            des_list = sorted((f.name for f in grp_fps), key=natural_sort_key)
            des_str = ", ".join(des_list)
            qty = len(des_list)

            notes_parts = []
            if is_dnp:
                if (
                    any(getattr(f, "name", "") == "J4" for f in grp_fps)
                    or "Male" in str(mpn)
                    or "Mating Tab" in str(mpn)
                ):
                    notes_parts.append(
                        "Male plug / contact fingers for J2 on carrier board; no component to populate (bare flex PCB)"
                    )
                else:
                    notes_parts.append("Do Not Stuff (DNP)")
            if supp_pn and supp_pn != "N/A":
                notes_parts.append(f"Supplier PN: {supp_pn}")
            notes_str = "; ".join(notes_parts)

            rows.append(
                {
                    "item": idx,
                    "designator": des_str,
                    "qty": qty,
                    "manufacturer": mfg,
                    "mpn": mpn,
                    "description": val,
                    "package": pkg,
                    "type": comp_type,
                    "notes": notes_str,
                }
            )

        # Build OpenXML package
        shared_strings: list[str] = []
        string_to_id: dict[str, int] = {}

        def get_sst_id(text: str) -> int:
            if text not in string_to_id:
                string_to_id[text] = len(shared_strings)
                shared_strings.append(text)
            return string_to_id[text]

        title_id = get_sst_id(title)
        hdr_item = get_sst_id("Item #")
        hdr_des = get_sst_id("*Designator")
        hdr_qty = get_sst_id("*Qty")
        hdr_mfg = get_sst_id("Manufacturer")
        hdr_mpn = get_sst_id("*Mfg Part #")
        hdr_desc = get_sst_id("Description / Value")
        hdr_pkg = get_sst_id("*Package/Footprint")
        hdr_type = get_sst_id("Type")
        hdr_notes = get_sst_id("Your Instructions / Notes")

        # Sheet rows
        sheet_rows = [
            f'<row r="2"><c r="D2" s="2" t="s"><v>{title_id}</v></c></row>',
            '<row r="6" ht="28" customHeight="1">'
            f'<c r="A6" s="1" t="s"><v>{hdr_item}</v></c>'
            f'<c r="B6" s="1" t="s"><v>{hdr_des}</v></c>'
            f'<c r="C6" s="1" t="s"><v>{hdr_qty}</v></c>'
            f'<c r="D6" s="1" t="s"><v>{hdr_mfg}</v></c>'
            f'<c r="E6" s="1" t="s"><v>{hdr_mpn}</v></c>'
            f'<c r="F6" s="1" t="s"><v>{hdr_desc}</v></c>'
            f'<c r="G6" s="1" t="s"><v>{hdr_pkg}</v></c>'
            f'<c r="H6" s="1" t="s"><v>{hdr_type}</v></c>'
            f'<c r="I6" s="1" t="s"><v>{hdr_notes}</v></c>'
            "</row>",
        ]

        for r_idx, r in enumerate(rows, start=7):
            des_id = get_sst_id(r["designator"])
            mfg_id = get_sst_id(r["manufacturer"])
            mpn_id = get_sst_id(r["mpn"])
            desc_id = get_sst_id(r["description"])
            pkg_id = get_sst_id(r["package"])
            type_id = get_sst_id(r["type"])
            notes_cell = (
                f'<c r="I{r_idx}" s="3" t="s"><v>{get_sst_id(r["notes"])}</v></c>'
                if r["notes"]
                else f'<c r="I{r_idx}" s="3"/>'
            )

            row_xml = (
                f'<row r="{r_idx}">'
                f'<c r="A{r_idx}" s="4"><v>{r["item"]}</v></c>'
                f'<c r="B{r_idx}" s="3" t="s"><v>{des_id}</v></c>'
                f'<c r="C{r_idx}" s="4"><v>{r["qty"]}</v></c>'
                f'<c r="D{r_idx}" s="3" t="s"><v>{mfg_id}</v></c>'
                f'<c r="E{r_idx}" s="3" t="s"><v>{mpn_id}</v></c>'
                f'<c r="F{r_idx}" s="3" t="s"><v>{desc_id}</v></c>'
                f'<c r="G{r_idx}" s="3" t="s"><v>{pkg_id}</v></c>'
                f'<c r="H{r_idx}" s="4" t="s"><v>{type_id}</v></c>'
                f"{notes_cell}"
                f"</row>"
            )
            sheet_rows.append(row_xml)

        sheet_data = "".join(sheet_rows)
        sst_items = "".join(f"<si><t>{xml_escape(s)}</t></si>" for s in shared_strings)
        sst_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            f'count="{len(shared_strings)}" uniqueCount="{len(shared_strings)}">'
            f"{sst_items}</sst>"
        )

        sheet1_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">\n'
            "  <cols>\n"
            '    <col min="1" max="1" width="8" customWidth="1"/>\n'
            '    <col min="2" max="2" width="22" customWidth="1"/>\n'
            '    <col min="3" max="3" width="8" customWidth="1"/>\n'
            '    <col min="4" max="4" width="24" customWidth="1"/>\n'
            '    <col min="5" max="5" width="28" customWidth="1"/>\n'
            '    <col min="6" max="6" width="36" customWidth="1"/>\n'
            '    <col min="7" max="7" width="22" customWidth="1"/>\n'
            '    <col min="8" max="8" width="12" customWidth="1"/>\n'
            '    <col min="9" max="9" width="32" customWidth="1"/>\n'
            "  </cols>\n"
            "  <sheetData>\n"
            f"    {sheet_data}\n"
            "  </sheetData>\n"
            "</worksheet>"
        )

        content_types_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">\n'
            '  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>\n'
            '  <Default Extension="xml" ContentType="application/xml"/>\n'
            '  <Override PartName="/xl/workbook.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>\n'
            '  <Override PartName="/xl/worksheets/sheet1.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>\n'
            '  <Override PartName="/xl/sharedStrings.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>\n'
            '  <Override PartName="/xl/styles.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>\n'
            "</Types>"
        )

        rels_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
            '  <Relationship Id="rId1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
            'Target="xl/workbook.xml"/>\n'
            "</Relationships>"
        )

        wb_rels_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
            '  <Relationship Id="rId1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
            'Target="worksheets/sheet1.xml"/>\n'
            '  <Relationship Id="rId2" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" '
            'Target="sharedStrings.xml"/>\n'
            '  <Relationship Id="rId3" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
            'Target="styles.xml"/>\n'
            "</Relationships>"
        )

        workbook_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">\n'
            "  <sheets>\n"
            '    <sheet name="BOM" sheetId="1" r:id="rId1"/>\n'
            "  </sheets>\n"
            "</workbook>"
        )

        styles_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">\n'
            '  <fonts count="3">\n'
            '    <font><sz val="10"/><name val="Arial"/></font>\n'
            '    <font><b/><sz val="10"/><name val="Arial"/></font>\n'
            '    <font><b/><sz val="14"/><name val="Arial"/></font>\n'
            "  </fonts>\n"
            '  <fills count="3">\n'
            '    <fill><patternFill patternType="none"/></fill>\n'
            '    <fill><patternFill patternType="gray125"/></fill>\n'
            '    <fill><patternFill patternType="solid"><fgColor rgb="FFF2F2F2"/></patternFill></fill>\n'
            "  </fills>\n"
            '  <borders count="2">\n'
            "    <border><left/><right/><top/><bottom/><diagonal/></border>\n"
            "    <border>\n"
            '      <left style="thin"><color auto="1"/></left>\n'
            '      <right style="thin"><color auto="1"/></right>\n'
            '      <top style="thin"><color auto="1"/></top>\n'
            '      <bottom style="thin"><color auto="1"/></bottom>\n'
            "      <diagonal/>\n"
            "    </border>\n"
            "  </borders>\n"
            '  <cellStyleXfs count="1">\n'
            '    <xf numFmtId="0" fontId="0" fillId="0" borderId="0"/>\n'
            "  </cellStyleXfs>\n"
            '  <cellXfs count="5">\n'
            '    <xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"><alignment vertical="center"/></xf>\n'
            '    <xf numFmtId="0" fontId="1" fillId="2" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="center" wrapText="1"/></xf>\n'
            '    <xf numFmtId="0" fontId="2" fillId="0" borderId="0" xfId="0" applyFont="1" applyAlignment="1"><alignment horizontal="left" vertical="center"/></xf>\n'
            '    <xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1" applyAlignment="1"><alignment horizontal="left" vertical="center"/></xf>\n'
            '    <xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="center"/></xf>\n'
            "  </cellXfs>\n"
            "</styleSheet>"
        )

        with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("[Content_Types].xml", content_types_xml)
            z.writestr("_rels/.rels", rels_xml)
            z.writestr("xl/_rels/workbook.xml.rels", wb_rels_xml)
            z.writestr("xl/workbook.xml", workbook_xml)
            z.writestr("xl/styles.xml", styles_xml)
            z.writestr("xl/sharedStrings.xml", sst_xml)
            z.writestr("xl/worksheets/sheet1.xml", sheet1_xml)

        return out_path

    def export_pick_and_place_csv(self, output_file: str | Path) -> Path:
        """Export Centroid / Pick-and-Place (CPL) file for automated SMT assembly."""
        out_path = Path(output_file).resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)

        fieldnames = ["Designator", "Val", "Package", "Mid X", "Mid Y", "Rotation", "Layer"]
        rows = []
        fps_to_process = self.get_footprints_for_board()
        for fp in fps_to_process:
            mid_x = fp.position[0]
            mid_y = fp.position[1]
            rows.append(
                {
                    "Designator": fp.name,
                    "Val": fp.label.text if fp.label else fp.package,
                    "Package": fp.package,
                    "Mid X": f"{mid_x:.4f}mm",
                    "Mid Y": f"{mid_y:.4f}mm",
                    "Rotation": f"{fp.rotation[2]:.1f}",
                    "Layer": "Bottom" if getattr(fp, "layer", "F.Cu") == "B.Cu" or fp.position[2] < 0 else "Top",
                }
            )

        with open(out_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)

        return out_path

    def export_schematic_svg(self, output_file: str | Path) -> Path:
        """Generate a vector SVG schematic diagram showing components, pins, and net connections."""
        from provider.schematic_diagram import SchematicDiagram

        board_fps = self.get_footprints_for_board()
        board_wiring = self.wiring
        if self.wiring and hasattr(self.wiring, "filter_by_footprints"):
            filtered = self.wiring.filter_by_footprints(board_fps)
            if hasattr(filtered, "footprints") and isinstance(filtered.footprints, list):
                board_wiring = filtered
        diagram = SchematicDiagram(board_wiring, pcb_config=self.config)
        return diagram.render_svg(output_file)

    def export_schematic_pdf(self, output_file: str | Path) -> Path:
        """Generate a multi-page PDF schematic showing title page, TOC, and schematic sheets."""
        from provider.schematic_diagram import SchematicDiagram

        board_fps = self.get_footprints_for_board()
        board_wiring = self.wiring
        if self.wiring and hasattr(self.wiring, "filter_by_footprints"):
            filtered = self.wiring.filter_by_footprints(board_fps)
            if hasattr(filtered, "footprints") and isinstance(filtered.footprints, list):
                board_wiring = filtered
        diagram = SchematicDiagram(board_wiring, pcb_config=self.config)
        return diagram.render_pdf(output_file)

    def export_capacitive_config_json(self, output_file: str | Path) -> Path:
        """Export firmware-ready capacitive electrode channel, threshold, and geometry configuration."""
        out_path = Path(output_file).resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)

        channels = []
        for idx, sensor in enumerate(self.config.capacitive_sensors):
            ch_id = sensor.channel_id if sensor.channel_id is not None else idx
            channels.append(
                {
                    "channel_id": ch_id,
                    "name": sensor.name,
                    "electrode_type": sensor.electrode_type,
                    "shape": sensor.shape,
                    "dimensions_mm": list(sensor.area_mm),
                    "pitch_mm": sensor.pitch_mm,
                    "gap_mm": sensor.gap_mm,
                    "drive_shield": sensor.drive_shield,
                    "hatch_ground_pour": sensor.hatch_ground_pour,
                    "hatch_pitch_mm": sensor.hatch_pitch_mm,
                    "hatch_line_width_mm": sensor.hatch_line_width_mm,
                    "tx_pin": sensor.tx_pin or f"TX_{ch_id}",
                    "rx_pin": sensor.rx_pin or f"RX_{ch_id}",
                    "threshold_raw": sensor.threshold_raw if sensor.threshold_raw is not None else 2500,
                    "shape_ref": getattr(sensor, "shape_ref", None),
                }
            )

        data = {
            "board": self.config.name,
            "board_type": self.config.board_type,
            "channel_count": len(channels),
            "channels": channels,
        }

        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)

        return out_path

    def export_board(self, output_dir: str | Path, pcb_filename: Optional[str] = None) -> Dict[str, Path]:
        """Export native KiCad board file and compile manufacturing Gerbers + drill via kicad-cli."""
        out_dir = Path(output_dir).resolve()
        out_dir.mkdir(parents=True, exist_ok=True)

        # 1. Export canonical .kicad_pcb target
        fname = pcb_filename or f"{self.config.name}.kicad_pcb"
        if not fname.endswith(".kicad_pcb"):
            fname += ".kicad_pcb"
        kicad_pcb_path = out_dir / fname
        self.export_kicad_pcb(kicad_pcb_path)

        exported_files: Dict[str, Path] = {kicad_pcb_path.name: kicad_pcb_path}

        # 2. Invoke kicad-cli for manufacturing CAM files (Gerber RS-274X, drill, job)
        from provider.pcb.kicad_cli import KiCadCLI

        cli = KiCadCLI(design_rules=self.design_rules)
        if cli.is_available:
            copper_count = (
                len(self.config.stackup.copper_layers)
                if self.config.stackup and hasattr(self.config.stackup, "copper_layers")
                else 2
            )
            fab_layers = [
                "F.Cu",
                *[f"In{i}.Cu" for i in range(1, copper_count - 1)],
                "B.Cu",
                "F.Mask",
                "B.Mask",
                "F.SilkS",
                "B.SilkS",
                "Edge.Cuts",
                "Dwgs.User",
            ]
            cam_files = cli.export_all_board_files(kicad_pcb_path, out_dir, layers=fab_layers)
            exported_files.update(cam_files)

            # Dynamically generate photorealistic top and bottom board textures
            if cli.supports_render:
                tex_dir = out_dir / "textures"
                tex_dir.mkdir(parents=True, exist_ok=True)
                stem = kicad_pcb_path.stem
                top_tex = tex_dir / f"{stem}_top.png"
                bottom_tex = tex_dir / f"{stem}_bottom.png"
                w_mm, l_mm, _ = self.config.dimensions_mm
                c_rad = getattr(self.config, "corner_radius_mm", 0.0)
                m_holes = [
                    (mh.position_mm[0], mh.position_mm[1], mh.drill_diameter_mm / 2.0)
                    for mh in getattr(self.config, "mounting_holes", [])
                ]
                cli.render_board_image(
                    kicad_pcb_path,
                    top_tex,
                    side="top",
                    corner_radius_mm=c_rad,
                    board_dimensions_mm=(w_mm, l_mm),
                    mounting_holes=m_holes,
                )
                cli.render_board_image(
                    kicad_pcb_path,
                    bottom_tex,
                    side="bottom",
                    corner_radius_mm=c_rad,
                    board_dimensions_mm=(w_mm, l_mm),
                    mounting_holes=m_holes,
                )
                exported_files[top_tex.name] = top_tex
                exported_files[bottom_tex.name] = bottom_tex

        return exported_files

    def export_board_archive(self, output_zip: str | Path) -> Path:
        """Export manufacturing Gerbers, drill, and board files packaged in a ZIP archive."""
        out_zip_path = Path(output_zip).resolve()
        out_zip_path.parent.mkdir(parents=True, exist_ok=True)

        temp_dir = out_zip_path.parent / f"_temp_{out_zip_path.stem}"
        temp_dir.mkdir(parents=True, exist_ok=True)
        try:
            exported = self.export_board(temp_dir)
            with zipfile.ZipFile(out_zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
                for fname, fpath in exported.items():
                    if fpath.is_file():
                        zf.write(fpath, arcname=fname)
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

        return out_zip_path

    def export_interactive_bom(self, output_html: str | Path) -> Path:
        """Export standalone Interactive HTML BOM (iBOM) for visual component inspection."""
        out_path = Path(output_html).resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)

        components_data = []
        fps_to_process = self.get_footprints_for_board()
        for idx, fp in enumerate(fps_to_process, start=1):
            x = fp.position[0]
            y = fp.position[1]
            components_data.append(
                {
                    "ref": fp.name,
                    "val": fp.label.text if fp.label else fp.package,
                    "package": fp.package,
                    "mpn": fp.mpn or "N/A",
                    "supplier_pn": fp.supplier_pn or "N/A",
                    "x": x,
                    "y": y,
                }
            )

        template = self.jinja_env.get_template("ibom.html.j2")
        html_content = template.render(
            board=self.config,
            components=components_data,
        )

        with open(out_path, "w", encoding="utf-8") as f:
            f.write(html_content)

        return out_path

    def build_solid(self) -> Compound:
        """Build and return solid 3D CAD geometry of the PCB substrate."""
        w, l, _ = self.config.dimensions_mm
        thickness = (
            self.config.stackup.total_thickness_mm
            if self.config.stackup and hasattr(self.config.stackup, "total_thickness_mm")
            else getattr(self.config, "thickness_mm", 1.6)
        )

        with BuildPart() as pcb_part:
            Box(w, l, thickness)

        return pcb_part.part

    def export_step_solid(self, output_step: str | Path) -> Path:
        """Export solid 3D STEP model of the PCB substrate with mounting holes for enclosure CAD."""
        out_path = Path(output_step).resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)

        solid = self.build_solid()
        export_step(solid, str(out_path))
        return out_path

    @staticmethod
    def package_supplier_files(out_dir: str | Path, provider: Any, logger: Optional[Any] = None) -> dict[str, Path]:
        """Package supplier manufacturing zip files under build/board/<provider.name> per BUG-262 and BUG-271."""
        from provider.pcb.supplier import package_supplier_pcb_files

        return package_supplier_pcb_files(out_dir=out_dir, provider=provider, logger=logger)
