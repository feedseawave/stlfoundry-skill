"""bracket_build.py -- B-group handmade: bracket lineart -> watertight printable STL.

Generic Python (numpy / matplotlib) only. No forma-3d skill code is read or used.

Geometry source: line centre-lines extracted from inputs/bracket_lineart.png:
  outer L profile centre-lines : x=60, 540, 250(inner), y=50, 200(inner), 370 (line width 5 px)
  3 circular holes             : least-squares circle fit on the black rings -> r=28.048 px
  1 triangle hole              : diagonal-line fits + top edge centre y=88 -> 3 vertices
  gap on top edge (x=300..302) bridged; stray stroke (x>542, y=126..140) discarded.
Scale: outer width 480 px -> 80 mm (1 px = 1/6 mm). Thickness 6 mm, top/bottom chamfer 0.4 mm.
"""
import json
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import geomlib as G

T0 = time.time()
OUT = HERE

# ---- parameters extracted from inputs/bracket_lineart.png (pixel centre-lines) ----
PX = dict(x_left=60.0, x_right=540.0, y_top=50.0, y_bottom=370.0, x_inner=250.0, y_inner=200.0)
W_TARGET = 80.0
SCALE = W_TARGET / (PX["x_right"] - PX["x_left"])  # mm / px  (1/6)


def to_mm(x, y):
    return np.array([(x - PX["x_left"]) * SCALE, (PX["y_bottom"] - y) * SCALE])


# outer L profile (CCW)
H_outer = (PX["y_bottom"] - PX["y_top"]) * SCALE   # 53.3333 mm
x_in = (PX["x_inner"] - PX["x_left"]) * SCALE      # 31.6667 mm
y_in = (PX["y_bottom"] - PX["y_inner"]) * SCALE    # 28.3333 mm
outer = np.array([
    (0.0, 0.0), (x_in, 0.0), (x_in, y_in), (W_TARGET, y_in), (W_TARGET, H_outer), (0.0, H_outer)
])
outer = G.ensure_ccw(outer)

# 3 circular holes (least-squares circle fit on ring pixels)
circles_px = [(133.10, 123.18, 28.048), (473.10, 123.18, 28.048), (155.10, 313.18, 28.048)]
circles = [(to_mm(x, y), r * SCALE) for x, y, r in circles_px]

# triangle hole (left/right diagonal fits + top edge centre y=88)
tri_px = [(235.03, 88.0), (390.25, 88.0), (312.07, 168.24)]
tri_mm = np.array([to_mm(x, y) for x, y in tri_px])
tri_hole = G.ensure_cw(tri_mm)  # CW ring for hole

THICK = 6.0
CH = 0.4
N_CIRC = 64

outer_cham = G.offset_polygon(outer, CH, inward=True)       # outer edge chamfer: shrink top/bottom face
tri_cham = G.offset_polygon(tri_hole, CH, inward=False)     # hole chamfer: enlarge hole at top/bottom face
assert G.signed_area(outer_cham) > 0
assert G.signed_area(tri_cham) < 0


def rings_for_layer(li):
    """Layer 0 and 3 are the chamfered top/bottom faces; layers 1,2 are the full mid section."""
    cham = li in (0, 3)
    if cham:
        o = outer_cham
        cs = [G.circle_ring(c, r + CH, N_CIRC, cw=True) for c, r in circles]
        t = tri_cham
    else:
        o = outer
        cs = [G.circle_ring(c, r, N_CIRC, cw=True) for c, r in circles]
        t = tri_hole
    return [np.asarray(o), cs[0], cs[1], cs[2], np.asarray(t)]


zs = [0.0, CH, THICK - CH, THICK]
rings_xy = [rings_for_layer(i) for i in range(4)]

# ---- build vertices + rings ----
verts = []
ring_vid = {}
for li, z in enumerate(zs):
    for rid, pts in enumerate(rings_xy[li]):
        ids = []
        for (x, y) in pts:
            ids.append(len(verts))
            verts.append((float(x), float(y), float(z)))
        ring_vid[(li, rid)] = ids

