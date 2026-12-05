# Workspace Rules: Pre-Commit Validation

Before finalizing any task, committing changes, or proposing modifications to the codebase, you MUST run formatting, linting, compile check, and the tests via `./tools/verify.py` (or `tools/anvil verify` remotely) to ensure the codebase remains healthy:

```bash
# Run the full automated pre-commit verification suite (auto-resolves cq conda env):
./tools/verify.py

# Useful options:
./tools/verify.py --fix       # Auto-format & auto-fix Ruff lint issues before running checks
./tools/verify.py --quick     # Fast static + JS compilation/lint + parallel JS tests (skips pytest)
./tools/verify.py --slow      # Include @pytest.mark.slow 3D CAD & physics simulation suites
./tools/verify.py --smoke     # Also run integration smoke tests (python tools/smoke.py)
tools/anvil verify            # Offload full ./tools/verify.py suite to the remote anvil server
```

Under the hood, `./tools/verify.py` executes the following mandatory stages in order:

```bash
# 1. Activate the conda environment
conda activate cq

# 2. Check Python syntax/compilation errors
python -m compileall -q .

# 3. Check code formatting
ruff format --check .

# 4. Check linting rules
ruff check .

# 5. Check JavaScript compilation & zero-globals lint rules
python tools/validate_js.py

# 6. Run parallel JavaScript ES module unit tests
node --test --test-concurrency=4 tests/js/*.test.mjs

# 7. Run the fast Python test suite (excludes slow tests)
pytest
```

## Validation Guidelines
<!-- bot-review: workflow-only -->
1. **Execution**: Run `./tools/verify.py` locally or offload pre-commit validation and test suites (`tools/anvil verify`, `tools/anvil pytest`, `pytest -m "slow"`, `python tools/smoke.py`) to the `anvil` cloud server to free up local CPU/GPU compute for rapid iteration, CAD generation, and interactive experiments. `./tools/verify.py` automatically resolves the `cq` conda environment; when invoking individual tools manually, activate `cq` first.
2. **Outcome Verification**: Confirm that `./tools/verify.py` (compileall, ruff format, ruff check, JS lint, JS unit tests, and pytest) exits with code `0`.
3. **Resolution**: If any component fails (such as syntax error, ruff failure, JS lint error, or failing test), you must address the failure and re-run `./tools/verify.py` before concluding your work.
4. **Integration Smoke Tests**: The integration smoke tests (`python tools/smoke.py` / `./tools/verify.py --smoke`) are resource-intensive and should preferably be run on `anvil` (`tools/anvil smoke`).
5. **Process Management & Rerun Hygiene**: When restarting or re-running test suites (`./tools/verify.py`, `pytest`, `pytest -m "slow"`, `tools/anvil verify`, `tools/anvil pytest`, `python tools/smoke.py`, etc.), you MUST explicitly terminate/kill any preceding running instances of that test or task before launching a new execution. Never allow multiple overlapping runs of the same test command.
6. **GitHub CI Monitoring & Local Stack Remediation**: When commits have been pushed to a remote feature branch or when instructed to inspect CI, you may inspect GitHub Actions CI workflow results (e.g. via `gh run list --limit 5`, `gh pr checks`, or `gh run view <run-id> --log-failed`) and resolve any reported failures. However, the agent MUST NOT autonomously create pull requests (`gh pr create`) or merge pull requests (`gh pr merge`).

---

## Remote Cloud Server (`anvil`)
<!-- bot-review: workflow-only -->

For resource-intensive workloads, parameter sweeps, fluid dynamics simulations, integration smoke tests (`python tools/smoke.py`), validation experiments, and data collection, the `anvil` cloud server is available via Vast.ai:

```ssh-config
Host anvil
  HostName <vast-ssh-host>
  Port <vast-ssh-port>
  User root
  IdentityFile "~/.ssh/id_rsa"
  StrictHostKeyChecking accept-new
```

