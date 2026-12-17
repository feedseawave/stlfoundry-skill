---
name: stlfoundry
description: Create, verify, and repair watertight 3D-printable STL models (plus 4-view studio PNG previews, SVG blueprints, and optional 3MF/GLB/STEP/OBJ) from natural language, 2D line-art sketches (PNG/JPG/BMP/SVG), or raw 3D scans (STL/OBJ) using pure-CPU WebAssembly and zero-dependency Node.js tools (zero GPU). Use when asked to build, modify, render, inspect, convert a 2D sketch, or repair a 3D scan (fill holes, remove burrs/spikes, clean floating debris, smooth surface) into a printable STL.
---

# Headless 3D Modeling, Sketch-to-STL & Scan Repair Skill

Build strict, watertight **STL** 3D models from natural language or 2D line-art sketches, and repair raw 3D scan meshes (hole filling, burr/spike removal, floating debris cleanup, Taubin smoothing) — all purely on CPU with only `Node.js >= 18` (no GPU, no Blender, no Python). Powered by `sculta-3d@0.4.7` (pure-Rust WASM, formerly `forma-3d`) plus zero-dependency Node.js geometry tools.

## 1. CLI Commands (Cross-Platform)

All paths below are relative to this skill's root directory (`<SKILL_DIR>`). When invoking from another working directory, replace `bin/...` with the absolute path to this skill's `bin/...` (always quote the path).

```bash
# Print compact modeling language reference (~485 tokens)
node "bin/sculta-cli.mjs" spec

# Load advanced topic spec on demand (deform | curves | uv | remesh | scene)
node "bin/sculta-cli.mjs" spec --topic deform

# Standard build: strict watertight check + critique lint + 3D print overhang audit + STL + 4-view PNG
node "bin/sculta-cli.mjs" eval --strict --critique --scene --unit mm --out model.stl --render model.png model.sculta

# Query compiled geometric features (planes, bore centers/diameters, symmetry, wall thickness)
node "bin/sculta-cli.mjs" features model.sculta

# Standalone craftsmanship lint & assembly contact graph (add --json for JSON output)
node "bin/sculta-cli.mjs" lint model.sculta
```

> Key rules:
> - **STL first**: Default primary export is `--out <name>.stl` (also supports `.3mf`, `.glb`, analytic `.step`, `.obj`, optional `--draw <name>.svg` blueprint, and `--view quad|front|back|right|left|top|iso` / `--size 512`).
> - **Always pass `--scene`**: Works for both single-part and multi-part scripts; omitting `--scene` silently drops every part except the last assigned one.
> - **There is no `inspect` subcommand on `sculta-cli.mjs`**: Check dimensions/invariants in `eval` stdout, geometric bores/walls via `features`, craftsmanship & overhangs via `--critique` or `lint`. (For existing `.stl`/`.obj` scan inspection, use `bin/mesh-repair.mjs inspect`.)
> - If `sculta-cli.mjs` reports missing `sculta-3d`, run `npm install` once inside `<SKILL_DIR>`.

## 2. Core Verification Loop

### Step 1: Write `<name>.sculta`
- Always start line 1 with `units("mm")` (STL files have no unit field; slicers interpret raw coordinates as millimeters).
- Coordinates are **Z-up**. Primitives are centered at `(0, 0, 0)` by default — pass `z0=0` or `| align_z0(0)` to sit flat on the print bed.
- **Prefix all temporary cutters and helper solids with `_`** (e.g. `_hole = cyl(...)`) so `--scene` never exports helpers into the STL.
- For a monolithic printable STL, merge parts via `add()` or `union([... for ...])` with a slight `0.02–0.5 mm` overlap (avoid zero-thickness kissing coplanar faces).
- **Compute bounds explicitly on tapered or curved bases**: When mounting features onto tapered, conical, or custom-profile parent solids, derive coordinates from boundary parameters so sub-parts never extend unintentionally past the parent surface into mid-air.

### Step 2: Evaluate, Export STL & Render Preview
```bash
node "bin/sculta-cli.mjs" eval --strict --critique --scene --unit mm --out model.stl --render model.png model.sculta
```

