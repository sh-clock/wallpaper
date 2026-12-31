/* sh1_hw_render.c — v9.9 hardware backends: the render_frame substitution.
 * ============================================================================
 * INCLUDED INTO the engine's translation unit (fog_poc.c) — see the
 * `#ifdef SH1_HW_RENDER` include gate at the end of sh1_main.c
 * (fog_poc.c's last include, so effectively the TU's end). It has
 * direct access to the engine's static types/functions, exactly like the
 * v9.8 desktop PoC harness (audit/v9_8/harness/gles) which proved this
 * architecture: PSNR 43.85..50.26 dB / 98.94..99.20% bit-exact / SSIM
 * 0.995+ vs the byte-frozen software rasterizer, with the GTE vertex
 * snap bit-identical by construction and the dither table verbatim.
 *
 * ARCHITECTURE (locked in the Phase G worklog entry, Task ID 12):
 *   The GPU replaces ONLY the MESH-QUAD RASTERIZATION of render_frame.
 *   The OT walk, transforms, GTE snap, culls and quad pairing are the
 *   engine's own code walked VERBATIM (copied line-for-line from
 *   render_frame with raster_tri() redirected to the GPU batch and the
 *   snow/rain sprite entries DEFERRED). The GPU renders the batch to an
 *   offscreen FBO (MRT: RGBA8 color + R32F flake-occlusion z — written
 *   only by OPAQUE non-hole fragments, exactly raster_tri's
 *   `if (pass == RP_OPAQUE) fb->z[pi] = z`), then READS BACK into
 *   fb->rgb/fb->z, and the engine's own CPU tail runs VERBATIM: the
 *   deferred sprite blits (in their OT order — the W89 form: no
 *   per-pixel z-gates, the walk's OT order alone occludes them), the
 *   WorldGfx_2dEffectsDraw brightness overlay, g_dbgFrame.
 *   Presentation (live_draw_overlay -> fb_to_argb -> and_blit) is the
 *   engine's untouched code in every backend.
 *
 * KNOWN DIVERGENCE CLASSES (both MEASURED by the v9.9 desktop harness,
 * not assumed): (1) the GL/Vulkan fill-rule residue (the CPU rasterizer
 * double-covers shared edges; a fixed-function GPU cannot); (2) sprite
 * z-ordering (the W89 form): the deferred CPU blits composite over ALL
 * GPU-batched quads (the readback happens after the whole batch)
 * instead of only the farther ones — a deferred entry paints over the
 * NEARER OT entries (incl. later STP/BLEND quads) the engine's
 * far->near walk would have drawn AFTER it, i.e. over it. Bounded to
 * sprite-covered pixels. (The pre-W89 text — "the blits test the FINAL
 * z instead of z-as-of-sprite-OT-position" — described the retired
 * depthM/fb->z per-pixel gates; W89 removed them.)
 * (A former undisclosed third class — the DDA anchor KX/KY int32
 * pre-quantization, which drifted the DDA up to 0.078 engine px at
 * fractional-scale resolutions — was CLOSED by the v45 audit H-1 fix:
 * hw_push_tri now passes the factor's float bits and the shaders
 * multiply in float, matching raster_tri's single-truncation math.)
 * W87-I CLOSED a FOURTH class (the fused fog-veil composite): the shaders
 * now carry the engine's V45 C2-1 TWO-PRIM form — F5 and V5 each through
 * their own dither-LUT pass, then min(31, F5+V5) — pixel-math-verified
 * equal to raster_tri over all (F8,V8,D) inputs (the old fused form was
 * up to +2/31 per channel brighter on 278380 of 1114112 combos).
 * STILL OPEN (W87-I, documented — NOT fixable in the replacer
 * architecture): (4) the W79 veil-over-holes: raster_tri's `ta == 0`
 * arm writes the fog G4's veil over the CURRENT framebuffer (dst =
 * min(31, B5+V5), an ABR-1 dst-read — sh1_raster.c:642-674); the GPU
 * replacer `discard`s hole texels (the color attachment keeps the
 * background) and has no dst-read chain (the same class as the
 * waterLive/waterAdd frame fallbacks, but those bail the frame while
 * this residue is bounded to hole texels of fogged STP materials —
 * e.g. THRF9FD's THR0004F/THR7201* fence/leaf _STP meshes). GLES
 * framebuffer-fetch / Vulkan input attachments would be needed; both
 * are non-portable extensions, so the divergence stays documented.
 *
 * The wobble (GTE snap) stays CPU-side in the shared transform —
 * bit-identical in ALL backends by construction (the user's explicit
 * bar for shipping the hardware path). The dither tables are the
 * SWANSTATION-VERBATIM GLSL/SPIR-V blocks (sh1_hw_shaders.h).
 * ============================================================================
 */
#ifndef SH1_HW_RENDER_C
#define SH1_HW_RENDER_C

#ifdef SH1_HW_RENDER

#include <EGL/egl.h>
#include <EGL/eglext.h>
#ifndef EGL_PLATFORM_SURFACELESS_MESA
#define EGL_PLATFORM_SURFACELESS_MESA 0x31DD
#endif
/* fog_poc.c defines the GLTF component-type constants with GL_ names
 * (lines ~1186: GL_FLOAT/GL_UNSIGNED_INT/GL_UNSIGNED_SHORT, values
 * 5126/5125/5123); the GLES headers define the IDENTICAL values — drop
 * ours first so the include is clean (the values match, no semantic
 * change: 0x1406==5126, 0x1405==5125, 0x1403==5123).                    */
#undef GL_FLOAT
#undef GL_UNSIGNED_INT
#undef GL_UNSIGNED_SHORT
/* W97: sh1_scene.c's GLTF component types gained GL_UNSIGNED_BYTE 5121
 * (the spec's JOINTS_0 VEC4/UBYTE) — same rule, identical value
 * (0x1401==5121), drop ours before the GLES include.                   */
#undef GL_UNSIGNED_BYTE
#include <GLES3/gl32.h>
#include <stdlib.h>
#include <string.h>

#include "sh1_hw_types.h"
#include "sh1_hw_shaders.h"

#ifdef __ANDROID__
#include <android/log.h>
#define HWLOGI(...) __android_log_print(ANDROID_LOG_INFO,  "sh1-hw", __VA_ARGS__)
#define HWLOGE(...) __android_log_print(ANDROID_LOG_ERROR, "sh1-hw", __VA_ARGS__)
#else
#define HWLOGI(...) printf("[sh1-hw] " __VA_ARGS__), printf("\n")
#define HWLOGE(...) fprintf(stderr, "[sh1-hw ERR] " __VA_ARGS__), fprintf(stderr, "\n")
#endif

/* ==========================================================================
 * the batch + the deferred sprite list
 * ========================================================================*/
HwBatch g_hwBatch;

typedef struct {
    int kind;              /* 1 snow, 2/4 rain streak/drip, 3 splash,
                            * 5 TV paint quad (tri0 = g_hwTvq index),
                            * 6 water ring/glint (v43, tri0 = g_fxPrims
                            * index), 7 fire quad (W77 — fdraw),
                            * 8/9 the W89 water-FX quads (tri0 = the
                            * g_fxWater / g_fxSheet entry index)      */
    int tri0;              /* kind 5: the tvq[] index (SW: post[bi].tri0);
                            * kinds 6/8/9: the engine-global pool index */
    SnowFlakeDraw fd;
    RainFlakeDraw rfd;
    FireDraw fdraw;        /* W77: kind 7 (the SW PostEnt.fdraw twin)   */
} HwSprite;

/* WA2-3 seam: the batch-owned TV paint quad copy — the SW's tvq[24] is
 * stack-local to render_frame; the HW kind-5 blit is deferred to
 * hw_replay_sprites (after the GPU readback), so the quads must outlive
 * hw_build_batch. Filled by sh_tvpaint_collect each frame (24 max, the
 * engine's per-anim TV_MAX_QUADS class; g_hwNTvq == 0 when the GLB has
 * no tvPaint extras or dbgItem >= 0).                                */
static TvQuad g_hwTvq[24];
static int g_hwNTvq;

static HwSprite *g_hwSprites = NULL;
static size_t g_hwNSprite = 0, g_hwCapSprite = 0;

static void hw_batch_reset(void) {
    g_hwBatch.nVert = g_hwBatch.nInst = 0;
    g_hwBatch.nZVert = g_hwBatch.nZInst = 0;
    g_hwNSprite = 0;
}

static int hw_batch_reserve(size_t nTri) {
    if (g_hwBatch.capVert < nTri * 3) {
        size_t cap = nTri * 3 + 4096;
        HwVert *v = (HwVert *)realloc(g_hwBatch.verts, cap * sizeof(HwVert));
        if (!v) return 0;
        g_hwBatch.verts = v; g_hwBatch.capVert = cap;
    }
    if (g_hwBatch.capInst < nTri * 3) {
        /* the per-triangle instance record is REPLICATED 3x (one copy per
         * vertex) so a plain glDrawArrays over the triangle soup works —
         * glDrawArraysInstanced would repeat the FIRST 3 vertices for
         * every instance, which is NOT the batch's layout. Vulkan gets
         * the IDENTICAL layout (two vertex-rate bindings, no instancing) */
        size_t cap = nTri * 3 + 3072;
        HwInst *i = (HwInst *)realloc(g_hwBatch.insts, cap * sizeof(HwInst));
        if (!i) return 0;
        g_hwBatch.insts = i; g_hwBatch.capInst = cap;
        HwVert *zv = (HwVert *)realloc(g_hwBatch.zverts, cap * sizeof(HwVert));
        if (!zv) return 0;
        g_hwBatch.zverts = zv; g_hwBatch.capZVert = cap;
        HwInst *zi = (HwInst *)realloc(g_hwBatch.zinsts, cap * sizeof(HwInst));
        if (!zi) return 0;
        g_hwBatch.zinsts = zi; g_hwBatch.capZInst = cap;
    }
    return 1;
}

static void hw_batch_free(void) {
    free(g_hwBatch.verts);  free(g_hwBatch.insts);
    free(g_hwBatch.zverts); free(g_hwBatch.zinsts);
    free(g_hwSprites);
    memset(&g_hwBatch, 0, sizeof(g_hwBatch));
    g_hwSprites = NULL; g_hwNSprite = g_hwCapSprite = 0;
}

static int hw_sprite_push(int kind, const SnowFlakeDraw *fd,
                          const RainFlakeDraw *rfd, int tri0) {
    if (g_hwNSprite >= g_hwCapSprite) {
        size_t cap = g_hwCapSprite ? g_hwCapSprite * 2 : 1024;
        HwSprite *s = (HwSprite *)realloc(g_hwSprites,
                                          cap * sizeof(HwSprite));
        if (!s) return 0;
        g_hwSprites = s; g_hwCapSprite = cap;
    }
    HwSprite *s = &g_hwSprites[g_hwNSprite++];
    memset(s, 0, sizeof(*s));
    s->kind = kind;
    s->tri0 = tri0;
    if (fd) s->fd = *fd;
    if (rfd) s->rfd = *rfd;
    return 1;
}

/* W77: the kind-7 fire quad — the engine's own fire_blit_quad is a CPU
 * raster (the SW OT walk's kind-7 arm), DEFERRED to hw_replay_sprites
 * exactly like the weather sprites/TV quads; the FireDraw rides the
 * sprite record (hw_sprite_push's signature stays the weather twin's). */
static int hw_fire_push(const FireDraw *fd) {
    if (g_hwNSprite >= g_hwCapSprite) {
        size_t cap = g_hwCapSprite ? g_hwCapSprite * 2 : 1024;
        HwSprite *s = (HwSprite *)realloc(g_hwSprites,
                                          cap * sizeof(HwSprite));
        if (!s) return 0;
        g_hwSprites = s; g_hwCapSprite = cap;
    }
    HwSprite *s = &g_hwSprites[g_hwNSprite++];
    memset(s, 0, sizeof(*s));
    s->kind = 7;
    s->tri0 = -1;
    s->fdraw = *fd;
    return 1;
}

/* ==========================================================================
 * the GLES backend (EGL pbuffer context + offscreen FBO; NO window surface
 * — presentation stays the engine's own CPU blit in every backend)
 * ========================================================================*/
static EGLDisplay g_gl_dpy = EGL_NO_DISPLAY;
static EGLContext g_gl_ctx = EGL_NO_CONTEXT;
static EGLSurface g_gl_surf = EGL_NO_SURFACE;
static int g_gl_ready = 0;          /* context + FBO fully operational     */
static int g_gl_failed = 0;         /* init failed once — stay on software */
static GLuint g_gl_prog = 0;
static GLuint g_gl_vao = 0;
static GLuint g_gl_vbo = 0, g_gl_ibo = 0;       /* color-pass buffers      */
static GLuint g_gl_zvbo = 0, g_gl_zibo = 0;     /* z-pass buffers          */
static GLuint g_gl_fbo = 0;
static GLuint g_gl_coltex = 0, g_gl_ztex = 0;
static GLuint g_gl_texarr = 0;
static int g_gl_layers = 0, g_gl_maxW = 0, g_gl_maxH = 0;
/* glColorMaski: absent from the NDK's API-23 libGLESv3 stub (link-time),
 * present in every ES 3.0 driver — resolve it through eglGetProcAddress
 * (which Android defines to return core functions too). NULL -> the MRT
 * write-mask split is unavailable -> fall back to software.            */
static void (*p_glColorMaski)(GLuint, GLboolean, GLboolean, GLboolean,
                              GLboolean) = NULL;

/* forward: gles_hw_init's failure paths reuse the full teardown below */
static void gles_hw_shutdown(void);

/* v48 WAN-2: the init-failure teardown. Every gles_hw_init failure path
 * AFTER eglInitialize used to just set g_gl_failed=1 and return 0,
 * LEAKING the initialized EGL display, the context, the pbuffer surface
 * and any created GL objects. Nothing else ever released them: the
 * gles_hw_shutdown callers (sh1_hw_shutdown / sh1_hw_set_backend) only
 * run while backend==1 with g_sh1_hw_inited set — a failed init clears
 * neither (sh1_hw_render falls straight back to software), and
 * g_gl_failed short-circuits every retry (gles_hw_init's first guard).
 * Run the existing full teardown here instead — it re-asserts the
 * context where one exists (so the glDelete* calls land), deletes the
 * GL objects (every id is still zero-guarded on the early paths),
 * releases the binding and destroys surface/context/display, then
 * resets every id — and re-latch g_gl_failed afterwards (the teardown
 * resets it: init failed once, stay on software).                        */
static int gles_hw_init_fail(void) {
    gles_hw_shutdown();
    g_gl_failed = 1;
    return 0;
}

static int gles_check(const char *what) {
    GLenum e = glGetError();
    if (e != GL_NO_ERROR) {
        HWLOGE("GLES: %s -> GL error 0x%x", what, (unsigned)e);
        return 0;
    }
    return 1;
}

static GLuint gles_compile(GLenum type, const char *src) {
    GLuint sh = glCreateShader(type);
    glShaderSource(sh, 1, &src, NULL);
    glCompileShader(sh);
    GLint ok = 0;
    glGetShaderiv(sh, GL_COMPILE_STATUS, &ok);
    if (!ok) {
        char log[2048];
        GLsizei n = 0;
        log[0] = 0;
        glGetShaderInfoLog(sh, sizeof(log) - 1, &n, log);
        HWLOGE("shader compile FAILED (%s)", type == GL_VERTEX_SHADER ? "vs" : "fs");
        HWLOGE("%s", log);
        glDeleteShader(sh);
        return 0;
    }
    return sh;
}

/* attribute binding helpers — the z pass and the color pass draw from
 * DIFFERENT vertex/instance buffers, so the attribute pointers must be
 * re-pointed between the two draws (both stay in the ONE VAO)          */
static void gles_bind_attrs(GLuint vertBuf, GLuint instBuf) {
    glBindBuffer(GL_ARRAY_BUFFER, vertBuf);
    glVertexAttribPointer(0, 2, GL_FLOAT, GL_FALSE, sizeof(HwVert),
                          (const void *)offsetof(HwVert, sx));
    glVertexAttribPointer(1, 2, GL_FLOAT, GL_FALSE, sizeof(HwVert),
                          (const void *)offsetof(HwVert, u));
    glVertexAttribPointer(2, 3, GL_FLOAT, GL_FALSE, sizeof(HwVert),
                          (const void *)offsetof(HwVert, vr));
    glVertexAttribPointer(3, 3, GL_FLOAT, GL_FALSE, sizeof(HwVert),
                          (const void *)offsetof(HwVert, orr));
    glVertexAttribPointer(4, 1, GL_FLOAT, GL_FALSE, sizeof(HwVert),
                          (const void *)offsetof(HwVert, z));
    glBindBuffer(GL_ARRAY_BUFFER, instBuf);
    glVertexAttribIPointer(5, 4, GL_UNSIGNED_INT, sizeof(HwInst),
                           (const void *)offsetof(HwInst, ddaU0));
    glVertexAttribIPointer(6, 2, GL_UNSIGNED_INT, sizeof(HwInst),
                           (const void *)offsetof(HwInst, ddaDvdx));
    glVertexAttribIPointer(7, 4, GL_INT, sizeof(HwInst),
                           (const void *)offsetof(HwInst, ddaX0));
    glVertexAttribIPointer(8, 2, GL_INT, sizeof(HwInst),
                           (const void *)offsetof(HwInst, texW));
    glVertexAttribIPointer(9, 4, GL_INT, sizeof(HwInst),
                           (const void *)offsetof(HwInst, flags));
}

static int gles_hw_init(int w, int h, const Scene *sc) {
    if (g_gl_failed) return 0;
    if (g_gl_ready) return 1;

    /* --- EGL context (pbuffer — desktop surfaceless-Mesa or Android) ---
     * eglGetPlatformDisplay is absent from the NDK's API-23 libEGL stub
     * (arrived with API 24): compile it only where the NDK symbol exists
     * (__ANDROID_API__ — the desktop harness defines only __ANDROID__);
     * Android always uses the default display anyway (the FBO is the
     * real render target — the pbuffer only anchors makeCurrent).      */
    EGLDisplay dpy = EGL_NO_DISPLAY;
#if !defined(__ANDROID_API__) || __ANDROID_API__ >= 24
    dpy = eglGetPlatformDisplay(EGL_PLATFORM_SURFACELESS_MESA,
                                (EGLNativeDisplayType)NULL, NULL);
#endif
    if (dpy == EGL_NO_DISPLAY)
        dpy = eglGetDisplay(EGL_DEFAULT_DISPLAY);
    if (dpy == EGL_NO_DISPLAY || !eglInitialize(dpy, NULL, NULL)) {
        HWLOGE("EGL: no display");
        g_gl_failed = 1;
        return 0;
    }
    g_gl_dpy = dpy;
    eglBindAPI(EGL_OPENGL_ES_API);
    EGLint cfgAttribs[] = {
        EGL_SURFACE_TYPE, EGL_PBUFFER_BIT,
        EGL_RENDERABLE_TYPE, EGL_OPENGL_ES3_BIT,
        EGL_RED_SIZE, 8, EGL_GREEN_SIZE, 8, EGL_BLUE_SIZE, 8,
        EGL_NONE
    };
    EGLConfig cfg = NULL;
    EGLint n = 0;
    if (!eglChooseConfig(dpy, cfgAttribs, &cfg, 1, &n) || n < 1) {
        HWLOGE("EGL: no ES3 pbuffer config");
        return gles_hw_init_fail();
    }
    EGLint ctxAttribs[] = {EGL_CONTEXT_CLIENT_VERSION, 3, EGL_NONE};
    g_gl_ctx = eglCreateContext(dpy, cfg, EGL_NO_CONTEXT, ctxAttribs);
    if (g_gl_ctx == EGL_NO_CONTEXT) {
        HWLOGE("EGL: ES3 context failed");
        return gles_hw_init_fail();
    }
    EGLint pbAttribs[] = {EGL_WIDTH, w, EGL_HEIGHT, h, EGL_NONE};
    g_gl_surf = eglCreatePbufferSurface(dpy, cfg, pbAttribs);
    if (g_gl_surf == EGL_NO_SURFACE) {
        HWLOGE("EGL: pbuffer failed");
        return gles_hw_init_fail();
    }
    if (!eglMakeCurrent(dpy, g_gl_surf, g_gl_surf, g_gl_ctx)) {
        HWLOGE("EGL: makeCurrent failed");
        return gles_hw_init_fail();
    }
    p_glColorMaski = (void (*)(GLuint, GLboolean, GLboolean, GLboolean,
                                GLboolean))eglGetProcAddress("glColorMaski");
    if (!p_glColorMaski) {
        HWLOGE("GLES: glColorMaski unavailable — staying on software");
        return gles_hw_init_fail();
    }
    HWLOGI("GLES backend: %s | %s | %s",
           (const char *)glGetString(GL_VENDOR),
           (const char *)glGetString(GL_RENDERER),
           (const char *)glGetString(GL_VERSION));

    /* --- program ------------------------------------------------------- */
    GLuint vs = gles_compile(GL_VERTEX_SHADER, HW_VS_MESH_GLES);
    GLuint fs = gles_compile(GL_FRAGMENT_SHADER, HW_FS_MESH_GLES);
    if (!vs || !fs) return gles_hw_init_fail();
    g_gl_prog = glCreateProgram();
    glAttachShader(g_gl_prog, vs);
    glAttachShader(g_gl_prog, fs);
    glLinkProgram(g_gl_prog);
    glDeleteShader(vs);
    glDeleteShader(fs);
    GLint ok = 0;
    glGetProgramiv(g_gl_prog, GL_LINK_STATUS, &ok);
    if (!ok) {
        char log[2048]; log[0] = 0;
        glGetProgramInfoLog(g_gl_prog, sizeof(log) - 1, NULL, log);
        HWLOGE("program link FAILED: %s", log);
        return gles_hw_init_fail();
    }
    glUseProgram(g_gl_prog);
    GLint un_fbSize = glGetUniformLocation(g_gl_prog, "u_fbSize");
    glUniform2f(un_fbSize, (float)w, (float)h);
    GLint un_sd = glGetUniformLocation(g_gl_prog, "u_scaled_dithering");
    glUniform1ui(un_sd, 1u);         /* dither grid at output res */
    GLint un_tc = glGetUniformLocation(g_gl_prog, "u_true_color");
    glUniform1ui(un_tc, getenv("HW_DEBUG_SHADER") ? 7u : 0u);  /* 7 = the
        debug early-out (flags as colors); normally the 15-bit path */

    /* --- VAO: attributes 0-4 per-vertex; 5-9 carry the per-triangle
     * HwInst record — but ALL TEN are bound at VERTEX rate (plain
     * glVertexAttribPointer/IPointer — no glVertexAttribDivisor call
     * exists in this file: the record is REPLICATED 3x, one copy per
     * triangle vertex, so a plain glDrawArrays renders the batch — see
     * hw_batch_reserve's replication note + hw_push_tri's 3x store;
     * Vulkan mirrors it with two VERTEX_RATE bindings) ---------------- */
    glGenVertexArrays(1, &g_gl_vao);
    glBindVertexArray(g_gl_vao);
    glGenBuffers(1, &g_gl_vbo);
    glGenBuffers(1, &g_gl_ibo);
    glGenBuffers(1, &g_gl_zvbo);
    glGenBuffers(1, &g_gl_zibo);
    gles_bind_attrs(g_gl_vbo, g_gl_ibo);
    for (int loc = 0; loc <= 9; loc++) glEnableVertexAttribArray(loc);
    glDisable(GL_DEPTH_TEST);
    glDisable(GL_BLEND);
    glDisable(GL_CULL_FACE);      /* raster_tri accepts both windings */
    glViewport(0, 0, w, h);

    /* --- offscreen MRT FBO: RGBA8 color + R32F z ----------------------- */
    glGenFramebuffers(1, &g_gl_fbo);
    glGenTextures(1, &g_gl_coltex);
    glGenTextures(1, &g_gl_ztex);
    glBindTexture(GL_TEXTURE_2D, g_gl_coltex);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, w, h, 0, GL_RGBA,
                 GL_UNSIGNED_BYTE, NULL);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
    glBindTexture(GL_TEXTURE_2D, g_gl_ztex);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_R32F, w, h, 0, GL_RED,
                 GL_FLOAT, NULL);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
    glBindFramebuffer(GL_FRAMEBUFFER, g_gl_fbo);
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0,
                           GL_TEXTURE_2D, g_gl_coltex, 0);
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT1,
                           GL_TEXTURE_2D, g_gl_ztex, 0);
    const GLenum bufs[2] = {GL_COLOR_ATTACHMENT0, GL_COLOR_ATTACHMENT1};
    glDrawBuffers(2, bufs);
    GLenum fbSt = glCheckFramebufferStatus(GL_FRAMEBUFFER);
    if (fbSt != GL_FRAMEBUFFER_COMPLETE) {
        HWLOGE("GLES: MRT FBO incomplete: status 0x%x (R32F render target "
               "needs EXT_color_buffer_float) — staying on the software "
               "renderer", (unsigned)fbSt);
        glBindFramebuffer(GL_FRAMEBUFFER, 0);
        return gles_hw_init_fail();
    }
    if (!gles_check("setup")) return gles_hw_init_fail();

    /* --- the scene texture array (padded layers; wrap is in-shader) ----- */
    g_gl_layers = sc->texCount > 0 ? sc->texCount : 1;
    g_gl_maxW = 1; g_gl_maxH = 1;
    for (int i = 0; i < sc->texCount; i++) {
        if (sc->tex[i].w > g_gl_maxW) g_gl_maxW = sc->tex[i].w;
        if (sc->tex[i].h > g_gl_maxH) g_gl_maxH = sc->tex[i].h;
    }
    if (g_gl_maxW > 2048) g_gl_maxW = 2048;
    if (g_gl_maxH > 2048) g_gl_maxH = 2048;
    glGenTextures(1, &g_gl_texarr);
    glActiveTexture(GL_TEXTURE0);
    glBindTexture(GL_TEXTURE_2D_ARRAY, g_gl_texarr);
    glTexImage3D(GL_TEXTURE_2D_ARRAY, 0, GL_RGBA8, g_gl_maxW, g_gl_maxH,
                 g_gl_layers, 0, GL_RGBA, GL_UNSIGNED_BYTE, NULL);
    for (int i = 0; i < sc->texCount; i++) {
        const TexInfo *t = &sc->tex[i];
        /* >2048 (or empty) layers are SKIPPED silently — the SW path
         * (tex_sample) has no size limit, so such a texture would render
         * in software yet vanish here (the layer stays zero = alpha-0
         * discard by the shader's hole rule). PS1 texture pages are
         * <=256x256, so the real corpus never hits this; the Vulkan
         * backend skips identically (sh1_hw_vk.cpp). */
        if (t->w <= 0 || t->h <= 0 || t->w > 2048 || t->h > 2048) continue;
        glTexSubImage3D(GL_TEXTURE_2D_ARRAY, 0, 0, 0, i, t->w, t->h, 1,
                        GL_RGBA, GL_UNSIGNED_BYTE, sc->texBlob + t->off);
    }
    glTexParameteri(GL_TEXTURE_2D_ARRAY, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D_ARRAY, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D_ARRAY, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D_ARRAY, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
    if (!gles_check("texture array")) return gles_hw_init_fail();
    HWLOGI("GLES: texture array %dx%d x %d layers (FBO %dx%d MRT RGBA8+R32F)",
           g_gl_maxW, g_gl_maxH, g_gl_layers, w, h);
    g_gl_ready = 1;
    return 1;
}

