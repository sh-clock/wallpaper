/* sh1_jni.c - JNI bootstrap for the Silent Hill PoC on Android.
 *
 * Responsibilities:
 *   - own the Surface lifecycle (publish ANativeWindow to the engine)
 *   - spawn the engine thread and drive fog_poc.c's main() with a
 *     programmatically built argv (reuses 100% of the CLI setup logic:
 *     GLB/IPD/PLM loading, camdat parsing, renderer init)
 *   - forward optional UI key events into the engine's LiveKey enum
 *
 * JNI symbols are generated against SH1_JNI_CLASS so the SAME C source
 * serves any Java host package:
 *   standalone:  com.sh1.poc.Sh1Native                         (default)
 *   doodle fork: xyz.zedler.patrick.doodle.service.Sh1Native
 *                (-DSH1_JNI_CLASS=xyz_zedler_patrick_doodle_service_Sh1Native)
 *
 * The engine thread keeps running across surface destroy/recreate (the
 * window pointer is swapped under a mutex) and idles while invisible,
 * which is what makes it safe as a live wallpaper engine. No
 * --duration is passed, so live_done() never fires and the camera
 * tracks cycle forever. The on-screen HUD is disabled with --no-hud:
 * a wallpaper has no keyboard, so it would be uncontrollable.
 *
 * v3: per-engine surface bindings (fixes the apply-flow black screen).
 *   Android runs SEVERAL Engine instances of the same WallpaperService
 *   in one process: the system preview (WallpaperPreviewActivity) and
 *   the real wallpaper behind the launcher. Their callbacks interleave
 *   — when the user taps "Set wallpaper", the real engine attaches
 *   WHILE the preview is still alive, and only afterwards does the
 *   preview finish (onVisibilityChanged(false) + onSurfaceDestroyed).
 *   A single global window pointer is clobbered by whichever engine
 *   tears down last: the real wallpaper loses its window and never
 *   renders again (black screen). So every engine registers its own
 *   binding under a generation id handed out by Java, and we always
 *   publish the NEWEST binding that still holds a live surface, using
 *   that engine's visibility flag. Tearing down one engine falls back
 *   to the next-best binding automatically. */

#include <jni.h>
#include <android/native_window.h>
#include <android/native_window_jni.h>
#include <android/log.h>
#include <pthread.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>

extern int main(int argc, char **argv);
extern void sh1_android_set_window(ANativeWindow *win);
extern void sh1_android_set_visible(int vis);
extern void sh1_android_post_key(int k);
extern void sh1_android_request_quit(int on);  /* v48 WAN-3: stop()'s quit */
extern void sh1_android_set_env(int idx);
extern void sh1_android_set_weather(int w);
extern void sh1_android_set_env_trans(int idx);  /* v9 F20: gradual transition */
extern void sh1_android_set_tilt(double yawDeg, double pitchDeg); /* v9 F23 */
extern void sh1_android_set_freeze(int on);
extern void sh1_android_set_crop(float x, float y);   /* v10.1 TASK 4: crop offsets */
extern void sh1_android_get_stats(double *out);      /* v7: read-only diagnostics */
extern int  sh1_android_grab_frame(uint32_t *dst, int max_px);  /* v7: frame snapshot */
extern void sh1_android_set_fps_cap(double fps);     /* v7: runtime present cap */
extern void sh1_android_prefetch(const char *path);  /* v7: IO-only pre-warm    */
extern void sh1_android_seek(double t);              /* v9.7: editor scrub      */
extern void sh1_android_set_paused(int on);          /* v9.7: editor pause      */
extern void sh1_android_set_rate(double rate);       /* v9.7: editor rate       */
#if defined(__ANDROID__) && defined(SH1_HW_RENDER)
/* W173 (the graft re-home): the rendering-backend bridge — replaces the
 * graft-era `--hw gles|vk` argv arm (which lived in main()'s parser and
 * cannot be re-homed out of the byte-PoC sh1_main.c). Applied here at
 * start(), before main() boots; sh1_hw_set_backend is a plain selector
 * consumed at first render init, so the timing is equivalent. */
extern void sh1_android_set_hw(int backend);
#endif

/* W95-P3 (the ambient audio stack, PoC dc8a892): the SH1X.audio bed
 * surface the Kotlin side drives — the engine's own getters in the unity
 * TU (src/sh1_audio.c), no JNI-layer state. The Android playback path is
 * per-voice android.media.AudioTrack (MODE_STATIC) fed by
 * nativeAudioVoiceGet + nativeAudioVoicePcm; the SDL device in sh1_audio.c
 * is the DESKTOP path (no libSDL2 on Android — sh1_audio_device_open is a
 * silent no-op there, exactly like run_window_sdl's own dlopen contract). */
extern int  sh1_audio_bed_start(int weatherRain);   /* playable-count law below */
extern void sh1_audio_bed_stop(void);
extern void sh1_audio_mute(int m);
extern int  sh1_audio_muted(void);
extern void sh1_audio_master_volume(int volume0100);  /* W107: the host bus */
extern int  sh1_audio_master_volume_get(void);
extern void sh1_audio_status(char *out, int cap);
extern int  sh1_audio_voice_count(void);
extern const short *sh1_audio_voice_pcm(int i, int *frames, int *rate,
                                       int *loopStart, int *loopEnd,
                                       int *looping, float *gain);
extern int  sh1_audio_bed_row(int i, const char **sfx, int *bootPlay,
                              int *weatherDependent, int *voiceCount);
/* W111 (the chara XA voicelines): the armed cutscene's XA rows — the
 * engine fires them at its own cutscene times (sh1_audio_cutscene_tick
 * flips the row's fired flag, exactly the desktop mixer's law); the
 * Java AudioTrack path OBSERVES the fired flag at its own cadence and
 * plays the row's bound pool voice through the nativeAudioVoiceGet/Pcm
 * getters above (the row's voiceIdx indexes the same pool). Read-only
 * parse state, the same thin-getter contract as the bed surface.       */
extern int  sh1_audio_cutscene_xa_count(void);
extern int  sh1_audio_cutscene_xa_row(int i, double *at, int *sfxId,
                                      int *voiceIdx, int *fired);

/* W99-G (the KDT BGM consumer): the parsed-BGM getters the Java
 * AudioTrack scheduler reads ONCE at boot — the same thin-getter contract
 * as the bed surface above. The engine parses the room GLB's
 * extras.SH1X.audio.bgm at scene load (sh1_audio_parse ->
 * sh1_bgm_parse) and holds the decoded PCM in its (vag,pitch) cache;
 * the Java side reads the parsed state through these and OWNS the
 * noteOn/noteOff wall-clock timing + the loop wrap (the engine's own
 * sequencer runs headlessly on Android — its SDL mixer path is the
 * desktop's; no libSDL2 on this platform). No state lives in this TU.   */
extern int  sh1_bgm_event_count(void);
extern const char *sh1_bgm_kdt_name(void);
extern double sh1_bgm_loop_start_time(void);
extern double sh1_bgm_loop_end_time(void);
extern int  sh1_bgm_event_get(int i, double *time, int *type, int *channel,
                              int *note, int *vel, int *nVoices, int *cc7,
                              int *express);
extern int  sh1_bgm_event_voice_get(int ev, int v, int *vag, int *pitch,
                                    double *rate, double *gain);
extern const short *sh1_bgm_voice_pcm(int ev, int v, int *frames,
                                      int *loopStart, int *loopEnd,
                                      int *looping);
/* W109 (the BGM LAYER LAW): the parsed layer inputs — the row, the
 * fresh-boot flag targets, the fade speed. Parse-time data only: the
 * Java AudioTrack scheduler owns the clock and runs the fade walk
 * itself; the row/flags read as NULL when the law is not armed (the
 * C parse arms it only when BOTH layerChannels and layerFlags landed)
 * and the fade as 0.                                    */
