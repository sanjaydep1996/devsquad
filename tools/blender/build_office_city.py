"""Builds the DevSquad office's furniture and floors, and the city outside its windows, in Blender.

Run from the repository root (Blender 4.2 or later, free), or with the `bpy` module from PyPI:

    blender -b --factory-startup -P tools/blender/build_office_city.py
    python3.11 tools/blender/build_office_city.py            # after `pip install bpy`

To build one part, name it: `... -P tools/blender/build_office_city.py -- furniture` (or `floors`, `facades`, `city`).

Writes:
  devsquad/web/models/office/furniture.glb
      desk (frame, drawer unit, privacy screen, monitor, keyboard, mouse), task chair, snake plant, fiddle-leaf fig,
      three-seat and two-seat sofas, coffee table, meeting table and floor lamp. In metres, each at the size the page
      already gives its box version, so the page swaps one for the other in place. Cycles bakes ambient occlusion into
      the vertex colours: the contact shadows under keys, in drawer gaps and between cushions.
  devsquad/web/models/office/{oak,carpet}_{color,normal}.webp
      seamless floor textures: oak planks with grain and joints, and carpet tiles laid in alternate directions.
  devsquad/web/models/city/facade_{0,1,2}_{color,emit,normal}.webp
      office tower facades (lit grid, LED bands, dark glass). Each 24 m x 84 m tile (8 bays x 24 floors) is modelled in
      3D with mullions, slabs, recessed glass and lit rooms, then baked onto a flat plane.
  devsquad/web/models/city/city.glb
      the tall tower (three wings whose setbacks climb in a spiral, then a spire) and a rooftop kit (parapet, plant room,
      chillers, mast) that the page puts on every tower.

These are the look only: what each agent does, and every number in the office, still comes from DevSquad.
Output is deterministic: the same script gives the same files.
"""

import math
import pathlib
import random
import sys

import bpy                            # first: with the bpy module from PyPI, bmesh comes with it
import bmesh
import numpy as np
from mathutils import Matrix

ROOT = pathlib.Path.cwd()
OFFICE = ROOT / "devsquad" / "web" / "models" / "office"
CITY = ROOT / "devsquad" / "web" / "models" / "city"

# The page's 3D view is y-up with the windows towards -z; Blender is z-up. Models are written in the page's
# coordinates and turned into Blender's just before they become objects (the glTF export turns them back).
TO_BLENDER = Matrix.Rotation(math.radians(90), 4, "X")


# ---------------------------------------------------------------- scene and materials

def reset_scene(samples=64):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    try:
        scene.render.engine = "CYCLES"
    except TypeError as e:
        sys.exit(f"Cycles is needed for baking: {e}")
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_denoising = False
    scene.world = bpy.data.worlds.new("World")
    return scene


def linear(*srgb):
    """Shades are picked as on screen (sRGB); Blender works in linear light."""
    return tuple(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in srgb)


def hexcolor(h):
    h = h.lstrip("#")
    return linear(*(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)))


def principled(mat):
    return next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")


def material(name, color, rough=0.5, metal=0.0, emit=None, strength=0.0, two_sided=False):
    m = bpy.data.materials.new(name)
    try:
        m.use_nodes = True           # always on (and deprecated) from Blender 5
    except (AttributeError, TypeError):
        pass
    bsdf = principled(m)
    bsdf.inputs["Base Color"].default_value = (*(hexcolor(color) if isinstance(color, str) else color), 1.0)
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = metal
    if emit is not None:
        bsdf.inputs["Emission Color"].default_value = (*hexcolor(emit), 1.0)
        bsdf.inputs["Emission Strength"].default_value = strength
    m.use_backface_culling = not two_sided      # the glTF export writes doubleSided from this
    return m


def office_materials():
    specs = {
        "desk_top": ("#F3F2EF", 0.42), "desk_white": ("#ECEBE8", 0.45), "frame": ("#1B1D21", 0.45, 0.6),
        "metal_alu": ("#C9CDD3", 0.3, 0.9), "screen_fabric": ("#B8BDC4", 0.95),
        "monitor_metal": ("#2E3034", 0.32, 0.85), "monitor_back": ("#1C1D21", 0.45), "bezel": ("#0B0C0E", 0.35),
        "screen_glass": ("#030405", 0.05), "kb_base": ("#3A3C40", 0.38, 0.8), "keycap": ("#141518", 0.55),
        "mouse": ("#1A1B1E", 0.3), "pad": ("#33363C", 0.95),
        "chair_fabric": ("#2D3036", 0.95), "chair_mesh": ("#24262B", 0.85), "chair_frame": ("#18191C", 0.5),
        "chair_base": ("#202125", 0.35, 0.6), "chrome": ("#DADDE2", 0.12, 1.0),
        "pot_dark": ("#34363A", 0.6), "pot_light": ("#E4E1DA", 0.5), "soil": ("#2E2219", 1.0), "bark": ("#5A4632", 0.8),
        "sofa_fabric": ("#4E6680", 1.0), "pillow_rust": ("#C2703F", 1.0), "pillow_cream": ("#E6DFD0", 1.0),
        "pillow_slate": ("#5C7A8C", 1.0), "walnut": ("#5C3A22", 0.38), "book_blue": ("#2F4B6B", 0.8),
        "book_sand": ("#C9B79C", 0.8), "brass": ("#B8925A", 0.3, 1.0),
    }
    mats = {name: material(name, *spec) for name, spec in specs.items()}
    # Leaves take their colour from the vertex colours (variegation x baked shade), so their base is white
    mats["leaf_snake"] = material("leaf_snake", "#FFFFFF", 0.45, two_sided=True)
    mats["leaf_fig"] = material("leaf_fig", "#FFFFFF", 0.32, two_sided=True)
    mats["lamp_shade"] = material("lamp_shade", "#EFE7D8", 0.9, emit="#FFD9A0", strength=0.0)
    return mats


# ---------------------------------------------------------------- modelling helpers

def transform(at=(0, 0, 0), rot=(0, 0, 0)):
    """Place a part in the page's coordinates: turn about z, then x, then y (yaw), then move."""
    rx, ry, rz = rot
    return Matrix.Translation(at) @ Matrix.Rotation(ry, 4, "Y") @ Matrix.Rotation(rx, 4, "X") @ Matrix.Rotation(rz, 4, "Z")


