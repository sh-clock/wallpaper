/* ============================================================================
 * sh1_android_glue.c — THE ANDROID GRAFT RE-HOME (W173, wallpaper-owned)
 *
 * The W143 stand-down made sh1_main.c PoC-verbatim, deleting the
 * 851-line #ifdef __ANDROID__ backend graft (the v33.8-WP v10_7 graft)
 * that this twin had carried inside it since W66. Later twin carries
 * (the W148-W152 wave) likewise verbatim-ized sh1_audio.c, sh1_bgm.c,
 * sh1_hud.c, sh1_env.c and sh1_billboard.c, taking their twin-only EOF
 * seams with them. The result: libsh1.so could not link (30 undefined
 * symbols — g_hwBatch + the 17 sh1_android_* bridges + the
 * sh1_audio_cutscene_xa_* pair + the 10 sh1_bgm_* getters; the CI log's
 * 20-name list was lld's --error-limit truncation), android-ci went red
 * on main, and no APK could build.
 *
 * This file re-homes the severed graft as a WALLPAPER-OWNED component —
 * the recipe pinned by the W167 record (bench/w92n/README.md): the
 * wallpaper's Android surface lives HERE, included by fog_poc.c after
 * the PoC-verbatim sh1_main.c, so every shared sh1_* TU stays
 * byte-PoC (the twin-parity law) apart from the minimal documented
 * seams (run_realtime's Android dispatch arm in sh1_main.c; the ShEnv
 * S32 transition fields + the sh_env_set_pair clear in sh1_env.c).
 *
 * PROVENANCE — every block below is VERBATIM from the final graft
 * vintage (the pre-W143 commit c5ab2c0f, the parent of the 555472e
 * deletion; the pre-squash history is retained server-side):
 *   - the backend block (includes, the g_and_* statics, the 17
 *     sh1_android_* bridges, and_blit, the SH1_HW_RENDER fwd decls,
 *     run_window_android)  <- sh1_main.c:2632-3392
 *   - live_apply_env_transition                    <- sh1_hud.c:219-238
 *   - sh_env_transition_start (the S32 arm author) <- sh1_billboard.c:600-621
 *   - the XA voiceline getters (W111/W123)         <- sh1_audio.c:5071-5107
 *   - the BGM Java-bridge getters (W99-G/W109)     <- sh1_bgm.c:903-997
 * The ONLY new code is sh1_android_set_hw at the end — the re-route of
 * the graft-era `--hw gles|vk` argv arm (which lived inside main()'s
 * parser and cannot be re-homed): the JNI layer now applies the backend
 * choice through this bridge before main() starts, the same
 * pending-slot delivery every other setting uses. sh1_hw_set_backend
 * is a plain selector consumed at first render, so the timing is
 * equivalent to the argv parse.
 *
 * The gradual-blend half of the transition (sh_env_tick's S32 progress
 * arm + sh_env_reset's primType clear) stays in sh1_billboard.c — it
 * must run inside the engine's own tick; that hunk rides its own PR.
 *
 * This whole file compiles ONLY under __ANDROID__ (fog_poc.c's seam
 * gate); desktop and lively builds never see it.
 * ============================================================================ */

#ifdef __ANDROID__

#include <android/native_window.h>
#include <android/log.h>
#include <pthread.h>
#include <fcntl.h>      /* v7: posix_fadvise pre-warm seam              */
#include <unistd.h>     /* v7: read/close for the pre-warm fallback     */

#define ALOGI(...) __android_log_print(ANDROID_LOG_INFO,  "sh1poc", __VA_ARGS__)
#define ALOGE(...) __android_log_print(ANDROID_LOG_ERROR, "sh1poc", __VA_ARGS__)
/* route the engine's stdout chatter (main(), live_save_final, ...) to logcat */
#define printf(...) ALOGI(__VA_ARGS__)

static ANativeWindow *g_and_win = NULL;
static pthread_mutex_t g_and_lock = PTHREAD_MUTEX_INITIALIZER;
static volatile int g_and_visible = 1;
static volatile int g_and_key = -1;    /* single-slot queued UI key */
/* v48 WAN-3: the dedicated QUIT request. stop() (sh1_jni.c) used to
 * post K_QUIT through the single key slot above — a key() call landing
 * between the post and the loop's poll OVERWROTE the pending quit, the
 * engine never exited and stop()'s pthread_join blocked forever (every
 * later lifecycle call queued behind the app's single-threaded
 * executor). A user key cannot clobber a separate flag; the loop ORs
 * it into its poll (quit wins over any pending user key). Set by
 * sh1_android_request_quit(1); the boot reset in run_window_android
 * deliberately does NOT clear it — a stop() racing engine boot must
 * survive until the loop's first poll — and stop() withdraws it (0)
 * after the join so an unconsumed request can't poison the next boot. */
static volatile int g_and_quit = 0;

/* v6 battery/power-save freeze seam (Android integration only — the same
 * class of gate as g_and_visible above; NO engine math is touched).
 * Semantics (the Phase E requirement, verbatim intent):
 *   freeze ON  -> the realtime loop renders the CURRENT frame exactly
 *                 ONCE (live_advance(A, 0) = zero-dt pose, i.e. no engine
 *                 state progression), presents it, and then idles at
 *                 0 FPS — no ticks, no renders, no buffer submits. The
 *                 Surface keeps the last posted buffer (that IS the
 *                 frozen software-rasterized output — never a static
 *                 image replacement).
 *   freeze OFF -> normal 30 Hz lockstep resumes; `prev` is re-read so
 *                 the first live tick gets a sane dt (same pattern the
 *                 invisible->visible transition already uses).
 * g_and_freeze_dirty forces the one re-render: set when freeze turns on
 * and when the published window changes (bind re-publish after a
 * surface swap), so a frozen wallpaper still paints its single frame
 * onto any newly attached Surface. Pending env/weather requests remain
 * queued in the g_and_* slots and are applied by the loop on unfreeze
 * (the request consumption stays BEFORE this gate).                     */
static volatile int g_and_freeze = 0;
static volatile int g_and_freeze_dirty = 0;

void sh1_android_set_window(ANativeWindow *win) {
    pthread_mutex_lock(&g_and_lock);
    /* v6: a different Surface is being published — if the engine is
     * frozen (battery/power save), the single frozen frame must be
     * re-rendered once onto the new buffer set; the realtime loop's
     * dirty flag handles that. */
    if (win != g_and_win) g_and_freeze_dirty = 1;
    g_and_win = win;
    pthread_mutex_unlock(&g_and_lock);
}

void sh1_android_set_visible(int vis) { g_and_visible = vis ? 1 : 0; }

void sh1_android_post_key(int k) { g_and_key = k; }

/* v48 WAN-3: the stop() quit request — see g_and_quit above */
void sh1_android_request_quit(int on) { g_and_quit = on ? 1 : 0; }

/* v10.1 TASK 4: the user's crop-window offsets (normalized -1..1, 0 =
 * center) consumed by and_blit at EVERY presented frame — presentation-
 * layer only (the same seam class as g_and_visible/g_and_env), so a live
 * change applies on the very next frame with NO engine restart and zero
 * engine-math impact. */
static volatile float g_and_crop_x = 0.0f;
static volatile float g_and_crop_y = 0.0f;

