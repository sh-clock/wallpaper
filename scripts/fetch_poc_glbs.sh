#!/usr/bin/env bash
# scripts/fetch_poc_glbs.sh <dir> — W120-E1a: the ONE-COMMAND local corpus
# fetch. The repo carries NO prebuilt GLB bytes in git (the owner's factory
# law); the scene corpus comes from the sh-clock/PoC GLB factory's
# glbc-<fp> toolchain-cache release (sh1-glbs-full-<fp>.zip). This wrapper
# forwards to tools/fetch_poc_glbs.sh — the same feed CI runs — so a local
# workspace is byte-identical to the CI build workspace.
#
# Usage:
#   bash scripts/fetch_poc_glbs.sh                       # -> app/src/main/assets/sh1
#   bash scripts/fetch_poc_glbs.sh <dir>                 # -> <dir>
#   POC_PAT=<token> bash scripts/fetch_poc_glbs.sh       # authenticated (rate-limit-free)
#   POC_GLBS_ZIP=~/sh1-glbs-full-<fp>.zip bash scripts/fetch_poc_glbs.sh
#                                                        # stage from an
#                                                        # already-downloaded zip
#
# The PoC repo is PUBLIC, so an anonymous local run works (rate-limited);
# export POC_PAT (any PAT with public read, e.g. `gh auth token`) to lift
# the limit. EVERY failure is a loud hard error — there is no fallback.
set -euo pipefail
DIR="${1:-app/src/main/assets/sh1}"
exec bash "$(cd "$(dirname "$0")/.." && pwd)/tools/fetch_poc_glbs.sh" "$DIR"
