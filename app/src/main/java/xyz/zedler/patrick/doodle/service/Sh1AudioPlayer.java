/*
 * This file is part of Doodle Android.
 *
 * Doodle Android is free software: you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by
 * the Free Software Foundation, either version 3 of the License, or
 * (at your option) any later version.
 *
 * Doodle Android is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 * GNU General Public License for more details.
 *
 * You should have received a copy of the GNU General Public License
 * along with Doodle Android. If not, see <http://www.gnu.org/licenses/>.
 *
 * Copyright (c) 2019-2025 by Patrick Zedler
 */

package xyz.zedler.patrick.doodle.service;

import android.content.Context;
import android.content.SharedPreferences;
import android.media.AudioAttributes;
import android.media.AudioFormat;
import android.media.AudioTrack;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.SystemClock;
import android.util.Log;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.Iterator;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicInteger;
import org.json.JSONObject;
import xyz.zedler.patrick.doodle.Constants.DEF;
import xyz.zedler.patrick.doodle.Constants.PREF;

/**
 * W95-P3: the SH1X.audio ambient bed played through Android's own
 * AudioTrack API. The engine's desktop path mixes into its dynamic SDL2
 * device; Android has no SDL2, so the ENGINE exposes the parsed bed (the
 * PoC sh1_audio.c getters, bridged in Sh1Native as the nativeAudio*
 * surface) and THIS class turns each playable voice into one MODE_STATIC
 * AudioTrack constructed at the voice's OWN sample rate (the lossless
 * SPU ADPCM decode — no resample), with the WAV smpl loop points
 * [loopStart, loopEnd) set as FRAME loop points (they already are frames
 * — the same indices the SPU sustain loop uses) and the SdUtKeyOnV gain
 * applied as the track's volume.
 *
 * <p>Lifecycle (the engine is a process singleton, so is the bed):
 * <ul>
 * <li>{@code scheduleBoot} is called right after {@code Sh1Native.start}
 *     by every engine boot site. The engine parses the audio block
 *     asynchronously on its own thread (the GLB scene load — the parse
 *     runs there, BEFORE the first frame is presented), so the boot
 *     observer POLLS the native surface until the parse is observable,
 *     then builds the tracks. Rooms without an SH1X.audio block are the
 *     designed silent no-op (bed rows=0).</li>
 * <li>{@code stop} stops the engine's bed state and releases every
 *     track — called before Sh1Native.stop (scene switch, editor
 *     session, standalone teardown).</li>
 * <li>{@code setActive} pauses/resumes: invisible or frozen wallpapers
 *     are silent exactly like their raster is static (the F16 AOD-freeze
 *     contract).</li>
 * <li>{@code setMuted} is the "Ambient sound" setting: the engine's own
 *     mute path (nativeAudioMute — the same state the desktop K_X /
 *     --mute flag drives) PLUS pausing the tracks.</li>
 * <li>{@code setMasterVolume} is W107's HOST volume bus (0..100): the
 *     engine's own master-volume law (nativeAudioMasterVolume — the
 *     same bus the desktop cmd_volume IPC rides: sh1_audio_master_volume,
 *     the mix_frame_at gain + the status line's "vol %") plus the same
 *     linear factor on every per-voice AudioTrack gain (the bed's loops
 *     re-applied live; the BGM's on every retrigger and live).</li>
 * </ul>
 *
 * <p>AUDIO FOCUS (the documented choice): a live wallpaper must never
 * STEAL audio focus from foreground media, so no focus is requested at
 * all. The tracks are built with USAGE_ASSISTANCE_SONIFICATION +
 * CONTENT_TYPE_SONIFICATION, which the platform ducks automatically
 * while another app holds playback focus — the Android wallpaper-app
 * norm: play quietly under media, never interrupt. Full silence on
 * visibility loss is handled by {@code setActive}, not by focus.
 *
 * <p>W99-G (the KDT BGM consumer): the same architecture carries the
 * room's {@code extras.SH1X.audio.bgm} song. The engine parses the KDT
 * event stream at scene load and HOLDS the decoded per-note PCM in its
 * (vag,pitch) cache; {@code scheduleBoot} reads that parsed state ONCE
 * through the nativeBgm* getters (the Java side never re-parses the
 * GLB) and THIS class arms the scheduler: one MODE_STATIC AudioTrack
 * per (vag,pitch) tone pair (built at the voice's OWN rate with the SPU
 * sustain-loop points), a 250 ms-lookahead Handler/Runnable scheduler
 * on its own thread that posts each noteOn's retriggers at the event's
 * EXACT wall moment and stops the matching key-ons at the noteOff, the
 * NRPN loop wrap (rescheduling from the loop start at the loop end, the
 * engine's own clock-jump law), a 24-live-AudioTrack cap with
 * oldest-note-stop (the SPU's own smf_port[24] law), the 10-minute
 * session cap (the engine's BGM_SESSION_CAP), and the same mute /
 * activity / boot-generation / room-switch contracts as the bed. A
 * room with no bgm block is the graceful no-op (0 events → nothing
 * scheduled, zero errors).
 *
 * <p>W109 (the BGM LAYER LAW): the game NEVER plays a KDT's full
 * channel arrangement at once — the per-frame Bgm_LayersUpdate
 * (bgm_update.c:120-262) drives 8 layer volumes toward the song's
 * fresh-boot flag targets (turn-ON at TWICE the turn-OFF rate — the
 * decomp's own "@hack" doubling at bgm_update.c:211) and the SEQ
 * routes them: slot 0 = the whole-BGM master (volumeBgm, sd_call.c:804
 * — it multiplies EVERY voice), the slots 1..7 = the per-channel CC7
 * through the song's layerChannels row (smf_io.c:1549 — a slot at 0
 * is SILENT, an unmanaged slot keeps the default CC7 127). The
 * engine's own C mix applies the factors live at every mix call;
 * THIS class closes the same law on the on-device AudioTrack path
 * (the W109-W twin-sync left the Java scheduler reading the parsed
 * stream but never the layer factors — an on-device OPEN cutscene
 * still played the full arrangement, the owner's "two overlapped
 * tracks" report): {@code scheduleBgm} reads the row/flags/fade ONCE
 * through the nativeBgmLayer* getters (the law arms only when BOTH
 * the row and the flags are present — a legacy all-channels block
 * keeps every factor 1, exactly the C parse's own arm gate), the
 * scheduler pass walks the 8 volumes from the arm's 0 (the engine's
 * fresh-boot zeroing), and every noteOn retrigger applies gain x
 * master x the channel's slot factor READ AT FIRE TIME (a note fired
 * 5 s into the fade gets the CURRENT master value) — the W107
 * master-volume re-apply carries the same factors at its own moment.
 * The documented simplifications: the walk advances on the pass's
 * 250 ms grid (the engine walks its own 30 Hz tick — the walk is
 * linear in dt, so the values coincide and the target snap lands
 * within one pass), and a HELD sustain tone carries its key-on's fade
 * value until its next retrigger or master re-apply (the engine
 * re-evaluates every frame; the AudioTrack volume is fire-time).
 *
 * <p>W111 (the CHARA XA VOICELINES — the W110-4 law carried on-device):
 * the room GLB's {@code audio.cutscenes[NAME].events[]} rows
 * {@code {kind:"xa", at, sfxId}} are the game's own
 * SD_Call(Sfx_XaAudio*) sites on the cutscene's DMS timeline; the LINE
 * PAYLOAD rides in the staged chara GLB's extras {@code chara.voices[]}
 * (the owner's "embed them in the EXTRAs field of the character's GLB"
 * law — the 44100 Hz wav44 output-stage form the engine registers). The
 * ENGINE fires them at its own cutscene times into its voice pool (the
 * 84/128 serial gain law, the one-shot form); Android's audible path is
 * THIS class, so {@code scheduleXa} (after the boot completes — the
 * cutscene arm + the chara loads + the resolve all land before the
 * first presented frame) reads the bound rows through the
 * nativeAudioCutsceneXa* getters and builds the bound rows' pool
 * voices as MODE_STATIC one-shot AudioTracks (the bed's own
 * {@code buildVoice} form at the voice's own rate — 44100, the wav44
 * form; the pool getter's own gain carries the 84/128 serial law) —
 * then a 100 ms OBSERVATION PASS polls the rows' fired flags (the
 * flag {@code sh1_audio_cutscene_tick} flips at the engine's EXACT
 * cutscene moment) and plays each line once at the moment it observes
 * the flip: the engine's own timeline is the fire source, never a
 * Java reconstruction of it, and the freeze semantics are inherent
 * (an invisible wallpaper's engine idles — no ticks, no fires, the
 * pass holds). The lines ride the BED track pool ({@code sTracks}) so
 * the whole bed lifecycle covers them: stop() releases, the
 * mute/activity gates pause/resume a mid-line one-shot, the W107
 * master-volume re-apply rescales a held line. A row with no staged
 * chara payload reads as data-only (voiceIdx -1, the ripper's
 * contract — nothing scheduled, a note logged); a plain room boot (no
 * cutscene program armed) is the count==0 no-op; a fire observed while
 * muted is the engine's own silent-advance class (the mix is gated,
 * the timeline advances — the line's window passes unplayed).
 */
final class Sh1AudioPlayer {

  private static final String TAG = Sh1AudioPlayer.class.getSimpleName();

  /** poll cadence / timeout while the engine thread parses the GLB */
  private static final long POLL_MS = 250L;
  private static final long TIMEOUT_MS = 12_000L;

  /** one AudioTrack per EVERY playable voice — the ALL-voices SdVoKeyOn
   *  law (w104 D2, the audio parity audit): the engine's bed_start keys
   *  every voice of every playable row (sh1_audio.c:300-304), and the
   *  cap this class may impose is the engine's own VOICE POOL bound
   *  (SH1_AUDIO_VOICE_POOL 256, sh1_audio.c:94 — the W104-F pool, the
   *  player's own documented limit), NOT a truncation of the audible
   *  bed. The native parse (16 rows x 16 voices capped by the same
   *  256-entry pool) already bounds what the getters can report, so
   *  the bound here is the parity mirror; the corpus max playable is 2 */
  private static final int MAX_TRACKS = 256;

  /** the boot generation: a newer scheduleBoot cancels the older boot */
  private static final AtomicInteger sBootGen = new AtomicInteger(0);

  /** the audio boot observer: sleeps between polls, never blocks the
   * service's engine executor or its watchdog observer */
  private static final ExecutorService sBootExecutor =
      Executors.newSingleThreadExecutor(runnable -> {
        Thread thread = new Thread(runnable, "sh1-audio-boot");
        thread.setDaemon(true);
        return thread;
      });

  private static final Object sLock = new Object();

  /** the built tracks (empty = silent no-op: no audio block / setting
   * off / parse never landed) */
  private static final List<AudioTrack> sTracks = new ArrayList<>();

  /** W107: the built bed tracks' BASE gains (the engine's per-voice
   * SdUtKeyOnV gain, pre-master) — parallel to {@link #sTracks} by
   * index, so a live master-volume change re-applies
   * setVolume(baseGain * master) without rebuilding */
  private static final List<Float> sTrackGains = new ArrayList<>();

  /** W107: the HOST volume bus mirror (0..100 -> 0..1 linear) — read at
   * every track build/retrigger, written by setMasterVolume (volatile:
   * the boot/scheduler threads read it outside sLock) */
  private static volatile float sMasterVol = 1.0f;

  private static boolean sMuted = false;
  private static boolean sActive = true;

  private Sh1AudioPlayer() {}

