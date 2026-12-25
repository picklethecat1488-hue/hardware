"""Declarative integrated circuit (IC) footprints backed by library-first KiCad imports."""

from build123d import Box, Locations

from model.footprint_library import FootprintSourceKind, LibraryProvenanceModel, VerificationStatus
from model.wiring import PinSide
from provider.pcb.footprint import BuildFootprint, Pad, PadShape, PadType, footprint
from .importer import build_footprint_from_kicad_mod


def _manual_ic_prov(
    package_code: str,
    datasheet_ref: str,
    *,
    mpn: str | None = None,
    notes: str | None = None,
) -> LibraryProvenanceModel:
    """Construct explicit provenance metadata for hand-authored fallback IC/connector footprints."""
    return LibraryProvenanceModel(
        source_kind=FootprintSourceKind.MANUAL_FALLBACK,
        source_library="hand_authored",
        package_code=package_code,
        mpn=mpn,
        datasheet_ref=datasheet_ref,
        pin1_orientation="top_left_ccw_y_down",
        y_down_ccw=True,
        verification_status=VerificationStatus.FALLBACK_SIGNED_OFF,
        notes=notes,
    )


_QFN16_AMP_PROV = _manual_ic_prov(
    "TQFN-16-EP",
    "Maxim 21-0136 / MAX98357AETE+ (1.1x1.1mm nominal EP)",
    mpn="MAX98357AETE+",
    notes="Differs from KiCad TQFN-16 EP1.23x1.23mm; preserves 1.1x1.1mm exposed pad per Maxim 21-0136.",
)
_USBC_PROV = _manual_ic_prov(
    "UJ20-C-H-G-SMT-P16-TR",
    "Same Sky UJ20-C-H-G-SMT-P16-TR mechanical drawing p.3",
    mpn="UJ20-C-H-G-SMT-P16-TR",
    notes="Exact 12 inward SMD pads + 4 slotted oval PTH tabs (0.6x1.4 / 0.6x1.8mm).",
)
_BGA196_PROV = _manual_ic_prov(
    "BGA-196",
    "Generic 14x14 0.80mm pitch BGA (12x12mm body)",
    notes="Kept for legacy reference tests.",
)
_M2_PROV = _manual_ic_prov(
    "M.2-KEY-M",
    "Legacy 10-pin M.2 Key-M test fixture (BUG-156)",
    notes="Retained as test fixture footprint.",
)
_FPC30_TAB_PROV = _manual_ic_prov(
    "FPC-30P-0.5MM-TAB",
    "Hirose FH12-30S-0.5SH(55) X-mirrored flex mating contact fingers",
    mpn="FH12-30S-0.5SH(55)",
    notes="Bare polyimide stiffened finger pattern mirroring J2 pin 1 (+7.25mm) to (-7.25mm) on insertion.",
)
_WSON8_PROV = _manual_ic_prov(
    "WSON-8-8x6mm",
    "Winbond W25N01GVZEIG 8x6mm WSON-8 (EP 4.3x3.4mm)",
    mpn="W25N01GVZEIG",
    notes="EP oriented 4.3x3.4mm matching Winbond land pattern.",
)
_WSON10_DLH_PROV = _manual_ic_prov(
    "WSON-10-DLH0010A",
    "TI DLH0010A (BQ25185DLHR, 2.2x2.0mm, 0.4mm pitch, EP 0.9x1.5mm)",
    mpn="BQ25185DLHR",
    notes="Not present in KiCad 10 stdlib; authored directly from TI DLH0010A package outline.",
)
_VFBGA184_PROV = _manual_ic_prov(
    "VFBGA-184-SOT2172-1",
    "NXP SOT2172-1 / MCXN947VDFT (9x9x0.86mm, 0.5mm pitch, 0.25mm lands)",
    mpn="MCXN947VDFT",
    notes="Not present in KiCad 10 stdlib; verified against PCBWay EQ-3 and NXP SOT2172-1 ball map.",
)
_NINA_PROV = _manual_ic_prov(
    "MOD-BLE-PCB-ANT",
    "u-blox UBX-19052230 Table 27 (NINA-B416-01B, 10x15mm, 180deg rot)",
    mpn="NINA-B416-01B",
    notes="KiCad 10 ships NINA-B111 only; authored from u-blox NINA-B4/B3 land pattern Table 27.",
)

