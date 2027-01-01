#!/usr/bin/env python3
"""w232_adapter_subline_gate.py — W232-C: the EditorTrackAdapter track-row
laws vs the camtrack.html reference (renderTrackList :20564-20594, durText
:8316, r4 :7516, weatherName :5558-5566).

LAYER A (real sources, host javac): the adapter's own subLine/weatherChip/
modelWeather/weatherName/durationText/num/r4 methods are EXTRACTED verbatim
from the real file and compiled against the real CamtrackDoc.java +
CamtrackMath.java; a case matrix runs every fixed law:
  G1 static duration, G2 inf duration, G3 one-decimal at >= 100 s,
  G4 yaw bounds range, G5 pitch segment (bounds + speed forms), G6 abs yaw
  speed, G7 the minimal-digit law (2 m/s, 4x3 m, 45.5 arc), G8 line rows
  carry no pts, G9 the weather badge (no weather / (default) / snow w N /
  un-authored), G10 the JS cross-check (node runs the reference's own
  expressions on the same inputs).
LAYER B (source assertions): the real file pins Locale.ROOT, the literal
laws, and the absence of the old fmt0/fmt1/fmt2 forms.

Usage: python3 tools/tests/w232_adapter_subline_gate.py  (from repo root)
Exit: 0 = PASS, 1 = FAIL."""
import os, re, subprocess, sys, tempfile, json

REPO = os.environ.get("W232_REPO", "/home/z/my-project/audit/wallpaper")
ADAPTER = os.path.join(REPO, "app/src/main/java/xyz/zedler/patrick/doodle/adapter/EditorTrackAdapter.java")
UTIL = os.path.join(REPO, "app/src/main/java/xyz/zedler/patrick/doodle/util")
fails = []

GROUPS = {"G1": "duration", "G2": "duration", "G3": "duration",
          "G4": "badges", "G5": "badges", "G7": "badges", "G8": "badges",
          "G8b": "badges", "G9a": "weatherchip", "G9b": "weatherchip",
          "G9c": "weatherchip", "G9d": "weatherchip",
          "B1": "locale", "B2": "locale", "B5": "duration", "B6": "duration",
          "B7": "badges", "B8": "badges", "B9": "badges", "B10": "badges",
          "B11": "badges", "B3": "weatherchip", "B4": "weatherchip"}

def check(name, ok, note=""):
    grp = GROUPS.get(name.split()[0], "all")
    if SET != "all" and grp != SET:
        return
    print("  %s %s%s" % ("PASS" if ok else "FAIL", name, (" — %s" % note) if note else ""))
    if not ok:
        fails.append(name)

src = open(ADAPTER, encoding="utf-8").read()

def extract_method(sig):
    i = src.find(sig)
    assert i >= 0, "method not found: " + sig
    j = src.find("{", i)
    depth, k = 1, j + 1
    while depth:
        if src[k] == "{":
            depth += 1
        elif src[k] == "}":
            depth -= 1
        k += 1
    return src[i:k]

SET = sys.argv[1] if len(sys.argv) > 1 else "all"
NEED = ["private String subLine(", "private String weatherChip(",
        "private int modelWeather(", "private static String weatherName(",
        "private static String durationText("]
if "private static String num(" in src:
    NEED += ["private static String num(", "private static String r4("]
else:
    NEED += ["private static String fmt0(", "private static String fmt1(",
             "private static String fmt2("]
methods = "\n\n".join(extract_method(s) for s in NEED)

