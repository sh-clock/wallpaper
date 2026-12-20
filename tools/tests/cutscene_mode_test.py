#!/usr/bin/env python3
"""cutscene_mode_test.py — the W95-P4b CUTSCENE MODE gate.

The user-facing cutscene surface (--cutscene-mode NAME, the Z runtime key,
the Tab browser's CUTSCENES rows, the playback keys) must be the SAME arm
as the landed W80 --cutscene machinery — not a re-implementation. The
proof is byte-identity: for the same room at the same session time, the
--cutscene-mode NAME boot (the NAME resolved from the --cutscene search
paths: the raw path, input/anim/, input/, the GLB dir) renders a PNG
BYTE-IDENTICAL to the --cutscene path boot.

CHECKS (all must pass):
  1. IDENTITY  — ./fog_poc --glb glbs_all/THRFF03.glb --cutscene OPEN.DMS
                 --shot t=9  ==  the same boot with --cutscene-mode
                 OPEN.DMS  (md5-identical PNGs; both boots resolve the
                 same input/anim/OPEN.DMS and arm through the ONE
                 cutscene_arm_loaded() sequence — sh1_main.c).
  2. ARMED     — the identity render DIFFERS from the plain no-cutscene
                 boot at t=9 (the pair did not trivially pass as two
                 graceful no-ops: the DMS camera really flies).
  3. NEGATIVE  — --cutscene-mode MISSING.DMS is the graceful no-op: exit
                 0, the "not found" warning line, and the render
                 byte-identical to the plain boot (nothing armed).

Usage: python3 -I cutscene_mode_test.py [BIN] [GLB]
       BIN defaults to the repo's ./fog_poc, GLB to glbs_all/THRFF03.glb
       (the OPEN.DMS authoring room — W93-D's MapEvent_CutsceneOpening
       cell derivation: map0_s00_2.c:72 -> THR cell (-1,3)).
Exit 0 PASS / 1 FAIL. The renders go to a temp dir (the repo's shots/
is never touched).
"""
import hashlib
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
BIN = sys.argv[1] if len(sys.argv) > 1 else os.path.join(REPO, "fog_poc")
GLB = (sys.argv[2] if len(sys.argv) > 2
       else os.path.join(REPO, "glbs_all", "THRFF03.glb"))
DMS = "OPEN.DMS"          # the bare NAME — the search-path resolution
MISSING = "W95P4B_MISSING.DMS"   # resolves nowhere
T = "t=9"                  # the brief's proof time (beyond the 2.43 s DMS
                           # end: the clamped Ending pose + the retracted
                           # letterbox — the W93-D render-proof regime)


def md5(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def render(tmp, name, extra):
    """one deterministic --shot boot; returns (rc, png, stdout)"""
    png = os.path.join(tmp, name + ".png")
    cmd = [BIN, "--glb", GLB, "--shot", T + ",file=" + name + ".png",
           "--out", tmp] + extra
    p = subprocess.run(cmd, cwd=REPO, capture_output=True, text=True,
                       timeout=300)
    return p.returncode, png, (p.stdout or "") + (p.stderr or "")


def main():
    fails = 0
    with tempfile.TemporaryDirectory(prefix="w95p4b_") as tmp:
        # -- 1. THE IDENTITY PAIR (both boots armed) --------------------
        rc_a, png_a, log_a = render(tmp, "a_cutscene", ["--cutscene", DMS])
        rc_b, png_b, log_b = render(tmp, "b_mode",
                                    ["--cutscene-mode", DMS])
        for nm, rc, png, log in (("a --cutscene", rc_a, png_a, log_a),
                                 ("b --cutscene-mode", rc_b, png_b, log_b)):
            ok = rc == 0 and os.path.isfile(png) and \
                "cutscene: camera track active" in log
            print(f"[{'PASS' if ok else 'FAIL'}] boot {nm}: rc={rc} "
                  f"png={'yes' if os.path.isfile(png) else 'NO'} "
                  f"armed={'cutscene: camera track active' in log}")
            if not ok:
                fails += 1
        if os.path.isfile(png_a) and os.path.isfile(png_b):
            ha, hb = md5(png_a), md5(png_b)
            same = ha == hb
            print(f"[{'PASS' if same else 'FAIL'}] IDENTITY: "
                  f"--cutscene {DMS} vs --cutscene-mode {DMS} at t=9: "
                  f"md5 {ha} == {hb}")
            if not same:
                fails += 1
        else:
            print("[FAIL] IDENTITY: a render missing — cannot compare")
            fails += 1

        # -- 2. THE ARM PROOF (vs the plain boot) ------------------------
        rc_c, png_c, log_c = render(tmp, "c_plain", [])
        ok = rc_c == 0 and os.path.isfile(png_c) and \
            md5(png_a) != md5(png_c)
        print(f"[{'PASS' if ok else 'FAIL'}] ARMED: the cutscene render "
              f"differs from the plain boot (rc={rc_c}, md5 "
              f"{md5(png_a) if os.path.isfile(png_a) else '?'} != "
              f"{md5(png_c) if os.path.isfile(png_c) else '?'})")
        if not ok:
            fails += 1

        # -- 3. THE NEGATIVE (the graceful no-op) ------------------------
        rc_d, png_d, log_d = render(tmp, "d_missing",
                                    ["--cutscene-mode", MISSING])
        ok = rc_d == 0 and os.path.isfile(png_d) and \
            "not found" in log_d and "running without a cutscene" in log_d
        print(f"[{'PASS' if ok else 'FAIL'}] NEGATIVE: --cutscene-mode "
              f"{MISSING} -> exit 0 + the warning line "
              f"({'warned' if 'not found' in log_d else 'NO WARNING'})")
        if not ok:
            fails += 1
        ok2 = os.path.isfile(png_d) and os.path.isfile(png_c) and \
            md5(png_d) == md5(png_c)
        print(f"[{'PASS' if ok2 else 'FAIL'}] NEGATIVE: the no-op render "
              f"== the plain boot (nothing armed)")
        if not ok2:
            fails += 1

    print(f"cutscene_mode_test: "
          f"{'ALL PASS' if fails == 0 else str(fails) + ' FAIL'}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
