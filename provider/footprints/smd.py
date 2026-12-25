"""Declarative surface mount device (SMD) footprints backed by library-first KiCad imports."""

from typing import Dict
from build123d import Box, Locations

from model.footprint_library import FootprintSourceKind, LibraryProvenanceModel, VerificationStatus
from model.wiring import PinSide
from provider.pcb.footprint import BuildFootprint, Pad, PadShape, PadType, footprint
from .importer import build_footprint_from_kicad_mod


def _manual_smd_prov(
    package_code: str,
    datasheet_ref: str,
    *,
    mpn: str | None = None,
    status: VerificationStatus = VerificationStatus.FALLBACK_SIGNED_OFF,
    notes: str | None = None,
) -> LibraryProvenanceModel:
    """Construct explicit provenance metadata for hand-authored fallback SMD footprints."""
    return LibraryProvenanceModel(
        source_kind=FootprintSourceKind.MANUAL_FALLBACK,
        source_library="hand_authored",
        package_code=package_code,
        mpn=mpn,
        datasheet_ref=datasheet_ref,
        pin1_orientation="top_left_ccw_y_down",
        y_down_ccw=True,
        verification_status=status,
        notes=notes,
    )


_SPK_PROV = _manual_smd_prov(
    "SPK-CDS-13138-SMT",
    "Same Sky CDS-13138-SMT-TR (13x13x4mm, 8-ohm dynamic speaker)",
    mpn="CDS-13138-SMT-TR",
    status=VerificationStatus.FALLBACK_PROVISIONAL,
    notes="Verify exact pad span against Same Sky CDS-13138-SMT-TR mechanical PDF prior to stencil release.",
)


@footprint("SW_PUSH_SMD", dimensions=(6.0, 6.0, 4.3))
def fp_sw_push_smd() -> BuildFootprint:
    """C&K PTS645SL43SMTR92LFS 6x6mm 4-lead SMD tactile switch imported from vendored KiCad 10."""
    fp = build_footprint_from_kicad_mod(
        "Button_Switch_SMD.pretty/SW_SPST_PTS645Sx43SMTR92.kicad_mod",
        name="SW_PUSH_SMD",
        dimensions=(6.0, 6.0, 4.3),
        package_code="PTS645SL43SMTR92LFS",
        datasheet_ref="C&K PTS645 Series / KiCad Button_Switch_SMD/SW_SPST_PTS645Sx43SMTR92",
        duplicate_pad_name_map={"1": ["3", "4"], "2": ["1", "2"]},
        pin_side_overrides={"1": PinSide.LEFT, "2": PinSide.RIGHT, "3": PinSide.LEFT, "4": PinSide.RIGHT},
    )
    # Assign distinct pad numbers 1..4 so DRC does not collapse paired KiCad pad "1"/"2" onto opposite nets.
    for pin in fp.pins:
        pin.number = pin.name
    return fp


@footprint("0402", dimensions=(1.05, 0.54, 0.35))
def fp_0402() -> BuildFootprint:
    """EIA 0402 / metric 1005 chip passive imported from vendored KiCad 10."""
    return build_footprint_from_kicad_mod(
        "Resistor_SMD.pretty/R_0402_1005Metric.kicad_mod",
        name="0402",
        dimensions=(1.05, 0.54, 0.35),
        package_code="R_0402_1005Metric",
        datasheet_ref="IPC-7351B / KiCad Resistor_SMD/R_0402_1005Metric",
        pin_side_overrides={"1": PinSide.LEFT, "2": PinSide.RIGHT},
    )


@footprint("0603", dimensions=(1.6, 0.825, 0.45))
def fp_0603() -> BuildFootprint:
    """EIA 0603 / metric 1608 chip passive imported from vendored KiCad 10."""
    return build_footprint_from_kicad_mod(
        "Resistor_SMD.pretty/R_0603_1608Metric.kicad_mod",
        name="0603",
        dimensions=(1.6, 0.825, 0.45),
        package_code="R_0603_1608Metric",
        datasheet_ref="IPC-7351B / KiCad Resistor_SMD/R_0603_1608Metric",
        pin_side_overrides={"1": PinSide.LEFT, "2": PinSide.RIGHT},
    )


@footprint("0805", dimensions=(2.0, 1.25, 0.6))
def fp_0805() -> BuildFootprint:
    """EIA 0805 / metric 2012 chip passive imported from vendored KiCad 10."""
    return build_footprint_from_kicad_mod(
        "Resistor_SMD.pretty/R_0805_2012Metric.kicad_mod",
        name="0805",
        dimensions=(2.0, 1.25, 0.6),
        package_code="R_0805_2012Metric",
        datasheet_ref="IPC-7351B / KiCad Resistor_SMD/R_0805_2012Metric",
        pin_side_overrides={"1": PinSide.LEFT, "2": PinSide.RIGHT},
    )