class Kit:
    """Collects the parts of one model as objects with their own modifiers; finish() joins them into one mesh."""

    def __init__(self, name):
        self.name = name
        self.parts = []

    def _object(self, bm, mat, bevel=0.0, segs=3, subsurf=0, solidify=0.0):
        bmesh.ops.transform(bm, matrix=TO_BLENDER, verts=bm.verts)
        me = bpy.data.meshes.new(f"{self.name}.part{len(self.parts)}")
        bm.to_mesh(me)
        bm.free()
        me.materials.append(mat)
        ob = bpy.data.objects.new(me.name, me)
        bpy.context.scene.collection.objects.link(ob)
        if solidify:
            m = ob.modifiers.new("solidify", "SOLIDIFY")
            m.thickness, m.offset = solidify, 0.0
        if bevel:
            m = ob.modifiers.new("bevel", "BEVEL")
            m.width, m.segments, m.limit_method = bevel, segs, "ANGLE"
        if subsurf:
            m = ob.modifiers.new("subsurf", "SUBSURF")
            m.levels = m.render_levels = subsurf
        self.parts.append(ob)
        return ob

    def box(self, size, at, mat, bevel=0.0, segs=3, rot=(0, 0, 0), taper=1.0, subsurf=0):
        """A box of size (w, h, d); `taper` scales its top face."""
        w, h, d = size
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=1.0)
        for v in bm.verts:
            k = taper if v.co.y > 0 else 1.0
            v.co = (v.co.x * w * k, v.co.y * h, v.co.z * d * k)
        bmesh.ops.transform(bm, matrix=transform(at, rot), verts=bm.verts)
        return self._object(bm, mat, bevel, segs, subsurf)

    def boxes(self, items, mat):
        """Many plain boxes in one part: [(size, at), ...]."""
        bm = bmesh.new()
        for (w, h, d), at in items:
            geom = bmesh.ops.create_cube(bm, size=1.0)
            verts = geom["verts"]
            for v in verts:
                v.co = (v.co.x * w + at[0], v.co.y * h + at[1], v.co.z * d + at[2])
        return self._object(bm, mat)

    def cyl(self, r_bottom, r_top, h, at, mat, n=24, rot=(0, 0, 0), bevel=0.0, segs=2):
        bm = bmesh.new()
        bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=n, radius1=r_bottom, radius2=r_top, depth=h)
        bmesh.ops.transform(bm, matrix=transform(at, rot) @ Matrix.Rotation(math.radians(-90), 4, "X"), verts=bm.verts)
        return self._object(bm, mat, bevel, segs)

    def sphere(self, r, at, mat, scale=(1, 1, 1), rot=(0, 0, 0), seg=20, rings=12):
        """A UV sphere from explicit lists: Blender's own generator orders its faces differently from run to run."""
        verts = [(0.0, r, 0.0)]
        for j in range(1, rings):
            phi = math.pi * j / rings
            for i in range(seg):
                a = 2 * math.pi * i / seg
                verts.append((r * math.sin(phi) * math.cos(a), r * math.cos(phi), r * math.sin(phi) * math.sin(a)))
        verts.append((0.0, -r, 0.0))
        bottom, ring = len(verts) - 1, lambda j, i: 1 + (j - 1) * seg + i % seg
        faces = [(0, ring(1, i + 1), ring(1, i)) for i in range(seg)]
        faces += [(ring(j, i), ring(j, i + 1), ring(j + 1, i + 1), ring(j + 1, i)) for j in range(1, rings - 1) for i in range(seg)]
        faces += [(ring(rings - 1, i), ring(rings - 1, i + 1), bottom) for i in range(seg)]
        out = []
        for f in faces:                          # wind every face outwards
            p = [verts[k] for k in f]
            u = [p[1][c] - p[0][c] for c in range(3)]
            w = [p[2][c] - p[0][c] for c in range(3)]
            n = (u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0])
            centre = [sum(q[c] for q in p) for c in range(3)]
            out.append(f if sum(n[c] * centre[c] for c in range(3)) > 0 else f[::-1])
        verts = [(x * scale[0], y * scale[1], z * scale[2]) for x, y, z in verts]
        return self.mesh(verts, out, mat, at, rot, recalc=False)

    def torus(self, R, r, at, mat, n=48, m=10):
        verts, faces = [], []
        for i in range(n):
            a = 2 * math.pi * i / n
            for j in range(m):
                b = 2 * math.pi * j / m
                rr = R + r * math.cos(b)
                verts.append((rr * math.cos(a), r * math.sin(b), rr * math.sin(a)))
        for i in range(n):
            for j in range(m):
                i2, j2 = (i + 1) % n, (j + 1) % m
                faces.append((i * m + j, i * m + j2, i2 * m + j2, i2 * m + j))
        return self.mesh(verts, faces, mat, at)

    def mesh(self, verts, faces, mat, at=(0, 0, 0), rot=(0, 0, 0), bevel=0.0, segs=2, solidify=0.0, layers=None, recalc=True):
        """Any shape from vertices and faces. `layers` gives float values per vertex, e.g. {"leaf_edge": [...]}"""
        bm = bmesh.new()
        made = {name: bm.verts.layers.float.new(name) for name in (layers or {})}   # layers before vertices
        bv = [bm.verts.new(v) for v in verts]
        for f in faces:
            bm.faces.new([bv[i] for i in f])
        for name, values in (layers or {}).items():
            for v, value in zip(bv, values):
                v[made[name]] = value
        if recalc:
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bmesh.ops.transform(bm, matrix=transform(at, rot), verts=bm.verts)
        return self._object(bm, mat, bevel, segs, solidify=solidify)

    def prism(self, ring, y0, y1, mat, bevel=0.0):
        """A flat-topped solid from a counter-clockwise outline in (x, z)."""
        n = len(ring)
        verts = [(x, y0, z) for x, z in ring] + [(x, y1, z) for x, z in ring]
        faces = [tuple(range(n)), tuple(range(2 * n - 1, n - 1, -1))]
        faces += [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)]
        return self.mesh(verts, faces, mat, bevel=bevel)

    def finish(self, max_edge=0.1):
        bpy.ops.object.select_all(action="DESELECT")
        for p in self.parts:
            p.select_set(True)
        bpy.context.view_layer.objects.active = self.parts[0]
        bpy.ops.object.convert(target="MESH")              # applies the bevels, subdivisions and thickness
        bpy.ops.object.join()
        ob = bpy.context.view_layer.objects.active
        ob.name = ob.data.name = self.name
        me = ob.data
        # Enough vertices for the baked shade to show where one part meets another
        bm = bmesh.new()
        bm.from_mesh(me)
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
        for _ in range(7):
            long = [e for e in bm.edges if e.calc_length() > max_edge]
            if not long:
                break
            bmesh.ops.subdivide_edges(bm, edges=long, cuts=1, use_grid_fill=True)
        bm.to_mesh(me)
        bm.free()
        me.shade_smooth()
        me.set_sharp_from_angle(angle=math.radians(40))   # curves stay smooth, box edges stay crisp
        return ob


# ---------------------------------------------------------------- furniture (page coordinates, metres)

def desk(M):
    """The workstation: its origin is the middle of the desk on the floor; the person sits on the +z side."""
    k = Kit("desk")
    k.box((2.3, 0.028, 1.05), (0, 0.751, 0), M["desk_top"], bevel=0.004, segs=2)
    for sx in (-1.08, 1.08):
        for sz in (-0.47, 0.47):
            k.box((0.06, 0.70, 0.04), (sx, 0.385, sz), M["frame"], bevel=0.004, segs=2)
            k.cyl(0.018, 0.016, 0.02, (sx, 0.01, sz), M["frame"], n=16)                     # levelling feet
        k.box((0.05, 0.035, 0.98), (sx, 0.7195, 0), M["frame"], bevel=0.004, segs=2)      # rail under the top
        k.box((0.06, 0.03, 1.0), (sx, 0.035, 0), M["frame"], bevel=0.004, segs=2)          # foot rail
    k.box((2.1, 0.05, 0.03), (0, 0.712, -0.47), M["frame"], bevel=0.004, segs=2)           # back beam
    # Cable tray under the back of the desk
    k.boxes([((1.5, 0.005, 0.15), (0, 0.6, -0.3)), ((1.5, 0.07, 0.005), (0, 0.635, -0.375)),
             ((1.5, 0.07, 0.005), (0, 0.635, -0.225)), ((0.02, 0.1, 0.02), (-0.6, 0.65, -0.37)),
             ((0.02, 0.1, 0.02), (0.6, 0.65, -0.37))], M["frame"])
    # Drawer unit on castors: a body, three fronts with gaps between them, bar handles
    px, pz = 0.78, 0.11
    k.box((0.42, 0.55, 0.56), (px, 0.31, pz), M["desk_white"], bevel=0.004, segs=2)
    for y0, y1 in ((0.42, 0.582), (0.262, 0.414), (0.04, 0.256)):
        k.box((0.412, y1 - y0, 0.018), (px, (y0 + y1) / 2, pz + 0.289), M["desk_white"], bevel=0.003, segs=2)
        k.box((0.28, 0.012, 0.014), (px, y1 - 0.03, pz + 0.311), M["metal_alu"], bevel=0.004, segs=2)
        for hx in (-0.12, 0.12):
            k.box((0.012, 0.012, 0.016), (px + hx, y1 - 0.03, pz + 0.3), M["metal_alu"])
    for cx in (-0.17, 0.17):
        for cz in (-0.22, 0.22):
            k.cyl(0.017, 0.017, 0.016, (px + cx, 0.018, pz + cz), M["frame"], n=16, rot=(0, 0, math.pi / 2))
    # Fabric privacy screen on two clamps along the back edge
    k.box((2.2, 0.34, 0.024), (0, 0.95, -0.515), M["screen_fabric"], bevel=0.008, segs=3)
    for bx in (-0.75, 0.75):
        k.box((0.05, 0.09, 0.012), (bx, 0.775, -0.53), M["metal_alu"], bevel=0.003)
        k.box((0.05, 0.02, 0.06), (bx, 0.727, -0.5), M["metal_alu"], bevel=0.003)
    # Monitor: base, neck, housing, bezel and glass. The page lays its live screen 5 mm in front of the glass.
    k.box((0.25, 0.012, 0.18), (-0.1, 0.771, -0.27), M["monitor_metal"], bevel=0.005, segs=3)
    k.box((0.05, 0.363, 0.022), (-0.1, 0.9585, -0.314), M["monitor_metal"], bevel=0.006, segs=2)
    k.box((0.84, 0.47, 0.02), (-0.1, 1.18, -0.2675), M["monitor_back"], bevel=0.006, segs=3)
    k.box((0.34, 0.24, 0.026), (-0.1, 1.16, -0.288), M["monitor_back"], bevel=0.01, segs=3)
    k.box((0.86, 0.5, 0.008), (-0.1, 1.18, -0.2535), M["bezel"], bevel=0.003, segs=2)
    k.box((0.815, 0.455, 0.002), (-0.1, 1.18, -0.2485), M["screen_glass"])
    # Keyboard, mouse and mat
    k.box((0.44, 0.01, 0.13), (-0.1, 0.77, 0.14), M["kb_base"], bevel=0.003, segs=2)
    keys = []
    for row in range(5):
        z = 0.14 - 0.047 + row * 0.0235
        cols = range(15) if row < 4 else [c for c in range(15) if c < 4 or c > 10]
        keys += [((0.019, 0.004, 0.019), (-0.1 - 0.1925 + c * 0.0275, 0.777, z)) for c in cols]
    keys.append(((0.17, 0.004, 0.019), (-0.1 - 0.1925 + 7 * 0.0275, 0.777, 0.14 + 0.047)))     # space bar
    k.boxes(keys, M["keycap"])
    k.box((0.25, 0.003, 0.2), (0.32, 0.7665, 0.15), M["pad"], bevel=0.0015, segs=1)
    k.sphere(1.0, (0.32, 0.768, 0.16), M["mouse"], scale=(0.032, 0.018, 0.055))
    return k.finish(max_edge=0.22)


