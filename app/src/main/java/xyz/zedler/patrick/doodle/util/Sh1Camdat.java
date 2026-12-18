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

package xyz.zedler.patrick.doodle.util;

import android.content.Context;
import android.util.Log;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.InputStream;
import java.util.ArrayList;
import java.util.List;
import org.json.JSONArray;
import org.json.JSONObject;

/**
 * Java-side view of the active camdat.json (the CamTrack Editor format the
 * engine itself parses verbatim in cpp/fog_poc.c camdat_load). The UI uses
 * this to list the scenes defined by the ACTIVE config (models[] with
 * their camera tracks), to validate that every model's GLB is actually
 * present in the app's asset directory, and to remember which
 * model/track the wallpaper should boot with.
 *
 * v9.2 Feature 30: a WALLPAPER is ONE TRACK of ONE model. Every track
 * parsed from the camdat — even when several tracks originate from the
 * exact same file/model — is an individual, distinct wallpaper. The
 * flattened {@link #wallpapers()} list enumerates them all in camdat
 * order (model order, then track order inside each model), exactly the
 * order the engine itself indexes tracks with its own --track N flag.
 *
 * The authoritative parsing of every field stays in the ENGINE — this
 * class reads only what the settings UI needs: models[].file,
 * models[].tracks[] (id, name, enabled) and models[].env (for the scene
 * subtitle). Anything absent degrades to the documented defaults, exactly
 * like the engine's own jstr()/jbool() lookups.
 */
public final class Sh1Camdat {

  private static final String TAG = Sh1Camdat.class.getSimpleName();

  /** one camera track of a model (subset the UI displays) */
  public static class Track {
    public final String id;
    public final String name;
    public final boolean enabled;
    /**
     * v9.5 (Camtrack v12): the track's OWN weather — models[].tracks[].
     * weatherTarget, the sharedFunc_800D0B18 argument 0..8. -1 = absent:
     * the track inherits the model env's weatherTarget (the editor's own
     * layering: track > model; the engine's camdat fold resolves the
     * same way before the boot cross-fade).
     */
    public final int weatherTarget;
    /**
     * v9.6 (Camtrack v13): the track's DAY env override — models[].
     * tracks[].envDay, a MAP_EFFECTS_INFOS index 0..20. -1 = absent:
     * the wallpaper's Auto Mode inherits the model's env.dayEnv for
     * this track. Mirrors the app-side per-track override layering
     * (app override > camdat track > camdat model > app custom >
     * authentic default).
     */
    public final int envDay;
    /** v9.6 (Camtrack v13): the track's NIGHT env override (envNight) */
    public final int envNight;

    Track(String id, String name, boolean enabled, int weatherTarget,
        int envDay, int envNight) {
      this.id = id == null ? "" : id;
      this.name = name == null || name.isEmpty() ? "Track" : name;
      this.enabled = enabled;
      this.weatherTarget = weatherTarget;
      this.envDay = envDay;
      this.envNight = envNight;
    }
  }

  /** one scene = one models[] entry of camdat.json */
  public static class Model {
    public String file;
    public boolean fogOn;
    public boolean nightOn;
    public int envPair0;
    public int envPair1;
    public int weatherTarget;
    /** v9.6 (Camtrack v13): the model's Auto-Mode DAY preset (models[].
     * env.dayEnv, 0..20); -1 = absent (falls back to the app layers) */
    public int envDay;
    /** v9.6 (Camtrack v13): the model's Auto-Mode NIGHT preset (-1 = absent) */
    public int envNight;
    public final List<Track> tracks = new ArrayList<>();
    /** true when <filesDir>/sh1/<file> exists (BYOA check) */
    public boolean glbPresent;

    Model(String file) {
      this.file = file;
      this.envPair0 = -1;
      this.envPair1 = -1;
      this.weatherTarget = -1;
      this.envDay = -1;
      this.envNight = -1;
      this.fogOn = false;
      this.nightOn = false;
    }

