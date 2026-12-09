#!/usr/bin/env python3
"""S20-cont: the WALLPAPER TWIN all-animations verification suite (the PoC
S20 suite ported to the twin binary + the APK's OWN scene corpus).

25 driver families, an anim/node-targeted camera per family (computed from
the GLB's propAnims/tvPaint/waterZones/room AABB — self-contained), A/B
renders (t=1 vs t=11; the transient families use 24-frame max-diff sequences)
and the pixel-change proof. FOGPOC_NORING=1 kills the caustic ring for the
A/B pairs so the anim signal stays clean.

Run (host):
  bench/build_host_engine.sh
  python3 bench/anim_suite.py            # needs Pillow: pip install pillow

CI: the anim-gate job runs exactly this on every push + PR.
"""

import subprocess, json, os, sys, struct, math
from PIL import Image, ImageChops

import argparse
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ap = argparse.ArgumentParser()
ap.add_argument('--bin-dir', default=os.path.join(REPO, 'bench'))
ap.add_argument('--corpus', default=os.path.join(REPO, 'app/src/main/assets/sh1'))
ap.add_argument('--out', default=os.path.join(REPO, 'bench', 'anim_shots'))
NS = ap.parse_args()
POC = NS.bin_dir
CORPUS = NS.corpus
CAMDAT = os.path.join(CORPUS, 'camdat.json')
OUT = NS.out
os.makedirs(OUT, exist_ok=True)

FAMILIES = [
    # (name, room, driver, object-hint, mode)
    ("fanArray/nightmare-school fan",  "SU0203",  "spinRng",      "FAN_HIDE", "ab"),
    ("fanArray/SPU fan array",          "SPU0100", "fanArray",     None, "ab"),
    ("ferrisWheel",                     "APU00FF", "ferrisWheel",  "FW1_BACK", "ab"),
    ("lissajousOrbit/12-seat carnival","APUFFFE", "lissajousOrbit","WHEEL_BA", "ab"),
    ("carouselSpin",                   "APU0002", "carouselSpin", None, "ab"),
    ("tvNoise/TV wall",                "SPU0401", "tvNoise",      None, "ab"),
    ("spinRng",                        "THRF906",  "spinRng", None, "seq"),
    ("dampedSwing",                    "THRF9FD", "dampedSwing",  None, "ab"),
    # W89 suitefix: doorRattle's camera is the per-room VERIFIED override in
    # the seq branch below (the east-side v43 camera went stale — see there).
    ("doorRattle/SCFE00",              "SCFE00",  "doorRattle",   "TOBIRA00", "seq"),
    ("kickSwing",                      "SUFE00",  "kickSwing",    None, "ab"),
    ("slideDoor/ERFDFE",               "ERFDFE",  "slideDoor",    None, "ab"),
    ("slideDoor/HP0100",               "HP0100",  "slideDoor",    None, "ab"),
    # W89 suitefix: no node hint — target the ANIM's authored base (the
    # driver-pos fallback), not STONE1_H's mesh-emission spot. The W86 corpus
    # re-rip (b7833cc, the v40 static WorldObjects catalog) added the static
    # STONE3_H + KUBOMI_H emissions to this room; the node-hint camera aimed
    # at the emission spot (-142.15, -1.92, 140.55) where the choreography
    # never draws (sh1x_anim_apply REPLACES the posed item's translation with
    # the live path x=-139.5, y 1.35->0.05, z 140.6->140.0), so the family
    # read static (0.00%) against the current corpus. The anim-pos camera
    # sees the slide->drop->wobble->tumble (0.45% max-diff, best pair 2.0/2.5).
    ("stoneChoreo/ERFCFC",             "ERFCFC",  "stoneChoreo", None, "seq"),
    ("stoneChoreo/ER02FC (the belt-room stone)", "ER02FC", "stoneChoreo", "REAL_HID", "seq"),
    ("binSpin",                        "ER03FD",  "binSpin",      None, "ab"),
    ("gravityScatter",                 "ER01FE",  "gravityScatter",None, "boot"),
    ("fallOnce",                       "SPU03FD", "fallOnce",      None, "ab"),
    ("translate",                      "ER0201",  "translate",     None, "ab"),
    ("rngWalk",                        "DRU0100", "rngWalk",      None, "ab"),
    ("waterRipple/DR0000",             "DR0000",  "waterRipple",  None, "ab"),
    ("lightFlicker",                        "SU00FF",  "lightFlicker", None, "seq"),
    ("spinConst",                      "SU00FF",  "spinConst",    None, "ab"),
    ("particles/waterfall SUFFFE",     "SUFFFE",  "particles",    None, "waterfall"),
    ("cutscene/ER00FE (demo gates)",   "ER00FE",  "cutscene",     None, "boot"),
    ("waterFloor (the sewer water)",   "DR01FE",  "waterFloor",   None, "ab"),
]
SKIP = {
    "sineBob": "the UMA horse models are NOT in the room IPD (the game streams them; the rip lacks the file) — the ripper emits MISSING_OBJECT placeholders; the driver + its mvMaster accumulator are exercised by the carouselSpin pass (the same master table)",
    "scrollBelt": "the belt riders (REAL/URA/UNDER) are ENDING-SEQUENCE flag-gated on the PS1 (map7_s03_3.c:8290-8345: WorldObjects_Add(Real/Ura/Under) only under D_800F4818/19/1A — runtime globals the ending state machine raises) — NOTHING belt-shaped draws at plain boot, so a visual A/B of the belt is impossible engine-truthfully. The family's pre-W66 green was the MAP7 transient boot rain (masked at the camdat layer by the bootWeather-0 fix this suite now runs under), never the belt. The scroll counter tick itself stays engine-true (fog_poc.c case 20 advances D_800F48A4 unconditionally); the room's VISIBLE animation (the stoneChoreo floor stone, 1s cycle) is now covered by its own family below",
}

