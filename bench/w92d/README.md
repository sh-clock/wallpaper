# W92-d (run 2 — RESUME) — PR verify: PoC #347 (re-confirm) + wallpaper #96 (COMPLETE)

Agent: PRVD_Agent_w92d_PrsRipperWallpaper. Run 1 completed #347 (VERIFIED-APPROVE) and died at the
start of #96. This run spot-checked #347's key facts and completed the wallpaper #96 verification.
Branch: wallpaper `audit/w92d-verify-hw` (verification merge committed + pushed). Evidence dir:
`/home/z/my-project/audit/w92d_regen/` (run 1's exports + this run's sweeps/stubs).

---

## PART 1 — PoC PR #347 (audit-v45/ferris-cabin-parity): VERIFIED-APPROVE re-confirmed

### Spot-check of the decomp ground truth (all cites re-read directly)
- `src/maps/map6_s04/map6_s04_2.c:3838` — `WorldObjects_Add(&g_WorldObject7[(D_800EBB34 + i) & 1], &sp30, &sp40);`
  — ONE cabin per arm, parity-selected by `(D_800EBB34+i)&1`. CONFIRMED.
- `map6_s04_2.c:3439-3440` — `WorldObject_ModelNameSet(&g_WorldObject7[0], "FWBOX1_B"); ... (&g_WorldObject7[1], "FWBOX2_B");`
  — FWBOX1_B = slot 0, FWBOX2_B = slot 1. CONFIRMED.
- `map6_s04_2.c:3821-3824` — `for (j = 0; j < 3; j++) { WorldObjects_Add(&g_WorldObject6[j], &sp18, &sp28); }`
  — the backing rides 3 per arm (g_WorldObject6[0..2] = FW1_BACK/FW2_BACK/FW3WIR_H, :3436-3438). CONFIRMED.
- `include/maps/map6/map6_s04.h:202` — `extern u8 D_800EBB34; // Counter.` — BSS u8 starts 0, so at t=0
  arms 0,2,4 → FWBOX1_B (3 cabins) and arms 1,3 → FWBOX2_B (2) = the 3+2 form. CONFIRMED.

### Re-rip deltas re-run on run 1's artifacts (glb_pre/glb_post APU00FF.glb)
- nodes/meshes: pre **223 nodes / 122 meshes** → post **213 / 117** (recomputed from the GLB JSON
  chunks — exact match with run 1; 10 nodes + 5 meshes = the 5 removed cabin instances).
- FWBOX groups (census re-run): pre FWBOX1_B **5** animInst groups + FWBOX2_B **5** (each group +
  its _m0 mesh child); post FWBOX1_B **3** (arms 0,2,4) + FWBOX2_B **2** (arms 1,3). Post-pose
  coincidence spot-verified: pre FWBOX1_B#1 [8.7, 4.931, 34.921] == post FWBOX2_B#0 — the parity
  re-assignment, exactly the decomp's `(counter+i)&1`.
- BIN chunk: my accounting pre **1,611,292 B** → post **1,571,280 B**; run 1 reported 1,611,284 →
  1,571,272 (an 8-byte padding-convention difference in the accounting); the DELTA is
  **40,012 B both ways** — pure removal (every post blob present in pre BIN). Consistent.
- THRF9FD no-regression: `noreg_pre/THRF9FD.glb` == `noreg_post/THRF9FD.glb`,
  md5 `43a5467b2ffb43487fb1c69dca9ff88f` — BYTE-IDENTICAL. CONFIRMED.
- Corpus root `/home/z/my-project/sh1_assets/BG`: 1200 files, **493 .IPD**. CONFIRMED.

### Merge into current main (re-confirmed after the 3 unrelated merges)
PoC main is now `bf36e29`. `git merge-tree --write-tree main audit-v45/ferris-cabin-parity`
→ **exit 0, zero conflicts**, merged tree `63f66adcaf16388e1e67a17047629e58092b0ea0`.
The clean merge RE-CONFIRMED at bf36e29.

