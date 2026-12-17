# Ablation Study 2: Ohio-Class SSBN (300 mm) — Strict Blind B-First Order & Strong-Model Reference

- **Date:** 2026-12-16 (Groups B & A); 2026-12-17 (Group C reference)
- **Models Tested:** DeepSeek 1214 Flash (Groups B & A); Gemini 4 Neon (Group C strong-model reference)
- **Task:** Build a watertight, 3D-printable 300 mm-class Ohio-class ballistic missile submarine (SSBN) STL with a revolved hull, tapered stern cone, teardrop sail, missile-deck hump, tail fins, and 7-blade propeller.
- **Changes vs. [Experiment 1 (Carrier)](../ablation-carrier/REPORT.md):**
  1. **Reversed (strict blind) order:** Group B (hand-written Python) ran **first** without reading or calling the skill, preventing knowledge leakage from `SKILL.md` into the baseline.
  2. **New curved-body subject:** Shifted from a flat-deck carrier to a revolved submarine hull with curved-surface junctions and a tapered tail cone (testing generalization, not carrier-specific heuristics).
  3. **Upgraded skill (v1.1):** Engine upgraded to `sculta-3d@0.4.7`, adding `bin/forma-cli.mjs`'s deterministic 3D-printability audit (`PRINT_WARN`), `features` inspection, and `bin/mesh-repair.mjs`.
  4. **Three-way comparison:** Added **Group C** (a strong model using the same skill) to separate *tooling limits* from *lightweight-model limits*.

---

## Visual Comparison

| Group B — DeepSeek 1214 Flash, Raw Python (8 separate STLs, 908 tris) | Group A — DeepSeek 1214 Flash + Skill v1.1 (1 monolithic STL, 1,148 tris) | Group C — Gemini 4 Neon + Skill v1.1 (1 monolithic STL, 5,896 tris) |
| :---: | :---: | :---: |
| ![Group B — matplotlib 4-view render](handmade/sub_b.png) | ![Group A — forma-3d-skill 4-view studio render](skill/ohio.png) | ![Group C — strong-model 4-view studio render](strong_model/ohio_strong.png) |

### Group C Close-Up (Isometric)

![Group C — strong-model isometric render](strong_model/ohio_strong_iso.png)

