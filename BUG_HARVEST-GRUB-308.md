# 🟢 `[BUG-HARVEST-GRUB-308]` Rev 4 Audit: Replace piezo U5 (CPT-1207-5LTH-T) with 8-ohm dynamic speaker (CDS-13138-SMT-TR) and isolate D5 from AUDIO_EN

- **UUID**: `17f69d7a-ee6a-4164-a750-69cf2b6ffd9c`
- **ID**: `BUG-HARVEST-GRUB-308`
- **Status**: `RESOLVED`
- **Severity**: `CRITICAL`
- **Category**: `PCB`
- **Component**: `carrier_board`
- **Resolved**: `2026-12-25 05:17:10 UTC`

#### Description

MAX98357AETE+ (filterless Class-D PWM amp) drives capacitive piezo transducer CPT-1207-5LTH-T directly, risking OCP/overheating/EMI. Replace U5 with Same Sky CDS-13138-SMT-TR (13x13x4mm, 8-ohm, 700mW rated, 1W max SMT dynamic speaker) and disconnect D5 LED+R10 from tri-level U4.SD_MODE (AUDIO_EN) so SD_MODE thresholds are undisturbed.

#### Attached Commits

- `740fd307`

#### Review Tasks & Functional Checklist

- [ ] <!-- task:dd18bc8a --> Inspect SPK-CDS-13138-SMT footprint in scope | `python tools/scope.py footprints/SPK-CDS-13138-SMT`
- [ ] <!-- task:e5b2a87d --> Review Audio Subsystem sheet in schematic PDF | `open build/schematics/carrier_board/carrier_board_schematic.pdf`

#### Resolution Notes

Replaced piezo U5 (CPT-1207-5LTH-T) with Same Sky CDS-13138-SMT-TR 8-ohm dynamic speaker (SPK-CDS-13138-SMT, 13x13x4mm, 102-CDS-13138-SMT-TRCT-ND) and isolated AUDIO_EN from LED D5. Pre-stencil note: verify exact pad span against Same Sky mechanical PDF before stencil release.
