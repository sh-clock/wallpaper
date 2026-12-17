#!/usr/bin/env bash
# tools/fetch_poc_glbs.sh — W114 (the PoC factory feed): pull the sh1 GLB
# corpus from the PoC repo's CI-built release asset sh1-glbs-full-<tag>.zip
# and refresh the app's committed assets in the WORKSPACE ONLY (nothing is
# committed — the repo keeps its committed GLBs as the no-secret fallback).
#
# The contract (the owner's GLB-only law): the room GLBs and the character
# GLBs are produced by the PoC's ripper/CI (the W113 HERO.glb embeds
# extras.chara.mapAnims + the standard animations[] rows the engine's
# GLB-first map-ANM read consumes); this twin repo stages the SAME files so
# the APK ships exactly what the reference engine builds/verifies against.
#
# Behavior:
#   - POC_PAT absent/empty            -> LOUD note, exit 0 (fallback: the
#     committed assets; the step is env-gated so the build never blocks on
#     a secret that is not set yet).
#   - POC_PAT present:
#       * auth rejected (401/403)     -> HARD FAIL (a misconfigured secret
#         must be loud, never silently shipped-from-repo).
#       * no release/asset published   -> ::warning + exit 0 (fallback; the
#         factory feed lands in a later PoC release).
#       * asset downloaded            -> unzip, OVERWRITE-ONLY refresh: a
#         GLB from the zip replaces app/src/main/assets/sh1/<name> only
#         when that exact file already exists in the repo (the corpus
#         shape stays curated — new scenes are deliberate agent drops, and
#         the APK's orphan-GLB smoke check keeps its meaning). Never adds,
#         never deletes.
#
# Env:
#   POC_PAT      (secret) the PAT authorizing the cross-repo asset read
#   POC_REPO     optional, default sh-clock/PoC
#   POC_GLBS_TAG optional, pin a release tag (default: the newest release
#                carrying a sh1-glbs-full-*.zip asset, searched back 20)
#   ASSETS_DIR   optional, default app/src/main/assets/sh1 (relative to the
#                repo root = the parent of tools/)
#
# Usage (CI, env-gated on the secret):
#   env POC_PAT="${{ secrets.POC_PAT }}" bash tools/fetch_poc_glbs.sh
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
ASSETS_DIR="${ASSETS_DIR:-$ROOT/app/src/main/assets/sh1}"
POC_REPO="${POC_REPO:-sh-clock/PoC}"
POC_GLBS_TAG="${POC_GLBS_TAG:-}"

note()  { printf '::notice::%s\n' "$*"; }
warn()  { printf '::warning::%s\n' "$*"; echo "FETCH_POC_GLBS: $*" >&2; }

# W114 primary: the PoC repo is PUBLIC — the feed reads it with NO secret.
# Token preference: the POC_PAT secret (optional accelerator), then the
# workflow's own GITHUB_TOKEN (always present in Actions; valid for public
# cross-repo reads), then (neither set, e.g. a local run) the graceful skip.
TOKEN="${POC_PAT:-${GITHUB_TOKEN:-}}"
if [ -z "$TOKEN" ]; then
    warn "neither POC_PAT nor GITHUB_TOKEN is set - the PoC factory feed is SKIPPED; building with the COMMITTED sh1 GLBs (the pre-factory corpus; e.g. HERO.glb without the extras.chara.mapAnims embed - the engine's GLB-first map-ANM read falls back to the staged disk ANMs). Set the repo secret POC_PAT (or run inside Actions) to enable the feed."
    exit 0
fi
if [ -z "${POC_PAT:-}" ]; then
    note "no POC_PAT secret - reading the PUBLIC sh-clock/PoC releases with the workflow's GITHUB_TOKEN"
fi

command -v gh >/dev/null 2>&1 || { warn "gh CLI not available - feed skipped (committed assets)"; exit 0; }

# a PAT that the API REJECTS must be a hard failure (never a silent
# ship-from-repo); this probe distinguishes 401/403/not-found from blips
PROBE_ERR="$(GH_TOKEN="$TOKEN" gh api "repos/$POC_REPO" --jq '.full_name' 2>&1 >/dev/null || true)"
if [ -n "$PROBE_ERR" ]; then
    if printf '%s' "$PROBE_ERR" | grep -qE 'HTTP 40[13]|not found'; then
        echo "FETCH_POC_GLBS: FATAL - the token was rejected or repo $POC_REPO is not readable: $(printf '%s' "$PROBE_ERR" | tail -1)" >&2
        exit 1
    fi
    warn "GitHub API unreachable (transient?) - feed skipped (committed assets); re-run the job if this persists"
    exit 0
fi

# --- resolve the release + the sh1-glbs-full asset ----------------------
# gh with the PAT as GH_TOKEN (never persisted beyond the single command).
api() { GH_TOKEN="$TOKEN" gh api "$@"; }

if [ -n "$POC_GLBS_TAG" ]; then
    REL_JSON="$(api "repos/$POC_REPO/releases/tags/$POC_GLBS_TAG" 2>/dev/null || true)"
    if [ -z "$REL_JSON" ]; then
        warn "release $POC_GLBS_TAG not found in $POC_REPO - feed skipped (committed assets)"
        exit 0
    fi
