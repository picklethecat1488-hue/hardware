"""Declarative through-hole (TH) footprints backed by library-first KiCad imports."""

from typing import Dict
from build123d import Box, Cylinder, Locations

from model.footprint_library import FootprintSourceKind, LibraryProvenanceModel, VerificationStatus
from model.wiring import PinSide
from provider.pcb.footprint import BuildFootprint, Pad, PadShape, PadType, footprint
from .importer import build_footprint_from_kicad_mod, load_manifest_entry


def _manual_tht_prov(
    package_code: str,
    datasheet_ref: str,
    *,
    mpn: str | None = None,
    notes: str | None = None,
) -> LibraryProvenanceModel:
    """Construct explicit provenance metadata for hand-authored fallback THT footprints."""
    return LibraryProvenanceModel(
        source_kind=FootprintSourceKind.MANUAL_FALLBACK,
        source_library="hand_authored",
        package_code=package_code,
        mpn=mpn,
        datasheet_ref=datasheet_ref,
        pin1_orientation="left_to_right_y_down",
        y_down_ccw=True,
        verification_status=VerificationStatus.FALLBACK_SIGNED_OFF,
        notes=notes,
    )


_PIEZO_PROV = _manual_tht_prov(
    "piezo_speaker_12mm",
    "12mm circular through-hole piezo transducer (5.0mm pitch)",
    notes="Kept for legacy reference designs.",
)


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


@footprint("pin_header_1x3", dimensions=(7.62, 2.54, 8.5))
def fp_pin_header_1x3() -> BuildFootprint:
    """1x3 2.54mm pitch through-hole vertical pin header imported from KiCad 10."""
    return build_footprint_from_kicad_mod(
        "Connector_PinHeader_2.54mm.pretty/PinHeader_1x03_P2.54mm_Vertical.kicad_mod",
        name="pin_header_1x3",
        dimensions=(7.62, 2.54, 8.5),
        recenter=True,
        rotate_deg=90.0,
        package_code="PinHeader_1x03_P2.54mm",
        datasheet_ref="KiCad Connector_PinHeader_2.54mm/PinHeader_1x03_P2.54mm_Vertical",
        pin_side_overrides={"1": PinSide.LEFT, "2": PinSide.LEFT, "3": PinSide.RIGHT},
    )


@footprint("pin_header_1x4", dimensions=(10.16, 2.54, 8.5))
def fp_pin_header_1x4() -> BuildFootprint:
    """1x4 2.54mm pitch through-hole vertical pin header imported from KiCad 10."""
    return build_footprint_from_kicad_mod(
        "Connector_PinHeader_2.54mm.pretty/PinHeader_1x04_P2.54mm_Vertical.kicad_mod",
        name="pin_header_1x4",
        dimensions=(10.16, 2.54, 8.5),
        recenter=True,
        rotate_deg=90.0,
        package_code="PinHeader_1x04_P2.54mm",
        datasheet_ref="KiCad Connector_PinHeader_2.54mm/PinHeader_1x04_P2.54mm_Vertical",
        pin_side_overrides={"1": PinSide.LEFT, "2": PinSide.LEFT, "3": PinSide.RIGHT, "4": PinSide.RIGHT},
    )


@footprint("axial_resistor", dimensions=(8.5, 2.5, 2.5))
def fp_axial_resistor() -> BuildFootprint:
    """Through-hole axial leaded resistor imported from KiCad 10."""
    return build_footprint_from_kicad_mod(
        "Resistor_THT.pretty/R_Axial_DIN0207_L6.3mm_D2.5mm_P7.62mm_Horizontal.kicad_mod",
        name="axial_resistor",
        dimensions=(8.5, 2.5, 2.5),
        recenter=True,
        package_code="DIN0207_P7.62mm",
        datasheet_ref="KiCad Resistor_THT/R_Axial_DIN0207_L6.3mm_D2.5mm_P7.62mm_Horizontal",
        pin_side_overrides={"1": PinSide.LEFT, "2": PinSide.RIGHT},
    )


