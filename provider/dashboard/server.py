"""HTTP server and REST API for unified Quake VCS Dashboard, Code Review, and Bug Report.

Serves the primary engineering diff workstation UI, DAG ancestor tree visualization,
working tree stage/unstage/discard/commit operations, commit split/combine,
merge conflict resolution, interactive line-by-line Code Review, and Bug Tracker.
"""

import base64
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import errno
import json
import mimetypes
import os
from pathlib import Path
import re
import socket
import sqlite3
import subprocess
import sys
import threading
import time
from typing import Any, Dict, List, Optional
import urllib.parse
import uuid

import jinja2

from model.bug_report import (
    BugAttachmentModel,
    BugCategory,
    BugReportModel,
    BugSeverity,
    BugStatus,
    ReviewTaskModel,
    ReviewTaskStatus,
)
from model.code_review import (
    CommentModel,
    CommentStatus,
    ReviewSessionModel,
    ReviewSeverity,
    ReviewStatus,
    SuppressScope,
)
from model.vcs import (
    BranchInfoModel,
    CommitBugTagModel,
    CommitNodeModel,
    DiffViewSessionModel,
    FileDiffModel,
    MergeConflictFileModel,
    WorkingTreeFileModel,
)
from provider.bug_report.server import BugReportServer, MAX_ATTACHMENT_SIZE_BYTES
from provider.code_review.server import ReviewServer
from provider.sanitizer import get_author_blacklist
from provider.vcs.git_engine import GitEngine, extract_line_snippet, get_git_root


def ensure_high_fd_limit(min_limit: int = 10240) -> int:
    """Raise process soft file descriptor limit (RLIMIT_NOFILE) up to hard limit.

    Args:
        min_limit: Target soft limit to achieve (defaults to 10240, capped at 65536).

    Returns:
        The current or newly set soft limit.
    """
    try:
        import resource

        soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
        target = min(hard, 65536) if hard != resource.RLIM_INFINITY else 65536
        target = max(target, min_limit)
        if hard != resource.RLIM_INFINITY and target > hard:
            target = hard
        if soft < target:
            resource.setrlimit(resource.RLIMIT_NOFILE, (target, hard))
            return target
        return soft
    except (ImportError, OSError, ValueError):
        return 0