### Usage Guidelines & Shared Workstation Configuration
1. **Shared Configuration & Provisioning**: Cloud instances are provisioned on Vast.ai (`ubuntu:22.04`) via `tools/anvil provision` / `tools/anvil release` and shared across `firmware`, `hardware`, and `SSD` using `~/.anvil.env` in `$HOME`. Remote paths dynamically resolve to `/workspace/<repo>` (fallback `$HOME/<repo>`).
2. **Automated Remote Bootstrapping**: `tools/anvil bootstrap` automatically installs build toolchains (`build-essential`, `cmake`, `pkg-config`), Rust, and persistent Miniforge on `/workspace/miniforge3` (creating the `cq` conda environment).
3. **Remote Execution**: Use `tools/anvil run "<command>"` or SSH targeting `anvil` to run full test suites (`pytest`), slow physics benchmarks (`pytest -m "slow"`), large JAX SPH simulation grids, parameter sweeps, and integration smoke tests (`python tools/smoke.py`). Commands execute within the `cq` conda environment via `conda run -n cq --no-capture-output <command>`.
4. **Preceding Run Cancellation & Artifact Sync**: Ensure preceding runs of the same command are cancelled (`tools/anvil stop`) before initiating a new remote execution. Use `tools/anvil pull <remote_path> [local_dest]` or `tools/anvil stages` to download generated logs, RRD recordings, and inspection figures into the local workspace.
5. **Lock File Tracking & COB Auto-Release Mandate**: Track active execution in `~/.anvil.lock` in `$HOME`. Any rented Vast.ai instance claim MUST be automatically released at Close of Business (COB) or when idle if no processes are using it (`tools/anvil auto-release` or `tools/anvil release`). Never leave cloud instances running unattended or overnight. See [docs/remote_cloud_runner.md](docs/remote_cloud_runner.md) for full architecture and protocol specifications.

---

## Core Architecture & Code Invariants

### 1. Test Isolation & Regression Unit Testing
<!-- bot-review: id=AGENTS.TEST_ISOLATION -->
* Unit tests MUST be completely isolated from implementation code. Core Python framework tests go in [tests/](tests/), project-specific Python tests go in [projects/tests/](projects/tests/), and JavaScript ES module unit tests go in [tests/js/](tests/js/) (`*.test.mjs`, executed in parallel via `node --test --test-concurrency=<WORKERS>`).
* **Slow Tests**: 3D CAD boolean checks, PyBullet physics simulations, and JAX SPH fluid dynamics tests are highly resource-intensive and must be decorated with `@pytest.mark.slow` (or have `slow` in their test markers) so they do not block fast pre-commit checks:
  ```bash
  pytest -m "slow"
  ```
* **Regression Unit Testing Mandate**: Whenever a regression is identified, investigated, or bisected to a prior change, you MUST introduce dedicated regression unit tests (or add active regression assertions to existing test suites) that explicitly guard against the identified regression before concluding the task.
* **Functional Behavioral Testing Mandate**: All test code (Python unit/integration tests, JavaScript `node --test` suites, CAD validation, and physics simulation suites) MUST test the actual functionality and runtime behavioral invariants of the code being run (e.g. verifying state transitions, execution outcomes, DOM/renderer interactions via `createMockRuntimeContext()`, geometric properties, and physical boundary interactions). Tests must NOT verify behavior by simply inspecting source files for the existence of specific statements, strings, or AST tokens.
* **Prohibition on Redundant Wrapper Tests**: Regression tests must assert new behavioral invariants directly against the code under test. Do NOT create shallow wrapper tests (such as test functions that merely invoke other test suites or test commands via subprocess) without exercising new functionality.
* **Update Existing Tests Directly Over Duplicate Tests**: If an existing test case intended to guard an invariant does not properly check for a bug, update the original test case directly to assert the missing invariant rather than creating redundant wrapper or duplicate test listings.
* **Omit Tests When Invariant Cannot Be Unit Tested**: If it is not possible to unit test a regression fix and existing test suites already verify logical invariants, omit adding an artificial regression test rather than introducing a meaningless test that merely wraps other tests.

