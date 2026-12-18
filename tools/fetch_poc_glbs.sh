#!/usr/bin/env bash
# tools/fetch_poc_glbs.sh — W120-E1a: THE FACTORY FEED IS THE ONLY GLB SOURCE.
#
# The owner's law (the PoC's W115/W116 carried into this twin): HERO.glb and
# every other model is DYNAMICALLY built and CACHED through the sh-clock/PoC
# GLB factory (its CI glb-factory job: the pinned rip -> the converters ->
# sh1-glbs-full-<fp>.zip), never prebuilt-committed here. This repo's git
# tree carries ZERO .glb bytes (the 199-file staged corpus, ~723 MB, was
# removed from git in W120-E1a; see CUSTOM.md "W120-E1a addendum"). This
# feed stages the corpus into the build workspace at BUILD TIME so the APK
# still bundles the full scene corpus — only the git storage of prebuilt
# bytes is gone.
#
# The corpus selection law (W116): the corpus lives ONLY on the PoC's
# glbc-<fp> TOOLCHAIN-CACHE releases (rebuilt only when the converter
# fingerprint <fp> moves; the per-version releases carry no corpus zip).
# The feed selects the NEWEST glbc- release carrying a sh1-glbs-full-*.zip
# asset (max created_at, tie-broken by release id — never list order). The
# zip carries glbs_all/ (493 rooms) + glbs_chara/ (38 charas); this twin
# stages the curated subset listed in tools/glbc_manifest.txt (one basename
# per line — the staged corpus shape). A new scene is a deliberate drop:
# add the name to the manifest + the models[] entry to camdat.json. The
# staging is MANIFEST-EXACT: a stale staged .glb that left the manifest is
# pruned (a local workspace converges to exactly what CI stages).
#
# The failure law (W120-E1a): every staging failure is a LOUD HARD ERROR
# (exit 1) — an APK must NEVER build silently without its scene corpus.
# W114's overwrite-only refresh against the committed GLBs (the no-secret
# graceful skip) is retired together with the committed bytes: there is NO
# fallback.
#
# Modes:
#   default (stage)   bash tools/fetch_poc_glbs.sh [<assets-dir>]
#                     downloads + verifies + stages the corpus
#   --resolve         bash tools/fetch_poc_glbs.sh --resolve
#                     prints the newest glbc-<fp> fingerprint (one line,
#                     stdout only) for the CI bump job's corpus check;
#                     exit 2 = transient/unresolved (the bump defers the
#                     corpus decision to the next run — never red over a
#                     blip); exit 1 = hard config error (rejected token).
#
# Env:
#   POC_PAT        optional PAT (the repo secret; authenticates + lifts the
#                  anonymous rate limit). The PoC repo is PUBLIC — anonymous
#                  reads work for local runs.
#   GITHUB_TOKEN   the Actions token (public cross-repo reads) — always
#                  present in CI; POC_PAT wins when both are set.
#   POC_REPO       default sh-clock/PoC
#   POC_GLBS_TAG   pin a glbc-<fp> tag (rollback knob; default: newest)
#   POC_GLBS_ZIP   stage from a local sh1-glbs-full-<fp>.zip instead of
#                  the API (offline/dev fast path; still fully verified)
#   ASSETS_DIR     default app/src/main/assets/sh1 (a positional
#                  <assets-dir> argument wins over the env)
#
# Usage:
#   CI (the three consuming jobs — anim-gate, unit-tests, build):
#     env POC_PAT="${{ secrets.POC_PAT }}" GITHUB_TOKEN="${{ secrets.GITHUB_TOKEN }}" \
#       bash tools/fetch_poc_glbs.sh
#   local (one command — scripts/fetch_poc_glbs.sh <dir> forwards here):
#     bash scripts/fetch_poc_glbs.sh            # stages the default dir
#     bash scripts/fetch_poc_glbs.sh <dir>      # stages <dir>
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
MANIFEST="$ROOT/tools/glbc_manifest.txt"

