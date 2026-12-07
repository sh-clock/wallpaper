# W86 corpus-resync bench renders (host software engine)

The 60 GLBs in `app/src/main/assets/sh1/` were re-ripped at W86 from the
PoC `tools/ipd2gltf.py` at origin/main `26eee36` (v33.129) with the
canonical corpus recipe (corpus_recipe.md §1):

```sh
python3 tools/ipd2gltf.py \
  --input /home/z/my-project/sh1_assets/BG \
  --search-roots /home/z/my-project/sh1_assets/TIM \
  --output glbs_w86b --rooms <the 60 wallpaper rooms>
```

This directory holds the host-bench verification renders (the engine the
APK ships — `bench/build_host_engine.sh`, built on Linux):

```sh
./bench/fog_poc --glb app/src/main/assets/sh1/<ROOM>.glb \
    --camdat app/src/main/assets/sh1/camdat.json \
    --fixcam <N> --shot t=0,file=<ABS>/bench/w86/<ROOM>_fixcam<N>.png
```

* `ER0201_fixcam0.png` — the room's ONE true fixed angle
  (`fixedAngles[0]`, zone 28: eye 103.250, 3.875, -63.062) — the D3
  re-bound MAP5_S03 family. `ER0201_fixcam1/2.png` are the W79
  `zoneCameras` previews (zones 25/26) — MOVING cameras in-game, no
  longer mislabeled as fixed angles.
* `DR01FE_fixcam0/1/2.png` — the water room's zone previews (zones
  11/13/14; the room has 0 true fixed angles, 4 previews).
* `APU00FF_fixcam0/1.png` — the amusement-park carousel room (zones
  4/6, 2 previews; `--fixcam 2` is correctly rejected: "only 2 fixed
  camera(s)").

The per-fixcam `eye`/`watch` printed by the engine matches the GLB JSON
entries value-for-value (fixedAngles first, then zoneCameras — the
index-stable W79 concatenation, sh1_scene.c:1075-1110).