### 2. Geometry Providers & Discoverability
<!-- bot-review: id=AGENTS.GEOMETRY_PROVIDERS -->
* Custom geometry projects must be packages nested within [projects/](projects/).
* The provider class must inherit from `Provider` and be decorated with `@discover_provider` (imported from [provider/utils.py](provider/utils.py)). Always export the provider at the package level (`__init__.py`) and import it in [projects/\_\_init\_\_.py](projects/__init__.py).
* **Project Manifest Integration**: All custom geometry parts, components, clips, or support structures that participate in assemblies or are needed for manufacturing MUST be explicitly registered in the project's `manifest.yaml` to ensure correct build-chain discovery and inclusion in build artifacts.
* Builder methods should return shape/build geometries (e.g., `BuildPart`), while diagram/view actions should populate a `Room` object via `room.add(...)` or `room.add_label(...)`.

### 3. Configuration & Data Model Integrity
<!-- bot-review: id=AGENTS.CONFIGURATION_DATA_MODEL -->
* Always use `@cached_property` for `default_config` and any sub-tools (Builders, Configurators) in your provider class to guarantee correct orchestration timing and minimize expensive CAD allocations.
* **Geometry Parametrization**: Define base geometry parameters in the project's `measurements.yaml` and read them dynamically via config settings. Compute derived geometry coordinates, dimensions, and branch comparison thresholds dynamically relative to these settings rather than hardcoding numeric literals.
* **Data Model Integrity & Validation**: Settings and configuration schemas must use Pydantic models (subclassing `BaseModel`) defined under [projects_config/](projects_config/). Prefer strongly typed data models over runtime dynamic attribute parsing (`hasattr` / `getattr`). Prefer Pydantic validation over manual checks in code; if dynamic validation is necessary, raise a descriptive `ValueError`.
* **Explicit Model Instantiation over Dictionary Unpacking**: In project code and model constructors, ALWAYS instantiate data models and context primitives using explicit, named parameters rather than unpacking dictionaries (e.g. use `Model(field_a=val_a, field_b=val_b)` instead of `Model(**data_dict)` or `func(**config)`). This enforces static analysis readability, prevents keyword pollution, and makes data flow immediately transparent to linters, IDEs, and refactoring tools.
* **Method Parameterization**: Pass parameters and configuration models explicitly into methods and functions rather than having them read instance attributes or parent provider properties internally.
* **Configuration Persistence**: For configuration actions, persist saved settings to the Pydantic environment file (`.env`) in addition to updating source data files (`measurements.yaml`).
* **No Fallback Constants**: Do NOT place fallback constants directly in the codebase when parsing configs or settings (e.g., ternary fallbacks or `getattr` defaults like `0.004` or `0.90`). All configuration fields must be strongly typed and resolved dynamically. Fallbacks of `0`, `0.0`, or `None` are acceptable to represent unconfigured properties.

