"""Build the SentinelPay fixture files from validated models.

    python tests/fixtures/build_fixtures.py

The JSON files it writes (tests/fixtures/contexts/*.json) are committed. Tests read the JSON,
not this script, so the fixtures double as hand-readable examples of the schema. IDs are
deterministic so diffs of the fixtures stay readable.

Story (PLAN §26 demo): Claude designs the architecture (v1) and builds the backend (v2); the
polling approach for live alerts fails and is replaced by WebSockets (v3); ChatGPT continues the
WebSocket client work (v4).
"""

import json
import math
from datetime import UTC, datetime
from pathlib import Path

from contextbridge_core.schema import (
    Architecture,
    ArchitectureComponent,
    Bug,
    Constraint,
    ContextContent,
    ContextPackage,
    ContextSnapshot,
    Decision,
    Environment,
    ExtractionResult,
    FailedAttempt,
    ImportantFile,
    NextAction,
    Preference,
    ProjectFields,
    Provenance,
    Requirement,
    StateNote,
    Task,
    TechStackItem,
    TextField,
    TokenEstimate,
    VersionMeta,
)
from contextbridge_core.schema.canonical import canonical_json, content_hash, sha256_hex
from contextbridge_core.schema.live import (
    CommitSummary,
    GitCounts,
    GitFileState,
    GitFinding,
    GitStateSummary,
    QualityDimension,
    QualityReport,
    SessionSummary,
)
from contextbridge_core.schema.package import HandoffInfo, PackageIntegrity, PackageLive

OUT = Path(__file__).parent / "contexts"


def fid(prefix: str, n: int) -> str:
    """Deterministic, schema-valid ID (prefix + 26 Crockford base32 characters)."""
    return f"{prefix}_01JA{n:022d}"


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 9, day, hour, minute, tzinfo=UTC)


SESSION = {1: fid("ses", 1), 2: fid("ses", 2), 3: fid("ses", 3), 4: fid("ses", 4)}
AGENT = {1: "claude", 2: "claude", 3: "claude", 4: "chatgpt"}
WHEN = {1: at(1, 9, 30), 2: at(1, 11, 10), 3: at(2, 10, 0), 4: at(3, 14, 0)}


def prov(created: int, updated: int | None = None, evidence: str | None = None) -> Provenance:
    last = updated or created
    return Provenance(
        created_in_version=created,
        updated_in_version=last,
        source_kind="import",
        session_id=SESSION[created],
        agent=AGENT[created],  # type: ignore[arg-type]
        evidence=evidence,
        created_at=WHEN[created],
        updated_at=WHEN[last],
    )


