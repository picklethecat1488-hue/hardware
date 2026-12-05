"""Fast pre-commit verification of documentation bot-compatibility and 100% rule fixture coverage."""

import difflib
from pathlib import Path
from typing import Dict, List
import yaml

from model.code_review import ReviewSeverity
from provider.code_review.bot_reviewer import (
    DiffExtractor,
    DocRuleMode,
    DocumentationIndex,
    resolve_bot_persona,
)

WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
FIXTURES_PATH = WORKSPACE_ROOT / "tests" / "resources" / "bot_rule_fixtures" / "rules.yaml"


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


def test_all_repo_documentation_is_bot_compatible() -> None:
    """Verify AGENTS.md and docs/*.md parse with zero compatibility issues under SHUB."""
    persona = resolve_bot_persona(WORKSPACE_ROOT)
    assert persona.bot_name == "SHUB"
    assert persona.bot_icon == "/static/bot-shub.svg"
    assert (WORKSPACE_ROOT / "js" / "static" / "bot-shub.svg").is_file()

    doc_index = DocumentationIndex(WORKSPACE_ROOT)
    assert doc_index.issues == [], "Documentation bot-compatibility issues detected:\n" + "\n".join(
        f"  {i.doc_path}:L{i.line_no}: {i.message}" for i in doc_index.issues
    )
    enforceable = doc_index.enforceable_rules
    assert len(enforceable) >= 20
    seen_ids = [r.rule_id for r in enforceable]
    assert len(seen_ids) == len(set(seen_ids)), "Duplicate enforceable rule_id detected"


def test_every_enforceable_rule_has_routable_automated_fixture() -> None:
    """Verify 100% bijection between enforceable doc rules and bot_rule_fixtures/rules.yaml."""
    assert FIXTURES_PATH.is_file(), f"Missing fixture file: {FIXTURES_PATH}"
    raw_yaml = yaml.safe_load(FIXTURES_PATH.read_text(encoding="utf-8"))
    entries: List[Dict[str, str]] = raw_yaml.get("fixtures", [])

    doc_index = DocumentationIndex(WORKSPACE_ROOT)
    enforceable_ids = {r.rule_id for r in doc_index.enforceable_rules}
    fixture_ids = [entry["rule_id"] for entry in entries]
    assert len(fixture_ids) == len(set(fixture_ids)), "Duplicate rule_id in rules.yaml"

    missing_fixtures = sorted(enforceable_ids - set(fixture_ids))
    stale_fixtures = sorted(set(fixture_ids) - enforceable_ids)
    assert not missing_fixtures, (
        f"Enforceable documentation rules missing test fixtures in {FIXTURES_PATH}: {missing_fixtures}"
    )
    assert not stale_fixtures, (
        f"Stale fixtures in {FIXTURES_PATH} do not match any active enforceable rule: {stale_fixtures}"
    )

    for entry in entries:
        rule_id = entry["rule_id"]
        file_path = entry["file_path"]
        base_content = entry["base_content"]
        bad_content = entry["bad_content"]
        good_content = entry["good_content"]
        assert bad_content.strip() != good_content.strip(), f"Identical bad/good content for {rule_id}"

        routed_ids = {r.rule_id for r in doc_index.route_rules_for_file(file_path)}
        assert rule_id in routed_ids, (
            f"DocumentationIndex.route_rules_for_file('{file_path}') routed {sorted(routed_ids)}, missing '{rule_id}'"
        )

        bad_diff = _synthesize_unified_diff(file_path, base_content, bad_content)
        _, bad_chunks = DiffExtractor.parse_unified_diff_into_chunks(
            raw_diff=bad_diff,
            line_loader=lambda _fp, txt=bad_content: txt.splitlines(),
            allow_excluded_paths=True,
        )
        assert len(bad_chunks) >= 1, f"Failed to extract bad diff chunks for {rule_id}"

        good_diff = _synthesize_unified_diff(file_path, base_content, good_content)
        _, good_chunks = DiffExtractor.parse_unified_diff_into_chunks(
            raw_diff=good_diff,
            line_loader=lambda _fp, txt=good_content: txt.splitlines(),
            allow_excluded_paths=True,
        )
        assert len(good_chunks) >= 1, f"Failed to extract good diff chunks for {rule_id}"


def test_documentation_directives_and_validation_guardrails(tmp_path: Path) -> None:
    """Verify doc-level directives (ignore-doc, disable, draft, workflow-only, severity, globs) and error checks."""
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir(parents=True)

    (tmp_path / "AGENTS.md").write_text(
        "# Workspace Rules\n\n"
        "## 1. Enforced Rule\n"
        "<!-- bot-review: id=AGENTS.CUSTOM_RULE severity=PROPOSAL paths=src/**/*.py exclude-paths=src/generated/** -->\n"
        "* Functions must validate inputs.\n\n"
        "## 2. Draft Rule Under Construction\n"
        '<!-- bot-review: status=draft reason="WIP RFC" -->\n'
        "* Future rule being drafted.\n\n"
        "## 3. Disabled Rule\n"
        '<!-- bot-review: disable reason="temporarily relaxed" -->\n'
        "* Disabled rule.\n\n"
        "## 4. Workflow Guide\n"
        "<!-- bot-review: workflow-only -->\n"
        "* Operational runbook.\n",
        encoding="utf-8",
    )
    (docs_dir / "ignored_guide.md").write_text(
        "<!-- bot-review: ignore-doc -->\n# Shipping Notes\nFree-form prose without H2 sections.\n",
        encoding="utf-8",
    )

    idx = DocumentationIndex(tmp_path)
    assert idx.issues == []
    enforceable = idx.enforceable_rules
    assert [r.rule_id for r in enforceable] == ["AGENTS.CUSTOM_RULE"]
    rule = enforceable[0]
    assert rule.severity_cap == ReviewSeverity.PROPOSAL
    assert rule.include_globs == ["src/**/*.py"]
    assert rule.exclude_globs == ["src/generated/**"]

    assert idx.get_rule("AGENTS.DRAFT_RULE_UNDER_CONSTRUCTION").mode == DocRuleMode.DRAFT
    assert idx.get_rule("AGENTS.DISABLED_RULE").mode == DocRuleMode.DISABLED
    assert idx.get_rule("AGENTS.WORKFLOW_GUIDE").mode == DocRuleMode.WORKFLOW_ONLY
    assert [r.rule_id for r in idx.route_rules_for_file("src/core/calc.py")] == ["AGENTS.CUSTOM_RULE"]
    assert idx.route_rules_for_file("src/generated/out.py") == []
    assert idx.route_rules_for_file("js/app.js") == []

    # Introduce malformed directive, duplicate ID, and unclosed fence -> verify issues reported
    # bot-review: ignore-file[AGENTS.DOCUMENTATION_JS_STYLE] -- synthetic markdown directive test fixtures
    (docs_dir / "broken.md").write_text(
        "# Broken Doc\n\n"
        "## 1. Duplicate ID\n"
        "<!-- bot-review: id=AGENTS.CUSTOM_RULE unknown_flag -->\n"
        "```python\n"
        "def unclosed():\n"
        "    return 1\n",
        encoding="utf-8",
    )
    bad_idx = DocumentationIndex(tmp_path)
    messages = "\n".join(i.message for i in bad_idx.issues)
    assert "Unknown bot-review directive flag 'unknown_flag'" in messages
    assert "Duplicate enforceable rule_id 'AGENTS.CUSTOM_RULE'" in messages
    assert "Unclosed fenced code block" in messages
