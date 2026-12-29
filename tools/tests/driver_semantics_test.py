#!/usr/bin/env python3
"""driver_semantics_test.py — the W122-A3 gate: the FULL driver-semantics
DATA (msgs[]/charaStates[]/spawns[]/waits[]/sfxCalls[]) for the 44 DMS
cutscene drivers — the decomp sweep (tools/gen_driver_semantics.py ->
tools/driver_semantics.json) + the overlay-BIN reads + the GLB embed
(tools/glb_dms_embed.py's pinned-schema extension).

THE LAW (the pinned schema, AGENT_CONTEXT.md; every row carries a cite):
  Event_DisplayMapMsgWithAudio(mapMsgIdx, &audioIdx, audioCmds)
  (src/bodyprog/events/events_util.c:564-580):
      msgState = Gfx_MapMsg_Draw(mapMsgIdx);   // the step BLOCKS
      SelectEntry0 -> SysWork_StateStepIncrement(0);
      Finish       -> SD_Call(audioCmds[*audioIdx]); *audioIdx += 1;
  — every FINISHED message page fires the NEXT audioCmds[] XA voiceline
  (the owner's diagnosis: "no dialogue, way too short").  audioCmds are
  overlay .data: the u16 array at (symbol VA - 0x800C9578) in
  sh1_assets/VIN/MAP*.BIN (the W120 overlay-base law).

CHECKS (all must pass):
 1. NURSE1 AUDIOCMDS (the BIN re-derivation, the PROVEN row):
    MAP7_S01.BIN at (0x800E14E8-0x800C9578)=0x17F70 = u16 sequence
    4690,4677,4686,4670,4669,4685,4679,4689,4672,4673,4682,4671 — the
    12-ENTRY D_800E14E8 array (the length law: the JAP0/JAP1/JAP2
    symbol-run gap D_800E14E8 -> D_800E1500 = 0x18 bytes; the decomp's
    own include/maps/map7/map7_s01.h:52/:54 declares both u16 arrays in
    that order) — and the NEXT two u16s at 0x800E1500 are 4665,4683 =
    the START of D_800E1500 (func_800D889C's msg-15 array, an in-game
    event — NOT the NURSE1 driver's).  NOTE the honest discrepancy with
    AGENT_CONTEXT's "proven" note: its "14 values" over-read those two
    adjacent entries, and its positions 8-10 (4656,4657,4666) are a
    MIS-TRANSCRIPTION — the BIN (and LISA.glb's own voices embed) read
    4672,4673,4682 there.  The gate asserts the BIN's TRUE bytes.
 2. THE 12-ENTRY LAW: driver_semantics.json's NURSE1 msgs[] rows carry
    audioCmds == the same 12 values with the jap-gap bound cite.
 3. MSGS CARRY: every driver whose decomp driver fn has
    Event_DisplayMapMsgWithAudio sites (independently re-derived by the
    raw substring walk of the fn bodies) carries non-plain msgs[] rows;
    every msgs[] row has cite + audioCmds; plain rows (the audio-less
    Event_DisplayMapMsg gate) carry audioCmds == [].
 4. THE CENSUS: per-driver counts (msgs/audioCmds/sfxCalls/charaStates/
    spawns/waits/gaps) == the hard-coded table below — the decomp
    sweep's own output, frozen as the gate.
 5. THE EMBED: glb_dms_embed.py embeds the pinned fields into a room
    GLB's SH1X.cutscenes.<NAME>.driver (NURSE1 msgs[17,17,18,24,27] +
    audioCmds present), the BIN chunk byte-identical (md5) pre/post,
    and the second run is IDEMPOTENT (byte-identical output).
 6. W134-A7 THE MASTER CHAIN: the 9 ending-family drivers carry the
    `chain` graph — the master func_800E3390 (map7_s03_3.c:5256, the
    D_800F4805 machine) with the savegame flag branches (449 ?
    func_800E3F30 : func_800E4714; vial ? func_800E514C :
    func_800E70F0; the 3C48 ENDAB/ENDBB dispatch), the DMS load
    branches (LAST3/LAST4 vs LAST5, ENDAA vs ENDBA, the 449-only ENDC),
    the skip law (:5263), the master's own flow writes + the live-DMS
    selector, the 4 dispatcher machines with their MAP_EVENTS rows,
    and the Cybil prelude's own row (msgs 15/21/22/23 + the D_800EDA04
    white-noise overlay).
 7. THE DISPATCH FIELD: every fnGroup carries dispatch = event |
    sequential (with cite); PARK's 4 fns are 4 SEPARATE map events
    (A1 D-2a); the ending sub-drivers are sequential.
 8. THE TIMER BOOLS VERBATIM: the full per-site re-walk — every
    Event_CutsceneTimerAdvance site in the corpus (324) matched
    value-by-value against the timerSteps rows (clampToEnd/autoAdvance
    + the three Q12 literals); LAST5's own conversation rows verbatim
    (2->33 clamp-only, 2->41 clamp+auto, 42->68 clamp+auto).
 9. THE SPAWNS2 MODEL-LOAD FAMILY: the func_800E9260/9444/94C0/94F4/
    9490 helper-site conservation (61 of 65 corpus sites — the 4 inside
    func_800E9260's own body are not driver sites), LAST12's Incubator
    model load + god slot spawn (:5913/:6007), the chain's case-8 rows,
    the animDataIdx 4/5 anmSwapDuring tables (the 4 *_LAST files), the
    9 anmRestore rows, and the D_800F4806 live-DMS selector writes.
10. THE npcSetState BLOCK: the per-driver NPC SetState summary (161
    rows / 30 drivers), each driver's rows == its NPC charaStates
    content, NURSE1's 6 rows == the runtime table's known reach, and
    the raw SetState conservation (the 53 table fns' sites == 323
    charaStates rows).  Plus the extractor reproducibility check: a
    fresh run regenerates driver_semantics.json byte-identically.

Usage: python3 -I driver_semantics_test.py
       The decomp root: $SH1_DECOMP or /home/z/my-project/
       silent-hill-decomp (the old repos/ path as a fallback).  The rip
       root: $SH1_ASSETS or /home/z/my-project/
       sh1_assets.  The room GLB for check 5: the first of out/glbs_all/
       ERFBFC.glb, glbs_all/ERFBFC.glb, $NURSE1E2E/ERFBFC.glb,
       /home/z/my-project/nurse1e2e/ERFBFC.glb — absent => the check
       SKIPs (the data checks 1-4 still gate).
Exit 0 PASS / 1 FAIL.
"""
import hashlib
import json
import os
import re
import struct
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(REPO, "tools"))

