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

import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.atomic.AtomicLong;

/**
 * v9.7 (Camtrack native editor): the FULL read/write camdat.json document
 * model — a functional port of the CamTrack v13 HTML editor's data layer.
 *
 * <p><b>Parse</b> mirrors the v13 editor's {@code sanitizeDoc()} /
 * {@code sanitizeTrack()} (which the ENGINE's own camdat parser in
 * cpp/sh1_camdat.c mirrors field-for-field): per-field defaults, strict-number
 * presence rules, the same clamps (fov 5..140, lazyRate 1..720, speed
 * floors, radius/size floors, turns 0.05..20, lanes round-then-clamp
 * 2..64, weatherTarget -1..8 (V53: -1 = un-authored — the boot recipe
 * persists; never coerced to 0), envDay/envNight 0..20), the per-type lookMode
 * domains with per-type defaults, and the bounds-flag RECONSTRUCTION rules
 * (arcBounds/yawBounds/pitchBounds exist only as min/max pairs in JSON).
 * Invalid tracks (unknown type, or a curve/polyline with fewer than 2
 * RAW points[] entries) are DROPPED exactly like both reference implementations,
 * so the document's track indices line up with the engine's own
 * {@code --track N} indexing.</p>
 *
 * <p><b>Serialize</b> mirrors the v13 editor's {@code docToJSON()} /
 * {@code trackToJSON()} / {@code sanitizeEnv()} exactly: the same field
 * whitelists per track type (irrelevant fields are omitted), the same
 * construction key order, {@code r4()} rounding (Math.round(v*10000)/10000)
 * on every emitted number, optional fields (weatherTarget / envDay /
 * envNight / lookAt / yawDeg / pitchDeg / lazyRateDegS / normalDirection /
 * arc+axis bounds / durationSec) emitted only when their rule says so, and
 * JSON.stringify(v, null, 2) formatting via {@link CamtrackJson} — a
 * camdat saved by this model is byte-compatible with the reference
 * editor's export (round-trip unit-proven against the shipped
 * camdat_v13.json).</p>
 *
 * <p>The legacy per-model booleans (fogon / nighton / flashlighton) are
 * DERIVED from the authored env the same way the v13 World &amp; Weather
 * panel derives them ({@link #deriveLegacyFlags}): fogon = engine-enabled
 * AND the base slot's fog mode != 0; nighton = the base slot's DARKENV
 * flag; flashlighton = env.flashlightOn. The flag/fog-mode bits per preset
 * are transcribed from the engine's SH_MAP_EFFECTS_INFOS table.</p>
 */
public final class CamtrackDoc {

  /* ---- format constants (blankDoc()) -------------------------------- */

  /** the shipped v13 format version (docToJSON: version: 1) */
  public static final int FORMAT_VERSION = 1;

  /**
   * generatedBy for NEW documents; the PARSED document's string is
   * preserved verbatim so a load+save round-trips byte-identically.
   */
  public static final String GENERATED_BY =
      "CamTrack Editor 1.4.0 (v13 day/night environments)";

  /**
   * The v13 format doc string, embedded verbatim from the shipped
   * camdat_v13.json (the complete consumer contract for every track type).
   */
  static final String DOC_STRING =
      "Parametric constant-speed camera tracks. line: pos(t)=start+s(t)*(end-start). circle: theta deg, pos(t)=center"
      + "+[radiusX*cos(theta),0,radiusZ*sin(theta)], y=center[1]. fixed: pos=position, yaw/pitch advance by *SpeedDegS "
      + "with optional *MinDeg/*MaxDeg boundaries. curve: uniform Catmull-Rom spline through points[] (end tangents dup"
      + "licated by clamping); a fixed 64-samples-per-segment chord table plus a monotone cubic Hermite (Fritsch-Carlso"
      + "n) refinement maps traveled distance to the spline parameter, pos(t) is the exact spline point (C1-smooth) at "
      + "constant speedMS; lookMode path uses the analytic spline derivative. polyline: a line with multiple turns — st"
      + "raight segments through points[] at constant speedMS; arc length is the exact segment-length sum, pos(t) lerps"
      + " inside the segment reached by traveled distance, lookMode path uses the (piecewise-constant) segment directio"
      + "n. spiral: f=phase01(t,turns*360/speedDegS,loopMode), theta=startAngleDeg+dir*turns*360*f with dir=+1 for cw a"
      + "nd -1 for ccw, r=radiusStart+(radiusEnd-radiusStart)*f, y=center[1]+yStart+(yEnd-yStart)*f, pos(t)=center+[r*c"
      + "os(theta),y-center[1],r*sin(theta)] — radius and height interpolate over the sweep (a circle when radiusStart="
      + "radiusEnd and yStart=yEnd). zigzag: lawnmower sweep — lanes passes across a sizeX by sizeZ rectangle centered "
      + "at center, waypoints at x=center[0]+/-sizeX/2 alternating direction while z advances sizeZ/(lanes-1) per pass,"
      + " joined by straight segments at constant speedMS (same segment walk as polyline). figure8: theta deg advances "
      + "like circle over one full 360 deg period (angleAt with bounds startAngleDeg..startAngleDeg+/-360), pos(t)=cent"
      + "er+[semiX*sin(theta),0,semiZ*sin(2*theta)], y=center[1] (Gerono lemniscate; closes every 360 deg). loopMode: l"
      + "oop wraps, pingPong mirrors at ends, once stops at end. Orientation: lookAt point when lookMode is center|poin"
      + "t|path; lookMode \"normal\" looks along N=normalize(cross(T,up)) with T the travel tangent (reversed on the pi"
      + "ngPong return leg, same rule as path) and up=+Y, so N is horizontal and perpendicular to T (T parallel to up f"
      + "alls back to cross(T,+Z), then cross(T,+X)); normalDirection \"forward\"|\"backward\" selects +N|-N; else fixe"
      + "d yaw/pitch (YXZ Euler, +Y up, pitch positive = up). Units: meters / degrees / seconds. Coordinates are the gl"
      + "TF file own world space (identity transform). Per-model flags: fogon, nighton, flashlighton (booleans, derived"
      + " from the World & Weather panel in v1) ride with each models[] entry for the consuming program; the full world"
      + " env also rides as models[].env { pair:[A,B] (MAP_EFFECTS_INFOS indices 0..20), weatherTarget 0..8 (sharedFunc"
      + "_800D0B18 arg), bootWeather -1..6, lensFlare 0..5, flashlightOn, psxWobble, dither, particles, engine }. durat"
      + "ionSec is informational (one playback cycle). "
      + "Per-track lens flare (W89-f): models[].tracks[].lensFlare (0..5, optional, strict number — the e_LensFlare"
      + "Type domain) is the lens flare THE TRACK carries; absent = the existing inheritance (no implicit change to"
      + " any saved camdat). The engine resolves a tier ladder, highest first: the CLI --lensflare > the per-track"
      + " lensFlare > the model env lensFlare > the PR#328 fixCam inheritance (the ACTIVE track's resolved fixCam"
      + " carries its room camera's own flare) > the --vcam per-frame road read > the engine default 0 (ambient-"
      + "only). Custom flare path (unmodeled): LensFlareType_Custom (1) is in-game the CUTSCENE-driven flare — the"
      + " light direction from g_SysWork.lightRotation, the light POSITION from the lensFlareBoneCoord BONE"
      + " (func_8003F4DC effects.c:493-570, :516; Game_FlashlightAttribsSet effects.c:211-219; event scripts"
      + " NULL/redirect it, e.g. map7_s02_2.c:1841-1842; the NULL-road fallback screen/data.c:29). The bone half"
      + " rides the cutscene/CHARA loader work; the --userlight free-world light is the current stand-in. "
      + "Per-track weather (v12): models[].tracks[].weatherTarget (0..8, "
      + "optional, strict number) is the weather THE TRACK carries — the sharedFunc_800D0B18 argument, resolved track >"
      + " model env when present. Consumers apply it through the engine's own 512-tick sine cross-fade (the authentic r"
      + "untime transition); the CamTrack v12 EDITOR previews it INSTANTLY (no cross-fade) DAY/NIGHT ENVIRONMENTS (v13)"
      + ": models[].env.dayEnv and models[].env.nightEnv (optional, 0..20, MAP_EFFECTS_INFOS indices) are the scene’s A"
      + "uto-Mode presets — the environments the wallpaper applies by daylight phase (sun-time or the device schedule);"
      + " models[].tracks[].envDay / models[].tracks[].envNight (optional, 0..20) override them per track (resolved tra"
      + "ck > model; absent = inherit the model preset). The wallpaper app layers them under its own preferences (app o"
      + "verride > camdat track > camdat model > app custom mapping > the authentic defaults 1/3). The CamTrack v13 EDI"
      + "TOR previews the phase presets INSTANTLY through its session-only Day/Night lens (applied as the pair {N,N}, n"
      + "ever serialized); the ENGINE transitions day/night through its own environment paths.";

  /* ---- track type / enum constants ---------------------------------- */

  public static final String TYPE_LINE = "line";
  public static final String TYPE_CIRCLE = "circle";
  public static final String TYPE_FIXED = "fixed";
  public static final String TYPE_CURVE = "curve";
  public static final String TYPE_POLYLINE = "polyline";
  public static final String TYPE_SPIRAL = "spiral";
  public static final String TYPE_ZIGZAG = "zigzag";
  public static final String TYPE_FIGURE8 = "figure8";

  public static final String[] TYPES = {
      TYPE_LINE, TYPE_CIRCLE, TYPE_FIXED, TYPE_CURVE,
      TYPE_POLYLINE, TYPE_SPIRAL, TYPE_ZIGZAG, TYPE_FIGURE8
  };

  /** human labels for the add-track UI (the v13 editor's button titles) */
  public static final String[] TYPE_LABELS = {
      "Line — straight move",
      "Circle — circle / oval orbit",
      "Fixed — position, rotating view",
      "Curve — anchor-point spline",
      "Polyline — multi-turn corridor path",
      "Spiral — in/out sweep with height",
      "Zigzag — lawnmower full coverage",
      "Figure 8 — lemniscate loop"
  };

