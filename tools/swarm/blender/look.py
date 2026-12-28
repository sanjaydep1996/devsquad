# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Loads the dense robot into Blender with its real materials, plus the parts that aren't skin: camera, ears, eyes. Used for previews, baking and stills."""
import bpy, bmesh, numpy as np, math, mathutils
from mathutils import Vector, Matrix
from where import WORK
LIVERY = {"Apex": (.80, .33, .03), "Gamma": (.02, .40, .36), "Alpha": (.03, .16, .62), "Delta": (.27, .10, .55)}
def principled(name, color, rough, metal=0., coat=0., glow=None, bump=0., scale=900):
    m = bpy.data.materials.new(name); m.use_nodes = True; b = m.node_tree.nodes["Principled BSDF"]; b.inputs["Base Color"].default_value = (*color, 1); b.inputs["Roughness"].default_value = rough; b.inputs["Metallic"].default_value = metal
    b.inputs["Coat Weight"].default_value = coat; b.inputs["Coat Roughness"].default_value = .08
    if glow: b.inputs["Emission Color"].default_value = (*glow[0], 1); b.inputs["Emission Strength"].default_value = glow[1]
    if bump: t = m.node_tree; nz = t.nodes.new("ShaderNodeTexNoise"); nz.inputs["Scale"].default_value = scale; bp = t.nodes.new("ShaderNodeBump"); bp.inputs["Strength"].default_value = bump; bp.inputs["Distance"].default_value = .0004; co = t.nodes.new("ShaderNodeTexCoord"); t.links.new(co.outputs["Object"], nz.inputs["Vector"]); t.links.new(nz.outputs["Fac"], bp.inputs["Height"]); t.links.new(bp.outputs["Normal"], b.inputs["Normal"])
    return m
def edged(m):
    """Paint stops exactly at the plate's edge; past it the dark body shows."""
    t = m.node_tree; b = t.nodes["Principled BSDF"]; a = t.nodes.new("ShaderNodeAttribute"); a.attribute_name = "d"; u = t.nodes.new("ShaderNodeBsdfPrincipled"); u.inputs["Base Color"].default_value = (.018, .020, .024, 1); u.inputs["Roughness"].default_value = .46; u.inputs["Metallic"].default_value = .35
    r = t.nodes.new("ShaderNodeMapRange"); r.inputs["From Min"].default_value, r.inputs["From Max"].default_value = .0043, .0048; mix = t.nodes.new("ShaderNodeMixShader"); t.links.new(a.outputs["Fac"], r.inputs["Value"]); t.links.new(r.outputs["Result"], mix.inputs["Fac"]); t.links.new(u.outputs[0], mix.inputs[1]); t.links.new(b.outputs[0], mix.inputs[2]); t.links.new(mix.outputs[0], t.nodes["Material Output"].inputs[0]); return m
def materials(paint=(.03, .16, .62), glow=(.35, .65, 1.), power=6.):
    return [principled("under", (.018, .020, .024), .46, .35), principled("shell", (.74, .745, .73), .34, 0, .35, bump=.06), principled("paint", paint, .30, 0, .6, bump=.04), principled("light", (.01, .01, .01), .4, glow=(glow, power)), principled("glass", (.004, .005, .007), .05, 0, 1.), principled("metal", (.36, .37, .38), .30, 1.)]
def dense(level=3, soft=False):
    q = np.load(WORK / f"robot{level}.npz"); X, F = q["X"], q["quads"]; F = F[~(q["X"][F, 2] < .052).all(1)]; me = bpy.data.meshes.new("robot"); me.vertices.add(len(X)); me.vertices.foreach_set("co", (q["Xs"] if soft else X).ravel()); me.loops.add(F.size); me.loops.foreach_set("vertex_index", F.ravel()); me.polygons.add(len(F)); me.polygons.foreach_set("loop_start", np.arange(0, F.size, 4)); me.update()
    me.polygons.foreach_set("use_smooth", np.ones(len(F), bool)); k = q["kind"][F]; me.polygons.foreach_set("material_index", k.max(1).astype(np.int32)); me.attributes.new("d", "FLOAT", "POINT").data.foreach_set("value", q["d"]); uv = me.uv_layers.new(name="uv"); uv.data.foreach_set("uv", q["uv"].reshape(-1, 4, 2)[~(q["X"][q["quads"], 2] < .052).all(1)].ravel()); me.update()
    ob = bpy.data.objects.new("robot", me); bpy.context.scene.collection.objects.link(ob); return ob, q