static void gles_hw_shutdown(void) {
    if (g_gl_dpy != EGL_NO_DISPLAY && g_gl_ctx != EGL_NO_CONTEXT)
        eglMakeCurrent(g_gl_dpy, g_gl_surf, g_gl_surf, g_gl_ctx);
    if (g_gl_prog) glDeleteProgram(g_gl_prog);
    if (g_gl_vao) glDeleteVertexArrays(1, &g_gl_vao);
    if (g_gl_vbo) glDeleteBuffers(1, &g_gl_vbo);
    if (g_gl_ibo) glDeleteBuffers(1, &g_gl_ibo);
    if (g_gl_zvbo) glDeleteBuffers(1, &g_gl_zvbo);
    if (g_gl_zibo) glDeleteBuffers(1, &g_gl_zibo);
    if (g_gl_fbo) glDeleteFramebuffers(1, &g_gl_fbo);
    if (g_gl_coltex) glDeleteTextures(1, &g_gl_coltex);
    if (g_gl_ztex) glDeleteTextures(1, &g_gl_ztex);
    if (g_gl_texarr) glDeleteTextures(1, &g_gl_texarr);
    if (g_gl_dpy != EGL_NO_DISPLAY) {
        /* v48 WAN-2: release the thread's context binding BEFORE the
         * destroys — the EGL contract DEFERS the actual deletion of a
         * CURRENT context/surface until it is no longer bound. The
         * engine thread keeps running after an init-failure teardown
         * (it falls back to the software renderer), so without this
         * release the driver would hold the pbuffer/context alive for
         * the rest of the process. Legal no-op when nothing is bound. */
        eglMakeCurrent(g_gl_dpy, EGL_NO_SURFACE, EGL_NO_SURFACE,
                       EGL_NO_CONTEXT);
        if (g_gl_surf != EGL_NO_SURFACE) eglDestroySurface(g_gl_dpy, g_gl_surf);
        if (g_gl_ctx != EGL_NO_CONTEXT) eglDestroyContext(g_gl_dpy, g_gl_ctx);
        eglTerminate(g_gl_dpy);
    }
    g_gl_prog = 0; g_gl_vao = 0; g_gl_vbo = g_gl_ibo = 0;
    g_gl_zvbo = g_gl_zibo = 0; g_gl_fbo = 0;
    g_gl_coltex = g_gl_ztex = g_gl_texarr = 0;
    g_gl_surf = EGL_NO_SURFACE; g_gl_ctx = EGL_NO_CONTEXT;
    g_gl_dpy = EGL_NO_DISPLAY;
    g_gl_ready = 0; g_gl_failed = 0;
}

/* the frame draw: z-pass (opaque instances, attachment 0 masked off) then
 * color pass (all instances, attachment 1 masked off), then the readback.
 * GL's framebuffer origin is bottom-left; both readbacks are row-flipped
 * into the engine's top-left layout (the v9.8 harness's proven flip).    */
static int gles_hw_render(Frame *fb, const Renderer *R) {
    const int w = fb->w, h = fb->h;
    const size_t nAll = g_hwBatch.nInst, nZ = g_hwBatch.nZInst;
    uint8_t cr = R->fogEnabled ? R->fog->fogColor[0] : 16;
    uint8_t cg = R->fogEnabled ? R->fog->fogColor[1] : 16;
    uint8_t cb = R->fogEnabled ? R->fog->fogColor[2] : 16;

    glBindFramebuffer(GL_FRAMEBUFFER, g_gl_fbo);
    glViewport(0, 0, w, h);
    glUseProgram(g_gl_prog);
    glActiveTexture(GL_TEXTURE0);
    glBindTexture(GL_TEXTURE_2D_ARRAY, g_gl_texarr);

    /* clear BOTH attachments (masks fully on — clear respects masks) */
    p_glColorMaski(0, GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE);
    p_glColorMaski(1, GL_TRUE, GL_FALSE, GL_FALSE, GL_FALSE);
    const GLfloat colClear[4] = {cr / 255.0f, cg / 255.0f, cb / 255.0f, 1.0f};
    const GLfloat zClear[4] = {1e30f, 0.0f, 0.0f, 0.0f};
    glClearBufferfv(GL_COLOR, 0, colClear);
    glClearBufferfv(GL_COLOR, 1, zClear);

    /* ---- z pass: OPAQUE instances only; color masked off -------------- */
    if (nZ > 0) {
        p_glColorMaski(0, GL_FALSE, GL_FALSE, GL_FALSE, GL_FALSE);
        glBindBuffer(GL_ARRAY_BUFFER, g_gl_zvbo);
        glBufferData(GL_ARRAY_BUFFER,
                     (GLsizeiptr)(sizeof(HwVert) * g_hwBatch.nZVert),
                     g_hwBatch.zverts, GL_STREAM_DRAW);
        glBindBuffer(GL_ARRAY_BUFFER, g_gl_zibo);
        glBufferData(GL_ARRAY_BUFFER,
                     (GLsizeiptr)(sizeof(HwInst) * g_hwBatch.nZVert),
                     g_hwBatch.zinsts, GL_STREAM_DRAW);
        gles_bind_attrs(g_gl_zvbo, g_gl_zibo);
        glDrawArrays(GL_TRIANGLES, 0, (GLsizei)g_hwBatch.nZVert);
    }

    /* ---- color pass: ALL instances in OT order; z masked off ---------- */
    p_glColorMaski(0, GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE);
    p_glColorMaski(1, GL_FALSE, GL_FALSE, GL_FALSE, GL_FALSE);
    if (nAll > 0) {
        glBindBuffer(GL_ARRAY_BUFFER, g_gl_vbo);
        glBufferData(GL_ARRAY_BUFFER,
                     (GLsizeiptr)(sizeof(HwVert) * g_hwBatch.nVert),
                     g_hwBatch.verts, GL_STREAM_DRAW);
        glBindBuffer(GL_ARRAY_BUFFER, g_gl_ibo);
        glBufferData(GL_ARRAY_BUFFER,
                     (GLsizeiptr)(sizeof(HwInst) * g_hwBatch.nVert),
                     g_hwBatch.insts, GL_STREAM_DRAW);
        gles_bind_attrs(g_gl_vbo, g_gl_ibo);
        glDrawArrays(GL_TRIANGLES, 0, (GLsizei)g_hwBatch.nVert);
    }

    if (getenv("HW_DEBUG_COLOR")) {
        /* probe the color attachment right after the color-pass draw */
        glReadBuffer(GL_COLOR_ATTACHMENT0);
        uint8_t probe[16 * 4];
        glReadPixels(120, 100, 4, 4, GL_RGBA, GL_UNSIGNED_BYTE, probe);
        HWLOGI("color probe @120,100: %d %d %d / %d %d %d / %d %d %d",
               probe[0], probe[1], probe[2], probe[4], probe[5], probe[6],
               probe[8], probe[9], probe[10]);
        GLint db0 = -1, db1 = -1;
        glGetIntegerv(GL_DRAW_BUFFER0, &db0);
        glGetIntegerv(GL_DRAW_BUFFER1, &db1);
        HWLOGI("draw buffers: 0=0x%x 1=0x%x (ATTACHMENT0=0x8CE0)", db0, db1);
        GLint vp[4] = {0, 0, 0, 0};
        glGetIntegerv(GL_VIEWPORT, vp);
        HWLOGI("viewport: %d %d %d %d", vp[0], vp[1], vp[2], vp[3]);
    }
    /* ---- readback ------------------------------------------------------ */
    glPixelStorei(GL_PACK_ALIGNMENT, 1);
    glReadBuffer(GL_COLOR_ATTACHMENT0);
    {
        uint8_t *rgba = (uint8_t *)malloc((size_t)w * h * 4);
        if (!rgba) return 0;
        glReadPixels(0, 0, w, h, GL_RGBA, GL_UNSIGNED_BYTE, rgba);
        for (int y = 0; y < h; y++) {
            uint8_t *dst = fb->rgb + (size_t)(h - 1 - y) * w * 3;
            const uint8_t *src = rgba + (size_t)y * w * 4;
            for (int x = 0; x < w; x++) {
                dst[x * 3] = src[x * 4];
                dst[x * 3 + 1] = src[x * 4 + 1];
                dst[x * 3 + 2] = src[x * 4 + 2];
            }
        }
        free(rgba);
    }
    {
        /* R32F: query the implementation read format (RED/FLOAT expected;
         * RGBA/FLOAT tolerated — .r extracted)                              */
        glReadBuffer(GL_COLOR_ATTACHMENT1);
        GLint fmt = 0, type = 0;
        glGetIntegerv(GL_IMPLEMENTATION_COLOR_READ_FORMAT, &fmt);
        glGetIntegerv(GL_IMPLEMENTATION_COLOR_READ_TYPE, &type);
        if (fmt == GL_RED && type == GL_FLOAT) {
            float *zimg = (float *)malloc((size_t)w * h * sizeof(float));
            if (!zimg) return 0;
            glReadPixels(0, 0, w, h, GL_RED, GL_FLOAT, zimg);
            for (int y = 0; y < h; y++)
                memcpy(fb->z + (size_t)(h - 1 - y) * w,
                       zimg + (size_t)y * w, (size_t)w * sizeof(float));
            free(zimg);
        } else if (fmt == GL_RGBA && type == GL_FLOAT) {
            GLfloat *tmp = (GLfloat *)malloc((size_t)w * h * 4 * sizeof(GLfloat));
            if (!tmp) return 0;
            glReadPixels(0, 0, w, h, GL_RGBA, GL_FLOAT, tmp);
            for (int y = 0; y < h; y++) {
                float *dst = fb->z + (size_t)(h - 1 - y) * w;
                const GLfloat *src = tmp + (size_t)y * w * 4;
                for (int x = 0; x < w; x++) dst[x] = src[x * 4];
            }
            free(tmp);
        } else {
            HWLOGE("GLES: unsupported z readback (fmt 0x%x type 0x%x)",
                   (unsigned)fmt, (unsigned)type);
            return 0;
        }
    }
    if (!gles_check("frame")) return 0;
    return 1;
}

/* ==========================================================================
 * hw_push_tri — the raster_tri() REDIRECT target. Derives the SAME
 * DuckStation UV DDA parameters raster_tri derives (the derivation block
 * is copied verbatim from raster_tri's prologue — identical to the v9.8
 * harness's gles_push_tri).
 * ========================================================================*/
static void hw_push_tri(const RVert *vA, const RVert *vB, const RVert *vC,
                        int tw, int th, PassMode pass, const RenderOpts *opts,
                        int quantize, int dither, float engScaleX,
                        float engScaleY, int texIdx) {
    if ((size_t)g_hwBatch.nInst + 1 > g_hwBatch.capInst ||
        (size_t)g_hwBatch.nVert + 3 > g_hwBatch.capVert)
        return;                              /* reserve covers real counts */
    /* w77 — THE GPU PRIMITIVE SIZE LIMITS, the raster_tri twin's CPU-side
     * verdict (gpu_sw_backend.cpp:452-455: any pairwise |dx| >= 1024 or a
     * top-to-bottom span >= 512 ENGINE px -> the polygon is NOT drawn).
     * The no-near-clip stretch (transform_item2) feeds exactly this class
     * of saturated-corner polygons, so the GPU backend must drop them the
     * same way or it paints a stretched wall the console shows nothing of.
     * Pairwise spans are order-independent, so the raw corner order serves
     * (raster_tri runs the same test on its CCW-canonicalized corners).   */
    {
        float sX = engScaleX > 1e-6f ? engScaleX : 1.0f;
        float sY = engScaleY > 1e-6f ? engScaleY : 1.0f;
        float ex0 = vA->sx / sX, ex1 = vB->sx / sX, ex2 = vC->sx / sX;
        float eyTop = fminf(vA->sy, fminf(vB->sy, vC->sy)) / sY;
        float eyBot = fmaxf(vA->sy, fmaxf(vB->sy, vC->sy)) / sY;
        if (fabsf(ex1 - ex0) >= (float)GPU_MAX_PRIMITIVE_WIDTH ||
            fabsf(ex2 - ex1) >= (float)GPU_MAX_PRIMITIVE_WIDTH ||
            fabsf(ex2 - ex0) >= (float)GPU_MAX_PRIMITIVE_WIDTH ||
            (eyBot - eyTop) >= (float)GPU_MAX_PRIMITIVE_HEIGHT)
            return;
    }
    HwVert *Vv[3];
    Vv[0] = &g_hwBatch.verts[g_hwBatch.nVert];
    Vv[1] = &g_hwBatch.verts[g_hwBatch.nVert + 1];
    Vv[2] = &g_hwBatch.verts[g_hwBatch.nVert + 2];
    const RVert *V[3] = {vA, vB, vC};
    /* w77 (the raster_tri z substitution twin): a behind-camera corner
     * carries the GTE's saturated SZ3 = 0 (transform_item2) — the z pass
     * interpolates the corner z into fb->z (the flake-occlusion reference),
     * so the stretched part must not dip to 0 (it would occlude every flake
     * in front of the wall): the saturated corner takes the triangle's FRONT
     * depth, the quad's MAX-vertex bucket the engine orders it by.       */
    {
        float zmax = fmaxf(V[0]->z, fmaxf(V[1]->z, V[2]->z));
        if (V[0]->z <= 0.0f) Vv[0]->z = zmax; else Vv[0]->z = V[0]->z;
        if (V[1]->z <= 0.0f) Vv[1]->z = zmax; else Vv[1]->z = V[1]->z;
        if (V[2]->z <= 0.0f) Vv[2]->z = zmax; else Vv[2]->z = V[2]->z;
    }
    for (int k = 0; k < 3; k++) {
        Vv[k]->sx = V[k]->sx;
        Vv[k]->sy = V[k]->sy;
        Vv[k]->u = V[k]->u;
        Vv[k]->v = V[k]->v;
        Vv[k]->vr = (float)V[k]->vcol[0];
        Vv[k]->vg = (float)V[k]->vcol[1];
        Vv[k]->vb = (float)V[k]->vcol[2];
        Vv[k]->orr = (float)V[k]->ocol[0];
        Vv[k]->og = (float)V[k]->ocol[1];
        Vv[k]->ob = (float)V[k]->ocol[2];
    }
    HwInst instTmp;
    memset(&instTmp, 0, sizeof(instTmp));
    HwInst *in = &instTmp;
    in->flags = (dither ? 1 : 0) | (quantize ? 2 : 0);
    in->persp = opts->linear ? 1 : 0;
    in->texW = tw;
    in->texH = th;
    in->layer = texIdx;
    /* ---- the raster_tri DDA derivation, VERBATIM ----------------------- */
    int persp = opts->linear;
    if (!persp && tw > 0 && th > 0 && tw <= 256 && th <= 256 &&
        engScaleX > 0.5f && engScaleY > 0.5f) {
        /* raster_tri canonicalizes to CCW in screen space before the DDA
         * derivation (sh1_raster.c:536-541) and anchors the UV DDA at the
         * x-MINIMUM core vertex (sh1_raster.c:682-692; DuckStation's own
         * cvtemp chain, gpu_sw_backend.cpp:409-447 + :486-492). The old HW
         * block anchored at raw index 0 (vA) — a stale pre-#435 copy whose
         * truncated-slope * lever-arm offset moves sampled texels by up to
         * ~0.24 texel on a 1000-px span. The emitted geometry is unchanged;
         * only the derivation's vertex order/anchor is canonicalized. */
        const RVert *VA = vA, *VB = vB, *VC = vC;
        float ddaArea = (vB->sx - vA->sx) * (vC->sy - vA->sy) -
                        (vC->sx - vA->sx) * (vB->sy - vA->sy);
        /* W195 (AUD-5 #4, W125-R3): remember the canonicalization swap —
         * the core-vertex chain below must see the PACKET order
         * (vA,vB,vC), which this swap exchanges (the SW twin's own note,
         * sh1_raster.c:704-711).                                          */
        const int canonicalSwapped = (ddaArea < 0.0f);
        if (canonicalSwapped) { const RVert *t = VB; VB = VC; VC = t; }
        int32_t ex[3], ey[3], iu[3], iv[3];
        for (int k = 0; k < 3; k++) {
            const RVert *Vv2 = (k == 0) ? VA : (k == 1) ? VB : VC;
            ex[k] = (int32_t)lrintf(Vv2->sx / engScaleX);
            ey[k] = (int32_t)lrintf(Vv2->sy / engScaleY);
            iu[k] = (int32_t)lrintf(Vv2->u * (float)tw);
            iv[k] = (int32_t)lrintf(Vv2->v * (float)th);
        }
        int32_t det = (ex[1]-ex[0])*(ey[2]-ey[1]) - (ex[2]-ex[1])*(ey[1]-ey[0]);
        if (det != 0) {
            int32_t det_ux = (ex[1]-ex[0])*(iu[2]-iu[1]) - (ex[2]-ex[1])*(iu[1]-iu[0]);
            int32_t det_uy = (iu[1]-iu[0])*(ey[2]-ey[1]) - (iu[2]-iu[1])*(ey[1]-ey[0]);
            int32_t det_vx = (ex[1]-ex[0])*(iv[2]-iv[1]) - (ex[2]-ex[1])*(iv[1]-iv[0]);
            int32_t det_vy = (iv[1]-iv[0])*(ey[2]-ey[1]) - (iv[2]-iv[1])*(ey[1]-ey[0]);
            in->ddaDudx = (uint32_t)(int32_t)((int64_t)det_uy * 4096 / det) << 12;
            in->ddaDudy = (uint32_t)(int32_t)((int64_t)det_ux * 4096 / det) << 12;
            in->ddaDvdx = (uint32_t)(int32_t)((int64_t)det_vy * 4096 / det) << 12;
            in->ddaDvdy = (uint32_t)(int32_t)((int64_t)det_vx * 4096 / det) << 12;
            /* W195 (AUD-5 #4, W125-R3): the x-MINIMUM core vertex — the
             * cvtemp chain runs on the PACKET order (vA,vB,vC), NOT on
             * the canonicalized (VA,VB,VC) this block arrays: SwanStation
             * computes cvtemp on the three pointers EXACTLY as DrawPolygon
             * passed them (gpu_sw_backend.cpp:410-417) and only THEN
             * y-sorts, the swap network permuting the cvtemp bits so the
             * tracked x-minimum vertex — the PACKET order's tie-break —
             * survives. Run on the swapped order it re-breaks the x ties:
             * with A(5,0) B(5,400) C(10,200) (negative area) the GPU
             * anchors at B (packet slot 1: v1.x<=v0.x && v2.x>v1.x) while
             * the canonicalized chain (A,C,B) anchored at A — the
             * truncated step times the lever arm then shifts the whole
             * sampling plane by a CONSTANT (the W125-R3 note: 70/715
             * doubly-covered px of the cited case sample a shifted texel).
             * Ported VERBATIM from the SW law (sh1_raster.c:878-891):
             * evaluate the chain on the packet order's x's (mapped through
             * the swap) and map the chosen slot back — the anchor slot
             * feeds ddaU0/V0/X0/Y0 below.                                */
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
            in->ddaU0 = ((uint32_t)(uint8_t)iu[core] << 24) + (2048u << 12);
            in->ddaV0 = ((uint32_t)(uint8_t)iv[core] << 24) + (2048u << 12);
            in->ddaX0 = (int32_t)((int64_t)ex[core] << 12);
            in->ddaY0 = (int32_t)((int64_t)ey[core] << 12);
            /* v45 audit H-1: raster_tri keeps ddaKX/KY as DOUBLES
             * (fog_poc.c:7724-7725) and truncates ONCE per pixel,
             * (int64_t)(x * ddaKX). The old (int32_t) cast here pre-
             * quantized the factor (4096/1.5 = 2730.666.. -> 2730) and
             * the residue grew linearly from the anchor vertex: up to
             * 319 Q12 units (0.078 engine px) at the 480x336 ladder
             * entry, 0 at the integral scales. The anchor's int slots
             * now carry the FLOAT BITS of the exact engine factor
             * (4096.0 / (double)engScale, narrowed to float); the
             * shaders multiply in float and truncate once — the
             * engine's own arithmetic (integral scales: the factor is
             * an exact power of two, so those modes stay bit-identical;
             * fractional scales: within 1 Q12 unit of the engine's
             * double evaluation everywhere).                              */
            {
                float kxF = (float)(4096.0 / (double)engScaleX);
                float kyF = (float)(4096.0 / (double)engScaleY);
                memcpy(&in->ddaKX, &kxF, sizeof kxF);
                memcpy(&in->ddaKY, &kyF, sizeof kyF);
            }
            in->useDDA = 1;
        }
    }
    /* the instance record is REPLICATED 3x into the vertex-rate buffer
     * (one copy per vertex — integer attributes are flat-interpolated from
     * the PROVOKING vertex, so every copy must carry the full record)   */
    g_hwBatch.insts[g_hwBatch.nVert] = instTmp;
    g_hwBatch.insts[g_hwBatch.nVert + 1] = instTmp;
    g_hwBatch.insts[g_hwBatch.nVert + 2] = instTmp;
    g_hwBatch.nVert += 3;
    g_hwBatch.nInst += 1;
    /* the z pass takes OPAQUE triangles only (raster_tri writes fb->z
     * ONLY for RP_OPAQUE / RP_MASK_TEX non-hole fragments — the shader's
     * discard gives the hole rule; this filter gives the pass rule.
     * V41 C-5 (the twin fog_poc.c:7892 rule, ported for PR #14's MASK
     * half): MASK (ST-clear punch-through leaf) prims write the depth
     * reference TOO — the engine's leaf GT4s are OPAQUE (Gfx_BillboardDraw
     * billboard.c:283 setPolyGT4, no setSemiTrans; only their 0x0000
     * texels are holes), so a ta>0 leaf texel COVERS the flare probe's
     * 1x1 white TILE — without this the flare/flakes see through leaves) */
    if (pass == RP_OPAQUE || pass == RP_MASK_TEX) {
        if ((size_t)g_hwBatch.nZVert + 3 <= g_hwBatch.capZVert) {
            memcpy(&g_hwBatch.zverts[g_hwBatch.nZVert], Vv[0], sizeof(HwVert) * 3);
            memcpy(&g_hwBatch.zinsts[g_hwBatch.nZVert], in, sizeof(HwInst));
            memcpy(&g_hwBatch.zinsts[g_hwBatch.nZVert + 1], in, sizeof(HwInst));
            memcpy(&g_hwBatch.zinsts[g_hwBatch.nZVert + 2], in, sizeof(HwInst));
            g_hwBatch.nZVert += 3;
            g_hwBatch.nZInst += 1;
        }
    }
}