FPC30_PIN_NAMES = [
    "GND",
    "3V3",
    "D0_P",
    "D0_N",
    "CLK_P",
    "CLK_N",
    "NC1",
    "NC2",
    "CAP_CT8",
    "CAP_TX2",
    "CAP_TX1",
    "CAP_TX0",
    "CAP_RX3",
    "CAP_RX0",
    "CAP_RX1",
    "CAP_RX2",
    "CAP_SHIELD",
    "NC4",
    "NC5",
    "NC6",
    "NC7",
    "NC8",
    "NC9",
    "NC10",
    "NC11",
    "NC12",
    "NC13",
    "NC14",
    "NC15",
    "NC16",
]


@footprint("SOIC-8", dimensions=(3.9, 4.9, 1.75))
def fp_soic8() -> BuildFootprint:
    """SOIC-8 (3.9x4.9mm, 1.27mm pitch) imported from vendored KiCad 10."""
    return build_footprint_from_kicad_mod(
        "Package_SO.pretty/SOIC-8_3.9x4.9mm_P1.27mm.kicad_mod",
        name="SOIC-8",
        dimensions=(3.9, 4.9, 1.75),
        package_code="SOIC-8",
        datasheet_ref="JEDEC MS-012AA / KiCad SOIC-8_3.9x4.9mm_P1.27mm",
        pin_side_overrides={str(i): PinSide.LEFT if i <= 4 else PinSide.RIGHT for i in range(1, 9)},
    )


@footprint("QFN-20", dimensions=(3.0, 3.0, 0.6))
def fp_qfn20() -> BuildFootprint:
    """QFN-20 (3x3mm, 0.4mm pitch, EP 1.65x1.65mm) imported from vendored KiCad 10."""
    qfn20_names = {
        "1": "VDD",
        "2": "VREGD",
        "3": "VSS",
        "4": "VREGA",
        "5": "CR0",
        "6": "CR1",
        "7": "CR2",
        "8": "CR3",
        "9": "CR4",
        "10": "CR5",
        "11": "CR6",
        "12": "CR7",
        "13": "CT8",
        "14": "OUTA",
        "15": "NC1",
        "16": "NC2",
        "17": "RDY",
        "18": "SCL",
        "19": "SDA",
        "20": "MCLR",
        "21": "EP",
    }
    qfn20_sides = {
        **{str(i): PinSide.LEFT for i in range(1, 6)},
        **{str(i): PinSide.BOTTOM for i in range(6, 11)},
        **{str(i): PinSide.RIGHT for i in range(11, 16)},
        **{str(i): PinSide.TOP for i in range(16, 21)},
        "21": PinSide.BOTTOM,
    }
    return build_footprint_from_kicad_mod(
        "Package_DFN_QFN.pretty/QFN-20-1EP_3x3mm_P0.4mm_EP1.65x1.65mm.kicad_mod",
        name="QFN-20",
        dimensions=(3.0, 3.0, 0.6),
        package_code="QFN-20-1EP",
        datasheet_ref="Azoteq IQS7222C / KiCad QFN-20-1EP_3x3mm_P0.4mm_EP1.65x1.65mm",
        pin_name_map=qfn20_names,
        pin_side_overrides=qfn20_sides,
    )


@footprint("QFN-24", dimensions=(4.0, 4.0, 0.85))
def fp_qfn24() -> BuildFootprint:
    """QFN-24 (4x4mm, 0.5mm pitch, EP 2.7x2.7mm) imported from vendored KiCad 10."""
    qfn24_sides = {
        **{str(i): PinSide.LEFT for i in range(1, 7)},
        **{str(i): PinSide.BOTTOM for i in range(7, 13)},
        **{str(i): PinSide.RIGHT for i in range(13, 19)},
        **{str(i): PinSide.TOP for i in range(19, 25)},
        "25": PinSide.BOTTOM,
    }
    return build_footprint_from_kicad_mod(
        "Package_DFN_QFN.pretty/QFN-24-1EP_4x4mm_P0.5mm_EP2.7x2.7mm.kicad_mod",
        name="QFN-24",
        dimensions=(4.0, 4.0, 0.85),
        package_code="QFN-24-1EP",
        datasheet_ref="KiCad QFN-24-1EP_4x4mm_P0.5mm_EP2.7x2.7mm",
        pin_name_map={"25": "EP"},
        pin_side_overrides=qfn24_sides,
    )


