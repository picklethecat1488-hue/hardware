"""Interactive Quake VCS Dashboard, Code Review, and Bug Report Workstation CLI.

Launches a unified local browser-based workstation with a Quake retro console theme,
providing Smartlog ancestor DAG tree navigation, staged/unstaged/untracked file management,
commit split/combine, merge conflict resolution, interactive line-by-line Code Review,
and integrated Bug Tracker, all served under a single endpoint.

Usage:
    python tools/forge.py
    python tools/forge.py --port 8767
    python tools/forge.py --list
    python tools/forge.py --branch main
    python tools/forge.py --goto 75d5f92
    python tools/forge.py --bugs
    python tools/forge.py --add-bug "Antenna on Q2" --severity HIGH --category PCB
    python tools/forge.py --resolve-bug BUG-014 --notes "Fixed trace routing"
    python tools/forge.py --reviews
    python tools/forge.py --add-comment "Check crystal routing" --file provider/pcb/router.py --line 10
    python tools/forge.py --resolve-comment abc123
    python tools/forge.py --verdict APPROVED
"""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple
import uuid

_tools_dir = Path(__file__).resolve().parent
_repo_dir = _tools_dir.parent
if str(_tools_dir) not in sys.path:
    sys.path.insert(0, str(_tools_dir))
if str(_repo_dir) not in sys.path:
    sys.path.insert(0, str(_repo_dir))

from model.bug_report import (
    BugCategory,
    BugReportModel,
    BugSeverity,
    BugStatus,
    ReviewTaskModel,
    ReviewTaskStatus,
)
from model.code_review import CommentModel, CommentStatus, ReviewSeverity, ReviewStatus, SuppressScope
from provider.dashboard.server import DashboardServer, ensure_high_fd_limit
from provider.vcs.git_engine import GitEngine, extract_line_snippet, get_git_root


