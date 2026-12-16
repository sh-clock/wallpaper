#!/usr/bin/env python3
"""tools/gen_map_anim_infos.py — W114 (the wallpaper twin's copy of the PoC
W113 law): generate app/src/main/cpp/sh1_anm_map_infos.h from the decomp's
per-overlay HARRY_M*_S*_ANIM_INFOS tables (the engine's own
func_8007E8C0 law: the CURRENT map's rows are copied into
HARRY_BASE_ANIM_INFOS[76+i] at map load, player_control.c:8193-8205 — the
engine previously carried ONLY map0_s00's rows, so any other map's status
rows (CAFE's map0_s01 statuses 110/113/115) read past the table end —
the deterministic CAFE t>=6.2 SIGSEGV class). Same source data + row
transcription as the PoC's tools/gen_map_anim_infos.py (kept in lockstep;
regenerate after any decomp-side table change).

The registry key: the map ANM FILE each overlay loads. The e_MapIdx enum
(map.h:24-71) is a 1:1 parallel ordering with FILE_ANIM_* (file_enum.USA.inc:
62-104): overlay at enum position i loads FILE enum 60+i. The three
CUTSCENE specials (HBM6_S4B/S4C -> map6_s04, HBM7_SLS -> map7_s01) are
loaded directly by the drivers into the same FS_BUFFER_4 (map6_s04_2.c:1953/
2157/3289, map7_s01_2.c:235) — they use their overlay's armed table.

Verbatim row transcription only; no value is invented. Every non-numeric
ANIM_STATUS argument is resolved against the decomp's own enum headers.
"""
import os, re, sys, glob

DEC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..",
                   "silent-hill-decomp")
if not os.path.isdir(DEC):
    DEC = "/home/z/my-project/repos/silent-hill-decomp"
# the twin's engine lives in app/src/main/cpp (the PoC's own copy is src/)
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                   "app", "src", "main", "cpp", "sh1_anm_map_infos.h")

def read(p):
    with open(p, "r", errors="replace") as f:
        return f.read()

# ---- 1. e_MapIdx order (map.h) ------------------------------------------
map_h = read(os.path.join(DEC, "include", "bodyprog", "map", "map.h"))
if not map_h or "e_MapIdx" not in map_h:
    for cand in glob.glob(os.path.join(DEC, "**", "map.h"), recursive=True):
        t = read(cand)
        if "e_MapIdx" in t:
            map_h = t
            break
m = re.search(r"typedef\s+enum\s+_MapIdx\s*\{(.*?)\}\s*e_MapIdx\s*;", map_h, re.S)
if not m:
    sys.exit("FATAL: e_MapIdx not found in map.h")
enum_body = m.group(1)
enum_body = re.sub(r"/\*.*?\*/", "", enum_body, flags=re.S)
mapidx = [s.split("=")[0].strip() for s in enum_body.split(",")]
mapidx = [x[len("MapIdx_"):] if x.startswith("MapIdx_") else x for x in mapidx]
mapidx = [s for s in mapidx if re.match(r"^[A-Za-z_]\w*$", s)]
assert mapidx[0] == "MAP0_S00", mapidx[:3]

# ---- 2. FILE_ANIM_* enum values ------------------------------------------
fe = read(os.path.join(DEC, "include", "main", "file_enum.USA.inc"))
file_enum = {}
for name, val in re.findall(r"(FILE_ANIM_\w+_ANM)\s*=\s*(\d+)", fe):
    file_enum[int(val)] = name
assert 60 in file_enum and 102 in file_enum, "FILE_ANIM enum range missing"

def stem_of(enum_name):
    """FILE_ANIM_HB_M0S00_ANM -> HB_M0S00"""
    return enum_name[len("FILE_ANIM_"):-len("_ANM")]

# overlay enum name -> the map ANM file its boot loads
overlay_file = {}
for pos, e in enumerate(mapidx):
    ev = 60 + pos
    if ev in file_enum:
        overlay_file[e] = stem_of(file_enum[ev]) + ".ANM"

