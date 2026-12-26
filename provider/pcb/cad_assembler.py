"""Vectorized 3D CAD synthesizer for PCB assemblies in CAD and viewer environments."""

import math
from typing import Any, Dict, List, Optional, Set, Tuple, Union

from build123d import Compound, Location, Polygon, Shape, Solid, Text
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakePrism
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Vec

from model.pcb import BoardType, PCBConfig, StackupModel
from model.wiring import Wiring
from provider.footprints import FOOTPRINT_REGISTRY
from provider.pcb.footprint import is_footprint_bottom, transform_footprint_pin


class PCB3DAssembler:
    """High-performance 3D CAD assembly synthesizer for declarative PCB designs.

    Vectorizes construction of board substrate, component package bodies, copper pads,
    top/bottom routing traces, plated via barrels, and silkscreen markings into distinct
    CAD layers ready for interactive inspection in ocp_vscode or integration into
    mechanical CAD assemblies.
    """

    DEFAULT_SOLDERMASK_COLOR = (0.04, 0.14, 0.06)  # KiCad rich dark green soldermask (#0a2410)
    DEFAULT_COMPONENT_COLOR = (0.165, 0.180, 0.208)  # Molded epoxy IC / passive dark charcoal (#2a2e35)
    DEFAULT_PAD_COLOR = (0.784, 0.627, 0.204)  # Brilliant ENIG gold surface finish (#c8a034)
    DEFAULT_TOP_TRACE_COLOR = (0.831, 0.494, 0.235)  # Physical 3D warm copper wire (#d47e3c)
    DEFAULT_BOTTOM_TRACE_COLOR = (0.831, 0.494, 0.235)  # Physical 3D warm copper wire (#d47e3c)
    DEFAULT_VIA_COLOR = (0.706, 0.627, 0.235)  # Copper/gold through-hole via barrels (#b4a03c)
    DEFAULT_SILKSCREEN_COLOR = (0.96, 0.96, 0.96)  # High-contrast crisp white silkscreen legend (#f5f5f5)

    # KiCad 10 _builtin_default 2D PCB Editor layer colors
    KICAD_SUBSTRATE_COLOR = (0.015725, 0.094157, 0.188275)  # Board interior dark navy (#041830)
    KICAD_PAD_COLOR = (0.807882, 0.278471, 0.521608)  # F.Cu + 40% F.Mask (#d864ff) SMD pad (#ce4785)
    KICAD_TOP_TRACE_COLOR = (0.784353, 0.203961, 0.203961)  # F.Cu (#c83434)
    KICAD_BOTTOM_TRACE_COLOR = (0.302000, 0.498078, 0.768667)  # B.Cu (#4d7fc4)
    KICAD_VIA_COLOR = (0.925529, 0.925529, 0.925529)  # Plated via_through (#ececec)
    KICAD_TOP_SILKSCREEN_COLOR = (0.949059, 0.929451, 0.631412)  # F.SilkS (#f2eda1)
    KICAD_BOTTOM_SILKSCREEN_COLOR = (0.909843, 0.698078, 0.654941)  # B.SilkS (#e8b2a7)
    Z_PAD_OFFSET = 0.015  # Solder pads sit proud of trace ribbons to prevent Z-fighting (BUG-TRANSLUCENT-LACEWING-144)
    Z_SILK_OFFSET = 0.045  # Silkscreen legends sit cleanly proud above copper traces and pads (BUG-SPOTTED-SPIDER-413)

    SOLDERMASK_COLORS: Dict[str, Tuple[float, float, float]] = {
        "matte_black": (0.06, 0.08, 0.07),
        "black": (0.06, 0.08, 0.07),
        "green": (0.04, 0.18, 0.08),
        "blue": (0.10, 0.35, 0.65),
        "red": (0.65, 0.12, 0.12),
        "white": (0.92, 0.92, 0.92),
        "purple": (0.40, 0.15, 0.55),
        "yellow": (0.85, 0.70, 0.10),
    }

    def __init__(
        self,
        pcb_config: PCBConfig,
        wiring: Optional[Wiring] = None,
        substrate: Optional[Any] = None,
        cu_thickness: float = 0.035,
        substrate_color: Optional[Tuple[float, float, float]] = None,
        pcb_name: Optional[str] = None,
    ) -> None:
        """Initialize PCB 3D assembler.

        Args:
            pcb_config: Strongly typed PCB configuration containing traces, vias, stackup, etc.
            wiring: Optional Wiring container containing component footprints and nets.
            substrate: Optional pre-constructed 3D CAD solid for the PCB substrate.
            cu_thickness: Copper foil layer thickness in mm (defaults to 35µm / 1oz Cu).
            substrate_color: Optional RGB tuple for substrate soldermask.
            pcb_name: Optional prefix name for assembly and layer tree items.
        """
        self.pcb_config = pcb_config
        self.wiring = wiring
        self.substrate = substrate
        self.cu_thickness = cu_thickness
        self.pcb_name = pcb_name or pcb_config.name or "board"

        # Determine board thickness and vertical bounds
        if self.substrate is not None:
            part = getattr(self.substrate, "part", self.substrate)
            if hasattr(part, "bounding_box"):
                bb = part.bounding_box()
                self.z_top = bb.max.Z
                self.z_bottom = bb.min.Z
                self.z_mid = (self.z_top + self.z_bottom) / 2.0
                self.total_thickness = bb.size.Z
            else:
                self.total_thickness = self._resolve_board_thickness()
                self.z_top = self.total_thickness / 2.0
                self.z_bottom = -self.total_thickness / 2.0
                self.z_mid = 0.0
        else:
            self.total_thickness = self._resolve_board_thickness()
            self.z_top = self.total_thickness / 2.0
            self.z_bottom = -self.total_thickness / 2.0
            self.z_mid = 0.0

        # Resolve soldermask color
        if substrate_color is not None:
            self.substrate_color = substrate_color
        elif self.pcb_config.coverlay_color:
            self.substrate_color = self.SOLDERMASK_COLORS.get(
                self.pcb_config.coverlay_color.lower(), (0.12, 0.12, 0.14)
            )
        elif self.pcb_config.stackup and self.pcb_config.stackup.soldermask_color:
            self.substrate_color = self.SOLDERMASK_COLORS.get(
                self.pcb_config.stackup.soldermask_color.lower(), self.DEFAULT_SOLDERMASK_COLOR
            )
        else:
            self.substrate_color = self.DEFAULT_SOLDERMASK_COLOR

        # Resolve silkscreen color
        if self.pcb_config.stackup and self.pcb_config.stackup.silkscreen_color:
            silk_col_name = self.pcb_config.stackup.silkscreen_color.lower()
            if silk_col_name in ("black", "matte_black"):
                self.silkscreen_color = (0.10, 0.10, 0.10)
            elif silk_col_name == "yellow":
                self.silkscreen_color = (0.90, 0.85, 0.15)
            else:
                self.silkscreen_color = self.DEFAULT_SILKSCREEN_COLOR
        elif self.substrate_color == (0.92, 0.92, 0.92):  # White soldermask -> black silkscreen
            self.silkscreen_color = (0.10, 0.10, 0.10)
        else:
            self.silkscreen_color = self.DEFAULT_SILKSCREEN_COLOR

    def _resolve_board_thickness(self) -> float:
        """Derive physical board substrate thickness in mm."""
        if self.pcb_config.dimensions_mm and len(self.pcb_config.dimensions_mm) > 2:
            return float(self.pcb_config.dimensions_mm[2])
        if self.pcb_config.stackup and self.pcb_config.stackup.total_thickness_mm:
            return float(self.pcb_config.stackup.total_thickness_mm)
        return 1.6

    @classmethod
    def from_build_pcb(
        cls,
        builder: Any,
        wiring: Optional[Wiring] = None,
        substrate_color: Optional[Tuple[float, float, float]] = None,
        pcb_name: Optional[str] = None,
    ) -> "PCB3DAssembler":
        """Instantiate PCB3DAssembler directly from an active or finished BuildPcb/BuildFlexPCB builder."""
        cfg = builder.to_pcb_config() if hasattr(builder, "to_pcb_config") else builder.pcb_config
        resolved_wiring = wiring or getattr(builder, "wiring", None)
        if resolved_wiring is None and hasattr(builder, "footprints") and builder.footprints:
            resolved_wiring = Wiring.from_models(footprints=list(builder.footprints), nets=[])
        substrate_part = getattr(builder, "part", None)
        name = pcb_name or getattr(builder, "name", cfg.name)
        return cls(
            pcb_config=cfg,
            wiring=resolved_wiring,
            substrate=substrate_part,
            substrate_color=substrate_color,
            pcb_name=name,
        )

    @classmethod
    def from_provider(
        cls,
        provider: Any,
        subassembly: Optional[str] = None,
        substrate_color: Optional[Tuple[float, float, float]] = None,
    ) -> "PCB3DAssembler":
        """Instantiate PCB3DAssembler directly from a Provider instance."""
        cfg = getattr(provider, "pcb_config", None)
        if cfg is None:
            raise ValueError(f"Provider {provider} does not have a valid pcb_config.")
        wiring = getattr(provider, "wiring", None)
        substrate = getattr(provider, "substrate", None)
        name = subassembly or getattr(provider, "name", "board")
        return cls(
            pcb_config=cfg,
            wiring=wiring,
            substrate=substrate,
            substrate_color=substrate_color,
            pcb_name=name,
        )

    # Rounding precision (decimal places) for caching cylinder prototypes and deduplicating trace end caps
    RADIUS_CACHE_DECIMALS = 5
    CAP_COORD_DECIMALS = 4

    @staticmethod
    def _make_centered_box(length: float, width: float, height: float) -> Solid:
        """Construct an origin-centered rectangular Solid via direct OCCT BRepPrimAPI_MakeBox."""
        return Solid(
            BRepPrimAPI_MakeBox(
                gp_Pnt(-length / 2.0, -width / 2.0, -height / 2.0),
                length,
                width,
                height,
            ).Shape()
        )

    @classmethod
    def _get_cylinder_prototype(
        cls,
        cache: Dict[Tuple[float, float], Solid],
        radius: float,
        height: float,
    ) -> Solid:
        """Return a cached origin-centered Z-axis cylinder Solid for shared radius/height pairs."""
        key = (round(radius, cls.RADIUS_CACHE_DECIMALS), round(height, cls.RADIUS_CACHE_DECIMALS))
        proto = cache.get(key)
        if proto is None:
            axis = gp_Ax2(gp_Pnt(0.0, 0.0, -height / 2.0), gp_Dir(0.0, 0.0, 1.0))
            proto = Solid(BRepPrimAPI_MakeCylinder(axis, radius, height).Shape())
            cache[key] = proto
        return proto

    @staticmethod
    def _extrude_z(shape: Shape, height: float) -> Compound:
        """Extrude a planar 2D build123d shape along +Z via direct OCCT BRepPrimAPI_MakePrism."""
        return Compound(BRepPrimAPI_MakePrism(shape.wrapped, gp_Vec(0.0, 0.0, height)).Shape())

    def build_substrate(self) -> Optional[Union[Solid, Compound]]:
        """Construct the 3D substrate solid with drill holes subtracted."""
        if self.substrate is not None:
            if hasattr(self.substrate, "part"):
                return self.substrate.part
            return self.substrate

        # Fallback: extrude substrate solid from dimensions
        if not self.pcb_config.dimensions_mm:
            return None

        w, length = self.pcb_config.dimensions_mm[0], self.pcb_config.dimensions_mm[1]
        solid = self._make_centered_box(w, length, self.total_thickness)

        # Subtract mounting holes if specified
        holes = []
        cyl_cache: Dict[Tuple[float, float], Solid] = {}
        hole_height = self.total_thickness + 1.0
        for mh in self.pcb_config.mounting_holes:
            hx, hy = mh.position_mm
            dia = getattr(mh, "drill_diameter_mm", None) or getattr(mh, "diameter_mm", 3.2)
            drill = self._get_cylinder_prototype(cyl_cache, dia / 2.0, hole_height).moved(Location((hx, hy, 0.0)))
            holes.append(drill)

        if holes:
            solid = solid - Compound(children=holes)

        return solid

    def build_traces(self, layer: str) -> Optional[Compound]:
        """Construct a Compound of copper trace ribbons for a specified layer."""
        matching_traces = [t for t in self.pcb_config.traces if t.layer == layer]
        if not matching_traces:
            return None

        if layer == "F.Cu":
            z_pos = self.z_top + self.cu_thickness / 2.0
        elif layer == "B.Cu":
            z_pos = self.z_bottom - self.cu_thickness / 2.0
        else:
            z_pos = self.z_mid

        solids: List[Shape] = []
        cyl_cache: Dict[Tuple[float, float], Solid] = {}
        seen_caps: Set[Tuple[float, float, float]] = set()
        for t in matching_traces:
            x1, y1 = t.start_mm
            x2, y2 = t.end_mm
            dx = x2 - x1
            dy = y2 - y1
            length = math.hypot(dx, dy)
            if length < 1e-4:
                continue

            angle_deg = math.degrees(math.atan2(dy, dx))
            mx = (x1 + x2) / 2.0
            my = (y1 + y2) / 2.0

            b = self._make_centered_box(length, t.width_mm, self.cu_thickness)
            b.locate(Location((mx, my, z_pos), (0.0, 0.0, angle_deg)))
            b.label = f"trace_{t.net}"
            solids.append(b)

            # Add deduplicated round end caps to trace vertices for seamless KiCad-style routing
            r = t.width_mm / 2.0
            r_key = round(r, self.RADIUS_CACHE_DECIMALS)
            cap_proto = self._get_cylinder_prototype(cyl_cache, r, self.cu_thickness)
            for px, py in ((x1, y1), (x2, y2)):
                cap_key = (round(px, self.CAP_COORD_DECIMALS), round(py, self.CAP_COORD_DECIMALS), r_key)
                if cap_key not in seen_caps:
                    seen_caps.add(cap_key)
                    solids.append(cap_proto.moved(Location((px, py, z_pos))))

        if not solids:
            return None

        return Compound(children=solids)

    def build_vias(self) -> Optional[Compound]:
        """Construct a Compound of plated through-hole via barrel cylinders."""
        if not self.pcb_config.vias:
            return None

        via_height = self.total_thickness + 2.0 * self.cu_thickness
        cyl_cache: Dict[Tuple[float, float], Solid] = {}
        cylinders = []
        for v in self.pcb_config.vias:
            vx, vy = v.position_mm
            dia = v.pad_diameter_mm
            c = self._get_cylinder_prototype(cyl_cache, dia / 2.0, via_height).moved(Location((vx, vy, self.z_mid)))
            c.label = f"via_{v.net}"
            cylinders.append(c)

        if not cylinders:
            return None

        return Compound(children=cylinders)

    def build_components_and_pads(
        self, include_components: bool = True
    ) -> Tuple[Optional[Compound], Optional[Compound]]:
        """Construct Compounds of 3D component package bodies and copper pads."""
        target_ref = getattr(self.pcb_config, "shape_ref", None)
        is_flex = getattr(self.pcb_config, "board_type", None) == BoardType.FLEX or "flex" in self.pcb_name.lower()

        footprints = []
        if self.wiring and hasattr(self.wiring, "footprints") and self.wiring.footprints:
            all_fps = list(self.wiring.footprints)
        elif hasattr(self.pcb_config, "footprints") and getattr(self.pcb_config, "footprints", None):
            all_fps = list(self.pcb_config.footprints)
        else:
            all_fps = []

        for fp in all_fps:
            fp_shape = getattr(fp, "shape_ref", None)
            if target_ref:
                if fp_shape == target_ref:
                    footprints.append(fp)
                elif not fp_shape and not is_flex:
                    footprints.append(fp)
            else:
                if not is_flex or fp_shape:
                    footprints.append(fp)

        comp_solids: List[Shape] = []
        pad_solids: List[Shape] = []
        fp_cache: Dict[str, Any] = {}
        cyl_cache: Dict[Tuple[float, float], Solid] = {}

        for c in footprints:
            cx, cy, cz = c.position
            yaw = c.rotation[2]
            is_bottom = is_footprint_bottom(c)

            pad_z = (
                (self.z_top + self.cu_thickness / 2.0 + self.Z_PAD_OFFSET)
                if not is_bottom
                else (self.z_bottom - self.cu_thickness / 2.0 - self.Z_PAD_OFFSET)
            )

            if c.package not in fp_cache:
                fp_factory = FOOTPRINT_REGISTRY.get(c.package)
                fp_cache[c.package] = fp_factory() if fp_factory is not None else None
            fp_inst = fp_cache[c.package]
            if fp_inst is not None:
                if include_components and fp_inst.part is not None:
                    body_bb = fp_inst.part.bounding_box()
                    z_mount = (
                        (self.z_top + self.cu_thickness + self.Z_PAD_OFFSET)
                        if not is_bottom
                        else (self.z_bottom - self.cu_thickness - self.Z_PAD_OFFSET)
                    )
                    if is_bottom:
                        comp_z = z_mount + body_bb.min.Z
                        loc = Location((cx, cy, comp_z), (0.0, 180.0, yaw))
                    else:
                        comp_z = z_mount - body_bb.min.Z
                        loc = Location((cx, cy, comp_z), (0.0, 0.0, -yaw))
                    body = fp_inst.part.moved(loc)
                    body.label = f"comp_{c.name}"
                    comp_solids.append(body)

                for p in fp_inst.pins:
                    px, py = p.position[0], p.position[1]
                    dx, dy = transform_footprint_pin(px, py, yaw, is_bottom=is_bottom)
                    wx = cx + dx
                    wy = cy + dy
                    pw, ph = p.pad_size_mm
                    pad_shape_str = str(getattr(p, "pad_shape", "rect")).lower()

                    if "circle" in pad_shape_str:
                        pad = self._get_cylinder_prototype(cyl_cache, pw / 2.0, self.cu_thickness).moved(
                            Location((wx, wy, pad_z))
                        )
                    else:
                        pad = self._make_centered_box(pw, ph, self.cu_thickness)
                        pad.locate(Location((wx, wy, pad_z), (0.0, 0.0, -yaw)))
                    pad.label = f"pad_{c.name}_{p.name}"
                    pad_solids.append(pad)
            elif include_components:
                dims = getattr(c, "dimensions", None) or (5.0, 5.0, 1.0)
                dx, dy, dz = dims[0], dims[1], dims[2]
                z_mount = (
                    (self.z_top + self.cu_thickness + self.Z_PAD_OFFSET)
                    if not is_bottom
                    else (self.z_bottom - self.cu_thickness - self.Z_PAD_OFFSET)
                )
                box_z = (z_mount + dz / 2.0) if not is_bottom else (z_mount - dz / 2.0)
                body = self._make_centered_box(dx, dy, dz)
                body.locate(Location((cx, cy, box_z), (0.0, 0.0, -yaw)))
                body.label = f"comp_{c.name}"
                comp_solids.append(body)

        # Include capacitive sensor electrodes as true comb/loop copper segments (not solid bounding boxes)
        from provider.pcb.capacitive import CapacitiveSensingGenerator

        for cap in self.pcb_config.capacitive_sensors:
            cap_shape = getattr(cap, "shape_ref", None)
            if target_ref:
                if cap_shape != target_ref and (cap_shape or is_flex):
                    continue
            elif is_flex and not cap_shape:
                continue

            center = cap.center_mm or (0.0, 0.0)
            cap_layer = getattr(cap, "layer", "F.Cu")
            z_cu = (
                (self.z_top + self.cu_thickness / 2.0 + self.Z_PAD_OFFSET)
                if cap_layer != "B.Cu"
                else (self.z_bottom - self.cu_thickness / 2.0 - self.Z_PAD_OFFSET)
            )
            for seg in CapacitiveSensingGenerator(cap, center=center).expand_copper_segments(layer=cap_layer):
                if seg.is_hatch:
                    continue
                dx = seg.end[0] - seg.start[0]
                dy = seg.end[1] - seg.start[1]
                seg_len = math.hypot(dx, dy) + seg.width_mm
                mx = (seg.start[0] + seg.end[0]) / 2.0
                my = (seg.start[1] + seg.end[1]) / 2.0
                ang_deg = math.degrees(math.atan2(dy, dx)) if (dx or dy) else 0.0
                bar = self._make_centered_box(seg_len, seg.width_mm, self.cu_thickness)
                bar.locate(Location((mx, my, z_cu), (0.0, 0.0, ang_deg)))
                pad_solids.append(bar)

        # Include test points in copper pads (scoped to target subassembly)
        for tp in self.pcb_config.test_points:
            tp_shape = getattr(tp, "shape_ref", None)
            if target_ref:
                if tp_shape != target_ref and (tp_shape or is_flex):
                    continue
            elif is_flex and not tp_shape:
                continue

            tpx, tpy = tp.position_mm[0], tp.position_mm[1]
            dia = tp.pad_diameter_mm
            tp_is_bottom = getattr(tp, "layer", "F.Cu") == "B.Cu"
            tp_z = (
                (self.z_top + self.cu_thickness / 2.0 + self.Z_PAD_OFFSET)
                if not tp_is_bottom
                else (self.z_bottom - self.cu_thickness / 2.0 - self.Z_PAD_OFFSET)
            )
            pad = self._get_cylinder_prototype(cyl_cache, dia / 2.0, self.cu_thickness).moved(
                Location((tpx, tpy, tp_z))
            )
            pad_solids.append(pad)

        comps_cmp = Compound(children=comp_solids) if comp_solids else None
        pads_cmp = Compound(children=pad_solids) if pad_solids else None

        return comps_cmp, pads_cmp

    def build_silkscreen(self, layer: str = "F.SilkS") -> Optional[Compound]:
        """Construct a Compound of 3D extruded silkscreen graphics and text annotations.

        Args:
            layer: Target silkscreen layer ('F.SilkS' for top, 'B.SilkS' for bottom).

        Returns:
            Compound containing 3D silkscreen solid primitives, or None if layer is empty.
        """
        is_bottom = layer == "B.SilkS"
        t_silk = 0.02
        # Position silkscreen slightly proud of copper pads to prevent visual z-fighting
        if not is_bottom:
            z_base = self.z_top + self.cu_thickness + self.Z_SILK_OFFSET
            z_center = z_base + t_silk / 2.0
        else:
            z_base = self.z_bottom - self.cu_thickness - self.Z_SILK_OFFSET
            z_center = z_base - t_silk / 2.0

        solids: List[Shape] = []

        # 1. Silkscreen text annotations from PCBConfig
        for st in self.pcb_config.silkscreen_texts:
            if st.layer != layer:
                continue
            txt = Text(st.text, font_size=st.font_size)
            s = self._extrude_z(txt, t_silk)
            yaw = st.rotation or 0.0
            if not is_bottom:
                if st.mirror:
                    s.locate(Location((st.position[0], st.position[1], z_base + t_silk), (0.0, 180.0, -yaw)))
                else:
                    s.locate(Location((st.position[0], st.position[1], z_base), (0.0, 0.0, yaw)))
            else:
                # Rotate 180 deg around Y so bottom view (-Z camera, +Y up => X_right = -X_world) reads left-to-right
                s.locate(Location((st.position[0], st.position[1], z_base), (0.0, 180.0, -yaw)))
            solids.append(s)

        # 2. Silkscreen vector graphics (rectangles/frames, lines, polygons)
        for sg in self.pcb_config.silkscreen_graphics:
            if sg.layer != layer:
                continue
            cx, cy = sg.position
            w, h = sg.dimensions
            th = sg.thickness
            match sg.shape:
                case "rect":
                    if sg.fill:
                        b = self._make_centered_box(w, h, t_silk)
                        b.locate(Location((cx, cy, z_center)))
                        solids.append(b)
                    else:
                        b_top = self._make_centered_box(w, th, t_silk)
                        b_top.locate(Location((cx, cy + h / 2.0, z_center)))
                        b_bot = self._make_centered_box(w, th, t_silk)
                        b_bot.locate(Location((cx, cy - h / 2.0, z_center)))
                        b_left = self._make_centered_box(th, h, t_silk)
                        b_left.locate(Location((cx - w / 2.0, cy, z_center)))
                        b_right = self._make_centered_box(th, h, t_silk)
                        b_right.locate(Location((cx + w / 2.0, cy, z_center)))
                        solids.extend([b_top, b_bot, b_left, b_right])
                case "line":
                    if sg.points and len(sg.points) >= 2:
                        x1, y1 = sg.points[0]
                        x2, y2 = sg.points[1]
                    else:
                        x1, y1 = cx - w / 2.0, cy - h / 2.0
                        x2, y2 = cx + w / 2.0, cy + h / 2.0
                    dx = x2 - x1
                    dy = y2 - y1
                    length = math.hypot(dx, dy)
                    if length > 1e-4:
                        angle = math.degrees(math.atan2(dy, dx))
                        mx, my = (x1 + x2) / 2.0, (y1 + y2) / 2.0
                        b = self._make_centered_box(length, th, t_silk)
                        b.locate(Location((mx, my, z_center), (0.0, 0.0, angle)))
                        solids.append(b)
                case "polygon":
                    if sg.points and len(sg.points) >= 3:
                        pts = [(pt[0], pt[1]) for pt in sg.points]
                        poly = Polygon(*pts, align=None)
                        s = self._extrude_z(poly, t_silk)
                        if not is_bottom:
                            s.locate(Location((0.0, 0.0, z_base)))
                        else:
                            s.locate(Location((0.0, 0.0, z_base), (180.0, 0.0, 0.0)))
                        solids.append(s)

        # 3. Component reference designators (for footprints on this layer without explicit silkscreen text)
        existing_texts = {st.text for st in self.pcb_config.silkscreen_texts if st.layer == layer}
        omitted = set(self.pcb_config.omitted_silkscreen_designators)
        target_ref = getattr(self.pcb_config, "shape_ref", None)
        is_flex = getattr(self.pcb_config, "board_type", None) == BoardType.FLEX or "flex" in self.pcb_name.lower()

        footprints = []
        if self.wiring and hasattr(self.wiring, "footprints") and self.wiring.footprints:
            all_fps = list(self.wiring.footprints)
        elif hasattr(self.pcb_config, "footprints") and getattr(self.pcb_config, "footprints", None):
            all_fps = list(self.pcb_config.footprints)
        else:
            all_fps = []

        for fp in all_fps:
            fp_shape = getattr(fp, "shape_ref", None)
            if target_ref:
                if fp_shape != target_ref and (fp_shape or is_flex):
                    continue
            elif is_flex and not fp_shape:
                continue

            fp_name = getattr(fp, "name", None)
            if not fp_name or fp_name in existing_texts or fp_name in omitted:
                continue

            fp_is_bottom = (getattr(fp, "layer", "F.Cu") == "B.Cu") or (fp.position[2] < 0.0)
            if fp_is_bottom != is_bottom:
                continue

            cx, cy, _ = fp.position
            txt = Text(fp_name, font_size=0.8)
            s = self._extrude_z(txt, t_silk)
            if not is_bottom:
                s.locate(Location((cx, cy - 1.5, z_base), (0.0, 0.0, 0.0)))
            else:
                s.locate(Location((cx, cy - 1.5, z_base), (0.0, 180.0, 0.0)))
            solids.append(s)

        if not solids:
            return None

        return Compound(children=solids)

    def get_display_items(
        self,
        prefix: Optional[str] = None,
        include_components: bool = True,
        kicad_2d_theme: bool = False,
    ) -> List[Tuple[Any, str, Tuple[float, float, float], float]]:
        """Return list of (geometry, layer_name, rgb_color, alpha) for active PCB layers."""
        pfx = prefix or self.pcb_name
        items: List[Tuple[Any, str, Tuple[float, float, float], float]] = []

        substrate_col = self.KICAD_SUBSTRATE_COLOR if kicad_2d_theme else self.substrate_color
        pad_col = self.KICAD_PAD_COLOR if kicad_2d_theme else self.DEFAULT_PAD_COLOR
        top_trace_col = self.KICAD_TOP_TRACE_COLOR if kicad_2d_theme else self.DEFAULT_TOP_TRACE_COLOR
        bottom_trace_col = self.KICAD_BOTTOM_TRACE_COLOR if kicad_2d_theme else self.DEFAULT_BOTTOM_TRACE_COLOR
        via_col = self.KICAD_VIA_COLOR if kicad_2d_theme else self.DEFAULT_VIA_COLOR
        top_silk_col = self.KICAD_TOP_SILKSCREEN_COLOR if kicad_2d_theme else self.silkscreen_color
        bottom_silk_col = self.KICAD_BOTTOM_SILKSCREEN_COLOR if kicad_2d_theme else self.silkscreen_color

        # 1. Components (included for 3D CAD assemblies; omitted in 2D PCB view)
        comps, pads = self.build_components_and_pads(include_components=include_components)
        if include_components and comps is not None:
            items.append((comps, f"{pfx}_components", self.DEFAULT_COMPONENT_COLOR, 1.0))

        # 2. Substrate
        substrate = self.build_substrate()
        if substrate is not None:
            items.append((substrate, f"{pfx}_substrate", substrate_col, 1.0))

        # 3. Copper Pads
        if pads is not None:
            items.append((pads, f"{pfx}_pads", pad_col, 1.0))

        # 4. Front Copper Traces (F.Cu)
        traces_top = self.build_traces("F.Cu")
        if traces_top is not None:
            items.append((traces_top, f"{pfx}_traces_top", top_trace_col, 1.0))

        # 5. Back Copper Traces (B.Cu)
        traces_bottom = self.build_traces("B.Cu")
        if traces_bottom is not None:
            items.append((traces_bottom, f"{pfx}_traces_bottom", bottom_trace_col, 1.0))

        # 6. Vias
        vias = self.build_vias()
        if vias is not None:
            items.append((vias, f"{pfx}_vias", via_col, 1.0))

        # 7. Front Silkscreen (F.SilkS)
        silk_top = self.build_silkscreen("F.SilkS")
        if silk_top is not None:
            items.append((silk_top, f"{pfx}_silkscreen_top", top_silk_col, 1.0))

        # 8. Back Silkscreen (B.SilkS)
        silk_bottom = self.build_silkscreen("B.SilkS")
        if silk_bottom is not None:
            items.append((silk_bottom, f"{pfx}_silkscreen_bottom", bottom_silk_col, 1.0))

        return items

    def populate_room(self, room: Any, prefix: Optional[str] = None) -> None:
        """Populate distinct CAD layers directly into a Room object for interactive CAD viewing."""
        for geom, name, color, alpha in self.get_display_items(prefix=prefix):
            room.add(name, geom, color=color, alpha=alpha)

    def to_cad_assembly(self) -> Compound:
        """Synthesize a complete 3D CAD Compound containing all active layers."""
        children = []
        for geom, _, _, _ in self.get_display_items():
            if hasattr(geom, "part"):
                children.append(geom.part)
            else:
                children.append(geom)

        return Compound(children=children)