MODE="stage"
ASSETS_DIR="${ASSETS_DIR:-$ROOT/app/src/main/assets/sh1}"
if [ "$#" -ge 1 ]; then
    if [ "$1" = "--resolve" ]; then
        MODE="resolve"
        shift
    else
        ASSETS_DIR="$1"
        shift
    fi
fi
POC_REPO="${POC_REPO:-sh-clock/PoC}"
POC_GLBS_TAG="${POC_GLBS_TAG:-}"
POC_GLBS_ZIP="${POC_GLBS_ZIP:-}"
TOKEN="${POC_PAT:-${GITHUB_TOKEN:-}}"

note()   { printf '::notice::%s\n' "$*"; }
warn()   { printf '::warning::%s\n' "$*"; echo "FETCH_POC_GLBS: $*" >&2; }
fatal()  { printf '::error::%s\n' "$*"; echo "FETCH_POC_GLBS: FATAL - $*" >&2; exit 1; }

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

# --- GitHub API helper (curl only — no gh dependency: the feed must run on a
# --- bare laptop as the documented one-command local fetch). Writes the
# --- body to <outfile>, prints the HTTP code.
api_get() {
    local url="$1" out="$2" code
    if [ -n "$TOKEN" ]; then
        code="$(curl -sS -m 60 --retry 3 --retry-delay 2 -o "$out" -w '%{http_code}' \
            -H "Authorization: Bearer $TOKEN" \
            -H "Accept: application/vnd.github+json" "$url")" || code="000"
    else
        code="$(curl -sS -m 60 --retry 3 --retry-delay 2 -o "$out" -w '%{http_code}' \
            -H "Accept: application/vnd.github+json" "$url")" || code="000"
    fi
    printf '%s' "$code"
}

# --- an API auth rejection (401/403) is loud: a SET token that the API
# --- rejects is a misconfiguration, never a silent ship-from-nothing.
auth_reject() {
    local code="$1"
    if [ -n "$TOKEN" ]; then
        fatal "the GitHub API rejected the token (HTTP $code) reading $POC_REPO - fix the POC_PAT/GITHUB_TOKEN configuration (never ship an APK from a misconfigured feed)"
    fi
    if [ "$MODE" = "resolve" ]; then
        warn "anonymous API read rejected (HTTP $code - rate limit?) - corpus unresolved this run, deferring; set POC_PAT for authenticated reads"
        exit 2
    fi
    fatal "anonymous API read rejected (HTTP $code - rate limit?) - set POC_PAT and re-run (a feed failure is always fatal; never ship an APK without assets)"
}

# --- resolve the corpus source; prints "TAG ASSET_NAME ASSET_API ASSET_BROWSER ASSET_SIZE"
# --- (a local zip emits empty URLs + the on-disk size).
resolve_selection() {
    if [ -n "$POC_GLBS_ZIP" ]; then
        [ -f "$POC_GLBS_ZIP" ] || fatal "POC_GLBS_ZIP=$POC_GLBS_ZIP does not exist"
        local base stem size
        base="$(basename "$POC_GLBS_ZIP")"
        stem="${base%.zip}"              # sh1-glbs-full-<fp>
        stem="${stem#sh1-glbs-full-}"     # <fp>
        size="$(stat -c '%s' "$POC_GLBS_ZIP")"
        case "$base" in
            sh1-glbs-full-*.zip) ;;
            *) fatal "POC_GLBS_ZIP must be named sh1-glbs-full-<fp>.zip (got $base)" ;;
        esac
        printf 'glbc-%s %s LOCAL LOCAL %s\n' "$stem" "$base" "$size"
        return 0
    fi

    if [ -n "$POC_GLBS_TAG" ]; then
        local body code
        body="$TMP/rel_pin.json"
        code="$(api_get "https://api.github.com/repos/$POC_REPO/releases/tags/$POC_GLBS_TAG" "$body")"
        [ "$code" = "200" ] || fatal "pinned POC_GLBS_TAG=$POC_GLBS_TAG not readable in $POC_REPO (HTTP $code) - a pinned corpus that does not exist is a configuration error (never ship an APK without assets)"
        python3 - "$body" <<'PYEOF'
