#!/usr/bin/env python3
"""CLI entrypoint for Offline Local-LLM Documentation & Architecture Diff Review (`SHUB` / `XERXES`).

Usage:
  python tools/bot_review.py prefetch
  python tools/bot_review.py --check-docs
  python tools/bot_review.py --verify-hook
  python tools/bot_review.py --ci [--base <sha>] [--head <sha>] [--json-report bot_review.json]
  python tools/bot_review.py --rev working [--file path/to/file.py] [--no-cache]
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
from typing import List, Optional, Sequence

_tools_dir = Path(__file__).resolve().parent
_repo_dir = _tools_dir.parent
_dashboard_dir = _tools_dir / "dashboard"
if _dashboard_dir.is_dir() and str(_dashboard_dir) not in sys.path:
    sys.path.insert(0, str(_dashboard_dir))
if str(_tools_dir) not in sys.path:
    sys.path.insert(0, str(_tools_dir))
if str(_repo_dir) not in sys.path:
    sys.path.insert(0, str(_repo_dir))

from model.bot_review import resolve_bot_persona  # noqa: E402
from model.code_review import CommentModel, CommentStatus, ReviewSeverity  # noqa: E402
from provider.code_review.bot_reviewer import (  # noqa: E402
    BotDiffReviewer,
    DocumentationIndex,
    build_default_llm_backend,
    prefetch_default_model,
)


def _resolve_ci_revision(base_arg: Optional[str], head_arg: Optional[str]) -> str:
    """Resolve `<base>..<head>` diff range in GitHub Actions `pull_request` or `merge_group` events."""
    head_sha = (head_arg or os.environ.get("GITHUB_SHA") or "HEAD").strip()
    if base_arg and base_arg.strip():
        return f"{base_arg.strip()}..{head_sha}"

    event_path = os.environ.get("GITHUB_EVENT_PATH", "").strip()
    if event_path and Path(event_path).is_file():
        try:
            ev = json.loads(Path(event_path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            ev = {}
        if isinstance(ev, dict):
            pr_obj = ev.get("pull_request")
            if isinstance(pr_obj, dict):
                pr_base = pr_obj.get("base", {}).get("sha", "")
                pr_head = pr_obj.get("head", {}).get("sha", "") or head_sha
                if pr_base:
                    return f"{pr_base}..{pr_head}"
            mg_obj = ev.get("merge_group")
            if isinstance(mg_obj, dict):
                mg_base = mg_obj.get("base_sha", "")
                mg_head = mg_obj.get("head_sha", "") or head_sha
                if mg_base:
                    return f"{mg_base}..{mg_head}"

    env_base = os.environ.get("GITHUB_BASE_SHA", "").strip()
    if env_base:
        return f"{env_base}..{head_sha}"
    return "HEAD~1..HEAD"


def _emit_github_annotations_and_summary(
    bot_name: str,
    revision: str,
    findings: Sequence[CommentModel],
) -> None:
    """Emit GitHub Actions workflow annotations and `$GITHUB_STEP_SUMMARY` Markdown."""
    open_findings = [f for f in findings if f.status == CommentStatus.OPEN]
    for item in open_findings:
        level = "error" if item.severity == ReviewSeverity.MUST_FIX else "warning"
        clean_msg = item.body.replace("\n", " ")
        print(
            f"::{level} file={item.file_path},line={item.start_line},endLine={item.end_line},title={bot_name} {item.rule_id}::{clean_msg}"
        )

    summary_file = os.environ.get("GITHUB_STEP_SUMMARY", "").strip()
    if not summary_file:
        return

    md_lines: List[str] = [
        f"## 🤖 {bot_name} Offline Documentation & Architecture Diff Review",
        "",
        f"- **Revision**: `{revision}`",
        f"- **Open Findings**: `{len(open_findings)}`",
        "",
    ]
    if not open_findings:
        md_lines.append("All inspected diff hunks comply with `AGENTS.md` and `docs/*.md`.")
    else:
        for item in open_findings:
            md_lines.extend(
                [
                    f"### [{item.severity.value}] `{item.file_path}:L{item.start_line}-L{item.end_line}` (`{item.rule_id}`)",
                    "",
                    item.body,
                    "",
                ]
            )
            if item.suggested_patch.strip():
                md_lines.extend(
                    [
                        "```diff",
                        item.suggested_patch.strip(),
                        "```",
                        "",
                    ]
                )

    try:
        with open(summary_file, "a", encoding="utf-8") as handle:
            handle.write("\n".join(md_lines) + "\n")
    except OSError:
        return


def _print_console_report(
    bot_name: str,
    revision: str,
    findings: Sequence[CommentModel],
    cache_hits: int,
    llm_calls: int,
) -> None:
    """Print human-readable terminal report of `SHUB` / `XERXES` review results."""
    open_items = [c for c in findings if c.status == CommentStatus.OPEN]
    must_fix = [c for c in open_items if c.severity == ReviewSeverity.MUST_FIX]
    advisory = [c for c in open_items if c.severity != ReviewSeverity.MUST_FIX]

    stats_note = f"(cache hits: {cache_hits}, llm calls: {llm_calls})"
    if not open_items:
        print(f"   ✅ [{bot_name}] Diff compliance PASSED on {revision} {stats_note}")
        return

    for c in open_items:
        loc = (
            f"{c.file_path}:L{c.start_line}"
            if c.start_line == c.end_line
            else f"{c.file_path}:L{c.start_line}-L{c.end_line}"
        )
        print(f"\n   [{bot_name}] [{c.severity.value}] {loc} ({c.rule_id})")
        print(f"     {c.body}")
        if c.suggested_patch.strip():
            print("     Suggested patch:")
            for p_line in c.suggested_patch.strip().splitlines():
                print(f"       {p_line}")

    if must_fix:
        print(
            f"\n   ❌ [{bot_name}] Found {len(must_fix)} open MUST_FIX violation(s) "
            f"(+{len(advisory)} advisory) on {revision} {stats_note}."
        )
        print(
            "      Open 'python tools/forge.py' -> Code Review to Accept/Reject patches, "
            "or suppress with '# / // bot-review: ignore[RULE_ID]'."
        )
    else:
        print(
            f"\n   ℹ️  [{bot_name}] {len(advisory)} non-blocking PROPOSAL/NIT suggestion(s) "
            f"recorded in Code Review UI {stats_note}."
        )


def build_arg_parser() -> argparse.ArgumentParser:
    """Build CLI argument parser for `tools/bot_review.py`."""
    parser = argparse.ArgumentParser(
        prog="tools/bot_review.py",
        description="Offline local-LLM documentation & architecture diff reviewer (SHUB / XERXES).",
    )
    parser.add_argument(
        "command",
        nargs="?",
        default="run",
        choices=["run", "prefetch"],
        help="Optional subcommand ('prefetch' downloads/verifies offline GGUF weights).",
    )
    parser.add_argument(
        "--check-docs", action="store_true", help="Validate AGENTS.md & docs/*.md bot compatibility and exit."
    )
    parser.add_argument("--verify-hook", action="store_true", help="Run as pre-commit hook inside tools/verify.py.")
    parser.add_argument("--ci", action="store_true", help="Run in CI / merge_group mode with GitHub annotations.")
    parser.add_argument("--rev", default=None, help="Explicit git revision or <base>..<head> range to review.")
    parser.add_argument("--base", default=None, help="Base commit SHA for --ci diff range.")
    parser.add_argument("--head", default=None, help="Head commit SHA for --ci diff range.")
    parser.add_argument(
        "--file", dest="only_file", default=None, help="Restrict review to a single repository-relative file."
    )
    parser.add_argument("--no-cache", action="store_true", help="Bypass SQLite hunk evaluation cache.")
    parser.add_argument(
        "--no-persist", action="store_true", help="Do not write findings into code_review.sqlite / feedback/."
    )
    parser.add_argument("--json-report", default=None, help="Optional file path to write JSON run report.")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Execute `tools/bot_review.py` CLI workflow."""
    args = build_arg_parser().parse_args(argv)
    repo_root = _repo_dir.resolve()
    persona = resolve_bot_persona(repo_root)

    if args.command == "prefetch":
        model_path = prefetch_default_model()
        print(f"✅ [{persona.bot_name}] Offline model ready at: {model_path}")
        return 0

    doc_index = DocumentationIndex(repo_root)
    if doc_index.issues:
        print(f"❌ [{persona.bot_name}] Documentation bot-compatibility check FAILED:")
        for issue in doc_index.issues:
            print(f"   - {issue.doc_path}:L{issue.line_no}: {issue.message}")
        return 1

    if args.check_docs:
        print(
            f"✅ [{persona.bot_name}] Documentation bot-compatible: "
            f"{len(doc_index.enforceable_rules)} active enforceable rule sections across AGENTS.md & docs/*.md."
        )
        return 0

    backend = build_default_llm_backend(auto_prefetch=True)
    reviewer = BotDiffReviewer(
        repo_root=repo_root,
        backend=backend,
        persona=persona,
        use_cache=not args.no_cache,
    )

    if args.rev:
        target_rev: Optional[str] = args.rev
    elif args.ci:
        target_rev = _resolve_ci_revision(args.base, args.head)
    elif args.verify_hook:
        target_rev = reviewer.extractor.resolve_verify_target_revision()
    else:
        target_rev = "working"

    if not target_rev:
        print(f"   ✅ [{persona.bot_name}] Working tree clean on merged branch — skipping diff review.")
        return 0

    persist = not args.no_persist and not args.ci
    run_res = reviewer.review_revision(
        revision=target_rev,
        only_file=args.only_file,
        persist=persist,
    )

    if args.json_report:
        report_path = Path(args.json_report)
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(run_res.model_dump(mode="json"), indent=2), encoding="utf-8")

    if args.ci:
        _emit_github_annotations_and_summary(persona.bot_name, target_rev, run_res.findings)

    _print_console_report(
        bot_name=persona.bot_name,
        revision=target_rev,
        findings=run_res.findings,
        cache_hits=run_res.cache_hits,
        llm_calls=run_res.llm_calls,
    )

    return 1 if run_res.open_must_fix_count > 0 else 0


if __name__ == "__main__":
    sys.exit(main())