def chair(M):
    """Task chair facing +z, seat top at 0.51 m: five-star base on castors, gas lift, cushion, curved mesh back, arms."""
    k = Kit("chair")
    k.cyl(0.045, 0.04, 0.06, (0, 0.1, 0), M["chair_base"], n=20, bevel=0.006)
    for i in range(5):
        a = 2 * math.pi * i / 5
        k.box((0.05, 0.035, 0.29), (math.sin(a) * 0.17, 0.088, math.cos(a) * 0.17), M["chair_base"],
              bevel=0.008, segs=2, rot=(0.1, a, 0), taper=0.8)
        k.box((0.03, 0.035, 0.04), (math.sin(a) * 0.305, 0.055, math.cos(a) * 0.305), M["chair_frame"], bevel=0.005, rot=(0, a, 0))
        k.cyl(0.025, 0.025, 0.03, (math.sin(a) * 0.315, 0.025, math.cos(a) * 0.315), M["chair_frame"], n=16,
              rot=(0, a, math.pi / 2), bevel=0.004)
    k.cyl(0.022, 0.022, 0.2, (0, 0.23, 0), M["chrome"], n=20)
    k.cyl(0.035, 0.03, 0.13, (0, 0.165, 0), M["chair_frame"], n=20, bevel=0.004)
    k.box((0.2, 0.05, 0.22), (0, 0.38, -0.02), M["chair_frame"], bevel=0.008)
    k.box((0.012, 0.012, 0.12), (0.12, 0.37, 0.05), M["chair_frame"], bevel=0.004)
    k.box((0.5, 0.025, 0.48), (0, 0.418, 0), M["chair_frame"], bevel=0.01)
    k.box((0.49, 0.075, 0.47), (0, 0.468, 0.005), M["chair_fabric"], bevel=0.035, segs=4)
    # The back: a curved panel that wraps forward at the sides and bulges at the lumbar, leaning back a little
    nx, ny, verts, faces = 12, 14, [], []
    for j in range(ny + 1):
        v = j / ny
        for i in range(nx + 1):
            u = i / nx - 0.5
            width = 0.42 + 0.05 * math.sin(math.pi * v)
            z = 0.07 * (2 * u) ** 2 + 0.03 * math.sin(math.pi * min(1.0, max(0.0, (v - 0.05) / 0.55)))
            verts.append((u * width, v * 0.6, z))
    for j in range(ny):
        for i in range(nx):
            a = j * (nx + 1) + i
            faces.append((a, a + 1, a + nx + 2, a + nx + 1))
    k.mesh(verts, faces, M["chair_mesh"], at=(0, 0.6, -0.29), rot=(-0.12, 0, 0), solidify=0.028, bevel=0.008, segs=2)
    k.box((0.07, 0.34, 0.03), (0, 0.6, -0.31), M["chair_frame"], bevel=0.01, rot=(-0.1, 0, 0))
    k.box((0.34, 0.08, 0.03), (0, 0.74, -0.265), M["chair_fabric"], bevel=0.012, rot=(-0.12, 0, 0))
    for sx in (-0.265, 0.265):
        k.box((0.04, 0.025, 0.16), (sx * 0.9, 0.415, -0.02), M["chair_frame"], bevel=0.006)
        k.box((0.035, 0.24, 0.05), (sx, 0.54, -0.03), M["chair_frame"], bevel=0.006)
        k.box((0.075, 0.028, 0.25), (sx, 0.672, 0.0), M["chair_frame"], bevel=0.012, segs=3)
    return k.finish(max_edge=0.14)


def pot(k, M, mat, r_bottom, r_top, h):
    k.cyl(r_bottom, r_top, h, (0, h / 2, 0), M[mat], n=48, bevel=0.01)
    k.torus(r_top - 0.008, 0.014, (0, h - 0.005, 0), M[mat])
    k.cyl(r_top - 0.02, r_top - 0.02, 0.012, (0, h - 0.004, 0), M["soil"], n=40)


def blade(k, M, length, width, lean, yaw, r0, twist, bend):
    """A snake-plant leaf: a strip folded along its midrib, tapering to a point, leaning out and twisting."""
    segs, verts, faces, edge, along = 22, [], [], [], []
    for i in range(segs + 1):
        t = i / segs
        w = width * math.sin(math.pi * min(1.0, 0.08 + t * 0.92)) ** 0.45 * (1 - t ** 4)
        cx = math.sin(lean) * length * t + bend * length * t * t
        cy = math.cos(lean) * length * t
        ang = twist * t
        wv = (math.sin(ang), 0.0, math.cos(ang))
        fv = (math.cos(ang), 0.0, -math.sin(ang))
        for s in (-1, -0.85, 0, 0.85, 1):                 # the outer pair is the narrow yellow margin
            off, fold = s * w / 2, 0.006 * (1 - abs(s))
            verts.append((cx + wv[0] * off + fv[0] * fold, cy, wv[2] * off + fv[2] * fold))
            edge.append(abs(s))
            along.append(t)
    for i in range(segs):
        a = i * 5
        faces += [(a + j, a + j + 1, a + j + 6, a + j + 5) for j in range(4)]
    k.mesh(verts, faces, M["leaf_snake"], at=(math.cos(yaw) * r0, 0.49, -math.sin(yaw) * r0), rot=(0, yaw, 0),
           layers={"leaf_edge": edge, "leaf_t": along})


def snake_plant(M):
    k = Kit("plant_snake")
    pot(k, M, "pot_dark", 0.2, 0.26, 0.5)
    rnd = random.Random(7)
    for i in range(24):
        yaw = i * 2.39996 + rnd.random() * 0.4                     # golden-angle spread
        blade(k, M, length=0.55 + rnd.random() * 0.65, width=0.06 + rnd.random() * 0.035,
              lean=0.04 + rnd.random() * 0.3, yaw=yaw, r0=0.03 + rnd.random() * 0.12,
              twist=(rnd.random() - 0.5) * 1.6, bend=rnd.random() * 0.12)
    return k.finish(max_edge=0.25)


