#!/usr/bin/env python
"""verify_stl.py -- independent STL verification used for both B and A groups.

Usage: python verify_stl.py <file1.stl> [file2.stl ...]
Reads the STL from disk, merges coincident vertices (5 decimals), and reports:
watertightness (every edge shared by exactly 2 faces, opposite orientations, 1 component,
no degenerate faces), Euler characteristic / genus, bbox, volume, area, and cross-section
loop counts at a few heights (chosen to avoid mesh vertex layers).
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import geomlib as G


def check(path):
    p = Path(path)
    name = p.name.lower()
    if "bracket" in name:
        zs = [3.0, 0.2, 5.8]
    elif "vase" in name:
        zs = [0.9, 2.3, 2.7, 60.0, 119.5]
    else:
        zs = []
    rep = G.verify_stl_file(str(p), slice_z_list=zs)
    out = dict(
        file=str(p), bytes=p.stat().st_size,
        triangles=rep["raw_triangles"], V=rep["V"], E=rep["E"], F=rep["F"],
        degenerate_faces=rep["degenerate_faces"],
        open_or_nonmanifold_edges=rep["open_or_nonmanifold_edges"],
        inconsistent_directed_edges=rep["inconsistent_directed_edges"],
        edge_incidence_counts=rep["edge_incidence_counts"],
        components=rep["components"], watertight=rep["watertight"],
        euler_characteristic=rep["euler_characteristic"], genus=rep["genus"],
        volume=round(rep["volume"], 3), area=round(rep["area"], 3),
        bbox_min=[round(x, 4) for x in rep["bbox_min"]],
        bbox_max=[round(x, 4) for x in rep["bbox_max"]],
        bbox_size=[round(x, 4) for x in rep["bbox_size"]],
        slices=[dict(z=s["z"], loops=s["loops"], segments=s["segments"]) for s in rep["slices"]],
    )
    return out


if __name__ == "__main__":
    res = [check(p) for p in sys.argv[1:]]
    print(json.dumps(res, indent=2))
