# 🟢 `[BUG-VIBRANT-COCOON-721]` PCBWay SMT EQ (T-E68W908185A): J3 (USB-C-16P) has only 10 irregular SMD pads and mismatches UJ20-C-H-G-SMT-P16-TR

- **UUID**: `b8ab2211-dd36-41fe-b9ca-5b046f51f3f5`
- **ID**: `BUG-VIBRANT-COCOON-721`
- **Status**: `CLOSED`
- **Severity**: `CRITICAL`
- **Category**: `PCB`
- **Component**: `carrier_board`
- **Resolved**: `2026-12-25 04:11:16 UTC`
- **Accepted**: `2026-12-25 04:11:32 UTC`

#### Description

Row 15 of EQ of T-E68W908185A.xlsx: consigned UJ20-C-H-G-SMT-P16-TR (note: Excel text dropped the '6' as P1) does not match USB-C-16P pads. provider/footprints/ic.py USB-C-16P defines only 10 SMD pads at irregular pitches (0.8/0.55/0.5mm) plus 4 TH shield tabs (+/-4.2, y=0.0/3.5), which does not fit any standard 16-pin USB-C receptacle. Also update BOM MPN/Supplier_PN if switching from TYPE-C-16P-3MD to consigned UJ20-C-H-G-SMT-P16-TR.

#### Attached Commits

- `e371e464`

#### Review Tasks & Functional Checklist

- [ ] <!-- task:1e940218 --> Inspect USB-C-16P footprint in Scope and confirm G85 slots in carrier_board-PTH.drl | `python tools/scope.py footprints/USB-C-16P`
- [ ] <!-- task:af6e8d25 --> Verify KiCad 10 DRC reports 0 violations and 0 unconnected items | `/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli pcb drc --severity-all build/board/carrier_board/carrier_board.kicad_pcb`

#### Resolution Notes

Updated J3 and USB-C-16P to Same Sky UJ20-C-H-G-SMT-P16-TR (vendored official datasheet), 12 SMD pads inward at x=-22.45 + 4 slotted oval PTH shield tabs (drill oval 0.6x1.4 and 0.6x1.8 mm, 4 G85 slot commands in Excellon), wired DP2->USB_DP and DN2->USB_DM, added end-to-end drill_size_mm export and fixed diagonal silkscreen corner ticks, and verified 0 Python/KiCad 10 DRC violations.
