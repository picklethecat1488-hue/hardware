"""Supplier PCB packaging, dynamic impedance reporting, and manufacturing project summary generator."""

from collections import Counter
import json
import math
from pathlib import Path
import shutil
from typing import Any, Optional, Sequence
import zipfile

import jinja2
from pydantic import BaseModel, Field

from model.pcb import (
    BoardType,
    CopperRegionModel,
    LayerType,
    NetClassModel,
    PCBConfig,
    PCBDesignRulesModel,
    StackupLayerModel,
    StackupModel,
    TraceSegmentModel,
    ViaModel,
)
from model.wiring import Wiring

TEMPLATES_DIR: Path = Path(__file__).parent.parent / "templates"
GERBER_EXTENSIONS: set[str] = {
    ".gbr",
    ".drl",
    ".gbrjob",
    ".txt",
    ".rpt",
}
MM_TO_MIL: float = 1000.0 / 25.4
MM_TO_IN: float = 1.0 / 25.4
MM_TO_UM: float = 1000.0
UM_PER_OZ_COPPER: float = 35.0
MAX_REMARKS_CHARS: int = 600
PARALLEL_SEGMENT_ANGLE_TOL_DEG: float = 1.0
PARALLEL_OVERLAP_MIN_MM: float = 0.5
SINGLE_ENDED_TARGET_OHMS: float = 50.0
DEFAULT_IMPEDANCE_TOLERANCE_PCT: float = 10.0
THICKNESS_MISMATCH_TOL_MM: float = 0.01
SE_REFERENCE_LABEL_LIMIT: int = 2
GROUND_NET_NAMES: frozenset[str] = frozenset({"GND", "AGND", "DGND", "PGND", "IN1_GND"})
COPPER_LAYER_TYPES: frozenset[LayerType] = frozenset({LayerType.SIGNAL, LayerType.GROUND, LayerType.POWER})
BGA_PACKAGE_KEYWORDS: tuple[str, ...] = ("BGA", "WLCSP")
FINE_PITCH_PACKAGE_KEYWORDS: tuple[str, ...] = ("BGA", "QFN", "WLCSP", "DFN", "LGA")


class OuterLayerPlaneModel(BaseModel):
    """Reference plane resolution and continuity audit for an outer copper signal layer."""

    signal_layer: str
    layer_number: int
    reference_layer: str
    reference_layer_number: int
    reference_layer_type: str
    reference_pour_net: Optional[str] = None
    dielectric_name: str
    dielectric_material: str
    dielectric_height_mm: float
    dielectric_er: float
    copper_thickness_mm: float
    routed_traces_on_ref: int = 0
    routed_nets_on_ref: list[str] = Field(default_factory=list)

    @property
    def is_continuous(self) -> bool:
        """Return True when the reference layer has zero foreign/signal routed traces breaking the plane."""
        return self.routed_traces_on_ref == 0

    @property
    def continuity_label(self) -> str:
        """Return human-readable reference plane continuity summary."""
        base = self.reference_pour_net or self.reference_layer_type.upper()
        if self.is_continuous:
            return f"Continuous {base} Plane (0 routed traces)"
        nets_str = ", ".join(self.routed_nets_on_ref)
        return f"{base} Pour (NON-CONTINUOUS: {self.routed_traces_on_ref} routed traces on {nets_str})"


class DiffPairMeasurementModel(BaseModel):
    """Measured geometry and calculated impedance for a declared differential pair."""

    net_class_name: str
    pair_name: str
    pos_net: str
    neg_net: str
    target_z_ohms: float
    tolerance_pct: float
    nominal_width_mm: float
    nominal_spacing_mm: float
    measured_gap_mm: Optional[float] = None
    layers_used: list[str] = Field(default_factory=list)
    pos_segment_count: int = 0
    neg_segment_count: int = 0
    pos_length_mm: float = 0.0
    neg_length_mm: float = 0.0
    skew_mm: float = 0.0
    max_skew_mm: float
    pos_via_count: int = 0
    neg_via_count: int = 0
    max_via_count: int
    reference_layer: str = ""
    dielectric_height_mm: float = 0.0
    dielectric_er: float = 0.0
    calc_z_diff_nominal_ohms: float = 0.0
    calc_z_diff_finished_range_ohms: Optional[tuple[float, float]] = None

    @property
    def skew_exceeded(self) -> bool:
        """Return True when measured intra-pair skew exceeds the net class limit."""
        return self.skew_mm > self.max_skew_mm + 1e-4

    @property
    def via_limit_exceeded(self) -> bool:
        """Return True when either net exceeds the per-net via limit."""
        return max(self.pos_via_count, self.neg_via_count) > self.max_via_count


class SingleEndedMicrostripModel(BaseModel):
    """Calculated single-ended microstrip profile for an outer layer trace width."""

    layer_name: str
    layer_number: int
    reference_layer: str
    reference_layer_number: int
    dielectric_height_mm: float
    dielectric_er: float
    width_mm: float
    segment_count: int
    is_neckdown: bool = False
    calc_z0_nominal_ohms: float
    calc_z0_finished_range_ohms: Optional[tuple[float, float]] = None


class UnroutedNetClassNoteModel(BaseModel):
    """Declared impedance-sensitive net class that currently has zero routed traces."""

    net_class_name: str
    interface_type: str
    nets: list[str] = Field(default_factory=list)
    nominal_width_mm: float
    ground_gap_mm: Optional[float] = None


class ImpedanceEntryModel(BaseModel):
    """Formatted row for controlled impedance tables in project summary templates."""

    net_class: str
    topology: str
    target_z: str
    layer: str
    ref_layer: str
    width: str
    spacing: str


class ImpedanceControlSpecModel(BaseModel):
    """Complete dynamically computed controlled impedance and via process specification."""

    provider_name: str
    name: str
    revision: str
    layer_count: int
    base_material: str
    stackup_thickness_mm: float
    nominal_board_thickness_mm: Optional[float] = None
    soldermask_label: str
    silkscreen_label: str
    surface_finish: str
    outer_foil_um: float
    inner_foil_um: float
    outer_copper_finish_um: Optional[tuple[int, int]] = None
    hole_copper_plating_um: Optional[tuple[int, int]] = None
    min_track_width_mm: float
    default_track_width_mm: float
    min_clearance_mm: float
    min_fine_pitch_clearance_mm: float
    routed_widths_mm: list[float] = Field(default_factory=list)
    via_count: int = 0
    via_drill_sizes_mm: list[float] = Field(default_factory=list)
    via_pad_sizes_mm: list[float] = Field(default_factory=list)
    via_layer_spans: list[str] = Field(default_factory=list)
    vippo_required: bool = False
    bga_components: list[str] = Field(default_factory=list)
    outer_planes: list[OuterLayerPlaneModel] = Field(default_factory=list)
    diff_pairs: list[DiffPairMeasurementModel] = Field(default_factory=list)
    single_ended_profiles: list[SingleEndedMicrostripModel] = Field(default_factory=list)
    unrouted_rf_classes: list[UnroutedNetClassNoteModel] = Field(default_factory=list)
    impedance_entries: list[ImpedanceEntryModel] = Field(default_factory=list)

    @property
    def copper_spec_summary(self) -> str:
        """Return formatted outer, hole, and inner copper specification text."""
        parts: list[str] = []
        if self.outer_copper_finish_um is not None:
            parts.append(f"Finished Outer Cu {self.outer_copper_finish_um[0]}-{self.outer_copper_finish_um[1]} um")
        else:
            oz = self.outer_foil_um / UM_PER_OZ_COPPER
            parts.append(f"Outer Cu {self.outer_foil_um:.0f} um ({oz:.1f} oz)")
        if self.hole_copper_plating_um is not None:
            parts.append(f"Plated Hole Wall Cu {self.hole_copper_plating_um[0]}-{self.hole_copper_plating_um[1]} um")
        inner_oz = self.inner_foil_um / UM_PER_OZ_COPPER
        parts.append(f"Inner Cu {self.inner_foil_um:.0f} um ({inner_oz:.1f} oz)")
        return "; ".join(parts)

    @property
    def stackup_reference_summary(self) -> str:
        """Return compact stackup reference summary across analyzed outer layers."""
        if not self.outer_planes:
            return "No inner reference planes defined"
        segments = [
            (
                f"L{p.layer_number} ({p.signal_layer}) ref L{p.reference_layer_number} ({p.reference_layer} "
                f"{p.reference_pour_net or p.reference_layer_type.upper()}, "
                f"{'continuous' if p.is_continuous else f'{p.routed_traces_on_ref} traces'}; "
                f"H={p.dielectric_height_mm:.3f} mm, Er={p.dielectric_er:.1f})"
            )
            for p in self.outer_planes
        ]
        return "; ".join(segments)

    @property
    def table_col_widths(self) -> dict[str, int]:
        """Compute ASCII table column widths from header labels and entry contents."""
        headers = {
            "net_class": "Net / Bus Class",
            "topology": "Structure / Topology",
            "target_z": "Target / Calc Z",
            "layer": "Layer / Ref",
            "width": "Trace Width (mm/mil)",
            "spacing": "Trace Spacing (mm/mil)",
        }
        return {
            key: max(len(label), *(len(getattr(e, key)) for e in self.impedance_entries))
            if self.impedance_entries
            else len(label)
            for key, label in headers.items()
        }


def get_supplier_jinja_env() -> jinja2.Environment:
    """Return a Jinja2 Environment pointing to the provider templates directory."""
    return jinja2.Environment(
        loader=jinja2.FileSystemLoader(str(TEMPLATES_DIR)),
        trim_blocks=True,
        lstrip_blocks=True,
    )


