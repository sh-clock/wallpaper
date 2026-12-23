#!/bin/bash
# W111: THE CHARA XA GATE — the twin-executed W110 chara_voices_test law
# (the PoC's tools/tests/chara_voices_test.py, section 4, ported to the
# wallpaper twin binary + the APK's OWN staged corpus).
#
# THE LISA DEATH CUTSCENE (NURSE2.DMS on ER04FD, map7_s01_2.c:412
# func_800D7A60) is the proven W110 test case: the boot arms
# NURSE2@MAP7_S01 (the @-suffixed twin-row fallback), the BLISA actor
# auto-binds from the DMS roster through the GLB-dir probe (the app's
# own assets layout — a chara GLB staged BESIDE the room GLB), the
# chara animation plays FROM THE GLB'S OWN embedded anmRaw (the
# GLB-alone law), the voiceline payload registers from the chara GLB,
# and THE LINE FIRES at the engine's own cutscene time (4662 at DMS
# t=101.3) — in the deterministic --audio-dump render, proven by the
# A/B delta (the boot WITHOUT the BLISA GLB is byte-identical except
# the line's own ~9.2 s window).
#
# Gates (the assets all come from the APK's own app/src/main/assets):
#   1. build    the host engine (bench/build_host_engine.sh)
#   2. A        the full boot (BLS + HERO auto-actors): the log needles
#               + the dump carries audio (peak > 1000)
#   3. B        the control boot with BLISA.glb moved away: the row is
#               data-only ("no chara-GLB voice payload staged") and
#               NOTHING fires
#   4. A/B      the dump delta is ONE contiguous ~9.2 s window — the
#               voiceline itself (the rest byte-identical)
#
# Usage: bash bench/chara_xa_gate.sh   (from the repo root)
set -e
cd "$(dirname "$0")/.."     # repo root
BIN=bench/fog_poc
A_DIR=app/src/main/assets/sh1

if [ ! -f "$BIN" ]; then
    echo "== gate 0: build the host engine =="
    bash bench/build_host_engine.sh
fi
if [ ! -f "$A_DIR/ER04FD.glb" ] || [ ! -f "$A_DIR/BLISA.glb" ]; then
    echo "CHARA XA GATE: SKIP (no $A_DIR/ER04FD.glb/BLISA.glb staged)"
    exit 0
fi

TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
# the app's runtime layout: the room GLB + the DMS + the chara GLBs all
# side by side (the engine's GLB-dir probes resolve every one); the
# camdat (the boot's own requirement) + the room's mapLink neighbors
# (the merge probes the same dir) ride along from the same corpus
NEIGHBORS=$(python3 - <<'EOF'
import json, struct
d = open('app/src/main/assets/sh1/ER04FD.glb', 'rb').read()
js = json.loads(d[20:20 + struct.unpack('<I', d[12:16])[0]])
ml = ((js.get('scenes') or [{}])[0].get('extras', {})
      .get('SH1X', {}).get('mapLink') or {})
print(' '.join((nb.get('file') or '') for nb in (ml.get('neighbors') or [])))
EOF
)
for f in ER04FD.glb NURSE2.DMS BLISA.glb HERO.glb camdat.json $NEIGHBORS; do
    [ -n "$f" ] && cp "$A_DIR/$f" "$TMP/"
done

DUMP_SEC=115.0            # past the fire (DMS t=101.3) + the line end
SPEAK_SEC=9.23            # 4662's own duration (s)

boot() {   # boot <out.wav>
    # W143: the per-row registration assert below wants the VERBOSE tier
    # (the prose rides --verbose/FOGPOC_VERBOSE since the owner's log prune)
    FOGPOC_VERBOSE=1 "$BIN" --glb "$TMP/ER04FD.glb" --cutscene NURSE2 \
        --camdat "$TMP/camdat.json" \
        --audio-dump "$1" --audio-seconds "$DUMP_SEC" 2>&1
}

echo "== gate 2: the full NURSE2 boot (BLS + HERO from the GLB dir) =="
LOG_A=$(boot "$TMP/A.wav")
printf '%s\n' "$LOG_A" > "$TMP/logA.txt"
check() {   # check <name> <needle>
    if ! printf '%s\n' "$LOG_A" | grep -qF "$2"; then
        echo "   FAIL [$1]: missing '$2'"
        exit 1
    fi
}
check auto-actor "[cutscene] auto-actor BLS -> $TMP/BLISA.glb"
check anm-raw   "ANM from the GLB's own anmRaw extras"
check register  "chara voiceline registered from $TMP/BLISA.glb: sfxId 4662"
check fire      "cutscene XA sfxId 4662 fires at t=101.3"
if ! printf '%s\n' "$LOG_A" | grep -qE 'bind invariant .* \(PASS\)'; then
    echo "   FAIL [bind]: the skin-binding invariant line missing"
    exit 1
fi
echo "   the BLISA actor auto-bound, the anmRaw playback, the 4662 fire at t=101.3 — all present"

echo "== gate 3: the control boot (no BLISA GLB — the data-only row) =="
mv "$TMP/BLISA.glb" "$TMP/BLISA.off"
LOG_B=$(boot "$TMP/B.wav")
if printf '%s\n' "$LOG_B" | grep -qF "fires at t=101.3"; then
    echo "   FAIL: the control boot fired the line"
    exit 1
fi
if ! printf '%s\n' "$LOG_B" | grep -qF "no chara-GLB voice payload staged"; then
    echo "   FAIL: the control boot's row is not data-only"
    exit 1
fi
mv "$TMP/BLISA.off" "$TMP/BLISA.glb"
echo "   the control: data-only, nothing fires"

echo "== gate 4: the A/B delta — the line itself =="
python3 - "$TMP/A.wav" "$TMP/B.wav" "$SPEAK_SEC" <<'EOF'
import struct, sys, wave
def pcm_of(p):
    w = wave.open(p)
    assert w.getnchannels() == 1 and w.getframerate() == 44100, \
        "the dump is the mono 44100 render"
    n = w.getnframes()
    return list(struct.unpack("<%dh" % n, w.readframes(n)))
A, B, speak = pcm_of(sys.argv[1]), pcm_of(sys.argv[2]), float(sys.argv[3])
pk = max(max(A), -min(A))
assert pk > 1000, "the cutscene dump carries audio (peak %d)" % pk
n = min(len(A), len(B))
D = [a - b for a, b in zip(A[:n], B[:n])]
nz = [i for i, x in enumerate(D) if x != 0]
assert nz, "the A/B delta is EMPTY — the line never fired in the dump"
t0, t1 = nz[0] / 44100.0, nz[-1] / 44100.0
span = t1 - t0
seg = D[nz[0]:nz[-1] + 1]
pkd = max(max(seg), -min(seg))
# the contiguous-window law: the delta spans the line's own duration
# (the ~9.2 s window; a hair over from the Gaussian taps' ring-out)
assert 0.9 * speak <= span <= 1.35 * speak, \
    "the delta window %.2f s is not the line's own %.2f s" % (span, speak)
# the line's own level: the 84/128 serial gain law on the XA decode
rms = (sum(x * x for x in seg) / len(seg)) ** 0.5
print("   A/B delta: one window %.2f s (t=%.1f..%.1f), peak %d, rms %.1f"
      % (span, t0, t1, pkd, rms))
print("CHARA XA GATE: PASS (the line fires at the engine's own t=101.3)")
EOF
