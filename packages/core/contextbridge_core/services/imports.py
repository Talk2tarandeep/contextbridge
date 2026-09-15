"""``ImportService``: the ingestion pipeline and proposal review/apply (PLAN §9, §19 Phase 6).

The pipeline (``_run_pipeline``) does its cleaning, redaction, scanning, chunking, and provider
calls entirely in Python, with no open database transaction spanning the network calls: one short
transaction reads what the pipeline needs, the work happens, and a second short transaction writes
the results. That keeps a slow or hanging provider from holding a database write lock.
"""

import hashlib
from dataclasses import asdict
from datetime import datetime, timedelta
from typing import Any

import structlog
from pydantic import ValidationError

from contextbridge_core.domain import injection
from contextbridge_core.domain.agent_changes import agent_changes_to_extraction
from contextbridge_core.domain.authz import Action
from contextbridge_core.domain.candidate_scan import scan_candidates
from contextbridge_core.domain.chunk import Chunk, chunk_turns, clean_turns, parse_turns
from contextbridge_core.domain.merge import (
    MergeContext,
    concat_extractions,
    merge,
    op_from_entity,
    to_context_op,
)
from contextbridge_core.domain.package_import import package_content_to_extraction
from contextbridge_core.domain.redact import redact
from contextbridge_core.domain.tokens import estimate_tokens
from contextbridge_core.errors import ContextBridgeError, ErrorCode
from contextbridge_core.ids import new_id
from contextbridge_core.infra.db.content_store import SqlContentStore
from contextbridge_core.infra.db.engine import Database
from contextbridge_core.infra.db.models import Conflict, Import, Job, LlmInteraction, Proposal
from contextbridge_core.infra.db.repositories import (
    AgentSessionRepository,
    ConflictRepository,
    ContextHeadRepository,
    ImportRepository,
    JobRepository,
    LlmInteractionRepository,
    ProjectRepository,
    ProposalRepository,
    get_job_by_id,
    list_running_jobs,
)
from contextbridge_core.infra.llm.anthropic_provider import AnthropicProvider
from contextbridge_core.infra.llm.heuristic import HeuristicProvider
from contextbridge_core.infra.llm.openai_compatible import OpenAICompatibleProvider
from contextbridge_core.schema.auth import Actor
from contextbridge_core.schema.extraction import ExtractionResult
from contextbridge_core.schema.imports import (
    MAX_IMPORT_BYTES,
    MAX_PACKAGE_BYTES,
    ApplyProposalRequest,
    ApplyResult,
    ImportCreateRequest,
    ImportStartResult,
    ImportView,
    InjectionFindingView,
    JobView,
    ProposalView,
    RejectProposalRequest,
)
from contextbridge_core.schema.mcp import AgentUpdateRequest, AgentUpdateResult
from contextbridge_core.schema.merge import MergeCounts, ProposedChange
from contextbridge_core.schema.ops import ContextOp
from contextbridge_core.schema.package import ContextPackage
from contextbridge_core.schema.text import sanitize_text
from contextbridge_core.services.auth import AuthService
from contextbridge_core.services.context import ContextService
from contextbridge_core.services.interfaces import (
    Clock,
    EventPublisher,
    ExtractionProvider,
    ProviderResult,
    RateLimiter,
)

log = structlog.get_logger("contextbridge.imports")

_LLM_INTERACTION_PROVIDERS = frozenset({"anthropic", "openai_compatible"})