import json, sys
r = json.load(open(sys.argv[1], encoding='utf-8'))
tag = r.get('tag_name') or ''
a = next((x for x in r.get('assets', [])
          if (x.get('name') or '').startswith('sh1-glbs-full-')), None)
if not tag.startswith('glbc-') or a is None:
    sys.exit(3)   # no candidate on the pinned release (not a hard error)
print(tag, a['name'], a['url'], a.get('browser_download_url') or '',
      a.get('size') or 0)
PYEOF
        return 0
    fi

    # default: the NEWEST glbc- release carrying sh1-glbs-full-*.zip. The
    # release list pages are concatenated as JSON ARRAYS and merged in the
    # selector (glbc- cache releases are pruned to the newest 2 by the PoC's
    # hygiene, so page 1 carries them; 3 pages future-proof the walk).
    local page code body merged=()
    for page in 1 2 3; do
        body="$TMP/rels_$page.json"
        code="$(api_get "https://api.github.com/repos/$POC_REPO/releases?per_page=100&page=$page" "$body")"
        if [ "$code" = "401" ] || [ "$code" = "403" ]; then
            auth_reject "$code"
        fi
        if [ "$code" != "200" ]; then
            if [ "$MODE" = "resolve" ]; then
                warn "GitHub API unreachable (HTTP $code reading $POC_REPO releases) - corpus unresolved this run, deferring"
                exit 2
            fi
            fatal "GitHub API unreachable (HTTP $code reading $POC_REPO releases) - the corpus cannot be fetched; re-run the job (never ship an APK without assets)"
        fi
        merged+=("$body")
        # stop at an empty page (the list ended)
        if ! [ -s "$body" ]; then break; fi
        if python3 -c 'import json,sys; sys.exit(0 if json.load(open(sys.argv[1]))==[] else 1)' "$body" 2>/dev/null; then
            break
        fi
    done
    python3 - "${merged[@]}" <<'PYEOF'
import json, sys
rels = []
for p in sys.argv[1:]:
    try:
        page = json.load(open(p, encoding='utf-8'))
        if isinstance(page, list):
            rels.extend(page)
    except Exception:
        pass
cands = []
for r in rels:
    tag = r.get('tag_name') or ''
    if not tag.startswith('glbc-'):
        continue  # W116 law: the corpus lives ONLY on glbc- cache releases
    a = next((x for x in r.get('assets', [])
              if (x.get('name') or '').startswith('sh1-glbs-full-')), None)
    if a is None:
        continue
    cands.append((r.get('created_at') or '', r.get('id') or 0, tag, a))
if not cands:
    sys.exit(3)   # no candidate (not a hard error)
# the NEWEST glbc- release: max created_at, tie-broken by release id —
# never list order (equal timestamps do occur)
cands.sort()
_, _, tag, a = cands[-1]
print(tag, a['name'], a['url'], a.get('browser_download_url') or '',
      a.get('size') or 0)
PYEOF
    return 0
}

# resolve_selection runs in a COMMAND SUBSTITUTION - its exit codes must
# be re-interpreted OUTSIDE the subshell: 1 = a hard config error (its
# FATAL message is already on stderr), 2 = a transient defer (resolve
# mode), 3 = no candidate found.
SEL_RC=0
SEL="$(resolve_selection)" || SEL_RC=$?
if [ "$SEL_RC" -eq 1 ]; then
    exit 1   # hard configuration error - already messaged by the selector
fi
if [ "$SEL_RC" -eq 2 ]; then
    if [ "$MODE" = "resolve" ]; then
        exit 2   # transient defer - already warned by the selector
    fi
    exit 1   # a stage-mode transient is fatal - already messaged
fi
if [ -z "$SEL" ] || [ "$SEL_RC" -ne 0 ]; then
    # the selector found no candidate (rc 3, or an empty selection)
    if [ -n "$POC_GLBS_TAG" ]; then
        fatal "release $POC_GLBS_TAG carries no sh1-glbs-full-*.zip asset - a pinned corpus without the zip is a configuration error"
    fi
    if [ "$MODE" = "resolve" ]; then
        warn "no glbc- release in $POC_REPO carries a sh1-glbs-full-*.zip asset yet - corpus unresolved this run, deferring"
        exit 2
    fi
    fatal "no glbc- release in $POC_REPO carries a sh1-glbs-full-*.zip asset - the PoC factory has not published a corpus; an APK without assets must never build"