  public static final String LOOP_LOOP = "loop";
  public static final String LOOP_PINGPONG = "pingPong";
  public static final String LOOP_ONCE = "once";

  public static final String LOOK_PATH = "path";
  public static final String LOOK_LAZY = "lazy";
  public static final String LOOK_NORMAL = "normal";
  public static final String LOOK_POINT = "point";
  public static final String LOOK_FIXED = "fixed";
  public static final String LOOK_CENTER = "center";

  public static final String DIR_CW = "cw";
  public static final String DIR_CCW = "ccw";

  public static final String SIDE_FORWARD = "forward";
  public static final String SIDE_BACKWARD = "backward";

  /**
   * Per-preset fog-on bits (MAP_EFFECTS_INFOS field_E != 0) and DARKENV
   * flags, transcribed from the engine's SH_MAP_EFFECTS_INFOS table — the
   * legacy fogon/nighton derivation inputs.
   */
  static final boolean[] PRESET_FOG_ON = {
      false, true, true, false, false, true, true, true, true, false,
      false, false, false, true, false, false, false, true, false, true, false
  };
  static final boolean[] PRESET_DARK = {
      false, false, false, false, false, false, true, true, false, false,
      false, false, false, false, false, false, false, false, false, true, false
  };

  /* ------------------------------------------------------------------ */
  /* Track                                                               */

  /** one camera track — every field of every v13 track type */
  public static final class Track {
    public String id;
    public String name;
    public String type;
    public boolean enabled = true;
    public double fovDeg = 60;

    /** null = absent: inherit the model env default (the editor rule) */
    public Integer weatherTarget;
    /** W89-f (the §6.3 item 2 spec): the PER-TRACK LENS FLARE — the
     * e_LensFlareType domain 0..5 (view/enums.h:6-13). null = absent: the
     * engine's tier ladder stands (the model env lensFlare, then the
     * PR#328 fixCam inheritance — the ACTIVE track's resolved fixCam
     * carries its room camera's own flare); a number is the track's OWN
     * flare, resolved above the fixCam inheritance (PoC sh1_main.c
     * W89-f fold). The clamp mirrors the env-level field (0..5). */
    public Integer lensFlare;
    /** v13 per-track day env override; null = inherit the model preset */
    public Integer envDay;
    /** v13 per-track night env override; null = inherit the model preset */
    public Integer envNight;
    /** v14 (W70): the GAME fixed-camera reference — the index into the
     * booted GLB's SH1X.cameras.fixedAngles (the decomp g_MapOverlayHdr
     * .cameraPaths tables; the engine re-resolves position/lookAt/fovDeg
     * from the GLB's own table — camdat_resolve_fixcams, sh1_camdat.c).
     * null = absent (the authored fields stand). Fixed-type tracks only. */
    public Integer fixCam;

    public String loopMode;

    // path/position fields (union by type; doubles keep JSON fidelity)
    public double[] start;      // line
    public double[] end;        // line
    public double[] center;     // circle/spiral/zigzag/figure8
    public List<double[]> points;  // curve/polyline
    public double[] position;   // fixed
    public double radiusX;      // circle
    public double radiusZ;      // circle
    public double radiusStart;  // spiral
    public double radiusEnd;    // spiral
    public double turns;        // spiral
    public double yStart;       // spiral
    public double yEnd;         // spiral
    public double sizeX;        // zigzag
    public double sizeZ;        // zigzag
    public int lanes;           // zigzag
    public double semiX;        // figure8
    public double semiZ;        // figure8
    public double startAngleDeg;   // circle/spiral/figure8
    public String direction = DIR_CW;  // circle/spiral/figure8
    public double speedMS;         // line/curve/polyline/zigzag
    public double speedDegS;       // circle/spiral/figure8

    // look/orientation fields
    public String lookMode;
    public String normalDirection = SIDE_FORWARD;
    public double[] lookAt;
    public double yawDeg;
    public double pitchDeg;
    public double lazyRateDegS = 25;

    // bounds (reconstructed from min/max pairs, never serialized as flags)
    public boolean arcBounds;      // circle
    public double arcMinDeg = -90;
    public double arcMaxDeg = 90;
    public boolean yawBounds;      // fixed
    public double yawMinDeg = -45;
    public double yawMaxDeg = 45;
    public boolean pitchBounds;    // fixed
    public double pitchMinDeg = -10;
    public double pitchMaxDeg = 10;

    // fixed-type rotation speeds
    public double yawSpeedDegS;
    public double pitchSpeedDegS;

    /** v13 look-mode domain per type (sanitizeTrack's pick lists) */
    public static String[] lookModesFor(String type) {
      switch (type) {
        case TYPE_CIRCLE:
        case TYPE_SPIRAL:
        case TYPE_FIGURE8:
          return new String[]{LOOK_CENTER, LOOK_POINT, LOOK_PATH, LOOK_LAZY,
              LOOK_FIXED, LOOK_NORMAL};
        case TYPE_ZIGZAG:
          return new String[]{LOOK_PATH, LOOK_LAZY, LOOK_CENTER, LOOK_POINT,
              LOOK_FIXED, LOOK_NORMAL};
        case TYPE_FIXED:
          /* v48 WAJ-16 (4): the v45 F-1 domain — the same list as
           * line/polyline (camdat_parse_look_typed's fixed row:
           * def = LOOK_PATH, allowCenter = 0, sh1_camdat.c:190-192). The
           * editor UI still hides the look picker for fixed tracks
           * (its own !TYPE_FIXED guard in CamtrackEditorActivity). */
          return new String[]{LOOK_PATH, LOOK_LAZY, LOOK_POINT, LOOK_FIXED,
              LOOK_NORMAL};
        default:                  // line / curve / polyline
          return new String[]{LOOK_PATH, LOOK_LAZY, LOOK_POINT, LOOK_FIXED,
              LOOK_NORMAL};
      }
    }

    public static String defaultLookMode(String type) {
      switch (type) {
        case TYPE_CIRCLE:
        case TYPE_SPIRAL:
        case TYPE_FIGURE8:
          return LOOK_CENTER;
        case TYPE_ZIGZAG:
        case TYPE_LINE:
        case TYPE_CURVE:
        case TYPE_POLYLINE:
        default:
          return LOOK_PATH;
      }
    }

    /** default loop mode per type (sanitizeTrack) */
    public static String defaultLoopMode(String type) {
      switch (type) {
        case TYPE_LINE:
        case TYPE_POLYLINE:
        case TYPE_SPIRAL:
        case TYPE_ZIGZAG:
          return LOOP_PINGPONG;
        default:
          return LOOP_LOOP;    // circle / curve / figure8 / fixed
      }
    }

    /** true when the track parses for the ENGINE (the skip rule) */
    public boolean engineValid() {
      if (type == null) {
        return false;
      }
      switch (type) {
        case TYPE_CURVE:
        case TYPE_POLYLINE:
          return points != null && points.size() >= 2;
        default:
          return true;
      }
    }
  }

  /* ------------------------------------------------------------------ */
  /* Model env                                                           */

  /**
   * models[].env — every field the v13 World &amp; Weather panel writes.
   * Presence is tracked per field exactly like sanitizeEnv (a field is
   * emitted only when authored); pair is always [A,B] once present.
   */
  public static final class Env {
    public Integer pair0;
    public Integer pair1;
    public Integer weatherTarget;
    public Integer bootWeather;
    public Integer lensFlare;
    public Boolean flashlightOn;
    public Boolean psxWobble;
    public Boolean dither;
    public Boolean particles;
    public Boolean engine;
    public Boolean animsDemo;
    public Integer dayEnv;
    public Integer nightEnv;

    /** true when no field is authored (env: null in the doc) */
    public boolean isEmpty() {
      return pair0 == null && pair1 == null && weatherTarget == null
          && bootWeather == null && lensFlare == null && flashlightOn == null
          && psxWobble == null && dither == null && particles == null
          && engine == null && animsDemo == null && dayEnv == null
          && nightEnv == null;
    }
  }

  /**
   * V53 (W58 F2): the editor's model-weather absent default — the PoC
   * session state's -1 ("nothing authored (the room's boot recipe
   * persists)", camtrack.html:5468, and the load rule :7236-7237: an
   * absent env field resolves to -1, NEVER a weather constant like the
   * old Java `return 2`). Plain static so the regression test pins the
   * rule without the Android activity.
   */
  public static int modelWeatherDefault(Env env) {
    return env != null && env.weatherTarget != null ? env.weatherTarget : -1;
  }

  /* ------------------------------------------------------------------ */
  /* Model                                                               */

  /** one models[] entry */
  public static final class Model {
    public String file;
    public String addedAt;         // ISO string or null
    public double[] boundsMin;     // null when absent
    public double[] boundsMax;
    public boolean fogon;
    public boolean nighton;
    public boolean flashlighton;
    public Env env;                // null when absent
    public Light light;            // v13.5 (T7 task 3): null when absent
    public final List<Track> tracks = new ArrayList<>();

    Model(String file) {
      this.file = file;
    }

    /** model center from bounds (activeModelInfo(); [0,1,0] fallback) */
    public double[] center() {
      if (boundsMin != null && boundsMax != null) {
        return new double[]{
            (boundsMin[0] + boundsMax[0]) / 2.0,
            (boundsMin[1] + boundsMax[1]) / 2.0,
            (boundsMin[2] + boundsMax[2]) / 2.0
        };
      }
      return new double[]{0, 1, 0};
    }

    /** model size from bounds ([10,10,10] fallback — a sane room) */
    public double[] size() {
      if (boundsMin != null && boundsMax != null) {
        return new double[]{
            Math.abs(boundsMax[0] - boundsMin[0]),
            Math.abs(boundsMax[1] - boundsMin[1]),
            Math.abs(boundsMax[2] - boundsMin[2])
        };
      }
      return new double[]{10, 10, 10};
    }