@footprint("QFN-16-AMP", dimensions=(3.0, 3.0, 0.75), provenance=_QFN16_AMP_PROV)
def fp_qfn16_amp() -> BuildFootprint:
    """Maxim MAX98357AETE+ 16-lead TQFN (3x3x0.75mm, 0.5mm pitch, pkg 21-0136) with 1.1x1.1mm EP."""
    with BuildFootprint("QFN-16-AMP", dimensions=(3.0, 3.0, 0.75), provenance=_QFN16_AMP_PROV) as fp:
        with Locations([(-1.45, -0.75), (-1.45, -0.25), (-1.45, 0.25), (-1.45, 0.75)]):
            Pad(
                name=["DIN", "GAIN", "GND", "SD_MODE"],
                number=["1", "2", "3", "4"],
                label=["DIN", "GAIN", "GND", "SD_MODE"],
                size=(0.6, 0.25),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=PinSide.LEFT,
            )
        with Locations([(-0.75, 1.45), (-0.25, 1.45), (0.25, 1.45), (0.75, 1.45)]):
            Pad(
                name=["NC5", "NC6", "VDD", "VDD_8"],
                number=["5", "6", "7", "8"],
                label=["NC", "NC", "VDD", "VDD"],
                size=(0.25, 0.6),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=PinSide.BOTTOM,
            )
        with Locations([(1.45, 0.75), (1.45, 0.25), (1.45, -0.25), (1.45, -0.75)]):
            Pad(
                name=["OUTP", "OUTN", "GND_11", "NC12"],
                number=["9", "10", "11", "12"],
                label=["SPK+", "SPK-", "GND", "NC"],
                size=(0.6, 0.25),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=PinSide.RIGHT,
            )
        with Locations([(0.75, -1.45), (0.25, -1.45), (-0.25, -1.45), (-0.75, -1.45)]):
            Pad(
                name=["NC13", "LRCLK", "GND_15", "BCLK"],
                number=["13", "14", "15", "16"],
                label=["NC", "LRCLK", "GND", "BCLK"],
                size=(0.25, 0.6),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=PinSide.TOP,
            )
        with Locations([(0.0, 0.0)]):
            Pad(
                name="EP",
                number="17",
                label="GND",
                size=(1.1, 1.1),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=PinSide.BOTTOM,
            )
        Box(3.0, 3.0, 0.75)
    return fp


@footprint("USB-C-16P", dimensions=(8.94, 6.5, 3.16), provenance=_USBC_PROV)
def fp_usbc_16p() -> BuildFootprint:
    """Build Same Sky UJ20-C-H-G-SMT-P16-TR 16-pin horizontal USB 2.0 Type-C receptacle footprint."""
    with BuildFootprint("USB-C-16P", dimensions=(8.94, 6.5, 3.16), provenance=_USBC_PROV) as fp:
        with Locations([(-3.20, -2.55), (-2.40, -2.55)]):
            Pad(
                name=["GND", "VBUS"],
                number=["A1/B12", "A4/B9"],
                label=["GND", "VBUS"],
                size=(0.60, 1.20),
                shape=PadShape.RECT,
                pad_type=PadType.SMD,
                side=PinSide.LEFT,
            )
        with Locations(
            [
                (-1.75, -2.55),
                (-1.25, -2.55),
                (-0.75, -2.55),
                (-0.25, -2.55),
                (0.25, -2.55),
                (0.75, -2.55),
                (1.25, -2.55),
                (1.75, -2.55),
            ]
        ):
            Pad(
                name=["SBU2", "CC1", "DN2", "DP1", "DN1", "DP2", "SBU1", "CC2"],
                number=["B8", "A5", "B7", "A6", "A7", "B6", "A8", "B5"],
                label=["SBU2", "CC1", "D-", "D+", "D-", "D+", "SBU1", "CC2"],
                size=(0.30, 1.20),
                shape=PadShape.RECT,
                pad_type=PadType.SMD,
                side=[
                    PinSide.RIGHT,
                    PinSide.RIGHT,
                    PinSide.RIGHT,
                    PinSide.LEFT,
                    PinSide.RIGHT,
                    PinSide.LEFT,
                    PinSide.LEFT,
                    PinSide.RIGHT,
                ],
            )
        with Locations([(2.40, -2.55), (3.20, -2.55)]):
            Pad(
                name=["VBUS2", "GND2"],
                number=["B4/A9", "B1/A12"],
                label=["VBUS", "GND"],
                size=(0.60, 1.20),
                shape=PadShape.RECT,
                pad_type=PadType.SMD,
                side=PinSide.LEFT,
            )
        with Locations([(-4.32, -2.00), (4.32, -2.00)]):
            Pad(
                name=["SHIELD1", "SHIELD2"],
                label=["SHIELD", "SHIELD"],
                size=(1.00, 1.80),
                shape=PadShape.OVAL,
                pad_type=PadType.THRU_HOLE,
                side=[PinSide.LEFT, PinSide.RIGHT],
                drill_dia_mm=0.60,
                drill_size_mm=(0.60, 1.40),
            )
        with Locations([(-4.32, 2.00), (4.32, 2.00)]):
            Pad(
                name=["SHIELD3", "SHIELD4"],
                label=["SHIELD", "SHIELD"],
                size=(1.00, 2.20),
                shape=PadShape.OVAL,
                pad_type=PadType.THRU_HOLE,
                side=[PinSide.LEFT, PinSide.RIGHT],
                drill_dia_mm=0.60,
                drill_size_mm=(0.60, 1.80),
            )
        Box(8.94, 6.5, 3.16)
    return fp


