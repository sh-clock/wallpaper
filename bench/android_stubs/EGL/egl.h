/* W94-G (the W93 queue item 6 close): the EGL host-compile stub — the
 * Android graft gate's desktop stand-in for the NDK's <EGL/egl.h>.
 *
 * The graft seam (sh1_main.c's __ANDROID__ backend + sh1_hw_render.c's
 * GLES3 path) must host-compile under -D__ANDROID__ -DSH1_HW_RENDER=1 so
 * the twin's Android surface stays verifiable on a plain Linux box (the
 * W92-d/W92-n recipe, previously carried out-of-tree in w92d_regen/
 * hwstub — now committed, the reproducible graft gate).
 *
 * Declarations only: the gate is cc -fsyntax-only / -c (no link). The
 * real definitions come from libEGL.so on device. Every signature is
 * the NDK's exact form (khronos EGL 1.5 header shapes, the pbuffer +
 * surfaceless subset sh1_hw_render.c actually calls — nothing more). */
#ifndef SH1_BENCH_EGL_EGL_H
#define SH1_BENCH_EGL_EGL_H

#include <stdint.h>
#include <stddef.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef void *EGLNativeDisplayType;   /* Android: gbm/void           */
typedef void *EGLNativePixmapType;
typedef void *EGLNativeWindowType;
typedef void *EGLDisplay;
typedef void *EGLSurface;
typedef void *EGLContext;
typedef void *EGLConfig;
typedef unsigned int EGLBoolean;
typedef int32_t EGLint;
typedef unsigned int EGLenum;
typedef intptr_t EGLAttrib;

#define EGLAPIENTRY
#define EGLAPI extern

#define EGL_FALSE 0
#define EGL_TRUE 1
#define EGL_SUCCESS 0x3009
#define EGL_DEFAULT_DISPLAY ((EGLNativeDisplayType)0)
#define EGL_NO_DISPLAY ((EGLDisplay)0)
#define EGL_NO_CONTEXT ((EGLContext)0)
#define EGL_NO_SURFACE ((EGLSurface)0)
#define EGL_NONE 0x3038
#define EGL_PBUFFER_BIT 0x0001
#define EGL_SURFACE_TYPE 0x3033
#define EGL_RENDERABLE_TYPE 0x3040
#define EGL_RED_SIZE 0x3024
#define EGL_GREEN_SIZE 0x3023
#define EGL_BLUE_SIZE 0x3022
#define EGL_CONTEXT_CLIENT_VERSION 0x3098
#define EGL_WIDTH 0x3057
#define EGL_HEIGHT 0x3056
#define EGL_OPENGL_ES_API 0x30A0
#define EGL_OPENGL_ES3_BIT 0x0040

typedef void (*EGLAPIENTRY __eglMustCastToProperFunctionPointerType)(void);

EGLAPI EGLBoolean eglChooseConfig(EGLDisplay dpy, const EGLint *attrib_list,
                                  EGLConfig *configs, EGLint config_size,
                                  EGLint *num_config);
EGLAPI EGLBoolean eglBindAPI(EGLenum api);
EGLAPI EGLContext eglCreateContext(EGLDisplay dpy, EGLConfig config,
                                   EGLContext share_context,
                                   const EGLint *attrib_list);
EGLAPI EGLSurface eglCreatePbufferSurface(EGLDisplay dpy, EGLConfig config,
                                          const EGLint *attrib_list);
EGLAPI EGLBoolean eglDestroyContext(EGLDisplay dpy, EGLContext ctx);
EGLAPI EGLBoolean eglDestroySurface(EGLDisplay dpy, EGLSurface surface);
EGLAPI EGLDisplay eglGetDisplay(EGLNativeDisplayType display_id);
EGLAPI EGLDisplay eglGetPlatformDisplay(EGLenum platform,
                                        EGLNativeDisplayType display_id,
                                        const EGLAttrib *attrib_list);
EGLAPI __eglMustCastToProperFunctionPointerType eglGetProcAddress(
    const char *procname);
EGLAPI EGLBoolean eglInitialize(EGLDisplay dpy, EGLint *major, EGLint *minor);
EGLAPI EGLBoolean eglMakeCurrent(EGLDisplay dpy, EGLSurface draw,
                                 EGLSurface read, EGLContext ctx);
EGLAPI EGLBoolean eglTerminate(EGLDisplay dpy);

#ifdef __cplusplus
}
#endif
#endif /* SH1_BENCH_EGL_EGL_H */
