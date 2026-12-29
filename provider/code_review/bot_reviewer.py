"""Offline Local-LLM Documentation & Architecture Diff Review Engine (`SHUB` / `XERXES`).

Evaluates git diffs (working tree, individual commits, or PR revision ranges)
against `AGENTS.md` and domain architecture guides in `docs/*.md` using a cached
local GGUF model via `llama-cpp-python` (or an optional local HTTP endpoint).

Supports:
  - Bot-compatible Markdown directive parsing & validation (`ignore-doc`, `disable`,
    `draft`, `workflow-only`, `severity=...`, `id=...`, `paths=...`, `exclude-paths=...`)
  - Inline (`# / // / {# / <!-- bot-review: ignore[RULE_ID]`) and file-level
    (`bot-review: ignore-file[RULE_ID]`) source suppressions
  - Multi-scope suppression insertion (`LINE`, `FILE`, `DOC_RULE`)
  - Persistent UI dismissal tracking via `CommentStatus.REJECTED` fingerprints
  - Deterministic `difflib` unified-diff patch synthesis and context-verified
    working-tree patch application
  - Content-addressed SQLite hunk caching for sub-50ms repeat `verify.py` runs
"""

from __future__ import annotations

import contextlib
import atexit
from datetime import datetime, timezone
import difflib
import fnmatch
import functools
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
from typing import Any, Dict, Generator, List, Optional, Sequence, Set, Tuple
import urllib.request
import uuid as uuid_pkg

import jinja2

from model.bot_review import (
    BotPersonaConfigModel,
    BotRunResultModel,
    DiffChunkModel,
    DocCompatibilityIssueModel,
    DocRuleMode,
    DocRuleSectionModel,
    FileSuppressionsModel,
    LLMReviewBackend,
    ParsedDocDirectiveModel,
    RawBotFindingModel,
    resolve_bot_persona,
)
from model.code_review import (
    NON_OPEN_COMMENT_STATUSES,
    CommentModel,
    CommentStatus,
    ReviewSessionModel,
    ReviewSeverity,
    SuppressScope,
)
from provider.code_review.markdown_exporter import MarkdownReviewExporter, comment_matches_revisions
from provider.code_review.sqlite_store import SQLiteReviewStore
from provider.sanitizer import elide_personal_info
from provider.vcs.git_engine import is_file_ignored

DEFAULT_HF_REPO: str = "Qwen/Qwen2.5-Coder-3B-Instruct-GGUF"
DEFAULT_GGUF_FILENAME: str = "qwen2.5-coder-3b-instruct-q4_k_m.gguf"
DEFAULT_GGUF_SHA256: str = "724fb256bec1ff062b2f65e4569e871ad2e95ab2a3989723d1769c54294730b7"
DEFAULT_GGUF_URL: str = f"https://huggingface.co/{DEFAULT_HF_REPO}/resolve/main/{DEFAULT_GGUF_FILENAME}"

CI_CPU_HF_REPO: str = "Qwen/Qwen2.5-Coder-0.5B-Instruct-GGUF"
CI_CPU_GGUF_FILENAME: str = "qwen2.5-coder-0.5b-instruct-q4_k_m.gguf"
CI_CPU_GGUF_SHA256: str = "1d9614638d18024d0fbb36575a15f1302a3adf044df10345688ec4f6e1c4ff32"
CI_CPU_GGUF_URL: str = f"https://huggingface.co/{CI_CPU_HF_REPO}/resolve/main/{CI_CPU_GGUF_FILENAME}"
CI_CPU_MODEL_PRESETS: Tuple[str, ...] = ("ci-cpu", "ci_cpu", "fast", "0.5b")

PROMPT_SCHEMA_VERSION: str = "v12"
MAX_SECTION_CHARS: int = 4000
CONTEXT_PADDING_LINES: int = 4
PATCH_ANCHOR_SEARCH_RADIUS: int = 4
PATCH_APPLY_SEARCH_RADIUS: int = 6
DEFAULT_LLM_CONTEXT_TOKENS: int = 12288
DEFAULT_LLM_BATCH_TOKENS: int = 2048
DEFAULT_LLM_MAX_OUTPUT_TOKENS: int = 640
CHAT_TEMPLATE_OVERHEAD_TOKENS: int = 64
CONTEXT_SAFETY_MARGIN_TOKENS: int = 256
MAX_CHUNK_TRIM_ATTEMPTS: int = 4
CHARS_PER_TOKEN_CONSERVATIVE: int = 3
CHARS_PER_TOKEN_TRIM_STEP: int = 4
MIN_TRIM_CHARS: int = 256
DEFAULT_LLM_RAM_CACHE_BYTES: int = 512 * 1024 * 1024
DEFAULT_LLM_SEED: int = 42
MAX_DIFF_CHARS_PER_CALL: int = 6500
MAX_CONTEXT_CHARS_PER_CALL: int = 3200
MAX_HUNK_ADDED_LINES_PER_CHUNK: int = 160
MAX_RULES_CHARS_PER_BATCH: int = 32000
MAX_JSON_SALVAGE_PROBES: int = 64
GENERATED_HEADER_SCAN_LINES: int = 15
DOWNLOAD_CHUNK_BYTES: int = 1024 * 1024

EXCLUDED_REVIEW_GLOBS: Tuple[str, ...] = (
    "feedback/**",
    "build/**",
    "target/**",
    "TODO.md",
    "**/bot_rule_fixtures/**",
    "**/tests/resources/**",
    "**/validation/tests/resources/**",
    "**/vendor/three/three.module.js",
    "**/vendor/highlight/**",
    "**/*.lock",
    "**/*.png",
    "**/*.jpg",
    "**/*.jpeg",
    "**/*.gif",
    "**/*.webp",
    "**/*.ico",
    "**/*.icns",
    "**/*.svg",
    "**/*.rrd",
    "**/*.mp4",
    "**/*.stl",
    "**/*.step",
    "**/*.glb",
    "**/*.woff*",
    "**/*.ttf",
    "**/*.pdf",
    "**/*.kicad_mod",
    "**/*.kicad_sym",
    "**/*.kicad_pcb",
    "**/*.kicad_sch",
    "**/*.kicad_pro",
    "**/*.gbr",
    "**/*.drl",
    "**/*.zip",
)

DIRECTIVE_COMMENT_RE: re.Pattern[str] = re.compile(r"<!--\s*bot-review:\s*(.*?)\s*-->")
DIRECTIVE_TOKEN_RE: re.Pattern[str] = re.compile(r'([a-zA-Z0-9_-]+)(?:=(?:"([^"]*)"|\'([^\']*)\'|([^\s]+)))?')
INLINE_IGNORE_RE: re.Pattern[str] = re.compile(r"bot-review:\s*ignore(?!-file|-doc)(?:\[([^\]]*)\])?")
FILE_IGNORE_RE: re.Pattern[str] = re.compile(r"bot-review:\s*ignore-file(?:\[([^\]]*)\])?")
GENERATED_FILE_HEADER_RE: re.Pattern[str] = re.compile(
    r"(?:@generated\b|Generated automatically via\b)",
    re.IGNORECASE,
)
UNIFIED_HUNK_HEADER_RE: re.Pattern[str] = re.compile(r"^@@\s+-(\d+)(?:,(\d+))?\s+\+(\d+)(?:,(\d+))?\s+@@")
GENERIC_UNGROUNDED_VIOLATION_RE: re.Pattern[str] = re.compile(
    r"^Code violates repository rule\b",
    re.IGNORECASE,
)

ALLOWED_DOC_FLAGS: Set[str] = {"ignore-doc", "disable", "draft", "workflow-only", "enforce"}
ALLOWED_DOC_KEYS: Set[str] = {"id", "status", "severity", "paths", "exclude-paths", "reason"}

SYSTEM_PROMPT_TEMPLATE_NAME: str = "bot_review_system_prompt.md.j2"
USER_PROMPT_TEMPLATE_NAME: str = "bot_review_user_prompt.md.j2"


@functools.lru_cache(maxsize=1)
def _get_prompt_jinja_env() -> jinja2.Environment:
    """Return cached Jinja2 environment pointing to the package `templates/` directory."""
    provider_templates = Path(__file__).resolve().parents[1] / "templates"
    dashboard_templates = Path(__file__).resolve().parents[2] / "templates"
    templates_dir = provider_templates if provider_templates.is_dir() else dashboard_templates
    return jinja2.Environment(
        loader=jinja2.FileSystemLoader(str(templates_dir)),
        trim_blocks=True,
        lstrip_blocks=True,
        autoescape=False,
    )


def resolve_default_cache_dir() -> Path:
    """Return shared on-disk directory storing cached GGUF weights."""
    override = os.environ.get("BOT_REVIEW_CACHE_DIR", "").strip()
    if override:
        return Path(override).expanduser().resolve()
    return (Path.home() / ".cache" / "forge_bot_review").resolve()


def resolve_active_gguf_spec() -> Tuple[str, str, str]:
    """Return `(filename, download_url, sha256)` honoring `BOT_REVIEW_MODEL_PRESET=ci-cpu` on CPU CI runners."""
    preset = os.environ.get("BOT_REVIEW_MODEL_PRESET", "").strip().lower()
    if preset in CI_CPU_MODEL_PRESETS:
        return (CI_CPU_GGUF_FILENAME, CI_CPU_GGUF_URL, CI_CPU_GGUF_SHA256)
    return (DEFAULT_GGUF_FILENAME, DEFAULT_GGUF_URL, DEFAULT_GGUF_SHA256)


def resolve_default_model_path() -> Path:
    """Return resolved path to the configured local GGUF model file."""
    override = os.environ.get("BOT_REVIEW_MODEL_PATH", "").strip()
    if override:
        return Path(override).expanduser().resolve()
    filename, _url, _sha = resolve_active_gguf_spec()
    return resolve_default_cache_dir() / "models" / filename


