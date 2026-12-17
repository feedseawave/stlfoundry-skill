# Group B Round 2 renderer: matplotlib 4-view plot
import numpy as np, struct, os, glob
import matplotlib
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
            f.read(12)
            pts = [np.array(struct.unpack("<3f", f.read(12))) for _ in range(3)]
            f.read(2)
            tris.append(pts)
    return tris

colors = {
    "hull": (0.24, 0.27, 0.31), "sail": (0.62, 0.64, 0.68), "hump": (0.40, 0.43, 0.48),
    "rudder": (0.55, 0.57, 0.61), "planeL": (0.55, 0.57, 0.61), "planeR": (0.55, 0.57, 0.61),
    "prop": (0.80, 0.66, 0.30), "hub": (0.70, 0.58, 0.26),
}
fig = plt.figure(figsize=(10, 10), dpi=96)
views = [("F", 0, 0), ("R", 0, 90), ("T", 90, 0), ("ISO", 25, -55)]
for k, (label, elev, azim) in enumerate(views, 1):
    ax = fig.add_subplot(2, 2, k, projection="3d")
    for name, path in sorted([(os.path.splitext(os.path.basename(p))[0], p)
                              for p in glob.glob(os.path.join(D, "*.stl"))]):
        pc = Poly3DCollection(read_stl(path), facecolors=colors.get(name, (0.7,0.7,0.7)),
                              edgecolors="none")
        ax.add_collection3d(pc)
    ax.set_xlim(-160, 160); ax.set_ylim(-18, 18); ax.set_zlim(-18, 24)
    ax.set_box_aspect((320, 36, 42))
    ax.view_init(elev=elev, azim=azim)
    ax.set_axis_off()
    ax.set_title(label, fontsize=12)
plt.tight_layout()
out = os.path.join(D, "sub_b.png")
plt.savefig(out, bbox_inches="tight", facecolor="white")
print("saved", out)