**#347 verdict: VERIFIED-APPROVE stands** (run 1's full verification + this re-confirmation; merges
cleanly into the current PoC main).

---

## PART 2 — wallpaper PR #96 (audit-v45/hw-w89-seam): the HW-seam W89 port — VERIFIED, with a CRITICAL out-of-scope repo finding

### The PR
1 commit `107c7be` "W89 item 1 (seam port): water-FX into the PostEnt OT walk — fix the
SH1_HW_RENDER build break". Base `d37cb7e` (v1.50.1, post-W89-twin-sync). Touches ONLY
`app/src/main/cpp/sh1_hw_render.c` (+155/-49) — no JS/Java/asset/gradle changes (verified:
`git diff --name-only d37cb7e audit-v45/hw-w89-seam` = 1 file).

### The engine change the seam had missed (identified)
PoC W89 "RENDEROT" (audit/w89-otwalk, merged in the W89 wave; twin-synced to the wallpaper at
`31b5d7f` "W89 (twin)"): the OT-walk retirement —
- `sh1x_water_fx_draw` (the v32 post-walk tail paint) DELETED; the water FX now ride the walk as
  PostEnt kinds 8/9, collected by `sh1x_water_fx_collect` (after the snow collect, before fire);
- every per-pixel fb->z DRAW gate retired (`fx_blit_gouraud_tri` lost its depthM arg + the
  FxPrim.depthM member — the 13-arg form);