@footprint("1206", dimensions=(3.2, 1.6, 0.8))
def fp_1206() -> BuildFootprint:
    """EIA 1206 / metric 3216 chip passive imported from vendored KiCad 10."""
    return build_footprint_from_kicad_mod(
        "Resistor_SMD.pretty/R_1206_3216Metric.kicad_mod",
        name="1206",
        dimensions=(3.2, 1.6, 0.8),
        package_code="R_1206_3216Metric",
        datasheet_ref="IPC-7351B / KiCad Resistor_SMD/R_1206_3216Metric",
        pin_side_overrides={"1": PinSide.LEFT, "2": PinSide.RIGHT},
    )


@footprint("SOT-23", dimensions=(2.9, 1.3, 1.0))
def fp_sot23() -> BuildFootprint:
    """SOT-23 3-lead package imported from vendored KiCad 10 SOT-23.kicad_mod."""
    return build_footprint_from_kicad_mod(
        "Package_TO_SOT_SMD.pretty/SOT-23.kicad_mod",
        name="SOT-23",
        dimensions=(2.9, 1.3, 1.0),
        package_code="SOT-23",
        datasheet_ref="JEDEC TO-236 Var AB / KiCad SOT-23.kicad_mod",
        pin_side_overrides={"1": PinSide.LEFT, "2": PinSide.LEFT, "3": PinSide.RIGHT},
    )


@footprint("SOT-23-5", dimensions=(2.9, 1.6, 1.1))
def fp_sot23_5() -> BuildFootprint:
    """SOT-23-5 5-lead IC package imported from vendored KiCad 10 SOT-23-5.kicad_mod."""
    return build_footprint_from_kicad_mod(
        "Package_TO_SOT_SMD.pretty/SOT-23-5.kicad_mod",
        name="SOT-23-5",
        dimensions=(2.9, 1.6, 1.1),
        package_code="SOT-23-5",
        datasheet_ref="JEDEC MO-178 Var AA / KiCad SOT-23-5.kicad_mod",
        pin_side_overrides={
            "1": PinSide.LEFT,
            "2": PinSide.LEFT,
            "3": PinSide.LEFT,
            "4": PinSide.RIGHT,
            "5": PinSide.RIGHT,
        },
    )


@footprint("SOT-23-6", dimensions=(2.9, 1.6, 1.1))
def fp_sot23_6() -> BuildFootprint:
    """SOT-23-6 6-lead IC package imported from vendored KiCad 10 SOT-23-6.kicad_mod."""
    return build_footprint_from_kicad_mod(
        "Package_TO_SOT_SMD.pretty/SOT-23-6.kicad_mod",
        name="SOT-23-6",
        dimensions=(2.9, 1.6, 1.1),
        package_code="SOT-23-6",
        datasheet_ref="JEDEC MO-178 Var AB / KiCad SOT-23-6.kicad_mod",
        pin_side_overrides={
            "1": PinSide.LEFT,
            "2": PinSide.LEFT,
            "3": PinSide.LEFT,
            "4": PinSide.RIGHT,
            "5": PinSide.RIGHT,
            "6": PinSide.RIGHT,
        },
    )


@footprint("SOD-123", dimensions=(2.7, 1.6, 1.2))
def fp_sod123() -> BuildFootprint:
    """SOD-123 surface mount diode imported from vendored KiCad 10."""
    return build_footprint_from_kicad_mod(
        "Diode_SMD.pretty/D_SOD-123.kicad_mod",
        name="SOD-123",
        dimensions=(2.7, 1.6, 1.2),
        package_code="SOD-123",
        datasheet_ref="JEDEC SOD-123 / KiCad Diode_SMD/D_SOD-123",
        pin_label_map={"1": "K", "2": "A"},
        pin_side_overrides={"1": PinSide.LEFT, "2": PinSide.RIGHT},
    )


