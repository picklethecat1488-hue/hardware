# 🟢 `[BUG-METALLIC-SAWFLY-759]` PCBWay SMT EQ (T-E68W908185A): J5 BOM specifies SMT FTSH-105-01-L-DV-K on through-hole 2x5 1.27mm footprint

- **UUID**: `2cf6c117-5ce1-4820-b43b-f6945891b1b9`
- **ID**: `BUG-METALLIC-SAWFLY-759`
- **Status**: `CLOSED`
- **Severity**: `HIGH`
- **Category**: `PCB`
- **Component**: `carrier_board`
- **Resolved**: `2026-12-25 04:07:59 UTC`
- **Accepted**: `2026-12-25 04:08:17 UTC`

#### Description

Row 16 of EQ of T-E68W908185A.xlsx: carrier_board.py specifies Samtec FTSH-105-01-L-DV-K (-DV = SMT gull-wing) on pin_header_2x5_1.27mm, which is a through-hole footprint (0.65mm drills, 1.27mm pitch). Change J5 MPN to through-hole variant FTSH-105-01-L-D (or convert J5 footprint to SMT).

#### Attached Commits

- `ba2d4df1`

#### Review Tasks & Functional Checklist

- [ ] <!-- task:5427cd18 --> Verify J5 uses through-hole MPN FTSH-105-01-L-D (SAM10499-ND) in BOM | `grep J5 build/bom/carrier_board/carrier_board_bom.csv`

#### Resolution Notes

Updated J5 MPN from SMT FTSH-105-01-L-DV-K (SAMTEC-FTSH105-ND) to vertical through-hole FTSH-105-01-L-D (SAM10499-ND) matching the PTH pin_header_2x5_1.27mm footprint in carrier_board.py and both downselection reports; added regression test test_regression_bug_metallic_sawfly_759_j5_through_hole_mpn.
