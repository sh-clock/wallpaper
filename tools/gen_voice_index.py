#!/usr/bin/env python3
"""gen_voice_index.py — W155: emit glbs_chara/voice_index.json, the tiny
sfxId -> chara-GLB sidecar the engine's LAZY voice scan consults.

THE PROBLEM IT SOLVES (the owner's report): on boot the app scans ALL the
chara GLBs — "[audio] chara voices (corpus scan): glbs_chara/BAR.glb —
2/2 rows ... glbs_chara/SIBYL.glb — 203/203 rows ..." — parsing ~376 MB
of GLB JSON to register 617 voicelines, of which a given cutscene needs
only one speaker's set.  src/sh1_audio.c's corpus scan is now FILTERED:
a caller that knows its needed sfxIds (the cutscene arm's walk ids, the
room's events[] rows, the map-event machine's rows, the resolve/fire gap
laws) resolves each id through THIS index and opens only the chara GLB
the lines live in.  The GLBs themselves are NEVER re-written — the index
is a separate few-KB JSON beside them, and the runtime still works
without it (the full sweep is then the fallback, the pre-W155 law).

THE MAPPING LAW: every id the staged chara corpus carries, mapped to the
GLB basename (no ".glb") that embeds it.  Rows are read straight from
each GLB's extras.chara.voices[] (data-only rows included — a data-only
id maps to its GLB too, so the targeted scan finds nothing there and the
row stays data-only exactly as before).  A sfxId embedded by more than
one chara (4664 LISA+BLISA, 4665 LISA+TAR — byte-identical payloads,
verified md5) maps deterministically to the first stem in the dir's
sorted file order; the register is idempotent first-come either way.

USAGE:
  python3 tools/gen_voice_index.py                 # glbs_chara/ beside CWD
  python3 tools/gen_voice_index.py --glb-dir DIR   # any staged vintage
  python3 tools/gen_voice_index.py --stdout        # dump, no write

tools/ilm2gltf.py --all-chara emits the same file from its own emission
data at build time; THIS tool exists for already-staged vintages (and is
the reference form of the schema).
"""

import argparse
import json
import os
import struct
import sys

SCHEMA = "SH1X-VOICEINDEX"


def glb_json(path):
    """Read ONLY the JSON chunk of a .glb (the header + first chunk — the
    BIN payload after it can be tens of MB and is not needed here)."""
    with open(path, "rb") as f:
        head = f.read(20)
        if len(head) < 20 or head[0:4] != b"glTF":
            raise ValueError("not a glTF 2.0 binary: %s" % path)
        jlen = struct.unpack("<I", head[12:16])[0]
        if head[16:20] != b"JSON":
            raise ValueError("chunk 0 is not JSON: %s" % path)
        blob = f.read(jlen)
    return json.loads(blob.decode("utf-8", "replace"))


def voices_of(path):
    j = glb_json(path)
    scenes = j.get("scenes") or []
    idx = j.get("scene", 0) or 0
    scene = scenes[idx] if 0 <= idx < len(scenes) else None
    ex = (scene or {}).get("extras") or {}
    ch = ex.get("chara") or {}
    return ch.get("voices") or []


def build(glb_dir):
    index = {}
    nglb = 0
    for fn in sorted(os.listdir(glb_dir)):
        if not fn.endswith(".glb"):
            continue
        stem = fn[:-4]
        path = os.path.join(glb_dir, fn)
        rows = voices_of(path)
        nglb += 1
        for v in rows:
            sid = v.get("sfxId", 0)
            if not sid or sid in index:      # first stem in sorted order wins
                continue
            index[sid] = stem
    return {"schema": SCHEMA, "version": 1,
            "voices": {str(k): index[k] for k in sorted(index)}}, nglb


def main():
    ap = argparse.ArgumentParser(
        description="emit the W155 voice index (sfxId -> chara GLB "
                    "basename) beside a staged chara corpus")
    ap.add_argument("--glb-dir", default="glbs_chara",
                    help="the staged chara corpus dir (default glbs_chara)")
    ap.add_argument("--out", default="",
                    help="output path (default <glb-dir>/voice_index.json)")
    ap.add_argument("--stdout", action="store_true",
                    help="print the index, do not write it")
    args = ap.parse_args()
    if not os.path.isdir(args.glb_dir):
        print("FATAL: %s is not a directory" % args.glb_dir)
        return 2
    doc, nglb = build(args.glb_dir)
    n = len(doc["voices"])
    if args.stdout:
        print(json.dumps(doc, indent=1, sort_keys=True))
    else:
        out = args.out or os.path.join(args.glb_dir, "voice_index.json")
        with open(out, "w", encoding="utf-8") as f:
            json.dump(doc, f, indent=1, sort_keys=True)
            f.write("\n")
        print("voice index: %s — %d id(s) over %d GLB(s), %d bytes "
              "(the W155 lazy-scan sidecar; the GLBs untouched)"
              % (out, n, nglb, os.path.getsize(out)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