### 4. Declarative PCB & Footprint Architecture
<!-- bot-review: id=AGENTS.DECLARATIVE_PCB_INVARIANTS paths="**/*pcb*,**/*footprint*,**/*schematic*,**/*wiring*,**/*carrier_board*" -->
* **Context Manager Variable Referencing for Declarative PCB & Wiring**: When declaring electrical connections, schematic sheets, routing traces, or assembly test steps in declarative PCB code, ALWAYS reference components, pins, and nets directly via the variables and object handles returned by their context managers (`ComponentInstance`, `PinRef`, `NetModel` / `Net`) rather than using raw string literals or string tuples (e.g. use `mcu.pin("VSS")`, `mcu["VSS"]`, `mcu.named_pin.VSS`, `mcu.name`, and `net.name` instead of raw `("U1", "J8")`, `"U1"`, or `"VBUS"`). This guarantees compile-time pin validation, prevents reference designator desynchronization, and enforces single-source netlist topology.
* **Chaining Identical Component Placements with Locations**: In declarative PCB component layout blocks (`BuildComponents`), ALWAYS chain identical component placements (such as bypass capacitor arrays, current-limiting resistors, LED indicators, or filter banks) using `with Locations([...]):` context managers rather than repeating duplicate `Component(...)` instantiations with manual `position` arguments. This leverages build123d's ambient `LocationList` context and continuous auto-numbering, eliminates boilerplate repetition, and keeps layout definitions declarative and DRY.
* **Declarative Component Footprints**: Standard SMD, Through-Hole, and IC component footprints must be implemented declaratively using build123d primitives under `provider/footprints/` (`smd.py`, `thru_hole.py`, `ic.py`) using `BuildFootprint`, `Pad`, `PadShape`, `PadType`, and the `@footprint` decorator. Footprints integrate 3D physical package bodies with 2D copper pads and are registered in `provider/footprints/manifest.yaml`. Every footprint is discoverable via `FootprintProvider` and inspectable with 3D CAD dimensions and copper pads via `python tools/scope.py footprints/<package_name>`. Legacy footprint YAML files (`projects/footprints/*.yaml`) and test step YAML files (`pcb_test_steps.yaml`) are prohibited.
* **Single-Source PCB Subsystem Accessors & Sub-Context Managers**: PCB metadata, schematic sheets, test steps, net classes, and design rules must be defined as single `@cached_property` or `@property` methods on the provider or listing class (`self.sheets`, `self.tests`, `self.design_rules`, `self.net_classes`) and registered into root `BuildPcb` / `BuildFlexPCB` contexts via sub-context managers (`with BuildSchematic() as bs: bs.add(self.sheets)`). Symbol tables are synthesized transparently inside `Wiring.from_models` from component metadata; never manually manipulate symbol tables in user project code. Trace routing uses declarative `with BuildTraces() ... with BuildLine(): Polyline(...) / Line(...) / make_trace(...)` and `BuildVias() ... Via(...)` serialized into strongly typed Python modules (`carrier_board_routing.py`) generated from Jinja2 templates (`pcb_routing.py.j2`).
* **Native 3D PCB CAD Assembly & Multi-Layer Viewing**: Complete 3D PCB assemblies must be generated via `PCB3DAssembler` (or `pcb.populate_room(room, prefix)` / `pcb.to_cad_assembly()`) with vectorized batch compounding for substrate, components, copper pads, front/back trace ribbons, and vias (< 0.5s). In interactive CAD inspection (native CAD/PCB workstation via `tools/scope.py`), individual layers must be exposed as distinct named items in `Room` to allow toggling visibility. In simulation/URDF contexts (`mode == Mode.SIMULATE` or `room.is_simulate == True`), the rigid body link must remain a single unified shape attached to the link to preserve URDF single-root integrity.

### 5. Strict Code Cleanliness & Hygiene
<!-- bot-review: id=AGENTS.STRICT_CODE_CLEANLINESS -->
* **No Dead Code**: Unused code (dangling clauses, functions, or parameters that do nothing) and settings that do not affect anything must be removed from the repository.
* **No Backward Compatibility Shims**: Do NOT introduce, retain, or propose backward compatibility shims, aliases, legacy wrappers, deprecated fallbacks, or obsolete re-exports. Update callers, imports, and tests directly to canonical current names and purge obsolete identifiers completely.
* **Parameter & Signature Hygiene**: When modifying, refactoring, or simplifying functions, subroutines, or methods, any parameters that become unused MUST be immediately pruned from both the function signature and all caller invocations with each change.
* **Error Handling Guardrails**: Use explicit bounds checking and validation rather than generic `try/except` blocks. Do NOT use `try/except` structures in core computation or logic paths except to guard I/O operations (filesystem, network, database). Never silently ignore errors with `try/except/pass` blocks; exceptions must be logged, raised descriptively, or allowed to propagate.