extern const int    *sh1_bgm_layer_row(void);
extern const double *sh1_bgm_layer_flags(void);
extern double sh1_bgm_layer_fade(void);
/* W137: the stream-CC7 law's own row — the 16-entry layerChannels row
 * under the ROW gate (g_bgmHaveLayerCh, sh1_bgm.c:455-459 — "the
 * flags gate the FACTORS, the row gates the stream-CC7 law"); NULL
 * when the block carries no row at all (the legacy form). */
extern const int    *sh1_bgm_layer_row_ch(void);

/* v48 WAN-3: stop() no longer posts K_QUIT through the single key slot
 * (g_and_key, fog_poc.c) — a key() call landing between the post and
 * the engine's poll OVERWROTE the pending quit, the engine never quit
 * and stop()'s pthread_join blocked forever. The quit now rides a
 * dedicated volatile flag (sh1_android_request_quit) that
 * run_window_android ORs into its key poll; the LiveKey values live in
 * sh1_keys.h / fog_poc.c's own enum. */

#define ALOGI(...) __android_log_print(ANDROID_LOG_INFO,  "sh1poc-jni", __VA_ARGS__)
#define ALOGE(...) __android_log_print(ANDROID_LOG_ERROR, "sh1poc-jni", __VA_ARGS__)

/* --- JNI symbol generation ----------------------------------------- */
#ifndef SH1_JNI_CLASS
#define SH1_JNI_CLASS com_sh1_poc_Sh1Native
#endif
#define SH1_CAT_(a, b) a##b
#define SH1_CAT(a, b)  SH1_CAT_(a, b)
#define SH1_JNI_FN(name) SH1_CAT(Java_, SH1_CAT(SH1_JNI_CLASS, SH1_CAT(_, name)))

static char g_dir[512] = {0};          /* app filesDir, set by start() */
static pthread_t g_thread;
static volatile int g_started = 0;
static volatile int g_thread_valid = 0;  /* g_thread holds a joinable id */
static pthread_mutex_t g_start_lock = PTHREAD_MUTEX_INITIALIZER;

/* the scene the engine was last started with (basename only) */
static char g_glb[256] = {0};
static int g_track = -1;

typedef struct { int argc; char **argv; } MainArgs;

static void *engine_thread(void *p) {
    MainArgs *ma = (MainArgs *)p;
    ALOGI("engine thread: entering fog_poc main() (dir=%s)", g_dir);
    int rc = main(ma->argc, ma->argv);
    ALOGI("engine thread: main() returned %d", rc);
    for (int i = 0; i < ma->argc; i++) free(ma->argv[i]);
    free(ma->argv);
    free(ma);
    /* v48 WAN-4: the two lifecycle-flag clears need g_start_lock. start()
     * writes this exact pair under the lock (below) and stop() reads it
     * under the lock; unlocked, a start() could squeeze BETWEEN the two
     * stores — observe g_started==0 (already cleared), boot a fresh
     * engine (g_started=1, g_thread_valid=1) — and have this thread's
     * second store clobber the NEW engine's g_thread_valid back to 0:
     * every future stop() then early-returns "already stopped" while the
     * new engine runs unstoppably. With the lock the pair clears
     * atomically vs start()'s guarded check — either start() sees the
     * old g_started==1 and no-ops, or it runs entirely after both
     * clears. Thread exit: contention with start()/stop() is a
     * non-issue, and no lock-ordering hazard exists — g_start_lock is
     * never held while acquiring s_bind_lock/g_and_lock (verified:
     * start() releases it before the s_bind_lock re-publish; stop()
     * releases it before the join; nothing inside main() takes it). */
    pthread_mutex_lock(&g_start_lock);
    g_started = 0;
    g_thread_valid = 0;
    pthread_mutex_unlock(&g_start_lock);
    return NULL;
}

/* --- per-engine surface bindings ------------------------------------ */

#define SH1_MAX_BIND 4

typedef struct {
    int            gen;      /* generation id; 0 = free slot             */
    ANativeWindow *win;      /* our ANativeWindow reference (may be NULL) */
    int            visible;  /* that engine's visibility flag            */
} Sh1Bind;

static Sh1Bind s_bind[SH1_MAX_BIND];
static pthread_mutex_t s_bind_lock = PTHREAD_MUTEX_INITIALIZER;

static Sh1Bind *bind_find_locked(int gen) {
    for (int i = 0; i < SH1_MAX_BIND; i++)
        if (s_bind[i].gen == gen) return &s_bind[i];
    return NULL;
}

/* find or create the binding for gen; evicts the oldest if the table
 * is full (preview + live + one relayout = 3, so this never happens) */
static Sh1Bind *bind_acquire_locked(int gen) {
    Sh1Bind *b = bind_find_locked(gen);
    if (b) return b;
    Sh1Bind *slot = NULL, *oldest = &s_bind[0];
    for (int i = 0; i < SH1_MAX_BIND; i++) {
        if (!s_bind[i].gen) { slot = &s_bind[i]; break; }
        if (s_bind[i].gen < oldest->gen) oldest = &s_bind[i];
    }
    if (!slot) {
        slot = oldest;
        ALOGI("bind table full, evicting gen %d", slot->gen);
    }
    if (slot->win) { ANativeWindow_release(slot->win); slot->win = NULL; }
    slot->gen = gen;
    slot->visible = 1;
    return slot;
}

static void bind_release_locked(int gen) {
    Sh1Bind *b = bind_find_locked(gen);
    if (!b) return;
    if (b->win) { ANativeWindow_release(b->win); b->win = NULL; }
    b->gen = 0;
    b->visible = 0;
}

/* publish the newest binding that still holds a surface to the render
 * thread; its visibility flag gates rendering. Called after every
 * binding event so teardowns transparently fall back to the engine
 * that should own the screen next. */
static void bind_publish_locked(void) {
    Sh1Bind *best = NULL;
    for (int i = 0; i < SH1_MAX_BIND; i++) {
        Sh1Bind *b = &s_bind[i];
        if (b->gen && b->win && (!best || b->gen > best->gen)) best = b;
    }
    sh1_android_set_visible(best ? best->visible : 0);
    sh1_android_set_window(best ? best->win : NULL);
    ALOGI("publish: gen=%d %s visible=%d",
          best ? best->gen : 0, best ? "surface" : "none",
          best ? best->visible : 0);
}

/* --- JNI entry points ------------------------------------------------ */

