#!/usr/bin/env python3
"""w230_randomizer_session_gate.py — W230 (E4): the randomizer paths must
stand down while a Camtrack editor preview session is live.

THE BUG (verified on the live source): sEngineStarted stays TRUE during an
editor session (beginEditorPreview sets it), so every randomizer gate that
tested only !sEngineStarted passed mid-session — and randomizeScene writes
PREF.SH1_SCENE / PREF.SH1_TRACK while restartEngine defers ("camtrack
editor session active", v9.7), so endEditorPreview's deferred restart
booted the RANDOMIZED selection: the user's wallpaper was silently
replaced by a timer while they edited.

THE CALLER PATHS (all reach randomizeScene):
  1. the receiver's SETTINGS_CHANGED arm — the editor itself broadcasts it
     on save (CamtrackEditorActivity.saveNow) — checkScheduledRandomizer;
  2. the receiver's TIME_TICK / TIME_CHANGED / TIMEZONE_CHANGED arm —
     checkScheduledRandomizer;
  3. the 60 s interval tick (randomizerIntervalTick -> checkIntervalRandomizer);
  4. the receiver's SCREEN_OFF + RANDOM_LOCK arm — randomizeScene directly.
  (5. Sh1Engine.onVisibilityChanged(true) -> checkScheduledRandomizer —
     the same entry gate as 1/2 covers it.)

THE FIX: each caller-side gate re-checks sEditorSession (the earliest
gate), and randomizeScene's own entry guard re-checks it again right
before BOTH mutations (the prefs write AND the drawNext bag poll that
perturbs the randomizer bag sequence) — the W228/C-2 caller-plus-recheck
pattern (the scheduleObserver guards at :2445/:2474).

LAYERS:
  A. THE WIRING: all four caller gates + the randomizeScene re-check
     carry the sEditorSession term (source check on the real service file).
  B. THE LAW: the anchor-advancement writes (sh1_random_last_day /
     sh1_random_last_hour / sh1_random_next) and the PREF.SH1_SCENE /
     SH1_TRACK write stay intact — the randomization is DEFERRED to the
     first post-session tick, not deleted; restartEngine's own session
     deferral is unchanged.

Usage: python3 tools/tests/w230_randomizer_session_gate.py
Exit:  0 = PASS, 1 = FAIL.
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get("W230_REPO", os.path.abspath(os.path.join(HERE, "..", "..")))
SERVICE = os.path.join(REPO, "app/src/main/java/xyz/zedler/patrick/doodle/service/Sh1WallpaperService.java")

fails = []


def check(name, ok, note=""):
    print("  %s %s%s" % ("PASS" if ok else "FAIL", name,
                         (" — %s" % (note,)) if note else ""))
    if not ok:
        fails.append(name)


print("w230_randomizer_session_gate — the randomizer's editor-session stand-down")

with open(SERVICE, "r") as f:
    body = f.read()

# [A1] checkScheduledRandomizer's entry gate (paths 1, 2, 5) carries the term
csr = body.find("private void checkScheduledRandomizer")
csr_end = body.find("private void checkIntervalRandomizer")
seg1 = body[csr:csr_end]
g1 = ("if (mode == SH1.RANDOM_OFF || !sEngineStarted || sEditorSession) {"
      in seg1)
check("A1: checkScheduledRandomizer's gate carries || sEditorSession", g1)

# [A2] checkIntervalRandomizer's gate (path 3) carries the term
g2 = re.search(
    r"if \(mode == SH1\.RANDOM_INTERVAL && sEngineStarted && !sEditorSession\) \{",
    body)
check("A2: checkIntervalRandomizer's gate carries && !sEditorSession",
      g2 is not None)

# [A3] the SCREEN_OFF RANDOM_LOCK arm (path 4) carries the term
g3 = re.search(
    r"== SH1\.RANDOM_LOCK && sEngineStarted && !sEditorSession\) \{\s*"
    r"randomizeScene\(\);",
    body)
check("A3: the SCREEN_OFF RANDOM_LOCK arm carries && !sEditorSession",
      g3 is not None)

# [A4] randomizeScene re-checks the session BEFORE both mutations:
#      the guard must appear between the method's entry and BOTH the
#      drawNext bag poll and the PREF.SH1_SCENE write
r0 = body.find("private void randomizeScene()")
r_end = csr   # checkScheduledRandomizer follows randomizeScene
seg = body[r0:r_end]
guard_at = seg.find("if (sEditorSession) {")
prefs_write_at = seg.find("putInt(PREF.SH1_SCENE")
bag_poll_at = seg.find("drawNext(pool")
check("A4: randomizeScene's entry guard re-checks sEditorSession (at the write)",
      guard_at > 0 and seg[guard_at:guard_at + 200].find("return;") > 0)
check("A4b: the guard precedes the prefs write AND the bag poll",
      guard_at > 0 and prefs_write_at > guard_at and bag_poll_at > guard_at)

# [B1] the anchor writes survive (deferred, not deleted)
check("B1: the daily/hourly anchors still advance in checkScheduledRandomizer",
      "sh1_random_last_day" in body and "sh1_random_last_hour" in body)
check("B2: the interval schedule still advances in both interval paths",
      body.count('putLong("sh1_random_next"') >= 2)
check("B3: the pick write itself is intact",
      "putInt(PREF.SH1_SCENE, pick[0])" in body
      and "putInt(PREF.SH1_TRACK, pick[1])" in body)

# [B4] restartEngine's own session deferral unchanged (the v9.7 form)
b = body.find("private static void restartEngine")
e = body.find("private static void applyFreezeState")
seg = body[b:e]
check("B4: restartEngine still defers during a session (v9.7)",
      re.search(r"if \(sEditorSession\) \{\s*// v9\.7", seg) is not None
      or "restart deferred: camtrack editor session active" in seg)

print()
if fails:
    print("w230_randomizer_session_gate: FAIL (%d)" % len(fails))
    sys.exit(1)
print("w230_randomizer_session_gate: PASS")
sys.exit(0)
