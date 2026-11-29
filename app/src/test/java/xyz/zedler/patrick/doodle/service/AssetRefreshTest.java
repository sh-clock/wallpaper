/*
 * V42 E-1 (the gate form) — the ASSET REFRESH upgrade-path tests.
 *
 * The reported bug: copyAssetsIfNeeded skipped every existing data-dir
 * file forever, so an APK update that CHANGES a bundled asset (the
 * v1.7.0 night-only camdat re-derivation; the v1.8.0 DR01FE drop-in)
 * never reached upgraders. The gate's form: a version-keyed refresh with
 * the USER-DATA guard (a .asset_hashes manifest; a data-dir file whose
 * hash still matches what we copied is OURS -> refresh; one that differs
 * is USER data -> preserved).
 *
 * The whole flow runs as ONE test method on purpose — the sAssetsReady
 * latch is process-global (see EditorPreviewAssetsTest's NOTE) while
 * Robolectric gives every method a fresh data dir. V43 (the v1.10.0
 * red-CI fix): the latch is reset before EVERY copy invocation via the
 * @VisibleForTesting hook, so (a) the class is order-independent against
 * EditorPreviewAssetsTest and (b) every phase below exercises the REAL
 * guard logic (version marker + hash manifest) instead of short-
 * circuiting on the latch — the phase-3 refresh previously could not
 * have run at all with the latch left set by phase 1.
 *
 * W56 (the two missing regression cases — the asset-refresh semantics
 * lock for aim 7: every asset change ships a versionCode bump, and the
 * upgrader path below is what delivers it): (1) the TWO-versionCode
 * case — TWO successive app updates, the w10 lock (a user file used to
 * survive exactly ONE bump: the first refresh recorded the user file's
 * own hash, the SECOND bump then classified it as ours and clobbered
 * it); (2) the multi-cycle case — the update/no-op alternation is
 * stable across repeated cycles and always converges to the APK.
 */
package xyz.zedler.patrick.doodle.service;

import android.content.Context;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;
import androidx.test.core.app.ApplicationProvider;
import xyz.zedler.patrick.doodle.util.Sh1Storage;
import static org.junit.Assert.assertArrayEquals;
import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertTrue;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 34)
public class AssetRefreshTest {

  private static final String GLB = "THRF9FD.glb";
  private static final String CAMDAT = "camdat.json";

  private static byte[] apkBytes(Context context, String name) throws Exception {
    try (InputStream in = context.getAssets().open("sh1/" + name)) {
      java.io.ByteArrayOutputStream bos = new java.io.ByteArrayOutputStream();
      byte[] buf = new byte[64 * 1024];
      int n;
      while ((n = in.read(buf)) > 0) {
        bos.write(buf, 0, n);
      }
      return bos.toByteArray();
    }
  }

  private static byte[] fileBytes(File f) throws Exception {
    byte[] out = new byte[(int) f.length()];
    try (java.io.DataInputStream di = new java.io.DataInputStream(
        new java.io.FileInputStream(f))) {
      di.readFully(out);
    }
    return out;
  }

  private static void writeFile(File f, byte[] data) throws Exception {
    try (FileOutputStream os = new FileOutputStream(f)) {
      os.write(data);
    }
  }

  private static long readMarker(File marker) throws Exception {
    try (java.io.DataInputStream di = new java.io.DataInputStream(
        new java.io.FileInputStream(marker))) {
      return di.readLong();
    }
  }

  /**
   * The W56 update simulation: stamp an OLDER code into the version
   * marker — the exact signal a real versionCode change gives (the code
   * recorded at the last copy no longer matches the installed APK; the
   * refresh decision is `current != copied`, Sh1WallpaperService:374).
   * Same writeLong form the upgrade-path method inlines.
   */
  private static void stamp(File marker, long version) throws Exception {
    java.io.DataOutputStream mo = new java.io.DataOutputStream(
        new java.io.FileOutputStream(marker));
    mo.writeLong(version);
    mo.close();
  }

  /** name -> mtime of EVERY file in the dir (the full no-op proof) */
  private static java.util.Map<String, Long> mtimes(File dir) {
    java.util.Map<String, Long> out = new java.util.TreeMap<>();
    File[] files = dir.listFiles();
    if (files != null) {
      for (File f : files) {
        out.put(f.getName(), f.lastModified());
      }
    }
    return out;
  }

