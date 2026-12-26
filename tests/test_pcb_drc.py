"""Unit tests for PCB Design Rules Checking (DRC) engine."""

import math
import pytest
from model.pcb import (
    LayerType,
    StackupLayerModel,
    StackupModel,
    DifferentialPairModel,
    NetClassModel,
    FlexZoneModel,
    PCBConfig,
    TraceSegmentModel,
    ViaModel,
    MountingHoleModel,
    TestPointModel as PcbTestPointModel,
    SilkscreenTextModel,
)
from provider.pcb.drc import PCBDesignRulesChecker, DRCSeverity, DRCReport, DRCRuleName


@pytest.fixture
def four_layer_pcie_stackup() -> StackupModel:
    """Create a 4-layer PCIe stackup (Sig - GND - PWR - Sig)."""
    return StackupModel(
        layers=[
            StackupLayerModel(name="F.Cu", layer_type=LayerType.SIGNAL, thickness_mm=0.035),
            StackupLayerModel(
                name="Prepreg1", layer_type=LayerType.DIELECTRIC, thickness_mm=0.100, dielectric_constant=4.2
            ),
            StackupLayerModel(name="In1.Cu", layer_type=LayerType.GROUND, thickness_mm=0.035),
            StackupLayerModel(
                name="Core", layer_type=LayerType.DIELECTRIC, thickness_mm=1.000, dielectric_constant=4.4
            ),
            StackupLayerModel(name="In2.Cu", layer_type=LayerType.POWER, thickness_mm=0.035),
            StackupLayerModel(
                name="Prepreg2", layer_type=LayerType.DIELECTRIC, thickness_mm=0.100, dielectric_constant=4.2
            ),
            StackupLayerModel(name="B.Cu", layer_type=LayerType.SIGNAL, thickness_mm=0.035),
        ],
        finish="ENIG",
    )


@pytest.fixture
def base_pcb_config(four_layer_pcie_stackup: StackupModel) -> PCBConfig:
    """Create a valid PCBConfig with a PCIe differential pair net class."""
    diff_pair = DifferentialPairModel(
        name="PCIE_TX0",
        pos_net="PCIE_TX0_P",
        neg_net="PCIE_TX0_N",
        target_impedance_ohms=85.0,
        impedance_tolerance_percent=10.0,
        max_intra_pair_skew_mm=0.150,
        max_inter_pair_skew_mm=1.000,
        max_via_count=2,
    )
    net_class = NetClassModel(
        name="PCIe_Gen4",
        trace_width_mm=0.160,
        clearance_mm=0.120,
        via_dia_mm=0.45,
        via_drill_mm=0.20,
        diff_pairs=[diff_pair],
        require_ground_stitch_via=True,
        max_stitch_via_distance_mm=1.000,
    )
    return PCBConfig(
        name="ComputeCarrier",
        board_type="rigid",
        stackup=four_layer_pcie_stackup,
        dimensions_mm=(80.0, 50.0, 1.6),
        net_classes=[net_class],
    )


def test_drc_all_passing(base_pcb_config: PCBConfig):
    """Verify that a compliant design passes DRC with zero errors."""
    checker = PCBDesignRulesChecker(base_pcb_config)
    net_lengths = {
        "PCIE_TX0_P": 35.200,
        "PCIE_TX0_N": 35.250,  # intra skew = 0.050mm < 0.150mm
    }
    via_locations = {
        "PCIE_TX0_P": [(10.0, 10.0, "F.Cu", "B.Cu")],
        "PCIE_TX0_N": [(10.2, 10.0, "F.Cu", "B.Cu")],
    }
    gnd_vias = [(10.0, 10.5)]  # dist = 0.5mm < 1.0mm

    report = checker.check_all(
        net_lengths_mm=net_lengths,
        via_locations=via_locations,
        gnd_via_locations=gnd_vias,
    )

    assert report.passed
    assert report.error_count == 0
    assert "PASSED" in report.summary()


def test_drc_trace_width_too_thin(base_pcb_config: PCBConfig):
    """Verify violation when trace width is below fab minimum."""
    base_pcb_config.net_classes[0].trace_width_mm = 0.050  # < 0.075mm
    checker = PCBDesignRulesChecker(base_pcb_config)
    report = checker.check_all()

    assert not report.passed
    assert any(v.rule_name == "MIN_TRACE_WIDTH" and v.severity == DRCSeverity.ERROR for v in report.violations)


def test_drc_annular_ring_too_small(base_pcb_config: PCBConfig):
    """Verify violation when via annular ring is below standard minimum."""
    base_pcb_config.net_classes[0].via_dia_mm = 0.30
    base_pcb_config.net_classes[0].via_drill_mm = 0.25  # annular ring = 0.025mm < 0.100mm
    checker = PCBDesignRulesChecker(base_pcb_config)
    report = checker.check_all()

    assert not report.passed
    assert any(v.rule_name == "MIN_ANNULAR_RING" and v.severity == DRCSeverity.ERROR for v in report.violations)


def test_drc_impedance_mismatch(base_pcb_config: PCBConfig):
    """Verify violation when geometry produces impedance deviating from target tolerance."""
    # Drastically widen trace to drop impedance far below 85 ohms (to ~30-40 ohms)
    base_pcb_config.net_classes[0].trace_width_mm = 0.800
    checker = PCBDesignRulesChecker(base_pcb_config)
    report = checker.check_all()

    assert not report.passed
    assert any(v.rule_name == "DIFF_IMPEDANCE_MISMATCH" and v.severity == DRCSeverity.ERROR for v in report.violations)


def test_drc_intra_pair_skew_exceeded(base_pcb_config: PCBConfig):
    """Verify error when differential intra-pair skew exceeds budget."""
    checker = PCBDesignRulesChecker(base_pcb_config)
    net_lengths = {
        "PCIE_TX0_P": 30.000,
        "PCIE_TX0_N": 30.300,  # skew = 0.300mm > 0.150mm
    }
    report = checker.check_all(net_lengths_mm=net_lengths)

    assert not report.passed
    assert any(v.rule_name == "INTRA_PAIR_SKEW_EXCEEDED" and v.severity == DRCSeverity.ERROR for v in report.violations)


def test_drc_inter_pair_skew_warning(base_pcb_config: PCBConfig):
    """Verify warning when lane-to-lane inter-pair skew exceeds limit."""
    # Add second diff pair to net class
    diff_pair_1 = DifferentialPairModel(
        name="PCIE_TX1",
        pos_net="PCIE_TX1_P",
        neg_net="PCIE_TX1_N",
        target_impedance_ohms=85.0,
        max_inter_pair_skew_mm=1.000,
    )
    base_pcb_config.net_classes[0].diff_pairs.append(diff_pair_1)

    checker = PCBDesignRulesChecker(base_pcb_config)
    net_lengths = {
        "PCIE_TX0_P": 30.000,
        "PCIE_TX0_N": 30.050,  # lane 0 avg = 30.025
        "PCIE_TX1_P": 32.500,
        "PCIE_TX1_N": 32.550,  # lane 1 avg = 32.525 -> diff = 2.500mm > 1.0mm
    }
    report = checker.check_all(net_lengths_mm=net_lengths)

    assert any(
        v.rule_name == "INTER_PAIR_SKEW_EXCEEDED" and v.severity == DRCSeverity.WARNING for v in report.violations
    )