def compute_file_sha256(path: Path) -> str:
    """Compute hex SHA-256 digest of an on-disk file in streaming chunks."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            block = handle.read(DOWNLOAD_CHUNK_BYTES)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def prefetch_default_model(
    target_path: Optional[Path] = None,
    url: Optional[str] = None,
    expected_sha256: Optional[str] = None,
) -> Path:
    """Ensure the quantized GGUF model exists locally and matches `expected_sha256`."""
    _active_name, active_url, active_sha = resolve_active_gguf_spec()
    resolved_url = url if url is not None else active_url
    resolved_sha = expected_sha256 if expected_sha256 is not None else active_sha
    dest = target_path if target_path is not None else resolve_default_model_path()
    if dest.exists() and dest.stat().st_size > 0:
        actual = compute_file_sha256(dest)
        if not resolved_sha or actual == resolved_sha:
            return dest

    dest.parent.mkdir(parents=True, exist_ok=True)
    part_path = dest.with_suffix(dest.suffix + ".part")
    try:
        with urllib.request.urlopen(resolved_url, timeout=300) as resp, open(part_path, "wb") as out_file:
            while True:
                chunk = resp.read(DOWNLOAD_CHUNK_BYTES)
                if not chunk:
                    break
                out_file.write(chunk)
    except OSError as exc:
        if part_path.exists():
            part_path.unlink(missing_ok=True)
        raise RuntimeError(
            f"Failed to download offline review model from {resolved_url}: {exc}. "
            f"Run 'python tools/bot_review.py prefetch' while online."
        ) from exc

    actual_sha = compute_file_sha256(part_path)
    if resolved_sha and actual_sha != resolved_sha:
        part_path.unlink(missing_ok=True)
        raise ValueError(f"Downloaded GGUF SHA-256 mismatch for {dest.name}: expected {resolved_sha}, got {actual_sha}")
    part_path.replace(dest)
    return dest


def _slugify_identifier(raw: str) -> str:
    """Normalize a heading or filename into an `ALL_CAPS` identifier slug."""
    without_num = re.sub(r"^\d+(?:\.\d+)*\.?\s*", "", raw.strip())
    cleaned = re.sub(r"[^A-Za-z0-9]+", "_", without_num).strip("_").upper()
    return cleaned or "SECTION"


def compute_bot_fingerprint(rule_id: str, file_path: str, code_snippet: str) -> str:
    """Compute deterministic 16-hex-char fingerprint for a bot finding."""
    normalized_code = " ".join(code_snippet.strip().split())
    payload = f"{rule_id.strip().upper()}|{file_path.strip()}|{normalized_code}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


class DocumentationIndex:
    """Discovers, validates, and routes `AGENTS.md` and `docs/*.md` architectural rules."""

    def __init__(self, repo_root: Path) -> None:
        """Parse repository documentation at `repo_root`."""
        self.repo_root = repo_root.resolve()
        self.sections: List[DocRuleSectionModel] = []
        self.issues: List[DocCompatibilityIssueModel] = []
        self._parse_all_documents()

    @property
    def enforceable_rules(self) -> List[DocRuleSectionModel]:
        """Return all active `DocRuleMode.ENFORCE` rule sections."""
        return [sec for sec in self.sections if sec.mode == DocRuleMode.ENFORCE]

    def get_rule(self, rule_id: str) -> Optional[DocRuleSectionModel]:
        """Lookup a parsed section by case-insensitive `rule_id`."""
        target = rule_id.strip().upper().strip("[]")
        for sec in self.sections:
            if sec.rule_id.upper() == target:
                return sec
        return None

    def _discover_doc_paths(self) -> List[Path]:
        """Return ordered list of `AGENTS.md` and `docs/*.md` files."""
        paths: List[Path] = []
        agents = self.repo_root / "AGENTS.md"
        if agents.is_file():
            paths.append(agents)
        docs_dir = self.repo_root / "docs"
        if docs_dir.is_dir():
            paths.extend(sorted(p for p in docs_dir.glob("*.md") if p.is_file()))
        return paths

    def _parse_directive_body(
        self,
        raw_body: str,
        doc_rel: str,
        line_no: int,
    ) -> Optional[ParsedDocDirectiveModel]:
        """Validate and parse a `<!-- bot-review: ... -->` comment body."""
        stripped = raw_body.strip()
        if INLINE_IGNORE_RE.match(f"bot-review: {stripped}") or FILE_IGNORE_RE.match(f"bot-review: {stripped}"):
            return None

        parsed = ParsedDocDirectiveModel()
        pos = 0
        while pos < len(stripped):
            while pos < len(stripped) and stripped[pos].isspace():
                pos += 1
            if pos >= len(stripped):
                break
            match = DIRECTIVE_TOKEN_RE.match(stripped, pos)
            if not match:
                self.issues.append(
                    DocCompatibilityIssueModel(
                        doc_path=doc_rel,
                        line_no=line_no,
                        message=f"Malformed bot-review directive syntax near: {stripped[pos : pos + 24]}",
                    )
                )
                break
            key = match.group(1).lower()
            has_eq = "=" in match.group(0)
            val = match.group(2) or match.group(3) or match.group(4) or ""
            pos = match.end()

            if not has_eq:
                if key not in ALLOWED_DOC_FLAGS:
                    self.issues.append(
                        DocCompatibilityIssueModel(
                            doc_path=doc_rel,
                            line_no=line_no,
                            message=f"Unknown bot-review directive flag '{key}'",
                        )
                    )
                    continue
                match key:
                    case "ignore-doc":
                        parsed.mode = DocRuleMode.IGNORE_DOC
                    case "disable":
                        parsed.mode = DocRuleMode.DISABLED
                    case "draft":
                        parsed.mode = DocRuleMode.DRAFT
                    case "workflow-only":
                        parsed.mode = DocRuleMode.WORKFLOW_ONLY
                    case "enforce":
                        parsed.mode = DocRuleMode.ENFORCE
            else:
                if key not in ALLOWED_DOC_KEYS:
                    self.issues.append(
                        DocCompatibilityIssueModel(
                            doc_path=doc_rel,
                            line_no=line_no,
                            message=f"Unknown bot-review directive key '{key}='",
                        )
                    )
                    continue
                match key:
                    case "id":
                        if not val.strip():
                            self.issues.append(
                                DocCompatibilityIssueModel(
                                    doc_path=doc_rel,
                                    line_no=line_no,
                                    message="Directive 'id=' cannot be empty",
                                )
                            )
                        else:
                            parsed.rule_id = val.strip().upper()
                    case "status":
                        lower_v = val.strip().lower()
                        match lower_v:
                            case "enforce":
                                parsed.mode = DocRuleMode.ENFORCE
                            case "draft":
                                parsed.mode = DocRuleMode.DRAFT
                            case "disabled" | "disable":
                                parsed.mode = DocRuleMode.DISABLED
                            case "workflow-only":
                                parsed.mode = DocRuleMode.WORKFLOW_ONLY
                            case _:
                                self.issues.append(
                                    DocCompatibilityIssueModel(
                                        doc_path=doc_rel,
                                        line_no=line_no,
                                        message=f"Invalid status='{val}' (expected enforce|draft|disabled|workflow-only)",
                                    )
                                )
                    case "severity":
                        upper_v = val.strip().upper()
                        matched_sev: Optional[ReviewSeverity] = None
                        for cand in ReviewSeverity:
                            if cand.value == upper_v:
                                matched_sev = cand
                                break
                        if matched_sev is None:
                            self.issues.append(
                                DocCompatibilityIssueModel(
                                    doc_path=doc_rel,
                                    line_no=line_no,
                                    message=f"Invalid severity='{val}' (expected MUST_FIX|PROPOSAL|NIT)",
                                )
                            )
                        else:
                            parsed.severity_cap = matched_sev
                    case "paths":
                        parsed.include_globs.extend(g.strip() for g in val.split(",") if g.strip())
                    case "exclude-paths":
                        parsed.exclude_globs.extend(g.strip() for g in val.split(",") if g.strip())
                    case "reason":
                        pass
        return parsed

    def _parse_all_documents(self) -> None:
        """Parse and validate all repository Markdown rule files."""
        seen_ids: Dict[str, str] = {}
        for doc_file in self._discover_doc_paths():
            doc_rel = doc_file.relative_to(self.repo_root).as_posix()
            try:
                raw_text = doc_file.read_text(encoding="utf-8")
            except OSError as exc:
                self.issues.append(
                    DocCompatibilityIssueModel(doc_path=doc_rel, line_no=1, message=f"Unreadable file: {exc}")
                )
                continue

            self._parse_single_document(doc_rel=doc_rel, raw_text=raw_text, seen_ids=seen_ids)

    def _parse_single_document(
        self,
        *,
        doc_rel: str,
        raw_text: str,
        seen_ids: Dict[str, str],
    ) -> None:
        """Extract headings, code-fence balance, and leaf rule sections from one Markdown file."""
        lines = raw_text.splitlines()
        doc_slug = "AGENTS" if doc_rel == "AGENTS.md" else _slugify_identifier(Path(doc_rel).stem)

        active_fence_ticks = 0
        fence_open_line = 0
        headings: List[Tuple[int, int, str]] = []
        directives_by_line: Dict[int, ParsedDocDirectiveModel] = {}

        for idx, line in enumerate(lines, start=1):
            stripped = line.lstrip()
            fence_m = re.match(r"^(`{3,}|~{3,})", stripped)
            if fence_m:
                ticks = len(fence_m.group(1))
                if active_fence_ticks == 0:
                    active_fence_ticks = ticks
                    fence_open_line = idx
                elif ticks >= active_fence_ticks and stripped.strip() == fence_m.group(1):
                    active_fence_ticks = 0
                continue

            if active_fence_ticks > 0:
                continue

            for dir_m in DIRECTIVE_COMMENT_RE.finditer(line):
                parsed_dir = self._parse_directive_body(dir_m.group(1), doc_rel, idx)
                if parsed_dir is not None:
                    directives_by_line[idx] = parsed_dir

            heading_m = re.match(r"^(#{2,3})\s+(.+?)\s*$", line)
            if heading_m:
                level = len(heading_m.group(1))
                headings.append((idx, level, heading_m.group(2).strip()))

        if active_fence_ticks > 0:
            self.issues.append(
                DocCompatibilityIssueModel(
                    doc_path=doc_rel,
                    line_no=fence_open_line,
                    message="Unclosed fenced code block in documentation",
                )
            )

        first_h2_line = headings[0][0] if headings else len(lines) + 1
        doc_level_dir = ParsedDocDirectiveModel()
        for line_no, p_dir in sorted(directives_by_line.items()):
            if line_no < first_h2_line:
                if p_dir.mode == DocRuleMode.IGNORE_DOC:
                    digest = hashlib.sha256(raw_text.encode("utf-8")).hexdigest()[:16]
                    self.sections.append(
                        DocRuleSectionModel(
                            doc_path=doc_rel,
                            rule_id=f"{doc_slug}.DOC",
                            heading=doc_rel,
                            heading_line=1,
                            content="",
                            mode=DocRuleMode.IGNORE_DOC,
                            sha256=digest,
                        )
                    )
                    return
                if p_dir.mode is not None:
                    doc_level_dir.mode = p_dir.mode
                if p_dir.severity_cap is not None:
                    doc_level_dir.severity_cap = p_dir.severity_cap
                doc_level_dir.include_globs.extend(p_dir.include_globs)
                doc_level_dir.exclude_globs.extend(p_dir.exclude_globs)

        if not headings:
            self.issues.append(
                DocCompatibilityIssueModel(
                    doc_path=doc_rel,
                    line_no=1,
                    message="Documentation file contains neither '## ' sections nor 'ignore-doc' directive",
                )
            )
            return

        parent_h2_directive: Optional[ParsedDocDirectiveModel] = None
        for h_idx, (h_line, h_level, h_title) in enumerate(headings):
            next_h_line = headings[h_idx + 1][0] if h_idx + 1 < len(headings) else len(lines) + 1
            has_h3_children = h_level == 2 and h_idx + 1 < len(headings) and headings[h_idx + 1][1] == 3

            local_dir = ParsedDocDirectiveModel()
            for d_line in range(h_line, next_h_line):
                if d_line in directives_by_line:
                    d_obj = directives_by_line[d_line]
                    if d_obj.mode is not None:
                        local_dir.mode = d_obj.mode
                    if d_obj.rule_id:
                        local_dir.rule_id = d_obj.rule_id
                    if d_obj.severity_cap is not None:
                        local_dir.severity_cap = d_obj.severity_cap
                    local_dir.include_globs.extend(d_obj.include_globs)
                    local_dir.exclude_globs.extend(d_obj.exclude_globs)

            if h_level == 2:
                parent_h2_directive = local_dir
                if has_h3_children:
                    continue

            eff_mode = local_dir.mode
            if eff_mode is None and h_level == 3 and parent_h2_directive and parent_h2_directive.mode is not None:
                eff_mode = parent_h2_directive.mode
            if eff_mode is None and doc_level_dir.mode is not None:
                eff_mode = doc_level_dir.mode
            if eff_mode is None:
                eff_mode = DocRuleMode.ENFORCE

            eff_sev_cap = local_dir.severity_cap
            if eff_sev_cap is None and h_level == 3 and parent_h2_directive:
                eff_sev_cap = parent_h2_directive.severity_cap
            if eff_sev_cap is None:
                eff_sev_cap = doc_level_dir.severity_cap

            inc_globs = list(doc_level_dir.include_globs)
            exc_globs = list(doc_level_dir.exclude_globs)
            if h_level == 3 and parent_h2_directive:
                inc_globs.extend(parent_h2_directive.include_globs)
                exc_globs.extend(parent_h2_directive.exclude_globs)
            inc_globs.extend(local_dir.include_globs)
            exc_globs.extend(local_dir.exclude_globs)

            rule_id = local_dir.rule_id or f"{doc_slug}.{_slugify_identifier(h_title)}"
            body_lines = [
                raw_l
                for raw_l in lines[h_line : next_h_line - 1]
                if not DIRECTIVE_COMMENT_RE.search(raw_l) and raw_l.strip() != "---"
            ]
            content_text = "\n".join(body_lines).strip()

            if eff_mode == DocRuleMode.ENFORCE:
                if rule_id in seen_ids:
                    self.issues.append(
                        DocCompatibilityIssueModel(
                            doc_path=doc_rel,
                            line_no=h_line,
                            message=f"Duplicate enforceable rule_id '{rule_id}' (already defined in {seen_ids[rule_id]})",
                        )
                    )
                seen_ids[rule_id] = f"{doc_rel}:L{h_line}"
                if not content_text:
                    self.issues.append(
                        DocCompatibilityIssueModel(
                            doc_path=doc_rel,
                            line_no=h_line,
                            message=f"Enforceable rule section '{rule_id}' has empty content",
                        )
                    )
                if len(content_text) > MAX_SECTION_CHARS:
                    self.issues.append(
                        DocCompatibilityIssueModel(
                            doc_path=doc_rel,
                            line_no=h_line,
                            message=(
                                f"Enforceable rule section '{rule_id}' length ({len(content_text)} chars) "
                                f"exceeds MAX_SECTION_CHARS ({MAX_SECTION_CHARS})"
                            ),
                        )
                    )

            digest = hashlib.sha256(f"{rule_id}\n{content_text}".encode("utf-8")).hexdigest()[:16]
            self.sections.append(
                DocRuleSectionModel(
                    doc_path=doc_rel,
                    rule_id=rule_id,
                    heading=h_title,
                    heading_line=h_line,
                    content=content_text,
                    mode=eff_mode,
                    severity_cap=eff_sev_cap,
                    include_globs=inc_globs,
                    exclude_globs=exc_globs,
                    sha256=digest,
                )
            )

    def route_rules_for_file(
        self,
        file_path: str,
        rule_ids: Optional[Sequence[str]] = None,
    ) -> List[DocRuleSectionModel]:
        """Select active enforceable rules applicable to `file_path`."""
        norm_path = file_path.replace("\\", "/").lstrip("./")
        lower_path = norm_path.lower()
        suffix = Path(norm_path).suffix.lower()

        if rule_ids:
            wanted = {r.strip().upper() for r in rule_ids if r.strip()}
            return [sec for sec in self.enforceable_rules if sec.rule_id.upper() in wanted]

        if suffix in (".md", ".txt"):
            return [sec for sec in self.enforceable_rules if sec.rule_id == "AGENTS.PERSONAL_PRIVACY"]

        if lower_path.endswith((".txt.j2", ".md.j2")):
            return [
                sec
                for sec in self.enforceable_rules
                if sec.rule_id in ("AGENTS.PERSONAL_PRIVACY", "VCS_REVIEW.JINJA2_TEMPLATES")
            ]

        if suffix in (".yml", ".yaml", ".json") and not any(
            tok in lower_path for tok in ("pcb", "footprint", "schematic", "wiring", "kicad")
        ):
            return [sec for sec in self.enforceable_rules if sec.rule_id == "AGENTS.PERSONAL_PRIVACY"]

        matched_docs: Set[str] = {"AGENTS.md"}
        if suffix in (".js", ".mjs", ".cjs", ".glsl", ".css") or lower_path.endswith(".html.j2"):
            matched_docs.add("docs/javascript_style_architecture.md")
            matched_docs.add("docs/vcs_code_review.md")
        if suffix == ".j2" or any(
            tok in lower_path
            for tok in ("forge", "code_review", "bug_report", "worm_report", "vcs", "dashboard", "sanitizer")
        ):
            matched_docs.add("docs/vcs_code_review.md")
        if any(tok in lower_path for tok in ("pcb", "footprint", "schematic", "wiring", "kicad", "carrier_board")):
            matched_docs.add("docs/declarative_wiring_pcb.md")
        if any(tok in lower_path for tok in ("fluid", "sph")):
            matched_docs.add("docs/sph_fluid_dynamics.md")
            matched_docs.add("docs/physics_urdf_simulation.md")
        if any(tok in lower_path for tok in ("urdf", "bullet", "boundary", "sim", "projects/")):
            matched_docs.add("docs/physics_urdf_simulation.md")
        if (
            suffix in (".rs", ".rinja")
            or lower_path.endswith(".toml")
            or any(tok in lower_path for tok in ("host.py", "host_daemon", "device_tests", "code_gen"))
        ):
            matched_docs.add("docs/mcu_decoupling.md")
        if suffix in (".rs", ".rinja") or lower_path.endswith(".toml"):
            matched_docs.add("docs/peripheral_sharing.md")
            matched_docs.add("docs/logging_tracing.md")
            if suffix == ".rinja" or any(
                tok in lower_path for tok in ("controller", "shell", "app/", "apps/", "code_gen")
            ):
                matched_docs.add("docs/controller_design.md")

        routed: List[DocRuleSectionModel] = []
        for sec in self.enforceable_rules:
            if sec.exclude_globs and any(fnmatch.fnmatch(norm_path, g) for g in sec.exclude_globs):
                continue
            if sec.include_globs:
                if any(fnmatch.fnmatch(norm_path, g) for g in sec.include_globs):
                    routed.append(sec)
                continue
            if sec.doc_path in matched_docs:
                routed.append(sec)
        return routed


class SuppressionScanner:
    """Parses source-code suppression pragmas and matches rejected bot fingerprints."""

    @staticmethod
    def _parse_rule_bracket(bracket_text: Optional[str]) -> Set[str]:
        """Parse `[RULE_A, RULE_B]` into a normalized rule ID set (`{'*'}` when omitted)."""
        if bracket_text is None or not bracket_text.strip():
            return {"*"}
        tokens = {tok.strip().upper() for tok in bracket_text.split(",") if tok.strip()}
        return tokens if tokens else {"*"}

    @classmethod
    def parse_file_suppressions(cls, file_lines: Sequence[str]) -> FileSuppressionsModel:
        """Scan `file_lines` for generated headers, `bot-review: ignore`, and `bot-review: ignore-file` pragmas."""
        suppressions = FileSuppressionsModel()
        for header_line in file_lines[:GENERATED_HEADER_SCAN_LINES]:
            if GENERATED_FILE_HEADER_RE.search(header_line):
                suppressions.file_wide_rules.add("*")
                break
        for line_no, raw_line in enumerate(file_lines, start=1):
            file_m = FILE_IGNORE_RE.search(raw_line)
            if file_m:
                suppressions.file_wide_rules.update(cls._parse_rule_bracket(file_m.group(1)))

            inline_m = INLINE_IGNORE_RE.search(raw_line)
            if inline_m:
                rules = cls._parse_rule_bracket(inline_m.group(1))
                for target_line in (line_no, line_no + 1):
                    suppressions.line_rules.setdefault(target_line, set()).update(rules)
        return suppressions

    @staticmethod
    def is_suppressed(
        suppressions: FileSuppressionsModel,
        rule_id: str,
        start_line: int,
        end_line: int,
    ) -> bool:
        """Return True when `rule_id` is suppressed across file or overlapping `start_line..end_line`."""
        upper_rule = rule_id.strip().upper()
        if "*" in suppressions.file_wide_rules or upper_rule in suppressions.file_wide_rules:
            return True
        low = max(1, min(start_line, end_line))
        high = max(start_line, end_line)
        for line_idx in range(low, high + 1):
            line_set = suppressions.line_rules.get(line_idx)
            if line_set and ("*" in line_set or upper_rule in line_set):
                return True
        return False


class SuppressionInserter:
    """Inserts `LINE`, `FILE`, or `DOC_RULE` suppressions cleanly into workspace files."""

    @staticmethod
    def format_source_pragma(file_path: str, directive_kind: str, rule_id: str, reason: str = "") -> str:
        """Format a comment pragma matching the target file's comment syntax."""
        rule_part = f"[{rule_id}]" if rule_id else ""
        reason_clean = reason.strip()
        suffix = Path(file_path).suffix.lower()
        if file_path.lower().endswith(".html.j2") or suffix == ".j2":
            note = f" -- {reason_clean}" if reason_clean else ""
            return f"{{# bot-review: {directive_kind}{rule_part}{note} #}}"
        match suffix:
            case ".rs" | ".js" | ".mjs" | ".cjs" | ".ts" | ".tsx" | ".c" | ".h" | ".cpp" | ".hpp" | ".glsl":
                note = f" -- {reason_clean}" if reason_clean else ""
                return f"// bot-review: {directive_kind}{rule_part}{note}"
            case ".md" | ".html" | ".htm" | ".xml" | ".svg":
                note = f" -- {reason_clean}" if reason_clean else ""
                return f"<!-- bot-review: {directive_kind}{rule_part}{note} -->"
            case _:
                note = f" -- {reason_clean}" if reason_clean else ""
                return f"# bot-review: {directive_kind}{rule_part}{note}"

    @classmethod
    def apply_suppression(
        cls,
        *,
        repo_root: Path,
        comment: CommentModel,
        scope: SuppressScope,
        reason: str = "",
        doc_index: Optional[DocumentationIndex] = None,
    ) -> str:
        """Write a `LINE`, `FILE`, or `DOC_RULE` suppression to disk and return a summary note."""
        rule_id = comment.rule_id.strip() or "ALL"
        match scope:
            case SuppressScope.LINE:
                target_file = (repo_root / comment.file_path).resolve()
                if not target_file.is_file():
                    raise FileNotFoundError(f"Target file not found: {comment.file_path}")
                raw = target_file.read_text(encoding="utf-8")
                trailing_nl = raw.endswith("\n")
                lines = raw.splitlines()
                insert_idx = max(0, min(len(lines), comment.start_line - 1))
                indent = ""
                if insert_idx < len(lines):
                    indent_m = re.match(r"^(\s*)", lines[insert_idx])
                    indent = indent_m.group(1) if indent_m else ""
                pragma = cls.format_source_pragma(comment.file_path, "ignore", rule_id, reason)
                lines.insert(insert_idx, f"{indent}{pragma}")
                target_file.write_text("\n".join(lines) + ("\n" if trailing_nl or lines else ""), encoding="utf-8")
                return f"Suppressed {rule_id} on @{comment.file_path}:L{comment.start_line}"

            case SuppressScope.FILE:
                target_file = (repo_root / comment.file_path).resolve()
                if not target_file.is_file():
                    raise FileNotFoundError(f"Target file not found: {comment.file_path}")
                raw = target_file.read_text(encoding="utf-8")
                trailing_nl = raw.endswith("\n")
                lines = raw.splitlines()
                insert_idx = 1 if (lines and lines[0].startswith("#!")) else 0
                pragma = cls.format_source_pragma(comment.file_path, "ignore-file", rule_id, reason)
                lines.insert(insert_idx, pragma)
                target_file.write_text("\n".join(lines) + ("\n" if trailing_nl or lines else ""), encoding="utf-8")
                return f"Suppressed {rule_id} across file @{comment.file_path}"

            case SuppressScope.DOC_RULE:
                if not comment.rule_id:
                    raise ValueError("Comment does not have an associated rule_id for DOC_RULE suppression")
                idx = doc_index if doc_index is not None else DocumentationIndex(repo_root)
                rule_sec = idx.get_rule(comment.rule_id)
                if rule_sec is None:
                    raise ValueError(f"Rule '{comment.rule_id}' not found in documentation index")
                doc_file = (repo_root / rule_sec.doc_path).resolve()
                raw = doc_file.read_text(encoding="utf-8")
                trailing_nl = raw.endswith("\n")
                lines = raw.splitlines()
                insert_idx = min(len(lines), rule_sec.heading_line)
                safe_reason = reason.strip().replace('"', "'")
                reason_attr = f' reason="{safe_reason}"' if safe_reason else ""
                directive_line = f"<!-- bot-review: disable{reason_attr} -->"
                lines.insert(insert_idx, directive_line)
                doc_file.write_text("\n".join(lines) + ("\n" if trailing_nl or lines else ""), encoding="utf-8")
                return f"Disabled rule {comment.rule_id} in @{rule_sec.doc_path}:L{rule_sec.heading_line + 1}"


