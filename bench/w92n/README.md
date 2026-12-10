# W92-n — Wallpaper graft repair: PR #96 merge + the Android graft restore + the seam sync

Agent: WPGRRAFT_Agent_w92n_AndroidGraft (Task ID W92-n). Branch: `audit/w92n-android-graft`
(based on wallpaper main `62ac80d` = W90c2 twin + the 1.52.0 bump; pushed, NOT merged into main —
the primary merges after review). The finding being repaired: W92-d's CRITICAL repo-level
finding (the W90 twin sync `557f915` wholesale-replaced the Android app's `sh1_main.c` with the
PoC twin, deleting the Android graft — libsh1.so could not build; merging #96 alone did NOT
restore it).

Tools + evidence: `/home/z/my-project/audit/w92n_tools/` (graft_splice.py — the anchor-asserted
3-way splice; graft_verify.py — the 7-block byte-identity proof). The W92-d reproduction
recipe was reused verbatim (host `cc` + the `w92d_regen/hwstub{,_jni}` EGL/GLES3/Android stubs).

---

## 1. PR #96 merge — DONE FIRST (merge commit bde2d8c)

`git merge --no-ff audit-v45/hw-w89-seam` on top of `62ac80d`: **AUTOMATIC, zero conflicts**;
the merged `app/src/main/cpp/sh1_hw_render.c` verified **byte-identical to the PR tip
(`107c7be`)** — `git diff audit-v45/hw-w89-seam HEAD -- app/src/main/cpp/sh1_hw_render.c` is
empty. Merge message cites W92-d's verification (EXIT=1 with exactly 3 errors at the PR base →
EXIT=0 at the tip, 0 warnings at `-Wall -Wextra -Wno-unused-parameter`; verbatim-correct vs
both PoC main `bf36e29` and the wallpaper twin; touches only sh1_hw_render.c +155/-49).
The #96 seam port had to land FIRST: the graft's tail include gate pulls `sh1_hw_render.c`
into the engine TU, so the graft cannot compile against the pre-W89 seam.

Baseline re-reproduced before the repair (the W92-d recipe, from `w92d_regen/wp_base` = the
d37cb7e checkout): `cc -fsyntax-only -std=gnu99 -D__ANDROID__ -DSH1_HW_RENDER=1` on the unity
TU `fog_poc.c` → **EXIT=1 with exactly the 3 errors** (FxPrim depthM member gone at
sh1_hw_render.c:2461, the 14-arg fx_blit_gouraud_tri at :2458, the deleted sh1x_water_fx_draw
at :2598) — all three fixed by #96, exactly as W92-d reported.

---

## 2. THE GRAFT RESTORE — verbatim 3-way from d37cb7e (the pre-W90 graft source)