    /** first enabled track index (the engine's own playTarget rule) */
    public int firstEnabledTrack() {
      for (int i = 0; i < tracks.size(); i++) {
        if (tracks.get(i).enabled) {
          return i;
        }
      }
      return tracks.isEmpty() ? -1 : 0;
    }

    /** the track with the given index, null when out of range */
    public Track track(int index) {
      if (index < 0 || index >= tracks.size()) {
        return null;
      }
      return tracks.get(index);
    }
  }

  /**
   * v9.2 Feature 30: ONE WALLPAPER = one track of one model. Multiple
   * tracks originating from the exact same file/model are as many
   * DISTINCT wallpapers. Carries everything the selector UI and the
   * override system need: the model indices for the persisted selection
   * ({@link Constants.PREF#SH1_SCENE}/{@link Constants.PREF#SH1_TRACK}
   * -> the engine's own --track N) and the stable editor track id used
   * as the per-wallpaper override key.
   */
  public static class Wallpaper {
    public final int modelIndex;
    public final int trackIndex;
    public final String trackId;
    public final String name;
    public final boolean enabled;
    public final Model model;
    /** v9.5 (Camtrack v12): the track object itself (the weather source) */
    public final Track track;

    Wallpaper(int modelIndex, int trackIndex, Track track, Model model) {
      this.modelIndex = modelIndex;
      this.trackIndex = trackIndex;
      this.trackId = track.id;
      this.name = track.name;
      this.enabled = track.enabled;
      this.model = model;
      this.track = track;
    }

    /**
     * v9.5 (Camtrack v12): this wallpaper's camdat weather — the track's
     * OWN weatherTarget when present, else the model env's; -1 when both
     * are absent (the engine's map0 default applies). Mirrors the
     * engine's per-track camdat fold exactly (track > model).
     */
    public int camdatWeather() {
      return track.weatherTarget >= 0 ? track.weatherTarget : model.weatherTarget;
    }

    /**
     * v9.6 (Camtrack v13): this wallpaper's camdat DAY env preset — the
     * track's OWN envDay override when present, else the model's
     * env.dayEnv; -1 when neither is authored (the app layers resolve).
     * Mirrors the engine-facing resolution the service performs
     * (track > model).
     */
    public int camdatDayEnv() {
      return track.envDay >= 0 ? track.envDay : model.envDay;
    }

    /** v9.6 (Camtrack v13): the NIGHT env preset (track > model, -1 absent) */
    public int camdatNightEnv() {
      return track.envNight >= 0 ? track.envNight : model.envNight;
    }

    /** true when this wallpaper's model GLB is present (playable) */
    public boolean playable() {
      return model != null && model.glbPresent;
    }

    /** selector label: the track name (the individual wallpaper) */
    public String label() {
      return name;
    }
  }

  private final List<Model> models = new ArrayList<>();
  private final List<Wallpaper> wallpaperList = new ArrayList<>();
  private boolean valid;

  /** parse the ACTIVE camdat.json: the device-protected data dir first
   * (v10.6 direct boot — readable before first unlock), bundled asset as
   * the fallback */
  public static Sh1Camdat load(Context context) {
    Sh1Camdat cd = new Sh1Camdat();
    JSONObject root = null;
    try {
      File file = new File(Sh1Storage.sh1Dir(context), "camdat.json");
      if (file.exists()) {
        try (InputStream in = new FileInputStream(file)) {
          root = readJson(in);
        }
      } else {
        try (InputStream in = context.getAssets().open("sh1/camdat.json")) {
          root = readJson(in);
        }
      }
    } catch (Exception e) {
      Log.e(TAG, "load: camdat parse failed", e);
    }
    if (root != null) {
      cd.parse(root);
    }
    cd.checkAssets(context);
    return cd;
  }

  private static JSONObject readJson(InputStream in) throws Exception {
    ByteArrayOutputStream bos = new ByteArrayOutputStream();
    byte[] buf = new byte[64 * 1024];
    int n;
    while ((n = in.read(buf)) > 0) {
      bos.write(buf, 0, n);
    }
    return new JSONObject(bos.toString("UTF-8"));
  }

