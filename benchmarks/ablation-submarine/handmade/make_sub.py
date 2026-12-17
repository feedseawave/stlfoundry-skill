# Ablation Experiment 2, Group B (run first, without reading skill): Ohio-class SSBN, 300 mm
# Reuses Round 1 handmade helpers (ear-clip / side strip / STL / self-check), adding prism3d and volume-based auto-flip
import numpy as np, struct, os

OUT = os.path.dirname(os.path.abspath(__file__))
os.makedirs(OUT, exist_ok=True)

def cross2(a, b):
    return a[0]*b[1] - a[1]*b[0]

def poly_area2(pts):
    s = 0.0
    for i in range(len(pts)):
        a, b = pts[i], pts[(i+1) % len(pts)]
        s += a[0]*b[1] - a[1]*b[0]
    return s / 2.0

def clean_polygon(pts):
    out = [np.array(p, float) for p in pts]
    changed = True
    while changed:
        changed = False
        n = len(out)
        for i in range(n):
            a, b, c = out[i-1], out[i], out[(i+1) % n]
            if abs(cross2(b-a, c-b)) < 1e-6:
                del out[i]; changed = True; break
    return out

def triangulate(pts2d):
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
            ia, ib, ic = idx[k-1], idx[k], idx[(k+1) % n]
            a, b, c = pts[ia], pts[ib], pts[ic]
            if cross2(b-a, c-b) <= 1e-9:
                continue
            inside = False
            for j in idx:
                if j in (ia, ib, ic):
                    continue
                p = pts[j]
                if (cross2(b-a, p-a) > -1e-9 and cross2(c-b, p-b) > -1e-9
                        and cross2(a-c, p-c) > -1e-9):
                    inside = True; break
            if not inside:
                tris.append((pts[ia], pts[ib], pts[ic]))
                del idx[k]; break
        else:
            raise RuntimeError("no ear found")
    tris.append((pts[idx[0]], pts[idx[1]], pts[idx[2]]))
    return tris

def side_band(lo, hi):
    tris = []
    n = len(lo)
    for j in range(n):
        a, b = lo[j], lo[(j+1) % n]
        c, d = hi[(j+1) % n], hi[j]
        tris.append((a, b, c)); tris.append((a, c, d))
    return tris

def prism3d(poly2d, o, u, v, t):
    """Extrude poly2d lying in plane (o, u, v) along w = u x v by distance t."""
    u = np.asarray(u, float); v = np.asarray(v, float)
    w = np.cross(u, v); w = w / np.linalg.norm(w)
    def map3(p, off):
        return o + p[0]*u + p[1]*v + off*w
    top = triangulate(poly2d)
    tris = []
    for (a, b, c) in top:
        tris.append((map3(a, t), map3(b, t), map3(c, t)))
        tris.append((map3(c, 0), map3(b, 0), map3(a, 0)))
    lo = [map3(np.array(p), 0) for p in poly2d]
    hi = [map3(np.array(p), t) for p in poly2d]
    tris += side_band(lo, hi)
    return tris

def write_stl(path, tris):
    n = 0
    buf = bytearray()
    for tri in tris:
        a, b, c = np.asarray(tri, float)
        nrm = np.cross(b-a, c-a)
        ln = np.linalg.norm(nrm)
        if ln < 1e-12:
            continue
        nrm = nrm / ln
        buf += struct.pack("<3f", *nrm)
        for vv in (a, b, c):
            buf += struct.pack("<3f", *vv)
        buf += struct.pack("<H", 0)
        n += 1
    with open(path, "wb") as f:
        f.write(b"HandmadeSub2".ljust(80, b"\0"))
        f.write(struct.pack("<I", n)); f.write(buf)
    return n

def mesh_volume(tris):
    vol = 0.0
    for tri in tris:
        a, b, c = np.asarray(tri, float)
        if np.linalg.norm(np.cross(b-a, c-a)) < 1e-12:
            continue
        vol += np.dot(a, np.cross(b, c)) / 6.0
    return vol

def fix_orientation(tris):
    if mesh_volume(tris) < 0:
        return [(a, c, b) for (a, b, c) in tris]
    return tris

def check(name, tris, path):
    tris = fix_orientation(tris)
    n = write_stl(path, tris)
    edges = {}; verts = set(); vol = 0.0
    for tri in tris:
        a, b, c = np.asarray(tri, float)
        if np.linalg.norm(np.cross(b-a, c-a)) < 1e-12:
            continue
        vol += np.dot(a, np.cross(b, c)) / 6.0
        for p in (a, b, c):
            verts.add(tuple(np.round(p, 6)))
        for e in ((a,b),(b,c),(c,a)):
            key = (tuple(np.round(min(e[0],e[1],key=lambda q:q[0]*1e9+q[1]*1e6+q[2]),6)),
                   tuple(np.round(max(e[0],e[1],key=lambda q:q[0]*1e9+q[1]*1e6+q[2]),6)))
            edges[key] = edges.get(key, 0) + 1
    V, E, F = len(verts), len(edges), n
    bad = sum(1 for v in edges.values() if v != 2)
    euler = V - E + F
    ok = (bad == 0 and euler == 2 and vol > 0)
    print(f"{name}: faces={n} verts={V} edges={E} V-E+F={euler} bad={bad} vol={vol:.1f} "
          f"{'OK' if ok else '!! FAIL'}")
    return ok

