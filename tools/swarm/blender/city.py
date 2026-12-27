# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""The city at first light after rain. python city.py pano|light|facade WIDTH SAMPLES OUT   (metres; the pool's middle is 0,-30; the viewer looks along +y)"""
import sys, math, random, bpy, numpy as np
from mathutils import Vector
what, width, samples, out = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
bpy.ops.wm.read_factory_settings(use_empty=True); sc = bpy.context.scene; rnd = random.Random(7); npr = np.random.default_rng(7)
FLOOR, BAY, FLOORS, LOBBY = 3.4, 4.0, 10, 5.6

class Nodes:
    """Short way to write a material as sums."""
    def __init__(s, m): s.t = m.node_tree; s.n = s.t.nodes; s.l = s.t.links
    def put(s, sock, v): s.l.new(v, sock) if hasattr(v, "is_output") else setattr(sock, "default_value", v)
    def m(s, op, a, b=0., c=0.): n = s.n.new("ShaderNodeMath"); n.operation = op; [s.put(n.inputs[i], v) for i, v in enumerate((a, b, c))]; return n.outputs[0]
    def rnd(s, x, y, z=0.): c = s.n.new("ShaderNodeCombineXYZ"); [s.put(c.inputs[i], v) for i, v in enumerate((x, y, z))]; w = s.n.new("ShaderNodeTexWhiteNoise"); w.noise_dimensions = "3D"; s.l.new(c.outputs[0], w.inputs["Vector"]); return w.outputs["Value"]
    def mix(s, f, a, b): n = s.n.new("ShaderNodeMix"); n.data_type = "RGBA"; s.put(n.inputs[0], f); s.put(n.inputs[6], a); s.put(n.inputs[7], b); return n.outputs[2]
    def ramp(s, x, a, b, c=0., d=1.): n = s.n.new("ShaderNodeMapRange"); [s.put(n.inputs[i], v) for i, v in enumerate((x, a, b, c, d))]; return n.outputs[0]
    def noise(s, scale, detail=4., vec=None, dist=0.): n = s.n.new("ShaderNodeTexNoise"); n.inputs["Scale"].default_value = scale; n.inputs["Detail"].default_value = detail; n.inputs["Distortion"].default_value = dist; vec and s.l.new(vec, n.inputs["Vector"]); return n.outputs["Fac"]
def material(name): m = bpy.data.materials.new(name); m.use_nodes = True; return m, Nodes(m), m.node_tree.nodes["Principled BSDF"]
def simple(name, c, r, metal=0., glow=None): m, k, b = material(name); b.inputs["Base Color"].default_value = (*c, 1); b.inputs["Roughness"].default_value = r; b.inputs["Metallic"].default_value = metal; glow and (setattr(b.inputs["Emission Color"], "default_value", (*glow[0], 1)), setattr(b.inputs["Emission Strength"], "default_value", glow[1])); return m
def front(name, wall, glass, pw, fh, frame, sill, lit, rough=.10, wall_rough=.6, metal=0.):
    """A building's skin: windows pw wide on floors fh high. uv is in metres."""
    m, k, b = material(name); uv = k.n.new("ShaderNodeUVMap"); sp = k.n.new("ShaderNodeSeparateXYZ"); k.l.new(uv.outputs[0], sp.inputs[0]); u, v = sp.outputs[0], sp.outputs[1]
    cu, cv = k.m("FLOOR", k.m("DIVIDE", u, pw)), k.m("FLOOR", k.m("DIVIDE", v, fh)); fu, fv = k.m("FRACT", k.m("DIVIDE", u, pw)), k.m("FRACT", k.m("DIVIDE", v, fh)); info = k.n.new("ShaderNodeObjectInfo"); seed = k.m("MULTIPLY", info.outputs["Random"], 91.)
    win = k.m("MULTIPLY", k.m("MULTIPLY", k.m("GREATER_THAN", fu, frame), k.m("LESS_THAN", fu, 1 - frame)), k.m("MULTIPLY", k.m("GREATER_THAN", fv, sill), k.m("LESS_THAN", fv, .93)))
    a, c, e = k.rnd(cu, cv, seed), k.rnd(cv, seed, 3.), k.rnd(cu, cv, k.m("ADD", seed, 7.)); on = k.m("GREATER_THAN", k.m("ADD", k.m("MULTIPLY", a, .75), k.m("MULTIPLY", c, .25)), 1 - lit)
    tint = k.mix(e, (*[q * .75 for q in glass], 1), (*[q * 1.3 for q in glass], 1)); k.put(b.inputs["Base Color"], k.mix(win, (*wall, 1), tint)); k.put(b.inputs["Roughness"], k.m("ADD", k.m("MULTIPLY", win, rough - wall_rough), wall_rough)); k.put(b.inputs["Metallic"], k.m("ADD", k.m("MULTIPLY", win, .62 - metal), metal)); b.inputs["IOR"].default_value = 1.6
    k.put(b.inputs["Emission Color"], k.mix(e, (1., .62, .30, 1), (1., .86, .66, 1))); k.put(b.inputs["Emission Strength"], k.m("MULTIPLY", k.m("MULTIPLY", win, on), k.ramp(k.m("ADD", fv, k.m("MULTIPLY", e, .3)), .2, 1.2, .25, 1.5))); return m
