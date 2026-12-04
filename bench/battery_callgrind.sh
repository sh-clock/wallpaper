#!/bin/bash
# battery_callgrind.sh — v10.0 Phase I: instruction attribution for the
# 60-second standardized sequence across the three backends.
#
# Outputs (per backend):
#   cg-<backend>.out      raw callgrind data
#   cg-<backend>.summary  total instruction count (Ir)
#   cg-<backend>.top      function-level attribution (top functions)
set -e
# W68-a4 fix: the hardcoded /home/z/my-project/v10/bench died with the
# v10-era tree — derive the bench dir from this script's own location
# (the build_host_engine.sh pattern).
BENCH="$(cd "$(dirname "$0")" && pwd)"
MESA=/home/z/mesa-local
VG=$MESA/root/usr/bin/valgrind
CG_ANNOTATE=$MESA/root/usr/bin/callgrind_annotate
export LD_LIBRARY_PATH=$MESA/root/usr/lib/x86_64-linux-gnu
export __EGL_VENDOR_LIBRARY_FILENAMES=$MESA/root/usr/share/glvnd/egl_vendor.d/50_mesa.json
export VK_ICD_FILENAMES=$MESA/root/usr/share/vulkan/icd.d/lvp_icd.json
export VALGRIND_LIB=$MESA/root/usr/libexec/valgrind

cd $BENCH
# W68-a4: nothing in-repo builds battery_fog any more (the v10-era build
# recipe is gone with the tree) — fail with a clear message instead of a
# bare 'No such file'.
[ -x ./battery_fog ] || {
  echo "battery_fog not found in $BENCH — build it from bench/battery_bench.c first" >&2
  echo "(gcc -O2 -std=c99 -I app/src/main/cpp -o bench/battery_fog bench/battery_bench.c -lm ... + the GL/VK backend deps for the gles/vk runs)" >&2
  exit 1
}

run_one() {
  local name="$1"; shift
  echo "=== callgrind: $name (60 s sequence, 1802 frames) ==="
  env "$@" $VG --tool=callgrind --callgrind-out-file=cg-$name.out \
      --cacheuse=no \
      ./battery_fog > bench-$name.log 2>&1
  # total Ir from the callgrind output header
  grep -E "I   refs:" cg-$name.out | awk '{print "TOTAL_Ir " $NF}' > cg-$name.summary
  cat bench-$name.log | grep "battery-bench" >> cg-$name.summary
  # function attribution (exclusive costs, top 40)
  $CG_ANNOTATE --threshold=99 --inclusive=no cg-$name.out > cg-$name.top 2>/dev/null || true
  head -4 cg-$name.top | tail -1 >> /dev/null || true
  echo "--- $name done ---"
  cat cg-$name.summary
}

run_one software
run_one gles     SH1_BENCH_BACKEND=gles
run_one vk       SH1_BENCH_BACKEND=vk

echo
echo "ALL DONE"
