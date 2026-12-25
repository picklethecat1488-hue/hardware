# 🟢 `[BUG-FLITTING-SPIDER-987]` PCBWay SMT EQ (T-E68W908185A): U6 (LP5009PWR) uses 16-pin TSSOP-16 instead of 24-pin TSSOP-24 (PW0024A)

- **UUID**: `3afff980-4158-4a03-bfe3-c2c029caeaea`
- **ID**: `BUG-FLITTING-SPIDER-987`
- **Status**: `CLOSED`
- **Severity**: `CRITICAL`
- **Category**: `PCB`
- **Component**: `carrier_board`
- **Resolved**: `2026-12-25 04:01:26 UTC`
- **Accepted**: `2026-12-25 04:01:48 UTC`

#### Description

Row 33 of EQ of T-E68W908185A.xlsx: LP5009PWR is a 24-pin TSSOP (PW0024A, 7.80x4.40mm, 0.65mm pitch) per TI_LP5009_led_driver.pdf, whereas carrier_board assigns U6 to TSSOP-16 (16 pads, 5.0x4.4mm) and wires pins 1..16 assuming a 16-pin package.

#### Attached Commits

- `e371e464`

#### Review Tasks & Functional Checklist

- [ ] <!-- task:72192c7c --> Inspect TSSOP-24 (PW0024A) footprint in Scope and confirm C20/R13/R7..R12 in BOM | `python tools/scope.py footprints/TSSOP-24`
- [ ] <!-- task:1cc13b73 --> Verify KiCad 10 DRC reports 0 violations and 0 unconnected items | `/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli pcb drc --severity-all build/board/carrier_board/carrier_board.kicad_pcb`

#### Resolution Notes

Added declarative TSSOP-24 (TI PW0024A, 4.4x7.8x1.2 mm) footprint and registered in manifest.yaml. Switched U6 (LP5009PWR) from TSSOP-16 to TSSOP-24 with full datasheet pinout (1,2,3,6,18=GND, 4,8=3V3, 5=I2C0_SDA, 7=I2C0_SCL, 9=LP5009_IREF, 10=LP5009_VCAP, 12=LED_R, 13=LED_G, 14=LED_B), added C20 (1uF VCAP) and R13 (10k IREF) placed after r_leds_periph to preserve R7..R12 refdes, rerouted, and verified 0 Python/KiCad 10 DRC violations.
