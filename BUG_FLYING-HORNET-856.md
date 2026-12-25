# 🟢 `[BUG-FLYING-HORNET-856]` PCBWay SMT EQ (T-E68W908185A): Y1 BOM regressed to 5032 ECS-240-8-30B-CKM on XTAL-3225-4P footprint

- **UUID**: `bd29f89a-5558-4eba-a226-eac343e8556a`
- **ID**: `BUG-FLYING-HORNET-856`
- **Status**: `CLOSED`
- **Severity**: `HIGH`
- **Category**: `PCB`
- **Component**: `carrier_board`
- **Resolved**: `2026-12-25 04:03:12 UTC`
- **Accepted**: `2026-12-25 04:03:36 UTC`

#### Description

Row 39 of EQ of T-E68W908185A.xlsx: consigned ECS-240-8-30B-CKM is 5032 (5.0x3.2mm nom, measured 4.97x3.19mm) and does not fit XTAL-3225-4P (3.2x2.5mm, 3.43x2.50mm pad span). BUG-SEGMENTED-PALOLO-739 intended to update Y1 to 3225 ECS-240-8-32B-CKM, but carrier_board.py line 1406 still specifies ECS-240-8-30B-CKM. Silkscreen also overlaps Y1 pads.

#### Attached Commits

- `f6795e28`
- `6c6bf457`

#### Review Tasks & Functional Checklist

- [ ] <!-- task:415ca9c7 --> Verify Y1 uses 3225 MPN ECS-240-8-33B2-CKM-TR3 (50-ECS-240-8-33B2-CKM-TR3CT-ND) in BOM | `grep Y1 build/bom/carrier_board/carrier_board_bom.csv`

#### Resolution Notes

Replaced 5032 crystal MPN ECS-240-8-30B-CKM (XC1842CT-ND) — and non-existent placeholder ECS-240-8-32B-CKM in docs — with cataloged 3225 (3.2x2.5x0.8mm) 24MHz 8pF +/-10ppm crystal ECS-240-8-33B2-CKM-TR3 (50-ECS-240-8-33B2-CKM-TR3CT-ND) matching XTAL-3225-4P across carrier_board.py, both downselection reports, and both consignment guides; tightened test_regression_bug_segmented_palolo_739_bom_supplier_questions.
