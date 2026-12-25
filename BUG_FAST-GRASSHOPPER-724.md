# 🟢 `[BUG-FAST-GRASSHOPPER-724]` PCBWay SMT EQ (T-E68W908185A): C15, C16, C17, and D8 coordinates have no pads on board (stale BOM/CPL)

- **UUID**: `b71727ac-d763-497e-9c3e-5c5f2da66936`
- **ID**: `BUG-FAST-GRASSHOPPER-724`
- **Status**: `CLOSED`
- **Severity**: `HIGH`
- **Category**: `PCB`
- **Component**: `carrier_board`
- **Resolved**: `2026-12-25 04:09:44 UTC`
- **Accepted**: `2026-12-25 04:10:03 UTC`

#### Description

Supplier EQ for SMT order T-E68W908185A (EQ of T-E68W908185A.xlsx, rows 3, 9, and 13): coordinates for C17 (0.1uF 0402, CC0402KRX7R9BB104), C15/C16 (10uF 0603, GRM188R61A106KE69D), and D8 (TVS_3V3 SOD-123, SMF05CT1G) do not correspond to any pads on the fabricated bare PCB. Root cause: all four parts were intentionally removed as redundant parallel 3V3-to-GND decoupling/TVS components in commit 3120b5c6 (BUG-JUMPING-SILVERFISH-144) to eliminate B.Cu stubs and preserve the ground plane; the bare board reflects the post-removal Gerbers, whereas the SMT order BOM and centroid files were submitted from the pre-removal revision. Note: the same workbook (EQ of T-E68W908185A.xlsx) also contains 10 passive brand confirmations and 11 separate unaddressed component/footprint mismatch EQs (D1, J2, J3, J5, J13, SW1/SW2, U1, U4, U6, U11, Y1) requiring separate tracking and user decisions.

#### Review Tasks & Functional Checklist

- [ ] <!-- task:1b06c7a1 --> Inspect replied PCBWay EQ responses for C17, C15/C16, and D8 (Rows 3, 9, and 13) | `cat feedback/attachments/BUG-FAST-GRASSHOPPER-724/EQ_of_T-E68W908185A_C15_C16_C17_D8.csv`
- [ ] <!-- task:80e6e95e --> Verify current carrier_board BOM, centroid pos.csv, and B.Cu/B.Mask/B.Silkscreen Gerbers exclude C15, C16, C17, and D8 | `cat build/bom/carrier_board/carrier_board_pos.csv && cat build/bom/carrier_board/carrier_board_bom.csv`
- [ ] <!-- task:0026cd1f --> Inspect carrier_board B.Cu back side in Scope to confirm empty bottom-right ground plane where C15-C17 and D8 were removed | `python tools/scope.py carrier_board/carrier_board`

#### Resolution Notes

Confirmed C15, C16 (10uF 0603, GRM188R61A106KE69D), C17 (0.1uF 0402, CC0402KRX7R9BB104), and D8 (TVS_3V3 SOD-123, SMF05CT1G) were intentionally removed in commit 3120b5c6 (BUG-JUMPING-SILVERFISH-144) as redundant parallel 3V3-to-GND decoupling/TVS parts to eliminate B.Cu stubs and preserve the ground plane. The fabricated bare board matches the post-removal Gerbers (no pads, mask openings, or silkscreen); SMT order T-E68W908185A used stale pre-removal BOM/centroid files. Saved original workbook, missing-pad screenshot, replied EQ workbook (rows 3, 9, 13 only; other EQ rows left blank pending user review), and CSV summary under feedback/attachments/BUG-FAST-GRASSHOPPER-724/. Confirmed current build/bom/carrier_board/ and zipped fab artifacts (bom_templates.zip, centroid_files.zip, gerbers.zip) already omit C15, C16, C17, and D8.