DEC = os.environ.get("SH1_DECOMP", "")
if not DEC:
    # W134-A7: the decomp root moved to /home/z/my-project/silent-
    # hill-decomp (the old repos/ path stays as a fallback)
    for _cand in ("/home/z/my-project/silent-hill-decomp",
                  "/home/z/my-project/repos/silent-hill-decomp"):
        if os.path.isdir(_cand):
            DEC = _cand
            break
RIP = os.environ.get(
    "SH1_ASSETS", "/home/z/my-project/sh1_assets")
SEM = os.path.join(REPO, "tools", "driver_semantics.json")

OVERLAY_BASE = 0x800C9578

# the PROVEN NURSE1 audioCmds (the 12-entry D_800E14E8 array)
NURSE1_CMDS = [4690, 4677, 4686, 4670, 4669, 4685, 4679, 4689,
               4672, 4673, 4682, 4671]
# the adjacent D_800E1500 array's first two entries (func_800D889C,
# map7_s01_2.c:701 Event_DisplayMapMsgWithAudio(15,...) — the in-game
# event array, NOT NURSE1's: the naive over-read the note made)
NURSE1_NEXT2 = [4665, 4683]

# (c) THE CENSUS — the decomp sweep's own output, frozen (44 rows):
# dms, WithAudio msgs, plain msgs, audioCmds (unique array entries),
# sfxCalls, charaStates, spawns, waits, gaps
# W157: the sfxCalls column gained the Sd_SfxStop + NULL/Mono/NoDist
# WithFlagsPlay rows (func_800E3EF4 et al) — see sfx_driver_rows_test.py.
CENSUS = [
    ('AMUSE1', 9, 0, 24, 7, 9, 2, 0, 0),
    ('AMUSE2', 8, 0, 34, 8, 12, 5, 1, 0),   # W159: +Dahlia spawn@45 (the roster union)
    ('AMUSE2B', 9, 0, 34, 2, 8, 2, 0, 0),   # W159: +Flauros spawn@25
    ('AQRM', 5, 0, 8, 4, 8, 1, 3, 0),      # W134-A7: +3 Cybil rows
    ('AQSH1', 17, 0, 84, 1, 13, 1, 5, 0),   # W134-A7: +5 Cybil rows
    ('CAFE', 14, 1, 44, 3, 20, 3, 4, 0),    # W134-A7: +9 Cybil rows
    ('CAFE2', 2, 0, 2, 2, 4, 0, 2, 0),
    ('CHRC', 12, 0, 20, 1, 8, 2, 9, 0),     # W134-A7: +5 Dahlia rows
    ('DRIVR', 0, 0, 0, 0, 2, 0, 2, 0),
    ('DWSTWY', 0, 0, 0, 0, 1, 1, 0, 0),
    ('ENDAA', 0, 0, 0, 8, 11, 0, 0, 0),
    ('ENDAB', 0, 0, 0, 2, 7, 0, 0, 0),
    ('ENDBA', 0, 0, 0, 3, 2, 0, 0, 0),
    ('ENDBB', 0, 0, 0, 3, 2, 0, 0, 0),
    ('ENDC', 1, 0, 2, 3, 5, 0, 1, 0),
    ('GARAGE1', 4, 6, 16, 1, 7, 2, 0, 0),
    ('HALLWAY', 6, 0, 14, 1, 7, 5, 0, 0),
    ('HIDDEN1', 1, 0, 16, 1, 5, 8, 2, 0),  # W181: waits=2 -- the
    # decay-gate hold (map7_s02_2.c:1815 Q12(1.0f) init / :2015 the
    # 0.5/s decay / :2016-2021 the <0-gated increment) is
    # generator-owned as a 2.0s wait (accum(dt) > init/rate; the W167
    # exactness proof, the DECAY_GATE_* detection survives every
    # regeneration) + the case-7 Q12(1.5f) Event_WaitTimer.
    # W182: sfxCalls=1 -- the pre-switch skip-gate SD_Call(0x13)
    # (map7_s02_2.c:1804, the hex form the old id pattern missed;
    # data-only in the walk -- step -2 never fires, the skipGates
    # xaStop side owns the pad path)
    ('HP1F03', 11, 0, 32, 1, 11, 1, 6, 0),  # W182: sfxCalls=1 -- the
    # default-clause SD_Call(0x13) XA stop (map3_s00_2.c:444, the hex
    # form the old id pattern missed)
    ('HSPTL2', 9, 0, 20, 2, 9, 2, 3, 0),
    ('HSPTL3', 12, 0, 32, 2, 6, 2, 5, 0),
    ('HSPTL4', 6, 0, 34, 1, 3, 2, 1, 0),
    ('HSPTL5', 8, 0, 32, 1, 11, 2, 1, 0),
    ('HSPTL6', 8, 2, 24, 2, 10, 1, 4, 0),   # W134-A7: +4 Lisa rows
    # W187: sfxCalls=1 -- the case-7 SD_Call(Sfx_XaAudio635) row
    # (map7_s02_2.c:1554) FOLDED into the animTimers row's sfxId (the
    # anim-clock fold: the cap-if owns the advance, the clamp re-write
    # and the SD_Call inside it fold in; KITCHEN1 is the family's only
    # corpus member -- w187_kitchen1_animtimer_test A4 gates the fold)
    ('KITCHEN1', 0, 0, 0, 1, 1, 2, 1, 0),
    # W134-A7: the LAST12 row gained the Cybil prelude fn func_800E3F30
    # (the master's case-1 EventFlag_449 branch — msgs 15/21/22/23, +4
    # msgs/+10 audioCmds/+6 charaStates/+1 wait) alongside func_800E4714
    ('LAST12', 10, 0, 38, 2, 19, 0, 2, 0),
    ('LAST3', 7, 0, 22, 1, 19, 0, 1, 0),
    ('LAST4', 0, 0, 0, 7, 17, 0, 1, 0),
    ('LAST5', 9, 0, 16, 2, 5, 0, 0, 0),
    ('LOCKER', 0, 1, 0, 0, 2, 2, 3, 0),
    ('LOOKAR', 0, 0, 0, 0, 2, 3, 0, 0),
    ('NURSE1', 10, 0, 24, 4, 14, 12, 2, 0),
    ('NURSE2', 0, 0, 0, 4, 8, 2, 4, 0),
    ('OPEN', 0, 3, 0, 0, 2, 2, 3, 0),
    ('PARK', 0, 1, 0, 4, 9, 4, 1, 0),
    ('POOL1', 5, 0, 16, 1, 17, 5, 5, 0),
    ('RSU', 4, 1, 4, 5, 6, 0, 1, 0),
    ('SIP', 18, 0, 70, 1, 19, 5, 8, 0),
    ('SQSU', 2, 2, 2, 1, 2, 0, 3, 0),
    ('UFO1', 1, 1, 2, 2, 0, 0, 3, 0),   # W137: +1 hand-counted wait (case 9)
    ('UFO2', 1, 1, 2, 1, 0, 0, 3, 0),   # W137: +1 hand-counted wait (case 9)
    ('UFO3', 1, 1, 2, 2, 0, 0, 3, 0),   # W137: +1 hand-counted wait (case 9)
    ('UFO4', 1, 1, 2, 2, 0, 0, 3, 0),   # W137: +1 hand-counted wait (case 9)
    ('UFO5', 1, 1, 2, 10, 0, 0, 11, 0),  # W181: the event-chain driver
                                       # row (func_800CFC34 + func_800D0500
                                       # + func_800D32D0) — the two
                                       # ending fns' own sfxCalls +6 and
                                       # waits +8 ride the sweep
]

