"""Domain data models, enums, personas, and backend protocol for offline bot diff review (`SHUB` / `XERXES`).

Provides structured Pydantic schemas for parsed documentation rules, directive metadata,
diff chunks, raw LLM findings, source-file suppressions, persona configurations, and
run result summaries shared across `hardware` and `firmware`.
"""

from __future__ import annotations

from enum import Enum
from pathlib import Path
from typing import Dict, List, Optional, Protocol, Sequence, Set

from pydantic import BaseModel, Field

from model.code_review import CommentModel, ReviewSeverity


class DocRuleMode(str, Enum):
    """Enforcement lifecycle state of a parsed documentation section."""

    ENFORCE = "enforce"
    DRAFT = "draft"
    DISABLED = "disabled"
    WORKFLOW_ONLY = "workflow-only"
    IGNORE_DOC = "ignore-doc"


class BotPersonaConfigModel(BaseModel):
    """Repository-specific bot identity, icon asset, and database paths."""

    repo_name: str
    bot_name: str
    bot_icon: str
    cache_db_relpath: str
    review_db_relpath: str
    cr_md_relpath: str


HARDWARE_PERSONA = BotPersonaConfigModel(
    repo_name="hardware",
    bot_name="SHUB",
    bot_icon="/static/bot-shub.svg",
    cache_db_relpath="build/bot_review_cache.sqlite",
    review_db_relpath="build/code_review.sqlite",
    cr_md_relpath="build/CR.md",
)

FIRMWARE_PERSONA = BotPersonaConfigModel(
    repo_name="firmware",
    bot_name="XERXES",
    bot_icon="/static/bot-xerxes.svg",
    cache_db_relpath="target/bot_review_cache.sqlite",
    review_db_relpath="target/code_review.sqlite",
    cr_md_relpath="target/CR.md",
)


def resolve_bot_persona(repo_root: Path) -> BotPersonaConfigModel:
    """Resolve `SHUB` (`hardware`) or `XERXES` (`firmware`) persona from `repo_root`."""
    if (repo_root / "Cargo.toml").exists() or repo_root.name.lower() == "firmware":
        return FIRMWARE_PERSONA
    return HARDWARE_PERSONA


class ParsedDocDirectiveModel(BaseModel):
    """Structured representation of a parsed `<!-- bot-review: ... -->` directive."""

    mode: Optional[DocRuleMode] = None
    rule_id: str = ""
    severity_cap: Optional[ReviewSeverity] = None
    include_globs: List[str] = Field(default_factory=list)
    exclude_globs: List[str] = Field(default_factory=list)


class DocCompatibilityIssueModel(BaseModel):
    """Single validation error found in `AGENTS.md` or `docs/*.md`."""

    doc_path: str
    line_no: int
    message: str


class DocRuleSectionModel(BaseModel):
    """Parsed documentation section with rule ID, enforcement mode, and routing globs."""

    doc_path: str
    rule_id: str
    heading: str
    heading_line: int
    content: str
    mode: DocRuleMode = DocRuleMode.ENFORCE
    severity_cap: Optional[ReviewSeverity] = None
    include_globs: List[str] = Field(default_factory=list)
    exclude_globs: List[str] = Field(default_factory=list)
    sha256: str = ""


class DiffChunkModel(BaseModel):
    """Contiguous diff hunk group with surrounding 1-based new-file source context."""

    file_path: str
    diff_text: str
    numbered_context: str
    added_lines: List[int] = Field(default_factory=list)
    start_line: int = 1
    end_line: int = 1


class RawBotFindingModel(BaseModel):
    """Single structured finding emitted by the LLM backend prior to patch synthesis."""

    rule_id: str
    severity: ReviewSeverity = ReviewSeverity.MUST_FIX
    start_line: int
    end_line: int
    violating_code: str = ""
    message: str
    original_lines: str = ""
    replacement_lines: str = ""


class FileSuppressionsModel(BaseModel):
    """Parsed inline and file-wide `bot-review` suppression pragmas for one file."""

    file_wide_rules: Set[str] = Field(default_factory=set)
    line_rules: Dict[int, Set[str]] = Field(default_factory=dict)


class BotRunResultModel(BaseModel):
    """Summary returned by a `BotDiffReviewer` execution."""

    bot_name: str
    bot_icon: str
    revision: str
    reviewed_files: List[str] = Field(default_factory=list)
    findings: List[CommentModel] = Field(default_factory=list)
    open_must_fix_count: int = 0
    open_proposal_count: int = 0
    open_nit_count: int = 0
    suppressed_count: int = 0
    cache_hits: int = 0
    llm_calls: int = 0


class LLMReviewBackend(Protocol):
    """Protocol implemented by local in-process GGUF or mock/HTTP LLM backends."""

    @property
    def backend_id(self) -> str:
        """Unique identifier string incorporated into the content-addressed hunk cache."""
        ...

    def evaluate_chunk(
        self,
        *,
        bot_name: str,
        repo_name: str,
        chunk: DiffChunkModel,
        rules: Sequence[DocRuleSectionModel],
    ) -> List[RawBotFindingModel]:
        """Inspect `chunk` against `rules` and return structured findings."""
        ...
