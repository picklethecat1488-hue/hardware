# 🔴 `[BUG-FLEET-BLOWFLY-30]` Rev 4 Audit: Replace miswired U10 (TLV62568DBVR) buck with TPS22918DBVR (SOT-23-6) load switch

- **UUID**: `bc347a06-c5f6-42a6-bf9e-3a3a222b017f`
- **ID**: `BUG-FLEET-BLOWFLY-30`
- **Status**: `OPEN`
- **Severity**: `CRITICAL`
- **Category**: `PCB`
- **Component**: `carrier_board`

#### Description

U10 (TLV62568DBVR buck) is wired as a load switch (PERIPH_EN->SW, VIN floating, no inductor/FB/caps). Replace with TI TPS22918DBVR (SOT-23-6, 1=VOUT, 2=QOD, 3=CT, 4=ON, 5=GND, 6=VIN) with 1uF input/output bypass caps.
