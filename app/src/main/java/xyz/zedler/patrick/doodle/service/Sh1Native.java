package xyz.zedler.patrick.doodle.service;

import android.view.Surface;

/**
 * Static facade over libsh1.so (SH1 environment renderer).
 * JNI symbol root: Java_xyz_zedler_patrick_doodle_service_Sh1Native_*
 */
public final class Sh1Native {
    static { System.loadLibrary("sh1"); }

    private Sh1Native() {}

    /**
     * spawn the engine thread once per process (--no-hud, endless).
     *
     * @param filesDir    app-private storage with the sh1 assets
     * @param bootPreset  effective env mode at boot, 0..20 (passed to the
     *                    engine as --preset N: Gfx_MapEnvSet(N,N) at boot);
     *                    -1 keeps the scene's own camdat env pair
     * @param bootWeather runtime weather override 0..8 (passed as
     *                    --weather-target N: sharedFunc_800D0B18 at boot);
     *                    -1 keeps the scene's own camdat weather recipe
     * @param glbFile     basename of the scene GLB inside
     *                    &lt;filesDir&gt;/sh1 (camdat models[].file);
     *                    null keeps the PoC default THRF9FD.glb
     * @param trackIdx    camera track index (camdat models[].tracks[]);
     *                    -1 keeps the first enabled track (PoC default)
     * @param resW        render width for the engine's own --res flag
     *                    (v7 F17); 0 together with resH keeps the engine
     *                    default 320x224 (the authentic PS1 raster)
     * @param resH        render height; see resW
     * @param fps         presentation cap for the engine's own --fps flag
     *                    (v7 F18 / v9 F26, 1..60); &lt;= 0 keeps 30, the
     *                    authentic rate; 60 selects display-duplicate mode;
     *                    sub-15 rates sample the presentation (real-time world)
     * @param wobble      v9 F24 PSX wobble boot state: -1 = absent (the
     *                    scene's camdat psxWobble + engine default — the
     *                    AUTHENTIC behavior), 1 = forced on (--ps1),
     *                    0 = forced off (--modern). Changed values need an
     *                    engine restart, exactly like --res.
     * @param backend     v9.9 rendering backend: 0 = software (the DEFAULT
     *                    and the accuracy source of truth), 1 = OpenGL ES
     *                    (hardware, experimental opt-in), 2 = Vulkan
     *                    (hardware, experimental opt-in). A change needs an
     *                    engine restart exactly like --res; the engine falls
     *                    back to software automatically when the chosen
     *                    backend is unavailable on the device.
     * @param dither      v10.0 resolution-aware dither state: 1 = dither ON
     *                    (pass NO flag — the engine default + the scene's
     *                    own camdat envDither rule, the authentic chain,
     *                    exactly like wobble's absent state); 0 = forced off
     *                    (--no-dither, the automatic default above the
     *                    native 320x224 raster — see
     *                    Sh1WallpaperService.getEffectiveDither). Applies
     *                    to ALL backends (the engine's single dither global
     *                    gates the software fb_put path and the GLES/Vulkan
     *                    shader flag). A change needs an engine restart
     *                    exactly like --res.
     * @param cutsceneFile W95-P3: basename of the DMS cutscene script
     *                    inside &lt;filesDir&gt;/sh1 (OPEN.DMS — the
     *                    "Opening (cutscene)" scene entry), passed as the
     *                    engine's own --cutscene flag: the DMS camera +
     *                    actor blocking plays over the booted room with
     *                    the engine's own letterbox/fade UI armed. Null
     *                    = the flag is absent (a plain room boot).
     * @param charaFile   W95-P3: basename of the chara GLB inside
     *                    &lt;filesDir&gt;/sh1 (HERO.glb), passed as the
     *                    engine's own --chara flag (the W94-F2 ANM
     *                    playback; the .ANM auto-resolves from the chara
     *                    GLB's own directory by the engine's GLB-dir ANM
     *                    probe). Null = absent.
     */
    public static native void start(String filesDir, int bootPreset,
                                    int bootWeather, String glbFile, int trackIdx,
                                    int resW, int resH, double fps, int wobble,
                                    int dither, int backend,
                                    String cutsceneFile, String charaFile);

    /**
     * stop the engine thread through its own K_QUIT path and join it.
     * Call from a BACKGROUND thread only (the join takes about one loop
     * pass, ~33 ms, plus teardown). After it returns, start() can boot a
     * different scene/track.
     *
     * @return true when the engine is no longer running
     */
    public static native boolean stop();

