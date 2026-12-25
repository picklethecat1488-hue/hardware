# 🟢 `[BUG-ANTENNAL-SPIDER-632]` Rev 4 Audit: U9 (FT232RNQ-REEL) uses 28-pin SSOP FT232RL pinout and non-existent CBUS5/6/7

- **UUID**: `2afe6beb-5095-4f43-b66c-978d124b8221`
- **ID**: `BUG-ANTENNAL-SPIDER-632`
- **Status**: `RESOLVED`
- **Severity**: `CRITICAL`
- **Category**: `PCB`
- **Component**: `carrier_board`
- **Resolved**: `2026-12-25 05:14:36 UTC`

#### Description

U9 wires VBUS(5V) to pin 20 (GND), 3V3 to pin 4 (GND) and pin 19 (VCC), USB_DP/DM to pins 15/16 (USBDM/3V3OUT), FTDI_3V3 shorts pin 17 (GND) to 24 (AGND), OSCI shorts 27 to 28, RESET# (18) tied to GND, CBUS3(14)=USBDP, CBUS5(30)=TXD, CBUS6(31)=DTR#, CBUS7(32)=RTS#. Rewire to true QFN-32 FT232RNQ pinout, remove CBUS5/6/7, add decoupling caps on VCC/VCCIO/3V3OUT, verify UART0 crossover.

#### Attached Commits

- `740fd307`

#### Review Tasks & Functional Checklist

- [ ] <!-- task:6c2b1798 --> Review U9 USB-UART sheet in carrier_board schematic PDF | `open build/schematics/carrier_board/carrier_board_schematic.pdf`
- [ ] <!-- task:b189c9d3 --> Verify U9 QFN-32 footprint in scope | `python tools/scope.py footprints/QFN-32`

#### Resolution Notes

Updated U9 (FT232RNQ-REEL) to authentic QFN-32 pinout and removed non-existent CBUS5/CBUS6/CBUS7 references across schematic and routing.
