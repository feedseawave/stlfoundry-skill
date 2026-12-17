"""geomlib.py -- B-group (handmade) generic geometry / STL / verification / render utilities.

Only Python general-purpose libraries are used: numpy, scipy, PIL, matplotlib.
No forma-3d skill code is read or imported here.
"""
import struct
from collections import defaultdict

import numpy as np

# --------------------------------------------------------------------------
# 2D polygon helpers
# --------------------------------------------------------------------------

def signed_area(poly):
    p = np.asarray(poly, dtype=float)
    x, y = p[:, 0], p[:, 1]
    return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def ensure_ccw(poly):
    p = np.asarray(poly, dtype=float)
    return p if signed_area(p) > 0 else p[::-1].copy()


def ensure_cw(poly):
    p = np.asarray(poly, dtype=float)
    return p if signed_area(p) < 0 else p[::-1].copy()


def offset_polygon(poly, dist, inward=True):
    """Miter offset of a simple polygon (orientation preserved).

    inward=True  -> offset toward the polygon interior
    inward=False -> offset away from the interior (enlarge)
    """
    p = np.asarray(poly, dtype=float)
    n = len(p)
    orient = 1.0 if signed_area(p) > 0 else -1.0  # +1 CCW, -1 CW
    # For CCW polygon interior is on the left normal (-dy, dx); for CW it is on the right.
    s = orient if inward else -orient
    dirs, pts = [], []
    for i in range(n):
        a, b = p[i], p[(i + 1) % n]
        d = b - a
        L = float(np.hypot(d[0], d[1]))
        u = d / L
        nrm = s * np.array([-u[1], u[0]])
        dirs.append(u)
        pts.append(a + dist * nrm)
    out = []
    for i in range(n):
        p1, d1 = pts[i - 1], dirs[i - 1]
        p2, d2 = pts[i], dirs[i]
        den = d1[0] * d2[1] - d1[1] * d2[0]
        if abs(den) < 1e-12:
            out.append(p2)
        else:
            t = ((p2[0] - p1[0]) * d2[1] - (p2[1] - p1[1]) * d2[0]) / den
            out.append(p1 + t * d1)
    return np.array(out)


def circle_ring(center, radius, n, cw=True):
    c = np.asarray(center, dtype=float)
    th = 2.0 * np.pi * np.arange(n) / n
    if cw:
        th = -th
    return np.column_stack([c[0] + radius * np.cos(th), c[1] + radius * np.sin(th)])


# --------------------------------------------------------------------------
# 2D triangulation of polygon with holes (bridge + ear clipping)
# --------------------------------------------------------------------------

def _same_xy(p, q, eps=1e-9):
    return abs(p[0] - q[0]) < eps and abs(p[1] - q[1]) < eps


def _seg_intersect(a, b, c, d, eps=1e-12):
    """Inclusive segment intersection test (touching counts as intersecting)."""
    def cross(o, p, q):
        return (p[0] - o[0]) * (q[1] - o[1]) - (p[1] - o[1]) * (q[0] - o[0])

    def onseg(p, q, r):
        return (min(p[0], r[0]) - eps <= q[0] <= max(p[0], r[0]) + eps and
                min(p[1], r[1]) - eps <= q[1] <= max(p[1], r[1]) + eps)

    d1 = cross(c, d, a)
    d2 = cross(c, d, b)
    d3 = cross(a, b, c)
    d4 = cross(a, b, d)
    if ((d1 > eps and d2 < -eps) or (d1 < -eps and d2 > eps)) and \
       ((d3 > eps and d4 < -eps) or (d3 < -eps and d4 > eps)):
        return True
    if abs(d1) <= eps and onseg(c, d, a):
        return True
    if abs(d2) <= eps and onseg(c, d, b):
        return True
    if abs(d3) <= eps and onseg(a, b, c):
        return True
    if abs(d4) <= eps and onseg(a, b, d):
        return True
    return False


def _pt_in_poly(p, poly):
    x, y = p
    inside = False
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > y) != (y2 > y):
            xin = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
            if x < xin:
                inside = not inside
    return inside


