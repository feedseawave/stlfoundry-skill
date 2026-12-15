# Group B renderer: matplotlib 4-view assembly preview
import glob
import os
import struct
import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from mpl_toolkits.mplot3d.art3d import Poly3DCollection

D = os.path.dirname(os.path.abspath(__file__))


def read_stl(path):
    tris = []
    with open(path, "rb") as f:
        f.read(80)
        n = struct.unpack("<I", f.read(4))[0]
        for _ in range(n):
            f.read(12)  # normal
            pts = [np.array(struct.unpack("<3f", f.read(12))) for _ in range(3)]
            f.read(2)
            tris.append(pts)
    return tris


colors = {
    "hull": (0.42, 0.46, 0.52),
    "island": (0.66, 0.68, 0.72),
    "mast": (0.30, 0.32, 0.36),
    "radar": (0.86, 0.88, 0.92),
    "cat1": (0.88, 0.86, 0.80),
    "cat2": (0.88, 0.86, 0.80),
    "cat3": (0.88, 0.86, 0.80),
    "cat4": (0.88, 0.86, 0.80),
    "elev1": (0.55, 0.58, 0.62),
    "elev2": (0.55, 0.58, 0.62),
    "elev3": (0.55, 0.58, 0.62),
    "plane1": (0.47, 0.51, 0.44),
    "plane2": (0.47, 0.51, 0.44),
    "plane3": (0.47, 0.51, 0.44),
}

fig = plt.figure(figsize=(10, 10), dpi=96)
views = [("F", 0, 0), ("R", 0, 90), ("T", 90, 0), ("ISO", 25, -55)]
for k, (label, elev, azim) in enumerate(views, 1):
    ax = fig.add_subplot(2, 2, k, projection="3d")
    for name, path in sorted(
        [(os.path.splitext(os.path.basename(p))[0], p) for p in glob.glob(os.path.join(D, "*.stl"))]
    ):
        tris = read_stl(path)
        pc = Poly3DCollection(
            tris,
            facecolors=colors.get(name, (0.7, 0.7, 0.7)),
            edgecolors="none",
            linewidths=0,
        )
        ax.add_collection3d(pc)
    ax.set_xlim(-160, 160)
    ax.set_ylim(-45, 45)
    ax.set_zlim(-2, 34)
    ax.set_box_aspect((320, 90, 36))
    ax.view_init(elev=elev, azim=azim)
    ax.set_axis_off()
    ax.set_title(label, fontsize=12)

plt.tight_layout()
out = os.path.join(D, "carrier_b.png")
plt.savefig(out, bbox_inches="tight", facecolor="white")
print("saved", out)
