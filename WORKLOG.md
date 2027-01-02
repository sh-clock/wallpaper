# WORKLOG — the Wallpaper twin (sh-clock/wallpaper, the SH1 fog-engine Android live-port)

The session records of THIS twin's own carries. The PoC's authoritative
WORKLOG lives in sh-clock/PoC (the wave records every carry below
cites); this file records the twin-side view: what landed here, against
which PoC HEAD, with which proofs. (This worklog was opened at W181 —
the twin's earlier carries W133–W177 are recorded in its commit
messages and CUSTOM.md; the session records start here.)

## SESSION W181 RECORD (2026-12-26) — THE W181 ENGINE-TU TWIN CARRY (PoC main ae90979, v33.336 — the W178–W181 wave)

The four-program sync law applied: the 11 shared engine TUs the wave
changed on PoC main, carried to this twin. Pre-carry audit first (the
W177/W109 convention): every twin file md5-matched against its PoC
base — 10 of the 11 pre-carry states were the PoC-main `7dad0192`
blobs (the W164-aggregate carry, unchanged since), carried verbatim;
`sh1_main.c` was the `5fa77b8e`-era graft state (the 1f4a22f8 base +
the twin's documented Android seam, its ast[192] buffers since absorbed
into PoC main) — its TWO seam grafts were re-applied on the new PoC
base byte-identical (seam count 2): the W173 re-homed
`run_window_android` fwd-decl block + the `#elif defined(__ANDROID__)`
dispatch arm in `run_realtime` (the backend itself lives in
`sh1_android_glue.c`).

The 11 TUs (PoC `7dad0192` -> `ae90979`, changed-lines): `sh1_dms.c`
56d68a68->068086eb (1339: the W180/W181 timer + attribution laws — the
split-statement CHRC/HP1F03 frozen timelines, the ENDBA/ENDBB
anim-attribution split, `sh1_dms_chara_init_transparents`, the
decay-gate consumers), `sh1_dms_dr_tab.h` e38d4c82->0a324740 (2187:
the union table regens — the 37 fire family-pairs +
transparency/timer/decay-gate rows), `sh1_anm.c` 92bb8c15->1f72122e
(161), `sh1_audio.c` de4baf68->c57b8d3d (110: the W178 keep-song law
— `sh1_audio_parse_keep_song`/`sh1_audio_cutscene_owned_bgm`),
`sh1_scene.c` b34ebf7d->3093e4e5 (104), `sh1_sh1x_ot.c`
a07bd34f->cbcfd10f (103), `sh1_fire.c` 4c88104f->fe8dcdba (92: the
AQRM fire lit-at-0/killed-at-9 — `sh1_fire_cutscene_hold`),
`sh1_raster.c` e00f76ca->a652aa2f (85), `sh1_water.c`
6c9073fe->826d59c6 (71), `sh1_main.c` c0b07e65->24869f92 + the
2-hunk Android seam (62: the W178 keep-song restore + the W179 AQRM
fire hold + the chara-transparency init), `sh1_anm.h`
98591d28->faf3105f (16).

Checks: the unity-TU syntax compile on the twin's own `fog_poc.c` (in
app/src/main/cpp) `cc -fsyntax-only -std=c99 -I.` rc=0, ZERO
diagnostics. The grafted `sh1_main.c` produces the IDENTICAL standalone
diagnostic message set as the PoC's own file compiled the same way
(the seam introduces zero new errors). Per-TU standalone
`-fsyntax-only` runs show only the unity-cut noise (unknown-type/
implicit-decl of symbols defined in earlier chain TUs) — identical BY
CONSTRUCTION for the 10 verbatim files (md5-identical to PoC main
ae90979). The seam's other half (`run_window_android`'s definition in
`sh1_android_glue.c:530`) verified present for the NDK link. 10 files
md5-identical to PoC main ae90979; `sh1_main.c` = PoC + the exact 12
seam lines (verified: diff(poc, twin) == the seam, byte-identical).

## SESSION W182-B (2026-12-26) — THE SECONDARY AUDITOR'S CAMTRACK/WALLPAPER WAVE: 10 ITEMS (tools#1 the deployed CamTrack re-sync + wallpaper PRs #349-#357), THE PARALLEL FLEET'S ZERO-DEVIATION VERDICTS, THE QUEUE — the W183 tally correction

THE MANDATE (Job 582558): the randomized chunk order drew poc-camera ->
camtrack-math -> wall-audio-java -> wall-android-glue. Four parallel audit
agents + three verification passes over one session; every finding below was
independently verified before its PR; no force pushes; one PR per issue.

### THE ZERO-DEVIATION VERDICTS (the fleet's clean bills — do NOT re-sweep)
- AUD-1: sh1_vcam.c vs the decomp view family (vc_main.c/vc_util.c/vw_calc.c/
  vw_main.c + fixed_point.h/libkmath), 100% line-by-line — ZERO code deviations
  in the verbatim sections; every documented approximation (ratan2, the bounds
  guard, the no-collision anchor fallback, the input substitutions) is commented
  at the site. One benign-comment factual error found -> PoC PR #885 (the
  null-road rd/lim_rd identity: Q4(3616) wraps in s16 to -7680 == Q8(-30)).
- AUD-2R: the camtrack math twins (26 JS<->C function pairs, camtrack.html <->
  sh1_camera.c) — all EXACT under the documented float32 store-class law; the
  lookAt pipeline matches the decomp chain (Vw_SetLookAtMatrix/vwVectorToAngle/
  Math_RotMatrixZxyNeg); the 5120-entry sine table byte-identical; the W179
  rate-10 law present on both sides (camtrack.html:19753, sh1_main.c:3130).
- AUD-3: the deployed camtrack (sh-clock/tools) staleness — REAL and larger
  than first reported (the B3-F1 sub-claim was corrected to the W122/W106
  bed-gain carry; the missing-law list also includes W117's second Q7
  multiplication, MAX_XA 64->640, the sector-alignment reject, W134-A/B).
  -> tools PR #1 (the byte-identical re-sync to PoC main v1.4.16, no local
  edits to lose, the live Pages site verified serving the stale copy).

### THE WALLPAPER PRs (all on this session's branches, DRAFT-marked for owner review)
- #349 fix(bench): the W181 twin carry broke the audio JNI gate's mini-unity
  (sh1_scene.c's W128-F perf instrumentation + the W155 log tier + the
  sh1_main_glb_dir seam never carried into bench/audio_jni_test.c) — verified
  pre-existing on pristine main; the gate's build leg green again (EXIT=0).