@footprint("BGA-196", dimensions=(12.0, 12.0, 1.4), provenance=_BGA196_PROV)
def fp_bga196() -> BuildFootprint:
    """BGA-196 14x14 ball grid array package with 0.8mm pitch (KiCad Y-down, A1 top-left)."""
    rows = ["A", "B", "C", "D", "E", "F", "G", "H", "J", "K", "L", "M", "N", "P"]
    with BuildFootprint("BGA-196", dimensions=(12.0, 12.0, 1.4), provenance=_BGA196_PROV) as fp:
        for r_idx, r in enumerate(rows):
            y = round(-5.2 + r_idx * 0.8, 4)
            for c_idx in range(14):
                col = c_idx + 1
                x = round(-5.2 + c_idx * 0.8, 4)
                name = f"{r}{col}"
                side = PinSide.LEFT if x < 0 else PinSide.RIGHT
                with Locations([(x, y)]):
                    Pad(
                        name=name,
                        label=name,
                        size=(0.35, 0.35),
                        shape=PadShape.CIRCLE,
                        pad_type=PadType.SMD,
                        side=side,
                    )
        Box(12.0, 12.0, 1.4)
    return fp


@footprint("M.2-KEY-M", dimensions=(22.0, 6.0, 3.2), provenance=_M2_PROV)
def fp_m2_key_m() -> BuildFootprint:
    """M.2 Key-M legacy connector fixture footprint (retains 10 thru-hole pins for BUG-156)."""
    with BuildFootprint("M.2-KEY-M", dimensions=(22.0, 6.0, 3.2), provenance=_M2_PROV) as fp:
        with Locations([(-10.0, 0.0), (-8.0, 0.0)]):
            Pad(
                name=["GND", "3V3"],
                size=(1.2, 1.2),
                shape=PadShape.CIRCLE,
                pad_type=PadType.THRU_HOLE,
                side=PinSide.RIGHT,
                drill_dia_mm=0.7,
            )
        with Locations([(-6.0, 0.0), (-4.0, 0.0), (-2.0, 0.0), (0.0, 0.0)]):
            Pad(
                name=["NC0", "NC1", "NC2", "NC3"],
                size=(1.2, 1.2),
                shape=PadShape.CIRCLE,
                pad_type=PadType.THRU_HOLE,
                side=PinSide.LEFT,
                drill_dia_mm=0.7,
            )
        with Locations([(2.0, 0.0), (4.0, 0.0), (6.0, 0.0), (8.0, 0.0)]):
            Pad(
                name=["PETp0", "PETn0", "PERp0", "PERn0"],
                size=(1.2, 1.2),
                shape=PadShape.CIRCLE,
                pad_type=PadType.THRU_HOLE,
                side=PinSide.RIGHT,
                drill_dia_mm=0.7,
            )
        Box(22.0, 6.0, 3.2)
    return fp


