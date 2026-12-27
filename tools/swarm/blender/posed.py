# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Pictures of the light robots in their poses, with the baked surface."""
import sys, json, bpy, numpy as np
from mathutils import Vector
bpy.ops.wm.read_factory_settings(use_empty=True)
import look
from where import WORK
which, out = sys.argv[1], sys.argv[2]; J = json.load(open("poses.json")); names, par, joint = J["names"], J["parent"], np.array(J["joint"])
def mat(q): x, y, z, w = q; return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)], [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)], [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
def skin(L, pose):
    p = J["poses"][pose]; R, T = [], []
    for i in range(len(names)):
        r = mat(p["turn"][i]); k = par[i]; Rw = r if k < 0 else R[k] @ r; at = joint[i] + np.array(p["move"]) if k < 0 else R[k] @ joint[i] + T[k]; R.append(Rw); T.append(at - Rw @ joint[i])
    R, T = np.array(R), np.array(T); W = L["W"] / L["W"].sum(1, keepdims=True); order = [list(L["names"]).index(n) for n in names]; W = W[:, order]; return np.einsum("vb,bij,vj->vi", W, R, L["P"]) + W @ T
tex = {k: bpy.data.images.load(str(WORK / f"map_{k}.png")) for k in ("mask",)}; [setattr(i.colorspace_settings, "name", "Non-Color") for i in tex.values()]
def skinmat(paint):
    m = look.principled("skin", (.74, .745, .73), .34, 0, .3); t = m.node_tree; b = t.nodes["Principled BSDF"]; im = t.nodes.new("ShaderNodeTexImage"); im.image = tex["mask"]; s = t.nodes.new("ShaderNodeSeparateColor"); t.links.new(im.outputs[0], s.inputs[0]); mx = t.nodes.new("ShaderNodeMix"); mx.data_type = "RGBA"; mx.inputs[6].default_value = (.018, .02, .024, 1); mx.inputs[7].default_value = (.74, .745, .73, 1); t.links.new(s.outputs[0], mx.inputs[0]); m2 = t.nodes.new("ShaderNodeMix"); m2.data_type = "RGBA"; m2.inputs[7].default_value = (*paint, 1); t.links.new(mx.outputs[2], m2.inputs[6]); t.links.new(s.outputs[1], m2.inputs[0]); t.links.new(m2.outputs[2], b.inputs["Base Color"]); return m
def add(lod, pose, who, at=(0, 0, 0), turn=0.):
    L = np.load(f"lod_{lod}.npz"); V = skin(L, pose); me = bpy.data.meshes.new("r"); me.from_pydata(V.tolist(), [], L["I"].tolist()); uv = me.uv_layers.new(); uv.data.foreach_set("uv", L["U"][L["I"].ravel()].ravel()); k = L["K"][L["I"][:, 0]]; me.polygons.foreach_set("material_index", np.where(k == 9, 0, k + 1).astype(np.int32)); me.polygons.foreach_set("use_smooth", np.ones(len(L["I"]), bool)); me.update()
    o = bpy.data.objects.new("r", me); bpy.context.scene.collection.objects.link(o); o.location = at; o.rotation_euler = (0, 0, turn); P = look.LIVERY[who]; me.materials.append(skinmat(P)); [me.materials.append(m) for m in look.materials(P)]; return o
sc = bpy.context.scene; w = bpy.data.worlds.new("w"); sc.world = w; w.use_nodes = True; w.node_tree.nodes["Background"].inputs[0].default_value = (.42, .48, .54, 1); w.node_tree.nodes["Background"].inputs[1].default_value = .8
l = bpy.data.lights.new("s", "SUN"); l.energy = 2.4; l.angle = .15; l.color = (1, .9, .78); o = bpy.data.objects.new("s", l); sc.collection.objects.link(o); o.rotation_euler = (.9, .1, -.6)
bpy.ops.mesh.primitive_plane_add(size=60); bpy.context.object.data.materials.append(look.principled("floor", (.22, .24, .26), .4)); T = list(look.LIVERY)
if which == "poses":
    for i, p in enumerate(("stand", "give", "take", "work", "bowed", "kneel", "fly")): add("near", p, T[i % 4], ((i - 3) * 1.15, 0, .5 if p == "fly" else 0), .35)
    cam, to, lens, size = (0, -9.2, 1.7), (0, 0, 1.0), 40, (1500, 520)
else:
    for r in range(4):
        for c in range(4): add("near" if which == "linknear" else "far", "link", T[c], ((c - 1.5) * .90, 0, r * J["step"]))
    cam, to, lens, size = ((-1.5, -7.6, 2.6), (0, 0, 3.0), 42, (760, 1000)) if which != "linknear" else ((-1.0, -3.6, 2.9), (0, 0, 2.5), 45, (900, 900))
c = bpy.data.cameras.new("c"); c.lens = lens; co = bpy.data.objects.new("c", c); sc.collection.objects.link(co); co.location = cam; co.rotation_euler = (Vector(to) - Vector(cam)).to_track_quat("-Z", "Y").to_euler(); sc.camera = co
sc.render.engine = "CYCLES"; sc.cycles.samples = 24; sc.cycles.use_denoising = True; sc.render.resolution_x, sc.render.resolution_y = size; sc.view_settings.view_transform = "AgX"; sc.view_settings.look = "AgX - Medium High Contrast"; sc.render.filepath = out; sc.render.threads_mode = "FIXED"; sc.render.threads = 2; bpy.ops.render.render(write_still=True)