### Step 3: Deterministic Geometry & Printability Checks (Mandatory, No Vision Required)
Verify every item from stdout/stderr and exit code:
1. **Exit code is `0`** (`1` = syntax/runtime error, `2` = bad CLI flag/subcommand, `3` = `--strict` manifold/invariant failure; read any `HINT:` line immediately).
2. **Watertight topology**: Every exported part reports `WT=ok`, `NM=0`, `B=0`, and `vol > 0`.
3. **No blocking lint findings**: stdout has no blocking `LINT:` lines (`PART_INTERSECTION`, `THIN_WALL`, `FLOATING_SHELL` must be fixed). *(Exception: if the user explicitly requested a thin flat part whose length-to-thickness ratio exceeds 20:1, e.g., a 150×5 mm phone, `EXTREME_ASPECT` is inherent to the spec — do not thicken against user requirements; just note it.)*
4. **3D-Print Overhang & Bed-Contact Audit (`PRINT_WARN`)**:
   - **`PRINT_WARN [HORIZONTAL_OVERHANG]`**: Lists exact `(z, x=[..], y=[..], area)` of any flat 90° downward surface hanging in mid-air. **Always verify whether a mounted feature accidentally protrudes past its parent surface** and adjust its coordinates immediately; only keep intentional cantilevers/overhangs with a note that print supports are required.
   - **`PRINT_WARN [BED_CONTACT]`**: Warns if the bottom at `z_min` has near-zero flat area touching the build plate — flatten the base or add a stand. When adding a print/display stand under a cylindrical or curved body, prefer two slim cradle supports clear of ends and protrusions rather than burying half the object inside a full-length solid block.
   - **`PRINT_WARN [OVERLAPPING_PARTS]`**: Warns when `--scene` exports multiple unprefixed parts whose bounding boxes overlap (e.g. keeping both `base`, `body`, and `mount = base | add(body)`). Writing them into one STL produces non-manifold duplicate shells — prefix temporary helpers with `_` (e.g. `_base`, `_body`).
   - **`PRINT_WARN [FRAGMENTED_PARTS]`**: Warns when `--scene` exports >4 separate unmerged parts — merge connected printable parts with `add()`.
5. **Dimensions & feature sanity**:
   - Check `size=[x,y,z]`, `bbox`, and Euler genus `g` (`g=0` no through-holes, `g=1` one through-hole, `g=5` five through-holes).
   - Append `section(part, z)` at key heights (e.g., just below and just above a joint or flange) and `clearance(a, b)` for multi-part assemblies, or run `node "bin/sculta-cli.mjs" features model.sculta` to verify exact bore diameters and wall thickness.

If any check fails, fix `.sculta` and return to Step 2.

### Step 4: Visual Review of `model.png` (Mandatory When Vision Is Available)
- Open `model.png` — quadrants are `F` (Front), `R` (Right), `T` (Top), and `ISO` (Isometric).
- Audit proportions, hole count/alignment, wall thickness, bevel direction, symmetry, and orientation.
- List concrete discrepancies, fix 1–2 items per iteration, re-run, and inspect the new PNG (max 4–5 iterations).
- **If running in a text-only environment without image-reading tools**: Never pretend to have viewed the PNG. Rely strictly on Step 3 (`WT=ok`, `PRINT_WARN`, `features`, `section()`, `clearance()`, `lint`) and explicitly state in the summary that visual inspection was not performed.

### Step 5: Deliver
Deliver the final `.stl`, preview `.png`, and `.sculta` source, with a concise summary of outer dimensions (`mm`), volume, verification status (`WT=ok NM=0 B=0`, lint/overhang status, iterations), and any remaining caveats.

## 3. Language Quick Reference

Strictly separate **Primitives** from **Pipe Ops** — primitives start an expression or go inside boolean arguments, **never** after `|`:

### Expressions & Scoping
- **Comments**: Use `#` for comments (`//` is integer floor division, not a comment).
- Math: `+ - * / // sqrt sin cos tan asin acos atan atan2 abs pi`
- Macros: `def ring(n, r, z=0) = [(r*cos(2*pi*i/n), r*sin(2*pi*i/n), z) for i in range(n)]`
- Comprehensions & Mesh Lists: single-level `[expr for i in range(n)]` only (no standalone `for` statements and no nested comprehensions); batch-union a mesh list via `union([sphere(8, at=(k*12, 0, 8)) for k in range(3)])`
- Scope: `_tmp = ...` stays local and excluded from exports; `del("name")` deletes a named part.
- Common primitive kwargs: `at=(x,y,z)` or `at=[(x,y,z), ...]`, `z0=Z`, `rot=(rx,ry,rz)` (degrees).