/* start the engine once per process (idempotent; survives hosts)
 * bootPreset: the effective env mode at boot — passed as the PoC's own
 *   --preset N flag (Gfx_MapEnvSet(N,N) at boot; CLI precedence over the
 *   camdat env object is the PoC's documented rule). -1 = absent -> the
 *   scene's camdat env pair wins (faithful PoC default boot).
 * bootWeather: runtime weather override 0..8 passed as --weather-target N
 *   (sharedFunc_800D0B18 at boot — the exact boot mechanism the PoC CLI
 *   documents for this). -1 = absent -> the camdat weather recipe wins.
 * glbFile: BASENAME of the scene GLB inside <filesDir>/sh1 (from the
 *   active camdat.json models[].file). NULL/"" -> "THRF9FD.glb" (the
 *   PoC's own default). Rejected if it contains '/', '\\' or ".." —
 *   path traversal must never reach argv.
 * trackIdx: camera track index inside that model's tracks[] passed as
 *   --track N (the PoC's own track-selection flag, like the editor's
 *   play button). -1 = absent -> the first enabled track (PoC default).
 * resW/resH (v7 F17): the ENGINE'S OWN --res flag. 0/0 = absent -> the
 *   engine default 320x224 (the authentic PS1 raster — main()'s own
 *   w=320 h=224). The caller maps the user's setting onto this; the
 *   engine path is exactly the desktop one. A changed resolution needs
 *   an engine restart (framebuffer allocation happens in main()).
 * fps (v7 F18): the ENGINE'S OWN --fps flag (presentation cap).
 *   <= 0 -> 30, the engine's authentic default (g_IntervalVBlanks=2,
 *   one present per 30 Hz tick). 60 = display-duplicate mode. The
 *   runtime cap seam may only step BELOW this boot value (F1/F12).
 *   v9 F26: any value 1..60 is legal — sub-15 rates switch the Android
 *   loop to the 30 Hz cadence + fractional present gate (world speed
 *   stays real-time; only the raster is sampled).
 * wobble (v9 F24): -1 = absent (the scene's camdat psxWobble + the
 *   engine's own default win — the AUTHENTIC behavior), 1 = forced on
 *   (--ps1: GTE integer vertex snap + affine UV + 15-bit), 0 = forced
 *   off (--modern: perspective-correct, 24-bit). Uses the engine's own
 *   CLI flags; a change needs an engine restart like --res.
 * backend (v9.9): the RENDERING backend — 0 = software (the DEFAULT
 *   and source of truth), 1 = OpenGL ES (hardware, experimental),
 *   2 = Vulkan (hardware, experimental). Applied through the
 *   sh1_android_set_hw bridge (W173: the graft-era --hw argv form is
 *   re-routed — the engine's argv parser is byte-PoC); a change needs
 *   an engine restart exactly like --res
 *   (the EGL/Vulkan context is created at boot and torn down at exit).
 *   The hardware backends render ONLY the mesh rasterization on the
 *   GPU (the desktop-proven substitution); snow/rain sprites, the
 *   brightness overlay and the ANativeWindow presentation remain the
 *   engine's own CPU code — identical in all three backends.
 * dither (v10.0 Task 3): 1 = dither ON (NO flag — the engine default +
 *   the scene's own camdat envDither rule, the authentic chain, exactly
 *   like wobble's absent state); 0 = forced off (--no-dither — the
 *   resolution-aware automatic default above the native 320x224
 *   raster). Gates ALL backends: the engine's single dither global
 *   drives the software fb_put path and the GLES/Vulkan shader flag.
 *   A change needs an engine restart exactly like --res.
 * cutsceneFile (W95-P3): BASENAME of the room-agnostic DMS cutscene
 *   script inside <filesDir>/sh1 (e.g. OPEN.DMS) — passed as the
 *   engine's own --cutscene flag (W80/W94-F2 landed in both twins):
 *   the DMS camera + actor blocking plays over the booted room, with
 *   the engine's own letterbox/fade UI armed. NULL/"" = absent.
 * charaFile (W95-P3): BASENAME of the chara GLB (e.g. HERO.glb) —
 *   passed as --chara (the W94-F2 ANM playback: the chara skin bound +
 *   ticked, its .ANM auto-resolved from the GLB's own directory by the
 *   engine's GLB-dir ANM probe). NULL/"" = absent. Both names are
 *   basename-validated exactly like glbFile — path traversal must
 *   never reach argv. */