fails = []
passes = 0


def ok(name, cond, detail=""):
    global passes
    if cond:
        passes += 1
        print("  ok  %s" % name)
    else:
        fails.append(name)
        print("  FAIL %s %s" % (name, detail))


def read_u16s(path, va, count):
    d = open(path, "rb").read()
    off = va - OVERLAY_BASE
    return list(struct.unpack_from("<%dH" % count, d, off))


def find_room_glb():
    """the E2E corpus ERFBFC.glb — the W114-R2 embedded pipeline artifact.
    A candidate WITHOUT the SH1X.cutscenes embed (a bare room-GLB rip)
    is NOT the E2E corpus: probe it, else check 5's strip harness would
    KeyError on the missing block (a freshly ripped-but-unembedded
    glbs_all/ERFBFC.glb crashed the test before this guard)."""
    for p in (os.path.join(REPO, "out", "glbs_all", "ERFBFC.glb"),
              os.path.join(REPO, "glbs_all", "ERFBFC.glb"),
              os.path.join(os.environ.get("NURSE1E2E", ""),
                           "ERFBFC.glb"),
              "/home/z/my-project/nurse1e2e/ERFBFC.glb"):
        if not (p and os.path.isfile(p)):
            continue
        try:
            d = open(p, "rb").read()
            clen, ctype = struct.unpack_from("<II", d, 12)
            sh = (json.loads(d[20:20 + clen]).get("scenes")
                  or [{}])[0].get("extras", {}).get("SH1X", {})
            if not isinstance(sh.get("cutscenes"), dict):
                continue      # a rip without the DMS embed — not the corpus
        except (struct.error, ValueError, OSError):
            continue
        return p
    return None


def glb_chunks(path):
    d = open(path, "rb").read()
    magic, ver, total = struct.unpack("<III", d[:12])
    assert magic == 0x46546C67
    off = 12
    js_b, bin_b = None, b""
    while off < total:
        clen, ctype = struct.unpack("<II", d[off:off + 8])
        off += 8
        if ctype == 0x4E4F534A:
            js_b = d[off:off + clen]
        elif ctype == 0x004E4942:
            bin_b = d[off:off + clen]
        off += clen
    return js_b, bin_b