  private void parse(JSONObject root) {
    try {
      JSONArray arr = root.optJSONArray("models");
      if (arr == null) {
        return;
      }
      for (int i = 0; i < arr.length(); i++) {
        JSONObject m = arr.optJSONObject(i);
        if (m == null) {
          continue;
        }
        String file = sanitizeFileName(m.optString("file", ""));
        if (file == null) {
          continue;   // path traversal attempt or empty — skipped
        }
        Model model = new Model(file);
        model.fogOn = strictBool(m, "fogon", false);
        model.nightOn = strictBool(m, "nighton", false);
        JSONObject env = m.optJSONObject("env");
        if (env != null) {
          JSONArray pair = env.optJSONArray("pair");
          /* W63 (s6 MINOR-3, the v43 E-04-1/WAJ-16(1) class): EXACTLY 2
           * elements, both JSON numbers — the engine's pair gate (fog_poc.c:
           * pair->count == 2 + JV_NUM on both elements) and the editor's
           * (camtrack.html sanitizeEnv: Array.isArray && length === 2 &&
           * typeof === 'number') DROP a 3+-element or wrong-typed pair;
           * org.json's optInt coerced "6" -> 6 and the old >= 2 kept the
           * first two of a 3-element pair — the UI then showed env rows
           * the engine never boots. */
          if (pair != null && pair.length() == 2
              && pair.opt(0) instanceof Number && pair.opt(1) instanceof Number) {
            model.envPair0 = clamp(jsToInt32((Number) pair.opt(0)), 0, 20);
            model.envPair1 = clamp(jsToInt32((Number) pair.opt(1)), 0, 20);
          }
          /* W63 (s6 MINOR-3): strict-number reads — org.json's optInt
           * coerces a string "5" to 5 where the engine's JV_NUM gate and
           * the editor's typeof === 'number' treat it as ABSENT; a
           * hand-edited camdat then made this listing disagree with the
           * engine by one notch. Accepted values clamp exactly like the
           * strict Java twin CamtrackDoc (weatherTarget -1..8,
           * dayEnv/nightEnv 0..20 for present values, -1 = the absent
           * sentinel). */
          model.weatherTarget = strictClamp(env, "weatherTarget", -1, -1, 8);
          // v9.6 (Camtrack v13): the Auto-Mode day/night presets
          model.envDay = strictClamp(env, "dayEnv", -1, 0, 20);
          model.envNight = strictClamp(env, "nightEnv", -1, 0, 20);
        }
        JSONArray tracks = m.optJSONArray("tracks");
        if (tracks != null) {
          for (int t = 0; t < tracks.length(); t++) {
            JSONObject tr = tracks.optJSONObject(t);
            if (tr == null) {
              continue;
            }
            // v46 (W5-2): the engine DROPS tracks it cannot parse and
            // COMPACTS its indices (cpp/sh1_camdat.c:722-726 — a failed
            // camdat_load_track `continue's). The app's --track N
            // numbering must enumerate only the tracks the engine keeps
            // or the wallpaper circles / persisted SH1_TRACK select one
            // index off the engine's list. The drop rules are
            // camdat_load_track's own: unknown "type" string (:232-234)
            // and a curve/polyline with < 2 points entries (:388).
            String type = tr.optString("type", "");
            boolean typeKnown =
                type.equals("line") || type.equals("circle")
                    || type.equals("curve") || type.equals("fixed")
                    || type.equals("polyline") || type.equals("spiral")
                    || type.equals("zigzag") || type.equals("figure8");
            if (!typeKnown) {
              continue;
            }
            if (type.equals("curve") || type.equals("polyline")) {
              JSONArray pts = tr.optJSONArray("points");
              if (pts == null || pts.length() < 2) {
                continue;   // both need at least 2 anchors (the engine's :388)
              }
            }
            model.tracks.add(new Track(
                // W120 (the C's jstr law, sh1_json.c:325-328): a
                // non-String id/name reads as the DEFAULT — org.json's
                // optString COERCES ("id": 5 -> "5"), re-keying the
                // per-wallpaper override away from the editor's strict
                // twin (CamtrackDoc re-keys a non-string id).
                strictString(tr, "id", ""),
                strictString(tr, "name", "Track"),
                strictBool(tr, "enabled", true),
                // v9.5 (Camtrack v12): the per-track weather data — strict
                // number clamped to the engine's 0..8 D0B18 range, -1 absent.
                // W120: the TRACK-level reads gate isfinite like the C
                // (sh1_camdat.c:317-319 — a non-finite number leaves the
                // field at the -1 inherit default; the editor twin's
                // isFinite, camtrack.html:7886-7887). jsToInt32 alone
                // maps Infinity to 0 = weather preset 0, a WRONG
                // transition-to-none instead of the model-env inherit.
                strictClampFinite(tr, "weatherTarget", -1, -1, 8),
                // v9.6 (Camtrack v13): the per-track day/night env
                // overrides — strict numbers clamped to 0..20, -1 absent
                // (the same W120 isfinite gate: the editor twin
                // camtrack.html:7901-7904; a non-finite inherits, not 0)
                strictClampFinite(tr, "envDay", -1, 0, 20),
                strictClampFinite(tr, "envNight", -1, 0, 20)
            ));
          }
        }
        if (!model.tracks.isEmpty()) {
          models.add(model);   // the engine needs >= 1 usable track
        }
      }
      // v9.2 Feature 30: flatten EVERY track into an individual wallpaper
      // (camdat order: model order, then track order inside each model —
      // the engine's own --track N indexing for the same file)
      for (int m = 0; m < models.size(); m++) {
        Model model = models.get(m);
        for (int t = 0; t < model.tracks.size(); t++) {
          wallpaperList.add(new Wallpaper(m, t, model.tracks.get(t), model));
        }
      }
      valid = !models.isEmpty();
    } catch (Exception e) {
      Log.e(TAG, "parse: failed", e);
      valid = false;
    }
  }