  /**
   * Schedule the ambient bed boot for the fresh engine: poll the native
   * surface until the audio parse is observable (voices &gt; 0 = audio
   * landed; a presented frame with zero voices = the parse already ran,
   * the room carries no audio block), then build one AudioTrack per
   * playable voice.
   *
   * @param prefs the caller's settings (the "Ambient sound" toggle)
   * @param rain  the RAIN verdict for the weatherDependent bed rows (the
   *              rain loops) — the effective weather the engine was
   *              booted with: weather 5-8 (rain wind 0-3), the engine's
   *              own E0CB0&gt;&gt;14 class law (&amp; 2)
   */
  static void scheduleBoot(SharedPreferences prefs, boolean rain) {
    final int gen = sBootGen.incrementAndGet();
    final boolean enabled = prefs.getBoolean(PREF.SH1_AUDIO, DEF.SH1_AUDIO);
    // W109-V: the persisted host volume — the boot applies it so a fresh
    // process boots at the user's volume, not the 100 default (a running
    // process keeps the statics; live changes ride
    // Sh1WallpaperService.applyAudioVolume)
    final int bootVol = prefs.getInt(PREF.SH1_AUDIO_VOLUME, DEF.SH1_AUDIO_VOLUME);
    sBootExecutor.execute(() -> {
      try {
        // wait for the parse: voices > 0 (audio landed) or a presented
        // frame with zero voices (definitely no audio block — the silent
        // no-op) or the engine dying (corrupt GLB — the watchdog's case)
        long deadline = System.currentTimeMillis() + TIMEOUT_MS;
        int voices = 0;
        boolean landed = false;
        while (System.currentTimeMillis() < deadline) {
          if (gen != sBootGen.get() || !Sh1Native.isRunning()) {
            return;   // superseded by a newer boot / engine died
          }
          voices = Sh1Native.nativeAudioVoiceCount();
          if (voices > 0) {
            landed = true;
            break;
          }
          if (Sh1Native.grabFrame() != null) {
            landed = true;   // first frame presented: the parse already ran
            break;
          }
          Thread.sleep(POLL_MS);
        }
        if (gen != sBootGen.get()) {
          return;
        }
        if (!landed) {
          Log.w(TAG, "boot: nothing presented in " + TIMEOUT_MS
              + " ms — no audio attempt");
          return;
        }
        // W109-V: carry the persisted host volume into the fresh audio
        // state — setMasterVolume arms BOTH the engine's own bus
        // (nativeAudioMasterVolume) and the sMasterVol mirror the track
        // build below reads, so the boot's voices carry the user's
        // volume from their very first sample
        setMasterVolume(bootVol);
        if (!enabled) {
          // the "Ambient sound" setting is OFF: mirror it into the
          // engine (the K_X/--mute state) and stay silent
          Sh1Native.nativeAudioMute(true);
          synchronized (sLock) {
            sMuted = true;
          }
          Log.i(TAG, "boot: ambient sound disabled (setting off)");
          return;
        }
        String status = Sh1Native.nativeAudioStatus();
        if (voices == 0) {
          Log.i(TAG, "boot: silent room (" + status + ")");
        } else {
          // re-assert the bed with the runtime rain verdict (the engine's
          // boot block already started it with the BOOT weather class);
          // playable = the returned count
          int playable = Sh1Native.nativeAudioBedStart(rain);
          Log.i(TAG, "boot: " + status + " — playable " + playable
              + (rain ? " (rain)" : ""));
          /* v50 E-F2: buildTracks UNCONDITIONALLY. The C law
           * (sh1_audio_bed_start, sh1_audio.c) STOPS every old voice
           * before starting the (possibly EMPTY) playable set — a
           * rain->dry re-assert on an all-weatherDependent room returns
           * playable == 0 and the C goes SILENT. The old playable > 0
           * guard skipped the rebuild, so the stale rain loops (infinite
           * setLoopPoints) kept sounding until the next scene switch.
           * buildTracks' EMPTY build still runs releaseLocked() under
           * sLock — the exact stop. (Latent on the shipped corpus: the
           * 3 all-wd rooms are neighbor-only; a restage or BYOA GLB
           * with an all-rain bed hits it. The flip path re-enters HERE
           * via applySettingsToEngine's scheduleBedReassert.) */
          buildTracks(rain);
        }
        // W99-G (the KDT BGM consumer): the BGM arm — the SAME poll
        // result (the parse landed); a bgm-only room (no bed voices)
        // still arms, a no-bgm room is the graceful no-op inside
        scheduleBgm(gen);
        // W111 (the chara XA voicelines): the cutscene's XA rows — a
        // cutscene boot arms them at the cutscene arm and the chara
        // loads bind the staged payloads before the first frame; a
        // plain room boot (no cutscene program) is the count==0 no-op
        // inside scheduleXa(gen).
        scheduleXa(gen);
      } catch (InterruptedException e) {
        Thread.currentThread().interrupt();
      } catch (Exception e) {
        Log.e(TAG, "boot: failed", e);
      }
    });
  }

  /** the row walk + the per-voice build — buildTracks' own body,
   *  shared verbatim with the rain-flip bed re-assert
   *  (scheduleBedReassert): the same playable law (bootPlay &&
   *  (!weatherDependent || rain)), the same buildVoice, the same pool
   *  cap. Returns false on failure (the partial built list is
   *  released here). W182. */
  private static boolean buildBedTracks(boolean rain, List<AudioTrack> built,
      List<Float> builtGains) {
    try {
      int base = 0;   // the parse appends the rows' voices consecutively
      for (int row = 0; row < 16 && built.size() < MAX_TRACKS; row++) {
        String rowJson = Sh1Native.nativeAudioBedRow(row);
        if (rowJson == null) {
          break;   // past the last bed row
        }
        JSONObject bedRow = new JSONObject(rowJson);
        int count = bedRow.optInt("voiceCount", 0);
        boolean playable = bedRow.optBoolean("bootPlay", false)
            && (!bedRow.optBoolean("weatherDependent", false) || rain);
        if (playable) {
          for (int k = 0; k < count && built.size() < MAX_TRACKS; k++) {
            AudioTrack track = buildVoice(base + k, builtGains);
            if (track != null) {
              built.add(track);
            }
          }
        }
        base += count;
      }
      if (built.size() == MAX_TRACKS) {
        /* the C's own loud pool-full note (sh1_audio.c:241-248) — a room
         * whose bed sums to the full 256-voice pool; the extra key-ons
         * drop with the engine's own one-time warning */
        Log.w(TAG, "build: the " + MAX_TRACKS + "-track pool cap reached "
            + "(the C's SH1_AUDIO_VOICE_POOL law)");
      }
    } catch (Exception e) {
      Log.e(TAG, "build: failed", e);
      for (AudioTrack track : built) {
        track.release();
      }
      return false;
    }
    return true;
  }

  /**
   * Build one MODE_STATIC AudioTrack per playable voice: constructed at
   * the voice's OWN rate, PCM16 mono, the WAV payload written whole,
   * setLoopPoints(loopStart, loopEnd, -1) while looping (FRAME indices
   * — the smpl chunk's SPU loop points), the voice gain as the volume.
   */
  private static void buildTracks(boolean rain) {
    List<AudioTrack> built = new ArrayList<>();
    List<Float> builtGains = new ArrayList<>();  // W107: the parallel base gains
    if (!buildBedTracks(rain, built, builtGains)) {
      return;
    }
    synchronized (sLock) {
      releaseLocked();
      sTracks.addAll(built);
      sTrackGains.addAll(builtGains);   // W107: the parallel base gains
    }
    if (shouldPlay()) {
      for (AudioTrack track : built) {
        track.play();
      }
      Log.i(TAG, "build: " + built.size() + " AudioTrack(s) playing");
    } else {
      Log.i(TAG, "build: " + built.size() + " AudioTrack(s) built paused"
          + " (muted=" + sMuted + ", active=" + sActive + ")");
    }
  }

  /**
   * W182 (the rain-verdict flip): the BED-ONLY re-assert — the twin's
   * own sh1_audio_bed_start law (sh1_audio.c:2858-2919: it re-keys ONLY
   * the bed rows' voices with the caller's rain verdict and never
   * touches the BGM clock or the cutscene timeline — the twin's runtime
   * weather change, K_W in sh1_main.c:1536-1597 / the Android weather
   * seam in sh1_android_glue.c:584-605, touches the audio state ONLY
   * through this bed surface). The old flip path rode the FULL
   * scheduleBoot against the RUNNING engine, whose scheduleBgm +
   * scheduleXa re-arms hard-restarted the room's song from t=0
   * (armBgmSong's stopBgmLocked + finishBgmFadeLocked + songBase = 0)
   * and replayed every already-fired XA voiceline (the engine's fired
   * latch, sh1_audio.c:5456-5462, is never cleared while the program is
   * armed — a fresh XaArm polls the same still-fired rows). The engine
   * itself was never restarted here — only the bed's rain verdict
   * changed, so only the bed re-keys.
   *
   * @param prefs the caller's settings (the "Ambient sound" toggle)
   * @param rain  the NEW rain verdict for the weatherDependent bed rows
   */
  static void scheduleBedReassert(SharedPreferences prefs, boolean rain) {
    final int gen = sBootGen.get();  /* NO bump: the armed song's and the
                                       armed XaArm's generations stay
                                       valid (a bump would retire the
                                       XaArm at xaPass's gen check) */
    final boolean enabled = prefs.getBoolean(PREF.SH1_AUDIO, DEF.SH1_AUDIO);
    sBootExecutor.execute(() -> {
      try {
        if (gen != sBootGen.get() || !Sh1Native.isRunning()) {
          return;   /* a real boot (scheduleBoot bumps) / engine dying
                       owns the surface */
        }
        if (!enabled) {
          return;   /* the OFF class: the ON-flip re-arms through
                       scheduleBoot, which re-asserts the bed with the
                       CURRENT rain verdict */
        }
        /* the C's own bed re-assert — stop every old bed voice, start
         * the new playable set (the g_csSup suppression applies inside,
         * sh1_audio.c:2866-2867) */
        int playable = Sh1Native.nativeAudioBedStart(rain);
        /* the armed XA lines' tracks ride sTracks for the lifecycle but
         * their owner is the arm — preserve them across the rebuild (a
         * mid-line pause must resume on its OWN AudioTrack; a released
         * track would kill every later fire — the old path's release-
         * Locked collateral) */
        List<AudioTrack> xaKeep = new ArrayList<>();
        synchronized (sXaLock) {
          if (sXa != null) {
            for (XaLine line : sXa.lines) {
              xaKeep.add(line.track);
            }
          }
        }
        List<AudioTrack> built = new ArrayList<>();
        List<Float> builtGains = new ArrayList<>();
        if (!buildBedTracks(rain, built, builtGains)) {
          return;
        }
        /* v50 E-F2's own stop law scoped to the BED's tracks: the EMPTY
         * build still stops the stale rain loops (the rain->dry flip on
         * an all-weatherDependent room) */
        List<AudioTrack> kept = new ArrayList<>();
        List<Float> keptGains = new ArrayList<>();
        synchronized (sLock) {
          for (int i = 0; i < sTracks.size(); i++) {
            AudioTrack t = sTracks.get(i);
            if (xaKeep.contains(t)) {
              kept.add(t);
              if (i < sTrackGains.size()) {
                keptGains.add(sTrackGains.get(i));
              }
            } else {
              try {
                t.pause();
              } catch (IllegalStateException ignored) {
              }
              t.release();
            }
          }
          sTracks.clear();
          sTrackGains.clear();
          sTracks.addAll(built);
          sTrackGains.addAll(builtGains);
          sTracks.addAll(kept);
          sTrackGains.addAll(keptGains);
        }
        if (shouldPlay()) {
          for (AudioTrack track : built) {
            track.play();
          }
        }
        Log.i(TAG, "bed re-assert: playable " + playable
            + (rain ? " (rain)" : "") + " — the BGM/XA arms untouched");
      } catch (Exception e) {
        Log.e(TAG, "bed re-assert: failed", e);
      }
    });
  }