- #350 fix(android): nativeAudioStatus's 128-byte buffer truncated the
  W16X-A ', embed SH1X-AMBIENT)' proof string (the four-player contract's own
  observable; every desktop caller is 192; the corpus worst case is 140).
  Stacked on #349.
- #351 fix(render): the W167b instance-anchor consumer was MISSING — the
  producers (sh1_sh1x_ot.c/sh1_scene.c, W181-carried) resolve the anchor but
  the W166-era sh1_render.c never consumed it; the verbatim PoC hunk ported,
  the region now diff-identical to poc/src/sh1_render.c:895-940.
- #352 fix(hw): the fire collect drops the engine's packed-s32 corner carry
  (fire.c:309-312) — the twin's verbatim packed-u32 form (sh1_water.c:3312-3326).
- #353 fix(hw): the mesh-quad capacity guard (V45 B2-F1) — the ONE unguarded
  post[] writer, now guarded + counted (the twin's own form).
- #354 fix(hw): the zone collect's cap takes the twin's CURRENT form (nPostCap,
  poc sh1_water.c:4623) — the W92-d drift flag resolved.
- #355 fix(audio): xaPass retired the XA arm under a merely PAUSED voiceline
  (the frozen-timeline law; the resumed tail played with no duck).
- #356 fix(audio): the rain-flip re-boot became the BED-ONLY re-assert
  (scheduleBedReassert — the old full scheduleBoot hard-restarted the BGM from
  t=0 and replayed every already-fired XA voiceline against the running
  engine; the twin's sh1_audio_bed_start law re-keys ONLY the bed).
- #357 fix(audio): the Java BGM gain chain omits the W137 stream-CC7 term —
  13 of 40 corpus songs (C,D2,E,E2,H,H2,K,L,P,R,T,T2,X) played ~15.45% loud;
  the surface extension (nativeBgmEvent double[7] + nativeBgmLayerRowCh) + the
  scheduler's own tracker (seeded 127) + the key-on bake into lastGain.

### THE QUEUE (the next session, in owner priority order)
1. AUD-5 #2 [HIGH]: the W179 chara semi-transparency classes are absent from
   the HW backends (sh1_hw_render.c:2563-2565 — no sh1_anm_item_transparent/
   charaStp/charaAbr query anywhere; a transparent chara renders OPAQUE on
   GLES/Vulkan). Minimal fix: the frame-level SW fallback gate (the
   waterLive/waterAdd pattern at :909-929), full shader ABR arms after.
2. AUD-5 #4/#5/#6 [MEDIUM]: the HW seam's W125-R3 DDA core-vertex chain (runs
   on the canonicalized order, sh1_raster.c:847-858 is the law), the W125-R4
   gouraud six-channel DDA (the shaders still float-interpolate;
   sh1_raster.c:875-905/:1010-1021), and the W128-D zSlab (the flat per-quad
   depth the lens-flare gate reads — HW writes interpolated depth -> the flare
   is over-occluded). The HW equivalence header's PSNR claims are stale.
3. AUD-5 #9 [latent]: the UFO family is absent from the HW collect (no UFO
   room in the shipped 61-room camdat — behavioral only on a restage).
4. AUD-4V's incidentals (owner decisions, NOT silently patchable): the
   inter-line duck-hold divergence (the engine restores volumeBgm=40 at EACH
   line's end, sd_call.c:1128-1133; the Java holds 24/40 between lines); the
   W123 g_csSup suppression asymmetry in the bed build (the walk's SFX fires
   are inaudible on Android — suppressing the Java build silences the rows
   entirely without an observation surface); the dead bgmApplyDuckLocked
   fading block (:1197-1207 unreachable); Sh1AudioPlayer.getStatus() has no
   callers; the stale C line-cites inside Sh1AudioPlayer.java (W181 carry moved
   the code); Sh1Native.java:302's "normalized 0..1" gain comment (the W122/
   W106 factors can exceed 1).
5. The camtrack JS player twin lacks the CC7 term too (sh1xBgmMixGain,
   camtrack.html:12310-12322) — the four-player alignment is an owner call.
6. The 13 shared TUs' wave-lag vs PoC HEAD (sh1_audio.c notably lacks PoC
   #878's uninitialized-list fix) — the standing carry convention, NOT a bug.

THE COMMANDMENTS (agents.md, embedded): PRIORITIZE ACCURACY ABOVE ALL ELSE; TEST
ALL WORK PRIOR TO SHIPPING; NO FALSE POSITIVES; ONE PR PER ISSUE; CITE THE
DECOMP LINES IN EVERY PR; NEVER FORCE PUSH; ACCURACY OVER MODERNITY;
VERBATIM-GROUNDED FIXES; COORDINATE VIA WORKLOG.MD; RE-FETCH origin/main BEFORE
OPENING ANY PR; RESPOND IN ENGLISH ONLY.

## SESSION W183 RECORD (2026-12-26) — THE W183 ENGINE-TU TWIN CARRY (PoC main 6696c163, v33.345 — the W182/W183 wave)

The four-program sync law applied: the shared engine TUs the PoC's
W182+W183 wave changed (the #874-#893 aggregate: the corpus-scan init,
the player-control freeze law, the interior chunk admission, the NURSE1
SongChange family, the SD_Call hex extraction, the XA-load hold + the
ended-edge play-out, the per-step cadence walk, the fog-seam quad
diagonal, the D1 closure, the UFO-ending Track41/Track5 + vial-path
Track40 crossfade, the clock pin, the blood R1 wave, the ambient embed,
the audio-less walk + OPEN's W99 trace), carried to this twin. This
closes the W182-B record's own item 6 (the 13 shared TUs' wave-lag vs
PoC HEAD — the standing carry convention).