def mesh(name, V, F, UV, mat, mats=None):
    me = bpy.data.meshes.new(name); me.from_pydata(V, [], F); uv = me.uv_layers.new(); uv.data.foreach_set("uv", np.array(UV, np.float32).ravel()); [me.materials.append(q) for q in ([mat] if not isinstance(mat, list) else mat)]; mats and me.polygons.foreach_set("material_index", np.array(mats, np.int32)); me.update(); o = bpy.data.objects.new(name, me); sc.collection.objects.link(o); return o
def tower(at, plan, levels, mats, turn=0.):
    """Stacks outlines (list of x,y) at heights: levels = [(z, scale)]. Sides get metres as uv, tops get the roof."""
    V, F, UV, MI, n = [], [], [], [], len(plan); c, s = math.cos(turn), math.sin(turn)
    for z, k in levels: V += [((x * c - y * s) * k + at[0], (x * s + y * c) * k + at[1], z) for x, y in plan]
    run = [0.]
    for i in range(n): a, b = plan[i], plan[(i + 1) % n]; run.append(run[-1] + math.hypot(a[0] - b[0], a[1] - b[1]))
    for j in range(len(levels) - 1):
        for i in range(n): a, b = j * n + i, j * n + (i + 1) % n; F.append((a, b, b + n, a + n)); z0, z1 = levels[j][0], levels[j + 1][0]; UV += [(run[i], z0), (run[i + 1], z0), (run[i + 1], z1), (run[i], z1)]; MI.append(0 if abs(z1 - z0) > .01 else 1)
    F.append(tuple(range((len(levels) - 1) * n, len(levels) * n))); UV += [(0, 0)] * n; MI.append(1); return mesh("tower", V, F, UV, mats, MI)
rect = lambda w, d, c=0.: [(-w / 2 + c, -d / 2), (w / 2 - c, -d / 2), (w / 2, -d / 2 + c), (w / 2, d / 2 - c), (w / 2 - c, d / 2), (-w / 2 + c, d / 2), (-w / 2, d / 2 - c), (-w / 2, -d / 2 + c)] if c else [(-w / 2, -d / 2), (w / 2, -d / 2), (w / 2, d / 2), (-w / 2, d / 2)]
oval = lambda w, d, n=28, e=2.6: [(w / 2 * math.copysign(abs(math.cos(a)) ** (2 / e), math.cos(a)), d / 2 * math.copysign(abs(math.sin(a)) ** (2 / e), math.sin(a))) for a in (i / n * math.tau for i in range(n))]
def box(x0, x1, y0, y1, z0, z1, mat): return tower(((x0 + x1) / 2, (y0 + y1) / 2), rect(x1 - x0, y1 - y0), [(z0, 1), (z1, 1)], [mat, mat])

