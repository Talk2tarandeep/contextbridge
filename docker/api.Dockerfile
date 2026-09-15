# ContextBridge API (cloud mode, PLAN §19 Phase 19). Multi-stage: build a venv with only
# contextbridge-core + contextbridge-api (never cli/mcp-server - the API image never needs them,
# and `git` is deliberately not installed here either: cloud mode never runs `git` server-side,
# PLAN §11.2/R3 - the image that can't run it is a small extra guarantee on top of the code-level
# refusal in `GitService.sync`).
#
# Build from the repository root:
#   docker build -f docker/api.Dockerfile -t contextbridge-api .
# Run (see .env.example for every CB_*/CB_API_* variable a cloud deployment needs):
#   docker run --rm -p 8787:8787 --env-file .env contextbridge-api

FROM python:3.12-slim AS builder

WORKDIR /build
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1

COPY requirements/constraints.txt requirements/constraints.txt
COPY packages/core packages/core
COPY apps/api apps/api

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:${PATH}"
RUN pip install --no-cache-dir -c requirements/constraints.txt ./packages/core ./apps/api

FROM python:3.12-slim AS runtime

RUN groupadd --system contextbridge && useradd --system --gid contextbridge contextbridge
COPY --from=builder /opt/venv /opt/venv
ENV PATH="/opt/venv/bin:${PATH}" \
    CB_MODE=cloud \
    CB_API_HOST=0.0.0.0 \
    CB_API_PORT=8787

USER contextbridge
WORKDIR /app
EXPOSE 8787

# `manage.py serve` (not a bare uvicorn invocation) so cloud mode gets the same startup guards
# `make serve` gets locally - validate_production_settings refuses to boot with debug on,
# insecure cookies, or a non-HTTPS CB_API_PUBLIC_URL (PLAN §19 Phase 19 acceptance 4) - and the
# database is migrated automatically only in local mode, matching `migrate_database`'s own
# "cloud mode refuses to start on an outdated schema" rule: run `manage.py migrate` as a separate
# deploy step before starting this container in cloud mode.
CMD ["python", "-m", "contextbridge_api.manage", "serve"]