Pre-carry audit (the W177/W109 convention): every twin file md5-matched
against its PoC base — the W181-carried 11-TU set + sh1_bgm.c matched
`ae90979` verbatim (the twins' base); sh1_render.c was the 1f4a22f8 base
+ the #351 W167b anchor-consumer graft (subsumed by the carry);
sh1_playback_selfview.c/sh1_preview.c/sh1_vcam.c were the 1f4a22f8 base
(no twin grafts); the W164-recorded stale set (sh1_env.c, sh1_gte.c,
sh1_gte.h, sh1_json.c, sh1_lens_flare.c, sh1_billboard.c,
sh1_mapdata.c, sh1_anm_npc_infos.h, sh1_audio_sfx.h, sh1_inflate.c)
stands as the W181/W164 records left it — none changed by this wave.

Carried VERBATIM (20 files, md5 == PoC main 6696c163): sh1_dms.c (1048
wave lines — the corpus-scan init, the interior chunk admission's
sh1_dms_cad_tab.h walk, the SD_Call hex, the D1 closure), sh1_audio.c
(300 — the SongChange family, the ambient embed, the XA corpus scan),
sh1_water.c (792 — the blood collect + the chunk-stream gate's new
caller), sh1_anm.c (26), sh1_anm.h (4), sh1_bgm.c (153 — the UFO-ending
Track41/Track5 event-chain + the vial-path Track40 crossfade),
sh1_mapmsg.c (112 — the XA-load hold + the ended-edge play-out),
sh1_raster.c (53 — the quad diagonal), sh1_render.c (39 — the blood
sheets/regions), sh1_sh1x_ot.c (100 — the interior chunk admission),
sh1_playback_selfview.c (26), sh1_preview.c (47), sh1_vcam.c (14),
sh1_rain.c (15)/sh1_snow.c (8) (the data_190 plumbing),
sh1_dms_dr_tab.h (254 — the union table regens), sh1_platform.c (7 —
the blood_bld_data.h include); NEW: sh1_blood.c (1030 — the W181-S6
blood family), blood_bld_data.h (695), sh1_dms_cad_tab.h (320 — the
per-step cadence walk's generated table, sh1_dms.c:719's include).
sh1_fire.c/sh1_scene.c/sh1_perf.c verified ALREADY byte-identical to
PoC main (the wave did not change them — no copy needed).
sh1_main.c = PoC + the twin's 2-hunk Android surface seam regrafted
byte-identical (seam count 2, 12 lines: the W173 run_window_android
fwd-decl block + the run_realtime __ANDROID__ dispatch arm) — the patch
succeeded at offset 174 on the new base, zero fuzz.
fog_poc.c: the `#include "sh1_blood.c"` include-order line inserted at
the PoC's fog_poc.c:83 slot (after the smoke/ufo family, before
sh1_raster.c, the 12-line comment block verbatim) — the twin's own
end-of-file W173 graft (sh1_android_glue.c/sh1_hw_render.c gates)
untouched, the rest of the twin's fog_poc.c is now byte-PoC.

Twin-side adaptations the wave's API changes required (the twin's OWN
files, not shared-TU parity): (1) sh1_hw_render.c's chunk-stream call
site re-based to the W181-S5 interior-admission signature —
sh1x_chunkstream_gate gained the projQ8 pair and the isExterior
short-circuit retired (sh1_water.c:4945-4949); this HW form has no
player staging so the camera point feeds both args, exactly the PoC's
no-player arm. (2) bench/android_host_compile.sh's gate-4 expectations
re-pinned to the W182-B #357 JNI surface (nativeBgm 10->11, Java_ total
43->44) — the gate had been red since #357 merged (verified on the
pre-carry worktree at cfdb2cc: the counts were already 11/44 there);
bench-only, the carry itself never touches sh1_jni.c/Java.

Checks: the unity-TU syntax compile on the twin's own fog_poc.c
`cc -fsyntax-only -std=c99 -I.` rc=0, ZERO diagnostics. The android
host compile gate (bench/android_host_compile.sh) ALL 4 gates PASS
(unity TU + sh1_jni.c under -D__ANDROID__ -DSH1_HW_RENDER=1 with 0
errors/0 warnings; 18/18 bridges; the graft statics + HW seam; the
10/10 + 8/8 + 10/10 getters; 13/13 nativeAudio + 11/11 nativeBgm + 44
Java_ bridges). The audio JNI gate's compile leg (the
bench/audio_jni_test.c mini-unity build + link, -O2) EXIT=0 with only
the documented sh1x_mapdata_parse note; its runtime legs SKIP in this
sandbox (no /home/z/riptest corpus). The grafted sh1_main.c produces the
identical diagnostic set as the PoC's own file (the seam adds zero
errors — the gate-1 zero-warning proof). 20 carried files
md5-identical to PoC main 6696c163; sh1_main.c = PoC + the exact 12
seam lines (verified: diff(poc, twin) == the seam, byte-identical).

## SESSION W195 RECORD (2026-12-27) — THE SUB-15 PRESENT-PASS CADENCE FIX (VER-C/BUG-1, the W195 audit branch)

The zero-trust audit defect, independently VERIFIED on this worktree
(base 62527fd): sh1_android_glue.c's bottom pacing block paced the
sub-15 F26 sampled-presentation regime's PRESENT pass at 1/cap while
every skip pass rides the 30 Hz grid — the present pass's dt then
exceeds live_advance's 2-tick V_BLANKS_MAX catch-up clamp
(sh1_preview.c:246-251; the engine's g_IntervalVBlanks=2 30 Hz grid,
decomp game_sys_states.c:90) and the excess wall time is DROPPED: the
world runs at (30+cap)/(60-cap) speed — 80% at cap 10, 63.6% at 5,
52.5% at 1 — and the present rate lands at 30*cap/(60-cap), BELOW the
documented cap/s. This violated the F26 law documented 20 lines above
the defect (sh1_android_glue.c:721-731: "the tick grid (and the world)
keeps advancing at real time") and the JNI contract (sh1_jni.c:287-293
"sub-15 rates ... world speed stays real-time"; Sh1Native.java:33-36).
Reachable: the settings fps slider 1..60 step 1
(fragment_settings.xml:176-184 -> SettingsFragment.java:162-172 ->
getBootFps, Sh1WallpaperService.java:1550-1556 -> the engine's own
--fps -> A->maxFps), the F1 governor ladder's step-downs (cap*0.8,
cap*2/3 — a user cap 20 steps to 13.33; 15 steps to 12/10), and any
setFpsCap < 15.

THE FIX (one law line + guard + comment, sh1_android_glue.c:830-846):
in the sub-15 regime the present pass rides the SAME 30 Hz cadence —
`if (cap > 0.0 && cap < 15.0) cap = 30.0;` before live_pace — so the
accumulator still samples cap/30 of the passes (present rate EXACTLY
cap/s) while every pass's dt stays one 30 Hz tick (world speed
EXACTLY 1.0). caps >= 15 and the uncapped path are untouched.