def fig_leaf(k, M, base, direction, up, size, roll):
    """A fiddle-leaf fig leaf: wide near the tip, edges curling down, along `direction` from `base`."""
    nl, nw, verts, faces, edge, along = 8, 4, [], [], [], []
    d = np.array(direction) / np.linalg.norm(direction)
    side = np.cross(d, up)
    side = side / (np.linalg.norm(side) or 1)
    normal = np.cross(side, d)
    side = side * math.cos(roll) + normal * math.sin(roll)
    normal = np.cross(side, d)
    for i in range(nl + 1):
        t = i / nl
        half = size * 0.36 * (0.35 + 0.65 * t ** 0.7) * math.sin(math.pi * min(1.0, 0.06 + t * 0.94)) ** 0.6
        for j in range(nw + 1):
            s = j / nw * 2 - 1
            p = np.array(base) + d * size * t + side * s * half + normal * (0.012 * (1 - s * s) - 0.01 * s * s)
            verts.append(tuple(p))
            edge.append(abs(s))
            along.append(t)
    for i in range(nl):
        for j in range(nw):
            a = i * (nw + 1) + j
            faces.append((a, a + 1, a + nw + 2, a + nw + 1))
    k.mesh(verts, faces, M["leaf_fig"], layers={"leaf_edge": edge, "leaf_t": along})


def fig_plant(M):
    k = Kit("plant_fig")
    pot(k, M, "pot_light", 0.22, 0.24, 0.48)
    rnd = random.Random(11)
    for stem in range(3):
        yaw = stem * 2.1 + 0.4
        lean = 0.06 + stem * 0.05
        height = 1.05 + stem * 0.18
        base = np.array([math.cos(yaw) * 0.05, 0.47, -math.sin(yaw) * 0.05])
        axis = np.array([math.cos(yaw) * math.sin(lean), math.cos(lean), -math.sin(yaw) * math.sin(lean)])
        top = base + axis * height
        mid = (base + top) / 2
        k.cyl(0.016, 0.01, height, tuple(mid), M["bark"], n=10, rot=(0, yaw + math.pi / 2, -lean))
        for j in range(11):
            t = 0.35 + 0.65 * j / 10
            at = base + axis * height * t
            a = yaw + j * 2.4 + rnd.random() * 0.5
            out = np.array([math.cos(a), 0.0, -math.sin(a)])
            pitch = 0.35 + rnd.random() * 0.5 + (0.3 if j > 8 else 0.0)
            direction = out * math.cos(pitch) + np.array([0, 1.0, 0]) * math.sin(pitch)
            fig_leaf(k, M, tuple(at + out * 0.015), tuple(direction), np.array([0, 1.0, 0]),
                     size=0.22 + rnd.random() * 0.1, roll=(rnd.random() - 0.5) * 0.6)
    return k.finish(max_edge=0.25)


def sofa(M, name, width, seats, pillows):
    """Back along +z, seat height 0.42 m, depth 0.95 m."""
    k = Kit(name)
    depth, arm = 0.95, 0.2
    xs = (-width / 2 + 0.12, width / 2 - 0.12) + ((0.0,) if width > 3 else ())
    for x in xs:
        for z in (-depth / 2 + 0.12, depth / 2 - 0.12):
            k.cyl(0.02, 0.028, 0.07, (x, 0.035, z), M["walnut"], n=16)
    k.box((width, 0.2, depth), (0, 0.17, 0), M["sofa_fabric"], bevel=0.03)
    for sx in (-1, 1):
        k.box((arm, 0.6, depth), (sx * (width / 2 - arm / 2), 0.37, 0), M["sofa_fabric"], bevel=0.07, segs=4)
    inner = width - 2 * arm
    k.box((inner + 0.02, 0.5, 0.2), (0, 0.47, depth / 2 - 0.1), M["sofa_fabric"], bevel=0.04)
    cw = inner / seats
    for i in range(seats):
        x = -inner / 2 + cw * (i + 0.5)
        k.box((cw - 0.012, 0.15, 0.72), (x, 0.345, -0.08), M["sofa_fabric"], bevel=0.06, segs=3)
        k.box((cw - 0.02, 0.48, 0.18), (x, 0.66, 0.19), M["sofa_fabric"], bevel=0.07, segs=3, rot=(0.14, 0, 0))
    for x, mat, yaw in pillows:
        k.box((0.45, 0.42, 0.12), (x, 0.62, 0.04), M[mat], bevel=0.05, segs=3, rot=(0.28, yaw, 0), subsurf=1)
    return k.finish(max_edge=0.25)


def coffee_table(M):
    k = Kit("coffee_table")
    k.cyl(0.62, 0.62, 0.035, (0, 0.4275, 0), M["walnut"], n=72, bevel=0.008)
    k.cyl(0.05, 0.07, 0.37, (0, 0.225, 0), M["frame"], n=24, bevel=0.004)
    k.cyl(0.26, 0.26, 0.025, (0, 0.0125, 0), M["frame"], n=48, bevel=0.005)
    k.box((0.24, 0.03, 0.17), (-0.25, 0.46, 0.12), M["book_blue"], bevel=0.003, rot=(0, 0.2, 0))
    k.box((0.21, 0.026, 0.15), (-0.24, 0.488, 0.12), M["book_sand"], bevel=0.003, rot=(0, 0.45, 0))
    return k.finish(max_edge=0.2)


def meeting_table(M):
    """A 4.2 m x 1.5 m table with round ends, top at 0.775 m, on two trestles, with a power module in the middle."""
    k = Kit("meeting_table")
    half, r, ring = 2.1, 0.75, []
    for end, cx in ((1, half - r), (-1, -(half - r))):
        for i in range(25):
            a = -math.pi / 2 + math.pi * i / 24
            ring.append((cx + end * r * math.cos(a), -end * r * math.sin(a)))
    k.prism(ring[::-1], 0.735, 0.775, M["walnut"], bevel=0.006)
    for sx in (-1.3, 1.3):
        k.box((0.06, 0.70, 0.8), (sx, 0.385, 0), M["frame"], bevel=0.005)
        k.box((0.09, 0.025, 0.95), (sx, 0.0125, 0), M["frame"], bevel=0.005)
        k.box((0.07, 0.03, 0.9), (sx, 0.72, 0), M["frame"], bevel=0.005)
    k.box((2.6, 0.06, 0.04), (0, 0.68, 0), M["frame"], bevel=0.005)
    k.box((0.32, 0.004, 0.12), (0, 0.777, 0), M["metal_alu"], bevel=0.002, segs=1)
    return k.finish(max_edge=0.25)


def floor_lamp(M):
    k = Kit("floor_lamp")
    k.cyl(0.17, 0.17, 0.02, (0, 0.01, 0), M["frame"], n=48, bevel=0.004)
    k.cyl(0.011, 0.011, 1.58, (0, 0.81, 0), M["brass"], n=16)
    k.cyl(0.24, 0.21, 0.3, (0, 1.72, 0), M["lamp_shade"], n=48, bevel=0.003)
    return k.finish(max_edge=0.2)


# ---------------------------------------------------------------- baking shade into vertex colours

def bake_ao(scene, ob, distance=0.25):
    """Cycles ambient occlusion into a vertex colour, then leaf colours on top: the page multiplies it by each base colour."""
    scene.world.light_settings.distance = distance
    me = ob.data
    attr = me.color_attributes.new("Col", "FLOAT_COLOR", "POINT")   # per vertex: corners would split every vertex
    me.color_attributes.active_color = attr
    me.color_attributes.render_color_index = me.color_attributes.active_color_index
    scene.render.bake.target = "VERTEX_COLORS"
    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.bake(type="AO", target="VERTEX_COLORS", use_selected_to_active=False)

    n = len(me.vertices)
    col = np.empty(n * 4, dtype=np.float32)
    attr.data.foreach_get("color", col)
    ao = col.reshape(n, 4)[:, 0]
    shade = 0.32 + 0.68 * np.power(np.clip(ao, 0, 1), 0.85)
    rgb = np.repeat(shade[:, None], 3, axis=1)

    # Leaves: variegation from where the vertex sits on the leaf
    vert_mat = np.zeros(n, dtype=np.int32)
    for p in me.polygons:
        vert_mat[list(p.vertices)] = p.material_index
    names = [m.name for m in me.materials]
    if "leaf_edge" in me.attributes:
        e = np.empty(n, dtype=np.float32)
        t = np.empty(n, dtype=np.float32)
        me.attributes["leaf_edge"].data.foreach_get("value", e)
        me.attributes["leaf_t"].data.foreach_get("value", t)
        for idx, name in enumerate(names):
            sel = vert_mat == idx
            if name == "leaf_snake":
                band = 0.5 + 0.5 * np.sin(t[sel] * 2 * math.pi * 9 + e[sel] * 4)
                inner = np.array(linear(0.10, 0.22, 0.09)) * (1 - band[:, None]) + np.array(linear(0.30, 0.42, 0.22)) * band[:, None]
                rim = np.array(linear(0.86, 0.80, 0.36))
                w = np.clip((e[sel] - 0.85) / 0.15, 0, 1)[:, None]
                rgb[sel] *= inner * (1 - w) + rim * w
            elif name == "leaf_fig":
                vein = np.clip(1 - e[sel] * 4, 0, 1)[:, None]
                leaf = np.array(linear(0.14, 0.30, 0.10)) * (1 - vein) + np.array(linear(0.45, 0.55, 0.28)) * vein
                rgb[sel] *= leaf * (0.85 + 0.15 * t[sel][:, None])
    out = np.ones((n, 4), dtype=np.float32)
    out[:, :3] = rgb
    attr.data.foreach_set("color", out.ravel())
    for name in ("leaf_edge", "leaf_t"):
        if name in me.attributes:
            me.attributes.remove(me.attributes[name])
    ob.hide_render = True             # finished models don't shade the next one