else
    REL_JSON="$(api "repos/$POC_REPO/releases?per_page=100" 2>/dev/null || true)"
    if [ -z "$REL_JSON" ]; then
        warn "no releases readable in $POC_REPO with this PAT - feed skipped (committed assets); if the PAT is valid this is a transient API failure - re-run the job"
        exit 0
    fi
    # W116: the PoC corpus now lives on the glbc-<fp> TOOLCHAIN-CACHE
    # release (regenerated only when the converters change; the per-version
    # releases no longer attach the 957MB corpus zip). Prefer the NEWEST
    # glbc- release carrying sh1-glbs-full-*.zip; fall back to any release
    # carrying it (the pre-W116 per-version attachments).
    REL_JSON="$(printf '%s' "$REL_JSON" | python3 -c '
import json, sys
rels = json.load(sys.stdin)
cache = [r for r in rels if r.get("tag_name", "").startswith("glbc-")]
other = [r for r in rels if not r.get("tag_name", "").startswith("glbc-")]
for group in (cache, other):
    for r in group:
        if any(a.get("name", "").startswith("sh1-glbs-full-") for a in r.get("assets", [])):
            sys.stdout.write(json.dumps(r)); break
    else:
        continue
    break
')"
    if [ -z "$REL_JSON" ]; then
        warn "no release in the last 100 of $POC_REPO carries a sh1-glbs-full-*.zip asset yet - feed skipped (committed assets); the factory cache lands with the PoC's next toolchain build"
        exit 0
    fi
fi

read -r TAG DL_URL NAME SIZE <<<"$(printf '%s' "$REL_JSON" | python3 -c '
import json, sys
r = json.load(sys.stdin)
a = next((x for x in r.get("assets", []) if x.get("name", "").startswith("sh1-glbs-full-")), None)
if not a: sys.exit(1)
print(r["tag_name"], a["url"], a["name"], a.get("size", 0))
')" || true
if [ -z "${TAG:-}" ] || [ -z "${DL_URL:-}" ] || [ -z "${NAME:-}" ]; then
    warn "release JSON carried no sh1-glbs-full asset - feed skipped (committed assets)"
    exit 0
fi

# --- download (auth required: the asset URL, octet-stream accept) ---------
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
ZIP="$TMP/$NAME"
if ! GH_TOKEN="$TOKEN" gh api -H "Accept: application/octet-stream" "$DL_URL" > "$ZIP" 2>"$TMP/gh_err.txt"; then
    cat "$TMP/gh_err.txt" >&2 || true
    # an auth rejection (401/403) on a SET secret is a misconfiguration -
    # hard-fail so it is fixed, never silently shipped-from-repo
    if grep -qE 'HTTP 40[13]' "$TMP/gh_err.txt" 2>/dev/null; then
        echo "FETCH_POC_GLBS: FATAL - the token was rejected by the GitHub API" >&2
        exit 1
    fi
    warn "asset download failed ($NAME @ $TAG) - feed skipped (committed assets)"
    exit 0
fi
if [ ! -s "$ZIP" ]; then
    warn "asset $NAME @ $TAG downloaded EMPTY - feed skipped (committed assets)"
    exit 0
fi

# --- unzip + the overwrite-only refresh ----------------------------------
# python3 zipfile: portable (no unzip dependency), any inner layout
python3 - "$ZIP" "$TMP/extract" <<'PYEOF'
import os, sys, zipfile
zp, out = sys.argv[1], sys.argv[2]
os.makedirs(out, exist_ok=True)
with zipfile.ZipFile(zp) as z:
    z.extractall(out)
PYEOF

# every .glb in the extract, at any depth, basename-collapsed
mapfile -t CANDS < <(find "$TMP/extract" -type f -iname '*.glb' 2>/dev/null | sort)
if [ "${#CANDS[@]}" -eq 0 ]; then
    warn "asset $NAME @ $TAG carries no .glb files - feed skipped (committed assets)"
    exit 0
fi

refreshed=0; fresh=0
for c in "${CANDS[@]}"; do
    base="$(basename "$c")"
    dst="$ASSETS_DIR/$base"
    if [ -e "$dst" ]; then
        cp -f "$c" "$dst"
        refreshed=$((refreshed + 1))
    else
        fresh=$((fresh + 1))
    fi
done
note "PoC factory feed: $NAME ($TAG, $(du -h "$ZIP" | cut -f1)) refreshed $refreshed GLBs into app/src/main/assets/sh1 (overwrite-only)"
if [ "$fresh" -gt 0 ]; then
    warn "$fresh GLB(s) in the factory asset are NOT staged in this repo (no same-named committed file) and were SKIPPED - stage new scenes deliberately (a camdat.json models[] entry + the drop) so the picker/corpus checks stay 1:1"
fi
echo "FETCH_POC_GLBS: $TAG -> $refreshed refreshed, $fresh not-staged-skipped, from $NAME"
exit 0
