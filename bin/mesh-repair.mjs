#!/usr/bin/env node
/**
 * mesh-repair.mjs — Zero-network, zero-dependency 3D scan mesh inspection & repair CLI.
 *
 * Supports binary/ASCII STL and Wavefront OBJ input; outputs watertight binary STL or OBJ.
 * Repair pipeline:
 *   1. Spatial-hash vertex welding (merges STL triangle soup & tiny scan seams)
 *   2. Degenerate, collapsed, and duplicate/coincident face removal
 *   3. Connected-component debris/island removal (--keep-largest / --min-component-pct)
 *   4. Non-manifold edge cleanup & consistent outward winding fix
 *   5. 3D hole filling (Liepa minimum-area DP triangulation + optional curved fairing)
 *   6. Isolated scanner spike/burr removal (--despike)
 *   7. Volume-preserving Taubin surface smoothing (--smooth)
 *   8. Optional 4-view studio PNG preview (--render, dynamically uses installed `sculta-3d`)
 *
 * License: GPL-3.0-or-later.
 */

import { existsSync, readFileSync } from "node:fs";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { dirname, extname } from "node:path";
import { performance } from "node:perf_hooks";

const PKG = JSON.parse(readFileSync(new URL("../package.json", import.meta.url), "utf-8"));

class UsageError extends Error {}

function printHelp() {
  process.stdout.write(
    `mesh-repair ${PKG.version} — zero-dependency 3D scan inspection & repair CLI (STL / OBJ)\n\n` +
      `USAGE:\n` +
      `  node bin/mesh-repair.mjs inspect <in.stl|in.obj> [--weld 1e-4] [--despike 1.6] [--render preview.png] [--json]\n` +
      `  node bin/mesh-repair.mjs repair  <in.stl|in.obj> --out <fixed.stl|fixed.obj> [options]\n` +
      `  node bin/mesh-repair.mjs version | --version | -V\n\n` +
      `REPAIR OPTIONS:\n` +
      `  --out, -o FILE               Output repaired mesh (.stl or .obj, required for repair)\n` +
      `  --weld MM                    Vertex welding tolerance in model units (default: 1e-4)\n` +
      `  --keep-largest               Keep only the largest connected mesh component\n` +
      `  --min-component-pct PCT      Drop floating debris islands below PCT% of largest shell (default: 1.0; 0 keeps all)\n` +
      `  --fill-holes / --no-fill-holes  Fill open boundary holes via 3D min-area triangulation (default: on)\n` +
      `  --max-hole-edges N           Max boundary edge count per hole to auto-fill (default: 500)\n` +
      `  --fair-holes N               Laplacian fairing iterations on filled hole patches (default: 4)\n` +
      `  --despike SIGMA              Remove isolated sharp burrs/spikes exceeding SIGMA*1-ring_radius (default: 1.6; 0 disables)\n` +
      `  --smooth N                   Volume-preserving Taubin smoothing iterations (default: 0; try 3-8 for rough scans)\n` +
      `  --align-z0                   Translate repaired mesh along Z so bbox_min.z sits exactly at 0\n` +
      `  --no-fix-winding             Skip winding unification & outward normal flip\n` +
      `  --render PNG                 Render 4-view studio PNG of result (uses local sculta-3d if installed)\n` +
      `  --view VIEW                  Preview angle: quad|front|back|right|left|top|iso (default: quad)\n` +
      `  --size PX                    Preview PNG size in pixels (default: 512)\n` +
      `  --json                       Emit JSON diagnostics to stdout\n\n` +
      `EXIT CODES:\n` +
      `  0  Success (for repair: output written; check WT=ok in report)\n` +
      `  1  I/O or geometry error\n` +
      `  2  Invalid CLI usage or flag\n`
  );
}

// ============================================================================
// STL (Binary + ASCII) & Wavefront OBJ I/O
// ============================================================================

function parseBinaryStl(buf) {
  const dv = new DataView(buf.buffer, buf.byteOffset, buf.byteLength);
  const triCount = dv.getUint32(80, true);
  const rawVerts = new Float64Array(triCount * 9);
  for (let i = 0; i < triCount; i++) {
    const off = 84 + i * 50;
    const dst = i * 9;
    rawVerts[dst + 0] = dv.getFloat32(off + 12, true);
    rawVerts[dst + 1] = dv.getFloat32(off + 16, true);
    rawVerts[dst + 2] = dv.getFloat32(off + 20, true);
    rawVerts[dst + 3] = dv.getFloat32(off + 24, true);
    rawVerts[dst + 4] = dv.getFloat32(off + 28, true);
    rawVerts[dst + 5] = dv.getFloat32(off + 32, true);
    rawVerts[dst + 6] = dv.getFloat32(off + 36, true);
    rawVerts[dst + 7] = dv.getFloat32(off + 40, true);
    rawVerts[dst + 8] = dv.getFloat32(off + 44, true);
  }
  return { rawVerts, triCount, format: "binary-stl" };
}

