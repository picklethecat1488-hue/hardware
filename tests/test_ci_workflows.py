"""Regression unit tests for CI gate validation workflow and daemon teardown (BUG-280).

Guards against:
1. Missing concurrency cancellation in CI gate workflow leading to duplicate/stuck stacked PR runs.
2. Missing ready_for_review trigger on pull_request events.
3. Missing unconditional daemon teardown in CI workflow after smoke tests.
4. DaemonServer not terminating cleanly on SIGTERM.
"""

from pathlib import Path
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
import unittest.mock
import yaml
import pytest


WORKSPACE_ROOT = Path(__file__).resolve().parent.parent


def test_ci_gate_workflow_concurrency_and_triggers() -> None:
    """Verify BUG-280: ci-gate.yml has concurrency cancellation, ready_for_review trigger, and daemon stop."""
    ci_gate_path = WORKSPACE_ROOT / ".github" / "workflows" / "ci-gate.yml"
    assert ci_gate_path.exists(), "ci-gate.yml must exist"

    raw_text = ci_gate_path.read_text(encoding="utf-8")
    data = yaml.safe_load(raw_text)

    # 1. Concurrency configuration
    assert "concurrency" in data, "ci-gate.yml must define concurrency"
    concurrency = data["concurrency"]
    assert concurrency.get("cancel-in-progress") is True, "concurrency must enable cancel-in-progress: true"
    assert "github.workflow" in str(concurrency.get("group", "")), "concurrency group must include workflow name"

    # 2. Event triggers must include ready_for_review and merge_group
    on_dict = data.get("on") if "on" in data else data.get(True, {})
    on_pr = (on_dict or {}).get("pull_request", {})
    types = on_pr.get("types", [])
    assert "ready_for_review" in types, f"pull_request types must include 'ready_for_review', got: {types}"
    assert "opened" in types
    assert "synchronize" in types
    assert "reopened" in types
    assert "merge_group" in (on_dict or {}), "ci-gate.yml must trigger on merge_group"

    # 3. Dedicated parallel CI jobs, daemon teardown, and offline SHUB bot review gate
    jobs = data.get("jobs", {})
    expected_jobs = ("lint", "test-pcb-advanced", "test-pcb", "test-cad-sim", "test-core-ui", "shub-review", "smoke")
    for job_name in expected_jobs:
        assert job_name in jobs, f"ci-gate.yml must define parallel job '{job_name}'"
        assert jobs[job_name].get("timeout-minutes", 0) > 0, f"ci-gate.yml {job_name} must define timeout-minutes"

    validate_job = jobs.get("validate", {})
    assert validate_job.get("timeout-minutes", 0) > 0, "ci-gate.yml validate must define timeout-minutes"
    assert set(expected_jobs).issubset(set(validate_job.get("needs", []))), (
        "validate aggregator job must depend on all parallel CI gate jobs"
    )

    smoke_steps = jobs["smoke"].get("steps", [])
    daemon_stop_step = next((s for s in smoke_steps if "python tools/daemon.py stop" in s.get("run", "")), None)
    assert daemon_stop_step is not None, "smoke job must include a step that runs 'python tools/daemon.py stop'"
    assert daemon_stop_step.get("if") == "always()", "Daemon stop step must run unconditionally (if: always())"

    shub_steps = jobs["shub-review"].get("steps", [])
    bot_step = next((s for s in shub_steps if "tools/bot_review.py --ci" in s.get("run", "")), None)
    assert bot_step is not None, "shub-review job must run 'python tools/bot_review.py --ci'"
    model_restore_step = next(
        (
            s
            for s in shub_steps
            if s.get("uses", "").startswith("actions/cache/restore")
            and "forge_bot_review" in str(s.get("with", {}).get("path", ""))
        ),
        None,
    )
    model_save_step = next(
        (
            s
            for s in shub_steps
            if s.get("uses", "").startswith("actions/cache/save")
            and "forge_bot_review" in str(s.get("with", {}).get("path", ""))
        ),
        None,
    )
    assert model_restore_step is not None and model_save_step is not None, (
        "shub-review job must use split actions/cache/restore@v4 + actions/cache/save@v4 for GGUF weights"
    )
    assert "always()" in str(model_save_step.get("if", "")), (
        "GGUF model cache/save step must use always() so failed reviews still persist downloaded weights"
    )
    all_steps = [s for j in jobs.values() for s in j.get("steps", [])]
    assert all("save-always" not in s.get("with", {}) for s in all_steps), (
        "ci-gate.yml must not use deprecated actions/cache save-always input"
    )

    hunk_restore_step = next(
        (
            s
            for s in shub_steps
            if s.get("uses", "").startswith("actions/cache/restore")
            and "bot_review_cache.sqlite" in str(s.get("with", {}).get("path", ""))
        ),
        None,
    )
    hunk_save_step = next(
        (
            s
            for s in shub_steps
            if s.get("uses", "").startswith("actions/cache/save")
            and "bot_review_cache.sqlite" in str(s.get("with", {}).get("path", ""))
        ),
        None,
    )
    assert hunk_restore_step is not None and hunk_save_step is not None, (
        "shub-review job must use split actions/cache/restore@v4 + actions/cache/save@v4 for build/bot_review_cache.sqlite"
    )
    assert "always()" in str(hunk_save_step.get("if", "")), (
        "Hunk evaluation cache/save step must use always() so partial/failed runs persist evaluated hunks"
    )

    # 4. Verify fast test shards partition tests/ with zero missed or duplicated explicit files
    explicit_files: list[str] = []
    for shard_job in ("test-pcb-advanced", "test-pcb", "test-cad-sim"):
        run_cmd = "\n".join(s.get("run", "") for s in jobs[shard_job].get("steps", []))
        explicit_files.extend(re.findall(r"tests/test_[a-zA-Z0-9_]+\.py", run_cmd))
    assert len(explicit_files) == len(set(explicit_files)), f"Duplicate test file across shards: {explicit_files}"
    for rel in explicit_files:
        assert (WORKSPACE_ROOT / rel).is_file(), f"Shard references missing test file: {rel}"

    core_run = "\n".join(s.get("run", "") for s in jobs["test-core-ui"].get("steps", []))
    ignored_files = re.findall(r"--ignore=(tests/test_[a-zA-Z0-9_]+\.py)", core_run)
    assert set(ignored_files) == set(explicit_files), (
        "test-core-ui --ignore list must exactly match dedicated shard files so no test is skipped or duplicated"
    )

    nightly_path = WORKSPACE_ROOT / ".github" / "workflows" / "nightly.yml"
    nightly_data = yaml.safe_load(nightly_path.read_text(encoding="utf-8"))
    bot_job = nightly_data.get("jobs", {}).get("bot-rule-compliance")
    assert bot_job is not None, "nightly.yml must define dedicated 'bot-rule-compliance' job"
    assert not bot_job.get("continue-on-error"), "bot-rule-compliance job must not suppress failures"
    assert bot_job.get("timeout-minutes", 0) > 0, "nightly.yml bot-rule-compliance must define timeout-minutes"

    bot_steps = bot_job.get("steps", [])
    assert all("save-always" not in s.get("with", {}) for s in bot_steps), (
        "nightly.yml must not use deprecated actions/cache save-always input"
    )
    slow_step = next((s for s in bot_steps if "test_bot_review_rules_slow.py" in s.get("run", "")), None)
    assert slow_step is not None, "nightly.yml bot-rule-compliance must execute test_bot_review_rules_slow.py"
    slow_cmd_lines = [
        ln.strip() for ln in slow_step.get("run", "").splitlines() if "test_bot_review_rules_slow.py" in ln
    ]
    assert slow_cmd_lines and any(("-n 0" in ln or "-n 1" in ln) for ln in slow_cmd_lines), (
        "test_bot_review_rules_slow.py must pass '-n 0' or '-n 1' to prevent multi-worker Llama OpenMP oversubscription"
    )

    nightly_jobs = nightly_data.get("jobs", {})
    nightly_required_shards = (
        "lint",
        "test-fast-pcb-advanced",
        "test-fast-pcb",
        "test-fast-cad-sim",
        "test-fast-core-ui",
        "test-slow-pcb",
        "test-slow-other",
        "smoke",
    )
    for shard_name in nightly_required_shards:
        assert not nightly_jobs[shard_name].get("continue-on-error"), (
            f"nightly.yml {shard_name} must not suppress failures with continue-on-error"
        )

    nightly_agg = nightly_jobs.get("test", {})
    assert nightly_agg.get("if") == "always()", "nightly.yml test aggregator must run with if: always()"
    assert set(nightly_required_shards).issubset(set(nightly_agg.get("needs", []))), (
        "nightly.yml test aggregator must depend on lint and all test/smoke shards"
    )
    agg_run = "\n".join(s.get("run", "") for s in nightly_agg.get("steps", []))
    for shard_name in nightly_required_shards:
        assert f"needs.{shard_name}.result" in agg_run, (
            f"nightly.yml test aggregator must check needs.{shard_name}.result"
        )
    assert '!= "success"' in agg_run and "exit 1" in agg_run, (
        "nightly.yml test aggregator must fail when any shard result is not success"
    )


