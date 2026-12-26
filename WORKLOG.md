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
