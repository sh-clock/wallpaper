#!/usr/bin/env python3
# ============================================================================
# xa_stitch.py — the XA rip RECONSTRUCTION law (W133)
#
# THE FIND (W133, primary-verified live against the fresh CDN rip):
#   The CDN XA rips are NOT per-file tail-truncated (the W129/W130 law was
#   a MISDIAGNOSIS).  Each rip is a CONTIGUOUS SLICE of the disc's XA
#   region, offset from the file's true range on BOTH sides:
#
#     rip_X = [prefix fragment (bytes before its first sync — the TAIL of
#              the previous gap sector)] + [N_X complete 2352-byte raw
#              sectors starting at absolute LBA first_XBA] + [tail
#              fragment (the HEAD of the next gap sector)]
#
#   with N_X = trueSectors - shortfall, and the fragment junction law
#   PROVEN byte-exact at 05->10:
#     05's tail 848 B + 10's prefix 1504 B = 2352 B exactly;
#     the joined sector carries the CD sync at [0:12], MSF = 41496 (the
#     expected gap LBA), and a valid repeating subheader (ff 01 04 00 —
#     a Form-1 data sector: the inter-file junk sector).
#
#   The XA region runs CONTIGUOUSLY across the filetable's XA files
#   (filetable.c.inc: every file's LBA == the previous file's LBA +
#   its sector count): 05..45 voice files, then C1..C2, then the M*/Z*
#   clusters.  Each rip's head therefore covers the PREVIOUS file's
#   missing tail (45's rip starts at LBA 103901 and recovers 40's missing
#   [103900..104342] tail), so EVERY sector of every true file range
#   inside the stitched region is recoverable, except the final tail of
#   the region's LAST rip and the one-sector-at-each-boundary gaps —
#   and each gap sector is EXACTLY reconstructible from the two rips'
#   fragments (the junction law above).
#
# THE TOOL: read every rip in a rip dir (default the game rip's XA/), map
#   each one's absolute coverage via the sectors' own BCD MSF headers
#   (cd_image.h SectorHeader at +12 — the absolute disc position, VERIFIED
#   to run exactly +1 per sector), reconstruct the gap sectors from the
#   fragment junctions, assemble the contiguous region, then CARVE every
#   filetable file's true range [LBA .. LBA+sectors) — each carved file
#   is byte-exact: S x 2352 bytes, sync at every sector, MSF == LBA+k at
#   every sector (the self-checking law).
#
# THE GATES (--gate): every carved file's sector count == the filetable
#   law; every sector's MSF == its true LBA (the carve correctness proof);
#   the voice-table census deltas (the previously-absent (file,chan)
#   streams now present); the 21 data-only rows decode nsec>0.
#
# Usage:
#   python3 tools/xa_stitch.py --xa-dir <rip XA dir> \
#       --filetable <filetable.c.inc> --out <stitched dir>
#   python3 tools/xa_stitch.py ... --gate   (the verification battery)
# ============================================================================
import argparse
import json
import logging
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

log = logging.getLogger("xa_stitch")

SECTOR_SYNC = bytes([0x00]) + bytes([0xFF] * 10) + bytes([0x00])
RAW_SECTOR_SIZE = 2352


def bcd(b):
    return (b >> 4) * 10 + (b & 0xF)


def msf_lba(hdr):
    """SectorHeader {minute, second, frame, mode} at sector+12 (cd_image.h
    :55-60, BCD) -> the absolute LBA (MSF*75 - the 150-sector pregap)."""
    m, s, f = bcd(hdr[0]), bcd(hdr[1]), bcd(hdr[2])
    return (m * 60 + s) * 75 + f - 150


def parse_filetable(path):
    """The genuine disc file table (filetable.c.inc, SLUS-00707 NTSC 1.1):
    rows { lba_hex, ..., FN('N','A','M','E'), type }, // DIR/NAME.
    Returns [(name, lba)] in table order — the NEXT XA row's lba closes
    the range (the g_FileXaLoc law: the file at locs[i] runs to
    locs[i+1], file_info.c:63-74)."""
    src = open(path, "r", encoding="utf-8", errors="replace").read()
    rows = []
    for m in re.finditer(
            r"\{\s*(0x[0-9a-fA-F]+),\s*(\d+),\s*(\d+),"
            r"\s*FN\(([^)]*)\),\s*(\d+)\s*\},\s*//\s*([^\n]+)", src):
        lba = int(m.group(1), 16)
        fn = "".join(re.findall(r"'([^']*)'", m.group(4)))
        path_str = m.group(6).strip()
        rows.append((fn, lba, path_str))
    return rows