@footprint("radial_capacitor", dimensions=(5.0, 5.0, 7.0))
def fp_radial_capacitor() -> BuildFootprint:
    """Through-hole radial electrolytic capacitor imported from vendored KiCad 10."""
    return build_footprint_from_kicad_mod(
        "Capacitor_THT.pretty/CP_Radial_D5.0mm_P2.50mm.kicad_mod",
        name="radial_capacitor",
        dimensions=(5.0, 5.0, 7.0),
        shape="circle",
        radius_mm=2.5,
        recenter=True,
        package_code="CP_Radial_D5.0mm_P2.50mm",
        datasheet_ref="KiCad Capacitor_THT/CP_Radial_D5.0mm_P2.50mm",
        pin_label_map={"1": "+", "2": "-"},
        pin_side_overrides={"1": PinSide.LEFT, "2": PinSide.RIGHT},
    )


@footprint("mounting_hole_plated", dimensions=(4.4, 4.4, 1.6))
def fp_mounting_hole_plated() -> BuildFootprint:
    """Plated M2 mounting hole (4.4mm pad / 2.2mm drill) imported from vendored KiCad 10."""
    return build_footprint_from_kicad_mod(
        "MountingHole.pretty/MountingHole_2.2mm_M2_Pad.kicad_mod",
        name="mounting_hole_plated",
        dimensions=(4.4, 4.4, 1.6),
        shape="circle",
        radius_mm=2.2,
        package_code="MountingHole_2.2mm_M2_Pad",
        datasheet_ref="KiCad MountingHole/MountingHole_2.2mm_M2_Pad",
        pin_side_overrides={"1": PinSide.LEFT},
    )


@footprint("piezo_speaker_12mm", dimensions=(12.0, 12.0, 6.5), shape="circle", radius_mm=6.0, provenance=_PIEZO_PROV)
def fp_piezo_speaker_12mm() -> BuildFootprint:
    """12mm diameter circular through-hole piezo audio transducer."""
    with BuildFootprint(
        "piezo_speaker_12mm",
        dimensions=(12.0, 12.0, 6.5),
        shape="circle",
        radius_mm=6.0,
        provenance=_PIEZO_PROV,
    ) as fp:
        with Locations([(-2.5, 0.0)]):
            Pad(
                name="1",
                size=(1.8, 1.8),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.THRU_HOLE,
                drill_dia_mm=1.00,
                side=PinSide.LEFT,
            )
        with Locations([(2.5, 0.0)]):
            Pad(
                name="2",
                size=(1.8, 1.8),
                shape=PadShape.CIRCLE,
                pad_type=PadType.THRU_HOLE,
                drill_dia_mm=1.00,
                side=PinSide.RIGHT,
            )
        Cylinder(radius=6.0, height=6.5)
    return fp


@footprint("pin_header_1x6", dimensions=(15.24, 2.54, 8.5))
def fp_pin_header_1x6() -> BuildFootprint:
    """1x6 2.54mm pitch through-hole vertical pin header imported from KiCad 10."""
    return build_footprint_from_kicad_mod(
        "Connector_PinHeader_2.54mm.pretty/PinHeader_1x06_P2.54mm_Vertical.kicad_mod",
        name="pin_header_1x6",
        dimensions=(15.24, 2.54, 8.5),
        recenter=True,
        rotate_deg=90.0,
        package_code="PinHeader_1x06_P2.54mm",
        datasheet_ref="KiCad Connector_PinHeader_2.54mm/PinHeader_1x06_P2.54mm_Vertical",
        pin_side_overrides={str(i): PinSide.LEFT if i <= 3 else PinSide.RIGHT for i in range(1, 7)},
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


THRU_HOLE_FOOTPRINTS: Dict[str, BuildFootprint] = {
    "pin_header_1x2": fp_pin_header_1x2(),
    "pin_header_1x3": fp_pin_header_1x3(),
    "pin_header_1x4": fp_pin_header_1x4(),
    "axial_resistor": fp_axial_resistor(),
    "radial_capacitor": fp_radial_capacitor(),
    "mounting_hole_plated": fp_mounting_hole_plated(),
    "piezo_speaker_12mm": fp_piezo_speaker_12mm(),
    "pin_header_1x6": fp_pin_header_1x6(),
    "pin_header_1x10": fp_pin_header_1x10(),
    "pin_header_2x5_1.27mm": fp_pin_header_2x5_127mm(),
    "JST-PH-2P": fp_jst_ph_2p(),
    "JST-PH-6P": fp_jst_ph_6p(),
    "JST-PH-7P": fp_jst_ph_7p(),
}
