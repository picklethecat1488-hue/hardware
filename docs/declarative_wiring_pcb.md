# Declarative Wiring & PCB Engine

Guidelines for schematic capture, routing engines, DRC checks, headless KiCad toolchains, and firmware co-design.

## 1. Declarative Pipeline & Toolchain
<!-- bot-review: id=PCB.DECLARATIVE_PIPELINE -->
* **Pipeline Architecture**: The PCB engine follows a strict declarative pipeline:
  `pcb_materials.yaml imports -> manifest.yaml -> .kicad_pcb / .kicad_sch targets -> kicad_cli -> board and schematic files`.
* **Headless CAM Generation**: Manufacturing board files (RS-274X Gerbers, Excellon NC drills, Gerber job files) must be generated strictly via headless `kicad-cli` (`KiCadCLI`), not custom DIY string formatting.
* **Pre-Computed Route Persistence**: PCB viewing workflows (`tools/scope.py`) and standard artifact generation MUST consume pre-computed, persisted routing artifacts (`carrier_board_routing.py`, `flex_tail.py`) rather than invoking the A* auto-router on the fly. Auto-routing is an explicit orchestration action performed via `python tools/config.py '<target>'` which emits strongly-typed Python modules generated from Jinja2 templates (`pcb_routing.py.j2`) using `BuildTraces`, `BuildLine`, `Polyline`, `Line`, `make_trace`, `BuildVias`, and `Via`.

## 2. Component Scoping & Canonical Reference Designators
<!-- bot-review: id=PCB.CANONICAL_REFDES -->
* **Subassembly Footprint Scoping**: Multi-board and rigid-flex assemblies must scope footprints, passives, and connectors explicitly to target subassemblies (via `shape_ref: carrier_board` or `shape_ref: flex_tail`). Never duplicate components across subassemblies or rely on hardcoded component names for footprint queries.
* **Canonical Reference Designators**: All components across PCB designs, schematics, netlists, manifests, and BOMs MUST adhere to standard canonical reference designators using single-letter type prefixes followed by sequential digits:
  - `Rn`: Resistors (`R1`, `R2`, `R3`, ...)
  - `Cn`: Capacitors (`C1`, `C2`, `C3`, ...)
  - `Dn`: Diodes (`D1`, `D2`, ...)
  - `Qn`: Transistors and FETs (`Q1`, `Q2`, ...)
  - `Yn`: Crystals and resonators (`Y1`, `Y2`, ...)
  - `Jn`: Connectors, receptacles, and headers (`J1`, `J2`, `J3`, `J4`, ...)
  - `Un`: Integrated circuits (ICs) and transducers (`U1`, `U2`, `U3`, `U4`, `U5`, ...)
  - `TPn`: Test points (`TP1`, `TP2`, `TP3`, `TP4`, ...)
  Never use ad-hoc descriptive names (such as `J_USB`, `J_FLEX`, `SPK1`, `C_IN`, `C_AMP`, `R_CC1`, `R_BOOT`, `TP_GND`, `TP_SDA`) in production footprints, netlists, or schematic sheet models.

## 3. Strongly-Typed Context Manager Variable Referencing & Component Placement
<!-- bot-review: id=PCB.CONTEXT_VARIABLE_REFERENCING -->
* **Mandatory Variable Binding for Components & Pins**: When connecting nets in `BuildWiring`, declaring schematic sheets in `SchematicConfig`, or binding test steps in `BuildAssemblyTests`, ALWAYS reference components and pins through the variable handles returned by `Component`:
  - **Pins**: Prefer `comp.pin("PIN_NAME")`, `comp["PIN_NAME"]`, or `comp.named_pin.<name>` (which resolve to a strongly-typed `PinRef`) instead of tuple string literals like `("U1", "1")`.
  - **Components**: Prefer `comp.name` or passing `comp` directly where supported instead of hardcoded strings like `"U1"`.
  - **Nets**: Prefer referencing declared `Net` instances or `net.name` instead of raw string literals across routing, test steps, and multi-sheet schematic interfaces.
* **Batch Component Placement Chaining via `with Locations`**: When placing multiple identical components (such as decoupling capacitors, LED indicator banks, I2C pull-ups, or termination resistors), ALWAYS wrap the placement in a `with Locations([...]):` block rather than declaring individual `Component(..., position=...)` calls. `Component` evaluates ambient locations, creates each instance sequentially, and applies continuous auto-numbering (e.g. `R7` through `R12`). The returned `Component` list can then be unpacked or indexed for wiring connections.
* **Declarative Schematic Binding on Component**: Instead of declaring hardcoded component designators on `SchematicSheet`, declare component sheet membership and pin breakout overrides directly on the `Component` instantiation:
  - Single sheet: `Component(..., sheet="Power", pin_sides=PinSideDef(left=["VIN"], right=["VOUT"]))`
  - Multi-sheet breakout: `Component(..., schematic_sheets={"Power": PinSideDef(left=["VIN"]), "Control": PinSideDef(right=["EN"])})`
