"""vase_build.py -- B-group handmade: vase profile lineart -> watertight 120 mm revolved vase,
2.5 mm wall with open top (shelled), printable.

Generic Python (numpy / scipy / PIL / matplotlib) only. No forma-3d skill code is read or used.

Pipeline
--------
1. Read inputs/vase_profile.png, threshold black outline.
2. Extract the outer centre-line radius r(y) from the symmetric closed profile:
     - top: column-wise centre-line of the arc, find where r = r_mouth (half of top line width)
       -> this is the rim (opening) height; everything above is the open mouth interior.
     - middle: row-wise centre of the right outline run for every 2-run row.
     - bottom: column-wise centre-line of the bottom arc + bottom-most tip (r = 0).
   Scale: bottom tip -> rim = 120 mm.
3. Shell with wall thickness T = 2.5 mm:
     r_in(z) = r_out(z) - T * sqrt(1 + (dr_out/dz)^2)  (exact local-normal offset expressed at same z)
     inner bottom is a flat floor at z = T; top is open with a flat annular rim at z = 120.
4. Revolve the closed meridian profile (outer bottom arc -> outer wall -> rim -> inner wall ->
   inner floor) around the Z axis (N_SEG=72) -> watertight manifold mesh.
5. Write binary STL, verify from disk (watertight, genus, slices, bbox, wall thickness) and
   render a 4-view PNG.
"""
import json
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.signal import savgol_filter

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import geomlib as G

T0 = time.time()
OUT = HERE
SRC = HERE.parent / "inputs" / "vase_profile.png"

# --------------------------------------------------------------------------
# 1. outline geometry from pixels
# --------------------------------------------------------------------------
g = np.array(Image.open(SRC).convert("L")) < 128
H, W = g.shape


def runs_of(row):
    xx = np.where(row)[0]
    if len(xx) == 0:
        return []
    out = []
    st = pr = xx[0]
    for x in xx[1:]:
        if x > pr + 1:
            out.append((int(st), int(pr)))
            st = x
        pr = x
    out.append((int(st), int(pr)))
    return out


row_runs = [runs_of(g[y]) for y in range(H)]
two_run_rows = [y for y in range(H) if len(row_runs[y]) == 2]

# line width from vertical-wall runs (robust low percentile of run widths)
all_widths = []
for y in two_run_rows:
    for (a, b) in row_runs[y]:
        all_widths.append(b - a + 1)
lw = float(np.percentile(all_widths, 15))
print("outline line width estimate (px):", lw)

# symmetry axis from 2-run rows
axes = []
for y in two_run_rows:
    (l0, r0), (l1, r1) = row_runs[y]
    axes.append(0.5 * ((l0 + r0) * 0.5 + (l1 + r1) * 0.5))
AXIS = float(np.mean(axes))
print("symmetry axis x: %.3f (std %.3f)" % (AXIS, float(np.std(axes))))