### 6. Documentation, JavaScript Zero-Globals & Lint Style
<!-- bot-review: id=AGENTS.DOCUMENTATION_JS_STYLE -->
* Code documentation MUST be comprehensive: PEP-257 docstrings in Python and JSDoc (`/** ... */`) docstrings in JavaScript for all custom classes, methods, exported functions, and properties.
* **JavaScript Canonical Root & Strict Zero-Globals Rule**: All browser ES modules and static assets reside under [js/](js/) (including unminified Three.js and style-compliant addons under `js/static/vendor/three/`). Jinja2 workstation templates (`.html.j2`) must contain zero inline executable `<script>` blocks and zero inline `on*="..."` HTML attributes, passing server state solely via `<script id="app-boot-config" type="application/json">`. Only `js/core/runtime_context.js` may touch `globalThis` (`getRuntimeContext()` / `createMockRuntimeContext()`); feature and modifiable vendor modules must never access `window`, `document`, `localStorage`, `fetch`, or `requestAnimationFrame` directly, nor attach globals onto `window.*`. Never use CSS `zoom` on `html`/`body` (use `--ui-scale` and physical `devicePixelRatio` canvas backing stores).
* **String Enums for Keys**: Prefer defining structured string enums (subclassing `str` and `Enum` in Python, or `Object.freeze({ ... })` in JavaScript) over passing raw string literals directly for dictionary keys, joint/link labels, or configuration modes.
* **Named Constant Formatting**: Constant values in production Python and JavaScript code must be assigned to module-level or class-level `ALL_CAPS` named constant variables rather than being embedded as inline magic literals.
* **Idiomatic Iteration & Pattern Matching**: Prefer looping over sequences directly or using `enumerate(...)` rather than indexing by integer range bounds. Prefer Python `match / case` pattern matching syntax when comparing against multiple variants or enum branches.
* **Import Placement**: Imports should be placed at the top of the file, unless doing so would cause circular dependencies.
* **Markdown Preview Asset Location**: All markdown preview galleries, rendered frame previews, inspection figures, and simulation snapshots intended for visual evaluation MUST be placed inside the workspace under `recordings/previews/` using relative image paths.

### 7. Personal Privacy & Identity Redaction
<!-- bot-review: id=AGENTS.PERSONAL_PRIVACY -->
* **Zero Personal Name & Email Leaks**: The user's personal real name, local usernames, and personal email addresses MUST NEVER be leaked into git-tracked files, code comments, documentation guides (e.g. consignment guides), bug reports, or code review summaries. Use generic placeholders like `[Customer Name]`, `<username>`, or `User`.
* **VCS Engine & UI Sanitization**: Git interaction layers (`GitEngine`), smartlog DAG generation, commit inspect APIs, and VCS web workstation views (`code_review.html.j2`, `diff_view.html.j2`) MUST automatically sanitize commit authors and email addresses (e.g. historical user handles and personal email domains) to `User` and `user@workspace`.

---

## Workflow & Issue Tracking Principles
<!-- bot-review: workflow-only -->

### 1. Work Tracking & Task Management
* **Task List (`TODO.md`)**: Maintain and track planned tasks, active implementation steps, outstanding engineering checklist items, and completed work in `TODO.md` in the workspace root. Keep checklist items updated (`[ ]` -> `[x]`) as subtasks progress.

### 2. Pending Code Review Inspection
* Whenever beginning a new task, turn, or feature implementation, you MUST inspect the `feedback/` directory—including the primary aggregated report (`feedback/CR.md`), granular commit review files (`feedback/CR_<commit>.md`), or query the review database (`build/code_review.sqlite`, `python tools/forge.py list-reviews --open`) for pending code review feedback, active review comments, or requested revisions. Any unaddressed feedback (particularly `MUST_FIX` blockers) must be prioritized and resolved before progressing to new development tasks.