* **Silkscreen Designator Visibility**: Use `show_designator=False` on `Component` to omit reference designators from silkscreen. Setting `show_designator=False` automatically synchronizes `omit_silkscreen=True`.
* **Explicit Model Instantiation over Dictionary Unpacking**: In declarative schematic, test, and wiring models (`SchematicSheet`, `TestStep`, `AssemblyTestStepModel`, `PCBDesignRulesModel`), ALWAYS instantiate models using explicit named parameters (e.g. `SchematicSheet(title="Power", description="...")`) rather than passing or unpacking argument dictionaries (`**sheet_dict`).
* **Transparent Symbol Table Synthesis**: Symbol table entries are synthesized automatically inside `Wiring.from_models` from footprint metadata and layout context. Never manually manipulate symbol tables in user project code.

## 4. Single-Source PCB Subsystem Accessors & BuildPcb Sub-Context Managers
<!-- bot-review: id=PCB.SINGLE_SOURCE_ACCESSORS -->
* **Single-Source Cached Properties**: PCB subsystem configuration and metadata must be defined on the provider or PCB listing class via single `@cached_property` or `@property` methods:
  - `@cached_property def sheets(self) -> SchematicConfig:`
  - `@cached_property def tests(self) -> AssemblyTestModel:`
  - `@cached_property def design_rules(self) -> PCBDesignRulesModel:`
  - `@cached_property def net_classes(self) -> NetClassModel:`
  - `@cached_property def flex_zones(self) -> List[FlexZoneModel]:`
  - `@cached_property def obstacles(self) -> List[PCBObstacleModel]:`
  - `@cached_property def capacitive_sensors(self) -> List[CapacitiveElectrodeModel]:`
* **Consolidated Sub-Context Managers in `BuildPcb`**: Inside the root `BuildPcb` / `BuildFlexPCB` context manager, incorporate subsystem metadata via dedicated sub-context managers reading properties directly:
  ```python
  with BuildPcb(name="carrier_board", board_type=BoardType.RIGID) as pcb:
      with BuildWiring() as bw:
          bw.add(self.wiring)
      with BuildSchematic() as bs:
          bs.add(self.sheets)
      with BuildAssemblyTests() as bat:
          bat.add(self.tests)
      with BuildDesignRules() as bdr:
          bdr.add(self.design_rules)
      with BuildNetClasses() as bnc:
          bnc.add(self.net_classes)
  ```
* **Declarative Trace Routing with `BuildTraces` & `BuildLine`**: Instead of manually building raw dictionary arrays or calling low-level segment models, define copper traces declaratively using build123d line primitives:
  ```python
  with BuildTraces(default_layer="F.Cu", default_width_mm=0.15) as bt:
      with BuildLine():
          Polyline((1.0, -22.75), (1.0, -24.2), (-7.5, -24.2))
          Line((-7.5, -24.2), (-7.5, -19.5))
          make_trace("CAP_TX2")
  ```
* **Templatized Python Routing Code Generation**: PCB auto-routing outputs must be serialized to strongly-typed Python modules (`carrier_board_routing.py`) generated from Jinja2 templates (`provider/templates/pcb_routing.py.j2`) rather than raw YAML dictionary dumps. The generator groups traces by `(net, layer, width_mm)` and chains corner-turn directional changes into `Polyline(...)` while preserving collinear segments as distinct `Line(...)` primitives to guarantee OpenCASCADE edge preservation, 0 DRC violations, and exact Gerber invariance.

## 5. Declarative Component Footprints & 3D Visual Inspection
<!-- bot-review: id=PCB.DECLARATIVE_FOOTPRINTS -->
* **build123d Primitives for Footprints**: Standard SMD, Through-Hole, and IC component footprints are implemented declaratively using build123d primitives under `provider/footprints/` (`smd.py`, `thru_hole.py`, `ic.py`) using `BuildFootprint`, `Pad`, `PadShape`, `PadType`, and the `@footprint` registration decorator. Legacy footprint YAML files (`projects/footprints/*.yaml`) and test step YAML files (`pcb_test_steps.yaml`) are completely removed; footprints resolve directly from the Python registry via `get_shared_footprints()`.
* **Integrated 3D Body & 2D Copper Pads**: `BuildFootprint` subclasses `BuildPart`, allowing 3D package geometries (`Box`, `Cylinder`) to be ambiently constructed inside the footprint definition alongside 2D copper pads (`Pad`) evaluated across ambient `Locations([...])` blocks.
* **Provider Discoverability & 3D Inspection**: Footprints are exposed via `FootprintProvider` in `provider/footprints/provider.py` (decorated with `@discover_provider`), registering all standard footprints into `provider/footprints/manifest.yaml`. Every footprint can be inspected with bounding dimensions, 3D body solids, and copper pads via the CLI viewer:
  ```bash
  python tools/scope.py footprints/<package_name>
  # Examples:
  python tools/scope.py footprints/0402
  python tools/scope.py footprints/SOIC-8
  python tools/scope.py footprints/USB-C-16P
  ```
