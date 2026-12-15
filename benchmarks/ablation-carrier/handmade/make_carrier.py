# Group B: Hand-written USS Enterprise CVN-65 carrier without forma-3d-skill
# Tools: numpy + Python stdlib only (no 3D modeling skill or CAD/CSG library)
# Strategy:
#   - Hull + flight deck = hand-written lofted side strips + ear-clipping top/bottom caps (single watertight solid)
#   - Superstructure & deck features (island, mast, radar, catapults, elevators, aircraft) = separate closed prism STLs
#     (to be glued after printing), because pure numpy has no CSG boolean union engine.
import os
import struct
import numpy as np

OUT = os.path.dirname(os.path.abspath(__file__))
os.makedirs(OUT, exist_ok=True)


def cross2(a, b):
    return a[0] * b[1] - a[1] * b[0]


# ---------- Ear-clipping triangulation (2D simple polygon, CCW, strips collinear vertices) ----------
def poly_area2(pts):
    s = 0.0
    for i in range(len(pts)):
        a, b = pts[i], pts[(i + 1) % len(pts)]
        s += a[0] * b[1] - a[1] * b[0]
    return s / 2.0


def clean_polygon(pts):
    out = [np.array(p, float) for p in pts]
    changed = True
    while changed:
        changed = False
        n = len(out)
        for i in range(n):
            a, b, c = out[i - 1], out[i], out[(i + 1) % n]
            if abs(cross2(b - a, c - b)) < 1e-6:
                del out[i]
                changed = True
                break
    return out


def triangulate(pts2d):
    """Return list of 2D triangles (a, b, c) with CCW winding (+Z normal)."""
    pts = clean_polygon(pts2d)
    if poly_area2(pts) < 0:
        pts = pts[::-1]
    idx = list(range(len(pts)))
    tris = []
    guard = 0
    while len(idx) > 3:
        guard += 1
        if guard > 10000:
            raise RuntimeError("ear clip stuck")
        n = len(idx)
        for k in range(n):
            ia, ib, ic = idx[k - 1], idx[k], idx[(k + 1) % n]
            a, b, c = pts[ia], pts[ib], pts[ic]
            if cross2(b - a, c - b) <= 1e-9:  # reflex vertex
                continue
            inside = False
            for j in idx:
                if j in (ia, ib, ic):
                    continue
                p = pts[j]
                if (
                    cross2(b - a, p - a) > -1e-9
                    and cross2(c - b, p - b) > -1e-9
                    and cross2(a - c, p - c) > -1e-9
                ):
                    inside = True
                    break
            if not inside:
                tris.append((pts[ia], pts[ib], pts[ic]))
                del idx[k]
                break
        else:
            raise RuntimeError("no ear found")
    tris.append((pts[idx[0]], pts[idx[1]], pts[idx[2]]))
    return tris


# ---------- Side strips & closed prisms ----------
def side_band(lo, hi):
    tris = []
    n = len(lo)
    for j in range(n):
        a, b = lo[j], lo[(j + 1) % n]
        c, d = hi[(j + 1) % n], hi[j]
        tris.append((a, b, c))
        tris.append((a, c, d))
    return tris


def prism(poly2d, z0, z1):
    top = triangulate(poly2d)
    lo = [np.array([p[0], p[1], z0]) for p in poly2d]
    hi = [np.array([p[0], p[1], z1]) for p in poly2d]
    tris = []
    for (a, b, c) in top:  # top cap CCW (+Z)
        tris.append(
            (np.array([a[0], a[1], z1]), np.array([b[0], b[1], z1]), np.array([c[0], c[1], z1]))
        )
    for (a, b, c) in top:  # bottom cap CW (-Z)
        tris.append(
            (np.array([c[0], c[1], z0]), np.array([b[0], b[1], z0]), np.array([a[0], a[1], z0]))
        )
    tris += side_band(lo, hi)
    return tris


def write_stl(path, tris):
    n = 0
    buf = bytearray()
    for tri in tris:
        a, b, c = np.asarray(tri, float)
        nrm = np.cross(b - a, c - a)
        ln = np.linalg.norm(nrm)
        if ln < 1e-12:
            continue
        nrm = nrm / ln
        buf += struct.pack("<3f", *nrm)
        for v in (a, b, c):
            buf += struct.pack("<3f", *v)
        buf += struct.pack("<H", 0)
        n += 1
    with open(path, "wb") as f:
        f.write(b"FormaHandmadeB".ljust(80, b"\0"))
        f.write(struct.pack("<I", n))
        f.write(buf)
    return n


