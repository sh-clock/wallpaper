/* w195_chara_stp_gate_test.c — W195 (VER-D / AUD-5 #2) the chara-STP
 * frame-fallback GATE-PREDICATE proof harness.
 * ============================================================================
 * THE DEFECT (confirmed standing on 62527fd): the W179 chara
 * semi-transparency classes are absent from the HW backends —
 * sh1_hw_render.c:2607-2609's quadPass select tests ONLY
 * waterLive/alphaMode:
 *     const PassMode quadPass = m->waterLive ? RP_SUB_TEX
 *         : ((m->alphaMode == 0) ? RP_OPAQUE
 *            : ((m->alphaMode == 1) ? RP_MASK_TEX : RP_BLEND_TEX));
 * — no sh1_anm_item_transparent / charaStp / charaAbr query anywhere in
 * the file, so a transparent chara (the engine's func_8005AC50 ST-bit
 * path + the TransparentSet(true) CLUT rewrite, or the file-shipped
 * sh1xStp ghost class) renders OPAQUE on the GLES/Vulkan paths.
 *
 * THE FIX UNDER TEST (the queued minimal fix, WORKLOG.md:113-117): the
 * frame-level SW fallback gate — the waterLive/waterAdd pattern at
 * sh1_hw_render.c:909-929 — extended with the chara item loop
 * (sh1_hw_render.c:953-966, the W195 block). hw_build_batch's collect
 * head returns 0 on the first gated material/item and sh1_hw_render
 * (:2828-2832) then runs the WHOLE frame through render_frame, the
 * software twin — the exact class the waterLive/waterAdd gates already
 * established.
 *
 * THE LAW (the twin's carried SW): sh1_water.c:5534-5556 —
 *     PassMode quadPass;
 *     int charaT = sh1_anm_item_transparent(it->vbase);
 *     if (charaT > 0) {
 *         int abr = sh1_anm_item_abr_override(it->vbase);
 *         if (abr < 0) abr = m->charaAbr;
 *         quadPass = (abr == 0) ? RP_AVG_TEX_STP
 *                  : (abr == 2) ? RP_SUB_TEX
 *                  : RP_ADD_TEX_STP;
 *     } else if (charaT < 0 && m->charaStp && m->charaAbr >= 0) {
 *         quadPass = (m->charaAbr == 0) ? RP_AVG_TEX
 *                  : (m->charaAbr == 2) ? RP_SUB_TEX
 *                  : RP_ADD_TEX;
 *     } else { (the waterLive/waterAdd/alphaMode standing chain) }
 * whose ABR arms are the dst-read classes (RP_ADD_TEX_STP/RP_AVG_TEX/
 * RP_AVG_TEX_STP/RP_AVG_TEX/RP_ADD_TEX/RP_SUB_TEX — enum
 * sh1_raster.c:426-427, blend arms :1385/:1466) that neither HW
 * replacer backend implements.
 *
 * This harness is a focused unit-level harness of the gate predicate —
 * the w195_present_pacing_test.c transcription pattern: the gate, the
 * SW law pass-select and the HW pass-select below are VERBATIM
 * transcriptions of the shipped code paths (each block cites its
 * source), run over (a) the named scenario battery and (b) the
 * EXHAUSTIVE flag cross-product. A full end-to-end frame harness needs
 * the Android GLES/EGL backend + a chara GLB corpus (absent on the
 * host); the 4-leg gate (bench/android_host_compile.sh leg 1) compiles
 * the real fixed sh1_hw_render.c in the unity TU.
 *
 * PROVEN:
 *  1. the named chara frames (the ghost class, the TransparentSet(true)
 *     class) took the HW path PRE-fix — hw_quad_pass names RP_OPAQUE
 *     while the law names the ABR class (the opaque-render defect) —
 *     and take the SW path POST-fix;
 *  2. the standing-chain frames (room materials, TransparentSet(false))
 *     keep the HW path under BOTH gates — no over-fallback;
 *  3. the waterLive/waterAdd gates are preserved byte-for-byte
 *     (regression);
 *  4. EXHAUSTIVE (transpState x charaStp x charaAbr x abrOverride x
 *     alphaMode x waterLive x waterAdd, single drawn item):
 *       law names an ABR class  <=>  post-fix gate fires   (exact lift)
 *     and the PRE-fix gate lets exactly the chara-class frames through
 *     (the divergence count — the defect's reach).
 *
 * Compile: cc -O2 -std=c99 -Wall -Wextra -o w195_chara_stp_gate_test \
 *              bench/w195_chara_stp_gate_test.c
 * ============================================================================
 */
