# stlfoundry-skill

English | [简体中文](README.zh-CN.md)

A lightweight, cross-platform **Agent Skill** for generating, verifying, and repairing watertight, 3D-printable **STL** models from natural language, **2D line-art sketches**, or **raw 3D scans** — running purely on CPU with zero GPU and no Blender or Python installation required.

Powered by the pure-Rust [`sculta-3d`](https://github.com/wrong-nebula/sculta) WebAssembly engine (`v0.4.7`, formerly `forma-3d`) plus zero-dependency Node.js geometry tools, hardened for AI coding agents (including fast/lightweight models) on **Windows, macOS, and Linux**.

---

## Highlights

- **STL-First Deterministic Agent Loop (`SKILL.md`)**: Strict two-tier verification workflow (`WT=ok NM=0 B=0`, Euler genus `g`, `section()`, `clearance()`, `features`, `--critique` lint, 3D-print overhang audit, plus 4-view PNG visual review with honest text-only fallback) and industrial modeling guidelines.
- **Hardened Cross-Platform Modeling CLI (`bin/sculta-cli.mjs`)**:
  - Powered by `sculta-3d@0.4.7` (WASM SIMD128, analytic `.step` B-Rep lifting, `union([... for ...])` mesh comprehensions, fixed ISO camera handedness, and `features` inspection).
  - **Deterministic 3D-Printability Audit (`PRINT_WARN`)**: Automatically inspects exported STL triangles and scene bounds for 90° flat horizontal overhangs (`HORIZONTAL_OVERHANG` with exact `x/y/z` bounds — catching misplaced overhanging features without needing vision!), poor build-plate adhesion (`BED_CONTACT`), overlapping unprefixed multi-part exports (`OVERLAPPING_PARTS`), and fragmented multi-part scenes.
  - Auto-preloads local files referenced by `load("...")` into WASM via `insertAsset()`, emits actionable `HINT:` fixes on errors, strips Windows UTF-8 BOM, auto-creates parent output directories, and avoids Node.js v24 Windows exit crashes.
- **Zero-Dependency 3D Scan Inspection & Repair CLI (`bin/mesh-repair.mjs`)**:
  - 100% offline pure Node.js — no Python, no Open3D, no network required.
  - Supports binary/ASCII `.stl` and `.obj`: spatial-hash vertex welding, degenerate/duplicate face cleanup, connected-component floating debris removal, non-manifold edge cleanup, outward winding unification, isolated scanner spike/burr removal (`--despike`), volume-preserving Taubin smoothing (`--smooth`), 3D minimum-area DP hole filling + curved Laplacian fairing (`--fill-holes`), and optional 4-view studio PNG preview (`--render`).
- **Zero-Dependency 2D Line-Art to STL Converter (`bin/sketch2sculta.mjs`)**:
  - Converts `.png`, `.jpg`, `.bmp`, and `.svg` 2D line-art or silhouettes into `Sculta-Pipe` `.sculta` scripts (`extrude2d(..., holes=[...])` or lathe `--revolve`), healing 1–2 px hand-drawn gaps and extracting nested inner holes along the stroke centerline.

---

## Requirements

- **Node.js >= 18** (Windows, macOS, or Linux)
- No GPU, no Python, no Blender required (Blender is only needed if you explicitly export `.blend`)

---

## Installation

Clone into your Agent Skills directory (e.g. `.agents/skills/stlfoundry`, `~/.claude/skills/stlfoundry`, or your workspace skills folder) and install the single runtime dependency (`sculta-3d`):

```bash
git clone https://github.com/feedseawave/stlfoundry-skill.git stlfoundry
cd stlfoundry
npm install
```

---

## Quick Usage

### 1. Build a Parametric STL + 4-View Studio PNG (with Print Overhang Audit)

```bash
node bin/sculta-cli.mjs spec
node bin/sculta-cli.mjs eval --strict --critique --scene --unit mm \
  --out output/part.stl \
  --render output/part.png \
  --draw output/part.svg \
  part.sculta
```

### 2. Repair a Raw 3D Scan (Fill Holes, Remove Burrs & Floating Debris)

```bash
# Inspect defects (holes, debris islands, non-manifold edges, spikes)
node bin/mesh-repair.mjs inspect scan.stl --render before.png

# Repair into a watertight printable STL
node bin/mesh-repair.mjs repair scan.stl --out repaired.stl \
  --keep-largest --despike 1.6 --smooth 4 --fill-holes --align-z0 --render after.png
```

### 3. Convert a 2D Line-Art Sketch (PNG / JPG / BMP / SVG) to STL

```bash
# Flat 2D contour + holes -> .sculta
node bin/sketch2sculta.mjs sketch.png --width 80 --thickness 6 --bevel 0.4 --out sketch.sculta

# Symmetric lathe/revolve profile (vase, cup, bottle) -> .sculta (add --open-top for hollow vessels)
node bin/sketch2sculta.mjs vase.png --revolve --open-top --height 120 --out vase.sculta

# Compile to watertight STL + preview PNG
node bin/sculta-cli.mjs eval --strict --critique --scene --unit mm \
  --out sketch.stl --render sketch.png sketch.sculta
```

---

## Benchmarks & Ablation Studies

We ran **4 controlled experiments** primarily on **DeepSeek 1214 Flash** (comparing this skill against raw Python with standard scientific libraries only — no `trimesh`, `open3d`, or `pymeshlab`), plus a strong-model reference (**Gemini 4 Neon**) in Experiment 2. Experiments 2–4 use **strict blind B-first ordering** (baseline completes before the skill is read or invoked), and every benchmark folder preserves full renders, scripts, STLs, and honest defect audits.

*(Historical benchmark folders preserve the original `forma-3d-skill` / `forma-cli.mjs` / `sketch2forma.mjs` / `.forma` filenames and outputs from when the runs were executed.)*

| # | Benchmark | Order / Models | With Skill | Raw Python Baseline | Key Finding |
|---|---|---|---|---|---|
| **1** | [USS Enterprise CVN-65](benchmarks/ablation-carrier/REPORT.md) | A-first · DeepSeek 1214 Flash (v1.0) | **2 iters** · 1 monolithic STL (`1,532` F) · `4.2 KB` | 4 iters · 14 separate STLs (`364` F) · `9.5 KB` | Automated `--critique` fixed 27 issues; post-hoc visual audit inspired `PRINT_WARN [HORIZONTAL_OVERHANG]`. |
| **2** | [Ohio-Class SSBN (300 mm)](benchmarks/ablation-submarine/REPORT.md) | **B-first** · DeepSeek + Gemini 4 Neon ref. (v1.1) | DeepSeek: **7 iters**, 1 STL (`1,148` tris) · Gemini 4 Neon: **2 iters**, 1 STL (`5,896` tris) | 3 iters · 8 separate STLs (`908` tris) · `10.0 KB` | Group B printed `ALL OK` with **floating tail fins** (`3.7–9.5 mm` gap). Skill caught `FLOATING_SHELL × 4` & overhangs; strong model adds 24 hatches, fairwater planes & slim twin cradles. |
| **3** | [2D Line-Art to STL](benchmarks/sketch-to-stl/REPORT.md) | **B-first** · DeepSeek 1214 Flash (v1.1) | **3 iters** (`~2 min`) · `2.0 KB` · `17.7` / `192 KB` STLs | 6 iters (`~8 min`) · `41.0 KB` · `81.1 KB` / `1.20 MB` STLs | ~4× faster and reusable; honest trade-offs: `−0.68%` bracket width (`79.46 mm`), `13-gon` holes, and narrow vase mouth (`PRINT_WARN` caught `771.3 mm²` inner roof). |
| **4** | [Scan Repair & CAD Edit](benchmarks/stl-repair-and-edit/REPORT.md) | **B-first** · DeepSeek 1214 Flash (v1.1) | **1 + 4 iters** (`~1.5 min`; repair `442.5 ms`) · `554 B` `.sculta` | 6 + 2 iters (`~7.8 min`) · `28.9 KB` Python | ~5× faster with one-shot offline repair and general 3D CSG vs. a single-plane `z = 4` Delaunay hack; default `--despike 2.5` left 3–4 mild bumps. |

---

## Repository Structure

```text
stlfoundry-skill/
├── SKILL.md                      # English Agent Skill prompt & workflows
├── README.md                     # English documentation
├── README.zh-CN.md               # Chinese documentation
├── LICENSE                       # GPL-3.0-or-later
├── package.json                  # Depends on `sculta-3d`
├── bin/
│   ├── sculta-cli.mjs             # Hardened CLI wrapper over `sculta-3d` + overhang print audit
│   ├── mesh-repair.mjs           # Zero-dependency offline 3D scan repair CLI (STL/OBJ)
│   └── sketch2sculta.mjs          # Zero-dependency 2D line-art/sketch -> Sculta-Pipe converter
└── benchmarks/
    ├── ablation-carrier/         # Exp 1: USS Enterprise CVN-65 (text-to-STL, v1.0)
    ├── ablation-submarine/       # Exp 2: Ohio-class SSBN (B-first + Gemini 4 Neon ref., v1.1)
    ├── sketch-to-stl/            # Exp 3: 2D line-art bracket & vase -> STL (B-first)
    └── stl-repair-and-edit/      # Exp 4: Damaged 3D scan repair + baseplate CSG (B-first)
```

---

## Upstream Attribution & License

- Licensed under **GPL-3.0-or-later** (see [LICENSE](LICENSE)).
- Underlying pure-Rust WebAssembly modeling kernel is provided by the upstream [`sculta-3d`](https://www.npmjs.com/package/sculta-3d) package from [`wrong-nebula/sculta`](https://github.com/wrong-nebula/sculta) (formerly `forma-3d`, GPL-3.0-or-later), installed via `npm install`.
- Created and maintained by [@feedseawave](https://github.com/feedseawave).
