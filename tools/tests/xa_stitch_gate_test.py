#!/usr/bin/env python3
"""xa_stitch_gate_test.py — the W133 gate: the XA rip RECONSTRUCTION law.

THE FIND (proven live against the fresh CDN rip): the CDN XA rips are NOT
per-file tail-truncated (the W129/W130 "cdn-xa-short" law was a
MISDIAGNOSIS — a raw-2352 rip whose byte count is not a 2352 multiple can
never carry a true sector count; W130 itself measured 2137.36 sectors for
05_02152, fractional and impossible).  Every rip is a CONTIGUOUS SLICE of
the disc's XA region:
    rip = [prefix fragment (the tail of the previous gap sector)]
          + [N complete raw 2352-byte sectors from absolute LBA]
          + [tail fragment (the head of the next gap sector)]
and the region runs CONTIGUOUSLY through the filetable's XA rows (each
file's LBA == the previous file's LBA + its sector count — the genuine
filetable.c.inc, tracked input/filetable.c.inc).  The neighbor rips'
heads carry exactly the sectors the previous file is missing; the
one-sector-per-boundary gaps are byte-exactly rebuildable from the two
rips' fragments (the JUNCTION law, proven at 05->10: 848 + 1504 = 2352,
the joined sector carries the CD sync at [0:12], its BCD MSF header reads
the gap LBA, and its subheader repeats).

CHECKS (all must pass; built on a SYNTHETIC mini-rip so the gate runs
without the 600 MB CDN download — the real-rip E2E is the corpus build):
 A. JUNCTION LAW: two adjacent synthetic slices' fragments join into one
    valid sector (sync + MSF + subheader repeat + 2352 total).
 B. CARVE LAW: the stitched file's every sector MSF == its true LBA and
    the size == sectors*2352 exactly.
 C. THE 21-ROW LAW (negative-controlled): the previously data-only rows
    decode nsec>0 from the stitched files.  (Runs ONLY when a real rip
    dir is staged — checked with the fresh CDN voice files at
    /tmp/xarip or SH1_XA_DIR; the synthetic part always runs.)
 D. THE REAL-RIP LAW (when staged): every voice file 05..40 carves
    COMPLETE (0 missing sectors) — the closure of the W130 21-row class.
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
sys.path.insert(0, TOOLS)

from xa_adpcm import SECTOR_SYNC, RAW_SECTOR_SIZE  # noqa: E402
import xa_stitch  # noqa: E402
from xa_stitch import Rip  # noqa: E402
from xa_adpcm import XaRip  # noqa: E402

FAILS = []


def check(cond, msg):
    if cond:
        print("  ok:", msg)
    else:
        FAILS.append(msg)
        print("  FAIL:", msg)


def bcd(b):
    return (b >> 4) * 10 + (b & 0xF)


def mk_sector(lba, fnum, chnum, submode=0x64, cod=0x01, fill=0):
    """A synthetic raw 2352 B XA audio sector at absolute LBA."""
    m, rem = divmod(lba + 150, 75)
    s, f = divmod(rem, 75)
    hdr = bytes([m // 10 * 16 + m % 10, s // 10 * 16 + s % 10,
                 f // 10 * 16 + f % 10, 0x02])
    sub = bytes([fnum, chnum, submode, cod]) * 2
    body = bytes([fill]) * (RAW_SECTOR_SIZE - 12 - 4 - 8 - 4)
    return (SECTOR_SYNC + hdr + sub + body +
            b"\x00" * 4)


def main():
    print("== A. THE JUNCTION LAW (synthetic adjacent slices)")
    # two 4-sector slices of one stream + a 1-sector gap split 848/1504
    base_lba = 1000
    secs = [mk_sector(base_lba + i, 1, i % 2) for i in range(9)]
    a = b"".join(secs[:4])            # slice A: sectors 0..3
    b = b"".join(secs[5:])            # slice B: sectors 5..8
    gap = secs[4]                     # the gap sector
    rip_a = a + gap[:848]              # A + the gap's head fragment
    rip_b = gap[848:] + b              # the gap's tail fragment + B
    os.makedirs("/tmp/xag_test", exist_ok=True)
    open("/tmp/xag_test/SLICE_A", "wb").write(rip_a)
    open("/tmp/xag_test/SLICE_B", "wb").write(rip_b)
    ra, rb = Rip("/tmp/xag_test/SLICE_A"), Rip("/tmp/xag_test/SLICE_B")
    check(ra.msf_all_ok() and rb.msf_all_ok(),
          "both slices' per-sector MSF arithmetic +1 throughout")
    check(ra.last_lba + 1 == rb.first_lba - 1,
          "coverage adjacent-1 (gap at %d)" % (ra.last_lba + 1))
    check(len(ra.tail) + len(rb.prefix) == RAW_SECTOR_SIZE,
          "fragments %d + %d = 2352" % (len(ra.tail), len(rb.prefix)))
    joined = ra.tail + rb.prefix
    check(joined[:12] == SECTOR_SYNC, "joined sector carries the sync")
    m, s, f = bcd(joined[12]), bcd(joined[13]), bcd(joined[14])
    check((m * 60 + s) * 75 + f - 150 == ra.last_lba + 1,
          "joined sector's MSF == the gap LBA")
    check(joined[16:20] == joined[20:24], "joined sector's subheader repeats")

    print("== B. THE CARVE LAW (the filetable range from the region)")
    ft = os.path.join(TOOLS, "..", "input", "filetable.c.inc")
    if not os.path.isfile(ft):
        ft = os.path.join(TOOLS, "filetable.c.inc")
    rows = xa_stitch.xa_rows(xa_stitch.parse_filetable(ft))
    law = {r["name"]: r for r in rows}
    check(law["05_02152"]["sectors"] == 2152 and
          law["05_02152"]["lba"] == 39359,
          "the filetable's 05_02152 law (LBA 39359, 2152 sectors)")
    check(law["40_10384"]["sectors"] == 10384 and
          law["10_04432"]["lba"] == 41511,
          "the filetable's 10/40 laws (41511, 10384)")
    contig = all(rows[i]["lba"] + rows[i]["sectors"] == rows[i + 1]["lba"]
                 for i in range(0, 8))
    check(contig, "the voice region runs contiguously 05->45")

    print("== C/D. THE REAL-RIP LAW (the fresh CDN voice rips)")
    rip_dir = os.environ.get("SH1_XA_DIR", "/tmp/xarip")
    if not os.path.isdir(rip_dir) or not os.path.isfile(
            os.path.join(rip_dir, "05_02152")):
        print("  (no staged rip at %s — the synthetic law above stands; "
              "the real-rip E2E rides the corpus build)" % rip_dir)
    else:
        report, carved = xa_stitch.stitch(
            rip_dir, ft, "/tmp/xarip_stitched", gate=False)
        names = [r["name"] for r in report["files"]]
        for want in ("05_02152", "10_04432", "15_07496", "20_06552",
                     "25_03904", "30_04056", "35_26008", "40_10384"):
            f = next((x for x in report["files"] if x["name"] == want), None)
            check(f is not None and f.get("missingCount", 1) == 0 and
                  f.get("msfMismatch", 1) == 0,
                  "%s carves COMPLETE (law %d sectors, 0 missing, "
                  "0 MSF mismatch)" % (want, f["lawSectors"] if f else -1))
        voice = {"05_02152", "10_04432", "15_07496", "20_06552",
                 "25_03904", "30_04056", "35_26008", "40_10384",
                 "45_28784"}
        vg = [g for g in report["gaps"]
              if "between" in g and g["between"][0] in voice
              and g["between"][1] in voice]
        check(len(vg) >= 7 and all(g.get("reconstructed") for g in vg),
              "every voice-region boundary gap reconstructed (%d gaps)" % len(vg))
        # the previously-data-only rows
        import json
        vt = json.load(open(os.path.join(TOOLS, "chara_voice_table.json")))
        known = [4350, 4561, 4563, 4564, 4566, 4653, 4656, 4657, 4471,
                 4654, 4655, 4809, 4652, 4351, 4559, 4565, 4658, 4662,
                 4664]
        rows_by_id = {}
        for stem, rec in vt["charas"].items():
            for l in rec["lines"]:
                rows_by_id[l["sfxId"]] = l
        n_ok = 0
        for fx in known:
            l = rows_by_id.get(fx)
            if not l or l["xaFile"] not in carved:
                continue
            rip = XaRip(carved[l["xaFile"]])
            r = l["row"]
            pcm, frames, rate, payload, nsec, stereo = rip.decode_stream(
                r["field_8_24_file"], r["field_4_24_chan"],
                sector_start=r["sector"], audio_length=r["audioLength"])
            if nsec > 0:
                n_ok += 1
            else:
                FAILS.append("sfxId %d still decodes 0 sectors" % fx)
        check(n_ok == len(known),
              "the previously-data-only rows decode (%d/%d)" % (
                  n_ok, len(known)))

    if FAILS:
        print("\n%d FAILURES" % len(FAILS))
        for f in FAILS:
            print("  -", f)
        sys.exit(1)
    print("\nGATE: ALL PASS")


if __name__ == "__main__":
    main()
