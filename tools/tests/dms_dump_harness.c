/* ==================================================================== */
/* dms_dump_harness.c — the per-DMS-FILE dump harness (W155 audit).       */
/*                                                                        */
/* Compiles the REAL src/sh1_dms.c (unity-included in the same component  */
/* order as src/fog_poc.c, through sh1_dms.c) and drives its own static   */
/* sampling pipeline — sh1_dms_parse_buf + sh1_dms_dump_csv — directly,   */
/* so any .DMS can be dumped WITHOUT the authored-room GLB corpus (which  */
/* fog_poc's --cutscene path needs to boot a room first).                 */
/*                                                                        */
/* Only the seams sh1_dms.c externs that live in the LATER components     */
/* (sh1_main.c's accessors, sh1_anm.c's animation surface) are stubbed;   */
/* the DMS parse + the whole dms.c:54-323 sampling pipeline are the       */
/* shipped code, unmodified.                                              */
/*                                                                        */
/* The compile emits a handful of "'X' used but never defined" warnings   */
/* for static forward declarations in the EARLY components (sh1_scene.c,  */
/* sh1_sh1x_ot.c, sh1_env.c, sh1_billboard.c, sh1_rain.c) whose bodies     */
/* live in the LATER components the unity TU (src/fog_poc.c) includes but  */
/* this harness does not.  Those statics are never called on this path;    */
/* the warnings are the component-boundary artifact of compiling a prefix  */
/* of the unity include list, not a defect in either.                      */
/*                                                                        */
/* The cutscene CONSUMER does not sample at integer frames — it feeds     */
/* p->timerQ12, which advances per TICK (Event_CutsceneTimerAdvance,      */
/* ~60 Hz), i.e. SUB-FRAME times.  Set FOGPOC_DMS_SUBFRAME=1 to emit the  */
/* half-frame rows (t = frame*4096 + 2048) instead of the integer ones;   */
/* tools/tests/dms_corpus_crosscheck.py validates either set against the  */
/* independent Python re-implementation of dms.c:54-323.                 */
/*                                                                        */
/* usage: dms_dump_harness OUTDIR FILE.DMS...                             */
/*        writes OUTDIR/<BASE>.csv in the exact --cutscene-dump format    */
/*        that tools/tests/dms_crosscheck.py reads.                       */
/* ==================================================================== */
#include "sh1_platform.c"
#include "sh1_perf.c"
#include "sh1_json.c"
#include "sh1_inflate.c"
#include "sh1_math.c"
#include "sh1_scene.c"
#include "sh1_audio.c"
#include "sh1_bgm.c"
#include "sh1_sh1x_ot.c"
#include "sh1_camdat.c"
#include "sh1_camera.c"
#include "sh1_fog.c"
#include "sh1_env.c"
#include "sh1_gte.c"
#include "sh1_billboard.c"
#include "sh1_snow.c"
#include "sh1_rain.c"
#include "sh1_glyph.c"
#include "sh1_mapmsg.c"
#include "sh1_dms.c"

/* ---- the sh1_main.c accessors (sh1_main.c is NOT included here) ------- */
const char *sh1_main_glb_dir(void) { return ""; }
int sh1_log_verbose(void) { return 0; }

/* ---- the sh1_anm.c animation surface (the DMS component's consumers) -- */
void sh1_anm_npc_set_status(const char *charaName, int packedStatus) {
    (void)charaName; (void)packedStatus;
}
const char *sh1_anm_dms_chara_name(const char *dmsName) { return dmsName; }
void sh1_anm_player_set_status(int packedStatus) { (void)packedStatus; }
void sh1_anm_npc_timer_c6(const char *charaName, int32_t c6Q12) {
    (void)charaName; (void)c6Q12;
}
void sh1_anm_timer_c6_clear(void) {}
int sh1_anm_player_playback_end(void) { return 0; }
int sh1_anm_npc_playback_end(const char *charaName) { (void)charaName; return 0; }
int sh1_anm_npc_rebind(const char *from, const char *to) {
    (void)from; (void)to; return 0;
}
void sh1_chara_bind_dms(const Sh1Dms *dms) { (void)dms; }
int sh1_anm_chara_slot_spawn(const char *chara) { (void)chara; return 0; }
void sh1_anm_chara_anim_file_restore(void) {}

/* NOTE: the sh1_audio_* seams the DMS driver fires are already defined by
 * sh1_audio.c (included above) — no stub needed.  They are inert here
 * because the harness never boots a room, so no cutscene driver runs. */

