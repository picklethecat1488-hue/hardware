"""Declarative through-hole (TH) footprints backed by library-first KiCad imports."""

from typing import Dict

from model.wiring import PinSide
from provider.pcb.footprint import BuildFootprint, footprint
from .importer import build_footprint_from_kicad_mod, load_manifest_entry


@footprint("pin_header_1x2", dimensions=(5.08, 2.54, 8.5))
def fp_pin_header_1x2() -> BuildFootprint:
    """1x2 2.54mm pitch through-hole vertical pin header imported from KiCad 10."""
    return build_footprint_from_kicad_mod(
        "Connector_PinHeader_2.54mm.pretty/PinHeader_1x02_P2.54mm_Vertical.kicad_mod",
        name="pin_header_1x2",
        dimensions=(5.08, 2.54, 8.5),
        recenter=True,
        rotate_deg=90.0,
        package_code="PinHeader_1x02_P2.54mm",
        datasheet_ref="KiCad Connector_PinHeader_2.54mm/PinHeader_1x02_P2.54mm_Vertical",
        pin_side_overrides={"1": PinSide.LEFT, "2": PinSide.RIGHT},
    )


@footprint("pin_header_1x10", dimensions=(25.4, 2.54, 8.5))
def fp_pin_header_1x10() -> BuildFootprint:
    """1x10 2.54mm pitch through-hole vertical pin header imported from KiCad 10."""
    return build_footprint_from_kicad_mod(
        "Connector_PinHeader_2.54mm.pretty/PinHeader_1x10_P2.54mm_Vertical.kicad_mod",
        name="pin_header_1x10",
        dimensions=(25.4, 2.54, 8.5),
        recenter=True,
        rotate_deg=90.0,
        package_code="PinHeader_1x10_P2.54mm",
        datasheet_ref="KiCad Connector_PinHeader_2.54mm/PinHeader_1x10_P2.54mm_Vertical",
        pin_side_overrides={str(i): PinSide.LEFT if i <= 5 else PinSide.RIGHT for i in range(1, 11)},
    )


@footprint("pin_header_2x5_1.27mm", dimensions=(6.35, 3.81, 5.0))
def fp_pin_header_2x5_127mm() -> BuildFootprint:
    """2x5 1.27mm pitch through-hole SWD header imported from vendored KiCad 10 via manifest mirror_y."""
    entry = load_manifest_entry("pin_header_2x5_1.27mm")
    if entry.provenance is None or not entry.provenance.source_file:
        raise ValueError("pin_header_2x5_1.27mm manifest entry must specify provenance.source_file.")
    return build_footprint_from_kicad_mod(
        entry.provenance.source_file,
        name="pin_header_2x5_1.27mm",
        dimensions=(6.35, 3.81, 5.0),
        recenter=True,
        rotate_deg=90.0,
        mirror_x=entry.mirror_x,
        mirror_y=entry.mirror_y,
        package_code="PinHeader_2x05_P1.27mm",
        datasheet_ref="Samtec FTSH-105-01-L-D / KiCad Connector_PinHeader_1.27mm (mirrored via manifest.yaml)",
        pin_side_overrides={str(i): PinSide.LEFT if i <= 5 else PinSide.RIGHT for i in range(1, 11)},
    )


@footprint("JST-PH-2P", dimensions=(6.0, 5.0, 6.5))
def fp_jst_ph_2p() -> BuildFootprint:
    """JST PH 2-pin 2.0mm pitch vertical header imported from vendored KiCad 10."""
    return build_footprint_from_kicad_mod(
        "Connector_JST.pretty/JST_PH_B2B-PH-K_1x02_P2.00mm_Vertical.kicad_mod",
        name="JST-PH-2P",
        dimensions=(6.0, 5.0, 6.5),
        recenter=True,
        package_code="B2B-PH-K-S",
        datasheet_ref="JST B2B-PH-K-S / KiCad Connector_JST",
        pin_side_overrides={"1": PinSide.LEFT, "2": PinSide.RIGHT},
    )


@footprint("JST-PH-6P", dimensions=(14.0, 5.0, 6.5))
def fp_jst_ph_6p() -> BuildFootprint:
    """JST PH 6-pin 2.0mm pitch vertical header imported from vendored KiCad 10."""
    return build_footprint_from_kicad_mod(
        "Connector_JST.pretty/JST_PH_B6B-PH-K_1x06_P2.00mm_Vertical.kicad_mod",
        name="JST-PH-6P",
        dimensions=(14.0, 5.0, 6.5),
        recenter=True,
        package_code="B6B-PH-K-S",
        datasheet_ref="JST B6B-PH-K-S / KiCad Connector_JST",
        pin_side_overrides={str(i): PinSide.LEFT if i <= 3 else PinSide.RIGHT for i in range(1, 7)},
    )


@footprint("JST-PH-7P", dimensions=(16.0, 5.0, 6.5))
def fp_jst_ph_7p() -> BuildFootprint:
    """JST PH 7-pin 2.0mm pitch vertical header imported from vendored KiCad 10."""
    return build_footprint_from_kicad_mod(
        "Connector_JST.pretty/JST_PH_B7B-PH-K_1x07_P2.00mm_Vertical.kicad_mod",
        name="JST-PH-7P",
        dimensions=(16.0, 5.0, 6.5),
        recenter=True,
        package_code="B7B-PH-K-S",
        datasheet_ref="JST B7B-PH-K-S / KiCad Connector_JST",
        pin_side_overrides={str(i): PinSide.LEFT if i <= 4 else PinSide.RIGHT for i in range(1, 8)},
    )


@footprint("TP_KEYSTONE_5000", dimensions=(2.5, 2.5, 3.8))
def fp_tp_keystone_5000() -> BuildFootprint:
    """Keystone 5000-5004 miniature mini-grabber wire-loop test point imported from vendored KiCad 10."""
    return build_footprint_from_kicad_mod(
        "TestPoint.pretty/TestPoint_Keystone_5000-5004_Miniature.kicad_mod",
        name="TP_KEYSTONE_5000",
        dimensions=(2.5, 2.5, 3.8),
        package_code="Keystone_5000-5004",
        datasheet_ref="Keystone 5000-5004 Miniature Test Point / KiCad TestPoint.pretty",
        pin_side_overrides={"1": PinSide.LEFT},
    )


THRU_HOLE_FOOTPRINTS: Dict[str, BuildFootprint] = {
    "pin_header_1x2": fp_pin_header_1x2(),
    "pin_header_1x10": fp_pin_header_1x10(),
    "pin_header_2x5_1.27mm": fp_pin_header_2x5_127mm(),
    "JST-PH-2P": fp_jst_ph_2p(),
    "JST-PH-6P": fp_jst_ph_6p(),
    "JST-PH-7P": fp_jst_ph_7p(),
    "TP_KEYSTONE_5000": fp_tp_keystone_5000(),
}