    /** bounding-box diagonal (the turn-filter jump threshold input) */
    public double diag() {
      double[] s = size();
      return Math.sqrt(s[0] * s[0] + s[1] * s[1] + s[2] * s[2]);
    }

    /**
     * Re-derive the legacy per-model flags from the authored env — the v13
     * World &amp; Weather panel's own rule (writeEnvToModelLive), evaluated
     * on the authored pair slot A / the flashlight state instead of the
     * live session engine (the native editor holds no SHCore state; the
     * preset bits are transcribed from the engine table).
     */
    public void deriveLegacyFlags() {
      boolean engineOn = env == null || env.engine == null || env.engine;
      int slotA = env != null && env.pair0 != null ? env.pair0 : 1;
      boolean flash = env != null && Boolean.TRUE.equals(env.flashlightOn);
      fogon = engineOn && presetFogOn(slotA);
      nighton = presetDark(slotA);
      flashlighton = flash;
    }

    static boolean presetFogOn(int idx) {
      return idx >= 0 && idx < PRESET_FOG_ON.length && PRESET_FOG_ON[idx];
    }

    static boolean presetDark(int idx) {
      return idx >= 0 && idx < PRESET_DARK.length && PRESET_DARK[idx];
    }
  }

  /* ------------------------------------------------------------------ */
  /* Document                                                            */

  public final List<Model> models = new ArrayList<>();
  /** the parsed generatedBy (preserved verbatim on serialize) */
  public String generatedBy = GENERATED_BY;

  private CamtrackDoc() {
  }

  /** an empty document (New) */
  public static CamtrackDoc blank() {
    return new CamtrackDoc();
  }

  /* ---- parse (sanitizeDoc/sanitizeTrack port) ---------------------- */

  /** number of tracks dropped by the last parse (informational) */
  public int droppedTracks;

  @SuppressWarnings("unchecked")
  public static CamtrackDoc parse(String text) {
    /* V45 (G4-F2 / H1-F3, the W146-V follow-up): duplicate-key REFUSAL at
     * import — the reference editor's law (camtrack.html importCamdatText:
     * the jsonDuplicateKey scan refuses the import naming the key). The C
     * engine reads the FIRST occurrence (the object member loop sh1_json.c:208-234;
     * jpush :48-61 appends without de-dup; jget :353-359 returns the first
     * match) while this
     * parser mirrors JS JSON.parse's LAST-wins: a hand-edited camdat with a
     * duplicated key silently previewed a DIFFERENT track than the engine
     * boots. The scan runs BEFORE the parse (the reference order — the dup
     * refusal takes precedence over the syntax error, both name the
     * reason); well-formed camdats (the editor's own writer) never carry
     * duplicates, so only the hostile/hand-edited class is refused. */
    String dupKey = CamtrackJson.duplicateKey(text);
    if (dupKey != null) {
      throw new CamtrackJson.ParseException("Duplicate JSON key \"" + dupKey
          + "\" — the C engine reads the FIRST occurrence, JSON.parse the"
          + " last: de-duplicate the file (silent engine/preview divergence"
          + " refused)");
    }
    CamtrackDoc doc = new CamtrackDoc();
    Object root = CamtrackJson.parse(text);
    Map<String, Object> rootMap = CamtrackJson.asObj(root);
    if (rootMap == null) {
      return doc;   // no models: the empty doc (invalid for save)
    }
    doc.generatedBy = CamtrackJson.jstr(rootMap, "generatedBy", GENERATED_BY);
    List<Object> modelsArr = CamtrackJson.asArr(rootMap.get("models"));
    if (modelsArr == null) {
      return doc;
    }
    for (Object mo : modelsArr) {
      Map<String, Object> m = CamtrackJson.asObj(mo);
      if (m == null) {
        continue;
      }
      String file = CamtrackJson.jstr(m, "file", null);
      if (file == null || file.isEmpty()) {
        continue;   // sanitizeDoc: entries without a string file are skipped
      }
      Model entry = new Model(file);
      String addedAt = CamtrackJson.jstr(m, "addedAt", null);
      entry.addedAt = addedAt != null ? addedAt : isoNow();
      entry.env = parseEnv(CamtrackJson.jget(m, "env"));
      entry.light = parseLight(CamtrackJson.jget(m, "light"));
      entry.fogon = CamtrackJson.jbool(m, "fogon", false);
      entry.nighton = CamtrackJson.jbool(m, "nighton", false);
      entry.flashlighton = CamtrackJson.jbool(m, "flashlighton", false);
      /* W223: the reference bounds-presence gate — BOTH min and max must
       * be arrays (camtrack.html:8780 `m.bounds && Array.isArray(
       * m.bounds.min) && Array.isArray(m.bounds.max)`) or the model keeps
       * bounds = null (exported "bounds": null by docToJSON :8419); the
       * old rule materialized [0,0,0]/[0,0,0] bounds from ANY bounds
       * object. vec3 then coerces each side exactly like the reference
       * (a <3-element array falls to the [0,0,0] default, :8781). */
      Map<String, Object> bounds = CamtrackJson.asObj(CamtrackJson.jget(m, "bounds"));
      if (bounds != null
          && CamtrackJson.asArr(CamtrackJson.jget(bounds, "min")) != null
          && CamtrackJson.asArr(CamtrackJson.jget(bounds, "max")) != null) {
        entry.boundsMin = vec3(CamtrackJson.jget(bounds, "min"), new double[]{0, 0, 0});
        entry.boundsMax = vec3(CamtrackJson.jget(bounds, "max"), new double[]{0, 0, 0});
      }
      List<Object> tracks = CamtrackJson.asArr(CamtrackJson.jget(m, "tracks"));
      if (tracks != null) {
        /* w5-audit (A8-2): the canonical JS re-ids duplicate track ids
           (camtrack.html sanitizeDoc, the V41 B-5 rule) — mirror it so a
           hand-edited/imported camdat round-trips identically and
           selectedTrackId stays unambiguous */
        java.util.HashSet<String> seenIds = new java.util.HashSet<>();
        for (Object to : tracks) {
          Track t = sanitizeTrack(CamtrackJson.asObj(to));
          if (t != null) {
            if (!seenIds.add(t.id)) {
              t.id = newIdPublic();
              seenIds.add(t.id);
            }
            entry.tracks.add(t);
          } else {
            doc.droppedTracks++;
          }
        }
      }
      doc.models.add(entry);
    }
    return doc;
  }

  /* ------------------------------------------------------------------ */
  /* v13.5 (T7 — task 3): the USER PROGRAMMABLE LIGHT (models[].light)    */

  /** the light block — the authored 6-DOF flashlight (all fields optional) */
  public static final class Light {
    public Boolean on;            // Game_TurnFlashlightOn boot toggle
    public String follow;         // "camera" (anchor) | "world" (free pose)
    public String mode;           // v41 authoring mode: fixed | rotate | line
    public double[] pos;          // meters, world (follow world)
    public double[] rot;          // degrees (pitch, yaw, roll — the AIM)
    public double[] start;        // line mode: the motion segment start (m)
    public double[] end;          // line mode: the motion segment end (m)
    public Double speedMS;        // rotate/line mode speed, m/s (> 0, raw)
    public String loopMode;       // line mode: loop | pingPong | once
    public double[] offset;       // meters, camera-local (follow camera)
    public Double ahead;          // meters forward along the beam (>= 0)

    /** true when no field is authored (light: null in the doc) */
    public boolean isEmpty() {
      return on == null && follow == null && mode == null && pos == null
          && rot == null && start == null && end == null && speedMS == null
          && loopMode == null && offset == null && ahead == null;
    }
  }

  /** sanitizeLight() port — the export whitelist + clamps (the engine's
   *  models[].light parse semantics: strict types, per-field presence)   */
  static Light parseLight(Object raw) {
    Map<String, Object> l = CamtrackJson.asObj(raw);
    if (l == null) {
      return null;
    }
    Light light = new Light();
    if (CamtrackJson.isBool(CamtrackJson.jget(l, "on"))) {
      light.on = (Boolean) CamtrackJson.jget(l, "on");
    }
    String follow = CamtrackJson.jstr(l, "follow", null);
    if ("world".equals(follow) || "camera".equals(follow)) {
      light.follow = follow;
    }
    /* v48 WAJ-16 (5): the v41 authoring mode (fixed | rotate | line) —
     * editor-carried (the engine's jget parse ignores unknown keys); the
     * JS twin keeps it, camtrack.html:8507 */
    String mode = CamtrackJson.jstr(l, "mode", null);
    if ("fixed".equals(mode) || "rotate".equals(mode) || "line".equals(mode)) {
      light.mode = mode;
    }
    List<Object> pos = CamtrackJson.asArr(CamtrackJson.jget(l, "pos"));
    if (pos != null && pos.size() >= 3 && CamtrackJson.isNum(pos.get(0))
        && CamtrackJson.isNum(pos.get(1)) && CamtrackJson.isNum(pos.get(2))) {
      light.pos = new double[]{(Double) pos.get(0), (Double) pos.get(1), (Double) pos.get(2)};
    }
    List<Object> rot = CamtrackJson.asArr(CamtrackJson.jget(l, "rot"));
    if (rot != null && rot.size() >= 3 && CamtrackJson.isNum(rot.get(0))
        && CamtrackJson.isNum(rot.get(1)) && CamtrackJson.isNum(rot.get(2))) {
      light.rot = new double[]{(Double) rot.get(0), (Double) rot.get(1), (Double) rot.get(2)};
    }
    /* v48 WAJ-16 (5): the line-mode motion fields — start/end (strict
     * all-three-finite-number elements, the JS twin camtrack.html:8517-8520),
     * the motion speed (finite number > 0, kept RAW/unclamped, :8521-8522) and
     * the loop mode (:8523). All editor-carried; all previously dropped. */
    List<Object> start = CamtrackJson.asArr(CamtrackJson.jget(l, "start"));
    if (start != null && start.size() >= 3 && isNumFinite(start.get(0))
        && isNumFinite(start.get(1)) && isNumFinite(start.get(2))) {
      light.start = new double[]{(Double) start.get(0), (Double) start.get(1),
          (Double) start.get(2)};
    }
    List<Object> end = CamtrackJson.asArr(CamtrackJson.jget(l, "end"));
    if (end != null && end.size() >= 3 && isNumFinite(end.get(0))
        && isNumFinite(end.get(1)) && isNumFinite(end.get(2))) {
      light.end = new double[]{(Double) end.get(0), (Double) end.get(1),
          (Double) end.get(2)};
    }
    Object speed = CamtrackJson.jget(l, "speedMS");
    if (speed instanceof Double && isFinite((Double) speed)
        && (Double) speed > 0) {
      light.speedMS = (Double) speed;
    }
    String lightLoop = CamtrackJson.jstr(l, "loopMode", null);
    if (LOOP_LOOP.equals(lightLoop) || LOOP_PINGPONG.equals(lightLoop)
        || LOOP_ONCE.equals(lightLoop)) {
      light.loopMode = lightLoop;
    }
    List<Object> off = CamtrackJson.asArr(CamtrackJson.jget(l, "offset"));
    if (off != null && off.size() >= 3 && CamtrackJson.isNum(off.get(0))
        && CamtrackJson.isNum(off.get(1)) && CamtrackJson.isNum(off.get(2))) {
      light.offset = new double[]{(Double) off.get(0), (Double) off.get(1), (Double) off.get(2)};
    }
    if (CamtrackJson.isNum(CamtrackJson.jget(l, "ahead"))) {
      light.ahead = Math.max(0.0, (Double) CamtrackJson.jget(l, "ahead"));
    }
    return light.isEmpty() ? null : light;
  }