* **Importing & Managing Offline Vendored Footprints (`tools/scope.py footprints`)**: Vendor KiCad standard-library footprints and Ultra Librarian exports directly into `provider/footprints/vendor/` with SHA-256 provenance recorded in `provider/footprints/manifest.yaml`:
  ```bash
  # Import a KiCad stdlib footprint from the local KiCad installation
  python tools/scope.py footprints import TP_KEYSTONE_5000 \
    --kicad TestPoint.pretty/TestPoint_Keystone_5000-5004_Miniature.kicad_mod \
    --datasheet-ref "Keystone 5000-5004 / KiCad TestPoint.pretty"

  # Override KiCad library root/version, record mirror transforms, or emit Python factory boilerplate
  python tools/scope.py footprints import FPC-30P-0.5MM-TAB \
    --kicad Connector_FFC-FPC.pretty/Hirose_FH12-30S-0.5SH_1x30-1MP_P0.50mm_Horizontal.kicad_mod \
    --kicad-root /path/to/kicad/footprints \
    --kicad-version 10.0.6 \
    --mirror-x \
    --emit-python

  # Import a local Ultra Librarian .kicad_mod (with optional .kicad_sym)
  python tools/scope.py footprints import QFN-16-TI-XYZ \
    --mod path/to/export.kicad_mod \
    --sym path/to/export.kicad_sym \
    --mpn TPS63070RNMR \
    --datasheet-ref "TI SLVSB00"

  # List registered footprints (default --source ultra_librarian)
  python tools/scope.py footprints list --source all
  python tools/scope.py footprints list --source kicad_stdlib --json

  # Verify offline presence, SHA-256 integrity, and .kicad_mod parsing
  python tools/scope.py footprints verify
  python tools/scope.py footprints verify --package TP_KEYSTONE_5000

  # Remove an Ultra Librarian vendored package (kicad_stdlib entries are protected)
  python tools/scope.py footprints remove QFN-16-TI-XYZ
  ```
  After importing, register the Python factory in `provider/footprints/smd.py`, `thru_hole.py`, or `ic.py` using `build_footprint_from_kicad_mod(...)` and `@footprint(...)`, then inspect it with `python tools/scope.py footprints/<package_name>`.

## 6. Native 3D PCB CAD Viewing & Multi-Layer Inspection
<!-- bot-review: id=PCB.NATIVE_3D_VIEWING -->
* **Declarative PCB 3D CAD Synthesizer (`PCB3DAssembler`)**: Complete 3D PCB assemblies are synthesized using `PCB3DAssembler` (exported from `provider.pcb`), transforming board outlines, components, copper pads, trace ribbons, and vias into native build123d CAD solids:
  - Substrate solid (`{name}_substrate`): Formed from the board outline extrusion and mounting hole cutouts, styled with soldermask colors (green, matte black, purple, etc.).
  - 3D Component bodies (`{name}_components`): Vectorized batch compound of component package solids positioned and rotated across top/bottom board surfaces.
  - Copper pads (`{name}_pads`): SMD, through-hole, and capacitive sensor copper pads elevated on surface planes with copper finish styling.
  - Copper trace ribbons (`{name}_traces_top`, `{name}_traces_bottom`): Front (`F.Cu`) and back (`B.Cu`) traces synthesized as rotated rectangular planar ribbons using vectorized batch compounding (< 0.3s for > 1,500 traces).
  - Through-hole vias (`{name}_vias`): Annular copper cylinders and drill holes penetrating the substrate stackup.