### Primitives
| Primitive | Signature & Notes |
|---|---|
| Box | `box(sx, sy, sz, at=, z0=)` |
| Cylinder / Hex | `cyl(r, h, segs=32, axis=z, at=, z0=)` (`axis=x\|y\|z` unquoted; `segs=6` = hex) |
| Cone / Frustum | `cone(r0, r1, h)` (`r1=0` for pointed cone) |
| Sphere / Torus / Pipe | `sphere(r)` \| `torus(R, r)` \| `pipe(ro, ri, h)` |
| 2D Extrusion | `extrude2d([(x,y), ...], z0, z1, holes=[[(x,y), ...]])` |
| Lathe / Revolve | `revolve([(r,z), ...], segs=32)` (around Z, auto-closes at `r=0`) |
| Multi-Section Loft | `loft([(z, [(x,y), ...]), ...], segs=24)` |
| Involute Spur Gear | `gear(teeth, module=1.0, h=1.0, pressure_angle=20, bore=0)` |
| Helical Thread | `thread(r0, r1, pitch, turns)` (`r0` minor radius, `r1` major radius) |
| Arc / Polyline Tube | `arc_tube(center=(x,y,z), rx=, rz=, start=-90, end=90, r=)` \| `tube([(x,y,z), ...], r=)` |
| 3D Vector Text | `text3d("TEXT", height=10, depth=2)` |
| Local Mesh Import | `load("part.stl\|part.obj\|part.glb")` (auto-preloaded by `bin/sculta-cli.mjs` from local disk!) |

### Pipe Ops (Used After `|`)
- **Booleans**: `add(b, at=)` \| `cut(b, at=)` \| `intersect(b)` (prefer single batched `cut(cyl(...), at=[...])` for multiple holes)
- **Features**:
  - `bevel(edges, w, segs=1)` — **selector is required** (`vertical`, `top_rim`, `bottom_rim`, `outer_rim`, `sharp`, `all`)
  - `shell(t, open_top=true)` — hollow solid with wall thickness `t`
  - `extrude(faces, d)` \| `inset(faces, amt, depth=0)` — face selectors (`top`, `bottom`, `front`, `back`, `left`, `right`, `sides`, `all`)
  - `subsurf(levels=1, crease=false)` \| `decimate(ratio=0.5)`
- **Patterns & Symmetry**: `mirror(x|y|z)` \| `array(n, step=(dx,dy,dz))` (`pattern_linear`) \| `radial(n, r=, axis=z)` (`pattern_radial`)
- **Transforms & Placement**: `move(x,y,z)` \| `rot(rx,ry,rz)` \| `scale(sx,sy,sz)` \| `on(base)` \| `align(x|y|z, min|center|max, val)` \| `align_z0(z)`
- **Materials**: `mat("name", color=(r,g,b), metallic=0.0, roughness=0.5)` \| `color(r,g,b)`
- **Queries (standalone statements)**: `section(part, z)` \| `clearance(a, b)`

## 4. Industrial Design & Preview Quality Guidelines

Avoid producing crude, flat, unreadable geometry blocks:
1. **Use `bevel` for smooth corners and frame chamfers**:
   - Build rounded rectangles via `box(W, L, T, z0=0) | bevel(vertical, R, segs=8)` (`segs` max is `8`) instead of hand-coding coarse polygons with `extrude2d`.
   - Add subtle `0.3–0.8 mm` chamfers on `top_rim` / `bottom_rim` to soften razor-sharp 90° edges (use `segs=1` on `pipe` rims).
2. **Assign high-contrast `mat()` per sub-part BEFORE `add()`**:
   - Per-part materials survive boolean `add()`. Assigning distinct materials (e.g., light titanium `(0.76,0.78,0.82)`, dark glass `(0.14,0.16,0.20)`, bright trim `(0.88,0.86,0.82)`) before merging produces **both** a single watertight STL **and** a crisp, readable PNG preview.
   - **Never paint the entire merged model one near-black color** (all RGB `< 0.25`).
3. **Model real stepped & recessed details instead of bare cylinders**:
   - Represent camera lenses, knobs, buttons, and bezels with layered geometry: chamfered outer ring (`pipe`) + slightly recessed dark well (`cyl`) + inner accent.
4. **Include sensible domain details**:
   - For consumer electronics, enclosures, or brackets, add realistic secondary details (chamfered side buttons, stadium USB-C recess, speaker holes, mounting bosses) without violating core user dimensions or printability.

## 5. 2D Line-Art & Sketch-to-STL Workflow

