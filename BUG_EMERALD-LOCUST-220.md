# 🟢 `[BUG-EMERALD-LOCUST-220]` Rev 4 Audit: Fix hardcoded APPROVED/kicad-cli title block, TOC truncation, schematic overlaps, and stale carrier_board docs

- **UUID**: `f1221978-82b5-478f-b2c9-c7d247f222ec`
- **ID**: `BUG-EMERALD-LOCUST-220`
- **Status**: `RESOLVED`
- **Severity**: `MEDIUM`
- **Category**: `INFRASTRUCTURE`
- **Component**: `provider/schematic`
- **Resolved**: `2026-12-25 05:20:59 UTC`

#### Description

schematic_diagram.py hardcodes 'Status: APPROVED' and 'Tool: kicad-cli'; toc.py truncates titles with '...'; Sheets 1, 6, 7, 8, 9, 10, 13, 17, 19 have label/wire overlaps or clipped pin names; carrier_board.md, supplier_pcb_review_deck.md, and downselection_report.md still list removed parts (BQ24074, D8, JST-SH 5P, IQS7222A, 11x11mm VFBGA).

#### Attached Commits

- `740fd307`

#### Review Tasks & Functional Checklist

- [ ] <!-- task:3abcf3b5 --> Open regenerated 23-sheet carrier_board schematic PDF | `open build/schematics/carrier_board/carrier_board_schematic.pdf`
- [ ] <!-- task:b5c38657 --> Review updated consignment sourcing guide | `head -n 60 projects/carrier_board/docs/consignment_sourcing_and_shipping_guide.md`

#### Resolution Notes

Updated schematic metadata to Status: REVIEW and Tool: hardware-pcb, widened title-block/TOC truncation (MAX_ENTRY_LEN 95 -> 120), deduplicated sheet title prefixes, added *VSYS* to POWER_NET_PATTERNS, split BQ25185 and MCU Power onto dedicated sheets (23 total), and synced all 5 stale carrier_board/root documentation files.
