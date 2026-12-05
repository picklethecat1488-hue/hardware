"""Slow automated per-rule SHUB LLM compliance test suite (`@pytest.mark.slow`).

Executes real local quantized GGUF (`qwen2.5-coder-3b-instruct-q4_k_m.gguf`) inference
against `(bad_diff, good_diff, suppressed_diff)` for every active enforceable rule in
`AGENTS.md` and `docs/*.md`, verifying rule detection, patch synthesis, zero false
positives on compliant diffs, and pragma suppression.
"""

import difflib
from pathlib import Path
from typing import Dict, List
import pytest
import yaml

from provider.code_review.bot_reviewer import (
    BotDiffReviewer,
    BotReviewCache,
    DiffExtractor,
    LlamaCppBackend,
    PatchApplier,
    SuppressionInserter,
    prefetch_default_model,
)
from provider.code_review.sqlite_store import SQLiteReviewStore

WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
FIXTURES_PATH = WORKSPACE_ROOT / "tests" / "resources" / "bot_rule_fixtures" / "rules.yaml"


def _load_rule_fixtures() -> List[Dict[str, str]]:
    """Load all per-rule `(bad, good)` fixtures from `rules.yaml`."""
    raw = yaml.safe_load(FIXTURES_PATH.read_text(encoding="utf-8"))
    return list(raw.get("fixtures", []))


def _synthesize_unified_diff(file_path: str, base_text: str, new_text: str) -> str:
    """Build a standard git-style unified diff between `base_text` and `new_text`."""
    diff_lines = list(
        difflib.unified_diff(
            base_text.splitlines(),
            new_text.splitlines(),
            fromfile=f"a/{file_path}",
            tofile=f"b/{file_path}",
            lineterm="",
            n=3,
        )
    )
    return f"diff --git a/{file_path} b/{file_path}\n" + "\n".join(diff_lines) + "\n"


@pytest.fixture(scope="module")
def shared_llama_backend() -> LlamaCppBackend:
    """Load the cached local GGUF model once across all parameterized rule tests."""
    model_path = prefetch_default_model()
    return LlamaCppBackend(model_path=model_path)


_ALL_FIXTURES = _load_rule_fixtures()


@pytest.mark.slow
@pytest.mark.parametrize(
    "fixture_entry",
    _ALL_FIXTURES,
    ids=[entry["rule_id"] for entry in _ALL_FIXTURES],
)
def test_shub_enforces_rule_automatically(
    fixture_entry: Dict[str, str],
    shared_llama_backend: LlamaCppBackend,
    tmp_path: Path,
) -> None:
    """Verify SHUB flags `bad_content`, passes `good_content`, and honors file suppressions."""
    rule_id = fixture_entry["rule_id"]
    file_path = fixture_entry["file_path"]
    base_content = fixture_entry["base_content"]
    bad_content = fixture_entry["bad_content"]
    good_content = fixture_entry["good_content"]

    reviewer = BotDiffReviewer(
        repo_root=WORKSPACE_ROOT,
        backend=shared_llama_backend,
        cache=BotReviewCache(tmp_path / "bot_cache.sqlite"),
        review_store=SQLiteReviewStore(tmp_path / "review.sqlite"),
        feedback_dir=tmp_path / "feedback",
        use_cache=False,
    )

    # 1. Bad diff MUST trigger a finding on this rule_id
    bad_diff = _synthesize_unified_diff(file_path, base_content, bad_content)
    bad_map, bad_chunks = DiffExtractor.parse_unified_diff_into_chunks(
        raw_diff=bad_diff,
        line_loader=lambda _fp: bad_content.splitlines(),
        allow_excluded_paths=True,
    )
    bad_res = reviewer.evaluate_chunks(
        revision="test_bad",
        file_lines_map=bad_map,
        chunks=bad_chunks,
        rule_ids=[rule_id],
    )
    matched_bad = [f for f in bad_res.findings if f.rule_id == rule_id]
    assert len(matched_bad) >= 1, (
        f"SHUB failed to flag intentional violation of {rule_id} on {file_path}.\nDiff:\n{bad_diff}"
    )

    # Verify any synthesized suggested_patch applies cleanly via PatchApplier
    for finding in matched_bad:
        if finding.suggested_patch.strip():
            scratch_file = tmp_path / "patch_verify" / file_path
            scratch_file.parent.mkdir(parents=True, exist_ok=True)
            scratch_file.write_text(bad_content, encoding="utf-8")
            PatchApplier.apply_unified_patch(
                repo_root=tmp_path / "patch_verify",
                file_path=file_path,
                unified_patch=finding.suggested_patch,
            )
            assert scratch_file.read_text(encoding="utf-8") != bad_content

    # 2. Good diff MUST produce zero MUST_FIX violations
    good_diff = _synthesize_unified_diff(file_path, base_content, good_content)
    good_map, good_chunks = DiffExtractor.parse_unified_diff_into_chunks(
        raw_diff=good_diff,
        line_loader=lambda _fp: good_content.splitlines(),
        allow_excluded_paths=True,
    )
    good_res = reviewer.evaluate_chunks(
        revision="test_good",
        file_lines_map=good_map,
        chunks=good_chunks,
        rule_ids=[rule_id],
    )
    assert good_res.open_must_fix_count == 0, (
        f"SHUB emitted false-positive MUST_FIX on compliant {rule_id} fixture ({file_path}): "
        f"{[f.body for f in good_res.findings]}"
    )

    # 3. File-level pragma suppression on bad_content MUST suppress all findings
    pragma = SuppressionInserter.format_source_pragma(file_path, "ignore-file", rule_id, "automated test suppression")
    suppressed_content = f"{pragma}\n{bad_content}"
    sup_diff = _synthesize_unified_diff(file_path, base_content, suppressed_content)
    sup_map, sup_chunks = DiffExtractor.parse_unified_diff_into_chunks(
        raw_diff=sup_diff,
        line_loader=lambda _fp: suppressed_content.splitlines(),
        allow_excluded_paths=True,
    )
    sup_res = reviewer.evaluate_chunks(
        revision="test_suppressed",
        file_lines_map=sup_map,
        chunks=sup_chunks,
        rule_ids=[rule_id],
    )
    assert sup_res.open_must_fix_count == 0
    assert sup_res.suppressed_count >= 1
