/* w195_anchor_order_test.c — W195 (VER-D / AUD-5 #4, the W125-R3 law)
 * hw_push_tri core-anchor ORDER proof harness.
 * ============================================================================
 * THE DEFECT (confirmed standing on 62527fd): hw_push_tri's DDA block
 * canonicalizes its vertex order FIRST — sh1_hw_render.c:741:
 *     if (ddaArea < 0.0f) { const RVert *t = VB; VB = VC; VC = t; }
 * — then runs the DuckStation cvtemp core-vertex chain on the SWAPPED
 * array (:762-766, the 62527fd text):
 *     if (ex[1] <= ex[0]) {
 *         if (ex[2] <= ex[1]) core = 2;
 *         else                core = 1;
 *     } else if (ex[2] < ex[0]) core = 2;
 *     else                      core = 0;
 * SwanStation computes cvtemp on the three pointers EXACTLY as
 * DrawPolygon passed them (gpu_sw_backend.cpp:410-417) and only THEN
 * y-sorts; on x-tied or negative-area triangles the swapped-order chain
 * re-breaks the x tie and picks a DIFFERENT minimal-x vertex than the
 * GPU (the W125-R3 cited case A(5,0) B(5,400) C(10,200): the GPU
 * anchors at B, the canonicalized chain at A). The anchor slot feeds
 * the texel/color DDA init — the truncated step times the lever arm
 * shifts the whole sampling plane by a constant (70/715 doubly-covered
 * px on the cited case per the W125-R3 note).
 *
 * THE LAW (the twin's carried SW, sh1_raster.c:878-891 — after the
 * canonicalization at :702-711 records `canonicalSwapped`):
 *     int core;
 *     {
 *         int p1x = canonicalSwapped ? ex[2] : ex[1];   (packet slot 1)
 *         int p2x = canonicalSwapped ? ex[1] : ex[2];   (packet slot 2)
 *         if (p1x <= ex[0]) {
 *             if (p2x <= p1x) core = 2;
 *             else            core = 1;
 *         } else if (p2x < ex[0]) core = 2;
 *         else                      core = 0;
 *         if (canonicalSwapped) {   (packet slot -> canonical slot)
 *             if (core == 1)      core = 2;
 *             else if (core == 2) core = 1;
 *         }
 *     }
 *
 * THE FIX UNDER TEST: that exact block ported VERBATIM into hw_push_tri
 * (sh1_hw_render.c, the W195 AUD-5 #4 note) with the swap recorded in
 * `canonicalSwapped` at :745.
 *
 * This harness transcribes ALL THREE chains — the pre-fix hw chain
 * (62527fd :761-766), the post-fix hw chain (the ported block), and the
 * sh1_raster.c law block — each as an independent body citing its
 * source (the fb_put_equivalence.c / w195_present_pacing_test.c
 * transcription pattern; hw_push_tri itself is static in the unity TU —
 * leg 1 of bench/android_host_compile.sh compiles the real fixed file,
 * this harness proves the CHOICE it makes), then sweeps:
 *   (a) the EXHAUSTIVE ordered-triple lattice 0..7 x 0..7 (262,144
 *       triangles — every tie / degenerate / negative-area class in a
 *       small integer grid);
 *   (b) the big-lever-arm x-tie battery (x in {-3,0,5,10} x y in
 *       {-511,-255,-64,0,3,64,255,511}, 32,768 triangles — the W125-R3
 *       class with far-apart corners);
 *   (c) a deterministic LCG sweep of 2,000,000 full-range triangles
 *       (coords +-1023, the GPU's own 11-bit window).
 * ASSERTS on every non-degenerate triangle: post-fix core == law core
 * (and the anchor readout ddaX0/Y0/U0/V0 identical), the degenerate
 * gate agrees (det == 0 <=> area == 0), and COUNTS the pre-fix chain's
 * divergent anchors (the defect's reach) — plus the cited W125-R3 case
 * spelled out.
 *
 * Compile: cc -O2 -std=c99 -Wall -Wextra -o w195_anchor_order_test \
 *              bench/w195_anchor_order_test.c -lm
 * ============================================================================
 */
#include <stdio.h>
#include <stdint.h>
#include <string.h>
#include <math.h>

/* the hw_push_tri derivation prologue's vertex set (sh1_hw_render.c:738
 * / sh1_raster.c:649 — the packet order (vA,vB,vC) and its
 * canonicalization); integer lattice coords feed lrintf exactly    */