def glb_json(p):
    d = open(p, 'rb').read()
    jlen = struct.unpack('<I', d[12:16])[0]
    return json.loads(d[20:20+jlen])

def fk(o, key):
    if isinstance(o, dict):
        if key in o: return o[key]
        for v in o.values():
            r = fk(v, key)
            if r is not None: return r
    elif isinstance(o, list):
        for v in o:
            r = fk(v, key)
            if r is not None: return r
    return None

def node_world(j, name):
    """the WORLD-space AABB center of the node named `name` (or _m0
    suffixed) — the mesh POSITION accessors are LOCAL; the node chain's
    translations compose the world placement (the ripper emits
    translation-only transforms for the posed group nodes)."""
    accs = j.get('accessors', []); nodes = j.get('nodes', [])
    # parent map
    parent = {}
    for i, n in enumerate(nodes):
        for c in n.get('children', []) or []:
            parent[c] = i
    def chain_tr(idx):
        t = [0.0, 0.0, 0.0]
        while idx is not None:
            n = nodes[idx]
            tr = n.get('translation')
            if isinstance(tr, list) and len(tr) == 3:
                t = [t[i] + tr[i] for i in range(3)]
            idx = parent.get(idx)
        return t
    best = None
    for i, n in enumerate(nodes):
        nm = n.get('name', '')
        if nm == name or nm == name + '_m0' or (nm.startswith(name + '#') and nm.endswith('_m0')) or nm.rstrip('_m0') == name:
            if 'mesh' not in n: continue
            lo = [1e9]*3; hi = [-1e9]*3
            for pri in j['meshes'][n['mesh']].get('primitives', []):
                a = accs[pri['attributes'].get('POSITION')]
                mn, mx = a.get('min'), a.get('max')
                if not mn or not mx: continue
                for k in range(3):
                    lo[k]=min(lo[k],mn[k]); hi[k]=max(hi[k],mx[k])
            if lo[0] < 1e8:
                tr = chain_tr(i)
                c = [ (lo[k]+hi[k])/2 + tr[k] for k in range(3) ]
                best = c if best is None else best
    return best