### 3. Bug Tracker & Historical Context Inspection
* Whenever working on tasks, investigating issues, or modifying existing subsystems, you MUST inspect the bug tracking records (`feedback/BUG_<id>.md`, `build/bugs.sqlite`, `python tools/forge.py list-bugs --open`) for past context, historical failure modes, reproduction steps, and resolved invariants. Leveraging past context prevents re-introducing known regressions. All bug report attachments (`attachments/`, `build/attachments/`, `feedback/attachments/`) are tracked in **GitHub LFS** and considered **non-confidential** and public to the repository; never attach sensitive credentials, secret tokens, private keys, or proprietary secrets.
* **Planned Bug Exemption**: Issues marked with status `PLANNED` represent deferred work or backlog roadmaps. `python tools/forge.py list-bugs --open` excludes `PLANNED` bugs by default. The assistant MUST NOT autonomously pick up or work on `PLANNED` bugs unless specifically and explicitly requested by the user.

### 4. Single-Bug Focus & Atomic Issue Remediation
* To prevent context pollution and attention degradation during extended problem-solving sessions, you MUST investigate, diagnose, and resolve only ONE bug or defect at a time:
  1. **Registry & Context**: Query the bug tracker or register the new defect with reproduction steps and classification.
  2. **Isolated Reproduction**: Construct an isolated reproduction script or minimal failing unit test asserting the flawed invariant *before* editing production code.
  3. **Targeted Fix**: Implement the minimal necessary change strictly scoped to the defect.
  4. **Dedicated Regression Test**: Codify the reproduction into an active unit test asserting the correct invariant.
  5. **Verification**: Run pre-commit checks (`compileall`, `ruff`, and `pytest`) to verify 100% pass rate.
  6. **Review Tasks & Functional Checklist**: When changing status to `RESOLVED`, populate the bug's review tasks and functional checklist (`review_tasks`) with concise, actionable verification steps and executable demonstration commands that verify the change from a user-experience perspective (such as a host CLI command e.g. `python tools/host.py cli ...`, interactive 3D visualizer e.g. `python tools/scope.py ...`, or UI inspection). Do NOT use `pytest` commands as review verification tasks, as automated test suites are already run during pre-commit checks and CI; verification commands should demonstrate the actual behavioral outcome or visual fix in the user experience.
  7. **Resolution, Linkage & Commit**: Mark the bug resolved (`python tools/forge.py resolve-bug --id <ID> --notes "<Summary>"`), attach the fix commit hash (`python tools/forge.py attach-commit --id <ID> --commit <hash>`), and commit atomically before picking up the next task.

### 5. User-Managed Code Review & Autonomous PR Prohibition
* The assistant is strictly PROHIBITED from autonomously creating pull requests (`gh pr create`) or merging pull requests (`gh pr merge`). All pull request creation, peer code reviews, and PR merges MUST be performed manually by the user.

### 6. Codebase & Text Search Tooling (`ag`)
* **Mandatory Silver Searcher Usage**: Always use The Silver Searcher (`ag`) for all text searches, codebase queries, pattern matching, and symbol lookups across the repository. Do NOT use `grep`, `egrep`, `fgrep`, or other ad-hoc search commands when searching repository files.

### 7. Bidirectional Dashboard & Script Cross-Patching Mandate
* **Automatic Cross-Repository Synchronization**: Any bug fix, feature enhancement, styling update, or refactoring applied to developer scripts, tooling, or dashboard components in one repository (`firmware` or `hardware`) that is applicable to the other repository MUST be automatically cross-patched and mirrored into that repository, and vice versa.
* **Synchronized Subsystems**: This includes, but is not limited to:
  - Remote cloud runner and lifecycle orchestration (`tools/anvil`, `tools/vast_manager.py`, `~/.anvil.env`, `~/.anvil.lock`).
  - VCS web workstation and dashboard backends (`tools/forge.py`, `provider/http_static.py`, `provider/vcs/git_engine.py`, `provider/worm_report/`, `provider/bug_report/`).
  - Shared JavaScript ES modules and parallel unit tests (`js/{core,diff,vcs,review,tracker}/` <-> `tools/js/{core,diff,vcs,review,tracker}/` and `tests/js/shared_*.test.mjs` <-> `tools/tests/js/shared_*.test.mjs`).
  - Shared workstation templates (`diff_view.html.j2`, `diff_component.html.j2`, `code_review.html.j2`, `worm_report.html.j2`, `bug_report.html.j2`).
  - Smartlog DAG tree rendering, commit selection, node highlighting, and author identity sanitization.
