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


_SW_PUSH_PROV = _manual_smd_prov(
    "PTS645SL43SMTR92LFS",
    "C&K PTS645 Series 6x6mm SMT Tactile Switch Datasheet",
    mpn="PTS645SL43SMTR92LFS",
    notes="KiCad stdlib lacks exact 4-pad PTS645 6x6mm land pattern; verified during PCBWay EQ remediation.",
)
_0402_PROV = _manual_smd_prov(
    "0402",
    "IPC-7351B / EIA 0402 (1005 Metric)",
    notes="Retains 0.6x0.5mm pad geometry at +/-0.50mm pitch for routed carrier_board clearance parity.",
)
_0603_PROV = _manual_smd_prov(
    "0603",
    "IPC-7351B / EIA 0603 (1608 Metric)",
    notes="Retains 0.8x0.8mm pad geometry at +/-0.80mm pitch for routed carrier_board clearance parity.",
)
_0805_PROV = _manual_smd_prov(
    "0805",
    "IPC-7351B / EIA 0805 (2012 Metric)",
    notes="Retains 1.0x1.25mm pad geometry at +/-1.00mm pitch.",
)
_1206_PROV = _manual_smd_prov(
    "1206",
    "IPC-7351B / EIA 1206 (3216 Metric)",
    notes="Retains 1.1x1.6mm pad geometry at +/-1.50mm pitch.",
)
_SOD123_PROV = _manual_smd_prov(
    "SOD-123",
    "JEDEC SOD-123 / D_SOD-123",
    notes="Retains 0.9x1.0mm pad geometry at +/-1.40mm pitch (KiCad uses +/-1.65mm).",
)
_SPK_PROV = _manual_smd_prov(
    "SPK-CDS-13138-SMT",
    "Same Sky CDS-13138-SMT-TR (13x13x4mm, 8-ohm dynamic speaker)",
    mpn="CDS-13138-SMT-TR",
    status=VerificationStatus.FALLBACK_PROVISIONAL,
    notes="Verify exact pad span against Same Sky CDS-13138-SMT-TR mechanical PDF prior to stencil release.",
)
_FPC15_PROV = _manual_smd_prov(
    "FPC-15P-0.5MM",
    "15-position 0.50mm pitch bottom-contact FPC connector",
    notes="Compact 10.5x4.0mm footprint with 1.4x2.0mm MP pads.",
)


@footprint("SW_PUSH_SMD", dimensions=(6.0, 6.0, 4.3), provenance=_SW_PUSH_PROV)
def fp_sw_push_smd() -> BuildFootprint:
    """C&K PTS645SL43SMTR92LFS 6x6mm 4-lead SMD tactile momentary push button switch."""
    with BuildFootprint("SW_PUSH_SMD", dimensions=(6.0, 6.0, 4.3), provenance=_SW_PUSH_PROV) as fp:
        with Locations([(-3.98, 2.25), (3.98, 2.25)]):
            Pad(
                name=["1", "2"],
                number=["1", "2"],
                size=(1.55, 1.3),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=[PinSide.LEFT, PinSide.RIGHT],
            )
        with Locations([(-3.98, -2.25), (3.98, -2.25)]):
            Pad(
                name=["3", "4"],
                number=["3", "4"],
                size=(1.55, 1.3),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=[PinSide.LEFT, PinSide.RIGHT],
            )
        Box(6.0, 6.0, 4.3)
    return fp


@footprint("0402", dimensions=(1.0, 0.5, 0.35), provenance=_0402_PROV)
def fp_0402() -> BuildFootprint:
    """EIA 0402 / metric 1005 passive chip resistor or capacitor."""
    with BuildFootprint("0402", dimensions=(1.0, 0.5, 0.35), provenance=_0402_PROV) as fp:
        with Locations([(-0.5, 0.0)]):
            Pad(name="1", size=(0.6, 0.5), shape=PadShape.ROUNDRECT, pad_type=PadType.SMD, side=PinSide.LEFT)
        with Locations([(0.5, 0.0)]):
            Pad(name="2", size=(0.6, 0.5), shape=PadShape.ROUNDRECT, pad_type=PadType.SMD, side=PinSide.RIGHT)
        Box(1.0, 0.5, 0.35)
    return fp


