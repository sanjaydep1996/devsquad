# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

import sys, bpy, numpy as np, math
bpy.ops.wm.read_factory_settings(use_empty=True)
import look; from mathutils import Vector
view, out, who = sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "Alpha"
sc = bpy.context.scene; ob, q = look.dense(3); X = q["X"]; f = np.hypot(X[:, 0], X[:, 2] - q["lens"][2]) < .02; look.LENS_Y = float(X[f & (X[:, 1] < 0), 1].min()) ; ev = q["eyeV"][np.unique(q["eyeF"])]; e = ev[ev[:, 0] > 0]; look.EYE_R = float(np.ptp(e[:, 0]) / 2) * .985; print("eye radius", look.EYE_R, "lens", look.LENS_Y)
mats = look.materials(look.LIVERY[who]); skin = [mats[0]] + [look.edged(look.principled(n, c, r, 0, k, bump=.05)) for n, c, r, k in (("s", (.74, .745, .73), .34, .35), ("p", look.LIVERY[who], .30, .6))]; [ob.data.materials.append(m) for m in skin]; look.EAR_X = float(X[(np.hypot(X[:, 1] + .03, X[:, 2] - 1.69) < .006) & (X[:, 0] > 0), 0].max()) - .001
for o in look.parts(q): o.data.materials.append(mats[o["kind"]])
w = bpy.data.worlds.new("w"); sc.world = w; w.use_nodes = True; w.node_tree.nodes["Background"].inputs[0].default_value = (.30, .35, .40, 1); w.node_tree.nodes["Background"].inputs[1].default_value = .55
def area(at, to, size, power, color): l = bpy.data.lights.new("a", "AREA"); l.size = size; l.energy = power; l.color = color; o = bpy.data.objects.new("a", l); sc.collection.objects.link(o); o.location = at; o.rotation_euler = (Vector(to) - Vector(at)).to_track_quat("-Z", "Y").to_euler()
area((-2.2, -2.4, 2.9), (0, 0, 1.3), 1.6, 95, (1, .95, .88)); area((2.6, -1.0, 1.9), (0, 0, 1.2), 1.0, 28, (.75, .87, 1)); area((1.4, 2.4, 2.6), (0, 0, 1.3), 1.2, 120, (.92, .96, 1)); area((-2.0, 1.8, 1.2), (0, 0, 1), .8, 40, (1, .85, .7))
bpy.ops.mesh.primitive_plane_add(size=30); bpy.context.object.data.materials.append(look.principled("floor", (.20, .22, .24), .35))
VIEWS = {"full": ((1.15, -4.3, 1.25), (0, 0, .92), 50, 620, 1000), "back": ((-1.6, 4.1, 1.45), (0, 0, .92), 50, 620, 1000), "face": ((.26, -.95, 1.70), (0, -.02, 1.655), 60, 800, 800), "chest": ((.55, -1.35, 1.45), (0, -.03, 1.40), 50, 900, 800), "hand": ((.95, -1.0, 1.15), (.53, -.24, 1.05), 70, 800, 700), "foot": ((.75, -.95, .45), (.17, -.05, .07), 60, 800, 600), "belly": ((.5, -1.5, 1.15), (0, -.03, 1.10), 50, 700, 900), "side": ((4.3, -.7, 1.2), (0, 0, .92), 50, 620, 1000)}
at, to, lens, a, b = VIEWS[view]; c = bpy.data.cameras.new("c"); c.lens = lens; c.sensor_width = 36; co = bpy.data.objects.new("c", c); sc.collection.objects.link(co); co.location = at; co.rotation_euler = (Vector(to) - Vector(at)).to_track_quat("-Z", "Y").to_euler(); sc.camera = co
sc.render.engine = "CYCLES"; sc.cycles.samples = 36; sc.cycles.use_denoising = True; sc.render.resolution_x, sc.render.resolution_y = a, b; sc.view_settings.view_transform = "AgX"; sc.view_settings.look = "AgX - Medium High Contrast"; sc.render.filepath = out; sc.render.threads_mode = "FIXED"; sc.render.threads = 2; sc.render.image_settings.file_format = "PNG"; bpy.ops.render.render(write_still=True)
