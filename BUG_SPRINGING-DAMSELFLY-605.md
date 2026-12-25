# 🟢 `[BUG-SPRINGING-DAMSELFLY-605]` Rev 4 Audit: Fix J2/J4 bottom-contact flex-tail contact-side X-mirroring, add 0.10mm PI stiffener note, clean legacy MIPI pin names

- **UUID**: `5ccffe19-c185-46d2-b0f9-b4b8db7b2527`
- **ID**: `BUG-SPRINGING-DAMSELFLY-605`
- **Status**: `RESOLVED`
- **Severity**: `CRITICAL`
- **Category**: `PCB`
- **Component**: `flex_tail`
- **Resolved**: `2026-12-25 05:18:26 UTC`

#### Description

J2 (FH12-30S-0.5SH(55)) is bottom-contact on carrier_board F.Cu, while flex_tail J4 also places pads on F.Cu with pin 1 at x=-7.25; inserting copper-down flips X and misaligns pin 1 onto pin 30 (NC16). Move J4 contact fingers to B.Cu (with F.SilkS facing up), add 0.10mm PI stiffener spec (0.30mm total mating thickness), add pin numbers on J4 schematic symbol, and rename/clean legacy MIPI pin names and duplicate TOC title.

#### Attached Commits

- `740fd307`

#### Review Tasks & Functional Checklist

- [ ] <!-- task:5f4326e7 --> Inspect flex_tail geometry and Pin 1 marker in scope | `python tools/scope.py projects/carrier_board`
- [ ] <!-- task:5429f04c --> Run KiCad 10 DRC on flex_tail PCB | `kicad-cli pcb drc build/board/carrier_board/flex_tail.kicad_pcb`

#### Resolution Notes

Updated J4 to FPC-30P-0.5MM-TAB with X-mirrored contact traces and Pin 1 silkscreen marker, added mirror_x support for all 6 interdigital capacitive sensors, added 0.10mm PI stiffener note (0.30mm total mating thickness) on Dwgs.User, and inset CAP_RX3 (chamfer shifted to (-7.65,-19.2)->(-6.95,-18.2)) and PROXIMITY_SENSOR (area_mm=(13.9, 41.8)) to clear both 0.27mm trace spacing and 0.30mm edge clearance.