def _bridge_visible(a, b, ring, hole, bi, remaining_holes):
    n = len(ring)
    for i in range(n):
        c, d = ring[i], ring[(i + 1) % n]
        if _same_xy(c, a) or _same_xy(d, a) or _same_xy(c, b) or _same_xy(d, b):
            continue
        if _seg_intersect(a, b, c, d):
            return False
    m = len(hole)
    for i in range(m):
        j = (i + 1) % m
        if i == bi or j == bi:
            continue
        if _seg_intersect(a, b, hole[i], hole[j]):
            return False
    for h in remaining_holes:
        mh = len(h)
        for i in range(mh):
            if _seg_intersect(a, b, h[i], h[(i + 1) % mh]):
                return False
    mid = ((a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5)
    if not _pt_in_poly(mid, [(p[0], p[1]) for p in ring]):
        return False
    return True


def _tri_cross(p0, p1, p2):
    return (p1[0] - p0[0]) * (p2[1] - p1[1]) - (p1[1] - p0[1]) * (p2[0] - p1[0])


def _pt_in_tri_strict(p, a, b, c, eps=1e-12):
    # triangle a,b,c is CCW; strictly inside (barycentric)
    v0 = (b[0] - a[0], b[1] - a[1])
    v1 = (c[0] - a[0], c[1] - a[1])
    v2 = (p[0] - a[0], p[1] - a[1])
    d00 = v0[0] * v0[0] + v0[1] * v0[1]
    d01 = v0[0] * v1[0] + v0[1] * v1[1]
    d11 = v1[0] * v1[0] + v1[1] * v1[1]
    d20 = v2[0] * v0[0] + v2[1] * v0[1]
    d21 = v2[0] * v1[0] + v2[1] * v1[1]
    den = d00 * d11 - d01 * d01
    if den <= 0:
        return False
    u = (d11 * d20 - d01 * d21) / den
    v = (d00 * d21 - d01 * d20) / den
    return u > eps and v > eps and (u + v) < 1.0 - eps


def _pt_in_tri_inclusive(p, a, b, c, eps=1e-12):
    c1 = _tri_cross(a, b, p)
    c2 = _tri_cross(b, c, p)
    c3 = _tri_cross(c, a, p)
    return c1 >= -eps and c2 >= -eps and c3 >= -eps


def ear_clip(ring, stats=None):
    """Triangulate a (possibly bridge-duplicated) CCW ring of (x, y, vid)."""
    pts = [(p[0], p[1]) for p in ring]
    vids = [p[2] for p in ring]
    idx = list(range(len(ring)))
    # remove consecutive duplicate coordinates
    changed = True
    while changed and len(idx) > 3:
        changed = False
        m = len(idx)
        for k in range(m):
            i0, i1 = idx[k - 1], idx[k]
            if _same_xy(pts[i0], pts[i1]):
                del idx[k]
                changed = True
                break
    tris = []
    eps = 1e-12
    forced = 0
    guard = 0
    while len(idx) > 3 and guard < 20 * len(idx) + 200:
        guard += 1
        m = len(idx)
        clipped = False
        # pass 1: strict ears
        for k in range(m):
            i0, i1, i2 = idx[k - 1], idx[k], idx[(k + 1) % m]
            p0, p1, p2 = pts[i0], pts[i1], pts[i2]
            if _tri_cross(p0, p1, p2) <= eps:
                continue
            blocked = False
            for j in idx:
                if j in (i0, i1, i2):
                    continue
                if _pt_in_tri_strict(pts[j], p0, p1, p2, eps):
                    blocked = True
                    break
            if not blocked:
                tris.append((vids[i0], vids[i1], vids[i2]))
                del idx[k]
                clipped = True
                break
        if clipped:
            continue
        # pass 2: allow points on the triangle boundary
        for k in range(m):
            i0, i1, i2 = idx[k - 1], idx[k], idx[(k + 1) % m]
            p0, p1, p2 = pts[i0], pts[i1], pts[i2]
            if _tri_cross(p0, p1, p2) <= eps:
                continue
            blocked = False
            for j in idx:
                if j in (i0, i1, i2):
                    continue
                if _pt_in_tri_inclusive(pts[j], p0, p1, p2, eps):
                    blocked = True
                    break
            if not blocked:
                tris.append((vids[i0], vids[i1], vids[i2]))
                del idx[k]
                clipped = True
                break
        if clipped:
            continue
        # pass 3: force clip the convex vertex with maximum cross product
        best_k, best_c = -1, 0.0
        for k in range(m):
            i0, i1, i2 = idx[k - 1], idx[k], idx[(k + 1) % m]
            c = _tri_cross(pts[i0], pts[i1], pts[i2])
            if c > best_c:
                best_c, best_k = c, k
        if best_k < 0:
            raise RuntimeError("ear clipping stuck (%d vertices left)" % len(idx))
        k = best_k
        i0, i1, i2 = idx[k - 1], idx[k], idx[(k + 1) % m]
        tris.append((vids[i0], vids[i1], vids[i2]))
        del idx[k]
        forced += 1
    if len(idx) == 3:
        i0, i1, i2 = idx
        c = _tri_cross(pts[i0], pts[i1], pts[i2])
        if c > eps:
            tris.append((vids[i0], vids[i1], vids[i2]))
        elif c < -eps:
            raise RuntimeError("final triangle is CW")
    if stats is not None:
        stats["forced_clips"] = forced
    return tris


def triangulate_with_holes(outer, holes, stats=None):
    """outer: list of (x, y, vid) CCW; holes: list of lists of (x, y, vid) (any orientation).
    Returns CCW triangles as (vid, vid, vid)."""
    ring = [tuple(v) for v in outer]
    remaining = [list(h) for h in holes]
    remaining.sort(key=lambda h: min(p[0] for p in h))
    while remaining:
        hole = remaining.pop(0)
        hxy = np.array([[p[0], p[1]] for p in hole])
        if signed_area(hxy) > 0:
            hole = hole[::-1]
        b_order = sorted(range(len(hole)), key=lambda i: hole[i][0])
        bridge = None
        for bi in b_order:
            b = hole[bi]
            cand = []
            for ai, a in enumerate(ring):
                if _same_xy(a, b):
                    continue
                d2 = (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2
                cand.append((d2, ai))
            cand.sort()
            for d2, ai in cand:
                if _bridge_visible(ring[ai], b, ring, hole, bi, remaining):
                    bridge = (ai, bi)
                    break
            if bridge is not None:
                break
        if bridge is None:
            raise RuntimeError("no visible bridge for hole with min x=%.4f" % hole[b_order[0]][0])
        ai, bi = bridge
        H = hole[bi:] + hole[:bi]
        ring = ring[:ai + 1] + H + [H[0]] + ring[ai:]
    return ear_clip(ring, stats=stats)


# --------------------------------------------------------------------------
# STL I/O
# --------------------------------------------------------------------------

def write_stl_binary(path, verts, faces, header=b"ablation3 B-group handmade STL"):
    v = np.asarray(verts, dtype=np.float64)
    f = np.asarray(faces, dtype=np.int64)
    tri = v[f]  # (M, 3, 3)
    nrm = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    ln = np.linalg.norm(nrm, axis=1, keepdims=True)
    ln[ln == 0] = 1.0
    nrm = nrm / ln
    with open(path, "wb") as fp:
        fp.write(header.ljust(80, b" ")[:80])
        fp.write(struct.pack("<I", len(f)))
        for i in range(len(f)):
            fp.write(struct.pack("<12fH", *nrm[i], *tri[i, 0], *tri[i, 1], *tri[i, 2], 0))


def read_stl_binary(path):
    """Minimal binary STL reader -> (triangles (M,3,3) float64, normals (M,3))."""
    with open(path, "rb") as fp:
        data = fp.read()
    if len(data) < 84:
        raise ValueError("STL too short")
    n = struct.unpack("<I", data[80:84])[0]
    if 84 + n * 50 != len(data):
        # possibly ASCII fallback
        return read_stl_ascii(path)
    dt = np.dtype([("n", "<f4", (3,)), ("v", "<f4", (3, 3)), ("attr", "<u2")])
    arr = np.frombuffer(data, dtype=dt, count=n, offset=84)
    return arr["v"].astype(np.float64), arr["n"].astype(np.float64)


def read_stl_ascii(path):
    tris = []
    cur = []
    with open(path, "r") as fp:
        for line in fp:
            s = line.strip()
            if s.startswith("vertex"):
                cur.append([float(x) for x in s.split()[1:4]])
                if len(cur) == 3:
                    tris.append(cur)
                    cur = []
    arr = np.array(tris, dtype=np.float64)
    return arr, np.zeros_like(arr[:, 0])


# --------------------------------------------------------------------------
# Mesh verification
# --------------------------------------------------------------------------

def merge_stl_vertices(tri, ndigits=5):
    """Convert (M,3,3) triangle soup to indexed (verts, faces) by rounding coordinates."""
    key = np.round(tri.reshape(-1, 3), ndigits)
    uniq, inv = np.unique(key, axis=0, return_inverse=True)
    faces = inv.reshape(-1, 3)
    return uniq, faces


def mesh_topology(verts, faces):
    """Check watertightness / manifoldness / orientation / euler genus / volume."""
    verts = np.asarray(verts, dtype=np.float64)
    faces = np.asarray(faces, dtype=np.int64)
    # drop degenerate faces (zero area)
    tri = verts[faces]
    nrm = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    areas = 0.5 * np.linalg.norm(nrm, axis=1)
    degen = int(np.sum(areas < 1e-12))

    # undirected edge counts and directed pairs
    und = defaultdict(int)
    directed = defaultdict(int)
    adj = defaultdict(set)
    for f in faces:
        a, b, c = int(f[0]), int(f[1]), int(f[2])
        for u, w in ((a, b), (b, c), (c, a)):
            und[(min(u, w), max(u, w))] += 1
            directed[(u, w)] += 1
            adj[u].add(w)
            adj[w].add(u)
    edge_counts = sorted(set(und.values()))
    bad_edges = sum(1 for k, v in und.items() if v != 2)
    bad_directed = sum(1 for (u, w), v in directed.items() if v != 1 or directed.get((w, u), 0) != 1)
    # connected components (vertex adjacency through edges)
    seen = set()
    ncomp = 0
    for f in faces:
        for s in (int(f[0]),):
            if s in seen:
                continue
            ncomp += 1
            stack = [s]
            seen.add(s)
            while stack:
                u = stack.pop()
                for w in adj[u]:
                    if w not in seen:
                        seen.add(w)
                        stack.append(w)
    V = len(verts)
    E = len(und)
    F = len(faces)
    euler = V - E + F
    genus = (2 - euler) / 2.0
    vol = float(np.sum(np.einsum("ij,ij->i", tri[:, 0], np.cross(tri[:, 1], tri[:, 2]))) / 6.0)
    bbox = np.vstack([verts.min(axis=0), verts.max(axis=0)])
    return dict(
        V=V, E=E, F=F, degenerate_faces=degen,
        open_or_nonmanifold_edges=bad_edges,
        inconsistent_directed_edges=bad_directed,
        edge_incidence_counts=edge_counts,
        components=ncomp,
        watertight=(bad_edges == 0 and bad_directed == 0 and degen == 0 and ncomp == 1),
        euler_characteristic=euler,
        genus=genus,
        volume=vol,
        area=float(areas.sum()),
        bbox_min=bbox[0].tolist(), bbox_max=bbox[1].tolist(),
        bbox_size=(bbox[1] - bbox[0]).tolist(),
    )


def slice_loops(verts, faces, z):
    """Count closed loops of the mesh cross-section at plane z."""
    verts = np.asarray(verts, dtype=np.float64)
    faces = np.asarray(faces, dtype=np.int64)
    segs = []
    for f in faces:
        pts = verts[f]
        s = []
        for i in range(3):
            a, b = pts[i], pts[(i + 1) % 3]
            da, db = a[2] - z, b[2] - z
            if (da > 0 and db < 0) or (da < 0 and db > 0):
                t = (z - a[2]) / (b[2] - a[2])
                p = a + t * (b - a)
                s.append((round(float(p[0]), 4), round(float(p[1]), 4)))
        if len(s) == 2:
            segs.append((s[0], s[1]))

    def key(p):
        return (round(p[0], 3), round(p[1], 3))

    adj = defaultdict(list)
    for i, (a, b) in enumerate(segs):
        adj[key(a)].append(i)
        adj[key(b)].append(i)
    visited = [False] * len(segs)
    loops = 0
    loop_lens = []
    loop_bbox = []
    for i in range(len(segs)):
        if visited[i]:
            continue
        loops += 1
        stack = [i]
        visited[i] = True
        comp = []
        while stack:
            s = stack.pop()
            comp.append(s)
            for p in segs[s]:
                for j in adj[key(p)]:
                    if not visited[j]:
                        visited[j] = True
                        stack.append(j)
        pts = [segs[s][0] for s in comp] + [segs[s][1] for s in comp]
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        loop_lens.append(len(comp))
        loop_bbox.append((min(xs), min(ys), max(xs), max(ys)))
    return dict(z=z, loops=loops, segments=len(segs), loop_bbox=loop_bbox, loop_seg_counts=loop_lens)


def verify_stl_file(path, slice_z_list=(3.0,)):
    """Read an STL from disk (independent of in-memory build) and verify it."""
    tri, _ = read_stl_binary(path)
    verts, faces = merge_stl_vertices(tri, ndigits=5)
    rep = mesh_topology(verts, faces)
    rep["slices"] = [slice_loops(verts, faces, z) for z in slice_z_list]
    rep["raw_triangles"] = int(len(tri))
    return rep


# --------------------------------------------------------------------------
# Four-view rendering (painter's algorithm with flat shading)
# --------------------------------------------------------------------------

def render_fourview(verts, faces, out_path, title="", base_color=(0.55, 0.70, 0.85)):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.collections import PolyCollection

    v = np.asarray(verts, dtype=float)
    f = np.asarray(faces, dtype=int)
    tri = v[f]
    nrm = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    ln = np.linalg.norm(nrm, axis=1)
    good = ln > 1e-12
    tri = tri[good]
    nrm = nrm[good] / ln[good][:, None]
    centers = tri.mean(axis=1)
    obj_c = 0.5 * (v.min(axis=0) + v.max(axis=0))
    base = np.array(base_color, dtype=float)

    def norm(x):
        return x / np.linalg.norm(x)

    d_iso = norm(np.array([1.0, -1.45, 0.95]))
    up = np.array([0.0, 0.0, 1.0])
    u_iso = norm(np.cross(up, d_iso))
    v_iso = norm(np.cross(d_iso, u_iso))
    views = [
        ("Top view  (XY)", np.array([0.0, 0.0, 1.0]), np.array([1.0, 0.0, 0.0]), np.array([0.0, 1.0, 0.0])),
        ("Front view  (XZ)", np.array([0.0, -1.0, 0.0]), np.array([1.0, 0.0, 0.0]), np.array([0.0, 0.0, 1.0])),
        ("Side view  (YZ)", np.array([1.0, 0.0, 0.0]), np.array([0.0, 1.0, 0.0]), np.array([0.0, 0.0, 1.0])),
        ("Isometric", d_iso, u_iso, v_iso),
    ]
    fig, axes = plt.subplots(2, 2, figsize=(11.0, 8.6))
    for ax, (name, d, u, vv) in zip(axes.ravel(), views):
        d = norm(d)
        # backface culling (outward normals)
        vis = (nrm @ d) > 1e-6
        tc = tri[vis]
        nc = nrm[vis]
        cc = centers[vis]
        if len(tc) == 0:
            ax.set_title(name)
            ax.axis("off")
            continue
        depth = (cc - obj_c) @ d
        order = np.argsort(depth)  # far first
        tc = tc[order]; nc = nc[order]
        # flat shading: key light near the camera, slightly up-left
        light = norm(d + 0.45 * u + 0.65 * vv)
        lam = np.clip(nc @ light, 0.0, 1.0)
        # second fill light from opposite side
        lam2 = np.clip(nc @ norm(-d + 0.6 * u - 0.2 * vv), 0.0, 1.0)
        inten = np.clip(0.34 + 0.62 * lam + 0.14 * lam2, 0.0, 1.0)
        rgb = np.clip(base[None, :] * inten[:, None], 0.0, 1.0)
        polys = []
        for t in tc:
            q = t - obj_c
            polys.append(np.column_stack([q @ u, q @ vv]))
        pc = PolyCollection(polys, facecolors=np.column_stack([rgb, np.ones(len(rgb))]),
                            edgecolors=(1, 1, 1, 0.18), linewidths=0.12)
        ax.add_collection(pc)
        allq = (v - obj_c)
        pu = allq @ u
        pv = allq @ vv
        pad = 0.04 * max(pu.max() - pu.min(), pv.max() - pv.min())
        ax.set_xlim(pu.min() - pad, pu.max() + pad)
        ax.set_ylim(pv.min() - pad, pv.max() + pad)
        ax.set_aspect("equal")
        ax.axis("off")
        ax.set_title(name, fontsize=11, fontweight="bold", pad=6)
    if title:
        fig.suptitle(title, fontsize=13, fontweight="bold")
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    fig.savefig(out_path, dpi=160, facecolor="white", bbox_inches="tight")
    plt.close(fig)
