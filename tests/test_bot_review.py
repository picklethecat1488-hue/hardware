"""Behavioral unit and HTTP integration tests for offline SHUB bot diff review."""

import json
from pathlib import Path
import subprocess
import threading
from typing import List, Sequence
import urllib.request

from model.code_review import CommentModel, CommentStatus, ReviewSeverity, SuppressScope
from provider.code_review.bot_reviewer import (
    MAX_CONTEXT_CHARS_PER_CALL,
    MAX_HUNK_ADDED_LINES_PER_CHUNK,
    MAX_RULES_CHARS_PER_BATCH,
    BotDiffReviewer,
    BotReviewCache,
    DiffChunkModel,
    DiffExtractor,
    DocRuleMode,
    DocRuleSectionModel,
    DocumentationIndex,
    RawBotFindingModel,
    SuppressionInserter,
    SuppressionScanner,
    _partition_rule_batches,
)
from provider.code_review.markdown_exporter import MarkdownReviewExporter
from provider.code_review.server import ReviewServer
from provider.code_review.sqlite_store import SQLiteReviewStore


class _DeterministicRuleBackend:
    """Deterministic mock LLMReviewBackend for fast behavioral testing."""

    def __init__(self) -> None:
        """Initialize call counter."""
        self.calls = 0

    @property
    def backend_id(self) -> str:
        """Return mock backend identifier."""
        return "mock-deterministic-v1"

    def evaluate_chunk(
        self,
        *,
        bot_name: str,
        repo_name: str,
        chunk: DiffChunkModel,
        rules: Sequence[DocRuleSectionModel],
    ) -> List[RawBotFindingModel]:
        """Flag `except Exception: pass` against `AGENTS.CLEAN_CODE` with a suggested fix."""
        self.calls += 1
        rule_ids = {r.rule_id for r in rules}
        if "AGENTS.CLEAN_CODE" not in rule_ids:
            return []
        if "pass" not in chunk.numbered_context:
            return []
        target_line = chunk.end_line
        for raw_ln in chunk.numbered_context.splitlines():
            if raw_ln.startswith("L") and ": " in raw_ln and "pass" in raw_ln:
                prefix = raw_ln.split(":", 1)[0]
                target_line = int(prefix[1:])
                break
        return [
            RawBotFindingModel(
                rule_id="AGENTS.CLEAN_CODE",
                severity=ReviewSeverity.MUST_FIX,
                start_line=target_line,
                end_line=target_line,
                message="Silent exception swallowing (`pass`) is prohibited.",
                original_lines="        pass",
                replacement_lines='        raise RuntimeError("calculation failed")',
            )
        ]


def _init_temp_git_repo(repo_dir: Path) -> None:
    """Create an isolated temporary git repository with a baseline commit and AGENTS.md."""
    subprocess.run(["git", "init", "-b", "main"], cwd=str(repo_dir), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "User"], cwd=str(repo_dir), check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.email", "user@workspace"],
        cwd=str(repo_dir),
        check=True,
        capture_output=True,
    )
    (repo_dir / "AGENTS.md").write_text(
        "# Rules\n\n"
        "## 1. Clean Code\n"
        "<!-- bot-review: id=AGENTS.CLEAN_CODE -->\n"
        "* Never silently ignore exceptions with `try/except/pass`.\n",
        encoding="utf-8",
    )
    (repo_dir / "calc.py").write_text(
        '"""Calculator module."""\n\n\ndef compute(x: float) -> float:\n    """Return doubled value."""\n    return x * 2.0\n',
        encoding="utf-8",
    )
    subprocess.run(["git", "add", "AGENTS.md", "calc.py"], cwd=str(repo_dir), check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "chore: initial commit"], cwd=str(repo_dir), check=True, capture_output=True)


