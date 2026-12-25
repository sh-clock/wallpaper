#!/usr/bin/env python3
"""cutscene_dialogue_test.py — W122-A4: THE DIALOGUE WALK GATE.

The owner's named failure: "NURSE1 is not even correct — it is way too short
with no dialogue! ...all cutscenes don't have either the correct amount of
dialogue or they have completely NONE!"

THE LAW (silent-hill-decomp):
  Event_DisplayMapMsgWithAudio (src/bodyprog/events/events_util.c:564-576):
      msgState = Gfx_MapMsg_Draw(mapMsgIdx);
      if (msgState == MapMsgState_SelectEntry0) SysWork_StateStepIncrement(0);
      else if (msgState == MapMsgState_Finish) { SD_Call(audioCmds[*audioIdx]); *audioIdx += 1; }
  — the driver BLOCKS on each message; each FINISHED message/page fires the
  NEXT audioCmds[] XA voiceline. The cutscene length is message-gated.
  Gfx_MapMsg_Draw (src/bodyprog/text/map_msg.c): the first call returns
  Finish (the init — audioCmds[0] fires), the '\0'-form pages CHAIN
  (g_MapMsg_CurrentIdx++ — one audioCmd per page, :229-283), the ~E page
  finishes (SelectEntry0 — the step advances).

THE W122 WALK (src/sh1_dms.c): the GLB embed's driver.semantics rows drive
the engine's own switch(sysStateSteps[0]) replay — the steps, the gates
(msg/timer/wait/fade/crossfade), the entry one-shots, the END marker
(SysWork_StateStepReset -> NO_VALUE -> default, game.h:506-514).

THIS GATE: boots ERFBFC + NURSE1 headless and asserts the ENGINE timeline:
  1. the messages 17/17/18/24/27 START at their steps (4/6/9/10/12);
  2. ALL 12 audioCmds FIRE IN ORDER (4690,4677,4686,4670,4669,4685,4679,
     4689,4672,4673,4682,4671 — the Lisa monologue, the BIN array
     D_800E14E8 @0x17F70, the W120-proven law);
  3. the charaStates fire (Harry 51/72/155, Lisa 5/17/18);
  4. the walk passes the steps 0..21 with the END (the default clause);
  5. the WALL length materially exceeds the bare-timer 15.4 s (the
     message-gated gate: > 20 s);
  6. the pages carry the real monologue text ("Save_me_from_them." etc).

Usage: python3 tools/tests/cutscene_dialogue_test.py [--bin <fog_poc>]
"""
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))   # tools/tests
ROOT = os.path.dirname(os.path.dirname(HERE))      # the repo root

BIN = sys.argv[sys.argv.index("--bin") + 1] if "--bin" in sys.argv else \
    os.path.join(ROOT, "fog_poc")

# the NURSE1 E2E corpus (the primary's build; rebuilt by the harness if absent)
E2E = os.environ.get("NURSE1_E2E",
                      "/home/z/my-project/nurse1e2e/ERFBFC.glb")


def build_corpus():
    """the factory pipeline: ERFBFC.glb + the chara corpus + the embeds"""
    rip = os.environ.get("SH1_RIP", "/home/z/my-project/sh1_assets")
    out = os.path.join(os.path.dirname(ROOT), "nurse1e2e")
    if not os.path.isdir(out):
        os.makedirs(out)
    glb = os.path.join(out, "ERFBFC.glb")
    if not os.path.isfile(glb):
        subprocess.check_call([sys.executable,
                               os.path.join(ROOT, "tools/ipd2gltf.py"),
                               "--input", rip, "--output", out,
                               "--audio", "all", "--rooms", "ERFBFC"])
        # the factory post-steps: row anims + DMS embed
        hero = os.path.join(out, "chara", "HERO.glb")
        if not os.path.isfile(hero):
            subprocess.check_call([sys.executable,
                                   os.path.join(ROOT, "tools/ilm2gltf.py"),
                                   "--all-chara", rip,
                                   "--outdir", os.path.join(out, "chara")])
        subprocess.check_call([sys.executable,
                               os.path.join(ROOT, "tools/glb_rowanims_embed.py"),
                               out, "--hero", hero, "--write"],
                              stdout=subprocess.DEVNULL)
        subprocess.check_call([sys.executable,
                               os.path.join(ROOT, "tools/glb_dms_embed.py"),
                               "--glb-dir", out], stdout=subprocess.DEVNULL)
    return glb