JNIEXPORT void JNICALL
SH1_JNI_FN(start)(JNIEnv *env, jclass clz, jstring filesDir,
                  jint bootPreset, jint bootWeather,
                  jstring glbFile, jint trackIdx,
                  jint resW, jint resH, jdouble fps, jint wobble,
                  jint dither, jint backend,
                  jstring cutsceneFile, jstring charaFile) {
    (void)clz;
    pthread_mutex_lock(&g_start_lock);
    if (g_started) { ALOGI("start: engine already running"); pthread_mutex_unlock(&g_start_lock); return; }

    const char *dir = (*env)->GetStringUTFChars(env, filesDir, NULL);
    snprintf(g_dir, sizeof(g_dir), "%s", dir ? dir : "");
    (*env)->ReleaseStringUTFChars(env, filesDir, dir);
    if (!g_dir[0]) { ALOGE("start: empty filesDir"); pthread_mutex_unlock(&g_start_lock); return; }

    /* scene GLB: validate the basename BEFORE it reaches argv */
    char glbName[256];
    glbName[0] = 0;
    if (glbFile != NULL) {
        const char *g = (*env)->GetStringUTFChars(env, glbFile, NULL);
        if (g && *g) {
            if (strchr(g, '/') || strchr(g, '\\') || strstr(g, "..")) {
                ALOGE("start: rejected glb name '%s' (path separators)", g);
            } else {
                snprintf(glbName, sizeof(glbName), "%s", g);
            }
        }
        if (g) (*env)->ReleaseStringUTFChars(env, glbFile, g);
    }
    if (!glbName[0]) snprintf(glbName, sizeof(glbName), "THRF9FD.glb");
    snprintf(g_glb, sizeof(g_glb), "%s", glbName);
    g_track = (trackIdx >= 0) ? trackIdx : -1;

    /* W95-P3 (the cutscene scene entry): the DMS cutscene script + the
     * chara GLB — the SAME basename validation as the room GLB (path
     * traversal must never reach argv); empty = the flag is absent */
    char cutName[256], charaName[256];
    cutName[0] = 0;
    charaName[0] = 0;
    const jstring nameArgs[2] = { cutsceneFile, charaFile };
    char *const nameOut[2] = { cutName, charaName };
    for (int ni = 0; ni < 2; ni++) {
        if (nameArgs[ni] == NULL) continue;
        const char *n = (*env)->GetStringUTFChars(env, nameArgs[ni], NULL);
        if (n && *n) {
            if (strchr(n, '/') || strchr(n, '\\') || strstr(n, "..")) {
                ALOGE("start: rejected cutscene/chara name '%s'", n);
            } else {
                snprintf(nameOut[ni], 256, "%s", n);
            }
        }
        if (n) (*env)->ReleaseStringUTFChars(env, nameArgs[ni], n);
    }

    /* argv mirroring the desktop realtime invocation, minus the HUD:
     *   fog_poc --glb <glb> --camdat <camdat> --input <dir> --window
     *           --fps 30 --no-hud [--preset N] [--weather-target N]
     *           [--track N] [--res WxH]
     * Engine-native 320x224 raster (no --res flag) and 30 fps are the
     * main() defaults; --res/--fps carry the v7 F17/F18 user settings
     * through the SAME flags the desktop CLI uses. */
    if (resW < 0) resW = 0;
    if (resH < 0) resH = 0;
    if (resW == 0 || resH == 0) { resW = 0; resH = 0; }   /* absent */
    int useRes = (resW >= 16 && resH >= 16 && resW <= 4096 && resH <= 4096);
    if (fps <= 0.0 || fps > 240.0) fps = 30.0;             /* authentic */
    int usePreset = (bootPreset >= 0 && bootPreset <= 20);
    int useWeather = (bootWeather >= 0 && bootWeather <= 8);
    int useTrack = (g_track >= 0);
    int useWobbleOn  = (wobble == 1);    /* v9 F24: --ps1   (forced on)  */
    int useWobbleOff = (wobble == 0);    /* v9 F24: --modern (forced off) */
    int useNoDither  = (dither == 0);    /* v10.0: --no-dither (forced off;
                                            1 = absent = the authentic
                                            engine default + camdat rule) */
    int backendId = (backend == 1 || backend == 2) ? (int)backend : 0;
    int useCutscene = cutName[0] != 0;   /* W95-P3: --cutscene */
    int useChara = charaName[0] != 0;   /* W95-P3: --chara     */
    int argc = 11 + (usePreset ? 2 : 0) + (useWeather ? 2 : 0)
             + (useTrack ? 2 : 0) + (useRes ? 2 : 0)
             + (useWobbleOn ? 1 : 0) + (useWobbleOff ? 1 : 0)
             + (useNoDither ? 1 : 0)
             + (useCutscene ? 2 : 0) + (useChara ? 2 : 0);
    MainArgs *ma = (MainArgs *)malloc(sizeof(MainArgs));
    if (!ma) { pthread_mutex_unlock(&g_start_lock); return; }
    ma->argc = argc;
    ma->argv = (char **)calloc(argc + 1, sizeof(char *));
    if (!ma->argv) { free(ma); pthread_mutex_unlock(&g_start_lock); return; }
    char glbPathBuf[600], camdatPathBuf[600], inputBuf[600], fpsBuf[32], resBuf[32];
    snprintf(glbPathBuf, sizeof(glbPathBuf), "%s/sh1/%s", g_dir, glbName);
    snprintf(camdatPathBuf, sizeof(camdatPathBuf), "%s/sh1/camdat.json", g_dir);
    snprintf(inputBuf, sizeof(inputBuf), "%s/sh1", g_dir);
    snprintf(fpsBuf, sizeof(fpsBuf), "%d", (int)(fps + 0.5));
    ma->argv[0]  = strdup("fog_poc");
    ma->argv[1]  = strdup("--glb");
    ma->argv[2]  = strdup(glbPathBuf);
    ma->argv[3]  = strdup("--camdat");
    ma->argv[4]  = strdup(camdatPathBuf);
    ma->argv[5]  = strdup("--input");
    ma->argv[6]  = strdup(inputBuf);
    ma->argv[7]  = strdup("--window");
    ma->argv[8]  = strdup("--fps");
    ma->argv[9]  = strdup(fpsBuf);
    ma->argv[10] = strdup("--no-hud");
    int ai = 11;
    char num[16];
    if (usePreset) {
        ma->argv[ai++] = strdup("--preset");
        snprintf(num, sizeof(num), "%d", (int)bootPreset);
        ma->argv[ai++] = strdup(num);
    }
    if (useWeather) {
        ma->argv[ai++] = strdup("--weather-target");
        snprintf(num, sizeof(num), "%d", (int)bootWeather);
        ma->argv[ai++] = strdup(num);
    }
    if (useTrack) {
        ma->argv[ai++] = strdup("--track");
        snprintf(num, sizeof(num), "%d", g_track);
        ma->argv[ai++] = strdup(num);
    }
    if (useRes) {
        snprintf(resBuf, sizeof(resBuf), "%dx%d", (int)resW, (int)resH);
        ma->argv[ai++] = strdup("--res");
        ma->argv[ai++] = strdup(resBuf);
    }
    /* v9 F24: the engine's own wobble CLI flags (identical to the desktop
     * invocation); absent = the camdat psxWobble + engine default rule */
    if (useWobbleOn)  ma->argv[ai++] = strdup("--ps1");
    if (useWobbleOff) ma->argv[ai++] = strdup("--modern");
    /* v10.0 Task 3: the engine's own dither CLI flag — forced OFF only
     * (the resolution-aware auto rule); absent = the authentic engine
     * default + the scene's own camdat envDither precedence */
    if (useNoDither) ma->argv[ai++] = strdup("--no-dither");
    /* v9.9/W173: the rendering-backend selection — the graft-era argv
     * form (`--hw gles|vk`, parsed by main()'s pre-W143 --hw arm) is
     * re-routed through the sh1_android_set_hw bridge: the engine's own
     * argv parser is byte-PoC and carries no --hw arm. 0 = software
     * (the default — the bridge is a no-op for it, exactly like the
     * absent flag was). */
#if defined(__ANDROID__) && defined(SH1_HW_RENDER)
    sh1_android_set_hw(backendId);
#endif
    /* W95-P3 (the cutscene scene entry): the engine's own --cutscene
     * DMS camera/actor script + --chara GLB flags (W80/W94-F2 landed in
     * both twins) — resolved inside <filesDir>/sh1 exactly like the
     * room GLB; the chara's .ANM auto-resolves from the chara GLB's own
     * directory (the engine's GLB-dir ANM probe). The letterbox/fade
     * UI is the engine's own cutscene arm. */
    if (useCutscene) {
        char cutBuf[600];
        snprintf(cutBuf, sizeof(cutBuf), "%s/sh1/%s", g_dir, cutName);
        ma->argv[ai++] = strdup("--cutscene");
        ma->argv[ai++] = strdup(cutBuf);
    }
    if (useChara) {
        char charaBuf[600];
        snprintf(charaBuf, sizeof(charaBuf), "%s/sh1/%s", g_dir, charaName);
        ma->argv[ai++] = strdup("--chara");
        ma->argv[ai++] = strdup(charaBuf);
    }

    g_started = 1;
    g_thread_valid = 1;
    /* v38 (audit-B): the engine thread now carries a ~300 KB Scene (the
     * v38 animsFresh[64] engine-fresh snapshot doubled the stack-local
     * struct) plus realtime call depth (render -> bind's Grp grps[64] ~
     * 17 KB nested, raster/fx locals, the Vulkan backend chain). The
     * bionic default ~1 MB stack leaves an untracked margin — give the
     * engine thread an explicit 4 MB so the peak (~0.5 MB) sits far from
     * the guard page. */
    pthread_attr_t engAttr;
    pthread_attr_init(&engAttr);
    pthread_attr_setstacksize(&engAttr, 4u << 20);
    if (pthread_create(&g_thread, &engAttr, engine_thread, ma) != 0) {
        pthread_attr_destroy(&engAttr);
        ALOGE("start: pthread_create failed");
        g_started = 0;
        g_thread_valid = 0;
        for (int i = 0; i < ma->argc; i++) free(ma->argv[i]);
        free(ma->argv); free(ma);
        pthread_mutex_unlock(&g_start_lock);
        return;
    }
    pthread_attr_destroy(&engAttr);   /* v38: success path cleanup */
    ALOGI("start: scene %s track %d preset %d weather %d res %s fps %d wobble %s dither %s backend %d cutscene %s chara %s",
          glbName, g_track, bootPreset, bootWeather,
          useRes ? resBuf : "default(320x224)", (int)(fps + 0.5),
          useWobbleOn ? "on(--ps1)" : (useWobbleOff ? "off(--modern)"
                                                    : "camdat/default"),
          useNoDither ? "off(--no-dither)" : "engine-default",
          backendId,
          useCutscene ? cutName : "-",
          useChara ? charaName : "-");
    pthread_mutex_unlock(&g_start_lock);

    /* re-assert the current best surface binding onto the FRESH engine:
     * g_and_win/g_and_visible persist in the process, but publishing
     * again is harmless and covers a restart that raced a binding
     * change (the freeze dirty flag re-renders if frozen). */
    pthread_mutex_lock(&s_bind_lock);
    bind_publish_locked();
    pthread_mutex_unlock(&s_bind_lock);
}

/* stop the engine thread through its OWN quit path: the dedicated quit
 * request (sh1_android_request_quit — a volatile flag OR-ed into
 * run_window_android's key poll at the loop top, BEFORE the visibility
 * gate, so it works even while invisible) makes the loop's live_action
 * see K_QUIT; main() then returns normally (full teardown), engine_thread
 * clears g_started. NOT the single key slot: a key() call landing between
 * the request and the engine's poll used to OVERWRITE a slot-posted
 * K_QUIT — the engine never quit and the join below blocked FOREVER
 * (every later lifecycle call queued behind the app's single-threaded
 * sExecutor). The flag survives any number of user keys.
 * Call from a BACKGROUND thread — the join normally completes within one
 * 33 ms loop pass plus teardown. */
JNIEXPORT jboolean JNICALL
SH1_JNI_FN(stop)(JNIEnv *env, jclass clz) {
    (void)env; (void)clz;
    pthread_mutex_lock(&g_start_lock);
    if (!g_started || !g_thread_valid) {
        pthread_mutex_unlock(&g_start_lock);
        return JNI_TRUE;   /* already stopped */
    }
    sh1_android_request_quit(1);
    pthread_t t = g_thread;
    pthread_mutex_unlock(&g_start_lock);
    pthread_join(t, NULL);
    /* v48 WAN-3: withdraw the quit request and clear the key slot AFTER
     * the join. If the engine died before consuming the request (e.g. a
     * failed load: main() returns before the loop's first poll), the
     * still-set flag would be consumed by the NEXT engine's first loop
     * pass and kill it instantly (black wallpaper until the watchdog);
     * the same holds for any never-consumed user key in the slot. Both
     * are meaningless once the engine is dead — wipe them so the next
     * boot starts clean (the engine ALSO resets the slot at
     * run_window_android entry; belt and suspenders). */
    sh1_android_request_quit(0);
    sh1_android_post_key(-1);
    ALOGI("stop: engine thread joined, g_started=%d", g_started);
    return g_started == 0 ? JNI_TRUE : JNI_FALSE;
}

