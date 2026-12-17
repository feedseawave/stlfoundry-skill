# Ablation Study 4: Damaged 3D Scan Repair & Secondary CAD Boolean Edit

- **Date:** 2026-12-17
- **Model Tested:** DeepSeek 1214 Flash
- **Input:** [`inputs/raw_scan_mount.stl`](inputs/raw_scan_mount.stl) — binary STL (`265,334 B`, `2,680` vertices, `5,305` triangles), a synthetic damaged sensor-housing scan with multiple holes (including pinched boundary loops), isolated sharp radial spikes, 4 floating tetrahedron debris islands, 8 duplicate-face groups (`24` non-manifold edges), inconsistent face winding, and surface noise.
- **Execution Order (strict blind):** **Group B first** (standard Python only; zero access to the `forma-3d` skill) → **Group A second** (`SKILL.md` + `bin/mesh-repair.mjs` + `bin/forma-cli.mjs`).
  - *Epoch timestamps:* `b_start = 1797441311` → B finished writing all outputs at `b_bool_round2 = 1797441756` → `a_start = 1797441779` (strictly after Group B's final write).
- **Environment:** Windows amd64; Python 3.14.0 (`numpy` 2.3.5, `scipy` 1.17.0, `matplotlib` 3.10.8, `networkx` 3.6.1; **no** `trimesh`, `open3d`, `pymeshlab`, `skimage`, or `pyvista`); Node.js v24.11.0 (`sculta-3d@0.4.7`).
- **Visual Inspection:** `view_image` **was available**; DeepSeek inspected `inputs/raw_scan_mount_preview.png` and all 4 output PNGs during the session (and all 5 were re-checked during acceptance).
- **Tasks (two phases):**
  1. **Phase 1 — Inspect & Repair (`repaired_scan.stl`):** Diagnose all defects and repair into a single-component, hole-free, spike-free, smooth, strictly watertight binary STL (`WT=ok NM=0 B=0`).
  2. **Phase 2 — Secondary CAD Edit (`modified_mount.stl`):** Boolean-union `repaired_scan.stl` onto a `50 × 50 × 4 mm` mounting baseplate at `z = 0` with `R4` rounded corners and `4 × M4` through-holes (`r = 2.2 mm` at `(±18, ±18)`), producing a single watertight, 3D-printable STL (`g = 4`).

---

## Visual Comparison

### Phase 1 — Raw Scan vs. Repaired Mesh

| Raw Input (`5,305` tris, `WT=OPEN`) | Group B — Raw Python (`5,334` tris) | Group A — Skill v1.1 (`5,406` tris) |
| :---: | :---: | :---: |
| ![Raw damaged scan 4-view](inputs/raw_scan_mount_preview.png) | ![Group B repaired scan 4-view](handmade/repaired_scan.png) | ![Group A repaired scan 4-view](skill/repaired_scan.png) |

### Phase 2 — Baseplate Boolean Union (`50 × 50 × 4 mm`, `R4`, `4 × M4`)

| Group B — Raw Python (`5,882` tris) | Group A — Skill v1.1 (`10,374` tris, after `remesh(voxel_size=1.2)`) |
| :---: | :---: |
| ![Group B modified mount 4-view](handmade/modified_mount.png) | ![Group A modified mount 4-view](skill/modified_mount.png) |

---

## 1. Summary Comparison

*All 4 final STLs were independently re-verified from disk via `bin/mesh-repair.mjs inspect`; all 4 pass `WT=ok NM=0 B=0 holes=0 comps=1`.*

### 1.1 Phase 1 — Mesh Inspection & Repair

| Metric | Raw Input *(B heuristic / `inspect`)* | Group B — Raw Python (run 1st) | Group A — Skill v1.1 (run 2nd) |
|---|---|---|---|
| **Iterations** | — | **6** (2 `TypeError`s, 1 `NM=5` pinch fail, 1 smoothing drift) | **1** (`inspect` + `repair` once each) |
| **Compute / wall-clock time** | — | `~7 s` script CPU / **`~344 s` wall-clock** | **`442.5 ms`** repair / **`~29 s` wall-clock** |
| **Code size** *(original run)* | — | `17,288 B` (`b_repair.py`) | **1 CLI command** *(default `SKILL.md` flags)* |
| **Vertices / Faces** | `2,680` V / `5,305` F | `2,669` V / `5,334` F | `2,705` V / `5,406` F |
| **STL size** | `265,334 B` | `266,784 B` | `270,384 B` |
| **Components (`comps`)** | `5` (`[5289, 4, 4, 4, 4]`) | **`1`** | **`1`** |
| **Holes / open edges (`B`)** | `3` components (`13` split cycles) / `7` loops; `B = 59` | **`0`** / **`0`** | **`0`** / **`0`** |
| **Non-manifold edges (`NM`)** | `24` *(8 duplicate-face groups × 3)* | **`0`** | **`0`** |
| **Spikes *(heuristic)*** | `7` *(B)* / `4` *(`inspect`)* | **`0`** *(B)* | **`0`** *(`inspect`)* |
| **Watertight (`WT`)** | `OPEN` (`fail`) | **`ok`** | **`ok`** |
| **Volume (mm³)** | `34,037.675` | `34,613.305` | `34,776.67` |
| **Size (mm)** | `61.20 × 54.41 × 44.36` | `37.79 × 36.57 × 44.34` | `39.16 × 38.45 × 45.54` |
| **Z range (mm)** | `−0.179 … 44.179` | `0.000 … 44.343` | `−1.207 … 44.336` *(aligned in Phase 2)* |

### 1.2 Phase 2 — Baseplate Boolean Union

| Metric | Group B — Raw Python (run 1st) | Group A — Skill v1.1 (run 2nd) |
|---|---|---|
| **Method** | **Special-case planar hack:** `z = 4` clip → 205-pt non-convex loop → `ConvexHull` + ear-clip concavities (`152` tris) → filtered 2D `Delaunay` top/bottom → quad walls → BFS orient | **General 3D CSG:** `_body = load("repaired_scan.stl") \| remesh(voxel_size=1.2) \| align_z0(0)`, `_base = box \| bevel \| cut(4×cyl)`, `mount = _base \| add(_body)` |
| **Iterations** | **2** (Round 1 failed: `B = 2`, `NM = 1`) | **4** (`//` comment, `strict` self-intersection, unprefixed `--scene` parts, then clean) |
| **Compute / wall-clock time** | `3.85 s + 4.96 s` / `~124 s` wall-clock | `358.9 ms` final `eval` / `~51 s` wall-clock |
| **Code size** *(original run)* | `11,591 B` (`b_boolean.py`) | **`554 B`** (`modified_mount.forma`) |
| **Vertices / Faces** | `2,935` V / `5,882` F | `5,181` V / `10,374` F |
| **STL size** | `294,184 B` | `518,784 B` |
| **Watertight / genus** | `WT=ok NM=0 B=0 holes=0 comps=1`, `g = 4` | `WT=ok NM=0 B=0 holes=0 comps=1`, `g = 4` |
| **Size (mm)** | `50.00 × 50.00 × 44.343` | `50.00 × 50.00 × 45.306` |
| **Volume (mm³)** | `40,560.020` | `41,644.343` *(+2.67%; see note below)* |
| **Baseplate `50 × 50 × 4`, `R4`, `4 × M4` (`r = 2.2`)** | Verified (`0` verts inside `r < 2.19`, nearest `2.20`, corner max `R = 4.000`) | Verified (identical checks passed) |
| **Total wall-clock (Phase 1 + 2)** | **`~468 s` (`7.8 min`)** | **`~90 s` (`1.5 min`)** — **~5× faster** |

> **Why volumes differ by `+1,084.3 mm³` (`+2.67%`):** In Group A, `repaired_scan.stl` dipped to `z_min = −1.207 mm`, so `align_z0(0)` lifted the entire body by `+1.207 mm` before unioning with `z ∈ [0, 4]` (leaving `~1.2 mm` more of the original skirt protruding above the plate, total height `45.31` vs. `44.34 mm`). Group B flattened `z ≤ 0.25` to `0` and clipped the body at `z = 4`.

---

## 2. Iteration Logs

### Group B — Raw Python (6 Repair + 2 Boolean = 8 Iterations)

**Phase 1 (`handmade/b_repair.py`, 6 runs):**
1. **Round 1:** Initial despike (`d > 1.5`, `ratio > 3.0`) missed 3 of the `r ≈ 24` spikes; naive single-centroid fan on pinched boundary loops left **`NM = 5`**.
2. **Round 2:** Adjusted despike (`d > 3.0`, `ratio > 1.2`, removing 7 vertices / 44 faces) and added directed-cycle splitting → `TypeError` indexing a Python `list` as an `ndarray`.
3. **Round 3:** Fixed `vv = np.asarray(v)` → second `TypeError` on `v[u] - v[w]`.
4. **Round 4:** Fixed subtraction → CCW minimum-turn rule still merged two holes into a non-simple loop (**`NM = 5`**).
5. **Round 5:** Flipped turn rule to CW → split into 13 simple closed cycles, achieving `WT=ok`. However, Taubin smoothing with fixed bottom vertices pulled lower side-wall vertices (`z ≈ 7.4`) down to `z ≈ 2.4` and bulged `r` from `18` to `20.5 mm` (`54` vertices at `r > 19`) → rejected.
6. **Round 6:** Switched to free Taubin (`λ = 0.5`, `μ = −0.53`, 5 iters) and flattened original `z ≤ 0.25` vertices to `z = 0` afterward → **`WT=ok`** (`V = 2,669`, `F = 5,334`, `1.2 s`).

**Phase 2 (`handmade/b_boolean.py`, 2 runs):**
1. **Round 1:** Clipped body at `z = 4` and passed the sawtooth 205-point loop (`r = 15.5–19.1 mm`) directly as a hole to `scipy.spatial.Delaunay` → Delaunay bridged across concavities, failing with **`B = 2`, `NM = 1`**.
2. **Round 2:** Computed the 53-point `ConvexHull` of the `z = 4` loop, ear-clipped the concavities (`152` patch triangles), and fed the convex hull to 2D Delaunay → **`WT=ok`** (`V = 2,935`, `F = 5,882`, `4.96 s`).

### Group A — Skill v1.1 (1 Repair + 4 Boolean = 5 Iterations)

**Phase 1 (1 run, `442.5 ms` repair):**
- Ran `mesh-repair.mjs inspect` (`363.4 ms`) and `mesh-repair.mjs repair ... --keep-largest --fill-holes --despike 2.5 --smooth 4` (`442.5 ms`, using the unmodified example flags from `SKILL.md`).
- Single pass removed `4` debris islands and `8` bad faces, fixed `4` spikes, filled `8` holes, ran `4` Taubin iterations → **`WT=ok NM=0 B=0 holes=0 comps=1 spikes=0`**.

**Phase 2 (`skill/modified_mount.forma`, 4 evals):**
1. **Round 1 (exit 1):** Used `//` comments instead of `#` (`Forma-Pipe` treats `//` as floor division).
2. **Round 2 (exit 3):** `--strict` flagged a self-intersecting face on the repaired scan near `(-17.647, 2.904, 23.230)`; `HINT:` suggested `| remesh(voxel_size=1.2)`.
3. **Round 3 (multi-part STL pitfall):** Added `| remesh(voxel_size=1.2)` → `eval` passed (`410.85 ms`, `parts = 3`), but because `body` and `base` were not prefixed with `_`, `--scene` exported all three overlapping shells into `modified_mount.stl` (`F = 22,872`, `NM = 14,407`, `WT=OPEN`).
4. **Round 4 (pass):** Renamed helpers to `_body` and `_base` so only `mount` exported → **`358.87 ms`**, `parts = 1`, `V = 5,181`, `F = 10,374`, **`WT=ok NM=0 B=0 g=4`**, `0 LINT`, `0 PRINT_WARN`.

---

## 3. Visual Audit & Residual Defects

- **`inputs/raw_scan_mount_preview.png`:** Domed cylindrical sensor shell with top neck, large jagged side-wall holes, a hole near the upper-left dome shoulder, 4 tiny floating tetrahedra, and ~7 long radial spikes.
- **`handmade/repaired_scan.png` (Group B):** Smooth dome/neck; removed floating debris and 6 of the long spikes, leaving 1 small sharp nub around 10:30 and a tiny sliver at 3:00 in `T` view, plus a visible dark V-shaped wedge crease at the bottom skirt (`z ≈ 0–10`) where the lower hole was centroid-fanned. *(Minor renderer quirk: `b_repair.py` passed `roll` instead of `azim` for `F`, so panels `F` and `R` show the same viewing angle.)*
- **`skill/repaired_scan.png` (Group A):** All holes closed and floating debris removed, and the dome/neck is smooth, but with default `--despike 2.5` (which only fixed 4 of ~7 spikes) **3–4 residual bumps/spikes** remain visible along the left/bottom rim in `T` view (around 10:30, 9:00, 7:30, 6:30), vertical crease ridges remain along the lower skirt alongside the same bottom V-notch, and `z_min` drifted to `−1.207 mm`.
- **`handmade/modified_mount.png` (Group B):** Clean `50 × 50` rounded baseplate with 4 circular holes, though the filtered 2D Delaunay top face shows pronounced long diagonal triangle-fan lines radiating from the corners and holes, and the lower-skirt V-notch remains visible.
- **`skill/modified_mount.png` (Group A):** After `remesh(voxel_size=1.2)`, the housing surface is visibly smoother, the baseplate is flat and crisp without diagonal triangle-fan artifacts, the V-notch is much smaller, and the residual bumps along the left rim are softened into small rounded lumps (though still faintly visible in `T` view because the underlying `repaired_scan.stl` was not re-despiked with a tighter threshold).

---

## 4. Fairness, Limitations & Metric Notes

1. **Different defect heuristics between `b_repair.py` and `mesh-repair.mjs inspect`:** On the exact same `raw_scan_mount.stl`, Group B's `analyze_tri()` reported `holes = 3` (boundary components; 13 simple cycles after splitting pinch vertices) and `spikes = 7`, while `mesh-repair.mjs inspect` reported `holes = 7` and `spikes = 4`. Likewise, running `mesh-repair.mjs inspect` on the finished `skill/modified_mount.stl` reports `spikes = 24` because its 1-ring edge-ratio heuristic fires on sharp CAD bevels and uniform voxel-remeshed facets, not actual scan defects (`WT` remains `ok`).
2. **Baseline library constraint:** The test machine had no `trimesh`, `open3d`, or `pymeshlab` installed, so Group B wrote all mesh repair and boolean stitching from scratch. That matches the target deployment scenario of `forma-3d-skill` (zero-dependency offline CPU environments without heavy Python 3D stacks).
3. **Generality of Phase 2:** Group B's `b_boolean.py` is **not** a general 3D boolean engine; it works only because the cut is a single horizontal plane (`z = 4`) intersecting a single simple loop. Any tilted boss, side cutout, or multi-branch intersection would require a completely different algorithm, whereas Group A's `add()` / `cut()` works on arbitrary 3D geometry.
4. **Actionable skill improvements noted (not applied mid-benchmark):**
   - `mesh-repair.mjs --despike 2.5` was conservative on wide/seam-adjacent spikes (fixing 4 of ~7) and left `z_min = −1.207 mm`; a tighter default or optional `--despike 1.8–2.0` + post-repair bottom-alignment hint (`--align-z0` or `align_z0(0)`) would improve one-shot scan cleanup.
   - `forma-cli.mjs` / `SKILL.md` can remind agents that `#` is the comment token (not `//`) and warn when `--scene` writes multiple overlapping unprefixed solids into a single STL.
   - Original `handmade/` and `skill/` STLs/PNGs were left untouched. Only Chinese docstrings and hardcoded local paths in `handmade/b_repair.py`, `handmade/b_boolean.py`, and `skill/modified_mount.forma` were cleaned for portability, and `skill/before_inspect.png` was omitted as an exact duplicate of `inputs/raw_scan_mount_preview.png` (MD5 `47a8400fc420cf128680186949038ed1`).

---

## 5. Conclusion

Both groups completed both phases cleanly (`WT=ok NM=0 B=0 holes=0 comps=1`, `g = 4`, exact `50 × 50 × 4 mm` `R4` baseplate with `4 × M4` through-holes).

- **Phase 1 (scan repair)** showed the sharpest gap: `bin/mesh-repair.mjs` repaired the scan in **1 command / `442.5 ms`** (`~29 s` wall-clock) vs. **6 iterations / `~344 s` wall-clock** and `17.3 KB` of custom Python — though Group A's default `--despike 2.5` left 3–4 mild residual bumps compared with Group B's hand-tuned vertex-deletion despiker.
- **Phase 2 (CAD edit)** took **`554 B`** of declarative `.forma` (`4` fast evals, `~51 s` wall-clock) with true general 3D CSG vs. **`11.6 KB`** of single-plane bespoke Python (`2` runs, `~124 s` wall-clock), yielding a cleaner, more uniform baseplate and body surface after `remesh(voxel_size=1.2)` at roughly 2× the triangle count (`10,374` vs. `5,882`).
- **End-to-end:** **`~1.5 min`** (skill) vs. **`~7.8 min`** (raw Python) — roughly **5× faster**, with **`554 B`** vs. **`28.9 KB`** of task-specific code.

---

## 6. Reproducibility

Run from `benchmarks/stl-repair-and-edit/` *(note: `bin/forma-cli.mjs` was subsequently renamed to `bin/sculta-cli.mjs` in `stlfoundry-skill` v1.1)*:

```bash
# Group B (raw Python baseline)
python handmade/b_repair.py
python handmade/b_boolean.py

# Group A (forma-3d skill)
node ../../bin/mesh-repair.mjs inspect inputs/raw_scan_mount.stl
node ../../bin/mesh-repair.mjs repair inputs/raw_scan_mount.stl \
  --out skill/repaired_scan.stl --keep-largest --fill-holes \
  --despike 2.5 --smooth 4 --render skill/repaired_scan.png
(cd skill && node ../../../bin/forma-cli.mjs eval --strict --critique --scene \
  --unit mm --out modified_mount.stl --render modified_mount.png modified_mount.forma)
node ../../bin/mesh-repair.mjs inspect skill/modified_mount.stl
```

---

## 7. Artifacts

| Group | Directory | Files |
|---|---|---|
| **Inputs** | [`inputs/`](inputs/) | [`raw_scan_mount.stl`](inputs/raw_scan_mount.stl) (`265,334 B`), [`raw_scan_mount_preview.png`](inputs/raw_scan_mount_preview.png) (`195,702 B`) |
| **B (Raw Python)** | [`handmade/`](handmade/) | [`repaired_scan.stl`](handmade/repaired_scan.stl) (`266,784 B`), [`repaired_scan.png`](handmade/repaired_scan.png), [`modified_mount.stl`](handmade/modified_mount.stl) (`294,184 B`), [`modified_mount.png`](handmade/modified_mount.png), [`b_repair.py`](handmade/b_repair.py) (`17,311 B`), [`b_boolean.py`](handmade/b_boolean.py) (`11,622 B`), [`handmade_repair_log.json`](handmade/handmade_repair_log.json), [`handmade_boolean_log.json`](handmade/handmade_boolean_log.json) |
| **A (Skill v1.1)** | [`skill/`](skill/) | [`repaired_scan.stl`](skill/repaired_scan.stl) (`270,384 B`), [`repaired_scan.png`](skill/repaired_scan.png), [`modified_mount.forma`](skill/modified_mount.forma) (`545 B`), [`modified_mount.stl`](skill/modified_mount.stl) (`518,784 B`), [`modified_mount.png`](skill/modified_mount.png) |