def sky(clouds=True):
    w = bpy.data.worlds.new("w"); sc.world = w; w.use_nodes = True; k = Nodes(w); bg = k.n["Background"]; tc = k.n.new("ShaderNodeTexCoord"); sp = k.n.new("ShaderNodeSeparateXYZ"); k.l.new(tc.outputs["Generated"], sp.inputs[0]); x, y, z = sp.outputs
    up = k.m("MAXIMUM", z, 0.); glow = k.m("POWER", k.m("MAXIMUM", k.m("ADD", k.m("MULTIPLY", x, .58), k.m("MULTIPLY", y, .815)), 0.), 3.4); low = k.m("POWER", k.m("SUBTRACT", 1., k.m("MINIMUM", k.m("MULTIPLY", up, 1.35), 1.)), 5.)
    high = k.mix(k.m("POWER", up, .55), (.74, .82, .90, 1), (.20, .36, .60, 1)); warm = k.mix(glow, (.92, .90, .90, 1), (2.7, 1.42, .72, 1)); base = k.mix(low, high, warm)
    if clouds:
        den = k.m("ADD", up, .10); cb = k.n.new("ShaderNodeCombineXYZ"); k.put(cb.inputs[0], k.m("DIVIDE", x, den)); k.put(cb.inputs[1], k.m("MULTIPLY", k.m("DIVIDE", y, den), 1.9)); n1 = k.noise(.62, 9., cb.outputs[0], .35); n2 = k.noise(2.3, 6., cb.outputs[0], .2); thick = k.ramp(k.m("ADD", k.m("MULTIPLY", n1, .78), k.m("MULTIPLY", n2, .22)), .45, .68); fade = k.ramp(up, .015, .16)
        lit = k.mix(k.m("MULTIPLY", glow, k.ramp(up, .62, .05)), (.92, .96, 1.02, 1), (2.6, 1.55, .98, 1)); shade = k.mix(k.ramp(n2, .35, .62), (.50, .57, .68, 1), lit); base = k.mix(k.m("MULTIPLY", k.m("MULTIPLY", thick, fade), .86), base, shade)
    ground = k.mix(k.ramp(z, -.02, 0.), (.10, .12, .14, 1), base); k.put(bg.inputs[0], ground); bg.inputs[1].default_value = 1.
def lights():
    s = bpy.data.lights.new("sun", "SUN"); s.energy = 1.1; s.angle = .35; s.color = (1, .66, .40); o = bpy.data.objects.new("sun", s); sc.collection.objects.link(o); o.rotation_euler = Vector((-.58, -.815, -.12)).to_track_quat("-Z", "Y").to_euler()

GLASS = None
def skyline():
    roof = simple("roof", (.22, .23, .24), .8); kinds = [front("curtain", (.16, .19, .21), (.26, .34, .39), 1.5, 3.9, .035, .10, .10), front("silver", (.42, .45, .47), (.30, .38, .43), 3.0, 3.8, .05, .22, .12, .08, .35, .5), front("stone", (.46, .43, .39), (.10, .13, .15), 2.6, 3.3, .20, .30, .16), front("white", (.62, .62, .60), (.13, .17, .20), 3.6, 3.2, .10, .36, .18), front("bronze", (.20, .16, .13), (.26, .26, .25), 1.8, 3.9, .06, .12, .13), front("dark", (.07, .08, .09), (.17, .23, .27), 2.0, 4.0, .04, .07, .09)]
    slab = simple("slab", (.50, .50, .49), .7); steel = simple("steel", (.30, .31, .32), .4, .8); beacon = simple("beacon", (.1, 0, 0), .4, 0, ((1, .10, .05), 30))
    def one(x, y, w, d, h, near):
        kind = rnd.choice(kinds); t = rnd.uniform(-.5, .5) if rnd.random() < .5 else rnd.choice((0, 0, .12)); style = rnd.random(); plan = rect(w, d) if style < .42 else rect(w, d, min(w, d) * .16) if style < .62 else oval(w, d, 32, rnd.choice((2.05, 2.6, 4)))
        lv = [(0, 1)]; q = rnd.random()
        if q < .35 and h > 70: a = h * rnd.uniform(.62, .84); lv += [(a, 1), (a, .84), (h, .84)]
        elif q < .55 and h > 90: lv += [(h * (i + 1) / 12, 1 - .30 * ((i + 1) / 12) ** 2) for i in range(12)]
        else: lv += [(h, 1)]
        tower((x, y), plan, lv, [kind, roof], t); k = lv[-1][1]; tower((x, y), rect(w * k * .55, d * k * .5), [(h, 1), (h + rnd.uniform(3, 7), 1)], [slab, roof], t)
        if h > 150 and rnd.random() < .6: tower((x, y), oval(1.4, 1.4, 6), [(h, 1), (h + rnd.uniform(18, 46), .25)], [steel, steel]); 
        if h > 120: bpy.ops.mesh.primitive_uv_sphere_add(segments=8, ring_count=6, radius=1.0, location=(x, y, h + 8)); bpy.context.object.data.materials.append(beacon)
        if near and style < .62 and rnd.random() < .75:
            for i in range(1, int(h / 3.4)): z = i * 3.4; tower((x, y), rect(w + 1.6, d + 1.6) if style < .42 else rect(w + 1.6, d + 1.6, min(w, d) * .16 + .4), [(z, 1), (z + .35, 1)], [slab, slab], t)
    spots = []
    def free(x, y, r): return all(math.hypot(x - a, y - b) > r + c for a, b, c in spots)
    for ring, (r0, r1, n, h0, h1, w0, w1) in enumerate(((130, 250, 16, 14, 40, 26, 44), (270, 560, 70, 36, 170, 26, 46), (580, 1300, 230, 60, 290, 30, 60), (1350, 3200, 380, 60, 340, 40, 90))):
        for _ in range(n * 6):
            if n <= 0: break
            a = rnd.uniform(-2.0, 2.0); r = rnd.uniform(r0, r1); x, y = math.sin(a) * r, math.cos(a) * r - 30; w, d = rnd.uniform(w0, w1), rnd.uniform(w0, w1)
            if ring == 0 and (abs(x) < 44 and y < 60 or y < -20): continue
            if not free(x, y, max(w, d) * .62): continue
            spots.append((x, y, max(w, d) * .62)); h = h0 + (h1 - h0) * rnd.random() ** 1.7 * (1.15 - .35 * abs(a) / 2) ; 
            if ring == 1 and abs(math.degrees(a)) < 13: h = min(h, 120)
            one(x, y, w, d, h, ring == 0); n -= 1
