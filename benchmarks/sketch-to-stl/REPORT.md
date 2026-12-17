# Ablation Study 3: 2D Line-Art Sketch to Watertight STL

- **Date:** 2026-12-17 (UTC+8)
- **Model Tested:** DeepSeek 1214 Flash
- **Execution Order (strict blind):** **Group B first** (`01:14:27`–`~01:22:30`, zero access to the `forma-3d` skill; standard Python only) → **Group A second** (`01:22:35`–`~01:24:30`, reading `SKILL.md` and running `bin/sketch2forma.mjs` + `bin/forma-cli.mjs`).
- **Environment:** Windows amd64; Python 3.14.0 (`numpy` 2.3.5, `scipy` 1.17.0, `Pillow` 12.1.0, `matplotlib` 3.10.8); Node.js v24.11.0 (`sculta-3d@0.4.7`).
- **Visual Inspection:** Unlike Experiments 1 and 2, `view_image` **was available** during this run; DeepSeek visually inspected both inputs and all 4 output PNGs during execution (and all 4 were re-checked during acceptance).
- **Tasks (both required):**
  1. **L-Bracket (`inputs/bracket_lineart.png`, `600 × 420` RGBA, `~5 px` stroke):** Contains 3 circular mounting holes, 1 triangular lightening cutout, a small `~3 px` gap on the top edge (`x = 299..302`), and a stray diagonal tick on the right edge (`x = 550..582`). Convert to a watertight `80 mm` wide, `6 mm` thick STL with `0.4 mm` top/bottom chamfers and all 4 holes passing cleanly through (`g = 4`, slice `loops = 5`).
  2. **Revolved Vase (`inputs/vase_profile.png`, `400 × 520` RGBA, `~5 px` stroke):** Symmetric closed side profile with a gently arched top stroke and shallow curved bottom. Convert to a watertight `120 mm` tall revolved STL shelled to `2.5 mm` wall thickness with an open top (`g = 0`, upper slice `loops = 2`).

---

## Visual Comparison

### Task 1 — L-Bracket (`80 × ~53 × 6 mm`, 4 through-holes, `0.4 mm` bevel)

| Input Sketch (`600 × 420`) | Group B — Raw Python (1,620 tris) | Group A — Skill v1.1 (352 tris) |
| :---: | :---: | :---: |
| ![Bracket input line-art](inputs/bracket_lineart.png) | ![Group B bracket 4-view](handmade/bracket.png) | ![Group A bracket 4-view](skill/bracket.png) |

### Task 2 — Shelled Vase (`H = 120 mm`, `2.5 mm` wall, open top)

| Input Sketch (`400 × 520`) | Group B — Raw Python (23,904 tris) | Group A — Skill v1.1 (3,840 tris) |
| :---: | :---: | :---: |
| ![Vase input line-art](inputs/vase_profile.png) | ![Group B vase 4-view](handmade/vase.png) | ![Group A vase 4-view](skill/vase.png) |

---

## 1. Timeline & Summary Comparison

*Both groups' final STLs were verified from disk using the same shared read-back script (`handmade/verify_stl.py`) and independently re-verified via `bin/mesh-repair.mjs inspect`. All 4 STLs pass `WT=ok NM=0 B=0 holes=0 comps=1`.*

