# Ablation Study: USS Enterprise (CVN-65) 3D Modeling — How Much Does `forma-3d-skill` Help?

- **Date:** 2026-12-15
- **Model Tested:** DeepSeek 1214 Flash
- **Prompt:** `help me create enterprise ac`
- **Task:** Generate a watertight, 3D-printable STL model of the USS Enterprise (CVN-65) aircraft carrier (`300 × 66 × 30 mm`)
- **Independent Variable:** Using `forma-3d-skill` (**Group A**) vs. raw Python mesh generation without the skill (**Group B**), holding the target geometry, envelope dimensions, and runtime environment constant.

---

## Visual Comparison

| Group A — With `forma-3d-skill` (Single Monolithic STL, 1,532 faces) | Group B — Hand-Written Python Baseline (14 Separate STLs, 364 faces) |
| :---: | :---: |
| ![Group A — forma-3d-skill 4-view studio render](skill/enterprise.png) | ![Group B — matplotlib 4-view render](handmade/carrier_b.png) |

---

## 1. Experimental Design

| Dimension | Group A (`forma-3d-skill`) | Group B (Hand-Written Baseline) |
|---|---|---|
| **Workflow** | Full `forma-3d` skill loop (`Forma-Pipe` → `forma-cli eval --strict --critique --scene`) | No skill: hand-written Python (`numpy` + stdlib) mesh synthesis & binary STL writer |
| **Verification** | Engine-enforced manifold invariants (`WT`/`NM`/`B`/`g`), deterministic `--critique` lint, and `section()` queries | Custom verification script: 2-face-per-edge check, Euler characteristic (`V − E + F = 2`), divergence-theorem volume |
| **Rendering** | Built-in zero-GPU 4-view studio PNG (`F` / `R` / `T` / `ISO`) | Custom `matplotlib` 4-view `Poly3DCollection` script |

---

## 2. Quantitative & Qualitative Comparison

| Metric | Group A (`forma-3d-skill`) | Group B (Hand-Written Python) |
|---|---|---|
| **Watertightness** | `WT=ok NM=0 B=0 g=0` (engine-verified) | All 14 parts passed self-check (`bad_edges=0`, `V−E+F=2`, `vol > 0`) |
| **Iterations to Pass** | **2** | **4** |
| **Validation Latency** | ~0.10–0.36 s per full eval + render | Sub-second (embedded in script) |
| **Code Size** | **4.2 KB** (`enterprise.forma`) | **7.5 KB** (`make_carrier.py`) + **2.0 KB** (`render_views.py`) |
| **Mesh Detail** | Monolithic **V=768, F=1,532** (`loft segs=24`, beveled island, smooth hull flare) | **364 faces** total (sharp faceted blocks, no bevels/fillets) |
| **Deliverable Form** | **1 monolithic STL** (`76.7 KB`, single-piece printable) | **14 separate STLs** (`19.4 KB` total; print & glue separately) |
| **Island Superstructure** | 2-tier stacked beveled island + mast + radar panel | Single block + mast + radar (separate files) |
| **Deck Aircraft** | 5 aircraft | 3 aircraft |
| **Preview Render** | Built-in 512×512 shaded 4-view studio PNG | Hand-tuned `matplotlib` 4-view (suffers from z-sorting occlusion in `ISO`) |
| **Craftsmanship Lint** | Automated `--critique` lint (caught 27 issues in Round 1 and guided fixes) | None (topology self-check only) |

---

## 3. Iteration Log

### Group A — `forma-3d-skill` (2 Iterations)
1. **Round 1:** Passed strict watertightness immediately, but `--critique` reported **27 lint findings** — `FLOATING_SHELL` (kissing faces without overlap) and `PART_INTERSECTION` (unprefixed sub-parts exported alongside the merged ship). Following the skill guidelines, every joint was given a `0.3–0.5 mm` overlap, intermediate solids were prefixed with `_`, and deck elevators were shifted clear of the island.
2. **Round 2:** Clean build — `WT=ok NM=0 B=0 g=0`, **0 lint findings**, monolithic volume `128,083.2 mm³`, exact envelope `300.00 × 66.00 × 30.00 mm`.