def trees():
    bark = simple("bark", (.10, .075, .055), .9); lf, k, b = material("leaf"); i = k.n.new("ShaderNodeObjectInfo"); g = k.n.new("ShaderNodeNewGeometry"); k.put(b.inputs["Base Color"], k.mix(g.outputs["Random Per Island"], (.050, .095, .034, 1), (.150, .205, .070, 1))); b.inputs["Roughness"].default_value = .45; b.inputs["Transmission Weight"].default_value = .15
    shapes = []
    for v in range(4):
        V, F = [], []
        blobs = [(npr.normal(0, 1.9), npr.normal(0, 1.9), 6.6 + npr.normal(0, .8), npr.uniform(1.4, 2.5)) for _ in range(13)]
        for bx, by, bz, br in blobs:
            n = int(900 * (br / 2) ** 2); p = npr.normal(size=(n, 3)); p /= np.linalg.norm(p, axis=1, keepdims=True); p *= br * npr.uniform(.72, 1.05, (n, 1)); p[:, 2] *= .62; p += (bx, by, bz); u = npr.normal(size=(n, 3)); u /= np.linalg.norm(u, axis=1, keepdims=True); w = np.cross(u, npr.normal(size=(n, 3))); w /= np.linalg.norm(w, axis=1, keepdims=True); s = npr.uniform(.10, .19, (n, 1)); q = np.stack([p - u * s, p + w * s * .55, p + u * s, p - w * s * .55], 1); j = len(V); V += q.reshape(-1, 3).tolist(); F += (np.arange(n * 4).reshape(-1, 4) + j).tolist()
        me = bpy.data.meshes.new("tree"); me.from_pydata(V, [], F); me.materials.append(lf); me.update(); shapes.append(me)
    def plant(x, y, s):
        o = bpy.data.objects.new("t", rnd.choice(shapes)); sc.collection.objects.link(o); o.location = (x, y, 0); o.scale = (s, s, s * rnd.uniform(.9, 1.15)); o.rotation_euler = (0, 0, rnd.uniform(0, 6)); tower((x, y), oval(.5 * s, .5 * s, 8, 2), [(0, 1), (6 * s, .6)], [bark, bark])
    for s in (-1, 1):
        for i in range(17): plant(s * (47 + rnd.uniform(-1.5, 1.5) + (i % 2) * 7), -58 + i * 7.6 + rnd.uniform(-1.5, 1.5), rnd.uniform(.9, 1.3))
    for i in range(26): plant(-110 + i * 8.6 + rnd.uniform(-2, 2), 52 + rnd.uniform(-3, 3), rnd.uniform(1, 1.45))
def plaza():
    m, k, b = material("stone"); g = k.n.new("ShaderNodeNewGeometry"); n = k.noise(.35, 6., g.outputs["Position"]); b.inputs["Base Color"].default_value = (.20, .205, .21, 1); k.put(b.inputs["Roughness"], k.ramp(n, .42, .60, .07, .42)); box(-600, 600, -300, 3000, -.5, -.02, m)
    post = simple("post", (.10, .11, .12), .4, .7); lamp = simple("lamp", (1, 1, 1), .5, 0, ((1, .80, .55), 22))
    for s in (-1, 1):
        for i in range(9): x, y = s * 41, -56 + i * 13; tower((x, y), oval(.16, .16, 8, 2), [(0, 1), (6.4, .7)], [post, post]); box(x - .55, x + .55, y - .12, y + .12, 6.35, 6.5, post); box(x - .5, x + .5, y - .09, y + .09, 6.30, 6.35, lamp)

