# 🟢 `[BUG-MIMIC-SAWFLY-62]` CI Gate Run Smoke Tests fails with 30s TimeoutError on cold /api/scope/load endpoints

- **UUID**: `e1049182-82d7-41d4-b458-5971f3003603`
- **ID**: `BUG-MIMIC-SAWFLY-62`
- **Status**: `RESOLVED`
- **Severity**: `HIGH`
- **Category**: `INFRASTRUCTURE`
- **Component**: `tools/smoke.py`
- **Resolved**: `2026-12-25 08:48:40 UTC`

#### Description

PR #873 (run 51749470077, job 159978783879) failed in TestSmoke.test_scope_workstation_endpoints at line 177 (/api/scope/load?project=cat_fountain&target=bowl&mode=CAD) with TimeoutError after HTTP_TIMEOUT_SECONDS=30.0 while ScopeServer logged client reset sending JSON. PR #872 (run 51749455039) similarly timed out at line 183 (/api/scope/load?project=carrier_board&target=carrier_board&mode=PCB). Cold uncached local loads take 13.11s (cat_fountain/bowl CAD), 18.72s (carrier_board PCB), and 4.63s (cat_fountain/product SIMULATE), exceeding 30s on 2-vCPU GitHub Actions runners.

#### Attached Commits

- `6fd3306b`

#### Review Tasks & Functional Checklist

- [ ] <!-- task:ffca7931 --> Inspect Scope cold-load CAD/PCB/SIMULATE endpoints end-to-end | `python tools/smoke.py --fast`
- [ ] <!-- task:01609999 --> Launch Scope workstation on cat_fountain/bowl and verify 3D CAD rendering | `python tools/scope.py cat_fountain/bowl`

#### Resolution Notes

Added timeout parameter to _http_get with COLD_LOAD_HTTP_TIMEOUT_SECONDS=120.0 for the 3 uncached /api/scope/load calls in TestSmoke.test_scope_workstation_endpoints while keeping HTTP_TIMEOUT_SECONDS=30.0 for fast routes; bumped smoke job timeout-minutes from 25 to 35; added behavioral regression test test_regression_bug_mimic_sawfly_62_cold_scope_load_uses_extended_timeout.