def build_furniture():
    OFFICE.mkdir(parents=True, exist_ok=True)
    scene = reset_scene(samples=96)
    scene.render.threads_mode, scene.render.threads = "FIXED", 1     # one thread: the same file on every run
    M = office_materials()
    floor = bpy.data.objects.new("floor", bpy.data.meshes.new("floor"))
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=6)
    bm.to_mesh(floor.data)
    bm.free()
    scene.collection.objects.link(floor)

    models = []
    builders = [lambda: desk(M), lambda: chair(M), lambda: snake_plant(M), lambda: fig_plant(M),
                lambda: sofa(M, "sofa", 3.4, 3, [(-0.95, "pillow_rust", 0.12), (0.1, "pillow_cream", -0.05),
                                                  (1.05, "pillow_slate", -0.1)]),
                lambda: sofa(M, "sofa_2", 2.3, 2, [(0.62, "pillow_cream", -0.1)]),
                lambda: coffee_table(M), lambda: meeting_table(M), lambda: floor_lamp(M)]
    for build in builders:
        ob = build()
        bake_ao(scene, ob, distance=0.35 if ob.name.startswith(("sofa", "meeting")) else 0.25)
        print(f"  {ob.name}: {len(ob.data.polygons)} faces, {len(ob.data.vertices)} vertices")
        models.append(ob)
    bpy.data.objects.remove(floor, do_unlink=True)
    export(models, OFFICE / "furniture.glb", vertex_colors=True)


# ---------------------------------------------------------------- floors (seamless: every pattern repeats exactly)

def periodic_noise(rng, size, scale):
    """Smooth noise that repeats at the image edges: white noise filtered in the frequency domain."""
    f = np.fft.fftfreq(size)
    fx, fy = np.meshgrid(f, f)
    spectrum = np.fft.fft2(rng.standard_normal((size, size))) * np.exp(-(fx ** 2 + fy ** 2) * (scale ** 2))
    n = np.real(np.fft.ifft2(spectrum))
    return (n - n.mean()) / (n.std() + 1e-9)


def normal_map(height, strength):
    gx = (np.roll(height, -1, 1) - np.roll(height, 1, 1)) / 2
    gy = (np.roll(height, -1, 0) - np.roll(height, 1, 0)) / 2
    n = np.dstack([-gx * strength, gy * strength, np.ones_like(height)])
    n /= np.linalg.norm(n, axis=2, keepdims=True)
    return n * 0.5 + 0.5


def oak_floor(size=1024):
    """Oak planks along the texture's width. On the page one tile covers 4.8 m, so the 20 rows are 24 cm planks."""
    rng = np.random.default_rng(3)
    rows = 20
    u = (np.arange(size) + 0.5) / size
    color = np.zeros((size, size, 3))
    height = np.zeros((size, size))
    fine = periodic_noise(rng, size, 380)
    for r in range(rows):
        y0, y1 = round(r * size / rows), round((r + 1) * size / rows)
        lengths = []
        while sum(lengths) < 1:
            lengths.append(0.25 + rng.random() * 0.25)
        lengths = np.array(lengths) / sum(lengths)
        ends = (rng.random() + np.cumsum(lengths)) % 1.0
        plank_of = np.searchsorted(np.sort(ends), u) % len(ends)
        tones = 0.86 + rng.random(len(ends)) * 0.22
        hues = (rng.random(len(ends)) - 0.5) * 0.06
        phase = rng.random(len(ends)) * 10
        v = (np.arange(y1 - y0) + 0.5) / (y1 - y0)
        vv, uu = np.meshgrid(v, u, indexing="ij")
        p = plank_of[None, :].repeat(len(v), 0)
        k1, k2 = rng.integers(1, 4), rng.integers(4, 9)
        grain = np.sin(2 * math.pi * (vv * (5 + phase[p] % 3) + 0.22 * np.sin(2 * math.pi * k1 * uu + phase[p])
                                      + 0.06 * np.sin(2 * math.pi * k2 * uu + 2 * phase[p])))
        streak = np.clip(grain, 0, 1) ** 6
        tone = tones[p] * (1 - 0.18 * streak) * (1 + 0.05 * fine[y0:y1])
        base = np.array([0.76, 0.58, 0.39])
        color[y0:y1] = base * tone[..., None] + np.dstack([hues[p], hues[p] * 0.5, -hues[p] * 0.4])
        height[y0:y1] = -0.4 * streak + 0.08 * fine[y0:y1]
        # Joints: a dark line along the long edges and where one plank meets the next
        color[y0:y0 + 2] *= 0.55
        height[y0:y0 + 2] -= 2.0
        joints = np.where(np.diff(np.r_[plank_of[-1], plank_of]) != 0)[0]
        for j in joints:
            color[y0:y1, max(j - 1, 0):j + 1] *= 0.55
            height[y0:y1, max(j - 1, 0):j + 1] -= 2.0
    return color, normal_map(height, 0.9)