def test_smoke_test_runs_with_typical_user_setup() -> None:
    """Verify smoke tests preserve typical user setup and do not inject --no-daemon into CLI commands."""
    from smoke import TestSmoke

    smoke = TestSmoke()
    smoke.build_dir = Path(tempfile.gettempdir()) / "test_smoke_dummy_build"

    captured_args: list[str] = []

    def mock_run(cmd, **kwargs):
        captured_args.extend(cmd)

        class DummyResult:
            returncode = 0
            stdout = ""
            stderr = ""

        return DummyResult()

    import unittest.mock

    with unittest.mock.patch("subprocess.run", side_effect=mock_run):
        # 1. build.py command
        smoke.run_command(["tools/build.py", "exhaust_manifolds/*"])
        assert "--no-daemon" not in captured_args, f"tools/build.py should not force --no-daemon, got: {captured_args}"

        # 2. scope.py command
        captured_args.clear()
        smoke.run_command(["tools/scope.py", "--help"])
        assert "--no-daemon" not in captured_args, f"tools/scope.py should not force --no-daemon, got: {captured_args}"

        # 3. config.py command
        captured_args.clear()
        smoke.run_command(["tools/config.py", "-e", "test.env"])
        assert "--no-daemon" not in captured_args, f"tools/config.py should not force --no-daemon, got: {captured_args}"