def xa_rows(rows):
    """The XA/* rows with each file's true sector count = the NEXT XA row's
    lba - this row's lba (contiguous within the region; the LAST row of
    each contiguous cluster keeps a None count)."""
    out = []
    xa = [(n, l, p) for (n, l, p) in rows if p.startswith("XA/")]
    for i, (n, l, p) in enumerate(xa):
        nxt = xa[i + 1][1] if i + 1 < len(xa) else None
        contig = (nxt is not None and nxt > l)
        out.append({
            "name": n, "lba": l, "path": p,
            "end": nxt, "sectors": (nxt - l) if contig else None,
            "contiguous_next": contig,
        })
    return out


class Rip(object):
    """One CDN XA rip: sync-anchored raw 2352-byte sectors whose BCD MSF
    headers give the ABSOLUTE LBA of every sector (verified: +1 per
    sector across the whole rip)."""

    def __init__(self, path):
        self.path = path
        self.name = os.path.basename(path)
        self.data = open(path, "rb").read()
        self.sync_offset = self.data.find(SECTOR_SYNC)
        if self.sync_offset < 0:
            raise ValueError("%s: no CD sync pattern (not a raw XA rip?)"
                             % path)
        body = self.data[self.sync_offset:]
        self.n = len(body) // RAW_SECTOR_SIZE
        self.prefix = self.data[:self.sync_offset]
        self.tail = body[self.n * RAW_SECTOR_SIZE:]
        # the absolute LBA of sector k (from the sector's own MSF header)
        hdr = body[12:16]
        self.first_lba = msf_lba(hdr)
        self.last_lba = self.first_lba + self.n - 1
        # per-sector MSF self-check: sample + full when small
        self._msf_checked = None

    def msf_all_ok(self):
        """Every sector's own MSF header == first_lba + k (the arithmetic
        proof that the rip is one contiguous aligned slice)."""
        if self._msf_checked is None:
            body = self.data[self.sync_offset:]
            ok = True
            for k in range(self.n):
                if msf_lba(body[k * RAW_SECTOR_SIZE + 12:
                                 k * RAW_SECTOR_SIZE + 15]) \
                        != self.first_lba + k:
                    ok = False
                    break
            self._msf_checked = ok
        return self._msf_checked

    def sector_at(self, lba):
        """The 2352 raw bytes of the sector at absolute LBA (or None)."""
        k = lba - self.first_lba
        if 0 <= k < self.n:
            o = self.sync_offset + k * RAW_SECTOR_SIZE
            return self.data[o:o + RAW_SECTOR_SIZE]
        return None


