# 🔴 `[BUG-SPRINGING-DAMSELFLY-605]` Rev 4 Audit: Fix J2/J4 bottom-contact flex-tail contact-side X-mirroring, add 0.10mm PI stiffener note, clean legacy MIPI pin names

- **UUID**: `5ccffe19-c185-46d2-b0f9-b4b8db7b2527`
- **ID**: `BUG-SPRINGING-DAMSELFLY-605`
- **Status**: `OPEN`
- **Severity**: `CRITICAL`
- **Category**: `PCB`
- **Component**: `flex_tail`

#### Description

J2 (FH12-30S-0.5SH(55)) is bottom-contact on carrier_board F.Cu, while flex_tail J4 also places pads on F.Cu with pin 1 at x=-7.25; inserting copper-down flips X and misaligns pin 1 onto pin 30 (NC16). Move J4 contact fingers to B.Cu (with F.SilkS facing up), add 0.10mm PI stiffener spec (0.30mm total mating thickness), add pin numbers on J4 schematic symbol, and rename/clean legacy MIPI pin names and duplicate TOC title.