  private static int clamp(int v, int lo, int hi) {
    return v < lo ? lo : (v > hi ? hi : v);
  }

  /**
   * v46 (W5-1): ECMA-262 ToInt32 — the engine's js_toint32 (cpp/sh1_json.c
   * :288-297, applied to these very fields via jint32) WRAPS finite
   * out-of-int32 values mod 2^32 and maps non-finite to 0; Java's (int)
   * double narrowing SATURATES (JLS 5.1.3), so a huge-but-finite camdat
   * number must be wrapped BEFORE clamping or this listing shows the
   * clamp bound where the engine boots the wrapped value.
   */
  private static int jsToInt32(Number v) {
    double d = v.doubleValue();
    // Double.isFinite is API 24+ — inline the minSdk-23-safe check
    if (Double.isNaN(d) || Double.isInfinite(d)) {
      return 0;
    }
    double t = d >= 0 ? Math.floor(d) : Math.ceil(d);   /* trunc */
    if (t >= -2147483648.0 && t <= 2147483647.0) {
      return (int) t;
    }
    t = t % 4294967296.0;   /* Java % on doubles == C fmod */
    if (t < 0) {
      t += 4294967296.0;
    }
    if (t >= 2147483648.0) {
      t -= 4294967296.0;
    }
    return (int) t;
  }

  /**
   * W63 (s6 MINOR-3): strict-typed readers mirroring the engine's gates —
   * the C (fog_poc.c camdat_load) requires JV_NUM/JV_BOOL per field and the
   * editor (camtrack.html sanitizeEnv/sanitizeTrack) the typeof equivalent;
   * org.json's optInt/optBoolean COERCE wrong-typed values ("5" -> 5,
   * "true" -> true), which made this UI listing/selection disagree with
   * the engine on hand-edited camdats. A wrong-typed value takes the
   * default here exactly like the engine treats it as absent.
   */
  private static boolean strictBool(JSONObject o, String key, boolean def) {
    Object v = o.opt(key);
    return v instanceof Boolean ? (Boolean) v : def;
  }

  private static int strictClamp(JSONObject o, String key, int def, int lo, int hi) {
    Object v = o.opt(key);
    return v instanceof Number ? clamp(jsToInt32((Number) v), lo, hi) : def;
  }

