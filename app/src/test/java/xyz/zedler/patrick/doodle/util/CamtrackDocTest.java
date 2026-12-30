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

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.List;
import org.junit.Assert;
import org.junit.Test;

/**
 * v9.7 (Phase I): the JSON parse/serialize lossless round-trip proofs for
 * the native Camtrack editor's data core — NO data loss, NO schema
 * corruption for v13 camdats. The test resources carry the SHIPPED
 * camdat_v13.json (the reference editor's own output; md5
 * 4500968d20f128d5294db3e3b87c6a6b — regenerated with the W89-f
 * per-track lensFlare doc paragraphs; was 3956260e2d39fabe7c66cfa0f037e8ea).
 */
public class CamtrackDocTest {

  private static final String SHIPPED = readResource("/camdat_v13.json");

  private static String readResource(String name) {
    try (InputStream in = CamtrackDocTest.class.getResourceAsStream(name)) {
      Assert.assertNotNull("test resource " + name + " missing", in);
      ByteArrayOutputStream bos = new ByteArrayOutputStream();
      byte[] buf = new byte[4096];
      int n;
      while ((n = in.read(buf)) > 0) {
        bos.write(buf, 0, n);
      }
      return new String(bos.toByteArray(), StandardCharsets.UTF_8);
    } catch (Exception e) {
      throw new RuntimeException(e);
    }
  }

  /* ------------------------------------------------------------------ */
  /* the lossless round-trip proofs                                       */

  @Test
  public void parseSerializeFixedPoint() {
    // serialize(parse(serialize(parse(x)))) == serialize(parse(x)):
    // the editor's save of its own save is a byte-stable fixed point
    CamtrackDoc doc = CamtrackDoc.parse(SHIPPED);
    String once = doc.serialize();
    CamtrackDoc again = CamtrackDoc.parse(once);
    String twice = again.serialize();
    Assert.assertEquals(once, twice);
  }

  @Test
  public void semanticRoundTripNoDataLoss() {
    CamtrackDoc original = CamtrackDoc.parse(SHIPPED);
    CamtrackDoc roundTripped = CamtrackDoc.parse(original.serialize());
    Assert.assertEquals(1, original.models.size());
    Assert.assertEquals(1, roundTripped.models.size());
    CamtrackDoc.Model a = original.models.get(0);
    CamtrackDoc.Model b = roundTripped.models.get(0);
    Assert.assertEquals(a.file, b.file);
    Assert.assertEquals(a.addedAt, b.addedAt);
    Assert.assertArrayEquals(a.boundsMin, b.boundsMin, 0);
    Assert.assertArrayEquals(a.boundsMax, b.boundsMax, 0);
    Assert.assertEquals(a.fogon, b.fogon);
    Assert.assertEquals(a.nighton, b.nighton);
    Assert.assertEquals(a.flashlighton, b.flashlighton);
    Assert.assertEquals(2, a.tracks.size());
    Assert.assertEquals(2, b.tracks.size());
    for (int i = 0; i < a.tracks.size(); i++) {
      CamtrackDoc.Track ta = a.tracks.get(i);
      CamtrackDoc.Track tb = b.tracks.get(i);
      Assert.assertEquals(ta.id, tb.id);
      Assert.assertEquals(ta.name, tb.name);
      Assert.assertEquals(ta.type, tb.type);
      Assert.assertEquals(ta.enabled, tb.enabled);
      Assert.assertEquals(ta.fovDeg, tb.fovDeg, 0);
      Assert.assertEquals(ta.loopMode, tb.loopMode);
      Assert.assertEquals(ta.lookMode, tb.lookMode);
      Assert.assertEquals(ta.weatherTarget, tb.weatherTarget);
      Assert.assertEquals(ta.lensFlare, tb.lensFlare);
      Assert.assertEquals(ta.envDay, tb.envDay);
      Assert.assertEquals(ta.envNight, tb.envNight);
      Assert.assertEquals(ta.speedMS, tb.speedMS, 0);
      Assert.assertArrayEquals(ta.start, tb.start, 0);
      Assert.assertArrayEquals(ta.end, tb.end, 0);
      if (ta.lookAt != null) {
        Assert.assertArrayEquals(ta.lookAt, tb.lookAt, 0);
      }
    }
    // the model env: every authored field survives
    Assert.assertNotNull(a.env);
    Assert.assertNotNull(b.env);
    Assert.assertEquals(a.env.pair0, b.env.pair0);
    Assert.assertEquals(a.env.pair1, b.env.pair1);
    Assert.assertEquals(a.env.weatherTarget, b.env.weatherTarget);
    Assert.assertEquals(a.env.bootWeather, b.env.bootWeather);
    Assert.assertEquals(a.env.lensFlare, b.env.lensFlare);
    Assert.assertEquals(a.env.flashlightOn, b.env.flashlightOn);
    Assert.assertEquals(a.env.psxWobble, b.env.psxWobble);
    Assert.assertEquals(a.env.dither, b.env.dither);
    Assert.assertEquals(a.env.particles, b.env.particles);
    Assert.assertEquals(a.env.engine, b.env.engine);
    Assert.assertEquals(a.env.dayEnv, b.env.dayEnv);
    Assert.assertEquals(a.env.nightEnv, b.env.nightEnv);
  }

  @Test
  public void byteCompatibleWithReferenceEditor() {
    // The native writer reproduces JSON.stringify(docToJSON(), null, 2):
    // byte-identical to the shipped file EXCEPT the two documented,
    // reference-editor-matching differences:
    //   1) the env key order — the CURRENT v13 editor's sanitizeEnv adds
    //      dayEnv/nightEnv right after pair (the shipped FILE predates it);
    //   2) durationSec recomputes from the ROUNDED coordinates on disk
    //      (the reference editor's own re-save behavior: the authoring-time
    //      unrounded values are not in the file) — 40.9009 -> 40.9008.
    CamtrackDoc doc = CamtrackDoc.parse(SHIPPED);
    String out = doc.serialize();
    // (1) key order: the current editor order, pair then dayEnv/nightEnv
    int pair = out.indexOf("\"pair\": [");
    int dayEnv = out.indexOf("\"dayEnv\":");
    int weather = out.indexOf("\"weatherTarget\": 4");
    Assert.assertTrue(pair >= 0 && dayEnv > pair && weather > dayEnv);
    // (2) durationSec recompute (the only VALUE difference)
    Assert.assertTrue(out.contains("40.9008"));
    Assert.assertFalse(out.contains("40.9009"));
    // everything else byte-equal: compare with the two normalizations
    Assert.assertEquals(canonicalize(SHIPPED), out);
  }

