# SH1 Fog fork notes (v5)

This fork strips the Doodle wallpaper pipeline and makes the Silent Hill 1
environment renderer the app's single live wallpaper.

## What was removed (v5)

- All 14 original Doodle wallpaper classes (`wallpaper/*.java`) and the SVG
  rendering pipeline (`SvgDrawable`, `SvgView`, `PathParser`, the
  `res/raw/wallpaper_*.svg` assets and `selection_*` drawables)
- `service/LiveWallpaperService.java` (the Doodle OpenGL renderer) and its
  manifest entry / `xml/wallpaper.xml` metadata
- The Parallax and Size settings pages (Doodle-renderer-only settings)
- The wallpaper color extraction bottom sheet and color picker views
- `TestActivity`, `RandomUtil`, the Doodle random-wallpaper prefs/migrations

## What was added (v5)

- `Constants.SH1`: the 21 environment mode names + summaries and the 9
  weather states, extracted verbatim from `cpp/fog_poc.c`
  (`SH_MODE_NAMES`, `WNAMES`) — the game's `MAP_EFFECTS_INFOS` presets.
- SH1 Environment settings page (the former Appearance page), built
  exclusively from the app's existing Material Design components:
  MaterialSwitch row (Auto Mode), two-line list rows, radio-style bottom
  sheets (the language-chooser pattern with `Sh1OptionAdapter`).
- Auto Mode: day (06:00-18:00 device clock) uses env preset 1, night
  (18:00-06:00) uses env preset 6; re-checked every minute (TIME_TICK,
  TIME_CHANGED, TIMEZONE_CHANGED) and on settings broadcasts.
- Live settings delivery to the running engine:
  `Sh1Native.env()/weather()` -> `sh1_android_set_env/_weather` ->
  consumed by the realtime loop through the engine's own paths
  (`live_apply_preset` = Gfx_MapEnvSet(N,N); `sh_particle_weather_target_set`
  = sharedFunc_800D0B18). Boot values ride the PoC's own CLI
  (`--preset N`, `--weather-target N`) with the PoC's own precedence
  rules (CLI > camdat env).

---

## v9.5 addendum (Camtrack v12 — CORRECTED per-track weather)

The v9.5 release corrects the v9.4 interpretation of the Camtrack v12
mission (user directive 2026-10-05): the **engine keeps its original
512-tick sine cross-fades between weather**; only the **CamTrack v12
EDITOR** (`camtrack_v12.html`, the full editor rewritten from the v10
editor) applies weather instantly in its preview. The app and the Fog PoC
accept the per-track weather DATA — nothing else changed in the engine's
weather behavior.

- **Per-track weather data** (the only engine-behavior addition): the
  camdat format gains `models[].tracks[].weatherTarget` (0..8, optional,
  strict number) — the weather THE TRACK carries. Boot resolution:
  CLI `--weather-target N` > the selected track's own `weatherTarget` >
  the model env's `weatherTarget` > the engine's map0 default. The Java
  side mirrors the same layering (`Sh1WallpaperService.getSceneWeather`
  is track-aware; `Sh1Camdat.Track.weatherTarget` /
  `Wallpaper.camdatWeather()`), so the weather pickers' "Scene default"
  row and the runtime bookkeeping always agree with the engine.
- **512-tick cross-fades RESTORED** (v9.4 revert): the resolved boot
  weather is applied through `sh_particle_weather_target_set`
  (the verbatim `sharedFunc_800D0B18` call) — the engine's authentic
  RUNTIME transition recipe, exactly as in v9.2 and earlier. A wallpaper
  boot/track switch cross-fades into the track's weather (~17 s at
  30 Hz); a runtime weather change cross-fades the same way (the W key /
  the app's weather settings). `sh_particle_weather_apply_instant` was
  removed from the engine — the instant preview lives ONLY in the editor.
- **u16 weather fidelity fix (retained from v9.4, decomp-verified)**: the
  boot syncs copy `weatherBits & 0xFFFF` into `weatherCurrent`/
  `weatherTarget` (the decomp's `u16` E0CB4/E0CB6 truncating
  assignments — `include/maps/particle.h:95-96`, `particle.c:81-82`) —
  the draw-case bits no longer pollute the class reads or fake a pending
  transition. This makes the cross-fade MORE accurate (no spurious
  512-tick dip when the target equals the boot state's low 16 bits).
- **Java mirror fix (retained from v9.4)**:
  `Sh1WallpaperService.MAP0_DEFAULT_WEATHER = 2` — an absent camdat
  `weatherTarget` resolves to the engine's effective boot weather (map0
  snow, wind 1) everywhere.
- **Shipped camdat**: "Line 1" inherits the model env weather (4 — snow,
  wind 3); "Line 2" carries `weatherTarget` 6 (rain, wind 1 — the game's
  own `D0B18(6)` street-event argument). Two wallpapers, two authentic
  weathers, both landing through the engine's cross-fade.

---

## v9.6 addendum (Camtrack v13 — day/night environments + the in-app editor)

The v9.6 release ships **CamTrack v13** (`camtrack_v13.html`, released
alongside the APK/source) and wires it INTO the app:

- **Day / Night environments (the camdat v13 schema):** every model gains
  `models[].env.dayEnv` / `env.nightEnv` (optional 0..20
  MAP_EFFECTS_INFOS indices — the presets the wallpaper's Auto Mode
  applies by daylight phase), and every track gains the per-track
  overrides `models[].tracks[].envDay` / `envNight` (optional 0..20,
  resolved track > model; absent = inherit). The ENGINE is untouched —
  the new fields ride the camdat JSON (verified byte-identical
  deterministic render: the v12 and v13 camdats produce the same
  shot MD5 through the desktop PoC; the key-selective parser ignores
  unknown fields by design). The service resolves and passes the
  effective preset through its own `--preset` argv, exactly as before.
- **App-side layering (the per-track override the app allows):**
  `getAutoDayEnv/getAutoNightEnv` gained context-aware overloads with the
  camdat layers slotted between the existing app-side preferences and
  the global custom mapping: **app track override (F30) > app scene
  override (F21) > camdat track envDay/envNight > camdat model
  dayEnv/nightEnv > app custom mapping (F19) > authentic 1/3**. All
  runtime paths (engine boot, the 60 s auto-check, the day/night
  boundary blend) and the Settings/Appearance displays resolve through
  them. `Sh1Camdat.Track/Model/Wallpaper` mirror the v13 fields.
- **The in-app Camtrack editor (new menu):** Settings -> "Camtrack
  editor" opens `CamtrackEditorActivity` — the NATIVE Camtrack editor
  (v9.7): a full functional replica of the CamTrack v13 HTML editor
  built from Material 3 Expressive components (Views + Material
  Components 1.13, the app's own MD3 theme). NO WebView: every field of
  the camdat (model env day/night presets, per-track env/weather
  overrides, all 8 track types' path/look fields, keyframe coordinates,
  loop modes) is edited with native MD3 controls — bottom sheets for
  property editing, a drag-reorderable track list, MD3 sliders for
  numerical input, a bottom navigation bar for the TRACKS / PATH /
  WORLD / MODELS destinations. **The live preview is the wallpaper
  engine itself** — the actual software rasterizer (libsh1.so) renders
  into the activity's SurfaceView through the per-engine
  surface-binding table (newest-live-wins), driven by the editor-session
  API in `Sh1WallpaperService` (all engine lifecycle mutations stay
  serialized on the service's single executor). Scrubbing seeks the
  engine with the v13 editor's exact-pose-on-seek rule; play/pause and
  rate ride the engine's own K_SPACE / K_PLUS fields; track switches
  and committed edits re-boot the preview through the engine's own argv
  path (the camdat on disk), debounced ~600 ms after the last edit.
  Weather changes preview through the ENGINE's authentic runtime
  transition (the 512-tick D0B18 sine cross-fade — never
  short-circuited); env preset changes apply instantly through the
  engine's own Gfx_MapEnvSet mode path; the Day/Night phase lens is
  session-only and never serialized (the v13 rule). The data layer is
  `CamtrackDoc`: the parse mirrors the engine's camdat parser and the
  serialization is byte-compatible with the v13 editor's export
  (unit-proven), and **Save to wallpaper** validates + atomically
  writes `filesDir/sh1/camdat.json` and restarts the engine through its
  own `requestSceneRestart` path.
- **Back-button fix (three-button navigation):** the LWP settings
  activity (`SettingsActivity`, inherited from upstream Doodle) had no
  task isolation — launched by the system wallpaper picker with
  FLAG_ACTIVITY_NEW_TASK it stacked on this app's stale MainActivity
  task, so the system BACK button revealed the app's main screen
  instead of returning to the picker. It now carries
  `taskAffinity=""` + `excludeFromRecents` + `autoRemoveFromRecents`:
  back returns to the wallpaper picker. The new editor activity handles
  back through `OnBackPressedDispatcher` (identical for the 3-button
  key, the gesture and predictive back) with an unsaved-changes dialog
  (save & close / discard / cancel).
- The editor's Day/Night chips are its PREVIEW lens (session-only,
  never serialized; the authored pair is shadowed while a phase runs —
  the proven Effects-Off pattern); the ENGINE keeps transitioning
  day/night through its own environment paths (Gfx_MapEnvUpdate blend
  / instant picks, exactly as v9 F20 shipped).

---

## v10.0 addendum — real-device bug fixes, menu restructure, resolution-aware dither

The v10.0 release fixes the two show-stoppers reported from real-device
testing of v9.9, restructures the main menu, removes the legacy Doodle
artifacts, and makes dithering resolution-aware across all backends.

### BUG 1 — the universal back-button freeze (root cause: the launcher
trampoline stacked a DUPLICATE MainActivity)

`LauncherActivity` (the splash) started `MainActivity` with STANDARD
launch mode. On every icon tap after the first, the system starts a NEW
splash ON TOP of the surviving MainActivity (the task's original root
component is finished), and the splash then started ANOTHER standard
MainActivity: the task became [MainActivity, MainActivity]. The first
BACK press finished the top clone and revealed the IDENTICAL-looking
bottom instance — visually "nothing happens / frozen" (no predictive
exit animation, the same screen underneath); the second press closed the
app for real. FIX: the trampoline now launches MainActivity with
FLAG_ACTIVITY_CLEAR_TOP | FLAG_ACTIVITY_SINGLE_TOP — the existing
instance receives the intent via onNewIntent, the splash is cleared, and
a single back press exits with the real system animation.

The Camtrack editor's back callback is also STATE-DRIVEN now (the only
manual OnBackPressedCallback in the app): enabled only while there are
unsaved changes / a failed save, or while a non-TRACKS page is showing
(back steps back to TRACKS first); a clean editor on the TRACKS page gets
the SYSTEM default predictive-back exit (the always-enabled v9.9
callback suppressed it).

