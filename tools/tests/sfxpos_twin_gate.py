#!/usr/bin/env python3
"""W155 twin gate — the POSITIONAL SFX lane (mirror of PoC #777).

The twin carries no table generator (the compiled table is carried by
hand), so the twin's own law is stronger than the PoC's: the COMPILED
k_semCSfxPos rows must reconstruct EXACTLY from the JSON
driver_semantics.json sfxPoses rows, in the driver windows the compiled
k_semCDrivers offsets name. Plus the consumer (sem_sfxpos_fire) and the
engine seam (sh1_audio_sfx_play_at_world) exist with the verbatim
signature.

Run: python3 tools/tests/sfxpos_twin_gate.py
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CPP = os.path.join(ROOT, "app", "src", "main", "cpp")
TAB = os.path.join(CPP, "sh1_dms_dr_tab.h")
DMS = os.path.join(CPP, "sh1_dms.c")
AUDIO = os.path.join(CPP, "sh1_audio.c")
AUDIO_H = os.path.join(CPP, "sh1_audio_sfx.h")
JSON = os.path.join(ROOT, "tools", "driver_semantics.json")

FLAG_BITS = {"SfxFlag_None": 0, "SfxFlag_Mono": 1, "SfxFlag_NoDistAtten": 2}

fails = []
oks = []


def check(cond, msg):
    (oks if cond else fails).append(msg)
    print(("  ok  " if cond else "  FAIL ") + msg)


def q12(v):
    return int(round(float(v) * 4096.0))


def main():
    tab = open(TAB).read()
    dms = open(DMS).read()
    audio = open(AUDIO).read()
    audio_h = open(AUDIO_H).read()
    data = json.load(open(JSON))
    drivers = data["drivers"]

    print("1. the JSON rows")
    rows_by_drv = {n: e["sfxPoses"] for n, e in drivers.items() if e.get("sfxPoses")}
    total = sum(len(r) for r in rows_by_drv.values())
    check(total == 28, "the corpus carries 28 positional-SFX rows (%d)" % total)
    check(len(rows_by_drv) == 10, "across 10 drivers (%d): %s"
          % (len(rows_by_drv), ", ".join(sorted(rows_by_drv))))
    check(all(r.get("kind") == "sfxPos" for rs in rows_by_drv.values() for r in rs),
          "every row is kind sfxPos")
    check(all(r.get("sfxId") is not None and r.get("volQ8") is not None
              for rs in rows_by_drv.values() for r in rs),
          "every row resolved its sfxId + volQ8 (no invented data)")
    check("DRIVR" not in rows_by_drv,
          "DRIVR carries NO sfxPos rows — the merged bed lane owns its "
          "repeat schedule (#771); the lane law holds")

    print("2. the compiled table — the JSON reconstructs it EXACTLY")
    m = re.search(r"static const Sh1SemCSfxPos k_semCSfxPos\[\] = \{(.*?)\n\};", tab, re.S)
    check(m is not None, "k_semCSfxPos is compiled into the table")
    crawl = []
    if m:
        for row in re.findall(r"\{([^}]*)\}", m.group(1)):
            vals = [v.strip() for v in row.split(",") if v.strip()]
            crawl.append(vals)
    check(len(crawl) == 28, "the compiled table has 28 rows (%d)" % len(crawl))

    # the per-driver windows
    win = {}
    for line in tab.split("\n"):
        mm = re.match(r'\s*\{ "(\w+)",', line)
        if not mm:
            continue
        sp = re.search(r"k_semCSfxPos \+ (\d+), (\d+)", line)
        win[mm.group(1)] = (int(sp.group(1)), int(sp.group(2))) if sp else (0, 0)
    check(all(win.get(n) == (o, len(r)) for n, r in rows_by_drv.items()
              for o in [sum(len(rows_by_drv[p]) for p in sorted(rows_by_drv)
                            if sorted(rows_by_drv).index(p)
                            < sorted(rows_by_drv).index(n))]),
          "every driver's compiled window == its JSON rows (offset = the "
          "sorted prefix sum, count = len)")

    # row-by-row: the compiled values == the JSON values
    exactly = 0
    for name in sorted(rows_by_drv):
        off, n = win.get(name, (0, 0))
        for i, r in enumerate(rows_by_drv[name]):
            if off + i >= len(crawl):
                break
            want = [str(r["step"]), str(r["fnGroup"]), str(r["sfxId"]),
                    str(q12(r["x"])), str(q12(r["y"])), str(q12(r["z"])),
                    str(r["volQ8"]), str(FLAG_BITS.get(r["flags"], 0))]
            if crawl[off + i] == want:
                exactly += 1
    check(exactly == 28, "all 28 compiled rows == the JSON (step/fnGroup/sfxId/"
          "xQ12/yQ12/zQ12/volQ8/flags) — %d/28 verbatim" % exactly)

    print("3. the table mechanics")
    check("const Sh1SemCSfxPos *sfxPoses; int nSfxPoses;" in tab,
          "Sh1SemCDriver gained { sfxPoses, nSfxPoses }")
    check(re.search(r"typedef struct \{[^}]*int32_t xQ12, yQ12, zQ12;[^}]*"
                    r"int32_t volQ8;[^}]*\} Sh1SemCSfxPos;", tab) is not None,
          "Sh1SemCSfxPos carries the Q12 source + the q23_8 volume")
    drv_block = re.search(r"static const Sh1SemCDriver k_semCDrivers\[\] = \{(.*?)\n\};",
                          tab, re.S).group(1)
    real_rows = len(re.findall(r'\{ "(?!NULL)\w+",', drv_block))
    n_win = len(re.findall(r"k_semCSfxPos \+ ", tab))
    check(n_win == real_rows == 43,
          "every one of the %d real driver rows names its window (%d found; the "
          "{ NULL, ... } sentinel carries none)" % (real_rows, n_win))

    print("4. the consumer + the engine seam")
    check("static void sem_sfxpos_fire(Sh1DmsPlayer *p, int step)" in dms,
          "sem_sfxpos_fire is defined")
    check(dms.count("sem_sfxpos_fire(p, step)") >= 1 and
          dms.count("sem_sfxpos_fire(p, -1)") >= 1,
          "fired on step entry AND at the END border (the default clause)")
    check("cd->nSfxPoses" in dms and "cd->sfxPoses" in dms,
          "the consumer walks the compiled windows")
    sig = ("int sh1_audio_sfx_play_at_world(int sfxId, int volQ8,\n"
           "                                double sx, double sy, double sz,")
    check(sig in audio_h, "the header declares the 12-arg source/player/camera seam")
    check("int sh1_audio_sfx_play_at_world(" in audio,
          "the engine defines it")
    check("SfxFlag_NoDistAtten" in audio or "(flags & 2)" in audio,
          "the NoDistAtten bypass is implemented (sfx.c:178)")
    check("sfx_stereo_balance_get" in audio,
          "the source-to-CAMERA balance rides the existing pan law (sfx.c:168)")

    print("\nsfxpos_twin_gate: %d ok, %d FAIL" % (len(oks), len(fails)))
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