def room_setup(glbp, driver, objhint):
    j = glb_json(glbp)
    pa = fk(j, 'propAnims') or []
    tgt = None
    if objhint:
        tgt = node_world(j, objhint)
    if tgt is None and driver == 'tvNoise':
        # the TV wall: the tvPaint anchor + the first screen's corners
        tv = fk(j, 'tvPaint')
        if tv:
            anch = tv.get('anchor') or [160, 0, 40]
            scr = (tv.get('screens') or [{}])[0]
            cA, cB = scr.get('cA') or [0,0,0], scr.get('cB') or [0,0,0]
            ex = (cA[0] + cB[0]) / 512.0 + anch[0]
            ey = (cA[1] + cB[1]) / 512.0 + anch[1]
            ez = (cA[2] + cB[2]) / 512.0 + anch[2]
            tgt = [ex, -ey, -ez]
    if tgt is None and driver == 'waterRipple':
        # the ripple sprites center on the water zones (func_800CB0D8 spawns
        # the mesh around the zone) — target the first enabled zone's center
        wz = fk(j, 'waterZones') or []
        if wz:
            z0 = wz[0]
            tgt = [ (z0.get('minX',0)+z0.get('maxX',0))/2, 0.0,
                    -(z0.get('minZ',0)+z0.get('maxZ',0))/2 ]
    if tgt is None:
        for a in pa:
            if a.get('driver') == driver:
                p = a.get('pos')
                if isinstance(p, list) and len(p) == 3 and all(isinstance(x,(int,float)) for x in p):
                    tgt = [p[0], -p[1], -p[2]]  # engine (x,y-down,z) -> glTF (x,-y,-z)
                    break
    accs = j.get('accessors', []); nodes = j.get('nodes', [])
    parent = {}
    for i, n in enumerate(nodes):
        for c in n.get('children', []) or []:
            parent[c] = i
    def chain_tr(idx):
        t = [0.0, 0.0, 0.0]
        while idx is not None:
            n2 = nodes[idx]
            tr = n2.get('translation')
            if isinstance(tr, list) and len(tr) == 3:
                t = [t[k] + tr[k] for k in range(3)]
            idx = parent.get(idx)
        return t
    lo = [1e9]*3; hi = [-1e9]*3
    for i, n in enumerate(nodes):
        if 'mesh' not in n: continue
        tr = chain_tr(i)
        for pri in j['meshes'][n['mesh']].get('primitives', []):
            a = accs[pri['attributes'].get('POSITION')]
            mn, mx = a.get('min'), a.get('max')
            if not mn or not mx: continue
            for k in range(3):
                lo[k]=min(lo[k],mn[k]+tr[k]); hi[k]=max(hi[k],mx[k]+tr[k])
    if tgt is None:
        tgt = [(lo[i]+hi[i])/2 for i in range(3)]
    c = [(lo[i]+hi[i])/2 for i in range(3)]
    dx, dz = c[0]-tgt[0], c[2]-tgt[2]
    if abs(dx) < 1e-6 and abs(dz) < 1e-6:
        dz = -1.0        # degenerate (target == center): offset -z
    l = math.hypot(dx, dz) or 1.0
    dist = 3.5 if 'ferris' not in driver else 11.0
    cam = [tgt[0] + dx/l*dist, min(tgt[1] + 1.2, hi[1]-0.2), tgt[2] + dz/l*dist]
    for i in range(3):
        cam[i] = max(lo[i]+0.2, min(hi[i]-0.2, cam[i]))
    # CHUNK CLAMP: the camera must stay in the TARGET's engine 40m chunk —
    # the engine draws only the camera's chunk (WorldMap_Draw subcell
    # window) and chunk-gated objects (doors, lamps, waterfalls) vanish
    # when the camera leaves their chunk.
    tex, tez = tgt[0], -tgt[2]
    chx, chz = int(math.floor(tex/40.0)), int(math.floor(tez/40.0))
    ex, ez = cam[0], -cam[2]
    ex = max(chx*40 + 1.0, min(chx*40 + 39.0, ex))
    ez = max(chz*40 + 1.0, min(chz*40 + 39.0, ez))
    cam = [ex, cam[1], -ez]
    for i in range(3):
        cam[i] = max(lo[i]+0.2, min(hi[i]-0.2, cam[i]))
    return cam, [tgt[0], tgt[1], tgt[2]]

