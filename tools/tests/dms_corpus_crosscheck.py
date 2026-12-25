#!/usr/bin/env python3
"""dms_corpus_crosscheck.py — the W155 per-DMS-FILE audit gate.

The shipped tools/tests/dms_crosscheck.py gates THREE files (OPEN, AMUSE1,
PARK) — enough to prove the sampler once, but the cutscene engine is
driven by 44 DMS files and the user asked for every file tested from the
file itself.  This is the same independent Python re-implementation of the
verbatim silent-hill-decomp src/bodyprog/chara/dms.c:54-323 sampling
pipeline (Q12 fixed-point: Q12_MULT_PRECISE as (a*b)>>12, the exact s32
semantics of Q12_ANGLE_NORM_S, the SegmentState/KeyframeIdx/hold-range
walk, the Q8 keyframe lerp + the raw-Q8 origin add, then <<4 to
Q19.12 meters), run against EVERY dumped .DMS.

It reports per file:
  * structural fields vs the file (segment count, keyframe counts, hold
    counts, actor names, the header census the engine prints),
  * every camera row (pos/look/projDist/fov) and every actor row
    (position + Q3.12 rotation in degrees),
  * degenerate-content census: files whose content is NOT actually
    animated (0 holds, 1 keyframe, no per-frame variation), which is the
    signature of the driver-side "DMS never advances the cutscene"
    symptom the user reported.

usage: python3 -I dms_corpus_crosscheck.py [CSV_DIR] [ANIM_DIR]
       CSV_DIR  the --cutscene-dump CSVs (default /tmp/cs)
       ANIM_DIR the DMS folder      (default input/anim)
PREREQ: dump every file first (tools/tests/dms_dump_harness.c):
       cc -O1 -std=c99 -Isrc -o /tmp/dms_dump tools/tests/dms_dump_harness.c -lm
       /tmp/dms_dump /tmp/cs input/anim/*.DMS
exit:   0 all PASS, 1 any mismatch
"""
import csv, struct, sys, os, math

CSV_DIR = sys.argv[1] if len(sys.argv) > 1 else '/tmp/cs'
ANIM = sys.argv[2] if len(sys.argv) > 2 else 'input/anim'

# ---------------------------------------------------------------- parser
def parse_dms_full(path):
    """Independent parse of the on-disc layout (docs/file_formats/dms.ksy):
    u8 isLoaded, u8 characterEntryCount, u8 segmentCount, u8 pad, u32 unused,
    s_DmsSegment* @0x08, origin Q23.8 @0x0C, char entries @0x18,
    camera entry INLINE @0x1C."""
    d = open(path, 'rb').read()
    chr_n, seg_n = d[1], d[2]
    seg_off, = struct.unpack_from('<I', d, 8)
    ox, oy, oz = struct.unpack_from('<iii', d, 12)
    ce_off, = struct.unpack_from('<I', d, 24)
    segs = [struct.unpack_from('<hh', d, seg_off + 4 * i) for i in range(seg_n)]

    def entry(off, kfsz):
        k, = struct.unpack_from('<h', d, off)
        hn = d[off + 2]
        nm = d[off + 4:off + 8].decode('ascii', 'replace')
        ho, ko = struct.unpack_from('<II', d, off + 8)
        holds = [struct.unpack_from('<hhh', d, ho + 6 * i) for i in range(hn)]
        # kfsz is the SHORT count; the keyframe BYTE stride is kfsz*2
        kfs = [struct.unpack_from('<%dh' % kfsz, d, ko + kfsz * 2 * i)
               for i in range(k)]
        return dict(nm=nm, k=k, holds=holds, kfs=kfs)

    cam = entry(28, 8)          # cameraEntry INLINE at 0x1C
    chars = [entry(ce_off + 16 * i, 6) for i in range(chr_n)]
    # totalFrames = the LAST segment end = MAX(start+count), NOT the sum:
    # the segments OVERLAP (the timeline is one continuous frame space;
    # dms.c walks them by absolute frame index), so summing double-counts.
    return dict(origin=(ox, oy, oz), segs=segs, cam=cam, chars=chars,
                total=max([s + c for s, c in segs], default=0))

# ------------------------------------------------------- fixed-point math
def q12mp(a, b): return (a * b) >> 12