  /** lightMap() — the serializer (key order fixed, same whitelist) */
  private static Map<String, Object> lightMap(Light l) {
    Map<String, Object> out = new java.util.LinkedHashMap<>();
    if (l.on != null) {
      out.put("on", l.on);
    }
    if (l.follow != null) {
      out.put("follow", l.follow);
    }
    if (l.mode != null) {
      out.put("mode", l.mode);
    }
    if (l.pos != null) {
      out.put("pos", vecList(l.pos));
    }
    if (l.rot != null) {
      out.put("rot", vecList(l.rot));
    }
    if (l.start != null) {
      out.put("start", vecList(l.start));
    }
    if (l.end != null) {
      out.put("end", vecList(l.end));
    }
    if (l.speedMS != null) {
      out.put("speedMS", l.speedMS);
    }
    if (l.loopMode != null) {
      out.put("loopMode", l.loopMode);
    }
    if (l.offset != null) {
      out.put("offset", vecList(l.offset));
    }
    if (l.ahead != null) {
      out.put("ahead", l.ahead);
    }
    return out;
  }

  private static List<Object> vecList(double[] v) {
    List<Object> out = new ArrayList<>();
    out.add(v[0]);
    out.add(v[1]);
    out.add(v[2]);
    return out;
  }

  /** sanitizeEnv() port — per-field presence + clamp */
  static Env parseEnv(Object raw) {
    Map<String, Object> e = CamtrackJson.asObj(raw);
    if (e == null) {
      return null;
    }
    Env env = new Env();
    List<Object> pair = CamtrackJson.asArr(CamtrackJson.jget(e, "pair"));
    /* v48 WAJ-16 (1): EXACTLY 2 elements — the JS twin (camtrack.html:8441-8443
     * `raw.pair.length === 2`) and the C (JV_NUM-gated on both elements)
     * drop a 3+-element pair; the old >= 2 accepted (and clamped) a
     * length-3 pair the engine ignores entirely */
    if (pair != null && pair.size() == 2
        && CamtrackJson.isNum(pair.get(0)) && CamtrackJson.isNum(pair.get(1))) {
      env.pair0 = clampInt((Double) pair.get(0), 0, 20);
      env.pair1 = clampInt((Double) pair.get(1), 0, 20);
    }
    /* V53 (W58 F2): weatherTarget -1..8 — -1 = nothing authored (no
     * runtime D0B18 transition armed; the C twin keeps -1 as absent too,
     * sh1_camdat.c:667-678). The old 0..8 clamp coerced an authored -1
     * into 0 = an explicit weather-off (a spurious transition-to-none). */
    if (CamtrackJson.isNum(CamtrackJson.jget(e, "weatherTarget"))) {
      env.weatherTarget = clampInt(
          (Double) CamtrackJson.jget(e, "weatherTarget"), -1, 8);
    }
    if (CamtrackJson.isNum(CamtrackJson.jget(e, "bootWeather"))) {
      env.bootWeather = clampInt(
          (Double) CamtrackJson.jget(e, "bootWeather"), -1, 6);
    }
    if (CamtrackJson.isNum(CamtrackJson.jget(e, "lensFlare"))) {
      env.lensFlare = clampInt(
          (Double) CamtrackJson.jget(e, "lensFlare"), 0, 5);
    }
    if (CamtrackJson.isBool(CamtrackJson.jget(e, "flashlightOn"))) {
      env.flashlightOn = (Boolean) CamtrackJson.jget(e, "flashlightOn");
    }
    if (CamtrackJson.isBool(CamtrackJson.jget(e, "psxWobble"))) {
      env.psxWobble = (Boolean) CamtrackJson.jget(e, "psxWobble");
    }
    if (CamtrackJson.isBool(CamtrackJson.jget(e, "dither"))) {
      env.dither = (Boolean) CamtrackJson.jget(e, "dither");
    }
    if (CamtrackJson.isBool(CamtrackJson.jget(e, "particles"))) {
      env.particles = (Boolean) CamtrackJson.jget(e, "particles");
    }
    if (CamtrackJson.isBool(CamtrackJson.jget(e, "engine"))) {
      env.engine = (Boolean) CamtrackJson.jget(e, "engine");
    }
    /* v48 WAJ-16 (6): the anims demo toggle — boolean-only, else absent
     * (the JS twin camtrack.html:8464 and the C, sh1_camdat.c:711-712) */
    if (CamtrackJson.isBool(CamtrackJson.jget(e, "animsDemo"))) {
      env.animsDemo = (Boolean) CamtrackJson.jget(e, "animsDemo");
    }
    if (CamtrackJson.isNum(CamtrackJson.jget(e, "dayEnv"))) {
      env.dayEnv = clampInt((Double) CamtrackJson.jget(e, "dayEnv"), 0, 20);
    }
    if (CamtrackJson.isNum(CamtrackJson.jget(e, "nightEnv"))) {
      env.nightEnv = clampInt((Double) CamtrackJson.jget(e, "nightEnv"), 0, 20);
    }
    return env.isEmpty() ? null : env;
  }