def test_daemon_server_sigterm_handling() -> None:
    """Verify BUG-280: DaemonServer handles SIGTERM signal and exits cleanly within 2 seconds."""
    temp_sock = Path(tempfile.gettempdir()) / f"test_sigterm_{os.getpid()}.sock"
    temp_pid = temp_sock.with_suffix(".pid")

    for f in (temp_sock, temp_pid):
        if f.exists():
            try:
                f.unlink()
            except OSError:
                pass

    # Launch daemon in a separate subprocess
    cmd = [
        sys.executable,
        str(WORKSPACE_ROOT / "tools" / "daemon.py"),
        "start",
        "--foreground",
    ]
    env = os.environ.copy()
    env["PYTHONPATH"] = f"{WORKSPACE_ROOT}:{WORKSPACE_ROOT / 'tools'}"

    proc = subprocess.Popen(
        cmd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )

    try:
        # Wait for daemon process to start
        time.sleep(1.0)
        assert proc.poll() is None, "Daemon process failed to start"

        # Send SIGTERM
        proc.send_signal(signal.SIGTERM)

        # Wait for process to exit
        start_t = time.time()
        exited = False
        while time.time() - start_t < 3.0:
            if proc.poll() is not None:
                exited = True
                break
            time.sleep(0.1)

        assert exited, "Daemon process did not terminate within 3 seconds of receiving SIGTERM"
        assert proc.returncode in (0, -signal.SIGTERM), f"Expected exit code 0 or -SIGTERM, got: {proc.returncode}"
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()