def test_drc_max_via_count_exceeded(base_pcb_config: PCBConfig):
    """Verify error when a high-speed signal has more vias than allowed."""
    checker = PCBDesignRulesChecker(base_pcb_config)
    via_locations = {
        "PCIE_TX0_P": [
            (10.0, 10.0, "F.Cu", "In2.Cu"),
            (15.0, 10.0, "In2.Cu", "B.Cu"),
            (20.0, 10.0, "B.Cu", "F.Cu"),  # 3 vias > max_via_count=2
        ]
    }
    report = checker.check_all(via_locations=via_locations)

    assert not report.passed
    assert any(v.rule_name == "MAX_VIA_COUNT_EXCEEDED" and v.severity == DRCSeverity.ERROR for v in report.violations)


def test_drc_missing_return_path_ground_stitch(base_pcb_config: PCBConfig):
    """Verify error when a high-speed via has no ground return stitching via nearby."""
    checker = PCBDesignRulesChecker(base_pcb_config)
    via_locations = {
        "PCIE_TX0_P": [(10.0, 10.0, "F.Cu", "B.Cu")],
    }
    gnd_vias = [(20.0, 20.0)]  # dist = 14.14mm >> max_stitch_via_distance_mm (1.0mm)
    report = checker.check_all(via_locations=via_locations, gnd_via_locations=gnd_vias)

    assert not report.passed
    assert any(
        v.rule_name == "RETURN_PATH_GND_STITCH_MISSING" and v.severity == DRCSeverity.ERROR for v in report.violations
    )


def test_drc_flex_bend_radius_rules(base_pcb_config: PCBConfig):
    """Verify error and warning for flex PCB bend radius violations."""
    # Flex zone with substrate=0.050, coverlay=0.025, copper=0.035 -> t_flex = 0.050 + 0.050 + 0.070 = 0.170mm
    # Static min = 6 * 0.170 = 1.02mm, Dynamic min = 10 * 0.170 = 1.70mm
    base_pcb_config.flex_zones = [
        FlexZoneModel(
            name="Zone_Static_Pass_Dynamic_Warn",
            bounds=((0.0, 0.0), (20.0, 10.0)),
            min_bend_radius_mm=1.20,  # 1.02 <= 1.20 < 1.70 -> WARNING
            substrate_thickness_mm=0.050,
            coverlay_thickness_mm=0.025,
        ),
        FlexZoneModel(
            name="Zone_Too_Tight",
            bounds=((25.0, 0.0), (45.0, 10.0)),
            min_bend_radius_mm=0.50,  # 0.50 < 1.02 -> ERROR
            substrate_thickness_mm=0.050,
            coverlay_thickness_mm=0.025,
        ),
    ]

    checker = PCBDesignRulesChecker(base_pcb_config)
    report = checker.check_all()

    assert not report.passed
    assert any(
        v.rule_name == "FLEX_BEND_RADIUS_TOO_TIGHT" and v.severity == DRCSeverity.ERROR for v in report.violations
    )
    assert any(
        v.rule_name == "FLEX_DYNAMIC_BEND_WARNING" and v.severity == DRCSeverity.WARNING for v in report.violations
    )


def test_drc_trace_short_circuit(base_pcb_config: PCBConfig):
    """Verify error when two traces of different nets intersect on the same layer."""
    t1 = TraceSegmentModel(
        start_mm=(-5.0, 0.0),
        end_mm=(5.0, 0.0),
        width_mm=0.20,
        layer="F.Cu",
        net="NET_A",
    )
    t2 = TraceSegmentModel(
        start_mm=(0.0, -5.0),
        end_mm=(0.0, 5.0),
        width_mm=0.20,
        layer="F.Cu",
        net="NET_B",
    )
    base_pcb_config.traces = [t1, t2]

    checker = PCBDesignRulesChecker(base_pcb_config)
    report = checker.check_all()

    assert not report.passed
    assert any(v.rule_name == "TRACE_SHORT_CIRCUIT" and v.severity == DRCSeverity.ERROR for v in report.violations)


def test_drc_trace_clearance_violation(base_pcb_config: PCBConfig):
    """Verify error when two traces of different nets pass closer than the required clearance."""
    t1 = TraceSegmentModel(
        start_mm=(-5.0, 0.0),
        end_mm=(5.0, 0.0),
        width_mm=0.20,
        layer="F.Cu",
        net="NET_A",
    )
    # Distance between centerlines is 0.25mm. Copper threshold is (0.2+0.2)/2 = 0.20mm.
    # Center distance 0.25mm means surface-to-surface gap is 0.05mm < 0.10mm clearance default.
    t2 = TraceSegmentModel(
        start_mm=(-5.0, 0.25),
        end_mm=(5.0, 0.25),
        width_mm=0.20,
        layer="F.Cu",
        net="NET_B",
    )
    base_pcb_config.traces = [t1, t2]

    checker = PCBDesignRulesChecker(base_pcb_config)
    report = checker.check_all()

    assert not report.passed
    assert any(v.rule_name == "CLEARANCE_VIOLATION" and v.severity == DRCSeverity.ERROR for v in report.violations)


def test_drc_via_trace_collision_and_clearance(base_pcb_config: PCBConfig):
    """Verify error when a via collides with or breaches clearance to a foreign net trace."""
    via = ViaModel(
        position_mm=(0.0, 0.0),
        pad_diameter_mm=0.45,
        drill_diameter_mm=0.20,
        layer_start="F.Cu",
        layer_end="B.Cu",
        net="NET_VIA",
    )
    # Collision: trace passes through center of via
    tr_collide = TraceSegmentModel(
        start_mm=(-2.0, 0.0),
        end_mm=(2.0, 0.0),
        width_mm=0.20,
        layer="F.Cu",
        net="NET_TRACE",
    )
    base_pcb_config.vias = [via]
    base_pcb_config.traces = [tr_collide]

    checker = PCBDesignRulesChecker(base_pcb_config)
    report = checker.check_all()

    assert not report.passed
    assert any(v.rule_name == "VIA_TRACE_COLLISION" and v.severity == DRCSeverity.ERROR for v in report.violations)


def test_drc_trace_outside_board_boundary(base_pcb_config: PCBConfig):
    """Verify error when a trace extends outside the board envelope or CAD outline."""
    # Board dimensions are 80.0 x 50.0 (half_w = 40.0, half_l = 25.0)
    t_outside = TraceSegmentModel(
        start_mm=(35.0, 0.0),
        end_mm=(45.0, 0.0),  # 45.0 > 40.0
        width_mm=0.20,
        layer="F.Cu",
        net="NET_A",
    )
    base_pcb_config.traces = [t_outside]

    checker = PCBDesignRulesChecker(base_pcb_config)
    report = checker.check_all()

    assert not report.passed
    assert any(
        v.rule_name == "TRACE_OUTSIDE_BOARD_BOUNDARY" and v.severity == DRCSeverity.ERROR for v in report.violations
    )


def test_drc_via_and_test_point_outside_board_boundary(base_pcb_config: PCBConfig):
    """Verify error when vias or test points are placed outside the board boundary."""
    via_outside = ViaModel(
        position_mm=(45.0, 0.0),  # 45.0 > 40.0
        pad_diameter_mm=0.45,
        drill_diameter_mm=0.20,
        layer_start="F.Cu",
        layer_end="B.Cu",
        net="NET_VIA",
    )
    tp_outside = PcbTestPointModel(
        name="TP_OUT",
        net="NET_TP",
        position_mm=(0.0, 30.0),  # 30.0 > 25.0
        pad_diameter_mm=1.40,
        drill_diameter_mm=0.80,
    )
    base_pcb_config.vias = [via_outside]
    base_pcb_config.test_points = [tp_outside]

    checker = PCBDesignRulesChecker(base_pcb_config)
    report = checker.check_all()

    assert not report.passed
    assert any(
        v.rule_name == "VIA_OUTSIDE_BOARD_BOUNDARY" and v.severity == DRCSeverity.ERROR for v in report.violations
    )
    assert any(
        v.rule_name == "TEST_POINT_OUTSIDE_BOARD_BOUNDARY" and v.severity == DRCSeverity.ERROR
        for v in report.violations
    )