  /** sanitizeTrack() port — returns null for a dropped track */
  static Track sanitizeTrack(Map<String, Object> raw) {
    if (raw == null) {
      return null;
    }
    String type = pick(CamtrackJson.jstr(raw, "type", null), TYPES, null);
    if (type == null) {
      return null;
    }
    Track tr = new Track();
    tr.type = type;
    String id = CamtrackJson.jstr(raw, "id", null);
    tr.id = id != null && !id.isEmpty() ? id : newId();
    String name = CamtrackJson.jstr(raw, "name", null);
    tr.name = name != null ? name.substring(0, Math.min(name.length(), 60)) : "";
    tr.enabled = CamtrackJson.jbool(raw, "enabled", true);
    tr.fovDeg = clamp(CamtrackJson.jnum(raw, "fovDeg", 60), 5, 140);
    /* V53 (W58 F2): -1..8 like the env-level field (camtrack.html:8565-
     * 8566, the C track parse sh1_camdat.c:334-344) — an authored -1 means
     * "nothing armed, the boot recipe persists" and must round-trip. */
    tr.weatherTarget = optionalClamp(raw, "weatherTarget", -1, 8);
    /* W89-f: the per-track lens flare — optionalClamp 0..5, the same
     * strict-number rule as the weatherTarget pair above (camtrack.html
     * :8573-8574's typeof-number + isFinite; the C twin sh1_camdat.c
     * :354-361 mirrors the :687-693 env parse's clamp). */
    tr.lensFlare = optionalClamp(raw, "lensFlare", 0, 5);
    tr.envDay = optionalClamp(raw, "envDay", 0, 20);
    tr.envNight = optionalClamp(raw, "envNight", 0, 20);
    tr.fixCam = optionalClamp(raw, "fixCam", -1, 999);
    tr.loopMode = pick(CamtrackJson.jstr(raw, "loopMode", null),
        new String[]{LOOP_LOOP, LOOP_PINGPONG, LOOP_ONCE},
        Track.defaultLoopMode(type));
    tr.normalDirection = pick(CamtrackJson.jstr(raw, "normalDirection", null),
        new String[]{SIDE_FORWARD, SIDE_BACKWARD}, SIDE_FORWARD);
    tr.lazyRateDegS = clamp(CamtrackJson.jnum(raw, "lazyRateDegS", 25), 1, 720);

    switch (type) {
      case TYPE_LINE: {
        tr.start = vec3(CamtrackJson.jget(raw, "start"),
            new double[]{0, 1, 0});
        tr.end = vec3(CamtrackJson.jget(raw, "end"), new double[]{1, 1, 0});
        tr.speedMS = Math.max(jnumfin(raw, "speedMS", 1), 0.001);
        tr.lookMode = pickLook(raw, TYPE_LINE);
        tr.lookAt = vec3(CamtrackJson.jget(raw, "lookAt"),
            new double[]{0, 1, 0});
        tr.yawDeg = jnumfin(raw, "yawDeg", 0);
        tr.pitchDeg = jnumfin(raw, "pitchDeg", 0);
        break;
      }
      case TYPE_CIRCLE: {
        tr.center = vec3(CamtrackJson.jget(raw, "center"),
            new double[]{0, 1, 0});
        tr.radiusX = Math.max(jnumfin(raw, "radiusX", 1), 0.01);
        /* the JS twin: Math.max(fin(raw.radiusZ, tr.radiusX), 0.01)
         * (camtrack.html:8603-8604) — a non-finite radiusZ falls to the
         * radiusX default, exactly fin()'s law */
        tr.radiusZ = Math.max(jnumfin(raw, "radiusZ", tr.radiusX), 0.01);
        tr.startAngleDeg = jnumfin(raw, "startAngleDeg", 0);
        tr.direction = pick(CamtrackJson.jstr(raw, "direction", null),
            new String[]{DIR_CW, DIR_CCW}, DIR_CW);
        tr.speedDegS = Math.max(jnumfin(raw, "speedDegS", 6), 0.001);
        tr.arcBounds = boundsRule(raw, "arcMinDeg", "arcMaxDeg");
        tr.arcMinDeg = jnumfin(raw, "arcMinDeg", -90);
        tr.arcMaxDeg = jnumfin(raw, "arcMaxDeg", 90);
        tr.lookMode = pickLook(raw, TYPE_CIRCLE);
        double[] centerRef = tr.center;
        tr.lookAt = vec3Or(CamtrackJson.jget(raw, "lookAt"), centerRef.clone());
        tr.yawDeg = jnumfin(raw, "yawDeg", 0);
        tr.pitchDeg = jnumfin(raw, "pitchDeg", 0);
        break;
      }
      case TYPE_CURVE:
      case TYPE_POLYLINE: {
        /* v48 WAJ-16 (3): sh1_camdat.c:441-462 / the JS twin (camtrack.html:8631-8638) —
         * the <2 / >64 tests apply to the RAW points[] count and ONE
         * coerced slot is kept per RAW entry (a malformed entry -> the
         * [0,1,0] default anchor). The old drop-then-validate dropped the
         * WHOLE track when fewer than 2 entries survived coercion
         * (shifting every engine --track N index) and >64 mixed lists took
         * the first 64 VALID instead of the first 64 RAW. */
        List<Object> arr = CamtrackJson.asArr(CamtrackJson.jget(raw, "points"));
        if (arr == null || arr.size() < 2) {
          return null;    // a curve/polyline needs at least 2 anchors (RAW)
        }
        int nPts = Math.min(arr.size(), 64);   // the first 64 RAW entries
        List<double[]> pts = new ArrayList<>(nPts);
        for (int i = 0; i < nPts; i++) {
          double[] v = vec3(arr.get(i), null);
          pts.add(v != null ? v : new double[]{0, 1, 0});
        }
        tr.points = pts;
        tr.speedMS = Math.max(jnumfin(raw, "speedMS", 1), 0.001);
        tr.lookMode = pickLook(raw, type);
        tr.lookAt = vec3(CamtrackJson.jget(raw, "lookAt"),
            new double[]{0, 1, 0});
        tr.yawDeg = jnumfin(raw, "yawDeg", 0);
        tr.pitchDeg = jnumfin(raw, "pitchDeg", 0);
        break;
      }
      case TYPE_SPIRAL: {
        tr.center = vec3(CamtrackJson.jget(raw, "center"),
            new double[]{0, 1, 0});
        tr.radiusStart = Math.max(
            jnumfin(raw, "radiusStart", 2.5), 0.02);
        tr.radiusEnd = Math.max(jnumfin(raw, "radiusEnd", 1), 0.02);
        tr.yStart = jnumfin(raw, "yStart", 0);
        tr.yEnd = jnumfin(raw, "yEnd", 0);
        tr.startAngleDeg = jnumfin(raw, "startAngleDeg", 0);
        tr.direction = pick(CamtrackJson.jstr(raw, "direction", null),
            new String[]{DIR_CW, DIR_CCW}, DIR_CW);
        tr.turns = clamp(CamtrackJson.jnum(raw, "turns", 1.25), 0.05, 20);
        tr.speedDegS = Math.max(jnumfin(raw, "speedDegS", 15), 0.001);
        tr.lookMode = pickLook(raw, TYPE_SPIRAL);
        tr.lookAt = vec3Or(CamtrackJson.jget(raw, "lookAt"),
            tr.center.clone());
        tr.yawDeg = jnumfin(raw, "yawDeg", 0);
        tr.pitchDeg = jnumfin(raw, "pitchDeg", 0);
        break;
      }
      case TYPE_ZIGZAG: {
        tr.center = vec3(CamtrackJson.jget(raw, "center"),
            new double[]{0, 1, 0});
        tr.sizeX = Math.max(jnumfin(raw, "sizeX", 4), 0.05);
        tr.sizeZ = Math.max(jnumfin(raw, "sizeZ", 3), 0.05);
        double lv = CamtrackJson.jnum(raw, "lanes", 3);
        int lanes = (int) (lv >= 0 ? lv + 0.5 : lv - 0.5);   // Math.round
        if (lanes == 0) {
          lanes = 2;                       // the "|| 2" rule
        }
        tr.lanes = Math.max(2, Math.min(64, lanes));
        tr.speedMS = Math.max(jnumfin(raw, "speedMS", 1), 0.001);
        tr.lookMode = pickLook(raw, TYPE_ZIGZAG);
        tr.lookAt = vec3(CamtrackJson.jget(raw, "lookAt"),
            new double[]{0, 1, 0});
        tr.yawDeg = jnumfin(raw, "yawDeg", 0);
        tr.pitchDeg = jnumfin(raw, "pitchDeg", 0);
        break;
      }
      case TYPE_FIGURE8: {
        tr.center = vec3(CamtrackJson.jget(raw, "center"),
            new double[]{0, 1, 0});
        tr.semiX = Math.max(jnumfin(raw, "semiX", 2), 0.02);
        tr.semiZ = Math.max(jnumfin(raw, "semiZ", 1.5), 0.02);
        tr.startAngleDeg = jnumfin(raw, "startAngleDeg", 0);
        tr.direction = pick(CamtrackJson.jstr(raw, "direction", null),
            new String[]{DIR_CW, DIR_CCW}, DIR_CW);
        tr.speedDegS = Math.max(jnumfin(raw, "speedDegS", 12), 0.001);
        tr.lookMode = pickLook(raw, TYPE_FIGURE8);
        tr.lookAt = vec3Or(CamtrackJson.jget(raw, "lookAt"),
            tr.center.clone());
        tr.yawDeg = jnumfin(raw, "yawDeg", 0);
        tr.pitchDeg = jnumfin(raw, "pitchDeg", 0);
        break;
      }
      default: {  // fixed
        /* v40 audit (B-B10, ported to the Java twin by the v45 audit H-2):
         * the C parser's default is {1,1,0} (sh1_camdat.c:551
         * `if (!jvec3fin(raw, "position", p)) { p[0] = 1; p[1] = 1; p[2] = 0; }`)
         * and the reference editor's (camtrack.html:8731-8736) — the old [0,1,0]
         * was the only default mismatch: a hand-edited fixed track without
         * a position rendered 1m apart between editor preview and engine,
         * and serialize() then PERSISTED the wrong default into camdat.json. */
        tr.position = vec3(CamtrackJson.jget(raw, "position"),
            new double[]{1, 1, 0});
        tr.yawDeg = jnumfin(raw, "yawDeg", 0);
        tr.pitchDeg = jnumfin(raw, "pitchDeg", 0);
        tr.yawSpeedDegS = jnumfin(raw, "yawSpeedDegS", 0);
        tr.pitchSpeedDegS = jnumfin(raw, "pitchSpeedDegS", 0);
        tr.yawBounds = boundsRule(raw, "yawMinDeg", "yawMaxDeg");
        tr.yawMinDeg = jnumfin(raw, "yawMinDeg", -45);
        tr.yawMaxDeg = jnumfin(raw, "yawMaxDeg", 45);
        tr.pitchBounds = boundsRule(raw, "pitchMinDeg", "pitchMaxDeg");
        tr.pitchMinDeg = jnumfin(raw, "pitchMinDeg", -10);
        tr.pitchMaxDeg = jnumfin(raw, "pitchMaxDeg", 10);
        /* v48 WAJ-16 (4): the v45 F-1 round-trip fix — the C parses
         * lookMode BEFORE the type switch (sh1_camdat.c:299-305) and the
         * JS twin (camtrack.html:8749-8751) parses the trio for fixed too;
         * normalDirection / lazyRateDegS are already parsed for every
         * type above. The fixed domain is the same list as line/polyline. */
        tr.lookMode = pickLook(raw, TYPE_FIXED);
        break;
      }
    }
    return tr;
  }

  /* ---- serialize (docToJSON/trackToJSON/sanitizeEnv port) ---------- */

  /** serialize the document — byte-compatible with the v13 editor export */
  public String serialize() {
    Map<String, Object> root = new java.util.LinkedHashMap<>();
    root.put("format", "camdat");
    root.put("version", 1.0);
    root.put("generatedBy", generatedBy != null ? generatedBy : GENERATED_BY);
    root.put("units", unitsMap());
    root.put("doc", DOC_STRING);
    List<Object> modelsArr = new ArrayList<>();
    for (Model m : models) {
      Map<String, Object> mo = new java.util.LinkedHashMap<>();
      mo.put("file", m.file);
      mo.put("addedAt", m.addedAt != null ? m.addedAt : null);
      mo.put("bounds", boundsMap(m));
      mo.put("fogon", m.fogon);
      mo.put("nighton", m.nighton);
      mo.put("flashlighton", m.flashlighton);
      if (m.env != null) {
        mo.put("env", envMap(m.env));
      }
      if (m.light != null) {
        mo.put("light", lightMap(m.light));
      }
      List<Object> tracksArr = new ArrayList<>();
      for (Track t : m.tracks) {
        tracksArr.add(trackMap(t));
      }
      mo.put("tracks", tracksArr);
      modelsArr.add(mo);
    }
    root.put("models", modelsArr);
    return CamtrackJson.write(root);
  }

  private static Map<String, Object> unitsMap() {
    Map<String, Object> units = new java.util.LinkedHashMap<>();
    units.put("length", "meters");
    units.put("angle", "degrees");
    units.put("time", "seconds");
    units.put("up", "+Y");
    units.put("handedness", "right-handed (glTF)");
    return units;
  }

