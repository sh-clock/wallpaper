#!/usr/bin/env bash
# tools/fetch_poc_glbs.sh — W120 (the dynamic-builds law): stage the sh1 GLB
# corpus the APK ships FROM THE GLB FACTORY FEED at build time. The repo
# carries NO prebuilt GLB bytes (the owner's verdict: every model — HERO.glb
# and all rooms/chara — is DYNAMICALLY built and CACHED by the PoC factory,
# never stored in this git). The curated corpus SHAPE lives in
# tools/sh1_glb_manifest.txt (the names); the BYTES come from the feed.
#
# THE FEED (the W116 toolchain-cache law): the PoC's CI builds the whole
# corpus (493 room GLBs + 38 chara GLBs) from the rip inputs, keyed by a
# tool fingerprint, and publishes it as the release glbc-<fp> carrying the
# asset sh1-glbs-full-<fp>.zip. This script ALWAYS resolves the NEWEST
# glbc- release carrying the asset (falling back to any release carrying
# it — the pre-W116 per-version attachments — only when no glbc- release
# does). Hygiene keeps the newest 2 glbc- releases on the PoC side.
#
# Behavior (W120: there is NO committed fallback anymore — the no-feed
# path is a HARD ERROR, never silent):
#   --tag-only    resolve the feed WITHOUT downloading: print the release
#                 tag (glbc-<fp>) the corpus WOULD come from; exit 1 loud
#                 if no feed release/asset exists (the version-bump job's
#                 fingerprint probe uses this mode).
#   default       download sh1-glbs-full-<fp>.zip, extract, and stage EVERY
#                 manifest name into ASSETS_DIR (exact sync: overwrite
#                 + prune non-manifest .glb). A manifest name missing from
#                 the factory corpus = HARD FAIL (exit 1, loud).
#
# Env:
#   POC_PAT        optional secret/accelerator (higher rate limit); the
#                  PoC repo is PUBLIC so an anonymous read works too
#                  (GITHUB_TOKEN in Actions, nothing needed locally).
#   POC_REPO       optional, default sh-clock/PoC
#   POC_GLBS_TAG   optional, pin a release tag (default: the newest glbc-)
#   ASSETS_DIR     optional, default app/src/main/assets/sh1 (relative to
#                  the repo root = the parent of tools/)
#   MANIFEST       optional, default tools/sh1_glb_manifest.txt
#
# Usage (CI + local dev, one command):
#   bash tools/fetch_poc_glbs.sh                # stage the full corpus
#   bash tools/fetch_poc_glbs.sh --tag-only     # print the feed tag only
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
ASSETS_DIR="${ASSETS_DIR:-$ROOT/app/src/main/assets/sh1}"
MANIFEST="${MANIFEST:-$ROOT/tools/sh1_glb_manifest.txt}"
POC_REPO="${POC_REPO:-sh-clock/PoC}"
POC_GLBS_TAG="${POC_GLBS_TAG:-}"
TAG_ONLY=0
[ "${1:-}" = "--tag-only" ] && TAG_ONLY=1

note() { printf '::notice::%s\n' "$*"; }
die()  { printf '::error::%s\n' "$*" >&2; echo "FETCH_POC_GLBS: FATAL - $*" >&2; exit 1; }

[ -s "$MANIFEST" ] || die "manifest $MANIFEST missing/empty — the corpus shape (the curated GLB name list) must be committed; without it nothing can be staged (there are NO committed GLB bytes to fall back to — the W120 law)."
mapfile -t NAMES < <(grep -v '^\s*$\|^#' "$MANIFEST" | sort -u)
[ "${#NAMES[@]}" -gt 0 ] || die "manifest $MANIFEST carries no names"

TOKEN="${POC_PAT:-${GITHUB_TOKEN:-}}"
AUTH=()
[ -n "$TOKEN" ] && AUTH=(-H "Authorization: Bearer $TOKEN")

# --- resolve the release + the sh1-glbs-full asset ----------------------
# W116 law: prefer the NEWEST glbc- toolchain-cache release carrying the
# asset; fall back to any release carrying it (the pre-W116 attachments).
# The releases list is newest-first, so the first hit in each group is it.
if [ -n "$POC_GLBS_TAG" ]; then
    REL_JSON="$(curl -sSf --max-time 60 "${AUTH[@]}" \
        -H "Accept: application/vnd.github+json" \
        -H "X-GitHub-Api-Version: 2022-11-28" \
        -H "User-Agent: sh1-twin-ci" \
        "https://api.github.com/repos/$POC_REPO/releases/tags/$POC_GLBS_TAG" \
        || die "pinned release $POC_GLBS_TAG not found in $POC_REPO")"
    [ -n "$REL_JSON" ] || die "release $POC_GLBS_TAG not readable in $POC_REPO"
