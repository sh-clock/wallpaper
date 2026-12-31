#!/usr/bin/env python3
"""w228_camdat_dupkey_gate.py — W228/C-1: the service's org.json camdat
walk refuses duplicate-key files (the engine's W137 first-wins law).

THE LAW (PoC src/sh1_json.c:349-352, the W137 banner): the engine's camdat
fold keeps the FIRST occurrence of a duplicated key (jget returns the
earliest match, jpush appends both) — org.json keeps the LAST. A
hand-edited camdat with a duplicated key (two weatherTarget / envDay /
file entries) would silently resolve the app's weather/env/boot tiers to
a DIFFERENT entry than the engine boots — exactly the divergence class
the W121 strict-reader family exists to prevent (and the doc layer
refuses outright, CamtrackDoc.java's parse — the W205 #367 law).

THE FIX: Sh1WallpaperService.readJson runs CamtrackJson.duplicateKey(text)
BEFORE the org.json parse and throws naming the key (the callers'
existing catch arms fall back to the documented defaults).

LAYERS:
  A. THE SCANNER (real sources, host javac via the jdk.compiler module):
     W228CamdatDupkeyTest — G1/G2 no false refusal on the SHIPPED corpus
     (the test resource camdat_v13.json + the bundled asset camdat.json),
     G3 the weatherTarget duplicate class, G4 the uXXXX escape law,
     G5 same-key-different-scope legal, G6 the env tier.
  B. THE WIRING: the service source calls duplicateKey BEFORE
     new JSONObject(...) and throws on a hit.

Usage: python3 tools/tests/w228_camdat_dupkey_gate.py
Exit:  0 = PASS, 1 = FAIL.
"""
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get("W228_REPO", os.path.abspath(os.path.join(HERE, "..", "..")))
SERVICE = os.path.join(REPO, "app/src/main/java/xyz/zedler/patrick/doodle/service/Sh1WallpaperService.java")
CJ = os.path.join(REPO, "app/src/main/java/xyz/zedler/patrick/doodle/util/CamtrackJson.java")
TEST = os.path.join(HERE, "W228CamdatDupkeyTest.java")
RES = os.path.join(REPO, "app/src/test/resources/camdat_v13.json")
ASSET = os.path.join(REPO, "app/src/main/assets/sh1/camdat.json")

fails = []


def check(name, ok, note=""):
    print("  %s %s%s" % ("PASS" if ok else "FAIL", name,
                         (" — %s" % (note,)) if note else ""))
    if not ok:
        fails.append(name)


print("w228_camdat_dupkey_gate — the duplicate-key refusal (the W137 parity)")

# ---- Layer A: the scanner on the real sources -------------------------------
print("[A] CamtrackJson.duplicateKey (host javac, real sources):")
JAVAC = ["java", "-m", "jdk.compiler/com.sun.tools.javac.Main"]
out = tempfile.mkdtemp(prefix="w228_dupkey_")
r = subprocess.run(JAVAC + ["-d", out, CJ, TEST],
                   capture_output=True, text=True)
if r.returncode != 0:
    print(r.stderr[-2000:])
    check("A-build", False, "javac failed")
else:
    r = subprocess.run(["java", "-cp", out,
                        "xyz.zedler.patrick.doodle.util.W228CamdatDupkeyTest",
                        RES, ASSET],
                       capture_output=True, text=True)
    print(r.stdout.rstrip())
    check("A: the scanner laws ALL PASS", r.returncode == 0)

# ---- Layer B: the wiring -----------------------------------------------------
print("[B] the service wiring:")
with open(SERVICE, "r") as f:
    body = f.read()
m = re.search(
    r"String dup = CamtrackJson\.duplicateKey\(text\);.*?"
    r"throw new org\.json\.JSONException\(\"duplicate key: \" \+ dup\);.*?"
    r"return new JSONObject\(text\);",
    body, re.S)
check("B: readJson gates the parse through duplicateKey (throw BEFORE the parse)",
      m is not None)

print()
if fails:
    print("w228_camdat_dupkey_gate: FAIL (%d)" % len(fails))
    sys.exit(1)
print("w228_camdat_dupkey_gate: PASS")
sys.exit(0)