class DashboardRequestHandler(BaseHTTPRequestHandler):
    """HTTP request handler dispatching unified VCS dashboard, code review, and bug report APIs."""

    server: "DashboardServer"

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        """Suppress default HTTP server logging to preserve clean console output."""
        return

    def send_error(self, code: int, message: Optional[str] = None, explain: Optional[str] = None) -> None:
        """Send HTTP error response and immediately mark connection to close."""
        self.close_connection = True
        super().send_error(code, message, explain)

    def handle_one_request(self) -> None:
        """Handle a single HTTP request, catching client disconnects gracefully."""
        try:
            super().handle_one_request()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self.close_connection = True
        finally:
            self.close_connection = True

    def handle(self) -> None:
        """Handle incoming requests on this connection until closed."""
        try:
            super().handle()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self.close_connection = True
        finally:
            self.close_connection = True

    def do_GET(self) -> None:  # noqa: N802
        """Route GET requests for UI dashboards and data query endpoints."""
        try:
            self._do_get_impl()
        except OSError as e:
            if getattr(e, "errno", None) == errno.EMFILE:
                self.send_error(503, "Server file descriptor limit reached")
            else:
                self.send_error(500, f"Internal server error: {e}")
        except Exception as e:
            self.send_error(500, f"Internal server error: {e}")

    def _do_get_impl(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        query = urllib.parse.parse_qs(parsed.query)

        if path.startswith("/js/") or path.startswith("/static/"):
            self._handle_serve_static(path)
            return

        if path == "/manifest.json":
            self._handle_serve_static("/static/manifest.json")
            return

        if path == "/favicon.ico":
            self._handle_serve_static("/static/favicon.ico")
            return

        if path == "/favicon.svg":
            self._handle_serve_static("/static/favicon.svg")
            return

        if path == "/apple-touch-icon.png":
            self._handle_serve_static("/static/apple-touch-icon.png")
            return

        # Throttle external file-watch polling to at most once per 2.5s for dynamic API routes
        now = time.time()
        last_check = getattr(self.server, "_last_file_watch_check", 0.0)
        if now - last_check >= 2.5:
            self.server._last_file_watch_check = now
            if hasattr(self.server, "review_server") and self.server.review_server:
                try:
                    self.server.review_server.check_file_watch()
                except Exception:
                    pass
            if hasattr(self.server, "bug_server") and self.server.bug_server:
                try:
                    self.server.bug_server.check_file_watch()
                except Exception:
                    pass

        if path.startswith("/attachments/") or path.startswith("/build/attachments/"):
            self._handle_serve_attachment(path)
            return

        match path:
            case "/eel.js":
                self._handle_serve_eel_js()
            case "/" | "/index.html":
                self._handle_serve_diff_ui(query)
            case "/review" | "/review/":
                self._handle_serve_review_ui(query)
            case "/bugs" | "/bugs/":
                self._handle_serve_bug_ui()
            case "/api/session":
                referer = self.headers.get("Referer", "")
                rev_param = query.get("revisions", [""])[0] or query.get("commit", [""])[0]
                if not rev_param and "/review" in referer and "?" in referer:
                    ref_query = urllib.parse.parse_qs(urllib.parse.urlparse(referer).query)
                    rev_param = ref_query.get("revisions", [""])[0] or ref_query.get("commit", [""])[0]
                revs = [r.strip() for r in rev_param.split(",") if r.strip()] if rev_param else None

                if query.get("type", [""])[0] == "review" or "/review" in referer or revs:
                    session = self.server.get_review_session(revs)
                    self._send_json(session.model_dump(mode="json"))
                else:
                    session = self.server.build_session()
                    self._send_json(session.model_dump(mode="json"))
            case "/api/review/session":
                referer = self.headers.get("Referer", "")
                rev_param = query.get("revisions", [""])[0] or query.get("commit", [""])[0]
                if not rev_param and "/review" in referer and "?" in referer:
                    ref_query = urllib.parse.parse_qs(urllib.parse.urlparse(referer).query)
                    rev_param = ref_query.get("revisions", [""])[0] or ref_query.get("commit", [""])[0]
                revs = [r.strip() for r in rev_param.split(",") if r.strip()] if rev_param else None
                session = self.server.get_review_session(revs)
                self._send_json(session.model_dump(mode="json"))
            case "/api/commits":
                referer = self.headers.get("Referer", "")
                is_review = "/review" in referer or query.get("type", [""])[0] == "review"
                rev_param = query.get("revisions", [""])[0] or query.get("commit", [""])[0]
                if not rev_param and is_review and "?" in referer:
                    ref_query = urllib.parse.parse_qs(urllib.parse.urlparse(referer).query)
                    rev_param = ref_query.get("revisions", [""])[0] or ref_query.get("commit", [""])[0]

                if is_review or rev_param:
                    revs = [r.strip() for r in rev_param.split(",") if r.strip()] if rev_param else None
                    if not revs and self.server.review_server.session.revisions:
                        revs = self.server.review_server.session.revisions
                    commits = self.server.git_engine.get_commits(rev_args=revs)
                    if not commits and revs == ["working"]:
                        commits = self.server.git_engine.get_commits()
                    self._send_json([c.model_dump(mode="json") for c in commits])
                else:
                    limit_str = query.get("limit", ["40"])[0]
                    limit = int(limit_str) if limit_str.isdigit() else 40
                    commits = self.server.git_engine.get_smartlog_dag(limit=limit)
                    self._send_json([c.model_dump(mode="json") for c in commits])
            case "/api/branches":
                branches = self.server.git_engine.get_branches()
                self._send_json([b.model_dump(mode="json") for b in branches])
            case "/api/working":
                files = self.server.git_engine.get_working_tree_files()
                self._send_json([f.model_dump(mode="json") for f in files])
            case "/api/head_commit_message":
                self._send_json({"message": self.server.git_engine.get_head_commit_message()})
            case "/api/conflicts":
                conflicts = self.server.git_engine.get_merge_conflicts()
                self._send_json([c.model_dump(mode="json") for c in conflicts])
            case "/api/files":
                commit = query.get("commit", ["working"])[0]
                referer = self.headers.get("Referer", "")
                default_fb = "false" if "/review" in referer else "true"
                include_feedback = query.get("include_feedback", [default_fb])[0].lower() in ["true", "1"]
                files = self.server.git_engine.get_changed_files(commit, include_feedback=include_feedback)
                self._send_json(files)
            case "/api/diff":
                commit = query.get("commit", ["working"])[0]
                file_path = query.get("file", [""])[0]
                if not file_path:
                    self._send_json({"error": "Missing file parameter"}, status=400)
                    return
                diff_model = self.server.git_engine.get_file_diff(commit, file_path)
                self._send_json(diff_model.model_dump(mode="json"))
            case "/api/search":
                q = query.get("q", [""])[0]
                commit = query.get("commit", ["working"])[0]
                current_file = query.get("file", [""])[0]
                results = self.server.git_engine.search_code(q, commit=commit, current_file=current_file)
                self._send_json({"query": q, "commit": commit, "current_file": current_file, "results": results})
            case "/api/raw":
                commit = query.get("commit", ["working"])[0]
                file_path = query.get("file", [""])[0]
                side = query.get("side", ["new"])[0]
                parent = (side == "old") or (query.get("parent", ["false"])[0].lower() in ["true", "1"])
                if not file_path:
                    self._send_json({"error": "Missing file parameter"}, status=400)
                    return
                raw_bytes = self.server.git_engine.get_file_bytes(commit, file_path, parent=parent)
                mime_type, _ = mimetypes.guess_type(file_path)
                if not mime_type:
                    mime_type = "application/octet-stream"
                try:
                    self.send_response(200)
                    self.send_header("Content-Type", mime_type)
                    self.send_header("Content-Length", str(len(raw_bytes)))
                    filename = Path(file_path).name
                    self.send_header("Content-Disposition", f'inline; filename="{filename}"')
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.send_header("Connection", "close")
                    self.end_headers()
                    self.wfile.write(raw_bytes)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    self.close_connection = True
            case "/api/database":
                self._send_json(self.server.bug_server.database.model_dump(mode="json"))
            case "/api/next_bug_id":
                next_id = self.server.bug_server.database.generate_bug_id()
                self._send_json({"next_id": next_id, "id": next_id})
            case "/api/version":
                self._send_json(
                    {
                        "version": self.server.bug_server.db_version,
                        "bugs_count": len(self.server.bug_server.database.bugs),
                        "mtime": self.server.bug_server.feedback_mtime,
                    }
                )
            case "/api/sync_status":
                self._send_json({"initial_sync_done": self.server.initial_sync_done})
            case "/api/review/merge_check":
                rev_param = query.get("revisions", [""])[0]
                revs = [r.strip() for r in rev_param.split(",") if r.strip()] if rev_param else None
                self._send_json(self.server.review_server.check_merge_readiness(revisions=revs))
            case _:
                self.send_error(404, "Endpoint not found")

    def do_OPTIONS(self) -> None:  # noqa: N802
        """Handle CORS preflight requests."""
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.send_header("Connection", "close")
        self.end_headers()

    def do_POST(self) -> None:  # noqa: N802
        """Route POST requests for mutating actions."""
        try:
            self._do_post_impl()
        except OSError as e:
            if getattr(e, "errno", None) == errno.EMFILE:
                self.send_error(503, "Server file descriptor limit reached")
            else:
                self.send_error(500, f"Internal server error: {e}")
        except Exception as e:
            self.send_error(500, f"Internal server error: {e}")

    def _do_post_impl(self) -> None:
        try:
            self.server.bug_server.check_file_watch()
        except Exception:
            pass
        parsed = urllib.parse.urlparse(self.path)

        path = parsed.path

        content_len = int(self.headers.get("Content-Length", 0))
        if content_len >= MAX_ATTACHMENT_SIZE_BYTES:
            self.send_error(413, "Payload Too Large: Request exceeds maximum allowed size of 2 GB (GitHub LFS limit)")
            return

        try:
            body = self.rfile.read(content_len).decode("utf-8") if content_len > 0 else "{}"
            data = json.loads(body) if body else {}
        except (MemoryError, OverflowError):
            self.send_error(413, "Payload Too Large: Insufficient memory to process request payload")
            return
        except json.JSONDecodeError:
            self._send_json({"error": "Invalid JSON body"}, status=400)
            return

        match path:
            case "/api/sync":
                feedback_res = {}
                try:
                    feedback_res = self.server.sync_feedback()
                except Exception as e:
                    feedback_res = {"error": str(e)}

                res = self.server.git_engine.sync_repo(push=True)
                res["feedback"] = feedback_res

                # Re-sync feedback if remote detached branch introduced new/updated markdown files
                try:
                    self.server.sync_feedback()
                except Exception:
                    pass

                self._send_json(res)
            case "/api/rebase":
                upstream = data.get("upstream") if isinstance(data, dict) else None
                res = self.server.git_engine.rebase_branch(upstream=upstream)
                self._send_json(res)
            case "/api/checkout_branch":
                branch = data.get("branch", "").strip()
                if not branch:
                    self._send_json({"error": "Missing branch parameter"}, status=400)
                    return
                try:
                    self.server.git_engine.checkout_branch(branch)
                    self._send_json({"status": "ok", "branch": branch})
                except RuntimeError as e:
                    self._send_json({"error": str(e)}, status=400)
            case "/api/goto":
                target = (data.get("commit", "") or data.get("target", "")).strip()
                if not target:
                    self._send_json({"error": "Missing commit target"}, status=400)
                    return
                try:
                    self.server.git_engine.checkout_branch(target)
                    self._send_json({"status": "ok", "commit": target})
                except RuntimeError as e:
                    self._send_json({"error": str(e)}, status=400)
            case "/api/stage":
                file_path = data.get("file", "").strip()
                if not file_path:
                    self._send_json({"error": "Missing file parameter"}, status=400)
                    return
                try:
                    self.server.git_engine.stage_file(file_path)
                    self._send_json({"status": "ok", "staged": file_path})
                except RuntimeError as e:
                    self._send_json({"error": str(e)}, status=400)
            case "/api/unstage":
                file_path = data.get("file", "").strip()
                if not file_path:
                    self._send_json({"error": "Missing file parameter"}, status=400)
                    return
                try:
                    self.server.git_engine.unstage_file(file_path)
                    self._send_json({"status": "ok", "unstaged": file_path})
                except RuntimeError as e:
                    self._send_json({"error": str(e)}, status=400)
            case "/api/discard":
                file_path = data.get("file", "").strip()
                files = data.get("files", [])
                if not file_path and not files:
                    self._send_json({"error": "Missing file parameter"}, status=400)
                    return
                targets = [f.strip() for f in files if f.strip()] if files else [file_path]
                try:
                    self.server.git_engine.discard_files(targets)
                    self._send_json({"status": "ok", "discarded": targets})
                except RuntimeError as e:
                    self._send_json({"error": str(e)}, status=400)
            case "/api/commit":
                message = data.get("message", "").strip()
                files = data.get("files")
                amend = bool(data.get("amend", False))
                if not message:
                    self._send_json({"error": "Commit message cannot be empty"}, status=400)
                    return
                try:
                    sha = self.server.git_engine.commit_files(message=message, file_paths=files, amend=amend)
                    if hasattr(self.server, "review_server") and self.server.review_server:
                        self.server.review_server.update_commit_hash("working", sha)
                    self._send_json({"status": "ok", "commit_hash": sha})
                except (RuntimeError, ValueError) as e:
                    self._send_json({"error": str(e)}, status=400)
            case "/api/amend":
                message = data.get("message", "").strip()
                files = data.get("files")
                if not message:
                    message = self.server.git_engine.get_head_commit_message()
                if not message:
                    self._send_json({"error": "No commit message provided and no HEAD commit to amend"}, status=400)
                    return
                try:
                    sha = self.server.git_engine.commit_files(message=message, file_paths=files, amend=True)
                    if hasattr(self.server, "review_server") and self.server.review_server:
                        self.server.review_server.update_commit_hash("working", sha)
                    self._send_json({"status": "ok", "commit_hash": sha})
                except (RuntimeError, ValueError) as e:
                    self._send_json({"error": str(e)}, status=400)
            case "/api/split":
                commit_hash = data.get("commit", "HEAD").strip()
                try:
                    res = self.server.git_engine.split_commit(commit_hash)
                    self._send_json(res)
                except RuntimeError as e:
                    self._send_json({"error": str(e)}, status=400)
            case "/api/combine":
                commits = data.get("commits", [])
                message = data.get("message", "Combined commits").strip()
                if not commits:
                    self._send_json({"error": "No commits provided to combine"}, status=400)
                    return
                try:
                    sha = self.server.git_engine.combine_commits(commits, message)
                    self._send_json({"status": "ok", "commit_hash": sha})
                except (RuntimeError, ValueError) as e:
                    self._send_json({"error": str(e)}, status=400)
            case "/api/resolve_conflict":
                file_path = data.get("file", "").strip()
                resolution = data.get("resolution", "mark_resolved").strip()
                if not file_path:
                    self._send_json({"error": "Missing file parameter"}, status=400)
                    return
                try:
                    res = self.server.git_engine.resolve_conflict(file_path, resolution)
                    self._send_json(res)
                except (RuntimeError, ValueError) as e:
                    self._send_json({"error": str(e)}, status=400)
            case "/api/pr/create" | "/api/pr/submit":
                if not bool(data.get("force", False)):
                    commits_req = data.get("commits") if isinstance(data.get("commits"), list) else None
                    try:
                        merge_res = self.server.review_server.check_merge_readiness(revisions=commits_req)
                    except (OSError, RuntimeError, ValueError) as exc:
                        self._send_json({"error": f"Bot merge check failed: {exc}"}, status=400)
                        return
                    if not merge_res.get("merge_ready", True):
                        self._send_json(
                            {
                                "error": (
                                    f"Merge check blocked by {merge_res.get('blocking_count', 0)} open MUST_FIX "
                                    "review finding(s). Open Code Review to Accept/Reject/Suppress before submitting PRs."
                                ),
                                "blocking_comments": merge_res.get("blocking_comments", []),
                            },
                            status=400,
                        )
                        return
                try:
                    res = self.server.git_engine.submit_prs()
                    self._send_json(
                        {
                            "status": "ok",
                            "created": res.get("created", []),
                            "logs": res.get("logs", []),
                        }
                    )
                except (ValueError, RuntimeError) as e:
                    self._send_json({"error": str(e)}, status=400)
            case "/api/pr/unlink":
                commits = data.get("commits", [])
                if not commits:
                    self._send_json({"error": "No commits provided to unlink PR"}, status=400)
                    return
                try:
                    res = self.server.git_engine.unlink_prs_for_commits(commits)
                    self._send_json({"status": "ok", "unlinked": res})
                except (ValueError, RuntimeError) as e:
                    self._send_json({"error": str(e)}, status=400)
            case "/api/open_code_review":
                commits = data.get("commits", [])
                rev_str = ",".join(commits)
                if commits:
                    self.server.get_review_session(commits)
                target_url = f"/review?revisions={rev_str}" if rev_str else "/review"
                self._send_json({"status": "ok", "url": target_url})
            case "/api/open_bug":
                bug_id = data.get("bug_id", "").strip()
                commit = data.get("commit", "").strip()
                if bug_id:
                    target_url = f"/bugs#BUG-{bug_id}"
                elif commit:
                    target_url = f"/bugs#new?commit={commit}"
                else:
                    target_url = "/bugs"
                self._send_json({"status": "ok", "url": target_url})
            case "/api/comment":
                if "id" in data and "body" in data and not data.get("file_path"):
                    self._handle_edit_comment(data)
                else:
                    self._handle_add_comment(data)
            case "/api/comment/edit":
                self._handle_edit_comment(data)
            case "/api/comment/status" | "/api/review/comment/status":
                self._handle_update_comment_status(data)
            case "/api/comment/apply_patch" | "/api/review/comment/apply_patch":
                self._handle_apply_comment_patch(data)
            case "/api/comment/suppress" | "/api/review/comment/suppress":
                self._handle_suppress_comment(data)
            case "/api/review/bot_run" | "/api/bot_run":
                self._handle_bot_run(data)
            case "/api/review/merge_check":
                revs = data.get("revisions") if isinstance(data, dict) else None
                self._send_json(self.server.review_server.check_merge_readiness(revisions=revs))
            case "/api/file_status":
                self._handle_update_file_status(data)
            case "/api/verdict":
                self._handle_update_verdict(data)
            case "/api/export":
                out_path = self.server.review_server.save_and_sync()
                self._send_json({"status": "ok", "path": str(out_path)})
            case "/api/sync_feedback" | "/api/initial_sync":
                res = self.server.sync_feedback()
                self._send_json(res)
            case "/api/commit_reviewed":
                query = urllib.parse.parse_qs(parsed.query)
                commit = query.get("commit", [""])[0] or (data.get("commit", "") if isinstance(data, dict) else "")
                short_rev = commit[:8] if commit else "current"
                print(f"\n[Dashboard Review] ✨ All changed files reviewed for commit {short_rev}!\n")
                self._send_json({"status": "ok", "commit": commit})
            case "/api/commit_update":
                self._handle_commit_update(data)
            case "/api/bugs" | "/api/bug/save":
                self._handle_save_bug(data)
            case "/api/bugs/status" | "/api/bug/status":
                self._handle_update_status(data)
            case "/api/bugs/accept" | "/api/bug/accept":
                self._handle_accept_bug(data)
            case "/api/bugs/reject" | "/api/bug/reject":
                self._handle_reject_bug(data)
            case "/api/bugs/attach_commit" | "/api/bug/attach_commit":
                self._handle_attach_commit(data)
            case "/api/bugs/add_task" | "/api/bug/add_task":
                self._handle_add_task(data)
            case "/api/bugs/update_task" | "/api/bug/update_task":
                self._handle_update_task(data)
            case "/api/bugs/run_command" | "/api/bug/run_command":
                self._handle_run_command(data)
            case "/api/bugs/delete":
                self._handle_delete_bug(data)
            case "/api/bugs/migrate_legacy" | "/api/bug/migrate_legacy":
                self._handle_migrate_legacy(data)
            case "/api/upload":
                self._handle_file_upload(data)
            case "/api/exit":
                try:
                    self.server.bug_server.check_file_watch()
                except Exception:
                    pass
                out_path = self.server.bug_server.save_and_sync()
                self._send_json({"status": "saved_and_exited", "path": str(out_path), "redirect_to": "/"})

            case _:
                self.send_error(404, "Endpoint not found")

    def do_DELETE(self) -> None:  # noqa: N802
        """Route DELETE requests."""
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        query = urllib.parse.parse_qs(parsed.query)

        match path:
            case "/api/comment":
                cid = query.get("id", [""])[0]
                if not cid:
                    self._send_json({"error": "Missing id parameter"}, status=400)
                    return
                self.server.review_server.session.comments = [
                    c for c in self.server.review_server.session.comments if c.id != cid
                ]
                self.server.review_server.save_and_sync()
                self._send_json({"status": "ok", "deleted": cid})
            case _:
                self.send_error(404, "Endpoint not found")

    def _handle_serve_diff_ui(self, query: Optional[Dict[str, List[str]]] = None) -> None:
        """Render and return Jinja2 VCS diff view dashboard template."""
        templates_dir = Path(__file__).resolve().parent.parent / "templates"
        env = jinja2.Environment(
            loader=jinja2.FileSystemLoader(str(templates_dir)),
            trim_blocks=True,
            lstrip_blocks=True,
            autoescape=False,
        )
        template = env.get_template("diff_view.html.j2")
        session = self.server.build_session()
        commit_param = ""
        if query:
            commit_param = query.get("commit", [""])[0] or query.get("goto", [""])[0]
        active_commit = commit_param or self.server.active_commit
        html_out = template.render(
            session=session,
            active_branch=self.server.active_branch,
            active_commit=active_commit,
        )
        self._send_html(html_out)

    def _handle_serve_review_ui(self, query: Optional[Dict[str, List[str]]] = None) -> None:
        """Render and return Jinja2 code review dashboard template."""
        templates_dir = Path(__file__).resolve().parent.parent / "templates"
        env = jinja2.Environment(
            loader=jinja2.FileSystemLoader(str(templates_dir)),
            trim_blocks=True,
            lstrip_blocks=True,
            autoescape=False,
        )
        template = env.get_template("code_review.html.j2")
        rev_param = ""
        if query:
            rev_param = query.get("revisions", [""])[0] or query.get("commit", [""])[0]
        revs = [r.strip() for r in rev_param.split(",") if r.strip()] if rev_param else None
        session = self.server.get_review_session(revs)
        html_out = template.render(session=session)
        self._send_html(html_out)

    def _handle_serve_bug_ui(self) -> None:
        """Render and return Jinja2 bug report dashboard template."""
        templates_dir = Path(__file__).resolve().parent.parent / "templates"
        env = jinja2.Environment(
            loader=jinja2.FileSystemLoader(str(templates_dir)),
            autoescape=jinja2.select_autoescape(["html", "xml"]),
            trim_blocks=True,
            lstrip_blocks=True,
        )
        template = env.get_template("bug_report.html.j2")
        db_dump = self.server.bug_server.database.model_dump(mode="json")
        components = sorted(
            {b.component.strip() for b in self.server.bug_server.database.bugs if b.component and b.component.strip()}
        )
        html_content = template.render(
            database=self.server.bug_server.database,
            database_json=json.dumps(db_dump),
            statuses=[s.value for s in BugStatus],
            severities=[s.value for s in BugSeverity],
            categories=[c.value for c in BugCategory],
            components=components,
            server_port=self.server.actual_port,
        )
        self._send_html(html_content)

    def _handle_serve_eel_js(self) -> None:
        """Serve eel.js library file for Eel standalone app client."""
        content: bytes = b""
        try:
            import eel

            eel_js_path = Path(eel.__file__).resolve().parent / "eel.js"
            if eel_js_path.is_file():
                content = eel_js_path.read_bytes()
        except Exception:
            pass

        if not content:
            content = b"// eel.js fallback\nwindow.eel = window.eel || {};\n"

        try:
            self.send_response(200)
            self.send_header("Content-Type", "application/javascript; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(content)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self.close_connection = True
        finally:
            self.close_connection = True

    def _handle_serve_static(self, path: str) -> None:
        """Serve ES modules from js/ and static assets from js/static/."""
        from provider.http_static import get_hardware_js_root, serve_static_asset

        repo_root = getattr(self.server, "repo_root", None)
        js_root = get_hardware_js_root(repo_root)
        serve_static_asset(self, path, js_root=js_root, cache_control="no-cache")

    def _handle_serve_attachment(self, path: str) -> None:
        """Serve uploaded attachments."""
        rel = path.lstrip("/")
        file_target = (self.server.repo_root / rel).resolve()
        if not file_target.is_file():
            if hasattr(self.server, "bug_server") and self.server.bug_server:
                att_dir = getattr(self.server.bug_server, "attachments_dir", None)
                if att_dir:
                    clean_rel = rel.removeprefix("attachments/") if rel.startswith("attachments/") else rel
                    candidate = (att_dir / clean_rel).resolve()
                    if candidate.is_file():
                        file_target = candidate
        if not file_target.is_file():
            self.send_error(404, "Attachment not found")
            return
        mime_type, _ = mimetypes.guess_type(str(file_target))
        if not mime_type:
            mime_type = "application/octet-stream"
        file_size = file_target.stat().st_size
        try:
            self.send_response(200)
            self.send_header("Content-Type", mime_type)
            self.send_header("Content-Length", str(file_size))
            self.send_header("Connection", "close")
            self.end_headers()
            with open(file_target, "rb") as f:
                while chunk := f.read(64 * 1024):
                    self.wfile.write(chunk)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self.close_connection = True
        finally:
            self.close_connection = True

    def _handle_add_comment(self, data: Dict[str, Any]) -> None:
        """Add a review comment to the session."""
        file_path = str(data.get("file_path", "")).strip()
        body = str(data.get("body", "")).strip()
        if not file_path or not body:
            self._send_json(
                {"status": "error", "error": "Missing file_path or body", "message": "Missing file_path or body"},
                status=400,
            )
            return

        commit_target = data.get("commit", data.get("commit_hash", "working"))
        snippet = extract_line_snippet(
            file_path=file_path,
            start_line=int(data.get("start_line", 1)),
            end_line=int(data.get("end_line", 1)),
            commit=commit_target,
            repo_root=self.server.repo_root,
        )
        now_str = datetime.now(timezone.utc).isoformat()
        sev_raw = str(data.get("severity", "MUST_FIX")).strip().upper().replace(" ", "_").replace("-", "_")
        match sev_raw:
            case "MUST_FIX" | "MUSTFIX" | "FIX" | "MF":
                severity = ReviewSeverity.MUST_FIX
            case "PROPOSAL" | "PROP":
                severity = ReviewSeverity.PROPOSAL
            case "NIT":
                severity = ReviewSeverity.NIT
            case _:
                severity = ReviewSeverity.MUST_FIX

        c_uuid = str(data.get("uuid") or uuid.uuid4())
        cid = str(data.get("id") or c_uuid[:8])
        comment = CommentModel(
            id=cid,
            uuid=c_uuid,
            file_path=file_path,
            start_line=int(data.get("start_line", 1)),
            end_line=int(data.get("end_line", 1)),
            severity=severity,
            body=body,
            author=data.get("author", "Reviewer"),
            code_snippet=snippet,
            created_at=now_str,
            commit=commit_target,
        )
        self.server.review_server.session.comments.append(comment)
        self.server.review_server.session.auto_update_status_on_comment()
        self.server.review_server.save_and_sync()
        resp = comment.model_dump(mode="json")
        resp["status"] = "ok"
        resp["comment"] = comment.model_dump(mode="json")
        resp["verdict"] = self.server.review_server.session.verdict.value
        self._send_json(resp)

    def _handle_edit_comment(self, data: Dict[str, Any]) -> None:
        """Edit an existing review comment."""
        cid = data.get("id", "")
        for comment in self.server.review_server.session.comments:
            if comment.id == cid:
                if "body" in data:
                    comment.body = data["body"]
                if "severity" in data:
                    sev_raw = str(data["severity"]).strip().upper().replace(" ", "_").replace("-", "_")
                    match sev_raw:
                        case "MUST_FIX" | "MUSTFIX" | "FIX" | "MF":
                            comment.severity = ReviewSeverity.MUST_FIX
                        case "PROPOSAL" | "PROP":
                            comment.severity = ReviewSeverity.PROPOSAL
                        case "NIT":
                            comment.severity = ReviewSeverity.NIT
                if "status" in data:
                    try:
                        comment.set_status(CommentStatus(str(data["status"]).strip().upper()))
                    except ValueError:
                        pass
                elif "resolved" in data:
                    comment.set_status(CommentStatus.RESOLVED if data["resolved"] else CommentStatus.OPEN)
                self.server.review_server.session.auto_update_status_on_comment()
                self.server.review_server.save_and_sync()
                resp = comment.model_dump(mode="json")
                resp["status"] = "ok"
                resp["comment"] = comment.model_dump(mode="json")
                self._send_json(resp)
                return
        self._send_json({"status": "error", "error": "Comment not found", "message": "Comment not found"}, status=404)

    def _handle_update_comment_status(self, data: Dict[str, Any]) -> None:
        """Transition a review comment between OPEN, RESOLVED, and CLOSED states."""
        cid = str(data.get("id", "")).strip()
        status_raw = str(data.get("status", "")).strip().upper()
        notes = data.get("notes")
        if not cid or not status_raw:
            self._send_json(
                {
                    "status": "error",
                    "error": "Missing id or status parameter",
                    "message": "Missing id or status parameter",
                },
                status=400,
            )
            return
        try:
            target_status = CommentStatus(status_raw)
        except ValueError:
            self._send_json(
                {
                    "status": "error",
                    "error": f"Invalid comment status: {status_raw}",
                    "message": f"Invalid comment status: {status_raw}",
                },
                status=400,
            )
            return

        updated = self.server.review_server.update_comment_status(cid, target_status, notes=notes)
        if updated is None:
            self._send_json(
                {"status": "error", "error": "Comment not found", "message": "Comment not found"}, status=404
            )
            return
        self._send_json(
            {
                "status": "ok",
                "comment": updated.model_dump(mode="json"),
                "verdict": self.server.review_server.session.verdict.value,
            }
        )

    def _handle_update_file_status(self, data: Dict[str, Any]) -> None:
        """Update review status of a file."""
        file_path = data.get("file_path", "")
        reviewed = bool(data.get("reviewed", False))
        commit = data.get("commit", "working")
        for f in self.server.review_server.session.files:
            if f.file_path == file_path and f.commit == commit:
                f.reviewed = reviewed
                break
        else:
            from model.code_review import FileReviewModel

            self.server.review_server.session.files.append(
                FileReviewModel(file_path=file_path, reviewed=reviewed, commit=commit)
            )
        self.server.review_server.save_and_sync()
        self._send_json({"status": "ok", "file_path": file_path, "reviewed": reviewed})

    def _handle_update_verdict(self, data: Dict[str, Any]) -> None:
        """Update code review verdict and persist without server shutdown."""
        verdict_str = data.get("verdict", "")
        if verdict_str in [s.value for s in ReviewStatus]:
            self.server.review_server.session.verdict = ReviewStatus(verdict_str)
        out_path = self.server.review_server.save_and_sync()
        self._send_json(
            {
                "status": "ok",
                "session": self.server.review_server.session.model_dump(mode="json"),
                "exported_to": str(out_path),
                "terminating": False,
                "redirect_to": "/",
            }
        )

    def _handle_commit_update(self, data: Dict[str, Any]) -> None:
        """Handle commit update event (rebase, amend)."""
        orig_commit = data.get("original_commit", "")
        new_commit = data.get("new_commit", "")
        if orig_commit and new_commit:
            self.server.review_server.update_commit_hash(orig_commit, new_commit)
            self._send_json({"status": "ok", "original_commit": orig_commit, "new_commit": new_commit})
        else:
            self._send_json({"error": "Missing commit hashes"}, status=400)

    def _handle_bot_run(self, data: Dict[str, Any]) -> None:
        """Run `SHUB` / `XERXES` offline diff compliance check via `review_server`."""
        commit = str(data.get("commit", "working")).strip() or "working"
        file_raw = str(data.get("file_path", "") or data.get("file", "")).strip()
        file_path = file_raw if file_raw else None
        try:
            res = self.server.review_server.run_bot_review(commit=commit, file_path=file_path)
        except (OSError, RuntimeError, ValueError) as exc:
            self._send_json({"status": "error", "error": str(exc)}, status=400)
            return
        self._send_json(res)

    def _handle_apply_comment_patch(self, data: Dict[str, Any]) -> None:
        """Apply one or more bot-suggested patches via `review_server`."""
        ids_raw = data.get("ids")
        single_id = str(data.get("id", "")).strip()
        comment_ids = [str(x).strip() for x in ids_raw if str(x).strip()] if isinstance(ids_raw, list) else []
        if single_id and single_id not in comment_ids:
            comment_ids.append(single_id)
        if not comment_ids:
            self._send_json({"status": "error", "error": "Missing comment id(s)"}, status=400)
            return
        amend = bool(data.get("amend", False))
        try:
            res = self.server.review_server.apply_comment_patches(comment_ids=comment_ids, amend=amend)
        except (OSError, RuntimeError, ValueError) as exc:
            self._send_json({"status": "error", "error": str(exc)}, status=400)
            return
        self._send_json(res)

    def _handle_suppress_comment(self, data: Dict[str, Any]) -> None:
        """Insert a `LINE`, `FILE`, or `DOC_RULE` suppression directive via `review_server`."""
        cid = str(data.get("id", "")).strip()
        scope_raw = str(data.get("scope", "LINE")).strip().upper()
        reason = str(data.get("reason", "") or data.get("notes", "")).strip()
        if not cid:
            self._send_json({"status": "error", "error": "Missing comment id"}, status=400)
            return
        matched_scope: Optional[SuppressScope] = None
        for cand in SuppressScope:
            if cand.value == scope_raw:
                matched_scope = cand
                break
        if matched_scope is None:
            self._send_json({"status": "error", "error": f"Invalid suppress scope: {scope_raw}"}, status=400)
            return
        try:
            res = self.server.review_server.suppress_comment(comment_id=cid, scope=matched_scope, reason=reason)
        except (OSError, ValueError) as exc:
            self._send_json({"status": "error", "error": str(exc)}, status=400)
            return
        self._send_json(res)

    def _handle_save_bug(self, data: Dict[str, Any]) -> None:
        """Save or update a bug report."""
        bug_id = data.get("id")
        title = data.get("title", "")
        if not bug_id:
            bug_id = self.server.bug_server.database.generate_bug_id()
        bug = self.server.bug_server.database.get_bug(bug_id)
        now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

        if not bug:
            repro_steps = data.get("reproduction_steps") or data.get("steps_to_reproduce") or []
            bug = BugReportModel(
                id=bug_id,
                title=title or "Untitled Defect",
                status=BugStatus(data.get("status", BugStatus.OPEN.value)),
                severity=BugSeverity(data.get("severity", BugSeverity.MEDIUM.value)),
                category=BugCategory(data.get("category", BugCategory.PCB.value)),
                component=data.get("component", ""),
                description=data.get("description", ""),
                reproduction_steps=repro_steps if isinstance(repro_steps, list) else [str(repro_steps)],
                expected_behavior=data.get("expected_behavior", ""),
                actual_behavior=data.get("actual_behavior", ""),
                logs=data.get("logs", ""),
                resolution_notes=data.get("resolution_notes", ""),
                attachments=[BugAttachmentModel(**a) for a in data.get("attachments", [])],
                created_at=now_str,
                updated_at=now_str,
            )
            self.server.bug_server.database.add_or_update(bug)
        else:
            if title:
                bug.title = title
            if "status" in data and data["status"] in [s.value for s in BugStatus]:
                new_status = BugStatus(data["status"])
                if (
                    bug.status in (BugStatus.RESOLVED, BugStatus.CLOSED)
                    and bug.resolution_notes.strip()
                    and new_status == BugStatus.OPEN
                    and not data.get("resolution_notes", "").strip()
                ):
                    pass
                else:
                    bug.status = new_status
                    if bug.status in (BugStatus.RESOLVED, BugStatus.CLOSED):
                        bug.resolved_at = now_str
                    else:
                        bug.resolved_at = None

            if "severity" in data and data["severity"] in [s.value for s in BugSeverity]:
                bug.severity = BugSeverity(data["severity"])
            if "category" in data and data["category"] in [c.value for c in BugCategory]:
                bug.category = BugCategory(data["category"])
            if "component" in data:
                bug.component = data["component"]
            if "description" in data:
                bug.description = data["description"]
            if "expected_behavior" in data:
                bug.expected_behavior = data["expected_behavior"]
            if "actual_behavior" in data:
                bug.actual_behavior = data["actual_behavior"]
            if "logs" in data:
                bug.logs = data["logs"]
            if "resolution_notes" in data:
                incoming_notes = data["resolution_notes"].strip()
                if incoming_notes:
                    bug.resolution_notes = incoming_notes
                elif bug.status not in (BugStatus.RESOLVED, BugStatus.CLOSED):
                    bug.resolution_notes = ""
            if "reproduction_steps" in data:
                repro_steps = data["reproduction_steps"]
                bug.reproduction_steps = repro_steps if isinstance(repro_steps, list) else [str(repro_steps)]
            elif "steps_to_reproduce" in data:
                repro_steps = data["steps_to_reproduce"]
                bug.reproduction_steps = repro_steps if isinstance(repro_steps, list) else [str(repro_steps)]
            if "attachments" in data:
                bug.attachments = [BugAttachmentModel(**a) for a in data["attachments"]]
            bug.updated_at = now_str

        self.server.bug_server.save_and_sync(dirty_bug_ids=[bug.id])
        self._send_json(bug.model_dump(mode="json"))

    def _handle_delete_bug(self, data: Dict[str, Any]) -> None:
        """Delete a bug report by ID."""
        bug_id = data.get("id")
        self.server.bug_server.database.bugs = [b for b in self.server.bug_server.database.bugs if b.id != bug_id]
        self.server.bug_server.save_and_sync()
        self._send_json({"status": "deleted", "id": bug_id})

    def _handle_update_status(self, data: Dict[str, Any]) -> None:
        """Update lifecycle status and resolution notes for a bug."""
        bug_id = data.get("id") or data.get("bug_id")
        new_status_str = data.get("status")
        notes = data.get("resolution_notes")

        bug = self.server.bug_server.database.get_bug(bug_id) if bug_id else None
        if not bug:
            self._send_json({"error": f"Bug {bug_id} not found"}, status=404)
            return

        now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        if new_status_str and new_status_str in [s.value for s in BugStatus]:
            bug.status = BugStatus(new_status_str)
            if bug.status in (BugStatus.RESOLVED, BugStatus.CLOSED):
                bug.resolved_at = now_str
            else:
                bug.resolved_at = None

        if notes is not None:
            bug.resolution_notes = notes

        bug.updated_at = now_str
        self.server.bug_server.save_and_sync(dirty_bug_ids=[bug.id])
        self._send_json(bug.model_dump(mode="json"))

    def _handle_accept_bug(self, data: Dict[str, Any]) -> None:
        """Handle accepting a resolved bug and transitioning directly to CLOSED."""
        bug_id = data.get("id") or data.get("bug_id")
        notes = data.get("notes", "").strip()
        bug = self.server.bug_server.database.get_bug(bug_id) if bug_id else None
        if not bug:
            self._send_json({"error": f"Bug {bug_id} not found"}, status=404)
            return

        now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        bug.status = BugStatus.CLOSED
        bug.accepted_at = now_str
        if notes:
            if bug.resolution_notes:
                bug.resolution_notes += f"\n\n**Acceptance Note**: {notes}"
            else:
                bug.resolution_notes = f"**Acceptance Note**: {notes}"
        bug.updated_at = now_str
        self.server.bug_server.save_and_sync(dirty_bug_ids=[bug.id])
        self._send_json({"status": "ok", "bug": bug.model_dump(mode="json")})

    def _handle_reject_bug(self, data: Dict[str, Any]) -> None:
        """Handle rejecting a resolved bug and transitioning directly back to OPEN."""
        bug_id = data.get("id") or data.get("bug_id")
        notes = data.get("notes", "").strip()
        bug = self.server.bug_server.database.get_bug(bug_id) if bug_id else None
        if not bug:
            self._send_json({"error": f"Bug {bug_id} not found"}, status=404)
            return

        now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        bug.status = BugStatus.OPEN
        bug.resolved_at = None
        bug.rejected_at = now_str
        bug.rejection_notes = notes
        bug.updated_at = now_str
        self.server.bug_server.save_and_sync(dirty_bug_ids=[bug.id])
        self._send_json({"status": "ok", "bug": bug.model_dump(mode="json")})

    def _handle_migrate_legacy(self, data: Dict[str, Any]) -> None:
        """Handle migrating legacy resolved bugs to CLOSED status."""
        before_ts = data.get("before", "2026-11-05 14:00:00 UTC")
        migrate_all = bool(data.get("all", False))
        exclude_raw = data.get("exclude", [])
        exclude_ids = set(exclude_raw if isinstance(exclude_raw, list) else str(exclude_raw).split(","))
        dry_run = bool(data.get("dry_run", False))

        candidates = []
        for b in self.server.bug_server.database.bugs:
            if b.status == BugStatus.RESOLVED and not b.accepted_at:
                if b.id.upper() in {x.upper().strip() for x in exclude_ids if x.strip()}:
                    continue
                if not migrate_all and before_ts:
                    check_ts = b.resolved_at or b.updated_at or b.created_at
                    if check_ts and check_ts > before_ts:
                        continue
                candidates.append(b)

        if dry_run:
            self._send_json(
                {
                    "status": "ok",
                    "dry_run": True,
                    "count": len(candidates),
                    "migrated_ids": [b.id for b in candidates],
                }
            )
            return

        now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        migrated_ids = []
        for b in candidates:
            b.status = BugStatus.CLOSED
            b.accepted_at = b.resolved_at or b.updated_at or b.created_at or now_str
            b.updated_at = now_str
            migrated_ids.append(b.id)

        if migrated_ids:
            self.server.bug_server.save_and_sync(dirty_bug_ids=migrated_ids)

        self._send_json(
            {
                "status": "ok",
                "dry_run": False,
                "count": len(migrated_ids),
                "migrated_ids": migrated_ids,
            }
        )

    def _handle_attach_commit(self, data: Dict[str, Any]) -> None:
        """Attach a commit hash to a bug report."""
        bug_id = data.get("id") or data.get("bug_id")
        commit_id = data.get("commit_id", "").strip()
        bug = self.server.bug_server.database.get_bug(bug_id) if bug_id else None
        if not bug:
            self._send_json({"error": f"Bug {bug_id} not found"}, status=404)
            return
        if not commit_id:
            self._send_json({"error": "Missing commit_id"}, status=400)
            return

        if commit_id not in bug.commit_ids:
            bug.commit_ids.append(commit_id)

        bug.updated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        self.server.bug_server.save_and_sync(dirty_bug_ids=[bug.id])
        self._send_json({"status": "ok", "bug": bug.model_dump(mode="json")})

    def _handle_add_task(self, data: Dict[str, Any]) -> None:
        """Add a review task to a bug report."""
        bug_id = data.get("id") or data.get("bug_id")
        title = data.get("title", "").strip()
        cmd = data.get("command", "").strip()
        bug = self.server.bug_server.database.get_bug(bug_id) if bug_id else None
        if not bug:
            self._send_json({"error": f"Bug {bug_id} not found"}, status=404)
            return
        if not title:
            self._send_json({"error": "Missing task title"}, status=400)
            return

        task = ReviewTaskModel(title=title, command=cmd)
        bug.review_tasks.append(task)
        bug.updated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        self.server.bug_server.save_and_sync(dirty_bug_ids=[bug.id])
        self._send_json({"status": "ok", "task": task.model_dump(mode="json"), "bug": bug.model_dump(mode="json")})

    def _handle_update_task(self, data: Dict[str, Any]) -> None:
        """Update review task status or notes."""
        bug_id = data.get("id") or data.get("bug_id")
        task_id = data.get("task_id")
        new_status = data.get("status")
        notes = data.get("notes")
        bug = self.server.bug_server.database.get_bug(bug_id) if bug_id else None
        if not bug:
            self._send_json({"error": f"Bug {bug_id} not found"}, status=404)
            return

        target_task = None
        for t in bug.review_tasks:
            if t.id == task_id:
                target_task = t
                break

        if not target_task:
            self._send_json({"error": f"Task {task_id} not found"}, status=404)
            return

        if new_status:
            try:
                target_task.status = ReviewTaskStatus(str(new_status).upper())
            except ValueError:
                target_task.status = ReviewTaskStatus.PENDING
        if notes is not None:
            target_task.notes = str(notes)

        bug.updated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        self.server.bug_server.save_and_sync(dirty_bug_ids=[bug.id])
        self._send_json(
            {"status": "ok", "task": target_task.model_dump(mode="json"), "bug": bug.model_dump(mode="json")}
        )

    def _handle_run_command(self, data: Dict[str, Any]) -> None:
        """Execute a review command and return output."""
        cmd = data.get("command", "").strip()
        if not cmd:
            self._send_json({"error": "Empty command"}, status=400)
            return

        env = os.environ.copy()
        py_bin_dir = str(Path(sys.executable).resolve().parent)
        env["PATH"] = f"{py_bin_dir}{os.pathsep}{env.get('PATH', '')}"
        repo_str = str(self.server.repo_root)
        tools_str = str(self.server.repo_root / "tools")
        existing_pypath = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = f"{repo_str}{os.pathsep}{tools_str}" + (
            f"{os.pathsep}{existing_pypath}" if existing_pypath else ""
        )

        proc = subprocess.run(
            cmd,
            shell=True,
            cwd=repo_str,
            env=env,
            capture_output=True,
            text=True,
        )
        self._send_json(
            {
                "status": "ok" if proc.returncode == 0 else "error",
                "exit_code": proc.returncode,
                "stdout": proc.stdout,
                "stderr": proc.stderr,
            }
        )

    def _handle_file_upload(self, data: Dict[str, Any]) -> None:
        """Save base64 encoded file upload to attachments directory."""
        filename = data.get("filename", f"attachment_{uuid.uuid4().hex[:8]}.txt")
        file_type = data.get("file_type", "reference")
        desc = data.get("description", "")
        b64_content = data.get("content_base64", "")
        text_content = data.get("content_text", "")

        raw_bug_id = str(data.get("bug_id") or data.get("bugId") or "").strip()
        if not raw_bug_id and str(data.get("id", "")).startswith("BUG-"):
            raw_bug_id = str(data.get("id")).strip()
        bug_id = Path(raw_bug_id).name if raw_bug_id else ""
        filename = Path(filename).name

        att_dir = getattr(self.server.bug_server, "attachments_dir", None) or (self.server.repo_root / "attachments")
        dest_dir = (att_dir / bug_id) if bug_id else att_dir
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest_path = dest_dir / filename

        if dest_path.exists():
            stem = dest_path.stem
            suffix = dest_path.suffix
            counter = 1
            while (dest_dir / f"{stem}_{counter}{suffix}").exists():
                counter += 1
            filename = f"{stem}_{counter}{suffix}"
            dest_path = dest_dir / filename

        if b64_content and (len(b64_content) * 3) // 4 >= MAX_ATTACHMENT_SIZE_BYTES:
            self._send_json(
                {"error": "Payload Too Large: Attachment exceeds 2 GB limit (GitHub LFS limit)"},
                status=413,
            )
            return
        if text_content and len(text_content.encode("utf-8")) >= MAX_ATTACHMENT_SIZE_BYTES:
            self._send_json(
                {"error": "Payload Too Large: Attachment exceeds 2 GB limit (GitHub LFS limit)"},
                status=413,
            )
            return

        try:
            if b64_content:
                file_bytes = base64.b64decode(b64_content)
                if len(file_bytes) >= MAX_ATTACHMENT_SIZE_BYTES:
                    self._send_json(
                        {"error": "Payload Too Large: Attachment exceeds 2 GB limit (GitHub LFS limit)"},
                        status=413,
                    )
                    return
                dest_path.write_bytes(file_bytes)
            elif text_content:
                file_bytes = text_content.encode("utf-8")
                if len(file_bytes) >= MAX_ATTACHMENT_SIZE_BYTES:
                    self._send_json(
                        {"error": "Payload Too Large: Attachment exceeds 2 GB limit (GitHub LFS limit)"},
                        status=413,
                    )
                    return
                dest_path.write_bytes(file_bytes)
            else:
                file_bytes = b""
                dest_path.write_bytes(file_bytes)
        except (MemoryError, OverflowError):
            self._send_json(
                {"error": "Payload Too Large: Insufficient memory to decode attachment payload"},
                status=413,
            )
            return

        rel_path = (
            dest_path.relative_to(self.server.repo_root)
            if dest_path.is_relative_to(self.server.repo_root)
            else dest_path
        )
        now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        att = BugAttachmentModel(
            id=uuid.uuid4().hex[:8],
            filename=filename,
            file_type=file_type,
            file_path=str(rel_path),
            size_bytes=len(file_bytes),
            description=desc,
            created_at=now_str,
        )
        self._send_json(att.model_dump(mode="json"))

    def _send_html(self, html: str) -> None:
        """Send HTML payload with UTF-8 encoding."""
        encoded = html.encode("utf-8")
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(encoded)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(encoded)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self.close_connection = True
        finally:
            self.close_connection = True

    def _send_json(self, data: Any, status: int = 200) -> None:
        """Send JSON response payload."""
        encoded = json.dumps(data, indent=2).encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(encoded)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(encoded)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self.close_connection = True
        finally:
            self.close_connection = True


class DashboardServer(ThreadingHTTPServer):
    """Unified HTTP server for VCS Smartlog diff workstation, code review, and bug tracking."""

    allow_reuse_address = True
    daemon_threads = True

    def get_request(self) -> Any:
        """Accept incoming connection and set client socket timeout to prevent lingering sockets."""
        sock, addr = super().get_request()
        sock.settimeout(10.0)
        return sock, addr

    def handle_error(self, request: Any, client_address: Any) -> None:
        """Handle client connection errors gracefully without printing tracebacks on client disconnects."""
        exc_type, exc_val, _ = sys.exc_info()
        if exc_type is not None:
            if issubclass(exc_type, (BrokenPipeError, ConnectionResetError, ConnectionAbortedError)):
                return
            if isinstance(exc_val, OSError) and getattr(exc_val, "errno", None) == errno.EMFILE:
                return
        super().handle_error(request, client_address)

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 8767,
        repo_root: Optional[Path] = None,
        initial_branch: Optional[str] = None,
        initial_commit: Optional[str] = None,
        sqlite_bug_file: Optional[Path] = None,
        sqlite_review_file: Optional[Path] = None,
        markdown_bugs_path: Optional[Path] = None,
        markdown_review_path: Optional[Path] = None,
        feedback_dir: Optional[Path] = None,
        revisions: Optional[List[str]] = None,
        fresh: bool = False,
        bind_and_activate: bool = True,
    ) -> None:
        """Initialize the unified dashboard workstation server."""
        ensure_high_fd_limit()
        self.repo_root = (repo_root or get_git_root()).resolve()
        self.git_engine = GitEngine(repo_root=self.repo_root)
        self.git_engine.ensure_feedback_worktree()
        self.host = host
        self.port = port
        self.active_branch = initial_branch or self.git_engine.get_current_branch()
        self.active_commit = initial_commit or "working"
        self.initial_sync_done: bool = False
        self._sync_lock = threading.Lock()

        md_review = markdown_review_path
        md_bugs = markdown_bugs_path

        custom_fb_dir = feedback_dir
        if custom_fb_dir is None:
            for sf in (sqlite_review_file, sqlite_bug_file):
                if sf and sf.parent.name not in ("build", "target"):
                    custom_fb_dir = sf.parent / "feedback" if (sf.parent / "feedback").exists() else sf.parent
                    break
        if custom_fb_dir is None and os.environ.get("FEEDBACK_DIR"):
            try:
                ws_root = get_git_root().resolve()
            except Exception:
                ws_root = self.repo_root.resolve()
            if self.repo_root.resolve() == ws_root:
                custom_fb_dir = Path(os.environ["FEEDBACK_DIR"]).resolve()

        review_state = sqlite_review_file.with_suffix(".json") if sqlite_review_file else None
        bug_state = sqlite_bug_file.with_suffix(".json") if sqlite_bug_file else None

        # Embedded review and bug servers without duplicate socket binding
        self.review_server = ReviewServer(
            host=host,
            port=port,
            repo_root=self.repo_root,
            feedback_dir=custom_fb_dir,
            markdown_output=md_review,
            state_file=review_state,
            sqlite_file=sqlite_review_file,
            revisions=revisions,
            fresh=fresh,
            bind_and_activate=False,
        )
        self.bug_server = BugReportServer(
            host=host,
            port=port,
            repo_root=self.repo_root,
            feedback_dir=custom_fb_dir,
            markdown_output=md_bugs,
            state_file=bug_state,
            sqlite_file=sqlite_bug_file,
            fresh=fresh,
            bind_and_activate=False,
        )

        if bind_and_activate:
            bound_port = port
            while True:
                try:
                    super().__init__((host, bound_port), DashboardRequestHandler)
                    break
                except OSError as err:
                    if bound_port == 0 or bound_port > port + 50:
                        raise err
                    bound_port += 1
            self.actual_port = self.server_port
        else:
            self.actual_port = port

    def get_url(self) -> str:
        """Return the base local HTTP URL for the dashboard workstation."""
        return f"http://{self.host}:{self.actual_port}"

    def build_session(self) -> DiffViewSessionModel:
        """Build DiffViewSessionModel snapshot of the current repository state."""
        branches = self.git_engine.get_branches()
        curr_branch = self.git_engine.get_current_branch()
        head_sha = self.git_engine.get_head_commit()
        smartlog_nodes = self.git_engine.get_smartlog_dag(limit=50)
        working_files = self.git_engine.get_working_tree_files()
        conflicts = self.git_engine.get_merge_conflicts()
        agent_feedback = [f for f in working_files if f.is_feedback]

        # Match bug reports with commits
        bug_dict: Dict[str, Any] = {}
        for b in self.bug_server.database.bugs:
            num = re.sub(r"^(?:BUG|WORM)[-_]", "", b.id, flags=re.IGNORECASE)
            bug_dict[f"BUG-{num}"] = b
            bug_dict[f"WORM-{num}"] = b
            if num.isdigit():
                norm_num = f"{int(num):03d}"
                bug_dict[f"BUG-{norm_num}"] = b
                bug_dict[f"WORM-{norm_num}"] = b
            bug_dict[b.id] = b

        # Collect existing feedback filenames once in-memory to prevent disk thrashing
        feedback_files: Set[str] = set()
        feedback_dir = self.repo_root / "feedback"
        if feedback_dir.exists():
            try:
                feedback_files = {p.name for p in feedback_dir.iterdir()}
            except OSError:
                pass

        for node in smartlog_nodes:
            # Canonicalize existing tag IDs and filter out non-existent bugs
            retained_tags: List[CommitBugTagModel] = []
            for tag in node.bug_tags:
                num = re.sub(r"^(?:BUG|WORM)[-_]", "", tag.id, flags=re.IGNORECASE)
                canonical_id = f"BUG-{int(num):03d}" if num.isdigit() else f"BUG-{num}"
                if canonical_id in bug_dict:
                    b = bug_dict[canonical_id]
                    tag.id = canonical_id
                    tag.title = b.title
                    tag.status = b.status.value if hasattr(b.status, "value") else str(b.status)
                    tag.severity = b.severity.value if hasattr(b.severity, "value") else str(b.severity)
                    retained_tags.append(tag)
                else:
                    candidates = [f"BUG_{num}.md", f"WORM_{num}.md"]
                    if num.isdigit():
                        candidates.extend([f"BUG_{int(num):03d}.md", f"BUG_{int(num)}.md", f"WORM_{int(num):03d}.md"])
                    if any(c in feedback_files for c in candidates):
                        tag.id = canonical_id
                        retained_tags.append(tag)
            node.bug_tags = retained_tags

            bug_ids = re.findall(r"\b((?:BUG|WORM)[_-][A-Za-z0-9]+(?:-[A-Za-z0-9]+)*)\b", node.subject, re.IGNORECASE)
            existing_ids = {t.id for t in node.bug_tags}
            for bid in bug_ids:
                num = re.sub(r"^(?:BUG|WORM)[-_]", "", bid, flags=re.IGNORECASE)
                canonical_id = f"BUG-{int(num):03d}" if num.isdigit() else f"BUG-{num}"
                if canonical_id not in existing_ids:
                    if canonical_id in bug_dict:
                        b = bug_dict[canonical_id]
                        node.bug_tags.append(
                            CommitBugTagModel(
                                id=canonical_id,
                                title=b.title,
                                status=b.status.value if hasattr(b.status, "value") else str(b.status),
                                severity=b.severity.value if hasattr(b.severity, "value") else str(b.severity),
                            )
                        )
                        existing_ids.add(canonical_id)
                    else:
                        candidates = [f"BUG_{num}.md", f"WORM_{num}.md"]
                        if num.isdigit():
                            candidates.extend(
                                [f"BUG_{int(num):03d}.md", f"BUG_{int(num)}.md", f"WORM_{int(num):03d}.md"]
                            )
                        matched = next((c for c in candidates if c in feedback_files), None)
                        if matched:
                            md_path = feedback_dir / matched
                            status = "OPEN"
                            title = canonical_id
                            severity = "LOW"
                            try:
                                content = md_path.read_text(encoding="utf-8", errors="replace")
                                for line in content.splitlines():
                                    if line.startswith("# ") and ("BUG-" in line or "WORM-" in line):
                                        title = line.split("]", 1)[-1].strip().lstrip("`").strip()
                                    if line.startswith("- **Status**:"):
                                        parts = line.split("`")
                                        if len(parts) >= 2:
                                            status = parts[1].strip()
                                    if line.startswith("- **Severity**:"):
                                        parts = line.split("`")
                                        if len(parts) >= 2:
                                            severity = parts[1].strip()
                            except Exception:
                                pass
                            node.bug_tags.append(
                                CommitBugTagModel(
                                    id=canonical_id,
                                    title=title,
                                    status=status,
                                    severity=severity,
                                )
                            )
                            existing_ids.add(canonical_id)

        # Ensure file watcher syncs any newly placed or edited CR feedback files (BUG-236)
        if hasattr(self, "review_server") and self.review_server:
            try:
                self.review_server.check_file_watch()
            except Exception:
                pass

        # Load Code Review stats for commits (BUG-199)
        cr_stats: dict[str, dict[str, Any]] = {}
        cr_db_path = (
            self.review_server.sqlite_file
            if hasattr(self, "review_server") and self.review_server
            else (self.repo_root / "build" / "code_review.sqlite")
        )
        if cr_db_path.exists():
            try:
                conn = sqlite3.connect(str(cr_db_path))
                try:
                    cursor = conn.cursor()
                    cursor.execute(
                        "SELECT commit_hash, COUNT(*), SUM(CASE WHEN resolved = 0 THEN 1 ELSE 0 END), SUM(CASE WHEN resolved = 1 THEN 1 ELSE 0 END) "
                        "FROM comments GROUP BY commit_hash"
                    )
                    for row in cursor.fetchall():
                        c_hash, total, open_c, res_c = row
                        if c_hash:
                            cr_stats[c_hash] = {
                                "total": total or 0,
                                "open": open_c or 0,
                                "resolved": res_c or 0,
                                "reviewed": True,
                            }
                    cursor.execute("SELECT key, value FROM metadata WHERE key IN ('revisions', 'commit_hash')")
                    meta = dict(cursor.fetchall())
                    revs = meta.get("revisions", "")
                    for node in smartlog_nodes:
                        if node.commit_hash in revs or node.short_hash in revs:
                            cr_stats.setdefault(node.commit_hash, {"total": 0, "open": 0, "resolved": 0})[
                                "reviewed"
                            ] = True
                finally:
                    conn.close()
            except Exception:
                pass

        for node in smartlog_nodes:
            if node.commit_hash in cr_stats:
                st = cr_stats[node.commit_hash]
                node.cr_open_count = st["open"]
                node.cr_resolved_count = st["resolved"]
                node.cr_total_count = st["total"]
                node.cr_reviewed = st.get("reviewed", False)

        repo_web_url = self.git_engine.get_repo_web_url()
        github_repo = ""
        if repo_web_url and "github.com/" in repo_web_url:
            github_repo = repo_web_url.split("github.com/", 1)[1].rstrip("/")

        return DiffViewSessionModel(
            repo_name=self.repo_root.name,
            repo_root=str(self.repo_root),
            repo_web_url=repo_web_url,
            github_repo=github_repo,
            branches=branches,
            current_branch=curr_branch,
            head_commit=head_sha,
            active_commit=self.active_commit,
            smartlog_nodes=smartlog_nodes,
            working_files=working_files,
            conflicts=conflicts,
            agent_feedback_files=agent_feedback,
            initial_sync_done=self.initial_sync_done,
            author_blacklist=get_author_blacklist(),
        )

    def get_review_session(self, revisions: Optional[List[str]] = None) -> ReviewSessionModel:
        """Get or initialize a review session for specific revisions or the default session."""
        if hasattr(self, "review_server") and self.review_server:
            try:
                self.review_server.check_file_watch()
            except Exception:
                pass

        blacklist = get_author_blacklist()

        if not revisions:
            if self.review_server.session:
                self.review_server.session.repo_root = str(self.repo_root)
                self.review_server.session.author_blacklist = blacklist
            return self.review_server.session

        resolved = self.git_engine.resolve_revisions(revisions)
        if not resolved:
            if self.review_server.session:
                self.review_server.session.repo_root = str(self.repo_root)
                self.review_server.session.author_blacklist = blacklist
            return self.review_server.session

        commit_hash = resolved[0]
        from provider.code_review.markdown_exporter import comment_matches_revisions

        if (
            self.review_server.session
            and self.review_server.session.commit_hash == commit_hash
            and set(self.review_server.session.revisions) == set(resolved)
        ):
            self.review_server.session.repo_root = str(self.repo_root)
            self.review_server.session.author_blacklist = blacklist
            self.review_server.session.comments = [
                c for c in self.review_server.session.comments if comment_matches_revisions(c, resolved)
            ]
            return self.review_server.session

        session = ReviewSessionModel(
            title=f"Code Review: {self.repo_root.name}",
            repo_name=self.repo_root.name,
            repo_root=str(self.repo_root),
            commit_hash=commit_hash,
            revisions=resolved,
            author_blacklist=blacklist,
            created_at=datetime.now(timezone.utc).isoformat(),
            updated_at=datetime.now(timezone.utc).isoformat(),
        )

        if self.review_server.feedback_dir.exists():
            for rev in resolved:
                cr_commit_path = self.review_server.feedback_dir / f"CR_{rev}.md"
                if cr_commit_path.exists():
                    session = self.review_server.exporter.merge_commit_feedback(session, cr_commit_path)

        if self.review_server.sqlite_store:
            try:
                placeholders = ",".join("?" for _ in resolved)
                empty_clause = " OR commit_hash = ''" if "working" in resolved else ""
                with self.review_server.sqlite_store._get_connection() as conn:
                    comment_rows = conn.execute(
                        "SELECT id, uuid, commit_hash, file_path, start_line, end_line, severity, status, body, author, code_snippet, created_at, resolved, resolution_notes "
                        f"FROM comments WHERE commit_hash IN ({placeholders}){empty_clause} ORDER BY file_path, start_line",
                        tuple(resolved),
                    ).fetchall()
                    existing_ids = {c.id for c in session.comments}
                    for row in comment_rows:
                        if row["id"] not in existing_ids:
                            session.comments.append(self.review_server.sqlite_store._row_to_comment(row))
            except Exception:
                pass

        session.comments = [c for c in session.comments if comment_matches_revisions(c, resolved)]
        self.review_server.session = session
        return session

    def sync_feedback(self) -> Dict[str, Any]:
        """Synchronize review and bug report feedback from workspace feedback/ directory."""
        with self._sync_lock:
            review_res = self.review_server.sync_feedback()
            bug_res = self.bug_server.sync_with_feedback_dir()
            self.initial_sync_done = True
            return {"status": "ok", "initial_sync_done": True, "review": review_res, "bugs": bug_res}

    def server_close(self) -> None:
        """Close server sockets and cleanup sub-servers."""
        self.review_server.server_close()
        self.bug_server.server_close()
        if hasattr(self, "socket") and self.socket:
            try:
                super().server_close()
            except Exception:
                pass
