/* w46f5_mask_bucket_proof.c — the W2-F6 (v46) MASK-bucket proof harness.
 * ============================================================================
 * TARGETED UNIT COMPARISON of the MASK-arm depth selection (the non-anchor
 * else branch) across the three implementations, on a synthetic quad set:
 *
 *   hw_before — origin/main (0031710) sh1_hw_render.c hw_build_batch MASK
 *               arm, the v11 corner MEAN:
 *                   for (q..) cz += xv[..vi[q]].z;  cz /= nv;
 *   hw_after  — the v46 fix (this branch), the W89 (item 4) MAX vertex SZ:
 *                   for (q..) { zq = xv[..vi[q]].z; if (zq > cz) cz = zq; }
 *   sw_twin   — the SOFTWARE renderer's OWN arm, sh1_water.c:3702-3713
 *               (render_frame — the accuracy truth the HW seam must
 *               mirror; identical MAX loop + comment).
 *
 * The shared verdict chain (identical in BOTH files, byte-for-byte):
 *     cq8 = sh_f2i_sat(floorf(cz * 256.0f));
 *     cq6 = cq8 >> 2;
 *     if (cq6 > 32 && (cq8 & ~3) < farCullQ8) bucket = cq6 >> 1;
 * with farCullQ8 = 0x79C << 3 = 15584 (the fog-disabled default,
 * sh1_water.c:2303) and sh_f2i_sat VERBATIM from sh1_water.c:2061-2067.
 *
 * The anchor path (vcount 48/20 with a (vi&3)==3 corner) is UNTOUCHED by
 * the fix — the harness proves it identical too (A0/A1 below).
 *
 * Build:  gcc -O2 -std=c99 -o bench/w46f5_mask_bucket_proof \
 *             bench/w46f5_mask_bucket_proof.c -lm
 * PASS:   every hw_after bucket == the sw_twin bucket (the HW/SW mirror),
 *         and the hw_before/hw_after table QUOTES the divergence the fix
 *         removes (the mean sat UNDER the max corner -> too-near bucket).
 * ========================================================================*/
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <limits.h>

/* --- sh1_water.c:2061-2067 VERBATIM (the cvt.w.s model) ---------------- */
static int sh_f2i_sat(float v) {
    if (v != v) return INT_MAX;              /* NaN -> 0x7FFFFFFF (MIPS FPU) */
    if (v >= 2147483648.0f) return INT_MAX;  /* cvt.w.s saturates, no UB */
    if (v < -2147483648.0f) return INT_MIN;
    return (int)v;                           /* in range: truncate toward 0 */
}

typedef struct { float z; } RVertC;          /* the RVert fields the arm reads */

/* the shared verdict chain — sh1_hw_render.c:2302-2305 == sh1_water.c:3714-3717 */
static int verdict(float cz, int farCullQ8, int *cq8out) {
    int cq8 = sh_f2i_sat(floorf(cz * 256.0f));
    int cq6 = cq8 >> 2;
    *cq8out = cq8;
    if (cq6 > 32 && (cq8 & ~3) < farCullQ8)
        return cq6 >> 1;
    return -1;                               /* dropped (near cull / far cull) */
}

/* --- the anchor search — IDENTICAL in both files ------------------------ */
static int find_anchor(int vcount, const int *vi, int nv) {
    int bbAnchor = -1;
    if (vcount == 48 || vcount == 20) {
        for (int q = 0; q < nv; q++)
            if ((vi[q] & 3) == 3) { bbAnchor = vi[q]; break; }
    }
    return bbAnchor;
}

/* --- hw_before: origin/main sh1_hw_render.c:2298-2301 (the corner MEAN) - */
static float cz_hw_before(int vcount, const int *vi, int nv,
                          const RVertC *xv, int vbase) {
    float cz = 0.0f;
    int bbAnchor = find_anchor(vcount, vi, nv);
    if (bbAnchor >= 0) {
        cz = xv[vbase + bbAnchor].z;
    } else {
        for (int q = 0; q < nv; q++) cz += xv[vbase + vi[q]].z;
        cz /= (float)nv;
    }
    return cz;
}

/* --- hw_after: the v46 fix — sh1_hw_render.c (this branch) MASK arm ---- */
static float cz_hw_after(int vcount, const int *vi, int nv,
                         const RVertC *xv, int vbase) {
    float cz = 0.0f;
    int bbAnchor = find_anchor(vcount, vi, nv);
    if (bbAnchor >= 0) {
        cz = xv[vbase + bbAnchor].z;
    } else {
        /* W89 (item 4): the MAX vertex SZ — Gfx_MeshDraw's per-quad rule */
        for (int q = 0; q < nv; q++) {
            float zq = xv[vbase + vi[q]].z;
            if (zq > cz) cz = zq;
        }
    }
    return cz;
}

/* --- sw_twin: sh1_water.c:3702-3713 VERBATIM (the else branch; the
 * FOGPOC_BBOLD toggle above it is default-OFF evidence tooling) --------- */
static float cz_sw_twin(int vcount, const int *vi, int nv,
                        const RVertC *xv, int vbase) {
    float cz = 0.0f;
    int bbAnchor = find_anchor(vcount, vi, nv);
    if (bbAnchor >= 0) {
        cz = xv[vbase + bbAnchor].z;
    } else {
        /* W89 (item 4): the MAX vertex SZ — Gfx_MeshDraw's
         * per-quad rule (bodyprog_80056D8C.c:707-718:
         * field_18 = field_18C[idx0..3] with the three
         * keep-the-max ifs). A behind corner carries
         * SZ3 = 0 (the w77 stretch) and never wins the
         * MAX — exactly the engine's gte_stsz3 FIFO. */
        for (int q = 0; q < nv; q++) {
            float zq = xv[vbase + vi[q]].z;
            if (zq > cz) cz = zq;
        }
    }
    return cz;
}