@footprint("FPC-30P-0.5MM", dimensions=(18.1, 5.6, 2.0))
def fp_fpc_30p_05mm() -> BuildFootprint:
    """Hirose FH12-30S-0.5SH(55) imported from vendored KiCad 10 snapshot."""
    return build_footprint_from_kicad_mod(
        "Connector_FFC-FPC.pretty/Hirose_FH12-30S-0.5SH_1x30-1MP_P0.50mm_Horizontal.kicad_mod",
        name="FPC-30P-0.5MM",
        dimensions=(18.1, 5.6, 2.0),
        package_code="FH12-30S-0.5SH(55)",
        datasheet_ref="Hirose FH12-30S-0.5SH / KiCad Connector_FFC-FPC",
        pin_name_map={str(i + 1): n for i, n in enumerate(FPC30_PIN_NAMES)},
        duplicate_pad_name_map={"MP": ["MP1", "MP2"]},
        pin_label_map={n: n for n in FPC30_PIN_NAMES},
        pin_side_overrides={
            **{str(i + 1): PinSide.BOTTOM for i in range(30)},
            "MP1": PinSide.LEFT,
            "MP2": PinSide.RIGHT,
        },
    )


@footprint("FPC-30P-0.5MM-TAB", dimensions=(18.1, 5.6, 0.2), provenance=_FPC30_TAB_PROV)
def fp_fpc_30p_05mm_tab() -> BuildFootprint:
    """X-mirrored FPC-30P contact fingers for bottom-contact Hirose FH12-30S-0.5SH(55) mating."""
    with BuildFootprint("FPC-30P-0.5MM-TAB", dimensions=(18.1, 5.6, 0.2), provenance=_FPC30_TAB_PROV) as fp:
        signal_locs = [(round(7.25 - i * 0.5, 4), -1.85) for i in range(30)]
        with Locations(signal_locs):
            Pad(
                name=FPC30_PIN_NAMES,
                number=[str(i + 1) for i in range(30)],
                label=FPC30_PIN_NAMES,
                size=(0.30, 1.30),
                shape=PadShape.RECT,
                pad_type=PadType.SMD,
                side=PinSide.BOTTOM,
            )
        with Locations([(9.15, 1.40)]):
            Pad(
                name="MP1",
                number="MP",
                size=(1.80, 2.20),
                shape=PadShape.RECT,
                pad_type=PadType.SMD,
                side=PinSide.RIGHT,
            )
        with Locations([(-9.15, 1.40)]):
            Pad(
                name="MP2",
                number="MP",
                size=(1.80, 2.20),
                shape=PadShape.RECT,
                pad_type=PadType.SMD,
                side=PinSide.LEFT,
            )
        Box(18.1, 5.6, 0.2)
    return fp


@footprint("WSON-8", dimensions=(8.0, 6.0, 0.8), provenance=_WSON8_PROV)
def fp_wson8() -> BuildFootprint:
    """WSON-8 8x6mm SPI/NAND flash package with 4.3x3.4mm EP (Winbond W25N01GV, CCW Y-down)."""
    with BuildFootprint("WSON-8", dimensions=(8.0, 6.0, 0.8), provenance=_WSON8_PROV) as fp:
        with Locations([(-3.9, -1.905), (-3.9, -0.635), (-3.9, 0.635), (-3.9, 1.905)]):
            Pad(
                name=["1", "2", "3", "4"],
                number=["1", "2", "3", "4"],
                label=["CS#", "SO/IO1", "WP#/IO2", "GND"],
                size=(0.8, 0.5),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=PinSide.LEFT,
            )
        with Locations([(3.9, 1.905), (3.9, 0.635), (3.9, -0.635), (3.9, -1.905)]):
            Pad(
                name=["5", "6", "7", "8"],
                number=["5", "6", "7", "8"],
                label=["SI/IO0", "SCK", "HOLD#/IO3", "VCC"],
                size=(0.8, 0.5),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=PinSide.RIGHT,
            )
        with Locations([(0.0, 0.0)]):
            Pad(
                name="EP",
                number="9",
                label="PAD",
                size=(4.3, 3.4),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=PinSide.BOTTOM,
            )
        Box(8.0, 6.0, 0.8)
    return fp


@footprint("TDFN-8", dimensions=(2.0, 2.0, 0.8))
def fp_tdfn8() -> BuildFootprint:
    """TDFN-8 (2x2mm, 0.5mm pitch, EP 0.8x1.6mm) imported from vendored KiCad 10."""
    tdfn8_sides = {
        **{str(i): PinSide.LEFT for i in range(1, 5)},
        **{str(i): PinSide.RIGHT for i in range(5, 9)},
        "9": PinSide.BOTTOM,
    }
    return build_footprint_from_kicad_mod(
        "Package_DFN_QFN.pretty/DFN-8-1EP_2x2mm_P0.5mm_EP0.8x1.6mm.kicad_mod",
        name="TDFN-8",
        dimensions=(2.0, 2.0, 0.8),
        package_code="DFN-8-1EP",
        datasheet_ref="KiCad DFN-8-1EP_2x2mm_P0.5mm_EP0.8x1.6mm",
        pin_name_map={"9": "EP"},
        pin_side_overrides=tdfn8_sides,
    )