  /** the shipped file with the reference editor's CURRENT key order */
  private static String canonicalize(String shipped) {
    // move dayEnv/nightEnv after the pair block; move the track's
    // weatherTarget before durationSec (the current trackToJSON order)
    String pairBlock = "\"pair\": [\n          1,\n          1\n        ],\n";
    String weatherLine = "\"weatherTarget\": 4,";
    String s = shipped.replace(
        pairBlock + "        " + weatherLine,
        pairBlock + "        \"dayEnv\": 1,\n        \"nightEnv\": 3,\n"
            + "        " + weatherLine);
    // remove the old trailing dayEnv/nightEnv entries
    s = s.replace(",\n        \"dayEnv\": 1,\n        \"nightEnv\": 3\n      },",
        "\n      },");
    s = s.replace(
        "\"durationSec\": 40.9009,\n          \"weatherTarget\": 6",
        "\"weatherTarget\": 6,\n          \"durationSec\": 40.9008");
    // the shipped FILE carries a trailing newline (the download-writer's
    // convention); JSON.stringify itself emits none — normalize it away
    return s.stripTrailing();
  }

  /* ------------------------------------------------------------------ */
  /* the number formatter (ECMAScript parity)                            */

  @Test
  public void jsNumberFormatting() {
    Assert.assertEquals("60", CamtrackJson.formatNumber(60.0));
    Assert.assertEquals("-274", CamtrackJson.formatNumber(-274.0));
    Assert.assertEquals("1.7012", CamtrackJson.formatNumber(1.7012));
    Assert.assertEquals("110.9005", CamtrackJson.formatNumber(110.9005));
    Assert.assertEquals("0.0001", CamtrackJson.formatNumber(0.0001));
    Assert.assertEquals("78.46393585205078",
        CamtrackJson.formatNumber(78.46393585205078));
    Assert.assertEquals("-239.9765625",
        CamtrackJson.formatNumber(-239.9765625));
    Assert.assertEquals("0", CamtrackJson.formatNumber(0.0));
    Assert.assertEquals("null", CamtrackJson.formatNumber(Double.NaN));
    Assert.assertEquals("null", CamtrackJson.formatNumber(
        Double.POSITIVE_INFINITY));
  }

  /* ------------------------------------------------------------------ */
  /* clamps + presence rules (the engine parse spec)                     */

  @Test
  public void strictNumberClamps() {
    String json = "{\"models\":[{\"file\":\"a.glb\",\"tracks\":[{"
        + "\"type\":\"line\",\"weatherTarget\":99,\"envDay\":-5,"
        + "\"envNight\":33,"
        + "\"start\":[0,1,0],\"end\":[1,1,0],\"speedMS\":2,"
        + "\"lookMode\":\"path\"}]}]}";
    CamtrackDoc doc = CamtrackDoc.parse(json);
    CamtrackDoc.Track tr = doc.models.get(0).tracks.get(0);
    Assert.assertEquals(Integer.valueOf(8), tr.weatherTarget);   // clamp -1..8 (V53 F2: -1 = un-authored)
    Assert.assertEquals(Integer.valueOf(0), tr.envDay);          // clamp 0..20
    Assert.assertEquals(Integer.valueOf(20), tr.envNight);       // clamp 0..20
    // serialization re-emits the CLAMPED values (sanitizeEnv semantics)
    String out = doc.serialize();
    Assert.assertTrue(out.contains("\"weatherTarget\": 8"));
    Assert.assertTrue(out.contains("\"envDay\": 0"));
    Assert.assertTrue(out.contains("\"envNight\": 20"));
  }

  @Test
  public void absentOptionalFieldsOmitted() {
    // no weatherTarget/envDay/envNight -> the fields are ABSENT (inherit)
    String json = "{\"models\":[{\"file\":\"a.glb\",\"tracks\":[{"
        + "\"type\":\"line\",\"start\":[0,1,0],\"end\":[1,1,0],"
        + "\"speedMS\":2,\"lookMode\":\"path\"}]}]}";
    CamtrackDoc doc = CamtrackDoc.parse(json);
    CamtrackDoc.Track tr = doc.models.get(0).tracks.get(0);
    Assert.assertNull(tr.weatherTarget);
    Assert.assertNull(tr.envDay);
    Assert.assertNull(tr.envNight);
    String out = doc.serialize();
    // NOTE: the format DOC_STRING mentions the field NAMES — assert on
    // the serialized FIELD pattern ("weatherTarget":) instead of the word
    Assert.assertFalse(out.contains("\"weatherTarget\":"));
    Assert.assertFalse(out.contains("\"envDay\":"));
    Assert.assertFalse(out.contains("\"envNight\":"));
    Assert.assertFalse(out.contains("\"lensFlare\":"));
  }

