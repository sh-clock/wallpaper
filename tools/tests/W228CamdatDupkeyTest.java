package xyz.zedler.patrick.doodle.util;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;

/**
 * W228/C-1: the service's camdat walk must refuse duplicate-key files
 * (the engine's W137 first-wins law, sh1_json.c:349-352 — jget returns
 * the earliest match; org.json resolves LAST-wins, so a hand-edited
 * camdat with a duplicated key would silently preview/boot a DIFFERENT
 * track weather/env than the engine). The scanner itself is the W205
 * #367 CamtrackJson.duplicateKey (the editor's jsonDuplicateKey twin);
 * this test proves it holds on the SHIPPED corpus (no false refusal)
 * and catches every duplicate class (plain, escaped, same-scope) while
 * NOT flagging same-key-different-scope.
 *
 * Plain main() — no JUnit: the gate script
 * (tools/tests/w228_camdat_dupkey_gate.py) compiles this against the
 * real CamtrackJson.java with the host javac and runs it. Exit 0 = PASS.
 */
public class W228CamdatDupkeyTest {

  private static int fails = 0;

  private static void check(String name, boolean ok) {
    System.out.println("  " + (ok ? "ok" : "FAIL") + ": " + name);
    if (!ok) fails++;
  }

  public static void main(String[] args) throws Exception {
    /* [G1] the SHIPPED corpus (the reference editor's own v13 output):
     *     no duplicate — the service must keep reading it. */
    String shipped = Files.readString(
        Path.of(args[0]), StandardCharsets.UTF_8);
    check("G1: the shipped camdat_v13.json carries NO duplicate",
        CamtrackJson.duplicateKey(shipped) == null);

    /* [G2] the app's own bundled asset camdat.json: no duplicate. */
    String asset = Files.readString(
        Path.of(args[1]), StandardCharsets.UTF_8);
    check("G2: the bundled asset camdat.json carries NO duplicate",
        CamtrackJson.duplicateKey(asset) == null);

    /* [G3] the engine-divergence class: a hand-edited track with a
     *     duplicated weatherTarget — the engine boots the FIRST (2),
     *     org.json resolved the LAST (8). Must be caught. */
    String dup = "{\"format\":\"camdat\",\"models\":[{\"file\":\"A.glb\","
        + "\"tracks\":[{\"id\":\"t1\",\"type\":\"fixed\","
        + "\"weatherTarget\":2,\"weatherTarget\":8,"
        + "\"position\":[0,0,0],\"durationSec\":10}]}]}";
    String r = CamtrackJson.duplicateKey(dup);
    check("G3: the duplicated weatherTarget is caught",
        "weatherTarget".equals(r));

    /* [G4] the escape law (the W2-E F2 form): "sp\\u0065edMS" IS
     *     "speedMS" — a hostile key spelled through the uXXXX escape
     *     must not slip past the scope set. */
    String esc = "{\"a\":{\"speedMS\":1,\"sp\\u0065edMS\":2}}";
    check("G4: the uXXXX-escaped duplicate key is caught",
        "speedMS".equals(CamtrackJson.duplicateKey(esc)));

    /* [G5] no false positive: the same key in DIFFERENT scopes is
     *     legal JSON and legal camdat (two tracks may both carry id). */
    String scoped = "{\"models\":[{\"tracks\":[{\"id\":\"t1\"},"
        + "{\"id\":\"t2\"}]}]}";
    check("G5: same key in different scopes is NOT a duplicate",
        CamtrackJson.duplicateKey(scoped) == null);

    /* [G6] the model-level duplicate (the env tier): a duplicated
     *     models[].env key — the other engine-visible resolution tier. */
    String envDup = "{\"models\":[{\"file\":\"A.glb\",\"env\":{"
        + "\"weatherTarget\":3,\"weatherTarget\":5}}]}";
    check("G6: the duplicated env weatherTarget is caught",
        "weatherTarget".equals(CamtrackJson.duplicateKey(envDup)));

    if (fails > 0) {
      System.out.println("W228CamdatDupkeyTest: FAIL (" + fails + ")");
      System.exit(1);
    }
    System.out.println("W228CamdatDupkeyTest: ALL PASS");
  }
}
