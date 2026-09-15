#!/bin/sh
# Migrate-then-serve, baked into the image's own CMD rather than left to whatever shell-quoting
# a host's YAML config supports (a Render Blueprint `dockerCommand` string doesn't get real shell
# `&&`/quote parsing - confirmed live, it tries to exec the whole string as one literal command
# name and fails with "not found"). Every real run of this image needs a working CB_DATABASE_URL
# anyway (cloud mode has no SQLite fallback), so requiring one for `docker run` too is consistent,
# not a new requirement. `exec` replaces this shell with the server process so it stays PID 1 and
# receives signals directly (correct container shutdown behavior).
set -e
python -m contextbridge_api.manage migrate
exec python -m contextbridge_api.manage serve