  @Test
  public void perTrackLensFlareClampsRoundTrip() {
    // W89-f: the per-track lens flare — the optionalClamp 0..5 parse (the
    // env-level field's domain), the hostile clamps, the strict-number
    // drop, the absent-omitted export, and the parse(serialize(x))
    // round-trip — the twins' mirror of the PoC's JS/C sanitizer pair.
    String json = "{\"models\":[{\"file\":\"a.glb\",\"tracks\":["
        + "{\"type\":\"line\",\"start\":[0,1,0],\"end\":[1,1,0],\"speedMS\":2,\"lookMode\":\"path\",\"lensFlare\":99},"
        + "{\"type\":\"line\",\"start\":[0,1,0],\"end\":[1,1,0],\"speedMS\":2,\"lookMode\":\"path\",\"lensFlare\":-3},"
        + "{\"type\":\"line\",\"start\":[0,1,0],\"end\":[1,1,0],\"speedMS\":2,\"lookMode\":\"path\",\"lensFlare\":\"3\"},"
        + "{\"type\":\"line\",\"start\":[0,1,0],\"end\":[1,1,0],\"speedMS\":2,\"lookMode\":\"path\",\"lensFlare\":null},"
        + "{\"type\":\"line\",\"start\":[0,1,0],\"end\":[1,1,0],\"speedMS\":2,\"lookMode\":\"path\"},"
        + "{\"type\":\"line\",\"start\":[0,1,0],\"end\":[1,1,0],\"speedMS\":2,\"lookMode\":\"path\",\"lensFlare\":4}"
        + "]}]}";
    CamtrackDoc doc = CamtrackDoc.parse(json);
    List<CamtrackDoc.Track> ts = doc.models.get(0).tracks;
    Assert.assertEquals(6, ts.size());
    Assert.assertEquals(Integer.valueOf(5), ts.get(0).lensFlare);   // 99 -> 5
    Assert.assertEquals(Integer.valueOf(0), ts.get(1).lensFlare);   // -3 -> 0
    Assert.assertNull(ts.get(2).lensFlare);                          // "3" -> dropped
    Assert.assertNull(ts.get(3).lensFlare);                          // null -> dropped
    Assert.assertNull(ts.get(4).lensFlare);                          // absent -> dropped
    Assert.assertEquals(Integer.valueOf(4), ts.get(5).lensFlare);   // 4 kept
    // the export emits ONLY the authored ones, clamped (the fixed-point
    // round-trip keeps them verbatim)
    String out = doc.serialize();
    Assert.assertTrue(out.contains("\"lensFlare\": 5"));
    Assert.assertTrue(out.contains("\"lensFlare\": 0"));
    Assert.assertTrue(out.contains("\"lensFlare\": 4"));
    // exactly three lensFlare keys (5 + 0 + 4): the dropped ones stay out
    Assert.assertEquals(3, out.split("\"lensFlare\":", -1).length - 1);
    // parse(serialize(x)) keeps every verdict (the lossless round-trip)
    CamtrackDoc again = CamtrackDoc.parse(out);
    List<CamtrackDoc.Track> tb = again.models.get(0).tracks;
    Assert.assertEquals(Integer.valueOf(5), tb.get(0).lensFlare);
    Assert.assertEquals(Integer.valueOf(0), tb.get(1).lensFlare);
    Assert.assertNull(tb.get(2).lensFlare);
    Assert.assertNull(tb.get(3).lensFlare);
    Assert.assertNull(tb.get(4).lensFlare);
    Assert.assertEquals(Integer.valueOf(4), tb.get(5).lensFlare);
    Assert.assertEquals(out, again.serialize());
  }

  @Test
  public void envClampsAndKeyOrder() {
    String json = "{\"models\":[{\"file\":\"a.glb\","
        + "\"env\":{\"pair\":[99,-7],\"weatherTarget\":42,"
        + "\"bootWeather\":99,\"lensFlare\":-3,"
        + "\"dayEnv\":77,\"nightEnv\":-1},"
        + "\"tracks\":[{\"type\":\"line\",\"start\":[0,1,0],"
        + "\"end\":[1,1,0],\"speedMS\":2,\"lookMode\":\"path\"}]}]}";
    CamtrackDoc doc = CamtrackDoc.parse(json);
    CamtrackDoc.Env env = doc.models.get(0).env;
    Assert.assertEquals(Integer.valueOf(20), env.pair0);
    Assert.assertEquals(Integer.valueOf(0), env.pair1);
    Assert.assertEquals(Integer.valueOf(8), env.weatherTarget);
    Assert.assertEquals(Integer.valueOf(6), env.bootWeather);
    Assert.assertEquals(Integer.valueOf(0), env.lensFlare);
    Assert.assertEquals(Integer.valueOf(20), env.dayEnv);
    Assert.assertEquals(Integer.valueOf(0), env.nightEnv);
    // the export key order: pair, dayEnv, nightEnv, weatherTarget, ...
    String out = doc.serialize();
    int pair = out.indexOf("\"pair\": [");
    int dayEnv = out.indexOf("\"dayEnv\": 20");
    int nightEnv = out.indexOf("\"nightEnv\": 0");
    int weather = out.indexOf("\"weatherTarget\": 8");
    int boot = out.indexOf("\"bootWeather\": 6");
    Assert.assertTrue(pair < dayEnv);
    Assert.assertTrue(dayEnv < nightEnv);
    Assert.assertTrue(nightEnv < weather);
    Assert.assertTrue(weather < boot);
  }

  @Test
  public void invalidTracksDropped() {
    // unknown type + a 1-point curve are DROPPED (the engine skip rule)
    String json = "{\"models\":[{\"file\":\"a.glb\",\"tracks\":["
        + "{\"type\":\"wormhole\",\"start\":[0,1,0]},"
        + "{\"type\":\"curve\",\"points\":[[0,1,0]],\"speedMS\":1},"
        + "{\"type\":\"line\",\"start\":[0,1,0],\"end\":[1,1,0],"
        + "\"speedMS\":2,\"lookMode\":\"path\"}]}]}";
    CamtrackDoc doc = CamtrackDoc.parse(json);
    Assert.assertEquals(1, doc.models.get(0).tracks.size());
    Assert.assertEquals(2, doc.droppedTracks);
    // the surviving track is engine-valid and index 0 (the --track N rule)
    Assert.assertTrue(doc.models.get(0).tracks.get(0).engineValid());
  }