  /** one voice -> one AudioTrack (with its base gain recorded for the
   * W107 master-volume re-apply), or null when the getters reject it */
  private static AudioTrack buildVoice(int index, List<Float> gainsOut) {
    try {
      String json = Sh1Native.nativeAudioVoiceGet(index);
      if (json == null) {
        return null;
      }
      JSONObject voice = new JSONObject(json);
      int frames = voice.getInt("frames");
      int rate = voice.getInt("rate");
      if (frames <= 0 || rate <= 0) {
        return null;
      }
      short[] pcm = Sh1Native.nativeAudioVoicePcm(index);
      if (pcm == null || pcm.length < frames) {
        return null;
      }
      AudioTrack track = new AudioTrack.Builder()
          .setAudioAttributes(new AudioAttributes.Builder()
              .setUsage(AudioAttributes.USAGE_ASSISTANCE_SONIFICATION)
              .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION)
              .build())
          .setAudioFormat(new AudioFormat.Builder()
              .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
              .setSampleRate(rate)
              .setChannelMask(AudioFormat.CHANNEL_OUT_MONO)
              .build())
          .setTransferMode(AudioTrack.MODE_STATIC)
          .setBufferSizeInBytes(frames * 2)
          .build();
      if (track.getState() != AudioTrack.STATE_INITIALIZED) {
        track.release();
        Log.e(TAG, "build: voice " + index + " AudioTrack init failed");
        return null;
      }
      int written = track.write(pcm, 0, frames);
      if (written != frames) {
        track.release();
        Log.e(TAG, "build: voice " + index + " wrote " + written + "/"
            + frames + " frames");
        return null;
      }
      /* w104 D4 (the C law): the wav_parse malformed-loop rule
       * (sh1_audio.c:179-181) — a loop outside the data (or inverted)
       * degrades to a ONE-SHOT; the raw smpl points are kept, never
       * clamped into validity (the old Math.max/min clamps WARPED a
       * malformed loop instead of dropping it). The native getter
       * already applies this law (looping=0 for the malformed class);
       * the re-derivation keeps the Java honest against a future
       * getter change — the engine's own form, verbatim.            */
      int loopStart = voice.getInt("loopStart");
      int loopEnd = voice.getInt("loopEnd");
      boolean looping = voice.optInt("looping", 0) != 0;
      if (looping && (loopStart < 0 || loopEnd > frames || loopStart >= loopEnd)) {
        looping = false;            /* the malformed loop: one-shot */
      }
      if (looping && track.setLoopPoints(loopStart, loopEnd, -1)
              != AudioTrack.SUCCESS) {
        Log.w(TAG, "build: voice " + index + " loop points rejected ("
            + loopStart + ".." + loopEnd + " of " + frames + ")");
      }
      /* w104 D3 (the C law): the RAW jnum gain — the engine reads it
       * with no clamp (sh1_audio.c:260 `v->gain = jnum(vj,"gain",1.0)`) and
       * the mixer multiplies it verbatim (:380 — the short cast is the
       * clipper); a hostile GLB's negative/over-unity gain phase-inverts /
       * over-drives in the engine where the old [0,1] clamp silenced it.
       * A platform rejection (a negative volume) logs below — the real
       * corpus is the normalized SdUtKeyOnV 0..1, so this is the
       * hostile-parity path only. */
      float gain = (float) voice.optDouble("gain", 1.0);
      /* W107 (the HOST volume bus): the master volume factor rides the
       * SAME per-voice setVolume call — the bus law is linear
       * (sh1_audio_master_volume: 0..100 -> 0..1, applied once per
       * frame in the engine's own mix_frame_at; here the per-track
       * volume IS the audible path). The BASE gain is recorded for the
       * live re-apply above. */
      if (track.setVolume(gain * sMasterVol) != AudioTrack.SUCCESS) {
        Log.w(TAG, "build: voice " + index + " volume "
            + (gain * sMasterVol) + " rejected");
      }
      gainsOut.add(gain);   // W107: the base gain, pre-master
      return track;
    } catch (Exception e) {
      Log.e(TAG, "build: voice " + index + " failed", e);
      return null;
    }
  }

  /**
   * stop the engine's bed state and release every track (scene switch,
   * editor session, teardown). Safe when nothing was ever built.
   */
  static void stop() {
    sBootGen.incrementAndGet();   // cancel any in-flight boot observer
    try {
      Sh1Native.nativeAudioBedStop();
    } catch (Throwable t) {
      Log.w(TAG, "stop: native bed stop failed", t);
    }
    // W99-G: the BGM teardown (the same generation/teardown the bed
    // uses — the observer dies on the bump, the armed song on the
    // identity check below)
    stopBgm();
    // W111: the XA voiceline teardown (the armed pass dies; the built
    // one-shot tracks release with the BED pool below)
    stopXa();
    synchronized (sLock) {
      releaseLocked();
    }
  }

  /**
   * the wallpaper surface activity: invisible or frozen wallpapers are
   * silent exactly like their raster is static. The BGM clock FREEZES
   * with it (the engine idles while invisible — no ticks — so its own
   * BGM clock stops); resuming shifts the not-yet-fired timeline right
   * by the pause span, the engine's frozen-clock semantics, drift-free.
   */
  static void setActive(boolean active) {
    synchronized (sLock) {
      sActive = active;
    }
    applyPlayState();
    if (active) {
      resumeBgmClock();
    } else {
      pauseBgmClock();
    }
    applyBgmPlayState();
  }

  /**
   * the "Ambient sound" setting: mirrors the engine's own mute state
   * (nativeAudioMute — the K_X/--mute path) and pauses/resumes the
   * tracks with it
   */
  static void setMuted(boolean muted) {
    try {
      Sh1Native.nativeAudioMute(muted);
    } catch (Throwable t) {
      Log.w(TAG, "setMuted: native mute failed", t);
    }
    synchronized (sLock) {
      sMuted = muted;
    }
    applyPlayState();
    // W99-G: the BGM tracks pause with the bed's own interplay; the
    // BGM CLOCK keeps running (the engine's mute law — the mix is
    // gated, the sequencer isn't; the song advances silently)
    applyBgmPlayState();
  }

  /** the last known mute state (this class's mirror of the setting) */
  static boolean isMuted() {
    synchronized (sLock) {
      return sMuted;
    }
  }

  /**
   * W107 (the HOST volume bus) — the wallpaper's AudioTrack volume path.
   * Mirrors the master volume 0..100 into the ENGINE's own bus
   * (nativeAudioMasterVolume — the same law the desktop cmd_volume IPC
   * rides: sh1_audio_master_volume scales mix_frame_at linearly + the
   * status line carries "vol %") AND applies the same linear factor to
   * every per-voice AudioTrack gain: the bed's built tracks re-apply
   * live (setVolume(baseGain * master) — the looping MODE_STATIC tracks
   * never re-fire on their own), the BGM's live pooled tracks re-apply
   * now and every retrigger scales at its own key-on. Orthogonal to
   * the mute (the K_X law gates the mix; this scales it).
   *
   * @param volume0100 0..100 (clamped; the engine's negative = no-op)
   */
  static void setMasterVolume(int volume0100) {
    final int v = Math.max(0, Math.min(100, volume0100));
    try {
      Sh1Native.nativeAudioMasterVolume(v);
    } catch (Throwable t) {
      Log.w(TAG, "setMasterVolume: native volume failed", t);
    }
    final float vol = v / 100f;
    sMasterVol = vol;
    // the bed: re-apply the live looping tracks' base gains
    List<AudioTrack> tracks;
    List<Float> gains;
    synchronized (sLock) {
      tracks = new ArrayList<>(sTracks);
      gains = new ArrayList<>(sTrackGains);
    }
    for (int i = 0; i < tracks.size() && i < gains.size(); i++) {
      try {
        if (tracks.get(i).setVolume(gains.get(i) * vol) != AudioTrack.SUCCESS) {
          Log.w(TAG, "setMasterVolume: track volume "
              + (gains.get(i) * vol) + " rejected");
        }
      } catch (IllegalStateException e) {
        Log.w(TAG, "setMasterVolume: track re-apply failed", e);
      }
    }
    // the BGM: re-apply the LIVE pooled tracks at their last note gain
    // (a later note-on sets its own gain x master at the retrigger)
    // W109: the layer factors ride the re-apply — the whole-BGM master
    // x the last key-on's channel slot factor, read at the re-apply
    // moment (the live fade; a held sustain tone otherwise carries its
    // key-on's fade value until its next retrigger — the fire-time
    // simplification the class header documents)
    synchronized (sBgmLock) {
      BgmSong song = sBgm;
      if (song != null) {
        for (int p = 0; p < song.pool.size(); p++) {
          if (isPoolLiveLocked(song, p, null)) {
            BgmTrack tone = song.pool.get(p);
            try {
              tone.track.setVolume((float) (tone.lastGain * vol
                  * bgmVoiceLayerGainLocked(song, tone.lastChannel)));
            } catch (IllegalStateException e) {
              Log.w(TAG, "setMasterVolume: bgm re-apply failed", e);
            }
          }
        }
      }
    }
  }

  /** the master volume mirror 0..100 (the last applied bus value) */
  static int getMasterVolume() {
    return Math.round(sMasterVol * 100f);
  }

  /** true when tracks are built (an OFF-at-boot leaves none — the
   * unmute path then re-arms through scheduleBoot); the BGM pool counts
   * (a bgm-only room has no bed tracks to re-arm otherwise) */
  static boolean hasTracks() {
    synchronized (sLock) {
      if (!sTracks.isEmpty()) {
        return true;
      }
    }
    synchronized (sBgmLock) {
      return sBgm != null && !sBgm.pool.isEmpty();
    }
  }

  /** the engine's status line — for the diagnostics surfaces */
  static String getStatus() {
    try {
      return Sh1Native.nativeAudioStatus();
    } catch (Throwable t) {
      return "audio: unavailable";
    }
  }

  /** the combined rule: only unmuted AND active wallpapers are audible */
  private static boolean shouldPlay() {
    synchronized (sLock) {
      return !sMuted && sActive;
    }
  }

  private static void applyPlayState() {
    boolean play = shouldPlay();
    List<AudioTrack> tracks;
    synchronized (sLock) {
      tracks = new ArrayList<>(sTracks);
    }
    for (AudioTrack track : tracks) {
      try {
        if (play) {
          if (track.getPlayState() == AudioTrack.PLAYSTATE_PAUSED) {
            track.play();
          }
        } else {
          track.pause();
        }
      } catch (IllegalStateException e) {
        Log.w(TAG, "pause/resume failed", e);
      }
    }
  }

  private static void releaseLocked() {
    for (AudioTrack track : sTracks) {
      try {
        track.pause();
      } catch (IllegalStateException ignored) {
      }
      track.release();
    }
    sTracks.clear();
    sTrackGains.clear();   // W107: the parallel base gains
  }

  /* ---- W99-G: the KDT BGM consumer (the AudioTrack scheduler) ---- */

  /** the scheduler pass cadence — and its LOOKAHEAD: every event whose
   *  wall moment falls within this window is posted at its EXACT moment
   *  (postAtTime, never early; a moment already past fires immediately —
   *  the engine's own missed-event burst) */
  private static final long BGM_PASS_MS = 250L;
  private static final long BGM_LOOKAHEAD_MS = 250L;

  /** the SPU's own voice law (smf_io.c:14 smf_port[24]) as the LIVE
   *  AudioTrack cap. The engine's oldest-STEAL is its own data — the
   *  Java side keeps the cap with an OLDEST-NOTE-STOP */
  private static final int BGM_MAX_TRACKS = 24;

  /** the hostile-GLB guard: a song with more events than this never arms
   *  (the C parse's own malloc failure is the first line of defense) */
  private static final int BGM_MAX_EVENTS = 65_536;

  /** the engine's own 10-minute wall-clock session cap (BGM_SESSION_CAP,
   *  sh1_bgm.c) — the infinite KDT loop's documented viewer convenience */
  private static final long BGM_SESSION_MS = 600_000L;

  /** W109: the layer slots — layerVols[0..7], bgm_update.c's own
   *  Bgm_LayersUpdate law (slot 0 = the whole-BGM master) */
  private static final int BGM_LAYER_SLOTS = 8;

  /** the scheduler looper (lazy, process-lifetime — the bed's own
   *  executor pattern: created on the first armed song, never quit); the
   *  note start/stop runnables ride it at their exact wall moments */
  private static Handler sBgmHandler;

  private static final Object sBgmLock = new Object();

  /** the armed song (null = the no-op room / torn down). The object's
   *  identity IS the boot generation: every posted runnable re-checks
   *  it, so a superseding boot or a teardown turns the stale ones into
   *  no-ops — the bed's boot-generation cancel, verbatim in spirit */
  private static BgmSong sBgm;

  /** the single periodic pass chain (self-reposting while armed) */
  private static final Runnable sBgmPass = new Runnable() {
    @Override
    public void run() {
      bgmPass();
    }
  };

  /** one (vag,pitch) tone pair's pooled AudioTrack — the decoded VAG
   *  PCM written once (the engine's own cache entry), constructed at
   *  the voice's OWN rate with the SPU sustain-loop points */
  private static final class BgmTrack {
    final AudioTrack track;
    /* W107: the last key-on's note gain (pre-master) — the live
     * master-volume re-apply scales it without waiting for the next
     * retrigger (a looping sustain tone can hold for many seconds) */
    double lastGain = 1.0;
    /* W109: the last key-on's channel — the re-apply's layer factor
     * rides it (a pooled track's audible state IS the last key-on's
     * own, the one-AudioTrack-per-pair share law) */
    int lastChannel = -1;
    BgmTrack(AudioTrack track) {
      this.track = track;
    }
  }

  /** one noteOn voice resolved at boot: its pooled track + the note's
   *  gain (vel-dependent — the per-retrigger volume) */
  private static final class BgmVoice {
    final int pool;
    final double gain;
    BgmVoice(int pool, double gain) {
      this.pool = pool;
      this.gain = gain;
    }
  }

  /** one parsed event — the C BgmEvent mirror (the sorted stream slot) */
  private static final class BgmEvent {
    final double time;
    final int type;
    final int channel;
    final int note;
    final int vel;
    final int cc7;                      /* W137: the stream CC7 payload
                                          * (-1 = not a CC7 event) */
    final int express;                  /* W219: the stream CC11 (express_5)
                                          * payload, RAW — the engine latches
                                          * c2 unmasked (smf_io.c:1568-1569);
                                          * -1 = not a CC11 event */
    BgmVoice[] voices;                 /* non-empty for the noteOn kind */
    BgmEvent(double time, int type, int channel, int note, int vel,
        int cc7, int express) {
      this.time = time;
      this.type = type;
      this.channel = channel;
      this.note = note;
      this.vel = vel;
      this.cc7 = cc7;
      this.express = express;
      this.voices = new BgmVoice[0];
    }
  }

  /** one live key-on: the identity the noteOff matches (the engine's
   *  bgm_release law) + the pooled tracks it started */
  private static final class BgmNote {
    final int channel;
    final int note;
    final int[] pool;
    /* W219: the note's own RAW per-pool gains (the engine's key-on-
     * constant pvol/tvol/vel — the gainBase law: the vol_flag
     * re-volume recomputes the whole product from these, never
     * compounding) */
    final double[] gains;
    BgmNote(int channel, int note, int[] pool, double[] gains) {
      this.channel = channel;
      this.note = note;
      this.pool = pool;
      this.gains = gains;
    }
  }

  /** the armed song's state (all under sBgmLock) */
  private static final class BgmSong {
    final List<BgmEvent> events = new ArrayList<>();
    final List<BgmTrack> pool = new ArrayList<>();
    final List<BgmNote> live = new ArrayList<>(); /* age order, oldest first */
    double loopStart = -1.0;
    double loopEnd = -1.0;
    int loopHead = 0;        /* the first event at/after the loop start */
    long wallBase = 0L;     /* SystemClock.uptimeMillis() at songBase    */
    double songBase = 0.0;  /* the song seconds at wallBase             */
    int cursor = 0;          /* the next event to schedule               */
    long lastTick = 0L;      /* the session accumulation moment          */
    long sessionMs = 0L;    /* the ACTIVE session (the pause freezes it) */
    long pausedAt = 0L;      /* 0 = running; else the freeze moment       */
    boolean walkWarned = false; /* the walk-guard log-once flag           */
    /* W109: the BGM LAYER LAW state (a null row = the law not armed —
     * the legacy all-channels form, every factor 1): the parsed song
     * row + the fade inputs, and the 8 layer volumes the pass's walk
     * advances from the arm's 0 toward the flag targets              */
    int[] layerRow = null;                  /* the 16-entry song row  */
    final double[] layerVol = new double[BGM_LAYER_SLOTS];  /* from 0 */
    final double[] layerTarget = new double[BGM_LAYER_SLOTS]; /* flags */
    double layerFade = 0.0;                  /* the Q12 fadeSpeed       */
    /* W137: the stream-CC7 law — the ROW under the C's own gate
     * (g_bgmHaveLayerCh, sh1_bgm.c:455-459) + the per-channel tracker
     * (seeded 127 at the arm, the parse's fresh-session law
     * sh1_bgm.c:1479-1483 / smf_io.c:700; written by the stream's CC7
     * events at fire) */
    int[] cc7Row = null;
    final int[] cc7 = new int[16];
    /* W219: the CC11 express_5 tracker — seeded 127 beside the CC7 pair
     * (the smf_midi init, smf_io.c:705/:700); written by the stream's
     * CC11 events, consumed at every key-on AND the held re-volume (the
     * express law applies to EVERY channel — a separate product term
     * the layer never writes) */
    final int[] express = new int[16];
  }

  /**
   * The BGM boot arm (called from the bed's own boot observer once the
   * parse is observable): reads the engine's PARSED state ONCE through
   * the nativeBgm* getters — the event stream, the loop times and every
   * (vag,pitch) pair's PCM/loop parameters — and arms the scheduler.
   * The Java side never re-parses the GLB (the engine holds the decoded
   * PCM in its cache — the bed's own reader pattern). A room with no
   * bgm block is the graceful no-op: count 0 → nothing scheduled, zero
   * errors.
   *
   * @param gen the boot generation (a newer scheduleBoot cancels the arm)
   */
  private static void scheduleBgm(final int gen) {
    BgmSong song = null;   /* v50 E-F1: the finally guard's scope — every
                              non-arm exit must release the built pool */
    try {
      int count = Sh1Native.nativeBgmEventCount();
      if (count <= 0) {
        return;                          /* no bgm block — the no-op room */
      }
      if (count > BGM_MAX_EVENTS) {      /* the hostile-GLB guard */
        Log.w(TAG, "bgm: " + count + " events exceeds the "
            + BGM_MAX_EVENTS + " cap — not armed");
        return;
      }
      String kdt = Sh1Native.nativeBgmKdtName();
      double[] loop = Sh1Native.nativeBgmLoopTimes();
      double loopStart = (loop != null && loop.length >= 2) ? loop[0] : -1.0;
      double loopEnd = (loop != null && loop.length >= 2) ? loop[1] : -1.0;
      if (loopStart >= 0.0 && loopEnd <= loopStart) {
        loopStart = loopEnd = -1.0;      /* the parse's own g_bgmHaveLoop law */
      }
      song = new BgmSong();
      song.loopStart = loopStart;
      song.loopEnd = loopEnd;
      /* W109 (the BGM LAYER LAW): the parsed layer inputs — the song row,
       * the fresh-boot flags, the fade — read ONCE with the rest of the
       * boot surface. The law arms only when BOTH the row and the flags
       * landed (the getters return EMPTY arrays for the legacy form —
       * the C parse's own arm gate, a block without layerChannels /
       * layerFlags never under-mutes what the game plays); the 8 volumes
       * arm at 0 (the engine's fresh-boot zeroing law) and the walk
       * fades them toward the flag targets.                           */
      int[] layerRow = Sh1Native.nativeBgmLayerRow();
      double[] layerFlags = Sh1Native.nativeBgmLayerFlags();
      double layerFade = Sh1Native.nativeBgmLayerFade();
      if (layerRow != null && layerRow.length > 0
          && layerFlags != null && layerFlags.length > 0) {
        song.layerRow = layerRow;
        for (int s = 0; s < BGM_LAYER_SLOTS && s < layerFlags.length; s++) {
          song.layerTarget[s] = layerFlags[s] > 0.0 ? 1.0 : 0.0;
        }
        /* the C parse's own clamp (a hostile fadeSpeed <= 0 keeps the
         * engine default Q12(0.1)) */
        song.layerFade = layerFade > 0.0 ? layerFade : 0.1;
      }
      /* W137: the stream-CC7 law's own row — under the ROW gate
       * (g_bgmHaveLayerCh, sh1_bgm.c:455-459: "the flags gate the
       * FACTORS, the row gates the stream-CC7 law") — NOT the law
       * gate above: a row parsed without the flags still governs the
       * unmanaged-channel stream CC7. EMPTY = the legacy block (every
       * stream factor 1). */
      int[] cc7Row = Sh1Native.nativeBgmLayerRowCh();
      song.cc7Row = (cc7Row != null && cc7Row.length > 0) ? cc7Row : null;
      /* the stream (the C parse's time-sorted order) + the (vag,pitch)
       * tone pool: ONE AudioTrack per pair, built at the pair's OWN
       * rate (the lossless no-resample law) with the SPU loop points */
      HashMap<Long, Integer> pairs = new HashMap<>();
      int dropped = 0;
      for (int i = 0; i < count; i++) {
        double[] e = Sh1Native.nativeBgmEvent(i);
        if (e == null || e.length < 6) {
          Log.w(TAG, "bgm: event " + i + " unreadable — not armed");
          return;                        /* the stream changed mid-read */
        }
        BgmEvent ev = new BgmEvent(e[0], (int) e[1], (int) e[2],
            (int) e[3], (int) e[4],
            e.length >= 7 ? (int) e[6] : -1,  /* W137: the CC7 payload */
            e.length >= 8 ? (int) e[7] : -1); /* W219: the express payload */
        int nVoices = (int) e[5];
        if (ev.type == Sh1Native.BGM_EV_NOTEON && nVoices > 0) {
          ArrayList<BgmVoice> voices = new ArrayList<>(nVoices);
          for (int v = 0; v < nVoices; v++) {
            double[] dv = Sh1Native.nativeBgmEventVoice(i, v);
            if (dv == null || dv.length < 4 || dv[2] <= 0.0) {
              dropped++;                /* the engine's payload-less drop class */
              continue;
            }
            long key = ((long) (int) dv[0] << 32)
                | ((long) (int) dv[1] & 0xffffffffL);
            Integer pool = pairs.get(key);
            if (pool == null) {
              BgmTrack tone = buildBgmTrack(i, v, (int) Math.round(dv[2]));
              if (tone == null) {
                dropped++;              /* payload-less / track init failed */
                continue;
              }
              song.pool.add(tone);
              pool = song.pool.size() - 1;
              pairs.put(key, pool);
            }
            voices.add(new BgmVoice(pool, dv[3]));
          }
          ev.voices = voices.toArray(new BgmVoice[0]);
        }
        song.events.add(ev);
      }
      if (song.events.isEmpty() || song.pool.isEmpty()) {
        Log.i(TAG, "bgm: '" + kdt + "' carries no playable tone — silent");
        return;
      }
      /* the loop head: the first event STRICTLY after the loop start
       * (the engine's own wrap-rewind index, sh1_bgm_tick's cursor reset);
       * the marker tick's events play once — 0x63/0x14 is the RETURN
       * point saved at the END of that tick (smf_mid.c:937-945). A
       * degenerate loop with NOTHING past its start plays once (the
       * hostile-GLB class — the engine would spin its wrap silently) */
      if (loopStart >= 0.0) {
        int head = 0;
        while (head < song.events.size()
            && song.events.get(head).time <= loopStart) {
          head++;
        }
        if (head >= song.events.size()) {
          Log.w(TAG, "bgm: the loop start " + loopStart
              + " s is past the last event — playing once");
          loopStart = loopEnd = -1.0;
          song.loopStart = song.loopEnd = -1.0;
        } else {
          song.loopHead = head;
        }
      }
      if (dropped > 0) {
        Log.i(TAG, "bgm: " + dropped + " payload-less note voice(s)"
            + " dropped (the engine's own cache-miss class)");
      }
      if (gen != sBootGen.get()) {
        return;                         /* superseded by a newer boot — the
                                          finally releases the built pool (the
                                          v50 E-F1 leak: the boot executor
                                          races the service executor; the
                                          tracks hold native MODE_STATIC
                                          buffers no finalizer ever frees) */
      }
      armBgmSong(song, kdt);
      song = null;                      /* armed — sBgm owns the pool now */
    } catch (Exception e) {
      Log.e(TAG, "bgm: boot failed", e);  /* the finally releases the pool */
    } finally {
      if (song != null) {
        releaseBgmPool(song);
      }
    }
  }

  /** v50 E-F1: release a BUILT (never-armed) song's pool — the same
   *  pause+release law stopBgmLocked applies to the armed song; every
   *  scheduleBgm exit that does not hand the song to armBgmSong must run
   *  this (the unreadable-event return, the empty-pool return, the
   *  superseded-boot return, the catch) — the built AudioTracks hold
   *  native MODE_STATIC buffers that no finalizer releases. */
  private static void releaseBgmPool(BgmSong song) {
    for (BgmTrack tone : song.pool) {
      try {
        tone.track.pause();
      } catch (IllegalStateException ignored) {
      }
      tone.track.release();
    }
    song.pool.clear();
  }

  /**
   * One (vag,pitch) pair's MODE_STATIC AudioTrack — the bed's own
   * buildVoice form: constructed at the voice's OWN rate, PCM16 mono, the
   * decoded payload written whole, setLoopPoints(loopStart, loopEnd, -1)
   * while looping (FRAME indices — the SPU sustain loop). Null when the
   * getters reject the voice (the payload-less class). The per-NOTE
   * gain is NOT set here — it is vel-dependent and applied at every
   * retrigger.
   */
  private static BgmTrack buildBgmTrack(int ev, int v, int rate) {
    try {
      double[] info = Sh1Native.nativeBgmVoiceGet(ev, v);
      if (info == null || info.length < 4) {
        return null;                    /* the payload-less voice */
      }
      int frames = (int) info[0];
      if (frames <= 0 || rate <= 0) {
        return null;
      }
      short[] pcm = Sh1Native.nativeBgmVoicePcm(ev, v);
      if (pcm == null || pcm.length < frames) {
        return null;
      }
      AudioTrack track = new AudioTrack.Builder()
          .setAudioAttributes(new AudioAttributes.Builder()
              .setUsage(AudioAttributes.USAGE_ASSISTANCE_SONIFICATION)
              .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION)
              .build())
          .setAudioFormat(new AudioFormat.Builder()
              .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
              .setSampleRate(rate)
              .setChannelMask(AudioFormat.CHANNEL_OUT_MONO)
              .build())
          .setTransferMode(AudioTrack.MODE_STATIC)
          .setBufferSizeInBytes(frames * 2)
          .build();
      if (track.getState() != AudioTrack.STATE_INITIALIZED) {
        track.release();
        Log.e(TAG, "bgm: tone (" + ev + "," + v + ") AudioTrack init failed");
        return null;
      }
      int written = track.write(pcm, 0, frames);
      if (written != frames) {
        track.release();
        Log.e(TAG, "bgm: tone (" + ev + "," + v + ") wrote " + written
            + "/" + frames + " frames");
        return null;
      }
      if (info[3] != 0) {               /* the sustain loop — the engine's
                                          * own arm (bgm_fire: pcm->sustain &&
                                          * loopStart >= 0 && loopEnd >
                                          * loopStart, sh1_bgm.c:392-393):
                                          * the RAW loop points, never
                                          * clamped (w104 D4's same form;
                                          * the getter already gated looping
                                          * on their validity)             */
        int loopStart = (int) info[1];
        int loopEnd = (int) info[2];
        if (loopEnd > loopStart
            && track.setLoopPoints(loopStart, loopEnd, -1)
                != AudioTrack.SUCCESS) {
          Log.w(TAG, "bgm: tone (" + ev + "," + v + ") loop points rejected ("
              + loopStart + ".." + loopEnd + " of " + frames + ")");
        }
      }
      return new BgmTrack(track);
    } catch (Exception e) {
      Log.e(TAG, "bgm: tone (" + ev + "," + v + ") failed", e);
      return null;
    }
  }

  /** arm the parsed song: replace any prior song (the boot-generation
   *  cancel — the stale song's pending runnables die on the identity
   *  check), start the clock at now, post the first scheduler pass */
  private static void armBgmSong(BgmSong song, String kdt) {
    synchronized (sBgmLock) {
      /* W117 (W2-D): a new song flushes any in-flight stop fade — the
       * engine's song change waits for the fade, then Sd_BgmSet; the C
       * twin's start silences the old voices immediately (the same end
       * state on its own clock domain, sh1_bgm.c's W2-D comment). The
       * stopBgmLocked here may itself arm a fade for the old ARMED song
       * — flush it too: the new start silences the old outright. */
      stopBgmLocked();
      finishBgmFadeLocked();
      /* W149: a new song resets BOTH master variables to 40/40 —
       * func_80046A70 (sd_call.c:726-727), clearing any prior duck. */
      sBgmDuckTarget = BGM_VOL_FULL;
      sBgmDuckSet = BGM_VOL_FULL;
      sBgmDuckPassPosted = false;
      if (sBgmHandler != null) {
        sBgmHandler.removeCallbacks(sBgmDuckPass);
      }
      /* W137: the fresh-slot CC7 seed — the parse's fresh-session law
       * (the mvol_3 default 127, smf_io.c:700; sh1_bgm.c:1479-1483) */
      for (int c = 0; c < 16; c++) {
        song.cc7[c] = 127;
      }
      /* W219: the express tracker seeds with the CC7 pair (the engine's
       * smf_midi init — express_5 127 at smf_io.c:705) */
      for (int c = 0; c < 16; c++) {
        song.express[c] = 127;
      }
      long now = SystemClock.uptimeMillis();
      song.wallBase = now;
      song.songBase = 0.0;
      song.lastTick = now;
      sBgm = song;
    }
    ensureBgmThread();
    postBgmPass();
    Log.i(TAG, "bgm: armed " + kdt + " — " + song.events.size()
        + " events, " + song.pool.size() + " tone track(s)"
        + (song.loopStart >= 0.0
            ? ", loop " + song.loopStart + ".." + song.loopEnd
                + " s (infinite)"
            : ", no loop (plays once)")
        + (song.layerRow != null
            ? ", layer law armed (fade " + song.layerFade + "/s)"
            : ""));
  }

  /** W117 (W2-D): the BGM stop-fade state — the fading song (the pool
   *  sounds on under the ramping master), the fade's start master and
   *  clock, and the pass runnable (30 ms ~= one 30 Hz engine update per
   *  step; the looper is process-lifetime, the runnable cannot orphan).
   *  W125: 3.0/s = 4/40 * 30 Hz — volumeBgmToSet's full scale is 40
   *  (sd_call.c:375/:804) and the task runs once per MainLoop iteration,
   *  30 Hz in gameplay (game_main.c:214 + g_IntervalVBlanks=2,
   *  game_sys_states.c:90), so the engine's 10 updates take 0.333 s. */
  private static final double BGM_STOP_RATE_PER_S = 3.0; // 4/40 * 30 Hz
  private static final long BGM_STOP_FADE_MS = 30L;

  /** W149: the XA voice-line BGM duck — gSDVolConfig.volumeBgm /
   *  volumeBgmToSet on the engine's own 0..40 scale (sd_call.c:375-376).
   *  Sd_XaAudioPlay's XaLoadState_Initialize drops the BGM master target
   *  to 24 while a line streams (sd_call.c:861-866); Sd_XaAudioStop's
   *  Cleanup restores 40 when the line ends (sd_call.c:1128-1133). The
   *  smoothed value moves ONE whole unit per 30 Hz task update with
   *  VOL_EPSILON = Q7(1/64) = 2 units of the 0..40 scale (sd_call.c:1688,
   *  :1764-1781), guarded by the SD fade variable (bgmFadeSpeed == 0,
   *  sd_call.c:863/:1130 — Java's sBgmFading owns the ramp while armed).
   *  A new song resets BOTH to 40 (sd_call.c:726-727). */
  private static final int BGM_VOL_FULL = 40;
  private static final int BGM_VOL_XA = 24;
  private static final int BGM_VOL_EPS = 2;
  private static final long BGM_DUCK_STEP_MS = 33L; /* 30 Hz task update */
  private static int sBgmDuckTarget = BGM_VOL_FULL; /* volumeBgm */
  private static int sBgmDuckSet = BGM_VOL_FULL;    /* volumeBgmToSet */
  private static boolean sBgmDuckPassPosted = false;
  private static final Runnable sBgmDuckPass = new Runnable() {
    @Override
    public void run() {
      bgmDuckPassStep();
    }
  };

  /** the W149 BGM master factor (volumeBgmToSet / 40), multiplied on
   *  EVERY BGM voice on top of the layer/slot gains (sd_call.c:804) */
  private static double bgmDuckMaster() {
    return (double) sBgmDuckSet / (double) BGM_VOL_FULL;
  }

  /** the W149 duck's two arms (sd_call.c:861-866 / :1128-1133). The
   *  engine reaches the duck arm only for a line with a real XA row;
   *  the guard is the SD fade variable (Java's in-flight stop fade). */
  private static void bgmDuckSetLocked(int target) {
    if (sBgmFading != null) {
      return;               /* bgmFadeSpeed != 0: the fade owns the master */
    }
    sBgmDuckTarget = target;
    if (sBgmDuckSet != sBgmDuckTarget && !sBgmDuckPassPosted) {
      Handler handler = sBgmHandler;
      if (handler != null) {
        sBgmDuckPassPosted = true;
        handler.removeCallbacks(sBgmDuckPass);
        handler.postDelayed(sBgmDuckPass, BGM_DUCK_STEP_MS);
      }
    }
  }

  /** one 30 Hz task update of the volumeBgm -> volumeBgmToSet smoothing
   *  (sd_call.c:1764-1781): a whole unit toward the target, snapping
   *  under VOL_EPSILON, then live re-apply on every BGM track. 40 -> 24
   *  lands on the 15th update (40-15 = 25, |25-24| = 1 < 2 -> snap 24). */
  private static void bgmDuckPassStep() {
    synchronized (sBgmLock) {
      sBgmDuckPassPosted = false;
      if (sBgmFading != null) {
        return;             /* the fade branch owns the master */
      }
      if (sBgmDuckSet != sBgmDuckTarget) {
        if (sBgmDuckSet < sBgmDuckTarget) {
          sBgmDuckSet++;
          if (sBgmDuckTarget - sBgmDuckSet < BGM_VOL_EPS) {
            sBgmDuckSet = sBgmDuckTarget;
          }
        } else {
          sBgmDuckSet--;
          if (sBgmDuckSet - sBgmDuckTarget < BGM_VOL_EPS) {
            sBgmDuckSet = sBgmDuckTarget;
          }
        }
        bgmApplyDuckLocked();
      }
      if (sBgmDuckSet != sBgmDuckTarget && !sBgmDuckPassPosted) {
        Handler handler = sBgmHandler;
        if (handler != null) {
          sBgmDuckPassPosted = true;
          handler.postDelayed(sBgmDuckPass, BGM_DUCK_STEP_MS);
        }
      }
    }
  }

  /** live re-apply of the W149 master to every BGM track (the C's
   *  Sd_BgmVolumeSet per task update, sd_call.c:1765-1781) */
  private static void bgmApplyDuckLocked() {
    BgmSong song = sBgm;
    if (song != null) {
      for (int p = 0; p < song.pool.size(); p++) {
        BgmTrack tone = song.pool.get(p);
        try {
          tone.track.setVolume((float) (tone.lastGain * sMasterVol
              * bgmVoiceLayerGainLocked(song, tone.lastChannel)));
        } catch (IllegalStateException ignored) {
        }
      }
    }
    BgmSong fading = sBgmFading;
    if (fading != null) {
      for (int p = 0; p < fading.pool.size(); p++) {
        BgmTrack tone = fading.pool.get(p);
        try {
          tone.track.setVolume((float) (tone.lastGain * sMasterVol
              * bgmDuckMaster() * bgmSlotLayerLocked(fading, tone.lastChannel)));
        } catch (IllegalStateException ignored) {
        }
      }
    }
  }
  private static BgmSong sBgmFading = null;
  private static double sBgmFadeMaster0 = 0.0;
  private static long sBgmFadeStartMs = 0L;
  private static final Runnable sBgmFadePass = new Runnable() {
    @Override
    public void run() {
      bgmFadePassStep();
    }
  };

  /** the scheduler looper — lazy, process-lifetime (the bed's own
   *  executor pattern: created on the first armed song, never quit) */
  private static void ensureBgmThread() {
    synchronized (sBgmLock) {
      if (sBgmHandler != null) {
        return;
      }
      HandlerThread thread = new HandlerThread("sh1-bgm-scheduler");
      thread.start();
      sBgmHandler = new Handler(thread.getLooper());
    }
  }

  /** (re)start the single scheduler pass chain */
  private static void postBgmPass() {
    Handler handler = sBgmHandler;
    if (handler == null) {
      return;
    }
    handler.removeCallbacks(sBgmPass);
    handler.post(sBgmPass);
  }

  /**
   * The scheduler pass (the camtrack scheduler's lookahead law): every
   * event whose wall moment falls within the lookahead is posted at its
   * EXACT moment (postAtTime — never early; already-past moments fire
   * immediately, the engine's own missed-event burst); the loop wrap
   * advances the clock mapping when the WRAP moment itself is within
   * the lookahead (the NRPN jump: the clock wraps to the loop start,
   * the cursor rewinds past the song head — the engine's own
   * sh1_bgm_tick law, exact wall math so nothing drifts across wraps);
   * the pass self-reposts while a song is armed and running.
   */
  private static void bgmPass() {
    long now = SystemClock.uptimeMillis();
    long horizon = now + BGM_LOOKAHEAD_MS;
    boolean keep = false;
    int guard = 0;
    for (;;) {
      if (++guard > 10_000) {           /* a hostile loop-span guard: the
                                          * walk defers to the next pass */
        synchronized (sBgmLock) {
          if (sBgm != null && !sBgm.walkWarned) {
            sBgm.walkWarned = true;    /* log once per song */
            Log.w(TAG, "bgm: the walk guard tripped — deferring the "
                + "schedule (a hostile loop span?)");
          }
        }
        keep = true;
        break;
      }
      synchronized (sBgmLock) {
        BgmSong song = sBgm;
        if (song == null) {
          break;                        /* torn down — the pass chain ends */
        }
        if (song.pausedAt != 0L) {
          break;                        /* frozen (an inactive wallpaper) */
        }
        keep = true;
        long dtMs = now - song.lastTick;  /* W109: the fade walk's dt */
        song.sessionMs += dtMs;           /* the ACTIVE session */
        song.lastTick = now;
        if (song.sessionMs >= BGM_SESSION_MS) {  /* the engine's 10-min cap */
          stopBgmLocked();
          Log.i(TAG, "bgm: the 10-minute session cap — stopped");
          keep = false;
          break;
        }
        advanceBgmLayersLocked(song, dtMs);  /* W109: the layer fade walk */
        double endT = song.loopStart >= 0.0 ? song.loopEnd
            : Double.POSITIVE_INFINITY; /* the iteration's schedule bound */
        boolean dueLater = false;        /* the next event is beyond the
                                          * lookahead (vs. past the loop end) */
        while (song.cursor < song.events.size()
            && song.events.get(song.cursor).time <= endT) {
          BgmEvent ev = song.events.get(song.cursor);
          long wall = song.wallBase + toWallMs(ev.time - song.songBase);
          if (wall > horizon) {
            dueLater = true;             /* due at a later pass */
            break;
          }
          postBgmEvent(song, ev, wall);
          song.cursor++;
        }
        if (dueLater) {
          break;                        /* the next event isn't due yet */
        }
        /* the iteration is exhausted — the events past the loop end never
         * fire (the engine's clock jumps before them); the wrap or the end */
        if (song.loopStart < 0.0) {
          break;                        /* no loop: the stream plays once */
        }
        long wallWrap = song.wallBase
            + toWallMs(song.loopEnd - song.songBase);
        if (wallWrap > horizon) {
          break;
        }
        /* the wrap: the clock jumps to the loop start, the cursor rewinds
         * to the first event at/after it (the song head never replays) */
        song.wallBase = wallWrap;
        song.songBase = song.loopStart;
        song.cursor = song.loopHead;
      }
    }
    if (keep && sBgmHandler != null) {
      sBgmHandler.postDelayed(sBgmPass, BGM_PASS_MS);
    }
  }

  /**
   * W109: the LAYER FADE walk — the engine's per-frame Bgm_LayersUpdate
   * (bgm_update.c:120-262) sampled at the scheduler's own pass cadence:
   * the 8 layer volumes (slot 0 = the master) advance from the arm's 0
   * toward the parsed flag targets — the turn-ON rate is TWICE the
   * turn-OFF (the decomp's own "@hack" doubling, bgm_update.c:211 —
   * (dt*fade)&gt;&gt;11 vs (dt*fade)&gt;&gt;12 at :217). The walk is linear in
   * dt, so the 250 ms sampling reaches the same values the engine's
   * 30 Hz grid does; the target snap clamps at the same wall moment
   * (bgm_update.c:222-237's own clamp law, mirrored). The pause freeze
   * (the inactive wallpaper) stops the walk with the clock — the
   * engine idles while invisible, no ticks, no fade.
   */
  private static void advanceBgmLayersLocked(BgmSong song, long dtMs) {
    if (song.layerRow == null || dtMs <= 0L) {
      return;               /* the legacy form / a zero-length pass */
    }
    double adv = (dtMs / 1000.0) * song.layerFade;
    if (adv > 1.0) {
      adv = 1.0;            /* the engine's own huge-dt clamp */
    }
    for (int s = 0; s < BGM_LAYER_SLOTS; s++) {
      double t = song.layerTarget[s];
      double v = song.layerVol[s];
      if (v < t) {
        v += 2.0 * adv;     /* the ON rate: (dt*fade)>>11 — the @hack */
        if (v > t) v = t;
      } else if (v > t) {
        v -= adv;           /* the OFF rate: (dt*fade)>>12 */
        if (v < t) v = t;
      }
      song.layerVol[s] = v;
    }
  }

  /** W109: the whole-BGM master — slot 0's volume (volumeBgm =
   *  (v*40)/127, sd_call.c:804 — the seq mvol multiplies EVERY note);
   *  1.0 for the legacy (law-not-armed) form, the C's own
   *  bgm_master_factor law */
  private static double bgmMasterLayerLocked(BgmSong song) {
    return song.layerRow == null ? 1.0 : song.layerVol[0];
  }

  /** W109: the channel's slot factor — the song row maps the SEQ
   *  channel to a layer slot: slot 0 or >7 = UNMANAGED (the default
   *  CC7 127 = full) = factor 1 (the hostile row included); a managed
   *  slot 1..7 = its CURRENT volume (0 = SILENT — the CC7 law,
   *  smf_io.c:1549). 1.0 for the legacy form, the C's own
   *  bgm_layer_factor law. */
  private static double bgmSlotLayerLocked(BgmSong song, int channel) {
    if (song.layerRow == null) {
      return 1.0;
    }
    int slot = song.layerRow[channel & 0xF];
    if (slot <= 0 || slot >= BGM_LAYER_SLOTS) {
      return 1.0;
    }
    return song.layerVol[slot];
  }

  /** W137: the stream's OWN CC7 factor for a channel the layer never
   *  writes — the engine's mvol_3 law (smf_io.c:310's product term;
   *  seeded 127 at smf_io.c:700, written by the stream's control_change
   *  case 0x7 — the C twin's bgm_stream_cc7_factor, sh1_bgm.c:487-493).
   *  A MANAGED slot keeps 1.0 (the layer's per-frame CC7 write owns the
   *  channel — bgmSlotLayerLocked IS that law); no row parsed at all
   *  (the legacy block) keeps the all-audible form. */
  private static double bgmStreamCc7Locked(BgmSong song, int channel) {
    if (song.cc7Row == null) {
      return 1.0;            /* legacy: no row emitted */
    }
    int slot = song.cc7Row[channel & 0xF];
    if (slot > 0 && slot < BGM_LAYER_SLOTS) {
      return 1.0;           /* managed: the layer's own CC7 write */
    }
    return (double) song.cc7[channel & 0xF] / 127.0;
  }

  /** W219: the CC11 express_5 factor — the engine multiplies it into
   *  EVERY channel's key-on volume product (smf_io.c:310: l_vol = mvol
   *  * master_vol * express_5 * mvol_3 >> 14). Unlike CC7 (the layer's
   *  per-frame Sd_MidiChannelsVolumeSet owns the managed channels'
   *  mvol_3), express_5 is a SEPARATE product term the layer never
   *  writes — the factor applies to managed channels too (the C twin's
   *  bgm_express_factor, sh1_bgm.c). The corpus census: ALL 40 KDTs
   *  carry CC11 rows (B.KDT 652 / 636 mid-song) — the expression
   *  dynamics were unmodeled and every note played at full volume. */
  private static double bgmExpressLocked(BgmSong song, int channel) {
    return (double) song.express[channel & 0xF] / 127.0;
  }

  /** W109: the two together — the per-voice layer gain every retrigger
   *  and the master-volume re-apply multiply in (read at the call's own
   *  moment: the fire moment / the re-apply moment — the fade is live) */
  private static double bgmVoiceLayerGainLocked(BgmSong song, int channel) {
    /* W149: the XA voice-line duck (volumeBgmToSet / 40) multiplies the
     * whole BGM on top of the layer/slot gains (sd_call.c:804/:1765-1781) */
    return bgmMasterLayerLocked(song) * bgmSlotLayerLocked(song, channel)
        * bgmDuckMaster();
  }

  /** an event's wall-moment posting — the runnable fires at the exact
   *  moment and dies on the song-identity check when superseded */
  private static void postBgmEvent(final BgmSong song, final BgmEvent ev,
      long wall) {
    sBgmHandler.postAtTime(() -> bgmFire(song, ev), wall);
  }

  /** the hostile-time clamp: a NaN lands at 0 (the immediate class);
   *  the plain cast saturates the infinities (never posted — an
   *  out-of-horizon moment breaks the walk first) */
  private static long toWallMs(double songSeconds) {
    if (Double.isNaN(songSeconds)) {
      return 0L;
    }
    return (long) (songSeconds * 1000.0);
  }

  /** the event dispatch (on the scheduler thread): noteOns start their
   *  voices' pooled tracks, noteOff/keyOff stop the matching key-ons */
  private static void bgmFire(BgmSong song, BgmEvent ev) {
    boolean play = shouldPlay();         /* the mute/activity gate */
    synchronized (sBgmLock) {
      if (song != sBgm) {
        return;                         /* superseded by a newer boot */
      }
      if (ev.type == Sh1Native.BGM_EV_NOTEON) {
        bgmNoteOnLocked(song, ev, play);
      } else if (ev.type == Sh1Native.BGM_EV_NOTEOFF
          || ev.type == Sh1Native.BGM_EV_KEYOFF) {
        bgmNoteOffLocked(song, ev);
      } else if (ev.type == Sh1Native.BGM_EV_OTHER && ev.cc7 >= 0) {
        /* W137: the stream's own CC7 event — the tracker update (the
         * engine's control_change case 0x7, smf_io.c:1548-1552; the
         * C twin's bgm_fire branch, sh1_bgm.c:731-736). Only the
         * unmanaged channels consume it (at the note fire, in the bake
         * below); every corpus CC7 precedes every note — all at t=0
         * (sh1_bgm.c:440-445) */
        song.cc7[ev.channel & 0xF] = ev.cc7;
      } else if (ev.type == Sh1Native.BGM_EV_OTHER && ev.express >= 0) {
        /* W219: the stream's CC11 (expression) event — the engine's
         * control_change case 0xB (smf_io.c:1568-1572: express_5 = c2,
         * RAW) + the vol_flag re-volume (smf_io.c:1783-1793): the
         * channel's HELD voices — stat_16 != 0, key_off clears it at
         * :1245, so a release-tail voice keeps its pre-CC11 volume —
         * re-run the whole smf_io.c:310 product with the CURRENT
         * trackers and smf_vol_set writes it live. The Java mirror:
         * the tracker latch + the live notes of the channel re-baking
         * each pooled track's volume from the note's own raw gains
         * (the C's gainBase law — never compounding); song.live IS the
         * held set (the noteOff's immediate stop removes the note —
         * the documented simplification — so no release tails exist
         * here to exclude). */
        int ch = ev.channel & 0xF;
        song.express[ch] = ev.express;
        for (BgmNote note : song.live) {
          if (note.channel != (ev.channel & 0xF)) {
            continue;
          }
          for (int k = 0; k < note.pool.length; k++) {
            BgmTrack tone = song.pool.get(note.pool[k]);
            double baked = note.gains[k] * bgmStreamCc7Locked(song, ch)
                * bgmExpressLocked(song, ch);
            tone.lastGain = baked;
            try {
              tone.track.setVolume((float) (baked * sMasterVol
                  * bgmVoiceLayerGainLocked(song, ch)));
            } catch (IllegalStateException e) {
              /* a released/failed track — the next key-on re-arms it */
            }
          }
        }
      }
      /* the other data-only kinds ride the stream untouched */
    }
  }

  /**
   * The key-on: every voice's pooled track restarts at its head with the
   * NOTE's gain (vel is the event's own — the volume is per-retrigger).
   * The engine's laws kept: the same-(channel,note) identity is re-keyed
   * (the prior key-on stops — bgm_voice_alloc's pass 1), and the live
   * count stays at the SPU's 24-voice law by stopping the OLDEST note.
   */
  private static void bgmNoteOnLocked(BgmSong song, BgmEvent ev,
      boolean play) {
    for (Iterator<BgmNote> it = song.live.iterator(); it.hasNext(); ) {
      BgmNote note = it.next();
      if (note.channel == ev.channel && note.note == ev.note) {
        stopNoteLocked(song, note);     /* the re-key pass */
        it.remove();
      }
    }
    /* dedupe the note's own voices (a shared (vag,pitch) pair restarts
     * once) + cap the key-on at the SPU's own 24-voice law */
    ArrayList<Integer> start = new ArrayList<>(ev.voices.length);
    ArrayList<Double> gains = new ArrayList<>(ev.voices.length);
    for (BgmVoice voice : ev.voices) {
      if (start.size() >= BGM_MAX_TRACKS) {
        break;                          /* the SPU's own voice cap */
      }
      if (!start.contains(voice.pool)) {
        start.add(voice.pool);
        gains.add(voice.gain);
      }
    }
    if (start.isEmpty()) {
      return;                           /* a payload-less key-on (dropped) */
    }
    /* the live cap: stop the OLDEST note until this key-on fits */
    while (!song.live.isEmpty()
        && liveTracksLocked(song) + newTracksLocked(song, start)
            > BGM_MAX_TRACKS) {
      stopNoteLocked(song, song.live.remove(0));
    }
    /* start the pooled tracks: the head at 0, the note's gain (scaled by
     * the master bus + the LAYER factors read AT the fire moment — the
     * fade is live), the play gate (a muted key-on starts paused — the
     * engine's silent advance; unmuting resumes the still-live ones) */
    for (int k = 0; k < start.size(); k++) {
      startPoolLocked(song, start.get(k), gains.get(k), ev.channel, play);
    }
    int[] pools = new int[start.size()];
    double[] poolsGain = new double[start.size()];   /* W219: the raw bases */
    for (int k = 0; k < pools.length; k++) {
      pools[k] = start.get(k);
      poolsGain[k] = gains.get(k);
    }
    song.live.add(new BgmNote(ev.channel, ev.note, pools, poolsGain));
  }

  /**
   * The key-off (noteOff/keyOff — the engine's bgm_release law): every
   * live key-on with the event's (channel,note) identity stops. The
   * engine releases the sustain loop and plays the tail to the VAG's
   * natural end; the Java consumer stops at the noteOff's wall moment
   * (the scheduler law the AudioTrack path prescribes — an immediate
   * stop, the documented simplification).
   */
  private static void bgmNoteOffLocked(BgmSong song, BgmEvent ev) {
    for (Iterator<BgmNote> it = song.live.iterator(); it.hasNext(); ) {
      BgmNote note = it.next();
      if (note.channel == ev.channel && note.note == ev.note) {
        stopNoteLocked(song, note);
        it.remove();
      }
    }
  }

  /** retrigger one pooled track: the head resets to 0 (the re-key law),
   *  the NOTE's gain applies (W107: scaled by the master volume — the
   *  same linear bus law, live at every key-on; W109: scaled by the
   *  LAYER factors — the whole-BGM master x the channel's slot factor,
   *  READ AT FIRE TIME: the fade is live, a note fired 5 s into the
   *  fade gets the current master value), the play gate carries the
   *  mute interplay */
  private static void startPoolLocked(BgmSong song, int poolIdx,
      double gain, int channel, boolean play) {
    BgmTrack tone = song.pool.get(poolIdx);
    AudioTrack track = tone.track;
    try {
      if (track.getPlayState() == AudioTrack.PLAYSTATE_PLAYING) {
        track.pause();                  /* a shared/late restart */
      }
      track.setPlaybackHeadPosition(0); /* the fresh key-on position */
      /* w104 D3's same form: the RAW engine gain — the C's (vel/127) *
       * (toneVol/127)/32 (sh1_bgm.c:624-625) multiplied verbatim in the
       * mixer (:504); the old [0,1] clamp capped a hostile vel/toneVol
       * the engine scales raw (a platform rejection logs below) */
      /* W137: the unmanaged-channel stream CC7 bakes into the key-on
       * gain — the engine's volume_calc mvol_3 term (smf_io.c:310)
       * consumed at key-on (smf_io.c:1148; the C twin's
       * v->gain = evv->gain * bgm_stream_cc7_factor(ev->channel),
       * sh1_bgm.c:714). The pass dispatches the stream's CC7 events at
       * their own wall moments first, so the tracker value here IS the
       * C's own tracker at this note's key-on (every corpus CC7 precedes
       * every note — all at t=0, sh1_bgm.c:440-445; a later CC7
       * re-volumes only LATER notes here where the engine re-volumes
       * the sounding ones too, smf_io.c:1783-1793 — the corpus carries
       * none). The baked gain becomes the track's lastGain base so
       * every live re-apply site inherits it (the C's v->gain IS the
       * baked voice gain — the mix multiplies master x layer on top,
       * sh1_bgm.c:1413) */
      double baked = gain * bgmStreamCc7Locked(song, channel)
          * bgmExpressLocked(song, channel);   /* W219: the express_5
          product term — smf_io.c:310, EVERY channel (a separate term
          the layer never writes) */
      float vol = (float) (baked * sMasterVol
          * bgmVoiceLayerGainLocked(song, channel));  /* W107 x the bus,
                                                          W109 x the law,
                                                          W137 x the CC7 */
      if (track.setVolume(vol) != AudioTrack.SUCCESS) {
        Log.w(TAG, "bgm: retrigger volume " + vol + " rejected");
      }
      tone.lastGain = baked;     /* W107/W137: the baked base (the C's v->gain) */
      tone.lastChannel = channel;  /* W109: the re-apply's layer slot */
      if (play) {
        track.play();
      }
    } catch (IllegalStateException e) {
      Log.w(TAG, "bgm: retrigger failed", e);
    }
  }

  /** stop one key-on's pooled tracks — a track SHARED with another live
   *  key-on keeps sounding (the one-AudioTrack-per-pair law's share) */
  private static void stopNoteLocked(BgmSong song, BgmNote note) {
    for (int p : note.pool) {
      if (!isPoolLiveLocked(song, p, note)) {
        try {
          song.pool.get(p).track.pause();
        } catch (IllegalStateException ignored) {
        }
      }
    }
  }

  /** the count of DISTINCT pooled tracks the live key-ons sound */
  private static int liveTracksLocked(BgmSong song) {
    int count = 0;
    for (int p = 0; p < song.pool.size(); p++) {
      if (isPoolLiveLocked(song, p, null)) {
        count++;
      }
    }
    return count;
  }

  /** the number of the given pooled tracks not already sounding */
  private static int newTracksLocked(BgmSong song, List<Integer> start) {
    int fresh = 0;
    for (int p : start) {
      if (!isPoolLiveLocked(song, p, null)) {
        fresh++;
      }
    }
    return fresh;
  }

  /** is the pooled track p referenced by any live key-on (except one)? */
  private static boolean isPoolLiveLocked(BgmSong song, int p,
      BgmNote except) {
    for (BgmNote note : song.live) {
      if (note == except) {
        continue;
      }
      for (int q : note.pool) {
        if (q == p) {
          return true;
        }
      }
    }
    return false;
  }

  /* the BGM interplay — the bed's own contracts, applied to the pooled
   * tracks: setMuted pauses them (the BGM clock keeps running — the
   * engine's own mute law: the mix is gated, the sequencer isn't);
   * setActive pauses them AND freezes the clock while inactive (the
   * engine idles while invisible — no ticks — so its BGM clock stops) */

  private static void applyBgmPlayState() {
    boolean play = shouldPlay();
    List<AudioTrack> targets = new ArrayList<>();
    synchronized (sBgmLock) {
      BgmSong song = sBgm;
      if (song == null) {
        return;
      }
      for (int p = 0; p < song.pool.size(); p++) {
        if (isPoolLiveLocked(song, p, null)) {
          targets.add(song.pool.get(p).track);
        }
      }
    }
    for (AudioTrack track : targets) {
      try {
        if (play) {
          if (track.getPlayState() == AudioTrack.PLAYSTATE_PAUSED) {
            track.play();
          }
        } else {
          track.pause();
        }
      } catch (IllegalStateException e) {
        Log.w(TAG, "bgm: pause/resume failed", e);
      }
    }
  }

  /** the inactive wallpaper's clock freeze (the engine's idle law) */
  private static void pauseBgmClock() {
    synchronized (sBgmLock) {
      if (sBgm != null && sBgm.pausedAt == 0L) {
        sBgm.pausedAt = SystemClock.uptimeMillis();
      }
    }
  }

  /** the resume: the whole not-yet-fired timeline shifts right by the
   *  pause span (the events keep their relative moments — the engine's
   *  frozen-clock semantics, drift-free) + an immediate walk */
  private static void resumeBgmClock() {
    long now = SystemClock.uptimeMillis();
    synchronized (sBgmLock) {
      BgmSong song = sBgm;
      if (song == null || song.pausedAt == 0L) {
        return;
      }
      song.wallBase += now - song.pausedAt;
      song.pausedAt = 0L;
      song.lastTick = now;              /* the session cap resumes here */
    }
    postBgmPass();
  }

  /** the BGM teardown — the room switch / the service stop (the same
   *  generation/teardown the bed uses: the observer dies on the boot-gen
   *  bump, the armed song on the identity check; the pending runnables
   *  become no-ops, the pass chain is retracted) */
  private static void stopBgm() {
    synchronized (sBgmLock) {
      stopBgmLocked();
    }
    Handler handler = sBgmHandler;
    if (handler != null) {
      handler.removeCallbacks(sBgmPass);
    }
  }

  private static void stopBgmLocked() { /* under sBgmLock */
    BgmSong song = sBgm;
    if (song == null) {
      return;
    }
    sBgm = null;
    song.live.clear();
    song.events.clear();
    /* W117 (the W2-D engine law, sd_call.c:739-754): the BGM stop is a
     * FADE — the engine decrements the ABSOLUTE master volumeBgmToSet by
     * Q7(1/32) = 4 per task update and only hard-stops at <= 0
     * (Sd_BgmStopStep). volumeBgmToSet's full scale is 40 (sd_call.c:375/
     * :804) and the task runs once per MainLoop iteration, 30 Hz in
     * gameplay (game_main.c:214 + g_IntervalVBlanks=2), so the ramp is
     * 4/40 * 30 = 3.0/s in the 0..1 master domain and the 10 updates take
     * 0.333 s (the old 1.875/s was 4/128 * 60 — wrong full scale and
     * wrong cadence). The schedule dies NOW (the events/live clears
     * above); the POOL keeps sounding under the ramping master and
     * releases at 0. */
    sBgmFading = song;
    /* the ramp arms from the ENGINE's current layer-0 master (sh1_bgm.c:653
     * `g_bgmStopVol = bgm_master_factor()` — the volumeBgm domain, 1.0
     * for the legacy no-law form), NOT the host volume: the host bus
     * (sMasterVol) stays a per-voice MULTIPLIER through the whole ramp
     * (the C mixer applies g_masterVol after the sum, sh1_audio.c:2769),
     * and the ramped master REPLACES the layer master while stopping
     * (sh1_bgm.c:689) — the slot factor still rides (bgm_layer_factor) */
    /* W149: the fade decrements the CURRENT master, duck included
     * (sd_call.c:1750) */
    sBgmFadeMaster0 = Math.max(bgmMasterLayerLocked(song) * bgmDuckMaster(), 0.0);
    sBgmFadeStartMs = SystemClock.elapsedRealtime();
    if (sBgmFadeMaster0 <= 0.0 || sBgmHandler == null) {
      finishBgmFadeLocked();   /* a silent master (or no looper yet): the hard form */
      return;
    }
    sBgmHandler.removeCallbacks(sBgmFadePass);
    sBgmHandler.postDelayed(sBgmFadePass, BGM_STOP_FADE_MS);
  }

  /** the W2-D fade's per-step master: max(0, master0 - 3.0*t) — the
   *  engine's absolute-volume ramp (volumeBgmToSet -= Q7(1/32) = 4 per
   *  task update; 4/40 * 30 Hz = 3.0/s), sampled on the fade pass's own
   *  clock. The per-voice gain
   *  is the C mixer's law while stopping (sh1_bgm.c:689-693): lastGain x
   *  the ramped master (INSTEAD of the layer master) x the channel's slot
   *  factor (bgm_layer_factor) — the host bus (sMasterVol) multiplies on
   *  top, read live like the C's post-sum g_masterVol pass */
  private static void bgmFadePassStep() {
    synchronized (sBgmLock) {
      BgmSong song = sBgmFading;
      if (song == null) {
        return;
      }
      double t = (SystemClock.elapsedRealtime() - sBgmFadeStartMs) / 1000.0;
      double master = sBgmFadeMaster0 - BGM_STOP_RATE_PER_S * t;
      if (master <= 0.0) {
        finishBgmFadeLocked();
        return;
      }
      for (int p = 0; p < song.pool.size(); p++) {
        BgmTrack tone = song.pool.get(p);
        try {
          tone.track.setVolume((float) (tone.lastGain * sMasterVol * master
              * bgmSlotLayerLocked(song, tone.lastChannel)));
        } catch (IllegalStateException ignored) {
          /* already stopped — the release below will take it */
        }
      }
      if (sBgmHandler != null) {
        sBgmHandler.postDelayed(sBgmFadePass, BGM_STOP_FADE_MS);
      } else {
        finishBgmFadeLocked();
      }
    }
  }

  /** the fade's hard end (master <= 0) — the engine's Sd_BgmStopStep
   *  (vol 0 + SdSeqStop): pause + release the pool. Also the flush a
   *  NEW arm runs (the C twin's song-change law: the new start silences
   *  the old voices immediately — the same end state on this clock
   *  domain, sh1_bgm.c's W2-D comment) */
  private static void finishBgmFadeLocked() { /* under sBgmLock */
    BgmSong song = sBgmFading;
    sBgmFading = null;
    if (song == null) {
      return;
    }
    for (BgmTrack tone : song.pool) {
      try {
        tone.track.pause();
      } catch (IllegalStateException ignored) {
      }
      tone.track.release();
    }
    song.pool.clear();
  }

  /* ---- W111: the CHARA XA VOICELINE scheduler (the engine-observed
   * fire law — the class header's W111 paragraph). The arm reads the
   * cutscene's BOUND rows once; the pass polls the ENGINE's own fired
   * flags and plays each line's one-shot track at the observed flip;
   * the tracks ride the BED pool (sTracks) for the whole lifecycle.   */

  /** the observation pass cadence — every poll is one native getter
   *  round-trip per UNFIRED line; a fire lands within one cadence of
   *  the engine's exact moment (the flag flip itself is the engine's) */
  private static final long XA_PASS_MS = 100L;

  /** the engine's own row cap (SH1_AUDIO_MAX_XA, sh1_audio.c:1316 — the
   *  W124 carry's 640; the W111 mirror of the then-16 was never re-carried)
   *  — the hostile-GLB guard: a bigger count never arms a pass (the engine
   *  itself stops filling g_csXa at this cap, sh1_audio.c:2280) */
  private static final int XA_MAX_ROWS = 640;

  private static final Object sXaLock = new Object();

  /** the armed cutscene's line set (null = nothing armed: the plain
   *  room boot, or all lines already fired) */
  private static XaArm sXa;

  /** one bound XA row's playable form: the pool voice's AudioTrack
   *  (built once at the arm — a MODE_STATIC one-shot at the voice's
   *  own 44100 wav44 rate, the 84/128 serial gain as its volume) plus
   *  the row's own identity for the poll's re-read */
  private static final class XaLine {
    final int index;      /* the row's nativeAudioCutsceneXaRow index */
    final int sfxId;
    final double at;       /* the DMS timeline second (diagnostics) */
    final AudioTrack track;
    final int frames;      /* one-shot length, for the W149 stream-end */
    boolean played;        /* the observed flip consumed */

    XaLine(int index, int sfxId, double at, AudioTrack track, int frames) {
      this.index = index;
      this.sfxId = sfxId;
      this.at = at;
      this.track = track;
      this.frames = frames;
    }
  }

  /** the armed pass state — the boot-generation identity the stale
   *  passes and fires die on (the BgmSong identity pattern) */
  private static final class XaArm {
    final int gen;
    final List<XaLine> lines;

    XaArm(int gen, List<XaLine> lines) {
      this.gen = gen;
      this.lines = lines;
    }
  }

  /** the observation pass — one self-reposting chain step (the
   *  sBgmPass pattern: a static Runnable so removeCallbacks retracts
   *  the whole chain) */
  private static final Runnable sXaPass = new Runnable() {
    @Override
    public void run() {
      xaPass();
    }
  };

  /**
   * W111: the XA voiceline arm. The engine's whole boot block (the
   * cutscene arm, the DMS parse, the chara GLB loads + the XA payload
   * registration, the resolve that binds the rows to pool voices)
   * completes before the FIRST presented frame, so this waits for that
   * frame (or the engine dying / the timeout) — the rows' final state
   * is what it then reads. Each BOUND row's pool voice becomes one
   * MODE_STATIC one-shot AudioTrack through the bed's own buildVoice
   * (the voice's own rate — 44100, the wav44 output-stage form — and
   * its own 84/128 serial gain); the tracks join the BED pool
   * (sTracks) so the bed's whole lifecycle covers them, and the pass
   * polls the rows' fired flags — the ENGINE's own fire moments —
   * until every line has fired. A plain room boot (no cutscene
   * program) is the count==0 no-op; the data-only rows (no staged
   * chara payload) log the ripper's data-only note and schedule
   * nothing.
   */
  private static void scheduleXa(final int gen) {
    List<AudioTrack> built = new ArrayList<>();   /* released on every
                                                     non-arm exit (the
                                                     v50 E-F1 leak law) */
    try {
      /* the boot-final wait: the first presented frame is the boot's
       * end — the rows are armed AND resolved by then; the engine
       * dying (a corrupt GLB) and the 12 s guard bound the wait */
      long deadline = System.currentTimeMillis() + TIMEOUT_MS;
      boolean landed = false;
      while (System.currentTimeMillis() < deadline) {
        if (gen != sBootGen.get() || !Sh1Native.isRunning()) {
          return;   /* superseded by a newer boot / the engine died */
        }
        if (Sh1Native.grabFrame() != null) {
          landed = true;
          break;
        }
        Thread.sleep(POLL_MS);
      }
      if (gen != sBootGen.get()) {
        return;
      }
      if (!landed) {
        Log.w(TAG, "xa: nothing presented in " + TIMEOUT_MS
            + " ms — no voiceline attempt");
        return;
      }
      int rows = Sh1Native.nativeAudioCutsceneXaCount();
      if (rows <= 0) {
        return;             /* no cutscene program armed — the no-op */
      }
      if (rows > XA_MAX_ROWS) {
        Log.w(TAG, "xa: " + rows + " rows exceeds the engine's own "
            + XA_MAX_ROWS + " cap — not armed");
        return;
      }
      List<XaLine> lines = new ArrayList<>();
      List<Float> builtGains = new ArrayList<>();
      int dataOnly = 0;
      for (int i = 0; i < rows; i++) {
        double[] r = Sh1Native.nativeAudioCutsceneXaRow(i);
        if (r == null || r.length < 4) {
          Log.w(TAG, "xa: row " + i + " unreadable — not armed");
          return;                 /* the rows changed mid-read (a new
                                     arm raced) — the gen guard owns it */
        }
        int sfxId = (int) r[1];
        int voiceIdx = (int) r[2];
        if (voiceIdx < 0) {
          dataOnly++;    /* the ripper's data-only row contract */
          continue;
        }
        AudioTrack track = buildVoice(voiceIdx, builtGains);
        if (track != null) {
          int frames = 0;
          try {
            frames = new JSONObject(Sh1Native.nativeAudioVoiceGet(voiceIdx))
                .optInt("frames", 0);
          } catch (Throwable ignored) {
          }
          built.add(track);
          lines.add(new XaLine(i, sfxId, r[0], track, frames));
        }
      }
      if (dataOnly > 0) {
        Log.i(TAG, "xa: " + dataOnly + " data-only row(s) (no staged "
            + "chara payload — the ripper's contract; nothing fired)");
      }
      if (lines.isEmpty()) {
        return;                 /* nothing playable — silent */
      }
      if (gen != sBootGen.get()) {
        return;                 /* superseded — the finally releases */
      }
      /* the tracks join the BED pool: stop()'s releaseLocked frees
       * them, applyPlayState pauses/resumes a mid-line one-shot, the
       * W107 master-volume re-apply rescales a held line. They are
       * NOT started here — only the observed engine fire plays one. */
      synchronized (sLock) {
        sTracks.addAll(built);
        sTrackGains.addAll(builtGains);
      }
      synchronized (sXaLock) {
        sXa = new XaArm(gen, lines);
      }
      ensureBgmThread();        /* the scheduler looper owns the pass */
      postXaPass();
      StringBuilder sb = new StringBuilder();
      for (XaLine line : lines) {
        sb.append(" [").append(line.sfxId).append(" @ ")
            .append(Math.round(line.at * 10.0) / 10.0).append("s]");
      }
      Log.i(TAG, "xa: armed " + lines.size()
          + " voiceline track(s), engine-fired" + sb);
      built.clear();             /* armed — sTracks owns them now */
    } catch (InterruptedException e) {
      Thread.currentThread().interrupt();
    } catch (Exception e) {
      Log.e(TAG, "xa: boot failed", e);
    } finally {
      /* the never-armed tracks (the unreadable row, the superseded
       * boot, the build failure) release here — the v50 E-F1 law */
      for (AudioTrack track : built) {
        try {
          track.pause();
        } catch (IllegalStateException ignored) {
        }
        track.release();
      }
    }
  }

  /** (re)start the observation pass chain (the postBgmPass form) */
  private static void postXaPass() {
    Handler handler = sBgmHandler;
    if (handler == null) {
      return;
    }
    handler.removeCallbacks(sXaPass);
    handler.post(sXaPass);
  }

  /**
   * The observation pass: re-read every UNFIRED line's row (the
   * engine's own fired flag — the flag sh1_audio_cutscene_tick flips
   * at the exact cutscene moment); a flip plays the line's one-shot
   * track (the shouldPlay gate — the muted fire is the engine's own
   * silent-advance class: the mix is gated, the timeline advances).
   * The chain self-reposts while any line is unfired and ends when
   * all have fired (the tracks themselves ride sTracks until the
   * next stop). A row that reads unreadable mid-pass (a new cutscene
   * re-arm) retires the arm — the boot-gen identity owns the rest.
   */
  private static void xaPass() {
    XaArm arm;
    synchronized (sXaLock) {
      arm = sXa;
    }
    if (arm == null) {
      return;
    }
    if (arm.gen != sBootGen.get()) {
      synchronized (sXaLock) {
        sXa = null;           /* a newer boot owns the surface */
      }
      return;
    }
    boolean keep = false;
    for (XaLine line : arm.lines) {
      if (line.played) {
        continue;
      }
      double[] r;
      try {
        r = Sh1Native.nativeAudioCutsceneXaRow(line.index);
      } catch (Throwable t) {
        Log.w(TAG, "xa: row read failed — retiring the arm", t);
        synchronized (sXaLock) {
          sXa = null;
        }
        return;
      }
      if (r == null || r.length < 4) {
        /* the rows were rewritten (a new cutscene arm) — retire; the
         * next boot's scheduleXa arms the new set */
        synchronized (sXaLock) {
          sXa = null;
        }
        return;
      }
      if (r[3] == 0.0) {
        keep = true;           /* not fired yet — the pass continues */
        continue;
      }
      line.played = true;
      boolean play = shouldPlay();
      try {
        if (play) {
          /* W149: Sd_XaAudioPlay's XaLoadState_Initialize ducks the BGM
           * master to 24/40 for the life of the line (sd_call.c:861-866) */
          synchronized (sBgmLock) {
            bgmDuckSetLocked(BGM_VOL_XA);
          }
          line.track.play();
        }
        Log.i(TAG, "xa: sfxId " + line.sfxId + " fires at t=" + line.at
            + "s" + (play ? "" : " (muted — the engine's silent advance)"));
      } catch (IllegalStateException e) {
        Log.w(TAG, "xa: fire failed", e);
      }
    }
    /* W149: Sd_TaskPoolExecute's tail auto-stops the stream once
     * xaAudioPlayCurrentTime > audioLength + 32 (sd_call.c:1785-1797 ->
     * Sd_XaAudioStop's Cleanup, :1128-1133 restoring volumeBgm = 40).
     * A one-shot AudioTrack reports its own played position; the pass
     * stays alive until the last fired line finishes. */
    for (XaLine line : arm.lines) {
      if (!line.played) continue;
      try {
        int state = line.track.getPlayState();
        /* W149/W182: a PAUSED fired line keeps the chain — the frozen-
         * timeline law (an invisible wallpaper's engine idles, no ticks;
         * the XA stop task's Cleanup — the volumeBgm restore — is ONE
         * STATE PER GAME TICK, sh1_audio.c:5329-5332/:5398-5402,
         * sd_call.c:1125-1137 — so the duck stays armed through the
         * whole freeze; the Java pause is that same freeze, and the
         * line's remainder resumes with the duck still down). The old
         * PLAYING-only check retired the arm under a merely paused
         * line: the resumed tail played with no duck at all. */
        if ((state == AudioTrack.PLAYSTATE_PLAYING
                && (line.frames <= 0
                    || line.track.getPlaybackHeadPosition() < line.frames))
            || state == AudioTrack.PLAYSTATE_PAUSED) {
          keep = true;
        }
      } catch (IllegalStateException ignored) {
      }
    }
    if (!keep) {
      synchronized (sBgmLock) {
        bgmDuckSetLocked(BGM_VOL_FULL);
      }
      synchronized (sXaLock) {
        if (sXa == arm) {
          sXa = null;          /* every line fired — the chain ends */
        }
      }
      return;
    }
    Handler handler = sBgmHandler;
    if (handler != null) {
      handler.postDelayed(sXaPass, XA_PASS_MS);
    }
  }

  /** the XA teardown — stop()'s own: the arm dies (the pass's gen
   *  check retracts the chain; the removeCallbacks ends it now), the
   *  tracks themselves release through the BED pool's releaseLocked */
  private static void stopXa() {
    synchronized (sXaLock) {
      sXa = null;
    }
    /* W149: SD_Call(19) -> Sd_XaAudioStop's Cleanup restores volumeBgm
     * to 40/40 when no SD fade is in flight (sd_call.c:1128-1133) */
    Handler handler = sBgmHandler;
    synchronized (sBgmLock) {
      if (handler == null) {
        sBgmDuckTarget = BGM_VOL_FULL;
        sBgmDuckSet = BGM_VOL_FULL;
        sBgmDuckPassPosted = false;
      } else {
        bgmDuckSetLocked(BGM_VOL_FULL);
      }
    }
    if (handler != null) {
      handler.removeCallbacks(sXaPass);
    }
  }
}