When given a 2D sketch or line-art image, **triage first**:
- **A. 2D flat outline / silhouette / symmetric lathe profile** (`.png`, `.jpg`, `.bmp`, `.svg`) → **Use bundled `bin/sketch2sculta.mjs`** to extract exact closed contours and holes automatically. Never eyeball dozens of vertices by hand.
- **B. Dimensioned orthographic product drawings** → Build parametrically with standard primitives; ask for missing critical dimensions rather than guessing.
- **C. Freehand perspective / organic concept sketches** (characters, figurines, sculpted surfaces) → **State clearly that this exceeds a polyhedral CAD engine's scope** and recommend a dedicated Image-to-3D model (e.g., Hunyuan3D, TRELLIS, Tripo).

```bash
# Flat 2D line-art or silhouette -> .sculta (heals 1-2px gaps, extracts inner holes)
node "bin/sketch2sculta.mjs" sketch.png --width 80 --thickness 6 --bevel 0.4 --out sketch.sculta

# Symmetric lathe/revolve profile (vase, bottle, cup) -> revolve .sculta
# Add --open-top for hollow vessels with a closed/arched top line so '| shell(t, open_top=true)' opens the full rim
node "bin/sketch2sculta.mjs" vase.png --revolve --open-top --height 120 --out vase.sculta

# Compile, verify watertightness + overhangs, export STL + 4-view PNG
node "bin/sculta-cli.mjs" eval --strict --critique --scene --unit mm --out sketch.stl --render sketch.png sketch.sculta
```

Key flags: `--close 4..6` (heal wider hand-drawn gaps), `--open-top` (with `--revolve`, trims flat/gently arched closed top caps at the rim shoulder and rescales back to exact `--height`), `--invert` (white on black), `--mode lineart|silhouette`, `--height 100`, `--simplify 0.15..0.5` (lower if `bevel()` clamps; outer `--width`/`--height` is automatically re-normalized after simplification), `--min-area 1.0` (drop paper speckles).

## 6. 3D Scan Inspection & Mesh Repair (`bin/mesh-repair.mjs`)

Use **`bin/mesh-repair.mjs`** (100% offline, zero network, pure Node.js) whenever asked to clean or repair an existing 3D scan or broken `.stl` / `.obj` mesh (fill holes, remove spikes/burrs, strip floating noise debris, smooth scan roughness, fix non-manifold edges or inverted normals). **Never try to hand-write hole-filling or denoising algorithms from scratch in Python.**

### Standard 2-Step Scan Repair Workflow
```bash
# 1. Inspect scan defects (components, holes + approximate diameters, non-manifold edges, spikes, watertightness)
node "bin/mesh-repair.mjs" inspect scan.stl --render before.png

# 2. Repair into a watertight printable STL and render after-preview
node "bin/mesh-repair.mjs" repair scan.stl --out repaired.stl \
  --keep-largest --despike 1.6 --smooth 4 --fill-holes --align-z0 --render after.png
```

### Tuning Options
- **Floating noise debris**: `--keep-largest` (single main scan) or `--min-component-pct 1.0` (keeps multiple intentional sub-parts above 1% of largest shell; `0` disables).
- **Sharp scanner burrs / spikes**: `--despike 1.6` (default; uses order-independent 1-ring radius and isolated-edge checks, plus a post-hole-fill pass for boundary spikes; raise to `2.0–2.5` for very sharp intentional peaks, or `0` to disable).
- **Surface bump roughness**: `--smooth 3..8` runs volume-preserving Taubin smoothing ($\lambda=0.50, \mu=-0.53$) without shrinking dimensions (`0` default).
- **Build-plate Z alignment**: `--align-z0` translates the repaired mesh so `z_min = 0` (recommended when using `--smooth`, which can shift a sharp bottom slightly below zero; if omitted, check `z=[..]` or pipe `| align_z0(0)` in `.sculta`).
- **Open holes**: `--fill-holes` (default on) fills holes up to `--max-hole-edges 500` with 3D minimum-area triangulation + curved Laplacian fairing (`--fair-holes 4`). Raise `--weld 0.05` if thin scan cracks remain open.
- **Post-repair CAD edits**: Once repaired (`WT=ok`), you can import `repaired.stl` into a `.sculta` script with `load("repaired.stl")` to slice a flat bottom (`| bisect(...)`), add a mounting base (`| add(...)`), or drill screw holes (`| cut(...)`). If `--strict` flags tiny self-intersections inside a noisy scan mesh during boolean edits, pipe `load("repaired.stl") | remesh(voxel_size=1.2)` before `add()`/`cut()`!

