# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Turns the body into the robot: rigid plates with even gaps over a dark mechanical body. Saves robot.npz (dense mesh) for baking and previews."""
import sys, numpy as np, bpy
from body import body
GAP, EDGE, UP_, DOWN = .0042, .0036, .0034, -.0062      # half a gap, rounding, how far plates stand out, how far the dark body lies back (metres)
UNDER, SHELL, PAINT, LIGHT, GLASS = 0, 1, 2, 3, 4
V, UV, F, FU, wt, bones, eyes = body()
nb = 13380
used = np.unique(np.concatenate([np.array(f) for f in F])); remap = -np.ones(len(V), int); remap[used] = np.arange(len(used)); P = V[used]

# ---- 28 bones out of 163
SIDE = {"clav": ["clavicle", "shoulder01"], "arm": ["upperarm01", "upperarm02"], "fore": ["lowerarm01", "lowerarm02"], "hand": ["wrist", "metacarpal1", "metacarpal2", "metacarpal3", "metacarpal4"], "thumb": ["finger1-1"], "thumb2": ["finger1-2", "finger1-3"],
        "fing": [f"finger{i}-1" for i in "2345"], "fing2": [f"finger{i}-{j}" for i in "2345" for j in "23"], "thigh": ["upperleg01", "upperleg02"], "shin": ["lowerleg01", "lowerleg02"], "foot": ["foot"], "toe": [f"toe{i}-{j}" for i in "12345" for j in "123"]}
MID = {"hips": ["root", "pelvis.L", "pelvis.R", "spine05"], "waist": ["spine04", "spine03"], "chest": ["spine02", "spine01", "breast.L", "breast.R"], "neck": ["neck01", "neck02", "neck03"]}
NAMES = ["hips", "waist", "chest", "neck", "head"] + [f"{b}.{s}" for s in "LR" for b in SIDE]
owner = {b: n for n, l in MID.items() for b in l} | {f"{b}.{s}": f"{n}.{s}" for s in "LR" for n, l in SIDE.items() for b in l}
W = np.zeros((len(V), len(NAMES)))
for b, pairs in wt.items():
    n = owner.get(b, "head")
    for i, w in pairs: W[int(i), NAMES.index(n)] += w
W = W[used]; W /= np.maximum(W.sum(1, keepdims=True), 1e-9)

# ---- ears melt into the skull, the face calms down
nbr = [set() for _ in used]
for f in F:
    g = remap[np.array(f)]
    for a, b in zip(g, np.roll(g, 1)): nbr[a].add(b); nbr[b].add(a)
ear = np.where((np.abs(P[:, 0]) > .058) & (P[:, 2] > 1.635) & (P[:, 2] < 1.745) & (P[:, 1] > -.075) & (P[:, 1] < .02))[0]
def melt(ids, times, k=1.):
    L = [np.fromiter(nbr[i], int) for i in ids]
    for _ in range(times):
        new = np.array([P[l].mean(0) for l in L]); P[ids] += k * (new - P[ids])
melt(ear, 400)
hd = np.where((P[:, 2] > 1.585) & (W[:, NAMES.index("head")] > .5))[0]
eyeL, eyeR = bones["eye.L"][0], bones["eye.R"][0]
near_eye = np.minimum(np.linalg.norm(P[hd] - eyeL, axis=1), np.linalg.norm(P[hd] - eyeR, axis=1))
melt(hd[near_eye > .034], 2, .4); mouth = hd[(np.abs(P[hd, 0]) < .034) & (P[hd, 2] < 1.655) & (P[hd, 1] < -.10)]; melt(mouth, 2, .3)

# ---- three times finer
me = bpy.data.meshes.new("body"); me.from_pydata(P.tolist(), [], [remap[np.array(f)].tolist() for f in F]); uvl = me.uv_layers.new(name="uv"); uvl.data.foreach_set("uv", UV[np.concatenate([np.array(f) for f in FU])].ravel())
for i, n in enumerate(NAMES): me.attributes.new(f"w{i}", "FLOAT", "POINT").data.foreach_set("value", W[:, i])
for i in "2345": me.attributes.new(f"f{i}", "FLOAT", "POINT").data.foreach_set("value", np.array([0.] * len(used)))
for i in "2345":
    a = np.zeros(len(V))
    for b, pairs in wt.items():
        if b.startswith(f"finger{i}"):
            for v, w in pairs: a[int(v)] += w
    me.attributes[f"f{i}"].data.foreach_set("value", a[used])
