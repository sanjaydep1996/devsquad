# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""v0.8.0: the office's furniture, floors and city are modelled in Blender (tools/blender/build_office_city.py).

The models must fit where the page's box versions stood, the files must be what the page asks for, the servers must
send them (and nothing else from those folders), and the page must keep its built-in look when they are off or missing.
"""

import http.client
import json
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

    def test_textures_are_webp_at_their_sizes(self):
        for n in range(3):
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
            self.assertIn(f'.catch(keepLook("{part}"))', PAGE)
        self.assertIn("the built-in look stays", PAGE)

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
