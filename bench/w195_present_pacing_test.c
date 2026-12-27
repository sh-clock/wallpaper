/* w195_present_pacing_test.c — W195 (VER-C / BUG-1) pacing-law proof harness.
 *
 * PROVES: the Android wallpaper twin's sub-15 sampled-presentation regime
 * (v9 F26, sh1_android_glue.c:721-748) keeps its documented contract ONLY
 * when the PRESENT pass rides the same 30 Hz cadence as the skip passes
 * (the W195 fix at the bottom pacing block, sh1_android_glue.c:830-846).
 *
 * The harness is a faithful transcription of the ACTUAL loop logic, run
 * against a virtual wall clock (pass body time modeled as zero — the law
 * under test is the pacing budget itself, not the raster speed):
 *
 *   - live_advance (sh1_preview.c:220-251, the MAP domain the wallpaper
 *     runs): tickPending += dt; the 2-tick V_BLANKS_MAX clamp DROPS the
 *     excess (sh1_preview.c:246-251 — the engine's g_IntervalVBlanks=2
 *     30 Hz grid, decomp game_sys_states.c:90); the fire loop consumes
 *     1 tick or ONE 2-tick stall update (sh1_preview.c:290-291, :339).
 *   - live_pace (sh1_main.c:2053-2062): holds the FULL budget from t0 —
 *     the pass period is exactly the budget.
 *   - the glue pass loop (sh1_android_glue.c:657-846): t0/dt/prev, the
 *     F26 accumulator gate (skip pass -> live_pace(t0, 1/30) + continue;
 *     present pass falls through), and the bottom block, in BOTH laws:
 *       unfixed  live_pace(t0, 1/cap)              (the BUG-1 defect)
 *       fixed    cap<15 -> 30 first (the W195 fix)
 *
 * Measurement windows are aligned to PRESENT-PASS COMPLETIONS (after the
 * bottom block's pace) AND span whole F26-accumulator pattern periods
 * (m passes = cap*m/30 presents, e.g. 15 passes/7 presents at cap 14 —
 * the fire pattern is non-uniform there), so the closed forms hold
 * EXACTLY (no phase transient):
 *   unfixed:  per cycle of k=30/cap passes — wall (k-1)/30 + 1/cap,
 *             world (k+1)/30 (the pass after the present pass consumes
 *             dt=1/cap > 2 ticks and the clamp DROPS the excess) ->
 *             world speed (30+cap)/(60-cap), present rate cap/(2-cap/30)
 *             = 30*cap/(60-cap) — BELOW the promised cap/s.
 *   fixed:    every pass rides the 30 Hz grid — world speed 1.0 and
 *             present rate cap/s EXACTLY (the F26 contract:
 *             sh1_jni.c:287-293, Sh1Native.java:33-36).
 * Regression: cap in {15, 24, 30, 60} — the fix is inert (bit-identical
 *   trajectories under both laws; world speed exactly 1.0, the v8-shipped
 *   rates the F26 comment pins).
 *
 * Compile: cc -O2 -std=c99 -Wall -Wextra -o w195_present_pacing_test \
 *              bench/w195_present_pacing_test.c -lm
 */
#include <stdio.h>
#include <stdlib.h>
#include <math.h>

#define BURN_SECONDS 60.0     /* transient absorption before measuring  */
#define WINDOW_PRESENTS 2000  /* present cycles per measurement window  */

/* ---------------- the transcribed engine state ---------------- */
static double s_clock;       /* virtual wall clock (s)                  */
static double s_prev;        /* the glue loop's `prev`                  */
static double s_tickPending; /* LiveApp.tickPending                     */
static double s_world;       /* engine time actually advanced (s)       */
static long   s_ticks;       /* fired 30 Hz ticks                       */
static double s_skipAcc;     /* and_skip_acc (the F26 accumulator)      */
static long   s_presents;    /* raster+blit passes that reached the blit */

/* live_pace (sh1_main.c:2053-2062): hold the FULL budget from t0 */
static void pace(double t0, double budget) {
    if (budget <= 0.0) return;
    if (s_clock < t0 + budget) s_clock = t0 + budget;
}

