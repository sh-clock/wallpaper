# WORKLOG — the Wallpaper twin (sh-clock/wallpaper, the SH1 fog-engine Android live-port)

The session records of THIS twin's own carries. The PoC's authoritative
WORKLOG lives in sh-clock/PoC (the wave records every carry below
cites); this file records the twin-side view: what landed here, against
which PoC HEAD, with which proofs. (This worklog was opened at W181 —
the twin's earlier carries W133–W177 are recorded in its commit
messages and CUSTOM.md; the session records start here.)

## SESSION W181 RECORD (2026-12-26) — THE W181 ENGINE-TU TWIN CARRY (PoC main ae90979, v33.336 — the W178–W181 wave)

The four-program sync law applied: the 11 shared engine TUs the wave
changed on PoC main, carried to this twin. Pre-carry audit first (the
W177/W109 convention): every twin file md5-matched against its PoC
base — 10 of the 11 pre-carry states were the PoC-main `7dad0192`
blobs (the W164-aggregate carry, unchanged since), carried verbatim;
`sh1_main.c` was the `5fa77b8e`-era graft state (the 1f4a22f8 base +
the twin's documented Android seam, its ast[192] buffers since absorbed
into PoC main) — its TWO seam grafts were re-applied on the new PoC
base byte-identical (seam count 2): the W173 re-homed
`run_window_android` fwd-decl block + the `#elif defined(__ANDROID__)`
dispatch arm in `run_realtime` (the backend itself lives in
`sh1_android_glue.c`).

The 11 TUs (PoC `7dad0192` -> `ae90979`, changed-lines): `sh1_dms.c`
56d68a68->068086eb (1339: the W180/W181 timer + attribution laws — the
split-statement CHRC/HP1F03 frozen timelines, the ENDBA/ENDBB
anim-attribution split, `sh1_dms_chara_init_transparents`, the
decay-gate consumers), `sh1_dms_dr_tab.h` e38d4c82->0a324740 (2187:
the union table regens — the 37 fire family-pairs +
transparency/timer/decay-gate rows), `sh1_anm.c` 92bb8c15->1f72122e
(161), `sh1_audio.c` de4baf68->c57b8d3d (110: the W178 keep-song law
— `sh1_audio_parse_keep_song`/`sh1_audio_cutscene_owned_bgm`),
`sh1_scene.c` b34ebf7d->3093e4e5 (104), `sh1_sh1x_ot.c`
a07bd34f->cbcfd10f (103), `sh1_fire.c` 4c88104f->fe8dcdba (92: the
AQRM fire lit-at-0/killed-at-9 — `sh1_fire_cutscene_hold`),
`sh1_raster.c` e00f76ca->a652aa2f (85), `sh1_water.c`
6c9073fe->826d59c6 (71), `sh1_main.c` c0b07e65->24869f92 + the
2-hunk Android seam (62: the W178 keep-song restore + the W179 AQRM
fire hold + the chara-transparency init), `sh1_anm.h`
98591d28->faf3105f (16).

Checks: the unity-TU syntax compile on the twin's own `fog_poc.c` (in
app/src/main/cpp) `cc -fsyntax-only -std=c99 -I.` rc=0, ZERO
diagnostics. The grafted `sh1_main.c` produces the IDENTICAL standalone
diagnostic message set as the PoC's own file compiled the same way
(the seam introduces zero new errors). Per-TU standalone
`-fsyntax-only` runs show only the unity-cut noise (unknown-type/
implicit-decl of symbols defined in earlier chain TUs) — identical BY
CONSTRUCTION for the 10 verbatim files (md5-identical to PoC main
ae90979). The seam's other half (`run_window_android`'s definition in
`sh1_android_glue.c:530`) verified present for the NDK link. 10 files
md5-identical to PoC main ae90979; `sh1_main.c` = PoC + the exact 12
seam lines (verified: diff(poc, twin) == the seam, byte-identical).