#include <stdio.h>
#include <string.h>

/* ---------------- PassMode — sh1_raster.c:426-427 VERBATIM ------------ */
typedef enum { RP_OPAQUE, RP_BLEND_TEX, RP_ADD_TEX, RP_MASK_TEX, RP_SUB_TEX,
               RP_ADD_TEX_STP, RP_AVG_TEX, RP_AVG_TEX_STP } PassMode;

static const char *pass_name(PassMode p) {
    switch (p) {
    case RP_OPAQUE:      return "RP_OPAQUE";
    case RP_BLEND_TEX:   return "RP_BLEND_TEX";
    case RP_ADD_TEX:     return "RP_ADD_TEX";
    case RP_MASK_TEX:    return "RP_MASK_TEX";
    case RP_SUB_TEX:     return "RP_SUB_TEX";
    case RP_ADD_TEX_STP: return "RP_ADD_TEX_STP";
    case RP_AVG_TEX:     return "RP_AVG_TEX";
    case RP_AVG_TEX_STP: return "RP_AVG_TEX_STP";
    }
    return "?";
}

/* the dst-read ABR classes — the set NO HW backend can name (the
 * replacer gap; sh1_hw_render.c:901-903 "Neither HW backend has the
 * dst-read chain")                                              */
static int is_abr_class(PassMode p) {
    return p == RP_ADD_TEX || p == RP_SUB_TEX || p == RP_AVG_TEX ||
           p == RP_ADD_TEX_STP || p == RP_AVG_TEX_STP;
}

/* ---------------- the mini scene (sh1_scene.c's own fields) -----------
 * MaterialInfo: alphaMode/waterLive/waterAdd/charaStp/charaAbr
 * (sh1_scene.c:61-88) — DrawItem: matIdx/vbase/name (sh1_scene.c:92-94) */
typedef struct {
    int alphaMode, waterLive, waterAdd, charaStp, charaAbr;
} MaterialInfo;
typedef struct {
    int matIdx, vbase;
    char name[64];
} DrawItem;
typedef struct {
    MaterialInfo mat[4];
    int matCount;
    DrawItem item[4];
    int itemCount;
} Scene;

/* ---------------- the registered-chara lookup (sh1_anm.c:4217-4260
 * VERBATIM semantics — the vbase-slice owner + g_anmTranspAny) --------- */
enum { ANM_MAX = 2 };
static struct {
    int base, span, transpState, abrOverride;
} g_anmInsts[ANM_MAX];
static int g_anmInstCount;
static int g_anmTranspAny;

static void anm_reset(void) {           /* sh1_anm_transparent_clear */
    g_anmInstCount = 0;
    g_anmTranspAny = 0;
}
static void anm_register(int base, int span, int transpState, int abrOverride) {
    g_anmInsts[g_anmInstCount].base = base;
    g_anmInsts[g_anmInstCount].span = span;
    g_anmInsts[g_anmInstCount].transpState = transpState;
    g_anmInsts[g_anmInstCount].abrOverride = abrOverride;
    g_anmInstCount++;
    /* g_anmTranspAny: raised by transparent_set(state!=0) (sh1_anm.c:4201)
     * or by ANY blend_mode_set (:4214) — transparent_set(0) alone does
     * NOT raise it, and the accessor then answers -1 for every item
     * (the clear's -1, sh1_anm.c:4219-4222)                             */
    if (transpState == 1 || abrOverride != -1) g_anmTranspAny = 1;
}
static int sh1_anm_item_transparent(int vbase) {   /* sh1_anm.c:4233-4244 */
    if (!g_anmTranspAny) return -1;
    for (int k = 0; k < g_anmInstCount; k++) {
        int base = g_anmInsts[k].base, span = g_anmInsts[k].span;
        if (vbase >= base && vbase < base + span)
            return g_anmInsts[k].transpState;
    }
    return -1;
}
static int sh1_anm_item_abr_override(int vbase) {   /* sh1_anm.c:4249-4260 */
    if (!g_anmTranspAny) return -1;
    for (int k = 0; k < g_anmInstCount; k++) {
        int base = g_anmInsts[k].base, span = g_anmInsts[k].span;
        if (vbase >= base && vbase < base + span)
            return g_anmInsts[k].abrOverride;
    }
    return -1;
}