PROOFS: (1) the closed forms re-derived and confirmed by the host
harness bench/w195_present_pacing_test.c (a faithful transcription of
the glue pass loop + live_advance's clamp/fire + live_pace, run on a
virtual clock between pattern-aligned present completions): the
UNFIXED law matches world=(30+cap)/(60-cap) and present=30*cap/(60-cap)
to <1e-9 for cap 1/5/10/14/13.333; the FIXED law gives world speed
1.000000000 and present rate exactly cap/s for the same caps; caps
15/24/30/60 bit-identical under both laws (the fix inert). Build line:
cc -O2 -std=c99 -Wall -Wextra -o w195_present_pacing_test
bench/w195_present_pacing_test.c -lm (rc=0, 0 warnings, PASS).
(2) bench/android_host_compile.sh ALL 4 gates PASS on the fixed tree;
unity-TU check `cc -fsyntax-only -std=c99 -I. fog_poc.c` rc=0 zero
diagnostics; the changed TU standalone under the gate's Android flag
set: 0 errors, 0 warnings.

Adjacent observation (NOT fixed here — a candidate for its own wave):
the render-every-pass band 16..29 has its own remainder-drop at
non-divisor caps (cap 16: the fractional tick remainder builds to the
2-tick clamp and drops 25 ms per 125 ms — 80% world speed; 18: 90%;
19: 95%); the F26 comment's own "15/24/30/60 stay EXACTLY" list is
accurate, but the v7 comment's blanket "lower present rate only
duplicates tick state" over-claims for those caps.
## SESSION W197 RECORD (2026-12-28) — THE AUTOMATED-AUDIT TWIN-SYNC WAVE: THE WALLPAPER TWIN TO PoC main 147c4ea1 (v33.359), 2 PRs (#364/#365), THE W197-A/V2 FLEET

THE MANDATE (the AutomatedCodeAuditor cron order, Job 587966): the sequential
workflow — commandments + worklog tail + open-PR state first (PoC main fetched
fresh at 147c4ea1 v33.359; the twin mapped at PoC 6696c163 v33.345 = 262
commits behind; the 5 open PRs #359-#363 mapped as collision territory), the
randomized chunk order (the wallpaper twin-content files -> the lively set ->
the twin-own API drift -> the camtrack sync), the parallel zero-trust audit
fleet (W197-A), the verification agent pass on every authored construction
(W197-V2), one PR per verified issue, no false positives, decomp/PoC cites in
every PR, never force push.

THE 2 PRs:
- **#364 (anm-data)** — the twin's sh1_anm_npc_infos.h was the d316fff7 vintage
  (4 regenerations behind) while its consumer sh1_anm.c (6696c163) indexes BY
  PACKED STATUS: STALKER/CLD2 93 rows vs the engine's 96 (statuses 93-95
  REFUSED), Kaufmann 5 vs 46, no W170-B spacer rows, and NPCINF_Q12(+0.5f)
  breaking every NEGATIVE Q12 rate (CLD2 row91 -12.0 -> -49151 vs the ROM's
  -49152) — the exact 3be35c9c bug class ("Kaufmann and Cybil play the wrong
  rows"). Fixed: the PoC HEAD regeneration verbatim (the truncation law
  ((int32_t)((v)*4096.0f)) + the binary-decode tables + spacers).
- **#365 (the carry)** — 39 TUs verbatim + 4 graft files constructed (sh1_main.c
  = HEAD + the 12-line Android surface seam; sh1_env.c = HEAD + the 2 S32
  struct/set_pair grafts; sh1_billboard.c = HEAD + the 3 S32 grafts; fog_poc.c
  = HEAD + the 23-line EOF W173 graft) + the NEW sh1_npc_anim_sfx.h. Carries
  the W184-W196 law families (the W187 cutscene display path, W188
  GLB-factory/scene hardening, W189 second-fleet, W191 div-by-zero/tint/slerp,
  W194 selfview LIM_UP/boot-projection/head-pan, W195/W196 camdat + the union
  regens). SUBSUMES #359 (the env-pair/lens-flare providers — this carry brings
  the complete W172/W187-CULL2 families at HEAD, not the two-function minimal
  restore) and #360 (PoC #971's vcam div-by-zero law is in HEAD's sh1_vcam.c).
  PROOFS: android_host_compile ALL 4 GATES PASS (18/18 bridges, the graft
  statics, 10/10+8/8+10/10 surfaces, 13/13+11/11+44 JNI — the twin-own files
  needed NO adaptation); build_host_engine BUILD OK + nm 0 undefined (the
  2-symbol link break fixed as a side effect); the S32 blend gate ALL CHECKS
  PASSED (the graft law on the HEAD base); the DRU0100 renders (t=2.0/7.5)
  BYTE-IDENTICAL to PoC main's own build.

THE W197-V2 VERIFICATION (the zero-trust pass on the authored constructions):
all 8 graft texts byte-identical to the pre-carry twin (62527fd), all 8 anchors
correct, the S32 arm semantically sound — 3 cosmetic whitespace deviations
flagged (the billboard EOF blank, the fog EOF-graft newlines, the main seam's
13-vs-12 lines) and FIXED in the follow-up commit (the seam shapes now
byte-verified against 62527fd; the diffs vs PoC HEAD exactly +28/-0, +58/-2,
+12/-0, +23/-0). Verdict post-fix: SHIP.

