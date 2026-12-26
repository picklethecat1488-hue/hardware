"""Design rule checking (DRC) engine for high-speed differential signals, stackup impedance, and flex rules."""

import math
from collections import defaultdict
from dataclasses import dataclass, field
from enum import StrEnum
from typing import List, Optional, Tuple, Dict, Any, Union
from model.pcb import (
    PCBConfig,
    StackupModel,
    DifferentialPairModel,
    NetClassModel,
    FlexZoneModel,
    LayerType,
    BoardType,
    SchematicLayoutModel,
)
from provider.geometry_utils import point_in_polygon
from provider.pcb.footprint import is_footprint_bottom, transform_footprint_pin
from provider.schematic import GROUND_NET_NAMES, POWER_NET_NAMES

_point_in_polygon = point_in_polygon


def _dist_point_to_segment(
    p: Tuple[float, float],
    a: Tuple[float, float],
    b: Tuple[float, float],
) -> float:
    """Compute the shortest Euclidean distance from a 2D point p to line segment (a, b)."""
    dx = b[0] - a[0]
    dy = b[1] - a[1]
    seg_len_sq = dx * dx + dy * dy
    if seg_len_sq < 1e-12:
        return math.hypot(p[0] - a[0], p[1] - a[1])
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / seg_len_sq))
    proj_x = a[0] + t * dx
    proj_y = a[1] + t * dy
    return math.hypot(p[0] - proj_x, p[1] - proj_y)


def _segments_intersect(
    p0: Tuple[float, float],
    p1: Tuple[float, float],
    q0: Tuple[float, float],
    q1: Tuple[float, float],
) -> bool:
    """Determine whether two 2D line segments (p0, p1) and (q0, q1) intersect."""

    def ccw(a: Tuple[float, float], b: Tuple[float, float], c: Tuple[float, float]) -> float:
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    d1 = ccw(p0, p1, q0)
    d2 = ccw(p0, p1, q1)
    d3 = ccw(q0, q1, p0)
    d4 = ccw(q0, q1, p1)

    if ((d1 > 1e-9 and d2 < -1e-9) or (d1 < -1e-9 and d2 > 1e-9)) and (
        (d3 > 1e-9 and d4 < -1e-9) or (d3 < -1e-9 and d4 > 1e-9)
    ):
        return True

    # Check collinear or touching endpoints
    for pt, seg_a, seg_b in [(q0, p0, p1), (q1, p0, p1), (p0, q0, q1), (p1, q0, q1)]:
        if _dist_point_to_segment(pt, seg_a, seg_b) < 1e-6:
            return True
    return False


def _dist_segment_to_segment(
    p0: Tuple[float, float],
    p1: Tuple[float, float],
    q0: Tuple[float, float],
    q1: Tuple[float, float],
) -> float:
    """Compute the minimum Euclidean distance between two 2D line segments."""
    if _segments_intersect(p0, p1, q0, q1):
        return 0.0
    return min(
        _dist_point_to_segment(p0, q0, q1),
        _dist_point_to_segment(p1, q0, q1),
        _dist_point_to_segment(q0, p0, p1),
        _dist_point_to_segment(q1, p0, p1),
    )


def _dist_segment_to_polygon(
    p0: Tuple[float, float],
    p1: Tuple[float, float],
    poly: List[Tuple[float, float]],
) -> float:
    """Compute shortest Euclidean distance from segment (p0, p1) to polygon poly."""
    n = len(poly)
    if n == 0:
        return float("inf")
    # Check if either endpoint is inside the polygon
    for px, py in (p0, p1):
        inside = False
        for i in range(n):
            q1x, q1y = poly[i]
            q2x, q2y = poly[(i + 1) % n]
            if ((q1y > py) != (q2y > py)) and (px < (q2x - q1x) * (py - q1y) / (q2y - q1y + 1e-12) + q1x):
                inside = not inside
        if inside:
            return 0.0

    min_dist = float("inf")
    for i in range(n):
        q0 = poly[i]
        q1_pt = poly[(i + 1) % n]
        d = _dist_segment_to_segment(p0, p1, q0, q1_pt)
        if d < min_dist:
            min_dist = d
            if min_dist == 0.0:
                break
    return min_dist


def _get_pin_absolute_pos(fp: Any, pin: Any) -> Tuple[float, float]:
    """Compute absolute (x, y) coordinates for a footprint pin with B.Cu mirroring and KiCad Y-down rotation."""
    rot_deg = fp.rotation[2] if hasattr(fp, "rotation") and len(fp.rotation) >= 3 else 0.0
    rx, ry = transform_footprint_pin(pin.position[0], pin.position[1], rot_deg, is_bottom=is_footprint_bottom(fp))
    return (fp.position[0] + rx, fp.position[1] + ry)


class DRCSeverity(StrEnum):
    """Severity classification for DRC violations."""

    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


class DRCRuleName(StrEnum):
    """Enumeration of standard Design Rule Checking (DRC) rule identifiers."""

    MIN_TRACE_WIDTH = "MIN_TRACE_WIDTH"
    MIN_ANNULAR_RING = "MIN_ANNULAR_RING"
    DIFF_IMPEDANCE_MISMATCH = "DIFF_IMPEDANCE_MISMATCH"
    RF_CPWG_IMPEDANCE_MISMATCH = "RF_CPWG_IMPEDANCE_MISMATCH"
    DISPLAY_IMPEDANCE_TARGET_INVALID = "DISPLAY_IMPEDANCE_TARGET_INVALID"
    INTRA_PAIR_SKEW_EXCEEDED = "INTRA_PAIR_SKEW_EXCEEDED"
    DIFFERENTIAL_SKEW_COMPLIANT = "DIFFERENTIAL_SKEW_COMPLIANT"
    INTER_PAIR_SKEW_EXCEEDED = "INTER_PAIR_SKEW_EXCEEDED"
    MAX_VIA_COUNT_EXCEEDED = "MAX_VIA_COUNT_EXCEEDED"
    RETURN_PATH_GND_STITCH_MISSING = "RETURN_PATH_GND_STITCH_MISSING"
    FLEX_BEND_RADIUS_TOO_TIGHT = "FLEX_BEND_RADIUS_TOO_TIGHT"
    FLEX_DYNAMIC_BEND_WARNING = "FLEX_DYNAMIC_BEND_WARNING"
    FLEX_DYNAMIC_BEND_COMPLIANT = "FLEX_DYNAMIC_BEND_COMPLIANT"
    BOUNDARY_CONTAINMENT_ERROR = "BOUNDARY_CONTAINMENT_ERROR"
    BOUNDARY_CLEARANCE_VIOLATION = "BOUNDARY_CLEARANCE_VIOLATION"
    TRACE_OUTSIDE_BOARD_BOUNDARY = "TRACE_OUTSIDE_BOARD_BOUNDARY"
    VIA_OUTSIDE_BOARD_BOUNDARY = "VIA_OUTSIDE_BOARD_BOUNDARY"
    TEST_POINT_OUTSIDE_BOARD_BOUNDARY = "TEST_POINT_OUTSIDE_BOARD_BOUNDARY"
    SINGLE_PIN_NET = "SINGLE_PIN_NET"
    SHORT_CIRCUIT_DETECTED = "SHORT_CIRCUIT_DETECTED"
    PIN_NAME_MISMATCH = "PIN_NAME_MISMATCH"
    SIGNAL_NAME_MISMATCH = "SIGNAL_NAME_MISMATCH"
    UNROUTED_NET_AIRWIRE = "UNROUTED_NET_AIRWIRE"
    DANGLING_COMPONENT = "DANGLING_COMPONENT"
    DISCONNECTED_TEST_POINT_AIRWIRE = "DISCONNECTED_TEST_POINT_AIRWIRE"
    PIN_NOT_CONNECTED_TO_PLANE = "PIN_NOT_CONNECTED_TO_PLANE"
    PIN_NOT_CONNECTED_TO_TRACE = "PIN_NOT_CONNECTED_TO_TRACE"
    NET_ROUTING_INCOMPLETE = "NET_ROUTING_INCOMPLETE"
    DISCONNECTED_TRACE_SEGMENT = "DISCONNECTED_TRACE_SEGMENT"
    DISCONNECTED_VIA = "DISCONNECTED_VIA"
    TEST_POINT_DISCONNECTED = "TEST_POINT_DISCONNECTED"
    MOUNTING_HOLE_DISCONNECTED = "MOUNTING_HOLE_DISCONNECTED"
    VIA_DRILL_HOLE_COLLISION = "VIA_DRILL_HOLE_COLLISION"
    PAD_DRILL_HOLE_COLLISION = "PAD_DRILL_HOLE_COLLISION"
    TRACE_SHORT_CIRCUIT = "TRACE_SHORT_CIRCUIT"
    CLEARANCE_VIOLATION = "CLEARANCE_VIOLATION"
    VIA_TRACE_COLLISION = "VIA_TRACE_COLLISION"
    TEST_POINT_TRACE_COLLISION = "TEST_POINT_TRACE_COLLISION"
    TEST_POINT_PAD_COLLISION = "TEST_POINT_PAD_COLLISION"
    SILKSCREEN_PAD_OVERLAP = "SILKSCREEN_PAD_OVERLAP"
    ANTENNA_TRACE_DETECTED = "ANTENNA_TRACE_DETECTED"
    SCHEMATIC_SYMBOL_OVERLAP = "SCHEMATIC_SYMBOL_OVERLAP"
    SCHEMATIC_TEXT_COLLISION = "SCHEMATIC_TEXT_COLLISION"
    SCHEMATIC_UNCONNECTED_PIN = "SCHEMATIC_UNCONNECTED_PIN"
    SCHEMATIC_NET_ANTENNA = "SCHEMATIC_NET_ANTENNA"
    SCHEMATIC_PAGE_TRANSITION_MISSING = "SCHEMATIC_PAGE_TRANSITION_MISSING"
    SCHEMATIC_DANGLING_COMPONENT = "SCHEMATIC_DANGLING_COMPONENT"
    SCHEMATIC_PAGE_BOUNDARY_EXCEEDED = "SCHEMATIC_PAGE_BOUNDARY_EXCEEDED"
    SCHEMATIC_TITLE_BLOCK_COLLISION = "SCHEMATIC_TITLE_BLOCK_COLLISION"
    SCHEMATIC_HEADER_COLLISION = "SCHEMATIC_HEADER_COLLISION"
    SCHEMATIC_UNCONNECTED_COMPONENT = "SCHEMATIC_UNCONNECTED_COMPONENT"
    SCHEMATIC_WIRE_COLLINEAR_OVERLAP = "SCHEMATIC_WIRE_COLLINEAR_OVERLAP"
    SCHEMATIC_DISCONNECTED_PASSIVE = "SCHEMATIC_DISCONNECTED_PASSIVE"
    FOOTPRINT_PROVENANCE_MISSING = "FOOTPRINT_PROVENANCE_MISSING"
    FOOTPRINT_UNVERIFIED_FALLBACK = "FOOTPRINT_UNVERIFIED_FALLBACK"
    FOOTPRINT_LIBRARY_DRIFT = "FOOTPRINT_LIBRARY_DRIFT"
    FOOTPRINT_PIN_PARITY_MISMATCH = "FOOTPRINT_PIN_PARITY_MISMATCH"
    FOOTPRINT_GEOMETRY_INVALID = "FOOTPRINT_GEOMETRY_INVALID"
    SYMBOL_FOOTPRINT_PARITY_MISMATCH = "SYMBOL_FOOTPRINT_PARITY_MISMATCH"
    NC_RSVD_PIN_CONNECTED = "NC_RSVD_PIN_CONNECTED"


@dataclass
class DRCViolation:
    """Represents a specific design constraint violation."""

    rule_name: Union[DRCRuleName, str]
    severity: DRCSeverity
    net_or_zone: str
    description: str
    actual_value: Optional[float] = None
    expected_range: Optional[Tuple[float, float]] = None
    location: Optional[Tuple[float, float, float]] = None

    def __str__(self) -> str:
        """Format the violation as a human-readable string."""
        expected = f" (expected {self.expected_range[0]} to {self.expected_range[1]})" if self.expected_range else ""
        actual = f" [actual: {self.actual_value:.4f}]" if self.actual_value is not None else ""
        loc = f" at ({self.location[0]:.2f}, {self.location[1]:.2f})" if self.location else ""
        return f"[{self.severity.upper()}] {self.rule_name} on '{self.net_or_zone}'{loc}: {self.description}{actual}{expected}"


class DRCViolationCollection(List[DRCViolation]):
    """Custom collection for DRC violations providing structured helper factory methods."""

    def add_violation(
        self,
        rule_name: Union[DRCRuleName, str],
        severity: DRCSeverity,
        net_or_zone: str,
        description: str,
        actual_value: Optional[float] = None,
        expected_range: Optional[Tuple[float, float]] = None,
        location: Optional[Tuple[float, float, float]] = None,
    ) -> DRCViolation:
        """Construct and append a DRC violation to the collection."""
        v = DRCViolation(
            rule_name=rule_name,
            severity=severity,
            net_or_zone=net_or_zone,
            description=description,
            actual_value=actual_value,
            expected_range=expected_range,
            location=location,
        )
        self.append(v)
        return v

    def add_error(
        self,
        rule_name: Union[DRCRuleName, str],
        net_or_zone: str,
        description: str,
        actual_value: Optional[float] = None,
        expected_range: Optional[Tuple[float, float]] = None,
        location: Optional[Tuple[float, float, float]] = None,
    ) -> DRCViolation:
        """Construct and append an ERROR DRC violation."""
        return self.add_violation(
            rule_name=rule_name,
            severity=DRCSeverity.ERROR,
            net_or_zone=net_or_zone,
            description=description,
            actual_value=actual_value,
            expected_range=expected_range,
            location=location,
        )

    def add_warning(
        self,
        rule_name: Union[DRCRuleName, str],
        net_or_zone: str,
        description: str,
        actual_value: Optional[float] = None,
        expected_range: Optional[Tuple[float, float]] = None,
        location: Optional[Tuple[float, float, float]] = None,
    ) -> DRCViolation:
        """Construct and append a WARNING DRC violation."""
        return self.add_violation(
            rule_name=rule_name,
            severity=DRCSeverity.WARNING,
            net_or_zone=net_or_zone,
            description=description,
            actual_value=actual_value,
            expected_range=expected_range,
            location=location,
        )

    def add_info(
        self,
        rule_name: Union[DRCRuleName, str],
        net_or_zone: str,
        description: str,
        actual_value: Optional[float] = None,
        expected_range: Optional[Tuple[float, float]] = None,
        location: Optional[Tuple[float, float, float]] = None,
    ) -> DRCViolation:
        """Construct and append an INFO DRC violation."""
        return self.add_violation(
            rule_name=rule_name,
            severity=DRCSeverity.INFO,
            net_or_zone=net_or_zone,
            description=description,
            actual_value=actual_value,
            expected_range=expected_range,
            location=location,
        )

    def add_boundary_violation(
        self,
        rule_name: Union[DRCRuleName, str],
        net_or_zone: str,
        element_name: str,
        x: float,
        y: float,
        is_outline: bool = False,
    ) -> DRCViolation:
        """Construct and append a boundary containment violation."""
        boundary_type = "CAD board boundary outline" if is_outline else "board envelope"
        description = f"{element_name} at ({x:.2f}, {y:.2f}) is outside {boundary_type}"
        return self.add_error(
            rule_name=rule_name,
            net_or_zone=net_or_zone,
            description=description,
            location=(x, y, 0.0),
        )

    def add_clearance_violation(
        self,
        rule_name: Union[DRCRuleName, str],
        net_or_zone: str,
        description: str,
        actual_distance: float,
        min_clearance: float,
        location: Optional[Tuple[float, float, float]] = None,
    ) -> DRCViolation:
        """Construct and append a clearance distance violation."""
        return self.add_error(
            rule_name=rule_name,
            net_or_zone=net_or_zone,
            description=description,
            actual_value=actual_distance,
            expected_range=(min_clearance, float("inf")),
            location=location,
        )

    def add_continuity_violation(
        self,
        rule_name: Union[DRCRuleName, str],
        net_or_zone: str,
        description: str,
        severity: DRCSeverity = DRCSeverity.ERROR,
        location: Optional[Tuple[float, float, float]] = None,
    ) -> DRCViolation:
        """Construct and append a netlist or routing continuity violation."""
        return self.add_violation(
            rule_name=rule_name,
            severity=severity,
            net_or_zone=net_or_zone,
            description=description,
            location=location,
        )

    @property
    def errors(self) -> List[DRCViolation]:
        """Return all violations with ERROR severity."""
        return [v for v in self if v.severity == DRCSeverity.ERROR]

    @property
    def warnings(self) -> List[DRCViolation]:
        """Return all violations with WARNING severity."""
        return [v for v in self if v.severity == DRCSeverity.WARNING]

    @property
    def infos(self) -> List[DRCViolation]:
        """Return all violations with INFO severity."""
        return [v for v in self if v.severity == DRCSeverity.INFO]