/* ---------------- the SW LAW pass select (sh1_water.c:5534-5556
 * VERBATIM — the reference the gate must equal) ------------------------ */
static PassMode sw_quad_pass(const DrawItem *it, const MaterialInfo *m) {
    PassMode quadPass;
    int charaT = sh1_anm_item_transparent(it->vbase);
    if (charaT > 0) {
        int abr = sh1_anm_item_abr_override(it->vbase);
        if (abr < 0) abr = m->charaAbr;
        quadPass = (abr == 0) ? RP_AVG_TEX_STP
                 : (abr == 2) ? RP_SUB_TEX
                 : RP_ADD_TEX_STP;
    } else if (charaT < 0 && m->charaStp && m->charaAbr >= 0) {
        quadPass = (m->charaAbr == 0) ? RP_AVG_TEX
                 : (m->charaAbr == 2) ? RP_SUB_TEX
                 : RP_ADD_TEX;
    } else {
        quadPass = m->waterLive ? RP_SUB_TEX
            : m->waterAdd ? RP_ADD_TEX
            : ((m->alphaMode == 0) ? RP_OPAQUE
               : ((m->alphaMode == 1) ? RP_MASK_TEX : RP_BLEND_TEX));
    }
    return quadPass;
}

/* ---------------- the HW pass select (sh1_hw_render.c:2607-2609
 * VERBATIM — the defect: no chara arm) --------------------------------- */
static PassMode hw_quad_pass(const MaterialInfo *m) {
    return m->waterLive ? RP_SUB_TEX
        : ((m->alphaMode == 0) ? RP_OPAQUE
           : ((m->alphaMode == 1) ? RP_MASK_TEX : RP_BLEND_TEX));
}

/* ---------------- the collect gate (sh1_hw_render.c:894-966,
 * hw_build_batch's head — VERBATIM semantics of the two forms).
 * returns 1 = the frame falls back to the SW twin (return 0 there) ---- */
static int gate_pre(const Scene *sc) {   /* 62527fd: the water gates only */
    for (int i = 0; i < sc->matCount; i++) {
        if (sc->mat[i].waterLive) return 1;
        if (sc->mat[i].waterAdd) return 1;
    }
    return 0;
}
static int gate_post(const Scene *sc) {  /* W195: + the chara item loop  */
    for (int i = 0; i < sc->matCount; i++) {
        if (sc->mat[i].waterLive) return 1;
        if (sc->mat[i].waterAdd) return 1;
    }
    for (int i = 0; i < sc->itemCount; i++) {
        const DrawItem *it = &sc->item[i];
        const MaterialInfo *cm = (it->matIdx >= 0 && it->matIdx < sc->matCount)
                               ? &sc->mat[it->matIdx] : NULL;
        int charaT = sh1_anm_item_transparent(it->vbase);
        if (charaT > 0 || (charaT < 0 && cm && cm->charaStp && cm->charaAbr >= 0))
            return 1;
    }
    return 0;
}

static int fails = 0;
#define CHECK(cond, msg) do { \
    if (!(cond)) { printf("FAIL: %s\n", msg); fails++; } \
} while (0)