  private static Map<String, Object> boundsMap(Model m) {
    if (m.boundsMin == null || m.boundsMax == null) {
      return null;
    }
    Map<String, Object> bounds = new java.util.LinkedHashMap<>();
    bounds.put("min", rawVec3List(m.boundsMin));
    bounds.put("max", rawVec3List(m.boundsMax));
    return bounds;
  }

  /** bounds ride RAW — docToJSON writes `bounds: m.bounds || null` with NO
   *  r4 rounding (authoring-time glTF Box3 values, float32-derived) */
  private static List<Object> rawVec3List(double[] a) {
    List<Object> out = new ArrayList<>(3);
    out.add(a[0]);
    out.add(a[1]);
    out.add(a[2]);
    return out;
  }

  /** sanitizeEnv() port — the export whitelist + clamps, key order fixed */
  private static Map<String, Object> envMap(Env e) {
    Map<String, Object> out = new java.util.LinkedHashMap<>();
    if (e.pair0 != null && e.pair1 != null) {
      List<Object> pair = new ArrayList<>();
      pair.add((double) clampInt(e.pair0, 0, 20));
      pair.add((double) clampInt(e.pair1, 0, 20));
      out.put("pair", pair);
    }
    if (e.dayEnv != null) {
      out.put("dayEnv", (double) clampInt(e.dayEnv, 0, 20));
    }
    if (e.nightEnv != null) {
      out.put("nightEnv", (double) clampInt(e.nightEnv, 0, 20));
    }
    if (e.weatherTarget != null) {
      /* V53 (W58 F2): serialize keeps -1 (camtrack.html:8456 — the
       * export clamp is -1..8, so an un-authored env round-trips -1) */
      out.put("weatherTarget", (double) clampInt(e.weatherTarget, -1, 8));
    }
    if (e.bootWeather != null) {
      out.put("bootWeather", (double) clampInt(e.bootWeather, -1, 6));
    }
    if (e.lensFlare != null) {
      out.put("lensFlare", (double) clampInt(e.lensFlare, 0, 5));
    }
    if (e.flashlightOn != null) {
      out.put("flashlightOn", e.flashlightOn);
    }
    if (e.psxWobble != null) {
      out.put("psxWobble", e.psxWobble);
    }
    if (e.dither != null) {
      out.put("dither", e.dither);
    }
    if (e.particles != null) {
      out.put("particles", e.particles);
    }
    if (e.engine != null) {
      out.put("engine", e.engine);
    }
    if (e.animsDemo != null) {
      out.put("animsDemo", e.animsDemo);
    }
    return out;
  }

  /** trackToJSON() port — per-type whitelists, r4, optional omission */
  private static Map<String, Object> trackMap(Track tr) {
    Map<String, Object> o = new java.util.LinkedHashMap<>();
    o.put("id", tr.id);
    o.put("name", tr.name != null ? tr.name : "");
    o.put("type", tr.type);
    o.put("enabled", tr.enabled);
    o.put("fovDeg", r4(tr.fovDeg));
    o.put("loopMode", tr.loopMode);
    switch (tr.type) {
      case TYPE_LINE:
        o.put("start", vec3List(tr.start));
        o.put("end", vec3List(tr.end));
        o.put("speedMS", r4(tr.speedMS));
        putLookFields(o, tr);
        break;
      case TYPE_CIRCLE:
        o.put("center", vec3List(tr.center));
        o.put("radiusX", r4(tr.radiusX));
        o.put("radiusZ", r4(tr.radiusZ));
        o.put("startAngleDeg", r4(tr.startAngleDeg));
        o.put("direction", tr.direction);
        o.put("speedDegS", r4(tr.speedDegS));
        if (tr.arcBounds && tr.arcMaxDeg > tr.arcMinDeg) {
          o.put("arcMinDeg", r4(tr.arcMinDeg));
          o.put("arcMaxDeg", r4(tr.arcMaxDeg));
        }
        putLookFields(o, tr);
        break;
      case TYPE_CURVE:
      case TYPE_POLYLINE: {
        List<Object> pts = new ArrayList<>();
        for (double[] p : tr.points) {
          pts.add(vec3List(p));
        }
        o.put("points", pts);
        o.put("speedMS", r4(tr.speedMS));
        putLookFields(o, tr);
        break;
      }
      case TYPE_SPIRAL:
        o.put("center", vec3List(tr.center));
        o.put("radiusStart", r4(tr.radiusStart));
        o.put("radiusEnd", r4(tr.radiusEnd));
        o.put("yStart", r4(tr.yStart));
        o.put("yEnd", r4(tr.yEnd));
        o.put("startAngleDeg", r4(tr.startAngleDeg));
        o.put("direction", tr.direction);
        o.put("turns", r4(Math.abs(tr.turns)));
        o.put("speedDegS", r4(tr.speedDegS));
        putLookFields(o, tr);
        break;
      case TYPE_ZIGZAG:
        o.put("center", vec3List(tr.center));
        o.put("sizeX", r4(tr.sizeX));
        o.put("sizeZ", r4(tr.sizeZ));
        o.put("lanes", (double) tr.lanes);
        o.put("speedMS", r4(tr.speedMS));
        putLookFields(o, tr);
        break;
      case TYPE_FIGURE8:
        o.put("center", vec3List(tr.center));
        o.put("semiX", r4(tr.semiX));
        o.put("semiZ", r4(tr.semiZ));
        o.put("startAngleDeg", r4(tr.startAngleDeg));
        o.put("direction", tr.direction);
        o.put("speedDegS", r4(tr.speedDegS));
        putLookFields(o, tr);
        break;
      default:  // fixed
        o.put("position", vec3List(tr.position));
        o.put("yawDeg", r4(tr.yawDeg));
        o.put("pitchDeg", r4(tr.pitchDeg));
        o.put("yawSpeedDegS", r4(tr.yawSpeedDegS));
        o.put("pitchSpeedDegS", r4(tr.pitchSpeedDegS));
        if (tr.yawBounds && tr.yawMaxDeg > tr.yawMinDeg) {
          o.put("yawMinDeg", r4(tr.yawMinDeg));
          o.put("yawMaxDeg", r4(tr.yawMaxDeg));
        }
        if (tr.pitchBounds && tr.pitchMaxDeg > tr.pitchMinDeg) {
          o.put("pitchMinDeg", r4(tr.pitchMinDeg));
          o.put("pitchMaxDeg", r4(tr.pitchMaxDeg));
        }
        /* v48 WAJ-16 (4): the v45 F-1 fixed round-trip write-back — the
         * same lookMode / normalDirection / lazyRateDegS trio every other
         * type emits (camtrack.html:8377-8379). lookAt is deliberately
         * NOT written (the C's fixed parse never reads it,
         * sh1_camdat.c:549-573); a makeTrack fixed track (lookMode null)
         * writes nothing, like the JS's undefined dropping out of
         * JSON.stringify. */
        if (tr.lookMode != null) {
          o.put("lookMode", tr.lookMode);
          if (LOOK_NORMAL.equals(tr.lookMode)) {
            o.put("normalDirection",
                SIDE_BACKWARD.equals(tr.normalDirection) ? SIDE_BACKWARD
                    : SIDE_FORWARD);
          }
          if (LOOK_LAZY.equals(tr.lookMode)) {
            o.put("lazyRateDegS", r4(tr.lazyRateDegS));
          }
        }
        break;
    }
    if (tr.weatherTarget != null) {
      /* V53 (W58 F2): trackToJSON clamps -1..8 (camtrack.html:8383-8385)
       * — the authored -1 ("nothing armed") round-trips verbatim */
      o.put("weatherTarget",
          (double) clampInt(tr.weatherTarget, -1, 8));
    }
    if (tr.lensFlare != null) {
      /* W89-f: emitted only when authored (the JS twin trackToJSON's
       * `if (tr.lensFlare != null)`; clamp 0..5 like the env-level
       * field, CamtrackDoc :1038-1039's twin) */
      o.put("lensFlare", (double) clampInt(tr.lensFlare, 0, 5));
    }
    if (tr.fixCam != null && TYPE_FIXED.equals(tr.type)) {
      /* v14 (W70): the C twin clamps -1..999 (sh1_camdat.c
       * camdat_load_track); FIXED-type only — the same gate as the JS
       * twin's trackToJSON (camtrack.html) and the engine's resolver
       * (a non-fixed reference is warned + ignored at playback) */
      o.put("fixCam", (double) clampInt(tr.fixCam, -1, 999));
    }
    /* v13: the per-track day/night env overrides — W223: emitted AFTER
     * fixCam, the reference trackToJSON's construction order
     * (camtrack.html:8400-8405: fixCam, then envDay/envNight; the old
     * envDay-before-fixCam insertion exported a fixed track carrying
     * both in a different key order than the reference — a byte-compat
     * break, JSON.stringify serializing insertion order) */
    if (tr.envDay != null) {
      o.put("envDay", (double) clampInt(tr.envDay, 0, 20));
    }
    if (tr.envNight != null) {
      o.put("envNight", (double) clampInt(tr.envNight, 0, 20));
    }
    double duration = CamtrackMath.cycleDuration(tr);
    if (Double.isFinite(duration)) {
      o.put("durationSec", r4(duration));
    }
    return o;
  }

  /** the shared lookMode/lookAt/yaw/pitch/lazy export block */
  private static void putLookFields(Map<String, Object> o, Track tr) {
    o.put("lookMode", tr.lookMode);
    if (LOOK_NORMAL.equals(tr.lookMode)) {
      o.put("normalDirection",
          SIDE_BACKWARD.equals(tr.normalDirection) ? SIDE_BACKWARD
              : SIDE_FORWARD);
    }
    if (LOOK_POINT.equals(tr.lookMode)) {
      o.put("lookAt", vec3List(tr.lookAt));
    }
    if (LOOK_FIXED.equals(tr.lookMode)) {
      o.put("yawDeg", r4(tr.yawDeg));
      o.put("pitchDeg", r4(tr.pitchDeg));
    }
    if (LOOK_LAZY.equals(tr.lookMode)) {
      /* sanitizeTrack always sets lazyRateDegS (default 25, the v9.1 fix)
       * — the == null ? 25 branch of trackToJSON is unreachable here */
      o.put("lazyRateDegS", r4(tr.lazyRateDegS));
    }
  }