@footprint("WSON-10-DLH", dimensions=(2.2, 2.0, 0.8), provenance=_WSON10_DLH_PROV)
def fp_wson10_dlh() -> BuildFootprint:
    """TI WSON-10 DLH0010A (2.2x2.0mm, 0.4mm pitch, EP 0.9x1.5mm) for BQ25185DLHR (CCW Y-down)."""
    with BuildFootprint("WSON-10-DLH", dimensions=(2.2, 2.0, 0.8), provenance=_WSON10_DLH_PROV) as fp:
        with Locations([(-0.975, -0.8), (-0.975, -0.4), (-0.975, 0.0), (-0.975, 0.4), (-0.975, 0.8)]):
            Pad(
                name=["1", "2", "3", "4", "5"],
                number=["1", "2", "3", "4", "5"],
                label=["SYS", "BAT", "STAT2", "CE#", "GND"],
                size=(0.55, 0.20),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=PinSide.LEFT,
            )
        with Locations([(0.975, 0.8), (0.975, 0.4), (0.975, 0.0), (0.975, -0.4), (0.975, -0.8)]):
            Pad(
                name=["6", "7", "8", "9", "10"],
                number=["6", "7", "8", "9", "10"],
                label=["TS/MR", "ILIM/VSET", "ISET", "STAT1", "IN"],
                size=(0.55, 0.20),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=PinSide.RIGHT,
            )
        with Locations([(0.0, 0.0)]):
            Pad(
                name="EP",
                number="11",
                label="GND",
                size=(0.9, 1.5),
                shape=PadShape.RECT,
                pad_type=PadType.SMD,
                side=PinSide.BOTTOM,
            )
        Box(2.2, 2.0, 0.8)
    return fp


@footprint("TSSOP-24", dimensions=(4.4, 7.8, 1.2))
def fp_tssop24() -> BuildFootprint:
    """TSSOP-24 (4.4x7.8mm, 0.65mm pitch) imported from vendored KiCad 10."""
    return build_footprint_from_kicad_mod(
        "Package_SO.pretty/TSSOP-24_4.4x7.8mm_P0.65mm.kicad_mod",
        name="TSSOP-24",
        dimensions=(4.4, 7.8, 1.2),
        package_code="TSSOP-24",
        datasheet_ref="JEDEC MO-153 AD / TI PW0024A / KiCad TSSOP-24_4.4x7.8mm_P0.65mm",
        pin_side_overrides={str(i): PinSide.LEFT if i <= 12 else PinSide.RIGHT for i in range(1, 25)},
    )


@footprint("TSSOP-16", dimensions=(4.4, 5.0, 1.1))
def fp_tssop16() -> BuildFootprint:
    """TSSOP-16 (4.4x5.0mm, 0.65mm pitch) imported from vendored KiCad 10."""
    return build_footprint_from_kicad_mod(
        "Package_SO.pretty/TSSOP-16_4.4x5mm_P0.65mm.kicad_mod",
        name="TSSOP-16",
        dimensions=(4.4, 5.0, 1.1),
        package_code="TSSOP-16",
        datasheet_ref="JEDEC MO-153 AB / KiCad TSSOP-16_4.4x5mm_P0.65mm",
        pin_side_overrides={str(i): PinSide.LEFT if i <= 8 else PinSide.RIGHT for i in range(1, 17)},
    )


@footprint("VQFN-16", dimensions=(3.0, 3.0, 0.9))
def fp_vqfn16() -> BuildFootprint:
    """VQFN-16 (3x3mm, 0.5mm pitch, EP 1.6x1.6mm) imported from vendored KiCad 10."""
    vqfn16_sides = {
        **{str(i): PinSide.LEFT for i in range(1, 5)},
        **{str(i): PinSide.BOTTOM for i in range(5, 9)},
        **{str(i): PinSide.RIGHT for i in range(9, 13)},
        **{str(i): PinSide.TOP for i in range(13, 17)},
        "17": PinSide.BOTTOM,
    }
    return build_footprint_from_kicad_mod(
        "Package_DFN_QFN.pretty/VQFN-16-1EP_3x3mm_P0.5mm_EP1.6x1.6mm.kicad_mod",
        name="VQFN-16",
        dimensions=(3.0, 3.0, 0.9),
        package_code="VQFN-16-1EP",
        datasheet_ref="KiCad VQFN-16-1EP_3x3mm_P0.5mm_EP1.6x1.6mm",
        pin_name_map={"17": "EP"},
        pin_side_overrides=vqfn16_sides,
    )