/* publish THIS engine's surface (surfaceCreated); takes our reference */
JNIEXPORT void JNICALL
SH1_JNI_FN(surfaceCreated)(JNIEnv *env, jclass clz, jint gen, jobject surface) {
    (void)clz;
    ANativeWindow *win = ANativeWindow_fromSurface(env, surface);
    if (!win) { ALOGE("surfaceCreated: ANativeWindow_fromSurface failed"); return; }
    pthread_mutex_lock(&s_bind_lock);
    Sh1Bind *b = bind_acquire_locked(gen);
    if (b->win) ANativeWindow_release(b->win);  /* re-attach after relayout */
    b->win = win;
    b->visible = 1;   /* a fresh surface counts as visible; the very next
                         onVisibilityChanged resyncs the flag */
    bind_publish_locked();
    pthread_mutex_unlock(&s_bind_lock);
}

/* THIS engine's surface is going away; call BEFORE returning from
 * onSurfaceDestroyed. Falls back to any other live engine. */
JNIEXPORT void JNICALL
SH1_JNI_FN(surfaceDestroyed)(JNIEnv *env, jclass clz, jint gen) {
    (void)env; (void)clz;
    pthread_mutex_lock(&s_bind_lock);
    bind_release_locked(gen);
    bind_publish_locked();
    pthread_mutex_unlock(&s_bind_lock);
}

/* per-engine visibility gate (battery: false = engine idles at ~33ms) */
JNIEXPORT void JNICALL
SH1_JNI_FN(visible)(JNIEnv *env, jclass clz, jint gen, jboolean vis) {
    (void)env; (void)clz;
    pthread_mutex_lock(&s_bind_lock);
    Sh1Bind *b = bind_acquire_locked(gen);
    b->visible = vis ? 1 : 0;
    bind_publish_locked();
    pthread_mutex_unlock(&s_bind_lock);
}

/* forward an engine LiveKey value (future settings toggles) */
JNIEXPORT void JNICALL
SH1_JNI_FN(key)(JNIEnv *env, jclass clz, jint key) {
    (void)env; (void)clz;
    sh1_android_post_key((int)key);
}

/* apply an environment preset at runtime — consumed by the realtime loop
 * through the engine's own live_apply_preset path (Gfx_MapEnvSet(idx,idx)) */
JNIEXPORT void JNICALL
SH1_JNI_FN(env)(JNIEnv *env, jclass clz, jint presetIdx) {
    (void)env; (void)clz;
    sh1_android_set_env((int)presetIdx);
}

/* v9 F20: apply an environment preset through the engine's GRADUAL
 * transition (the Gfx_MapEnvUpdate(PrimitiveType_S32) progress blend the
 * game uses at its day/night boundaries) — consumed by the realtime loop
 * via live_apply_env_transition; the blend machinery is verbatim. */
JNIEXPORT void JNICALL
SH1_JNI_FN(envTransition)(JNIEnv *env, jclass clz, jint presetIdx) {
    (void)env; (void)clz;
    sh1_android_set_env_trans((int)presetIdx);
}

/* v9 F23: device-tilt camera offset (degrees; render pose only — the
 * engine keeps the authentic camtrack camera). See fog_poc.c's seam. */
JNIEXPORT void JNICALL
SH1_JNI_FN(setTilt)(JNIEnv *env, jclass clz, jdouble yawDeg, jdouble pitchDeg) {
    (void)env; (void)clz;
    sh1_android_set_tilt((double)yawDeg, (double)pitchDeg);
}

/* set the runtime weather target (sharedFunc_800D0B18) — consumed by the
 * realtime loop through the engine's own weather-transition path */
JNIEXPORT void JNICALL
SH1_JNI_FN(weather)(JNIEnv *env, jclass clz, jint weather) {
    (void)env; (void)clz;
    sh1_android_set_weather((int)weather);
}

/* battery/power-save freeze: render the current frame exactly ONCE and
 * hold the Surface at 0 FPS (never a static image swap — the frozen
 * output is the software-rasterized engine frame; see fog_poc.c's seam) */
JNIEXPORT void JNICALL
SH1_JNI_FN(freeze)(JNIEnv *env, jclass clz, jboolean on) {
    (void)env; (void)clz;
    sh1_android_set_freeze(on ? 1 : 0);
}

/* v10.1 TASK 4: the user's crop-window offsets (normalized -1..1, 0 =
 * symmetric center). Presentation-layer only — consumed by and_blit at
 * every presented frame (the same seam class as visible/freeze); a live
 * change applies on the next frame, no engine restart, no engine math. */
JNIEXPORT void JNICALL
SH1_JNI_FN(setCropOffset)(JNIEnv *env, jclass clz, jfloat x, jfloat y) {
    (void)env; (void)clz;
    sh1_android_set_crop((float)x, (float)y);
}

/* v7 F6: is the engine thread alive (g_started)? Read-only — lets the
 * Java watchdog distinguish "corrupt GLB killed main()" from "engine
 * presenting normally" without any new engine code. */
JNIEXPORT jboolean JNICALL
SH1_JNI_FN(isRunning)(JNIEnv *env, jclass clz) {
    (void)env; (void)clz;
    return g_started ? JNI_TRUE : JNI_FALSE;
}

/* v7 F8: read-only diagnostics — {fps, frameMs, frozen, fbW, fbH}.
 * Never null when the engine has run; zeros when it has not. */
JNIEXPORT jdoubleArray JNICALL
SH1_JNI_FN(stats)(JNIEnv *env, jclass clz) {
    (void)clz;
    double s[5] = {0, 0, 0, 0, 0};
    sh1_android_get_stats(s);
    jdoubleArray arr = (*env)->NewDoubleArray(env, 5);
    if (arr == NULL) return NULL;
    (*env)->SetDoubleArrayRegion(env, arr, 0, 5, (const jdouble *)s);
    return arr;
}

/* v7 F6/F9: copy the last PRESENTED frame (ARGB_8888 packed ints,
 * fbW*fbH pixels — Bitmap.createBitmap colors[] layout). Returns NULL
 * when the engine has not presented anything (not running / no frame). */
JNIEXPORT jintArray JNICALL
SH1_JNI_FN(grabFrame)(JNIEnv *env, jclass clz) {
    (void)clz;
    double s[5] = {0, 0, 0, 0, 0};
    sh1_android_get_stats(s);
    int w = (int)s[3], h = (int)s[4];
    if (w <= 0 || h <= 0) return NULL;
    int n = w * h;
    uint32_t *buf = (uint32_t *)malloc((size_t)n * sizeof(uint32_t));
    if (!buf) return NULL;
    int got = sh1_android_grab_frame(buf, n);
    jintArray arr = NULL;
    if (got == n) {
        arr = (*env)->NewIntArray(env, n);
        if (arr != NULL)
            (*env)->SetIntArrayRegion(env, arr, 0, n, (const jint *)buf);
    }
    free(buf);
    return arr;
}

/* v7 F1/F12/F18: runtime PRESENTATION cap (adaptive pacing governor,
 * battery half-rate). Only ever steps BELOW the boot --fps value; the
 * engine's 30 Hz tick lockstep is untouched (fog_poc.c seam comment). */
JNIEXPORT void JNICALL
SH1_JNI_FN(setFpsCap)(JNIEnv *env, jclass clz, jdouble fps) {
    (void)env; (void)clz;
    sh1_android_set_fps_cap((double)fps);
}

/* v7 F4: IO-only read-ahead of a scene GLB (posix_fadvise WILLNEED with
 * a sequential-read fallback). Safe to call from any thread; no engine
 * state is involved. */