THE HONEST REMAINS: #364 and #365 are independent (either merge order works;
#365 subsumes #359/#360 — close them as superseded when it lands, or merge
them first and #365 rebases cleanly). The riptest-corpus audio-JNI runtime
legs remain SKIP in this sandbox (compile leg green). The W196 record's
"four-program sync" is now 3 of 4 done (wallpaper + lively + camtrack; the
clock repo's gltf_wallpaper engine is a separate codebase, not a PoC twin).

**THE COMMANDMENTS (embedded): PRIORITIZE ACCURACY ABOVE ALL ELSE; TEST ALL WORK PRIOR TO SHIPPING; NO FALSE POSITIVES; ONE PR PER ISSUE; CITE THE DECOMP LINES; NEVER FORCE PUSH; ACCURACY OVER MODERNITY; VERBATIM-GROUNDED FIXES; COORDINATE VIA WORKLOG.MD; RE-FETCH origin/main BEFORE OPENING ANY PR; ENGLISH ONLY.**

## SESSION W207 RECORD (2026-12-29) — THE W207 TWIN CARRY (PoC main acbe8fef, v33.379 — the W206/W207 wave)

THE DELTA: the twins' last carry was W205 (PoC-main 1e0cdf21 + the
#1066/#1067 follow-up = PoC state 6a6ec705 for every engine TU — verified:
all 11 drifted TUs were byte-identical to 6a6ec705 before this carry). The
PoC landed W206/W207 since (PRs #1073-#1075, #1076-#1081, #1085).

CARRIED: 13 engine TUs into app/src/main/cpp/ — 11 byte-copies
(sh1_dms.c: the lightcon + weather + seedadv families; sh1_dms_dr_tab.h
regenerated; sh1_anm.c: the incubus dispatch + the fc48 seed split + the
NPC AnimLock family + the overlay-binding liveness gate; sh1_audio.c: the
XA key-on EnableAudio anchor; sh1_rain.c/sh1_snow.c/sh1_water.c: the
END-family + RSU weather wiring; sh1_camera.c: the tangent-length falsy-||
1 guard; sh1_render.c: the nofog-cluster MASK-billboard law;
sh1_playback_selfview.c: the SPU-rate floor fallback; sh1_npc_state_map.h
regenerated) + the NEW sh1_incubus_anim_sfx.h/sh1_player_anim_sfx.h
(TU-internal includes of sh1_anm.c — no CMakeLists change; the unity build
compiles only fog_poc.c).

PLUS the tools mirror closed from its W164 freeze (PoC@7dad0192) to PoC
HEAD — the coherent generator chain: tools/gen_cutscene_drivers.py,
tools/gen_driver_semantics.py, tools/driver_semantics.json,
tools/room_cutscene_table.json, tools/ilm2gltf.py + the 2 gate mirrors
tools/tests/driver_semantics_test.py, tools/tests/cutscene_clock_gate.py.
All pure W164 vintages (0 twin-side edits, byte-matches to the historical
PoC states verified pre-carry), byte-copied. A W207 generator over a W164
input table would have been a mixed-vintage state the PoC never had — the
chain rides together.

THE TWIN'S OWN SEAMS PRESERVED VERBATIM: fog_poc.c's W173 graft re-home
(+23 EOF lines), sh1_main.c's Android dispatch arm (12 lines),
sh1_billboard.c/sh1_env.c's v10_7 S32 grafts (the W173-documented android
seam), tools/gen_map_anim_infos.py's W114 twin adaptation (output paths
are Android-layout by design), sh1_android_glue.c/sh1_jni.c/sh1_hw_*.c
untouched (the delta changes no API they consume), the Java layer
untouched.

PROOFS: bench/android_host_compile.sh ALL 4 GATES PASS (18/18
sh1_android_ bridges, the graft statics + HW seam on the object, 10/10 +
8/8 + 10/10 audio/bgm surfaces, 13/13 + 11/11 + 44 JNI bridges);
bench/build_host_engine.sh BUILD OK; the desktop unity check
cc -fsyntax-only -std=c99 -I app/src/main/cpp fog_poc.c rc=0 zero
diagnostics; the PoC clean build at acbe8fef rc=0, 0 warnings (THE
COMPILE PROOF — the twins' C is byte-identical to the PoC's TUs, the
PoC's own unity build is the compile check the Android SDK cannot give
here). The gate-3 object pass's -Wformat-truncation notes
(sh1_anm.c:843 sh1_anm_weapon_find, sh1_audio.c:4916 cs_xa_corpus_scan)
are pre-existing PoC-side sites — 0 in-window diff lines at both — and the
APK CMake target carries -Wno-format-truncation/-Wno-format (the gate
never gated on them; gates 1-2 are warning-clean).

CORPUS: NOT rebuilt (version.properties glbcFingerprint=c48d72aec828 —
the PoC-side corpus re-rip is in flight; the re-pin is the asset wave's
own, not the engine carry's).

REMAINS: (1) tools/gen_map_anim_infos.py is the twin's W114-era adapted
generator (2 PoC generations behind: the W135-A3 WEAPON region + the
W155-2 logging law) — its OUTPUT header sh1_anm_map_infos.h is carried
byte-wise current, so the twin regenerates nothing stale; bringing the
generator adaptation current is its own small PR. (2) The W201-W207 PoC
test gates (w201_hum/w201_playersfx/w206_*/w207_*) are not mirrored here
(the tools/tests mirror is a curated PoC-tree-shaped set that runs
PoC-side; the twins' runnable gate is android_host_compile + anim_suite
in CI). (3) The corpus re-pin when the PoC-side re-rip lands.

## SESSION W214 RECORD (2026-12-30) — THE W214 TWIN CARRY (PoC main b5a5e0d, v33.386 — the post-W207 engine wave)

THE DELTA: the twin's last engine carry was W207 (PoC-main acbe8fef,
v33.379). Since then the twin closed the W210/W211 audit families via
its own audit PRs (#370-#374) and the W213 wave (#375-#377, the glue/
java/weather work), while the PoC landed the W208 spawnmap + W212 LAST5
+ W214 boss-seed families, the glass/ufo/vcam/worldobj/hud/sh1x-ot
docs re-points and the ENBAN TIM half-decode fix. Pre-carry md5 audit:
14 shared TUs drifted; 13 pure historical PoC blobs (pure carry lag)
+ sh1_dms.c, which additionally carried the twin's own W211-D LAST5
rows — subsumed: the PoC's own W211-D family at HEAD carries the
identical 3 rows + comment, so the byte-copy loses nothing.

CARRIED: 14 engine TUs byte-copied into app/src/main/cpp/ (md5 ==
PoC main b5a5e0d, the table in the PR): sh1_anm.c, sh1_anm.h,
sh1_dms.c, sh1_dms_dr_tab.h, sh1_glass.c, sh1_hud.c,
sh1_npc_enemy_state_map.h, sh1_scene.c, sh1_sh1x_ot.c, sh1_ufo.c,
sh1_vcam.c, sh1_vcam.h, sh1_worldobj.c, ufo_tim_data.h.