def test_regression_bug_flying_grasshopper_413_ci_dependencies() -> None:
    """Verify CI environment.yml pins pluggy<1.7.0 and non-conflicting ocp-vscode>=4.1.0 + ocp-viewer-core."""
    from packaging.requirements import Requirement
    from packaging.version import Version
    from provider.scope.pipeline import CoreViewer

    lc_workflow = WORKSPACE_ROOT / ".github" / "workflows" / "license-compliance.yml"
    assert lc_workflow.exists(), "license-compliance.yml must exist"
    lc_data = yaml.safe_load(lc_workflow.read_text(encoding="utf-8"))
    lc_steps = lc_data.get("jobs", {}).get("scancode", {}).get("steps", [])
    assert any("pluggy<1.7.0" in s.get("run", "") for s in lc_steps), (
        "license-compliance.yml must constrain pluggy<1.7.0"
    )

    env_path = WORKSPACE_ROOT / "environment.yml"
    assert env_path.exists(), "environment.yml must exist"
    env_data = yaml.safe_load(env_path.read_text(encoding="utf-8"))
    pip_specs = next((d["pip"] for d in env_data.get("dependencies", []) if isinstance(d, dict) and "pip" in d), [])
    reqs = [Requirement(spec) for spec in pip_specs]
    by_name: dict[str, list[Requirement]] = {}
    for req in reqs:
        canonical = req.name.lower().replace("_", "-")
        by_name.setdefault(canonical, []).append(req)

    assert "pluggy" in by_name and not by_name["pluggy"][0].specifier.contains(Version("1.7.0"))
    assert len(by_name.get("ocp-vscode", [])) == 1, "ocp-vscode must not have duplicate conflicting pins"
    assert by_name["ocp-vscode"][0].specifier.contains(Version("4.1.0")), (
        "ocp-vscode spec in environment.yml must allow >=4.1.0 so ocp-viewer-core is installed"
    )
    assert not by_name["ocp-vscode"][0].specifier.contains(Version("2.7.1")), (
        "ocp-vscode==2.7.1 omits ocp-viewer-core and breaks ScopeGeometryPipeline in CI"
    )
    assert "ocp-viewer-core" in by_name, "environment.yml must explicitly include orjson/ocp-viewer-core"
    assert "orjson" in by_name, "environment.yml must include orjson for Scope pipeline/server"
    assert CoreViewer is not None, "ocp_viewer_core.show.Viewer must be importable in active test environment"