def house():
    """The office with the test floors: 10 floors of 10 rooms, a terrace in front of each floor. The front face is at y = 0."""
    W = BAY * 10; H = LOBBY + FLOOR * FLOORS; conc = simple("conc", (.44, .445, .45), .55); dark = simple("dark", (.05, .055, .06), .35, .6); wall = simple("wall", (.55, .53, .50), .8); floor = simple("floor", (.28, .25, .22), .5); desk = simple("desk", (.36, .24, .15), .45); screen = simple("screen", (.02, .02, .03), .2, 0, ((.45, .65, .9), 1.1)); chair = simple("chair", (.07, .08, .09), .6); plant = simple("plant", (.05, .11, .04), .6); shelf = simple("shelf", (.42, .33, .25), .6)
    walls = [wall, simple('w1', (.27, .20, .145), .55), simple('w2', (.20, .25, .29), .7), simple('w3', (.46, .47, .47), .8), simple('w4', (.33, .37, .33), .8)]; blind = simple('blind', (.50, .50, .48), .8); tile = simple('tile', (.40, .40, .39), .9)
    tube = simple("tube", (1, 1, 1), .5, 0, ((1, .84, .64), 5.2)); g, k, b = material("pane"); b.inputs["Base Color"].default_value = (.9, .95, .96, 1); b.inputs["Roughness"].default_value = .02; b.inputs["Transmission Weight"].default_value = 1; b.inputs["IOR"].default_value = 1.06
    box(-W / 2 - 1.6, -W / 2, -.1, 14, 0, H + 3.4, conc); box(W / 2, W / 2 + 1.6, -.1, 14, 0, H + 3.4, conc); box(-W / 2, W / 2, 7.0, 14, 0, H + 3.4, wall); box(-W / 2 - 1.6, W / 2 + 1.6, -.5, 14, H, H + .5, conc); box(-W / 2, W / 2, .3, 1.0, H + .5, H + 3.4, dark)
    for f in range(FLOORS + 1):
        z = LOBBY + f * FLOOR - .42
        if f <= FLOORS: box(-W / 2, W / 2, -.06, 7.0, z, z + .42, conc)
        if f == FLOORS: break
        for b_ in range(10):
            x = -W / 2 + b_ * BAY; z0 = z + .42; r = random.Random(f * 97 + b_); box(x - .05, x + .05, .12, 7, z0, z0 + FLOOR - .42, wall); box(x + .05, x + BAY - .05, .15, 7, z0 + .001, z0 + .01, floor); deep = r.choice((4.6, 5.4, 6.4)); box(x + .05, x + BAY - .05, deep, deep + .08, z0, z0 + 2.95, r.choice(walls)); box(x + .05, x + BAY - .05, .15, 7, z0 + 2.94, z0 + 2.97, tile); [box(x + .06, x + BAY / 2 * (1 + (r.random() < .4)) - .05, .11, .13, z0 + 2.42 - j * .085, z0 + 2.45 - j * .085, blind) for j in range(r.choice((5, 9, 14)))] if r.random() < .30 else None; box(x + .7, x + 1.0, 1.0, 6.2, z0 + 2.86, z0 + 2.93, tube); box(x + BAY - 1.0, x + BAY - .7, 1.0, 6.2, z0 + 2.86, z0 + 2.93, tube)
            for e in (0, BAY / 2): box(x + e - .035, x + e + .035, -.02, .13, z0, z0 + 2.98, dark)
            box(x, x + BAY, .0, .10, z0, z0 + .07, dark); box(x, x + BAY, 0, .10, z0 + 2.42, z0 + 2.48, dark)
            for d in range(2):
                dx = x + .55 + d * 1.65 + r.uniform(-.1, .1); dy = 2.7 + r.uniform(-.5, .5); box(dx, dx + 1.35, dy, dy + .7, z0 + .70, z0 + .74, desk); box(dx + .06, dx + .1, dy, dy + .7, z0, z0 + .7, dark); box(dx + 1.25, dx + 1.29, dy, dy + .7, z0, z0 + .7, dark); box(dx + .38, dx + 1.0, dy + .30, dy + .34, z0 + .86, z0 + 1.24, screen if r.random() < .6 else dark); box(dx + .45, dx + .9, dy - .65, dy - .2, z0 + .42, z0 + .50, chair); box(dx + .45, dx + .9, dy - .70, dy - .64, z0 + .50, z0 + 1.0, chair)
            if r.random() < .5: a = x + r.uniform(.3, 2.4); [box(a, a + 1.2, deep - .4, deep - .02, z0 + .5 * q, z0 + .5 * q + .04, shelf) for q in range(5)]; [box(a + .05 + j * .11, a + .13 + j * .11, deep - .36, deep - .06, z0 + .5 * q + .04, z0 + .5 * q + r.uniform(.24, .4), r.choice((wall, dark, desk, conc))) for q in range(4) for j in range(10) if r.random() < .8]
            if r.random() < .35:
                px, py = x + r.uniform(.4, 3.4), 1.0; tower((px, py), oval(.4, .4, 10, 2), [(z0, .8), (z0 + .45, 1)], [wall, wall])
                for _ in range(26): a, l = r.uniform(0, 6.28), r.uniform(.3, .75); q = Vector((px + math.cos(a) * l * .5, py + math.sin(a) * l * .5, z0 + .55 + l)); mesh("lf", [(px, py, z0 + .45), tuple(q + Vector((-math.sin(a) * .07, math.cos(a) * .07, -.1))), tuple(q), tuple(q + Vector((math.sin(a) * .07, -math.cos(a) * .07, -.1)))], [(0, 1, 2, 3)], [(0, 0)] * 4, plant)
    # the lobby
    for i in range(11): x = -W / 2 + i * BAY; box(x - .22, x + .22, -.05, .4, 0, LOBBY - .42, conc)
    box(-W / 2, W / 2, .2, 7, .001, .02, floor); box(-W / 2 + 2, W / 2 - 2, 5.8, 6.2, 0, 1.1, desk); [box(-W / 2 + 1 + i * 4, -W / 2 + 3 + i * 4, 1, 6, LOBBY - .62, LOBBY - .52, tube) for i in range(10)]
    return W, H
