# 🟢 `[BUG-HUNTER-LONGHORN-434]` Rev 4 Audit: Add BQ25185DLHR LiPo charger/power-path, fix U3 (AP2112K-3.3) VBAT on NC, move U7.VDD to VBAT

- **UUID**: `22acffa7-9992-4aca-a516-8df3cc8f509f`
- **ID**: `BUG-HUNTER-LONGHORN-434`
- **Status**: `RESOLVED`
- **Severity**: `CRITICAL`
- **Category**: `PCB`
- **Component**: `carrier_board`
- **Resolved**: `2026-12-25 05:15:15 UTC`

#### Description

carrier_board lacks a battery charger/power-path IC; U3 (AP2112K-3.3TRG1) has VBAT wired to NC pin 4; U7 (MAX17048G+T10) VDD is on 3V3 instead of VBAT. Add TI BQ25185DLHR (WSON-10 DLH 2.2x2.0mm, ILIM/VSET 18k=500mA/4.2V, ISET 1.5k=200mA, TS/MR 10k to GND for non-NTC battery, STAT1/STAT2, /CE low, Cin/Csys/Cbat), feed U3.VIN/EN from VSYS, and connect U7.VDD to VBAT with local 0.1uF bypass and ALRT pull-up.

#### Attached Commits

- `740fd307`

#### Review Tasks & Functional Checklist

- [ ] <!-- task:16421c40 --> Inspect BQ25185 charger sheet in schematic PDF | `open build/schematics/carrier_board/carrier_board_schematic.pdf`
- [ ] <!-- task:94c807cc --> Inspect WSON-10-DLH thermal pad & pins in scope | `python tools/scope.py footprints/WSON-10-DLH`

#### Resolution Notes

Added TI BQ25185DLHR (U12, WSON-10-DLH, 296-BQ25185DLHRCT-ND) LiPo charger and VSYS power-path on a dedicated schematic sheet, fixed U3.4 (NC) floating and fed U3 from VSYS, and moved U7.VDD to VBAT.
