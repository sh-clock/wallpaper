/* s32_blend_test.c — W173: the DESKTOP PROOF of the S32 gradual blend
 * ============================================================================
 * The contract (the W92-n graft, pre-W143 sh1_billboard.c:692-710, the
 * engine's func_8003F170/func_8003F6F0/func_8003F838 law):
 *   1. arming  sh_env_transition_start(env, A, B) snapshots env1C into
 *      envEC, writes the B targets into env84, arms primType=1;
 *   2. EVERY sh_env_tick while armed blends env1C = blend(envEC, env84,
 *      weight(progress)) — a RAISED-COSINE over ~3 s (the transT/12 ->
 *      Math_Cos quarter-turn, clamped at 1024 = the hold), so the FIRST
 *      post-arm tick is NEAR THE SNAPSHOT, not the target (an instant
 *      swap is the failure mode this guards against);
 *   3. the blend is MONOTONIC toward the target;
 *   4. at completion (weight >= 4096) the slots equal the target and
 *      primType returns to 0 (the engine's own completion);
 *   5. sh_env_reset cancels an in-flight blend (the v43 WA1-1 restart
 *      parity law);
 *   6. sh_env_set_pair cancels too (WorldEnv_PresetsSet writes
 *      progressType = None — the instant-preset-supersedes law).
 * Compiles the REAL unity TU (fog_poc.c) under the Android flag set,
 * exactly like bench/crop_pan_invariance.c — no stub environment math.
 * ========================================================================*/
#include <stdio.h>
#include <string.h>
#include <math.h>

#define main fog_poc_main   /* the unity TU's own main (the crop harness's
                             * established pattern — we keep ours below) */
#include "fog_poc.c"
#undef main

/* ---- the minimal Linux stubs for the Android surface symbols the unity
 * TU references under -D__ANDROID__ (the crop_pan_invariance.c pattern;
 * none of them RUN here — the blend law is pure engine math) ---------- */
#include <stdarg.h>
int ANativeWindow_lock(ANativeWindow *w, ANativeWindow_Buffer *b, void *d) {
    (void)w; (void)b; (void)d; return -1;
}
int ANativeWindow_unlockAndPost(ANativeWindow *w) { (void)w; return 0; }
void ANativeWindow_acquire(ANativeWindow *w) { (void)w; }
void ANativeWindow_release(ANativeWindow *w) { (void)w; }
int __android_log_print(int prio, const char *tag, const char *fmt, ...) {
    /* the glue's printf->ALOGI route sends ALL harness output through
     * here — actually print (the crop harness's own stub law) */
    (void)prio;
    va_list ap;
    va_start(ap, fmt);
    fprintf(stdout, "[%s] ", tag);
    vfprintf(stdout, fmt, ap);
    fprintf(stdout, "\n");
    va_end(ap);
    return 0;
}

static int fails = 0;
#define CHECK(cond, msg) do { \
    if (!(cond)) { printf("FAIL: %s\n", msg); fails++; } \
} while (0)

/* env1C slot 0's fogDistance as the observable (a plain Q12 field the
 * blend drives; the pair uses distinct fog values so the blend is
 * visible) */
static int fog0(const ShEnv *env) { return env->env1C[0].fogDistance; }
static int fog1(const ShEnv *env) { return env->env1C[1].fogDistance; }

