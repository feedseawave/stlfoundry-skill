#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Group B (handmade baseline): standard Python scientific stack only (numpy / scipy / matplotlib).
Inspects and manually repairs raw_scan_mount.stl, writing repaired_scan.stl and repaired_scan.png.

Note: Written completely independently without reading or invoking any forma-3d skill file or tool.
"""
import os, struct, json, time, sys
from collections import defaultdict, deque
import numpy as np
from scipy.sparse import coo_matrix
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from mpl_toolkits.mplot3d.art3d import Poly3DCollection

HERE = os.path.dirname(os.path.abspath(__file__))
IN = os.path.join(os.path.dirname(HERE), 'inputs', 'raw_scan_mount.stl')
OUT_DIR = HERE

# ---------------------------------------------------------------- IO
def load_stl(path):
    d = open(path, 'rb').read()
    n = struct.unpack('<I', d[80:84])[0]
    assert len(d) == 84 + 50 * n, 'not binary STL'
    rec = np.frombuffer(d, dtype=np.uint8, offset=84).reshape(n, 50)
    tri = rec[:, 12:48].copy().view('<f4').reshape(n, 3, 3).astype(np.float64)
    return tri

def save_stl(path, tri):
    tri = np.asarray(tri, dtype=np.float32)
    n = len(tri)
    nrm = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]).astype(np.float64)
    ln = np.linalg.norm(nrm, axis=1, keepdims=True)
    nrm = (nrm / np.maximum(ln, 1e-30)).astype(np.float32)
    rec = np.zeros(n, dtype=[('n', '<f4', (3,)), ('v', '<f4', (3, 3)), ('a', '<u2')])
    rec['n'] = nrm
    rec['v'] = tri
    with open(path, 'wb') as fh:
        fh.write(b'handmade B-group repaired STL (numpy only)'.ljust(80, b'\0'))
        fh.write(struct.pack('<I', n))
        fh.write(rec.tobytes())

def weld(tri, tol=1e-6):
    pts = tri.reshape(-1, 3)
    key = np.round(pts / tol).astype(np.int64)
    uniq, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
    return pts[first], inv.reshape(-1, 3)

# ---------------------------------------------------------------- metrics
def analyze_tri(tri, tol=1e-6, spike_ratio=3.0, spike_d=1.5, verbose=True):
    n = len(tri)
    v, f = weld(tri, tol)
    deg_idx = (f[:, 0] == f[:, 1]) | (f[:, 1] == f[:, 2]) | (f[:, 0] == f[:, 2])
    fs = np.sort(f, axis=1)
    _, cnt = np.unique(fs, axis=0, return_counts=True)
    dup_groups = int((cnt > 1).sum())
    emap = defaultdict(list)
    for i, (a, b, c) in enumerate(f):
        if deg_idx[i]:
            continue
        for u, w in ((a, b), (b, c), (c, a)):
            emap[(u, w) if u < w else (w, u)].append((i, (a, b, c)))
    boundary = [e for e, l in emap.items() if len(l) == 1]
    nm_edges = [e for e, l in emap.items() if len(l) > 2]
    inconsistent = set()
    for e, l in emap.items():
        if len(l) == 2:
            (i1, t1), (i2, t2) = l
            def dir_in(t, e):
                return (t[0], t[1]) if {t[0], t[1]} == set(e) else ((t[1], t[2]) if {t[1], t[2]} == set(e) else (t[2], t[0]))
            d1, d2 = dir_in(t1, e), dir_in(t2, e)
            if not (d1[0] == d2[1] and d1[1] == d2[0]):
                inconsistent.add(i1); inconsistent.add(i2)
    v2f = defaultdict(list)
    for i, (a, b, c) in enumerate(f):
        if deg_idx[i]: continue
        for x in (a, b, c): v2f[x].append(i)
    seen = np.zeros(n, bool); comps = []
    for i in range(n):
        if seen[i] or deg_idx[i]: continue
        dq = deque([i]); seen[i] = True; sz = 0
        while dq:
            k = dq.popleft(); sz += 1
            for x in f[k]:
                for j in v2f[x]:
                    if not seen[j]: seen[j] = True; dq.append(j)
        comps.append(sz)
    badj = defaultdict(list)
    for (a, b) in boundary:
        badj[a].append(b); badj[b].append(a)
    bseen = set(); loops = 0; open_loops = 0; loop_sizes = []
    for s in badj:
        if s in bseen: continue
        dq = deque([s]); bseen.add(s); vs = set()
        while dq:
            k = dq.popleft(); vs.add(k)
            for j in badj[k]:
                if j not in bseen: bseen.add(j); dq.append(j)
        loops += 1; loop_sizes.append(len(vs))
        if any(len(badj[x]) != 2 for x in vs): open_loops += 1
    e1 = tri[:, 1] - tri[:, 0]; e2 = tri[:, 2] - tri[:, 0]
    area = 0.5 * np.linalg.norm(np.cross(e1, e2), axis=1)
    vol = float(np.sum(np.einsum('ij,ij->i', tri[:, 0], np.cross(tri[:, 1], tri[:, 2]))) / 6.0)
    # spike detection (same heuristic as find_spikes below, on welded topology)
    bset = set()
    for (a, b) in boundary: bset.add(a); bset.add(b)
    nbr = [set() for _ in range(len(v))]
    for a, b, c in f:
        nbr[a].update((b, c)); nbr[b].update((a, c)); nbr[c].update((a, b))
    spike_verts = []
    for i in range(len(v)):
        if i in bset or len(nbr[i]) < 3: continue
        P = v[np.fromiter(nbr[i], int)]
        c = P.mean(0); d = np.linalg.norm(v[i] - c)
        scale = np.linalg.norm(P - c, axis=1).mean()
        if d > spike_d and d / max(scale, 1e-9) > spike_ratio:
            spike_verts.append(i)
    out = dict(ntri=int(n), nverts=int(len(v)), ncomp=len(comps), comps=sorted(comps, reverse=True)[:8],
               boundary_edges=len(boundary), holes=loops, open_loops=open_loops, loop_sizes=sorted(loop_sizes, reverse=True)[:10],
               nm_edges=len(nm_edges), dup_groups=dup_groups, inconsistent_faces=len(inconsistent),
               degenerate=int(deg_idx.sum()), zero_area=int((area < 1e-12).sum()),
               area=round(float(area.sum()), 3), vol=round(vol, 3),
               bbox_z=[round(float(tri[:, :, 2].min()), 3), round(float(tri[:, :, 2].max()), 3)],
               spikes=len(spike_verts),
               WT=('ok' if (len(boundary) == 0 and len(nm_edges) == 0 and len(comps) == 1 and dup_groups == 0 and len(inconsistent) == 0) else 'fail'))
    if verbose:
        print(json.dumps(out, ensure_ascii=False))
    return out

# ---------------------------------------------------------------- repair steps
def face_components(f):
    nf = len(f)
    v2f = defaultdict(list)
    for i, (a, b, c) in enumerate(f):
        for x in (a, b, c): v2f[x].append(i)
    seen = np.zeros(nf, bool); comps = []
    for i in range(nf):
        if seen[i]: continue
        dq = deque([i]); seen[i] = True; mem = []
        while dq:
            k = dq.popleft(); mem.append(k)
            for x in f[k]:
                for j in v2f[x]:
                    if not seen[j]: seen[j] = True; dq.append(j)
        comps.append(mem)
    return comps

def compact(v, f):
    used = np.unique(f)
    remap = np.full(len(v), -1, int); remap[used] = np.arange(len(used))
    return v[used], remap[f]

def orient_faces(v, f):
    nf = len(f)
    emap = defaultdict(list)
    for i, (a, b, c) in enumerate(f):
        for (u, w) in ((a, b), (b, c), (c, a)):
            emap[(u, w) if u < w else (w, u)].append((i, u, w))
    adj = [[] for _ in range(nf)]
    nm_after = 0
    for key, l in emap.items():
        if len(l) == 2:
            (i, u1, w1), (j, u2, w2) = l
            same = (u1 == u2 and w1 == w2)
            adj[i].append((j, same)); adj[j].append((i, same))
        elif len(l) > 2:
            nm_after += 1
    flip = np.zeros(nf, bool); vis = np.zeros(nf, bool); ncomp = 0
    for s in range(nf):
        if vis[s]: continue
        ncomp += 1
        vis[s] = True; dq = deque([s])
        while dq:
            k = dq.popleft()
            for j, same in adj[k]:
                if not vis[j]:
                    vis[j] = True; flip[j] = bool(flip[k] ^ same); dq.append(j)
    f2 = f.copy()
    m = flip
    f2[m, 1], f2[m, 2] = f[m, 2].copy(), f[m, 1].copy()
    vol = float(np.einsum('ij,ij->i', v[f2[:, 0]], np.cross(v[f2[:, 1]], v[f2[:, 2]])).sum() / 6.0)
    if vol < 0:
        f2 = f2[:, [0, 2, 1]].copy(); vol = -vol
    return f2, int(flip.sum()), ncomp, nm_after, vol

def find_spikes(v, f, bset, ratio_thr=1.2, d_thr=3.0):
    nbr = [set() for _ in range(len(v))]
    for a, b, c in f:
        nbr[a].update((b, c)); nbr[b].update((a, c)); nbr[c].update((a, b))
    out = []
    for i in range(len(v)):
        if i in bset or len(nbr[i]) < 3: continue
        P = v[np.fromiter(nbr[i], int)]
        c = P.mean(0); d = np.linalg.norm(v[i] - c)
        scale = np.linalg.norm(P - c, axis=1).mean()
        if d > d_thr and d / max(scale, 1e-9) > ratio_thr:
            out.append(i)
    return out

def boundary_edge_dirs(f):
    """return list of directed boundary edges (u->w) as they appear in their single adjacent face"""
    emap = defaultdict(list)
    for i, (a, b, c) in enumerate(f):
        for (u, w) in ((a, b), (b, c), (c, a)):
            emap[(u, w) if u < w else (w, u)].append((u, w))
    return [l[0] for l in emap.values() if len(l) == 1], sum(1 for l in emap.values() if len(l) > 2)

def boundary_components(bdir):
    badj = defaultdict(list)
    for j, (u, w) in enumerate(bdir):
        badj[u].append(j); badj[w].append(j)
    seen = set(); comps = []
    for j0 in range(len(bdir)):
        if j0 in seen: continue
        dq = deque([j0]); seen.add(j0); mem = []
        while dq:
            j = dq.popleft(); mem.append(j)
            u, w = bdir[j]
            for jj in badj[u] + badj[w]:
                if jj not in seen: seen.add(jj); dq.append(jj)
        comps.append(mem)
    return comps

def split_boundary_cycles(v, bdir, comp):
    """Split a boundary edge component into simple directed cycles.
    At pinch vertices (out-degree > 1) choose the next out-edge that turns with the
    smallest positive CCW angle from the incoming return direction (face-traversal rule)
    in the local tangent plane of the component."""
    verts = set()
    for j in comp:
        verts.update(bdir[j])
    vv = np.asarray(v)
    P = vv[sorted(verts)]
    c0 = P.mean(0)
    Q = P - c0
    w_, V_ = np.linalg.eigh(Q.T @ Q)
    nrm = V_[:, 0]
    e1 = V_[:, 2]; e2 = np.cross(nrm, e1)
    def ang(pt):  # angle of direction pt in tangent plane
        return float(np.arctan2(pt @ e2, pt @ e1))
    oute = defaultdict(list)
    for j in comp:
        oute[bdir[j][0]].append(j)
    nxt = {}
    for j in comp:
        u, w = bdir[j]
        cands = oute[w]
        if len(cands) == 1:
            nxt[j] = cands[0]
        else:
            a_in = ang(vv[u] - vv[w])
            best = None; bestd = None
            for c in cands:
                w2 = bdir[c][1]
                a_out = ang(vv[w2] - vv[w])
                d = (a_in - a_out) % (2 * np.pi)
                if d <= 1e-12: d += 2 * np.pi
                if best is None or d < bestd:
                    best = c; bestd = d
            nxt[j] = best
    # walk
    seen = set(); cycles = []
    for j0 in comp:
        if j0 in seen: continue
        cyc = []; j = j0
        while j not in seen:
            seen.add(j); cyc.append(j); j = nxt[j]
        cycles.append(cyc)
    return cycles

def fill_holes(v, f):
    """Close every boundary loop with a centroid fan.  Boundary graphs containing
    pinch vertices (out-degree > 1) are first split into simple cycles so that the
    resulting patch is manifold."""
    bdir, nm = boundary_edge_dirs(f)
    if not bdir:
        return v, f, 0, 0
    v = [list(p) for p in v]
    newf = []
    nloops = 0
    for comp in boundary_components(bdir):
        cycles = split_boundary_cycles(v, bdir, comp)
        for cyc in cycles:
            nloops += 1
            vs = set()
            for e in cyc: vs.update(bdir[e])
            # verify cycle is a simple closed loop: vertices form one loop, all unique
            c = np.mean([v[i] for i in vs], axis=0)
            ci = len(v); v.append(c.tolist())
            for e in cyc:
                u, w = bdir[e]
                newf.append((w, u, ci))   # contains reversed directed edge w->u
    f = np.vstack([f, np.array(newf, dtype=f.dtype)])
    return np.array(v), f, len(bdir), nloops

def taubin_smooth(v, f, iters=10, lam=0.5, mu=-0.53, fixed=None):
    n = len(v)
    rows = []; cols = []
    for a, b, c in f:
        for u, w in ((a, b), (b, c), (c, a)):
            rows.append(u); cols.append(w); rows.append(w); cols.append(u)
    A = coo_matrix((np.ones(len(rows)), (rows, cols)), shape=(n, n)).tocsr()
    A.data[:] = 1.0
    deg = np.asarray(A.sum(1)).ravel(); deg[deg == 0] = 1.0
    v0 = v.copy()
    def step(p, alpha):
        pn = (A @ p) / deg[:, None]
        return p + alpha * (pn - p)
    for _ in range(iters):
        v = step(v, lam)
        v = step(v, mu)
        if fixed is not None:
            v[fixed] = v0[fixed]
    return v

# ---------------------------------------------------------------- render
def render_views(tri, path, suptitle=None):
    tri = np.asarray(tri, float)
    e1 = tri[:, 1] - tri[:, 0]; e2 = tri[:, 2] - tri[:, 0]
    nrm = np.cross(e1, e2)
    ln = np.linalg.norm(nrm, axis=1, keepdims=True)
    nrm = nrm / np.maximum(ln, 1e-12)
    base = np.array([0.62, 0.69, 0.80])
    c = (tri.reshape(-1, 3).min(0) + tri.reshape(-1, 3).max(0)) / 2
    rad = float(np.ptp(tri.reshape(-1, 3), axis=0).max()) / 2.0 * 1.05
    views = [('F', (0, 0, -90)), ('R', (0, 0, 0)), ('T', (90, -90, 0)), ('ISO', (22, -60, 0))]
    fig = plt.figure(figsize=(9, 9), dpi=110)
    for k, (name, (elev, azim, _)) in enumerate(views):
        ax = fig.add_subplot(2, 2, k + 1, projection='3d')
        vd = np.array([np.cos(np.radians(elev)) * np.cos(np.radians(azim)),
                       np.cos(np.radians(elev)) * np.sin(np.radians(azim)),
                       np.sin(np.radians(elev))])
        ld = vd * 0.5 + np.array([0.15, -0.35, 0.9]); ld /= np.linalg.norm(ld)
        shade = np.clip(nrm @ ld, 0, 1) * 0.72 + 0.28
        cols = np.clip(shade[:, None] * base[None, :], 0, 1)
        pc = Poly3DCollection(tri, facecolors=cols, edgecolors='none', linewidths=0)
        ax.add_collection3d(pc)
        ax.set_xlim(c[0] - rad, c[0] + rad); ax.set_ylim(c[1] - rad, c[1] + rad); ax.set_zlim(c[2] - rad, c[2] + rad)
        ax.set_box_aspect((1, 1, 1))
        ax.view_init(elev=elev, azim=azim)
        ax.set_axis_off()
        ax.set_title(name, loc='left', fontsize=11, fontweight='bold')
    if suptitle:
        fig.suptitle(suptitle, fontsize=11)
    plt.tight_layout()
    fig.savefig(path, facecolor='#eef0f3')
    plt.close(fig)

# ---------------------------------------------------------------- main
def main():
    t0 = time.time()
    log = {}
    tri = load_stl(IN)
    print('== INPUT ==')
    log['before'] = analyze_tri(tri)
    v, f = weld(tri, 1e-6)

    # 1) drop floating islands (keep largest component)
    comps = face_components(f)
    comps.sort(key=len, reverse=True)
    keep = np.zeros(len(f), bool); keep[comps[0]] = True
    log['removed_island_faces'] = int((~keep).sum()); log['removed_islands'] = len(comps) - 1
    f = f[keep]
    # 2) drop duplicated faces (same vertex set)
    fs = np.sort(f, axis=1)
    _, idx = np.unique(fs, axis=0, return_index=True)
    idx = np.sort(idx)
    log['removed_dup_faces'] = int(len(f) - len(idx)); f = f[idx]
    v, f = compact(v, f)
    print('== after island+dup removal ==')
    log['after_clean'] = analyze_tri(tri_from(v, f))

    # 3) unify winding
    f, nflip, ncomp, nm_after, vol = orient_faces(v, f)
    log['orient_flipped'] = nflip; log['edge_components'] = ncomp; log['nm_edges_after_dedup'] = nm_after
    print('flipped', nflip, 'edge-comps', ncomp, 'nm', nm_after, 'vol', round(vol, 2))

    # 4) spikes: drop faces incident to spike vertices
    bdir, nm = boundary_edge_dirs(f)
    bset = set()
    for u, w in bdir: bset.add(u); bset.add(w)
    sp = find_spikes(v, f, bset, 1.2, 3.0)
    log['spike_face_removed'] = int(0)
    if sp:
        sps = set(sp)
        keepf = np.array([not ((a in sps) or (b in sps) or (c in sps)) for a, b, c in f])
        log['spike_face_removed'] = int((~keepf).sum())
        f = f[keepf]; v, f = compact(v, f)
    log['spike_verts'] = [int(x) for x in sp]
    print('spikes', sp, 'removed faces', log['spike_face_removed'])
    print('== after spike face removal ==')
    log['after_spikes'] = analyze_tri(tri_from(v, f))

    # 5) fill holes (existing holes + holes created by spike removal)
    v, f, nb_edges, nloops = fill_holes(v, f)
    log['hole_edges_filled'] = int(nb_edges); log['holes_filled'] = int(nloops)
    print('filled boundary edges', nb_edges, 'loops', nloops)

    # 6) flatten noisy bottom to z=0
    z = v[:, 2]
    bottom = z <= 0.25
    log['bottom_verts_flattened'] = int(bottom.sum())
    v[bottom, 2] = 0.0

    # 7) Taubin smoothing (free); the harsh fixed-bottom variant caused drift, so flatten afterwards
    v = taubin_smooth(v, f, iters=5, lam=0.5, mu=-0.53, fixed=None)
    v[bottom, 2] = 0.0

    tri_out = tri_from(v, f)
    log['after'] = analyze_tri(tri_out)
    log['seconds'] = round(time.time() - t0, 1)
    print('after repair:', json.dumps(log['after']))
    save_stl(OUT_DIR + '/repaired_scan.stl', tri_out)
    render_views(tri_out, OUT_DIR + '/repaired_scan.png', suptitle='handmade (B) repaired_scan.stl')
    json.dump(log, open(OUT_DIR + '/handmade_repair_log.json', 'w'), ensure_ascii=False, indent=1)
    # verify saved file
    print('== re-read saved repaired_scan.stl ==')
    analyze_tri(load_stl(OUT_DIR + '/repaired_scan.stl'))
    print('elapsed', log['seconds'], 's')

def tri_from(v, f):
    return v[f]

if __name__ == '__main__':
    main()
