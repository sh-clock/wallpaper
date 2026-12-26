/* bench/audio_jni_test.c — W95-P3 the AUDIO JNI UNIT GATE (the host-
 * headless proof of the getter surface the wallpaper's AudioTrack path
 * consumes).
 *
 * WHAT THIS PROVES: the exact sh1_audio_* functions the 9 nativeAudio*
 * JNI bridges in sh1_jni.c forward to (sh1_audio_parse via the scene
 * load, sh1_audio_bed_start/stop, sh1_audio_mute/muted, the
 * sh1_audio_status line, sh1_audio_voice_count, sh1_audio_bed_row,
 * sh1_audio_voice_pcm) parse a W95-A-emitted GLB and expose the SAME
 * playable set the PoC's own --audio-dump/--audio-status reference
 * yields — headless, no SDL, no Android.
 *
 * THE MINI UNITY: the fog_poc.c include prefix (sh1_platform.c ..
 * sh1_audio.c — the exact order the audio TU documents: AFTER
 * sh1_scene.c's sh_b64_decode + sh1_json.c's JValue API, BEFORE the
 * sh1_sh1x_ot.c consumer). glb_open (sh1_scene.c) does the GLB
 * container parse; the engine's own main() is NOT included.
 *
 * Usage: audio_jni_test <room.glb> [--dump FILE SECONDS]
 *   prints the status line + one line per bed row + one per voice:
 *   "voice <i>: frames=R rate=HZ loop=S..E looping=B gain=G pcm-fnv=H"
 * and (with --dump) the deterministic sh1_audio_dump render — the
 * PoC --audio-dump reference (byte-identical cross-twin).
 */

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "sh1_platform.c"
#include "sh1_perf.c"    /* W182: the W181 twin carry brought sh1_scene.c's
                          * W128-F perf instrumentation (sh1_perf_enter/
                          * exit @ glb_open, sh1_scene.c:2541/:2570) — the
                          * mini-unity must carry the perf TU like the real
                          * unity does (fog_poc.c:18, right after the
                          * platform TU); without it the gate's build died
                          * at the implicit declarations */
#include "sh1_json.c"
#include "sh1_inflate.c"
#include "sh1_math.c"
#include "sh1_scene.c"
#include "sh1_audio.c"
#include "sh1_bgm.c"     /* W99-G: sh1_audio.c now references the BGM
                          * sequencer (parse/free/mix) — the mini-unity
                          * carries it like the real unity does */

/* W182: the carried TUs reference the W155 canonical log tier
 * (sh1_log_verbose, declared extern in sh1_log.h; the canonical
 * definition lives in the app TU sh1_main.c:26 — g_verbose's default
 * 0).  The harness's own form: the default tier, never verbose (the
 * gate asserts the DEFAULT output; the riptest legs never pass -v). */
int sh1_log_verbose(void) { return 0; }

/* W182: the app-TU seam the carried sh1_audio.c references (the
 * established cross-TU convention, sh1_audio.c:104/:649; the canonical
 * definition sh1_main.c:244-246 returns the --cutscene-glb dir or
 * NULL).  The harness's own form: no cutscene override — NULL, the
 * engine's default (the gate passes the GLB path directly). */
const char *sh1_main_glb_dir(void) { return NULL; }

/* the FNV-1a digest of a voice's PCM payload — the stable, printable
 * identity of the exact PCM the nativeAudioVoicePcm bridge hands to
 * Kotlin's AudioTrack (a whole-file hash is impractical to eyeball;
 * FNV over the shorts is deterministic everywhere) */
static unsigned long long pcm_fnv(const short *pcm, int frames) {
    unsigned long long h = 1469598103934665603ULL;
    for (int i = 0; i < frames; i++) {
        unsigned v = (unsigned)pcm[i] & 0xFFFFu;
        for (int b = 0; b < 4; b++) {
            h ^= (unsigned long long)((v >> (b * 8)) & 0xFFu);
            h *= 1099511628211ULL;
        }
    }
    return h;
}