fi
read -r TAG ASSET_NAME ASSET_API ASSET_BROWSER ASSET_SIZE <<<"$SEL"
FP="${TAG#glbc-}"

if [ "$MODE" = "resolve" ]; then
    # the contract: stdout carries EXACTLY ONE line (the fingerprint; the
    # CI bump job captures it) — annotations/diagnostics go to stderr here
    # and after the fp is never printed below it
    note "newest factory corpus: $TAG ($ASSET_NAME)" >&2
    printf '%s\n' "$FP"
    exit 0
fi

# --------------------------------------------------------------- staging --
# a staged corpus with no manifest is a bug, not a state
[ -f "$MANIFEST" ] || fatal "tools/glbc_manifest.txt is missing - the staging list IS the corpus shape (never stage uncurated)"
[ -d "$ASSETS_DIR" ] || fatal "assets dir $ASSETS_DIR does not exist - stage into the app's asset tree (the loader reads assets/sh1/*)"

ZIP="$TMP/corpus.zip"
if [ "$ASSET_API" != "LOCAL" ]; then
    # two-step download: the API/redirect hop carries the auth, the signed
    # blob URL carries none (forwarding an Authorization header cross-host
    # breaks the signed URL). Anonymous reads use the browser_download_url
    # of the PUBLIC repo directly.
    DL_URL="$ASSET_API"
    if [ -z "$TOKEN" ]; then
        DL_URL="${ASSET_BROWSER:-$ASSET_API}"
    fi
    REDIR=""
    if [ -n "$TOKEN" ]; then
        REDIR="$(curl -sS -m 30 --retry 3 --retry-delay 2 -o /dev/null -w '%{redirect_url}' \
            -H "Authorization: Bearer $TOKEN" -H 'Accept: application/octet-stream' \
            "$DL_URL" 2>/dev/null || true)"
    fi
    FETCH_URL="${REDIR:-$DL_URL}"
    CODE="$(curl -sS -m 900 --retry 3 --retry-delay 5 -L -o "$ZIP" -w '%{http_code}' "$FETCH_URL")" || CODE="000"
    [ "$CODE" = "200" ] || fatal "corpus download failed (HTTP $CODE fetching $ASSET_NAME @ $TAG) - never ship an APK without assets; re-run the job"
    [ -s "$ZIP" ] || fatal "corpus download EMPTY ($ASSET_NAME @ $TAG)"
    SIZE_ON_DISK="$(stat -c '%s' "$ZIP")"
    if [ "$ASSET_SIZE" -gt 0 ] && [ "$SIZE_ON_DISK" != "$ASSET_SIZE" ]; then
        fatal "corpus zip truncated: downloaded $SIZE_ON_DISK bytes, the release asset is $ASSET_SIZE - never ship an APK from a partial corpus"
    fi
else
    # the local-zip fast path
    ZIP="$(cd "$(dirname "$POC_GLBS_ZIP")" && pwd)/$(basename "$POC_GLBS_ZIP")"
    note "using the local corpus zip $(basename "$ZIP") (fingerprint $FP)"
fi

# --- verify + stage: ONE python pass (zip parse, manifest coverage, camdat
# --- superset, per-member CRC on extraction, staged-count proof)
python3 - "$ZIP" "$MANIFEST" "$ASSETS_DIR" "$TAG" <<'PYEOF'
import json, os, sys, zipfile

zip_path, manifest_path, assets_dir, tag = sys.argv[1:5]

def fatal(msg):
    print('::error::%s' % msg)
    print('FETCH_POC_GLBS: FATAL - %s' % msg, file=sys.stderr)
    sys.exit(1)

names = [n.strip() for n in open(manifest_path, encoding='utf-8')
         if n.strip() and not n.startswith('#')]