/* one drawn-item frame; reports the path each gate form routes it to */
static void run_scenario(const char *id, int transpState, int abrOverride,
                         int charaStp, int charaAbr, int alphaMode,
                         int waterLive, int waterAdd,
                         int expectPreHw, int expectPostSw,
                         const char *note) {
    Scene sc;
    memset(&sc, 0, sizeof(sc));
    sc.matCount = 1;
    sc.mat[0].alphaMode = alphaMode;
    sc.mat[0].waterLive = waterLive;
    sc.mat[0].waterAdd = waterAdd;
    sc.mat[0].charaStp = charaStp;
    sc.mat[0].charaAbr = charaAbr;
    sc.itemCount = 1;
    sc.item[0].matIdx = 0;
    sc.item[0].vbase = 100;
    strcpy(sc.item[0].name, "CHARA_GHOST");
    anm_reset();
    anm_register(100, 16, transpState, abrOverride);

    int pre = gate_pre(&sc), post = gate_post(&sc);
    PassMode lawP = sw_quad_pass(&sc.item[0], &sc.mat[0]);
    PassMode hwP = hw_quad_pass(&sc.mat[0]);

    printf("%-8s transpState=%2d abrOv=%2d charaStp=%d charaAbr=%2d "
           "alphaMode=%d wl=%d wa=%d | law=%s hw-select=%s | "
           "pre: %s post: %s\n",
           id, transpState, abrOverride, charaStp, charaAbr, alphaMode,
           waterLive, waterAdd, pass_name(lawP), pass_name(hwP),
           pre ? "SW fallback" : "HW path",
           post ? "SW fallback" : "HW path");

    CHECK(pre == expectPreHw,  "pre-fix gate verdict (expected HW path stay)");
    CHECK(post == expectPostSw, "post-fix gate verdict (expected SW fallback)");
    CHECK(is_abr_class(lawP) == post,
          "exactness: post-fix gate fires <=> the law names an ABR class");
    if (post && !pre) {   /* the defect the fix closes */
        CHECK(is_abr_class(lawP) && !is_abr_class(hwP),
              "the routed-away frame: the law names an ABR dst-read class "
              "the HW select cannot");
    }
    if (note && note[0]) printf("         %s\n", note);
}

