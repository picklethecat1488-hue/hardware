"""Behavioral unit and regression tests for library-first footprint/symbol import and DRC validation."""

import ast
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from model.footprint_library import (
    FootprintSourceKind,
    LibraryProvenanceModel,
    SymbolPinType,
    VerificationStatus,
)
from model.wiring import PinModel, PinSide
from provider.footprints import (
    FOOTPRINT_REGISTRY,
    VENDOR_KICAD_STDLIB_DIR,
    build_footprint_from_kicad_mod,
    export_declarative_footprint_python,
    load_manifest_entry,
    parse_kicad_mod,
    parse_kicad_sym,
    register_manifest_entry,
    resolve_library_source,
    vendor_kicad_footprint,
    vendor_ultra_librarian_package,
)
from provider.footprints.importer import MANIFEST_PATH, parse_sexp
from provider.pcb.drc import DRCRuleName, DRCSeverity, DRCViolation, PCBDesignRulesChecker
from provider.pcb.footprint import BuildFootprint, Pad, PadShape, PadType, transform_footprint_pin
from provider.pcb.footprint_drc import validate_footprints_and_symbols

ULTRA_FIXTURE_DIR = Path(__file__).parent / "fixtures" / "ultra_librarian"
ULTRA_MOD_FIXTURE = ULTRA_FIXTURE_DIR / "UL_DEMO_QFN4_EP.kicad_mod"
ULTRA_SYM_FIXTURE = ULTRA_FIXTURE_DIR / "UL_DEMO_QFN4_EP.kicad_sym"


def test_parse_sexp_roundtrip_and_errors() -> None:
    """Verify S-expression parser handles quoted escapes, numbers, and rejects malformed parens."""
    parsed = parse_sexp('(footprint "R_\\"0402\\"" (at -1.25 0.5 90) (tags "resistor"))')
    assert parsed[0][0] == "footprint"
    assert parsed[0][1] == 'R_"0402"'
    assert parsed[0][2] == ["at", -1.25, 0.5, 90]

    with pytest.raises(ValueError, match="Unexpected closing parenthesis"):
        parse_sexp("(footprint))")
    with pytest.raises(ValueError, match="Unclosed opening parenthesis"):
        parse_sexp("(footprint (at 0 0)")


def test_parse_vendored_kicad_mod_filters_paste_only_pads_and_transforms() -> None:
    """Verify .kicad_mod parser skips paste-only helper pads, rotates w/h, and recenters."""
    qfn20 = parse_kicad_mod(
        VENDOR_KICAD_STDLIB_DIR / "Package_DFN_QFN.pretty/QFN-20-1EP_3x3mm_P0.4mm_EP1.65x1.65mm.kicad_mod",
        source_kind=FootprintSourceKind.KICAD_STDLIB,
        source_library="Package_DFN_QFN.pretty",
    )
    assert len(qfn20.pads) == 21
    assert qfn20.body_size_mm == (3.0, 3.0)
    assert qfn20.sha256 and len(qfn20.sha256) == 64
    ep = next(p for p in qfn20.pads if p.number == "21")
    assert ep.position_mm == (0.0, 0.0)
    assert ep.size_mm == (1.65, 1.65)

    hdr = parse_kicad_mod(
        VENDOR_KICAD_STDLIB_DIR / "Connector_PinHeader_2.54mm.pretty/PinHeader_1x02_P2.54mm_Vertical.kicad_mod",
        recenter=True,
        rotate_deg=90.0,
    )
    assert len(hdr.pads) == 2
    assert hdr.pads[0].position_mm == (-1.27, 0.0)
    assert hdr.pads[1].position_mm == (1.27, 0.0)
    assert hdr.pads[0].drill_dia_mm == 1.0

    # Mirror Y flips Hirose connector entry edge deterministically
    fpc_raw = parse_kicad_mod(
        VENDOR_KICAD_STDLIB_DIR
        / "Connector_FFC-FPC.pretty/Hirose_FH12-30S-0.5SH_1x30-1MP_P0.50mm_Horizontal.kicad_mod",
        duplicate_pad_name_map={"MP": ["MP1", "MP2"]},
    )
    fpc_mir = parse_kicad_mod(
        VENDOR_KICAD_STDLIB_DIR
        / "Connector_FFC-FPC.pretty/Hirose_FH12-30S-0.5SH_1x30-1MP_P0.50mm_Horizontal.kicad_mod",
        mirror_y=True,
        duplicate_pad_name_map={"MP": ["MP1", "MP2"]},
    )
    assert fpc_raw.pads[0].position_mm == (-7.25, -1.85)
    assert fpc_mir.pads[0].position_mm == (-7.25, 1.85)
    assert [p.name for p in fpc_raw.pads if p.number == "MP"] == ["MP1", "MP2"]

    # Mirror X driven by manifest.yaml keeps J4 FPC-30P-0.5MM-TAB backed by vendored KiCad stdlib
    from provider.footprints import load_manifest_entry

    tab_entry = load_manifest_entry("FPC-30P-0.5MM-TAB")
    assert tab_entry.mirror_x is True
    assert tab_entry.mirror_y is False
    assert tab_entry.provenance is not None
    assert tab_entry.provenance.source_kind == FootprintSourceKind.KICAD_STDLIB
    j2_fp = FOOTPRINT_REGISTRY["FPC-30P-0.5MM"]()
    j4_fp = FOOTPRINT_REGISTRY["FPC-30P-0.5MM-TAB"]()
    assert len(j4_fp.pins) == len(j2_fp.pins) == 32
    for p2, p4 in zip(j2_fp.pins, j4_fp.pins):
        assert p4.name == p2.name
        assert p4.position[0] == pytest.approx(-p2.position[0])
        assert p4.position[1] == pytest.approx(p2.position[1])
        assert p4.pad_size_mm == p2.pad_size_mm


