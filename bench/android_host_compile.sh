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
#                 sh1_audio_* getters the JNI TU externs (8 + W107's 2
#                 master-volume pair), and sh1_jni.c's own object carries
#                 the nativeAudio* bridges (9 + W107's 2) + the full
#                 Java_ bridge set
#
# Usage: bash bench/android_host_compile.sh   (from the repo root)
#
# W173: the silent-death repair. The script runs under `set -e`, and
# THREE command shapes die WITHOUT their FAIL diagnostics when they
# fail: a bare `$CC ...; rc=$?` (the set -e exit fires before the rc
# check runs, so the captured stderr is never cat-ed), a bare
# `$CC -c ...` object pass, and `n=$(nm ... | grep -c ...)` (grep -c
# exits 1 on ZERO matches — exactly the severed-graft case the gate
# exists to catch: the count line never printed, the script just
# stopped). Every such site now captures its rc (|| rc=$? / || true)
# and lets the explicit FAIL branch report.
set -e
cd "$(dirname "$0")/.."     # repo root
CC="${CC:-cc}"
STUBS="bench/android_stubs"
CFLAGS="-std=gnu99 -D__ANDROID__ -DSH1_HW_RENDER=1 -Wall -Wextra -Wno-unused-parameter"

echo "== gate 1: the unity TU (fog_poc.c) under the Android flag set =="
w1=$(mktemp); rc=0; $CC -fsyntax-only $CFLAGS -I app/src/main/cpp -I "$STUBS" \
    app/src/main/cpp/fog_poc.c 2> "$w1" || rc=$?
[ $rc -eq 0 ] || { cat "$w1"; rm -f "$w1"; echo "   FAIL rc=$rc"; exit 1; }
[ -s "$w1" ] && { cat "$w1"; rm -f "$w1"; echo "   FAIL: warnings"; exit 1; }
rm -f "$w1"; echo "   EXIT=0, 0 errors, 0 warnings"

echo "== gate 2: sh1_jni.c (the JNI bootstrap) =="
w2=$(mktemp); rc=0; $CC -fsyntax-only $CFLAGS -DSH1_JNI_CLASS=xyz_zedler_patrick_doodle_service_Sh1Native \
    -I app/src/main/cpp -I "$STUBS" app/src/main/cpp/sh1_jni.c 2> "$w2" || rc=$?
[ $rc -eq 0 ] || { cat "$w2"; rm -f "$w2"; echo "   FAIL rc=$rc"; exit 1; }
[ -s "$w2" ] && { cat "$w2"; rm -f "$w2"; echo "   FAIL: warnings"; exit 1; }
rm -f "$w2"; echo "   EXIT=0, 0 errors, 0 warnings"

echo "== gate 3: nm — the 17 bridges + the graft statics + the HW seam =="
# NOTE: the -c object pass (unlike the -fsyntax-only gates above, which stop
# at the front end) reports the 2 EXPECTED -Wunused-function notes for the
# desktop SDL/X11 backends — dead on Android by the v33.8-WP dispatch arm
# (run_realtime -> run_window_android). Not an error; documented since the
# W92-n recipe.
rc=0; $CC -c $CFLAGS -I app/src/main/cpp -I "$STUBS" \
    app/src/main/cpp/fog_poc.c -o bench/w94g_graft_probe.o || rc=$?
[ $rc -eq 0 ] || { echo "   FAIL: the unity TU object pass rc=$rc (see above)"; exit 1; }
# W173: 18 bridges = the pre-W143 17 + sh1_android_set_hw (the --hw argv
# re-route the graft re-home introduced — sh1_android_glue.c)
n=$(nm bench/w94g_graft_probe.o | grep -c ' T sh1_android_' || true)
echo "   sh1_android_ bridges: $n/18"
[ "$n" = "18" ] || { echo "   FAIL: expected 18"; exit 1; }
nm bench/w94g_graft_probe.o | grep -E ' (t|T|B|b|d) (run_window_android|sh_env_transition_start|g_hwBatch|sh1_hw_set_backend|sh1_hw_render|sh1_hw_shutdown|sh1_hw_get_backend)$' \
    || { echo "   FAIL: the graft statics / HW seam are missing from the object"; exit 1; }

