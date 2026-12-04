#!/bin/bash
# extract_and_blit.sh — v10.1 Phase I: extract the STRICT CENTER-CROP
# presentation code (the crop statics + sh1_android_set_crop + and_blit)
# VERBATIM from the engine's Android surface backend into a header the
# desktop test compiles against.
#
# W67 note: the W66 core separation turned fog_poc.c into a 37-line unity
# stub that #includes the 24 sh1_*.c components; the Android surface
# backend (and_blit + the crop seam) now lives in sh1_main.c — the stub's
# LAST include — so that component is this extractor's DEFAULT source
# (real file, real recorded line numbers). A SRC that is itself a unity
# stub (or a pre-split monolith — no sh1_*.c includes) is also accepted:
# the stub is expanded to the concatenated TU text first (W68-v2, from
# a4's fix, hardened — see the guarded detection below); the stub's
# recorded line numbers are then TU-text-relative.
#
# Extraction is BRACE-COUNTED (not line-number based) so it stays valid
# as the source evolves; the generated header records the source lines
# for traceability. The desktop test therefore proves the REAL shipped
# code — never a re-implementation.
#
# usage: extract_and_blit.sh [src] [out] [legacy]
#   legacy = "legacy" extracts the v10.0-baseline math (and_clear_* +
#   and_blit) for the contrast assertions that prove the test battery
#   would have caught the v10.0 bugs. (The v10.0 functions no longer
#   exist anywhere in the tree — historical contrast reference only.)
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SRC="${1:-$ROOT/app/src/main/cpp/sh1_main.c}"
OUT="${2:-$ROOT/bench/and_blit_extracted.h}"
MODE="${3:-new}"
[ -f "$SRC" ] || { echo "missing source: $SRC" >&2; exit 1; }
SRCNAME="$(basename "$SRC")"

# W68-v2 (from a4's fix, hardened): if SRC is a unity STUB — #include
# lines for the sh1_*.c components and no and_blit of its own — extract
# from the concatenated TU text (the stub's components in include order,
# the split's own construction: cat(components) == the pre-split fog_poc.c,
# md5-proven at split time). The `! grep and_blit` guard is essential:
# sh1_main.c — the code carrier — ENDS with the gated
# `#include "sh1_hw_render.c"` (line 3961), which also matches the stub
# pattern; a4's unguarded variant misdetected sh1_main.c as a stub and
# then FATAL'd extracting from sh1_hw_render.c alone (empirically
# reproduced this session). A pre-split monolith (no sh1_*.c includes)
# and any component both extract directly.
if ! grep -q '^static void and_blit(' "$SRC" \
   && grep -q '^#include "sh1_[a-z0-9_]*\.c"' "$SRC"; then
  UNITY="$(mktemp)"
  trap 'rm -f "$UNITY"' EXIT
  STUBDIR="$(dirname "$SRC")"
  grep '^#include "sh1_[a-z0-9_]*\.c"' "$SRC" \
      | sed 's/^#include "//; s/"$//' \
      | while read -r comp; do cat "$STUBDIR/$comp"; done > "$UNITY"
  echo "unity stub detected: extracting from the concatenated TU text" >&2
  SRC="$UNITY"
fi

if [ "$MODE" = "legacy" ]; then
  # --- the v10.0 math: and_clear_8888 + and_clear_565 + and_blit -------
  awk '
    /^static void and_clear_8888/ { found = 1 }
    found {
      print
      n = gsub(/{/, "{");  d += n
      m = gsub(/}/, "}");  d -= m
      if (/^static void and_blit\(/) { infn = 1 }
      if (infn && /}/ && d <= 0) { exit }
    }
  ' "$SRC" > /tmp/and_blit_block.c
  START=$(grep -n "^static void and_clear_8888" "$SRC" | head -1 | cut -d: -f1)
  grep -q "static void and_blit" /tmp/and_blit_block.c \
    || { echo "FATAL: legacy and_blit not extracted" >&2; exit 1; }
  grep -q "xpos += xs;" /tmp/and_blit_block.c \
    || { echo "FATAL: legacy and_blit lost the split X step" >&2; exit 1; }
  END=$((START + $(wc -l < /tmp/and_blit_block.c) - 1))
  {
    echo "/* AUTO-EXTRACTED VERBATIM (LEGACY v10.0 math) from $SRCNAME — DO NOT EDIT."
    echo " * lines $START-$END — contrast reference only."
    echo " */"
    echo
    cat /tmp/and_blit_block.c
  } > "$OUT"
  echo "EXTRACTED (legacy): $OUT  [$SRCNAME:$START-$END, $(wc -l < /tmp/and_blit_block.c) lines]"
  exit 0
fi

# --- extraction 1: the crop presentation state (statics + setter) -----
awk '
  /^static volatile float g_and_crop_x/ { found = 1 }
  found {
    print
    n = gsub(/{/, "{");  d += n
    m = gsub(/}/, "}");  d -= m
    if (/^void sh1_android_set_crop\(/) { infn = 1 }
    if (infn && /}/ && d <= 0) { exit }
  }
' "$SRC" > /tmp/and_crop_block.c

# --- extraction 2: and_blit itself ------------------------------------
awk '
  /^static void and_blit\(LiveApp \*A, ANativeWindow_Buffer \*buf\) \{/ { found = 1 }
  found {
    print
    n = gsub(/{/, "{");  d += n
    m = gsub(/}/, "}");  d -= m
    if (d <= 0) { exit }
  }
' "$SRC" > /tmp/and_blit_block.c

# --- sanity: both blocks extracted, both signatures present ----------
grep -q "sh1_android_set_crop" /tmp/and_crop_block.c \
  || { echo "FATAL: crop setter not extracted" >&2; exit 1; }
grep -q "static void and_blit" /tmp/and_blit_block.c \
  || { echo "FATAL: and_blit not extracted" >&2; exit 1; }
grep -q "xpos += inc16;" /tmp/and_blit_block.c \
  || { echo "FATAL: and_blit lost the uniform X step" >&2; exit 1; }
grep -q "ypos += inc16;" /tmp/and_blit_block.c \
  || { echo "FATAL: and_blit lost the uniform Y step" >&2; exit 1; }

CROP_START=$(grep -n "^static volatile float g_and_crop_x" "$SRC" | head -1 | cut -d: -f1)
CROP_END=$((CROP_START + $(wc -l < /tmp/and_crop_block.c) - 1))
BLIT_START=$(grep -n "^static void and_blit(LiveApp \*A, ANativeWindow_Buffer \*buf) {" "$SRC" | head -1 | cut -d: -f1)
BLIT_END=$((BLIT_START + $(wc -l < /tmp/and_blit_block.c) - 1))

{
  echo "/* AUTO-EXTRACTED VERBATIM from $SRCNAME — DO NOT EDIT."
  echo " * crop state:   lines $CROP_START-$CROP_END"
  echo " * and_blit:     lines $BLIT_START-$BLIT_END"
  echo " * Regenerate: bench/extract_and_blit.sh"
  echo " */"
  echo
  cat /tmp/and_crop_block.c
  echo
  cat /tmp/and_blit_block.c
} > "$OUT"

echo "EXTRACTED: $OUT"
echo "  crop state:  $SRCNAME:$CROP_START-$CROP_END ($(wc -l < /tmp/and_crop_block.c) lines)"
echo "  and_blit:    $SRCNAME:$BLIT_START-$BLIT_END ($(wc -l < /tmp/and_blit_block.c) lines)"
