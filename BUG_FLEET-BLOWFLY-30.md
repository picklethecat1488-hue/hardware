# 🟢 `[BUG-FLEET-BLOWFLY-30]` Rev 4 Audit: Replace miswired U10 (TLV62568DBVR) buck with TPS22918DBVR (SOT-23-6) load switch

- **UUID**: `bc347a06-c5f6-42a6-bf9e-3a3a222b017f`
- **ID**: `BUG-FLEET-BLOWFLY-30`
- **Status**: `RESOLVED`
- **Severity**: `CRITICAL`
- **Category**: `PCB`
- **Component**: `carrier_board`
- **Resolved**: `2026-12-25 05:15:53 UTC`

#### Description

U10 (TLV62568DBVR buck) is wired as a load switch (PERIPH_EN->SW, VIN floating, no inductor/FB/caps). Replace with TI TPS22918DBVR (SOT-23-6, 1=VOUT, 2=QOD, 3=CT, 4=ON, 5=GND, 6=VIN) with 1uF input/output bypass caps.

#### Attached Commits

- `740fd307`

#### Review Tasks & Functional Checklist

- [ ] <!-- task:a52c8622 --> Inspect Peripheral Power Regulation sheet in schematic PDF | `open build/schematics/carrier_board/carrier_board_schematic.pdf`
- [ ] <!-- task:ced094ba --> Inspect U10 SOT-23-6 placement on carrier_board in scope | `python tools/scope.py projects/carrier_board`

#### Resolution Notes

Replaced miswired U10 (TLV62568DBVR) buck regulator with TI TPS22918DBVR (SOT-23-6, 296-46278-1-ND) true load switch: pin 6=VIN (3V3), pin 5=GND, pin 4=ON (PERIPH_EN), pin 3=CT (NC), pins 1/2=VOUT/QOD (PERIPH_3V3).