def test_drc_disconnected_test_point_airwire(base_pcb_config: PCBConfig):
    """Verify error when a test point with an active net has no connecting trace."""
    from unittest.mock import MagicMock

    tp = PcbTestPointModel(
        name="TP_DISCONNECTED",
        net="NET_MONITOR",
        position_mm=(10.0, 10.0),
        pad_diameter_mm=1.40,
        drill_diameter_mm=0.80,
    )
    base_pcb_config.test_points = [tp]
    base_pcb_config.traces = []  # No traces connected to TP_DISCONNECTED

    wiring_mock = MagicMock()
    wiring_mock.footprints = []
    wiring_mock.nets = []

    checker = PCBDesignRulesChecker(base_pcb_config)
    report = checker.check_all(wiring=wiring_mock)

    assert not report.passed
    assert any(
        v.rule_name == "DISCONNECTED_TEST_POINT_AIRWIRE" and v.severity == DRCSeverity.ERROR for v in report.violations
    )


def test_drc_silkscreen_pad_overlap(base_pcb_config: PCBConfig):
    """Verify error when silkscreen text overlaps an exposed test point pad or mounting hole."""
    tp = PcbTestPointModel(
        name="TP1",
        net="NET_1",
        position_mm=(10.0, 10.0),
        pad_diameter_mm=1.40,
        drill_diameter_mm=0.80,
    )
    # Silkscreen placed directly on top of test point pad
    silk_overlap = SilkscreenTextModel(
        text="TP1",
        position=(10.1, 10.1),
        layer="F.Silkscreen",
    )
    base_pcb_config.test_points = [tp]
    base_pcb_config.silkscreen_texts = [silk_overlap]

    checker = PCBDesignRulesChecker(base_pcb_config)
    report = checker.check_all()

    assert not report.passed
    assert any(v.rule_name == "SILKSCREEN_PAD_OVERLAP" and v.severity == DRCSeverity.ERROR for v in report.violations)


def test_drc_antenna_detection(base_pcb_config: PCBConfig):
    """Verify DRC flags open-ended dangling trace stubs as ANTENNA_TRACE_DETECTED."""
    from unittest.mock import MagicMock
    from model.wiring import FootprintModel, PinModel, NetModel

    fp = FootprintModel(
        name="U1",
        package="SOIC-8",
        position=(0.0, 0.0, 0.0),
        dimensions=(4.0, 4.0, 1.0),
        pins=[PinModel(name="1", position=(-2.0, 0.0, 0.0), label="IN", side="left", pad_type="smd")],
    )
    net = NetModel(name="SIG_A", color="blue", pins=[("U1", "1")])

    wiring_mock = MagicMock()
    wiring_mock.footprints = [fp]
    wiring_mock.nets = [net]

    # Trace starts at U1.1 (-2.0, 0.0) and ends in open space (15.0, 0.0) without a via or pad
    dangling_tr = TraceSegmentModel(
        net="SIG_A",
        layer="F.Cu",
        width_mm=0.15,
        start_mm=(-2.0, 0.0),
        end_mm=(15.0, 0.0),
    )
    base_pcb_config.traces = [dangling_tr]
    base_pcb_config.vias = []
    base_pcb_config.test_points = []

    checker = PCBDesignRulesChecker(base_pcb_config)
    report = checker.check_all(wiring=wiring_mock)

    assert not report.passed
    assert any(v.rule_name == "ANTENNA_TRACE_DETECTED" and v.severity == DRCSeverity.ERROR for v in report.violations)

    # Now bridge the antenna with a via at (15.0, 0.0)
    base_pcb_config.vias = [
        ViaModel(
            position_mm=(15.0, 0.0),
            drill_diameter_mm=0.20,
            pad_diameter_mm=0.45,
            layer_start="F.Cu",
            layer_end="B.Cu",
            net="SIG_A",
        )
    ]
    report_fixed = checker.check_all(wiring=wiring_mock)
    assert not any(v.rule_name == "ANTENNA_TRACE_DETECTED" for v in report_fixed.violations)


def test_drc_test_point_trace_collision(base_pcb_config: PCBConfig):
    """Verify DRC catches traces of a different net short-circuiting into test point pads."""
    tp = PcbTestPointModel(
        name="TP_RX0_P",
        net="PCIE_RX0_P",
        position_mm=(-6.0, -22.0),
        pad_diameter_mm=1.40,
        drill_diameter_mm=0.80,
    )
    # A trace on net VLOAD_SW cuts through TP_RX0_P at (-6.0, -22.0)
    colliding_tr = TraceSegmentModel(
        net="VLOAD_SW",
        layer="B.Cu",
        width_mm=0.35,
        start_mm=(-6.0, -14.0),
        end_mm=(-6.0, -30.0),
    )
    base_pcb_config.test_points = [tp]
    base_pcb_config.traces = [colliding_tr]

    checker = PCBDesignRulesChecker(base_pcb_config)
    violations = checker.check_clearances_and_overlaps(wiring=None)

    assert any(
        v.rule_name == "TEST_POINT_TRACE_COLLISION" and "TP_RX0_P<->VLOAD_SW" in v.net_or_zone for v in violations
    )


