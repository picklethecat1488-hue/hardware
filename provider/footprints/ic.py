"""Declarative integrated circuit (IC) component footprints using build123d primitives."""

from build123d import Box, Locations

from model.wiring import PinSide
from provider.pcb.footprint import BuildFootprint, Pad, PadShape, PadType, footprint


@footprint("SOIC-8", dimensions=(3.9, 4.9, 1.75))
def fp_soic8() -> BuildFootprint:
    """SOIC-8 (3.9x4.9mm, 1.27mm pitch) per KiCad SOIC-8_3.9x4.9mm_P1.27mm (CCW Y-down)."""
    with BuildFootprint("SOIC-8", dimensions=(3.9, 4.9, 1.75)) as fp:
        with Locations([(-2.475, -1.905), (-2.475, -0.635), (-2.475, 0.635), (-2.475, 1.905)]):
            Pad(
                name=["1", "2", "3", "4"],
                number=["1", "2", "3", "4"],
                size=(1.95, 0.6),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=PinSide.LEFT,
            )
        with Locations([(2.475, 1.905), (2.475, 0.635), (2.475, -0.635), (2.475, -1.905)]):
            Pad(
                name=["5", "6", "7", "8"],
                number=["5", "6", "7", "8"],
                size=(1.95, 0.6),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=PinSide.RIGHT,
            )
        Box(3.9, 4.9, 1.75)
    return fp


@footprint("QFN-20", dimensions=(3.0, 3.0, 0.6))
def fp_qfn20() -> BuildFootprint:
    """QFN-20 (3x3mm, 0.4mm pitch, EP 1.65x1.65mm) per KiCad QFN-20-1EP_3x3mm_P0.4mm (CCW Y-down)."""
    with BuildFootprint("QFN-20", dimensions=(3.0, 3.0, 0.6)) as fp:
        with Locations([(-1.45, -0.8), (-1.45, -0.4), (-1.45, 0.0), (-1.45, 0.4), (-1.45, 0.8)]):
            Pad(
                name=["VDD", "VREGD", "VSS", "VREGA", "CR0"],
                number=["1", "2", "3", "4", "5"],
                size=(0.85, 0.20),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=PinSide.LEFT,
            )
        with Locations([(-0.8, 1.45), (-0.4, 1.45), (0.0, 1.45), (0.4, 1.45), (0.8, 1.45)]):
            Pad(
                name=["CR1", "CR2", "CR3", "CR4", "CR5"],
                number=["6", "7", "8", "9", "10"],
                size=(0.20, 0.85),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=PinSide.BOTTOM,
            )
        with Locations([(1.45, 0.8), (1.45, 0.4), (1.45, 0.0), (1.45, -0.4), (1.45, -0.8)]):
            Pad(
                name=["CR6", "CR7", "CT8", "OUTA", "NC1"],
                number=["11", "12", "13", "14", "15"],
                size=(0.85, 0.20),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=PinSide.RIGHT,
            )
        with Locations([(0.8, -1.45), (0.4, -1.45), (0.0, -1.45), (-0.4, -1.45), (-0.8, -1.45)]):
            Pad(
                name=["NC2", "RDY", "SCL", "SDA", "MCLR"],
                number=["16", "17", "18", "19", "20"],
                size=(0.20, 0.85),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=PinSide.TOP,
            )
        with Locations([(0.0, 0.0)]):
            Pad(
                name="EP",
                number="21",
                size=(1.65, 1.65),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=PinSide.BOTTOM,
            )
        Box(3.0, 3.0, 0.6)
    return fp