def test_suppression_scanner_and_inserter_scopes(tmp_path: Path) -> None:
    """Verify inline, file-wide, and doc-rule suppression pragma insertion & scanning."""
    py_file = tmp_path / "sample.py"
    py_file.write_text('"""Sample module."""\n\nx = 1\ny = 2\n', encoding="utf-8")
    py_comment = CommentModel(
        id="c1",
        file_path="sample.py",
        start_line=3,
        end_line=3,
        severity=ReviewSeverity.MUST_FIX,
        body="Violation",
        author="SHUB",
        rule_id="AGENTS.CLEAN_CODE",
        is_bot=True,
        created_at="2026-01-01T00:00:00Z",
    )
    SuppressionInserter.apply_suppression(
        repo_root=tmp_path,
        comment=py_comment,
        scope=SuppressScope.LINE,
        reason="intentional legacy",
    )
    sup = SuppressionScanner.parse_file_suppressions(py_file.read_text(encoding="utf-8").splitlines())
    assert SuppressionScanner.is_suppressed(sup, "AGENTS.CLEAN_CODE", 4, 4)
    assert not SuppressionScanner.is_suppressed(sup, "AGENTS.OTHER_RULE", 4, 4)

    js_file = tmp_path / "whole_file.js"
    js_file.write_text("export const VALUE = 1;\n", encoding="utf-8")
    js_comment = CommentModel(
        id="c2",
        file_path="whole_file.js",
        start_line=1,
        end_line=1,
        severity=ReviewSeverity.MUST_FIX,
        body="Violation",
        author="SHUB",
        rule_id="JS_STYLE.ZERO_GLOBALS",
        is_bot=True,
        created_at="2026-01-01T00:00:00Z",
    )
    SuppressionInserter.apply_suppression(
        repo_root=tmp_path,
        comment=js_comment,
        scope=SuppressScope.FILE,
        reason="bootstrap shim",
    )
    js_sup = SuppressionScanner.parse_file_suppressions(js_file.read_text(encoding="utf-8").splitlines())
    assert SuppressionScanner.is_suppressed(js_sup, "JS_STYLE.ZERO_GLOBALS", 2, 2)

    (tmp_path / "AGENTS.md").write_text(
        "# Rules\n\n## 1. Strict Rule\n<!-- bot-review: id=AGENTS.STRICT_RULE -->\n* Enforce strict rule.\n",
        encoding="utf-8",
    )
    doc_idx_before = DocumentationIndex(tmp_path)
    assert len(doc_idx_before.enforceable_rules) == 1
    doc_comment = CommentModel(
        id="c3",
        file_path="sample.py",
        start_line=1,
        end_line=1,
        severity=ReviewSeverity.MUST_FIX,
        body="Violation",
        author="SHUB",
        rule_id="AGENTS.STRICT_RULE",
        doc_path="AGENTS.md",
        is_bot=True,
        created_at="2026-01-01T00:00:00Z",
    )
    SuppressionInserter.apply_suppression(
        repo_root=tmp_path,
        comment=doc_comment,
        scope=SuppressScope.DOC_RULE,
        reason="relaxing while migrating",
        doc_index=doc_idx_before,
    )
    doc_idx_after = DocumentationIndex(tmp_path)
    assert doc_idx_after.issues == []
    assert doc_idx_after.enforceable_rules == []
    assert doc_idx_after.get_rule("AGENTS.STRICT_RULE").mode == DocRuleMode.DISABLED