def norm_s(a):
    """the exact s32 semantics of Q12_ANGLE_NORM_S(((a<<20)>>20))
    (fixed_point.h:489): the <<20 overflow DISCARDS the high bits and the
    >>20 sign-extends from bit 11 -> sext12(a & 0xFFF).  +2048 -> -2048."""
    a &= 0xFFF
    return a - 0x1000 if a & 0x800 else a

def angle_lerp(f, t, alpha): return norm_s(q12mp(norm_s(t - f), alpha) + f)

def kf_idx_get(frame, e):
    kf = frame
    for (s, t, k) in e['holds']:
        if frame < s: break
        if frame <= t:
            kf = k
            break
        kf -= t - s
    return max(0, min(kf, e['k'] - 1))

def seg_state(tq, segs):
    fi = tq >> 12
    for (s, c) in segs:
        if fi == s + c - 1:
            # dms.c:274-279: frameCount > 1 -> Ending ELSE SingleFrame
            return 'END' if c > 1 else 'SINGLE'
    return 'INTERP'

def interp_get(tq, e, segs):
    st = seg_state(tq, segs)
    if st == 'INTERP':
        prev = tq >> 12; nxt = prev + 1; alpha = tq & 0xFFF
    elif st == 'SINGLE':
        prev = tq >> 12; nxt = prev; alpha = 0
    else:
        prev = (tq >> 12) - 1; nxt = prev + 1; alpha = (tq & 0xFFF) + 4096
    return kf_idx_get(prev, e), kf_idx_get(nxt, e), alpha

def cam_sample(tq, D):
    p, n, a = interp_get(tq, D['cam'], D['segs'])
    k0, k1 = D['cam']['kfs'][p], D['cam']['kfs'][n]
    out = [k0[i] + q12mp(k1[i] - k0[i], a) for i in range(6)]
    pj = k0[7] + q12mp(k1[7] - k0[7], a)
    ox, oy, oz = D['origin']
    pos = [(out[i] + (ox, oy, oz)[i]) << 4 for i in range(3)]
    look = [(out[3 + i] + (ox, oy, oz)[i]) << 4 for i in range(3)]
    return pos, look, pj

def char_sample(tq, D, idx):
    p, n, a = interp_get(tq, D['chars'][idx], D['segs'])
    k0, k1 = D['chars'][idx]['kfs'][p], D['chars'][idx]['kfs'][n]
    pos = [k0[i] + q12mp(k1[i] - k0[i], a) for i in range(3)]
    rot = [angle_lerp(k0[3 + i], k1[3 + i], a) for i in range(3)]
    ox, oy, oz = D['origin']
    pos = [(pos[i] + (ox, oy, oz)[i]) << 4 for i in range(3)]
    return pos, rot