@footprint("QFN-32", dimensions=(5.0, 5.0, 0.9))
def fp_qfn32() -> BuildFootprint:
    """QFN-32 (5x5mm, 0.5mm pitch, EP 3.1x3.1mm) imported from vendored KiCad 10."""
    qfn32_sides = {
        **{str(i): PinSide.LEFT for i in range(1, 9)},
        **{str(i): PinSide.BOTTOM for i in range(9, 17)},
        **{str(i): PinSide.RIGHT for i in range(17, 25)},
        **{str(i): PinSide.TOP for i in range(25, 33)},
        "33": PinSide.BOTTOM,
    }
    return build_footprint_from_kicad_mod(
        "Package_DFN_QFN.pretty/QFN-32-1EP_5x5mm_P0.5mm_EP3.1x3.1mm.kicad_mod",
        name="QFN-32",
        dimensions=(5.0, 5.0, 0.9),
        package_code="QFN-32-1EP",
        datasheet_ref="FTDI FT232RNQ / KiCad QFN-32-1EP_5x5mm_P0.5mm_EP3.1x3.1mm",
        pin_name_map={"33": "EP"},
        pin_side_overrides=qfn32_sides,
    )


VFBGA_184_ROW_COLS = {
    "A": (1, 2, 4, 6, 8, 10, 12, 14, 16, 17),
    "B": (1, 2, 3, 4, 6, 7, 8, 10, 11, 12, 14, 15, 16, 17),
    "C": (3, 4, 5, 6, 8, 9, 10, 12, 13, 14, 15),
    "D": (1, 2, 3, 4, 6, 7, 9, 11, 12, 14, 15, 16, 17),
    "E": (4, 5, 7, 8, 10, 11, 13, 14),
    "F": (1, 2, 3, 4, 6, 8, 10, 12, 14, 15, 16, 17),
    "G": (2, 4, 5, 7, 11, 13, 14, 16),
    "H": (1, 2, 3, 5, 6, 8, 9, 10, 12, 13, 15, 16, 17),
    "J": (3, 4, 8, 10, 14, 15),
    "K": (1, 2, 3, 5, 6, 8, 9, 10, 12, 13, 15, 16, 17),
    "L": (2, 4, 5, 7, 11, 13, 14, 16),
    "M": (1, 2, 3, 4, 6, 8, 10, 12, 14, 15, 16, 17),
    "N": (4, 5, 7, 8, 10, 11, 13, 14),
    "P": (1, 2, 3, 4, 6, 7, 9, 11, 12, 14, 15, 16, 17),
    "R": (3, 4, 5, 6, 8, 9, 10, 12, 13, 14, 15),
    "T": (1, 2, 3, 4, 6, 7, 8, 10, 11, 12, 14, 15, 16, 17),
    "U": (1, 2, 4, 6, 8, 10, 12, 14, 16, 17),
}


VFBGA_184_BODY_SIZE_MM: float = 9.0
VFBGA_184_BODY_HEIGHT_MM: float = 0.86
VFBGA_184_PACKAGE_DIMS_MM: tuple[float, float, float] = (
    VFBGA_184_BODY_SIZE_MM,
    VFBGA_184_BODY_SIZE_MM,
    VFBGA_184_BODY_HEIGHT_MM,
)
VFBGA_184_BALL_PITCH_MM: float = 0.5
VFBGA_184_PAD_DIAMETER_MM: float = 0.25
VFBGA_184_FIRST_ROW_Y_MM: float = -4.0
VFBGA_184_FIRST_COL_X_MM: float = -4.0