void sh1_android_set_crop(float x, float y) {
    if (!(x >= -1.0f)) x = -1.0f;   /* also catches NaN */
    if (!(x <= 1.0f)) x = 1.0f;
    if (!(y >= -1.0f)) y = -1.0f;
    if (!(y <= 1.0f)) y = 1.0f;
    g_and_crop_x = x;
    g_and_crop_y = y;
}

/* v5 settings bridge (Doodle settings UI -> engine). Pending values are
 * consumed by the realtime loop below; they route ONLY through the
 * engine's own mode-application paths (live_apply_preset /
 * sh_particle_weather_target_set), never around them. */
static volatile int g_and_env = -1;      /* pending env preset 0..SH_PRESET_COUNT-1 */
static volatile int g_and_weather = -1;  /* pending weather target 0..8            */

void sh1_android_set_env(int idx) {
    g_and_env = (idx >= 0 && idx < SH_PRESET_COUNT) ? idx : -1;
}

void sh1_android_set_weather(int w) {
    g_and_weather = (w >= 0 && w <= 8) ? w : -1;
}

/* v9 F20 settings bridge: the GRADUAL env transition (Auto Mode
 * day/night boundaries). Consumed by the realtime loop through
 * live_apply_env_transition — the engine's own Gfx_MapEnvUpdate(S32)
 * progress-blend path; the blend machinery is verbatim. A queued
 * transition supersedes an instant preset request (consumed after it). */
static volatile int g_and_env_trans = -1;

void sh1_android_set_env_trans(int idx) {
    g_and_env_trans = (idx >= 0 && idx < SH_PRESET_COUNT) ? idx : -1;
}

/* v9.7 Camtrack EDITOR preview bridge (integration layer ONLY — the same
 * pending-slot pattern as the env/weather seams above; NO engine math is
 * touched). The native in-app editor drives the LIVE preview through
 * three requests, each consumed by the realtime loop at the exact points
 * where the engine's OWN keys (K_LEFT/K_RIGHT scrub, K_SPACE pause,
 * K_PLUS/K_MINUS rate) write the same state:
 *   - seek(t): set the camtrack PHASE absolutely, wrapped at the cycle
 *     duration, then re-derive the pose EXACTLY the way the v13 editor's
 *     scrub does ("updateTrackCam(tr, 0)" — the exact-pose-on-seek rule):
 *     playback_step(dt = 0) -> cam_update_track's paused/scrubbed branch
 *     tf->q = target, the engine's own snap rule. sessionT stays monotonic
 *     (only --duration termination reads it; wallpapers never terminate).
 *   - setPaused(0/1): A->play.paused — the K_SPACE field.
 *   - setRate(r): A->play.speed — the K_PLUS/K_MINUS field, clamped to
 *     the engine's own key range [0.125, 8].                                        */
static volatile double g_and_seek = 0.0;
static volatile int g_and_seek_valid = 0;
static volatile int g_and_paused = -1;   /* -1 = no request */
static volatile double g_and_rate = -1.0;

void sh1_android_seek(double t) {
    g_and_seek = t;
    g_and_seek_valid = 1;    /* published last: the engine reads the pair */
}

void sh1_android_set_paused(int on) {
    g_and_paused = on ? 1 : 0;
}

void sh1_android_set_rate(double rate) {
    g_and_rate = (rate >= 0.125 && rate <= 8.0) ? rate : -1.0;
}

/* v9 F23 + v9.1 Fix 3 device-tilt camera seam (integration layer ONLY):
 * the Java sensor pipeline (input low-pass on the raw angles + deadband +
 * hysteresis, user adjustable) writes the RENDER-POSE camera offset TARGET
 * in degrees (yaw = device roll deviation, pitch = device pitch deviation;
 * normalized to at most the user's max shift, 1..20 deg). v9.1: the
 * realtime loop no longer applies this value directly — it FRAME-
 * INTERPOLATES (lerp, tau 0.15 s, see the and_tilt_* locals) toward the
 * target every rendered frame, so sensor-rate steps become a smooth 30 fps
 * camera glide. The offset stays a POST-multiplied camera-space rotation
 * on the rendered pose ONLY — the engine's turn-filter state, the snow
 * sync, the env light pose and every deterministic path all keep the
 * authentic camtrack camera. Zero = neutral.                          */
static volatile double g_and_tilt_yaw = 0.0;
static volatile double g_and_tilt_pitch = 0.0;

void sh1_android_set_tilt(double yawDeg, double pitchDeg) {
    g_and_tilt_yaw = yawDeg;
    g_and_tilt_pitch = pitchDeg;
}

/* v7 freeze control (see the seam declaration + loop gate above):
 * marking the frame dirty on EVERY freeze(1) call — not only on the
 * OFF->ON transition — is the Phase G fix G-2: a restart while frozen
 * (scene switch at critical battery, the exact battery-saver scenario)
 * boots a fresh engine whose single frozen frame would otherwise never
 * render (set_window only re-marks dirty when the published window
 * actually CHANGES; a restart on the same Surface does not). When the
 * engine is already frozen and idle, the extra dirty just re-renders
 * the identical dt=0 frame — harmless by construction. */
void sh1_android_set_freeze(int on) {
    if (on) g_and_freeze_dirty = 1;
    g_and_freeze = on ? 1 : 0;
}

/* ------------------------------------------------------------------ */
/* v7 Android read-only diagnostics / pacing seams (integration only)  */
/*                                                                    */
/* The Phase H features need three READ-ONLY bridges into the         */
/* realtime loop — none of them touch engine math, tick logic or the  */
/* rasterizer:                                                        */
/*   1. stats  — presented FPS, last frame render+present duration    */
/*              in ms, freeze-state mirror and the current raster     */
/*              size (Feature 8 diagnostics).                         */
/*   2. frame  — a copy of the engine's own presented ARGB frame      */
/*              (Feature 9 thumbnails: --shot is unreachable on the   */
/*              Android launch path — main() routes wantWindow to     */
/*              run_window_android and never enters the shot loop —   */
/*              so the "equivalent single-frame pipeline" is the      */
/*              realtime frame itself, snapshotted after the blit;    */
/*              also Feature 6's all-black corrupt-BYOA watchdog).    */
/*   3. pace   — a runtime PRESENTATION cap (Features 1/12/18): the   */
/*              loop's live_pace target becomes min(cap, maxFps)      */
/*              where maxFps is the boot --fps value. The 30 Hz       */
/*              whole-tick lockstep is untouched: fewer presents per  */
/*              second only means output frames duplicate tick state, */
/*              which is already engine behavior at other rates.      */
/* All state lives here in the seam; the engine structs are only      */
/* READ (LiveApp* cached at loop entry for the frame copy).           */
/* ------------------------------------------------------------------ */
static pthread_mutex_t g_stat_lock = PTHREAD_MUTEX_INITIALIZER;
static double g_stat_fps = 0.0;        /* presented frames in the last window */
static double g_stat_frame_ms = 0.0;   /* EMA of render+present duration      */
static int    g_stat_frozen = 0;       /* freeze gate mirror (diagnostics)    */
static int    g_stat_w = 0, g_stat_h = 0;  /* current raster size             */
static uint32_t *g_stat_frame = NULL;  /* w*h snapshot of the last presented  */
                                         /* ARGB frame (0xAARRGGBB); the     */
                                         /* realtime loop refreshes it under */
                                         /* g_stat_lock after every blit     */

