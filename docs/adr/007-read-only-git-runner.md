# ADR-007: Read-only, allowlisted, config-neutralized Git runner

- **Status:** Accepted, 2026-09-11
- **Plan refs:** §4.5, §11
- **Verification:** A10 in [assumptions.md](../research/assumptions.md), a canary test against a malicious repo config

## Context

ContextBridge inspects repositories on the developer's machine. Running `git` safely has two parts. First, there must be no shell and no argument injection. Second, and less obviously, the repository's own `.git/config` can make read-only commands **execute programs** through `core.fsmonitor`, external diff, textconv, and filter drivers. The Phase 1 canary test showed fsmonitor, external diff, and filter drivers firing during plain `git status` and `git diff`.

## Decision

1. `GitRunner` calls the `git` binary through `subprocess.run(argv, shell=False)`, with fixed command templates only. The only user-derived arguments are validated SHAs.
2. Every call is prefixed with:
   ```
   -c core.hooksPath=/dev/null -c core.fsmonitor=false -c diff.external= -c core.pager=cat -c log.showSignature=false --no-optional-locks
   ```
   `diff` and `log` also get `--no-ext-diff --no-textconv`.
3. **Filter drivers defined in the repository's own config** (`local` and `worktree` scopes) are neutralized per driver. The runner reads `git config --show-scope --get-regexp '^filter\..*\.(clean|smudge|process)$'` and adds `-c filter.<name>.clean= -c filter.<name>.smudge= -c filter.<name>.process= -c filter.<name>.required=false` for each such driver. The Phase 1 canary showed this is **necessary**: `git diff --numstat --no-ext-diff --no-textconv` still ran a repo-defined clean filter. It is also **sufficient**: nothing fired, and the output stayed correct. Drivers defined in the user's `global` or `system` config (for example `git-lfs`) are kept. They are software the user installed, and disabling them would make every LFS file appear modified.
4. The runner is read-only: no commit, checkout, fetch, or config writes. It uses a minimal environment, a 10 s timeout, and 1 MB output caps.
5. **In cloud mode the server never runs git.** The CLI collects a snapshot and uploads it, and the server recomputes the findings itself.

## Consequences

- Phase 10 must include the canary fixture as an automated test.
- Registering an untrusted repository is still discouraged in SECURITY.md, as defence in depth.