def test_parse_ultra_librarian_kicad_mod_and_sym_with_extends() -> None:
    """Verify Ultra Librarian .kicad_mod and .kicad_sym fixtures parse pins, extends, and NC flags."""
    fp_parsed = parse_kicad_mod(
        ULTRA_MOD_FIXTURE,
        source_kind=FootprintSourceKind.ULTRA_LIBRARIAN,
        source_library="ultra_librarian",
    )
    assert fp_parsed.name == "UL_DEMO_QFN4_EP"
    assert len(fp_parsed.pads) == 5  # 2 paste-only helper pads filtered out
    assert fp_parsed.body_size_mm == (3.0, 3.0)
    assert fp_parsed.courtyard_size_mm == (4.2, 4.2)

    symbols = parse_kicad_sym(
        ULTRA_SYM_FIXTURE,
        source_kind=FootprintSourceKind.ULTRA_LIBRARIAN,
        source_library="ultra_librarian",
    )
    assert set(symbols.keys()) == {"UL_DEMO_QFN4_EP", "UL_DEMO_QFN4_ALIAS"}

    base = symbols["UL_DEMO_QFN4_EP"]
    assert base.provenance.source_kind == FootprintSourceKind.ULTRA_LIBRARIAN
    assert base.provenance.mpn == "DEMO-QFN4-100"
    assert len(base.pins) == 5
    by_num = {p.number: p for p in base.pins}
    assert by_num["1"].electrical_type == SymbolPinType.POWER_IN
    assert by_num["2"].is_nc is True
    assert by_num["4"].is_nc is True  # RSVD_4 flagged as NC/RSVD
    assert by_num["3"].is_nc is False

    alias = symbols["UL_DEMO_QFN4_ALIAS"]
    assert len(alias.pins) == 5
    assert alias.footprint_ref == "UL_DEMO_QFN4_EP"
    assert alias.provenance.mpn == "DEMO-QFN4-200"