# ---------- Hull & deck cross-sections (same envelope as Group A; 10 non-collinear vertices) ----------
S0 = [(-150, -5), (-120, -14), (-60, -15), (60, -14.7), (148, -15), (148, 15), (60, 14.7), (-60, 15), (-120, 13), (-150, 5)]
S1 = [(-150, -5.5), (-120, -18), (-60, -19), (60, -22), (149, -23), (149, 20), (60, 22), (-60, 19), (-120, 16), (-150, 5.5)]
S2 = [(-150, -6), (-120, -21), (-60, -23), (60, -30), (150, -32), (150, 23), (60, 27), (-60, 23), (-120, 19), (-150, 6)]
S3 = [(-150, -5.7), (-120, -23.7), (-60, -25.7), (60, -35.7), (150, -35.7), (150, 25.7), (60, 29.7), (-60, 25.7), (-120, 21.7), (-150, 5.7)]
DECK = [(-150, -6), (-120, -24), (-60, -26), (60, -36), (150, -36), (150, 26), (60, 30), (-60, 26), (-120, 22), (-150, 6)]


def section3d(pts, z):
    return [np.array([p[0], p[1], z]) for p in pts]


# ---------- Hull + flight deck (single watertight solid) ----------
layers = [
    section3d(S0, 0),
    section3d(S1, 2.5),
    section3d(S2, 5.0),
    section3d(S3, 7.5),
    section3d(DECK, 9.5),
]
hull_tris = []
for i in range(4):
    hull_tris += side_band(layers[i], layers[i + 1])
for (a, b, c) in triangulate(S0):  # bottom face (-Z)
    hull_tris.append(
        (np.array([a[0], a[1], 0]), np.array([c[0], c[1], 0]), np.array([b[0], b[1], 0]))
    )
for (a, b, c) in triangulate(DECK):  # top face (+Z)
    hull_tris.append(
        (np.array([a[0], a[1], 9.5]), np.array([b[0], b[1], 9.5]), np.array([c[0], c[1], 9.5]))
    )

# ---------- Separate superstructure & deck features ----------
ISLAND = [(-5, -3.5), (5, -3.5), (5, 3.5), (-5, 3.5)]  # 10x7 @ (100, 22)
MAST = [(0.6 * np.cos(2 * np.pi * k / 8), 0.6 * np.sin(2 * np.pi * k / 8)) for k in range(8)]
RADAR = [(-0.8, -3.5), (0.8, -3.5), (0.8, 3.5), (-0.8, 3.5)]  # 1.6x7
CAT = [(-38, -0.8), (38, -0.8), (38, 0.8), (-38, 0.8)]  # 76x1.6
ELEV = [(-5.5, -4.5), (5.5, -4.5), (5.5, 4.5), (-5.5, 4.5)]  # 11x9
PLANE = [
    (4.5, 0.5), (1.5, 0.5), (0.8, 2.0), (-0.8, 2.0), (-1.5, 0.5), (-4.5, 0.5),
    (-4.5, -0.5), (-1.5, -0.5), (-1.0, -1.2), (-0.6, -1.2), (-0.6, -0.5), (4.5, -0.5),
]


def at(poly, x, y):
    return [(p[0] + x, p[1] + y) for p in poly]


parts = {}
parts["hull"] = hull_tris
parts["island"] = prism(at(ISLAND, 100, 22), 9.5, 20.5)
parts["mast"] = prism(at(MAST, 100, 22), 20.5, 28.5)
parts["radar"] = prism(at(RADAR, 97.5, 19), 20.5, 25.0)
for i, (x, y) in enumerate([(-35, 13), (-35, -13), (15, -31), (15, -21)], 1):
    parts[f"cat{i}"] = prism(at(CAT, x, y), 9.5, 10.5)
for i, (x, y) in enumerate([(115, 20), (20, 18), (-100, 18)], 1):
    parts[f"elev{i}"] = prism(at(ELEV, x, y), 9.5, 10.1)
for i, (x, y) in enumerate([(-90, -8), (80, -32), (120, 12)], 1):
    parts[f"plane{i}"] = prism(at(PLANE, x, y), 9.5, 11.0)

# ---------- Write STLs + watertightness self-check ----------
report = []
for name, tris in parts.items():
    path = os.path.join(OUT, f"{name}.stl")
    n = write_stl(path, tris)
    edges = {}
    verts = set()
    vol = 0.0
    for tri in tris:
        a, b, c = np.asarray(tri, float)
        if np.linalg.norm(np.cross(b - a, c - a)) < 1e-12:
            continue
        vol += np.dot(a, np.cross(b, c)) / 6.0
        for p in (a, b, c):
            verts.add(tuple(np.round(p, 6)))
        for e in ((a, b), (b, c), (c, a)):
            key = (
                tuple(np.round(min(e[0], e[1], key=lambda q: q[0] * 1e9 + q[1] * 1e6 + q[2]), 6)),
                tuple(np.round(max(e[0], e[1], key=lambda q: q[0] * 1e9 + q[1] * 1e6 + q[2]), 6)),
            )
            edges[key] = edges.get(key, 0) + 1
    V, E, F = len(verts), len(edges), n
    bad = sum(1 for v in edges.values() if v != 2)
    euler = V - E + F
    report.append(
        f"{name}: faces={n} verts={V} edges={E} V-E+F={euler} bad_edges={bad} vol={vol:.1f}"
    )
    if bad != 0 or euler != 2 or vol <= 0:
        report.append(f"   !! {name} NOT watertight: bad_edges={bad} euler={euler} vol={vol:.1f}")

print("\n".join(report))