def test_regression_bug_swift_blowfly_201_ci_gate_fast_smoke_excludes_slow_sph_tuning(tmp_path: Path) -> None:
    """Verify BUG-SWIFT-BLOWFLY-201: ci-gate.yml uses 'tools/smoke.py --fast' and fast smoke skips SPH tuning."""
    import unittest.mock
    import smoke as smoke_mod
    from smoke import TestSmoke

    # 1. Verify ci-gate.yml runs 'python tools/smoke.py --fast' while nightly.yml keeps full 'python tools/smoke.py'
    ci_gate_data = yaml.safe_load(
        (WORKSPACE_ROOT / ".github" / "workflows" / "ci-gate.yml").read_text(encoding="utf-8")
    )
    ci_steps = ci_gate_data.get("jobs", {}).get("smoke", {}).get("steps", [])
    ci_smoke_step = next((s for s in ci_steps if "tools/smoke.py" in s.get("run", "")), None)
    assert ci_smoke_step is not None, "ci-gate.yml must run tools/smoke.py"
    assert "--fast" in ci_smoke_step.get("run", ""), "ci-gate.yml must pass --fast to tools/smoke.py"

    nightly_data = yaml.safe_load(
        (WORKSPACE_ROOT / ".github" / "workflows" / "nightly.yml").read_text(encoding="utf-8")
    )
    nightly_steps = nightly_data.get("jobs", {}).get("smoke", {}).get("steps", [])
    nightly_smoke_step = next((s for s in nightly_steps if "tools/smoke.py" in s.get("run", "")), None)
    assert nightly_smoke_step is not None
    assert "--fast" not in nightly_smoke_step.get("run", ""), (
        "nightly.yml must run full tools/smoke.py including slow tests"
    )

    # Verify nightly.yml and release.yml shard fast/slow tests without duplicate or omitted explicit files
    for wf_name in ("nightly.yml", "release.yml"):
        wf_jobs = yaml.safe_load((WORKSPACE_ROOT / ".github" / "workflows" / wf_name).read_text(encoding="utf-8")).get(
            "jobs", {}
        )
        for req_job in (
            "test-fast-pcb-advanced",
            "test-fast-pcb",
            "test-fast-cad-sim",
            "test-fast-core-ui",
            "test-slow-pcb",
            "test-slow-other",
            "smoke",
        ):
            assert req_job in wf_jobs, f"{wf_name} must define sharded job '{req_job}'"
            assert wf_jobs[req_job].get("timeout-minutes", 0) > 0, f"{wf_name} {req_job} must define timeout-minutes"
            assert not wf_jobs[req_job].get("continue-on-error"), (
                f"{wf_name} {req_job} must not suppress failures with continue-on-error"
            )

        if wf_name == "release.yml":
            assert {
                "test-fast-pcb-advanced",
                "test-fast-pcb",
                "test-fast-cad-sim",
                "test-fast-core-ui",
                "test-slow-pcb",
                "test-slow-other",
                "smoke",
            }.issubset(set(wf_jobs["build-and-release"].get("needs", []))), (
                "release.yml build-and-release must wait on all test and smoke shards"
            )

        fast_explicit: list[str] = []
        for s_job in ("test-fast-pcb-advanced", "test-fast-pcb", "test-fast-cad-sim"):
            run_cmd = "\n".join(s.get("run", "") for s in wf_jobs[s_job].get("steps", []))
            fast_explicit.extend(re.findall(r"tests/test_[a-zA-Z0-9_]+\.py", run_cmd))
        assert len(fast_explicit) == len(set(fast_explicit)), f"{wf_name} has duplicate fast shard files"
        core_run = "\n".join(s.get("run", "") for s in wf_jobs["test-fast-core-ui"].get("steps", []))
        assert set(re.findall(r"--ignore=(tests/test_[a-zA-Z0-9_]+\.py)", core_run)) == set(fast_explicit)

        slow_pcb_run = "\n".join(s.get("run", "") for s in wf_jobs["test-slow-pcb"].get("steps", []))
        slow_pcb_files = re.findall(r"tests/test_[a-zA-Z0-9_]+\.py", slow_pcb_run)
        slow_other_run = "\n".join(s.get("run", "") for s in wf_jobs["test-slow-other"].get("steps", []))
        slow_other_ignores = set(re.findall(r"--ignore=(tests/test_[a-zA-Z0-9_]+\.py)", slow_other_run))
        assert set(slow_pcb_files).issubset(slow_other_ignores)
        assert "tests/test_bot_review_rules_slow.py" in slow_other_ignores

        artifact_names = [
            s.get("with", {}).get("name")
            for j in wf_jobs.values()
            for s in j.get("steps", [])
            if s.get("uses", "").startswith("actions/upload-artifact")
        ]
        assert len(artifact_names) == len(set(artifact_names)), (
            f"{wf_name} has duplicate upload-artifact names: {artifact_names}"
        )

    # 2. Verify build_smoke_pytest_args translates --fast into -m 'not slow'
    assert hasattr(smoke_mod, "build_smoke_pytest_args"), "smoke.py must expose build_smoke_pytest_args(argv)"
    fast_args = smoke_mod.build_smoke_pytest_args(["--fast"])
    assert "-m" in fast_args and "not slow" in fast_args
    full_args = smoke_mod.build_smoke_pytest_args([])
    assert "not slow" not in full_args

    # 3. Behaviorally execute fast test_build_commands and test_config_commands with mocked subprocess.run
    #    and verify neither triggers unscoped full-repo 'tools/build.py' or unscoped 'tools/config.py' (cat_fountain SPH tune)
    dispatched_cmds: list[list[str]] = []

    def fake_run(cmd: list[str], **kwargs):
        dispatched_cmds.append(list(cmd))
        # Touch expected fast build artifacts so existence assertions in test_build_commands succeed
        for expected_rel in (
            "svg/exhaust_manifolds/exhaust_manifolds_diagram.svg",
            "stl/exhaust_manifolds/driver_left.stl",
            "stl/valve_actuator_limiter/limiter.stl",
            "svg/valve_actuator_limiter/valve_actuator_limiter_diagram.svg",
        ):
            if ":diagram" in " ".join(cmd) and expected_rel.endswith("limiter.stl"):
                continue
            out_file = (tmp_path / "integration_build") / expected_rel
            out_file.parent.mkdir(parents=True, exist_ok=True)
            out_file.write_text("ok", encoding="utf-8")

        class _OkResult:
            returncode = 0
            stdout = ""
            stderr = ""

        return _OkResult()

    inst = TestSmoke()
    inst.build_dir = tmp_path / "integration_build"
    inst.build_dir.mkdir(parents=True, exist_ok=True)

    with unittest.mock.patch("subprocess.run", side_effect=fake_run):
        inst.test_build_commands()
        inst.test_config_commands()

    for cmd in dispatched_cmds:
        # Strip python executable
        cli_tail = cmd[1:]
        if cli_tail and cli_tail[0] == "tools/config.py":
            positional_targets = [
                arg
                for idx, arg in enumerate(cli_tail[1:], start=1)
                if not arg.startswith("-") and cli_tail[idx - 1] not in ("-e", "--env")
            ]
            assert len(positional_targets) >= 1, (
                f"Fast test_config_commands must scope tools/config.py to explicit targets (never unscoped SPH tune): {cli_tail}"
            )
            assert all("cat_fountain" not in t for t in positional_targets), (
                f"Fast test_config_commands must not invoke slow cat_fountain SPH simulation tune: {cli_tail}"
            )
        if cli_tail and cli_tail[0] == "tools/build.py":
            positional_targets = [
                arg
                for idx, arg in enumerate(cli_tail[1:], start=1)
                if not arg.startswith("-") and cli_tail[idx - 1] != "-out"
            ]
            assert len(positional_targets) >= 1, (
                f"Fast test_build_commands must scope tools/build.py to explicit targets: {cli_tail}"
            )

    # 4. Verify slow full-repository build & SPH config tune method carries @pytest.mark.slow
    slow_method = getattr(TestSmoke, "test_full_repository_build_and_simulation_tune", None)
    assert slow_method is not None, "TestSmoke must retain slow full-repo build & config tune test for nightly/release"
    marks = [m.name for m in getattr(slow_method, "pytestmark", [])]
    assert "slow" in marks, "test_full_repository_build_and_simulation_tune must be decorated with @pytest.mark.slow"