int main(int argc, char **argv) {
    if (argc < 2) {
        fprintf(stderr, "usage: %s <room.glb> [--dump FILE SECONDS]\n",
                argv[0]);
        return 2;
    }
    Glb g;
    if (!glb_open(&g, argv[1])) {
        fprintf(stderr, "cannot open GLB %s\n", argv[1]);
        return 2;
    }
    int voices = sh1_audio_parse(g.json);
    /* the engine's own boot block: bed_start with the NO-RAIN boot
     * verdict (the same call nativeAudioBedStart wraps) */
    sh1_audio_bed_start(0);

    char st[192];   /* the desktop convention (sh1_main.c ast[192]); the
                     * W16X-A embed tail pushed the worst case to 140
                     * chars — 128 would cut any embed-tail assert */
    sh1_audio_status(st, (int)sizeof(st));
    printf("%s\n", st);

    /* the row enumeration the nativeAudioBedRow bridge serves: rows in
     * parse order; a row's voices are the CONSECUTIVE global indices
     * starting at the sum of the prior rows' voiceCounts (the append
     * order of sh1_audio_parse) — the mapping the app-side player uses */
    int base = 0, playable = 0;
    for (int i = 0;; i++) {
        const char *sfx;
        int bootPlay, weatherDependent, count;
        if (!sh1_audio_bed_row(i, &sfx, &bootPlay, &weatherDependent,
                               &count))
            break;
        int rowPlayable = bootPlay && !weatherDependent;  /* rain==0 */
        printf("row %d: sfx=%s bootPlay=%d weatherDependent=%d "
               "voiceCount=%d playable=%d voiceFirst=%d\n",
               i, sfx, bootPlay, weatherDependent, count,
               rowPlayable, base);
        if (rowPlayable)
            playable += count;
        for (int k = 0; k < count; k++) {
            int frames, rate, loopStart, loopEnd, looping;
            float gain;
            const short *pcm = sh1_audio_voice_pcm(base + k, &frames,
                                                   &rate, &loopStart,
                                                   &loopEnd, &looping,
                                                   &gain);
            if (!pcm) {
                printf("voice %d: UNAVAILABLE\n", base + k);
                continue;
            }
            printf("voice %d: frames=%d rate=%d loop=%d..%d looping=%d "
                   "gain=%.5f pcm-fnv=%llx\n",
                   base + k, frames, rate, loopStart, loopEnd, looping,
                   (double)gain, pcm_fnv(pcm, frames));
        }
        base += count;
    }
    if (voices != base) {
        fprintf(stderr, "FAIL: voice_count=%d != row-sum=%d\n",
                sh1_audio_voice_count(), base);
        return 1;
    }
    /* the playable law nativeAudioBedStart returns (bootPlay rows,
     * weather-gated; rain==0 here — the sh1_audio_status cross-check) */
    printf("playable=%d\n", playable);
    /* the mute round trip the nativeAudioMute/Muted bridges wrap */
    sh1_audio_mute(1);
    if (!sh1_audio_muted()) {
        fprintf(stderr, "FAIL: mute did not stick\n");
        return 1;
    }
    sh1_audio_mute(0);
    if (sh1_audio_muted()) {
        fprintf(stderr, "FAIL: unmute did not stick\n");
        return 1;
    }
    printf("mute round-trip OK\n");
    /* the deterministic reference render (the PoC --audio-dump): the
     * same mixer the SDL device path uses; byte-identical everywhere */
    if (argc >= 5 && !strcmp(argv[2], "--dump")) {
        double sec = atof(argv[4]);
        int n = sh1_audio_dump(argv[3], (float)sec);
        if (n > 0)
            printf("dumped %d frames (%.2f s)\n", n, n / 44100.0);
        else
            printf("nothing to dump\n");
    }
    sh1_audio_bed_stop();
    sh1_audio_free();
    glb_close(&g);
    return 0;
}