/* ==========================================================================
 * hw_build_batch + hw_replay_sprites — render_frame's body walked VERBATIM
 * (the OT-build block copied line-for-line; raster_tri redirected to
 * hw_push_tri; the snow/rain sprite blits deferred to hw_replay_sprites).
 * The clear is the GPU clear; the CPU fb is written by the readback.
 *
 * v43 re-port (WA2-5): the v43 pre-walk FX collect + the v26/v32 tail
 * passes. (1) fx_lens_exec + fx_water_zone_collect run at the engine's
 * position (after the quad collection, before the OT walk sort) — the
 * caustic ring + the glint join post[] at the ENGINE OT buckets 641/639;
 * their blits (kind 6) are DEFERRED to hw_replay_sprites like the
 * weather/TV sprites. W89 (item 3, the seam port) RETIRED the
 * per-pixel fb->z draw gates the deferred arms once leaned on — the
 * blitters no longer read fb->z (the OT order alone occludes them; the
 * documented sprite divergence class — a deferred entry composites
 * over ALL GPU-batched quads instead of only the farther ones — bounds
 * the residue). The FxPrim array is the engine's own global
 * (g_fxPrims/g_nFxPrims) — stable from the collect until the next
 * frame's collect, so the replay reads it directly (no batch-owned
 * copy); the W89 water-FX pools (g_fxWater/g_nFxWater,
 * g_fxSheet/g_nFxSheet) follow the same rule. (2) The TAIL: fx_pass +
 * the FOGPOC_FXDBG dump run between the sprite replay and the
 * brightness overlay — exactly the SW's post-walk position (lens
 * flare sprites over geometry, under the overlay). W89 retired the
 * v32 water-FX tail paint (the deleted sh1x_water_fx_draw): the water
 * FX ride the OT walk as PostEnt kinds 8/9 (sh1x_water_fx_collect,
 * below) and replay through hw_replay_sprites like every other CPU
 * blit. The stale v9.x copy had neither: no fx_pass, no water FX,
 * no ring/glint — lens flare, water shimmer and the S18 water
 * particles were absent from both hardware backends.
 * v43 re-port (WA2-3): the v36 TV paint block (sh_tvpaint_collect at the
 * engine's position — after the weather flakes, before the mesh quads —
 * so on an OT bucket tie the TV quads sit between the flakes and the
 * room geometry) + the OT walk's kind-5 arm are re-ported. The stale
 * v9.x copy had NO TV collection at all: the deferred sprite list carried
 * kinds 1-4 only, so the TV noise was entirely missing from both hardware
 * backends. SEAM: the SW's tvq[24] is stack-local to render_frame; the
 * kind-5 blit (sh_tvpaint_draw_quad, a CPU raster_tri pair) is DEFERRED
 * to hw_replay_sprites after the GPU readback like the weather sprites,
 * so the batch owns the copy (g_hwTvq/g_hwNTvq) and the SW's
 * `tri0 >= 0 && tri0 < nTvq` bounds check runs at the replay. Known
 * bounded residual (the documented sprite divergence class): a deferred
 * entry composites over ALL GPU-batched quads instead of only the
 * farther ones — for the TV quads this only matters where nearer mesh
 * geometry overlaps a screen (it would have painted over the TV).
 * v43 re-port (WA2-2): the v24 WorldMap_Draw SUBCELL WINDOW block (the
 * sh1xItemMask construction: subcell floor/clamp, the
 * WorldMap_SubchunkVisibleCheck range + AABB frustum + span verdicts,
 * the billboard-anchor inheritance, the cutsceneOnly drop-live rule and
 * the driver-23 gated-static rule) + the collection gate
 * `if (sh1xItemMask && !sh1xItemMask[i]) continue;` are walked VERBATIM
 * at the engine's position (between the weather collection and the quad
 * loop). The stale v9.x copy gated only dbgItem/matIdx, so the hardware
 * backends drew out-of-window geometry, cutscene beans and gated statics
 * the software backend (and the engine) never add. The mask is freed at
 * this function's cleanup seams (the SW frees it at render_frame's end —
 * nothing reads it past the collection loop, so the lifetime need not
 * extend into the replay/tail passes). Legacy GLBs (hasExtras == 0)
 * keep the all-items path — byte-identical to before on those.
 * v43 re-port (WA2-1): the v26.3/v27.2 anims block (sh1x_anims_draw_apply
 * + the SH1X_ANIM_DEBUG dump) is walked VERBATIM at the engine's position
 * (immediately after `int nItems = sc->itemCount;`, before the transform
 * loop) — the stale v9.x copy went straight to transform_item2, so every
 * animated prop (fans/swings/MOVACHES) froze at its authored pose in BOTH
 * hardware backends. The apply is IDEMPOTENT per frame (it resets each
 * item's model to the g_animBase snapshot before re-applying the driver
 * pose — see sh1x_anims_draw_apply), so the build->render_frame fallback
 * paths (backend init failure / GPU frame failure / OOM batch) that run
 * the software renderer AFTER this walk stay correct. Safe no-op when
 * sc->sh1x.nAnims == 0 (legacy GLBs).
 * ========================================================================*/