def build_content() -> ContextContent:
    t_arch, t_score, t_auth, t_ws, t_ack, t_load = (fid("task", n) for n in range(1, 7))
    d_db, d_poll, d_ws, d_queue, d_auth = (fid("dec", n) for n in range(1, 6))

    return ContextContent(
        project=ProjectFields(
            description=TextField(
                text="AI-powered fraud detection platform for card transactions.",
                provenance=prov(1),
            ),
            goal=TextField(
                text="Detect fraudulent card transactions in real time and alert analysts "
                "within 2 seconds of scoring.",
                provenance=prov(1),
            ),
        ),
        architecture=Architecture(
            summary="React SPA → FastAPI → PostgreSQL. Scored transactions that look fraudulent "
            "create alerts; Redis pub/sub fans alert events out to a WebSocket endpoint.",
            components=[
                ArchitectureComponent(
                    id=fid("cmp", 1),
                    name="api",
                    description="FastAPI application: /score and alert endpoints.",
                    files=["backend/main.py"],
                ),
                ArchitectureComponent(
                    id=fid("cmp", 2),
                    name="scorer",
                    description="scikit-learn model that scores each transaction.",
                    files=["backend/scoring.py"],
                ),
                ArchitectureComponent(
                    id=fid("cmp", 3),
                    name="alert-stream",
                    description="WebSocket endpoint fed by Redis pub/sub.",
                    files=["backend/websocket.py"],
                ),
                ArchitectureComponent(
                    id=fid("cmp", 4),
                    name="dashboard",
                    description="Analyst dashboard that lists live alerts.",
                    files=["frontend/src/components/Alerts.jsx", "frontend/src/hooks/useAlerts.ts"],
                ),
            ],
            provenance=prov(1, 3),
        ),
        environment=Environment(
            runtimes={"python": "3.12", "node": "20"},
            services=["redis", "postgres"],
            env_var_names=["REDIS_URL", "DATABASE_URL", "MODEL_PATH", "JWT_SECRET"],
            notes=["Run the API with uvicorn on port 8000."],
            provenance=prov(2, 3),
        ),
        tech_stack=[
            TechStackItem(
                id=fid("tech", 1),
                priority="medium",
                provenance=prov(1),
                name="React",
                category="framework",
                version="18",
            ),
            TechStackItem(
                id=fid("tech", 2),
                priority="medium",
                provenance=prov(1),
                name="FastAPI",
                category="framework",
            ),
            TechStackItem(
                id=fid("tech", 3),
                priority="medium",
                provenance=prov(1),
                name="PostgreSQL",
                category="database",
                version="16",
            ),
            TechStackItem(
                id=fid("tech", 4),
                priority="medium",
                provenance=prov(1),
                name="Python",
                category="language",
                version="3.12",
            ),
            TechStackItem(
                id=fid("tech", 5),
                priority="medium",
                provenance=prov(1),
                name="scikit-learn",
                category="library",
            ),
            TechStackItem(
                id=fid("tech", 6),
                priority="medium",
                provenance=prov(3),
                name="Redis",
                category="service",
                version="7",
            ),
        ],
        requirements=[
            Requirement(
                id=fid("req", 1),
                priority="high",
                provenance=prov(1),
                text="Score each transaction within 200 ms (p95).",
                category="non_functional",
                status="active",
            ),
            Requirement(
                id=fid("req", 2),
                priority="high",
                provenance=prov(1),
                text="Push fraud alerts to the analyst dashboard within 2 seconds of scoring.",
                category="non_functional",
                status="active",
            ),
            Requirement(
                id=fid("req", 3),
                priority="high",
                provenance=prov(1),
                text="Analysts can mark an alert as confirmed fraud or a false positive.",
                category="functional",
                status="active",
            ),
        ],
        constraints=[
            Constraint(
                id=fid("con", 1),
                priority="critical",
                provenance=prov(1),
                text="Never write card numbers or other personal data to logs.",
                category="security",
                status="active",
            ),
            Constraint(
                id=fid("con", 2),
                priority="high",
                provenance=prov(1),
                text="Run on a single PostgreSQL instance for the MVP.",
                category="technical",
                status="active",
            ),
        ],
        current_state=[
            StateNote(
                id=fid("st", 1),
                priority="high",
                provenance=prov(2),
                text="The /score endpoint works end to end with the trained model.",
                status="active",
            ),
            StateNote(
                id=fid("st", 2),
                priority="high",
                provenance=prov(4),
                text="Alerts are stored in PostgreSQL and published to Redis, but the "
                "dashboard does not receive them yet.",
                status="active",
            ),
        ],
        next_actions=[
            NextAction(
                id=fid("nxt", 1),
                priority="critical",
                provenance=prov(4),
                text="Add heartbeat pings and exponential reconnect backoff to the "
                "WebSocket client.",
                related_task_id=t_ws,
                status="active",
            ),
        ],
        preferences=[
            Preference(
                id=fid("pref", 1),
                priority="low",
                provenance=prov(1),
                text="Prefer small, typed pull requests with tests.",
                status="active",
            ),
        ],
        tasks=[
            Task(
                id=t_arch,
                priority="low",
                provenance=prov(1),
                title="Design the system architecture",
                status="done",
                status_changed_at=at(1, 11, 0),
                completed_at=at(1, 11, 0),
            ),
            Task(
                id=t_score,
                priority="low",
                provenance=prov(1, 2),
                title="Implement the transaction scoring API",
                status="done",
                status_changed_at=at(1, 17, 0),
                completed_at=at(1, 17, 0),
                related_files=["backend/main.py", "backend/scoring.py"],
            ),
            Task(
                id=t_auth,
                priority="low",
                provenance=prov(2),
                title="Implement JWT authentication",
                status="done",
                status_changed_at=at(1, 18, 0),
                completed_at=at(1, 18, 0),
                related_files=["backend/auth.py"],
            ),
            Task(
                id=t_ws,
                priority="critical",
                provenance=prov(2, 4),
                title="Implement WebSocket alerts",
                description="Stream new fraud alerts to the dashboard over a WebSocket.",
                status="active",
                status_changed_at=at(3, 14, 0),
                related_files=["frontend/src/hooks/useAlerts.ts", "backend/websocket.py"],
            ),
            Task(
                id=t_ack,
                priority="medium",
                provenance=prov(2),
                title="Add alert acknowledgement UI",
                status="pending",
                status_changed_at=at(1, 11, 10),
                related_files=["frontend/src/components/Alerts.jsx"],
            ),
            Task(
                id=t_load,
                priority="high",
                provenance=prov(3),
                title="Load-test the scoring endpoint",
                status="blocked",
                blocked_reason="Waiting for an anonymized, production-like transaction dataset.",
                status_changed_at=at(2, 10, 0),
            ),
        ],
        decisions=[
            Decision(
                id=d_db,
                priority="high",
                provenance=prov(1),
                key="database.primary",
                decision="Use PostgreSQL",
                value_norm="postgresql",
                reason="The system processes concurrent card transactions and needs "
                "row-level locking and strong consistency.",
                alternatives=["SQLite", "MongoDB"],
                status="active",
                decided_at=at(1, 10, 0),
            ),
            Decision(
                id=d_poll,
                priority="low",
                provenance=prov(1, 3),
                key="realtime.transport",
                decision="Poll /alerts every 5 seconds",
                value_norm="polling",
                reason="Simplest option for the first prototype.",
                status="superseded",
                decided_at=at(1, 10, 30),
            ),
            Decision(
                id=d_ws,
                priority="high",
                provenance=prov(3),
                key="realtime.transport",
                decision="Use WebSockets for live alerts",
                value_norm="websocket",
                reason="Polling added up to 5 seconds of latency and constant idle traffic.",
                alternatives=["HTTP polling", "Server-sent events"],
                status="active",
                supersedes=d_poll,
                decided_at=at(2, 10, 0),
            ),
            Decision(
                id=d_queue,
                priority="high",
                provenance=prov(3),
                key="queue.broker",
                decision="Use Redis pub/sub to fan out alert events",
                value_norm="redis pub/sub",
                reason="Lets several API workers publish to every connected dashboard.",
                status="active",
                decided_at=at(2, 10, 30),
            ),
            Decision(
                id=d_auth,
                priority="high",
                provenance=prov(2),
                key="auth.method",
                decision="Use JWT access tokens",
                value_norm="jwt",
                status="active",
                decided_at=at(1, 12, 0),
            ),
        ],
        failed_attempts=[
            FailedAttempt(
                id=fid("fail", 1),
                priority="high",
                provenance=prov(
                    3,
                    evidence="Polling every 5 s gave us 4-5 s delays "
                    "and ~700 requests per hour per idle dashboard.",
                ),
                attempt="Poll /alerts every 5 seconds from the dashboard",
                outcome="rejected",
                reason="Added up to 5 seconds of alert latency and hundreds of idle "
                "requests per hour per dashboard.",
                recommendation="Do not repeat; push alerts over the WebSocket stream instead.",
                do_not_repeat=True,
                related_task_id=t_ws,
                related_decision_key="realtime.transport",
                attempted_at=at(2, 9, 0),
            ),
        ],
        bugs=[
            Bug(
                id=fid("bug", 1),
                priority="critical",
                provenance=prov(4),
                title="Frontend reconnect loop after the API restarts",
                description="The alert hook reconnects immediately and indefinitely when the "
                "WebSocket closes.",
                severity="high",
                status="open",
                reproduction="Restart the API while the dashboard is open; the client "
                "reconnects every few milliseconds.",
                related_files=["frontend/src/hooks/useAlerts.ts"],
            ),
        ],
        important_files=[
            ImportantFile(
                id=fid("file", 1),
                priority="medium",
                provenance=prov(2),
                path="backend/main.py",
                purpose="FastAPI app and routes.",
            ),
            ImportantFile(
                id=fid("file", 2),
                priority="medium",
                provenance=prov(2),
                path="backend/auth.py",
                purpose="JWT issuing and verification.",
                related_task_ids=[t_auth],
            ),
            ImportantFile(
                id=fid("file", 3),
                priority="medium",
                provenance=prov(2),
                path="frontend/src/components/Alerts.jsx",
                purpose="Alert list UI.",
                related_task_ids=[t_ack],
            ),
            ImportantFile(
                id=fid("file", 4),
                priority="high",
                provenance=prov(3),
                path="backend/websocket.py",
                purpose="WebSocket alert stream.",
                related_task_ids=[t_ws],
            ),
            ImportantFile(
                id=fid("file", 5),
                priority="high",
                provenance=prov(4),
                path="frontend/src/hooks/useAlerts.ts",
                purpose="Client-side alert subscription and reconnect logic.",
                related_task_ids=[t_ws],
            ),
        ],
    )