void sh1_android_get_stats(double *out) {
    /* out[5]: fps, frame_ms, frozen, fb_w, fb_h (caller-provided array) */
    if (!out) return;
    pthread_mutex_lock(&g_stat_lock);
    out[0] = g_stat_fps;
    out[1] = g_stat_frame_ms;
    out[2] = (double)g_stat_frozen;
    out[3] = (double)g_stat_w;
    out[4] = (double)g_stat_h;
    pthread_mutex_unlock(&g_stat_lock);
}

int sh1_android_grab_frame(uint32_t *dst, int max_px) {
    /* copy the last PRESENTED frame (ARGB, w*h pixels); returns the pixel
     * count or 0 when the engine has not presented anything yet. Read-only:
     * the snapshot is refreshed by the loop under the same mutex. */
    pthread_mutex_lock(&g_stat_lock);
    int n = 0;
    if (g_stat_frame && g_stat_w > 0 && g_stat_h > 0) {
        n = g_stat_w * g_stat_h;
        if (n > max_px) n = max_px;
        memcpy(dst, g_stat_frame, (size_t)n * sizeof(uint32_t));
    }
    pthread_mutex_unlock(&g_stat_lock);
    return n;
}

/* runtime presentation cap: fps <= 0 clears the override (boot --fps
 * wins). The governor/half-rate logic lives in JAVA — this seam only
 * stores the number the loop paces against. */
static volatile double g_and_fps_cap = -1.0;

void sh1_android_set_fps_cap(double fps) {
    g_and_fps_cap = (fps > 0.0 && fps <= 240.0) ? fps : -1.0;
}

/* v7 scene pre-warm (Feature 4): IO-only read-ahead of the NEXT random
 * scene's GLB while the wallpaper is invisible. posix_fadvise(WILLNEED)
 * asks the kernel to populate the page cache; if it is unavailable or
 * fails, the fallback sequentially reads (and discards) the file — the
 * same effect, still pure IO. Zero engine state is touched. */
void sh1_android_prefetch(const char *path) {
    if (!path || !path[0]) return;
    int fd = open(path, O_RDONLY);
    if (fd < 0) return;
#ifdef POSIX_FADV_WILLNEED
    if (posix_fadvise(fd, 0, 0, POSIX_FADV_WILLNEED) == 0) {
        close(fd);
        return;
    }
#endif
    /* fallback: sequential read into a scratch buffer (page-cache warm) */
    static char buf[64 * 1024];
    while ((ssize_t)read(fd, buf, sizeof(buf)) > 0) { /* discard */ }
    close(fd);
}

static void and_blit(LiveApp *A, ANativeWindow_Buffer *buf) {
    /* v10.1 TASK 3 — STRICT CENTER-CROP (Aspect Fill), both orientations.
     *
     * The framebuffer (fw x fh — 320x224 or the user's --res choice) is
     * scaled by ONE uniform factor s = max(ww/fw, wh/fh): the image
     * meets or exceeds the surface in BOTH dimensions and the excess is
     * cropped symmetrically. ZERO non-uniform scaling — the DDAs step
     * the SOURCE coordinate by the SAME 16.16 reciprocal 1/s per
     * destination pixel, so the scaling is isotropic BY CONSTRUCTION.
     * This replaces the v9-era split whose independently truncated
     * xs/ys steps carried a measurable anisotropy (1080x2400 vs
     * 320x224: xs != ys -> a ~0.36% horizontal squeeze — a true
     * stretch) and whose landscape branch letterboxed (aspect-fit)
     * instead of cropping.
     *
     * v10.1 TASK 4 — the crop window is user-shiftable: g_and_crop_x/y
     * (normalized -1..1, 0 = symmetric center) slide the window along
     * the CROPPED axis; the axis that fills exactly has zero available
     * room, so its offset is physically inert (portrait phone: only X
     * pans; landscape screen: only Y pans). The window origin keeps
     * 16.16 sub-texel precision — the visible window itself is
     * fractional (e.g. 100.8 of 320 columns on 1080x2400), so no
     * rounding is forced into the uniform scale.
     */
    const int fw = A->fb.w, fh = A->fb.h;
    const int ww = buf->width, wh = buf->height;
    if (fw <= 0 || fh <= 0 || ww <= 0 || wh <= 0) {
        return;
    }

    /* the uniform 16.16 DDA step (SOURCE pixels per DESTINATION pixel
     * = the reciprocal 1/s of the cover scale) from the LIMITING axis:
     * width-limited  (ww*fh >= wh*fw, s = ww/fw): step = fw/ww — the
     *   width fills exactly (window_w = ww * fw/ww = fw), the height is
     *   cropped (landscape-ish windows)
     * height-limited (otherwise,          s = wh/fh): step = fh/wh — the
     *   height fills exactly (window_h = wh * fh/wh = fh), the width is
     *   cropped (portrait phones)
     * NOTE: the step is the RECIPROCAL of s — the DDA advances a SOURCE
     * coordinate once per DESTINATION pixel (the v10.1 desktop proof
     * bench/blit_crop_test.c catches any inversion here).               */
    long long inc16;
    long long availX16, availY16;
    if ((long long)ww * fh >= (long long)wh * fw) {
        inc16 = ((long long)fw << 16) / ww;      /* 1/s = fw/ww */
        availX16 = 0;                            /* width fills exactly */
        availY16 = ((long long)fh << 16)
                 - ((long long)wh * fw << 16) / ww;   /* cropped rows */
    } else {
        inc16 = ((long long)fh << 16) / wh;      /* 1/s = fh/wh */
        availY16 = 0;                            /* height fills exactly */
        availX16 = ((long long)fw << 16)
                 - ((long long)ww * fh << 16) / wh;   /* cropped cols */
    }
    if (inc16 < 1) {
        inc16 = 1;
    }
    if (availX16 < 0) {
        availX16 = 0;    /* truncation guards (cannot trigger with sane dims) */
    }
    if (availY16 < 0) {
        availY16 = 0;
    }

    /* the crop-window origin: symmetric center + the user's offset.
     * clamped so the window always stays inside the framebuffer.      */
    const double ox = (double)g_and_crop_x;   /* -1..1 */
    const double oy = (double)g_and_crop_y;
    long long cx16 = 0, cy16 = 0;
    if (availX16 > 0) {
        double c = (double)(availX16 >> 1) * (1.0 + ox);
        if (c < 0.0) {
            c = 0.0;
        }
        if (c > (double)availX16) {
            c = (double)availX16;
        }
        cx16 = (long long)c;
    }
    if (availY16 > 0) {
        double c = (double)(availY16 >> 1) * (1.0 + oy);
        if (c < 0.0) {
            c = 0.0;
        }
        if (c > (double)availY16) {
            c = (double)availY16;
        }
        cy16 = (long long)c;
    }

    /* full-bleed presentation: every window pixel is written (cover in
     * both orientations) — no letterbox clears remain.                    */
    const uint32_t *src = A->argb;
    if (buf->format == WINDOW_FORMAT_RGB_565) {
        uint16_t *base = (uint16_t *)buf->bits;
        long long ypos = cy16;
        for (int y = 0; y < wh; y++) {
            int sy = (int)(ypos >> 16);
            if (sy >= fh) {
                sy = fh - 1;    /* DDA tail clamp (at most 1 texel) */
            }
            const uint32_t *srow = src + (size_t)sy * fw;
            uint16_t *drow = base + (size_t)y * (size_t)buf->stride;
            long long xpos = cx16;
            for (int x = 0; x < ww; x++) {
                int sx = (int)(xpos >> 16);
                if (sx >= fw) {
                    sx = fw - 1;
                }
                uint32_t p = srow[sx];
                int r = (int)(p >> 16) & 0xF8, g = (int)(p >> 8) & 0xFC,
                    b = (int)p & 0xF8;
                drow[x] = (uint16_t)((r << 8) | (g << 3) | (b >> 3));
                xpos += inc16;
            }
            ypos += inc16;
        }
    } else {
        /* WINDOW_FORMAT_RGBA_8888 **and** WINDOW_FORMAT_RGBX_8888 —
         * the system wallpaper surface is typically RGBX_8888 (format 2);
         * ignoring it was the black-screen bug. Same byte layout for both. */
        uint8_t *base = (uint8_t *)buf->bits;
        long long ypos = cy16;
        for (int y = 0; y < wh; y++) {
            int sy = (int)(ypos >> 16);
            if (sy >= fh) {
                sy = fh - 1;
            }
            const uint32_t *srow = src + (size_t)sy * fw;
            uint8_t *drow = base + (size_t)y * (size_t)buf->stride * 4u;
            long long xpos = cx16;
            for (int x = 0; x < ww; x++) {
                int sx = (int)(xpos >> 16);
                if (sx >= fw) {
                    sx = fw - 1;
                }
                uint32_t p = srow[sx];
                uint8_t *d = drow + (size_t)x * 4u;
                /* engine packs 0xAARRGGBB -> memory bytes B,G,R,A;      */
                /* RGBA_8888/RGBX_8888 want memory bytes R,G,B,A(X:=FF)  */
                d[0] = (uint8_t)(p >> 16);
                d[1] = (uint8_t)(p >> 8);
                d[2] = (uint8_t)p;
                d[3] = 0xFF;
                xpos += inc16;
            }
            ypos += inc16;
        }
    }
}