ob = bpy.data.objects.new("body", me); bpy.context.scene.collection.objects.link(ob); m = ob.modifiers.new("s", "SUBSURF"); LEVEL = int(sys.argv[1]) if len(sys.argv) > 1 else 3; m.levels = m.render_levels = LEVEL
ev = ob.evaluated_get(bpy.context.evaluated_depsgraph_get()); M = ev.to_mesh(); n = len(M.vertices)
get = lambda c, k, d, t=np.float32: (lambda a: (c.foreach_get(k, a), a)[1])(np.zeros(len(c) * d, t)).reshape(-1, d) if d > 1 else (lambda a: (c.foreach_get(k, a), a)[1])(np.zeros(len(c), t))
X, N = get(M.vertices, "co", 3).astype(float), get(M.vertices, "normal", 3).astype(float); quads = get(M.loops, "vertex_index", 1, np.int32).reshape(-1, 4); uv = get(M.uv_layers[0].data, "uv", 2)
WW = np.stack([get(M.attributes[f"w{i}"].data, "value", 1) for i in range(len(NAMES))], 1); fg = np.stack([get(M.attributes[f"f{i}"].data, "value", 1) for i in "2345"], 1)
print("dense mesh", n, len(quads))

# ---- plates: d is the distance to the nearest edge of its plate, above zero inside
x, y, z = X.T; ax = np.abs(x); part = WW.argmax(1); isin = lambda *k: np.isin(part, [i for i, q in enumerate(NAMES) if q.split(".")[0] in k])
d = np.full(n, -1.); kind = np.zeros(n, np.int8); rigid = -np.ones(n, np.int16)
def plate(where, dist, k, bone):
    better = where & (dist > np.maximum(d, -.02)); d[better] = dist[better]; kind[better & (dist > 0)] = k
    b = bone if isinstance(bone, np.ndarray) else np.full(n, -1)
    if isinstance(bone, str):
        if bone in NAMES: b[:] = NAMES.index(bone)
        else: b = np.where(x > 0, NAMES.index(bone + ".L"), NAMES.index(bone + ".R"))
    rigid[better & (dist > 0)] = b[better & (dist > 0)]
def lo_(*a):
    m = a[0]
    for b in a[1:]: m = np.minimum(m, b)
    return m
J = lambda b, e=0: np.array(bones[b + ".L"][e]) if b + ".L" in bones else np.array(bones[b][e])
PX = np.stack([ax, y, z], 1); NX = np.stack([N[:, 0] * np.sign(x), N[:, 1], N[:, 2]], 1)      # everything on one side, mirrored
def limb(a, b, ref):
    """t metres along a to b, and the angle around it from `ref`, with the radius."""
    k = b - a; L = np.linalg.norm(k); k = k / L; r = ref - k * (ref @ k); r /= np.linalg.norm(r); s = np.cross(k, r); q = PX - a; t = q @ k; v = q - t[:, None] * k; rad = np.linalg.norm(v, axis=1); return t, np.arctan2(v @ s, v @ r), rad, L
band = lambda t, a, b: np.minimum(t - a, b - t)
FRONT, OUT = np.array([0, -1., 0]), np.array([1., 0, 0])
sh, el, wr, hip, kn, an = J("upperarm01"), J("lowerarm01"), J("wrist"), J("upperleg01"), J("lowerleg01"), J("foot")

torso = isin("hips", "waist", "chest", "clav"); th = np.arctan2(x, -(y - .012)); at_ = np.abs(th); R = np.hypot(x, y - .012)
lens = np.array([0, 1.352]); toLens = np.hypot(x, z - lens[1]); toSh = np.linalg.norm(PX - sh, axis=1); toNeck = np.hypot(x, y + .012)
# breast plates, with a channel for the camera
low = 1.238 + .30 * np.maximum(ax - .02, 0) ** 1.35 - .012 * np.cos(np.minimum(ax / .05, 1) * np.pi)
plate((torso | isin("arm")) & (at_ < 1.7), lo_(z - low, 1.512 - .55 * np.maximum(ax - .06, 0) - z, (1.22 - at_) * R, toSh - .094, toNeck - .068, ax - .0075, toLens - .041), SHELL, "chest")
# shoulder blades, with a channel for the spine
plate(torso & (at_ > 1.7), lo_(z - 1.205 - .25 * ax, 1.515 - .35 * ax - z, (at_ - 1.78) * R, toSh - .096, toNeck - .07, ax - .0125), SHELL, "chest")
# belly and back: three narrow bands each
for k, (a, b, bone) in enumerate(((1.158, 1.222, "waist"), (1.098, 1.150, "waist"), (1.040, 1.090, "hips"))):
    c = z - .20 * np.maximum(ax - .012, 0) + .9 * x * x; plate(torso & (at_ < 1.5), lo_(band(c, a, b), (.84 - .10 * k - at_) * R, ax - .0075), SHELL, bone); plate(torso & (at_ > 1.7), lo_(band(z, a + .004, b - .001), (at_ - 2.42) * R, ax - .0125), SHELL, bone)
