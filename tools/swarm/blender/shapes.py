# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Where robots hold on to the giant, and to the giant hand: rings along each part of the real body, measured on its surface."""
import json, sys, numpy as np, bpy
from mathutils import Vector; from mathutils.bvhtree import BVHTree
import pose; from body import body
ax = lambda v: np.stack([v[..., 0], v[..., 2], -v[..., 1]], -1); STEP, PITCH, M = 1.468, .76, 28
def skin(P, W, names, p):
    R, T = p.world(); order = [names.index(n) for n in pose.NAMES]; W = W[:, order] / W.sum(1, keepdims=True); return np.einsum("vb,bij,vj->vi", W, np.array(R), P) + W @ np.array(T)
def rings(tree, chain, k, side=None, rmax=9., rows=None, keep=None):
    """chain: points along the part, already in metres of the giant. Rows of one robot's height; each row has its lower and upper outline."""
    chain = [np.array(c, float) for c in chain]; seg = [np.linalg.norm(b - a) for a, b in zip(chain, chain[1:])]; L = sum(seg); J = rows or max(1, round(L / STEP)); gap = (L - J * STEP) / 2
    def at(d):
        d = min(max(d, 0), L - 1e-6)
        for a, b, l in zip(chain, chain[1:], seg):
            if d <= l: return a + (b - a) * d / l, (b - a) / l
            d -= l
        return chain[-1], (chain[-1] - chain[-2]) / seg[-1]
    out = []
    for j in range(J):
        c0, z = at(gap + j * STEP + .02); c1, _ = at(gap + (j + 1) * STEP - .02); mid, z = at(gap + (j + .5) * STEP); x = np.cross([0, -1, 0] if abs(z[1]) < .85 else [0, 0, 1], z); x /= np.linalg.norm(x); y = np.cross(z, x); row = []
        for i in range(M):
            t = i / M * 2 * np.pi; o = x * np.cos(t) + y * np.sin(t); a = tree.ray_cast(Vector(c0), Vector(o), rmax); b = tree.ray_cast(Vector(c1), Vector(o), rmax); m = tree.ray_cast(Vector(mid), Vector(o), rmax)
            ok = [q for q in (a, m, b) if q[0] is not None]
            if len(ok) < 2 or (keep and not keep(np.array(ok[0][0]), o)): row.append(None); continue
            lo = np.array(a[0]) if a[0] is not None else 2 * np.array(m[0]) - np.array(b[0]); hi = np.array(b[0]) if b[0] is not None else 2 * np.array(m[0]) - np.array(a[0]); row.append([round(float(c), 2) for c in (*ax(lo), *ax(hi), *ax(o))])
        out.append(row)
    return out
def room(rows): return sum(sum(np.linalg.norm(np.array(a[:3]) + a[3:6] - np.array(b[:3]) - b[3:6]) / 2 for a, b in zip(r, r[1:] + r[:1]) if a and b) for r in rows) / PITCH
def hair(L, names, dom):
    """Swept back, in one sculpted piece, on the measured skull: strands run from the hairline over the top to the back."""
    k = names.index("head"); skull = BVHTree.FromPolygons(L["P"].tolist(), L["I"][(dom[L["I"]] == k).all(1)].tolist()); c = np.array([0, -.045, 1.700]); b = np.radians(20); F, U, X = np.array([0, -np.cos(b), np.sin(b)]), np.array([0, np.sin(b), np.cos(b)]), np.array([1, 0, 0]); N, M_ = 169, 30; P = []
    for i in range(N):
        a = np.radians(-104 + 208 * i / (N - 1)); side = abs(np.sin(a)); start = np.radians(25 + 6 * np.sin(2 * abs(a)) ** 2 + 36 * side ** 2.2); end = np.radians(172)
        for j in range(M_):
            s = (j / (M_ - 1)) ** 1.35; th = start + (end - start) * s; twist = a + .10 * np.sin(th * 1.3) * np.sign(a) * (1 - side); d = np.cos(th) * F + np.sin(th) * (np.cos(twist) * U + np.sin(twist) * X); hit = skull.ray_cast(Vector(c + d * .4), Vector(-d), .4); r = np.linalg.norm(np.array(hit[0]) - c) if hit[0] is not None else .1
            dg = np.degrees(th - start); lift = .0055 + .019 * np.exp(-((dg - 17) / 21) ** 2) * np.cos(a * .8) ** 2 + .008 * np.cos(a * .85) ** 2; groove = 1 - .34 * abs(np.sin(a * 13 + .9 * np.sin(th * 1.7 + a))) ** 2.2; P.append(c + d * (r + .0008 + lift * min(1, dg / 7) ** .6 * groove * (1 - .55 * max(0, s - .7) / .3)))
    f = [[i * M_ + j, (i + 1) * M_ + j, (i + 1) * M_ + j + 1, i * M_ + j + 1] for i in range(N - 1) for j in range(M_ - 1)]; P = np.array(P); return P, [t for q in f for t in ([q[0], q[1], q[2]], [q[0], q[2], q[3]])]