* **Toggable Layers in Native CAD/PCB Scope Workstation**: `BuildPcb.populate_room(room, prefix)` populates distinct layer items into `Room`. In the interactive CAD/PCB workstation (`tools/scope.py`), each layer renders with an independent tree node and checkbox, enabling engineers to toggle layers on and off independently (e.g. hiding components to inspect inner traces, or isolating top vs bottom routing).
* **Project Integration API**: Projects access the 3D assembler directly via `pcb.populate_room(room, prefix)` and `pcb.to_cad_assembly()`:
  ```python
  def view_carrier_board(self, room: Room, mode: Mode) -> None:
      carrier = self.carrier_board("carrier_board", None, mode)
      if mode == Mode.SIMULATE or getattr(room, "is_simulate", False):
          room.add("carrier_board", carrier.part, color=self.CARRIER_BOARD_COLOR, alpha=1.0)
      else:
          carrier.populate_room(room, prefix="carrier_board")
  ```
* **Physics & URDF Link Invariance**: In physics simulation and URDF compilation (`mode == Mode.SIMULATE` or `room.is_simulate == True`), the view action MUST add a single rigid body link to `Room` with `urdf_label` rather than multiple separate root layers, preserving PyBullet and URDF kinematic tree integrity.

## 7. PCB Routing & DRC Invariants
<!-- bot-review: id=PCB.ROUTING_DRC_INVARIANTS -->
* **Planar Flex Routing**: Flexible PCB tails and ribbons must maintain planar single-layer routing without trace crossovers, ensure non-overlapping capacitive electrode traces with generous keepouts ($\ge 1.5$ mm clearance to flex outline edges), and provide silkscreen channel callouts directly on the substrate.
* **Auto-Router Grid & Clearance Parity**: The PCB A* auto-router and DRC clearance definitions must maintain mathematical parity: trace widths and obstacle expansion margins must ensure adjacent grid corridors do not violate trace-to-trace spacing constraints ($s \ge (w_1 + w_2)/2 + \text{clearance}$). Stitching vias to internal power/ground planes and escape corridors must be generated dynamically from netlist graph topology.
* **Net Escape Prioritization**: In high-density or mixed-signal PCB layouts, local pin-dense escape nets (MCU crystal oscillators, reset lines, boot controls) MUST be scheduled and routed before wide global multi-drop buses (PCIe, MIPI).
* **Edge-Mounted Connector DRC Exemption**: Receptacle connectors intended to mate with external plugs (USB-C, card-edge, FPC sockets) must be permitted to sit flush with or slightly overhang board edges. DRC board boundary containment rules must exempt edge-facing connectors whose bounding center falls within the board outline.
* **Subassembly Netlist Scoping & Antenna Termination**: Multi-subassembly projects sharing a top-level wiring declaration must scope connectivity DRC checks strictly to nets having two or more terminals on the specific subassembly. Antenna/stub detection algorithms must recognize non-pad copper structures (such as capacitive touch electrodes) as valid termination nodes to avoid false positive antenna violations.

## 8. Schematic Router Invariants & Detour Rules
<!-- bot-review: id=PCB.SCHEMATIC_ROUTER -->
* **No Collinear Overlaps**: Parallel signal wires and dogleg corridor segments must never share collinear coordinates. Staggered doglegs must be sorted directionally (step-down vs step-up) so that vertical transitions occur at distinct coordinates with clean jumper bridge crossings.
* **Corridor Boundary Clearance**: Vertical dogleg corridors must be strictly constrained to the channel interior ($x_v \in [x_{\text{left}} + 10.0, x_{\text{right}} - 10.0]$) to ensure wire stubs extending from component symbols have sufficient clearance and never run on top of connector/IC symbols or pin labels.
* **Channel Passive Spacing**: Shunt and pull-up/pull-down passives residing in the same inter-component channel must be grouped together across overlapping channel spans and spaced with a generous pitch ($\ge 20.0$ mm pitch, minimum separation $\ge 16.0$ mm) to prevent text collisions.
* **Concentric Detour Routing**: On-sheet wire detours around IC footprints must be sorted concentrically by pin coordinates to guarantee nested routing with zero wire crossings and no off-sheet connectors.

## 9. Component Selection & Bare-Metal Firmware Co-Design
<!-- bot-review: workflow-only -->
* **Target Firmware Environment**: Downstream target execution environment is bare-metal Rust (`no_std`, Embassy asynchronous executor, `embedded-hal` driver abstractions, `defmt` logging, stack-based zero-allocation concurrency).
* **Authoritative Datasheet Grounding**: ALWAYS obtain connector, IC, and peripheral information directly from the official manufacturer documentation archived in `docs/datasheets/`. Never trust third-party summaries or synthetic pin assignments.
* **Programmable Component Qualification**: Active components integrated into designs must meet:
  - Open-source driver code (permissive Rust crate or clean C library).
  - Public, non-confidential datasheet.
  - Comprehensive register maps documenting addresses, bit fields, reset defaults, and initialization sequences.
  - Zero binary blobs or closed-source NDA firmware.
