#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Group B (handmade baseline), Phase 2: fuse a 50x50x4 mm mounting baseplate
with R4 rounded corners and 4x M4 through-holes (r=2.2 at (+-18, +-18))
onto the bottom (z=0) of repaired_scan.stl.

Pure numpy/scipy implementation: planar z=4 clip of the body + filtered 2D
Delaunay triangulation for top/bottom faces + outer/hole wall stitching.
Written without reading or invoking any forma-3d skill file or tool.
"""
import os, json, time, sys
from collections import defaultdict
import numpy as np
from scipy.spatial import Delaunay, ConvexHull
from matplotlib.path import Path
import matplotlib
matplotlib.use('Agg')

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import b_repair as B   # reuse: load_stl, save_stl, weld, analyze_tri, orient_faces, face_components, compact, render_views

IN = os.path.join(HERE, 'repaired_scan.stl')
OUT = HERE
Z0 = 4.0
HW = 25.0
RC = 4.0
HOLE_R = 2.2
HOLE_C = [(18.0, 18.0), (-18.0, 18.0), (-18.0, -18.0), (18.0, -18.0)]
NARC = 8
NHOLE = 16

# ------------------------------------------------------------------ geometry helpers
def clip_above(v, f, zc):
    """Keep the part of the closed mesh with z >= zc (cut triangles at z=zc)."""
    vv = [tuple(map(float, p)) for p in v]
    key = {tuple(np.round(p, 6).tolist()): i for i, p in enumerate(v)}
    def getid(p):
        k = tuple(np.round(p, 6).tolist())
        i = key.get(k)
        if i is None:
            i = len(vv); vv.append(tuple(map(float, p))); key[k] = i
        return i
    out = []
    for tri in f:
        P = [np.array(v[a], float) for a in tri]
        zs = [p[2] for p in P]
        if min(zs) >= zc - 1e-12:
            out.append(tuple(int(a) for a in tri)); continue
        if max(zs) < zc - 1e-12:
            continue
        poly = []
        for k in range(3):
            A = P[k]; Bp = P[(k + 1) % 3]
            if A[2] >= zc - 1e-12: poly.append(A)
            if (A[2] >= zc - 1e-12) != (Bp[2] >= zc - 1e-12):
                t = (zc - A[2]) / (Bp[2] - A[2])
                Q = A + t * (Bp - A); Q[2] = zc
                poly.append(Q)
        ids = [getid(p) for p in poly]
        for k in range(1, len(ids) - 1):
            out.append((ids[0], ids[k], ids[k + 1]))
    return np.array(vv), np.array(out, dtype=np.int64)

def boundary_directed(f):
    emap = defaultdict(list)
    for i, (a, b, c) in enumerate(f):
        for u, w in ((a, b), (b, c), (c, a)):
            emap[(min(u, w), max(u, w))].append((u, w))
    return [l[0] for l in emap.values() if len(l) == 1]

def boundary_loops(f):
    bdir = boundary_directed(f)
    outd = defaultdict(list)
    for u, w in bdir: outd[u].append(w)
    assert all(len(x) == 1 for x in outd.values()), 'boundary has out-degree>1: %s' % [(k, v) for k, v in outd.items() if len(v) > 1]
    seen = set(); loops = []
    for u0 in outd:
        if u0 in seen: continue
        loop = [u0]; seen.add(u0); cur = outd[u0][0]
        while cur != u0:
            if cur in seen: break
            seen.add(cur); loop.append(cur); cur = outd[cur][0]
        loops.append(loop)
    return loops

def outer_profile(narc=NARC):
    pts = []
    corners = [(21.0, 21.0, 0, 90), (-21.0, 21.0, 90, 180), (-21.0, -21.0, 180, 270), (21.0, -21.0, 270, 360)]
    for cx, cy, a0, a1 in corners:
        for k in range(narc + 1):
            a = np.radians(a0 + (a1 - a0) * k / narc)
            pts.append((cx + RC * np.cos(a), cy + RC * np.sin(a)))
    return np.array(pts)

def hole_profile(cx, cy, r=HOLE_R, n=NHOLE):
    a = np.linspace(0, 2 * np.pi, n, endpoint=False)
    return np.stack([cx + r * np.cos(a), cy + r * np.sin(a)], 1)

def in_outer(p):
    x = np.abs(p[:, 0]); y = np.abs(p[:, 1])
    box = (x <= HW) & (y <= HW)
    corner = (x > HW - RC) & (y > HW - RC)
    inc = (x - (HW - RC)) ** 2 + (y - (HW - RC)) ** 2 <= RC * RC
    return box & (~corner | inc)

def in_holes(p):
    m = np.zeros(len(p), bool)
    for cx, cy in HOLE_C:
        m |= (p[:, 0] - cx) ** 2 + (p[:, 1] - cy) ** 2 < HOLE_R * HOLE_R
    return m

class Builder:
    def __init__(self):
        self.v = []; self.f = []; self.key = {}
    def addv(self, p):
        k = tuple(np.round(np.asarray(p, float), 5).tolist())
        i = self.key.get(k)
        if i is None:
            i = len(self.v); self.v.append(tuple(map(float, p))); self.key[k] = i
        return i
    def addf(self, a, b, c):
        self.f.append((int(a), int(b), int(c)))

def earclip(pts):
    """Ear-clipping triangulation of a simple polygon (list of 2D points). Returns index triples."""
    n = len(pts)
    if n < 3: return []
    idx = list(range(n))
    area = sum(pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1] for i in range(n))
    if area < 0: idx.reverse()
    def cross(a, b, c):
        return (pts[b][0] - pts[a][0]) * (pts[c][1] - pts[a][1]) - (pts[b][1] - pts[a][1]) * (pts[c][0] - pts[a][0])
    def pt_in_tri(p, a, b, c):
        return cross(a, b, p) >= 0 and cross(b, c, p) >= 0 and cross(c, a, p) >= 0
    tris = []
    guard = 0
    while len(idx) > 3 and guard < 100000:
        guard += 1
        m = len(idx); found = False
        for k in range(m):
            i0, i1, i2 = idx[(k - 1) % m], idx[k], idx[(k + 1) % m]
            if cross(i0, i1, i2) <= 1e-12: continue
            ok = True
            for j in idx:
                if j == i0 or j == i1 or j == i2: continue
                if pt_in_tri(j, i0, i1, i2): ok = False; break
            if ok:
                tris.append((i0, i1, i2)); idx.pop(k); found = True; break
        if not found:
            for k in range(m):
                i0, i1, i2 = idx[(k - 1) % m], idx[k], idx[(k + 1) % m]
                if abs(cross(i0, i1, i2)) <= 1e-9:
                    idx.pop(k); found = True; break
            if not found: break
    if len(idx) == 3: tris.append(tuple(idx))
    return tris

def main():
    t0 = time.time()
    log = {}
    tri = B.load_stl(IN)
    v0, f0 = B.weld(tri, 1e-6)
    print('repaired input: ntri', len(f0), 'nverts', len(v0))
    # --- 1) clip body above z=4
    vc, fc = clip_above(v0, f0, Z0)
    vc, fc = B.compact(vc, fc)
    print('clipped body (z>=4): ntri', len(fc), 'nverts', len(vc), 'zmin', vc[:, 2].min())
    loops = boundary_loops(fc)
    print('boundary loops at z=4:', [len(l) for l in loops])
    assert len(loops) == 1, 'expected one bottom boundary loop'
    main_loop = loops[0]
    assert np.all(np.abs(vc[main_loop, 2] - Z0) < 1e-9)
    rmain = np.hypot(vc[main_loop, 0], vc[main_loop, 1])
    print('main boundary loop: n=', len(main_loop), 'r range', rmain.min().round(2), rmain.max().round(2))
    main2d = vc[main_loop][:, :2]

    # --- 2) builder with clipped body
    bld = Builder()
    for p in vc: bld.addv(p)
    for a, b, c in fc: bld.addf(a, b, c)

    print('builder vertices after body:', len(bld.v), 'vs vc', len(vc))
    assert len(bld.v) == len(vc), 'builder ids must coincide with vc ids'

    outer2d = outer_profile()
    holes2d = [hole_profile(cx, cy) for cx, cy in HOLE_C]

    # --- 2b) the z=4 cross-section loop is NON-CONVEX (sawtooth r=15.5..19.1 from the clipped
    #        side-wall triangles).  A 2D Delaunay on a non-convex hole is unreliable (it produced
    #        5 bad edges in round 1).  Fix: triangulate the concavities between the loop and
    #        its CONVEX HULL with ear-clipping patches, then let the top face see a convex hole.
    hull = ConvexHull(main2d)
    hidx = list(map(int, hull.vertices))
    nloop = len(main_loop)
    steps = [((hidx[(k + 1) % len(hidx)] - hidx[k]) % nloop) for k in range(len(hidx))]
    if not all(s > 0 for s in steps):
        hidx = hidx[::-1]
        steps = [((hidx[(k + 1) % len(hidx)] - hidx[k]) % nloop) for k in range(len(hidx))]
    print('convex hull of cross-section: n=', len(hidx), 'in loop order:', all(s > 0 for s in steps))
    assert all(s > 0 for s in steps)
    hull2d = main2d[hidx]
    patch_tris = 0
    for k in range(len(hidx)):
        a = hidx[k]; bb = hidx[(k + 1) % len(hidx)]
        chain = []; i = a
        while True:
            chain.append(i)
            if i == bb: break
            i = (i + 1) % nloop
        if len(chain) <= 2: continue
        pts = main2d[chain]
        for t in earclip(pts):
            bld.addf(main_loop[chain[t[0]]], main_loop[chain[t[1]]], main_loop[chain[t[2]]])
            patch_tris += 1
    print('concavity patch triangles:', patch_tris)

    # --- 3) top face (z=4): outer - holes - convex hull of main footprint
    pts_top = np.vstack([outer2d] + holes2d + [hull2d])
    path_main = Path(hull2d)
    # de-duplicate points for Delaunay
    key = np.round(pts_top, 6)
    uniq, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
    pts_u = pts_top[first]
    dtop = Delaunay(pts_u)
    s = dtop.simplices
    cen = pts_u[s].mean(1)
    keep = in_outer(cen) & (~in_holes(cen)) & (~path_main.contains_points(cen))
    st = s[keep]
    # map uniq back to builder ids (must coincide with existing coords)
    uid2b = {}
    for kk in range(len(pts_u)):
        p3 = (pts_u[kk, 0], pts_u[kk, 1], Z0)
        uid2b[kk] = bld.addv(p3)
    for a, b, c in st:
        bld.addf(uid2b[a], uid2b[b], uid2b[c])
    print('top face triangles:', len(st))

    # --- 4) bottom face (z=0): outer - holes
    pts_bot = np.vstack([outer2d] + holes2d)
    keyb = np.round(pts_bot, 6)
    ub, fb, invb = np.unique(keyb, axis=0, return_index=True, return_inverse=True)
    pts_ub = pts_bot[fb]
    dbot = Delaunay(pts_ub)
    sb = dbot.simplices
    cenb = pts_ub[sb].mean(1)
    keepb = in_outer(cenb) & (~in_holes(cenb))
    sbot = sb[keepb]
    uid2bb = {}
    for kk in range(len(pts_ub)):
        uid2bb[kk] = bld.addv((pts_ub[kk, 0], pts_ub[kk, 1], 0.0))
    for a, b, c in sbot:
        bld.addf(uid2bb[a], uid2bb[b], uid2bb[c])
    print('bottom face triangles:', len(sbot))

    # --- 5) outer side wall
    n = len(outer2d)
    for i in range(n):
        p = outer2d[i]; q = outer2d[(i + 1) % n]
        p0 = bld.addv((p[0], p[1], 0.0)); p4 = bld.addv((p[0], p[1], Z0))
        q0 = bld.addv((q[0], q[1], 0.0)); q4 = bld.addv((q[0], q[1], Z0))
        bld.addf(p0, q0, q4); bld.addf(p0, q4, p4)
    # --- 6) hole walls (4 x NHOLE quads)
    for hp in holes2d:
        m = len(hp)
        for i in range(m):
            p = hp[i]; q = hp[(i + 1) % m]
            p0 = bld.addv((p[0], p[1], 0.0)); p4 = bld.addv((p[0], p[1], Z0))
            q0 = bld.addv((q[0], q[1], 0.0)); q4 = bld.addv((q[0], q[1], Z0))
            bld.addf(p0, p4, q4); bld.addf(p0, q4, q0)

    v = np.array(bld.v, float)
    f = np.array(bld.f, int)
    print('combined: nverts', len(v), 'ntri', len(f))
    # drop unused vertices
    v, f = B.compact(v, f)

    # --- 7) unify orientation + ensure outward
    f, nflip, ncomp, nm_after, vol = B.orient_faces(v, f)
    log['orient'] = dict(flipped=nflip, edge_components=ncomp, nm_edges=nm_after, vol=round(vol, 2))
    print('orient:', log['orient'])

    tri_out = v[f].astype(np.float32).astype(np.float64)
    log['final'] = B.analyze_tri(tri_out)
    save_path = OUT + '/modified_mount.stl'
    B.save_stl(save_path, tri_out)
    B.render_views(tri_out, OUT + '/modified_mount.png', suptitle='handmade (B) modified_mount.stl')
    log['seconds'] = round(time.time() - t0, 2)
    print('== re-read saved modified_mount.stl ==')
    log['reread'] = B.analyze_tri(B.load_stl(save_path))
    json.dump(log, open(OUT + '/handmade_boolean_log.json', 'w'), ensure_ascii=False, indent=1)
    print('elapsed', log['seconds'], 's')

if __name__ == '__main__':
    main()
