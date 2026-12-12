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
import android.util.Log;
import java.util.ArrayList;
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
 * </ul>
 *
 * <p>AUDIO FOCUS (the documented choice): a live wallpaper must never
 * STEAL audio focus from foreground media, so no focus is requested at
 * all. The tracks are built with USAGE_ASSISTANCE_SONIFICATION +
 * CONTENT_TYPE_SONIFICATION, which the platform ducks automatically
 * while another app holds playback focus — the Android wallpaper-app
 * norm: play quietly under media, never interrupt. Full silence on
 * visibility loss is handled by {@code setActive}, not by focus.
 */
final class Sh1AudioPlayer {

  private static final String TAG = Sh1AudioPlayer.class.getSimpleName();

  /** poll cadence / timeout while the engine thread parses the GLB */
  private static final long POLL_MS = 250L;
  private static final long TIMEOUT_MS = 12_000L;

  /** one AudioTrack per playable voice (the audible beds cap at 3) */
  private static final int MAX_TRACKS = 3;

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
          return;
        }
        // re-assert the bed with the runtime rain verdict (the engine's
        // boot block already started it with the BOOT weather class);
        // playable = the returned count
        int playable = Sh1Native.nativeAudioBedStart(rain);
        Log.i(TAG, "boot: " + status + " — playable " + playable
            + (rain ? " (rain)" : ""));
        if (playable > 0) {
          buildTracks(rain);
        }
      } catch (InterruptedException e) {
        Thread.currentThread().interrupt();
      } catch (Exception e) {
        Log.e(TAG, "boot: failed", e);
      }
    });
  }

  /**
   * Build one MODE_STATIC AudioTrack per playable voice: constructed at
   * the voice's OWN rate, PCM16 mono, the WAV payload written whole,
   * setLoopPoints(loopStart, loopEnd, -1) while looping (FRAME indices
   * — the smpl chunk's SPU loop points), the voice gain as the volume.
   */
  private static void buildTracks(boolean rain) {
    List<AudioTrack> built = new ArrayList<>();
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
            AudioTrack track = buildVoice(base + k);
            if (track != null) {
              built.add(track);
            }
          }
        }
        base += count;
      }
      if (built.size() == MAX_TRACKS) {
        Log.w(TAG, "build: the " + MAX_TRACKS + "-track cap reached");
      }
    } catch (Exception e) {
      Log.e(TAG, "build: failed", e);
      for (AudioTrack track : built) {
        track.release();
      }
      return;
    }
    synchronized (sLock) {
      releaseLocked();
      sTracks.addAll(built);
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

  /** one voice -> one AudioTrack, or null when the getters reject it */
  private static AudioTrack buildVoice(int index) {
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
      if (voice.optInt("looping", 0) != 0) {
        int loopStart = Math.max(0, voice.getInt("loopStart"));
        int loopEnd = Math.min(frames, voice.getInt("loopEnd"));
        if (loopEnd > loopStart
            && track.setLoopPoints(loopStart, loopEnd, -1)
                != AudioTrack.SUCCESS) {
          Log.w(TAG, "build: voice " + index + " loop points rejected ("
              + loopStart + ".." + loopEnd + " of " + frames + ")");
        }
      }
      float gain = (float) Math.max(0.0, Math.min(1.0, voice.optDouble("gain", 1.0)));
      if (track.setVolume(gain) != AudioTrack.SUCCESS) {
        Log.w(TAG, "build: voice " + index + " volume " + gain + " rejected");
      }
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
    synchronized (sLock) {
      releaseLocked();
    }
  }

  /**
   * the wallpaper surface activity: invisible or frozen wallpapers are
   * silent exactly like their raster is static
   */
  static void setActive(boolean active) {
    synchronized (sLock) {
      sActive = active;
    }
    applyPlayState();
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
  }

  /** the last known mute state (this class's mirror of the setting) */
  static boolean isMuted() {
    synchronized (sLock) {
      return sMuted;
    }
  }

  /** true when tracks are built (an OFF-at-boot leaves none — the
   * unmute path then re-arms through scheduleBoot) */
  static boolean hasTracks() {
    synchronized (sLock) {
      return !sTracks.isEmpty();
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
  }
}