Method (the W89 sync's discipline, per the PoC WORKLOG: "sh1_main.c 3-way ... grafts intact"):
the graft = the Android-only blocks of d37cb7e's `app/src/main/cpp/sh1_main.c` /
`sh1_billboard.c`, re-applied onto the CURRENT twin (W90c2 engine) — NOT a wholesale copy.
Spliced by `graft_splice.py` (each block anchored, uniqueness-asserted), then proven by
`graft_verify.py`: **ALL 7 GRAFT BLOCKS BYTE-IDENTICAL to d37cb7e**.

A full-file diff of the grafted `sh1_main.c` vs d37cb7e's shows exactly **17 hunks, ALL of them
twin-side W90b/W90c/W90c2 engine evolution** (the --cutscene-dynamics/--cutscene-light-dump
flags, --brightness/--maplink-dir, the pan-parse comment trim, the W90c2 water/env work) —
**zero hunks touch any graft region**, and the twin evolution is fully preserved.

### 2a. The graft inventory — sh1_main.c (source: d37cb7e `app/src/main/cpp/sh1_main.c`)

| # | d37cb7e lines | new sh1_main.c lines | the block |
|---|---------------|----------------------|-----------|
| 1 | 1338–2101 | **1338–2101 (the SAME lines)** | the `#ifdef __ANDROID__` backend block: the android/log/pthread/fcntl/unistd includes, ALOGI/ALOGE + the printf→logcat route, the g_and_* seam statics (win/lock/visible/key/quit/freeze/freeze_dirty/crop_x/crop_y/env/weather/env_trans/seek/seek_valid/paused/rate/tilx/tilt/fps_cap + the g_stat_* diagnostics set), **the 17 sh1_android_* bridge functions**, the static `and_blit` (the strict center-crop presenter), the `#ifdef SH1_HW_RENDER` forward decls (sh1_hw_set_backend/sh1_hw_render/sh1_hw_shutdown, d37 :1770-1774 → new :1770-1774), and **run_window_android** (d37 :1776-2099 → new :1776-2099) with its 4 HW-dispatch sites (`sh1_hw_render` vs `render_frame` at d37 :1918/:2016/:2022 + the `sh1_hw_shutdown` at :2092), closed by `#endif /* __ANDROID__ backend */` |
| 2 | 2103–2116 | 2103–2116 | `run_realtime`'s `#elif defined(__ANDROID__)   /* v33.8-WP: the wallpaper surface backend */` → `return run_window_android(A);` arm |
| 3 | 3348–3356 | 3397–3405 | the `--hw gles|vk` argv flag, `#if defined(__ANDROID__) && defined(SH1_HW_RENDER)` (inserted between the --track and --dbg-item arms, verbatim; +49 lines of twin drift above it) |
| 4 | 5545–5550 | 5635–5640 (EOF) | the tail composition gate: `#ifdef SH1_HW_RENDER` + `#include "sh1_hw_render.c"` + `#endif` — the include that un-orphans the seam |

The block lands at the same line numbers because the insertion point (the `#endif /* platform
backends */` at :1333 + the dispatcher header at :1335-1337) is byte-identical in both vintages
(verified by diffing d37 :1300-1337 vs the new :1300-1337 — IDENTICAL), and every twin change
since d37cb7e sits below :2116.

The 17 bridges (d37 = new line numbers): set_window :1393, set_visible :1404, post_key :1406,
request_quit :1409, set_crop :1419, set_env :1435, set_weather :1439, set_env_trans :1450,
seek :1474, set_paused :1479, set_rate :1483, set_tilt :1502, set_freeze :1516, get_stats :1556,
grab_frame :1568, set_fps_cap :1588, prefetch :1597 — the exact set sh1_jni.c extern-declares
(sh1_jni.c:48-64, unchanged since d37cb7e).

### 2b. The graft inventory — sh1_billboard.c (the S32 transition machinery)

W92-d's finding named `sh_env_transition_start`'s definition (was sh1_billboard.c:626 at
d37cb7e). The repair restores its WHOLE machinery, because the W90 wholesale replace deleted
not just the definition but the blend machinery it drives — a definition-only restore would
compile but leave the Auto-Mode day/night transition a dead store (the twin's sh_env_tick now
copies env84 into env1C directly every tick, i.e. an INSTANT swap — while
live_apply_env_transition's printf still promises "gradual blend ... over ~3 s (raised-cosine,
func_8003F6F0 + func_8003F838)"). The machinery is a WALLPAPER-ONLY graft (every block is
commented "v33.8-WP (v10_7 graft)"; the PoC never had primType/envEC — verified: no commit in
PoC history touches them; the surviving sh1_env.c:494 comment says so: "wallpaper-only: the PoC
has no transition state to clear"). The ShEnv struct fields it uses SURVIVED at main (sh1_env.c
:297-307 unchanged since d37cb7e — W90 did not replace that TU).

| # | d37cb7e lines | new sh1_billboard.c lines | the block |
|---|---------------|---------------------------|-----------|
| 5 | 585–638 | 568–621 | `sh_clz32` + `sh_progress_weight` (func_8003F6F0 verbatim) + `sh_env_transition_start` (the __ANDROID__-gated func_8003F170 S32 arm, W74-a5 gate) |
| 6 | 705–723 | 692–710 | the sh_env_tick S32 blend arm — `if (env->primType == 0)` plain copies (verbatim) `else` the raised-cosine progress blend (transT/angle/oneMinusCos/progressQ12/sh_progress_weight/sh_env_blend envEC→env84, completion at weight>=4096) |
| 7 | 935–940 | 934–939 | the v43 WA1-1 restart parity clear in sh_env_reset: `env->primType = 0; /* cancel any in-flight S32 blend */` |

