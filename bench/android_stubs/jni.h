/* W94-G (the W93 queue item 6 close): the JNI host-compile stub — the
 * desktop stand-in for the NDK's <jni.h> for the sh1_jni.c gate.
 * Declarations + the JNIEnv function-table subset sh1_jni.c actually
 * calls (GetStringUTFChars / ReleaseStringUTFChars / NewDoubleArray /
 * NewIntArray / SetDoubleArrayRegion / SetIntArrayRegion). The real
 * table comes from libart on device; the gate is cc -fsyntax-only.
 *
 * W95-P3: + NewStringUTF / NewShortArray / SetShortArrayRegion (the
 * audio surface's status/JSON strings + the PCM16 short[] payload). */
#ifndef SH1_BENCH_JNI_H
#define SH1_BENCH_JNI_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define JNIEXPORT
#define JNICALL

typedef uint8_t jboolean;
typedef int8_t jbyte;
typedef uint16_t jchar;
typedef int16_t jshort;
typedef int32_t jint;
typedef int64_t jlong;
typedef float jfloat;
typedef double jdouble;
typedef jint jsize;

typedef void *jobject;          /* the JNI reference handles            */
typedef jobject jclass;
typedef jobject jstring;
typedef jobject jarray;
typedef jarray jdoubleArray;
typedef jarray jintArray;
typedef jarray jshortArray;      /* W95-P3: the PCM16 voice payload */

#define JNI_FALSE 0
#define JNI_TRUE 1

/* the C form (jni.h's C mode): JNIEnv IS the interface pointer, declared
 * BEFORE the table so the slots' JNIEnv* parameters type-check exactly
 * as on device — the engine's (*env)->fn(env, ...) calls. */
struct JNINativeInterface;
typedef const struct JNINativeInterface *C_JNIEnv;
typedef const struct JNINativeInterface *JNIEnv;

struct JNINativeInterface {
    /* the slots the engine's JNI TU dereferences (only these are called,
     * so only these are declared; host use is compile-only) */
    jdoubleArray (*NewDoubleArray)(JNIEnv *, jsize);
    jintArray (*NewIntArray)(JNIEnv *, jsize);
    jshortArray (*NewShortArray)(JNIEnv *, jsize);   /* W95-P3 */
    void (*SetDoubleArrayRegion)(JNIEnv *, jdoubleArray, jsize,
                                 jsize, const jdouble *);
    void (*SetIntArrayRegion)(JNIEnv *, jintArray, jsize, jsize,
                              const jint *);
    void (*SetShortArrayRegion)(JNIEnv *, jshortArray, jsize, jsize,
                                const jshort *);     /* W95-P3 */
    const char *(*GetStringUTFChars)(JNIEnv *, jstring, jboolean *);
    void (*ReleaseStringUTFChars)(JNIEnv *, jstring, const char *);
    jstring (*NewStringUTF)(JNIEnv *, const char *); /* W95-P3 */
};

#ifdef __cplusplus
}
#endif
#endif /* SH1_BENCH_JNI_H */