static int hw_build_batch(Frame *fb, const Renderer *R, const CamPose *cam) {
    const Scene *sc = R->sc;
    /* V44/V45 water gate (PR #14's waterLive half — the sole merger's
     * reimplementation): the MIZ water-floor quads are the engine's
     * forced func_80059E34(1) path — 15-bit DIRECT color + ABR-2 B-F
     * SUBTRACTIVE (dst = dst - modulate(tile, 56)), the animated 32x32
     * live tile re-uploaded to VRAM every frame (func_8008E5B4's two
     * POLY_FT4s composited INTO the VRAM rect). Neither HW backend has
     * the dst-read chain (pure replacers: blend-off pipelines, the
     * shaders' only blending is the z-pass color mask) nor the per-frame
     * texture re-upload — a REPLACER draw of the frozen frame-0 tile
     * with a fog veil would be flat WRONG. Engine-exact accuracy wins:
     * bail the whole frame to the software twin (render_frame draws the
     * RP_SUB_TEX branch + the live tile engine-verbatim). The same
     * fallback class as the OOM/overflow paths in sh1_hw_render.      */
    for (int i = 0; i < sc->matCount; i++) {
        if (sc->mat[i].waterLive) {
            HWLOGE("waterLive material idx %d — the dst-read water floor is "
                   "software-twin territory; falling back for this frame", i);
            return 0;
        }
        /* W71: the waterAdd (field_B_4==2) class — func_80059E34 case 2's
         * ABR-1 B+F saturating ADD also reads dst (min(31, B5+F5) — not a
         * plain replacer blend), and the per-texel CLUT STP gate (127
         * blend / 255 opaque / 0 hole) has no HW arm. The SW twin's
         * RP_ADD_TEX branches (sh1_water.c W71, sh1_raster.c W71 — the
         * corrected STP branch key) draw it engine-verbatim; the same
         * frame-fallback class as the waterLive gate above. Corpus:
         * APU0002 DRL2_ILI + SPU0401 REF_NEAR (the RSU01FF/SC00FF rooms
         * are not in the shipped corpus).                            */
        if (sc->mat[i].waterAdd) {
            HWLOGE("waterAdd material idx %d — the ABR-1 additive B+F floor "
                   "is software-twin territory; falling back for this frame", i);
            return 0;
        }
    }
    /* W195 (AUD-5 #2, the queue's minimal fix — WORKLOG.md:113-117): the
     * W179 CHARA SEMI-TRANSPARENCY gate. The engine's chara draw path is
     * func_8005AC50's ST-bit code word (the isTransparent prim bit -> the
     * GPU ABE bit, bodyprog_80056D8C.c:1968/:2027) plus the file-shipped
     * ILM STP class, and the SW twin's pass select (the law,
     * sh1_water.c:5534-5556) draws BOTH as ABR dst-read classes:
     * charaT > 0 (a TransparentSet(true) chara — the vbase-owned
     * transpState lookup, sh1_anm.c:4229-4244) -> RP_ADD_TEX_STP /
     * RP_AVG_TEX_STP / RP_SUB_TEX by the abrOverride || charaAbr;
     * charaT < 0 && charaStp && charaAbr >= 0 (the file-shipped ghost
     * class — sh1xStp + the CHARA_FILE_INFOS sh1xBlendMode extra,
     * sh1_water.c:5544-5550) -> RP_AVG_TEX / RP_ADD_TEX / RP_SUB_TEX
     * (enum sh1_raster.c:426-427, the dst-read blend arms :1385/:1466).
     * Neither HW backend has a dst-read chain (the same replacer gap as
     * the water gates above) and quadPass's own select (:2607-2609) has
     * NO chara arm — alphaMode alone picks OPAQUE/MASK/BLEND, so a
     * transparent chara rendered OPAQUE on GLES/Vulkan. The gate is the
     * LAW'S OWN BRANCH PREDICATE lifted to the frame level: any frame
     * whose scene carries a chara item that would take an ABR branch
     * falls the whole frame back to the software twin (render_frame
     * draws the RP_*_STP / RP_AVG_TEX branches engine-verbatim). The
     * same fallback class as the waterLive/waterAdd gates above; the
     * full shader ABR arms stay queued (WORKLOG.md:117).               */
    for (int i = 0; i < sc->itemCount; i++) {
        const DrawItem *it = &sc->item[i];
        const MaterialInfo *cm = (it->matIdx >= 0 && it->matIdx < sc->matCount)
                               ? &sc->mat[it->matIdx] : NULL;
        int charaT = sh1_anm_item_transparent(it->vbase);
        if (charaT > 0 || (charaT < 0 && cm && cm->charaStp && cm->charaAbr >= 0)) {
            HWLOGE("item %d '%s' flags the W179 chara semi-transparency "
                   "(transpState %d, charaStp %d, charaAbr %d) — the ABR "
                   "dst-read class is software-twin territory; falling "
                   "back for this frame", i, it->name, charaT,
                   cm ? cm->charaStp : 0, cm ? cm->charaAbr : -1);
            return 0;
        }
    }
    if (g_lightDump && R->env) {
        const ShLight *Ld = &R->env->light;
        fprintf(g_lightDump, "POSE F%d pos=%d,%d,%d dir=%d,%d,%d f28=%d,%d,%d f30=%d,%d,%d dqa=%d int=%d cam=%.3f,%.3f,%.3f\n",
                g_dbgFrame, Ld->pos[0], Ld->pos[1], Ld->pos[2],
                Ld->dir[0], Ld->dir[1], Ld->dir[2],
                Ld->field_28[0], Ld->field_28[1], Ld->field_28[2],
                Ld->field_30[0], Ld->field_30[1], Ld->field_30[2],
                Ld->dqa, Ld->intensity,
                cam->pos.x, cam->pos.y, cam->pos.z);
    }
    float aspect = (float)fb->w / (float)fb->h;
    mat4 view = mat4_view_from_quat(cam->pos, cam->q);
    mat4 proj = mat4_perspective(cam->fovDeg, aspect, 0.05f, 100.0f);
    mat4 viewProj = mat4_mul(&proj, &view);

    if (R->fpDump) {
        uint32_t u;
        fprintf(R->fpDump, "cam pos %f %f %f q %f %f %f %f fov %f\n",
                cam->pos.x, cam->pos.y, cam->pos.z,
                cam->q.x, cam->q.y, cam->q.z, cam->q.w, cam->fovDeg);
        for (int k = 0; k < 16; k++) {
            memcpy(&u, &view.m[k], 4); fprintf(R->fpDump, "view%02d %08x\n", k, u);
            memcpy(&u, &proj.m[k], 4); fprintf(R->fpDump, "proj%02d %08x\n", k, u);
            memcpy(&u, &viewProj.m[k], 4); fprintf(R->fpDump, "vpc%02d %08x\n", k, u);
        }
    }

    int nItems = sc->itemCount;
    /* v27.2 (B-12): the anim tick + apply are the SANCTIONED mutation of
     * the heap-owned scene (the Renderer treats it const for render
     * purity; the driver state lives in sc->sh1x/items) — one documented
     * cast, replacing the scattered const-discards. */
    sh1x_anims_draw_apply((Scene *)sc);   /* v26.3: live driver rotations -> items */
    if (getenv("SH1X_ANIM_DEBUG")) {
        static int dbgN = 0;
        if (dbgN++ < 400) {
            for (int i = 0; i < sc->sh1x.nAnims; i++) {
                const Sh1xPropAnim *da = &sc->sh1x.anims[i];
                fprintf(stderr, "[animstate] t? cur=(%.2f,%.2f,%.2f) %s",
                        da->cur[0], da->cur[1], da->cur[2], da->object);
                if (da->driver == 1)   /* fanArray per-fan split state */
                    fprintf(stderr, " fanAng[0]=%d fanAng[6]=%d "
                            "fanAng[7]=%d fanAng[15]=%d (raw)",
                            da->fanAng[0], da->fanAng[6],
                            da->fanAng[7], da->fanAng[15]);
                if (da->driver == 14)  /* ferris pendulum state */
                    fprintf(stderr, " master=%d pend=(%d,%d,%d,%d) "
                            "vel=(%d,%d,%d,%d)",
                            da->mvMaster, da->mvPend[0], da->mvPend[1],
                            da->mvPend[2], da->mvPend[3],
                            da->mvPendVel[0], da->mvPendVel[1],
                            da->mvPendVel[2], da->mvPendVel[3]);
                if (da->driver == 4 || da->driver == 5 || da->driver == 8)
                    /* v32.2 debug: the raw swing-family live state */
                    fprintf(stderr, " rawVy=%d rawVel=%d",
                            da->rawVy, da->rawVel);
                fprintf(stderr, "\n");
            }
        }
        static int once = 0;
        if (!once) { once = 1;
            for (int i = 0; i < sc->itemCount; i++)
                if (sc->item[i].animIdx >= 0)
                    fprintf(stderr, "[animbind] item %d '%s' -> anim %d (%s)\n", i,
                            sc->item[i].name, sc->item[i].animIdx,
                            sc->sh1x.anims[sc->item[i].animIdx].object);
        }
    }
    RVert *xv = (RVert *)calloc((size_t)(sc->vertCount ? sc->vertCount : 1), sizeof(RVert));
    /* w77: the projection focal length in ENGINE pixels = the GTE's H
     * (ReadGeomScreen(); 224 at the game fov) derived from the SAME
     * perspective matrix the vertices project through — the SW render_frame
     * twin (sh1_water.c): feeds Gfx_BillboardDraw's 1/OTZ sprite half-sizes
     * (transform_item2).                                              */
    const float geomScreenH = 112.0f * proj.m[5];
    /* W87-I (the W80-c GTE-wiring seam port, PoC d53d912): the fixed-point
     * world->view state — the game's GsWSMATRIX + SetGeomScreen registers,
     * built by gte_build_view, THE GATE the renderer's own PS1 flag (ON by
     * default; --modern keeps the legacy float raster path). The W80 twin
     * sync (8b34f9c) took the new engine signatures (transform_item2's 8th
     * param, sh_tvpaint_collect's leading G) but never updated THIS seam's
     * duplicated calls — the SH1_HW_RENDER TU stopped compiling against
     * the current engine (host builds #ifdef it out; no Android CI in the
     * sandbox, so it went unnoticed). Ported verbatim from the SW twin's
     * own block (sh1_water.c render_frame).                             */
    ShGteView gteView, *gteViewP = NULL;
    if (R->opts.ps1) {
        gte_build_view(&gteView, &view, &cam->pos, geomScreenH);
        gteViewP = &gteView;
    }
    for (int i = 0; i < nItems; i++) {
        transform_item2(R, &sc->item[i], &view, &viewProj,
                        xv + sc->item[i].vbase, NULL, geomScreenH, gteViewP);
        if (R->fpDump && i == 0) {
            const DrawItem *it = &sc->item[i];
            for (int k = 0; k < it->vcount && k < 6; k++) {
                const RVert *o = &xv[it->vbase + k];
                uint32_t u;
                fprintf(R->fpDump, "v%d sx %f sy %f z %f u %f v %f vc %d %d %d oc %d %d %d\n",
                        k, o->sx, o->sy, o->z, o->u, o->v,
                        o->vcol[0], o->vcol[1], o->vcol[2],
                        o->ocol[0], o->ocol[1], o->ocol[2]);
                memcpy(&u, &o->sx, 4); fprintf(R->fpDump, "v%dsx %08x\n", k, u);
                memcpy(&u, &o->sy, 4); fprintf(R->fpDump, "v%dsy %08x\n", k, u);
            }
        }
    }
    gte_cmp_report();   /* W80-a (the seam port): the FOGPOC_GTECMP per-frame summary */

    int farCullQ8 = 0x79C << 3;
    if (R->fogEnabled && R->fog->isFogEnabled && R->fog->farQ8 < farCullQ8)
        farCullQ8 = R->fog->farQ8;

    int nQuadMax = 0;
    for (int i = 0; i < nItems; i++) {
        if (R->dbgItem >= 0 && i != R->dbgItem) continue;
        if (sc->item[i].matIdx >= 0 && sc->item[i].matIdx < sc->matCount)
            nQuadMax += sc->item[i].icount / 3 + 1;
    }
    /* W87-V4 (the W87-k twin port): the acid/smoke collect headroom —
     * VERBATIM the SW walk's block (sh1_water.c render_frame): the
     * acid's exact worst case (each of the 250 slots a stream with all
     * 18 globs x 2 passes = 36 quads; a spray slot emits 2) and the
     * smoke's 300 single quads, added ONLY while the family is enabled
     * (the family-less rooms keep the W77-era cap byte-for-byte). */
    int nAcidSmokeCap = 0;
    if (R->acid && R->acid->enabled)
        nAcidSmokeCap += ACID_COUNT_MAX * 36;
    if (R->smoke && R->smoke->enabled)
        nAcidSmokeCap += SMOKE_COUNT_MAX;
    /* W102 A1-F2 (the drool headroom): each live slot emits at most ONE
     * quad (the droplet / the splat / the one-shot strand; the passive
     * Drool1 partner never draws), so the buffer count IS the bound
     * (500 = MAP1_S05's MAP_PARTICLE_COUNT_MAX, the larger of the two). */
    int nDroolCap = 0;
    if (R->drool && R->drool->enabled)
        nDroolCap += DROOL_COUNT_MAX_S05;
    /* V45 B2-F1 (AUDIT_V45_B2.md F1; VERIFY_V45_V1.md finding 1): the
     * glass + TV headroom the W77/W89 accounting missed. Glass emits
     * ONE entry per live shard (the kind-7 collect below, loop bound
     * only by the FULL cap) up to GLASS_COUNT_MAP0_S01=300 (the cafe
     * overlay; MAP7_S01 is 250 — reserve the max); the TV paint adds
     * up to 24 (tvq[24], sh_tvpaint_collect's maxTvq — the seam's
     * batch-owned g_hwTvq[24], the same count). Both previously
     * rode the OTHER families' unused reserves — glass consumed
     * nQuadMax's own headroom 1:1, leaving the mesh collect to write
     * past the malloc on a full-family scene; TV rode the +65 zone
     * slack. Added ONLY while the family is present, the acid/smoke
     * pattern above (the family-less rooms keep the cap byte-for-byte).
     * (W92-n seam sync: ported VERBATIM from PoC main's #345 / e670b86
     * src/sh1_water.c:2359-2374 ahead of the wallpaper twin sync — pure
     * headroom, NO rendered-pixel change on the shipped schema, per the
     * #345 verifier's probe arithmetic: every reachable family combo
     * fits the old cap with margin — glass rooms 241, fire rooms 41.) */
    int nGlassTvCap = 0;
    if (R->glass && R->glass->enabled)
        nGlassTvCap += GLASS_COUNT_MAP0_S01;
    if (sc->sh1x.tvp.hasTv)
        nGlassTvCap += 24;              /* tvq[24] — TV_SCREENS x gated anims */
    /* W89 (item 3): +112 for the water-FX OT entries (40 kind-8 ripple
     * quads + 72 kind-9 sheet quads = the g_fxWater/g_fxSheet caps). */
    PostEnt *post = (PostEnt *)malloc(sizeof(PostEnt) *
                                      (size_t)(nQuadMax + WEATHER_PARTICLE_COUNT_MAX + FIRE_COUNT_MAX +
                                               nAcidSmokeCap + nDroolCap + nGlassTvCap + 65 + 112));
    int nPostCap = nQuadMax + WEATHER_PARTICLE_COUNT_MAX + FIRE_COUNT_MAX +
                   nAcidSmokeCap + nDroolCap + nGlassTvCap + 65 + 112;   /* W77: + the fire family; W87: + acid/smoke; W89: + the water fx; W92-n: + glass/TV (PoC #345); W123: + drool (PoC W102 A1-F2) */
    /* v43 (the branch-update, twin fog_poc.c:13203-13204 verbatim): the +65
     * headroom (64 FxPrim slots + 1) is the alloc's own worst-case guard —
     * the zone collect's pushes must stay under WEATHER_PARTICLE_COUNT_MAX + 65 like
     * the SW twin (the TV collect's 24 now ride their own +24 reserve
     * above — the V45 B2-F1 form). */

    if (!xv || !post) { free(xv); free(post); return 0; }
    int nPost = 0, seq = 0;
    int nFlake = 0;
    const Snow *S = R->snow;
    int snowScale = fb->w / 320; if (snowScale < 1) snowScale = 1;
    /* w10 (v43 E-16-2, PR #64 reimplemented): the TV paint collects
     * FIRST — the engine's add order is TV prims (game_sys_states.c:155)
     * -> the weather particles (:168) -> WorldGfx_Draw's mesh (:186); on
     * an OT bucket tie the walk draws first-collected LAST (on top —
     * postent_cmp: bucket DESC, seq DESC), so the TV paint sits OVER
     * colliding flakes (the engine hides them behind the opaque quad);
     * the stale v36 order collected the TV after the flakes, painting
     * them ON the screen image.  HW SEAM (WA2-3): the kind-5 blit
     * (sh_tvpaint_draw_quad) is a CPU raster that runs AFTER the GPU
     * readback (hw_replay_sprites), so the batch owns the copy (g_hwTvq)
     * — the collect fills it directly.                                */
    g_hwNTvq = 0;                    /* the batch-owned count (the replay
                                      * bounds-checks against this)        */
    if (R->dbgItem < 0) {
        sh_tvpaint_collect(gteViewP, &sc->sh1x, &viewProj, &view, fb, R,
                           post, &nPost, &seq, g_hwTvq, &g_hwNTvq, 24,
                           nQuadMax + WEATHER_PARTICLE_COUNT_MAX + 1);
    }
    if (S && S->enabled && R->dbgItem < 0) {
        for (int i = 0; i < S->addedCount && i < WEATHER_PARTICLE_COUNT_MAX; i++) {
            const SnowPart *p = &S->p[i];
            if (p->hide) continue;               /* engine: type_1F >= 240  */
            if (p->state == 0) continue;         /* Spawn state not drawn   */
            /* world pos: engine x/z are camera-relative to the box origin;
             * y is engine-absolute (y-down, 0 = room floor datum) -> glTF
             * y-up: glTF_y = datumM - engine_y (datum = the walkway the
             * camera track runs on — engine y=0, see AUDIT.md).
             * V44 (D-2 companion): snapped to the Q8 lattice FIRST — the
             * engine projects particlePosQ8 = Q12_TO_Q8(pos) (>>4), never
             * the raw Q12 (see sh_particle_pos_q8_snap — fog_poc.c:14756).
             * (w63b seam port: the engine SW loop got this in W61 0dd5787;
             * the seam's duplicate loop was missed — same class as the
             * W63 w4 snow-color seam miss.)                              */
            float wx = sh_particle_pos_q8_snap((float)(S->boxX + p->pos[0])) * (1.0f / 4096.0f);
            float wy = S->datumM - sh_particle_pos_q8_snap((float)(p->pos[1])) * (1.0f / 4096.0f);
            float wz = sh_particle_pos_q8_snap((float)(S->boxZ + p->pos[2])) * (1.0f / 4096.0f);
            /* W89-i2 (the W80-a3 twin port, == the SW walk sh1_water.c:2313-
             * 2337 — the same class as the W87-V4 fire/glass seam ports): with
             * G the flake center is the console's own rtps (particle.c:2024-
             * 2032: gte_ldv0(Q12_TO_Q8(p)), gte_rtps, gte_stsxy, gte_stszotz)
             * with the world view matrix (particle.c:879-885): the integer
             * SXY2 center-relative + the Q8 SZ3; NO cw/depth guard (the
             * engine has none — the zHalf bucket cull below is its own
             * test; a behind-camera flake is SZ3 = 0 -> zHalf = 0 -> dropped
             * there). The float path keeps its guards + the ps1 snap. */
            float sx, sy, depth;
            if (gteViewP) {
                int32_t sx2, sy2, sz3;
                gte_rtps_world(&sx2, &sy2, &sz3, gteViewP, wx, wy, wz);
                sx = (GTE_SCREEN_CX + (float)sx2) * R->enginePixScale;
                sy = (GTE_SCREEN_CY + (float)sy2) * R->enginePixScaleY;
                depth = (float)sz3 * (1.0f / 256.0f);
            } else {
            float cx = viewProj.m[0]*wx + viewProj.m[4]*wy + viewProj.m[8]*wz  + viewProj.m[12];
            float cy = viewProj.m[1]*wx + viewProj.m[5]*wy + viewProj.m[9]*wz  + viewProj.m[13];
            float cw = viewProj.m[3]*wx + viewProj.m[7]*wy + viewProj.m[11]*wz + viewProj.m[15];
            if (cw <= 1e-6f) continue;
            float vz = view.m[2]*wx + view.m[6]*wy + view.m[10]*wz + view.m[14];
            depth = -vz;
            if (depth <= 0.05f) continue;
            float ndcX = cx / cw, ndcY = cy / cw;
            sx = (ndcX + 1.0f) * 0.5f * (float)fb->w;
            sy = (1.0f - (ndcY + 1.0f) * 0.5f) * (float)fb->h;
            if (R->opts.ps1)
                gte_snap_screen(&sx, &sy, R->enginePixScale, R->enginePixScaleY);
            }

            /* GTE: SZ = Q8 view depth (256/m); OTZ (stszotz) = SZ>>2 = 64/m;
             * w10 (V44 D-2): stszotz is an arithmetic >>2 (truncate) — no +0.5 */
            int otz = (int)floorf(depth * 64.0f);
            /* The flake prim color — decomp particle.c:2590-2599, BOTH
             * branches: D_800C39A0 == 1||4 grades ONE channel (SnowColor.r
             * minus the fog term -> gray); every OTHER drawCase carries
             * the FULL WorldEnv SnowColor r/g/b — the COLORED path (e.g.
             * ER03FD {9,9} field_16=3 -> drawCase 3 -> {64,32,16} amber).
             * v4: SnowColor = func_8003EDB8 = field_1C[isFlashlightOn]
             * .field_21 (the slot by flashlight BOOLEAN — instant flip,
             * NOT blended).
             * Engine stores into u8 — the ==1||4 subtraction can wrap
             * past ~13.7m; exact u8 semantics kept (1px additive far
             * flakes — engine behaviour, see AUDIT.md).
             * (w4 twin-seam note: this HW copy of the snow emit loop
             * MUST track render_frame's — sh1_water.c:1983-2078 (the
             * split twin's snow emit loop; the old cite fog_poc.c:14988-
             * 15030 was the pre-split monolith) is the twin source of
             * truth for this block.)                                */
            int primR, primG, primB;
            if (S->drawCase == 1 || S->drawCase == 4) {
                int snowBase = R->env ? sh_env_snow_base(R->env)[0]
                                      : SNOW_PRIM_BASE;
                int prim = (int)((unsigned)(snowBase -
                              (engine_fog_80055A50(R->fog, otz) >> 2)) & 0xFFu);
                primG = primB = primR = prim;
            } else {
                /* particle.c:2594-2599 — the colored path verbatim: full
                 * SnowColor r/g/b, no fog term. SNOW_PRIM_BASE fallback =
                 * MAP_EFFECTS_INFOS[1].field_21 {48,48,48} (all-equal —
                 * the no-env boot is gray either way).                    */
                const uint8_t *snowCol = R->env ? sh_env_snow_base(R->env)
                                               : NULL;
                primR = snowCol ? snowCol[0] : SNOW_PRIM_BASE;
                primG = snowCol ? snowCol[1] : SNOW_PRIM_BASE;
                primB = snowCol ? snowCol[2] : SNOW_PRIM_BASE;
            }
            int zHalf = otz >> 1;
            if (p->state >= 2) {
                if (p->state < 31) {
                    primR -= (primR * (int)p->state) >> 5;  /* resting fade  */
                    primG -= (primG * (int)p->state) >> 5;
                    primB -= (primB * (int)p->state) >> 5;
                    primR &= 0xFF; primG &= 0xFF; primB &= 0xFF; /* engine u8 */
                } else {
                    continue;              /* engine resets state and returns */
                }
            }
            if (!(zHalf > 32 && zHalf < 2047)) continue;
            int size, u0t, clutRow;
            if (zHalf < 64)        { size = 4; u0t = 3; clutRow = 96; }               /* near */
            else if (zHalf >= 256) { size = 1; u0t = 0; clutRow = 103; }              /* far  */
            else                   { size = 3; u0t = 0; clutRow = 96 + (zHalf >> 5); }/* mid  */
            PostEnt pe;
            pe.bucket = zHalf; pe.seq = seq++; pe.kind = 1; pe.item = -1; pe.tri0 = -1; pe.ntri = 0;
            pe.fd.sx = (int)sx; pe.fd.sy = (int)sy;
            pe.fd.sizePx = size * snowScale;
            pe.fd.u0t = u0t; pe.fd.clutRow = clutRow;
            pe.fd.primR = primR; pe.fd.primG = primG; pe.fd.primB = primB;
            pe.fd.depth = depth;
            post[nPost++] = pe; nFlake++;

            /* FOGPOC_SNOWDUMP: debug — flake world/screen/occlusion state */
            if (R->snowDump) {
                int px = (int)sx, py = (int)sy;
                int occ = (px < 0 || px >= fb->w || py < 0 || py >= fb->h)
                          ? -1 : (fd_depth_ge_z(depth, fb, px, py) ? 1 : 0);
                fprintf(R->snowDump,
                        "flake i=%d state=%d wx=%.3f wy=%.3f wz=%.3f sx=%d sy=%d "
                        "depth=%.3f otz=%d clut=%d prim=%d,%d,%d occ=%d\n",
                        i, p->state, wx, wy, wz, px, py, depth, otz, clutRow,
                        primR, primG, primB, occ);
            }
        }

        /* ---- v8: collect the visible RAIN (Particle_RainDraw, pure
         * render) — the pass-1 bank [addedCount, +addedCount1) ---- */
        for (int i = S->addedCount;
             i < S->addedCount + S->addedCount1 && i < WEATHER_PARTICLE_COUNT_MAX; i++) {
            const SnowPart *p = &S->p[i];
            if (p->state == 0) continue;          /* Spawn state not drawn  */
            /* world positions — engine Q12, y-down; glTF y = datum - y.
             * pos = the streak HEAD (position0_0), pos1 = the TAIL.
             * V44 (D-2 companion): Q8 lattice snap first (the engine pro-
             * jects sp20/sp28 = Q12_TO_Q8(position1/position0), never the
             * raw Q12 — see sh_particle_pos_q8_snap; w63b seam port, the
             * W61 0dd5787 fix the seam's duplicate loop missed)           */
            float hx = sh_particle_pos_q8_snap((float)(S->boxX + p->pos[0])) * (1.0f / 4096.0f);
            float hy = S->datumM - sh_particle_pos_q8_snap((float)(p->pos[1])) * (1.0f / 4096.0f);
            float hz = sh_particle_pos_q8_snap((float)(S->boxZ + p->pos[2])) * (1.0f / 4096.0f);
            float tx = sh_particle_pos_q8_snap((float)(S->boxX + p->pos1[0])) * (1.0f / 4096.0f);
            float ty = S->datumM - sh_particle_pos_q8_snap((float)(p->pos1[1])) * (1.0f / 4096.0f);
            float tz = sh_particle_pos_q8_snap((float)(S->boxZ + p->pos1[2])) * (1.0f / 4096.0f);
            /* project the TAIL first (the engine's first rtps — its OTZ
             * becomes the depth), then the HEAD. W89-i2 (the W80-a3 twin
             * port, == the SW walk sh1_water.c:2418-2471): with G both are
             * the console's own rtps pair (particle.c:2780-2795 — the
             * two gte_ldv0/gte_rtps/gte_stsxy of the streak; NO cw/
             * depth guard: the engine's own per-branch zHalf culls below
             * are the tests, SZ3 = 0 -> zHalf = 0 -> dropped). The float
             * path keeps its guards + the ps1 snap. */
            float tsx, tsy, hsx, hsy, tDepth, hDepth;
            if (gteViewP) {
                int32_t sx2, sy2, sz3;
                gte_rtps_world(&sx2, &sy2, &sz3, gteViewP, tx, ty, tz);
                tsx = (GTE_SCREEN_CX + (float)sx2) * R->enginePixScale;
                tsy = (GTE_SCREEN_CY + (float)sy2) * R->enginePixScaleY;
                tDepth = (float)sz3 * (1.0f / 256.0f);
                gte_rtps_world(&sx2, &sy2, &sz3, gteViewP, hx, hy, hz);
                hsx = (GTE_SCREEN_CX + (float)sx2) * R->enginePixScale;
                hsy = (GTE_SCREEN_CY + (float)sy2) * R->enginePixScaleY;
                hDepth = (float)sz3 * (1.0f / 256.0f);
            } else {
            float tcx = viewProj.m[0]*tx + viewProj.m[4]*ty + viewProj.m[8]*tz  + viewProj.m[12];
            float tcy = viewProj.m[1]*tx + viewProj.m[5]*ty + viewProj.m[9]*tz  + viewProj.m[13];
            float tcw = viewProj.m[3]*tx + viewProj.m[7]*ty + viewProj.m[11]*tz + viewProj.m[15];
            float hcx = viewProj.m[0]*hx + viewProj.m[4]*hy + viewProj.m[8]*hz  + viewProj.m[12];
            float hcy = viewProj.m[1]*hx + viewProj.m[5]*hy + viewProj.m[9]*hz  + viewProj.m[13];
            float hcw = viewProj.m[3]*hx + viewProj.m[7]*hy + viewProj.m[11]*hz + viewProj.m[15];
            if (tcw <= 1e-6f || hcw <= 1e-6f) continue;
            float tvz = view.m[2]*tx + view.m[6]*ty + view.m[10]*tz + view.m[14];
            float hvz = view.m[2]*hx + view.m[6]*hy + view.m[10]*hz + view.m[14];
            tDepth = -tvz; hDepth = -hvz;
            if (tDepth <= 0.05f || hDepth <= 0.05f) continue;
            tsx = ((tcx / tcw) + 1.0f) * 0.5f * (float)fb->w;
            tsy = (1.0f - ((tcy / tcw) + 1.0f) * 0.5f) * (float)fb->h;
            hsx = ((hcx / hcw) + 1.0f) * 0.5f * (float)fb->w;
            hsy = (1.0f - ((hcy / hcw) + 1.0f) * 0.5f) * (float)fb->h;
            if (R->opts.ps1)
                gte_snap_screen(&tsx, &tsy, R->enginePixScale, R->enginePixScaleY),
                gte_snap_screen(&hsx, &hsy, R->enginePixScale, R->enginePixScaleY);
            }
            /* GTE SZ = Q8 view depth; OTZ (stszotz) = SZ>>2 -> 64/m; the
             * engine's STREAK/DRIP depth comes from the FIRST projection
             * (the tail); the SPLASH overrides bucket/clut/depth with its
             * own corner-0 projection below (particle.c:2907-2932).
             * V44 (D-2): the chain truncates — no +0.5 (snow note above);
             * particle.c:2785 gte_stszotz then :2809 depth >>= 1.
             * v43 (E-11-3/E-16-3): the cull is PER-BRANCH on each branch's
             * OWN depth (engine :2813 streak / :2993 splash / :3084 drip) —
             * NOT a shared gate                        */
            int otz = (int)floorf(tDepth * 64.0f);
            int zHalf = otz >> 1;
            /* clut: far 0x1A30 (row 104) / mid rows 104+(depth>>5) */
            int clutRow = (zHalf > 63 && zHalf < 256)
                              ? 104 + (zHalf >> 5) : 104;
            PostEnt pe;
            memset(&pe, 0, sizeof(pe));
            pe.bucket = zHalf; pe.seq = seq++; pe.item = -1; pe.tri0 = -1; pe.ntri = 0;
            if (p->state == 1) {
                /* ---- falling streak (Particle_RainDraw state 1) ---- */
                /* engine :2813 — cull on the TAIL depth (first rtps)    */
                if (!(zHalf > 32 && zHalf < 2047)) continue;
                int r, g, b;
                if (S->drawCase == 1 || S->drawCase == 4) {
                    /* color = E325C.r - (func_80055A50(OTZ) >> 5), u8 wrap */
                    int base = R->env ? sh_env_rain_base(R->env)[0] : 14;
                    r = g = b = (int)((unsigned)(base -
                        (engine_fog_80055A50(R->fog, otz) >> 5)) & 0xFFu);
                } else {
                    const uint8_t *base = R->env ? sh_env_rain_base(R->env)
                                                 : /* field_25 default */ NULL;
                    r = base ? base[0] : 14;
                    g = base ? base[1] : 14;
                    b = base ? base[2] : 30;
                }
                pe.kind = 2;
                pe.rfd.x0 = (int)tsx; pe.rfd.y0 = (int)tsy;  /* tail */
                pe.rfd.x1 = (int)hsx; pe.rfd.y1 = (int)hsy;  /* head */
                pe.rfd.clutRow = clutRow;
                pe.rfd.primR = r; pe.rfd.primG = g; pe.rfd.primB = b;
                pe.rfd.depth = tDepth;
                post[nPost++] = pe; nFlake++;
            } else if (p->type == 2 || p->type == 242) {
                /* ---- landing splash (type 2/242, state 2..16) ---- */
                if (p->state >= 17) continue;
                /* sp64: the splash growth rate — the tier snapshotted at
                 * the HEAD of snow_tick (engine particle.c:839-854,
                 * PRE-ramp: tier of E32D0 after the previous tick's ramp,
                 * 1393-1394 — not the current post-ramp intensity)       */
                int sp64 = S->sp64;
                int c = p->state << sp64;         /* the Q12 corner radius */
                /* the 4 ground corners: (x-c,y,z-c) (x-c,y,z+c)
                 * (x+c,y,z-c) (x+c,y,z+c) — projected                    */
                int cx[4], cy[4];
                int ok = 1;
                float cDepth = 0.0f;   /* corner-0 view depth (1st rtps)  */
                static const int sgn[4][2] = { {-1,-1}, {-1,1}, {1,-1}, {1,1} };
                for (int k = 0; k < 4; k++) {
                    /* V44 (D-2 companion): the engine projects the corners
                     * as Q12_TO_Q8(position0.vx -/+ colorComp) etc.
                     * (particle.c:2907-2921) — snap the corner Q12 to the
                     * Q8 lattice first (see sh_particle_pos_q8_snap; w63b
                     * seam port of the W61 fix)                           */
                    float wx = sh_particle_pos_q8_snap((float)(S->boxX + p->pos[0] + sgn[k][0] * c)) * (1.0f / 4096.0f);
                    float wy = hy;   /* the engine uses pos.vy for all 4 */
                    float wz = sh_particle_pos_q8_snap((float)(S->boxZ + p->pos[2] + sgn[k][1] * c)) * (1.0f / 4096.0f);
                    /* W89-i2 (the W80-a3 twin port, == the SW walk
                     * sh1_water.c:2528-2549): with G each corner is the
                     * console's own rtps (the engine's 4 gte_ldv0/gte_rtps/
                     * gte_stsxy, particle.c:2907-2932) — NO per-corner cw
                     * guard (the engine's cull is the corner-0 zHalf test
                     * below); the float path keeps its guards + the ps1
                     * snap. */
                    if (gteViewP) {
                        int32_t sx2, sy2, sz3;
                        gte_rtps_world(&sx2, &sy2, &sz3, gteViewP, wx, wy, wz);
                        if (k == 0)
                            cDepth = (float)sz3 * (1.0f / 256.0f);
                        cx[k] = (int)((GTE_SCREEN_CX + (float)sx2)
                                      * R->enginePixScale);
                        cy[k] = (int)((GTE_SCREEN_CY + (float)sy2)
                                      * R->enginePixScaleY);
                        continue;
                    }
                    if (k == 0) {
                        /* v43 (E-11-3/E-16-3) engine :2911-2919 — corner 0
                         * is the splash's FIRST rtps; its stszotz is the
                         * splash's depth (NOT the streak tail). Computed
                         * from the Q8-SNAPPED corner (the engine's rtps
                         * input is Q12_TO_Q8(position0.vx - colorComp))    */
                        float cvz = view.m[2]*wx + view.m[6]*wy + view.m[10]*wz + view.m[14];
                        cDepth = -cvz;
                    }
                    float ccx = viewProj.m[0]*wx + viewProj.m[4]*wy + viewProj.m[8]*wz  + viewProj.m[12];
                    float ccy = viewProj.m[1]*wx + viewProj.m[5]*wy + viewProj.m[9]*wz  + viewProj.m[13];
                    float ccw = viewProj.m[3]*wx + viewProj.m[7]*wy + viewProj.m[11]*wz + viewProj.m[15];
                    if (ccw <= 1e-6f) { ok = 0; break; }
                    float psx2 = ((ccx / ccw) + 1.0f) * 0.5f * (float)fb->w;
                    float psy2 = (1.0f - ((ccy / ccw) + 1.0f) * 0.5f) * (float)fb->h;
                    if (R->opts.ps1)
                        gte_snap_screen(&psx2, &psy2, R->enginePixScale, R->enginePixScaleY);
                    cx[k] = (int)psx2;
                    cy[k] = (int)psy2;
                }
                if (!ok) continue;
                /* v43 (E-11-3/E-16-3): engine :2932/:2993/:2999-3005/:3042 —
                 * the splash's OT bucket, CLUT row and occlusion depth come
                 * from CORNER 0 (its own first rtps), never the streak tail;
                 * the quantization TRUNCATES (V44 D-2 — no +0.5 in the SZ
                 * chain) */
                otz = (int)floorf(cDepth * 64.0f);
                zHalf = otz >> 1;
                if (!(zHalf > 32 && zHalf < 2047)) continue;
                clutRow = (zHalf > 63 && zHalf < 256)
                              ? 104 + (zHalf >> 5) : 104;
                pe.bucket = zHalf;   /* engine :3042 — addPrim at corner-0 depth */
                /* color = 0x80 - (c >> (sp64-3)); drawCase 2/6 + flashlight
                 * -> r = color*2; then the state fade r -= r*state>>4    */
                int cc = c >> (sp64 - 3);
                int color = 0x80 - cc;
                int r = color, g = color, b = color;
                if (S->drawCase == 2 || S->drawCase == 6) {
                    if (R->env && R->env->isFlashlightOn) r = color * 2;
                }
                r -= (r * (int)p->state) >> 4;
                g -= (g * (int)p->state) >> 4;
                b -= (b * (int)p->state) >> 4;
                r &= 0xFF; g &= 0xFF; b &= 0xFF;   /* setRGB0 u8 semantics */
                pe.kind = 3;
                pe.rfd.x0 = cx[0]; pe.rfd.y0 = cy[0];
                pe.rfd.x1 = cx[1]; pe.rfd.y1 = cy[1];
                pe.rfd.x2 = cx[2]; pe.rfd.y2 = cy[2];
                pe.rfd.x3 = cx[3]; pe.rfd.y3 = cy[3];
                pe.rfd.clutRow = clutRow;
                pe.rfd.primR = r; pe.rfd.primG = g; pe.rfd.primB = b;
                pe.rfd.depth = cDepth;
                post[nPost++] = pe; nFlake++;
            } else {
                /* ---- type 3: the roof/puddle DRIP streak ---- */
                if (p->state >= 49) continue;
                /* engine :3084 — cull on the TAIL depth (first rtps)    */
                if (!(zHalf > 32 && zHalf < 2047)) continue;
                int cc = (p->state < 31) ? (int)p->state : 0x20;
                pe.kind = 4;
                pe.rfd.x0 = (int)tsx; pe.rfd.y0 = (int)tsy;  /* tail */
                pe.rfd.x1 = (int)hsx; pe.rfd.y1 = (int)hsy + 1; /* y1++ */
                pe.rfd.clutRow = clutRow;
                pe.rfd.primR = cc; pe.rfd.primG = cc; pe.rfd.primB = cc + 0x18;
                pe.rfd.depth = tDepth;
                post[nPost++] = pe; nFlake++;
            }
        }
        if (R->snowDump) fprintf(R->snowDump, "frame end nFlake=%d\n", nFlake);
    }

    /* W89 (item 3 of the W88 §9 list): the water-FX collect — the
     * engine adds this family in func_8005E89C (game_sys_states.c:184,
     * right after the weather update at :168): the map5_s00 waterRipple
     * rides the map-overlay func_90 slot (env_effects.c:639, case 32 ->
     * func_800CB25C), the school-water sheets + the waterfall droplets
     * ride the water.c drawers (water.c:439/:698) of the same dispatch
     * — so on an OT bucket tie the LIFO walk draws the LATER-AddPrim'd
     * weather/mesh prims FIRST (below) and the water fx LAST (on top),
     * exactly like the engine's AddPrim chain order (first-added draws
     * last = on top — postent_cmp's seq DESC, the TV comment above).
     * The v26 form painted this family AFTER the whole walk through
     * per-pixel fb->z gates; it now rides the walk at the engine's
     * biased water buckets (see fx_emit_water/fx_emit_sheet). Within
     * func_8005E89C the dispatch order is the room's effect-list order
     * (env_effects.c:560-653); no corpus room carries both water and
     * fire, so the water/fire interleave below never ties in practice.
     * HW SEAM (the W89 port): the kind-8/9 blits are DEFERRED to
     * hw_replay_sprites like the weather/TV/fire sprites (the GPU
     * readback would clobber anything blitted before it); the replay
     * reads the engine's own g_fxWater/g_fxSheet entry pools directly
     * — stable from this collect until the next frame's collect, the
     * same argument the v43 re-port used for g_fxPrims.            */
    if (R->dbgItem < 0) {
        sh1x_water_fx_collect(fb, R, cam, post, &nPost, &seq, nPostCap);
    }

    /* ---- W77: collect the FIRE family — the SW render_frame twin's block
     * (sh1_water.c, fire.c func_64 / func_68) VERBATIM; only the entry
     * consumer differs (the kind-7 quad is DEFERRED to hw_replay_sprites
     * below, where the engine's own fire_blit_quad runs on the CPU after
     * the GPU readback exactly like the weather sprites). ---- */
    int nFireCand = 0, nFireCull = 0;
    if (R->fire && R->fire->enabled && R->dbgItem < 0) {
        const Fire *F = R->fire;
        float scaleX = R->enginePixScale > 1e-6f ? R->enginePixScale : 1.0f;
        float scaleY = R->enginePixScaleY > 1e-6f ? R->enginePixScaleY : 1.0f;
        for (int i = 0; i < F->count && nPost < nPostCap; i++) {
            const FirePart *p = &F->p[i];
            if (p->drawSkip) continue;                 /* engine: return 0 */
            if (p->state < 8 || p->state > 11) continue;
            float wx = sh_particle_pos_q8_snap((float)p->wx) * (1.0f / 4096.0f);
            float wy = -sh_particle_pos_q8_snap((float)p->vy) * (1.0f / 4096.0f);
            float wz = -sh_particle_pos_q8_snap((float)p->wz) * (1.0f / 4096.0f);
            /* W87-V4 (the W80-a3 twin port, PoC d53d912): with G the center
             * is the console's own rtps (fire.c:280-284/:396-400 —
             * gte_ldv0/gte_rtps/gte_stsxy/gte_stsz, then the SZ<=0 /
             * SZ>>3>=OT / |sxy|>200,160 culls verbatim) — the integer SXY2
             * + the Q8 SZ3 feed the culls directly (no cw/depth guard:
             * SZ3 = 0 fails the SZ <= 0 cull itself); the float path keeps
             * its guards + the ps1 snap. VERBATIM the SW walk's fire
             * collect (sh1_water.c) — the seam's pre-W80 copy was float-
             * only, so the HW fire sprites deviated from the SW/PS1 raster
             * in PS1 mode (the default). */
            float sx, sy, depth;
            int ex, ey, rx, ry, SZ;
            if (gteViewP) {
                int32_t sx2, sy2, sz3;
                gte_rtps_world(&sx2, &sy2, &sz3, gteViewP, wx, wy, wz);
                ex = (int)GTE_SCREEN_CX + sx2;   /* absolute engine px  */
                ey = (int)GTE_SCREEN_CY + sy2;
                rx = sx2; ry = sy2;               /* center-relative    */
                sx = (float)ex * scaleX;
                sy = (float)ey * scaleY;
                SZ = sz3;
                depth = (float)sz3 * (1.0f / 256.0f);
            } else {
            float cx = viewProj.m[0]*wx + viewProj.m[4]*wy + viewProj.m[8]*wz  + viewProj.m[12];
            float cy = viewProj.m[1]*wx + viewProj.m[5]*wy + viewProj.m[9]*wz  + viewProj.m[13];
            float cw = viewProj.m[3]*wx + viewProj.m[7]*wy + viewProj.m[11]*wz + viewProj.m[15];
            if (cw <= 1e-6f) continue;
            float vz = view.m[2]*wx + view.m[6]*wy + view.m[10]*wz + view.m[14];
            depth = -vz;
            if (depth <= 0.05f) continue;
            sx = (cx / cw + 1.0f) * 0.5f * (float)fb->w;
            sy = (1.0f - (cy / cw + 1.0f) * 0.5f) * (float)fb->h;
            if (R->opts.ps1)
                gte_snap_screen(&sx, &sy, R->enginePixScale, R->enginePixScaleY);
            /* the GTE integer sXY (absolute engine px) and its
             * center-relative form (the fire culls compare the latter) */
            ex = (int)floorf(sx / scaleX);
            ey = (int)floorf(sy / scaleY);
            rx = ex - 160; ry = ey - 112;
            SZ = (int)floorf(depth * 256.0f);     /* gte_stsz: Q8 depth */
            }
            nFireCand++;
            if (SZ <= 0 || (SZ >> 3) >= FIRE_OT_SIZE) { nFireCull++; continue; }
            if (rx > 200 || rx < -200 || ry > 160 || ry < -160) { nFireCull++; continue; }

            PostEnt pe;
            memset(&pe, 0, sizeof(pe));
            pe.bucket = SZ >> 3; pe.seq = seq++; pe.kind = 7; pe.item = -1; pe.tri0 = -1; pe.ntri = 0;
            FireDraw *fd = &pe.fdraw;
            fd->depth = depth;
            fd->primR = p->primR; fd->primG = p->primG; fd->primB = p->primB;
            if (p->kind == 0 || p->kind == 1) {
                /* ---- func_64 (states 8 / 10): the centered square ---- */
                int var_s1 = (p->kind == 0 && !p->smallSize)
                           ? (int)(F->sD8 / SZ)               /* field_D8 / SZ   */
                           : (int)((FIRE_GEOM_SCREEN * 4) / SZ); /* field_2C*4 / SZ */
                if (var_s1 < 2) var_s1 = 2;                   /* MAX(var_s1, 2)  */
                int hc = (var_s1 + 1) >> 1;                  /* halfSizeCeil    */
                int hf = -(var_s1 >> 1);                      /* halfSizeFloor   */
                /* fire.c:309-312 packed-s32 corner additions: a low-16-bit
                 * vx carry/borrow propagates +/-1 into high-16-bit vy when
                 * rx + dx crosses 0 (func_68 uses separate setXY*Fast).
                 * W182: the twin's verbatim form (sh1_water.c:3312-3326)
                 * replaces the old per-axis adds — they lost the vx->vy
                 * carry (any flame within a half-width left of the 160-px
                 * center line sat 1 px off vs the engine AND the SW twin. */
                uint32_t base = (uint32_t)(uint16_t)rx | ((uint32_t)(uint16_t)ry << 16);
                uint32_t p0 = base + (uint32_t)hc + ((uint32_t)hc << 16);
                uint32_t p1 = base + (uint32_t)hf + ((uint32_t)hc << 16);
                uint32_t p2 = base + (uint32_t)hc + ((uint32_t)hf << 16);
                uint32_t p3 = base + (uint32_t)hf + ((uint32_t)hf << 16);
                int c0x = 160 + (int16_t)(p0 & 0xFFFFu), c0y = 112 + (int16_t)(p0 >> 16);
                int c1x = 160 + (int16_t)(p1 & 0xFFFFu), c1y = 112 + (int16_t)(p1 >> 16);
                int c2x = 160 + (int16_t)(p2 & 0xFFFFu), c2y = 112 + (int16_t)(p2 >> 16);
                int c3x = 160 + (int16_t)(p3 & 0xFFFFu), c3y = 112 + (int16_t)(p3 >> 16);
                fd->x0 = (int)floorf((float)c0x * scaleX); fd->y0 = (int)floorf((float)c0y * scaleY);
                fd->x1 = (int)floorf((float)c1x * scaleX); fd->y1 = (int)floorf((float)c1y * scaleY);
                fd->x2 = (int)floorf((float)c2x * scaleX); fd->y2 = (int)floorf((float)c2y * scaleY);
                fd->x3 = (int)floorf((float)c3x * scaleX); fd->y3 = (int)floorf((float)c3y * scaleY);
                if (p->kind == 1) {
                    /* state 10 puff: u 0..7 v 120..127, clut 0x24E (row 1),
                     * tpage 0x4D -> ABR-2 */
                    fd->u0 = 0;  fd->v0 = 0;  fd->u1 = 7;  fd->v1 = 0;
                    fd->u2 = 0;  fd->v2 = 7;  fd->u3 = 7;  fd->v3 = 7;
                    fd->clutRow = 1; fd->ablend = 2;
                } else {
                    /* the flame tiers (W76-a5, == the SW walk sh1_water.c
                     * and decomp fire.c:177-181): field_B < 2 -> flameA
                     * sheet u 0..63 v 8..71; == 2 -> flameB u 64..127
                     * v 8..71; >= 3 -> flameC u 64..127 v 72..135 — the
                     * SAME column as flameB, one band lower (the u1 store's
                     * tpage word is 0x006D in BOTH branches; the old
                     * 'tpage 0x6E / sheet u 128..191' cell is the W87-o
                     * dead-space padding, 0/4096 texels — ~50% of flame
                     * sprites (tier 2) were sampling it invisible on the
                     * HW backends). clut 0x20E (row 0), ABR-3. */
                    int u0 = p->tier >= 1 ? 64 : 0;
                    int v0 = p->tier == 2 ? 72 : 8;
                    fd->u0 = u0;     fd->v0 = v0;
                    fd->u1 = u0 + 63; fd->v1 = v0;
                    fd->u2 = u0;     fd->v2 = v0 + 63;
                    fd->u3 = u0 + 63; fd->v3 = v0 + 63;
                    fd->clutRow = 0; fd->ablend = 3;
                }
            } else {
                /* ---- func_68 (states 9 / 11): the 2*var_s1 square or 1x1 ---- */
                int var_s1 = (int)((int64_t)p->sizeNum * FIRE_GEOM_SCREEN / SZ);
                int ax = 160 + rx, ay = 112 + ry;
                int c0x, c0y, c1x, c1y, c2x, c2y, c3x, c3y;
                if (var_s1 != 0) {
                    c0x = ax - var_s1; c0y = ay - var_s1;
                    c1x = ax + var_s1; c1y = ay - var_s1;
                    c2x = ax - var_s1; c2y = ay + var_s1;
                    c3x = ax + var_s1; c3y = ay + var_s1;
                } else {
                    c0x = ax;     c0y = ay;
                    c1x = ax + 1; c1y = ay;
                    c2x = ax;     c2y = ay + 1;
                    c3x = ax + 1; c3y = ay + 1;
                }
                fd->x0 = (int)floorf((float)c0x * scaleX); fd->y0 = (int)floorf((float)c0y * scaleY);
                fd->x1 = (int)floorf((float)c1x * scaleX); fd->y1 = (int)floorf((float)c1y * scaleY);
                fd->x2 = (int)floorf((float)c2x * scaleX); fd->y2 = (int)floorf((float)c2y * scaleY);
                fd->x3 = (int)floorf((float)c3x * scaleX); fd->y3 = (int)floorf((float)c3y * scaleY);
                if (p->kind == 2) {
                    /* state 9 ember: u 0..63 v 192..255, clut 0x24E (row 1),
                     * tpage 0x4D -> ABR-2 */
                    fd->u0 = 0;  fd->v0 = 72; fd->u1 = 63; fd->v1 = 72;
                    fd->u2 = 0;  fd->v2 = 135; fd->u3 = 63; fd->v3 = 135;
                    fd->clutRow = 1; fd->ablend = 2;
                } else {
                    /* state 11 smoke: u 0..7 v 120..127, clut 0x20E (row 0),
                     * tpage 0x0D -> ABR-0 */
                    fd->u0 = 0;  fd->v0 = 0;  fd->u1 = 7;  fd->v1 = 0;
                    fd->u2 = 0;  fd->v2 = 7;  fd->u3 = 7;  fd->v3 = 7;
                    fd->clutRow = 0; fd->ablend = 0;
                }
            }
            post[nPost++] = pe; nFlake++;
            if (R->snowDump)
                fprintf(R->snowDump, "fire i=%d state=%d kind=%d tier=%d flags=%d age=%d age2=%d "
                        "vx=%d vz=%d angle=%d wx=%d wy=%d wz=%d sxy=(%d,%d) SZ=%d prim=%d,%d,%d abl=%d\n",
                        i, p->state, p->kind, p->tier, p->flags, p->age, p->age2,
                        p->vx, p->vz, p->angle, p->wx, p->vy, p->wz, rx, ry, SZ,
                        fd->primR, fd->primG, fd->primB, fd->ablend);
        }
        if (R->snowDump)
            fprintf(R->snowDump, "fire frame: live=%d candidates=%d culled=%d drawn=%d\n",
                    F->activeCount, nFireCand, nFireCull, nFireCand - nFireCull);
    }

    /* ---- W87-V4 (the wave-1-miss + main-merge seam ports): the GLASS
     * (W82), ACID and SMOKE (W87-k) family collects — VERBATIM the SW
     * walk's blocks (sh1_water.c render_frame, same walk position: fire
     * -> GLASS -> ACID -> SMOKE -> the subcell-window/QUADS; the seq
     * order matches the SW walk's add order for the LIFO tie rule).
     * The seam's walk pre-dated all three (W77) — the families were
     * simply ABSENT from the HW batch: glass/acid/smoke particles never
     * rendered on the gles/vk backends (LIVE in the shipped corpus: 7
     * MAP0_S01 + 11 MAP7_S01 glass rooms, 3 MAP4_S03 acid rooms, 2
     * MAP1_S01 + 3 MAP6_S04 smoke rooms). The kind-7 emission shape
     * rides the existing fire-quad sprite path (hw_sprite_push ->
     * hw_replay_sprites' fire_blit_quad), exactly like the fire family.
     * ---- */
    /* ---- W82: collect the GLASS family (glass.c sharedFunc_800CD1F8_0_s01,
     * the projection + cull + OT half of the fused advance/draw; the corners
     * were built by the tick — glass_draw_prep). The engine feeds the GTE
     * the Q12->Q8-snapped world corner (gte_ldv3c/rtpt + ldv0/rtps), takes
     * the depth as the MEAN of the four SZ (field_1C4), culls on SZ <= 0 /
     * SZ>>3 >= ORDERING_TABLE_SIZE / |corner-3 sxy| > 200 / 160 (only the
     * 4th corner — verbatim), buckets at max(SZ - 0x1800, 0) >> 3 and colors
     * the prim with func_80055A90's dpcl output (worldTintColor x fog ramp
     * at the mean depth, the 128<<5 light scale). Added AFTER the fire
     * (the same func_8005E89C slot loop, buffer order) and BEFORE the mesh
     * quads; the quad rides the fire blit with sheet 1 (GLASS.TIM, ABR-1). */
    int nGlassCand = 0, nGlassCull = 0;
    if (R->glass && R->glass->enabled && R->dbgItem < 0) {
        const Glass *Gl = R->glass;
        float scaleX = R->enginePixScale > 1e-6f ? R->enginePixScale : 1.0f;
        float scaleY = R->enginePixScaleY > 1e-6f ? R->enginePixScaleY : 1.0f;
        for (int i = 0; i < Gl->count && nPost < nPostCap; i++) {
            const GlassPart *p = &Gl->p[i];
            if (!p->draw) continue;
            int32_t sx2[4], sy2[4], sz3[4];
            int ok = 1;
            for (int c = 0; c < 4; c++) {
                /* the decomp-frame Q12 corner -> the Q8 lattice (Q12_TO_Q8,
                 * >> 4) -> the glTF point (x, -y, -z): exact multiples of
                 * 1/256, so gte_rtps_world's floorf(x * 256) recovers them */
                float gx = (float)(p->cx[c] >> 4) * (1.0f / 256.0f);
                float gy = -(float)(p->cy[c] >> 4) * (1.0f / 256.0f);
                float gz = -(float)(p->cz[c] >> 4) * (1.0f / 256.0f);
                if (gteViewP) {
                    gte_rtps_world(&sx2[c], &sy2[c], &sz3[c], gteViewP, gx, gy, gz);
                    continue;
                }
                float cx = viewProj.m[0]*gx + viewProj.m[4]*gy + viewProj.m[8]*gz  + viewProj.m[12];
                float cy = viewProj.m[1]*gx + viewProj.m[5]*gy + viewProj.m[9]*gz  + viewProj.m[13];
                float cw = viewProj.m[3]*gx + viewProj.m[7]*gy + viewProj.m[11]*gz + viewProj.m[15];
                if (cw <= 1e-6f) { ok = 0; break; }
                float vz = view.m[2]*gx + view.m[6]*gy + view.m[10]*gz + view.m[14];
                float depth = -vz;
                if (depth <= 0.05f) { ok = 0; break; }
                float sx = (cx / cw + 1.0f) * 0.5f * (float)fb->w;
                float sy = (1.0f - (cy / cw + 1.0f) * 0.5f) * (float)fb->h;
                if (R->opts.ps1)
                    gte_snap_screen(&sx, &sy, R->enginePixScale, R->enginePixScaleY);
                sx2[c] = (int)floorf(sx / scaleX) - 160;   /* center-relative */
                sy2[c] = (int)floorf(sy / scaleY) - 112;
                sz3[c] = (int)floorf(depth * 256.0f);      /* gte_stsz: Q8     */
            }
            if (!ok) continue;
            nGlassCand++;
            int32_t szAvg = (sz3[0] + sz3[1] + sz3[2] + sz3[3]) >> 2;
            if (szAvg <= 0 || (szAvg >> 3) >= GLASS_OT_SIZE) { nGlassCull++; continue; }
            if (GLASS_ABS(sx2[3]) > 200 || GLASS_ABS(sy2[3]) > 160) { nGlassCull++; continue; }

            PostEnt pe;
            memset(&pe, 0, sizeof(pe));
            int32_t bucket = (szAvg - 0x1800) >= 0 ? (szAvg - 0x1800) >> 3 : 0;
            pe.bucket = (int)bucket; pe.seq = seq++; pe.kind = 7; pe.item = -1; pe.tri0 = -1; pe.ntri = 0;
            FireDraw *fd = &pe.fdraw;
            fd->sheet = 1;                                   /* the GLASS sheet    */
            fd->clutRow = 0;                                 /* clut 0x000E, row 0 */
            fd->ablend = 1;                                  /* tpage 0x2D ABR-1   */
            fd->depth = (float)szAvg * (1.0f / 256.0f);
            fd->x0 = (int)floorf((float)(160 + sx2[0]) * scaleX); fd->y0 = (int)floorf((float)(112 + sy2[0]) * scaleY);
            fd->x1 = (int)floorf((float)(160 + sx2[1]) * scaleX); fd->y1 = (int)floorf((float)(112 + sy2[1]) * scaleY);
            fd->x2 = (int)floorf((float)(160 + sx2[2]) * scaleX); fd->y2 = (int)floorf((float)(112 + sy2[2]) * scaleY);
            fd->x3 = (int)floorf((float)(160 + sx2[3]) * scaleX); fd->y3 = (int)floorf((float)(112 + sy2[3]) * scaleY);
            /* the 16x16 cell: column = r & 3, row = (r >> 2) & 3 */
            int gu = (p->flags & 3) * 16;
            int gv = ((p->flags >> 2) & 3) * 16;
            fd->u0 = gu;      fd->v0 = gv;
            fd->u1 = gu + 15; fd->v1 = gv;
            fd->u2 = gu;      fd->v2 = gv + 15;
            fd->u3 = gu + 15; fd->v3 = gv + 15;
            /* func_80055A90's SECOND (dpcl) color: worldTintColor modulated by
             * the fog ramp at the mean depth, light scale 128 << 5 */
            if (R->env && R->fog) {
                int ramp = engine_fog_vertex(R->fog, (int)szAvg) << 4;
                fd->primR = gte_dpcl_fc0(R->env->worldTintColor[0], 128 << 5, ramp);
                fd->primG = gte_dpcl_fc0(R->env->worldTintColor[1], 128 << 5, ramp);
                fd->primB = gte_dpcl_fc0(R->env->worldTintColor[2], 128 << 5, ramp);
            } else {
                fd->primR = fd->primG = fd->primB = 128;
            }
            post[nPost++] = pe; nFlake++;
            if (R->snowDump)
                fprintf(R->snowDump, "glass i=%d flags=%d size=%d pos=(%d,%d,%d) vel=(%d,%d,%d) rot=(%d,%d) "
                        "spin=%u corners=(%d,%d)(%d,%d)(%d,%d)(%d,%d) sz=%d bucket=%d uv=(%d,%d) prim=%d,%d,%d\n",
                        i, p->flags, p->sizeSq, p->x, p->y, p->z, p->vx, p->vy, p->vz, p->rotX, p->rotY,
                        p->timerSpin, sx2[0], sy2[0], sx2[1], sy2[1], sx2[2], sy2[2], sx2[3], sy2[3],
                        (int)szAvg, (int)bucket, gu, gv, fd->primR, fd->primG, fd->primB);
        }
        if (R->snowDump)
            fprintf(R->snowDump, "glass frame: live=%d candidates=%d culled=%d drawn=%d breaks=%d\n",
                    Gl->liveCount, nGlassCand, nGlassCull, nGlassCand - nGlassCull, Gl->breaksDone);
    }

    /* ---- W87-k: collect the ACID family (acid.c sharedFunc_800CB1B0_4_s03
     * (the stream, :70-160) + sharedFunc_800CC004_4_s03 (the spray, :288-367)
     * — the projection + size + light + OT half of the fused advance/draw;
     * the tick recorded the stream's PRE-advance head/timer/alpha and the
     * spray's POST-advance age at the same points the engine reads them).
     * VERBATIM per glob of the STREAM: the trail offset field_158 = (i *
     * field_A) / field_C along the REVERSED ray (heading + Q12(180deg),
     * pitched by -pitch — the stream trails back toward the thrower,
     * :72-90); the culls SZ <= 0 / SZ>>3 >= ORDERING_TABLE_SIZE / |sxy| >
     * 200 / 160 (:102-110); the size Q12_TO_Q8(((field_2*(field_C-temp_a3)
     * + field_4*temp_a3) / field_C * field_2C) / SZ) with temp_a3 = (i +
     * field_C) - globs — the globs shrink toward the tail (:112-115); the
     * color 128 - (temp_a3 << 7)/(field_C+1), * func_80055D78 >> 8, * the
     * timer fade in the last half of the 6 s life, * alpha (:124-132) —
     * c == 0 kills the slot AFTER the dying frame's globs are emitted
     * (:134-137 — the collect sets killNext, the next tick retires it);
     * TWO stacked POLY_FT4s per glob at org[(SZ - 0x20) >> 3]: pass 1 RGB
     * (c>>2)^3 clut 0x000E tpage 0x2D ABR-1, pass 2 RGB (c,c,c) clut
     * 0x004E tpage 0x4D ABR-2 (the addPrim pair — the LIFO walk paints
     * pass 2 BELOW pass 1); the sprite cell = the 2x2 grid of 64x64
     * texels, col = i & 1, row = i & 2 (:142-145). The SPRAY (the static
     * splat): the size (field_2C * Q12_MULT_PRECISE(scale, Q12(age >> 1) /
     * 5734 + 0x800) / SZ) >> 4 (:310-313); the brightness seed - seed *
     * (age - Q12(0.4f)) / Q12(1.0f) past 0.4 s else seed * age / Q12(0.4f)
     * * func_80055D78 >> 8 (:320-329); pass 1 RGB (b>>1)^3; the bucket
     * org[(SZ - (field_B ? 0x80 : 0x10)) >> 3] (:346-358); the sprite cell
     * col = !(seed & 1), row = !(seed & 2) (:334-344). A NEGATIVE bucket
     * (SZ < the bias — the camera inside the glob) writes org[-n] in the
     * engine: the prim chains OUTSIDE the walked table and never draws
     * (g_OtTags1[data.h:103] — the entry before the array is the other
     * buffer's dead list); the PoC drops it, the visible verdict.        */
    int nAcidCand = 0, nAcidCull = 0, nAcidDraw = 0;
    if (R->acid && R->acid->enabled && R->dbgItem < 0) {
        Acid *Ac = R->acid;          /* mutable: the c == 0 kill verdict    */
        const AcidCfg *cfg = &Ac->cfg;
        float scaleX = R->enginePixScale > 1e-6f ? R->enginePixScale : 1.0f;
        float scaleY = R->enginePixScaleY > 1e-6f ? R->enginePixScaleY : 1.0f;
        for (int i = 0; i < Ac->count && nPost < nPostCap; i++) {
            AcidPart *p = &Ac->p[i];
            if (!p->draw) continue;
            int32_t rx, ry, SZ;
            if (p->type == ACID_TYPE) {
                /* the stream's glob walk (acid.c:70-160) */
                int32_t sNegP = sh_sin_q12(-(int32_t)p->pitch);             /* field_148 (:72) */
                int32_t cNegP = sh_cos_q12(-(int32_t)p->pitch);             /* field_14A (:73) */
                int32_t sH180 = sh_sin_q12((int32_t)p->heading + ACID_Q12_ANGLE_180); /* :74 */
                int32_t cH180 = sh_cos_q12((int32_t)p->heading + ACID_Q12_ANGLE_180); /* :75 */
                for (int g = 0; g < (int)p->globs && nPost < nPostCap; g++) {
                    int32_t t = (g * (int32_t)cfg->field_A) / (int32_t)cfg->field_C; /* field_158 (:85) */
                    int32_t ts = ACID_Q12_MULT(t, cNegP);                   /* (:88) */
                    int32_t gx = p->dx + ACID_Q12_MULT(ts, sH180);          /* (:89) */
                    int32_t gy = (int32_t)p->dy + ACID_Q12_MULT(t, sNegP);  /* (:87) */
                    int32_t gz = p->dz + ACID_Q12_MULT(ts, cH180);          /* (:90) */
                    if (!sh_acidsmoke_project(R, &viewProj, &view, gteViewP,
                                               fb, gx, gy, gz, &rx, &ry, &SZ)) {
                        nAcidCull++; continue;
                    }
                    nAcidCand++;
                    if (SZ <= 0 || (SZ >> 3) >= ACID_OT_SIZE) { nAcidCull++; continue; }
                    if (ACID_ABS(rx) > 200 || ACID_ABS(ry) > 160) { nAcidCull++; continue; }
                    int32_t ta3 = (g + (int32_t)cfg->field_C) - (int32_t)p->globs;   /* (:112) */
                    int32_t a = ACID_Q12_TO_Q8((((int32_t)cfg->field_2 * ((int32_t)cfg->field_C - ta3) +
                                                  (int32_t)cfg->field_4 * ta3) /
                                                 (int32_t)cfg->field_C * ACID_GEOM_SCREEN) /
                                                SZ);                        /* (:113-115) */
                    int32_t c = 128 - ((ta3 << 7) / ((int32_t)cfg->field_C + 1));    /* (:124) */
                    c = (c * (R->env ? sh_light_query_pos(R->env, gx, gy, gz) : 255)) >> 8; /* (:125) */
                    if ((int32_t)p->dTimer < ((int32_t)cfg->field_8 >> 1))
                        c = (c * (int32_t)p->dTimer) / ((int32_t)cfg->field_8 >> 1); /* (:127-130) */
                    c = ACID_Q12_MULT_PRECISE(c, (int32_t)p->dAlpha);      /* (:132) */
                    if (c == 0) p->killNext = 1;  /* field_A = 0 AFTER the emission (:134-137) */
                    int32_t bk = (SZ - 0x20) >> 3;                          /* (:150) */
                    if (bk < 0) { nAcidCull++; continue; }   /* org[-n]: outside the walk */
                    int cu = (g & 1) << 6, cv = (g & 2) << 5;               /* (:142-145) */
                    const int xe[4] = { 160 + (int)rx - (int)a, 160 + (int)rx + (int)a,
                                        160 + (int)rx - (int)a, 160 + (int)rx + (int)a };
                    const int ye[4] = { 112 + (int)ry + (int)a, 112 + (int)ry + (int)a,
                                        112 + (int)ry - (int)a, 112 + (int)ry - (int)a };
                    const int uc[4] = { cu, cu + 63, cu, cu + 63 };
                    const int vc[4] = { cv, cv, cv + 63, cv + 63 };
                    /* pass 1 (:117-151): RGB (c>>2)^3, clut 0x000E (row 0),
                     * tpage 0x2D ABR-1 — added FIRST, so it paints ON TOP */
                    nPost = sh_acidsmoke_emit(post, nPost, nPostCap, &seq, (int)bk,
                                              2, 0, 1, (int)(c >> 2), (int)SZ,
                                              xe, ye, uc, vc, scaleX, scaleY);
                    /* pass 2 (:147-159): RGB (c,c,c), clut 0x004E (row 1),
                     * tpage 0x4D ABR-2 — the twin packet, drawn UNDER pass 1 */
                    nPost = sh_acidsmoke_emit(post, nPost, nPostCap, &seq, (int)bk,
                                              2, 1, 2, (int)c, (int)SZ,
                                              xe, ye, uc, vc, scaleX, scaleY);
                    nAcidDraw += 2;
                    if (R->snowDump)
                        fprintf(R->snowDump, "acid stream i=%d glob=%d/%d pos=(%d,%d,%d) "
                                "sxy=(%d,%d) SZ=%d a=%d c=%d bucket=%d uv=(%d,%d) landed=%d\n",
                                i, g, (int)p->globs, gx, gy, gz, (int)rx, (int)ry,
                                (int)SZ, (int)a, (int)c, (int)bk, cu, cv, (int)p->landed);
                }
            } else {
                /* the spray (acid.c:288-367) — the static splat, the
                 * POST-advance age (the += dt runs at :280 before the draw) */
                if (!sh_acidsmoke_project(R, &viewProj, &view, gteViewP,
                                          fb, p->vx, (int32_t)p->vy, p->vz,
                                          &rx, &ry, &SZ)) {
                    nAcidCull++; continue;
                }
                nAcidCand++;
                if (SZ <= 0 || (SZ >> 3) >= ACID_OT_SIZE) { nAcidCull++; continue; }
                if (ACID_ABS(rx) > 200 || ACID_ABS(ry) > 160) { nAcidCull++; continue; }
                int32_t a = (ACID_GEOM_SCREEN *
                             ACID_Q12_MULT_PRECISE((int32_t)p->scale,
                                 (((int32_t)p->age >> 1) * 4096) / 5734 + 0x800) /
                             SZ) >> 4;                                     /* (:310-313) */
                int32_t b;
                if ((int32_t)p->age > ACID_Q12F(0.4f))
                    b = (int32_t)p->seed -
                        ((int32_t)p->seed * ((int32_t)p->age - ACID_Q12F(0.4f))) /
                        ACID_Q12F(1.0f);                                   /* (:322) */
                else
                    b = ((int32_t)p->seed * (int32_t)p->age) / ACID_Q12F(0.4f); /* (:326) */
                b = (b * (R->env ? sh_light_query_pos(R->env, p->vx, (int32_t)p->vy, p->vz)
                                 : 255)) >> 8;                             /* (:329) */
                int32_t bk = (SZ - (p->landed ? 0x80 : 0x10)) >> 3;        /* (:346-353, :358) */
                if (bk < 0) { nAcidCull++; continue; }     /* org[-n]: outside the walk */
                int cu = (p->seed & 1) ? 0 : 64;      /* col = !(seed & 1) (:334-344) */
                int cv = (p->seed & 2) ? 0 : 64;      /* row = !(seed & 2) */
                const int xe[4] = { 160 + (int)rx - (int)a, 160 + (int)rx + (int)a,
                                    160 + (int)rx - (int)a, 160 + (int)rx + (int)a };
                const int ye[4] = { 112 + (int)ry + (int)a, 112 + (int)ry + (int)a,
                                    112 + (int)ry - (int)a, 112 + (int)ry - (int)a };
                const int uc[4] = { cu, cu + 63, cu, cu + 63 };
                const int vc[4] = { cv, cv, cv + 63, cv + 63 };
                /* pass 1 (:308-332): RGB (b>>1)^3, clut 0x000E, tpage 0x2D ABR-1 */
                nPost = sh_acidsmoke_emit(post, nPost, nPostCap, &seq, (int)bk,
                                          2, 0, 1, (int)(b >> 1), (int)SZ,
                                          xe, ye, uc, vc, scaleX, scaleY);
                /* pass 2 (:355-367): RGB (b,b,b), clut 0x004E, tpage 0x4D ABR-2 */
                nPost = sh_acidsmoke_emit(post, nPost, nPostCap, &seq, (int)bk,
                                          2, 1, 2, (int)b, (int)SZ,
                                          xe, ye, uc, vc, scaleX, scaleY);
                nAcidDraw += 2;
                if (R->snowDump)
                    fprintf(R->snowDump, "acid spray i=%d pos=(%d,%d,%d) sxy=(%d,%d) SZ=%d "
                            "a=%d b=%d bucket=%d uv=(%d,%d) seed=%d landed=%d\n",
                            i, p->vx, (int)p->vy, p->vz, (int)rx, (int)ry, (int)SZ,
                            (int)a, (int)b, (int)bk, cu, cv, (int)p->seed, (int)p->landed);
            }
        }
        if (R->snowDump)
            fprintf(R->snowDump, "acid frame: live=%d candidates=%d culled=%d quads=%d\n",
                    Ac->liveCount, nAcidCand, nAcidCull, nAcidDraw);
    }

    /* ---- W87-k: collect the SMOKE family (smoke.c sharedFunc_800CBB30_
     * _1_s01 :111-214, the fused draw's projection + size + OT half — the
     * tick recorded the PRE-advance age for the brightness (:116) and the
     * post-advance position/age). VERBATIM: the color bright = 0x40 -
     * (age >> 6) then Q12_MULT_PRECISE(bright, (0x400 - MIN(field_10 * 2,
     * 0x400)) * 4) else 0 — RGB (a,a,a), NO light query (the smoke is not
     * flashlight-lit, :111-126); the projection of (vx + field_14, vy,
     * vz + field_18) with the culls SZ <= 0 / SZ>>3 >= ORDERING_TABLE_
     * SIZE / |sx| > 200 / |sy| > 160 (:169-187); the size field_1 *
     * field_2C / SZ grown Q12_MULT_PRECISE(.., (age * 4) + 0x800) over the
     * first 0x200 of age (:189-195); the 2a x 2a square — a 1x1 at a == 0
     * (:197-210); the OT bucket (SZ - field_12) >> 3 (:212-213); the prim
     * u 224..255 / v 160 + 32*field_B .. +31, clut 0x0113 (ONE row), tpage
     * 0x002B ABR-1 4bpp (:111-114).                                         */
    int nSmokeCand = 0, nSmokeCull = 0, nSmokeDraw = 0;
    if (R->smoke && R->smoke->enabled && R->dbgItem < 0) {
        const Smoke *Sm = R->smoke;
        const SmokeCfg *cfg = &Sm->cfg;
        float scaleX = R->enginePixScale > 1e-6f ? R->enginePixScale : 1.0f;
        float scaleY = R->enginePixScaleY > 1e-6f ? R->enginePixScaleY : 1.0f;
        for (int i = 0; i < Sm->count && nPost < nPostCap; i++) {
            const SmokePart *p = &Sm->p[i];
            if (!p->draw) continue;
            int32_t rx, ry, SZ;
            if (!sh_acidsmoke_project(R, &viewProj, &view, gteViewP,
                                      fb, p->vx + cfg->field_14, (int32_t)p->vy,
                                      p->vz + cfg->field_18, &rx, &ry, &SZ)) {
                nSmokeCull++; continue;
            }
            nSmokeCand++;
            if (SZ <= 0 || (SZ >> 3) >= SMOKE_OT_SIZE) { nSmokeCull++; continue; }
            if (rx > 200 || rx < -200 || ry > 160 || ry < -160) { nSmokeCull++; continue; }
            /* the color (the PRE-advance age — the engine reads it at the
             * top of the fused draw, before the rise/drift advance) */
            int32_t bright = 0x40 - (p->preAge >> 6);                       /* (:116) */
            int32_t a = 0;
            if (bright >= 0)
                a = SMOKE_Q12_MULT_PRECISE(bright,
                        (0x400 - SMOKE_MIN((int32_t)cfg->field_10 * 2, 0x400)) * 4); /* (:119) */
            /* the size (the POST-advance age) */
            int32_t s = (int32_t)cfg->field_1 * SMOKE_GEOM_SCREEN / SZ;    /* (:190) */
            if (p->age < 0x200)
                s = SMOKE_Q12_MULT_PRECISE(s, (p->age * 4) + 0x800);       /* (:192-195) */
            int32_t bk = (SZ - (int32_t)cfg->field_12) >> 3;               /* (:212-213) */
            if (bk < 0) { nSmokeCull++; continue; }   /* unreachable on the shipped configs */
            int xe[4], ye[4];
            if (s != 0) {
                xe[0] = 160 + (int)rx - (int)s; ye[0] = 112 + (int)ry - (int)s;
                xe[1] = 160 + (int)rx + (int)s; ye[1] = 112 + (int)ry - (int)s;
                xe[2] = 160 + (int)rx - (int)s; ye[2] = 112 + (int)ry + (int)s;
                xe[3] = 160 + (int)rx + (int)s; ye[3] = 112 + (int)ry + (int)s;
            } else {
                xe[0] = 160 + (int)rx;     ye[0] = 112 + (int)ry;
                xe[1] = 160 + (int)rx + 1; ye[1] = 112 + (int)ry;
                xe[2] = 160 + (int)rx;     ye[2] = 112 + (int)ry + 1;
                xe[3] = 160 + (int)rx + 1; ye[3] = 112 + (int)ry + 1;
            }
            int sv = 160 + 32 * (int)p->sprite;        /* v = 160 + 32*field_B (:111-114) */
            /* the prim's u/v are PAGE-LOCAL (u 224..255, v 160..191 of the
             * tpage-11 BLD page at VRAM (704,0)); the compiled-in smoke
             * sheet is the 32x96 REGION at VRAM (928,160) — the blit's
             * sheet-local u/v = the prim's minus the region origin
             * (smoke_tim_data.h: g_smokeTimIdx[v][u] = the nibble at
             * (VRAM x - 928, VRAM y - 160)) */
            const int uc[4] = { 224 - 224, 255 - 224, 224 - 224, 255 - 224 };
            const int vc[4] = { sv - 160, sv - 160, sv + 31 - 160, sv + 31 - 160 };
            nPost = sh_acidsmoke_emit(post, nPost, nPostCap, &seq, (int)bk,
                                      3, 0, 1, (int)a, (int)SZ,
                                      xe, ye, uc, vc, scaleX, scaleY);
            nSmokeDraw++;
            if (R->snowDump)
                fprintf(R->snowDump, "smoke i=%d pos=(%d,%d,%d) sxy=(%d,%d) SZ=%d a=%d "
                        "size=%d bucket=%d sprite=%d preAge=%d age=%d\n",
                        i, p->vx + cfg->field_14, (int)p->vy, p->vz + cfg->field_18,
                        (int)rx, (int)ry, (int)SZ, (int)a, (int)s, (int)bk,
                        (int)p->sprite, p->preAge, p->age);
        }
        if (R->snowDump)
            fprintf(R->snowDump, "smoke frame: live=%d puffs=%d candidates=%d culled=%d quads=%d\n",
                    Sm->liveCount, Sm->puffCount, nSmokeCand, nSmokeCull, nSmokeDraw);
    }

    /* ---- W102 A1-F2: collect the DROOL family (drool.c's three draw
     * halves — the SW twin's render emit, sh1_water.c:3580-3583). The
     * engine dispatches the family in func_8005E89C's slot loop (the same
     * phase as the fire/glass/acid/smoke collects above, env_effects.c:559-
     * 654 — case 7 -> func_70 the droplet/splat, case 5 -> func_78 the
     * strand). The HW seam already carries the kind-7 walk arm and the
     * fire_blit_quad replay for drool sheets 4/5; only the collect call and
     * its headroom were missing. */
    if (R->drool && R->drool->enabled && R->dbgItem < 0) {
        nPost = sh1x_drool_fx_collect(R, cam, &viewProj, &view, gteViewP,
                                      fb, post, nPost, nPostCap, &seq);
    }

    /* ==================================================================
     * v24 — the WorldMap_Draw SUBCELL WINDOW (engine-verbatim).
     * world_map.c:1348-1447 WorldMap_Draw:
     *   curPosX/curPosZ = camera pos Q8 (this PoC: cam->pos*256)
     *   chunkEdgeX/Z    = ipdHdr->chunkX/Z * Q8(CHUNK_SIZE=40)  [10240 Q8]
     *   subchunkX = FLOOR_TO_STEP(curPosX-chunkEdgeX, Q8(8)) clamped [0,4]
     *   subchunkZ likewise;
     *   modelOrderIdxs = &textureCount + z*10 + x*2  -> (start, count)
     *   for i in [start, start+count): buffer = modelBuffers[modelOrder[i]]
     *     WorldMap_SubchunkVisibleCheck(buffer, curPosX-chunkEdgeX,
     *                                    curPosZ-chunkEdgeZ, edges)
     *       -> ranges: subchunkX > minX && < maxX && subchunkZ > minZ &&
     *                  < maxZ  (NOTE: the same Q8 value, NOT the floored
     *                  subchunk corner — verbatim)
     *          then AABB (minX, Q8(-8), minZ)-(maxX, Q8(4), maxZ) vs the
     *          Vw_AabbVisibleInFrustumCheck(modelMat @ chunk edge, near
     *          Q8(25), far SCREEN_GEOM_DIST=240): 8 corners -> visible iff
     *          NOT all outside near / all outside far / fully off-screen.
     *     instances in buffer order (modelInfo.modelHdr NULL -> skip;
     *       workm = rt,t; t += chunkEdge), then billboard anchors.
     * SH1X GLBs carry all of it; legacy GLBs (no SH1X) keep the old
     * all-items path (v11-v23 behaviour). The per-quad OT bucket math
     * below is UNCHANGED — the window only SELECTS which items add.    */
    int *sh1xItemMask = NULL;    /* 1 = this item is in the engine window */
    const Sh1x *sx = &sc->sh1x;
    if (sx->hasExtras && R->dbgItem < 0) {
        /* SH1X axes are ENGINE axes (converter: pos=(x+edge,-y,-(z+edge))/256
         * — glTF_z = -engine_z, glTF_y = -engine_y). WorldMap_Draw consumes
         * engine-space curPosX/curPosZ, so the camera's engine position is
         * (x, -z) of the glTF camera. Chunk edges/box Q7.8 values are in
         * engine units as stored.                                      */
        int curPosX = (int)floorf(cam->pos.x * 256.0f + 0.5f);
        int curPosZ = (int)floorf(-cam->pos.z * 256.0f + 0.5f);
        int chunkEdgeX = sx->chunkX * 10240;   /* Q8(CHUNK_SIZE 40) */
        int chunkEdgeZ = sx->chunkZ * 10240;
        int subX = curPosX - chunkEdgeX, subZ = curPosZ - chunkEdgeZ;
        /* FLOOR_TO_STEP(x, 2048): x>=0 ? x/2048 : (x-2047)/2048 (int C
         * division truncates toward zero, matching the macro's intent) */
        subX = (subX >= 0) ? (subX / 2048) : ((subX - 2047) / 2048);
        subZ = (subZ >= 0) ? (subZ / 2048) : ((subZ - 2047) / 2048);
        if (subX < 0) subX = 0;
        if (subX > 4) subX = 4;
        if (subZ < 0) subZ = 0;
        if (subZ > 4) subZ = 4;
        int start = sx->subcell[subZ][subX][0];
        int count = sx->subcell[subZ][subX][1];
        if (getenv("FOGPOC_SH1X_DEBUG"))
            fprintf(stderr, "[sh1x] cam engine pos Q8 (%d,%d) chunk (%d,%d) edges (%d,%d) subcell (%d,%d) start=%d count=%d\n",
                    curPosX, curPosZ, sx->chunkX, sx->chunkZ, chunkEdgeX, chunkEdgeZ,
                    subX, subZ, start, count);
        if (start < 0 || count < 0) { start = 0; count = sx->modelOrderSize; }
        if (start + count > sx->modelOrderSize)
            count = sx->modelOrderSize - start;
        sh1xItemMask = (int *)calloc((size_t)(nItems > 0 ? nItems : 1), sizeof(int));
        /* the visible buffers set (engine WorldMap_SubchunkVisibleCheck):
         * subchunkX/Z here are the UNfloored camera-relative Q8 values —
         * the engine passes curPosX-chunkEdgeX (Q8, not floored).      */
        int relX = curPosX - chunkEdgeX, relZ = curPosZ - chunkEdgeZ;
        unsigned char bufVis[256];
        memset(bufVis, 0, sizeof(bufVis));
        for (int i = 0; i < count; i++) {
            int b = sx->modelOrder[start + i];
            if (b < 0 || b >= sx->nBuffers || b >= 256) continue;
            if (bufVis[b]) continue;          /* already verdict-ed */
            bufVis[b] = 1;
            /* range test (verbatim: strict > and <) */
            int inRange = 0;
            for (int r = 0; r < sx->bufs[b].subchunkCount && !inRange; r++) {
                const int mnX = sx->bufs[b].subchunkRanges[r].minX;
                const int mxX = sx->bufs[b].subchunkRanges[r].maxX;
                const int mnZ = sx->bufs[b].subchunkRanges[r].minZ;
                const int mxZ = sx->bufs[b].subchunkRanges[r].maxZ;
                if (relX > mnX && relX < mxX && relZ > mnZ && relZ < mxZ)
                    inRange = 1;
            }
            /* AABB frustum check: Vw_AabbVisibleInFrustumCheck with
             * modelMat = translate(chunkEdgeX, 0, chunkEdgeZ), box corners
             * (minX,-2048,minZ)..(maxX,1024,maxZ) Q8, near Q8(25)=6400,
             * far SCREEN_GEOM_DIST=240 (a GTE-projection test: the box is
             * visible unless ALL 8 corners are behind near / beyond far /
             * off-screen on one side. Implemented in view space with the
             * PoC view matrix; a corner at view depth d has GTE SZ = d*256
             * (Q8) — near/far compare in those units).                */
            int visible = 0;
            if (inRange) {
                int nOutNear = 0, nOutFar = 0;
                for (int ci = 0; ci < 8; ci++) {
                    /* world-space AABB corner in the buffer's own frame +
                     * chunk edge offset (engine passes box coords as Q7.8
                     * SVECTORs transformed by the chunk-edge matrix).
                     * SH1X Q7.8 box values are ENGINE units; the PoC view
                     * matrix is glTF-space — convert (x,y,z)e -> (x,-y,-z)g
                     * (the converter's axis map) before projecting.       */
                    float ex = (float)((ci & 1) ? sx->bufs[b].maxX : sx->bufs[b].minX) / 256.0f
                              + (float)chunkEdgeX / 256.0f;
                    float ey = (ci & 2) ? (1024.0f / 256.0f) : (-2048.0f / 256.0f);
                    float ez = (float)((ci & 4) ? sx->bufs[b].maxZ : sx->bufs[b].minZ) / 256.0f
                              + (float)chunkEdgeZ / 256.0f;
                    float wx = ex, wy = -ey, wz = -ez;   /* engine -> glTF  */
                    float vx = view.m[0]*wx + view.m[4]*wy + view.m[8]*wz + view.m[12];
                    float vy = view.m[1]*wx + view.m[5]*wy + view.m[9]*wz + view.m[13];
                    float vz = view.m[2]*wx + view.m[6]*wy + view.m[10]*wz + view.m[14];
                    float d = -vz;                 /* PoC forward depth (m)  */
                    /* V44 (D-3): the engine corner depth is the GTE
                     * RotTransPers OTZ (integer, truncating — vw_calc.c:478
                     * uses it as screenDepth-1); no +0.5                   */
                    int szQ8 = sh_f2i_sat(floorf(d * 256.0f));  /* w64-s2: the defined saturated conversion — a hostile chunkX+subchunkRange corner reaches d*256 past INT_MAX (UBSAN, reproduced on the hostile-chunk GLB); saturated INT_MAX counts nOutNear (the PS1 PushSZ far verdict), the raw x86 INT_MIN counted nOutFar — either way the buffer is culled invisible */
                    /* Engine units (vw_calc.c:619-623, cross-calibrated with
                     * the sibling Vw_AabbVisibleInScreenCheck's 0x3FFE depth
                     * guard = 63 m at Q8): transformedZ = RotTransPers*4 =
                     * Q8 view depth (256/m). The WorldMap call passes
                     * nearPlane = Q8(25.0f) = 6400 (25 m — the TRUE far
                     * cull; all 8 corners beyond 25 m => invisible) and
                     * farPlane = SCREEN_GEOM_DIST = 224 (0.875 m — the
                     * near-plane guard: corners closer than 0.875 m or
                     * behind the camera get region-flagged for the
                     * near-plane span test instead; v40: NTSC 224 not the
                     * PAL 240).
                     * V45 audit (E-1): RotTransPers returns OTZ = SZ>>2
                     * (libgte smp_02.o: mfc2 $2,$19; sra $2,$2,2), so the
                     * engine's *4 re-quantizes to SZ & ~3 — the corner is
                     * outside-near iff 6400 < (SZ & ~3), i.e. SZ >= 6404:
                     * the raw SZ 6401-6403 window (1.17 cm at 25 m) was
                     * counted by the old `szQ8 > 6400` but NOT by the
                     * engine. Mirrors the MASK site's (cq8 & ~3) idiom
                     * (billboard.c:263-266). The far test is unaffected
                     * (224 is a multiple of 4: szQ8 < 224 iff (szQ8 & ~3)
                     * < 224 — both readings agree at every value).       */
                    if ((szQ8 & ~3) > 6400) nOutNear++;  /* all-beyond-25m cull */
                    if (szQ8 < 224) nOutFar++;     /* v40: farPlane = SCREEN_GEOM_DIST = 224 (map.c:1479) */
                    else {
                        /* on-screen region flags (screen center +/- 160/120
                         * px; the PoC screen grid = enginePixScale x 320) */
                        /* v24.1 FIX (audit #3): GTE projection bounds —
                         * v40: H = SCREEN_GEOM_DIST = gsScreenHeight = 224
                         * (NTSC; draw.c:35 + game_main.c:84), screen half
                         * 160/112 px => |vx| <= d*160/224, |vy| <= d*112/224
                         * (engine's OWN frustum; fov-independent). */
                        if (d > 0.05f) {
                            float bx = d * (160.0f / 224.0f);  /* v40: GTE H=224 */
                            float by = d * (112.0f / 224.0f);  /* v40: gsScreenHeight>>1=112 over H=224 (vw_calc.c:635-665) */
                            if (vx >= -bx && vx <= bx && vy >= -by && vy <= by)
                                visible = 1;
                        }
                    }
                }
                /* v24.1 FIX (audit #2): engine order — all-8 verdicts
                 * BEFORE the center flag (vw_calc.c:673-686). */
                if (nOutNear == 8) visible = 0;
                else if (nOutFar == 8) visible = 0;
                else if (visible) { /* center hit above */ }
                else {
                    /* span check (Vw_ScreenRegionSpanCheck + edge-flag
                     * verdicts): approximate the engine's 8-corner screen
                     * regions — a box whose projected corners span BOTH
                     * left-right or BOTH top-bottom is visible; corners
                     * behind the near plane count as off-screen on ALL
                     * sides (the GTE clips them to the screen edges)    */
                    int side[8][2];
                    int anySpan = 0;
                    for (int ci = 0; ci < 8; ci++) {
                        float ex = (float)((ci & 1) ? sx->bufs[b].maxX : sx->bufs[b].minX) / 256.0f
                                  + (float)chunkEdgeX / 256.0f;
                        float ey = (ci & 2) ? (1024.0f / 256.0f) : (-2048.0f / 256.0f);
                        float ez = (float)((ci & 4) ? sx->bufs[b].maxZ : sx->bufs[b].minZ) / 256.0f
                                  + (float)chunkEdgeZ / 256.0f;
                        float wx = ex, wy = -ey, wz = -ez;   /* engine -> glTF */
                        float vx = view.m[0]*wx + view.m[4]*wy + view.m[8]*wz + view.m[12];
                        float vy = view.m[1]*wx + view.m[5]*wy + view.m[9]*wz + view.m[13];
                        float vz = view.m[2]*wx + view.m[6]*wy + view.m[10]*wz + view.m[14];
                        float d = -vz;
                        if (d <= 0.05f) { side[ci][0] = -9; side[ci][1] = -9; continue; }
                        /* v24.1 (audit #3): same GTE bounds. */
                        float bx = d * (160.0f / 224.0f);      /* v40: GTE H=224 */
                        float by = d * (112.0f / 224.0f);      /* v40: gsScreenHeight>>1=112 over H=224 (vw_calc.c:635-665) */
                        side[ci][0] = (vx < -bx) ? 0 : (vx > bx ? 2 : 1);
                        side[ci][1] = (vy < -by) ? 0 : (vy > by ? 2 : 1);
                    }
                    int L = 0, Rr = 0, T = 0, B = 0, C = 0;
                    for (int ci = 0; ci < 8; ci++) {
                        if (side[ci][0] == 0 || side[ci][0] == -9) L++;
                        if (side[ci][0] == 2 || side[ci][0] == -9) Rr++;
                        if (side[ci][1] == 0 || side[ci][1] == -9) T++;
                        if (side[ci][1] == 2 || side[ci][1] == -9) B++;
                        if (side[ci][0] == 1 && side[ci][1] == 1) C = 1;
                    }
                    if (C) anySpan = 1;
                    else if (L && Rr) anySpan = 1;   /* spans left-right */
                    else if (T && B) anySpan = 1;     /* spans top-bottom  */
                    /* engine edge verdicts (flags0/flags1 exclusive-pair
                     * rules): all-corners-left / all-right / all-top /
                     * all-bottom with no center -> NOT visible          */
                    if (anySpan) visible = 1;
                }
            }
            bufVis[b] = (unsigned char)(visible ? 2 : 3);
            if (getenv("FOGPOC_SH1X_DEBUG"))
                fprintf(stderr, "[sh1x] buf %d inRange=%d visible=%d (minX %d maxX %d minZ %d maxZ %d)\n",
                        b, inRange, visible, sx->bufs[b].minX, sx->bufs[b].maxX,
                        sx->bufs[b].minZ, sx->bufs[b].maxZ);
        }
        /* mark items whose buffer is visible (engine draw order = the
         * modelOrder range; the PoC's item index order is already the
         * converter's buffer-ordered emission, so mask + keep order)   */
        for (int i = 0; i < nItems; i++) {
            const DrawItem *it = &sc->item[i];
            /* v27.2: cutsceneOnly posed nodes (map7_s02 beans) are NOT
             * drawn at engine-fresh — the engine adds them ONLY inside
             * the bag cutscene (WorldObjects_Add lives in case 14 of
             * the state machine; floorHitCount==16 ends it). Visible
             * only while the driver is UNGATED and the drop has fired. */
            if (it->cutsceneOnly) {
                const Sh1xPropAnim *ca =
                    (it->animIdx >= 0 && it->animIdx < sc->sh1x.nAnims)
                        ? &sc->sh1x.anims[it->animIdx] : NULL;
                int dropLive = ca && !ca->gated && ca->kickPhase >= 1;
                if (!dropLive) { sh1xItemMask[i] = 0; continue; }
            }
            /* v40: STATIC WorldObjects (driver 23) — the posed scenery
             * the game WorldObjects_Add's only when its gate is live
             * (chunk + event polarity). A GATED static = the add never
             * fired at this state -> NOT drawn (e.g. engine-fresh:
             * KEY_HIDE 113-set hidden, MAL6_28_ 327-set hidden while
             * MAL6_27_ 327-clear shows; --anims-demo opens all). */
            if (it->animIdx >= 0 && it->animIdx < sc->sh1x.nAnims) {
                const Sh1xPropAnim *ca = &sc->sh1x.anims[it->animIdx];
                if (ca->driver == 23 && ca->gated) {
                    sh1xItemMask[i] = 0; continue;
                }
            }
            /* v24.1 FIX (audit #4): billboard anchor meshes ('BILLBOARDS_g{g}_{j}',
             * extras {ot_base:0, billboard:true}, NO SH1X buffer tag) inherit
             * the PARENT buffer's verdict — engine draws a buffer's anchors
             * inside the same modelOrder range + visibility check
             * (map.c:1424-1446). */
            int parentBuf = it->buffer;
            /* v43 (E-03-1): a MERGED neighbor's BILLBOARDS_g{g}_{j} anchor
             * must NOT inherit the MAIN room's buffer g verdict — g restarts
             * at 0 per room (ipd2gltf.py:6423-6424), so the atoi resolves a
             * NEIGHBOR group against the MAIN map's subcell table + camera
             * (the trees pop with the main camera; g >= main nBuffers drops
             * outright). Merged anchors keep parentBuf -1 -> the always-drawn
             * branch below (the merge block's own contract).                */
            if (parentBuf < 0 && !it->nbMerged && it->isBillboard &&
                strncmp(it->name, "BILLBOARDS_g", 12) == 0)
                parentBuf = atoi(it->name + 12);
            if (parentBuf < 0) {
                /* untagged items (billboard meshes, unused, legacy):
                 * engine billboards are drawn per buffer AFTER instances
                 * — v24 marks a billboard item visible iff its PARENT
                 * buffer is visible (they are emitted under the same
                 * buffer's node group; the converter's BILLBOARDS_gN).  */
                sh1xItemMask[i] = 1;   /* untagged non-billboard: keep */
            } else if (parentBuf < sx->nBuffers && parentBuf < 256 &&
                       bufVis[parentBuf] == 2) {
                sh1xItemMask[i] = 1;
            }
        }
        /* W108-a (the chunk-stream gate, sh1_water.c:3910-3934 verbatim):
         * the engine's own WorldMap_ChunkLoad law (map.c:740-807) evaluated
         * PER FRAME with the CAMERA's engine Q8 position — the same
         * curPosX/curPosZ the subcell window above derived from cam->pos.
         * The gated-out neighbour items (their whole merged range, BILLBOARD
         * anchors included) get mask 0 and the collect loop below skips them
         * exactly like the frustum/backface-gated items.
         * W183 (the W181-S5 carry): the gate now takes the ADMISSION point
         * AND the projPos (sh1_sh1x_ot.c's interior law — the own-cell-only
         * admission + the projPos-cell draw match, map.c:774/:1136-1145) and
         * the isExterior short-circuit is retired (sh1_water.c:4945). This
         * HW form has no player staging — the camera point feeds BOTH args,
         * exactly the PoC's no-player arm (sh1_water.c:4947-4949: adm =
         * havePlayer ? crPos>>4 : curPos; here havePlayer == 0). */
        if (g_chunkStream && sc->nbChunkCount > 0) {
            unsigned char nbVis[8];
            sh1x_chunkstream_gate(sc, curPosX, curPosZ, curPosX, curPosZ, nbVis);
            for (int n = 0; n < sc->nbChunkCount && n < 8; n++) {
                if (nbVis[n]) continue;
                int lo = sc->nbChunk[n].firstItem;
                int hi = lo + sc->nbChunk[n].itemCount;
                if (lo < 0) lo = 0;
                if (hi > nItems) hi = nItems;
                for (int i = lo; i < hi; i++) sh1xItemMask[i] = 0;
            }
        }
    }

    /* ---- collect the QUADS (ALL materials) as per-quad OT entries ------ */
    int nMeshOtfDrop = 0;   /* V45 B2-F1: the guard's drop counter (below) —
                            * the twin's own form (sh1_water.c:4265); the
                            * guard drops the quad and counts it, mirroring
                            * the fire/glass loops' own full-cap drop
                            * discipline. The engine itself can never drop
                            * a mesh quad (its OT is a linked list) */
    for (int i = 0; i < nItems; i++) {
        if (R->dbgItem >= 0 && i != R->dbgItem) continue;
        if (sh1xItemMask && !sh1xItemMask[i]) continue;   /* v24 window  */
        const DrawItem *it = &sc->item[i];
        if (getenv("FOGPOC_ITDBG"))
            fprintf(stderr, "ITDBG i=%d name=%s mat=%d ic=%d vc=%d anim=%d modelT=(%.2f,%.2f,%.2f)\n",
                    i, it->name, it->matIdx, it->icount, it->vcount, it->animIdx,
                    it->model.m[12], it->model.m[13], it->model.m[14]);
        if (it->matIdx < 0 || it->matIdx >= sc->matCount) continue;
        const int ams = sc->mat[it->matIdx].alphaMode;
        for (int k = 0; k + 2 < it->icount;) {
            int isQuad = 0;
            if (k + 5 < it->icount) {
                uint32_t i1 = sc->idxs[it->ibase + k + 1];
                uint32_t i2 = sc->idxs[it->ibase + k + 2];
                uint32_t j0 = sc->idxs[it->ibase + k + 3];
                uint32_t j2 = sc->idxs[it->ibase + k + 5];
                if (j0 == i1 && j2 == i2) isQuad = 1;
            }
            int nv = isQuad ? 4 : 3;
            uint32_t vi[4];
            vi[0] = sc->idxs[it->ibase + k];
            vi[1] = sc->idxs[it->ibase + k + 1];
            vi[2] = sc->idxs[it->ibase + k + 2];
            vi[3] = isQuad ? sc->idxs[it->ibase + k + 4] : 0;
            int bad = 0;
            for (int q = 0; q < nv; q++)
                if (vi[q] >= (uint32_t)it->vcount) { bad = 1; break; }
            if (!bad && ams != 1) {
                const RVert *VA = xv + it->vbase + vi[0];
                const RVert *VB = xv + it->vbase + vi[1];
                const RVert *VC = xv + it->vbase + vi[2];
                /* w77: no behind-camera sentinel exists any more (the PS1
                 * stretch, transform_item2) — a behind corner carries its
                 * PushSXY-saturated SXY exactly like the GTE, and NCLIP reads
                 * the SXY FIFO (gte.cpp:900-911), so the cull below runs on
                 * the saturated coordinates verbatim: a stretched quad that
                 * winds backwards on screen is culled like the hardware's,
                 * one that winds forwards draws stretched. An ALL-behind quad
                 * (every corner saturated, OTZ 0) is dropped by the MAX-vertex
                 * bucket test below either way. The old `sx < -1e8f` pre-check
                 * dropped every quad with ONE behind corner — the near-plane
                 * clip the PS1 never does. (The SW render_frame twin.) */
                {
                    /* W123: the NCLIP verdict runs on the INTEGER SXY FIFO,
                     * not on the scaled floats. The engine's gte_nclip
                     * reads the i16 SXY FIFO (swanstation gte.cpp:799-809:
                     * the int64 cross of SX0*SY1+SX1*SY2+SX2*SY0
                     * -SX0*SY2-SX1*SY0-SX2*SY1); sh1_water.c:4045-4078
                     * recovers those packet ints with lrintf(sx/scale) and
                     * crosses THOSE. The old HW float cross carried the
                     * scaled-coordinate dust and could flip a collinear /
                     * back-facing quad at a non-dyadic --res scale (e.g.
                     * 640x480: SY=480/224, an integer-collinear triple gave
                     * n1 = -3.05e-05 < 0 and the quad drew instead of
                     * being culled). The verdict is now bit-exact with the
                     * FIFO at every resolution; an invalid scale keeps the
                     * float form (the snap's own 1e-6 law). */
                    int useInt = (R->enginePixScale > 1e-6f && R->enginePixScaleY > 1e-6f);
                    long n1;
                    if (useInt) {
                        long ax = lrintf(VA->sx / R->enginePixScale);
                        long ay = lrintf(VA->sy / R->enginePixScaleY);
                        long bx = lrintf(VB->sx / R->enginePixScale);
                        long by = lrintf(VB->sy / R->enginePixScaleY);
                        long cx = lrintf(VC->sx / R->enginePixScale);
                        long cy = lrintf(VC->sy / R->enginePixScaleY);
                        n1 = (bx - ax) * (cy - ay) - (cx - ax) * (by - ay);
                    } else {
                        n1 = (long)((VB->sx - VA->sx) * (VC->sy - VA->sy) -
                                    (VC->sx - VA->sx) * (VB->sy - VA->sy));
                    }
                    if (n1 >= 0) {
                        const RVert *VD = xv + it->vbase + vi[3];
                        /* engine: gte_ldsxy0(xy[v3]) then nclip ->
                         * NCLIP(v3,v1,v2) = cross(v1-v3, v2-v3), anchored
                         * at v3 (=D). With the v11 emission
                         * vi=(v0,v2,v1,v3): B=v2, C=v1, D=v3. */
                        long n2;
                        if (useInt) {
                            long dx = lrintf(VD->sx / R->enginePixScale);
                            long dy = lrintf(VD->sy / R->enginePixScaleY);
                            long bx = lrintf(VB->sx / R->enginePixScale);
                            long by = lrintf(VB->sy / R->enginePixScaleY);
                            long cx = lrintf(VC->sx / R->enginePixScale);
                            long cy = lrintf(VC->sy / R->enginePixScaleY);
                            n2 = (cx - dx) * (by - dy) - (bx - dx) * (cy - dy);
                        } else {
                            n2 = (long)((VC->sx - VD->sx) * (VB->sy - VD->sy) -
                                        (VB->sx - VD->sx) * (VC->sy - VD->sy));
                        }
                        if (n2 >= 0) bad = 1;   /* engine: quad skipped */
                    }
                }
            }
            int bucket = -1;
            if (!bad) {
                if (ams == 1) {
                    /* MASK: engine Gfx_BillboardDraw — ANCHOR-depth bucket
                     * (w77, the SW render_frame twin): billboard.c:263 projects
                     * ONE point per quad (the ring offset + height = the
                     * diamond's BOTTOM vertex, corner 3 of the converter's
                     * [top,right,left,bottom] emission); the old corner MEAN
                     * sat up to half the diamond height behind the anchor.
                     * A behind-camera anchor carries SZ3 = 0 -> OTZ 0 -> the
                     * `> 32' test drops the quad, exactly the
                     * engine's RotTransPers verdict. Non-cluster MASK quads
                     * (and 48/20 clusters without a (vi&3)==3 corner) take
                     * the W89 (item 4) MAX vertex SZ — Gfx_MeshDraw's
                     * per-quad rule, the SW twin sh1_water.c:3703-3711. */
                    float cz = 0.0f;
                    int bbAnchor = -1;
                    if (it->vcount == 48 || it->vcount == 20) {
                        for (int q = 0; q < nv; q++)
                            if ((vi[q] & 3) == 3) { bbAnchor = (int)vi[q]; break; }
                    }
                    if (bbAnchor >= 0) {
                        cz = xv[it->vbase + bbAnchor].z;
                    } else {
                        /* W89 (item 4): the MAX vertex SZ — Gfx_MeshDraw's
                         * per-quad rule (bodyprog_80056D8C.c:707-718:
                         * field_18 = field_18C[idx0..3] with the three
                         * keep-the-max ifs). A behind corner carries
                         * SZ3 = 0 (the w77 stretch) and never wins the
                         * MAX — exactly the engine's gte_stsz3 FIFO. */
                        for (int q = 0; q < nv; q++) {
                            float zq = xv[it->vbase + vi[q]].z;
                            if (zq > cz) cz = zq;
                        }
                    }
                    int cq8 = sh_f2i_sat(floorf(cz * 256.0f));  /* V44 D-3: RotTransPers OTZ<<2 truncates (billboard.c:263-266); v6 (W63): the defined saturated conversion. w77: a behind anchor is the SZ3 = 0 saturation (z = 0, transform_item2), no sentinel is left to overflow */
                    int cq6 = cq8 >> 2;
                    if (cq6 > 32 && (cq8 & ~3) < farCullQ8) /* engine: >32, STRICT far cull */
                        bucket = cq6 >> 1;
                } else {
                    int mz = 0;
                    for (int q = 0; q < nv; q++) {
                        /* V44 (D-3): per-vertex SZ = gte_stsz3 raw FIFO
                         * (Q8, truncating — bodyprog_80056D8C.c:526-537,
                         * consumed at :706-730 as the MAX-vertex cull)     */
                        int q8 = sh_f2i_sat(floorf(xv[it->vbase + vi[q]].z * 256.0f));
                        /* v6 (W63): defined saturated conversion — the
                         * 4th corner's sx is never checked (only VA/VB/VC
                         * above), so a behind-camera VD feeds its -1e9
                         * sentinel here (SU0203 t=5.5 fired UBSAN on the
                         * raw cast); the saturated INT_MIN keeps the
                         * practical drop it always had. */
                        if (q8 > mz) mz = q8;
                    }
                    if (mz > 0 && mz <= farCullQ8) {
                        if (mz < 32) mz = 32;
                        bucket = it->otBase + (mz >> 3);
                    }
                }
            }
            if (bucket >= 0) {
                /* V45 B2-F1 (W182): the twin's capacity guard
                 * (sh1_water.c:4593-4603) — the ONE unguarded post[]
                 * writer; with the glass/TV reserves already in nPostCap
                 * it can only fire on a schema change that decouples the
                 * overlay binding or a hostile GLB — the shipped
                 * one-string overlay binding makes every reachable family
                 * combo fit. The engine itself can never drop a mesh quad
                 * (its OT is a linked list). */
                if (nPost >= nPostCap) {
                    nMeshOtfDrop++;
                } else {
                    PostEnt pe;
                    memset(&pe, 0, sizeof(pe));
                    pe.bucket = bucket; pe.seq = seq++;
                    pe.kind = 0; pe.item = i;
                    pe.tri0 = k; pe.ntri = isQuad ? 2 : 1;
                    post[nPost++] = pe;
                }
            }
            k += isQuad ? 6 : 3;
        }
    }
    if (nMeshOtfDrop && getenv("FOGPOC_ITDBG"))
        fprintf(stderr, "ITDBG mesh OT overflow: dropped %d quads "
                "(nPostCap=%d)\n", nMeshOtfDrop, nPostCap);

    /* v43: the engine's WorldGfx_Draw order (draw.c:431-446): objects ->
     * chunks -> 2dEffects — shLensFlareExec's compute half (the light
     * screen info + the flare target rate) and the water shimmer prims
     * (the caustic ring + the glint at OT buckets 641/639) join the OT
     * AFTER the mesh quads and BEFORE the GPU walk. The painter walk then
     * layers the ring/glint UNDER the nearer water-floor quads exactly
     * like the engine's far->near OT walk — the v42 bug painted them
     * AFTER the walk = ON TOP of the water floor (the octagonal blob
     * 'lens effect above the water'). */
    fx_lens_exec(fb, R, cam);
    /* W182: the twin's CURRENT form (poc sh1_water.c:4623) passes
     * nPostCap — the W92-n narrow cap (nQuadMax + WEATHER_PARTICLE_COUNT_MAX + 65
     * + 112) was an alignment to the W78-era twin (371a569), and the
     * twin has since grown the cap to the full nPostCap (the fire/
     * acid-smoke/drool/glass-TV reserves). The W92-d drift flag
     * resolves HERE: the HW walk now admits the same kind-6 ring/glint
     * pressure band the SW twin admits. */
    fx_water_zone_collect(fb, R, cam, post, &nPost, &seq, nPostCap);

    qsort(post, (size_t)nPost, sizeof(PostEnt), postent_cmp);

    /* reserve the batch for the worst case, then walk the OT */
    hw_batch_reset();
    if (!hw_batch_reserve((size_t)nQuadMax * 2 + 16)) {
        free(xv); free(post);
        free(sh1xItemMask);
        return 0;
    }
    for (int bi = 0; bi < nPost; bi++) {
        if (post[bi].kind == 7) {           /* W77: the fire quad — the SW OT
                                              * walk's kind-7 arm, DEFERRED */
            if (!hw_fire_push(&post[bi].fdraw)) {
                free(xv); free(post);
                free(sh1xItemMask);
                return 0;
            }
            continue;
        }
        if (post[bi].kind == 5) {           /* v36: the TV paint quad   */
            /* DEFERRED like the weather sprites — the engine's own blit
             * (sh_tvpaint_draw_quad) runs on the CPU after the GPU
             * readback, against the batch-owned g_hwTvq copy; the SW's
             * `tri0 < nTvq` bounds check lives at the replay (g_hwNTvq) */
            if (!hw_sprite_push(5, NULL, NULL, post[bi].tri0)) {
                free(xv); free(post);
                free(sh1xItemMask);   /* the v24 window mask (the #12 arm
                                       * predates it — the branch update
                                       * adds the seam #11 established)  */
                return 0;
            }
            continue;
        }
        if (post[bi].kind == 6) {           /* v43: the water ring/glint */
            /* DEFERRED like the weather sprites/TV quads — the engine's
             * own blits (fx_water_glint_blit / fx_blit_gouraud_tri) run
             * on the CPU after the GPU readback; W89 (item 3) retired
             * their per-pixel fb->z gates — the OT order alone occludes
             * them, exactly the SW walk's kind-6 arm. The FxPrim record
             * lives in the engine's own g_fxPrims global (stable until
             * the next frame's collect). */
            if (!hw_sprite_push(6, NULL, NULL, post[bi].tri0)) {
                free(xv); free(post);
                free(sh1xItemMask);
                return 0;
            }
            continue;
        }
        if (post[bi].kind == 8) {  /* W89: the DR ripple mesh/sprite quad */
            /* DEFERRED like the weather/TV/fire sprites — the engine's
             * own blit pair (fx_water_static_tile + fx_blit_water_quad)
             * runs on the CPU after the GPU readback against the
             * engine's own g_fxWater entry pool (stable until the next
             * frame's collect); the SW arm's `tri0 < g_nFxWater` bounds
             * check lives at the replay. */
            if (!hw_sprite_push(8, NULL, NULL, post[bi].tri0)) {
                free(xv); free(post);
                free(sh1xItemMask);
                return 0;
            }
            continue;
        }
        if (post[bi].kind == 9) {  /* W89: the school water sheet quad */
            /* DEFERRED like the kind-8 quad — the engine's own
             * fx_blit_wsheet_q4 runs on the CPU after the GPU readback
             * against the engine's own g_fxSheet entry pool; the SW
             * arm's `tri0 < g_nFxSheet` bounds check lives at the
             * replay. */
            if (!hw_sprite_push(9, NULL, NULL, post[bi].tri0)) {
                free(xv); free(post);
                free(sh1xItemMask);
                return 0;
            }
            continue;
        }
        if (post[bi].kind != 0) {
            /* DEFERRED sprite entry — the engine's own blit runs on the
             * CPU after the GPU readback (see the header comment)        */
            if (!hw_sprite_push(post[bi].kind, &post[bi].fd, &post[bi].rfd,
                                post[bi].tri0)) {
                free(xv); free(post);
                free(sh1xItemMask);
                return 0;
            }
            continue;
        }
        const DrawItem *it = &sc->item[post[bi].item];
        const MaterialInfo *m = &sc->mat[it->matIdx];
        if (m->texIdx < 0 || m->texIdx >= sc->texCount) continue;
        const TexInfo *t = &sc->tex[m->texIdx];
        if (t->w <= 0) continue;
        const uint8_t *tex = sc->texBlob + t->off;
        /* V44/V45 (PR #14's waterLive half — the twin fog_poc.c:13947
         * form, verbatim): waterLive (the DR/DRU MIZ floor quads) = the
         * forced func_80059E34(1) packet path — 15-bit direct color +
         * ABR-2 SUBTRACTIVE + flat (56,56,56) + fixed bucket 640 =
         * RP_SUB_TEX. V41 C-5: MASK (alphaMode 1) gets its OWN pass value
         * so the z pass writes depth for its ta>0 texels (see
         * hw_push_tri); BLEND (alphaMode 2) stays RP_BLEND_TEX (no depth
         * write). NB: RP_SUB_TEX never reaches hw_push_tri here — the
         * frame-level water gate below falls the whole frame back to the
         * software twin (neither backend implements the dst-read chain);
         * the expression stays twin-verbatim for the day one does.     */
        const PassMode quadPass = m->waterLive ? RP_SUB_TEX
            : ((m->alphaMode == 0) ? RP_OPAQUE
               : ((m->alphaMode == 1) ? RP_MASK_TEX : RP_BLEND_TEX));
        for (int ti = 0; ti < post[bi].ntri && post[bi].tri0 + ti * 3 + 2 < it->icount; ti++) {
            int k = post[bi].tri0 + ti * 3;
            uint32_t ia = sc->idxs[it->ibase + k], ib = sc->idxs[it->ibase + k + 1],
                     ic = sc->idxs[it->ibase + k + 2];
            if (ia >= (uint32_t)it->vcount || ib >= (uint32_t)it->vcount ||
                ic >= (uint32_t)it->vcount) continue;
            RVert *a = xv + it->vbase + ia, *b = xv + it->vbase + ib, *c = xv + it->vbase + ic;
            /* w77 — THE PS1 HAS NO NEAR PLANE (the SW render_frame twin): in
             * ps1 mode a stretched triangle is submitted with whatever SXY
             * its corners carry (a behind corner = the PushSXY edge, SZ3 0)
             * and the GPU-size-limit / degenerate verdicts fall to the push
             * (hw_push_tri, the raster_tri twin). The quad-level OT cull at
             * entry creation already carries the engine's verdicts (an
             * all-behind quad has MAX-vertex OTZ 0 and never reaches here).
             * The --modern pipeline keeps the discard (its 1/z interpolation
             * divides by the corner depth). */
            if (!R->opts.ps1 && (a->z <= 0.05f || b->z <= 0.05f || c->z <= 0.05f)) continue;
            {   /* engine far cull: max vertex SZ (Q8) > field_1C -> drop
                 * (per-quad at entry creation since v15; this per-tri guard
                 * is redundant for the OPAQUE/BLEND entries — their creation
                 * test is the SAME max-vertex conversion — and kept only as
                 * a defensive guard for the MASK/billboard entries, whose
                 * creation test is the CENTER depth (billboard.c:263-266).
                 * V45 audit (E-4): the GTE SZ chain TRUNCATES (RTPS
                 * PushSZ(z>>12), swanstation gte.cpp:659) — the +0.5 round
                 * here diverged from the entry-creation site the moment PR
                 * #149 (D-2/D-3) lands its truncation there: a quad whose
                 * farthest vertex sits in the [trunc==farCullQ8, frac>=0.5]
                 * band (~1.95 mm at the fog far plane) PASSED creation but
                 * had its triangles dropped here — a hole the engine cannot
                 * make (one SZ integer feeds both the cull and the bucket,
                 * bodyprog_80056D8C.c:712-733 + :855-874). Truncate here
                 * too, keeping the guard consistent with the family.      */
                float zm = fmaxf(a->z, fmaxf(b->z, c->z));
                /* w64-s2: the defined saturated conversion — a MASK quad
                 * whose entry passed the CENTER-depth far cull with
                 * cancelling far-front/-sentinel corner depths reaches
                 * this guard with zm*256 past INT_MAX (UBSAN, reproduced
                 * on the mask-cancel GLB); saturated INT_MAX > farCullQ8
                 * drops the tri — exactly the PS1 SZ3-saturation verdict
                 * (PushSZ clamps [0,0xFFFF] -> OTZ 0x3FFF -> far-cull
                 * drop).                                              */
                if (sh_f2i_sat(floorf(zm * 256.0f)) > farCullQ8) continue;
            }
            hw_push_tri(a, b, c, t->w, t->h, quadPass, &R->opts,
                        R->opts.ps1, R->dither, R->enginePixScale,
                        R->enginePixScaleY, m->texIdx);
            (void)tex;
        }
    }
    free(xv); free(post);
    free(sh1xItemMask);   /* v24 window mask (NULL when off) */
    return 1;
}