/* ---- the SUB-FRAME dump (the consumer's actual sample times) ---------
 * sh1_dms_dump_csv samples at integer frames only.  The live consumer
 * feeds p->timerQ12 (a per-TICK time, ~60 Hz), so the half-frame rows are
 * what the render path actually consumes.  These samplers are static in
 * sh1_dms.c, but this TU #includes it, so they are in scope here.  The
 * row format is byte-identical to sh1_dms_dump_csv's so one cross-check
 * validates both sets. */
static int subframe_dump_csv(const Sh1Dms *d, const char *path) {
    FILE *fp = fopen(path, "w");
    if (!fp) return 0;
    fprintf(fp, "# DMS %s — %d segments, %d playback frames (%.2f s @30), "
            "origin (%.2f,%.2f,%.2f) m engine Y-down (SUBFRAME)\n",
            d->path, d->segCount, d->totalFrames, d->totalFrames / 30.0,
            d->origin[0] / 256.0, d->origin[1] / 256.0, d->origin[2] / 256.0);
    fprintf(fp, "frame,time_s,cam_px,cam_py,cam_pz,cam_lx,cam_ly,cam_lz,"
                "projDist,fovDeg,actor,ax,ay,az,arx_deg,ary_deg,arz_deg\n");
    for (int32_t frame = 0; frame < d->totalFrames; frame++) {
        int32_t t = DMS_Q12(frame) + 2048;   /* the half-frame time */
        int32_t pos[3], look[3];
        int32_t proj = dms_camera_targets_get(pos, look, t, d);
        for (int a = 0; a < d->charaCount; a++) {
            int32_t cp[3], cr[3];
            dms_character_transform_get_by_idx(cp, cr, a, t, d);
            fprintf(fp, "%d,%.6f,%.6f,%.6f,%.6f,%.6f,%.6f,%.6f,%d,%.4f,%s,"
                        "%.6f,%.6f,%.6f,%.4f,%.4f,%.4f\n",
                    frame, (frame + 0.5) / 30.0,
                    pos[0] / 4096.0, pos[1] / 4096.0, pos[2] / 4096.0,
                    look[0] / 4096.0, look[1] / 4096.0, look[2] / 4096.0,
                    proj,
                    proj > 0 ? 2.0 * atan(112.0 / (double)proj) * 180.0 / M_PI
                             : 53.1301,
                    d->charas[a].name,
                    cp[0] / 4096.0, cp[1] / 4096.0, cp[2] / 4096.0,
                    cr[0] * 360.0 / 4096.0, cr[1] * 360.0 / 4096.0,
                    cr[2] * 360.0 / 4096.0);
        }
    }
    fclose(fp);
    return 1;
}

int main(int argc, char **argv) {
    if (argc < 3) {
        fprintf(stderr, "usage: %s OUTDIR FILE.DMS...\n", argv[0]);
        return 2;
    }
    const char *outdir = argv[1];
    int ok = 0, bad = 0;
    for (int a = 2; a < argc; a++) {
        const char *path = argv[a];
        FILE *f = fopen(path, "rb");
        if (!f) { fprintf(stderr, "cannot open %s\n", path); bad++; continue; }
        fseek(f, 0, SEEK_END);
        long sz = ftell(f);
        fseek(f, 0, SEEK_SET);
        uint8_t *buf = (uint8_t *)malloc(sz > 0 ? (size_t)sz : 1);
        if (!buf || fread(buf, 1, (size_t)sz, f) != (size_t)sz) {
            fprintf(stderr, "short read %s\n", path);
            fclose(f); free(buf); bad++; continue;
        }
        fclose(f);
        Sh1Dms d;
        if (!sh1_dms_parse_buf(&d, buf, (size_t)sz, path)) { bad++; continue; }
        char out[700];
        const char *base = strrchr(path, '/');
        base = base ? base + 1 : path;
        snprintf(out, sizeof(out), "%s/%s", outdir, base);
        char *dot = strrchr(out, '.');
        if (dot) *dot = 0;
        size_t n = strlen(out);
        snprintf(out + n, sizeof(out) - n, ".csv");
        int wrote = getenv("FOGPOC_DMS_SUBFRAME")
                  ? subframe_dump_csv(&d, out)
                  : sh1_dms_dump_csv(&d, out);
        if (wrote) ok++; else bad++;
        sh1_dms_free(&d);
    }
    fprintf(stderr, "dms_dump_harness: %d dumped, %d failed\n", ok, bad);
    return bad ? 1 : 0;
}
