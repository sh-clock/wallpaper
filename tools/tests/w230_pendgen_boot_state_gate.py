#!/usr/bin/env python3
"""w230_pendgen_boot_state_gate.py — W230 (E5): every native boot that
follows an editor-driven stop must re-assert the ENGINE's own boot
playback state (playing at 1x) through the pending-slot seams, so a
pause/rate posted into a stop->start gap can never be applied by a
freshly booted engine against the boot's declared state.

THE RACE (verified on the live source): the editor's pause/rate pending
slots (g_and_paused / g_and_rate, sh1_android_glue.c:177-193) are
process-static and NOT generation-tagged — nothing clears them on
stop()/start() (sh1_jni.c's stop() wipes the quit request and the key
slot at :558-568, but not these). The editor's ~600 ms commit->reboot
debounce fires bootPreview (which declares "a fresh engine boots playing
at 1x from t=0" and resets the Java chrome to exactly that), then the
queued task runs stop() -> start(). A setPaused/setRate posted while no
engine consumes (the final quit pass breaks BEFORE the bridge consume,
sh1_android_glue.c:585-586) survives into the freshly booted engine,
whose first top-of-loop pass (:640-646) applies it.

THE FIX (option b — Java-only, the existing seams): right after every
start() the three editor-lifecycle boot sites push the engine's own boot
defaults through the seams (setPaused(false) + setRate(1.0), the twin law
sh1_main.c:7816 `A.play.t = tStart; A.play.speed = 1.0;`). The push
overwrites any stale slot value within one loop pass; a user post landing
after it is contemporary intent and wins as the last writer.

THE BOOT SITES (the editor session's lifecycle — the only writers of
these slots are the editor UI and these pushes):
  1. beginEditorPreview  (the session's first boot),
  2. updateEditorPreview (the commit->reboot boot — the finding's race),
  3. restartEngine       (the endEditorPreview handback — the wallpaper
                           reboots playing at 1x like every native boot).

LAYERS:
  A. THE WIRING: all three boot sites carry the push, right after their
     Sh1Native.start(...) call and before sEngineStarted = true.
  B. THE LAW: the pushed values are exactly the engine's own boot
     defaults (false / 1.0 — never a session-dependent value); the
     editor's UI writer (CamtrackEditorActivity's playbar) is unchanged;
     Sh1Engine.onSurfaceCreated's boot is NOT touched (no writer can
     reach it with a live slot — see the report's residual note).

Usage: python3 tools/tests/w230_pendgen_boot_state_gate.py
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


def boot_site(body, header, start_args):
    """return the segment from the method header to its closing '});'
    and check the start->push->sEngineStarted ordering inside it"""
    h = body.find(header)
    if h < 0:
        return None, -1, -1, -1, -1
    e = body.find("});", h)
    seg = body[h:e]
    s = seg.find("Sh1Native.start(")
    push = seg.find("Sh1Native.setPaused(false);")
    rate = seg.find("Sh1Native.setRate(1.0);")
    flag = seg.find("sEngineStarted = true;")
    return seg, s, push, rate, flag


print("w230_pendgen_boot_state_gate — the boot-state re-assert at every editor-lifecycle boot")

with open(SERVICE, "r") as f:
    body = f.read()

# [A1] beginEditorPreview: start -> setPaused(false) + setRate(1.0) -> flag
seg, s, push, rate, flag = boot_site(
    body, "public static void beginEditorPreview", None)
check("A1: beginEditorPreview pushes the boot state after start()",
      s > 0 and push > s and rate > s and flag > push and flag > rate,
      "" if s < 0 else "start@%d paused@%d rate@%d flag@%d" % (s, push, rate, flag))

# [A2] updateEditorPreview: same ordering
seg, s, push, rate, flag = boot_site(
    body, "public static void updateEditorPreview", None)
check("A2: updateEditorPreview pushes the boot state after start()",
      s > 0 and push > s and rate > s and flag > push and flag > rate,
      "" if s < 0 else "start@%d paused@%d rate@%d flag@%d" % (s, push, rate, flag))

# [A3] restartEngine: same ordering
seg, s, push, rate, flag = boot_site(
    body, "private static void restartEngine", None)
check("A3: restartEngine pushes the boot state after start()",
      s > 0 and push > s and rate > s and flag > push and flag > rate,
      "" if s < 0 else "start@%d paused@%d rate@%d flag@%d" % (s, push, rate, flag))

# [B1] the pushed values are the engine's own boot defaults only — no
#      session-derived value rides along (no setPaused(true), no variable)
check("B1: every service push is the literal boot default",
      body.count("Sh1Native.setPaused(false);") == 3
      and body.count("Sh1Native.setRate(1.0);") == 3
      and "Sh1Native.setPaused(true)" not in body)

# [B2] the editor UI writer is unchanged: CamtrackEditorActivity's playbar
#      still owns the user-facing setPaused(!playing) / setRate(rate) posts
activity = os.path.join(REPO, "app/src/main/java/xyz/zedler/patrick/doodle/"
                     "activity/CamtrackEditorActivity.java")
with open(activity, "r") as f:
    act = f.read()
check("B2: the editor's playbar writer unchanged (setPaused(!playing))",
      "Sh1NativeSafe.setPaused(!playing);" in act
      and "Sh1NativeSafe.setRate(rate);" in act)

# [B3] no OTHER writer: the two files above are the only setPaused/setRate
#      callers in the app source (the seams' documented writer set)
others = []
for root, _, files in os.walk(os.path.join(REPO, "app/src/main/java")):
    for name in files:
        if not name.endswith(".java"):
            continue
        path = os.path.join(root, name)
        if path.endswith("Sh1Native.java") or path.endswith("Sh1WallpaperService.java") \
                or path.endswith("CamtrackEditorActivity.java"):
            continue
        with open(path, "r") as f:
            t = f.read()
        if "setPaused(" in t or "setRate(" in t:
            others.append(name)
check("B3: no other writer of the pause/rate slots", not others,
      ",".join(others))

# [B4] the C twin law the push mirrors: sh1_main.c boots speed=1.0 (t=tStart)
cmain = os.path.join(REPO, "app/src/main/cpp/sh1_main.c")
with open(cmain, "r") as f:
    cm = f.read()
check("B4: the engine's own boot default (sh1_main.c:7816) is speed=1.0",
      "A.play.t = tStart; A.play.speed = 1.0;" in cm)

print()
if fails:
    print("w230_pendgen_boot_state_gate: FAIL (%d)" % len(fails))
    sys.exit(1)
print("w230_pendgen_boot_state_gate: PASS")
sys.exit(0)