THE TWIN'S OWN SEAMS VERIFIED INTACT (no re-graft needed this wave —
the PoC-side drift on each seam file's base is ZERO, diff-verified
hunk-exact): fog_poc.c's W173 EOF graft (+22/-0); sh1_main.c's Android
dispatch seam (+12/-0 exact — the PoC's sh1_main.c is unchanged since
W201, so the twin's base is current); sh1_env.c's 2 S32 struct/set_pair
grafts (+28/-0); sh1_billboard.c's 3 S32 grafts; sh1_android_glue.c/
sh1_jni.c/sh1_hw_* untouched (the delta changes no API they consume);
the Java layer untouched.

PROOFS: bench/android_host_compile.sh ALL 4 GATES PASS (18/18
sh1_android_ bridges, the graft statics + HW seam on the object,
10/10 + 8/8 + 10/10 audio/bgm surfaces, 13/13 + 11/11 + 44 JNI
bridges; the gate-3 -Wformat-truncation notes at sh1_anm.c:843/
sh1_audio.c:4916 are the pre-existing PoC-side sites, 0 in-window diff
lines at both); bench/build_host_engine.sh BUILD OK; the desktop unity
check cc -fsyntax-only -std=c99 rc=0 zero diagnostics; the plain gcc
build (gcc -O2 -std=c99 -Wall -Wextra -Wno-unused-parameter) rc=0 0
warnings, with the md5-law proof: the PoC HEAD build with ONLY the
twin's grafted sh1_env.c/sh1_billboard.c substituted == the twin's own
binary, byte-identical (94cc5de521383e4096630ecd9bba34e8 both sides —
the twin's plain binary differs from the PoC's d9646906… by exactly
the documented env/billboard S32 seam, live code in the desktop build
too); the PoC clean build at b5a5e0d rc=0, 0 warnings; the audio JNI
gate SKIP (no riptest corpus — the PoC-side re-rip in flight, the
documented skip state).

REMAINS: unchanged from the W207 list (the gen_map_anim_infos.py
generator adaptation PR; the corpus re-pin when the PoC-side re-rip
lands).

## SESSION W218 RECORD (2026-12-30) — THE W218 TWIN CARRY (PoC main 686f154, v33.387 — the post-W214 engine wave)

THE DELTA: the twin's last engine carry was W214 (PoC-main b5a5e0d,
v33.386). Since then the PoC landed the W215-W218 waves (58
merge-side commits on main): the W215 glass-family visual break
(#1145/#1146 — the glassBreak sem family + the dump-path tick + the
W215 glassvis holds in sh1_main.c), the camdat speedMS double-domain
floor + the empty-tracks leak (#1141/#1142), the W189-M OOM alloc
family (sh1_sh1x_ot.c), the W215 math cite wave (30 anchors re-pointed
— sh1_math.c/sh1_vcam.c/sh1_camera.c), the slerp lerp-tail r170 twin
(#1149), the UFO pentagon precision (#1150), the billboard
tilt-gloss corrections, the W217 cutscene-timing family (#1153-#1157
— the 7 Q12 reverse-play wrap rates, the bloodPools truncation, the
CAFE2 maxlift, the pre-advance timer reads, the kind-2 skip gate:
sh1_dms.c + the regenerated sh1_dms_dr_tab.h), the anm-docs wave +
the #1163 cull pre-pass (the player TRS read moved to the engine's
updateWorldObjects-before-Game_NpcUpdate order — the LAST5 god-birth
root cause; sh1_anm.c + the regenerated anm_map_infos/anm_npc_infos
tables), the w217 skipgate-stub finisher (#1164). Pre-carry md5
audit: 14 shared TUs drifted; all 14 pure historical PoC blobs at
b5a5e0d (pure carry lag, 0 twin-side edits) apart from the twin's
own documented seam states.

CARRIED: 14 engine TUs into app/src/main/cpp/ — 12 byte-copies
(md5 == PoC main 686f154, the table in the PR): sh1_anm.c,
sh1_anm_map_infos.h, sh1_anm_npc_infos.h, sh1_camdat.c, sh1_camera.c,
sh1_dms.c, sh1_dms_dr_tab.h, sh1_glass.c, sh1_math.c, sh1_sh1x_ot.c,
sh1_ufo.c, sh1_vcam.c.

THE TWIN'S OWN SEAMS RE-GRAFTED (the PoC changed both seam bases this
wave — 3-way grafts, each verified seam-only): sh1_main.c = the new
PoC-current base + the W173 Android dispatch seam (the same 12-line
fwd-decl + dispatch-arm graft, the seam content byte-identical to the
pre-carry seam — the W215 glassvis hunks land outside the seam
region); sh1_billboard.c = the new PoC-current base + the 3 S32
grafts (the clz/progress-weight helpers, the primType blend arm, the
reset clear — the graft content unchanged). VERIFIED INTACT:
fog_poc.c's W173 EOF graft (+22/-0, untouched); sh1_env.c's 2 S32
grafts (the PoC's sh1_env.c is UNCHANGED this wave — the twin's
grafted copy stands as-is); sh1_android_glue.c/sh1_jni.c/sh1_hw_*
untouched; the Java layer untouched (the branch base is origin/main
56a564a — the W215 Java PRs #379-#381 ride along in the base).

PROOFS: bench/android_host_compile.sh ALL 4 GATES PASS (18/18
sh1_android_ bridges, the graft statics + HW seam on the object,
10/10 + 8/8 + 10/10 audio/bgm surfaces, 13/13 + 11/11 + 44 JNI
bridges; the gate-3 notes are the expected pre-existing PoC-side
sites); bench/build_host_engine.sh BUILD OK; the desktop unity check
cc -fsyntax-only -std=c99 rc=0 zero diagnostics; the plain gcc build
rc=0 0 warnings with the md5-law proof: the PoC HEAD build at 686f154
with ONLY the twin's grafted sh1_env.c/sh1_billboard.c substituted ==
the twin's own binary, byte-identical (452bf9d343ce0593a132d608853086a5
both sides — the twin's binary differs from the PoC's 4339cef4… by
exactly the documented env/billboard S32 seam); the PoC clean build
at 686f154 rc=0, 0 warnings.

REMAINS: unchanged from the W214 list (the gen_map_anim_infos.py
generator adaptation PR; the corpus re-pin).

## SESSION W232 RECORD (2027-01-02) — THE W232 TWIN CARRY (PoC main 9ac64bb6 — the W229/W230/W231/W219 waves + the v10_7 env-graft retirement)

THE DELTA: the twin's last engine carry was W228 (PoC-main 2806639,
v33.412). Since then the PoC landed the W229/W230/W231 waves AND the
backlogged W219 cutscene-feat family (25 PRs, landed by the W232
session, every one primary-verified against the live decomp again
before its merge): the slerp r170 float64 boundaries + the snow
boot-seed law + the D0B18 case-2 data_190 write; the env
verbatim-hygiene pair + the EXACT decomp struct widths (s_WorldEnvPreset
44 / s_WorldEnvState 52, game.h:272-303) + the env-pair double-tick
cadence (PresetsSet's internal WorldEnv_Update, effects.c:301-305 +
game_sys_states.c:139/:164); the UFO5 merged-case step guards + the
double-fade multi-row law + the LAST4 epilogue-static lifecycle + the
Sfx_WithFalloffAndPitchPlay per-tick row class; the chain-boot
lensflare Disable (kind 19, map7_s03_3.c:5275) + the chain-boot env
pair (18,18) (kind 20, :5274) + the Game_TurnFlashlightOn rows (21
census rows, effects.c:270-274) + the five eased WorldEnv transitions
(the VERBATIM func_8003F6F0 weight law, effects.c:615-651) + the PARK
5th consumer fn as fnGroup 4 with the CybilDeath keyframe-gated lock
rows.

