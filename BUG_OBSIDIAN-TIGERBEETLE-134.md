# 🟢 `[BUG-OBSIDIAN-TIGERBEETLE-134]` Rev 4 Audit: Fix cat_fountain/pcb.py wiring defects (cm_jumper 5V rail, GND_L, S1/S2, swd_adapter, MAX17048 VIN)

- **UUID**: `73da1e95-d6c9-47ce-8443-071a94a42733`
- **ID**: `BUG-OBSIDIAN-TIGERBEETLE-134`
- **Status**: `RESOLVED`
- **Severity**: `MEDIUM`
- **Category**: `PCB`
- **Component**: `cat_fountain`
- **Resolved**: `2026-12-25 05:20:21 UTC`

#### Description

cm_jumper shorts INA219.VCC to VIN+ (charger SYS up to 4.2-5V alongside 3.3V I2C); pico.GND_L, charger S1/S2, and swd_adapter are unconnected; MAX17048.VIN is tied to 3.3V instead of VBAT.

#### Attached Commits

- `740fd307`

#### Review Tasks & Functional Checklist

- [ ] <!-- task:a46b5328 --> Inspect cat_fountain PCB wiring in scope | `python tools/scope.py projects/cat_fountain`
- [ ] <!-- task:81ccd28c --> Check cat_fountain schematic outputs | `python tools/build.py cat_fountain`

#### Resolution Notes

Fixed projects/cat_fountain/pcb.py wiring defects: moved current_monitor.VCC to vcc_logic, removed cm_jumper, connected pico.GND_L and swd_adapter.GND to gnd, and moved fuel_gauge.VIN to vcc_bat.