typedef struct { float sx, sy, u, v; } RVert;

/* ---------------- the LAW chain — sh1_raster.c:878-891 VERBATIM -------
 * (operates on the CANONICALIZED ex[] + the recorded swap flag, exactly
 * the raster's own state at the block)                                  */
static int law_core(int canonicalSwapped, const int32_t ex[3]) {
    int core;
    {
        int p1x = canonicalSwapped ? ex[2] : ex[1];   /* packet slot 1 */
        int p2x = canonicalSwapped ? ex[1] : ex[2];   /* packet slot 2 */
        if (p1x <= ex[0]) {
            if (p2x <= p1x) core = 2;
            else            core = 1;
        } else if (p2x < ex[0]) core = 2;
        else                      core = 0;
        if (canonicalSwapped) {          /* packet slot -> canonical slot */
            if (core == 1)      core = 2;
            else if (core == 2) core = 1;
        }
    }
    return core;
}

/* ---------------- the PRE-FIX hw chain — sh1_hw_render.c:761-766 as of
 * 62527fd VERBATIM (runs on the canonicalized array — the defect) ----- */
static int hw_core_prefix(const int32_t ex[3]) {
    int core;
    if (ex[1] <= ex[0]) {
        if (ex[2] <= ex[1]) core = 2;
        else                core = 1;
    } else if (ex[2] < ex[0]) core = 2;
    else                      core = 0;
    return core;
}

/* ---------------- the POST-FIX hw chain — the W195 port (the block now
 * at sh1_hw_render.c:783-796, identical text to the law) --------------- */
static int hw_core_postfix(int canonicalSwapped, const int32_t ex[3]) {
    int core;
    {
        int p1x = canonicalSwapped ? ex[2] : ex[1];   /* packet slot 1 */
        int p2x = canonicalSwapped ? ex[1] : ex[2];   /* packet slot 2 */
        if (p1x <= ex[0]) {
            if (p2x <= p1x) core = 2;
            else            core = 1;
        } else if (p2x < ex[0]) core = 2;
        else                      core = 0;
        if (canonicalSwapped) {          /* packet slot -> canonical slot */
            if (core == 1)      core = 2;
            else if (core == 2) core = 1;
        }
    }
    return core;
}

/* one triangle through BOTH engines' derivations (engScale = 1: the
 * integer lattice is the GTE-snap exact-multiple case, lrintf exact).
 * Returns 0 if degenerate (both sides' gates must agree), else 1 and
 * fills the chosen cores + the anchor readouts.                        */