def test_library_source_precedence_and_vendoring(tmp_path: Path) -> None:
    """Verify precedence: kicad_stdlib (vendored > local) -> ultra_librarian -> manual_fallback."""
    vendor_dir = tmp_path / "vendor"
    local_kicad = tmp_path / "local_kicad"
    manifest_path = tmp_path / "manifest.yaml"

    # Tier 3: nothing present -> MANUAL_FALLBACK
    res_fallback = resolve_library_source(
        "MY_CUSTOM_PKG",
        kicad_rel_path="Missing.pretty/Missing.kicad_mod",
        vendor_dir=vendor_dir,
        kicad_footprint_dirs=[local_kicad],
    )
    assert res_fallback.source_kind == FootprintSourceKind.MANUAL_FALLBACK
    assert res_fallback.footprint_path is None

    # Tier 2: Ultra Librarian export vendored
    ul_prov = vendor_ultra_librarian_package(
        "UL_DEMO_QFN4_EP",
        ULTRA_MOD_FIXTURE,
        kicad_sym_path=ULTRA_SYM_FIXTURE,
        vendor_root=vendor_dir / "ultra_librarian",
        mpn="DEMO-QFN4-100",
        manifest_path=manifest_path,
    )
    assert ul_prov.source_kind == FootprintSourceKind.ULTRA_LIBRARIAN
    res_ul = resolve_library_source(
        "UL_DEMO_QFN4_EP",
        kicad_rel_path="Missing.pretty/Missing.kicad_mod",
        vendor_dir=vendor_dir,
        kicad_footprint_dirs=[local_kicad],
    )
    assert res_ul.source_kind == FootprintSourceKind.ULTRA_LIBRARIAN
    assert res_ul.vendored is True
    assert res_ul.symbol_path is not None and res_ul.symbol_path.endswith(".kicad_sym")

    # Tier 1b: local KiCad stdlib beats Ultra Librarian
    local_mod = local_kicad / "Custom.pretty" / "UL_DEMO_QFN4_EP.kicad_mod"
    local_mod.parent.mkdir(parents=True, exist_ok=True)
    local_mod.write_text(ULTRA_MOD_FIXTURE.read_text(encoding="utf-8"), encoding="utf-8")
    res_local = resolve_library_source(
        "UL_DEMO_QFN4_EP",
        kicad_rel_path="Custom.pretty/UL_DEMO_QFN4_EP.kicad_mod",
        vendor_dir=vendor_dir,
        kicad_footprint_dirs=[local_kicad],
    )
    assert res_local.source_kind == FootprintSourceKind.KICAD_STDLIB
    assert res_local.vendored is False

    # Tier 1a: vendored KiCad stdlib beats local KiCad install
    k_prov = vendor_kicad_footprint(
        "Custom.pretty/UL_DEMO_QFN4_EP.kicad_mod",
        source_root=local_kicad,
        vendor_root=vendor_dir / "kicad_stdlib",
    )
    register_manifest_entry("UL_DEMO_QFN4_EP", k_prov, manifest_path=manifest_path)
    res_vend = resolve_library_source(
        "UL_DEMO_QFN4_EP",
        kicad_rel_path="Custom.pretty/UL_DEMO_QFN4_EP.kicad_mod",
        vendor_dir=vendor_dir,
        kicad_footprint_dirs=[local_kicad],
    )
    assert res_vend.source_kind == FootprintSourceKind.KICAD_STDLIB
    assert res_vend.vendored is True

    manifest_data = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    assert manifest_data["UL_DEMO_QFN4_EP"]["provenance"]["source_kind"] == "kicad_stdlib"
    assert manifest_data["UL_DEMO_QFN4_EP"]["provenance"]["sha256"] == k_prov.sha256


def test_export_declarative_footprint_python_compiles_and_preserves_pads() -> None:
    """Verify code generator emits valid build123d Python matching parsed .kicad_mod pads."""
    parsed = parse_kicad_mod(ULTRA_MOD_FIXTURE, source_kind=FootprintSourceKind.ULTRA_LIBRARIAN)
    code = export_declarative_footprint_python(parsed, package_name="UL_DEMO_QFN4_EP", height_mm=0.8)
    ast.parse(code)
    assert '@footprint("UL_DEMO_QFN4_EP", dimensions=(3.0, 3.0, 0.8))' in code
    assert 'Pad(name="5", number="5"' in code
    assert "Box(3.0, 3.0, 0.8)" in code


def test_build_footprint_from_kicad_mod_and_bcu_mirroring() -> None:
    """Verify imported KiCad footprint matches Y-down and B.Cu X-mirroring conventions."""
    fp = build_footprint_from_kicad_mod(
        "Package_TO_SOT_SMD.pretty/SOT-23.kicad_mod",
        name="SOT-23",
        dimensions=(2.9, 1.3, 1.0),
    )
    assert fp.provenance is not None
    assert fp.provenance.source_kind == FootprintSourceKind.KICAD_STDLIB
    pin1 = next(p for p in fp.pins if p.number == "1")
    pin3 = next(p for p in fp.pins if p.number == "3")
    assert pin1.position[0] < 0.0 and pin1.position[1] < 0.0  # Top-left pin 1 in Y-down
    assert pin3.position[0] > 0.0
    mx, my = transform_footprint_pin(pin1.position[0], pin1.position[1], 0.0, is_bottom=True)
    assert mx == pytest.approx(-pin1.position[0])
    assert my == pytest.approx(pin1.position[1])