def camera(kind, at, to=None, **k):
    c = bpy.data.cameras.new("c"); o = bpy.data.objects.new("c", c); sc.collection.objects.link(o); o.location = at; sc.camera = o; c.type = kind; [setattr(c, a, b) for a, b in k.items()]; c.clip_end = 8000; o.rotation_euler = (Vector(to) - Vector(at)).to_track_quat("-Z", "Y").to_euler() if to else (math.pi / 2, 0, 0); return c
sky(); lights(); sc.render.engine = "CYCLES"; sc.cycles.samples = samples; sc.cycles.use_denoising = True; sc.cycles.max_bounces = 6; sc.cycles.sample_clamp_indirect = 4; sc.render.threads_mode = "FIXED"; sc.render.threads = 3; sc.render.image_settings.file_format = "OPEN_EXR"; sc.render.image_settings.color_depth = "16"; sc.render.filepath = out
vl = sc.view_layers[0]
if what == "pano":
    skyline(); trees(); plaza(); c = camera("PANO", (0, -78, 9), panorama_type="EQUIRECTANGULAR", latitude_min=math.radians(-6), latitude_max=math.radians(44), longitude_min=math.radians(-80), longitude_max=math.radians(80)); sc.render.resolution_x, sc.render.resolution_y = width, int(width * 50 / 160)
    vl.use_pass_z = True; sc.world.mist_settings.start = 0; sc.world.mist_settings.depth = 4000; vl.use_pass_mist = True; sc.render.image_settings.media_type = "MULTI_LAYER_IMAGE" if hasattr(sc.render.image_settings, "media_type") else None; sc.render.image_settings.file_format = "OPEN_EXR_MULTILAYER"
elif what == "light":
    skyline(); plaza(); house(); camera("PANO", (0, -30, 6), panorama_type="EQUIRECTANGULAR"); sc.render.resolution_x, sc.render.resolution_y = width, width // 2
else:
    W, H = house(); plaza(); full = H + 3.4; sc.render.resolution_x = width; sc.render.resolution_y = int(width * full / (W + 3.2)); camera("ORTHO", (0, -60, full / 2), ortho_scale=max(W + 3.2, full))
print("objects", len(bpy.data.objects)); bpy.ops.render.render(write_still=True)