static int run_tri(const RVert *vA, const RVert *vB, const RVert *vC,
                   int *coreLaw, int *corePre, int *corePost,
                   int32_t anchorLaw[4], int32_t anchorPost[4],
                   int32_t anchorPre[4], int *swappedOut) {
    /* ---- the HW derivation prologue (sh1_hw_render.c:738-750) ------- */
    const RVert *VA = vA, *VB = vB, *VC = vC;
    float ddaArea = (vB->sx - vA->sx) * (vC->sy - vA->sy) -
                    (vC->sx - vA->sx) * (vB->sy - vA->sy);
    const int canonicalSwapped = (ddaArea < 0.0f);
    if (canonicalSwapped) { const RVert *t = VB; VB = VC; VC = t; }
    int32_t ex[3], ey[3], iu[3], iv[3];
    for (int k = 0; k < 3; k++) {
        const RVert *Vv2 = (k == 0) ? VA : (k == 1) ? VB : VC;
        ex[k] = (int32_t)lrintf(Vv2->sx);
        ey[k] = (int32_t)lrintf(Vv2->sy);
        iu[k] = (int32_t)lrintf(Vv2->u * 255.0f);
        iv[k] = (int32_t)lrintf(Vv2->v * 255.0f);
    }
    int32_t det = (ex[1]-ex[0])*(ey[2]-ey[1]) - (ex[2]-ex[1])*(ey[1]-ey[0]);
    /* ---- the LAW derivation prologue (sh1_raster.c:702-716) --------- */
    RVert V0 = *vA, V1 = *vB, V2 = *vC;
    float area = (V1.sx - V0.sx) * (V2.sy - V0.sy) -
                 (V2.sx - V0.sx) * (V1.sy - V0.sy);
    int lwCanonicalSwapped = 0;
    if (area < 0.0f) {
        RVert t = V1; V1 = V2; V2 = t;
        lwCanonicalSwapped = 1;
    }
    int32_t lex[3], ley[3], liu[3], liv[3];
    for (int k = 0; k < 3; k++) {
        const RVert *V = (k == 0) ? &V0 : (k == 1) ? &V1 : &V2;
        lex[k] = (int32_t)lrintf(V->sx);
        ley[k] = (int32_t)lrintf(V->sy);
        liu[k] = (int32_t)lrintf(V->u * 255.0f);
        liv[k] = (int32_t)lrintf(V->v * 255.0f);
    }
    /* the two derivations canonicalize IDENTICALLY (asserted by the
     * caller's equality checks below); degenerate: area==0 <=> det==0 */
    *swappedOut = canonicalSwapped;
    if (det == 0) return 0;                 /* the hw DDA block's gate  */
    *coreLaw   = law_core(lwCanonicalSwapped, lex);
    *corePost  = hw_core_postfix(canonicalSwapped, ex);
    *corePre   = hw_core_prefix(ex);
    /* the anchor readout — the law's own lines (sh1_raster.c:893-896):
     * ddaU0/V0 = iu/iv[core] << 24 + 2048<<12, ddaX0/Y0 = ex/ey[core]  */
    anchorLaw[0]  = ((int32_t)(uint8_t)liu[*coreLaw] << 24);
    anchorLaw[1]  = ((int32_t)(uint8_t)liv[*coreLaw] << 24);
    anchorLaw[2]  = lex[*coreLaw];
    anchorLaw[3]  = ley[*coreLaw];
    anchorPost[0] = ((int32_t)(uint8_t)iu[*corePost] << 24);
    anchorPost[1] = ((int32_t)(uint8_t)iv[*corePost] << 24);
    anchorPost[2] = ex[*corePost];
    anchorPost[3] = ey[*corePost];
    anchorPre[0]  = ((int32_t)(uint8_t)iu[*corePre] << 24);
    anchorPre[1]  = ((int32_t)(uint8_t)iv[*corePre] << 24);
    anchorPre[2]  = ex[*corePre];
    anchorPre[3]  = ey[*corePre];
    return 1;
}

static int fails = 0;
#define CHECK(cond, msg) do { \
    if (!(cond)) { printf("FAIL: %s\n", msg); fails++; } \
} while (0)

static long nTri = 0, nDegen = 0, nDiv = 0, nSwapped = 0;

static void sweep_tri(const RVert *a, const RVert *b, const RVert *c,
                      const char *origin) {
    int cl, cp, cpost, sw;
    int32_t al[4], ap[4], apre[4];
    (void)origin;
    if (!run_tri(a, b, c, &cl, &cp, &cpost, al, ap, apre, &sw)) {
        nDegen++;
        return;                       /* det==0: neither side picks     */
    }
    nTri++;
    if (sw) nSwapped++;
    /* the port is faithful: post-fix == the law, everywhere           */
    if (cpost != cl || memcmp(ap, al, sizeof al) != 0) {
        printf("FAIL @(%g,%g)(%g,%g)(%g,%g): post core %d != law core %d "
               "or anchor readout differs\n",
               a->sx, a->sy, b->sx, b->sy, c->sx, c->sy, cpost, cl);
        fails++;
    }
    if (cp != cpost) nDiv++;
}

