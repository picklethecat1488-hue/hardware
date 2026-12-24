# 🔴 `[BUG-EMERALD-LOCUST-220]` Rev 4 Audit: Fix hardcoded APPROVED/kicad-cli title block, TOC truncation, schematic overlaps, and stale carrier_board docs

- **UUID**: `f1221978-82b5-478f-b2c9-c7d247f222ec`
- **ID**: `BUG-EMERALD-LOCUST-220`
- **Status**: `OPEN`
- **Severity**: `MEDIUM`
- **Category**: `INFRASTRUCTURE`
- **Component**: `provider/schematic`

#### Description

schematic_diagram.py hardcodes 'Status: APPROVED' and 'Tool: kicad-cli'; toc.py truncates titles with '...'; Sheets 1, 6, 7, 8, 9, 10, 13, 17, 19 have label/wire overlaps or clipped pin names; carrier_board.md, supplier_pcb_review_deck.md, and downselection_report.md still list removed parts (BQ24074, D8, JST-SH 5P, IQS7222A, 11x11mm VFBGA).