| Metric | Group B — Raw Python (run 1st) | Group A — Skill v1.1 (run 2nd) |
|---|---|---|
| **Session timestamps (UTC+8)** | `01:14:27` → `~01:22:30` | `01:22:35` → `~01:24:30` |
| **Wall-clock time** *(incl. LLM + tool calls)* | `~8 min` | **`~2 min`** |
| **Formal build iterations** | **6** (bracket 2 + vase 4) | **3** (bracket 2 + vase 1; plus 4 `--simplify` parameter probes) |
| **Code written / generated** | `39,123 B` build + lib (`geomlib.py` ~500 lines + `bracket_build.py` + `vase_build.py`) + `1,893 B` (`verify_stl.py`) | **`2,040 B`** (`bracket.forma` `1,384 B` + `vase.forma` `656 B`) |
| **Reusability** | `bracket_build.py` hardcodes the fitted pixel coordinates from one-off probes; custom logic for each shape | General-purpose CLI (`sketch2forma.mjs`) working directly on PNG/JPG/BMP/SVG |
| **Gap & stray-line handling** | Histogram detection of `3 px` top gap → straight bridge; discard stray tick; least-squares geometric fits | `--close 4` heals the gap; open stray stroke ignored automatically; `holes = 4` extracted automatically |
| **Bracket dimensions (mm)** | **`80.000 × 53.333 × 6.000`** *(exact)* | `79.460 × 52.650 × 6.000` *(width `−0.54 mm` / `−0.68%`)* |
| **Bracket `0.4 mm` chamfer** | Exact 4-ring chamfer (`z = 0 / 0.4 / 5.6 / 6.0`) | Default `--simplify 0.35` clamped bevel to `0.1694`; `--simplify 0.15` succeeded at `0.4 mm` with no warning |
| **Bracket holes** | 3 true-circle `64-gons` (`r = 4.6747 mm`) + 3-vertex triangle | 3 approximate `13-gons` + 7-vertex triangle (slight corner beveling/facets) |
| **Bracket topology & slices** | `V = 804`, `F = 1,620` tris, `g = 4`, `loops = 5/5/5`, `15,044.4 mm³` | `V = 170`, `F = 352` tris (`236` poly), `g = 4`, `loops = 5/5/5`, `14,607.9 mm³` (`−2.9%`) |
| **Bracket STL / PNG size** | `81,084 B` / `342,625 B` | **`17,684 B`** / **`41,968 B`** |
| **Vase height / max Ø (mm)** | `120.000` / `75.321` | `120.000` / `74.820` |
| **Vase wall thickness (mm)** | Local-normal `2.500` by construction (horizontal `2.500–6.628`); floor `2.5` | `features`: `wall_min = 2.500`, `wall_p01 = 2.500`, `wall_med = 2.500` |
| **Vase top mouth & overhang** | Flat rim at `z = 120`: outer `r = 16.307`, inner `r = 10.161` (**`Ø20.32 mm`** opening); straight inner wall, no inner roof | Narrow **`Ø~12.5 mm`** opening (`r ≈ 6.2–6.3`); `771.3 mm²` horizontal inner roof at `z = 116.84` (**caught by `PRINT_WARN [HORIZONTAL_OVERHANG]`**) |
| **Vase bottom** | Shallow curved bottom (faithful to sketch; minimal bed contact at `z = 0`) | Flat circular base (`r = 9.15 mm`, `262.27 mm²` flat bed contact) |
| **Vase topology & slices** | `V = 11,954`, `F = 23,904` tris, `g = 0`, `loops = 1/1/2/2/2`, `54,206.7 mm³` | `V = 1,922`, `F = 3,840` tris (`1,968` poly), `g = 0`, `loops = 1/1/2/2/2`, `55,618.0 mm³` (`+2.6%`) |
| **Vase STL / PNG size** | `1,195,284 B` / `1,040,936 B` | **`192,084 B`** / **`190,276 B`** |
| **Automated audit** | Custom watertightness, genus, and slice checks (no overhang audit) | `lint`: `0 findings` on both; `features` wall thickness; `PRINT_WARN` flagged the vase inner roof overhang |

*(Slice heights for bracket: `z = 0.2 / 3.0 / 5.8 mm`. Slice heights for vase: `z = 0.9 / 2.3 / 2.7 / 60.0 / 119.5 mm`, avoiding exact `0.2 mm` mesh vertex layers.)*

---

## 2. Iteration Logs

### Group B — Raw Python (6 Formal Iterations)

**Bracket (2 iterations, `1.36 s` script runtime incl. render):**
1. **Round 1 (fail):** Top-cap area assertion failed (`2,349.7395` vs. `2,349.3498 mm²`, diff `0.390 mm²`). Diagnosis showed the triangulation was valid; the assertion mistakenly subtracted analytic `πr²` instead of the exact 64-gon inscribed-polygon area.
2. **Round 2 (pass):** Fixed expected area formula → `V = 804`, `F = 1,620`, watertight, `g = 4`, `loops = 5/5/5`, exact `80 × 53.333 × 6 mm`.