if not names:
    fatal('tools/glbc_manifest.txt lists no GLBs - an empty corpus never ships')
dupes = sorted({n for n in names if names.count(n) > 1})
if dupes:
    fatal('manifest lists duplicate names: %s' % dupes)

try:
    z = zipfile.ZipFile(zip_path)
except Exception as e:
    fatal('the corpus zip is not a valid zip (%s)' % e)
members = z.namelist()
if not members:
    fatal('the corpus zip carries no files')

# basename-collapsed member map (the zip layout is glbs_all/ + glbs_chara/)
by_base = {}
for m in members:
    if m.lower().endswith('.glb'):
        by_base.setdefault(m.rsplit('/', 1)[-1], []).append(m)

missing = [n for n in names if n not in by_base]
if missing:
    fatal('%d manifest GLB(s) NOT in the factory corpus %s: %s - the factory retired/renamed them; curate the manifest deliberately' % (
        len(missing), tag, ', '.join(sorted(missing)[:12])))
ambiguous = {b for b, m in by_base.items() if len(m) > 1 and b in set(names)}
if ambiguous:
    fatal('ambiguous manifest names (multiple zip members): %s' % sorted(ambiguous))

# camdat.json models[] must be covered by the manifest (a picker scene the
# APK would otherwise ship GLB-less)
camdat = os.path.join(assets_dir, 'camdat.json')
if os.path.isfile(camdat):
    try:
        files = {m['file'] for m in json.load(open(camdat, encoding='utf-8'))['models']}
    except Exception as e:
        fatal('camdat.json unreadable while staging the corpus: %s' % e)
    not_listed = sorted(files - set(names))
    if not_listed:
        fatal('camdat models[] not covered by tools/glbc_manifest.txt (picker scenes that would ship GLB-less): %s' % not_listed)

# .ANM companions: their .glb twins SHOULD ride the corpus - warn (the
# HB_BASE/HB_M0S00 ANMs are the documented map-ANM-only exceptions)
anms = sorted(f for f in os.listdir(assets_dir) if f.upper().endswith('.ANM'))
twinless = [a[:-4] + '.glb' for a in anms if (a[:-4] + '.glb') not in set(names)]
if twinless:
    print('::warning::staged .ANM companion(s) without a manifest .glb twin: %s (deliberate? the map-ANM-only class)' % twinless)

staged = 0
total = 0
for n in names:
    data = z.read(by_base[n][0])   # zipfile.read validates the CRC per member
    if not data:
        fatal('staged %s extracted EMPTY from the corpus zip' % n)
    dst = os.path.join(assets_dir, n)
    with open(dst, 'wb') as fh:
        fh.write(data)
    os.chmod(dst, 0o644)
    staged += 1
    total += len(data)
if staged != len(names):
    fatal('staged %d of %d manifest GLBs - the corpus must stage exactly the manifest' % (staged, len(names)))

# the prune: a .glb in the assets dir that is NOT in the manifest is stale
# (an old feed run / a removed scene) - the staged corpus must be manifest-
# EXACT so the APK's orphan-GLB check keeps its meaning on every workspace
pruned = sorted(f for f in os.listdir(assets_dir)
                if f.lower().endswith('.glb') and f not in set(names))
for f in pruned:
    os.remove(os.path.join(assets_dir, f))
if pruned:
    print('::notice::pruned %d stale staged GLB(s) not in the manifest: %s' % (
        len(pruned), ', '.join(pruned[:12])))
    print('FETCH_POC_GLBS: pruned %d stale staged GLB(s): %s' % (
        len(pruned), ', '.join(pruned)))

print('::notice::factory feed %s: staged %d GLBs (%.1f MB) into %s (per-member CRC verified)' % (
    tag, staged, total / 1048576.0, assets_dir))
print('FETCH_POC_GLBS: %s -> %d GLBs staged (%.1f MB) into %s' % (
    tag, staged, total / 1048576.0, assets_dir))
PYEOF

note "corpus $TAG staged into $ASSETS_DIR - the gradle asset merge bundles it into the APK"
echo "FETCH_POC_GLBS: OK - $TAG staged"
exit 0