    /**
     * publish THIS engine's surface. gen is a per-engine id (see
     * Sh1WallpaperService): the system preview and the real wallpaper are
     * separate engines in one process, and the newest one with a live
     * surface owns the output. */
    public static native void surfaceCreated(int gen, Surface surface);

    /** retract THIS engine's surface; falls back to any other live engine */
    public static native void surfaceDestroyed(int gen);

    /** per-engine visibility gate (false = engine idles, ~0 CPU) */
    public static native void visible(int gen, boolean visible);

    /** forward an engine LiveKey value (see sh1_keys.h) */
    public static native void key(int key);

    /**
     * apply an environment preset at runtime (Gfx_MapEnvSet(idx,idx)) —
     * consumed by the engine's realtime loop through its own
     * mode-application path (the first pass consumes any pending slot,
     * sh1_android_glue.c:585-586); a request landing while no engine
     * runs is HELD in the pending slot and applied by the NEXT
     * engine's first pass — callers must not enqueue while stopped
     * (the boot arguments carry the persisted state instead).
     *
     * @param presetIdx MAP_EFFECTS_INFOS index, 0..20
     */
    public static native void env(int presetIdx);

    /**
     * v9 F20: apply an environment preset through the engine's own
     * GRADUAL transition — the Gfx_MapEnvUpdate(idx, idx,
     * PrimitiveType_S32, &amp;progress, 0, Q12(100)) progress blend the
     * game itself uses at its day/night boundaries (map2_s00.c:1429
     * DoorOfEclipse, map3_s02_2.c:372). The verbatim func_8003F838
     * blend runs on the engine's 30 Hz tick grid; the raised-cosine
     * driver completes in ~3 s. This supersedes sudden env switches at
     * the Auto-Mode day/night boundary.
     *
     * @param presetIdx MAP_EFFECTS_INFOS index, 0..20 (the TARGET env)
     */
    public static native void envTransition(int presetIdx);

    /**
     * v9 F23: device-tilt camera offset in DEGREES (yaw = device roll
     * deviation, pitch = device pitch deviation; both clamped to the
     * user's max shift, 1..20 deg — default 3; v9.1 Fix 3 raised
     * the ceiling). Applied to the RENDER POSE ONLY —
     * the engine's authentic camtrack camera, turn filter, snow and
     * light state are untouched. (0, 0) = neutral.
     */
    public static native void setTilt(double yawDeg, double pitchDeg);

    /**
     * set the runtime weather target (the engine's sharedFunc_800D0B18
     * path with the 512-tick sine cross-fade).
     *
     * @param weather 0..8 (0 none, 1-4 snow wind 0-3, 5-8 rain wind 0-3)
     */
    public static native void weather(int weather);

    /**
     * battery/power-save freeze: the engine renders the CURRENT frame
     * exactly ONCE and then holds the Surface at 0 FPS (the frozen image
     * IS the software-rasterized output — never a static image swap).
     * false resumes the normal 30 Hz lockstep.
     */
    public static native void freeze(boolean on);

    /**
     * v10.1 TASK 4: the user's crop-window offsets for the STRICT
     * CENTER-CROP presentation (normalized -1.0..1.0, 0.0 = symmetric
     * center). Presentation-layer only — the engine's presentation blit
     * reads them at EVERY frame, so a live change applies on the next
     * presented frame with NO engine restart. The axis that is not
     * cropped (the axis that fills the surface exactly) has no room and
     * the offset is inert there: portrait phones pan X, landscape
     * screens pan Y. Applies to ALL backends (the GLES/Vulkan readback
     * presents through the same blit).
     */
    public static native void setCropOffset(float x, float y);

    /**
     * v7 F6: true while the native engine thread is alive (g_started).
     * Read-only — used by the first-frame watchdog to detect a corrupt
     * BYOA import that killed main() before any frame was presented.
     */
    public static native boolean isRunning();

    /**
     * v7 F8 diagnostics (read-only): {fps, frameMs, frozen, fbW, fbH}.
     * fps = presented frames in the last second (0 while frozen),
     * frameMs = smoothed render+present duration, frozen = 1 while the
     * freeze gate holds the surface, fbW/fbH = current raster size.
     * Never null; all zeros when the engine has not presented a frame.
     */
    public static native double[] stats();

