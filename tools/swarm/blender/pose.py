# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Poses worked out from the body's real joints: every hand that holds something reaches it exactly. Writes poses.json (turns for each bone)."""
import json, numpy as np
from body import body
_, _, _, _, _, bones, _ = body()
SB = ["clav", "arm", "fore", "hand", "thumb", "thumb2", "fing", "fing2", "thigh", "shin", "foot", "toe"]
NAMES = ["hips", "waist", "chest", "neck", "head"] + [f"{b}.{s}" for s in "LR" for b in SB]
SRC = {"hips": "root", "waist": "spine04", "chest": "spine02", "neck": "neck01", "head": "head", "clav": "clavicle", "arm": "upperarm01", "fore": "lowerarm01", "hand": "wrist", "thumb": "finger1-1", "thumb2": "finger1-2", "fing": "finger3-1", "fing2": "finger3-2", "thigh": "upperleg01", "shin": "lowerleg01", "foot": "foot", "toe": "toe2-1"}
UPPER = {"waist": "hips", "chest": "waist", "neck": "chest", "head": "neck", "clav": "chest", "arm": "clav", "fore": "arm", "hand": "fore", "thumb": "hand", "thumb2": "thumb", "fing": "hand", "fing2": "fing", "thigh": "hips", "shin": "thigh", "foot": "shin", "toe": "foot"}
def src(n): b, *s = n.split("."); return SRC[b] + ("." + s[0] if s else "")
JOINT = np.array([bones[src(n)][0] for n in NAMES]); JOINT[0] = (0, .01, .97)
def up(n): b, *s = n.split("."); u = UPPER.get(b); return -1 if u is None else NAMES.index(u + ("." + s[0] if s and u in SB else ""))
PARENT = [up(n) for n in NAMES]; I = {n: i for i, n in enumerate(NAMES)}
def rot(axis, a): x, y, z = np.array(axis, float) / np.linalg.norm(axis); c, s = np.cos(a), np.sin(a); C = 1 - c; return np.array([[c + x * x * C, x * y * C - z * s, x * z * C + y * s], [y * x * C + z * s, c + y * y * C, y * z * C - x * s], [z * x * C - y * s, z * y * C + x * s, c + z * z * C]])
def between(a, b): a, b = a / np.linalg.norm(a), b / np.linalg.norm(b); v = np.cross(a, b); c = a @ b; return np.eye(3) if np.linalg.norm(v) < 1e-9 else rot(v, np.arctan2(np.linalg.norm(v), c))
def frame(d, h): d = d / np.linalg.norm(d); s = np.cross(d, h); s /= np.linalg.norm(s); return np.stack([d, s, np.cross(s, d)], 1)
X_, Y_, Z_ = np.eye(3); FACE = -Y_                     # the robot looks along -y, its left is +x
class Pose:
    """World turns G for each bone; what isn't set follows its parent."""
    def __init__(s): s.G, s.move = {}, np.zeros(3)
    def world(s):
        R, T = [None] * 29, [None] * 29
        for i, n in enumerate(NAMES):
            p = PARENT[i]; R[i] = s.G.get(n, R[p] if p >= 0 else np.eye(3)); at = JOINT[i] + s.move if p < 0 else R[p] @ JOINT[i] + T[p]; T[i] = at - R[i] @ JOINT[i]
        return R, T
    def at(s, n, p=None): R, T = s.world(); i = I[n]; return R[i] @ (JOINT[i] if p is None else p) + T[i]
    def bend(s, n, axis, deg): R, _ = s.world(); s.G[n] = rot(axis, np.radians(deg)) @ R[I[n]]; return s
    def limb(s, a, b, c, target, pole):
        """Two bones a and b, so that joint c lands on target and the middle joint points towards pole."""
        A = s.at(a); ra, rb, rc = JOINT[I[a]], JOINT[I[b]], JOINT[I[c]]; l1, l2 = np.linalg.norm(rb - ra), np.linalg.norm(rc - rb); d = target - A; L = np.linalg.norm(d); far = max(0, L - (l1 + l2) * .999); L = min(L, (l1 + l2) * .999); d = d / np.linalg.norm(d); k = (l1 * l1 + L * L - l2 * l2) / (2 * L); h = np.sqrt(max(l1 * l1 - k * k, 0)); p = pole - d * (pole @ d); p /= np.linalg.norm(p); M = A + d * k + p * h; E = A + d * L
        rest = np.cross(rb - ra, rc - rb); n0 = rest / np.linalg.norm(rest); n1 = np.cross(M - A, E - M); n1 /= np.linalg.norm(n1)
        s.G[a] = frame(M - A, n1) @ frame(rb - ra, n0).T; s.G[b] = frame(E - M, n1) @ frame(rc - rb, n0).T; return far
    def aim(s, n, rest_dir, rest_up, d, u): s.G[n] = frame(np.array(d, float), np.array(u, float)) @ frame(np.array(rest_dir, float), np.array(rest_up, float)).T; return s