/* live_advance, map domain (sh1_preview.c:220-251 + :290-291 + :339) */
static void live_advance(double dt) {
    const double tickDt  = 1.0 / 30.0;
    const double tickCap = 2.0 * tickDt;   /* V_BLANKS_MAX mirror */
    s_tickPending += dt;
    if (s_tickPending > tickCap)           /* the clamp DROPS the excess */
        s_tickPending = tickCap;
    while (s_tickPending >= tickDt - 1e-9) {
        int stall = (s_tickPending >= 2.0 * tickDt - 1e-9);
        double stepT = stall ? 2.0 * tickDt : tickDt;
        s_tickPending -= stepT;
        if (s_tickPending < 0.0) s_tickPending = 0.0;
        s_world += stepT;
        s_ticks++;
    }
}

/* the transcribed Android pass loop (sh1_android_glue.c:657-846), run
 * between two PRESENT-PASS COMPLETIONS separated by whole accumulator
 * pattern periods (patFires presents = the pattern's whole pass span —
 * aligned windows -> the closed forms hold exactly, only float dust
 * remains).
 * fixedLaw=0: the pre-W195 bottom block paces the present pass at 1/cap.
 * fixedLaw=1: the W195 fix — a sub-15 present pass rides the 30 Hz cadence. */
static void run_loop(double userCap, double bootFps, int fixedLaw,
                     int patFires,
                     double *worldS, double *wallS, long *presents) {
    s_clock = 0.0; s_prev = 0.0; s_tickPending = 0.0; s_world = 0.0;
    s_ticks = 0; s_skipAcc = 0.0; s_presents = 0;
    int armed = 0;
    double w0 = 0.0, c0 = 0.0;
    long p0 = 0, target = 0;
    long nPat = WINDOW_PRESENTS / patFires;
    if (nPat < 1) nPat = 1;
    for (;;) {
        double t0 = s_clock;                    /* glue :657 now_sec()    */
        double dt = t0 - s_prev; s_prev = t0;   /* glue :714              */
        live_advance(dt);                       /* glue :718              */
        double cap = userCap;                   /* glue :733-735          */
        if (cap <= 0.0 || (bootFps > 0.0 && cap > bootFps))
            cap = bootFps;
        int present = 1;
        if (cap > 0.0 && cap < 15.0) {           /* glue :736-746 (F26)    */
            s_skipAcc += cap / 30.0;
            present = 0;
            if (s_skipAcc >= 1.0 - 1e-9) {
                s_skipAcc -= 1.0;
                present = 1;
            }
            if (!present) {
                pace(t0, 1.0 / 30.0);           /* the skip-pass 30 Hz pace */
                continue;
            }
        }
        s_presents++;                           /* raster+blit (zero time) */
        if (fixedLaw && cap > 0.0 && cap < 15.0)
            cap = 30.0;                         /* W195: present-pass cadence */
        pace(t0, cap > 0.0 ? 1.0 / cap : 0.0);  /* the bottom block        */
        /* a present pass just completed — the aligned measurement points */
        if (!armed) {
            if (s_clock >= BURN_SECONDS) {
                armed = 1;
                w0 = s_world; c0 = s_clock; p0 = s_presents;
                target = p0 + nPat * patFires;   /* whole patterns */
            }
        } else if (s_presents >= target) {
            *worldS = s_world - w0;
            *wallS  = s_clock - c0;
            *presents = s_presents - p0;
            return;
        }
    }
}

static int failures = 0;

static void check(int cond, const char *what, double got, double want,
                  double tol) {
    if (cond) return;
    failures++;
    printf("  !! FAIL %s: got %.9f want %.9f (tol %.1e)\n", what, got, want, tol);
}