def test_drc_test_point_pad_collision_and_clearance(base_pcb_config: PCBConfig):
    """Verify DRC catches test point pad overlaps, clearances, rotated B.Cu pads, and exempts same-net pads."""
    from model.wiring import FootprintModel, NetModel, PinModel, Wiring

    def _make_cap(name: str, x: float, y: float, layer: str = "F.Cu", yaw: float = 0.0) -> FootprintModel:
        return FootprintModel(
            name=name,
            package="0603",
            position=(x, y, 0.0),
            rotation=(0.0, 0.0, yaw),
            dimensions=(1.6, 0.8, 0.8),
            layer=layer,
            pins=[
                PinModel(
                    name="1",
                    number="1",
                    position=(-0.82, 0.0, 0.0),
                    pad_type="smd",
                    pad_shape="rect",
                    pad_size_mm=(0.8, 0.95),
                ),
                PinModel(
                    name="2",
                    number="2",
                    position=(0.82, 0.0, 0.0),
                    pad_type="smd",
                    pad_shape="rect",
                    pad_size_mm=(0.8, 0.95),
                ),
            ],
        )

    c_overlap = _make_cap("C21", -16.0, 21.0)  # pad 2 at (-15.18, 21.0), edge at x=-14.78, y=21.475
    c_clear = _make_cap("C22", 10.0, 10.0)  # pad 2 at (10.82, 10.0), edge at x=11.22
    c_same = _make_cap("C23", 0.0, 0.0)  # pad 2 at (0.82, 0.0), same net as TP_SAME
    c_rot = _make_cap("C24", -5.0, -5.0, layer="B.Cu", yaw=90.0)  # pad 2 rotated to (-5.0, -4.18)

    wiring = Wiring.from_models(
        footprints=[c_overlap, c_clear, c_same, c_rot],
        nets=[
            NetModel(name="GND", color="black", pins=[("C21", "2"), ("C22", "2"), ("C23", "2"), ("C24", "2")]),
        ],
    )
    base_pcb_config.test_points = [
        # TP11-style copper overlap against C21.2 (dist = 0.936mm < 1.000mm)
        PcbTestPointModel(
            name="TP_OVL", net="RESERVED", position_mm=(-14.0, 22.0), pad_diameter_mm=2.0, drill_diameter_mm=1.0
        ),
        # Clearance violation against C22.2 (edge gap = 0.03mm < default 0.10mm)
        PcbTestPointModel(
            name="TP_CLR", net="SIG_A", position_mm=(12.25, 10.0), pad_diameter_mm=2.0, drill_diameter_mm=1.0
        ),
        # Same-net pad exemption against C23.2 (GND)
        PcbTestPointModel(
            name="TP_SAME", net="GND", position_mm=(1.8, 0.0), pad_diameter_mm=2.0, drill_diameter_mm=1.0
        ),
        # Plated TP collides with rotated B.Cu pad C24.2 at (-5.0, -4.18) (x-span=0.95, y-span=0.8)
        PcbTestPointModel(
            name="TP_ROT", net="SIG_B", position_mm=(-5.0, -2.8), pad_diameter_mm=2.0, drill_diameter_mm=1.0
        ),
    ]

    violations = PCBDesignRulesChecker(base_pcb_config).check_clearances_and_overlaps(wiring=wiring)
    assert any(
        v.rule_name == DRCRuleName.TEST_POINT_PAD_COLLISION and v.net_or_zone == "TP_OVL<->C21.2" for v in violations
    )
    assert any(v.rule_name == DRCRuleName.CLEARANCE_VIOLATION and v.net_or_zone == "TP_CLR<->C22.2" for v in violations)
    assert any(
        v.rule_name == DRCRuleName.TEST_POINT_PAD_COLLISION and v.net_or_zone == "TP_ROT<->C24.2" for v in violations
    )
    assert not any("TP_SAME" in v.net_or_zone for v in violations)


def test_drc_severity_coverage_info_warning_error(base_pcb_config: PCBConfig):
    """Verify DRCReport properly classifies and tabulates ERROR, WARNING, and INFO severities."""
    # 1. INFO: Compliant flex zone bend radius
    info_zone = FlexZoneModel(
        name="compliant_flex",
        start_x_mm=10.0,
        length_mm=20.0,
        substrate_thickness_mm=0.05,
        coverlay_thickness_mm=0.025,
        min_bend_radius_mm=5.0,  # > 10x thickness (1.7mm)
    )
    # 2. WARNING: Flex zone bend radius between static and dynamic limit
    warning_zone = FlexZoneModel(
        name="warning_flex",
        start_x_mm=40.0,
        length_mm=20.0,
        substrate_thickness_mm=0.05,
        coverlay_thickness_mm=0.025,
        min_bend_radius_mm=1.2,  # Between static (1.02mm) and dynamic (1.7mm)
    )
    # 3. ERROR: Flex zone bend radius below static limit
    error_zone = FlexZoneModel(
        name="error_flex",
        start_x_mm=70.0,
        length_mm=20.0,
        substrate_thickness_mm=0.05,
        coverlay_thickness_mm=0.025,
        min_bend_radius_mm=0.5,  # < static (1.02mm)
    )
    base_pcb_config.flex_zones = [info_zone, warning_zone, error_zone]

    checker = PCBDesignRulesChecker(base_pcb_config)
    violations = checker.check_flex_rules()

    has_info = any(v.severity == DRCSeverity.INFO for v in violations)
    has_warning = any(v.severity == DRCSeverity.WARNING for v in violations)
    has_error = any(v.severity == DRCSeverity.ERROR for v in violations)

    assert has_info, "Expected at least one INFO severity violation"
    assert has_warning, "Expected at least one WARNING severity violation"
    assert has_error, "Expected at least one ERROR severity violation"

    report = DRCReport(passed=False, violations=violations)
    assert report.info_count >= 1
    assert report.warning_count >= 1
    assert report.error_count >= 1
    assert "Total Info:" in report.summary()


def test_find_empty_space_for_silkscreen_label():
    """Verify find_empty_space_for_label finds collision-free coordinates avoiding pads and holes."""
    from provider.pcb.silkscreen import find_empty_space_for_label

    # Obstacle at (10.0, 10.0) with radius 1.5mm (e.g. test point pad)
    obstacles = [(10.0, 10.0, 1.5)]
    board_bounds = (0.0, 0.0, 50.0, 50.0)

    # Search for label at base (10.0, 10.0)
    off_x, off_y = find_empty_space_for_label(
        base_x=10.0,
        base_y=10.0,
        label_w=3.0,
        label_h=1.0,
        circular_obstacles=obstacles,
        board_bounds=board_bounds,
        clearance=0.30,
        preferred_direction="north",
    )

    cand_x = 10.0 + off_x
    cand_y = 10.0 + off_y

    # Verify label center is at least (pad_r + label_h/2 + clearance) away from obstacle
    dist = math.hypot(cand_x - 10.0, cand_y - 10.0)
    min_dist = 1.5 + 0.5 + 0.30
    assert dist >= min_dist - 1e-4, f"Distance {dist} < required clearance {min_dist}"

    # Verify inside board bounds
    assert cand_x - 1.5 >= board_bounds[0]
    assert cand_x + 1.5 <= board_bounds[2]
    assert cand_y - 0.5 >= board_bounds[1]
    assert cand_y + 0.5 <= board_bounds[3]


@pytest.mark.slow
def test_carrier_board_carrier_and_flex_tail_zero_drc_errors_and_warnings():
    """Verify carrier_board carrier and flex tail subassembly both pass DRC with 0 errors and 0 warnings."""
    from projects.carrier_board.provider import CarrierBoardProvider
    from model.wiring import Wiring

    provider = CarrierBoardProvider()
    wiring = provider.wiring

    # 1. Carrier PCB check
    carrier_checker = PCBDesignRulesChecker(provider.pcb_config)
    carrier_report = carrier_checker.check_all(wiring=wiring)
    assert carrier_report.passed, f"Carrier DRC failed: {carrier_report.summary()}"
    assert carrier_report.error_count == 0, f"Carrier has {carrier_report.error_count} errors"
    assert carrier_report.warning_count == 0, f"Carrier has {carrier_report.warning_count} warnings"

    # 2. Flex tail PCB check
    flex_part = provider.part["flex_tail"]("flex_tail", None, None)
    flex_config = flex_part.to_pcb_config()
    if not flex_config.stackup:
        flex_config = flex_config.model_copy(update={"stackup": provider.pcb_config.stackup})
    flex_checker = PCBDesignRulesChecker(flex_config)
    flex_report = flex_checker.check_all(wiring=wiring)
    assert flex_report.passed, f"Flex tail DRC failed: {flex_report.summary()}"
    assert flex_report.error_count == 0, f"Flex tail has {flex_report.error_count} errors"
    assert flex_report.warning_count == 0, f"Flex tail has {flex_report.warning_count} warnings"


