#!/bin/bash
# W94-G (the W93 queue item 6 close): THE REPRODUCIBLE ANDROID GRAFT GATE.
#
# Host-compiles the wallpaper twin's Android surface (the __ANDROID__
# backend graft in sh1_main.c + the SH1_HW_RENDER GLES3 seam in
# sh1_hw_render.c + sh1_jni.c) on a plain Linux box, against the
# committed NDK-header stubs in bench/android_stubs/ — the W92-d/W92-n
# recipe (previously carried out-of-tree in w92d_regen/hwstub), now
# reproducible from the repo itself.
#
# Gates:
#   1. unity TU   cc -fsyntax-only -D__ANDROID__ -DSH1_HW_RENDER=1
#                 -> EXIT=0, 0 errors, 0 warnings
#   2. sh1_jni.c  same flags + -DSH1_JNI_CLASS=<the doodle package>
#                 -> EXIT=0, 0 errors, 0 warnings
#   3. nm         the 17 sh1_android_* bridges (T) + the graft statics
#                 (run_window_android, sh_env_transition_start) + g_hwBatch
#                 + the sh1_hw_{set_backend,render,shutdown,get_backend}
#                 seam API on the compiled object
#   4. nm         the W95-P3 AUDIO surface: the unity TU exports the
#                 sh1_audio_* getters the JNI TU externs (8), and
#                 sh1_jni.c's own object carries the 9 nativeAudio*
#                 bridges + the full 29-strong Java_ bridge set (20 lifecycle + 9 audio)
#
# Usage: bash bench/android_host_compile.sh   (from the repo root)
set -e
cd "$(dirname "$0")/.."     # repo root
CC="${CC:-cc}"
STUBS="bench/android_stubs"
CFLAGS="-std=gnu99 -D__ANDROID__ -DSH1_HW_RENDER=1 -Wall -Wextra -Wno-unused-parameter"

echo "== gate 1: the unity TU (fog_poc.c) under the Android flag set =="
w1=$(mktemp); $CC -fsyntax-only $CFLAGS -I app/src/main/cpp -I "$STUBS" \
    app/src/main/cpp/fog_poc.c 2> "$w1"; rc=$?
[ $rc -eq 0 ] || { cat "$w1"; rm -f "$w1"; echo "   FAIL rc=$rc"; exit 1; }
[ -s "$w1" ] && { cat "$w1"; rm -f "$w1"; echo "   FAIL: warnings"; exit 1; }
rm -f "$w1"; echo "   EXIT=0, 0 errors, 0 warnings"

echo "== gate 2: sh1_jni.c (the JNI bootstrap) =="
w2=$(mktemp); $CC -fsyntax-only $CFLAGS -DSH1_JNI_CLASS=xyz_zedler_patrick_doodle_service_Sh1Native \
    -I app/src/main/cpp -I "$STUBS" app/src/main/cpp/sh1_jni.c 2> "$w2"; rc=$?
[ $rc -eq 0 ] || { cat "$w2"; rm -f "$w2"; echo "   FAIL rc=$rc"; exit 1; }
[ -s "$w2" ] && { cat "$w2"; rm -f "$w2"; echo "   FAIL: warnings"; exit 1; }
rm -f "$w2"; echo "   EXIT=0, 0 errors, 0 warnings"

echo "== gate 3: nm — the 17 bridges + the graft statics + the HW seam =="
# NOTE: the -c object pass (unlike the -fsyntax-only gates above, which stop
# at the front end) reports the 2 EXPECTED -Wunused-function notes for the
# desktop SDL/X11 backends — dead on Android by the v33.8-WP dispatch arm
# (run_realtime -> run_window_android). Not an error; documented since the
# W92-n recipe.
$CC -c $CFLAGS -I app/src/main/cpp -I "$STUBS" \
    app/src/main/cpp/fog_poc.c -o bench/w94g_graft_probe.o
n=$(nm bench/w94g_graft_probe.o | grep -c ' T sh1_android_')
echo "   sh1_android_ bridges: $n/17"
[ "$n" = "17" ] || { echo "   FAIL: expected 17"; exit 1; }
nm bench/w94g_graft_probe.o | grep -E ' (t|T|B|b|d) (run_window_android|sh_env_transition_start|g_hwBatch|sh1_hw_set_backend|sh1_hw_render|sh1_hw_shutdown|sh1_hw_get_backend)$'

echo "== gate 4: nm — the W95-P3 audio surface + the W99-G BGM surface =="
# the unity TU must export every getter sh1_jni.c externs (the Android
# AudioTrack path is fed purely through this seam)
for sym in sh1_audio_bed_start sh1_audio_bed_stop sh1_audio_mute \
           sh1_audio_muted sh1_audio_status sh1_audio_voice_count \
           sh1_audio_voice_pcm sh1_audio_bed_row; do
    nm bench/w94g_graft_probe.o | grep -q " T $sym\$" \
        || { echo "   FAIL: $sym not exported by the unity TU"; exit 1; }
done
echo "   sh1_audio_* getters: 8/8"
# W99-G: the 7 sh1_bgm_* getters the nativeBgm* bridges extern (the KDT
# BGM consumer's parsed-state surface)
for sym in sh1_bgm_event_count sh1_bgm_kdt_name sh1_bgm_loop_start_time \
           sh1_bgm_loop_end_time sh1_bgm_event_get \
           sh1_bgm_event_voice_get sh1_bgm_voice_pcm; do
    nm bench/w94g_graft_probe.o | grep -q " T $sym\$" \
        || { echo "   FAIL: $sym not exported by the unity TU"; exit 1; }
done
echo "   sh1_bgm_* getters: 7/7"
# the JNI TU's own object: the 9 nativeAudio + the 7 nativeBgm bridges +
# the full Java_ set.
# -Wno-format-truncation/-Wno-format mirror the APK CMake target's own
# compile options (app/src/main/cpp/CMakeLists.txt) — the glbPathBuf
# snprintf in start() is sized 600 by design and known-truncation-safe
# there since the W66 base.
$CC -c $CFLAGS -Wno-format-truncation -Wno-format \
    -DSH1_JNI_CLASS=xyz_zedler_patrick_doodle_service_Sh1Native \
    -I app/src/main/cpp -I "$STUBS" \
    app/src/main/cpp/sh1_jni.c -o bench/w95p3_jni_probe.o
na=$(nm bench/w95p3_jni_probe.o | grep -c ' T Java_.*_nativeAudio')
echo "   nativeAudio* JNI bridges: $na/9"
[ "$na" = "9" ] || { echo "   FAIL: expected 9 nativeAudio bridges"; exit 1; }
nb=$(nm bench/w95p3_jni_probe.o | grep -c ' T Java_.*_nativeBgm')
echo "   nativeBgm* JNI bridges: $nb/7"
[ "$nb" = "7" ] || { echo "   FAIL: expected 7 nativeBgm bridges"; exit 1; }
jb=$(nm bench/w95p3_jni_probe.o | grep -c ' T Java_')
echo "   Java_ bridges total: $jb"
[ "$jb" = "36" ] || { echo "   FAIL: expected 36 Java_ bridges"; exit 1; }
echo "ANDROID GRAFT GATE: PASS"
rm -f bench/w94g_graft_probe.o bench/w95p3_jni_probe.o