/* v9.9 hardware-backend seam (sh1_hw_render.c — included at this
 * file's END, inside #ifdef SH1_HW_RENDER): the renderer substitution
 * for run_window_android's render_frame call sites + the --hw argv
 * flag parsed in main(). The seam follows the established delivery-seam
 * pattern (Android-gated; the desktop --shot/--bench paths compile ZERO
 * delta — the golden-md5 proofs re-verify after this edit).          */
#ifdef SH1_HW_RENDER
void sh1_hw_set_backend(int backend);
void sh1_hw_render(LiveApp *A, const CamPose *cam);
void sh1_hw_shutdown(void);
#endif

/* ---- re-homed from sh1_billboard.c:601-620 (the pre-tree's own
 * #ifdef __ANDROID__ gate lines dropped: this sits inside the
 * backend block's gate) — MUST precede its caller below ---- */
/* W232: the v10_7 graft is RETIRED — the engine now owns the whole
 * transition law (the W219 #1238 wave): ShEnv carries the real
 * progressType/progressValPtr/progressStart/progressEnd/envFrom
 * state, sh1_env.c carries WorldEnv_TransitionStartFromPresets
 * VERBATIM (effects.c:335-362) + the func_8003F6F0 weight + the
 * func_8003F838 blend shoulders, and sh_env_update runs the progress
 * branch every tick. The UI's env switch now arms the ENGINE's own
 * machinery with the eclipse event's own var law — the model the
 * v10_7 graft always cited (map2_s00.c:1429): D_800F1A24 starts
 * Q12(40.0f) (case 0's arm + the (1-cos(0))*60+40 = 40 seed), the
 * case-1 driver `tmp = Q12(1.0f) - Math_Cos(stepData / 12);
 * D_800F1A24 = Q12_MULT_PRECISE(tmp, Q12(60.0f)) + Q12(40.0f)`
 * (:1438-1443), full Q12(100.0f) at the 3 s quarter turn (case 2's
 * completion write :1454). The old graft conflated the var driver
 * INTO the progress value with min 0 — it missed the event's own
 * 40..100 window the engine's normalization sees.
 * W74-a5: __ANDROID__-gated — the ONLY caller is
 * live_apply_env_transition (sh1_hud.c, the Auto-Mode boundary), so a
 * plain host-bench build (no __ANDROID__) otherwise warns 'sh_env_
 * transition_start defined but not used'. */
static int32_t g_lp_eclipseVar;   /* the event's D_800F1A24 analog       */
static int32_t g_lp_eclipseT = -1; /* the event's stepData; -1 = idle    */
static void sh_env_transition_start(ShEnv *env, int presetIdx0, int presetIdx1) {
    g_lp_eclipseVar = 163840;     /* Q12(40.0f) — the event's own start   */
    g_lp_eclipseT   = 0;
    /* the engine's own TransitionStart (the verbatim apply — the
     * from-snapshot + the target pair + the S32 arm); the var rides
     * the UI's own slot (the engine's carrier array is the corpus's,
     * varId -1 clears the pointer and we re-point at ours) */
    sh1_env_cutscene_transition_apply(env, presetIdx0, presetIdx1,
                                      -1, 0, 409600);
    env->progressValPtr = &g_lp_eclipseVar;
}

/* the UI switch's own per-frame var advance — the eclipse event's
 * case-1 body VERBATIM (map2_s00.c:1438-1443: stepData += g_DeltaTime,
 * tmp = Q12(1.0f) - Math_Cos(stepData/12), var = tmp*Q12(60)+Q12(40)),
 * plus case 2's completion clamp (D_800F1A24 = Q12(100.0f), :1454 —
 * the quarter turn t/12 = 1024 => t = 12288 Q12 = 3.0 s). Called from
 * the render loop's frame path BEFORE live_advance (the engine's own
 * order: the case body writes the var, WorldEnv_Update reads it the
 * same tick). */
static void lp_eclipse_advance(double dt) {
    if (g_lp_eclipseT < 0) return;  /* no transition in flight */
    g_lp_eclipseT += (int32_t)(dt * 4096.0 + 0.5);
    if (g_lp_eclipseT > 12288) {    /* past the quarter turn */
        g_lp_eclipseVar = 409600;   /* Q12(100.0f) — case 2's write */
        g_lp_eclipseT = -1;         /* the driver's own end — the
                                     * engine's weight>=Q12(1.0)
                                     * completion clears progressType
                                     * on its own (effects.c:449-452) */
        return;
    }
    int tmp = 4096 - sh_math_cos(g_lp_eclipseT / 12);
    g_lp_eclipseVar = (int32_t)(((int64_t)tmp * 245760) >> 12) + 163840;
}

/* ---- re-homed from sh1_hud.c:219-237 (same gate folding; the
 * pre-tree's live_pair_entry_of fwd decl is unnecessary —
 * sh1_hud.c's definition precedes the glue in the unity TU) ---- */