CARRIED: 20 engine TUs into app/src/main/cpp/ — sh1_env.c and
sh1_billboard.c are now PURE BYTE-COPIES (md5 == PoC 9ac64bb6): the
engine itself now owns the whole eased-transition law (the W219 #1238
wave — ShEnv's progressType/progressValPtr/envFrom state, the verbatim
TransitionStartFromPresets, the func_8003F6F0 clamped-linear weight +
the func_8003F838 blend shoulders, the set_pair progressType clear at
effects.c:303), so the twin's v33.8-WP v10_7 graft (the raised-cosine
approximation: the primType/envEC/progressQ12 fields, the blend arm,
the reset clear) is RETIRED wholesale. 17 more byte-copies (sh1_anm.c/.h,
sh1_camdat.c, sh1_camera.c, sh1_dms.c, sh1_dms_dr_tab.h, sh1_drool.c,
sh1_fog.c, sh1_hud.c, sh1_lightning.c/.h, sh1_math.c,
sh1_player_state_map.h, sh1_preview.c, sh1_rain.c, sh1_snow.c,
sh1_water.c) + sh1_main.c three-way grafted (the W173 __ANDROID__
11-line seam re-grafted, delta == 11 lines exactly).

THE GLUE RE-POINT (sh1_android_glue.c): the Auto-Mode/JNI env switch
now arms the ENGINE's own machinery — sh1_env_cutscene_transition_apply
(the verbatim TransitionStart) with the eclipse event's OWN var law
(map2_s00.c:1429/:1438-1443: D_800F1A24 starts Q12(40.0f), the
(1-cos(t/12))*Q12(60)+Q12(40) driver, full Q12(100.0f) at the 3 s
quarter turn — case 2's completion write :1454). The old graft
conflated the var driver INTO the progress value with min 0 — it
missed the event's own 40..100 window the engine's normalization
sees. The per-frame advance (lp_eclipse_advance) rides the render
loop BEFORE live_advance (the case body writes, WorldEnv_Update reads
— the engine's own order), verbatim constants (Q12(60)=245760,
Q12(40)=163840, the 12288 quarter turn).

PROOFS: bench/android_host_compile.sh ALL 4 GATES PASS (18/18
sh1_android_ bridges incl. sh_env_transition_start, the HW seam
objects, 10/10+8/8+10/10 audio/bgm surfaces, 13/13+11/11+44 JNI
bridges); bench/build_host_engine.sh BUILD OK; the plain gcc build
(gcc -O2 -std=c99 -Wall -Wextra -Wno-unused-parameter) md5-IDENTICAL
to the PoC HEAD build at 9ac64bb6 (869b03633a903f41f4a95a33d083ba17
both sides, rc=0, 0 warnings — the same hash the lively twin's W232
carry recorded); the render byte-identity on the committed corpus
rooms: THRF9FD --shot t=2.0 md5 cb63be6860a4202cbc987393b606f665,
DRU0100 --shot t=2.0 md5 1e5538d702a9ee4ff9ef4f43492f3442 — both
BYTE-IDENTICAL to the PoC HEAD binary's renders.

REMAINS: the Java layer's own surface (the W230 editor wave #397-#404
landed this same session); the next PoC waves follow.

## SESSION W236 RECORD (2027-01-02) — THE W236 TWIN CARRY (PoC main v33.430 — the post-W232 waves: W233/W234/W234p/W235)

