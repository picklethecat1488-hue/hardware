# 🔴 `[BUG-PROBOSCID-MOTH-729]` PCBWay SMT EQ (T-E68W908185A): J13 (S2B-PH-K-S) right-angle housing blocks C8 pad

- **UUID**: `a04deddb-f0cf-4387-b67d-3a9810db8670`
- **ID**: `BUG-PROBOSCID-MOTH-729`
- **Status**: `OPEN`
- **Severity**: `HIGH`
- **Category**: `PCB`
- **Component**: `carrier_board`

#### Description

Row 19 of EQ of T-E68W908185A.xlsx: J13 at (-23.0, 16.0) uses side-entry JST S2B-PH-K-S (7.6mm deep, 5.9mm wide), which physically covers C8 at (-23.0, 21.0) (pads start at y=20.6) and crowds C13 at (-20.0, 14.0). Do not float J13; switch to top-entry B2B-PH-K-S (4.5mm deep) and/or relocate C8 for full courtyard clearance. Also clean up silkscreen overlap.

#### Attached Commits

- `65f40f4a`

#### Review Tasks & Functional Checklist

- [ ] <!-- task:19b69190 --> Verify J13 uses top-entry B2B-PH-K-S (455-1704-ND) and clears C8 pad in Scope | `python tools/scope.py carrier_board/carrier_board`