  /* ---- makeTrack (the v13 add-track defaults) ---------------------- */

  /**
   * makeTrack() port — a new track of the given type with the v13
   * editor's defaults, placed around the model's center (from bounds).
   */
  public static Track makeTrack(String type, Model model) {
    double[] c = model != null ? model.center() : new double[]{0, 1, 0};
    double[] s = model != null ? model.size() : new double[]{10, 10, 10};
    double y = r4(c[1]);
    Track t = new Track();
    t.id = newId();
    t.type = type;
    t.enabled = true;
    t.fovDeg = 60;
    t.lazyRateDegS = 25;
    t.weatherTarget = null;
    t.lensFlare = null;   /* W89-f: per-track lens flare — null = inherit */
    switch (type) {
      case TYPE_LINE: {
        double dx = Math.max(s[0] * 0.3, 0.5);
        t.start = new double[]{r4(c[0] - dx), y, r4(c[2])};
        t.end = new double[]{r4(c[0] + dx), y, r4(c[2])};
        t.speedMS = r4(Math.max(dist3(t.start, t.end) / 12.0, 0.05));
        t.loopMode = LOOP_PINGPONG;
        t.lookMode = LOOK_PATH;
        t.normalDirection = SIDE_FORWARD;
        t.lookAt = new double[]{r4(c[0]), y, r4(c[2])};
        t.yawDeg = 0;
        t.pitchDeg = 0;
        t.name = nextName(model, "Line");
        break;
      }
      case TYPE_CIRCLE: {
        double r = r4(Math.max(Math.min(s[0], s[2]) * 0.35, 0.2));
        t.center = new double[]{r4(c[0]), y, r4(c[2])};
        t.radiusX = r;
        t.radiusZ = r;
        t.startAngleDeg = 0;
        t.direction = DIR_CW;
        t.speedDegS = 6;
        t.arcBounds = false;
        t.arcMinDeg = -90;
        t.arcMaxDeg = 90;
        t.loopMode = LOOP_LOOP;
        t.lookMode = LOOK_CENTER;
        t.normalDirection = SIDE_FORWARD;
        t.lookAt = t.center.clone();
        t.yawDeg = 0;
        t.pitchDeg = 0;
        t.name = nextName(model, "Circle");
        break;
      }
      case TYPE_CURVE: {
        double dx = Math.max(s[0] * 0.3, 0.5);
        double dz = Math.max(s[2] * 0.22, 0.3);
        t.points = new ArrayList<>();
        t.points.add(new double[]{r4(c[0] - dx), y, r4(c[2])});
        t.points.add(new double[]{r4(c[0]), y, r4(c[2] + dz)});
        t.points.add(new double[]{r4(c[0] + dx), y, r4(c[2])});
        double l0 = dist3(t.points.get(0), t.points.get(1))
            + dist3(t.points.get(1), t.points.get(2));
        t.speedMS = r4(Math.max(l0 / 12.0, 0.05));
        t.loopMode = LOOP_PINGPONG;
        t.lookMode = LOOK_PATH;
        t.normalDirection = SIDE_FORWARD;
        t.lookAt = new double[]{r4(c[0]), y, r4(c[2])};
        t.yawDeg = 0;
        t.pitchDeg = 0;
        t.name = nextName(model, "Curve");
        break;
      }
      case TYPE_POLYLINE: {
        double dx = Math.max(s[0] * 0.3, 0.5);
        double dz = Math.max(s[2] * 0.35, 0.5);
        t.points = new ArrayList<>();
        t.points.add(new double[]{r4(c[0] - dx), y, r4(c[2] - dz)});
        t.points.add(new double[]{r4(c[0]), y, r4(c[2] - dz)});
        t.points.add(new double[]{r4(c[0]), y, r4(c[2] + dz)});
        t.points.add(new double[]{r4(c[0] + dx), y, r4(c[2] + dz)});
        double l0 = 0;
        for (int i = 0; i < t.points.size() - 1; i++) {
          l0 += dist3(t.points.get(i), t.points.get(i + 1));
        }
        t.speedMS = r4(Math.max(l0 / 14.0, 0.05));
        t.loopMode = LOOP_PINGPONG;
        t.lookMode = LOOK_PATH;
        t.normalDirection = SIDE_FORWARD;
        t.lookAt = new double[]{r4(c[0]), y, r4(c[2])};
        t.yawDeg = 0;
        t.pitchDeg = 0;
        t.name = nextName(model, "Polyline");
        break;
      }
      case TYPE_SPIRAL: {
        t.center = new double[]{r4(c[0]), y, r4(c[2])};
        t.radiusStart = r4(Math.max(Math.min(s[0], s[2]) * 0.42, 0.3));
        t.radiusEnd = r4(Math.max(Math.min(s[0], s[2]) * 0.15, 0.1));
        t.yStart = 0;
        t.yEnd = r4(Math.max(s[1] * 0.12, 0));
        t.startAngleDeg = 0;
        t.direction = DIR_CW;
        t.turns = 1.25;
        t.speedDegS = 18;
        t.loopMode = LOOP_PINGPONG;
        t.lookMode = LOOK_CENTER;
        t.normalDirection = SIDE_FORWARD;
        t.lookAt = t.center.clone();
        t.yawDeg = 0;
        t.pitchDeg = 0;
        t.name = nextName(model, "Spiral");
        break;
      }
      case TYPE_ZIGZAG: {
        t.center = new double[]{r4(c[0]), y, r4(c[2])};
        t.sizeX = r4(Math.max(s[0] * 0.8, 0.6));
        t.sizeZ = r4(Math.max(s[2] * 0.7, 0.4));
        t.lanes = 3;
        t.speedMS = r4(Math.max((t.sizeX * 3 + t.sizeZ) / 14.0, 0.05));
        t.loopMode = LOOP_PINGPONG;
        t.lookMode = LOOK_PATH;
        t.normalDirection = SIDE_FORWARD;
        t.lookAt = new double[]{r4(c[0]), y, r4(c[2])};
        t.yawDeg = 0;
        t.pitchDeg = 0;
        t.name = nextName(model, "Zigzag");
        break;
      }
      case TYPE_FIGURE8: {
        t.center = new double[]{r4(c[0]), y, r4(c[2])};
        t.semiX = r4(Math.max(s[0] * 0.38, 0.3));
        t.semiZ = r4(Math.max(s[2] * 0.3, 0.2));
        t.startAngleDeg = 0;
        t.direction = DIR_CW;
        t.speedDegS = 15;
        t.loopMode = LOOP_LOOP;
        t.lookMode = LOOK_CENTER;
        t.normalDirection = SIDE_FORWARD;
        t.lookAt = t.center.clone();
        t.yawDeg = 0;
        t.pitchDeg = 0;
        t.name = nextName(model, "Figure 8");
        break;
      }
      default: {  // fixed
        t.position = new double[]{
            r4(c[0] + Math.max(s[0] * 0.25, 0.4)), y, r4(c[2])};
        double dx = c[0] - t.position[0];
        double dz = c[2] - t.position[2];
        t.yawDeg = r4(Math.atan2(-dx, -dz) / Math.PI * 180.0);
        t.pitchDeg = 0;
        t.yawSpeedDegS = 3;
        t.pitchSpeedDegS = 0;
        t.yawBounds = false;
        t.yawMinDeg = -45;
        t.yawMaxDeg = 45;
        t.pitchBounds = false;
        t.pitchMinDeg = -10;
        t.pitchMaxDeg = 10;
        t.loopMode = LOOP_PINGPONG;
        t.lookMode = null;
        t.name = nextName(model, "Fixed");
        break;
      }
    }
    return t;
  }

  /** nextName(): "Line 1", "Line 2", ... — the first unused name */
  static String nextName(Model model, String base) {
    if (model == null) {
      return base + " 1";
    }
    int n = 1;
    while (true) {
      String candidate = base + ' ' + n;
      boolean taken = false;
      for (Track t : model.tracks) {
        if (candidate.equals(t.name)) {
          taken = true;
          break;
        }
      }
      if (!taken) {
        return candidate;
      }
      n++;
    }
  }

  /* ---- ids ---------------------------------------------------------- */

  private static final AtomicLong ID_COUNTER = new AtomicLong(0);

  /** newId(): 't' + base36 time + base36 counter + 4 random base36 chars */
  static String newId() {
    long time = System.currentTimeMillis();
    long ctr = ID_COUNTER.incrementAndGet();
    String rand = Long.toString(
        (long) (Math.random() * 1679616.0), 36);   // 36^4 space
    while (rand.length() < 4) {
      rand = "0" + rand;
    }
    if (rand.length() > 4) {
      rand = rand.substring(rand.length() - 4);
    }
    return "t" + Long.toString(time, 36) + Long.toString(ctr, 36) + rand;
  }

  /** public id generator access (duplicateTrack et al.) */
  public static String newIdPublic() {
    return newId();
  }

  /* ---- validation (the save gate — the v9.6 bridge rules) ---------- */

  /** non-empty reason string when the document must NOT be saved */
  public String validateForSave() {
    if (models.isEmpty()) {
      return "no models";
    }
    for (Model m : models) {
      if (sanitizeFileName(m.file) == null) {
        return "bad model file name: " + m.file;
      }
      if (m.tracks.isEmpty()) {
        return "model " + m.file + " has no tracks";
      }
    }
    return null;
  }

  /**
   * The same basename rule the JNI start() enforces (and Sh1Camdat
   * applies): separators stripped, ""/"."/".."/any ".." rejected — a
   * camdat file name must never escape filesDir/sh1.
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

  /* ---- shared numeric helpers (the JS editor's) -------------------- */