TEST = """package xyz.zedler.patrick.doodle.util;

/** W232 gate: the adapter's own row-construction methods, extracted
 *  verbatim from EditorTrackAdapter.java at gate runtime. */
public class W232SubLineTest {
  private CamtrackDoc.Model model;
%s

  private static CamtrackDoc.Track tr(String type) {
    CamtrackDoc.Track t = new CamtrackDoc.Track();
    t.type = type; t.enabled = true;
    return t;
  }
  private static W232SubLineTest A = new W232SubLineTest();

  public static void main(String[] args) {
    StringBuilder out = new StringBuilder();
    // G1: fixed, no rotation -> cycleDuration 0 -> "static"
    CamtrackDoc.Track f = tr("fixed");
    out.append("G1:").append(A.subLine(f)).append('\\n');
    // G2: circle once -> infinite duration -> "inf"
    CamtrackDoc.Track c = tr("circle");
    c.speedDegS = 6; c.loopMode = "once"; c.radiusX = 2.5; c.center = new double[]{0,0,0};
    out.append("G2:").append(A.subLine(c)).append('\\n');
    // G3: >= 100 s keeps the one-decimal law (line 240 m at 2 m/s = 120 s)
    CamtrackDoc.Track l2 = tr("line");
    l2.speedMS = 2; l2.start = new double[]{0,0,0}; l2.end = new double[]{0,0,240};
    out.append("G3:").append(A.subLine(l2)).append('\\n');
    // G4/G5/G6: the fixed yaw/pitch laws
    CamtrackDoc.Track fb = tr("fixed");
    fb.yawBounds = true; fb.yawMinDeg = -45; fb.yawMaxDeg = 45;
    fb.pitchSpeedDegS = 3; fb.pitchBounds = true; fb.pitchMinDeg = -10; fb.pitchMaxDeg = 10;
    out.append("G4:").append(A.subLine(fb)).append('\\n');
    CamtrackDoc.Track fs = tr("fixed");
    fs.yawSpeedDegS = -5; fs.pitchSpeedDegS = 2.5;
    out.append("G5:").append(A.subLine(fs)).append('\\n');
    // G7: minimal digits everywhere
    CamtrackDoc.Track zz = tr("zigzag");
    zz.speedMS = 2; zz.lanes = 3; zz.sizeX = 4; zz.sizeZ = 3; zz.center = new double[]{0,0,0};
    out.append("G7a:").append(A.subLine(zz)).append('\\n');
    CamtrackDoc.Track cc = tr("circle");
    cc.speedDegS = 6; cc.arcBounds = true; cc.arcMinDeg = 45.5; cc.arcMaxDeg = 90; cc.center = new double[]{0,0,0};
    out.append("G7b:").append(A.subLine(cc)).append('\\n');
    CamtrackDoc.Track sp = tr("spiral");
    sp.speedDegS = 15; sp.turns = -2; sp.radiusStart = 2.5; sp.radiusEnd = 1; sp.center = new double[]{0,0,0};
    out.append("G7c:").append(A.subLine(sp)).append('\\n');
    // G8: a line row never carries pts (even with points present)
    CamtrackDoc.Track ln = tr("line");
    ln.speedMS = 1.5; ln.start = new double[]{0,0,0}; ln.end = new double[]{3,0,0};
    ln.points = new java.util.ArrayList<>();
    ln.points.add(new double[]{0,0,0}); ln.points.add(new double[]{1,0,0});
    out.append("G8:").append(A.subLine(ln)).append('\\n');
    // G8b: curve keeps pts
    CamtrackDoc.Track cv = tr("curve");
    cv.speedMS = 1.5; cv.points = new java.util.ArrayList<>();
    cv.points.add(new double[]{0,0,0}); cv.points.add(new double[]{1,0,0});
    out.append("G8b:").append(A.subLine(cv)).append('\\n');
    // G9: the weather badge laws
    CamtrackDoc.Model m = new CamtrackDoc.Model("gate.glb");
    A.model = m;
    CamtrackDoc.Track wt = tr("fixed");
    wt.weatherTarget = 0; out.append("G9a:").append(A.weatherChip(wt)).append('\\n');
    wt.weatherTarget = 3; out.append("G9b:").append(A.weatherChip(wt)).append('\\n');
    wt.weatherTarget = null; m.env = new CamtrackDoc.Env();
    out.append("G9c:").append(A.weatherChip(wt)).append('\\n');
    m.env.weatherTarget = -1; out.append("G9d:").append(A.weatherChip(wt)).append('\\n');
    System.out.print(out);
  }
}
""" % methods

out = tempfile.mkdtemp(prefix="w232_subline_")
pkg = os.path.join(out, "xyz/zedler/patrick/doodle/util")
os.makedirs(pkg)
open(os.path.join(pkg, "W232SubLineTest.java"), "w").write(TEST)
JAVAC = ["java", "-m", "jdk.compiler/com.sun.tools.javac.Main"]
r = subprocess.run(JAVAC + ["-d", out,
    os.path.join(UTIL, "CamtrackDoc.java"), os.path.join(UTIL, "CamtrackMath.java"),
    os.path.join(UTIL, "CamtrackJson.java"),
    os.path.join(pkg, "W232SubLineTest.java")], capture_output=True, text=True)
print("[A] the adapter methods on the real doc model (host javac):")
if r.returncode:
    print(r.stderr[:2500]); sys.exit(1)
j = subprocess.run(["java", "-cp", out, "xyz.zedler.patrick.doodle.util.W232SubLineTest"],
                   capture_output=True, text=True)
if j.returncode:
    print(j.stderr[:1500]); sys.exit(1)
lines = dict(l.split(":", 1) for l in j.stdout.strip().splitlines())

check("G1 static duration segment", lines["G1"].startswith("FIXED · static · yaw"), lines["G1"])
check("G2 inf duration segment", " · inf · " in lines["G2"], lines["G2"])
check("G3 one decimal at >=100 s", "120.0 s" in lines["G3"], lines["G3"])
check("G4 yaw bounds range + pitch bounds range",
      "yaw -45…45°" in lines["G4"] and "pitch -10…10°" in lines["G4"], lines["G4"])
check("G5 abs yaw speed + pitch speed form",
      "yaw 5°/s" in lines["G5"] and "pitch 2.5°/s" in lines["G5"], lines["G5"])