class PatchBuilder:
    """Constructs verified unified-diff hunks from LLM replacement suggestions."""

    @staticmethod
    def _find_anchor_index(
        file_lines: Sequence[str],
        orig_lines: Sequence[str],
        hint_start_line: int,
    ) -> Optional[int]:
        """Locate 0-based start index in `file_lines` matching `orig_lines` near `hint_start_line`."""
        n_orig = len(orig_lines)
        if n_orig == 0 or n_orig > len(file_lines):
            return None

        center = max(0, min(len(file_lines) - n_orig, hint_start_line - 1))
        offsets = [0]
        for delta in range(1, PATCH_ANCHOR_SEARCH_RADIUS + 1):
            offsets.extend([-delta, delta])

        for offset in offsets:
            cand = center + offset
            if 0 <= cand <= len(file_lines) - n_orig:
                if list(file_lines[cand : cand + n_orig]) == list(orig_lines):
                    return cand

        stripped_orig = [line.strip() for line in orig_lines]
        if not any(stripped_orig):
            return None
        for offset in offsets:
            cand = center + offset
            if 0 <= cand <= len(file_lines) - n_orig:
                window_stripped = [line.strip() for line in file_lines[cand : cand + n_orig]]
                if window_stripped == stripped_orig:
                    return cand
        return None

    @classmethod
    def build_unified_patch(
        cls,
        *,
        file_path: str,
        file_lines: Sequence[str],
        start_line: int,
        end_line: int,
        original_lines: str,
        replacement_lines: str,
    ) -> Tuple[str, int, int]:
        """Verify `original_lines` against `file_lines` and synthesize a unified diff hunk."""
        clean_orig = original_lines.replace("\r\n", "\n").strip("\n")
        clean_repl = replacement_lines.replace("\r\n", "\n").strip("\n")
        if not clean_orig or not clean_repl or clean_orig == clean_repl:
            return "", start_line, end_line

        orig_list = clean_orig.split("\n")
        repl_list = clean_repl.split("\n")

        anchor_idx = cls._find_anchor_index(file_lines, orig_list, start_line)
        if anchor_idx is None:
            return "", start_line, end_line

        actual_slice = list(file_lines[anchor_idx : anchor_idx + len(orig_list)])
        if actual_slice != orig_list and actual_slice and orig_list:
            actual_indent_m = re.match(r"^(\s*)", actual_slice[0])
            orig_indent_m = re.match(r"^(\s*)", orig_list[0])
            actual_indent = actual_indent_m.group(1) if actual_indent_m else ""
            orig_indent = orig_indent_m.group(1) if orig_indent_m else ""
            if actual_indent and not orig_indent:
                repl_list = [f"{actual_indent}{r_line}" if r_line.strip() else r_line for r_line in repl_list]

        updated_lines = list(file_lines[:anchor_idx]) + repl_list + list(file_lines[anchor_idx + len(orig_list) :])
        diff_lines = list(
            difflib.unified_diff(
                list(file_lines),
                updated_lines,
                fromfile=f"a/{file_path}",
                tofile=f"b/{file_path}",
                n=1,
                lineterm="",
            )
        )
        hunk_lines = [line for line in diff_lines if not line.startswith("--- ") and not line.startswith("+++ ")]
        if not hunk_lines:
            return "", start_line, end_line
        resolved_start = anchor_idx + 1
        resolved_end = anchor_idx + len(orig_list)
        return "\n".join(hunk_lines), resolved_start, resolved_end


