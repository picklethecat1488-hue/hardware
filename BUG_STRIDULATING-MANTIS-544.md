# 🟢 `[BUG-STRIDULATING-MANTIS-544]` PCBWay EQ-2 (W908185ASE67-EQ-2.1109): clarify 50-ohm SE only (no diff pairs) on L1 F.Cu and L6 B.Cu

- **UUID**: `d2ac07fb-9d5e-46bc-8f40-ac87a0498bcd`
- **ID**: `BUG-STRIDULATING-MANTIS-544`
- **Status**: `RESOLVED`
- **Severity**: `HIGH`
- **Category**: `PCB`
- **Component**: `carrier_board`
- **Resolved**: `2026-12-09 08:28:37 UTC`
- **Accepted**: `2026-12-09 08:28:32 UTC`

#### Description

Resolve PCBWay follow-up engineering questions W908185ASE67-EQ-2.1109.xls on carrier_board Gerbers: (1) Item 1 Option A — no differential impedance pairs on board (U9 FT232RNQ is 12 Mbps USB Full-Speed with USB_DP on F.Cu and USB_DM on B.Cu; minimum F.Cu grid spacing is 0.130 mm), only 50 Ohm +/- 10% single-ended impedance control; (2) Item 2 N/A per Item 1 Option A; (3) Item 3 Option B — require symmetric 50 Ohm +/- 10% single-ended microstrip control on Bottom Layer L6 (B.Cu W=0.120 mm referenced to continuous L5 In4.Cu GND plane) matching Top Layer L1 (F.Cu W=0.120 mm referenced to L2 In1.Cu GND plane), with zero differential pairs. Synchronize Dwgs.User fab notes, supplier.py impedance_control_info.txt/project_summary, supplier_pcb_review_deck.md, and regenerated gerbers.zip.

#### Attached Commits

- `954da5df`
- `5a1e1f95`
- `ff18c9f8`

#### Review Tasks & Functional Checklist

- [ ] <!-- task:3c8407d0 --> Inspect populated PCBWay EQ-2 Customer Reply entries (Items 1–3) | `cat feedback/attachments/BUG-STRIDULATING-MANTIS-544/W908185ASE67-EQ-2.1109.csv`
- [ ] <!-- task:f254cb0f --> Verify symmetric L1 (ref L2 GND) & L6 (ref L5 GND) 50-ohm SE impedance spec with zero diff pairs | `cat build/board/carrier_board/carrier_board/impedance_control_info.txt`
- [ ] <!-- task:83ccd4c1 --> Verify regenerated standard-only Gerber archive contents for PCBWay upload | `unzip -l build/board/carrier_board/carrier_board/gerbers.zip`
- [ ] <!-- task:ffa83d1a --> Inspect updated Dwgs.User fabrication notes on carrier_board PCB in Scope | `python tools/scope.py carrier_board/carrier_board`

#### Resolution Notes

Resolved PCBWay EQ-2 (W908185ASE67-EQ-2.1109.xls): (1) Populated Customer Reply in W908185ASE67-EQ-2.1109_replied.xls, .xlsx (with embedded Fig1–Fig3 screenshots), and .csv confirming Item 1 Option A (no differential pairs; 50 Ohm +/- 10% single-ended only; 0.130 mm min grid spacing; U9 FT232RNQ is 12 Mbps USB Full-Speed), Item 2 N/A per Option A, and Item 3 Option B (symmetric 50 Ohm +/- 10% single-ended microstrip on Bottom Layer L6 / B.Cu W=0.120 mm referenced to solid L5 / In4.Cu GND plane, zero differential pairs); (2) Synchronized Dwgs.User fab notes, supplier.py project_summary & impedance_control_info.txt, supplier_pcb_review_deck.md, and regenerated build/board/carrier_board/carrier_board/gerbers.zip.
