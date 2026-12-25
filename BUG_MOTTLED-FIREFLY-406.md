# 🟢 `[BUG-MOTTLED-FIREFLY-406]` PCBWay SMT EQ (T-E68W908185A): SW1/SW2 (PTS645SL43SMTR92LFS) SW_PUSH_SMD has 2 pads (3x2.5mm) instead of 4 pads (6x6mm)

- **UUID**: `4b33ce3e-012f-4ab2-831d-b887444d50e9`
- **ID**: `BUG-MOTTLED-FIREFLY-406`
- **Status**: `CLOSED`
- **Severity**: `CRITICAL`
- **Category**: `PCB`
- **Component**: `carrier_board`
- **Resolved**: `2026-12-25 04:14:23 UTC`
- **Accepted**: `2026-12-25 04:14:49 UTC`

#### Description

Row 27 of EQ of T-E68W908185A.xlsx: PTS645SL43SMTR92LFS is a 4-pin 6x6mm SMT tactile switch (recommended PCB layout 9.5x5.8mm outer span, 3.2mm row pitch), whereas provider/footprints/smd.py SW_PUSH_SMD defines only 2 pads in a 3.0x2.5mm body. Silkscreen also overlaps SW1 pads.

#### Attached Commits

- `e371e464`

#### Review Tasks & Functional Checklist

- [ ] <!-- task:cecb02c1 --> Inspect SW_PUSH_SMD 6x6 mm 4-pad footprint in Scope | `python tools/scope.py footprints/SW_PUSH_SMD`
- [ ] <!-- task:3f708992 --> Verify KiCad 10 DRC reports 0 violations and 0 unconnected items | `/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli pcb drc --severity-all build/board/carrier_board/carrier_board.kicad_pcb`

#### Resolution Notes

Updated SW_PUSH_SMD to C&K PTS645SL43SMTR92LFS (6.0x6.0x4.3 mm, 4 pads at (+/-3.98, +/-2.25) size 1.55x1.3 mm), relocated SW1 to (-3.5, -17.0) and SW2 to (-11.0, -34.0), wired 1,2->reset and 3,4->GND, rerouted, and verified 0 Python/KiCad 10 DRC violations.