static void live_apply_env_transition(LiveApp *A, int idx, const char *why) {
    if (idx < 0 || idx >= SH_PRESET_COUNT) return;
    A->modeCursor = idx;
    A->pairCursor = live_pair_entry_of(idx, idx);
    sh_env_transition_start(&A->env, idx, idx);
    const ShEffectsInfo *p = &SH_MAP_EFFECTS_INFOS[idx];
    printf("[env] Gfx_MapEnvUpdate(%d,%d,PrimitiveType_S32) via %s — %s\n"
           "      gradual blend: %s -> %s over ~3 s (the eclipse event's\n"
           "      own var law, map2_s00.c:1438-1443, through the engine's\n"
           "      func_8003F6F0 weight + func_8003F838 shoulders)\n"
           "      target spot %d/4096  wLI %d/4096  tint %d/%d/%d  fog %s %d "
           "(%d,%d,%d)  maxB 0x%02X  enum-%d\n",
           idx, idx, why, SH_MODE_NAMES[idx],
           "current live env", SH_MODE_NAMES[idx],
           p->spotLightIntensity, p->worldLightIntensity,
           p->worldTintQ12[0], p->worldTintQ12[1], p->worldTintQ12[2],
           p->field_E ? (p->field_E == 3 ? "DYN" : "ON ") : "OFF",
           p->fogDistance, p->fogColor[0], p->fogColor[1], p->fogColor[2],
           p->flags[1], p->flags[2]);
}