@footprint("0603", dimensions=(1.6, 0.8, 0.45), provenance=_0603_PROV)
def fp_0603() -> BuildFootprint:
    """EIA 0603 / metric 1608 passive chip resistor or capacitor."""
    with BuildFootprint("0603", dimensions=(1.6, 0.8, 0.45), provenance=_0603_PROV) as fp:
        with Locations([(-0.8, 0.0)]):
            Pad(name="1", size=(0.8, 0.8), shape=PadShape.ROUNDRECT, pad_type=PadType.SMD, side=PinSide.LEFT)
        with Locations([(0.8, 0.0)]):
            Pad(name="2", size=(0.8, 0.8), shape=PadShape.ROUNDRECT, pad_type=PadType.SMD, side=PinSide.RIGHT)
        Box(1.6, 0.8, 0.45)
    return fp


@footprint("0805", dimensions=(2.0, 1.25, 0.6), provenance=_0805_PROV)
def fp_0805() -> BuildFootprint:
    """EIA 0805 / metric 2012 passive chip resistor or capacitor."""
    with BuildFootprint("0805", dimensions=(2.0, 1.25, 0.6), provenance=_0805_PROV) as fp:
        with Locations([(-1.0, 0.0)]):
            Pad(name="1", size=(1.0, 1.25), shape=PadShape.ROUNDRECT, pad_type=PadType.SMD, side=PinSide.LEFT)
        with Locations([(1.0, 0.0)]):
            Pad(name="2", size=(1.0, 1.25), shape=PadShape.ROUNDRECT, pad_type=PadType.SMD, side=PinSide.RIGHT)
        Box(2.0, 1.25, 0.6)
    return fp


@footprint("1206", dimensions=(3.2, 1.6, 0.8), provenance=_1206_PROV)
def fp_1206() -> BuildFootprint:
    """EIA 1206 / metric 3216 passive chip resistor or capacitor."""
    with BuildFootprint("1206", dimensions=(3.2, 1.6, 0.8), provenance=_1206_PROV) as fp:
        with Locations([(-1.5, 0.0)]):
            Pad(name="1", size=(1.1, 1.6), shape=PadShape.ROUNDRECT, pad_type=PadType.SMD, side=PinSide.LEFT)
        with Locations([(1.5, 0.0)]):
            Pad(name="2", size=(1.1, 1.6), shape=PadShape.ROUNDRECT, pad_type=PadType.SMD, side=PinSide.RIGHT)
        Box(3.2, 1.6, 0.8)
    return fp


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


@footprint("SOD-123", dimensions=(2.7, 1.6, 1.2), provenance=_SOD123_PROV)
def fp_sod123() -> BuildFootprint:
    """SOD-123 surface mount diode."""
    with BuildFootprint("SOD-123", dimensions=(2.7, 1.6, 1.2), provenance=_SOD123_PROV) as fp:
        with Locations([(-1.4, 0.0)]):
            Pad(
                name="1",
                label="K",
                size=(0.9, 1.0),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=PinSide.LEFT,
            )
        with Locations([(1.4, 0.0)]):
            Pad(
                name="2",
                label="A",
                size=(0.9, 1.0),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=PinSide.RIGHT,
            )
        Box(2.7, 1.6, 1.2)
    return fp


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


@footprint("FPC-15P-0.5MM", dimensions=(10.5, 4.0, 1.2), provenance=_FPC15_PROV)
def fp_fpc_15p_05mm() -> BuildFootprint:
    """15-position 0.5mm pitch bottom-contact FPC connector."""
    with BuildFootprint("FPC-15P-0.5MM", dimensions=(10.5, 4.0, 1.2), provenance=_FPC15_PROV) as fp:
        signal_locs = [(-3.5 + i * 0.5, -1.2) for i in range(15)]
        with Locations(signal_locs):
            Pad(
                name=[str(i + 1) for i in range(15)],
                size=(0.3, 1.2),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=PinSide.BOTTOM,
            )
        with Locations([(-4.8, 0.5)]):
            Pad(name="MP1", size=(1.4, 2.0), shape=PadShape.ROUNDRECT, pad_type=PadType.SMD, side=PinSide.LEFT)
        with Locations([(4.8, 0.5)]):
            Pad(name="MP2", size=(1.4, 2.0), shape=PadShape.ROUNDRECT, pad_type=PadType.SMD, side=PinSide.RIGHT)
        Box(10.5, 4.0, 1.2)
    return fp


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