* **Zero Disparity**: Never allow dashboard bug fixes or tooling improvements (such as node highlighting, reverse-proxying, detached branch persistence, or SSH port handling) to remain isolated in one repository when the other repository shares the same architecture or template.

---

## Modular Subsystem & Domain Architecture Guides
<!-- bot-review: workflow-only -->

To minimize global context overhead and prevent unnecessary token burn, domain- and subsystem-specific architectural mandates are maintained in dedicated reference documents under `docs/`:

1. [SPH Fluid Dynamics & Numerical Stability](docs/sph_fluid_dynamics.md)
   - Analytical vs concave boundary representations and cylinder cavity invariants.
   - JAX-JIT compilation, semantic coordinate transforms, and fluid recycling.
   - Numerical velocity damping and physical contact non-floating verification.

2. [Physics & URDF Simulation Guidelines](docs/physics_urdf_simulation.md)
   - URDF metadata specification and kinematic joint definitions.
   - Mandated direct CAD boundary derivation via `URDFBoundary.from_shape` with zero duplicate numeric literals.
   - Dynamic physics parameter configuration and PyBullet bug reproduction mandate.

3. [Declarative Wiring & PCB Engine](docs/declarative_wiring_pcb.md)
   - Declarative PCB toolchain, manifest pipeline, and headless KiCad CAM generation.
   - Subassembly footprint scoping, canonical component reference designators (`R1`, `C1`, `D1`, `Q1`, `Y1`, `J1`, `U1`, `TP1`), and strongly typed context manager variable referencing.
   - PCB routing invariants, flex planar keepouts, DRC exemptions, and schematic router detour rules.
   - Component selection and bare-metal Rust (`no_std`, Embassy) firmware co-design criteria.

4. [VCS Workstation, Code Review & Quake HUD Templates](docs/vcs_code_review.md)
   - Jinja2 code generation, dedicated template directory structures, and error guardrails.
   - Review session feedback persistence and atomic SQLite backing store.
   - Structured bug tracking, Git LFS attachments, and VCS CLI subcommand parity.
   - Bidirectional dashboard and script cross-patching mandate.

5. [Remote Cloud Runner & Vast.ai Architecture](docs/remote_cloud_runner.md)
   - Vast.ai container provisioning, lifecycle hooks, and shared `~/.anvil.env` configuration.
   - Dynamic `/workspace` persistent storage detection and fallback paths.
   - Remote dependency bootstrapping (`build-essential`, Rust, Miniforge, CUDA).
   - Activity lock tracking (`~/.anvil.lock`), port forwarding, and COB auto-release protocols.

6. [JavaScript Style, Zero-Globals & CAD Viewport Architecture](docs/javascript_style_architecture.md)
   - Single canonical `js/` root, zero inline template JS/`on*` attributes, and typed `#app-boot-config` JSON payloads.
   - Strict zero-globals isolation via `js/core/runtime_context.js` (`oxlint --deny-warnings`) and modifiable vendor addon parity.
   - Native Retina `devicePixelRatio` rendering, `--ui-scale` HUD sizing, coalesced single-RAF viewport, GPU SDF PCB instancing, and exact world-space simulation voxels.
   - Full Diff View visibility (zero `.js` exclusions in `GitEngine`) and parallel `node --test` functional unit suites.