JNIEXPORT void JNICALL
SH1_JNI_FN(prefetch)(JNIEnv *env, jclass clz, jstring path) {
    (void)clz;
    if (path == NULL) return;
    const char *p = (*env)->GetStringUTFChars(env, path, NULL);
    if (p) {
        sh1_android_prefetch(p);
        (*env)->ReleaseStringUTFChars(env, path, p);
    }
}

/* v9.7 Camtrack editor preview: scrub the live preview to an absolute
 * track phase (seconds inside the cycle; the loop wraps it). Consumed by
 * the realtime loop through the engine's own exact-pose-on-seek rule —
 * see fog_poc.c's editor seam comments. */
JNIEXPORT void JNICALL
SH1_JNI_FN(seek)(JNIEnv *env, jclass clz, jdouble t) {
    (void)env; (void)clz;
    sh1_android_seek((double)t);
}

/* v9.7 Camtrack editor preview: pause/resume the camtrack playback (the
 * K_SPACE field — the engine's own pause path). */
JNIEXPORT void JNICALL
SH1_JNI_FN(setPaused)(JNIEnv *env, jclass clz, jboolean paused) {
    (void)env; (void)clz;
    sh1_android_set_paused(paused ? 1 : 0);
}

/* v9.7 Camtrack editor preview: playback rate (the K_PLUS/K_MINUS field,
 * engine range 0.125..8). */
JNIEXPORT void JNICALL
SH1_JNI_FN(setRate)(JNIEnv *env, jclass clz, jdouble rate) {
    (void)env; (void)clz;
    sh1_android_set_rate((double)rate);
}

/* ---- W95-P3 (the ambient audio stack): the SH1X.audio bed surface -----
 *
 * The engine's own boot block (sh1_main.c's W95 arm — the same code as
 * the PoC twin) already starts the room's bed with the boot weather gate
 * right after the scene load, so the AudioTracks can be built as soon as
 * the parse is observable. These bridges are THIN: every call forwards to
 * the unity TU's getters (src/sh1_audio.c — the semantic reference); no
 * state lives in this TU. */

/* start (or re-start, e.g. after a weather change) the ambient bed with
 * the caller's rain verdict — the weatherDependent bed rows (the rain
 * loops) play only while rain. Returns the PLAYABLE voice count (the
 * same law sh1_audio_status prints: bootPlay rows, weather-gated, summed
 * over their voice counts — the number of AudioTracks to build). */
JNIEXPORT jint JNICALL
SH1_JNI_FN(nativeAudioBedStart)(JNIEnv *env, jclass clz, jboolean rain) {
    (void)env; (void)clz;
    int r = rain ? 1 : 0;
    sh1_audio_bed_start(r);
    int playable = 0;
    for (int i = 0;; i++) {
        const char *sfx;
        int bootPlay, weatherDependent, voiceCount;
        if (!sh1_audio_bed_row(i, &sfx, &bootPlay, &weatherDependent,
                               &voiceCount))
            break;   /* i == g_bedCount: the parse's row list ends */
        if (bootPlay && (!weatherDependent || r))
            playable += voiceCount;
    }
    return playable;
}

/* stop the bed (scene teardown — the engine singleton's own stop path) */
JNIEXPORT void JNICALL
SH1_JNI_FN(nativeAudioBedStop)(JNIEnv *env, jclass clz) {
    (void)env; (void)clz;
    sh1_audio_bed_stop();
}

/* the mute setting (the wallpaper's "Ambient sound" toggle): mirrors the
 * engine's own K_X/desktop --mute path — the AudioTrack side pauses with
 * it (the Kotlin layer holds the tracks). Idempotent. */
JNIEXPORT void JNICALL
SH1_JNI_FN(nativeAudioMute)(JNIEnv *env, jclass clz, jboolean mute) {
    (void)env; (void)clz;
    sh1_audio_mute(mute ? 1 : 0);
}

JNIEXPORT jboolean JNICALL
SH1_JNI_FN(nativeAudioMuted)(JNIEnv *env, jclass clz) {
    (void)env; (void)clz;
    return sh1_audio_muted() ? JNI_TRUE : JNI_FALSE;
}

/* W107 (the HOST volume bus): the wallpaper's AudioTrack volume path —
 * the same law the desktop cmd_volume IPC rides. The Java player's
 * master volume (0..100) mirrors into the engine's own bus
 * (sh1_audio_master_volume: the mix_frame_at gain — the engine's
 * headless mixer path + the deterministic dumps — and the status
 * line's "vol %"); Sh1AudioPlayer scales its per-voice AudioTrack
 * gains with the same factor (Android's audible path is the
 * AudioTrack pool). Idempotent, orthogonal to the mute. */
JNIEXPORT void JNICALL
SH1_JNI_FN(nativeAudioMasterVolume)(JNIEnv *env, jclass clz, jint volume) {
    (void)env; (void)clz;
    sh1_audio_master_volume((int)volume);
}

/* the engine's current bus volume (0..100) — the status surface's own
 * getter; the Java mirror owns the applied state, this is the
 * cross-check / diagnostics read */
JNIEXPORT jint JNICALL
SH1_JNI_FN(nativeAudioMasterVolumeGet)(JNIEnv *env, jclass clz) {
    (void)env; (void)clz;
    return (jint)sh1_audio_master_volume_get();
}

/* the sh1_audio_status line (the boot print + --audio-status CLI form):
 * "audio: PLAYING bed rows=N voices=N playable=N (vab X, reverb N,
 * backend X, vol N%)" — W107 carries the bus volume. Lets the Kotlin
 * boot observer distinguish "parse not landed yet" (no/zero-voice
 * status) from a silent room (bed rows=0). */
JNIEXPORT jstring JNICALL
SH1_JNI_FN(nativeAudioStatus)(JNIEnv *env, jclass clz) {
    (void)clz;
    char buf[192];   /* the desktop convention — every sh1_main.c caller
                      * is ast[192]/astat[192] (wallpaper sh1_main.c
                      * :2044/:2211/:2682/:7038/:7065, PoC the same five):
                      * the W16X-A embed tail pushed the worst case to 140
                      * chars (a rawBank line with a 10-char VAB name is
                      * 131) — 128 cut the ", embed SH1X-AMBIENT)" proof
                      * string (sh1_audio.c:6159-6178, the four-player
                      * contract's own observable, camtrack.html v1.4.16) */
    sh1_audio_status(buf, (int)sizeof(buf));
    return (*env)->NewStringUTF(env, buf);
}

JNIEXPORT jint JNICALL
SH1_JNI_FN(nativeAudioVoiceCount)(JNIEnv *env, jclass clz) {
    (void)env; (void)clz;
    return sh1_audio_voice_count();
}

/* bed row i as JSON {"sfx":..,"bootPlay":..,"weatherDependent":..,
 * "voiceCount":..}; NULL when i is out of range (the caller iterates
 * from 0 until null — the parse appends rows in order). The row's voices
 * are the CONSECUTIVE global voice indices starting at the sum of the
 * prior rows' voiceCounts (sh1_audio_parse's append order), which is how
 * the Kotlin side maps row -> nativeAudioVoiceGet indices. */
JNIEXPORT jstring JNICALL
SH1_JNI_FN(nativeAudioBedRow)(JNIEnv *env, jclass clz, jint i) {
    (void)clz;
    const char *sfx;
    int bootPlay, weatherDependent, voiceCount;
    if (!sh1_audio_bed_row((int)i, &sfx, &bootPlay, &weatherDependent,
                           &voiceCount))
        return NULL;
    /* the sfx names are plain identifiers (Sfx_Unk####); escape the JSON
     * metacharacters anyway so a future name can never break the parse */
    char esc[96];
    int n = 0;
    if (sfx) {
        for (const char *p = sfx; *p && n < (int)sizeof(esc) - 7; p++) {
            if (*p == '"' || *p == '\\')
                esc[n++] = '\\';
            else if ((unsigned char)*p < 0x20)
                continue;   /* control chars: drop (never in the names) */
            esc[n++] = *p;
        }
    }
    esc[n] = 0;
    char buf[192];
    snprintf(buf, sizeof(buf),
             "{\"sfx\":\"%s\",\"bootPlay\":%d,\"weatherDependent\":%d,"
             "\"voiceCount\":%d}",
             esc, bootPlay ? 1 : 0, weatherDependent ? 1 : 0, voiceCount);
    return (*env)->NewStringUTF(env, buf);
}