echo "== gate 4: nm — the W95-P3 audio surface + the W99-G BGM surface =="
# the unity TU must export every getter sh1_jni.c externs (the Android
# AudioTrack path is fed purely through this seam) — W107 adds the
# master-volume pair
for sym in sh1_audio_bed_start sh1_audio_bed_stop sh1_audio_mute \
           sh1_audio_muted sh1_audio_master_volume \
           sh1_audio_master_volume_get sh1_audio_status \
           sh1_audio_voice_count sh1_audio_voice_pcm sh1_audio_bed_row; do
    nm bench/w94g_graft_probe.o | grep -q " T $sym\$" \
        || { echo "   FAIL: $sym not exported by the unity TU"; exit 1; }
done
echo "   sh1_audio_* getters: 10/10"
# the W106 cutscene-audio stack + the W110/W111 XA surface the
# sh1_main.c arm/registration sites and sh1_jni.c's nativeAudioCutsceneXa*
# bridges call (the unity TU's own consumers — the export check proves the
# carry compiled; W111's xa_count/xa_row pair is the twin-side seam the
# Java voiceline scheduler polls)
for sym in sh1_audio_cutscene_arm sh1_audio_cutscene_disarm \
           sh1_audio_cutscene_tick sh1_audio_cutscene_active \
           sh1_audio_cutscene_song \
           sh1_audio_cutscene_xa_resolve \
           sh1_audio_xa_register \
           sh1_audio_cutscene_xa_count \
           sh1_audio_cutscene_xa_row; do
    nm bench/w94g_graft_probe.o | grep -q " T $sym\$" \
        || { echo "   FAIL: $sym not exported by the unity TU"; exit 1; }
done
echo "   sh1_audio_cutscene_*/xa (W106+W110+W111): 8/8"
# W99-G: the sh1_bgm_* getters the nativeBgm* bridges extern (the KDT
# BGM consumer's parsed-state surface) + W109's layer-law parse surface
# (the row/flags/fade getters the nativeBgmLayer* bridges read — the
# Java AudioTrack scheduler's own fade inputs)
for sym in sh1_bgm_event_count sh1_bgm_kdt_name sh1_bgm_loop_start_time \
           sh1_bgm_loop_end_time sh1_bgm_event_get \
           sh1_bgm_event_voice_get sh1_bgm_voice_pcm \
           sh1_bgm_layer_row sh1_bgm_layer_flags sh1_bgm_layer_fade; do
    nm bench/w94g_graft_probe.o | grep -q " T $sym\$" \
        || { echo "   FAIL: $sym not exported by the unity TU"; exit 1; }
done
echo "   sh1_bgm_* getters: 10/10"
# the JNI TU's own object: the 13 nativeAudio + the 11 nativeBgm bridges
# (W109 adds the nativeBgmLayer* trio; the W182-B #357 wave adds the
# nativeBgmEvent + nativeBgmLayerRowCh pair — the CC7 row surface — the
# expectation bumped 10 -> 11 at the W183 twin carry, the gate had been
# counting the wave's own 11th bridge as a FAIL since #357 merged) + the
# full Java_ set.
# -Wno-format-truncation/-Wno-format mirror the APK CMake target's own
# compile options (app/src/main/cpp/CMakeLists.txt) — the glbPathBuf
# snprintf in start() is sized 600 by design and known-truncation-safe
# there since the W66 base.
rc=0; $CC -c $CFLAGS -Wno-format-truncation -Wno-format \
    -DSH1_JNI_CLASS=xyz_zedler_patrick_doodle_service_Sh1Native \
    -I app/src/main/cpp -I "$STUBS" \
    app/src/main/cpp/sh1_jni.c -o bench/w95p3_jni_probe.o || rc=$?
[ $rc -eq 0 ] || { echo "   FAIL: the JNI object pass rc=$rc (see above)"; exit 1; }
na=$(nm bench/w95p3_jni_probe.o | grep -c ' T Java_.*_nativeAudio') || true
echo "   nativeAudio* JNI bridges: $na/13"
[ "$na" = "13" ] || { echo "   FAIL: expected 13 nativeAudio bridges"; exit 1; }
nb=$(nm bench/w95p3_jni_probe.o | grep -c ' T Java_.*_nativeBgm') || true
echo "   nativeBgm* JNI bridges: $nb/11"
[ "$nb" = "11" ] || { echo "   FAIL: expected 11 nativeBgm bridges"; exit 1; }
jb=$(nm bench/w95p3_jni_probe.o | grep -c ' T Java_') || true
echo "   Java_ bridges total: $jb"
[ "$jb" = "44" ] || { echo "   FAIL: expected 44 Java_ bridges"; exit 1; }
echo "ANDROID GRAFT GATE: PASS"
rm -f bench/w94g_graft_probe.o bench/w95p3_jni_probe.o
