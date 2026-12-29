#!/usr/bin/env python3
"""W101 — generate the per-DMS driver rate tables (the 43 non-OPEN files)
from tools/room_cutscene_table.json's decomp-proven rows.

Emits src/sh1_dms_dr_tab.h: a flat, name-keyed table of collapsed
(from, rate, cap) rows in state-machine order, plus the accessor used by
sh1_dms.c's generic table driver (sh1_dms_player_step).

The collapse law: consecutive rows with identical (from, rate, cap) are the
SAME timer law across consecutive state steps (CAFE steps 6/7/8 all carry
(0, 7.8, 26)) — one row suffices; the engine walks those steps' other
effects (messages/waits) without changing the timer law.

The playback law (the engine's own, Event_CutsceneTimerAdvance +
the inline MIN/add idioms):
  row = rows[cursor]
  if (timer < row.from) timer = row.from      (the floor clamp-up)
  else { timer += dt*row.rate;
         if (timer > row.cap) { timer = row.cap; cursor++ (the autoAdvance,
                                 timer = nextRow.from on the jump) } }
W107/PR#410 — the walk NEVER rewinds: a cap-cross advances the cursor
and clamps the timer to the cap (floor-clamp only — Event_CutsceneTimer-
Advance.h:21-25,31-41 clampToEnd/autoAdvance; zero downward g_Cutscene_
Timer writes exist in all 24 driver files). A next row's from ABOVE the
running timer is a floor clamp-up on the next tick; a from BELOW it is a
no-op (the timer keeps its value). The table's from is each state's OWN
floor literal (never "derived from the preceding reset" — the fields doc
synced W107). The LAST row's cap is the driver's own exit point (CAFE
308 = 73-1 law; CHRC 253 = totalFrames-1 — PR#416).

W102 — the generator ALSO emits each file's PLAYER anim-status schedule
(the Event_CharaAnimCmdExecute(SetState, &PLAYER_CHARA(), N) rows from
tools/cutscene_anim_status.json): {atQ12, status} pairs, timer-sorted,
plus the map-ANM name/base for the files whose resolved statuses are >=
the map range 76. status -1 = UNRESOLVED (the map's g_MapHeaderTable_38
is unreconstructed in the decomp — the engine's own no-row-matching
write-nothing law; every other status value is resolved through the full
decomp chain, cites in the json).
W134-W2a (the walk-A integration): the generator ALSO compiles the
tools/driver_semantics.json driver-semantics + the A7 chain fields
into the same header (the compiled driver-semantics tables — the
GLB-embed fallback for a loose-file boot + the chain/spawns2/dmsLoads/
machineSets/dispatch/npcSetState data the W127-era embeds do not carry;
the GLB embed path re-embeds separately — glb_dms_embed.py's parser
reads ONLY k_dmsTabRows/k_dmsTabAnims/k_dmsTabFiles, which this
generator keeps byte-compatible).
W135-A1 (the skip gates): the generator ALSO compiles the skipGates[]
rows (the pre-switch Pad_ButtonClickedBind(skip) blocks, 31 driver
fns — the extractor's fn-local enum resolution) into k_semCSkipGates +
the per-driver skipGates/nSkipGates index fields — the runtime's
PRE-SWITCH gate source (sh1_dms_sem_walk's sem_skip_gate, consumed
EVERY tick before the step dispatch).
"""
import json, logging, os, re, sys

log = logging.getLogger("gen_cutscene_drivers")


def _log_setup(argv):
    """Log law (W155): default WARNING (quiet success); -v INFO; -vv
    DEBUG. This tool takes no positional argv — the -v/-vv tokens are
    only counted."""
    lvl = logging.WARNING
    for a in argv:
        if a in ("-v", "--verbose"):
            lvl = logging.INFO
        elif a in ("-vv", "--debug"):
            lvl = logging.DEBUG
    logging.basicConfig(level=lvl, format="%(levelname)s %(message)s")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "tools", "room_cutscene_table.json")
ANIM = os.path.join(ROOT, "tools", "cutscene_anim_status.json")
DST = os.path.join(ROOT, "src", "sh1_dms_dr_tab.h")
SEM = os.path.join(ROOT, "tools", "driver_semantics.json")
NPCSEM = SEM  # the npcSetState block rides the same JSON (W134-W2a/5)

def q12(v):
    # W183 (the truncation law): the source literals flow through
    # TO_FIXED/Q12 = (s32)((x) * (1 << 12)) — fixed_point.h:30-31, the
    # C cast TRUNCATES toward zero (Q12(0.3f) = 1228, Q12(0.2f) = 819,
    # Q12(0.1f) = 409) — the old round() shifted every fractional
    # literal up (1229/819.2/409.6→410-era rows: the LAST3 interval
    # 1229 ≠ the engine's 1228, 7 of 8 pool coords +1).
    return int(v * 4096.0)

def main():
    _log_setup(sys.argv[1:])
    t = json.load(open(SRC))
    files = {}  # base name (no .DMS) -> ordered collapsed rows
    seen_boot = {}
    for k, v in t["overlays"].items():
        for row in v:
            base = row["dms"][:-4] if row["dms"].endswith(".DMS") else row["dms"]
            rates = row.get("rates") or []
            rows = []
            for r in rates:
                fr, rt, cp = q12(r["from"]), q12(r["rate"]), q12(r["cap"])
                if rows and rows[-1] == (fr, rt, cp):
                    continue  # the same law across consecutive steps
                rows.append((fr, rt, cp))
            if not rows:
                continue
            if base in files:
                # continuation/second boot of the same file (PARK has 4 rows):
                # keep the FIRST schedule (the primary boot); the engine's
                # own continuation rows re-enter the same driver.
                continue
            files[base] = rows
    # OPEN has its own full sub-machine driver in sh1_dms.c — skip here.
    files.pop("OPEN", None)

    # W102: the per-file PLAYER anim-status schedule (timer-sorted rows
    # {at, status}; -1 = unresolved — no write at runtime).
    anim = {}
    try:
        anim = json.load(open(ANIM))
    except (OSError, ValueError):
        pass  # no anim json — emit the empty schedules
    for base in list(anim.keys()):
        if base not in files:
            anim.pop(base)  # only the files the rates table carries

    out = []
    out.append("/* GENERATED by tools/gen_cutscene_drivers.py from")
    out.append(" * tools/room_cutscene_table.json (the decomp-proven rows)")
    out.append(" * — do not edit by hand; regenerate instead.")
    out.append(" * W101: the 43 non-OPEN DMS drivers' timer schedules.")
    out.append(" * Each file's rows are in state-machine order, duplicates")
    out.append(" * collapsed (one row = one distinct timer law). */")
    out.append("#ifndef SH1_DMS_DR_TAB_H")
    out.append("#define SH1_DMS_DR_TAB_H")
    out.append("")
    out.append("typedef struct { int32_t fromQ12, rateQ12, capQ12; } Sh1DmsTabRow;")
    out.append("/* W102: the file's PLAYER anim-status rows — the SetState")
    out.append(" * schedule, timer-sorted (the LAST atQ12 <= timer wins —")
    out.append(" * the same edge-triggered law OPEN's Sh1DmsDriverAnim uses).")
    out.append(" * status -1 = UNRESOLVED (the map table unreconstructed in")
    out.append(" * the decomp — the engine's no-match writes NOTHING). */")
    out.append("typedef struct { int32_t atQ12; int32_t status; } Sh1DmsTabAnim;")
    all_rows = []
    names = sorted(files.keys())
    starts = {}
    for name in names:
        starts[name] = len(all_rows)
        all_rows.extend(files[name])
        all_rows.append((0, 0, -1))  # the terminator (capQ12 -1)
    out.append("static const Sh1DmsTabRow k_dmsTabRows[] = {")
    for fr, rt, cp in all_rows:
        out.append("    { %d, %d, %d }," % (fr, rt, cp))
    out.append("};")
    out.append("")
    # W102: the flat anim-row pool + the per-file anim spans
    all_anims = []
    anim_starts = {}
    for name in names:
        arows = [(q12(r["at"]), int(r["status"]))
                 for r in (anim.get(name, {}).get("rows") or [])]
        anim_starts[name] = len(all_anims)
        all_anims.extend(arows)
    out.append("static const Sh1DmsTabAnim k_dmsTabAnims[] = {")
    for at, st in all_anims:
        out.append("    { %d, %d }," % (at, st))
    out.append("};")
    out.append("")
    out.append("typedef struct { const char *name; int first; int count;")
    out.append("                           int animFirst; int animCount;")
    out.append("                           const char *mapAnmName; int32_t mapAnmBaseKf; } Sh1DmsTabFile;")
    out.append("static const Sh1DmsTabFile k_dmsTabFiles[] = {")
    for name in names:
        rows = files[name]
        ent = anim.get(name, {})
        arows = ent.get("rows") or []
        anm = ent.get("mapAnm") or {}
        anmName = anm.get("name")
        anmBase = anm.get("baseKf", 676)
        out.append('    { "%s", %d, %d, %d, %d, %s, %d },'
                  % (name, starts[name], len(rows), anim_starts[name], len(arows),
                     ('"%s"' % anmName) if anmName else "NULL", anmBase))
    out.append("    { NULL, 0, 0, 0, 0, NULL, 0 }")
    out.append("};")
    out.append("")
    emit_w2a(out, t, files, anim)
    out.append("#endif /* SH1_DMS_DR_TAB_H */")
    open(DST, "w").write("\n".join(out) + "\n")
    log.info("wrote %s: %d files, %d rate rows, %d anim rows",
             DST, len(names), len(all_rows), len(all_anims))

# ---------------------------------------------------------------------
# W134-W2a: the A7 driver-semantics compiled tables (the walk-A data).
#
# THE SOURCES (tools/driver_semantics.json, the gen_driver_semantics.py
# decomp sweep — the W134-A7 extractor wave landed the fields):
#   timerSteps[].clampToEnd/autoAdvance  — the VERBATIM
#       Event_CutsceneTimerAdvance.h:33-41 bools, per case (A2-D2);
#   timerSets[] with raw "NO_VALUE"      — the DMS-off sentinel (D-10:
#       the =NO_VALUE writes freeze the DMS body — map0_s00_2.c:197);
#   spawns2[] — the modelLoad/slotSpawn/slotDespawn/anmRestore rows of
#       func_800E9260/9444/9490/94C0/94F4 (E10/E11/E12 — the god never
#       loaded); a modelLoad of an animDataIdx 4/5 row carries
#       anmSwapDuring{base,last} (the *_LAST animFileIdx window);
#   dmsLoads[] — the Fs_QueueStartRead(FILE_ANIM_*_DMS) rows (D-1: the
#       mid-walk DMS container swap AMUSE2->AMUSE2B; the finale's
#       LAST12/LAST5/ENDC hand-offs);
#   machineSets[]/dmsIndexWrites[] — the D_800F4805/D_800F4806 writes
#       (the master's own state);
#   fnGroups[].dispatch — "event" (a separate g_MapEventFuncs row) vs
#       "sequential" (a CALLED sub-driver) — A1 §6 D-2a (PARK's 4 fns
#       are 4 separate map events; the walk must not concatenate);
#   chain{} — the master chain (func_800E3390's D_800F4805 ending
#       dispatch, A6 root cause 1: "the majority of the end doesn't
#       play" = the chain is not mapped);
#   npcSetState{} — the per-driver NPC-only SetState summary (161 rows/
#       30 drivers — the hand-written k_dmsNpcSetStateFiles covered
#       only NURSE1+NURSE2).
#
# THE LAW (the emission): every row is emitted verbatim (the values,
# the fnGroup keying, the step numbers) with the twin overlays deduped
# by full row content (the D-11 class). The compiled tables feed the
# sh1_dms.c walk as (a) the loose-file fallback (the no-embed boot arms
# the semantics walk straight from the compiled data) and (b) THE source
# for the chain/spawns2/dmsLoads/machineSets/dispatch/npcSetState
# fields the W127-era GLB embeds do not carry (the GLB embed path
# re-embeds separately — glb_dms_embed.py is untouched by W2a; its
# parse_dr_tab_h() reads only k_dmsTabRows/k_dmsTabAnims/k_dmsTabFiles,
# which the sections above keep byte-compatible).
# ---------------------------------------------------------------------
def _dedupe(rows, key):
    """the twin-overlay dedupe (D-11): rows equal by full content drop."""
    out_r, seen = [], set()
    for r in rows:
        k = key(r)
        if k in seen:
            continue
        seen.add(k)
        out_r.append(r)
    return out_r

def _rowkey(r, fields):
    return tuple(tuple(v) if isinstance(v, list) else v
                 for v in (r.get(f) for f in fields))

# W157: the sfxCall form codes (the compiled Sh1SemCSfx.form):
# 0 = SD_Call(id) (sd_call.c:105-149 task dispatch), 1 = Sd_SfxStop(id)
# (sd_call.c:658-660), 2 = Sfx_WithFlagsPlay(id, NULL, Q8_CLAMPED(1.0f),
# Mono|NoDistAtten) (sfx.c:151-202 — collapses to Sd_SfxPlay(id, 0, 0)).
SFX_FORMS = {None: 0, "stop": 1, "withFlagsMonoNoDist": 2}

def _sfx_form(r):
    f = r.get("form")
    if f not in SFX_FORMS:
        raise SystemExit("gen_cutscene_drivers: unknown sfxCall form %r "
                         "(the W157 form set is closed)" % (f,))
    return SFX_FORMS[f]


# W183-E1b (the E-SPLIT surface): the map-event field resolvers — the
# SAME token laws src/sh1_mapdata.c's parse carries (the GLB mapData and
# the compiled tables must agree on every field).
#   _flag_idx: "EventFlag_305" -> 305, "EventFlag_None" -> 0, a NAMED
#   member (EventFlag_M4S01_...) -> -1 (the never-set form: the plain
#   numbers resolve, the named flags stay unresolved — engine-faithful
#   for a fresh session whose savegame never set them).
#   _trig_type: e_EventTriggerType (map.h:149-157) — EndOfArray -1 /
#   Tick 0 / TouchAabb 1 / TouchFacing 2 / TouchObbFacing 3 / TouchObb 4.
#   _act_type: e_EventActivationType (map.h:140-146) — None 0 /
#   Exclusive 1 / Button 2 / Item 3.
#   _tflags: e_AreaTransitionFlags (map.h:160-166) — the '|'-combined
#   token form ORs the member bits (UnfreezeWorld 1 / SkipFadeIn 2 /
#   SkipAmbienceUpdate 4), a plain int stays verbatim.
def _flag_idx(tok):
    tok = str(tok or "")
    if tok == "EventFlag_None":
        return 0
    if tok.startswith("EventFlag_") and tok[10].isdigit():
        return int(tok[10:])
    return -1

def _trig_type(tok):
    return {"EventTriggerType_EndOfArray": -1,
            "EventTriggerType_Tick": 0,
            "EventTriggerType_TouchAabb": 1,
            "EventTriggerType_TouchFacing": 2,
            "EventTriggerType_TouchObbFacing": 3,
            "EventTriggerType_TouchObb": 4}.get(str(tok or ""), 0)

def _act_type(tok):
    return {"EventActivationType_Exclusive": 1,
            "EventActivationType_Button": 2,
            "EventActivationType_Item": 3}.get(str(tok or ""), 0)

def _tflags(tok):
    tok = str(tok or "")
    if not tok:
        return 0
    if not tok.startswith("AreaTransitionFlag_"):
        try:
            return int(tok)
        except ValueError:
            return 0
    bits = 0
    for part in tok.split("|"):
        bits |= {"AreaTransitionFlag_UnfreezeWorld": 1,
                 "AreaTransitionFlag_SkipFadeIn": 2,
                 "AreaTransitionFlag_SkipAmbienceUpdate": 4}.get(part.strip(), 0)
    return bits


# W155-A (the T2-A repair): THE GUARD-CLASS BRANCH LAW — the class of a
# savegame-guarded row derives from the guard text's BRANCH STRUCTURE
# (the decomp's own C semantics), never from which token the string
# starts with. The headless default replays every savegame flag FALSE
# (the fresh-game walk), so the question per row is: does the row's
# branch FIRE under all-flags-FALSE? The guard text the extractor's
# sweep_cases builds is a chain of branch components joined by " && ":
#   "if (COND) { && if (COND2) {"        — the row sits in the TRUE
#                                         branch of COND2 under COND
#   "COND { && else (of CHAIN) {"        — the row sits in the ELSE of
#                                         CHAIN's own last if (the chain
#                                         embeds the full guard the
#                                         matching if carried when its
#                                         block closed)
# A component "if (COND)" fires under all-flags-FALSE iff COND requires
# no flag TRUE: a NON-negated Savegame_EventFlagGet term requires it
# (rejected); a negated term — !Savegame_EventFlagGet — fires exactly
# when the flag IS FALSE (fires in the default); a condition with no
# savegame term at all is runtime-only (the walk cannot evaluate it —
# the class answers only the FLAG question, so it does not block).
# A component "else (of CHAIN)" fires under all-flags-FALSE iff the
# CHAIN's own LAST if-component DOES require a flag TRUE (the else of a
# flag-TRUE if fires when the flag is FALSE; the else of a negated-flag
# if needs the flag TRUE — rejected).
# The row is class 2 (fires in the default) when EVERY component fires,
# class 1 (the loud reject) when ANY component requires a flag TRUE.
# The two rows the old `starts with "if ("` heuristic misclassed: UFO5
# case 10's ELSE (map6_s02_2.c:509-521 — the else of the inner flag-469
# if nested under the outer D_800D3C8C > Q12(8.0f) guard: the row is the
# flags-FALSE branch, stepSet(0, 11) at :516-519) and GARAGE1 case 6
# (map5_s03_2.c:372-381 — `if (steps != 6 && !Savegame_EventFlagGet(
# EventFlag_204))`: the TRUE branch fires exactly when flag 204 is FALSE
# — the "Skip next step if event flag not set" comment's own law). The
# loader in src/sh1_dms.c (sh1_dms_glb_tab_load's stepSet parse) carries
# the SAME rule — the two implementations must agree.

def _guard_split(g):
    """split a guard chain into its branch components at depth-0
    ' && '. Round-paren depth ONLY: the components' trailing ' {' and
    the nested chains inside an 'else (of ...)' wrapper never open
    split depth (braces are not C-expression nesting for this grammar)."""
    comps, depth, cur, i, n = [], 0, "", 0, len(g)
    while i < n:
        if depth == 0 and g.startswith(" && ", i):
            if cur.strip():
                comps.append(cur.strip())
            cur = ""
            i += 4              # len(" && ") — space, &, &, space
            continue
        c = g[i]
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
        cur += c
        i += 1
    if cur.strip():
        comps.append(cur.strip())
    return comps


def _guard_cond_of_if(comp):
    """the condition text of an `if (COND) {` component — its first
    paren-balanced group."""
    j = comp.find("(")
    if j < 0:
        return ""
    depth, k = 0, j
    while k < len(comp):
        if comp[k] == "(":
            depth += 1
        elif comp[k] == ")":
            depth -= 1
            if depth == 0:
                return comp[j + 1:k]
        k += 1
    return comp[j + 1:]


def _guard_cond_requires_flag_true(cond):
    """True when the condition carries a NON-negated
    Savegame_EventFlagGet term (the branch needs that flag TRUE); every
    negated term (!Savegame_EventFlagGet) needs its flag FALSE — no flag
    requirement blocks the all-flags-FALSE default."""
    out, i = False, 0
    while True:
        k = cond.find("Savegame_EventFlagGet", i)
        if k < 0:
            return out
        j = k - 1
        while j >= 0 and cond[j] in " \t":
            j -= 1
        if j < 0 or cond[j] != "!":
            out = True
        i = k + len("Savegame_EventFlagGet")


