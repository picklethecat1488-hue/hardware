# 🔴 `[BUG-WINGED-CENTIPEDE-176]` PCBWay SMT EQ (T-E68W908185A): J2/J4 (FH12-30S-0.5SH(55)) FPC-30P-0.5MM uses 1.0mm dual-row pads instead of 0.5mm single-row

- **UUID**: `13572338-0473-4fef-928b-1287b98f05e8`
- **ID**: `BUG-WINGED-CENTIPEDE-176`
- **Status**: `OPEN`
- **Severity**: `CRITICAL`
- **Category**: `PCB`
- **Component**: `carrier_board`

#### Description

Row 14 of EQ of T-E68W908185A.xlsx: FH12-30S-0.5SH(55) (30-pos 0.50mm pitch single-row right-angle bottom-contact FPC) does not match board pads. provider/footprints/ic.py FPC-30P-0.5MM places 17 pads at 1.0mm pitch on y=0.0 plus 13 NC pads at 1.0mm pitch on y=1.6 instead of 30 single-row 0.50mm pitch pads (14.50mm span) plus mounting tabs. flex_tail J4 shares FPC-30P-0.5MM and must be updated together.

#### Attached Commits

- `e371e464`

#### Review Tasks & Functional Checklist

- [ ] <!-- task:1c249d47 --> Inspect FPC-30P-0.5MM single-row footprint and verify flex_tail KiCad 10 DRC | `python tools/scope.py footprints/FPC-30P-0.5MM`
- [ ] <!-- task:bce1b9f7 --> Verify KiCad 10 DRC reports 0 violations and 0 unconnected items | `/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli pcb drc --severity-all build/board/carrier_board/carrier_board.kicad_pcb`