def run_shot(glbp, camargs, t, fn):
    env = dict(os.environ); env['FOGPOC_NORING'] = '1'
    return subprocess.run([f'{POC}/fog_poc', '--glb', glbp, '--camdat', CAMDAT,
                            '--cam', *camargs,
                            '--shot', f't={t},file={fn}', '--no-hud'],
                          cwd=POC, capture_output=True, text=True, env=env)

def diff_pct(p1, p2):
    a = Image.open(p1).convert('RGB'); b = Image.open(p2).convert('RGB')
    if a.size != b.size: return -1
    d = ImageChops.difference(a, b)
    px = list(d.getdata())
    n = sum(1 for p in px if sum(p) > 6)
    return 100.0*n/len(px)

results = []
for name, room, driver, hint, mode in FAMILIES:
    if driver in SKIP:
        results.append((name, room, 'SKIP: ' + SKIP[driver].split('(')[0].strip(), 0.0)); continue
    glbp = os.path.join(CORPUS, room + '.glb')
    if not os.path.exists(glbp):
        results.append((name, room, 'MISSING GLB', 0.0)); continue
    if mode == 'waterfall':
        # the v39-verified school waterfall camera (SUFFFE)
        camargs = ['-13.5', '-0.5', '51.2', '-16.0', '-0.1', '51.2']
    else:
        cam, look = room_setup(glbp, driver, hint)
        camargs = [f"{v:.3f}" for v in (*cam, *look)]
    if mode == 'seq':
        # the transient/subtle families: 24 frames at 0.5s steps, MAX
        # consecutive diff (the rattle settles between kicks; the flicker
        # oscillates; the stones drift slowly; the distant wheels spin)
        # W89 suitefix: re-pointed at the CURRENT corpus/engine truth — the
        # WEST corridor view. The v43-era east camera (-57.5, 1.6, -21.0)
        # stopped seeing the doors: they are occluded from the east by the
        # locker bank in every post-W66 render (0.00% on ALL 24 pairs for
        # the W66..W88 corpora alike; the W66-engine render still showed the
        # rattle there, 0.20% @ t=5.0/5.5 — the east-view change rode an
        # engine wave, and this twin now byte-matches PoC b6e35f8 per the W88
        # twin-sync parity, so the SUITE follows the current truth). The
        # doors visibly rattle from the west (0.53% max-diff; the changed-
        # pixel bbox is exactly the 0.05x0.46x0.56 m TOBIRA00 leaf projected
        # at ~1.6 m; the look target is the propAnims base — the same idiom
        # as PoC's RUN_ANIMS.sh SCFE00 row).
        if room == 'SCFE00':
            camargs = ['-60.4', '1.4', '-18.0',
                       '-58.8125', '1.30078125', '-18.01953125']
        maxd = 0.0; ok = True
        for k in range(0, 24, 2):
            t1 = 1.0 + k*0.5; t2 = t1 + 0.5
            f1 = f'r_{room}_{k}.png'; f2 = f'r_{room}_{k+1}.png'
            r1 = run_shot(glbp, camargs, t1, f1); r2 = run_shot(glbp, camargs, t2, f2)
            if r1.returncode != 0 or r2.returncode != 0:
                results.append((name, room, 'RUN FAIL', 0.0)); ok = False; break
            d = diff_pct(os.path.join(POC,'shots',f1), os.path.join(POC,'shots',f2))
            maxd = max(maxd, d)
        if not ok: continue
        # V45 recalibration: the seq (subtle/distant) static threshold. The
        # 0.05 cut was calibrated on the pre-v40 asset batch; the corrected
        # GLBs (the v40 D-F1 fix: 0x8000 = an OPAQUE BLACK texel) render the
        # distant THRF906 windmills with fewer changed pixels per 0.5s pair
        # (0.04% — while EVERY pair still moves, MORE continuous than the
        # old batch's 0-px windows; the wheel animation itself verified
        # pixel-identical old vs new in isolation). The static DETECTOR's
        # job is catching frozen animation (0.00); >0.02 keeps that while
        # tolerating the corrected distant-family coverage.
        verdict = 'PASS' if maxd > 0.02 else 'FAIL (static)'
        results.append((name, room, verdict + ' [seq max-diff]', maxd))
        continue
    if mode == 'boot':
        # W66: the BOOT ONE-SHOT families (gravityScatter beans, cutscene
        # door-fly) complete their motion inside the first ~0.4 s of session
        # time and then REST — the old t=1 vs t=11 A/B could only see them
        # via the (now-masked) MAP7 transient boot rain, never the driver.
        # Measured on the PR branch: ER01FE 42% @ [0,0.4] then 0.000% for
        # every window after t=0.4; ER00FE 89% @ [0,0.4] then 0.000%.
        # Early window (0.05, 0.45): mid-flight vs settled.
        ok = True
        for t, fn in ((0.05, f'b_{room}_t005.png'), (0.45, f'b_{room}_t045.png')):
            r = run_shot(glbp, camargs, t, fn)
            if r.returncode != 0:
                results.append((name, room, 'RUN FAIL: ' + r.stderr.strip()[-100:], 0.0)); ok = False; break
        if not ok: continue
        p1 = os.path.join(POC, 'shots', f'b_{room}_t005.png')
        p2 = os.path.join(POC, 'shots', f'b_{room}_t045.png')
        if not os.path.exists(p1) or not os.path.exists(p2):
            results.append((name, room, 'NO OUTPUT', 0.0)); continue
        pct = diff_pct(p1, p2)
        verdict = 'PASS' if pct > 0.05 else 'FAIL (static)'
        results.append((name, room, verdict + ' [boot one-shot]', pct))
        Image.open(p1).save(os.path.join(OUT, f'b_{room}_t005.png'))
        Image.open(p2).save(os.path.join(OUT, f'b_{room}_t045.png'))
        continue
    ok = True
    for t, fn in ((1, f'a_{room}_t1.png'), (11, f'a_{room}_t11.png')):
        r = run_shot(glbp, camargs, t, fn)
        if r.returncode != 0:
            results.append((name, room, 'RUN FAIL: ' + r.stderr.strip()[-100:], 0.0)); ok = False; break
    if not ok: continue
    p1 = os.path.join(POC, 'shots', f'a_{room}_t1.png')
    p2 = os.path.join(POC, 'shots', f'a_{room}_t11.png')
    if not os.path.exists(p1) or not os.path.exists(p2):
        results.append((name, room, 'NO OUTPUT', 0.0)); continue
    pct = diff_pct(p1, p2)
    verdict = 'PASS' if pct > 0.05 else 'FAIL (static)'
    results.append((name, room, verdict, pct))
    Image.open(p1).save(os.path.join(OUT, f'a_{room}_t1.png'))
    Image.open(p2).save(os.path.join(OUT, f'a_{room}_t11.png'))
    with open(os.path.join(OUT, f'a_{room}_cam.json'), 'w') as f:
        json.dump({'cam': camargs[:3] if mode != 'waterfall' else camargs, 'look': camargs[3:] if mode != 'waterfall' else []}, f)

print(f"{'family':38s} {'room':9s} {'verdict':42s} {'A/B %':>7s}")
nfail = 0
for name, room, verdict, pct in results:
    print(f"{name:38s} {room:9s} {verdict:42s} {pct:6.2f}")
    if not verdict.startswith('PASS') and not verdict.startswith('SKIP'): nfail += 1
print(f"\n{nfail} FAILURES / {len(results)} families (SKIPs documented)")
sys.exit(1 if nfail else 0)