int main(void) {
    /* ---- the presets: distinct fog so the blend is observable ---- */
    const ShEffectsInfo *p0 = &SH_MAP_EFFECTS_INFOS[0];
    const ShEffectsInfo *p6 = &SH_MAP_EFFECTS_INFOS[6];
    (void)p0; (void)p6;

    ShEnv env;
    v3 camPos = {0,0,0}; Quat camQ = {0,0,0,4096};
    memset(&env, 0, sizeof(env));
    sh_env_set_pair(&env, 6, 6);            /* the day pair -> env84 */
    int startFog = fog0(&env);

    /* ---- arm a transition to preset 0 ---- */
    sh_env_transition_start(&env, 0, 0);
    CHECK(env.primType == 1, "armed: primType == 1 (PrimitiveType_S32)");
    CHECK(env.envEC[0].fogDistance == startFog,
          "armed: envEC snapshots the pre-transition slot");
    CHECK(env.env84[0].fogDistance != startFog,
          "armed: env84 carries the NEW target (a real change to observe)");

    /* ---- tick 1: the FIRST blended slot must be NEAR THE SNAPSHOT ---- */
    sh_env_tick(&env, SHENV_DT30, camPos, camQ);
    int t1 = fog0(&env);
    int target = env.env84[0].fogDistance;
    CHECK(env.primType == 1, "tick 1: still armed (no instant completion)");
    CHECK(t1 != target,
          "tick 1: NOT the target yet (gradual — the instant-swap regression guard)");
    CHECK(t1 != startFog,
          "tick 1: the blend has begun (not frozen at the snapshot either)");
    {
        int span = target - startFog;
        int gone = t1 - startFog;
        CHECK(gone * 100 < span * 5,
              "tick 1: the raised-cosine starts SLOW (<5% of the span on the first tick)");
    }

    /* ---- the monotonic march to the target ---- */
    int prev = t1, ticks = 1, monoBreaks = 0;
    while (env.primType == 1 && ticks < 400) {
        sh_env_tick(&env, SHENV_DT30, camPos, camQ);
        int now = fog0(&env);
        if (target > startFog ? (now < prev) : (now > prev)) monoBreaks++;
        prev = now;
        ticks++;
    }
    CHECK(monoBreaks == 0, "the blend is monotonic toward the target");
    CHECK(env.primType == 0, "completion: primType returns to 0 (the engine's own law)");
    CHECK(fog0(&env) == target, "completion: the slot equals the target");
    CHECK(ticks > 60 && ticks < 200,
          "completion within the ~3 s window (90 ticks nominal; got the raised-cosine hold)");
    printf("blend: %d -> %d over %d ticks (first tick %d)\n",
           startFog, target, ticks, t1);

    /* ---- the raised-cosine shape: CONVEX — below linear mid-blend ---- */
    {
        ShEnv e2; memset(&e2, 0, sizeof(e2));
        sh_env_set_pair(&e2, 6, 6);
        sh_env_transition_start(&e2, 0, 0);
        int sF = e2.env1C[0].fogDistance, tF = e2.env84[0].fogDistance;
        for (int i = 0; i < 68; i++) sh_env_tick(&e2, SHENV_DT30, camPos, camQ);
        int mid = fog0(&e2);
        int span = tF - sF, gone = mid - sF;
        /* the verbatim law is progress = (1 - cos(angle)) over the
         * quarter turn — CONVEX: slow start, accelerating. At 75% of
         * the time it holds only (1 - cos(67.5 deg)) = 62% of the span,
         * strictly BELOW the 75% linear point. (An instant swap would
         * read 100%; a linear ramp 75%; the raised-cosine ~62%.) */
        CHECK(gone * 100 < span * 75,
              "the raised-cosine holds BELOW linear at 3/4 time (~62% — the convex slow-start)");
        CHECK(gone * 100 > span * 55,
              "and has picked up the acceleration by 3/4 time (>55%)");
        (void)span; (void)gone;
    }

    /* ---- slot 1 blends in lockstep (the pair law) ---- */
    CHECK(abs(fog1(&env) - env.env84[1].fogDistance) == 0,
          "slot 1 completes with its own target");

    /* ---- sh_env_reset cancels an in-flight blend (v43 WA1-1) ---- */
    {
        ShEnv e3; memset(&e3, 0, sizeof(e3));
        sh_env_set_pair(&e3, 6, 6);
        sh_env_transition_start(&e3, 0, 0);
        sh_env_tick(&e3, SHENV_DT30, camPos, camQ);
        CHECK(e3.primType == 1, "in-flight before the reset");
        sh_env_reset(&e3, 0.0);
        CHECK(e3.primType == 0, "sh_env_reset cancels the in-flight blend");
        sh_env_tick(&e3, SHENV_DT30, camPos, camQ);
        CHECK(fog0(&e3) == e3.env84[0].fogDistance,
              "post-reset ticks run the plain-copy law (no stale blend resume)");
    }

    /* ---- sh_env_set_pair cancels too (the instant-preset law) ---- */
    {
        ShEnv e4; memset(&e4, 0, sizeof(e4));
        sh_env_set_pair(&e4, 6, 6);
        sh_env_transition_start(&e4, 0, 0);
        CHECK(e4.primType == 1, "in-flight before the preset set");
        sh_env_set_pair(&e4, 3, 3);       /* an instant preset mid-blend */
        CHECK(e4.primType == 0,
              "sh_env_set_pair cancels the in-flight blend (WorldEnv_PresetsSet)");
        sh_env_tick(&e4, SHENV_DT30, camPos, camQ);
        CHECK(fog0(&e4) == e4.env84[0].fogDistance,
              "the instant preset's slots apply directly (no stale envEC bleed)");
    }

    if (fails == 0) {
        printf("S32 BLEND LAW: ALL CHECKS PASSED "
               "(gradual armed blend, raised-cosine shape, monotonic, "
               "completion, reset + preset cancellation)\n");
        return 0;
    }
    printf("S32 BLEND LAW: %d FAILURES\n", fails);
    return 1;
}