def test_drc_net_continuity_source_target_reachability(base_pcb_config: PCBConfig):
    """Verify DRC validates net segments are fully connected between source and target components."""
    from unittest.mock import MagicMock
    from model.wiring import FootprintModel, PinModel, NetModel

    # Source component U1 at (0.0, 0.0) with pin 1 at (-2.0, 0.0)
    fp_u1 = FootprintModel(
        name="U1",
        package="SOIC-8",
        position=(0.0, 0.0, 0.0),
        dimensions=(4.0, 4.0, 1.0),
        pins=[PinModel(name="1", position=(-2.0, 0.0, 0.0), label="OUT", side="left", pad_type="smd")],
    )
    # Target component U2 at (20.0, 0.0) with pin 2 at (-2.0, 0.0) -> global pos (18.0, 0.0)
    fp_u2 = FootprintModel(
        name="U2",
        package="SOIC-8",
        position=(20.0, 0.0, 0.0),
        dimensions=(4.0, 4.0, 1.0),
        pins=[PinModel(name="2", position=(-2.0, 0.0, 0.0), label="IN", side="left", pad_type="smd")],
    )
    net = NetModel(name="CTRL_SIG", color="green", pins=[("U1", "1"), ("U2", "2")])

    wiring_mock = MagicMock()
    wiring_mock.footprints = [fp_u1, fp_u2]
    wiring_mock.nets = [net]

    # Case 1: Pin not connected (U2.2 has no trace)
    tr_partial = TraceSegmentModel(
        net="CTRL_SIG",
        layer="F.Cu",
        width_mm=0.20,
        start_mm=(-2.0, 0.0),
        end_mm=(5.0, 0.0),
    )
    base_pcb_config.traces = [tr_partial]
    base_pcb_config.vias = []

    checker = PCBDesignRulesChecker(base_pcb_config)
    violations_missing = checker.check_net_continuity(wiring_mock)
    assert any(v.rule_name == "PIN_NOT_CONNECTED_TO_TRACE" and "U2.2" in v.net_or_zone for v in violations_missing)

    # Case 2: Broken trace in middle (U1 has a trace and U2 has a trace, but airwire/gap between them)
    tr_u2 = TraceSegmentModel(
        net="CTRL_SIG",
        layer="F.Cu",
        width_mm=0.20,
        start_mm=(10.0, 0.0),
        end_mm=(18.0, 0.0),
    )
    base_pcb_config.traces = [tr_partial, tr_u2]  # Gap between (5.0, 0.0) and (10.0, 0.0)
    violations_broken = checker.check_net_continuity(wiring_mock)
    assert any(v.rule_name == "NET_ROUTING_INCOMPLETE" and v.net_or_zone == "CTRL_SIG" for v in violations_broken)

    # Case 3: Fully connected from source U1 to target U2
    tr_bridge = TraceSegmentModel(
        net="CTRL_SIG",
        layer="F.Cu",
        width_mm=0.20,
        start_mm=(5.0, 0.0),
        end_mm=(10.0, 0.0),
    )
    base_pcb_config.traces = [tr_partial, tr_bridge, tr_u2]
    violations_complete = checker.check_net_continuity(wiring_mock)
    assert len(violations_complete) == 0, f"Expected 0 violations, got {violations_complete}"

    # Case 4: Disconnected trace segment floating on the net
    tr_orphan = TraceSegmentModel(
        net="CTRL_SIG",
        layer="F.Cu",
        width_mm=0.20,
        start_mm=(30.0, 30.0),
        end_mm=(35.0, 30.0),
    )
    base_pcb_config.traces = [tr_partial, tr_bridge, tr_u2, tr_orphan]
    violations_orphan_tr = checker.check_net_continuity(wiring_mock)
    assert any(
        v.rule_name == "DISCONNECTED_TRACE_SEGMENT" and v.net_or_zone == "CTRL_SIG" for v in violations_orphan_tr
    )

    # Case 5: Disconnected via on the net
    base_pcb_config.traces = [tr_partial, tr_bridge, tr_u2]
    from model.pcb import ViaModel, TestPointModel, MountingHoleModel

    via_orphan = ViaModel(
        net="CTRL_SIG",
        position_mm=(40.0, 40.0),
        pad_diameter_mm=0.6,
        drill_diameter_mm=0.3,
        layer_start="F.Cu",
        layer_end="B.Cu",
    )
    base_pcb_config.vias = [via_orphan]
    violations_orphan_via = checker.check_net_continuity(wiring_mock)
    assert any(v.rule_name == "DISCONNECTED_VIA" and v.net_or_zone == "CTRL_SIG" for v in violations_orphan_via)

    # Case 6: Disconnected test point pad/hole on the net
    base_pcb_config.vias = []
    tp_orphan = TestPointModel(
        name="TP_CTRL",
        net="CTRL_SIG",
        position_mm=(50.0, 50.0),
        pad_diameter_mm=1.0,
        hole_diameter_mm=0.5,
    )
    base_pcb_config.test_points = [tp_orphan]
    violations_orphan_tp = checker.check_net_continuity(wiring_mock)
    assert any(v.rule_name == "TEST_POINT_DISCONNECTED" and v.net_or_zone == "TP_CTRL" for v in violations_orphan_tp)

    # Case 7: Disconnected plated mounting hole on the net
    base_pcb_config.test_points = []
    mh_orphan = MountingHoleModel(
        name="MH_CTRL",
        net="CTRL_SIG",
        position_mm=(60.0, 60.0),
        drill_diameter_mm=2.0,
        pad_diameter_mm=3.0,
        plated=True,
    )
    base_pcb_config.mounting_holes = [mh_orphan]
    violations_orphan_mh = checker.check_net_continuity(wiring_mock)
    assert any(v.rule_name == "MOUNTING_HOLE_DISCONNECTED" and v.net_or_zone == "MH_CTRL" for v in violations_orphan_mh)

    # Case 8: All segments properly connected inline
    base_pcb_config.mounting_holes = []
    tp_connected = TestPointModel(
        name="TP_CTRL",
        net="CTRL_SIG",
        position_mm=(2.0, 0.0),  # directly along tr_partial
        pad_diameter_mm=1.0,
        hole_diameter_mm=0.5,
    )
    base_pcb_config.test_points = [tp_connected]
    violations_all_ok = checker.check_net_continuity(wiring_mock)
    assert len(violations_all_ok) == 0, f"Expected 0 violations, got {violations_all_ok}"


def test_drc_violation_collection_helpers():
    """Verify DRCViolationCollection methods construct typed violations with expected attributes."""
    from provider.pcb.drc import DRCViolationCollection, DRCViolation, DRCSeverity, DRCReport

    collection = DRCViolationCollection()
    assert len(collection) == 0
    assert isinstance(collection, list)

    # Test add_error
    err = collection.add_error("TEST_ERR", "NET_A", "An error occurred", actual_value=1.5, expected_range=(2.0, 3.0))
    assert isinstance(err, DRCViolation)
    assert err.severity == DRCSeverity.ERROR
    assert err.rule_name == "TEST_ERR"
    assert err.net_or_zone == "NET_A"
    assert len(collection) == 1

    # Test add_warning
    warn = collection.add_warning("TEST_WARN", "NET_B", "A warning occurred")
    assert warn.severity == DRCSeverity.WARNING
    assert len(collection) == 2

    # Test add_info
    info = collection.add_info("TEST_INFO", "ZONE_C", "Informational note")
    assert info.severity == DRCSeverity.INFO
    assert len(collection) == 3

    # Test add_boundary_violation
    bv_outline = collection.add_boundary_violation(
        "VIA_OUTSIDE_BOARD_BOUNDARY", "NET_V", "Via on net 'NET_V'", 12.5, -4.2, is_outline=True
    )
    assert bv_outline.severity == DRCSeverity.ERROR
    assert "CAD board boundary outline" in bv_outline.description
    assert bv_outline.location == (12.5, -4.2, 0.0)

    bv_env = collection.add_boundary_violation(
        "TEST_POINT_OUTSIDE_BOARD_BOUNDARY", "TP1", "Test point 'TP1'", 30.0, 10.0, is_outline=False
    )
    assert "board envelope" in bv_env.description

    # Test add_clearance_violation
    cv = collection.add_clearance_violation(
        "PAD_TO_PAD_CLEARANCE", "NET_P", "Clearance violation between pads", actual_distance=0.15, min_clearance=0.20
    )
    assert cv.actual_value == 0.15
    assert cv.expected_range == (0.20, float("inf"))

    # Test add_continuity_violation
    cont = collection.add_continuity_violation(
        "DISCONNECTED_NET", "NET_D", "Net is completely disconnected", severity=DRCSeverity.ERROR
    )
    assert cont.rule_name == "DISCONNECTED_NET"
    assert cont.severity == DRCSeverity.ERROR

    # Verify report integration
    report = DRCReport(passed=False, violations=collection)
    assert report.error_count == 5
    assert report.warning_count == 1
    assert report.info_count == 1