- new engine pools `g_fxWater[40]` / `g_fxSheet[72]` (both engines `sh1_water.c:534/:543` — 40+72
  = the seam's +112 PostEnt reserve, exactly).
Numbering note: the commit says "W89 item 1", the ported comments say "item 3 of the W88 §9 list" —
the W88 §9 renderer-gaps spec was lost in the W89 reap, so the item number is not reconcilable from
the surviving records; the engine change itself is unambiguous.

### Compile reproduction (host cc — no NDK; source-level, the full CMake flag set)
`cc -fsyntax-only -std=gnu99 -D__ANDROID__ -DSH1_HW_RENDER=1` on the unity TU `fog_poc.c`
(EGL/GLES3 host stubs in `w92d_regen/hwstub{,_jni}`), at three states:
1. **PR base d37cb7e**: **EXIT=1 — exactly 3 errors** (the SH1_HW_RENDER / libsh1.so build break):
   - `sh1_hw_render.c:2461: error: 'FxPrim' has no member named 'depthM'`
   - `sh1_hw_render.c:2458: error: too many arguments to function 'fx_blit_gouraud_tri'`
     (declared `sh1_lens_flare.c:342`)
   - `sh1_hw_render.c:2598: error: implicit declaration of function 'sh1x_water_fx_draw'; did you
     mean 'sh1x_water_fx_collect'?`
2. **PR tip 107c7be**: **EXIT=0 — CLEAN**, and 0 warnings even at `-Wall -Wextra -Wno-unused-parameter`.
3. **current main 62ac80d** (see the repo finding below): EXIT=0 for the TU — but ONLY because the
   seam is no longer included in any TU at main (the include gate was deleted by the W90 sync).

### Merge into current main (worktree /home/z/repos/wt_wp/hw, branch audit/w92d-verify-hw)
`git merge --no-commit audit-v45/hw-w89-seam` → **AUTOMATIC, zero conflicts**; the merged
`sh1_hw_render.c` is byte-identical to the PR tip. The merge is committed on the verification
branch (with the re-run: the PR's seam itself compiles clean against its own engine twin).

### Verbatim-equivalence of the port (vs PoC main bf36e29 AND the wallpaper's own engine twin)
- `sh1x_water_fx_collect` call + its 16-line comment: seam `sh1_hw_render.c:1416-1432` (call :1432)
  ≡ PoC `src/sh1_water.c:2735-2752` (call :2752) ≡ twin `sh1_water.c:2703-2720` (call :2720) —
  call text string-IDENTICAL, comment verbatim.
- 13-arg `fx_blit_gouraud_tri`: seam :2533-2541 ≡ PoC :3856-3863 ≡ twin :3802-3809 — identical.
- Replay kind-8 arm: seam :2544-2556 ≡ PoC walk arm :3867-3877 — verbatim modulo (a)
  `post[bi].tri0` → `s->tri0` (the batch-owned HwSprite index — the seam's documented
  deferred-replay substitution) and (b) the `continue;` dropped (else-if chain, not the walk loop).
  The blit bodies (`fx_water_static_tile` + `fx_blit_water_quad` + all args) are character-identical.
- Replay kind-9 arm: seam :2555-2563 ≡ PoC :3879-3889 — same substitution class, body identical.
- Family ORDER in hw_build_batch ≡ the twin walk: TV → flakes → water-FX → fire → glass → acid →
  [mesh quads] → fx_lens_exec + fx_water_zone_collect → qsort(postent_cmp) → the walk arms.
- PostEnt reserve `+65 +112` ≡ the twin's alloc (`nQuadMax + SNOW_COUNT_MAX + FIRE_COUNT_MAX +
  nAcidSmokeCap + 65 + 112`, twin sh1_water.c:2348-2349) = g_fxWater[40]+g_fxSheet[72] exactly.
- The W89 "no per-pixel z-gates" claim verified: the twin's walk sprite arms (sh1_water.c:3770-3900)
  and the PR's replay contain ZERO `fb->z` / `depthM` reads.

### Divergence sweep (the structural-guard question — 24 engine-call families, seam vs its own twin)
- **String-exact IDENTICAL** (no drift): sh1x_water_fx_collect, fx_lens_exec, sh1x_anims_draw_apply,
  sh_acidsmoke_emit (5/5 sites), sh_acidsmoke_project (3/3), sh_particle_pos_q8_snap (14/14),
  sh_light_query_pos (2/2), sh_env_snow_base (2/2), sh_env_rain_base (2/2), fx_water_glint_blit,
  fx_blit_gouraud_tri, fx_water_static_tile, fx_blit_water_quad, fx_blit_wsheet_q4.
- **Documented substitution class** (the seam architecture, NOT drift): sh_tvpaint_collect
  (g_hwTvq/g_hwNTvq batch-owned copies), snow_blit_flake / rain_blit_streak / rain_blit_splash /
  fire_blit_quad / sh_tvpaint_draw_quad (`&s->fd/&s->rfd/&s->fdraw/&g_hwTvq[s->tri0]` — the replay
  reads its own record copies).
- **ONE real form drift found — PRE-EXISTING (W78, commit 371a569), NOT introduced by #96**:
  `fx_water_zone_collect`'s cap argument — the seam passes `nPostCap` (the FULL alloc formula) while
  BOTH the twin (sh1_water.c:3748-3749) and PoC main (src/sh1_water.c:3802-3803) pass the narrower
  `nQuadMax + SNOW_COUNT_MAX + 65 + 112`. Memory-safe both ways (post[] is nPostCap-sized), but in
  the pressure band (narrow, full] the seam admits extra kind-6 ring/glint entries the SW walk would
  refuse — a latent, bounded behavioral divergence (needs fire/acid + water-zone co-occurrence
  under post pressure). RECOMMEND aligning on the next seam touch.
- **Twin-sync lag note** (not a seam defect): PoC main has since gained the W92-a glass/TV nPostCap
  reserves (`nGlassTvCap` in the walk alloc, PoC sh1_water.c:2377-2381); the wallpaper twin (and
  hence the seam) still carries the pre-W92-a alloc. When the W92-a twin sync lands, the seam's
  alloc must gain the term too — the "hand-copied walk keeps regenerating" hazard the W89-SEC
  handoff warned about (the seam's alloc/collect blocks must be re-checked at EVERY twin sync).

### CRITICAL REPO-LEVEL FINDING (out of #96's scope — but it blocks the very build #96 fixes)
Current wallpaper main **cannot build libsh1.so for reasons PR #96 does not touch**. The W90 twin
sync (`557f915`, +`6fb7d03` W90c2) wholesale-replaced the engine TUs — including `sh1_main.c` — with
the PoC twins, deleting the wallpaper's Android graft (run 1's W89 sync 31b5d7f explicitly kept it:
"sh1_main.c 3-way ... grafts intact"; the W90 sync's own commit message claims only "host engine
build + anim suite 25/25" — both CI gates are HOST-ONLY and never compile the Android path):
1. `run_window_android` (the Android live loop), the 17 `sh1_android_*` bridge functions, and the
   `#ifdef SH1_HW_RENDER` dispatch + the tail `#include "sh1_hw_render.c"` gate are GONE from
   sh1_main.c (0 matches in the whole cpp dir; at d37cb7e: 5 + the gate).
2. The seam is ORPHANED at main: no TU includes sh1_hw_render.c; CMakeLists does not list it as a
   source; `sh1_hw_types.h:58 extern HwBatch g_hwBatch` now has NO definition → the Vulkan TU
   (sh1_hw_vk.cpp) cannot link.
3. `sh_env_transition_start`'s definition (was sh1_billboard.c:626, removed by 557f915) is gone
   while its `__ANDROID__`-gated caller survives (sh1_hud.c:161) → implicit-declaration ERROR under
   `__ANDROID__` (REPRODUCED: EXIT=1 on the main engine TU).
4. Link proof: at main the engine TU defines 0 of the 17 sh1_android_* symbols the JNI TU
   references (nm: all U); at the PR base d37cb7e it defines all 17 (T) + run_window_android.
   The CI bump job is gated only on anim-gate + unit-tests (host-only), so main kept version-bumping
   (1.51.0, 1.52.0) with the Android build broken.
→ **Merging #96 alone does NOT restore libsh1.so.** The graft must be separately restored
(best verbatim from d37cb7e's sh1_main.c Android block + gate, and the sh1_billboard.c
sh_env_transition_start definition). #96 remains correct and NECESSARY — the seam must be W89-form
before any graft restore can compile.

### #96 verdict
**VERIFIED-APPROVE (content)**: the port is verbatim-correct against both PoC main and its own
engine twin, fixes exactly the reproduced 3-error SH1_HW_RENDER build break (ERROR→CLEAN under the
full CMake flag set, 0 warnings at -Wall -Wextra), touches nothing else, merges cleanly into
current main. **Flagged for the primary**: (a) the W90-sync Android-graft loss above — a separate,
now-documented repair is REQUIRED for libsh1.so on main; (b) the pre-existing fx_water_zone_collect
cap drift (align when next touching the seam); (c) the +nGlassTvCap term will be needed at the next
twin sync.

---

## Files/evidence
- This report: /home/z/my-project/audit/w92d.md (+ committed copy at bench/w92d/README.md on
  audit/w92d-verify-hw).
- Verification merge on wallpaper branch `audit/w92d-verify-hw` (main 62ac80d + 107c7be, clean).
- Run 1's + this run's artifacts: /home/z/my-project/audit/w92d_regen/ (glb_pre/glb_post,
  noreg_pre/noreg_post, head_ab, hwstub/ + hwstub_jni/ (EGL/GLES3 + android host stubs — the
  native_window.h/log.h stubs extended this run), sweep_calls.py, glb_census.py, probe_ferris.py).
- Run 1 note (predecessor): PoC worktree /home/z/repos/wt/prvd (audit/w92d-prs-ripper) still holds
  the sparse-checkout deletions in its WORKING TREE (uncommitted; glbs_* symlinks) — untouched,
  read-only as instructed.