### Scan Repair Boundaries
- Well-suited for typical 3D scan cleanup (up to ~300k–500k triangles): vertex welding, debris removal, burr despiking, Taubin surface denoising, small/medium hole patching, and winding unification.
- If `repair` still reports `WT=OPEN` because the scan is missing an entire hemisphere, is a raw unmeshed point cloud, or has massive self-intersecting crumpled sheets, state this clearly and recommend heavy-duty volumetric reconstruction (MeshLab / `pymeshlab` Screened Poisson or Blender Voxel Remesh).

## 7. Verified Recipes

### Recipe A: 6-Bolt Circular Mounting Flange (Macro + Batch Cut + Section Query)
```sculta
units("mm")
def ring(n, r, z=0) = [(r * cos(2 * pi * i / n), r * sin(2 * pi * i / n), z) for i in range(n)]

flange = cyl(32, 8, segs=48, z0=0)
  | cut(cyl(10, 20), at=(0, 0, 4))
  | cut(cyl(3, 20), at=ring(6, 22, 4))
  | mat("steel", color=(0.55, 0.68, 0.82), metallic=0.8, roughness=0.3)

section(flange, 4)
```

### Recipe B: Beveled Hollow Enclosure (Bevel Before Shell)
```sculta
units("mm")
enclosure = box(60, 40, 24, z0=0)
  | bevel(vertical, 4, segs=3)
  | shell(2.5, open_top=true)
  | cut(cyl(4, 20, axis=x), at=(30, 0, 12))
  | mat("teal", color=(0.20, 0.58, 0.62), metallic=0.2, roughness=0.45)
```

### Recipe C: Threaded Hex Bolt (Local `_` Helpers + Overlapping Join)
```sculta
units("mm")
_head = cyl(10, 6, segs=6, z0=0)
_shank = thread(4.2, 5.0, 1.5, 10) | align_z0(5.6)
bolt = _head
  | add(_shank)
  | mat("titanium", color=(0.74, 0.78, 0.84), metallic=0.9, roughness=0.25)
```

## 8. Troubleshooting

| Symptom / Error | Cause & Fix |
|---|---|
| `'//' is floor division, not a comment` | Start comments with `#`, not `//` |
| `\| bevel(): expected string` | Missing edge selector — use `bevel(vertical, w)` or `bevel(all, w)` |
| `unknown pipeline op 'pipe'/'thread'/...` | Primitive placed after `\|` — assign `_p = thread(...)` first, then `\| add(_p)` or `\| cut(_p)` |
| Exit code `3` / `invariant violation` | Coplanar/degenerate boolean or empty solid — make through-cutters `>=2 mm` taller than target wall, overlap `add()` joins by `0.2–0.5 mm` |
| `PRINT_WARN [OVERLAPPING_PARTS]` | `--scene` is exporting unprefixed helper/source parts alongside a merged solid — prefix temporary helpers with `_` (e.g. `_base`, `_body`) |
| `PRINT_WARN [HORIZONTAL_OVERHANG]` | Flat 90° underside floating above the bed — check if a feature protrudes past a tapered base (pull inward) or add a chamfer/support |
| Missing parts or stray cutters in STL | Always pass `--scene`, and prefix every temporary helper/cutter with `_` |
| `LINT: [WARN\|PART_INTERSECTION]` | Separate named parts overlap — merge monolithic prints with `add()`, or separate assemblies with `on()`/`move()` and verify via `clearance(a, b)` |
| Raw scan `.stl` fails `load()` in strict mode | Repair the scan first via `node "bin/mesh-repair.mjs" repair scan.stl --out repaired.stl`, then `load("repaired.stl")` |

## 9. Capability Boundaries

- **Polyhedral CSG + Mesh Repair (not NURBS / not Blender `bpy`)**: Ideal for 3D-printable parts, brackets, enclosures, gears, fixtures, 2D line-art extrusions, and standard 3D scan cleanup; not suited for Class-A automotive surfaces, character sculpting, rigging/animation, or Cycles rendering.
- **Optional `.blend` export**: Exporting `--out model.blend` bridges through a local Blender installation (`blender` on `PATH` or `BLENDER_BIN`).
- **Engineering tolerances**: Exported STLs are watertight and slicer-ready, but real-world print clearances (typically `0.2–0.4 mm`) and structural strength must still be designed explicitly.