**Vase (4 iterations, `3.89 s` script runtime incl. render on Round 4):**
1. **Round 1 (fail):** Bottom-arc column scan returned slice-relative row indices (missing `+455` offset), causing a `67 px` jump in `r(y)` and `NaN` propagation into the inner radius and renderer.
2. **Round 2 (fail):** Bottom scan still included side-wall columns, and concatenated `z` grids duplicated `z = 115.0`, causing divide-by-zero in `np.gradient` → `NaN`.
3. **Round 3 (geometry pass, slice bug):** Filtered bottom points (`yc >= 471.5`) and deduplicated `z = 115.0` → watertight `g = 0` mesh, but slicing at `z = 1.0` hit a `0.2 mm` vertex layer directly and reported `loops = 0`.
4. **Round 4 (pass):** Moved slice planes to `0.9 / 2.3 / 2.7 / 60.0 / 119.5 mm` → `loops = 1/1/2/2/2`.

### Group A — Skill v1.1 (3 Formal Iterations + 4 Parameter Probes)

**Bracket (2 iterations; final `eval` `0.40 s` wall / `62 ms` kernel):**
1. **Round 1 (bevel clamped):** Ran `sketch2forma.mjs ... --width 80 --thickness 6 --bevel 0.4 --close 4` (default `--simplify 0.35`). Watertight (`g = 4`, `loops = 5`), but `forma-cli` warned: `bevel: width=0.4 clamped to 0.1694 to fit edge geometry`.
   - *4 quick probes:* Tested `--simplify 0.15 / 0.25 / 0.6 / 1.0`; only `0.15` cleared the bevel clamp.
2. **Round 2 (pass):** Re-ran with `--simplify 0.15 --close 4` → `V = 170`, `F = 236` poly (`352` STL tris), `WT=ok NM=0 B=0 g=4`, `loops = 5`, `0 WARN`, `0 lint findings`, `size = 79.46 × 52.65 × 6.00 mm`.

**Vase (1 iteration; `eval` `0.51 s` wall / `102 ms` kernel):**
1. **Round 1 (pass with `PRINT_WARN`):** Ran `sketch2forma.mjs ... --revolve --height 120 --out vase.forma` (21-point meridian profile), inserted `| shell(2.5, open_top=true)` per the prompt, and compiled → `WT=ok NM=0 B=0 g=0`, `0 lint findings`, `wall_min = 2.500 mm`, `size = 74.82 × 74.82 × 120.00 mm`. `PRINT_WARN` reported `HORIZONTAL_OVERHANG` (`771.3 mm²` at `z = 116.84 mm`) under the narrowed top opening.

---

## 3. Fairness, Limitations & Tooling Findings