int main(void) {
    printf("== the named scenario battery (single drawn chara item) ==\n");
    /* S1: a plain opaque room item — the standing chain, no chara flags */
    run_scenario("S1", -1, -1, 0, -1, 0, 0, 0, 0, 0,
                 "room-opaque frame keeps the HW path under both gates");
    /* S2: THE FILE-SHIPPED GHOST CLASS (GhostChildAlessa's TAR.ILM 467/467
     * AB-flagged prims): charaStp + charaAbr extras, TransparentSet never
     * called (charaT = -1). PRE-fix: the HW path — hw_quad_pass names
     * RP_OPAQUE while the law names RP_AVG_TEX (the opaque-render
     * defect). POST-fix: the SW fallback.                            */
    run_scenario("S2", -1, -1, 1, 0, 0, 0, 0, 0, 1,
                 "the ghost class rendered OPAQUE pre-fix; now SW");
    /* S2b: the ghost class with a Subtractive blend mode row */
    run_scenario("S2b", -1, -1, 1, 2, 0, 0, 0, 0, 1,
                 "ghost class, sh1xBlendMode Subtractive");
    /* S3: the RUNTIME TransparentSet(true) chara — the isTransparent prim
     * bit -> the GPU ABE bit, extras absent (charaAbr = -1): the law's
     * CHARA_FILE_INFOS default arm names RP_ADD_TEX_STP.             */
    run_scenario("S3", 1, -1, 0, -1, 0, 0, 0, 0, 1,
                 "runtime transparent chara rendered OPAQUE pre-fix; now SW");
    /* S3b: the MaterialSet ABR-0 override (the forced average) */
    run_scenario("S3b", 1, 0, 0, -1, 0, 0, 0, 0, 1,
                 "runtime transparent + MaterialSet(0) -> RP_AVG_TEX_STP");
    /* S4: TransparentSet(FALSE) — the prims' AB bit AND the CLUT STP
     * bits were cleared (sh1_water.c:5529-5531); the law takes the
     * standing chain (RP_BLEND_TEX) — the HW select names it too, so
     * BOTH gates must keep the HW path (no over-fallback).            */
    run_scenario("S4", 0, -1, 0, -1, 2, 0, 0, 0, 0,
                 "TransparentSet(false) keeps the HW path (no over-fallback)");
    /* S5/S6: the water gates — preserved byte-for-byte (regression)   */
    run_scenario("S5", -1, -1, 0, -1, 0, 1, 0, 1, 1,
                 "waterLive frame still falls back (the standing gate)");
    run_scenario("S6", -1, -1, 0, -1, 0, 0, 1, 1, 1,
                 "waterAdd frame still falls back (the standing gate)");
    /* S7: a MASK billboard — the standing chain, HW-named            */
    run_scenario("S7", -1, -1, 0, -1, 1, 0, 0, 0, 0,
                 "MASK (billboard) frame keeps the HW path");

    printf("\n== the exhaustive flag cross-product (the exactness proof) ==\n");
    /* transpState {-1,0,1} x abrOverride {-1,0,1,2} x charaStp {0,1} x
     * charaAbr {-1,0,1,2} x alphaMode {0,1,2} x waterLive {0,1} x
     * waterAdd {0,1}: the post-fix gate must fire EXACTLY when the SW
     * law's pass is an ABR dst-read class (no under-fallback = no
     * opaque-render residue; no over-fallback = no wasted SW frame). */
    long combos = 0, preDiv = 0, postFires = 0, abrNamed = 0;
    int tsV[3] = {-1, 0, 1}, abV[4] = {-1, 0, 1, 2}, stV[2] = {0, 1},
        caV[4] = {-1, 0, 1, 2}, amV[3] = {0, 1, 2}, wV[2] = {0, 1};
    for (int a = 0; a < 3; a++)
    for (int b = 0; b < 4; b++)
    for (int c = 0; c < 2; c++)
    for (int d = 0; d < 4; d++)
    for (int e = 0; e < 3; e++)
    for (int f = 0; f < 2; f++)
    for (int g = 0; g < 2; g++) {
        Scene sc;
        memset(&sc, 0, sizeof(sc));
        sc.matCount = 1;
        sc.mat[0].alphaMode = amV[e];
        sc.mat[0].waterLive = wV[f];
        sc.mat[0].waterAdd = wV[g];
        sc.mat[0].charaStp = stV[c];
        sc.mat[0].charaAbr = caV[d];
        sc.itemCount = 1;
        sc.item[0].matIdx = 0;
        sc.item[0].vbase = 100;
        strcpy(sc.item[0].name, "X");
        anm_reset();
        anm_register(100, 16, tsV[a], abV[b]);
        int pre = gate_pre(&sc), post = gate_post(&sc);
        PassMode lawP = sw_quad_pass(&sc.item[0], &sc.mat[0]);
        combos++;
        if (post) postFires++;
        if (is_abr_class(lawP)) abrNamed++;
        CHECK(post == is_abr_class(lawP),
              "EXHAUSTIVE: gate fires <=> the law names an ABR class");
        if (is_abr_class(lawP) && !pre) preDiv++;
        if (is_abr_class(lawP) && !pre) {
            /* the defect class the pre-fix gate leaked to the HW path */
            CHECK(!is_abr_class(hw_quad_pass(&sc.mat[0])) ||
                  hw_quad_pass(&sc.mat[0]) != lawP,
                  "the law-named ABR class is not what the HW select names");
        }
    }
    printf("combos=%ld  post-fix gate fires=%ld  law names ABR class=%ld  "
           "PRE-fix leaks (ABR frame routed to HW)=%ld\n",
           combos, postFires, abrNamed, preDiv);
    CHECK(combos == 3L*4*2*4*3*2*2, "cross-product size");
    CHECK(preDiv > 0, "the pre-fix gate demonstrably leaks chara frames "
                      "(the defect was real, not vacuous)");
    CHECK(postFires == abrNamed, "gate fires == law-ABR count");

    if (fails == 0) {
        printf("\nW195 CHARA-STP GATE LAW: ALL CHECKS PASSED "
               "(the queued minimal fix routes every chara ABR frame to "
               "the SW twin; the standing-chain frames keep the HW path; "
               "the water gates are preserved)\n");
        return 0;
    }
    printf("\nW195 CHARA-STP GATE LAW: %d FAILURES\n", fails);
    return 1;
}
