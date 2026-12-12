/* W94-G (the W93 queue item 6 close): the ANativeWindow-JNI host-compile
 * stub — the desktop stand-in for the NDK's <android/native_window_jni.h>
 * (the two surface-bridge entry points sh1_jni.c calls; the definitions
 * come from libandroid on device — this gate is compile-only). The
 * ANativeWindow type itself is bench/android_stubs/android/native_window.h.
 */
#ifndef SH1_BENCH_NATIVE_WINDOW_JNI_STUB_H
#define SH1_BENCH_NATIVE_WINDOW_JNI_STUB_H

#include <jni.h>
#include <android/native_window.h>

#ifdef __cplusplus
extern "C" {
#endif

ANativeWindow *ANativeWindow_fromSurface(JNIEnv *env, jobject surface);
void ANativeWindow_release(ANativeWindow *window);

#ifdef __cplusplus
}
#endif
#endif /* SH1_BENCH_NATIVE_WINDOW_JNI_STUB_H */