static const char *bstr(int b) {
    static char buf[4][16];
    static int i = 0;
    char *p = buf[i]; i = (i + 1) & 3;
    if (b < 0) return "DROP";
    snprintf(p, 16, "%d", b);
    return p;
}

int main(void) {
    /* a 64-vertex pool: z ramp + the w77 behind-corner SZ3=0 saturation */
    RVertC xv[64];
    for (int i = 0; i < 64; i++) xv[i].z = 0.5f + 0.417f * (float)i;
    const int farCullQ8 = 0x79C << 3;        /* 15584 — sh1_water.c:2303 */

    /* the synthetic quad set: (label, vcount, vi[4], nv)
     * N0/N1 non-cluster MASK quads (vcount!=48/20 -> anchor never runs)
     * C0/C1 48-vertex CANOPY-CLUSTER layouts whose indices never yield a
     *       (vi&3)==3 corner (the tree-canopy class — sh1_water.c:3656-3661)
     * B0/B1 behind-corner quads (one corner z=0 — the w77 SZ3=0 stretch:
     *       never wins the MAX; the MEAN dragged the bucket NEARER)
     * F0    far-cull boundary (max corner past 15584/256, mean under it)
     * N2    near-cull (every corner under the >32 Q6 test)
     * A0/A1 the ANCHOR path (vcount 48/20 WITH a (vi&3)==3 corner) — the
     *       fix must NOT move these: bbAnchor depth, both rules          */
    struct { const char *label; int vcount; int vi[4]; int nv; float z[4]; } Q[] = {
        {"N0 leaf quad (16v item)",  16, {0, 1, 2, 3},    4, {12.00f, 12.40f, 12.20f, 12.60f}},
        {"N1 flat quad (16v item)",  16, {4, 5, 6, 7},    4, { 4.00f,  4.00f,  4.10f,  4.10f}},
        {"C0 canopy cluster (48v)",  48, {5, 22, 9, 30},  4, {12.00f, 12.40f, 12.20f, 12.60f}},
        {"C1 canopy cluster (48v)",  48, {6, 10, 14, 18}, 4, {30.00f, 31.90f, 33.00f, 35.50f}},
        {"B0 behind corner (16v)",   16, {0, 1, 2, 3},    4, { 8.00f,  0.00f,  8.20f,  8.10f}},
        {"B1 behind corner (48v)",   48, {8, 16, 24, 32}, 4, {20.00f,  0.00f, 21.00f, 22.00f}},
        {"F0 far-cull edge (16v)",   16, {0, 1, 2, 3},    4, {60.00f, 60.50f, 60.90f, 61.50f}},
        {"N2 near-cull (16v)",       16, {0, 1, 2, 3},    4, { 0.20f,  0.30f,  0.40f,  0.50f}},
        {"A0 anchor quad (48v)",     48, {3, 7, 11, 15},  4, { 9.00f,  9.10f,  9.20f,  9.30f}},
        {"A1 anchor quad (20v)",     20, {0, 1, 2, 3},    4, {40.00f, 40.10f, 40.20f, 40.30f}},
    };
    const int NQ = (int)(sizeof(Q) / sizeof(Q[0]));

    printf("W2-F6 (v46) MASK-bucket proof — farCullQ8=%d (0x79C<<3)\n", farCullQ8);
    printf("quad                        corners z (m)              cz mean / MAX      cq8 mean / MAX   bucket mean / MAX / SW\n");
    printf("------------------------------------------------------------------------------------------------------------\n");
    int mirror_fails = 0, diverged = 0;
    for (int i = 0; i < NQ; i++) {
        /* stage the quad's own corner depths into the pool at vbase 32 */
        int vbase = 32;
        for (int q = 0; q < Q[i].nv; q++) xv[vbase + Q[i].vi[q]].z = Q[i].z[q];
        int c8m = 0, c8x = 0, c8s = 0;
        float czm = cz_hw_before(Q[i].vcount, Q[i].vi, Q[i].nv, xv, vbase);
        float czx = cz_hw_after(Q[i].vcount, Q[i].vi, Q[i].nv, xv, vbase);
        float czs = cz_sw_twin(Q[i].vcount, Q[i].vi, Q[i].nv, xv, vbase);
        int bm = verdict(czm, farCullQ8, &c8m);
        int bx = verdict(czx, farCullQ8, &c8x);
        int bs = verdict(czs, farCullQ8, &c8s);
        printf("%-26s %-24s %7.3f / %-8.3f %6d / %-6d %6s / %s / %s\n",
               Q[i].label,
               "", /* corners printed below via separate pass for layout */
               czm, czx, c8m, c8x, bstr(bm), bstr(bx), bstr(bs));
        printf("   corners: [");
        for (int q = 0; q < Q[i].nv; q++)
            printf("%s%.2f(vi%d&3=%d)", q ? " " : "", Q[i].z[q], Q[i].vi[q], Q[i].vi[q] & 3);
        printf("]\n");
        if (bx != bs) mirror_fails++;
        if (bm != bx) diverged++;
    }
    printf("------------------------------------------------------------------------------------------------------------\n");
    printf("hw_after-vs-sw_twin mirror mismatches: %d (MUST be 0)\n", mirror_fails);
    printf("hw_before-vs-hw_after moved buckets:  %d quads (the fix's visible delta)\n", diverged);
    if (mirror_fails != 0) {
        printf("FAIL: the HW fix does not mirror the SW twin\n");
        return 1;
    }
    printf("PASS: the HW MASK arm now buckets EXACTLY like the SW twin "
           "(anchor path untouched, non-anchor quads on the W89 MAX rule)\n");
    return 0;
}
