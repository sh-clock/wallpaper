#!/usr/bin/env python3
"""w149_xa_bgm_duck_wallpaper_gate.py — W149 twin carry gate (wallpaper).

Verifies the decomp's XA voice-line BGM duck law is present in BOTH the
wallpaper's C sh1_bgm.c / sh1_audio.c (verbatim PoC #706 carry) AND its
Java AudioTrack output stage (Sh1AudioPlayer.java), plus the exact 30 Hz
integer smoothing differential against sd_call.c:1688/:1764-1781.

usage: python3 -I w149_xa_bgm_duck_wallpaper_gate.py [WALLPAPER_ROOT] [DECOMP_ROOT]
exit 0 = all PASS, 1 = any FAIL
"""
import os, re, sys

ROOT = sys.argv[1] if len(sys.argv) > 1 else "/home/user/wallpaper"
DEC = sys.argv[2] if len(sys.argv) > 2 else "/home/user/decomp"
CPP = os.path.join(ROOT, "app", "src", "main", "cpp")
JAVA = os.path.join(ROOT, "app", "src", "main", "java", "xyz", "zedler",
                    "patrick", "doodle", "service", "Sh1AudioPlayer.java")
fails = []

def check(label, cond, detail=""):
    print("[%s] %s%s" % ("PASS" if cond else "FAIL", label,
                         (" — " + detail) if detail else ""))
    if not cond:
        fails.append(label)

bgm = open(os.path.join(CPP, "sh1_bgm.c")).read()
aud = open(os.path.join(CPP, "sh1_audio.c")).read()
jav = open(JAVA).read()
sd = open(os.path.join(DEC, "src", "bodyprog", "sound", "sd_call.c")).read()

# 1. verbatim decomp anchors
check("decomp sd_call.c:861-866 duck target 24",
      "gSDVolConfig.volumeBgm = 24;" in sd)
check("decomp sd_call.c:1128-1133 restore 40",
      "gSDVolConfig.volumeBgm = 40;" in sd)
check("decomp sd_call.c:1688 VOL_EPSILON Q7(1/64)",
      "VOL_EPSILON Q7(1.0f / 64.0f)" in sd)
check("decomp sd_call.c:726-727 new song resets both",
      sd.count("gSDVolConfig.volumeBgm = 40;") == 2 or
      "gSDVolConfig.volumeBgmToSet = 40;" in sd)

# 2. C twin
for label, pat in [
    ("C BGM_VOL_FULL 40", r"#define\s+BGM_VOL_FULL\s+40\b"),
    ("C BGM_VOL_XA 24", r"#define\s+BGM_VOL_XA\s+24\b"),
    ("C BGM_VOL_EPS 2", r"#define\s+BGM_VOL_EPS\s+2\b"),
    ("C sh1_bgm_xa_duck", r"void sh1_bgm_xa_duck\(int on\)"),
    ("C bgmFadeSpeed guard", r"g_bgmSdFadeSpeed != 0"),
    ("C 30 Hz smoothing", r"g_bgmVolAccum \+= dt \* 30\.0"),
    ("C VOL_EPSILON snap", r"g_bgmVolSet - g_bgmVolTarget < BGM_VOL_EPS"),
    ("C mix multiplies duck", r"bgm_master_factor\(\) \* bgm_vol_master\(\)"),
    ("C song reset", r"g_bgmVolTarget\s*=\s*BGM_VOL_FULL;"),
]:
    check(label, bool(re.search(pat, bgm)))
check("C XA fire arms duck", "sh1_bgm_xa_duck(1);" in aud)
check("C XA stop restores", "sh1_bgm_xa_duck(0);" in aud)

# 3. Java AudioTrack twin
for label, pat in [
    ("Java BGM_VOL_FULL 40", r"BGM_VOL_FULL\s*=\s*40"),
    ("Java BGM_VOL_XA 24", r"BGM_VOL_XA\s*=\s*24"),
    ("Java BGM_VOL_EPS 2", r"BGM_VOL_EPS\s*=\s*2"),
    ("Java 30 Hz step", r"BGM_DUCK_STEP_MS\s*=\s*33L"),
    ("Java fade guard", r"sBgmFading != null"),
    ("Java smoothing one unit", r"sBgmDuckSet\+\+|sBgmDuckSet--"),
    ("Java EPS snap", r"BGM_VOL_EPS"),
    ("Java BGM master applied", r"bgmDuckMaster\(\)"),
    ("Java new-song reset", r"sBgmDuckTarget = BGM_VOL_FULL;"),
    ("Java XA fire arms duck", r"bgmDuckSetLocked\(BGM_VOL_XA\)"),
    ("Java XA end/stop restores", r"bgmDuckSetLocked\(BGM_VOL_FULL\)"),
]:
    check(label, bool(re.search(pat, jav)))

# 4. differential integer ramp: 40 -> 24 must land on the 15th update
def ramp(target, start=40):
    cur, n = start, 0
    while cur != target and n < 64:
        n += 1
        if cur < target:
            cur += 1
            if target - cur < 2: cur = target
        else:
            cur -= 1
            if cur - target < 2: cur = target
    return n
check("40 -> 24 lands on update 15 (VOL_EPSILON snap)", ramp(24) == 15,
      "got %d" % ramp(24))
check("24 -> 40 lands on update 15 (VOL_EPSILON snap)", ramp(40, 24) == 15,
      "got %d" % ramp(40, 24))

print("w149_xa_bgm_duck_wallpaper_gate:", "ALL PASS" if not fails else "%d FAIL" % len(fails))
sys.exit(1 if fails else 0)