THE DELTA: the twin's last engine carry was W232 (PoC-main 9ac64bb6).
Since then the PoC landed the W233 fire live-geom-screen law
(#1275, the per-tick s2C carrier read — FIRE_GEOM_SCREEN only the
unbooted fallback), the mapdata speed-zone/OBB-region laws
(#1291/#1292/#1293), the W234 LAST5 black-window close + the chara
mean-cull + the BGM persist family (#1278/#1279/#1280/#1288 — the
g_csPersistBgm consult in sh1_main.c's cutscene disarm), the
storm/envfx residue wave + the weaponfx split (#1290/#1296-class:
sh1_blood.c boot-reset func_8005E650 + the NEW sh1_weaponfx.c TU —
families 4-6, riding the blood module's ONE shared particle buffer,
unity-included after sh1_blood.c in fog_poc.c), the lightning family
wave (#1299, sh1_lightning.c/.h), the perf counters (#1301,
sh1_perf.c/.h), the anm/dms cite+law wave (#1302), the bgm express
row class (#1303), the perf/#1296 TIM header rows, and #1304's
camtrack.html fire-path port (the JS twin — NOT an engine TU, not
carried here).

CARRIED: all 24 changed src/ files into app/src/main/cpp/ — 22
byte-copies (md5 == PoC main v33.430: blood_bld_data.h, sh1_anm.c,
sh1_audio.c, sh1_bgm.c, sh1_blood.c, sh1_camdat.c, sh1_dms.c,
sh1_dms_dr_tab.h, sh1_env.c, sh1_fire.c, sh1_lightning.c/.h,
sh1_mapdata.c, sh1_perf.c/.h, sh1_preview.c, sh1_render.c,
sh1_scene.c, sh1_smoke.c, sh1_vcam.c [the PoC HEAD carries the same
ratan2(dx,dz) form as the twin's own #411 fix — the byte-copy
PRESERVES it], sh1_water.c, + the NEW sh1_weaponfx.c) +
fog_poc.c and sh1_main.c the PoC base + the twin's documented W173
seams re-applied via the context patch (fog_poc.c: the graft re-home
block, delta 23 lines, offset +12 clean; sh1_main.c: the __ANDROID__
fwd-decl + dispatch arm, delta == 11 lines exactly, offset +19
clean). No CMakeLists change: fog_poc.c unity-includes sh1_weaponfx.c
(the PoC Makefile COMPONENTS list addition is PoC-build
infrastructure; the twin's unity TU picks the include up from the
stub itself).

PROOFS: bench/android_host_compile.sh ALL 4 GATES PASS (18/18
sh1_android_ bridges, the HW seam objects, 10/10+8/8+10/10
audio/bgm surfaces, 13/13+11/11+44 JNI bridges); bench/
build_host_engine.sh BUILD OK; the plain build (gcc -O2 -std=c99
-Wall -Wextra -Wno-unused-parameter) md5-IDENTICAL to the PoC HEAD
build of the same window (78cd6a54f24ed7e64146997bc6ba1e1e both
sides, rc=0, 0 warnings) — binary identity makes the render
byte-identity true BY CONSTRUCTION (same bytes in, same bytes out).

REMAINS: the Java adapter layer's own surface follows its own
cadence; the next PoC waves follow.

## SESSION W237 RECORD (2027-01-02) — THE W237 TWIN CARRY (PoC main e2b6d9c2, v33.436 — the post-W236 waves) + THE CORPUS FEED RE-PIN

THE DELTA: the twin's last engine carry was W236 (PoC-main v33.430).
Since then the PoC landed the W220 HSPTL2 time-gated door SFX finish
(#1306 — the semSfxPosOff* step-latch fields + sem_sfxpos_offset_tick
in sh1_dms.c, the offsetQ12/latchOrder columns in sh1_dms_dr_tab.h),
the GARAGE1 same-fn branch-pair fn fix (#1315 — the fn[] column), the
SPU REVERB CONVOLVER (#1321 — src/sh1_reverb.h, the NEW verbatim
swanstation TU + the sh1_audio.c wiring: the once-per-process arm at
both parse sites, the g_revAcc per-frame voice sum, the wet term
before the DAC clamp, the depth-persist law, the bed-path reverbOn
mode-bit fix, the disasm-verified mBASE units law), the ENDBA USA
env-transition seed (#1314 — sh1_env.c's comment + the regenerated
row), the W204 cite sweep + the AMUSE1 default-clause AnimReset
(#1317/#1318 — the sh1_dms.c self-cite re-pins + the sem_npcanimlock
family row, the v33.436 regen), and the W237 DR_PRIO
documented-not-emitted comment (sh1_water.c's spray-site law note).

CARRIED: 6 files into app/src/main/cpp/ — 5 byte-copies (md5 == PoC
main e2b6d9c2: sh1_audio.c, sh1_dms.c, sh1_dms_dr_tab.h, sh1_env.c,
sh1_water.c) + the NEW sh1_reverb.h (byte-copy; the unity TU picks it
up via sh1_audio.c's #include, no CMakeLists change). fog_poc.c and
sh1_main.c NOT touched: the PoC base of both is UNCHANGED since
v33.430 — the twin's W173 seams verified intact against the new base
(the W236 context patches wp_main_seam.patch/wp_fog_seam.patch apply
clean to e2b6d9c2 content and reproduce the twin's files BYTE-EXACT;
sh1_main.c delta == 11 lines, fog_poc.c delta == 23 lines — the same
deltas as the W236 carry).

THE CORPUS FEED RE-PIN (the USERPATH W237 audit's #1 owner fix): the
recorded glbcFingerprint bumped c48d72aec828 -> 8e23caffbaf8 — the
PoC factory's newest toolchain-cache release (created 2027-01-02
10:58Z, the first rebuilds since the stale pre-audio era; the feed's
selection law was already newest-wins, so every build after the
factory's re-run stages the FRESH corpus: current-main rips whose
room GLBs carry the SH1X.audio + audio.cutscenes blocks — the
NURSE1/LAST5 arm surface the audit proved missing on the stale feed).
The 201-entry manifest needs no change (ERFBFC/ER03FD/HERO/LISA/
BLISA already listed; the fetch's manifest-coverage check enforces
it against the new zip at stage time).

PROOFS: bench/build_host_engine.sh BUILD OK; the plain build (gcc
-O2 -std=c99 -Wall -Wextra -Wno-unused-parameter) md5-IDENTICAL to
the PoC HEAD (e2b6d9c2) build of the same window
(2abd05d1a6dc094cf33f00285a274d23 both sides, rc=0) — binary
identity makes the render byte-identity true BY CONSTRUCTION.
bench/android_host_compile.sh: gates 2/3/4 PASS (sh1_jni.c 0 errors
0 warnings; 18/18 sh1_android_ bridges + 7/7 graft statics/HW seam
on the unity object; 10/10+8/8+10/10 audio/cutscene-XA/bgm exports +
13/13 nativeAudio + 11/11 nativeBgm + 44/44 Java_ bridges). GATE 1
HONEST FAIL: the unity TU compiles rc=0, 0 errors, but the gate's
0-warning check fails on 23 initializer-string warnings — char
fn[16] vs the long MapEvent_* fn names the PoC's #1315/#1317-regen
table emits (silent 15-char truncation; all 8 truncated fns stay
mutually distinct, so the W183-F4 same-fn pair law discriminates
unharmed). The warnings are the PoC HEAD's OWN: the identical 23
fire on the PoC e2b6d9c2 build with the same flags (the PoC's CI
make has no -Werror, so its own 0-warning session-law regressed at
the v33.436 regen unnoticed). The twin carries the table BYTE-
IDENTICAL (the md5 proof above) — the truncation is a PoC-side
follow-up (widen Sh1SemCMsg.fn to the longest corpus fn name + regen
through gen_driver_semantics -> gen_cutscene_drivers), NOT a twin
divergence; no hand-fudge applied here (the gate result reported
as-measured).

REMAINS: the Java adapter layer's own surface follows its own
cadence; the next PoC waves follow; the fn[16] widening belongs to
the PoC repo.
