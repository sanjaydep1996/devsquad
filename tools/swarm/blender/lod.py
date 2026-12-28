# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Two lighter robots from the dense one: 'near' for close-ups and 'far' for the swarm."""
import sys, bpy, numpy as np
from mathutils import kdtree
bpy.ops.wm.read_factory_settings(use_empty=True)
import look
name, want, seg = sys.argv[1], int(sys.argv[2]), float(sys.argv[3])
ob, q = look.dense(3, True); X = q["X"]; f = np.hypot(X[:, 0], X[:, 2] - q["lens"][2]) < .02; look.LENS_Y = float(X[f & (X[:, 1] < 0), 1].min()); look.EAR_X = float(X[(np.hypot(X[:, 1] + .03, X[:, 2] - 1.69) < .006) & (X[:, 0] > 0), 0].max()) - .001; look.EYE_R = .01484
keep = float(sys.argv[4]) if len(sys.argv) > 4 else 0; m = ob.modifiers.new("d", "DECIMATE")
if keep:                                        # more triangles along the edges of the plates and in the face, fewer on smooth armour
    d, X_ = q["d"], q["X"]; edge = np.clip(1 - np.abs(d - .0055) / .0045, 0, 1); edge = edge * 0; face = X_[:, 2] > 1.585; g_ = ob.vertex_groups.new(name="k"); level = np.where(edge > .2, 3, np.where(face, 2, 1))
    for l, w_ in ((1, 1.), (2, .22), (3, .04)): g_.add(np.where(level == l)[0].tolist(), w_, "REPLACE")
    m.vertex_group = "k"; m.vertex_group_factor = abs(keep); m.invert_vertex_group = keep < 0
m.ratio = want / (2 * len(ob.data.polygons)); m.use_collapse_triangulate = True
ev = ob.evaluated_get(bpy.context.evaluated_depsgraph_get()); M = ev.to_mesh(); M.calc_loop_triangles(); g = lambda c, k, d, t: (lambda a: (c.foreach_get(k, a), a)[1])(np.zeros(len(c) * d, t)).reshape(-1, d)
co, no, tri = g(M.vertices, "co", 3, np.float32), g(M.vertices, "normal", 3, np.float32), g(M.loop_triangles, "loops", 3, np.int32); lv = g(M.loops, "vertex_index", 1, np.int32)[:, 0]; uv = g(M.uv_layers[0].data, "uv", 2, np.float32)
T = kdtree.KDTree(len(X)); [T.insert(p, i) for i, p in enumerate(q["Xs"])]; T.balance(); near = np.array([T.find(p)[1] for p in co]); W = q["W"][near]; names = list(q["names"])
key = np.concatenate([lv[:, None].astype(np.int64), np.round(uv * 8192).astype(np.int64)], 1); u, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True); inv = inv.ravel()
P, N, U, WW, K = [co[u[:, 0]]], [no[u[:, 0]]], [uv[first]], [W[u[:, 0]]], [np.full(len(u), 9)]; I = [inv[tri]]; base = len(u)
skip = lambda o: seg < .5 and ((o["kind"] in (3, 5) and o["bone"] == "head") or (o["bone"] in ("waist", "neck")) or (o.dimensions.length < .036) or (o["kind"] == 5 and o["bone"][:4] in ("fore", "shin")))
for o in look.parts(q, seg):
    if skip(o): continue
    bpy.context.view_layer.update(); e = o.evaluated_get(bpy.context.evaluated_depsgraph_get()); Q = e.to_mesh(); Q.calc_loop_triangles(); tr = g(Q.loop_triangles, "loops", 3, np.int32); lv = g(Q.loops, "vertex_index", 1, np.int32)[:, 0]; c = g(Q.vertices, "co", 3, np.float32); nn = np.zeros((len(Q.loops), 3), np.float32); Q.corner_normals.foreach_get("vector", nn.ravel()) if False else None
    nn = np.array([v.vector[:] for v in Q.corner_normals], np.float32); mw = np.array(o.matrix_world); r = mw[:3, :3]; ck = np.concatenate([lv[:, None].astype(np.int64), np.round(nn * 40).astype(np.int64)], 1); u, first, inv = np.unique(ck, axis=0, return_index=True, return_inverse=True); inv = inv.ravel()
    print('  part', o.name, o['bone'], len(tr)) if seg < .5 else None; P.append((c[u[:, 0]] @ r.T + mw[:3, 3]).astype(np.float32)); v = nn[first] @ np.linalg.inv(r); N.append((v / np.linalg.norm(v, axis=1, keepdims=True)).astype(np.float32)); U.append(np.zeros((len(u), 2), np.float32)); w = np.zeros((len(u), len(names)), np.float32); w[:, names.index(o["bone"])] = 1; WW.append(w); K.append(np.full(len(u), o["kind"])); I.append(inv[tr] + base); base += len(u)
P, N, U, WW, K, I = map(np.concatenate, (P, N, U, WW, K, I)); np.savez(f"lod_{name}.npz", P=P, N=N, U=U, W=WW, K=K, I=I, names=np.array(names)); print(name, "triangles", len(I), "points", len(P))
