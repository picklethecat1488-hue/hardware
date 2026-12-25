# 🟢 `[BUG-POLLEN-MAYFLY-616]` PCBWay SMT EQ (T-E68W908185A): D1 (CLV1A-FKB-CK1VW1DE1BB7C3C3) LED_RGB_4P too small (2.1mm vs 3.5x2.8mm) and pin 4/pin 2 anode swap

- **UUID**: `e571877e-59ce-436f-9023-a3e09c884eda`
- **ID**: `BUG-POLLEN-MAYFLY-616`
- **Status**: `CLOSED`
- **Severity**: `CRITICAL`
- **Category**: `PCB`
- **Component**: `carrier_board`
- **Resolved**: `2026-12-25 04:11:47 UTC`
- **Accepted**: `2026-12-25 04:12:04 UTC`

#### Description

Row 11 of EQ of T-E68W908185A.xlsx: consigned Cree CLV1A-FKB-CK1VW1DE1BB7C3C3 is SMD3528 (3.5x2.8mm, 2.2mm pad vertical span), whereas provider/footprints/smd.py LED_RGB_4P is 2.1x2.1mm (2.3mm diagonal). In addition, the datasheet shows Pin 1=R cathode, Pin 2=Common Anode, Pin 3=B cathode, Pin 4=G cathode, but carrier_board.py wires d1.pin('4') to 3V3 instead of pin 2. Silkscreen also overlaps pads.

#### Attached Commits

- `e371e464`

#### Review Tasks & Functional Checklist

- [ ] <!-- task:334a1019 --> Inspect LED_RGB_4P 3.5x2.8 mm Y-down CCW footprint in Scope | `python tools/scope.py footprints/LED_RGB_4P`
- [ ] <!-- task:5672ed31 --> Verify KiCad 10 DRC reports 0 violations and 0 unconnected items | `/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli pcb drc --severity-all build/board/carrier_board/carrier_board.kicad_pcb`

#### Resolution Notes

Updated LED_RGB_4P to Cree CLV1A-FKB SMD3528 (3.5x2.8x1.9 mm, 3.2x2.8 body) in KiCad Y-down CCW pin order (1=R, 2=A, 3=B, 4=G), relocated D1 to (14.0, 20.5), wired pin 2->3V3 and pin 4->LED_G, rerouted, and verified 0 Python/KiCad 10 DRC violations.