  @Test
  public void boundsFlagReconstruction() {
    // arcBounds/yawBounds RECONSTRUCT from min/max pairs (never serialized)
    String json = "{\"models\":[{\"file\":\"a.glb\",\"tracks\":["
        + "{\"type\":\"circle\",\"center\":[0,1,0],\"radiusX\":2,"
        + "\"speedDegS\":6,\"lookMode\":\"center\","
        + "\"arcMinDeg\":-90,\"arcMaxDeg\":90}]}]}";
    CamtrackDoc doc = CamtrackDoc.parse(json);
    CamtrackDoc.Track tr = doc.models.get(0).tracks.get(0);
    Assert.assertTrue(tr.arcBounds);
    String out = doc.serialize();
    Assert.assertFalse(out.contains("arcBounds"));
    Assert.assertTrue(out.contains("\"arcMinDeg\": -90"));
    Assert.assertTrue(out.contains("\"arcMaxDeg\": 90"));
    // min > max -> NOT bounded (the reconstruction rule)
    String json2 = json.replace("\"arcMaxDeg\":90", "\"arcMaxDeg\":-120");
    CamtrackDoc doc2 = CamtrackDoc.parse(json2);
    Assert.assertFalse(doc2.models.get(0).tracks.get(0).arcBounds);
  }

  @Test
  public void fileNameSanitization() {
    Assert.assertEquals("room.glb", CamtrackDoc.sanitizeFileName("room.glb"));
    Assert.assertNull(CamtrackDoc.sanitizeFileName(""));
    Assert.assertNull(CamtrackDoc.sanitizeFileName(null));
    Assert.assertNull(CamtrackDoc.sanitizeFileName(".."));
    Assert.assertNull(CamtrackDoc.sanitizeFileName("a..b.glb"));
    // path-y names reduce to the plain BASENAME (the Sh1Camdat rule —
    // traversal is neutralized by stripping the directories)
    Assert.assertEquals("passwd", CamtrackDoc.sanitizeFileName("/etc/passwd"));
    Assert.assertEquals("evil.glb", CamtrackDoc.sanitizeFileName("..\\evil.glb"));
  }

  @Test
  public void validationGate() {
    CamtrackDoc empty = CamtrackDoc.blank();
    Assert.assertNotNull(empty.validateForSave());   // "no models"
    CamtrackDoc doc = CamtrackDoc.parse(SHIPPED);
    Assert.assertNull(doc.validateForSave());        // the shipped doc saves
  }

  /* ------------------------------------------------------------------ */
  /* makeTrack defaults + cycleDuration                                  */

  @Test
  public void makeTrackDefaults() {
    CamtrackDoc doc = CamtrackDoc.parse(SHIPPED);
    CamtrackDoc.Model model = doc.models.get(0);
    CamtrackDoc.Track line = CamtrackDoc.makeTrack(
        CamtrackDoc.TYPE_LINE, model);
    Assert.assertEquals(CamtrackDoc.TYPE_LINE, line.type);
    Assert.assertTrue(line.enabled);
    Assert.assertEquals(60, line.fovDeg, 0);
    Assert.assertEquals(CamtrackDoc.LOOP_PINGPONG, line.loopMode);
    Assert.assertEquals(CamtrackDoc.LOOK_PATH, line.lookMode);
    Assert.assertEquals(25, line.lazyRateDegS, 0);
    Assert.assertNull(line.weatherTarget);
    // the model already has "Line 1" and "Line 2" — nextName gives 3
    Assert.assertEquals("Line 3", line.name);
    // the line straddles the model bounds center (start = center - dx,
    // end = center + dx with dx = max(sizeX*0.3, 0.5)); r4 rounding of the
    // two endpoints moves the midpoint by at most one rounding step
    double centerX = (line.start[0] + line.end[0]) / 2.0;
    Assert.assertEquals(-256.98828125, centerX, 1e-3);
    // the model has two "Line" tracks already; the next is Line 3
    CamtrackDoc.Track another = CamtrackDoc.makeTrack(
        CamtrackDoc.TYPE_LINE, model);
    Assert.assertNotEquals(another.id, line.id);
  }

  @Test
  public void cycleDurationFormulas() {
    CamtrackDoc doc = CamtrackDoc.parse(SHIPPED);
    CamtrackDoc.Track line2 = doc.models.get(0).tracks.get(1);
    // Line 2: |end-start| / speed * 2 (pingPong) = 40.900826...
    Assert.assertEquals(40.90082621203456,
        CamtrackMath.cycleDuration(line2), 1e-9);
    CamtrackDoc.Track line1 = doc.models.get(0).tracks.get(0);
    Assert.assertEquals(29.6176, CamtrackDoc.r4(
        CamtrackMath.cycleDuration(line1)), 1e-9);
    // circle loop = 360 / speedDegS; pingPong doubles; once = infinite
    CamtrackDoc.Track circle = CamtrackDoc.makeTrack(
        CamtrackDoc.TYPE_CIRCLE, doc.models.get(0));
    circle.loopMode = CamtrackDoc.LOOP_LOOP;
    Assert.assertEquals(60, CamtrackMath.cycleDuration(circle), 1e-9);
    circle.loopMode = CamtrackDoc.LOOP_PINGPONG;
    // the reference v13 cycleDuration: an UNBOUNDED circle does NOT double
    // for pingPong (only the bounded arc does) — ported verbatim
    Assert.assertEquals(60, CamtrackMath.cycleDuration(circle), 1e-9);
    circle.loopMode = CamtrackDoc.LOOP_ONCE;
    Assert.assertEquals(Double.POSITIVE_INFINITY,
        CamtrackMath.cycleDuration(circle), 0);
    // a bounded arc: pingPong doubles the span walk
    circle.arcBounds = true;
    circle.arcMinDeg = -90;
    circle.arcMaxDeg = 90;
    circle.loopMode = CamtrackDoc.LOOP_LOOP;
    Assert.assertEquals(30, CamtrackMath.cycleDuration(circle), 1e-9);
    circle.loopMode = CamtrackDoc.LOOP_PINGPONG;
    Assert.assertEquals(60, CamtrackMath.cycleDuration(circle), 1e-9);
  }

  /* ------------------------------------------------------------------ */
  /* the JSON core                                                        */