function parseAsciiStl(text) {
  const nums = [];
  const re = /^\s*vertex\s+([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)\s+([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)\s+([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)/gm;
  let m;
  while ((m = re.exec(text)) !== null) {
    nums.push(Number(m[1]), Number(m[2]), Number(m[3]));
  }
  const triCount = Math.floor(nums.length / 9);
  const rawVerts = new Float64Array(triCount * 9);
  for (let i = 0; i < triCount * 9; i++) rawVerts[i] = nums[i];
  return { rawVerts, triCount, format: "ascii-stl" };
}

function parseObj(text) {
  const verts = [];
  const rawList = [];
  const lines = text.split(/\r?\n/);
  for (const line of lines) {
    const s = line.trim();
    if (!s || s.startsWith("#")) continue;
    if (s.startsWith("v ")) {
      const parts = s.split(/\s+/);
      if (parts.length >= 4) {
        verts.push([Number(parts[1]), Number(parts[2]), Number(parts[3])]);
      }
    } else if (s.startsWith("f ")) {
      const parts = s.split(/\s+/).slice(1);
      const idxs = [];
      for (const tok of parts) {
        const rawIdx = Number.parseInt(tok.split("/")[0], 10);
        if (!Number.isFinite(rawIdx) || rawIdx === 0) continue;
        const idx = rawIdx < 0 ? verts.length + rawIdx : rawIdx - 1;
        if (idx >= 0 && idx < verts.length) idxs.push(idx);
      }
      for (let k = 1; k + 1 < idxs.length; k++) {
        const a = verts[idxs[0]];
        const b = verts[idxs[k]];
        const c = verts[idxs[k + 1]];
        rawList.push(a[0], a[1], a[2], b[0], b[1], b[2], c[0], c[1], c[2]);
      }
    }
  }
  const triCount = Math.floor(rawList.length / 9);
  return { rawVerts: Float64Array.from(rawList), triCount, format: "obj" };
}

async function loadMeshFile(filePath) {
  if (!existsSync(filePath)) throw new Error(`input file not found: ${filePath}`);
  const ext = extname(filePath).toLowerCase();
  const buf = await readFile(filePath);
  if (ext === ".obj") {
    return parseObj(buf.toString("utf-8").replace(/^\uFEFF/, ""));
  }
  if (ext === ".stl") {
    if (buf.length >= 84) {
      const dv = new DataView(buf.buffer, buf.byteOffset, buf.byteLength);
      const triCount = dv.getUint32(80, true);
      if (buf.length === 84 + triCount * 50) {
        return parseBinaryStl(buf);
      }
    }
    const text = buf.toString("utf-8").replace(/^\uFEFF/, "");
    if (/^\s*solid\b/i.test(text) && /\bfacet\s+normal\b/i.test(text)) {
      return parseAsciiStl(text);
    }
    if (buf.length >= 84) return parseBinaryStl(buf);
    throw new Error(`unrecognized STL file: ${filePath}`);
  }
  throw new Error(`unsupported mesh extension '${ext}' (supported: .stl, .obj)`);
}

function encodeBinaryStl(verts, tris) {
  const triCount = tris.length / 3;
  const buf = Buffer.alloc(84 + triCount * 50);
  buf.write("mesh-repair watertight STL", 0, "ascii");
  buf.writeUInt32LE(triCount, 80);

  for (let i = 0; i < triCount; i++) {
    const off = 84 + i * 50;
    const ia = tris[i * 3] * 3;
    const ib = tris[i * 3 + 1] * 3;
    const ic = tris[i * 3 + 2] * 3;
    const ax = verts[ia], ay = verts[ia + 1], az = verts[ia + 2];
    const bx = verts[ib], by = verts[ib + 1], bz = verts[ib + 2];
    const cx = verts[ic], cy = verts[ic + 1], cz = verts[ic + 2];
    const ux = bx - ax, uy = by - ay, uz = bz - az;
    const vx = cx - ax, vy = cy - ay, vz = cz - az;
    let nx = uy * vz - uz * vy;
    let ny = uz * vx - ux * vz;
    let nz = ux * vy - uy * vx;
    const len = Math.hypot(nx, ny, nz);
    if (len > 1e-12) {
      nx /= len;
      ny /= len;
      nz /= len;
    } else {
      nx = 0;
      ny = 0;
      nz = 0;
    }
    buf.writeFloatLE(nx, off + 0);
    buf.writeFloatLE(ny, off + 4);
    buf.writeFloatLE(nz, off + 8);
    buf.writeFloatLE(ax, off + 12);
    buf.writeFloatLE(ay, off + 16);
    buf.writeFloatLE(az, off + 20);
    buf.writeFloatLE(bx, off + 24);
    buf.writeFloatLE(by, off + 28);
    buf.writeFloatLE(bz, off + 32);
    buf.writeFloatLE(cx, off + 36);
    buf.writeFloatLE(cy, off + 40);
    buf.writeFloatLE(cz, off + 44);
    buf.writeUInt16LE(0, off + 48);
  }
  return buf;
}

function encodeObj(verts, tris) {
  const lines = ["# Repaired by mesh-repair.mjs"];
  for (let i = 0; i < verts.length; i += 3) {
    lines.push(`v ${verts[i].toFixed(6)} ${verts[i + 1].toFixed(6)} ${verts[i + 2].toFixed(6)}`);
  }
  for (let i = 0; i < tris.length; i += 3) {
    lines.push(`f ${tris[i] + 1} ${tris[i + 1] + 1} ${tris[i + 2] + 1}`);
  }
  return lines.join("\n") + "\n";
}

// ============================================================================
// Core Indexed Mesh Topology & Geometry Processing
// ============================================================================

function edgeKey(a, b) {
  const lo = a < b ? a : b;
  const hi = a < b ? b : a;
  return lo * 4294967296 + hi; // exact up to 2^21 (>2M verts) in JS IEEE-754 double
}

function triAreaSq(verts, a, b, c) {
  const ia = a * 3, ib = b * 3, ic = c * 3;
  const ux = verts[ib] - verts[ia], uy = verts[ib + 1] - verts[ia + 1], uz = verts[ib + 2] - verts[ia + 2];
  const vx = verts[ic] - verts[ia], vy = verts[ic + 1] - verts[ia + 1], vz = verts[ic + 2] - verts[ia + 2];
  const nx = uy * vz - uz * vy;
  const ny = uz * vx - ux * vz;
  const nz = ux * vy - uy * vx;
  return 0.25 * (nx * nx + ny * ny + nz * nz);
}

function weldRawTriangles(rawVerts, triCount, tol) {
  const invTol = 1 / Math.max(tol, 1e-9);
  const map = new Map();
  const vList = [];
  const tList = new Int32Array(triCount * 3);

  for (let i = 0; i < triCount * 3; i++) {
    const x = rawVerts[i * 3];
    const y = rawVerts[i * 3 + 1];
    const z = rawVerts[i * 3 + 2];
    const qx = Math.round(x * invTol);
    const qy = Math.round(y * invTol);
    const qz = Math.round(z * invTol);
    const key = `${qx},${qy},${qz}`;
    let idx = map.get(key);
    if (idx === undefined) {
      idx = vList.length / 3;
      map.set(key, idx);
      vList.push(x, y, z);
    }
    tList[i] = idx;
  }
  return { verts: Float64Array.from(vList), tris: tList };
}

function compactMesh(verts, tris) {
  const vCount = verts.length / 3;
  const remap = new Int32Array(vCount).fill(-1);
  const newVerts = [];
  const newTris = new Int32Array(tris.length);
  for (let i = 0; i < tris.length; i++) {
    const oldV = tris[i];
    let nv = remap[oldV];
    if (nv === -1) {
      nv = newVerts.length / 3;
      remap[oldV] = nv;
      newVerts.push(verts[oldV * 3], verts[oldV * 3 + 1], verts[oldV * 3 + 2]);
    }
    newTris[i] = nv;
  }
  return { verts: Float64Array.from(newVerts), tris: newTris };
}

function weldBoundaryCracks(verts, tris, tol) {
  if (tol <= 1e-4) return { verts, tris, welded: 0 };
  const edges = buildEdgeMap(tris);
  const boundarySet = new Set();
  for (const faces of edges.values()) {
    if (faces.length === 1) {
      const f = faces[0];
      const a = tris[f * 3], b = tris[f * 3 + 1], c = tris[f * 3 + 2];
      // Add all vertices on boundary edges
      for (const [u, v] of [[a, b], [b, c], [c, a]]) {
        if (edges.get(edgeKey(u, v))?.length === 1) {
          boundarySet.add(u);
          boundarySet.add(v);
        }
      }
    }
  }
  const bVerts = Array.from(boundarySet);
  if (bVerts.length < 2) return { verts, tris, welded: 0 };

  const tolSq = tol * tol;
  const cellSize = tol;
  const grid = new Map();
  const parent = new Map();
  let welded = 0;

  for (const v of bVerts) {
    const x = verts[v * 3], y = verts[v * 3 + 1], z = verts[v * 3 + 2];
    const cx = Math.floor(x / cellSize), cy = Math.floor(y / cellSize), cz = Math.floor(z / cellSize);
    let target = -1;
    for (let dx = -1; dx <= 1 && target === -1; dx++) {
      for (let dy = -1; dy <= 1 && target === -1; dy++) {
        for (let dz = -1; dz <= 1; dz++) {
          const bucket = grid.get(`${cx + dx},${cy + dy},${cz + dz}`);
          if (!bucket) continue;
          for (const cand of bucket) {
            const ddx = x - verts[cand * 3], ddy = y - verts[cand * 3 + 1], ddz = z - verts[cand * 3 + 2];
            if (ddx * ddx + ddy * ddy + ddz * ddz <= tolSq) {
              target = cand;
              break;
            }
          }
          if (target !== -1) break;
        }
      }
    }
    if (target !== -1) {
      parent.set(v, target);
      welded++;
    } else {
      const k = `${cx},${cy},${cz}`;
      let b = grid.get(k);
      if (!b) {
        b = [];
        grid.set(k, b);
      }
      b.push(v);
    }
  }

  if (welded === 0) return { verts, tris, welded: 0 };
  const newTris = tris.slice();
  for (let i = 0; i < newTris.length; i++) {
    const rep = parent.get(newTris[i]);
    if (rep !== undefined) newTris[i] = rep;
  }
  const comp = compactMesh(verts, newTris);
  return { ...comp, welded };
}

function cleanDegenerateAndDuplicateFaces(verts, tris) {
  const triCount = tris.length / 3;
  const seenExact = new Set();
  const kept = [];
  let removedDegenerate = 0;
  let removedDuplicate = 0;

  for (let i = 0; i < triCount; i++) {
    const a = tris[i * 3], b = tris[i * 3 + 1], c = tris[i * 3 + 2];
    if (a === b || b === c || c === a || triAreaSq(verts, a, b, c) < 1e-20) {
      removedDegenerate++;
      continue;
    }
    // Canonical unordered vertex key removes exact duplicates AND back-to-back coincident faces
    const s = [a, b, c].sort((x, y) => x - y);
    const key = `${s[0]},${s[1]},${s[2]}`;
    if (seenExact.has(key)) {
      removedDuplicate++;
      continue;
    }
    seenExact.add(key);
    kept.push(a, b, c);
  }
  return {
    ...compactMesh(verts, Int32Array.from(kept)),
    removedDegenerate,
    removedDuplicate,
  };
}

function buildEdgeMap(tris) {
  const edges = new Map();
  const triCount = tris.length / 3;
  for (let f = 0; f < triCount; f++) {
    const a = tris[f * 3], b = tris[f * 3 + 1], c = tris[f * 3 + 2];
    for (const [u, v] of [[a, b], [b, c], [c, a]]) {
      const k = edgeKey(u, v);
      let list = edges.get(k);
      if (!list) {
        list = [];
        edges.set(k, list);
      }
      list.push(f);
    }
  }
  return edges;
}

function labelComponents(verts, tris) {
  const vCount = verts.length / 3;
  const triCount = tris.length / 3;
  const vFaces = Array.from({ length: vCount }, () => []);
  for (let f = 0; f < triCount; f++) {
    vFaces[tris[f * 3]].push(f);
    vFaces[tris[f * 3 + 1]].push(f);
    vFaces[tris[f * 3 + 2]].push(f);
  }

  const fComp = new Int32Array(triCount).fill(-1);
  const compSizes = [];
  const queue = new Int32Array(triCount);
  let cid = 0;

  for (let start = 0; start < triCount; start++) {
    if (fComp[start] !== -1) continue;
    let head = 0, tail = 0;
    fComp[start] = cid;
    queue[tail++] = start;
    while (head < tail) {
      const f = queue[head++];
      for (let k = 0; k < 3; k++) {
        const v = tris[f * 3 + k];
        for (const nb of vFaces[v]) {
          if (fComp[nb] === -1) {
            fComp[nb] = cid;
            queue[tail++] = nb;
          }
        }
      }
    }
    compSizes.push(tail);
    cid++;
  }
  return { fComp, compSizes, count: cid };
}

function filterFloatingComponents(verts, tris, keepLargest, minPct) {
  const comps = labelComponents(verts, tris);
  if (comps.count <= 1) return { verts, tris, removedComponents: 0, removedFaces: 0 };

  let maxSize = 0;
  let largestCid = 0;
  for (let c = 0; c < comps.count; c++) {
    if (comps.compSizes[c] > maxSize) {
      maxSize = comps.compSizes[c];
      largestCid = c;
    }
  }
  const minFaces = keepLargest ? maxSize : Math.ceil(maxSize * (minPct / 100));
  const keepComp = new Uint8Array(comps.count);
  let removedComponents = 0;
  for (let c = 0; c < comps.count; c++) {
    if (keepLargest ? c === largestCid : comps.compSizes[c] >= minFaces) {
      keepComp[c] = 1;
    } else {
      removedComponents++;
    }
  }
  if (removedComponents === 0) return { verts, tris, removedComponents: 0, removedFaces: 0 };

  const kept = [];
  let removedFaces = 0;
  const triCount = tris.length / 3;
  for (let f = 0; f < triCount; f++) {
    if (keepComp[comps.fComp[f]]) {
      kept.push(tris[f * 3], tris[f * 3 + 1], tris[f * 3 + 2]);
    } else {
      removedFaces++;
    }
  }
  return {
    ...compactMesh(verts, Int32Array.from(kept)),
    removedComponents,
    removedFaces,
  };
}

function fixNonManifoldEdges(verts, tris) {
  let curVerts = verts;
  let curTris = tris;
  let totalDropped = 0;

  for (let pass = 0; pass < 5; pass++) {
    const edges = buildEdgeMap(curTris);
    const triCount = curTris.length / 3;
    const badEdges = [];
    for (const faces of edges.values()) {
      if (faces.length > 2) badEdges.push(faces);
    }
    if (badEdges.length === 0) break;

    // Score each face on non-manifold edges: faces with fewer clean 2-manifold edges & smaller area are dropped first
    const drop = new Uint8Array(triCount);
    for (const faces of badEdges) {
      const alive = faces.filter((f) => !drop[f]);
      if (alive.length <= 2) continue;
      alive.sort((fa, fb) => {
        const score = (f) => {
          const a = curTris[f * 3], b = curTris[f * 3 + 1], c = curTris[f * 3 + 2];
          let cleanCnt = 0;
          for (const [u, v] of [[a, b], [b, c], [c, a]]) {
            if (edges.get(edgeKey(u, v))?.length === 2) cleanCnt++;
          }
          return cleanCnt * 1e6 + Math.sqrt(triAreaSq(curVerts, a, b, c));
        };
        return score(fb) - score(fa);
      });
      for (let k = 2; k < alive.length; k++) {
        drop[alive[k]] = 1;
      }
    }

    const kept = [];
    let droppedThisPass = 0;
    for (let f = 0; f < triCount; f++) {
      if (drop[f]) droppedThisPass++;
      else kept.push(curTris[f * 3], curTris[f * 3 + 1], curTris[f * 3 + 2]);
    }
    if (droppedThisPass === 0) break;
    totalDropped += droppedThisPass;
    const comp = compactMesh(curVerts, Int32Array.from(kept));
    curVerts = comp.verts;
    curTris = comp.tris;
  }
  return { verts: curVerts, tris: curTris, droppedNonManifoldFaces: totalDropped };
}

function fixWindingAndOutward(verts, tris) {
  const triCount = tris.length / 3;
  const outTris = tris.slice();
  const edges = buildEdgeMap(outTris);

  // Build manifold edge adjacency
  const adj = Array.from({ length: triCount }, () => []);
  for (const [k, faces] of edges.entries()) {
    if (faces.length !== 2) continue;
    const f0 = faces[0], f1 = faces[1];
    adj[f0].push(f1);
    adj[f1].push(f0);
  }

  function sharedEdgeDir(f, u, v) {
    const a = outTris[f * 3], b = outTris[f * 3 + 1], c = outTris[f * 3 + 2];
    if ((a === u && b === v) || (b === u && c === v) || (c === u && a === v)) return 1;
    if ((b === u && a === v) || (c === u && b === v) || (a === u && c === v)) return -1;
    return 0;
  }

  function findSharedVerts(f0, f1) {
    const v0 = [outTris[f0 * 3], outTris[f0 * 3 + 1], outTris[f0 * 3 + 2]];
    const v1 = [outTris[f1 * 3], outTris[f1 * 3 + 1], outTris[f1 * 3 + 2]];
    const shared = [];
    for (const x of v0) if (v1.includes(x)) shared.push(x);
    return shared.length === 2 ? shared : null;
  }

  const visited = new Uint8Array(triCount);
  const queue = new Int32Array(triCount);
  let flippedFaces = 0;
  let flippedShells = 0;

  for (let start = 0; start < triCount; start++) {
    if (visited[start]) continue;
    let head = 0, tail = 0;
    visited[start] = 1;
    queue[tail++] = start;
    const shellFaces = [];

    while (head < tail) {
      const f = queue[head++];
      shellFaces.push(f);
      for (const nb of adj[f]) {
        if (visited[nb]) continue;
        visited[nb] = 1;
        const sh = findSharedVerts(f, nb);
        if (sh) {
          const d0 = sharedEdgeDir(f, sh[0], sh[1]);
          const d1 = sharedEdgeDir(nb, sh[0], sh[1]);
          // Adjacent triangles must traverse shared edge in OPPOSITE directions
          if (d0 !== 0 && d0 === d1) {
            const tmp = outTris[nb * 3 + 1];
            outTris[nb * 3 + 1] = outTris[nb * 3 + 2];
            outTris[nb * 3 + 2] = tmp;
            flippedFaces++;
          }
        }
        queue[tail++] = nb;
      }
    }

    // Check signed volume of this shell; flip entire shell if inside-out
    let signedVol = 0;
    for (const f of shellFaces) {
      const ia = outTris[f * 3] * 3, ib = outTris[f * 3 + 1] * 3, ic = outTris[f * 3 + 2] * 3;
      const ax = verts[ia], ay = verts[ia + 1], az = verts[ia + 2];
      const bx = verts[ib], by = verts[ib + 1], bz = verts[ib + 2];
      const cx = verts[ic], cy = verts[ic + 1], cz = verts[ic + 2];
      signedVol +=
        (ax * (by * cz - bz * cy) + ay * (bz * cx - bx * cz) + az * (bx * cy - by * cx)) / 6.0;
    }
    if (signedVol < 0) {
      flippedShells++;
      for (const f of shellFaces) {
        const tmp = outTris[f * 3 + 1];
        outTris[f * 3 + 1] = outTris[f * 3 + 2];
        outTris[f * 3 + 2] = tmp;
      }
    }
  }
  return { verts, tris: outTris, flippedFaces, flippedShells };
}

// ============================================================================
// 3D Hole Detection & Minimum-Area DP Triangulation + Harmonic Fairing
// ============================================================================

function findBoundaryLoops(tris) {
  const edges = buildEdgeMap(tris);
  // Directed half-edges on open boundary (existing face traverses u -> v)
  const nextMap = new Map();
  let boundaryEdgeCount = 0;

  for (const faces of edges.values()) {
    if (faces.length !== 1) continue;
    const f = faces[0];
    const a = tris[f * 3], b = tris[f * 3 + 1], c = tris[f * 3 + 2];
    for (const [u, v] of [[a, b], [b, c], [c, a]]) {
      if (edges.get(edgeKey(u, v))?.length === 1) {
        boundaryEdgeCount++;
        let list = nextMap.get(u);
        if (!list) {
          list = [];
          nextMap.set(u, list);
        }
        list.push({ to: v, used: false });
      }
    }
  }

  const loops = [];
  for (const [startU, outList] of nextMap.entries()) {
    for (const startEdge of outList) {
      if (startEdge.used) continue;
      const loop = [];
      let u = startU;
      let edge = startEdge;
      const visitedInLoop = new Map();
      while (edge && !edge.used) {
        edge.used = true;
        visitedInLoop.set(u, loop.length);
        loop.push(u);
        const v = edge.to;
        if (v === startU) {
          if (loop.length >= 3) loops.push(loop);
          break;
        }
        if (visitedInLoop.has(v)) {
          // Sub-loop pinched at vertex v
          const sub = loop.slice(visitedInLoop.get(v));
          if (sub.length >= 3) loops.push(sub);
          break;
        }
        const candList = nextMap.get(v);
        edge = candList ? candList.find((e) => !e.used) : null;
        u = v;
      }
    }
  }
  return { loops, boundaryEdgeCount };
}

function triangulateHoleDP(verts, qLoop) {
  // Liepa / Barequet-Sharir O(k^3) 3D minimum-area triangulation of closed 3D loop Q[0..k-1]
  const k = qLoop.length;
  if (k < 3) return [];
  if (k === 3) return [[qLoop[0], qLoop[1], qLoop[2]]];

  const dp = Array.from({ length: k }, () => new Float64Array(k));
  const split = Array.from({ length: k }, () => new Int32Array(k).fill(-1));

  const area = (i, m, j) => Math.sqrt(triAreaSq(verts, qLoop[i], qLoop[m], qLoop[j]));

  for (let len = 2; len < k; len++) {
    for (let i = 0; i + len < k; i++) {
      const j = i + len;
      let best = Infinity;
      let bestM = i + 1;
      for (let m = i + 1; m < j; m++) {
        const w = dp[i][m] + dp[m][j] + area(i, m, j);
        if (w < best) {
          best = w;
          bestM = m;
        }
      }
      dp[i][j] = best;
      split[i][j] = bestM;
    }
  }

  const out = [];
  const stack = [[0, k - 1]];
  while (stack.length > 0) {
    const [i, j] = stack.pop();
    if (j - i < 2) continue;
    const m = split[i][j];
    out.push([qLoop[i], qLoop[m], qLoop[j]]);
    if (m - i >= 2) stack.push([i, m]);
    if (j - m >= 2) stack.push([m, j]);
  }
  return out;
}

function fillMeshHoles(verts, tris, maxHoleEdges, fairIters) {
  const { loops } = findBoundaryLoops(tris);
  if (loops.length === 0) {
    return { verts, tris, holesFound: 0, holesFilled: 0, holesSkipped: 0, addedTris: 0 };
  }

  const newVerts = Array.from(verts);
  const newTris = Array.from(tris);
  let holesFilled = 0;
  let holesSkipped = 0;
  let addedTris = 0;

  for (const loop of loops) {
    const k = loop.length;
    if (k < 3 || k > maxHoleEdges) {
      holesSkipped++;
      continue;
    }
    // Reverse boundary loop so patch half-edges oppose existing mesh boundary half-edges
    const qLoop = loop.slice().reverse();

    if (k >= 6 && fairIters > 0) {
      // Insert centroid fan (or subdivided fan for smooth curvature fairing)
      let cx = 0, cy = 0, cz = 0;
      for (const v of qLoop) {
        cx += newVerts[v * 3];
        cy += newVerts[v * 3 + 1];
        cz += newVerts[v * 3 + 2];
      }
      cx /= k; cy /= k; cz /= k;
      const centerIdx = newVerts.length / 3;
      newVerts.push(cx, cy, cz);

      // Build mid-ring vertices for smoother curved blending on medium/large holes (k >= 8)
      const interiorVerts = [centerIdx];
      const patchAdj = new Map();
      const addAdj = (u, v) => {
        let s = patchAdj.get(u);
        if (!s) { s = new Set(); patchAdj.set(u, s); }
        s.add(v);
      };

      if (k >= 8 && k <= 120) {
        const ringIdx = [];
        for (let i = 0; i < k; i++) {
          const bv = qLoop[i];
          const midIdx = newVerts.length / 3;
          newVerts.push(
            0.5 * (newVerts[bv * 3] + cx),
            0.5 * (newVerts[bv * 3 + 1] + cy),
            0.5 * (newVerts[bv * 3 + 2] + cz)
          );
          ringIdx.push(midIdx);
          interiorVerts.push(midIdx);
        }
        for (let i = 0; i < k; i++) {
          const b0 = qLoop[i], b1 = qLoop[(i + 1) % k];
          const m0 = ringIdx[i], m1 = ringIdx[(i + 1) % k];
          newTris.push(b0, b1, m1);
          newTris.push(b0, m1, m0);
          newTris.push(m0, m1, centerIdx);
          addedTris += 3;
          addAdj(m0, b0); addAdj(m0, b1); addAdj(m0, m1); addAdj(m0, centerIdx);
          addAdj(m1, b0); addAdj(m1, b1); addAdj(m1, m0); addAdj(m1, centerIdx);
          addAdj(centerIdx, m0); addAdj(centerIdx, m1);
        }
      } else {
        for (let i = 0; i < k; i++) {
          const b0 = qLoop[i], b1 = qLoop[(i + 1) % k];
          newTris.push(b0, b1, centerIdx);
          addedTris++;
          addAdj(centerIdx, b0);
          addAdj(centerIdx, b1);
        }
      }

      // Harmonic Laplacian fairing on newly inserted interior patch vertices (boundary pinned)
      for (let it = 0; it < fairIters; it++) {
        const updates = [];
        for (const iv of interiorVerts) {
          const nbs = patchAdj.get(iv);
          if (!nbs || nbs.size === 0) continue;
          let sx = 0, sy = 0, sz = 0;
          for (const nb of nbs) {
            sx += newVerts[nb * 3];
            sy += newVerts[nb * 3 + 1];
            sz += newVerts[nb * 3 + 2];
          }
          updates.push([iv, sx / nbs.size, sy / nbs.size, sz / nbs.size]);
        }
        for (const [iv, nx, ny, nz] of updates) {
          newVerts[iv * 3] = nx;
          newVerts[iv * 3 + 1] = ny;
          newVerts[iv * 3 + 2] = nz;
        }
      }
      holesFilled++;
    } else if (k <= 120) {
      const patch = triangulateHoleDP(newVerts, qLoop);
      for (const [a, b, c] of patch) {
        newTris.push(a, b, c);
        addedTris++;
      }
      holesFilled++;
    } else {
      let cx = 0, cy = 0, cz = 0;
      for (const v of qLoop) {
        cx += newVerts[v * 3];
        cy += newVerts[v * 3 + 1];
        cz += newVerts[v * 3 + 2];
      }
      const centerIdx = newVerts.length / 3;
      newVerts.push(cx / k, cy / k, cz / k);
      for (let i = 0; i < k; i++) {
        newTris.push(qLoop[i], qLoop[(i + 1) % k], centerIdx);
        addedTris++;
      }
      holesFilled++;
    }
  }

  return {
    verts: Float64Array.from(newVerts),
    tris: Int32Array.from(newTris),
    holesFound: loops.length,
    holesFilled,
    holesSkipped,
    addedTris,
  };
}

// ============================================================================
// Despiking (Burr Removal) & Volume-Preserving Taubin Smoothing
// ============================================================================

function buildVertexAdjacency(vCount, tris) {
  const adj = Array.from({ length: vCount }, () => new Set());
  const edges = buildEdgeMap(tris);
  const isBoundary = new Uint8Array(vCount);
  const triCount = tris.length / 3;

  for (let f = 0; f < triCount; f++) {
    const a = tris[f * 3], b = tris[f * 3 + 1], c = tris[f * 3 + 2];
    adj[a].add(b); adj[a].add(c);
    adj[b].add(a); adj[b].add(c);
    adj[c].add(a); adj[c].add(b);
  }
  for (const faces of edges.values()) {
    if (faces.length === 1) {
      const f = faces[0];
      const a = tris[f * 3], b = tris[f * 3 + 1], c = tris[f * 3 + 2];
      for (const [u, v] of [[a, b], [b, c], [c, a]]) {
        if (edges.get(edgeKey(u, v))?.length === 1) {
          isBoundary[u] = 1;
          isBoundary[v] = 1;
        }
      }
    }
  }
  return { adj: adj.map((s) => Array.from(s)), isBoundary };
}

function median(arr) {
  if (arr.length === 0) return 0;
  const s = arr.slice().sort((a, b) => a - b);
  const mid = s.length >> 1;
  return s.length & 1 ? s[mid] : 0.5 * (s[mid - 1] + s[mid]);
}

function detectOrFixSpikes(verts, tris, sigma, applyFix) {
  if (sigma <= 0) return { verts, spikes: 0 };
  const vCount = verts.length / 3;
  if (vCount === 0) return { verts, spikes: 0 };
  const outVerts = applyFix ? verts.slice() : verts;
  const { adj, isBoundary } = buildVertexAdjacency(vCount, tris);

  let minX = Infinity, maxX = -Infinity;
  let minY = Infinity, maxY = -Infinity;
  let minZ = Infinity, maxZ = -Infinity;
  for (let i = 0; i < verts.length; i += 3) {
    const x = verts[i], y = verts[i + 1], z = verts[i + 2];
    if (x < minX) minX = x; if (x > maxX) maxX = x;
    if (y < minY) minY = y; if (y > maxY) maxY = y;
    if (z < minZ) minZ = z; if (z > maxZ) maxZ = z;
  }
  const bboxDiag = Math.hypot(maxX - minX, maxY - minY, maxZ - minZ);
  // Ignore sub-0.1% micro-displacements so tiny bevel facets on large CAD meshes are never flagged
  const minDisp = Math.max(1e-6, bboxDiag * 0.001);

  let totalSpikes = 0;
  const passes = applyFix ? 2 : 1;

  for (let pass = 0; pass < passes; pass++) {
    // Compute 1-ring centroid displacement, order-independent 1-ring radius, and min incident edge length
    const disp = new Float64Array(vCount);
    const avgCoords = new Float64Array(vCount * 3);
    const localRadius = new Float64Array(vCount);
    const minEdge = new Float64Array(vCount);

    for (let v = 0; v < vCount; v++) {
      const nbs = adj[v];
      if (nbs.length < 3) continue;
      let sx = 0, sy = 0, sz = 0;
      let me = Infinity;
      const vx = outVerts[v * 3], vy = outVerts[v * 3 + 1], vz = outVerts[v * 3 + 2];
      for (const nb of nbs) {
        const nx = outVerts[nb * 3], ny = outVerts[nb * 3 + 1], nz = outVerts[nb * 3 + 2];
        sx += nx; sy += ny; sz += nz;
        const el = Math.hypot(vx - nx, vy - ny, vz - nz);
        if (el < me) me = el;
      }
      const ax = sx / nbs.length, ay = sy / nbs.length, az = sz / nbs.length;
      avgCoords[v * 3] = ax;
      avgCoords[v * 3 + 1] = ay;
      avgCoords[v * 3 + 2] = az;
      disp[v] = Math.hypot(vx - ax, vy - ay, vz - az);
      minEdge[v] = me;
      // Order-independent 1-ring radius (median distance from neighbor to 1-ring centroid)
      const radii = new Array(nbs.length);
      for (let i = 0; i < nbs.length; i++) {
        const u = nbs[i] * 3;
        radii[i] = Math.hypot(outVerts[u] - ax, outVerts[u + 1] - ay, outVerts[u + 2] - az);
      }
      localRadius[v] = Math.max(1e-6, median(radii));
    }

    const fixes = [];
    for (let v = 0; v < vCount; v++) {
      if (isBoundary[v]) continue;
      const nbs = adj[v];
      if (nbs.length < 3) continue;
      const d = disp[v];
      if (d <= minDisp || d <= sigma * localRadius[v]) continue;
      // A true spike stands isolated from ALL neighbors; skewed CAD bevel fans hug nearby neighbors (minEdge << d)
      if (minEdge[v] < 0.6 * d) continue;
      // Verify it's an isolated outlier relative to its neighbors' displacements
      const nbDisps = nbs.map((u) => disp[u]);
      const medNbDisp = median(nbDisps);
      if (d > 2.0 * Math.max(medNbDisp, 1e-6)) {
        fixes.push(v);
      }
    }
    totalSpikes += fixes.length;
    if (!applyFix || fixes.length === 0) break;
    for (const v of fixes) {
      outVerts[v * 3] = avgCoords[v * 3];
      outVerts[v * 3 + 1] = avgCoords[v * 3 + 1];
      outVerts[v * 3 + 2] = avgCoords[v * 3 + 2];
    }
  }
  return { verts: outVerts, spikes: totalSpikes };
}

function taubinSmooth(verts, tris, iters, lambda = 0.50, mu = -0.53) {
  if (iters <= 0) return verts;
  const vCount = verts.length / 3;
  const { adj, isBoundary } = buildVertexAdjacency(vCount, tris);
  let cur = verts.slice();
  const next = new Float64Array(verts.length);

  function step(factor) {
    for (let v = 0; v < vCount; v++) {
      const i3 = v * 3;
      const nbs = adj[v];
      if (isBoundary[v] || nbs.length < 3) {
        next[i3] = cur[i3];
        next[i3 + 1] = cur[i3 + 1];
        next[i3 + 2] = cur[i3 + 2];
        continue;
      }
      let sx = 0, sy = 0, sz = 0;
      for (const nb of nbs) {
        sx += cur[nb * 3];
        sy += cur[nb * 3 + 1];
        sz += cur[nb * 3 + 2];
      }
      const inv = 1 / nbs.length;
      next[i3] = cur[i3] + factor * (sx * inv - cur[i3]);
      next[i3 + 1] = cur[i3 + 1] + factor * (sy * inv - cur[i3 + 1]);
      next[i3 + 2] = cur[i3 + 2] + factor * (sz * inv - cur[i3 + 2]);
    }
    cur.set(next);
  }

  for (let it = 0; it < iters; it++) {
    step(lambda);
    step(mu);
  }
  return cur;
}

// ============================================================================
// Mesh Diagnostics & Optional Preview Rendering
// ============================================================================

function computeMeshStats(verts, tris, despikeSigma) {
  const vCount = verts.length / 3;
  const triCount = tris.length / 3;
  const edges = buildEdgeMap(tris);
  let boundaryEdges = 0;
  let nonManifoldEdges = 0;
  for (const faces of edges.values()) {
    if (faces.length === 1) boundaryEdges++;
    else if (faces.length > 2) nonManifoldEdges++;
  }
  const { loops } = findBoundaryLoops(tris);
  const comps = labelComponents(verts, tris);
  const { spikes } = detectOrFixSpikes(verts, tris, despikeSigma, false);

  let minX = Infinity, maxX = -Infinity;
  let minY = Infinity, maxY = -Infinity;
  let minZ = Infinity, maxZ = -Infinity;
  for (let i = 0; i < verts.length; i += 3) {
    const x = verts[i], y = verts[i + 1], z = verts[i + 2];
    if (x < minX) minX = x; if (x > maxX) maxX = x;
    if (y < minY) minY = y; if (y > maxY) maxY = y;
    if (z < minZ) minZ = z; if (z > maxZ) maxZ = z;
  }

  let signedVol = 0;
  for (let f = 0; f < triCount; f++) {
    const ia = tris[f * 3] * 3, ib = tris[f * 3 + 1] * 3, ic = tris[f * 3 + 2] * 3;
    const ax = verts[ia], ay = verts[ia + 1], az = verts[ia + 2];
    const bx = verts[ib], by = verts[ib + 1], bz = verts[ib + 2];
    const cx = verts[ic], cy = verts[ic + 1], cz = verts[ic + 2];
    signedVol +=
      (ax * (by * cz - bz * cy) + ay * (bz * cx - bx * cz) + az * (bx * cy - by * cx)) / 6.0;
  }

  const holeSummaries = loops.map((l) => {
    let perim = 0;
    for (let i = 0; i < l.length; i++) {
      const u = l[i], v = l[(i + 1) % l.length];
      perim += Math.hypot(
        verts[u * 3] - verts[v * 3],
        verts[u * 3 + 1] - verts[v * 3 + 1],
        verts[u * 3 + 2] - verts[v * 3 + 2]
      );
    }
    return { edges: l.length, approx_diameter: Number((perim / Math.PI).toFixed(2)) };
  });

  const watertight = boundaryEdges === 0 && nonManifoldEdges === 0 && triCount > 0 && signedVol > 0;
  return {
    verts: vCount,
    tris: triCount,
    components: comps.count,
    component_faces: comps.compSizes.slice().sort((a, b) => b - a).slice(0, 10),
    boundary_edges: boundaryEdges,
    non_manifold_edges: nonManifoldEdges,
    holes: loops.length,
    hole_details: holeSummaries.slice(0, 12),
    spikes_detected: spikes,
    watertight,
    signed_volume: Number(signedVol.toFixed(3)),
    bbox_min: [Number(minX.toFixed(2)), Number(minY.toFixed(2)), Number(minZ.toFixed(2))],
    bbox_max: [Number(maxX.toFixed(2)), Number(maxY.toFixed(2)), Number(maxZ.toFixed(2))],
    size: [Number((maxX - minX).toFixed(2)), Number((maxY - minY).toFixed(2)), Number((maxZ - minZ).toFixed(2))],
  };
}

function formatStatsLine(prefix, s) {
  const wt = s.watertight ? "ok" : "OPEN";
  return (
    `${prefix} V=${s.verts} F=${s.tris} comps=${s.components} holes=${s.holes} ` +
    `NM=${s.non_manifold_edges} B=${s.boundary_edges} spikes=${s.spikes_detected} ` +
    `WT=${wt} vol=${s.signed_volume} size=[${s.size.join(",")}] z=[${s.bbox_min[2]}..${s.bbox_max[2]}]`
  );
}

async function renderMeshPreview(stlBytes, renderPath, size, view) {
  let mod;
  try {
    mod = await import("sculta-3d");
  } catch {
    throw new Error("--render requires `sculta-3d` installed via `npm install`");
  }
  const engine = await mod.loadSculta();
  const session = engine.createSession();
  try {
    session.insertAsset("scan.stl", new Uint8Array(stlBytes.buffer, stlBytes.byteOffset, stlBytes.byteLength));
    session.eval(
      `scan = load("scan.stl") | mat("scan", color=(0.74, 0.77, 0.82), metallic=0.15, roughness=0.45)`,
      { strict: false }
    );
    const pngBytes = session.exportViewPngBytes({ part: "scan", size, view, scene: false });
    const dir = dirname(renderPath);
    if (dir && dir !== ".") await mkdir(dir, { recursive: true });
    await writeFile(renderPath, pngBytes);
  } finally {
    session.free();
  }
}

// ============================================================================
// CLI Entrypoint
// ============================================================================

async function main() {
  const args = process.argv.slice(2);
  if (args.length === 0 || args[0] === "-h" || args[0] === "--help" || args[0] === "help") {
    printHelp();
    return;
  }
  const cmd = args[0];
  if (cmd === "version" || cmd === "--version" || cmd === "-V") {
    process.stdout.write(`mesh-repair ${PKG.version}\n`);
    return;
  }
  if (cmd !== "inspect" && cmd !== "repair") {
    throw new UsageError(`unknown subcommand '${cmd}' (use 'inspect' or 'repair')`);
  }

  const opts = {
    input: null,
    out: null,
    weld: 1e-4,
    keepLargest: false,
    minComponentPct: 1.0,
    fillHoles: true,
    maxHoleEdges: 500,
    fairHoles: 4,
    despike: 1.6,
    smooth: 0,
    alignZ0: false,
    fixWinding: true,
    render: null,
    view: "quad",
    size: 512,
    asJson: false,
  };

  function needVal(i, flag) {
    if (i + 1 >= args.length) throw new UsageError(`${flag} requires a value`);
    return args[i + 1];
  }
  function needNum(i, flag, min = 0) {
    const raw = needVal(i, flag);
    const v = Number(raw);
    if (!Number.isFinite(v) || v < min) throw new UsageError(`invalid value '${raw}' for ${flag}`);
    return v;
  }

  for (let i = 1; i < args.length; i++) {
    const a = args[i];
    if (a === "--out" || a === "-o") opts.out = needVal(i++, a);
    else if (a === "--weld") opts.weld = needNum(i++, a, 1e-8);
    else if (a === "--keep-largest") opts.keepLargest = true;
    else if (a === "--min-component-pct") opts.minComponentPct = needNum(i++, a, 0);
    else if (a === "--fill-holes") opts.fillHoles = true;
    else if (a === "--no-fill-holes") opts.fillHoles = false;
    else if (a === "--max-hole-edges") opts.maxHoleEdges = Math.round(needNum(i++, a, 3));
    else if (a === "--fair-holes") opts.fairHoles = Math.round(needNum(i++, a, 0));
    else if (a === "--despike") opts.despike = needNum(i++, a, 0);
    else if (a === "--smooth") opts.smooth = Math.round(needNum(i++, a, 0));
    else if (a === "--align-z0") opts.alignZ0 = true;
    else if (a === "--no-fix-winding") opts.fixWinding = false;
    else if (a === "--render") opts.render = needVal(i++, a);
    else if (a === "--view") opts.view = needVal(i++, a);
    else if (a === "--size") opts.size = Math.round(needNum(i++, a, 64));
    else if (a === "--json") opts.asJson = true;
    else if (a.startsWith("-")) throw new UsageError(`unknown flag '${a}'`);
    else if (!opts.input) opts.input = a;
    else throw new UsageError(`unexpected extra argument '${a}'`);
  }

  if (!opts.input) throw new UsageError("missing input mesh path (.stl or .obj)");
  if (cmd === "repair" && !opts.out) throw new UsageError("'repair' requires '--out <path.stl|path.obj>'");

  const t0 = performance.now();
  const loaded = await loadMeshFile(opts.input);
  if (loaded.triCount === 0) throw new Error(`input mesh contains 0 triangles: ${opts.input}`);

  let mesh = weldRawTriangles(loaded.rawVerts, loaded.triCount, Math.min(opts.weld, 1e-4));
  const before = computeMeshStats(mesh.verts, mesh.tris, opts.despike);

  if (cmd === "inspect") {
    if (opts.render) {
      const stlBuf = encodeBinaryStl(mesh.verts, mesh.tris);
      await renderMeshPreview(stlBuf, opts.render, opts.size, opts.view);
    }
    const elapsed = Number((performance.now() - t0).toFixed(1));
    if (opts.asJson) {
      process.stdout.write(JSON.stringify({ ok: true, format: loaded.format, elapsed_ms: elapsed, stats: before }) + "\n");
    } else {
      process.stdout.write(`INSPECT [${elapsed}ms] '${opts.input}' (${loaded.format})\n`);
      process.stdout.write(formatStatsLine("  mesh:", before) + "\n");
      if (before.hole_details.length > 0) {
        const desc = before.hole_details.map((h, idx) => `#${idx + 1}(edges=${h.edges}, dia~${h.approx_diameter})`).join(", ");
        process.stdout.write(`  holes: ${desc}\n`);
      }
      if (before.components > 1) {
        process.stdout.write(`  components(faces): [${before.component_faces.join(", ")}]\n`);
      }
      if (!before.watertight || before.spikes_detected > 0 || before.components > 1) {
        process.stdout.write(
          `  suggest: node bin/mesh-repair.mjs repair "${opts.input}" --out repaired.stl` +
            `${before.components > 1 ? " --keep-largest" : ""}` +
            `${before.holes > 0 ? " --fill-holes" : ""}` +
            `${before.spikes_detected > 0 ? ` --despike ${opts.despike}` : ""}\n`
        );
      }
    }
    return;
  }

  // === REPAIR PIPELINE ===
  const actions = {};
  if (opts.weld > 1e-4) {
    const w = weldBoundaryCracks(mesh.verts, mesh.tris, opts.weld);
    mesh = { verts: w.verts, tris: w.tris };
    actions.boundary_verts_welded = w.welded;
  }

  const cleaned = cleanDegenerateAndDuplicateFaces(mesh.verts, mesh.tris);
  mesh = { verts: cleaned.verts, tris: cleaned.tris };
  actions.removed_degenerate = cleaned.removedDegenerate;
  actions.removed_duplicate = cleaned.removedDuplicate;

  if (opts.keepLargest || opts.minComponentPct > 0) {
    const filt = filterFloatingComponents(mesh.verts, mesh.tris, opts.keepLargest, opts.minComponentPct);
    mesh = { verts: filt.verts, tris: filt.tris };
    actions.removed_components = filt.removedComponents;
    actions.removed_debris_faces = filt.removedFaces;
  }

  const nm = fixNonManifoldEdges(mesh.verts, mesh.tris);
  mesh = { verts: nm.verts, tris: nm.tris };
  actions.dropped_nonmanifold_faces = nm.droppedNonManifoldFaces;

  if (opts.fixWinding) {
    const wnd = fixWindingAndOutward(mesh.verts, mesh.tris);
    mesh = { verts: wnd.verts, tris: wnd.tris };
    actions.flipped_faces = wnd.flippedFaces;
    actions.flipped_shells = wnd.flippedShells;
  }

  if (opts.despike > 0) {
    const sp = detectOrFixSpikes(mesh.verts, mesh.tris, opts.despike, true);
    mesh = { verts: sp.verts, tris: mesh.tris };
    actions.spikes_removed = sp.spikes;
  }

  if (opts.fillHoles) {
    let totalFilled = 0, totalSkipped = 0, totalPatchTris = 0;
    for (let pass = 0; pass < 4; pass++) {
      const hf = fillMeshHoles(mesh.verts, mesh.tris, opts.maxHoleEdges, opts.fairHoles);
      mesh = { verts: hf.verts, tris: hf.tris };
      totalFilled += hf.holesFilled;
      totalSkipped = hf.holesSkipped;
      totalPatchTris += hf.addedTris;
      if (hf.holesFilled === 0) break;
      const cl = cleanDegenerateAndDuplicateFaces(mesh.verts, mesh.tris);
      mesh = { verts: cl.verts, tris: cl.tris };
      const nm2 = fixNonManifoldEdges(mesh.verts, mesh.tris);
      mesh = { verts: nm2.verts, tris: nm2.tris };
    }
    actions.holes_filled = totalFilled;
    actions.holes_skipped = totalSkipped;
    actions.hole_patch_tris = totalPatchTris;

    // Re-run despike after hole filling to catch spikes that sat on former open-hole boundaries
    if (totalFilled > 0 && opts.despike > 0) {
      const sp2 = detectOrFixSpikes(mesh.verts, mesh.tris, opts.despike, true);
      mesh = { verts: sp2.verts, tris: mesh.tris };
      actions.spikes_removed = (actions.spikes_removed || 0) + sp2.spikes;
    }
  }

  if (opts.smooth > 0) {
    mesh = { verts: taubinSmooth(mesh.verts, mesh.tris, opts.smooth), tris: mesh.tris };
    actions.taubin_smooth_iters = opts.smooth;
  }

  // Final cleanup & outward winding pass after hole filling
  const finalClean = cleanDegenerateAndDuplicateFaces(mesh.verts, mesh.tris);
  mesh = { verts: finalClean.verts, tris: finalClean.tris };
  if (opts.fixWinding) {
    const finalWnd = fixWindingAndOutward(mesh.verts, mesh.tris);
    mesh = { verts: finalWnd.verts, tris: finalWnd.tris };
  }

  if (opts.alignZ0 && mesh.verts.length > 0) {
    let minZ = Infinity;
    for (let i = 2; i < mesh.verts.length; i += 3) {
      if (mesh.verts[i] < minZ) minZ = mesh.verts[i];
    }
    if (Number.isFinite(minZ) && Math.abs(minZ) > 1e-9) {
      const shifted = mesh.verts.slice();
      for (let i = 2; i < shifted.length; i += 3) shifted[i] -= minZ;
      mesh = { verts: shifted, tris: mesh.tris };
      actions.z_shift = Number((-minZ).toFixed(4));
    }
  }

  const after = computeMeshStats(mesh.verts, mesh.tris, opts.despike);
  const outExt = extname(opts.out).toLowerCase();
  const outDir = dirname(opts.out);
  if (outDir && outDir !== ".") await mkdir(outDir, { recursive: true });

  const stlBytes = encodeBinaryStl(mesh.verts, mesh.tris);
  if (outExt === ".obj") {
    await writeFile(opts.out, encodeObj(mesh.verts, mesh.tris), "utf-8");
  } else {
    await writeFile(opts.out, stlBytes);
  }

  if (opts.render) {
    await renderMeshPreview(stlBytes, opts.render, opts.size, opts.view);
  }

  const elapsed = Number((performance.now() - t0).toFixed(1));
  if (opts.asJson) {
    process.stdout.write(
      JSON.stringify({ ok: true, out: opts.out, elapsed_ms: elapsed, actions, before, after }) + "\n"
    );
  } else {
    process.stdout.write(`REPAIR OK [${elapsed}ms] -> '${opts.out}'\n`);
    process.stdout.write(formatStatsLine("  before:", before) + "\n");
    process.stdout.write(formatStatsLine("  after: ", after) + "\n");
    const summaryParts = [];
    if (actions.removed_components) summaryParts.push(`debris_islands=-${actions.removed_components}`);
    if (actions.removed_degenerate || actions.removed_duplicate) {
      summaryParts.push(`bad_faces=-${(actions.removed_degenerate || 0) + (actions.removed_duplicate || 0)}`);
    }
    if (actions.dropped_nonmanifold_faces) summaryParts.push(`nm_faces=-${actions.dropped_nonmanifold_faces}`);
    if (actions.spikes_removed) summaryParts.push(`spikes_fixed=${actions.spikes_removed}`);
    if (actions.holes_filled) summaryParts.push(`holes_filled=${actions.holes_filled}`);
    if (actions.taubin_smooth_iters) summaryParts.push(`taubin_iters=${actions.taubin_smooth_iters}`);
    if (actions.z_shift) summaryParts.push(`z_shift=${actions.z_shift > 0 ? "+" : ""}${actions.z_shift}`);
    if (summaryParts.length > 0) {
      process.stdout.write(`  fixes:  ${summaryParts.join(", ")}\n`);
    }
    if (!opts.alignZ0 && Math.abs(after.bbox_min[2]) > 0.05) {
      process.stdout.write(
        `  note:   bbox z_min=${after.bbox_min[2]} (pass --align-z0 or pipe '| align_z0(0)' in .sculta to seat on z=0)\n`
      );
    }
    if (!after.watertight) {
      process.stdout.write(
        `  WARN: mesh is still OPEN (holes=${after.holes}, NM=${after.non_manifold_edges}, B=${after.boundary_edges}). ` +
          `Try larger --weld / --max-hole-edges, or use MeshLab/Blender Voxel Remesh for heavily shattered scans.\n`
      );
    }
  }
}

main().catch((err) => {
  process.stderr.write(`ERR: ${err instanceof Error ? err.message : String(err)}\n`);
  process.exitCode = err instanceof UsageError ? 2 : 1;
});