def _format_color_label(raw_color: Optional[str]) -> str:
    """Format snake_case color token (e.g. 'matte_black') into Title Case."""
    if not raw_color:
        return "Unspecified"
    return raw_color.replace("_", " ").title()


def _format_mm_mil(value_mm: float, decimals: int = 3) -> str:
    """Format a millimeter value alongside its mil equivalent."""
    return f"{value_mm:.{decimals}f} mm ({value_mm * MM_TO_MIL:.2f} mil)"


def _format_z_range(z_range: Optional[tuple[float, float]]) -> str:
    """Format an impedance range tuple when present."""
    if z_range is None:
        return ""
    return f"{z_range[0]:.1f}-{z_range[1]:.1f} Ohms"


def _is_flex_subassembly(name: str, provider: Any, pcb_config: Optional[PCBConfig] = None) -> bool:
    """Determine whether a subassembly is flexible from PCBConfig, manifest metadata, or name."""
    if pcb_config is not None:
        return pcb_config.board_type == BoardType.FLEX
    manifest_data = getattr(provider, "manifest", None)
    if isinstance(manifest_data, dict):
        sub_manifest = manifest_data.get(name, {})
        if isinstance(sub_manifest, dict):
            mat = str(sub_manifest.get("material", ""))
            if "flex" in mat.lower():
                return True
    return "flex" in name.lower() or "fpc" in name.lower()