def hand_rest(S): k = I[f"hand.{S}"]; f = JOINT[I[f"fing.{S}"]] - JOINT[k]; t = JOINT[I[f"thumb.{S}"]] - JOINT[k]; return f, t           # along the fingers, towards the thumb
def fingers(p, S, curl, thumb=20):
    f, t = hand_rest(S); ax = np.cross(f, np.cross(f, t)); R, _ = p.world(); w = R[I[f"hand.{S}"]]; a = w @ (np.cross(t, f)); side = w @ (t - f * (t @ f) / (f @ f)); side /= np.linalg.norm(side); sgn = 1 if S == "L" else -1
    p.G[f"fing.{S}"] = rot(side, np.radians(-sgn * curl)) @ w; p.G[f"fing2.{S}"] = rot(side, np.radians(-sgn * curl * 2.1)) @ w; p.G[f"thumb.{S}"] = rot(w @ f, np.radians(sgn * thumb)) @ w; p.G[f"thumb2.{S}"] = rot(side, np.radians(-sgn * thumb * .8)) @ p.G[f"thumb.{S}"]
def legs(p, xs=(.11, -.11), ys=(0, 0), z=0., out=6, knee=(0, -1, 0)):
    for S, x, y in (("L", xs[0], ys[0]), ("R", xs[1], ys[1])):
        g = 1 if S == "L" else -1; r = JOINT[I[f"foot.{S}"]]; p.limb(f"thigh.{S}", f"shin.{S}", f"foot.{S}", np.array([x, y - .018, r[2] + z]), np.array([knee[0] * g + .10 * g, knee[1], knee[2]])); p.G[f"foot.{S}"] = rot(Z_, np.radians(g * out)) @ np.eye(3); p.G[f"toe.{S}"] = p.G[f"foot.{S}"]
def arm_to(p, S, target, pole, along, thumb): far = p.limb(f"arm.{S}", f"fore.{S}", f"hand.{S}", np.array(target, float), np.array(pole, float)); f, t = hand_rest(S); p.aim(f"hand.{S}", f, t, along, thumb); return far

POSES, HOLD = {}, {}
# at ease: weight on one leg, arms loose
def ease(): p = Pose(); p.move = np.array([.012, 0, -.012]); p.bend("hips", Z_, 3).bend("chest", Z_, -4); legs(p, (.125, -.115), (.02, -.02)); return p
def hang(p, S, y=-.02, out=.27, z=.855): g = 1 if S == "L" else -1; arm_to(p, S, (g * out, y, z), (g * .35, 1, 0), (g * .06, -.10, -1), (0, -1, -.1)); fingers(p, S, 16, 12)
p = ease(); hang(p, "L"); hang(p, "R"); p.bend("head", Z_, 3); POSES["stand"] = p
# the link: feet on the shoulders below, hands closed round the ankles above
STEP = 1.468                                          # from the sole of one robot to the sole of the next
p = Pose(); legs(p, (.128, -.128), (.012, .012), 0, 4); reach = []
for S, g in (("L", 1), ("R", -1)):
    p.G[f"clav.{S}"] = rot(Y_, np.radians(-g * 9)); ankle = np.array([g * .128, .012 - .018, STEP + .118]); reach.append(arm_to(p, S, ankle + np.array([g * .052, .030, -.022]), (g * .62, -.80, -.30), (-g * .30, -1, .06), (0, .1, 1))); fingers(p, S, 48, 42)
p.bend("head", X_, -4); POSES["link"] = p; print("link: hands miss the ankle by", np.round(reach, 4), "| elbows out to", round(float(p.at("fore.L")[0]), 3), "height", round(float(p.at("fore.L")[2]), 3), "| shoulder height", round(float(p.at("arm.L")[2]), 3))
# flight: stretched out, one arm leading
p = Pose(); legs(p, (.10, -.12), (.05, -.14), .06, 0); [p.aim(f"foot.{S}", (0, -1, 0), (0, 0, 1), (0, -.45, -1), (0, -1, .45)) for S in "LR"]; [p.G.__setitem__(f"toe.{S}", p.G[f"foot.{S}"]) for S in "LR"]
arm_to(p, "L", (.16, -.10, 1.98), (1, .2, 0), (0, -.06, 1), (-1, 0, 0)); fingers(p, "L", 4, 6); arm_to(p, "R", (-.30, .10, .92), (-.4, 1, 0), (0, .15, -1), (0, -1, 0)); fingers(p, "R", 10, 6); p.bend("head", X_, 14); POSES["fly"] = p
# giving and taking a page, at chest height
p = ease(); hang(p, "R"); arm_to(p, "L", (.20, -.46, 1.20), (.6, .3, -1), (-.05, -1, .10), (.25, .1, 1)); fingers(p, "L", 14, 28); p.bend("head", X_, -6); POSES["give"] = p
p = ease(); hang(p, "L"); arm_to(p, "R", (-.20, -.46, 1.17), (-.6, .3, -1), (.05, -1, .06), (-.25, .1, 1)); fingers(p, "R", 14, 28); p.bend("head", X_, -6); POSES["take"] = p
# at work: both hands on the task in front
p = ease(); [arm_to(p, S, (g * .15, -.36, 1.12), (g * .8, .3, -1), (-g * .25, -1, .12), (g * -.2, .1, 1)) for S, g in (("L", 1), ("R", -1))]; [fingers(p, S, 22, 18) for S in "LR"]; p.bend("head", X_, 13); POSES["work"] = p
# broke a rule: head down, shoulders down
p = ease(); p.bend("waist", X_, 5).bend("chest", X_, 8).bend("neck", X_, 13).bend("head", X_, 18); hang(p, "L", -.13, .235, .845); hang(p, "R", -.13, .235, .845); POSES["bowed"] = p
# can't tell: one knee on the ground
p = Pose(); p.move = np.array([0, 0, -.45]); p.bend("waist", X_, 6); p.limb("thigh.L", "shin.L", "foot.L", np.array([.13, -.30, .075]), np.array([.1, -1, .6])); p.G["foot.L"] = np.eye(3); p.G["toe.L"] = np.eye(3)
p.limb("thigh.R", "shin.R", "foot.R", np.array([-.12, .47, .12]), np.array([-.1, -1, -.6])); p.aim("foot.R", (0, -1, 0), (0, 0, 1), (0, -.35, -1), (0, -1, .35)); p.G["toe.R"] = np.eye(3); arm_to(p, "L", (.16, -.30, .60), (.8, .2, -.2), (-.4, -1, -.5), (0, 0, 1)); fingers(p, "L", 25, 20); hang(p, "R", .02, .28, .42); p.bend("neck", X_, 8).bend("head", X_, 10); POSES["kneel"] = p

