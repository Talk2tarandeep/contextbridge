"""``cb demo`` (PLAN §19 Phase 18, §16.3's `cb demo | Seeds SentinelPay | P`).

Seeds a fresh database with the SentinelPay story: four conversation transcripts
(``demo/session*.md``, PLAN §26's demo narrative) run through the *real* import pipeline - the
same ``start_import`` -> ``run_import_job`` -> ``get_proposal`` -> ``apply_proposal`` sequence
``cb save`` uses, not a hand-built fixture - plus a throwaway Git repository so the dashboard has a
real ``DONE_TASK_UNCOMMITTED`` warning to show, and a stored handoff so "real token reduction" is a
real, measured number rather than a placeholder.

The Git repo is built fresh under the system temp directory on every run (never under
``~/.contextbridge`` - ``GitRunner`` refuses that on purpose, PLAN §11.1) since a demo re-seed
should not depend on leftover state from a previous run.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import mkdtemp

import typer

from contextbridge_cli.binding import open_bridge, owner_actor
from contextbridge_cli.errors import handle_errors
from contextbridge_cli.rendering import console, err_console
from contextbridge_core.port import ContextBridgePort
from contextbridge_core.schema.auth import Actor
from contextbridge_core.schema.handoff import HandoffCreateRequest
from contextbridge_core.schema.imports import (
    ApplyProposalRequest,
    ConflictChoice,
    ImportCreateRequest,
)
from contextbridge_core.schema.primitives import AgentKind
from contextbridge_core.schema.project import ProjectCreateRequest
from contextbridge_core.schema.sessions import SessionCreateRequest, SessionUpdateRequest

app = typer.Typer(help="Seed the local database with the SentinelPay demo story.")

DEMO_DIR = Path(__file__).resolve().parents[3] / "demo"
PROJECT_SLUG = "sentinelpay"
PROJECT_NAME = "SentinelPay"


@dataclass(frozen=True)
class _Session:
    filename: str
    agent: AgentKind
    label: str
    ended_at: datetime


def _sessions(now: datetime) -> list[_Session]:
    return [
        _Session(
            "session1_claude_architecture.md", "claude", "Architecture",
            now - timedelta(days=3, hours=2),
        ),
        _Session(
            "session2_claude_backend.md", "claude", "Backend implementation",
            now - timedelta(days=2, hours=20),
        ),
        _Session(
            "session3_claude_websocket_failure.md", "claude",
            "WebSocket alerts (polling failed)", now - timedelta(days=1, hours=5),
        ),
        _Session(
            "session4_chatgpt_continuation.md", "chatgpt",
            "WebSocket client and reconnect", now - timedelta(hours=6),
        ),
    ]  # fmt: skip


def _git(*args: str, cwd: Path) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


_REPO_FILES = {
    "README.md": "# SentinelPay\n\nAI-powered fraud detection platform for card transactions.\n",
    "backend/main.py": "# FastAPI app and routes for /score and alerts.\n",
    "backend/scoring.py": "# scikit-learn model that scores each transaction.\n",
    "backend/auth.py": "# JWT issuing and verification.\n",
    "backend/websocket.py": "# WebSocket alert stream fed by Redis pub/sub.\n",
    "frontend/src/components/Alerts.jsx": "// Alert list UI.\n",
    "frontend/src/hooks/useAlerts.ts": "// Client-side alert subscription and reconnect logic.\n",
}


def _build_demo_repo() -> Path:
    """A real, throwaway Git repo with one uncommitted file (``backend/auth.py``) - the same shape
    ``tests/api/test_git.py`` builds its fixtures with, so ``DONE_TASK_UNCOMMITTED`` fires once
    "Implement JWT authentication" is marked done against it."""
    repo = Path(mkdtemp(prefix="contextbridge-demo-repo-"))
    for relative, content in _REPO_FILES.items():
        path = repo / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    _git("init", "-q", "-b", "main", cwd=repo)
    _git("config", "user.email", "demo@contextbridge.local", cwd=repo)
    _git("config", "user.name", "ContextBridge Demo", cwd=repo)
    _git("add", ".", cwd=repo)
    _git("commit", "-q", "-m", "Initial SentinelPay scaffold", cwd=repo)
    (repo / "backend/auth.py").write_text(
        "# JWT issuing and verification.\n# TODO: rotate the signing key.\n", encoding="utf-8"
    )
    return repo


def _run_session(bridge: ContextBridgePort, actor: Actor, project_id: str, item: _Session) -> int:
    """Imports one transcript through the real pipeline and applies every AUTO/REVIEW change,
    accepting the incoming value for any CONFLICT (a demo seed has no one to ask). Returns the new
    head version, or the current one if nothing was applied."""
    raw_text = (DEMO_DIR / item.filename).read_text(encoding="utf-8")
    session = bridge.create_session(
        actor, project_id,
        SessionCreateRequest(agent=item.agent, label=item.label, started_at=item.ended_at),
    )  # fmt: skip
    bridge.update_session(
        actor, project_id, session.id, SessionUpdateRequest(ended_at=item.ended_at)
    )

    result = bridge.start_import(
        actor, project_id,
        ImportCreateRequest(
            # No conversation_ended_at: every session here is actually applied in real time, one
            # right after another, so a *fictional* past date would predate the status_changed_at
            # the previous session just stamped with the real clock - tripping the staleness rule
            # (PLAN §9.5) and silently SKIPping every status transition. `item.ended_at` still
            # drives the session's own started_at/ended_at, for a realistic-looking timeline.
            raw_text=raw_text, source_kind="file", filename=item.filename,
            session_id=session.id,
        ),
    )  # fmt: skip
    bridge.run_import_job(result.import_id, result.job_id, raw_text)
    imp = bridge.get_import(actor, project_id, result.import_id)

    if imp.status == "failed":
        raise RuntimeError(f"Import of {item.filename} failed: {imp.error_message}")
    if imp.proposal_id is None:
        return bridge.get_context(actor, project_id).meta.version

    proposal = bridge.get_proposal(actor, project_id, imp.proposal_id)
    selected = [change.id for change in proposal.changes if change.cls in ("AUTO", "REVIEW")]
    conflict_choices = {
        change.id: ConflictChoice(choice="accept_incoming")
        for change in proposal.changes
        if change.cls == "CONFLICT"
    }
    if not selected and not conflict_choices:
        return bridge.get_context(actor, project_id).meta.version

    apply_result = bridge.apply_proposal(
        actor, project_id, imp.proposal_id,
        ApplyProposalRequest(selected_change_ids=selected, conflict_choices=conflict_choices),
    )  # fmt: skip
    return apply_result.version


@app.command()
@handle_errors
def demo(
    slug: str = typer.Option(PROJECT_SLUG, help="Slug for the seeded project"),
) -> None:
    """Seed a fresh database with the SentinelPay story: four real imports, a Git repo with an
    uncommitted change, and a stored handoff."""
    if not DEMO_DIR.is_dir():
        err_console.print(f"[bold red]Error:[/bold red] demo transcripts not found at {DEMO_DIR}.")
        raise typer.Exit(code=1)

    now = datetime.now(UTC)
    console.print("Building a throwaway Git repository...")
    repo = _build_demo_repo()

    with open_bridge() as bridge:
        actor = owner_actor(bridge)
        project = bridge.create_project(
            actor,
            ProjectCreateRequest(
                name=PROJECT_NAME, slug=slug, repo_path=str(repo),
                goal="Detect fraudulent card transactions in real time.",
            ),
        )  # fmt: skip
        console.print(f"[green]Created project '{project.name}' ({project.slug}).[/green]")

        version = project.head_number
        for item in _sessions(now):
            console.print(f"Importing {item.filename} ({item.agent}: {item.label})...")
            version = _run_session(bridge, actor, project.id, item)
            console.print(f"  -> version {version}")

        console.print("Syncing Git state...")
        git_state = bridge.sync_git(actor, project.id)
        finding_count = len(git_state.findings)
        console.print(f"  -> {finding_count} finding(s), {git_state.ahead} commit(s) ahead")

        console.print("Creating a handoff for the next session (target: chatgpt)...")
        # A real budget, not the unbudgeted "everything active" render: PLAN §19 Phase 18
        # acceptance (1) wants the dashboard to show a *real* token reduction, which only exists
        # once §12.4's budget packer actually has to leave something out.
        handoff = bridge.create_handoff(
            actor, project.id,
            HandoffCreateRequest(target="chatgpt", budget_tokens=700, override_warnings=True),
        )  # fmt: skip
        console.print(
            f"  -> handoff {handoff.id}: {handoff.output_token_estimate.value} tokens "
            f"(full context: {handoff.full_context_token_estimate.value})"
        )

    console.print(
        f"\n[bold green]Seeded '{PROJECT_NAME}' at version {version}.[/bold green] "
        "Run 'make serve' and open the dashboard to explore it."
    )
