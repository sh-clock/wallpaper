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
echo "ANDROID GRAFT GATE: PASS"
rm -f bench/w94g_graft_probe.o