@footprint("QFN-24", dimensions=(4.0, 4.0, 0.85))
def fp_qfn24() -> BuildFootprint:
    """QFN-24 (4x4mm, 0.5mm pitch, EP 2.7x2.7mm) per KiCad QFN-24-1EP_4x4mm_P0.5mm (CCW Y-down)."""
    with BuildFootprint("QFN-24", dimensions=(4.0, 4.0, 0.85)) as fp:
        with Locations([(-1.9625, round(-1.25 + i * 0.5, 4)) for i in range(6)]):
            Pad(
                name=[str(i + 1) for i in range(6)],
                number=[str(i + 1) for i in range(6)],
                size=(0.825, 0.25),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=PinSide.LEFT,
            )
        with Locations([(round(-1.25 + i * 0.5, 4), 1.9625) for i in range(6)]):
            Pad(
                name=[str(i + 7) for i in range(6)],
                number=[str(i + 7) for i in range(6)],
                size=(0.25, 0.825),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=PinSide.BOTTOM,
            )
        with Locations([(1.9625, round(1.25 - i * 0.5, 4)) for i in range(6)]):
            Pad(
                name=[str(i + 13) for i in range(6)],
                number=[str(i + 13) for i in range(6)],
                size=(0.825, 0.25),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=PinSide.RIGHT,
            )
        with Locations([(round(1.25 - i * 0.5, 4), -1.9625) for i in range(6)]):
            Pad(
                name=[str(i + 19) for i in range(6)],
                number=[str(i + 19) for i in range(6)],
                size=(0.25, 0.825),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=PinSide.TOP,
            )
        with Locations([(0.0, 0.0)]):
            Pad(
                name="EP",
                number="25",
                size=(2.7, 2.7),
                shape=PadShape.RECT,
                pad_type=PadType.SMD,
                side=PinSide.BOTTOM,
            )
        Box(4.0, 4.0, 0.85)
    return fp


@footprint("QFN-16-AMP", dimensions=(3.0, 3.0, 0.75))
def fp_qfn16_amp() -> BuildFootprint:
    """Maxim MAX98357AETE+ 16-lead TQFN (3x3x0.75mm, 0.5mm pitch, pkg 21-0136) with 1.1x1.1mm EP.

    Coordinates follow KiCad Y-down top view (CCW from pin 1 at top-left).
    """
    with BuildFootprint("QFN-16-AMP", dimensions=(3.0, 3.0, 0.75)) as fp:
        # Left edge (pins 1-4, top to bottom)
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
        # Bottom edge (pins 5-8, left to right)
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
        # Right edge (pins 9-12, bottom to top)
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
        # Top edge (pins 13-16, right to left)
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
        # Center exposed thermal pad (Maxim 21-0136 nominal D2=E2=1.10mm)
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


@footprint("USB-C-16P", dimensions=(8.94, 6.5, 3.16))
def fp_usbc_16p() -> BuildFootprint:
    """Build Same Sky UJ20-C-H-G-SMT-P16-TR 16-pin horizontal USB 2.0 Type-C receptacle footprint.

    Coordinates follow KiCad Y-down top view matching datasheet page 3 (mouth/product edge faces +Y
    at y=+4.10mm, rear SMD row at y=-2.55mm; J3 rot=270deg maps mouth to -X board edge and pads to +X):
      - 4 paired power/ground pads (0.60mm wide) at x = +/-3.20, +/-2.40 mm
      - 8 signal pads (0.30mm wide) at x = +/-1.75, +/-1.25, +/-0.75, +/-0.25 mm
      - 4 slotted PTH shield tabs at x = +/-4.32 mm (8.64mm span), 4.00mm Y pitch.
    """
    with BuildFootprint("USB-C-16P", dimensions=(8.94, 6.5, 3.16)) as fp:
        # Paired GND / VBUS pads (0.60 x 1.20 mm)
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
        # Signal row (0.30 x 1.20 mm)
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
        # Rear slotted shield tabs (1.00 x 1.80 mm pad, 0.60 x 1.40 mm slot)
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
        # Front slotted shield tabs (1.00 x 2.20 mm pad, 0.60 x 1.80 mm slot)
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


@footprint("BGA-196", dimensions=(12.0, 12.0, 1.4))
def fp_bga196() -> BuildFootprint:
    """BGA-196 14x14 ball grid array package with 0.8mm pitch (KiCad Y-down, A1 top-left)."""
    rows = ["A", "B", "C", "D", "E", "F", "G", "H", "J", "K", "L", "M", "N", "P"]
    with BuildFootprint("BGA-196", dimensions=(12.0, 12.0, 1.4)) as fp:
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