@footprint("XTAL-3225-4P", dimensions=(3.2, 2.5, 0.8))
def fp_xtal_3225_4p() -> BuildFootprint:
    """4-pad 3.2x2.5mm crystal imported from vendored KiCad 10 Crystal_SMD_3225-4Pin_3.2x2.5mm.kicad_mod."""
    return build_footprint_from_kicad_mod(
        "Crystal.pretty/Crystal_SMD_3225-4Pin_3.2x2.5mm.kicad_mod",
        name="XTAL-3225-4P",
        dimensions=(3.2, 2.5, 0.8),
        package_code="XTAL-3225-4P",
        datasheet_ref="ECS-240-8-33B2-CKM-TR3 / KiCad Crystal_SMD_3225-4Pin_3.2x2.5mm",
        pin_label_map={"1": "OSC_IN", "2": "GND", "3": "OSC_OUT", "4": "GND"},
        pin_side_overrides={"1": PinSide.LEFT, "2": PinSide.RIGHT, "3": PinSide.RIGHT, "4": PinSide.LEFT},
    )


@footprint("SPK-CDS-13138-SMT", dimensions=(13.0, 13.0, 4.0), provenance=_SPK_PROV)
def fp_spk_cds_13138_smt() -> BuildFootprint:
    """Build footprint for Same Sky CDS-13138-SMT-TR 13x13x4mm 8-ohm 700mW SMT dynamic micro-speaker.

    Note: Verify exact pad span against Same Sky CDS-13138-SMT-TR PDF prior to stencil release.
    """
    with BuildFootprint("SPK-CDS-13138-SMT", dimensions=(13.0, 13.0, 4.0), provenance=_SPK_PROV) as fp:
        with Locations([(-5.0, 0.0)]):
            Pad(
                name="1",
                number="1",
                label="SPK+",
                size=(1.8, 4.0),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=PinSide.LEFT,
            )
        with Locations([(5.0, 0.0)]):
            Pad(
                name="2",
                number="2",
                label="SPK-",
                size=(1.8, 4.0),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=PinSide.RIGHT,
            )
        Box(13.0, 13.0, 4.0)
    return fp


@footprint("LED_RGB_4P", dimensions=(3.5, 2.8, 1.9))
def fp_led_rgb_4p() -> BuildFootprint:
    """Cree CLV1A-FKB SMD3528 4-PLCC RGB LED imported from vendored KiCad 10 LED_Cree-PLCC4_3.2x2.8mm_CCW."""
    return build_footprint_from_kicad_mod(
        "LED_SMD.pretty/LED_Cree-PLCC4_3.2x2.8mm_CCW.kicad_mod",
        name="LED_RGB_4P",
        dimensions=(3.5, 2.8, 1.9),
        package_code="PLCC4-3528",
        datasheet_ref="Cree CLV1A-FKB Datasheet (CCW Y-down: 1=R, 2=A, 3=B, 4=G)",
        pin_label_map={"1": "R", "2": "A", "3": "B", "4": "G"},
        pin_side_overrides={"1": PinSide.LEFT, "2": PinSide.LEFT, "3": PinSide.RIGHT, "4": PinSide.RIGHT},
    )


@footprint("FPC-15P-0.5MM", dimensions=(10.6, 5.6, 2.0))
def fp_fpc_15p_05mm() -> BuildFootprint:
    """Hirose FH12-15S-0.5SH 15-position 0.5mm pitch FPC connector imported from vendored KiCad 10."""
    return build_footprint_from_kicad_mod(
        "Connector_FFC-FPC.pretty/Hirose_FH12-15S-0.5SH_1x15-1MP_P0.50mm_Horizontal.kicad_mod",
        name="FPC-15P-0.5MM",
        dimensions=(10.6, 5.6, 2.0),
        package_code="FH12-15S-0.5SH",
        datasheet_ref="Hirose FH12-15S-0.5SH / KiCad Connector_FFC-FPC",
        duplicate_pad_name_map={"MP": ["MP1", "MP2"]},
        pin_side_overrides={
            **{str(i + 1): PinSide.BOTTOM for i in range(15)},
            "MP1": PinSide.LEFT,
            "MP2": PinSide.RIGHT,
        },
    )


SMD_FOOTPRINTS: Dict[str, BuildFootprint] = {
    "SW_PUSH_SMD": fp_sw_push_smd(),
    "0402": fp_0402(),
    "0603": fp_0603(),
    "0805": fp_0805(),
    "1206": fp_1206(),
    "SOT-23": fp_sot23(),
    "SOT-23-5": fp_sot23_5(),
    "SOT-23-6": fp_sot23_6(),
    "SOD-123": fp_sod123(),
    "XTAL-3225-4P": fp_xtal_3225_4p(),
    "LED_RGB_4P": fp_led_rgb_4p(),
    "FPC-15P-0.5MM": fp_fpc_15p_05mm(),
    "SPK-CDS-13138-SMT": fp_spk_cds_13138_smt(),
}