  @Test
  public void jsonParserStrictness() {
    // valid JSON parses to the typed value tree
    Object arr = CamtrackJson.parse("[1.5, \"s\", true, null]");
    Assert.assertTrue(CamtrackJson.isArr(arr));
    List<Object> list = CamtrackJson.asArr(arr);
    Assert.assertEquals(Double.valueOf(1.5), list.get(0));
    Assert.assertEquals("s", list.get(1));
    Assert.assertEquals(Boolean.TRUE, list.get(2));
    Assert.assertNull(list.get(3));
    // malformed input throws
    try {
      CamtrackJson.parse("{");
      Assert.fail("expected ParseException");
    } catch (CamtrackJson.ParseException expected) {
    }
    try {
      CamtrackJson.parse("[1,]");
      Assert.fail("expected ParseException");
    } catch (CamtrackJson.ParseException expected) {
    }
    try {
      CamtrackJson.parse("nul");
      Assert.fail("expected ParseException");
    } catch (CamtrackJson.ParseException expected) {
    }
  }

  @Test
  public void jsonWriterFormatting() {
    // 2-space indent, insertion order, JS quoting — JSON.stringify parity
    java.util.Map<String, Object> obj = new java.util.LinkedHashMap<>();
    obj.put("a", 1.0);
    List<Object> arr = new java.util.ArrayList<>();
    arr.add(2.5);
    arr.add("x\"y");
    obj.put("b", arr);
    String out = CamtrackJson.write(obj);
    String expected = "{\n  \"a\": 1,\n  \"b\": [\n    2.5,\n    \"x\\\"y\"\n  ]\n}";
    Assert.assertEquals(expected, out);
    // empty containers
    Assert.assertEquals("{}", CamtrackJson.write(
        new java.util.LinkedHashMap<String, Object>()));
    Assert.assertEquals("[]", CamtrackJson.write(
        new java.util.ArrayList<Object>()));
  }

  @Test
  public void duplicateKeysLastWins() {
    // JS JSON.parse semantics: the LAST duplicate key wins
    Object v = CamtrackJson.parse("{\"k\": 1, \"k\": 2}");
    @SuppressWarnings("unchecked")
    java.util.Map<String, Object> m = (java.util.Map<String, Object>) v;
    Assert.assertEquals(Double.valueOf(2), m.get("k"));
  }

  /* ------------------------------------------------------------------ */
  /* V45 (G4-F2 / H1-F3, the W146-V follow-up): duplicate-key REFUSAL at  */
  /* import — the reference editor's law mirrored (camtrack.html           */
  /* importCamdatText: jsonDuplicateKey refuses naming the key). The low-  */
  /* level parser keeps JS LAST-wins (the test above — unchanged); the    */
  /* IMPORT refuses the file instead of silently previewing the wrong     */
  /* parse (the C engine reads the FIRST occurrence: the member loop
  /* sh1_json.c:208-234, jpush :48-61, jget :353-359).                                                    */

  @Test
  public void duplicateKeyScannerBasics() {
    // no duplicates
    Assert.assertNull(CamtrackJson.duplicateKey(
        "{\"a\": 1, \"b\": {\"a\": 2}}"));           // sibling scopes
    Assert.assertNull(CamtrackJson.duplicateKey(
        "{\"a\": 1, \"arr\": [{\"a\": 1}, {\"a\": 2}]}"));
    // value strings that follow a comma/brace are NOT keys
    Assert.assertNull(CamtrackJson.duplicateKey(
        "{\"a\": \"x\", \"b\": \"a\"}"));
    // the SAME key twice in ONE scope -> named
    Assert.assertEquals("type", CamtrackJson.duplicateKey(
        "{\"type\": \"fixed\", \"type\": \"line\"}"));
    // inner scope duplicate
    Assert.assertEquals("k", CamtrackJson.duplicateKey(
        "{\"a\": 1, \"b\": {\"k\": 1, \"k\": 2}}"));
    // ws between the string and ':' (any amount) — still a key
    Assert.assertEquals("k", CamtrackJson.duplicateKey(
        "{\"k\"  \t\r\n : 1, \"k\": 2}"));
    // a string NOT followed by ':' is a value — no false duplicate
    Assert.assertNull(CamtrackJson.duplicateKey(
        "{\"a\": \"b:c\"}"));
  }

  @Test
  public void duplicateKeyScannerDecodesEscapes() {
    // the W2-E F2 hostile case: the backslash-u0065 escape decodes BEFORE
    // comparing — a key spelled s-p-backslash-u-0-0-6-5-e-d-M-S IS the same
    // key as "speedMS"
    Assert.assertEquals("speedMS", CamtrackJson.duplicateKey(
        "{\"speedMS\": 10, \"sp\\u0065edMS\": 20}"));
    // classic escapes decode too: the ESCAPED "a\n" and the RAW-newline
    // key "a⏎" are the SAME key after decoding
    Assert.assertEquals("a\n", CamtrackJson.duplicateKey(
        "{\"a\\n\": 1, \"a\n\": 2}"));
    // distinct escapes stay distinct
    Assert.assertNull(CamtrackJson.duplicateKey(
        "{\"a\\tb\": 1, \"a b\": 2}"));
  }

  @Test
  public void camdatImportRefusesDuplicateKeys() {
    // a hand-edited camdat with a duplicated key: the import is REFUSED
    // (ParseException naming the key), not silently last-wins-parsed
    String hostile = "{\"generatedBy\": \"camtrack\", \"models\": ["
        + "{\"file\": \"THRF9FD.glb\", \"tracks\": ["
        + "{\"id\": \"t1\", \"type\": \"fixed\", \"type\": \"line\"}"
        + "]}]}";
    try {
      CamtrackDoc.parse(hostile);
      Assert.fail("expected the V45 dup-key refusal");
    } catch (CamtrackJson.ParseException e) {
      Assert.assertTrue("names the key: " + e.getMessage(),
          e.getMessage().contains("\"type\""));
      Assert.assertTrue("names the law: " + e.getMessage(),
          e.getMessage().contains("FIRST"));
    }
    // the refusal fires BEFORE the syntax error (the reference order:
    // the dup scan precedes JSON.parse in importCamdatText)
    try {
      CamtrackDoc.parse("{\"a\": 1, \"a\": 2, TRAILING-GARBAGE");
      Assert.fail("expected the V45 dup-key refusal");
    } catch (CamtrackJson.ParseException e) {
      Assert.assertTrue(e.getMessage().contains("Duplicate JSON key"));
    }
    // the shipped camdat (the editor writer's own output) carries no
    // duplicates: it parses unchanged through the scan
    CamtrackDoc doc = CamtrackDoc.parse(SHIPPED);
    Assert.assertFalse(doc.models.isEmpty());
  }

