#!/usr/bin/env node
/**
 * sculta-cli.mjs — Hardened cross-platform CLI wrapper over `sculta-3d` (pure-Rust WASM).
 *
 * Features:
 * - Powered by `sculta-3d@0.4.7` (formerly `forma-3d`) with WASM SIMD128
 * - Auto-preloads local files referenced by `load("...")` into WASM via `insertAsset()`
 * - Deterministic 3D-printing geometry audit (`--critique` / `--print-check`):
 *     - `PRINT_WARN [HORIZONTAL_OVERHANG]`: detects unsupported flat 80-90° downward surfaces with exact coordinates
 *     - `PRINT_WARN [BED_CONTACT]`: detects tiny/floating build-plate contact area
 *     - `PRINT_WARN [OVERLAPPING_PARTS]`: warns when `--scene` exports multiple unprefixed parts with overlapping bounding boxes
 *     - `PRINT_WARN [FRAGMENTED_PARTS]`: warns when unmerged multi-part scenes exceed 4 parts
 * - Actionable `HINT:` messages on common syntax & strict-manifold failures
 * - Strips UTF-8 BOM, auto-creates parent output dirs, and uses clean async exit codes on Windows
 *
 * License: GPL-3.0-or-later (wraps upstream `wrong-nebula/sculta` / `sculta-3d`).
 */

