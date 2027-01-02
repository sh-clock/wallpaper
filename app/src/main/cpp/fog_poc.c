/* ============================================================================
 * fog_poc.c — UNITY BUILD (the W66 core separation, branch cleanup/fog-poc-split)
 *
 * The engine is physically organized into src/sh1_*.c components —
 * this file's former sections, cut VERBATIM: 23 of the 24 cuts at the
 * original top-level section-banner boundaries (the sh1_hud.c->sh1_main.c
 * cut is a plain function boundary — the pre-split file had no banner
 * there). This file stays the SINGLE translation unit every build system
 * compiles (the Makefile / Makefile.mingw / the CI's zig cc — PoC has no
 * CMakeLists; the wallpaper and lively twins compile their own copies of
 * this same TU), so the compiled engine is unchanged by construction:
 *   cat src/sh1_*.c (in include order) == the pre-split fog_poc.c
 * (byte-identical, md5-proven at split time; gcc -E -P and the object file
 * are unchanged — comments and #include lines aside, the TU text is the
 * same text).
 * (W186-J: the W66 identity is the SPLIT-TIME proof, not a standing
 * property — 19 of the 43 components postdate the split, and
 * src/sh1_worldobj.c has been TU-nested inside sh1_mapdata.c since W130
 * (no stub include of its own). The MAINTAINED invariant: fog_poc.c
 * stays the SINGLE translation unit and every src/sh1_*.c component is
 * reachable through its #include graph — which is exactly why the
 * Makefiles' prerequisite lists must carry every component and every
 * component-owned header.)
 * ============================================================================ */
#include "sh1_platform.c"
#include "sh1_perf.c"      /* W128-F (the cutscene freeze profiler): the
                            * env-gated stall table + frame histogram —
                            * FIRST after the platform (every later
                            * component's zone hooks use it; no-op unless
                            * FOGPOC_STALLTAB is set) */