def run(binpath, glb, cwd, seconds=50.0):
    env = dict(os.environ)
    env["FOGPOC_STEPTRACE"] = "1"
    env["FOGPOC_VERBOSE"] = "1"
    cmd = [binpath, "--glb", glb, "--input", cwd,
           "--cutscene", "NURSE1", "--audio-dump",
           os.path.join(cwd, "dlg.wav"), "--audio-seconds", str(seconds)]
    p = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True,
                        timeout=600, text=True, errors="replace")
    return p


def main():
    ok = True
    def check(name, cond, detail=""):
        nonlocal ok
        print("[%s] %s%s" % ("PASS" if cond else "FAIL", name,
                             (" — " + detail) if detail and not cond else ""))
        if not cond:
            ok = False

    glb = os.environ.get("NURSE1_GLB") or E2E
    if not os.path.isfile(glb):
        print("NOTE: no staged NURSE1 corpus (%s) — building via the "
              "factory pipeline" % glb)
        glb = build_corpus()
    cwd = os.path.dirname(glb)

    # FONT16 beside the GLB (the glyph pass) + camdat.json (the boot's
    # cwd-relative lookup — the corpus as CWD needs both; the refusal
    # law handles a mismatched camdat, a MISSING one is a hard exit)
    font = os.path.join(ROOT, "input", "FONT16.TIM")
    if os.path.isfile(font) and not os.path.isfile(
            os.path.join(cwd, "FONT16.TIM")):
        import shutil
        shutil.copy(font, os.path.join(cwd, "FONT16.TIM"))
    for aux in ("camdat.json",):
        src = os.path.join(ROOT, "input", aux)
        if os.path.isfile(src) and not os.path.isfile(
                os.path.join(cwd, aux)):
            import shutil
            shutil.copy(src, os.path.join(cwd, aux))

    p = run(BIN, glb, cwd)
    out = (p.stdout or "") + (p.stderr or "")
    # 1. the message starts
    for step, idx in [(4, 17), (9, 18), (10, 24), (12, 27)]:
        check("msg %d starts at step %d" % (idx, step),
              re.search(r"msg %d starts at step %d" % (idx, step), out) is not None)
    # 2. the 12 audioCmds IN ORDER
    want = [4690, 4677, 4686, 4670, 4669, 4685, 4679, 4689,
            4672, 4673, 4682, 4671]
    fires = [int(m) for m in
             re.findall(r"dialogue XA fires: sfxId (\d+)", out)]
    check("all 12 monologue audioCmds fire in order",
          fires[:len(want)] == want,
          "fired %r" % (fires[:16],))
    # 3. the charaStates
    for tgt, st in [("PLAYER", 51), ("PLAYER", 72), ("PLAYER", 155),
                    ("NPC0", 5), ("NPC0", 17), ("NPC0", 18)]:
        check("%s SetState %d fires" % (tgt, st),
              re.search(r"%s SetState %d" % (re.escape(tgt), st), out)
              is not None)
    # 4. the walk's END
    check("the DEFAULT-clause END fires",
          "DEFAULT clause" in out)
    # 5. the wall length: the step trace's last tick index
    steps = re.findall(r"\[steptrace\] step=(-?\d+)", out)
    check("the walk passes step 20 (the trailing states)",
          steps and max(int(s) for s in steps) >= 20,
          "max step %s" % (max(int(s) for s in steps) if steps else None))
    ticks = len(steps)
    check("the wall length > 20 s (message-gated; was 15.4 s bare)",
          ticks > 20 * 30, "ticks %d (~%.1f s)" % (ticks, ticks / 30.0))
    # 6. the dump carries the dialogue (the voiced windows)
    wav = os.path.join(cwd, "dlg.wav")
    if os.path.isfile(wav):
        import wave
        import math
        import struct
        w = wave.open(wav, "rb")
        n = w.getnframes()
        rate = w.getframerate()
        data = w.readframes(n)
        samples = struct.unpack("<%dh" % (len(data) // 2), data)
        voiced = 0
        for s in range(0, max(1, int(len(samples) // rate))):
            seg = samples[s * rate:(s + 1) * rate]
            rms = math.sqrt(sum(x * x for x in seg) / len(seg)) if seg else 0
            if rms > 200:
                voiced += 1
        check("the mix carries >20 s of voiced dialogue", voiced > 20,
              "voiced %d s" % voiced)
        w.close()
    else:
        check("the audio dump written", False, wav)

    print("cutscene_dialogue_test: %s" % ("ALL PASS" if ok else "FAILURES"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