    /**
     * v7 F6/F9: copy of the last PRESENTED engine frame as ARGB_8888
     * packed ints (Bitmap.createBitmap colors[] layout, fbW*fbH pixels).
     * Null when the engine has not presented anything yet.
     */
    public static native int[] grabFrame();

    /**
     * v7 F1/F12/F18: runtime PRESENTATION cap. Only ever steps BELOW the
     * boot --fps value (the seam clamps to min(cap, boot)). The engine's
     * 30 Hz whole-tick lockstep is untouched; a lower present rate only
     * duplicates tick state in the output. &lt;= 0 restores the boot cap.
     */
    public static native void setFpsCap(double fps);

    /**
     * v7 F4: IO-only read-ahead of a scene GLB (posix_fadvise WILLNEED
     * with a sequential-read fallback). Safe from any thread; touches no
     * engine state.
     */
    public static native void prefetch(String path);

    /**
     * v9.7 Camtrack editor: scrub the live preview to an absolute track
     * phase (seconds inside the cycle; the engine loop wraps it at the
     * cycle duration). Consumed through the engine's own exact-pose-on-
     * seek rule (playback_step dt=0 — the paused/scrubbed branch), so the
     * next presented frame is the exact camera pose at that phase.
     */
    public static native void seek(double t);

    /**
     * v9.7 Camtrack editor: pause/resume the camtrack playback — the
     * engine's own K_SPACE pause field (the held tick pose keeps
     * rendering while paused).
     */
    public static native void setPaused(boolean paused);

    /**
     * v9.7 Camtrack editor: playback rate (the engine's own K_PLUS /
     * K_MINUS speed field; accepted range 0.125..8 — values outside are
     * ignored by the seam).
     */
    public static native void setRate(double rate);

    /* ---- W95-P3: the SH1X.audio ambient bed surface (the AudioTrack
     * playback path — the engine parses scenes[0].extras.SH1X.audio and
     * owns the bed state; these bridges are thin getters/controls) ---- */

    /**
     * Start (or re-start) the active room's ambient bed with the caller's
     * rain verdict — the weatherDependent bed rows (the rain loops) play
     * only while rain (the engine's own E0CB0&gt;&gt;14 weather class law).
     * The engine's boot block already started the bed with the BOOT
     * weather; this re-asserts the bed with the effective runtime
     * weather the wallpaper tracks.
     *
     * @return the playable voice count (the bootPlay rows, weather-gated
     *         — the number of AudioTracks the caller should build)
     */
    public static native int nativeAudioBedStart(boolean rain);

    /** stop the bed (every voice's play state — the scene teardown path) */
    public static native void nativeAudioBedStop();

    /**
     * the "Ambient sound" setting: mute/unmute the engine bed (the same
     * path as the desktop K_X / --mute). The AudioTrack side pauses with
     * it (this class holds the tracks).
     */
    public static native void nativeAudioMute(boolean mute);

    /** @return the engine's mute state */
    public static native boolean nativeAudioMuted();

    /**
     * W107 (the HOST volume bus): the wallpaper's AudioTrack volume
     * path — the same law the desktop cmd_volume IPC rides. Mirrors the
     * master volume (0..100) into the engine's own bus
     * (sh1_audio_master_volume: the mix_frame_at gain + the status line's
     * "vol %"); Sh1AudioPlayer scales its per-voice AudioTrack gains
     * with the same factor. Idempotent, orthogonal to the mute.
     *
     * @param volume 0..100 (values outside clamp; negative = the no-op)
     */
    public static native void nativeAudioMasterVolume(int volume);

    /**
     * @return the engine's current bus volume 0..100 (the diagnostics
     *         cross-check — the Java mirror owns the applied state)
     */
    public static native int nativeAudioMasterVolumeGet();

    /**
     * @return the sh1_audio_status line, e.g.
     *         "audio: PLAYING bed rows=1 voices=1 playable=1 (vab
     *         MEP000.VAB, reverb 20, backend X, vol 100%)" —
     *         W107 carries the bus volume; distinguishes "parse not
     *         landed yet" from a silent room (bed rows=0)
     */
    public static native String nativeAudioStatus();

    /** @return the parsed voice count (all rows, playable or not) */
    public static native int nativeAudioVoiceCount();

    /**
     * One bed row as JSON
     * {"sfx":"Sfx_..","bootPlay":0|1,"weatherDependent":0|1,
     * "voiceCount":N}; null past the last row (iterate from 0). The
     * row's voices are the consecutive global voice indices starting at
     * the sum of the prior rows' voiceCounts.
     */
    public static native String nativeAudioBedRow(int index);