static int run_window_android(LiveApp *A) {
    ALOGI("realtime: Android surface backend (engine raster %dx%d, %.1f fps cap)",
          A->fb.w, A->fb.h, A->maxFps);
    double prev = now_sec();
    /* v9 F26: the sub-15 fps fractional present gate accumulator */
    double and_skip_acc = 0.0;
    /* v9.1 Fix 3 (ACTION 2, frame interpolation): the lerp state of the
     * render-pose tilt. The Java seam publishes the TARGET offsets; the
     * loop glides the CURRENT offset toward them EVERY RENDERED FRAME with
     * the frame-rate-independent one-pole weight k = 1 - exp(-dt / 0.15 s),
     * so sensor-rate target steps (1-20 Hz) become a continuous 30 fps
     * camera pan — buttery, never snapping or jittering. Locals: a fresh
     * engine/restart always starts neutral (zero = authentic render).   */
    double and_tilt_y = 0.0, and_tilt_p = 0.0;

    /* v7: frame-snapshot cache for the READ-ONLY grab seam (F6 watchdog,
     * F9 thumbnails). Allocated once per loop run — the raster size only
     * changes across engine restarts (--res), which re-enter here. */
    pthread_mutex_lock(&g_stat_lock);
    free(g_stat_frame);
    g_stat_frame = (uint32_t *)malloc(
        (size_t)A->fb.w * (size_t)A->fb.h * sizeof(uint32_t));
    /* W213: w/h stay 0 until the FIRST PRESENT publishes them below —
     * the presented-frame contract both Java seams document (stats()
     * "all zeros when the engine has not presented a frame",
     * grabFrame() "Null when the engine has not presented anything
     * yet": the JNI grab gate keys on w <= 0, sh1_jni.c:704). The old
     * form set the raster size at loop ENTRY, so an engine booted
     * invisible (the unbounded !g_and_visible skip window, :725) served
     * grab_frame the UNINITIALIZED malloc — saveThumbnail cached a
     * garbage PNG and the F6 watchdog's "nothing presented at all" arm
     * (px == null, Sh1WallpaperService.java:2460) could never fire. The
     * present paths (the live blit :806 + the frozen one-shot :698)
     * re-publish w/h with the snapshot under this same lock. */
    g_stat_w = 0;  g_stat_h = 0;
    g_stat_fps = 0.0;  g_stat_frame_ms = 0.0;  g_stat_frozen = 0;
    pthread_mutex_unlock(&g_stat_lock);
    int    stat_frames = 0;
    double stat_window = prev;

    /* v48 WAN-3: the engine starts with a CLEAN key slot. The slot is
     * process-global and was never reset at boot, so a key posted to a
     * PREVIOUS engine that died before consuming it — e.g. stop()'s
     * legacy slot-posted K_QUIT landing while main() was still loading
     * and the load failing before the loop's first poll — survived into
     * THIS engine's first loop pass and killed it instantly (a black
     * wallpaper until the Java watchdog re-booted it). A user key
     * racing this reset is at worst one dropped toggle (the engine was
     * not polling yet). ONLY the user-key slot is reset here — g_and_quit
     * is deliberately NOT cleared (see its declaration: a stop() racing
     * this boot must survive until the poll below). */
    g_and_key = -1;

    while (1) {
        int k = g_and_key; g_and_key = -1;
        if (g_and_quit) { g_and_quit = 0; k = K_QUIT; }   /* v48 WAN-3 */
        if (k >= 0 && live_action(A, (LiveKey)k, 1)) break;

        /* v5 settings bridge: consume pending preset / weather set via
         * sh1_android_set_env/_weather. Applied ONLY through the engine's
         * own mode paths — live_apply_preset is the exact function the
         * [ ] preset-cycle keys and the Tab mode browser use; the weather
         * call is the exact W-key engine path (direct target set instead
         * of the +1 cycle, keeping snow.nextWeather in sync like the W
         * path does). Consumed even while invisible so the engine state
         * matches the persisted settings when the surface returns.       */
        {
            int e = g_and_env; g_and_env = -1;
            if (e >= 0) live_apply_preset(A, e, "android settings");
            int w = g_and_weather; g_and_weather = -1;
            if (w >= 0) {
                A->snow.nextWeather = w;
                if (sh_particle_weather_target_set(&A->snow, w)) {
                    printf("[weather] sharedFunc_800D0B18(%d) via android "
                           "settings (sine cross-fade, 512 ticks; 800DD592 "
                           "type switch live)\n", w);
                } else {
                    /* engine transition lock busy (a 512-tick cross-fade is
                     * in flight): KEEP the request pending and retry on the
                     * next loop pass — the engine-side call is exactly the
                     * W-key path; only the delivery is retried until the
                     * engine accepts it, so the persisted setting and the
                     * engine state can never drift apart.                  */
                    g_and_weather = w;
                    printf("[weather] deferred — transition lock "
                           "(g_SysWork.field_234A false); retrying\n");
                }
            }
            /* v9 F20: the GRADUAL transition request (Auto Mode day/night
             * boundary). Consumed AFTER the instant preset slot so a
             * boundary transition always supersedes a stale instant
             * request queued in the same pass. Mid-flight re-requests are
             * engine-legal: sh_env_transition_start re-snapshots the
             * CURRENT blended slots (field_EC = field_1C) and blends the
             * rest of the way — exactly what the game does when a second
             * Gfx_MapEnvUpdate(S32) lands during a blend.                */
            int et = g_and_env_trans; g_and_env_trans = -1;
            if (et >= 0)
                live_apply_env_transition(A, et, "android auto mode boundary");
        }

        /* v9.7 Camtrack editor preview bridge: consume the seek / pause /
         * rate requests (the pending-slot pattern — the same fields the
         * engine's OWN K_LEFT/K_RIGHT, K_SPACE and K_PLUS/K_MINUS keys
         * write; see the seam declarations above). The seek applies the
         * v13 editor's EXACT-POSE-ON-SEEK rule: playback_step with dt = 0
         * is the engine's own paused/scrubbed branch (cam_update_track:
         * tf->q = target), so the very next presented frame is the exact
         * pose at the requested phase — no turn-filter glide.          */
        {
            if (g_and_paused >= 0) {
                A->play.paused = g_and_paused ? 1 : 0;
                g_and_paused = -1;
            }
            double rd = g_and_rate; g_and_rate = -1.0;
            if (rd > 0.0)
                A->play.speed = rd;
            if (g_and_seek_valid) {
                double sk = g_and_seek;
                g_and_seek_valid = 0;
                if (isfinite(sk)) {
                    double T = camtrack_cycle_duration(A->track);
                    double nt = sk;
                    if (isfinite(T) && T > 0) {
                        nt = fmod(nt, T);
                        if (nt < 0) nt += T;
                    }
                    if (!isfinite(nt) || nt < 0) nt = 0;
                    A->play.t = nt;
                    A->tickPending = 0;
                    (void)playback_step(&A->play, A->track, 0.0,
                                        A->sc->bounds.diag, &A->ovr);
                    /* no per-seek printf: a timeline scrub fires dozens of
                     * seeks per second — the logcat noise would drown the
                     * engine's own diagnostics */
                }
            }
        }

        double t0 = now_sec();

        /* v6 battery/power-save freeze gate (see sh1_android_set_freeze):
         * exactly ONE zero-dt render while dirty (the frozen frame is the
         * live engine state rasterized by the SAME software pipeline —
         * never a static image), then idle at 0 FPS. The engine's
         * integrators receive dt = 0.0, so no scene/camera/snow state
         * moves: the output freezes with the Surface holding the last
         * posted buffer. `prev` is refreshed each idle pass so resuming
         * never sees a giant dt (mirrors the invisible->visible gate). */
        if (g_and_freeze) {
            if (g_and_freeze_dirty) {
                double t_r0 = now_sec();
                g_and_freeze_dirty = 0;
                CamPose cp = live_advance(A, 0.0);
#ifdef SH1_HW_RENDER
                sh1_hw_render(A, &cp);   /* v9.9: backend dispatch (software -> render_frame) */
#else
                render_frame(&A->fb, &A->R, &cp);
#endif
                live_draw_overlay(A);
                fb_to_argb(&A->fb, A->argb);
                pthread_mutex_lock(&g_and_lock);
                ANativeWindow *win = g_and_win;
                if (win) ANativeWindow_acquire(win);
                pthread_mutex_unlock(&g_and_lock);
                if (win) {
                    ANativeWindow_Buffer buf;
                    if (ANativeWindow_lock(win, &buf, NULL) == 0) {
                        and_blit(A, &buf);
                        ANativeWindow_unlockAndPost(win);
                    }
                    ANativeWindow_release(win);
                }
                /* v7 stats: the frozen single frame is published once; the
                 * diagnostics readout reports 0 fps + frozen = 1 */
                pthread_mutex_lock(&g_stat_lock);
                g_stat_frozen = 1;
                g_stat_fps = 0.0;
                g_stat_frame_ms = (now_sec() - t_r0) * 1000.0;
                g_stat_w = A->fb.w;  g_stat_h = A->fb.h;
                if (g_stat_frame)
                    memcpy(g_stat_frame, A->argb,
                           (size_t)A->fb.w * (size_t)A->fb.h * sizeof(uint32_t));
                pthread_mutex_unlock(&g_stat_lock);
                printf("[freeze] rendered the current frame once; "
                       "surface frozen at 0 fps\n");
                sleep_ms(200u);
                prev = now_sec();
                continue;
            }
            sleep_ms(200u);
            prev = now_sec();
            continue;
        }

        if (!g_and_visible) { sleep_ms(33u); prev = t0; continue; }
        double dt = t0 - prev; prev = t0;

        /* v20 whole-tick 30 Hz lockstep - identical to the X11 loop */
        double t_r0 = now_sec();
        /* W232: the UI env-transition's own var advance — the eclipse
         * event's per-tick write (map2_s00.c:1438-1443) BEFORE the
         * engine's frame advance (the case body writes, WorldEnv_Update
         * reads — the engine's own order). dt=0 (the freeze gate) is a
         * natural no-op. */
        lp_eclipse_advance(dt);
        CamPose cp = live_advance(A, dt);
        if (live_done(A)) break;

        /* v9 F26: presentation-rate gating. cap >= 15 keeps the existing
         * render-every-pass model (dt <= 2 ticks per pass = real-time
         * world speed with held frames — 15/24/30/60 all stay EXACTLY as
         * v8 shipped them). cap < 15 would stretch the pass budget to
         * >2 ticks and hit the V_BLANKS_MAX=2 catch-up clamp (slow
         * motion), so the engine loop keeps its own 30 Hz cadence and the
         * PRESENTATION is sampled instead: a fractional accumulator gates
         * the raster+blit so the long-term average is EXACTLY cap/s while
         * the tick grid (and the world) keeps advancing at real time —
         * the battery saving comes from skipping the expensive raster,
         * not from slowing the scene.                                               */
        {
            double cap = g_and_fps_cap;
            if (cap <= 0.0 || (A->maxFps > 0.0 && cap > A->maxFps))
                cap = A->maxFps;
            if (cap > 0.0 && cap < 15.0) {
                and_skip_acc += cap / 30.0;
                int present = 0;
                if (and_skip_acc >= 1.0 - 1e-9) {
                    and_skip_acc -= 1.0;
                    present = 1;
                }
                if (!present) {
                    live_pace(t0, 1.0 / 30.0);
                    continue;               /* ticks fired; raster skipped */
                }
            }
        }

        /* v9 F23 + v9.1 Fix 3: device-tilt camera offset — RENDER POSE ONLY.
         * The engine state (turn filter, snow sync, env light pose, every
         * deterministic path) keeps the authentic camtrack camera `cp`; the
         * tilt is a post-multiplied camera-space rotation. v9.1: the offset
         * is the FRAME-INTERPOLATED (lerped) value gliding toward the
         * Java-published target (see the and_tilt_* locals above) — raw
         * sensor-rate steps never reach the raster. A neutral target snaps
         * its residual to exact zero, so a tilt-off render stays
         * BIT-IDENTICAL to the authentic v9.0 output.                       */
        {
            double ty = g_and_tilt_yaw, tp2 = g_and_tilt_pitch;
            double k = 1.0 - exp(-dt / 0.15);
            and_tilt_y += (ty - and_tilt_y) * k;
            and_tilt_p += (tp2 - and_tilt_p) * k;
            if (ty == 0.0 && fabs(and_tilt_y) < 1e-9) and_tilt_y = 0.0;
            if (tp2 == 0.0 && fabs(and_tilt_p) < 1e-9) and_tilt_p = 0.0;
            if (and_tilt_y != 0.0 || and_tilt_p != 0.0) {
                CamPose rp = cp;
                rp.q = quat_mul(cp.q, quat_from_euler_yxz(
                    (float)(and_tilt_p * CAM_DEG), (float)(and_tilt_y * CAM_DEG), 0.0f));
#ifdef SH1_HW_RENDER
                sh1_hw_render(A, &rp);   /* v9.9 backend dispatch */
#else
                render_frame(&A->fb, &A->R, &rp);
#endif
            } else {
#ifdef SH1_HW_RENDER
                sh1_hw_render(A, &cp);   /* v9.9 backend dispatch */
#else
                render_frame(&A->fb, &A->R, &cp);
#endif
            }
        }
        live_draw_overlay(A);
        fb_to_argb(&A->fb, A->argb);

        /* present: snapshot the window under the lock, then use it    */
        pthread_mutex_lock(&g_and_lock);
        ANativeWindow *win = g_and_win;
        if (win) ANativeWindow_acquire(win);
        pthread_mutex_unlock(&g_and_lock);
        if (win) {
            ANativeWindow_Buffer buf;
            if (ANativeWindow_lock(win, &buf, NULL) == 0) {
                and_blit(A, &buf);
                ANativeWindow_unlockAndPost(win);
            }
            ANativeWindow_release(win);
        }

        /* v7 stats: presented-FPS window (1 s) + render/present duration
         * EMA + the read-only frame snapshot for the grab seam. */
        {
            double t_r1 = now_sec();
            stat_frames++;
            pthread_mutex_lock(&g_stat_lock);
            if (t_r1 - stat_window >= 1.0) {
                g_stat_fps = (double)stat_frames / (t_r1 - stat_window);
                stat_frames = 0;
                stat_window = t_r1;
            }
            {
                double ms = (t_r1 - t_r0) * 1000.0;
                g_stat_frame_ms = g_stat_frame_ms > 0.0
                    ? g_stat_frame_ms * 0.9 + ms * 0.1 : ms;
            }
            g_stat_frozen = 0;
            g_stat_w = A->fb.w;  g_stat_h = A->fb.h;
            if (g_stat_frame)
                memcpy(g_stat_frame, A->argb,
                       (size_t)A->fb.w * (size_t)A->fb.h * sizeof(uint32_t));
            pthread_mutex_unlock(&g_stat_lock);
        }

        /* v7 pacing: the runtime PRESENTATION cap (adaptive governor F1 /
         * battery half-rate F12) may only step BELOW the boot --fps value:
         * effective = min(cap, maxFps). The 30 Hz whole-tick lockstep inside
         * live_advance is untouched — a lower present rate only makes the
         * output duplicate tick state, which is already engine behavior
         * at other rates (F(2k)==F(2k+1) at 60 fps). */
        {
            double cap = g_and_fps_cap;
            if (cap <= 0.0 || (A->maxFps > 0.0 && cap > A->maxFps))
                cap = A->maxFps;
            /* W195 (BUG-1): in the sub-15 sampled-presentation regime the
             * PRESENT pass must ride the SAME 30 Hz cadence as the skip
             * passes — the F26 law above. Pacing it at 1/cap instead
             * stretches this pass's dt past the 2-tick V_BLANKS_MAX
             * catch-up clamp in live_advance (sh1_preview.c:246-251), and
             * the excess wall time is DROPPED — the world running at
             * (30+cap)/(60-cap) speed (80% at cap 10, 52% at 1). The
             * accumulator still samples cap/30 of the passes, so the
             * long-term present rate stays EXACTLY cap/s.                  */
            if (cap > 0.0 && cap < 15.0)
                cap = 30.0;
            live_pace(t0, cap > 0.0 ? 1.0 / cap : 0.0);
        }
    }

    /* v7: release the snapshot cache; the grab seam reports "no frame"  */
    pthread_mutex_lock(&g_stat_lock);
    free(g_stat_frame);
    g_stat_frame = NULL;
    g_stat_w = g_stat_h = 0;
    g_stat_fps = 0.0;  g_stat_frame_ms = 0.0;
    pthread_mutex_unlock(&g_stat_lock);

#ifdef SH1_HW_RENDER
    sh1_hw_shutdown();   /* v9.9: release the EGL/Vulkan context BEFORE the
                            engine thread exits — restart hygiene (backend
                            switches via stop/start must not leak contexts) */
#endif
    live_save_final(A);
    return 1;
}