if __name__ == "__main__":
    out = {}; L = np.load("lod_near.npz"); names = list(L["names"]); K, RS = 14.0, .78; STEP, PITCH = STEP * RS, PITCH * RS; dom = L["W"].argmax(1); HP, HI = hair(L, names, dom); out["hair"] = {"p": [round(float(v), 4) for q in ax(HP) for v in q], "i": [int(v) for t in HI for v in t]}
    for which in ("proud", "thumbL", "thumbR", "thumbLR"):
        p = pose.POSES[which]; Rw, Tw = p.world(); hv = (HP @ Rw[pose.I["head"]].T + Tw[pose.I["head"]]) * K; V = skin(L["P"], L["W"], names, p) * K; J = lambda n: p.at(n) * K
        def tree(*bones): idx = [names.index(b) for b in bones]; f = L["I"][np.isin(dom[L["I"]], idx).all(1)]; h = "head" in bones; return BVHTree.FromPolygons(V.tolist() + (hv.tolist() if h else []), f.tolist() + ([[a + len(V) for a in t] for t in HI] if h else []))
        parts = {}; body_ = tree("hips", "waist", "chest", "clav.L", "clav.R")
        for S in "LR":
            arm = tree(f"arm.{S}", f"fore.{S}", f"clav.{S}"); leg = tree(f"thigh.{S}", f"shin.{S}"); g = 1 if S == "L" else -1; sh, el, wr = J(f"arm.{S}"), J(f"fore.{S}"), J(f"hand.{S}"); hip, kn, an = J(f"thigh.{S}"), J(f"shin.{S}"), J(f"foot.{S}"); up = sh + (sh - el) / np.linalg.norm(sh - el) * .35
            parts["arm" + S] = rings(arm, (up, el, wr + (el - wr) * .06), K, rmax=2.1); top = hip + (kn - hip) * .36; parts["leg" + S] = rings(leg, (an + (kn - an) * .12, kn, top), K, rmax=2.4); parts.setdefault("hips", []).extend(rings(tree(f"thigh.{S}", "hips"), (top, hip + (0, 0, .25)), K, rmax=2.4, keep=lambda q, o, g=g: q[0] * g > .25))
        z = lambda v: np.array([0, .012 * K, v * K]); parts["belly"] = rings(body_, (z(.965), z(1.185)), K, rmax=4); lens = np.array([0, -.13 * K, 1.352 * K]); parts["chest"] = rings(body_, (z(1.185), z(1.385)), K, rmax=4.2, keep=lambda q, o: np.linalg.norm((q - lens)[[0, 2]]) > .95 or q[1] > 0)
        hd = J("head"); nk = J("neck"); allv = tree("head", "neck", "chest", "clav.L", "clav.R"); parts["head"] = rings(allv, (nk + (0, .1, -2.0), nk + (0, 0, .45)), K, rmax=3.6) + rings(tree("head", "neck"), (hd + (0, .25, -.55), hd + (0, .25, 2.1)), K, rmax=3, keep=lambda q, o: o[1] > -.12)
        out[which] = parts; tip = V.copy(); out[which]["box"] = [round(float(np.abs(V[:, 0]).max()) + .5, 2), round(float(V[:, 2].max()) / 2 + .35, 2), 2.2]; print(which, {k: (len(v), round(room(v))) for k, v in parts.items() if k != "box"}, "tall", round(float(V[:, 2].max()), 1))
    # the hand that holds the package: a real hand, bent back at the wrist, rising out of the pool
    V0, _, F, _, wt, bones, _ = body(); used = np.unique(np.concatenate([np.array(f) for f in F])); hand_b = [b for b in wt if b.endswith(".L") and b.split(".")[0].rstrip("0123456789-") in ("wrist", "metacarpal", "finger")]; fore_b = ["lowerarm01.L", "lowerarm02.L"]
    w = {b: np.zeros(len(V0)) for b in hand_b + fore_b}
    for b in w:
        for i, x in wt.get(b, []): w[b][int(i)] = x
    H = sum(w[b] for b in hand_b); A = sum(w[b] for b in fore_b); wr, el = bones["wrist.L"][0], bones["lowerarm01.L"][0]; f = bones["finger3-1.L"][0] - wr; f /= np.linalg.norm(f); a = (wr - el) / np.linalg.norm(wr - el); across = bones["finger2-1.L"][0] - bones["finger5-1.L"][0]; across -= f * (across @ f); across /= np.linalg.norm(across); palm = np.cross(f, across); palm *= -np.sign(palm @ np.array([.5, 0, .6]))      # points out of the palm
    frame = lambda d, u: pose.frame(np.array(d, float), np.array(u, float)); tilt = np.radians(38); up_, face = np.array([0, 0, 1.]), np.array([.30, -1, 0]) / np.linalg.norm([.30, 1]); Rh = frame(up_ * np.cos(tilt) - face * np.sin(tilt) * 1., face * np.cos(tilt) + up_ * np.sin(tilt)) @ frame(f, palm).T; pa = palm - a * (palm @ a); Rf = frame(up_, face) @ frame(a, pa / np.linalg.norm(pa)).T
    STEP, PITCH = STEP / RS, PITCH / RS; KH = 78.; k = H / np.maximum(H + A, 1e-9); P = (V0 - wr); Q = ((P @ Rh.T) * k[:, None] + (P @ Rf.T) * (1 - k)[:, None]) * KH; j = lambda n, e=0: (bones[n + ".L"][e] - wr) @ Rh.T * KH; faces = [q for q in F if (H + A)[q].min() > .6]; ids = np.unique(np.concatenate(faces)); lift = 5.2; Q[:, 2] += lift; Z = np.array([0, 0, lift]); print("hand", "fingertip height", Q[ids, 2].max().round(1), "width", np.ptp(Q[ids, 0]).round(1))
    owner = {b: b.split(".")[0] for b in w}; W = np.stack([w[b] for b in w], 1); dom = W.argmax(1); bn = list(w); sub = lambda test: BVHTree.FromPolygons(Q.tolist(), [q for q in faces if all(test(owner[bn[dom[i]]]) for i in q)]); fingers = []
    for n in "2345": t = sub(lambda o, n=n: o.startswith(f"finger{n}")); fingers += rings(t, [j(f"finger{n}-1") + Z, j(f"finger{n}-2") + Z, j(f"finger{n}-3") + Z, j(f"finger{n}-3", 1) + Z], KH, rmax=1.6)
    thumb = rings(sub(lambda o: o.startswith("finger1") or o == "metacarpal1"), [j("finger1-1") + Z, j("finger1-2") + Z, j("finger1-3") + Z, j("finger1-3", 1) + Z], KH, rmax=2.0); kn = np.mean([j(f"finger{n}-1") for n in "2345"], 0); pal = rings(sub(lambda o: o.startswith("metacarpal") or o == "wrist" or o.startswith("finger")), [Z + kn * .06, Z + kn * .98], KH, rmax=5.2); wrist = rings(sub(lambda o: o.startswith("lowerarm") or o == "wrist"), [np.array([0, 0, .15]), Z + (0, 0, -.1)], KH, rmax=4)
    out["hand"] = {"all": wrist + pal + thumb + fingers}; print("hand rows", len(out["hand"]["all"]), "room", round(room(out["hand"]["all"])), "palm middle", (Z + kn * .6).round(2)); pc = Z + kn * .62; n_ = (Rh @ palm); out["package"] = [round(float(c), 2) for c in ax(pc + n_ * 3.1)]
    me = bpy.data.meshes.new("h"); idx = {int(i): q for q, i in enumerate(ids)}; me.from_pydata(Q[ids].tolist(), [], [[idx[int(i)] for i in q] for q in faces]); me.update(); o = bpy.data.objects.new("h", me); bpy.context.scene.collection.objects.link(o); m = o.modifiers.new("d", "DECIMATE"); m.ratio = .5; ev = o.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh(); ev.calc_loop_triangles(); out["handCore"] = {"p": [round(float(c), 2) for v in ev.vertices for c in ax(np.array(v.co) - np.array(v.normal) * .10)], "i": [int(i) for t in ev.loop_triangles for i in t.vertices]}
    out["scale"], out["size"] = K, RS; json.dump(out, open("web/shapes.json", "w"), separators=(",", ":"), default=float); import os; print(os.path.getsize("web/shapes.json") >> 10, "KB")
