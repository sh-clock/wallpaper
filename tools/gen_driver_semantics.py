#!/usr/bin/env python3
"""gen_driver_semantics.py — W122-A3: the decomp sweep + overlay-BIN read
behind the driver-semantics DATA (the pinned schema's msgs[]/charaStates[]
/spawns[]/waits[] for the 44 DMS cutscene drivers).

THE LAW this tool ports (every row carries a cite):

 1. THE DRIVER CORPUS is tools/room_cutscene_table.json — the 51 rows /
    44 distinct DMS files, one 'driver' ("file:func") per row (+ the
    LAST5 two-function finale driver).  Each driver is the SysWork state
    machine `switch (g_SysWork.sysStateSteps[0])` (the finale's
    D_800F4805 dispatch CALLS the driver fns — map7_s03_3.c:5268/5535/
    5566/5596 — but the driver fns themselves switch on
    sysStateSteps[0], so the sweep walks those directly).

 2. THE MESSAGE-AUDIO LAW is Event_DisplayMapMsgWithAudio
    (src/bodyprog/events/events_util.c:564-580):
        Gfx_MapMsg_Draw(mapMsgIdx)  -> blocks the step;
        SelectEntry0               -> SysWork_StateStepIncrement(0);
        Finish                     -> SD_Call(audioCmds[*audioIdx]); *audioIdx += 1;
    i.e. every FINISHED message page fires the NEXT audioCmds[] XA voice-
    line (the audioIdx variable is reset in the driver's case 0 —
    e.g. map7_s01_2.c:233 D_800E2C64 = 0).  The audioCmds arrays are
    overlay .data: symbol VA in configs/USA/maps/sym.<overlay>.txt, bytes
    at (VA - 0x800C9578) in sh1_assets/VIN/MAP*.BIN (the W120-proven
    overlay load-base law; the whole overlay — .rodata included — sits
    at that base, so the same offset law reads the MAP_MESSAGES string
    pointers AND the strings themselves).

 3. ARRAY LENGTHS: the naive 'first implausible u16' termination is NOT
    enough — two audio arrays can sit adjacent (PROVEN, NURSE1: the
    D_800E14E8 array is 12 entries / 24 bytes and ENDS exactly where the
    next array D_800E1500 begins at +0x18; a naive plausible-scan over-
    reads into it).  The length law this tool applies, by PRECEDENCE:
      a. an in-source u16[] literal (the map2_s01_2.c:171 law) wins;
      b. else the USA sym's own size when the sym file carries one
         (type:u16 size:0xN — the regions differ: map4_s01's main array
         is 0xA8/84 entries in USA vs 0x52/41 in the JAP builds);
      c. else the JAP0/JAP1/JAP2 sym gap to the next D_*/g_* symbol —
         the decomp's auto-names D_XXXXXXXX are the USA VAs and the JAP
         builds lay the SAME symbol run out (PROVEN map7_s01:
         D_800E14E8 -> D_800E1500 = 0x18, D_800E1504 VECTOR3,
         D_800E1510[26], D_800E1544[5] — the exact map7_s01.h
         declaration order; PROVEN map0_s01: g_Cutscene_MapMsgAudioCmds
         -> D_800DE124 = +0x58 = 44 entries);
      d. else (weakest — under-reads trailing 0/padding entries) the
         first u16 outside the gSDXATable raw range [4096, 4822]
         (sd_dat.c:83 gSDXATable[727]; Sfx_XaAudioNNN = 4096 + NNN,
         sfx_ids.h — e.g. Sfx_XaAudio568 = 4664).

 4. THE MESSAGE TEXTS are the per-overlay MAP_MESSAGES pointer tables
    (the map_msg.c draw path: g_MapOverlayHdr.mapMessages[mapMsgIdx] —
    src/bodyprog/text/map_msg.c Gfx_MapMsg_StringDraw) — the symbol VA is
    in the overlay's sym file; the NEEDED strings (the indices the
    drivers reference) are read verbatim from the BIN (raw ~J0(2.5)/~N/~E
    escape language, bytes kept verbatim, latin-1 -> JSON-escaped).

 5. MAP_MSG(idx) is the IDENTITY for USA (include/maps/<map>/mapN_sMM.h:
    `#if VERSION_REGION_IS(NTSC) #define MAP_MSG(idx) (idx)`), so the
    driver literals are the USA table indices as-is.

Direct SD_Call sites (Sfx_XaAudioNNN or raw ids) are emitted as the
dedicated sfxCalls[] rows (NOT msgs[] rows — msgs[] stays strictly the
Event_DisplayMapMsgWithAudio sites; the choice is documented here, in
the output JSON's source note and in tools/glb_dms_embed.py's law text):
    {"step", "sfxId", "sfxEnum", "cite", "fn", "overlay"}.

step semantics: the driver case number of the site; -1 = the switch's
default clause (documented); -2 = before the switch (the init/queue
block).  waits[] 'seconds' is the RAW Q12 int of the source literal
(Q12(0.8f) -> 3277; 'secondsF' is the float convenience twin).

Output: tools/driver_semantics.json (consumed by tools/glb_dms_embed.py).

Usage:
  python3 tools/gen_driver_semantics.py \
      [--decomp /path/to/silent-hill-decomp] [--rip-root /path/to/sh1_assets]
  defaults: --decomp ../silent-hill-decomp (or $SH1_DECOMP),
            --rip-root /home/z/my-project/sh1_assets
"""
import argparse
import json
import logging
import os
import re
import struct
import sys

log = logging.getLogger("gen_driver_semantics")

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CUT_TABLE = os.path.join(ROOT, "tools", "room_cutscene_table.json")
OUT = os.path.join(ROOT, "tools", "driver_semantics.json")

OVERLAY_BASE = 0x800C9578     # the W120-proven overlay load base
XA_LO, XA_HI = 4096, 4822      # gSDXATable[727] raw id range (sd_dat.c:83)

# W179 (AQRM fire audit): the fire config family per overlay -- the port's
# sh1_fire.c carries the three verbatim s_MapOverlayHdr_5C tables
# (kFireCfgMap1S05 / kFireCfgMap3S05 / kFireCfgMap4S01); the row's cfg
# names the table the runtime must apply (the engine's driver writes ITS
# OWN room's sharedData_800D8568_1_s05 block, map4_s01_2.c:828-843).
FIRE_CFG_BY_OVERLAY = {
    "MAP1_S05": "Map1S05",
    "MAP3_S05": "Map3S05",
    "MAP4_S01": "Map4S01",
}

# W199 (the UFO spawn audit): the decomp headers' extern array sizes --
# the loop-form spawn sites carry ARRAY_SIZE(SYM) (UFO4's 5-ring,
# map6_s01_2.c:775) and the size lives only in the header declaration
# (extern VECTOR3 D_800D4174[5]; -- map6_s01.h:42). One lazy scan of
# include/maps/*/*.h builds the map; D_800D3B78[] is declared UNSIZED
# (map6_s02.h:60) so UFO5's loops carry the literal 15 in code instead.
_ARRAY_SIZES = {}
_ARRAY_SIZES_ROOT = None
def array_sizes(decomp_root=None):
    """the extern array sizes of the decomp headers, cached per root."""
    global _ARRAY_SIZES_ROOT
    if decomp_root is None:
        return _ARRAY_SIZES
    if _ARRAY_SIZES_ROOT == decomp_root and _ARRAY_SIZES:
        return _ARRAY_SIZES
    _ARRAY_SIZES.clear()
    _ARRAY_SIZES_ROOT = decomp_root
    inc = os.path.join(decomp_root, "include", "maps")
    if os.path.isdir(inc):
        for dirpath, _dirs, files in os.walk(inc):
            for hf in files:
                if not hf.endswith(".h"):
                    continue
                try:
                    txt = open(os.path.join(dirpath, hf),
                               encoding="utf-8", errors="replace").read()
                except OSError:
                    continue
                for m in re.finditer(
                        r"extern\s+\w+\s+(\w+)\s*\[\s*(\d+)\s*\]\s*;",
                        txt):
                    _ARRAY_SIZES.setdefault(m.group(1), int(m.group(2)))
    return _ARRAY_SIZES

CALL_PATTERNS = {
    # W171 (lens-flare audit): the case bodies' LENS-FLARE INHIBIT pair --
    # LensFlare_LensFlareDisable() / LensFlare_LensFlareEnable()
    # (lens_flare.c:36-44: g_LensFlareWork.flare_inhibit_f = true/false).
    # The flag is the flare exec's first gate after the call gate
    # (lens_flare.c:50-52: `if (!g_LensFlareWork.flare_inhibit_f)`) and it
    # also gates the water shimmer's zone walk, so a case-0 Disable holds
    # BOTH off until a later row clears it. 36 sites over 18 corpus driver
    # fns, 0 guarded; both calls take no argument.
    "lensFlare": re.compile(
        r"\bLensFlare_LensFlare(Disable|Enable)\s*\(\s*\)\s*;"),
    # W172 (world-env audit): the case bodies' INSTANT env-preset switch --
    # WorldEnv_PresetsSet(idx0, idx1) (world/effects.c:301-305: the body is
    # WorldEnv_TransitionStart(idx0, idx1, PrimitiveType_None, NULL, 0, 0)
    # + WorldEnv_Update(), i.e. an IMMEDIATE swap of the whole world-env
    # state -- fog on/off + distance, fog colour, world light intensity,
    # tints, brightness and the lens-flare/brightness enable flags, all from
    # MAP_EFFECTS_INFOS[idx]). 9 sites over 7 corpus driver fns, 0 guarded,
    # every argument a literal index. The SIBLING form
    # WorldEnv_TransitionStart(a, b, PrimitiveType_S32, &var, 0, Q12(100.0f))
    # is a RAMPED transition driven by a script variable the same driver
    # advances every tick -- a separate family (its rows are recorded, not
    # fired: no progress carrier exists yet).
    "worldEnvPair": re.compile(
        r"\bWorldEnv_PresetsSet\s*\(\s*(-?\d+)\s*,\s*(-?\d+)\s*\)\s*;"),
    # W179 (the chara-transparency audit): the case bodies'
    # WorldGfx_CharaModelTransparentSet(charaId, isTransparent) — the
    # WHOLE-MODEL semi-transparency toggle (draw.c:1034-1070:
    # Lm_TransparentPrimSet flips EVERY prim's isTransparent bit,
    # materials.c:18-37, + the all-256-entry CLUT STP rewrite
    # `data[i] |= 1 << 15` at draw.c:1054-1065 — every non-0x0000 texel
    # becomes the blend class). The ABR is NOT in the call: it rides the
    # CHARA_FILE_INFOS materialBlendMode % 4 applied at model load
    # (draw.c:1238) — the converter's per-material sh1xBlendMode extra.
    # Census: 8 unguarded sites in the map7_s03_3 ending driver fns
    # (LAST3 cases 26/48, LAST4 cases 5/9/11/19, ENDAB case 17, ENDBA
    # case 1) + 1 in the NON-DMS pier event func_800CF0B8 (map6_s02_2.c:
    # 267 case 10, Alessa — recorded in the decomp only, outside the
    # 44-driver corpus) + the 2 MAP7_S02 chara-Init sites (dahlia.c:459 /
    # kaufmann.c:439, #ifdef MAP7_S02 — chara-init class, spawn-time in
    # the port, never a driver row).
    "charaTransparent": re.compile(
        r"\bWorldGfx_CharaModelTransparentSet\s*\(\s*(Chara_\w+)\s*,\s*"
        r"(true|false)\s*\)\s*;"),
    # W179: WorldGfx_CharaModelMaterialSet(charaId, blendMode) — the
    # game's ONLY call site is LAST4 case 19 (map7_s03_3.c:6762,
    # BloodyIncubator, blendMode 0 = BlendMode_Average B/2+F/2), fired
    # immediately after the case's own TransparentSet(true) at :6761.
    # The call repacks the tpage ABR bits (draw.c:1072-1079 ->
    # Lm_MaterialFileIdxApply -> Material_FsImageApply's
    # `(blendMode & 0x3) << 5`, materials.c:153-157) for every prim of
    # the material (Lm_MaterialFlagsApply, materials.c:229-311).
    "charaMaterialSet": re.compile(
        r"\bWorldGfx_CharaModelMaterialSet\s*\(\s*(Chara_\w+)\s*,\s*"
        r"(\d+)\s*\)\s*;"),
    # W179 (AQRM fire audit): THE CUTSCENE FIRE LIT/KILL -- the fire
    # family's own s_MapOverlayHdr_5C config (sharedData_800D8568_1_s05)
    # written field-by-field inside the case body, then the emitter start
    # sharedFunc_800CAAD0_1_s05() (fire.c:26-76: the field_1A/18 fold, the
    # field_16 rise-in span, field_10 = Q12(1.0) when field_1 != 0 -- all
    # free slots -> dormant 12; mode 0 spawns field_C of them -- and
    # D_800C4414 |= 1 << 0 at :75, the family's ACTIVE flag; the MAP4_S01
    # room NEVER sets that bit itself, so the room has NO fire outside the
    # cutscene lit). The kill is the BACKWARD all-slot clear loop
    #     for (i = ARRAY_SIZE(g_Particle_Buffer) - 1; i >= 0; i--)
    #         g_Particle_Buffer[i].field_A = 0;
    # (map4_s01_2.c:936-939 case 9 + :1062-1065 the default clause) -- the
    # FILTERED FORWARD clears of the other particle families (== 8||11
    # map3_s05.c:591-597, == 13||14 map6_s04_2.c:4058-4064,
    # == 1 map5_s02_2.c:789-795, == 27||28 common/particles/water.c:98-104)
    # are NOT this loop. The engine's AQRM law: case 0 writes the WHOLE
    # config (field_1 = 3, the burn-down + respawn machine,
    # env_effects.c:460-473) and starts the emitter; case 9 AND the
    # default clause clear every particle slot (the Sfx 1540 stop and the
    # WorldEnv_PresetsSet(7,4) ride their own sfxCalls/worldEnvPair
    # rows). field_C (the spawn count, 250) stays in the module's own
    # verbatim config table -- the row carries the config IDENTITY + the
    # mode so the runtime can assert the family binding.
    "fireCfgMode": re.compile(
        r"sharedData_800D8568_1_s05\.field_1\s*=\s*(\d+)\s*;"),
    "fireStart": re.compile(
        r"\bsharedFunc_800CAAD0_1_s05\s*\(\s*\)\s*;"),
    "fireKillHead": re.compile(
        r"for\s*\(\s*i\s*=\s*ARRAY_SIZE\(g_Particle_Buffer\)\s*-\s*1\s*;"
        r"\s*i\s*>=\s*0\s*;\s*i--\s*\)"),
    # W197 (vfxwire audit): THE CUTSCENE SMOKE STAGES -- func_800E7944
    # (map6_s04_2.c:3981-4066, the parasite-smoke stage fn; the name is
    # unique to map6_s04_2.c, the pattern is its own guard). arg0:
    #   0 = the START -- the verbatim s_MapOverlayHdr_7C block
    #       (:4034-4042: field_0 = 1 SQUARE spawn, field_2 = 0, field_4
    #       = 0x1C (28 puffs), field_A = 0x266, field_1 = 0x1C, field_C
    #       = -0x199, field_E = 0x51, field_1C = 0x8000 pre-delay,
    #       field_12 = -0x80 OT bias) then sharedFunc_800CB7F4_1_s01()
    #       (:4044 -- the 28-slot seeded start, smoke.c:19-44) and
    #       D_800EBB7C = 0 (the emitter follows npcBoneCoordBuffer[1] +
    #       SVECTOR(0, 0xFFD7, -21) Q8 = the MSB/Cybil back,
    #       :3998-4007);
    #   1 = the SHRINK + the follow switch (field_A = 0x11E, field_1 =
    #       0x10, field_12 = 0, D_800EBB7C = 1 -> npcBoneCoordBuffer
    #       [0x1F] + SVECTOR(0, 0xFFF2, 20) Q8 = the ICU/parasite,
    #       :4047-4053);
    #   2 = the PER-TICK RE-ANCHOR (the case-7/9 timer-advance bodies
    #       re-run EVERY tick the step holds: the bone probe + the
    #       live-puff vy_8 -= (old field_8 - new y) >> 1 half-follow +
    #       the field_8/6 bookkeeping, :3996-4028);
    #   3 = the KILL (D_800C4414 &= ~(1 << 1) + every 13/14 slot freed,
    #       :4054-4064).
    # The corpus sites: AMUSE1 cases 6/7/8/9/10 + the default clause
    # (map6_s04_2.c:2515/:2521/:2528/:2534/:2543/:2657). The MAP1_S01
    # chemical-pour smoke (map1_s01.c:237-272) is the map-EVENT fn
    # func_800D7308 (no DMS container -- the LOCKER.DMS driver
    # func_800D87C0 has no smoke call), never a row.
    "smokeStage": re.compile(r"\bfunc_800E7944\s*\(\s*(\d+)\s*\)\s*;"),
    # W207 (ENDSNOW): THE CUTSCENE WEATHER WIRES -- the END-family
    # drivers' Particle_EnvironmentSet / WeatherParticle_SystemUpdate
    # pair. THE CALL-SITE LAW (why the pair exists at all): the in-game
    # per-tick weather update GameState_InGame_Update runs
    # g_MapOverlayHdr.weatherParticleSystemUpdate(0, mapIdx, 1) every
    # tick for EVERY map EXCEPT MapIdx_MAP7_S03 (game_sys_states.c:
    # 166-169) -- on the endings map the weather system is DORMANT (the
    # boot's case-0/NO_VALUE arm seeds the bank but never updates or
    # draws it; WeatherParticle_Update IS the draw, particle.c:625/
    # :1406) until the END drivers' OWN calls take over. THE SITES (the
    # whole corpus census, re-derived @ae9ba34f3):
    #   ENDAA/ENDAB fn func_800E787C -- the PRE-SWITCH pair, BEFORE the
    #     switch (map7_s03_3.c:7258-7266):
    #       if (steps[0] == 31) Particle_EnvironmentSet(2, 127);
    #       if (steps[0] >= 31) WeatherParticle_SystemUpdate(0, mapIdx,
    #                                    steps[0] != 31);
    #     step 31 holds ONE tick (the case-31 body increments the same
    #     tick, :7560), so the == arm is a step-entry one-shot and the
    #     >= arm is the per-tick window from 31 with arg3 = (step != 31)
    #     -- arg3 0 at the entry tick (the case-0 re-init arm, particle.c
    #     :186-423: E0CB8/E0CB6/E0CB4 = E0CB0, DD598 = 0, PrevPosition =
    #     0, the lock re-armed, WeatherParticle_SnowInit re-runs -- NO
    #     Update/draw that tick), arg3 1 every later tick (the default
    #     case :425-635: the transition driver + WeatherParticle_Update
    #     + the beyond-banks zero -- the DRAW). The ENDAA driverSteps
    #     [[0,16],[20,22],[31,99]] own step 31; ENDAB's [[17,19],[23,30]]
    #     never reach it (the per-DMS dsteps filter drops the rows).
    #   ENDBA/ENDBB fn func_800E86BC -- the same pair at step 8
    #     (map7_s03_3.c:7665-7673); ENDBA's [[0,3],[8,99]] own it.
    #   RSU fn func_800EB11C (map6_s00, the resort stairs -- the per-tick
    #     is NOT disabled there, the rows are the recipe switches):
    #     case 0 (:184-186) the FULL runtime switch EnvironmentSet(2,127)
    #     + SystemUpdate(0, mapIdx, 0) + sharedFunc_800D0B18_0_s00(6) (the
    #     snow->rain sine cross-fade -- the ONLY corpus D0B18 site);
    #     case 10 (:236-237) EnvironmentSet(6,127) + SystemUpdate(0) (the
    #     INSTANT rain -- the re-init syncs E0CB6=E0CB4=E0CB0, aborting
    #     any in-flight cross-fade); default (:303-304) the same instant
    #     rain pair at the END.
    #   OPEN's follow-on MapEvent_CutsceneCherylSpotted (map0_s00_2.c:501,
    #     case 1 of ITS OWN switch, :478-505) calls SystemUpdate(0, mapIdx,
    #     0) alone -- but that fn is g_MapEventFuncs[6] (map_events.c:71),
    #     plays NO DMS (no Dms_* call in :409-571), and is NOT the OPEN
    #     corpus driver (MapEvent_CutsceneOpening :72-234 is) -- CLASS (b),
    #     never a row (the W207 re-derivation: the brief's pointer named it
    #     under OPEN; the fn-boundary check reassigns it).
    # The NON-CORPUS sites (never rows): map1_s02.c:288-289/:1436-1437
    # (the g_MapEventFuncs[5]/[21] map-event fns) and map0_s00_2.c:1541
    # (func_800DCC54's flag-gated D0B18 -- the cafe-street snow->rain
    # event); the boot/load sites game_boot.c:268-269/:291 and
    # load_screen.c:36 (the port's snow_init/boot recipes already model
    # them); every header.c's .weatherParticleSystemUpdate/
    # .particleEnviromentSet fn-pointer row (the wiring itself).
    "weatherEnvSet": re.compile(
        r"\bParticle_EnvironmentSet\s*\(\s*(\d+)\s*,\s*(\d+)\s*\)\s*;"),
    "weatherSysUpdate": re.compile(
        r"\bWeatherParticle_SystemUpdate\s*\(\s*0\s*,\s*"
        r"g_SavegamePtr->mapIdx\s*,\s*([^;)]+?)\s*\)"),
    "weatherTarget": re.compile(
        r"\bsharedFunc_800D0B18_0_s00\s*\(\s*(\d+)\s*\)\s*;"),
    # W181 (S6, the blood audit): THE CUTSCENE BLOOD FAMILY -- the CS-P
    # audit's B.1 sites 4/6/7/8. The splash (func_8005F6B0,
    # env_effects.c:782-1089) appears in the corpus in TWO forms: the
    # DIRECT case-body call (LAST3 case 49 -- the birth spurts,
    # map7_s03_3.c:6470: func_8005F6B0(g_SysWork.npcs, &pos, 8, 1) under
    # the sysStateStepData[0] > Q12(0.3f) re-fire gate, the pos built from
    # NPC_CHARA(0).position + Q12(0.2f/-0.9f/0.2f), :6463-6465) and the
    # HELPER call (AMUSE1 case 2 -- the red-liquid throw: the case body
    # calls func_800E73B4(g_Cutscene_Timer) every tick, map6_s04_2.c:2493;
    # the helper re-fires func_8005F6B0(&NPC_CHARA(0), &sp48, 9, 15) while
    # the timer is inside (Q12(6.0f), Q12(8.0f)), the pos = Harry's
    # right-hand bone + SVECTOR(10, -17, 30) Q8, map6_s04_2.c:3878-3905).
    # The pool (func_800625F4, env_effects.c:1861-1882) is always a
    # direct case-body call with an inline Q12_VECTOR3 (HP1F03 case 0 x3,
    # map3_s00_2.c:163-165; POOL1 case 21 + the D_800D94F4==1-guarded
    # case-45 SKIP-TAIL twin -- see the handler's own law note). The clear
    # family: func_8005E70C (the FULL clear, env_effects.c:311-344 --
    # LAST3 case 50, map7_s03_3.c:6487) and the POOL1 case-46 FILTERED
    # forward clear (the type-1-only loop, map5_s02_2.c:789-793 -- NOT
    # the fire family's BACKWARD all-slot form, a different law carried
    # by its own row kind).
    "bloodSplashDirect": re.compile(
        r"\bfunc_8005F6B0\s*\(\s*([^,]+?)\s*,\s*&?(\w+)\s*,"
        r"\s*(\d+)\s*,\s*(\d+)\s*\)"),
    "bloodSplashHelper": re.compile(
        r"\bfunc_800E73B4\s*\(\s*g_Cutscene_Timer\s*\)\s*;"),
    "bloodPool": re.compile(
        r"\bfunc_800625F4\s*\(\s*&Q12_VECTOR3\(\s*(-?[\d.]+)f\s*,"
        r"\s*(-?[\d.]+)f\s*,\s*(-?[\d.]+)f\s*\)\s*,\s*(\w+)\s*,"
        r"\s*(\d+)\s*,\s*(\d+)\s*\)"),
    "bloodClear": re.compile(r"\bfunc_8005E70C\s*\(\s*\)\s*;"),
    "bloodClearFilteredHead": re.compile(
        r"for\s*\(\s*i\s*=\s*0\s*;\s*i\s*<\s*ARRAY_SIZE\("
        r"g_Particle_Buffer\)\s*;\s*i\+\+\s*\)"),
    # W181: the LAST3 case-49 re-fire gate (the engine's own accumulator
    # law, map7_s03_3.c:6459-6468: += dt, fire at > Q12(0.3f), then
    # -= Q12(0.2f) and -= Rng(0, Q12(0.1f)-1))
    "bloodRepeatGate": re.compile(
        r"g_SysWork\.sysStateStepData\[0\]\s*>\s*Q12\((0?\.\d+)f\)"),
    # W181: the LAST3 pos build (map7_s03_3.c:6463-6465)
    "bloodPosBuild": re.compile(
        r"pos\.(vx|vy|vz)\s*=\s*NPC_CHARA\(0\)\.position\."
        r"(?:vx|vy|vz)\s*\+\s*Q12\((-?[\d.]+)f\)"),
    # W199 (the UFO cutscene spawn audit): the five Channeling-Stone
    # drivers' per-frame saucer spawn -- Particle_UfoSpawn(pos, arg1,
    # arg2, arg3) (ufo.c:13-29; the draw is ONE-SHOT, ufo.c:65, so the
    # drivers re-spawn EVERY game frame the step holds). The call
    # forms in the corpus: the single-saucer site (&D_800E200C /
    # &D_800D7D88 / &D_800F0180 -- steps 6/7/8/9 of UFO1/2/3,
    # map1_s03.c:1523/1528/1534/1539, map4_s05.c:411/416/421/426,
    # map5_s01.c:880/885/890/1015) and the LOOP forms -- UFO4's 5-ring
    # (for (i = 0; i < ARRAY_SIZE(D_800D4174); i++), the steps 6/7/8/9
    # sites map6_s01_2.c:775-779/784-788/793-797/821-825, arg3 the
    # i == 0 close-up beam at step 8 :795) and UFO5's 15-saucer loops
    # (steps 6/8/9 :471-474/:487-490/:495-499 + the POST-SWITCH tail
    # block :578-592, held under `steps[0] == 10 || == 12 || == 13`
    # :572-574 with the per-saucer skip gate `EventFlag_469 ||
    # D_800D3C8C < D_800D3C2C[i]` :580 -- 20 sites over 5 driver fns,
    # all unguarded-in-case except the tail). arg1 = the sprite size
    # (Q12), arg2 = the 3D scatter half-range (Q12), arg3 bit 0 = the
    # full-screen beam overlay.
    "ufoSpawn": re.compile(
        r"\bParticle_UfoSpawn\s*\(\s*&?(\w+)(?:\[\s*\w+\s*\])?"
        r"\s*,\s*Q12\((\d+\.\d+)f\)\s*,\s*Q12\((\d+\.\d+)f\)"
        r"\s*,\s*([^;)]+?)\s*\)"),
    # W199: the loop heads enclosing the spawn calls (UFO4's
    # ARRAY_SIZE(D_800D4174) ring + UFO5's literal-15 formations) --
    # the emitter count rides the row.
    "ufoLoopHead": re.compile(
        r"for\s*\(\s*\w+\s*=\s*0\s*;\s*\w+\s*<\s*"
        r"(?:ARRAY_SIZE\(\s*(\w+)\s*\)|(\d+))\s*;\s*\w+\++\s*\)"),
    "msg": re.compile(
        r"Event_DisplayMapMsgWithAudio\(\s*([^,]+?),\s*&(\w+)\s*,\s*"
        r"&?(\w+)\s*\)"),
    "msgPlain": re.compile(
        r"\bEvent_DisplayMapMsg\(\s*(\w+)\s*,\s*([^,]+?)\s*,"),
    "setstate": re.compile(
        r"Event_CharaAnimCmdExecute\(\s*CharaAnimCmd_SetState\s*,\s*"
        r"&?([^,()]+?|PLAYER_CHARA\(\)|NPC_CHARA\(\s*\d+\s*\)|"
        r"g_SysWork\.npcs(?:\[\s*\d*\s*\])?)\s*,\s*(-?\w+)\s*,"),
    # W134-A7: the widened target accepts the fn-local macro aliases
    # (#define cybilChara NPC_CHARA(0) — map0_s01_events.c:151, and
    # the s_SubCharacter* locals: `player = &PLAYER_CHARA();`
    # map6_s04_2.c:2348) — resolved by collect_chara_aliases below; the
    # 26 dropped rows (CAFE's 9 Cybil NPC0 states, CHRC's 5 Dahlia,
    # AQSH1's 5 + AQRM-p2's 3 Cybil, HSPTL6's 4 Lisa) were A3-RC5's
    # own gap.
    "spawn": re.compile(r"Chara_Spawn\(([^;]*?)\)\s*;"),
    "load": re.compile(r"Chara_Load\(([^;]*?)\)\s*;"),
    "fsimg": re.compile(r"Chara_FsImageCalc\(([^;]*?)\)\s*;"),
    "wait": re.compile(
        r"Event_WaitTimer\(\s*([^,]+?),\s*(\w+)\s*\)"),
    # W181: THE HEX-LITERAL FORM — the CS-S audit's B2 finding: the id
    # alternation `[A-Za-z_]\w*|\d+` matched `0` of `0x13` then failed
    # on `x13` before `\s*\)`, so every hex-spelled SD_Call site was
    # DROPPED: HP1F03's default-clause XA stop `SD_Call(0x13)` (= 19,
    # map3_s00_2.c:444, the sfxId-19 family's 31st row) and HIDDEN1's
    # pre-switch skip-gate `SD_Call(0x13)` (map7_s02_2.c:1804 — beside
    # its skipGates row's xaStop side). The fix adds the C hex literal
    # `0[xX][0-9A-Fa-f]+` (the same form SKIP_SD_RE below already
    # accepts for the skip gates) + the optional C-int suffix `[uU]?`
    # OUTSIDE the group (the corpus's one suffixed form, out-of-corpus
    # func_800E1398's `SD_Call(0x679U)` = Sfx_Unk1657,
    # map7_s02_2.c:2973) so int(tok, 0) still resolves the id.
    "sd": re.compile(
        r"\bSD_Call\(\s*([A-Za-z_]\w*|0[xX][0-9A-Fa-f]+|\d+)\s*[uU]?\s*\)"),
    # W157: THE DRIVER SFX PLAY/STOP ROWS the SD_Call pattern never
    # matched — Sd_SfxStop(id) (sound/sd_call.c:658-660 -> Sd_SfxStopStep
    # :663-678) and the NULL-position Mono|NoDistAtten form of
    # Sfx_WithFlagsPlay(id, NULL, vol, flags) (sound/sfx.c:151-202:
    # Mono -> balance Q7(0); NoDistAtten -> adjVol = vol; the full-vol
    # Q8_CLAMPED(1.0f)/0xFF/CHARA_FORCE_FREE_ALL (= 0xFF, chara.h:18)
    # sites collapse to Sd_SfxPlay(id, 0, ~255u8 = 0)). The positional
    # WithFlagsPlay sites (51 in the driver fns at the W157 census) stay
    # uncaptured — they need a position source the rows do not carry.
    "sfxStop": re.compile(r"\bSd_SfxStop\(\s*([A-Za-z_]\w*|\d+)\s*\)"),
    "sfxFlagsMono": re.compile(
        r"\bSfx_WithFlagsPlay\(\s*([A-Za-z_]\w*|\d+)\s*,\s*NULL\s*,\s*"
        r"(?:Q8_CLAMPED\(1\.0f\)|0xFF|CHARA_FORCE_FREE_ALL)\s*,\s*"
        r"SfxFlag_Mono\s*\|\s*SfxFlag_NoDistAtten\s*\)"),
    # W122-A4: the timer/step/fade/crossfade gates the PLAYER walk needs —
    # every Event_CutsceneTimerAdvance call with its OWN verbatim bools
    # (events_util.h:31-43: clampToEnd, autoAdvance), the immediate
    # SysWork_StateStepIncrement(0) fall-through markers, the
    # Event_ScreenFadeCmd gates (events_util.c:215-291 — the Wait
    # branch advances the MAIN step when incSubStep=FALSE,
    # Event_SysStateStepIncrement :55-64) and the Bgm_CrossfadeToTrack
    # gates (bgm_utils.c:24-58 — the sub-machine's case 3 advances the
    # MAIN step).
    "timer": re.compile(
        r"Event_CutsceneTimerAdvance\(\s*&?\w+\s*,\s*([^,]+),\s*([^,]+),\s*"
        r"([^,]+),\s*(\w+)\s*,\s*(\w+)\s*\)"),
    # W156: the HAND-WRITTEN timer advance — three map0/map1 drivers
    # (OPEN MapEvent_CutsceneOpening, CAFE2
    # MapEvent_AirScreamerIntroCutscene, LOCKER func_800D87C0) advance
    # g_Cutscene_Timer inline instead of Event_CutsceneTimerAdvance:
    #   g_Cutscene_Timer = MIN(g_Cutscene_Timer + Q12_MULT_PRECISE(
    #       g_DeltaTime, Q12(rate)), Q12(cap));
    #   if (g_Cutscene_Timer >= Q12(cap))               (paired form)
    #       SysWork_StateStepIncrement(0);
    # (map0_s01_events.c:619-622 — the >= test fires the SAME tick the
    # MIN clamp reaches the cap; Event_CutsceneTimerAdvance's autoAdvance
    # fires one tick later on its strict > — a DIFFERENT law, carried by
    # the row's handMin flag). The operand order swaps at the LOCKER
    # driver (map1_s01.c:922/:934/:939) and the sum gains a paren pair at
    # the OPEN driver (map0_s00_2.c:162). 19 sites in the corpus.
    "timerHandMin": re.compile(
        r"g_Cutscene_Timer\s*=\s*MIN\(\s*\(?\s*"
        r"(?:g_Cutscene_Timer\s*\+\s*Q12_MULT_PRECISE\(\s*g_DeltaTime\s*,"
        r"\s*Q12\(([\d.]+)f?\)\s*\)"
        r"|Q12_MULT_PRECISE\(\s*g_DeltaTime\s*,\s*Q12\(([\d.]+)f?\)\s*\)"
        r"\s*\+\s*g_Cutscene_Timer)"
        r"\s*\)?\s*,\s*Q12\(([\d.]+)f?\)\s*\)"),
    # W180 (C1-F2): THE SPLIT-STATEMENT TIMER ADVANCE — CHRC +
    # HP1F03's inline form (the ONLY two fns of the corpus, 20 sites:
    # map2_s01_2.c x8 + map3_s00_2.c x12; neither the timer nor the
    # timerHandMin pattern matches it, so their timerSteps were empty
    # and the walk's DMS timeline FROZE at the timerSets' values —
    # "the voices run ahead of the picture" for both cutscenes):
    #   g_Cutscene_Timer += Q12_MULT_PRECISE(g_DeltaTime, Q12(rate));
    #   if (g_Cutscene_Timer > Q12(cap))
    #   {
    #       g_Cutscene_Timer = Q12(cap);
    #       [SysWork_StateStepIncrement(0);]
    #   }
    # with the floor (Event_CutsceneTimerAdvance's startTime clamp-up)
    # written three ways, all one law (V1's amendment: the >= gate's
    # else branch WRITES the floor — semantically identical to the
    # clamp-up): (a) `if (timer < from) { = from; [break;] }` before
    # the advance (the break form and the else form); (b) the gate form
    # `if (timer >= from) { advance...; [break;] }` with the advance
    # INSIDE the gate and the `= from` write after it (CHRC 19/22) or
    # in its else (HP1F03 25). Emitted as a standard timer row — the
    # walk's (b) block IS Event_CutsceneTimerAdvance verbatim, no new
    # law needed.
    "timerSplitAdv": re.compile(
        r"\bg_Cutscene_Timer\s*\+=\s*Q12_MULT_PRECISE\(\s*g_DeltaTime\s*,"
        r"\s*Q12\(([\d.]+)f?\)\s*\)"),
    # W170: the hand-written MIN advance's paired MAX floor —
    #   g_Cutscene_Timer = MAX(g_Cutscene_Timer, Q12(floor));
    # written AFTER the MIN/if pair in the same case (LOCKER cases
    # 9/11/12/13: map1_s01.c:912/:928/:935/:945 — the ONLY four of the
    # 19 handMin sites corpus-wide carrying one). The floor lifts the
    # timer the tick the case is entered (case 9 enters at the case-7
    # cap 8.0 and is floored to 16.0 that same tick), so dropping it
    # stretches the case (case 9: (33-8)/18 = 1.389 s in the port vs
    # (33-16)/18 = 0.944 s in the engine) and delays every
    # timer-gated sample downstream (the CAT transform gate is
    # timer >= 16, map1_s01.c:1011).
    "timerHandMax": re.compile(
        r"g_Cutscene_Timer\s*=\s*MAX\(\s*g_Cutscene_Timer\s*,\s*"
        r"Q12\(([\d.]+)f?\)\s*\)"),
    # W181 (the UFO ending's aftermath): the RAW increment twin —
    # `g_SysWork.sysStateSteps[0]++;` — the engine's own form without
    # the helper (func_800D32D0 case 0, map6_s02_2.c:1793 — the only
    # driver-fn site corpus-wide; the other raw sites live in the
    # staff-roll machine + the sysState drivers, never in a table
    # driver). The walk's advance is the same ONE-step move (the
    # break-vs-fall-through difference is one tick, below the dump
    # cadence — the F13 honest note's own class). Without the row the
    # walk STALLS at the case (no advancing row at all — the UFO5
    # event-chain's group-2 aftermath never reached its Track5 row).
    "inc": re.compile(
        r"\b(?:SysWork_StateStepIncrement\(\s*0\s*\)"
        r"|g_SysWork\.sysStateSteps\[0\]\+\+)"),
    "fade": re.compile(
        r"Event_ScreenFadeCmd\(\s*([\w]+)\s*,\s*(\w+)\s*,\s*([^,]*),\s*([^,]*),\s*"
        r"(\w+)\s*\)"),
    "crossfade": re.compile(r"\bBgm_CrossfadeToTrack\(\s*([\w]+)\s*\)"),
    # W135-A6: the ending family's second Bgm row class — Bgm_NewSongPlay
    # (bgm_utils.c:14-22: the IMMEDIATE Sd_BgmSet when the target is not
    # the active song — no fade, no mute-request dance; LAST3 case 21's
    # Track40, map7_s03_3.c:6262) — the crossfade regex never matched it.
    "newSong": re.compile(r"\bBgm_NewSongPlay\(\s*([\w]+)\s*\)"),
    # W181 (the S3/BGM family remainder): THE STICKY MAP-HEADER BGM WRITE —
    # Bgm_SongChange(bgmIdx) (bgm_update.c:361-367: `if (bgmIdx !=
    # BgmCmd_UpdateLayers) g_MapOverlayHdr.bgmCmd = bgmIdx;` — NO
    # playback change by itself). The sticky cmd is consumed by
    # Sd_BgmControl at the load/boot transition (game_boot.c:168 →
    # song_control.c:46-89): Sd_BgmUpdate first (:52-58) — only a sticky
    # BgmCmd_UpdateTrack re-runs the map bgmEvent decision, so the write
    # OVERRIDES the map's per-room default — then Sd_ActiveBgmCheck:
    # already playing → the seamless no-op; else stop → wait idle →
    # Sd_BgmSet. The corpus's two driver sites (both NURSE1 case 0 —
    # map7_s01_2.c:257 + map7_s02_2.c:393, both BgmCmd_Track4, both
    # immediately before the case-1 Bgm_CrossfadeToTrack(BgmCmd_Track4)):
    # the crossfade makes Track4 current NOW and the sticky makes the
    # post-cutscene map KEEP it. The generic map-event caller
    # (game_sys_states.c:636, Bgm_SongChange(g_MapEventData->mapIdx)) is
    # not a driver fn; the per-map bgm_*.c Map_BgmSongChange callers are
    # not driver files (outside the sweep corpus) — 0 false positives.
    "songChange": re.compile(r"\bBgm_SongChange\(\s*([\w]+)\s*\)"),
    # W135-A6: the PAD VIBRATION — Vibration_Rumble() = Vibration_
    # PlayStrength(VibScriptIdx_Rumble, 0xA0) (vibration.c:252-256). The
    # four ending sites sit PRE-SWITCH under a step-window guard
    # (map7_s03_3.c:6608/:7087/:7268/:7675) — the range parses from the
    # guard; the port has no pad, so the row fires as the traced event.
    "rumble": re.compile(r"\bVibration_Rumble\(\s*\)"),
    # W171: the DIRECT script play — Vibration_PlayStrength(script,
    # strength) inside a case body (vibration.c: Vibration_Play starts
    # the e_VibScriptIdx script at that strength). The rumble pattern
    # above matches only the Vibration_Rumble() WINDOW form (the
    # endings' pre-switch gates); the two direct sites in src/maps are
    # LOCKER case 8 (map1_s01.c:900, Unk18/96 — a DRIVER row) and the
    # non-driver locker-door update (map1_s03.c:2056, outside the
    # driver sweep). One-shot at its step, like an sfxPos row.
    "vibPlay": re.compile(
        r"\bVibration_PlayStrength\(\s*(\w+)\s*,\s*([\w]+)\s*\)"),
    # W122-A4: the END marker — SysWork_StateStepReset() sets
    # sysStateSteps[0] = NO_VALUE (game.h:506-514) so the next tick
    # runs the switch's DEFAULT clause (the cutscene exit).
    "stepReset": re.compile(r"\bSysWork_StateStepReset\(\s*\)"),
    # W127: THE STATE-STEP JUMP LAW — SysWork_StateStepSet(0, N) /
    # Event_SysStateStepSet(false, N) re-point sysStateSteps[0] at N
    # directly (game.h:474-503): the drivers' case graphs are NOT
    # linear step+1 progressions. The known real case: NURSE2 case 16
    # jumps to 19 (map7_s01_2.c:512) so cases 17/18 NEVER run in the
    # engine — the linear walk ran case 18's SD_Call(19) and cut Lisa's
    # 4662 line 2.195 s early (the W103/W124 REAL-BUT-UNFIXED). The
    # pad-skip pre-switch sites (Pad_ButtonClickedBind(skip) &&
    # steps[0] in [a..b] -> StepSet(0, EventState_Skip)) ride the same
    # extraction (step -2 = pre-switch, the headless replay has no pad).
    "stepSet": re.compile(
        r"\b(?:SysWork_StateStepSet|Event_SysStateStepSet)\(\s*(\w+)\s*,\s*"
        r"([^,)]+?)\s*\)"),
    # W127: THE AUDIO-STREAMING GATES — the drivers' Sd_AudioStreaming-
    # Check() steps (NURSE2 case 14, map7_s01_2.c:500: `if (streaming
    # != None) break;` — the state HOLDS while the CD-XA dialogue
    # streams; the step advances only when the stream is done). The
    # walk's stepInc marker for such a case is the GATED increment
    # (it must not fast-forward). The gate forms in the corpus:
    #   != None -> break            (NURSE2 14, map7_s01_2.c:500)
    #   == None -> advance/else break (AMUSE2 43, map6_s04_2.c:3012;
    #                                   ENDAA 13, map7_s03_3.c:7366;
    #                                   LAST3 36, map7_s03_3.c:6359)
    #   == XaPlaying -> advance    (LAST12 17/18, map7_s03_3.c:5974/:5983;
    #                                 LAST3 32, map7_s03_3.c:6326)
    #   != XaPlaying -> advance    (LAST3 31, map7_s03_3.c:6319)
    "audioGate": re.compile(
        r"Sd_AudioStreamingCheck\(\)\s*([=!])=\s*(AudioStreamingState_\w+)"),
    # W127/F5: THE NPC-SLOT ATTRIBUTION READS — the drivers' own tail
    # blocks map the NPC slots to the DMS tracks they drive (the ENGINE's
    # own law: `Dms_CharacterTransformGet(&NPC_CHARA(0).position, ...,
    # "ARSIA", g_Cutscene_Timer, ...)` map7_s04_2.c:3221 — slot 0 is
    # ALESSA in AMUSE2; HIDDEN1's tail map7_s02_2.c:2069-2072 maps
    # NPC0..3 <- KAU/DARIA/DOC1/DOC2). The engine's NPC_CHARA(n) =
    # g_SysWork.npcs[n] (chara.h:39) — the n-th NPC SLOT, filled by
    # Chara_Spawn's first-free-slot walk (spawn.c:79-101), NOT the DMS
    # roster order. These reads are the driver's own statement of which
    # chara each slot carries (the attribution ground truth).
    "dmsRead": re.compile(
        r"Dms_CharacterTransformGet\(\s*(&NPC_CHARA\(\s*(\d+)\s*\)"
        r"\.position),\s*[^,]+,\s*\"(\w+)\""),
    # W127/F5: THE SLOT FREE — Chara_ModelCharaIdClear(&NPC_CHARA(n),
    # 0, 0) (spawn.c:128-140: chara->model.charaId = Chara_None — the
    # slot is freed for the next spawn; AMUSE2 case 29 clears slot 1
    # before Dahlia's case-45 spawn re-fills it).  W156-E: the target
    # expression is captured whole — the fn-local alias forms ride the
    # same law the W134-A7 widened states run (CAFE's &cybilChara clear
    # at map0_s01_events.c:425, CHRC's &dahliaChara pair at
    # map2_s01_2.c:443/:471, AQSH1's cybilChara at map4_s01_2.c:635,
    # HSPTL6's &lisaChara pair at map7_s00_2.c:248/:315 — the bare-word
    # pattern dropped all six and the slots never freed at their steps).
    # W160-F6: ModelAnim_StatusIncrement(&NPC_CHARA(n).model.anim) — the
    # engine's inline anim->status++ (model.h:157-160)
    "statusInc": re.compile(
        r"ModelAnim_StatusIncrement\(\s*&NPC_CHARA\(\s*(\d+)\s*\)\.model\.anim\s*\)"),
    # W174: ModelAnim_StatusDecrement(&NPC_CHARA(n).model.anim) — the
    # engine's inline anim->status-- (model.h:166-169); POOL1 case 12
    # (map5_s02_2.c:606) is the corpus's only site
    "statusDec": re.compile(
        r"ModelAnim_StatusDecrement\(\s*&NPC_CHARA\(\s*(\d+)\s*\)\.model\.anim\s*\)"),
    "charaClear": re.compile(
        r"Chara_ModelCharaIdClear\(\s*([^,]+?)\s*,"),
    # W156-E: the widened form — the fn-local aliases (CAFE's &cybilChara,
    # CHRC's &dahliaChara pair, AQSH1's bare cybilChara, HSPTL6's
    # &lisaChara pair, HSPTL3's g_SysWork.npcs) resolve through the
    # FN-LOCAL #define table to their NPC slots; &NPC_CHARA(n) is the
    # direct form the old pattern caught. The target resolver
    # (parse_target) maps each to its slot.
    # W155: THE ANIM-FLAG WRITE — Model_AnimFlagsSet/Clear(&<target>.model,
    # AnimFlag_Visible) (model.h:109-118: `model->anim.flags |= setFlags` /
    # `&= ~clearFlags`). AnimFlag_Visible is the DRAW gate: the player is
    # drawn only `if (player->model.anim.flags & AnimFlag_Visible)`
    # (game_sys_states.c:173-179) and the NPC only
    # `if (curNpc->model.anim.flags & AnimFlag_Visible)`
    # (npc_main.c:362-365). The cutscene drivers use it to hide a chara for
    # a shot: HALLWAY hides the player at step 1 (map7_s02_2.c:2145) and
    # restores at 4 (:2163) + the default exit (:2233); SIP hides NPC1 at
    # step 26 (map6_s01_2.c:405) and restores at 30 (:426), hides the
    # player at 42 (:490) and restores at 50 (:525) + the exit (:575).
    # W161: THE NUMERIC FORM of the same flag. anim.h:12-14 —
    # `AnimFlag_None = 0`, `AnimFlag_Unlocked = 1 << 0`,
    # `AnimFlag_Visible = 1 << 1` — so the drivers' `Model_AnimFlagsSet(
    # &X.model, 2)` / `Clear(&X.model, 2)` / `(1 << 1)` forms are the SAME
    # row as the symbolic one. The W155 pattern matched the SYMBOL only, so
    # 45 numeric + 2 parenthesised driver-scoped sites were unmodelled
    # while the 8 symbolic ones compiled (LAST3's own
    # `Set(&NPC_CHARA(1).model, 2)` map7_s03_3.c:6136 among them).
    # AnimFlag_Unlocked (1) never appears in a driver body, so the literal
    # `2` is unambiguous.
    "animFlag": re.compile(
        r"Model_AnimFlags(Set|Clear)\(\s*&\s*([^.]+?)\s*\.model\s*,"
        r"\s*(?:AnimFlag_Visible|2|0x2|\(\s*1\s*<<\s*1\s*\))\s*\)"),
    # W155: THE POSITIONAL SFX — Sfx_WithFlagsPlay(sfxId, &pos, vol, flags)
    # (sfx.c:151-204). sfxCalls[] models SD_Call only, so every cutscene
    # SFX that carries a POSITION (the door SFX, the LOCKER's locker-door
    # family, SIP's two-shot pair, GARAGE1's garage-door pair, ...) was
    # unmodelled: 28 sites across 11 cutscenes. The position is the
    # source; the volume is the q23_8 arg; the flags select the balance
    # (SfxFlag_Mono) and the attenuation (SfxFlag_NoDistAtten).
    # W170 (lightIntensity audit): the case bodies' own WORLD-LIGHT
    # multiplier write — g_SysWork.lightIntensity = Q12(x). The engine
    # applies it to the WHOLE light every frame (effects.c:476-478:
    # `lightIntensity = Q12_MULT(func_8003F4DC(... spotLightIntensity
    # ...), g_SysWork.lightIntensity)`), so a case body that writes it
    # dims/brightens the room for its step. 89 rows over 26 corpus
    # drivers were never extracted (the port's carrier stayed at the
    # boot identity). The growth/decay forms (map1_s05.c:144/153/237/
    # 258 — the boiler-room flicker, NOT a cutscene driver) are a
    # DIFFERENT family and stay in the decomp only.
    "lightIntensity": re.compile(
        r"\bg_SysWork\.lightIntensity\s*=\s*Q12\(\s*(-?[\d.]+)f?\s*\)\s*;"),
    # W197-LIGHT (the lightSets audit): THE FIXED-POSE light writes — the
    # case body's Math_Vector3Set(&g_SysWork.lightPosition, ...) + the
    # paired Math_SetSVectorFast[Sum](&g_SysWork.lightRotation, ...) (or
    # the SQSU direct struct writes). The pose HALF of the scripted
    # light: the intensity half is the lightIntensity family above; the
    # pose half reaches the render through the same NULL-bone world
    # light (Gfx_FlashlightPositionUpdate coord1==NULL,
    # bodyprog_80055028.c:254-259) with the rot feeding func_8003F4DC's
    # Custom branch (effects.c:528-569: vy=-sin(vx), vz=cos(vx)cos(vy),
    # vx=cos(vx)sin(vy)). 8 rows over 5 drivers: HSPTL6 case 0 + 18
    # (map7_s00_2.c:149-150/:251-253), HSPTL4 case 0 (map4_s04_2.c:322-
    # 324), HSPTL3 case 0 (map3_s04_2.c:296-298), AQRM fn2 case 0/9/21
    # (map4_s01_2.c:850-852/:949-950/:1009-1010 — the case-21 write is
    # the engine's own DEAD row: the post-switch DMS LIGHT block
    # (:1097-1103, gated steps >= 21, timer3=Q12(217) set at :1013 the
    # same tick) overwrites it within the one driver call; carried
    # verbatim), SQSU case 0 (map4_s01_2.c:1176-1182, the struct-write
    # form).
    "lightSetPos": re.compile(
        r"Math_Vector3Set\(\s*&\s*g_SysWork\.lightPosition\s*,"
        r"\s*([^;]+)\)\s*;"),
    "lightSetRot": re.compile(
        r"Math_SetSVectorFast(?:Sum)?\(\s*&\s*g_SysWork\.lightRotation\s*,"
        r"\s*([^;]+)\)\s*;"),
    "lightSetPosW": re.compile(
        r"g_SysWork\.lightPosition\.v([xyz])\s*=\s*([^;]+)\s*;"),
    "lightSetRotW": re.compile(
        r"g_SysWork\.lightRotation\.v([xyz])\s*=\s*([^;]+)\s*;"),
    # W197-LIGHT: the AMUSE1 finale ORBIT's angle-state writes —
    # D_800ED5B6 (the orbit angle, q3_12 turns), D_800EBA30 (the
    # carousel base rate) and D_800ED5B4 (the extra rate). The update
    # law lives in func_800E636C (map6_s04_2.c:3550-3551, called from
    # Map_WorldObjectsUpdate every game frame, game_sys_states.c:137-139
    # — AFTER the driver's own read):
    #   D_800ED5B6 += Q12_MULT_PRECISE(g_DeltaTime, D_800EBA30);
    #   D_800ED5B6  = Q12_ANGLE_NORM_U(Q12_MULT_PRECISE(g_DeltaTime,
    #                                        D_800ED5B4) + D_800ED5B6);
    # During the AMUSE1 cutscene base stays 0 (case 0 writes 0 and
    # func_800E636C's controlState==1 ramp CLAMPs it back to 0 — Cybil's
    # health is NO_VALUE=-1, so the `health > 0` test takes the += 50
    # branch, clamped at 0), so the finale's rate is the extra term
    # alone: -0x7A q3_12/s, set at case 21 (map6_s04_2.c:2612).
    "lightOrbitParam": re.compile(
        r"\b(D_800ED5B6|D_800EBA30|D_800ED5B4)\s*=\s*"
        r"(-?0x[0-9A-Fa-f]+|-?\d+)\s*;"),
    "sfxPos": re.compile(
        r"Sfx_WithFlagsPlay\(\s*(\w+)\s*,\s*&Q12_VECTOR3\(\s*"
        r"(-?[\d.]+)f\s*,\s*(-?[\d.]+)f\s*,\s*(-?[\d.]+)f\s*\)\s*,\s*"
        r"(Q8(?:_CLAMPED)?\(\s*-?[\d./f ]+\s*\))\s*,\s*"
        r"(SfxFlag_\w+(?:\s*\|\s*SfxFlag_\w+)*)\s*\)"),
    # W148: THE timer_C6 LAWS — the per-tick SubCharacter fade factor
    # (chara.h:160 `q3_12 timer_C6`) written by the ending drivers' case
    # bodies. THE CONSUMER is WorldGfx_CharaDraw(charaId, boneCoords,
    # otShift, timer, paletteIdx) (draw.c:1250-1295: the draw's lighting
    # params dim to (1 - timer) * worldTintColor while timer != 0 — the
    # god's fade-to-black). Forms swept:
    #   NPC_CHARA(n).timer_C6 += Q12_MULT_FLOAT_PRECISE(g_DeltaTime, 0.25f)
    #   NPC_CHARA(n).timer_C6 -= Q12_MULT_FLOAT_PRECISE(g_DeltaTime, 0.25f)
    #   NPC_CHARA(n).timer_C6  = Q12(0.751f)
    #   NPC_CHARA(n).timer_C6 += Q12_MULT_PRECISE(g_DeltaTime, Q12(0.2f))
    # (the map7_s01_2.c:2323 form — a non-driver twin site, carried for
    # the pattern's own completeness.)
    "timerC6": re.compile(
        r"NPC_CHARA\(\s*(\d+)\s*\)\s*\.\s*timer_C6\s*(\+=|-=|=)\s*"
        r"(?:Q12_MULT_FLOAT_PRECISE\(\s*g_DeltaTime\s*,\s*"
        r"([\d.]+)f?(?:\s*/\s*([\d.]+)f?)?\s*\)"
        r"|Q12_MULT_PRECISE\(\s*g_DeltaTime\s*,\s*Q12\(\s*([\d.]+)f?\s*\)"
        r"\s*\)"
        r"|Q12\(\s*([\d.]+)f?\s*\))"),
    # W148: the follow-up clamp block — `if (NPC_CHARA(n).timer_C6 >
    # Q12(1.0f)) { ... = Q12(1.0f); ... }` (the cap) / `< 0` (the floor).
    # HALLWAY's block writes BOTH slots' caps inside the one test.
    "timerC6Clamp": re.compile(
        r"if\s*\(\s*NPC_CHARA\(\s*(\d+)\s*\)\s*\.\s*timer_C6\s*"
        r"(>|<)\s*(Q12\(\s*([\d.]+)f?\s*\)|0)\s*\)"),
    "timerC6ClampSet": re.compile(
        r"NPC_CHARA\(\s*(\d+)\s*\)\s*\.\s*timer_C6\s*=\s*"
        r"(Q12\(\s*([\d.]+)f?\s*\)|0)\s*;"),
    # W127/F8: THE AWAIT-ANIM GATES — Event_CharaAnimPlayToEnd(&chara,
    # animState) (events_util.c:715-731: the 2-state sub-machine —
    # SetState then AwaitAnimEnd; the step advances when the chara's
    # playback reaches End) + the bare CharaAnimCmd_AwaitAnimEnd cmd
    # (events_util.c:110-133: Event_SysStateStepIncrement only when
    # charaAnimPlaybackStateGet(chara) == AnimPlaybackState_End —
    # chara_util.c:87-192: the chara's OWN anim-info row for the current
    # status; PlayOnce => End iff keyframeIdx == endKeyframeIdx).
    "playtoend": re.compile(
        r"Event_CharaAnimPlayToEnd\(\s*&?(PLAYER_CHARA\(\)|"
        r"NPC_CHARA\(\s*\d+\s*\)|g_SysWork\.npcs(?:\[\s*\d*\s*\])?"
        r"|[^,()]+?)"
        r"\s*,\s*(-?\w+)\s*\)"),
    "awaitAnim": re.compile(
        r"Event_CharaAnimCmdExecute\(\s*CharaAnimCmd_AwaitAnimEnd\s*,"
        r"\s*&?(PLAYER_CHARA\(\)|NPC_CHARA\(\s*\d+\s*\)|"
        r"g_SysWork\.npcs(?:\[\s*\d*\s*\])?|[^,()]+?)\s*,"),
    # W127/F11: THE DIRECT TIMER WRITE — `g_Cutscene_Timer = Q12(21.0f)`
    # (map7_s01_2.c:296, NURSE1 case 8) / `g_Cutscene_Timer3 =
    # Q12(96.0f)` (map4_s01_2.c:826, AQRM fn2 case 0): the case body's
    # own assignment, NOT a TimerAdvance row — the walk's timer must
    # take it verbatim (the msgs under the step then gate at the RIGHT
    # timer value; ~2 s of drift otherwise).
    "timerSet": re.compile(
        r"\b(g_Cutscene_Timer\w*)\s*=\s*Q12\(\s*([\-\d.]+)f?\s*\)"),
    # W134-A7: the NO_VALUE timer write (`g_Cutscene_Timer = NO_VALUE` —
    # the DMS-sampling OFF window: UFO1 case 0 map1_s03.c:1482, AMUSE2
    # case 43 map6_s04_2.c:3014, PARK-death :2385) — A1 D-10's missing
    # class; the walk must see the off-window as a timerSet row too.
    "timerSetNV": re.compile(
        r"\b(g_Cutscene_Timer\w*)\s*=\s*NO_VALUE\b"),
    # W201 (UFO3's case-3 gap, the W199-D finding): the BARE-INT direct
    # timer write — `g_Cutscene_Timer = 0;` (map5_s01.c:857, UFO3 case 3;
    # the twin HSPTL3 case 0, map3_s04_2.c:304 — the ONLY two sites in
    # the whole decomp; the four sibling UFO drivers spell the SAME
    # write `Q12(0.0f)`, map1_s03.c:1505 / map4_s05.c:386 /
    # map6_s01_2.c:756 / map6_s02_2.c:452 — same value, same law, the
    # decomp kept this driver's literal as the folded raw int). A bare
    # integer IS the raw q19_12 (no TO_FIXED scale: `= 0` == Q12 0.0) —
    # the write that opens the driver's `g_Cutscene_Timer >= Q12(0.0f)`
    # DMS feed gate (map5_s01.c:1040): without the row the walk's timer
    # stays NO_VALUE through steps 1-5 (the DMS camera freeze through
    # the msg-18 scene) and step 6's Event_CutsceneTimerAdvance burns
    # its first tick on the from-clamp (Event_CutsceneTimerAdvance.h:
    # 21-25). The `;` anchor keeps >=/>== tests and +=/-= forms out.
    "timerSetBare": re.compile(
        r"\b(g_Cutscene_Timer\w*)\s*=\s*(-?\d+)\s*;"),
    # W187 (the HERO anim-clock audit): KITCHEN1's OWN timer law —
    # `g_Cutscene_Timer = PLAYER_CHARA().model.anim.time -
    #  Q12(Player_AnimGetSomething())` (map7_s02_2.c:1489/:1512/:1551/:1561,
    # the ONLY corpus sites): the hero's OWN animation drives the cutscene
    # clock — the anim kf past the CURRENT status row's startKeyframeIdx
    # (Player_AnimGetSomething, player_control.c:8561-8564). The case-4 form
    # sits inside `if (PLAYER_CHARA().model.anim.status & 1)` (:1487 — the
    # ACTIVE bit: the write is SKIPPED while the blend-in half is still the
    # current status).
    "animTimer": re.compile(
        r"\b(g_Cutscene_Timer\w*)\s*=\s*PLAYER_CHARA\(\)\.model\.anim\.time"
        r"\s*-\s*Q12\(Player_AnimGetSomething\(\)\)"),
    # W187: the cap-clamp twin — `g_Cutscene_Timer = Q12(N);` INSIDE the
    # `if (g_Cutscene_Timer > Q12(N))` cap-if of the same case (KITCHEN1
    # case 4 :1490-1492, case 6 :1543-1545). Captured as its own row kind
    # and folded into the case's animTimer row; without an animTimer row at
    # the same step it is dropped (the guard family is otherwise excluded,
    # the W135-A4 timer-guard law).
    "animTimerClamp": re.compile(
        r"\b(g_Cutscene_Timer\w*)\s*=\s*Q12\(\s*([\-\d.]+)f?\s*\)\s*;"),
    # W134-A7 (A6 root cause 2 — "the Incubator model never loads"):
    # the map7_s03-local model-load family the Chara_* patterns miss —
    # func_800E9260(charaId, animDataIdx) = Fs_CharaAnimDataAlloc +
    # WorldGfx_CharaLoad (map7_s03_3.c:8033-8070); func_800E9444
    # (charaId, chara*) = the slot spawn (bzero + model.charaId,
    # :8078-8085); func_800E94C0/94F4 = the CHARA_FILE_INFOS
    # animFileIdx rewrite to the 4 *_LAST files and back (:8102-8140);
    # func_800E9490 = the slot despawn (model.charaId = Chara_None,
    # :8087-8090).
    "modelLoad9260": re.compile(
        r"\bfunc_800E9260\(\s*(\w+)\s*,\s*([\-\w]+)\s*\)"),
    "slotSpawn9444": re.compile(
        r"\bfunc_800E9444\(\s*(\w+)\s*,\s*&?([^;]*?)\s*\)\s*;"),
    "anmSwap94C0": re.compile(r"\bfunc_800E94C0\(\s*\)"),
    "anmRestore94F4": re.compile(r"\bfunc_800E94F4\(\s*\)"),
    "slotDespawn9490": re.compile(
        r"\bfunc_800E9490\(\s*&?([^;]*?)\s*\)\s*;"),
    # W134-A7: THE DMS FILE LOAD SITES — every Fs_QueueStartRead
    # (FILE_ANIM_*_DMS, BUFFER) in the driver fns (the A1 §1.11 buffer
    # map: which DMS rides which buffer, and the mid-cutscene container
    # swaps — AMUSE2B at map6_s04_2.c:3018, the ending family's loads).
    # W156-A: the buffer arg may carry the `(void*)` lvalue cast —
    # DRIVR's `Fs_QueueStartRead(FILE_ANIM_DRIVR_DMS, (void*)FS_BUFFER_11)`
    # (map7_s01_2.c:1676, the map7_s02 twin :2762) — the bare-word
    # pattern dropped the site, the DRIVR dmsLoads row never existed and
    # the walk's container never re-arms to the DRIVR DMS.
    "dmsLoad": re.compile(
        r"\bFs_QueueStartRead\(\s*(FILE_ANIM_\w+_DMS)\s*,\s*(?:\(void\*\)\s*)?(\w+)\s*\)"),
    # W134-A7 (A6 E3 — the Cybil prelude's white-noise overlay flag):
    # D_800EDA04 = 0/1 (func_800E3F30 case 0/15, map7_s03_3.c:5683/
    # :5815) — the static overlay the prelude draws per-tick.
    "fxFlag": re.compile(r"\b(D_800EDA04)\s*=\s*([01])\s*;"),
    # W134-A7: THE OUTER-MACHINE FLOW WRITES — D_800F4805++ / = N /
    # += N (the ending dispatch's own state transitions: the boot's
    # increment at map7_s03_3.c:5322, the skip's `= 5` at :5263, the
    # NO_VALUE end at :538+). Only the chain fns carry these.
    "machineSet": re.compile(
        r"^D_800F4805\s*(\+\+|\+=\s*\d+|=\s*[\wA-Za-z0-9_]+)\s*;"),
    # W134-A7 (A6 E4 — the live-DMS container hand-off): the
    # D_800F4806 selector writes — which FS buffer the shared sampler
    # Map_CutsceneObjectsUpdate reads via D_800ED230[D_800F4806]
    # (map7_s03_3.c:5193-5254; =0 -> FS_BUFFER_20, =1 -> FS_BUFFER_18).
    # Every mid-fn container flip (E514C :6125, E62CC :6617, E787C
    # :7283/:7396/:7438/:7483/:7538, E86BC :7692/:7721, E8D20 :7893)
    # is a row.
    "dmsIndex": re.compile(
        r"^D_800F4806\s*=\s*(\w+)\s*;"),
    # W135-A2 (A5 D5/D6): THE DRIVER-SCRIPTED CAMERA ROWS. The decomp
    # wraps the long arg lists across 2-4 lines — sweep_driver PRE-JOINS
    # those calls (join_multiline_calls below) so these single-line
    # patterns see the whole call. THE LAWS:
    #   Event_CameraPositionSet(pos, offX, offY, offZ, accelXz, accelY,
    #       speedXzMax, speedYMax, warp) (events_util.c:582-646) — the
    #       target = (pos != NULL ? pos + off : off), then
    #       vcUserCamTarget(&target, &params, warp); the 0 accel/speed
    #       args install cam_mv_prm_user {10,3,6,2};
    #   Event_CameraLookAtSet (events_util.c:648-713) — the watch twin
    #       through vcUserWatchTarget (also clears VC_VISIBLE_CHARA_F);
    #   the DIRECT vcUserCamTarget/vcUserWatchTarget forms (vc_main.c:
    #       200-220/:178-198) — the DMS-feed tails (the
    #       &g_Cutscene_Camera*Target, NULL, true post-switch pairs,
    #       map0_s00_2.c:231-232) + the scripted ones;
    #   Vc_SetLookAtMatFromBoneCoord(boneCoord, rotOffset, camPos)
    #       (vc_main.c:149-162) — the 5 bone-camera shots: arms
    #       vcWork.updateLookAtMat, composes the head-bone world
    #       matrix, multiplies the rotOffset matrix (SVECTOR3_Zero ->
    #       identity at all 5 sites), REPLACES the translation with the
    #       scripted position (Q12_TO_Q8);
    #   the UFO3 world shift (A5 D4): the g_Cutscene_Camera*Target.vx
    #       -= Q12(20.0f) writes INSIDE the DMS feed (map5_s01.c:1048-
    #       1049) + the actor twin PLAYER_CHARA().position.vx -=
    #       Q12(20.0f) (:1044) — the whole UFO3 cutscene sits +20 m off
    #       in X without them.
    "camPosSet": re.compile(
        r"\bEvent_CameraPositionSet\s*\((.*)\)\s*;"),
    "camLookSet": re.compile(
        r"\bEvent_CameraLookAtSet\s*\((.*)\)\s*;"),
    "vcUserCam": re.compile(r"\bvcUserCamTarget\s*\((.*)\)\s*;"),
    "vcUserWatch": re.compile(r"\bvcUserWatchTarget\s*\((.*)\)\s*;"),
    "boneCam": re.compile(
        r"\bVc_SetLookAtMatFromBoneCoord\s*\((.*)\)\s*;"),
    "lookAtPointAlt": re.compile(
        r"\bVc_UpdateLookAtPointSetAlt\s*\(\s*\)\s*;"),
    "camShift": re.compile(
        r"\b(PLAYER_CHARA\(\)\.position|g_Cutscene_CameraPositionTarget|"
        r"g_Cutscene_CameraLookAtTarget)\.v([xyz])\s*([+\-])=\s*"
        r"Q12\(([\d.]+)f?\)\s*;"),
    # W167 (HALLWAY audit): the hero-rotation twin of the camShift
    # family -- PLAYER_CHARA().rotation.vy += Q12_ANGLE(16.88f)
    # (map7_s02_2.c:2255, inside func_800DF21C's DMS feed tail): a
    # CONSTANT angular offset applied to the HERO actor's DMS-rotation
    # sample every feed tick (the chara's rotation is overwritten by
    # Dms_CharacterTransformGet each tick -- dms.c:300-330 -- so the +=
    # lands ON the sample, never accumulating). Q12_ANGLE(deg) =
    # Q12(deg/360) (fixed_point.h:450). The pattern is pinned to the
    # += Q12_ANGLE form on PLAYER_CHARA().rotation.vy -- the only
    # rotation-compound write in the corpus (the map6_s02 = form is a
    # spawn-heading assignment, a different law).
    "heroRotY": re.compile(
        r"\bPLAYER_CHARA\(\)\.rotation\.vy\s*\+=\s*"
        r"Q12_ANGLE\(([\d.]+)f?\)\s*;"),
}

# the multi-line camera-call opener (the join key, join_multiline_calls)
CAM_CALL_OPEN = re.compile(
    r"\b(Event_CameraPositionSet|Event_CameraLookAtSet|"
    r"Vc_SetLookAtMatFromBoneCoord|vcUserCamTarget|vcUserWatchTarget)"
    r"\s*\(")

CASE_LABEL = re.compile(r"(?:case\s+([-\w]+)|default)\s*:")
SWITCH = re.compile(r"\bswitch\s*\(")



def _attach_sfx_timer(row, guard):
    """W159-F2: a timer-guarded sfx row. `if (g_Cutscene_Timer OP Q12(N))`
    or its `else (of ...)` twin (negated) — the engine's own case-body
    gate (map6_s04_2.c:2559-2565, AMUSE1 case 13: play while timer <
    Q12(202.0f), else Sd_SfxStop). Stored as timerGuardQ12 + timerGuardOp
    (1 '>=', 2 '<', 3 '>', 4 '<='). Only the `else` twin is attached
    (see below); compound guards are never attached."""
    if not guard or "g_Cutscene_Timer" not in guard:
        return row
    if "&&" in guard or "||" in guard:
        return row
    # only the `else` twin (the AMUSE1 case 13 shape): a plain `if` on the
    # timer (KITCHEN1 case 7, map7_s02_2.c:1553-1555) follows a write of
    # g_Cutscene_Timer from the player's anim time, which the walk does not
    # model — its gate stays unattached rather than guessed.
    if not guard.startswith("else"):
        return row
    m = re.search(r"g_Cutscene_Timer\s*(>=|<=|<|>)\s*Q12\(\s*([\-\d.]+)f?\s*\)", guard)
    if not m:
        return row
    op = m.group(1)
    if guard.startswith("else"):
        op = {"<": ">=", ">=": "<", ">": "<=", "<=": ">"}[op]
    row["timerGuardQ12"] = int(round(float(m.group(2)) * 4096.0))
    row["timerGuardOp"] = {">=": 1, "<": 2, ">": 3, "<=": 4}[op]
    return row

def f32(v):
    """the C float32 literal value (the decomp literals are `f`-suffixed)."""
    return struct.unpack("<f", struct.pack("<f", v))[0]


def q12_of(lit):
    """Q12(x) -> the q19_12 int, C-faithful: TO_FIXED(x, 12) =
    (s32)((x) * (1 << 12)) (fixed_point.h:30-31) — the float32 literal,
    an EXACT power-of-two scale, then the s32 cast TRUNCATES toward zero
    (Q12(0.8f) = 3276, NOT round()=3277; Q12_ANGLE(11.3f) = 128).
    W201: accepts the RAW REGEX GROUP STRING too (the lightOrbit row's
    '0.2188' / '4.8' captures — the f-suffix, if the group carried one,
    strips before the float32 round-trip)."""
    if isinstance(lit, str):
        lit = float(lit.rstrip("f"))
    return int(f32(lit) * 4096.0)


def split_args(argstr):
    """split a C argument list at top-level commas."""
    out, depth, cur = [], 0, ""
    for ch in argstr:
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


def parse_q8vol(tok):
    """'Q8(0.5f)' / 'Q8_CLAMPED(1.0f)' / 'Q8(7.0f / 8.0f)' -> the q23_8
    integer Sfx_WithFlagsPlay takes (sfx.h:74 `q23_8 vol`). Q8(x) = x*256
    (fixed_point.h); Q8_CLAMPED(x) = CLAMP(x, 0, 1)*256 — the CLAMPED form
    is the engine's own `vol = Q8_CLAMPED(0.0f) < x ? x : ...` clamp
    (sfx.c:172-179) already folded into the literal. Returns None for a
    non-numeric expression (kept verbatim by the caller)."""
    raw = tok.strip()
    m = re.match(r"^Q8(_CLAMPED)?\(\s*(.+?)\s*\)$", raw)
    if not m:
        return None
    clamped = bool(m.group(1))
    expr = m.group(2)
    if not re.fullmatch(r"[- \d./f]+", expr):
        return None
    v = eval(expr.replace("f", ""))
    if clamped:
        v = max(0.0, min(1.0, v))
    return int(round(v * 256.0))


def parse_lit(tok):
    """'Q12(130.0f)' / 'Q12(1.0f / 32.0f)' / '3' / '0x1A' / 'Q12_ANGLE(0.0f)'
    -> (float, q12int, raw).  Q12(x) -> round(x*4096) (fixed_point.h);
    a BARE int literal is already in q19_12 units (the engine's own
    convention — Event_WaitTimer(0x7000,...) = 7.0 s, map3_s00_2.c:254),
    so q12 = the int and float = int/4096.  Non-literal expressions
    (PLAYER_CHARA().position.vx, Q8(0.5f), ...) return (None, None, raw)
    — kept verbatim, honest data."""
    raw = tok.strip()
    m = re.match(r"^Q12_ANGLE\(\s*(.+?)\s*\)$", raw)
    if m and re.fullmatch(r"[-\d./f ]+", m.group(1)):
        # Q12_ANGLE(deg) = Q12(deg/360) — q3_12, 360deg == 4096
        # (fixed_point.h:450; 1 degree = 11.377778 units)
        v = eval(m.group(1).replace("f", "")) / 360.0
        return v, q12_of(v), raw
    m = re.match(r"^Q12\(\s*(.+?)\s*\)$", raw)
    if m and re.fullmatch(r"[-\d./f ]+", m.group(1)):
        # Q12(1.0f / 32.0f) and friends — a pure numeric expression
        v = eval(m.group(1).replace("f", ""))
        return v, q12_of(v), raw
    m = re.match(r"^(-?\d+)$", raw)
    if m:
        v = int(m.group(1))
        return v / 4096.0, v, raw
    m = re.match(r"^(0x[0-9A-Fa-f]+)$", raw)
    if m:
        v = int(m.group(1), 16)
        return v / 4096.0, v, raw
    return None, None, raw


# ------------------------------------------------- W197-LIGHT (lightSets) --
# the lightSet argument evaluator: a Q12(x)/Q12_ANGLE(d)/bare-int/hex
# literal, a sharedData_800D8568_1_s05.field_XX reference (resolved from
# the SAME case body's own literal write — the AQRM fn2 case-0 form,
# map4_s01_2.c:839-840 write field_20 = 0xB04B0 / field_24 = 0x132CE then
# :850 reads them), or `field + Q12(x)` (the :850 vz form field_24 +
# Q12(1.5f)). Returns the exact q19_12/q3_12 int the engine stores, or
# None for a non-literal expression (the row is then NOT emitted — the
# honest loud gap, never a guess).
def lightset_arg(tok, shared_fields):
    tok = tok.strip()
    m = re.match(r"^(sharedData_\w+\.field_\w+)\s*\+\s*(.+)$", tok)
    if m:
        base = lightset_arg(m.group(1), shared_fields)
        add = lightset_arg(m.group(2), shared_fields)
        if base is None or add is None:
            return None
        return base + add
    if tok in shared_fields:
        return shared_fields[tok]
    if re.fullmatch(r"-?\d+", tok):
        return int(tok)
    f, q, _raw = parse_lit(tok)
    if q is not None:
        return q
    return None


# the AMUSE1 finale ORBIT pose block — the post-switch
# `if (g_SysWork.sysStateSteps[0] >= 22 && <= 27)` block whose
# lightPosition/lightRotation ride the D_800ED5B6 orbit
# (map6_s04_2.c:2670-2698). Whitespace-collapsed text (the call spans
# 4 source lines); the ONE corpus site — a second match is the loud
# reject.
# W201 (the dead W197 agent's carry, FIXED): the WIP form never
# matched — TWO defects: (a) the Cos-branch backrefs `Q12(\4)`/
# `Q12(\5)` reproduced the capture WITHOUT its `f` suffix while the
# source text carries `Q12(0.2188f)`/`Q12(4.8f)` (the f lives OUTSIDE
# the capture group), so the backref could never see the real text;
# (b) the joined fn text kept the lines' LEADING INDENT so every
# multi-line joint ran many spaces where the pattern demanded one.
# The fixes: the `f?` rides the BACKREF (outside \4/\5), and the
# join strips each line first.
LIGHT_ORBIT_BLOCK = re.compile(
    r"if \(g_SysWork\.sysStateSteps\[0\] >= (\d+) && "
    r"g_SysWork\.sysStateSteps\[0\] <= (\d+)\) \{ .*?"
    r"Math_Vector3Set\(&g_SysWork\.lightPosition, "
    r"FP_FROM\(Math_Sin\((\w+) - Q12\(([\d.]+)f?\)\) \* "
    r"Q12\(([\d.]+)f?\), Q12_SHIFT\) \+ Q12\(([-\d.]+)f?\), "
    r"Q12\(([-\d.]+)f?\), "
    r"FP_FROM\(Math_Cos\(\3 - Q12\(\4f?\)\) \* Q12\(\5f?\), "
    r"Q12_SHIFT\) "
    r"\+ Q12\(([-\d.]+)f?\)\); .*?"
    r"Math_SetSVectorFast\(&g_SysWork\.lightRotation, "
    r"Q12_ANGLE\(([-\d.]+)f?\), \(\3 \+ Q12_ANGLE\(([-\d.]+)f?\)\), "
    r"Q12_ANGLE\(([-\d.]+)f?\)\);", re.S)


# ------------------------------------------------------------ W135-A2 --
def join_multiline_calls(body):
    """collapse the multi-line camera calls into single (lineno, line)
    entries — the decomp wraps the long Event_Camera*Set /
    Vc_SetLookAtMatFromBoneCoord arg lists across 2-4 lines (e.g.
    map1_s03.c:715-718). ONLY joins while the swallowed lines carry no
    braces / case / switch / if tokens (pure call args), so the
    sweep_cases case-attribution walk is unaffected (the joined entry
    sits at the call's own line, inside its own case)."""
    out, i, n = [], 0, len(body)
    while i < n:
        lineno, raw = body[i]
        line = raw.strip()
        if CAM_CALL_OPEN.search(line) and ";" not in line:
            joined, j = line, i
            while j + 1 < n and ";" not in joined and j - i < 12:
                nxt = body[j + 1][1].strip()
                if re.search(r"[{}]|case\s|switch\s|if\s*\(", nxt):
                    break          # unsafe — keep the raw line form
                joined += " " + nxt
                j += 1
            if ";" in joined:
                out.append((lineno, joined))
                i = j + 1
                continue
        out.append((lineno, raw))
        i += 1
    return out


def parse_q12_vector3(raw):
    """'Q12_VECTOR3(-13.91f, -11.5f, 22.11f)' -> [q12 x3] (the engine's
    Q12_VECTOR3 = VECTOR3(Q12(x), Q12(y), Q12(z)), math.h:31-32 — the
    Q12 macro is the TRUNCATING TO_FIXED cast, q12_of's law; the args
    are BARE float literals, not Q12(...) wrappers). None when the arg
    is not the literal form."""
    m = re.match(r"^&?Q12_VECTOR3\s*\(([^)]*)\)$", raw.strip())
    if not m:
        return None
    vals = split_args(m.group(1))
    if len(vals) != 3:
        return None
    out = []
    for v in vals:
        try:
            out.append(q12_of(float(v.rstrip("f"))))
        except ValueError:
            out.append(v)
    return out


def collect_vec_locals(body):
    """the fn's VECTOR3 locals: name -> {axis: q12-or-None} from the
    `local.vx = Q12(...)` assignments (the Event_Camera*Set &local form
    resolves through these — map5_s01.c:703-709's camPos/canLookAt). A
    non-literal RHS (D_800E1F88[i].vx, Math_Sin(...)) records None — the
    site stays dynamic (the honest data)."""
    out = {}
    for _lineno, ln in body:
        for ax in ("vx", "vy", "vz"):
            m = re.match(r"\s*(\w+)\.%s\s*=\s*(.+?)\s*;" % ax, ln)
            if m:
                _v, q, _r = parse_lit(m.group(2))
                out.setdefault(m.group(1), {})[ax] = q
    return out


def collect_macro_vec3(text):
    """the fn-local `#define NAME Q12_VECTOR3(x, y, z)` forms (the UFO4
    driver's UNK_POS, map6_s01_2.c:682) -> {NAME: [q12 x3]}."""
    out = {}
    for m in re.finditer(r"#define\s+(\w+)\s+Q12_VECTOR3\s*\(([^)]*)\)",
                         text):
        vals = split_args(m.group(2))
        if len(vals) != 3:
            continue
        row = []
        for v in vals:
            try:
                row.append(q12_of(float(v.rstrip("f"))))
            except ValueError:
                row.append(None)
        out[m.group(1)] = row
    return out


def cam_warp_arg(tok):
    """the warp literal: 'true'/'false'/'0'/'1' -> 1/0; anything else
    (a variable: g_WarpCamera, warpCamera, D_800E62D0 == 0) -> -1 + raw."""
    t = tok.strip()
    if t in ("true", "1"):
        return 1, t
    if t in ("false", "0"):
        return 0, t
    return -1, t


# ------------------------------------------------------------ syms --
def parse_sym_file(path):
    """a decomp sym file -> [(va, name, size_bytes_or_None)] sorted."""
    out = []
    if not os.path.isfile(path):
        return out
    for line in open(path):
        m = re.match(r"^(\S+)\s*=\s*(0x[0-9A-Fa-f]+)\s*;"
                     r"(?:\s*//\s*type:\w+\s*(?:size:(0x[0-9A-Fa-f]+))?)?",
                     line.strip())
        if m:
            name, va, sz = m.group(1), int(m.group(2), 16), m.group(3)
            out.append((va, name, int(sz, 16) if sz else None))
    out.sort()
    return out


def sym_lookup(syms, name):
    for va, n, sz in syms:
        if n == name:
            return va, sz
    return None, None


def next_sym_va(syms, va):
    """the next symbol VA strictly above `va` (same sym file)."""
    for sva, n, sz in syms:
        if sva > va:
            return sva
    return None


def jap_gap(jap_sym_lists, name):
    """the JAP0/JAP1/JAP2 gap (bytes) between `name` and the next symbol.

    The decomp's D_XXXXXXXX auto-names are the USA VAs; the JAP builds
    name the same symbol run (proven map7_s01), so the JAP gap bounds
    the USA array length.  All regions must agree (else None = no
    evidence — honest gap).
    """
    gaps = []
    for js in jap_sym_lists:
        va, sz = sym_lookup(js, name)
        if va is None:
            continue
        if sz is not None:                       # a typed size — the truth
            gaps.append(sz)
            continue
        nxt = next_sym_va(js, va)
        if nxt is not None:
            gaps.append(nxt - va)
    if gaps and len(set(gaps)) == 1:
        return gaps[0]
    if gaps:                                     # disagreement — honest
        log.warning("jap-gap disagreement for %s: %s", name, gaps)
    return None


# ----------------------------------------------------------- driver --
def find_function(text, fname):
    """locate `void fname(...)`; return [(lineno, line), ...] of its body."""
    pat = re.compile(r"^void\s+%s\s*\(" % re.escape(fname))
    lines = text.splitlines()
    for i, ln in enumerate(lines):
        if pat.match(ln):
            depth, started = 0, False
            body = []
            for j in range(i, len(lines)):
                for ch in lines[j]:
                    if ch == "{":
                        depth += 1
                        started = True
                    elif ch == "}":
                        depth -= 1
                if started:
                    body.append((j + 1, lines[j]))
                if started and depth <= 0 and j > i:
                    return body
            return body
    return None


STATE_STEP_EXPR = re.compile(
    r"^g_SysWork\.sysStateSteps\[\d+\]$")
# W134-A7: the master-chain's OUTER machine — the map7_s03 ending
# dispatch on D_800F4805 (map7_s03_3.c:5268, NOT sysStateSteps; the
# sub-drivers it calls switch on sysStateSteps[0] themselves).
OUTER_STATE_EXPR = re.compile(r"^D_800F4805$")
SWITCH_CALL = re.compile(r"\bswitch\s*\((.+?)\)")
# W137: a driver may switch on its own copy of the step — `step =
# g_SysWork.sysStateSteps[0]; switch (step)` (func_800CED88, map2_s01_2.c:
# 215-216, the CHRC driver: the only one of the corpus written this way).
STEP_COPY = re.compile(r"^(\w+) = (g_SysWork\.sysStateSteps\[0\]);")


def parse_enums(text):
    """collect `typedef enum { ... }` bodies in a C file -> {NAME: int}.
    Handles `NAME = expr,` (expr = int / hex / name / name+N) and the
    implicit counter for bare `NAME,` entries (the OPEN driver's local
    e_EventState uses exactly that: EventState_Initialize = 0, ... bare
    after).  Comments are stripped first (a // can eat a brace)."""
    out = {}
    stripped = re.sub(r"//.*", "", text)
    stripped = re.sub(r"/\*.*?\*/", "", stripped, flags=re.S)
    for m in re.finditer(r"typedef\s+enum[^{]*\{(.*?)\}", stripped,
                          re.S):
        body = m.group(1)
        nextval = 0
        for entry in body.split(","):
            entry = entry.strip()
            if not entry:
                continue
            mm = re.match(r"^(\w+)\s*=\s*(.+)$", entry, re.S)
            if not mm:
                if re.match(r"^\w+$", entry):
                    out[entry] = nextval
                    nextval += 1
                continue
            name, expr = mm.group(1), mm.group(2).strip()
            val = eval_enum_expr(expr, out)
            if val is None:
                continue
            out[name] = val
            nextval = val + 1
    return out


def eval_enum_expr(expr, known):
    """'13' / '0x29' / 'Sfx_Base + 3' / 'EventState_12' -> int or None."""
    def val(t):
        if re.match(r"^0x[0-9A-Fa-f]+$", t):
            return int(t, 16)
        if t.isdigit():
            return int(t)
        if t in known:
            return known[t]
        return None
    toks = re.findall(r"\w+|[()+\-*/]", expr)
    if not toks:
        return None
    if len(toks) == 1:
        return val(toks[0])
    # left-to-right for the simple name+int idioms
    acc = val(toks[0])
    if acc is None:
        return None
    i = 1
    while i + 1 < len(toks):
        rhs = val(toks[i + 1])
        if toks[i] not in "+-" or rhs is None:
            return None
        acc = acc + rhs if toks[i] == "+" else acc - rhs
        i += 2
    return acc if i == len(toks) else None


def load_sfx_enum(decomp):
    """include/bodyprog/sound/sfx_ids.h -> {NAME: int} (the e_SfxId enum:
    Sfx_Base = 1280, Name = expr; Sfx_XaAudioNNN = 4096+NNN)."""
    p = os.path.join(decomp, "include", "bodyprog", "sound", "sfx_ids.h")
    if not os.path.isfile(p):
        return {}
    return parse_enums(open(p).read())


def load_vib_enum(decomp):
    """include/bodyprog/libkpad/vibration.h -> {VibScriptIdx_*: int}
    (the e_VibScriptIdx enum; Unk18 = 18)."""
    p = os.path.join(decomp, "include", "bodyprog", "libkpad",
                     "vibration.h")
    if not os.path.isfile(p):
        return {}
    return {k: v for k, v in parse_enums(open(p).read()).items()
            if k.startswith("VibScriptIdx_")}


def sweep_cases(body, enums=None, state_res=(STATE_STEP_EXPR,)):
    """walk the function body with a switch/case stack; yield
    (lineno, line, step) where `step` is the active STATE-STEP case label:
    the case label of the INNERMOST open switch that switches on
    g_SysWork.sysStateSteps[n] (the driver machine — the CAFE law: the
    driver re-switches on sysStateSteps[0] INSIDE a fallthrough block,
    map0_s01_events.c:221-246; inner switches on OTHER variables —
    g_MapEventParam etc. — never steal the attribution).  Enum-named
    labels resolve through the file's enums (the OPEN driver's local
    e_EventState).  None = before any state switch; -1 = default.

    W127: also yields (lineno, line, step, guard) — `guard` is the
    innermost enclosing if/else expression text (None at the case's
    top level). The JUMP/AUDIO-GATE extraction needs it: an unguarded
    `SysWork_StateStepSet(0, 19)` (NURSE2 case 16, map7_s01_2.c:512) is
    the case's own action — the walk MUST take it; the guarded forms
    (CAFE case 12's `if (g_Cutscene_Timer == Q12(48.0f) && D_800DE251
    == 2) -> StateStepSet(0, 13)`, map0_s01_events.c:239-243) are
    conditional on engine state the walk may not carry.

    W134-A7: `state_res` parameterizes WHICH switch expressions count
    as "the step" — the default is the driver's sysStateSteps[0]; the
    master-chain sweep passes the OUTER machine D_800F4805 (the ending
    dispatch, map7_s03_3.c:5268 — the chain fns' switch is NOT on
    sysStateSteps). Multiple expressions: the innermost matching open
    switch wins (a chain fn's own D_800F4805 switch is the only one in
    the corpus).
    """
    out = []
    depth = 0
    copies = {}         # W137: local name -> the step expression it holds
    stack = []          # per open switch: [switch_expr, active_case,
                        #                      body_depth]
    pending_expr = None
    guard_stack = []    # W127: [guard_text, depth] of the open if/else blocks
    pending_if = None   # a multi-line `if (...)` not yet at its `{`
    last_guard = None   # the last popped guard (for `else` blocks)
    for lineno, raw in body:
        line = raw.strip()
        opens = line.count("{")
        closes = line.count("}")
        m = STEP_COPY.match(line)
        if m:
            copies[m.group(1)] = m.group(2)
        m = SWITCH_CALL.search(line)
        if m and pending_expr is None:
            pending_expr = m.group(1).strip()
            pending_expr = copies.get(pending_expr, pending_expr)
        if pending_expr is not None and opens:
            stack.append([pending_expr, None, depth + 1])
            pending_expr = None
        labels = list(CASE_LABEL.finditer(line))
        if labels and stack:
            m = labels[-1]
            tok = m.group(1)
            if tok is None:
                stack[-1][1] = -1                   # default clause
            else:
                try:
                    stack[-1][1] = int(tok, 0)
                except ValueError:
                    v = (enums or {}).get(tok)
                    stack[-1][1] = v if v is not None else -3
        # W127: the if/else guard tracking — the driver bodies are
        # line-regular C (`if (cond)` then `{`, or the condition spans
        # lines until the `{`; `else {` reuses the matching if's text).
        stripped = line.split("//", 1)[0].strip()
        if pending_if is None and stripped.startswith("if"):
            pending_if = stripped
        elif pending_if is not None:
            pending_if += " " + stripped
        if stripped.startswith("else") and pending_if is None:
            pending_if = "else (of %s)" % (last_guard or "?")
        if pending_if is not None and "{" in line:
            # the FULL guard chain (the enclosing ifs AND this one — the
            # AMUSE1 skip nests `Pad(...) && steps >= 2` around
            # `steps != 20 && != 22`, the inner text alone misses the Pad)
            if guard_stack:
                pending_if = "%s && %s" % (guard_stack[-1][0], pending_if)
            guard_stack.append([pending_if, depth + 1])
            pending_if = None
        cur = None
        for entry in stack:                         # innermost state switch
            for pat in state_res:
                if pat.match(entry[0]):
                    cur = entry[1]
                    break
        guard = guard_stack[-1][0] if guard_stack else None
        out.append((lineno, line, cur, guard))
        depth += opens - closes
        while stack and depth < stack[-1][2]:       # the switch's body closed
            stack.pop()
        while guard_stack and depth < guard_stack[-1][1]:
            last_guard = guard_stack[-1][0]
            guard_stack.pop()
    return out


STEP_DATA = r"g_SysWork\.sysStateStepData\[0\]"
STEP_DATA_GUARD = re.compile(r"^if \(%s > (Q12\([^()]*\))\) \{?$" % STEP_DATA)
STEP_DATA_SWITCH = re.compile(r"^switch \(%s / (Q12\([^()]*\))\)" % STEP_DATA)

# W167/W181: THE DECAY-GATED STEP ADVANCE — a bespoke static initialized
# (an earlier case's `VAR = Q12(init)`) and decayed every tick (`VAR -=
# Q12_MULT_PRECISE(g_DeltaTime, Q12(rate))`), with the step increment
# riding `if (VAR < 0)`. The decay law accum(dt) > init/rate is
# mathematically IDENTICAL to an Event_WaitTimer hold of init/rate
# seconds (the W167 proof — HIDDEN1 case 6, the ~2 s hidden-bar hold:
# map7_s02_2.c:1815 `D_800E9EDC = Q12(1.0f)` at case 0, :2015
# `D_800E9EDC -= Q12_MULT_PRECISE(g_DeltaTime, Q12(0.5f))`, :2016-2021
# `if (D_800E9EDC < 0) { SysWork_StateStepIncrement(0); ... }` —
# 1.0/0.5 = 2.0 s). The W167 session hand-modeled it as a wait row and
# a LATER FULL REGENERATION dropped it (the generator never owned the
# law); this detection makes it regeneration-proof.
DECAY_GATE_GUARD = re.compile(r"^if \((D_\w+)\s*<\s*0\s*\)\s*\{?$")
DECAY_GATE_STEP = re.compile(
    r"(D_\w+)\s*-=\s*Q12_MULT_PRECISE\(\s*g_DeltaTime\s*,\s*"
    r"Q12\(\s*([\d.]+)f?\s*\)\s*\)")
DECAY_GATE_INIT = re.compile(r"^(D_\w+)\s*=\s*Q12\(\s*([\d.]+)f?\s*\)\s*;$")


def decay_gate_wait(body, lineno, guard):
    """Returns the decay-gated hold in Q12, or None when the increment
    at `lineno` is not of this form. The decay line must sit in the SAME
    case (within 12 lines above the increment); the initialization may
    sit in any earlier case of the same function."""
    m = DECAY_GATE_GUARD.match((guard or "").strip())
    if not m:
        return None
    var = m.group(1)
    rate = None
    # the decay line: the nearest preceding same-case site (the engine
    # decays EVERY tick the case holds — the guard reads the SAME var)
    for (no, ln) in reversed(body):
        if not (lineno - 12 <= no < lineno):
            continue
        dm = DECAY_GATE_STEP.search(ln)
        if dm and dm.group(1) == var:
            rate = float(dm.group(2))
            break
    if rate is None or rate <= 0:
        return None
    # the initialization: the LAST `VAR = Q12(init)` anywhere earlier in
    # the function (the value the current entry decays from)
    init = None
    for (no, ln) in body:
        if no >= lineno:
            break
        im = DECAY_GATE_INIT.match(ln.strip())
        if im and im.group(1) == var:
            init = float(im.group(2))
    if init is None:
        return None
    return int(round(init / rate * 4096.0))


def _split_timer_cap_scan(body, lineno):
    """W180 (C1-F2): the split-statement timer advance's cap-if scan —
    forward from the `g_Cutscene_Timer += Q12_MULT_PRECISE(...)` line
    (map2_s01_2.c / map3_s00_2.c, the corpus's only 20 sites) to the
    case boundary, returning (capF, hasInc):
      if (g_Cutscene_Timer > Q12(cap))
      {
          g_Cutscene_Timer = Q12(cap);
          [SysWork_StateStepIncrement(0);]      <- hasInc
      }
    The `>= from` gate form carries the whole construct INSIDE its if
    (CHRC 19/22, HP1F03 25) — the advance line sits within it and the
    scan still finds the cap-if before the case's end. Returns
    (None, False) when no cap-if follows (no such site in the corpus;
    the caller skips loudly)."""
    capF, hasInc, depth, in_cap = None, False, 0, False
    for (il, iln) in body:
        if il <= lineno:
            continue
        s = iln.strip()
        if not in_cap:
            if re.match(r"(case|default)\b", s) or s.startswith("break"):
                break
            mc = re.search(r"if\s*\(\s*g_Cutscene_Timer\s*>\s*"
                           r"Q12\(([\d.]+)f?\)", s)
            if mc:
                capF = float(mc.group(1))
                in_cap = True
                depth = s.count("{") - s.count("}")
            continue
        if CALL_PATTERNS["inc"].search(s):
            hasInc = True
        depth += s.count("{") - s.count("}")
        if depth <= 0:
            break
    return capF, hasInc


def step_data_wait(body, lineno, guard):
    """W137: a case that adds g_DeltaTime to sysStateStepData[0] itself and
    leaves once it has counted enough — Event_WaitTimer's own rule (events_
    util.c: `delay < elapsed`), written out.  Returns that delay in Q12, or
    None when the increment at `lineno` is not of this form.

      `if (g_SysWork.sysStateStepData[0] > Q12(6.0f))` — UFO1 (map1_s03.c:
      1548), UFO2 (map4_s05.c:454), UFO4 (1.8f, map6_s01_2.c:827);
      `switch (g_SysWork.sysStateStepData[0] / Q12(0.1f))` with the
      increment in its default clause — UFO3 (map5_s01.c:894-1009): cases
      0..59 are listed, so it leaves at 60 * Q12(0.1f)."""
    m = STEP_DATA_GUARD.match(guard or "")
    if m:
        return parse_lit(m.group(1))[1]
    labels, in_default = set(), False
    for no, line in reversed(body):
        if no >= lineno:
            continue
        t = line.strip()
        if t.startswith("default:"):
            in_default = True
        elif t.startswith("case ") and in_default:
            labels.add(int(re.match(r"case (\d+)", t).group(1))
                       if re.match(r"case \d+", t) else -1)
        elif t.startswith("case ") or t.startswith("SysWork_StateStep"):
            return None
        elif STEP_DATA_SWITCH.match(t):
            n = len(labels)
            if not in_default or labels != set(range(n)):
                return None
            q = parse_lit(STEP_DATA_SWITCH.match(t).group(1))[1]
            return n * q - 1            # leaves AT n * q; the rule is `>`
        elif t.startswith("switch"):
            return None
    return None


def step_label(case_val):
    if case_val is None:
        return -2                    # before the switch (init block)
    return case_val


# W135-A1: THE SKIP GATE — the pre-switch Pad_ButtonClickedBind(skip)
# block, 31 driver functions (the A1 census, PoC/docs/cutscene_map/
# A1_driver_states.md §2.4 "Skip gates"; CUTSCENE_LOADER_DESIGN.md's
# honest NOT-PORTED item 5 remainder). The engine's own position: the
# block runs EVERY tick BEFORE the switch (map7_s01_2.c:223-227 NURSE1
# `if (Pad_ButtonClickedBind(skip) && steps[0] >= 4 && steps[0] <= 20)
# SysWork_StateStepSet(0, 22)`; map0_s00_2.c:95-102 OPEN `steps >= 3 &&
# < 13 -> skip = true; SysWork_StateStepReset()` — the RESET form rides
# the same pre-switch position, plus the skip bool steering the default
# clause's unfreeze variant, map0_s00_2.c:199-215).
# THE FORMS (the decomp census — every gate verified in the corpus):
#   action "set"    — SysWork_StateStepSet(0, N)          (26 fns)
#   action "reset"  — SysWork_StateStepReset()            (OPEN + the
#                     PARK confrontation, map6_s04_2.c:2021-2025)
#   action "setraw"  — g_SysWork.sysStateSteps[0] = N      (SQSU,
#                     map4_s01_2.c:1148-1153 `SD_Call(19); ... =
#                     EventState_Skip`)
# The side rows: SD_Call(19)/SD_Call(0x13) (the XA stop — SQSU :1148,
# HIDDEN1 map7_s02_2.c:1801-1804 `SD_Call(0x13)`), the savegame/
# helper/flag-var writes (HSPTL2's EventFlag_297, map3_s06_2.c:128-131;
# LOCKER's `if (steps < 4) D_800DD598 = 1`, map1_s01.c:824-835; AMUSE2's
# func_800E01F4(), map6_s04_2.c:2740-2743), and the nested step
# exclusions (AMUSE1 `steps != 20 && != 22`, map6_s04_2.c:2440-2448).
# The enum tokens resolve through the FN-LOCAL typedef enums only (the
# file-global parse_enums picks the LAST same-name enum in the file —
# PARK's fn-local `EventState_Skip = 3` lost to map6_s04_2.c's later
# `= 28`, the stale-key bug this pass fixes for the pad-skip class).
PAD_SKIP_RE = re.compile(r"Pad_ButtonClickedBind\(\s*skip\s*\)")
STEP_RANGE_RE = re.compile(
    r"g_SysWork\.sysStateSteps\[0\]\s*(>=|<=|==|>|<)\s*([\w]+)")
SKIP_SET_RE = re.compile(
    r"\b(?:SysWork_StateStepSet|Event_SysStateStepSet)\(\s*0\s*,\s*"
    r"([^),]+?)\s*\)")
SKIP_SETRAW_RE = re.compile(
    r"g_SysWork\.sysStateSteps\[0\]\s*=\s*([-\w]+)\s*;")
SKIP_RESET_RE = re.compile(r"\bSysWork_StateStepReset\s*\(\s*\)")
SKIP_SD_RE = re.compile(r"\bSD_Call\s*\(\s*(0x[0-9A-Fa-f]+|\d+)\s*\)")


def _resolve_step_tok(tok, fn_enums):
    """an enum token / int -> int, through the FN-LOCAL enums only."""
    tok = tok.strip()
    try:
        return int(tok, 0)
    except ValueError:
        return fn_enums.get(tok)


def sweep_skip_gates(body, fn_enums, fn):
    """the pre-switch Pad_ButtonClickedBind(skip) blocks of ONE driver fn.

    Returns the skipGate rows (empty = the fn carries no gate): each
    {kind: "skipGate", step: -2, action, target, stepLo, stepHi,
    loStrict, hiStrict, excl[], side rows, guard, cite}. The step range
    is the engine's verbatim [lo..hi] window on sysStateSteps[0] with
    the strictness the guard's operators carry (>= / > / <= / < / ==)."""
    rows = []
    lines = [(no, l.strip()) for no, l in body]
    i = 0
    while i < len(lines):
        lineno, line = lines[i]
        if not PAD_SKIP_RE.search(line) or "if" not in line:
            i += 1
            continue
        # the guard text: this line + the continuation lines until '{'
        guard = line
        j = i
        while "{" not in guard and j + 1 < len(lines):
            j += 1
            guard += " " + lines[j][1]
        # the action block: the lines inside the OUTER { ... } of the
        # gate (LOCKER's nested `if (steps < 4) { D_800DD598 = 1; }` and
        # AMUSE1's `if (steps != 20 && != 22) { ... }` nest INSIDE it —
        # map1_s01.c:824-835 / map6_s04_2.c:2440-2448)
        act, k = [], j
        depth = guard.count("{") - guard.count("}")
        while k + 1 < len(lines):
            k += 1
            s = lines[k][1]
            depth += s.count("{") - s.count("}")
            if depth <= 0:
                break
            act.append(s)
        guard_flat = " ".join(guard.split())
        # the step-range window on sysStateSteps[0]
        lo = hi = None
        lo_strict = hi_strict = 0
        for m in STEP_RANGE_RE.finditer(guard_flat):
            op, tok = m.group(1), m.group(2)
            v = _resolve_step_tok(tok, fn_enums)
            if v is None:
                continue
            if op in (">", ">="):
                lo, lo_strict = v, 1 if op == ">" else 0
            elif op in ("<", "<="):
                hi, hi_strict = v, 1 if op == "<" else 0
            elif op == "==":
                lo = hi = v
        if lo is None and hi is None:
            # the master's outer-machine form (D_800F4805 — func_800E3390,
            # map7_s03_3.c:5260-5266): NOT a sysStateSteps gate; it rides
            # the chain's own skip field (chain.skip) — skipped here.
            i = k + 1
            continue
        # the nested step exclusions (AMUSE1's `!= 20 && != 22` sits in
        # the ACTION's nested if — the guard flat + the action flat both
        # scanned; map6_s04_2.c:2440-2448)
        excl = []
        for m in re.finditer(
                r"g_SysWork\.sysStateSteps\[0\]\s*!=\s*([\w]+)",
                guard_flat + " ; " + " ; ".join(act)):
            v = _resolve_step_tok(m.group(1), fn_enums)
            if v is not None:
                excl.append(v)
        # the action + the side rows inside the block
        action, target, target_raw = None, None, None
        xa_stop, sides, skip_bool = 0, [], 0
        act_flat = " ; ".join(act)
        for s in act:
            ms = SKIP_SD_RE.search(s)
            if ms and int(ms.group(1), 0) in (19, 0x13):
                xa_stop = 1       # SD_Call(19) / SD_Call(0x13) = the XA stop
            if re.search(r"\bskip\s*=\s*true\b", s):
                skip_bool = 1     # OPEN's bool steering the default clause
            if "Savegame_EventFlagSet" in s or "Savegame_EventFlagClear" in s:
                mm = re.search(r"(Savegame_EventFlag(?:Set|Clear))\("
                               r"\s*(\w+)\s*\)", s)
                sides.append({"class": "savegame",
                             "call": (mm.group(1) + "(" + mm.group(2) + ")")
                             if mm else s.strip()})
            elif re.search(r"^\w+\s*=\s*[\d\w]", s) and \
                    "g_SysWork.sysStateSteps" not in s and "skip =" not in s:
                mm = re.match(r"(\w+)\s*=\s*([^;]+);", s)
                if mm and not mm.group(1).startswith(("Event_", "SysWork_")):
                    sides.append({"class": "flagVar",
                                  "call": s.strip()})
            elif re.search(r"^func_\w+\(\);?", s):
                sides.append({"class": "helper", "call": s.strip()})
        m = SKIP_RESET_RE.search(act_flat)
        if m:
            action, target = "reset", -1
        else:
            m = SKIP_SET_RE.search(act_flat)
            if m:
                action, target_raw = "set", m.group(1)
            else:
                m = SKIP_SETRAW_RE.search(act_flat)
                if m:
                    action, target_raw = "setraw", m.group(1)
            if target_raw is not None:
                target = _resolve_step_tok(target_raw, fn_enums)
                if target is None:
                    target = -3          # unresolved — carried raw
        if action is None:
            i = k + 1
            continue
        rows.append({
            "kind": "skipGate", "step": -2, "fn": fn,
            "line": lineno,
            "action": action, "target": target, "targetRaw": target_raw,
            "stepLo": lo, "stepHi": hi,
            "loStrict": lo_strict, "hiStrict": hi_strict,
            "excl": excl, "xaStop": xa_stop, "skipBool": skip_bool,
            "sides": sides, "guard": guard_flat,
            "cite": None,      # the caller adds the overlay-scoped cite
        })
        i = k + 1
    return rows

# ------------------------------------------------- W135-A2 camera rows --
def _cam_set_row(kind, step, args, vec_locals, cite, fn, guard):
    """one Event_CameraPositionSet/LookAtSet row — the wrapper law
    (events_util.c:582-713): target = (pos != NULL ? pos + off : off),
    then vcUserCamTarget/vcUserWatchTarget(&target, &params, warp). The
    constants resolve through: NULL + literal offsets (the PARK form,
    map6_s04_2.c:2175-2176), the &local VECTOR3s (collect_vec_locals —
    the &camPos + zero-offset form). A non-literal records dynamic=True
    with the RAW argument text (the honest data — e.g. AMUSE1's orbit:
    FP_FROM(Math_Sin(D_800ED5B6) * Q12(5.2f), Q12_SHIFT) + Q12(20.0f))."""
    if len(args) < 9:
        return {"kind": kind, "step": step, "malformed": True,
                "cite": cite, "fn": fn}
    pos_tok, offs = args[0], args[1:4]
    prms = args[4:8]
    warp, warp_raw = cam_warp_arg(args[8])
    pos_q = [None, None, None]
    pos_ref = None
    is_const = True
    m = re.match(r"^&(\w+)$", pos_tok.strip())
    if m:
        pos_ref = m.group(1)
        comps = vec_locals.get(pos_ref) or {}
        pos_q = [comps.get(ax) for ax in ("vx", "vy", "vz")]
    elif pos_tok.strip() != "NULL":
        pos_ref = pos_tok            # a non-local expression (runtime)
        pos_q = [None, None, None]
    off_q, off_raw = [], []
    for a in offs:
        _v, q, raw = parse_lit(a)
        off_q.append(q)
        off_raw.append(raw)
    tgt_q = []
    for i in range(3):
        pv, ov = pos_q[i], off_q[i]
        if pv is not None and ov is not None:
            tgt_q.append(pv + ov)
        elif pos_tok.strip() == "NULL" and ov is not None:
            tgt_q.append(ov)
        else:
            tgt_q.append(None)
            is_const = False
    prm_q = []
    for a in prms:
        _v, q, raw = parse_lit(a)
        prm_q.append(q if q is not None else None)
    if guard is not None:
        pass    # the guard rides the row verbatim (like the other kinds)
    row = {"kind": kind, "step": step, "warp": warp, "warpRaw": warp_raw,
           "posQ12": tgt_q, "offQ12": off_q, "offRaw": off_raw,
           "prmQ12": prm_q, "isConst": bool(is_const),
           "cite": cite, "fn": fn}
    if pos_ref:
        row["posRef"] = pos_ref
    if guard is not None:
        row["guard"] = guard
    if not is_const:
        row["dynamic"] = True
    return row


def _vc_user_row(kind, step, args, cite, fn):
    """one direct vcUserCamTarget/vcUserWatchTarget row. The DMS-feed
    form (&g_Cutscene_Camera*Target/g_Camera*Target, NULL, true — the
    post-switch tail, map0_s00_2.c:231-232) marks the fn's feed (feed=1);
    every other form (the scripted locals/variables) stays the honest
    data (feed=0 — the replayable ones in the corpus are only the feed
    tails; the scripted direct forms live in non-corpus fns)."""
    if len(args) < 3:
        return {"kind": kind, "step": step, "malformed": True,
                "cite": cite, "fn": fn}
    tgt = args[0].strip()
    warp, warp_raw = cam_warp_arg(args[2])
    feed = bool(re.match(
        r"^&g_(Cutscene_)?Camera(Position|LookAt)(Target)?$", tgt))
    return {"kind": kind, "step": step, "tgt": tgt, "warp": warp,
            "warpRaw": warp_raw, "feed": feed, "cite": cite, "fn": fn}


def _bone_cam_row(step, args, vec_macros, cite, fn, guard):
    """one Vc_SetLookAtMatFromBoneCoord row (vc_main.c:149-162): the
    bone (g_SysWork.playerBoneCoords[HarryBone_Head] — bone idx 2,
    harry.h:83), the rotOffset (SVECTOR3_Zero/SVECTOR_Zero — the identity
    multiply at all 5 sites), the pinned camPos (the Q12_VECTOR3
    literal / the fn-local #define macro — UFO4's UNK_POS)."""
    if len(args) < 3:
        return {"kind": "boneCam", "step": step, "malformed": True,
                "cite": cite, "fn": fn}
    bone_tok, rot_tok, pos_tok = (a.strip() for a in args[:3])
    bone_idx = 2 if "HarryBone_Head" in bone_tok else None
    cam_q = parse_q12_vector3(pos_tok)
    if cam_q is None:
        m = re.match(r"^&(\w+)$", pos_tok)
        if m and m.group(1) in vec_macros:
            cam_q = vec_macros[m.group(1)]
            pos_tok = "#define %s Q12_VECTOR3(...)" % m.group(1)
    is_const = cam_q is not None and all(v is not None for v in (cam_q or []))
    row = {"kind": "boneCam", "step": step, "bone": bone_idx,
           "boneRaw": bone_tok, "rotRaw": rot_tok,
           "posQ12": cam_q, "isConst": bool(is_const),
           "cite": cite, "fn": fn}
    if guard is not None:
        row["guard"] = guard
    if not is_const:
        row["dynamic"] = True
    return row


# ------------------------------------------------- W135-A2: the census --
CAM_CENSUS_PAT = re.compile(
    r"\b(Event_CameraPositionSet|Event_CameraLookAtSet|vcUserCamTarget|"
    r"vcUserWatchTarget|Vc_SetLookAtMatFromBoneCoord|"
    r"Vc_UpdateLookAtPointSetAlt)\s*\(")


def _file_functions(body):
    """(name, firstIdx, lastIdx, firstLine, lastLine) of the fn
    definitions in a JOINED body list (index spans for slicing + line
    spans for the census's fn attribution — the joined body's indices
    drift from the file linenos wherever a multi-line call collapsed)."""
    out, i, n = [], 0, len(body)
    while i < n:
        m = re.match(r"^[\w \*]*?(\w+)\s*\(", body[i][1])
        if m and not body[i][1].strip().endswith(";") and \
                not re.match(r"^(if|for|while|switch|return|else)$",
                             m.group(1)):
            depth, started = 0, False
            for j in range(i, n):
                for ch in body[j][1]:
                    if ch == "{":
                        depth += 1
                        started = True
                    elif ch == "}":
                        depth -= 1
                if started and depth <= 0 and j > i:
                    out.append((m.group(1), i, j, body[i][0], body[j][0]))
                    i = j
                    break
        i += 1
    return out


def camera_census(decomp, corpus_fns):
    """W135-A2: THE GLOBAL CAMERA CENSUS — every Event_Camera*Set /
    direct vcUser* / Vc_SetLookAtMatFromBoneCoord / Vc_UpdateLookAt-
    PointSetAlt site in src/maps/ (the A5 D5/D6 walk: the whole 97/94/42
    site family), each with its containing fn, the case label, the warp
    class + the constant resolution (the SAME laws the driver sweep
    uses — _cam_set_row/_vc_user_row/_bone_cam_row). corpus_fns (fn ->
    [dms,...] from the room_cutscene_table driver specs) flags the
    DMS-corpus fns — the rows the port's walk replays; the rest is the
    non-DMS room-event scripted cutscenes (map1_s02's camera script, the
    map0_s00 alley family, func_800EBF70's map-reading shot) the PoC
    cannot boot (no DMS file) — the honest tail."""
    sites = []
    maps_root = os.path.join(decomp, "src", "maps")
    for root, _dirs, files in os.walk(maps_root):
        # W170: the os.walk ORDER is the filesystem's, so a fresh run of
        # this sweep produced a randomly re-ordered cameraCensus (the
        # row DATA was identical — verified by the sorted-key semantic
        # diff — but every regeneration diffed the whole census). Sort
        # the descent so the emitted order is the map dir's own name
        # order on every machine (determinism, no data change).
        _dirs.sort()
        for f in sorted(files):
            if not f.endswith(".c"):
                continue
            path = os.path.join(root, f)
            rel = os.path.relpath(path, decomp)
            text = open(path).read()
            body = join_multiline_calls(
                [(i + 1, ln) for i, ln in enumerate(text.splitlines())])
            fns = _file_functions(body)
            fn_text_locals = {}
            for (fname, fi, fj, _fl, _ll) in fns:
                fn_text_locals[fname] = (
                    collect_vec_locals(body[fi:fj + 1]),
                    collect_macro_vec3("\n".join(
                        ln for _no, ln in body[fi:fj + 1])))
            for idx, (lineno, line) in enumerate(body):
                m = CAM_CENSUS_PAT.search(line)
                if not m:
                    continue
                fn = None
                for (fname, _fi, _fj, fl, ll) in fns:
                    if fl <= lineno <= ll:
                        fn = fname
                        break
                case = None
                for pi in range(idx - 1, -1, -1):
                    cm = re.match(
                        r"\s*(?:case\s+([-\w]+)|default)\s*:",
                        body[pi][1])
                    if cm:
                        lbl = cm.group(1) or "default"
                        try:
                            case = int(lbl, 0)
                        except ValueError:
                            case = lbl
                        break
                vec_locals, vec_macros = fn_text_locals.get(
                    fn, ({}, {}))
                call = m.group(1)
                site = {"file": rel, "line": lineno, "fn": fn,
                        "case": case, "call": call}
                cite = "%s:%d (%s)" % (rel, lineno, fn)
                if call in ("Event_CameraPositionSet",
                            "Event_CameraLookAtSet"):
                    am = re.search(r"\b%s\s*\((.*)\)\s*;" % call, line)
                    args = split_args(am.group(1))
                    kind = ("camPosSet" if call.endswith("PositionSet")
                            else "camLookSet")
                    row = _cam_set_row(kind, case if case is not None else
                                       -2, args, vec_locals, cite, fn,
                                       None)
                    site.update({"warp": row.get("warp"),
                                 "isConst": row.get("isConst"),
                                 "posQ12": row.get("posQ12"),
                                 "offRaw": row.get("offRaw")})
                elif call in ("vcUserCamTarget", "vcUserWatchTarget"):
                    am = re.search(r"\b%s\s*\((.*)\)\s*;" % call, line)
                    args = split_args(am.group(1))
                    kind = ("targetSet" if call.endswith("CamTarget")
                            else "watchSet")
                    row = _vc_user_row(kind, case if case is not None else
                                       -2, args, cite, fn)
                    site.update({"warp": row.get("warp"),
                                 "tgt": row.get("tgt"),
                                 "feed": row.get("feed")})
                elif call == "Vc_SetLookAtMatFromBoneCoord":
                    am = re.search(r"\b%s\s*\((.*)\)\s*;" % call, line)
                    args = split_args(am.group(1))
                    row = _bone_cam_row(
                        case if case is not None else -2, args,
                        vec_macros, cite, fn, None)
                    site.update({"bone": row.get("bone"),
                                 "rotRaw": row.get("rotRaw"),
                                 "isConst": row.get("isConst"),
                                 "posQ12": row.get("posQ12")})
                # Vc_UpdateLookAtPointSetAlt: the bare call — cite only
                if fn in corpus_fns:
                    site["dms"] = corpus_fns[fn]
                sites.append(site)
    totals = {
        "posSet": sum(1 for s in sites if s["call"] ==
                      "Event_CameraPositionSet"),
        "lookSet": sum(1 for s in sites if s["call"] ==
                       "Event_CameraLookAtSet"),
        "targetSet": sum(1 for s in sites if s["call"] ==
                         "vcUserCamTarget"),
        "watchSet": sum(1 for s in sites if s["call"] ==
                        "vcUserWatchTarget"),
        "boneCam": sum(1 for s in sites if s["call"] ==
                       "Vc_SetLookAtMatFromBoneCoord"),
        "lookAtPointAlt": sum(1 for s in sites if s["call"] ==
                              "Vc_UpdateLookAtPointSetAlt"),
    }
    warps = {}
    for s in sites:
        w = s.get("warp")
        if w is not None:
            key = "%s:%s" % (s["call"],
                             "true" if w == 1 else ("false" if w == 0
                                                    else "variable"))
            warps[key] = warps.get(key, 0) + 1
    return {"law": ("the A5 D5/D6 census: every driver-scripted camera "
                    "site in src/maps/ — the kinds (posSet/lookSet = the "
                    "Event_Camera wrappers events_util.c:582-713, "
                    "targetSet/watchSet = the direct vcUser* forms "
                    "vc_main.c:178-220, boneCam = Vc_SetLookAtMatFrom-"
                    "BoneCoord vc_main.c:149-162, lookAtPointAlt = "
                    "Vc_UpdateLookAtPointSetAlt vc_util.c:80-83), the "
                    "warp class (the vcUserCamTarget warp_cam_f — "
                    "true = the hard-glue, false = the scripted-blend "
                    "spring family), the case label + the Q12 constant "
                    "resolution (isConst/posQ12 — the same parsers the "
                    "driver sweep uses). `dms` = the site's fn is a "
                    "corpus DMS driver (the rows the port's walk "
                    "replays); the sites with no dms are the non-DMS "
                    "room-event scripted cutscenes — the honest tail."),
           "sites": sites, "totals": totals, "warpClasses": warps}


# ------------------------------------------------------ the extraction --
class Overlay(object):
    def __init__(self, key, decomp, rip_root):
        self.key = key                       # e.g. MAP7_S01
        low = key.lower()                    # map7_s01
        self.dir = os.path.join(decomp, "src", "maps", low)
        self.sym_usa = os.path.join(
            decomp, "configs", "USA", "maps", "sym.%s.txt" % low)
        self.syms = parse_sym_file(self.sym_usa)
        self.jap_syms = [parse_sym_file(os.path.join(
            decomp, "configs", reg, "maps", "sym.%s.txt" % low))
            for reg in ("JAP0", "JAP1", "JAP2")]
        bin_path = os.path.join(rip_root, "VIN", "%s.BIN" % key)
        self.bin = (open(bin_path, "rb").read()
                    if os.path.isfile(bin_path) else None)
        self.bin_path = bin_path if self.bin is not None else None
        self.src_cache = {}
        self.inline_arrays = {}              # name -> (values, cite)

    def src(self, fname):
        if fname not in self.src_cache:
            p = os.path.join(self.dir, fname)
            self.src_cache[fname] = (
                open(p).read() if os.path.isfile(p) else None)
        return self.src_cache[fname]

    def scan_inline_arrays(self, fname):
        """u16 ARR[] = { ... } definitions INSIDE the driver file (the
        map2_s01_2.c:171 law — the array content straight from the decomp,
        the strongest ground truth)."""
        text = self.src(fname)
        if text is None:
            return
        for m in re.finditer(
                r"^\s*u16\s+(\w+)\s*\[\s*\]\s*=\s*\{(.*?)\};",
                text, re.S | re.M):
            name, arr_body = m.group(1), m.group(2)
            start_line = text[:m.start()].count("\n") + 1
            vals = []
            for tok in arr_body.split(","):
                tok = tok.strip()
                if not tok:
                    continue
                mm = re.match(r"^0x([0-9A-Fa-f]+)$", tok)
                vals.append(int(mm.group(1), 16) if mm else int(tok))
            self.inline_arrays[name] = (
                vals, "src/maps/%s/%s:%d (in-source u16[] literal)"
                % (self.key.lower(), fname, start_line))

    def _anm_file_table(self, fn):
        """[(charaId, animFile)] from func_800E94C0/func_800E94F4's own
        SET_ANIM_FILE_IDX rows (map7_s03_3.c:8102-8140 — the verbatim
        CHARA_FILE_INFOS animFileIdx rewrites, parsed from the decomp
        bodies, NOT hand-copied)."""
        cache_key = "_anm_%s" % fn
        if cache_key in self.__dict__:
            return self.__dict__[cache_key]
        out = []
        for fname in ("map7_s03_3.c",):
            text = self.src(fname)
            if text is None:
                continue
            body = find_function(text, fn)
            if not body:
                continue
            for _lineno, line in body:
                m = re.search(r"SET_ANIM_FILE_IDX\(\s*&CHARA_FILE_INFOS"
                              r"\[\s*(\w+)\s*\]\s*,\s*(\w+)\s*\)", line)
                if m:
                    out.append({"chara": m.group(1), "file": m.group(2)})
        self.__dict__[cache_key] = out
        return out

    def anm_last_files(self):
        """the *_LAST anm-swap table (func_800E94C0)."""
        return self._anm_file_table("func_800E94C0")

    def anm_base_files(self):
        """the base-anm restore table (func_800E94F4)."""
        return self._anm_file_table("func_800E94F4")

    def read_u16s(self, va, count):
        off = va - OVERLAY_BASE
        if self.bin is None or off < 0 or off + 2 * count > len(self.bin):
            return None
        return list(struct.unpack_from("<%dH" % count, self.bin, off))

    def array_bounds(self, name):
        """(va, [(how, nbytes, cite)]) candidates for the array's length.
        (The in-source u16[] literal is handled in array_len — the
        map2_s01_2.c law wins outright there.)"""
        va, sz = sym_lookup(self.syms, name)
        if va is None and re.match(r"^D_[0-9A-Fa-f]{8}$", name):
            va = int(name[2:], 16)            # the auto-name IS the VA
        if va is None:
            return []
        bounds = []
        if sz is not None:
            bounds.append((
                "sym-size", sz,
                "configs/USA/maps/sym.%s.txt: %s = 0x%X size:0x%X" %
                (self.key.lower(), name, va, sz)))
        gap = jap_gap(self.jap_syms, name)
        if gap is not None:
            bounds.append((
                "jap-gap", gap,
                "JAP sym D_*-run gap 0x%X bytes (the USA auto-name layout; "
                "proven map7_s01 D_800E14E8 -> D_800E1500 = 0x18)" % gap))
        vals = self.read_u16s(va, 256)
        if vals:
            n = 0
            for v in vals:
                if XA_LO <= v <= XA_HI:
                    n += 1
                else:
                    break
            if n:
                bounds.append((
                    "xa-range", 2 * n,
                    "first u16 outside the gSDXATable raw range [4096,"
                    "4822] (sd_dat.c:83 gSDXATable[727]; Sfx_XaAudioNNN = "
                    "4096+NNN)"))
        return va, bounds

    def array_len(self, name):
        """(va, count, how, cite) — by PRECEDENCE (the proven laws):
        1. an in-source u16[] literal (the map2_s01_2.c:171 law);
        2. the USA sym's own size (the g_* arrays carry size:0xN — e.g.
           map4_s01 g_Cutscene_MapMsgAudioCmds = 0x800D5A1C size:0xA8 =
           84 entries: the JAP builds carry size:0x52 = 41 — the regions
           DIFFER, so the USA size is the truth for the USA BIN);
        3. the JAP0/JAP1/JAP2 symbol-run gap (the D_*-run layout — the
           decomp's D_XXXXXXXX auto-names are the USA VAs and the JAP
           builds lay the same run out: map0_s01 g_Cutscene_MapMsgAudio-
           Cmds -> D_800DE124 = +0x58 = 44 entries, matching the USA
           D_800DE124 auto-name exactly; map7_s01 D_800E14E8 ->
           D_800E1500 = +0x18 = 12);
        4. the first u16 outside the gSDXATable raw range — the WEAKEST
           bound (it UNDER-reads when an array ends with a 0/padding
           entry: map0_s01's 44th entry IS 0, map4_s01 g_Cutscene_
           MapMsgAudioCmds0's 4th entry IS 0 — that is why it is last).
        NOT the minimum: the min rule picked the under-read 43/3 for
        those two arrays — the bounds are precedence-ordered evidence,
        not co-equal candidates."""
        if name in self.inline_arrays:
            vals, cite = self.inline_arrays[name]
            va, _sz = sym_lookup(self.syms, name)
            return va, len(vals), "source-literal", cite
        r = self.array_bounds(name)
        if not r:
            return None, None, None, None
        va, bounds = r
        order = {"sym-size": 0, "jap-gap": 1, "xa-range": 2}
        how, nbytes, cite = min(bounds,
                                key=lambda b: order[b[0]])
        return va, nbytes // 2, how, cite


def parse_target(t, aliases=None):
    """'PLAYER_CHARA()' -> ('PLAYER', 0); 'NPC_CHARA(3)' -> ('NPC3', 3).
    W103-A: the storage form too — `g_SysWork.npcs` IS &NPC_CHARA(0)
    (the npcs array's base, npc.h's own typedef; the driver sites use it
    un-ref'd: map7_s02_2.c:468 `g_SysWork.npcs`, map0_s01_events.c:393
    — the sweep dropped those rows whole: NURSE1's s02 twin lost its
    NPC0 18@17, CAFE lost the Cybil NPC0 5@41).
    W134-A7 (A3 RC-5): the fn-local alias forms too — `&cybilChara` /
    `dahliaChara` / `lisaChara` / `player` resolve through the fn's own
    `#define cybilChara NPC_CHARA(0)` (map0_s01_events.c:151, with the
    `&` inside the macro at map4_s01_2.c:361) and the local pointer
    assignments (`player = &PLAYER_CHARA();` map6_s04_2.c:2348) — the
    26 SetState rows those aliases hid (CAFE 9, CHRC 5, AQSH1 5,
    AQRM-p2 3, HSPTL6 4)."""
    t = t.strip()
    if t.startswith("&"):
        t = t[1:]
    if aliases:
        # the macro/local alias — resolve to the chara form it names
        for cand in (t, "&" + t):
            if cand in aliases:
                t = aliases[cand].lstrip("&")
                break
    if t.startswith("PLAYER"):
        return "PLAYER", 0
    m = re.match(r"NPC_CHARA\(\s*(\d+)\s*\)", t)
    if m:
        n = int(m.group(1))
        return "NPC%d" % n, n
    m = re.match(r"NPC_CHARA\(\s*([A-Za-z_]\w*)\s*\)", t)
    if m:
        # the loop-variable form — the master's despawn-ALL loop
        # (map7_s03_3.c:5381-5384 `for (i...) func_800E9490(&NPC_CHARA(i))`)
        return "ALL", -2
    m = re.match(r"g_SysWork\.npcs(?:\[\s*(\d*)\s*\])?$", t)
    if m:
        n = int(m.group(1)) if m.group(1) else 0
        return "NPC%d" % n, n
    return t, -1


ALIAS_DEF = re.compile(
    r"^\s*#define\s+(\w+)\s+\&?(PLAYER_CHARA\(\)|NPC_CHARA\(\s*\d+\s*\)|"
    r"g_SysWork\.npcs)\s*$")
ALIAS_ASN = re.compile(
    r"^(\w+)\s*=\s*&?(PLAYER_CHARA\(\)|NPC_CHARA\(\s*\d+\s*\)|"
    r"g_SysWork\.npcs(?:\[\s*\d+\s*\])?)\s*;\s*$")


def collect_chara_aliases(body):
    """the fn-local chara aliases: {aliasName: 'NPC_CHARA(0)'/...}.

    Two decomp forms (W134-A7): the function-local #define macro
    (`#define cybilChara NPC_CHARA(0)` map0_s01_events.c:151; the
    ampersand can ride inside the macro — `#define cybilChara
    &NPC_CHARA(0)` map4_s01_2.c:361) and the local pointer assignment
    (`player = &PLAYER_CHARA();` map6_s04_2.c:2348 — re-assigned before
    each use, same target both times). A name assigned DIFFERENT
    targets is ambiguous — dropped (kept raw by parse_target)."""
    aliases, bad = {}, set()
    for _lineno, line in body:
        line = line.strip()
        m = ALIAS_DEF.match(line) or ALIAS_ASN.match(line)
        if not m:
            continue
        name, tgt = m.group(1), m.group(2)
        if name in aliases and aliases[name] != tgt:
            bad.add(name)
        aliases[name] = tgt
    for n in bad:
        aliases.pop(n, None)
    return aliases


EXIT_GUARD = re.compile(
    r"^if \(g_SysWork\.sysStateSteps\[0\] != (\w+)\) \{?$")


def at_exit(guard, case, enums):
    """W137: does the call sit in the case's own `if (g_SysWork.
    sysStateSteps[0] != N) { ... }` tail?  The body has just advanced the
    step, so the call runs on the tick the case is LEFT, not when it is
    entered (LAST4 case 37's SD_Call(19) after the 976->1058 timer row,
    map7_s03_3.c:6885-6888)."""
    m = EXIT_GUARD.match(guard or "")
    if not m or case is None:
        return False
    tok = m.group(1)
    n = int(tok, 0) if tok[0].isdigit() else (enums or {}).get(tok)
    return n == case


def _strip_c_comments(s):
    s = re.sub(r"/\*.*?\*/", "", s, flags=re.S)
    return re.sub(r"//.*", "", s)


def _split_top_stmts(text):
    """Split a statement sequence into TOP-LEVEL (depth-0) statements.
    A '}' that closes back to depth 0 ends its statement, so `} break;`
    splits into two (the W152 analyzer's law)."""
    stmts = []
    depth = 0
    cur = ""
    for c in text:
        if c in "{([":
            depth += 1
        elif c in "})]":
            depth -= 1
            cur += c
            if depth == 0 and c == "}":
                if cur.strip():
                    stmts.append(cur.strip())
                cur = ""
            continue
        if c == ";" and depth == 0:
            if cur.strip():
                stmts.append(cur.strip())
            cur = ""
        else:
            cur += c
    if cur.strip():
        stmts.append(cur.strip())
    return stmts


def _all_term_block(block):
    """True when EVERY top-level statement of the block terminates the
    enclosing case (break/return/goto, or an if whose paths all do)."""
    sts = _split_top_stmts(_strip_c_comments(block))
    if not sts:
        return False
    for st in sts:
        if re.match(r"^(break|return|goto)\b", st):
            continue
        if st.startswith("if"):
            if _stmt_terminates(st) is not True:
                return False
        else:
            return False
    return True


def _stmt_terminates(s):
    """True = the statement unconditionally ends the case's control flow;
    None = SOME path does (a conditional break); False = ordinary."""
    if re.match(r"^(break|return|goto)\b", s):
        return True
    if s.startswith("if"):
        j = s.index("(")
        d = 0
        for k in range(j, len(s)):
            if s[k] == "(":
                d += 1
            elif s[k] == ")":
                d -= 1
                if d == 0:
                    break
        rest = s[k + 1:].strip()
        if rest.startswith("{"):
            d2 = 0
            for k2 in range(len(rest)):
                if rest[k2] == "{":
                    d2 += 1
                elif rest[k2] == "}":
                    d2 -= 1
                    if d2 == 0:
                        break
            then = rest[1:k2]
            after = rest[k2 + 1:].strip()
        else:
            if " else " in rest:
                idx = rest.index(" else ")
                then = rest[:idx]
                after = rest[idx + 5:].strip()
            else:
                then = rest
                after = ""
        tt = _all_term_block(then) if then.strip() else False
        if after:
            if after.startswith("{"):
                d2 = 0
                for k2 in range(len(after)):
                    if after[k2] == "{":
                        d2 += 1
                    elif after[k2] == "}":
                        d2 -= 1
                        if d2 == 0:
                            break
                els = after[1:k2]
                after2 = after[k2 + 1:].strip()
            else:
                els = after
                after2 = ""
            et = _all_term_block(els) if els.strip() else False
            if tt and et and not after2.strip():
                return True
            if (not tt) and (not et) and not after2.strip():
                return False
            return None
        else:
            if tt:
                return None
            return False
    return False


def _run_verdict(stmts):
    """'fall' (control reaches the next case label) / 'break' (it ends) /
    'cond' (partial) / None (an empty stacked-label run — inherits)."""
    if not stmts:
        return None
    cond = False
    for s in stmts:
        if not s:
            continue
        t = _stmt_terminates(s)
        if t is True:
            return "break"
        if t is None:
            cond = True
    return "cond" if cond else "fall"


def compute_case_falls(ov, fname, fn, enums):
    """W152: THE CASE-CONTROL-FLOW VERDICT — the engine runs the driver's
    switch ONCE per tick (game_sys_states.c:806-814); whether the NEXT
    case body runs within the SAME tick is pure C control flow: a body
    that reaches its next case label FALLS THROUGH (map6_s04_2.c:2477-2484
    case 0 -> case 1), one that hits break/return/goto ENDS the tick
    (map6_s04_2.c:2531-2535 case 9's own break).  Returns one row per
    case step: {"step", "falls" (1/0), "cite"} — the walk consults it
    after every advance instead of the W136-T2 msg-liveness heuristic.

    Verdicts: the runs come from sweep_cases (the extractor's own
    switch-stack attribution); a run's statements are analyzed for the
    first terminating statement; an EMPTY run (a stacked `case 10:`
    label) inherits the next run's verdict (the shared body); a step
    with several runs takes the LAST (the control leaves the switch
    there — the CAFE re-switch pattern, map0_s01_events.c:229-250).
    'cond' (the corpus's single site: NURSE2 case 14's audio-gated
    `if (streaming != None) break; inc`, map7_s01_2.c:500-505) falls
    when its gated advance fires."""
    text = ov.src(fname)
    if text is None:
        return []
    body = find_function(text, fn)
    if not body:
        return []
    body = join_multiline_calls(body)
    local = dict(enums)
    local.update(parse_enums(text))
    body_enums = parse_enums("\n".join(l for _, l in body))
    if body_enums:
        local.update(body_enums)
    runs = []                       # [step, [(ln, line)]]
    for swept in sweep_cases(body, local):
        ln, line, step = swept[0], swept[1], swept[2]
        if step is None:
            continue
        if runs and runs[-1][0] == step:
            runs[-1][1].append((ln, line))
        else:
            runs.append([step, [(ln, line)]])
    verdicts = []
    for _step, lns in runs:
        # T2-A (the central-defect repair): strip the comments PER LINE
        # BEFORE joining — the old strip-after-join let a mid-case `//
        # @bugfix?` line eat EVERYTHING after it, INCLUDING the trailing
        # `break;` (map7_s03_3.c:6851 `#if VERSION_EQUAL_OR_NEWER(JAP1)
        # // @bugfix?` eating case 33's break at :6856; :6891-6893 the
        # same at case 38's :6907) — 39 rows shipped falls:1 while the
        # engine breaks. Also DROP the preprocessor directive lines (#
        # if/#endif — the version-gated sites): a directive is not a C
        # statement, and the joined `#if ...` token would read as an
        # ordinary statement that never terminates the case; the guarded
        # calls themselves stay (they are not break/return/goto — the
        # verdict is control flow, the calls are not).
        t = " ".join(_strip_c_comments(l) for _, l in lns
                     if not l.strip().startswith("#"))
        t = re.sub(r"(?:}\s*)?case\s+[^:]+:", "", t)
        t = re.sub(r"(?:}\s*)?default\s*:", "", t)
        verdicts.append(_run_verdict(_split_top_stmts(t)))
    for i in range(len(runs) - 1, -1, -1):
        if verdicts[i] is None:     # the stacked label: the shared body
            verdicts[i] = verdicts[i + 1] if i + 1 < len(verdicts) \
                else "break"
    out = {}
    order = []
    cites = {}
    for (step, lns), v in zip(runs, verdicts):
        if step not in out:
            order.append(step)
        out[step] = v               # the LAST run wins
        cites[step] = lns[0][0] if lns else 0
    rows = []
    for step in order:
        v = out[step]
        rows.append({
            "step": step,
            "falls": 0 if v == "break" else 1,
            "cite": "%s:%d (%s, case %s)" % (
                fname, cites[step], fn, step)})
    return rows


def sweep_hum_loop(body, fname, fn):
    """W201 (hum): THE SAUCER-HUM FAMILY — the five Channeling-Stone
    drivers' looping Sfx_Unk1467 hum (the ENBAN saucers' engine drone),
    driven per-tick by Sd_SfxAttributesUpdate (sd_call.c:502-583).

    The engine law (every line re-read live at extraction time):
      key-on      SD_Call(Sfx_Unk1467) (map1_s03.c:1485, map4_s05.c:366,
                  map5_s01.c:836, map6_s01_2.c:729, map6_s02_2.c:430 —
                  already carried by sfxCalls[]) then the INITIAL
                  attenuation update (Sd_SfxAttributesUpdate(1467, 0,
                  Q8_CLAMPED(1.0f) | 255, 0) — attenuation 255 = SILENT,
                  the fade-in start point).
      envelope    steps 1..9 (steps[0] > 0): vol += dt*Q12(0.25f),
                  cap Q12(0.9961f)=4080; the fade branch: UFO1-4
                  steps[0] >= 10, UFO5 steps[0] == 11 || == 13:
                  vol -= dt*Q12(0.5f), floor 0; the update passes
                  ~(vol >> 4) — the u8 one's complement of the natural
                  Q8 volume (att 0 = FULL, 255 = SILENT).
      wobble      the per-driver pitch composition (sin/cos of the
                  D_800xxxxx timer, >> 9 or >> 8) — see the forms below.
      key-off     Sd_SfxStop(Sfx_Unk1467) in the default clause —
                  PRESENT for UFO1 (:1573) / UFO3 (map5_s01.c:1036) /
                  UFO4 (map6_s01_2.c:849) / UFO5's non-469 default
                  (map6_s02_2.c:567); ABSENT for UFO2 (map4_s05.c:475-489
                  — the hum fades to register 0 and the voice leaks
                  SILENTLY, the engine's own law) and UFO5's EventFlag_469
                  default (:554-558).

    STRICT VERIFICATION: every composite (the key-on pair, both envelope
    branches with their exact rates/caps, the wobble form, the timer
    advance position) must match the corpus law exactly — any deviation
    is a LOUD skip (no row emitted; never an unverified row)."""
    HUM_SFX = "Sfx_Unk1467"
    if not any("SD_Call(%s)" % HUM_SFX in l for _, l in body):
        return None                       # not a saucer-hum driver
    text_lines = [l for _, l in body]
    joined = "\n".join(text_lines)
    row = {"kind": "humLoop", "sfxId": 1467, "sfxEnum": HUM_SFX,
           "step": 0, "initAtt": 255,
           "rampUpRateQ12": 1024, "rampUpCapQ12": 4080,
           "rampDownRateQ12": 2048}
    sites = []
    # -- 1. the key-on + the INITIAL attenuation update (<= 3 lines apart)
    ko = None
    for i, l in enumerate(text_lines):
        if "SD_Call(%s)" % HUM_SFX in l:
            ko = i
            break
    if ko is None:                        # unreachable (guard above)
        return None
    sites.append("%s:%d (%s, the SD_Call key-on)" % (fname, body[ko][0], fn))
    init = None
    for j in range(ko + 1, min(ko + 4, len(text_lines))):
        if "Sd_SfxAttributesUpdate(%s" % HUM_SFX in text_lines[j]:
            m = re.search(r"Sd_SfxAttributesUpdate\(\s*%s\s*,\s*0\s*,"
                          r"\s*(Q8_CLAMPED\(1\.0f\)|255)\s*,\s*0\s*\)"
                          % HUM_SFX, text_lines[j])
            if not m:
                print("[W201] hum initial-update form deviates at %s:%d "
                      "— skipped" % (fname, body[j][0]))
                return None
            init = j
            break
    if init is None:
        print("[W201] hum key-on at %s:%d has no initial attenuation "
              "update — skipped" % (fname, body[ko][0]))
        return None
    sites.append("%s:%d (%s, the initial attenuation 255 = the "
                 "fade-in start)" % (fname, body[init][0], fn))
    # -- 2. the fade-out branch guard: >= 10 (UFO1-4) or == 11 || == 13
    #    (UFO5, map6_s02_2.c:391)
    if re.search(r"sysStateSteps\[0\]\s*==\s*11\s*\|\|\s*"
                 r"g_SysWork\.sysStateSteps\[0\]\s*==\s*13", joined):
        row["fadeForm"] = "eq11eq13"
    elif re.search(r"sysStateSteps\[0\]\s*>=\s*10", joined):
        row["fadeForm"] = "ge10"
    else:
        print("[W201] hum fade-branch guard deviates in %s:%s — skipped"
              % (fname, fn))
        return None
    # -- 3. the two envelope branches + their exact rates/caps
    #    (UFO4's map6_s01_2.c:706/715 carries the ~Q12_TO_Q8(var) form —
    #    the Q12>>4 fold written as the macro, fixed_point.h:399-400)
    env_sites = [(i, l) for i, l in enumerate(text_lines)
                 if re.search(r"Sd_SfxAttributesUpdate\(\s*%s\s*,\s*0"
                              r"\s*,\s*~(?:\(|Q12_TO_Q8\()" % HUM_SFX, l)]
    if len(env_sites) != 2:
        print("[W201] hum envelope site count %d != 2 in %s:%s — skipped"
              % (len(env_sites), fname, fn))
        return None
    vm = re.search(r"Sd_SfxAttributesUpdate\(\s*%s\s*,\s*0\s*,"
                   r"\s*~(?:\(\s*(\w+)\s*>>\s*4|Q12_TO_Q8\((\w+)\))"
                   % HUM_SFX, env_sites[0][1])
    if not vm:
        print("[W201] hum envelope vol form unrecognized in %s:%s "
              "— skipped" % (fname, fn))
        return None
    volvar = vm.group(1) or vm.group(2)
    for i, l in env_sites:
        # the branch label: the volvar's own advance (the -= of the fade
        # branch / the += of the ramp-in) sits within the enclosing block
        is_fade = False
        for j in range(max(0, i - 8), i):
            if re.search(r"%s\s*-=" % volvar, text_lines[j]):
                is_fade = True
                break
            if re.search(r"%s\s*\+=" % volvar, text_lines[j]):
                break
        sites.append("%s:%d (%s, the %s branch)"
                     % (fname, body[i][0], fn,
                        "fade-out" if is_fade else "ramp-in"))
    # the advance lines for volvar (the <= / += with the exact rates;
    # the Q12_MULT / Q12_MULT_PRECISE / Q12_MULT_FLOAT_PRECISE spellings
    # all carry the same Q12 constant)
    dn = re.search(r"%s\s*-=\s*Q12_MULT(?:_PRECISE|_FLOAT_PRECISE)?"
                   r"\(\s*g_DeltaTime"
                   r"\s*,\s*(?:Q12\(0\.5f\)|0\.5f)\s*\)" % volvar,
                   joined)
    up = re.search(r"%s\s*\+=\s*Q12_MULT(?:_PRECISE|_FLOAT_PRECISE)?"
                   r"\(\s*g_DeltaTime"
                   r"\s*,\s*(?:Q12\(0\.25f\)|0\.25f)\s*\)" % volvar,
                   joined)
    cap = re.search(r"%s\s*>\s*(?:Q12\(0\.9961f\)|4080)" % volvar, joined)
    if not (dn and up and cap):
        print("[W201] hum envelope rate/cap deviates in %s:%s "
              "(dn %s, up %s, cap %s) — skipped"
              % (fname, fn, bool(dn), bool(up), bool(cap)))
        return None
    # -- 4. the wobble form (the pitch composition at the fn head)
    if "Math_Cos(Math_Sin(tmp1 * 2))" in joined:
        row["wobble"] = "ufo1"             # map1_s03.c:1448-1450, >> 9
        row["timerPhase"] = 1              # the += at the FN END (:1577)
        row["doubleDt"] = 0
    elif "Math_Cos(Math_Cos(tmp1))" in joined:
        row["wobble"] = "ufo2"             # map4_s05.c:322-330, >> 9
        row["timerPhase"] = 0              # the += BEFORE the if-chain
        row["doubleDt"] = 0
    elif "Math_Sin(Math_Cos(tmp0 >> 4))" in joined:
        row["wobble"] = "ufo3"             # map5_s01.c:797-804, >> 8
        row["timerPhase"] = 0
        row["doubleDt"] = 0
    elif "pitchDiv512" in joined:
        row["wobble"] = "ufo5"             # map6_s02_2.c:378-385, >> 9
        row["timerPhase"] = 0
        row["doubleDt"] = 1                # the DOUBLE += dt (:386-387)
    elif re.search(r"Sd_SfxAttributesUpdate\(\s*%s\s*,\s*0\s*,\s*"
                   r"~Q12_TO_Q8" % HUM_SFX, joined):
        row["wobble"] = "ufo4"             # map6_s01_2.c:692-715: the
        row["timerPhase"] = 0              # pitch math is DEAD CODE (the
        row["doubleDt"] = 0                # results discarded) — pitch 0
    else:
        print("[W201] hum wobble form unrecognized in %s:%s — skipped"
              % (fname, fn))
        return None
    # -- 5. the key-off (the default clause's Sd_SfxStop)
    row["keyOff"] = 1 if re.search(r"Sd_SfxStop\(\s*%s\s*\)" % HUM_SFX,
                                   joined) else 0
    if row["keyOff"]:
        for i, l in enumerate(text_lines):
            if "Sd_SfxStop(%s)" % HUM_SFX in l:
                sites.append("%s:%d (%s, the key-off)"
                             % (fname, body[i][0], fn))
                break
    row["sites"] = sites
    return row


def sweep_driver(ov, fname, fn, enums, sfx_enum, vib_enum=None,
                 state_res=None,
                 sub_driver_fns=None, chain_mode=False):
    """walk one driver fn; returns (site rows, audioIdx resets, error).

    W134-A7: `state_res` re-targets the case attribution (the master-
    chain fns switch on D_800F4805, not sysStateSteps — pass
    (OUTER_STATE_EXPR,)); `sub_driver_fns` is the file's step-machine fn
    universe for the sub-driver dispatch-call rows (gap 1); `chain_mode`
    relaxes the guarded-timerSet exclusion (the master's case-8 vial-
    guarded g_Cutscene_Timer = Q12(670)/Q12(68) boss-pose writes,
    map7_s03_3.c:5429/:5467 — the boss spawn's DMS pose rows)."""
    text = ov.src(fname)
    if text is None:
        return None, None, "source file missing: %s" % os.path.join(
            ov.dir, fname)
    body = find_function(text, fn)
    if not body:
        return None, None, "function %s not found in %s" % (fn, fname)
    # W135-A2: the multi-line camera calls joined to single lines (the
    # patterns see the whole call; the case walk is unaffected — the
    # swallowed lines are pure call args, no braces/case/if tokens)
    body = join_multiline_calls(body)
    local = dict(enums)
    local.update(parse_enums(text))      # the fn-local typedefs too
    # W135-A1: the FN-SCOPED typedefs take the FINAL precedence — the
    # file-wide parse above collects EVERY fn's local enums, so a
    # same-name token (EventState_Skip) resolves to the LAST fn's value
    # (map4_s01_2.c: SQSU's = 14 shadowing AQSH1's 43 / AQRM's 10+30;
    # map6_s04_2.c's later typedefs shadowing PARK's = 3). The fn's own
    # body is the engine's scope — its typedef WINS (the decomp's own
    # C scoping law). The re-parse over the body alone is idempotent
    # for the tokens the fn does not shadow.
    body_enums = parse_enums("\n".join(l for _, l in body))
    if body_enums:
        local.update(body_enums)

    # W135-A2: the fn-local VECTOR3 component assignments (the &local
    # Event_Camera*Set form resolves through them) + the fn-local
    # `#define NAME Q12_VECTOR3(...)` macros (UFO4's UNK_POS)
    vec_locals = collect_vec_locals(body)
    vec_macros = collect_macro_vec3(text)
    rows = []
    resets = {}          # audioIdx var -> the `= 0` reset cite
    # W135-A1: THE SKIP GATE pass — the pre-switch Pad_ButtonClickedBind
    # (skip) blocks, with the enum tokens resolved through the FN-SCOPED
    # typedefs (the body_enums above — the file-global parse_enums picks
    # the LAST same-name enum in the file: PARK's fn-local
    # EventState_Skip = 3 lost to map6_s04_2.c's later = 28; the pass
    # carries the engine's own window). The cite lands here (the overlay
    # scope is this fn's).
    for r in sweep_skip_gates(body, body_enums, fn):
        r["cite"] = "src/maps/%s/%s:%d (%s, pre-switch)" % (
            ov.key.lower(), fname, r["line"], fn)
        rows.append(r)
    # W134-A7: the fn-local chara aliases (cybilChara/dahliaChara/
    # lisaChara macros + `player` pointer assignments) — the widened
    # target patterns resolve through this map (A3 RC-5's 26 rows).
    aliases = collect_chara_aliases(body)
    # W127: the audio-gated steps (a step with an audioGate row) — the
    # stepInc markers found in those cases are GATED increments in the
    # engine (the audio gate owns the advance); the sweep still emits
    # them (the corpus data), the flag lets the consumer suppress them.
    audio_gate_steps = set()
    # W148: the timer_C6 clamp map — every `if (NPC_CHARA(n).timer_C6
    # > Q12(x))` test in the fn body, with the block's INNER cap sets
    # (HALLWAY's block caps BOTH slots inside the one test). Keyed by
    # npc; the growth rows attach the nearest following test (the
    # verbatim block shape: `+= ...; if (...) { = Q12(x); }`).
    # W189: the block ALSO records whether it carries
    # SysWork_StateStepReset() (HALLWAY case 10 — the cap-gated END:
    # map7_s02_2.c:2197-2203, the reset sits 5 lines past the test) and
    # its own TEST npc (the engine reads ONLY the test slot's value —
    # the reset flag attaches to THAT slot's ramp row alone).
    timer_c6_clamps = {}
    timer_c6_inner_lines = set()
    timer_c6_reset_lines = set()
    # W179 (AQRM fire audit): the per-case fire-mode map (the case body's
    # sharedData_800D8568_1_s05.field_1 write, consumed by the same case's
    # emitter-start call) + the pending kill-loop head (the two-line
    # all-slot clear, fireKillHead here + the body line at the handler).
    fire_mode_by_case = {}
    fire_kill_pending = None

    # W197 (vfxwire): the smoke follow-state (the engine's D_800EBB7C
    # map-global, bss-zeroed: 0 = the MSB/Cybil back bone + SVECTOR(0,
    # 0xFFD7, -21) Q8, 1 = the ICU/parasite bone + SVECTOR(0, 0xFFF2, 20)
    # Q8, map6_s04_2.c:3996-4007). Source order carries it: a stage-2
    # re-anchor targets the LAST stage-0/1 bone. The offsets are carried
    # at Q12 (the engine's Q8 bone-local gte product * 16, :4015-4027).
    smoke_follow = ["MSB", (0, -656, -336)]

    # W199 (the UFO spawn audit): the loop heads of the fn with their
    # brace SCOPE (the emitter count of the loop-form spawn sites) --
    # ARRAY_SIZE(SYM) resolves through the decomp headers' extern
    # array declarations (D_800D4174[5], map6_s01.h:42; UFO5's loops
    # carry the literal 15, map6_s02_2.c:471 -- D_800D3B78[] is
    # declared UNSIZED, map6_s02.h:60, the literal is the only source).
    # Each head's scope closes at its matching brace, so the handler
    # resolves the ENCLOSING loop of every spawn call exactly.
    ufo_loop_scopes = []      # [head_line, end_line, count, sym]
    _us = array_sizes(os.path.abspath(os.path.join(
        ov.dir, "..", "..", "..")))
    for _hl, _l in body:
        _mh = CALL_PATTERNS["ufoLoopHead"].search(_l)
        if not _mh:
            continue
        _sym = _mh.group(1)
        _n = int(_mh.group(2)) if _mh.group(2) else _us.get(_sym, 0)
        _depth = _l.count("{") - _l.count("}")
        _el = _hl
        for _jl, _jl_line in body:
            if _jl < _hl:
                continue
            _depth += _jl_line.count("{") - _jl_line.count("}")
            if _jl > _hl and _depth <= 0:
                _el = _jl
                break
        ufo_loop_scopes.append([_hl, _el, _n, _sym])

    for bl, l in body:
        mc = CALL_PATTERNS["timerC6Clamp"].search(l)
        if mc:
            npc = int(mc.group(1))
            lit = mc.group(3)
            q = 0 if lit == "0" else int(round(
                float(lit[4:-2] if lit.startswith("Q12(") else lit)
                * 4096.0))
            # the block's inner cap sets (the next ~3 lines; W189: the
            # window widened to bl+6 for the trailing SysWork_StateStepReset
            # — HALLWAY's sits at bl+5, one past the old bl+4 cut, and the
            # `}` break still bounds the scan)
            inner = {npc}
            has_reset = False
            for (il, iln) in body:
                if il <= bl:
                    continue
                if il > bl + 6:
                    break
                if iln.strip() == "}":
                    break
                ms = CALL_PATTERNS["timerC6ClampSet"].search(iln)
                if ms:
                    inner.add(int(ms.group(1)))
                    timer_c6_inner_lines.add(il)
                    continue
                if CALL_PATTERNS["stepReset"].search(iln):
                    has_reset = True
                    timer_c6_reset_lines.add(il)
            timer_c6_clamps.setdefault(npc, []).append(
                (bl, mc.group(2), q, inner, has_reset, npc))
    def timer_c6_inner(lno):
        return lno in timer_c6_inner_lines
    def timer_c6_reset_gate(lno):
        """W189: is THIS SysWork_StateStepReset() line the tail of a
        timer_C6 cap block? (HALLWAY case 10 — the reset fires only when
        the cap crosses, so the walk must HOLD the step and let the ramp
        run instead of treating it as the case-entry END.)"""
        return lno in timer_c6_reset_lines
    # W181 (S6): the blood context -- the case body's `pos` local build
    # (the LAST3 NPC0 offsets, map7_s03_3.c:6463-6465) and the re-fire
    # accumulator gate (:6459) -- pre-scanned so the direct-call handler
    # can resolve the site's own semantics.
    blood_pos_off = {}
    blood_repeat_gate = None
    blood_clear_pending = None
    for bl, l in body:
        mb = CALL_PATTERNS["bloodPosBuild"].search(l)
        if mb:
            blood_pos_off[mb.group(1)] = float(mb.group(2))
        mg = CALL_PATTERNS["bloodRepeatGate"].search(l)
        if mg:
            blood_repeat_gate = float(mg.group(1))
    # W197-LIGHT (lightSets audit): the sharedData literal map (the
    # AQRM fn2 case-0 form — the case body writes
    # sharedData_800D8568_1_s05.field_20 = 0xB04B0 / field_24 = 0x132CE
    # at map4_s01_2.c:839-840, then the :850 Math_Vector3Set reads them)
    # — a LINE-ORDERED pending list the main loop drains as it passes
    # each write, so the resolution sees exactly the writes the engine
    # has run at the read's own line. Plus the per-case lightSet
    # partials (the pos/rot halves), and the AMUSE1 orbit-block scan.
    ls_shared_pending = []
    ls_shared_fields = {}
    ls_partials = {}
    _shared_w = re.compile(
        r"^(sharedData_\w+\.field_\w+)\s*=\s*"
        r"(-?0x[0-9A-Fa-f]+|-?\d+)\s*;")
    for bl, l in body:
        ms = _shared_w.match(l.strip())
        if ms:
            ls_shared_pending.append(
                (bl, ms.group(1), int(ms.group(2), 0)))
    ls_shared_idx = 0
    # the ORBIT block (the AMUSE1 finale — the post-switch steps 22..27
    # orbit whose pose rides D_800ED5B6, map6_s04_2.c:2685-2698). ONE
    # corpus site: a second match anywhere is the loud reject.
    orbit_row = None
    # W201: STRIPPED lines — the multi-line Math_Vector3Set's joints run
    # one space (the WIP's unstripped join ran the indent between the
    # wrapped arg lists, so the single-space pattern never matched)
    _fn_text = " ".join(l.strip() for _, l in body)
    _mo = LIGHT_ORBIT_BLOCK.search(_fn_text)
    if _mo:
        orbit_row = {
            "kind": "lightOrbit", "step": int(_mo.group(1)),
            "stepLo": int(_mo.group(1)), "stepHi": int(_mo.group(2)),
            "angleVar": _mo.group(3),
            "phaseQ12": q12_of(_mo.group(4)),
            "radiusQ12": q12_of(_mo.group(5)),
            "cxQ12": q12_of(_mo.group(6)),
            "cyQ12": q12_of(_mo.group(7)),
            "czQ12": q12_of(_mo.group(8)),
            "rotXQ12": q12_of(float(_mo.group(9)) / 360.0),
            "rotYOffQ12": q12_of(float(_mo.group(10)) / 360.0),
            "rotZQ12": q12_of(float(_mo.group(11)) / 360.0),
            "cite": None, "fn": fn}
        for bl, l in body:
            if ("Math_Vector3Set(&g_SysWork.lightPosition, "
                    "FP_FROM(Math_Sin(%s" % _mo.group(3)) in l:
                # W201: POST-switch — the block sits AFTER the switch's
                # closing brace (map6_s04_2.c:2670, the steps 22..27 gate
                # reads the case body's own increment); the WIP mislabeled
                # it "pre-switch"
                orbit_row["cite"] = "src/maps/%s/%s:%d (%s, post-switch)" \
                    % (ov.key.lower(), fname, bl, fn)
                break
        if orbit_row["cite"] is None:
            orbit_row["cite"] = "src/maps/%s/%s (%s, post-switch)" % (
                ov.key.lower(), fname, fn)
        if LIGHT_ORBIT_BLOCK.search(_fn_text, _mo.end()):
            raise SystemExit(
                "gen_driver_semantics: %s carries a SECOND light-orbit "
                "block — the one-row form needs the engine's own "
                "single-site law" % fn)
    for lineno, line, case, guard in sweep_cases(
            body, local,
            state_res=state_res or (STATE_STEP_EXPR,)):
        step = step_label(case)
        if case == -1:
            stepc = "default"
        elif case is None:
            stepc = "pre-switch"
        elif case == -3:
            stepc = "case <symbolic>"
        else:
            stepc = "case %d" % case
        cite = "src/maps/%s/%s:%d (%s, %s)" % (
            ov.key.lower(), fname, lineno, fn, stepc)
        # W197-LIGHT: drain the sharedData writes this fn has run so far
        # (the line-ordered pending — the read at :850 sees :839-840)
        while (ls_shared_idx < len(ls_shared_pending) and
                ls_shared_pending[ls_shared_idx][0] <= lineno):
            _f, _v = ls_shared_pending[ls_shared_idx][1:3]
            ls_shared_fields[_f] = _v
            ls_shared_idx += 1

        m = CALL_PATTERNS["msg"].search(line)
        if m:
            idx_lit, ivar, arr = m.group(1).strip(), m.group(2), m.group(3)
            idx = None
            mm = re.match(r"^MAP_MSG\(\s*([\w]+)\s*\)$", idx_lit)
            if mm:                              # USA: identity (law 5)
                try:
                    idx = int(mm.group(1), 0)
                except ValueError:
                    idx = None
            else:
                try:
                    idx = int(idx_lit, 0)
                except ValueError:
                    idx = None
            # W161-F3: the timer-guarded message — map6_s04_2.c:2581-2583
            # `Event_CutsceneTimerAdvance(...); if (g_Cutscene_Timer >=
            # Q12(219.0f)) Event_DisplayMapMsgWithAudio(17, ...)`. The
            # guard is evaluated AFTER the same tick's timer advance, so
            # the walk holds the message until the post-advance timer
            # reaches the guard (the >= is the message's own test; the
            # fade guard above is strict >).
            mrow = {"kind": "msg", "step": step, "msgIdx": idx,
                    "audioIdxVar": ivar, "audioArr": arr,
                    "cite": cite, "fn": fn}
            if guard and "g_Cutscene_Timer" in guard:
                mtg = re.search(r"g_Cutscene_Timer\s*>=\s*Q12\(([\d.]+)", guard)
                if mtg:
                    mrow["timerGuardQ12"] = int(round(float(mtg.group(1)) * 4096.0))
                    mrow["timerGe"] = True
            rows.append(mrow)
            continue
        m = CALL_PATTERNS["msgPlain"].search(line)
        if m:
            # Event_DisplayMapMsg(hasSelection, mapMsgIdx, ...) — the
            # SAME message gate (events_util.c:185) without the audioCmds
            # walk; emitted as a msgs[] row with audioCmds: [] so every
            # driver's message-gating is in the embed (LOCKER/PARK's
            # CybilDeath carry these).
            idx_lit = m.group(2).strip()
            idx = None
            mm = re.match(r"^MAP_MSG\(\s*([\w]+)\s*\)$", idx_lit)
            if mm:
                try:
                    idx = int(mm.group(1), 0)
                except ValueError:
                    idx = None
            else:
                try:
                    idx = int(idx_lit, 0)
                except ValueError:
                    idx = None
            rows.append({"kind": "msgPlain", "step": step,
                         "msgIdx": idx, "audioIdxVar": None,
                         "audioArr": None, "plain": True,
                         "cite": cite, "fn": fn})
            continue
        m = CALL_PATTERNS["setstate"].search(line)
        if m:
            tgt, state = m.group(1), m.group(2)
            tname, slot = parse_target(tgt, aliases)
            try:
                state = int(state, 0)
            except ValueError:
                pass
            row = {"kind": "charaState", "step": step,
                   "target": tname, "state": state, "cite": cite,
                   "fn": fn}
            if slot < 0:          # an unresolved target — keep it raw
                row["targetRaw"] = tgt
            if at_exit(guard, case, enums):
                row["atExit"] = True
            # W175: the Player_AnimPlaybackStateGet() transition gate
            # (func_800E4714 case 3, map7_s03_3.c:5889-5896 — the corpus'
            # ONE site): the SetState fires only when the player's
            # playback transitions Active->End (`playbackState ==
            # AnimPlaybackState_End && g_Cutscene_PrevPlayerPlaybackState
            # == AnimPlaybackState_Active`, the one-shot Prev latch armed
            # at case 0 :5864), NOT at the case's entry.
            if (guard and "AnimPlaybackState_End" in guard and
                    "PrevPlayerPlaybackState" in guard and
                    "AnimPlaybackState_Active" in guard):
                row["playbackGate"] = 1
            rows.append(row)
            continue
        m = CALL_PATTERNS["spawn"].search(line)
        if m:
            args = split_args(m.group(1))
            row = {"kind": "spawn", "step": step, "cite": cite, "fn": fn}
            keys = ["chara", "spawnFlags", "x", "z", "angle", "stateStep"]
            for k, a in zip(keys, args):
                v, q, raw = parse_lit(a)
                if k in ("x", "z", "angle"):
                    # q19_12 / q3_12 quantities — the Q12 int (fixed_point.h)
                    row[k] = q if q is not None else raw
                    row[k + "Raw"] = raw
                elif k in ("spawnFlags", "stateStep"):
                    # plain ints (not fixed-point)
                    row[k] = q if q is not None else raw
                else:
                    row[k] = a
            rows.append(row)
            continue
        m = CALL_PATTERNS["load"].search(line)
        if m:
            args = split_args(m.group(1))
            row = {"kind": "load", "step": step, "cite": cite, "fn": fn}
            keys = ["modelIdx", "chara", "boneCoords", "forceFree",
                    "lmHdr", "tex"]
            # W155: Chara_Load's 1st and 4th arguments are PLAIN ints —
            #   bool Chara_Load(s32 modelIdx, s8 charaId,
            #                   GsCOORDINATE2* boneCoords, s8 forceFree,
            #                   s_LmHeader* lmHdr, s_FsImageDesc* tex)
            # (include/bodyprog/chara/spawn.h:29-31).  parse_lit's `v` is
            # the Q12 FLOAT twin — for a BARE int literal it returns
            # int/4096 (its own docstring: "a bare int literal is already
            # in q19_12 units"), so the old `row[k] = v` shipped
            # modelIdx 1 as 0.000244140625 and forceFree 4 as
            # 0.0009765625 (13 of the 32 corpus load rows, e.g.
            # map1_s01/map1_s01.c:858 Chara_Load(2, Chara_Cat, ..., 4, ...)).
            # The two integer args must take `q` (the int), exactly as the
            # `spawn` row builder already does for spawnFlags/stateStep.
            # charaId/lmHdr/tex are enums + pointers -> parse_lit yields
            # (None, None, raw) and keep the verbatim source token.
            for k, a in zip(keys, args):
                v, q, raw = parse_lit(a)
                if k in ("modelIdx", "forceFree"):
                    row[k] = q if q is not None else raw
                else:
                    row[k] = v if v is not None else raw
            rows.append(row)
            continue
        m = CALL_PATTERNS["fsimg"].search(line)
        if m:
            args = split_args(m.group(1))
            rows.append({"kind": "fsimage", "step": step,
                         "chara": args[1] if len(args) > 1 else None,
                         "modelIdx": args[2] if len(args) > 2 else None,
                         "cite": cite, "fn": fn})
            continue
        m = CALL_PATTERNS["wait"].search(line)
        if m:
            lit, incsub = m.group(1), m.group(2)
            v, q, raw = parse_lit(lit)
            rows.append({"kind": "wait", "step": step,
                         "seconds": q if q is not None else raw,
                         "secondsF": v, "incSubStep": incsub == "true",
                         "raw": raw, "cite": cite, "fn": fn})
            continue
        m = CALL_PATTERNS["sd"].search(line)
        if m:
            tok = m.group(1)
            sfx, enum = None, None
            mm = re.match(r"^Sfx_XaAudio(\d+)$", tok)
            if mm:
                sfx = 4096 + int(mm.group(1))      # sfx_ids.h law
                enum = tok
            elif tok in sfx_enum:
                sfx = sfx_enum[tok]
                enum = tok
            else:
                try:
                    sfx = int(tok, 0)
                except ValueError:
                    sfx = tok
            row = {"kind": "sfxCall", "step": step, "sfxId": sfx,
                   "sfxEnum": enum, "cite": cite, "fn": fn}
            if at_exit(guard, case, enums):
                row["atExit"] = True
            _attach_sfx_timer(row, guard)
            rows.append(row)
            continue
        # W157: Sd_SfxStop(id) — the stop twin of the sd row above
        # (sd_call.c:658-660). Same id resolution; form "stop".
        m = CALL_PATTERNS["sfxStop"].search(line)
        if m:
            tok = m.group(1)
            sfx, enum = None, None
            mm = re.match(r"^Sfx_XaAudio(\d+)$", tok)
            if mm:
                sfx = 4096 + int(mm.group(1))
                enum = tok
            elif tok in sfx_enum:
                sfx = sfx_enum[tok]
                enum = tok
            else:
                try:
                    sfx = int(tok, 0)
                except ValueError:
                    sfx = tok
            _stop = {"kind": "sfxCall", "step": step, "sfxId": sfx,
                     "sfxEnum": enum, "form": "stop",
                     "cite": cite, "fn": fn}
            rows.append(_attach_sfx_timer(_stop, guard))
            continue
        # W157: Sfx_WithFlagsPlay(id, NULL, full-vol, Mono|NoDistAtten)
        # (sfx.c:151-202 — the Mono balance + NoDistAtten adjVol collapse
        # to Sd_SfxPlay(id, 0, 0); form "withFlagsMonoNoDist").
        m = CALL_PATTERNS["sfxFlagsMono"].search(line)
        if m:
            tok = m.group(1)
            sfx, enum = None, None
            mm = re.match(r"^Sfx_XaAudio(\d+)$", tok)
            if mm:
                sfx = 4096 + int(mm.group(1))
                enum = tok
            elif tok in sfx_enum:
                sfx = sfx_enum[tok]
                enum = tok
            else:
                try:
                    sfx = int(tok, 0)
                except ValueError:
                    sfx = tok
            rows.append({"kind": "sfxCall", "step": step, "sfxId": sfx,
                         "sfxEnum": enum, "form": "withFlagsMonoNoDist",
                         "cite": cite, "fn": fn})
            continue
        # W122-A4: the timer row — Event_CutsceneTimerAdvance(&timer,
        # rate, from, cap, clampToEnd, autoAdvance) with the verbatim
        # bools (Event_CutsceneTimerAdvance.h:17-43). rate/from/cap are
        # Q12 literals; the bools are the C literals.
        m = CALL_PATTERNS["timer"].search(line)
        if m:
            v1, q1, r1 = parse_lit(m.group(1))
            v2, q2, r2 = parse_lit(m.group(2))
            v3, q3, r3 = parse_lit(m.group(3))
            rows.append({"kind": "timer", "step": step,
                         "rateQ12": q1 if q1 is not None else r1,
                         "rateF": v1,
                         "fromQ12": q2 if q2 is not None else r2,
                         "fromF": v2,
                         "capQ12": q3 if q3 is not None else r3,
                         "capF": v3,
                         "clampToEnd": m.group(4) == "true",
                         "autoAdvance": m.group(5) == "true",
                         "cite": cite, "fn": fn})
            continue
        # W156: the hand-written MIN-clamp advance (the timerHandMin
        # pattern above) — same row shape, handMin flagged; the
        # paired-form pass below flips autoAdvance on and drops the
        # guarded stepInc it owns. fromQ12/fromF ride 0 (the hand form
        # has no Event_CutsceneTimerAdvance-style floor clamp-up; the
        # walk's handMin branch never reads them). clampToEnd rides
        # true (the MIN clamp IS the cap every tick).
        # W170: the paired MAX floor (LOCKER cases 9/11/12/13 only) —
        # scan the rest of the SAME case (to its break / the next
        # case|default label) for `g_Cutscene_Timer = MAX(...)`; the
        # walk applies it after the MIN + the >=cap advance test,
        # verbatim the engine's statement order.
        m = CALL_PATTERNS["timerHandMin"].search(line)
        if m:
            rateF = float(m.group(1) or m.group(2))
            capF = float(m.group(3))
            floorQ12, floorF, floorCite = -1, None, None
            for (il, iln) in body:
                if il <= lineno:
                    continue
                s = iln.strip()
                if re.match(r"(case|default)\b", s):
                    break
                mf = CALL_PATTERNS["timerHandMax"].search(iln)
                if mf:
                    floorF = float(mf.group(1))
                    floorQ12 = int(round(floorF * 4096.0))
                    floorCite = "src/maps/%s/%s:%d" % (
                        ov.key.lower(), fname, il)
                    break
                if s.startswith("break"):
                    break
            row = {"kind": "timer", "step": step,
                   "rateQ12": int(round(rateF * 4096.0)),
                   "rateF": rateF,
                   "fromQ12": 0, "fromF": 0.0,
                   "capQ12": int(round(capF * 4096.0)),
                   "capF": capF,
                   "clampToEnd": True,
                   "autoAdvance": False,
                   "handMin": True,
                   "floorQ12": floorQ12, "floorF": floorF,
                   "cite": cite, "fn": fn}
            if floorCite:
                row["floorCite"] = floorCite
            rows.append(row)
            continue
        # W180 (C1-F2): the split-statement advance — see the
        # timerSplitAdv pattern block above for the three floor forms
        # and the verbatim cites. fromQ12: the else/gate forms carry it
        # in the enclosing guard text; the break form in the preceding
        # `if (timer < Q12(from))` line; the plain form (HP1F03 4/7/9/
        # 10/11/13/23) has NO floor — fromQ12 0, the advance runs from
        # wherever the prior case left the timer (case 4 follows the
        # case-0 init `= 0`, case 23 the case-22 cap 174).
        m = CALL_PATTERNS["timerSplitAdv"].search(line)
        if m:
            rateF = float(m.group(1))
            # the cap + its guarded increment: forward to the case label
            capF, hasInc = _split_timer_cap_scan(body, lineno)
            if capF is None:
                # a cap-less advance exists nowhere in the corpus; the
                # loud skip keeps the row honest if one ever appears
                print("[W180] split timer without a cap at %s:%d — "
                      "skipped" % (fname, lineno))
                continue
            # the floor: the enclosing guard first (else/gate forms),
            # then the backward `if (< from)` scan (the break form)
            fromF = None
            gs = guard or ""
            mf = re.search(r"g_Cutscene_Timer\s*<\s*Q12\(([\d.]+)f?\)", gs)
            if not mf:
                mf = re.search(
                    r"g_Cutscene_Timer\s*>=\s*Q12\(([\d.]+)f?\)", gs)
            if mf:
                fromF = float(mf.group(1))
            else:
                for (il, iln) in reversed(body):
                    if il >= lineno:
                        continue
                    s = iln.strip()
                    if re.match(r"(case|default)\b", s):
                        break
                    if CALL_PATTERNS["timerSplitAdv"].search(s):
                        break           # the previous site owns its floor
                    mf = re.search(
                        r"if\s*\(\s*g_Cutscene_Timer\s*<\s*"
                        r"Q12\(([\d.]+)f?\)", s)
                    if mf:
                        fromF = float(mf.group(1))
                        break
            # the post-switch block (CHRC's step<15 && step>=10 — the
            # ONLY post-switch split site of the corpus, map2_s01_2.c:
            # 483-493): one row per step of the guard's range
            steps_out = [step]
            if step == -2:
                mlo = re.search(r"(\w+)\s*<\s*(\d+)", gs)
                mhi = re.search(r"(\w+)\s*>=\s*(\d+)", gs)
                if mlo and mhi and mhi.group(1) == mlo.group(1):
                    steps_out = list(range(int(mhi.group(2)),
                                          int(mlo.group(2))))
                else:
                    print("[W180] post-switch split timer at %s:%d with "
                          "no step range in guard %r — skipped"
                          % (fname, lineno, gs))
                    continue
            for st in steps_out:
                rows.append({"kind": "timer", "step": st,
                             "rateQ12": int(round(rateF * 4096.0)),
                             "rateF": rateF,
                             "fromQ12": (int(round(fromF * 4096.0))
                                         if fromF is not None else 0),
                             "fromF": fromF if fromF is not None else 0.0,
                             "capQ12": int(round(capF * 4096.0)),
                             "capF": capF,
                             "clampToEnd": True,
                             "autoAdvance": hasInc,
                             "splitForm": 1,
                             "cite": cite, "fn": fn})
            continue
        m = CALL_PATTERNS["inc"].search(line)
        if m and case is not None:
            # W137: ... unless the case counts its own time first — the
            # hand-written Event_WaitTimer (UFO1/2/4 case 9, UFO3 case 9)
            delay = step_data_wait(body, lineno, guard)
            if delay is not None:
                rows.append({"kind": "wait", "step": step,
                             "seconds": delay, "secondsF": delay / 4096.0,
                             "incSubStep": False,
                             "raw": "g_SysWork.sysStateStepData[0] > %d"
                                    % delay,
                             "cite": cite, "fn": fn})
                continue
            # W167/W181: the DECAY-GATED advance — the exact wait form
            # (init/rate seconds; HIDDEN1 case 6's ~2 s hidden-bar hold).
            # The generator OWNS the law now: the row survives every
            # regeneration (the W167 hand-modeled row was dropped by one).
            dhold = decay_gate_wait(body, lineno, guard)
            if dhold is not None:
                rows.append({"kind": "wait", "step": step,
                             "seconds": dhold, "secondsF": dhold / 4096.0,
                             "incSubStep": False,
                             "raw": "%s < 0 (the decay gate)" % guard,
                             "cite": cite, "fn": fn})
                continue
            # the immediate fall-through marker (SysWork_StateStep_
            # Increment(0) — the case ends with the increment and the
            # switch falls into the next case within the same tick).
            rows.append({"kind": "stepInc", "step": step,
                         "guard": guard, "cite": cite, "fn": fn})
            continue
        m = CALL_PATTERNS["fade"].search(line)
        if m:
            v4, q4, r4 = parse_lit(m.group(4))
            try:
                ftype = int(m.group(3).strip(), 0)
            except ValueError:
                # W156-B: the type slot carries the bool literal form too —
                # NURSE2's `Event_ScreenFadeCmd(ScreenFadeCmd_Auto, true,
                # false, Q12(0.0f), false)` (map7_s01_2.c:516 case 17,
                # :496 case 13, :548 default; the map7_s02 twins :631/:683)
                # — e_ScreenFadeType 0/1 as the bool literals; the bare-int
                # parse yielded None and the JSON row lost its type.
                ftype = {"false": 0, "true": 1}.get(m.group(3).strip(), None)
            # W128-C: THE TIMER-GUARDED FADE — ENDC case 12's fade arms
            # only once the timeline passes Q12(375.0f) (map7_s03_3.c:
            # 7965-7971 `Event_CutsceneTimerAdvance(... 400.0f); if
            # (g_Cutscene_Timer > Q12(375.0f)) { Event_ScreenFadeCmd(
            # ScreenFadeCmd_Auto, true, 0, Q12(0.3f), false); }` — the
            # ONLY guarded fade site in the 43 overlays): capture the
            # guard's Q12 so the walks hold the case until the timer
            # passes it (the engine's own mid-case fade arm — the fade's
            # Wait completion then advances the MAIN step, events_util.c:
            # 276-291).
            tg = None
            if guard and "g_Cutscene_Timer" in guard:
                mt = re.search(r"g_Cutscene_Timer\s*>\s*Q12\(([\d.]+)", guard)
                if mt:
                    tg = int(round(float(mt.group(1)) * 4096.0))
            row = {"kind": "fade", "step": step,
                   "cmd": m.group(1),
                   "fadeOut": m.group(2) == "true",
                   "fadeType": ftype,
                   "fadeTimestepQ12": q4 if q4 is not None else r4,
                   "fadeTimestepF": v4,
                   "incSubStep": m.group(5) == "true",
                   "cite": cite, "fn": fn}
            if tg is not None:
                row["timerGuardQ12"] = tg
            rows.append(row)
            continue
        m = CALL_PATTERNS["crossfade"].search(line)
        if m:
            # the BGM crossfade gate — the sub-machine advances the MAIN
            # step at its case-3 (bgm_utils.c:49-57); the practical
            # duration is the crossfade fade itself.
            rows.append({"kind": "crossfade", "step": step,
                         "bgm": m.group(1), "cite": cite, "fn": fn})
            continue
        m = CALL_PATTERNS["newSong"].search(line)
        if m:
            # W135-A6: the Bgm_NewSongPlay row — the immediate song
            # switch (bgm_utils.c:14-22: Sd_ActiveBgmCheck rejects the
            # already-active target, else Sd_BgmSet loads + plays).
            rows.append({"kind": "bgmNewSong", "step": step,
                         "bgm": m.group(1), "cite": cite, "fn": fn})
            continue
        m = CALL_PATTERNS["songChange"].search(line)
        if m:
            # W181 (S3/BGM): the Bgm_SongChange row — the STICKY
            # map-header write (bgm_update.c:361-367; no playback change
            # at the call site: the write makes the NEXT load/boot
            # transition keep the target — Sd_BgmControl's Sd_BgmUpdate
            # skips the bgmEvent re-decision for any sticky cmd !=
            # BgmCmd_UpdateTrack, song_control.c:52-58). The runtime
            # consumer applies the engine's own guard (the
            # BgmCmd_UpdateLayers target is the no-write form).
            rows.append({"kind": "songChange", "step": step,
                         "bgm": m.group(1), "cite": cite, "fn": fn})
            continue
        m = CALL_PATTERNS["rumble"].search(line)
        if m:
            # W135-A6: the pad-vibration gate — the pre-switch per-tick
            # call under its step-window guard; the window parses from
            # the guard text (`>= N`, `< M` — the `<` bound exclusive in
            # the engine, stored inclusive; no upper = -2 unbounded).
            lo, hi = -2, -2
            if guard:
                mlo = re.search(r">=\s*(\d+)", guard)
                mhi = re.search(r"<\s*(\d+)", guard)
                if mlo:
                    lo = int(mlo.group(1))
                if mhi:
                    hi = int(mhi.group(1)) - 1
            rows.append({"kind": "rumble", "step": -2, "lo": lo,
                         "hi": hi, "guard": guard,
                         "cite": cite, "fn": fn})
            continue
        m = CALL_PATTERNS["vibPlay"].search(line)
        if m:
            # W171: the direct Vibration_PlayStrength(script, strength)
            # — one-shot at its case step (LOCKER case 8). The strength
            # is a plain int literal (96 / 0x60 both spell the same
            # byte); the script resolves through the e_VibScriptIdx
            # enum (-1 = unresolved name, kept raw in "script").
            try:
                strength = int(m.group(2), 0)
            except ValueError:
                strength = m.group(2)
            rows.append({"kind": "vibPlay", "step": step,
                         "script": m.group(1),
                         "scriptIdx": (vib_enum or {}).get(m.group(1), -1),
                         "strength": strength,
                         "cite": cite, "fn": fn})
            continue
        m = CALL_PATTERNS["stepReset"].search(line)
        if m and case is not None:
            row = {"kind": "stepReset", "step": step,
                   "cite": cite, "fn": fn}
            if at_exit(guard, case, enums):
                row["atExit"] = True
            # W189: THE CAP-GATED RESET — HALLWAY case 10's
            # SysWork_StateStepReset() sits INSIDE the timer_C6 cap test
            # (map7_s02_2.c:2197-2203): the step HOLDS while the ramp runs
            # (~120 ticks at 0.25/s) and the reset fires only when the RAW
            # value crosses the cap. The walk's terminal check must NOT
            # treat this row as the case-entry END (the naive form ends
            # the cutscene on step 10's FIRST tick — the fade never
            # runs). Every other stepReset site in the corpus is the
            # unconditional `case N: ...; break;` form (CAFE 51, GARAGE1
            # 31, NURSE1 21 x2, POOL1 42, SQSU 13 — the immediate END
            # is correct there) or the atExit tail (AQSH1 42, UFO5 11).
            if timer_c6_reset_gate(lineno):
                row["gate"] = "timerC6"
            rows.append(row)
            continue
        # W127: THE STATE-STEP JUMP — SysWork_StateStepSet(0, N) /
        # Event_SysStateStepSet(false, N) (the MAIN-step form only: arg1
        # 0/false). The target resolves through int / NO_VALUE / the
        # file's enums. `cond` classes the guard text so the walk can
        # take the unconditional jumps verbatim and document the rest:
        #   pad-skip  — Pad_ButtonClickedBind(skip) (the headless replay
        #               has no controller; the engine's own skip path)
        #   savegame  — Savegame_EventFlagGet/Set (the engine's actual
        #               branch depends on the player's savegame — the
        #               fresh-game default is NOT derivable locally)
        #   audio     — Sd_AudioStreamingCheck (the audio-gate class)
        #   timer/counter — g_Cutscene_Timer / D_* local conditions
        m = CALL_PATTERNS["stepSet"].search(line)
        if m and m.group(1) in ("0", "false"):
            tgt = m.group(2).strip()
            try:
                target = int(tgt, 0)
            except ValueError:
                if tgt == "NO_VALUE":
                    target = -1
                else:
                    target = local.get(tgt)
            if target is not None and guard is not None:
                cond = "pad-skip" if "Pad_Button" in guard else \
                       "savegame" if "Savegame_EventFlag" in guard else \
                       "audio" if "Sd_AudioStreamingCheck" in guard else \
                       "timer" if "g_Cutscene_Timer" in guard else "counter"
            else:
                cond = "unconditional"
            rows.append({"kind": "stepSet", "step": step,
                         "target": target, "cond": cond,
                         "guard": guard, "targetRaw": tgt,
                         "cite": cite, "fn": fn})
            continue
        # W127: THE AUDIO-STREAMING GATE — Sd_AudioStreamingCheck() cmp
        # AudioStreamingState_X (the CD-XA drive state; sd_call.c). The
        # two engine classes: `none` (the step advances when NO line is
        # streaming — NURSE2 case 14's hold-while-playing) and
        # `playing` (the step advances when a line IS streaming — the
        # LAST12 17/18 wait-for-start). XaLoadPending never appears in
        # the driver corpus (verified by this sweep). The class derives
        # from the compare + WHERE the advance sits (the class pass at
        # the loop's end resolves the guard-form ambiguity).
        m = CALL_PATTERNS["audioGate"].search(line)
        if m and case is not None:
            cmp_, state = m.group(1), m.group(2)
            op = cmp_ + "="              # the full operator ("==" / "!=")
            rows.append({"kind": "audioGate", "step": step,
                         "class": None, "cmp": op, "state": state,
                         "guard": guard, "cite": cite, "fn": fn})
            if case is not None:
                audio_gate_steps.add(step)
            continue
        # W127/F5: the driver's OWN DMS read sites — the NPC-slot
        # attribution (NPC_CHARA(n) <- the "NAME" DMS track; the tail
        # block's per-tick position read is the driver's own statement
        # of the slot's chara — AMUSE2's NPC0 <- "ARSIA" (Alessa),
        # HIDDEN1's NPC0..3 <- KAU/DARIA/DOC1/DOC2).
        m = CALL_PATTERNS["dmsRead"].search(line)
        if m:
            rows.append({"kind": "dmsRead", "step": step,
                         "npc": int(m.group(2)), "name": m.group(3),
                         "cite": cite, "fn": fn})
            continue
        # W127/F5: the slot free (Chara_ModelCharaIdClear) — the spawn
        # timeline's free event (AMUSE2 case 29 frees slot 1).
        # W156-E: the target resolves through the W134-A7 alias map —
        # `&cybilChara` / `cybilChara` / `&dahliaChara` / `&lisaChara` /
        # `g_SysWork.npcs` are NPC slots (the same law the widened
        # states run); an unresolvable target keeps its raw text in
        # targetRaw (the honest tail, no invented slot).
        # W160-F6: the anim-status increment of a slot's chara — carried on
        # the charaClears family with op "statusInc" (the clear rows keep
        # their exact shape: no op key)
        m = CALL_PATTERNS["statusInc"].search(line)
        if m and case is not None:
            rows.append({"kind": "charaClear", "op": "statusInc",
                         "step": step, "npc": int(m.group(1)),
                         "cite": cite, "fn": fn})
            continue
        # W174: the anim-status decrement (op "statusDec" — POOL1 case 12)
        m = CALL_PATTERNS["statusDec"].search(line)
        if m and case is not None:
            rows.append({"kind": "charaClear", "op": "statusDec",
                         "step": step, "npc": int(m.group(1)),
                         "cite": cite, "fn": fn})
            continue
        m = CALL_PATTERNS["charaClear"].search(line)
        if m and case is not None:
            tgt = m.group(1)
            tname, slot = parse_target(tgt, aliases)
            row = {"kind": "charaClear", "step": step,
                   "npc": slot if tname != "PLAYER" else 0,
                   "cite": cite, "fn": fn}
            if slot < 0 and tname != "PLAYER":
                row["targetRaw"] = tgt
                row["npc"] = -1
            rows.append(row)
            continue
        # W155: THE ANIM-FLAG WRITE — the DRAW gate (see the pattern's own
        # comment). 8 sites: HALLWAY 3, SIP 5.
        m = CALL_PATTERNS["animFlag"].search(line)
        if m and case is not None:
            tgt, slot = parse_target(m.group(2), aliases)
            row = {"kind": "animFlag", "step": step,
                   "target": tgt, "set": 1 if m.group(1) == "Set" else 0,
                   "cite": cite, "fn": fn}
            if slot < 0:
                row["targetRaw"] = m.group(2)
            rows.append(row)
            continue
        # W155: THE POSITIONAL SFX — Sfx_WithFlagsPlay(sfxId, &pos, vol,
        # flags) (sfx.c:151-204). sfxCalls[] models SD_Call only, so these
        # 28 sites were unmodelled. The position is the SOURCE world
        # position; the engine's attenuation is source-to-PLAYER
        # (sfx.c:122-126) and the balance is source-to-CAMERA
        # (sfx.c:168 -> vc_util.c:361-388).
        m = CALL_PATTERNS["sfxPos"].search(line)
        if m and case is not None:
            vol = parse_q8vol(m.group(5))
            rows.append({"kind": "sfxPos", "step": step,
                         "sfxEnum": m.group(1),
                         "sfxId": sfx_enum.get(m.group(1)),
                         "x": float(m.group(2)),
                         "y": float(m.group(3)),
                         "z": float(m.group(4)),
                         "volQ8": vol,
                         "flags": m.group(6).replace(" ", ""),
                         "cite": cite, "fn": fn})
            continue
        # W181 (S6): THE CUTSCENE BLOOD FAMILY -- the splash/pool/clear
        # rows (the cites in the pattern block above).
        m = CALL_PATTERNS["bloodSplashHelper"].search(line)
        if m and case is not None:
            # the AMUSE1 red-liquid throw: resolve the helper's OWN
            # constants (func_800E73B4, map6_s04_2.c:3878-3905)
            hbody = find_function(text, "func_800E73B4")
            htext = "\n".join(l for _, l in hbody) if hbody else ""
            hm = re.search(r"arg0\s*>\s*Q12\(([\d.]+)f\)\s*&&\s*"
                           r"arg0\s*<\s*Q12\(([\d.]+)f\)", htext)
            om = re.search(r"SVECTOR\s+\w+\s*=\s*\{\s*(-?\d+)\s*,"
                           r"\s*(-?\d+)\s*,\s*(-?\d+)\s*\}", htext)
            am = re.search(r"func_8005F6B0\(\s*&NPC_CHARA\(0\)\s*,"
                           r"\s*&\w+\s*,\s*(\d+)\s*,\s*(\d+)\s*\)",
                           htext)
            if hm and om and am:
                rows.append({"kind": "bloodSplash", "step": step,
                             "size": int(am.group(1)),
                             "type": int(am.group(2)),
                             "posMode": "playerBone",
                             "dmsChara": "HERO",
                             "emitterNpc": 0,
                             "offQ12": [int(round(float(om.group(1)) * 16.0)),
                                        int(round(float(om.group(2)) * 16.0)),
                                        int(round(float(om.group(3)) * 16.0))],
                             "winLoQ12": int(round(float(hm.group(1)) * 4096.0)),
                             "winHiQ12": int(round(float(hm.group(2)) * 4096.0)),
                             "repeat": "window", "intervalQ12": 0,
                             "cite": cite, "fn": fn})
            continue
        m = CALL_PATTERNS["bloodSplashDirect"].search(line)
        if m and case is not None:
            # the direct case-body call (LAST3 case 49): the chara expr is
            # g_SysWork.npcs (NPC0), the pos local is built from
            # NPC_CHARA(0).position + the Q12 offsets; the re-fire gate
            # (the accumulator) is the case's own sysStateStepData[0] test.
            # The offsets scale Q12 (the extractor's Q12 VECTOR build —
            # the same *4096 law as the pool rows below).
            rows.append({"kind": "bloodSplash", "step": step,
                         "size": int(m.group(3)), "type": int(m.group(4)),
                         "posMode": "npc0Offset",
                         "dmsChara": "LITL",
                         "emitterNpc": 0,
                         "offQ12": [int(round(blood_pos_off.get("vx", 0.0) * 4096.0)),
                                    int(round(blood_pos_off.get("vy", 0.0) * 4096.0)),
                                    int(round(blood_pos_off.get("vz", 0.0) * 4096.0))],
                         "winLoQ12": 0, "winHiQ12": 0,
                         "repeat": ("interval" if blood_repeat_gate is not None
                                    else "once"),
                         "intervalQ12": (int(round(blood_repeat_gate * 4096.0))
                                         if blood_repeat_gate is not None else 0),
                         "cite": cite, "fn": fn})
            continue
        m = CALL_PATTERNS["bloodPool"].search(line)
        if m and case is not None:
            # W181: the POOL1 case-45 pool (D_800D94F4 == 1-guarded,
            # map5_s02_2.c:781) is the SKIP-TAIL twin of the case-21 pool:
            # the ONLY route to case 43+ is the fn's own pre-switch skip
            # gate (Pad_ButtonClickedBind(skip) while the step is 3..40 ->
            # SysWork_StateStepSet(0, 43), map5_s02_2.c:504-507 -- jumped
            # BEFORE case 21's D_800D94F4 = 2 write, so case 44's own
            # `if (!D_800D94F4)` sets 1 and the case-45 guard PASSES on
            # every route that reaches it). The guard is therefore IMPLIED
            # by reachability -- carried as a plain row (same args as
            # case 21); the port's linear no-skip walk ends at case 42's
            # SysWork_StateStepReset -> the default END (the #869 AQRM
            # part-2 precedent), so the row never fires in the linear
            # playback -- it documents the skip tail the embed serves.
            rows.append({"kind": "bloodPool", "step": step,
                         "x": float(m.group(1)), "y": float(m.group(2)),
                         "z": float(m.group(3)),
                         "radius": int(m.group(4), 0),
                         "colorArg": int(m.group(5), 0),
                         "growthArg": int(m.group(6), 0),
                         "cite": cite, "fn": fn})
            continue
        m = CALL_PATTERNS["bloodClear"].search(line)
        if m and case is not None:
            rows.append({"kind": "bloodClear", "step": step, "filtered": 0,
                         "cite": cite, "fn": fn})
            continue
        if CALL_PATTERNS["bloodClearFilteredHead"].search(line):
            blood_clear_pending = (step, cite)
            continue
        if blood_clear_pending is not None:
            if re.match(r"^\s*{\s*$", line):
                continue          # the loop's own opening brace
            if re.search(r"g_Particle_Buffer\[i\]\.field_A\s*==\s*1\s*\)",
                         line):
                rows.append({"kind": "bloodClear",
                             "step": blood_clear_pending[0],
                             "filtered": 1,
                             "cite": blood_clear_pending[1], "fn": fn})
                blood_clear_pending = None
                continue
            blood_clear_pending = None   # a different loop head -- drop
        # W148: THE timer_C6 WRITE — the SubCharacter fade factor the
        # chara draw consumes (WorldGfx_CharaDraw's `timer` arg, draw.c:
        # 1250-1295: the lighting dims to (1 - timer) * worldTintColor).
        # The growth/decay/set forms; the follow-up clamp block (the
        # `if (> Q12(1.0f))` cap / the `< 0` floor) attaches from the
        # pre-scanned clamp map (same npc, the nearest following line —
        # HALLWAY's shared block covers the sibling slot's cap too).
        m = CALL_PATTERNS["timerC6"].search(line)
        if m and case is not None and not timer_c6_inner(lineno):
            npc = int(m.group(1))
            op = m.group(2)
            rate = None
            value_q12 = None
            if m.group(3) is not None:      # Q12_MULT_FLOAT_PRECISE(dt, a[/b]f)
                rate = float(m.group(3))
                if m.group(4) is not None:
                    rate /= float(m.group(4))
            elif m.group(5) is not None:    # Q12_MULT_PRECISE(dt, Q12(a))
                rate = float(m.group(5))
            else:                            # = Q12(a)
                value_q12 = int(round(float(m.group(6)) * 4096.0))
            row = {"kind": "timerC6", "step": step, "npc": npc,
                   "op": {"+=": "grow", "-=": "decay", "=": "set"}[op],
                   "cite": cite, "fn": fn}
            if rate is not None:
                row["rateF"] = rate
            else:
                row["valueQ12"] = value_q12
                row["valueF"] = float(m.group(6))
            # the clamp attachment: the nearest following clamp test of
            # this npc (or a shared block whose inner sets cover it — the
            # test's OWN npc OR any npc in its inner cap sets)
            cl = list(timer_c6_clamps.get(npc, []))
            for _k, _v in timer_c6_clamps.items():
                if _k != npc:
                    for e in _v:
                        if npc in e[3]:
                            cl.append(e)
            best = None
            for (clno, clop, clq, inner, clreset, clnpc) in cl:
                if clno >= lineno and (best is None or clno < best[0]):
                    best = (clno, clop, clq, inner, clreset, clnpc)
            if best is not None and best[0] <= lineno + 6:
                if best[1] == ">":
                    row["capQ12"] = best[2]
                else:
                    row["floorQ12"] = best[2]
                # the shared inner sets (HALLWAY: NPC1's cap rides NPC0's
                # test block) attach their own limit to this row too
                if best[3] and npc in best[3] and len(best[3]) > 1:
                    row["capShared"] = True
                # W189: THE CAP-GATED STEP RESET — the engine's
                # `SysWork_StateStepReset()` inside the cap block fires
                # only on the TEST slot's crossing (HALLWAY: the test
                # reads NPC0 alone, map7_s02_2.c:2197 — the sibling
                # NPC1 row carries the shared CAP but not the RESET;
                # the slots run equal values so the crossing tick is the
                # same either way, but the flag keeps the walk's fire
                # law keyed to the slot the ENGINE actually reads).
                if best[4] and best[5] == npc:
                    row["firesStepReset"] = 1
            rows.append(row)
            continue
        # W148: the clamp TEST line itself — a timerC6ClampSet inner row
        # only when it is NOT already the payload of a swept write row
        # (the unconditional `= Q12(0.751f)` set is a timerC6 row; the
        # inner cap writes are the clamp block's own, captured above).
        m = CALL_PATTERNS["timerC6Clamp"].search(line)
        if m and case is not None:
            continue        # the clamp map (pre-scan) owns this line
        m = CALL_PATTERNS["timerC6ClampSet"].search(line)
        if m and case is not None and not timer_c6_inner(lineno):
            value = m.group(2)
            q12 = 0 if value == "0" else int(round(
                float(value[4:-2] if value.startswith("Q12(")
                      else value) * 4096.0))
            rows.append({"kind": "timerC6", "step": step,
                         "npc": int(m.group(1)), "op": "set",
                         "valueQ12": q12, "cite": cite, "fn": fn})
            continue
        # W170 (lightIntensity audit): g_SysWork.lightIntensity =
        # Q12(x) — see the CALL_PATTERNS entry. The write is the case
        # body's own one-shot (the engine's switch runs it once per
        # entry, game.h:506-514); the value is the q19_12 product the
        # WorldEnv_Update multiply consumes verbatim (Q12_MULT is the
        # (a*b)>>12 the port already runs on the same carrier).
        m = CALL_PATTERNS["lightIntensity"].search(line)
        if m and case is not None:
            v = float(m.group(1))
            rows.append({"kind": "lightIntensity", "step": step,
                         "valueQ12": q12_of(v), "valueF": v,
                         "cite": cite, "fn": fn})
            continue
        # W197-LIGHT (lightSets audit): the FIXED-POSE writes. The
        # position + rotation halves accumulate into the case's partial
        # (the Math_Vector3Set / SetSVectorFast[Sum] pair and the SQSU
        # struct-write form all land in the same slots); the row is
        # emitted at the sweep's end when the case's position half is
        # complete. The engine runs the pair ONCE per entry
        # (game.h:506-514) — the same one-shot law as lightIntensity.
        if case is not None:
            m = CALL_PATTERNS["lightSetPos"].search(line)
            if m:
                args = split_args(m.group(1))
                vals = [lightset_arg(a, ls_shared_fields)
                        for a in args[:3]]
                if len(vals) == 3 and all(v is not None for v in vals):
                    p = ls_partials.setdefault(
                        case, {"pos": [None] * 3, "rot": [None] * 3,
                               "posCite": cite, "rotCite": None})
                    p["pos"] = vals
                    p["posCite"] = cite
                continue
            m = CALL_PATTERNS["lightSetRot"].search(line)
            if m:
                args = split_args(m.group(1))
                vals = [lightset_arg(a, ls_shared_fields)
                        for a in args[:3]]
                if len(vals) == 3 and all(v is not None for v in vals):
                    p = ls_partials.setdefault(
                        case, {"pos": [None] * 3, "rot": [None] * 3,
                               "posCite": None, "rotCite": cite})
                    p["rot"] = vals
                    p["rotCite"] = cite
                continue
            m = CALL_PATTERNS["lightSetPosW"].search(line)
            if m:
                v = lightset_arg(m.group(2), ls_shared_fields)
                if v is not None:
                    p = ls_partials.setdefault(
                        case, {"pos": [None] * 3, "rot": [None] * 3,
                               "posCite": cite, "rotCite": None})
                    p["pos"]["xyz".index(m.group(1))] = v
                    p["posCite"] = p["posCite"] or cite
                continue
            m = CALL_PATTERNS["lightSetRotW"].search(line)
            if m:
                v = lightset_arg(m.group(2), ls_shared_fields)
                if v is not None:
                    p = ls_partials.setdefault(
                        case, {"pos": [None] * 3, "rot": [None] * 3,
                               "posCite": None, "rotCite": cite})
                    p["rot"]["xyz".index(m.group(1))] = v
                    p["rotCite"] = p["rotCite"] or cite
                continue
            # W197-LIGHT: the orbit angle-state writes (one-shot rows —
            # the AMUSE1/PARK-death case-0 resets and the case-21 rate)
            m = CALL_PATTERNS["lightOrbitParam"].search(line)
            if m:
                rows.append({"kind": "lightOrbitParam", "step": step,
                             "var": m.group(1), "value": int(m.group(2), 0),
                             "cite": cite, "fn": fn})
                continue
        # W127/F8: Event_CharaAnimPlayToEnd(&chara, animState) — the
        # SetState + await-End sub-machine (events_util.c:715-731).
        m = CALL_PATTERNS["playtoend"].search(line)
        if m and case is not None:
            tgt, state = m.group(1), m.group(2)
            tname, slot = parse_target(tgt, aliases)
            try:
                state = int(state, 0)
            except ValueError:
                pass
            row = {"kind": "awaitAnim", "step": step,
                   "target": tname, "state": state,
                   "form": "playtoend",
                   "guard": guard, "cite": cite, "fn": fn}
            if slot < 0:
                row["targetRaw"] = tgt
            rows.append(row)
            continue
        # W127/F8: the bare AwaitAnimEnd cmd (events_util.c:110-133).
        m = CALL_PATTERNS["awaitAnim"].search(line)
        if m and case is not None:
            tgt = m.group(1)
            tname, slot = parse_target(tgt, aliases)
            row = {"kind": "awaitAnim", "step": step,
                   "target": tname, "state": None, "form": "await",
                   "guard": guard, "cite": cite, "fn": fn}
            if slot < 0:
                row["targetRaw"] = tgt
            rows.append(row)
            continue
        # W127/F11: the DIRECT timer write (g_Cutscene_Timer = Q12(x)) —
        # the case body's own assignment (NURSE1 case 8's 21.0f). The
        # NO_VALUE re-assignment class was NOT extracted pre-W134 — it
        # now rides timerSets too (the DMS-sampling OFF window, A1 D-10:
        # UFO1 :1482, AMUSE2 :3014, PARK-death :2385).
        # W135-A4: the GUARDED forms are emitted for the guard classes the
        # compiled guard law resolves (savegame 1/2, audio 3) — the guarded
        # body's write fires under the SAME branch the dmsLoads rows ride
        # (AMUSE2 case 43's `g_Cutscene_Timer = NO_VALUE` sits INSIDE the
        # `if (Sd_AudioStreamingCheck() == AudioStreamingState_None)` block
        # with the Fs_QueueStartRead(FILE_ANIM_AMUSE2B_DMS), map6_s04_2.c:
        # 3012-3018 — the old `(guard is None or chain_mode)` exclusion
        # DROPPED the timer half of the swap tick, so the walk never saw the
        # off-window between the last AMUSE2 row and AMUSE2B's first
        # clamp-up restart). The timer/counter/anim-status guards stay
        # EXCLUDED (the bespoke-condition family, A1 D-6's wrong-length
        # class — the HP1F03/KITCHEN1 timer-checkpoint writes the walk's own
        # timer rows already cap; emitting them as never-firing class-4
        # rows would be the noisy non-law).
        m = CALL_PATTERNS["timerSet"].search(line)
        if m and case is not None and (
                guard is None or chain_mode or
                (guard is not None and ("Savegame_EventFlagGet" in guard or
                                         "Sd_AudioStreamingCheck" in guard))):
            var, lit = m.group(1), m.group(2)
            q = q12_of(float(lit.rstrip("f")))   # TO_FIXED(x,12) truncation
            row = {"kind": "timerSet", "step": step, "var": var,
                   "valueQ12": q, "valueF": float(lit),
                   "cite": cite, "fn": fn}
            if guard is not None:
                row["guard"] = guard
            rows.append(row)
            continue
        m = CALL_PATTERNS["timerSetNV"].search(line)
        if m and case is not None and (
                guard is None or chain_mode or
                (guard is not None and ("Savegame_EventFlagGet" in guard or
                                         "Sd_AudioStreamingCheck" in guard))):
            row = {"kind": "timerSet", "step": step,
                   "var": m.group(1), "valueQ12": -1,
                   "valueF": None, "raw": "NO_VALUE",
                   "cite": cite, "fn": fn}
            if guard is not None:
                row["guard"] = guard
            rows.append(row)
            continue
        # W201: the BARE-INT twin (`g_Cutscene_Timer = 0;` — UFO3 case 3
        # map5_s01.c:857, HSPTL3 case 0 map3_s04_2.c:304) — the same
        # timerSet row the Q12 form compiles to (the raw integer IS the
        # q19_12: 0 == Q12(0.0f), the value the four sibling UFO drivers
        # carry), under the SAME guard law (both corpus sites are
        # unguarded case bodies; the class law stays the Q12 form's own).
        m = CALL_PATTERNS["timerSetBare"].search(line)
        if m and case is not None and (
                guard is None or chain_mode or
                (guard is not None and ("Savegame_EventFlagGet" in guard or
                                         "Sd_AudioStreamingCheck" in guard))):
            var, lit = m.group(1), m.group(2)
            q = int(lit)     # the raw q19_12 (no TO_FIXED scale)
            row = {"kind": "timerSet", "step": step, "var": var,
                   "valueQ12": q, "valueF": q / 4096.0,
                   "raw": lit, "cite": cite, "fn": fn}
            if guard is not None:
                row["guard"] = guard
            rows.append(row)
            continue
        # W187: THE ANIM-TIME TIMER WRITE — KITCHEN1's own clock
        # (PLAYER_CHARA().model.anim.time - Q12(Player_AnimGetSomething()),
        # map7_s02_2.c:1489). activeGate: the case-4 form's own
        # `if (PLAYER_CHARA().model.anim.status & 1)` guard (:1487).
        m = CALL_PATTERNS["animTimer"].search(line)
        if m and case is not None:
            row = {"kind": "animTimer", "step": step, "var": m.group(1),
                   "activeGate": 1 if (guard is not None and
                                       "anim.status & 1" in guard) else 0,
                   "cite": cite, "fn": fn}
            rows.append(row)
            continue
        # W187: the cap-clamp twin (inside the animTimer cap-if)
        m = CALL_PATTERNS["animTimerClamp"].search(line)
        if (m and case is not None and guard is not None and
                "g_Cutscene_Timer >" in guard):
            rows.append({"kind": "animTimerClamp", "step": step,
                         "capQ12": q12_of(float(m.group(2).rstrip("f"))),
                         "cite": cite, "fn": fn})
            continue
        # W135-A2 (A5 D5): THE SCRIPTED CAMERA ROWS — the wrappers
        # (events_util.c:582-713), the direct vcUser* forms, the bone
        # cameras (vc_main.c:149-162). The rows carry the Q12 constants
        # verbatim (the &local VECTOR3s resolve through collect_vec_
        # locals; the Q12_VECTOR3/&macro forms through the parsers); a
        # NON-literal site records dynamic=True (the honest data — e.g.
        # AMUSE1's steps-22-27 Math_Sin(D_800ED5B6) orbit) and is NOT
        # replayed by the runtime.
        m = CALL_PATTERNS["camPosSet"].search(line)
        if m:
            args = split_args(m.group(1))
            row = _cam_set_row("camPosSet", step, args, vec_locals,
                               cite, fn, guard)
            rows.append(row)
            continue
        m = CALL_PATTERNS["camLookSet"].search(line)
        if m:
            args = split_args(m.group(1))
            row = _cam_set_row("camLookSet", step, args, vec_locals,
                               cite, fn, guard)
            rows.append(row)
            continue
        m = CALL_PATTERNS["vcUserCam"].search(line)
        if m:
            args = split_args(m.group(1))
            rows.append(_vc_user_row("targetSet", step, args, cite, fn))
            continue
        m = CALL_PATTERNS["vcUserWatch"].search(line)
        if m:
            args = split_args(m.group(1))
            rows.append(_vc_user_row("watchSet", step, args, cite, fn))
            continue
        m = CALL_PATTERNS["boneCam"].search(line)
        if m:
            args = split_args(m.group(1))
            rows.append(_bone_cam_row(step, args, vec_macros,
                                      cite, fn, guard))
            continue
        m = CALL_PATTERNS["lookAtPointAlt"].search(line)
        if m:
            # the HIDDEN1 tail form (map7_s02_2.c:2082): the
            # updateLookAtPoint family — Vc_UpdateLookAtPointSetAlt =
            # Vc_UpdateLookAtPointSet (vc_util.c:80-83 ->
            # vcWork.updateLookAtPoint = true, vc_main.c:227-230); the
            # item-screen coord-ref view, a DIFFERENT branch than the 5
            # bone cameras (the honest-tail row — the port has no entou
            # compose yet). Post-switch (the DMS feed tail) — step -2.
            rows.append({"kind": "lookAtPointAlt", "step": step,
                         "cite": cite, "fn": fn})
            continue
        m = CALL_PATTERNS["camShift"].search(line)
        if m:
            # the UFO3 world-shift family (A5 D4) — the
            # g_Cutscene_Camera*Target.vx -= Q12(20.0f) writes INSIDE the
            # post-switch DMS feed (map5_s01.c:1048-1049) + the actor
            # twin (:1044): step -2, the feed's own timer gate.
            tgt, axis, op, val = m.group(1), m.group(2), m.group(3), \
                m.group(4)
            q = q12_of(float(val.rstrip("f")))
            rows.append({
                "kind": "camShift", "step": step,
                "target": ("actor" if tgt.startswith("PLAYER_CHARA")
                           else ("camPos" if "PositionTarget" in tgt
                                 else "camWatch")),
                "axis": axis, "op": op + "=",
                "deltaQ12": (-q if op == "-" else q),
                "valueF": float(val), "cite": cite, "fn": fn})
            continue
        m = CALL_PATTERNS["heroRotY"].search(line)
        if m:
            # W167 (HALLWAY audit): the hero-rotation offset
            # (map7_s02_2.c:2255) -- step -2, the feed's own timer
            # gate (the same class as camShift). The value lands in
            # the Q3.12 angle domain: deltaQ12 = Q12(deg/360).
            deg = float(m.group(1).rstrip("f"))
            rows.append({
                "kind": "heroRotY", "step": step,
                "deltaQ12": q12_of(deg / 360.0),
                "valueF": deg, "cite": cite, "fn": fn})
            continue
        # W134-A7 (A6 root cause 2): the map7_s03 model-load family —
        # func_800E9260(charaId, animDataIdx) = Fs_CharaAnimDataAlloc +
        # WorldGfx_CharaLoad (map7_s03_3.c:8033-8070; the animDataIdx
        # 4/5 forms bracket func_800E94C0/94F4 — the *_LAST anm swap,
        # :8056-8068); func_800E9444(charaId, chara*) = the slot spawn
        # (bzero + model.charaId, :8078-8085); func_800E94C0/94F4 = the
        # CHARA_FILE_INFOS animFileIdx rewrite to the 4 *_LAST files and
        # the restore (:8102-8140); func_800E9490 = the slot despawn
        # (:8087-8090). These are the A6 E10/E11 rows — the Incubator
        # model load + the god slot spawn the spawns[] class missed.
        m = CALL_PATTERNS["modelLoad9260"].search(line)
        if m:
            adi = m.group(2)
            try:
                adi = int(adi, 0)
            except ValueError:
                pass
            row = {"kind": "modelLoad", "step": step,
                   "charaId": m.group(1), "animDataIdx": adi,
                   "cite": cite, "fn": fn,
                   "helperCite": ("src/maps/map7_s03/map7_s03_3.c:"
                                  "8033-8070 (func_800E9260 — "
                                  "Fs_CharaAnimDataAlloc + "
                                  "WorldGfx_CharaLoad)")}
            if adi in (4, 5):
                # the helper's own cases 4/5 WRAP the load in the anm
                # swap (func_800E94C0 before, func_800E94F4 after — the
                # *_LAST animFileIdx table armed during the load,
                # :8055-8068) — the A6 E12 remap rides THESE sites.
                row["anmSwapDuring"] = {
                    "last": ov.anm_last_files(),
                    "base": ov.anm_base_files(),
                    "cite": ("src/maps/map7_s03/map7_s03_3.c:8055-8068 "
                             "(func_800E9260 cases 4/5 — func_800E94C0 "
                             "-> load -> func_800E94F4)")}
            # W189: the branch law — LAST4 case 27 loads EndingCybil
            # under the 449-TRUE branch and EndingKaufmann under the
            # else (map7_s03_3.c:6795-6805); the master func_800E4714's
            # case-0 Alessa/EndingDahlia pair sits under the NEGATED
            # !449 (:5851-5852). The raw guard rides the row; the
            # compiled/embed class law (guard_class) decides the
            # headless firing: the TRUE branch suppresses (class 1),
            # the negated/else forms fire (class 2) — the unguarded
            # sites keep firing unconditionally.
            if guard:
                row["guard"] = guard
            rows.append(row)
            continue
        m = CALL_PATTERNS["slotSpawn9444"].search(line)
        if m:
            tname, slot = parse_target(m.group(2), aliases)
            row = {"kind": "slotSpawn", "step": step,
                   "charaId": m.group(1), "slot": tname,
                   "cite": cite, "fn": fn,
                   "helperCite": ("src/maps/map7_s03/map7_s03_3.c:8078-"
                                  "8085 (func_800E9444 — bzero + "
                                  "model.charaId + AnimFlag_Visible)")}
            if slot < 0:
                row["slotRaw"] = m.group(2)
            # W189: the branch law — LAST4 case 33's EndingCybil
            # slotSpawn sits inside the 449-TRUE branch (map7_s03_3.c:
            # 6835-6841); the flags-FALSE route jumps 33 -> 38 and
            # NEVER spawns her (the phantom-Cybil class). The raw
            # guard rides the row; the class law suppresses the TRUE
            # branch in the headless flags-FALSE default.
            if guard:
                row["guard"] = guard
            rows.append(row)
            continue
        m = CALL_PATTERNS["anmSwap94C0"].search(line)
        if m:
            row = {"kind": "anmSwap", "step": step,
                   "targetFiles": ov.anm_last_files(),
                   "cite": cite, "fn": fn,
                   "helperCite": ("src/maps/map7_s03/map7_s03_3.c:"
                                  "8102-8120 (func_800E94C0 — the "
                                  "CHARA_FILE_INFOS animFileIdx "
                                  "rewrite to the *_LAST files)")}
            if guard:
                row["guard"] = guard
            rows.append(row)
            continue
        m = CALL_PATTERNS["anmRestore94F4"].search(line)
        if m:
            row = {"kind": "anmRestore", "step": step,
                   "targetFiles": ov.anm_base_files(),
                   "cite": cite, "fn": fn,
                   "helperCite": ("src/maps/map7_s03/map7_s03_3.c:"
                                  "8122-8140 (func_800E94F4 — the "
                                  "animFileIdx restore to the base "
                                  "files)")}
            if guard:
                row["guard"] = guard
            rows.append(row)
            continue
        m = CALL_PATTERNS["slotDespawn9490"].search(line)
        if m:
            tname, slot = parse_target(m.group(1), aliases)
            row = {"kind": "slotDespawn", "step": step, "slot": tname,
                   "cite": cite, "fn": fn,
                   "helperCite": ("src/maps/map7_s03/map7_s03_3.c:8087-"
                                  "8090 (func_800E9490 — model.charaId = "
                                  "Chara_None)")}
            if slot < 0:
                row["slotRaw"] = m.group(1)
            if guard:
                row["guard"] = guard
            rows.append(row)
            continue
        # W134-A7: the DMS file load site (the container the sampler
        # reads — A1 §1.11's buffer map; the AMUSE2->AMUSE2B swap at
        # map6_s04_2.c:3018, the ending family's LAST3/LAST4/LAST5/
        # ENDAA/ENDBA/ENDAB/ENDBB/ENDC loads).
        # W171: THE LENS-FLARE INHIBIT PAIR -- see the CALL_PATTERNS
        # entry. set = 1 for Disable, 0 for Enable (the engine's boolean,
        # not a value); the write is the case body's own one-shot.
        m = CALL_PATTERNS["lensFlare"].search(line)
        if m and case is not None:
            rows.append({"kind": "lensFlare", "step": step,
                         "set": 1 if m.group(1) == "Disable" else 0,
                         "cite": cite, "fn": fn})
            continue
        # W172: THE INSTANT ENV-PRESET SWITCH -- see the CALL_PATTERNS
        # entry. Both indices are literals at every corpus site.
        m = CALL_PATTERNS["worldEnvPair"].search(line)
        if m and case is not None:
            rows.append({"kind": "worldEnvPair", "step": step,
                         "idx0": int(m.group(1)),
                         "idx1": int(m.group(2)),
                         "cite": cite, "fn": fn})
            continue
        # W179: THE CHARA-MODEL TRANSPARENCY TOGGLE — see the
        # CALL_PATTERNS entry. set = 1 for true (the whole model goes
        # semi-transparent: every prim AB + every CLUT entry STP-set),
        # 0 for false (back to fully opaque). The blend RATIO rides the
        # CHARA_FILE_INFOS materialBlendMode (the charaGLB's own
        # sh1xBlendMode extra), except the one MaterialSet row below.
        m = CALL_PATTERNS["charaTransparent"].search(line)
        if m and case is not None:
            rows.append({"kind": "charaTransparent", "step": step,
                         "chara": m.group(1),
                         "set": 1 if m.group(2) == "true" else 0,
                         "cite": cite, "fn": fn})
            continue
        # W179: THE ONE MATERIAL ABR SWITCH (the game's only
        # MaterialSet call site — LAST4 case 19, right after its own
        # TransparentSet(true) row).
        m = CALL_PATTERNS["charaMaterialSet"].search(line)
        if m and case is not None:
            rows.append({"kind": "charaMaterialSet", "step": step,
                         "chara": m.group(1),
                         "blendMode": int(m.group(2)),
                         "cite": cite, "fn": fn})
            continue
        # W179 (AQRM fire audit): the fire config's OWN mode write -- the
        # field-by-field block's field_1 (the mode the emitter start then
        # boots: 0 sustain / 1 ramp-up / 2 kill / 3 burn-down, the
        # env_effects.c:428-473 state machine). Recorded per-case so the
        # fireStart row carries the engine's OWN mode, never a table
        # guess; popped when the same case's emitter start fires.
        m = CALL_PATTERNS["fireCfgMode"].search(line)
        if m and case is not None:
            fire_mode_by_case[case] = int(m.group(1), 0)
            continue
        # W179: the emitter start -- the case body's own one-shot lit
        # (the whole config block, map4_s01_2.c:828-843, precedes it in
        # the SAME case). cfg = the overlay's fire config family (the
        # port's verbatim kFireCfg table ID); mode = the case's own
        # field_1 write (3 at the AQRM case-0 site).
        m = CALL_PATTERNS["fireStart"].search(line)
        if m and case is not None:
            rows.append({"kind": "fireStart", "step": step,
                         "cfg": FIRE_CFG_BY_OVERLAY.get(ov.key, ov.key),
                         "mode": fire_mode_by_case.pop(case, 0),
                         "cite": cite, "fn": fn})
            continue
        # W179: the all-slot kill loop -- the BACKWARD ARRAY_SIZE head
        # arms here, the unconditional body line two lines down emits
        # (the FILTERED forward clears of the smoke/water families never
        # match the head form, and the pending is dropped on any other
        # statement).
        if CALL_PATTERNS["fireKillHead"].search(line):
            fire_kill_pending = (step, cite)
            continue
        if fire_kill_pending is not None:
            if re.match(r"^\s*{\s*$", line):
                continue          # the loop's own opening brace
            if re.search(r"g_Particle_Buffer\[i\]\.field_A\s*=\s*0\s*;",
                         line):
                rows.append({"kind": "fireKill",
                             "step": fire_kill_pending[0],
                             "cite": fire_kill_pending[1],
                             "fn": fn})
                fire_kill_pending = None
                continue
            fire_kill_pending = None   # a different loop head -- drop
        # W197 (vfxwire): the smoke stage call -- func_800E7944(N), the
        # AMUSE1 parasite-smoke family's own driver fn. The follow target
        # switches on the stage (the D_800EBB7C write inside the fn), so
        # the source-order state above carries it into the stage-2 rows;
        # stage 3 (the kill) claims no target. repeat: stage 2 = per-tick
        # (the case-7/9 timer-advance bodies re-run every tick the step
        # holds -- Event_CutsceneTimerAdvance + the call + break,
        # map6_s04_2.c:2519-2522/:2531-2535); 0/1/3 = the step-entry
        # one-shot (those case bodies increment the same tick).
        m = CALL_PATTERNS["smokeStage"].search(line)
        if m and case is not None:
            stage = int(m.group(1))
            if stage == 0:
                smoke_follow = ["MSB", (0, -656, -336)]
            elif stage == 1:
                # the engine's ICU anchor is SVECTOR(0, 0xFFF2, 20) Q8
                # (map6_s04_2.c:4000) — 0xFFF2 as s16 = -14, and the
                # Q12 carry is the Q8 bone-local product * 16: the Y is
                # -224, NOT +224 (the W205 audit's sign-flip fix; the
                # MSB row's own -0x29 = -41 -> -656 is the same law).
                smoke_follow = ["ICU", (0, -224, 320)]
            rows.append({"kind": "smokeStage", "step": step,
                         "stage": stage,
                         "dmsChara": "" if stage == 3 else smoke_follow[0],
                         "offQ12": [0, 0, 0] if stage == 3 else
                                    list(smoke_follow[1]),
                         "repeat": "tick" if stage == 2 else "entry",
                         "cite": cite, "fn": fn})
            continue

        # W207 (ENDSNOW): THE CUTSCENE WEATHER WIRES -- see the
        # CALL_PATTERNS["weatherEnvSet"] entry for the full call-site law.
        # Two site classes: (a) IN-SWITCH (case is not None -- RSU's case
        # 0/10/default: the literal-arg3-0 re-init forms, one-shot at the
        # case entry, the case bodies increment the same tick); (b)
        # PRE-SWITCH under a steps[0] == N / >= N guard (the ENDAA/ENDBA
        # pair, case is None -- the guard's step resolves the row so the
        # per-DMS dsteps filter keeps it for the DMS whose range owns the
        # step: ENDAA's 31, ENDBA's 8). The >= arm's arg3 `steps[0] != N`
        # is the per-tick window form (repeat tick, fires every tick from
        # the gate step with arg3 = step != N).
        m = CALL_PATTERNS["weatherEnvSet"].search(line)
        if m:
            if case is not None:
                wstep = step
            else:
                gm = re.search(r"g_SysWork\.sysStateSteps\[0\]\s*==\s*(\d+)",
                               guard or "")
                if not gm:
                    raise ValueError(
                        "[W207] Particle_EnvironmentSet outside the switch "
                        "with no step equality in guard %r at %s:%d"
                        % (guard, fname, lineno))
                wstep = int(gm.group(1))
            rows.append({"kind": "weather", "form": "envSet",
                         "step": wstep,
                         "arg0": int(m.group(1)), "arg1": int(m.group(2)),
                         "repeat": "entry", "cite": cite, "fn": fn})
            continue
        m = CALL_PATTERNS["weatherSysUpdate"].search(line)
        if m:
            arg3 = m.group(1).strip()
            if arg3 == "0":
                if case is None:
                    raise ValueError(
                        "[W207] WeatherParticle_SystemUpdate(0) outside the "
                        "switch at %s:%d (not in the corpus law)"
                        % (fname, lineno))
                rows.append({"kind": "weather", "form": "sysUpdate",
                             "step": step, "arg3": 0,
                             "repeat": "entry", "cite": cite, "fn": fn})
                continue
            gm = re.match(
                r"g_SysWork\.sysStateSteps\[0\]\s*!=\s*(\d+)$", arg3)
            if not gm:
                raise ValueError(
                    "[W207] WeatherParticle_SystemUpdate arg3 form %r not "
                    "in the corpus law (0 / steps[0] != N) at %s:%d"
                    % (arg3, fname, lineno))
            gate = int(gm.group(1))
            # the >= window guard must name the SAME step the arg3 tests
            gg = re.search(r"g_SysWork\.sysStateSteps\[0\]\s*>=\s*(\d+)",
                           guard or "")
            if case is not None or gg is None or int(gg.group(1)) != gate:
                raise ValueError(
                    "[W207] the per-tick SystemUpdate window at %s:%d is "
                    "not the pre-switch `>= %d` form (case %r, guard %r)"
                    % (fname, lineno, gate, case, guard))
            rows.append({"kind": "weather", "form": "sysUpdate",
                         "step": gate, "stepGe": gate, "arg3ne": 1,
                         "repeat": "tick", "cite": cite, "fn": fn})
            continue
        m = CALL_PATTERNS["weatherTarget"].search(line)
        if m:
            if case is None:
                raise ValueError(
                    "[W207] sharedFunc_800D0B18_0_s00 outside the switch at "
                    "%s:%d (not in the corpus law)" % (fname, lineno))
            rows.append({"kind": "weather", "form": "target",
                         "step": step, "arg0": int(m.group(1)),
                         "repeat": "entry", "cite": cite, "fn": fn})
            continue

        # W199 (the UFO spawn audit): the per-frame saucer spawn — see
        # the CALL_PATTERNS entry for the full law. The in-switch sites
        # (UFO1-3's single calls, UFO4's 5-ring + i==0 beam at step 8,
        # UFO5's 15-loops at steps 6/8/9) attribute to their case; the
        # POST-SWITCH tail (UFO5 :578-592) rides the equality fan-out
        # (the W180 range variant's sibling: the guard's
        # `steps[0] == 10 || == 12 || == 13` -> one row per step, with
        # the per-saucer skip gate carried as the row's guard text).
        m = CALL_PATTERNS["ufoSpawn"].search(line)
        if m:
            arg3 = m.group(4).strip()
            if arg3 == "0":
                flags = 0
            elif arg3 == "1":
                flags = 1
            elif arg3 == "i == 0":
                flags = 2     # the step-8 close-up: ONLY saucer 0 beams
            else:
                raise ValueError(
                    "[W199] Particle_UfoSpawn arg3 form %r not in the "
                    "corpus law (0 / 1 / i == 0) at %s:%d"
                    % (arg3, fname, lineno))
            # the enclosing loop (the emitter count); the single sites
            # (no loop in scope) are the one-saucer drivers UFO1/2/3
            n = 1
            for h, e, cnt, _sym in ufo_loop_scopes:
                if h <= lineno <= e and cnt > 0:
                    n = cnt
            steps_out = [step]
            is_tail = 0
            if step == -2:
                # the post-switch tail: the guard's step equalities
                gs = guard or ""
                eqs = sorted({int(x) for x in re.findall(
                    r"sysStateSteps\[0\]\s*==\s*(\d+)", gs)})
                if not eqs:
                    print("[W199] post-switch ufo spawn at %s:%d with "
                          "no step equality in guard %r — skipped"
                          % (fname, lineno, gs))
                    continue
                steps_out = eqs
                is_tail = 1
            for st in steps_out:
                row = {"kind": "ufoSpawn", "step": st,
                       "emitters": n,
                       "sizeQ12": q12_of(float(m.group(2))),
                       "jitterQ12": q12_of(float(m.group(3))),
                       "flags": flags,
                       "cite": cite, "fn": fn}
                if is_tail:
                    row["guard"] = guard
                    row["tail"] = 1
                rows.append(row)
            continue
        m = CALL_PATTERNS["dmsLoad"].search(line)
        if m:
            rows.append({"kind": "dmsLoad", "step": step,
                         "file": m.group(1), "buffer": m.group(2),
                         "guard": guard, "cite": cite, "fn": fn})
            continue
        # W134-A7 (A6 E3): the prelude's white-noise overlay flag.
        m = CALL_PATTERNS["fxFlag"].search(line)
        if m:
            rows.append({"kind": "fxFlag", "step": step,
                         "var": m.group(1), "value": int(m.group(2)),
                         "guard": guard, "cite": cite, "fn": fn})
            continue
        # W134-A7 (gap 1): THE SUB-DRIVER DISPATCH CALL — a bare
        # `func_X();` whose callee is itself a sysStateSteps[0] state
        # machine in the same file (the master chain's hand-offs:
        # func_800E3390 case 1 `func_800E3F30();` map7_s03_3.c:5327).
        # The callee universe is computed per-file in main() and
        # injected via `sub_driver_fns` (None = the plain driver sweep
        # still records them — honest data, the consumer filters).
        if sub_driver_fns:
            m = re.match(r"^(\w+)\(\)\s*;\s*$", line)
            if m and m.group(1) in sub_driver_fns and m.group(1) != fn:
                rows.append({"kind": "call", "step": step,
                             "callee": m.group(1), "guard": guard,
                             "cite": cite, "fn": fn})
                continue
        # W134-A7 (gap 1): the savegame flag writes — the ending
        # sequence's event glue (576/577/583-591 at the master + the
        # dispatchers' bodies).
        m = re.search(r"\bSavegame_EventFlag(Set|Clear)\(\s*(\w+)\s*\)", line)
        if m:
            row = {"kind": "flagWrite", "step": step,
                   "op": m.group(1).lower(), "flag": m.group(2),
                   "guard": guard, "cite": cite, "fn": fn}
            # W201: the STEP-EXIT TAIL — `Event_WaitTimer(...); if (steps
            # [0] != N) { Set(flag); }` (UFO5 case 9's EventFlag_412,
            # map6_s02_2.c:501-506; PARK fn2 case 7's EventFlag_463 behind
            # the msg-41 completion gate, map6_s04_2.c:2370-2378). The hold
            # call ITSELF advances the step on its expiry/completion tick
            # (Event_WaitTimer events_util.c:88-95, Event_DisplayMapMsg
            # events_util.c:185-198), so the `!= N` test is TRUE exactly
            # there and the write rides the tick the step is LEFT — the
            # same at_exit law the setstate/sfx/stepReset rows ride (the
            # walk's k_semCExits kind-3 fire, never the step's entry).
            if at_exit(guard, case, enums):
                row["atExit"] = True
            rows.append(row)
            continue
        # W134-A7: the OUTER-machine flow write (D_800F4805++ / = N /
        # += N) — the ending dispatch's own state transition; the chain
        # fns' rows (a driver fn never writes the machine var).
        m = CALL_PATTERNS["machineSet"].match(line)
        if m:
            rows.append({"kind": "machineSet", "step": step,
                         "write": m.group(1).strip(), "guard": guard,
                         "cite": cite, "fn": fn})
            continue
        # W134-A7 (A6 E4): the LIVE-DMS SELECTOR write —
        # D_800ED230[D_800F4806] flips the shared sampler between
        # FS_BUFFER_20 (=0) and FS_BUFFER_18 (=1); the mid-cutscene
        # container hand-offs (LAST12 -> LAST5 at func_800E70F0 case 0,
        # ENDAA/ENDBA -> ENDAB at func_800E787C :7396) are THESE rows.
        m = CALL_PATTERNS["dmsIndex"].match(line)
        if m and case is not None:
            tok = m.group(1)
            try:
                val = int(tok, 0)
            except ValueError:
                val = 0 if tok == "false" else None
            rows.append({"kind": "dmsIndex", "step": step, "value": val,
                         "valueRaw": tok, "cite": cite, "fn": fn})
            continue
        # the audioIdx reset (the driver's `VAR = 0;` write — the audio
        # walk starts at 0 for each cutscene, e.g. map7_s01_2.c:233)
        m = re.match(r"^(\w+)\s*=\s*0\s*;\s*$", line)
        if m and case is not None:
            resets[m.group(1)] = cite
    # W127: the audio-gated cases' stepInc markers are GATED increments in
    # the engine (`if (Sd_AudioStreamingCheck() != None) break;
    # SysWork_StateStepIncrement(0);` — NURSE2 case 14, map7_s01_2.c:
    # 500-505): the marker row carries the flag so the walk treats the
    # GATE as the step's advance (never the immediate fall-through).
    for r in rows:
        if r["kind"] == "stepInc" and r["step"] in audio_gate_steps:
            r["gated"] = True
    # W156: the handMin pairing pass — a hand-MIN row whose case carries
    # the paired `if (g_Cutscene_Timer >= Q12(cap)) { increment }` guard
    # (the stepInc row's guard text names the row's own cap) OWNS the
    # advance: autoAdvance flips on and the guarded stepInc marker is
    # dropped (the walk's immediate fall-through would otherwise fire
    # the increment on the entry tick, hours ahead of the cap — the
    # CAFE2 timer-frozen-at-26 class). An UNCONDITIONAL increment in the
    # same case (LOCKER case 5, map1_s01.c:877-878) is a different site:
    # the row stays advance-less and the stepInc marker stands.
    for r in list(rows):
        if r["kind"] != "timer" or not r.get("handMin"):
            continue
        paired = None
        for x in rows:
            if x["kind"] != "stepInc" or x["step"] != r["step"]:
                continue
            mg = re.search(r"g_Cutscene_Timer\s*>=\s*Q12\(([\d.]+)f?\)",
                           x.get("guard") or "")
            if mg and abs(float(mg.group(1)) - r["capF"]) < 1e-9:
                paired = x
                break
        if paired is not None:
            r["autoAdvance"] = True
            rows.remove(paired)
    # W180 (C1-F2): the split-statement pairing pass — the split row
    # OWNS both halves of the engine's construct, so the rows the OTHER
    # patterns emitted from the same statements must go:
    #   (a) the gate form's trailing top-level write `g_Cutscene_Timer
    #       = Q12(from)` (CHRC case 19 :353 = 142, case 22 :390 = 166)
    #       — the timerSet row would write the floor at step entry AND
    #       the timer row's own clamp-up would then advance on the SAME
    #       tick, one tick ahead of the engine (the clamp-up tick does
    #       NOT advance, Event_CutsceneTimerAdvance.h:21-24);
    #   (b) the guarded SysWork_StateStepIncrement(0) inside the cap-if
    #       — the stepInc marker would fire the walk's immediate
    #       fall-through; the row's autoAdvance owns the advance at the
    #       strict-> cap tick (the same law the handMin pass applies).
    for r in list(rows):
        if r["kind"] != "timer" or not r.get("splitForm"):
            continue
        for x in list(rows):
            if x is r:
                continue
            if r["fromQ12"] > 0 and x["kind"] == "timerSet" and \
                    x["step"] == r["step"] and \
                    x.get("valueQ12") == r["fromQ12"]:
                rows.remove(x)          # (a) the floor write
            elif x["kind"] == "stepInc" and x["step"] == r["step"] and \
                    r["autoAdvance"] and x.get("guard"):
                mg = re.search(r"g_Cutscene_Timer\s*>\s*Q12\(([\d.]+)f?\)",
                               x["guard"])
                if mg and abs(float(mg.group(1)) - r["capF"]) < 1e-9:
                    rows.remove(x)      # (b) the guarded increment
    # W166: the audio-gate class pass — THE ENGINE'S EXACT COMPARE, three
    # classes (the corpus census: `== None` x9 + `!= None` x9 — both forms
    # advance when the drive idles == None; `== XaPlaying` x4 — the wait-
    # for-start; `!= XaPlaying` x5 — LAST3 31 (:6319) + LAST3 32 (:6326)
    # + UFO5 map6_s02_2.c:695/:777 + map1_s04.c:258):
    #   == XaPlaying { inc }        (inside, ==)  -> playing      (LAST12 17/18)
    #   != XaPlaying { inc }        (inside, !=)  -> notXaPlaying (LAST3 31)
    #   != XaPlaying { .. break } inc (outside, !=) -> playing    (LAST3 32)
    #   == XaPlaying { .. break } inc (outside, ==) -> notXaPlaying
    #   any None compare                          -> none         (NURSE2 14 etc.)
    # The notXaPlaying class is NOT none: it passes the tick the stop
    # walk's Cleanup clears xaAudioIdx (sd_call.c:1127) — during the load
    # gap the ladder holds XaLoadPending/AudioTaskPending (!= None, but
    # != XaPlaying) so the two advance conditions genuinely differ.
    for r in rows:
        if r["kind"] != "audioGate":
            continue
        inside = any(x["kind"] == "stepInc" and x["step"] == r["step"]
                     and x.get("guard") and "Sd_AudioStreamingCheck" in
                     x["guard"] for x in rows)
        stateIsPlaying = r["state"] == "AudioStreamingState_XaPlaying"
        if not stateIsPlaying:
            r["class"] = "none"
        elif inside == (r["cmp"] == "=="):
            r["class"] = "playing"
        else:
            r["class"] = "notXaPlaying"
    # W201 (hum): the saucer-hum family — the strict-composite scan of
    # the five Channeling-Stone drivers' Sd_SfxAttributesUpdate envelope
    # (the key-on pair + both branches + the wobble form + the key-off).
    # A deviation is a LOUD skip (never an unverified row).
    hum = sweep_hum_loop(body, fname, fn)
    if hum is not None:
        hum["cite"] = hum["sites"][0]
        hum["fn"] = fn
        rows.append(hum)
    # W197-LIGHT (lightSets audit): the emission — one lightSet row per
    # case whose POSITION half completed (the rotation half rides along;
    # hasRot marks it — every corpus site writes both halves). A partial
    # whose position half did not resolve (a non-literal arg) is the
    # honest loud gap: no row, never a guess.
    for case in sorted(ls_partials):
        p = ls_partials[case]
        if any(v is None for v in p["pos"]):
            continue
        has_rot = all(v is not None for v in p["rot"])
        rows.append({"kind": "lightSet",
                     "step": step_label(case),
                     "posQ12": list(p["pos"]),
                     "rotQ12": list(p["rot"]) if has_rot else [0, 0, 0],
                     "hasRot": 1 if has_rot else 0,
                     "cite": p["posCite"] or p["rotCite"], "fn": fn})
    if orbit_row is not None:
        rows.append(orbit_row)
    return rows, resets, None


def map_messages(ov):
    """the overlay's MAP_MESSAGES: (va, [ptrs], cite) or None."""
    va, sz = sym_lookup(ov.syms, "MAP_MESSAGES")
    if va is None:
        return None
    if sz:
        count = sz // 4
        ptrs = list(struct.unpack_from("<%dI" % count, ov.bin,
                                       va - OVERLAY_BASE))
        return va, ptrs, "configs/USA/maps/sym.%s.txt: MAP_MESSAGES = " \
                         "0x%X size:0x%X" % (ov.key.lower(), va, sz)
    # size unknown: walk pointers while they stay inside the overlay image
    ptrs = []
    vals = ov.read_u16s(va, 2 * 2048) or []
    for i in range(0, len(vals) - 1, 2):
        p = vals[i] | (vals[i + 1] << 16)
        if not (OVERLAY_BASE <= p < OVERLAY_BASE + len(ov.bin)):
            break
        ptrs.append(p)
    return va, ptrs, "configs/USA/maps/sym.%s.txt: MAP_MESSAGES = 0x%X " \
                     "(no size — pointer-range bound)" % (ov.key.lower(),
                                                           va)


def cstring(ov, va):
    off = va - OVERLAY_BASE
    if ov.bin is None or off < 0 or off >= len(ov.bin):
        return None
    end = ov.bin.index(b"\x00", off)
    return ov.bin[off:end].decode("latin-1")


# ------------------------------------------- W134-A7: the dispatch law --
# THE LAW (A1 §2.1 + D-2a): a driver fn is entered EITHER as a MAP
# EVENT — the overlay's own g_MapEventFuncs[] table (header.c), indexed
# by MAP_EVENTS[].eventParam (map_events.c; events_main.c:203-206 sets
# g_MapEventSysState and SysState_Gameplay_Update dispatches the fn the
# NEXT tick) — OR SEQUENTIALLY, called directly from another fn (the
# ending master's D_800F4805 dispatch, map7_s03_3.c:5327 func_
# 800E3F30(); the fn is in NO event row). PARK's four fns are FOUR
# separate map events (A1 D-2a — the PoC's linear fn-group walk erased
# the interleaved Cybil fight); the ending family's sub-drivers are
# sequential (dispatched by the master + the func_800E3B6C/3C48/3D18/
# 3E84 chain machines, themselves event rows [8]/[10]/[11]/[2]).

FN_DEF = re.compile(r"^void\s+([\w]+)\s*\([^)]*\)\s*(?://.*)?$", re.M)
STEP_SWITCH = "switch (g_SysWork.sysStateSteps[0])"
OUTER_SWITCH = "switch (D_800F4805)"


def fn_bodies(text):
    """[(name, def_line, body)] for every `void NAME(...)` definition in a
    decomp source file (the step-machine + chain-machine census universe
    — the master/dispatchers are not corpus rows).  `def_line` is the
    SIGNATURE line (the `void NAME(...) // 0x...` itself — the body's
    first line is the `{` one line below)."""
    out, seen = [], set()
    for m in FN_DEF.finditer(text):
        name = m.group(1)
        if name in seen:
            continue
        body = find_function(text, name)
        if not body:
            continue
        seen.add(name)
        def_line = text[:m.start()].count("\n") + 1
        out.append((name, def_line, body))
    return out


def file_machines(text):
    """(step_fns, chain_fns) — the file's sysStateSteps[0] state machines
    (the sub-driver universe) and its D_800F4805 outer machines (the
    ending dispatch chain — map7_s03_3.c only in the corpus)."""
    steps, chain = set(), []
    for name, first_line, body in fn_bodies(text):
        joined = "\n".join(ln for _, ln in body)
        if OUTER_SWITCH in joined:
            chain.append((name, first_line))
        elif STEP_SWITCH in joined:
            steps.add(name)
    return steps, chain


def find_callers(ov, fnames, callee):
    """[(fname, caller_fn, lineno)] — the sites in the overlay's corpus
    files where `callee();` is called from another fn (the sequential
    hand-off cite; a fn in g_MapEventFuncs has none)."""
    out = []
    for fname in fnames:
        text = ov.src(fname)
        if text is None:
            continue
        for name, first_line, body in fn_bodies(text):
            if name == callee:
                continue
            for lineno, line in body:
                if re.match(r"^%s\(\)\s*;\s*$" % re.escape(callee),
                           line.strip()):
                    out.append((fname, name, lineno))
    return out


def parse_map_event_funcs(ov):
    """header.c's g_MapEventFuncs[] -> {fn: (idx, cite)} — the overlay's
    event-fn dispatch table (events_main.c:203-206: MAP_EVENTS[].
    eventParam indexes this array)."""
    if getattr(ov, "_map_event_funcs", None) is not None:
        return ov._map_event_funcs
    out = {}
    text = ov.src("header.c")
    if text:
        m = re.search(r"g_MapEventFuncs\s*\[\s*\]\s*\)\s*\(\s*\)\s*=\s*"
                      r"\{(.*?)\};", text, re.S)
        if m:
            start_line = text[:m.start()].count("\n") + 1
            body = re.sub(r"//[^\n]*", "", m.group(1))
            body = re.sub(r"/\*[^*]*\*/", "", body)
            for idx, tok in enumerate(t.strip() for t in body.split(",")):
                if re.match(r"^[\w]+$", tok):
                    out[tok] = (idx, "src/maps/%s/header.c:%d "
                                       "(g_MapEventFuncs[%d])"
                                % (ov.key.lower(), start_line + 1, idx))
    ov._map_event_funcs = out
    return out


def parse_map_events(ov):
    """map_events.c's s_EventData MAP_EVENTS[] rows ->
    [{field dict + cite}] (the requiredFlag/completeFlag/triggerType/
    eventParam ground truth — A6 §4.0's [7] row is the finale master's).
    W183 (the E-split surface): activationType + mapPointIdx extracted
    too — the Sh1SemCEventArm compiled family's identity fields (the
    s_EventData @4 activationType:4 | @5 mapPointIdx u8, map.h:379-395)."""
    if getattr(ov, "_map_events", None) is not None:
        return ov._map_events
    out = []
    text = ov.src("map_events.c")
    if text:
        m = re.search(r"s_EventData\s+MAP_EVENTS\s*\[\s*\d*\s*\]\s*=\s*"
                      r"\{(.*?)\n\};", text, re.S)
        if m:
            start_line = text[:m.start()].count("\n") + 2
            for rm in re.finditer(r"\{([^{}]*)\}", m.group(1)):
                body = rm.group(1)
                first_line = start_line + m.group(1)[:rm.start()].count(
                    "\n") + 1
                row = {"cite": "src/maps/%s/map_events.c:%d" %
                                  (ov.key.lower(), first_line)}
                for fld in ("requiredFlag", "completeFlag", "triggerType",
                            "sysState", "transitionFlags", "activationType"):
                    fm = re.search(r"\.%s\s*=\s*([\w.]+)" % fld, body)
                    if fm:
                        row[fld] = fm.group(1)
                pm = re.search(r"\.eventParam\s*=\s*(\d+)", body)
                if pm:
                    row["eventParam"] = int(pm.group(1))
                mpi = re.search(r"\.mapPointIdx\s*=\s*(\d+)", body)
                if mpi:
                    row["mapPointIdx"] = int(mpi.group(1))
                out.append(row)
    ov._map_events = out
    return out


def event_rows_for(ov, fn):
    """the MAP_EVENTS rows whose eventParam indexes g_MapEventFuncs[fn]
    (the fn's own trigger rows — the entry condition of the dispatch).
    Only SysState_EventCallback rows dispatch through
    mapEventFuncs[eventParam] (game_sys_states.c:813 — the Fmv/other
    states' eventParam is the FMV file idx / the message idx, NOT a
    fn table index — game_sys_states.c:578)."""
    mefs = parse_map_event_funcs(ov)
    if fn not in mefs:
        return []
    idx = mefs[fn][0]
    return [dict(r, eventParam=idx) for r in parse_map_events(ov)
            if r.get("eventParam") == idx
            and r.get("sysState") == "SysState_EventCallback"]


def pair_flag_branches(rows, pair_field):
    """pair the flag-guarded rows of one machine into {flag: true/false}.

    The guard machinery (sweep_cases) marks the if-block rows with the
    verbatim `Savegame_EventFlagGet(EventFlag_X)` guard and the else-
    block rows with `else (of ...Savegame_EventFlagGet(EventFlag_X)...)`
    — the pair is (flag, if-row, else-row). `pair_field` selects the
    branch value ('callee' for fn-dispatch branches, 'file' for DMS
    load branches)."""
    FLAG_RE = re.compile(r"Savegame_EventFlagGet\(\s*(\w+)\s*\)")
    branches = []
    for r in rows:
        g = r.get("guard") or ""
        m = FLAG_RE.search(g)
        if not m or g.startswith("else"):
            continue
        flag = m.group(1)
        # the else twin: same machine fn + state + flag
        twin = None
        for r2 in rows:
            g2 = r2.get("guard") or ""
            m2 = FLAG_RE.search(g2)
            if (r2.get("fn") == r.get("fn") and r2.get("step") ==
                    r.get("step") and g2.startswith("else") and m2 and
                    m2.group(1) == flag):
                twin = r2
                break
        br = {"fn": r.get("fn"), "state": r.get("step"), "flag": flag,
              "true": r.get(pair_field), "cite": r["cite"]}
        if twin is not None:
            br["false"] = twin.get(pair_field)
            br["falseCite"] = twin["cite"]
        branches.append(br)
    return branches


def build_chain(ov, fname, chain_fns, sub_drivers, enums, sfx_enum,
                vib_enum=None):
    """the overlay's D_800F4805 ending-dispatch graph — the A1 appendix
    + A6 §4.1 master chain, swept verbatim from the decomp.

    The object carries: the master + its MAP_EVENTS row, the skip guard,
    the sub-driver call sites, the flag branches (the fn-dispatch pairs
    {flag, true, false} + the DMS-load pairs), the chain machines' own
    rows (dmsLoads, spawns2-class, timerSets, flagWrites, fades,
    crossfades, stepSets) and every dispatcher machine (func_800E3B6C/
    3C48/3D18/3E84) with its own event row. In chain rows `step` = the
    D_800F4805 state (the outer machine's case number), NOT the
    sysStateSteps of the sub-drivers."""
    machines = []
    for fn, first_line in chain_fns:
        rows, _res, err = sweep_driver(
            ov, fname, fn, enums, sfx_enum, vib_enum,
            state_res=(OUTER_STATE_EXPR,), sub_driver_fns=sub_drivers,
            chain_mode=True)
        if rows is None:
            machines.append({"fn": fn, "error": err})
            continue
        machines.append({
            "fn": fn,
            "cite": "src/maps/%s/%s:%d (void %s — the D_800F4805 "
                    "dispatch machine)" % (ov.key.lower(), fname,
                                           first_line, fn),
            "event": event_rows_for(ov, fn),
            "rows": rows})
    if not machines:
        return None
    master_name = None
    for m in machines:
        if not m.get("error") and m["rows"] and any(
                r["kind"] == "dmsLoad" for r in m["rows"]):
            master_name = m["fn"]          # the machine that LOADS a DMS
            break
    master = None
    calls, branches, loadBranches = [], [], []
    dmsLoads, spawns2, timerSets, flagWrites = [], [], [], []
    fades, crossfades, stepSets, skips = [], [], [], []
    # W171: the chain machines' own flare-inhibit rows (func_800E3390
    # case 0 disables at map7_s03_3.c:5275 -- the finale's boot Disable)
    lensFlares = []
    # W172: the chain machines' own env-preset rows (func_800E3390
    # case 0 sets (18,18) at map7_s03_3.c:5274 -- the finale's boot env)
    worldEnvPairs = []
    newSongs, rumbles = [], []          # W135-A6: the chain's own Bgm/
                                         # vibration rows
    bloodClears = []                   # W183: the chain machines' own
                                         # blood boot-clears (the ending
                                         # dispatchers' func_8005E70C)
    # W170 (lightIntensity audit): the chain machines' own world-light
    # multiplier writes (the ending family's func_800E514C rows — the
    # LAST/END drivers, map7_s03_3.c:6134..6545)
    lightIntensities = []
    machineSets = []
    dmsIndexWrites = []
    for m in machines:
        fn = m["fn"]
        if m.get("error") or not m.get("rows"):
            continue
        for r in m["rows"]:
            k = r["kind"]
            r2 = dict(r)
            r2["machine"] = fn
            if k == "call":
                calls.append({x: r2.get(x) for x in
                              ("machine", "fn", "step", "callee", "guard",
                               "cite")})
            elif k == "dmsLoad":
                dmsLoads.append({x: r2.get(x) for x in
                                 ("machine", "fn", "step", "file", "buffer",
                                  "guard", "cite")})
            elif k in ("modelLoad", "slotSpawn", "anmSwap", "anmRestore",
                       "slotDespawn"):
                spawns2.append(r2)
            elif k == "lensFlare":
                lensFlares.append({x: r2.get(x) for x in
                                   ("machine", "fn", "step", "set", "cite")})
            elif k == "timerSet":
                timerSets.append({x: r2.get(x) for x in
                                  ("machine", "fn", "step", "var",
                                   "valueQ12", "valueF", "raw", "guard",
                                   "cite")})
            elif k == "flagWrite":
                flagWrites.append({x: r2.get(x) for x in
                                   ("machine", "fn", "step", "op", "flag",
                                    "guard", "cite")})
            elif k == "fade":
                fades.append({x: r2.get(x) for x in
                              ("machine", "fn", "step", "cmd", "fadeOut",
                               "fadeType", "fadeTimestepQ12",
                               "fadeTimestepF", "incSubStep", "guard",
                               "cite")})
            elif k == "crossfade":
                crossfades.append({x: r2.get(x) for x in
                                   ("machine", "fn", "step", "bgm",
                                    "cite")})
            elif k == "lightIntensity":
                lightIntensities.append({x: r2.get(x) for x in
                                         ("machine", "fn", "step",
                                          "valueQ12", "valueF", "cite")})
            elif k == "bgmNewSong":
                newSongs.append({x: r2.get(x) for x in
                                 ("machine", "fn", "step", "bgm",
                                  "cite")})
            elif k == "rumble":
                rumbles.append({x: r2.get(x) for x in
                                ("machine", "fn", "lo", "hi", "guard",
                                 "cite")})
            elif k == "stepSet":
                stepSets.append({x: r2.get(x) for x in
                                 ("machine", "fn", "step", "target", "cond",
                                  "guard", "cite")})
            elif k == "machineSet":
                # W134-A7: the machine's OWN D_800F4805 flow writes (the
                # master's case-0 `++` :5322, the case-1 else `++` :5331,
                # the skip `= 5` :5263 (also exposed as chain.skip), the
                # no-vial `+= 2` :5361, the case-8 `= NO_VALUE` end :5480,
                # the default `= 0` :5520; the dispatchers' own writes)
                # — the outer machine's full flow graph, for the walk.
                machineSets.append({x: r2.get(x) for x in
                                    ("machine", "fn", "step", "write",
                                     "guard", "cite")})
            elif k == "dmsIndex":
                # W134-A7 (A6 E4): the master's live-DMS selector writes
                # (:5311 case 0 = 0 LAST12/BUF20, :5402/:5441 case 8 = 1
                # LAST3/LAST5/BUF18) — which buffer the shared sampler
                # reads for the whole chain.
                dmsIndexWrites.append({x: r2.get(x) for x in
                                       ("machine", "fn", "step", "value",
                                        "valueRaw", "cite")})
            elif k == "timer" and r2.get("guard") is None:
                # the machine's own TimerAdvance rows (master state 6's
                # steps[0] != 0 gate is the sysStateSteps read — kept as
                # the guard, not a timer row class of its own)
                pass
            elif k == "bloodClear":
                # W183: the chain-mode bloodClear rows — the ending-chain
                # dispatchers' boot clears (func_800E3B6C case 0 at
                # map7_s03_3.c:5546, func_800E3D18 case 0 at :5608) were
                # EXTRACTED by the sweep (:3070) then silently DROPPED
                # here (no branch) — the corpus blood data was
                # incomplete over its own swept machines.
                bloodClears.append({x: r2.get(x) for x in
                                    ("machine", "fn", "step", "filtered",
                                     "guard", "cite")})
        # the skip guard (the pre-switch Pad block — the machine's own
        # `D_800F4805 = 5` write under Pad_ButtonClickedBind, the
        # A6-E2 skip law)
        for r in m["rows"]:
            if (r["kind"] == "machineSet" and r.get("step") == -2 and
                    r.get("guard") and "Pad_Button" in r["guard"]):
                skips.append({"machine": fn, "guard": r["guard"],
                              "write": r.get("write"),
                              "cite": r["cite"]})
        # the flag-branch pairs (fn dispatch + DMS loads)
        call_rows = [r for r in m["rows"] if r["kind"] == "call"]
        for br in pair_flag_branches(call_rows, "callee"):
            br["machine"] = fn
            branches.append(br)
        load_rows = [r for r in m["rows"] if r["kind"] == "dmsLoad"]
        for br in pair_flag_branches(load_rows, "file"):
            br["machine"] = fn
            br["trueLoad"] = br.pop("true")
            if "false" in br:
                br["falseLoad"] = br.pop("false")
            if "falseCite" in br:
                br["falseLoadCite"] = br.pop("falseCite")
            loadBranches.append(br)
        if fn == master_name:
            master = m
    chain = {
        "machine": "D_800F4805",
        "law": ("the ending-sequence dispatch (A1 appendix / A6 4.1): the "
                "outer state machine on D_800F4805 (NOT sysStateSteps) "
                "dispatches the sub-driver fns by savegame flag — map7_"
                "s03_3.c:5268 switch (D_800F4805). The sub-drivers switch "
                "on sysStateSteps[0] themselves; the chain fn rows' `step` "
                "= the D_800F4805 state. Event rows cite map_events.c + "
                "header.c's g_MapEventFuncs (events_main.c:203-206)."),
    }
    if master is not None:
        chain["master"] = master["fn"]
        chain["masterCite"] = master["cite"]
        chain["event"] = master.get("event")
        chain["dmsTable"] = ("D_800ED230[D_800F4806] — the live-DMS index "
                             "the shared sampler Map_CutsceneObjectsUpdate "
                             "reads (map7_s03_3.c:5187-5254; D_800F4806=0 "
                             "-> FS_BUFFER_20, =1 -> FS_BUFFER_18)")
    chain["machines"] = [{"fn": m["fn"], "cite": m.get("cite"),
                          "event": m.get("event"),
                          "error": m.get("error")} for m in machines]
    if skips:
        chain["skip"] = skips
    if calls:
        chain["calls"] = calls
    if branches:
        chain["branches"] = branches
    if loadBranches:
        chain["loadBranches"] = loadBranches
    if dmsLoads:
        chain["dmsLoads"] = dmsLoads
    if spawns2:
        chain["spawns2"] = spawns2
    if timerSets:
        chain["timerSets"] = timerSets
    if flagWrites:
        chain["flagWrites"] = flagWrites
    if lightIntensities:
        chain["lightIntensities"] = lightIntensities
    if fades:
        chain["fades"] = fades
    if crossfades:
        chain["crossfades"] = crossfades
    if lensFlares:
        chain["lensFlares"] = lensFlares
    if worldEnvPairs:
        chain["worldEnvPairs"] = worldEnvPairs
    if newSongs:
        chain["newSongs"] = newSongs
    if bloodClears:
        chain["bloodClears"] = bloodClears
    if rumbles:
        chain["rumbles"] = rumbles
    if stepSets:
        chain["stepSets"] = stepSets
    if machineSets:
        chain["machineSets"] = machineSets
    if dmsIndexWrites:
        chain["dmsIndexWrites"] = dmsIndexWrites
    return chain


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--decomp", default=os.environ.get(
        "SH1_DECOMP", os.path.join(os.path.dirname(ROOT),
                                   "silent-hill-decomp")))
    ap.add_argument("--rip-root", default="/home/z/my-project/sh1_assets")
    ap.add_argument("--out", default=OUT)
    ap.add_argument("-v", "--verbose", action="count", default=0,
                    help="log law (W155): -v = INFO milestones, -vv = "
                         "DEBUG detail; default WARNING (quiet success)")
    args = ap.parse_args()
    logging.basicConfig(
        level=logging.DEBUG if args.verbose >= 2 else
        (logging.INFO if args.verbose >= 1 else logging.WARNING),
        format="%(levelname)s %(message)s")

    table = json.load(open(CUT_TABLE))
    sfx_enum = load_sfx_enum(args.decomp)
    vib_enum = load_vib_enum(args.decomp)
    file_enums = {}                     # fname -> {NAME: int}
    overlays = {}
    drivers = {}   # dms base -> {overlays, fns[(key,file,fn,driverSteps)]}
    # W181 (the S3/BGM family remainder): the rows' eventChain evidence
    # (the DETERMINISTIC event-scanner chains — the UFO ending's fn0 ->
    # fn1 -> fn2 back-to-back sequence, the savegame-flag hand-offs the
    # engine's MAP_EVENTS scan fires on the very next gameplay tick).
    # dms base -> the row's eventChain object.
    event_chains = {}
    overlay_files = {}   # W134-A7: overlay key -> [corpus fnames]
    errors = []
    for key, rows in table["overlays"].items():
        for row in rows:
            base = row["dms"][:-4]
            if key not in overlays:
                overlays[key] = Overlay(key, args.decomp, args.rip_root)
            dspec = row.get("driver") or ""
            last_file = None
            for part in re.split(r"\s*\+\s*", dspec):
                m = re.match(r"^([\w.]+):([\w]+)$", part.strip())
                if not m and last_file and re.match(r"^[\w]+$",
                                                   part.strip()):
                    # the LAST5 finale form "file:fnA + fnB" — the second
                    # fn inherits the same file
                    m = re.match(r"^([\w.]+):([\w]+)$",
                                 "%s:%s" % (last_file, part.strip()))
                if not m:
                    errors.append("bad driver spec %r (%s/%s)" %
                                  (part, key, base))
                    continue
                fname, fn = m.group(1), m.group(2)
                last_file = fname
                if fname not in file_enums:
                    t = overlays[key].src(fname)
                    file_enums[fname] = parse_enums(t) if t else {}
                d = drivers.setdefault(base, {"overlays": [], "fns": []})
                if key not in d["overlays"]:
                    d["overlays"].append(key)
                # W128-C: the per-DMS step ranges — ONE driver fn can drive
                # TWO DMS files sequentially (the D_800F4806 interleaved
                # chains: func_800E787C drives ENDAA steps 0-16/20-22/31-35
                # then ENDAB steps 17-19/23-30, func_800E86BC drives ENDBA
                # cases 0-3+8-11 then ENDBB cases 4-7, func_800E3EF4 drives
                # AMUSE2 cases 0-44 then AMUSE2B cases 45+ — the case-45
                # Dms_HeaderFixOffsets(FS_BUFFER_14) re-fix,
                # map6_s04_2.c:3035). room_cutscene_table.json's
                # driverSteps splits the fn's graph per DMS; the rows at
                # cases OUTSIDE this DMS's ranges are the OTHER file's.
                d["fns"].append((key, fname, fn, row.get("driverSteps")))
                # W181: the event-chain evidence rides the base (the
                # fnGroups' dispatch classifier reads it below)
                if row.get("eventChain") and base not in event_chains:
                    event_chains[base] = row["eventChain"]
                overlays[key].scan_inline_arrays(fname)
                # W134-A7: the per-overlay corpus file set (the dispatch
                # caller search + the chain-machine census)
                overlay_files.setdefault(key, []).append(fname)

    # W134-A7 (gap 1): THE MASTER-CHAIN pre-pass — the overlays whose
    # driver fns are dispatched by an outer D_800F4805 machine (the
    # map7_s03 ending family). The chain object (master + dispatchers +
    # flag branches + the chain's own rows) attaches to every driver
    # row of that overlay.
    chains = {}
    for key, fnames in sorted(overlay_files.items()):
        ov = overlays[key]
        for fname in sorted(set(fnames)):
            text = ov.src(fname)
            if text is None:
                continue
            sub_drivers, chain_fns = file_machines(text)
            if not chain_fns:
                continue
            chain = build_chain(ov, fname, chain_fns, sub_drivers,
                                file_enums.get(fname, {}), sfx_enum,
                                vib_enum)
            if chain:
                chains[key] = chain

    # W135-A2: the fn -> [dms,...] map (the corpus driver fns — the
    # camera census's `dms` flag: the sites the port's walk replays)
    corpus_fn_map = {}
    for base in drivers:
        for _okey, _fname, fn, _dsteps in drivers[base]["fns"]:
            corpus_fn_map.setdefault(fn, [])
            if base not in corpus_fn_map[fn]:
                corpus_fn_map[fn].append(base)

    sem = {}
    census = []
    for base in sorted(drivers):
        entry = {"overlays": drivers[base]["overlays"],
                 "driverFns": ["%s:%s" % (f, n) for _, f, n, _s in
                               drivers[base]["fns"]],
                 "msgs": [], "sfxCalls": [], "charaStates": [],
                 "spawns": [], "waits": [], "arrays": {}, "texts": {},
                 "timerSteps": [], "animTimers": [], "stepInc": [],
                 "fades": [],
                 "crossfades": [], "stepReset": [], "gaps": [],
                 # W152: the per-case control-flow verdict (the engine's
                 # break/fall-through law — see compute_case_falls)
                 "falls": [],
                 # W171: the LensFlare_LensFlareDisable/Enable rows (the
                 # flare + water-shimmer inhibit boolean)
                 "lensFlares": [],
                 # W172: the WorldEnv_PresetsSet(idx0, idx1) rows (the
                 # instant world-env pair swap)
                 "worldEnvPairs": [],
                 # W179: the WorldGfx_CharaModelTransparentSet /
                 # CharaModelMaterialSet rows (the whole-model
                 # semi-transparency toggle + the one ABR switch)
                 "charaTransparents": [],
                 "charaMaterialSets": [],
                 # W179 (AQRM fire audit): the cutscene fire lit/kill rows
                 # (the emitter start + the all-slot clear)
                 "fireStarts": [], "fireKills": [],
                 # W197 (vfxwire): the cutscene smoke stage rows (the
                 # func_800E7944 family -- AMUSE1's parasite smoke)
                 "smokeStages": [],
                 # W207 (ENDSNOW): the cutscene weather rows (the END
                 # family's EnvironmentSet/SystemUpdate pair + RSU's own
                 # D0B18 cross-fade)
                 "weathers": [],
                 # W181 (S6): the cutscene blood rows (the splash/pool/
                 # clear of the func_8005F6B0/func_800625F4/func_8005E70C
                 # family)
                 "bloodSplashes": [], "bloodPools": [], "bloodClears": [],
                 # W199 (the UFO spawn audit): the five Channeling-Stone
                 # drivers' per-frame saucer spawn rows (the per-step
                 # sizes/jitter/arg3 form + the emitter count; the
                 # UFO5 post-switch tail rows carry the skip gate)
                 "ufoSpawns": [],
                 # W201 (hum): the five Channeling-Stone drivers' looping
                 # Sfx_Unk1467 saucer-hum rows (the per-tick
                 # Sd_SfxAttributesUpdate envelope + wobble + the
                 # key-off verdict; ONE row per driver fn)
                 "humLoops": [],
                 # W135-A6: the ending family's second Bgm row class +
                 # the pad-vibration rows
                 "newSongs": [], "rumbles": [], "vibPlays": [],
                 # W181 (S3/BGM): the sticky map-header Bgm_SongChange
                 # rows (the post-cutscene map keeps the target)
                 "songChanges": [],
                 "stepSet": [], "audioGates": [],
                 "dmsReads": [], "charaClears": [], "awaitAnims": [],
                 # W155: the Model_AnimFlagsSet/Clear AnimFlag_Visible
                 # rows — the chara DRAW gate (game_sys_states.c:173 /
                 # npc_main.c:362)
                 "animFlags": [],
                 # W155: the Sfx_WithFlagsPlay positional rows (sfx.c:151-204)
                 "sfxPoses": [],
                 "timerSets": [], "fnGroups": [],
                # W170 (lightIntensity audit): the case bodies' own
                # g_SysWork.lightIntensity = Q12(x) writes — the WORLD
                # LIGHT multiplier (effects.c:476-478)
                "lightIntensities": [],
                # W197-LIGHT (lightSets audit): the case bodies' FIXED
                # light-pose writes (Math_Vector3Set/SetSVectorFast pairs
                # + the SQSU struct form), the AMUSE1 finale ORBIT's
                # angle-state writes and its one orbit-pose row
                "lightSets": [], "lightOrbitParams": [],
                "lightOrbits": [],
                 # W148: the per-tick SubCharacter fade factor rows
                 # (timer_C6 — the WorldGfx_CharaDraw dim law)
                 "timerC6s": [],
                 # W135-A1: the pre-switch skip gates
                 "skipGates": [],
                 # W134-A7: the new classes
                 "spawns2": [], "dmsLoads": [], "fxFlags": [],
                 "machineSets": [], "flagWrites": [],
                 "dmsIndexWrites": [],
                 # W135-A2 (A5 D5/D6/D4): the scripted-camera rows —
                 # camSets[] (posSet/lookSet/targetSet/watchSet — the
                 # wrappers events_util.c:582-713 + the direct vcUser*
                 # forms), boneCams[] (the 5 Vc_SetLookAtMatFromBoneCoord
                 # shots, vc_main.c:149-162), camShifts[] (the UFO3 world
                 # shift, map5_s01.c:1044-1049), lookAtPointAlts[] (the
                 # HIDDEN1 tail form — data only)
                 "camSets": [], "boneCams": [], "camShifts": [],
                 "heroRotYs": [], "lookAtPointAlts": []}
        # W128-C: the per-DMS step ranges (the interleaved fn chains) —
        # carried verbatim into the JSON (the gate's own sweep reads it;
        # the first range's low end is the entry's START step: the engine
        # does NOT reset sysStateSteps[0] at a mid-fn DMS swap — the
        # counter continues across the swap; SysWork_StateStepSet zeroes
        # it only at a driver-FN boundary, game.h:476-503).
        _dsteps = [s for _k, _f, _n, s in drivers[base]["fns"] if s]
        if _dsteps:
            entry["driverSteps"] = _dsteps[0]
            entry["startStep"] = _dsteps[0][0][0]
        # W127/F3: per-fn row groups — the sequential sub-drivers (AQRM
        # 2 fns, LAST5 2, PARK 4) carry SEPARATE switch(sysStateSteps[0])
        # graphs in the same DMS: the flat step space frankensteins them
        # (fn1's row at step N shadows fn2's row at step N). The twin
        # overlays (NURSE1@S01/S02, DRIVR, NURSE2) compile the SAME
        # driver body twice — their row CONTENT is identical (minus the
        # overlay-specific symbol names/msg indices and the provenance)
        # — content-equal groups collapse to one (the twin-dedupe law).
        # THE TWIN RULE: two fns in DIFFERENT overlays whose (kind, step,
        # value)-multisets match are the same driver body compiled twice
        # (the S02 twin's msg 111 IS S01's msg 17 — the same string, the
        # overlay's own table numbering); same-overlay fns are always
        # SEQUENTIAL sub-drivers, never collapsed.
        def twin_key(r):
            k = r["kind"]
            if k in ("msg", "msgPlain"):
                return (k, r["step"], bool(r.get("plain")),
                        r.get("timerGuardQ12"))
            if k == "charaState":
                return (k, r["step"], r["target"], r["state"])
            if k in ("spawn", "load", "fsimage"):
                return (k, r["step"], r.get("chara"))
            if k == "wait":
                return (k, r["step"], r["seconds"])
            if k == "sfxCall":
                return (k, r["step"], r["sfxId"])
            if k == "timer":
                return (k, r["step"], r["rateQ12"], r["fromQ12"],
                        r["capQ12"], r["clampToEnd"], r["autoAdvance"])
            if k == "fade":
                return (k, r["step"], r["fadeOut"], r["fadeTimestepF"])
            if k == "crossfade":
                return (k, r["step"], r["bgm"])
            if k == "bgmNewSong":
                return (k, r["step"], r["bgm"])
            # W181 (S3/BGM): the sticky map-header write's twin sig
            if k == "songChange":
                return (k, r["step"], r["bgm"])
            if k == "rumble":
                return (k, r["lo"], r["hi"])
            if k == "vibPlay":
                return (k, r["step"], r["scriptIdx"], r["strength"])
            if k == "stepInc":
                return (k, r["step"])
            if k == "stepReset":
                return (k, r["step"])
            if k == "stepSet":
                return (k, r["step"], r["target"], r["cond"])
            if k == "skipGate":
                return (k, r["step"], r["action"], r["target"],
                        r["stepLo"], r["stepHi"],
                        r["loStrict"], r["hiStrict"])
            if k == "audioGate":
                return (k, r["step"], r["class"], r["cmp"], r["state"])
            if k == "dmsRead":
                return (k, r["step"], r["npc"], r["name"])
            if k == "charaClear":
                return (k, r["step"], r["npc"])
            if k == "animFlag":
                return (k, r["step"], r["target"], r["set"])
            if k == "sfxPos":
                return (k, r["step"], r["sfxEnum"], r["x"], r["y"], r["z"],
                        r["volQ8"], r["flags"])
            if k == "timerC6":
                return (k, r["step"], r["npc"], r["op"],
                        r.get("rateF"), r.get("valueQ12"),
                        r.get("capQ12"), r.get("floorQ12"))
            if k == "awaitAnim":
                return (k, r["step"], r["target"], r["state"],
                        r["form"])
            if k == "timerSet":
                return (k, r["step"], r["valueQ12"], r.get("guard"))
            # W179: the chara-transparency rows' twin sigs
            if k == "charaTransparent":
                return (k, r["step"], r.get("chara"), r.get("set"))
            if k == "charaMaterialSet":
                return (k, r["step"], r.get("chara"),
                        r.get("blendMode"))
            # W134-A7: the new classes
            if k in ("modelLoad", "slotSpawn"):
                return (k, r["step"], r.get("charaId"), r.get("slot"))
            if k in ("anmSwap", "anmRestore"):
                return (k, r["step"])
            if k == "slotDespawn":
                return (k, r["step"], r.get("slot"))
            if k == "dmsLoad":
                return (k, r["step"], r.get("file"))
            if k == "fxFlag":
                return (k, r["step"], r.get("value"))
            if k == "dmsIndex":
                return (k, r["step"], r.get("value"))
            if k == "machineSet":
                return (k, r["step"], r.get("write"))
            if k == "flagWrite":
                return (k, r["step"], r.get("op"), r.get("flag"))
            if k == "call":
                return (k, r["step"], r.get("callee"))
            # W135-A2: the camera rows — the twin-overlay content sigs
            if k in ("camPosSet", "camLookSet"):
                return (k, r["step"], bool(r.get("isConst")),
                        r.get("warp"),
                        tuple(r.get("posQ12") or []),
                        tuple(r.get("offQ12") or []))
            if k in ("targetSet", "watchSet"):
                return (k, r["step"], r.get("tgt"), r.get("warp"),
                        bool(r.get("feed")))
            if k == "boneCam":
                return (k, r["step"], r.get("bone"),
                        tuple(r.get("posQ12") or []))
            if k == "camShift":
                return (k, r["step"], r.get("target"), r.get("axis"),
                        r.get("deltaQ12"))
            if k == "heroRotY":
                return (k, r["step"], r.get("deltaQ12"))
            if k == "lookAtPointAlt":
                return (k, r["step"])
            # W179 (AQRM fire audit): the cutscene fire lit/kill rows
            if k == "fireStart":
                return (k, r["step"], r.get("cfg"), r.get("mode"))
            if k == "fireKill":
                return (k, r["step"])
            # W197 (vfxwire): the smoke stage rows dedupe on the site
            # identity (the step + the stage; the follow target rides the
            # stage)
            if k == "smokeStage":
                return (k, r["step"], r.get("stage"))
            # W207 (ENDSNOW): the weather rows dedupe on the full site
            # identity (the form + the step + the args — the twin-overlay
            # drivers would double-carry the same fn's rows)
            if k == "weather":
                return (k, r["step"], r.get("form"), r.get("arg0"),
                        r.get("arg1"), r.get("stepGe", -1))
            # W181 (S6): the blood rows dedupe on the full site identity
            # (the step + the args + the position semantics)
            if k == "bloodSplash":
                return (k, r["step"], r.get("size"), r.get("type"),
                        r.get("posMode"), r.get("repeat"))
            if k == "bloodPool":
                return (k, r["step"], r.get("x"), r.get("z"),
                        r.get("radius"), r.get("colorArg"),
                        r.get("growthArg"))
            if k == "bloodClear":
                return (k, r["step"], r.get("filtered"))
            # W199: the UFO spawn rows dedupe on the full site identity
            # (the step + the args + the emitter count; the tail rows
            # carry their step per the equality fan-out)
            if k == "ufoSpawn":
                return (k, r["step"], r.get("sizeQ12"),
                        r.get("jitterQ12"), r.get("flags"),
                        r.get("emitters"), r.get("tail", 0))
            # W201: the hum rows dedupe on the full law identity (the
            # envelope constants + the wobble form + the key-off)
            if k == "humLoop":
                return (k, r.get("sfxId"), r.get("fadeForm"),
                        r.get("wobble"), r.get("keyOff"),
                        r.get("initAtt"), r.get("rampUpRateQ12"),
                        r.get("rampUpCapQ12"), r.get("rampDownRateQ12"),
                        r.get("timerPhase"), r.get("doubleDt"))
            return (k, r["step"])
        fn_sigs = {}          # canonical content sig -> group idx
        fn_twin_sigs = {}     # (overlay, twin sig) -> group idx
        for okey, fname, fn, dsteps in drivers[base]["fns"]:
            ov = overlays[okey]
            rows, resets, err = sweep_driver(
                ov, fname, fn, file_enums.get(fname, {}), sfx_enum,
                vib_enum)
            if rows is None:
                entry["gaps"].append("%s: %s" % (fn, err))
                errors.append("%s/%s: %s" % (okey, base, err))
                continue
            if dsteps:
                # W128-C: the interleaved-fn per-DMS attribution — keep
                # only this DMS's case ranges (step < 0 rows are fn-level:
                # the pre-switch guards + the default-clause END markers
                # belong to every file the fn drives).
                rows = [r for r in rows if r["step"] < 0 or
                        any(lo <= r["step"] <= hi for lo, hi in dsteps)]
            sig_rows = []
            for r in rows:
                r2 = {k: v for k, v in r.items()
                      if k not in ("cite", "fn", "overlay", "pages",
                                   "audioCmds", "audioIdxReset",
                                   "audioAdjacent", "text", "guard",
                                   "line")}
                sig_rows.append(json.dumps(r2, sort_keys=True))
            # the CONTENT sig alone (twin overlays carry different fn/file
            # names for the SAME driver body — NURSE1's func_800D725C @
            # map7_s01_2.c vs func_800DA248 @ map7_s02_2.c; the tuple
            # itself is the dict key — content EQUALITY, no hashing)
            sig = tuple(sig_rows)
            twin_sig = tuple(sorted(twin_key(r) for r in rows))
            gidx = fn_sigs.get(sig)
            if gidx is None:
                # the TWIN RULE: a fn in a DIFFERENT overlay whose
                # (kind, step, value) multiset matches an existing
                # group is the same driver body (the S02 twin) — its
                # rows ride the FIRST group's step space; the loader's
                # per-row dedupe keeps the first overlay's rows armed.
                for (ovk, tsig), g in fn_twin_sigs.items():
                    if tsig == twin_sig and ovk != okey:
                        gidx = g
                        break
            if gidx is None:
                gidx = len(entry["fnGroups"])
                entry["fnGroups"].append(
                    {"fn": "%s:%s" % (fname, fn), "overlay": okey})
                fn_twin_sigs[(okey, twin_sig)] = gidx
            fn_sigs[sig] = gidx
            for r in rows:
                r["fnGroup"] = gidx
            # W152: THE CASE-CONTROL-FLOW rows — one verdict per case
            # step of THIS fn (the twin's rows ride the first group's
            # step space exactly like the content rows above; the loader
            # dedupes on (step, fnGroup)).
            for fr in compute_case_falls(ov, fname, fn,
                                         file_enums.get(fname, {})):
                if dsteps and fr["step"] >= 0 and not any(
                        lo <= fr["step"] <= hi for lo, hi in dsteps):
                    continue
                fr["fnGroup"] = gidx
                fr["overlay"] = okey
                entry["falls"].append(fr)
            for r in rows:
                k = r["kind"]
                r["overlay"] = okey
                if k in ("msg", "msgPlain"):
                    if k == "msgPlain":
                        # the audio-less message gate: audioCmds: []
                        r["audioCmds"] = []
                        entry["msgs"].append(r)
                        continue
                    arr = r["audioArr"]
                    if arr not in entry["arrays"]:
                        va, count, how, acite = ov.array_len(arr)
                        if va is None:
                            entry["gaps"].append(
                                "%s: array %s has no VA (sym + auto-name "
                                "both miss)" % (fn, arr))
                            vals = []
                        else:
                            vals = ov.read_u16s(va, count)
                            if vals is None:
                                entry["gaps"].append(
                                    "%s: array %s unreadable in BIN" %
                                    (fn, arr))
                                vals = []
                        # W127/F9: THE READ-PAST TAIL — the engine's u8
                        # audioIdx cursor reads PAST the array when the
                        # page-finishes exceed the array length (the u16s
                        # BEYOND the array are the adjacent .data —
                        # NURSE1's 13th page-finish fires audioCmds[12] =
                        # 4665 = D_800E1500's first entry, map7_s01 .data).
                        # The 16-entry window is the honest bound (the
                        # engine's own byte stream; only the values in it
                        # are reachable before the walk's END).
                        adj = (ov.read_u16s(va + 2 * len(vals), 16)
                               if va is not None and vals else None)
                        entry["arrays"][arr] = {
                            "va": va, "count": len(vals), "how": how,
                            "overlay": okey, "cite": acite,
                            "values": vals,
                            "adjacent": adj or []}
                    r["audioCmds"] = list(entry["arrays"][arr]["values"])
                    r["audioAdjacent"] = list(
                        entry["arrays"][arr]["adjacent"])
                    iv = r.get("audioIdxVar")
                    if iv in resets:            # the `= 0` reset cite
                        r["audioIdxReset"] = resets[iv]
                    # W161-F3 scope: the guard is emitted for AMUSE1 only
                    if base != "AMUSE1":
                        r.pop("timerGuardQ12", None)
                        r.pop("timerGe", None)
                    entry["msgs"].append(r)
                elif k == "sfxCall":
                    entry["sfxCalls"].append(r)
                elif k == "charaState":
                    entry["charaStates"].append(r)
                elif k in ("spawn", "load", "fsimage"):
                    entry["spawns"].append(r)
                elif k == "wait":
                    entry["waits"].append(r)
                elif k == "timer":
                    entry["timerSteps"].append(r)
                elif k == "animTimer":
                    entry["animTimers"].append(r)
                elif k == "stepInc":
                    entry["stepInc"].append(r)
                elif k == "fade":
                    entry["fades"].append(r)
                elif k == "crossfade":
                    entry["crossfades"].append(r)
                elif k == "bgmNewSong":
                    entry["newSongs"].append(r)
                elif k == "songChange":
                    entry["songChanges"].append(r)
                elif k == "rumble":
                    entry["rumbles"].append(r)
                elif k == "vibPlay":
                    entry["vibPlays"].append(r)
                elif k == "stepReset":
                    entry["stepReset"].append(r)
                elif k == "stepSet":
                    entry["stepSet"].append(r)
                elif k == "skipGate":
                    entry["skipGates"].append(r)
                elif k == "audioGate":
                    entry["audioGates"].append(r)
                elif k == "dmsRead":
                    entry["dmsReads"].append(r)
                elif k == "charaClear":
                    entry["charaClears"].append(r)
                elif k == "animFlag":
                    entry["animFlags"].append(r)
                elif k == "sfxPos":
                    entry["sfxPoses"].append(r)
                elif k == "timerC6":
                    entry["timerC6s"].append(r)
                elif k == "awaitAnim":
                    entry["awaitAnims"].append(r)
                elif k == "timerSet":
                    entry["timerSets"].append(r)
                # W197-LIGHT (lightSets audit): the three families
                elif k == "lightSet":
                    entry["lightSets"].append(r)
                elif k == "lightOrbitParam":
                    entry["lightOrbitParams"].append(r)
                elif k == "lightOrbit":
                    entry["lightOrbits"].append(r)
                elif k == "animTimerClamp":
                    entry.setdefault("_animTimerClamps", []).append(r)
                elif k == "lightIntensity":
                    entry["lightIntensities"].append(r)
                elif k == "lensFlare":
                    entry["lensFlares"].append(r)
                elif k == "worldEnvPair":
                    entry["worldEnvPairs"].append(r)
                elif k == "charaTransparent":
                    entry["charaTransparents"].append(r)
                elif k == "charaMaterialSet":
                    entry["charaMaterialSets"].append(r)
                elif k == "fireStart":
                    entry["fireStarts"].append(r)
                elif k == "fireKill":
                    entry["fireKills"].append(r)
                # W197 (vfxwire): the cutscene smoke stage rows
                elif k == "smokeStage":
                    entry["smokeStages"].append(r)
                # W207 (ENDSNOW): the cutscene weather rows
                elif k == "weather":
                    entry["weathers"].append(r)
                # W181 (S6): the cutscene blood family
                elif k == "bloodSplash":
                    entry["bloodSplashes"].append(r)
                elif k == "bloodPool":
                    entry["bloodPools"].append(r)
                elif k == "bloodClear":
                    entry["bloodClears"].append(r)
                # W199 (the UFO spawn audit): the per-frame saucer rows
                elif k == "ufoSpawn":
                    entry["ufoSpawns"].append(r)
                # W201 (hum): the saucer-hum envelope rows (one per fn)
                elif k == "humLoop":
                    entry["humLoops"].append(r)
                # W134-A7: the new classes
                elif k in ("modelLoad", "slotSpawn", "anmSwap", "anmRestore",
                           "slotDespawn"):
                    entry["spawns2"].append(r)
                elif k == "dmsLoad":
                    entry["dmsLoads"].append(r)
                elif k == "fxFlag":
                    entry["fxFlags"].append(r)
                elif k == "machineSet":
                    entry["machineSets"].append(r)
                elif k == "flagWrite":
                    entry["flagWrites"].append(r)
                elif k == "dmsIndex":
                    entry["dmsIndexWrites"].append(r)
                # W135-A2 (A5 D5/D6/D4): the scripted-camera rows
                elif k in ("camPosSet", "camLookSet", "targetSet", "watchSet"):
                    entry["camSets"].append(r)
                elif k == "boneCam":
                    entry["boneCams"].append(r)
                elif k == "camShift":
                    entry["camShifts"].append(r)
                elif k == "heroRotY":
                    entry["heroRotYs"].append(r)
                elif k == "lookAtPointAlt":
                    entry["lookAtPointAlts"].append(r)
        # W134-A7 (gap 1b): THE DISPATCH FIELD per fnGroup — "event" (the
        # fn is in the overlay's g_MapEventFuncs[] table, entered by the
        # MAP_EVENTS scan — events_main.c:203-206) vs "sequential" (the
        # fn is in NO event row; it is called directly from another fn —
        # the ending master's dispatch). PARK's 4 fns are 4 separate map
        # events (A1 D-2a); AQRM's 2 parts are 2 events; the ending
        # family's sub-drivers are sequential. The cite is the event row
        # (header.c + map_events.c) or the call site.
        for g in entry["fnGroups"]:
            okey = g["overlay"]
            fn_short = g["fn"].split(":")[1]
            ov = overlays[okey]
            mefs = parse_map_event_funcs(ov)
            if fn_short in mefs:
                g["dispatch"] = "event"
                g["dispatchCite"] = mefs[fn_short][1]
                evs = event_rows_for(ov, fn_short)
                if evs:
                    g["events"] = evs
            else:
                callers = find_callers(ov, overlay_files.get(okey, ()),
                                       fn_short)
                if callers:
                    g["dispatch"] = "sequential"
                    fname_c, caller_fn, lineno_c = callers[0]
                    g["dispatchCite"] = ("src/maps/%s/%s:%d (%s calls %s)"
                                          % (okey.lower(), fname_c,
                                             lineno_c, caller_fn,
                                             fn_short))
                    g["calledBy"] = ["%s:%s" % (f, c) for f, c, _l in
                                     callers]
                else:
                    g["dispatch"] = "unattributed"
                    entry["gaps"].append(
                        "%s: neither a g_MapEventFuncs entry nor a called "
                        "fn (dispatch unattributed)" % fn_short)
        # W181 (the S3/BGM family remainder): THE EVENT-CHAIN CLASS —
        # the row's eventChain evidence (room_cutscene_table.json) names
        # the DETERMINISTIC scanner hand-offs: a link's fromFn ends with
        # its savegame flag set, and the very next gameplay tick's
        # MAP_EVENTS scan fires the link's toFn (EventTriggerType_Tick —
        # events_main.c:203-206; the UFO ending's fn0 default clause
        # flag-469 gate at map6_s02_2.c:558-561 -> MAP_EVENTS[10] ->
        # func_800D0500, whose :954 flag 588 -> MAP_EVENTS[8] ->
        # func_800D32D0 — the back-to-back ending sequence the engine
        # never interrupts). The class is a THIRD dispatch verdict:
        # "event-chain" — the fns ARE separate g_MapEventFuncs rows
        # (the "event" evidence above stays on the group) but the chain
        # is deterministic on the ending path, so the compiled class is
        # the SEQUENTIAL hand-off for EVERY member of the chain, the
        # terminal toFn included (the walk chains fn0 -> fn1 -> fn2 —
        # gen_cutscene_drivers compiles disp 0; a terminal left "event"
        # would END the walk at its predecessor's END and never run the
        # chain's own last cases, e.g. the aftermath's Track5 row). The
        # chainLink rides each fromFn with its OUTGOING hand-off and
        # each terminal toFn with its incoming one; a fn of the driver
        # row that is NO link's endpoint stays "event" (PARK's four
        # independent events carry no eventChain).
        ech = event_chains.get(base)
        if ech:
            links = {l.get("fromFn"): l for l in (ech.get("links") or [])}
            inlinks = {l.get("toFn"): l for l in (ech.get("links") or [])}
            for g in entry["fnGroups"]:
                fn_short = g["fn"].split(":")[1]
                if fn_short in links:
                    l = links[fn_short]
                    g["dispatch"] = "event-chain"
                    g["chainLink"] = {
                        "flag": l.get("flag"),
                        "setCite": l.get("setCite"),
                        "handoffCite": l.get("handoffCite"),
                        "toFn": l.get("toFn"),
                    }
                elif fn_short in inlinks:
                    l = inlinks[fn_short]
                    g["dispatch"] = "event-chain"
                    g["chainLink"] = {
                        "enteredBy": l.get("fromFn"),
                        "flag": l.get("flag"),
                        "handoffCite": l.get("handoffCite"),
                    }
        # W134-A7 (gap 1): THE MASTER-CHAIN field — every driver of an
        # overlay with a D_800F4805 dispatch machine carries the whole
        # ending-chain graph (the master + the dispatchers + the flag
        # branches + the chain's own rows).
        for okey in entry["overlays"]:
            if okey in chains:
                entry["chain"] = chains[okey]
                break
        # W181 (S3, sub-bug 3): THE CHAIN-MASTER CROSSFADE COMPILES ONTO
        # THE VIAL-BRANCH DRIVER as a DEFAULT-CLAUSE row (step -1, law 2).
        # The engine (map7_s03_3.c): the master func_800E3390's case-6
        # Bgm_CrossfadeToTrack(BgmCmd_Track40) (:5365) sits PAST the
        # finale — the plain walk NEVER reaches it (case 3's vial leg
        # runs func_800E514C = LAST3, whose own default bumps D_800F4805
        # 3 -> 4 (:6571-6572), and state 4 matches no case label -> the
        # master default :5520 ENDS the chain); the row is the SKIP
        # path's own form — the pre-switch gate (:5261-5267, 0 < state <
        # 4 -> = 5) jumps to case 5, whose vial leg ++ -> 6 (:5356)
        # FALLS THROUGH into the crossfade with Track40 already active
        # from LAST3's own case-21 Bgm_NewSongPlay (:6262) -> the
        # Sd_ActiveBgmCheck-false no-op (bgm_utils.c:34-38). The no-vial
        # default (case 3 else -> func_800E70F0) never reaches 6 either.
        # The port therefore rides the row on the VIAL driver (the
        # branch's true-leg fn's OWN fn group) as the walk-END default
        # clause (step -1 — the same -1 form the sub-driver default bump
        # and the sem default-clause SD_Call rows ride), a THIRD law
        # class: law 0 = Bgm_CrossfadeToTrack, law 1 =
        # Bgm_NewSongPlay, law 2 = the chain-master class (a crossfade
        # the WALK fires at its END). The conditions, both verbatim:
        # (a) a chain branch whose TRUE leg is one of THIS driver's own
        # fns (LAST3's func_800E514C — the branch's state-3 vial leg),
        # (b) the master's own write INTO the crossfade's state is that
        # same flag's "++" (case 5's vial ++ -> 6) — the walk-END
        # placement follows the leg that increments into the row.
        ch = entry.get("chain") or {}
        if ch.get("crossfades"):
            own = [g["fn"].split(":")[1]
                   for g in entry["fnGroups"]]
            for cf in ch["crossfades"]:
                st = cf.get("step")
                if st is None:
                    continue
                for br in (ch.get("branches") or []):
                    if br.get("true") not in own:
                        continue
                    flag = br.get("flag") or ""
                    into = [m for m in (ch.get("machineSets") or [])
                            if m.get("machine") == ch.get("master")
                            and m.get("step") == st - 1
                            and m.get("write") == "++"
                            and flag in (m.get("guard") or "")]
                    if not into:
                        continue
                    fg = own.index(br["true"])
                    entry["crossfades"].append({
                        "bgm": cf.get("bgm", ""),
                        "cite": cf.get("cite", ""),
                        "fn": br["true"],
                        "fnGroup": fg,
                        "kind": "crossfade",
                        "law": 2,
                        "machine": cf.get("machine",
                                          ch.get("master", "")),
                        "overlay": entry["overlays"][0]
                        if entry["overlays"] else None,
                        "step": -1,
                    })
                    break
        # W134-A7 (gap 1): the per-driver DMS-load flag pairs — the
        # sub-drivers' own guarded loads (func_800E62CC case 38's
        # ENDAA/ENDBA by EventFlag_449, func_800E4714 case 29's
        # LAST3/LAST5 by the vial flag, func_800E7380 case 11's ENDC
        # only-if-449 — the ending family's in-driver container swaps).
        if entry["dmsLoads"]:
            entry["loadBranches"] = pair_flag_branches(
                entry["dmsLoads"], "file")
            for br in entry["loadBranches"]:
                br["trueLoad"] = br.pop("true")
                if "false" in br:
                    br["falseLoad"] = br.pop("false")
                if "falseCite" in br:
                    br["falseLoadCite"] = br.pop("falseCite")
            # merge the sub-driver pairs into the overlay's chain graph
            # (dedupe by (fn, state, flag) — the entry's own rows)
            for okey in entry["overlays"]:
                if okey not in chains:
                    continue
                ch = chains[okey]
                have = {(b.get("fn"), b.get("state"), b.get("flag"))
                       for b in ch.get("loadBranches", [])}
                for br in entry["loadBranches"]:
                    k = (br.get("fn"), br.get("state"), br.get("flag"))
                    if k not in have:
                        ch.setdefault("loadBranches", []).append(br)
                        have.add(k)
                break
        # message texts for the referenced indices (per overlay) + the
        # FULL page lists (the message = consecutive strings until the
        # ~E page; map_msg.c's g_MapMsg_CurrentIdx++ walk, text_draw.h's
        # MAP_MSG_CODE_END 'E' law) — the pages fire one audioCmd each
        # (Event_DisplayMapMsgWithAudio's Finish return per page).
        need = {}
        for r in entry["msgs"]:
            if r.get("msgIdx") is not None:
                need.setdefault(r["overlay"], set()).add(r["msgIdx"])
        for okey, idxs in need.items():
            ov = overlays[okey]
            mm = map_messages(ov)
            if mm is None:
                entry["gaps"].append("%s: no MAP_MESSAGES sym" % okey)
                continue
            va, ptrs, mmcite = mm
            entry["texts"]["%s|MAP_MESSAGES" % okey] = {
                "va": va, "count": len(ptrs), "cite": mmcite}
            for i in sorted(idxs):
                if i >= len(ptrs):
                    entry["gaps"].append("%s: msgIdx %d >= table len %d"
                                         % (okey, i, len(ptrs)))
                    continue
                s = cstring(ov, ptrs[i])
                if s is None:
                    entry["gaps"].append("%s: string @%d unreadable"
                                          % (okey, i))
                    continue
                entry["texts"]["%s|%d" % (okey, i)] = s
        # the pages[] per msg row: walk from msgIdx until the ~E page
        # (inclusive; a missing ~E caps at 64 pages — the honest bound,
        # a gap is recorded). W127/F4: the engine's page chain is
        # UNBOUNDED (map_msg.c:229-283 g_MapMsg_CurrentIdx++ — no cap;
        # the old 8-page bound truncated 17 msg rows: SIP 37/52/63x2,
        # AQSH1 50/61/76, CAFE 25, HIDDEN1 47, HP1F03 23, HSPTL4 16,
        # HSPTL5 70, HSPTL6 16, LAST12 35, POOL1 19, AMUSE2/2B 62).
        PAGE_BOUND = 64
        for r in entry["msgs"]:
            r["pages"] = []
            i = r.get("msgIdx")
            ov = overlays.get(r["overlay"])
            if i is None or ov is None:
                continue
            mm = map_messages(ov)
            if mm is None:
                continue
            _, ptrs, _ = mm
            n = 0
            while i is not None and 0 <= i < len(ptrs) and n < PAGE_BOUND:
                s = cstring(ov, ptrs[i])
                if s is None:
                    break
                r["pages"].append(s)
                n += 1
                if "~E" in s:
                    break
                i += 1
            if n >= PAGE_BOUND and r["pages"] and "~E" not in r["pages"][-1]:
                entry["gaps"].append(
                    "%s: msgIdx %d page run hit the 64-page bound with no "
                    "~E (the walk stopped early)" % (r["overlay"],
                                                        r.get("msgIdx")))
        # W127/F5: THE SHARED MAP-OBJECTS ATTRIBUTION — the map7_s03
        # finale drivers (LAST3/4/5/12, ENDAA/AB/BA/BB/C) have NO dmsRead
        # sites of their own: their NPC slots are driven by the SHARED
        # Map_CutsceneObjectsUpdate tail (map7_s03_3.c:5187-5246 —
        # NPC0 <- SIBYL/LITL, NPC1 <- DARIA, NPC2 <- ARSIA/BOS,
        # NPC3 <- KAU, NPC4 <- MAR, NPC5 <- BAR, the engine's own slot
        # statement). Attach that fn's reads to every driver of the same
        # overlay FILE whose own dmsReads list is empty (the fallback
        # chain: own reads > shared map reads > the DMS roster order).
        if not entry["dmsReads"]:
            okey0, fname0, _fn0 = drivers[base]["fns"][0][:3]
            ov0 = overlays[okey0]
            text0 = ov0.src(fname0)
            if text0 and "Map_CutsceneObjectsUpdate" in text0:
                body0 = find_function(text0, "Map_CutsceneObjectsUpdate")
                if body0:
                    for lineno, line, case, guard in sweep_cases(
                            body0, file_enums.get(fname0, {})):
                        m = CALL_PATTERNS["dmsRead"].search(line)
                        if not m:
                            continue
                        entry["dmsReads"].append({
                            "kind": "dmsRead", "step": -2,
                            "npc": int(m.group(2)), "name": m.group(3),
                            "cite": "src/maps/%s/%s:%d "
                                    "(Map_CutsceneObjectsUpdate — the "
                                    "shared tail)" % (ov0.key.lower(),
                                                      fname0, lineno),
                            "fn": "Map_CutsceneObjectsUpdate",
                            "overlay": okey0})
                    if entry["dmsReads"]:
                        # NOTE the shared table's slot 0 carries TWO names
                        # (SIBYL then LITL — the boss-chain Cybil and the
                        # endings' Lisa; each read is gated by its own
                        # g_Cutscene_Update* flag in the engine). The walk
                        # takes the FIRST read per slot; the doc carries
                        # both rows so a future wave can gate them by the
                        # per-ending flags.
                        pass
        # W136-T4: THE SHARED CAMERA-FEED ATTRIBUTION — the map7_s03
        # finale drivers (LAST3/4/5/12, ENDAA/AB/BA/BB/C) have no
        # per-driver feed tail of their own: their camera comes from
        # the SAME shared Map_CutsceneObjectsUpdate block the dmsReads
        # ride (the `if (g_Cutscene_Timer >= Q12(0.0f))` body at
        # map7_s03_3.c:5190: vcChangeProjectionValue(Dms_CameraTargets
        # Get(...)) :5236 + the vcUserCamTarget(&g_Cutscene_Camera
        # PositionTarget, NULL, true)/vcUserWatchTarget(...) pair
        # :5237-5238 — the SAME feed form the per-driver tails carry,
        # map0_s00_2.c:231-232; every ending driver fn calls
        # Map_CutsceneObjectsUpdate() at its post-switch tail, e.g.
        # func_800E3F30's :5525). Attach the feed markers (the same
        # targetSet/watchSet rows the per-driver tails carry) to EVERY
        # fn group — the shared update feeds the camera regardless of
        # which fn is current, every tick the timer is >= 0 (the same
        # fallback-chain law the dmsReads attribution follows: own
        # feed > the shared tail). Without them the walk never arms
        # semFeedFn[] for the ending family and the DMS camera stays
        # (0,0,0) — the degenerate uniform frame.
        if not any(r.get("feed") for r in entry["camSets"]):
            okey0, fname0, _fn0 = drivers[base]["fns"][0][:3]
            ov0 = overlays[okey0]
            text0 = ov0.src(fname0)
            if text0 and "Map_CutsceneObjectsUpdate" in text0:
                body0 = find_function(text0, "Map_CutsceneObjectsUpdate")
                if body0:
                    feed_rows = []
                    for lineno, line, case, guard in sweep_cases(
                            body0, file_enums.get(fname0, {})):
                        m = CALL_PATTERNS["vcUserCam"].search(line)
                        if m:
                            feed_rows.append(_vc_user_row(
                                "targetSet", -2, split_args(m.group(1)),
                                "src/maps/%s/%s:%d (Map_CutsceneObjects"
                                "Update — the shared feed tail)" %
                                (ov0.key.lower(), fname0, lineno),
                                "Map_CutsceneObjectsUpdate"))
                            continue
                        m = CALL_PATTERNS["vcUserWatch"].search(line)
                        if m:
                            feed_rows.append(_vc_user_row(
                                "watchSet", -2, split_args(m.group(1)),
                                "src/maps/%s/%s:%d (Map_CutsceneObjects"
                                "Update — the shared feed tail)" %
                                (ov0.key.lower(), fname0, lineno),
                                "Map_CutsceneObjectsUpdate"))
                    if any(r.get("feed") for r in feed_rows):
                        for g in range(len(entry["fnGroups"])):
                            for r in feed_rows:
                                if not r.get("feed"):
                                    continue   # the scripted forms stay
                                               # honest data, not markers
                                rr = dict(r)
                                rr["fnGroup"] = g
                                rr["overlay"] = okey0
                                entry["camSets"].append(rr)
        # W187: THE ANIM-TIMER FOLD — KITCHEN1's own clock rows take the
        # case's cap-if over (the engine's advance sits INSIDE the cap-if of
        # the SAME case: `if (g_Cutscene_Timer > Q12(N)) { [clamp] [SD_Call]
        # SysWork_StateStepIncrement(0); }`, map7_s02_2.c:1490-1493/:1543-
        # 1546/:1552-1555). The folded stepInc row is DROPPED (the same law
        # as the timer autoAdvance's own paired-stepInc drop), the clamp
        # record folds into clampToEnd, and an sfxCall row whose cite sits
        # AFTER the anim write inside the same case folds into sfxId (the
        # corpus's one site: case 7's SD_Call(Sfx_XaAudio635) :1554).
        clamps = entry.pop("_animTimerClamps", [])
        if entry["animTimers"]:
            for at in entry["animTimers"]:
                at_line = int(re.search(r":(\d+)", at["cite"]).group(1))
                at["capQ12"] = -1
                at["clampToEnd"] = 0
                at["sfxId"] = -1
                for si in list(entry["stepInc"]):
                    if (si["fnGroup"] != at["fnGroup"] or
                            si["step"] != at["step"] or
                            not si.get("guard") or
                            "g_Cutscene_Timer >" not in si["guard"]):
                        continue
                    m = re.search(r"g_Cutscene_Timer > Q12\(\s*([\-\d.]+)f?\s*\)",
                                  si["guard"])
                    if not m:
                        continue
                    at["capQ12"] = q12_of(float(m.group(1).rstrip("f")))
                    entry["stepInc"].remove(si)
                    for cl in clamps:
                        if (cl["fnGroup"] == at["fnGroup"] and
                                cl["step"] == at["step"] and
                                cl["capQ12"] == at["capQ12"]):
                            at["clampToEnd"] = 1
                for sx in list(entry["sfxCalls"]):
                    if (sx["fnGroup"] != at["fnGroup"] or
                            sx["step"] != at["step"]):
                        continue
                    sx_line = int(re.search(r":(\d+)", sx["cite"]).group(1))
                    if sx_line > at_line:
                        at["sfxId"] = sx["sfxId"]
                        entry["sfxCalls"].remove(sx)
        sem[base] = entry
        census.append({
            "dms": base, "overlays": entry["overlays"],
            "driverFns": len(entry["driverFns"]),
            "msgs": len(entry["msgs"]),
            "audioArrays": len(entry["arrays"]),
            "audioCmdsUnique": sum(len(a["values"]) for a in
                                   entry["arrays"].values()),
            "sfxCalls": len(entry["sfxCalls"]),
            "charaStates": len(entry["charaStates"]),
            "spawns": len(entry["spawns"]),
            "waits": len(entry["waits"]),
            "timerSteps": len(entry["timerSteps"]),
            "animTimers": len(entry["animTimers"]),
            "stepInc": len(entry["stepInc"]),
            "fades": len(entry["fades"]),
            "crossfades": len(entry["crossfades"]),
            "newSongs": len(entry["newSongs"]),
            # W181 (S3/BGM): the sticky map-header write rows
            "songChanges": len(entry["songChanges"]),
            "rumbles": len(entry["rumbles"]),
            "vibPlays": len(entry["vibPlays"]),
            "stepReset": len(entry["stepReset"]),
            "stepSet": len(entry["stepSet"]),
            "skipGates": len(entry["skipGates"]),
            "audioGates": len(entry["audioGates"]),
            "dmsReads": len(entry["dmsReads"]),
            "charaClears": len(entry["charaClears"]),
            "awaitAnims": len(entry["awaitAnims"]),
            "timerSets": len(entry["timerSets"]),
            "timerC6s": len(entry["timerC6s"]),
            "fnGroups": len(entry["fnGroups"]),
            # W134-A7: the new classes
            "spawns2": len(entry["spawns2"]),
            "dmsLoads": len(entry["dmsLoads"]),
            "machineSets": len(entry["machineSets"]),
            "flagWrites": len(entry["flagWrites"]),
            "fxFlags": len(entry["fxFlags"]),
            "dmsIndexWrites": len(entry["dmsIndexWrites"]),
            # W135-A2: the scripted-camera rows
            "camSets": len(entry["camSets"]),
            "boneCams": len(entry["boneCams"]),
            "camShifts": len(entry["camShifts"]),
            "heroRotYs": len(entry["heroRotYs"]),
            "lookAtPointAlts": len(entry["lookAtPointAlts"]),
            # W179 (AQRM fire audit): the cutscene fire rows
            "fireStarts": len(entry["fireStarts"]),
            "fireKills": len(entry["fireKills"]),
            "smokeStages": len(entry["smokeStages"]),
            "weathers": len(entry["weathers"]),
            # W181 (S6): the cutscene blood rows
            "bloodSplashes": len(entry["bloodSplashes"]),
            "bloodPools": len(entry["bloodPools"]),
            "bloodClears": len(entry["bloodClears"]),
            # W199 (the UFO spawn audit): the per-frame saucer rows
            "ufoSpawns": len(entry["ufoSpawns"]),
            # W201 (hum): the saucer-hum envelope rows
            "humLoops": len(entry["humLoops"]),
            "gaps": len(entry["gaps"]),
        })
    # ---- W159: THE NPC ROSTER IS GLOBAL PER DRIVER FUNCTION ------------
    # ONE driver fn can drive SEVERAL DMS files (room_cutscene_table.json's
    # driverSteps splits its case graph per file: func_800E3EF4 = AMUSE2
    # cases 0-44 then AMUSE2B cases 45+). That split is correct for the
    # per-file TIMER/STEP schedules, but it is WRONG for the chara SPAWN
    # rows, because the NPC slot array the spawn mutates is ONE global:
    # Chara_Spawn (spawn.c:79-101) walks g_SysWork.npcs for the first slot
    # whose model.charaId == Chara_None and writes the chara there, and
    # Chara_ModelCharaIdClear (spawn.c:139) empties it again. The roster a
    # late case sees is therefore built by EVERY earlier case of the SAME
    # function, whichever DMS file that case belongs to.
    #
    # Proven, not assumed. The original code's own execution (the verbatim
    # harnesses/cutscene-emulator build of these very objects) runs
    # func_800E3EF4 from case 0 to case 66 for BOTH files:
    #   eng/AMUSE2.0.txt : idx1 charaId40 (Flauros) last tick1481 @step29
    #                      idx1 charaId30 (Dahlia)  last tick4581 @step66
    #                      idx0 charaId34 (Alessa)  last tick4581 @step66
    #   eng/AMUSE2B.0.txt: the identical four lines, the identical ticks
    # — i.e. AMUSE2 spawns Dahlia at case 45 (map6_s04_2.c:3036) and clears
    # her at case 66 (:3142), and AMUSE2B spawns Flauros at case 25 (:2914)
    # and clears him at case 29 (:2934). With the per-file split applied to
    # spawns[], AMUSE2 lost {kind:spawn, Chara_Dahlia, step 45} and AMUSE2B
    # lost {kind:spawn, Chara_Flauros, step 25} — 2 missing rows over the 50
    # driver bodies of the whole corpus.
    #
    # The consumer that breaks is the port's parse-time slot seeding
    # (sh1_dms.c:2483-2491 / :3083-3091): it seeds a DMS track's chara into
    # an NPC slot at parse time UNLESS the driver itself spawns that chara
    # (a kind==spawn row exists). With the row missing, the chara occupied a
    # slot from boot that the engine only fills mid-scene, so every later
    # slot-keyed law — Event_CharaAnimCmdExecute(CharaAnimCmd_SetState,
    # &NPC_CHARA(n)), Chara_ModelCharaIdClear(&NPC_CHARA(n)), the rebinds —
    # hit the WRONG actor ("incorrect character loading during cutscenes").
    #
    # The fix is the engine's own scope: the SPAWN rows (kind == "spawn",
    # the only class that occupies a slot) of one driver fn are shared by
    # every DMS that fn drives. Nothing else moves — the per-file timer and
    # state schedules stay split exactly as they were.
    _fn_bases = {}
    for base in sorted(sem):
        for f in sem[base]["driverFns"]:
            _fn_bases.setdefault(f, []).append(base)
    for f, bases in sorted(_fn_bases.items()):
        if len(bases) < 2:
            continue
        shared, seen = [], set()
        for b in bases:
            for r in sem[b]["spawns"]:
                if r.get("kind") != "spawn":
                    continue
                k = (r.get("fn"), r.get("step"), r.get("chara"))
                if k in seen:
                    continue
                seen.add(k)
                shared.append(r)
        if not shared:
            continue
        for b in bases:
            have = {(r.get("fn"), r.get("step"), r.get("chara"))
                    for r in sem[b]["spawns"] if r.get("kind") == "spawn"}
            for r in shared:
                k = (r.get("fn"), r.get("step"), r.get("chara"))
                if k in have:
                    continue
                rr = dict(r)
                rr["rosterSharedFrom"] = sorted(
                    x for x in bases
                    if any((y.get("fn"), y.get("step"), y.get("chara")) == k
                           for y in sem[x]["spawns"] if y.get("kind") == "spawn"))
                sem[b]["spawns"].append(rr)
                have.add(k)
                print("  [W159] roster row shared: %s <- %s @step %s (%s)"
                      % (b, r.get("chara"), r.get("step"), r.get("cite")))
    # ---- end W159 -------------------------------------------------------

    # W134-A7 (gap 4): THE NPC SETSTATE SUMMARY — the per-driver NPC-only
    # SetState rows (the runtime's k_dmsNpcSetStateFiles table source —
    # the GENERATED table since W134-W2a/5 (156e574), consumed at
    # sh1_dms.c:5654-5676 for all 44 drivers; A3 RC-5).
    # The rows are the charaStates[] entries whose target is an NPC slot
    # (the PLAYER rows stay in charaStates[] — the walk's own schedule).
    npc_set_state = {}
    for base in sorted(sem):
        rows = [{"step": c["step"], "fnGroup": c.get("fnGroup", 0),
                 "target": c["target"], "state": c["state"],
                 "fn": c["fn"], "overlay": c["overlay"], "cite": c["cite"]}
                for c in sem[base]["charaStates"]
                if str(c.get("target", "")).startswith("NPC")]
        npc_set_state[base] = {"count": len(rows), "rows": rows}
    doc = {
        "schema": "SH1X-DRIVERSEMANTICS",
        "version": 3,
        "source": (("silent-hill-decomp sweep of the 51 table rows / %d "
                    "driver functions in tools/room_cutscene_table.json "
                    % sum(len(v["fns"]) for v in drivers.values())) +
                   "(+ the W134-A7 master-chain machines) + the overlay "
                   "BIN reads (audioCmds u16 arrays + MAP_MESSAGES "
                   "strings at VA-0x800C9578, the W120 overlay-base law). "
                   "Every row carries a cite. steps: the driver case "
                   "number; -1 = the default clause; -2 = pre-switch. "
                   "waits seconds = the raw Q12 int (secondsF = the "
                   "float twin). Direct SD_Call sites are sfxCalls[] "
                   "(NOT msgs[]) — msgs[] stays strictly the "
                   "Event_DisplayMapMsgWithAudio sites; the emission "
                   "choice is documented here and in tools/glb_dms_"
                   "embed.py's law text. W127: stepSet[] = every "
                   "SysWork_StateStepSet(0,N)/Event_SysStateStepSet(false,"
                   "N) MAIN-step re-point (the JUMP law — the case graphs "
                   "are NOT linear step+1; target -1/NO_VALUE = the END); "
                   "`cond` classes the guard (unconditional / pad-skip / "
                   "savegame / audio / timer / counter) and `guard` "
                   "carries the verbatim C condition. W135-A1: "
                   "skipGates[] = the pre-switch Pad_ButtonClickedBind"
                   "(skip) blocks (31 driver fns; the A1 census §2.4): "
                   "each row carries the engine's own step window "
                   "[stepLo..stepHi] with the operators' strictness, the "
                   "action (set = SysWork_StateStepSet(0,N) / reset = "
                   "SysWork_StateStepReset() -> NO_VALUE -> the default "
                   "clause / setraw = the raw sysStateSteps[0] = N form), "
                   "the target, the nested step exclusions (AMUSE1's "
                   "!= 20 && != 22), the SD_Call(19)/SD_Call(0x13) XA "
                   "stop side, the savegame/helper/flag-var side rows, "
                   "and OPEN's skipBool (the default clause's unfreeze"
                   "(true) steering, map0_s00_2.c:199-215); the enum "
                   "tokens resolve through the FN-LOCAL typedefs (the "
                   "file-global parse would take the last same-name "
                   "enum — PARK's EventState_Skip = 3 vs the file's "
                   "later = 28). audioGates[] = the "
                   "Sd_AudioStreamingCheck() steps (`class` none = "
                   "advance when no XA line streams, playing = advance "
                   "when one does); a stepSet/stepInc row inside such a "
                   "case carries the gate's guard. W127/F3: fnGroups[] = "
                   "the ordered content-deduped driver-fn groups (the "
                   "sequential sub-drivers AQRM 2 / LAST5 2 / PARK 4 / "
                   "LAST12 2 — twin overlays collapse; W181: UFO5 3 — "
                   "the event-chain class); every row "
                   "carries fnGroup = its group. W134-A7: each fnGroup "
                   "carries `dispatch` = event (the fn is in the "
                   "overlay's g_MapEventFuncs[] — entered by the "
                   "MAP_EVENTS scan, events_main.c:203-206; PARK's four "
                   "fns are FOUR separate map events) or sequential "
                   "(called directly from another fn — the ending "
                   "master's dispatch; the cite is the call site). "
                   "W181: a THIRD class event-chain — the row's "
                   "eventChain evidence (room_cutscene_table.json) "
                   "names the DETERMINISTIC scanner hand-offs (a link's "
                   "fromFn ends with its savegame flag set; the next "
                   "gameplay tick's MAP_EVENTS scan fires the link's "
                   "toFn — the UFO ending's flag-469/flag-588 Tick "
                   "chain, map6_s02_2.c:558-561/:954): the fns stay "
                   "their own map events but the ending path chains "
                   "them back-to-back, so the compiled class is the "
                   "sequential hand-off (disp 0); chainLink{} carries "
                   "the link's flag + cites. "
                   "W199: ufoSpawns[] = the five Channeling-Stone drivers' per-frame Particle_UfoSpawn rows (ufo.c:13-29; the draw is ONE-SHOT, ufo.c:65, so the case body re-spawns EVERY game frame the step holds — sizeQ12/jitterQ12 = the arg1/arg2 Q12 ints, flags = the arg3 form (0 / 1 the beam / 2 the i == 0 first-saucer beam, map6_s01_2.c:795), emitters = the loop's count, tail = UFO5's POST-SWITCH rows under steps 10/12/13 whose equality fan-out the extractor runs on the guard). ""W181 (sub-bug 3): a crossfades[] row may carry "
                   "`law` — 0 = Bgm_CrossfadeToTrack (the default), 1 "
                   "= Bgm_NewSongPlay (newSongs[]), 2 = the CHAIN-"
                   "MASTER class: the master's own crossfade past the "
                   "finale (func_800E3390 case 6's Track40, map7_s03_"
                   "3.c:5365), compiled onto the VIAL-BRANCH driver "
                   "(the branch true-leg fn's own fn group) as a "
                   "default-clause row (step -1) the walk fires at its "
                   "END — the engine's plain walk never reaches the "
                   "master's state 6 (LAST3's own default bumps "
                   "D_800F4805 3->4, :6571-6572; state 4 matches no "
                   "case -> the master default :5520 ends the chain); "
                   "the row's runtime form is the engine's own "
                   "already-active no-op (Track40 active from LAST3's "
                   "case-21 Bgm_NewSongPlay :6262, bgm_utils.c:34-38). "
                   "W127/F5: dmsReads[] = the drivers' own Dms_"
                   "CharacterTransformGet(&NPC_CHARA(n), ..., \"NAME\") "
                   "slot attributions (+ the shared Map_CutsceneObjects-"
                   "Update reads for the map7_s03 finale drivers) + "
                   "charaClears[] = the Chara_ModelCharaIdClear slot "
                   "frees. W127/F8: awaitAnims[] = the Event_CharaAnim-"
                   "PlayToEnd / AwaitAnimEnd gates (the step holds until "
                   "the chara's playback reaches End). W148: timerC6s[] = "
                   "the per-tick NPC timer_C6 writes (chara.h:160 — the "
                   "SubCharacter fade factor WorldGfx_CharaDraw's `timer` "
                   "arg consumes, draw.c:1250-1295: the chara draw's "
                   "lighting dims to (1 - timer) * worldTintColor; op "
                   "grow/decay = the Q12_MULT_FLOAT_PRECISE(g_DeltaTime, "
                   "rate) ramp with its cap/floor block, op set = the "
                   "Q12(x) write; LAST5 fn1 case 6's NPC4 0.25/s ramp "
                   "to 1.0 = the god's fade-to-black, map7_s03_3.c:7147-"
                   "7150). W127/F9: every "
                   "audio array carries `adjacent` = the next 16 BIN "
                   "u16s past its end (the engine's u8-cursor read-past "
                   "window). W127/F11: timerSets[] = the direct "
                   "g_Cutscene_Timer = Q12(x) case-body writes (+ the "
                   "W134-A7 NO_VALUE writes — the DMS-sampling off-"
                   "window, valueQ12 -1; + the W201 bare-int writes — "
                   "g_Cutscene_Timer = 0, the raw q19_12 with no TO_"
                   "FIXED scale, UFO3 case 3 map5_s01.c:857 + HSPTL3 "
                   "case 0 map3_s04_2.c:304). W128-C: driverSteps[] = the "
                   "per-DMS case ranges of the INTERLEAVED fn chains "
                   "(one fn driving TWO DMS files in sequence — the "
                   "D_800F4806 index flips + the mid-fn Dms_HeaderFix-"
                   "Offsets re-fixes: ENDAA/ENDAB, ENDBA/ENDBB, "
                   "AMUSE2/AMUSE2B); startStep = the first range's low "
                   "end (the engine never resets sysStateSteps[0] at a "
                   "mid-fn swap — game.h:476-503 zeroes it only at a fn "
                   "boundary). W134-A7 (gap 1): `chain` = the map7_s03 "
                   "ending dispatch graph — the master func_800E3390's "
                   "D_800F4805 machine (map7_s03_3.c:5268) that chains "
                   "LAST12 (func_800E3F30 + func_800E4714) -> LAST3/"
                   "LAST5 etc., with the savegame flag branches "
                   "({flag, true, false} + the DMS-load branches), the "
                   "dispatcher machines (func_800E3B6C/3C48/3D18/3E84) "
                   "with their MAP_EVENTS rows, the chain's own rows "
                   "(calls/dmsLoads/spawns2/timerSets/flagWrites/fades/"
                   "crossfades/stepSets/machineSets/skip); in chain "
                   "`machineSets` = the machine's own D_800F4805 flow "
                   "writes (`++`/`= N`/`+= N`/`= NO_VALUE`); in chain rows `step` = "
                   "the D_800F4805 state. W134-A7 (gap 2): every "
                   "timerSteps[] row carries the engine helper's OWN two "
                   "bools VERBATIM (clampToEnd, autoAdvance — Event_"
                   "CutsceneTimerAdvance.h:17-43; the startTime clamp-"
                   "up is unconditional in the helper); 324/324 sites "
                   "verified against the decomp (the corpus-wide call-"
                   "site count == the timerSteps[] row count). W134-A7 "
                   "(gap 3): "
                   "spawns2[] = the map-local model-load family the "
                   "Chara_* patterns miss — func_800E9260(charaId, "
                   "animDataIdx) model loads (animDataIdx 4/5 = the "
                   "helper's own cases 4/5 WRAP the *_LAST anm swap + "
                   "the post-load restore around the load, func_800E9260 "
                   ":8055-8068 — the internal calls the driver never "
                   "makes directly), func_800E9444(charaId, "
                   "chara*) slot spawns, func_800E94C0/94F4 the "
                   "CHARA_FILE_INFOS animFileIdx swap/restore (the "
                   "targetFiles parsed from the decomp definitions), "
                   "func_800E9490 slot despawns — the A6 E10/E11 "
                   "Incubator rows; dmsLoads[] = every Fs_QueueStartRead"
                   "(FILE_ANIM_*_DMS) site with its buffer; fxFlags[] = "
                   "the prelude's D_800EDA04 white-noise overlay writes; "
                   "machineSets[] = the sub-drivers' own D_800F4805 "
                   "hand-off writes; flagWrites[] = the drivers' "
                   "Savegame_EventFlagSet/Clear sites; dmsIndexWrites[] "
                   "= the D_800F4806 live-DMS selector writes (A6 E4 — "
                   "which buffer the shared sampler reads: =0 "
                   "FS_BUFFER_20, =1 FS_BUFFER_18). W134-A7 (gap 4): "
                   "the npcSetState block = the per-driver NPC-only "
                   "SetState rows (the runtime's k_dmsNpcSetStateFiles "
                   "table source — GENERATED for all 44 drivers since "
                   "W134-W2a/5 (156e574), consumed at "
                   "sh1_dms.c:5654-5676; the fn-local chara aliases "
                   "cybilChara/dahliaChara/lisaChara/player resolve to "
                   "their NPC slots)."),
        "decomp": args.decomp,
        "ripRoot": args.rip_root,
        "counts": {
            "dms": len(sem),
            "driverFns": sum(len(v["fns"]) for v in drivers.values()),
            "errors": len(errors),
            "chainOverlays": sorted(chains.keys()),
            "skipGateFns": sum(1 for v in sem.values()
                                if v["skipGates"]),
            "skipGates": sum(len(v["skipGates"]) for v in sem.values()),
            "npcSetStateDrivers": len([v for v in npc_set_state.values()
                                       if v["count"]]),
            "npcSetStateRows": sum(v["count"] for v in
                                   npc_set_state.values()),
        },
        "npcSetState": {
            "law": ("the per-driver NPC-only Event_CharaAnimCmdExecute("
                    "CharaAnimCmd_SetState, &NPC_CHARA(n), state) rows — "
                    "the source table for the runtime's k_dmsNpcSetState-"
                    "Files — the GENERATED table since W134-W2a/5 "
                    "(156e574; sh1_dms.c:5654-5676 consumes it for all "
                    "44 drivers; A3 RC-5). The PLAYER rows stay in "
                    "charaStates[]. The fn-local chara aliases "
                    "(cybilChara/dahliaChara/lisaChara macros, the "
                    "`player` pointer) resolve to their NPC slots."),
            "drivers": npc_set_state,
        },
        # W135-A2 (A5 D5/D6): THE GLOBAL CAMERA CENSUS — every scripted
        # camera site in src/maps/ (the kinds posSet/lookSet/targetSet/
        # watchSet/boneCam/lookAtPointAlt, the warp class, the case, the
        # Q12 constants; `dms` = the site's fn is a corpus DMS driver —
        # the rows the walk replays; the rest = the non-DMS scripted
        # cutscenes, the honest tail). The test gate re-sweeps the decomp
        # with THIS file's camera_census() and pins the totals + the
        # spot-check constants.
        "cameraCensus": camera_census(args.decomp, corpus_fn_map),
        "drivers": sem,
    }
    with open(args.out, "w") as f:
        json.dump(doc, f, indent=1, sort_keys=True)
        f.write("\n")  # EOF newline: the committed-JSON convention
    if errors:
        log.error("ERRORS (%d):", len(errors))
        for e in errors[:40]:
            log.error("  %s", e)
    tot = lambda k: sum(c[k] for c in census)
    cam_tot = doc["cameraCensus"]["totals"]
    log.info("gen_driver_semantics.py: %d DMS files, %d driver fns: "
             "%d msg sites, %d audio arrays (%d cmds), %d sfxCalls, "
             "%d charaStates, %d spawns, %d waits, %d timerSteps, "
             "%d stepInc, %d fades, %d crossfades, %d stepSet, %d "
             "audioGates, %d dmsReads, %d charaClears, %d awaitAnims, "
             "%d timerSets, %d timerC6s, %d fnGroups, %d gaps; "
             "W134-A7: %d spawns2, "
             "%d dmsLoads, %d machineSets, %d flagWrites, %d fxFlags, "
             "%d dmsIndexWrites, %d NPC SetState rows, %d chain "
             "overlay(s); W135-A1: %d skip gates in %d drivers; W135-A2: "
             "%d camSets, %d boneCams, %d camShifts, "
             "%d lookAtPointAlts in the drivers; the census: %d posSet / "
             "%d lookSet / %d targetSet / %d watchSet / %d boneCam / "
             "%d lookAtPointAlt sites in src/maps/ -> %s"
          % (len(sem), doc["counts"]["driverFns"], tot("msgs"),
             sum(c["audioArrays"] for c in census),
             tot("audioCmdsUnique"), tot("sfxCalls"), tot("charaStates"),
             tot("spawns"), tot("waits"), tot("timerSteps"),
             tot("stepInc"), tot("fades"), tot("crossfades"),
             tot("stepSet"), tot("audioGates"), tot("dmsReads"),
             tot("charaClears"), tot("awaitAnims"), tot("timerSets"),
             tot("timerC6s"), tot("fnGroups"), tot("gaps"),
             tot("spawns2"),
             tot("dmsLoads"), tot("machineSets"), tot("flagWrites"),
             tot("fxFlags"), tot("dmsIndexWrites"),
             doc["counts"]["npcSetStateRows"],
             len(doc["counts"]["chainOverlays"]),
             doc["counts"]["skipGates"], doc["counts"]["skipGateFns"],
             tot("camSets"), tot("boneCams"), tot("camShifts"),
             tot("lookAtPointAlts"),
             cam_tot["posSet"], cam_tot["lookSet"], cam_tot["targetSet"],
             cam_tot["watchSet"], cam_tot["boneCam"],
             cam_tot["lookAtPointAlt"], args.out))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
