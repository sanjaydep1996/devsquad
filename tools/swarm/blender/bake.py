# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Bakes the dense robot's surface into pictures: which way it faces, where plates and paint are, and how much light reaches it."""
import sys, bpy, numpy as np
bpy.ops.wm.read_factory_settings(use_empty=True)
import look
from where import WORK
what, size = sys.argv[1], int(sys.argv[2]); ob, q = look.dense(3); X = q["X"]; f = np.hypot(X[:, 0], X[:, 2] - q["lens"][2]) < .02; look.LENS_Y = float(X[f & (X[:, 1] < 0), 1].min()); look.EAR_X = float(X[(np.hypot(X[:, 1] + .03, X[:, 2] - 1.69) < .006) & (X[:, 0] > 0), 0].max()) - .001; look.EYE_R = .01484
if what == "ao": look.parts(q)
img = bpy.data.images.new("t", size, size, float_buffer=False); img.colorspace_settings.name = "Non-Color"; mats = []
for k in range(3):
    m = bpy.data.materials.new(f"b{k}"); m.use_nodes = True; t = m.node_tree; im = t.nodes.new("ShaderNodeTexImage"); im.image = img; t.nodes.active = im
    if what == "mask":
        a = t.nodes.new("ShaderNodeAttribute"); a.attribute_name = "d"; r = t.nodes.new("ShaderNodeMapRange"); r.inputs["From Min"].default_value, r.inputs["From Max"].default_value = .0040, .0050; r2 = t.nodes.new("ShaderNodeMapRange"); r2.inputs["From Min"].default_value, r2.inputs["From Max"].default_value = .004, .024; c = t.nodes.new("ShaderNodeCombineColor"); t.links.new(a.outputs["Fac"], r.inputs["Value"]); t.links.new(a.outputs["Fac"], r2.inputs["Value"]); e = t.nodes.new("ShaderNodeEmission")
        if k: t.links.new(r.outputs[0], c.inputs[0]); t.links.new(r2.outputs[0], c.inputs[2])
        if k == 2: t.links.new(r.outputs[0], c.inputs[1])
        t.links.new(c.outputs[0], e.inputs[0]); t.links.new(e.outputs[0], t.nodes["Material Output"].inputs[0])
    ob.data.materials.append(m)
sc = bpy.context.scene; sc.render.engine = "CYCLES"; sc.cycles.samples = {"normal": 4, "mask": 4, "ao": 40}[what]; sc.render.threads_mode = "FIXED"; sc.render.threads = 3 if what == "ao" else 2; sc.render.bake.margin = 6
if what == "ao": w = bpy.data.worlds.new("w"); sc.world = w; w.light_settings.distance = .22
bpy.ops.object.select_all(action="DESELECT"); ob.select_set(True); bpy.context.view_layer.objects.active = ob
bpy.ops.object.bake(type={"normal": "NORMAL", "mask": "EMIT", "ao": "AO"}[what], normal_space="OBJECT") if what == "normal" else bpy.ops.object.bake(type={"mask": "EMIT", "ao": "AO"}[what])
img.filepath_raw = str(WORK / f"map_{what}.png"); img.file_format = "PNG"; img.save(); print("baked", what)