# hips
crease = (z - (.880 + .98 * np.maximum(ax - .018, 0))) * .75; plate(torso & (at_ < 1.75), lo_(crease, 1.024 + .20 * np.maximum(ax - .012, 0) - z, (1.0 - at_) * R, ax - .0075), SHELL, "hips")
plate(torso | isin("thigh"), lo_(band(z + .12 * np.maximum(at_ - 1.5, 0) * .2, .958, 1.022), np.minimum(at_ - 1.12, 1.86 - at_) * R), PAINT, "hips"); plate(torso, lo_(z - .872 - .1 * ax, 1.034 - z, (at_ - 2.08) * R, ax - .0125), SHELL, "hips")
# arms
t, f, r, L = limb(sh, el, OUT + np.array([0, 0, .55])); arm = isin("arm", "clav", "chest") & (ax > .07); cap = np.linalg.norm(PX - (sh + np.array([.012, .0, .012])), axis=1)
plate(arm, lo_(.088 - np.maximum(t, 0) * 1.0, (1.75 - np.abs(f)) * np.minimum(r, .06), .118 - cap, toNeck - .115), PAINT, "arm")
plate(isin("arm"), lo_(band(t + .010 * np.cos(f), .104, L - .036), (2.95 - np.abs(f)) * r), SHELL, "arm")
t, f, r, L = limb(el, wr, OUT); fore = isin("fore"); plate(fore, lo_(band(t - .012 * np.cos(f), .040, L - .040), np.abs(np.abs(f) - 1.62) * r - .0), SHELL, "fore"); plate(isin("fore", "hand"), band(t, L - .031, L - .012), PAINT, "fore")
# hands: the back of the hand and each finger bone
k3 = J("finger3-1"); t, f, r, L = limb(wr, k3, FRONT); hx = k3 - wr; hx /= np.linalg.norm(hx); across = J("finger2-1") - J("finger5-1"); dorsal = np.cross(hx, across); dorsal /= np.linalg.norm(dorsal); dorsal *= np.sign(dorsal @ (np.array([.5, 0, .6])))
facing = NX @ dorsal; hand = isin("hand"); side = (PX - wr) @ (across / np.linalg.norm(across)); plate(hand, lo_(band(t, .014, L - .010), (facing - .30) * .03), SHELL, "hand")
for i in range(4):
    own = fg.argmax(1) == i
    for j, bone in (("1", "fing"), ("2", "fing2"), ("3", "fing2")):
        a, b = J(f"finger{i + 2}-{j}"), J(f"finger{i + 2}-{j}", 1); t, f, r, L = limb(a, b, dorsal); plate(isin("fing", "fing2") & own, lo_(band(t, .0045 if j != "1" else .009, L - .0035 + (.02 if j == "3" else 0)), (facing + .05) * .014) * 1.7, SHELL, bone)
for j, bone in (("1", "thumb"), ("2", "thumb2"), ("3", "thumb2")):
    a, b = J(f"finger1-{j}"), J(f"finger1-{j}", 1); t, f, r, L = limb(a, b, OUT); plate(isin("thumb", "thumb2"), lo_(band(t, .006, L - .004 + (.02 if j == "3" else 0)), (NX @ np.array([.62, -.5, .6]) + .1) * .014) * 1.6, SHELL, bone)
# legs
t, f, r, L = limb(hip, kn, OUT); leg = isin("thigh"); side_ = lo_(band(t, .085, L - .062), (.30 - np.abs(f)) * r); plate(leg, side_, PAINT, "thigh"); plate(leg, lo_(band(t + .02 * np.cos(f), .075, L - .055), (2.55 - np.abs(f)) * r, (np.abs(f) - .30) * r), SHELL, "thigh")
kc = kn + np.array([0, -.05, .004]); kd = np.hypot(ax - kc[0], (z - kc[2]) * .82); plate(isin("thigh", "shin") & (NX @ FRONT > .1), .040 - kd, SHELL, "shin")
t, f, r, L = limb(kn, an, FRONT); shin = isin("shin"); plate(shin, lo_(band(t + .012 * np.cos(f), .062, L - .052), (1.38 - np.abs(f)) * r), SHELL, "shin"); plate(shin, lo_(band(t - .012 * np.cos(f), .050, .300), (np.abs(f) - 1.44) * r), SHELL, "shin"); plate(shin, band(t, L - .040, L - .022), PAINT, "shin")

# head: a face, a skull and a painted band over the top
head = isin("head", "neck"); back = lambda q: -.036 + .33 * (q - 1.70); chin = 1.560 + .62 * np.maximum(y + .098, 0); jaw = z - chin
plate(head, lo_(back(z) - y, jaw), SHELL, "head"); skull = lo_(y - back(z), z - 1.628 - .25 * np.maximum(.04 - y, 0)); plate(head, lo_(skull, ax - .0175), SHELL, "head"); plate(head, lo_(skull, .0175 - ax), PAINT, "head")