  /**
   * The upgrade path in one flow:
   * (1) first install copies everything + writes the markers;
   * (2) a same-version rebind is a no-op (idempotence);
   * (3) an UPDATE (the version marker tampered to an older value, the
   *     exact signal the real versionCode change gives):
   *     - a deleted GLB is re-copied,
   *     - a GLB WE corrupted-but-recorded (hash == manifest? no — a
   *       MISSING file) is re-copied,
   *     - a USER-MODIFIED file (hash != the manifest) is PRESERVED,
   *     - our unmodified copies are refreshed (byte == the APK);
   * (4) the no-manifest transition: with .asset_hashes removed, a forced
   *     refresh re-copies the corpus AND backs up a user camdat.json.
   */
  @Test
  public void upgradePathRefreshesStaleAssetsAndPreservesUserData() throws Exception {
    Context context = ApplicationProvider.getApplicationContext();
    Sh1WallpaperService.resetAssetsReadyForTest();
    Sh1WallpaperService.copyAssetsIfNeeded(context);
    File dir = Sh1Storage.sh1Dir(context);
    assertTrue(dir.isDirectory());

    // (1) the markers exist and the first copy is APK content
    File marker = new File(dir, ".asset_version");
    File manifest = new File(dir, ".asset_hashes");
    assertTrue(marker.isFile());
    assertTrue(manifest.isFile());
    assertTrue(readMarker(marker) > 0);
    File glb = new File(dir, GLB);
    assertArrayEquals(apkBytes(context, GLB), fileBytes(glb));

    // (2) same-version no-op: the rebind runs the REAL guard (the version
    //     marker matches, every file present) and returns WITHOUT the
    //     rewrite — not the latch shortcut (V43: the latch is reset so
    //     this actually reaches the guard)
    long glbMtime = glb.lastModified();
    Sh1WallpaperService.resetAssetsReadyForTest();
    Sh1WallpaperService.copyAssetsIfNeeded(context);
    assertEquals(glbMtime, glb.lastModified());

    // (3) the UPDATE: simulate the versionCode change by stamping an
    //     older version into the marker (the refresh trigger), with the
    //     user having (a) deleted a GLB, (b) edited the camdat
    java.io.DataOutputStream mo = new java.io.DataOutputStream(
        new java.io.FileOutputStream(marker));
    mo.writeLong(1L);
    mo.close();
    assertTrue(new File(dir, "SU0203.glb").delete());      // a deleted asset
    File camdat = new File(dir, CAMDAT);
    writeFile(camdat, "{\"user\":true}".getBytes(StandardCharsets.UTF_8));

    Sh1WallpaperService.resetAssetsReadyForTest();
    Sh1WallpaperService.copyAssetsIfNeeded(context);

    // the deleted GLB is back and byte-identical to the APK
    File su = new File(dir, "SU0203.glb");
    assertTrue(su.isFile());
    assertArrayEquals(apkBytes(context, "SU0203.glb"), fileBytes(su));
    // our unmodified GLB was refreshed (== the APK content; the mtime moved)
    assertArrayEquals(apkBytes(context, GLB), fileBytes(glb));
    // the USER camdat survived the refresh VERBATIM
    assertEquals("{\"user\":true}",
        new String(fileBytes(camdat), StandardCharsets.UTF_8));
    // the markers were rewritten at the current version
    assertTrue(readMarker(marker) > 1L);

    // (4) the no-manifest transition: drop the manifest, stamp an old
    //     version, keep the user camdat in place — the corpus refreshes
    //     AND the user camdat is backed up (then it TOO refreshes: the
    //     transition has no proof of ownership — the documented,
    //     recoverable one-time cost)
    assertTrue(manifest.delete());
    mo = new java.io.DataOutputStream(new java.io.FileOutputStream(marker));
    mo.writeLong(1L);
    mo.close();
    Sh1WallpaperService.resetAssetsReadyForTest();
    Sh1WallpaperService.copyAssetsIfNeeded(context);
    File bak = new File(dir, "camdat.user.bak");
    assertTrue("the user camdat must be backed up at the transition", bak.isFile());
    assertEquals("{\"user\":true}",
        new String(fileBytes(bak), StandardCharsets.UTF_8));
    assertArrayEquals(apkBytes(context, CAMDAT), fileBytes(camdat));
    assertFalse(manifest.isDirectory());
    assertTrue(manifest.isFile());
  }