    /**
     * One voice's playback parameters as JSON {"frames":N,"rate":Hz,
     * "loopStart":F,"loopEnd":F,"looping":0|1,"gain":G} — loopStart and
     * loopEnd are FRAME indices (the WAV smpl chunk's SPU loop points),
     * gain is the SdUtKeyOnV volume law normalized 0..1. Null when out
     * of range.
     */
    public static native String nativeAudioVoiceGet(int index);

    /**
     * One voice's PCM16 mono payload at its OWN rate (the lossless SPU
     * ADPCM decode). Null when out of range. The caller constructs an
     * AudioTrack at that rate (MODE_STATIC), writes this payload and
     * sets loop points [loopStart, loopEnd) while looping.
     */
    public static native short[] nativeAudioVoicePcm(int index);

    /* ---- W111 (the chara XA voicelines): the armed cutscene's XA row
     * surface (the engine's own W110 law, observed — the room GLB's
     * audio.cutscenes[NAME].events[] {kind:"xa", at, sfxId} rows fire at
     * the ENGINE's own cutscene times; the payloads ride in the chara
     * GLBs' extras as the 44100 Hz wav44 output-stage form). These
     * getters are read by the poll-based output stage Sh1AudioPlayer
     * runs after the boot completes — the same thin-getter contract as
     * the bed/BGM surfaces. ---- */

    /**
     * @return the ARMED cutscene's XA voiceline row count — 0 when no
     *         cutscene program is armed (a plain room boot: the caller
     *         schedules nothing and raises no error, exactly the
     *         no-bgm-room no-op class)
     */
    public static native int nativeAudioCutsceneXaCount();

    /**
     * One XA row as {at, sfxId, voiceIdx, fired} — {@code at} is the
     * DMS timeline SECOND the engine fires the line at; {@code sfxId}
     * the SD_Call task id (the row's own identity); {@code voiceIdx}
     * the sh1_audio voice POOL index the staged chara payload bound to
     * ({@code -1} = the data-only row: no chara GLB carried the line's
     * payload — the ripper's data-only contract, nothing to schedule);
     * {@code fired} the ENGINE's own fire state — the flag
     * {@code sh1_audio_cutscene_tick} flips at the exact cutscene
     * moment, the observable the Java output stage polls (a poll that
     * sees it flip plays the pool voice once through
     * {@link #nativeAudioVoiceGet(int)} / {@link #nativeAudioVoicePcm(int)}
     * at voiceIdx — the voice's own rate is the 44100 wav44 form and
     * its gain carries the 84/128 serial law). Null when the index is
     * out of range (iterate 0 .. {@link #nativeAudioCutsceneXaCount()}).
     */
    public static native double[] nativeAudioCutsceneXaRow(int index);

    /* ---- W99-G: the KDT BGM surface (the AudioTrack scheduler path —
     * the engine parses scenes[0].extras.SH1X.audio.bgm at scene load
     * and holds the decoded PCM in its (vag,pitch) cache; these bridges
     * are thin getters read ONCE at boot by Sh1AudioPlayer, which then
     * owns the noteOn/noteOff wall-clock timing + the loop wrap) ---- */

    /** the BGMEV_* event kinds (sh1_bgm.c's own enum — the "type" field
     *  of {@link #nativeBgmEvent(int)}'s double[8] (W219: e[7] = the CC11 express payload)) */
    public static final int BGM_EV_NOTEON = 0;   /* carries the voices[] */
    public static final int BGM_EV_NOTEOFF = 1;
    public static final int BGM_EV_KEYOFF = 2;
    public static final int BGM_EV_OTHER = 3;    /* data-only kinds */

    /**
     * @return the parsed event count of the armed KDT song — 0 = no bgm
     *         block (the graceful no-op: the caller schedules nothing
     *         and raises no error)
     */
    public static native int nativeBgmEventCount();

    /**
     * @return the KDT file name (the src block's own kdt field; the
     *         empty string when the block carried no src — never null)
     */
    public static native String nativeBgmKdtName();

    /**
     * @return {loopStart, loopEnd} SECONDS — the NRPN marker times the
     *         engine's own loop wrap jumps on (play to the end marker,
     *         jump the clock back to the start marker — the infinite
     *         loop_count 127 law); {-1, -1} when the song carries no
     *         loop: the scheduler then plays the stream once
     */
    public static native double[] nativeBgmLoopTimes();