/* voice i's playback parameters as JSON {"frames":N,"rate":Hz,
 * "loopStart":F,"loopEnd":F,"looping":0|1,"gain":G} — loopStart/loopEnd
 * are FRAME indices (the WAV smpl chunk's SPU loop points), gain is the
 * SdUtKeyOnV law normalized 0..1. NULL when out of range. */
JNIEXPORT jstring JNICALL
SH1_JNI_FN(nativeAudioVoiceGet)(JNIEnv *env, jclass clz, jint i) {
    (void)clz;
    int frames, rate, loopStart, loopEnd, looping;
    float gain;
    if (!sh1_audio_voice_pcm((int)i, &frames, &rate, &loopStart, &loopEnd,
                             &looping, &gain))
        return NULL;
    char buf[192];
    snprintf(buf, sizeof(buf),
             "{\"frames\":%d,\"rate\":%d,\"loopStart\":%d,\"loopEnd\":%d,"
             "\"looping\":%d,\"gain\":%.5f}",
             frames, rate, loopStart, loopEnd, looping ? 1 : 0,
             (double)gain);
    return (*env)->NewStringUTF(env, buf);
}

/* voice i's PCM16 mono payload at its OWN rate (the WAV data — the
 * lossless SPU ADPCM decode); NULL when out of range. The caller writes
 * it into an AudioTrack constructed at that rate (one track per voice,
 * MODE_STATIC) and sets loop points [loopStart, loopEnd) while looping. */
JNIEXPORT jshortArray JNICALL
SH1_JNI_FN(nativeAudioVoicePcm)(JNIEnv *env, jclass clz, jint i) {
    (void)clz;
    int frames, rate, loopStart, loopEnd, looping;
    float gain;
    const short *pcm = sh1_audio_voice_pcm((int)i, &frames, &rate,
                                           &loopStart, &loopEnd, &looping,
                                           &gain);
    if (!pcm || frames <= 0)
        return NULL;
    jshortArray arr = (*env)->NewShortArray(env, (jsize)frames);
    if (arr == NULL)
        return NULL;
    (*env)->SetShortArrayRegion(env, arr, 0, (jsize)frames,
                                (const jshort *)pcm);
    return arr;
}

/* ---- W111 (the chara XA voicelines): the cutscene XA row surface -----
 *
 * The engine's own W110 law, observed: the room GLB's audio.cutscenes
 * [NAME].events[] rows {kind:"xa", at, sfxId} fire at the ENGINE's own
 * cutscene times (sh1_audio_cutscene_tick — the DMS timeline seconds),
 * the payloads riding in the chara GLBs' extras (the owner's embed law;
 * the wav44 44100 Hz output-stage form is what the engine registers).
 * The desktop's audible path is the engine's own mixer; ANDROID's is
 * the AudioTrack pool — the Java scheduler polls these getters, and a
 * row whose fired flag flipped plays its bound pool voice ONCE (the
 * one-shot law) through the nativeAudioVoiceGet/Pcm getters at the
 * row's voiceIdx (the same pool the bed reads; the XA voice's own
 * gain carries the 84/128 serial law and its rate is the 44100 wav44
 * form). voiceIdx < 0 = the data-only row (no staged chara payload —
 * the ripper's data-only contract; nothing to schedule).            */

/* the ARMED cutscene's XA row count — 0 = no cutscene program armed
 * (a plain room boot: the graceful no-op, the caller schedules
 * nothing and raises no error) */
JNIEXPORT jint JNICALL
SH1_JNI_FN(nativeAudioCutsceneXaCount)(JNIEnv *env, jclass clz) {
    (void)env; (void)clz;
    return sh1_audio_cutscene_xa_count();
}

/* row i as {at, sfxId, voiceIdx, fired} — at is the DMS timeline
 * SECOND the engine fires the row at; sfxId the SD_Call task id;
 * voiceIdx the sh1_audio voice POOL index the chara payload bound to
 * (-1 = data-only); fired the ENGINE's own fire state (the flag
 * sh1_audio_cutscene_tick flips at the exact cutscene moment — the
 * observable the Java output stage polls). NULL when i is out of
 * range (the caller iterates 0 .. nativeAudioCutsceneXaCount()). */
JNIEXPORT jdoubleArray JNICALL
SH1_JNI_FN(nativeAudioCutsceneXaRow)(JNIEnv *env, jclass clz, jint i) {
    (void)clz;
    double at = 0.0;
    int sfxId = 0, voiceIdx = -1, fired = 0;
    if (!sh1_audio_cutscene_xa_row((int)i, &at, &sfxId, &voiceIdx,
                                   &fired))
        return NULL;
    double r[4] = { at, (double)sfxId, (double)voiceIdx,
                    (double)(fired ? 1 : 0) };
    jdoubleArray arr = (*env)->NewDoubleArray(env, 4);
    if (arr == NULL)
        return NULL;
    (*env)->SetDoubleArrayRegion(env, arr, 0, 4, (const jdouble *)r);
    return arr;
}

/* ---- W99-G (the KDT BGM consumer): the nativeBgm* getter surface -----
 *
 * THIN bridges over sh1_bgm.c's getters — the bed's own nativeAudio*
 * contract (the Java boot observer reads the parsed event stream ONCE
 * per boot: the count + the per-event/per-voice arrays + the loop times
 * + each (vag,pitch) pair's decoded PCM, then drives its own
 * AudioTrack scheduler). Every index out of range reads as null — the
 * hostile-GLB class never throws.                                        */

/* the parsed event count — 0 = no song armed (the graceful no-op room:
 * the Java side schedules nothing and raises no error) */
JNIEXPORT jint JNICALL
SH1_JNI_FN(nativeBgmEventCount)(JNIEnv *env, jclass clz) {
    (void)env; (void)clz;
    return sh1_bgm_event_count();
}

/* the KDT file name (src.kdt; "" when the block carried no src) — the
 * status surface: "nothing armed" is the empty string, never null */
JNIEXPORT jstring JNICALL
SH1_JNI_FN(nativeBgmKdtName)(JNIEnv *env, jclass clz) {
    (void)clz;
    return (*env)->NewStringUTF(env, sh1_bgm_kdt_name());
}

/* {loopStart, loopEnd} SECONDS — the NRPN marker times the engine's own
 * loop wrap jumps on (smf_mid.c:931-973); {-1, -1} when the song has no
 * loop: the Java scheduler then plays the stream once */
JNIEXPORT jdoubleArray JNICALL
SH1_JNI_FN(nativeBgmLoopTimes)(JNIEnv *env, jclass clz) {
    (void)clz;
    double t[2] = { sh1_bgm_loop_start_time(), sh1_bgm_loop_end_time() };
    jdoubleArray arr = (*env)->NewDoubleArray(env, 2);
    if (arr == NULL)
        return NULL;
    (*env)->SetDoubleArrayRegion(env, arr, 0, 2, (const jdouble *)t);
    return arr;
}

/* event i as {time, type, channel, note, vel, nVoices, cc7} — time is
 * the ABSOLUTE second on the tempo timeline, type one of the BGMEV_*
 * kinds (0 noteOn, 1 noteOff, 2 keyOff, 3 other — see the Java
 * constants), cc7 the W137 stream-CC7 payload of a ctrl-0x07 event
 * (-1 = not a CC7 event — the Java scheduler's own tracker consumes
 * it at the event's fire moment, mirroring the C's bgm_fire
 * BGMEV_OTHER branch, sh1_bgm.c:731-736).
 * NULL when i is out of range (the caller iterates 0 .. count). */
