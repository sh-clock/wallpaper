/* W94-G: the EGL extension stub (companion of bench/android_stubs/EGL/egl.h).
 * The engine carries its own #ifndef fallback for the one extension constant
 * it uses (EGL_PLATFORM_SURFACELESS_MESA, sh1_hw_render.c:74-76) — this
 * header only needs to exist so the include itself resolves on host. */
#ifndef SH1_BENCH_EGL_EGLEXT_H
#define SH1_BENCH_EGL_EGLEXT_H
#include <EGL/egl.h>
#ifndef EGL_PLATFORM_SURFACELESS_MESA
#define EGL_PLATFORM_SURFACELESS_MESA 0x31DD
#endif
#endif /* SH1_BENCH_EGL_EGLEXT_H */
