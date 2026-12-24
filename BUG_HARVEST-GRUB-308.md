# 🔴 `[BUG-HARVEST-GRUB-308]` Rev 4 Audit: Replace piezo U5 (CPT-1207-5LTH-T) with 8-ohm dynamic speaker (CDS-13138-SMT-TR) and isolate D5 from AUDIO_EN

- **UUID**: `17f69d7a-ee6a-4164-a750-69cf2b6ffd9c`
- **ID**: `BUG-HARVEST-GRUB-308`
- **Status**: `OPEN`
- **Severity**: `CRITICAL`
- **Category**: `PCB`
- **Component**: `carrier_board`

#### Description

MAX98357AETE+ (filterless Class-D PWM amp) drives capacitive piezo transducer CPT-1207-5LTH-T directly, risking OCP/overheating/EMI. Replace U5 with Same Sky CDS-13138-SMT-TR (13x13x4mm, 8-ohm, 700mW rated, 1W max SMT dynamic speaker) and disconnect D5 LED+R10 from tri-level U4.SD_MODE (AUDIO_EN) so SD_MODE thresholds are undisturbed.