# ---- clean edges
ed = np.concatenate([quads[:, [0, 1]], quads[:, [1, 2]], quads[:, [2, 3]], quads[:, [3, 0]]]); a, b = ed.T; a_e, b_e = a, b
def slope(f):
    e = X[b] - X[a]; k = ((f[b] - f[a]) / np.maximum((e ** 2).sum(1), 1e-12))[:, None] * e; g = np.stack([np.bincount(a, k[:, i], n) + np.bincount(b, k[:, i], n) for i in range(3)], 1); return g / np.maximum(np.bincount(a, minlength=n) + np.bincount(b, minlength=n), 1)[:, None] * 2
size = np.sqrt(np.bincount(a, ((X[b] - X[a]) ** 2).sum(1), n) / np.maximum(np.bincount(a, minlength=n), 1)); g = slope(d); g2 = np.maximum((g ** 2).sum(1), .05)
hit = (np.abs(d - GAP) < size * .62 * np.sqrt(g2)) & (np.abs(d) < .019); move = ((GAP - d) / g2)[:, None] * g; far = np.linalg.norm(move, axis=1); hit &= far < size * .9
X[hit] += move[hit]; d[hit] = GAP; kind[hit & (kind == UNDER)] = 0; x, y, z = X.T; print("moved onto an edge:", hit.sum())

# ---- height
s = np.clip((d - GAP) / EDGE, 0, 1); round_ = np.sqrt(1 - (1 - s) ** 2); h = DOWN + (UP_ - DOWN) * round_; h[d <= GAP] = DOWN; kind[d <= GAP] = UNDER
face_zone = (kind == SHELL) & head & (y < back(z)); h[head] = np.where(d[head] > GAP, .0012 * round_[head], -.0042)
hand_zone = isin("hand", "fing", "fing2", "thumb", "thumb2"); h[hand_zone] = np.where(kind[hand_zone] == UNDER, -.0012, .0008 * round_[hand_zone])
rib = np.zeros(n); dark = kind == UNDER; deep = np.clip((-d - .001) / .006, 0, 1)
for zone, q, step in ((isin("neck", "head") & (z < 1.63), z, .0085), (torso, z, .0095)): rib[zone] = np.abs(np.sin(np.pi * q[zone] / step)) ** .7
for a, b, zone in ((sh, el, isin("arm")), (el, wr, isin("fore")), (hip, kn, isin("thigh")), (kn, an, isin("shin"))): t, f, r, L = limb(a, b, OUT); rib[zone] = np.abs(np.sin(np.pi * t[zone] / .0095)) ** .7
eye_gap = np.minimum(np.linalg.norm(X - eyeL, axis=1), np.linalg.norm(X - eyeR, axis=1)); h[dark] += .0024 * (rib * deep)[dark]; h[eye_gap < .021] = np.minimum(h[eye_gap < .021], .0008)
X2 = X + N * h[:, None]
# the lighter robots use this surface: plates swell softly instead of having walls, and the baked picture draws the edge
q_ = np.clip((d - GAP) / .016, 0, 1); hs = np.where(d <= GAP, -.0030, -.0030 + .0058 * q_ * q_ * (3 - 2 * q_)); hs[head] = np.where(d[head] > GAP, .0006, -.0020); hs[hand_zone] *= .2; hs[eye_gap < .021] = 0
for _ in range(14): hs = .5 * hs + .5 * (np.bincount(a_e, hs[b_e], n) + np.bincount(b_e, hs[a_e], n)) / np.maximum(np.bincount(a_e, minlength=n) + np.bincount(b_e, minlength=n), 1)
Xs = X + N * hs[:, None]
w2 = WW.copy(); ok = rigid >= 0; w2[ok] = 0; w2[np.where(ok)[0], rigid[ok]] = 1
E = np.array(eyes); np.savez(f"robot{LEVEL}.npz", limbs=np.array([sh, el, wr, hip, kn, an]), X=X2.astype(np.float32), Xs=Xs.astype(np.float32), quads=quads, uv=uv.astype(np.float32), kind=kind, d=d.astype(np.float32), W=w2.astype(np.float32), names=np.array(NAMES), eyeL=eyeL, eyeR=eyeR, eyeV=V, eyeF=E, lens=np.array([0, 0, lens[1]]), joints=np.array([bones[k][0] for k in ("root", "spine04", "spine02", "neck01", "head")]))
print({k: int((kind == k).sum()) for k in range(3)}, "front of chest at the camera", y[(toLens < .01) & (y < 0)].min())