# ---- 3. enum-name resolver for symbolic ANIM_STATUS args -----------------
enum_vals = {}
for hd in glob.glob(os.path.join(DEC, "include", "**", "*.h"), recursive=True):
    txt = None
    try:
        txt = read(hd)
    except Exception:
        continue
    for name, val in re.findall(r"^\s*(\w+)\s*=\s*(\d+)\s*,?\s*$", txt, re.M):
        enum_vals.setdefault(name, int(val))

PLAYBACK = {"Anim_BlendLinear": "anm_blend_linear",
            "Anim_PlayOnce":    "anm_play_once",
            "Anim_PlayLoop":     "anm_play_loop"}

def conv_status(tok):
    tok = tok.strip()
    if tok == "NO_VALUE":
        return "ANM_NO_VALUE"
    m = re.match(r"^ANIM_STATUS\s*\(\s*(.+?)\s*,\s*(true|false)\s*\)$", tok)
    if not m:
        return None
    name, flag = m.group(1).strip(), m.group(2)
    if re.match(r"^\d+$", name):
        val = name
    else:
        if name not in enum_vals:
            return None
        val = str(enum_vals[name])
    return "ANIM_STATUS(%s, %s)" % (val, flag)

def conv_q12(tok):
    tok = tok.strip()
    if ".variableFunc" in tok:
        # Player_VariableAnimDurationGet's OWN default return (the function
        # initial duration = Q12(0.0f), player_control.c:347; the row's
        # anim only ever advances under the pinned-state branches) — the
        # neutral is VERBATIM the function's own un-matched return.
        return "ANM_Q12(0.0f)"
    m = re.match(r"^\{\s*Q12\s*\(\s*([0-9.]+f?)\s*\)\s*\}$", tok)
    if not m:
        return None
    num = m.group(1)
    return "ANM_Q12(%s)" % num

def conv_row(src):
    """one decomp s_AnimInfo initializer row -> the PoC AnmInfo dialect"""
    src = src.strip().rstrip(",").strip()
    if not src:
        return None
    fields = []
    depth, cur = 0, ""
    for ch in src:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "," and depth == 0:
            fields.append(cur); cur = ""
        else:
            cur += ch
    fields.append(cur)
    fields = [f.strip() for f in fields]
    if len(fields) != 7:
        return None
    pf = PLAYBACK.get(fields[0])
    if pf is None:
        return None
    st1 = conv_status(fields[1])
    st2 = conv_status(fields[3])
    q12 = conv_q12(fields[4])
    if st1 is None or st2 is None or q12 is None:
        return None
    third = "1" if fields[2].strip() == "true" else "0"
    kf_start = fields[5].strip()
    kf_end = fields[6].strip()
    if not re.match(r"^(NO_VALUE|-?\d+)$", kf_start):
        kf_start = "ANM_NO_VALUE"
    else:
        kf_start = "ANM_NO_VALUE" if kf_start == "NO_VALUE" else kf_start
    if not re.match(r"^(NO_VALUE|-?\d+)$", kf_end):
        kf_end = "ANM_NO_VALUE"
    else:
        kf_end = "ANM_NO_VALUE" if kf_end == "NO_VALUE" else kf_end
    return "{ %s, %s, %s, %s, %s, %s, %s }," % (pf, st1, third, st2, q12, kf_start, kf_end)

# ---- 4. parse every overlay's anim_info table ----------------------------
tables = {}   # overlayName -> (symbol, [rows])
src_rows = {}
for p in sorted(glob.glob(os.path.join(DEC, "src", "maps", "*", "*_anim_info.c"))):
    overlay = os.path.basename(os.path.dirname(p))          # map0_s01
    txt = read(p)
    m = re.search(r"s_AnimInfo\s+(\w+)\s*\[\s*\d*\s*\]\s*=\s*\{(.*?)\};", txt, re.S)
    if not m:
        continue
    symbol, body = m.group(1), m.group(2)
    rows = []
    for line in body.splitlines():
        mrow = re.match(r"^\s*\{(.*)\},?\s*$", line)
        if not mrow:
            continue
        chunk = mrow.group(1)
        r = conv_row(chunk)
        if r is None:
            # the terminator `{}` row or an unparsable row
            if chunk.strip():
                print("WARN %s: unparsed row: {%s}" % (overlay, chunk[:80]))
            continue
        rows.append(r)
    tables[overlay] = (symbol, rows)