class PatchApplier:
    """Applies unified diff patches to working-tree files with strict context verification."""

    @staticmethod
    def apply_unified_patch(repo_root: Path, file_path: str, unified_patch: str) -> None:
        """Apply `unified_patch` to `repo_root / file_path` after verifying all context/removal lines."""
        if not unified_patch.strip():
            raise ValueError("Comment does not contain a suggested patch")

        target_file = (repo_root / file_path).resolve()
        if not target_file.is_file():
            raise FileNotFoundError(f"Target file not found in working tree: {file_path}")

        raw_content = target_file.read_text(encoding="utf-8")
        trailing_newline = raw_content.endswith("\n")
        file_lines = raw_content.splitlines()

        patch_lines = [
            line
            for line in unified_patch.replace("\r\n", "\n").splitlines()
            if not line.startswith("--- ") and not line.startswith("+++ ") and not line.startswith("diff --git")
        ]

        hunks: List[Tuple[int, List[str]]] = []
        current_start: Optional[int] = None
        current_body: List[str] = []
        for p_line in patch_lines:
            header_m = UNIFIED_HUNK_HEADER_RE.match(p_line)
            if header_m:
                if current_start is not None:
                    hunks.append((current_start, current_body))
                current_start = int(header_m.group(1))
                current_body = []
            elif current_start is not None:
                if p_line.startswith("\\ No newline"):
                    continue
                current_body.append(p_line)
        if current_start is not None:
            hunks.append((current_start, current_body))

        if not hunks:
            raise ValueError("Patch contains no valid unified diff hunks")

        cumulative_shift = 0
        for orig_start, body in hunks:
            expected_old: List[str] = []
            replacement_new: List[str] = []
            for b_line in body:
                prefix = b_line[:1]
                payload = b_line[1:] if b_line else ""
                match prefix:
                    case " ":
                        expected_old.append(payload)
                        replacement_new.append(payload)
                    case "-":
                        expected_old.append(payload)
                    case "+":
                        replacement_new.append(payload)
                    case _:
                        expected_old.append(b_line)
                        replacement_new.append(b_line)

            nominal_idx = max(0, orig_start - 1 + cumulative_shift)
            matched_idx: Optional[int] = None
            offsets = [0]
            for delta in range(1, PATCH_APPLY_SEARCH_RADIUS + 1):
                offsets.extend([-delta, delta])
            for offset in offsets:
                cand = nominal_idx + offset
                if 0 <= cand <= len(file_lines) - len(expected_old):
                    window = file_lines[cand : cand + len(expected_old)]
                    if window == expected_old or [elide_personal_info(w) for w in window] == expected_old:
                        matched_idx = cand
                        break

            if matched_idx is None:
                raise ValueError(
                    f"Patch context mismatch in {file_path} near line {orig_start}; "
                    f"working tree has diverged from suggested hunk"
                )

            file_lines = file_lines[:matched_idx] + replacement_new + file_lines[matched_idx + len(expected_old) :]
            cumulative_shift += len(replacement_new) - len(expected_old)

        new_text = "\n".join(file_lines) + ("\n" if trailing_newline or file_lines else "")
        target_file.write_text(new_text, encoding="utf-8")