/* the deferred sprite replay — the engine's own blit functions, in their
 * OT order. W89 (item 3) retired the per-pixel fb->z draw gates: NO blit
 * in this replay reads fb->z — the walk's OT order alone occludes them
 * (the GPU has no per-pixel depth test for these CPU prims; a deferred
 * entry composites over ALL GPU-batched quads instead of only the
 * farther ones — the documented bounded sprite-divergence class). The
 * kind-5 arm is the SW OT walk's TV arm verbatim (the bounds check
 * against the batch-owned count) — sh_tvpaint_draw_quad is the engine's
 * own raster_tri pair. The kind-6 arm is the SW OT walk's water
 * ring/glint arm verbatim (the bounds check against the engine's own
 * g_fxPrims count); the kind-8/9 arms are the SW OT walk's W89 water-FX
 * arms verbatim (the bounds checks against the engine's own
 * g_nFxWater/g_nFxSheet counts) — fx_water_static_tile +
 * fx_blit_water_quad / fx_blit_wsheet_q4 are the engine's own CPU blits
 * against its own g_fxWater/g_fxSheet entry pools.                   */
static void hw_replay_sprites(Frame *fb, const Renderer *R) {
    for (size_t i = 0; i < g_hwNSprite; i++) {
        const HwSprite *s = &g_hwSprites[i];
        /* W79 (twin): the particle blitters take the render's quantize/
         * dither pair — the SAME gates the SW OT walk passes (sh1_water.c
         * render_frame) and this file's own hw_push_tri mesh path uses. */
        if (s->kind == 1) snow_blit_flake(fb, &s->fd, R->opts.ps1, R->dither);
        else if (s->kind == 2) rain_blit_streak(fb, &s->rfd, R->opts.ps1, R->dither);
        else if (s->kind == 3) rain_blit_splash(fb, &s->rfd, R->opts.ps1, R->dither);
        else if (s->kind == 4) rain_blit_streak(fb, &s->rfd, R->opts.ps1, R->dither);
        else if (s->kind == 5) {           /* v36: the TV paint quad   */
            if (s->tri0 >= 0 && s->tri0 < g_hwNTvq)
                sh_tvpaint_draw_quad(fb, R, &g_hwTvq[s->tri0]);
        }
        else if (s->kind == 7) {           /* W77: the fire quad — the SW OT
                                              * walk's kind-7 arm verbatim */
            fire_blit_quad(fb, &s->fdraw, R->opts.ps1, R->dither,
                           R->enginePixScale, R->enginePixScaleY);
        }
        else if (s->kind == 6) {           /* v43: the water ring/glint */
            if (s->tri0 >= 0 && s->tri0 < g_nFxPrims) {
                const FxPrim *fp = &g_fxPrims[s->tri0];
                if (fp->kind == 2)
                    /* W88-h (twin): the engine's blitters gained the
                     * quantize/dither pair — this replay arm passes the
                     * SAME R->opts.ps1/R->dither gates the SW OT walk's
                     * kind-6 arm (sh1_water.c render_frame) passes. */
                    fx_water_glint_blit(fb, fp->x[0], fp->y[0],
                                        fp->c[0][0], fp->c[1][0],
                                        fp->c[2][0], R->opts.ps1, R->dither);
                else
                    /* W89 (item 3, the seam port): the 13-arg form — the
                     * retired depthM arg + FxPrim member are GONE (the
                     * per-pixel fb->z gate the hardware never had); the
                     * SW walk's kind-6 arm passes semi = fp->kind,
                     * quantize = R->opts.ps1, dither = R->dither. */
                    fx_blit_gouraud_tri(fb, fp->x[0], fp->y[0], fp->c[0],
                                       fp->x[1], fp->y[1], fp->c[1],
                                       fp->x[2], fp->y[2], fp->c[2],
                                       fp->kind, R->opts.ps1, R->dither);
            }
        }
        else if (s->kind == 8) {  /* W89: the DR ripple mesh/sprite quad */
            if (s->tri0 >= 0 && s->tri0 < g_nFxWater) {
                const FxWaterQuad *w = &g_fxWater[s->tri0];
                unsigned short tile[32][32];
                fx_water_static_tile(w->sel, w->mesh, tile);
                fx_blit_water_quad(fb, w->sx, w->sy, tile,
                                   w->u0, w->v0, w->u1, w->v1,
                                   w->r, w->g, w->b, w->abr,
                                   R->opts.ps1, R->dither);
            }
        }
        else if (s->kind == 9) {  /* W89: the school water sheet quad */
            if (s->tri0 >= 0 && s->tri0 < g_nFxSheet) {
                const FxSheetQuad *w = &g_fxSheet[s->tri0];
                fx_blit_wsheet_q4(fb, w->sx, w->sy, w->clutRow,
                                  w->u0, w->v0, w->u1, w->v1,
                                  w->cr, w->cg, w->cb,
                                  R->opts.ps1, R->dither);
            }
        }
    }
}