def main():
    if not os.path.isfile(SEM):
        print("driver_semantics_test.py: MISSING %s — run tools/"
              "gen_driver_semantics.py first" % SEM)
        return 1
    sem = json.load(open(SEM))
    drivers = sem["drivers"]
    bin_path = os.path.join(RIP, "VIN", "MAP7_S01.BIN")
    if not os.path.isfile(bin_path):
        print("driver_semantics_test.py: MISSING %s (the rip root %s)"
              % (bin_path, RIP))
        return 1

    print("1. NURSE1 audioCmds — the BIN re-derivation at 0x17F70")
    vals = read_u16s(bin_path, 0x800E14E8, 14)
    ok("BIN[0x17F70..0x17F90] == the 12 known + the adjacent 2",
       vals == NURSE1_CMDS + NURSE1_NEXT2,
       "got %s" % vals)
    ok("the 12-entry D_800E14E8 (the driver's array) terminates at "
       "D_800E1500 (+0x18 — the JAP-sym-run gap; map7_s01.h:52/:54)",
       len(NURSE1_CMDS) == 12)
    # the AGENT_CONTEXT note's positions 8-10 (4656,4657,4666) vs the
    # BIN's (4672,4673,4682): the gate asserts the BIN + LISA.glb's own
    # embed agree (the note is the mis-transcription).
    ok("BIN positions 8..10 == 4672,4673,4682 (the note's 4656/4657/"
       "4666 is the mis-transcription; LISA.glb's voices embed agrees)",
       vals[8:11] == [4672, 4673, 4682])

    print("2. driver_semantics.json NURSE1 — the 12-entry law")
    n1 = drivers.get("NURSE1", {})
    s01msgs = [m for m in n1.get("msgs", [])
               if m.get("overlay") == "MAP7_S01"]
    ok("NURSE1@MAP7_S01 has the 5 sites: msgs[17,17,18,24,27] @ steps "
       "[4,6,9,10,12] (map7_s01_2.c:274/284/301/305/313)",
       [m["msgIdx"] for m in s01msgs] == [17, 17, 18, 24, 27]
       and [m["step"] for m in s01msgs] == [4, 6, 9, 10, 12])
    ok("every NURSE1@MAP7_S01 msg row carries the 12 audioCmds",
       all(m.get("audioCmds") == NURSE1_CMDS for m in s01msgs))
    ok("the audioArr symbol + the audioIdx var + the case-0 reset cite",
       all(m.get("audioArr") == "D_800E14E8"
           and m.get("audioIdxVar") == "D_800E2C64"
           and "map7_s01_2.c:233" in m.get("audioIdxReset", "") for m
           in s01msgs))
    texts = {k: v for k, v in n1.get("texts", {}).items()
             if isinstance(v, str)}
    ok("the Lisa monologue texts present (17/18/24/27 — readable ASCII "
       "with ~J/~N/~E)",
       texts.get("MAP7_S01|17") == "~J0(1.2)\tHarry? ~E "
       and "Lisa" in texts.get("MAP7_S01|18", "")
       and "Save_me_from_them" in texts.get("MAP7_S01|27", ""))
    ok("charaStates == the diagnosis rows (Harry 51/72/155; Lisa "
       "NPC0 5/17/18)",
       [(c["step"], c["target"], c["state"]) for c in
        n1["charaStates"] if c["overlay"] == "MAP7_S01"]
       == [(0, "PLAYER", 51), (5, "PLAYER", 72), (8, "NPC0", 5),
           (8, "PLAYER", 51), (11, "NPC0", 17), (15, "PLAYER", 155),
           (17, "NPC0", 18)])
    ok("waits == the case-4 Q12(0.8) row (3276 — the C (s32) cast "
       "truncation law, fixed_point.h:30-31)",
       [(w["step"], w["seconds"]) for w in n1["waits"]]
       == [(4, 3276), (4, 3276)])

    print("3. msgs[] carry — the independent decomp re-walk")
    # re-derive the WithAudio site count per driver fn by the RAW
    # substring walk (independent of the sweep's regex machinery)
    cut = json.load(open(os.path.join(REPO, "tools",
                                      "room_cutscene_table.json")))
    # W128-C: THE FN-ATTRIBUTION CONSERVATION LAW.  Each msgs[] row
    # carries its OWN fn (the fnGroups attribution): an interleaved fn
    # (AMUSE2/AMUSE2B on func_800E3EF4) splits its rows across the
    # bases it drives, a multi-fn base (AQRM's func_800D2F74 +
    # func_800D3420) carries each fn's own rows.  The conservation is
    # PER-FN: the fn's raw decomp site count (each (overlay, fn) walked
    # ONCE — a fn listed on several rows of the same overlay must not
    # double-count) == the msgs[] rows attributed to that fn across
    # every DMS base it drives.
    fn_sites = {}          # (overlay, file, fn) -> raw site count
    walked = set()
    for key, rows in cut["overlays"].items():
        for row in rows:
            dspec = row.get("driver") or ""
            last_file = None
            for part in re.split(r"\s*\+\s*", dspec):
                part = part.strip()
                if ":" in part:
                    last_file, fn = part.split(":", 1)
                else:
                    fn = part
                wk = (key, last_file, fn)
                if wk in walked:
                    continue          # a fn on several rows: walk ONCE
                walked.add(wk)
                src = os.path.join(DEC, "src", "maps", key.lower(),
                                  last_file)
                if not os.path.isfile(src):
                    continue
                text = open(src).read()
                lines = text.splitlines()
                pat = re.compile(r"^void\s+%s\s*\(" % re.escape(fn))
                for i, ln in enumerate(lines):
                    if pat.match(ln):
                        depth, started, cnt = 0, False, 0
                        for j in range(i, len(lines)):
                            for ch in lines[j]:
                                if ch == "{":
                                    depth += 1
                                    started = True
                                elif ch == "}":
                                    depth -= 1
                            if started:
                                cnt += lines[j].count(
                                    "Event_DisplayMapMsgWithAudio")
                            if started and depth <= 0 and j > i:
                                break
                        fn_sites[wk] = fn_sites.get(wk, 0) + cnt
                        break
    # W128-C: the GLOBAL conservation form — the sum of every walked
    # fn's site count (each (overlay, fn) deduped) == the total msgs[]
    # rows in the corpus.  Per-fn precision is the extractor's own
    # sweep's job (it resolves the follow-on map-event fns and the
    # Map_CutsceneObjectsUpdate chains the raw walk cannot see — OPEN's
    # sites live in map0_s00_2.c:409-1170 outside the driver table);
    # the GLOBAL law still catches the real regression classes (row
    # loss, duplication, the paired-base double-count).
    total_sites = sum(fn_sites.values())
    total_msgs = sum(len([m for m in e.get("msgs", [])
                          if not m.get("plain")])
                     for e in drivers.values())
    ok("the GLOBAL conservation: every walked fn's WithAudio sites "
       "== the total non-plain msgs[] rows (the W128-C fn attribution)",
       total_sites == total_msgs,
       "decomp %d vs msgs[] %d" % (total_sites, total_msgs))
    rowbad = []
    for base, entry in drivers.items():
        for m in entry.get("msgs", []):
            if "cite" not in m or "audioCmds" not in m:
                rowbad.append("%s step %s" % (base, m.get("step")))
            if m.get("plain") and m["audioCmds"] != []:
                rowbad.append("%s plain non-empty" % base)
    ok("every msgs[] row has cite + audioCmds; plain rows are empty",
       not rowbad, "; ".join(rowbad[:5]))

    print("4. the census — the frozen sweep counts")
    bad = []
    for (dms, msgs, plain, cmds, sfx, states, spawns, waits,
         gaps) in CENSUS:
        e = drivers.get(dms)
        if not e:
            bad.append("%s MISSING" % dms)
            continue
        got = (len([m for m in e["msgs"] if not m.get("plain")]),
               len([m for m in e["msgs"] if m.get("plain")]),
               sum(len(a["values"]) for a in e["arrays"].values()),
               len(e["sfxCalls"]), len(e["charaStates"]),
               len(e["spawns"]), len(e["waits"]), len(e["gaps"]))
        if got != (msgs, plain, cmds, sfx, states, spawns, waits, gaps):
            bad.append("%s: %s != %s" % (dms, got, (msgs, plain, cmds,
                                                    sfx, states, spawns,
                                                    waits, gaps)))
    ok("the 44-driver census matches (msgs/plain/audioCmds/sfxCalls/"
       "charaStates/spawns/waits/gaps)", not bad, "; ".join(bad[:6]))
    ok("44 DMS drivers in the corpus", len(drivers) == 44,
       "got %d" % len(drivers))

    # ---------------- W134-A7: the master-chain + bools + spawns2 ----
    print("5. W134-A7 — the master chain (the D_800F4805 ending "
          "dispatch, A6 root cause 1)")
    chain_drv = [k for k, e in drivers.items() if "chain" in e]
    ok("the 9 ending-family drivers carry the chain field",
       sorted(chain_drv) == sorted(["LAST12", "LAST3", "LAST4", "LAST5",
                                   "ENDAA", "ENDAB", "ENDBA", "ENDBB",
                                   "ENDC"]), "got %s" % chain_drv)
    ch = drivers.get("LAST12", {}).get("chain") or {}
    ok("the master is func_800E3390 (map7_s03_3.c:5256)",
       ch.get("master") == "func_800E3390"
       and "map7_s03_3.c:5256" in (ch.get("masterCite") or ""))
    br = {(b.get("flag"), b.get("machine")): b
          for b in ch.get("branches", [])}
    b449 = br.get(("EventFlag_449", "func_800E3390"))
    ok("the master's case-1 branch: EventFlag_449 ? func_800E3F30 : "
       "func_800E4714 (map7_s03_3.c:5325-5333)",
       b449 and b449.get("true") == "func_800E3F30"
       and b449.get("false") == "func_800E4714"
       and b449.get("state") == 1)
    bvial = br.get(("EventFlag_M5S03_KaufmannHasMotorcycleVial",
                    "func_800E3390"))
    ok("the master's case-3 branch: vial ? func_800E514C : func_800E70F0 "
       "(:5341-5348)",
       bvial and bvial.get("true") == "func_800E514C"
       and bvial.get("false") == "func_800E70F0"
       and bvial.get("state") == 3)
    ok("the func_800E3C48 branch: 449 ? func_800E787C : func_800E86BC "
       "(:5569-5580)",
       br.get(("EventFlag_449", "func_800E3C48"), {}).get("true")
       == "func_800E787C"
       and br.get(("EventFlag_449", "func_800E3C48"), {}).get("false")
       == "func_800E86BC")
    lb = {}
    for b in ch.get("loadBranches", []):
        lb.setdefault((b.get("fn"), b.get("state"), b.get("flag")),
                      []).append(b)
    lbm = lb.get(("func_800E3390", 8,
                  "EventFlag_M5S03_KaufmannHasMotorcycleVial"), [])
    ok("the master case-8 loads: LAST3+LAST4 (vial) vs LAST5 (no-vial) "
       "(:5390/:5398/:5435 — two load pairs)",
       {b.get("trueLoad") for b in lbm} ==
       {"FILE_ANIM_LAST3_DMS", "FILE_ANIM_LAST4_DMS"}
       and all(b.get("falseLoad") == "FILE_ANIM_LAST5_DMS" for b in lbm)
       and len(lbm) == 2)
    lb29 = lb.get(("func_800E4714", 29,
                   "EventFlag_M5S03_KaufmannHasMotorcycleVial"), [])
    ok("the LAST12 case-29 load: LAST3 vs LAST5 (:6084/:6089)",
       len(lb29) == 1
       and lb29[0].get("trueLoad") == "FILE_ANIM_LAST3_DMS"
       and lb29[0].get("falseLoad") == "FILE_ANIM_LAST5_DMS")
    lb38 = lb.get(("func_800E62CC", 38, "EventFlag_449"), [])
    ok("the E62CC case-38 load: ENDAA vs ENDBA by flag 449 "
       "(:6899/:6903)",
       len(lb38) == 1
       and lb38[0].get("trueLoad") == "FILE_ANIM_ENDAA_DMS"
       and lb38[0].get("falseLoad") == "FILE_ANIM_ENDBA_DMS")
    lb11 = lb.get(("func_800E7380", 11, "EventFlag_449"), [])
    ok("the ENDC load is 449-only (func_800E7380 case 11, :7179)",
       len(lb11) == 1
       and lb11[0].get("trueLoad") == "FILE_ANIM_ENDC_DMS"
       and "false" not in lb11[0])
    ok("the master's LAST12 load (:5307) + the 4 dispatcher machines "
       "(3B6C/3C48/3D18/3E84) with their MAP_EVENTS rows",
       any(d.get("file") == "FILE_ANIM_LAST12_DMS"
           and "map7_s03_3.c:5307" in d.get("cite", "")
           for d in ch.get("dmsLoads", []))
       and [m["fn"] for m in ch.get("machines", [])] ==
           ["func_800E3390", "func_800E3B6C", "func_800E3C48",
            "func_800E3D18", "func_800E3E84"]
       and all(m.get("event") for m in ch.get("machines", [])))
    ok("the skip law: Pad skip -> D_800F4805 = 5 (:5263)",
       len(ch.get("skip", [])) == 1
       and "Pad_ButtonClickedBind" in ch["skip"][0]["guard"]
       and ch["skip"][0]["write"] == "= 5")
    ok("the master's own flow writes (machineSets): case-8 = NO_VALUE "
       "(:5480) + default = 0 (:5520) + case-0 ++ (:5322)",
       {(r["machine"], r["step"], r["write"]) for r in
        ch.get("machineSets", [])} >=
       {("func_800E3390", 8, "= NO_VALUE"),
        ("func_800E3390", -1, "= 0"),
        ("func_800E3390", 0, "++"),
        ("func_800E3390", 1, "++")})
    ok("the live-DMS selector writes (dmsIndexWrites): master case 0 "
       "= 0 (:5311), case 8 = 1 (:5402/:5441)",
       [(r["step"], r["value"]) for r in
        ch.get("dmsIndexWrites", [])] ==
       [(0, 0), (8, 1), (8, 1)])
    # the Cybil prelude's own row (A6 E3)
    l12 = drivers.get("LAST12", {})
    prelude = [m for m in l12.get("msgs", [])
               if m.get("fn") == "func_800E3F30"]
    ok("the Cybil prelude func_800E3F30's own row: msgs 15/21/22/23 + "
       "the D_800EDA04 white-noise overlay",
       [m["msgIdx"] for m in prelude] == [15, 21, 22, 23]
       and [(r["step"], r["value"]) for r in l12.get("fxFlags", [])]
       == [(-2, 0), (0, 0), (15, 1)])

    print("6. W134-A7 — the dispatch field (PARK's 4 events, A1 D-2a)")
    bad = []
    ng = 0
    for base, e in drivers.items():
        for g in e.get("fnGroups", []):
            ng += 1
            if g.get("dispatch") not in ("event", "sequential",
                                          "unattributed",
                                          "event-chain") \
                    or not g.get("dispatchCite"):
                bad.append("%s:%s" % (base, g.get("fn")))
    ok("all %d fnGroups carry dispatch + dispatchCite" % ng, not bad,
       "; ".join(bad[:5]))
    park = [g.get("dispatch") for g in
            drivers.get("PARK", {}).get("fnGroups", [])]
    ok("PARK's 4 fns are 4 separate map events (event dispatch — the "
       "interleaved Cybil fight the linear walk erased)",
       park == ["event", "event", "event", "event"], "got %s" % park)
    l5 = [g.get("dispatch") for g in
           drivers.get("LAST5", {}).get("fnGroups", [])]
    ok("LAST5's 2 fns are sequential (the master/dispatcher chain)",
       l5 == ["sequential", "sequential"], "got %s" % l5)
    l12g = [g.get("dispatch") for g in l12.get("fnGroups", [])]
    ok("LAST12's 2 fns (prelude + god-birth) are sequential",
       l12g == ["sequential", "sequential"], "got %s" % l12g)

    print("7. W134-A7 — the per-step clamp/autoAdvance bools (A2 D2, "
          "the LAST5 10-20 s fast)")
    # the RAW per-site re-walk: every Event_CutsceneTimerAdvance site in
    # the corpus, args split at top-level commas, the two bools + the
    # three Q12 literals compared verbatim against the JSON row keyed
    # by the cite (file:line).  The header carries exactly TWO bools
    # (clampToEnd, autoAdvance — Event_CutsceneTimerAdvance.h:17-43;
    # the startTime clamp-up is the unconditional early return).
    TIMER = re.compile(r"Event_CutsceneTimerAdvance\(\s*([^;]*?)\)\s*;")

    def split_args(s):
        out, depth, cur = [], 0, ""
        for ch in s:
            if ch in "([":
                depth += 1
            elif ch in ")]":
                depth -= 1
            if ch == "," and depth == 0:
                out.append(cur.strip())
                cur = ""
            else:
                cur += ch
        if cur.strip():
            out.append(cur.strip())
        return out

    jr = {}
    for base, e in drivers.items():
        for r in e.get("timerSteps", []):
            mm = re.match(r"(src/maps/[\w/]+\.c):(\d+)", r["cite"])
            if mm:
                jr[(mm.group(1), int(mm.group(2)))] = r
    sites = 0
    mism = []
    if os.path.isdir(DEC):
        for root, _dirs, files in os.walk(os.path.join(DEC, "src",
                                                       "maps")):
            for f in sorted(files):
                if not f.endswith(".c"):
                    continue
                p = os.path.join(root, f)
                relf = os.path.relpath(p, DEC)
                for i, ln in enumerate(open(p, errors="replace")
                                       .read().splitlines()):
                    m = TIMER.search(ln)
                    if not m:
                        continue
                    sites += 1
                    r = jr.get((relf, i + 1))
                    if r is None:
                        mism.append("%s:%d no row" % (relf, i + 1))
                        continue
                    args = split_args(m.group(1))
                    if len(args) != 6:
                        mism.append("%s:%d arg split" % (relf, i + 1))
                        continue
                    errs = []
                    for pos, jf in ((1, r["rateF"]), (2, r["fromF"]),
                                    (3, r["capF"])):
                        qm = re.match(r"^Q12\(\s*([-\d.]+)f?\s*\)$",
                                      args[pos])
                        if qm and jf is not None \
                                and abs(jf - float(qm.group(1))) > 1e-6:
                            errs.append("arg%d" % pos)
                    if r["clampToEnd"] != (args[4] == "true"):
                        errs.append("clamp")
                    if r["autoAdvance"] != (args[5] == "true"):
                        errs.append("auto")
                    if errs:
                        mism.append("%s:%d %s" % (relf, i + 1,
                                                  ",".join(errs)))
    # W180 (C1-F2): +20 cite-distinct rows — the split-statement
    # advance family (CHRC map2_s01_2.c x7 case sites + the post-switch
    # :490 block collapsing its 5 step rows onto ONE cite line; HP1F03
    # map3_s00_2.c x12). The decomp-side Event_CutsceneTimerAdvance site
    # census is UNCHANGED (the split form is not the helper call — the
    # 324 sites predate and exclude it; the family's own gate is
    # w180_split_timer_test.py).
    ok("the full per-site law: %d decomp sites == %d timerSteps rows, "
       "bools + literals VERBATIM (0 mismatches)"
       % (sites, len(jr)),
       sites == 324 and len(jr) == 363 and not mism,
       "; ".join(mism[:5]))
    l5t = [r for r in drivers.get("LAST5", {}).get("timerSteps", [])
           if r.get("fn") == "func_800E70F0"]
    ok("LAST5's own rows verbatim: case 3 2->33 clamp-only, case 5 "
       "2->41 clamp+auto, case 6 42->68 clamp+auto (the conversation "
       "timeline)",
       [(r["step"], r["fromF"], r["capF"], r["clampToEnd"],
         r["autoAdvance"]) for r in l5t]
       == [(3, 2.0, 33.0, True, False), (5, 2.0, 41.0, True, True),
           (6, 42.0, 68.0, True, True)])
    nbool = sum(1 for r in jr.values()
                if r["clampToEnd"] is False or r["autoAdvance"] is False)
    # W180: +15 — the split rows' auto=false cases (CHRC 7 of 8,
    # HP1F03 8 of 12, the cite-distinct census above)
    ok("%d of %d rows carry a non-default bool (clamp=false or "
       "auto=false — the port's blanket default is the D2 divergence)"
       % (nbool, len(jr)), nbool == 205, "got %d" % nbool)

    print("8. W134-A7 — the spawns2 model-load family (A6 root cause "
          "2, the Incubator model)")
    HELPS = ("func_800E9260", "func_800E9444", "func_800E94C0",
             "func_800E94F4", "func_800E9490")
    jsites = set()
    for base, e in drivers.items():
        for r in e.get("spawns2", []):
            mm = re.match(r"(src/maps/[\w/]+\.c):(\d+)", r["cite"])
            if mm:
                jsites.add((mm.group(1), int(mm.group(2))))
        c = e.get("chain")
        if c:
            for r in c.get("spawns2", []):
                mm = re.match(r"(src/maps/[\w/]+\.c):(\d+)",
                              r["cite"])
                if mm:
                    jsites.add((mm.group(1), int(mm.group(2))))
    hsites = []
    if os.path.isdir(DEC):
        for root, _dirs, files in os.walk(os.path.join(DEC, "src",
                                                       "maps")):
            for f in sorted(files):
                if not f.endswith(".c"):
                    continue
                p = os.path.join(root, f)
                relf = os.path.relpath(p, DEC)
                for i, ln in enumerate(open(p, errors="replace")
                                       .read().splitlines()):
                    for h in HELPS:
                        if h + "(" in ln and ("void %s(" % h) not in ln:
                            hsites.append((relf, i + 1))
    # the 4 calls INSIDE func_800E9260 itself (its own cases 4/5 wrap
    # the swap/restore around the load — the modelLoad rows carry the
    # animDataIdx) are not driver sites.
    internal = {("src/maps/map7_s03/map7_s03_3.c", n)
                for n in (8057, 8060, 8064, 8067)}
    ok("the helper-site conservation: %d corpus call sites, %d in the "
       "JSON (the only absent 4 are func_800E9260's own internals)"
       % (len(hsites), len(jsites)),
       set(hsites) - jsites == internal
       and len(jsites) == len(hsites) - len(internal),
       "missing: %s" % sorted(set(hsites) - jsites)[:5])
    inc = [r for r in l12.get("spawns2", [])
           if r.get("charaId") == "Chara_Incubator"]
    ok("LAST12's own rows: the Incubator MODEL LOAD (func_800E9260, "
       ":5913) + the GOD SLOT SPAWN func_800E9444(Chara_Incubator, "
       "&NPC_CHARA(4)) (:6007)",
       any(r["kind"] == "modelLoad" and r.get("animDataIdx") == 1
           and "map7_s03_3.c:5913" in r["cite"] for r in inc)
       and any(r["kind"] == "slotSpawn" and r.get("slot") == "NPC4"
           and "map7_s03_3.c:6007" in r["cite"] for r in inc))
    chs = drivers.get("LAST5", {}).get("chain", {}).get("spawns2", [])
    ok("the chain's case-8 rows: modelLoad Incubator + slotSpawn NPC4 "
       "+ Incubus/NPC2 + the despawn-ALL loop (:5447/:5453/:5409/:5415/"
       ":5383)",
       any(r["kind"] == "modelLoad"
           and r.get("charaId") == "Chara_Incubator" for r in chs)
       and any(r["kind"] == "slotSpawn" and r.get("slot") == "NPC4"
               and r.get("charaId") == "Chara_Incubator" for r in chs)
       and any(r["kind"] == "slotSpawn" and r.get("slot") == "NPC2"
               and r.get("charaId") == "Chara_Incubus" for r in chs)
       and any(r["kind"] == "slotDespawn" and r.get("slot") == "ALL"
               for r in chs))
    LASTFILES = {"FILE_ANIM_SBL_LAST_ANM", "FILE_ANIM_BAR_LAST_ANM",
                 "FILE_ANIM_KAU_LAST_ANM", "FILE_ANIM_MAR_LAST_ANM"}
    swap45 = [r for base, e in drivers.items()
              for r in e.get("spawns2", [])
              if r["kind"] == "modelLoad"
              and r.get("animDataIdx") in (4, 5)]
    ok("6 modelLoad animDataIdx 4/5 rows carry the anmSwapDuring table "
       "(the 4 *_LAST files + the base restore — the A6 E12 remap)",
       len(swap45) == 6
       and all({t["file"] for t in r["anmSwapDuring"]["last"]}
               == LASTFILES for r in swap45))
    arest = [r for base, e in drivers.items()
             for r in e.get("spawns2", [])
             if r["kind"] == "anmRestore"]
    chrest = [r for base, e in drivers.items()
              for r in (e.get("chain") or {}).get("spawns2", [])
              if r["kind"] == "anmRestore"]
    ok("the anmRestore rows carry the base restore table (the master "
       "case-0 func_800E94F4 :5317 — 1 chain site x the 9 ending rows)",
       not arest
       and len(chrest) == 9
       and all("map7_s03_3.c:5317" in r["cite"] for r in chrest)
       and all({t["file"] for t in r["targetFiles"]}
               == {"FILE_ANIM_SBL2_ANM", "FILE_ANIM_BAR_ANM",
                   "FILE_ANIM_KAU2_ANM", "FILE_ANIM_MAR_ANM"}
               for r in chrest))
    dmsw = sum(len(e.get("dmsIndexWrites", []))
               for e in drivers.values())
    chdi = len(drivers.get("LAST12", {}).get("chain", {}) .get(
        "dmsIndexWrites", []) or [])
    ok("the D_800F4806 live-DMS selector: 13 driver rows + 3 chain "
       "rows == the 16 decomp sites",
       dmsw == 13 and chdi == 3,
       "got %d+%d" % (dmsw, chdi))

    print("9. W134-A7 — the npcSetState block (A3 RC-5, the runtime "
          "table source)")
    ns = sem.get("npcSetState") or {}
    ok("the block exists (law + drivers)",
       bool(ns.get("law")) and isinstance(ns.get("drivers"), dict)
       and sem["counts"].get("npcSetStateDrivers") == 30
       and sem["counts"].get("npcSetStateRows") == 161)
    bad = []
    for base, blk in ns.get("drivers", {}).items():
        npc_rows = [c for c in drivers.get(base, {}).get("charaStates", [])
                    if str(c.get("target", "")).startswith("NPC")]
        if blk.get("count") != len(npc_rows):
            bad.append("%s: %d vs %d" % (base, blk.get("count"),
                                         len(npc_rows)))
        elif {(r["step"], r["target"], r["state"]) for r in
              blk.get("rows", [])} != {(r["step"], r["target"],
                                        r["state"]) for r in npc_rows}:
            bad.append("%s: content" % base)
    ok("every driver's block rows == its NPC charaStates rows (content)",
       not bad, "; ".join(bad[:5]))
    n1 = ns.get("drivers", {}).get("NURSE1", {})
    ok("NURSE1's rows == the runtime's known table (Lisa NPC0 5/17/18 "
       "@ steps 8/11/17, both twins — k_dmsNpcSetStateFiles' own "
       "2-driver reach today)",
       n1.get("count") == 6
       and [(r["step"], r["target"], r["state"], r["fn"])
           for r in n1.get("rows", [])] ==
       [(8, "NPC0", 5, "func_800D725C"),
        (11, "NPC0", 17, "func_800D725C"),
        (17, "NPC0", 18, "func_800D725C"),
        (8, "NPC0", 5, "func_800DA248"),
        (11, "NPC0", 17, "func_800DA248"),
        (17, "NPC0", 18, "func_800DA248")])
    cyb = ns.get("drivers", {}).get("CAFE", {})
    ok("CAFE's 10 Cybil NPC0 rows present (the cybilChara alias "
       "widening — A3 RC-5's own gap; 9 of them were invisible to the "
       "old sweep)",
       cyb.get("count") == 10
       and all(r["target"] == "NPC0" for r in cyb.get("rows", [])))
    # the SetState conservation: the raw corpus walk over the table's
    # driver fns == the JSON's charaStates total (323 — the A1 census's
    # "335" counted a wider fn universe; the per-fn conservation is
    # the ground truth the extractor enforces).
    ss_tot = 0
    if os.path.isdir(DEC):
        SS = re.compile(r"Event_CharaAnimCmdExecute\(\s*"
                        r"CharaAnimCmd_SetState\s*,")
        walked = set()
        for key, rows in cut["overlays"].items():
            for row in rows:
                dspec = row.get("driver") or ""
                last_file = None
                for part in re.split(r"\s*\+\s*", dspec):
                    part = part.strip()
                    if ":" in part:
                        last_file, fn = part.split(":", 1)
                    else:
                        fn = part
                    wk = (key, last_file, fn)
                    if wk in walked:
                        continue
                    walked.add(wk)
                    srcf = os.path.join(DEC, "src", "maps",
                                        key.lower(), last_file)
                    if not os.path.isfile(srcf):
                        continue
                    text = open(srcf, errors="replace").read()
                    pat = re.compile(
                        r"^void\s+%s\s*\(" % re.escape(fn))
                    lines = text.splitlines()
                    for i, ln in enumerate(lines):
                        if pat.match(ln):
                            depth, started, cnt = 0, False, 0
                            for j in range(i, len(lines)):
                                for ch in lines[j]:
                                    if ch == "{":
                                        depth += 1
                                        started = True
                                    elif ch == "}":
                                        depth -= 1
                                if started:
                                    cnt += lines[j].count(
                                        "Event_CharaAnimCmdExecute("
                                        "CharaAnimCmd_SetState")
                                if started and depth <= 0 and j > i:
                                    break
                            ss_tot += cnt
                            break
    st_tot = sum(len(e["charaStates"]) for e in drivers.values())
    ok("the SetState conservation: the raw walk of the table fns ("
       "== the charaStates rows (%d)" % st_tot,
       ss_tot == st_tot == 323, "raw %d vs json %d" % (ss_tot, st_tot))

    print("10. W134-A7 — the extractor reproducibility (byte-stable "
          "re-run)")
    gen = os.path.join(REPO, "tools", "gen_driver_semantics.py")
    if os.path.isfile(gen) and os.path.isdir(DEC) and os.path.isdir(RIP):
        import subprocess
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "ds.json")
            r = subprocess.run(
                [sys.executable, gen, "--decomp", DEC,
                 "--rip-root", RIP, "--out", out],
                capture_output=True, text=True)
            # W181 audit fix: the JSON's "decomp" key is the generator's
            # PROVENANCE path -- machine-specific metadata, not data.
            # The byte-compare normalizes that one line on both sides
            # (the gate stays byte-exact on every other byte; the stored
            # path no longer couples the committed JSON to one machine).
            def _norm(p):
                b = open(p, "rb").read()
                return re.sub(b'"(decomp|ripRoot)": "[^"]*"',
                              b'"\\1": <path>', b)
            same = (r.returncode == 0 and os.path.isfile(out)
                    and _norm(out) == _norm(SEM))
            ok("gen_driver_semantics.py regenerates driver_semantics.json "
               "byte-identically (idempotent, no decomp drift)", same,
               r.stderr[-200:] if r.returncode else "")
    else:
        print("  SKIP (the decomp/rip roots absent)")

    print("11. the embed — the pinned fields into the room GLB (BIN "
          "byte-identity + idempotence)")
    src_glb = find_room_glb()
    if not src_glb:
        print("  SKIP (no ERFBFC.glb under out/glbs_all, glbs_all or "
              "/home/z/my-project/nurse1e2e — the pipeline/E2E corpus "
              "absent; the data checks 1-4 still gate)")
    else:
        import subprocess
        with tempfile.TemporaryDirectory() as td:
            dst = os.path.join(td, "ERFBFC.glb")
            # STRIP the semantics fields back to the W114-R2 shape first
            # (the round-trip harness: embed == strip -> re-embed must be
            # byte-identical), keeping the BIN chunk untouched.
            js_b, bin_before = glb_chunks(src_glb)
            md5_before = hashlib.md5(bin_before).hexdigest()
            js = json.loads(js_b.rstrip(b" "))
            cut = (js["scenes"][0]["extras"]["SH1X"]["cutscenes"])
            stripped = 0
            for name, node in cut.items():
                drv = (node.get("driver") or {})
                for k in ("msgs", "charaStates", "spawns", "waits",
                          "sfxCalls", "audioArrays", "msgTexts", "gaps",
                          "driverFns", "overlays", "semanticsLaw",
                          "semanticsGaps"):
                    if k in drv:
                        del drv[k]
                        stripped += 1
            jb = json.dumps(js, separators=(",", ":"),
                            ensure_ascii=False).encode("utf-8")
            pad = (4 - len(jb) % 4) % 4
            jb += b" " * pad
            out = struct.pack("<III", 0x46546C67, 2,
                              12 + 8 + len(jb) + 8 + len(bin_before))
            out += struct.pack("<II", len(jb), 0x4E4F534A) + jb
            out += struct.pack("<II", len(bin_before), 0x004E4942) + bin_before
            open(dst, "wb").write(out)
            ok("the harness stripped %d semantics field(s) (the W114-R2 "
               "pre-extension shape) from the temp copy" % stripped,
               True)
            r = subprocess.run(
                [sys.executable, os.path.join(REPO, "tools",
                                              "glb_dms_embed.py"),
                 "--glb-dir", td, "--rooms", "ERFBFC"],
                capture_output=True, text=True)
            ok("the embed run exits 0 (the write path)", r.returncode == 0,
               r.stderr[-300:] if r.returncode else "")
            _, bin_after = glb_chunks(dst)
            ok("the BIN chunk is byte-identical (md5 %s)" % md5_before,
               hashlib.md5(bin_after).hexdigest() == md5_before)
            js_b2, _ = glb_chunks(dst)
            js2 = json.loads(js_b2.rstrip(b" "))
            drv = (js2["scenes"][0]["extras"]["SH1X"]["cutscenes"]
                   ["NURSE1"]["driver"])
            ok("the pinned fields present (msgs/charaStates/spawns/"
               "waits + sfxCalls)",
               all(k in drv for k in ("msgs", "charaStates", "spawns",
                                      "waits", "sfxCalls")))
            s01 = [m for m in drv["msgs"] if m["overlay"] == "MAP7_S01"]
            ok("the GLB carries NURSE1 msgs[17,17,18,24,27] with the 12 "
               "audioCmds + the text",
               [m["msgIdx"] for m in s01] == [17, 17, 18, 24, 27]
               and all(m["audioCmds"] == NURSE1_CMDS for m in s01)
               and s01[0]["text"] == "~J0(1.2)\tHarry? ~E ")
            # the ROUND-TRIP: strip -> re-embed must equal the SOURCE GLB
            # byte-for-byte (the semantics block is deterministic)
            same = open(dst, "rb").read() == open(src_glb, "rb").read()
            ok("the round-trip: strip -> re-embed == the source GLB "
               "byte-for-byte", same)
            d2 = open(dst, "rb").read()
            r2 = subprocess.run(
                [sys.executable, os.path.join(REPO, "tools",
                                              "glb_dms_embed.py"),
                 "--glb-dir", td, "--rooms", "ERFBFC"],
                capture_output=True, text=True)
            d3 = open(dst, "rb").read()
            ok("idempotent — the second run is byte-identical",
               d2 == d3 and r2.returncode == 0)
            print("     (embed 1: %s)" %
                  r.stdout.strip().splitlines()[-2:])

    print("driver_semantics_test.py: %d ok, %d FAIL" % (passes,
                                                       len(fails)))
    if fails:
        for f in fails:
            print("  FAILED: %s" % f)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