int main(void) {
    /* the sub-15 caps (the BUG-1 regime) + the F26 accumulator's exact
     * pattern period per cap: patFires = presents per whole pattern
     * (cap/30 reduced; cap 14 -> 7 fires per 15 passes — the fire gaps
     * are non-uniform 2,2,...,3, so windows must span whole patterns).
     * 40/3 = the governor's 20*2/3 step (the Java ladder). */
    const double caps[] = { 1.0, 5.0, 10.0, 14.0, 40.0 / 3.0 };
    const int patFires[] = { 1, 1, 1, 7, 4 };   /* presents per pattern */
    const int nc = (int)(sizeof(caps) / sizeof(caps[0]));
    /* the v8-shipped rates — every pass presents; the period is the
     * live_advance tick pattern (15: 1 pass = 2-tick stall; 24: 4 passes
     * = 5 ticks; 30: 1 pass = 1 tick; 60: 2 passes = 1 tick) */
    const double reg[] = { 15.0, 24.0, 30.0, 60.0 };
    const int regFires[] = { 1, 4, 1, 2 };   /* presents per tick pattern */
    const int nr = (int)(sizeof(reg) / sizeof(reg[0]));

    printf("== the sub-15 sampled-presentation regime "
           "(aligned %d-present windows) ==\n", WINDOW_PRESENTS);
    printf("cap      | UNFIXED world-speed  present-rate | "
           "FIXED world-speed  present-rate\n");
    printf("         | (closed form)       (closed form)| "
           "(contract 1.0)  (contract cap)\n");
    for (int i = 0; i < nc; i++) {
        double cap = caps[i];
        double cfSpeed = (30.0 + cap) / (60.0 - cap);   /* BUG-1 arithmetic */
        double cfRate  = 30.0 * cap / (60.0 - cap);     /* = cap/(2-cap/30) */
        double w, t; long p;
        run_loop(cap, 60.0, 0, patFires[i], &w, &t, &p);   /* unfixed law */
        double uSpeed = w / t, uRate = (double)p / t;
        run_loop(cap, 60.0, 1, patFires[i], &w, &t, &p);   /* W195-fixed law */
        double fSpeed = w / t, fRate = (double)p / t;
        printf("%-8.4f | %10.7f (%8.6f) %8.6f (%8.6f) | "
               "%12.9f  %10.7f\n",
               cap, uSpeed, cfSpeed, uRate, cfRate, fSpeed, fRate);
        /* the defect: the unfixed law matches the closed form and is slow */
        check(fabs(uSpeed - cfSpeed) < 1e-9, "unfixed world speed",
              uSpeed, cfSpeed, 1e-9);
        check(fabs(uRate - cfRate) < 1e-9, "unfixed present rate",
              uRate, cfRate, 1e-9);
        check(uSpeed < 0.999, "unfixed law must run slow", uSpeed, 1.0, 0);
        check(uRate < cap * (1.0 - 1e-9), "unfixed present rate below cap/s",
              uRate, cap, 0);
        /* the fix: the F26 contract */
        check(fabs(fSpeed - 1.0) < 1e-9, "fixed world speed", fSpeed, 1.0, 1e-9);
        check(fabs(fRate - cap) < 1e-7, "fixed present rate", fRate, cap, 1e-7);
    }

    printf("== regression: the v8-shipped rates (the fix must be inert) ==\n");
    for (int i = 0; i < nr; i++) {
        double cap = reg[i];
        double wU, tU; long pU;
        double wF, tF; long pF;
        run_loop(cap, 60.0, 0, regFires[i], &wU, &tU, &pU);
        run_loop(cap, 60.0, 1, regFires[i], &wF, &tF, &pF);
        printf("cap %-5.0f | unfixed world-speed %.9f present-rate %8.5f | "
               "fixed world-speed %.9f present-rate %8.5f\n",
               cap, wU / tU, (double)pU / tU, wF / tF, (double)pF / tF);
        check(wU == wF && tU == tF && pU == pF,
              "fix must be bit-identical at cap>=15",
              (double)pU, (double)pF, 0);
        check(fabs(wF / tF - 1.0) < 1e-9, "regression world speed",
              wF / tF, 1.0, 1e-9);
        check(fabs((double)pF / tF - cap) < 1e-7, "regression present rate",
              (double)pF / tF, cap, 1e-7);
    }

    if (failures) {
        printf("\nW195 PACING LAW: %d FAILURE(S)\n", failures);
        return 1;
    }
    printf("\nsub-15 regime: the UNFIXED law matches the closed forms "
           "world=(30+cap)/(60-cap), present=30*cap/(60-cap) "
           "(the 2-tick clamp drops the excess) — BUG-1 CONFIRMED;\n"
           "the W195 fix: world speed exactly 1.0 and present rate exactly "
           "cap/s for every sub-15 cap — the F26 contract HOLDS;\n"
           "cap 15/24/30/60: bit-identical trajectories under both laws "
           "(fix inert).\n");
    printf("W195 PACING LAW: PASS\n");
    return 0;
}