@footprint("M.2-KEY-M", dimensions=(22.0, 6.0, 3.2))
def fp_m2_key_m() -> BuildFootprint:
    """M.2 Key-M legacy connector fixture footprint (retains 10 thru-hole pins for BUG-156)."""
    with BuildFootprint("M.2-KEY-M", dimensions=(22.0, 6.0, 3.2)) as fp:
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
    """Hirose FH12-30S-0.5SH(55) 30-position 0.50mm pitch single-row bottom-contact FPC receptacle.

    Geometry matches KiCad Hirose_FH12-30S-0.5SH_1x30-1MP_P0.50mm_Horizontal (inverted Y so
    signal tails sit at y=-1.85mm pointing into the PCB and cable entry faces +Y).
    """
    pin_names = [
        "GND",
        "3V3",
        "D0_P",
        "D0_N",
        "CLK_P",
        "CLK_N",
        "NC1",
        "NC2",
        "NC3",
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
    with BuildFootprint("FPC-30P-0.5MM", dimensions=(18.1, 5.6, 2.0)) as fp:
        signal_locs = [(round(-7.25 + i * 0.5, 4), -1.85) for i in range(30)]
        with Locations(signal_locs):
            Pad(
                name=pin_names,
                number=[str(i + 1) for i in range(30)],
                label=pin_names,
                size=(0.30, 1.30),
                shape=PadShape.RECT,
                pad_type=PadType.SMD,
                side=PinSide.BOTTOM,
            )
        with Locations([(-9.15, 1.40)]):
            Pad(
                name="MP1", number="MP", size=(1.80, 2.20), shape=PadShape.RECT, pad_type=PadType.SMD, side=PinSide.LEFT
            )
        with Locations([(9.15, 1.40)]):
            Pad(
                name="MP2",
                number="MP",
                size=(1.80, 2.20),
                shape=PadShape.RECT,
                pad_type=PadType.SMD,
                side=PinSide.RIGHT,
            )
        Box(18.1, 5.6, 2.0)
    return fp


@footprint("FPC-30P-0.5MM-TAB", dimensions=(18.1, 5.6, 0.2))
def fp_fpc_30p_05mm_tab() -> BuildFootprint:
    """X-mirrored FPC-30P contact fingers for bottom-contact Hirose FH12-30S-0.5SH(55) mating.

    When inserted copper-side (F.Cu) down into J2, X reflects so pin 1 (+7.25) aligns 1:1 with J2 pin 1 (-7.25).
    """
    pin_names = [
        "GND",
        "3V3",
        "D0_P",
        "D0_N",
        "CLK_P",
        "CLK_N",
        "NC1",
        "NC2",
        "NC3",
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
    with BuildFootprint("FPC-30P-0.5MM-TAB", dimensions=(18.1, 5.6, 0.2)) as fp:
        signal_locs = [(round(7.25 - i * 0.5, 4), -1.85) for i in range(30)]
        with Locations(signal_locs):
            Pad(
                name=pin_names,
                number=[str(i + 1) for i in range(30)],
                label=pin_names,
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


@footprint("WSON-8", dimensions=(8.0, 6.0, 0.8))
def fp_wson8() -> BuildFootprint:
    """WSON-8 8x6mm SPI/NAND flash package with 4.3x3.4mm EP (Winbond W25N01GV, CCW Y-down)."""
    with BuildFootprint("WSON-8", dimensions=(8.0, 6.0, 0.8)) as fp:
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
    """TDFN-8 (2x2mm, 0.5mm pitch, EP 0.8x1.6mm) per KiCad DFN-8-1EP_2x2mm (CCW Y-down)."""
    with BuildFootprint("TDFN-8", dimensions=(2.0, 2.0, 0.8)) as fp:
        with Locations([(-1.0, -0.75), (-1.0, -0.25), (-1.0, 0.25), (-1.0, 0.75)]):
            Pad(
                name=["1", "2", "3", "4"],
                number=["1", "2", "3", "4"],
                size=(0.7, 0.25),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=PinSide.LEFT,
            )
        with Locations([(1.0, 0.75), (1.0, 0.25), (1.0, -0.25), (1.0, -0.75)]):
            Pad(
                name=["5", "6", "7", "8"],
                number=["5", "6", "7", "8"],
                size=(0.7, 0.25),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=PinSide.RIGHT,
            )
        with Locations([(0.0, 0.0)]):
            Pad(
                name="EP",
                number="9",
                size=(0.8, 1.6),
                shape=PadShape.RECT,
                pad_type=PadType.SMD,
                side=PinSide.BOTTOM,
            )
        Box(2.0, 2.0, 0.8)
    return fp


@footprint("WSON-10-DLH", dimensions=(2.2, 2.0, 0.8))
def fp_wson10_dlh() -> BuildFootprint:
    """TI WSON-10 DLH0010A (2.2x2.0mm, 0.4mm pitch, EP 0.9x1.5mm) for BQ25185DLHR (CCW Y-down)."""
    with BuildFootprint("WSON-10-DLH", dimensions=(2.2, 2.0, 0.8)) as fp:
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
    """TSSOP-24 (JEDEC MO-153 AD / TI PW0024A) 24-lead 4.4x7.8mm 0.65mm pitch package.

    Coordinates follow KiCad Y-down top view (CCW from pin 1 at top-left).
    """
    with BuildFootprint("TSSOP-24", dimensions=(4.4, 7.8, 1.2)) as fp:
        with Locations([(-2.8625, round(-3.575 + i * 0.65, 4)) for i in range(12)]):
            Pad(
                name=[str(i + 1) for i in range(12)],
                number=[str(i + 1) for i in range(12)],
                size=(1.475, 0.40),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=PinSide.LEFT,
            )
        with Locations([(2.8625, round(3.575 - i * 0.65, 4)) for i in range(12)]):
            Pad(
                name=[str(i + 13) for i in range(12)],
                number=[str(i + 13) for i in range(12)],
                size=(1.475, 0.40),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=PinSide.RIGHT,
            )
        Box(4.4, 7.8, 1.2)
    return fp


@footprint("TSSOP-16", dimensions=(4.4, 5.0, 1.1))
def fp_tssop16() -> BuildFootprint:
    """TSSOP-16 (4.4x5.0mm, 0.65mm pitch) per KiCad TSSOP-16_4.4x5mm_P0.65mm (CCW Y-down)."""
    with BuildFootprint("TSSOP-16", dimensions=(4.4, 5.0, 1.1)) as fp:
        with Locations([(-2.8625, round(-2.275 + i * 0.65, 4)) for i in range(8)]):
            Pad(
                name=[str(i + 1) for i in range(8)],
                number=[str(i + 1) for i in range(8)],
                size=(1.475, 0.4),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=PinSide.LEFT,
            )
        with Locations([(2.8625, round(2.275 - i * 0.65, 4)) for i in range(8)]):
            Pad(
                name=[str(i + 9) for i in range(8)],
                number=[str(i + 9) for i in range(8)],
                size=(1.475, 0.4),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=PinSide.RIGHT,
            )
        Box(4.4, 5.0, 1.1)
    return fp


@footprint("VQFN-16", dimensions=(3.0, 3.0, 0.9))
def fp_vqfn16() -> BuildFootprint:
    """VQFN-16 (3x3mm, 0.5mm pitch, EP 1.6x1.6mm) per KiCad VQFN-16-1EP_3x3mm_P0.5mm (CCW Y-down)."""
    with BuildFootprint("VQFN-16", dimensions=(3.0, 3.0, 0.9)) as fp:
        with Locations([(-1.4375, -0.75), (-1.4375, -0.25), (-1.4375, 0.25), (-1.4375, 0.75)]):
            Pad(
                name=["1", "2", "3", "4"],
                number=["1", "2", "3", "4"],
                size=(0.875, 0.25),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=PinSide.LEFT,
            )
        with Locations([(-0.75, 1.4375), (-0.25, 1.4375), (0.25, 1.4375), (0.75, 1.4375)]):
            Pad(
                name=["5", "6", "7", "8"],
                number=["5", "6", "7", "8"],
                size=(0.25, 0.875),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=PinSide.BOTTOM,
            )
        with Locations([(1.4375, 0.75), (1.4375, 0.25), (1.4375, -0.25), (1.4375, -0.75)]):
            Pad(
                name=["9", "10", "11", "12"],
                number=["9", "10", "11", "12"],
                size=(0.875, 0.25),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=PinSide.RIGHT,
            )
        with Locations([(0.75, -1.4375), (0.25, -1.4375), (-0.25, -1.4375), (-0.75, -1.4375)]):
            Pad(
                name=["13", "14", "15", "16"],
                number=["13", "14", "15", "16"],
                size=(0.25, 0.875),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=PinSide.TOP,
            )
        with Locations([(0.0, 0.0)]):
            Pad(
                name="EP",
                number="17",
                size=(1.6, 1.6),
                shape=PadShape.RECT,
                pad_type=PadType.SMD,
                side=PinSide.BOTTOM,
            )
        Box(3.0, 3.0, 0.9)
    return fp


@footprint("QFN-32", dimensions=(5.0, 5.0, 0.9))
def fp_qfn32() -> BuildFootprint:
    """QFN-32 (5x5mm, 0.5mm pitch, EP 3.1x3.1mm) per KiCad QFN-32-1EP_5x5mm_P0.5mm (CCW Y-down)."""
    with BuildFootprint("QFN-32", dimensions=(5.0, 5.0, 0.9)) as fp:
        with Locations([(-2.4375, round(-1.75 + i * 0.5, 4)) for i in range(8)]):
            Pad(
                name=[str(i + 1) for i in range(8)],
                number=[str(i + 1) for i in range(8)],
                size=(0.875, 0.25),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=PinSide.LEFT,
            )
        with Locations([(round(-1.75 + i * 0.5, 4), 2.4375) for i in range(8)]):
            Pad(
                name=[str(i + 9) for i in range(8)],
                number=[str(i + 9) for i in range(8)],
                size=(0.25, 0.875),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=PinSide.BOTTOM,
            )
        with Locations([(2.4375, round(1.75 - i * 0.5, 4)) for i in range(8)]):
            Pad(
                name=[str(i + 17) for i in range(8)],
                number=[str(i + 17) for i in range(8)],
                size=(0.875, 0.25),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=PinSide.RIGHT,
            )
        with Locations([(round(1.75 - i * 0.5, 4), -2.4375) for i in range(8)]):
            Pad(
                name=[str(i + 25) for i in range(8)],
                number=[str(i + 25) for i in range(8)],
                size=(0.25, 0.875),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=PinSide.TOP,
            )
        with Locations([(0.0, 0.0)]):
            Pad(
                name="EP",
                number="33",
                size=(3.1, 3.1),
                shape=PadShape.RECT,
                pad_type=PadType.SMD,
                side=PinSide.BOTTOM,
            )
        Box(5.0, 5.0, 0.9)
    return fp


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


@footprint("VFBGA-184", dimensions=VFBGA_184_PACKAGE_DIMS_MM)
def fp_vfbga184() -> BuildFootprint:
    """NXP VFBGA-184 (SOT2172-1, 9x9x0.86mm, 0.50mm pitch, 17x17 A-U) with 0.25mm SMD lands.

    Coordinates follow KiCad Y-down top view (ball A1 at top-left (-4.0, -4.0)).
    """
    rows = ["A", "B", "C", "D", "E", "F", "G", "H", "J", "K", "L", "M", "N", "P", "R", "T", "U"]
    with BuildFootprint("VFBGA-184", dimensions=VFBGA_184_PACKAGE_DIMS_MM) as fp:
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


@footprint("MOD-BLE-PCB-ANT", dimensions=(10.0, 15.0, 2.23))
def fp_mod_ble_pcb_ant() -> BuildFootprint:
    """u-blox NINA-B416-01B (and nested NINA-B3xx) BLE module per UBX-19052230 (10x15mm, PCB trace antenna).

    KiCad Y-down top view rotated 180deg so internal PIFA antenna faces -Y (ble_antenna_keepout)
    with Pin 1 at bottom-right (+4.125, +5.700), preserving CCW pin order:
      - Right edge (pins 1-10):  x = +4.125, y = +5.70 down to -3.30 (pitch 1.00 mm)
      - Antenna edge (11-15):    y = -3.225, x = +2.00 down to -2.00 (pitch 1.00 mm)
      - Left edge (pins 16-25):  x = -4.125, y = -3.30 down to +5.70 (pitch 1.00 mm)
      - Bottom edge (26-30):     y = +5.625, x = -2.00 up to +2.00 (pitch 1.00 mm)
      - Central GND array:       3x3 thermal/ground grid at pitch 1.15 mm centered at (0, +1.20)
    """
    with BuildFootprint("MOD-BLE-PCB-ANT", dimensions=(10.0, 15.0, 2.23)) as fp:
        # Right edge: Pins 1-10 (bottom to top)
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

        # Top antenna-side edge: Pins 11-15 (right to left)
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

        # Left edge: Pins 16-25 (top to bottom)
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

        # Bottom edge: Pins 26-30 (left to right)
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

        # Central ground pad array (Table 27: 0.70x0.70mm, pitch P=1.15mm)
        gnd_locs = [(round(dx * 1.15, 4), round(1.20 + dy * 1.15, 4)) for dy in (-1, 0, 1) for dx in (-1, 0, 1)]
        gnd_names = [
            "EGP" if (dx == 0 and dy == 0) else f"EGP_{idx}"
            for idx, (dy, dx) in enumerate((y, x) for y in (-1, 0, 1) for x in (-1, 0, 1))
        ]
        with Locations(gnd_locs):
            Pad(
                name=gnd_names,
                label="GND",
                size=(0.70, 0.70),
                shape=PadShape.ROUNDRECT,
                pad_type=PadType.SMD,
                side=PinSide.BOTTOM,
            )
        Box(10.0, 15.0, 2.23)
    return fp