import { execFile } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import { mkdir, readFile, unlink, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { dirname, extname, isAbsolute, join, resolve } from "node:path";
import { promisify } from "node:util";
import { loadSculta } from "sculta-3d";

const execFileAsync = promisify(execFile);
const PKG = JSON.parse(readFileSync(new URL("../package.json", import.meta.url), "utf-8"));
let blendSeq = 0;

class UsageError extends Error {}

function usageErr(msg) {
  throw new UsageError(msg);
}

function requireVal(args, i, flag, hint) {
  if (i + 1 >= args.length) {
    usageErr(`${flag} requires ${hint}`);
  }
  return args[i + 1];
}

async function readStdin() {
  const chunks = [];
  for await (const chunk of process.stdin) {
    chunks.push(typeof chunk === "string" ? Buffer.from(chunk) : chunk);
  }
  return Buffer.concat(chunks).toString("utf-8");
}

async function writeOutputFile(filePath, data) {
  const dir = dirname(filePath);
  if (dir && dir !== ".") {
    await mkdir(dir, { recursive: true });
  }
  await writeFile(filePath, data);
}

async function preloadScriptAssets(session, src, baseDir) {
  const seen = new Set();
  for (const m of src.matchAll(/\bload\s*\(\s*["']([^"']+)["']/g)) {
    const rawPath = m[1];
    if (seen.has(rawPath)) continue;
    seen.add(rawPath);
    const candidates = isAbsolute(rawPath)
      ? [rawPath]
      : [resolve(baseDir, rawPath), resolve(process.cwd(), rawPath)];
    for (const c of candidates) {
      if (existsSync(c)) {
        const bytes = await readFile(c);
        session.insertAsset(rawPath, new Uint8Array(bytes.buffer, bytes.byteOffset, bytes.byteLength));
        break;
      }
    }
  }
}

/**
 * Deterministic 3D-printing geometry audit on binary STL bytes.
 * Catches unsupported horizontal/steep overhangs and poor bed contact without vision.
 */
function analyzePrintabilityFromStl(stlBytes) {
  const warnings = [];
  if (!stlBytes || stlBytes.length < 84) return warnings;

  const dv = new DataView(stlBytes.buffer, stlBytes.byteOffset, stlBytes.byteLength);
  const triCount = dv.getUint32(80, true);
  if (triCount === 0 || stlBytes.length < 84 + triCount * 50) return warnings;

  let minX = Infinity, maxX = -Infinity;
  let minY = Infinity, maxY = -Infinity;
  let minZ = Infinity, maxZ = -Infinity;

  const tris = new Array(triCount);
  for (let i = 0; i < triCount; i++) {
    const off = 84 + i * 50;
    const ax = dv.getFloat32(off + 12, true), ay = dv.getFloat32(off + 16, true), az = dv.getFloat32(off + 20, true);
    const bx = dv.getFloat32(off + 24, true), by = dv.getFloat32(off + 28, true), bz = dv.getFloat32(off + 32, true);
    const cx = dv.getFloat32(off + 36, true), cy = dv.getFloat32(off + 40, true), cz = dv.getFloat32(off + 44, true);

    const tMinX = Math.min(ax, bx, cx), tMaxX = Math.max(ax, bx, cx);
    const tMinY = Math.min(ay, by, cy), tMaxY = Math.max(ay, by, cy);
    const tMinZ = Math.min(az, bz, cz), tMaxZ = Math.max(az, bz, cz);
    if (tMinX < minX) minX = tMinX;
    if (tMaxX > maxX) maxX = tMaxX;
    if (tMinY < minY) minY = tMinY;
    if (tMaxY > maxY) maxY = tMaxY;
    if (tMinZ < minZ) minZ = tMinZ;
    if (tMaxZ > maxZ) maxZ = tMaxZ;

    // Recompute exact geometric normal & area from vertices
    const ux = bx - ax, uy = by - ay, uz = bz - az;
    const vx = cx - ax, vy = cy - ay, vz = cz - az;
    const nx = uy * vz - uz * vy;
    const ny = uz * vx - ux * vz;
    const nz = ux * vy - uy * vx;
    const len = Math.hypot(nx, ny, nz);
    const area = 0.5 * len;
    const unz = len > 1e-12 ? nz / len : 0;

    tris[i] = {
      tMinX, tMaxX, tMinY, tMaxY, tMinZ, tMaxZ,
      zAvg: (az + bz + cz) / 3,
      area,
      unz,
    };
  }

  const sizeX = maxX - minX;
  const sizeY = maxY - minY;
  const sizeZ = maxZ - minZ;
  const footprint = Math.max(1e-6, sizeX * sizeY);

  // 1. Check build-plate contact area at z_min
  let bedArea = 0;
  const overhangTris = [];
  const bedTol = Math.max(0.08, sizeZ * 0.002);
  const overhangMinZ = minZ + Math.max(0.5, sizeZ * 0.02);

  for (let i = 0; i < triCount; i++) {
    const t = tris[i];
    if (t.area < 1e-6) continue;
    if (t.unz < -0.95 && t.tMaxZ <= minZ + bedTol) {
      bedArea += t.area;
      continue;
    }
    // Downward-facing overhang > 48.6° from vertical (unz < -0.75) well above build plate.
    // Ignores 45° bottom chamfers (unz ≈ -0.707) and bed contact faces.
    if (t.unz < -0.75 && t.zAvg > overhangMinZ) {
      overhangTris.push(t);
    }
  }

  if (bedArea < Math.min(4.0, footprint * 0.01)) {
    warnings.push(
      `PRINT_WARN [BED_CONTACT]: very small flat build-plate contact at z=${minZ.toFixed(2)} (bed_area=${bedArea.toFixed(1)}, footprint=${footprint.toFixed(1)}; check z0=0 or print orientation)`
    );
  }

  // 2. Spatially cluster overhang triangles into readable patches
  const clusters = [];
  const zGap = 0.8;
  const xyGap = 3.0;
  for (const t of overhangTris) {
    let merged = null;
    for (const c of clusters) {
      if (
        Math.abs(t.zAvg - c.zSum / c.area) <= zGap &&
        t.tMinX <= c.maxX + xyGap &&
        t.tMaxX >= c.minX - xyGap &&
        t.tMinY <= c.maxY + xyGap &&
        t.tMaxY >= c.minY - xyGap
      ) {
        c.minX = Math.min(c.minX, t.tMinX);
        c.maxX = Math.max(c.maxX, t.tMaxX);
        c.minY = Math.min(c.minY, t.tMinY);
        c.maxY = Math.max(c.maxY, t.tMaxY);
        c.minZ = Math.min(c.minZ, t.tMinZ);
        c.maxZ = Math.max(c.maxZ, t.tMaxZ);
        c.zSum += t.zAvg * t.area;
        c.area += t.area;
        c.minUnz = Math.min(c.minUnz, t.unz);
        merged = c;
        break;
      }
    }
    if (!merged) {
      clusters.push({
        minX: t.tMinX, maxX: t.tMaxX,
        minY: t.tMinY, maxY: t.tMaxY,
        minZ: t.tMinZ, maxZ: t.tMaxZ,
        zSum: t.zAvg * t.area,
        area: t.area,
        minUnz: t.unz,
      });
    }
  }

  // Second pass to merge clusters that became overlapping as they grew
  let changed = true;
  while (changed) {
    changed = false;
    for (let i = 0; i < clusters.length; i++) {
      for (let j = i + 1; j < clusters.length; j++) {
        const a = clusters[i], b = clusters[j];
        if (
          Math.abs(a.zSum / a.area - b.zSum / b.area) <= zGap &&
          a.minX <= b.maxX + xyGap &&
          a.maxX >= b.minX - xyGap &&
          a.minY <= b.maxY + xyGap &&
          a.maxY >= b.minY - xyGap
        ) {
          a.minX = Math.min(a.minX, b.minX);
          a.maxX = Math.max(a.maxX, b.maxX);
          a.minY = Math.min(a.minY, b.minY);
          a.maxY = Math.max(a.maxY, b.maxY);
          a.minZ = Math.min(a.minZ, b.minZ);
          a.maxZ = Math.max(a.maxZ, b.maxZ);
          a.zSum += b.zSum;
          a.area += b.area;
          a.minUnz = Math.min(a.minUnz, b.minUnz);
          clusters.splice(j, 1);
          changed = true;
          break;
        }
      }
      if (changed) break;
    }
  }

  // Filter out tiny recessed cutouts/hole roofs (e.g., 4mm side cable hole bridge ~15mm²),
  // and report only high-signal flat 80-90deg horizontal overhangs (avoids noisy sloped hull/sphere alerts).
  const horizontal = clusters
    .filter((c) => {
      if (c.minUnz >= -0.985) return false; // only 80-90 deg dead-flat undersides
      const dx = c.maxX - c.minX;
      const dy = c.maxY - c.minY;
      const minSpan = Math.min(dx, dy);
      const maxSpan = Math.max(dx, dy);
      return c.area >= 25.0 && (minSpan >= 1.5 || maxSpan >= 15.0);
    })
    .sort((a, b) => b.area - a.area)
    .slice(0, 4);

  for (const c of horizontal) {
    const zMid = c.zSum / c.area;
    warnings.push(
      `PRINT_WARN [HORIZONTAL_OVERHANG]: flat 90deg underside hanging in mid-air at z=${zMid.toFixed(2)} ` +
        `(x=[${c.minX.toFixed(1)}..${c.maxX.toFixed(1)}], y=[${c.minY.toFixed(1)}..${c.maxY.toFixed(1)}], ` +
        `area=${c.area.toFixed(1)}) — check if a part protrudes past its base or needs support/chamfer`
    );
  }

  return warnings;
}

function findOverlappingPartPairs(partsObj, tol = 1e-3) {
  const entries = Object.entries(partsObj ?? {}).filter(
    ([, p]) => Array.isArray(p?.bbox_min) && Array.isArray(p?.bbox_max)
  );
  const pairs = [];
  for (let i = 0; i < entries.length; i++) {
    const [nameA, a] = entries[i];
    for (let j = i + 1; j < entries.length; j++) {
      const [nameB, b] = entries[j];
      const ox = Math.min(a.bbox_max[0], b.bbox_max[0]) - Math.max(a.bbox_min[0], b.bbox_min[0]);
      const oy = Math.min(a.bbox_max[1], b.bbox_max[1]) - Math.max(a.bbox_min[1], b.bbox_min[1]);
      const oz = Math.min(a.bbox_max[2], b.bbox_max[2]) - Math.max(a.bbox_min[2], b.bbox_min[2]);
      if (ox > tol && oy > tol && oz > tol) {
        pairs.push([nameA, nameB]);
      }
    }
  }
  return pairs;
}

function getErrorHint(msg) {
  if (/floor division/i.test(msg)) {
    return "HINT: Sculta-Pipe comments start with `#` (not `//`, which is integer floor division).";
  }
  if (/bevel\(\): expected string/i.test(msg)) {
    return "HINT: bevel() requires an edge selector first, e.g. `| bevel(vertical, 2, segs=3)` or `| bevel(top_rim, 0.5, segs=1)`.";
  }
  if (/unknown pipeline op '(pipe|loft|thread|sweep|text3d|box|cyl|cone|sphere|torus|extrude2d|revolve|gear)'/i.test(msg)) {
    return "HINT: Primitives cannot follow `|`. Bind it to a `_tmp = ...` variable first, then join with `| add(_tmp)` or `| cut(_tmp)`.";
  }
  if (/empty result|no geometry is left/i.test(msg)) {
    return "HINT: Boolean cut removed the entire solid or operands did not overlap. Check coordinates and keep through-cutters ~2mm taller than the wall.";
  }
  if (/self-intersecting/i.test(msg)) {
    return "HINT: Reduce bevel width / simplify micro-edges, apply `bevel(vertical, w)` BEFORE `shell(t)`, or if using `load()` on a noisy/repaired scan, pipe `| remesh(voxel_size=1.2)` before booleans.";
  }
  if (/SCULTA_BOOLEAN_APPROXIMATE/i.test(msg)) {
    return "HINT: Grazing vertex on a complex/scanned mesh triggered a tiny boolean perturbation. Shift overlap offset by 0.5-1.5mm (e.g., align_z0(2.0)) or re-run with --no-strict and verify WT=ok NM=0.";
  }
  if (/invariant violation|non-manifold|open/i.test(msg)) {
    return "HINT: Avoid grazing/coplanar boolean faces — make through-cutters extend >=2mm past walls and overlap `add()` joins by 0.2-0.5mm.";
  }
  if (/load\(\):.*disabled|not found/i.test(msg)) {
    return "HINT: Verify the imported .stl/.obj/.glb path exists relative to the .sculta file or current directory; for raw 3D scans use `node bin/mesh-repair.mjs`.";
  }
  return null;
}

async function writeBlendFromGlbBytes(glbBytes, outPath) {
  const absOut = resolve(outPath);
  await mkdir(dirname(absOut), { recursive: true });
  const tmpGlb = join(tmpdir(), `sculta_blend_bridge_${process.pid}_${++blendSeq}.glb`);
  await writeFile(tmpGlb, glbBytes);

  const py =
    `import bpy; bpy.ops.wm.read_factory_settings(use_empty=True); ` +
    `bpy.ops.import_scene.gltf(filepath=${JSON.stringify(tmpGlb)}); ` +
    `bpy.ops.wm.save_as_mainfile(filepath=${JSON.stringify(absOut)})`;

  const envBin = process.env.BLENDER_BIN?.trim();
  const candidates = envBin
    ? [envBin]
    : process.platform === "darwin"
      ? ["blender", "/Applications/Blender.app/Contents/MacOS/Blender"]
      : ["blender"];

  const timeoutMs = Math.min(
    600_000,
    Math.max(5_000, Number(process.env.BLENDER_TIMEOUT_SECS || 60) * 1000 || 60_000)
  );
  try {
    for (const bin of candidates) {
      try {
        await execFileAsync(bin, ["--background", "--factory-startup", "--python-expr", py], {
          timeout: timeoutMs,
        });
        return;
      } catch (err) {
        if (err && err.code === "ENOENT") continue;
        if (err && err.killed) {
          throw new Error(`Blender .blend export timed out after ${Math.round(timeoutMs / 1000)}s (${bin})`);
        }
        const detail = (err?.stderr || err?.stdout || err?.message || String(err)).trim();
        throw new Error(`Blender .blend export failed (${bin}): ${detail}`);
      }
    }
    throw new Error(
      `Blender executable not found for .blend export (tried: ${candidates.join(", ")}; ` +
        `install Blender or set BLENDER_BIN=/path/to/blender)`
    );
  } finally {
    await unlink(tmpGlb).catch(() => {});
  }
}

function printHelp() {
  process.stdout.write(
    `sculta-cli ${PKG.version} (powered by sculta-3d WASM) — headless 3D polyhedral modeling CLI\n\n` +
      `USAGE:\n` +
      `  node bin/sculta-cli.mjs eval [--scene] [--out FILE] [--render PNG] [--view VIEW] [--size 512] [--draw SVG] [--unit UNIT] [--strict|--no-strict] [--critique] [--print-check|--no-print-check] [--features] [--raw-box] [--json] [--dialect pipe|compact] [file|-]\n` +
      `  node bin/sculta-cli.mjs lint [--unit UNIT] [--strict|--no-strict] [--raw-box] [--json] [--dialect pipe|compact] [file|-]\n` +
      `  node bin/sculta-cli.mjs features [--unit UNIT] [--json] [--dialect pipe|compact] [file|-]\n` +
      `  node bin/sculta-cli.mjs render [--scene] [--size 512] [--view quad|front|back|right|left|top|iso] --out preview.png [file|-]\n` +
      `  node bin/sculta-cli.mjs draw [--scene] --out blueprint.svg [file|-]\n` +
      `  node bin/sculta-cli.mjs spec [--dialect pipe|compact] [--topic deform|curves|uv|remesh|scene] [--gbnf]\n` +
      `  node bin/sculta-cli.mjs version | --version | -V\n\n` +
      `KEY OPTIONS:\n` +
      `  --scene               Export/render/draw ALL named parts together (recommended always)\n` +
      `  --out, -o FILE        Export mesh (.stl, .3mf, .glb, .step, .obj, .blend)\n` +
      `  --render PNG          Render studio preview PNG\n` +
      `  --view VIEW           Preview angle: quad|front|back|right|left|top|iso (default: quad)\n` +
      `  --size PX             Preview PNG size in pixels (default: 512)\n` +
      `  --draw SVG            Emit 3-view orthographic blueprint SVG\n` +
      `  --unit, -u UNIT       Model unit: m|cm|mm|um|in|ft (default: m)\n` +
      `  --strict/--no-strict  Enforce watertight manifold geometry (default: --strict)\n` +
      `  --critique            Run craftsmanship lint + 3D printability overhang/bed-contact checks\n` +
      `  --no-print-check      Skip STL overhang & bed-contact audit even when --critique is set\n` +
      `  --features            Print compiled geometric features (planes, bores/bosses, wall thickness)\n` +
      `  --json                Emit machine-readable JSON observation to stdout\n\n` +
      `EXIT CODES:\n` +
      `  0  Success\n` +
      `  1  Script, I/O, or export error\n` +
      `  2  Invalid CLI usage or flag\n` +
      `  3  Strict manifold/invariant check failed\n`
  );
}

async function main() {
  const args = process.argv.slice(2);
  if (args.length === 0 || args[0] === "-h" || args[0] === "--help" || args[0] === "help") {
    printHelp();
    return;
  }

  const cmd = args[0];
  if (cmd === "version" || cmd === "--version" || cmd === "-V") {
    process.stdout.write(`sculta-cli ${PKG.version} (sculta-3d WASM)\n`);
    return;
  }

  const engine = await loadSculta();

  if (cmd === "spec") {
    let dialect = "pipe";
    let gbnf = false;
    let topic = null;
    for (let i = 1; i < args.length; i++) {
      const a = args[i];
      if (a === "--dialect" || a === "-d") {
        dialect = requireVal(args, i++, a, "value (pipe|compact)");
      } else if (a === "--topic" || a === "-t") {
        topic = requireVal(args, i++, a, "value (deform|curves|uv|remesh|scene)");
      } else if (a === "--gbnf") {
        gbnf = true;
      } else if (a.startsWith("-")) {
        usageErr(`unknown flag '${a}' for 'sculta-cli spec'. Run with --help.`);
      } else if (topic === null) {
        topic = a;
      } else {
        usageErr(`unexpected argument '${a}' for 'sculta-cli spec'. Run with --help.`);
      }
    }
    try {
      const out = topic !== null ? engine.specTopic(topic) : engine.spec({ dialect, gbnf });
      process.stdout.write(out + "\n");
      return;
    } catch (err) {
      usageErr(err instanceof Error ? err.message : String(err));
    }
  }

  if (cmd !== "eval" && cmd !== "lint" && cmd !== "features" && cmd !== "render" && cmd !== "draw") {
    usageErr(`unknown subcommand '${cmd}'. Run with --help.`);
  }

  const isLintCmd = cmd === "lint";
  const isFeaturesCmd = cmd === "features";
  let dialect = "pipe";
  let unit = null;
  let strict = true;
  let critique = isLintCmd;
  let printCheck = null; // null => auto-enable with --critique on eval
  let showFeatures = isFeaturesCmd;
  let includeRawBox = false;
  let asJson = false;
  let exportScene = false;
  let outPath = null;
  let renderPath = null;
  let drawPath = null;
  let renderSize = 512;
  let renderView = "quad";
  let inFile = null;

  for (let i = 1; i < args.length; i++) {
    const a = args[i];
    if (a === "--dialect" || a === "-d") {
      dialect = requireVal(args, i++, a, "value (pipe|compact)");
    } else if (a === "--unit" || a === "-u") {
      unit = requireVal(args, i++, a, "value (m|cm|mm|um|in|ft)");
    } else if (a === "--out" || a === "-o") {
      const p = requireVal(args, i++, a, "output path");
      if (cmd === "render") renderPath = p;
      else if (cmd === "draw") drawPath = p;
      else outPath = p;
    } else if (a === "--render") {
      renderPath = requireVal(args, i++, a, "PNG path");
    } else if (a === "--draw") {
      drawPath = requireVal(args, i++, a, "SVG path");
    } else if (a === "--size") {
      const raw = requireVal(args, i++, a, "positive pixel integer");
      const parsed = Number.parseInt(raw, 10);
      if (!Number.isFinite(parsed) || parsed <= 0 || String(parsed) !== raw.trim()) {
        usageErr(`invalid --size '${raw}': expected positive integer`);
      }
      renderSize = parsed;
    } else if (a === "--view") {
      renderView = requireVal(args, i++, a, "value (quad|front|back|right|left|top|iso)");
    } else if (a === "--strict") {
      strict = true;
    } else if (a === "--no-strict") {
      strict = false;
    } else if (a === "--critique") {
      critique = true;
    } else if (a === "--print-check") {
      printCheck = true;
    } else if (a === "--no-print-check") {
      printCheck = false;
    } else if (a === "--features") {
      showFeatures = true;
    } else if (a === "--raw-box") {
      includeRawBox = true;
    } else if (a === "--json") {
      asJson = true;
    } else if (a === "--scene") {
      exportScene = true;
    } else if (a.startsWith("-") && a !== "-") {
      usageErr(`unknown flag '${a}'. Run with --help.`);
    } else if (inFile !== null) {
      usageErr(`unexpected extra input file '${a}' (only one script file is accepted)`);
    } else {
      inFile = a;
    }
  }

  if (cmd === "render" && !renderPath) {
    usageErr("'sculta-cli render' requires '--out preview.png'");
  }
  if (cmd === "draw" && !drawPath) {
    usageErr("'sculta-cli draw' requires '--out blueprint.svg'");
  }

  const rawSrc = !inFile || inFile === "-" ? await readStdin() : await readFile(inFile, "utf-8");
  const src = rawSrc.charCodeAt(0) === 0xfeff ? rawSrc.slice(1) : rawSrc;
  const scriptBaseDir = inFile && inFile !== "-" ? dirname(resolve(inFile)) : process.cwd();
  const session = engine.createSession();

  try {
    if (unit !== null) {
      try {
        session.setUnit(unit);
      } catch (err) {
        usageErr(err instanceof Error ? err.message : String(err));
      }
    }
    await preloadScriptAssets(session, src, scriptBaseDir);
    const obs = session.eval(src, { dialect, strict });

    const partCount = Object.keys(obs.parts ?? {}).length;
    const instMatch = /\binsts=(\d+)/.exec(obs.text ?? "");
    const totalObjs = partCount + (instMatch ? Number.parseInt(instMatch[1], 10) : 0);
    const wroteAny = Boolean(outPath || renderPath || drawPath);
    if (!exportScene && wroteAny && totalObjs > 1) {
      process.stderr.write(
        `NOTE: scene has ${totalObjs} objects, but exported/rendered only the last part because --scene was not set. Pass --scene to export/render all ${totalObjs} objects together.\n`
      );
    }

    let stlBytesCache = null;
    if (outPath) {
      const ext = extname(outPath).replace(/^\./, "").toLowerCase();
      if (exportScene) {
        if (ext === "blend") {
          await writeBlendFromGlbBytes(session.exportSceneBytes("glb"), outPath);
        } else {
          const data = session.exportSceneBytes(ext);
          if (ext === "stl") stlBytesCache = data;
          await writeOutputFile(outPath, data);
        }
      } else if (ext === "blend") {
        await writeBlendFromGlbBytes(session.exportBytes("glb"), outPath);
      } else {
        const data = session.exportBytes(ext);
        if (ext === "stl") stlBytesCache = data;
        await writeOutputFile(outPath, data);
      }
    }
    if (renderPath) {
      const pngBytes = exportScene
        ? session.exportScenePngBytes(renderSize, renderView)
        : session.exportBytes("png", { size: renderSize, view: renderView });
      await writeOutputFile(renderPath, pngBytes);
    }
    if (drawPath) {
      const svgData = exportScene ? session.exportSceneSvg() : session.exportBytes("svg");
      await writeOutputFile(drawPath, svgData);
    }

    const runPrintCheck =
      printCheck === true || (printCheck === null && critique && cmd === "eval" && obs.ok && partCount > 0);
    const overlappingPairs = exportScene && partCount > 1 ? findOverlappingPartPairs(obs.parts) : [];
    const overlapWarning =
      overlappingPairs.length > 0
        ? `PRINT_WARN [OVERLAPPING_PARTS]: --scene exports ${partCount} parts with overlapping bounding boxes ` +
          `(${overlappingPairs.slice(0, 4).map(([a, b]) => `${a} & ${b}`).join(", ")}${overlappingPairs.length > 4 ? ", ..." : ""}); ` +
          `writing overlapping unprefixed solids into one STL creates non-manifold duplicate shells — merge with add() and prefix temporary helpers with '_' (e.g. _${overlappingPairs[0][0]})`
        : null;
    if (overlapWarning && !runPrintCheck && outPath && extname(outPath).toLowerCase() === ".stl") {
      process.stderr.write(`${overlapWarning}\n`);
    }

    const printWarnings = [];
    if (runPrintCheck) {
      try {
        const stlData =
          stlBytesCache ?? (exportScene ? session.exportSceneBytes("stl") : session.exportBytes("stl"));
        printWarnings.push(...analyzePrintabilityFromStl(stlData));
        if (overlapWarning) {
          printWarnings.push(overlapWarning);
        }
        if (exportScene && partCount > 4) {
          printWarnings.push(
            `PRINT_WARN [FRAGMENTED_PARTS]: scene exports ${partCount} separate parts; for a monolithic 3D print, merge connected parts with add() and prefix temporary helpers with '_'`
          );
        }
      } catch {
        // Non-fatal if STL export unavailable
      }
    }

    const lintRep = critique ? session.lint({ includeRawBox }) : null;
    const featuresRep = showFeatures && partCount > 0 ? session.features() : null;

    if (isFeaturesCmd) {
      if (asJson) {
        process.stdout.write(JSON.stringify(featuresRep) + "\n");
      } else if (featuresRep) {
        process.stdout.write((featuresRep.text ?? JSON.stringify(featuresRep.features)) + "\n");
      }
    } else if (isLintCmd) {
      if (asJson) {
        process.stdout.write(JSON.stringify(lintRep) + "\n");
      } else {
        process.stdout.write((lintRep.text ?? "") + "\n");
      }
    } else if (asJson) {
      const payload = {
        ...obs,
        ...(lintRep ? { lint: lintRep } : {}),
        ...(printWarnings.length > 0 ? { print_warnings: printWarnings } : {}),
        ...(featuresRep ? { features: featuresRep } : {}),
      };
      process.stdout.write(JSON.stringify(payload) + "\n");
    } else {
      process.stdout.write(obs.text + "\n");
      if (lintRep) {
        const hasFindings =
          lintRep.clean === false ||
          (Array.isArray(lintRep.findings) && lintRep.findings.length > 0) ||
          (Array.isArray(lintRep.issues) && lintRep.issues.length > 0);
        if (lintRep.critique) {
          process.stdout.write(lintRep.critique + "\n");
        } else if (lintRep.critique_text) {
          process.stdout.write(lintRep.critique_text + "\n");
        } else if (hasFindings && lintRep.text) {
          process.stdout.write(lintRep.text + "\n");
        }
      }
      for (const w of printWarnings) {
        process.stdout.write(w + "\n");
      }
      if (featuresRep && featuresRep.text) {
        process.stdout.write(featuresRep.text + "\n");
      }
    }
    if (strict && !obs.ok) {
      process.exitCode = 3;
      return;
    }
  } catch (err) {
    if (err instanceof UsageError) throw err;
    const msg = err instanceof Error ? err.message : String(err);
    const hint = getErrorHint(msg);
    if (asJson) {
      process.stdout.write(JSON.stringify({ ok: false, error: msg, ...(hint ? { hint } : {}) }) + "\n");
    } else {
      process.stderr.write(`ERR: ${msg}\n`);
      if (hint) process.stderr.write(`${hint}\n`);
    }
    if (strict && msg.includes("invariant violation on '")) {
      process.exitCode = 3;
    } else {
      process.exitCode = 1;
    }
  } finally {
    session.free();
  }
}

main().catch((err) => {
  process.stderr.write(`ERR: ${err instanceof Error ? err.message : String(err)}\n`);
  process.exitCode = err instanceof UsageError ? 2 : 1;
});