def test_kicad_drc_report_parser_synthetic():
    """Verify KiCadCLI.parse_drc_text parses rules, severities, items, and error counts."""
    from provider.pcb.kicad_cli import KiCadCLI, KiCadDRCSeverity

    sample_report = """** Drc report for carrier_board.kicad_pcb **
** Created on 2026-09-20T16:00:00 **
** Report includes: Errors, Warnings **

** Found 2 DRC violations **
[clearance]: Clearance violation ( clearance 0.2000 mm; actual 0.1000 mm)
    Local override; error
    @(10.0 mm, 20.0 mm): Pad 1 [NET_A] of R1 on F.Cu
    @(10.1 mm, 20.0 mm): Track [NET_B] on F.Cu, length 2.0 mm
[silk_over_copper]: Silkscreen clipped by solder mask
    Local override; warning
    @(15.0 mm, 25.0 mm): Segment of C1 on F.Silkscreen

** Found 1 unconnected pads **
[unconnected_items]: Missing connection between items
    Rule: netlist; error
    @(5.0 mm, 5.0 mm): Pad 2 [NET_C] of U1 on F.Cu

** Found 0 Footprint errors **

** End of Report **
"""
    report = KiCadCLI.parse_drc_text(sample_report)
    assert report.board_name == "carrier_board.kicad_pcb"
    assert report.violations_count == 2
    assert report.unconnected_count == 1
    assert report.footprint_errors_count == 0
    assert len(report.violations) == 3
    assert report.error_count == 2
    assert report.warning_count == 1
    assert not report.passed
    assert "clearance" in report.summary()


def test_trace_to_pad_clearance_drc_detection(base_pcb_config: PCBConfig):
    """Verify DRC detects clearance violation and short circuit between trace and neighboring pad (BUG-043)."""
    from unittest.mock import MagicMock
    from model.wiring import FootprintModel, PinModel, NetModel

    fp = FootprintModel(
        name="U1",
        package="SOIC-8",
        position=(0.0, 0.0, 0.0),
        dimensions=(4.0, 4.0, 1.0),
        pins=[
            PinModel(
                name="1", position=(0.0, 0.0, 0.0), label="IN", side="left", pad_type="smd", pad_size_mm=(0.5, 0.5)
            )
        ],
    )
    net_a = NetModel(name="NET_A", color="blue", pins=[("U1", "1")])
    net_b = NetModel(name="NET_B", color="red", pins=[])

    wiring_mock = MagicMock()
    wiring_mock.footprints = [fp]
    wiring_mock.nets = [net_a, net_b]

    # Trace on NET_B runs at distance 0.15mm from pad U1.1 (pad radius 0.25, trace half-width 0.10, required 0.45mm)
    tr_violating = TraceSegmentModel(
        net="NET_B",
        layer="F.Cu",
        width_mm=0.20,
        start_mm=(0.15, -2.0),
        end_mm=(0.15, 2.0),
    )
    base_pcb_config.traces = [tr_violating]
    base_pcb_config.vias = []

    checker = PCBDesignRulesChecker(base_pcb_config)
    report = checker.check_all(wiring=wiring_mock)
    assert not report.passed
    pad_violations = [v for v in report.violations if "U1.1" in v.net_or_zone]
    assert len(pad_violations) > 0


def test_via_connectivity_drc_detection(base_pcb_config: PCBConfig):
    """Verify DRC detects floating vias outside board envelope and single-layer vias (BUG-044)."""
    from unittest.mock import MagicMock
    from model.wiring import NetModel

    # Via 1: outside board envelope (dimensions: 60x40 -> half: 30x20)
    via_off = ViaModel(
        net="NET_OFF",
        position_mm=(50.0, 50.0),
        pad_diameter_mm=0.45,
        drill_diameter_mm=0.20,
        layer_start="F.Cu",
        layer_end="B.Cu",
    )
    # Via 2: inside board envelope, but only connected on F.Cu, not on B.Cu
    via_single = ViaModel(
        net="NET_SINGLE",
        position_mm=(5.0, 5.0),
        pad_diameter_mm=0.45,
        drill_diameter_mm=0.20,
        layer_start="F.Cu",
        layer_end="B.Cu",
    )
    tr_f = TraceSegmentModel(
        net="NET_SINGLE",
        layer="F.Cu",
        width_mm=0.20,
        start_mm=(0.0, 5.0),
        end_mm=(5.0, 5.0),
    )
    base_pcb_config.vias = [via_off, via_single]
    base_pcb_config.traces = [tr_f]

    wiring_mock = MagicMock()
    wiring_mock.footprints = []
    wiring_mock.nets = [
        NetModel(name="NET_OFF", pins=[], color="#ff0000"),
        NetModel(name="NET_SINGLE", pins=[], color="#00ff00"),
    ]

    checker = PCBDesignRulesChecker(base_pcb_config)
    violations = checker.check_via_connectivity(wiring_mock)
    assert any(v.rule_name == "VIA_OUTSIDE_BOARD_BOUNDARY" for v in violations)
    assert any(v.rule_name == "DISCONNECTED_VIA" for v in violations)


def test_drc_pin_name_mismatch(base_pcb_config: PCBConfig) -> None:
    """Verify DRC flags PIN_NAME_MISMATCH when wiring net declares mismatched pin name."""
    from unittest.mock import MagicMock
    from model.wiring import FootprintModel, PinModel, NetModel, LabelModel, PinSide

    fp = FootprintModel(
        name="U1",
        package="SOIC-8",
        position=(0.0, 0.0, 0.8),
        rotation=(0.0, 0.0, 0.0),
        dimensions=(5.0, 5.0, 1.5),
        label=LabelModel(text="U1"),
        pins=[
            PinModel(name="1", number="1", pin_name="GND", label="GND", side=PinSide.LEFT),
            PinModel(name="2", number="2", pin_name="VCC", label="VCC", side=PinSide.RIGHT),
        ],
    )
    wiring_mock = MagicMock()
    wiring_mock.footprints = [fp]
    # Net declares pin 1 as "VCC" instead of "GND"
    wiring_mock.nets = [
        NetModel(
            name="TEST_NET",
            pins=[("U1", "1"), ("U2", "1")],
            pin_names={("U1", "1"): "VCC"},
            color="#ff0000",
        ),
    ]

    checker = PCBDesignRulesChecker(base_pcb_config)
    violations = checker.check_netlist_connectivity(wiring_mock)
    mismatches = [v for v in violations if v.rule_name == DRCRuleName.PIN_NAME_MISMATCH]
    assert len(mismatches) == 1
    assert "Pin name mismatch on 'U1' pin '1'" in mismatches[0].description