### BUG 2 — the Camtrack editor slider crash

`java.lang.IllegalStateException: Value(1.1254324) must be equal to
valueFrom(0.0) plus a multiple of stepSize(1.0)` from
`BaseSlider.validateConfigurationIfDirty <- onDraw`: Material Slider
validates LAZILY AT DRAW TIME and programmatic setValue() does NOT snap
to the step lattice. The scrub slider (0..1000, step 1) received an
arbitrary per-mille float (`trackTime / cycle * 1000`) on EVERY
Choreographer frame while playing — the editor died seconds after open.
FIX: the scrub slider is continuous (no stepSize), `addSliderRow` keeps
every property slider continuous (`setStepSize(0f)` — track coordinates,
radii, speeds and angles are continuous physical quantities; exact
values enter through the numeric-entry path), and the shared
`Widget.Doodle.Slider` style no longer carries a blanket `android:stepSize`
default (a latent draw-time landmine for any future programmatic float).

### Main menu restructure

The Camtrack Editor is a MAIN MENU entry now (the first row on the
overview page, above Parallax); its former entry point in the Settings
page was removed.

### Legacy Doodle artifacts removed

The 5th-launch FEEDBACK popup (market:// rate links), the feedback bottom
sheet, the toolbar share action (its text carried the ORIGINAL app's dead
Play Store URL) and the About page's Play-Store / translation rows are
gone — zero live market:// or play.google references remain anywhere in
the app. (All 26 translated string files swept too.)

### Resolution-aware dithering (all backends)

The authentic PS1 ordered-dither looks unnatural when the raster is
scaled beyond the native 320x224, so the AUTOMATIC default above native
resolution is now dither OFF; a user who explicitly toggles the new
"PS1 dither" setting (Settings page, under Render resolution) gets their
choice respected at every resolution. The policy rides the engine's own
`--no-dither` CLI flag through the boot argv (exactly the wobble pattern:
ON = no flag = the engine default + the scene's own camdat envDither
chain), and the engine's single `dither` global gates the software
fb_put path AND the GLES/Vulkan shader flag — all three backends.

### Engine integrity (v10.0 verification)

`fog_poc.c`, `sh1_hw_render.c`, `sh1_hw_shaders.h`, `sh1_hw_types.h`,
`sh1_hw_vk.cpp`, `sh1_hw_vk_spv.h` and `vk/` are BYTE-IDENTICAL to the
v9.9 baseline (the only native delta is the additive `dither` parameter
on the Android-gated `Sh1Native.start` boot seam — the same class of
change as every prior seam). Desktop golden-shot proof: the v9.9-source
and v10.0-source builds render a deterministic t=2.5 frame with the SAME
MD5 (7f7b16dd5a59ad4461f24214a239f49e). 38 unit tests pass, including
Robolectric proofs that (a) the v9.9 scrub-slider configuration crashes
at draw time with the exact reported exception while the v10.0
configuration survives every arbitrary playhead float, (b) the splash
trampoline now starts MainActivity with SINGLE_TOP|CLEAR_TOP, and (c)
the dither policy matrix (auto off above native, explicit choice
respected everywhere).

### The v10.0 battery harness (bench/ in the source zip)

`bench/battery_bench.c` drives the engine's own realtime loop (the
wallpaper's exact boot, a standardized 60 s sequence = 1802 frames)
through all three backends with ZERO engine delta (the engine TU is
included with its main() renamed away; the backend is picked by the
`SH1_BENCH_BACKEND` env through a process constructor). Measured on this
2-core x86-64 sandbox with the GPU emulated (Mesa llvmpipe / lavapipe):
software 0.845 ms/frame vs GLES 0.564 / Vulkan 0.573 — and valgrind
callgrind attribution: the raster work the GPU absorbs is ~25% of the
loop, `transform_item2` is bit-stable across all backends, and the
real-device CPU instruction budget drops from 4.06 M to ~2.1 M per frame
(~49%). See the hardware-renderer report in the app's Other page for the
full battery model.

## v10.1 addendum — global back-button completion, standalone editor preview, STRICT CENTER-CROP

Real-device testing of v10.0 surfaced three issues. All three are fixed
and desktop/unit-proven; the engine's rasterizer/math is byte-identical
(v10.0 and v10.1 desktop builds compile to the SAME BINARY and render
the same deterministic t=2.5 golden shot, MD5 7f7b16dd5a59ad4461f24214a239f49e).

### BUG 1 (completed) — the GLOBAL back button

v10.0's fix covered the editor + the launcher trampoline only. The real
root cause of the remaining failures: `androidx.activity` resolved
TRANSITIVELY to a stale 1.8.1 (via appcompat 1.7.0 / material) — the
library that OWNS the OnBackPressedDispatcher <-> window
OnBackInvokedCallback bridge, i.e. the exact layer between the system's
predictive-back dispatch and the app on API 33+ with
`android:enableOnBackInvokedCallback="true"`. v10.1 pins
`androidx.activity:activity:1.9.3` EXPLICITLY (gradle resolution now
shows 1.5.1/1.7.0 -> 1.9.3 everywhere), and adds belt-and-braces back
interception on modal bottom sheets: every cancelable sheet registers a
lifecycle-aware callback on the ACTIVITY's dispatcher (enabled exactly
while the sheet's window shows, removed at onStop) so an OEM routing the
press to the activity instead of the dialog window can never pop the nav
stack under a still-showing sheet. 12 new Robolectric tests
(`BackNavigationTest`) drive the REAL dispatcher across EVERY nav
destination (settings/parallax/appearance/other/about/log, two stack
levels), the root-fallback finish, the toolbar navigateUp path, and both
sheet-back paths (activity dispatcher + dialog-window KEYCODE_BACK),
plus the interception-removed-after-dismiss guarantee.

### BUG 2 — the editor's black preview when the wallpaper was never set

`copyAssetsIfNeeded` was reachable only from `Sh1Engine.onSurfaceCreated`
(the wallpaper path — which never ran on a fresh install without the
wallpaper set), so the editor's `Sh1Native.start()` booted with no scene
data. v10.1: the copy takes a plain Context and is called by BOTH
`beginEditorPreview` and `updateEditorPreview` (idempotent,
double-checked under the class lock). The teardown side is fixed too:
`endEditorPreview` used to ALWAYS `restartEngine()` — with zero live
wallpaper engines that booted a HEADLESS engine rendering into no
surface (CPU burn + a stale boot conflicting with a later wallpaper
enable). It now tracks live `Sh1Engine` instances (constructor
increment / onDestroy decrement) and stops the engine outright when no
wallpaper consumer exists. Robolectric proof: `EditorPreviewAssetsTest`
copies all four engine data files from a plain app context with the
service NEVER instantiated, idempotently, and the copied camdat is the
real v13 document.

### TASK 3 — STRICT CENTER-CROP presentation (no stretch, no letterbox)

The v9-era blit cropped only in portrait and carried an integer-
truncation anisotropy (independent xs/ys 16.16 steps: a real ~0.36-0.8%
horizontal squeeze on 1080x2400), and LETTERBOXED in landscape
(aspect-fit). v10.1's `and_blit` (fog_poc.c) is a full rewrite of the
presentation blit ONLY (all three backends present through this one
function: software fb_put, GLES FBO readback, Vulkan readback —
fb_to_argb then and_blit):

* ONE uniform DDA step (16.16, source px per destination px = the
  reciprocal 1/s of the cover scale) drives BOTH axes — the scaling is
  isotropic BY CONSTRUCTION. (The first in-flight draft of this rewrite
  had the step inverted — s instead of 1/s; the new desktop proof
  battery caught it before shipping. That is exactly why the battery
  exists.)
* The window is fractional (e.g. 100.8 of 320 columns on 1080x2400) —
  no rounding is forced into the uniform scale; the origin keeps 16.16
  sub-texel precision and a DDA tail clamp guards the last texel.
* COVER in BOTH orientations: every window pixel is written (the
  letterbox clears are gone), the excess is cropped symmetrically.

Desktop proof (`bench/blit_crop_test.c` + `bench/extract_and_blit.sh`):
and_blit + sh1_android_set_crop are extracted VERBATIM (brace-counted,
provenance recorded) from the shipped fog_poc.c — the test proves the
REAL code, not a re-implementation. 816,842,146 checks over 48
framebuffer x surface pairs (incl. 1080x2400, 2400x1080, 1440x3200,
1170x2532, 1x1) + 3 RGB_565 pairs, all with stride = width+37:
cover/no-letterbox, circle-isotropy (a source circle must stay a circle
within 0.5% — measured noise <= 0.2%), DDA monotonicity, symmetric
centered crop, offset extremes pinned to the edges with every decoded
coordinate in bounds, and the exact 565 packing. The CONTRAST section
proves the battery would have REJECTED v10.0: its extracted math shows
0.73% circle stretch on portrait and 926,640 letterbox pixels on
landscape.

### TASK 4 — the crop overlay + user panning

New prefs `sh1_crop_x` / `sh1_crop_y` (float, normalized -1..1, default
0 = the symmetric authentic crop; NaN/out-of-range fall back to center —
unit-proven in `CropOffsetsTest`). The native seam is the established
presentation-only class: `sh1_android_set_crop(x, y)` sets a volatile
pair that `and_blit` reads at EVERY presented frame (same seam family as
visible/freeze/env) — live changes apply on the very next frame with NO
engine restart and ZERO engine-math impact; all three backends present
through it. The offsets slide the crop window along the cropped axis
(portrait phones pan X, landscape screens pan Y; the exactly-filling
axis has no room and is inert).

USER FIRST controls, MD3 Expressive:
* Settings page: two two-line rows + CONTINUOUS sliders (no stepSize —
  the v10.0 slider-crash lesson) with live push while dragging, persist
  on release, per-axis RESET buttons, and descriptive value labels
  ("Centered / Shifted left 37% ...").
* Camtrack editor: the preview (letterboxed to the raster's aspect, so
  the full frame is visible) is overlaid by `Sh1CropOverlayView` — a
  faithful Java mirror of and_blit's window math (same uniform cover
  scale, same fractional window, same clamped origin) drawing a
  semi-transparent scrim OUTSIDE the exact device-screen-aspect window
  with corner brackets, DRAG to pan (view px -> raster px -> normalized
  offset, the exact inverse of the C mapping), and a collapsible
  "Screen crop window" panel with the X/Y sliders + reset. Offsets
  persist on release and re-assert on the wallpaper engine at session
  end (endEditorPreview -> restartEngine reads the prefs).

