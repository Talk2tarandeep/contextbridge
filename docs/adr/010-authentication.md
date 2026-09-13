# ADR-010: Authentication with a local one-time link, cookie JWT, and hashed API tokens

- **Status:** Accepted, 2026-09-11
- **Plan refs:** §18.3, §18.4, T8

## Context

A local server on `127.0.0.1` can be reached by any website the user visits, through CSRF or DNS rebinding. "Auto sign-in" would therefore expose the API to those sites. The CLI and MCP adapters need non-interactive credentials.

## Decision

- **Local web access:** `serve` prints a one-time login URL containing a 256-bit code. The code is single-use, valid for 5 minutes, and stored only as a hash. Exchanging it sets an 8-hour HS256 JWT in an **httpOnly, SameSite=Strict** cookie.
- **Local server hardening:** a TrustedHost allowlist, an `Origin` check on every mutating request, and strict CORS.
- **Cloud (Final Polish):** argon2id password hashing, account lockout, a 15-minute access JWT, and a 7-day rotating refresh token with reuse detection.
- **CLI and MCP:** `cbt_` API tokens with 256 bits of entropy. Only the SHA-256 hash is stored, and the token is shown once. MCP tokens must be project-scoped with `read` or `propose` permission, enforced by a database CHECK constraint.

## Consequences

- There is no password prompt in local mode, and the local API is still not open to other websites.
- Authentication logic lives in `AuthService`. Adapters only extract credentials from their transport.
