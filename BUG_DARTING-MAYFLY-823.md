# 🔴 `[BUG-DARTING-MAYFLY-823]` Scope PCB view and CAD assembler render PROXIMITY_SENSOR loop as solid box overlapping buttons

- **UUID**: `d5882bbe-d458-44f5-a588-2ec47b40c07a`
- **ID**: `BUG-DARTING-MAYFLY-823`
- **Status**: `OPEN`
- **Severity**: `HIGH`
- **Category**: `UI`
- **Component**: `provider/scope/pipeline.py, provider/pcb/cad_assembler.py`

#### Description

In Scope PCB mode (carrier_board/flex_tail), pipeline.py and cad_assembler.py emit CapacitiveElectrodeModel shapes as solid bounding-box rectangles instead of expanding CapacitiveSensingGenerator. PROXIMITY_SENSOR (13.9x41.8mm hollow U-loop) buries SLIDER_SEGMENT_1..5 and ACTION_BUTTON visually, B.Cu cross-hatch ground pour is omitted, and pipeline.py reads non-existent cap.net leaving net='' on all 7 sensor pads.