### Engine integrity (v10.1 verification)

The ONLY native deltas vs v10.0 are Android-gated presentation code:
`and_blit`'s rewrite + `sh1_android_set_crop` (fog_poc.c, both inside
`#ifdef __ANDROID__`) and the additive `setCropOffset` JNI seam
(sh1_jni.c / Sh1Native.java). Proof: the v10.0-source and v10.1-source
DESKTOP builds are byte-identical binaries (MD5 5d81823bd943f412a81fe468ace11c02)
and render the identical deterministic t=2.5 golden shot (MD5
7f7b16dd5a59ad4461f24214a239f49e) — the 512-tick weather crossfade and
PS1 wobble/dither logic are untouched. 57 unit tests pass (38 carried
from v10.0 + 12 back-navigation + 6 crop-pref + 1 standalone-assets).

## v10.2 addendum — THE EXHAUSTIVE ACCURACY AUDIT

Mission: a ruthless line-by-line audit of 100% of the C/C++ engine + JNI
bridge against the ground-truth repos (silent-hill-decomp master,
swanstation main), with the Java state layer audited for engine-authority
violations. One real defect was found and remediated; everything else
verified clean.

### The audit (full detail in worklog.md Tasks 5-7)

Tables re-verified PROGRAMMATICALLY against ground truth (all EXACT):
* kSineTable 5120/5120 vs libkmath.s g_SineTable.
* GTE_UNR_TABLE 257/257 vs swanstation gte.cpp unr_table.
* DITHER4 vs swanstation gpu_types.h DITHER_MATRIX.
* FOG_CURVE 17/17 vs decomp D_800AE1C0.
* SH_MAP_EFFECTS_INFOS 21/21 entries FULL positional match vs decomp
  map_info.c (flags/spot/wLI/worldTint/field_E/fogDistance incl.
  Q12(CHUNK_SIZE)/fogColor/overlap/pointLightTint/worldTint/f21/f25).

Engine-math changes since v5, each verified against the actual decomp /
swanstation source text (zero-trust — comments were never believed):
* "v24 D8 CORRECTED" negative-MAC saturation (→0, not 255): CONFIRMED
  against gte.cpp:145-158 TruncateRGB(int32_t) + PushRGBFromMAC's
  re-signing uint32→int32 cast chain.
* sh_progress_weight / sh_clz32 (func_8003F6F0): line-for-line logic
  match vs world_effects.c:590.
* sh_env_blend family (func_8003F838/8003FD38/8003FE04/8003FCB0 +
  Math_WeightedAverageGet): branch-for-branch match incl. the D1
  verbatim fix (Q12(1/6)=682 truncation, Q12_MULT by 4915).
* sh_env_transition_start / sh_env_tick primType blend
  (Gfx_MapEnvStepUpdate 0x8003EF74 + Gfx_EffectsUpdate lines 411-428):
  match; the raised-cosine progress driver is map2_s00.c:1358-1366's own
  event curve rescaled 40..100→0..100 (documented deviation: the game's
  40% head start hides behind a ScreenFadeCmd the wallpaper lacks).
* v29 weather u16 masking: CONFIRMED vs particle.c:80-81 AND 365-366 —
  E0CB6/E0CB4 are u16, E0CB0 is u32; both Particle_SystemUpdate variants
  truncate.
* sh_particle_weather_target_set (sharedFunc_800D0B18) and
  sh_particle_weather_tick (the 512-tick sine crossfade driver + the
  0x200 completion): line-for-line / branch-for-branch match.
* gte_unr_divide vs swanstation UNRDivide (gte.cpp:414-456): VERBATIM
  (overflow guard + CLZ normalization + the whole table chain).
* The raster modulate Fix #1 (((tr>>3)*vr)>>4) confirmed present.
* Vulkan support stack: vk/vulkan_loader.h, vk/types.h,
  vk/vulkan_entry_points.h, vk/vulkan_entry_points.inl, vk/builders.cpp
  are BYTE-IDENTICAL to swanstation; vk/vulkan_loader.cpp is NOT — it
  differs only by the deliberate retro_atomic -> std::atomic seam (19
  diff lines: `#include <retro_atomic.h>` -> `#include <atomic>`, the
  two `retro_atomic_int_t vulkan_module_ref_count` declarations ->
  `std::atomic_int vulkan_module_ref_count = {0}` (both the _WIN32 and
  POSIX arms), 4x `retro_atomic_inc_int(&vulkan_module_ref_count)` ->
  `vulkan_module_ref_count++` and 2x
  `retro_atomic_fetch_sub_int(&vulkan_module_ref_count, 1) > 1` ->
  `(--vulkan_module_ref_count) > 0`; the NDK build has no
  libretro-common, so retro_atomic.h cannot be included — semantics
  preserved: fetch_sub's old-value>1 is the same "refs remain" test as
  the pre-decrement's new-value>0); builders.h/util.{h,cpp} differ ONLY
  by the documented include-path seam (sw_shim_deps.h shims the three
  util.cpp deps).
* ApplyDithering GLSL (both flavors) is CHARACTER-FOR-CHARACTER
  swanstation gpu_hw_shadergen.cpp:866-880.
* sh1_jni.c / Sh1Native.java / Sh1WallpaperService.java: clean — the
  Java layer never invents engine state; every runtime path routes
  through the engine's own pending-slot seams consumed on the engine
  thread. The v10.0 back-navigation and v10.1 BUG 1/2/3 fixes verified
  present; 57/57 JVM tests pass.

### THE defect found (v10.2 AUDIT FIX — fb_put quantize-flag branch)

Both hardware shaders (HW_FS_MESH_GLES in sh1_hw_shaders.h AND
vk/hw_mesh_vk.frag + its precompiled SPIR-V) branched the output
quantization on `v_flags.x != 0` instead of the QUANTIZE BIT. flags.x =
dither | quantize<<1, and the CPU's fb_put gates on quantize ALONE —
dither is inert without it. In the reachable (q=0, d=1) mode (--modern /
camdat psxWobble:false + dither ON — dither defaults ON), the GPU
backends wrongly rendered 15-bit-quantized+dithered output while the
software renderer rendered the plain 8-bit clamp: a genuine HW/SW
divergence. The shaders' own comments documented the correct mapping
("quantize && dither / quantize only / neither") — the code
mis-implemented the outer condition.

Fix: the outer branch now tests `(v_flags.x & 2) != 0` (the quantize
bit), exactly like fb_put, in BOTH flavors. The Vulkan SPIR-V was
regenerated with glslang 15.2.0 — the toolchain first PROVEN to
reproduce the prior .spv byte-identically from the prior GLSL, so only
the fixed branch's bytes moved (vert unchanged: byte-identical; frag
3764→3769 words). sh1_hw_vk_spv.h regenerated from the new bytes.

Proof harness (scripts + fb_put_equivalence.c, exhaustive): the FIXED
GPU chain ≡ the CPU fb_put chain for ALL FOUR (q,d) flag combinations
and ALL inputs (c in [-64, 320] × every dither cell × both
polarities) — ZERO divergences; the v10.1 branch DIVERGES in (q=0,d=1)
(e.g. c=1: CPU=1, v10.1 GPU=0) — the defect and its closure are both
machine-proven.

### Regression proofs (v10.2)

* DESKTOP GOLDEN SHOT: the v10.2 engine renders the deterministic
  t=2.5 still BYTE-IDENTICAL to the v5-audited baseline (MD5
  258c6bef961cc58c5116d2e14f7a5759 — the same value recorded in the
  v5 worklog entry): the software path is untouched by the audit fix
  (the fix lives in the Android/HW shader sources only).