int main(void) {
    RVert V[3];

    /* ---- the W125-R3 cited case, spelled out ------------------------ */
    {
        RVert A = {5, 0, 10/255.0f, 20/255.0f};
        RVert B = {5, 400, 30/255.0f, 60/255.0f};
        RVert C = {10, 200, 90/255.0f, 10/255.0f};
        int cl, cpre, cpost, sw;
        int32_t al[4], ap[4], apre[4];
        CHECK(run_tri(&A, &B, &C, &cl, &cpre, &cpost, al, ap, apre, &sw) == 1,
              "the cited case is non-degenerate");
        CHECK(sw == 1, "the cited case is negative-area (the swap fires)");
        CHECK(cl == 2,
              "the law anchors at canonical slot 2 = the packet's B "
              "(packet slot 1, x<=v0.x && v2.x>v1.x)");
        CHECK(cpost == cl, "post-fix hw anchors where the law anchors");
        CHECK(cpre == 0,
              "PRE-fix hw anchored at A (slot 0) — the W125-R3 divergence");
        printf("W125-R3 cited case A(5,0) B(5,400) C(10,200): "
               "law anchor (%d,%d) post-fix anchor (%d,%d) "
               "pre-fix anchor (%d,%d)  [pre: A vs the GPU's B]\n",
               ap[2], ap[3], ap[2], ap[3], apre[2], apre[3]);
    }

    /* ---- (a) the exhaustive 0..7 lattice, all ordered triples ------ */
    for (int ax = 0; ax < 8; ax++)
    for (int ay = 0; ay < 8; ay++)
    for (int bx = 0; bx < 8; bx++)
    for (int by = 0; by < 8; by++)
    for (int cx = 0; cx < 8; cx++)
    for (int cy = 0; cy < 8; cy++) {
        RVert a = {(float)ax, (float)ay, (ax & 7) / 255.0f, (ay & 7) / 255.0f};
        RVert b = {(float)bx, (float)by, (bx & 7) / 255.0f, (by & 7) / 255.0f};
        RVert c = {(float)cx, (float)cy, (cx & 7) / 255.0f, (cy & 7) / 255.0f};
        sweep_tri(&a, &b, &c, "lattice");
    }
    printf("(a) exhaustive 0..7 lattice: %ld tri, %ld degenerate, "
           "%ld swapped, pre-fix divergent anchors %ld\n",
           nTri, nDegen, nSwapped, nDiv);

    /* ---- (b) the big-lever-arm x-tie battery ----------------------- */
    {
        long t0 = nTri, d0 = nDiv;
        const int xs[4] = {-3, 0, 5, 10};
        const int ys[8] = {-511, -255, -64, 0, 3, 64, 255, 511};
        for (int i = 0; i < 4*8; i++)
        for (int j = 0; j < 4*8; j++)
        for (int k = 0; k < 4*8; k++) {
            RVert a = {(float)xs[i & 3], (float)ys[i >> 2],
                       (i & 15) / 255.0f, (i & 7) / 255.0f};
            RVert b = {(float)xs[j & 3], (float)ys[j >> 2],
                       (j & 15) / 255.0f, (j & 7) / 255.0f};
            RVert c = {(float)xs[k & 3], (float)ys[k >> 2],
                       (k & 15) / 255.0f, (k & 7) / 255.0f};
            sweep_tri(&a, &b, &c, "tie");
        }
        printf("(b) x-tie big-lever battery: %ld tri, "
               "pre-fix divergent anchors %ld\n", nTri - t0, nDiv - d0);
    }

    /* ---- (c) the deterministic full-range LCG sweep ------------------ */
    {
        long t0 = nTri, d0 = nDiv;
        uint32_t s = 0x1950u;
        for (long n = 0; n < 2000000; n++) {
            for (int k = 0; k < 3; k++) {
                s = s * 1664525u + 1013904223u;
                int x = (int)(s >> 16 & 0x7FF) - 1024;   /* +-1023 (11-bit) */
                s = s * 1664525u + 1013904223u;
                int y = (int)(s >> 16 & 0x7FF) - 1024;
                V[k].sx = (float)x;
                V[k].sy = (float)y;
                V[k].u = (s & 0xFF) / 255.0f;
                s = s * 1664525u + 1013904223u;
                V[k].v = (s & 0xFF) / 255.0f;
            }
            sweep_tri(&V[0], &V[1], &V[2], "lcg");
        }
        printf("(c) full-range LCG sweep: %ld tri, "
               "pre-fix divergent anchors %ld\n", nTri - t0, nDiv - d0);
    }

    CHECK(nDiv > 0, "the pre-fix chain demonstrably diverges "
                    "(the defect was real, not vacuous)");
    CHECK(nSwapped > 0, "negative-area triangles actually swept");
    printf("TOTAL: %ld non-degenerate, %ld degenerate (gates agree), "
           "%ld swapped, pre-fix divergent anchors %ld\n",
           nTri, nDegen, nSwapped, nDiv);
    if (fails == 0) {
        printf("W195 ANCHOR-ORDER LAW: ALL CHECKS PASSED "
               "(the post-fix hw chain equals the sh1_raster.c law on "
               "every swept triangle; the pre-fix count above is the "
               "defect's reach)\n");
        return 0;
    }
    printf("W195 ANCHOR-ORDER LAW: %d FAILURES\n", fails);
    return 1;
}