    /**
     * One event as {time, type, channel, note, vel, nVoices, cc7} —
     * time is the ABSOLUTE second on the tempo timeline (the emitted
     * field, the ripper's tick_time law), type one of the
     * {@code BGM_EV_*} constants above, cc7 the W137 stream-CC7 payload
     * of a ctrl-0x07 event (-1 = not a CC7 event — the scheduler's own
     * tracker consumes it at the event's fire moment, mirroring the
     * engine's control_change case 0x7, smf_io.c:1548-1552; the C twin's
     * bgm_fire BGMEV_OTHER branch, sh1_bgm.c:764-769). Null when
     * index is out of range (the caller iterates
     * 0 .. {@link #nativeBgmEventCount()}).
     */
    public static native double[] nativeBgmEvent(int index);

    /**
     * One noteOn event's voice as {vag, pitch, rate, gain} — the
     * (vag,pitch) pair identifies the engine's decode-cache entry (the
     * Java side builds ONE AudioTrack per pair), rate is the SPU
     * playback Hz (the AudioTrack's own rate — the lossless no-resample
     * law), gain the (vel/127)*(toneVol/127)*(1/32) law. Null when
     * event/voice is out of range.
     */
    public static native double[] nativeBgmEventVoice(int event, int voice);

    /**
     * One voice's PCM parameters as {frames, loopStart, loopEnd,
     * looping} — frames sizes the MODE_STATIC buffer, loopStart/loopEnd
     * are the SPU sustain-loop FRAME indices (setLoopPoints while
     * looping = 1). Null when the voice's VAG carries no payload (the
     * engine's own drop class — the caller skips it silently).
     */
    public static native double[] nativeBgmVoiceGet(int event, int voice);

    /**
     * One voice's PCM16 mono payload at its OWN rate (the decoded VAG —
     * the same cache entry every event voice with the same (vag,pitch)
     * pair references). Null when out of range or payload-less.
     */
    public static native short[] nativeBgmVoicePcm(int event, int voice);

    /* ---- W109 (the BGM LAYER LAW): the parsed layer inputs (bgm_update.c's
     * Bgm_LayersUpdate drives 8 layer volumes toward the fresh-boot flag
     * targets; slot 0 = the whole-BGM master, the slots 1..7 = the
     * per-channel CC7 through the song's layerChannels row). Parse-time
     * data only — the Java scheduler owns the clock and runs the fade
     * walk itself; read ONCE at the BGM boot like the rest of the
     * nativeBgm* surface. ---- */

    /**
     * W109: the song's layerChannels row — the 16 SEQ-channel slots
     * (channel c's row entry names its layer slot; 0 or &gt;7 =
     * UNMANAGED, the default CC7 127). EMPTY when the law is not armed
     * (the parsed block carried no layerChannels or no layerFlags —
     * the legacy all-channels form: every voice's factor stays 1).
     */
    public static native int[] nativeBgmLayerRow();

    /**
     * W137: the stream-CC7 law's own row — the 16-entry layerChannels
     * row under the ROW gate (the row parsed without the flags still
     * governs the unmanaged-channel stream CC7, sh1_bgm.c:463-469);
     * EMPTY when the block carries no row at all (the legacy form:
     * every stream factor stays 1). The scheduler's own per-channel CC7
     * tracker (seeded 127 at the arm, written by the stream's
     * ctrl-0x07 events at their fire moments) consumes it at the note
     * key-on bake — the engine's volume_calc mvol_3 term
     * (smf_io.c:310, consumed at key-on :1148).
     */
    public static native int[] nativeBgmLayerRowCh();

    /**
     * W109: the fresh-boot layerFlags as the 8 slot targets — entry s is
     * 1.0 when the parsed flags armed slot s (else 0.0). The scheduler
     * arms the 8 layer volumes at 0 and fades them toward these (the
     * engine's Bgm_LayersUpdate: turn-ON at 2x the turn-OFF). EMPTY
     * when the law is not armed.
     */
    public static native double[] nativeBgmLayerFlags();

    /**
     * W109: the layer fade speed (the parsed fadeSpeed, the Q12 law —
     * the engine default 0.1/s). 0 when the law is not armed — the
     * Java fade walk then never runs.
     */
    public static native double nativeBgmLayerFade();
}