def carpet(size=1024):
    """Carpet tiles, 4 x 4 per texture (48 cm on the page), the pile running in alternate directions."""
    rng = np.random.default_rng(5)
    tiles = 4
    fine = periodic_noise(rng, size, 600)
    fleck = (rng.random((size, size)) < 0.06) * (rng.random((size, size)) - 0.4)
    y, x = np.mgrid[0:size, 0:size]
    ti, tj = (y * tiles) // size, (x * tiles) // size
    along = np.where((ti + tj) % 2 == 0, x, y)
    rows = 0.5 + 0.5 * np.sin(along * 2 * math.pi / 4.0)
    shade = 0.92 + 0.05 * rows + 0.05 * fine + 0.25 * fleck
    tile_tone = 1 + (np.random.default_rng(9).random((tiles, tiles)) - 0.5) * 0.06
    shade *= tile_tone[ti, tj]
    color = np.array([0.47, 0.49, 0.53])[None, None, :] * shade[..., None]
    seam = ((y % (size // tiles)) < 1) | ((x % (size // tiles)) < 1)
    color[seam] *= 0.8
    height = 0.6 * rows + 0.4 * fine - 1.5 * seam
    return color, normal_map(height, 0.6)


def save_image(path, rgb, quality=88):
    """Writes the values as they are: a byte image with no view transform."""
    h, w = rgb.shape[:2]
    img = bpy.data.images.new(path.stem, w, h, alpha=False)
    img.colorspace_settings.name = "Non-Color"
    rgba = np.ones((h, w, 4), dtype=np.float32)
    rgba[..., :3] = np.clip(rgb, 0, 1)[::-1]              # Blender's rows start at the bottom
    img.pixels.foreach_set(rgba.ravel())
    img.filepath_raw = str(path)
    img.file_format = "WEBP"
    try:
        img.save(quality=quality)
    except TypeError:
        img.save()
    bpy.data.images.remove(img)
    print(f"  wrote {path.relative_to(ROOT)} ({path.stat().st_size // 1024} KB)")


def build_floors():
    OFFICE.mkdir(parents=True, exist_ok=True)
    reset_scene()
    for name, (color, normal) in (("oak", oak_floor()), ("carpet", carpet())):
        save_image(OFFICE / f"{name}_color.webp", color)
        save_image(OFFICE / f"{name}_normal.webp", normal, quality=92)


# ---------------------------------------------------------------- city: facade tiles

TILE_W, TILE_H, COLS, ROWS = 24.0, 84.0, 8, 24
BAY, FLOOR = TILE_W / COLS, TILE_H / ROWS
TEX_W, TEX_H = 1024, 2048
FRAME, GLASS_DARK, GLASS_LIT, LED, SPANDREL = range(5)


def facade_material(name, base=(0.1, 0.1, 0.1), rough=0.5, metal=0.0, emit=None, emit_strength=1.0, use_attr=None):
    mat = material(name, base, rough, metal)
    bsdf = principled(mat)
    if emit is not None:
        bsdf.inputs["Emission Color"].default_value = (*emit, 1)
        bsdf.inputs["Emission Strength"].default_value = emit_strength
    if use_attr:                      # per-face colour from the mesh's colour attribute
        attr = mat.node_tree.nodes.new("ShaderNodeAttribute")
        attr.attribute_name = "Col"
        targets = {"base": ["Base Color"], "emit": ["Emission Color"], "both": ["Base Color", "Emission Color"]}[use_attr]
        for target in targets:
            mat.node_tree.links.new(attr.outputs["Color"], bsdf.inputs[target])
        if use_attr != "base":
            bsdf.inputs["Emission Strength"].default_value = emit_strength
    return mat


def facade_materials():
    return [
        facade_material("frame", (0.16, 0.19, 0.24), rough=0.42, metal=0.7),
        facade_material("glass_dark", rough=0.08, metal=0.6, use_attr="both", emit_strength=0.6),
        facade_material("glass_lit", (0.05, 0.05, 0.05), rough=0.15, use_attr="emit", emit_strength=1.0),
        facade_material("led", (0.9, 0.95, 1.0), emit=(0.86, 0.93, 1.0), emit_strength=1.0),
        facade_material("spandrel", (0.07, 0.09, 0.13), rough=0.55, metal=0.4),
    ]


class TileBuilder:
    """Axis-aligned boxes and panels for one facade tile, with per-face material and colour."""

    def __init__(self, name):
        self.bm = bmesh.new()
        self.col = self.bm.loops.layers.float_color.new("Col")
        self.name = name

    def _face(self, verts, mat, color):
        f = self.bm.faces.new(verts)
        f.material_index = mat
        for loop in f.loops:
            loop[self.col] = (*color, 1.0)

    def box(self, x0, x1, y0, y1, z0, z1, mat, color=(1, 1, 1)):
        if x1 - x0 < 1e-4 or y1 - y0 < 1e-4 or z1 - z0 < 1e-4:
            return
        v = [self.bm.verts.new(p) for p in (
            (x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
            (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1))]
        for idx in ((0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)):
            self._face([v[i] for i in idx], mat, color)

    def quad(self, x0, x1, y0, y1, z, mat, color=(1, 1, 1)):
        self._face([self.bm.verts.new(p) for p in ((x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y1, z))], mat, color)

    def finish(self, materials):
        me = bpy.data.meshes.new(self.name)
        self.bm.to_mesh(me)
        self.bm.free()
        for m in materials:
            me.materials.append(m)
        obj = bpy.data.objects.new(self.name, me)
        bpy.context.scene.collection.objects.link(obj)
        mod = obj.modifiers.new("bevel", "BEVEL")       # rounded edges, so the flat-on bake sees them in the normal map
        mod.width, mod.segments, mod.limit_method = 0.07, 3, "NONE"
        return obj


def lit_shade(rnd):
    """Office light at night: mostly cool white, some warm, a few blue screens."""
    r, k = rnd.random(), 0.72 + rnd.random() * 0.28
    if r < 0.62:
        return linear(0.80 * k, 0.86 * k, 1.0 * k)
    if r < 0.84:
        return linear(1.0 * k, (0.80 + rnd.random() * 0.08) * k, (0.6 + rnd.random() * 0.12) * k)
    return linear(0.55 * k, 0.74 * k, 1.0 * k)


def build_tall_tile(style, lit):
    rnd = random.Random(60 + style * 7)
    tb = TileBuilder(f"facade_{style}_hi")
    tb.box(0, TILE_W, 0, TILE_H, -0.6, -0.4, FRAME)                      # backing, so every bake ray hits something
    recess = -0.05 if style == 2 else -0.22                              # dark-glass towers are flush curtain walls
    for r in range(ROWS):
        y0 = r * FLOOR
        floor_lit = rnd.random() < (0.08 if style == 2 else 0.25)       # whole floors tend to be lit together
        for c in range(COLS):
            x0 = c * BAY
            on = rnd.random() < (0.85 if floor_lit else lit * (0.35 if style == 2 else 0.6))
            gx0, gx1, gy0, gy1 = x0 + 0.1, x0 + BAY - 0.1, y0 + 0.62, y0 + FLOOR - 0.08
            if on:
                shade = lit_shade(rnd)
                if rnd.random() < 0.3:                                   # blinds half down
                    split = gy0 + (gy1 - gy0) * (0.45 + rnd.random() * 0.3)
                    tb.quad(gx0, gx1, gy0, split, recess, GLASS_LIT, shade)
                    tb.quad(gx0, gx1, split, gy1, recess, GLASS_LIT, tuple(v * 0.45 for v in shade))
                else:
                    tb.quad(gx0, gx1, gy0, gy1, recess, GLASS_LIT, shade)
            else:
                t = rnd.random()
                tb.quad(gx0, gx1, gy0, gy1, recess, GLASS_DARK, linear(0.11 + t * 0.06, 0.16 + t * 0.07, 0.24 + t * 0.09))
        tb.box(0, TILE_W, y0, y0 + 0.62, recess, 0.04 if style != 2 else -0.02, SPANDREL)
        if style == 1 and r % 3 == 0:                                    # LED band every third floor
            tb.box(0, TILE_W, y0 + 0.2, y0 + 0.42, 0.04, 0.1, LED)
    mullion = 0.08 if style == 2 else 0.16
    for c in range(COLS + 1):                                           # on the tile edges, so tiles repeat seamlessly
        x = c * BAY
        tb.box(x - mullion, x + mullion, 0, TILE_H, recess, 0.22 if style == 0 else 0.12, FRAME)
    if style == 2:
        for x in (0.0, TILE_W):
            tb.box(x - 0.18, x + 0.18, 0, TILE_H, 0.12, 0.2, LED)
    return tb


def burj_materials():
    """Same slots as facade_materials(): fins, silver glass, lit glass, (unused), spandrel."""
    return [
        facade_material("fin", (0.70, 0.72, 0.76), rough=0.22, metal=0.9),
        facade_material("glass_silver", rough=0.08, metal=0.7, use_attr="base"),
        facade_material("glass_lit", (0.32, 0.36, 0.41), rough=0.08, metal=0.7, use_attr="emit", emit_strength=1.0),
        facade_material("led", (0.9, 0.95, 1.0), emit=(0.86, 0.93, 1.0), emit_strength=1.0),
        facade_material("spandrel_steel", (0.42, 0.45, 0.50), rough=0.35, metal=0.8),
    ]


def build_burj_tile():
    """The tallest tower's skin: reflective silver glass, a thin steel spandrel at each floor, and a vertical stainless fin
    every 1.5 m (every fourth one wider), which is what gives the real tower its pinstripes from a distance."""
    rnd = random.Random(828)
    tb = TileBuilder("facade_burj_hi")
    tb.box(0, TILE_W, 0, TILE_H, -0.6, -0.4, FRAME)
    bays, recess = 16, -0.14
    bay = TILE_W / bays
    for r in range(ROWS):
        y0 = r * FLOOR
        floor_lit = rnd.random() < 0.3
        for c in range(bays):
            x0 = c * bay
            gx0, gx1, gy0, gy1 = x0 + 0.06, x0 + bay - 0.06, y0 + 0.22, y0 + FLOOR - 0.04
            if rnd.random() < (0.85 if floor_lit else 0.45):     # an evenly lit tower at night, softer than an office block
                tb.quad(gx0, gx1, gy0, gy1, recess, GLASS_LIT, tuple(v * 0.7 for v in lit_shade(rnd)))
            else:
                t = rnd.random()
                tb.quad(gx0, gx1, gy0, gy1, recess, GLASS_DARK, (0.30 + t * 0.04, 0.34 + t * 0.04, 0.39 + t * 0.04))
        tb.box(0, TILE_W, y0, y0 + 0.22, recess, -0.06, SPANDREL)
    for c in range(bays + 1):                    # on the tile edges too, so tiles repeat seamlessly
        x = c * bay
        half = 0.16 if c % 4 == 0 else 0.07
        tb.box(x - half, x + half, 0, TILE_H, recess, 0.6 if c % 4 == 0 else 0.35, FRAME)
    return tb


def make_bake_plane(name):
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    f = bm.faces.new([bm.verts.new(p) for p in ((0, 0, 0), (TILE_W, 0, 0), (TILE_W, TILE_H, 0), (0, TILE_H, 0))])
    uv = bm.loops.layers.uv.new("UVMap")
    for loop, coords in zip(f.loops, ((0, 0), (1, 0), (1, 1), (0, 1))):
        loop[uv].uv = coords
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(obj)
    mat = material(name + "_mat", "#FFFFFF")
    me.materials.append(mat)
    return obj, mat


def bake_image(scene, hi, lo, lo_mat, kind, non_color=False, **kw):
    img = bpy.data.images.new(f"{lo.name}_{kind}", TEX_W, TEX_H, alpha=False, float_buffer=True)
    if non_color:
        img.colorspace_settings.name = "Non-Color"
    node = lo_mat.node_tree.nodes.new("ShaderNodeTexImage")
    node.image = img
    for n in lo_mat.node_tree.nodes:
        n.select = False
    node.select = True
    lo_mat.node_tree.nodes.active = node
    bpy.ops.object.select_all(action="DESELECT")
    hi.select_set(True)
    lo.select_set(True)
    bpy.context.view_layer.objects.active = lo
    scene.render.bake.target = "IMAGE_TEXTURES"
    scene.render.bake.margin = 4
    bpy.ops.object.bake(type=kind, use_selected_to_active=True, cage_extrusion=0.5, max_ray_distance=1.2, margin=4,
                        target="IMAGE_TEXTURES", **kw)
    px = np.empty(TEX_W * TEX_H * 4, dtype=np.float32)
    img.pixels.foreach_get(px)
    lo_mat.node_tree.nodes.remove(node)
    bpy.data.images.remove(img)
    return px.reshape(TEX_H, TEX_W, 4)[::-1]          # rows from the top, like the saved image


def blur(a, passes=2):
    """A small box blur that wraps at the edges (the tile repeats): takes the noise out of the AO bake."""
    for _ in range(passes):
        a = sum(np.roll(np.roll(a, dy, 0), dx, 1) for dy in (-1, 0, 1) for dx in (-1, 0, 1)) / 9.0
    return a


def to_srgb(lin):
    lin = np.clip(lin, 0, 1)
    return np.where(lin <= 0.0031308, lin * 12.92, 1.055 * np.power(lin, 1 / 2.4) - 0.055)


def bake_tile(scene, tb, name, mats):
    hi = tb.finish(mats)
    lo, lo_mat = make_bake_plane(name + "_lo")
    color = bake_image(scene, hi, lo, lo_mat, "DIFFUSE", pass_filter={"COLOR"})[..., :3]
    emit = bake_image(scene, hi, lo, lo_mat, "EMIT")[..., :3]
    ao = blur(bake_image(scene, hi, lo, lo_mat, "AO")[..., 0])
    normal = bake_image(scene, hi, lo, lo_mat, "NORMAL", non_color=True, normal_space="TANGENT")[..., :3]
    color = color * (0.55 + 0.45 * ao[..., None])            # contact shadow in the colour
    save_image(CITY / f"{name}_color.webp", to_srgb(color))
    save_image(CITY / f"{name}_emit.webp", to_srgb(emit))
    save_image(CITY / f"{name}_normal.webp", normal, quality=92)
    for obj in (hi, lo):
        bpy.data.objects.remove(obj, do_unlink=True)


# ---------------------------------------------------------------- city: the tall tower and the rooftop kit

class Shell:
    """Quads and caps in one bmesh (Blender coordinates, z up), with facade UVs in tile units (u along the wall, v up)."""
    FACADE, METAL, LIGHT = 0, 1, 2

    def __init__(self):
        self.bm = bmesh.new()
        self.uv = self.bm.loops.layers.uv.new("UVMap")

    def face(self, pts, mat, uvs=None):
        f = self.bm.faces.new([self.bm.verts.new(p) for p in pts])
        f.material_index = mat
        for loop, uv in zip(f.loops, uvs or [(p[0] / TILE_W, p[1] / TILE_W) for p in pts]):
            loop[self.uv].uv = uv

    def walls(self, ring, z0, z1, mat=0, along=0.0):
        n = len(ring)
        for i in range(n):
            (x0, y0), (x1, y1) = ring[i], ring[(i + 1) % n]
            length = math.hypot(x1 - x0, y1 - y0)
            u0, u1 = along / TILE_W, (along + length) / TILE_W
            along += length
            self.face([(x0, y0, z0), (x1, y1, z0), (x1, y1, z1), (x0, y0, z1)], mat,
                      [(u0, z0 / TILE_H), (u1, z0 / TILE_H), (u1, z1 / TILE_H), (u0, z1 / TILE_H)])

    def ledge(self, outer, inner, z, mat=1):
        n = len(outer)
        for i in range(n):
            j = (i + 1) % n
            self.face([(*outer[i], z), (*outer[j], z), (*inner[j], z), (*inner[i], z)], mat)

    def cap(self, ring, z, mat=1):
        self.face([(x, y, z) for x, y in ring], mat)

    def cone(self, ring, z0, z1, mat=1):
        n = len(ring)
        for i in range(n):
            self.face([(*ring[i], z0), (*ring[(i + 1) % n], z0), (0.0, 0.0, z1)], mat)

    def taper(self, lo, z0, hi, z1, mat=1):
        """Walls from one ring up to a smaller ring with the same number of points, with facade UVs in metres."""
        n, along = len(lo), 0.0
        for i in range(n):
            j = (i + 1) % n
            a = math.hypot(lo[j][0] - lo[i][0], lo[j][1] - lo[i][1])
            b = math.hypot(hi[j][0] - hi[i][0], hi[j][1] - hi[i][1])
            mid = along + (a - b) / 2                          # keep the window columns upright as the wall narrows
            self.face([(*lo[i], z0), (*lo[j], z0), (*hi[j], z1), (*hi[i], z1)], mat,
                      [(along / TILE_W, z0 / TILE_H), ((along + a) / TILE_W, z0 / TILE_H),
                       ((mid + b) / TILE_W, z1 / TILE_H), (mid / TILE_W, z1 / TILE_H)])
            along += a

    def finish(self, name, mats):
        me = bpy.data.meshes.new(name)
        bmesh.ops.remove_doubles(self.bm, verts=self.bm.verts, dist=0.001)
        self.bm.to_mesh(me)
        self.bm.free()
        for m in mats:
            me.materials.append(m)
        obj = bpy.data.objects.new(name, me)
        bpy.context.scene.collection.objects.link(obj)
        return obj


def circle(r, n=24):
    return [(r * math.cos(2 * math.pi * i / n), r * math.sin(2 * math.pi * i / n)) for i in range(n)]


def grown(ring, metres):
    out = []
    for x, y in ring:
        d = math.hypot(x, y) or 1.0
        out.append((x * (d + metres) / d, y * (d + metres) / d))
    return out


def wing_reach(theta, axis, length, half):
    """How far a ray from the centre at angle `theta` stays inside one wing: a strip `2 * half` wide along `axis`,
    from the centre out to `length`, with a round tip."""
    du, dv = math.cos(theta - axis), math.sin(theta - axis)
    if du <= 0 or length <= half:
        return 0.0
    cu = length - half                                           # centre of the round tip
    strip = min(half / abs(dv) if abs(dv) > 1e-9 else float("inf"), cu / du)
    b = du * cu
    disc = b * b - (cu * cu - half * half)
    tip = b + math.sqrt(disc) if disc >= 0 else 0.0
    return max(strip, tip)


def hex_reach(theta, radius, turn=0.0):
    a = (theta - turn) % (math.pi / 3) - math.pi / 6
    return radius * math.cos(math.pi / 6) / math.cos(a)


def y_plan(core, wings, n=120):
    """The tower's Y-shaped floor plan: a hexagonal core with three wings at 120 degrees. `wings` is [(length, half)] x 3."""
    axes = [math.radians(a) for a in (90, 210, 330)]
    ring = []
    for i in range(n):
        t = 2 * math.pi * i / n
        r = max([hex_reach(t, core, math.radians(90))] + [wing_reach(t, a, L, h) for a, (L, h) in zip(axes, wings)])
        ring.append((r * math.cos(t), r * math.sin(t)))
    return ring


def tall_tower(mats):
    """The tallest tower, 828 m, after the real one's public plans and photos: a Y of three wings round a small
    hexagonal core, with deep corners between the wings; 27 setbacks that climb in a spiral, each wing stepping back in
    turn, to the top floor at 585 m; then the core with three pinnacle fins rising in the same spiral, and a slim spire.
    A simplified model: no names, logos or exact floor plans."""
    s = Shell()
    tiers, top, base_len, core0, core1 = 27, 585.0, 60.0, 14.0, 9.0
    z = [top * (1 - (1 - i / tiers) ** 1.2) for i in range(tiers + 1)]

    def plan(i):
        k = i / tiers
        core = core0 + (core1 - core0) * k
        half = 14.0 - 5.5 * k                                    # the wings narrow a little as they rise
        wings = []
        for w in range(3):
            steps = (i - w + 2) // 3 if i >= w else 0           # wing w steps back at tiers w, w + 3, w + 6, ...
            wings.append((base_len - (base_len - core) * min(1.0, steps / 9), half))
        return y_plan(core, wings)

    for i in range(tiers):
        lo = plan(i)
        s.walls(lo, z[i], z[i + 1], along=i * 7.3)              # each tier starts its windows somewhere else
        if i % 3 == 2:
            s.walls(grown(lo, 0.25), z[i + 1] - 0.9, z[i + 1], Shell.LIGHT)   # lines of light on the setbacks at night
        s.ledge(lo, plan(i + 1), z[i + 1])
    # Above the top floor the core rises on, and the three wings end in pinnacle fins at stepped heights
    core_lo, core_hi = y_plan(core1, [(0, 1)] * 3), y_plan(7.0, [(0, 1)] * 3)
    s.taper(core_lo, top, core_hi, 640.0, Shell.FACADE)
    s.cap(core_hi, 640.0)
    for w, a in enumerate((90, 210, 330)):
        t, fin_top = math.radians(a), 612.0 + 16.0 * w
        out, side = (math.cos(t), math.sin(t)), (-math.sin(t), math.cos(t))
        fin = [(out[0] * r + side[0] * h, out[1] * r + side[1] * h) for r, h in ((core1 - 2.0, -2.2), (core1 + 6.0, -1.2), (core1 + 6.0, 1.2), (core1 - 2.0, 2.2))]
        s.walls(fin, top - 25.0, fin_top, Shell.FACADE, along=w * 5.0)
        apex = (out[0] * (core1 + 1.0), out[1] * (core1 + 1.0))
        for i in range(4):
            (ax, ay), (bx, by) = fin[i], fin[(i + 1) % 4]
            s.face([(ax, ay, fin_top), (bx, by, fin_top), (*apex, fin_top + 26.0)], Shell.METAL)
    # The spire: three tapering sections, with service rings that light up at night
    sections = [(640.0, 6.0), (700.0, 4.2), (760.0, 2.5)]
    for (z0, r0), (z1, r1) in zip(sections, sections[1:]):
        s.taper(circle(r0, 20), z0, circle(r1, 20), z1, Shell.METAL)
        s.walls(grown(circle(r1, 20), 0.3), z1 - 1.0, z1 + 0.2, Shell.LIGHT)
    s.cone(circle(2.5, 20), 760.0, 828.0)
    return s.finish("tall_tower", mats)


def roof_kit():
    """Rooftop details for a tower with a 1 x 1 footprint; heights in metres. The page stretches it to each roof."""
    mats = {name: material(name, *spec) for name, spec in {
        "roof_deck": ("#7D8288", 0.95), "roof_parapet": ("#5B636C", 0.6, 0.3), "roof_plant": ("#9AA0A7", 0.7),
        "roof_metal": ("#6E757D", 0.45, 0.6), "roof_dark": ("#2A2D31", 0.6)}.items()}
    mats["roof_light"] = material("roof_light", "#FF3B30", 0.5, emit="#FF3B30", strength=4.0)
    k = Kit("roof_kit")
    k.box((0.986, 0.05, 0.986), (0, 0.025, 0), mats["roof_deck"])
    for at, size in (((0, 0.55, 0.493), (1.0, 1.1, 0.014)), ((0, 0.55, -0.493), (1.0, 1.1, 0.014)),
                     ((0.493, 0.55, 0), (0.014, 1.1, 1.0)), ((-0.493, 0.55, 0), (0.014, 1.1, 1.0))):
        k.box(size, at, mats["roof_parapet"])
    k.box((0.42, 3.6, 0.34), (0.12, 1.8, -0.08), mats["roof_plant"])
    k.box((0.43, 0.15, 0.35), (0.12, 3.6, -0.08), mats["roof_metal"])
    for i in range(3):
        x = -0.32 + i * 0.13
        k.box((0.11, 1.8, 0.15), (x, 0.9, 0.22), mats["roof_metal"])
        k.cyl(0.04, 0.04, 0.12, (x, 1.86, 0.22), mats["roof_dark"], n=16)
    k.cyl(0.07, 0.07, 2.5, (-0.3, 1.25, -0.3), mats["roof_metal"], n=20)
    k.cyl(0.006, 0.004, 9.0, (0.22, 8.1, -0.05), mats["roof_metal"], n=8)
    k.sphere(0.012, (0.22, 12.65, -0.05), mats["roof_light"], seg=10, rings=6)
    bpy.ops.object.select_all(action="DESELECT")
    for p in k.parts:
        p.select_set(True)
    bpy.context.view_layer.objects.active = k.parts[0]
    bpy.ops.object.join()
    ob = bpy.context.view_layer.objects.active
    ob.name = ob.data.name = "roof_kit"
    return ob


def build_facades(only=None):
    CITY.mkdir(parents=True, exist_ok=True)
    scene = reset_scene(samples=96)
    if only in (None, "towers"):
        for style, lit in enumerate((0.3, 0.35, 0.4)):
            bake_tile(scene, build_tall_tile(style, lit), f"facade_{style}", facade_materials())
    if only in (None, "burj"):
        bake_tile(scene, build_burj_tile(), "facade_burj", burj_materials())


def build_city():
    CITY.mkdir(parents=True, exist_ok=True)
    reset_scene()
    tower_mats = [material("tower_facade", "#141C29", 0.25, 0.6), material("tower_metal", "#8F9BA8", 0.35, 0.85),
                  material("tower_light", "#E6F0FF", 0.5, emit="#D9EBFF", strength=6.0)]
    tower = tall_tower(tower_mats)
    print(f"  {tower.name}: {len(tower.data.polygons)} faces, {max(v.co.z for v in tower.data.vertices):.0f} m")
    export([tower, roof_kit()], CITY / "city.glb", vertex_colors=False, texcoords=True)


# ---------------------------------------------------------------- export and main

def export(objects, path, vertex_colors, texcoords=False):
    bpy.ops.object.select_all(action="DESELECT")
    for o in objects:
        if o.modifiers:                              # bake any modifiers in first, so the triangles below are final
            bpy.context.view_layer.objects.active = o
            o.select_set(True)
            bpy.ops.object.convert(target="MESH")
            o.select_set(False)
        # Triangulate with a fixed rule: the exporter's own choice of diagonals can differ from run to run
        bm = bmesh.new()
        bm.from_mesh(o.data)
        bmesh.ops.triangulate(bm, faces=bm.faces, quad_method="FIXED", ngon_method="EAR_CLIP")
        bm.to_mesh(o.data)
        bm.free()
    for o in objects:
        o.select_set(True)
    bpy.ops.export_scene.gltf(filepath=str(path), export_format="GLB", use_selection=True, export_apply=True,
                              export_yup=True, export_extras=False, export_texcoords=texcoords,
                              export_vertex_color="ACTIVE" if vertex_colors else "NONE",
                              export_all_vertex_colors=False)
    print(f"  wrote {path.relative_to(ROOT)} ({path.stat().st_size // 1024} KB)")


def main():
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else (sys.argv[1:] if sys.argv[0].endswith(".py") else [])
    parts = [a for a in args if a in ("furniture", "floors", "facades", "city")] or ["furniture", "floors", "facades", "city"]
    if "furniture" in parts:
        build_furniture()
    if "floors" in parts:
        build_floors()
    if "facades" in parts:
        build_facades()
    if "city" in parts:
        build_city()


main()