  /**
   * r4(): Math.round(v*10000)/10000 — the editor's export rounding.
   *
   * <p><b>v9.8 fix (Phase H harness finding):</b> the reference's
   * {@code Math.round} operates on JavaScript <i>doubles</i>
   * ({@code floor(x + 0.5)}); Java's {@code Math.round(double)} truncates
   * to {@code long}, clamping everything beyond {@code Long.MAX_VALUE}
   * — which silently garbled every {@code |v| > ~9.2e14} (e.g.
   * {@code r4(1e18) -> 9.223372036854776e14}) and returned
   * {@code Long.MAX_VALUE/10000} garbage for the 1e308-class adversarial
   * coordinates. The JS editor itself corrupts there instead
   * ({@code Math.round(Infinity) -> Infinity -> JSON.stringify ->
   * null} — data loss on reload). This port now implements the reference's
   * exact double semantics: {@code floor(scaled + 0.5)} — bit-identical to
   * the JS editor for the entire sane camdat domain ({@code |scaled| <
   * 2^52}, where it also equals Java's {@code Math.round}) — and returns
   * {@code v} unchanged in the overflow range (a no-op rounding: the value
   * stays a finite, valid JSON number instead of either the long-clamped
   * garbage or the reference's {@code null}).</p>
   */
  public static double r4(double v) {
    double scaled = v * 10000.0;
    if (Double.isNaN(scaled) || Double.isInfinite(scaled)) {
      return v;
    }
    return Math.floor(scaled + 0.5) / 10000.0;
  }

  static double clamp(double v, double lo, double hi) {
    return Math.min(Math.max(v, lo), hi);
  }

  static int clampInt(int v, int lo, int hi) {
    return v < lo ? lo : (v > hi ? hi : v);
  }

  static int clampInt(double v, int lo, int hi) {
    return clampInt(jsToInt32(v), lo, hi);
  }

  /**
   * ECMA-262 ToInt32 (the engine's js_toint32, cpp/sh1_json.c:443-452) — wrap
   * mod 2^32, non-finite -> 0. Java's (int) double cast SATURATES (JLS
   * 5.1.3) where JS `| 0` WRAPS, so an imported huge value round-tripped
   * to the clamp bound where the web editor writes the wrapped value.
   */
  static int jsToInt32(double d) {
    if (!isFinite(d)) {   // the class's own minSdk-23-safe Double.isFinite
      return 0;
    }
    double t = d >= 0 ? Math.floor(d) : Math.ceil(d);   /* trunc */
    if (t >= -2147483648.0 && t <= 2147483647.0) {
      return (int) t;
    }
    t = t % 4294967296.0;
    if (t < 0) {
      t += 4294967296.0;
    }
    if (t >= 2147483648.0) {
      t -= 4294967296.0;
    }
    return (int) t;
  }

  static double dist3(double[] a, double[] b) {
    double dx = b[0] - a[0];
    double dy = b[1] - a[1];
    double dz = b[2] - a[2];
    return Math.sqrt(dx * dx + dy * dy + dz * dz);
  }

  /**
   * vec3(v, def) — the ELEMENT-WISE jvec3 rule (the JS twin,
   * camtrack.html:8536-8546, mirrors the C, sh1_json.c:486-493): ANY
   * array with >= 3 elements is accepted and read element-wise —
   * finite number -> itself, true -> 1, anything else (string / false /
   * null / array / object) -> 0, exactly the C's calloc'd JValue.num
   * (sh1_json.c:26-34, :267). The old all-or-nothing rule defaulted
   * the WHOLE vector when any element was not a finite Double (e.g.
   * end: [5,"x",7] -> JS/C [5,0,7] vs the old Java default); def now
   * applies only when the value is not a >=3-element array.
   *
   * <p><b>W223 (W87-H): a NON-FINITE element falls to the junk slot 0.</b>
   * Both references gate element-wise on finiteness — the JS twin's
   * {@code el} (camtrack.html:8542, {@code (typeof x === 'number' &&
   * isFinite(x)) ? x : (x === true ? 1 : 0)}) and the C's jvec3fin
   * (sh1_camdat.c:276-285, the {@code JV_NUM && isfinite(num) || JV_BOOL}
   * element gate). The old Java rule kept a parsed ±Infinity (the JSON
   * {@code 1e999} a hostile/hand-edited camdat carries) verbatim: start
   * [1e999,0,0] -> [Infinity,0,0] vs both references' [0,0,0] — and
   * serialize() then exported {@code null} (r4(Infinity) ->
   * JSON.stringify semantics) where both references write 0.</p>
   */
  static double[] vec3(Object v, double[] def) {
    List<Object> arr = CamtrackJson.asArr(v);
    if (arr == null || arr.size() < 3) {
      return def;
    }
    return new double[]{jvec3El(arr.get(0)), jvec3El(arr.get(1)),
        jvec3El(arr.get(2))};
  }

  /** the element rule (the W87-H law, both references): finite number ->
   *  itself, true -> 1, everything else (string / false / null / array /
   *  object / the non-finite ±Infinity doubles) -> 0 — camtrack.html:8542
   *  el(), sh1_camdat.c:276-285 jvec3fin */
  private static double jvec3El(Object o) {
    if (o instanceof Double) {
      double d = (Double) o;
      return isFinite(d) ? d : 0;
    }
    return Boolean.TRUE.equals(o) ? 1 : 0;
  }

  static double[] vec3Or(Object v, double[] def) {
    double[] r = vec3(v, def);
    return r != null ? r : def;
  }

  /** a strict finite JSON number element (the JS `typeof x === 'number'
   *  && isFinite(x)` gate — isNum alone also admits ±Infinity doubles) */
  private static boolean isNumFinite(Object o) {
    return o instanceof Double && isFinite((Double) o);
  }

  /** Double.isFinite is API 24+ — inline the minSdk-23-safe check */
  static boolean isFinite(double d) {
    return !Double.isNaN(d) && !Double.isInfinite(d);
  }

  /* W223 (the W87-H "B-B4 doctrine's completion" — the fin() twin):
   * a NON-FINITE counts as ABSENT (the field's own default), exactly
   * the JS editor's fin(v, def) (camtrack.html:8496, `typeof v ===
   * 'number' && isFinite(v) ? v : def`) and the C's jnumfin
   * (sh1_camdat.c:269-272, `JV_NUM && isfinite(num)`). The plain jnum
   * keep is correct ONLY for the two-sided-clamped fields (fovDeg
   * 5..140, lazyRateDegS 1..720, turns 0.05..20 — and lanes' round-
   * then-clamp 2..64), whose clamps tame ±Infinity identically on all
   * three sides; every Math.max(x, floor)-only measurement field and
   * every bare passthrough (yaw/pitch Degs, startAngleDeg, the arc/
   * yaw/pitch Min/MaxDeg pairs) leaked a parsed ±Infinity (JSON 1e999
   * -> Double.POSITIVE_INFINITY, the strtod->inf the C mini parser
   * also yields) into the model and the export (r4(Infinity) ->
   * formatNumber -> JSON null), where both references write the field
   * default. */
  static double jnumfin(Map<String, Object> raw, String key, double def) {
    Object v = CamtrackJson.jget(raw, key);
    return v instanceof Double && isFinite((Double) v) ? (Double) v : def;
  }

  /** pick(v, list, def) — the JS pick() over a string domain */
  static String pick(String v, String[] domain, String def) {
    if (v != null) {
      for (String d : domain) {
        if (d.equals(v)) {
          return v;
        }
      }
    }
    return def;
  }

  private static String pickLook(Map<String, Object> raw, String type) {
    String rawLook = CamtrackJson.jstr(raw, "lookMode", null);
    return pick(rawLook, Track.lookModesFor(type), Track.defaultLookMode(type));
  }

  /**
   * The bounds-flag reconstruction rule: min != null AND max != null AND
   * fin(max, 1) > fin(min, 0) — used for arc / yaw / pitch bounds. W223:
   * the fin() twin of the JS rule (camtrack.html:8608/:8755/:8757) — a
   * non-finite min/max falls to the 0/1 gate defaults, never leaks
   * ±Infinity into the comparison (arcMinDeg 1e999 + arcMaxDeg 5 is
   * BOUNDED (fin(5,1) > fin(1e999,0)) with the -90 default, exactly
   * like both references).
   */
  private static boolean boundsRule(
      Map<String, Object> raw, String minKey, String maxKey) {
    Object mn = CamtrackJson.jget(raw, minKey);
    Object mx = CamtrackJson.jget(raw, maxKey);
    if (mn == null || mx == null) {
      return false;
    }
    double mnv = isNumFinite(mn) ? (Double) mn : 0;
    double mxv = isNumFinite(mx) ? (Double) mx : 1;
    return mxv > mnv;
  }

  /**
   * The strict-number optional-clamp rule (weatherTarget/envDay/envNight):
   * present AND a finite number → clamped int; anything else → null.
   * (V53: weatherTarget clamps -1..8 — see sanitizeTrack.)
   */
  private static Integer optionalClamp(
      Map<String, Object> raw, String key, int lo, int hi) {
    Object v = CamtrackJson.jget(raw, key);
    if (v instanceof Double && isFinite((Double) v)) {
      return clampInt((Double) v, lo, hi);
    }
    return null;
  }

  private static List<Object> vec3List(double[] a) {
    List<Object> out = new ArrayList<>(3);
    out.add(r4(a[0]));
    out.add(r4(a[1]));
    out.add(r4(a[2]));
    return out;
  }

  private static String isoNow() {
    /* new Date().toISOString() — millisecond precision, Z suffix; plain
     * java.text (minSdk 23: no java.time without desugaring) */
    java.text.SimpleDateFormat fmt = new java.text.SimpleDateFormat(
        "yyyy-MM-dd'T'HH:mm:ss.SSS'Z'", java.util.Locale.ROOT);
    fmt.setTimeZone(java.util.TimeZone.getTimeZone("UTC"));
    return fmt.format(new java.util.Date());
  }
}