class BotReviewCache:
    """Content-addressed SQLite cache storing evaluated `(model, docs, hunk)` findings."""

    def __init__(self, db_path: Path) -> None:
        """Initialize SQLite hunk cache at `db_path`."""
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS hunk_cache (
                    cache_key TEXT PRIMARY KEY,
                    response_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )

    @contextlib.contextmanager
    def _connect(self) -> Generator[sqlite3.Connection, None, None]:
        """Open WAL-mode SQLite connection to cache database."""
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.execute("PRAGMA journal_mode = WAL")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def get(self, cache_key: str) -> Optional[List[RawBotFindingModel]]:
        """Return cached `RawBotFindingModel` list on hit, or `None` on miss."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT response_json FROM hunk_cache WHERE cache_key = ?",
                (cache_key,),
            ).fetchone()
        if not row:
            return None
        try:
            items = json.loads(row[0])
        except json.JSONDecodeError:
            return None
        if not isinstance(items, list):
            return None
        return [RawBotFindingModel.model_validate(item) for item in items]

    def put(self, cache_key: str, findings: Sequence[RawBotFindingModel]) -> None:
        """Store evaluated `findings` under `cache_key`."""
        serialized = json.dumps([item.model_dump(mode="json") for item in findings])
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO hunk_cache (cache_key, response_json, created_at) VALUES (?, ?, ?) "
                "ON CONFLICT(cache_key) DO UPDATE SET response_json=excluded.response_json, created_at=excluded.created_at",
                (cache_key, serialized, now_iso),
            )


def _partition_rule_batches(
    rules: Sequence[DocRuleSectionModel],
    max_chars: int = MAX_RULES_CHARS_PER_BATCH,
) -> List[List[DocRuleSectionModel]]:
    """Partition `rules` into character-bounded batches to stay well within LLM context window."""
    batches: List[List[DocRuleSectionModel]] = []
    current_batch: List[DocRuleSectionModel] = []
    current_chars = 0
    for sec in rules:
        sec_len = len(sec.rule_id) + len(sec.content) + 40
        if current_batch and current_chars + sec_len > max_chars:
            batches.append(current_batch)
            current_batch = [sec]
            current_chars = sec_len
        else:
            current_batch.append(sec)
            current_chars += sec_len
    if current_batch:
        batches.append(current_batch)
    return batches


def _build_review_messages(
    *,
    bot_name: str,
    repo_name: str,
    chunk: DiffChunkModel,
    rules: Sequence[DocRuleSectionModel],
) -> List[Dict[str, str]]:
    """Construct system and user chat messages for `SHUB` / `XERXES` diff compliance evaluation."""
    env = _get_prompt_jinja_env()
    system_prompt = env.get_template(SYSTEM_PROMPT_TEMPLATE_NAME).render(bot_name=bot_name, repo_name=repo_name).strip()
    added_lines_label = ", ".join(f"L{ln}" for ln in chunk.added_lines)
    user_prompt = (
        env.get_template(USER_PROMPT_TEMPLATE_NAME)
        .render(
            rules=rules,
            chunk=chunk,
            added_lines_label=added_lines_label,
        )
        .strip()
    )
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]


def _salvage_truncated_findings_payload(cleaned: str) -> Optional[Dict[str, Any]]:
    """Recover completed JSON finding fields when `max_tokens` truncates trailing output."""
    findings_pos = cleaned.find('"findings"')
    if findings_pos < 0:
        return None
    bracket_pos = cleaned.find("[", findings_pos)
    if bracket_pos < 0:
        return None

    candidate_cuts: List[Tuple[int, str]] = []
    for idx in range(len(cleaned) - 1, bracket_pos, -1):
        ch = cleaned[idx]
        if ch == "}":
            candidate_cuts.append((idx + 1, "]}"))
        elif ch == ",":
            candidate_cuts.append((idx, "}]}"))
            candidate_cuts.append((idx, "]}"))
        if len(candidate_cuts) >= MAX_JSON_SALVAGE_PROBES:
            break

    for cut_idx, suffix in candidate_cuts:
        candidate = f"{cleaned[:cut_idx]}{suffix}"
        try:
            parsed = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict) and isinstance(parsed.get("findings"), list):
            return parsed
    return None


def _parse_llm_findings_json(raw_content: str) -> List[RawBotFindingModel]:
    """Parse structured JSON response string from LLM into `RawBotFindingModel` records."""
    cleaned = raw_content.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        payload: Optional[Any] = json.loads(cleaned)
    except json.JSONDecodeError:
        payload = _salvage_truncated_findings_payload(cleaned)
    if not isinstance(payload, dict):
        return []
    raw_list = payload.get("findings")
    if not isinstance(raw_list, list):
        return []

    analysis_text = str(payload.get("analysis") or "").strip()
    parsed_findings: List[RawBotFindingModel] = []
    for item in raw_list:
        if not isinstance(item, dict):
            continue
        rule_id = re.sub(r"^RULE\s*", "", str(item.get("rule_id", "")).strip().upper()).strip("[] ")
        rule_id = re.sub(r"[\s:]+L\d+(?:\s*[-–]\s*L?\d+)?$", "", rule_id).strip()
        vc_str = str(item.get("violating_code", "")).strip()
        orig_lines = str(item.get("original_lines", ""))
        repl_lines = str(item.get("replacement_lines", ""))
        has_code_anchor = bool(vc_str or orig_lines.strip() or repl_lines.strip())
        msg = str(item.get("message") or item.get("reason") or item.get("description") or "").strip()
        if not msg:
            # Recover grounded findings whose trailing `message` was truncated/corrupted by the LLM JSON output
            if not rule_id or not has_code_anchor:
                continue
            analysis_upper = analysis_text.upper()
            if analysis_text and rule_id in analysis_upper and "NO VIOLATION" not in analysis_upper:
                msg = analysis_text
            elif vc_str:
                msg = f"Potential {rule_id} violation at `{vc_str}`."
            else:
                continue
        raw_s = item.get("start_line", 1)
        raw_e = item.get("end_line", raw_s)
        if isinstance(raw_s, str):
            s_digits = re.sub(r"[^0-9]", "", raw_s)
            start_raw: Any = int(s_digits) if s_digits else 1
        else:
            start_raw = raw_s
        if isinstance(raw_e, str):
            e_digits = re.sub(r"[^0-9]", "", raw_e)
            end_raw: Any = int(e_digits) if e_digits else start_raw
        else:
            end_raw = raw_e
        if not rule_id or not isinstance(start_raw, int) or not isinstance(end_raw, int):
            continue
        sev_raw = str(item.get("severity", "MUST_FIX")).strip().upper()
        sev = ReviewSeverity.MUST_FIX
        for cand in ReviewSeverity:
            if cand.value == sev_raw:
                sev = cand
                break
        parsed_findings.append(
            RawBotFindingModel(
                rule_id=rule_id,
                severity=sev,
                start_line=max(1, min(start_raw, end_raw)),
                end_line=max(1, max(start_raw, end_raw)),
                violating_code=vc_str,
                message=msg,
                original_lines=orig_lines,
                replacement_lines=repl_lines,
            )
        )
    return parsed_findings


_SHARED_LLAMA_INSTANCES: Dict[str, Any] = {}


def _close_all_shared_llama_instances() -> None:
    """Explicitly close cached `Llama` contexts before C++ static destructors run on exit."""
    instances = list(_SHARED_LLAMA_INSTANCES.values())
    _SHARED_LLAMA_INSTANCES.clear()
    for inst in instances:
        close_fn = getattr(inst, "close", None)
        if callable(close_fn):
            close_fn()


atexit.register(_close_all_shared_llama_instances)


class LlamaCppBackend:
    """Offline local in-process GGUF reviewer powered by `llama-cpp-python`."""

    def __init__(self, model_path: Optional[Path] = None, auto_prefetch: bool = False) -> None:
        """Configure local GGUF model backend."""
        self.model_path = (model_path if model_path is not None else resolve_default_model_path()).resolve()
        self.auto_prefetch = auto_prefetch

    @property
    def backend_id(self) -> str:
        """Return deterministic backend identifier incorporating model filename and size."""
        size_tag = self.model_path.stat().st_size if self.model_path.is_file() else 0
        return f"llamacpp:{self.model_path.name}:{size_tag}:{PROMPT_SCHEMA_VERSION}"

    def _get_llama(self) -> Any:
        """Lazily initialize and cache the `llama_cpp.Llama` runtime singleton in-process."""
        if not self.model_path.is_file():
            if self.auto_prefetch:
                prefetch_default_model(self.model_path)
            else:
                raise FileNotFoundError(
                    f"Offline GGUF model not found at {self.model_path}. "
                    f"Run 'python tools/bot_review.py prefetch' once while online."
                )

        key = str(self.model_path)
        if key not in _SHARED_LLAMA_INSTANCES:
            from llama_cpp import Llama, LlamaRAMCache

            raw_threads = os.environ.get("BOT_REVIEW_THREADS", "").strip()
            threads = (
                max(1, min(int(raw_threads), 16)) if raw_threads.isdigit() else max(2, min(os.cpu_count() or 4, 8))
            )
            raw_ctx = os.environ.get("BOT_REVIEW_CONTEXT_TOKENS", "").strip()
            n_ctx = max(2048, int(raw_ctx)) if raw_ctx.isdigit() else DEFAULT_LLM_CONTEXT_TOKENS
            llm = Llama(
                model_path=key,
                n_ctx=n_ctx,
                n_batch=min(DEFAULT_LLM_BATCH_TOKENS, n_ctx),
                n_ubatch=min(DEFAULT_LLM_BATCH_TOKENS, n_ctx),
                n_gpu_layers=-1,
                n_threads=threads,
                n_threads_batch=threads,
                seed=DEFAULT_LLM_SEED,
                verbose=False,
            )
            llm.set_cache(LlamaRAMCache(capacity_bytes=DEFAULT_LLM_RAM_CACHE_BYTES))
            _SHARED_LLAMA_INSTANCES[key] = llm
        return _SHARED_LLAMA_INSTANCES[key]

    def _resolve_context_window(self, llm: Any) -> int:
        """Return active `n_ctx` for `llm`, falling back to env config or `DEFAULT_LLM_CONTEXT_TOKENS`."""
        n_ctx_fn = getattr(llm, "n_ctx", None)
        if callable(n_ctx_fn):
            return int(n_ctx_fn())
        raw_ctx = os.environ.get("BOT_REVIEW_CONTEXT_TOKENS", "").strip()
        return max(2048, int(raw_ctx)) if raw_ctx.isdigit() else DEFAULT_LLM_CONTEXT_TOKENS

    @staticmethod
    def _estimate_prompt_tokens(llm: Any, messages: Sequence[Dict[str, str]]) -> int:
        """Estimate prompt tokens using `llm.tokenize` when available, else conservative chars/token."""
        tokenize_fn = getattr(llm, "tokenize", None)
        total = 0
        for idx, msg in enumerate(messages):
            content = msg.get("content", "")
            if callable(tokenize_fn):
                total += len(tokenize_fn(content.encode("utf-8"), add_bos=(idx == 0)))
            else:
                total += (len(content) + CHARS_PER_TOKEN_CONSERVATIVE - 1) // CHARS_PER_TOKEN_CONSERVATIVE
            total += CHAT_TEMPLATE_OVERHEAD_TOKENS
        return total

    @staticmethod
    def _trim_chunk_for_token_budget(chunk: DiffChunkModel, excess_tokens: int) -> DiffChunkModel:
        """Return a copy of `chunk` with context (then diff) shortened to shed `excess_tokens`."""
        remaining_chars = max(excess_tokens * CHARS_PER_TOKEN_TRIM_STEP, MIN_TRIM_CHARS)
        new_context = chunk.numbered_context
        new_diff = chunk.diff_text
        if new_context:
            cut = min(len(new_context), remaining_chars)
            new_context = new_context[:-cut]
            remaining_chars -= cut
        if remaining_chars > 0 and new_diff:
            cut = min(len(new_diff), remaining_chars)
            new_diff = new_diff[:-cut]
        return chunk.model_copy(update={"numbered_context": new_context, "diff_text": new_diff})

    def evaluate_chunk(
        self,
        *,
        bot_name: str,
        repo_name: str,
        chunk: DiffChunkModel,
        rules: Sequence[DocRuleSectionModel],
    ) -> List[RawBotFindingModel]:
        """Run deterministic (`temperature=0.0`) GGUF inference on `chunk`, splitting/trimming to fit `n_ctx`."""
        llm = self._get_llama()
        raw_max_out = os.environ.get("BOT_REVIEW_MAX_OUTPUT_TOKENS", "").strip()
        max_tokens = max(64, int(raw_max_out)) if raw_max_out.isdigit() else DEFAULT_LLM_MAX_OUTPUT_TOKENS
        disable_grammar = os.environ.get("BOT_REVIEW_DISABLE_GRAMMAR", "").strip().lower() in ("1", "true", "yes")
        n_ctx = self._resolve_context_window(llm)
        max_prompt_tokens = max(512, n_ctx - max_tokens - CONTEXT_SAFETY_MARGIN_TOKENS)

        pending_batches: List[Sequence[DocRuleSectionModel]] = [rules]
        all_findings: List[RawBotFindingModel] = []
        while pending_batches:
            batch_rules = pending_batches.pop(0)
            active_chunk = chunk
            messages = _build_review_messages(
                bot_name=bot_name,
                repo_name=repo_name,
                chunk=active_chunk,
                rules=batch_rules,
            )
            prompt_tokens = self._estimate_prompt_tokens(llm, messages)
            if prompt_tokens > max_prompt_tokens and len(batch_rules) > 1:
                mid = len(batch_rules) // 2
                pending_batches[0:0] = [batch_rules[:mid], batch_rules[mid:]]
                continue

            for _ in range(MAX_CHUNK_TRIM_ATTEMPTS):
                if prompt_tokens <= max_prompt_tokens or (
                    not active_chunk.numbered_context and not active_chunk.diff_text
                ):
                    break
                active_chunk = self._trim_chunk_for_token_budget(active_chunk, prompt_tokens - max_prompt_tokens)
                messages = _build_review_messages(
                    bot_name=bot_name,
                    repo_name=repo_name,
                    chunk=active_chunk,
                    rules=batch_rules,
                )
                prompt_tokens = self._estimate_prompt_tokens(llm, messages)

            completion_kwargs: Dict[str, Any] = {
                "messages": messages,
                "temperature": 0.0,
                "max_tokens": max_tokens,
                "seed": DEFAULT_LLM_SEED,
            }
            if not disable_grammar:
                completion_kwargs["response_format"] = {"type": "json_object"}
            completion = llm.create_chat_completion(**completion_kwargs)
            choices = completion.get("choices", []) if isinstance(completion, dict) else []
            if not choices:
                continue
            msg_obj = choices[0].get("message", {})
            content = str(msg_obj.get("content", ""))
            all_findings.extend(_parse_llm_findings_json(content))
        return all_findings


class LocalHttpBackend:
    """Optional OpenAI-compatible local HTTP endpoint backend (e.g. Ollama / `llama-server`)."""

    def __init__(self, endpoint_url: str, model_name: str = "qwen2.5-coder:3b") -> None:
        """Configure local HTTP chat-completions endpoint."""
        self.endpoint_url = endpoint_url.rstrip("/")
        self.model_name = model_name

    @property
    def backend_id(self) -> str:
        """Return deterministic backend identifier for HTTP local server."""
        return f"http:{self.endpoint_url}:{self.model_name}:{PROMPT_SCHEMA_VERSION}"

    def evaluate_chunk(
        self,
        *,
        bot_name: str,
        repo_name: str,
        chunk: DiffChunkModel,
        rules: Sequence[DocRuleSectionModel],
    ) -> List[RawBotFindingModel]:
        """POST chat completion request with `temperature=0.0` to local endpoint."""
        url = (
            self.endpoint_url
            if self.endpoint_url.endswith("/chat/completions")
            else f"{self.endpoint_url}/v1/chat/completions"
        )
        messages = _build_review_messages(
            bot_name=bot_name,
            repo_name=repo_name,
            chunk=chunk,
            rules=rules,
        )
        req_payload = json.dumps(
            {
                "model": self.model_name,
                "messages": messages,
                "temperature": 0.0,
                "response_format": {"type": "json_object"},
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=req_payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=120) as resp:
            raw_resp = json.loads(resp.read().decode("utf-8"))
        choices = raw_resp.get("choices", []) if isinstance(raw_resp, dict) else []
        if not choices:
            return []
        content = str(choices[0].get("message", {}).get("content", ""))
        return _parse_llm_findings_json(content)


def build_default_llm_backend(auto_prefetch: bool = False) -> LLMReviewBackend:
    """Instantiate configured offline LLM backend (`BOT_REVIEW_ENDPOINT` or default `LlamaCppBackend`)."""
    endpoint = os.environ.get("BOT_REVIEW_ENDPOINT", "").strip()
    if endpoint:
        http_model = os.environ.get("BOT_REVIEW_HTTP_MODEL", "qwen2.5-coder:3b").strip()
        return LocalHttpBackend(endpoint_url=endpoint, model_name=http_model)
    return LlamaCppBackend(auto_prefetch=auto_prefetch)


def is_path_excluded_from_bot_review(file_path: str) -> bool:
    """Return True if `file_path` is ignored, generated, binary, or a test fixture corpus."""
    norm = file_path.replace("\\", "/").strip().lstrip("./")
    if not norm or is_file_ignored(norm):
        return True
    for pattern in EXCLUDED_REVIEW_GLOBS:
        if fnmatch.fnmatch(norm, pattern):
            return True
        if pattern.startswith("**/") and fnmatch.fnmatch(norm, pattern[3:]):
            return True
    return False


class DiffExtractor:
    """Extracts structured `DiffChunkModel` hunks and post-edit file lines from Git or raw unified diffs."""

    def __init__(self, repo_root: Path) -> None:
        """Bind extractor to `repo_root`."""
        self.repo_root = repo_root.resolve()

    def _run_git(self, args: Sequence[str]) -> subprocess.CompletedProcess[str]:
        """Run a read-only git command in `self.repo_root`."""
        return subprocess.run(
            ["git", *args],
            cwd=str(self.repo_root),
            capture_output=True,
            text=True,
            errors="replace",
            check=False,
        )

    def resolve_verify_target_revision(self) -> Optional[str]:
        """Determine diff target for `./tools/verify.py`: `'working'`, `'merge-base..HEAD'`, or `None`."""
        status_proc = self._run_git(["status", "--porcelain", "--untracked-files=all"])
        if status_proc.returncode == 0 and status_proc.stdout.strip():
            for raw_line in status_proc.stdout.splitlines():
                if len(raw_line) >= 4:
                    path_part = raw_line[3:].strip()
                    if " -> " in path_part:
                        path_part = path_part.split(" -> ", 1)[1].strip()
                    if not is_path_excluded_from_bot_review(path_part):
                        return "working"

        for candidate_base in ("origin/main", "main", "origin/master", "master"):
            verify_ref = self._run_git(["rev-parse", "--verify", "--quiet", candidate_base])
            if verify_ref.returncode != 0:
                continue
            mb_proc = self._run_git(["merge-base", "HEAD", candidate_base])
            head_proc = self._run_git(["rev-parse", "HEAD"])
            if mb_proc.returncode == 0 and head_proc.returncode == 0:
                mb_sha = mb_proc.stdout.strip()
                head_sha = head_proc.stdout.strip()
                if mb_sha and head_sha and mb_sha != head_sha:
                    return f"{mb_sha}..{head_sha}"
                return None
        return None

    def read_new_file_lines(self, revision: str, file_path: str) -> Optional[List[str]]:
        """Read post-change text lines for `file_path` at `revision` (`'working'` or commit/range)."""
        if revision == "working":
            disk_path = self.repo_root / file_path
            if not disk_path.is_file():
                return None
            try:
                raw_bytes = disk_path.read_bytes()
            except OSError:
                return None
            if b"\x00" in raw_bytes[:4096]:
                return None
            return raw_bytes.decode("utf-8", errors="replace").splitlines()

        target_commit = revision.split("..")[-1].strip() if ".." in revision else revision.strip()
        show_proc = self._run_git(["show", f"{target_commit}:{file_path}"])
        if show_proc.returncode != 0:
            return None
        return show_proc.stdout.splitlines()

    def extract_chunks(
        self,
        revision: str,
        only_file: Optional[str] = None,
    ) -> Tuple[Dict[str, List[str]], List[DiffChunkModel]]:
        """Extract `(file_lines_map, diff_chunks)` for `revision` (`'working'`, `<sha>`, or `<base>..<head>`)."""
        path_args = ["--", only_file] if only_file else []
        if revision == "working":
            diff_proc = self._run_git(["diff", "--unified=3", "HEAD", *path_args])
            raw_diff = diff_proc.stdout if diff_proc.returncode == 0 else ""
        elif ".." in revision:
            diff_proc = self._run_git(["diff", "--unified=3", revision, *path_args])
            raw_diff = diff_proc.stdout if diff_proc.returncode == 0 else ""
        else:
            diff_proc = self._run_git(
                ["diff-tree", "--root", "-p", "--unified=3", "--no-commit-id", revision, *path_args]
            )
            raw_diff = diff_proc.stdout if diff_proc.returncode == 0 else ""

        file_lines_map, chunks = self.parse_unified_diff_into_chunks(
            raw_diff=raw_diff,
            line_loader=lambda fp: self.read_new_file_lines(revision, fp),
        )

        if revision == "working":
            untracked_proc = self._run_git(["ls-files", "--others", "--exclude-standard", *path_args])
            if untracked_proc.returncode == 0:
                for rel_raw in untracked_proc.stdout.splitlines():
                    rel_path = rel_raw.strip()
                    if not rel_path or rel_path in file_lines_map or is_path_excluded_from_bot_review(rel_path):
                        continue
                    lines = self.read_new_file_lines("working", rel_path)
                    if not lines:
                        continue
                    file_lines_map[rel_path] = lines
                    for start_idx in range(0, len(lines), MAX_HUNK_ADDED_LINES_PER_CHUNK):
                        slice_lines = lines[start_idx : start_idx + MAX_HUNK_ADDED_LINES_PER_CHUNK]
                        slice_start_ln = start_idx + 1
                        slice_end_ln = start_idx + len(slice_lines)
                        added_nums = list(range(slice_start_ln, slice_end_ln + 1))
                        synth_diff = f"@@ -0,0 +{slice_start_ln},{len(slice_lines)} @@\n" + "\n".join(
                            f"+{ln}" for ln in slice_lines
                        )
                        numbered = "\n".join(
                            f"L{idx}: {ln}" for idx, ln in enumerate(slice_lines, start=slice_start_ln)
                        )
                        chunks.append(
                            DiffChunkModel(
                                file_path=rel_path,
                                diff_text=synth_diff[:MAX_DIFF_CHARS_PER_CALL],
                                numbered_context=numbered[:MAX_CONTEXT_CHARS_PER_CALL],
                                added_lines=added_nums,
                                start_line=slice_start_ln,
                                end_line=slice_end_ln,
                            )
                        )

        return file_lines_map, chunks

    @staticmethod
    def parse_unified_diff_into_chunks(
        *,
        raw_diff: str,
        line_loader: Any,
        allow_excluded_paths: bool = False,
    ) -> Tuple[Dict[str, List[str]], List[DiffChunkModel]]:
        """Parse a multi-file unified diff string into `DiffChunkModel` records."""
        file_lines_map: Dict[str, List[str]] = {}
        chunks: List[DiffChunkModel] = []

        file_sections = re.split(r"(?m)^diff --git ", raw_diff)
        for sec in file_sections:
            if not sec.strip():
                continue
            sec_lines = sec.splitlines()
            plus_file: Optional[str] = None
            for line in sec_lines[:8]:
                if line.startswith("+++ b/"):
                    plus_file = line[6:].strip()
                    break
            if not plus_file or (not allow_excluded_paths and is_path_excluded_from_bot_review(plus_file)):
                continue

            new_lines = line_loader(plus_file)
            if new_lines is None:
                continue
            file_lines_map[plus_file] = new_lines

            current_hunk_lines: List[str] = []
            current_hunk_chars: int = 0
            current_added: List[int] = []
            new_cursor = 0

            def _build_windowed_numbered_context(added_lns: Sequence[int]) -> str:
                visible_lns: Set[int] = set()
                for ln in added_lns:
                    low = max(1, ln - CONTEXT_PADDING_LINES)
                    high = min(len(new_lines), ln + CONTEXT_PADDING_LINES)
                    for idx in range(low, high + 1):
                        visible_lns.add(idx)
                ordered = sorted(visible_lns)
                out_lines: List[str] = []
                prev_ln = 0
                for ln_no in ordered:
                    if prev_ln and ln_no > prev_ln + 1:
                        out_lines.append("...")
                    out_lines.append(f"L{ln_no}: {new_lines[ln_no - 1]}")
                    prev_ln = ln_no
                return "\n".join(out_lines)[:MAX_CONTEXT_CHARS_PER_CALL]

            def _flush_hunk() -> None:
                nonlocal current_hunk_lines, current_hunk_chars, current_added
                if not current_hunk_lines or not current_added:
                    current_hunk_lines = []
                    current_hunk_chars = 0
                    current_added = []
                    return
                numbered = _build_windowed_numbered_context(current_added)
                chunks.append(
                    DiffChunkModel(
                        file_path=plus_file,
                        diff_text="\n".join(current_hunk_lines)[:MAX_DIFF_CHARS_PER_CALL],
                        numbered_context=numbered,
                        added_lines=list(current_added),
                        start_line=min(current_added),
                        end_line=max(current_added),
                    )
                )
                current_hunk_lines = []
                current_hunk_chars = 0
                current_added = []

            current_hunk_header = ""
            for raw_l in sec_lines:
                h_match = UNIFIED_HUNK_HEADER_RE.match(raw_l)
                if h_match:
                    if current_hunk_chars >= (MAX_DIFF_CHARS_PER_CALL - 800):
                        _flush_hunk()
                    current_hunk_header = raw_l
                    current_hunk_lines.append(raw_l)
                    current_hunk_chars += len(raw_l) + 1
                    new_cursor = int(h_match.group(3))
                    continue
                if not current_hunk_header:
                    continue
                current_hunk_lines.append(raw_l)
                current_hunk_chars += len(raw_l) + 1
                if raw_l.startswith("+") and not raw_l.startswith("+++"):
                    current_added.append(new_cursor)
                    new_cursor += 1
                    if (
                        len(current_added) >= MAX_HUNK_ADDED_LINES_PER_CHUNK
                        or current_hunk_chars >= MAX_DIFF_CHARS_PER_CALL
                    ):
                        _flush_hunk()
                        current_hunk_lines = [current_hunk_header]
                        current_hunk_chars = len(current_hunk_header) + 1
                elif raw_l.startswith("-") and not raw_l.startswith("---"):
                    continue
                elif not raw_l.startswith("\\"):
                    new_cursor += 1

            _flush_hunk()

        return file_lines_map, chunks


class BotDiffReviewer:
    """Orchestrates documentation routing, caching, suppression, patch synthesis, and persistence."""

    def __init__(
        self,
        *,
        repo_root: Path,
        backend: Optional[LLMReviewBackend] = None,
        persona: Optional[BotPersonaConfigModel] = None,
        review_store: Optional[SQLiteReviewStore] = None,
        cache: Optional[BotReviewCache] = None,
        feedback_dir: Optional[Path] = None,
        use_cache: bool = True,
    ) -> None:
        """Initialize `BotDiffReviewer` for `repo_root`."""
        self.repo_root = repo_root.resolve()
        self.persona = persona if persona is not None else resolve_bot_persona(self.repo_root)
        self.backend = backend if backend is not None else build_default_llm_backend(auto_prefetch=False)
        self.doc_index = DocumentationIndex(self.repo_root)
        self.extractor = DiffExtractor(self.repo_root)
        self.review_store = (
            review_store
            if review_store is not None
            else SQLiteReviewStore(self.repo_root / self.persona.review_db_relpath)
        )
        self.cache = cache if cache is not None else BotReviewCache(self.repo_root / self.persona.cache_db_relpath)
        self.feedback_dir = (
            feedback_dir.resolve() if feedback_dir is not None else (self.repo_root / "feedback").resolve()
        )
        self.exporter = MarkdownReviewExporter(self.repo_root)
        self.use_cache = use_cache

    def _collect_rejected_fingerprints(self) -> Set[str]:
        """Union `REJECTED` fingerprints from SQLite store and committed `feedback/CR*.md` files."""
        rejected = set(self.review_store.get_rejected_bot_fingerprints())
        rejected.update(self.exporter.get_rejected_fingerprints_from_dir(self.feedback_dir))
        return rejected

    def evaluate_chunks(
        self,
        *,
        revision: str,
        file_lines_map: Dict[str, List[str]],
        chunks: Sequence[DiffChunkModel],
        rule_ids: Optional[Sequence[str]] = None,
        max_llm_calls: Optional[int] = None,
    ) -> BotRunResultModel:
        """Evaluate pre-extracted `chunks` without mutating SQLite (used by both live runs and unit suites)."""
        result = BotRunResultModel(
            bot_name=self.persona.bot_name,
            bot_icon=self.persona.bot_icon,
            revision=revision,
            reviewed_files=sorted(file_lines_map.keys()),
        )
        if not chunks:
            return result

        env_cap_raw = os.environ.get("BOT_REVIEW_MAX_LLM_CALLS", "0").strip()
        env_cap = int(env_cap_raw) if env_cap_raw.isdigit() else 0
        effective_cap = max_llm_calls if max_llm_calls is not None else env_cap

        suppressions_by_file = {
            fp: SuppressionScanner.parse_file_suppressions(lines) for fp, lines in file_lines_map.items()
        }
        rejected_fps = self._collect_rejected_fingerprints()
        seen_fingerprints: Set[str] = set()
        commit_tag = revision.split("..")[-1] if ".." in revision else revision

        prepared_chunks: List[Tuple[DiffChunkModel, Any, List[DocRuleSectionModel]]] = []
        for chunk in chunks:
            rules = self.doc_index.route_rules_for_file(chunk.file_path, rule_ids=rule_ids)
            if not rules:
                continue

            file_sup = suppressions_by_file.get(chunk.file_path, FileSuppressionsModel())
            active_rules = [
                r
                for r in rules
                if not ("*" in file_sup.file_wide_rules or r.rule_id.upper() in file_sup.file_wide_rules)
            ]
            if not active_rules:
                result.suppressed_count += 1
                continue

            prepared_chunks.append((chunk, file_sup, active_rules))

        findings_by_slot: List[List[RawBotFindingModel]] = [[] for _ in prepared_chunks]
        uncached_by_digest: Dict[str, List[Tuple[int, DiffChunkModel, List[DocRuleSectionModel], str]]] = {}
        digest_order: List[str] = []

        for slot_idx, (chunk, _file_sup, active_rules) in enumerate(prepared_chunks):
            rule_batches = _partition_rule_batches(active_rules)
            for batch_rules in rule_batches:
                rules_digest = hashlib.sha256(
                    "|".join(f"{r.rule_id}:{r.sha256}" for r in batch_rules).encode("utf-8")
                ).hexdigest()[:16]
                cache_key = hashlib.sha256(
                    f"{self.backend.backend_id}|{rules_digest}|{chunk.file_path}|{chunk.diff_text}|{chunk.numbered_context}".encode(
                        "utf-8"
                    )
                ).hexdigest()

                batch_findings: Optional[List[RawBotFindingModel]] = None
                if self.use_cache:
                    batch_findings = self.cache.get(cache_key)
                    if batch_findings is not None:
                        result.cache_hits += 1
                        findings_by_slot[slot_idx].extend(batch_findings)
                        continue

                if rules_digest not in uncached_by_digest:
                    uncached_by_digest[rules_digest] = []
                    digest_order.append(rules_digest)
                uncached_by_digest[rules_digest].append((slot_idx, chunk, batch_rules, cache_key))

        # Order digests lexicographically by their rule-ID tuple so rule batches sharing a
        # common prefix (e.g. AGENTS.* + PCB.* before AGENTS.* + PCB.* + URDF.*) run adjacently
        # and reuse llama.cpp's KV-cache prefix across consecutive calls.
        digest_order.sort(key=lambda d: tuple(r.rule_id for r in uncached_by_digest[d][0][2]))
        total_uncached = sum(len(items) for items in uncached_by_digest.values())
        ci_progress = total_uncached > 0 and os.environ.get("CI", "").strip().lower() in ("1", "true")
        capped_target = min(total_uncached, effective_cap) if effective_cap > 0 else total_uncached
        if ci_progress:
            cap_note = (
                f" (capped at {effective_cap} call(s))" if effective_cap > 0 and total_uncached > effective_cap else ""
            )
            print(
                f"   🤖 [{self.persona.bot_name}] Evaluating {capped_target}/{total_uncached} uncached hunk-batch(es)"
                f"{cap_note} ({result.cache_hits} cache hit(s))...",
                flush=True,
            )
        completed_uncached = 0
        for rules_digest in digest_order:
            if effective_cap > 0 and completed_uncached >= effective_cap:
                break
            for slot_idx, chunk, batch_rules, cache_key in uncached_by_digest[rules_digest]:
                if effective_cap > 0 and completed_uncached >= effective_cap:
                    break
                started_at = datetime.now(timezone.utc)
                batch_findings = self.backend.evaluate_chunk(
                    bot_name=self.persona.bot_name,
                    repo_name=self.persona.repo_name,
                    chunk=chunk,
                    rules=batch_rules,
                )
                result.llm_calls += 1
                completed_uncached += 1
                if self.use_cache:
                    self.cache.put(cache_key, batch_findings)
                findings_by_slot[slot_idx].extend(batch_findings)
                if ci_progress:
                    elapsed_s = (datetime.now(timezone.utc) - started_at).total_seconds()
                    print(
                        f"      [{completed_uncached}/{capped_target}] "
                        f"{chunk.file_path}:L{chunk.start_line}-L{chunk.end_line} "
                        f"({len(batch_rules)} rules) -> {len(batch_findings)} finding(s) in {elapsed_s:.1f}s",
                        flush=True,
                    )
        if ci_progress and effective_cap > 0 and total_uncached > completed_uncached:
            print(
                f"   ⏭️  [{self.persona.bot_name}] Reached BOT_REVIEW_MAX_LLM_CALLS={effective_cap}; "
                f"{total_uncached - completed_uncached} uncached batch(es) deferred to subsequent cached/nightly runs.",
                flush=True,
            )

        for slot_idx, (chunk, file_sup, active_rules) in enumerate(prepared_chunks):
            raw_findings = findings_by_slot[slot_idx]
            rules_by_id = {r.rule_id.upper(): r for r in active_rules}
            file_lines = file_lines_map.get(chunk.file_path, [])
            full_file_text = "\n".join(file_lines)
            added_set = set(chunk.added_lines)

            for raw_f in raw_findings:
                rule_sec = rules_by_id.get(raw_f.rule_id.upper())
                if rule_sec is None and len(raw_f.rule_id) >= 5:
                    cand_upper = raw_f.rule_id.upper()
                    for r_cand in active_rules:
                        if (
                            r_cand.rule_id.upper() in cand_upper
                            or cand_upper in r_cand.heading.upper()
                            or cand_upper in r_cand.content.upper()
                        ):
                            rule_sec = r_cand
                            break
                if rule_sec is None:
                    continue

                vc_clean = raw_f.violating_code.strip()
                msg_clean = raw_f.message.strip()
                has_patch_anchor = bool(raw_f.original_lines.strip() or raw_f.replacement_lines.strip())
                if not msg_clean or (
                    GENERIC_UNGROUNDED_VIOLATION_RE.match(msg_clean) and not vc_clean and not has_patch_anchor
                ):
                    continue
                if vc_clean:
                    vc_first = re.sub(r"^L\d+:\s*", "", vc_clean.splitlines()[0].lstrip("+").strip())
                    if vc_first and vc_first not in full_file_text and vc_first not in chunk.diff_text:
                        continue

                if added_set:
                    near_added = any((raw_f.start_line - 2) <= ln <= (raw_f.end_line + 2) for ln in added_set)
                    if not near_added:
                        continue

                patch_text, start_ln, end_ln = PatchBuilder.build_unified_patch(
                    file_path=chunk.file_path,
                    file_lines=file_lines,
                    start_line=raw_f.start_line,
                    end_line=raw_f.end_line,
                    original_lines=raw_f.original_lines,
                    replacement_lines=raw_f.replacement_lines,
                )
                start_ln = max(1, min(start_ln, len(file_lines) if file_lines else start_ln))
                end_ln = max(start_ln, min(end_ln, len(file_lines) if file_lines else end_ln))

                if SuppressionScanner.is_suppressed(file_sup, rule_sec.rule_id, start_ln, end_ln):
                    result.suppressed_count += 1
                    continue

                snippet_lines = file_lines[start_ln - 1 : end_ln] if file_lines else []
                snippet = "\n".join(snippet_lines)
                bot_fp = compute_bot_fingerprint(rule_sec.rule_id, chunk.file_path, snippet)
                if bot_fp in seen_fingerprints:
                    continue
                seen_fingerprints.add(bot_fp)

                eff_severity = raw_f.severity
                if rule_sec.severity_cap is not None:
                    sev_rank = {
                        ReviewSeverity.NIT: 0,
                        ReviewSeverity.PROPOSAL: 1,
                        ReviewSeverity.MUST_FIX: 2,
                    }
                    if sev_rank[eff_severity] > sev_rank[rule_sec.severity_cap]:
                        eff_severity = rule_sec.severity_cap

                status = CommentStatus.REJECTED if bot_fp in rejected_fps else CommentStatus.OPEN
                if status == CommentStatus.REJECTED:
                    result.suppressed_count += 1

                doc_ref = f"@{rule_sec.doc_path}:L{rule_sec.heading_line}"
                formatted_body = raw_f.message
                if rule_sec.doc_path not in formatted_body:
                    formatted_body = f"[{rule_sec.rule_id}] ({doc_ref}) {formatted_body}"
                else:
                    formatted_body = f"[{rule_sec.rule_id}] {formatted_body}"

                det_uuid = str(
                    uuid_pkg.uuid5(
                        uuid_pkg.NAMESPACE_URL,
                        f"bot:{self.persona.repo_name}:{commit_tag}:{bot_fp}",
                    )
                )
                comment = CommentModel(
                    id=det_uuid[:8],
                    uuid=det_uuid,
                    file_path=chunk.file_path,
                    start_line=start_ln,
                    end_line=end_ln,
                    severity=eff_severity,
                    status=status,
                    body=elide_personal_info(formatted_body),
                    author=self.persona.bot_name,
                    code_snippet=elide_personal_info(snippet),
                    suggested_patch=elide_personal_info(patch_text),
                    rule_id=rule_sec.rule_id,
                    doc_path=rule_sec.doc_path,
                    bot_fingerprint=bot_fp,
                    is_bot=True,
                    created_at=datetime.now(timezone.utc).isoformat(),
                    resolved=status in NON_OPEN_COMMENT_STATUSES,
                    resolution_notes="Rejected previously" if status == CommentStatus.REJECTED else "",
                    commit=commit_tag,
                )
                result.findings.append(comment)
                if status == CommentStatus.OPEN:
                    match eff_severity:
                        case ReviewSeverity.MUST_FIX:
                            result.open_must_fix_count += 1
                        case ReviewSeverity.PROPOSAL:
                            result.open_proposal_count += 1
                        case ReviewSeverity.NIT:
                            result.open_nit_count += 1

        return result

    def review_revision(
        self,
        revision: str = "working",
        only_file: Optional[str] = None,
        persist: bool = True,
    ) -> BotRunResultModel:
        """Run bot diff review on `revision` and synchronize findings into SQLite and `CR*.md`."""
        file_lines_map, chunks = self.extractor.extract_chunks(revision=revision, only_file=only_file)
        run_result = self.evaluate_chunks(
            revision=revision,
            file_lines_map=file_lines_map,
            chunks=chunks,
        )
        if persist:
            self.persist_findings(revision=revision, findings=run_result.findings, only_file=only_file)
        return run_result

    def persist_findings(
        self,
        *,
        revision: str,
        findings: Sequence[CommentModel],
        only_file: Optional[str] = None,
    ) -> ReviewSessionModel:
        """Synchronize `findings` for `revision` into `SQLiteReviewStore` and `CR*.md` without clobbering human comments."""
        commit_tag = revision.split("..")[-1] if ".." in revision else revision
        session = self.review_store.load_session()
        if session is None:
            session = ReviewSessionModel(
                title=f"Code Review: {self.persona.repo_name}",
                repo_name=self.persona.repo_name,
                repo_root=str(self.repo_root),
                commit_hash=commit_tag,
                revisions=[commit_tag],
                created_at=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
            )

        existing_by_fp: Dict[str, CommentModel] = {}
        retained_comments: List[CommentModel] = []
        for existing in session.comments:
            matches_rev = comment_matches_revisions(existing, [commit_tag])
            matches_file = only_file is None or existing.file_path == only_file
            if existing.is_bot and matches_rev and matches_file:
                if existing.bot_fingerprint:
                    existing_by_fp[existing.bot_fingerprint] = existing
                if existing.status in NON_OPEN_COMMENT_STATUSES:
                    retained_comments.append(existing)
                continue
            retained_comments.append(existing)

        retained_fps = {(c.commit, c.bot_fingerprint) for c in retained_comments if c.is_bot and c.bot_fingerprint}
        for finding in findings:
            prev = existing_by_fp.get(finding.bot_fingerprint)
            if prev is not None and prev.status in NON_OPEN_COMMENT_STATUSES:
                continue
            if finding.bot_fingerprint and (finding.commit, finding.bot_fingerprint) in retained_fps:
                continue
            retained_comments.append(finding)

        session.comments = retained_comments
        if any(c.status == CommentStatus.OPEN for c in findings):
            session.auto_update_status_on_comment()
        self.review_store.save_session(session)

        cr_out = self.repo_root / self.persona.cr_md_relpath
        self.exporter.export_markdown(session, cr_out)
        if commit_tag:
            self.exporter.export_commit_markdown(session, commit_tag, self.feedback_dir)
        return session

    def check_merge_readiness(self, revisions: Sequence[str]) -> Dict[str, Any]:
        """Run bot diff review on `revisions` and verify zero open `MUST_FIX` review/bot comments remain."""
        target_revs = [r.strip() for r in revisions if r.strip()]
        if not target_revs:
            resolved = self.extractor.resolve_verify_target_revision()
            if resolved:
                target_revs = [resolved]

        for rev in target_revs:
            self.review_revision(revision=rev, persist=True)

        session = self.review_store.load_session()
        blocking: List[Dict[str, Any]] = []
        if session is not None and target_revs:
            for comment in session.comments:
                if (
                    comment.status == CommentStatus.OPEN
                    and comment.severity == ReviewSeverity.MUST_FIX
                    and comment_matches_revisions(comment, target_revs)
                ):
                    blocking.append(comment.model_dump(mode="json"))

        return {
            "merge_ready": len(blocking) == 0,
            "revisions": target_revs,
            "blocking_count": len(blocking),
            "blocking_comments": blocking,
        }