#endif /* __ANDROID__ backend */

/* ---- re-homed from sh1_audio.c:5071-5107 (the W111/W123 EOF
 * seam — ungated in the pre tree; the fog_poc.c seam gate keeps
 * it Android-only here) ---- */
/* the Java bridge surface (the W111 XA voiceline scheduler seam —     */
/* the sh1_bgm.c AudioTrack seam's own pattern, appended at the       */
/* twin's EOF: the PoC's sh1_audio.c is BYTE-COPIED and ends at       */
/* sh1_audio_status/dump above; everything below is TWIN-ONLY.          */
/* W123 (the twin-carry restoration): the #148 W122 carry dropped this */
/* EOF seam — the JNI's sh1_audio_cutscene_xa_count/_row externs had  */
/* no definition and the APK link + the host harness's gate 4 broke   */
/* (a REAL regression on the wallpaper main since #148). Restored     */
/* verbatim from the pre-#148 block; the state vars (g_csXa/g_csXa-  */
/* Count) still live in the byte-carried body above.                    */
/*                                                                       */
/* The armed cutscene's XA rows, read by Sh1AudioPlayer's poll-based    */
/* output stage: the ENGINE fires the rows at its own cutscene times   */
/* (sh1_audio_cutscene_tick flips fired — the same law the desktop     */
/* mixer obeys); the Java AudioTrack path OBSERVES the fired flag at   */
/* its own cadence and plays the row's bound pool voice (the bed's     */
/* own nativeAudioVoiceGet/Pcm getters at the row's voiceIdx). The    */
/* rows are rewritten at each cutscene arm (g_csXaCount=0 then the    */
/* refill) — the same per-parse lifetime the bed/BGM getters ride;    */
/* the Java boot-generation guard cancels a stale read (the same      */
/* contract the nativeBgm* surface documents). No state lives          */
/* outside this TU.                                                     */
/* ==================================================================== */
int sh1_audio_cutscene_xa_count(void) {
    return g_csXaCount;    /* 0 = no cutscene program armed (a plain    */
}                          /* room boot: the caller's graceful no-op)   */

int sh1_audio_cutscene_xa_row(int i, double *at, int *sfxId,
                              int *voiceIdx, int *fired) {
    if (i < 0 || i >= g_csXaCount) return 0;
    const Sh1CsXaRow *r = &g_csXa[i];
    if (at)       *at       = r->at;        /* the DMS timeline second  */
    if (sfxId)     *sfxId    = r->sfxId;    /* the SD_Call task id      */
    if (voiceIdx) *voiceIdx = r->voiceIdx;  /* the pool voice; -1 = the  */
    if (fired)    *fired    = r->fired;     /* data-only row (no staged */
    return 1;                                /* chara payload)          */
}

/* ---- re-homed from sh1_bgm.c:903-997 (the W99-G/W109 EOF
 * seam — same class as above) ---- */
/* the Java bridge surface — the getters (the bed's sh1_audio.c:275-304 */
/* pattern: after the lifecycle, before the mixer). They read ONLY the  */
/* PARSED state — g_bgmEvents / g_bgmEventVoices / g_bgmCache / the src */
/* fields — immutable between sh1_bgm_parse and sh1_bgm_free, the same */
/* lifetime the bed's getters ride; the live voice bank and the clock */
/* are the sequencer's own and are never exposed here. Every index is   */
/* bounds-guarded (the hostile-GLB class: an out-of-range ev/v reads   */
/* as absent — 0/NULL — never memory).                                  */
/* ==================================================================== */
int sh1_bgm_event_count(void) {
    return g_bgmEventCount;         /* the sorted stream's size (0 = no song) */
}

