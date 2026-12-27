# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""The human body: MakeHuman's CC0 mesh, shaped, scaled to 1.80 m, z up, facing -y. Returns points, faces, uvs, bone weights and joints."""
import json, numpy as np
from where import WORK
H = WORK / "human"

def body():
    V, UV, F, FU, group = [], [], [], [], ""
    eyes = []
    for line in open(H / "base.obj"):
        p = line.split()
        if not p: continue
        if p[0] == "v": V.append([float(x) for x in p[1:4]])
        elif p[0] == "vt": UV.append([float(x) for x in p[1:3]])
        elif p[0] == "g": group = p[1]
        elif p[0] == "f":
            c = [q.split("/") for q in p[1:]]
            if group == "body": F.append([int(q[0]) - 1 for q in c]); FU.append([int(q[1]) - 1 for q in c])
            elif group in ("helper-l-eye", "helper-r-eye"): eyes.append([int(q[0]) - 1 for q in c])
    V = np.array(V); UV = np.array(UV)
    mix = {"caucasian-male-young": .24, "asian-male-young": .24, "african-male-young": .24, "caucasian-female-young": .09, "asian-female-young": .1, "african-female-young": .09,
           "universal-male-young-averagemuscle-averageweight": .45, "universal-male-young-averagemuscle-minweight": .3, "universal-male-young-maxmuscle-minweight": .2, "male-young-averagemuscle-averageweight-idealproportions": .8, "male-young-averagemuscle-averageweight-maxheight": .12}
    for name, k in mix.items():
        for line in open(H / "t" / f"{name}.target"):
            if line[0] in "#\n": continue
            i, x, y, z = line.split(); V[int(i)] += k * np.array([float(x), float(y), float(z)])
    sk, wt = json.load(open(H / "default.mhskel")), json.load(open(H / "default_weights.mhw"))["weights"]
    joint = {k: V[v].mean(0) for k, v in sk["joints"].items()}
    used = np.unique(np.concatenate([np.array(f) for f in F])); lo, hi = V[used, 1].min(), V[used, 1].max(); s = 1.80 / (hi - lo)
    turn = lambda p: np.stack([p[..., 0] * s, -p[..., 2] * s, (p[..., 1] - lo) * s], -1)
    V = turn(V); joint = {k: turn(v) for k, v in joint.items()}
    bones = {n: (joint[b["head"]], joint[b["tail"]], b["parent"]) for n, b in sk["bones"].items()}
    return V, UV, F, FU, wt, bones, eyes

if __name__ == "__main__":
    V, UV, F, FU, wt, bones, eyes = body(); print(len(F), "faces", len(eyes), "eye faces")
    for n in ("root", "spine05", "spine03", "spine01", "neck01", "head", "clavicle.L", "upperarm01.L", "lowerarm01.L", "wrist.L", "finger3-1.L", "finger3-3.L", "upperleg01.L", "lowerleg01.L", "foot.L", "toe1-1.L", "eye.L"): print(f"{n:14}", np.round(bones[n][0], 3), np.round(bones[n][1], 3))