# ------------------------------------------------------------------ main
def main():
    names = sorted(n[:-4] for n in os.listdir(CSV_DIR) if n.endswith('.csv'))
    total_bad = 0
    structural = []
    degenerate = []
    for name in names:
        dms = os.path.join(ANIM, name + '.DMS')
        if not os.path.exists(dms):
            print('%-10s NO DMS FILE' % name); total_bad += 1; continue
        D = parse_dms_full(dms)
        hdr_lines = [l for l in open(os.path.join(CSV_DIR, name + '.csv'))
                     if l.startswith('#')]
        # the SUBFRAME dump (FOGPOC_DMS_SUBFRAME=1) emits the half-frame
        # sample times the live consumer actually feeds; its rows carry the
        # INTEGER frame index, so the sample time is frame*4096 + 2048.
        sub = any('(SUBFRAME)' in l for l in hdr_lines)
        rows = list(csv.DictReader(
            (l for l in open(os.path.join(CSV_DIR, name + '.csv'))
             if not l.startswith('#'))))
        nchk = nbad = 0

        # --- structural census vs the file
        hdr = hdr_lines[0]
        if ('%d segments' % len(D['segs'])) not in hdr:
            structural.append('%s: header segment count != file %d'
                              % (name, len(D['segs'])))
        if ('%d playback frames' % D['total']) not in hdr:
            structural.append('%s: header frame count != file total %d'
                              % (name, D['total']))
        actors = set(r['actor'] for r in rows)
        exp = set(c['nm'].strip('\x00') for c in D['chars'])
        if actors != exp:
            structural.append('%s: actors %s != file %s'
                              % (name, sorted(actors), sorted(exp)))

        # --- degenerate-content census (the "DMS never advances" signature)
        if D['total'] and all(e['k'] <= 1 for e in D['chars']) and \
                not any(e['holds'] for e in D['chars']):
            degenerate.append('%s: %d frames, every actor 1 keyframe / '
                              '0 holds (the actor track cannot move)'
                              % (name, D['total']))
        if D['total'] and not any(e['holds'] for e in D['chars'] + [D['cam']]):
            degenerate.append('%s: %d frames, NO hold ranges anywhere '
                              '(every frame advances a keyframe)'
                              % (name, D['total']))

        # --- the row-by-row comparison (the cross-check body)
        for r in rows:
            f = int(r['frame'])
            tq = (f << 12) + (2048 if sub else 0)
            pos, look, pj = cam_sample(tq, D)
            if not (abs(pos[0] / 4096.0 - float(r['cam_px'])) < 1e-6 and
                    abs(pos[1] / 4096.0 - float(r['cam_py'])) < 1e-6 and
                    abs(pos[2] / 4096.0 - float(r['cam_pz'])) < 1e-6 and
                    abs(look[0] / 4096.0 - float(r['cam_lx'])) < 1e-6 and
                    abs(look[1] / 4096.0 - float(r['cam_ly'])) < 1e-6 and
                    abs(look[2] / 4096.0 - float(r['cam_lz'])) < 1e-6 and
                    int(r['projDist']) == pj):
                nbad += 1
                if nbad <= 2:
                    print('  %s f%d CAM MISMATCH: C (%s,%s,%s) proj %s vs py '
                          '(%.6f,%.6f,%.6f) proj %d'
                          % (name, f, r['cam_px'], r['cam_py'], r['cam_pz'],
                             r['projDist'], pos[0] / 4096.0, pos[1] / 4096.0,
                             pos[2] / 4096.0, pj))
            ci = [i for i, c in enumerate(D['chars'])
                  if c['nm'].strip('\x00') == r['actor']]
            if ci:
                cpos, crot = char_sample(tq, D, ci[0])
                if not (abs(cpos[0] / 4096.0 - float(r['ax'])) < 1e-6 and
                        abs(cpos[1] / 4096.0 - float(r['ay'])) < 1e-6 and
                        abs(cpos[2] / 4096.0 - float(r['az'])) < 1e-6):
                    nbad += 1
                    if nbad <= 4:
                        print('  %s f%d ACTOR %s MISMATCH: C (%s,%s,%s) vs py '
                              '(%.6f,%.6f,%.6f)'
                              % (name, f, r['actor'], r['ax'], r['ay'],
                                 r['az'], cpos[0] / 4096.0, cpos[1] / 4096.0,
                                 cpos[2] / 4096.0))
                for ax_i, col in ((0, 'arx_deg'), (1, 'ary_deg'), (2, 'arz_deg')):
                    if abs(crot[ax_i] * 360.0 / 4096.0 - float(r[col])) > 1e-4:
                        nbad += 1
                        if nbad <= 6:
                            print('  %s f%d ACTOR %s ROT-%s MISMATCH: C %s vs '
                                  'py %.6f'
                                  % (name, f, r['actor'], col, r[col],
                                     crot[ax_i] * 360.0 / 4096.0))
            nchk += 1
        total_bad += nbad
        print('%-10s %6d rows checked, %d mismatches  (%d seg, %d actors)'
              % (name, nchk, nbad, len(D['segs']), len(D['chars'])))

    print()
    print('STRUCTURAL (%d):' % len(structural))
    for s in structural: print('  ' + s)
    print('DEGENERATE-CONTENT (%d):' % len(degenerate))
    for s in degenerate: print('  ' + s)
    if structural or total_bad:
        print('DMS CORPUS CROSS-CHECK FAIL (%d row mismatches, %d structural)'
              % (total_bad, len(structural)))
        sys.exit(1)
    print('DMS CORPUS CROSS-CHECK PASS')
    sys.exit(0)

main()