> **Key visual-audit takeaway (missed during DeepSeek's blind text-only run):** In **Group B's** `R` and `ISO` views, both the vertical tail rudder and the horizontal stern planes are **visibly floating in mid-air** above the tapered tail cone — even though Group B's self-check printed `ALL OK`. In **Group A**, every fin is solidly merged into the hull, but the full-length rectangular plinth (`305 × 26 × 12.5 mm`) buries the lower half of the hull and meets the lower blades of the flat star propeller. **Group C** uses two slim display cradles plus a connecting rail, preserving the full hull silhouette and an unobstructed pitched 7-blade brass propeller.

---

## 1. Quantitative & Qualitative Comparison

*STL triangle counts, byte sizes, and volumes below were independently re-verified from disk via `bin/mesh-repair.mjs inspect`; polyhedral counts, Euler genus `g`, and audit diagnostics come from `bin/forma-cli.mjs eval --strict --critique --scene --unit mm`.*

| Metric | Group B — Raw Python (DeepSeek, run 1st) | Group A — Skill v1.1 (DeepSeek, run 2nd) | Group C — Skill v1.1 (Gemini 4 Neon, ref.) |
|---|---|---|---|
| **Iterations to pass** | **3** (stopped at per-part closedness) | **7** (4 spent on `PRINT_WARN` fixes) | **2** |
| **Deliverable form** | **8 separate STLs** (print & glue) | **1 monolithic STL** (single-piece) | **1 monolithic STL** (single-piece) |
| **Watertightness** | Per-part `V − E + F = 2`, `bad = 0` (all 8) | `WT=ok NM=0 B=0 g=0` | `WT=ok NM=0 B=0 g=1` *(hull + stand loop)* |
| **Vertices / Faces** | `470` V / `908` STL tris total | `576` V / `1,110` poly (`1,148` STL tris) | `2,948` V / `5,700` poly (`5,896` STL tris) |
| **Total STL size** | `46,072 B` (8 files) | `57,484 B` (1 file) | `294,884 B` (1 file) |
| **Volume (mm³)** | `105,442.9` *(unmerged sum of 8 parts)* | `150,564.6` *(includes solid plinth)* | `117,194.8` *(includes slim cradles + rail)* |
| **Bounding box (mm)** | `300.00 × 24.00 × 24.00` *(hull only)* | `307.50 × 26.00 × 32.20` | `303.75 × 24.00 × 44.50` |
| **Code size** *(original run)* | `8,273 B` (`make_sub.py`) + `1,696 B` (`render_sub.py`) | `3,314 B` (`ohio.forma`) | `4,752 B` (`ohio_strong.forma`) |
| **Critique / engine WARN** | None | `0 LINT`, `2 WARN` *(open revolve ends `r > 0`)* | `0 LINT`, `0 WARN` |
| **Print audit (`PRINT_WARN`)** | None *(not run by Group B)* | `1 HORIZONTAL_OVERHANG` (`225.1 mm²` at `z = 15.89`, intentional cantilevered tail planes) | `4 HORIZONTAL_OVERHANG` (`359.1–1,241.1 mm²` at `z = 4.43–6.53`, elevated keel — needs tree supports upright) |
| **Floating / detached parts** | **Yes** — rudder floats `3.7–9.5 mm` above tail cone; horizontal planes sit above tail cone at `z = 7.9..9.5` | **None** — caught by `FLOATING_SHELL × 4` in Round 3 and sunk into hull | **None** — all fins embedded in tail cone |
| **Detail highlights** | Faceted blocks; flat 7-point star disc prop; no stand | Beveled teardrop sail; tapered hump; flat star prop; heavy full-length plinth | 24 Trident II hatch caps; beveled sail + fairwater planes + dual masts; cruciform stern fins; pitched 7-blade brass prop; 2 slim cradles + rail |
| **Preview render** | Custom `matplotlib` 4-view | Built-in `512 × 512` shaded 4-view PNG | Built-in `512 × 512` 4-view + `ISO` PNG |

### Independent Check of Group B's Floating Tail Fins

In `handmade/make_sub.py`, the hull tapers linearly from `r = 10.0 mm` at `x = 100` to `r = 7.5 mm` at `x = 120`, `r = 4.0 mm` at `x = 135`, and `r = 1.5 mm` at `x = 150`:

- **Vertical rudder** (`x = 115..145`, `z = 11.8..19.8`): hull radius is `8.13 mm` at `x = 115` and `2.33 mm` at `x = 145`, leaving a **`3.7–9.5 mm` air gap** underneath the rudder.
- **Horizontal stern planes** (`x = 118..140`, `z = 7.9..9.5`): hull radius is only `7.75 mm` at `x = 118` and `3.17 mm` at `x = 140`, placing both planes completely above the tail cone centerline (`z = 0`).

Because Group B only checked per-part Euler characteristic and edge counts, every file passed (`ALL OK`) without catching that the parts did not touch.

---

## 2. Iteration Logs

### Group B — DeepSeek 1214 Flash, Raw Python (3 Iterations, Run First)
1. **Round 1:** Fixed a mixed data structure error in the missile-hump loft stations.
2. **Round 2:** Adjacent stations shared identical `z` values with offset `y` endpoints, creating collinear degenerate triangles (found via custom bad-edge check).
3. **Round 3:** Made station heights strictly increasing → all 8 STLs passed `V − E + F = 2`, `bad = 0`, `vol > 0`. Stopped immediately with no assembly-contact check, no overhang audit, and no display base.

### Group A — DeepSeek 1214 Flash + Skill v1.1 (7 Iterations, Run Second)
1. **Round 1:** Standalone `for` loop unsupported in `Forma-Pipe` → switched to list comprehension.
2. **Round 2:** Nested list comprehension unsupported → replaced propeller with a precomputed 14-point star polygon.
3. **Round 3:** Boolean union + `--critique` caught **`FLOATING_SHELL × 4`** (rudder, horizontal planes, propeller disc, and hump detached from the hull) and produced the first `PRINT_WARN` report.
4. **Round 4:** Embedded rudder and horizontal planes into the tail cone and extended the hub through the propeller disc.
5. **Round 5:** Added a full-length plinth (`box(305, 26, 12.5, z0=0) | move(-2, 0, 0)`) with a revolved hull trough (`cutter` inset by `0.3 mm`), eliminating three `90°` hull-bottom overhangs (`~1,300 mm²`).
6. **Round 6:** Changed the missile-hump lower cross-sections to trapezoidal widths matching the curved hull arc, eliminating a `386 mm²` overhanging flat underside.
7. **Round 7:** Flattened the aft hump ramp from `61°` to `38°` to clear a `STEEP_OVERHANG` warning. Accepted the single remaining `225.1 mm²` `HORIZONTAL_OVERHANG` on the intentionally cantilevered tail planes.

> **Why 7 rounds vs. 3 is a feature, not a regression:** Group A's extra 4 rounds were invested in clearing `FLOATING_SHELL` and `PRINT_WARN` quality gates. Group B finished in 3 rounds only because it had neither assembly-contact verification nor a printability gate — delivering detached fins and an unaudited `~4,710 mm²` curved underside.

### Group C — Gemini 4 Neon + Skill v1.1 (2 Iterations, Strong-Model Reference)
- Built as a single monolithic solid (`ohio_strong.forma`, `4,752 B`) using closed-endpoint `revolve` (`r = 0` at both ends), `loft` + `add(_hatch, at=...)` for 24 missile hatch caps, `union([_blade_raw | rot(k * 360 / 7, 0, 0) for k in range(7)])` for pitched propeller blades, cruciform stern stabilizers, and two slim beveled cradles joined by a narrow bottom rail.
- Verified at `WT=ok NM=0 B=0 g=1`, `0 WARN`, `0 LINT`. Note that elevating the hull `4 mm` above the bed (axis at `z = 16 mm`) leaves `4 PRINT_WARN [HORIZONTAL_OVERHANG]` advisories along the lower keel (`z = 4.43..6.53 mm`); unlike Group A's buried block, it requires tree supports if printed upright, intentionally prioritizing an unobstructed display silhouette.

---

## 3. Fairness, Limitations & Follow-Up Changes

1. **No visual review during DeepSeek's run:** In DeepSeek's session, the local image-inspection channel was unavailable, so DeepSeek only performed automated pixel-presence checks and did not inspect `sub_b.png` or `ohio.png`. Both were visually audited afterward for this report. Group C visually inspected `ohio_strong.png` and `ohio_strong_iso.png` directly.
2. **Group B reused Round 1 helpers:** Group B did not read or invoke `forma-3d`, but reused its hand-written ear-clipping / side-strip / binary-STL helper structure from Experiment 1. That makes Group B a stronger "experienced hand-coder" baseline (3 rounds) rather than a cold-start failure.
3. **Minor skill refinement between Groups A and C:** Group A's run surfaced three generic skill-quality lessons (applied to `SKILL.md` and `bin/forma-cli.mjs` *after* Groups B and A finished, using domain-neutral wording):
   - Documented single-level `[expr for i in range(n)]` only (avoiding Group A's Rounds 1–2 syntax errors).
   - Removed the noisy `STEEP_OVERHANG` check by default, keeping high-signal `HORIZONTAL_OVERHANG`, `BED_CONTACT`, and `FRAGMENTED_PARTS`.
   - Added generic guidance to use two narrow cradles (avoiding end features) instead of burying half a curved body in a full-length solid block.
   - DeepSeek's original `skill/` and `handmade/` STLs, PNGs, and geometry were **left untouched**. Only Chinese comments and hardcoded local paths in `handmade/make_sub.py` and `handmade/render_sub.py` were replaced with English comments and script-relative paths for portability.
4. **Different design trade-off on supports:** Group A minimizes print supports by embedding the lower hull into a solid rectangular plinth; Group C preserves the full lower hull and propeller at the cost of needing slicer supports under the elevated keel. Both choices are valid depending on whether support-free printing or display appearance is prioritized.
5. **Group A minor geometry quirks caught visually:** In `ohio.forma`, the horizontal tail planes are mounted at `z = 15.9..17.5 mm` (above the hull centerline `z = 12 mm`), and the plinth (`x = -154.5..150.5 mm`, `z = 0..12.5 mm`) touches/clips the lower face of the propeller disc (`x = 150..153 mm`, `z = 7.5..16.5 mm`). Both remain topologically watertight but are visible in `skill/ohio.png`.

---

## 4. Conclusion

1. **Tooling sets the verification floor:** Under strict B-first ordering, `forma-3d-skill` raised the "green" bar from *per-part closedness* to *monolithic, contact-checked, print-audited geometry*. It automatically caught Group A's 4 detached parts (`FLOATING_SHELL × 4`) and overhanging hump underside — the exact class of failure that slipped silently through Group B's `ALL OK` script.
2. **Model capability sets the design ceiling:** With the exact same skill, **Gemini 4 Neon** converged in 2 rounds to a detailed museum-grade submarine (24 hatch caps, fairwater planes, dual masts, cruciform fins, pitched 7-blade propeller, slim twin cradles), whereas **DeepSeek 1214 Flash** needed 7 rounds and resolved the bottom overhang with a crude full-length brick.

---

## 5. Artifacts

| Group | Directory | Files |
|---|---|---|
| **B (DeepSeek, raw Python)** | [`handmade/`](handmade/) | [`make_sub.py`](handmade/make_sub.py) (`8,474 B`), [`render_sub.py`](handmade/render_sub.py) (`1,724 B`), 8 part `.stl` files (`46,072 B` total: `hull`, `hump`, `sail`, `rudder`, `planeL`, `planeR`, `prop`, `hub`), [`sub_b.png`](handmade/sub_b.png) |
| **A (DeepSeek + Skill v1.1)** | [`skill/`](skill/) | [`ohio.forma`](skill/ohio.forma) (`3,314 B`), [`ohio.stl`](skill/ohio.stl) (`57,484 B`), [`ohio.png`](skill/ohio.png) |
| **C (Gemini 4 Neon + Skill v1.1)** | [`strong_model/`](strong_model/) | [`ohio_strong.forma`](strong_model/ohio_strong.forma) (`4,752 B`), [`ohio_strong.stl`](strong_model/ohio_strong.stl) (`294,884 B`), [`ohio_strong.png`](strong_model/ohio_strong.png), [`ohio_strong_iso.png`](strong_model/ohio_strong_iso.png) |