  /**
   * W120 (the isfinite-as-absent law): the TRACK-level reads gate
   * non-finite numbers to the absent default, exactly like the C's
   * `isfinite` read (sh1_camdat.c:317-319) and the editor twin's
   * `isFinite` (camtrack.html:7886-7887/:7901-7904). jsToInt32 alone
   * maps Infinity/NaN to 0 — a hostile `"weatherTarget": 1e999` would
   * resolve preset 0 (transition-to-none) instead of inheriting the
   * model env. The ENV-level reads (sh1_camdat.c:629-653) carry NO
   * isfinite gate in the C — there non-finite->0 parity HOLDS, which
   * is why this variant exists for the track level only.
   */
  private static int strictClampFinite(JSONObject o, String key, int def,
      int lo, int hi) {
    Object v = o.opt(key);
    if (v instanceof Number) {
      double d = ((Number) v).doubleValue();
      // Double.isFinite is API 24+ — inline the minSdk-23-safe check
      if (!Double.isNaN(d) && !Double.isInfinite(d)) {
        return clamp(jsToInt32((Number) v), lo, hi);
      }
    }
    return def;
  }

  /**
   * W120 (the C's jstr law, sh1_json.c:325-328): a String-typed read —
   * non-String values take the default (org.json's optString would
   * COERCE: "id": 5 -> "5"), matching the editor twin's strict id
   * (CamtrackDoc re-keys a non-string id).
   */
  private static String strictString(JSONObject o, String key, String def) {
    Object v = o.opt(key);
    return v instanceof String ? (String) v : def;
  }

  /** BYOA check: which models have their GLB in the device-protected sh1 dir */
  private void checkAssets(Context context) {
    File dir = Sh1Storage.sh1Dir(context);
    for (Model m : models) {
      m.glbPresent = new File(dir, m.file).exists();
    }
  }

  public boolean isValid() {
    return valid;
  }

  public int modelCount() {
    return models.size();
  }

  public Model getModel(int index) {
    if (index < 0 || index >= models.size()) {
      return null;
    }
    return models.get(index);
  }

  /**
   * v9.2 Feature 30: EVERY individual wallpaper (one per camdat track,
   * including multiple tracks originating from the same file/model), in
   * camdat order. The list is live-shared (do not mutate).
   */
  public List<Wallpaper> wallpapers() {
    return wallpaperList;
  }

  /** the number of individual wallpapers (v9.2 Feature 30) */
  public int wallpaperCount() {
    return wallpaperList.size();
  }

  /**
   * the wallpaper for a persisted (model, track) selection; null when the
   * selection does not point at a parseable track
   */
  public Wallpaper wallpaper(int modelIndex, int trackIndex) {
    for (Wallpaper w : wallpaperList) {
      if (w.modelIndex == modelIndex && w.trackIndex == trackIndex) {
        return w;
      }
    }
    return null;
  }

  /**
   * the wallpaper carrying a given editor track id (stable across camdat
   * re-ordering); null when no such track exists
   */
  public Wallpaper wallpaperById(String trackId) {
    if (trackId == null || trackId.isEmpty()) {
      return null;
    }
    for (Wallpaper w : wallpaperList) {
      if (trackId.equals(w.trackId)) {
        return w;
      }
    }
    return null;
  }

  /**
   * Sanitize a camdat file name to a plain basename. Returns null for
   * anything that could escape the asset directory (path separators,
   * "..", empty) — the same rule the JNI start() enforces before the
   * name reaches the engine's argv.
   */
  public static String sanitizeFileName(String raw) {
    if (raw == null || raw.isEmpty()) {
      return null;
    }
    String name = raw;
    int slash = Math.max(name.lastIndexOf('/'), name.lastIndexOf('\\'));
    if (slash >= 0) {
      name = name.substring(slash + 1);
    }
    if (name.isEmpty() || name.equals(".") || name.equals("..")
        || name.contains("..")) {
      return null;
    }
    return name;
  }
}
