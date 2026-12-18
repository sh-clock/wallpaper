# WORKLOG

## W120 — the dynamic-builds law: no prebuilt GLBs in git, everything from the factory feed

The owner's verdict: "the HERO.glb and all other models, including character
models, should ALREADY be DYNAMICALLY built and CACHED through the glb
factory system, not prebuilt" — so nothing prebuilt is stored in this repo's
git anymore; every build (CI or local) stages the corpus from the factory
feed at build time. The APK still ships the GLBs INSIDE it (the release
artifact); only the REPO STORAGE of prebuilt bytes went.

* Removed the 199 committed prebuilt room/chara/cutscene GLBs under
  `app/src/main/assets/sh1/` (723 MB). The engine inputs (DMS/ANM/TIM/PLM/
  IPD, camdat.json, picker thumbs) stay — they are rip inputs and authored
  JSON, not factory outputs.
* `tools/sh1_glb_manifest.txt` (new, text): the curated corpus SHAPE — the
  199 GLB names the APK ships. The names (not bytes) are the curation law
  now; a new scene is a manifest line + a camdat `models[]` entry.
* `tools/fetch_poc_glbs.sh` rewritten for W120: resolves the NEWEST
  `glbc-<fp>` release of sh-clock/PoC carrying `sh1-glbs-full-<fp>.zip`
  (the W116 toolchain-cache law; fallback to any release carrying the asset
  only when no glbc- release does), downloads it, and stages the
  manifest-exact corpus into `app/src/main/assets/sh1` (overwrite + prune
  non-manifest GLBs). The old W114 overwrite-only/fallback semantics are
  GONE: with no committed GLBs left, the no-feed path is a HARD ERROR
  (loud `die`), a missing manifest name is a HARD ERROR, and the graceful
  `warn + exit 0` paths were removed. Anonymous public read works (curl,
  no gh/secret needed locally); POC_PAT/GITHUB_TOKEN ride along when set.
  `--tag-only` prints the resolved feed tag for the bump job's fingerprint
  probe without downloading.
* `.github/workflows/android.yml`: every job that consumes the corpus now
  stages it from the feed BEFORE running — anim-gate and build already had
  the W114 step (semantics now hard-fail); unit-tests gained the step (the
  Robolectric asset-refresh tests copy the real corpus — they would fail
  on an empty assets dir); the bump job gained the fingerprint probe.
  diag-unit-hang.yml gained the step too (same unit-test dependency).
* Version-bump wiring (the "asset change => bump" law with the asset
  signal now coming from the corpus fingerprint): the bump job probes the
  feed's newest `glbc-<fp>` tag (fetch_poc_glbs.sh --tag-only) against the
  committed `glbc-fingerprint.txt`; a moved fingerprint is an asset-class
  PATCH bump and the bump commit lands the new fingerprint in the file
  (one corpus bump lands exactly once; the next push sees no delta).
  `glbc-fingerprint.txt` starts at `3e560bf09152` — the corpus the staged
  set was last refreshed from (the W119 refresh rode glbc-3e560bf09152).
* No blob over 100 MB can ever enter: the repo carries no binary artifacts
  bigger than the engine inputs (largest ≈ 5 MB); the APKs ride as release
  assets (free), not workflow artifacts, so the storage story is unchanged.
* Local dev (README "Building"): one command — `bash
  tools/fetch_poc_glbs.sh` — stages the corpus from the public feed before
  `./gradlew assembleRelease`.

* Follow-up (the run 50220916639 lesson): the fresh corpus is BIGGER than
  the committed vintage it replaces (804 MB vs 723 MB — the factory HERO
  embeds the mapAnims/voices payloads: HERO alone 40 MB -> 129 MB, the
  GH001 law), and the Robolectric AssetRefresh tests copy the whole
  corpus per test — gradle's default 512m test heap OOMs on the fresh
  HERO. `app/build.gradle` bumps the unit-test JVM heap to 4g (the
  copy/hash paths already stream with 64 KB buffers; the peak is the
  Robolectric asset materialization of one full GLB + its test-side
  byte[] comparisons).

Accepted risk: a transient GitHub API outage now fails the build loudly
(no silent stale corpus can ship — that is the point of the law). The feed
download is a release-asset read of a public repo (free, unauthenticated);
each CI run pulls the ~1.2 GB zip once per consuming job (anim-gate,
unit-tests, build), a few minutes of runner time, no quota impact.
