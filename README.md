# Fog Wallpaper

A non-commercial fan project: Silent Hill 1 as an Android live wallpaper,
software-rendered with engine-faithful logic — the game's own environment
presets, fog, snow and rain particles, the SH1X special animations and
drifting camera tracks at PSX resolution. No ads, no telemetry, no
tracking; fully offline.

The app shell, settings UI and Material Design come from Patrick Zedler's
open-source [Doodle Android](https://github.com/patzly/doodle-android)
live wallpaper app (GPL-3.0). The original Doodle wallpapers were removed
in this fork; the Silent Hill 1 environment renderer is the one and only
wallpaper.

## Features

* 61 scenes (the town streets, both schools, the hospital, the resort,
  the sewers, the amusement park, Nowhere — every bundled room GLB is a
  picker entry: the camdat's `models[]` drives the list, the W95-T1
  ERFFFE glass-room entry included), rasterized exactly like the PSX
  original (320×224, PSX wobble, 15-bit color, ordered dither)
* Ambient room audio (W95: every bundled room GLB carries its
  `SH1X.audio` bed — the game's own ambience loops decoded from the
  SPU ADPCM, played through one AudioTrack per voice at the voice's own
  rate; the "Ambient sound" setting mutes it, audio focus is never
  stolen)
* The curated "Opening (cutscene)" scene entry (W95-P3/T1): the
  engine's own DMS cutscene player — the OPEN.DMS camera script + the
  HERO chara playback over THRFF03.glb, the room the camera is authored
  for (the W93-D design proof), with the engine's letterbox/fade UI
* All 21 environment presets of the game (MAP_EFFECTS_INFOS, verbatim)
* Auto Mode: the scene's own day/night environments follow the device
  clock (or a sun-time schedule) — derived from each room's UNBIASED
  SH1X.env EXTRAs (night-only locations like the amusement park never
  render in daylight; interiors never rain)
* The engine's runtime weather states: snow and rain with wind 0–3
* The SH1X prop animations play in every scene (nightmare-school fans,
  the amusement-park ferris wheel and carousel, the town-center TV
  noise, the sewers' waterfall and water FX) — the verbatim decomp driver
  math
* The user programmable light (Harry's flashlight: world/camera anchor,
  authored aim, disable, engine-true day-mode suppression)
* Strict center-crop presentation (never stretched) with a
  user-adjustable crop window — draggable in the Camtrack editor and via
  sliders
* Camtrack editor: a native Material 3 editor for camera tracks, day/night
  environments, per-track weather and the user light, with a live engine
  preview
* Rendering backends: software (default), OpenGL ES and Vulkan
  (experimental)
* Battery-friendly: 30 fps renderer that idles at ~0 CPU when the screen
  is off; no wakelocks; arm64-v8a

## The scene corpus (the GLB factory feed — W120-E1a)

**This repository carries ZERO prebuilt `.glb` bytes.** The scene corpus
(199 GLBs, ~723 MB — HERO.glb and every other model) is built
DYNAMICALLY by the [sh-clock/PoC](https://github.com/sh-clock/PoC) GLB
factory (its CI's `glb-factory` job: the pinned game rip → the converters →
`sh1-glbs-full-<fp>.zip`, published on a `glbc-<fp>` toolchain-cache
release that is rebuilt only when the converter fingerprint `<fp>` moves)
and STAGED INTO THE BUILD AT CI TIME by `tools/fetch_poc_glbs.sh`:

* the feed selects the **newest `glbc-` release** carrying the corpus zip
  (never list order — max `created_at`/release id),
* verifies the zip (exact size match against the release asset metadata,
  per-member CRC on extraction),
* stages exactly the curated subset listed in `tools/glbc_manifest.txt`
  into `app/src/main/assets/sh1/` — the manifest IS the corpus shape —
  so the gradle asset merge bundles the same corpus the app always shipped,
* and **hard-fails loudly on every failure** — an APK must never build
  silently without its scene corpus.

Which jobs stage it: the all-animations gate, the unit tests and the APK
build all run the feed before their work (the same bytes are verified, then
bundled). The version bump job resolves the corpus fingerprint and records
it in `version.properties` as `glbcFingerprint=<fp>`, so **a new factory
corpus bumps the wallpaper version automatically** (see Versioning).

**One-command local fetch** (the same feed CI runs — a local workspace
becomes byte-identical to the CI build workspace):

```sh
bash scripts/fetch_poc_glbs.sh            # stages app/src/main/assets/sh1
bash scripts/fetch_poc_glbs.sh <dir>       # stages into <dir>
```

The PoC repo is public, so an anonymous local run works (rate-limited);
`export POC_PAT=$(gh auth token)` (or any PAT) lifts the limit, and
`POC_GLBS_ZIP=~/sh1-glbs-full-<fp>.zip bash scripts/fetch_poc_glbs.sh`
stages from an already-downloaded zip. `.gitignore` keeps the staged
GLBs out of `git status` — re-committing prebuilt GLB bytes would need a
deliberate `git add -f` (never do it; that is the law this repo enforces).

## Adding a scene (the drop-in flow)

The GLBs come from the PoC factory feed (see above) — a new scene needs
no GLB bytes, just the curation:

1. Add the room's `.glb` name to `tools/glbc_manifest.txt` (the staging
   list — the factory's `sh1-glbs-full-<fp>.zip` must carry it; build one
   locally with the PoC repo's `tools/ipd2gltf.py` ripper only to preview).
2. Add a `models[]` entry to `app/src/main/assets/sh1/camdat.json` — the
   `file` field + at least one camera track. The World & Weather fields
   can be authored in the camtrack editor (or derived: the editor reads
   the GLB's SH1X.env and proposes the room-original defaults).
   `tools/derive_wallpaper_envs.py` re-derives every entry's
   `dayEnv`/`nightEnv` **and** the weather rows from the PoC repo's
   `tools/room_env_table.json` (the verbatim per-room WorldEnv pair
   table): the dark-pair rooms
   ({6,3} sewers/night town, {7,4} nightmare) get day = the
   flashlight-OFF base and **night = the pair's flashlight-ON member**
   — the in-game dark-room look, where the water FX (the caustic ring +
   the glint + the DR_WAVE scroll), the beam and the lens flare live
   (`shLensFlareExec` gates all of them on `lightMode == Spot`).
   The weather rows apply the W76 compile gate: `weatherTarget` is the
   room's verbatim `field17` **when the room's serving overlay compiles
   particles**, else NONE (`bootWeather` pins NONE at boot when the
   header's `field17` would otherwise inject weather the overlay cannot
   compile — no rain or snow ever manifests in-game that the game
   itself could not show).
   **Append the entry at the END of `models[]`** — the persisted scene
   selection is the models[] INDEX (`SH1_SCENE`/`SH1_TRACK` preferences;
   the engine boots `--glb models[i].file`), so inserting an entry
   mid-list silently switches every existing user's active wallpaper to a
   different scene after the update. (Favorites and per-scene/per-track
   overrides are file-name/track-id keyed and are not affected.)
3. Commit and push to `main`. CI fetches the corpus (the feed stages the
   new name), detects the asset change (camdat + the manifest), runs the
   all-animations gate (`bench/anim_suite.py` — 25 driver families on the
   staged corpus), bumps PATCH, builds both APKs and publishes the
   release — no other step is needed.

## Versioning (the 1.0.0 scheme)

The version lives in `version.properties` and the CI bump job is its only
writer. Starting from **1.0.0**:

* an **asset-only** change (scenes under `app/src/main/assets/` + the
  `tools/glbc_manifest.txt` staging list) bumps the PATCH level —
  1.0.0 → 1.0.1 → 1.0.2 …
* a change that also touches the **engine/native/shell/gradle** code bumps
  the MINOR level — 1.0.0 → 1.1.0 …
* **a new factory corpus** (W120-E1a): when the PoC's `glbc-<fp>`
  toolchain fingerprint moves — the whole staged scene payload swapped —
  the CI bumps the MINOR level **automatically**, recording the new
  fingerprint in `version.properties` (`glbcFingerprint=<fp>`) with no
  repository commit at all. A transient resolve defers to the next run
  (warned, never a red build); a rejected token fails loudly.
* `versionCode` increments by 1 on every bump; the tag is `v<name>`.

The old series (v1.7.x / v10.x / v11) are retired.

> **Upgrade note:** `versionCode` restarted at 1 with this scheme — an
> Android in-place UPDATE install over any pre-1.0 (10.x) build fails with
> `INSTALL_FAILED_VERSION_DOWNGRADE`. Uninstall the old app once, then
> install 1.x. Switching from the committed shared test key to your own
> release key later also requires one uninstall (Android never updates
> across different signing identities).

## Release signing

The release APK is signed with the key from the repo secrets when they are
set, falling back to the committed shared **test** key (`sh1.keystore`,
password `sh1wall`) until then. To use your own key:

1. Generate a keypair locally (never commit it):

   ```sh
   keytool -genkeypair -v \
     -keystore sh1-release.keystore \
     -alias sh1release -keyalg RSA -keysize 4096 -validity 10000 \
     -storetype PKCS12
   ```

   (Answer the dname prompts — CN/O/L/C — and set BOTH passwords. Keep the
   `.keystore` file and its passwords safe: a Play-Store-style upgrade
   signature requires the SAME key forever.)

2. Add the four repo secrets (repo → Settings → Secrets and variables →
   Actions → New repository secret):

   | Secret | Value |
   |---|---|
   | `WALLPAPER_KEYSTORE_BASE64` | `base64 -w0 sh1-release.keystore` output |
   | `WALLPAPER_KEYSTORE_PASSWORD` | the keystore password |
   | `WALLPAPER_KEY_ALIAS` | `sh1release` |
   | `WALLPAPER_KEY_PASSWORD` | the key password |

3. Done — the next CI release build signs with your key (the base64 is
   decoded at build time; the key itself never enters the repo or any
   artifact).

Users can also import their own GLBs + camdats on-device (BYOA) without a
rebuild — the scene picker is dynamic (the camdat's `models[]` drives it).

## Building

Requires JDK 17 and an Android SDK with `platforms;android-35`,
`build-tools;35.0.0`, `ndk;27.2.12479018`, `cmake;3.22.1`.

```
./gradlew assembleRelease
./gradlew testReleaseUnitTest
```

See `BUILDING.md` and `CUSTOM.md` for the fork's engineering history.

## Credits

* [Doodle Android](https://github.com/patzly/doodle-android) by Patrick
  Zedler — base app and UI (GPL-3.0)
* [silent-hill-decomp](https://github.com/shdecompilations/silent-hill-decomp)
  — game logic reference (GPL-3.0)
* [SwanStation](https://github.com/libretro/swanstation) — software
  rasterizer reference (GPL-3.0)

## Disclaimer

Silent Hill is a trademark of Konami. This is a non-commercial fan work
following Konami's published fan-content policy.