# top line single-run rows -> mouth width
top_single = [y for y in range(H // 2) if len(row_runs[y]) == 1]
bot_single = [y for y in range(H // 2, H) if len(row_runs[y]) == 1]
top_max_y = max(top_single, key=lambda y: row_runs[y][0][1] - row_runs[y][0][0])
tx0, tx1 = row_runs[top_max_y][0]
R_MOUTH_PX = 0.5 * ((tx1 - tx0) - lw)  # centre-line half width of the mouth line
print("top single rows:", top_single, "widest at y=%d run=(%d,%d)" % (top_max_y, tx0, tx1),
      "R_MOUTH_PX=%.2f" % R_MOUTH_PX)

# top arc centre-line by column scan (y < 80)
top_col_pts = []  # (r_px, y_centreline)
for x in range(int(round(AXIS)) + 1, W):
    ys = np.where(g[:80, x])[0]
    if len(ys) == 0:
        continue
    rs = runs_of(g[:80, x])
    # top-most run
    y0, y1 = rs[0]
    if (y1 - y0 + 1) > lw + 6:
        break
    top_col_pts.append((x - AXIS, 0.5 * (y0 + y1)))
top_col = np.array(top_col_pts)
print("top column-scan pts:", len(top_col), "range r %.1f..%.1f, y %.1f..%.1f" % (
    top_col[0, 0], top_col[-1, 0], top_col[0, 1], top_col[-1, 1]))
# rim height: interpolate y where the top centre-line reaches R_MOUTH_PX
order = np.argsort(top_col[:, 0])
Y_CUT = float(np.interp(R_MOUTH_PX, top_col[order, 0], top_col[order, 1]))
print("rim height y_cut = %.2f (r_mouth %.2f px)" % (Y_CUT, R_MOUTH_PX))

# middle: row scan of right run centre, rows below the rim
mid_pts = []  # (y, r_px)
y_row_start = int(np.floor(Y_CUT)) + 1
for y in range(y_row_start, H):
    rs = row_runs[y]
    if len(rs) != 2:
        continue
    (l0, l1), (r0, r1) = rs
    if (r1 - r0 + 1) > lw + 13:   # very oblique (bottom arc region) -> column scan handles it
        continue
    mid_pts.append((float(y), 0.5 * (r0 + r1) - AXIS))
# keep only rows until the bottom oblique part starts
mid_pts = [p for p in mid_pts if p[0] <= 472.5]
mid = np.array(mid_pts)

# bottom arc centre-line by column scan (y > 455)
bot_col_pts = []  # (y_centreline, r_px)
for x in range(int(round(AXIS)), W):
    ys = np.where(g[455:, x])[0] + 455
    if len(ys) == 0:
        continue
    rs = runs_of(g[455:, x])
    y0, y1 = rs[-1]  # bottom-most run
    y0 += 455
    y1 += 455
    if (y1 - y0 + 1) > lw + 5:
        break
    yc = 0.5 * (y0 + y1)
    if yc >= 471.5:   # only the bottom arc region (row scan covers above 472.5)
        bot_col_pts.append((yc, x - AXIS))
bot_col = np.array(bot_col_pts)
print("bottom column-scan pts:", len(bot_col), "range y %.1f..%.1f, r %.1f..%.1f" % (
    bot_col[0, 0], bot_col[-1, 0], bot_col[0, 1], bot_col[-1, 1]))

# bottom tip (r=0) for x nearest the axis
ys_col = np.where(g[455:, int(round(AXIS))])[0] + 455
Y_BOT = float(0.5 * (ys_col.min() + ys_col.max()))
print("bottom tip y = %.2f" % Y_BOT)

# --------------------------------------------------------------------------
# 2. assemble r(y) curve and rescale to z
# --------------------------------------------------------------------------
pts = [(Y_CUT, R_MOUTH_PX)]
pts += [tuple(p) for p in mid]
pts += [tuple(p) for p in bot_col]
pts = sorted(pts, key=lambda p: p[0])
py = np.array([p[0] for p in pts])
pr = np.array([p[1] for p in pts])
# de-duplicate same y (average)
uy = []
ur = []
i = 0
while i < len(py):
    j = i
    while j < len(py) and abs(py[j] - py[i]) < 1e-9:
        j += 1
    uy.append(float(np.mean(py[i:j])))
    ur.append(float(np.mean(pr[i:j])))
    i = j
uy = np.array(uy)
ur = np.array(ur)

# uniform y sampling (0.5 px) and savgol smoothing
step = 0.5
y_grid = np.arange(uy[0], uy[-1] + 1e-9, step)
r_grid = np.interp(y_grid, uy, ur)
sw = 15 if len(r_grid) > 15 else (len(r_grid) // 2 * 2 - 1)
r_smooth = savgol_filter(r_grid, sw, 3, mode="interp")
# fix endpoints
r_smooth[0] = R_MOUTH_PX
r_smooth[-1] = 0.0
# clamp tiny negative overshoot near the tip
r_smooth = np.maximum(r_smooth, 0.0)
print("r(y) extracted: %d uniform samples, r range %.2f..%.2f px, max|jump|=%.3f px" % (
    len(r_smooth), r_smooth.min(), r_smooth.max(), np.abs(np.diff(r_smooth)).max()))

# scale: bottom tip -> rim = 120 mm
HEIGHT = 120.0
SCALE = HEIGHT / (Y_BOT - Y_CUT)   # mm / px
print("scale = %.6f mm/px (span %.2f px -> 120 mm)" % (SCALE, Y_BOT - Y_CUT))


def r_out_at_z(z):
    """outer radius (mm) at height z (mm), interpolated from the smoothed r(y) curve."""
    y = Y_BOT - np.asarray(z, dtype=float) / SCALE
    return np.interp(y, y_grid, r_smooth) * SCALE


# --------------------------------------------------------------------------
# 3. non-uniform z sampling (dense at the bottom arc and top lip) + shell
# --------------------------------------------------------------------------
def dense_grid(a, b, n):
    return np.linspace(a, b, n)


z_out = np.concatenate([
    dense_grid(0.0, 3.0, 16)[:-1],      # bottom arc (dense)
    dense_grid(3.0, 115.0, 62),          # body
    dense_grid(115.0, 120.0, 16)[1:],    # top lip (dense; skip duplicate 115.0)
])
z_out[0] = 0.0
z_out[-1] = 120.0
r_out = r_out_at_z(z_out)
r_out[0] = 0.0  # bottom arc tip on the axis
dr_dz = np.gradient(r_out, z_out)

WALL = 2.5
Z_FLOOR = WALL  # inner floor height (bottom thickness 2.5 mm)


def wall_offset(z):
    dz = np.interp(z, z_out, dr_dz)
    return WALL * np.sqrt(1.0 + dz * dz)


# inner wall sampling: from floor to rim (dense near the rim)
z_in = np.concatenate([
    dense_grid(Z_FLOOR, 115.0, 60),
    dense_grid(115.0, 120.0, 16)[1:],
])
z_in[-1] = 120.0
r_in = r_out_at_z(z_in) - wall_offset(z_in)
print("inner radius range: %.3f .. %.3f mm (min margin ok=%s)" % (
    r_in.min(), r_in.max(), bool(r_in.min() > 0.5)))
if r_in.min() <= 0.2:
    raise RuntimeError("shell wall collapsed: r_in min = %.3f" % r_in.min())
# wall thickness report (horizontal & normal)
slope_in = np.interp(z_in, z_out, dr_dz)
horiz = r_out_at_z(z_in) - r_in
normal = horiz / np.sqrt(1.0 + slope_in ** 2)
print("wall thickness: horizontal %.3f..%.3f mm, normal %.3f..%.3f mm" % (
    horiz.min(), horiz.max(), normal.min(), normal.max()))

# --------------------------------------------------------------------------
# 4. revolve the closed meridian profile
# --------------------------------------------------------------------------
prof = []   # list of (r, z), meridian polygon in CCW order
prof.append((0.0, 0.0))                        # bottom centre pole
for i in range(1, len(z_out)):                 # outer bottom arc + outer wall (z ascending)
    prof.append((float(r_out[i]), float(z_out[i])))
for i in range(len(z_in) - 1, -1, -1):         # inner wall from rim down to floor
    prof.append((float(r_in[i]), float(z_in[i])))
prof.append((0.0, float(Z_FLOOR)))             # inner floor centre pole
# last point (0, Z_FLOOR) closes back to first (0, 0) along the axis (no faces on the axis segment)

N_SEG = 72
verts = []
rings = []   # per profile point: ("pole", vid) or ("ring", [vids...])
for (r, z) in prof:
    if r < 1e-9:
        vid = len(verts)
        verts.append((0.0, 0.0, float(z)))
        rings.append(("pole", vid))
    else:
        ids = []
        base = len(verts)
        for j in range(N_SEG):
            th = 2.0 * np.pi * j / N_SEG
            ids.append(base + j)
            verts.append((float(r * np.cos(th)), float(r * np.sin(th)), float(z)))
        rings.append(("ring", ids))

faces = []
for k in range(len(prof) - 1):
    A = rings[k]
    B = rings[k + 1]
    if A[0] == "pole" and B[0] == "pole":
        continue
    if A[0] == "pole":
        p = A[1]
        bi = B[1]
        for j in range(N_SEG):
            j2 = (j + 1) % N_SEG
            faces.append((p, bi[j2], bi[j]))          # degenerated quad (pole, B_j+1, B_j)
    elif B[0] == "pole":
        ai = A[1]
        p = B[1]
        for j in range(N_SEG):
            j2 = (j + 1) % N_SEG
            faces.append((ai[j], ai[j2], p))
    else:
        ai = A[1]
        bi = B[1]
        for j in range(N_SEG):
            j2 = (j + 1) % N_SEG
            faces.append((ai[j], ai[j2], bi[j2]))
            faces.append((ai[j], bi[j2], bi[j]))

verts = np.array(verts, dtype=np.float64)
faces = np.array(faces, dtype=np.int64)

# orientation sanity: signed volume must be positive (outward normals)
tri = verts[faces]
vol = float(np.sum(np.einsum("ij,ij->i", tri[:, 0], np.cross(tri[:, 1], tri[:, 2]))) / 6.0)
if vol < 0:
    faces = faces[:, ::-1].copy()
    print("flipped all face windings (volume was negative)")
    vol = -vol
print("signed volume: %.2f mm^3" % vol)

topo = G.mesh_topology(verts, faces)
print("in-memory topology:", {k: topo[k] for k in ("V", "E", "F", "watertight", "euler_characteristic",
                                                    "genus", "degenerate_faces")})

# --------------------------------------------------------------------------
# 5. write STL + verify from disk + render
# --------------------------------------------------------------------------
stl_path = OUT / "vase.stl"
G.write_stl_binary(stl_path, verts, faces)

# slice heights chosen away from mesh vertex layers (z_out grid contains 0.2-step layers near bottom)
rep = G.verify_stl_file(stl_path, slice_z_list=(0.9, 2.3, 2.7, 60.0, 119.5))
rep["wall_thickness_mm"] = dict(target=WALL, normal_min=float(normal.min()), normal_max=float(normal.max()),
                                horizontal_min=float(horiz.min()), horizontal_max=float(horiz.max()))
rep["outer_radius_at"] = {
    "z=0": 0.0,
    "z=60": float(r_out_at_z(60.0)),
    "z=120": float(r_out_at_z(120.0)),
}
rep["inner_radius_at"] = {
    "z=2.5": float(r_in[0]),
    "z=60": float(r_out_at_z(60.0) - wall_offset(60.0)),
    "z=120": float(r_in[-1]),
}
rep["open_top_rim_outer_radius_mm"] = float(r_out_at_z(120.0))
rep["open_top_rim_inner_radius_mm"] = float(r_in[-1])
rep["bottom_thickness_mm"] = Z_FLOOR
rep["scale_mm_per_px"] = SCALE
rep["rim_pixel_y"] = Y_CUT
rep["bottom_tip_pixel_y"] = Y_BOT
rep["segments"] = N_SEG
rep["profile_points"] = len(prof)

G.render_fourview(
    verts, faces, OUT / "vase.png",
    title="B-group vase  |  H = 120 mm  |  revolved profile  |  2.5 mm shell, open top  |  g = %.0f" % rep["genus"],
    base_color=(0.83, 0.62, 0.43),
)
rep["elapsed_s"] = time.time() - T0
(OUT / "vase_build_report.json").write_text(json.dumps(rep, indent=2), encoding="utf-8")
print(json.dumps(rep, indent=2))
print("elapsed %.2f s" % (time.time() - T0))