  /* ------------------------------------------------------------------ */
  /* the legacy flag derivation (writeEnvToModelLive port)               */

  @Test
  public void legacyFlagDerivation() {
    CamtrackDoc doc = CamtrackDoc.parse(SHIPPED);
    CamtrackDoc.Model m = doc.models.get(0);
    // the shipped env: pair {1,1} (day street: fog ON, not dark, no flash)
    m.deriveLegacyFlags();
    Assert.assertTrue(m.fogon);        // preset 1 has field_E=1 -> fog on
    Assert.assertFalse(m.nighton);     // preset 1 is not DARKENV
    Assert.assertFalse(m.flashlighton);
    // a night pair {6,x}: fog on + DARKENV
    m.env.pair0 = 6;
    m.env.pair1 = 6;
    m.deriveLegacyFlags();
    Assert.assertTrue(m.fogon);
    Assert.assertTrue(m.nighton);
    // engine-off clears fogon (the derivation's && engine rule)
    m.env.engine = false;
    m.deriveLegacyFlags();
    Assert.assertFalse(m.fogon);
  }

  /* ------------------------------------------------------------------ */
  /* v9.8 (Phase H): the two harness-discovered extreme-value fixes       */

  @Test
  public void r4ExtremeMagnitudesPreserved() {
    // v9.8 fix: Java's long-based Math.round clamped |v|*10000 beyond
    // Long.MAX_VALUE — r4(1e18) used to return 9.223372036854776e14
    // (garbage). The fixed r4 implements the JS Math.round double
    // semantics: floor(scaled + 0.5), and returns v unchanged in the
    // *10000-overflow range (where the JS reference itself corrupts to
    // null via JSON.stringify(Infinity)).
    Assert.assertEquals(1.0e18, CamtrackDoc.r4(1.0e18), 0.0);
    // NOT 1e21: 1e21*10000 rounds in f64 first — the JS reference returns
    // exactly the same 1.0000000000000001e21 (verified in node: the fixed
    // r4 is bit-identical to the reference for finite scaled values)
    Assert.assertEquals(1.0000000000000001E21, CamtrackDoc.r4(1.0e21), 0.0);
    // the *10000-overflow range: the JS reference returns Infinity here
    // (JSON.stringify -> null = data loss); the fixed port preserves v
    Assert.assertEquals(1.0e308, CamtrackDoc.r4(1.0e308), 0.0);
    Assert.assertEquals(-1.0e308, CamtrackDoc.r4(-1.0e308), 0.0);
    // NaN propagates as NaN (serialize() maps it to null like JSON.stringify)
    Assert.assertTrue(Double.isNaN(CamtrackDoc.r4(Double.NaN)));
    // subnormals collapse to 0 through the 4-decimal rounding
    Assert.assertEquals(0.0, CamtrackDoc.r4(1.0e-320), 0.0);
    // the sane domain is BIT-IDENTICAL to the old behavior (and to JS):
    // r4 = Math.round(v*10000)/10000 for every |v| <= ~9.2e14
    Assert.assertEquals(78.4639, CamtrackDoc.r4(78.46393585205078), 0.0);
    Assert.assertEquals(40.9008, CamtrackDoc.r4(40.90082621203456), 0.0);
    Assert.assertEquals(1.7012, CamtrackDoc.r4(1.7012), 0.0);
    Assert.assertEquals(60.0, CamtrackDoc.r4(60), 0.0);
    Assert.assertEquals(0.0, CamtrackDoc.r4(0), 0.0);
    Assert.assertEquals(-0.0, CamtrackDoc.r4(-0.0), 0.0);
    // negative halves round half-up like JS Math.round (floor(x+0.5))
    Assert.assertEquals(0.0, CamtrackDoc.r4(-0.00005), 0.0);
    Assert.assertEquals(-0.0001, CamtrackDoc.r4(-0.00006), 0.0);
    Assert.assertEquals(1.0001, CamtrackDoc.r4(1.00005), 0.0);
  }

  @Test
  public void serializeExtremeCoordinatesStayEngineParseable() {
    // v9.8 fix: |v| >= 1e21 must serialize in the ECMAScript exponential
    // form ("1e+308") — the ECMAScript shape is the reference editor's
    // export format, and a 309-digit plain literal was also hostile to
    // the engine's pre-W120 63-char token buffer (the current scanner,
    // sh1_json.c:283-306, grows unbounded and scans such a literal whole).
    String json = "{\"format\":\"camdat\",\"version\":1,\"models\":[{\"file\":"
        + "\"X.glb\",\"tracks\":[{\"id\":\"t1\",\"name\":\"t\",\"type\":\"line\","
        + "\"enabled\":true,\"fovDeg\":60,\"loopMode\":\"loop\","
        + "\"start\":[1e308,-1e308,0],\"end\":[1e18,-1e18,0],"
        + "\"speedMS\":1,\"lookMode\":\"path\"}]}]}";
    CamtrackDoc doc = CamtrackDoc.parse(json);
    String out = doc.serialize();
    Assert.assertTrue("exponential form expected: " + out,
        out.contains("1e+308") && out.contains("-1e+308"));
    // NO number literal exceeds 63 chars (the engine's pre-W120 token
    // budget — a conservative invariant; the current scanner is unbounded)
    for (String token : out.split("[^0-9eE+.-]")) {
      if (token.matches("-?[0-9][0-9.eE+\\-]*")) {
        Assert.assertTrue("engine-unparseable number token: " + token,
            token.length() <= 63);
      }
    }
    // and the values survive the round trip EXACTLY (lossless, unlike the
    // JS reference which writes null there = data loss on reload)
    CamtrackDoc back = CamtrackDoc.parse(out);
    CamtrackDoc.Track t = back.models.get(0).tracks.get(0);
    Assert.assertEquals(1.0e308, t.start[0], 0.0);
    Assert.assertEquals(-1.0e308, t.start[1], 0.0);
    Assert.assertEquals(0.0, t.start[2], 0.0);
    Assert.assertEquals(1.0e18, t.end[0], 0.0);
  }

