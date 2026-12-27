# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""v0.8.0: the office's furniture, floors and city are modelled in Blender (tools/blender/build_office_city.py).

The models must fit where the page's box versions stood, the files must be what the page asks for, the servers must
send them (and nothing else from those folders), and the page must keep its built-in look when they are off or missing.
"""

import http.client
import json
import math
import pathlib
import struct
import tempfile
import threading
import unittest

from devsquad.server.server import start_studio_server

ROOT = pathlib.Path(__file__).resolve().parent.parent
WEB = ROOT / "devsquad" / "web"
OFFICE, CITY = WEB / "models" / "office", WEB / "models" / "city"
PAGE = (WEB / "studio.html").read_text(encoding="utf-8")


def gltf(path):
    """The JSON chunk of a .glb file."""
    data = path.read_bytes()
    assert data[:4] == b"glTF", path
    length, kind = struct.unpack("<I4s", data[12:20])
    assert kind == b"JSON", path
    return json.loads(data[20:20 + length])


def bounds(doc, mesh_name, material=None):
    """Min and max of a mesh's vertices, from the accessors' min/max (optionally for one material only)."""
    mesh = next(m for m in doc["meshes"] if m["name"].split(".")[0] == mesh_name)
    lo, hi = [float("inf")] * 3, [float("-inf")] * 3
    for p in mesh["primitives"]:
        if material and doc["materials"][p["material"]]["name"] != material:
            continue
        acc = doc["accessors"][p["attributes"]["POSITION"]]
        lo = [min(a, b) for a, b in zip(lo, acc["min"])]
        hi = [max(a, b) for a, b in zip(hi, acc["max"])]
    return lo, hi


def positions(path, mesh_name):
    """Every vertex of a mesh in a .glb, as (x, y, z) in metres (y up)."""
    data = path.read_bytes()
    length = struct.unpack("<I", data[12:16])[0]
    doc = json.loads(data[20:20 + length])
    binary = data[20 + length + 8:]
    mesh = next(m for m in doc["meshes"] if m["name"].split(".")[0] == mesh_name)
    out = []
    for p in mesh["primitives"]:
        acc = doc["accessors"][p["attributes"]["POSITION"]]
        view = doc["bufferViews"][acc["bufferView"]]
        start = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
        floats = struct.unpack_from(f"<{acc['count'] * 3}f", binary, start)
        out += [floats[i:i + 3] for i in range(0, len(floats), 3)]
    return out


def webp_size(path):
    data = path.read_bytes()
    assert data[:4] == b"RIFF" and data[8:12] == b"WEBP", path
    chunk = data[12:16]
    if chunk == b"VP8 ":
        w, h = struct.unpack("<HH", data[26:30])
        return w & 0x3FFF, h & 0x3FFF
    if chunk == b"VP8L":
        bits = struct.unpack("<I", data[21:25])[0]
        return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
    if chunk == b"VP8X":
        return int.from_bytes(data[24:27], "little") + 1, int.from_bytes(data[27:30], "little") + 1
    raise AssertionError(f"unknown WebP chunk {chunk!r} in {path}")


class FurnitureFitsWhereTheBoxesStood(unittest.TestCase):
    doc = gltf(OFFICE / "furniture.glb")

    def test_every_piece_is_there_with_its_baked_shade(self):
        names = {n["name"] for n in self.doc["nodes"]}
        self.assertEqual(names, {"desk", "chair", "plant_snake", "plant_fig", "sofa", "sofa_2", "coffee_table",
                                 "meeting_table", "floor_lamp"})
        for mesh in self.doc["meshes"]:
            for p in mesh["primitives"]:
                self.assertIn("COLOR_0", p["attributes"], f"{mesh['name']} has no baked shade")

    def test_sizes_match_the_page(self):
        cases = [  # (mesh, material, axis, low or high, expected, tolerance): the page's own numbers
            ("desk", "desk_top", 1, "hi", 0.765, 0.004),                # the mug and notebook stand on it
            ("desk", "desk_top", 0, "hi", 1.15, 0.01),                   # 2.3 m wide
            ("chair", "chair_fabric", 1, "lo", 0.43, 0.01),              # a 7.5 cm cushion on it: seat top 0.51 m, as before
            ("sofa", None, 0, "hi", 1.7, 0.01),                          # 3.4 m
            ("sofa_2", None, 0, "hi", 1.15, 0.01),                       # 2.3 m
            ("sofa", None, 2, "hi", 0.475, 0.01),                        # its back against the wall side
            ("coffee_table", "walnut", 0, "hi", 0.62, 0.01),
            ("meeting_table", "walnut", 1, "hi", 0.775, 0.004),
            ("meeting_table", "walnut", 0, "hi", 2.1, 0.01),
            ("plant_snake", "pot_dark", 0, "hi", 0.26, 0.03),
        ]
        for mesh, mat, axis, side, want, tol in cases:
            lo, hi = bounds(self.doc, mesh, mat)
            got = hi[axis] if side == "hi" else lo[axis]
            self.assertAlmostEqual(got, want, delta=tol, msg=f"{mesh}/{mat} axis {axis}")

    def test_the_live_screen_sits_in_front_of_the_monitor_glass(self):
        # The page draws each agent's screen on a plane at z = -0.242 m; the glass must be behind it, the bezel too
        for mat in ("screen_glass", "bezel"):
            lo, hi = bounds(self.doc, "desk", mat)
            self.assertLess(hi[2], -0.243, mat)
        lo, hi = bounds(self.doc, "desk", "screen_glass")
        self.assertGreaterEqual(hi[0] - lo[0], 0.81 - 0.001)          # as wide as the live screen


class CityAndFloors(unittest.TestCase):
    def test_the_tall_tower_is_full_height_and_the_roof_kit_is_one_unit_wide(self):
        doc = gltf(CITY / "city.glb")
        self.assertEqual({n["name"] for n in doc["nodes"]}, {"tall_tower", "roof_kit"})
        lo, hi = bounds(doc, "tall_tower")
        self.assertAlmostEqual(lo[1], 0.0, delta=0.01)
        self.assertAlmostEqual(hi[1], 828.0, delta=1.0)
        lo, hi = bounds(doc, "roof_kit")
        self.assertAlmostEqual(hi[0] - lo[0], 1.0, delta=0.02)        # the page stretches it to each roof

    def test_the_tall_tower_has_the_real_towers_y_plan(self):
        # At street level: three wings about 60 m from the centre, 120 degrees apart, with deep corners between them
        base = [(x, -z) for x, y, z in positions(CITY / "city.glb", "tall_tower") if y < 1.0]
        far = sorted(base, key=lambda p: -math.hypot(*p))
        tips = []
        for p in far:
            angle = math.degrees(math.atan2(p[1], p[0])) % 360
            if all(min(abs(angle - a), 360 - abs(angle - a)) > 40 for a in tips):
                tips.append(angle)
            if len(tips) == 3:
                break
        tips.sort()
        self.assertAlmostEqual(math.hypot(*far[0]), 60.0, delta=1.5)
        for a, b in zip(tips, tips[1:] + [tips[0] + 360]):
            self.assertAlmostEqual(b - a, 120.0, delta=6.0)
        corners = [math.hypot(*p) for p in base
                   if all(min(abs(math.degrees(math.atan2(p[1], p[0])) % 360 - t), 360 - abs(math.degrees(math.atan2(p[1], p[0])) % 360 - t)) > 50 for t in tips)]
        self.assertLess(min(corners), 30.0)                              # between the wings, close to the core
        # The spiral: at each setback exactly one wing steps back, and the wings take turns
        verts = positions(CITY / "city.glb", "tall_tower")
        heights = sorted({round(y, 2) for _, y, _ in verts if 1.0 < y < 586.0})
        near = lambda p, t: min(abs(math.degrees(math.atan2(p[1], p[0])) % 360 - t), 360 - abs(math.degrees(math.atan2(p[1], p[0])) % 360 - t)) < 12
        reach = {h: [max((math.hypot(x, -z) for x, y, z in verts if abs(y - h) < 0.005 and near((x, -z), t)), default=0.0) for t in tips]
                 for h in heights}
        steps = []
        for a, b in zip(heights, heights[1:]):
            shrunk = [w for w in range(3) if reach[a][w] - reach[b][w] > 1.0]
            if shrunk:
                steps.append(shrunk)
        self.assertGreaterEqual(len(steps), 20, steps)
        self.assertTrue(all(len(w) == 1 for w in steps), steps)
        self.assertTrue(all(a != b for a, b in zip(steps, steps[1:])), steps)

    def test_textures_are_webp_at_their_sizes(self):
        for n in (0, 1, 2, "burj"):
            for kind in ("color", "emit", "normal"):
                self.assertEqual(webp_size(CITY / f"facade_{n}_{kind}.webp"), (1024, 2048))
        for name in ("oak", "carpet"):
            for kind in ("color", "normal"):
                self.assertEqual(webp_size(OFFICE / f"{name}_{kind}.webp"), (1024, 1024))

    def test_the_look_stays_small(self):
        total = sum(f.stat().st_size for d in (OFFICE, CITY) for f in d.iterdir())
        self.assertLess(total, 3 * 1024 * 1024)


class PageUsesThemAndKeepsItsOwnLook(unittest.TestCase):
    def test_the_page_asks_for_files_that_exist(self):
        self.assertIn('"models/office/furniture.glb"', PAGE)
        self.assertIn('"models/city/city.glb"', PAGE)
        self.assertIn("models/office/${n}.webp", PAGE)
        self.assertIn("models/city/facade_${n}_${k}.webp", PAGE)
        for f in ("oak_color", "oak_normal", "carpet_color", "carpet_normal"):
            self.assertTrue((OFFICE / f"{f}.webp").is_file(), f)
            self.assertIn(f'"{f}"', PAGE)

    def test_off_switch_phones_and_failed_loads_keep_the_built_in_look(self):
        self.assertIn("blender=off", PAGE)
        self.assertIn("> 700", PAGE)
        self.assertIn("deviceMemory", PAGE)
        for part in ("furniture", "floors", "city"):
            self.assertRegex(PAGE, rf'\n      bring\(\(\) => [^\n]+\n(?:       .*\n|\n)+      \}}, "{part}"\);')
        self.assertIn("the built-in look stays", PAGE)

    def test_the_street_is_in_its_place_when_nothing_moves(self):
        # With animations off, or for people who ask for less motion, 170 cars and their headlights stood in the middle of the office
        self.assertRegex(PAGE, r"\n    updateStreets\(0, isDark\(\)\);[^\n]*\n    buildSolids\(\);\n    picture = requestAnimationFrame\(loop\);")

    def test_the_camera_never_goes_inside_solid_things(self):
        # The camera used to fly into the reef tank (and could pass through the rack, furniture and walls)
        self.assertIn("function keepCameraOut()", PAGE)
        self.assertIn("controls.update();\n      keepCameraOut();\n      renderer.render(scene, camera);", PAGE)
        self.assertIn("buildSolids();\n    picture = requestAnimationFrame(loop);", PAGE)
        self.assertIn("m.material === M.glass", PAGE)                 # glass walls and the roof stay see-through
        self.assertIn("never out through the floor", PAGE)

    def test_fish_keep_clear_of_the_glass_stones_and_each_other(self):
        self.assertIn("const settle = () =>", PAGE)
        for rule in ("const keepIn = f =>", "const pushOut = (f, b) =>", "const separate = (a, b) =>"):
            self.assertIn(rule, PAGE)
        # Stones are turned before they are flattened, so none stands taller than asked
        self.assertIn("geo.rotateX(rnd() * 3); geo.rotateY(rnd() * 3)", PAGE)
        self.assertNotIn("m.scale.y = hgt / r; m.rotation.set(", PAGE)

    def test_clickable_boxes_stay_clickable(self):
        # Hidden pieces you can click (the meeting table) keep their hit area: only their material goes invisible
        self.assertIn("if (pickables.includes(o)) o.material = HIDDEN", PAGE)

    def test_the_demo_page_is_the_same_page(self):
        self.assertEqual((ROOT / "docs" / "index.html").read_text(encoding="utf-8"), PAGE)

    def test_the_files_ship_with_the_package(self):
        pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('"web/models/office/*"', pyproject)
        self.assertIn('"web/models/city/*"', pyproject)


class ServersSendOnlyTheLookFiles(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.server = start_studio_server(pathlib.Path(tmp.name), port=0)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def get(self, path):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=10)
        try:
            conn.request("GET", path)
            r = conn.getresponse()
            return r.status, r.getheader("Content-Type"), r.read()
        finally:
            conn.close()

    def test_models_and_textures_with_their_types(self):
        status, kind, body = self.get("/models/office/furniture.glb")
        self.assertEqual((status, kind), (200, "model/gltf-binary"))
        self.assertTrue(body.startswith(b"glTF"))
        self.assertEqual(self.get("/models/city/facade_0_color.webp")[:2], (200, "image/webp"))

    def test_nothing_else_from_those_folders(self):
        for path in ("/models/office/build.py", "/models/city/..%2Fpeople%2Fanim_m.glb", "/models/office/Furniture.glb",
                     "/models/office/missing.glb", "/models/secret/furniture.glb"):
            self.assertEqual(self.get(path)[0], 404, path)

    def test_fastapi_sends_them_too(self):
        try:
            from fastapi.testclient import TestClient
        except Exception:
            self.skipTest("fastapi is not installed")
        from devsquad.server.fastapi_app import create_app
        with tempfile.TemporaryDirectory() as tmp:
            client = TestClient(create_app(pathlib.Path(tmp)), base_url="http://localhost:8080")
            r = client.get("/models/city/city.glb")
            self.assertEqual((r.status_code, r.headers["content-type"]), (200, "model/gltf-binary"))
            self.assertEqual(client.get("/models/office/oak_color.webp").headers["content-type"], "image/webp")
            self.assertEqual(client.get("/models/other/furniture.glb").status_code, 404)
            self.assertEqual(client.get("/models/office/build.py").status_code, 404)
            self.assertEqual(client.get("/models/people/anim_m.glb").status_code, 200)    # people keep their own route


if __name__ == "__main__":
    unittest.main()