else
    REL_JSON="$(curl -sSf --max-time 60 "${AUTH[@]}" \
        -H "Accept: application/vnd.github+json" \
        -H "X-GitHub-Api-Version: 2022-11-28" \
        -H "User-Agent: sh1-twin-ci" \
        "https://api.github.com/repos/$POC_REPO/releases?per_page=100" \
        || die "GitHub API unreachable (releases of $POC_REPO) — the factory feed is REQUIRED (no committed GLBs exist to fall back to). Re-run the job.")"
fi

read -r TAG DL_URL NAME SIZE <<<"$(printf '%s' "$REL_JSON" | python3 -c '
import json, sys
r = json.load(sys.stdin)
rels = r if isinstance(r, list) else [r]
cache = [x for x in rels if str(x.get("tag_name", "")).startswith("glbc-")]
other = [x for x in rels if not str(x.get("tag_name", "")).startswith("glbc-")]
pick = None
for group in (cache, other):
    for x in group:
        a = next((y for y in x.get("assets", [])
                  if str(y.get("name", "")).startswith("sh1-glbs-full-")), None)
        if a:
            pick = (x, a); break
    if pick: break
if not pick: sys.exit(1)
r, a = pick
print(r["tag_name"], a.get("browser_download_url") or a["url"], a["name"], a.get("size", 0))
' )" || die "no release in the last 100 of $POC_REPO carries a sh1-glbs-full-*.zip asset — the factory feed is REQUIRED (no committed GLBs exist to fall back to, the W120 law). Publish/verify the PoC glbc- release."

[ -n "$TAG" ] && [ -n "$DL_URL" ] && [ -n "$NAME" ] || die "release JSON carried no sh1-glbs-full asset"

if [ "$TAG_ONLY" = "1" ]; then
    echo "$TAG"
    exit 0
fi

# --- download --------------------------------------------------------------
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
ZIP="$TMP/$NAME"
if ! curl -sSfL --max-time 1800 --retry 3 \
        -H "Accept: application/octet-stream" \
        -H "User-Agent: sh1-twin-ci" \
        "$DL_URL" -o "$ZIP"; then
    die "asset download failed ($NAME @ $TAG) — the factory feed is REQUIRED (no committed GLBs exist to fall back to). Re-run the job."
fi
[ -s "$ZIP" ] || die "asset $NAME @ $TAG downloaded EMPTY — the factory feed is REQUIRED."

# --- extract + exact-manifest staging -------------------------------------
python3 - "$ZIP" "$TMP/extract" <<'PYEOF'
import os, sys, zipfile
zp, out = sys.argv[1], sys.argv[2]
os.makedirs(out, exist_ok=True)
with zipfile.ZipFile(zp) as z:
    z.extractall(out)
PYEOF

# every .glb in the extract, at any depth, basename-collapsed
declare -A SRC=()
while IFS= read -r -d '' c; do
    SRC["$(basename "$c")"]="$c"
done < <(find "$TMP/extract" -type f -iname '*.glb' -print0 2>/dev/null)

mkdir -p "$ASSETS_DIR"
staged=0; missing=0
for n in "${NAMES[@]}"; do
    if [ -n "${SRC[$n]:-}" ]; then
        cp -f "${SRC[$n]}" "$ASSETS_DIR/$n"
        staged=$((staged + 1))
    else
        echo "FETCH_POC_GLBS: manifest name $n is NOT in the factory corpus $TAG" >&2
        missing=$((missing + 1))
    fi
done
[ "$missing" -eq 0 ] || die "$missing manifest GLB(s) missing from the factory corpus $TAG — the corpus and the curated shape have drifted; reconcile tools/sh1_glb_manifest.txt with the factory manifest deliberately."

# the corpus shape stays curated: prune non-manifest .glb (exact sync)
pruned=0
declare -A NAMESET=()
for n in "${NAMES[@]}"; do NAMESET["$n"]=1; done
while IFS= read -r -d '' old; do
    base="$(basename "$old")"
    if [ -z "${NAMESET[$base]:-}" ]; then rm -f "$old"; pruned=$((pruned + 1)); fi
done < <(find "$ASSETS_DIR" -maxdepth 1 -type f -iname '*.glb' -print0 2>/dev/null)

note "PoC factory feed: $NAME ($TAG, $(du -h "$ZIP" | cut -f1)) staged $staged GLBs into $ASSETS_DIR (manifest-exact; $pruned pruned)"
echo "FETCH_POC_GLBS: $TAG -> $staged staged, $missing missing, $pruned pruned, from $NAME"
exit 0