All three byte-identical to d37cb7e (graft_verify.py blocks 5-7).

### 2c. Adaptations (the only places the graft met changed twin surroundings — comments/insert-points only, ZERO code adaptation)

1. **sh1_billboard.c insert point moved around the W90c brightness knob.** At d37 the S32 defs
   block (5) sat directly between the light-table function's close and `sh_env_tick`; the W90c
   twin inserted `g_cfgBrightness` (the W90c Options-slider knob) at exactly that spot. The
   block re-inserts BEFORE the knob (new :568-621), the knob keeps new :622-624, sh_env_tick
   follows. Function order is irrelevant in the unity TU (all statics, defined before use).
   BEFORE (d37): `}` light-table → CLZ block → sh_env_tick. AFTER (new): `}` light-table →
   CLZ block → W90c brightness knob → sh_env_tick.
2. **The S32 arm re-application consumed the twin's 2 plain copy lines.** The twin's
   sh_env_tick had `env->env1C[0] = env->env84[0]; env->env1C[1] = env->env84[1];` (the W90
   form, == the PoC twin). The graft restores the if/else whose primType==0 arm re-adds those
   exact 2 lines verbatim (the preceding 5-line v8-VERBATIM comment block is byte-identical in
   both vintages — the anchor). BEFORE (twin): the comment + 2 copy lines. AFTER (== d37
   :700-723): the comment + the graft comment + if/else.
3. **The seam's stale W87-V4 comment sentence removed** (part of the seam sync, §4): "The
   GLASS family rides the same guarded loops as the SW walk (no explicit glass headroom
   upstream either — glass truncates at nPostCap identically to the SW twin in extreme
   scenes)." — false after the nGlassTvCap port; replaced by the V45 B2-F1 comment block.
4. **The seam's v43 +65 note updated**: "the TV collect (24 max) + the quad loop's unguarded
   pushes must stay under SNOW_COUNT_MAX + 65" → the zone collect form (the TV's 24 now ride
   their own +24 reserve).