* blit_crop_test (the v10.1 battery, re-verified against a FRESH
  brace-counted extraction of the CURRENT and_blit): 816,842,146
  checks, 0 failures — cover in both orientations, isotropy, monotonic
  DDA, symmetric center, clamped offsets, RGB_565, stride.
* 57/57 JVM unit tests pass (v10.1 suite unchanged).
* Identity: applicationId xyz.zedler.patrick.doodle.SH1.veH8pT
  (the documented dot-segment form of the requested dash suffix),
  versionCode 62, versionName 10.2, label "SH1 Fog v10.2",
  arm64-v8a only, 16 KB page-aligned, signed with the project keystore.

---

## v10.3 addendum — TRUE CROP PANNING + the universal back guarantee

Mission: real-device testing proved both v10.2 "fixes" failed — moving the
crop area shifted the view instead of panning a true 2D crop, and the
system back button silently did nothing. This release diagnoses both
defects at the evidence level and fixes them permanently.

### Bug 1 (crop) — the diagnosis and the fix

The AUDIT (source + the shipped APK dex, decompiled) DISPROVED the
hypothesized root cause: the crop offsets (`g_and_crop_x/y` →
`sh1_android_set_crop` → JNI `setCropOffset` → the editor/settings/service
pushes) reach EXACTLY ONE consumer — `and_blit`, the 2D presentation blit.
The projection (`render_frame`: aspect = fb->w/fb->h, fov = cam->fovDeg),
`cam_update_track`, the turn filter and every camera path have ZERO crop
input.

The REAL defect: the Camtrack editor preview was letterboxed to the
RASTER's aspect (320:224), so `and_blit`'s strict center-crop degenerated
to an exact fit — the crop offsets were VISUALLY INERT on the preview.
Dragging the crop moved the overlay rect while the rendered scene never
panned; the only visible motion was the natural camtrack camera — exactly
the reported "the crop window does not pan over the rendered scene; the
3D camera angle/center shifts instead".

The FIX (v10.3): the editor preview frame now carries the DEVICE DISPLAY's
aspect ratio (height-capped ~42%, centered) — the engine's OWN `and_blit`
then performs the REAL strict center-crop with the LIVE offsets on the
preview surface. The preview IS the WYSIWYG mirror of the phone screen:
dragging the preview (the overlay is now the full-surface drag layer, with
direct-manipulation 1:1 finger tracking at the content scale) pans the
rendered content itself on the next presented frame. Engine C code is
BYTE-IDENTICAL to v10.2.

The PROOF (desktop harness, `bench/crop_pan_invariance.c` — the REAL
fog_poc.c translation unit compiled with the REAL `__ANDROID__`
presentation block on Linux stubs):
* PROPERTY 1 (raster invariance): with the crop seam set to (-1,0),
  (0,0), (+1,0), the deterministic `--shot t=2.5` render is BYTE-IDENTICAL
  (md5 7f7b16dd5a59ad4461f24214a239f49e for all three) — the crop offsets
  cannot alter any 3D vertex transform, camera matrix, projection or
  rasterization byte.
* PROPERTY 2 (destination pan): 1,111,320 destination pixels across the
  three offsets verified against the independently re-implemented 16.16
  DDA window math — every pixel matches the exact shifted sampling window
  (origins: col 0.00 / 109.60 / 219.20 of 320 at 1080x2400).
* The v10.1 verbatim-extraction battery re-run: 816,842,146 checks,
  0 failures (strict center-crop, isotropic, full-bleed, clamped).

### Bug 2 (back) — the diagnosis and the fix

The AUDIT: every app-level back path is correct in source AND in the
shipped dex (editor state-driven callback, sheet interception added at
START/removed at STOP, trampoline CLEAR_TOP|SINGLE_TOP, taskAffinity
isolation, Activity pinned 1.9.3, `enableOnBackInvokedCallback=true`).
The v10.2 release contained ZERO Java back-code changes (its diff vs
v10.1 is only the GLES/Vulkan fb_put shader fix + strings) — the claimed
"back button fix" never existed. The v10.0/v10.1 Robolectric tests
dispatched through `dispatcher.onBackPressed()` only — bypassing the
platform `OnBackInvokedCallback` bridge entirely, the exact layer a real
API 33+ device exercises. In androidx.activity 1.9.x that bridge
registers/unregisters ONLY on enabled-state TRANSITIONS
(`updateEnabledCallbacks` → `updateBackInvokedCallbackState`): whenever
NO callback is enabled (root destination, no sheets), the platform
callback is UNREGISTERED — the app then depends entirely on the
system-default path, the layer reported dead on the real device.

The FIX (v10.3 — the universal terminal back callback, in MainActivity
(covers SettingsActivity) and CamtrackEditorActivity):
* Registered FIRST (= lowest LIFO priority — every higher layer: the nav
  stack's pop, the sheet dismissal, the editor's exit guard — consumes
  back before it) and ALWAYS ENABLED.
* This keeps `hasEnabledCallbacks` permanently true → the platform bridge
  stays REGISTERED for the activity's whole lifetime → the system always
  delivers back INTO the app on the predictive-back opt-in path. A
  bridge-level silent death is structurally impossible now.
* When reached it ACTS, never silent: `navigateUp()` (pops a stacked
  destination) else `finish()`.

New Robolectric coverage: the bridge-registration invariant, the framework
`ComponentActivity.onBackPressed()` entry on stacked + root, the editor's
back semantics (deeper page → TRACKS → finish), and the WYSIWYG preview
geometry + drag math + persistence (EditorCropPreviewTest).

---

## v10.4 addendum — the v10.2 FULL-CONTEXT crop editor, restored

Real-device verdict on v10.3: the universal back button WORKS (kept,
untouched); the crop interaction was rejected. With the v10.3 WYSIWYG
preview (device-display-aspect surface, live-cropped by and_blit),
dragging pans the rendered CONTENT under a fixed phone-shaped window —
and a narrow slice of the perspective render sliding by reads exactly as
"the camera angle rotated". The user's demanded model (verbatim intent):
the crop is a TRANSLATION of the "camera box" — think of the sides as
vertical letterboxes whose SIZES shift — with the FULL context visible
(what is being left out), and the scene itself must be actually cropped
without the camera being manipulated.

### What v10.4 changes (editor presentation ONLY — engine byte-identical)

* `CamtrackEditorActivity.applyPreviewAspect()` is REVERTED to the v10.2
  full-frame model: the preview frame is letterboxed to the ENGINE
  RASTER's aspect (320:224 default). The engine's own strict center-crop
  degenerates to an EXACT FIT on that surface — the FULL framebuffer is
  always visible, the rendered scene NEVER pans on the preview.
* `Sh1CropOverlayView` is REVERTED to the v10.2 overlay: it draws the
  phone screen's crop window (the SAME uniform-cover math as and_blit)
  with a semi-transparent scrim OUTSIDE it (what the screen crops away —
  the letterbox bars whose sizes the offsets shift), a crisp stroke and
  corner brackets. DRAG TRANSLATES THE WINDOW BOX over the fixed scene;
  the image never moves. The X/Y sliders and the persisted state are
  unchanged (same normalized -1..1 offsets, same prefs, same session-end
  re-assertion to the wallpaper engine).
* The v10.3 additions that are KEPT verbatim: the universal terminal
  back callback (MainActivity + editor — the confirmed-working back
  fix), the Choreographer frame-tick advance guard, EditorBootSmokeTest,
  the desktop invariance harness (`bench/`, `proof/`).

### What v10.4 does NOT change (the actual crop — already correct)

The native seam is BYTE-IDENTICAL to v10.1/v10.2/v10.3 (verified by
diff): `g_and_crop_x/y` reach EXACTLY ONE consumer — `and_blit`, the 2D
presentation blit. On the PHONE (display-aspect surface) the wallpaper
performs the REAL strict center-crop: the offsets slide the 16.16 DDA
source-rect origin over the fully rendered framebuffer — a pure 2D
window pan; the raster, the projection, the camera and the camtrack are
provably offset-invariant (desktop proof: byte-identical --shot renders
at crop -1/0/+1, md5 7f7b16dd5a59ad4461f24214a239f49e). The scene IS
actually cropped on the device — never a camera manipulation.

The distinction v10.4 restores: ON THE EDITOR PREVIEW the offsets are
deliberately inert (exact-fit aspect — the full context stays visible
and the WINDOW BOX translates); ON THE PHONE they are the live 2D crop.
v10.3 collapsed those two surfaces into one WYSIWYG view and thereby
made the content pan — the interaction the user rejected.

Identity: applicationId xyz.zedler.patrick.doodle.SH1.hk2lBg
(versionCode 64, versionName 10.4, label "SH1 Fog v10.4"), arm64-v8a
only, 16 KB page-aligned, signed with the project keystore.

---

## v10.7 addendum — FIXED PACKAGE NAME

User mandate: "make the package name: com.fog.sh.wallpaper". The v9.7
dynamic dot-segment scheme (xyz.zedler.patrick.doodle.SH1.<rand>) is
RETIRED. applicationId is now the fixed, clean
com.fog.sh.wallpaper.

What the rename touches and why it is safe:
* applicationId ONLY (app/build.gradle) + versionCode 67 / versionName
  10.7 + the changelog entry. ZERO Java/Kotlin/resource changes.
* The Java namespace stays xyz.zedler.patrick.doodle, so the R class,
  every manifest relative component name, the wallpaper metadata
  android:settingsActivity FQCN and ALL 20 JNI symbols
  (Java_xyz_zedler_patrick_doodle_*) are untouched — the engine build
  and bindings are byte-identical.
