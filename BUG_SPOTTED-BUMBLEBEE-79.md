# 🟢 `[BUG-SPOTTED-BUMBLEBEE-79]` Rev 4 Audit: Inverted rotation sign in exporter.py/cad_assembler.py and missing B.Cu pad mirroring

- **UUID**: `29b50dcd-4e5d-406b-8c2e-3d1f4289de8d`
- **ID**: `BUG-SPOTTED-BUMBLEBEE-79`
- **Status**: `RESOLVED`
- **Severity**: `CRITICAL`
- **Category**: `PCB`
- **Component**: `provider/pcb`
- **Resolved**: `2026-12-25 05:13:20 UTC`

#### Description

exporter.py (L106-107, L206-207) and cad_assembler.py (L337-338) rotate footprint pads with Y-up CCW instead of KiCad Y-down (matching drc.py/router.py). Additionally, none of exporter.py, drc.py, router.py, or cad_assembler.py mirror B.Cu footprint pad X coordinates (U2 QFN-20 only lands CCW on B.Cu by coincidence because fp_qfn20 was authored Y-up).

#### Attached Commits

- `740fd307`

#### Review Tasks & Functional Checklist

- [ ] <!-- task:87c9eb1e --> Inspect carrier_board B.Cu orientation in 3D scope | `python tools/scope.py projects/carrier_board`
- [ ] <!-- task:7fe8e5ac --> Run KiCad 10 DRC on exported carrier_board PCB | `kicad-cli pcb drc build/board/carrier_board/carrier_board.kicad_pcb`

#### Resolution Notes

Fixed inverted Euler rotation sign in exporter.py and cad_assembler.py, added shared is_footprint_bottom/transform_footprint_pin helpers in provider/pcb/footprint.py, and added B.Cu pad X-mirroring across exporter, DRC, router, and CAD assembler.
