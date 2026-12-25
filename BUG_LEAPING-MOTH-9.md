# 🟢 `[BUG-LEAPING-MOTH-9]` PCBWay SMT EQ (T-E68W908185A): U4 (MAX98357AETE+) QFN-16-AMP has only 9 pads and no exposed thermal pad

- **UUID**: `0abf4ae9-74cd-4c15-aeff-0e2bada0a9f9`
- **ID**: `BUG-LEAPING-MOTH-9`
- **Status**: `CLOSED`
- **Severity**: `CRITICAL`
- **Category**: `PCB`
- **Component**: `carrier_board`
- **Resolved**: `2026-12-25 04:17:50 UTC`
- **Accepted**: `2026-12-25 04:18:43 UTC`

#### Description

Row 31 of EQ of T-E68W908185A.xlsx: MAX98357AETE+ does not match board land pattern. provider/footprints/ic.py QFN-16-AMP defines only 9 perimeter pads (4 left, 2 bottom, 2 right, 1 top) and omits the center exposed pad, whereas Maxim package 21-0136 (16L TQFN 3x3x0.75mm, 0.50mm pitch) requires 16 perimeter pads (4 per side) plus exposed pad.

#### Attached Commits

- `e371e464`

#### Review Tasks & Functional Checklist

- [ ] <!-- task:684cd86c --> Inspect QFN-16-AMP 16+EP footprint in Scope | `python tools/scope.py footprints/QFN-16-AMP`
- [ ] <!-- task:0b5e1127 --> Verify KiCad 10 DRC reports 0 violations and 0 unconnected items | `/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli pcb drc --severity-all build/board/carrier_board/carrier_board.kicad_pcb`

#### Resolution Notes

Updated QFN-16-AMP to MAX98357AETE+ 3.0x3.0x0.75 mm KiCad Y-down CCW land pattern (16 perimeter pads + 1.1x1.1 mm exposed pad EP), wired VDD_8->3V3 and GND_11/GND_15/EP->GND, rerouted, and verified 0 Python/KiCad 10 DRC violations.