* All runtime package references are dynamic (getPackageName(),
  PrefsUtil's "<pkg>_preferences" name), so the app is internally
  consistent under the new ID. Verified by grep: no source file pins
  the old applicationId.
* Android treats a renamed applicationId as a NEW app: no in-place
  upgrade from any prior build. Fresh data sandbox (prefs + DE engine
  data start clean, bundled assets re-copied on first surface), and
  the live wallpaper must be re-picked once in the system picker. The
  old app keeps working until uninstalled.

Identity: applicationId com.fog.sh.wallpaper (versionCode 67,
versionName 10.7, label "Fog Wallpaper"), arm64-v8a only, 16 KB
page-aligned, signed with the project keystore.

---

## W104 twin-sync addendum — the engine follows PoC main 934fd2a (v33.209)

The vendored engine twin (app/src/main/cpp — the unity-build stub
fog_poc.c + the sh1_*.c components it #includes, the same TU the APK's
libsh1.so and bench/fog_poc compile) is twin-synced to PoC main
934fd2a, the W104 wave (the W102 sync had it at 8de18d4):

- **19 byte-copies** — drool_tim_data.h, sh1_acid.c, sh1_anm.c,
  sh1_audio.c (W104-A: the winmm waveOut fallback + the voice-pool
  bound — inert on Android, `_WIN32` compiles to nothing, but the TU
  stays byte-identical per the twin contract), sh1_drool.c, sh1_fx_pass.c,
  sh1_lens_flare.c, sh1_mapmsg.c, sh1_platform.c,
  sh1_playback_selfview.c, sh1_preview.c, sh1_raster.c (W104-B: the
  tree-halo fix — the hole takes NOTHING, the bg+veil composite moves
  behind FOGPOC_STPVEILON), sh1_render.c, sh1_scene.c, sh1_sh1x_ot.c,
  sh1_tvnoise.c, sh1_vcam.c/.h (the W103 camera decomp additions),
  sh1_water.c (the drool pass-2 collect, PR #401) — all cmp-identical
  to PoC main 934fd2a.
- **fog_poc.c 3-way** — the stub gains the PoC's `#include "sh1_drool.c"`
  block (after sh1_smoke.c, before sh1_raster.c, the PoC stub's exact
  family order — the W102 A1-F2 drool render wiring was dead code in
  the twin until now: the TU was never in the unity build); the include
  order now matches the PoC stub's 1:1 (38 includes).
- **sh1_main.c 3-way** — the whole PoC delta (the W104-A win32 audio
  call sites in run_window_win32 verbatim — inert on Android but the TU
  law keeps them; the W103-cam/--far-chara family; the #403 wave; the
  IPD/aim-key fixes) merged with 0 conflicts; the 3 v33.8-WP
  __ANDROID__/SH1_HW_RENDER graft regions byte-preserved (combined
  region-body md5 dd0719b3697cca164cb0f0fed1a6b5de, pre == post).
- **Untouched (not in the PoC 8de18d4..934fd2a delta)**: sh1_bgm.c (the
  W100-b getter graft), sh1_billboard.c/sh1_env.c/sh1_hud.c (the
  v33.8-WP graft files), sh1_hw_render.c/sh1_jni.c/sh1_hw_vk.cpp (the
  twin's own seam). The wallpaper carries no tools/ipd2gltf.py — the
  ripper drift (PR #404) has no copy to mirror. No new engine files in
  the delta; no CMake/host-build change needed (the unity stub rides
  the #include — no build list to mirror).

**Verified:** the host engine build (bench/build_host_engine.sh) BUILD
OK, 0 warnings (gcc 14.2); THE ANDROID GRAFT GATE PASS (the unity TU +
sh1_jni.c under -D__ANDROID__ -DSH1_HW_RENDER=1 EXIT=0 0/0; nm 17/17
sh1_android_* + the graft statics + the HW seam + the 8/8 sh1_audio_* +
the 7/7 sh1_bgm_* getters + the 9/9 nativeAudio* + the 7/7 nativeBgm*
+ 36 Java_ bridges); the render-parity battery — the twin's host binary
vs the PoC main 934fd2a binary on the SAME inputs, all md5-IDENTICAL:
the OPEN cutscene t=4 (3bb7081f…), THRF9FD --day t=1 (the W104-B
raster fix — 7e7e9a5d…; the PRE-sync twin's same shot DIFFERS
3b73deca…, 34.19% px: the fix provably landed), the mapLink room
ER0201 t=1 (the merge fires, "1 neighbor room(s) merged", and the
absent-neighbor graceful form renders md5-equal with clean stderr), the
tvNoise SPU0401 t=1, the --vcam runtime ER03FD t=2, the
--cutscene-mode OPEN t=12; the W104-A audio-dump parity: THRF905 5 s
deterministic dump md5 db6a99be8f4c8cffb557151337091f2d (220500
frames) == the PoC's own W104-A reference, cross-twin byte-identical;
the drool A/B gate on SU00FF (the staged --drool-at 20.0,1.0,21.5 vs
--no-drool DIFFERS — the drool render wiring is live on the twin — and
the staged shot == the PoC main binary's); the anim suite 0 FAILURES /
25 families; the audio JNI gate SKIP (no riptest set on this host, as
at W100-c/W102 — the getter surface is proven by the graft gate's nm +
the dump md5 instead).

## W120-E1a addendum — the factory feed is the ONLY GLB source (no prebuilt bytes in git)

**The law executed:** the owner's directive — "(HERO.glb and all other
models) should ALREADY be DYNAMICALLY built and CACHED through the glb
factory system, not prebuilt by you!" — carried to completion in this
twin. The 199 committed prebuilt GLBs under `app/src/main/assets/sh1/`
(758,555,164 bytes = 723.4 MB of git-tracked binary payload, the
188-room + 10-chara + HERO staged corpus) are **removed from the tree**
(`git rm`); the APK still bundles the full corpus because CI **stages**
it at build time from the PoC factory's corpus zip. The staged subset
is curated by `tools/glbc_manifest.txt` (one basename per line — the
manifest IS the corpus shape; generated from the removed committed set,
so the staged corpus is byte-identical to what the W114-era feed
refreshed anyway).

**The feed (tools/fetch_poc_glbs.sh, rewritten W114→W120):** selects the
NEWEST `glbc-<fp>` release in sh-clock/PoC carrying `sh1-glbs-full-<fp>.zip`
(max created_at, tie-broken by release id — never list order; the W116
toolchain-cache law: the corpus lives ONLY on glbc- releases), downloads
it (two-step curl: the API hop carries the auth, the signed blob URL
carries none), verifies it (exact size vs the release-asset metadata +
per-member CRC on extraction), and stages exactly the manifest subset
into `app/src/main/assets/sh1` (zipfile.read() validates CRCs; the
staged bytes are what the gradle asset merge bundles). The manifest is
coverage-checked against `camdat.json models[]` (a picker scene the APK
would ship GLB-less is a FATAL) and the staged count must equal the
manifest. **Every failure is a loud hard error — exit 1 — including the
no-token/no-network path** (the W114 graceful skip and the
overwrite-only refresh are retired with the committed bytes: there is
no fallback, an APK must never build silently without its scene
corpus). `scripts/fetch_poc_glbs.sh <dir>` is the documented one-command
local entry (public repo → anonymous works; `POC_PAT` lifts the rate
limit; `POC_GLBS_ZIP` stages from a local zip). `.gitignore` now ignores
`app/src/main/assets/sh1/*.glb` so the staged output can never drift
back into a commit without a deliberate `git add -f`.

**The CI wiring (android.yml):** the feed step now runs in **THREE** jobs
(the all-animations gate — as before — plus the **unit tests**, whose
Robolectric asset tests read the real corpus via
`context.getAssets().open("sh1/THRF9FD.glb")` etc. and would fail on an
asset-less tree, plus the APK **build**, before `assembleDebug/
assembleRelease` so the asset merge bundles the staged corpus; the
diag-unit-hang diagnostic workflow gets it too). Timeouts were widened
(anim-gate 20→25, unit-tests 30→40) for the ~1.1 GB corpus fetch.

**The version-bump law (the fingerprint wiring):** the bump job now
resolves the newest glbc- fingerprint (`tools/fetch_poc_glbs.sh
--resolve`; transient = exit 2 → warned + deferred to the next run,
never red; a rejected token = exit 1 → FATAL) and compares it to the
`glbcFingerprint=<fp>` line recorded in `version.properties` (the
version manifest — gradle reads versionName/versionCode via
Properties(), the third key rides free). A MOVED fingerprint is an
asset change at MINOR level (the task's law; the W119 precedent — the
glbc-3e560bf09152 corpus refresh shipped as v1.83.0): the bump job
bumps MINOR **and records the new fingerprint in the bump commit**, so a
new factory corpus bumps the wallpaper version AUTOMATICALLY with no
repo commit at all. The re-read is per-retry-round (the w9-audit F-1
discipline); a concurrent run recording the same fingerprint makes
this event's bump a no-op (no version burned). The in-repo diff laws
stay the fallback: asset set = `app/src/main/assets/` +
`tools/glbc_manifest.txt` (a new scene = camdat entry + manifest line →
PATCH), code set = engine/shell/res/gradle + the feed wiring
(`tools/fetch_poc_glbs.sh`, `scripts/`) → MINOR; the W75-a5
manual-version guard and the manual tag path stay untouched.

**CI stays green by construction:** the staged corpus is exactly the
199 names CI already consumed at HEAD (the W114-era feed had been
overwriting the committed set with the same factory bytes since W119 —
identical bytes, different storage), so the all-animations gate, the
Robolectric suite, the `-ge 60` APK GLB count and the orphan-GLB
1:1/models[] check all run against the same corpus they passed with at
v1.83.0. Free-tier posture unchanged: public ubuntu-latest runners,
zero workflow artifacts (APKs ride as release assets), no LFS (the
rejected 5×135 MB checkout law — the zip is downloaded to $TMP and
deleted per-job), no blob >100 MB enters git (the largest ever-committed
GLB was the 41 MB seed HERO, now also gone).

**Verified locally:** `bash -n` + the full flow against the live
factory (selection resolves glbc-e1b775a62766 — the current newest —
with the PAT; the 1.19 GB zip downloads with the exact expected byte
size, parses as a zip, all 199 manifest names present, and stages into a
scratch assets dir with the camdat-superset + count + fatal-path checks
exercised). YAML parses (both workflows). No CI run exists in this
sandbox — every step (fetch → verify → stage → build → smoke) is
reasoned-through above instead.

**Remains:** the pack history still carries the removed blobs (the
tree-level deletion matches the PoC's own W115 precedent — no history
rewrite); a history purge would need a coordinated filter-repo + force
push (never unilateral). The GH001 class is fully retired here (no
>100 MB seed blobs anywhere in the tree).

**The follow-up (landed in the same wave):** the sibling W120 branch
(w120/factory-feed, PR #123 — the parallel agent FactoryFeed_Agent_w120e1
doing the same law) hit a REAL CI OOM first: the fresh factory corpus is
BIGGER than the committed vintage it replaces (804 MB vs 723 MB — the
factory HERO embeds the mapAnims/voices payloads, 40 MB -> 135 MB) and the
Robolectric AssetRefresh suite re-copies the whole corpus 2-3x per test,
OOMing gradle's default 512m test heap (run 50220916639; their run
50221654759 went GREEN with the heap fix). This branch carries the same
fix (`app/build.gradle`: unit-test JVM `maxHeapSize = "4g"`, credited to
that run) plus the manifest-exact PRUNE (a stale staged .glb that left the
manifest is removed at staging, so every workspace converges to exactly
what CI stages and the orphan-GLB check keeps its meaning).

## W155 addendum — the voice-stack freshness carry (the fresh chara corpus + the KAU/ICU speakers)

**The audit root (W155-4b):** "the deployed twins ship STALE chara GLBs /
no voice_index sidecar — the app-side symptom persists while PoC HEAD's
corpus is complete (the pre-W110 vintages lack payloads)". On THIS twin
the missing-dialogue root is two-fold: the staged chara vintages
predate the payload laws, and the corpus shape (the 199-name manifest)
never carried KAU/ICU — two of the ten speakers the PoC's own corpus law
(`tools/chara_voice_table.json`: counts {charas 10, lines 617}) demands.

**The carry (data only — ZERO engine-code edits):** the FRESH
complete-rip corpus (the W149 voiceline-coverage harness's emission,
617/617 voice rows payloaded) staged into
`app/src/main/assets/sh1/` — the flat Android staging the cpp's W115 law
reads (`sh1_audio.c`'s `cs_xa_corpus_scan`: the chara GLBs sit BESIDE
the booted room GLB; the assets dir is the booted-GLB dir on-device):
the 11 manifest chara GLBs refreshed + KAU.glb/ICU.glb NEW (the 63-row
Kaufmann + 22-row ICU speaker sets) + ER04FD.glb (NURSE2's authored
room, a manifest room — the verification boot's GLB). All gitignored
under the W120-E1a factory law (`app/src/main/assets/sh1/*.glb`) — the
feed remains the only git-side source; the staged bytes are the local
build workspace's corpus.

**The manifest:** `tools/glbc_manifest.txt` +2 lines (KAU.glb, ICU.glb —
199 → 201 names; sorted place between HUFF02 and LISA). The newest
factory release glbc-0edf83960e8b carries all 38 chara GLBs — its
central directory's speaker members are byte-size-identical to the fresh
vintages for 12/13 (HERO +167,592 B) — so the CI feed stages the same
fresh speaker set the local staging carries; KAU/ICU pass the APK's
orphan-GLB check structurally (both embed `extras.chara.anm.anmRaw` —
the W111 self-contained chara class).

**The parity + build:** the twin's `app/src/main/cpp/sh1_*.{c,h}` are
md5-IDENTICAL to the PoC main 8e38b1e8's (40 .c + 15 .h, all SAME —
untouched by this carry; the NDK is absent from this sandbox, so the
task's substitute proof applies) and the host gcc build
(`bench/build_host_engine.sh`, the same fog_poc.c the APK's libsh1.so
compiles) builds clean.

**The proof (the PoC HEAD binary, run FROM the twin's staged asset
dir):** `/home/z/my-project/repos/poc/fog_poc` (md5 363d1f55… == the
clean rebuild of the PoC main 8e38b1e8 sources)
`--glb <abs>/ER04FD.glb --cutscene NURSE2 --audio-dump 115 s` boots
rc=0 with the corpus-scan summaries registering **617 rows / 0
data-only** (SIBYL 203, LISA 136, HERO 132, KAU 63, DARIA 39, ICU 22,
TAR 16, BLISA 2, MAR 2, BAR 2 — every row payloaded), the DMS-roster
auto-actors binding ./BLISA.glb + ./HERO.glb from the flat staging, and
the dialogue XA firing sfxId 4662 (the 9.23 s Lisa line) — the
missing-dialogue root closed on the app layout.

**NOT carried (the branch-availability law):** PR #759
(w155-lazyvoice — the voice_index.json sidecar emission + the lazy
targeted corpus scan) is NOT merged at the PoC main
(origin/main..origin/w155-lazyvoice carries its 2 commits) — the sidecar
can ride a later twin carry once the PoC merges it; the engine's corpus
scan sweeps the flat assets staging fine without it.

**Remains:** the deployed APK vintage rides CI's feed run (the newest
glbc- corpus fingerprint moves the corpus check to a PATCH/MINOR bump by
the CI's own law — version.properties is the bump job's to write);
the voice_index.json sidecar + the lazy scan ride PR #759's merge.

## W155 twin addendum — the Chara_Load Q12 fix (mirror of PoC #762)

The PoC #762 carry to the twin's `tools/driver_semantics.json`
(byte-identical to the PoC merge `1524409b`): `Chara_Load`'s 1st/4th
arguments are plain integers (`spawn.h:29-31`), not Q12 floats — 18
wrong values across 13 of the 32 corpus `load` rows re-emitted
(`modelIdx 1` stays `1`, not `0.000244140625`; `forceFree 4` stays `4`,
not `0.0009765625`).

- md5: `tools/driver_semantics.json`
  `d27b7c8e1a593ad657f694e8bcf3f6b4` == PoC `1524409b` (post-#762
  main). Pre-state matched the PoC pre-#762 exactly
  (`9611a99589b2125c106369f8555f9523`).
- NOT carried: `tools/gen_driver_semantics.py` — the twin's copy is a
  diverged vintage (matches NO PoC historical state; it graft-merges the
  W137-era shared-camera-feed block and lacks the W148+ generator
  content). Per the twin law the divergence is REPORTED, not
  force-carried; the tracked surface here is the generated json.
- Check: the json parses (`python3 -c json.load` — 9 top-level keys);
  data-only carry, no code touched.

## W155 twin addendum — the AnimFlag_Visible draw gate (mirror of PoC #774)

The PoC #774 carry: `Model_AnimFlagsSet/Clear(&<target>.model,
AnimFlag_Visible)` is the chara DRAW gate (model.h:109-118; the player
`game_sys_states.c:173-179`, the NPC `npc_main.c:362-365`) — HALLWAY
hides the player at step 1, SIP hides NPC1 at 26 and the player at 42;
8 corpus rows now fire (`sem_animflag_fire`, the step -1 default-clause
restore rides sem_end).

- md5 (byte-identical to PoC main 85d37230 unless noted):
  `app/src/main/cpp/sh1_anm.c` `5cae4522…`, `sh1_water.c`
  `f7be983a…`, `sh1_dms.c` `bdc7bccb…`, `sh1_dms_dr_tab.h`
  `76700e10…`; `tools/driver_semantics.json`
  `98ca8aed1ba3b54e31268d158a17cec4` == PoC 6994f141 (the #774 merge;
  stacked on the #762 twin — the W157 json regen stays the W157 twin
  line's).
- THE UNION CARRY (the pre-state disclosure): the twin's `sh1_dms.c` /
  `sh1_dms_dr_tab.h` were at the W157/W158 twin vintages (3283d364 /
  e5f234fe — the PoC #765/#770 BRANCH states the merged W157/W158 twins
  carried), not the PoC pre-#774 states — the PoC main top merge
  (85d37230) reconciled all three waves together. Verified: the PoC
  final `sh1_dms.c` differs from the twin's by EXACTLY the #774 delta
  (the 67-line AnimFlag block; nothing else) and the final `dr_tab.h`
  by exactly the animFlags regen (the 8-row table + the typedef + the
  per-file columns). The carry lands both at the PoC-main final state —
  the W157/W158 twin content is preserved (superset, zero regression).
- NOT carried: `tools/gen_cutscene_drivers.py` (not tracked by the
  twin); `tools/gen_driver_semantics.py` (diverged vintage — reported).
- Checks: host engine build `bench/build_host_engine.sh` BUILD OK;
  Android unity-TU `cc -fsyntax-only -D__ANDROID__ -DSH1_HW_RENDER=1`
  rc=0, 0 errors 0 warnings; the W155-2 dms corpus gate (#773's
  harness, compiled against THIS branch's engine) dumps all 44 staged
  DMS files and cross-checks 0 mismatches — PASS.
## W155 twin addendum — the lazy voice load (mirror of PoC #759)

The PoC #759 engine carry: `cs_xa_corpus_scan(want, nWant)` opens only
the NAMED chara GLBs (`sh1_audio.c:3887`) — the boot scans the REQUIRED
voices, not all ~376 MB; the id→GLB mapping rides the
`glbs_chara/voice_index.json` sidecar (615 ids / 11 KB) emitted by
`tools/ilm2gltf.py --all-chara` and regenerable for any staged vintage
by the new `tools/gen_voice_index.py`. The five callers pass the needed
ids; the full sweep stays the fallback (`--scan-all`, no index, an
unmapped id). This closes the W155 voicefresh REMAINS item ("the
sidecar rides PR #759's merge").

- md5 (byte-identical to PoC main):
  `app/src/main/cpp/sh1_audio.c` `c4a146f2…`, `sh1_audio_sfx.h`
  `bd5eb0c5…`, `sh1_main.c` `ec4a8f68…` — pre-states matched the PoC
  pre-#759 exactly (e7e75988/dc19d181/c710e5a6).
  `tools/ilm2gltf.py` `50a10dc97b2e7b2fad6e62ac1ee8bfcc` == PoC 60cf198f
  (the #759 merge state; the #772 twin stacks the log law on top).
  `tools/gen_voice_index.py` `9d909b1d…` == PoC main (NEW to the twin —
  the sidecar regenerator, `--glb-dir`/`--stdout`, layout-portable).
- DISCLOSED CATCH-UP: the twin's `tools/ilm2gltf.py` was at the W133
  vintage (md5-identical to PoC @22231650 — a pure lag, NO twin-local
  modifications), so this carry brings the W134→W155 ilm2gltf deltas +
  the voice-index sidecar emission together (~747 diff lines).
- Checks: host engine build `bench/build_host_engine.sh` BUILD OK;
  Android unity-TU `cc -fsyntax-only -D__ANDROID__ -DSH1_HW_RENDER=1`
  rc=0, 0 errors 0 warnings; `python3 -m py_compile` on both tools OK.

## W155 twin addendum — the tools log law (mirror of PoC #772)

The PoC #772 carry (W155-2, logging-only, zero functional change):
canonical stdlib logging — default WARNING, `-v` INFO, `-vv` DEBUG; the
CLI contracts untouched (the `-v`/`-vv` flags are the only additive
surface). The twin's shared tools only (the twin tracks 5 of the PoC's
tools):

- md5 (byte-identical to PoC main 616e0c85):
  `tools/ilm2gltf.py` `8a434c60b71136e91fa46c23dfc6063e` — the FINAL
  PoC-main state (the #759 voice-index sidecar emission RECONCILED with
  the log law, exactly as the PoC merge resolved it; 92 diff lines over
  the #759 twin's vintage). `tools/xa_stitch.py`
  `b1091aad49aaa04b1b7661be4a636a32` — pure copy (pre-state
  e6ad1223… == the PoC pre-#772 exactly); 47 diff lines == the PoC's.
- NOT carried (reported): `tools/gen_driver_semantics.py` (diverged
  twin vintage — no PoC historical match), `tools/gen_map_anim_infos.py`
  (the twin's own adapted variant: the W114 docstring + the
  `app/src/main/cpp` OUT path), the 3 `tools/tests` files the PoC PR
  touched (not tracked by the twin), and the remaining 38 PoC tools
  (never tracked — the twin's tools/ is a subset by design).
- Checks: `python3 -m py_compile` both OK; `xa_stitch.py --help`
  boots with the `-v` flag; ilm2gltf's `from ipd2gltf import` sibling
  dependency is pre-existing twin state (line 115 of the W133 vintage)
  — untracked sibling, unchanged by this carry.
## W155 twin addendum — the camera glide + dynamics law (mirror of PoC #776)

The PoC #776 engine carry (audit W155-6 steps 1+2): the dynamics path
routes through `sh1_dms_camera_targets` (the W151-A1 feed-gate form —
the raw `dms_camera_targets_get` bypass skipped the camSet/camShift/
DMS-off law; the UFO3 -20 m X family, map5_s01.c:1048-1049, previously
never applied) and `vcam_cutscene_tick` takes the warp flag PER SOURCE
(`semCamWarp` consumed for the first time — warp==0 is the
scripted-blend GLIDE family, events_util.c:582-713 + vc_main.c:2575-2589's
non-warp branch springs the camera instead of teleporting).

- md5 (byte-identical to PoC main):
  `app/src/main/cpp/sh1_playback_selfview.c` `88eae6644c939c63067bdddb8fce4034`,
  `app/src/main/cpp/sh1_vcam.c` `4a0ea744b215b00d4ea3d0588ca2d95a` —
  pre-states matched the PoC pre-#776 exactly
  (ee9c0569…/b19822d1…).
- Checks: host engine build `bench/build_host_engine.sh` rc=0 BUILD OK;
  Android unity-TU `cc -fsyntax-only -D__ANDROID__ -DSH1_HW_RENDER=1`
  rc=0, 0 errors 0 warnings. The PoC's own POSEDUMP gate evidence
  rides the parent PR #776.
## W155 twin addendum — the per-DMS-file corpus gate (mirror of PoC #773)

The PoC #773 carry: `tools/tests/dms_dump_harness.c` (NEW to the twin)
compiles the REAL `sh1_dms.c` in the same component order as the unity
TU and drives `sh1_dms_parse_buf` → the dms.c:54-323 sampling pipeline
directly — any .DMS dumps WITHOUT the authored-room GLB corpus;
`tools/tests/dms_corpus_crosscheck.py` (NEW) is the independent Python
re-implementation of the verbatim decomp dms.c:54-323 sampler, run
against every dumped file (structural fields, every camera + actor row,
the degenerate-content census). Convention precedent: the twin carries
the PoC's shared test harnesses byte-identically (the W128/W133 twin
carries added camera_limup_gate.py, dms_timer_law_test.py,
w128_d3_clipharness.c, xa_stitch_gate_test.py — all still
md5-identical to PoC main).

- md5 (byte-identical to PoC main):
  `tools/tests/dms_dump_harness.c` `4c646d2c42d5fb044c9c69a11e8514a0`,
  `tools/tests/dms_corpus_crosscheck.py`
  `58d3b1a0ba208e898564fd4206eb0617`.
- RUN ON THE TWIN (the gate executes against the twin's own engine +
  staged corpus): `cc -O1 -std=c99 -I app/src/main/cpp` rc=0; the dump
  harness processed all 44 staged `app/src/main/assets/sh1/*.DMS`;
  `dms_corpus_crosscheck.py` — 44/44 files, 0 mismatches, 0 structural,
  0 degenerate-content — DMS CORPUS CROSS-CHECK PASS (baseline main
  engine vintage; re-run after the #774 twin merges for the animFlags
  regen — verified PASS on that branch too).

## W166 aggregate twin carry — the FINAL PoC-main states of every shared engine TU/tool (mirror of PoC main 1f4a22f8)

The T3-B aggregate: every shared engine TU/tool whose PoC-main state
advanced past the twin's last-carried vintage is carried here verbatim,
in ONE wave (the W166 aggregate). The twin's pre-carry states were all
verified to BE pure PoC-main vintages first (md5-matched against the
PoC blob history per file) — the diff vs PoC main IS the carry list;
every non-matching file is a disclosed divergence, not a silent skip.

PoC-main waves folded into this carry: the driver-law family
(#737/#739/#754/#757 — the falls/jumps/guard laws + the regen'd
`sh1_dms_dr_tab.h` + `tools/driver_semantics.json`), the W152
tick-boundary law + W152-stepInc + W153 chain-segment filter + W155
guarded savegame-else rows (the jump-graph family), #775 the cutscene
tick-domain law (the MapEvent interval=1 grid, 68 Q12 @ 60 Hz), #777
the positional Sfx_WithFlagsPlay family (28 rows + the cam-attenuation
constant fix), #778 the NURSE2 HERO block (HBM7_SLS.ANM), #760 the
hand-written MIN-clamp timer advances (19 handMin rows, timerSteps
324→343), #769 the canonical log law (LOG_ERR/WARN/INFO/DBG across
~700 sites — `sh1_log.h` NEW to the twin, included by 17 carried TUs),
#795 the W166 Sd_AudioStreamingCheck twin (the exact ladder + the three
gate classes), and the #765/#770-era table regens that landed after
the twin's #321/#323-era vintages (verified: the dr_tab/json advanced
past them).

Carried (26 files, all md5-identical to PoC main 1f4a22f8):

- md5 (pre-carry twin → PoC main = post-carry):
  app/src/main/cpp: `sh1_anm.c` `5cae4522…`→`af5d8a2c…`,
  `sh1_audio.c` `c4a146f2…`→`6be462b4…`, `sh1_audio_sfx.h`
  `bd5eb0c5…`→`e211ba50…`, `sh1_bgm.c` `99564cfc…`→`62481eaf…`,
  `sh1_camdat.c` `6425a424…`→`8776ea3e…`, `sh1_dms.c`
  `bdc7bccb…`→`2cb10a66…`, `sh1_dms_dr_tab.h` `76700e10…`→
  `c687040e…`, `sh1_glyph.c` `488ca9c8…`→`3bad19b7…`, `sh1_hud.c`
  `f44a4591…`→`bed742dc…`, `sh1_main.c` `ec4a8f68…`→`11ace0f6…`,
  `sh1_mapmsg.c` `afb94ac2…`→`f69268a5…`, `sh1_playback_selfview.c`
  `88eae664…`→`fbf9e5ae…`, `sh1_preview.c` `943e4b96…`→
  `cffadddd…`, `sh1_raster.c` `4997d2f4…`→`e00f76ca…`,
  `sh1_render.c` `e8a88451…`→`71033479…`, `sh1_scene.c`
  `9c0d0b81…`→`b34ebf7d…`, `sh1_sh1x_ot.c` `67b3bf8d…`→
  `a07bd34f…`, `sh1_tim_viewer.c` `031b4f73…`→`66e4c921…`,
  `sh1_vcam.c` `4a0ea744…`→`5fbcc219…`, `sh1_worldobj.c`
  `9fd09bc5…`→`140d889b…`; `sh1_log.h` NEW (md5
  `81a011417d2cb927b113f6efa95c764a`). tools: `driver_semantics.json`
  `98ca8aed…`→`abc25a82…`, `tests/cutscene_clock_gate.py`
  `0ce144ad…`→`f666a7f5…`, `tests/cutscene_dialogue_test.py`
  `af37de03…`→`b5b6d4ea…`, `tests/driver_semantics_test.py`
  `dc682eb5…`→`f00f73b9…`, `tests/w128_d3_camtrack_audit.mjs`
  `bfa0abcd…`→`d7549ce0…` (full table in the PR body).

DIVERGED — NOT carried (reported, never force-carried):
- `app/src/main/cpp/sh1_inflate.c`: the twin rides the PoC
  `audit/w154-inflate-repeat-overrun` BRANCH state (the repeat-overrun
  REJECTION law, `n + rep > nlit + ndist → failed`), which never
  merged to PoC main — main still has the old bounded-fill truncation
  that the twin's law REJECTS. A verbatim carry would silently revert
  the twin's stricter law. Left as-is; needs the PoC side to land the
  law (or a deliberate twin decision) first.
- `tools/gen_driver_semantics.py` (twin `3cfd267c…`): no PoC-main
  vintage matches (the twin copy predates the W156/W157 generator
  waves and never matched a main blob — the T2-B-era "diverged twin
  vintages" report, still standing). The JSON DATA is carried (final
  regen state); the generator re-sync stays a twin-side task.
- `tools/gen_map_anim_infos.py` (twin `35aff03f…`): the deliberately
  twin-adapted copy (the W114 docstring + the twin output paths) —
  diverged by design, left as-is.

Checks: host engine build `bench/build_host_engine.sh` rc=0 BUILD OK;
Android unity-TU `cc -fsyntax-only -D__ANDROID__ -DSH1_HW_RENDER=1`
rc=0, 0 errors 0 warnings; `sh1_jni.c` under the same flag set rc=0,
0 errors 0 warnings. PRE-EXISTING (identical on baseline main, NOT
introduced here): the nm-gates 3/4 of `bench/android_host_compile.sh`
report 0/17 `sh1_android_` bridges — the twin's Android graft was
stood down at W143 when `sh1_main.c` became PoC-verbatim, and the
script (last updated W111) still encodes the pre-W143 unity-TU
architecture. Flagged for a follow-up twin-side decision (re-home the
graft or retire the nm-gates); out of scope for a verbatim aggregate.

## W164 aggregate twin carry — the PoC-main 7dad0192 states of every shared engine TU/tool (the W164/W167 wave)

The T3-B aggregate (W164): every shared engine TU/tool whose PoC-main
state advanced past the twin's last-carried vintage is carried here
verbatim, in ONE wave. The twin's pre-carry states were all verified to
BE pure PoC-main vintages first (md5-matched against the PoC blob
history per file) — the diff vs PoC main IS the carry list; every
non-matching file is a disclosed divergence, not a silent skip.

PoC-main waves folded in (1f4a22f8 → 7dad0192): the W159 family
(#781/#782 — the driver roster union + the charaId=Chara_None despawn
law across `sh1_anm.{c,h}`/`sh1_dms.c`), the W156 cutscene-row family
(#784/#785/#786/#787 — the dmsLoads cast, the fades dedupe, the
jump-graph steps, the fn-local alias clears), #789/#799/#804/#805 the
AMUSE1 laws (Sd_SfxStop-once, the NUMERIC AnimFlag_Visible census, the
statusInc row), #800 the DAHLIA 52-row anim-info fix, #806 the POOL1
CLD4 Mumbler bind, #808 the HALLWAY hero-rotY consumer
(`sh1_dms_actor_rot_y_add`), #809 the NURSE2 chain-residue law, #812
the W161 map-ANM re-load, #797 the W16X-A SH1X-AMBIENT marker
(`sh1_main.c`/`sh1_audio.c` — the g_audioFormat status tail), the W167
family (#810 the WorldMap Q8 floor, #814-#818 the epilogue lightning/
bolt/world-pool laws + the FIRE_GEOM_SCREEN 224 cite), and the
#781-#808 table regens (`sh1_dms_dr_tab.h` + `tools/driver_semantics.json`
+ the carried generator re-sync + `tools/gen_cutscene_drivers.py` NEW
to the twin — closing the #325/#326 "blocked layer").

Carried (16 files, all md5-identical to PoC main 7dad0192):

- mapped set (10 of the #333-precedent 27): `sh1_anm.c`
  `af5d8a2c…`→`92bb8c15…`, `sh1_audio.c` `6be462b4…`→`de4baf68…`,
  `sh1_dms.c` `2cb10a66…`→`56d68a68…`, `sh1_dms_dr_tab.h`
  `c687040e…`→`e38d4c82…`, `sh1_main.c` `11ace0f6…`→`c0b07e65…`,
  `tools/driver_semantics.json` `b3a5ec37…`→`b0de33e2…`,
  `tools/gen_driver_semantics.py` `04d775ab…`→`4d145763…`,
  `tools/gen_cutscene_drivers.py` NEW `1f7150c2…`,
  `tools/tests/cutscene_clock_gate.py` `f666a7f5…`→`ff36a0f0…`,
  `tools/tests/driver_semantics_test.py` `f00f73b9…`→`da2cdb61…`.
- beyond the mapping, required by this wave's interlocking laws (6):
  `sh1_anm.h` `e85917a5…`→`98591d28…` (the W159 despawn decls the
  carried `sh1_anm.c`/`sh1_dms.c` call — the unity build FAILS without
  it), `sh1_anm_npc_infos.h` `0aa7276b…`→`f67af74f…` (#800), 
  `sh1_player_state_map.h` `f19ca6e6…`→`03c5c348…` (W167 #810),
  `sh1_fire.c` `86274e76…`→`4c88104f…` (#818), `sh1_lightning.c`
  `37612936…`→`6159f994…` (W167 #814-#817), `sh1_water.c`
  `f7be983a…`→`6c9073fe…` (#810/#782).
- already at parity (18 of the mapped 27 — skipped): `sh1_audio_sfx.h`
  `sh1_bgm.c` `sh1_camdat.c` `sh1_glyph.c` `sh1_hud.c` `sh1_log.h`
  `sh1_mapmsg.c` `sh1_playback_selfview.c` `sh1_preview.c`
  `sh1_raster.c` `sh1_render.c` `sh1_scene.c` `sh1_sh1x_ot.c`
  `sh1_tim_viewer.c` `sh1_vcam.c` `sh1_worldobj.c` +
  `tools/tests/cutscene_dialogue_test.py` +
  `tools/tests/w128_d3_camtrack_audit.mjs`.

DIVERGED — NOT carried (reported, never force-carried):

- `app/src/main/cpp/sh1_inflate.c`: unchanged from the W166 report —
  the twin rides the PoC `audit/w154-inflate-repeat-overrun` BRANCH
  state (the repeat-overrun REJECTION law), still absent from PoC main
  (md5 53203f52 vs the twin's 642ede43). Left as-is.
- `tools/gen_map_anim_infos.py` (twin `35aff03f…`): the deliberately
  twin-adapted copy (W114 docstring + twin output paths) — diverged by
  design, left as-is. Every OTHER twin tool/test now verified at
  PoC-main parity.
- RESOLVED this wave: the #333-reported `tools/gen_driver_semantics.py`
  twin-vintage divergence is closed — the verbatim PoC-main state
  (4d145763) supersedes the #325/#326 hand-patched twin state; the
  W156-A/E laws it carried are upstream now. The JSON splice debt
  (#325/#326's timerC6s/camSets carry-debt) is likewise superseded by
  the PoC-main regen carried verbatim.
- `sh1_main.c` divergence-check: none found — the twin's pre-carry
  state (11ace0f6) IS the pure PoC 1f4a22f8 vintage (the W143
  stand-down; the Android entry surface rides `sh1_jni.c`, untouched),
  so the carry is verbatim, no hunk-level graft needed.

Checks: host engine build `bench/build_host_engine.sh` rc=0 BUILD OK;
Android unity-TU gate 1 `cc -fsyntax-only -D__ANDROID__ -DSH1_HW_RENDER=1`
rc=0, 0 errors 0 warnings; gate 2 `sh1_jni.c` (+`-DSH1_JNI_CLASS`) rc=0,
0 errors 0 warnings; `tools/tests/driver_semantics_test.py` 46 ok,
0 FAIL (check 10: the carried generator regenerates the carried JSON
byte-identically). PRE-EXISTING (identical on baseline main, NOT
introduced by this carry): the nm-gates 3/4 of
`bench/android_host_compile.sh` still report 0/17 `sh1_android_` bridges
(the W143 stand-down vs the W111-era script), as flagged at W166.