  /* ------------------------------------------------------------------ */
  /* V53 (W58 F2): the weatherTarget -1 semantics — "un-authored (boot  */
  /* recipe)". PoC contract: sanitizeEnv camtrack.html:6926-6928,        */
  /* sanitizeTrack :7007-7008, trackToJSON :6879-6881, weatherName(-1)   */
  /* :4553-4562, modelWeather default :4496/:5862-5863; C twins          */
  /* sh1_camdat.c track parse / env parse (W68-a4: the old monolith      */
  /* fog_poc.c :3609-3618 / :3865-3876 refs went stale with the W66/W67  */
  /* core separation — the parse now physically lives in the            */
  /* sh1_camdat.c component; identical in the wallpaper twin). The old  */
  /* 0..8 parse+serial- */
  /* ize clamp coerced an authored -1 to 0 = a spurious D0B18(0)         */
  /* weather-off that clobbered the room's boot recipe at boot.          */

  private static String envDoc(String weatherTargetJson) {
    return "{\"models\":[{\"file\":\"a.glb\","
        + (weatherTargetJson != null ? "\"env\":{" + weatherTargetJson + "}," : "")
        + "\"tracks\":[{\"type\":\"line\",\"start\":[0,1,0],"
        + "\"end\":[1,1,0],\"speedMS\":2,\"lookMode\":\"path\"}]}]}";
  }

  private static String trackDoc(String weatherTargetJson) {
    // a line track WITH its own weatherTarget field
    return "{\"models\":[{\"file\":\"a.glb\",\"tracks\":[{"
        + "\"type\":\"line\"," + weatherTargetJson
        + "\"start\":[0,1,0],\"end\":[1,1,0],\"speedMS\":2,"
        + "\"lookMode\":\"path\"}]}]}";
  }

  @Test
  public void v53AuthoredMinusOneRoundTrips() {
    // env-level: the PoC editor's GLB "use original" export writes
    // weatherTarget: -1 (camtrack.html:7828) — it must survive a
    // Java load+save VERBATIM (pre-fix: parse clamped to 0, serialize
    // wrote "weatherTarget": 0)
    CamtrackDoc doc = CamtrackDoc.parse(envDoc("\"weatherTarget\": -1"));
    Assert.assertEquals(Integer.valueOf(-1), doc.models.get(0).env.weatherTarget);
    String out = doc.serialize();
    Assert.assertTrue("authored -1 must round-trip: " + out,
        out.contains("\"weatherTarget\": -1"));
    Assert.assertFalse("never a spurious 0: " + out,
        out.contains("\"weatherTarget\": 0"));
    CamtrackDoc again = CamtrackDoc.parse(out);
    Assert.assertEquals(Integer.valueOf(-1),
        again.models.get(0).env.weatherTarget);
    // track-level: sanitizeTrack :7007-7008 keeps -1 the same way
    CamtrackDoc tdoc = CamtrackDoc.parse(trackDoc("\"weatherTarget\": -1,"));
    Assert.assertEquals(Integer.valueOf(-1),
        tdoc.models.get(0).tracks.get(0).weatherTarget);
    String tout = tdoc.serialize();
    Assert.assertTrue(tout.contains("\"weatherTarget\": -1"));
    Assert.assertFalse(tout.contains("\"weatherTarget\": 0"));
    CamtrackDoc tagain = CamtrackDoc.parse(tout);
    Assert.assertEquals(Integer.valueOf(-1),
        tagain.models.get(0).tracks.get(0).weatherTarget);
  }

  @Test
  public void v53AbsentFieldIsTheBootRecipeDefault() {
    // absent weatherTarget -> ABSENT at the document level (sanitizeEnv
    // sets the field only when authored; the C env parse leaves
    // cd->envWeatherTarget at its -1 absent default, sh1_camdat.c:410
    // — W68-a4: was cited as fog_poc.c:3732, stale since the W66/W67
    // core separation moved the parse into the sh1_camdat.c component).
    // Two absent shapes: no env block at all, and an env WITHOUT the
    // field — neither may materialize a 0 (or the old Java UI default 2)
    CamtrackDoc doc = CamtrackDoc.parse(envDoc(null));
    Assert.assertNull(doc.models.get(0).env);
    String out = doc.serialize();
    Assert.assertFalse("absent must stay absent (never 0, never 2): " + out,
        out.contains("\"weatherTarget\":"));
    CamtrackDoc envDocNoField = CamtrackDoc.parse(envDoc("\"pair\":[1,1]"));
    Assert.assertNotNull(envDocNoField.models.get(0).env);
    Assert.assertNull(envDocNoField.models.get(0).env.weatherTarget);
    Assert.assertFalse(envDocNoField.serialize().contains("\"weatherTarget\":"));
    // the EDITOR-side absent default: -1 = un-authored (the room's boot
    // recipe persists) — the PoC session default camtrack.html:4496 and
    // the load rule :5862-5863 (absent -> -1). The old Java twin
    // returned 2 ("the SHUI panel's absent default") which the picker
    // then displayed and could author.
    Assert.assertEquals(-1, CamtrackDoc.modelWeatherDefault(null));
    Assert.assertEquals(-1, CamtrackDoc.modelWeatherDefault(
        envDocNoField.models.get(0).env));
    Assert.assertEquals(4, CamtrackDoc.modelWeatherDefault(
        CamtrackDoc.parse(envDoc("\"weatherTarget\": 4")).models.get(0).env));
  }