### Group B — Hand-Written Python (4 Iterations)
1. **Round 1:** Polygon vertex cleanup inside ear-clipping triangulation caused vertex index misalignment between the bottom cap and side strip (`bad_edges=5`).
2. **Round 2:** Collinear points on one loft section were stripped by `clean_polygon`, mismatching the bottom loop (8 vertices) against the side strip (10 vertices) (`bad_edges=6`).
3. **Round 3:** Added slight geometric perturbation to eliminate collinearity → all 14 parts (hull + 13 deck/superstructure parts) passed watertight self-check.
4. **Round 4:** Read-back verification caught an off-by-one byte bug in the 80-byte binary STL header length calculation; fixed to produce valid binary STLs.

> Every failure in Group B had to be discovered and diagnosed manually by writing custom checks; in Group A, strict manifold verification and `--critique` pinpointed issues in fractions of a second.

---

## 4. Fairness, Limitations & Post-Experiment Visual Audit

1. **Order Effect (Conservative Bias):** Group A ran first, so the `forma-3d-skill` principles (e.g., overlap discipline and watertight verification criteria) were already in context during Group B. A randomized or B-first order would likely widen the gap further; this study therefore **underestimates** the benefit of the skill.
2. **Baseline Capability Ceiling:** Without a CSG boolean engine, pure Python/NumPy cannot merge arbitrary protruding superstructure onto a lofted hull into a single watertight solid without implementing a full 3D boolean kernel. Outputting 14 separate STLs reflects a genuine structural limitation of the no-skill path rather than shortcutting.
3. **Visual Inspection During Run vs. Post-Experiment Audit:** During the original run, automated browser/image inspection was unavailable, so neither group received human/VLM visual review inside the loop (only automated pixel-presence checks were run). A **post-experiment visual audit** of the exported PNGs revealed two important takeaways:
   - **Both groups share a real placement error:** the port waist catapult (`_cat3` at `y=-31`, `x=-27..57`) overhangs past the angled port deck edge (`y=-26` at `x=0`) into mid-air, and the tiny deck aircraft polygon has slightly asymmetric wings (`+2.0` vs `-1.2`). This directly validates Step 4 of `SKILL.md`: automated `WT=ok` + `0 lint` guarantees topological health, **not** visual/layout correctness — visual inspection of the 4-view PNG remains essential.
   - **Preview renderer gap:** Group A's studio rasterizer shows clear depth occlusion and surface shading across all 4 quadrants, whereas Group B's `matplotlib` `Poly3DCollection` lacks proper cross-collection z-buffering, causing the hull to occlude the flight deck and catapults in `ISO` view.
4. **Baseline Scope:** "No skill" excludes `forma-3d` and its documentation while permitting standard pre-installed Python scientific libraries (`numpy`, `matplotlib`).

---

## 5. Conclusion

**`forma-3d-skill` delivers a substantial engineering advantage — especially for lightweight/flash models.** The difference is not merely whether a watertight mesh can be produced at all, but:

1. **Iteration Efficiency:** 2 turns vs. 4 turns, with deterministic sub-second manifold & lint diagnostics instead of writing and debugging custom geometry checks.
2. **Fabrication Quality:** A single, ready-to-slice monolithic STL with beveled features, smooth multi-section lofting (1,532 faces), and multi-material preview readability — vs. 14 faceted glue-together parts (364 faces).
3. **Quality Gates:** Built-in `--strict`, `--critique`, `section()`, and `clearance()` catch assembly intersections and floating shells automatically, whereas ad-hoc Python checks only prove closedness.
4. **End-to-End Packaging:** One command produces STL + shaded 4-view PNG (+ optional SVG blueprint / 3MF / GLB / STEP); without the skill, every piece of tooling has to be hand-built.

---

## 6. Artifacts

| Group | Directory | Files |
|---|---|---|
| **A (`forma-3d-skill`)** | [`skill/`](skill/) | [`enterprise.forma`](skill/enterprise.forma), [`enterprise.stl`](skill/enterprise.stl) (monolithic, 76.7 KB), [`enterprise.png`](skill/enterprise.png) |
| **B (Hand-written Python)** | [`handmade/`](handmade/) | [`make_carrier.py`](handmade/make_carrier.py), [`render_views.py`](handmade/render_views.py), 14 part `.stl` files, [`carrier_b.png`](handmade/carrier_b.png) |
