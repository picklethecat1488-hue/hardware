# 🟢 `[BUG-SWIFT-BLOWFLY-201]` CI Gate timeout in Run Smoke Tests: tools/smoke.py runs 25-min cat_fountain JAX SPH Monte Carlo tuning on every PR

- **UUID**: `809bb685-0682-4a56-b761-d25210c014b3`
- **ID**: `BUG-SWIFT-BLOWFLY-201`
- **Status**: `RESOLVED`
- **Severity**: `HIGH`
- **Category**: `INFRASTRUCTURE`
- **Component**: `tools/smoke.py`
- **Resolved**: `2026-12-25 04:16:06 UTC`
- **Accepted**: `2026-12-25 04:15:39 UTC`

#### Description

On PR #861 (run 48877442244) and PR #863 (run 48904420645), SHUB passed (10s warm / 17m cold), but Step 17 (Run Smoke Tests: python tools/smoke.py) ran for 24-35+ minutes and hit the 60-minute job timeout during test_config_commands: invoking 'tools/config.py' without target arguments runs cat_fountain/simulation:config/tune (full PyBullet + JAX SPH Monte Carlo fluid dynamics optimization sweep on CPU) after rebuilding all repository CAD/PCB targets twice in test_build_commands. Per AGENTS.TEST_ISOLATION, PyBullet/JAX SPH simulation sweeps and full-repo rebuilds belong under @pytest.mark.slow (run in nightly.yml and release.yml), while ci-gate.yml should run fast CLI/workstation smoke checks ('python tools/smoke.py --fast').

#### Attached Commits

- `474deb5f43f4`

#### Review Tasks & Functional Checklist

- [ ] <!-- task:eef8a34c --> Execute fast integration smoke suite excluding slow JAX SPH simulation tuning | `PYTHONPATH=.:tools python tools/smoke.py --fast`
- [ ] <!-- task:6a7fa687 --> Inspect CI Gate smoke step in .github/workflows/ci-gate.yml | `tail -n 22 .github/workflows/ci-gate.yml`

#### Resolution Notes

Separated full-repository build.py and unscoped config.py (cat_fountain/simulation:config/tune PyBullet + JAX SPH Monte Carlo fluid optimization) under @pytest.mark.slow in tools/smoke.py (retained for nightly.yml and release.yml), added build_smoke_pytest_args('--fast'), updated .github/workflows/ci-gate.yml and tools/verify.py --smoke to run 'python tools/smoke.py --fast' (< 5 min vs 35+ min), and added behavioral unit tests in tests/test_ci_workflows.py.