def _guard_comp_fires_in_default(comp):
    """True when the component's branch is taken under every savegame
    flag FALSE (see the W155-A law above)."""
    if comp.startswith("else"):
        j = comp.find("else (of ")
        if j < 0:
            return False        # an opaque else — the honest reject
        k = j + len("else (of ")
        depth, end = 1, k
        while end < len(comp):
            if comp[end] == "(":
                depth += 1
            elif comp[end] == ")":
                depth -= 1
                if depth == 0:
                    break
            end += 1
        chain = comp[k:end]
        ifcs = [c for c in _guard_split(chain) if c.startswith("if (")]
        if not ifcs:
            return False
        # the else of a flag-TRUE if fires when the flag is FALSE
        return _guard_cond_requires_flag_true(
            _guard_cond_of_if(ifcs[-1]))
    if comp.startswith("if"):
        return not _guard_cond_requires_flag_true(
            _guard_cond_of_if(comp))
    return False                # an opaque component — the honest reject


def guard_class(g):
    """the guard class from the branch law: 0 none; 1 = some component
    requires a flag TRUE (the loud reject); 2 = every component fires
    under all-flags-FALSE; 3 = the Sd_AudioStreamingCheck hold; 4 =
    another guarded form; W156-D: 5/6 = the counter form — a bespoke
    static counter tested against a Q12 threshold
    (`D_800D2734 > Q12(2.0f)`, `D_800D3C8C > Q12(8.0f)`); the threshold
    rides the row (counterhold); the branch side decides the class: a
    savegame flag TRUE branch = 6 (the headless flags-FALSE default
    rejects), the else side or no flag clause = 5 (fires at the threshold
    in the walk's counter stage)."""
    if not g:
        return 0
    if re.search(r"\bD_\w+\s*>\s*Q12\(", g):
        if "Savegame_EventFlagGet" in g and "else (of" not in g:
            return 6
        return 5
    if "Savegame_EventFlagGet" in g:
        for c in _guard_split(g):
            if not _guard_comp_fires_in_default(c):
                return 1
        return 2
    if "Sd_AudioStreamingCheck" in g:
        return 3
    return 4