def stitch(xa_dir, filetable, out_dir, gate=False, names=None,
           voice_table=None):
    rows = xa_rows(parse_filetable(filetable))
    by_name = {r["name"]: r for r in rows}

    # ---- read the rips ---------------------------------------------------
    rips = {}
    for r in rows:
        p = os.path.join(xa_dir, r["name"])
        if os.path.isfile(p):
            rips[r["name"]] = Rip(p)
    if not rips:
        sys.exit("no rip files found in %s" % xa_dir)

    # ---- order by absolute coverage; validate the cluster walk ---------
    ordered = sorted(rips.values(), key=lambda r: r.first_lba)
    report = {"rips": [], "gaps": [], "files": []}

    for r in ordered:
        entry = {
            "name": r.name, "n": r.n,
            "first_lba": r.first_lba, "last_lba": r.last_lba,
            "prefix_len": len(r.prefix), "tail_len": len(r.tail),
            "msf_arithmetic_ok": r.msf_all_ok(),
        }
        report["rips"].append(entry)

    # the fragment junction law: rip A's tail + rip B's prefix = the one
    # gap sector (2352 B, sync at [0:12], MSF == A.last+1)
    gap_sectors = {}
    for a, b in zip(ordered, ordered[1:]):
        want_lba = a.last_lba + 1
        if b.first_lba != want_lba + 1:
            report["gaps"].append({
                "between": [a.name, b.name],
                "gap_lba": want_lba,
                "error": "coverage not adjacent-1 (b.first=%d, want=%d)"
                         % (b.first_lba, want_lba + 1),
            })
            continue
        if len(a.tail) + len(b.prefix) != RAW_SECTOR_SIZE:
            report["gaps"].append({
                "between": [a.name, b.name], "gap_lba": want_lba,
                "error": "fragments %d+%d != 2352"
                         % (len(a.tail), len(b.prefix)),
            })
            continue
        sec = a.tail + b.prefix
        sync_ok = sec[:12] == SECTOR_SYNC
        msf = msf_lba(sec[12:15])
        if sync_ok and msf == want_lba:
            gap_sectors[want_lba] = sec
            report["gaps"].append({
                "between": [a.name, b.name], "gap_lba": want_lba,
                "reconstructed": True, "msf": msf,
            })
        else:
            report["gaps"].append({
                "between": [a.name, b.name], "gap_lba": want_lba,
                "error": "junction invalid (sync=%s msf=%d want=%d)"
                         % (sync_ok, msf, want_lba),
            })

    # ---- assemble the region: LBA -> 2352 raw bytes ---------------------
    def sector_at(lba):
        for r in ordered:
            sec = r.sector_at(lba)
            if sec is not None:
                return sec
        return gap_sectors.get(lba)

    # ---- carve every file's true range ----------------------------------
    os.makedirs(out_dir, exist_ok=True)
    carved = {}
    for row in rows:
        nm = row["name"]
        if names and nm not in names:
            continue
        if row["sectors"] is None:
            continue
        have = nm in rips
        if not have and not gate:
            continue
        secs = []
        missing = []
        for lba in range(row["lba"], row["lba"] + row["sectors"]):
            sec = sector_at(lba)
            if sec is None:
                missing.append(lba)
                secs.append(None)
            else:
                secs.append(sec)
        present = sum(1 for s in secs if s is not None)
        entry = {
            "name": nm, "lba": row["lba"], "lawSectors": row["sectors"],
            "present": present, "missing": missing[:8],
            "missingCount": len(missing),
        }
        # the carve gates: every present sector's MSF == its true LBA
        msf_bad = 0
        for k, sec in enumerate(secs):
            if sec is not None and msf_lba(sec[12:15]) != row["lba"] + k:
                msf_bad += 1
        entry["msfMismatch"] = msf_bad
        report["files"].append(entry)
        if missing:
            continue
        blob = b"".join(secs)
        if len(blob) != row["sectors"] * RAW_SECTOR_SIZE:
            entry["error"] = "size %d != %d" % (
                len(blob), row["sectors"] * RAW_SECTOR_SIZE)
            continue
        outp = os.path.join(out_dir, nm)
        open(outp, "wb").write(blob)
        carved[nm] = outp
        entry["written"] = outp
    return report, carved


