#!/usr/bin/env python3
"""w228_observer_session_gate.py — W228/C-2: the wallpaper's boot-era
observer (the F9 thumbnail + the F6 watchdog task) must stand down once
an editor preview session is live.

THE RACE (verified on the live source): beginEditorPreview sets
sEditorSession = true, stops and re-starts the engine — but keeps
sEngineStarted = true and NEVER bumps sBootGen. scheduleObserver's
in-task guards test only (gen == sBootGen.get() && sEngineStarted), so
an observer task scheduled by the wallpaper's boot (sleeping its 2 s)
passes BOTH guards during the session and:
  1. saveThumbnail snapshots the EDITOR preview's grabFrame() under the
     WALLPAPER's (scene, track) key — the F9 cache is poisoned;
  2. the F6 watchdog can reach fallbackToBundledScene, whose prefs write
     lands while restartEngine defers ("camtrack editor session active")
     — the persisted selection is clobbered with no restart.

THE FIX: both in-task guards also test sEditorSession (the schedule-time
guard already returns during a session — this closes the mid-sleep
window).

LAYERS:
  A. THE WIRING: both in-task guards carry the sEditorSession term
     (source check on the real service file).
  B. THE LAW (no behavior regression at the schedule boundary): the
     schedule-time guard unchanged; beginEditorPreview still never bumps
     sBootGen (the fix does NOT touch the boot-generation law).

Usage: python3 tools/tests/w228_observer_session_gate.py
Exit:  0 = PASS, 1 = FAIL.
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get("W228_REPO", os.path.abspath(os.path.join(HERE, "..", "..")))
SERVICE = os.path.join(REPO, "app/src/main/java/xyz/zedler/patrick/doodle/service/Sh1WallpaperService.java")

fails = []


def check(name, ok, note=""):
    print("  %s %s%s" % ("PASS" if ok else "FAIL", name,
                         (" — %s" % (note,)) if note else ""))
    if not ok:
        fails.append(name)


print("w228_observer_session_gate — the observer's editor-session stand-down")

with open(SERVICE, "r") as f:
    body = f.read()

# [A1] the first in-task guard (post-2s sleep) carries the session term
g1 = re.search(
    r"if \(gen != sBootGen\.get\(\) \|\| !sEngineStarted \|\| sEditorSession\) \{",
    body)
check("A1: the post-sleep guard carries || sEditorSession", g1 is not None)

# [A2] the F6 watchdog's second guard carries the session term
g2 = re.search(
    r"if \(gen != sBootGen\.get\(\) \|\| !sEngineStarted \|\| sEditorSession"
    r"\s*\n\s*\|\| !frameLooksBroken\(\)\) \{",
    body)
check("A2: the F6 second-look guard carries || sEditorSession", g2 is not None)

# [B1] the schedule-time guard unchanged (v9.7 form)
g3 = re.search(
    r"private static void scheduleObserver\(Context context, String glb, int track\) \{\s*"
    r"if \(sEditorSession\) \{\s*return;   // v9\.7",
    body, re.S)
check("B1: the schedule-time guard unchanged (the v9.7 form)", g3 is not None)

# [B2] beginEditorPreview still owns the session flag (no gen bump added)
b = body.find("public static void beginEditorPreview")
e = body.find("endEditorPreview", b)
seg = body[b:e]
check("B2: beginEditorPreview sets sEditorSession and adds NO sBootGen bump",
      "sEditorSession = true" in seg and "sBootGen" not in seg)

print()
if fails:
    print("w228_observer_session_gate: FAIL (%d)" % len(fails))
    sys.exit(1)
print("w228_observer_session_gate: PASS")
sys.exit(0)
