"""Unit tests for capacitive sensing electrode and flexible PCB ground hatch generator."""

import math
import pytest
from model.pcb import CapacitiveElectrodeModel
from provider.pcb.capacitive import CapacitiveSensingGenerator, CapacitiveGeometry, HatchLine


@pytest.fixture
def interdigital_sensor_config() -> CapacitiveElectrodeModel:
    """Create an interdigital capacitive sensor model."""
    return CapacitiveElectrodeModel(
        name="WaterLevelSensor",
        electrode_type="mutual",
        shape="interdigital",
        area_mm=(20.0, 30.0),
        pitch_mm=1.0,
        gap_mm=0.25,
        drive_shield=True,
        hatch_ground_pour=True,
        hatch_pitch_mm=1.0,
        hatch_line_width_mm=0.15,
    )


def test_interdigital_electrode_generation(interdigital_sensor_config: CapacitiveElectrodeModel):
    """Verify synthesis of interleaved TX and RX comb fingers and busbars."""
    gen = CapacitiveSensingGenerator(config=interdigital_sensor_config, center=(0.0, 0.0))
    geom: CapacitiveGeometry = gen.generate()

    assert geom.name == "WaterLevelSensor"
    # tx_fingers includes TX busbar + multiple comb fingers
    assert len(geom.tx_fingers) > 5
    # rx_fingers includes RX busbar + multiple comb fingers
    assert len(geom.rx_fingers) > 5

    # TX busbar should be at the west (-X) edge
    tx_busbar = geom.tx_fingers[0]
    xs_tx_busbar = [p[0] for p in tx_busbar]
    assert math.isclose(min(xs_tx_busbar), -10.0, abs_tol=1e-3)

    # RX busbar should be at the east (+X) edge
    rx_busbar = geom.rx_fingers[0]
    xs_rx_busbar = [p[0] for p in rx_busbar]
    assert math.isclose(max(xs_rx_busbar), 10.0, abs_tol=1e-3)

    # Guard ring should surround the 20x30 area plus offset
    assert len(geom.guard_ring) == 5  # Closed loop 4 corners + 1 to close
    xs_guard = [p[0] for p in geom.guard_ring]
    ys_guard = [p[1] for p in geom.guard_ring]
    assert min(xs_guard) < -10.0
    assert max(xs_guard) > 10.0
    assert min(ys_guard) < -15.0
    assert max(ys_guard) > 15.0


def test_hatched_ground_lines(interdigital_sensor_config: CapacitiveElectrodeModel):
    """Verify 45-degree cross-hatch line synthesis for flexible low-capacitance ground pour."""
    gen = CapacitiveSensingGenerator(config=interdigital_sensor_config, center=(5.0, 5.0))
    geom: CapacitiveGeometry = gen.generate()

    assert len(geom.hatch_lines) > 0
    slopes = []
    for line in geom.hatch_lines:
        assert math.isclose(line.width_mm, 0.15, abs_tol=1e-4)
        # Verify lines are within or at boundary bounds
        assert -5.0 <= line.start[0] <= 15.0
        assert -10.0 <= line.start[1] <= 20.0
        assert -5.0 <= line.end[0] <= 15.0
        assert -10.0 <= line.end[1] <= 20.0
        dx = line.end[0] - line.start[0]
        dy = line.end[1] - line.start[1]
        if abs(dx) > 1e-4:
            slopes.append(round(dy / dx, 2))

    # Must contain both +45 deg (+1.0 slope) and -45 deg (-1.0 slope) lines
    assert any(math.isclose(s, 1.0, abs_tol=0.1) for s in slopes)
    assert any(math.isclose(s, -1.0, abs_tol=0.1) for s in slopes)


def test_solid_touch_pad_generation():
    """Verify generation of solid touch pad geometry without comb fingers."""
    config = CapacitiveElectrodeModel(
        name="TouchButton",
        electrode_type="self",
        shape="pad",
        area_mm=(12.0, 12.0),
        drive_shield=False,
        hatch_ground_pour=False,
    )
    gen = CapacitiveSensingGenerator(config=config, center=(0.0, 0.0))
    geom = gen.generate()

    assert len(geom.tx_fingers) == 1
    assert len(geom.rx_fingers) == 0
    assert len(geom.guard_ring) == 0
    assert len(geom.hatch_lines) == 0

    pad_poly = geom.tx_fingers[0]
    assert len(pad_poly) == 4
    xs = [p[0] for p in pad_poly]
    ys = [p[1] for p in pad_poly]
    assert math.isclose(max(xs) - min(xs), 12.0, abs_tol=1e-4)
    assert math.isclose(max(ys) - min(ys), 12.0, abs_tol=1e-4)