No other graft content met changed surroundings: the anchor regions (backends end, dispatcher
header, run_realtime, --track/--dbg-item arms, main's tail, the light-table close, sh_env_reset)
are byte-identical between d37cb7e and the current twin.

---

## 3. THE PROOFS

### 3a. Host-compile (the W92-d recipe, reused verbatim + the warning bar)

```
cc -fsyntax-only -std=gnu99 -D__ANDROID__ -DSH1_HW_RENDER=1 -Wall -Wextra -Wno-unused-parameter \
   -I app/src/main/cpp \
   -I /home/z/my-project/audit/w92d_regen/hwstub \
   -I /home/z/my-project/audit/w92d_regen/hwstub_jni \
   app/src/main/cpp/fog_poc.c        # the unity TU: all 32 sh1_*.c components + the graft + the seam
→ EXIT=0, 0 errors, 0 warnings
cc ... sh1_jni.c (same flags + -DSH1_JNI_CLASS=xyz_zedler_patrick_doodle_service_Sh1Native)
→ EXIT=0, 0 errors, 0 warnings
```

### 3b. The nm proof (the 17 bridges + the whole composition)

```
cc -c -std=gnu99 -D__ANDROID__ -DSH1_HW_RENDER=1 -I ... fog_poc.c -o probe.o → EXIT=0
nm probe.o | grep -c ' T sh1_android_'  →  17/17  (T = global text, exactly the JNI TU's extern set)
+ t run_window_android, t sh_env_transition_start (the restored statics)
+ B g_hwBatch (the sh1_hw_types.h:58 extern's definition — the seam un-orphaned)
+ T sh1_hw_set_backend / sh1_hw_render / sh1_hw_shutdown (the seam API)
```

Baselines re-reproduced for contrast (both before the repair, from the W92-d evidence dirs +
a throwaway worktree):
- **d37cb7e + SH1_HW_RENDER=1** (pre-#96 seam): EXIT=1, exactly W92-d's 3 seam errors.
- **origin/main 62ac80d + -D__ANDROID__**: EXIT=1 — `sh1_hud.c:161: error: implicit declaration
  of function 'sh_env_transition_start'` (W92-d's reproduced error), no object, **0 sh1_android_
  symbols**; the crop-pan harness (bench/crop_pan_invariance.c — the documented desktop proof of
  the Android presentation block, which #includes fog_poc.c with the REAL __ANDROID__ block)
  fails to build with the 3 graft-loss errors (sh_env_transition_start / sh1_android_set_crop /
  and_blit) — a SECOND host-side test W90 silently broke, now green again.

### 3c. The host-side test suite (what the repo actually ships as gates)

- `bench/build_host_engine.sh` — the host engine build gate: **BUILD OK**, 0 warnings.
- `bench/anim_suite.py` — the CI anim-gate (25 families, A/B + seq pixel proofs):
  **25/25 PASS, 0 FAILURES** (identical verdict set to the W90c2 baseline: the graft is fully
  `__ANDROID__`-gated, the host render path byte-unaffected).
- `bench/extract_and_blit.sh` + `bench/blit_crop_test.c` — re-extracted the crop seam + and_blit
  VERBATIM from the restored sh1_main.c (the extractor finds them back at **sh1_main.c:1416-1426
  (crop state) and :1613-1762 (and_blit) — d37cb7e's own line numbers**; the regenerated header
  `bench/and_blit_extracted.h` is committed). The battery: **816,842,146 checks, 0 failures —
  PROOF PASSED** (strict center-crop, isotropic by construction, full-bleed both orientations,
  clamped offsets; the v10.0 contrast leg still fails as designed).
- `bench/crop_pan_invariance.c` + `bench/verify_crop_invariance.py` (the v10.3 Phase G desktop
  proof, REAL __ANDROID__ TU on Linux stubs): **PROPERTY 1** the three crop-offset deterministic
  shots (-1,0 / 0,0 / +1,0) are byte-identical (md5 `507ef8bd951925c0d3be20387564f342` x3 —
  differs from CUSTOM.md's documented `7f7b16dd...` because the engine twin rendered it at the
  W90c2 vintage, not v10.3; the invariant is the 3-way identity, which holds);
  **PROPERTY 2** 1,111,320 destination pixels (370,440 x 3 offsets) match the independently
  re-derived 16.16 DDA window math exactly (window 100.79 of 320 cols; origins col
  0.00 / 109.60 / 219.20 — the documented values). **PROOF COMPLETE.**
- `bench/fb_put_equivalence.c` (standalone): CPU fb_put chain == the fixed GPU shader chain —
  **PROVEN EQUIVALENT** (unaffected; re-run green).
- The Robolectric unit gate (`gradlew testDebugUnitTest`) + the APK builds: **SKIPPED — no
  Android SDK/NDK in the sandbox** (ANDROID_HOME unset, no local.properties, no SDK tree; java
  21 exists but gradle would download the AGP + SDK — per instructions not spent). The CI runs
  both on push.

---

## 4. THE SEAM SYNC (the W92-d twin-lag note — task item 5)

Checked: PoC main (`/home/z/repos/PoC` @ `b1981a3`) `src/sh1_water.c` render_frame carries the
W92-a **nGlassTvCap** reserves (PR #345, commit `e670b86`, merged `bf36e29`); the seam (post-#96)
lacked the term; **the wallpaper twin at origin/main ALSO lacks it** (main is W90c2 vintage —
the W92-a twin sync has not landed). Ported to the seam anyway, per the task (pure headroom,
pixel-neutral):

- `sh1_hw_render.c:1037-1058` — the V45 B2-F1 comment + the nGlassTvCap block, **the 4 code
  lines VERBATIM from PoC src/sh1_water.c:2370-2374** (conditional on family presence:
  `if (R->glass && R->glass->enabled) nGlassTvCap += GLASS_COUNT_MAP0_S01;` +
  `if (sc->sh1x.tvp.hasTv) nGlassTvCap += 24;`). GLASS_COUNT_MAP0_S01=300 exists in the twin's
  sh1_glass.c:126; sc->sh1x.tvp.hasTv exists (sh1_scene.c:531/:1626) — both visible in the
  unity TU before the seam's include point.
- `:1061-1065` — the malloc + nPostCap gain the term (`... + nAcidSmokeCap + nGlassTvCap +
  65 + 112`, the PoC #345 form verbatim).
- Comment annotations name the port (W92-n, PoC #345 / e670b86, "ahead of the wallpaper twin
  sync — pure headroom, NO rendered-pixel change on the shipped schema" per #345's probe
  arithmetic: every reachable family combo fits the old cap with margin — glass rooms 241,
  fire rooms 41).

PLUS the W92-d (b) drift alignment (W92-d: "RECOMMEND aligning on the next seam touch" — this
is that touch): `sh1_hw_render.c:2345-2346` — `fx_water_zone_collect`'s cap argument was the
seam's full `nPostCap` (the W78 `371a569` drift); now the twin's own narrow form
`nQuadMax + SNOW_COUNT_MAX + 65 + 112` (== wallpaper twin sh1_water.c:3748-3749 == PoC main
:3802-3803 — string-identical call). This restores SW/HW parity in the pressure band (the seam
previously admitted extra kind-6 zone entries the SW walk refuses); memory-safe both ways.

**NOT ported (deliberate, documented):** PoC #345's OTHER half — the mesh-quad OT write guard
(the drop+count guard on the one unguarded `post[nPost++] = pe` writer). The wallpaper TWIN
carries the same unguarded write (it is pre-W92-a), so porting the guard to the seam alone
would put the seam AHEAD of its own twin in a behavior-affecting way (drop vs push under
pressure). Deferred to the W92-a twin sync: **the twin AND the seam must both gain the guard +
the reserves together** — flag this in that sync's brief. (With the shipped one-string overlay
binding the guard is unreachable either way — #345's own "honest latent-hardening" finding.)

---

## 5. Commits (branch audit/w92n-android-graft, pushed; NOT merged into main)

1. `bde2d8c` — Merge audit-v45/hw-w89-seam (PR #96), --no-ff, message citing W92-d's
   verification + the ordering rationale (the seam must be W89-form before the graft compiles).
2. `92cb1ed` — the graft restore (sh1_main.c +781, sh1_billboard.c +82) + the seam sync
   (sh1_hw_render.c nGlassTvCap + the zone-collect alignment) + the regenerated
   bench/and_blit_extracted.h (the extractor's provenance lines now record the restored graft's
   d37-identical positions). Message cites d37cb7e as the verbatim source + the nm/host-compile
   proofs.
3. `<this commit>` — bench/w92n/README.md (this report's committed copy).

## 6. For the primary (review + next steps)

- The branch is merge-ready: #96 merged clean + the graft byte-verbatim + the seam sync; all
  host gates green (anim 25/25, blit 816M checks 0 fail, crop-pan PROOF COMPLETE, host build
  0 warnings, TU 0 errors 0 warnings under the full Android CMake flag set, nm 17/17 + g_hwBatch
  + the seam API).
- When the W92-a twin sync lands: the TWIN must gain #345's nGlassTvCap reserves AND the
  mesh-quad write guard (the seam already has the reserves; it needs the guard then), plus the
  #341/#347-style content as those sync — and re-check the seam's alloc/collect blocks per the
  W89-SEC "hand-copied walk keeps regenerating" hazard (W92-d's standing warning).
- The CI gap that let this happen stands: the anim-gate + unit gate are host-only; the APK build
  (which compiles libsh1.so) never ran on the W90 pushes. Consider making the CI compile the
  Android TU (the host cc + stubs recipe above is a 5-second source-level proxy — the exact
  recipe W92-d used and this repair re-verified).

## 7. Anything that did not transfer cleanly

Nothing in the graft itself — all 7 blocks byte-verbatim, all anchors byte-identical. The four
adaptations (§2c) are insert-point/comment adjustments only, zero code reimplementation. The
one judgement call beyond the task's letter: the S32 machinery restore extends past the named
`sh_env_transition_start` definition to its blend arm + helpers (§2b) — restoring the definition
alone would compile but leave the feature silently instant (the dead-store hazard is documented
above; the machinery is wallpaper-only graft by provenance, so no engine-parity risk).