faces = []
# side walls for every ring (outer CCW, holes CW) -> outward-facing quads
for rid in range(5):
    for li in range(3):
        a = ring_vid[(li, rid)]
        b = ring_vid[(li + 1, rid)]
        m = len(a)
        for i in range(m):
            j = (i + 1) % m
            faces.append((a[i], a[j], b[j]))
            faces.append((a[i], b[j], b[i]))


def cap_tris(li):
    rxy = rings_xy[li]
    outer_pts = [(float(p[0]), float(p[1]), ring_vid[(li, 0)][k]) for k, p in enumerate(rxy[0])]
    holes = []
    for rid in range(1, 5):
        holes.append([(float(p[0]), float(p[1]), ring_vid[(li, rid)][k]) for k, p in enumerate(rxy[rid])])
    stats = {}
    tris = G.triangulate_with_holes(outer_pts, holes, stats=stats)
    return tris, stats


top_tris, stats_top = cap_tris(3)
bottom_tris, stats_bottom = cap_tris(0)


def tri_area_sum(tris):
    s = 0.0
    for (a, b, c) in tris:
        p0, p1, p2 = np.array(verts[a]), np.array(verts[b]), np.array(verts[c])
        s += 0.5 * float(np.linalg.norm(np.cross(p1 - p0, p2 - p0)))
    return s


# exact polygon areas of the discretized rings (64-gon circles, not analytic pi*r^2)
circle_poly_area = sum(0.5 * N_CIRC * (r + CH) ** 2 * np.sin(2.0 * np.pi / N_CIRC) for _, r in circles)
exp_area = abs(G.signed_area(outer_cham)) - circle_poly_area - abs(G.signed_area(tri_cham))
top_area = tri_area_sum(top_tris)
assert abs(top_area - exp_area) < 1e-5, (top_area, exp_area)

faces += top_tris
faces += [(c, b, a) for (a, b, c) in bottom_tris]   # reversed winding -> normal -Z

verts = np.array(verts, dtype=np.float64)
faces = np.array(faces, dtype=np.int64)

# in-memory topology check (shared-vertex mesh)
topo_build = G.mesh_topology(verts, faces)

# write STL
stl_path = OUT / "bracket.stl"
G.write_stl_binary(stl_path, verts, faces)

# independent verification from the written STL file
rep = G.verify_stl_file(stl_path, slice_z_list=(3.0, 0.2, 5.8))
rep["in_memory"] = dict(V=topo_build["V"], F=topo_build["F"], watertight=bool(topo_build["watertight"]),
                        genus=topo_build["genus"])
rep["cap_area_top"] = top_area
rep["cap_area_expected"] = exp_area
rep["cap_forced_clips"] = {"top": stats_top.get("forced_clips"), "bottom": stats_bottom.get("forced_clips")}

# render four views
G.render_fourview(
    verts, faces, OUT / "bracket.png",
    title="B-group bracket  |  80 x %.2f x 6 mm  |  chamfer 0.4 mm  |  3 circular + 1 triangle through-holes  |  g = %.0f" % (H_outer, rep["genus"]),
    base_color=(0.52, 0.68, 0.84),
)

params = dict(
    scale_mm_per_px=SCALE, thickness=THICK, chamfer=CH, circle_segments=N_CIRC,
    outer_mm=outer.tolist(), circles_mm=[(c.tolist(), float(r)) for c, r in circles],
    triangle_hole_mm=tri_hole.tolist(),
    z_layers=zs, elapsed_s=time.time() - T0,
)
(OUT / "bracket_build_report.json").write_text(
    json.dumps(dict(verify=rep, params=params), indent=2), encoding="utf-8")
print(json.dumps(rep, indent=2))
print("elapsed %.2f s" % (time.time() - T0))
