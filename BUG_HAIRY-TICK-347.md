# 🟢 `[BUG-HAIRY-TICK-347]` Rev 4 Audit: Migrate EOL U11 (NINA-B312-02B) to active pin-compatible NINA-B416-01B with decoupling and RSVD cleanup

- **UUID**: `9f9a2469-a64b-4d9b-bd44-879ed3d72bba`
- **ID**: `BUG-HAIRY-TICK-347`
- **Status**: `RESOLVED`
- **Severity**: `HIGH`
- **Category**: `PCB`
- **Component**: `carrier_board`
- **Resolved**: `2026-12-25 05:17:48 UTC`

#### Description

NINA-B312-02B-00 is End of Life (LTB 2026-09-01, last ship 2026-12-01) and uses metal PIFA rather than PCB trace antenna. Migrate to active u-blox NINA-B416-01B (u-connectXpress, nested pin-compatible, PCB trace antenna), add local 3V3 decoupling caps, and remove unused RSVD pin 11/15 routing stubs through ble_antenna_keepout.

#### Attached Commits

- `740fd307`

#### Review Tasks & Functional Checklist

- [ ] <!-- task:af1c04a3 --> Review High-Speed BTLE UART sheet in schematic PDF | `open build/schematics/carrier_board/carrier_board_schematic.pdf`
- [ ] <!-- task:ff12b7ad --> Verify U11 keepout and pads in carrier_board scope view | `python tools/scope.py projects/carrier_board`

#### Resolution Notes

Migrated EOL U11 (NINA-B312-02B) to active pin-compatible u-blox NINA-B416-01B (DigiKey 672-NINA-B416-01BCT-ND, 758 in stock), added C25/C26 decoupling, removed RSVD_11/RSVD_15 (BLE_SWDCLK/BLE_SWDIO) stubs, and bridged U11.3V3 to U11.VCC.
