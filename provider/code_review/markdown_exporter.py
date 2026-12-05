"""Markdown export engine for code review findings and feedback.

Converts review session states, line comments, bot patch suggestions, and file
annotations into a GitHub-flavored Markdown document (CR.md) with clickable links,
code snippets, severity badges, and action checklists.
"""

from datetime import datetime, timezone
import json
from pathlib import Path
import re
from typing import Dict, List, Optional, Set, Tuple
import uuid as uuid_pkg

from model.code_review import (
    NON_OPEN_COMMENT_STATUSES,
    CommentModel,
    CommentStatus,
    FileReviewStatus,
    ReviewSessionModel,
    ReviewSeverity,
)
from provider.sanitizer import elide_personal_info
from provider.vcs.git_engine import is_file_ignored

BOT_AUTHORS: Tuple[str, ...] = ("SHUB", "XERXES")

SUGGESTED_PATCH_BLOCK_RE: re.Pattern[str] = re.compile(
    r"(?:\n|^)\*\*Suggested Patch\*\*:\s*\n```diff\n(.*?)\n```",
    re.DOTALL,
)


class MarkdownReviewExporter:
    """Serializes review sessions to GitHub-flavored Markdown and JSON."""

    def __init__(self, repo_root: Path) -> None:
        """Initialize exporter with repository root path.

        Args:
            repo_root: Base path of git repository for absolute file links.
        """
        self.repo_root = repo_root

    @staticmethod
    def _is_content_unchanged(disk_content: str, new_content: str) -> bool:
        """Check if review markdown content is unchanged, ignoring volatile Review Date."""
        if disk_content == new_content:
            return True
        date_pattern = r"\|\s*\*\*Review Date\*\*\s*\|\s*`[^`]*`\s*\|"
        disk_normalized = re.sub(date_pattern, "", disk_content).strip()
        new_normalized = re.sub(date_pattern, "", new_content).strip()
        return disk_normalized == new_normalized

    def export_markdown(
        self,
        session: ReviewSessionModel,
        output_path: Path,
        total_repo_files: int = 0,
    ) -> Path:
        """Generate and save CR.md markdown report.

        Args:
            session: Active review session state.
            output_path: Destination path for CR.md file.
            total_repo_files: Total changed files count.

        Returns:
            Resolved Path where markdown was saved.
        """
        output_path.parent.mkdir(parents=True, exist_ok=True)
        if output_path.exists():
            try:
                disk_content = output_path.read_text(encoding="utf-8")
                date_m = re.search(r"\|\s*\*\*Review Date\*\*\s*\|\s*`([^`]+)`\s*\|", disk_content)
                if date_m and not session.created_at:
                    session.created_at = date_m.group(1).strip()
                if total_repo_files == 0:
                    prog_m = re.search(r"\|\s*\*\*Review Progress\*\*\s*\|\s*`\d+/(\d+)\s+files", disk_content)
                    if prog_m:
                        total_repo_files = int(prog_m.group(1))
                md_text = elide_personal_info(self.render_markdown(session, total_repo_files=total_repo_files))
                if self._is_content_unchanged(disk_content, md_text):
                    return output_path
            except OSError:
                md_text = ""

        md_text = elide_personal_info(self.render_markdown(session, total_repo_files=total_repo_files))
        output_path.write_text(md_text, encoding="utf-8")
        return output_path

    @staticmethod
    def _format_review_timestamp(raw_date: str) -> str:
        """Normalize an ISO or UTC timestamp string without catching generic logic exceptions."""
        cleaned = raw_date.strip()
        if "UTC" in cleaned:
            return cleaned
        iso_candidate = cleaned.replace("Z", "+00:00")
        if re.match(r"^\d{4}-\d{2}-\d{2}[T ]", iso_candidate):
            dt = datetime.fromisoformat(iso_candidate)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        return cleaned

    def render_markdown(self, session: ReviewSessionModel, total_repo_files: int = 0) -> str:
        """Render review session to a structured Markdown string.

        Args:
            session: Active review session model.
            total_repo_files: Total count of changed files.

        Returns:
            Formatted Markdown document string.
        """
        if session.created_at and session.created_at.strip():
            now_str = self._format_review_timestamp(session.created_at)
        else:
            now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
            session.created_at = now_str

        revisions_str = ", ".join(session.revisions) if session.revisions else "Working Tree / HEAD"

        severity_counts = session.count_by_severity()
        reviewed_count = sum(1 for f in session.files.values() if f.status == FileReviewStatus.REVIEWED)
        total_files = max(total_repo_files, len(session.files), 1)
        progress_pct = int((reviewed_count / total_files) * 100)

        lines: List[str] = [
            f"# Code Review Report: {session.title}",
            "",
            "> Automated code review log and findings generated via Quake Code Review Engine.",
            "",
            "## Review Overview",
            "",
            "| Metric | Details |",
            "| :--- | :--- |",
            f"| **Review Date** | `{now_str}` |",
            f"| **Revisions** | `{revisions_str}` |",
            f"| **Overall Verdict** | **`{session.verdict.value}`** |",
            f"| **Review Progress** | `{reviewed_count}/{total_files} files reviewed ({progress_pct}%)` |",
            f"| **Total Comments** | `{len(session.comments)} findings` |",
            "",
        ]

        if session.summary.strip():
            lines.extend(
                [
                    "## Executive Summary",
                    "",
                    session.summary.strip(),
                    "",
                ]
            )

        if session.commit_history:
            lines.extend(
                [
                    "## Commit Updates & History",
                    "",
                    "| Action | Original Commit | Current Commit | Timestamp | Notes |",
                    "| :--- | :--- | :--- | :--- | :--- |",
                ]
            )
            for upd in session.commit_history:
                lines.append(
                    f"| `{upd.action}` | `{upd.original_commit}` | `{upd.current_commit}` | `{upd.timestamp}` | {upd.notes or '_None_'} |"
                )
            lines.append("")

        lines.extend(
            [
                "## Findings by Severity",
                "",
                "| Severity | Count | Meaning |",
                "| :--- | :---: | :--- |",
                f"| **[MUST FIX]** | {severity_counts.get(ReviewSeverity.MUST_FIX.value, 0)} | Must be resolved before merge; bugs, defects, or safety regressions. |",
                f"| **[PROPOSAL]** | {severity_counts.get(ReviewSeverity.PROPOSAL.value, 0)} | Architecture ideas, design proposals, or optional enhancements. |",
                f"| **[NIT]** | {severity_counts.get(ReviewSeverity.NIT.value, 0)} | Minor formatting, naming, or cosmetic cleanups. |",
                "",
            ]
        )

        comments_by_file: Dict[str, List[CommentModel]] = {}
        for comment in session.comments:
            comments_by_file.setdefault(comment.file_path, []).append(comment)

        all_file_paths = [
            fp
            for fp in sorted(set(list(session.files.keys()) + list(comments_by_file.keys())))
            if not is_file_ignored(fp)
        ]

        lines.extend(
            [
                "## File-by-File Review Findings",
                "",
            ]
        )

        if not all_file_paths:
            lines.extend(["*No files marked or commented on in this review session.*", ""])
        else:
            for file_path in all_file_paths:
                file_state = session.files.get(file_path)
                file_status = file_state.status.value if file_state else FileReviewStatus.PENDING.value
                file_notes = file_state.notes if file_state and file_state.notes else ""

                abs_file_url = f"file://{(self.repo_root / file_path).resolve()}"
                status_badge = "✅ `REVIEWED`" if file_status == "REVIEWED" else "⏳ `PENDING`"

                lines.extend(
                    [
                        f"### [`{file_path}`]({abs_file_url}) — {status_badge}",
                        "",
                    ]
                )

                if file_notes:
                    lines.extend([f"**File Notes**: {file_notes}", ""])

                file_comments = comments_by_file.get(file_path, [])
                if not file_comments:
                    lines.extend(["*No inline comments on this file.*", ""])
                    continue

                for comment in file_comments:
                    sev = comment.severity.value.replace("_", " ")
                    start = comment.start_line
                    end = comment.end_line
                    line_range_str = f"L{start}" if start == end else f"L{start}-L{end}"
                    line_url = f"{abs_file_url}#{line_range_str}"
                    eff_status = comment.status
                    if comment.resolved and eff_status == CommentStatus.OPEN:
                        eff_status = CommentStatus.RESOLVED
                    elif not comment.resolved and eff_status in NON_OPEN_COMMENT_STATUSES:
                        eff_status = CommentStatus.OPEN

                    lines.extend(
                        [
                            f"#### **[{sev}]** [{file_path}:{line_range_str}]({line_url})",
                            f"<!-- comment-uuid: {comment.uuid} -->",
                        ]
                    )
                    if comment.commit:
                        lines.append(f"<!-- comment-commit: {comment.commit} -->")
                    if eff_status != CommentStatus.OPEN:
                        lines.append(f"<!-- comment-status: {eff_status.value} -->")
                    if comment.is_bot:
                        lines.append("<!-- comment-bot: true -->")
                    if comment.rule_id:
                        lines.append(f"<!-- comment-rule: {comment.rule_id} -->")
                    if comment.doc_path:
                        lines.append(f"<!-- comment-doc: {comment.doc_path} -->")
                    if comment.bot_fingerprint:
                        lines.append(f"<!-- comment-bot-fingerprint: {comment.bot_fingerprint} -->")
                    lines.append("")

                    if comment.code_snippet.strip():
                        lang = self._detect_language(file_path)
                        lines.extend(
                            [
                                f"```{lang}",
                                comment.code_snippet.strip(),
                                "```",
                                "",
                            ]
                        )

                    lines.extend(
                        [
                            f"> **Reviewer ({comment.author})**: {self._format_file_references(comment.body)}",
                            "",
                        ]
                    )
                    if comment.suggested_patch.strip():
                        lines.extend(
                            [
                                "**Suggested Patch**:",
                                "```diff",
                                comment.suggested_patch.strip(),
                                "```",
                                "",
                            ]
                        )
                    if comment.resolution_notes.strip():
                        lines.extend(
                            [
                                f"> **Resolution**: {self._format_file_references(comment.resolution_notes.strip())}",
                                "",
                            ]
                        )

        lines.extend(
            [
                "## Action Items Checklist",
                "",
            ]
        )

        action_comments = [
            c for c in session.comments if c.severity in [ReviewSeverity.MUST_FIX, ReviewSeverity.PROPOSAL]
        ]
        if not action_comments:
            lines.extend(["*No blocker or major action items remaining.*", ""])
        else:
            for comment in action_comments:
                start = comment.start_line
                end = comment.end_line
                line_range_str = f"L{start}" if start == end else f"L{start}-L{end}"
                abs_file_url = f"file://{(self.repo_root / comment.file_path).resolve()}#{line_range_str}"
                eff_status = comment.status
                if comment.resolved and eff_status == CommentStatus.OPEN:
                    eff_status = CommentStatus.RESOLVED
                elif not comment.resolved and eff_status in NON_OPEN_COMMENT_STATUSES:
                    eff_status = CommentStatus.OPEN
                checked = "x" if eff_status in NON_OPEN_COMMENT_STATUSES else " "
                summary_snippet = comment.body.splitlines()[0] if comment.body else "Review item"
                summary_formatted = self._format_file_references(summary_snippet)
                sev_tag = comment.severity.value.replace("_", " ")
                lines.append(
                    f"- [{checked}] **[{sev_tag}]** [`{comment.file_path}:{line_range_str}`]({abs_file_url}): {summary_formatted} <!-- uuid:{comment.uuid} -->"
                )
            lines.append("")

        return elide_personal_info("\n".join(lines))

    def _detect_language(self, file_path: str) -> str:
        """Infer markdown code block language from file extension."""
        suffix = Path(file_path).suffix.lower()
        match suffix:
            case ".py":
                return "python"
            case ".rs":
                return "rust"
            case ".toml":
                return "toml"
            case ".yaml" | ".yml":
                return "yaml"
            case ".json":
                return "json"
            case ".md":
                return "markdown"
            case ".sh" | ".bash" | ".zsh":
                return "bash"
            case ".html" | ".htm" | ".j2":
                return "html"
            case ".css":
                return "css"
            case ".js" | ".mjs":
                return "javascript"
            case ".ts":
                return "typescript"
            case ".c" | ".h":
                return "c"
            case ".cpp" | ".hpp" | ".cc":
                return "cpp"
            case _:
                return ""

    def _format_file_references(self, text: str) -> str:
        """Parse @file/path:line and @[file/path] references into clickable markdown file links."""
        if not text:
            return ""

        def _resolve_link(raw_ref: str) -> str:
            raw_ref = raw_ref.strip()
            line_anchor = ""
            file_part = raw_ref
            if ":" in raw_ref:
                file_part, line_part = raw_ref.split(":", 1)
                line_part = line_part.lstrip("L")
                line_anchor = f"#L{line_part}"

            p = Path(file_part)
            if p.is_absolute():
                abs_url = f"file://{p.resolve()}{line_anchor}"
            else:
                abs_url = f"file://{(self.repo_root / p).resolve()}{line_anchor}"

            return f"[`@{raw_ref}`]({abs_url})"

        pattern = re.compile(r"(@\[([^\]]+)\]|(?:^|(?<=\s))@([a-zA-Z0-9_./\\-]+(?::L?\d+(?:-L?\d+)?)?))")

        def _replacer(match: re.Match[str]) -> str:
            bracketed = match.group(2)
            plain = match.group(3)
            trailing_punct = ""
            if plain:
                m_punct = re.search(r"[.,;:!?)]+$", plain)
                if m_punct:
                    trailing_punct = m_punct.group(0)
                    plain = plain[: -len(trailing_punct)]

            raw_ref = bracketed or plain
            if not raw_ref:
                return match.group(0)
            if plain and not any(c in plain for c in ["/", ".", ":"]):
                return match.group(0)
            return _resolve_link(raw_ref) + trailing_punct

        return pattern.sub(_replacer, text)

    def save_session_json(self, session: ReviewSessionModel, path: Path) -> None:
        """Serialize review session state to JSON file."""
        path.parent.mkdir(parents=True, exist_ok=True)
        session.updated_at = datetime.now(timezone.utc).isoformat()
        payload = session.model_dump(mode="json")
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def load_session_json(self, path: Path) -> Optional[ReviewSessionModel]:
        """Deserialize review session state from JSON file if present."""
        if not path.exists() or not path.is_file():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        return ReviewSessionModel.model_validate(data)

    @staticmethod
    def _resolve_severity(sev_str: str) -> ReviewSeverity:
        """Resolve `ReviewSeverity` enum value cleanly."""
        for candidate in ReviewSeverity:
            if candidate.value == sev_str:
                return candidate
        return ReviewSeverity.MUST_FIX

    @staticmethod
    def _resolve_status(status_str: str) -> Optional[CommentStatus]:
        """Resolve `CommentStatus` enum value cleanly."""
        for candidate in CommentStatus:
            if candidate.value == status_str:
                return candidate
        return None

    def parse_markdown_text(self, content: str) -> ReviewSessionModel:
        """Parse raw CR.md or CR_<commit>.md text content into a ReviewSessionModel.

        Args:
            content: Raw Markdown string.

        Returns:
            ReviewSessionModel populated with parsed comments.
        """
        title_m = re.search(r"^#\s+Code Review Report:\s*(.*?)$", content, re.MULTILINE)
        title = title_m.group(1).strip() if title_m else "Code Review"

        date_m = re.search(r"\|\s*\*\*Review Date\*\*\s*\|\s*`([^`]+)`\s*\|", content)
        created_at = date_m.group(1).strip() if date_m else ""

        session = ReviewSessionModel(title=title, created_at=created_at)

        checklist_data: Dict[str, bool] = {}
        for line in content.splitlines():
            chk_m = re.match(
                r"^-\s+\[([ xX])\]\s+\*\*\[(.*?)\]\*\*\s+\[`([^`:]+):L?(\d+)(?:-L?(\d+))?`\](?:\([^)]*\))?:\s*(.*?)(?:\s*<!--\s*uuid:([a-fA-F0-9-]+)\s*-->)?$",
                line.strip(),
            )
            if chk_m:
                is_resolved = chk_m.group(1).lower() == "x"
                fpath = chk_m.group(3).strip()
                s_line = int(chk_m.group(4))
                e_line = int(chk_m.group(5)) if chk_m.group(5) else s_line
                uuid_str = chk_m.group(7)
                if uuid_str:
                    checklist_data[uuid_str] = is_resolved
                checklist_data[f"{fpath}:{s_line}-{e_line}"] = is_resolved

        findings_content = content.split("\n## Action Items Checklist", 1)[0]
        comment_blocks = re.split(r"\n(?=####\s+\*\*\[)", findings_content)
        for block in comment_blocks:
            block_clean = block.strip()
            if not block_clean.startswith("####"):
                continue

            header_m = re.match(r"####\s+\*\*\[(.*?)\]\*\*\s+\[([^:]+):L?(\d+)(?:-L?(\d+))?\]", block_clean)
            if not header_m:
                continue

            sev_str = header_m.group(1).strip().replace(" ", "_").upper()
            sev = self._resolve_severity(sev_str)

            fpath = header_m.group(2).strip()
            start_line = int(header_m.group(3))
            end_line = int(header_m.group(4)) if header_m.group(4) else start_line

            uuid_m = re.search(r"<!--\s*comment-uuid:\s*([a-fA-F0-9-]+)\s*-->", block_clean)
            c_uuid = uuid_m.group(1).strip() if uuid_m else str(uuid_pkg.uuid4())

            commit_m = re.search(r"<!--\s*comment-commit:\s*([^\s>]+)\s*-->", block_clean)
            c_commit = commit_m.group(1).strip() if commit_m else ""

            status_m = re.search(
                r"<!--\s*comment-status:\s*(OPEN|RESOLVED|CLOSED|REJECTED)\s*-->",
                block_clean,
                re.IGNORECASE,
            )
            tag_status: Optional[CommentStatus] = None
            if status_m:
                tag_status = self._resolve_status(status_m.group(1).strip().upper())

            bot_m = re.search(r"<!--\s*comment-bot:\s*(true|1|false|0)\s*-->", block_clean, re.IGNORECASE)
            rule_m = re.search(r"<!--\s*comment-rule:\s*([^\s>]+)\s*-->", block_clean)
            doc_m = re.search(r"<!--\s*comment-doc:\s*([^\s>]+)\s*-->", block_clean)
            fp_m = re.search(r"<!--\s*comment-bot-fingerprint:\s*([^\s>]+)\s*-->", block_clean)

            rule_id = rule_m.group(1).strip() if rule_m else ""
            doc_path = doc_m.group(1).strip() if doc_m else ""
            bot_fp = fp_m.group(1).strip() if fp_m else ""

            resolution_notes = ""
            res_m = re.search(r"(?:\n|^)>\s+\*\*Resolution\*\*:\s*(.*?)$", block_clean, re.DOTALL)
            if res_m:
                resolution_notes = re.sub(r"\[`(@[^`]+)`\]\([^)]+\)", r"\1", res_m.group(1).strip())
                block_without_res = block_clean[: res_m.start()].strip()
            else:
                block_without_res = block_clean

            suggested_patch = ""
            patch_m = SUGGESTED_PATCH_BLOCK_RE.search(block_without_res)
            if patch_m:
                suggested_patch = patch_m.group(1).strip()
                block_for_body = (
                    block_without_res[: patch_m.start()] + "\n" + block_without_res[patch_m.end() :]
                ).strip()
            else:
                block_for_body = block_without_res

            snippet_m = re.search(r"```[a-zA-Z0-9_-]*\n(.*?)\n```", block_for_body, re.DOTALL)
            code_snippet = snippet_m.group(1).strip() if snippet_m else ""

            body_m = re.search(
                r">\s+\*\*Reviewer\s*\((.*?)\)\*\*:\s*(.*?)$",
                block_for_body,
                re.MULTILINE | re.DOTALL,
            )
            author = "Reviewer"
            body = ""
            if body_m:
                author = body_m.group(1).strip()
                body = body_m.group(2).strip()
            else:
                body_lines = [
                    line_item.lstrip("> ").strip()
                    for line_item in block_for_body.splitlines()
                    if line_item.startswith(">")
                ]
                body = "\n".join(body_lines).strip()

            is_bot = (
                bool(bot_m and bot_m.group(1).strip().lower() in ("true", "1"))
                or author.upper() in BOT_AUTHORS
                or bool(rule_id)
            )

            body = re.sub(r"\[`(@[^`]+)`\]\([^)]+\)", r"\1", body)
            chk_resolved: Optional[bool] = checklist_data.get(
                c_uuid,
                checklist_data.get(f"{fpath}:{start_line}-{end_line}", None),
            )
            if chk_resolved is False:
                status = CommentStatus.OPEN
            elif chk_resolved is True:
                if tag_status in (CommentStatus.CLOSED, CommentStatus.REJECTED):
                    status = tag_status
                else:
                    status = CommentStatus.RESOLVED
            else:
                status = tag_status or CommentStatus.OPEN

            comment = CommentModel(
                id=c_uuid[:8],
                uuid=c_uuid,
                file_path=fpath,
                start_line=start_line,
                end_line=end_line,
                severity=sev,
                status=status,
                body=body,
                author=author,
                code_snippet=code_snippet,
                suggested_patch=suggested_patch,
                rule_id=rule_id,
                doc_path=doc_path,
                bot_fingerprint=bot_fp,
                is_bot=is_bot,
                created_at=datetime.now(timezone.utc).isoformat(),
                resolved=status in NON_OPEN_COMMENT_STATUSES,
                resolution_notes=resolution_notes,
                commit=c_commit,
            )
            session.comments.append(comment)

        return session

    def get_rejected_fingerprints_from_dir(self, feedback_dir: Path) -> Set[str]:
        """Scan `CR*.md` files in `feedback_dir` and return all `REJECTED` bot fingerprints."""
        rejected: Set[str] = set()
        if not feedback_dir.exists() or not feedback_dir.is_dir():
            return rejected
        for cr_file in sorted(feedback_dir.glob("CR*.md")):
            if not cr_file.is_file():
                continue
            try:
                content = cr_file.read_text(encoding="utf-8")
            except OSError:
                continue
            parsed = self.parse_markdown_text(content)
            for comment in parsed.comments:
                if comment.status == CommentStatus.REJECTED and comment.bot_fingerprint:
                    rejected.add(comment.bot_fingerprint)
        return rejected

    def merge_commit_feedback(self, session: ReviewSessionModel, cr_commit_file: Path) -> ReviewSessionModel:
        """Auto-merge CR feedback if the CR file already exists for a commit.

        Args:
            session: Active review session model.
            cr_commit_file: Path to existing CR_<commit>.md file.

        Returns:
            Updated ReviewSessionModel with merged feedback.
        """
        if not cr_commit_file.exists() or not cr_commit_file.is_file():
            return session
        commit_from_filename = ""
        if cr_commit_file.stem.startswith("CR_") and cr_commit_file.stem != "CR":
            commit_from_filename = cr_commit_file.stem[3:]

        try:
            content = cr_commit_file.read_text(encoding="utf-8")
        except OSError:
            return session

        parsed_session = self.parse_markdown_text(content)
        if parsed_session.title and (
            not session.title or session.title == "Code Review" or session.title == f"Code Review: {session.repo_name}"
        ):
            session.title = parsed_session.title
        if parsed_session.created_at:
            session.created_at = parsed_session.created_at
        existing_by_uuid = {c.uuid: c for c in session.comments if c.uuid}
        existing_by_loc = {(c.commit or "", c.file_path, c.start_line, c.end_line): c for c in session.comments}
        status_rank = {
            CommentStatus.OPEN: 0,
            CommentStatus.RESOLVED: 1,
            CommentStatus.CLOSED: 2,
            CommentStatus.REJECTED: 3,
        }

        for pc in parsed_session.comments:
            if not pc.commit and commit_from_filename:
                pc.commit = commit_from_filename

            loc_key = (pc.commit or "", pc.file_path, pc.start_line, pc.end_line)
            match_c = None
            if pc.uuid and pc.uuid in existing_by_uuid:
                match_c = existing_by_uuid[pc.uuid]
            elif loc_key in existing_by_loc:
                match_c = existing_by_loc[loc_key]

            if match_c:
                if status_rank[pc.status] > status_rank[match_c.status]:
                    match_c.set_status(pc.status, pc.resolution_notes or None)
                elif pc.resolution_notes and not match_c.resolution_notes:
                    match_c.resolution_notes = pc.resolution_notes
                if pc.body and pc.body != match_c.body:
                    match_c.body = pc.body
                if pc.suggested_patch and not match_c.suggested_patch:
                    match_c.suggested_patch = pc.suggested_patch
                if pc.rule_id and not match_c.rule_id:
                    match_c.rule_id = pc.rule_id
                if pc.doc_path and not match_c.doc_path:
                    match_c.doc_path = pc.doc_path
                if pc.bot_fingerprint and not match_c.bot_fingerprint:
                    match_c.bot_fingerprint = pc.bot_fingerprint
                if pc.is_bot:
                    match_c.is_bot = True
                if pc.commit and match_c.commit != pc.commit:
                    match_c.commit = pc.commit
            else:
                session.comments.append(pc)
                if pc.uuid:
                    existing_by_uuid[pc.uuid] = pc
                existing_by_loc[loc_key] = pc
        return session

    def export_commit_markdown(
        self,
        session: ReviewSessionModel,
        commit_sha: str,
        feedback_dir: Path,
        total_repo_files: int = 0,
    ) -> Optional[Path]:
        """Export commit-specific review findings to feedback/CR_<commit>.md.

        Only exports if there are comments associated with this commit. If no comments
        exist for the commit, any existing CR_<commit>.md is unlinked.

        Args:
            session: Active review session model.
            commit_sha: Commit hash or identifier.
            feedback_dir: Directory where CR_<commit>.md is stored.
            total_repo_files: Total changed files count.

        Returns:
            Path to written markdown report, or None if no comments exist for commit.
        """
        feedback_dir.mkdir(parents=True, exist_ok=True)
        safe_sha = commit_sha.replace("/", "_").strip()
        target_path = feedback_dir / f"CR_{safe_sha}.md"

        commit_comments = [
            c
            for c in session.comments
            if (c.commit and (c.commit == safe_sha or safe_sha.startswith(c.commit) or c.commit.startswith(safe_sha)))
            or (
                not c.commit
                and session.commit_hash
                and (
                    session.commit_hash == safe_sha
                    or safe_sha.startswith(session.commit_hash)
                    or session.commit_hash.startswith(safe_sha)
                )
            )
        ]

        if not commit_comments:
            if target_path.exists():
                try:
                    target_path.unlink()
                except OSError:
                    return None
            return None

        commit_session = session.model_copy(deep=True)
        commit_session.comments = commit_comments
        commit_session.revisions = [commit_sha]

        if target_path.exists():
            try:
                disk_content = target_path.read_text(encoding="utf-8")
                date_m = re.search(r"\|\s*\*\*Review Date\*\*\s*\|\s*`([^`]+)`\s*\|", disk_content)
                if date_m and not commit_session.created_at:
                    commit_session.created_at = date_m.group(1).strip()
                if total_repo_files == 0:
                    prog_m = re.search(r"\|\s*\*\*Review Progress\*\*\s*\|\s*`\d+/(\d+)\s+files", disk_content)
                    if prog_m:
                        total_repo_files = int(prog_m.group(1))
                md_text = elide_personal_info(self.render_markdown(commit_session, total_repo_files=total_repo_files))
                if self._is_content_unchanged(disk_content, md_text):
                    return target_path
            except OSError:
                md_text = ""

        md_text = elide_personal_info(self.render_markdown(commit_session, total_repo_files=total_repo_files))
        target_path.write_text(md_text, encoding="utf-8")
        return target_path


def comment_matches_revisions(comment: CommentModel, revisions: List[str]) -> bool:
    """Return True when `comment` belongs to any revision in `revisions`."""
    if not revisions:
        return True
    c_commit = (comment.commit or "").strip()
    for rev in revisions:
        clean_rev = (rev or "").strip()
        if not clean_rev:
            continue
        if not c_commit:
            if clean_rev == "working":
                return True
            continue
        if c_commit == clean_rev:
            return True
        if c_commit != "working" and clean_rev != "working":
            if c_commit.startswith(clean_rev) or clean_rev.startswith(c_commit):
                return True
    return False
