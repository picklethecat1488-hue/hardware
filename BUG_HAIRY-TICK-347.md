# 🔴 `[BUG-HAIRY-TICK-347]` Rev 4 Audit: Migrate EOL U11 (NINA-B312-02B) to active pin-compatible NINA-B416-01B with decoupling and RSVD cleanup

- **UUID**: `9f9a2469-a64b-4d9b-bd44-879ed3d72bba`
- **ID**: `BUG-HAIRY-TICK-347`
- **Status**: `OPEN`
- **Severity**: `HIGH`
- **Category**: `PCB`
- **Component**: `carrier_board`

#### Description

NINA-B312-02B-00 is End of Life (LTB 2026-09-01, last ship 2026-12-01) and uses metal PIFA rather than PCB trace antenna. Migrate to active u-blox NINA-B416-01B (u-connectXpress, nested pin-compatible, PCB trace antenna), add local 3V3 decoupling caps, and remove unused RSVD pin 11/15 routing stubs through ble_antenna_keepout.