def test_drc_signal_name_mismatch(base_pcb_config: PCBConfig) -> None:
    """Verify DRC flags SIGNAL_NAME_MISMATCH when net connected to pin conflicts with expected signal."""
    from unittest.mock import MagicMock
    from model.wiring import FootprintModel, PinModel, NetModel, LabelModel, PinSide

    fp = FootprintModel(
        name="J1",
        package="JST-PH-2P",
        position=(0.0, 0.0, 0.8),
        rotation=(0.0, 0.0, 0.0),
        dimensions=(5.0, 5.0, 1.5),
        label=LabelModel(text="J1"),
        pins=[
            PinModel(name="1", number="1", pin_name="GND", label="GND", signal_name="GND", side=PinSide.LEFT),
            PinModel(name="2", number="2", pin_name="3V3", label="3V3", signal_name="3V3", side=PinSide.RIGHT),
        ],
    )
    wiring_mock = MagicMock()
    wiring_mock.footprints = [fp]
    # Connecting wrong net "SPI_CLK" to pin 1 which expects "GND"
    wiring_mock.nets = [
        NetModel(
            name="SPI_CLK",
            pins=[("J1", "1"), ("U1", "4")],
            color="#ff0000",
        ),
        NetModel(
            name="3V3",
            pins=[("J1", "2"), ("U1", "8")],
            color="#00ff00",
        ),
    ]

    checker = PCBDesignRulesChecker(base_pcb_config)
    violations = checker.check_netlist_connectivity(wiring_mock)
    signal_mismatches = [v for v in violations if v.rule_name == DRCRuleName.SIGNAL_NAME_MISMATCH]
    assert len(signal_mismatches) == 1
    assert "Signal name mismatch on 'J1' pin '1'" in signal_mismatches[0].description
    assert "expects signal 'GND'" in signal_mismatches[0].description


def test_drc_signal_name_disconnected(base_pcb_config: PCBConfig) -> None:
    """Verify DRC flags SIGNAL_NAME_MISMATCH when footprint pin with signal_name is not connected to any net."""
    from unittest.mock import MagicMock
    from model.wiring import FootprintModel, PinModel, NetModel, LabelModel, PinSide

    fp = FootprintModel(
        name="J1",
        package="JST-PH-2P",
        position=(0.0, 0.0, 0.8),
        rotation=(0.0, 0.0, 0.0),
        dimensions=(5.0, 5.0, 1.5),
        label=LabelModel(text="J1"),
        pins=[
            PinModel(name="1", number="1", pin_name="GND", label="GND", signal_name="GND", side=PinSide.LEFT),
            PinModel(name="2", number="2", pin_name="3V3", label="3V3", signal_name="3V3", side=PinSide.RIGHT),
        ],
    )
    wiring_mock = MagicMock()
    wiring_mock.footprints = [fp]
    # Only pin 2 is connected to 3V3, pin 1 is unconnected
    wiring_mock.nets = [
        NetModel(
            name="3V3",
            pins=[("J1", "2"), ("U1", "8")],
            color="#00ff00",
        ),
    ]

    checker = PCBDesignRulesChecker(base_pcb_config)
    violations = checker.check_netlist_connectivity(wiring_mock)
    disconn = [v for v in violations if v.rule_name == DRCRuleName.SIGNAL_NAME_MISMATCH]
    assert len(disconn) == 1
    assert "expects signal 'GND', but is not connected to any net" in disconn[0].description


def test_drc_short_circuit_alias_pins(base_pcb_config: PCBConfig) -> None:
    """Verify DRC flags SHORT_CIRCUIT_DETECTED when conflicting nets connect to the same pin via aliases."""
    from unittest.mock import MagicMock
    from model.wiring import FootprintModel, PinModel, NetModel, LabelModel, PinSide

    fp = FootprintModel(
        name="Q1",
        package="SOT-23",
        position=(0.0, 0.0, 0.8),
        rotation=(0.0, 0.0, 0.0),
        dimensions=(3.0, 1.5, 1.0),
        label=LabelModel(text="Q1"),
        pins=[
            PinModel(name="1", number="1", pin_name="G", label="G", side=PinSide.LEFT),
            PinModel(name="2", number="2", pin_name="S", label="S", side=PinSide.BOTTOM),
            PinModel(name="3", number="3", pin_name="D", label="D", side=PinSide.RIGHT),
        ],
    )
    wiring_mock = MagicMock()
    wiring_mock.footprints = [fp]
    # Net 1 references pin by number "2", Net 2 references pin by pin_name "S"
    wiring_mock.nets = [
        NetModel(name="GND", pins=[("Q1", "2"), ("U1", "1")], color="#000000"),
        NetModel(name="VCC", pins=[("Q1", "S"), ("U1", "2")], color="#ff0000"),
    ]

    checker = PCBDesignRulesChecker(base_pcb_config)
    violations = checker.check_netlist_connectivity(wiring_mock)
    shorts = [v for v in violations if v.rule_name == DRCRuleName.SHORT_CIRCUIT_DETECTED]
    assert len(shorts) == 1
    assert "connected to conflicting nets: GND, VCC" in shorts[0].description


def test_drc_schematic_disconnected_passive() -> None:
    """Verify DRC detects SCHEMATIC_DISCONNECTED_PASSIVE when a vertical passive tap is disconnected."""
    from projects.carrier_board.provider import CarrierBoardProvider
    from model.wiring import Wiring
    from provider.schematic.wire_router import SchematicWireSegmentPlanner

    provider = CarrierBoardProvider()
    cfg = provider.pcb_config
    wiring = provider.wiring

    # 1. On valid board, verify zero SCHEMATIC_DISCONNECTED_PASSIVE violations
    checker = PCBDesignRulesChecker(cfg)
    violations = checker.check_schematic(wiring=wiring)
    disconnected = [v for v in violations.errors if v.rule_name == DRCRuleName.SCHEMATIC_DISCONNECTED_PASSIVE]
    assert len(disconnected) == 0, f"Expected 0 disconnected passives on valid board, got: {disconnected}"

    # 2. Simulate disconnected wire segment and assert DRC catches the violation
    orig_method = SchematicWireSegmentPlanner.compute_sheet_wire_segments_for_plan

    def disconnected_wire_compute(sheet_plan, all_nets, config=None):
        h, v, w, taps = orig_method(sheet_plan, all_nets, config)
        if "High-Speed BTLE" in sheet_plan.title:
            # Filter out segments connecting C19 to net NFC2
            h = [seg for seg in h if seg[3] != "NFC2"]
            v = [seg for seg in v if seg[3] != "NFC2"]
        return h, v, w, taps

    SchematicWireSegmentPlanner.compute_sheet_wire_segments_for_plan = staticmethod(disconnected_wire_compute)
    try:
        violations_broken = checker.check_schematic(wiring=wiring)
        broken_disconnected = [
            v for v in violations_broken.errors if v.rule_name == DRCRuleName.SCHEMATIC_DISCONNECTED_PASSIVE
        ]
        assert len(broken_disconnected) == 1
        assert "C19" in broken_disconnected[0].description
        assert "NFC2" in broken_disconnected[0].description
    finally:
        SchematicWireSegmentPlanner.compute_sheet_wire_segments_for_plan = orig_method