def test_all_registered_footprints_have_valid_provenance_and_manifest_sync() -> None:
    """Verify all 44 registered footprints carry provenance synced with manifest.yaml and pass DRC."""
    manifest = yaml.safe_load(MANIFEST_PATH.read_text(encoding="utf-8"))
    comps = []
    stdlib_count = 0
    for name, factory in sorted(FOOTPRINT_REGISTRY.items()):
        fp = factory()
        assert fp.provenance is not None, f"{name} missing provenance"
        assert fp.provenance.verification_status != VerificationStatus.UNVERIFIED
        assert name in manifest and "provenance" in manifest[name], f"{name} missing provenance in manifest.yaml"
        assert manifest[name]["provenance"]["source_kind"] == fp.provenance.source_kind.value
        if fp.provenance.source_kind == FootprintSourceKind.KICAD_STDLIB:
            stdlib_count += 1
        comps.append(SimpleNamespace(name=f"REF_{name}", package=name, pins=fp.pins, layer="F.Cu", mpn=None))

    assert stdlib_count >= 27
    hdr_entry = load_manifest_entry("pin_header_2x5_1.27mm")
    assert hdr_entry.mirror_y is True
    assert hdr_entry.provenance is not None and hdr_entry.provenance.source_kind == FootprintSourceKind.KICAD_STDLIB
    wson8 = FOOTPRINT_REGISTRY["WSON-8"]()
    wson8_ep = next(p for p in wson8.pins if p.name == "EP")
    assert wson8_ep.pad_size_mm == (3.4, 4.3)
    sw_push = FOOTPRINT_REGISTRY["SW_PUSH_SMD"]()
    assert {p.name for p in sw_push.pins} == {"1", "2", "3", "4"}
    assert {p.number for p in sw_push.pins} == {"1", "2", "3", "4"}
    assert sw_push.provenance is not None and sw_push.provenance.source_kind == FootprintSourceKind.KICAD_STDLIB
    violations = validate_footprints_and_symbols(
        footprints=comps,
        nets=[],
        rule_names=DRCRuleName,
        severity_cls=DRCSeverity,
        violation_cls=DRCViolation,
    )
    errors = [v for v in violations if v.severity == DRCSeverity.ERROR]
    warnings = [v for v in violations if v.severity == DRCSeverity.WARNING]
    assert errors == [], f"Unexpected footprint DRC errors: {[str(e) for e in errors]}"
    assert warnings == [], f"Unexpected footprint DRC warnings: {[str(w) for w in warnings]}"