def test_bot_reviewer_caching_rejection_and_patch_amend(tmp_path: Path) -> None:
    """Verify hunk caching, persistent REJECTED fingerprint dismissal, CR*.md roundtrip, and Accept & Amend."""
    _init_temp_git_repo(tmp_path)

    (tmp_path / "calc.py").write_text(
        '"""Calculator module."""\n\n\n'
        "def compute(x: float) -> float:\n"
        '    """Return reciprocal."""\n'
        "    try:\n"
        "        return 1.0 / x\n"
        "    except Exception:\n"
        "        pass\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "add", "calc.py"], cwd=str(tmp_path), check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "feat: add reciprocal"], cwd=str(tmp_path), check=True, capture_output=True)
    head_before = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=str(tmp_path), check=True, capture_output=True, text=True
    ).stdout.strip()

    backend = _DeterministicRuleBackend()
    cache = BotReviewCache(tmp_path / "build" / "bot_review_cache.sqlite")
    sqlite_file = tmp_path / "build" / "code_review.sqlite"
    store = SQLiteReviewStore(sqlite_file)
    reviewer = BotDiffReviewer(
        repo_root=tmp_path,
        backend=backend,
        cache=cache,
        review_store=store,
        feedback_dir=tmp_path / "feedback",
        use_cache=True,
    )

    first_run = reviewer.review_revision(revision=head_before, persist=True)
    assert first_run.bot_name == "SHUB"
    assert first_run.llm_calls == 1
    assert first_run.open_must_fix_count == 1
    assert len(first_run.findings) == 1
    finding = first_run.findings[0]
    assert finding.is_bot is True
    assert finding.rule_id == "AGENTS.CLEAN_CODE"
    assert "-        pass" in finding.suggested_patch
    assert '+        raise RuntimeError("calculation failed")' in finding.suggested_patch

    # Second run hits SQLite hunk cache without invoking backend again
    second_run = reviewer.review_revision(revision=head_before, persist=True)
    assert second_run.cache_hits == 1
    assert second_run.llm_calls == 0
    assert second_run.open_must_fix_count == 1

    # Verify MarkdownReviewExporter round-trips bot metadata and suggested_patch
    exporter = MarkdownReviewExporter(tmp_path)
    cr_commit_file = tmp_path / "feedback" / f"CR_{head_before}.md"
    assert cr_commit_file.is_file()
    parsed_session = exporter.parse_markdown_text(cr_commit_file.read_text(encoding="utf-8"))
    assert parsed_session is not None
    assert len(parsed_session.comments) == 1
    assert parsed_session.comments[0].rule_id == "AGENTS.CLEAN_CODE"
    assert "raise RuntimeError" in parsed_session.comments[0].suggested_patch

    # Apply suggested patch with amend=True via headless ReviewServer
    srv = ReviewServer(
        repo_root=tmp_path,
        port=0,
        revisions=[head_before],
        sqlite_file=sqlite_file,
        feedback_dir=tmp_path / "feedback",
        bind_and_activate=False,
        bot_backend=backend,
    )
    apply_res = srv.apply_comment_patches(comment_ids=[finding.id], amend=True)
    assert apply_res["status"] == "ok"
    assert "calc.py" in apply_res["modified_files"]
    assert apply_res["amended_commit"] != ""
    assert apply_res["amended_commit"] != head_before
    updated_src = (tmp_path / "calc.py").read_text(encoding="utf-8")
    assert 'raise RuntimeError("calculation failed")' in updated_src
    assert "        pass" not in updated_src

    # Verify REJECTED fingerprint persistence across runs
    (tmp_path / "calc.py").write_text(
        '"""Calculator module."""\n\n\n'
        "def compute(x: float) -> float:\n"
        '    """Return reciprocal."""\n'
        "    try:\n"
        "        return 1.0 / x\n"
        "    except Exception:\n"
        "        pass\n",
        encoding="utf-8",
    )
    work_run = reviewer.review_revision(revision="working", persist=True)
    assert work_run.open_must_fix_count == 1
    work_cid = work_run.findings[0].id
    srv.update_comment_status(work_cid, CommentStatus.REJECTED, notes="intentional test case")

    after_reject = reviewer.review_revision(revision="working", persist=True)
    assert after_reject.open_must_fix_count == 0
    assert after_reject.suppressed_count >= 1