  /**
   * W56: the TWO-versionCode regression case — TWO successive app
   * updates (the data dir's .asset_version walks v0-2, then v0-1: each
   * stamp is an older code than the installed APK, the exact signal a
   * real versionCode change gives).
   *
   * The w10 lock (75ce520): a user file preserved on one refresh used
   * to be recorded in .asset_hashes with its OWN hash, so the NEXT
   * version bump classified it as "our unmodified copy" and clobbered
   * it — the user's camdat survived exactly ONE version bump. The USER
   * sentinel makes ownership sticky; this test is the SECOND bump the
   * old code failed.
   *
   * The versionCode bump with UNCHANGED bundled assets is the eager,
   * content-neutral refresh (the versionCode is the deliberately
   * coarse key — the CI bumps it on every releasable change, so the
   * refresh re-copies every owned file and it stays byte-identical to
   * the APK), and it fires EXACTLY ONCE per bump: the marker is
   * re-stamped at the current code and the very next call at that same
   * code writes nothing (every mtime stable).
   */
  @Test
  public void twoVersionCodeBumpsPreserveUserDataAndRefreshOnceEach() throws Exception {
    Context context = ApplicationProvider.getApplicationContext();
    Sh1WallpaperService.resetAssetsReadyForTest();
    Sh1WallpaperService.copyAssetsIfNeeded(context);
    File dir = Sh1Storage.sh1Dir(context);
    File marker = new File(dir, ".asset_version");
    long v0 = readMarker(marker);   // the versionCode of THIS test APK
    assertTrue("the first copy must stamp the current versionCode", v0 > 0);

    // the user edits their camdat between the two updates (the Camtrack
    // editor persists to this exact data-dir path)
    File camdat = new File(dir, CAMDAT);
    writeFile(camdat, "{\"user\":true}".getBytes(StandardCharsets.UTF_8));
    File glb = new File(dir, GLB);

    // UPDATE 1 (installed code moved v0-2 -> v0): the refresh fires —
    // every file we own converges to the APK, the user camdat is
    // PRESERVED, the marker is re-stamped at the current code
    stamp(marker, v0 - 2);
    Sh1WallpaperService.resetAssetsReadyForTest();
    Sh1WallpaperService.copyAssetsIfNeeded(context);
    assertEquals("update 1: the marker must be re-stamped at the current code",
        v0, readMarker(marker));
    assertArrayEquals("update 1: our GLB must converge to the APK",
        apkBytes(context, GLB), fileBytes(glb));
    assertEquals("{\"user\":true}",
        new String(fileBytes(camdat), StandardCharsets.UTF_8));

    // UPDATE 2 — the second versionCode transition, the w10 lock: the
    // manifest recorded the user camdat on update 1; without the USER
    // sentinel that record was the file's own hash and THIS bump
    // classified it as ours and clobbered it
    stamp(marker, v0 - 1);
    Sh1WallpaperService.resetAssetsReadyForTest();
    Sh1WallpaperService.copyAssetsIfNeeded(context);
    assertEquals("update 2: the marker must be re-stamped at the current code",
        v0, readMarker(marker));
    assertArrayEquals("update 2: our GLB must converge to the APK",
        apkBytes(context, GLB), fileBytes(glb));
    assertEquals("the user camdat must survive the SECOND version bump",
        "{\"user\":true}",
        new String(fileBytes(camdat), StandardCharsets.UTF_8));

    // fires EXACTLY ONCE: at the same versionCode the very next call is
    // the guard's early return — NOTHING is rewritten
    long camdatMtime = camdat.lastModified();
    long glbMtime = glb.lastModified();
    long markerMtime = marker.lastModified();
    Sh1WallpaperService.resetAssetsReadyForTest();
    Sh1WallpaperService.copyAssetsIfNeeded(context);
    assertEquals("the marker must stay at the current code",
        v0, readMarker(marker));
    assertEquals("the user camdat was rewritten on the no-op path",
        camdatMtime, camdat.lastModified());
    assertEquals("our GLB was rewritten on the no-op path",
        glbMtime, glb.lastModified());
    assertEquals("the version marker was rewritten on the no-op path",
        markerMtime, marker.lastModified());
  }

  /**
   * W56: the multi-cycle case — the update/no-op alternation is STABLE
   * across repeated cycles. Cycle shape (run TWICE): an update bump
   * refreshes (the marker walks back to the current code — the no-op
   * path would have left the stamped older value in place, so the
   * marker is the clock-free proof the refresh ran), every non-dot
   * data-dir file is byte-identical to the APK (the dynamic corpus
   * converges), and the next same-version call is a FULL no-op (EVERY
   * data-dir mtime stable — the early return writes nothing at all).
   */
  @Test
  public void multiCycleRefreshesConvergeAndSameVersionCallsAreNoOps() throws Exception {
    Context context = ApplicationProvider.getApplicationContext();
    Sh1WallpaperService.resetAssetsReadyForTest();
    Sh1WallpaperService.copyAssetsIfNeeded(context);
    File dir = Sh1Storage.sh1Dir(context);
    File marker = new File(dir, ".asset_version");
    long v0 = readMarker(marker);
    assertTrue(v0 > 0);

    for (int cycle = 0; cycle < 2; cycle++) {
      // the update: stamp an older code (a different one each cycle —
      // the data dir lags the installed APK by a different amount)
      stamp(marker, v0 - 1 - cycle);
      Sh1WallpaperService.resetAssetsReadyForTest();
      Sh1WallpaperService.copyAssetsIfNeeded(context);
      assertEquals("cycle " + cycle + ": the refresh must have run",
          v0, readMarker(marker));

      // convergence: the WHOLE dynamic corpus is the APK byte image
      File[] files = dir.listFiles();
      assertNotNull(files);
      for (File f : files) {
        if (f.getName().startsWith(".")) {
          continue;   // the markers — rewritten by the refresh, not corpus
        }
        assertArrayEquals("cycle " + cycle + ": " + f.getName()
                + " drifted from the APK",
            apkBytes(context, f.getName()), fileBytes(f));
      }

      // the no-op: same versionCode, every file present -> the guard's
      // early return — NOTHING is written, every mtime stable
      java.util.Map<String, Long> before = mtimes(dir);
      Sh1WallpaperService.resetAssetsReadyForTest();
      Sh1WallpaperService.copyAssetsIfNeeded(context);
      assertEquals("cycle " + cycle + ": the same-version call must be a no-op",
          before, mtimes(dir));
      assertEquals("cycle " + cycle + ": the marker must stay at the current code",
          v0, readMarker(marker));
    }
  }
}