#include "sh1_json.c"
#include "sh1_inflate.c"
#include "sh1_math.c"
#include "sh1_scene.c"
#include "sh1_audio.c"     /* W95 (the audio stack): the SH1X.audio ambient
                          * bed player — the parse (base64 WAV + the SPU
                          * loop points), the mixer, the dynamic SDL2
                          * audio device (the run_window_sdl contract),
                          * the JNI getters (the wallpaper AudioTrack
                          * path) + the deterministic --audio-dump render.
                          * AFTER sh1_scene.c (sh_b64_decode) and
                          * sh1_json.c (the JValue API); BEFORE the
                          * consumers (sh1_sh1x_ot.c's scene load). */
#include "sh1_bgm.c"       /* W99-G (the KDT BGM): the w99-bgm-1 sequencer —
                          * the event clock, the 24-voice scheduler, the
                          * DuckStation ADPCM decode + the mix (after
                          * sh1_audio.c: reuses its JSON helpers + the
                          * muted() gate) */
#include "sh1_sh1x_ot.c"
#include "sh1_camdat.c"
#include "sh1_camera.c"
#include "sh1_fog.c"
#include "sh1_env.c"
#include "sh1_gte.c"
#include "sh1_billboard.c"
#include "sh1_snow.c"
#include "sh1_rain.c"
#include "sh1_glyph.c"     /* W99 (mapmsg): the FONT16.TIM glyph renderer
                            * (text_draw.c's 12x16 atlas port) — the
                            * sh1_mapmsg.c draw backend; standalone-safe
                            * (no Frame dependency) */
#include "sh1_mapmsg.c"    /* W99 (mapmsg): the map-message state machine
                            * (map_msg.c's Gfx_MapMsg_Draw port — the ~J
                            * timer law + the rollout budget) — BEFORE
                            * sh1_dms.c (the Sh1DmsPlayer embeds Sh1MapMsg
                            * for the driver terminal states) */
#include "sh1_dms.c"
#include "sh1_fire.c"
#include "sh1_glass.c"     /* W82 (glass): the GLASS particle family (glass.c) — after the fire
                          * (its own RNG/fixed-point helpers; forward-declares the
                          * TU's r2_ratan2 + sh1x_rot_matrix_zxy_neg like the rain) */
#include "sh1_acid.c"      /* W83: the ACID family (acid.c) — the same post-pass
                          * quad architecture as the fire/glass */
#include "sh1_smoke.c"     /* W83: the SMOKE family (smoke.c) */
#include "sh1_drool.c"     /* W102 A1-F2 (drool): the DROOL family (drool.c —
                          * MAP1_S05/MAP1_S06, the Split Head's drool) — the
                          * module + tick landed W84; the render wiring (the
                          * sh1_water.c pass-2 collect + the Renderer member +
                          * the fire-blit sheets 4/5) is this wave. AFTER
                          * sh1_smoke.c (the family order) and BEFORE
                          * sh1_render.c (the Renderer's `const Drool *drool`)
                          * and sh1_water.c (the collect). */
#include "sh1_ufo.c"       /* W149 (ufo): the UFO family (ufo.c — the ENBAN
                          * saucer sprite of the five Channeling-Stone
                          * cutscenes MAP1_S03/M4S05/M5S01/M6S01/M6S02). The
                          * W148 census's C3 gap: "the UFO family ... is
                          * catalog-only: NO current consumer implements the
                          * family". AFTER sh1_drool.c (the family order),
                          * BEFORE sh1_render.c (the Renderer's `Ufo *ufo`)
                          * and sh1_water.c (the collect + the beam paint). */
#include "sh1_blood.c"    /* W181 (S6, the blood family): env_effects.c's
                          * func_8005F6B0 (the splash) + func_800625F4 (the
                          * pool) + the func_80060044/func_800611C0/
                          * func_80062708 drawers — the biggest missing VFX
                          * family (the CS-P audit's §B.1 sites 4/6/7/8).
                          * AFTER the family order (the fire/glass/acid/
                          * smoke/drool/ufo queue), BEFORE sh1_render.c
                          * (the Renderer's `const Blood *blood`) and
                          * sh1_water.c (the collect). The walk's rows
                          * queue pending requests (the #869 fire PR's
                          * discipline — sh1_dms.c precedes this file, the
                          * prototypes hoist above the walk's first use). */
#include "sh1_weaponfx.c" /* W233 (families 4-6, the weapon families):
                          * env_effects.c's func_8006342C (the muzzle
                          * flash + smoke spawn) + the
                          * func_80063A50/func_80064334 advance halves +
                          * func_80064F04 (the type-31 flare ring) — the
                          * weapon particles ride the BLOOD module's
                          * buffer (the engine's ONE shared
                          * particleBuffer), so this lands AFTER
                          * sh1_blood.c (the tick's forward-declared
                          * advances) and BEFORE sh1_render.c (the
                          * sheet-10/11/12 switch) and sh1_water.c (the
                          * three collects). */
#include "sh1_raster.c"
#include "sh1_lens_flare.c"
#include "sh1_lightning.c" /* W134-A5 (lightning): the map7_s03 finale's OWN
                          * lightning/static family (map7_s03_3.c's
                          * func_800E1854 state machine + the 16x6 bolt mesh
                          * + the strike spawners + the static families + the
                          * D_800ED274 choreography extracted from
                          * MAP7_S03.BIN) — a THIRD FX system. AFTER
                          * sh1_raster.c + sh1_lens_flare.c (the QUAD path
                          * calls the port's own fx_blit_gouraud_tri
                          * blitter directly; the Frame + the W94-A coverage
                          * + the quantize8 kernels; only sh1_gte.h's RTPS
                          * seam + the guarded sh_sine_table.h LUT + the
                          * ELAST sheets shared otherwise). BEFORE
                          * sh1_render.c (the module is standalone — it does
                          * not read the Renderer). The driver wiring is NOT
                          * in this pass (the sh1_dms.c hook points are in
                          * the W134-A5 report). */
#include "sh1_render.c"
#include "sh1_anm.c"       /* W94-F2 (ANM playback): the .ANM skeletal
                            * system (the verbatim anim.c port: BonesInit,
                            * BonesUpdate, the Play/Blend state machine +
                            * the HARRY status table) + the chara skin
                            * binding (the F1b chara GLBs) + the cutscene
                            * and spawn actor TRS - after sh1_render.c
                            * (sh1x_rot_matrix_zxy_neg) and BEFORE
                            * sh1_playback_selfview.c (the playback_step
                            * chara tick) and sh1_mapdata.c
                            * (g_mapdataPlaneY, extern'd). */
#include "sh1_tvnoise.c"
#include "sh1_fx_pass.c"
#include "sh1_water.c"
#include "sh1_tim_viewer.c"
#include "sh1_playback_selfview.c"
#include "sh1_preview.c"
#include "sh1_hud.c"
#include "sh1_mapdata.c"   /* W80 (MapDataRun): the SH1X.mapData runtime
                              * consumption — after sh1_hud.c (the overlay
                              * legend uses hud_text), before sh1_main.c */
#include "sh1_vcam.c"      /* W82 (camsys): the game's per-tick camera
                              * runtime (vcExecCamera port) — after the
                              * render/self-view components it reuses
                              * (sh1x_rot_matrix_zxy_neg, r2_cam_mat_noise),
                              * before sh1_main.c (--vcam) */
#include "sh1_main.c"

/* ============================================================================
 * W173 — the Android graft re-home seam (the twin's documented android
 * divergence; fog_poc.c is wallpaper infrastructure, not one of the
 * sh1_*.{c,h} byte-parity files). The pre-W143 sh1_main.c carried the
 * 851-line __ANDROID__ backend graft and the SH1_HW_RENDER composition
 * gate here at the TU's end; W143's stand-down made sh1_main.c
 * byte-PoC and severed them (libsh1.so could not link — 30 undefined
 * symbols; android-ci red). Both now live AFTER the PoC-verbatim TU:
 *   - the Android surface (the 17 bridges, run_window_android, the
 *     audio/BGM EOF getters) in sh1_android_glue.c, wallpaper-owned;
 *   - the HW composition gate verbatim (it must also fire for the
 *     desktop HW benches — battery_bench.c et al. compile against
 *     -DSH1_HW_RENDER=1 with no __ANDROID__).
 * Both gates compile to NOTHING on the plain desktop/lively builds —
 * the unity TU text is unchanged for them.
 * ============================================================================ */
#ifdef __ANDROID__
#include "sh1_android_glue.c"
#endif
#ifdef SH1_HW_RENDER
#include "sh1_hw_render.c"
#endif
