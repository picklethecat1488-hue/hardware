# 🟢 `[BUG-PROBOSCID-MOTH-729]` PCBWay SMT EQ (T-E68W908185A): J13 (S2B-PH-K-S) right-angle housing blocks C8 pad

- **UUID**: `a04deddb-f0cf-4387-b67d-3a9810db8670`
- **ID**: `BUG-PROBOSCID-MOTH-729`
- **Status**: `RESOLVED`
- **Severity**: `HIGH`
- **Category**: `PCB`
- **Component**: `carrier_board`
- **Resolved**: `2026-12-25 04:08:51 UTC`
- **Accepted**: `2026-12-25 04:08:46 UTC`

#### Description

Row 19 of EQ of T-E68W908185A.xlsx: J13 at (-23.0, 16.0) uses side-entry JST S2B-PH-K-S (7.6mm deep, 5.9mm wide), which physically covers C8 at (-23.0, 21.0) (pads start at y=20.6) and crowds C13 at (-20.0, 14.0). Do not float J13; switch to top-entry B2B-PH-K-S (4.5mm deep) and/or relocate C8 for full courtyard clearance. Also clean up silkscreen overlap.

#### Attached Commits

- `65f40f4a`

#### Review Tasks & Functional Checklist

- [ ] <!-- task:19b69190 --> Verify J13 uses top-entry B2B-PH-K-S (455-1704-ND) and clears C8 pad in Scope | `python tools/scope.py carrier_board/carrier_board`

#### Resolution Notes

Switched J13 MPN from side-entry S2B-PH-K-S (455-1165-ND, 7.6mm deep) to top-entry B2B-PH-K-S (455-1704-ND, 4.5mm deep) matching the JST-PH-2P footprint so J13 clears C8 (dy=5.0mm centre-to-centre, >=1.8mm clearance to C8 pad edge). Updated both downselection reports and projects/carrier_board.md; added regression test test_regression_bug_proboscid_moth_729_j13_top_entry_mpn. Note: C13 at (-20.0, 14.0) should also be nudged +X/-Y during the full Rev 3 layout/routing pass for extra courtyard margin.