/* ==========================================================================
 * the public seam — called from run_window_android's dispatch (the three
 * render_frame call sites). backend: 0 software, 1 GLES, 2 Vulkan.
 * ========================================================================*/
static int g_sh1_hw_backend = 0;    /* 0 sw (default), 1 gles, 2 vk */
static int g_sh1_hw_inited = 0;

void sh1_hw_set_backend(int backend) {
    if (backend < 0 || backend > 2) backend = 0;
    if (backend == g_sh1_hw_backend) return;
    if (g_sh1_hw_inited) {
        if (g_sh1_hw_backend == 1) gles_hw_shutdown();
        else if (g_sh1_hw_backend == 2) sh1_vk_hw_shutdown();
        g_sh1_hw_inited = 0;
    }
    g_sh1_hw_backend = backend;
}

int sh1_hw_get_backend(void) { return g_sh1_hw_backend; }

/* the render_frame substitution (also the harness's entry point) */
void sh1_hw_render(LiveApp *A, const CamPose *cam) {
    Frame *fb = &A->fb;
    Renderer *R = &A->R;
    if (g_sh1_hw_backend == 0) {
        render_frame(fb, R, cam);
        return;
    }
    /* lazy init (needs the loaded Scene + fb dims) */
    if (!g_sh1_hw_inited) {
        int ok = 0;
        if (g_sh1_hw_backend == 1) {
            ok = gles_hw_init(fb->w, fb->h, R->sc);
        } else if (g_sh1_hw_backend == 2) {
            HwTex *tex = NULL;
            int n = R->sc->texCount;
            if (n > 0) {
                tex = (HwTex *)malloc((size_t)n * sizeof(HwTex));
                if (tex) {
                    for (int i = 0; i < n; i++) {
                        tex[i].off = R->sc->tex[i].off;
                        tex[i].w = R->sc->tex[i].w;
                        tex[i].h = R->sc->tex[i].h;
                    }
                }
            }
            ok = sh1_vk_hw_init(fb->w, fb->h, R->sc->texBlob, tex, n);
            free(tex);
        }
        if (!ok) {
            HWLOGE("backend %d init failed — falling back to software",
                   g_sh1_hw_backend);
            g_sh1_hw_backend = 0;
            render_frame(fb, R, cam);
            return;
        }
        g_sh1_hw_inited = 1;
        HWLOGI("hardware backend %d initialized (%dx%d)",
               g_sh1_hw_backend, fb->w, fb->h);
    }
    /* v48 WAN-1: the TV flicker pad (g_tvpaint_pad, D_800DB924.pad) is
     * persistent engine state that sh_tvpaint_collect advances EXACTLY
     * ONCE per rendered frame (the engine's func_800D7718 rule — the
     * source of the 188/164 & 0xB bright/dim flicker phase). hw_build_batch
     * runs the collect at the engine's position (WA2-3); when the frame
     * later FAILS — batch OOM/overflow at the reserve or sprite pushes,
     * or the GPU frame render failing (context loss) — the SW fallback
     * render_frame re-runs the WHOLE collect and the pad would advance
     * TWICE in one frame: on persistently failing GPU frames the flicker
     * sequence skips a phase every frame. Snapshot the pad before the
     * batch and roll it back at both fallback sites below — the
     * re-entered collect is then the frame's single advance, exactly the
     * pure-SW frame's net state. (The batch's OTHER collect-side calls
     * need no rollback: sh1x_anims_draw_apply is idempotent per frame by
     * construction, and fx_lens_exec / fx_water_zone_collect only append
     * to the frame-local OT/prim lists — audited idempotent, untouched.
     * The W89 sh1x_water_fx_collect is the same class: it resets +
     * refills the engine's own g_fxWater/g_fxSheet entry pools per frame
     * and appends to the same frame-local post[] list — a fallback's
     * re-run re-fills both identically, and hw_replay_sprites only runs
     * on GPU success.)                                                */
    const int tvpad0 = g_tvpaint_pad;
    /* build the batch (the engine's own walk) */
    if (!hw_build_batch(fb, R, cam)) {
        g_tvpaint_pad = tvpad0;   /* WAN-1: undo the batch's pad advance */
        render_frame(fb, R, cam);
        return;
    }
    if (getenv("HW_DEBUG_BATCH")) {
        HWLOGI("batch: nInst=%zu nZInst=%zu (first 3):",
               g_hwBatch.nInst, g_hwBatch.nZInst);
        for (int k = 0; k < 3 && (size_t)k < g_hwBatch.nInst; k++) {
            HwVert *v = &g_hwBatch.verts[k * 3];
            HwInst *m = &g_hwBatch.insts[k];
            HWLOGI("  tri%d v0=(%.1f,%.1f z=%.2f) flags=%d dda=%d layer=%d tw=%d",
                   k, v[0].sx, v[0].sy, v[0].z, m->flags, m->useDDA, m->layer, m->texW);
        }
    }
    /* GPU render + readback into fb->rgb / fb->z */
    int ok = 0;
    if (g_sh1_hw_backend == 1)
        ok = gles_hw_render(fb, R);
    else if (g_sh1_hw_backend == 2) {
        uint8_t cr = R->fogEnabled ? R->fog->fogColor[0] : 16;
        uint8_t cg = R->fogEnabled ? R->fog->fogColor[1] : 16;
        uint8_t cb = R->fogEnabled ? R->fog->fogColor[2] : 16;
        ok = sh1_vk_hw_render(fb->rgb, fb->z, fb->w, fb->h, cr, cg, cb);
    }
    if (!ok) {
        HWLOGE("hardware frame failed — falling back to software (this frame)");
        g_tvpaint_pad = tvpad0;   /* WAN-1: same rollback — the SW re-render
                                   * re-runs sh_tvpaint_collect; the batch
                                   * build's advance must not double it */
        render_frame(fb, R, cam);
        return;
    }
    /* the engine's own CPU tail: sprites (the deferred blits, in their
     * OT order — the W89 form: no per-pixel z-gates), the
     * WorldGfx_2dEffectsDraw brightness overlay, the diag counter */
    hw_replay_sprites(fb, R);
    /* ---- v26 SH1X v3: LENS FLARE + WATER SHIMMER pass --------------------
     * Engine order: shLensFlareExec runs INSIDE WorldGfx_2dEffectsDraw
     * (before the GPU walk) computing the target rate + the occlusion
     * seed; shLensFlareDraw runs AFTER DrawSync (game_main.c:223) adding
     * the sprites at the FRONT OT slots (org[1], depth_ot+7). In the PoC
     * the whole flare paint happens here — after the mesh OT walk, before
     * the brightness overlay — which preserves the engine's LAYERING
     * (flare sprites paint OVER the scene). W89 (item 3 of the W88 §9
     * list): the WATER half no longer paints here. The caustic ring/glint
     * ride the walk at their fixed buckets 641/639 (kind 6, v43) and the
     * ripple/sheet prims at their biased water buckets (kinds 8/9,
     * collected in the func_8005E89C phase) — ordered against the meshes
     * by the engine's whole-prim OT rule, no per-pixel fb->z gates; on
     * this seam they replay through hw_replay_sprites above. Only the
     * FLARE sprites remain a post-walk paint = the engine's front slot
     * (org[1] chain, lens_flare.c:328). All gated by the GLB's SH1X v3
     * fields (absent = off).                                         */
    fx_pass(fb, R, cam);
    /* W87-B (V45 W2-F4): the LIGHT OVERLAY under stage — the 48
     * subtractive G4 rings + the 16 F4 border edges (engine org[1],
     * light_overlap.c:368-387 under the tpages[0] SUBTRACTIVE DR) —
     * painted OVER the flare's front-OT sprites and the water fx (the
     * engine's bucket-1 chain draws them after the sprites), UNDER the
     * brightness G4 and the additive fans (bucket 0). The twin's tail
     * has called this since W87-B (sh1_water.c:4137); the HW tail
     * predates W87-B and only ever took W87-I's shader-side work — on
     * light-overlay-active rooms (g_fxOv.on) the GLES/Vulkan backends
     * missed the whole overlay. The stages are pure CPU blits over
     * fb->rgb — the seam calls them verbatim, the twin's order 1:1. */
    fx_light_overlap_under(fb, R, cam);
    if (getenv("FOGPOC_FXDBG"))
        fprintf(stderr, "[fx] field_0=%d lensFlareInt=%d lightModeGate=%d "
                "fi=%d spotInt=%d nowRate=%d tgt=%d sync=%d angZ=%d scrL=(%d,%d,%d)\n",
                R->env->field_0, R->env->cur.flashlightLensFlareIntensity,
                (R->env->field_0 == SHENUM_1) &&
                (R->env->cur.flashlightLensFlareIntensity != 0),
                R->env->flashlightIntensity, R->env->light.intensity,
                g_flaresys.nowEffRate, g_flaresys.tgtEffRate,
                g_flaresys.syncDrawExecF, g_flaresys.scrLAngZ,
                g_flaresys.scrLPos[0], g_flaresys.scrLPos[1], g_flaresys.scrLPos[2]);
    if (R->env && R->env->screenBrightness > 0) {
        int br5 = R->env->screenBrightness >> 3;
        uint8_t *rgb = fb->rgb;
        for (size_t i = 0; i < (size_t)fb->w * fb->h; i++) {
            int r = (rgb[i * 3] >> 3) + br5;
            int g = (rgb[i * 3 + 1] >> 3) + br5;
            int b = (rgb[i * 3 + 2] >> 3) + br5;
            if (r > 31) r = 31;
            if (g > 31) g = 31;
            if (b > 31) b = 31;
            rgb[i * 3]     = (uint8_t)((r << 3) | (r >> 2));
            rgb[i * 3 + 1] = (uint8_t)((g << 3) | (g >> 2));
            rgb[i * 3 + 2] = (uint8_t)((b << 3) | (b >> 2));
        }
    }
    /* W87-B (V45 W2-F4, stage 2): the LIGHT OVERLAY fan stage — the 16
     * additive G3 fans (engine org[0] under the tpages[1] ADDITIVE DR —
     * the bucket-0 TAIL of the OT walk: painted LAST, over everything
     * incl. the brightness G4, light_overlap.c:351-360). The twin's
     * tail calls this right after the brightness block
     * (sh1_water.c:4174) — the same order here. (The twin continues
     * with the W90b/W96 cutscene UI layer, sh1_cutscene_ui_draw at
     * sh1_water.c:4181 — the HW tail still lacks it; flagged for the
     * owning wave, NOT silently ported here: the cutscene surface's
     * Android presentation is the primary's call.) */
    fx_light_overlap_fans(fb, R, cam);
    g_dbgFrame++;
}

void sh1_hw_shutdown(void) {
    /* teardown ONLY the matching backend: the Swanstation loader's
     * UnloadVulkanLibrary() DECREMENTS its ref count UNCONDITIONALLY and
     * dlclose()s — calling it without a prior LoadVulkanLibrary() (e.g.
     * a pure-software boot) dlclose(NULL)s and SEGFAULTS (found by the
     * backend-switch harness, BACKEND_SEQ=sw). A half-started backend of
     * a DIFFERENT id is cleaned by its own init-failure path.          */
    if (g_sh1_hw_backend == 1) gles_hw_shutdown();
    else if (g_sh1_hw_backend == 2) sh1_vk_hw_shutdown();
    g_sh1_hw_inited = 0;
    g_sh1_hw_backend = 0;
    hw_batch_free();
}

#endif /* SH1_HW_RENDER */
#endif /* SH1_HW_RENDER_C */