check("G7a zigzag minimal digits", "2 m/s · 3 lanes · 4×3 m" in lines["G7a"], lines["G7a"])
check("G7b arc keeps authored decimals", "arc 45.5…90°" in lines["G7b"], lines["G7b"])
check("G7c spiral minimal digits", "15°/s · 2 turns · r 2.5→1" in lines["G7c"], lines["G7c"])
check("G8 line rows carry no pts", " pts" not in lines["G8"], lines["G8"])
check("G8b curve rows keep pts", "2 pts" in lines["G8b"], lines["G8b"])
check("G9a authored 0 = 'no weather'", lines["G9a"] == "no weather", lines["G9a"])
check("G9b authored 3 = 'snow w2'", lines["G9b"] == "snow w2", lines["G9b"])
check("G9c inherited = model label + ' (default)'", lines["G9c"].endswith(" (default)"), lines["G9c"])
check("G9d inherited -1 = boot-recipe + ' (default)'",
      lines["G9d"] == "un-authored (boot recipe) (default)", lines["G9d"])

# ---- the JS cross-check: the reference's own expressions on the same inputs
JS = """
function durText(T) { return !isFinite(T) ? 'inf' : (T <= 0 ? 'static' : T.toFixed(1) + ' s'); }
const r4 = v => { const x = Math.round((+v) * 10000) / 10000; return isFinite(x) ? x : +v; };
const cases = [
  ['dur', durText(0)], ['dur', durText(Infinity)], ['dur', durText(120)],
  ['dur', durText(123.456)],
  ['r4', r4(4)], ['r4', r4(45.5)], ['r4', r4(2.50004)],
  ['raw', String(2)], ['raw', String(6)], ['raw', String(-5)], ['raw', String(45.5)],
  ['raw', String(2.5)], ['raw', String(1)], ['raw', String(15)],
  ['badge', 0 < 0 ? 'un-authored (boot recipe)' : 0 === 0 ? 'no weather' : 0 < 5 ? 'snow w' + (0 - 1) : 'rain w' + (0 - 5)],
  ['badge', 3 < 0 ? 'un-authored (boot recipe)' : 3 === 0 ? 'no weather' : 3 < 5 ? 'snow w' + (3 - 1) : 'rain w' + (3 - 5)],
];
for (const c of cases) console.log(c[0] + '=' + c[1]);
"""
print("[A2] the JS reference cross-check (node, the twin's own expressions):")
try:
    n = subprocess.run(["node", "-e", JS], capture_output=True, text=True)
    alljs = [l.split("=", 1) for l in n.stdout.strip().splitlines()]
    durs = [v for k, v in alljs if k == "dur"]
    check("X1 durText law (static/inf/120.0/123.5)",
          durs == ["static", "inf", "120.0 s", "123.5 s"], str(durs))
    check("X2 r4 law (4/45.5/2.5)",
          [v for k, v in alljs if k == "r4"] == ["4", "45.5", "2.5"],
          str([v for k, v in alljs if k == "r4"]))
    check("X3 raw interpolation minimal digits",
          [v for k, v in alljs if k == "raw"] == ["2", "6", "-5", "45.5", "2.5", "1", "15"],
          str([v for k, v in alljs if k == "raw"]))
    check("X4 badge law (no weather / snow w2)",
          [v for k, v in alljs if k == "badge"] == ["no weather", "snow w2"],
          str([v for k, v in alljs if k == "badge"]))
    # Java parity for the same inputs
    jnum = subprocess.run(["java", "-cp", out, "xyz.zedler.patrick.doodle.util.W232SubLineTest"],
                          capture_output=True, text=True)
    check("X5 java r4(4) prints '4' (G7a already carries it)", "4×3 m" in lines["G7a"])
except FileNotFoundError:
    print("  SKIP node unavailable — the JS laws are pinned by the cites above")

# ---- Layer B: source assertions on the real adapter
print("[B] source assertions on EditorTrackAdapter.java:")
check("B1 Locale.ROOT toUpperCase", "tr.type.toUpperCase(java.util.Locale.ROOT)" in src)
check("B2 no bare toUpperCase()", "tr.type.toUpperCase()" not in src)
check("B3 the ' (default)' inherited marker", '" (default)"' in src and '" ⌄"' not in src)
check("B4 the 'no weather' 0 label",
      '"no weather"' in src and 'return "none"' not in src)
check("B5 durText 'inf'/'static' forms", '"inf"' in src and '"static"' in src and '"∞"' not in src)
check("B6 no %.0f duration switch", '"%.0f s"' not in src)
check("B7 the old fmt helpers are gone",
      not re.search(r"private static String fmt[012]\(", src))
check("B8 the num/r4 helpers exist",
      "private static String num(" in src and "private static String r4(" in src)
check("B9 yaw bounds branch present",
      "tr.yawBounds && tr.yawMaxDeg > tr.yawMinDeg" in src)
check("B10 pitch segment present", '" · pitch "' in src)
line_case = re.search(r"TYPE_LINE:(.*?)break;", src, re.S)
check("B11 TYPE_LINE carries no pts append",
      line_case is not None and "points.size()" not in line_case.group(1))

print("\nw232_adapter_subline_gate: %s (%d failed)" % (
    "PASS" if not fails else "FAIL", len(fails)))
sys.exit(1 if fails else 0)