def build_meta(content: ContextContent) -> VersionMeta:
    return VersionMeta(
        schema_version="1.0",
        project_id=fid("prj", 1),
        project_name="SentinelPay",
        project_slug="sentinelpay",
        version=4,
        parent_version=3,
        created_at=WHEN[4],
        source_kind="import",
        session_id=SESSION[4],
        agent="chatgpt",
        message="Imported ChatGPT session: WebSocket client work",
        git_head_at_commit="a1b2c3d4e5f60718293a4b5c6d7e8f9012345678",
        content_hash=content_hash(content),
        token_estimate=TokenEstimate(
            value=math.ceil(len(canonical_json(content)) / 4), method="heuristic_v1"
        ),
        context_quality=82,
    )


def build_live() -> PackageLive:
    labels = {
        1: "Architecture",
        2: "Backend implementation",
        3: "WebSocket alerts (polling failed)",
        4: "WebSocket client and reconnect",
    }
    sessions = [
        SessionSummary(
            id=SESSION[n],
            agent=AGENT[n],
            label=labels[n],
            origin="import",  # type: ignore[arg-type]
            started_at=WHEN[n],
            ended_at=WHEN[n].replace(hour=WHEN[n].hour + 1),
            versions=[n],
            items_added=5,
            items_updated=1,
        )
        for n in range(1, 5)
    ]
    git = GitStateSummary(
        snapshot_id=fid("gsn", 1),
        taken_at=at(3, 15, 0),
        origin="server",
        branch="feature/realtime-alerts",
        head_sha="a1b2c3d4e5f60718293a4b5c6d7e8f9012345678",
        head_subject="Wire Redis pub/sub into the WebSocket endpoint",
        ahead=2,
        behind=0,
        counts=GitCounts(unstaged=2),
        changed_files=[
            GitFileState(path="backend/auth.py", index=".", worktree="M"),
            GitFileState(path="frontend/src/hooks/useAlerts.ts", index=".", worktree="M"),
        ],
        recent_commits=[
            CommitSummary(
                sha="a1b2c3d4e5f60718293a4b5c6d7e8f9012345678",
                subject="Wire Redis pub/sub into the WebSocket endpoint",
                author_date=at(3, 13, 40),
            ),
        ],
        findings=[
            GitFinding(
                code="DONE_TASK_UNCOMMITTED",
                severity="warning",
                message="Saved context says Implement JWT authentication is complete, but "
                "the repository has uncommitted changes in backend/auth.py. Verify before "
                "continuing.",
                paths=["backend/auth.py"],
                related_item_ids=[fid("task", 3)],
            ),
        ],
    )
    quality = QualityReport(
        score=80,
        content_score=82,
        dimensions=[
            QualityDimension(name="goal_clarity", weight=15, score=100),
            QualityDimension(name="current_state", weight=15, score=100),
            QualityDimension(name="tasks", weight=15, score=100),
            QualityDimension(name="next_action", weight=15, score=100),
            QualityDimension(
                name="decisions",
                weight=15,
                score=79,
                reasons=["1 of 4 active decisions has no reason (auth.method)"],
            ),
            QualityDimension(name="failure_memory", weight=10, score=100),
            QualityDimension(
                name="git_consistency",
                weight=15,
                score=85,
                reasons=["1 warning: DONE_TASK_UNCOMMITTED"],
            ),
        ],
    )
    return PackageLive(sessions=sessions, git=git, quality=quality)