# ============ Design: Ohio-class SSBN, length 300 mm, max diameter 24 mm ============
N = 24  # circumferential segments

# --- Hull: 15-station revolved profile (hand-written revolve = stacked ring strips) ---
prof = [(-150,0.8),(-135,5.0),(-120,9.0),(-100,11.0),(-75,11.8),(-50,12.0),
        (-25,12.0),(0,12.0),(25,12.0),(50,12.0),(75,11.5),(100,10.0),
        (120,7.5),(135,4.0),(150,1.5)]
layers = []
for (x, r) in prof:
    ring = [np.array([x, r*np.cos(2*np.pi*k/N), r*np.sin(2*np.pi*k/N)]) for k in range(N)]
    layers.append(ring)
hull = []
for i in range(len(layers)-1):
    hull += side_band(layers[i], layers[i+1])
def cap(ring, sign):
    """End cap: triangulate ring in the yz-plane; sign=+1 faces +x, -1 faces -x."""
    pts = [np.array([p[1], p[2]]) for p in ring]
    out = []
    for (a, b, c) in triangulate(pts):
        pa = np.array([ring[0][0], a[0], a[1]])
        pb = np.array([ring[0][0], b[0], b[1]])
        pc = np.array([ring[0][0], c[0], c[1]])
        out.append((pa, pb, pc) if sign > 0 else (pa, pc, pb))
    return out
hull += cap(layers[0], -1)   # bow cap facing -x
hull += cap(layers[-1], +1)  # stern cap facing +x

# --- Sail (conning tower): teardrop prism (flat-bottom separate part for gluing) ---
SAIL = [(-45,0),(-52,-1.8),(-60,-3.5),(-69,-4.0),(-74,-2.8),(-74,2.8),(-69,4.0),(-60,3.5),(-52,1.8)]
sail = prism3d(SAIL, np.array([0,0,11.2]), np.array([1,0,0]), np.array([0,1,0]), 9.0)

# --- Missile hump (turtleback): 6-station rectangular loft ---
HUMP = [
    ([(-8,-3.2),(8,-3.2),(8,3.2),(-8,3.2)], 11.5),
    ([(-15,-5.8),(40,-5.8),(40,5.8),(-15,5.8)], 11.6),
    ([(-15,-6.4),(65,-6.4),(65,6.4),(-15,6.4)], 11.7),
    ([(-15,-6.4),(75,-6.4),(75,6.4),(-15,6.4)], 11.8),
    ([(0,-5.2),(75,-5.2),(75,5.2),(0,5.2)], 13.6),
    ([(55,-2.6),(70,-2.6),(70,2.6),(55,2.6)], 15.8),
]
hl = [np.array([[x, y, z] for (x, y) in pts]) for (pts, z) in HUMP]
hump = []
for i in range(5):
    hump += side_band(hl[i], hl[i+1])
# Bottom cap (L0 facing down) + top cap (L5 facing up), 4-point quads in xy-plane
def quad_cap(quad3d, sign):
    pts2d = [(q[0], q[1]) for q in quad3d]
    z = quad3d[0][2]
    out = []
    for (ta, tb, tc) in triangulate(pts2d):
        pa = np.array([ta[0], ta[1], z])
        pb = np.array([tb[0], tb[1], z])
        pc = np.array([tc[0], tc[1], z])
        out.append((pa, pb, pc) if sign > 0 else (pa, pc, pb))
    return out
hump += quad_cap(hl[0], -1)
hump += quad_cap(hl[5], +1)

# --- Upper vertical tail rudder: swept trapezoid in xz-plane, extruded 1.6 along y ---
RUD = [(0,0),(30,0),(23,8),(5,8)]
rud = prism3d(RUD, np.array([115,0,11.8]), np.array([1,0,0]), np.array([0,0,1]), 1.6)

# --- Stern horizontal dive planes x2: swept in xy-plane, extruded 1.6 along z ---
PLANE = [(0,0),(22,0),(16,9),(5,9)]
plane_l = prism3d(PLANE, np.array([118,-10,7.9]), np.array([1,0,0]), np.array([0,1,0]), 1.6)
plane_r = prism3d(PLANE, np.array([118,2,7.9]),  np.array([1,0,0]), np.array([0,1,0]), 1.6)

# --- Propeller: 7-blade star disc (yz-plane, extruded 3 along x) + octagonal hub ---
star = []
for k in range(7):
    t0 = 2*np.pi*k/7
    star.append((4.5*np.cos(t0), 4.5*np.sin(t0)))
    t1 = 2*np.pi*(k+0.5)/7
    star.append((1.5*np.cos(t1), 1.5*np.sin(t1)))
prop = prism3d(star, np.array([150,0,0]), np.array([0,1,0]), np.array([0,0,1]), 3.0)
HUB = [(1.4*np.cos(2*np.pi*k/8), 1.4*np.sin(2*np.pi*k/8)) for k in range(8)]
hub = prism3d(HUB, np.array([145,0,0]), np.array([0,1,0]), np.array([0,0,1]), 6.0)

parts = {"hull": hull, "sail": sail, "hump": hump, "rudder": rud,
         "planeL": plane_l, "planeR": plane_r, "prop": prop, "hub": hub}
allok = True
for name, tris in parts.items():
    ok = check(name, tris, os.path.join(OUT, f"{name}.stl"))
    allok = allok and ok
print("ALL OK" if allok else "SOME FAILED")
