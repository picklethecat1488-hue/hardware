# 🔴 `[BUG-STRIPED-DOBSONFLY-104]` Rev 4 Audit: Add missing pull-ups, IC decoupling caps, antenna keepout cutout, U8.EP via fix, cap/XTAL/SWD/LED tweaks

- **UUID**: `4f65b8f0-8c08-45cb-b56d-42e159f4006b`
- **ID**: `BUG-STRIPED-DOBSONFLY-104`
- **Status**: `OPEN`
- **Severity**: `HIGH`
- **Category**: `PCB`
- **Component**: `carrier_board`

#### Description

Add pull-ups on I2C0, I2C2, FUEL_ALRT, CAP_INT; place local decoupling caps at U1/U2/U4/U6/U7/U8/U9/U10/U11/J3; enforce ble_antenna_keepout cutout across In1.Cu..In4.Cu, traces, and vias; move open via off U8.EP center (15.0,4.0); upgrade C12/C14 to 4.7uF and C1 to >=10uF (IQS7222); adjust C9/C10 to 10pF for CL=8pF crystal; fix J5 ARM Cortex SWD pins 7/8/10 (KEY/NC/nRESET); mitigate D2 VBAT continuous drain and redundant D7.