def build_extraction() -> ExtractionResult:
    """What extracting the ChatGPT session (v4) could return."""

    def ev(quote: str, chunk: int, order: int) -> dict[str, object]:
        return {"quote": quote, "position": {"chunk": chunk, "order": order}}

    return ExtractionResult.model_validate(
        {
            "current_state": [
                {
                    "text": "Alerts are published to Redis but the dashboard does not receive "
                    "them yet.",
                    "evidence": ev("the dashboard still shows nothing", 0, 2),
                }
            ],
            "tasks": [
                {
                    "title": "Implement WebSocket alerts",
                    "status": "active",
                    "related_files": ["frontend/src/hooks/useAlerts.ts"],
                    "evidence": ev("let's keep going on the websocket alerts", 0, 0),
                }
            ],
            "decisions": [
                {
                    "key": "realtime.transport",
                    "subject": "live alert transport",
                    "decision": "Keep using WebSockets",
                    "value": "WebSocket",
                    "change_type": "reaffirm",
                    "evidence": ev("we stay on websockets, polling was already ruled out", 0, 1),
                }
            ],
            "bugs": [
                {
                    "title": "Frontend reconnect loop after the API restarts",
                    "severity": "high",
                    "related_files": ["frontend/src/hooks/useAlerts.ts"],
                    "evidence": ev("it reconnects in a tight loop when I restart uvicorn", 1, 0),
                }
            ],
            "next_actions": [
                {
                    "text": "Add heartbeat pings and exponential reconnect backoff.",
                    "related_task_title": "Implement WebSocket alerts",
                    "evidence": ev("next: heartbeat + backoff", 1, 3),
                }
            ],
            "environment": {"runtimes": [{"name": "node", "version": "20"}]},
        }
    )