const char *sh1_bgm_kdt_name(void) {
    return g_bgmKdt;                /* src.kdt ("" when the block had no src) */
}

double sh1_bgm_loop_start_time(void) {
    return g_bgmLoopStartTime;      /* the start marker's SECONDS (the emitted
                                     * time — already seconds, no tick
                                     * conversion; -1.0 = no marker)          */
}

double sh1_bgm_loop_end_time(void) {
    return g_bgmLoopEndTime;        /* the end marker's seconds (the wrap
                                     * moment); -1.0 = no marker              */
}

int sh1_bgm_event_get(int i, double *time, int *type, int *channel,
                      int *note, int *vel, int *nVoices, int *cc7,
                      int *express) {
    if (i < 0 || i >= g_bgmEventCount || !g_bgmEvents) return 0;
    const BgmEvent *e = &g_bgmEvents[i];   /* the time-sorted stream slot */
    if (time)    *time    = e->time;      /* the ABSOLUTE tempo second   */
    if (type)    *type    = e->type;       /* the BGMEV_* enum value     */
    if (channel) *channel = e->channel;
    if (note)    *note    = e->note;
    if (vel)     *vel     = e->vel;
    if (nVoices) *nVoices = e->nVoices;   /* noteOn only; 0 otherwise   */
    if (cc7)     *cc7     = e->cc7;   /* W137: -1 = not a CC7 event     */
    if (express) *express = e->express;   /* W219: -1 = not a CC11 event
                                             (the express_5 law)       */
    return 1;
}

int sh1_bgm_event_voice_get(int ev, int v, int *vag, int *pitch,
                            double *rate, double *gain) {
    if (ev < 0 || ev >= g_bgmEventCount || !g_bgmEvents) return 0;
    const BgmEvent *e = &g_bgmEvents[ev];
    if (v < 0 || v >= e->nVoices || !g_bgmEventVoices) return 0;
    int vi = e->firstVoice + v;            /* the flat voices[] window   */
    if (vi < 0 || vi >= g_bgmEventVoiceCount) return 0;
    const BgmEventVoice *evv = &g_bgmEventVoices[vi];
    if (vag)   *vag   = evv->vag;          /* the cache key, part 1      */
    if (pitch) *pitch = evv->pitch;        /* the cache key, part 2      */
    if (rate)  *rate  = evv->rate;        /* the SPU playback Hz        */
    if (gain)  *gain  = evv->gain;        /* (vel/127)*(toneVol/127)/32  */
    return 1;
}

const short *sh1_bgm_voice_pcm(int ev, int v, int *frames, int *loopStart,
                               int *loopEnd, int *looping) {
    if (ev < 0 || ev >= g_bgmEventCount || !g_bgmEvents) return NULL;
    const BgmEvent *e = &g_bgmEvents[ev];
    if (v < 0 || v >= e->nVoices || !g_bgmEventVoices) return NULL;
    int vi = e->firstVoice + v;
    if (vi < 0 || vi >= g_bgmEventVoiceCount) return NULL;
    int ci = g_bgmEventVoices[vi].cacheIdx;  /* -1 = the payload-less voice */
    if (ci < 0 || ci >= g_bgmCacheCount) return NULL;
    const BgmPcm *p = &g_bgmCache[ci];       /* the (vag,pitch) cache entry  */
    if (frames)    *frames    = p->frames;
    if (loopStart) *loopStart = p->loopStart;  /* frames; -1 = no marker   */
    if (loopEnd)   *loopEnd   = p->loopEnd;    /* frames; -1 = no marker   */
    /* the key-on loop arm — bgm_fire's own law (the decode's sustain
     * flag + the valid loop points)                                      */
    if (looping) *looping = (p->sustain && p->loopStart >= 0 &&
                             p->loopEnd > p->loopStart) ? 1 : 0;
    return p->pcm;                          /* NULL only when payload-less */
}

/* W109: the LAYER LAW parse surface (the W109 twin-sync's on-device
 * close — the Java AudioTrack scheduler owns the clock, so the C hands
 * it the parsed inputs and the Java runs the fade itself). The
 * row/flags return NULL when the law is not armed (g_bgmHaveLayerLaw —
 * the C parse arms it only when BOTH layerChannels AND layerFlags
 * landed; a legacy/degraded block keeps the all-channels form) and the
 * fade reads 0 — the same not-armed contract the mix-side factors
 * carry (bgm_layer_factor/bgm_master_factor both read 1.0 unarmed).  */
const int *sh1_bgm_layer_row(void) {
    return g_bgmHaveLayerLaw ? g_bgmLayerCh : NULL;
}

const double *sh1_bgm_layer_flags(void) {
    return g_bgmHaveLayerLaw ? g_bgmLayerTarget : NULL;
}

double sh1_bgm_layer_fade(void) {
    return g_bgmHaveLayerLaw ? g_bgmFadeSpeed : 0.0;
}

/* W137: the stream-CC7 law's own row — the 16-entry layerChannels row
 * under the ROW gate (g_bgmHaveLayerCh, NOT the factors'
 * g_bgmHaveLayerLaw: "the flags gate the FACTORS, the row gates the
 * stream-CC7 law", sh1_bgm.c:455-459). The Java scheduler's own CC7
 * tracker consumes the stream's ctrl-0x07 events at their fire
 * moments (the C's bgm_fire BGMEV_OTHER branch, sh1_bgm.c:731-736)
 * and bakes the unmanaged-channel factor at the note key-on
 * (the engine's volume_calc mvol_3 term, smf_io.c:310/:1148; the
 * C's v->gain = evv->gain * bgm_stream_cc7_factor(ev->channel),
 * sh1_bgm.c:714). NULL when the block carries no row at all (the
 * legacy form keeps every stream factor 1). */
const int *sh1_bgm_layer_row_ch(void) {
    return g_bgmHaveLayerCh ? g_bgmLayerCh : NULL;
}

/* ============================================================================
 * sh1_android_set_hw — the --hw argv re-route (W173, the one NEW seam)
 *
 * The graft-era `--hw gles|vk` arm lived in main()'s argv parser (pre
 * sh1_main.c:5264-5273, #if defined(__ANDROID__) && defined(SH1_HW_RENDER))
 * and cannot be re-homed out of the PoC-verbatim sh1_main.c. The JNI
 * layer (sh1_jni.c, wallpaper-owned) now calls this bridge with the
 * resolved backend id (0 software / 1 gles / 2 vk) before main() boots
 * — sh1_hw_set_backend is a plain selector consumed at first render
 * init, so applying it at start() is equivalent to the argv parse. The
 * gate matches the original arm's own #if exactly.
 * ============================================================================ */
#if defined(__ANDROID__) && defined(SH1_HW_RENDER)
void sh1_android_set_hw(int backend) {
    sh1_hw_set_backend(backend);
}
#endif

/* (the SH1_HW_RENDER composition gate — #include "sh1_hw_render.c" —
 * stays in fog_poc.c where the pre-W143 sh1_main.c EOF had it: the
 * desktop HW benches (battery_bench.c et al.) compile against
 * -DSH1_HW_RENDER=1 without __ANDROID__, and the gate must fire for
 * them too.) */