def test_review_server_bot_http_endpoints(tmp_path: Path) -> None:
    """Verify /api/review/bot_run, /api/review/merge_check, and /api/comment/suppress over HTTP."""
    _init_temp_git_repo(tmp_path)
    (tmp_path / "calc.py").write_text(
        '"""Calculator module."""\n\n\n'
        "def compute(x: float) -> float:\n"
        '    """Return reciprocal."""\n'
        "    try:\n"
        "        return 1.0 / x\n"
        "    except Exception:\n"
        "        pass\n",
        encoding="utf-8",
    )

    review_srv = ReviewServer(
        repo_root=tmp_path,
        port=0,
        revisions=["working"],
        sqlite_file=tmp_path / "build" / "code_review.sqlite",
        feedback_dir=tmp_path / "feedback",
        bind_and_activate=True,
        bot_backend=_DeterministicRuleBackend(),
    )
    port = review_srv.actual_port
    thread = threading.Thread(target=review_srv.serve_forever, daemon=True)
    thread.start()

    try:
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/review/bot_run",
            data=json.dumps({"commit": "working"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            bot_data = json.loads(resp.read().decode("utf-8"))
        assert bot_data["status"] == "ok"
        assert bot_data["bot_name"] == "SHUB"
        assert bot_data["open_must_fix_count"] == 1
        assert bot_data["findings_count"] == 1
        cid = bot_data["findings"][0]["id"]

        with urllib.request.urlopen(
            f"http://127.0.0.1:{port}/api/review/merge_check?revisions=working", timeout=10
        ) as resp:
            mc_before = json.loads(resp.read().decode("utf-8"))
        assert mc_before["merge_ready"] is False
        assert mc_before["blocking_count"] == 1

        sup_req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/comment/suppress",
            data=json.dumps({"id": cid, "scope": "LINE", "reason": "offline override"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(sup_req, timeout=10) as resp:
            sup_data = json.loads(resp.read().decode("utf-8"))
        assert sup_data["status"] == "ok"
        assert sup_data["modified_file"] == "calc.py"
        assert "bot-review: ignore[AGENTS.CLEAN_CODE]" in (tmp_path / "calc.py").read_text(encoding="utf-8")

        with urllib.request.urlopen(
            f"http://127.0.0.1:{port}/api/review/merge_check?revisions=working", timeout=10
        ) as resp:
            mc_after = json.loads(resp.read().decode("utf-8"))
        assert mc_after["merge_ready"] is True
        assert mc_after["blocking_count"] == 0
    finally:
        review_srv.shutdown()
        review_srv.server_close()


def test_large_hunk_and_rule_batching_bounds_context() -> None:
    """Verify oversized diff hunks and large multi-rule sets split cleanly within context limits."""
    lines = [f"VALUE_{idx}: int = {idx}" for idx in range(210)]
    raw_diff = (
        "diff --git a/provider/large_mod.py b/provider/large_mod.py\n"
        "--- a/provider/large_mod.py\n"
        "+++ b/provider/large_mod.py\n"
        "@@ -0,0 +1,210 @@\n" + "\n".join(f"+{ln}" for ln in lines)
    )
    file_map = {"provider/large_mod.py": lines}
    _, chunks = DiffExtractor.parse_unified_diff_into_chunks(
        raw_diff=raw_diff,
        line_loader=file_map.get,
    )
    assert len(chunks) == 2
    for chunk in chunks:
        assert len(chunk.added_lines) <= MAX_HUNK_ADDED_LINES_PER_CHUNK
        assert len(chunk.numbered_context) <= MAX_CONTEXT_CHARS_PER_CALL

    synth_rule_chars = 900
    synth_batch_cap = 2500
    synth_rules = [
        DocRuleSectionModel(
            doc_path="AGENTS.md",
            rule_id=f"AGENTS.RULE_{idx}",
            heading=f"Rule {idx}",
            heading_line=idx + 1,
            content="X" * synth_rule_chars,
            mode=DocRuleMode.ENFORCE,
            severity_cap=None,
            include_globs=[],
            exclude_globs=[],
            sha256=f"{idx:016x}",
        )
        for idx in range(4)
    ]
    batches = _partition_rule_batches(synth_rules, max_chars=synth_batch_cap)
    assert len(batches) >= 2
    for batch in batches:
        total_chars = sum(len(r.rule_id) + len(r.content) + 40 for r in batch)
        assert total_chars <= synth_batch_cap
    assert synth_batch_cap <= MAX_RULES_CHARS_PER_BATCH