  @Test
  public void v53BoundaryValuesZeroAndEightStillRoundTrip() {
    // 0 (the EXPLICIT weather-off authoring — a distinct thing from -1)
    // and 8 still clamp+round-trip exactly as before
    for (int w : new int[]{0, 8}) {
      CamtrackDoc doc = CamtrackDoc.parse(envDoc("\"weatherTarget\": " + w));
      Assert.assertEquals(Integer.valueOf(w),
          doc.models.get(0).env.weatherTarget);
      Assert.assertTrue(doc.serialize().contains("\"weatherTarget\": " + w));
      CamtrackDoc tdoc = CamtrackDoc.parse(
          trackDoc("\"weatherTarget\": " + w + ","));
      Assert.assertEquals(Integer.valueOf(w),
          tdoc.models.get(0).tracks.get(0).weatherTarget);
      Assert.assertTrue(tdoc.serialize().contains("\"weatherTarget\": " + w));
    }
  }

  @Test
  public void v53OutOfRangeClampedLikeThePocEditor() {
    // the PoC editor CLAMPS (never rejects): Math.max(-1, Math.min(8,
    // v | 0)) at camtrack.html:6928/:7008 — the same rule as both C
    // twins ("if (v < -1) v = -1; if (v > 8) v = 8;"). -2 -> -1, 9 -> 8.
    CamtrackDoc doc = CamtrackDoc.parse(envDoc("\"weatherTarget\": -2"));
    Assert.assertEquals(Integer.valueOf(-1),
        doc.models.get(0).env.weatherTarget);
    doc = CamtrackDoc.parse(envDoc("\"weatherTarget\": 9"));
    Assert.assertEquals(Integer.valueOf(8),
        doc.models.get(0).env.weatherTarget);
    // `x | 0` truncation toward zero, then clamp (clampInt(double)):
    // -1.5 -> -1, 8.9 -> 8
    doc = CamtrackDoc.parse(envDoc("\"weatherTarget\": -1.5"));
    Assert.assertEquals(Integer.valueOf(-1),
        doc.models.get(0).env.weatherTarget);
    doc = CamtrackDoc.parse(envDoc("\"weatherTarget\": 8.9"));
    Assert.assertEquals(Integer.valueOf(8),
        doc.models.get(0).env.weatherTarget);
    // track-level identical (sanitizeTrack :7007-7008)
    CamtrackDoc tdoc = CamtrackDoc.parse(trackDoc("\"weatherTarget\": -2,"));
    Assert.assertEquals(Integer.valueOf(-1),
        tdoc.models.get(0).tracks.get(0).weatherTarget);
    tdoc = CamtrackDoc.parse(trackDoc("\"weatherTarget\": 9,"));
    Assert.assertEquals(Integer.valueOf(8),
        tdoc.models.get(0).tracks.get(0).weatherTarget);
    // and the clamped values serialize in-range (the export clamp
    // -1..8 is idempotent on parse output)
    Assert.assertTrue(CamtrackDoc.parse(envDoc("\"weatherTarget\": -2"))
        .serialize().contains("\"weatherTarget\": -1"));
    Assert.assertTrue(CamtrackDoc.parse(trackDoc("\"weatherTarget\": 9,"))
        .serialize().contains("\"weatherTarget\": 8"));
  }

  @Test
  public void v70FixCamRoundTripsOnFixedTracksOnly() {
    // v14 (W70): the GAME fixed-camera reference (the index into the
    // booted GLB's SH1X.cameras.fixedAngles — the decomp g_MapOverlayHdr
    // .cameraPaths tables) round-trips on FIXED tracks verbatim; absent
    // stays absent; a non-fixed track drops it (the JS twin's
    // trackToJSON gate, camtrack.html; the engine resolver warns +
    // ignores non-fixed references — camdat_resolve_fixcams)
    CamtrackDoc doc = CamtrackDoc.parse(
        "{\"models\":[{\"file\":\"a.glb\",\"tracks\":[{"
        + "\"type\":\"fixed\",\"name\":\"game cam\",\"fixCam\":1,"
        + "\"position\":[53,4.3,53.2],\"lookMode\":\"point\","
        + "\"lookAt\":[50.18,0.7,52.01],\"fovDeg\":53.1301}]}]}");
    Assert.assertEquals(Integer.valueOf(1),
        doc.models.get(0).tracks.get(0).fixCam);
    String out = doc.serialize();
    Assert.assertTrue("fixCam must round-trip: " + out,
        out.contains("\"fixCam\": 1"));
    CamtrackDoc again = CamtrackDoc.parse(out);
    Assert.assertEquals(Integer.valueOf(1),
        again.models.get(0).tracks.get(0).fixCam);
    // absent stays absent (never a spurious -1/0)
    CamtrackDoc noField = CamtrackDoc.parse(
        "{\"models\":[{\"file\":\"a.glb\",\"tracks\":[{"
        + "\"type\":\"fixed\",\"position\":[0,1,0]}]}]}");
    Assert.assertNull(noField.models.get(0).tracks.get(0).fixCam);
    Assert.assertFalse("absent must stay absent: " + noField.serialize(),
        noField.serialize().contains("\"fixCam\""));
    // a non-fixed track carrying fixCam drops it on emit (the JS twin's
    // fixed-only gate; the C parses it for all types but the resolver
    // only applies it to fixed tracks)
    CamtrackDoc lineDoc = CamtrackDoc.parse(
        "{\"models\":[{\"file\":\"a.glb\",\"tracks\":[{"
        + "\"type\":\"line\",\"fixCam\":1,\"start\":[0,1,0],"
        + "\"end\":[1,1,0],\"speedMS\":2,\"lookMode\":\"path\"}]}]}");
    String lout = lineDoc.serialize();
    Assert.assertFalse("non-fixed tracks must not emit fixCam: " + lout,
        lout.contains("\"fixCam\""));
    // out-of-range clamps like the C (sh1_camdat.c camdat_load_track)
    CamtrackDoc bigDoc = CamtrackDoc.parse(
        "{\"models\":[{\"file\":\"a.glb\",\"tracks\":[{"
        + "\"type\":\"fixed\",\"fixCam\":9999,"
        + "\"position\":[0,1,0]}]}]}");
    Assert.assertEquals(Integer.valueOf(999),
        bigDoc.models.get(0).tracks.get(0).fixCam);
  }
}
