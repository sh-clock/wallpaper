#!/bin/bash
# W95-P3: THE AUDIO JNI UNIT GATE — the host-headless proof of the
# getter surface the wallpaper's AudioTrack path consumes.
#
# bench/audio_jni_test.c wraps the EXACT sh1_audio_* functions the 9
# nativeAudio* JNI bridges in sh1_jni.c forward to (parse/bed_start/
# bed_stop/mute/muted/status/voice_count/bed_row/voice_pcm + the
# deterministic dump). This gate builds the mini-unity and asserts the
# W95-A references on the riptest set — the PoC --audio-dump/--audio-
# status outputs are the reference: the same GLB must yield the same
# playable set (cross-twin byte-identical, md5-proven).
#
# Gates:
#   1. build    the mini-unity (fog_poc.c's prefix: sh1_platform.c ..
#               sh1_audio.c — the audio TU's own include-order note)
#               -> EXIT=0, 0 errors
#   2. THRF905  the PLAYING boot bed (Sfx_Unk1358 -> MEP000.VAB VAG#9
#               @9819Hz, sustain loop 112..12768, gain 0.96142,
#               bootPlay) + the playable law + the mute round trip
#   3. THRF905  the 3 s deterministic dump md5 == the PoC reference
#               88381fc6c1c5872c25037c0e7493cdd1 (the W110 SPU output
#               stage — the 4-tap Gaussian resampler on the hardware
#               pitch counter changed the bytes from the W95-era
#               5a414ef1ca2da53b59dcf282f5421822 on every twin together;
#               the same mixer the SDL device path uses;
#               byte-identical everywhere; twin == PoC HEAD verified at
#               the W110 carry on BOTH the PoC corpus and the twin's own
#               shipped assets/sh1 corpus)
#   4. SC00FF   2 beds, both event-flag-gated -> data-only boot
#               (playable=0) — the silent-at-boot contract
#   5. APU0002  1 data-only bed (the carousel squeak MEP604 @10680Hz)
#   6. DR01FE   no bed rows — the audio node with an empty bed list is
#               the designed silent no-op
#
# The riptest set lives OUTSIDE the repo (the W95-A test emits); the
# gate SKIPS (exit 0, "SKIP") where it is absent — it runs fully in the
# sandbox that produced the corpus.
#
# Usage: bash bench/audio_jni_gate.sh   (from the repo root)
set -e
cd "$(dirname "$0")/.."     # repo root
CC="${CC:-cc}"
RIP="${RIPTEST:-/home/z/riptest}"

if [ ! -f "$RIP/THRF905.glb" ]; then
    echo "AUDIO JNI GATE: SKIP (no $RIP/THRF905.glb — the W95-A riptest set)"
    exit 0
fi

echo "== gate 1: build the audio mini-unity (the JNI getter surface) =="
# -Wno-unused-function/-Wno-unused-variable: the partial unity leaves
# the later TUs' consumers (the scene build helpers) unused in this TU
# — the FULL unity (fog_poc.c) uses every one of them. ONE expected
# note remains on stderr: sh1_scene.c:735 'sh1x_mapdata_parse' used
# but never defined — sh1_mapdata.c (which defines it) is outside this
# prefix and the referencing static chain is eliminated before link
# (the link SUCCEEDS; the full unity defines it).
$CC -O2 -std=gnu99 -Wall -Wextra -Wno-unused-parameter -Wno-unused-function \
    -Wno-unused-variable -I app/src/main/cpp \
    -o bench/audio_jni_test bench/audio_jni_test.c -lm
echo "   EXIT=0, 0 errors"

check() {   # check <name> <pattern> — grep the test output, fail if absent
    if ! printf '%s\n' "$OUT" | grep -qF "$2"; then
        echo "   FAIL [$1]: missing '$2'"
        exit 1
    fi
}

echo "== gate 2: THRF905 — the PLAYING boot bed (the playable set) =="
OUT=$(./bench/audio_jni_test "$RIP/THRF905.glb")
check status      "audio: PLAYING bed rows=1 voices=1 playable=1 (vab MEP000.VAB, reverb 20)"
check row         "row 0: sfx=Sfx_Unk1358 bootPlay=1 weatherDependent=0 voiceCount=1 playable=1 voiceFirst=0"
check voice-count "voice 0: frames=12768 rate=9819 loop=112..12768 looping=1 gain=0.96142"
check playable    "playable=1"
check mute        "mute round-trip OK"
echo "   PLAYING 1/1 voice — rate 9819, loop 112..12768, gain 0.96142 (MEP000.VAB VAG#9)"

echo "== gate 3: THRF905 — the deterministic 3 s dump (the PoC reference) =="
D=$(mktemp --suffix=.wav)
./bench/audio_jni_test "$RIP/THRF905.glb" --dump "$D" 3 > /dev/null
MD5=$(md5sum "$D" | cut -d' ' -f1)
rm -f "$D"
[ "$MD5" = "88381fc6c1c5872c25037c0e7493cdd1" ] \
    || { echo "   FAIL: dump md5 $MD5 != the PoC reference"; exit 1; }
echo "   md5 $MD5 == the W110 reference (cross-twin byte-identical)"

echo "== gate 4: SC00FF — 2 event-flag-gated beds, data-only boot =="
OUT=$(./bench/audio_jni_test "$RIP/SC00FF.glb")
check status   "audio: idle bed rows=2 voices=2 playable=0"
check playable "playable=0"
echo "   idle 2 beds / 0 playable — the silent-at-boot contract"

echo "== gate 5: APU0002 — the data-only carousel squeak =="
OUT=$(./bench/audio_jni_test "$RIP/APU0002.glb")
check status   "audio: idle bed rows=1 voices=1 playable=0 (vab MEP604.VAB, reverb 20)"
check voice    "voice 0: frames=29120 rate=10680 loop=9744..29120"
echo "   idle 1 bed / 0 playable (MEP604 @10680Hz)"

echo "== gate 6: DR01FE — the empty bed list (the silent no-op) =="
OUT=$(./bench/audio_jni_test "$RIP/DR01FE.glb")
check status   "audio: idle bed rows=0 voices=0 playable=0"
check playable "playable=0"
echo "   no bed rows — the designed silent no-op"

rm -f bench/audio_jni_test
echo "AUDIO JNI GATE: PASS"