def emit_w2a(out, tab, files, anim):
    try:
        sem = json.load(open(SEM))
    except (OSError, ValueError) as e:
        raise SystemExit("gen_cutscene_drivers: %s unreadable (%s) — the "
                         "W2a tables need the driver-semantics JSON" %
                         (SEM, e))
    drivers = sem.get("drivers") or {}

    # ---------- 1. THE TIMER BOOLS (k_dmsTabLaws) ----------------------
    # per generated rate row (the collapsed (from,rate,cap) triple), the
    # law of the LAST timerSteps row the sweep carries with that triple
    # in state order (the class's exit row — the same law the hand-
    # written W118-P0 overlays encoded for NURSE1/NURSE2) + the
    # concurrent Event_WaitTimer seconds from the waits[] row at a step
    # the collapsed row covers. A triple with no timerSteps row keeps
    # the standing (clamp, advance) default — emitted as {1,1} with the
    # row marker so the walk's law is self-describing.
    out.append("/* ---- W134-W2a/2: THE TIMER BOOLS — the VERBATIM")
    out.append(" * Event_CutsceneTimerAdvance clampToEnd/autoAdvance per")
    out.append(" * collapsed rate row (the class-exit row of the sweep's")
    out.append(" * timerSteps with that triple; the concurrent WaitTimer's")
    out.append(" * seconds from the waits[] row at a covered step).")
    out.append(" * Generated from tools/driver_semantics.json — the")
    out.append(" * hand-written W118-P0 NURSE1/NURSE2 overlays replaced. */")
    out.append("typedef struct { int8_t clampToEnd; int8_t autoAdvance;")
    out.append("                float waitSeconds; int8_t hasRow; } Sh1DmsTabLaw;")
    all_laws, law_files = [], []
    # the rates' own consecutive-collapse WITH the step ranges (the same
    # collapse main() runs — kept here so the waitSeconds attributes to
    # the row's OWN covered steps, never a same-triple later case:
    # NURSE2's case-13 (101,152) terminal row must NOT inherit case-9's
    # 0.3 s wait)
    def collapsed_rates(name):
        for k, v in tab["overlays"].items():
            for row in v:
                base = row["dms"][:-4] if row["dms"].endswith(".DMS") else row["dms"]
                if base != name:
                    continue
                rates = row.get("rates") or []
                outv, spans = [], []
                for r in rates:
                    fr, rt, cp = q12(r["from"]), q12(r["rate"]), q12(r["cap"])
                    if outv and outv[-1] == (fr, rt, cp):
                        spans[-1].append(r.get("step"))
                        continue
                    outv.append((fr, rt, cp))
                    spans.append([r.get("step")])
                return outv, spans
        return [], []
    for name in sorted(files.keys()):
        e = drivers.get(name) or {}
        tsteps = e.get("timerSteps") or []
        waitsr = e.get("waits") or []
        rrows, rspans = collapsed_rates(name)
        laws = []
        for i, (fr, rt, cp) in enumerate(rrows):
            # the LAST timerSteps row with this triple (the exit row)
            law = None
            for t in tsteps:
                if (t.get("fromQ12") == fr and t.get("rateQ12") == rt
                        and t.get("capQ12") == cp):
                    law = t
            # the concurrent WaitTimer at a step THIS collapsed row
            # covers (the row's own step range — the first covered
            # step's wait, the engine's case-body pairing) — EXCEPT the
            # msg-gated state-exit class: the hand-written W118-P0 note
            # (NURSE1 case 4's Q12(0.8) is msg 17's gate; encoding it
            # as the row's wait floor-jumps the timer 8 -> 22 at 0.8 s
            # — the engine's timer never jumps inside the segment)
            ws = 0.0
            msgsteps = set(m.get("step") for m in (e.get("msgs") or []))
            if law is not None:
                covered = set(rspans[i])
                for w in waitsr:
                    if (w.get("step") in covered
                            and w.get("step") not in msgsteps):
                        ws = (w.get("secondsF")
                              if w.get("secondsF") is not None
                              else (w.get("seconds") or 0) / 4096.0)
            if law is None:
                laws.append((1, 1, ws, 0))   # the standing default
            else:
                laws.append((1 if law.get("clampToEnd") else 0,
                             1 if law.get("autoAdvance") else 0,
                             ws, 1))
        law_files.append((name, len(all_laws), len(laws)))
        all_laws.extend(laws)
    out.append("static const Sh1DmsTabLaw k_dmsTabRowLaws[] = {")
    for (cl, aa, ws, hr) in all_laws:
        out.append("    { %d, %d, %sf, %d }," % (cl, aa, repr(float(ws)), hr))
    out.append("};")
    out.append("typedef struct { const char *name; int first; int count; }"
               " Sh1DmsTabLawFile;")
    out.append("static const Sh1DmsTabLawFile k_dmsTabLawFiles[] = {")
    for (name, first, count) in law_files:
        out.append('    { "%s", %d, %d },' % (name, first, count))
    out.append("    { NULL, 0, 0 }")
    out.append("};")
    out.append("")

    # ---------- 2. THE NPC SetState TABLE (k_dmsNpcSetState*) ----------
    # the npcSetState block: the per-driver NPC-only SetState rows,
    # twins deduped, timer-sorted by the AT-THE-STEP-ENTRY derivation
    # (the standing timer when the case body fires = the prior row's cap
    # or the earlier timerSet's value — the hand-written table's own
    # documented class: NURSE1 case 8 @ t=20, case 11 @ t=21 (the case-
    # 8 timerSet), case 17 @ t=132 (case 16's cap)).
    ns = (sem.get("npcSetState") or {}).get("drivers") or {}
    out.append("/* ---- W134-W2a/5: THE NPC SetState TABLE — the")
    out.append(" * npcSetState block (the NPC-only SetState rows, 161")
    out.append(" * rows/30 drivers; the twins deduped). atQ12 = the")
    out.append(" * standing DMS timer at the case entry (the prior cap /")
    out.append(" * the earlier timerSet — the hand-written table's own")
    out.append(" * documented approximation class). The consumer maps")
    out.append(" * the slot through the walk's own slot table (A1 §6")
    out.append(" * D-9's resolution — the chara + controller status at")
    out.append(" * the fire, not a baked name). */")
    out.append("typedef struct { int32_t atQ12; int16_t npc; int16_t state; }"
               " Sh1DmsNpcSetState;")
    all_npc, npc_files = [], []
    for name in sorted(ns.keys()):
        e = drivers.get(name) or {}
        tsteps = _dedupe(e.get("timerSteps") or [],
                        lambda t: _rowkey(t, ["fnGroup", "step", "fromQ12",
                                              "rateQ12", "capQ12",
                                              "clampToEnd", "autoAdvance",
                                              "handMin", "floorQ12"]))
        tsets = _dedupe(e.get("timerSets") or [],
                        lambda t: _rowkey(t, ["fnGroup", "step", "valueQ12"]))
        rows = _dedupe(ns[name].get("rows") or [],
                       lambda r: _rowkey(r, ["fnGroup", "step", "target",
                                             "state"]))
        rowv = []
        for r in rows:
            fg, s = r.get("fnGroup", 0), r.get("step", 0)
            at = 0
            for t in tsteps:
                if t.get("fnGroup", 0) == fg and t.get("step", 0) < s:
                    at = t.get("capQ12", 0)
            for t in tsets:
                if t.get("fnGroup", 0) == fg and t.get("step", 0) < s:
                    v = t.get("valueQ12", 0)
                    if v is not None and v >= 0 and v > at:
                        at = v
            npc = int(str(r.get("target", "NPC0"))[3:]) \
                if str(r.get("target", "")).startswith("NPC") else 0
            rowv.append((at, npc, r.get("state", 0)))
        rowv.sort()
        npc_files.append((name, len(all_npc), len(rowv)))
        all_npc.extend(rowv)
    out.append("static const Sh1DmsNpcSetState k_dmsNpcSetStateRows[] = {")
    for (at, npc, st) in all_npc:
        out.append("    { %d, %d, %d }," % (at, npc, st))
    out.append("};")
    out.append("static const struct { const char *file; int first; int count; }"
               " k_dmsNpcSetStateFiles[] = {")
    for (name, first, count) in npc_files:
        out.append('    { "%s", %d, %d },' % (name, first, count))
    out.append("    { NULL, 0, 0 }")
    out.append("};")
    out.append("")

    # ---------- 3. THE COMPILED DRIVER-SEMANTICS TABLES ---------------
    # the full walk data (the W127 row kinds + the A7 row kinds) — the
    # loose-file fallback + the chain segments' uniform source.
    pools = {"cmds": [], "adj": [], "pages": []}
    def pool_cmd(v):
        pools["cmds"].append(int(v)); return len(pools["cmds"]) - 1
    def pool_adj(v):
        pools["adj"].append(int(v)); return len(pools["adj"]) - 1
    def pool_page(v):
        pools["pages"].append(v); return len(pools["pages"]) - 1

    out.append("/* ---- W134-W2a/1+3: THE COMPILED DRIVER-SEMANTICS TABLES")
    out.append(" * (the walk's own row kinds, verbatim from")
    out.append(" * tools/driver_semantics.json; the twins deduped by full")
    out.append(" * row content — the D-11 class). The GLB embed stays")
    out.append(" * FIRST for the fields it carries; these tables are the")
    out.append(" * loose-file fallback + the A7-field source. */")
    out.append("typedef struct { int16_t step, fnGroup; int32_t msgIdx;")
    out.append("  int16_t nAudio, cmdsFirst, nAdj, adjFirst, nPages,"
               " pagesFirst;")
    # W161-F3: the timer guard (msgs gated on g_Cutscene_Timer >= Q12(x)
    # — map6_s04_2.c:2581); hasTimerGe = 0 for every unguarded row
    out.append("  int8_t plain; int32_t timerGeQ12; int8_t hasTimerGe; } Sh1SemCMsg;")
    out.append("typedef struct { int16_t step, fnGroup, state;")
    out.append("  int8_t playbackGate;"   # W175: 1 = the
               # Player_AnimPlaybackStateGet() Active->End
               # transition gate (func_800E4714 case 3,
               # map7_s03_3.c:5889-5896, the corpus' ONE site) -
               # fires at the End tick, not the step's entry
               )
    out.append("  char target[12]; } Sh1SemCState;")
    out.append("typedef struct { int16_t step, fnGroup, kind;"
               " int8_t rosterShared, hasPos;"
               " int32_t xQ12, zQ12, rotYQ312; int16_t stateStep;"
               " int16_t spawnFlags;"
               " char chara[24]; } Sh1SemCSpawn;")
    out.append("typedef struct { int16_t step, fnGroup; int8_t kind, slot,"
               " guard;"
               " const char *swapStem; char chara[24]; } Sh1SemCSpawn2;")
    out.append("typedef struct { int16_t step, fnGroup; double seconds; }"
               " Sh1SemCWait;")
    out.append("/* W157: form — 0 SD_Call (sd_call.c:105-149) / 1 Sd_SfxStop"
               " (sd_call.c:658-660) /")
    out.append(" * 2 Sfx_WithFlagsPlay(NULL, full-vol, Mono|NoDistAtten)"
               " (sfx.c:151-202). */")
    out.append("typedef struct { int16_t step, fnGroup; int32_t sfxId;"
               " int8_t form; int32_t timerGuardQ12; int8_t timerGuardOp; }"
               " Sh1SemCSfx;")
    out.append("typedef struct { int16_t step, fnGroup; int32_t fromQ12,"
               " rateQ12, capQ12; int8_t clamp, autoAdv, handMin;"
               " int32_t floorQ12; } Sh1SemCTimer;")
    out.append("/* W187 (the HERO anim-clock audit): KITCHEN1's OWN timer "
               "law -- g_Cutscene_Timer = PLAYER_CHARA().model.anim.time - "
               "Q12(Player_AnimGetSomething()) (map7_s02_2.c:1489/:1512/"
               ":1551/:1561): the hero's OWN animation drives the cutscene "
               "clock (the anim kf past the CURRENT status row's "
               "startKeyframeIdx, Player_AnimGetSomething player_control.c:"
               "8561-8564). activeGate: the case-4 form's own "
               "`if (PLAYER_CHARA().model.anim.status & 1)` guard (:1487 -- "
               "the ACTIVE bit; the write is SKIPPED while the blend-in "
               "half is current). capQ12 >= 0: the cap-if's own advance "
               "(clampToEnd: the `g_Cutscene_Timer = Q12(cap)` re-write; "
               "sfxId >= 0: the SD_Call inside the same cap-if, case 7's "
               "Sfx_XaAudio635 :1554). */")
    out.append("typedef struct { int16_t step, fnGroup; int8_t activeGate,"
               " clampToEnd; int32_t capQ12; int32_t sfxId; }"
               " Sh1SemCAnimTimer;")
    out.append("typedef struct { int16_t step, fnGroup; int8_t fadeOut;"
               " int8_t cmd; int8_t fadeType; double timestepF;"
               " int32_t timestepQ12; int32_t timerGuardQ12; } Sh1SemCFade;")
    out.append("typedef struct { int16_t step, fnGroup; int8_t gated; }"
               " Sh1SemCStepRow;")
    out.append("typedef struct { int16_t step, fnGroup; int8_t falls; }"
               " Sh1SemCFall;")
    out.append("typedef struct { int16_t step, fnGroup, law;"
               " const char *track; } Sh1SemCCrossF;")
    out.append("/* W181 (the S3/BGM family remainder): the sticky "
               "map-header Bgm_SongChange write (bgm_update.c:361-367)."
               " */")
    out.append("typedef struct { int16_t step, fnGroup;"
               " const char *track; } Sh1SemCSongChange;")
    out.append("typedef struct { int16_t fnGroup, lo, hi; }"
               " Sh1SemCRumble;")
    out.append("typedef struct { int16_t step, fnGroup, scriptIdx;"
               " int16_t strength; } Sh1SemCVibPlay;")
    out.append("typedef struct { int16_t step, target, fnGroup, guard; "
               "int32_t holdQ12; } Sh1SemCJump;")
    out.append("typedef struct { int16_t step, cls, fnGroup; }"
               " Sh1SemCAGate;")
    out.append("typedef struct { int16_t step, fnGroup, npc;"
               " char name[8]; } Sh1SemCDmsRead;")
    out.append("typedef struct { int16_t step, fnGroup, npc; int8_t op; }"
               " Sh1SemCClear;")
    # W155: THE ANIM-FLAG ROWS — Model_AnimFlagsSet/Clear(&<target>.model,
    # AnimFlag_Visible) (model.h:109-118). set: 1 = Set, 0 = Clear.
    # AnimFlag_Visible is the chara DRAW gate (game_sys_states.c:173-179
    # for the player, npc_main.c:362-365 for the NPCs).
    out.append("typedef struct { int16_t step, fnGroup; int8_t set;"
               " char target[12]; } Sh1SemCAnimFlag;")
    # W155: THE POSITIONAL SFX ROWS — Sfx_WithFlagsPlay(sfxId, &pos, vol,
    # flags) (sfx.c:151-204). xQ12/yQ12/zQ12 = the Q12_VECTOR3 source
    # position (q19_12); volQ8 = the q23_8 volume; flags = the SfxFlag
    # bitmask (sfx.h:9-12).
    out.append("typedef struct { int16_t step, fnGroup; int32_t sfxId;"
               " int32_t xQ12, yQ12, zQ12; int32_t volQ8; int8_t flags; }"
               " Sh1SemCSfxPos;")
    out.append("typedef struct { int16_t step, fnGroup, state;"
               " int8_t form; char target[12]; } Sh1SemCAwait;")
    # W148: the timer_C6 ramp rows — the SubCharacter fade factor (the
    # WorldGfx_CharaDraw dim law, draw.c:1250-1295). op: 0 grow (+rate*dt),
    # 1 decay (-rate*dt), 2 set (valueQ12); capQ12/floorQ12 = -1 = no
    # clamp block (the follow-up `if (> Q12(1.0f))` / `< 0` test).
    out.append("typedef struct { int16_t step, fnGroup, npc; int8_t op; "
               "int16_t rateQ12, capQ12, floorQ12; int32_t valueQ12; "
               "int8_t firesStepReset; } Sh1SemCTimerC6;")
    out.append("typedef struct { int16_t step, fnGroup; int32_t valueQ12;"
               " int8_t guard; } Sh1SemCTimerSet;")
    out.append("typedef struct { int16_t step, fnGroup; char file[24];"
               " int8_t guard, buf; } Sh1SemCDmsLoad;")
    out.append("typedef struct { int16_t step, fnGroup; int8_t write;"
               " int32_t value; } Sh1SemCMachine;")
    out.append("typedef struct { int16_t step, fnGroup; int32_t value; }"
               " Sh1SemCDmsIndex;")
    out.append("/* W135-A1: THE SKIP GATE — the pre-switch Pad_ButtonClicked"
               "Bind(skip) blocks (31 driver fns; the A1 census §2.4 —")
    out.append(" * map7_s01_2.c:223-227 NURSE1 `Pad(skip) && steps >= 4 &&"
               " <= 20 -> SysWork_StateStepSet(0, 22)`;")
    out.append(" * map0_s00_2.c:95-102 OPEN `steps >= 3 && < 13 -> skip ="
               " true; SysWork_StateStepReset()`) — consumed at the")
    out.append(" * PRE-SWITCH position EVERY tick, BEFORE the step dispatch"
               " (the engine's own block order). kind: 0 =")
    out.append(" * SysWork_StateStepSet(0,N) (target = N); 1 = the RESET"
               " form (target -1 = the NO_VALUE default-clause")
    out.append(" * sentinel); 2 = the raw `sysStateSteps[0] = N` form"
               " (SQSU, map4_s01_2.c:1148-1153, with the")
    out.append(" * SD_Call(19) XA stop). exclA/exclB = the nested step")
    out.append(" * exclusions (AMUSE1's `!= 20 && != 22`,"
               " map6_s04_2.c:2440-2448; -1 = none);")
    out.append(" * loStrict/hiStrict = the guard operators' edge (> / <);")
    out.append(" * xaStop = the SD_Call(19)/SD_Call(0x13) side (the")
    out.append(" * dialogue-XA stop at the gate — SQSU :1148, HIDDEN1")
    out.append(" * map7_s02_2.c:1801-1804). */")
    out.append("typedef struct { int16_t fnGroup; int16_t stepLo, stepHi;")
    out.append("  int16_t target; int8_t loStrict, hiStrict, kind;")
    out.append("  int8_t exclA, exclB; int8_t xaStop; } Sh1SemCSkipGate;")
    # W135-A2 (A5 D5/D6/D4): the scripted-camera rows — the kinds:
    #   0 posSet    = Event_CameraPositionSet (events_util.c:582-646)
    #   1 lookSet   = Event_CameraLookAtSet   (events_util.c:648-713)
    #   2 targetSet = the direct vcUserCamTarget DMS-feed marker
    #   3 watchSet  = the direct vcUserWatchTarget DMS-feed marker
    # (the feed rows carry no constants — vx/vy/vz = 0; the runtime
    # reads them as the fnGroup's feed marker, map0_s00_2.c:231-232).
    # warp: 1/0 = the wrapper's warp_cam_f (the hardcoded spring
    # params are NOT carried — the warp=false scripted-blend family has
    # no corpus site; the JSON keeps the params). The DYNAMIC rows
    # (isConst false) are not emitted — the walk cannot stage their
    # runtime state (AMUSE1's Math_Sin(D_800ED5B6) orbit).
    out.append("typedef struct { int16_t step, fnGroup; int8_t kind, warp;"
               " int32_t vxQ12, vyQ12, vzQ12; } Sh1SemCCam;")
    out.append("/* W135-A2 (D6): the bone cameras — the 5 "
               "Vc_SetLookAtMatFromBoneCoord shots (vc_main.c:149-162): "
               "the head bone (2, harry.h:83) + the pinned camera "
               "position (Q12); the rotOffset is SVECTOR3_Zero at all "
               "sites (the identity multiply). */")
    out.append("typedef struct { int16_t step, fnGroup, bone;"
               " int32_t vxQ12, vyQ12, vzQ12; } Sh1SemCBoneCam;")
    out.append("/* W135-A2 (D4): the UFO3 world shift — the ONE family "
               "row (actor + BOTH camera targets, map5_s01.c:1044-1049); "
               "axis 0 = vx. The delta applies INSIDE the DMS feed (the "
               "timer >= 0 gate). */")
    out.append("typedef struct { int16_t fnGroup; int8_t axis;"
               " int32_t deltaQ12; } Sh1SemCCamShift;")
    out.append("/* W167 (HALLWAY audit): the hero-rotation offset -- "
               "PLAYER_CHARA().rotation.vy += Q12_ANGLE(deg) INSIDE "
               "the DMS feed (map7_s02_2.c:2255 HALLWAY +192; "
               "map6_s04_2.c:3404 LOOKAR +256): a CONSTANT angular "
               "offset on the HERO actor's DMS-rotation sample "
               "(the sample is overwritten each feed tick, so the "
               "+= never accumulates). One pending row per driver. */")
    out.append("typedef struct { int16_t fnGroup;"
               " int32_t deltaQ12; } Sh1SemCHeroRotY;")
    out.append("/* W170 (lightIntensity audit): the case body's WORLD-"
               "LIGHT multiplier write -- g_SysWork.lightIntensity ="
               " Q12(x). WorldEnv_Update applies it to the whole light"
               " every frame (effects.c:476-478: lightIntensity ="
               " Q12_MULT(func_8003F4DC(...spotLightIntensity...),"
               " g_SysWork.lightIntensity)), so the case body's one-shot"
               " write dims/brightens the room for its step. 90 rows"
               " over 25 corpus drivers; the value is the q19_12 the"
               " engine stores (Q12(x) truncates, fixed_point.h:30-31). */")
    out.append("typedef struct { int16_t step, fnGroup;"
               " int32_t valueQ12; } Sh1SemCLightInt;")
    # W201 (lightSets audit): the three POSE families -- the fixed-pose
    # rows (Math_Vector3Set + Math_SetSVectorFast[Sum] pairs + the SQSU
    # struct-write form; the NULL-bone world-light carrier,
    # Gfx_FlashlightPositionUpdate coord1==NULL
    # bodyprog_80055028.c:254-259 + func_8003F4DC's Custom branch
    # effects.c:528-569), the orbit's one-shot angle-state writes
    # (var: 0 = D_800ED5B6 the angle, 1 = D_800EBA30 the base rate,
    # 2 = D_800ED5B4 the extra rate -- the func_800E636C advance state,
    # map6_s04_2.c:3550-3551), and the ONE orbit-pose row (the
    # post-switch steps 22..27 block, map6_s04_2.c:2670-2698:
    # pos = (sin(angle-phase)*radius >> 12) + cx, cy,
    #        (cos(angle-phase)*radius >> 12) + cz;
    #  rot = (rotX, angle + rotYOff, rotZ)).
    out.append("typedef struct { int16_t step, fnGroup;"
               " int32_t posQ12[3], rotQ12[3]; int8_t hasRot; }"
               " Sh1SemCLightSet;")
    out.append("typedef struct { int16_t step, fnGroup, var;"
               " int32_t value; } Sh1SemCLightOrbitParam;")
    out.append("typedef struct { int16_t fnGroup, stepLo, stepHi;"
               " int32_t phaseQ12, radiusQ12, cxQ12, cyQ12, czQ12,"
               " rotXQ12, rotYOffQ12, rotZQ12; } Sh1SemCLightOrbit;")
    out.append("/* W171 (lens-flare audit): the case body's LENS-FLARE"
               " INHIBIT write -- LensFlare_LensFlareDisable() /"
               " LensFlare_LensFlareEnable() (lens_flare.c:36-44:"
               " g_LensFlareWork.flare_inhibit_f = true / false). The flag"
               " is the flare exec's first gate (lens_flare.c:50-52) AND"
               " the water shimmer's, so a case-0 Disable holds BOTH off"
               " for the whole cutscene. 36 sites over 18 corpus drivers,"
               " 0 guarded: 12 drivers Disable at their first case and"
               " Enable in the default clause, GARAGE1 + NURSE2 toggle"
               " mid-cutscene, AMUSE1 disables at case 21, and AQRM +"
               " HSPTL4 disable WITHOUT any Enable (no code runs to clear"
               " the flag). set = 1 Disable, 0 Enable. */")
    out.append("typedef struct { int16_t step, fnGroup;"
               " int32_t set; } Sh1SemCLensFlare;")
    out.append("/* W172 (world-env audit): the case body's INSTANT env-preset"
               " switch -- WorldEnv_PresetsSet(idx0, idx1)"
               " (world/effects.c:301-305 = WorldEnv_TransitionStart("
               "PrimitiveType_None) + WorldEnv_Update, so the swap is"
               " immediate). It replaces the WHOLE world-env state: fog"
               " mode/distance/colour, world light intensity, tints,"
               " brightness and the lens-flare/brightness enables"
               " (WorldEnv_StateFromPreset, effects.c:355-400). 9 sites"
               " over 7 corpus drivers, 0 guarded, literal indices; the"
               " ramped WorldEnv_TransitionStart(PrimitiveType_S32, &var)"
               " sibling is a separate family. */")
    out.append("typedef struct { int16_t step, fnGroup, idx0, idx1; }"
               " Sh1SemCEnvPair;")
    out.append("/* W179 (chara-transparency audit): the case bodies'")
    out.append(" * WorldGfx_CharaModelTransparentSet(charaId, bool) rows --")
    out.append(" * the WHOLE-MODEL semi-transparency toggle (draw.c:1034-")
    out.append(" * 1070: Lm_TransparentPrimSet flips EVERY prim's")
    out.append(" * isTransparent bit, materials.c:18-37, + the all-256-")
    out.append(" * entry CLUT STP rewrite `data[i] |= 1 << 15` at :1054-")
    out.append(" * 1065). set = 1 true / 0 false. 8 rows over 4 drivers")
    out.append(" * (LAST3 26/48, LAST4 5/9/11/19, ENDAB 17, ENDBA 1) + the")
    out.append(" * single MaterialSet row below; the ABR itself rides the")
    out.append(" * CHARA_FILE_INFOS materialBlendMode % 4 baked at model")
    out.append(" * load (draw.c:1238) -- the chara GLB's sh1xBlendMode")
    out.append(" * extra. The 2 MAP7_S02 chara-Init sites (dahlia.c:459 /")
    out.append(" * kaufmann.c:439) are spawn-time class, never rows. */")
    out.append("typedef struct { int16_t step, fnGroup; const char *chara;")
    out.append("  int32_t set; } Sh1SemCTransparent;")
    out.append("/* W179: the game's ONE WorldGfx_CharaModelMaterialSet call --")
    out.append(" * LAST4 case 19 (map7_s03_3.c:6762, BloodyIncubator,")
    out.append(" * blendMode 0 = BlendMode_Average B/2+F/2), right after")
    out.append(" * the case's own TransparentSet(true) at :6761. The tpage")
    out.append(" * ABR bits repack for every prim of the material")
    out.append(" * (materials.c:153-157 + :229-311). */")
    out.append("typedef struct { int16_t step, fnGroup; const char *chara;")
    out.append("  int32_t blendMode; } Sh1SemCMaterialSet;")
    out.append("/* W179 (AQRM fire audit): THE CUTSCENE FIRE LIT/KILL rows --"
               " the case body's OWN fire-family config write + the"
               " sharedFunc_800CAAD0_1_s05() emitter start"
               " (map4_s01_2.c:828-847: the whole s_MapOverlayHdr_5C"
               " block, field_1 = 3 the burn-down mode, field_C = 250"
               " spawns -- the values live in the fire module's own"
               " verbatim kFireCfgMap4S01 table) and the BACKWARD"
               " all-slot clear (map4_s01_2.c:936-939 case 9 + :1062-1065"
               " the default clause; the FILTERED forward clears of the"
               " smoke/water families are NOT this loop). mode = the"
               " engine's OWN field_1 write (0 sustain / 1 ramp-up /"
               " 2 kill / 3 burn-down, env_effects.c:428-473); cfg = the"
               " port's fire overlay index (0 MAP1_S05 / 1 MAP3_S05 /"
               " 2 MAP4_S01 -- the runtime's family-binding assertion;"
               " the driver writes its OWN room's table). The 1540 sfx"
               " pair and the WorldEnv_PresetsSet(7,4) ride their own"
               " sfxCalls/worldEnvPair rows. */")
    out.append("typedef struct { int16_t step, fnGroup, mode, cfg; }"
               " Sh1SemCFireStart;")
    out.append("typedef struct { int16_t step, fnGroup; } Sh1SemCFireKill;")

    out.append("/* W197 (vfxwire audit): THE CUTSCENE SMOKE STAGE rows --")
    out.append(" * func_800E7944(N) (map6_s04_2.c:3981-4066), the AMUSE1")
    out.append(" * parasite-smoke family: stage 0 = the START (the")
    out.append(" * verbatim s_MapOverlayHdr_7C block :4034-4042 + the")
    out.append(" * 28-slot seeded start sharedFunc_800CB7F4_1_s01()")
    out.append(" * :4044, smoke.c:19-44), 1 = the SHRINK + the follow")
    out.append(" * switch to the parasite bone (:4047-4053), 2 = the")
    out.append(" * PER-TICK RE-ANCHOR (the case-7/9 timer-advance bodies")
    out.append(" * re-run every tick the step holds, :2519-2522/:2531-2535)"),
    out.append(" * 3 = the KILL (D_800C4414 &= ~(1<<1) + every 13/14")
    out.append(" * slot freed, :4054-4064). The corpus sites: AMUSE1")
    out.append(" * cases 6/7/8/9/10 + the default (:2515/:2521/:2528/:2534/")
    out.append(" * :2543/:2657). dmsChara = the emitter's DMS track")
    out.append(" * (MSB = Cybil, ICU = the parasite, map6_s04_2.c:2703-2704)")
    out.append(" * + the bone offset in world space at Q12 (the engine's")
    out.append(" * Q8 bone-local SVECTOR * 16 -- the no-bone-pipeline")
    out.append(" * stand-in, the blood family's own documented deviation);")
    out.append(" * repeat 1 = per-tick (the stage-2 re-anchor), 0 = the")
    out.append(" * step-entry one-shot. The MAP1_S01 chemical-pour smoke")
    out.append(" * (map1_s01.c:237-272) is the map-EVENT fn func_800D7308 --")
    out.append(" * never a row. */")
    out.append("typedef struct { int16_t step, fnGroup, stage, repeat;")
    out.append("                 const char *dmsChara;")
    out.append("                 int32_t offXQ12, offYQ12, offZQ12; }")
    out.append("    Sh1SemCSmokeStage;")

    out.append("/* W207 (ENDSNOW): THE CUTSCENE WEATHER ROWS -- the END")
    out.append(" * family's pre-switch Particle_EnvironmentSet(2,127) + the")
    out.append(" * per-tick WeatherParticle_SystemUpdate(0, mapIdx, steps !=")
    out.append(" * N) window (map7_s03_3.c:7258-7266 ENDAA step 31 / :7665-")
    out.append(" * 7673 ENDBA step 8 -- the endings map's ONLY weather path:")
    out.append(" * GameState_InGame_Update skips the per-tick update for")
    out.append(" * MapIdx_MAP7_S03, game_sys_states.c:166-169) + RSU's own")
    out.append(" * recipe switches (map6_s00.c:184-186 case 0 the FULL")
    out.append(" * switch + the D0B18(6) snow->rain cross-fade, :236-237")
    out.append(" * case 10 + :303-304 default the INSTANT rain pair). form:")
    out.append(" * 0 = envSet(arg0,arg1), 1 = sysUpdate, 2 = target(arg0)")
    out.append(" * the D0B18 cross-fade; repeat 0 = the step-entry one-shot,")
    out.append(" * 1 = the per-tick >= stepGe window (arg3 = step != stepGe);")
    out.append(" * overlay = the driver fn's compile overlay (the family")
    out.append(" * binding -- the engine's driver runs only on its map). */")
    out.append("typedef struct { int16_t step, fnGroup, form, arg0, arg1,")
    out.append("                 stepGe, repeat; const char *overlay; }")
    out.append("    Sh1SemCWeather;")

    out.append("/* W199 (the UFO spawn audit): THE PER-FRAME SAUCER ROWS --")
    out.append(" * the five Channeling-Stone drivers' Particle_UfoSpawn")
    out.append(" * sites (ufo.c:13-29; the draw is ONE-SHOT, ufo.c:65, so")
    out.append(" * the case body re-spawns every game frame the step holds).")
    out.append(" * sizeQ12 = arg1 (the sprite size), jitterQ12 = arg2 (the")
    out.append(" * 3D scatter half-range), flags = the arg3 form (0 none /")
    out.append(" * 1 the full-screen beam / 2 the i == 0 first-saucer beam")
    out.append(" * -- map6_s01_2.c:795), emitters = the loop's saucer count")
    out.append(" * (UFO4's ARRAY_SIZE(D_800D4174) = 5, UFO5's literal 15). The")
    out.append(" * tail=1 rows are UFO5's POST-SWITCH block (map6_s02_2.c")
    out.append(" * :578-592, held under steps 10/12/13) -- the walk's own")
    out.append(" * accumulator law (D_800D3C8C) + the per-saucer skip gate")
    out.append(" * (D_800D3C2C[i]) ride them. */")
    out.append("typedef struct { int16_t step, fnGroup, sizeQ12, jitterQ12,"
               " flags, emitters, tail; } Sh1SemCUfoSpawn;")

    out.append("/* W201 (hum): THE SAUCER-HUM ENVELOPE ROWS -- the five")
    out.append(" * Channeling-Stone drivers' looping Sfx_Unk1467 drone,")
    out.append(" * driven per-tick by Sd_SfxAttributesUpdate (sd_call.c:")
    out.append(" * 502-583; the loop is the VAG sample's own -- key-on is")
    out.append(" * the driver's case-0 SD_Call (already a sfxCalls[]")
    out.append(" * row), key-off the default clause's Sd_SfxStop). The")
    out.append(" * envelope: steps>0 ramp vol += dt*Q12(0.25f) capped")
    out.append(" * Q12(0.9961f)=4080; the fade branch (fadeForm 0: steps")
    out.append(" * >= 10 (UFO1-4, map1_s03.c:1452/map4_s05.c:332/map5_s01")
    out.append(" * .c:805/map6_s01_2.c:699) / fadeForm 1: steps == 11 ||")
    out.append(" * == 13 (UFO5, map6_s02_2.c:391)) vol -= dt*Q12(0.5f)")
    out.append(" * floored 0; the update passes ~(vol >> 4) -- the u8")
    out.append(" * one's complement (att 0 = FULL, 255 = SILENT;")
    out.append(" * convertedVol = (127+volumeMin) - ((127+volumeMin)*att)/")
    out.append(" * 255, sd_call.c:557-559). initAtt = the case-0 initial")
    out.append(" * attenuation (255 = silent, the fade-in start). wobble:")
    out.append(" * 0 = UFO1 (map1_s03.c:1444-1452, >> 9, cos(sin((t>>2)*2)),")
    out.append(" * timer += at the FN END :1577 = timerPhase 1) / 1 = UFO2")
    out.append(" * (map4_s05.c:318-330, cos(cos(t>>1))) / 2 = UFO3")
    out.append(" * (map5_s01.c:796-804, sin(cos(t>>4)), >> 8) / 3 = UFO4")
    out.append(" * (map6_s01_2.c:686-695: the pitch math is DEAD CODE --")
    out.append(" * results discarded, pitch 0 always) / 4 = UFO5")
    out.append(" * (map6_s02_2.c:375-385, sin(cos(t>>4)) >> 9, the DOUBLE")
    out.append(" * timer advance :386-387 = doubleDt). keyOff: 1 = the")
    out.append(" * default clause keys the hum off (UFO1 :1573, UFO3")
    out.append(" * map5_s01.c:1036, UFO4 map6_s01_2.c:849, UFO5's non-469")
    out.append(" * default map6_s02_2.c:567); 0 = NO stop (UFO2")
    out.append(" * map4_s05.c:475-489 -- the hum fades to register 0 and")
    out.append(" * the voice leaks SILENTLY, the engine's own law). The")
    out.append(" * _pad keeps the struct 16-bit field aligned. */")
    out.append("typedef struct { int16_t step, fnGroup, sfxId, initAtt,")
    out.append("                 rampUpRateQ12, rampUpCapQ12,")
    out.append("                 rampDownRateQ12, fadeForm, wobble,")
    out.append("                 timerPhase, doubleDt, keyOff, _pad; }")
    out.append("    Sh1SemCHumLoop;")

    out.append("/* W181 (blood audit): THE CUTSCENE BLOOD FAMILY -- the")
    out.append(" * case bodies' func_8005F6B0 splash / func_800625F4 pool")
    out.append(" * / func_8005E70C clear rows (env_effects.c:782-1089 /")
    out.append(" * :1861-1882 / :311-344). The corpus sites: AMUSE1")
    out.append(" * case 2 (the red-liquid throw, func_800E73B4 re-fired")
    out.append(" * EVERY tick while the timer is inside (Q12(6), Q12(8))")
    out.append(" * -- map6_s04_2.c:2493/:3878-3905 -- the pos = Harry's")
    out.append(" * right-hand bone + SVECTOR(10,-17,30) Q8; the PoC's")
    out.append(" * documented stand-in adds the offset in WORLD space to")
    out.append(" * the DMS track sample -- no bone pipeline at the walk")
    out.append(" * layer, the smoke family's precedent sh1_smoke.c:156) and")
    out.append(" * LAST3 case 49 (the birth spurts -- the engine's own")
    out.append(" * accumulator re-fire: sysStateStepData[0] += dt, fire at")
    out.append(" * > Q12(0.3), then -= Q12(0.2) and -= Rng(0, Q12(0.1)-1),")
    out.append(" * map7_s03_3.c:6459-6471, cleared by the case-50")
    out.append(" * func_8005E70C :6487); the pools HP1F03 case 0 x3")
    out.append(" * (map3_s00_2.c:163-165) + POOL1 case 21")
    out.append(" * (map5_s02_2.c:650) + its case-46 FILTERED type-1 clear")
    out.append(" * (:789-793; the corpus's ONLY filtered clear -- the fire")
    out.append(" * family's BACKWARD all-slot loop is a different law). The")
    out.append(" * POOL1 case-45 pool (D_800D94F4 == 1-guarded, :781) is")
    out.append(" * the SKIP-TAIL twin of case 21: the only route to case")
    out.append(" * 43+ is the fn's own pre-switch skip gate (the step 3..40")
    out.append(" * Pad_ButtonClickedBind(skip) -> SysWork_StateStepSet(0, 43),")
    out.append(" * :504-507 -- jumped before case 21's = 2 write, so case")
    out.append(" * 44's !D_800D94F4 sets 1 and the guard PASSES on every")
    out.append(" * route that reaches it) -- carried as a plain row; the")
    out.append(" * linear no-skip walk ends at case 42's StateStepReset ->")
    out.append(" * the default END (the #869 part-2 precedent), so the")
    out.append(" * skip-tail rows (45/46) never fire in the linear walk.")
    out.append(" * posMode: 0 = npc0Offset (LAST3, NPC0 + offQ12), 1 =")
    out.append(" * playerBone (AMUSE1, the HERO sample + offQ12). repeat:")
    out.append(" * 0 = once, 1 = window (the timer in (winLoQ12, winHiQ12))")
    out.append(" * 2 = interval (the accumulator law). The family buffer is")
    out.append(" * GLOBAL in the engine (every map carries it) -- no")
    out.append(" * per-map binding. */")
    out.append("typedef struct { int16_t step, fnGroup, size, type, posMode,")
    out.append("                 repeat; const char *dmsChara;")
    out.append("                 int32_t offXQ12, offYQ12, offZQ12;")
    out.append("                 int32_t winLoQ12, winHiQ12, intervalQ12; }")
    out.append("    Sh1SemCBloodSplash;")
    out.append("typedef struct { int16_t step, fnGroup, radius, colorArg,")
    out.append("                 growthArg;")
    out.append("                 int32_t xQ12, yQ12, zQ12; }")
    out.append("    Sh1SemCBloodPool;")
    out.append("typedef struct { int16_t step, fnGroup, filtered; }")
    out.append("    Sh1SemCBloodClear;")
    # W183-E1b (the E-SPLIT surface): the two map-event row families —
    # the driver fns' own flag writes (the case bodies' step>=0 rows +
    # the default clause's step==-1 END rows) and the fnGroups' event
    # arms (the s_EventData rows that arm each fn through Event_Update's
    # fire: events_main.c:14-213's required/complete flag gates + the
    # trigger/activation shape + the eventParam that indexes
    # g_MapEventFuncs + the transition flags the EventCallback arm law
    # reads, game_sys_states.c:805-813). flagIdx -1 = a NAMED flag token
    # (never set in the fresh session); 0 = EventFlag_None.
    out.append("typedef struct { int16_t fnGroup, step;"
               " int8_t op; int32_t flagIdx; int8_t guard; }"
               " Sh1SemCFlagWrite;")
    out.append("typedef struct { int16_t fnGroup, eventParam;")
    out.append("  int32_t requiredFlagIdx, completeFlagIdx;")
    out.append("  int8_t triggerType, activationType, mapPointIdx;"
               " int8_t transitionFlags; } Sh1SemCEventArm;")
    sem_rows = {}
    for name in sorted(drivers.keys()):
        if name == "OPEN":
            continue   # the compiled full driver + the W99 sub-machine own it
        e = drivers[name]
        rows = {}
        # msgs (the pages/cmds/adjacent pools)
        msgs = _dedupe(e.get("msgs") or [],
                       lambda m: _rowkey(m, ["fnGroup", "step", "msgIdx",
                                             "audioCmds", "audioAdjacent",
                                             "pages", "plain",
                                             "timerGuardQ12"]))
        mrows = []
        for m in msgs:
            cmds = list(m.get("audioCmds") or [])
            adjc = list(m.get("audioAdjacent") or [])
            pages = list(m.get("pages") or [])
            c0 = pool_cmd(cmds[0]) if cmds else 0
            a0 = pool_adj(adjc[0]) if adjc else 0
            p0 = pool_page(pages[0]) if pages else 0
            for v in cmds[1:]:
                pool_cmd(v)
            for v in adjc[1:]:
                pool_adj(v)
            for v in pages[1:]:
                pool_page(v)
            mrows.append({
                "step": m.get("step", 0), "fnGroup": m.get("fnGroup", 0),
                "msgIdx": m.get("msgIdx", -1),
                "nAudio": len(cmds), "cmdsFirst": c0,
                "nAdj": len(adjc), "adjFirst": a0,
                "nPages": len(pages), "pagesFirst": p0,
                "plain": 1 if m.get("plain") else 0,
                "timerGeQ12": m.get("timerGuardQ12", 0),
                "hasTimerGe": 1 if m.get("timerGe") else 0})
        rows["msgs"] = mrows
        rows["states"] = _dedupe(e.get("charaStates") or [],
                                 lambda r: _rowkey(r, ["fnGroup", "step",
                                                        "target", "state"]))
        rows["spawns"] = _dedupe(e.get("spawns") or [],
                                  lambda r: _rowkey(r, ["fnGroup", "step",
                                                         "chara", "kind"]))
        # spawns2 — the A7 rows; the anmSwapDuring's LAST stem for the
        # row's own charaId rides as swapStem (NULL = the plain load)
        sp2 = []
        for s in _dedupe(e.get("spawns2") or [],
                         lambda r: _rowkey(r, ["fnGroup", "step", "kind",
                                                "charaId", "slot"])):
            stem = None
            sw = s.get("anmSwapDuring") or {}
            if sw:
                for pair in (sw.get("last") or []):
                    if pair.get("chara") == s.get("charaId"):
                        # FILE_ANIM_MAR_LAST_ANM -> the stem "MAR_LAST"
                        f = str(pair.get("file", ""))
                        if f.startswith("FILE_ANIM_"):
                            f = f[len("FILE_ANIM_"):]
                        if f.endswith("_ANM"):
                            f = f[:-4]
                        stem = f
            sp2.append({"step": s.get("step", 0),
                        "fnGroup": s.get("fnGroup", 0),
                        "kind": s.get("kind", ""),
                        "slot": s.get("slot", ""),
                        "chara": s.get("charaId", ""),
                        # W189: the raw guard rides the projection (the
                        # emission's guardcls resolves the class — LAST4's
                        # 449 branches, the audio-gate holds)
                        "guard": s.get("guard"),
                        "swapStem": stem})
        rows["spawns2"] = sp2
        rows["waits"] = _dedupe(e.get("waits") or [],
                                lambda r: _rowkey(r, ["fnGroup", "step",
                                                      "seconds"]))
        rows["sfx"] = _dedupe(e.get("sfxCalls") or [],
                              lambda r: _rowkey(r, ["fnGroup", "step",
                                                     "sfxId", "form",
                                                     "timerGuardQ12",
                                                     "timerGuardOp"]))
        rows["timers"] = _dedupe(e.get("timerSteps") or [],
                                 lambda r: _rowkey(r, ["fnGroup", "step",
                                                        "fromQ12", "rateQ12",
                                                        "capQ12",
                                                        "clampToEnd",
                                                        "autoAdvance",
                                                        "handMin",
                                                        "floorQ12"]))
        rows["animTimers"] = _dedupe(e.get("animTimers") or [],
                                     lambda r: _rowkey(
                                         r, ["fnGroup", "step",
                                              "activeGate", "capQ12",
                                              "clampToEnd", "sfxId"]))
        rows["fades"] = _dedupe(e.get("fades") or [],
                                lambda r: _rowkey(r, ["fnGroup", "step",
                                                      "cmd", "fadeType",
                                                      "fadeOut",
                                                      "fadeTimestepF",
                                                      "timerGuardQ12"]))
        rows["stepInc"] = _dedupe(e.get("stepInc") or [],
                                   lambda r: _rowkey(r, ["fnGroup", "step"]))
        # W152: the per-case control-flow verdict (the engine's
        # break/fall-through law — gen_driver_semantics.compute_case_falls)
        rows["falls"] = _dedupe(e.get("falls") or [],
                                lambda r: _rowkey(r, ["fnGroup", "step"]))
        rows["stepReset"] = _dedupe(e.get("stepReset") or [],
                                    lambda r: _rowkey(r, ["fnGroup",
                                                          "step"]))
        rows["cross"] = (
            [{"step": r.get("step", 0), "fnGroup": r.get("fnGroup", 0),
              "law": 0, "track": r.get("bgm", "")}
             for r in _dedupe(e.get("crossfades") or [],
                              lambda r: _rowkey(r, ["fnGroup", "step",
                                                    "bgm"]))] +
            [{"step": r.get("step", 0), "fnGroup": r.get("fnGroup", 0),
              "law": 1, "track": r.get("bgm", "")}
             for r in _dedupe(e.get("newSongs") or [],
                              lambda r: _rowkey(r, ["fnGroup", "step",
                                                    "bgm"]))])
        # W181 (the S3/BGM family remainder): the STICKY MAP-HEADER
        # Bgm_SongChange rows (bgm_update.c:361-367 — the write makes the
        # post-cutscene map KEEP the target; the runtime consumer applies
        # the engine's own UpdateLayers no-write guard). Per-STEP rows
        # keyed (fnGroup, step) like the cross family; the twin overlays'
        # content-equal rows dedupe (NURSE1's two case-0 writes -> one
        # compiled row per the twin law).
        rows["songChange"] = [
            {"step": r.get("step", 0), "fnGroup": r.get("fnGroup", 0),
             "track": r.get("bgm", "")}
            for r in _dedupe(e.get("songChanges") or [],
                             lambda r: _rowkey(r, ["fnGroup", "step",
                                                   "bgm"]))]
        rows["rumble"] = _dedupe(e.get("rumbles") or [],
                                 lambda r: _rowkey(r, ["fnGroup", "lo",
                                                       "hi"]))
        rows["vibPlays"] = _dedupe(e.get("vibPlays") or [],
                                   lambda r: _rowkey(r, ["fnGroup", "step",
                                                         "scriptIdx",
                                                         "strength"]))
        # W155: the guarded (savegame-flag) StateStepSet rows are jumps
        # too — the headless flags-FALSE default takes the ELSE branch
        # (map7_s03_3.c:6854 func_800E62CC case 33's `else
        # SysWork_StateStepSet(0, 38)`; LAST4's truth walks 33 -> 38,
        # skipping 34-37). The row's guard class rides (guardcls: 2 = 
        # the FALSE else-branch fires in the default) and the walk's
        # jump loop consults sem_guard_pass. The pad-skip/audio/timer
        # guards stay excluded (their default branch is the non-jump
        # one or the gate holds).
        # W156-D: the counter-gated StateStepSet rows ride as well —
        # HSPTL2 case 8's `D_800D2734 += g_DeltaTime; if (D_800D2734 >
        # Q12(2.0f) && steps[0] == 8) SysWork_StateStepSet(0, 9)`
        # (map3_s06_2.c:224-231, cond "counter") and UFO5 case 10's
        # counter+flag pair (map6_s02_2.c:514-521, the post-switch
        # accrual :196-200, cond "savegame"). The counter rows fire in
        # the walk's own counter stage at the guard's Q12 threshold —
        # classes 5 (the flags-FALSE default branch) / 6 (the flag-TRUE
        # branch, inert in the headless default).
        rows["jumps"] = [r for r in _dedupe(e.get("stepSet") or [],
                                            lambda r: _rowkey(
                                                r, ["fnGroup", "step",
                                                    "target"]))
                         if r.get("step", 0) >= 0
                         and (r.get("cond") == "unconditional"
                              or r.get("cond") == "savegame"
                              or r.get("cond") == "counter")]
        # W135-A1: THE SKIP GATES — the pre-switch Pad blocks, verbatim
        # (the twins deduped by full row content; the AMUSE2/AMUSE2B
        # entries each carry the fn's own row — the fn drives both DMS
        # files with the same gate). OPEN's row stays JSON-only (the
        # generator's OPEN skip — the runtime's OPEN sub-machine owns
        # the gate, map0_s00_2.c:95-102).
        rows["skipGates"] = _dedupe(e.get("skipGates") or [],
                                   lambda r: _rowkey(
                                       r, ["fnGroup", "action",
                                           "target", "stepLo",
                                           "stepHi", "loStrict",
                                           "hiStrict"]))
        rows["agates"] = _dedupe(e.get("audioGates") or [],
                                 lambda r: _rowkey(r, ["fnGroup", "step",
                                                       "class"]))
        rows["dmsReads"] = _dedupe(e.get("dmsReads") or [],
                                   lambda r: _rowkey(r, ["fnGroup", "npc"]))
        # W155: the Sfx_WithFlagsPlay positional rows
        rows["sfxPoses"] = _dedupe(e.get("sfxPoses") or [],
                                   lambda r: _rowkey(r, ["fnGroup", "step",
                                                         "sfxId", "x", "y",
                                                         "z", "volQ8"]))
        rows["clears"] = _dedupe(e.get("charaClears") or [],
                                 lambda r: _rowkey(r, ["fnGroup", "step",
                                                        "npc", "op"]))
        # W155: the AnimFlag_Visible draw-gate rows
        rows["animFlags"] = _dedupe(e.get("animFlags") or [],
                                    lambda r: _rowkey(r, ["fnGroup", "step",
                                                          "target", "set"]))
        rows["awaits"] = _dedupe(e.get("awaitAnims") or [],
                                 lambda r: _rowkey(r, ["fnGroup", "step",
                                                       "state", "form",
                                                       "target"]))
        # W148: THE timer_C6 RAMP ROWS — the per-tick SubCharacter fade
        # factor (chara.h:160 `q3_12 timer_C6`) the chara draw consumes
        # (WorldGfx_CharaDraw's `timer` arg, draw.c:1250-1295: the chara
        # draw's lighting dims to (1 - timer) * worldTintColor while
        # timer != 0, then the world tint restores); LAST5 fn1 case 6's
        # NPC4 grow 0.25/s cap 1.0 = THE GOD'S BIRTH FADE-TO-BLACK
        # (map7_s03_3.c:7147-7150). op: 0 grow / 1 decay / 2 set;
        # rateQ12 = the Q12_MULT_FLOAT_PRECISE(g_DeltaTime, rate) rate;
        # capQ12/floorQ12 = the follow-up clamp block's limit (-1 none;
        # HALLWAY's shared test caps BOTH slots — capShared).
        rows["timerC6s"] = _dedupe(e.get("timerC6s") or [],
                                   lambda r: _rowkey(
                                       r, ["fnGroup", "step", "npc", "op",
                                           "rateF", "valueQ12", "capQ12",
                                           "floorQ12", "firesStepReset"]))
        # the A7 driver-level rows — the guard class rides the W155-A
        # BRANCH LAW (guard_class above): 0 none; 1 = some component of
        # the guard chain requires a savegame flag TRUE (the loud reject);
        # 2 = every component fires under the all-flags-FALSE default
        # (the else-branch of a flag-TRUE if, the negated-flag TRUE
        # branch); 3 = the Sd_AudioStreamingCheck hold; 4 = another
        # guarded form. The headless default replays every savegame flag
        # FALSE — class 2 fires, class 1 is the loud reject (ENDC's
        # 449-only load never fires in the no-vial Bad ending, exactly
        # the engine's law).
        def guardcls(g):
            return guard_class(g)

        def counterhold(g):
            # W156-D: the counter threshold as raw Q12 (0 = not a counter
            # row) — the first `> Q12(x)` in the guard text.
            if not g:
                return 0
            m = re.search(r">\s*Q12\(([0-9.]+)f?\)", g)
            return int(round(float(m.group(1)) * 4096.0)) if m else 0
        # W135-A4: the timerSets rows carry the guard class too — the
        # guarded g_Cutscene_Timer writes fire under the same branch law
        # the dmsLoads rows ride (AMUSE2 case 43's NO_VALUE + the
        # AMUSE2B read sit in the SAME Sd_AudioStreamingCheck block,
        # map6_s04_2.c:3012-3018; sem_enter_step checks the class through
        # the same sem_guard_pass).
        rows["timerSets"] = [{"step": r.get("step", 0),
                              "fnGroup": r.get("fnGroup", 0),
                              "valueQ12": r.get("valueQ12", 0),
                              "guard": guardcls(r.get("guard"))}
                             for r in _dedupe(e.get("timerSets") or [],
                                              lambda r: _rowkey(
                                                  r, ["fnGroup", "step",
                                                      "valueQ12", "guard"]))]
        # W137: `buf` = the FS_BUFFER the read fills. The finale keeps two
        # DMS files resident and samples D_800ED230[D_800F4806], so a read
        # into the other buffer is a preload, not a switch.
        rows["dmsLoads"] = [{"step": r.get("step", 0),
                             "fnGroup": r.get("fnGroup", 0),
                             "file": str(r.get("file", "")),
                             "guard": guardcls(r.get("guard")),
                             "buf": fs_buffer(r.get("buffer"))}
                            for r in _dedupe(e.get("dmsLoads") or [],
                                             lambda r: _rowkey(
                                                 r, ["fnGroup", "step",
                                                     "file", "guard"]))]
        def wrval(w):
            if w == "++":
                return (0, 0)
            if w == "= 0":
                return (1, 0)
            if w in ("= NO_VALUE", "= NO_VALUE "):
                return (2, -1)
            if w.startswith("= "):
                try:
                    return (3, int(w[2:]))
                except ValueError:
                    return (4, 0)
            return (4, 0)
        rows["machineSets"] = [{"step": r.get("step", 0),
                                "fnGroup": r.get("fnGroup", 0),
                                "write": wrval(r.get("write", ""))[0],
                                "value": wrval(r.get("write", ""))[1]}
                               for r in _dedupe(e.get("machineSets") or [],
                                                lambda r: _rowkey(
                                                    r, ["fnGroup", "step",
                                                        "write"]))]
        rows["dmsIndexWrites"] = [{"step": r.get("step", 0),
                                   "fnGroup": r.get("fnGroup", 0),
                                   "value": r.get("value", 0)}
                                  for r in _dedupe(
                                      e.get("dmsIndexWrites") or [],
                                      lambda r: _rowkey(r, ["fnGroup",
                                                            "step",
                                                            "value"]))]
        rows["fnGroups"] = [g for g in (e.get("fnGroups") or [])]
        # W183-E1b (the E-SPLIT surface): THE TWO MAP-EVENT ROW FAMILIES.
        # flagWrites[] — the driver fns' own Savegame_EventFlagSet sites
        # (the case body's step>=0 rows + the default clause's step==-1
        # END rows); a NAMED flag token stays -1 (never set, engine-
        # faithful for the fresh session). eventArms[] — the fnGroups'
        # events[] (the s_EventData rows that ARM each fn: the trigger/
        # activation shape, the flag pair, the eventParam that indexes
        # g_MapEventFuncs, the mapPoint, the transition flags — the
        # scanner-side match key + the arm-time completeFlag law's data).
        # The fnGroup key of an eventArm row is the fnGroup's OWN index
        # in the list (the flagWrites rows carry theirs already).
        rows["flagWrites"] = [
            {"fnGroup": r.get("fnGroup", 0), "step": r.get("step", 0),
             "op": 1 if r.get("op") == "clear" else 0,
             "flagIdx": _flag_idx(r.get("flag")),
             # W199b: the row's guard class — the W183-E1b compile DROPPED
             # the guard text, so a guarded write fired unconditionally
             # (UFO5 case 0's EventFlag_469 under the four-stone
             # conjunction, map6_s02_2.c:416-420 — set at step 0 in the
             # headless walk where every stone flag is FALSE, an engine
             # -impossible state: 469-true forces case 10 -> 12, the walk
             # took the flags-false 10 -> 11). The same guard_class law
             # the other families compile (the branch law :436).
             "guard": guard_class(r.get("guard")),
             # W201: the `steps != N` STEP-EXIT TAIL rows (UFO5's 412 at
             # map6_s02_2.c:505, PARK fn2's 463 at map6_s04_2.c:2376) —
             # the write rides the tick the step is LEFT (the at_exit
             # law, gen_driver_semantics.py's extractor); the k_semCExits
             # compile below turns them into kind-3 rows and the walk's
             # entry fire skips them (sem_exit_call). `cite` rides along
             # for that compile's own row comment (the C table keeps its
             # 5-field shape).
             "atExit": 1 if r.get("atExit") else 0,
             "cite": r.get("cite", "")}
            for r in _dedupe(e.get("flagWrites") or [],
                            lambda r: _rowkey(r, ["fnGroup", "step",
                                                  "flag", "op"]))]
        rows["eventArms"] = []
        for gi, g in enumerate(e.get("fnGroups") or []):
            for ev in (g.get("events") or []):
                rows["eventArms"].append({
                    "fnGroup": gi,
                    "eventParam": ev.get("eventParam", 0),
                    "requiredFlagIdx": _flag_idx(ev.get("requiredFlag")),
                    "completeFlagIdx": _flag_idx(ev.get("completeFlag")),
                    "triggerType": _trig_type(ev.get("triggerType")),
                    "activationType": _act_type(ev.get("activationType")),
                    "mapPointIdx": ev.get("mapPointIdx", 0) or 0,
                    "transitionFlags": _tflags(ev.get("transitionFlags"))})
        # W135-A2 (A5 D5/D6/D4): THE SCRIPTED-CAMERA ROWS — the camSets
        # (posSet/lookSet constants + the targetSet/watchSet DMS-feed
        # markers), the boneCams (the 5 Vc_SetLookAtMatFromBoneCoord
        # shots), the camShift family (the UFO3 world shift). The
        # DYNAMIC posSet/lookSet rows (AMUSE1's Math_Sin orbit — isConst
        # false) stay JSON-only (the honest data; the walk never stages
        # their runtime state).
        rows["cams"] = [r for r in _dedupe(e.get("camSets") or [],
                                              lambda r: _rowkey(
                                                  r, ["fnGroup", "step",
                                                      "kind", "warp",
                                                      "isConst", "posQ12",
                                                      "tgt", "feed"]))
                          # the EMIT filter — the spans count the same
                          # rows the tables carry (the walk's bounded
                          # copies); the dynamic posSet/lookSet rows
                          # (isConst false) stay JSON-only
                          if r.get("kind") in ("targetSet", "watchSet")
                          or r.get("isConst")]
        rows["boneCams"] = _dedupe(e.get("boneCams") or [],
                                   lambda r: _rowkey(
                                       r, ["fnGroup", "step", "bone",
                                           "posQ12", "rotRaw"]))
        # the camShift family: the decomp writes the SAME delta on the
        # actor + BOTH camera targets inside one DMS feed (map5_s01.c:
        # 1044/1048/1049) — one compiled row carries the family (the
        # loud reject if a future site diverges).
        shifts = _dedupe(e.get("camShifts") or [],
                         lambda r: _rowkey(r, ["fnGroup", "step", "target",
                                               "axis", "deltaQ12"]))
        fam = set((r.get("axis"), r.get("deltaQ12"),
                   r.get("fnGroup", 0)) for r in shifts)
        if len(fam) > 1:
            raise SystemExit(
                "gen_cutscene_drivers: %s carries a DIVERGENT camShift "
                "family %s — the one-row form needs the engine's own "
                "consistent family" % (name, sorted(fam)))
        rows["camShifts"] = [{"fnGroup": shifts[0].get("fnGroup", 0),
                              "axis": shifts[0].get("axis"),
                              "deltaQ12": shifts[0].get("deltaQ12")}
                             ] if shifts else []
        # W167 (HALLWAY audit): the hero-rotation offset family --
        # PLAYER_CHARA().rotation.vy += Q12_ANGLE(deg) inside the DMS
        # feed (map7_s02_2.c:2255, map6_s04_2.c:3404): ONE pending
        # offset per driver (the loud reject mirrors camShifts).
        hrots = _dedupe(e.get("heroRotYs") or [],
                        lambda r: _rowkey(r, ["fnGroup", "step",
                                              "deltaQ12"]))
        hfam = set((r.get("deltaQ12"), r.get("fnGroup", 0)) for r in hrots)
        if len(hfam) > 1:
            raise SystemExit(
                "gen_cutscene_drivers: %s carries a DIVERGENT heroRotY "
                "family %s -- the one-row form needs the engine's own "
                "consistent offset" % (name, sorted(hfam)))
        rows["heroRotYs"] = [{"fnGroup": hrots[0].get("fnGroup", 0),
                              "deltaQ12": hrots[0].get("deltaQ12")}
                             ] if hrots else []
        # W170 (lightIntensity audit): the world-light multiplier rows --
        # g_SysWork.lightIntensity = Q12(x) inside a case body (one-shot
        # per entry, game.h:506-514). Per-STEP rows (unlike the camShift/
        # heroRotY pending-pair form): the same driver writes different
        # values from several cases (AMUSE2 0.5/0.3594/1.0, LAST3's 12
        # rows), so the step is part of the row key.
        rows["lightIntensities"] = [
            {"step": r.get("step", 0), "fnGroup": r.get("fnGroup", 0),
             "valueQ12": r.get("valueQ12", 0)}
            for r in _dedupe(e.get("lightIntensities") or [],
                             lambda r: _rowkey(r, ["fnGroup", "step",
                                                   "valueQ12"]))]
        # W201 (lightSets audit): THE FIXED light-POSE rows -- the case
        # bodies' Math_Vector3Set(&g_SysWork.lightPosition, ...) +
        # Math_SetSVectorFast[Sum](&g_SysWork.lightRotation, ...) pairs
        # and the SQSU struct-write form. 8 rows over 5 drivers. The
        # pose reaches the render through the NULL-bone world light
        # (Gfx_FlashlightPositionUpdate coord1==NULL,
        # bodyprog_80055028.c:254-259) with the rot feeding
        # func_8003F4DC's Custom branch (effects.c:528-569).
        rows["lightSets"] = [
            {"step": r.get("step", 0), "fnGroup": r.get("fnGroup", 0),
             "posQ12": list(r.get("posQ12") or [0, 0, 0]),
             "rotQ12": list(r.get("rotQ12") or [0, 0, 0]),
             "hasRot": 1 if r.get("hasRot") else 0}
            for r in _dedupe(e.get("lightSets") or [],
                             lambda r: _rowkey(r, ["fnGroup", "step",
                                                   "posQ12", "rotQ12",
                                                   "hasRot"]))]
        # W201: the AMUSE1 finale ORBIT's angle-state writes -- the
        # one-shot D_800ED5B6/D_800EBA30/D_800ED5B4 assignments (the
        # AMUSE1 + PARK case-0 resets + the case-21 extra rate -0x7A).
        # var: 0 = D_800ED5B6 (the orbit angle), 1 = D_800EBA30 (the
        # carousel base rate), 2 = D_800ED5B4 (the extra rate) -- the
        # func_800E636C advance state (map6_s04_2.c:3550-3551).
        _orbit_var = {"D_800ED5B6": 0, "D_800EBA30": 1, "D_800ED5B4": 2}
        rows["lightOrbitParams"] = [
            {"step": r.get("step", 0), "fnGroup": r.get("fnGroup", 0),
             "var": _orbit_var.get(r.get("var"), -1),
             "value": r.get("value", 0)}
            for r in _dedupe(e.get("lightOrbitParams") or [],
                             lambda r: _rowkey(r, ["fnGroup", "step", "var",
                                                   "value"]))]
        # W201: the AMUSE1 finale ORBIT pose row -- ONE per driver at
        # most (the extractor's own second-match loud reject enforces
        # the single-site law; the post-switch steps 22..27 block whose
        # light pose rides D_800ED5B6, map6_s04_2.c:2670-2698).
        _lor = e.get("lightOrbits") or []
        if len(_lor) > 1:
            raise SystemExit(
                "gen_cutscene_drivers: %s carries %d lightOrbit rows -- "
                "the one-row form needs the extractor's own single-site "
                "law" % (name, len(_lor)))
        rows["lightOrbits"] = [{
            "fnGroup": r.get("fnGroup", 0),
            "stepLo": r.get("stepLo", 0), "stepHi": r.get("stepHi", 0),
            "phaseQ12": r.get("phaseQ12", 0),
            "radiusQ12": r.get("radiusQ12", 0),
            "cxQ12": r.get("cxQ12", 0), "cyQ12": r.get("cyQ12", 0),
            "czQ12": r.get("czQ12", 0),
            "rotXQ12": r.get("rotXQ12", 0),
            "rotYOffQ12": r.get("rotYOffQ12", 0),
            "rotZQ12": r.get("rotZQ12", 0)}
            for r in _lor]
        # W171 (lens-flare audit): the case bodies' LensFlare_LensFlare
        # Disable/Enable rows -- per-STEP rows (a driver may Disable at
        # case 0 and Enable again mid-cutscene: GARAGE1 11/29, NURSE2
        # 4/6) with the driver's own default clause as step -1.
        rows["lensFlares"] = [
            {"step": r.get("step", 0), "fnGroup": r.get("fnGroup", 0),
             "set": 1 if r.get("set") else 0}
            for r in _dedupe(e.get("lensFlares") or [],
                             lambda r: _rowkey(r, ["fnGroup", "step",
                                                   "set"]))]
        # W172 (world-env audit): the case body's instant env-preset
        # switch -- WorldEnv_PresetsSet(idx0, idx1). Per-STEP rows (a
        # driver may switch twice: DWSTWY case 0 -> (16,16) then its
        # default -> (2,2)).
        rows["worldEnvPairs"] = [
            {"step": r.get("step", 0), "fnGroup": r.get("fnGroup", 0),
             "idx0": r.get("idx0", 0), "idx1": r.get("idx1", 0)}
            for r in _dedupe(e.get("worldEnvPairs") or [],
                             lambda r: _rowkey(r, ["fnGroup", "step",
                                                   "idx0", "idx1"]))]
        # W179 (chara-transparency audit): the case bodies'
        # WorldGfx_CharaModelTransparentSet/CharaModelMaterialSet rows
        # (the whole-model semi-transparency toggle + the one ABR
        # switch). Per-STEP rows keyed (fnGroup, step, chara, value).
        rows["charaTransparents"] = [
            {"step": r.get("step", 0), "fnGroup": r.get("fnGroup", 0),
             "chara": r.get("chara", ""), "set": 1 if r.get("set") else 0}
            for r in _dedupe(e.get("charaTransparents") or [],
                             lambda r: _rowkey(r, ["fnGroup", "step",
                                                   "chara", "set"]))]
        rows["charaMaterialSets"] = [
            {"step": r.get("step", 0), "fnGroup": r.get("fnGroup", 0),
             "chara": r.get("chara", ""),
             "blendMode": r.get("blendMode", 0)}
            for r in _dedupe(e.get("charaMaterialSets") or [],
                             lambda r: _rowkey(r, ["fnGroup", "step",
                                                   "chara", "blendMode"]))]
        # W179 (AQRM fire audit): the cutscene fire lit/kill rows — the
        # case body's OWN s_MapOverlayHdr_5C config write + the
        # sharedFunc_800CAAD0_1_s05() emitter start (map4_s01_2.c:828-847)
        # and the BACKWARD all-slot clear (map4_s01_2.c:936-939 case 9 +
        # :1062-1065 the default clause). Per-STEP rows: the AQRM driver
        # lights at case 0 (mode 3) and clears at case 9 + its default;
        # cfg = the port's fire overlay index (the runtime's family
        # binding), mode = the engine's OWN field_1 write.
        rows["fireStarts"] = [
            {"step": r.get("step", 0), "fnGroup": r.get("fnGroup", 0),
             "cfg": r.get("cfg", ""), "mode": r.get("mode", 0)}
            for r in _dedupe(e.get("fireStarts") or [],
                             lambda r: _rowkey(r, ["fnGroup", "step",
                                                   "cfg", "mode"]))]
        rows["fireKills"] = [
            {"step": r.get("step", 0), "fnGroup": r.get("fnGroup", 0)}
            for r in _dedupe(e.get("fireKills") or [],
                             lambda r: _rowkey(r, ["fnGroup", "step"]))]

        # W197 (vfxwire audit): the cutscene smoke stage rows -- the
        # func_800E7944 family (AMUSE1's parasite smoke). Per-STEP rows
        # keyed (fnGroup, step, stage); repeat 1 = the per-tick stage-2
        # re-anchor, 0 = the step-entry one-shot; dmsChara/offQ12 = the
        # emitter's DMS track + the bone offset (the engine's Q8 SVECTOR
        # * 16, map6_s04_2.c:3998-4007/:4015-4027).
        rows["smokeStages"] = [
            {"step": r.get("step", 0), "fnGroup": r.get("fnGroup", 0),
             "stage": r.get("stage", 0),
             "repeat": 1 if r.get("repeat") == "tick" else 0,
             "dmsChara": r.get("dmsChara", ""),
             "offXQ12": (r.get("offQ12") or [0, 0, 0])[0],
             "offYQ12": (r.get("offQ12") or [0, 0, 0])[1],
             "offZQ12": (r.get("offQ12") or [0, 0, 0])[2]}
            for r in _dedupe(e.get("smokeStages") or [],
                             lambda r: _rowkey(r, ["fnGroup", "step",
                                                   "stage"]))]

        # W207 (ENDSNOW): the cutscene weather rows -- the END family's
        # EnvironmentSet/SystemUpdate pair + RSU's recipe switches (the
        # cites in the Sh1SemCWeather block). Per-STEP rows keyed
        # (fnGroup, step, form, args); form 0 envSet / 1 sysUpdate / 2
        # target, repeat 1 = the per-tick >= stepGe window, overlay = the
        # driver fn's compile overlay (the family binding).
        rows["weathers"] = [
            {"step": r.get("step", 0), "fnGroup": r.get("fnGroup", 0),
             "form": {"envSet": 0, "sysUpdate": 1,
                      "target": 2}.get(r.get("form", ""), 0),
             "arg0": r.get("arg0", 0), "arg1": r.get("arg1", 0),
             "stepGe": r.get("stepGe", -1),
             "repeat": 1 if r.get("repeat") == "tick" else 0,
             "overlay": r.get("overlay", "")}
            for r in _dedupe(e.get("weathers") or [],
                             lambda r: _rowkey(r, ["fnGroup", "step",
                                                   "form", "arg0", "arg1",
                                                   "stepGe"]))]

        # W199 (the UFO spawn audit): the per-frame saucer rows -- the
        # spawn args + the emitter count + the tail flag (the full row
        # identity; the dedupe key mirrors the runtime loader's)
        rows["ufoSpawns"] = [
            {"step": r.get("step", 0), "fnGroup": r.get("fnGroup", 0),
             "sizeQ12": r.get("sizeQ12", 0),
             "jitterQ12": r.get("jitterQ12", 0),
             "flags": r.get("flags", 0), "emitters": r.get("emitters", 1),
             "tail": r.get("tail", 0)}
            for r in _dedupe(e.get("ufoSpawns") or [],
                             lambda r: _rowkey(r, ["fnGroup", "step",
                                                   "sizeQ12", "jitterQ12",
                                                   "flags", "emitters",
                                                   "tail"]))]

        # W201 (hum): the saucer-hum envelope rows -- ONE per driver fn
        # (the key-on pair + both branches + the wobble form + the
        # key-off verdict; the extractor's own strict-composite law).
        # fadeForm: 0 = "ge10" (UFO1-4) / 1 = "eq11eq13" (UFO5); wobble:
        # 0 ufo1 / 1 ufo2 / 2 ufo3 / 3 ufo4 (the dead-code form, pitch 0)
        # / 4 ufo5; timerPhase: 1 = the wobble timer's += at the FN END
        # (map1_s03.c:1577), 0 = before the if-chain.
        rows["humLoops"] = [
            {"step": r.get("step", 0), "fnGroup": r.get("fnGroup", 0),
             "sfxId": r.get("sfxId", 1467),
             "initAtt": r.get("initAtt", 255),
             "rampUpRateQ12": r.get("rampUpRateQ12", 1024),
             "rampUpCapQ12": r.get("rampUpCapQ12", 4080),
             "rampDownRateQ12": r.get("rampDownRateQ12", 2048),
             "fadeForm": {"ge10": 0, "eq11eq13": 1}.get(
                 r.get("fadeForm", "ge10"), 0),
             "wobble": {"ufo1": 0, "ufo2": 1, "ufo3": 2, "ufo4": 3,
                        "ufo5": 4}.get(r.get("wobble", "ufo1"), 0),
             "timerPhase": r.get("timerPhase", 0),
             "doubleDt": r.get("doubleDt", 0),
             "keyOff": r.get("keyOff", 0)}
            for r in _dedupe(e.get("humLoops") or [],
                             lambda r: _rowkey(r, ["fnGroup", "sfxId"]))]

        # W181 (blood audit): the cutscene blood family -- the splash /
        # pool / clear rows (func_8005F6B0 / func_800625F4 /
        # func_8005E70C; the cites in the Sh1SemCBloodSplash block)
        rows["bloodSplashes"] = [
            {"step": r.get("step", 0), "fnGroup": r.get("fnGroup", 0),
             "size": r.get("size", 0), "type": r.get("type", 0),
             "posMode": {"npc0Offset": 0, "playerBone": 1}.get(
                 r.get("posMode", ""), 0),
             "repeat": {"once": 0, "window": 1, "interval": 2}.get(
                 r.get("repeat", ""), 0),
             "dmsChara": r.get("dmsChara", ""),
             "offXQ12": (r.get("offQ12") or [0, 0, 0])[0],
             "offYQ12": (r.get("offQ12") or [0, 0, 0])[1],
             "offZQ12": (r.get("offQ12") or [0, 0, 0])[2],
             "winLoQ12": r.get("winLoQ12", 0),
             "winHiQ12": r.get("winHiQ12", 0),
             "intervalQ12": r.get("intervalQ12", 0)}
            for r in _dedupe(e.get("bloodSplashes") or [],
                             lambda r: _rowkey(r, ["fnGroup", "step",
                                                   "size", "type",
                                                   "posMode", "repeat"]))]
        rows["bloodPools"] = [
            {"step": r.get("step", 0), "fnGroup": r.get("fnGroup", 0),
             "xQ12": int(round(r.get("x", 0.0) * 4096.0)),
             "yQ12": int(round(r.get("y", 0.0) * 4096.0)),
             "zQ12": int(round(r.get("z", 0.0) * 4096.0)),
             "radius": r.get("radius", 0),
             "colorArg": r.get("colorArg", 0),
             "growthArg": r.get("growthArg", 0)}
            for r in _dedupe(e.get("bloodPools") or [],
                             lambda r: _rowkey(r, ["fnGroup", "step",
                                                   "x", "z", "radius",
                                                   "colorArg",
                                                   "growthArg"]))]
        rows["bloodClears"] = [
            {"step": r.get("step", 0), "fnGroup": r.get("fnGroup", 0),
             "filtered": 1 if r.get("filtered") else 0}
            for r in _dedupe(e.get("bloodClears") or [],
                             lambda r: _rowkey(r, ["fnGroup", "step",
                                                   "filtered"]))]
        sem_rows[name] = rows

    # the flat row pools (the kinds the walk copies into the player's
    # fixed arrays at the arm/segment load)
    out.append("static const int16_t k_semCmdPool[] = {")
    line = []
    for v in pools["cmds"]:
        line.append("%d," % v)
        if len(line) == 24:
            out.append("    " + "".join(line)); line = []
    if line:
        out.append("    " + "".join(line))
    out.append("};")
    out.append("static const int16_t k_semAdjPool[] = {")
    line = []
    for v in pools["adj"]:
        line.append("%d," % v)
        if len(line) == 24:
            out.append("    " + "".join(line)); line = []
    if line:
        out.append("    " + "".join(line))
    out.append("};")
    out.append("static const char * const k_semPagePool[] = {")
    for v in pools["pages"]:
        out.append('    %s,' % json.dumps(v))
    out.append("    NULL")
    out.append("};")
    out.append("")

    def emit_rows(ty, name, rows, fmt, f):
        out.append("static const %s %s[] = {" % (ty, name))
        for r in rows:
            out.append("    " + (fmt % f(r)) + ",")
        out.append("};")
        out.append("")

    emit_rows("Sh1SemCMsg", "k_semCMsgs", [r for n in sem_rows for r in sem_rows[n]["msgs"]],
              "{ %d, %d, %d, %d, %d, %d, %d, %d, %d, %d, %d, %d }",
              lambda r: (r["step"], r["fnGroup"], r["msgIdx"], r["nAudio"],
                         r["cmdsFirst"], r["nAdj"], r["adjFirst"],
                         r["nPages"], r["pagesFirst"], r["plain"],
                         r["timerGeQ12"], r["hasTimerGe"]))
    emit_rows("Sh1SemCState", "k_semCStates",
              [r for n in sem_rows for r in sem_rows[n]["states"]],
              '{ %d, %d, %d, %d, "%s" }',
              lambda r: (r.get("step", 0), r.get("fnGroup", 0),
                         r.get("state", 0), r.get("playbackGate", 0),
                         r.get("target", "PLAYER")))
    # W188+W187 (the union): the engine's Chara_Spawn writes
    # (spawn.c:35-127) — the position trio (spawn.c:111-115:
    # posX/posZ/rotY; the load/fsimage kinds carry no position -- the
    # engine writes none there) PLUS the payload's stateStep/spawnFlags
    # (:96, the controller's first-tick seed).
    def _spawn_lit(r, key):
        """W187: the Chara_Spawn payload arg — the generator's parse_lit
        int (Q12/Q3-12) for a LITERAL driver argument; None for the
        non-literal forms (NURSE2's PLAYER_CHARA().position.vx class —
        hasPos 0 keeps the instance's standing TRS)."""
        v = r.get(key)
        return v if isinstance(v, (int, float)) else None
    def _spawn_haspos(r):
        return 1 if (_spawn_lit(r, "x") is not None and
                     _spawn_lit(r, "z") is not None and
                     r.get("kind", "spawn") == "spawn") else 0
    def _spawn_q12(r, key):
        v = _spawn_lit(r, key)
        return int(v) if v is not None else 0
    def _spawn_int(r, key):
        v = _spawn_lit(r, key)
        return int(v) if v is not None else 0
    emit_rows("Sh1SemCSpawn", "k_semCSpawns",
              [r for n in sem_rows for r in sem_rows[n]["spawns"]],
              '{ %d, %d, %d, %d, %d, %d, %d, %d, %d, %d, "%s" }',
              lambda r: (r.get("step", 0), r.get("fnGroup", 0),
                         {"spawn": 0, "load": 1, "fsimage": 2}.get(
                             r.get("kind", "spawn"), 0),
                         1 if r.get("rosterSharedFrom") else 0,
                         _spawn_haspos(r),
                         _spawn_q12(r, "x"), _spawn_q12(r, "z"),
                         _spawn_q12(r, "angle"),
                         _spawn_int(r, "stateStep"),
                         _spawn_int(r, "spawnFlags"),
                         r.get("chara", "")))
    def sp2kind(k):
        return {"modelLoad": 0, "slotSpawn": 1, "slotDespawn": 2,
                "anmRestore": 3}.get(k, 4)
    def sp2slot(s):
        s = str(s or "")
        if s == "ALL":
            return -1
        return int(s[3:]) if s.startswith("NPC") else -2
    # W189: the guard class rides every spawns2 row — LAST4 case 27's
    # EndingCybil load (the 449-TRUE branch, class 1 — the headless
    # flags-FALSE default rejects it; the else's EndingKaufmann fires)
    # and case 33's phantom EndingCybil slotSpawn (the same TRUE branch
    # — the flags-FALSE route jumps 33 -> 38 and never spawns her,
    # map7_s03_3.c:6833-6856); the master func_800E4714's !449 pair
    # (LAST12/LAST5/ENDC case 0) is the NEGATED form — class 2, still
    # fires. The unguarded sites keep guard 0.
    emit_rows("Sh1SemCSpawn2", "k_semCSpawns2",
              [r for n in sem_rows for r in sem_rows[n]["spawns2"]],
              '{ %d, %d, %d, %d, %d, %s, "%s" }',
              lambda r: (r["step"], r["fnGroup"], sp2kind(r["kind"]),
                         sp2slot(r["slot"]),
                         guardcls(r.get("guard")),
                         ('"%s"' % r["swapStem"]) if r["swapStem"] else "NULL",
                         r["chara"]))
    emit_rows("Sh1SemCWait", "k_semCWaits",
              [r for n in sem_rows for r in sem_rows[n]["waits"]],
              "{ %d, %d, %.9g }",
              lambda r: (r.get("step", 0), r.get("fnGroup", 0),
                         (r.get("secondsF") if r.get("secondsF") is not None
                          else (r.get("seconds") or 0) / 4096.0)))
    emit_rows("Sh1SemCSfx", "k_semCSfx",
              [r for n in sem_rows for r in sem_rows[n]["sfx"]],
              "{ %d, %d, %d, %d, %d, %d }",
              lambda r: (r.get("step", 0), r.get("fnGroup", 0),
                         r.get("sfxId", 0), _sfx_form(r),
                         (r.get("timerGuardQ12") if r.get("timerGuardQ12")
                          is not None else 0),
                         (r.get("timerGuardOp") or 0)))
    emit_rows("Sh1SemCTimer", "k_semCTimers",
              [r for n in sem_rows for r in sem_rows[n]["timers"]],
              "{ %d, %d, %d, %d, %d, %d, %d, %d, %d }",
              lambda r: (r.get("step", 0), r.get("fnGroup", 0),
                         r.get("fromQ12", 0), r.get("rateQ12", 0),
                         r.get("capQ12", -1),
                         1 if r.get("clampToEnd") else 0,
                         1 if r.get("autoAdvance") else 0,
                         1 if r.get("handMin") else 0,
                         r.get("floorQ12", -1) if r.get("floorQ12")
                         is not None else -1))
    emit_rows("Sh1SemCAnimTimer", "k_semCAnimTimers",
              [r for n in sem_rows for r in sem_rows[n]["animTimers"]],
              "{ %d, %d, %d, %d, %d, %d }",
              lambda r: (r.get("step", 0), r.get("fnGroup", 0),
                         1 if r.get("activeGate") else 0,
                         1 if r.get("clampToEnd") else 0,
                         r.get("capQ12", -1),
                         r.get("sfxId", -1)))
    # W148: cmd (e_ScreenFadeCmd: 0 Start / 1 Wait / 2 Auto — the walk
    # fires the Start dispatch and completes Wait/Auto on the LIVE state)
    # + fadeType (e_ScreenFadeType) + the verbatim fadeTimestep Q12 ride
    # the row now (the embed rows already carry all three).
    emit_rows("Sh1SemCFade", "k_semCFades",
              [r for n in sem_rows for r in sem_rows[n]["fades"]],
              "{ %d, %d, %d, %d, %d, %.9g, %d, %d }",
              lambda r: (r.get("step", 0), r.get("fnGroup", 0),
                         1 if r.get("fadeOut") else 0,
                         {"ScreenFadeCmd_Start": 0, "ScreenFadeCmd_Wait": 1,
                          "ScreenFadeCmd_Auto": 2}.get(r.get("cmd"), 0),
                         int(r.get("fadeType") or 0),
                         (r.get("fadeTimestepF") or 0.0),
                         (int(r["fadeTimestepQ12"])
                          if r.get("fadeTimestepQ12") is not None
                          else int(round((r.get("fadeTimestepF")
                                          or 0.0) * 4096))),
                         (r.get("timerGuardQ12")
                          if r.get("timerGuardQ12") is not None else -1)))
    emit_rows("Sh1SemCStepRow", "k_semCStepInc",
              [r for n in sem_rows for r in sem_rows[n]["stepInc"]],
              "{ %d, %d, %d }",
              lambda r: (r.get("step", 0), r.get("fnGroup", 0),
                         1 if r.get("gated") else 0))
    # W189: the gated field — HALLWAY case 10's stepReset sits INSIDE the
    # timer_C6 cap test (map7_s02_2.c:2197-2203): the walk HOLDS the step
    # (the ~120-tick 0.25/s fade ramp) and the W169 cap-crossing path in
    # sh1_dms.c fires the reset, instead of the terminal check ending the
    # cutscene at step 10's FIRST tick. Every other site is the plain
    # `case N: SysWork_StateStepReset(); break;` form — gated=0, the
    # immediate END is the engine's own law there.
    emit_rows("Sh1SemCStepRow", "k_semCStepReset",
              [r for n in sem_rows for r in sem_rows[n]["stepReset"]],
              "{ %d, %d, %d }",
              lambda r: (r.get("step", 0), r.get("fnGroup", 0),
                         1 if r.get("gate") == "timerC6" else 0))
    emit_rows("Sh1SemCFall", "k_semCFalls",
              [r for n in sem_rows for r in sem_rows[n]["falls"]],
              "{ %d, %d, %d }",
              lambda r: (r.get("step", 0), r.get("fnGroup", 0),
                         1 if r.get("falls") else 0))
    emit_rows("Sh1SemCCrossF", "k_semCCross",
              [r for n in sem_rows for r in sem_rows[n]["cross"]],
              '{ %d, %d, %d, "%s" }',
              lambda r: (r.get("step", 0), r.get("fnGroup", 0),
                         r.get("law", 0), r.get("track", "")))
    emit_rows("Sh1SemCSongChange", "k_semCSongChange",
              [r for n in sem_rows for r in sem_rows[n]["songChange"]],
              '{ %d, %d, "%s" }',
              lambda r: (r.get("step", 0), r.get("fnGroup", 0),
                         r.get("track", "")))
    emit_rows("Sh1SemCRumble", "k_semCRumbles",
              [r for n in sem_rows for r in sem_rows[n]["rumble"]],
              "{ %d, %d, %d }",
              lambda r: (r.get("fnGroup", 0), r.get("lo", -2),
                         r.get("hi", -2)))
    emit_rows("Sh1SemCVibPlay", "k_semCVibPlays",
              [r for n in sem_rows for r in sem_rows[n]["vibPlays"]],
              "{ %d, %d, %d, %d }",
              lambda r: (r.get("step", 0), r.get("fnGroup", 0),
                         r.get("scriptIdx", -1), r.get("strength", 0)))
    emit_rows("Sh1SemCJump", "k_semCJumps",
              [r for n in sem_rows for r in sem_rows[n]["jumps"]],
              "{ %d, %d, %d, %d, %d }",
              lambda r: (r.get("step", 0), r.get("target", 0),
                         r.get("fnGroup", 0), guardcls(r.get("guard")),
                         counterhold(r.get("guard"))))
    emit_rows("Sh1SemCAGate", "k_semCAGates",
              [r for n in sem_rows for r in sem_rows[n]["agates"]],
              "{ %d, %d, %d }",
              lambda r: (r.get("step", 0),
                         # W166: the three gate classes — none (advance
                         # when the drive idles == None), playing (the
                         # == XaPlaying wait-for-start), notXaPlaying
                         # (advance when != XaPlaying — the LAST3/UFO5
                         # family: passes at the stop walk's Cleanup)
                         {"none": 0, "playing": 1,
                          "notXaPlaying": 2}.get(r.get("class"), 0),
                         r.get("fnGroup", 0)))
    emit_rows("Sh1SemCDmsRead", "k_semCDmsReads",
              [r for n in sem_rows for r in sem_rows[n]["dmsReads"]],
              '{ %d, %d, %d, "%s" }',
              lambda r: (r.get("step", -2), r.get("fnGroup", 0),
                         r.get("npc", 0), r.get("name", "")))
    emit_rows("Sh1SemCClear", "k_semCClears",
              [r for n in sem_rows for r in sem_rows[n]["clears"]],
              "{ %d, %d, %d, %d }",
              lambda r: (r.get("step", 0), r.get("fnGroup", 0),
                         r.get("npc", 0),
                         1 if r.get("op") == "statusInc"
                         else 2 if r.get("op") == "statusDec" else 0))
    def sfxflag_mask(f):
        # sfx.h:9-12: None 0, Mono 1<<0, NoDistAtten 1<<1,
        # UpdateAttribs 1<<2
        m = 0
        for tok in str(f or "").split("|"):
            tok = tok.strip()
            m |= {"SfxFlag_None": 0, "SfxFlag_Mono": 1,
                  "SfxFlag_NoDistAtten": 2,
                  "SfxFlag_UpdateAttribs": 4}.get(tok, 0)
        return m

    emit_rows("Sh1SemCSfxPos", "k_semCSfxPos",
              [r for n in sem_rows for r in sem_rows[n]["sfxPoses"]],
              '{ %d, %d, %d, %d, %d, %d, %d, %d }',
              lambda r: (r.get("step", 0), r.get("fnGroup", 0),
                         r.get("sfxId") or 0,
                         int(round((r.get("x") or 0.0) * 4096.0)),
                         int(round((r.get("y") or 0.0) * 4096.0)),
                         int(round((r.get("z") or 0.0) * 4096.0)),
                         r.get("volQ8") or 0,
                         sfxflag_mask(r.get("flags"))))
    emit_rows("Sh1SemCAnimFlag", "k_semCAnimFlags",
              [r for n in sem_rows for r in sem_rows[n]["animFlags"]],
              '{ %d, %d, %d, "%s" }',
              lambda r: (r.get("step", 0), r.get("fnGroup", 0),
                         r.get("set", 0) or 0,
                         r.get("target", "PLAYER")))
    emit_rows("Sh1SemCAwait", "k_semCAwaits",
              [r for n in sem_rows for r in sem_rows[n]["awaits"]],
              '{ %d, %d, %d, %d, "%s" }',
              lambda r: (r.get("step", 0), r.get("fnGroup", 0),
                         r.get("state", 0) or 0,
                         1 if r.get("form") == "playtoend" else 0,
                         r.get("target", "PLAYER")))
    # W148: THE timer_C6 RAMP ROWS — the SubCharacter fade factor (the
    # WorldGfx_CharaDraw dim law, draw.c:1250-1295). op: 0 grow (+rate*dt),
    # 1 decay (-rate*dt), 2 set (valueQ12); capQ12/floorQ12 = -1 = no
    # clamp block.
    def c6_op(o):
        return {"grow": 0, "decay": 1, "set": 2}.get(o, 0)
    emit_rows("Sh1SemCTimerC6", "k_semCTimerC6s",
              [r for n in sem_rows for r in sem_rows[n]["timerC6s"]],
              "{ %d, %d, %d, %d, %d, %d, %d, %d, %d }",
              lambda r: (r.get("step", 0), r.get("fnGroup", 0),
                         r.get("npc", 0), c6_op(r.get("op", "grow")),
                         q12(r.get("rateF"))
                         if r.get("rateF") is not None else 0,
                         r.get("capQ12", -1),
                         r.get("floorQ12", -1),
                         r.get("valueQ12", 0),
                         1 if r.get("firesStepReset") else 0))
    emit_rows("Sh1SemCTimerSet", "k_semCTimerSets",
              [r for n in sem_rows for r in sem_rows[n]["timerSets"]],
              "{ %d, %d, %d, %d }",
              lambda r: (r.get("step", 0), r.get("fnGroup", 0),
                         r.get("valueQ12", 0), r.get("guard", 0)))
    emit_rows("Sh1SemCDmsLoad", "k_semCDmsLoads",
              [r for n in sem_rows for r in sem_rows[n]["dmsLoads"]],
              '{ %d, %d, "%s", %d, %d }',
              lambda r: (r["step"], r["fnGroup"], dms_stem(r["file"]),
                         r["guard"], r["buf"]))
    emit_rows("Sh1SemCMachine", "k_semCMachines",
              [r for n in sem_rows for r in sem_rows[n]["machineSets"]],
              "{ %d, %d, %d, %d }",
              lambda r: (r["step"], r["fnGroup"], r["write"], r["value"]))
    emit_rows("Sh1SemCDmsIndex", "k_semCDmsIndex",
              [r for n in sem_rows for r in sem_rows[n]["dmsIndexWrites"]],
              "{ %d, %d, %d }",
              lambda r: (r["step"], r["fnGroup"], r["value"]))
    # W135-A1: the compiled skip-gate rows (the extractor's fn-local enum
    # resolution — the stepLo/stepHi/target are the engine's verbatim
    # window; the twins deduped by full row content)
    def skip_kind(a):
        return {"set": 0, "reset": 1, "setraw": 2}.get(a, 0)
    def skip_excl(r, i):
        ex = r.get("excl") or []
        return ex[i] if len(ex) > i else -1
    emit_rows("Sh1SemCSkipGate", "k_semCSkipGates",
              [r for n in sem_rows for r in sem_rows[n]["skipGates"]],
              "{ %d, %d, %d, %d, %d, %d, %d, %d, %d, %d }",
              lambda r: (r.get("fnGroup", 0),
                         r.get("stepLo", 0) or 0,
                         r.get("stepHi", 0) or 0,
                         r.get("target", -1) if r.get("target") is not None
                         else -1,
                         1 if r.get("loStrict") else 0,
                         1 if r.get("hiStrict") else 0,
                         skip_kind(r.get("action", "set")),
                         skip_excl(r, 0), skip_excl(r, 1),
                         1 if r.get("xaStop") else 0))
    def camkind(k):
        return {"camPosSet": 0, "camLookSet": 1,
                "targetSet": 2, "watchSet": 3}.get(k, 4)
    emit_rows("Sh1SemCCam", "k_semCCams",
              [r for n in sem_rows for r in sem_rows[n]["cams"]],
              "{ %d, %d, %d, %d, %d, %d, %d }",
              lambda r: (r.get("step", -2), r.get("fnGroup", 0),
                         camkind(r.get("kind", "")),
                         r.get("warp", 1) if r.get("warp") is not None else -1,
                         (r.get("posQ12") or [0, 0, 0])[0],
                         (r.get("posQ12") or [0, 0, 0])[1],
                         (r.get("posQ12") or [0, 0, 0])[2]))
    emit_rows("Sh1SemCBoneCam", "k_semCBoneCams",
              [r for n in sem_rows for r in sem_rows[n]["boneCams"]],
              "{ %d, %d, %d, %d, %d, %d }",
              lambda r: (r.get("step", 0), r.get("fnGroup", 0),
                         r.get("bone", 2),
                         (r.get("posQ12") or [0, 0, 0])[0],
                         (r.get("posQ12") or [0, 0, 0])[1],
                         (r.get("posQ12") or [0, 0, 0])[2]))
    emit_rows("Sh1SemCCamShift", "k_semCCamShifts",
              [r for n in sem_rows for r in sem_rows[n]["camShifts"]],
              "{ %d, %d, %d }",
              lambda r: (r.get("fnGroup", 0),
                         {"x": 0, "y": 1, "z": 2}.get(r.get("axis"), 0),
                         r.get("deltaQ12", 0)))
    emit_rows("Sh1SemCHeroRotY", "k_semCHeroRotYs",
              [r for n in sem_rows for r in sem_rows[n]["heroRotYs"]],
              "{ %d, %d }",
              lambda r: (r.get("fnGroup", 0),
                         r.get("deltaQ12", 0)))
    # W170: THE WORLD-LIGHT MULTIPLIER ROWS (effects.c:476-478)
    emit_rows("Sh1SemCLightInt", "k_semCLightInts",
              [r for n in sem_rows for r in sem_rows[n]["lightIntensities"]],
              "{ %d, %d, %d }",
              lambda r: (r.get("step", 0), r.get("fnGroup", 0),
                         r.get("valueQ12", 0)))

    # W201: THE FIXED light-POSE ROWS (map7_s00_2.c:149-150/:251-253,
    # map4_s04_2.c:322-324, map3_s04_2.c:296-298, map4_s01_2.c:850-852/
    # :949-950/:1009-1010/:1176-1182 -- the one-shot per step entry,
    # game.h:506-514)
    emit_rows("Sh1SemCLightSet", "k_semCLightSets",
              [r for n in sem_rows for r in sem_rows[n]["lightSets"]],
              "{ %d, %d, { %d, %d, %d }, { %d, %d, %d }, %d }",
              lambda r: (r.get("step", 0), r.get("fnGroup", 0),
                         r["posQ12"][0], r["posQ12"][1], r["posQ12"][2],
                         r["rotQ12"][0], r["rotQ12"][1], r["rotQ12"][2],
                         r.get("hasRot", 0)))
    # W201: the ORBIT's one-shot angle-state writes (map6_s04_2.c:2453-
    # 2454/:2612 + PARK's :2309-2310)
    emit_rows("Sh1SemCLightOrbitParam", "k_semCLightOrbitParams",
              [r for n in sem_rows
               for r in sem_rows[n]["lightOrbitParams"]],
              "{ %d, %d, %d, %d }",
              lambda r: (r.get("step", 0), r.get("fnGroup", 0),
                         r.get("var", 0), r.get("value", 0)))
    # W201: the ONE orbit-pose row (the AMUSE1 finale, map6_s04_2.c:
    # 2670-2698)
    emit_rows("Sh1SemCLightOrbit", "k_semCLightOrbits",
              [r for n in sem_rows for r in sem_rows[n]["lightOrbits"]],
              "{ %d, %d, %d, %d, %d, %d, %d, %d, %d, %d, %d }",
              lambda r: (r.get("fnGroup", 0), r.get("stepLo", 0),
                         r.get("stepHi", 0), r.get("phaseQ12", 0),
                         r.get("radiusQ12", 0), r.get("cxQ12", 0),
                         r.get("cyQ12", 0), r.get("czQ12", 0),
                         r.get("rotXQ12", 0), r.get("rotYOffQ12", 0),
                         r.get("rotZQ12", 0)))

    # W171: THE LENS-FLARE INHIBIT ROWS (lens_flare.c:36-44)
    emit_rows("Sh1SemCLensFlare", "k_semCLensFlares",
              [r for n in sem_rows for r in sem_rows[n]["lensFlares"]],
              "{ %d, %d, %d }",
              lambda r: (r.get("step", 0), r.get("fnGroup", 0),
                         r.get("set", 0)))

    # W172: THE INSTANT ENV-PRESET ROWS (world/effects.c:301)
    emit_rows("Sh1SemCEnvPair", "k_semCEnvPairs",
              [r for n in sem_rows for r in sem_rows[n]["worldEnvPairs"]],
              "{ %d, %d, %d, %d }",
              lambda r: (r.get("step", 0), r.get("fnGroup", 0),
                         r.get("idx0", 0), r.get("idx1", 0)))

    # W179: THE CHARA-MODEL TRANSPARENCY ROWS (draw.c:1034-1070)
    emit_rows("Sh1SemCTransparent", "k_semCTransparents",
              [r for n in sem_rows
               for r in sem_rows[n]["charaTransparents"]],
              '{ %d, %d, "%s", %d }',
              lambda r: (r.get("step", 0), r.get("fnGroup", 0),
                         r.get("chara", ""), r.get("set", 0)))

    # W179: THE ONE MATERIAL ABR SWITCH (draw.c:1072-1079)
    emit_rows("Sh1SemCMaterialSet", "k_semCMaterialSets",
              [r for n in sem_rows
               for r in sem_rows[n]["charaMaterialSets"]],
              '{ %d, %d, "%s", %d }',
              lambda r: (r.get("step", 0), r.get("fnGroup", 0),
                         r.get("chara", ""), r.get("blendMode", 0)))
    # W179 (AQRM fire audit): THE CUTSCENE FIRE LIT/KILL ROWS
    # (map4_s01_2.c:828-847 / :936-939 / :1062-1065)
    def fire_cfg_idx(cfg):
        return {"Map1S05": 0, "Map3S05": 1, "Map4S01": 2}.get(cfg, -1)
    emit_rows("Sh1SemCFireStart", "k_semCFireStarts",
              [r for n in sem_rows for r in sem_rows[n]["fireStarts"]],
              "{ %d, %d, %d, %d }",
              lambda r: (r.get("step", 0), r.get("fnGroup", 0),
                         r.get("mode", 0), fire_cfg_idx(r.get("cfg"))))
    emit_rows("Sh1SemCFireKill", "k_semCFireKills",
              [r for n in sem_rows for r in sem_rows[n]["fireKills"]],
              "{ %d, %d }",
              lambda r: (r.get("step", 0), r.get("fnGroup", 0)))

    # W197 (vfxwire): THE CUTSCENE SMOKE STAGE ROWS (map6_s04_2.c:2515/
    # :2521/:2528/:2534/:2543/:2657 -- the AMUSE1 parasite smoke)
    emit_rows("Sh1SemCSmokeStage", "k_semCSmokeStages",
              [r for n in sem_rows for r in sem_rows[n]["smokeStages"]],
              '{ %d, %d, %d, %d, "%s", %d, %d, %d }',
              lambda r: (r.get("step", 0), r.get("fnGroup", 0),
                         r.get("stage", 0), r.get("repeat", 0),
                         r.get("dmsChara", ""),
                         r.get("offXQ12", 0), r.get("offYQ12", 0),
                         r.get("offZQ12", 0)))

    # W207 (ENDSNOW): THE CUTSCENE WEATHER ROWS (map7_s03_3.c:7258-7266/
    # :7665-7673 + map6_s00.c:184-186/:236-237/:303-304)
    emit_rows("Sh1SemCWeather", "k_semCWeathers",
              [r for n in sem_rows for r in sem_rows[n]["weathers"]],
              '{ %d, %d, %d, %d, %d, %d, %d, "%s" }',
              lambda r: (r.get("step", 0), r.get("fnGroup", 0),
                         r.get("form", 0), r.get("arg0", 0),
                         r.get("arg1", 0), r.get("stepGe", -1),
                         r.get("repeat", 0), r.get("overlay", "")))

    # W199: THE PER-FRAME SAUCER ROWS (ufo.c:13-29 -- the five
    # Channeling-Stone drivers' 20 sites + the UFO5 tail fan-out)
    emit_rows("Sh1SemCUfoSpawn", "k_semCUfoSpawns",
              [r for n in sem_rows for r in sem_rows[n]["ufoSpawns"]],
              "{ %d, %d, %d, %d, %d, %d, %d }",
              lambda r: (r.get("step", 0), r.get("fnGroup", 0),
                         r.get("sizeQ12", 0), r.get("jitterQ12", 0),
                         r.get("flags", 0), r.get("emitters", 1),
                         r.get("tail", 0)))

    # W201: THE SAUCER-HUM ENVELOPE ROWS (sd_call.c:502-583 -- the five
    # Channeling-Stone drivers' looping Sfx_Unk1467 per-tick
    # Sd_SfxAttributesUpdate law; ONE row per driver fn)
    emit_rows("Sh1SemCHumLoop", "k_semCHumLoops",
              [r for n in sem_rows for r in sem_rows[n]["humLoops"]],
              "{ %d, %d, %d, %d, %d, %d, %d, %d, %d, %d, %d, %d, %d }",
              lambda r: (r.get("step", 0), r.get("fnGroup", 0),
                         r.get("sfxId", 1467), r.get("initAtt", 255),
                         r.get("rampUpRateQ12", 1024),
                         r.get("rampUpCapQ12", 4080),
                         r.get("rampDownRateQ12", 2048),
                         r.get("fadeForm", 0), r.get("wobble", 0),
                         r.get("timerPhase", 0), r.get("doubleDt", 0),
                         r.get("keyOff", 0), 0))

    # W181: THE CUTSCENE BLOOD ROWS (env_effects.c:782-1089/:1861-1882/
    # :311-344 -- the splash/pool/clear of the corpus's 4 driver sites)
    emit_rows("Sh1SemCBloodSplash", "k_semCBloodSplashes",
              [r for n in sem_rows for r in sem_rows[n]["bloodSplashes"]],
              '{ %d, %d, %d, %d, %d, %d, "%s", %d, %d, %d, %d, %d, %d }',
              lambda r: (r.get("step", 0), r.get("fnGroup", 0),
                         r.get("size", 0), r.get("type", 0),
                         r.get("posMode", 0), r.get("repeat", 0),
                         r.get("dmsChara", ""),
                         r.get("offXQ12", 0), r.get("offYQ12", 0),
                         r.get("offZQ12", 0),
                         r.get("winLoQ12", 0), r.get("winHiQ12", 0),
                         r.get("intervalQ12", 0)))
    emit_rows("Sh1SemCBloodPool", "k_semCBloodPools",
              [r for n in sem_rows for r in sem_rows[n]["bloodPools"]],
              "{ %d, %d, %d, %d, %d, %d, %d, %d }",
              lambda r: (r.get("step", 0), r.get("fnGroup", 0),
                         r.get("radius", 0), r.get("colorArg", 0),
                         r.get("growthArg", 0),
                         r.get("xQ12", 0), r.get("yQ12", 0),
                         r.get("zQ12", 0)))
    emit_rows("Sh1SemCBloodClear", "k_semCBloodClears",
              [r for n in sem_rows for r in sem_rows[n]["bloodClears"]],
              "{ %d, %d, %d }",
              lambda r: (r.get("step", 0), r.get("fnGroup", 0),
                         r.get("filtered", 0)))
    # W183-E1b (the E-SPLIT surface): the two map-event row pools
    emit_rows("Sh1SemCFlagWrite", "k_semCFlagWrites",
              [r for n in sem_rows for r in sem_rows[n]["flagWrites"]],
              "{ %d, %d, %d, %d, %d }",
              lambda r: (r["fnGroup"], r["step"], r["op"],
                         r["flagIdx"], r["guard"]))
    emit_rows("Sh1SemCEventArm", "k_semCEventArms",
              [r for n in sem_rows for r in sem_rows[n]["eventArms"]],
              "{ %d, %d, %d, %d, %d, %d, %d, %d }",
              lambda r: (r["fnGroup"], r["eventParam"],
                         r["requiredFlagIdx"], r["completeFlagIdx"],
                         r["triggerType"], r["activationType"],
                         r["mapPointIdx"], r["transitionFlags"]))

    # ---------- 4. THE CHAIN TABLES -----------------------------------
    # the segment order: the master's own call states (the no-flags
    # default = the FALSE branch — every savegame flag FALSE, the
    # Bad-ending path), mapped to (driver, fnGroup) by the fn name
    # across the family's entries; the FINAL segment's driver continues
    # through its remaining sequential groups (the W127/F3 hand-off law
    # — the E30 "P" viewer sequencing: the boss fight between
    # func_800E70F0's END and func_800E7380 is unbounded gameplay, the
    # viewer hands off directly).
    def fnshort(fn):
        return str(fn or "").split(":")[-1]
    out.append("/* ---- W134-W2a/1: THE CHAIN TABLES — the master")
    out.append(" * dispatch (func_800E3390's D_800F4805 ending machine,")
    out.append(" * A6 root cause 1: 'the majority of the end doesn't")
    out.append(" * play' = the chain is not mapped). The segments: the")
    out.append(" * no-flags default (all savegame flags FALSE — the Bad")
    out.append(" * ending path) walks the FALSE-branch callees in")
    out.append(" * master-state order; the final segment's own fn groups")
    out.append(" * chain sequentially. The rows: the master's own")
    out.append(" * one-shots (dmsLoads/timerSets/dmsIndexWrites/")
    out.append(" * machineSets/spawns2) — the walked states are 0 (the")
    out.append(" * boot), the FALSE-branch ++ at state 1, and the default")
    out.append(" * -1 (the restore); the skip-path states 5-8 carry rows")
    out.append(" * that never fire in the headless default. */")
    out.append("typedef struct { const char *dms; int16_t fnGroup;"
               " const char *fn; } Sh1SemCChainSeg;")
    out.append("typedef struct { int8_t kind; int8_t step; int32_t a;"
               " const char *s; const char *cite; int8_t guard; }"
               " Sh1SemCChainRow;")
    out.append("typedef struct { int8_t state; const char *flag;"
               " const char *trueFn; const char *falseFn;"
               " const char *cite; } Sh1SemCChainBranch;")
    out.append("typedef struct { const char *name; const char *master;"
               " const char *masterCite; int8_t armed;")
    out.append("  const Sh1SemCChainSeg *segs; int nSegs;")
    out.append("  const Sh1SemCChainRow *rows; int nRows;")
    out.append("  const Sh1SemCChainBranch *branches; int nBranches; }"
               " Sh1SemCChain;")
    chains = []
    seg_pool, br_pool, crow = [], [], []
    for name in sorted(drivers.keys()):
        e = drivers[name]
        ch = e.get("chain") or {}
        if not ch or not ch.get("master"):
            continue
        master = ch.get("master")
        # fn -> (driver entry, fnGroup index, the fn string) across the
        # family (the chain's overlay)
        fn2seg = {}
        for dn, de in drivers.items():
            for gi, g in enumerate(de.get("fnGroups") or []):
                fn2seg.setdefault(fnshort(g.get("fn")),
                                  (dn, gi, g.get("fn", "")))
        calls = [c for c in (ch.get("calls") or []) if c.get("fn") == master]
        segs = []
        # W153: the chain's segments must be THIS entry's own driver fns —
        # the chain graph is the WHOLE map7_s03 ending family (every DMS
        # row of the overlay carries the same master func_800E3390 call
        # list, all five dispatch machines), so mapping the raw call list
        # yields the SAME segment run for LAST12 and LAST5
        # ([LAST12 fg1, LAST5 fg0, LAST5 fg1]) — LAST5.DMS then booted its
        # walk on func_800E4714 (LAST12's player) and the two port traces
        # came out byte-identical. The engine boots each DMS on the
        # sub-driver its OWN queue site names (map7_s03_3.c:5307 LAST12 ->
        # case 1/2 func_800E4714, :6089 LAST5 -> case 3 else func_800E70F0,
        # :6084 LAST3 -> case 3 vial-true func_800E514C, :5435 case 8
        # no-vial LAST5, :6899/:6903 case 8 func_800E62CC ENDAA/ENDBA,
        # :7289 func_800E787C ENDAB, :7690 func_800E86BC ENDBB,
        # :7179 func_800E8D20 ENDC — the queue row's own machine), i.e.
        # the segments are filtered to the entry's own fnGroups.
        ownfns = set(fnshort(g.get("fn")) for g in (e.get("fnGroups") or []))
        # W188-LST5: THE PRELUDE — the engine's master walk (func_800E3390,
        # map7_s03_3.c:5256) is ONE map event: its no-flags (no-449, no-vial,
        # the Bad-ending default the headless replay walks) state machine runs
        # the sub-driver SEQUENCE — case 1/2 func_800E4714 (:5332/:5337, the
        # LAST12.DMS walk-in ritual) THEN case 3's else func_800E70F0
        # (:5347, LAST5.DMS). A DMS booted mid-walk (LAST5: the master's own
        # case-29 read, func_800E4714 :6089 -> case 3) therefore PLAYED the
        # earlier callee first — the prelude segment rides the chain so the
        # boot walks the engine's own sequence (LAST12 fg1 -> LAST5 fn0 ->
        # LAST5 fn1). The W153 own-fns filter stays for the SUFFIX (the
        # post-own callees of another DMS never follow this boot) and for the
        # branch entries whose own fns sit on a TRUE/savegame branch
        # (LAST3/LAST4/ENDAA/ENDBA/ENDBB/ENDAB/ENDC — their own call is the
        # master's TRUE branch or a non-master event fn, so ownFirst is None
        # and segs stay empty: armed 0, the standalone walk).
        own_first = None
        kept_calls = []
        for c in sorted(calls, key=lambda c: c.get("state", 0)):
            guard = c.get("guard") or ""
            if "Savegame_EventFlagGet" in guard and "else (of" not in guard:
                continue   # the TRUE branch — no savegame flags in default
            seg = fn2seg.get(fnshort(c.get("callee")))
            if not seg:
                continue
            kept_calls.append(seg)
            if own_first is None and fnshort(seg[2]) in ownfns:
                own_first = len(kept_calls) - 1
        for idx, seg in enumerate(kept_calls):
            if own_first is None or idx > own_first:
                if fnshort(seg[2]) not in ownfns:
                    continue   # W153: another DMS's sub-driver — not this boot
            if segs and (segs[-1][0], segs[-1][1]) == (seg[0], seg[1]):
                continue   # the same fn re-called from the next state
            segs.append(seg)
        if segs:
            fdn, fgi, _ = segs[-1]
            fgroups = (drivers.get(fdn) or {}).get("fnGroups") or []
            for gi in range(fgi + 1, len(fgroups)):
                if fgroups[gi].get("dispatch") == "sequential":
                    segs.append((fdn, gi, fgroups[gi].get("fn", "")))
        segFirst = len(seg_pool)
        for (dn, gi, fnn) in segs:
            seg_pool.append({"dms": dn, "fnGroup": gi, "fn": fnn})
        brFirst = len(br_pool)
        for b in (ch.get("branches") or []):
            br_pool.append(b)
        rowFirst = len(crow)
        for r in (ch.get("dmsLoads") or []):
            crow.append({"kind": 0, "step": r.get("step", 0),
                         "a": fs_buffer(r.get("buffer")),
                         "s": dms_stem(r.get("file", "")),
                         "cite": r.get("cite", ""),
                         "guard": guardcls(r.get("guard"))})
        for r in (ch.get("timerSets") or []):
            crow.append({"kind": 1, "step": r.get("step", 0),
                         "a": r.get("valueQ12", 0), "s": None,
                         "cite": r.get("cite", ""),
                         "guard": guardcls(r.get("guard"))})
        for r in (ch.get("dmsIndexWrites") or []):
            crow.append({"kind": 2, "step": r.get("step", 0),
                         "a": r.get("value", 0), "s": None,
                         "cite": r.get("cite", ""), "guard": 0})
        for r in (ch.get("machineSets") or []):
            w, v = wrval(r.get("write", ""))
            # the machineSet kinds: 12 "++" (the default bump), 13 "= 0",
            # 14 "= NO_VALUE", 15 "= N", 16 another write form; `a` = the
            # written value (kinds 4-7 stay the spawns2 family's own)
            crow.append({"kind": 12 + w if w < 5 else 16,
                         "step": r.get("step", 0), "a": v,
                         "s": None, "cite": r.get("cite", ""),
                         "guard": guardcls(r.get("guard"))})
        for r in (ch.get("spawns2") or []):
            # the row kinds: 4 modelLoad / 5 slotSpawn / 6 slotDespawn /
            # 7 anmRestore (the master's case-0 restore + the skip-path
            # case-8 load/spawn rows)
            k = {"modelLoad": 4, "slotSpawn": 5, "slotDespawn": 6,
                 "anmRestore": 7}.get(r.get("kind"), 8)
            stem = None
            if k == 4:
                for pair in ((r.get("anmSwapDuring") or {}).get("last")
                             or []):
                    stem = dms_stem(pair.get("file", ""))
            crow.append({"kind": k,
                         "step": r.get("step", 0),
                         "a": sp2slot(r.get("slot")),
                         "s": stem if stem else r.get("charaId", ""),
                         "cite": r.get("cite", ""), "guard": 0})
        ownfns = set(fnshort(g.get("fn"))
                     for g in (e.get("fnGroups") or []))
        armed = 1 if any(fnshort(s[2]) in ownfns for s in segs) else 0
        chains.append({"name": name, "master": master,
                       "masterCite": ch.get("masterCite") or "",
                       "armed": armed,
                       "segFirst": segFirst, "nSegs": len(segs),
                       "rowFirst": rowFirst,
                       "nRows": len(crow) - rowFirst,
                       "brFirst": brFirst,
                       "nBr": len(br_pool) - brFirst})
    emit_rows("Sh1SemCChainSeg", "k_semCChainSegs", seg_pool,
              '{ "%s", %d, "%s" }',
              lambda s: (s["dms"], s["fnGroup"], s["fn"]))
    emit_rows("Sh1SemCChainBranch", "k_semCChainBranches", br_pool,
              '{ %d, "%s", "%s", "%s", "%s" }',
              lambda b: (b.get("state", 0), b.get("flag", ""),
                         fnshort(b.get("true")), fnshort(b.get("false")),
                         b.get("cite", "")))
    emit_rows("Sh1SemCChainRow", "k_semCChainRows", crow,
              '{ %d, %d, %d, %s, "%s", %d }',
              lambda r: (r["kind"], r["step"], r["a"],
                         ('"%s"' % r["s"]) if r["s"] else "NULL",
                         r["cite"], r["guard"]))
    out.append("static const Sh1SemCChain k_semCChains[] = {")
    for c in chains:
        out.append('    { "%s", "%s", "%s", %d, k_semCChainSegs + %d, %d,'
                   ' k_semCChainRows + %d, %d, k_semCChainBranches + %d,'
                   ' %d },'
                   % (c["name"], c["master"],
                      (c["masterCite"] or "")[:110],
                      c["armed"],
                      c["segFirst"], c["nSegs"],
                      c["rowFirst"], c["nRows"],
                      c["brFirst"], c["nBr"]))
    out.append("    { NULL, NULL, NULL, 0, NULL, 0, NULL, 0, NULL, 0 }")
    out.append("};")
    out.append("")

    # ---------- 5. THE DRIVER INDEX (k_semCDrivers) --------------------
    out.append("/* the per-driver index: the row spans + the fn-group")
    out.append(" * dispatch classes (0 sequential, 1 event — A1 §6 D-2a). */")
    out.append("typedef struct { const char *name;")
    out.append("  const int8_t *disp; int nGroups;")
    out.append("  const Sh1SemCMsg *msgs; int nMsgs;")
    out.append("  const Sh1SemCState *states; int nStates;")
    out.append("  const Sh1SemCSpawn *spawns; int nSpawns;")
    out.append("  const Sh1SemCSpawn2 *spawns2; int nSpawns2;")
    out.append("  const Sh1SemCWait *waits; int nWaits;")
    out.append("  const Sh1SemCSfx *sfx; int nSfx;")
    out.append("  const Sh1SemCTimer *timers; int nTimers;")
    out.append("  const Sh1SemCAnimTimer *animTimers; int nAnimTimers;")
    out.append("  const Sh1SemCFade *fades; int nFades;")
    out.append("  const Sh1SemCStepRow *stepInc; int nStepInc;")
    out.append("  const Sh1SemCStepRow *stepReset; int nStepReset;")
    out.append("  const Sh1SemCCrossF *cross; int nCross;")
    out.append("  const Sh1SemCSongChange *songChange; int nSongChange;")
    out.append("  const Sh1SemCRumble *rumble; int nRumble;")
    out.append("  const Sh1SemCJump *jumps; int nJumps;")
    out.append("  const Sh1SemCAGate *agates; int nAGates;")
    out.append("  const Sh1SemCDmsRead *dmsReads; int nDmsReads;")
    out.append("  const Sh1SemCClear *clears; int nClears;")
    out.append("  const Sh1SemCAnimFlag *animFlags; int nAnimFlags;")
    out.append("  const Sh1SemCSfxPos *sfxPoses; int nSfxPoses;")
    out.append("  const Sh1SemCAwait *awaits; int nAwaits;")
    out.append("  const Sh1SemCTimerC6 *timerC6s; int nTimerC6s;")
    out.append("  const Sh1SemCTimerSet *timerSets; int nTimerSets;")
    out.append("  const Sh1SemCDmsLoad *dmsLoads; int nDmsLoads;")
    out.append("  const Sh1SemCMachine *machines; int nMachines;")
    out.append("  const Sh1SemCDmsIndex *dmsIndex; int nDmsIndex;")
    out.append("  const Sh1SemCSkipGate *skipGates; int nSkipGates;")
    out.append("  const Sh1SemCCam *cams; int nCams;")
    out.append("  const Sh1SemCBoneCam *boneCams; int nBoneCams;")
    out.append("  const Sh1SemCCamShift *camShifts; int nCamShifts;")
    out.append("  const Sh1SemCHeroRotY *heroRotYs; int nHeroRotYs;")
    out.append("  const Sh1SemCLightInt *lightInts; int nLightInts;")
    out.append("  const Sh1SemCLensFlare *lensFlares; int nLensFlares;")
    out.append("  const Sh1SemCEnvPair *envPairs; int nEnvPairs;")
    out.append("  const Sh1SemCTransparent *charaTransparents;")
    out.append("  int nCharaTransparents;")
    out.append("  const Sh1SemCMaterialSet *charaMaterialSets;")
    out.append("  int nCharaMaterialSets;")
    out.append("  const Sh1SemCFireStart *fireStarts; int nFireStarts;")
    out.append("  const Sh1SemCFireKill *fireKills; int nFireKills;")
    out.append("  const Sh1SemCSmokeStage *smokeStages; int nSmokeStages;")
    out.append("  const Sh1SemCWeather *weathers; int nWeathers;")
    out.append("  const Sh1SemCBloodSplash *bloodSplashes;"
               " int nBloodSplashes;")
    out.append("  const Sh1SemCBloodPool *bloodPools; int nBloodPools;")
    out.append("  const Sh1SemCBloodClear *bloodClears; int nBloodClears;")
    out.append("  const Sh1SemCFall *falls; int nFalls;")
    out.append("  const Sh1SemCVibPlay *vibPlays; int nVibPlays;")
    # W183-E1b (the E-SPLIT surface): the two map-event families — the
    # flag writes (the fn's own Savegame_EventFlagSet/Clear sites) + the
    # event arms (the fnGroups' events[] rows that arm each fn). The
    # family order matches the row emission's own tail (k_semCVibPlays
    # then the two new pools) — the struct and the initializer stay in
    # lockstep (the sentinel's arity derives from the row's own text).
    out.append("  const Sh1SemCFlagWrite *flagWrites; int nFlagWrites;")
    out.append("  const Sh1SemCEventArm *eventArms; int nEventArms;")
    out.append("  const Sh1SemCUfoSpawn *ufoSpawns; int nUfoSpawns;")
    out.append("  const Sh1SemCHumLoop *humLoops; int nHumLoops;")
    # W201: the lightSets family's three row sets (the fixed poses +
    # the orbit state writes + the one orbit-pose row)
    out.append("  const Sh1SemCLightSet *lightSets; int nLightSets;")
    out.append("  const Sh1SemCLightOrbitParam *lightOrbitParams;"
               " int nLightOrbitParams;")
    out.append("  const Sh1SemCLightOrbit *lightOrbits; int nLightOrbits; }"
               " Sh1SemCDriver;")
    # the dispatch pools + the row offsets — one flat pass
    disp_pool = []
    out.append("static const int8_t k_semCDisp[] = {")
    line = []
    for name in sorted(sem_rows.keys()):
        gs = sem_rows[name]["fnGroups"]
        for g in gs:
            line.append("%d," % (1 if g.get("dispatch") == "event" else 0))
        line.append("-1,")   # the group-list terminator
        if len(line) >= 30:
            out.append("    " + "".join(line)); line = []
    if line:
        out.append("    " + "".join(line))
    out.append("};")
    out.append("")
    # the row arrays were emitted driver-sorted; compute the spans
    spans = {}
    for name in sorted(sem_rows.keys()):
        r = sem_rows[name]
        spans[name] = {k: len(r[k]) for k in r if k != "fnGroups"}
    out.append("static const Sh1SemCDriver k_semCDrivers[] = {")
    # the offsets accumulate over the SAME iteration order the row arrays
    # were emitted in (sorted driver names)
    off = {}
    for k in ("msgs", "states", "spawns", "spawns2", "waits", "sfx",
              "timers", "animTimers", "fades", "stepInc", "stepReset", "cross",
              "songChange", "rumble", "jumps",
              "agates", "dmsReads", "clears", "animFlags", "sfxPoses",
              "awaits",
              "timerC6s",
              "timerSets",
              "dmsLoads", "machineSets", "dmsIndexWrites", "skipGates",
              "cams", "boneCams", "camShifts", "heroRotYs",
             "lightIntensities", "lensFlares", "worldEnvPairs",
             "charaTransparents", "charaMaterialSets",
             "fireStarts", "fireKills", "smokeStages", "weathers",
             "bloodSplashes", "bloodPools", "bloodClears",
             "flagWrites", "eventArms",
             "ufoSpawns", "humLoops",
             "falls", "vibPlays",
             "lightSets", "lightOrbitParams", "lightOrbits"):
        off[k] = 0
        for name in sorted(sem_rows.keys()):
            n = spans[name].get(k, 0)
            off[(name, k)] = off[k]
            off[k] += n
    dispoff = 0
    dispoffs = {}
    for name in sorted(sem_rows.keys()):
        n = len(sem_rows[name]["fnGroups"])
        dispoffs[name] = dispoff
        dispoff += n + 1
    for name in sorted(sem_rows.keys()):
        s = spans[name]
        out.append('    { "%s", k_semCDisp + %d, %d,'
                   ' k_semCMsgs + %d, %d, k_semCStates + %d, %d,'
                   ' k_semCSpawns + %d, %d, k_semCSpawns2 + %d, %d,'
                   ' k_semCWaits + %d, %d, k_semCSfx + %d, %d,'
                   ' k_semCTimers + %d, %d, k_semCAnimTimers + %d, %d,'
                   ' k_semCFades + %d, %d,'
                   ' k_semCStepInc + %d, %d, k_semCStepReset + %d, %d,'
                   ' k_semCCross + %d, %d, k_semCSongChange + %d, %d, k_semCRumbles + %d, %d,'
                   ' k_semCJumps + %d, %d,'
                   ' k_semCAGates + %d, %d, k_semCDmsReads + %d, %d,'
                   ' k_semCClears + %d, %d, k_semCAnimFlags + %d, %d,'
                   ' k_semCSfxPos + %d, %d,'
                   ' k_semCAwaits + %d, %d,'
                   ' k_semCTimerC6s + %d, %d,'
                   ' k_semCTimerSets + %d, %d, k_semCDmsLoads + %d, %d,'
                   ' k_semCMachines + %d, %d, k_semCDmsIndex + %d, %d,'
                   ' k_semCSkipGates + %d, %d,'
                   ' k_semCCams + %d, %d, k_semCBoneCams + %d, %d,'
                   ' k_semCCamShifts + %d, %d,'
                   ' k_semCHeroRotYs + %d, %d,'
                   ' k_semCLightInts + %d, %d,'
                   ' k_semCLensFlares + %d, %d,'
                   ' k_semCEnvPairs + %d, %d,'
                   ' k_semCTransparents + %d, %d,'
                   ' k_semCMaterialSets + %d, %d,'
                   ' k_semCFireStarts + %d, %d,'
                   ' k_semCFireKills + %d, %d,'
                   ' k_semCSmokeStages + %d, %d,'
                   ' k_semCWeathers + %d, %d,'
                   ' k_semCBloodSplashes + %d, %d,'
                   ' k_semCBloodPools + %d, %d,'
                   ' k_semCBloodClears + %d, %d,'
                   ' k_semCFalls + %d, %d, k_semCVibPlays + %d, %d,'
                   ' k_semCFlagWrites + %d, %d, k_semCEventArms + %d, %d,'
                   ' k_semCUfoSpawns + %d, %d,'
                   ' k_semCHumLoops + %d, %d,'
                   ' k_semCLightSets + %d, %d,'
                   ' k_semCLightOrbitParams + %d, %d,'
                   ' k_semCLightOrbits + %d, %d },'
                   % (name, dispoffs[name], len(sem_rows[name]["fnGroups"]),
                      off[(name, "msgs")], s.get("msgs", 0),
                      off[(name, "states")], s.get("states", 0),
                      off[(name, "spawns")], s.get("spawns", 0),
                      off[(name, "spawns2")], s.get("spawns2", 0),
                      off[(name, "waits")], s.get("waits", 0),
                      off[(name, "sfx")], s.get("sfx", 0),
                      off[(name, "timers")], s.get("timers", 0),
                      off[(name, "animTimers")], s.get("animTimers", 0),
                      off[(name, "fades")], s.get("fades", 0),
                      off[(name, "stepInc")], s.get("stepInc", 0),
                      off[(name, "stepReset")], s.get("stepReset", 0),
                      off[(name, "cross")], s.get("cross", 0),
                      off[(name, "songChange")], s.get("songChange", 0),
                      off[(name, "rumble")], s.get("rumble", 0),
                      off[(name, "jumps")], s.get("jumps", 0),
                      off[(name, "agates")], s.get("agates", 0),
                      off[(name, "dmsReads")], s.get("dmsReads", 0),
                      off[(name, "clears")], s.get("clears", 0),
                      off[(name, "animFlags")], s.get("animFlags", 0),
                      off[(name, "sfxPoses")], s.get("sfxPoses", 0),
                      off[(name, "awaits")], s.get("awaits", 0),
                      off[(name, "timerC6s")], s.get("timerC6s", 0),
                      off[(name, "timerSets")], s.get("timerSets", 0),
                      off[(name, "dmsLoads")], s.get("dmsLoads", 0),
                      off[(name, "machineSets")], s.get("machineSets", 0),
                      off[(name, "dmsIndexWrites")],
                      s.get("dmsIndexWrites", 0),
                      off[(name, "skipGates")], s.get("skipGates", 0),
                      off[(name, "cams")], s.get("cams", 0),
                      off[(name, "boneCams")], s.get("boneCams", 0),
                      off[(name, "camShifts")], s.get("camShifts", 0),
                      off[(name, "heroRotYs")], s.get("heroRotYs", 0),
                      off[(name, "lightIntensities")],
                      s.get("lightIntensities", 0),
                      off[(name, "lensFlares")], s.get("lensFlares", 0),
                      off[(name, "worldEnvPairs")],
                      s.get("worldEnvPairs", 0),
                      off[(name, "charaTransparents")],
                      s.get("charaTransparents", 0),
                      off[(name, "charaMaterialSets")],
                      s.get("charaMaterialSets", 0),
                      off[(name, "fireStarts")], s.get("fireStarts", 0),
                      off[(name, "fireKills")], s.get("fireKills", 0),
                      off[(name, "smokeStages")], s.get("smokeStages", 0),
                      off[(name, "weathers")], s.get("weathers", 0),
                      off[(name, "bloodSplashes")],
                      s.get("bloodSplashes", 0),
                      off[(name, "bloodPools")], s.get("bloodPools", 0),
                      off[(name, "bloodClears")],
                      s.get("bloodClears", 0),
                      off[(name, "falls")], s.get("falls", 0),
                      off[(name, "vibPlays")], s.get("vibPlays", 0),
                      off[(name, "flagWrites")], s.get("flagWrites", 0),
                      off[(name, "eventArms")], s.get("eventArms", 0),
                      off[(name, "ufoSpawns")], s.get("ufoSpawns", 0),
                      off[(name, "humLoops")], s.get("humLoops", 0),
                      off[(name, "lightSets")], s.get("lightSets", 0),
                      off[(name, "lightOrbitParams")],
                      s.get("lightOrbitParams", 0),
                      off[(name, "lightOrbits")], s.get("lightOrbits", 0)))
    # W183 (the regeneration-proof law): the sentinel arity is DERIVED
    # from the LAST EMITTED ROW's own text — one " + " per family pair
    # (k_semCDisp + off, n, ...), so the count can never drift from the
    # rows again. The literal head "NULL, NULL, 0," already carries the
    # name + the FIRST pair (disp), so the repetitions are N-1. A
    # hand-maintained literal here drifted twice (main's 38 vs its 40
    # families; the pre-rebase branch's 41 vs 43 after the W182 merges)
    # — the W181 lesson: the table, the struct and the sentinel must
    # stay in lockstep WITHOUT a human count.
    _n_pairs = out[-1].count(' + ')
    out.append("    { NULL, NULL, 0," + " NULL, 0," * (_n_pairs - 1) + " }")
    out.append("};")
    out.append("")
    # W137: the calls a case makes on the tick it LEAVES the step — its
    # own `if (g_SysWork.sysStateSteps[0] != N) { ... }` tail
    out.append("/* W137: THE STEP-EXIT CALLS — `if (g_SysWork.sysStateSteps"
               "[0] != N)` at the")
    out.append(" * end of case N: the body has just advanced the step, so"
               " the call runs on the")
    out.append(" * tick the step is left. kind 0 = SD_Call(id), 1 ="
               " SetState(target, id),")
    out.append(" * 2 = SysWork_StateStepReset() (the default clause runs"
               " next),")
    out.append(" * 3 = Savegame_EventFlag Set/Clear of flag id (W201: the"
               " `steps != N`")
    out.append(" * flagwrite tail — UFO5's EventFlag_412, PARK's 463;"
               " target carries the")
    out.append(" * op: \"set\"/\"clear\"). The")
    out.append(" * same calls are among the step rows above;"
               " sem_enter_step skips them. */")
    out.append("typedef struct { const char *name; int16_t fnGroup, step,"
               " kind, id; const char *target; } Sh1SemCExit;")
    out.append("static const Sh1SemCExit k_semCExits[] = {")
    for name in sorted(sem_rows.keys()):
        for kind, key, idk in ((0, "sfx", "sfxId"), (1, "states", "state"),
                               (2, "stepReset", None),
                               (3, "flagWrites", "flagIdx")):
            for r in sem_rows[name][key]:
                if r.get("atExit"):
                    # W201: kind 3's target carries the flagwrite op
                    # ("set"/"clear") — the Sh1SemCExit target slot, the
                    # same field kind 1's chara name rides.
                    tgt = r.get("target", "")
                    if kind == 3:
                        tgt = "clear" if r.get("op") == 1 else "set"
                    out.append('    { "%s", %d, %d, %d, %d, "%s" },'
                               '   /* %s */'
                               % (name, r["fnGroup"], r["step"], kind,
                                  r[idk] if idk else 0, tgt,
                                  r["cite"].split(" ")[0]))
    out.append("    { NULL, 0, 0, 0, 0, NULL }")
    out.append("};")
    out.append("")

def fs_buffer(b):
    """"FS_BUFFER_18" -> 18 (a dmsLoads row's destination buffer)."""
    return int(str(b)[len("FS_BUFFER_"):])

def dms_stem(f):
    """FILE_ANIM_LAST5_DMS -> "LAST5" (the dmsLoads/chain rows' file)."""
    f = str(f or "")
    if f.startswith("FILE_ANIM_"):
        f = f[len("FILE_ANIM_"):]
    if f.endswith("_DMS"):
        f = f[:-4]
    return f

if __name__ == "__main__":
    main()