def parse_arguments(args: Optional[List[str]] = None) -> argparse.Namespace:
    """Parse command line arguments for dashboard launcher."""
    raw_args = sys.argv[1:] if args is None else args
    subcommand_names = {
        "list-reviews",
        "list-bugs",
        "list-commits",
        "sync",
        "commit",
        "add-bug",
        "resolve-bug",
        "accept-bug",
        "reject-bug",
        "attach-commit",
        "add-task",
        "resolve-task",
        "migrate-resolved-bugs",
        "add-comment",
        "resolve-comment",
        "close-comment",
        "accept-comment",
        "reopen-comment",
        "reject-comment",
        "dismiss-comment",
        "bot-review",
        "apply-patch",
        "suppress-comment",
        "merge-check",
        "set-verdict",
    }
    has_subcommand = any(a in subcommand_names for a in raw_args)
    parser = argparse.ArgumentParser(
        description="Unified Quake VCS Dashboard, Code Review & Bug Tracker Workstation",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    # Server / Interface configuration
    parser.add_argument(
        "--port",
        type=int,
        default=8767,
        help="Local port number for the unified dashboard web workstation.",
    )
    parser.add_argument(
        "--host",
        type=str,
        default="127.0.0.1",
        help="Host interface address to bind.",
    )
    parser.add_argument(
        "--branch",
        type=str,
        default=None,
        help="Open dashboard on a specific git branch.",
    )
    parser.add_argument(
        "--goto",
        type=str,
        default=None,
        help="Jump directly to a specific commit hash or reference.",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="Print smartlog DAG tree and working tree summary to terminal console and exit.",
    )
    parser.add_argument(
        "--sync",
        action="store_true",
        help="Download latest changes from remote repository and exit.",
    )
    parser.add_argument(
        "--commit",
        nargs="?",
        const="",
        type=str,
        default=None,
        help="Commit changes to repository and exit.",
    )
    parser.add_argument(
        "--browser",
        choices=["webview", "eel"],
        default="webview",
        help="Target display environment ('webview' native window, or 'eel').",
    )
    parser.add_argument(
        "--webview",
        action="store_const",
        dest="browser",
        const="webview",
        help="Open dashboard in a native desktop application window.",
    )
    parser.add_argument(
        "--eel",
        action="store_const",
        dest="browser",
        const="eel",
        help="Open dashboard in a standalone Eel application window.",
    )
    parser.add_argument(
        "--app",
        action="store_const",
        dest="browser",
        const="webview",
        help="Alias for native standalone application window.",
    )
    parser.add_argument(
        "--no-browser",
        "--no-app",
        action="store_true",
        dest="no_browser",
        help="Disable automatic desktop application window launch on server start.",
    )
    parser.add_argument(
        "--no-detach",
        "--foreground",
        action="store_true",
        dest="no_detach",
        help="Run workstation server in the foreground without detaching from terminal.",
    )
    parser.add_argument(
        "--stop",
        action="store_true",
        help="Stop any running background dashboard workstation server.",
    )
    parser.add_argument(
        "--restart",
        action="store_true",
        help="Restart existing dashboard workstation if already running.",
    )

    # Database & Session Configuration
    parser.add_argument(
        "--db-file",
        dest="db_file",
        type=Path,
        default=None,
        help="Custom SQLite database file for review or bugs.",
    )
    parser.add_argument(
        "--feedback-dir",
        dest="feedback_dir",
        type=Path,
        default=None,
        help="Custom feedback directory for BUG_*.md and CR_*.md files (defaults to FEEDBACK_DIR or repo_root/feedback).",
    )
    parser.add_argument(
        "--fresh",
        action="store_true",
        help="Start a fresh tracking or review session.",
    )

    # Bug Tracker CLI Commands
    parser.add_argument(
        "--bugs",
        "--list-bugs",
        action="store_true",
        help="List all active bugs directly in the terminal and exit.",
    )
    parser.add_argument(
        "--open",
        action="store_true",
        help="When listing bugs or reviews, only show open / unresolved issues.",
    )
    parser.add_argument(
        "--planned",
        action="store_true",
        help="When listing bugs, only show Planned issues.",
    )
    parser.add_argument(
        "--add-bug",
        "--add",
        dest="add_bug",
        type=str,
        help="Quickly register a new bug with the specified title.",
    )
    severity_choices = [s.value for s in BugSeverity] + [s.value for s in ReviewSeverity]
    parser.add_argument(
        "--severity",
        choices=severity_choices,
        default=BugSeverity.MEDIUM.value,
        help="Severity level when registering a new bug or review comment.",
    )
    parser.add_argument(
        "--category",
        choices=[c.value for c in BugCategory],
        default=BugCategory.PCB.value,
        help="Subsystem category when registering a new bug.",
    )
    parser.add_argument(
        "--component",
        type=str,
        default="",
        help="Component or file name affected by the bug.",
    )
    parser.add_argument(
        "--description",
        type=str,
        default="",
        help="Detailed description for quick-added bug.",
    )
    parser.add_argument(
        "--resolve-bug",
        "--resolve",
        dest="resolve_bug",
        type=str,
        help="Mark a bug ID as RESOLVED (e.g. --resolve-bug BUG-001).",
    )
    parser.add_argument(
        "--notes",
        type=str,
        default="",
        help="Resolution notes when resolving a bug.",
    )

    # Code Review CLI Commands
    if not has_subcommand:
        parser.add_argument(
            "commits",
            nargs="*",
            help="Optional commits or revision ranges to inspect in code review (e.g. HEAD~1, 542007d).",
        )
    parser.add_argument(
        "--reviews",
        action="store_true",
        help="List all active code review comments in the terminal and exit.",
    )
    parser.add_argument(
        "--add-comment",
        type=str,
        help="Quickly add a review comment with the specified body text.",
    )
    parser.add_argument(
        "--file",
        "--comment-file",
        dest="comment_file",
        type=str,
        default="",
        help="Target file path for quick-added review comment.",
    )
    parser.add_argument(
        "--line",
        "--comment-line",
        dest="comment_line",
        type=int,
        default=1,
        help="Line number for quick-added review comment.",
    )
    parser.add_argument(
        "--resolve-comment",
        type=str,
        help="Mark a review comment ID as RESOLVED (e.g. --resolve-comment abc123).",
    )
    parser.add_argument(
        "--close-comment",
        "--accept-comment",
        dest="close_comment",
        type=str,
        help="Accept and close a review comment ID as CLOSED (e.g. --close-comment abc123).",
    )
    parser.add_argument(
        "--reopen-comment",
        "--reject-comment",
        dest="reopen_comment",
        type=str,
        help="Reopen a resolved or closed review comment ID to OPEN (e.g. --reopen-comment abc123).",
    )
    parser.add_argument(
        "--closed",
        action="store_true",
        help="When listing reviews, include CLOSED comments.",
    )
    parser.add_argument(
        "--all-users",
        "--all",
        dest="all_users",
        action="store_true",
        help="Show reviews and bugs from all users instead of filtering to current user.",
    )
    parser.add_argument(
        "--user",
        type=str,
        default="",
        help="Filter reviews and bugs to a specific author user name or email.",
    )
    parser.add_argument(
        "--verdict",
        choices=[s.value for s in ReviewStatus],
        help="Set overall review verdict from CLI.",
    )

    # Subcommands (BUG-240)
    subparsers = parser.add_subparsers(dest="subcommand", help="Workstation subcommands")

    # list-reviews
    p_reviews = subparsers.add_parser("list-reviews", help="List active code review comments and exit.")
    p_reviews.add_argument("--open", action="store_true", help="Only show unresolved (OPEN) review findings.")
    p_reviews.add_argument("--closed", action="store_true", help="Include CLOSED review findings.")
    p_reviews.add_argument(
        "--all-users", "--all", dest="all_users", action="store_true", help="Show reviews from all users."
    )
    p_reviews.add_argument("--user", type=str, default="", help="Filter comments to specific author.")
    p_reviews.add_argument("commits", nargs="*", help="Optional commits or revision ranges to inspect.")

    # list-bugs
    p_bugs = subparsers.add_parser("list-bugs", help="List all active bugs directly in terminal and exit.")
    p_bugs.add_argument("--open", action="store_true", help="Only show open / unresolved issues.")
    p_bugs.add_argument("--planned", action="store_true", help="Only show Planned issues.")
    p_bugs.add_argument(
        "--severity",
        choices=[s.value for s in BugSeverity],
        default=None,
        help="Filter by severity.",
    )
    p_bugs.add_argument(
        "--category",
        choices=[c.value for c in BugCategory],
        default=None,
        help="Filter by category.",
    )
    p_bugs.add_argument("--all-users", "--all", dest="all_users", action="store_true", help="Show bugs from all users.")
    p_bugs.add_argument("--user", type=str, default="", help="Filter bugs to specific author.")

    # list-commits
    subparsers.add_parser("list-commits", help="Print smartlog DAG tree and working tree summary to console.")

    # sync
    subparsers.add_parser("sync", help="Download latest changes from remote repository and exit.")

    # commit
    p_commit = subparsers.add_parser("commit", help="Commit untracked/staged or specified files.")
    p_commit.add_argument("-m", "--message", dest="commit_message", default="", help="Commit message.")
    p_commit.add_argument("args", nargs="*", default=[], help="Commit message (if -m omitted) and/or files to commit.")
    p_commit.add_argument(
        "--files", nargs="+", dest="flag_files", default=None, help="Optional specific files to commit."
    )
    p_commit.add_argument(
        "-a",
        "--all",
        dest="all_files",
        action="store_true",
        help="Stage all tracked and untracked changes before committing.",
    )
    p_commit.add_argument("--amend", action="store_true", help="Amend HEAD commit.")

    # add-bug
    p_add_b = subparsers.add_parser("add-bug", help="Quickly register a new bug report.")
    p_add_b.add_argument("title", nargs="?", default="", help="Bug title.")
    p_add_b.add_argument("--title", dest="bug_title", default="", help="Bug title.")
    p_add_b.add_argument("--severity", choices=[s.value for s in BugSeverity], default=BugSeverity.MEDIUM.value)
    p_add_b.add_argument("--category", choices=[c.value for c in BugCategory], default=BugCategory.PCB.value)
    p_add_b.add_argument("--component", default="")
    p_add_b.add_argument("--description", default="")

    # resolve-bug
    p_res_b = subparsers.add_parser("resolve-bug", help="Mark a bug ID as RESOLVED.")
    p_res_b.add_argument("id", nargs="?", default="", help="Bug ID (e.g. BUG-001).")
    p_res_b.add_argument("--id", dest="bug_id", default="", help="Bug ID.")
    p_res_b.add_argument("--notes", default="", help="Resolution notes.")

    # accept-bug
    p_acc_b = subparsers.add_parser("accept-bug", help="Accept a resolved bug and transition to CLOSED.")
    p_acc_b.add_argument("id", nargs="?", default="", help="Bug ID to accept (e.g. BUG-001).")
    p_acc_b.add_argument("--id", dest="bug_id", default="", help="Bug ID.")
    p_acc_b.add_argument("--notes", default="", help="Optional acceptance note.")

    # reject-bug
    p_rej_b = subparsers.add_parser("reject-bug", help="Reject a resolved bug and reopen it with feedback.")
    p_rej_b.add_argument("id", nargs="?", default="", help="Bug ID to reject (e.g. BUG-001).")
    p_rej_b.add_argument("--id", dest="bug_id", default="", help="Bug ID.")
    p_rej_b.add_argument("--notes", default="", help="Rejection feedback explaining why the fix was rejected.")

    # attach-commit
    p_att_c = subparsers.add_parser("attach-commit", help="Attach a git commit hash to a bug report.")
    p_att_c.add_argument("id", nargs="?", default="", help="Bug ID (e.g. BUG-001).")
    p_att_c.add_argument("commit", nargs="?", default="", help="Commit hash to attach.")
    p_att_c.add_argument("--id", dest="bug_id", default="", help="Bug ID.")
    p_att_c.add_argument("--commit", dest="commit_id", default="", help="Commit hash to attach.")

    # add-task
    p_add_t = subparsers.add_parser("add-task", help="Add a review task or functional checklist item to a bug.")
    p_add_t.add_argument("id", nargs="?", default="", help="Bug ID (e.g. BUG-001).")
    p_add_t.add_argument("--id", dest="bug_id", default="", help="Bug ID.")
    p_add_t.add_argument("--title", required=True, help="Task title / description.")
    p_add_t.add_argument("--command", default="", help="Optional shell or demo command.")

    # resolve-task
    p_res_t = subparsers.add_parser("resolve-task", help="Update the status of a review task.")
    p_res_t.add_argument("id", nargs="?", default="", help="Bug ID (e.g. BUG-001).")
    p_res_t.add_argument("--id", dest="bug_id", default="", help="Bug ID.")
    p_res_t.add_argument("--task-id", required=True, help="Task ID.")
    p_res_t.add_argument(
        "--status", choices=["PENDING", "COMPLETED", "FAILED"], default=None, help="Explicit target status."
    )
    p_res_t.add_argument("--failed", action="store_true", help="Mark task as FAILED instead of COMPLETED.")
    p_res_t.add_argument("--notes", default="", help="Optional task execution notes.")

    # migrate-resolved-bugs
    p_mig = subparsers.add_parser(
        "migrate-resolved-bugs",
        help="Migrate legacy resolved bugs to CLOSED status.",
    )
    p_mig.add_argument("--dry-run", action="store_true", help="Preview bugs to be migrated without modifying database.")
    p_mig.add_argument(
        "--all", action="store_true", default=False, help="Migrate all RESOLVED bugs to CLOSED regardless of timestamp."
    )
    p_mig.add_argument(
        "--before",
        type=str,
        default="2026-11-05 14:00:00 UTC",
        help="Only migrate bugs resolved on or before this UTC timestamp.",
    )
    p_mig.add_argument("--exclude", type=str, default="", help="Comma-separated bug IDs to exclude from migration.")

    # add-comment
    p_add_c = subparsers.add_parser("add-comment", help="Quickly add a review comment.")
    p_add_c.add_argument("body", nargs="?", default="", help="Comment body.")
    p_add_c.add_argument("--body", dest="comment_body", default="")
    p_add_c.add_argument("--file", dest="comment_file", required=True, help="Target file path.")
    p_add_c.add_argument("--line", dest="comment_line", type=int, default=1, help="Line number.")
    p_add_c.add_argument("--severity", choices=[s.value for s in ReviewSeverity], default="MUST_FIX")
    p_add_c.add_argument("--commit", default="working")

    # resolve-comment
    p_res_c = subparsers.add_parser("resolve-comment", help="Mark a review comment ID as RESOLVED.")
    p_res_c.add_argument("id", nargs="?", default="", help="Comment ID.")
    p_res_c.add_argument("--id", dest="comment_id", default="")
    p_res_c.add_argument("--notes", default="", help="Optional resolution notes.")

    # close-comment
    p_cls_c = subparsers.add_parser(
        "close-comment",
        aliases=["accept-comment"],
        help="Accept and transition a review comment ID to CLOSED.",
    )
    p_cls_c.add_argument("id", nargs="?", default="", help="Comment ID.")
    p_cls_c.add_argument("--id", dest="comment_id", default="")
    p_cls_c.add_argument("--notes", default="", help="Optional acceptance notes.")

    # reopen-comment
    p_reopen_c = subparsers.add_parser(
        "reopen-comment",
        help="Reopen a resolved, closed, or rejected review comment ID to OPEN.",
    )
    p_reopen_c.add_argument("id", nargs="?", default="", help="Comment ID.")
    p_reopen_c.add_argument("--id", dest="comment_id", default="")
    p_reopen_c.add_argument("--notes", default="", help="Optional reopen feedback notes.")

    # reject-comment
    p_reject_c = subparsers.add_parser(
        "reject-comment",
        aliases=["dismiss-comment"],
        help="Reject/dismiss a review or bot comment ID (persisting bot_fingerprint suppression).",
    )
    p_reject_c.add_argument("id", nargs="?", default="", help="Comment ID.")
    p_reject_c.add_argument("--id", dest="comment_id", default="")
    p_reject_c.add_argument("--notes", default="", help="Optional rejection notes.")

    # bot-review
    p_bot_r = subparsers.add_parser("bot-review", help="Run offline SHUB diff compliance review.")
    p_bot_r.add_argument("--rev", default="working", help="Target commit or range (default: working).")
    p_bot_r.add_argument("--file", dest="bot_file", default="", help="Optional file path filter.")

    # apply-patch
    p_app_p = subparsers.add_parser("apply-patch", help="Apply a suggested bot patch for a comment ID.")
    p_app_p.add_argument("id", nargs="?", default="", help="Comment ID.")
    p_app_p.add_argument("--id", dest="comment_id", default="")
    p_app_p.add_argument("--amend", action="store_true", help="Also amend HEAD commit with the patched file.")

    # suppress-comment
    p_sup_c = subparsers.add_parser("suppress-comment", help="Insert LINE, FILE, or DOC_RULE suppression for comment.")
    p_sup_c.add_argument("id", nargs="?", default="", help="Comment ID.")
    p_sup_c.add_argument("--id", dest="comment_id", default="")
    p_sup_c.add_argument("--scope", choices=["line", "file", "doc"], default="line", help="Suppression scope.")
    p_sup_c.add_argument("--notes", default="", help="Optional suppression rationale.")

    # merge-check
    p_mrg_c = subparsers.add_parser("merge-check", help="Run SHUB diff review & check zero open MUST_FIX findings.")
    p_mrg_c.add_argument("revs", nargs="*", default=[], help="Optional revisions to check.")

    # set-verdict
    p_verd = subparsers.add_parser("set-verdict", help="Set overall review verdict from CLI.")
    p_verd.add_argument("verdict", choices=[s.value for s in ReviewStatus])

    # stop
    subparsers.add_parser("stop", help="Stop running dashboard workstation.")

    # restart
    p_restart = subparsers.add_parser("restart", help="Restart existing dashboard workstation.")
    p_restart.add_argument(
        "--port",
        type=int,
        default=8767,
        help="Local port number for the unified dashboard web workstation.",
    )
    p_restart.add_argument(
        "--host",
        type=str,
        default="127.0.0.1",
        help="Host interface address to bind.",
    )
    p_restart.add_argument(
        "--browser",
        choices=["webview", "eel"],
        default="webview",
        help="Target display environment ('webview' native window, or 'eel').",
    )
    p_restart.add_argument(
        "--no-browser",
        "--no-app",
        action="store_true",
        dest="no_browser",
        help="Disable automatic desktop application window launch on server start.",
    )
    p_restart.add_argument(
        "--no-detach",
        "--foreground",
        action="store_true",
        dest="no_detach",
        help="Run workstation server in the foreground without detaching from terminal.",
    )

    parsed = parser.parse_args(args)
    if not hasattr(parsed, "commits"):
        parsed.commits = []
    return parsed


def is_pid_alive(pid: int) -> bool:
    """Check if a process with the given PID is running on the local system."""
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except (OSError, ProcessLookupError):
        return False


def is_port_in_use(host: str, port: int) -> bool:
    """Check if a network port is currently open and accepting connections."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        try:
            s.connect((host, port))
            return True
        except (OSError, ConnectionRefusedError):
            return False


def get_dashboard_lock_file(repo_root: Path, port: int = 8877) -> Path:
    """Return filesystem path for the dashboard single-instance lock file."""
    build_dir = repo_root / "build"
    target_dir = repo_root / "target"
    if build_dir.exists():
        return build_dir / f"dashboard_{port}.lock"
    if target_dir.exists():
        return target_dir / f"dashboard_{port}.lock"
    return Path(tempfile.gettempdir()) / f"dashboard_{repo_root.name}_{port}.lock"


def has_active_window_process(server_pid: int) -> bool:
    """Check if the given server PID has an active child GUI window process.

    Args:
        server_pid: Process identifier of the dashboard server.

    Returns:
        True if an active child GUI process is running, False otherwise.
    """
    if server_pid <= 0:
        return False
    try:
        import psutil

        parent = psutil.Process(server_pid)
        for child in parent.children(recursive=True):
            if child.is_running():
                cmdline = " ".join(child.cmdline()).lower()
                if any(k in cmdline for k in ("webview", "chrome", "edge", "brave", "eel")):
                    return True
        return False
    except Exception:
        if os.name == "posix":
            try:
                res = subprocess.run(["pgrep", "-P", str(server_pid)], capture_output=True, text=True)
                return bool(res.stdout.strip())
            except Exception:
                pass
        return False


def check_existing_instance(
    lock_file: Path,
    host: str,
    port: int,
    cleanup_orphaned: bool = False,
) -> Optional[Tuple[int, str]]:
    """Check if another dashboard instance is already running.

    Args:
        lock_file: Path to the PID lock file.
        host: Host interface string.
        port: Port integer.
        cleanup_orphaned: If True and the server is running without an active GUI window,
            terminate the stale server process and clear the lock file.

    Returns:
        (pid, url) if running, or None otherwise.
    """
    if lock_file.exists():
        try:
            content = lock_file.read_text(encoding="utf-8").strip()
            data = json.loads(content)
            pid = data.get("pid", 0)
            url = data.get("url", f"http://{host}:{port}")
            no_browser = data.get("no_browser", False)
            if pid and is_pid_alive(pid) and is_port_in_use(host, port):
                if cleanup_orphaned and not no_browser and pid != os.getpid() and not has_active_window_process(pid):
                    try:
                        os.kill(pid, signal.SIGTERM)
                    except OSError:
                        pass
                    try:
                        lock_file.unlink(missing_ok=True)
                    except OSError:
                        pass
                    return None
                return (pid, url)
        except Exception:
            pass
        try:
            lock_file.unlink(missing_ok=True)
        except OSError:
            pass

    if is_port_in_use(host, port):
        return (0, f"http://{host}:{port}")

    return None


def stop_dashboard_instance(pid: int, lock_file: Path, host: str, port: int) -> bool:
    """Terminate a running dashboard process and clear its lockfile.

    Args:
        pid: Process ID of the running dashboard instance.
        lock_file: Path to the dashboard lockfile.
        host: Host interface string.
        port: Port integer.

    Returns:
        True if an instance was stopped, False otherwise.
    """
    stopped = False
    if pid > 0:
        try:
            os.kill(pid, signal.SIGTERM)
            deadline = time.time() + 3.0
            while time.time() < deadline and is_pid_alive(pid):
                time.sleep(0.05)
            if is_pid_alive(pid):
                os.kill(pid, signal.SIGKILL)
            stopped = True
        except OSError:
            pass
    try:
        lock_file.unlink(missing_ok=True)
    except OSError:
        pass
    port_deadline = time.time() + 3.0
    while time.time() < port_deadline and is_port_in_use(host, port):
        time.sleep(0.05)
    return stopped


from provider.browser import launch_browser
from provider.shell import Logger


def print_cli_smartlog(engine: GitEngine) -> None:
    """Print formatted Smartlog ancestor DAG tree and working tree status to console."""
    repo_name = engine.repo_root.name
    branch = engine.get_current_branch()
    head = engine.get_head_commit()
    nodes = engine.get_smartlog_dag(limit=30)
    working_files = engine.get_working_tree_files()
    conflicts = engine.get_merge_conflicts()

    print("\n" + "=" * 70)
    print(f"  QUAKE VCS // SMARTLOG DAG TREE : {repo_name} (branch: {branch})")
    print("=" * 70)

    staged = [f for f in working_files if f.is_staged and not f.is_feedback]
    unstaged = [f for f in working_files if not f.is_staged and not f.is_untracked and not f.is_conflicted]
    untracked = [f for f in working_files if f.is_untracked]
    feedback = [f for f in working_files if f.is_feedback]

    print(
        f"  @  WORKING TREE : {len(staged)} staged, {len(unstaged)} unstaged, {len(untracked)} untracked, {len(conflicts)} conflicts"
    )
    if conflicts:
        for c in conflicts:
            print(f"     ⚠ CONFLICT : {c.path} ({c.conflict_markers_count} markers)")
    if staged:
        for f in staged:
            print(f"     ✓ STAGED   : {f.path} (+{f.additions} -{f.deletions})")
    if feedback:
        print(f"     🤖 FEEDBACK : {len(feedback)} agent feedback files (feedback/)")

    print("  |")

    for node in nodes:
        marker = node.graph_art or node.graph_symbol
        branch_str = f" ({', '.join(node.branches)})" if node.branches else ""
        pr_str = f" [{node.pr_status}]" if node.pr_status else ""
        head_mark = " (HEAD)" if node.commit_hash == head else ""
        print(
            f"  {marker}  {node.short_hash}{head_mark}{branch_str}{pr_str} - {node.subject} ({node.relative_date or node.date}) <{node.author}>"
        )
        for bug in node.bug_tags:
            print(f"     🏷  {bug.id}: [{bug.status}] {bug.title}")
    print("=" * 70 + "\n")


def print_cli_bugs(
    server: Any,
    open_only: bool = False,
    planned_only: bool = False,
    all_users: bool = False,
    filter_user: str = "",
    engine: Optional[GitEngine] = None,
    severity: Optional[str] = None,
    category: Optional[str] = None,
) -> None:
    """Print bug tracker status to terminal console with optional filtering."""
    if hasattr(server, "bug_server"):
        bugs = server.bug_server.database.bugs
        actual_server = server
    elif hasattr(server, "database"):
        bugs = server.database.bugs
        actual_server = getattr(server, "server", None)
    elif hasattr(server, "bugs"):
        bugs = server.bugs
        actual_server = None
    else:
        bugs = []
        actual_server = None

    print("\n=== Hardware Bug Tracker ===")
    if not bugs:
        print("No bugs registered.\n")
        return

    curr_user = engine.get_current_user() if engine else {"name": "", "email": ""}
    filtered = []
    for b in bugs:
        if open_only and b.status in (BugStatus.CLOSED, BugStatus.PLANNED):
            continue
        if planned_only and b.status != BugStatus.PLANNED:
            continue
        if severity and b.severity.value != severity:
            continue
        if category and b.category.value != category:
            continue

        # Per-user filtering (BUG-239)
        if not all_users and engine and actual_server:
            bug_file = actual_server.repo_root / "feedback" / f"{b.id}.md"
            b_author = engine.get_file_author(bug_file)
            if filter_user:
                if (
                    filter_user.lower() not in b_author["name"].lower()
                    and filter_user.lower() not in b_author["email"].lower()
                ):
                    continue
            elif curr_user["name"]:
                if b_author["name"] != curr_user["name"] and b_author["email"] != curr_user["email"]:
                    continue
        filtered.append(b)

    for b in filtered:
        chk = "[X]" if b.status == BugStatus.CLOSED else ("[?]" if b.status == BugStatus.RESOLVED else "[ ]")
        comp = f" ({b.component})" if b.component else ""
        status_disp = "RESOLVED (AWAITING REVIEW)" if b.status == BugStatus.RESOLVED else b.status.value
        print(f"  {chk} [{b.id}] [{b.severity.value}] [{b.category.value}] {b.title}{comp} -> {status_disp}")

    total_open = sum(1 for b in filtered if b.status not in (BugStatus.CLOSED, BugStatus.PLANNED))
    awaiting_review = sum(1 for b in filtered if b.status == BugStatus.RESOLVED)
    total_all = len(filtered)
    review_info = f", {awaiting_review} awaiting review" if awaiting_review else ""
    print(f"\nShowing {len(filtered)} issues ({total_open} open/review{review_info}, {total_all} total).\n")


def print_cli_reviews(
    server: DashboardServer,
    open_only: bool = False,
    include_closed: bool = False,
    all_users: bool = False,
    filter_user: str = "",
    engine: Optional[GitEngine] = None,
) -> None:
    """Print code review comments to terminal console with optional per-user and status filtering."""
    session = server.review_server.session
    print("\n=== Code Review Session ===")
    print(f"  Title:   {session.title}")
    print(f"  Verdict: {session.verdict.value}")

    curr_user = engine.get_current_user() if engine else {"name": "", "email": ""}
    comments = []
    for c in session.comments:
        c_status = getattr(c, "status", CommentStatus.RESOLVED if c.resolved else CommentStatus.OPEN)
        if open_only and (c.resolved or c_status != CommentStatus.OPEN):
            continue
        if not open_only and not include_closed and c_status == CommentStatus.CLOSED:
            continue
        # Per-user filtering (BUG-239)
        if not all_users and engine:
            if filter_user:
                if filter_user.lower() not in (c.author or "").lower():
                    continue
            elif curr_user["name"]:
                c_author = c.author or ""
                if c_author not in ("Reviewer", "", curr_user["name"], curr_user["email"]):
                    continue
                if c.commit and c.commit != "working":
                    commit_author = engine.get_commit_author(c.commit)
                    if commit_author["name"] != curr_user["name"] and commit_author["email"] != curr_user["email"]:
                        continue
        comments.append(c)

    counts = {}
    for c in comments:
        sev = c.severity.value if hasattr(c.severity, "value") else str(c.severity)
        counts[sev] = counts.get(sev, 0) + 1
    unresolved_count = sum(1 for c in comments if not c.resolved)
    total_count = len(comments)
    print(
        f"  Findings: {total_count} total "
        f"({counts.get('MUST_FIX', 0)} MUST_FIX, {counts.get('PROPOSAL', 0)} PROPOSAL, {counts.get('NIT', 0)} NIT) - {unresolved_count} unresolved"
    )
    if not comments:
        print("  No comments registered.\n")
    else:
        for c in comments:
            c_status = getattr(c, "status", CommentStatus.RESOLVED if c.resolved else CommentStatus.OPEN)
            status_val = c_status.value if hasattr(c_status, "value") else str(c_status)
            chk = "[X]" if status_val == "CLOSED" else ("[?]" if c.resolved else "[ ]")
            summary_line = c.body.splitlines()[0] if c.body else ""
            print(
                f"  {chk} [{c.id}] [{status_val}] [{c.severity.value}] {c.file_path}:{c.start_line} -> {summary_line}"
            )
        print(f"\nShowing {len(comments)} comments ({unresolved_count} unresolved, {total_count} total).\n")


def handle_cli_commit(
    engine: GitEngine,
    message: str = "",
    files: Optional[List[str]] = None,
    all_files: bool = False,
    amend: bool = False,
) -> str:
    """Execute git commit or amend via GitEngine for CLI commands.

    Args:
        engine: GitEngine instance.
        message: Commit message string.
        files: Optional specific files to commit.
        all_files: If True, stage all working tree changes.
        amend: If True, amend HEAD commit.

    Returns:
        Commit SHA string.
    """
    if amend and not message:
        message = engine.get_head_commit_message()

    if not message.strip():
        print("Error: Commit message cannot be empty.", file=sys.stderr)
        sys.exit(1)

    file_targets = files
    if all_files:
        file_targets = [f.path for f in engine.get_working_tree_files()]
    elif file_targets is None:
        working_files = engine.get_working_tree_files()
        staged = [f.path for f in working_files if f.is_staged]
        if not staged and working_files:
            file_targets = [f.path for f in working_files]

    try:
        sha = engine.commit_files(message=message, file_paths=file_targets, amend=amend)
        short_sha = sha[:7] if sha else ""
        action = "Amended" if amend else "Committed"
        print(f"\n[Quake VCS] {action} {short_sha}: {message}\n")
        return sha
    except (RuntimeError, ValueError) as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


def main(cli_args: Optional[List[str]] = None) -> None:
    """Launch the Quake dashboard CLI or workstation server."""
    ensure_high_fd_limit()
    args = parse_arguments(cli_args)
    repo_root = get_git_root()
    engine = GitEngine(repo_root=repo_root)
    engine.ensure_feedback_worktree()

    subcmd = getattr(args, "subcommand", None)

    # Check if this invocation is CLI-only (no server socket needed)
    is_cli_only = bool(
        subcmd
        or getattr(args, "commit", None) is not None
        or getattr(args, "sync", False)
        or getattr(args, "bugs", False)
        or getattr(args, "add_bug", None)
        or getattr(args, "resolve_bug", None)
        or getattr(args, "reviews", False)
        or getattr(args, "add_comment", None)
        or getattr(args, "resolve_comment", None)
        or getattr(args, "close_comment", None)
        or getattr(args, "reopen_comment", None)
        or getattr(args, "verdict", None)
        or (getattr(args, "list", False) and getattr(args, "db_file", None))
    )

    commits_arg = getattr(args, "commits", None)
    is_review_cmd = bool(
        subcmd
        in (
            "list-reviews",
            "add-comment",
            "resolve-comment",
            "close-comment",
            "accept-comment",
            "reopen-comment",
            "reject-comment",
            "set-verdict",
        )
        or getattr(args, "reviews", False)
        or getattr(args, "add_comment", None)
        or getattr(args, "resolve_comment", None)
        or getattr(args, "close_comment", None)
        or getattr(args, "reopen_comment", None)
        or getattr(args, "verdict", None)
        or commits_arg
    )
    is_bug_cmd = bool(
        subcmd
        in (
            "list-bugs",
            "add-bug",
            "resolve-bug",
            "accept-bug",
            "reject-bug",
            "attach-commit",
            "add-task",
            "resolve-task",
            "migrate-resolved-bugs",
        )
        or getattr(args, "bugs", False)
        or getattr(args, "planned", False)
        or getattr(args, "add_bug", None)
        or getattr(args, "resolve_bug", None)
    )
    review_db = args.db_file if (args.db_file and not is_bug_cmd) else None
    bug_db = args.db_file if (args.db_file and not is_review_cmd) else None

    lock_file = get_dashboard_lock_file(repo_root, args.port)

    if getattr(args, "stop", False) or subcmd == "stop":
        existing = check_existing_instance(lock_file, args.host, args.port)
        if existing is not None:
            pid, _ = existing
            if pid > 0:
                stop_dashboard_instance(pid, lock_file, args.host, args.port)
                print(f"Stopped dashboard workstation (PID {pid}).")
            else:
                try:
                    lock_file.unlink(missing_ok=True)
                except OSError:
                    pass
                print("Dashboard workstation is running on port, but PID is unknown.")
        else:
            print("No dashboard workstation is running.")
        return

    if getattr(args, "restart", False) or subcmd == "restart":
        existing = check_existing_instance(lock_file, args.host, args.port)
        if existing is not None:
            pid, _ = existing
            if pid > 0:
                print(f"Restarting dashboard workstation (stopping existing PID {pid})...")
                stop_dashboard_instance(pid, lock_file, args.host, args.port)
            else:
                try:
                    lock_file.unlink(missing_ok=True)
                except OSError:
                    pass

    if not is_cli_only:
        existing = check_existing_instance(
            lock_file,
            args.host,
            args.port,
            cleanup_orphaned=not getattr(args, "no_browser", False),
        )
        if existing is not None:
            pid, existing_url = existing
            pid_str = f" (PID {pid})" if pid else ""
            print(f"Dashboard workstation is already running at {existing_url}{pid_str}.")
            if not getattr(args, "no_browser", False):
                browser_target = getattr(args, "browser", "webview")
                if browser_target == "webview":
                    launch_browser(existing_url)
                else:
                    launch_browser(existing_url, browser=browser_target)
            return

    server = DashboardServer(
        host=args.host,
        port=args.port,
        repo_root=repo_root,
        initial_branch=args.branch,
        initial_commit=args.goto,
        sqlite_bug_file=bug_db,
        sqlite_review_file=review_db,
        feedback_dir=getattr(args, "feedback_dir", None),
        revisions=commits_arg if commits_arg else None,
        fresh=args.fresh,
        bind_and_activate=not is_cli_only,
    )

    all_users = getattr(args, "all_users", False)
    filter_user = getattr(args, "user", "") or ""

    # Route Subcommands (BUG-240)
    match subcmd:
        case "list-reviews":
            print_cli_reviews(
                server,
                open_only=getattr(args, "open", False),
                include_closed=getattr(args, "closed", False),
                all_users=all_users,
                filter_user=filter_user,
                engine=engine,
            )
            return
        case "list-bugs":
            print_cli_bugs(
                server,
                open_only=getattr(args, "open", False),
                planned_only=getattr(args, "planned", False),
                all_users=all_users,
                filter_user=filter_user,
                engine=engine,
                severity=getattr(args, "severity", None),
                category=getattr(args, "category", None),
            )
            return
        case "list-commits":
            print_cli_smartlog(engine)
            return
        case "sync":
            print(f"\n[Quake VCS] Syncing repository {repo_root.name} from remote...")
            try:
                server.sync_feedback()
            except Exception:
                pass
            res = engine.sync_repo(push=True)
            print(f"Status : {res.get('status')}")
            print(f"Message: {res.get('message')}\n")
            return
        case "commit":
            commit_msg = getattr(args, "commit_message", "") or ""
            pos_args = getattr(args, "args", []) or []
            flag_files = getattr(args, "flag_files", None)
            all_files = getattr(args, "all_files", False)
            amend = getattr(args, "amend", False)

            if not commit_msg:
                if amend and pos_args and any((repo_root / p).exists() or Path(p).exists() for p in pos_args):
                    file_targets = flag_files or pos_args
                elif pos_args:
                    commit_msg = pos_args[0]
                    file_targets = flag_files or (pos_args[1:] if len(pos_args) > 1 else None)
                else:
                    file_targets = flag_files
            else:
                file_targets = flag_files or (pos_args if pos_args else None)

            handle_cli_commit(
                engine=engine,
                message=commit_msg,
                files=file_targets,
                all_files=all_files,
                amend=amend,
            )
            return
        case "add-bug":
            title = getattr(args, "bug_title", "") or getattr(args, "title", "")
            if not title:
                print("Error: Bug title is required.", file=sys.stderr)
                sys.exit(1)
            bug_id = server.bug_server.database.generate_bug_id()
            bug = BugReportModel(
                id=bug_id,
                title=title,
                status=BugStatus.OPEN,
                severity=BugSeverity(args.severity),
                category=BugCategory(args.category),
                component=args.component,
                description=args.description,
            )
            server.bug_server.database.add_or_update(bug)
            server.bug_server.save_and_sync(dirty_bug_ids=[bug.id])
            print(f"Registered bug [{bug.id}]: {bug.title} ({bug.severity.value})")
            return
        case "resolve-bug":
            bug_id = getattr(args, "bug_id", "") or getattr(args, "id", "")
            if not bug_id:
                print("Error: Bug ID is required.", file=sys.stderr)
                sys.exit(1)
            bug = server.bug_server.database.get_bug(bug_id)
            if not bug:
                print(f"Bug '{bug_id}' not found in database.", file=sys.stderr)
                sys.exit(1)
            bug.status = BugStatus.RESOLVED
            bug.resolved_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
            if getattr(args, "notes", ""):
                bug.resolution_notes = args.notes
            server.bug_server.save_and_sync(dirty_bug_ids=[bug.id])
            print(f"Resolved bug [{bug.id}]: {bug.title}")
            return
        case "accept-bug":
            bug_id = getattr(args, "bug_id", "") or getattr(args, "id", "")
            if not bug_id:
                print("Error: Bug ID is required.", file=sys.stderr)
                sys.exit(1)
            bug = server.bug_server.database.get_bug(bug_id)
            if not bug:
                print(f"Bug '{bug_id}' not found in database.", file=sys.stderr)
                sys.exit(1)
            bug.status = BugStatus.CLOSED
            now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
            bug.accepted_at = now_str
            notes = getattr(args, "notes", "").strip()
            if notes:
                if bug.resolution_notes:
                    bug.resolution_notes += f"\n\n**Acceptance Note**: {notes}"
                else:
                    bug.resolution_notes = f"**Acceptance Note**: {notes}"
            bug.updated_at = now_str
            server.bug_server.save_and_sync(dirty_bug_ids=[bug.id])
            print(f"Accepted and closed bug [{bug.id}]: {bug.title}")
            return
        case "reject-bug":
            bug_id = getattr(args, "bug_id", "") or getattr(args, "id", "")
            if not bug_id:
                print("Error: Bug ID is required.", file=sys.stderr)
                sys.exit(1)
            bug = server.bug_server.database.get_bug(bug_id)
            if not bug:
                print(f"Bug '{bug_id}' not found in database.", file=sys.stderr)
                sys.exit(1)
            notes = getattr(args, "notes", "").strip()
            if not notes:
                print("Error: Rejection notes are required (--notes).", file=sys.stderr)
                sys.exit(1)
            bug.status = BugStatus.OPEN
            bug.resolved_at = None
            now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
            bug.rejected_at = now_str
            bug.rejection_notes = notes
            bug.updated_at = now_str
            server.bug_server.save_and_sync(dirty_bug_ids=[bug.id])
            print(f"Rejected bug [{bug.id}], returned to OPEN: {bug.title}")
            return
        case "attach-commit":
            bug_id = getattr(args, "bug_id", "") or getattr(args, "id", "")
            cid = getattr(args, "commit", "") or getattr(args, "commit_id", "")
            if not bug_id:
                print("Error: Bug ID is required.", file=sys.stderr)
                sys.exit(1)
            if not cid:
                print("Error: Commit hash is required.", file=sys.stderr)
                sys.exit(1)
            bug = server.bug_server.database.get_bug(bug_id)
            if not bug:
                print(f"Bug '{bug_id}' not found in database.", file=sys.stderr)
                sys.exit(1)
            if cid not in bug.commit_ids:
                bug.commit_ids.append(cid)
            bug.updated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
            server.bug_server.save_and_sync(dirty_bug_ids=[bug.id])
            print(f"Attached commit {cid} to [{bug.id}]. Total attached: {len(bug.commit_ids)}")
            return
        case "add-task":
            bug_id = getattr(args, "bug_id", "") or getattr(args, "id", "")
            if not bug_id:
                print("Error: Bug ID is required.", file=sys.stderr)
                sys.exit(1)
            title = getattr(args, "title", "").strip()
            if not title:
                print("Error: Task title is required (--title).", file=sys.stderr)
                sys.exit(1)
            bug = server.bug_server.database.get_bug(bug_id)
            if not bug:
                print(f"Bug '{bug_id}' not found in database.", file=sys.stderr)
                sys.exit(1)
            cmd = getattr(args, "command", "").strip()
            task = ReviewTaskModel(title=title, command=cmd)
            bug.review_tasks.append(task)
            bug.updated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
            server.bug_server.save_and_sync(dirty_bug_ids=[bug.id])
            print(f"Added review task [{task.id}] to [{bug.id}]: {task.title}")
            return
        case "resolve-task":
            bug_id = getattr(args, "bug_id", "") or getattr(args, "id", "")
            tid = getattr(args, "task_id", "").strip()
            if not bug_id:
                print("Error: Bug ID is required.", file=sys.stderr)
                sys.exit(1)
            if not tid:
                print("Error: Task ID is required (--task-id).", file=sys.stderr)
                sys.exit(1)
            bug = server.bug_server.database.get_bug(bug_id)
            if not bug:
                print(f"Bug '{bug_id}' not found in database.", file=sys.stderr)
                sys.exit(1)
            target_task = None
            for t in bug.review_tasks:
                if t.id == tid:
                    target_task = t
                    break
            if not target_task:
                print(f"Task '{tid}' not found on bug [{bug.id}].", file=sys.stderr)
                sys.exit(1)
            target_status = getattr(args, "status", None)
            if target_status:
                target_task.status = ReviewTaskStatus(target_status)
            elif getattr(args, "failed", False):
                target_task.status = ReviewTaskStatus.FAILED
            else:
                target_task.status = ReviewTaskStatus.COMPLETED
            notes = getattr(args, "notes", "")
            if notes:
                target_task.notes = notes
            bug.updated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
            server.bug_server.save_and_sync(dirty_bug_ids=[bug.id])
            print(f"Updated task [{target_task.id}] on [{bug.id}] -> {target_task.status}")
            return
        case "migrate-resolved-bugs":
            dry_run = getattr(args, "dry_run", False)
            migrate_all = getattr(args, "all", False)
            before_str = getattr(args, "before", None)
            exclude_raw = getattr(args, "exclude", "")
            exclude_ids = {x.strip().upper() for x in exclude_raw.split(",") if x.strip()}

            candidates = []
            for b in server.bug_server.database.bugs:
                if b.status == BugStatus.RESOLVED and not b.accepted_at:
                    if b.id.upper() in exclude_ids:
                        continue
                    if not migrate_all and before_str:
                        check_ts = b.resolved_at or b.updated_at or b.created_at
                        if check_ts and check_ts > before_str:
                            continue
                    candidates.append(b)

            if dry_run:
                print(f"\n[DRY-RUN] Found {len(candidates)} legacy resolved bug(s) to migrate to CLOSED:")
                for b in candidates:
                    print(f"  - [{b.id}] {b.title} (resolved: {b.resolved_at or b.created_at})")
                print()
                return

            now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
            migrated_count = 0
            for b in candidates:
                b.status = BugStatus.CLOSED
                b.accepted_at = b.resolved_at or b.updated_at or b.created_at or now_str
                b.updated_at = now_str
                migrated_count += 1

            if migrated_count > 0:
                server.bug_server.save_and_sync(dirty_bug_ids=[b.id for b in candidates])

            print(f"\nSuccessfully migrated {migrated_count} legacy resolved bug(s) to CLOSED status.\n")
            return
        case "add-comment":
            body = getattr(args, "comment_body", "") or getattr(args, "body", "")
            if not body:
                print("Error: Comment body is required.", file=sys.stderr)
                sys.exit(1)
            cid = uuid.uuid4().hex[:12]
            commit = getattr(args, "commit", "working") or "working"
            snippet = extract_line_snippet(
                file_path=args.comment_file,
                start_line=args.comment_line,
                end_line=args.comment_line,
                commit=commit,
                repo_root=repo_root,
            )
            comment = CommentModel(
                id=cid,
                file_path=args.comment_file,
                start_line=args.comment_line,
                end_line=args.comment_line,
                severity=ReviewSeverity(
                    args.severity if args.severity in [s.value for s in ReviewSeverity] else "MUST_FIX"
                ),
                body=body,
                author="Reviewer",
                code_snippet=snippet,
                created_at=datetime.now(timezone.utc).isoformat(),
                commit=commit,
            )
            server.review_server.session.comments.append(comment)
            server.review_server.session.auto_update_status_on_comment()
            server.review_server.save_and_sync()
            print(
                f"Added comment [{comment.id}] on {comment.file_path}:{comment.start_line} [{comment.severity.value}]"
            )
            return
        case "resolve-comment":
            comment_id = getattr(args, "comment_id", "") or getattr(args, "id", "")
            if not comment_id:
                print("Error: Comment ID is required.", file=sys.stderr)
                sys.exit(1)
            notes = getattr(args, "notes", "") or None
            target_c = server.review_server.update_comment_status(comment_id, CommentStatus.RESOLVED, notes=notes)
            if not target_c:
                print(f"Comment '{comment_id}' not found.", file=sys.stderr)
                sys.exit(1)
            print(f"Resolved comment [{target_c.id}] on {target_c.file_path}:{target_c.start_line}")
            return
        case "close-comment" | "accept-comment":
            comment_id = getattr(args, "comment_id", "") or getattr(args, "id", "")
            if not comment_id:
                print("Error: Comment ID is required.", file=sys.stderr)
                sys.exit(1)
            notes = getattr(args, "notes", "") or None
            target_c = server.review_server.update_comment_status(comment_id, CommentStatus.CLOSED, notes=notes)
            if not target_c:
                print(f"Comment '{comment_id}' not found.", file=sys.stderr)
                sys.exit(1)
            print(f"Closed comment [{target_c.id}] on {target_c.file_path}:{target_c.start_line}")
            return
        case "reopen-comment":
            comment_id = getattr(args, "comment_id", "") or getattr(args, "id", "")
            if not comment_id:
                print("Error: Comment ID is required.", file=sys.stderr)
                sys.exit(1)
            notes = getattr(args, "notes", "") or None
            target_c = server.review_server.update_comment_status(comment_id, CommentStatus.OPEN, notes=notes)
            if not target_c:
                print(f"Comment '{comment_id}' not found.", file=sys.stderr)
                sys.exit(1)
            print(f"Reopened comment [{target_c.id}] on {target_c.file_path}:{target_c.start_line}")
            return
        case "reject-comment" | "dismiss-comment":
            comment_id = getattr(args, "comment_id", "") or getattr(args, "id", "")
            if not comment_id:
                print("Error: Comment ID is required.", file=sys.stderr)
                sys.exit(1)
            notes = getattr(args, "notes", "") or "Rejected by user"
            target_c = server.review_server.update_comment_status(comment_id, CommentStatus.REJECTED, notes=notes)
            if not target_c:
                print(f"Comment '{comment_id}' not found.", file=sys.stderr)
                sys.exit(1)
            print(f"Rejected comment [{target_c.id}] on {target_c.file_path}:{target_c.start_line}")
            return
        case "bot-review":
            rev = getattr(args, "rev", "working") or "working"
            bot_file = getattr(args, "bot_file", "") or None
            res = server.review_server.run_bot_review(commit=rev, file_path=bot_file)
            print(
                f"[{res['bot_name']}] Reviewed {rev}: {res['added_count']} finding(s), "
                f"{res['open_must_fix_count']} open MUST_FIX."
            )
            if res["open_must_fix_count"] > 0:
                sys.exit(1)
            return
        case "apply-patch":
            comment_id = getattr(args, "comment_id", "") or getattr(args, "id", "")
            if not comment_id:
                print("Error: Comment ID is required.", file=sys.stderr)
                sys.exit(1)
            res = server.review_server.apply_comment_patches(
                comment_ids=[comment_id],
                amend=bool(getattr(args, "amend", False)),
            )
            print(f"Applied patch for {res['applied_ids']} -> {', '.join(res['touched_files'])}")
            return
        case "suppress-comment":
            comment_id = getattr(args, "comment_id", "") or getattr(args, "id", "")
            if not comment_id:
                print("Error: Comment ID is required.", file=sys.stderr)
                sys.exit(1)
            scope_map = {"line": SuppressScope.LINE, "file": SuppressScope.FILE, "doc": SuppressScope.DOC_RULE}
            scope = scope_map[getattr(args, "scope", "line")]
            res = server.review_server.suppress_comment(
                comment_id=comment_id,
                scope=scope,
                reason=getattr(args, "notes", ""),
            )
            print(res["note"])
            return
        case "merge-check":
            revs = list(getattr(args, "revs", []) or [])
            res = server.review_server.check_merge_readiness(revisions=revs or None)
            if res["merge_ready"]:
                print("✅ Merge check PASSED: 0 open MUST_FIX findings.")
                return
            print(f"❌ Merge check FAILED: {res['blocking_count']} open MUST_FIX finding(s).", file=sys.stderr)
            sys.exit(1)
        case "set-verdict":
            server.review_server.session.verdict = ReviewStatus(args.verdict)
            server.review_server.save_and_sync()
            print(f"Updated review verdict to: {server.review_server.session.verdict.value}")
            return
        case _:
            pass

    # Direct CLI smartlog (when no specific db_file target is requested)
    if getattr(args, "list", False) and not args.db_file:
        print_cli_smartlog(engine)
        return

    if getattr(args, "list", False) and args.db_file:
        if server.review_server.session.comments or is_review_cmd:
            print_cli_reviews(
                server,
                open_only=getattr(args, "open", False),
                include_closed=getattr(args, "closed", False),
                all_users=all_users,
                filter_user=filter_user,
                engine=engine,
            )
            return
        if server.bug_server.database.bugs or is_bug_cmd:
            print_cli_bugs(
                server,
                open_only=getattr(args, "open", False),
                all_users=all_users,
                filter_user=filter_user,
                engine=engine,
            )
            return
        print_cli_reviews(
            server,
            open_only=getattr(args, "open", False),
            include_closed=getattr(args, "closed", False),
            all_users=all_users,
            filter_user=filter_user,
            engine=engine,
        )
        return

    # Direct CLI git sync
    if getattr(args, "sync", False):
        print(f"\n[Quake VCS] Syncing repository {repo_root.name} from remote...")
        try:
            server.sync_feedback()
        except Exception:
            pass
        res = engine.sync_repo(push=True)
        print(f"Status : {res.get('status')}")
        print(f"Message: {res.get('message')}\n")
        return

    # Direct CLI git commit
    if getattr(args, "commit", None) is not None:
        handle_cli_commit(
            engine=engine,
            message=args.commit,
        )
        return

    # Handle Bug Tracker CLI
    if getattr(args, "add_bug", None):
        bug_id = server.bug_server.database.generate_bug_id()
        bug = BugReportModel(
            id=bug_id,
            title=args.add_bug,
            status=BugStatus.OPEN,
            severity=BugSeverity(args.severity),
            category=BugCategory(args.category),
            component=args.component,
            description=args.description,
        )
        server.bug_server.database.add_or_update(bug)
        server.bug_server.save_and_sync()
        print(f"Registered bug [{bug.id}]: {bug.title} ({bug.severity.value})")
        return

    if getattr(args, "resolve_bug", None):
        bug = server.bug_server.database.get_bug(args.resolve_bug)
        if not bug:
            print(f"Bug '{args.resolve_bug}' not found in database.", file=sys.stderr)
            sys.exit(1)
        bug.status = BugStatus.RESOLVED
        bug.resolved_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        if args.notes:
            bug.resolution_notes = args.notes
        server.bug_server.save_and_sync()
        print(f"Resolved bug [{bug.id}]: {bug.title}")
        return

    if (
        getattr(args, "bugs", False)
        or getattr(args, "planned", False)
        or (getattr(args, "list", False) and args.db_file and "bug" in str(args.db_file))
    ):
        print_cli_bugs(
            server,
            open_only=getattr(args, "open", False),
            planned_only=getattr(args, "planned", False),
            all_users=all_users,
            filter_user=filter_user,
            engine=engine,
        )
        return

    # Handle Code Review CLI
    if getattr(args, "add_comment", None):
        if not args.comment_file:
            print("Error: --file is required when adding a comment.", file=sys.stderr)
            sys.exit(1)
        cid = uuid.uuid4().hex[:12]
        commit = args.commits[0] if getattr(args, "commits", None) else "working"
        snippet = extract_line_snippet(
            file_path=args.comment_file,
            start_line=args.comment_line,
            end_line=args.comment_line,
            commit=commit,
            repo_root=repo_root,
        )
        comment = CommentModel(
            id=cid,
            file_path=args.comment_file,
            start_line=args.comment_line,
            end_line=args.comment_line,
            severity=ReviewSeverity(
                args.severity if args.severity in [s.value for s in ReviewSeverity] else "MUST_FIX"
            ),
            body=args.add_comment,
            author="Reviewer",
            code_snippet=snippet,
            created_at=datetime.now(timezone.utc).isoformat(),
            commit=commit,
        )
        server.review_server.session.comments.append(comment)
        server.review_server.session.auto_update_status_on_comment()
        server.review_server.save_and_sync()
        print(f"Added comment [{comment.id}] on {comment.file_path}:{comment.start_line} [{comment.severity.value}]")
        return

    if getattr(args, "resolve_comment", None):
        notes = getattr(args, "notes", "") or None
        target_c = server.review_server.update_comment_status(args.resolve_comment, CommentStatus.RESOLVED, notes=notes)
        if not target_c:
            print(f"Comment '{args.resolve_comment}' not found.", file=sys.stderr)
            sys.exit(1)
        print(f"Resolved comment [{target_c.id}] on {target_c.file_path}:{target_c.start_line}")
        return

    if getattr(args, "close_comment", None):
        notes = getattr(args, "notes", "") or None
        target_c = server.review_server.update_comment_status(args.close_comment, CommentStatus.CLOSED, notes=notes)
        if not target_c:
            print(f"Comment '{args.close_comment}' not found.", file=sys.stderr)
            sys.exit(1)
        print(f"Closed comment [{target_c.id}] on {target_c.file_path}:{target_c.start_line}")
        return

    if getattr(args, "reopen_comment", None):
        notes = getattr(args, "notes", "") or None
        target_c = server.review_server.update_comment_status(args.reopen_comment, CommentStatus.OPEN, notes=notes)
        if not target_c:
            print(f"Comment '{args.reopen_comment}' not found.", file=sys.stderr)
            sys.exit(1)
        print(f"Reopened comment [{target_c.id}] on {target_c.file_path}:{target_c.start_line}")
        return

    if getattr(args, "verdict", None):
        server.review_server.session.verdict = ReviewStatus(args.verdict)
        server.review_server.save_and_sync()
        print(f"Updated review verdict to: {server.review_server.session.verdict.value}")
        return

    if getattr(args, "reviews", False) or (
        getattr(args, "list", False) and args.db_file and "review" in str(args.db_file)
    ):
        print_cli_reviews(
            server,
            open_only=getattr(args, "open", False),
            include_closed=getattr(args, "closed", False),
            all_users=all_users,
            filter_user=filter_user,
            engine=engine,
        )
        return

    # Interactive Server Mode
    url = server.get_url()

    # Detach from terminal unless --no-detach / --foreground is requested
    if not getattr(args, "no_detach", False):
        log_dir = repo_root / "build" if (repo_root / "build").exists() else repo_root / "target"
        log_dir.mkdir(parents=True, exist_ok=True)
        log_path = log_dir / "dashboard.log"
        log_file = open(log_path, "a", encoding="utf-8")

        child_args = (
            [sys.executable, str(Path(sys.argv[0]).resolve())]
            + [a for a in sys.argv[1:] if a not in ("--no-detach", "--foreground")]
            + ["--no-detach"]
        )

        popen_kwargs = {
            "stdout": log_file,
            "stderr": log_file,
            "stdin": subprocess.DEVNULL,
        }
        if os.name == "posix":
            popen_kwargs["start_new_session"] = True
        elif sys.platform in ("win32", "win64"):
            detached_flag = getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
            new_grp_flag = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
            popen_kwargs["creationflags"] = detached_flag | new_grp_flag

        server.server_close()
        proc = subprocess.Popen(child_args, **popen_kwargs)

        deadline = time.time() + 3.0
        while time.time() < deadline:
            if proc.poll() is not None:
                print("Error: Dashboard workstation failed to start.", file=sys.stderr)
                sys.exit(1)
            if lock_file.exists():
                try:
                    data = json.loads(lock_file.read_text(encoding="utf-8"))
                    if data.get("pid") == proc.pid:
                        break
                except (json.JSONDecodeError, OSError):
                    pass
            time.sleep(0.05)

        logger = Logger(enabled=True)
        logger.print(f"Dashboard workstation running at {url} (PID {proc.pid}).", symbol="➜")
        logger.print("Detached from terminal.", symbol="➜")
        sys.exit(0)

    # Foreground / non-detached server process
    lock_file.parent.mkdir(parents=True, exist_ok=True)
    lock_file.write_text(
        json.dumps(
            {
                "pid": os.getpid(),
                "url": url,
                "no_browser": getattr(args, "no_browser", False),
            }
        ),
        encoding="utf-8",
    )
    print(f"➜ Dashboard workstation running at {url} (PID {os.getpid()}).")

    if not args.no_browser:

        def _on_app_close() -> None:
            """Shut down server when application window is closed."""

            def _shutdown() -> None:
                try:
                    server.shutdown()
                except Exception:
                    pass
                if lock_file.exists():
                    try:
                        lock_file.unlink()
                    except OSError:
                        pass
                os._exit(0)

            threading.Thread(target=_shutdown, daemon=True).start()

        browser_target = getattr(args, "browser", "webview")
        if browser_target == "webview":
            launch_browser(url, on_close=_on_app_close)
        else:
            launch_browser(url, browser=browser_target, on_close=_on_app_close)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        try:
            lock_file.unlink(missing_ok=True)
        except OSError:
            pass
        server.server_close()


if __name__ == "__main__":
    main()