def write(name: str, data: object) -> None:
    path = OUT / name
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {path}")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    content = build_content()
    meta = build_meta(content)
    snapshot = ContextSnapshot(meta=meta, content=content)
    live = build_live()
    included = [fid("task", 4), fid("dec", 3), fid("fail", 1), fid("bug", 1), fid("nxt", 1)]
    package = ContextPackage(
        format="contextbridge.package",
        format_version="1.0",
        generator="contextbridge/0.1.0",
        exported_at=at(3, 15, 5),
        meta=meta,
        content=content,
        live=live,
        handoff=HandoffInfo(
            target="chatgpt",
            budget_tokens=6000,
            included_item_ids=included,
            omitted={"tasks": 2},
            instructions_version="1",
            rendered_markdown_sha256=sha256_hex("fixture: rendered handoff markdown"),
        ),
        integrity=PackageIntegrity(content_hash=meta.content_hash),
    )
    write("sentinelpay_content.json", content.model_dump(mode="json"))
    write("sentinelpay_snapshot.json", snapshot.model_dump(mode="json"))
    write("sentinelpay_package.contextbridge.json", package.model_dump(mode="json"))
    write("sentinelpay_extraction.json", build_extraction().model_dump(mode="json"))
    print(f"content_hash: {meta.content_hash}")


if __name__ == "__main__":
    main()