def test_footprint_drc_detects_missing_unverified_drift_geometry_and_nc_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify every new symbol/footprint DRC rule flags invalid inputs as ERROR."""
    # 1. Unregistered package -> FOOTPRINT_PROVENANCE_MISSING
    v_missing = validate_footprints_and_symbols(
        footprints=[SimpleNamespace(name="U99", package="NONEXISTENT_PKG", pins=[], layer="F.Cu", mpn=None)],
        nets=[],
        rule_names=DRCRuleName,
        severity_cls=DRCSeverity,
        violation_cls=DRCViolation,
    )
    assert any(v.rule_name == DRCRuleName.FOOTPRINT_PROVENANCE_MISSING for v in v_missing)

    # 2. UNVERIFIED status + bad annular ring + oversized EP + duplicate coord
    bad_prov = LibraryProvenanceModel(
        source_kind=FootprintSourceKind.MANUAL_FALLBACK,
        source_library="hand_authored",
        verification_status=VerificationStatus.UNVERIFIED,
    )

    def _bad_fp() -> BuildFootprint:
        with BuildFootprint("BAD_TEST_PKG", dimensions=(2.0, 2.0, 0.8), provenance=bad_prov) as fp:
            Pad(
                name="1",
                number="1",
                position=(0.0, 0.0),
                size=(1.0, 1.0),
                shape=PadShape.CIRCLE,
                pad_type=PadType.THRU_HOLE,
                drill_dia_mm=0.95,
                side=PinSide.LEFT,
            )
            Pad(
                name="EP",
                number="2",
                position=(0.0, 0.0),
                size=(3.0, 3.0),
                shape=PadShape.RECT,
                pad_type=PadType.SMD,
                side=PinSide.BOTTOM,
            )
        return fp

    monkeypatch.setitem(FOOTPRINT_REGISTRY, "BAD_TEST_PKG", _bad_fp)
    bad_comp = SimpleNamespace(
        name="U_BAD",
        package="BAD_TEST_PKG",
        pins=[
            PinModel(name="GHOST_PIN", position=(0.0, 0.0, 0.0), pad_size_mm=(0.5, 0.5)),
            PinModel(name="NC1", position=(0.0, 0.0, 0.0), pad_size_mm=(0.5, 0.5)),
        ],
        layer="F.Cu",
        mpn="DEMO-QFN4-100",
    )
    active_net = SimpleNamespace(name="3V3", pins=[("U_BAD", "NC1"), ("U_OTHER", "1")])
    ul_sym = parse_kicad_sym(ULTRA_SYM_FIXTURE, source_kind=FootprintSourceKind.ULTRA_LIBRARIAN)["UL_DEMO_QFN4_EP"]

    v_bad = validate_footprints_and_symbols(
        footprints=[bad_comp],
        nets=[active_net],
        rule_names=DRCRuleName,
        severity_cls=DRCSeverity,
        violation_cls=DRCViolation,
        symbols={"U_BAD": ul_sym},
    )
    rules_hit = {v.rule_name for v in v_bad if v.severity == DRCSeverity.ERROR}
    assert DRCRuleName.FOOTPRINT_UNVERIFIED_FALLBACK in rules_hit
    assert DRCRuleName.FOOTPRINT_GEOMETRY_INVALID in rules_hit
    assert DRCRuleName.FOOTPRINT_PIN_PARITY_MISMATCH in rules_hit
    assert DRCRuleName.SYMBOL_FOOTPRINT_PARITY_MISMATCH in rules_hit
    assert DRCRuleName.NC_RSVD_PIN_CONNECTED in rules_hit

    # 3. SHA-256 library drift -> FOOTPRINT_LIBRARY_DRIFT
    drift_vendor = tmp_path / "kicad_stdlib"
    mod_dest = drift_vendor / "Package_TO_SOT_SMD.pretty" / "SOT-23.kicad_mod"
    mod_dest.parent.mkdir(parents=True, exist_ok=True)
    mod_dest.write_text(
        (VENDOR_KICAD_STDLIB_DIR / "Package_TO_SOT_SMD.pretty" / "SOT-23.kicad_mod").read_text(encoding="utf-8")
        + "\n; tampered\n",
        encoding="utf-8",
    )
    sot_fp = FOOTPRINT_REGISTRY["SOT-23"]()
    v_drift = validate_footprints_and_symbols(
        footprints=[SimpleNamespace(name="Q1", package="SOT-23", pins=sot_fp.pins, layer="F.Cu", mpn=None)],
        nets=[],
        rule_names=DRCRuleName,
        severity_cls=DRCSeverity,
        violation_cls=DRCViolation,
        vendor_kicad_dir=drift_vendor,
    )
    assert any(v.rule_name == DRCRuleName.FOOTPRINT_LIBRARY_DRIFT for v in v_drift)


def test_carrier_board_and_flex_tail_pass_full_drc_with_new_validators() -> None:
    """Verify CarrierBoardProvider passes full DRC including provenance, geometry, and NC checks."""
    from projects.carrier_board.provider import CarrierBoardProvider
    from provider import Mode

    provider = CarrierBoardProvider()
    wiring = provider.wiring

    cb_report = PCBDesignRulesChecker(provider.pcb_config).check_all(wiring=wiring)
    assert cb_report.passed, cb_report.summary()
    assert cb_report.error_count == 0
    assert cb_report.warning_count == 0

    tail_pcb = provider.flex_tail("flex_tail", None, Mode.DEFAULT)
    tail_report = PCBDesignRulesChecker(tail_pcb.to_pcb_config()).check_all(wiring=wiring)
    assert tail_report.passed, tail_report.summary()
    assert tail_report.error_count == 0
    assert tail_report.warning_count == 0