# the giant: feet apart, one arm loose, the other with a thumb up (or both loose). Finger joints: a fist with the thumb standing up
def fist(p, S):
    f, t = hand_rest(S); g = 1 if S == "L" else -1; R, _ = p.world(); w = R[I[f"hand.{S}"]]; side = w @ (t - f * (t @ f) / (f @ f)); side /= np.linalg.norm(side)
    p.G[f"fing.{S}"] = rot(side, np.radians(-g * 78)) @ w; p.G[f"fing2.{S}"] = rot(side, np.radians(-g * 172)) @ w
    a, b = JOINT[I[f"thumb.{S}"]], JOINT[I[f"thumb2.{S}"]]; now = w @ (b - a); T = between(now, side * .97 + (w @ f) / np.linalg.norm(f) * .10) @ w; p.G[f"thumb.{S}"] = T; p.G[f"thumb2.{S}"] = T
def giant(up):
    p = Pose(); p.move = np.array([0, 0, -.030]); legs(p, (.285, -.285), (-.02, .02), 0, 20)
    for S, g in (("L", 1), ("R", -1)):
        if S in up: arm_to(p, S, (g * .47, -.36, 1.36), (g * .8, .3, -1), (-g * .95, -.55, .04), (0, 0, 1)); fist(p, S)
        else: arm_to(p, S, (g * .270, -.045, 1.075), (g * 1, .55, .05), (-g * .62, -.62, -.42), (g * .1, .3, 1)); fist(p, S)
    p.bend("chest", X_, -3).bend("head", X_, 9); return p
# the big Alpha in the middle of the wheel: both hands out over it, as if turning it
def mend():
    p = Pose(); legs(p, (.19, -.19), (0, 0), 0, 12)
    for S, g in (("L", 1), ("R", -1)): arm_to(p, S, (g * .44, -.27, 1.20), (g * 1, .7, -.5), (g * .55, -1, -.05), (-g, -.3, .1)); fingers(p, S, 10, 22)
    p.bend("head", X_, 12); return p
POSES["mend"] = mend()
POSES["proud"], POSES["thumbL"], POSES["thumbR"], POSES["thumbLR"] = giant(""), giant("L"), giant("R"), giant("LR")

def quat(m):
    w = np.sqrt(max(0, 1 + m[0, 0] + m[1, 1] + m[2, 2])) / 2
    if w > 1e-3: q = np.array([(m[2, 1] - m[1, 2]) / (4 * w), (m[0, 2] - m[2, 0]) / (4 * w), (m[1, 0] - m[0, 1]) / (4 * w), w])
    else: k = np.argmax(np.diag(m)); v = np.zeros(4); v[k] = np.sqrt(max(0, (m[k, k] + 1) / 2)); j = [i for i in range(3) if i != k]; v[j] = m[k, j] / (2 * v[k]); q = v
    return q / np.linalg.norm(q)
if __name__ == "__main__":
    out = {"names": NAMES, "parent": PARENT, "joint": JOINT.round(5).tolist(), "step": STEP, "poses": {}}
    for k, p in POSES.items(): R, T = p.world(); out["poses"][k] = {"move": p.move.round(4).tolist(), "turn": [quat(R[PARENT[i]].T @ R[i] if PARENT[i] >= 0 else R[i]).round(5).tolist() for i in range(29)]}
    json.dump(out, open("poses.json", "w")); print(len(json.dumps(out)), "bytes;", list(POSES))
