# 🔴 `[BUG-SPECKLED-LEAFHOPPER-789]` PCBWay SMT EQ (T-E68W908185A): U1 (MCXN947VDFT) VFBGA-184 footprint missing row U, wrong ball map, and 11x11mm body

- **UUID**: `4ed116b9-b10b-4389-a708-f2d6f03cfe84`
- **ID**: `BUG-SPECKLED-LEAFHOPPER-789`
- **Status**: `OPEN`
- **Severity**: `CRITICAL`
- **Category**: `PCB`
- **Component**: `carrier_board`

#### Description

Row 28 of EQ of T-E68W908185A.xlsx: consigned MCXN947VDFT solder balls do not match PCB pads. provider/footprints/ic.py VFBGA-184 defines only 16 rows (A-T, missing row U) x 17 cols with an 11x11mm body, whereas NXP_MCXN947_datasheet.pdf specifies 9x9x0.86mm, 0.50mm pitch, 17 rows (A-U skipping I,O,Q,S) x 17 cols (e.g. P0_0=A17, VDD_BAT=T17, P5_0=U16, P5_1=U17). BUG-AGILE-FLEA-161 only shrank pad diameter from 0.28mm to 0.25mm without fixing the ball map or body size. Also silkscreen overlaps pads.

#### Attached Commits

- `e371e464`

#### Review Tasks & Functional Checklist

- [ ] <!-- task:12265bb3 --> Inspect VFBGA-184 184-ball 9x9x0.86 mm Y-down footprint in Scope | `python tools/scope.py footprints/VFBGA-184`
- [ ] <!-- task:ae2ff4e8 --> Verify KiCad 10 DRC reports 0 violations and 0 unconnected items | `/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli pcb drc --severity-all build/board/carrier_board/carrier_board.kicad_pcb`