def test_drc_schematic_unconnected_pin() -> None:
    """Verify DRC detects SCHEMATIC_UNCONNECTED_PIN when multiple sheet components share an unrouted net."""
    from projects.carrier_board.provider import CarrierBoardProvider
    from model.wiring import Wiring
    from provider.schematic.wire_router import SchematicWireSegmentPlanner

    provider = CarrierBoardProvider()
    cfg = provider.pcb_config
    wiring = provider.wiring

    # 1. On valid board, verify zero SCHEMATIC_UNCONNECTED_PIN violations
    checker = PCBDesignRulesChecker(cfg)
    violations = checker.check_schematic(wiring=wiring)
    unconnected = [v for v in violations.errors if v.rule_name == DRCRuleName.SCHEMATIC_UNCONNECTED_PIN]
    assert len(unconnected) == 0, f"Expected 0 unconnected pin violations on valid board, got: {unconnected}"

    # 2. Simulate missing wire routing for NFC2 on Sheet 11 (U11 and J16)
    orig_method = SchematicWireSegmentPlanner.compute_sheet_wire_segments_for_plan

    def missing_wire_compute(sheet_plan, all_nets, config=None):
        h, v, w, taps = orig_method(sheet_plan, all_nets, config)
        if "High-Speed BTLE" in sheet_plan.title:
            # Completely remove wire segments for NFC2
            h = [seg for seg in h if seg[3] != "NFC2"]
            v = [seg for seg in v if seg[3] != "NFC2"]
        return h, v, w, taps

    SchematicWireSegmentPlanner.compute_sheet_wire_segments_for_plan = staticmethod(missing_wire_compute)
    try:
        violations_broken = checker.check_schematic(wiring=wiring)
        broken_unconnected = [
            v for v in violations_broken.errors if v.rule_name == DRCRuleName.SCHEMATIC_UNCONNECTED_PIN
        ]
        assert len(broken_unconnected) >= 1
        nfc2_violation = next(v for v in broken_unconnected if v.net_or_zone == "NFC2")
        assert "U11" in nfc2_violation.description
        assert "J16" in nfc2_violation.description
    finally:
        SchematicWireSegmentPlanner.compute_sheet_wire_segments_for_plan = orig_method


def test_drc_through_hole_via_bridges_inner_layers(base_pcb_config: PCBConfig) -> None:
    """Verify F.Cu..B.Cu through-hole vias bridge inner copper layers (In2.Cu) in continuity and antenna checks."""
    from model.pcb import LayerType, StackupLayerModel, StackupModel
    from model.wiring import FootprintModel, NetModel, PinModel, Wiring

    base_pcb_config.stackup = StackupModel(
        layers=[
            StackupLayerModel(name="F.Cu", layer_type=LayerType.SIGNAL, thickness_mm=0.035),
            StackupLayerModel(name="Prepreg1", layer_type=LayerType.DIELECTRIC, thickness_mm=0.1, material="FR4"),
            StackupLayerModel(name="In1.Cu", layer_type=LayerType.GROUND, thickness_mm=0.035),
            StackupLayerModel(name="Core", layer_type=LayerType.DIELECTRIC, thickness_mm=0.5, material="FR4"),
            StackupLayerModel(name="In2.Cu", layer_type=LayerType.SIGNAL, thickness_mm=0.035),
            StackupLayerModel(name="Prepreg2", layer_type=LayerType.DIELECTRIC, thickness_mm=0.1, material="FR4"),
            StackupLayerModel(name="B.Cu", layer_type=LayerType.SIGNAL, thickness_mm=0.035),
        ]
    )
    wiring = Wiring.from_models(
        footprints=[
            FootprintModel(
                name="U1",
                package="0402",
                position=(-5.0, 0.0, 0.0),
                dimensions=(1.0, 0.5, 0.4),
                layer="F.Cu",
                pins=[PinModel(name="1", position=(0.0, 0.0, 0.0), pad_type="smd", pad_size_mm=(0.5, 0.5))],
            ),
            FootprintModel(
                name="U2",
                package="0402",
                position=(5.0, 0.0, 0.0),
                dimensions=(1.0, 0.5, 0.4),
                layer="F.Cu",
                pins=[PinModel(name="1", position=(0.0, 0.0, 0.0), pad_type="smd", pad_size_mm=(0.5, 0.5))],
            ),
        ],
        nets=[NetModel(name="SIG_IN2", pins=[("U1", "1"), ("U2", "1")], color="#ff0000")],
    )
    base_pcb_config.vias = [
        ViaModel(
            net="SIG_IN2",
            position_mm=(-3.0, 0.0),
            pad_diameter_mm=0.36,
            drill_diameter_mm=0.16,
            layer_start="F.Cu",
            layer_end="B.Cu",
        ),
        ViaModel(
            net="SIG_IN2",
            position_mm=(3.0, 0.0),
            pad_diameter_mm=0.36,
            drill_diameter_mm=0.16,
            layer_start="F.Cu",
            layer_end="B.Cu",
        ),
    ]
    base_pcb_config.traces = [
        TraceSegmentModel(net="SIG_IN2", layer="F.Cu", width_mm=0.12, start_mm=(-5.0, 0.0), end_mm=(-3.0, 0.0)),
        TraceSegmentModel(net="SIG_IN2", layer="In2.Cu", width_mm=0.12, start_mm=(-3.0, 0.0), end_mm=(3.0, 0.0)),
        TraceSegmentModel(net="SIG_IN2", layer="F.Cu", width_mm=0.12, start_mm=(3.0, 0.0), end_mm=(5.0, 0.0)),
    ]

    report = PCBDesignRulesChecker(base_pcb_config).check_all(wiring=wiring)
    continuity_or_antenna = [
        v
        for v in report.violations
        if v.rule_name
        in (
            DRCRuleName.NET_ROUTING_INCOMPLETE,
            DRCRuleName.DISCONNECTED_TRACE_SEGMENT,
            DRCRuleName.ANTENNA_TRACE_DETECTED,
        )
    ]
    assert continuity_or_antenna == [], (
        f"Expected inner-layer trace bridged by F.Cu..B.Cu vias, got {continuity_or_antenna}"
    )


def test_drc_via_connectivity_checks_all_matching_copper_regions(base_pcb_config: PCBConfig) -> None:
    """Verify check_via_connectivity counts every containing CopperRegion plane layer for a stitching via."""
    from model.pcb import CopperRegionModel

    base_pcb_config.copper_regions = [
        CopperRegionModel(
            net="GND",
            layer="In1.Cu",
            polygon_points_mm=[(-20.0, -20.0), (20.0, -20.0), (20.0, 20.0), (-20.0, 20.0)],
        ),
        CopperRegionModel(
            net="GND",
            layer="In4.Cu",
            polygon_points_mm=[(-5.0, -5.0), (5.0, -5.0), (5.0, 5.0), (-5.0, 5.0)],
        ),
    ]
    base_pcb_config.traces = []
    base_pcb_config.vias = [
        ViaModel(
            net="GND",
            position_mm=(0.0, 0.0),
            pad_diameter_mm=0.36,
            drill_diameter_mm=0.16,
            layer_start="F.Cu",
            layer_end="B.Cu",
        ),
        ViaModel(
            net="GND",
            position_mm=(10.0, 10.0),
            pad_diameter_mm=0.36,
            drill_diameter_mm=0.16,
            layer_start="F.Cu",
            layer_end="B.Cu",
        ),
    ]
    violations = PCBDesignRulesChecker(base_pcb_config).check_via_connectivity()
    disconnected = [v for v in violations if v.rule_name == DRCRuleName.DISCONNECTED_VIA]
    assert len(disconnected) == 1
    assert disconnected[0].location[:2] == (10.0, 10.0)