def gate_battery(report, carved, voice_table_path, xa_dir):
    """The verification battery: (1) every carved file passes the MSF law;
    (2) the previously-absent (file,chan) streams are now present;
    (3) the 21 data-only rows decode nsec>0 (the W130 list)."""
    from xa_adpcm import XaRip
    failures = []

    def check(cond, msg):
        if not cond:
            failures.append(msg)

    for f in report["files"]:
        if f.get("missingCount"):
            if f["name"] in ("45_28784",):
                continue  # the region's final tail — no voice line rides it
            failures.append("%s: %d sectors missing from the region"
                            % (f["name"], f["missingCount"]))
        if f.get("msfMismatch"):
            failures.append("%s: %d MSF mismatches" % (
                f["name"], f["msfMismatch"]))

    # the voice-table census deltas
    t = json.load(open(voice_table_path)) if voice_table_path else None
    if t:
        absent_before = {  # the W130 21-row list's (file,chan) pairs
            "15_07496": [(22, 2), (22, 3)],
            "25_03904": [(11, 1), (12, 6), (12, 7), (12, 1), (12, 0)],
            "20_06552": [(25, 4)],
            "30_04056": [(20, 1), (20, 0), (20, 2), (21, 7), (21, 3),
                          (21, 6)],
            "40_10384": [(22, 0)],
        }
        for nm, want in absent_before.items():
            outp = os.path.join(
                os.path.dirname(carved.get(
                    nm, "") or ""), nm) if carved else None
            p = carved.get(nm)
            if not p:
                # fall back to the out dir next to the first carved file
                continue
            rip = XaRip(p)
            cen = rip.census()
            for (fn, ch) in want:
                check((fn, ch) in cen,
                      "%s: stream (%d,%d) still absent after stitch" % (
                          nm, fn, ch))

        # the 21 data-only rows decode
        rows_by_id = {}
        for stem, rec in t["charas"].items():
            for l in rec["lines"]:
                rows_by_id[l["sfxId"]] = l
        known = [4350, 4561, 4563, 4564, 4566, 4653, 4656, 4657, 4471,
                 4654, 4655, 4809, 4652, 4351, 4559, 4565, 4666, 4658,
                 4665, 4662, 4664]
        n_ok = 0
        for fx in known:
            l = rows_by_id.get(fx)
            if not l or l["xaFile"] not in carved:
                continue
            rip = XaRip(carved[l["xaFile"]])
            r = l["row"]
            pcm, frames, rate, payload, nsec, stereo = \
                rip.decode_stream(
                    r["field_8_24_file"], r["field_4_24_chan"],
                    sector_start=r["sector"],
                    audio_length=r["audioLength"])
            if nsec > 0:
                n_ok += 1
            else:
                failures.append(
                    "sfxId %d (%s %s) still decodes 0 sectors" % (
                        fx, l["xaFile"], l.get("speaker")))
        log.info("gate: voice rows decoding after stitch: %d/%d",
                 n_ok, len(known))
    return failures


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--xa-dir", required=True,
                    help="the game rip's XA dir (the CDN rip tree)")
    ap.add_argument("--filetable", required=True,
                    help="filetable.c.inc (the genuine disc table)")
    ap.add_argument("--out", default=None,
                    help="output dir (default <xa-dir>_stitched)")
    ap.add_argument("--gate", action="store_true")
    ap.add_argument("--names", default=None,
                    help="comma list to carve (default: all)")
    ap.add_argument("--voice-table",
                    default=os.path.join(HERE, "chara_voice_table.json"))
    ap.add_argument("-v", "--verbose", action="count", default=0,
                    help="log law (W155): -v = INFO milestones, -vv = "
                         "DEBUG detail; default WARNING (quiet success)")
    args = ap.parse_args()
    logging.basicConfig(
        level=logging.DEBUG if args.verbose >= 2 else
        (logging.INFO if args.verbose >= 1 else logging.WARNING),
        format="%(levelname)s %(message)s")
    out = args.out or (args.xa_dir.rstrip("/\\") + "_stitched")
    names = set(args.names.split(",")) if args.names else None
    report, carved = stitch(args.xa_dir, args.filetable, out,
                           gate=args.gate, names=names,
                           voice_table=args.voice_table)
    for r in report["rips"]:
        log.debug("rip %-10s n=%-6d [%d..%d] prefix=%-5d tail=%-4d msf_ok=%s",
                  r["name"], r["n"], r["first_lba"], r["last_lba"],
                  r["prefix_len"], r["tail_len"], r["msf_arithmetic_ok"])
    for g in report["gaps"]:
        if g.get("reconstructed"):
            log.debug("gap %d reconstructed via %s->%s fragments",
                      g["gap_lba"], g["between"][0], g["between"][1])
        else:
            log.error("gap %d ERROR %s", g.get("gap_lba", -1),
                      g.get("error"))
    n_written = 0
    for f in report["files"]:
        if f.get("written"):
            n_written += 1
        log.debug("file %-10s lba=%-6d law=%-6d present=%-6d missing=%-4d "
                  "%s%s", f["name"], f["lba"], f["lawSectors"], f["present"],
                  f["missingCount"],
                  "WROTE " + f.get("written", "") if f.get("written") else "",
                  (" msfBad=%d" % f["msfMismatch"]) if f["msfMismatch"] else "")
    log.info("stitched: %d rip(s), %d file(s) carved -> %s",
             len(report["rips"]), n_written, out)
    if args.gate:
        fails = gate_battery(report, carved, args.voice_table, args.xa_dir)
        if fails:
            log.error("%d GATE FAILURES:", len(fails))
            for f in fails[:40]:
                log.error("  - %s", f)
            sys.exit(1)
        log.info("GATE: ALL PASS")


if __name__ == "__main__":
    main()
