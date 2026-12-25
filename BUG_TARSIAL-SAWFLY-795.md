# 🟢 `[BUG-TARSIAL-SAWFLY-795]` Rev 4 Audit: U1 (MCXN947VDFT) missing 24+ power/GND balls, inverted BOOT0/ISPMODE_N, P2_2/FC2 mux conflicts, uncrossed BLE UART

- **UUID**: `bcb9f3ab-4721-421e-ba31-f01d511fc4ac`
- **ID**: `BUG-TARSIAL-SAWFLY-795`
- **Status**: `RESOLVED`
- **Severity**: `CRITICAL`
- **Category**: `PCB`
- **Component**: `carrier_board`
- **Resolved**: `2026-12-25 05:16:31 UTC`

#### Description

Only H8(VDD) and J8(VSS) are connected on U1 (missing VDD, VDD_CORE, VDD_P2/P3/P4, VDD_LDO_*, VDD_SYS, VDD_DCDC/LX/VSS_DCDC, VDD_ANA, VDD_BAT, VDD_USB, VREFH/L, 17 VSS, 3 VSS_P4). BOOT0 (P0_6/C14 ISPMODE_N) is active-LOW but R6 pulls it DOWN to GND (plus JP2+JP3 shorts 3V3 to GND). P2_2 (H3) lacks SAI0_TXD0/PDM0_DATA; BLE (P4_0..3) and SPI0 (P4_12/13/16/17) collide on LP_FLEXCOMM2; BLE UART lines are uncrossed (RX-RX, TX-TX, RTS-RTS, CTS-CTS).

#### Attached Commits

- `740fd307`

#### Review Tasks & Functional Checklist

- [ ] <!-- task:4855c776 --> Inspect MCU Power & Pinout sheets in schematic PDF | `open build/schematics/carrier_board/carrier_board_schematic.pdf`
- [ ] <!-- task:fcf08623 --> Verify 0 DRC violations on carrier_board in KiCad 10 | `kicad-cli pcb drc build/board/carrier_board/carrier_board.kicad_pcb`

#### Resolution Notes

Connected all U1 (MCXN947VDFT) power/GND/regulator balls on a dedicated MCU Power sheet, inverted BOOT0/ISPMODE_N handling with R20/JP3, moved SPI0 to LP_FLEXCOMM8 (P3_14..17), crossed BLE UART on FC2, and fixed J5 SWD. False-positive correction: P2_2 (H3) IS valid ALT10 - SAI0_TXD0 across a page break in mcxn947.txt L7353-7395.