@dataclass
class DRCReport:
    """Collection of DRC violations and overall constraint conformance status."""

    passed: bool
    violations: DRCViolationCollection = field(default_factory=DRCViolationCollection)
    metadata: Dict[str, Any] = field(default_factory=dict)

    @property
    def error_count(self) -> int:
        """Count total errors."""
        return sum(1 for v in self.violations if v.severity == DRCSeverity.ERROR)

    @property
    def warning_count(self) -> int:
        """Count total warnings."""
        return sum(1 for v in self.violations if v.severity == DRCSeverity.WARNING)

    @property
    def info_count(self) -> int:
        """Count total informational notifications."""
        return sum(1 for v in self.violations if v.severity == DRCSeverity.INFO)

    def summary(self) -> str:
        """Return a formatted text summary of the DRC audit."""
        status = "PASSED" if self.passed else "FAILED"
        lines = [
            f"=== PCB Design Rule Check (DRC) Report: {status} ===",
            f"Total Errors: {self.error_count}, Total Warnings: {self.warning_count}, Total Info: {self.info_count}",
        ]
        for v in self.violations:
            lines.append(f"  * {v}")
        return "\n".join(lines)


class PCBDesignRulesChecker:
    """Audits PCB designs against high-speed signal integrity, impedance, and flex mechanical constraints."""

    def __init__(self, config: PCBConfig):
        """Initialize the checker with the board configuration."""
        self.config = config
        self.is_flex = (
            (getattr(self.config, "name", "") == "flex_tail")
            or (getattr(self.config, "shape_ref", "") == "flex_tail")
            or (getattr(self.config, "board_type", None) == BoardType.FLEX)
        )

    def get_footprints_for_board(self, wiring: Any) -> List[Any]:
        """Filter footprints belonging specifically to this board target."""
        if not wiring or not hasattr(wiring, "footprints"):
            return []
        fps = list(wiring.footprints)
        target_ref = getattr(self.config, "shape_ref", None)
        if target_ref:
            return [
                fp
                for fp in fps
                if getattr(fp, "shape_ref", None) == target_ref
                or (not getattr(fp, "shape_ref", None) and not self.is_flex)
            ]
        return [fp for fp in fps if not self.is_flex or getattr(fp, "shape_ref", None)]

    def check_all(
        self,
        net_lengths_mm: Optional[Dict[str, float]] = None,
        via_locations: Optional[Dict[str, List[Tuple[float, float, str, str]]]] = None,
        gnd_via_locations: Optional[List[Tuple[float, float]]] = None,
        wiring: Optional[Any] = None,
        outline_polygon: Optional[List[Tuple[float, float]]] = None,
    ) -> DRCReport:
        """Run all DRC checks and return a unified DRCReport.

        Args:
            net_lengths_mm: Optional mapping of net names to routed conductor physical lengths in mm.
            via_locations: Optional mapping of net name to list of (x, y, from_layer, to_layer) vias.
            gnd_via_locations: Optional list of (x, y) coordinates of ground return stitching vias.
            wiring: Optional Wiring model to check component boundary placement and netlist connectivity.
            outline_polygon: Optional list of (x, y) vertices defining board outline from CAD.

        Returns:
            DRCReport detailing all passed/failed constraints.
        """
        violations = DRCViolationCollection()

        # 1. Stackup impedance verification (differential, CPWG RF, display)
        violations.extend(self.check_impedances())

        # 2. High-speed skew and length matching checks
        if net_lengths_mm:
            violations.extend(self.check_differential_skews(net_lengths_mm))

        # 3. High-speed via count and return path ground stitching checks
        if via_locations:
            violations.extend(self.check_via_rules(via_locations, gnd_via_locations or []))

        # 4. Flexible PCB mechanical bend radius checks
        violations.extend(self.check_flex_rules())

        # 5. Boundary containment check (footprints, traces, vias, test points)
        fps = self.get_footprints_for_board(wiring)
        violations.extend(self.check_boundary_containment(fps, outline_polygon))

        # 6. Netlist connectivity validation
        if wiring and hasattr(wiring, "nets"):
            violations.extend(self.check_netlist_connectivity(wiring))

        # 7. Routing completeness validation (traces, airwires, dangling components)
        if wiring:
            violations.extend(self.check_routing_connectivity(wiring))

        # 8. Physical clearance and overlap validation (pads, vias, drill holes)
        violations.extend(self.check_clearances_and_overlaps(wiring))

        # 9. Antenna and dangling trace validation
        if wiring:
            violations.extend(self.check_antennae(wiring))

        # 10. Schematic design rule checks (symbol overlaps, dangling components, page transitions, antennas)
        if self.config.schematic_sheets and wiring:
            violations.extend(self.check_schematic(wiring))

        # 11. Via boundary and multi-layer connectivity checks
        violations.extend(self.check_via_connectivity(wiring))

        # 12. Library-first footprint provenance, geometry, and symbol/pin parity checks
        if wiring and hasattr(wiring, "footprints") and hasattr(wiring, "nets"):
            violations.extend(self.check_footprints_and_symbols(wiring))

        passed = not any(v.severity == DRCSeverity.ERROR for v in violations)
        return DRCReport(passed=passed, violations=violations)

    def check_footprints_and_symbols(
        self,
        wiring: Any,
        symbols: Optional[Dict[str, Any]] = None,
    ) -> List[DRCViolation]:
        """Validate footprint provenance, library SHA-256 freshness, geometry, and symbol parity."""
        from provider.pcb.footprint_drc import validate_footprints_and_symbols

        return validate_footprints_and_symbols(
            footprints=self.get_footprints_for_board(wiring),
            nets=getattr(wiring, "nets", []),
            rule_names=DRCRuleName,
            severity_cls=DRCSeverity,
            violation_cls=DRCViolation,
            symbols=symbols,
        )

    def check_impedances(self) -> List[DRCViolation]:
        """Verify that differential net classes meet their target characteristic impedances."""
        violations = []
        stackup = self.config.stackup

        for net_class in self.config.net_classes:
            w = net_class.trace_width_mm
            w_via = net_class.via_dia_mm

            # Check track width manufacturability (minimum 0.075mm / 3mil standard)
            if w < 0.075:
                violations.append(
                    DRCViolation(
                        rule_name="MIN_TRACE_WIDTH",
                        severity=DRCSeverity.ERROR,
                        net_or_zone=net_class.name,
                        description=f"Trace width {w:.3f}mm is below fab minimum (0.075mm)",
                        actual_value=w,
                        expected_range=(0.075, 5.0),
                    )
                )

            # Check via annular ring manufacturability
            annular_ring = (w_via - net_class.via_drill_mm) / 2.0
            if annular_ring < 0.100 - 1e-6:
                violations.append(
                    DRCViolation(
                        rule_name="MIN_ANNULAR_RING",
                        severity=DRCSeverity.ERROR,
                        net_or_zone=net_class.name,
                        description=f"Via annular ring {annular_ring:.3f}mm is below standard minimum (0.100mm)",
                        actual_value=annular_ring,
                        expected_range=(0.100, 1.0),
                    )
                )

            # Audit each differential pair
            for diff_pair in net_class.diff_pairs:
                target_z = diff_pair.target_impedance_ohms
                tol_pct = diff_pair.impedance_tolerance_percent
                z_min = target_z * (1.0 - tol_pct / 100.0)
                z_max = target_z * (1.0 + tol_pct / 100.0)

                # Microstrip surface impedance (L1 / F.Cu)
                copper_t = stackup.copper_layers[0].thickness_mm
                ref_layer, h_dielectric, er = stackup.get_reference_plane(stackup.copper_layers[0].name)
                s = net_class.clearance_mm  # Pair intra-spacing

                z_diff = stackup.calculate_differential_microstrip_impedance(
                    width_mm=w,
                    spacing_mm=s,
                    copper_thickness_mm=copper_t,
                    height_mm=h_dielectric,
                    dielectric_er=er,
                )

                if not (z_min <= z_diff <= z_max):
                    violations.append(
                        DRCViolation(
                            rule_name="DIFF_IMPEDANCE_MISMATCH",
                            severity=DRCSeverity.ERROR,
                            net_or_zone=diff_pair.name,
                            description=(
                                f"Calculated differential impedance {z_diff:.1f}Ω deviates from target "
                                f"{target_z:.1f}Ω ±{tol_pct}% on layer '{stackup.copper_layers[0].name}'"
                            ),
                            actual_value=z_diff,
                            expected_range=(z_min, z_max),
                        )
                    )

            # Audit RF Coplanar Waveguide (CPWG) single-ended 50Ω traces
            if net_class.coplanar_waveguide or net_class.interface_type == "rf":
                target_rf_z = 50.0
                rf_tol_pct = 10.0
                ground_gap = net_class.ground_gap_mm or 0.20
                copper_t = stackup.copper_layers[0].thickness_mm
                ref_layer, h_dielectric, er = stackup.get_reference_plane(stackup.copper_layers[0].name)
                z_cpwg = stackup.calculate_coplanar_waveguide_impedance(
                    width_mm=w,
                    ground_gap_mm=ground_gap,
                    copper_thickness_mm=copper_t,
                    height_mm=h_dielectric,
                    dielectric_er=er,
                )
                z_rf_min = target_rf_z * (1.0 - rf_tol_pct / 100.0)
                z_rf_max = target_rf_z * (1.0 + rf_tol_pct / 100.0)
                if not (z_rf_min <= z_cpwg <= z_rf_max):
                    violations.append(
                        DRCViolation(
                            rule_name="RF_CPWG_IMPEDANCE_MISMATCH",
                            severity=DRCSeverity.ERROR,
                            net_or_zone=net_class.name,
                            description=(
                                f"Calculated coplanar waveguide (CPWG) impedance {z_cpwg:.1f}Ω deviates from target "
                                f"{target_rf_z:.1f}Ω ±{rf_tol_pct}% on layer '{stackup.copper_layers[0].name}'"
                            ),
                            actual_value=z_cpwg,
                            expected_range=(z_rf_min, z_rf_max),
                        )
                    )

            # Audit Display interface target impedance bounds (MIPI/eDP standard 100Ω)
            if net_class.interface_type in ("display", "mipi", "edp"):
                for diff_pair in net_class.diff_pairs:
                    if not (85.0 <= diff_pair.target_impedance_ohms <= 115.0):
                        violations.append(
                            DRCViolation(
                                rule_name="DISPLAY_IMPEDANCE_TARGET_INVALID",
                                severity=DRCSeverity.WARNING,
                                net_or_zone=diff_pair.name,
                                description=(
                                    f"Display interface differential pair target {diff_pair.target_impedance_ohms:.1f}Ω "
                                    f"is outside standard 100Ω (85-115Ω) range"
                                ),
                                actual_value=diff_pair.target_impedance_ohms,
                                expected_range=(85.0, 115.0),
                            )
                        )

        return violations

    def check_differential_skews(self, net_lengths_mm: Dict[str, float]) -> List[DRCViolation]:
        """Verify intra-pair and inter-pair length matching / timing skew constraints."""
        violations = []

        for net_class in self.config.net_classes:
            pair_avg_lengths = []

            for diff_pair in net_class.diff_pairs:
                l_pos = net_lengths_mm.get(diff_pair.pos_net)
                l_neg = net_lengths_mm.get(diff_pair.neg_net)

                if l_pos is not None and l_neg is not None:
                    intra_skew = abs(l_pos - l_neg)
                    if intra_skew > diff_pair.max_intra_pair_skew_mm:
                        violations.append(
                            DRCViolation(
                                rule_name="INTRA_PAIR_SKEW_EXCEEDED",
                                severity=DRCSeverity.ERROR,
                                net_or_zone=diff_pair.name,
                                description=(
                                    f"Intra-pair skew between '{diff_pair.pos_net}' ({l_pos:.3f}mm) and "
                                    f"'{diff_pair.neg_net}' ({l_neg:.3f}mm) exceeds limit "
                                    f"({diff_pair.max_intra_pair_skew_mm}mm)"
                                ),
                                actual_value=intra_skew,
                                expected_range=(0.0, diff_pair.max_intra_pair_skew_mm),
                            )
                        )
                    else:
                        violations.append(
                            DRCViolation(
                                rule_name="DIFFERENTIAL_SKEW_COMPLIANT",
                                severity=DRCSeverity.INFO,
                                net_or_zone=diff_pair.name,
                                description=(
                                    f"Intra-pair skew between '{diff_pair.pos_net}' ({l_pos:.3f}mm) and "
                                    f"'{diff_pair.neg_net}' ({l_neg:.3f}mm) is compliant "
                                    f"({intra_skew:.3f}mm <= {diff_pair.max_intra_pair_skew_mm}mm)"
                                ),
                                actual_value=intra_skew,
                                expected_range=(0.0, diff_pair.max_intra_pair_skew_mm),
                            )
                        )
                    pair_avg_lengths.append((diff_pair.name, (l_pos + l_neg) / 2.0))

            # Inter-pair / lane-to-lane matching across the net class
            if len(pair_avg_lengths) > 1:
                lengths = [length for _, length in pair_avg_lengths]
                inter_skew = max(lengths) - min(lengths)
                max_inter = net_class.diff_pairs[0].max_inter_pair_skew_mm if net_class.diff_pairs else 1.0
                if inter_skew > max_inter:
                    violations.append(
                        DRCViolation(
                            rule_name="INTER_PAIR_SKEW_EXCEEDED",
                            severity=DRCSeverity.WARNING,
                            net_or_zone=net_class.name,
                            description=(
                                f"Inter-pair lane-to-lane length variance {inter_skew:.3f}mm exceeds limit ({max_inter}mm)"
                            ),
                            actual_value=inter_skew,
                            expected_range=(0.0, max_inter),
                        )
                    )

        return violations

    def check_via_rules(
        self,
        via_locations: Dict[str, List[Tuple[float, float, str, str]]],
        gnd_via_locations: List[Tuple[float, float]],
    ) -> List[DRCViolation]:
        """Verify layer transition via counts and return path ground stitching proximity."""
        violations = []

        for net_class in self.config.net_classes:
            for diff_pair in net_class.diff_pairs:
                for signal_net in (diff_pair.pos_net, diff_pair.neg_net):
                    vias = via_locations.get(signal_net, [])
                    via_count = len(vias)

                    # 1. Via count check
                    if via_count > diff_pair.max_via_count:
                        violations.append(
                            DRCViolation(
                                rule_name="MAX_VIA_COUNT_EXCEEDED",
                                severity=DRCSeverity.ERROR,
                                net_or_zone=signal_net,
                                description=(
                                    f"Net '{signal_net}' has {via_count} vias, exceeding maximum "
                                    f"limit of {diff_pair.max_via_count}"
                                ),
                                actual_value=float(via_count),
                                expected_range=(0.0, float(diff_pair.max_via_count)),
                            )
                        )

                    # 2. Ground return stitching proximity check
                    if net_class.require_ground_stitch_via:
                        for vx, vy, l_from, l_to in vias:
                            if l_from != l_to:
                                # Find nearest ground via
                                min_dist = float("inf")
                                for gx, gy in gnd_via_locations:
                                    dist = math.hypot(vx - gx, vy - gy)
                                    if dist < min_dist:
                                        min_dist = dist

                                if min_dist > net_class.max_stitch_via_distance_mm:
                                    violations.append(
                                        DRCViolation(
                                            rule_name="RETURN_PATH_GND_STITCH_MISSING",
                                            severity=DRCSeverity.ERROR,
                                            net_or_zone=signal_net,
                                            description=(
                                                f"High-speed via transition at ({vx:.2f}, {vy:.2f}) from '{l_from}' "
                                                f"to '{l_to}' has no ground return stitching via within "
                                                f"{net_class.max_stitch_via_distance_mm}mm"
                                            ),
                                            actual_value=min_dist,
                                            expected_range=(0.0, net_class.max_stitch_via_distance_mm),
                                        )
                                    )

        return violations

    def check_via_connectivity(self, wiring: Optional[Any] = None) -> List[DRCViolation]:
        """Verify that every via is placed on the board envelope, belongs to an active net, and connects across layers."""
        violations = []
        if not self.config.vias:
            return violations

        board_fps = self.get_footprints_for_board(wiring) if wiring else []
        carrier_fps = {fp.name: fp for fp in board_fps}
        plane_nets = {cr.net for cr in self.config.copper_regions} if self.config.copper_regions else set()

        board_nets = set(plane_nets)
        if wiring and hasattr(wiring, "nets"):
            for net in wiring.nets:
                if any(comp in carrier_fps for comp, _ in net.pins):
                    board_nets.add(net.name)
        for tp in self.config.test_points:
            if tp.net:
                board_nets.add(tp.net)

        traces = self.config.traces
        outline_poly = getattr(self.config, "outline_polygon", None)
        w_board, l_board, _ = self.config.dimensions_mm
        half_w = w_board / 2.0
        half_l = l_board / 2.0

        for v in self.config.vias:
            vx, vy = v.position_mm

            # 1. Check board envelope containment
            if outline_poly:
                if not _point_in_polygon(vx, vy, outline_poly):
                    violations.append(
                        DRCViolation(
                            rule_name="VIA_OUTSIDE_BOARD_BOUNDARY",
                            severity=DRCSeverity.ERROR,
                            net_or_zone=v.net,
                            description=f"Via on net '{v.net}' at ({vx:.2f}, {vy:.2f}) is located outside board envelope",
                            location=(vx, vy, 0.0),
                        )
                    )
            else:
                if vx < -half_w or vx > half_w or vy < -half_l or vy > half_l:
                    violations.append(
                        DRCViolation(
                            rule_name="VIA_OUTSIDE_BOARD_BOUNDARY",
                            severity=DRCSeverity.ERROR,
                            net_or_zone=v.net,
                            description=f"Via on net '{v.net}' at ({vx:.2f}, {vy:.2f}) is outside board perimeter bounds",
                            location=(vx, vy, 0.0),
                        )
                    )

            # 2. Check net validity on this board
            if board_nets and v.net not in board_nets:
                violations.append(
                    DRCViolation(
                        rule_name="DISCONNECTED_VIA",
                        severity=DRCSeverity.ERROR,
                        net_or_zone=v.net,
                        description=(
                            f"Via on net '{v.net}' at ({vx:.2f}, {vy:.2f}) belongs to a net not present on "
                            f"board '{self.config.name}'"
                        ),
                        location=(vx, vy, 0.0),
                    )
                )
                continue

            # 3. Check connectivity across layers (including all matching copper pour planes)
            connected_layers = set()
            for cr in self.config.copper_regions:
                if cr.net == v.net and _point_in_polygon(vx, vy, cr.polygon_points_mm):
                    connected_layers.add(cr.layer)

            v_pad_r = v.pad_diameter_mm / 2.0
            for tr in traces:
                if tr.net == v.net:
                    dist = _dist_point_to_segment((vx, vy), tr.start_mm, tr.end_mm)
                    if dist <= v_pad_r + tr.width_mm / 2.0 + 0.15:
                        connected_layers.add(tr.layer)

            for fp in board_fps:
                for p in getattr(fp, "pins", []):
                    px, py = _get_pin_absolute_pos(fp, p)
                    p_s = getattr(p, "pad_size_mm", (0.8, 0.8))
                    p_r = max(p_s) / 2.0
                    if math.hypot(vx - px, vy - py) <= v_pad_r + p_r + 0.15:
                        p_lay = getattr(fp, "layer", "F.Cu")
                        connected_layers.add(p_lay)

            if len(connected_layers) < 2:
                violations.append(
                    DRCViolation(
                        rule_name="DISCONNECTED_VIA",
                        severity=DRCSeverity.ERROR,
                        net_or_zone=v.net,
                        description=(
                            f"Via on net '{v.net}' at ({vx:.2f}, {vy:.2f}) is not connected across multiple layers "
                            f"(only connects on layers: {list(connected_layers) or 'none'})"
                        ),
                        location=(vx, vy, 0.0),
                    )
                )

        return violations

    def check_flex_rules(self) -> List[DRCViolation]:
        """Verify flexible PCB dynamic and static bend radius mechanical design rules."""
        violations = []

        for zone in self.config.flex_zones:
            # Total flex thickness = polyimide core + 2x coverlay + 2x copper
            t_flex = zone.substrate_thickness_mm + (2.0 * zone.coverlay_thickness_mm) + (2.0 * 0.035)
            # IPC-2223 minimum bend radius: 10x thickness for dynamic flexing, 6x for static bend
            min_recommended_dynamic = 10.0 * t_flex
            min_recommended_static = 6.0 * t_flex

            if zone.min_bend_radius_mm < min_recommended_static:
                violations.append(
                    DRCViolation(
                        rule_name="FLEX_BEND_RADIUS_TOO_TIGHT",
                        severity=DRCSeverity.ERROR,
                        net_or_zone=zone.name,
                        description=(
                            f"Flex zone '{zone.name}' bend radius ({zone.min_bend_radius_mm:.2f}mm) is tighter "
                            f"than IPC-2223 static limit ({min_recommended_static:.2f}mm)"
                        ),
                        actual_value=zone.min_bend_radius_mm,
                        expected_range=(min_recommended_static, 50.0),
                    )
                )
            elif zone.min_bend_radius_mm < min_recommended_dynamic:
                violations.append(
                    DRCViolation(
                        rule_name="FLEX_DYNAMIC_BEND_WARNING",
                        severity=DRCSeverity.WARNING,
                        net_or_zone=zone.name,
                        description=(
                            f"Flex zone '{zone.name}' bend radius ({zone.min_bend_radius_mm:.2f}mm) permits "
                            f"one-time static installation, but is below recommended dynamic flexing radius "
                            f"({min_recommended_dynamic:.2f}mm)"
                        ),
                        actual_value=zone.min_bend_radius_mm,
                        expected_range=(min_recommended_dynamic, 50.0),
                    )
                )
            else:
                violations.append(
                    DRCViolation(
                        rule_name="FLEX_DYNAMIC_BEND_COMPLIANT",
                        severity=DRCSeverity.INFO,
                        net_or_zone=zone.name,
                        description=(
                            f"Flex zone '{zone.name}' bend radius ({zone.min_bend_radius_mm:.2f}mm) "
                            f"complies with IPC-2223 dynamic flexing guidelines (>={min_recommended_dynamic:.2f}mm)"
                        ),
                        actual_value=zone.min_bend_radius_mm,
                        expected_range=(min_recommended_dynamic, 50.0),
                    )
                )

        return violations

    def check_boundary_containment(
        self,
        footprints: Optional[List[Any]] = None,
        outline_polygon: Optional[List[Tuple[float, float]]] = None,
        edge_clearance_mm: float = 0.5,
    ) -> List[DRCViolation]:
        """Verify that all component footprints and pads remain strictly inside the board outline.

        Args:
            footprints: List of component FootprintModel instances.
            outline_polygon: Optional list of (x, y) 2D polygon vertices defining the CAD board outline.
            edge_clearance_mm: Minimum required clearance between component edges and board perimeter.

        Returns:
            List of DRCViolation instances for any boundary clearance violations.
        """
        violations = DRCViolationCollection()
        outline_polygon = outline_polygon or getattr(self.config, "outline_polygon", None)
        w_board, l_board, _ = self.config.dimensions_mm
        half_w = w_board / 2.0
        half_l = l_board / 2.0

        for fp in footprints or []:
            fx, fy = fp.position[0], fp.position[1]
            raw_w, raw_l = (fp.dimensions[0], fp.dimensions[1]) if hasattr(fp, "dimensions") else (2.0, 2.0)
            rot_deg = fp.rotation[2] if hasattr(fp, "rotation") and len(fp.rotation) >= 3 else 0.0
            rad = math.radians(rot_deg)
            fw = abs(raw_w * math.cos(rad)) + abs(raw_l * math.sin(rad))
            fl = abs(raw_w * math.sin(rad)) + abs(raw_l * math.cos(rad))

            if outline_polygon:
                # Check center point and 4 corner points
                corners = [
                    (fx - fw / 2.0, fy - fl / 2.0),
                    (fx + fw / 2.0, fy - fl / 2.0),
                    (fx + fw / 2.0, fy + fl / 2.0),
                    (fx - fw / 2.0, fy + fl / 2.0),
                ]
                for cx, cy in corners:
                    if not _point_in_polygon(cx, cy, outline_polygon):
                        violations.add_boundary_violation(
                            "BOUNDARY_CONTAINMENT_ERROR",
                            fp.name,
                            f"Component '{fp.name}'",
                            cx,
                            cy,
                            is_outline=True,
                        )
                        break
            else:
                # Bounding box check against board envelope with edge clearance
                min_x = -half_w + edge_clearance_mm
                max_x = half_w - edge_clearance_mm
                min_y = -half_l + edge_clearance_mm
                max_y = half_l - edge_clearance_mm

                # Edge connectors (USB receptacles, FPC connectors, card edge) are mounted at the perimeter
                pkg = getattr(fp, "package", "").upper()
                fp_n = fp.name.upper()
                is_conn = fp_n.startswith("J") or fp_n.startswith("P") or fp_n.startswith("CONN")
                is_edge_connector = (
                    any(tok in pkg for tok in ("USB", "FPC", "M.2", "CARD-EDGE", "EDGE_CONNECTOR", "JACK"))
                    or (is_conn and any(tok in fp_n for tok in ("USB", "FPC", "EDGE")))
                    or getattr(fp, "edge_connector", False)
                )
                if is_edge_connector and abs(fx) <= half_w and abs(fy) <= half_l:
                    continue

                fp_min_x = fx - (fw / 2.0)
                fp_max_x = fx + (fw / 2.0)
                fp_min_y = fy - (fl / 2.0)
                fp_max_y = fy + (fl / 2.0)

                if fp_min_x < min_x or fp_max_x > max_x or fp_min_y < min_y or fp_max_y > max_y:
                    violations.add_clearance_violation(
                        "BOUNDARY_CLEARANCE_VIOLATION",
                        fp.name,
                        (
                            f"Component '{fp.name}' at ({fx:.2f}, {fy:.2f}) with size {fw:.1f}x{fl:.1f}mm violates "
                            f"{edge_clearance_mm}mm edge clearance constraint to board boundary"
                        ),
                        actual_distance=min(half_w - abs(fx), half_l - abs(fy)),
                        min_clearance=edge_clearance_mm,
                        location=(fx, fy, 0.0),
                    )

        # Check trace segments containment
        for tr in self.config.traces:
            for pt in (tr.start_mm, tr.end_mm):
                if outline_polygon:
                    if not _point_in_polygon(pt[0], pt[1], outline_polygon):
                        violations.add_boundary_violation(
                            "TRACE_OUTSIDE_BOARD_BOUNDARY",
                            tr.net,
                            f"Trace on net '{tr.net}' on layer '{tr.layer}'",
                            pt[0],
                            pt[1],
                            is_outline=True,
                        )
                        break
                else:
                    if pt[0] < -half_w or pt[0] > half_w or pt[1] < -half_l or pt[1] > half_l:
                        in_flex = any(
                            getattr(fz, "start_x_mm", -1e9)
                            <= pt[0]
                            <= getattr(fz, "start_x_mm", -1e9) + getattr(fz, "length_mm", 0.0)
                            for fz in self.config.flex_zones
                        )
                        if not in_flex:
                            violations.add_boundary_violation(
                                "TRACE_OUTSIDE_BOARD_BOUNDARY",
                                tr.net,
                                f"Trace on net '{tr.net}' on layer '{tr.layer}'",
                                pt[0],
                                pt[1],
                                is_outline=False,
                            )
                            break

        # Check via locations containment
        for v in self.config.vias:
            vx, vy = v.position_mm
            if outline_polygon:
                if not _point_in_polygon(vx, vy, outline_polygon):
                    violations.add_boundary_violation(
                        "VIA_OUTSIDE_BOARD_BOUNDARY",
                        v.net,
                        f"Via on net '{v.net}'",
                        vx,
                        vy,
                        is_outline=True,
                    )
            else:
                if vx < -half_w or vx > half_w or vy < -half_l or vy > half_l:
                    violations.add_boundary_violation(
                        "VIA_OUTSIDE_BOARD_BOUNDARY",
                        v.net,
                        f"Via on net '{v.net}'",
                        vx,
                        vy,
                        is_outline=False,
                    )

        # Check test points containment
        for tp in self.config.test_points:
            tx, ty = tp.position_mm
            if outline_polygon:
                if not _point_in_polygon(tx, ty, outline_polygon):
                    violations.add_boundary_violation(
                        "TEST_POINT_OUTSIDE_BOARD_BOUNDARY",
                        tp.name,
                        f"Test point '{tp.name}'",
                        tx,
                        ty,
                        is_outline=True,
                    )
            else:
                if tx < -half_w or tx > half_w or ty < -half_l or ty > half_l:
                    violations.add_boundary_violation(
                        "TEST_POINT_OUTSIDE_BOARD_BOUNDARY",
                        tp.name,
                        f"Test point '{tp.name}'",
                        tx,
                        ty,
                        is_outline=False,
                    )

        return violations

    def check_netlist_connectivity(self, wiring: Any) -> List[DRCViolation]:
        """Verify electrical netlist integrity, detecting unrouted nets, floating pins, and short circuits."""
        violations = []
        if not wiring or not hasattr(wiring, "nets"):
            return violations

        footprints_map = {fp.name: fp for fp in getattr(wiring, "footprints", [])}
        pin_to_nets: Dict[Tuple[str, str], List[str]] = {}

        for net in wiring.nets:
            # 1. Single pin or unrouted net check
            if len(net.pins) < 2:
                violations.append(
                    DRCViolation(
                        rule_name="SINGLE_PIN_NET",
                        severity=DRCSeverity.WARNING,
                        net_or_zone=net.name,
                        description=f"Net '{net.name}' has fewer than 2 connected pins ({len(net.pins)})",
                        actual_value=float(len(net.pins)),
                        expected_range=(2.0, 100.0),
                    )
                )

            # Record pin usage for short circuit check (resolving to canonical pin ID when footprint is available)
            for comp_name, pin_spec in net.pins:
                canonical_pin = pin_spec
                if comp_name in footprints_map:
                    fp = footprints_map[comp_name]
                    for p in fp.pins:
                        if (
                            p.name == pin_spec
                            or getattr(p, "number", None) == pin_spec
                            or getattr(p, "pin_name", None) == pin_spec
                            or p.label == pin_spec
                        ):
                            canonical_pin = getattr(p, "number", None) or getattr(p, "pin_name", None) or p.name
                            break
                key = (comp_name, canonical_pin)
                if key not in pin_to_nets:
                    pin_to_nets[key] = []
                pin_to_nets[key].append(net.name)

        # 2. Short circuit check: multiple nets connected to the exact same component pin
        for (comp_name, pin_name), net_names in pin_to_nets.items():
            unique_nets = set(net_names)
            if len(unique_nets) > 1:
                violations.append(
                    DRCViolation(
                        rule_name=DRCRuleName.SHORT_CIRCUIT_DETECTED,
                        severity=DRCSeverity.ERROR,
                        net_or_zone=f"{comp_name}.{pin_name}",
                        description=(
                            f"Pin '{pin_name}' on component '{comp_name}' is connected to conflicting nets: "
                            f"{', '.join(sorted(unique_nets))}"
                        ),
                    )
                )

        # 3. Pin name and number verification against footprint definition
        for net in wiring.nets:
            pin_names = getattr(net, "pin_names", {}) or {}
            for (comp_name, pin_spec), declared_name in pin_names.items():
                if comp_name not in footprints_map:
                    continue
                fp = footprints_map[comp_name]
                # Match pin by name, number, pin_name, or label
                matched_pin = None
                for p in fp.pins:
                    if (
                        p.name == pin_spec
                        or getattr(p, "number", None) == pin_spec
                        or getattr(p, "pin_name", None) == pin_spec
                        or p.label == pin_spec
                    ):
                        matched_pin = p
                        break
                if matched_pin is None:
                    violations.append(
                        DRCViolation(
                            rule_name=DRCRuleName.PIN_NAME_MISMATCH,
                            severity=DRCSeverity.ERROR,
                            net_or_zone=f"{comp_name}.{pin_spec}",
                            description=(
                                f"Pin '{pin_spec}' declared as '{declared_name}' on net '{net.name}' "
                                f"does not exist on footprint '{comp_name}' ({fp.package})"
                            ),
                            location=(fp.position[0], fp.position[1], 0.0),
                        )
                    )
                    continue

                # Collect all valid names defined on the footprint pin
                valid_names = {
                    matched_pin.name.upper(),
                    matched_pin.label.upper(),
                }
                if getattr(matched_pin, "pin_name", None):
                    valid_names.add(matched_pin.pin_name.upper())
                if getattr(matched_pin, "number", None):
                    valid_names.add(matched_pin.number.upper())

                if declared_name.upper() not in valid_names:
                    fp_expected = getattr(matched_pin, "pin_name", None) or (
                        matched_pin.label if matched_pin.label != matched_pin.name else matched_pin.name
                    )
                    violations.append(
                        DRCViolation(
                            rule_name=DRCRuleName.PIN_NAME_MISMATCH,
                            severity=DRCSeverity.ERROR,
                            net_or_zone=f"{comp_name}.{pin_spec}",
                            description=(
                                f"Pin name mismatch on '{comp_name}' pin '{pin_spec}': net '{net.name}' declares "
                                f"'{declared_name}', but footprint '{comp_name}' ({fp.package}) pin '{pin_spec}' "
                                f"is named '{fp_expected}'"
                            ),
                            location=(fp.position[0], fp.position[1], 0.0),
                        )
                    )

        # 4. Signal name verification against footprint pin definitions
        for fp in getattr(wiring, "footprints", []):
            for p in getattr(fp, "pins", []):
                expected_signal = getattr(p, "signal_name", None)
                if not expected_signal or expected_signal.upper() in ("NC", "NONE", "UNCONNECTED", "RESERVED"):
                    continue
                canonical_pin = getattr(p, "number", None) or getattr(p, "pin_name", None) or p.name
                connected_nets = set(pin_to_nets.get((fp.name, canonical_pin), []))
                pin_display = getattr(p, "number", None) or getattr(p, "pin_name", None) or p.name

                if not connected_nets:
                    violations.append(
                        DRCViolation(
                            rule_name=DRCRuleName.SIGNAL_NAME_MISMATCH,
                            severity=DRCSeverity.ERROR,
                            net_or_zone=f"{fp.name}.{pin_display}",
                            description=(
                                f"Pin '{pin_display}' ({getattr(p, 'pin_name', None) or p.name}) on footprint '{fp.name}' "
                                f"expects signal '{expected_signal}', but is not connected to any net"
                            ),
                            location=(fp.position[0], fp.position[1], 0.0),
                        )
                    )
                else:
                    for net_name in sorted(connected_nets):
                        if net_name.upper() != expected_signal.upper():
                            violations.append(
                                DRCViolation(
                                    rule_name=DRCRuleName.SIGNAL_NAME_MISMATCH,
                                    severity=DRCSeverity.ERROR,
                                    net_or_zone=f"{fp.name}.{pin_display}",
                                    description=(
                                        f"Signal name mismatch on '{fp.name}' pin '{pin_display}': "
                                        f"connected to net '{net_name}', but footprint expects signal '{expected_signal}'"
                                    ),
                                    location=(fp.position[0], fp.position[1], 0.0),
                                )
                            )

        return violations

    def check_routing_connectivity(self, wiring: Any) -> List[DRCViolation]:
        """Verify routing completeness: ensuring multi-pin nets have traces and no dangling components."""
        violations = []
        if not wiring or not hasattr(wiring, "nets"):
            return violations

        # If board has no traces and no test points defined yet, skip routing enforcement
        if not self.config.traces and not self.config.test_points:
            return violations

        # Track nets that have copper traces
        routed_nets = {tr.net for tr in self.config.traces}
        board_footprints = self.get_footprints_for_board(wiring)
        board_fp_names = {fp.name for fp in board_footprints}
        board_sensor_nets = {
            s.rx_pin for s in getattr(self.config, "capacitive_sensors", []) if getattr(s, "rx_pin", None)
        } | {s.tx_pin for s in getattr(self.config, "capacitive_sensors", []) if getattr(s, "tx_pin", None)}

        # Check for unrouted nets (airwires) if routing has been performed
        if self.config.traces:
            for net in wiring.nets:
                # Count terminals belonging specifically to this board target
                board_pins_count = sum(1 for c_name, _ in net.pins if c_name in board_fp_names)
                if net.name in board_sensor_nets:
                    board_pins_count += 1

                if board_pins_count >= 2:
                    # Disregard plane nets if net is GND or in copper regions
                    is_plane_net = any(cr.net == net.name for cr in self.config.copper_regions)
                    if net.name not in routed_nets and not is_plane_net:
                        violations.append(
                            DRCViolation(
                                rule_name="UNROUTED_NET_AIRWIRE",
                                severity=DRCSeverity.ERROR,
                                net_or_zone=net.name,
                                description=f"Net '{net.name}' with {board_pins_count} pins has no routed copper traces",
                                actual_value=float(board_pins_count),
                            )
                        )

        # Check for dangling components (components where all pins are unassigned or disconnected)
        connected_components = {comp_name for net in wiring.nets for comp_name, _ in net.pins}
        board_footprints = self.get_footprints_for_board(wiring)
        for fp in board_footprints:
            if (
                fp.name not in connected_components
                and getattr(fp, "pins", [])
                and not getattr(fp, "unconnected", False)
            ):
                violations.append(
                    DRCViolation(
                        rule_name="DANGLING_COMPONENT",
                        severity=DRCSeverity.WARNING,
                        net_or_zone=fp.name,
                        description=f"Component '{fp.name}' ({fp.package}) has no pins assigned to any electrical net",
                        location=(fp.position[0], fp.position[1], 0.0),
                    )
                )

        # Check disconnected test points (airwires on test points)
        for tp in self.config.test_points:
            if not tp.net or tp.net.upper() in ("NC", "NONE", "RESERVED", "UNCONNECTED"):
                continue
            tp_x, tp_y = tp.position_mm
            tp_r = tp.pad_diameter_mm / 2.0
            connected = False
            for tr in self.config.traces:
                if tr.net == tp.net:
                    dist = _dist_point_to_segment((tp_x, tp_y), tr.start_mm, tr.end_mm)
                    if dist <= tp_r + (tr.width_mm / 2.0) + 0.15:
                        connected = True
                        break
            # Also consider connected if covered by copper region of the same net
            if not connected:
                connected = any(cr.net == tp.net for cr in self.config.copper_regions)
            if not connected:
                violations.append(
                    DRCViolation(
                        rule_name="DISCONNECTED_TEST_POINT_AIRWIRE",
                        severity=DRCSeverity.ERROR,
                        net_or_zone=tp.name,
                        description=(
                            f"Test point '{tp.name}' on net '{tp.net}' at ({tp_x:.2f}, {tp_y:.2f}) "
                            f"is not connected to any routed copper trace"
                        ),
                        location=(tp_x, tp_y, 0.0),
                    )
                )

        # 4. Check end-to-end net continuity between source and target component pins
        violations.extend(self.check_net_continuity(wiring))

        return violations

    def check_net_continuity(self, wiring: Any) -> List[DRCViolation]:
        """Verify that all net segments form an unbroken electrical path between source and target component pins."""
        violations: List[DRCViolation] = []
        if not wiring or not hasattr(wiring, "nets") or not self.config.traces:
            return violations

        board_footprints = self.get_footprints_for_board(wiring)
        carrier_fps = {fp.name: fp for fp in board_footprints}

        traces = self.config.traces
        vias = self.config.vias
        copper_regions = self.config.copper_regions

        class _UnionFind:
            def __init__(self) -> None:
                self.parent: Dict[Any, Any] = {}

            def find(self, i: Any) -> Any:
                if i not in self.parent:
                    self.parent[i] = i
                if self.parent[i] != i:
                    self.parent[i] = self.find(self.parent[i])
                return self.parent[i]

            def union(self, i: Any, j: Any) -> None:
                ri, rj = self.find(i), self.find(j)
                if ri != rj:
                    self.parent[ri] = rj

        for net in wiring.nets:
            pins_on_board = [(comp, pin) for comp, pin in net.pins if comp in carrier_fps]
            if len(pins_on_board) < 2:
                continue

            # Check if net is distributed via copper plane (e.g. GND, 3V3 inner planes)
            is_plane_net = any(cr.net == net.name for cr in copper_regions)
            if is_plane_net:
                for comp, pin in pins_on_board:
                    fp = carrier_fps[comp]
                    p_obj = next((p for p in getattr(fp, "pins", []) if p.name == pin), None)
                    if not p_obj:
                        continue
                    px, py = _get_pin_absolute_pos(fp, p_obj)
                    pad_type = getattr(p_obj, "pad_type", "smd")
                    pad_s = getattr(p_obj, "pad_size_mm", (0.8, 0.8))
                    pad_r = max(pad_s) / 2.0

                    connected = pad_type == "thru_hole"
                    if not connected:
                        for v in vias:
                            if v.net == net.name:
                                if (
                                    math.hypot(px - v.position_mm[0], py - v.position_mm[1])
                                    <= pad_r + v.pad_diameter_mm / 2.0 + 0.50
                                ):
                                    connected = True
                                    break
                    if not connected:
                        for tr in traces:
                            if tr.net == net.name:
                                if (
                                    _dist_point_to_segment((px, py), tr.start_mm, tr.end_mm)
                                    <= pad_r + tr.width_mm / 2.0 + 0.35
                                ):
                                    connected = True
                                    break
                    if not connected:
                        violations.append(
                            DRCViolation(
                                rule_name="PIN_NOT_CONNECTED_TO_PLANE",
                                severity=DRCSeverity.ERROR,
                                net_or_zone=f"{comp}.{pin}",
                                description=f"Pin '{comp}.{pin}' on plane net '{net.name}' has no via or trace connection to the copper plane",
                                location=(px, py, 0.0),
                            )
                        )
                continue

            net_tr = [tr for tr in traces if tr.net == net.name]
            net_v = [v for v in vias if v.net == net.name]
            net_tp = [tp for tp in self.config.test_points if tp.net == net.name]
            net_mh = [mh for mh in self.config.mounting_holes if mh.plated and mh.net == net.name]

            uf = _UnionFind()

            # 1. Add trace segment internal connections
            for tr in net_tr:
                p1 = (round(tr.start_mm[0], 2), round(tr.start_mm[1], 2), tr.layer)
                p2 = (round(tr.end_mm[0], 2), round(tr.end_mm[1], 2), tr.layer)
                uf.union(p1, p2)

            # 2. Add via connections across all spanned copper layers (through-hole F.Cu..B.Cu bridges inner layers)
            cu_layers = [
                lay.name
                for lay in (self.config.stackup.layers if self.config.stackup and self.config.stackup.layers else [])
                if lay.name.endswith(".Cu")
            ] or ["F.Cu", "B.Cu"]
            for v in net_v:
                vx_r, vy_r = round(v.position_mm[0], 2), round(v.position_mm[1], 2)
                p_start = (vx_r, vy_r, v.layer_start)
                p_end = (vx_r, vy_r, v.layer_end)
                uf.union(p_start, p_end)
                if v.layer_start == "F.Cu" and v.layer_end == "B.Cu":
                    for lay_name in cu_layers:
                        uf.union(p_start, (vx_r, vy_r, lay_name))

            # 3. Connect co-located trace vertices, vias, and T-junctions
            all_nodes = list(uf.parent.keys())
            for n in all_nodes:
                for tr in net_tr:
                    if tr.layer == n[2]:
                        d = _dist_point_to_segment((n[0], n[1]), tr.start_mm, tr.end_mm)
                        if d <= tr.width_mm / 2.0 + 0.10:
                            tr_node = (round(tr.start_mm[0], 2), round(tr.start_mm[1], 2), tr.layer)
                            uf.union(n, tr_node)

            # 4. Connect component pin pads to copper features
            pin_connected: Dict[str, bool] = {}
            for comp, pin in pins_on_board:
                fp = carrier_fps[comp]
                p_obj = next((p for p in getattr(fp, "pins", []) if p.name == pin), None)
                if not p_obj:
                    continue
                px, py = _get_pin_absolute_pos(fp, p_obj)
                fp_layer = getattr(fp, "layer", "F.Cu") or ("B.Cu" if fp.position[2] < 0 else "F.Cu")
                pad_type = getattr(p_obj, "pad_type", "smd")
                pad_s = getattr(p_obj, "pad_size_mm", (0.8, 0.8))
                pad_r = max(pad_s) / 2.0

                pin_key = f"{comp}.{pin}"
                connected = False

                for tr in net_tr:
                    if pad_type != "thru_hole" and tr.layer != fp_layer:
                        continue
                    d = _dist_point_to_segment((px, py), tr.start_mm, tr.end_mm)
                    if d <= pad_r + tr.width_mm / 2.0 + 0.20:
                        node = (round(tr.start_mm[0], 2), round(tr.start_mm[1], 2), tr.layer)
                        uf.union(pin_key, node)
                        connected = True

                for v in net_v:
                    dv = math.hypot(px - v.position_mm[0], py - v.position_mm[1])
                    if dv <= pad_r + v.pad_diameter_mm / 2.0 + 0.20:
                        node_f = (round(v.position_mm[0], 2), round(v.position_mm[1], 2), "F.Cu")
                        uf.union(pin_key, node_f)
                        connected = True

                pin_connected[pin_key] = connected
                if not connected:
                    violations.append(
                        DRCViolation(
                            rule_name="PIN_NOT_CONNECTED_TO_TRACE",
                            severity=DRCSeverity.ERROR,
                            net_or_zone=pin_key,
                            description=f"Pin '{pin_key}' on net '{net.name}' is not connected to any routed copper trace or via",
                            location=(px, py, 0.0),
                        )
                    )

            # 5. Connect test points (pads/holes) to net copper features
            for tp in net_tp:
                tp_key = f"TP.{tp.name}"
                tx, ty = tp.position_mm
                tp_r = tp.pad_diameter_mm / 2.0
                for tr in net_tr:
                    d = _dist_point_to_segment((tx, ty), tr.start_mm, tr.end_mm)
                    if d <= tp_r + tr.width_mm / 2.0 + 0.20:
                        node = (round(tr.start_mm[0], 2), round(tr.start_mm[1], 2), tr.layer)
                        uf.union(tp_key, node)
                for v in net_v:
                    dv = math.hypot(tx - v.position_mm[0], ty - v.position_mm[1])
                    if dv <= tp_r + v.pad_diameter_mm / 2.0 + 0.20:
                        node_f = (round(v.position_mm[0], 2), round(v.position_mm[1], 2), "F.Cu")
                        uf.union(tp_key, node_f)

            # 6. Connect plated mounting holes to net copper features
            for mh in net_mh:
                mh_key = f"MH.{mh.name}"
                mx, my = mh.position_mm
                mh_r = (mh.pad_diameter_mm or mh.drill_diameter_mm) / 2.0
                for tr in net_tr:
                    d = _dist_point_to_segment((mx, my), tr.start_mm, tr.end_mm)
                    if d <= mh_r + tr.width_mm / 2.0 + 0.20:
                        node = (round(tr.start_mm[0], 2), round(tr.start_mm[1], 2), tr.layer)
                        uf.union(mh_key, node)
                for v in net_v:
                    dv = math.hypot(mx - v.position_mm[0], my - v.position_mm[1])
                    if dv <= mh_r + v.pad_diameter_mm / 2.0 + 0.20:
                        node_f = (round(v.position_mm[0], 2), round(v.position_mm[1], 2), "F.Cu")
                        uf.union(mh_key, node_f)

            # 7. Verify all net segments (pins, traces, vias, test points, holes) belong to the same component
            first_pin_key = f"{pins_on_board[0][0]}.{pins_on_board[0][1]}"
            if pin_connected.get(first_pin_key):
                root = uf.find(first_pin_key)

                # Verify all other component pins reach root
                for comp, pin in pins_on_board[1:]:
                    target_key = f"{comp}.{pin}"
                    if pin_connected.get(target_key) and uf.find(target_key) != root:
                        violations.append(
                            DRCViolation(
                                rule_name="NET_ROUTING_INCOMPLETE",
                                severity=DRCSeverity.ERROR,
                                net_or_zone=net.name,
                                description=(
                                    f"Net '{net.name}' routing is broken: source pin '{first_pin_key}' "
                                    f"is not electrically continuous with target pin '{target_key}'"
                                ),
                            )
                        )

                # Verify all trace segments reach root
                for tr in net_tr:
                    p1 = (round(tr.start_mm[0], 2), round(tr.start_mm[1], 2), tr.layer)
                    if uf.find(p1) != root:
                        violations.append(
                            DRCViolation(
                                rule_name="DISCONNECTED_TRACE_SEGMENT",
                                severity=DRCSeverity.ERROR,
                                net_or_zone=net.name,
                                description=(
                                    f"Trace segment on net '{net.name}' from ({tr.start_mm[0]:.2f}, {tr.start_mm[1]:.2f}) "
                                    f"to ({tr.end_mm[0]:.2f}, {tr.end_mm[1]:.2f}) on layer '{tr.layer}' "
                                    f"is disconnected from source/target component pins"
                                ),
                                location=(tr.start_mm[0], tr.start_mm[1], 0.0),
                            )
                        )

                # Verify all vias reach root
                for v in net_v:
                    p_f = (round(v.position_mm[0], 2), round(v.position_mm[1], 2), "F.Cu")
                    if uf.find(p_f) != root:
                        violations.append(
                            DRCViolation(
                                rule_name="DISCONNECTED_VIA",
                                severity=DRCSeverity.ERROR,
                                net_or_zone=net.name,
                                description=(
                                    f"Via on net '{net.name}' at ({v.position_mm[0]:.2f}, {v.position_mm[1]:.2f}) "
                                    f"is disconnected from source/target component pins"
                                ),
                                location=(v.position_mm[0], v.position_mm[1], 0.0),
                            )
                        )

                # Verify all test points reach root
                for tp in net_tp:
                    tp_key = f"TP.{tp.name}"
                    if tp_key not in uf.parent or uf.find(tp_key) != root:
                        violations.append(
                            DRCViolation(
                                rule_name="TEST_POINT_DISCONNECTED",
                                severity=DRCSeverity.ERROR,
                                net_or_zone=tp.name,
                                description=(
                                    f"Test point '{tp.name}' on net '{net.name}' at "
                                    f"({tp.position_mm[0]:.2f}, {tp.position_mm[1]:.2f}) is disconnected "
                                    f"from source/target component pins"
                                ),
                                location=(tp.position_mm[0], tp.position_mm[1], 0.0),
                            )
                        )

                # Verify all plated mounting holes reach root
                for mh in net_mh:
                    mh_key = f"MH.{mh.name}"
                    if mh_key not in uf.parent or uf.find(mh_key) != root:
                        violations.append(
                            DRCViolation(
                                rule_name="MOUNTING_HOLE_DISCONNECTED",
                                severity=DRCSeverity.ERROR,
                                net_or_zone=mh.name,
                                description=(
                                    f"Plated mounting hole '{mh.name}' on net '{net.name}' at "
                                    f"({mh.position_mm[0]:.2f}, {mh.position_mm[1]:.2f}) is disconnected "
                                    f"from source/target component pins"
                                ),
                                location=(mh.position_mm[0], mh.position_mm[1], 0.0),
                            )
                        )
        return violations

    def check_clearances_and_overlaps(self, wiring: Any) -> List[DRCViolation]:
        """Verify that pads, vias, traces, and drill holes do not overlap or violate clearance rules."""
        violations = []
        holes = self.config.mounting_holes
        vias = self.config.vias
        traces = self.config.traces
        rules = getattr(self.config, "design_rules", None) or getattr(self.config, "rules", None)
        clearance_default = getattr(rules, "min_clearance_mm", 0.10)
        fine_pitch_clearance = getattr(rules, "min_fine_pitch_clearance_mm", 0.035)
        fine_pitch_threshold = getattr(rules, "fine_pitch_pad_threshold_mm", 0.30)
        fine_pitch_coords: List[Tuple[float, float]] = []
        if wiring:
            board_fps = self.get_footprints_for_board(wiring)
            for fp in board_fps:
                for p in getattr(fp, "pins", []):
                    pad_size = getattr(p, "pad_size_mm", (0.5, 0.5))
                    if min(pad_size) <= fine_pitch_threshold:
                        px, py = _get_pin_absolute_pos(fp, p)
                        fine_pitch_coords.append((px, py))

        # 1. Check via to drill hole overlaps
        for mh in holes:
            mh_r = mh.drill_diameter_mm / 2.0
            mh_x, mh_y = mh.position_mm
            for v in vias:
                vx, vy = v.position_mm
                dist = math.hypot(mh_x - vx, mh_y - vy)
                min_clearance = mh_r + (v.pad_diameter_mm / 2.0) + 0.20
                if dist < min_clearance:
                    violations.append(
                        DRCViolation(
                            rule_name="VIA_DRILL_HOLE_COLLISION",
                            severity=DRCSeverity.ERROR,
                            net_or_zone=f"{mh.name}<->{v.net}",
                            description=(
                                f"Via on net '{v.net}' at ({vx:.2f}, {vy:.2f}) collides with "
                                f"drill hole '{mh.name}' at ({mh_x:.2f}, {mh_y:.2f}) (dist: {dist:.2f}mm < {min_clearance:.2f}mm)"
                            ),
                            actual_value=dist,
                            expected_range=(min_clearance, 100.0),
                            location=(vx, vy, 0.0),
                        )
                    )

        # 2. Check component pads to drill hole overlaps
        if wiring:
            board_footprints = self.get_footprints_for_board(wiring)
            for mh in holes:
                mh_r = mh.drill_diameter_mm / 2.0
                mh_x, mh_y = mh.position_mm
                for fp in board_footprints:
                    fx, fy = fp.position[0], fp.position[1]
                    f_diag = (
                        math.hypot(fp.dimensions[0], fp.dimensions[1]) / 2.0 if getattr(fp, "dimensions", None) else 5.0
                    )
                    if math.hypot(mh_x - fx, mh_y - fy) > mh_r + f_diag + 0.2:
                        continue

                    for p in getattr(fp, "pins", []):
                        px, py = _get_pin_absolute_pos(fp, p)
                        dist = math.hypot(mh_x - px, mh_y - py)
                        min_dist = mh_r + 0.30
                        if dist < min_dist:
                            violations.append(
                                DRCViolation(
                                    rule_name="PAD_DRILL_HOLE_COLLISION",
                                    severity=DRCSeverity.ERROR,
                                    net_or_zone=f"{fp.name}.{p.name}",
                                    description=(
                                        f"Pad '{p.name}' on component '{fp.name}' at ({px:.2f}, {py:.2f}) "
                                        f"overlaps drill hole '{mh.name}' at ({mh_x:.2f}, {mh_y:.2f})"
                                    ),
                                    actual_value=dist,
                                    expected_range=(min_dist, 100.0),
                                    location=(px, py, 0.0),
                                )
                            )

        # 3. Check trace-to-trace short circuits and clearance violations
        for i, t1 in enumerate(traces):
            t1_min_x = min(t1.start_mm[0], t1.end_mm[0])
            t1_max_x = max(t1.start_mm[0], t1.end_mm[0])
            t1_min_y = min(t1.start_mm[1], t1.end_mm[1])
            t1_max_y = max(t1.start_mm[1], t1.end_mm[1])
            for j in range(i + 1, len(traces)):
                t2 = traces[j]
                if t1.layer != t2.layer or t1.net == t2.net:
                    continue

                # Bounding box filter
                margin = (t1.width_mm + t2.width_mm) / 2.0 + clearance_default
                if (
                    t1_min_x - margin > max(t2.start_mm[0], t2.end_mm[0])
                    or t1_max_x + margin < min(t2.start_mm[0], t2.end_mm[0])
                    or t1_min_y - margin > max(t2.start_mm[1], t2.end_mm[1])
                    or t1_max_y + margin < min(t2.start_mm[1], t2.end_mm[1])
                ):
                    continue

                dist = _dist_segment_to_segment(t1.start_mm, t1.end_mm, t2.start_mm, t2.end_mm)
                copper_thresh = (t1.width_mm + t2.width_mm) / 2.0
                if dist < copper_thresh - 1e-4:
                    violations.append(
                        DRCViolation(
                            rule_name="TRACE_SHORT_CIRCUIT",
                            severity=DRCSeverity.ERROR,
                            net_or_zone=f"{t1.net}<->{t2.net}",
                            description=(
                                f"Trace on net '{t1.net}' collides with trace on net '{t2.net}' on layer '{t1.layer}' "
                                f"(dist: {dist:.3f}mm < copper threshold {copper_thresh:.3f}mm)"
                            ),
                            actual_value=dist,
                            expected_range=(copper_thresh, 100.0),
                            location=(t1.start_mm[0], t1.start_mm[1], 0.0),
                        )
                    )
                elif dist < copper_thresh + clearance_default - 1e-4:
                    violations.append(
                        DRCViolation(
                            rule_name="CLEARANCE_VIOLATION",
                            severity=DRCSeverity.ERROR,
                            net_or_zone=f"{t1.net}<->{t2.net}",
                            description=(
                                f"Trace clearance violation between net '{t1.net}' and net '{t2.net}' on layer '{t1.layer}' "
                                f"(dist: {dist:.3f}mm < required {copper_thresh + clearance_default:.3f}mm)"
                            ),
                            actual_value=dist,
                            expected_range=(copper_thresh + clearance_default, 100.0),
                            location=(t1.start_mm[0], t1.start_mm[1], 0.0),
                        )
                    )

        # 4. Check via-to-trace short circuits and clearance violations
        for v in vias:
            vx, vy = v.position_mm
            v_r = v.pad_diameter_mm / 2.0
            for tr in traces:
                if v.net == tr.net:
                    continue
                # Check layer overlap
                if tr.layer not in (v.layer_start, v.layer_end) and v.layer_start != "F.Cu":
                    continue
                dist = _dist_point_to_segment((vx, vy), tr.start_mm, tr.end_mm)
                min_copper = v_r + (tr.width_mm / 2.0)
                is_near_fine_pitch = any(
                    math.hypot(vx - fx, vy - fy) <= 0.8
                    or math.hypot(tr.start_mm[0] - fx, tr.start_mm[1] - fy) <= 0.4
                    or math.hypot(tr.end_mm[0] - fx, tr.end_mm[1] - fy) <= 0.4
                    for fx, fy in fine_pitch_coords
                )
                req_clearance = fine_pitch_clearance if is_near_fine_pitch else clearance_default
                if dist < min_copper - 1e-4:
                    violations.append(
                        DRCViolation(
                            rule_name="VIA_TRACE_COLLISION",
                            severity=DRCSeverity.ERROR,
                            net_or_zone=f"{v.net}<->{tr.net}",
                            description=(
                                f"Via on net '{v.net}' at ({vx:.2f}, {vy:.2f}) collides with trace on net '{tr.net}' "
                                f"on layer '{tr.layer}' (dist: {dist:.3f}mm < {min_copper:.3f}mm)"
                            ),
                            actual_value=dist,
                            expected_range=(min_copper, 100.0),
                            location=(vx, vy, 0.0),
                        )
                    )
                elif dist < min_copper + req_clearance - 1e-4:
                    violations.append(
                        DRCViolation(
                            rule_name="CLEARANCE_VIOLATION",
                            severity=DRCSeverity.ERROR,
                            net_or_zone=f"{v.net}<->{tr.net}",
                            description=(
                                f"Clearance violation between via on net '{v.net}' at ({vx:.2f}, {vy:.2f}) and trace on net '{tr.net}' "
                                f"(dist: {dist:.3f}mm < required {min_copper + req_clearance:.3f}mm)"
                            ),
                            actual_value=dist,
                            expected_range=(min_copper + req_clearance, 100.0),
                            location=(vx, vy, 0.0),
                        )
                    )

        # 5. Check test point to trace collisions and clearance violations
        for tp in self.config.test_points:
            tx, ty = tp.position_mm
            tp_r = tp.pad_diameter_mm / 2.0
            for tr in traces:
                if tp.net == tr.net:
                    continue
                dist = _dist_point_to_segment((tx, ty), tr.start_mm, tr.end_mm)
                min_copper = tp_r + (tr.width_mm / 2.0)
                if dist < min_copper - 1e-4:
                    violations.append(
                        DRCViolation(
                            rule_name="TEST_POINT_TRACE_COLLISION",
                            severity=DRCSeverity.ERROR,
                            net_or_zone=f"{tp.name}<->{tr.net}",
                            description=(
                                f"Test point '{tp.name}' on net '{tp.net}' at ({tx:.2f}, {ty:.2f}) collides with "
                                f"trace on net '{tr.net}' on layer '{tr.layer}' (dist: {dist:.3f}mm < {min_copper:.3f}mm)"
                            ),
                            actual_value=dist,
                            expected_range=(min_copper, 100.0),
                            location=(tx, ty, 0.0),
                        )
                    )
                elif dist < min_copper + clearance_default - 1e-4:
                    violations.append(
                        DRCViolation(
                            rule_name="CLEARANCE_VIOLATION",
                            severity=DRCSeverity.ERROR,
                            net_or_zone=f"{tp.name}<->{tr.net}",
                            description=(
                                f"Clearance violation between test point '{tp.name}' on net '{tp.net}' at ({tx:.2f}, {ty:.2f}) "
                                f"and trace on net '{tr.net}' (dist: {dist:.3f}mm < required {min_copper + clearance_default:.3f}mm)"
                            ),
                            actual_value=dist,
                            expected_range=(min_copper + clearance_default, 100.0),
                            location=(tx, ty, 0.0),
                        )
                    )

        # 6. Check trace-to-pad short circuits and clearance violations
        if wiring:
            board_fps = self.get_footprints_for_board(wiring)
            pin_to_net: Dict[Tuple[str, str], str] = {}
            if hasattr(wiring, "nets"):
                for net in wiring.nets:
                    for c_name, p_name in net.pins:
                        pin_to_net[(c_name, p_name)] = net.name

            for fp in board_fps:
                fp_layer = getattr(fp, "layer", "F.Cu")
                for p in getattr(fp, "pins", []):
                    p_net = pin_to_net.get((fp.name, p.name))
                    px, py = _get_pin_absolute_pos(fp, p)
                    pad_type = getattr(p, "pad_type", "smd")
                    pad_size = getattr(p, "pad_size_mm", (0.5, 0.5))
                    p_r = min(pad_size) / 2.0
                    is_fine_pitch = min(pad_size) <= fine_pitch_threshold
                    pad_clearance = fine_pitch_clearance if is_fine_pitch else clearance_default

                    for tr in traces:
                        # Allow trace belonging to the pad's own net
                        if p_net and tr.net == p_net:
                            continue
                        # If different copper layers (and not through-hole), no collision
                        if pad_type != "thru_hole" and tr.layer != fp_layer:
                            continue

                        dist = _dist_point_to_segment((px, py), tr.start_mm, tr.end_mm)
                        min_copper = p_r + (tr.width_mm / 2.0)
                        if dist < min_copper - 1e-4:
                            violations.append(
                                DRCViolation(
                                    rule_name="TRACE_SHORT_CIRCUIT",
                                    severity=DRCSeverity.ERROR,
                                    net_or_zone=f"{fp.name}.{p.name}<->{tr.net}",
                                    description=(
                                        f"Trace on net '{tr.net}' on layer '{tr.layer}' collides with pad '{p.name}' "
                                        f"of component '{fp.name}' (net: '{p_net or '<no net>'}') "
                                        f"(dist: {dist:.3f}mm < copper threshold {min_copper:.3f}mm)"
                                    ),
                                    actual_value=dist,
                                    expected_range=(min_copper, 100.0),
                                    location=(px, py, 0.0),
                                )
                            )
                        elif dist < min_copper + pad_clearance - 1e-4:
                            violations.append(
                                DRCViolation(
                                    rule_name="CLEARANCE_VIOLATION",
                                    severity=DRCSeverity.ERROR,
                                    net_or_zone=f"{fp.name}.{p.name}<->{tr.net}",
                                    description=(
                                        f"Clearance violation between trace on net '{tr.net}' on layer '{tr.layer}' "
                                        f"and pad '{p.name}' of component '{fp.name}' (net: '{p_net or '<no net>'}') "
                                        f"(dist: {dist:.3f}mm < required {min_copper + pad_clearance:.3f}mm)"
                                    ),
                                    actual_value=dist,
                                    expected_range=(min_copper + pad_clearance, 100.0),
                                    location=(px, py, 0.0),
                                )
                            )

            # 6b. Check test point to component pad collisions and clearance violations
            for tp in self.config.test_points:
                tx, ty = tp.position_mm
                tp_r = tp.pad_diameter_mm / 2.0
                for fp in board_fps:
                    fp_layer = getattr(fp, "layer", "F.Cu")
                    rot_deg = fp.rotation[2] if hasattr(fp, "rotation") and len(fp.rotation) >= 3 else 0.0
                    is_bottom = is_footprint_bottom(fp)
                    ux, uy = transform_footprint_pin(1.0, 0.0, rot_deg, is_bottom=is_bottom)
                    vx, vy = transform_footprint_pin(0.0, 1.0, rot_deg, is_bottom=is_bottom)
                    for p in getattr(fp, "pins", []):
                        p_net = pin_to_net.get((fp.name, p.name))
                        if p_net and tp.net == p_net:
                            continue
                        pad_type = getattr(p, "pad_type", "smd")
                        if not tp.plated and pad_type != "thru_hole" and fp_layer != tp.layer:
                            continue
                        px, py = _get_pin_absolute_pos(fp, p)
                        dx, dy = tx - px, ty - py
                        lx = dx * ux + dy * uy
                        ly = dx * vx + dy * vy
                        pw, ph = getattr(p, "pad_size_mm", (0.5, 0.5))
                        if getattr(p, "pad_shape", "rect") == "circle":
                            pad_edge_dist = max(math.hypot(lx, ly) - (pw / 2.0), 0.0)
                        else:
                            cx = max(abs(lx) - (pw / 2.0), 0.0)
                            cy = max(abs(ly) - (ph / 2.0), 0.0)
                            pad_edge_dist = math.hypot(cx, cy)

                        if pad_edge_dist < tp_r - 1e-4:
                            violations.append(
                                DRCViolation(
                                    rule_name=DRCRuleName.TEST_POINT_PAD_COLLISION,
                                    severity=DRCSeverity.ERROR,
                                    net_or_zone=f"{tp.name}<->{fp.name}.{p.name}",
                                    description=(
                                        f"Test point '{tp.name}' on net '{tp.net}' at ({tx:.2f}, {ty:.2f}) collides with "
                                        f"pad '{p.name}' of component '{fp.name}' (net: '{p_net or '<no net>'}') on "
                                        f"layer '{fp_layer}' (dist: {pad_edge_dist:.3f}mm < {tp_r:.3f}mm)"
                                    ),
                                    actual_value=pad_edge_dist,
                                    expected_range=(tp_r, 100.0),
                                    location=(tx, ty, 0.0),
                                )
                            )
                        elif pad_edge_dist < tp_r + clearance_default - 1e-4:
                            violations.append(
                                DRCViolation(
                                    rule_name=DRCRuleName.CLEARANCE_VIOLATION,
                                    severity=DRCSeverity.ERROR,
                                    net_or_zone=f"{tp.name}<->{fp.name}.{p.name}",
                                    description=(
                                        f"Clearance violation between test point '{tp.name}' on net '{tp.net}' at "
                                        f"({tx:.2f}, {ty:.2f}) and pad '{p.name}' of component '{fp.name}' "
                                        f"(net: '{p_net or '<no net>'}') on layer '{fp_layer}' "
                                        f"(dist: {pad_edge_dist:.3f}mm < required {tp_r + clearance_default:.3f}mm)"
                                    ),
                                    actual_value=pad_edge_dist,
                                    expected_range=(tp_r + clearance_default, 100.0),
                                    location=(tx, ty, 0.0),
                                )
                            )

        # 7. Check silkscreen-to-pad and courtyard overlap
        for st in self.config.silkscreen_texts:
            sx, sy = st.position
            for mh in holes:
                dist = math.hypot(sx - mh.position_mm[0], sy - mh.position_mm[1])
                min_dist = (mh.drill_diameter_mm / 2.0) + 0.30
                if dist < min_dist:
                    violations.append(
                        DRCViolation(
                            rule_name="SILKSCREEN_PAD_OVERLAP",
                            severity=DRCSeverity.ERROR,
                            net_or_zone=st.text,
                            description=(
                                f"Silkscreen text '{st.text}' at ({sx:.2f}, {sy:.2f}) overlaps drill hole '{mh.name}'"
                            ),
                            actual_value=dist,
                            expected_range=(min_dist, 100.0),
                            location=(sx, sy, 0.0),
                        )
                    )
            for tp in self.config.test_points:
                dist = math.hypot(sx - tp.position_mm[0], sy - tp.position_mm[1])
                min_dist = (tp.pad_diameter_mm / 2.0) + 0.30
                if dist < min_dist:
                    violations.append(
                        DRCViolation(
                            rule_name="SILKSCREEN_PAD_OVERLAP",
                            severity=DRCSeverity.ERROR,
                            net_or_zone=st.text,
                            description=(
                                f"Silkscreen text '{st.text}' at ({sx:.2f}, {sy:.2f}) overlaps test point pad '{tp.name}'"
                            ),
                            actual_value=dist,
                            expected_range=(min_dist, 100.0),
                            location=(sx, sy, 0.0),
                        )
                    )
            if wiring:
                board_footprints = self.get_footprints_for_board(wiring)
                for fp in board_footprints:
                    fp_layer = getattr(fp, "layer", "F.Cu") or ("B.Cu" if fp.position[2] < 0 else "F.Cu")
                    pad_silk_layer = "B.SilkS" if fp_layer == "B.Cu" else "F.SilkS"
                    fx, fy = fp.position[0], fp.position[1]
                    for p in getattr(fp, "pins", []):
                        pad_type = getattr(p, "pad_type", "smd")
                        if pad_type != "thru_hole" and st.layer != pad_silk_layer:
                            continue
                        px, py = _get_pin_absolute_pos(fp, p)
                        pad_size = getattr(p, "pad_size_mm", (0.5, 0.5))
                        p_r = max(pad_size) / 2.0
                        dist = math.hypot(sx - px, sy - py)
                        min_dist = p_r + 0.30
                        if dist < min_dist:
                            violations.append(
                                DRCViolation(
                                    rule_name="SILKSCREEN_PAD_OVERLAP",
                                    severity=DRCSeverity.ERROR,
                                    net_or_zone=st.text,
                                    description=(
                                        f"Silkscreen text '{st.text}' at ({sx:.2f}, {sy:.2f}) overlaps pad '{p.name}' "
                                        f"on component '{fp.name}' at ({px:.2f}, {py:.2f})"
                                    ),
                                    actual_value=dist,
                                    expected_range=(min_dist, 100.0),
                                    location=(sx, sy, 0.0),
                                )
                            )

        for sg in getattr(self.config, "silkscreen_graphics", []):
            sx, sy = sg.position
            for mh in holes:
                dist = math.hypot(sx - mh.position_mm[0], sy - mh.position_mm[1])
                min_dist = (mh.drill_diameter_mm / 2.0) + 0.30
                if dist < min_dist:
                    violations.append(
                        DRCViolation(
                            rule_name="SILKSCREEN_PAD_OVERLAP",
                            severity=DRCSeverity.ERROR,
                            net_or_zone=f"graphic_{sg.shape}",
                            description=(
                                f"Silkscreen graphic '{sg.shape}' at ({sx:.2f}, {sy:.2f}) overlaps drill hole '{mh.name}'"
                            ),
                            actual_value=dist,
                            expected_range=(min_dist, 100.0),
                            location=(sx, sy, 0.0),
                        )
                    )
            for tp in self.config.test_points:
                dist = math.hypot(sx - tp.position_mm[0], sy - tp.position_mm[1])
                min_dist = (tp.pad_diameter_mm / 2.0) + 0.30
                if dist < min_dist:
                    violations.append(
                        DRCViolation(
                            rule_name="SILKSCREEN_PAD_OVERLAP",
                            severity=DRCSeverity.ERROR,
                            net_or_zone=f"graphic_{sg.shape}",
                            description=(
                                f"Silkscreen graphic '{sg.shape}' at ({sx:.2f}, {sy:.2f}) overlaps test point pad '{tp.name}'"
                            ),
                            actual_value=dist,
                            expected_range=(min_dist, 100.0),
                            location=(sx, sy, 0.0),
                        )
                    )
            if wiring:
                board_footprints = self.get_footprints_for_board(wiring)
                for fp in board_footprints:
                    fp_layer = getattr(fp, "layer", "F.Cu") or ("B.Cu" if fp.position[2] < 0 else "F.Cu")
                    pad_silk_layer = "B.SilkS" if fp_layer == "B.Cu" else "F.SilkS"
                    fx, fy = fp.position[0], fp.position[1]
                    for p in getattr(fp, "pins", []):
                        pad_type = getattr(p, "pad_type", "smd")
                        if pad_type != "thru_hole" and sg.layer != pad_silk_layer:
                            continue
                        px, py = _get_pin_absolute_pos(fp, p)
                        pad_size = getattr(p, "pad_size_mm", (0.5, 0.5))
                        p_r = max(pad_size) / 2.0
                        dist = math.hypot(sx - px, sy - py)
                        min_dist = p_r + 0.30
                        if dist < min_dist:
                            violations.append(
                                DRCViolation(
                                    rule_name="SILKSCREEN_PAD_OVERLAP",
                                    severity=DRCSeverity.ERROR,
                                    net_or_zone=f"graphic_{sg.shape}",
                                    description=(
                                        f"Silkscreen graphic '{sg.shape}' at ({sx:.2f}, {sy:.2f}) overlaps pad '{p.name}' "
                                        f"on component '{fp.name}' at ({px:.2f}, {py:.2f})"
                                    ),
                                    actual_value=dist,
                                    expected_range=(min_dist, 100.0),
                                    location=(sx, sy, 0.0),
                                )
                            )

        # 8. Check trace-to-capacitive-sensor copper collisions and clearance violations
        target_shape = getattr(self.config, "shape_ref", None)
        sensors = [
            s
            for s in getattr(self.config, "capacitive_sensors", [])
            if (target_shape and getattr(s, "shape_ref", None) == target_shape)
            or (self.is_flex and getattr(s, "shape_ref", None) in (None, "flex_tail"))
            or (not self.is_flex and getattr(s, "shape_ref", None) not in ("flex_tail",))
        ]
        for s in sensors:
            s_layer = getattr(s, "layer", "F.Cu")
            s_center = getattr(s, "center_mm", (0.0, 0.0))
            from provider.pcb.capacitive import CapacitiveSensingGenerator

            s_geom = CapacitiveSensingGenerator(s, center=s_center).generate()
            sensor_copper: List[Tuple[str, List[Tuple[float, float]]]] = []
            if s.tx_pin:
                for poly in s_geom.tx_fingers:
                    sensor_copper.append((s.tx_pin, poly))
            if s.rx_pin:
                for poly in s_geom.rx_fingers:
                    sensor_copper.append((s.rx_pin, poly))
            if getattr(s, "drive_shield", False) and s_geom.guard_ring:
                sensor_copper.append((getattr(s, "shield_net", "GND"), s_geom.guard_ring))

            for s_net, poly in sensor_copper:
                poly_min_x = min(pt[0] for pt in poly)
                poly_max_x = max(pt[0] for pt in poly)
                poly_min_y = min(pt[1] for pt in poly)
                poly_max_y = max(pt[1] for pt in poly)

                for tr in traces:
                    if tr.layer != s_layer or tr.net == s_net:
                        continue
                    margin = (tr.width_mm / 2.0) + clearance_default
                    if (
                        poly_min_x - margin > max(tr.start_mm[0], tr.end_mm[0])
                        or poly_max_x + margin < min(tr.start_mm[0], tr.end_mm[0])
                        or poly_min_y - margin > max(tr.start_mm[1], tr.end_mm[1])
                        or poly_max_y + margin < min(tr.start_mm[1], tr.end_mm[1])
                    ):
                        continue

                    dist = _dist_segment_to_polygon(tr.start_mm, tr.end_mm, poly)
                    copper_thresh = tr.width_mm / 2.0
                    if dist < copper_thresh - 1e-4:
                        violations.append(
                            DRCViolation(
                                rule_name="TRACE_SHORT_CIRCUIT",
                                severity=DRCSeverity.ERROR,
                                net_or_zone=f"{s.name}.{s_net}<->{tr.net}",
                                description=(
                                    f"Trace on net '{tr.net}' on layer '{tr.layer}' collides with capacitive sensor "
                                    f"'{s.name}' on net '{s_net}' (dist: {dist:.3f}mm < copper threshold {copper_thresh:.3f}mm)"
                                ),
                                actual_value=dist,
                                expected_range=(copper_thresh, 100.0),
                                location=(tr.start_mm[0], tr.start_mm[1], 0.0),
                            )
                        )
                    elif dist < copper_thresh + clearance_default - 1e-4:
                        violations.append(
                            DRCViolation(
                                rule_name="CLEARANCE_VIOLATION",
                                severity=DRCSeverity.ERROR,
                                net_or_zone=f"{s.name}.{s_net}<->{tr.net}",
                                description=(
                                    f"Clearance violation between trace on net '{tr.net}' on layer '{tr.layer}' "
                                    f"and capacitive sensor '{s.name}' on net '{s_net}' "
                                    f"(dist: {dist:.3f}mm < required {copper_thresh + clearance_default:.3f}mm)"
                                ),
                                actual_value=dist,
                                expected_range=(copper_thresh + clearance_default, 100.0),
                                location=(tr.start_mm[0], tr.start_mm[1], 0.0),
                            )
                        )

        return violations

    def check_antennae(self, wiring: Any) -> List[DRCViolation]:
        """Detect open-ended stubs and antenna traces that radiate EMI or fail signal integrity."""
        violations: List[DRCViolation] = []
        traces = self.config.traces
        vias = self.config.vias
        test_points = self.config.test_points
        copper_regions = self.config.copper_regions

        if not traces:
            return violations

        # Pre-collect all valid termination targets per net and layer
        # 1. Component pin pads
        footprints = self.get_footprints_for_board(wiring)
        pin_targets: Dict[str, List[Tuple[float, float, str, float]]] = {}
        for fp in footprints:
            fp_x, fp_y = fp.position[0], fp.position[1]
            fp_layer = getattr(fp, "layer", "F.Cu") or ("B.Cu" if fp.position[2] < 0 else "F.Cu")
            for p in getattr(fp, "pins", []):
                p_net = ""
                if wiring and hasattr(wiring, "nets"):
                    for n in wiring.nets:
                        for comp_name, pin_name in n.pins:
                            if comp_name == fp.name and pin_name == p.name:
                                p_net = n.name
                                break
                        if p_net:
                            break
                if not p_net:
                    continue

                px, py = _get_pin_absolute_pos(fp, p)
                pad_type = getattr(p, "pad_type", "smd")
                pad_size = getattr(p, "pad_size_mm", (0.5, 0.5))
                pad_r = max(pad_size) / 2.0
                target_layer = "all" if pad_type == "thru_hole" else fp_layer
                if p_net not in pin_targets:
                    pin_targets[p_net] = []
                pin_targets[p_net].append((px, py, target_layer, pad_r))

        # 2. Vias per net
        via_targets: Dict[str, List[Tuple[float, float, str, str, float]]] = {}
        for v in vias:
            if v.net not in via_targets:
                via_targets[v.net] = []
            via_targets[v.net].append(
                (v.position_mm[0], v.position_mm[1], v.layer_start, v.layer_end, v.pad_diameter_mm / 2.0)
            )

        # 3. Test points per net (through-hole, valid on all copper layers)
        tp_targets: Dict[str, List[Tuple[float, float, str, float]]] = {}
        for tp in test_points:
            if tp.net not in tp_targets:
                tp_targets[tp.net] = []
            tp_targets[tp.net].append((tp.position_mm[0], tp.position_mm[1], "all", tp.pad_diameter_mm / 2.0))

        # 4. Capacitive sensor terminals per net
        for s in getattr(self.config, "capacitive_sensors", []):
            scx, scy = getattr(s, "center_mm", (0.0, 0.0))
            sw, sl = getattr(s, "area_mm", (10.0, 10.0))
            s_layer = getattr(s, "layer", "F.Cu")
            term_r = max(sl / 2.0, 1.0)
            if s.shape == "interdigital":
                tx_x = (scx + sw / 2.0) if getattr(s, "mirror_x", False) else (scx - sw / 2.0)
                rx_x = (scx - sw / 2.0) if getattr(s, "mirror_x", False) else (scx + sw / 2.0)
                if s.tx_pin:
                    pin_targets.setdefault(s.tx_pin, []).append((tx_x, scy, s_layer, term_r))
                if s.rx_pin:
                    pin_targets.setdefault(s.rx_pin, []).append((rx_x, scy, s_layer, term_r))
            elif s.shape in ("loop", "perimeter_loop"):
                loop_r = max(sw, sl, 1.0)
                if s.tx_pin:
                    pin_targets.setdefault(s.tx_pin, []).append((scx, scy, s_layer, loop_r))
                if s.rx_pin:
                    pin_targets.setdefault(s.rx_pin, []).append((scx, scy, s_layer, loop_r))
            else:
                if s.tx_pin:
                    pin_targets.setdefault(s.tx_pin, []).append((scx - sw / 2.0, scy, s_layer, term_r))
                if s.rx_pin:
                    pin_targets.setdefault(s.rx_pin, []).append((scx, scy - sl / 2.0, s_layer, term_r))

        # Check both endpoints (start_mm, end_mm) of each trace segment
        for tr_idx, tr in enumerate(traces):
            for pt in (tr.start_mm, tr.end_mm):
                pt_x, pt_y = pt[0], pt[1]

                # Check connection to another trace of the same net and layer
                connected_to_trace = False
                for other_idx, other_tr in enumerate(traces):
                    if other_idx == tr_idx or other_tr.net != tr.net or other_tr.layer != tr.layer:
                        continue
                    if (
                        _dist_point_to_segment(pt, other_tr.start_mm, other_tr.end_mm)
                        <= (other_tr.width_mm / 2.0) + 0.05
                    ):
                        connected_to_trace = True
                        break
                if connected_to_trace:
                    continue

                # Check connection to a via of the same net (through-hole F.Cu..B.Cu spans inner layers)
                connected_to_via = False
                for vx, vy, l_start, l_end, v_r in via_targets.get(tr.net, []):
                    spans_layer = (
                        tr.layer in (l_start, l_end) or l_start == "all" or (l_start == "F.Cu" and l_end == "B.Cu")
                    )
                    if spans_layer and math.hypot(pt_x - vx, pt_y - vy) <= v_r + 0.10:
                        connected_to_via = True
                        break
                if connected_to_via:
                    continue

                # Check connection to a pin pad of the same net
                connected_to_pin = False
                for px, py, p_lay, p_r in pin_targets.get(tr.net, []):
                    if p_lay in (tr.layer, "all"):
                        if math.hypot(pt_x - px, pt_y - py) <= p_r + 0.10:
                            connected_to_pin = True
                            break
                if connected_to_pin:
                    continue

                # Check connection to a test point of the same net
                connected_to_tp = False
                for tx, ty, t_lay, tp_r in tp_targets.get(tr.net, []):
                    if t_lay in (tr.layer, "all"):
                        if math.hypot(pt_x - tx, pt_y - ty) <= tp_r + 0.10:
                            connected_to_tp = True
                            break
                if connected_to_tp:
                    continue

                # Check connection to a copper region / plane of the same net
                connected_to_plane = False
                for cr in copper_regions:
                    if cr.net == tr.net and cr.layer == tr.layer:
                        if _point_in_polygon(pt_x, pt_y, cr.polygon_points_mm):
                            connected_to_plane = True
                            break
                if connected_to_plane:
                    continue

                # If not connected to anything, flag antenna violation
                violations.append(
                    DRCViolation(
                        rule_name="ANTENNA_TRACE_DETECTED",
                        severity=DRCSeverity.ERROR,
                        net_or_zone=tr.net,
                        description=(
                            f"Dangling trace stub / antenna detected on net '{tr.net}' on layer '{tr.layer}' "
                            f"at ({pt_x:.2f}, {pt_y:.2f}) with no pad, via, test point, or connected trace"
                        ),
                        location=(pt_x, pt_y, 0.0),
                    )
                )

        return violations

    def check_schematic(self, wiring: Any) -> DRCViolationCollection:
        """Perform Schematic Design Rule Checks (DRC).

        Enforces:
        - SCHEMATIC_DANGLING_COMPONENT: Every component on every sheet has at least one connected pin in the netlist.
        - SCHEMATIC_SYMBOL_OVERLAP: No two component symbols on a sheet overlap in bounding envelope.
        - SCHEMATIC_NET_ANTENNA: No schematic net is an open 1-pin antenna without an off-page destination or termination.
        - SCHEMATIC_PAGE_TRANSITION_MISSING: Multi-sheet nets connect across all participating sheets without orphaned sheet nodes.
        """
        violations = DRCViolationCollection()
        if not self.config.schematic_sheets or not wiring:
            return violations

        footprints_map = {}
        if hasattr(wiring, "footprints"):
            if isinstance(wiring.footprints, dict):
                footprints_map = wiring.footprints
            elif isinstance(wiring.footprints, list):
                footprints_map = {fp.name: fp for fp in wiring.footprints}

        all_nets = getattr(wiring, "nets", [])
        pin_to_net: Dict[Tuple[str, str], str] = {}
        for net in all_nets:
            for pair in net.pins:
                if len(pair) >= 2:
                    pin_to_net[(pair[0], pair[1])] = net.name

        # 1. Check for single-pin nets / schematic antennas across the entire schematic
        for net in all_nets:
            net_u = net.name.upper()
            if net_u in ("GND", "VBUS", "3V3", "5V", "1V8", "1V2", "VBAT"):
                continue
            if len(net.pins) < 2:
                violations.add_error(
                    rule_name=DRCRuleName.SCHEMATIC_NET_ANTENNA,
                    net_or_zone=net.name,
                    description=(
                        f"Schematic net '{net.name}' is an open antenna with only {len(net.pins)} connected pin "
                        f"({net.pins[0] if net.pins else 'none'}) without an off-page destination or termination"
                    ),
                )

        # 2. Check multi-sheet page transitions ("page transitions replacing vias")
        comp_to_sheets: Dict[str, List[str]] = {}
        for sheet in self.config.schematic_sheets:
            for comp_name in sheet.components:
                comp_to_sheets.setdefault(comp_name, []).append(sheet.title)

        board_fps = self.get_footprints_for_board(wiring)
        board_comp_names = {fp.name for fp in board_fps}

        for net in all_nets:
            participating_sheets = set()
            orphan_pins = []
            for pair in net.pins:
                c_name = pair[0]
                if c_name in comp_to_sheets:
                    participating_sheets.update(comp_to_sheets[c_name])
                elif c_name in board_comp_names:
                    orphan_pins.append(pair)

            if orphan_pins and participating_sheets:
                violations.add_error(
                    rule_name=DRCRuleName.SCHEMATIC_PAGE_TRANSITION_MISSING,
                    net_or_zone=net.name,
                    description=(
                        f"Schematic net '{net.name}' connects to pin(s) {orphan_pins} belonging to component(s) "
                        f"not placed on any schematic sheet, resulting in a missing page transition"
                    ),
                )

            if len(participating_sheets) > 1:
                for sheet_title in participating_sheets:
                    sheet_pins = [p for p in net.pins if sheet_title in comp_to_sheets.get(p[0], [])]
                    if not sheet_pins:
                        violations.add_error(
                            rule_name=DRCRuleName.SCHEMATIC_PAGE_TRANSITION_MISSING,
                            net_or_zone=net.name,
                            description=(
                                f"Schematic net '{net.name}' connects across sheets {list(participating_sheets)} "
                                f"but missing valid page transition or pin connections on sheet '{sheet_title}'"
                            ),
                        )

        # 3. Per-sheet checks: Dangling components and symbol overlaps
        for sheet_idx, sheet in enumerate(self.config.schematic_sheets):
            sheet_fps = []
            for c in sheet.components:
                if c in footprints_map:
                    orig_fp = footprints_map[c]
                    if sheet.pin_breakouts and c in sheet.pin_breakouts:
                        allowed_pins = set(sheet.pin_breakouts[c])
                        orig_pin_names = {p.name for p in orig_fp.pins}
                        matched_pins = [
                            p
                            for p in orig_fp.pins
                            if p.name in allowed_pins
                            or (
                                getattr(p, "label", None) in allowed_pins
                                and getattr(p, "label", None) not in orig_pin_names
                            )
                        ]
                        sheet_fps.append(orig_fp.model_copy(update={"pins": matched_pins}))
                    else:
                        sheet_fps.append(orig_fp)

            # 3a. Dangling component check
            for fp in sheet_fps:
                if getattr(fp, "unconnected", False) or getattr(fp, "dnp", False):
                    continue
                connected_pins = [p for p in fp.pins if (fp.name, p.name) in pin_to_net]
                if not connected_pins:
                    violations.add_error(
                        rule_name=DRCRuleName.SCHEMATIC_DANGLING_COMPONENT,
                        net_or_zone=fp.name,
                        description=(
                            f"Component '{fp.name}' on schematic sheet {sheet_idx + 1} ('{sheet.title}') "
                            f"has no pins connected to any nets in the netlist"
                        ),
                    )

        # 3b. Symbol overlap, page boundary, and collinear wire overlap checks
        computed_symbol_boxes: Dict[int, List[Tuple[float, float, float, float, str]]] = {}
        computed_wire_segments: Dict[
            int, Tuple[List[Tuple[float, float, float, str]], List[Tuple[float, float, float, str]]]
        ] = {}
        computed_text_boxes: Dict[int, List[Tuple[float, float, float, float, str, str]]] = {}
        computed_passive_taps: Dict[int, List[Tuple[Any, str, Tuple[float, float]]]] = {}
        if (
            self.config
            and getattr(self.config, "schematic_sheets", None)
            and wiring
            and getattr(wiring, "footprints", None)
        ):
            from provider.schematic_diagram import SchematicDiagram

            diag = SchematicDiagram(wiring=wiring, pcb_config=self.config)
            computed_symbol_boxes = diag.compute_symbol_bounding_boxes()
            computed_wire_segments = diag.compute_sheet_wire_segments()
            computed_text_boxes = diag.compute_text_bounding_boxes()
            computed_passive_taps = diag.compute_passive_tap_points()

        for sheet_idx, sheet in enumerate(self.config.schematic_sheets):
            boxes = computed_symbol_boxes.get(sheet_idx + 1, [])
            for i, b1 in enumerate(boxes):
                for b2 in boxes[i + 1 :]:
                    if "DECOUPLING_CARD" in (b1[4], b2[4]):
                        other_name = b2[4] if b1[4] == "DECOUPLING_CARD" else b1[4]
                        if other_name.upper().startswith("C"):
                            continue
                    dx = abs(b1[0] - b2[0])
                    dy = abs(b1[1] - b2[1])
                    min_dx = (b1[2] + b2[2]) / 2.0
                    min_dy = (b1[3] + b2[3]) / 2.0
                    if dx < min_dx and dy < min_dy:
                        violations.add_error(
                            rule_name=DRCRuleName.SCHEMATIC_SYMBOL_OVERLAP,
                            net_or_zone=f"{b1[4]} & {b2[4]}",
                            description=(
                                f"Schematic symbol overlap on sheet {sheet_idx + 1} ('{sheet.title}'): "
                                f"Symbol '{b1[4]}' overlaps with '{b2[4]}' "
                                f"(dx={dx:.1f}mm < {min_dx:.1f}mm, dy={dy:.1f}mm < {min_dy:.1f}mm)"
                            ),
                            location=(b1[0], b1[1], 0.0),
                        )

            # 3c. Schematic page boundary check (BUG-068)
            for b in boxes:
                b_xmin = b[0] - b[2] / 2.0
                b_xmax = b[0] + b[2] / 2.0
                b_ymin = b[1] - b[3] / 2.0
                b_ymax = b[1] + b[3] / 2.0
                if b_xmin < 15.0 or b_xmax > 282.0 or b_ymin < 15.0 or b_ymax > 195.0:
                    violations.add_error(
                        rule_name=DRCRuleName.SCHEMATIC_PAGE_BOUNDARY_EXCEEDED,
                        net_or_zone=b[4],
                        description=(
                            f"Component '{b[4]}' on schematic sheet {sheet_idx + 1} ('{sheet.title}') "
                            f"exceeds page printable boundaries: bounds=({b_xmin:.1f}, {b_ymin:.1f}, {b_xmax:.1f}, {b_ymax:.1f})"
                        ),
                        location=(b[0], b[1], 0.0),
                    )

                # 3d. Title block and sheet header collision check (BUG-088)
                # Bottom-right title block: X in [200.0, 285.0], Y in [12.0, 46.0]
                if b_xmax > 200.0 and b_xmin < 285.0 and b_ymin < 46.0 and b_ymax > 12.0:
                    violations.add_error(
                        rule_name=DRCRuleName.SCHEMATIC_TITLE_BLOCK_COLLISION,
                        net_or_zone=b[4],
                        description=(
                            f"Symbol/card '{b[4]}' on sheet {sheet_idx + 1} ('{sheet.title}') "
                            f"overlaps schematic title block: bounds=({b_xmin:.1f}, {b_ymin:.1f}, {b_xmax:.1f}, {b_ymax:.1f})"
                        ),
                        location=(b[0], b[1], 0.0),
                    )

                # Top sheet header banner: X in [20.0, 280.0], Y in [184.0, 198.0]
                if b_ymax > 184.0 and b_ymin < 198.0 and b_xmax > 20.0 and b_xmin < 280.0:
                    violations.add_error(
                        rule_name=DRCRuleName.SCHEMATIC_HEADER_COLLISION,
                        net_or_zone=b[4],
                        description=(
                            f"Symbol/card '{b[4]}' on sheet {sheet_idx + 1} ('{sheet.title}') "
                            f"overlaps schematic sheet header: bounds=({b_xmin:.1f}, {b_ymin:.1f}, {b_xmax:.1f}, {b_ymax:.1f})"
                        ),
                        location=(b[0], b[1], 0.0),
                    )

            # 3e. Collinear wire segment overlap check (BUG-131)
            h_segs, v_segs = computed_wire_segments.get(sheet_idx + 1, ([], []))
            for i, s1 in enumerate(h_segs):
                for s2 in h_segs[i + 1 :]:
                    if abs(s1[2] - s2[2]) < 0.1:
                        overlap = min(s1[1], s2[1]) - max(s1[0], s2[0])
                        if overlap > 0.5:
                            violations.add_error(
                                rule_name=DRCRuleName.SCHEMATIC_WIRE_COLLINEAR_OVERLAP,
                                net_or_zone=f"{s1[3]} & {s2[3]}",
                                description=(
                                    f"Schematic horizontal wire overlap on sheet {sheet_idx + 1} ('{sheet.title}'): "
                                    f"Wire '{s1[3]}' overlaps with '{s2[3]}' at y={s1[2]:.1f}mm "
                                    f"(overlap={overlap:.1f}mm > 0.5mm)"
                                ),
                                location=(max(s1[0], s2[0]), s1[2], 0.0),
                            )
            for i, s1 in enumerate(v_segs):
                for s2 in v_segs[i + 1 :]:
                    if abs(s1[0] - s2[0]) < 0.1:
                        overlap = min(s1[2], s2[2]) - max(s1[1], s2[1])
                        if overlap > 0.5:
                            violations.add_error(
                                rule_name=DRCRuleName.SCHEMATIC_WIRE_COLLINEAR_OVERLAP,
                                net_or_zone=f"{s1[3]} & {s2[3]}",
                                description=(
                                    f"Schematic vertical wire overlap on sheet {sheet_idx + 1} ('{sheet.title}'): "
                                    f"Wire '{s1[3]}' overlaps with '{s2[3]}' at x={s1[0]:.1f}mm "
                                    f"(overlap={overlap:.1f}mm > 0.5mm)"
                                ),
                                location=(s1[0], max(s1[1], s2[1]), 0.0),
                            )

            # 3f. Text collision check (BUG-206)
            text_boxes = computed_text_boxes.get(sheet_idx + 1, [])
            for i, t1 in enumerate(text_boxes):
                for t2 in text_boxes[i + 1 :]:
                    t1_owner = t1[5].split(":")[0].split(".")[0]
                    t2_owner = t2[5].split(":")[0].split(".")[0]
                    if t1_owner == t2_owner:
                        continue

                    overlap_x = min(t1[2], t2[2]) - max(t1[0], t2[0])
                    overlap_y = min(t1[3], t2[3]) - max(t1[1], t2[1])
                    if overlap_x > 0.5 and overlap_y > 0.5:
                        violations.add_error(
                            rule_name=DRCRuleName.SCHEMATIC_TEXT_COLLISION,
                            net_or_zone=f"{t1[4]} & {t2[4]}",
                            description=(
                                f"Schematic text collision on sheet {sheet_idx + 1} ('{sheet.title}'): "
                                f"Text '{t1[4]}' on {t1[5]} overlaps with '{t2[4]}' on {t2[5]} "
                                f"(overlap_x={overlap_x:.1f}mm, overlap_y={overlap_y:.1f}mm)"
                            ),
                            location=(max(t1[0], t2[0]), max(t1[1], t2[1]), 0.0),
                        )

            # 3g. Text page boundary check (BUG-206)
            for t in text_boxes:
                if t[0] < 12.0 or t[2] > 282.0 or t[1] < 12.0 or t[3] > 195.0:
                    violations.add_error(
                        rule_name=DRCRuleName.SCHEMATIC_PAGE_BOUNDARY_EXCEEDED,
                        net_or_zone=t[4],
                        description=(
                            f"Text '{t[4]}' on schematic sheet {sheet_idx + 1} ('{sheet.title}') "
                            f"exceeds page printable boundaries: bounds=({t[0]:.1f}, {t[1]:.1f}, {t[2]:.1f}, {t[3]:.1f})"
                        ),
                        location=(t[0], t[1], 0.0),
                    )

            # 3h. Vertical passive connection check (SCHEMATIC_DISCONNECTED_PASSIVE)
            sheet_taps = computed_passive_taps.get(sheet_idx + 1, [])
            for fp, sig_net, (x_pull, y_base) in sheet_taps:
                is_connected = False
                for s in h_segs:
                    if s[3] == sig_net:
                        x_min = min(s[0], s[1])
                        x_max = max(s[0], s[1])
                        if abs(s[2] - y_base) < 0.2 and (x_min - 0.2 <= x_pull <= x_max + 0.2):
                            is_connected = True
                            break
                if not is_connected:
                    for s in v_segs:
                        if s[3] == sig_net:
                            y_min = min(s[1], s[2])
                            y_max = max(s[1], s[2])
                            if abs(s[0] - x_pull) < 0.2 and (y_min - 0.2 <= y_base <= y_max + 0.2):
                                is_connected = True
                                break
                if not is_connected:
                    violations.add_error(
                        rule_name=DRCRuleName.SCHEMATIC_DISCONNECTED_PASSIVE,
                        net_or_zone=f"{fp.name} ({sig_net})",
                        description=(
                            f"Schematic passive '{fp.name}' on sheet {sheet_idx + 1} ('{sheet.title}') "
                            f"is not connected to net '{sig_net}': tap point ({x_pull:.1f}, {y_base:.1f}) "
                            f"does not lie on any wire segment of '{sig_net}'"
                        ),
                        location=(x_pull, y_base, 0.0),
                    )

            # 3i. Multi-component on-sheet net connection check (SCHEMATIC_UNCONNECTED_PIN)
            # If two or more components displayed on the same sheet share a non-power/non-ground net,
            # there must be schematic wire segments on the sheet routing the connection.
            sheet_wired_nets = {s[3] for s in h_segs} | {s[3] for s in v_segs}
            sheet_sig_nets: Dict[str, List[Tuple[str, str]]] = defaultdict(list)
            for fp_name in sheet.components:
                fp_obj = footprints_map.get(fp_name)
                if not fp_obj:
                    continue
                layout_grid = getattr(sheet.layout, "grid_positions", {}) if sheet.layout else {}
                if fp_obj.name in (layout_grid or {}):
                    has_breakout = bool(sheet.pin_breakouts and fp_obj.name in sheet.pin_breakouts)
                    allowed_pins = sheet.pin_breakouts[fp_obj.name] if has_breakout else [p.name for p in fp_obj.pins]
                    for p in fp_obj.pins:
                        if p.name in allowed_pins:
                            net_n = pin_to_net.get((fp_obj.name, p.name))
                            if net_n and net_n.upper() not in GROUND_NET_NAMES and net_n.upper() not in POWER_NET_NAMES:
                                sheet_sig_nets[net_n].append((fp_obj.name, p.name))

            for net_n, pins_on_sheet in sheet_sig_nets.items():
                if len(pins_on_sheet) >= 2 and net_n not in sheet_wired_nets:
                    pin_list_str = ", ".join(f"{c}.{p}" for c, p in pins_on_sheet)
                    violations.add_error(
                        rule_name=DRCRuleName.SCHEMATIC_UNCONNECTED_PIN,
                        net_or_zone=net_n,
                        description=(
                            f"Net '{net_n}' connects multiple components on sheet {sheet_idx + 1} ('{sheet.title}') "
                            f"({pin_list_str}), but has no schematic wire segments routing the connection on this sheet"
                        ),
                    )

        # 4. Check that all components in the design have connected pins (BUG-088)
        for fp_name, fp in footprints_map.items():
            if getattr(fp, "unconnected", False) or getattr(fp, "dnp", False):
                continue
            connected_pins = [p for p in fp.pins if (fp.name, p.name) in pin_to_net]
            if not connected_pins:
                violations.add_error(
                    rule_name=DRCRuleName.SCHEMATIC_UNCONNECTED_COMPONENT,
                    net_or_zone=fp_name,
                    description=f"Component '{fp_name}' has no pins connected to any nets in the netlist",
                )

        return violations
