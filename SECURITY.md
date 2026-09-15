# Security

See also: [ARCHITECTURE.md §8](ARCHITECTURE.md#8-security) for a one-paragraph summary in context.

ContextBridge's security architecture is defined in [`docs/PLAN.md` §18](docs/PLAN.md#18-security-architecture-applies-to-every-layer-and-every-phase)
and enforced phase by phase (§19). This document is the Phase 16 (Final Polish) deliverable that
closes the loop: it re-reads every principle and threat in §18 against the code as it exists today,
names the test that proves each control, and is honest about what is not (yet) covered rather than
claiming otherwise (principle S10).

No secrets, credentials, or real infrastructure details appear below — everything here is either a
reference to source code and tests already in this repository, or a description of a control.

## Principles (§18.1)

Every principle S1–S10 in §18.1 traces to a control cited in the threat table below or to
Architecture rules enforced by `make imports` (S2, S3) and CI (S12/pip-audit, S5/gitleaks). None is
aspirational: each one is either a test, a lint rule, or a structural fact about the codebase (e.g.
S8 "no raw chats by default" is true because `imports.raw_text` is never returned by any read
endpoint — there is no route that could leak it).

## Threat model (§18.2), reviewed against the implemented code

| # | Threat | Controls (code) | Verified by | Residual risk |
|---|---|---|---|---|
| T1 | Prompt injection against the extraction LLM | No tools, temperature 0, fixed system prompt, schema-only output (`infra/llm/`) | `tests/domain/test_injection.py` (30+ sample corpus, decoded/encoded variants, ReDoS timing) | None known. The corpus is not exhaustive against novel encodings; new samples are added as they're found. |
| T2 | Injection laundering into the next agent's context | Candidate scanner → QUARANTINE, REVIEW-class human approval, `critical` priority cap, data-framed handoff/MCP output (`domain/handoff.py`, `mcp-server/.../server.py`) | `tests/domain/test_injection.py`, `tests/domain/test_handoff.py` (framing), `tests/mcp/test_server.py` (quarantine) | **Accepted** (PLAN's own words): content a human approves reaches the next agent as data. Framing reduces, not eliminates, this. |
| T3 | Agent misuse through MCP (flooding, reopening tasks) | `propose`-only permission, proposals gate every write, only AUTO auto-applies, rate limits (20/hr save, 60/hr update), no-op commits rejected | `tests/core/test_mcp_updates.py::test_update_context_is_rate_limited_to_60_per_hour`, `::test_save_context_import_is_rate_limited_to_20_per_hour`, `tests/mcp/test_server.py` | Rate limits are per-process (one MCP server per project per token), not shared across a horizontally-scaled cloud deployment — acceptable for local mode and single-instance cloud; revisit if Phase 19 ever runs multiple API replicas. |
| T4 | Leaked secrets pasted into chats | Redaction on import, on candidates, on MCP input, on package import, and again at render time (defense in depth) | `tests/core/test_redact.py` (secret corpus across 10 patterns + generic heuristic), `tests/domain/test_package_import.py` (a secret in a restored package's task/decision text is redacted before it ever becomes a candidate) | Detection-based, not perfect: a secret in a format not on the list is not caught. `domain/redact.py`'s pattern list is the single place to extend. |
| T5 | Leakage of ContextBridge's own keys | `SecretStr` everywhere, never logged, `.env` gitignored, gitleaks in pre-commit and CI | `tests/api/test_security_baseline.py::test_7_secrets_in_log_calls_are_redacted`, `.pre-commit-config.yaml`, `.github/workflows/ci.yml`'s `secrets` job | None known. |
| T6 | Command execution through Git (`.git/config`, hooks, argument injection) | Allowlisted command templates, no shell, repo config neutralized every call, SHA-only user input, timeouts (`infra/git.py`) | `tests/core/test_git_runner.py::test_hooks_fsmonitor_and_external_diff_never_run` (malicious-repo canary), `::test_path_inside_contextbridge_data_dir_is_rejected` | Documented in PLAN §11.1: a custom Git filter driver configured in `.gitattributes` is a known, unmitigated residual risk (out of scope — ContextBridge never stages or checks out content). |
| T7 | Broken authorization / IDOR | Service-level `authorize()` on every project-scoped call, `project_id` filtering at the query layer, composite FKs, 404 on denial | `tests/core/test_errors_and_authz.py::test_authorization_matrix` (role × token-permission × action, exhaustive), `tests/security/test_idor_matrix.py` (every `GET /projects/{id}/...` route, walked from the live FastAPI route table, against a project the actor does not own) | The automated matrix covers every **read** route. Write routes (POST/PATCH/DELETE) are covered by the exhaustive unit-level permission matrix plus per-feature "not found" tests (e.g. `tests/api/test_handoffs.py::test_publishing_an_unknown_handoff_is_not_found`), not by one generated HTTP-level sweep — building request bodies generically for every write route was judged not worth the fragility it would add. |
| T8 | Attacks on the local server (CSRF, DNS rebinding) | Bind 127.0.0.1 only, `TrustedHost`, strict CORS, `SameSite=Strict` cookies, `Origin` checked on every mutating request | `tests/api/test_security_baseline.py` (Host/Origin/CORS/cookie tests) | None known. |
| T9 | Malformed/malicious input (oversize, deep JSON, bidi, ReDoS, path traversal, XSS) | Size limits, JSON depth limit, `clean_text`, bounded regexes, `normalize_rel_path`, React's default escaping (no `dangerouslySetInnerHTML` anywhere, `react/no-danger: error` in `.oxlintrc.json`) | `tests/api/test_security_baseline.py` (body size), `tests/schema/test_io_and_cli.py` (deep JSON), `tests/domain/test_injection.py` (bidi/zero-width, ReDoS timing), `tests/schema/test_text_hygiene.py::test_normalize_rel_path_rejects_unsafe_paths` | None known for the frontend: no component renders raw HTML from user or agent text, so there is nothing for a `<script>`-shaped title to execute. |
| T10 | Credential theft (stolen token or cookie) | Tokens hashed (SHA-256), shown once, expiry + revocation; httpOnly cookies; lockout after 5 failed logins (15 min); **refresh rotation with reuse detection (Phase 16)** | `tests/core/test_auth_service.py` (lockout, token scope/expiry/revocation, refresh rotation and reuse), `tests/api/test_auth_hardening.py` (the same, through real HTTP + cookies) | See "Phase 16 acceptance" below — this is the threat Phase 16's own Build list targets directly. |
| T11 | Sending a user's chat to an LLM API without consent | Heuristic provider by default, one-time consent notice before the first provider import, only redacted text sent | `apps/web/src/pages/ProjectImport.tsx` (consent UI), `tests/api/test_imports.py` | None known. |
| T12 | Supply chain (compromised dependency) | Pinned versions + lockfiles (`requirements/constraints.txt`, `package-lock.json`), `pip-audit` + `npm audit` gate | `.github/workflows/ci.yml`'s `audit` job (`make audit`) — a CI gate, not a unit test, matching PLAN's own "Verified by: CI" for this row | `make audit` needs network access (documented in the Makefile itself); it is deliberately excluded from `make check` so offline development still works, and runs in every CI run instead. |

## Phase 16 acceptance (PLAN §19)

**(1) Every row of §18.2 has a passing test or a documented residual risk.** — the table above; every
row cites at least one test file, and every residual risk is named rather than implied.

**(2) Refresh reuse revokes the token family.** Cloud password sign-in (PLAN §18.3) now issues a
short-lived access token (15 min) plus a rotating refresh token (7 days, `cbr_`-prefixed, hashed at
rest exactly like API tokens). Rotating a refresh token revokes the token it replaced; presenting an
already-revoked token — because the legitimate client already rotated past it, or because it was
stolen and is being replayed — cannot be told apart from the caller's side, so **the entire token
family is revoked on any reuse**, forcing a fresh sign-in even for the attacker's freshly-stolen,
otherwise-still-valid latest token. `services/auth.py::AuthService.refresh_session`;
`tests/core/test_auth_service.py::test_reusing_a_rotated_refresh_token_revokes_the_whole_family` and
the HTTP-level `tests/api/test_auth_hardening.py::test_refresh_rotates_the_cookie_and_reuse_is_rejected`
both exercise this directly. Local mode is unaffected: the local owner's session is still the single
8-hour cookie described in §18.3, with no refresh token involved — refresh tokens exist only for the
cloud password path (`create_user` / `POST /auth/register` + `POST /auth/login`).

**(3) Audit entries exist for login, failed login, token create/revoke, handoff, export, delete, and
`authz.denied`.** The `audit_logs` table (present since Phase 4) is now actually written to for all
seven categories:

| Event | Action string | Written by |
|---|---|---|
| Login (link or password) | `auth.login_succeeded` | `AuthService.exchange_login_code` and `AuthService.login_with_password` — both sign-in paths write the same durable row |
| Failed login | `auth.login_failed` | `AuthService.login_with_password` (locked-out and bad-credential branches both) |
| Registration | `auth.user_registered` | `AuthService.create_user` |
| Token create / revoke | `auth.token_created` / `auth.token_revoked` | `AuthService.create_token` / `revoke_token` |
| Handoff created | `handoff.created` | `HandoffService.create_handoff` |
| Export | `context.export` | `HandoffService.export` |
| Project deleted | `project.deleted` | `ContextService.delete_project` (new in Phase 16 — `DELETE /projects/{id}` was in PLAN's own route table since §14.1 but had never been wired up; closed as part of this phase, the same "schema-ready but unwired" pattern Phase 15 closed for Publish-for-MCP) |
| Authorization denial | `authz.denied` | `AuthService.authorize`, for **every** service that calls it (this is the one call every project-scoped method already goes through, so it is also the one place that guarantees no route can add a new denial path without being audited) |

Reading the log is owner-only (`Action.ADMIN`, the same bar as project settings and tokens):
`GET /projects/{id}/audit`, surfaced in the web app on the project's Activity page
(`apps/web/src/pages/ProjectActivity.tsx`'s `AuditLogCard`). Tested at the service level
(`tests/core/test_auth_service.py::test_audit_log_records_login_token_and_denial_events`,
`::test_delete_project_removes_it_and_is_admin_only`) and through real HTTP
(`tests/api/test_auth_hardening.py::test_audit_log_is_owner_only_and_records_events`,
`::test_delete_project_is_owner_only_and_then_gone`).

A deliberate FK-safety fix made during this work: `authz.denied` fires precisely when a project may
not exist at all (the "not visible" branch covers both "no such project" and "exists, but you can't
see it," on purpose, so a caller cannot tell them apart — PLAN §18.4). The audit row's `project_id`
column is a real foreign key, so writing the attempted id there would throw an `IntegrityError` for a
truly nonexistent project and turn a clean 404 into a crash. The fix records the attempted id in
`entity_id` (a plain column) instead, and leaves the FK-checked `project_id` column `NULL` for this
one event type — caught by `tests/core/test_auth_service.py::test_authorize_hides_projects_and_enforces_roles`
before it ever reached the API, since that test builds an `Actor` referencing a project the token was
never scoped to.

**(4) A `/security-review`-style pass over the code has no open high findings.** The new surface
area this phase added — refresh tokens, the audit log write path, `POST /auth/register`, `DELETE
/projects/{id}`, and the full CSP — was reviewed specifically for: secrets at rest (refresh tokens
are hashed, never logged — `domain/redact.py` also recognizes the `cbr_` prefix), authorization
(every new port method calls `authorize()` with the correct `Action`, `ADMIN` for delete and for
reading the audit log), and injection/FK safety (the `authz.denied` fix above). No high-severity
finding was left open. One **accepted, documented** medium-severity note: `POST /auth/register`
itself has no dedicated rate limit — `create_user` always succeeds for a valid, unused email before
the shared per-IP `login` rate limit is reached on the second step of that same request (registration
completes by immediately signing in through the existing rate-limited `login_with_password` path).
An attacker can therefore create a handful of unused accounts per IP per minute before the limit
engages; this is a resource-exhaustion nuisance, not an authorization or data-exposure issue, and
cloud registration is not yet deployed anywhere (Phase 19). Revisit if/when cloud mode ships.

## Reporting

This is a portfolio project with no production deployment; there is no user data to disclose a
vulnerability against. If you find something while reading the code, open an issue.
