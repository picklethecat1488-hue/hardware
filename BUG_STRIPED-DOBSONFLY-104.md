# 🟢 `[BUG-STRIPED-DOBSONFLY-104]` Rev 4 Audit: Add missing pull-ups, IC decoupling caps, antenna keepout cutout, U8.EP via fix, cap/XTAL/SWD/LED tweaks

- **UUID**: `4f65b8f0-8c08-45cb-b56d-42e159f4006b`
- **ID**: `BUG-STRIPED-DOBSONFLY-104`
- **Status**: `RESOLVED`
- **Severity**: `HIGH`
- **Category**: `PCB`
- **Component**: `carrier_board`
- **Resolved**: `2026-12-25 05:19:04 UTC`

#### Description

Add pull-ups on I2C0, I2C2, FUEL_ALRT, CAP_INT; place local decoupling caps at U1/U2/U4/U6/U7/U8/U9/U10/U11/J3; enforce ble_antenna_keepout cutout across In1.Cu..In4.Cu, traces, and vias; move open via off U8.EP center (15.0,4.0); upgrade C12/C14 to 4.7uF and C1 to >=10uF (IQS7222); adjust C9/C10 to 10pF for CL=8pF crystal; fix J5 ARM Cortex SWD pins 7/8/10 (KEY/NC/nRESET); mitigate D2 VBAT continuous drain and redundant D7.

#### Attached Commits

- `740fd307`

#### Review Tasks & Functional Checklist

- [ ] <!-- task:0011ca6d --> Inspect carrier_board inner-layer antenna keepout in KiCad PCB | `open build/board/carrier_board/carrier_board.kicad_pcb`
- [ ] <!-- task:8d8fab64 --> Confirm 0 DRC errors and 0 unconnected pads in KiCad 10 | `kicad-cli pcb drc build/board/carrier_board/carrier_board.kicad_pcb`

#### Resolution Notes

Added pull-ups (R21-R25), IC decoupling (C21-C37), U-notched ble_antenna_keepout across In1.Cu..In4.Cu (zero vias, only 0.975mm F.Cu north escape stubs for U11.GND_12/14), excluded open vias from U8.EP, updated C12/C14=4.7uF, C1=10uF, C9/C10=10pF, and moved B.Cu caps outside U1 VIPPO zone and C8/C34 off TP12/TP13.