def _load_gbrjob_json(board_dir: Optional[Path], name: str) -> dict[str, Any]:
    """Read `<name>-job.gbrjob` JSON metadata when available."""
    if board_dir is None:
        return {}
    job_file = board_dir / f"{name}-job.gbrjob"
    if not job_file.is_file():
        return {}
    try:
        loaded = json.loads(job_file.read_text(encoding="utf-8"))
        return loaded if isinstance(loaded, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _extract_copper_layers_and_numbers(stackup: StackupModel) -> list[tuple[int, int, StackupLayerModel]]:
    """Return `(stackup_idx, layer_number_1based, layer)` tuples for all copper layers."""
    result: list[tuple[int, int, StackupLayerModel]] = []
    copper_num = 0
    for idx, layer in enumerate(stackup.layers):
        if layer.layer_type in COPPER_LAYER_TYPES:
            copper_num += 1
            result.append((idx, copper_num, layer))
    return result


def _derive_base_material_label(stackup: Optional[StackupModel], design_rules: Optional[PCBDesignRulesModel]) -> str:
    """Derive base substrate label from design rules or stackup dielectric layers."""
    if design_rules is not None and design_rules.base_material:
        return design_rules.base_material
    if stackup is None:
        return "Unspecified"
    mats = list(dict.fromkeys(l.material for l in stackup.layers if l.layer_type == LayerType.DIELECTRIC))
    if not mats:
        return "Unspecified"
    if any("polyimide" in m.lower() for m in mats) and not any("fr4" in m.lower() for m in mats):
        return "Polyimide (PI) Flex Core"
    return ", ".join(mats)


def _derive_bga_summary(wiring: Optional[Wiring]) -> list[str]:
    """Extract BGA/WLCSP component descriptions with pin counts and nominal pad sizes from Wiring."""
    if wiring is None:
        return []
    summaries: list[str] = []
    for fp in wiring.footprints:
        pkg_upper = fp.package.upper()
        if not any(kw in pkg_upper for kw in BGA_PACKAGE_KEYWORDS):
            continue
        pad_sizes = sorted(
            {
                round(min(p.pad_size_mm[0], p.pad_size_mm[1]), 3)
                for p in fp.pins
                if p.pad_size_mm is not None and min(p.pad_size_mm[0], p.pad_size_mm[1]) > 0
            }
        )
        if pad_sizes:
            pad_txt = ", ".join(f"{sz:.3f} mm pads" for sz in pad_sizes)
            summaries.append(f"{fp.name} ({fp.package}, {len(fp.pins)} balls, {pad_txt})")
        else:
            summaries.append(f"{fp.name} ({fp.package}, {len(fp.pins)} balls)")
    return summaries


def _analyze_outer_layer_plane(
    stackup: StackupModel,
    copper_regions: Sequence[CopperRegionModel],
    traces: Sequence[TraceSegmentModel],
    outer_layer_name: str,
) -> Optional[OuterLayerPlaneModel]:
    """Resolve the adjacent inner reference plane (including SIGNAL layers holding pours) and audit continuity."""
    copper_entries = _extract_copper_layers_and_numbers(stackup)
    target_pos = next((pos for pos, (_idx, _num, l) in enumerate(copper_entries) if l.name == outer_layer_name), None)
    if target_pos is None:
        return None
    target_idx, target_num, target_layer = copper_entries[target_pos]

    adj_pos: Optional[int] = None
    if target_pos == 0 and len(copper_entries) > 1:
        adj_pos = 1
    elif target_pos == len(copper_entries) - 1 and len(copper_entries) > 1:
        adj_pos = target_pos - 1
    if adj_pos is None:
        return None

    ref_idx, ref_num, ref_layer = copper_entries[adj_pos]
    pour_nets = sorted({r.net for r in copper_regions if r.layer == ref_layer.name})
    pour_label: Optional[str] = None
    if pour_nets:
        gnd_pours = [n for n in pour_nets if n.upper() in GROUND_NET_NAMES]
        pour_label = gnd_pours[0] if gnd_pours else pour_nets[0]

    # Fall back to stackup.get_reference_plane only when adjacent inner layer has no pour and is not a plane
    if pour_label is None and ref_layer.layer_type not in (LayerType.GROUND, LayerType.POWER):
        resolved_ref, h_mm, er_val = stackup.get_reference_plane(outer_layer_name)
        ref_match = next(
            ((i, n, l) for i, n, l in copper_entries if l.name == resolved_ref.name),
            (ref_idx, ref_num, resolved_ref),
        )
        ref_idx, ref_num, ref_layer = ref_match
        low_i, high_i = sorted((target_idx, ref_idx))
        dielectric_layers = [l for l in stackup.layers[low_i + 1 : high_i] if l.layer_type == LayerType.DIELECTRIC]
        d_name = " + ".join(l.name for l in dielectric_layers) or "Dielectric"
        d_mat = " + ".join(dict.fromkeys(l.material for l in dielectric_layers)) or "FR4"
        dielectric_h = h_mm
        dielectric_er = er_val
    else:
        low_i, high_i = sorted((target_idx, ref_idx))
        dielectric_layers = [l for l in stackup.layers[low_i + 1 : high_i] if l.layer_type == LayerType.DIELECTRIC]
        d_name = " + ".join(l.name for l in dielectric_layers) or "Dielectric"
        d_mat = " + ".join(dict.fromkeys(l.material for l in dielectric_layers)) or "FR4"
        dielectric_h = sum(l.thickness_mm for l in dielectric_layers)
        er_vals = [l.dielectric_constant for l in dielectric_layers if l.dielectric_constant is not None]
        dielectric_er = (sum(er_vals) / len(er_vals)) if er_vals else 4.2

    ref_traces = [t for t in traces if t.layer == ref_layer.name]
    ref_nets = sorted({t.net for t in ref_traces})
    return OuterLayerPlaneModel(
        signal_layer=target_layer.name,
        layer_number=target_num,
        reference_layer=ref_layer.name,
        reference_layer_number=ref_num,
        reference_layer_type=ref_layer.layer_type.value if ref_layer.layer_type is not None else "signal",
        reference_pour_net=pour_label,
        dielectric_name=d_name,
        dielectric_material=d_mat,
        dielectric_height_mm=dielectric_h,
        dielectric_er=dielectric_er,
        copper_thickness_mm=target_layer.thickness_mm,
        routed_traces_on_ref=len(ref_traces),
        routed_nets_on_ref=ref_nets,
    )


def _segment_length_mm(seg: TraceSegmentModel) -> float:
    """Compute Euclidean length of a routed trace segment."""
    return math.hypot(seg.end_mm[0] - seg.start_mm[0], seg.end_mm[1] - seg.start_mm[1])


def _measure_parallel_edge_gap_mm(
    traces_pos: Sequence[TraceSegmentModel],
    traces_neg: Sequence[TraceSegmentModel],
) -> Optional[float]:
    """Measure edge-to-edge gap of the longest overlapping parallel co-layer segment pair."""
    best_overlap = 0.0
    best_gap: Optional[float] = None
    cos_tol = math.cos(math.radians(PARALLEL_SEGMENT_ANGLE_TOL_DEG))

    for sa in traces_pos:
        len_a = _segment_length_mm(sa)
        if len_a < PARALLEL_OVERLAP_MIN_MM:
            continue
        ux = (sa.end_mm[0] - sa.start_mm[0]) / len_a
        uy = (sa.end_mm[1] - sa.start_mm[1]) / len_a
        for sb in traces_neg:
            if sb.layer != sa.layer:
                continue
            len_b = _segment_length_mm(sb)
            if len_b < PARALLEL_OVERLAP_MIN_MM:
                continue
            vx = (sb.end_mm[0] - sb.start_mm[0]) / len_b
            vy = (sb.end_mm[1] - sb.start_mm[1]) / len_b
            if abs(ux * vx + uy * vy) < cos_tol:
                continue
            # Project sb endpoints onto sa's axis
            p0 = (sb.start_mm[0] - sa.start_mm[0]) * ux + (sb.start_mm[1] - sa.start_mm[1]) * uy
            p1 = (sb.end_mm[0] - sa.start_mm[0]) * ux + (sb.end_mm[1] - sa.start_mm[1]) * uy
            overlap = min(len_a, max(p0, p1)) - max(0.0, min(p0, p1))
            if overlap <= best_overlap or overlap < PARALLEL_OVERLAP_MIN_MM:
                continue
            # Perpendicular distance between the two parallel centerlines
            perp = abs((sb.start_mm[0] - sa.start_mm[0]) * (-uy) + (sb.start_mm[1] - sa.start_mm[1]) * ux)
            edge_gap = perp - (sa.width_mm + sb.width_mm) / 2.0
            if edge_gap >= 0.0:
                best_overlap = overlap
                best_gap = edge_gap
    return best_gap


def resolve_pcb_config(
    provider: Any,
    name: str,
    pcb_config: Optional[PCBConfig] = None,
) -> Optional[PCBConfig]:
    """Resolve PCBConfig from explicit argument or a real provider's part builder."""
    if pcb_config is not None:
        return pcb_config
    part_map = getattr(provider, "part", None)
    if not isinstance(part_map, dict) or name not in part_map:
        return None
    from provider.types import Mode

    part_res = part_map[name](name, None, Mode.DEFAULT)
    if hasattr(part_res, "to_pcb_config"):
        cfg = part_res.to_pcb_config()
        return cfg if isinstance(cfg, PCBConfig) else None
    meta = getattr(part_res, "pcb_metadata", None)
    return meta if isinstance(meta, PCBConfig) else None


def resolve_wiring(provider: Any, wiring: Optional[Wiring] = None) -> Optional[Wiring]:
    """Resolve Wiring model from explicit argument or a real provider attribute."""
    if wiring is not None:
        return wiring
    candidate = getattr(provider, "wiring", None)
    return candidate if isinstance(candidate, Wiring) else None


def build_impedance_control_spec(
    pcb_config: PCBConfig,
    provider_name: str,
    name: str,
    *,
    wiring: Optional[Wiring] = None,
    gbrjob_data: Optional[dict[str, Any]] = None,
) -> ImpedanceControlSpecModel:
    """Compute complete controlled impedance and via process spec strictly from project PCBConfig."""
    if pcb_config.stackup is None:
        raise ValueError(f"PCBConfig for '{name}' must define a stackup to compute controlled impedance specs.")
    stackup = pcb_config.stackup
    design_rules = pcb_config.design_rules or PCBDesignRulesModel()
    traces = pcb_config.traces
    vias = pcb_config.vias

    copper_entries = _extract_copper_layers_and_numbers(stackup)
    outer_copper_layers = [copper_entries[0][2], copper_entries[-1][2]] if len(copper_entries) >= 2 else []
    inner_copper_layers = [l for _i, _n, l in copper_entries[1:-1]]
    outer_foil_um = outer_copper_layers[0].thickness_mm * MM_TO_UM if outer_copper_layers else UM_PER_OZ_COPPER
    inner_foil_um = inner_copper_layers[0].thickness_mm * MM_TO_UM if inner_copper_layers else outer_foil_um

    job_general = (gbrjob_data or {}).get("GeneralSpecs", {})
    surface_finish = str(job_general.get("Finish") or stackup.finish or "ENIG")
    nominal_thickness: Optional[float] = None
    if pcb_config.dimensions_mm is not None:
        nominal_thickness = float(pcb_config.dimensions_mm[2])

    outer_planes: list[OuterLayerPlaneModel] = []
    for _idx, _num, layer in (copper_entries[0], copper_entries[-1]):
        analyzed = _analyze_outer_layer_plane(stackup, pcb_config.copper_regions, traces, layer.name)
        if analyzed is not None:
            outer_planes.append(analyzed)
    plane_by_layer = {p.signal_layer: p for p in outer_planes}

    finish_cu_mm_range: Optional[tuple[float, float]] = None
    if design_rules.outer_copper_finish_um is not None:
        finish_cu_mm_range = (
            design_rules.outer_copper_finish_um[0] / MM_TO_UM,
            design_rules.outer_copper_finish_um[1] / MM_TO_UM,
        )

    diff_pair_nets: set[str] = set()
    diff_pairs: list[DiffPairMeasurementModel] = []
    unrouted_rf_classes: list[UnroutedNetClassNoteModel] = []
    impedance_entries: list[ImpedanceEntryModel] = []

    top_plane = outer_planes[0] if outer_planes else None
    for nc in pcb_config.net_classes:
        for dp in nc.diff_pairs:
            diff_pair_nets.update((dp.pos_net, dp.neg_net))
            pos_traces = [t for t in traces if t.net == dp.pos_net]
            neg_traces = [t for t in traces if t.net == dp.neg_net]
            pos_vias = [v for v in vias if v.net == dp.pos_net]
            neg_vias = [v for v in vias if v.net == dp.neg_net]
            pos_len = sum(_segment_length_mm(t) for t in pos_traces)
            neg_len = sum(_segment_length_mm(t) for t in neg_traces)
            length_by_layer: dict[str, float] = {}
            for seg in (*pos_traces, *neg_traces):
                length_by_layer[seg.layer] = length_by_layer.get(seg.layer, 0.0) + _segment_length_mm(seg)
            layers_used = sorted(length_by_layer, key=lambda ly: (-length_by_layer[ly], ly))
            primary_plane = next((plane_by_layer[l] for l in layers_used if l in plane_by_layer), top_plane)
            measured_gap = _measure_parallel_edge_gap_mm(pos_traces, neg_traces)
            eff_gap = measured_gap if measured_gap is not None else nc.clearance_mm

            calc_nom = 0.0
            calc_range: Optional[tuple[float, float]] = None
            ref_label = ""
            h_mm = 0.0
            er_val = 0.0
            if primary_plane is not None:
                ref_label = primary_plane.reference_layer
                h_mm = primary_plane.dielectric_height_mm
                er_val = primary_plane.dielectric_er
                calc_nom = stackup.calculate_differential_microstrip_impedance(
                    width_mm=nc.trace_width_mm,
                    spacing_mm=eff_gap,
                    copper_thickness_mm=primary_plane.copper_thickness_mm,
                    height_mm=h_mm,
                    dielectric_er=er_val,
                )
                if finish_cu_mm_range is not None:
                    z_low_t = stackup.calculate_differential_microstrip_impedance(
                        width_mm=nc.trace_width_mm,
                        spacing_mm=eff_gap,
                        copper_thickness_mm=finish_cu_mm_range[1],
                        height_mm=h_mm,
                        dielectric_er=er_val,
                    )
                    z_high_t = stackup.calculate_differential_microstrip_impedance(
                        width_mm=nc.trace_width_mm,
                        spacing_mm=eff_gap,
                        copper_thickness_mm=finish_cu_mm_range[0],
                        height_mm=h_mm,
                        dielectric_er=er_val,
                    )
                    calc_range = (min(z_low_t, z_high_t), max(z_low_t, z_high_t))

            measured_dp = DiffPairMeasurementModel(
                net_class_name=nc.name,
                pair_name=dp.name,
                pos_net=dp.pos_net,
                neg_net=dp.neg_net,
                target_z_ohms=dp.target_impedance_ohms,
                tolerance_pct=dp.impedance_tolerance_percent,
                nominal_width_mm=nc.trace_width_mm,
                nominal_spacing_mm=nc.clearance_mm,
                measured_gap_mm=measured_gap,
                layers_used=layers_used,
                pos_segment_count=len(pos_traces),
                neg_segment_count=len(neg_traces),
                pos_length_mm=pos_len,
                neg_length_mm=neg_len,
                skew_mm=abs(pos_len - neg_len),
                max_skew_mm=dp.max_intra_pair_skew_mm,
                pos_via_count=len(pos_vias),
                neg_via_count=len(neg_vias),
                max_via_count=dp.max_via_count,
                reference_layer=ref_label,
                dielectric_height_mm=h_mm,
                dielectric_er=er_val,
                calc_z_diff_nominal_ohms=calc_nom,
                calc_z_diff_finished_range_ohms=calc_range,
            )
            diff_pairs.append(measured_dp)

            layer_str = (
                f"{'/'.join(layers_used)} (ref {ref_label})" if layers_used and ref_label else (ref_label or "Unrouted")
            )
            impedance_entries.append(
                ImpedanceEntryModel(
                    net_class=f"{nc.name} ({dp.pos_net}/{dp.neg_net})",
                    topology="Edge-Coupled Diff Microstrip",
                    target_z=f"{dp.target_impedance_ohms:.1f} Ohm (+/-{dp.impedance_tolerance_percent:.0f}%)",
                    layer=layer_str,
                    ref_layer=ref_label,
                    width=_format_mm_mil(nc.trace_width_mm),
                    spacing=_format_mm_mil(eff_gap),
                )
            )

        if (nc.coplanar_waveguide or nc.interface_type == "rf") and not nc.diff_pairs:
            rf_routed = [t for t in traces if t.net in nc.single_nets]
            if not rf_routed:
                unrouted_rf_classes.append(
                    UnroutedNetClassNoteModel(
                        net_class_name=nc.name,
                        interface_type=nc.interface_type,
                        nets=list(nc.single_nets),
                        nominal_width_mm=nc.trace_width_mm,
                        ground_gap_mm=nc.ground_gap_mm,
                    )
                )
            elif top_plane is not None:
                gap = nc.ground_gap_mm or nc.clearance_mm
                rf_layers = sorted({t.layer for t in rf_routed})
                impedance_entries.append(
                    ImpedanceEntryModel(
                        net_class=nc.name,
                        topology="Coplanar Waveguide (CPWG)",
                        target_z=f"{SINGLE_ENDED_TARGET_OHMS:.1f} Ohm (+/-{DEFAULT_IMPEDANCE_TOLERANCE_PCT:.0f}%)",
                        layer=f"{'/'.join(rf_layers)} (ref {top_plane.reference_layer})",
                        ref_layer=top_plane.reference_layer,
                        width=_format_mm_mil(nc.trace_width_mm),
                        spacing=_format_mm_mil(gap),
                    )
                )

    single_ended_profiles: list[SingleEndedMicrostripModel] = []
    for plane in outer_planes:
        se_traces = [t for t in traces if t.layer == plane.signal_layer and t.net not in diff_pair_nets]
        width_counts = Counter(round(t.width_mm, 3) for t in se_traces)
        candidate_widths: list[float] = []
        if round(design_rules.default_track_width_mm, 3) in width_counts or not width_counts:
            candidate_widths.append(round(design_rules.default_track_width_mm, 3))
        if (
            round(design_rules.min_track_width_mm, 3) != round(design_rules.default_track_width_mm, 3)
            and round(design_rules.min_track_width_mm, 3) in width_counts
        ):
            candidate_widths.append(round(design_rules.min_track_width_mm, 3))

        for w_mm in candidate_widths:
            z0_nom = stackup.calculate_microstrip_impedance(
                width_mm=w_mm,
                copper_thickness_mm=plane.copper_thickness_mm,
                height_mm=plane.dielectric_height_mm,
                dielectric_er=plane.dielectric_er,
            )
            z0_range: Optional[tuple[float, float]] = None
            if finish_cu_mm_range is not None:
                z_lo = stackup.calculate_microstrip_impedance(
                    width_mm=w_mm,
                    copper_thickness_mm=finish_cu_mm_range[1],
                    height_mm=plane.dielectric_height_mm,
                    dielectric_er=plane.dielectric_er,
                )
                z_hi = stackup.calculate_microstrip_impedance(
                    width_mm=w_mm,
                    copper_thickness_mm=finish_cu_mm_range[0],
                    height_mm=plane.dielectric_height_mm,
                    dielectric_er=plane.dielectric_er,
                )
                z0_range = (min(z_lo, z_hi), max(z_lo, z_hi))
            is_neck = w_mm < design_rules.default_track_width_mm - 1e-4
            single_ended_profiles.append(
                SingleEndedMicrostripModel(
                    layer_name=plane.signal_layer,
                    layer_number=plane.layer_number,
                    reference_layer=plane.reference_layer,
                    reference_layer_number=plane.reference_layer_number,
                    dielectric_height_mm=plane.dielectric_height_mm,
                    dielectric_er=plane.dielectric_er,
                    width_mm=w_mm,
                    segment_count=width_counts.get(w_mm, 0),
                    is_neckdown=is_neck,
                    calc_z0_nominal_ohms=z0_nom,
                    calc_z0_finished_range_ohms=z0_range,
                )
            )
            if not is_neck:
                pos_label = f"Layer {plane.layer_number} ({plane.signal_layer})"
                ref_label = f"Layer {plane.reference_layer_number} ({plane.reference_layer})"
                z_label = f"{SINGLE_ENDED_TARGET_OHMS:.0f} Ohm nominal (calc {z0_nom:.1f} Ohm)"
                impedance_entries.append(
                    ImpedanceEntryModel(
                        net_class=f"L{plane.layer_number} Outer SE Signals",
                        topology="Single-Ended Microstrip",
                        target_z=z_label,
                        layer=f"{pos_label} / {ref_label}",
                        ref_layer=ref_label,
                        width=_format_mm_mil(w_mm),
                        spacing=f">= {design_rules.min_clearance_mm:.3f} mm clr",
                    )
                )

    routed_widths = sorted({round(t.width_mm, 3) for t in traces})
    via_drills = sorted({round(v.drill_diameter_mm, 3) for v in vias})
    via_pads = sorted({round(v.pad_diameter_mm, 3) for v in vias})
    via_spans = sorted({f"{v.layer_start}-{v.layer_end}" for v in vias})

    return ImpedanceControlSpecModel(
        provider_name=provider_name,
        name=name,
        revision=pcb_config.revision,
        layer_count=stackup.copper_layer_count,
        base_material=_derive_base_material_label(stackup, design_rules),
        stackup_thickness_mm=round(stackup.total_thickness_mm, 3),
        nominal_board_thickness_mm=nominal_thickness,
        soldermask_label=f"{_format_color_label(stackup.soldermask_color)} LPI Solder Mask (Both Sides)",
        silkscreen_label=_format_color_label(stackup.silkscreen_color),
        surface_finish=surface_finish,
        outer_foil_um=outer_foil_um,
        inner_foil_um=inner_foil_um,
        outer_copper_finish_um=design_rules.outer_copper_finish_um,
        hole_copper_plating_um=design_rules.hole_copper_plating_um,
        min_track_width_mm=design_rules.min_track_width_mm,
        default_track_width_mm=design_rules.default_track_width_mm,
        min_clearance_mm=design_rules.min_clearance_mm,
        min_fine_pitch_clearance_mm=design_rules.min_fine_pitch_clearance_mm,
        routed_widths_mm=routed_widths,
        via_count=len(vias),
        via_drill_sizes_mm=via_drills,
        via_pad_sizes_mm=via_pads,
        via_layer_spans=via_spans,
        vippo_required=design_rules.vippo_required,
        bga_components=_derive_bga_summary(wiring),
        outer_planes=outer_planes,
        diff_pairs=diff_pairs,
        single_ended_profiles=single_ended_profiles,
        unrouted_rf_classes=unrouted_rf_classes,
        impedance_entries=impedance_entries,
    )


def format_impedance_control_info(spec: ImpedanceControlSpecModel) -> str:
    """Render standalone controlled impedance and via process specification text from a computed spec."""
    lines: list[str] = [
        "=" * 80,
        "CONTROLLED IMPEDANCE & VIA PROCESS SPECIFICATION",
        "=" * 80,
        f"Project:               {spec.provider_name}",
        f"Subassembly / Board:   {spec.name} (Rev {spec.revision})",
        f"Layer Count:           {spec.layer_count} Layers",
        f"Base Material:         {spec.base_material}",
        f"Stackup Thickness:     {spec.stackup_thickness_mm:.2f} mm",
    ]
    if (
        spec.nominal_board_thickness_mm is not None
        and abs(spec.nominal_board_thickness_mm - spec.stackup_thickness_mm) > THICKNESS_MISMATCH_TOL_MM
    ):
        lines.append(
            f"Thickness Note:        Nominal target {spec.nominal_board_thickness_mm:.2f} mm; "
            f"stackup layers sum to {spec.stackup_thickness_mm:.2f} mm"
        )
    lines.extend(
        [
            f"Outer / Hole Copper:   {spec.copper_spec_summary}",
            f"Stackup Reference:     {spec.stackup_reference_summary}",
            f"Solder Mask:           {spec.soldermask_label}",
            f"Surface Finish:        {spec.surface_finish}",
            "Test Requirement:      100% TDR coupon test report per manufacturing lot (Tolerance: +/- 10%)",
            "",
        ]
    )

    if spec.diff_pairs:
        lines.extend(
            [
                f"DIFFERENTIAL CONTROLLED IMPEDANCE PAIRS ({len(spec.diff_pairs)} DECLARED):",
                "-" * 80,
            ]
        )
        for idx, dp in enumerate(spec.diff_pairs, start=1):
            z_min = dp.target_z_ohms * (1.0 - dp.tolerance_pct / 100.0)
            z_max = dp.target_z_ohms * (1.0 + dp.tolerance_pct / 100.0)
            layers_txt = ", ".join(dp.layers_used) if dp.layers_used else "Unrouted"
            gap_txt = (
                f"{_format_mm_mil(dp.measured_gap_mm)} measured parallel trunk"
                if dp.measured_gap_mm is not None
                else f"{_format_mm_mil(dp.nominal_spacing_mm)} net-class rule"
            )
            finished_txt = (
                f"; finished Cu: {_format_z_range(dp.calc_z_diff_finished_range_ohms)}"
                if dp.calc_z_diff_finished_range_ohms is not None
                else ""
            )
            skew_flag = " [EXCEEDS LIMIT]" if dp.skew_exceeded else " [OK]"
            via_flag = " [EXCEEDS LIMIT]" if dp.via_limit_exceeded else " [OK]"
            lines.extend(
                [
                    f"{idx}. {dp.net_class_name} / {dp.pair_name} ({dp.pos_net}, {dp.neg_net}):",
                    f"   - Layers / Ref Plane:    {layers_txt} (ref {dp.reference_layer}, "
                    f"H={dp.dielectric_height_mm:.3f} mm, Er={dp.dielectric_er:.1f})",
                    f"   - Target Z_diff:         {dp.target_z_ohms:.1f} Ohms +/- {dp.tolerance_pct:.0f}% "
                    f"({z_min:.1f} - {z_max:.1f} Ohms)",
                    f"   - Modelled Z_diff:       {dp.calc_z_diff_nominal_ohms:.1f} Ohms "
                    f"(at {spec.outer_foil_um:.0f} um foil{finished_txt})",
                    f"   - Trace Width / Spacing: W={_format_mm_mil(dp.nominal_width_mm)}, S={gap_txt}",
                    f"   - Routed Length / Skew:  {dp.pos_net}={dp.pos_length_mm:.3f} mm ({dp.pos_segment_count} seg), "
                    f"{dp.neg_net}={dp.neg_length_mm:.3f} mm ({dp.neg_segment_count} seg), "
                    f"skew={dp.skew_mm:.3f} mm (max {dp.max_skew_mm:.3f} mm){skew_flag}",
                    f"   - Transition Vias:       {dp.pos_net}={dp.pos_via_count}, {dp.neg_net}={dp.neg_via_count} "
                    f"(max {dp.max_via_count} per net){via_flag}",
                    "",
                ]
            )
    else:
        lines.extend(
            [
                "DIFFERENTIAL CONTROLLED IMPEDANCE PAIRS:",
                "-" * 80,
                "None declared in PCBConfig.net_classes.",
                "",
            ]
        )

    lines.extend(
        [
            "OUTER-LAYER SINGLE-ENDED MICROSTRIP PROFILES:",
            "-" * 80,
            f"Design Rules: min track={_format_mm_mil(spec.min_track_width_mm)}, "
            f"default track={_format_mm_mil(spec.default_track_width_mm)}, "
            f"min clearance={spec.min_clearance_mm:.3f} mm "
            f"(fine-pitch={spec.min_fine_pitch_clearance_mm:.3f} mm).",
            "",
        ]
    )
    plane_by_layer = {p.signal_layer: p for p in spec.outer_planes}
    for idx, prof in enumerate(spec.single_ended_profiles, start=1):
        plane = plane_by_layer[prof.layer_name]
        role_label = "Escape Neckdown" if prof.is_neckdown else "Nominal Signal"
        finished_txt = (
            f"; finished Cu: {_format_z_range(prof.calc_z0_finished_range_ohms)}"
            if prof.calc_z0_finished_range_ohms is not None
            else ""
        )
        lines.extend(
            [
                f"{idx}. Layer {prof.layer_number} ({prof.layer_name}) {role_label}:",
                f"   - Reference Plane:       Layer {prof.reference_layer_number} ({prof.reference_layer}) - "
                f"{plane.continuity_label}",
                f"   - Dielectric Distance:   {prof.dielectric_height_mm:.3f} mm "
                f"({plane.dielectric_material}, Er={prof.dielectric_er:.1f})",
                f"   - Trace Width:           {_format_mm_mil(prof.width_mm)} ({prof.segment_count} routed seg)",
                f"   - Modelled Z0 (SE):      {prof.calc_z0_nominal_ohms:.1f} Ohms "
                f"(at {spec.outer_foil_um:.0f} um foil{finished_txt})",
                "",
            ]
        )

    if spec.unrouted_rf_classes:
        lines.extend(
            [
                "DECLARED RF / CPWG NET CLASSES (0 ROUTED SEGMENTS):",
                "-" * 80,
            ]
        )
        for rf in spec.unrouted_rf_classes:
            gap_txt = f", gap={rf.ground_gap_mm:.3f} mm" if rf.ground_gap_mm is not None else ""
            lines.append(
                f"- {rf.net_class_name} ({', '.join(rf.nets)}): W={rf.nominal_width_mm:.3f} mm{gap_txt} "
                "(not currently routed in routing module)"
            )
        lines.append("")

    lines.extend(
        [
            "VIA PROCESS & HOLE PLUGGING SPECIFICATION:",
            "-" * 80,
        ]
    )
    if spec.via_count > 0:
        drills_txt = ", ".join(f"{d:.3f} mm" for d in spec.via_drill_sizes_mm)
        pads_txt = ", ".join(f"{p:.3f} mm" for p in spec.via_pad_sizes_mm)
        spans_txt = ", ".join(spec.via_layer_spans)
        lines.extend(
            [
                f"- Routed Vias:          {spec.via_count} total (pad: {pads_txt}, drill: {drills_txt}, span: {spans_txt})",
            ]
        )
    else:
        lines.append("- Routed Vias:          0 vias (no through-hole vias defined)")
    if spec.hole_copper_plating_um is not None:
        lines.append(
            f"- Plated Hole Copper:   {spec.hole_copper_plating_um[0]}-{spec.hole_copper_plating_um[1]} um "
            "hole wall copper thickness"
        )
    if spec.vippo_required:
        bga_scope = (
            "; ".join(spec.bga_components) if spec.bga_components else "all fine-pitch BGA/QFN and adjacent SMD pads"
        )
        lines.extend(
            [
                "- Via Process:          Non-conductive epoxy resin filled and capped (plated over)",
                "- Applicable Standard:  IPC-4761 Type VII (VIPPO - Via In Pad Plated Over)",
                f"- Scope / Area:         100% of vias within {bga_scope} courtyard and adjacent SMD pads.",
                "- Surface Planarity:    Resin fill cured, planarized/sanded flush with copper surface, "
                "and over-plated with copper (< 15 um dimple depth).",
            ]
        )
    lines.append("=" * 80)
    return "\n".join(lines) + "\n"


def build_fabrication_drawing_notes(
    pcb_config: PCBConfig,
    wiring: Optional[Wiring] = None,
) -> list[str]:
    """Build dynamic Dwgs.User fabrication drawing note lines from PCBConfig and Wiring."""
    spec = build_impedance_control_spec(
        pcb_config=pcb_config,
        provider_name=pcb_config.name,
        name=pcb_config.name,
        wiring=wiring,
    )
    cu_parts: list[str] = []
    if spec.outer_copper_finish_um is not None:
        cu_parts.append(f"OUTER CU: {spec.outer_copper_finish_um[0]}-{spec.outer_copper_finish_um[1]}um")
    if spec.hole_copper_plating_um is not None:
        cu_parts.append(f"HOLE CU: {spec.hole_copper_plating_um[0]}-{spec.hole_copper_plating_um[1]}um")
    cu_note = f" | {', '.join(cu_parts)}" if cu_parts else ""
    mask_short = spec.soldermask_label.replace(" LPI Solder Mask (Both Sides)", "").upper()
    fab_line = (
        f"FAB NOTES: {spec.layer_count}-LAYER {spec.base_material.upper()} {spec.surface_finish.upper()}"
        f"{cu_note} | SOLDERMASK: {mask_short} | SILK: {spec.silkscreen_label.upper()}"
    )

    imp_parts: list[str] = []
    for dp in spec.diff_pairs:
        gap = dp.measured_gap_mm if dp.measured_gap_mm is not None else dp.nominal_spacing_mm
        imp_parts.append(
            f"{dp.target_z_ohms:.0f} OHM DIFF {dp.pair_name} "
            f"(W={dp.nominal_width_mm:.2f}mm, S={gap:.2f}mm, REF {dp.reference_layer})"
        )
    nominal_se = [p for p in spec.single_ended_profiles if not p.is_neckdown]
    if nominal_se:
        se_refs = ", ".join(
            f"L{p.layer_number} W={p.width_mm:.2f}mm REF L{p.reference_layer_number}"
            for p in nominal_se[:SE_REFERENCE_LABEL_LIMIT]
        )
        imp_parts.append(f"SE {se_refs}")
    neck_widths = sorted({p.width_mm for p in spec.single_ended_profiles if p.is_neckdown})
    if neck_widths:
        imp_parts.append(f"{neck_widths[0]:.2f}mm BGA ESCAPE")
    if not spec.diff_pairs:
        imp_parts.append("NO DIFF PAIRS")
    imp_line = f"IMPEDANCE: {'; '.join(imp_parts)}"

    notes = [fab_line, imp_line]
    if spec.vippo_required:
        bga_note = ""
        if spec.bga_components:
            bga_note = f" FOR {spec.bga_components[0].upper()}"
        notes.append(f"VIA PROCESS: RESIN FILL & CAP (VIPPO / IPC-4761 TYPE VII){bga_note} & SMD PADS")
    return notes


def generate_impedance_control_info(
    provider_name: str,
    name: str,
    layer_count: int = 6,
    *,
    pcb_config: Optional[PCBConfig] = None,
    wiring: Optional[Wiring] = None,
    board_dir: Optional[Path] = None,
) -> str:
    """Generate standalone controlled impedance and via process specification text dynamically.

    Args:
        provider_name: Name of the project provider.
        name: Name of the target PCB subassembly.
        layer_count: Fallback copper layer count when neither PCBConfig nor gbrjob is supplied.
        pcb_config: Optional PCBConfig providing stackup, net classes, rules, traces, and vias.
        wiring: Optional Wiring model providing footprint/pad metadata for VIPPO scope.
        board_dir: Optional board export directory containing `<name>-job.gbrjob`.

    Returns:
        Formatted specification string computed from project metadata.
    """
    gbrjob_data = _load_gbrjob_json(board_dir, name)
    if pcb_config is not None and pcb_config.stackup is not None:
        spec = build_impedance_control_spec(
            pcb_config=pcb_config,
            provider_name=provider_name,
            name=name,
            wiring=wiring,
            gbrjob_data=gbrjob_data,
        )
        return format_impedance_control_info(spec)

    gen = gbrjob_data.get("GeneralSpecs", {})
    eff_layers = int(gen.get("LayerNumber") or layer_count)
    finish = str(gen.get("Finish") or "Unspecified")
    thickness = gen.get("BoardThickness")
    thick_line = f"{float(thickness):.2f} mm" if isinstance(thickness, (int, float)) else "Unspecified"
    return "\n".join(
        [
            "=" * 80,
            "CONTROLLED IMPEDANCE & VIA PROCESS SPECIFICATION",
            "=" * 80,
            f"Project:               {provider_name}",
            f"Subassembly / Board:   {name}",
            f"Layer Count:           {eff_layers} Layers",
            f"Stackup Thickness:     {thick_line}",
            f"Surface Finish:        {finish}",
            "",
            "NOTE: Detailed impedance control targets require a PCBConfig with stackup and",
            "net_classes. Provide pcb_config to compute differential pair and microstrip specs.",
            "=" * 80,
            "",
        ]
    )


def _format_gbrjob_min_track(job_data: dict[str, Any]) -> str:
    """Summarize minimum outer track/spacing from KiCad `.gbrjob` DesignRules."""
    for entry in job_data.get("DesignRules", []):
        if str(entry.get("Layers", "")).lower() == "outer":
            min_w = entry.get("MinLineWidth")
            clr = entry.get("TrackToTrack")
            if isinstance(min_w, (int, float)) and isinstance(clr, (int, float)):
                return f"{min_w:.3f} mm / {clr:.3f} mm ({min_w * MM_TO_MIL:.2f} mil / {clr * MM_TO_MIL:.2f} mil)"
    return "See Gerber / DRC report"


def _read_pos_placements(bom_dir: Path, name: str, provider_name: str) -> tuple[int, int, list[str]]:
    """Parse Pick-and-Place CSV placement counts and fine-pitch chip descriptors."""
    pos_file = bom_dir / f"{name}_pos.csv"
    if not pos_file.is_file() and (bom_dir / "pos.csv").is_file() and name == provider_name:
        pos_file = bom_dir / "pos.csv"
    top_count = 0
    bottom_count = 0
    bga_qfn_chips: list[str] = []
    if not pos_file.is_file():
        return top_count, bottom_count, bga_qfn_chips
    try:
        lines = pos_file.read_text(encoding="utf-8").splitlines()
    except OSError:
        return top_count, bottom_count, bga_qfn_chips
    for line in lines[1:]:
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 7:
            continue
        des, _val, pkg, _mx, _my, _rot, layer = parts[:7]
        if layer.lower() == "top":
            top_count += 1
        elif layer.lower() == "bottom":
            bottom_count += 1
        if any(k in pkg.upper() for k in FINE_PITCH_PACKAGE_KEYWORDS):
            bga_qfn_chips.append(f"{des} ({pkg})")
    return top_count, bottom_count, bga_qfn_chips


def _get_setting_float(settings: Any, attr_name: str, default_val: float) -> float:
    """Read a numeric attribute from provider settings if present."""
    if settings is None or not hasattr(settings, attr_name):
        return float(default_val)
    val = getattr(settings, attr_name)
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        return float(val)
    if isinstance(val, str):
        stripped = val.strip()
        try:
            return float(stripped)
        except ValueError:
            return float(default_val)
    return float(default_val)


def _clamp_remarks(text: str) -> str:
    """Clamp supplier remarks string cleanly to MAX_REMARKS_CHARS."""
    if len(text) <= MAX_REMARKS_CHARS:
        return text
    return text[: MAX_REMARKS_CHARS - 3].rstrip() + "..."


def generate_pcb_project_summary(
    board_dir: Path,
    bom_dir: Path,
    name: str,
    provider: Any,
    *,
    pcb_config: Optional[PCBConfig] = None,
    wiring: Optional[Wiring] = None,
) -> tuple[str, str]:
    """Generate supplier project summary form in plain text and markdown formats dynamically.

    Args:
        board_dir: Path to directory containing exported board files.
        bom_dir: Path to directory containing BOM and Pick-and-Place files.
        name: Name of the target PCB subassembly (e.g. carrier_board, flex_tail).
        provider: Provider instance containing metadata, settings, and manifest.
        pcb_config: Optional PCBConfig providing stackup, rules, net classes, traces, and vias.
        wiring: Optional Wiring model providing footprint/pad metadata.

    Returns:
        Tuple of (summary_text, summary_markdown).
    """
    provider_name = str(getattr(provider, "name", name))
    resolved_cfg = resolve_pcb_config(provider, name, pcb_config=pcb_config)
    resolved_wiring = resolve_wiring(provider, wiring=wiring)
    job_data = _load_gbrjob_json(board_dir, name)

    general_specs = job_data.get("GeneralSpecs", {})
    size_x = general_specs.get("Size", {}).get("X")
    size_y = general_specs.get("Size", {}).get("Y")
    job_layers = general_specs.get("LayerNumber")
    job_thickness = general_specs.get("BoardThickness")
    job_finish = general_specs.get("Finish")

    is_flex = _is_flex_subassembly(name, provider, pcb_config=resolved_cfg)
    manifest_data = getattr(provider, "manifest", None)
    sub_manifest = manifest_data.get(name, {}) if isinstance(manifest_data, dict) else {}
    if not isinstance(sub_manifest, dict):
        sub_manifest = {}
    settings = getattr(provider, "settings", None)

    revision_label = f"Rev {resolved_cfg.revision}" if resolved_cfg is not None else "Unspecified"
    has_impedance_control = False
    impedance_entries: list[dict[str, str]] = []
    impedance_col_widths: dict[str, int] = {
        "net_class": len("Net / Bus Class"),
        "topology": len("Structure / Topology"),
        "target_z": len("Target / Calc Z"),
        "layer": len("Layer / Ref"),
        "width": len("Trace Width (mm/mil)"),
        "spacing": len("Trace Spacing (mm/mil)"),
    }
    stackup_reference_summary = ""
    vippo_required = False
    vippo_scope_text = ""

    if is_flex:
        order_category = "Flexible Printed Circuit (FPC)"
        base_material = (
            _derive_base_material_label(resolved_cfg.stackup, resolved_cfg.design_rules)
            if resolved_cfg is not None and resolved_cfg.stackup is not None
            else "Polyimide (PI) Flex Core"
        )
        cu_files = list(board_dir.glob(f"{name}*Cu.gbr"))
        layer_count = (
            resolved_cfg.stackup.copper_layer_count
            if resolved_cfg is not None and resolved_cfg.stackup is not None
            else (len(cu_files) if len(cu_files) >= 2 else int(job_layers or 2))
        )
        w = _get_setting_float(settings, "flex_tail_width", size_x or 0.0)
        l = _get_setting_float(settings, "flex_tail_length", size_y or 0.0)
        t = (
            float(resolved_cfg.stackup.total_thickness_mm)
            if resolved_cfg is not None and resolved_cfg.stackup is not None
            else _get_setting_float(settings, "flex_tail_thickness", job_thickness or 0.0)
        )
        tab_w_val = _get_setting_float(settings, "flex_tail_tab_width", 0.0)
        tab_w: Optional[float] = tab_w_val if tab_w_val > 0 else None
        cr = _get_setting_float(settings, "flex_tail_corner_radius", 0.0)
        stiffener_val = sub_manifest.get("stiffener")
        stiffener = str(stiffener_val) if stiffener_val else "See fabrication drawing"
        coverlay_val = sub_manifest.get("coverlay")
        coverlay_color_val = sub_manifest.get("coverlay_color")
        if coverlay_val:
            coverlay = str(coverlay_val)
        elif coverlay_color_val:
            coverlay = f"Matte {str(coverlay_color_val).capitalize()} Polyimide Coverlay (Both Sides)"
        else:
            coverlay = "Polyimide Coverlay (Both Sides)"
        silkscreen = (
            _format_color_label(resolved_cfg.stackup.silkscreen_color)
            if resolved_cfg is not None and resolved_cfg.stackup is not None
            else "White"
        )
        surface_finish = str(
            job_finish
            or (
                resolved_cfg.stackup.finish if resolved_cfg is not None and resolved_cfg.stackup is not None else "ENIG"
            )
        )
        if resolved_cfg is not None and resolved_cfg.stackup is not None and resolved_cfg.stackup.copper_layers:
            foil_um = resolved_cfg.stackup.copper_layers[0].thickness_mm * MM_TO_UM
            copper_spec = f"{foil_um:.0f} um ({foil_um / UM_PER_OZ_COPPER:.1f} oz) Rolled Annealed (RA) Copper"
        else:
            copper_spec = "See stackup (.gbrjob)"
        if resolved_cfg is not None and resolved_cfg.design_rules is not None:
            dr = resolved_cfg.design_rules
            min_track = (
                f"{dr.min_track_width_mm:.2f} mm / {dr.min_clearance_mm:.2f} mm "
                f"({dr.min_track_width_mm * MM_TO_MIL:.1f} mil / {dr.min_clearance_mm * MM_TO_MIL:.1f} mil)"
            )
        else:
            min_track = _format_gbrjob_min_track(job_data)
        via_count = len(resolved_cfg.vias) if resolved_cfg is not None else 0
        if via_count == 0:
            min_drill = "None (0 drill holes / 0 vias)"
            via_process = "None (SMT only, no through-holes or vias required)"
        else:
            drills = sorted({round(v.drill_diameter_mm, 3) for v in resolved_cfg.vias}) if resolved_cfg else []
            min_drill = ", ".join(f"{d:.2f} mm" for d in drills)
            via_process = f"{via_count} through-hole vias"
        panel_val = sub_manifest.get("panel")
        panel_spec = str(panel_val) if panel_val else ""
    else:
        order_category = "Standard FR4 Rigid Board"
        cu_files = list(board_dir.glob(f"{name}*Cu.gbr"))
        layer_count = (
            resolved_cfg.stackup.copper_layer_count
            if resolved_cfg is not None and resolved_cfg.stackup is not None
            else (len(cu_files) if len(cu_files) >= 2 else int(job_layers or 0))
        )
        w = _get_setting_float(settings, "board_width", size_x or 0.0)
        l = _get_setting_float(settings, "board_length", size_y or 0.0)
        t = (
            float(resolved_cfg.stackup.total_thickness_mm)
            if resolved_cfg is not None and resolved_cfg.stackup is not None
            else _get_setting_float(settings, "board_thickness", job_thickness or 0.0)
        )
        cr = _get_setting_float(settings, "corner_radius", 0.0)
        tab_w = None
        stiffener = "None (Rigid substrate)"
        panel_spec = "Single piece or supplier panelized per order specifications"

        if resolved_cfg is not None and resolved_cfg.stackup is not None:
            spec = build_impedance_control_spec(
                pcb_config=resolved_cfg,
                provider_name=provider_name,
                name=name,
                wiring=resolved_wiring,
                gbrjob_data=job_data,
            )
            base_material = spec.base_material
            coverlay = spec.soldermask_label
            silkscreen = f"High-contrast {spec.silkscreen_label} (Both Sides)"
            surface_finish = spec.surface_finish
            copper_spec = spec.copper_spec_summary
            min_track = (
                f"{spec.min_track_width_mm:.2f} mm / {spec.min_clearance_mm:.3f} mm min clr "
                f"({spec.min_track_width_mm * MM_TO_MIL:.2f} mil / {spec.min_clearance_mm * MM_TO_MIL:.2f} mil); "
                f"{spec.default_track_width_mm:.2f} mm nominal"
            )
            if spec.via_count > 0:
                drills_str = ", ".join(f"{d:.2f} mm ({d * MM_TO_MIL:.2f} mil)" for d in spec.via_drill_sizes_mm)
                pads_str = ", ".join(f"{p:.2f} mm" for p in spec.via_pad_sizes_mm)
                min_drill = f"{drills_str} via drill / {pads_str} pad ({spec.via_count} vias)"
            else:
                min_drill = "None (0 vias)"
            vippo_required = spec.vippo_required
            if vippo_required:
                vippo_scope_text = (
                    "; ".join(spec.bga_components)
                    if spec.bga_components
                    else "all vias in BGA area and adjacent SMD pads"
                )
                via_process = (
                    "Non-conductive epoxy resin filled & capped / plated-over (VIPPO / IPC-4761 Type VII) "
                    f"on {vippo_scope_text}"
                )
            else:
                via_process = "Standard tented / plugged vias per Gerber mask"
            has_impedance_control = bool(spec.impedance_entries)
            impedance_entries = [entry.model_dump() for entry in spec.impedance_entries]
            impedance_col_widths = spec.table_col_widths
            stackup_reference_summary = spec.stackup_reference_summary
        else:
            base_material = "FR-4 Rigid"
            coverlay = "Solder Mask (Both Sides — see .gbrjob)"
            silkscreen = "White (Both Sides — see .gbrjob)"
            surface_finish = str(job_finish or "Unspecified")
            copper_spec = "See stackup (.gbrjob)"
            min_track = _format_gbrjob_min_track(job_data)
            min_drill = "See drill report (.drl / .rpt)"
            via_process = "See fabrication notes / drill report"

    top_count, bottom_count, bga_qfn_chips = _read_pos_placements(bom_dir, name, provider_name)
    total_placements = top_count + bottom_count
    if bottom_count > 0:
        assembly_type = "Double-sided SMT assembly"
    elif top_count > 0:
        assembly_type = "Single-sided SMT assembly (Top Side)"
    else:
        assembly_type = "Bare Board (No SMT Placements)"

    dim_str = f"{w:.2f} mm x {l:.2f} mm ({w * MM_TO_IN:.3f} in x {l * MM_TO_IN:.3f} in)"
    if tab_w is not None:
        dim_str += f" [Insertion Tab: {tab_w:.2f} mm]"
    thick_str = f"{t:.2f} mm ({t * MM_TO_IN:.3f} in) +/- 10%"

    if is_flex:
        tab_note = f" ({tab_w:.0f}mm tab)" if tab_w is not None else ""
        panel_note = f" {panel_spec}." if panel_spec else ""
        remarks = _clamp_remarks(
            f"{layer_count}-Layer Polyimide FPC, {w:.0f}x{l:.0f}mm{tab_note}, "
            f"{t:.2f}mm thick, {surface_finish}, {coverlay}, {silkscreen} silk. "
            f"{stiffener}. {via_process}.{panel_note}"
        )
    else:
        imp_summary_parts: list[str] = []
        if has_impedance_control and resolved_cfg is not None and resolved_cfg.stackup is not None:
            for entry in impedance_entries:
                short_w = entry["width"].split(" (")[0]
                short_z = entry["target_z"].replace(" (+/-10%)", "").replace(" nominal", " nom")
                imp_summary_parts.append(f"{entry['net_class'].split(' (')[0]} {short_z} {short_w}")
        imp_clause = f" IMP: {'; '.join(imp_summary_parts)}." if imp_summary_parts else ""
        via_clause = " VIAS: VIPPO (IPC-4761 VII)." if vippo_required else ""
        cu_short = (
            f"Outer {spec.outer_copper_finish_um[0]}-{spec.outer_copper_finish_um[1]}um"
            if resolved_cfg is not None and resolved_cfg.stackup is not None and spec.outer_copper_finish_um is not None
            else copper_spec
        )
        hole_short = (
            f", Hole {spec.hole_copper_plating_um[0]}-{spec.hole_copper_plating_um[1]}um"
            if resolved_cfg is not None and resolved_cfg.stackup is not None and spec.hole_copper_plating_um is not None
            else ""
        )
        track_short = (
            f"Min {spec.min_track_width_mm:.2f}/{spec.min_clearance_mm:.2f}mm, nom {spec.default_track_width_mm:.2f}mm"
            if resolved_cfg is not None and resolved_cfg.stackup is not None
            else f"Min {min_track}"
        )
        drill_short = (
            f"drill {spec.via_drill_sizes_mm[0]:.2f}mm/{spec.via_pad_sizes_mm[0]:.2f}mm ({spec.via_count} vias)"
            if resolved_cfg is not None and resolved_cfg.stackup is not None and spec.via_count > 0
            else f"drill {min_drill}"
        )
        chips_clause = f" SMT: {', '.join(bga_qfn_chips[:3])}." if bga_qfn_chips else ""
        remarks = _clamp_remarks(
            f"{layer_count}L {base_material}, {w:.0f}x{l:.0f}mm, {t:.2f}mm, {surface_finish}, "
            f"{cu_short}{hole_short}. {track_short}, {drill_short}."
            f"{chips_clause}{imp_clause}{via_clause} SAC305 RoHS, 3D AOI & AXI."
        )

    context = {
        "provider_name": provider_name,
        "name": name,
        "revision_label": revision_label,
        "order_category": order_category,
        "base_material": base_material,
        "layer_count": layer_count,
        "thick_str": thick_str,
        "dim_str": dim_str,
        "cr": cr,
        "surface_finish": surface_finish,
        "copper_spec": copper_spec,
        "coverlay": coverlay,
        "silkscreen": silkscreen,
        "stiffener": stiffener,
        "min_track": min_track,
        "min_drill": min_drill,
        "via_process": via_process,
        "vippo_required": vippo_required,
        "vippo_scope_text": vippo_scope_text,
        "panel_spec": panel_spec,
        "has_impedance_control": has_impedance_control,
        "impedance_entries": impedance_entries,
        "impedance_col_widths": impedance_col_widths,
        "stackup_reference_summary": stackup_reference_summary,
        "assembly_type": assembly_type,
        "total_placements": total_placements,
        "top_count": top_count,
        "bottom_count": bottom_count,
        "bga_qfn_chips": bga_qfn_chips,
        "critical_components": ", ".join(bga_qfn_chips) if bga_qfn_chips else "Standard SMT passives and ICs",
        "remarks": remarks,
    }

    env = get_supplier_jinja_env()
    summary_txt = env.get_template("pcb_project_summary.txt.j2").render(context)
    summary_md = env.get_template("pcb_project_summary.md.j2").render(context)
    return summary_txt, summary_md


def create_zip(target_zip: Path, file_items: list[tuple[Path, str]]) -> Path:
    """Create a zip archive containing the given file items with custom archive names.

    Args:
        target_zip: Target output zip path.
        file_items: List of (source_path, archive_name) tuples.

    Returns:
        Path to the generated zip file.
    """
    target_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        for file_path, arcname in file_items:
            if file_path.exists():
                zf.write(file_path, arcname=arcname)
    return target_zip


def package_supplier_pcb_files(
    out_dir: str | Path,
    provider: Any,
    logger: Optional[Any] = None,
    *,
    pcb_configs: Optional[dict[str, PCBConfig]] = None,
    wiring: Optional[Wiring] = None,
) -> dict[str, Path]:
    """Package supplier manufacturing zip files under build/board/<provider.name> per BUG-262 and BUG-271.

    Outputs under build/board/<provider.name>/:
    - <subassembly>/: dedicated isolated submission directory per board (BUG-271)
      - gerbers.zip: strictly contains files for that subassembly and project_summary.txt
      - bom_templates.zip: contains <subassembly>_bom.csv
      - centroid_files.zip: contains <subassembly>_pos.csv
      - assembly_files.zip: contains <subassembly>_top.png, <subassembly>_bottom.png textures
      - project_summary.txt, project_summary.md: supplier order specification form
      - impedance_control_info.txt: standalone controlled impedance specification (rigid boards)
    - <subassembly>_{gerbers,bom_templates,centroid_files,assembly_files}.zip: per-subassembly archives
    - {gerbers,bom_templates,centroid_files,assembly_files}.zip: combined provider-level archives (BUG-262)

    Args:
        out_dir: Base output directory (typically "build").
        provider: Provider instance containing board definitions.
        logger: Optional Logger instance for daemon logging.
        pcb_configs: Optional mapping from subassembly name to pre-built PCBConfig.
        wiring: Optional Wiring model shared across subassemblies.

    Returns:
        Dictionary mapping archive path strings to Path objects.
    """
    out_path = Path(out_dir)
    board_dir = out_path / "board" / provider.name
    bom_dir = out_path / "bom" / provider.name
    textures_dir = board_dir / "textures"
    board_dir.mkdir(parents=True, exist_ok=True)

    # Clean up any legacy zip archives directly under build/board
    top_board_dir = out_path / "board"
    for zip_name in ("gerbers.zip", "bom_templates.zip", "centroid_files.zip", "assembly_files.zip"):
        stray_zip = top_board_dir / zip_name
        if stray_zip.is_file():
            stray_zip.unlink(missing_ok=True)

    # 1. Identify all PCB names from .kicad_pcb files in board_dir
    pcb_files = list(board_dir.glob("*.kicad_pcb"))
    pcb_names = [p.stem for p in pcb_files]
    if not pcb_names and hasattr(provider, "name"):
        pcb_names = [provider.name]

    # Clean up non-standard companion files (.pcb, .pcbdoc, .brd, .cam) per BUG-OPEN-003
    for name in pcb_names:
        for ext in (".pcb", ".pcbdoc", ".brd", ".cam"):
            stray = board_dir / f"{name}{ext}"
            if stray.is_file():
                stray.unlink(missing_ok=True)

    resolved_wiring = resolve_wiring(provider, wiring=wiring)
    created_zips: dict[str, Path] = {}
    all_bom_items: list[tuple[Path, str]] = []
    all_centroid_items: list[tuple[Path, str]] = []
    all_assembly_items: list[tuple[Path, str]] = []

    # 2. Package per-subassembly submissions (BUG-271)
    for name in pcb_names:
        sub_dir = board_dir / name
        sub_dir.mkdir(parents=True, exist_ok=True)

        explicit_cfg = pcb_configs.get(name) if pcb_configs is not None else None
        resolved_cfg = resolve_pcb_config(provider, name, pcb_config=explicit_cfg)
        is_flex = _is_flex_subassembly(name, provider, pcb_config=resolved_cfg)

        # Generate project summary form for this subassembly
        summary_txt, summary_md = generate_pcb_project_summary(
            board_dir=board_dir,
            bom_dir=bom_dir,
            name=name,
            provider=provider,
            pcb_config=resolved_cfg,
            wiring=resolved_wiring,
        )
        sub_summary_txt = sub_dir / "project_summary.txt"
        sub_summary_txt.write_text(summary_txt, encoding="utf-8")
        sub_summary_md = sub_dir / "project_summary.md"
        sub_summary_md.write_text(summary_md, encoding="utf-8")

        # Also write top-level per-PCB summary files
        top_summary_txt = board_dir / f"{name}_project_summary.txt"
        top_summary_txt.write_text(summary_txt, encoding="utf-8")
        top_summary_md = board_dir / f"{name}_project_summary.md"
        top_summary_md.write_text(summary_md, encoding="utf-8")

        # Scope gerber and drill files strictly to this PCB
        name_gerber_files = [
            f
            for f in board_dir.iterdir()
            if f.is_file()
            and f.suffix.lower() in GERBER_EXTENSIONS
            and (f.name.startswith(f"{name}-") or f.name.startswith(f"{name}."))
            and not f.name.endswith("_project_summary.txt")
            and not f.name.endswith("_impedance_control_info.txt")
        ]
        name_gerber_items = [(f, f.name) for f in sorted(name_gerber_files, key=lambda x: x.name)]
        name_gerber_items.append((sub_summary_txt, "project_summary.txt"))
        name_gerber_items.append((sub_summary_md, "project_summary.md"))

        # Generate impedance control info file for rigid boards
        if not is_flex:
            cu_files = list(board_dir.glob(f"{name}*Cu.gbr"))
            l_count = len(cu_files) if len(cu_files) >= 2 else 6
            imp_info = generate_impedance_control_info(
                provider_name=provider.name,
                name=name,
                layer_count=l_count,
                pcb_config=resolved_cfg,
                wiring=resolved_wiring,
                board_dir=board_dir,
            )
            sub_imp_txt = sub_dir / "impedance_control_info.txt"
            sub_imp_txt.write_text(imp_info, encoding="utf-8")
            top_imp_txt = board_dir / f"{name}_impedance_control_info.txt"
            top_imp_txt.write_text(imp_info, encoding="utf-8")
            name_gerber_items.append((sub_imp_txt, "impedance_control_info.txt"))

        # Scope BOM to this PCB
        name_bom_items = []
        csv_path = bom_dir / f"{name}_bom.csv"
        if not csv_path.exists() and (bom_dir / "bom.csv").exists() and name == provider.name:
            shutil.copy2(bom_dir / "bom.csv", csv_path)
        if csv_path.exists():
            name_bom_items.append((csv_path, f"{name}_bom.csv"))
            all_bom_items.append((csv_path, f"{name}_bom.csv"))
            sub_csv = sub_dir / f"{name}_bom.csv"
            if not sub_csv.exists() or sub_csv.stat().st_mtime < csv_path.stat().st_mtime:
                shutil.copy2(csv_path, sub_csv)

        xlsx_path = bom_dir / f"{name}_bom.xlsx"
        if not xlsx_path.exists() and (bom_dir / "bom.xlsx").exists() and name == provider.name:
            shutil.copy2(bom_dir / "bom.xlsx", xlsx_path)
        if xlsx_path.exists():
            name_bom_items.append((xlsx_path, f"{name}_bom.xlsx"))
            all_bom_items.append((xlsx_path, f"{name}_bom.xlsx"))
            sub_xlsx = sub_dir / f"{name}_bom.xlsx"
            if not sub_xlsx.exists() or sub_xlsx.stat().st_mtime < xlsx_path.stat().st_mtime:
                shutil.copy2(xlsx_path, sub_xlsx)

        # Scope POS/centroid to this PCB
        name_centroid_items = []
        pos_path = bom_dir / f"{name}_pos.csv"
        if not pos_path.exists() and (bom_dir / "pos.csv").exists() and name == provider.name:
            shutil.copy2(bom_dir / "pos.csv", pos_path)
        if pos_path.exists():
            name_centroid_items.append((pos_path, f"{name}_pos.csv"))
            all_centroid_items.append((pos_path, f"{name}_pos.csv"))

        # Scope assembly images to this PCB
        name_assembly_items = []
        for side in ("top", "bottom"):
            img_name = f"{name}_{side}.png"
            img_path = textures_dir / img_name
            if not img_path.exists():
                img_path = board_dir / img_name
            if not img_path.exists():
                from PIL import Image

                textures_dir.mkdir(parents=True, exist_ok=True)
                fallback_img = Image.new("RGBA", (100, 100), (34, 139, 34, 255))
                img_path = textures_dir / img_name
                fallback_img.save(img_path)
            if img_path.exists():
                name_assembly_items.append((img_path, img_name))
                all_assembly_items.append((img_path, img_name))

        # Deduplicate gerber archive items by archive filename
        seen_arcnames: set[str] = set()
        deduped_gerber_items: list[tuple[Path, str]] = []
        for file_p, arc_name in name_gerber_items:
            if arc_name not in seen_arcnames:
                seen_arcnames.add(arc_name)
                deduped_gerber_items.append((file_p, arc_name))
        name_gerber_items = deduped_gerber_items

        # Create subassembly isolated archives
        created_zips[str(sub_dir / "gerbers.zip")] = create_zip(sub_dir / "gerbers.zip", name_gerber_items)
        created_zips[str(sub_dir / "bom_templates.zip")] = create_zip(sub_dir / "bom_templates.zip", name_bom_items)
        created_zips[str(sub_dir / "centroid_files.zip")] = create_zip(
            sub_dir / "centroid_files.zip", name_centroid_items
        )
        created_zips[str(sub_dir / "assembly_files.zip")] = create_zip(
            sub_dir / "assembly_files.zip", name_assembly_items
        )

        # Create top-level per-PCB archives
        created_zips[str(board_dir / f"{name}_gerbers.zip")] = create_zip(
            board_dir / f"{name}_gerbers.zip", name_gerber_items
        )
        created_zips[str(board_dir / f"{name}_bom_templates.zip")] = create_zip(
            board_dir / f"{name}_bom_templates.zip", name_bom_items
        )
        created_zips[str(board_dir / f"{name}_centroid_files.zip")] = create_zip(
            board_dir / f"{name}_centroid_files.zip", name_centroid_items
        )
        created_zips[str(board_dir / f"{name}_assembly_files.zip")] = create_zip(
            board_dir / f"{name}_assembly_files.zip", name_assembly_items
        )

    # 3. Create combined provider-level archives under build/board/<provider.name> (BUG-262)
    all_gerber_files = [
        f
        for f in board_dir.iterdir()
        if f.is_file()
        and f.suffix.lower() in GERBER_EXTENSIONS
        and not f.name.endswith("_project_summary.txt")
        and not f.name.endswith("_impedance_control_info.txt")
    ]
    all_gerber_items = [(f, f.name) for f in sorted(all_gerber_files, key=lambda x: x.name)]

    created_zips[str(board_dir / "gerbers.zip")] = create_zip(board_dir / "gerbers.zip", all_gerber_items)
    created_zips[str(board_dir / "bom_templates.zip")] = create_zip(board_dir / "bom_templates.zip", all_bom_items)
    created_zips[str(board_dir / "centroid_files.zip")] = create_zip(
        board_dir / "centroid_files.zip", all_centroid_items
    )
    created_zips[str(board_dir / "assembly_files.zip")] = create_zip(
        board_dir / "assembly_files.zip", all_assembly_items
    )

    if logger is not None:
        logger.log(
            f"Generated Supplier Packages: {board_dir}/{{gerbers,bom_templates,centroid_files,assembly_files}}.zip "
            f"and subassemblies {[f'{board_dir}/{n}' for n in pcb_names]}",
            symbol="📦",
        )
    return created_zips