JNIEXPORT jdoubleArray JNICALL
SH1_JNI_FN(nativeBgmEvent)(JNIEnv *env, jclass clz, jint i) {
    (void)clz;
    double time;
    int type, channel, note, vel, nVoices, cc7, express;
    if (!sh1_bgm_event_get((int)i, &time, &type, &channel, &note, &vel,
                           &nVoices, &cc7, &express))
        return NULL;
    /* W219: e[7] = the stream CC11 (express_5) payload — the Java twin's
     * express law rides the same event array */
    double f[8] = { time, (double)type, (double)channel, (double)note,
                    (double)vel, (double)nVoices, (double)cc7,
                    (double)express };
    jdoubleArray arr = (*env)->NewDoubleArray(env, 8);
    if (arr == NULL)
        return NULL;
    (*env)->SetDoubleArrayRegion(env, arr, 0, 8, (const jdouble *)f);
    return arr;
}

/* event ev's voice v as {vag, pitch, rate, gain} — the (vag,pitch) pair
 * identifies the engine's decode-cache entry (the Java side builds ONE
 * AudioTrack per pair), rate is the SPU playback Hz (the AudioTrack's
 * own rate — the lossless no-resample law), gain the
 * (vel/127)*(toneVol/127)*(1/32) law. NULL when ev/v is out of range. */
JNIEXPORT jdoubleArray JNICALL
SH1_JNI_FN(nativeBgmEventVoice)(JNIEnv *env, jclass clz, jint ev, jint v) {
    (void)clz;
    int vag, pitch;
    double rate, gain;
    if (!sh1_bgm_event_voice_get((int)ev, (int)v, &vag, &pitch, &rate,
                                 &gain))
        return NULL;
    double f[4] = { (double)vag, (double)pitch, rate, gain };
    jdoubleArray arr = (*env)->NewDoubleArray(env, 4);
    if (arr == NULL)
        return NULL;
    (*env)->SetDoubleArrayRegion(env, arr, 0, 4, (const jdouble *)f);
    return arr;
}

/* event ev's voice v PCM parameters as {frames, loopStart, loopEnd,
 * looping} — the bed's nativeAudioVoiceGet role for the BGM: frames
 * sizes the MODE_STATIC buffer, loopStart/loopEnd are the SPU
 * sustain-loop FRAME indices (setLoopPoints while looping = 1). NULL
 * when the voice's VAG carries no payload — the engine's own drop
 * class, the caller skips it silently. */
JNIEXPORT jdoubleArray JNICALL
SH1_JNI_FN(nativeBgmVoiceGet)(JNIEnv *env, jclass clz, jint ev, jint v) {
    (void)clz;
    int frames, loopStart, loopEnd, looping;
    if (!sh1_bgm_voice_pcm((int)ev, (int)v, &frames, &loopStart, &loopEnd,
                           &looping))
        return NULL;
    if (frames <= 0)
        return NULL;
    double f[4] = { (double)frames, (double)loopStart, (double)loopEnd,
                    (double)looping };
    jdoubleArray arr = (*env)->NewDoubleArray(env, 4);
    if (arr == NULL)
        return NULL;
    (*env)->SetDoubleArrayRegion(env, arr, 0, 4, (const jdouble *)f);
    return arr;
}

/* event ev's voice v PCM16 mono payload at the voice's OWN rate (the
 * decoded VAG — the same cache entry every event voice with the same
 * (vag,pitch) pair references; the lossless SPU ADPCM decode). The
 * bed's nativeAudioVoicePcm exact form (NewShortArray +
 * SetShortArrayRegion); NULL when out of range or payload-less. */
JNIEXPORT jshortArray JNICALL
SH1_JNI_FN(nativeBgmVoicePcm)(JNIEnv *env, jclass clz, jint ev, jint v) {
    (void)clz;
    int frames, loopStart, loopEnd, looping;
    const short *pcm = sh1_bgm_voice_pcm((int)ev, (int)v, &frames,
                                         &loopStart, &loopEnd, &looping);
    if (!pcm || frames <= 0)
        return NULL;
    jshortArray arr = (*env)->NewShortArray(env, (jsize)frames);
    if (arr == NULL)
        return NULL;
    (*env)->SetShortArrayRegion(env, arr, 0, (jsize)frames,
                                (const jshort *)pcm);
    return arr;
}

/* ---- W109 (the BGM LAYER LAW): the nativeBgmLayer* getter surface -----
 *
 * The PARSED layer inputs for the Java AudioTrack scheduler's OWN fade:
 * the 16-entry layerChannels row, the fresh-boot layerFlags targets and
 * the fadeSpeed — parse-time data only (the C's live layerVols are the
 * mix path's own state, never read through these; the Java side owns
 * the clock and runs Bgm_LayersUpdate's walk itself). The row/flags
 * read as EMPTY arrays and the fade as 0 when the law is not armed (a
 * block without BOTH layerChannels and layerFlags — the legacy
 * all-channels form the Java scheduler then keeps).                        */

/* the song's layerChannels row — the 16 SEQ-channel slots (a channel's
 * slot 0 or >7 = UNMANAGED, the default CC7 127); EMPTY when the law
 * is not armed */
JNIEXPORT jintArray JNICALL
SH1_JNI_FN(nativeBgmLayerRow)(JNIEnv *env, jclass clz) {
    (void)clz;
    const int *row = sh1_bgm_layer_row();
    jsize n = row ? 16 : 0;
    jintArray arr = (*env)->NewIntArray(env, n);
    if (arr == NULL)
        return NULL;
    if (row)
        (*env)->SetIntArrayRegion(env, arr, 0, 16, (const jint *)row);
    return arr;
}

/* the fresh-boot layerFlags as the 8 slot targets (bit b armed -> slot b
 * 1.0, else 0.0 — the Java scheduler arms the 8 layer volumes at 0 and
 * fades them toward these); EMPTY when the law is not armed */
JNIEXPORT jdoubleArray JNICALL
SH1_JNI_FN(nativeBgmLayerFlags)(JNIEnv *env, jclass clz) {
    (void)clz;
    const double *flags = sh1_bgm_layer_flags();
    jsize n = flags ? 8 : 0;
    jdoubleArray arr = (*env)->NewDoubleArray(env, n);
    if (arr == NULL)
        return NULL;
    if (flags)
        (*env)->SetDoubleArrayRegion(env, arr, 0, 8, (const jdouble *)flags);
    return arr;
}

/* the layer fade speed (the Q12 fadeSpeed field; 0.0 when the law is
 * not armed — the Java walk then never runs) */
JNIEXPORT jdouble JNICALL
SH1_JNI_FN(nativeBgmLayerFade)(JNIEnv *env, jclass clz) {
    (void)env; (void)clz;
    return sh1_bgm_layer_fade();
}

/* W137: the stream-CC7 law's own row — the 16-entry layerChannels row
 * under the ROW gate (the row parsed WITHOUT the flags still governs
 * the unmanaged-channel stream CC7, sh1_bgm.c:455-459/:1512-1514);
 * EMPTY when the block carries no row at all (the legacy form keeps
 * every stream factor 1). The Java scheduler's own CC7 tracker (seeded
 * 127 per channel at the arm, written by the stream's ctrl-0x07 events
 * at their fire moments) consumes it at the note key-on bake. */
JNIEXPORT jintArray JNICALL
SH1_JNI_FN(nativeBgmLayerRowCh)(JNIEnv *env, jclass clz) {
    (void)clz;
    const int *row = sh1_bgm_layer_row_ch();
    jsize n = row ? 16 : 0;
    jintArray arr = (*env)->NewIntArray(env, n);
    if (arr == NULL)
        return NULL;
    if (row)
        (*env)->SetIntArrayRegion(env, arr, 0, 16, (const jint *)row);
    return arr;
}