def parts(q, seg=1.):
    """(object, bone, kind) for everything that isn't skin."""
    out = []; n = lambda k: max(8, int(k * seg))
    def keep(kind, bone, bevel=0.):
        o = bpy.context.object
        if bevel and seg >= .5: b = o.modifiers.new("b", "BEVEL"); b.width = bevel; b.segments = 3 if seg >= 1 else 1; b.limit_method = "ANGLE"
        bpy.ops.object.shade_smooth_by_angle(angle=.6) if hasattr(bpy.ops.object, "shade_smooth_by_angle") else None; o["kind"], o["bone"] = kind, bone; out.append(o); return o
    def disc(at, axis, r, depth, kind, bone, bevel=.0008, v=48):
        bpy.ops.mesh.primitive_cylinder_add(vertices=n(v), radius=r, depth=depth, location=at); o = bpy.context.object; o.rotation_euler = Vector(axis).to_track_quat("Z", "Y").to_euler(); return keep(kind, bone, bevel)
    def ring(at, axis, r, t, kind, bone, v=56): bpy.ops.mesh.primitive_torus_add(major_radius=r, minor_radius=t, major_segments=n(v), minor_segments=max(4, int(12 * seg)), location=at); o = bpy.context.object; o.rotation_euler = Vector(axis).to_track_quat("Z", "Y").to_euler(); return keep(kind, bone)
    c = Vector(q["lens"]); ax = Vector((0, -1, .10)).normalized(); c = Vector((0, q["lensY"] if "lensY" in q else LENS_Y, c.z))
    disc(c + ax * .002, ax, .0355, .020, 0, "chest", .002); ring(c + ax * .0125, ax, .0315, .0032, 5, "chest"); ring(c + ax * .0125, ax, .0245, .0021, 3, "chest"); disc(c + ax * .0115, ax, .0205, .004, 0, "chest", .001)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=n(32), ring_count=n(16), radius=.0235, location=c - ax * .0035); o = bpy.context.object; o.scale = (1, 1, 1); keep(4, "chest")
    for s in (1, -1):
        e = Vector((s * EAR_X, -.030, 1.690)); a = Vector((s, -.10, .06)).normalized(); disc(e + a * .001, a, .0245, .014, 0, "head", .0015); ring(e + a * .0075, a, .0205, .0026, 2, "head"); disc(e + a * .008, a, .0125, .004, 5, "head", .001); disc(e + a * .0098, a, .0035, .0015, 3, "head", .0003, 20)
        i = Vector(q["eyeL"] if s > 0 else q["eyeR"]); look = Vector((s * -.015, -1, 0)).normalized(); r = EYE_R
        bpy.ops.mesh.primitive_uv_sphere_add(segments=n(32), ring_count=n(20), radius=r, location=i); keep(4, "head"); ring(i + look * (r * .905), look, r * .40, r * .070, 3, "head", 32)
    # pivots, pistons, boots
    rod = lambda a, b, r, kind, bone, v=14: disc((Vector(a) + Vector(b)) / 2, Vector(b) - Vector(a), r, (Vector(b) - Vector(a)).length, kind, bone, 0, v)
    sh, el, wr, hip, kn, an = [Vector(v) for v in q["limbs"]]; m = lambda v, s: Vector((v.x * s, v.y, v.z)); X = q["X"]
    for s, side in ((1, ".L"), (-1, ".R")):
        hinge = (el - sh).cross(wr - el).normalized(); hinge = Vector((hinge.x * s, hinge.y, hinge.z))
        for e in (1, -1): c_ = m(el, s) + hinge * e * .036; disc(c_, hinge * e, .0205, .014, 0, "fore" + side, .0015, 32); disc(c_ + hinge * e * .0075, hinge * e, .0125, .004, 5, "fore" + side, .001, 24)
        for e in (1, -1): c_ = m(kn, s) + Vector((s * e * .049, .006, 0)); disc(c_, (e * s, 0, 0), .028, .016, 0, "shin" + side, .002, 36); disc(c_ + Vector((s * e * .009, 0, 0)), (e * s, 0, 0), .0165, .004, 5, "shin" + side, .001, 28)
        def on(z, deg, r):                      # a point on the skin at this height and angle from the front, standing out by r
            a = math.radians(deg); v = X[(np.abs(X[:, 2] - z) < .006) & (np.abs(X[:, 0]) < .20)]; g = np.arctan2(v[:, 0], -(v[:, 1] - .012)); w_ = v[np.abs(g - a) < .12]; R_ = np.hypot(w_[:, 0], w_[:, 1] - .012).max() + r; return Vector((s * math.sin(a) * R_, .012 - math.cos(a) * R_, z))
        rod(on(1.050, 78, .004), on(1.135, 80, .004), .0085, 0, "waist"); rod(on(1.130, 80, .004), on(1.205, 82, .004), .0050, 5, "waist"); disc(on(1.050, 78, .006), (s, -.2, 0), .013, .012, 5, "waist", .001, 20); disc(on(1.208, 82, .004), (s, -.2, 0), .011, .012, 5, "waist", .001, 20)
        # the boot: one smooth shape around the foot, cut into heel, instep and toe with the same gaps as everywhere else
        pts = X[(X[:, 0] * s > .1) & (X[:, 2] < .088) & (X[:, 1] < .075)][::7]; mid = pts.mean(0)
        for lo, hi, kind, bone, z0, grow in ((-9, 9, 1, "foot", -9, 1.03),) if seg < .5 else ((.006, 9, 1, "foot", .013, 1.035), (-.134, -.003, 1, "foot", .013, 1.035), (-9, -.143, 1, "toe", .013, 1.035), (-9, 9, 0, "foot", -9, .985)):
            bm = bmesh.new(); [bm.verts.new(((v[0] - mid[0]) * grow + mid[0], (v[1] - mid[1]) * grow + mid[1], max(v[2] * (grow if kind else .96), .0))) for v in pts]; h = bmesh.ops.convex_hull(bm, input=bm.verts); bmesh.ops.delete(bm, geom=list({v for v in h["geom_interior"] + h["geom_unused"] if isinstance(v, bmesh.types.BMVert)}), context="VERTS")
            bmesh.ops.dissolve_limit(bm, angle_limit=.05 if seg >= 1 else .22 if seg >= .5 else .5, verts=bm.verts, edges=bm.edges); bmesh.ops.triangulate(bm, faces=bm.faces)
            for co, no in (((0, lo, 0), (0, -1, 0)), ((0, hi, 0), (0, 1, 0)), ((0, 0, z0), (0, 0, -1)), ((0, 0, .074 if kind else .080), (0, 0, 1))):
                if abs(co[1]) > 5 or co[2] < -5: continue
                g = bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], plane_co=co, plane_no=no, clear_outer=True)["geom_cut"]; e = [q_ for q_ in g if isinstance(q_, bmesh.types.BMEdge)]
                if e: bmesh.ops.contextual_create(bm, geom=e)
            me = bpy.data.meshes.new("boot"); bmesh.ops.recalc_face_normals(bm, faces=bm.faces); bm.to_mesh(me); bm.free(); o = bpy.data.objects.new("boot", me); bpy.context.scene.collection.objects.link(o); bpy.context.view_layer.objects.active = o; bpy.ops.object.select_all(action="DESELECT"); o.select_set(True); keep(kind, bone + side, .0028 if kind else 0)
    return out
LENS_Y, EYE_R, EAR_X = -.150, .0135, .066