# ---- 5. registry: map ANM file -> overlay table ---------------------------
SPECIALS = {  # the cutscene-direct loads (R1's verbatim evidence)
    "HBM6_S4B.ANM": "map6_s04",
    "HBM6_S4C.ANM": "map6_s04",
    "HBM7_SLS.ANM": "map7_s01",
}
registry = {}
for ov, (sym, rows) in tables.items():
    e = "MAP" + ov[3:].upper()              # map0_s01 -> MAP0_S01
    e = e.replace("MAPTS00", "MAPTS00")      # (test-map overlays pass through)
    if e in overlay_file:
        registry[overlay_file[e]] = ov
for fname, ov in SPECIALS.items():
    if ov in tables:
        registry.setdefault(fname, ov)

hdr = []
hdr.append("/* AUTO-GENERATED by tools/gen_map_anim_infos.py — DO NOT EDIT BY HAND.")
hdr.append(" * Source: silent-hill-decomp src/maps/<overlay>/<overlay>_anim_info.c")
hdr.append(" * (s_AnimInfo HARRY_M*_S*_ANIM_INFOS, VERBATIM row transcription).")
hdr.append(" * The engine's own arm law (func_8007E8C0, player_control.c:8193-8205):")
hdr.append(" *   for (i = 76; animInfos->playbackFunc != NULL; i++, animInfos++)")
hdr.append(" *       HARRY_BASE_ANIM_INFOS[i] = g_MapOverlayHdr.harryMapAnimInfos[i-76];")
hdr.append(" * i.e. the CURRENT map's rows are copied at [76+i] at every map load.")
hdr.append(" * Registry key = the map ANM FILE the overlay loads (e_MapIdx position i")
hdr.append(" * -> FILE enum 60+i; the specials HBM6_S4B/S4C/HBM7_SLS are the")
hdr.append(" * drivers' direct Fs_QueueStartRead loads into the same FS_BUFFER_4).")
hdr.append(" * %d overlays, %d registry files. Regenerate: python3 tools/gen_map_anim_infos.py"
           % (len(tables), len(registry)))
hdr.append(" */")
hdr.append("#ifndef SH1_ANM_MAP_INFOS_H")
hdr.append("#define SH1_ANM_MAP_INFOS_H")
hdr.append("")
hdr.append("typedef struct { const char *file; const AnmInfo *rows; int count; } AnmMapInfoTable;")
hdr.append("")
for ov in sorted(tables):
    sym, rows = tables[ov]
    hdr.append("/* %s (%s) — %d rows */" % (ov, sym, len(rows)))
    hdr.append("static const AnmInfo MI_%s[] = {" % ov)
    for r in rows:
        hdr.append("    " + r)
    hdr.append("};")
    hdr.append("")
hdr.append("/* file -> the overlay's table (the engine's harryMapAnimInfos binding) */")
hdr.append("static const AnmMapInfoTable g_mapAnimInfoTables[] = {")
for f in sorted(registry):
    ov = registry[f]
    hdr.append("    { \"%s\", MI_%s, %d }," % (f, ov, len(tables[ov][1])))
hdr.append("};")
hdr.append("#define SH1_ANM_MAP_TABLES_MAX %d" % len(registry))
hdr.append("#endif")

with open(OUT, "w") as f:
    f.write("\n".join(hdr) + "\n")
print("wrote %s: %d overlays, %d registry files" % (OUT, len(tables), len(registry)))
for f in sorted(registry)[:8]:
    print("  %-16s -> %s (%d rows)" % (f, registry[f], len(tables[registry[f]][1])))
