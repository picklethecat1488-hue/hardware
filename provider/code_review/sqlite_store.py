"""SQLite backing store for code review database.

Provides robust, concurrent, atomic persistence for code review sessions,
file review statuses, inline comments, bot patch metadata, and review findings
using SQLite.
"""

import contextlib
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from typing import Dict, Generator, List, Optional, Set, Tuple
import uuid as uuid_pkg

from model.code_review import (
    NON_OPEN_COMMENT_STATUSES,
    CommentModel,
    CommentStatus,
    CommitUpdateModel,
    FileReviewStatus,
    FileStateModel,
    ReviewSessionModel,
    ReviewSeverity,
    ReviewStatus,
)
from provider.sanitizer import elide_personal_info

DEFAULT_REPO_NAME: str = "hardware"

REQUIRED_COMMENT_COLUMNS: Tuple[str, ...] = (
    "uuid",
    "commit_hash",
    "status",
    "resolution_notes",
    "suggested_patch",
    "rule_id",
    "doc_path",
    "bot_fingerprint",
    "is_bot",
)

COMMENT_SELECT_SQL: str = (
    "id, uuid, commit_hash, file_path, start_line, end_line, severity, status, body, author, "
    "code_snippet, suggested_patch, rule_id, doc_path, bot_fingerprint, is_bot, "
    "created_at, resolved, resolution_notes"
)


