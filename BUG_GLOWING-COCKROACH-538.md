# 🟢 `[BUG-GLOWING-COCKROACH-538]` PCBWay SMT EQ (T-E68W908185A): U11 (NINA-B312-02B) MOD-BLE-PCB-ANT has 27 scrambled pads instead of u-blox land pattern

- **UUID**: `6a5019ae-320a-4a30-b97d-4765d8b83923`
- **ID**: `BUG-GLOWING-COCKROACH-538`
- **Status**: `CLOSED`
- **Severity**: `CRITICAL`
- **Category**: `PCB`
- **Component**: `carrier_board`
- **Resolved**: `2026-12-25 04:13:51 UTC`
- **Accepted**: `2026-12-25 04:14:07 UTC`

#### Description

Row 38 of EQ of T-E68W908185A.xlsx: NINA-B312-02B does not match board land pattern. provider/footprints/ic.py MOD-BLE-PCB-ANT defines 27 pads with wrong side assignments (pin 6 on top; 11/12/15/18 on top; 19-23 on bottom; 24-30 on right; single center pad). Per u-blox_NINA-B30_datasheet.pdf Figure 5, real pins are 1-10 left, 11-15 bottom (antenna end), 16-25 right, 26-30 top, plus multi-pad center GND grid. Also silkscreen overlaps pads.

#### Attached Commits

- `e371e464`

#### Review Tasks & Functional Checklist

- [ ] <!-- task:99a259e0 --> Inspect MOD-BLE-PCB-ANT 39-pad NINA-B312 footprint in Scope | `python tools/scope.py footprints/MOD-BLE-PCB-ANT`
- [ ] <!-- task:fdfa1421 --> Verify KiCad 10 DRC reports 0 violations and 0 unconnected items | `/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli pcb drc --severity-all build/board/carrier_board/carrier_board.kicad_pcb`

#### Resolution Notes

Updated MOD-BLE-PCB-ANT to u-blox NINA-B312-02B Table 27 LGA-72 (10.0x15.0x2.23 mm) in KiCad Y-down 180-deg orientation (antenna edge north toward -Y keepout, central 3x3 GND grid, 39 total pads), grounded GND_12/14/26/30 and all EGP pads, mapped pins 11/15 as RSVD_11/RSVD_15 (SWD disabled on NINA-B312), rerouted, and verified 0 Python/KiCad 10 DRC violations.