1. **Strict order & mild learning effect:** Group B finished both STLs (`01:17:14` and `01:21:55`) before Group A's first read of the skill directory (`01:22:35`). Running B first prevents leakage into the baseline, while giving Group A prior awareness of the `3 px` gap and hole count.
2. **Not strictly zero-tuning:** Both groups required engineering judgment. Group A switched `--close` from `2` to `4` (to heal the `3 px` gap), probed `--simplify 0.15` (to avoid bevel clamping), and added the `| shell(2.5, open_top=true)` line requested in the prompt.
3. **Two concrete `sketch2forma.mjs` weaknesses surfaced:**
   - **Width drift (`−0.68%`):** Passing `--width 80` produced `79.46 mm` because RDP simplification and short-edge pruning shrink the outer bounding box slightly *after* scaling (a post-simplification rescale would eliminate this).
   - **Closed-top vase profile:** Because `vase_profile.png` has a gently arched closed stroke across the mouth, `sketch2forma --revolve` followed the stroke inward to `(r = 6.37, z = 120.00)` instead of opening the rim at the flared shoulder (`r ≈ 16.3 mm`). `shell(2.5, open_top=true)` therefore left a narrow `Ø12.5 mm` hole and a `771.3 mm²` flat inner roof (`PRINT_WARN` caught it accurately). Trimming the top cap points above the shoulder in `vase.forma` (or adding an open-rim mode) would match Group B's wide mouth.
   - **Polygonal holes:** RDP tracing leaves `13-gon` approximations for circular holes rather than fitting analytic circles (compare Group B's smooth `64-gon` circles).
4. **No physical print / slicer run:** Printability is assessed from manifold topology, cross-section loops, and deterministic overhang diagnostics; no external slicer (PrusaSlicer/Cura) was executed.
5. **Single trial:** One model, one prompt pair, one run; wall-clock times reflect end-to-end session latency (LLM reasoning + tool calls) rather than pure CPU benchmarks.

---

## 4. Conclusion

Both groups satisfied every core topology and feature requirement (`bracket`: watertight, `g = 4`, `loops = 5`, `0.4 mm` chamfer; `vase`: watertight, `g = 0`, `H = 120 mm`, `2.5 mm` open-top shell).

- **Group A (skill)** was **~4× faster** (`~2 min` vs. `~8 min`), needed **half as many formal iterations** (`3` vs. `6`), produced **~20× less code** (`2 KB` vs. `41 KB`), generated **5–6× lighter STLs** (`17.7 KB` / `192 KB` vs. `81 KB` / `1.20 MB`), stayed reusable on arbitrary sketches, and automatically emitted `lint`, `features`, and `PRINT_WARN` diagnostics.
- **Group B (raw Python)** achieved higher geometric fidelity on this specific pair — exact `80.000 mm` width, smooth `64-gon` circles, and a wide `Ø20.32 mm` unobstructed vase mouth — at the cost of ~500 lines of bespoke geometry/triangulation code, 4× longer iteration time, and hardcoded pixel coordinates for the bracket.

---

## 5. Reproducibility

Run from `benchmarks/sketch-to-stl/` *(note: `bin/sketch2forma.mjs` and `bin/forma-cli.mjs` were subsequently renamed to `bin/sketch2sculta.mjs` and `bin/sculta-cli.mjs` in `stlfoundry-skill` v1.1)*:

```bash
# Group B (raw Python baseline)
(cd handmade && python bracket_build.py && python vase_build.py)
python handmade/verify_stl.py handmade/bracket.stl handmade/vase.stl

# Group A (forma-3d skill)
node ../../bin/sketch2forma.mjs inputs/bracket_lineart.png \
  --width 80 --thickness 6 --bevel 0.4 --close 4 --simplify 0.15 --out skill/bracket.forma
node ../../bin/forma-cli.mjs eval --strict --critique --scene --unit mm \
  --out skill/bracket.stl --render skill/bracket.png skill/bracket.forma

node ../../bin/sketch2forma.mjs inputs/vase_profile.png \
  --revolve --height 120 --out skill/vase.forma
# Insert `  | shell(2.5, open_top=true)` directly after `sketch_part = revolve(_profile, segs=48)`
node ../../bin/forma-cli.mjs eval --strict --critique --scene --unit mm \
  --out skill/vase.stl --render skill/vase.png skill/vase.forma

python handmade/verify_stl.py skill/bracket.stl skill/vase.stl
```

---

## 6. Artifacts

| Group | Directory | Files |
|---|---|---|
| **Inputs** | [`inputs/`](inputs/) | [`bracket_lineart.png`](inputs/bracket_lineart.png) (`9,221 B`), [`vase_profile.png`](inputs/vase_profile.png) (`8,965 B`) |
| **B (Raw Python)** | [`handmade/`](handmade/) | [`bracket.stl`](handmade/bracket.stl) (`81,084 B`), [`bracket.png`](handmade/bracket.png), [`bracket_build.py`](handmade/bracket_build.py) (`6,253 B`), [`bracket_build_report.json`](handmade/bracket_build_report.json), [`geomlib.py`](handmade/geomlib.py) (`19,850 B`), [`vase.stl`](handmade/vase.stl) (`1,195,284 B`), [`vase.png`](handmade/vase.png), [`vase_build.py`](handmade/vase_build.py) (`13,020 B`), [`vase_build_report.json`](handmade/vase_build_report.json), [`verify_stl.py`](handmade/verify_stl.py) (`1,893 B`) |
| **A (Skill v1.1)** | [`skill/`](skill/) | [`bracket.forma`](skill/bracket.forma) (`1,384 B`), [`bracket.stl`](skill/bracket.stl) (`17,684 B`), [`bracket.png`](skill/bracket.png), [`vase.forma`](skill/vase.forma) (`656 B`), [`vase.stl`](skill/vase.stl) (`192,084 B`), [`vase.png`](skill/vase.png) |