def test_regression_bug_darting_mayfly_823_scope_and_cad_render_hollow_prox_loop() -> None:
    """Verify BUG-DARTING-MAYFLY-823: flex_tail sensors expand to hollow loop/combs/hatch instead of solid boxes."""
    import tempfile
    from pathlib import Path
    from projects.carrier_board.provider import CarrierBoardProvider
    from provider.pcb.cad_assembler import PCB3DAssembler
    from provider.scope.pipeline import ScopeGeometryPipeline

    prov = CarrierBoardProvider()
    ft_cfg = prov.flex_tail("flex_tail", None, None).to_pcb_config()

    # 1. Scope PCB metadata must contain zero solid bounding-box sensor pads and emit real net-tagged segments
    with tempfile.TemporaryDirectory() as td:
        payload = ScopeGeometryPipeline(cache_dir=Path(td)).load_geometry("carrier_board", "flex_tail", mode="PCB")
    meta = payload["pcb_metadata"]
    assert [p for p in meta["pads"] if p.get("is_sensor")] == []
    sensor_traces = [t for t in meta["traces"] if t.get("is_sensor")]
    prox_segs = [t for t in sensor_traces if t.get("sensor_name") == "PROXIMITY_SENSOR"]
    assert len(prox_segs) == 3
    assert all(t["net"] == "CAP_RX3" and t["layer"] == "F.Cu" and t["width"] == 0.3 for t in prox_segs)
    top_prox = next(t for t in prox_segs if abs(t["start"][1] - t["end"][1]) < 1e-3)
    assert math.isclose(top_prox["start"][0], -6.95, abs_tol=1e-3)
    assert math.isclose(top_prox["end"][0], 6.95, abs_tol=1e-3)
    hatch_segs = [t for t in sensor_traces if t["layer"] == "B.Cu"]
    assert len(hatch_segs) >= 200
    assert all(t["net"] == "GND" for t in hatch_segs)

    # 2. PCB3DAssembler pads must NOT emit a solid 13.9x41.8mm box for PROXIMITY_SENSOR
    assembler = PCB3DAssembler(pcb_config=ft_cfg, wiring=prov.wiring, pcb_name="flex_tail")
    _comps, pads_cmp = assembler.build_components_and_pads()
    assert pads_cmp is not None
    oversized = [s for s in pads_cmp.solids() if s.bounding_box().size.X > 12.0 and s.bounding_box().size.Y > 30.0]
    assert oversized == []


def test_regression_bug_flying_beetle_422_exporter_symmetric_loop_segments() -> None:
    """Verify BUG-FLYING-BEETLE-422: exporter.py emits symmetric F.Cu LOOP segments without interdigital cap inset."""
    import re
    import tempfile
    from pathlib import Path
    from projects.carrier_board.provider import CarrierBoardProvider
    from provider.pcb.exporter import PCBExporter

    prov = CarrierBoardProvider()
    ft_cfg = prov.flex_tail("flex_tail", None, None).to_pcb_config()
    exporter = PCBExporter(pcb_config=ft_cfg, wiring=prov.wiring, subassembly="flex_tail")

    with tempfile.TemporaryDirectory() as td:
        out_path = Path(td) / "flex_tail.kicad_pcb"
        exporter.export_kicad_pcb(out_path)
        text = out_path.read_text(encoding="utf-8")

    # Find all 0.3mm-wide F.Cu segments on the horizontal top leg of PROXIMITY_SENSOR
    cx = ft_cfg.sheet_center_x_mm
    cy = ft_cfg.sheet_center_y_mm
    expected_y = round(cy + (3.5 + 41.8 / 2.0), 4)
    expected_x1 = round(cx - 6.95, 4)
    expected_x2 = round(cx + 6.95, 4)

    segs = re.findall(
        r"\(segment\s+\(start\s+([-\d.]+)\s+([-\d.]+)\)\s+\(end\s+([-\d.]+)\s+([-\d.]+)\)\s+\(width\s+([-\d.]+)\)\s+\(layer\s+\"F\.Cu\"\)",
        text,
    )
    top_legs = [
        (float(x1), float(y1), float(x2), float(y2), float(w))
        for x1, y1, x2, y2, w in segs
        if math.isclose(float(w), 0.3, abs_tol=1e-3)
        and math.isclose(float(y1), expected_y, abs_tol=1e-3)
        and math.isclose(float(y2), expected_y, abs_tol=1e-3)
    ]
    assert len(top_legs) == 1, f"Expected 1 symmetric 0.3mm top loop leg at y={expected_y}, got: {top_legs}"
    x1, _y1, x2, _y2, _w = top_legs[0]
    assert math.isclose(x1, expected_x1, abs_tol=1e-3), f"Expected x1={expected_x1}, got {x1}"
    assert math.isclose(x2, expected_x2, abs_tol=1e-3), f"Expected x2={expected_x2}, got {x2}"