class ImportService:
    def __init__(
        self,
        database: Database,
        context: ContextService,
        auth: AuthService,
        clock: Clock,
        anthropic_api_key: str | None,
        anthropic_model: str,
        openai_compatible_api_key: str | None,
        openai_compatible_base_url: str | None,
        openai_compatible_model: str,
        limiter: RateLimiter,
        events: EventPublisher,
    ) -> None:
        self._db = database
        self._context = context
        self._auth = auth
        self._clock = clock
        self._anthropic_api_key = anthropic_api_key
        self._anthropic_model = anthropic_model
        self._openai_api_key = openai_compatible_api_key
        self._openai_base_url = openai_compatible_base_url or "https://api.openai.com/v1"
        self._openai_model = openai_compatible_model
        self._limiter = limiter
        self._events = events

    def _rate_limit_mcp(self, kind: str, actor: Actor, *, limit: int) -> None:
        """PLAN §15.4: ``save_context`` 20/hour, ``update_context`` 60/hour, per token — stops a
        looping agent from flooding versions. Scoped to MCP-attributed calls only; the REST
        ``/imports`` path (human-initiated, source_kind != 'mcp') is never subject to this."""
        key = f"mcp:{kind}:{actor.token_id or actor.user_id}"
        decision = self._limiter.hit(key, limit=limit, window=timedelta(hours=1))
        if not decision.allowed:
            raise ContextBridgeError(
                ErrorCode.RATE_LIMITED,
                f"Too many MCP {kind} calls. Try again later.",
                retry_after_seconds=decision.retry_after_seconds,
            )

    # ------------------------------------------------------------------ provider resolution

    def _resolve_provider_name(self, choice: str) -> str:
        if choice != "auto":
            return choice
        if self._anthropic_api_key:
            return "anthropic"
        if self._openai_api_key:
            return "openai_compatible"
        return "heuristic"

    def _build_provider(self, name: str) -> ExtractionProvider:
        if name == "heuristic":
            return HeuristicProvider()
        if name == "anthropic":
            if not self._anthropic_api_key:
                raise ContextBridgeError(
                    ErrorCode.LLM_NOT_CONFIGURED,
                    "No LLM provider configured. Using heuristic extraction; set "
                    "ANTHROPIC_API_KEY or OPENAI_API_KEY for full extraction.",
                )
            return AnthropicProvider(api_key=self._anthropic_api_key, model=self._anthropic_model)
        if name == "openai_compatible":
            if not self._openai_api_key:
                raise ContextBridgeError(
                    ErrorCode.LLM_NOT_CONFIGURED,
                    "No LLM provider configured. Using heuristic extraction; set "
                    "ANTHROPIC_API_KEY or OPENAI_API_KEY for full extraction.",
                )
            return OpenAICompatibleProvider(
                base_url=self._openai_base_url,
                api_key=self._openai_api_key,
                model=self._openai_model,
            )
        raise ContextBridgeError(ErrorCode.VALIDATION_ERROR, f"Unknown provider '{name}'.")

    # ------------------------------------------------------------------ start

    def start_import(
        self, actor: Actor, project_id: str, request: ImportCreateRequest
    ) -> ImportStartResult:
        self._auth.authorize(actor, project_id, Action.PROPOSE)
        if request.source_kind == "mcp":
            self._rate_limit_mcp("save_context", actor, limit=20)
        raw_bytes = len(request.raw_text.encode("utf-8"))
        if raw_bytes > MAX_IMPORT_BYTES:
            raise ContextBridgeError(
                ErrorCode.IMPORT_TOO_LARGE,
                f"Conversation is {raw_bytes:,} bytes; the limit is {MAX_IMPORT_BYTES:,}. "
                "Split it into parts.",
            )
        provider_name = self._resolve_provider_name(request.provider)
        now = self._clock.now()
        import_id, job_id = new_id("imp"), new_id("job")
        with self._db.transaction() as session:
            if provider_name != "heuristic":
                self._check_consent(session, project_id, provider_name, request.consent, now)
            if (
                request.session_id is not None
                and AgentSessionRepository(session).get(project_id, request.session_id) is None
            ):
                raise ContextBridgeError(
                    ErrorCode.VALIDATION_ERROR, f"Session {request.session_id!r} does not exist."
                )
            ImportRepository(session).add(
                project_id,
                Import(
                    id=import_id, project_id=project_id, session_id=request.session_id,
                    source_kind=request.source_kind, filename=request.filename,
                    raw_sha256=hashlib.sha256(request.raw_text.encode("utf-8")).hexdigest(),
                    raw_bytes=raw_bytes, raw_token_estimate=estimate_tokens(request.raw_text),
                    clean_token_estimate=0, token_method="heuristic_v1",
                    redaction_counts={}, injection_findings=[], chunk_count=0,
                    provider=provider_name, model=None,
                    conversation_ended_at=request.conversation_ended_at,
                    status="queued", error_code=None, error_message=None,
                    raw_retained=False, raw_text=None,
                    created_by_user_id=actor.user_id, created_at=now, completed_at=None,
                ),
            )  # fmt: skip
            JobRepository(session).add(
                project_id,
                Job(
                    id=job_id, project_id=project_id, kind="import_extraction", status="queued",
                    progress=0, stage=None, message=None, result_ref=None,
                    error_code=None, error_message=None, created_by_user_id=actor.user_id,
                    created_at=now, started_at=None, finished_at=None, heartbeat_at=None,
                ),
            )  # fmt: skip
        return ImportStartResult(import_id=import_id, job_id=job_id)

    def _check_consent(
        self, session: Any, project_id: str, provider_name: str, consent: bool, now: datetime
    ) -> None:
        project = ProjectRepository(session).get(project_id)
        already = bool(project and project.settings.get("llm_consent_given_at"))
        if not (consent or already):
            raise ContextBridgeError(
                ErrorCode.VALIDATION_ERROR,
                f"Using the '{provider_name}' provider sends your conversation text to a "
                "third-party API. Resend this import with consent=true to confirm.",
            )
        if consent and project is not None and not already:
            project.settings = {**project.settings, "llm_consent_given_at": now.isoformat()}

    # ------------------------------------------------------------------ run (foreground/background)

    def run_import_job(self, import_id: str, job_id: str, raw_text: str) -> None:
        now = self._clock.now()
        with self._db.transaction() as session:
            job_row = get_job_by_id(session, job_id)
            if job_row is None or job_row.status != "queued":
                return
            project_id = job_row.project_id
            job_row.status, job_row.started_at, job_row.stage, job_row.progress = (
                "running", now, "extracting", 10,
            )  # fmt: skip
        self._publish_job_event(
            project_id, "job.progress", job_id=job_id, status="running", stage="extracting",
            progress=10,
        )  # fmt: skip

        try:
            self._run_pipeline(project_id, import_id, job_id, raw_text)
        except ContextBridgeError as exc:
            self._fail(project_id, import_id, job_id, exc.code.value, exc.message)
        except Exception:
            log.exception("import.job_failed", job_id=job_id, import_id=import_id)
            self._fail(
                project_id, import_id, job_id, "INTERNAL_ERROR", "Unexpected import failure."
            )

    def _fail(self, project_id: str, import_id: str, job_id: str, code: str, message: str) -> None:
        now = self._clock.now()
        with self._db.transaction() as session:
            import_row = ImportRepository(session).get(project_id, import_id)
            if import_row is not None:
                import_row.status = "failed"
                import_row.error_code = code
                import_row.error_message = message[:500]
                import_row.completed_at = now
            job_row = JobRepository(session).get(project_id, job_id)
            if job_row is not None:
                job_row.status = "failed"
                job_row.error_code = code
                job_row.error_message = message[:500]
                job_row.finished_at = now
        self._publish_job_event(
            project_id, "job.done", job_id=job_id, status="failed", error_code=code,
            error_message=message[:500],
        )  # fmt: skip

    def _publish_job_event(
        self,
        project_id: str,
        event: str,
        *,
        job_id: str,
        status: str,
        stage: str | None = None,
        progress: int | None = None,
        result_ref: str | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> None:
        self._events.publish(
            project_id=project_id,
            event=event,
            data={
                "job_id": job_id,
                "status": status,
                "stage": stage,
                "progress": progress,
                "result_ref": result_ref,
                "error_code": error_code,
                "error_message": error_message,
            },
        )

    def _run_pipeline(self, project_id: str, import_id: str, job_id: str, raw_text: str) -> None:
        with self._db.transaction() as session:
            import_row = ImportRepository(session).get(project_id, import_id)
            if import_row is None:
                return
            provider_name = import_row.provider
            session_id = import_row.session_id
            conversation_ended_at = import_row.conversation_ended_at

        # ---- stage 1: decode + clean (PLAN §9.1)
        sanitized = sanitize_text(raw_text, max_length=None)
        hidden_findings = injection.findings_from_hidden_characters(sanitized.findings)

        # ---- stage 2: redact secrets
        redaction = redact(sanitized.text)

        # ---- stage 3: injection scan
        text_findings = [*hidden_findings, *injection.scan(redaction.text)]

        provider = self._build_provider(provider_name)

        # ---- stages 4-6: turns, noise removal, chunking (LLM providers only; the heuristic
        # provider parses the whole cleaned document at once, PLAN §9.1)
        if provider.name == "heuristic":
            chunks = [Chunk(index=0, text=redaction.text, turn_count=1)]
        else:
            turns = clean_turns(parse_turns(redaction.text))
            chunks = chunk_turns(turns) or [Chunk(index=0, text=redaction.text, turn_count=0)]

        # ---- stages 7-8: extract per chunk, validate, one repair retry
        extractions: list[ExtractionResult] = []
        chunks_failed: list[int] = []
        interactions: list[tuple[ProviderResult, str]] = []
        for chunk in chunks:
            outcome = provider.extract_chunk(chunk.index, chunk.text)
            interactions.append((outcome, "extract_chunk"))
            if outcome.status == "invalid_output":
                outcome = provider.extract_chunk(
                    chunk.index, chunk.text, repair_hint=outcome.error_message
                )
                interactions.append((outcome, "repair"))
            if outcome.status == "ok" and outcome.extraction is not None:
                extractions.append(outcome.extraction)
            else:
                chunks_failed.append(chunk.index)

        if chunks and len(chunks_failed) == len(chunks):
            raise ContextBridgeError(
                ErrorCode.LLM_OUTPUT_INVALID,
                f"Extraction failed for every chunk ({len(chunks)} of {len(chunks)}).",
            )

        combined = concat_extractions(extractions)

        # ---- stage 9: candidate scan
        scan = scan_candidates(combined)
        all_findings = [*text_findings, *scan.findings]

        # ---- stages 10-11: reduce (inside `merge`) + merge against the head
        now = self._clock.now()
        with self._db.transaction() as session:
            head = SqlContentStore(session).load(project_id)
            head_row = ContextHeadRepository(session).get(project_id)
            base_version = head_row.head_number if head_row is not None else 1
            agent_session = (
                AgentSessionRepository(session).get(project_id, session_id) if session_id else None
            )
            mc = MergeContext(
                conversation_ended_at=conversation_ended_at,
                session_id=session_id,
                agent=agent_session.agent if agent_session is not None else None,  # type: ignore[arg-type]
            )
            changes = merge(head, combined, mc, scan.flagged_refs)
            counts = _summarize(changes, chunks_failed)

            if provider_name in _LLM_INTERACTION_PROVIDERS:
                repo = LlmInteractionRepository(session)
                for outcome, purpose in interactions:
                    row = _llm_interaction_row(
                        project_id, import_id, job_id, provider, purpose, outcome, now
                    )
                    repo.add(project_id, row)

            proposal_id = new_id("prp")
            ProposalRepository(session).add(
                project_id,
                Proposal(
                    id=proposal_id, project_id=project_id, import_id=import_id,
                    session_id=session_id, source_kind="import", base_version=base_version,
                    extraction=combined.model_dump(mode="json"),
                    changes=[change.model_dump(mode="json") for change in changes],
                    counts=counts.model_dump(mode="json"), status="pending",
                    applied_version_id=None, decided_by_user_id=None,
                    created_at=now, decided_at=None, expires_at=now + timedelta(days=14),
                ),
            )  # fmt: skip

            import_row = ImportRepository(session).get(project_id, import_id)
            if import_row is not None:
                import_row.status = "proposed"
                import_row.model = getattr(provider, "model", None)
                import_row.redaction_counts = redaction.counts
                import_row.injection_findings = [_finding_dict(f) for f in all_findings]
                import_row.chunk_count = len(chunks)
                import_row.clean_token_estimate = estimate_tokens(redaction.text)
                import_row.completed_at = now

            job_row = JobRepository(session).get(project_id, job_id)
            if job_row is not None:
                job_row.status = "succeeded"
                job_row.progress = 100
                job_row.stage = "done"
                job_row.result_ref = proposal_id
                job_row.finished_at = now
        self._publish_job_event(
            project_id, "job.done", job_id=job_id, status="succeeded", stage="done",
            progress=100, result_ref=proposal_id,
        )  # fmt: skip

    # ------------------------------------------------------------------ MCP agent writes (§15.5)

    def update_context_from_agent(
        self, actor: Actor, project_id: str, request: AgentUpdateRequest
    ) -> AgentUpdateResult:
        """The MCP ``update_context`` tool (PLAN §15.5): typed facts, classified through the same
        §9 ``merge`` an import uses, so an agent cannot overwrite a decision, reopen a done task,
        or drop a constraint on its own — only a clean AUTO-class addition can auto-apply, and only
        if the project has opted into ``mcp_auto_apply``."""
        self._auth.authorize(actor, project_id, Action.PROPOSE)
        self._rate_limit_mcp("update_context", actor, limit=60)
        now = self._clock.now()
        with self._db.transaction() as session:
            head = SqlContentStore(session).load(project_id)
            head_row = ContextHeadRepository(session).get(project_id)
            head_number = head_row.head_number if head_row is not None else 1
            if request.base_version != head_number:
                raise ContextBridgeError(
                    ErrorCode.VERSION_CONFLICT,
                    f"Context changed since v{request.base_version} (now: v{head_number}). "
                    f"Call get_recent_changes, then retry update_context with "
                    f"base_version {head_number}.",
                )
            if (
                request.session_id is not None
                and AgentSessionRepository(session).get(project_id, request.session_id) is None
            ):
                raise ContextBridgeError(
                    ErrorCode.VALIDATION_ERROR, f"Session {request.session_id!r} does not exist."
                )
            extraction = agent_changes_to_extraction(request.changes, head=head)
            scan = scan_candidates(extraction)
            agent_session = (
                AgentSessionRepository(session).get(project_id, request.session_id)
                if request.session_id
                else None
            )
            mc = MergeContext(
                session_id=request.session_id,
                agent=agent_session.agent if agent_session is not None else None,  # type: ignore[arg-type]
            )
            changes = merge(head, extraction, mc, scan.flagged_refs)
            counts = _summarize(changes, [])

            proposal_id = new_id("prp")
            ProposalRepository(session).add(
                project_id,
                Proposal(
                    id=proposal_id, project_id=project_id, import_id=None,
                    session_id=request.session_id, source_kind="mcp", base_version=head_number,
                    extraction=extraction.model_dump(mode="json"),
                    changes=[change.model_dump(mode="json") for change in changes],
                    counts=counts.model_dump(mode="json"), status="pending",
                    applied_version_id=None, decided_by_user_id=None,
                    created_at=now, decided_at=None, expires_at=now + timedelta(days=14),
                ),
            )  # fmt: skip
        return self.apply_auto_changes(actor, project_id, proposal_id)

    def apply_auto_changes(
        self, actor: Actor, project_id: str, proposal_id: str
    ) -> AgentUpdateResult:
        """PLAN §15.4's ``mcp_auto_apply`` policy: only ``AUTO``-class changes ever auto-apply, and
        only when the project has opted in. Shared by ``update_context`` (called right after its
        proposal is created) and the MCP ``save_context`` tool (called by the adapter once the
        synchronous import pipeline it runs has produced a proposal of its own)."""
        self._auth.authorize(actor, project_id, Action.PROPOSE)
        with self._db.transaction() as session:
            proposal = ProposalRepository(session).get(project_id, proposal_id)
            if proposal is None:
                raise ContextBridgeError(ErrorCode.NOT_FOUND, "Proposal not found.")
            changes = [ProposedChange.model_validate(c) for c in proposal.changes]
            project = ProjectRepository(session).get(project_id)
            auto_apply_enabled = bool(project.settings.get("mcp_auto_apply")) if project else False
            still_pending = proposal.status == "pending"

        pending_review = sum(1 for change in changes if change.cls == "REVIEW")
        conflicts = sum(1 for change in changes if change.cls == "CONFLICT")
        auto_ids = [change.id for change in changes if change.cls == "AUTO"]

        new_version: int | None = None
        auto_applied = 0
        if still_pending and auto_apply_enabled and auto_ids:
            result = self.apply_proposal(
                actor, project_id, proposal_id,
                ApplyProposalRequest(selected_change_ids=auto_ids),
                required_action=Action.PROPOSE,
            )  # fmt: skip
            new_version = result.version
            auto_applied = len(auto_ids)

        return AgentUpdateResult(
            proposal_id=proposal_id, auto_applied=auto_applied, pending_review=pending_review,
            conflicts=conflicts, new_version=new_version,
        )  # fmt: skip

    # ------------------------------------------------------------------ package import (§7.7)

    def import_package(self, actor: Actor, project_id: str, raw_package: str) -> ProposalView:
        """Restore or migrate a project from a ``.contextbridge.json`` export (PLAN §7.7): a
        package is untrusted input like any other, so it never writes directly - it goes through
        the same candidate scan and the same §9 ``merge`` classifier an ordinary import uses,
        ending in a ``pending`` proposal (``source_kind='file_import'``) for review and apply,
        exactly like ``get_proposal``/``apply_proposal`` already handle. A fresh, empty project
        classifies everything ``AUTO``; restoring into a project that has since diverged holds
        the contradictions for REVIEW/CONFLICT exactly as if they'd arrived via chat - restoring
        your own backup is not a license to skip the review a stranger's import would get.
        """
        self._auth.authorize(actor, project_id, Action.PROPOSE)
        raw_bytes = len(raw_package.encode("utf-8"))
        if raw_bytes > MAX_PACKAGE_BYTES:
            raise ContextBridgeError(
                ErrorCode.VALIDATION_ERROR,
                f"Package is {raw_bytes} bytes, over the {MAX_PACKAGE_BYTES}-byte limit.",
            )
        try:
            package = ContextPackage.model_validate_json(raw_package)
        except ValidationError as exc:
            raise ContextBridgeError(
                ErrorCode.VALIDATION_ERROR, f"Not a valid ContextBridge package: {exc}"
            ) from exc

        extraction = package_content_to_extraction(package.content)
        scan = scan_candidates(extraction)
        now = self._clock.now()
        with self._db.transaction() as session:
            head = SqlContentStore(session).load(project_id)
            head_row = ContextHeadRepository(session).get(project_id)
            base_version = head_row.head_number if head_row is not None else 1
            changes = merge(head, extraction, MergeContext(), scan.flagged_refs)
            counts = _summarize(changes, [])

            proposal_id = new_id("prp")
            row = Proposal(
                id=proposal_id, project_id=project_id, import_id=None, session_id=None,
                source_kind="file_import", base_version=base_version,
                extraction=extraction.model_dump(mode="json"),
                changes=[change.model_dump(mode="json") for change in changes],
                counts=counts.model_dump(mode="json"), status="pending",
                applied_version_id=None, decided_by_user_id=None,
                created_at=now, decided_at=None, expires_at=now + timedelta(days=14),
            )  # fmt: skip
            ProposalRepository(session).add(project_id, row)
        return _to_proposal_view(row)

    # ------------------------------------------------------------------ reads

    def get_import(self, actor: Actor, project_id: str, import_id: str) -> ImportView:
        self._auth.authorize(actor, project_id, Action.READ)
        with self._db.transaction() as session:
            row = ImportRepository(session).get(project_id, import_id)
            if row is None:
                raise ContextBridgeError(ErrorCode.NOT_FOUND, "Import not found.")
            proposals = ProposalRepository(session).list_all(project_id)
            proposal_id = next((p.id for p in proposals if p.import_id == import_id), None)
        return _to_import_view(row, proposal_id)

    def list_imports(self, actor: Actor, project_id: str) -> list[ImportView]:
        self._auth.authorize(actor, project_id, Action.READ)
        with self._db.transaction() as session:
            rows = ImportRepository(session).list_all(project_id)
            proposals = ProposalRepository(session).list_all(project_id)
            proposal_by_import = {p.import_id: p.id for p in proposals if p.import_id is not None}
            # Newest first. Sorted by id (a ULID, so lexicographic order is creation order) rather
            # than created_at: a test clock frozen mid-test can give two imports the identical
            # domain timestamp, but their ids are always distinct and already in creation order.
            rows.sort(key=lambda row: row.id, reverse=True)
            return [_to_import_view(row, proposal_by_import.get(row.id)) for row in rows]

    def get_job(self, actor: Actor, job_id: str) -> JobView:
        """PLAN §14.1: ``GET /jobs/{id}`` is not nested under a project, so the project (and the
        read authorization for it) is discovered from the row itself. ``authorize`` opens its own
        short transaction (like every ``AuthService`` call, PLAN §18.4), so it must run after this
        one has closed — SQLite allows only one writer transaction at a time, and nesting them
        here would deadlock against itself."""
        with self._db.transaction() as session:
            row = get_job_by_id(session, job_id)
            if row is None:
                raise ContextBridgeError(ErrorCode.NOT_FOUND, "Job not found.")
            view = _to_job_view(row)
            project_id = row.project_id
        self._auth.authorize(actor, project_id, Action.READ)
        return view

    def get_proposal(self, actor: Actor, project_id: str, proposal_id: str) -> ProposalView:
        self._auth.authorize(actor, project_id, Action.READ)
        with self._db.transaction() as session:
            row = ProposalRepository(session).get(project_id, proposal_id)
            if row is None:
                raise ContextBridgeError(ErrorCode.NOT_FOUND, "Proposal not found.")
            return _to_proposal_view(row)

    # ------------------------------------------------------------------ apply / reject

    def apply_proposal(
        self,
        actor: Actor,
        project_id: str,
        proposal_id: str,
        request: ApplyProposalRequest,
        *,
        required_action: Action = Action.WRITE,
    ) -> ApplyResult:
        """``required_action`` defaults to ``WRITE`` (a human choosing which reviewed changes to
        apply). ``apply_auto_changes`` passes ``PROPOSE``, and only ever selects change ids it has
        itself verified are ``AUTO``-class — see ``ContextService.commit``'s own docstring for why
        that narrow case does not amount to "grant PROPOSE tokens WRITE."""
        self._auth.authorize(actor, project_id, required_action)
        with self._db.transaction() as session:
            proposal = ProposalRepository(session).get(project_id, proposal_id)
            if proposal is None:
                raise ContextBridgeError(ErrorCode.NOT_FOUND, "Proposal not found.")
            if proposal.status != "pending":
                raise ContextBridgeError(
                    ErrorCode.VALIDATION_ERROR, f"Proposal is already '{proposal.status}'."
                )
            proposal_session_id = proposal.session_id
            stored_changes = [ProposedChange.model_validate(c) for c in proposal.changes]
            head_row = ContextHeadRepository(session).get(project_id)
            head_number = head_row.head_number if head_row is not None else 1

            if head_number == proposal.base_version:
                changes = stored_changes
            else:
                # Rebase (PLAN §9.8): `merge` assigns each change's id deterministically from the
                # candidate's position in the stored extraction alone, never from the head, so an
                # id still names "the same candidate" after the head has moved. Re-run merge and
                # require every requested id's class and fingerprint to be unchanged; otherwise the
                # reviewer needs to look at the refreshed proposal.
                head = SqlContentStore(session).load(project_id)
                extraction = ExtractionResult.model_validate(proposal.extraction)
                agent_session = (
                    AgentSessionRepository(session).get(project_id, proposal_session_id)
                    if proposal_session_id
                    else None
                )
                mc = MergeContext(
                    session_id=proposal_session_id,
                    agent=agent_session.agent if agent_session is not None else None,  # type: ignore[arg-type]
                )
                changes = merge(head, extraction, mc)
                old_by_id = {change.id: change for change in stored_changes}
                fresh_by_id = {change.id: change for change in changes}
                # Every id the caller is acting on — whether via selected_change_ids or a
                # conflict_choices entry — must still name the same class and fingerprint after
                # the re-run, or the reviewer was looking at a now-stale proposal.
                acted_on_ids = {*request.selected_change_ids, *request.conflict_choices.keys()}
                for change_id in acted_on_ids:
                    old, fresh = old_by_id.get(change_id), fresh_by_id.get(change_id)
                    if (
                        old is None
                        or fresh is None
                        or old.cls != fresh.cls
                        or old.fingerprint != fresh.fingerprint
                    ):
                        raise ContextBridgeError(
                            ErrorCode.PROPOSAL_STALE,
                            "Context changed while this import was under review. "
                            "Re-check the refreshed proposal.",
                        )

            by_id = {change.id: change for change in changes}
            ops: list[ContextOp] = []
            for change_id in request.selected_change_ids:
                change = by_id.get(change_id)
                if change is None:
                    raise ContextBridgeError(
                        ErrorCode.VALIDATION_ERROR, f"Unknown change id {change_id!r}."
                    )
                if change.cls == "CONFLICT":
                    raise ContextBridgeError(
                        ErrorCode.VALIDATION_ERROR,
                        f"Change {change_id!r} is a conflict; use conflict_choices, not "
                        "selected_change_ids, to resolve it.",
                    )
                if change.cls == "QUARANTINE" and change_id not in request.released_quarantine_ids:
                    raise ContextBridgeError(
                        ErrorCode.VALIDATION_ERROR,
                        f"Change {change_id!r} is quarantined; release it explicitly to apply it.",
                    )
                if change.cls == "SKIP":
                    raise ContextBridgeError(
                        ErrorCode.VALIDATION_ERROR,
                        f"Change {change_id!r} is a skip and cannot be applied.",
                    )
                ops.append(to_context_op(change))

            # PLAN §9.8's apply protocol: each CONFLICT change gets a choice (default `defer`,
            # meaning "leave it as an unresolved `conflicts` row"). `accept_incoming`/`custom`
            # commit alongside the AUTO/REVIEW changes above, in the same version.
            conflict_changes = [change for change in changes if change.cls == "CONFLICT"]
            resolutions: list[tuple[ProposedChange, str, str | None]] = []
            for change in conflict_changes:
                choice = request.conflict_choices.get(change.id)
                pick = choice.choice if choice is not None else "defer"
                if pick == "custom" and (choice is None or choice.custom_value is None):
                    raise ContextBridgeError(
                        ErrorCode.VALIDATION_ERROR,
                        f"Conflict {change.id!r}: choice 'custom' needs custom_value.",
                    )
                if pick == "accept_incoming":
                    ops.append(op_from_entity(change.section, change.target_id, change.after))
                elif pick == "custom":
                    assert choice is not None and choice.custom_value is not None
                    ops.append(
                        op_from_entity(change.section, change.target_id, choice.custom_value)
                    )
                resolutions.append((change, pick, choice.note if choice is not None else None))

            fully_applied = len(request.selected_change_ids) == sum(
                1 for change in changes if change.cls in ("AUTO", "REVIEW")
            )

        now = self._clock.now()
        if ops:
            commit = self._context.commit(
                actor, project_id, base_version=head_number, ops=ops, source_kind="import",
                session_id=proposal_session_id, message=f"Applied proposal {proposal_id}",
                required_action=required_action,
            )  # fmt: skip
            result_version, change_summary = commit.version, commit.change_summary
        else:
            # PLAN §9.8 (I7): a selection that only creates deferred/kept-existing conflicts
            # writes no version — nothing about the content actually changed.
            result_version, change_summary = head_number, {}

        new_unresolved_conflict_ids: list[str] = []
        with self._db.transaction() as session:
            for change, resolution, note in resolutions:
                resolved_version = (
                    result_version if resolution in ("accept_incoming", "custom") else None
                )
                new_id_ = self._record_conflict(
                    session, project_id, proposal_id, proposal_session_id, change, resolution, note,
                    detected_at_version=head_number, resolved_in_version=resolved_version,
                    now=now, actor=actor,
                )  # fmt: skip
                if new_id_ is not None:
                    new_unresolved_conflict_ids.append(new_id_)
            proposal = ProposalRepository(session).get(project_id, proposal_id)
            if proposal is not None:
                proposal.status = "applied" if fully_applied else "partially_applied"
                proposal.decided_at = now
                proposal.decided_by_user_id = actor.user_id
                if proposal.import_id is not None:
                    import_row = ImportRepository(session).get(project_id, proposal.import_id)
                    if import_row is not None:
                        import_row.status = "applied"
        # A conflict is only worth pushing live if it is genuinely new *and* still needs a human
        # (PLAN §19 Phase 17) — one that was resolved on arrival (accept_incoming/custom/
        # keep_existing) doesn't belong in a "look at this" notification.
        for conflict_id in new_unresolved_conflict_ids:
            self._events.publish(
                project_id=project_id,
                event="conflict.created",
                data={"conflict_id": conflict_id, "proposal_id": proposal_id},
            )
        return ApplyResult(version=result_version, change_summary=change_summary)

    def _record_conflict(
        self,
        session: Any,
        project_id: str,
        proposal_id: str,
        session_id: str | None,
        change: ProposedChange,
        pick: str,
        note: str | None,
        *,
        detected_at_version: int,
        resolved_in_version: int | None,
        now: datetime,
        actor: Actor,
    ) -> str | None:
        """Returns the new conflict's id if it was recorded as ``unresolved``, else ``None`` (it
        was deduped, or it arrived already resolved) — the caller uses this to decide which ones
        are worth a live ``conflict.created`` notification."""
        repo = ConflictRepository(session)
        if pick == "defer":
            if repo.get_unresolved_by_fingerprint(project_id, change.fingerprint) is not None:
                return None  # PLAN §9.9 dedup: re-importing the same chat creates no duplicate
            status, resolved_at, resolved_by = "unresolved", None, None
        else:
            status = {"keep_existing": "kept_existing", "accept_incoming": "accepted_incoming"}.get(
                pick, "custom"
            )
            resolved_at, resolved_by = now, actor.user_id
        conflict_id = new_id("cfl")
        repo.add(
            project_id,
            Conflict(
                id=conflict_id,
                project_id=project_id,
                kind=change.conflict_kind,
                entity_type=change.section,
                entity_id=change.target_id,
                entity_key=change.after.get("key") if change.section == "decisions" else None,
                existing_value=change.before,
                incoming_value=change.after,
                incoming_evidence=change.evidence.quote if change.evidence else None,
                fingerprint=change.fingerprint,
                proposal_id=proposal_id,
                session_id=session_id,
                detected_at_version=detected_at_version,
                status=status,
                resolution_note=note,
                resolved_by_user_id=resolved_by,
                resolved_in_version=resolved_in_version,
                created_at=now,
                resolved_at=resolved_at,
            ),
        )
        return conflict_id if status == "unresolved" else None

    def reject_proposal(
        self, actor: Actor, project_id: str, proposal_id: str, request: RejectProposalRequest
    ) -> None:
        self._auth.authorize(actor, project_id, Action.WRITE)
        now = self._clock.now()
        with self._db.transaction() as session:
            proposal = ProposalRepository(session).get(project_id, proposal_id)
            if proposal is None:
                raise ContextBridgeError(ErrorCode.NOT_FOUND, "Proposal not found.")
            if proposal.status != "pending":
                raise ContextBridgeError(
                    ErrorCode.VALIDATION_ERROR, f"Proposal is already '{proposal.status}'."
                )
            proposal.status = "rejected"
            proposal.decided_at = now
            proposal.decided_by_user_id = actor.user_id
            if proposal.import_id is not None:
                import_row = ImportRepository(session).get(project_id, proposal.import_id)
                if import_row is not None:
                    import_row.status = "rejected"


# ------------------------------------------------------------------ module-level helpers


def _finding_dict(finding: injection.InjectionFinding) -> dict[str, Any]:
    return asdict(finding)


def _summarize(changes: list[ProposedChange], chunks_failed: list[int]) -> MergeCounts:
    counts = MergeCounts(chunks_failed=chunks_failed)
    field_by_class = {
        "AUTO": "auto", "REVIEW": "review", "CONFLICT": "conflict",
        "SKIP": "skipped", "QUARANTINE": "quarantined",
    }  # fmt: skip
    tally: dict[str, int] = {}
    for change in changes:
        field = field_by_class[change.cls]
        tally[field] = tally.get(field, 0) + 1
    return counts.model_copy(update=tally)


def _llm_interaction_row(
    project_id: str,
    import_id: str,
    job_id: str,
    provider: ExtractionProvider,
    purpose: str,
    outcome: ProviderResult,
    now: datetime,
) -> LlmInteraction:
    return LlmInteraction(
        id=new_id("llm"), project_id=project_id, import_id=import_id, job_id=job_id,
        provider=provider.name, model=getattr(provider, "model", None), purpose=purpose,
        input_tokens=outcome.input_tokens, output_tokens=outcome.output_tokens,
        latency_ms=outcome.latency_ms, status=outcome.status, error_code=outcome.error_code,
        created_at=now,
    )  # fmt: skip


def _to_import_view(row: Import, proposal_id: str | None) -> ImportView:
    return ImportView(
        id=row.id, status=row.status, source_kind=row.source_kind, filename=row.filename,  # type: ignore[arg-type]
        provider=row.provider, model=row.model, chunk_count=row.chunk_count,
        raw_bytes=row.raw_bytes,
        redaction_counts=row.redaction_counts, proposal_id=proposal_id,
        injection_findings=[InjectionFindingView.model_validate(f) for f in row.injection_findings],
        error_code=row.error_code, error_message=row.error_message,
        created_at=row.created_at, completed_at=row.completed_at,
    )  # fmt: skip


def _to_job_view(row: Job) -> JobView:
    return JobView(
        id=row.id, kind=row.kind, status=row.status, progress=row.progress, stage=row.stage,  # type: ignore[arg-type]
        message=row.message, result_ref=row.result_ref, error_code=row.error_code,
        error_message=row.error_message, created_at=row.created_at, started_at=row.started_at,
        finished_at=row.finished_at,
    )  # fmt: skip


def _to_proposal_view(row: Proposal) -> ProposalView:
    return ProposalView(
        id=row.id, import_id=row.import_id, status=row.status, base_version=row.base_version,  # type: ignore[arg-type]
        counts=MergeCounts.model_validate(row.counts),
        changes=[ProposedChange.model_validate(c) for c in row.changes],
        created_at=row.created_at, expires_at=row.expires_at,
    )  # fmt: skip


def mark_interrupted_jobs(database: Database, now: datetime) -> None:
    """PLAN §4.7: on startup, any job still ``running`` belonged to a process that is gone."""
    with database.transaction() as session:
        for job in list_running_jobs(session):
            job.status = "failed"
            job.error_code = "JOB_INTERRUPTED"
            job.error_message = "The server restarted while this job was running."
            job.finished_at = now
