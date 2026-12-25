# 🟢 `[BUG-AGILE-FLEA-161]` PCBWay EQ-3 (W908185ASE67-EQ-3.1210): 0.25mm VFBGA-184 pads, 0.08mm BGA escape neckdown, and 28-32um outer Cu

- **UUID**: `4f839864-4b10-4194-b702-fb1e7aa75251`
- **ID**: `BUG-AGILE-FLEA-161`
- **Status**: `CLOSED`
- **Severity**: `HIGH`
- **Category**: `PCB`
- **Component**: `carrier_board`
- **Resolved**: `2026-12-25 04:17:43 UTC`
- **Accepted**: `2026-12-25 04:18:43 UTC`

#### Description

Resolve PCBWay Round 3 Engineering Questions (W908185ASE67-EQ-3.1210.xls) for carrier_board: (1) Item 1 (Fig1): reduce U1 (MCXN947VDFT VFBGA-184, 0.50mm pitch) SMD BGA pad diameter from 0.28 mm to 0.25 mm and neck down BGA escape routing trace width inside the U1 fanout area from 0.12 mm to 0.08 mm (3.15 mil), increasing pad-to-trace clearance from 0.050 mm to 0.085 mm while preserving 0.12 mm (50 Ohm SE) outside U1; (2) Item 2 (Fig2): confirm finished outer copper thickness of 28-32 um and plated hole copper thickness of 15-20 um for fine-pitch BGA etching; update Dwgs.User, supplier.py, supplier_pcb_review_deck.md, regenerate Gerbers/gerbers.zip, and attach replied EQ-3 (.xls/.xlsx/.csv).

#### Attached Commits

- `532975f90d7a`
- `b3e5e06f42c9`
- `f811294c01e0`

#### Review Tasks & Functional Checklist

- [ ] <!-- task:36b12262 --> Inspect replied PCBWay Round 3 EQ spreadsheets (.xls, .xlsx, .csv) confirming Option A for Item 1 (0.25mm U1 BGA pads + 0.08mm escape neckdown) and Item 2 (28-32 um outer Cu, 15-20 um hole Cu) | `cat feedback/attachments/BUG-AGILE-FLEA-161/W908185ASE67-EQ-3.1210.csv`
- [ ] <!-- task:1235453b --> Inspect regenerated carrier_board/gerbers.zip packaging, project_summary.txt, and impedance_control_info.txt specifications | `unzip -l build/board/carrier_board/carrier_board/gerbers.zip && cat build/board/carrier_board/carrier_board/impedance_control_info.txt`
- [ ] <!-- task:4d017505 --> Visually inspect U1 (VFBGA-184) 0.25mm BGA pads and 0.08mm BGA escape trace neckdown in PCB Scope workstation | `python tools/scope.py carrier_board/carrier_board`

#### Resolution Notes

Populated PCBWay EQ-3 replies (.xls, .xlsx, .csv) under feedback/attachments/BUG-AGILE-FLEA-161/, reduced U1 VFBGA-184 BGA SMD land diameter from 0.28 mm to 0.25 mm, clipped and necked down U1 BGA fanout escape segments inside [-4.75, 4.75] mm from 0.12 mm to 0.08 mm (>= 0.085 mm pad-to-trace clearance, 0.12 mm 50-ohm SE preserved outside U1), documented 28-32 um finished outer copper and 15-20 um hole wall copper across Dwgs.User, supplier summaries, and review deck, rebuilt carrier_board Gerbers/gerbers.zip, and passed ./tools/verify.py.