class SQLiteReviewStore:
    """SQLite persistence engine for the code review workstation."""

    def __init__(self, db_path: Path) -> None:
        """Initialize SQLite review store.

        Args:
            db_path: Path to the SQLite database file.
        """
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextlib.contextmanager
    def _get_connection(self) -> Generator[sqlite3.Connection, None, None]:
        """Create, configure, and safely close a SQLite connection with foreign keys enabled."""
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        self._ensure_schema(conn)
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _ensure_schema(self, conn: sqlite3.Connection) -> None:
        """Ensure schema tables and indices exist in connection."""
        cursor = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='commit_updates'")
        if not cursor.fetchone():
            self._init_schema_with_conn(conn)
            return
        cursor = conn.execute("PRAGMA table_info(comments)")
        cols = {row["name"] for row in cursor.fetchall()}
        if not all(req in cols for req in REQUIRED_COMMENT_COLUMNS):
            self._init_schema_with_conn(conn)

    def _init_schema(self) -> None:
        """Initialize tables and indices if they do not already exist."""
        with self._get_connection():
            pass

    def _init_schema_with_conn(self, conn: sqlite3.Connection) -> None:
        """Execute table creation and idempotent column migrations on connection."""
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS metadata (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS files (
                path TEXT PRIMARY KEY,
                status TEXT NOT NULL DEFAULT 'PENDING',
                notes TEXT NOT NULL DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS comments (
                id TEXT PRIMARY KEY,
                uuid TEXT,
                commit_hash TEXT NOT NULL DEFAULT '',
                file_path TEXT NOT NULL,
                start_line INTEGER NOT NULL,
                end_line INTEGER NOT NULL,
                severity TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'OPEN',
                body TEXT NOT NULL,
                author TEXT NOT NULL DEFAULT 'Reviewer',
                code_snippet TEXT NOT NULL DEFAULT '',
                suggested_patch TEXT NOT NULL DEFAULT '',
                rule_id TEXT NOT NULL DEFAULT '',
                doc_path TEXT NOT NULL DEFAULT '',
                bot_fingerprint TEXT NOT NULL DEFAULT '',
                is_bot INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT '',
                resolved INTEGER NOT NULL DEFAULT 0,
                resolution_notes TEXT NOT NULL DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS commit_updates (
                id TEXT PRIMARY KEY,
                session_uuid TEXT NOT NULL,
                original_commit TEXT NOT NULL,
                current_commit TEXT NOT NULL,
                action TEXT NOT NULL,
                notes TEXT NOT NULL DEFAULT '',
                timestamp TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_comments_file_path ON comments(file_path);
            CREATE INDEX IF NOT EXISTS idx_comments_severity ON comments(severity);
            CREATE INDEX IF NOT EXISTS idx_files_status ON files(status);
            CREATE INDEX IF NOT EXISTS idx_commit_updates_session ON commit_updates(session_uuid);
            """
        )
        cursor = conn.execute("PRAGMA table_info(comments)")
        cols = {row["name"] for row in cursor.fetchall()}
        if "uuid" not in cols:
            conn.execute("ALTER TABLE comments ADD COLUMN uuid TEXT")
        if "commit_hash" not in cols:
            conn.execute("ALTER TABLE comments ADD COLUMN commit_hash TEXT NOT NULL DEFAULT ''")
        if "status" not in cols:
            conn.execute("ALTER TABLE comments ADD COLUMN status TEXT NOT NULL DEFAULT 'OPEN'")
            conn.execute("UPDATE comments SET status = 'RESOLVED' WHERE resolved = 1 AND status = 'OPEN'")
        if "resolution_notes" not in cols:
            conn.execute("ALTER TABLE comments ADD COLUMN resolution_notes TEXT NOT NULL DEFAULT ''")
        if "suggested_patch" not in cols:
            conn.execute("ALTER TABLE comments ADD COLUMN suggested_patch TEXT NOT NULL DEFAULT ''")
        if "rule_id" not in cols:
            conn.execute("ALTER TABLE comments ADD COLUMN rule_id TEXT NOT NULL DEFAULT ''")
        if "doc_path" not in cols:
            conn.execute("ALTER TABLE comments ADD COLUMN doc_path TEXT NOT NULL DEFAULT ''")
        if "bot_fingerprint" not in cols:
            conn.execute("ALTER TABLE comments ADD COLUMN bot_fingerprint TEXT NOT NULL DEFAULT ''")
        if "is_bot" not in cols:
            conn.execute("ALTER TABLE comments ADD COLUMN is_bot INTEGER NOT NULL DEFAULT 0")

        conn.execute(
            "UPDATE comments SET status = CASE WHEN resolved = 1 THEN 'RESOLVED' ELSE 'OPEN' END "
            "WHERE status IS NULL OR status = ''"
        )

        null_uuid_rows = conn.execute("SELECT id FROM comments WHERE uuid IS NULL OR uuid = ''").fetchall()
        for r in null_uuid_rows:
            conn.execute("UPDATE comments SET uuid = ? WHERE id = ?", (str(uuid_pkg.uuid4()), r["id"]))

        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_comments_uuid ON comments(uuid)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_comments_commit ON comments(commit_hash)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_comments_status ON comments(status)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_comments_bot_fingerprint ON comments(bot_fingerprint)")

    @staticmethod
    def _parse_severity(sev_str: str) -> ReviewSeverity:
        """Resolve `ReviewSeverity` enum value without exception fallbacks."""
        for candidate in ReviewSeverity:
            if candidate.value == sev_str:
                return candidate
        return ReviewSeverity.MUST_FIX

    @staticmethod
    def _parse_comment_status(raw_status: str, is_resolved: bool) -> CommentStatus:
        """Resolve `CommentStatus` enum value without exception fallbacks."""
        for candidate in CommentStatus:
            if candidate.value == raw_status:
                if is_resolved and candidate == CommentStatus.OPEN:
                    return CommentStatus.RESOLVED
                return candidate
        return CommentStatus.RESOLVED if is_resolved else CommentStatus.OPEN

    @classmethod
    def _row_to_comment(cls, row: sqlite3.Row) -> CommentModel:
        """Hydrate a CommentModel from a SQLite row."""
        row_keys = set(row.keys())
        sev = cls._parse_severity(row["severity"])
        is_resolved = bool(row["resolved"])
        raw_status = row["status"] if ("status" in row_keys and row["status"]) else ""
        status = cls._parse_comment_status(raw_status, is_resolved)

        c_uuid = row["uuid"] if ("uuid" in row_keys and row["uuid"]) else str(uuid_pkg.uuid4())
        c_commit = row["commit_hash"] if ("commit_hash" in row_keys and row["commit_hash"]) else ""
        notes = row["resolution_notes"] if ("resolution_notes" in row_keys and row["resolution_notes"]) else ""
        patch = row["suggested_patch"] if ("suggested_patch" in row_keys and row["suggested_patch"]) else ""
        rule_id = row["rule_id"] if ("rule_id" in row_keys and row["rule_id"]) else ""
        doc_path = row["doc_path"] if ("doc_path" in row_keys and row["doc_path"]) else ""
        bot_fp = row["bot_fingerprint"] if ("bot_fingerprint" in row_keys and row["bot_fingerprint"]) else ""
        is_bot_flag = bool(row["is_bot"]) if "is_bot" in row_keys else False

        return CommentModel(
            id=row["id"],
            uuid=c_uuid,
            file_path=row["file_path"],
            start_line=row["start_line"],
            end_line=row["end_line"],
            severity=sev,
            status=status,
            body=row["body"],
            author=row["author"] or "Reviewer",
            code_snippet=row["code_snippet"] or "",
            suggested_patch=patch,
            rule_id=rule_id,
            doc_path=doc_path,
            bot_fingerprint=bot_fp,
            is_bot=is_bot_flag,
            created_at=row["created_at"] or "",
            resolved=status in NON_OPEN_COMMENT_STATUSES,
            resolution_notes=notes,
            commit=c_commit,
        )

    def load_session(self) -> Optional[ReviewSessionModel]:
        """Load full review session model from SQLite.

        Returns:
            ReviewSessionModel if records exist, otherwise None.
        """
        with self._get_connection() as conn:
            meta_rows = conn.execute("SELECT key, value FROM metadata").fetchall()
            if not meta_rows:
                return None

            meta: Dict[str, str] = {row["key"]: row["value"] for row in meta_rows}
            title = meta.get("title", "Code Review")
            session_uuid = meta.get("uuid", str(uuid_pkg.uuid4()))
            commit_hash = meta.get("commit_hash")
            original_commit = meta.get("original_commit")
            update_action = meta.get("update_action")
            summary = meta.get("summary", "")
            verdict_str = meta.get("verdict", ReviewStatus.IN_REVIEW.value)
            verdict = ReviewStatus.IN_REVIEW
            for v_cand in ReviewStatus:
                if v_cand.value == verdict_str:
                    verdict = v_cand
                    break

            repo_name = meta.get("repo_name", DEFAULT_REPO_NAME)
            revs_raw = meta.get("revisions", "[]")
            revisions: List[str] = []
            if revs_raw:
                try:
                    parsed_revs = json.loads(revs_raw)
                    if isinstance(parsed_revs, list):
                        revisions = [str(item) for item in parsed_revs]
                except json.JSONDecodeError:
                    revisions = []

            created_at = meta.get("created_at", "")
            updated_at = meta.get("updated_at", "")

            update_rows = conn.execute(
                "SELECT id, session_uuid, original_commit, current_commit, action, notes, timestamp "
                "FROM commit_updates ORDER BY timestamp ASC"
            ).fetchall()
            commit_history: List[CommitUpdateModel] = [
                CommitUpdateModel(
                    id=ur["id"],
                    session_uuid=ur["session_uuid"],
                    original_commit=ur["original_commit"],
                    current_commit=ur["current_commit"],
                    action=ur["action"],
                    notes=ur["notes"] or "",
                    timestamp=ur["timestamp"],
                )
                for ur in update_rows
            ]

            file_rows = conn.execute("SELECT path, status, notes FROM files ORDER BY path ASC").fetchall()
            files: Dict[str, FileStateModel] = {}
            for row in file_rows:
                f_stat = FileReviewStatus.PENDING
                for stat_cand in FileReviewStatus:
                    if stat_cand.value == row["status"]:
                        f_stat = stat_cand
                        break
                files[row["path"]] = FileStateModel(
                    path=row["path"],
                    status=f_stat,
                    notes=row["notes"] or "",
                )

            comment_rows = conn.execute(f"SELECT {COMMENT_SELECT_SQL} FROM comments ORDER BY created_at ASC").fetchall()
            comments: List[CommentModel] = [self._row_to_comment(row) for row in comment_rows]

            return ReviewSessionModel(
                title=title,
                uuid=session_uuid,
                commit_hash=commit_hash,
                original_commit=original_commit,
                update_action=update_action,
                commit_history=commit_history,
                summary=summary,
                verdict=verdict,
                repo_name=repo_name,
                revisions=revisions,
                files=files,
                comments=comments,
                created_at=created_at,
                updated_at=updated_at,
            )

    def save_session(self, session: ReviewSessionModel) -> None:
        """Atomically persist entire ReviewSessionModel into SQLite.

        Args:
            session: The review session model to store.
        """
        with self._get_connection() as conn:
            revs_json = json.dumps(session.revisions)
            meta_entries = [
                ("title", session.title),
                ("uuid", session.uuid),
                ("commit_hash", session.commit_hash or ""),
                ("original_commit", session.original_commit or ""),
                ("update_action", session.update_action or ""),
                ("summary", elide_personal_info(session.summary)),
                ("verdict", session.verdict.value),
                ("repo_name", session.repo_name),
                ("revisions", revs_json),
                ("created_at", session.created_at),
                ("updated_at", session.updated_at),
            ]
            for key, val in meta_entries:
                conn.execute(
                    "INSERT INTO metadata (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (key, val),
                )

            for upd in session.commit_history:
                conn.execute(
                    """
                    INSERT INTO commit_updates (id, session_uuid, original_commit, current_commit, action, notes, timestamp)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        original_commit=excluded.original_commit,
                        current_commit=excluded.current_commit,
                        action=excluded.action,
                        notes=excluded.notes,
                        timestamp=excluded.timestamp
                    """,
                    (
                        upd.id,
                        upd.session_uuid or session.uuid,
                        upd.original_commit,
                        upd.current_commit,
                        upd.action,
                        upd.notes,
                        upd.timestamp,
                    ),
                )

            current_paths = set(session.files.keys())
            if current_paths:
                placeholders = ",".join("?" for _ in current_paths)
                conn.execute(f"DELETE FROM files WHERE path NOT IN ({placeholders})", list(current_paths))
            else:
                conn.execute("DELETE FROM files")

            for f_state in session.files.values():
                conn.execute(
                    "INSERT INTO files (path, status, notes) VALUES (?, ?, ?) "
                    "ON CONFLICT(path) DO UPDATE SET status=excluded.status, notes=excluded.notes",
                    (f_state.path, f_state.status.value, f_state.notes),
                )

            current_cids = {c.id for c in session.comments}
            scope_commits = list(session.revisions) if session.revisions else []
            if session.commit_hash and session.commit_hash not in scope_commits:
                scope_commits.append(session.commit_hash)

            if scope_commits:
                commit_placeholders = ",".join("?" for _ in scope_commits)
                if current_cids:
                    placeholders = ",".join("?" for _ in current_cids)
                    conn.execute(
                        f"DELETE FROM comments WHERE (commit_hash IN ({commit_placeholders}) OR commit_hash = '') AND id NOT IN ({placeholders})",
                        scope_commits + list(current_cids),
                    )
                else:
                    conn.execute(
                        f"DELETE FROM comments WHERE commit_hash IN ({commit_placeholders}) OR commit_hash = ''",
                        scope_commits,
                    )
            else:
                if current_cids:
                    placeholders = ",".join("?" for _ in current_cids)
                    conn.execute(f"DELETE FROM comments WHERE id NOT IN ({placeholders})", list(current_cids))
                else:
                    conn.execute("DELETE FROM comments")

            for c in session.comments:
                self._upsert_comment_in_conn(conn, c)

    def save_comment(self, comment: CommentModel) -> None:
        """Upsert a single review comment.

        Args:
            comment: The comment model to save.
        """
        with self._get_connection() as conn:
            self._upsert_comment_in_conn(conn, comment)

    def _upsert_comment_in_conn(self, conn: sqlite3.Connection, comment: CommentModel) -> None:
        """Upsert a single comment in an active database connection."""
        c_uuid = comment.uuid or str(uuid_pkg.uuid4())
        body_clean = elide_personal_info(comment.body)
        snippet_clean = elide_personal_info(comment.code_snippet)
        patch_clean = elide_personal_info(comment.suggested_patch or "")
        notes_clean = elide_personal_info(comment.resolution_notes or "")
        if comment.resolved and comment.status == CommentStatus.OPEN:
            comment.status = CommentStatus.RESOLVED
        elif not comment.resolved and comment.status in NON_OPEN_COMMENT_STATUSES:
            comment.status = CommentStatus.OPEN
        is_resolved = 1 if comment.status in NON_OPEN_COMMENT_STATUSES else 0
        comment.resolved = bool(is_resolved)
        is_bot_int = 1 if comment.is_bot else 0

        existing = conn.execute(
            "SELECT id, uuid FROM comments WHERE uuid = ? OR id = ?",
            (c_uuid, comment.id),
        ).fetchone()

        if existing:
            target_id = existing["id"]
            if comment.id and comment.id != target_id:
                id_conflict = conn.execute(
                    "SELECT 1 FROM comments WHERE id = ? AND id != ?",
                    (comment.id, target_id),
                ).fetchone()
                if not id_conflict:
                    target_id = comment.id

            conn.execute(
                """
                UPDATE comments SET
                    id = ?,
                    uuid = ?,
                    commit_hash = ?,
                    file_path = ?,
                    start_line = ?,
                    end_line = ?,
                    severity = ?,
                    status = ?,
                    body = ?,
                    author = ?,
                    code_snippet = ?,
                    suggested_patch = ?,
                    rule_id = ?,
                    doc_path = ?,
                    bot_fingerprint = ?,
                    is_bot = ?,
                    created_at = ?,
                    resolved = ?,
                    resolution_notes = ?
                WHERE id = ?
                """,
                (
                    target_id,
                    c_uuid,
                    comment.commit or "",
                    comment.file_path,
                    comment.start_line,
                    comment.end_line,
                    comment.severity.value,
                    comment.status.value,
                    body_clean,
                    comment.author,
                    snippet_clean,
                    patch_clean,
                    comment.rule_id or "",
                    comment.doc_path or "",
                    comment.bot_fingerprint or "",
                    is_bot_int,
                    comment.created_at,
                    is_resolved,
                    notes_clean,
                    existing["id"],
                ),
            )
        else:
            conn.execute(
                """
                INSERT INTO comments (
                    id, uuid, commit_hash, file_path, start_line, end_line, severity, status, body,
                    author, code_snippet, suggested_patch, rule_id, doc_path, bot_fingerprint, is_bot,
                    created_at, resolved, resolution_notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    comment.id,
                    c_uuid,
                    comment.commit or "",
                    comment.file_path,
                    comment.start_line,
                    comment.end_line,
                    comment.severity.value,
                    comment.status.value,
                    body_clean,
                    comment.author,
                    snippet_clean,
                    patch_clean,
                    comment.rule_id or "",
                    comment.doc_path or "",
                    comment.bot_fingerprint or "",
                    is_bot_int,
                    comment.created_at,
                    is_resolved,
                    notes_clean,
                ),
            )

    def get_rejected_bot_fingerprints(self) -> Set[str]:
        """Return all `bot_fingerprint` values dismissed with `REJECTED` status in SQLite."""
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT bot_fingerprint FROM comments WHERE status = 'REJECTED' AND bot_fingerprint != ''"
            ).fetchall()
            return {str(r["bot_fingerprint"]) for r in rows if r["bot_fingerprint"]}

    def delete_comment(self, comment_id: str) -> None:
        """Delete a comment by its unique ID.

        Args:
            comment_id: Unique comment identifier.
        """
        with self._get_connection() as conn:
            conn.execute("DELETE FROM comments WHERE id = ?", (comment_id,))

    def save_file_state(self, file_state: FileStateModel) -> None:
        """Upsert a single file review state.

        Args:
            file_state: The file state model to save.
        """
        with self._get_connection() as conn:
            conn.execute(
                "INSERT INTO files (path, status, notes) VALUES (?, ?, ?) "
                "ON CONFLICT(path) DO UPDATE SET status=excluded.status, notes=excluded.notes",
                (file_state.path, file_state.status.value, file_state.notes),
            )

    def update_verdict(self, verdict: ReviewStatus, summary: Optional[str] = None) -> None:
        """Update review verdict and optional summary in metadata.

        Args:
            verdict: The review status verdict.
            summary: Optional executive summary text.
        """
        with self._get_connection() as conn:
            now_iso = datetime.now(timezone.utc).isoformat()
            conn.execute(
                "INSERT INTO metadata (key, value) VALUES ('verdict', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (verdict.value,),
            )
            conn.execute(
                "INSERT INTO metadata (key, value) VALUES ('updated_at', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (now_iso,),
            )
            if summary is not None:
                conn.execute(
                    "INSERT INTO metadata (key, value) VALUES ('summary', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (summary,),
                )

    def import_from_json(self, json_path: Path) -> ReviewSessionModel:
        """Import review session from a JSON state file into SQLite.

        Args:
            json_path: Path to the JSON state file.

        Returns:
            The loaded and imported ReviewSessionModel.
        """
        if not json_path.exists():
            raise FileNotFoundError(f"State file not found at {json_path}")
        with open(json_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        session = ReviewSessionModel.model_validate(data)
        self.save_session(session)
        return session

    def export_to_json(self, json_path: Path) -> None:
        """Export SQLite contents to a JSON state file.

        Args:
            json_path: Path to write the JSON state file.
        """
        session = self.load_session()
        if session is None:
            return
        json_path.parent.mkdir(parents=True, exist_ok=True)
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(session.model_dump(mode="json"), f, indent=2)

    def record_commit_update(
        self,
        session_uuid: str,
        original_commit: str,
        current_commit: str,
        action: str,
        notes: str = "",
    ) -> CommitUpdateModel:
        """Record and persist a commit update event (rebase, merge, amend, etc.).

        Args:
            session_uuid: UUID of the associated review session.
            original_commit: Pre-update commit hash or reference.
            current_commit: Post-update commit hash or reference.
            action: Update action performed (e.g. 'rebase', 'merge', 'update').
            notes: Optional explanatory notes.

        Returns:
            The created and persisted CommitUpdateModel.
        """
        update = CommitUpdateModel(
            session_uuid=session_uuid,
            original_commit=original_commit,
            current_commit=current_commit,
            action=action,
            notes=notes,
        )
        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT INTO commit_updates (id, session_uuid, original_commit, current_commit, action, notes, timestamp)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    original_commit=excluded.original_commit,
                    current_commit=excluded.current_commit,
                    action=excluded.action,
                    notes=excluded.notes,
                    timestamp=excluded.timestamp
                """,
                (
                    update.id,
                    update.session_uuid,
                    update.original_commit,
                    update.current_commit,
                    update.action,
                    update.notes,
                    update.timestamp,
                ),
            )
            conn.execute(
                "INSERT INTO metadata (key, value) VALUES ('commit_hash', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (current_commit,),
            )
            conn.execute(
                "INSERT INTO metadata (key, value) VALUES ('original_commit', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (original_commit,),
            )
            conn.execute(
                "INSERT INTO metadata (key, value) VALUES ('update_action', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (action,),
            )
        return update

    def get_commit_history(self, session_uuid: Optional[str] = None) -> List[CommitUpdateModel]:
        """Query stored commit updates, optionally filtered by session UUID.

        Args:
            session_uuid: Optional session UUID to filter records.

        Returns:
            List of CommitUpdateModel objects ordered chronologically.
        """
        with self._get_connection() as conn:
            if session_uuid:
                rows = conn.execute(
                    "SELECT id, session_uuid, original_commit, current_commit, action, notes, timestamp "
                    "FROM commit_updates WHERE session_uuid = ? ORDER BY timestamp ASC",
                    (session_uuid,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT id, session_uuid, original_commit, current_commit, action, notes, timestamp "
                    "FROM commit_updates ORDER BY timestamp ASC"
                ).fetchall()
            return [
                CommitUpdateModel(
                    id=r["id"],
                    session_uuid=r["session_uuid"],
                    original_commit=r["original_commit"],
                    current_commit=r["current_commit"],
                    action=r["action"],
                    notes=r["notes"] or "",
                    timestamp=r["timestamp"],
                )
                for r in rows
            ]

    def get_comment_by_uuid(self, comment_uuid: str) -> Optional[CommentModel]:
        """Find a comment by its unique UUID in SQLite.

        Args:
            comment_uuid: Unique UUID of comment to find.

        Returns:
            CommentModel if found, else None.
        """
        with self._get_connection() as conn:
            row = conn.execute(
                f"SELECT {COMMENT_SELECT_SQL} FROM comments WHERE uuid = ?",
                (comment_uuid,),
            ).fetchone()
            if not row:
                return None
            return self._row_to_comment(row)

    def get_comment_by_id(self, comment_id: str) -> Optional[CommentModel]:
        """Find a comment by its short ID or UUID in SQLite.

        Args:
            comment_id: Comment short ID or UUID.

        Returns:
            CommentModel if found, else None.
        """
        with self._get_connection() as conn:
            row = conn.execute(
                f"SELECT {COMMENT_SELECT_SQL} FROM comments WHERE id = ? OR uuid = ?",
                (comment_id, comment_id),
            ).fetchone()
            if not row:
                return None
            return self._row_to_comment(row)

    def update_comment_commit_hash(self, orig_commit: str, new_commit: str) -> int:
        """Update commit_hash for comments matching orig_commit to new_commit.

        Args:
            orig_commit: Original commit hash or 'working'.
            new_commit: New commit hash to re-key comments to.

        Returns:
            Number of comments updated.
        """
        with self._get_connection() as conn:
            cursor = conn.execute(
                "UPDATE comments SET commit_hash = ? WHERE commit_hash = ? OR (commit_hash = '' AND ? = 'working')",
                (new_commit, orig_commit, orig_commit),
            )
            count = cursor.rowcount
            conn.execute(
                "UPDATE metadata SET value = ? WHERE key = 'commit_hash' AND (value = ? OR (value = '' AND ? = 'working'))",
                (new_commit, orig_commit, orig_commit),
            )
            conn.commit()
            return count