@footprint("VFBGA-184", dimensions=VFBGA_184_PACKAGE_DIMS_MM, provenance=_VFBGA184_PROV)
def fp_vfbga184() -> BuildFootprint:
    """NXP VFBGA-184 (SOT2172-1, 9x9x0.86mm, 0.50mm pitch, 17x17 A-U) with 0.25mm SMD lands."""
    rows = ["A", "B", "C", "D", "E", "F", "G", "H", "J", "K", "L", "M", "N", "P", "R", "T", "U"]
    with BuildFootprint("VFBGA-184", dimensions=VFBGA_184_PACKAGE_DIMS_MM, provenance=_VFBGA184_PROV) as fp:
        for r_idx, r in enumerate(rows):
            y = round(VFBGA_184_FIRST_ROW_Y_MM + r_idx * VFBGA_184_BALL_PITCH_MM, 4)
            for col in VFBGA_184_ROW_COLS[r]:
                x = round(VFBGA_184_FIRST_COL_X_MM + (col - 1) * VFBGA_184_BALL_PITCH_MM, 4)
                name = f"{r}{col}"
                side = PinSide.LEFT if x < 0 else PinSide.RIGHT
                with Locations([(x, y)]):
                    Pad(
                        name=name,
                        label=name,
                        size=(VFBGA_184_PAD_DIAMETER_MM, VFBGA_184_PAD_DIAMETER_MM),
                        shape=PadShape.CIRCLE,
                        pad_type=PadType.SMD,
                        side=side,
                    )
        Box(VFBGA_184_BODY_SIZE_MM, VFBGA_184_BODY_SIZE_MM, VFBGA_184_BODY_HEIGHT_MM)
    return fp


@footprint("MOD-BLE-PCB-ANT", dimensions=(10.0, 15.0, 2.23), provenance=_NINA_PROV)
def fp_mod_ble_pcb_ant() -> BuildFootprint:
    """u-blox NINA-B416-01B BLE module per UBX-19052230 Table 27 (10x15mm, PCB trace antenna)."""
    with BuildFootprint("MOD-BLE-PCB-ANT", dimensions=(10.0, 15.0, 2.23), provenance=_NINA_PROV) as fp:
        with Locations([(4.125, round(5.70 - i * 1.00, 4)) for i in range(10)]):
            Pad(
                name=["RED", "IO_2", "IO_3", "IO_4", "IO_5", "GND", "GREEN", "BLUE", "3V3", "VCC"],
                number=[str(i + 1) for i in range(10)],
                label=["RED", "IO_2", "IO_3", "IO_4", "IO_5", "GND", "GREEN", "BLUE", "VCC_IO", "VCC"],
                size=(1.15, 0.70),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=PinSide.RIGHT,
            )
        with Locations([(round(2.00 - i * 1.00, 4), -3.225) for i in range(5)]):
            Pad(
                name=["RSVD_11", "GND_12", "ANT", "GND_14", "RSVD_15"],
                number=["11", "12", "13", "14", "15"],
                label=["RSVD", "GND", "ANT", "GND", "RSVD"],
                size=(0.70, 1.15),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=PinSide.TOP,
            )
        with Locations([(-4.125, round(-3.30 + i * 1.00, 4)) for i in range(10)]):
            Pad(
                name=["DTR", "DSR", "SWITCH_2", "RESET_N", "RTS", "CTS", "TXD", "RXD", "IO_24", "IO_25"],
                number=[str(i + 16) for i in range(10)],
                label=["DTR", "DSR", "SWITCH_2", "RESET_N", "RTS", "CTS", "TXD", "RXD", "IO_24", "IO_25"],
                size=(1.15, 0.70),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=PinSide.LEFT,
            )
        with Locations([(round(-2.00 + i * 1.00, 4), 5.625) for i in range(5)]):
            Pad(
                name=["GND_26", "IO_27", "NFC1", "NFC2", "GND_30"],
                number=["26", "27", "28", "29", "30"],
                label=["GND", "IO_27", "NFC1", "NFC2", "GND"],
                size=(0.70, 1.15),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=PinSide.BOTTOM,
            )
        gnd_locs = [(round(dx * 1.15, 4), round(1.20 + dy * 1.15, 4)) for dy in (-1, 0, 1) for dx in (-1, 0, 1)]
        gnd_names = [
            "EGP" if (dx == 0 and dy == 0) else f"EGP_{idx}"
            for idx, (dy, dx) in enumerate((y, x) for y in (-1, 0, 1) for x in (-1, 0, 1))
        ]
        with Locations(gnd_locs):
            Pad(
                name=gnd_names,
                number=["31", "32", "33", "34", "35", "36", "37", "38", "39"],
                label=["GND"] * 9,
                size=(0.70, 0.70),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=PinSide.BOTTOM,
            )
        Box(10.0, 15.0, 2.23)
    return fp