def test_regression_bug_mimic_sawfly_62_cold_scope_load_uses_extended_timeout(tmp_path: Path) -> None:
    """Verify BUG-MIMIC-SAWFLY-62: smoke /api/scope/load requests use extended cold-load timeout while fast routes stay at 30s."""
    tools_dir = WORKSPACE_ROOT / "tools"
    if str(tools_dir) not in sys.path:
        sys.path.insert(0, str(tools_dir))
    import smoke as smoke_mod
    from provider.scope.pipeline import ScopeGeometryPipeline

    assert smoke_mod.HTTP_TIMEOUT_SECONDS == 30.0
    assert smoke_mod.COLD_LOAD_HTTP_TIMEOUT_SECONDS >= 120.0
    assert smoke_mod.COLD_LOAD_HTTP_TIMEOUT_SECONDS > smoke_mod.HTTP_TIMEOUT_SECONDS

    observed_urlopen_timeouts: list[float] = []

    class _FakeResp:
        status = 200
        headers: dict[str, str] = {}

        def read(self) -> bytes:
            return b"ok"

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    def _fake_urlopen(_req, timeout: float):
        observed_urlopen_timeouts.append(timeout)
        return _FakeResp()

    with unittest.mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen):
        smoke_mod._http_get("http://127.0.0.1:1/fast")
        smoke_mod._http_get("http://127.0.0.1:1/cold", timeout=smoke_mod.COLD_LOAD_HTTP_TIMEOUT_SECONDS)

    assert observed_urlopen_timeouts == [
        smoke_mod.HTTP_TIMEOUT_SECONDS,
        smoke_mod.COLD_LOAD_HTTP_TIMEOUT_SECONDS,
    ]

    recorded_calls: list[tuple[str, float]] = []

    class _DummyServer:
        actual_port = 12345

        def __init__(self, **_kwargs) -> None:
            pass

        def serve_forever(self) -> None:
            pass

        def shutdown(self) -> None:
            pass

        def server_close(self) -> None:
            pass

    def _fake_http_get(url: str, timeout: float = smoke_mod.HTTP_TIMEOUT_SECONDS):
        recorded_calls.append((url, timeout))
        if "/api/scope/load?" in url and "mode=CAD" in url:
            body = json.dumps({"type": "data", "shapes": {"parts": [{"name": "bowl"}]}}).encode("utf-8")
            return 200, {"content-type": "application/json"}, body
        if "/api/scope/load?" in url and "mode=PCB" in url:
            body = json.dumps(
                {
                    "shapes": {"parts": [{"name": "pcb"}]},
                    "pcb_metadata": {
                        "render_version": ScopeGeometryPipeline.PCB_METADATA_RENDER_VERSION,
                        "pads": [{}] * smoke_mod.MIN_PCB_PAD_COUNT,
                    },
                }
            ).encode("utf-8")
            return 200, {"content-type": "application/json"}, body
        if "/api/scope/load?" in url and "mode=SIMULATE" in url:
            return 200, {"content-type": "application/json"}, json.dumps({"mode": "SIMULATE"}).encode("utf-8")
        if "/api/scope/projects" in url:
            return (
                200,
                {"content-type": "application/json"},
                json.dumps({"projects": [{"name": "cat_fountain"}]}).encode("utf-8"),
            )
        if "/js/scope/main.js" in url:
            return 200, {"content-type": "application/javascript"}, b"getRuntimeContext"
        if "three.module.js" in url:
            return 200, {"content-type": "application/javascript"}, b"WebGLRenderer"
        return 200, {"content-type": "text/html"}, b'<script id="app-boot-config"></script>/js/scope/main.js'

    class _DummyPipeline:
        PCB_METADATA_RENDER_VERSION = ScopeGeometryPipeline.PCB_METADATA_RENDER_VERSION

        def __init__(self, cache_dir: Path) -> None:
            self.cache_dir = cache_dir

    inst = smoke_mod.TestSmoke()
    inst.build_dir = tmp_path / "integration_build"
    inst.build_dir.mkdir(parents=True, exist_ok=True)
    with (
        unittest.mock.patch("provider.scope.server.ScopeServer", _DummyServer),
        unittest.mock.patch("provider.scope.pipeline.ScopeGeometryPipeline", _DummyPipeline),
        unittest.mock.patch.object(smoke_mod, "_http_get", side_effect=_fake_http_get),
    ):
        inst.test_scope_workstation_endpoints(tmp_path)

    cold_calls = [(u, t) for u, t in recorded_calls if "/api/scope/load?" in u]
    fast_calls = [(u, t) for u, t in recorded_calls if "/api/scope/load?" not in u]
    assert len(cold_calls) == 3
    assert len(fast_calls) == 4
    assert all(t == smoke_mod.COLD_LOAD_HTTP_TIMEOUT_SECONDS for _, t in cold_calls)
    assert all(t == smoke_mod.HTTP_TIMEOUT_SECONDS for _, t in fast_calls)
