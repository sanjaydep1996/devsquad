# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""The two free websites on Cloudflare: static files only, inside the Free plan's limits. The Studio's demo (wrangler.jsonc) has the Studio
as the home page, its 3D models and the Swarm, the server's security headers, and no mock usage data shown as real. The Swarm's public page
(cloudflare/swarm) is the page that DevSquad serves, without DevSquad behind it."""

import json
import pathlib
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
FREE_PLAN_MAX_FILES = 20_000                 # Workers static assets, Free plan
FREE_PLAN_MAX_FILE_BYTES = 25 * 1024 * 1024  # 25 MiB per file, every plan


SWARM = ROOT / "cloudflare" / "swarm"


def wrangler_config(folder=ROOT):
    text = "\n".join(line for line in (folder / "wrangler.jsonc").read_text(encoding="utf-8").splitlines()
                     if not line.lstrip().startswith("//"))
    return json.loads(text)


def headers_for(path, file):
    """What Cloudflare sends for a path. Every part of the file whose address fits counts: "! Name" takes a header away again, and a name that's
    set twice is joined with a comma."""
    sent, fits = {}, False
    for line in file.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        if not line.startswith(" "):
            fits = re.fullmatch(re.escape(line).replace(r"\*", ".*"), path) is not None
        elif fits and line.strip().startswith("! "):
            sent.pop(line.strip()[2:], None)
        elif fits:
            name, value = line.strip().split(": ", 1)
            sent[name] = f"{sent[name]}, {value}" if name in sent else value
    return sent


def built(config, folder):
    """The website's files, made by the build step in a copy of what it needs."""
    work = folder / "devsquad-main"
    shutil.copytree(ROOT / "devsquad" / "web", work / "devsquad" / "web")
    shutil.copytree(ROOT / "cloudflare", work / "cloudflare", ignore=shutil.ignore_patterns("dist"))
    here = work / config.relative_to(ROOT)
    subprocess.run(["bash", "-c", wrangler_config(config)["build"]["command"]], cwd=here, check=True)
    return here / "dist"


class CloudflareSite(unittest.TestCase):
    def test_static_files_only_so_requests_stay_free(self):
        config = wrangler_config()
        self.assertNotIn("main", config)                   # no Worker script: every request is a free static request
        self.assertEqual(config["assets"]["directory"], "./dist")
        self.assertNotIn("run_worker_first", config["assets"])

    def test_the_headers_match_the_server(self):
        from devsquad.server.server import SECURITY_HEADERS
        headers = (ROOT / "cloudflare" / "_headers").read_text(encoding="utf-8")
        for name, value in SECURITY_HEADERS:
            self.assertIn(f"  {name}: {value}\n", headers)

    @unittest.skipUnless(shutil.which("bash") and shutil.which("cp"), "the build step is a shell command")
    def test_the_build_is_the_studio_with_its_models_within_the_free_limits(self):
        with tempfile.TemporaryDirectory() as tmp:
            dist = built(ROOT, pathlib.Path(tmp))
            self.assertEqual((dist / "index.html").read_bytes(), (ROOT / "devsquad" / "web" / "studio.html").read_bytes())
            page = (dist / "index.html").read_text(encoding="utf-8")
            for model in sorted((ROOT / "devsquad" / "web" / "models").rglob("*.glb")):
                rel = model.relative_to(ROOT / "devsquad" / "web").as_posix()
                self.assertTrue((dist / rel).is_file(), rel)
            self.assertIn("models/people/", page)
            self.assertFalse((dist / "data" / "usage.json").exists())   # mock data must not show as "Your data"
            self.assertTrue((dist / "_headers").is_file())
            self.assertNotIn(b"data-own", (dist / "swarm" / "index.html").read_bytes())   # no DevSquad there: it plays the 80 recordings
            self.within_the_free_limits(dist)

    def within_the_free_limits(self, dist):
        files = [f for f in dist.rglob("*") if f.is_file()]
        self.assertLessEqual(len(files), FREE_PLAN_MAX_FILES)
        self.assertEqual([str(f.relative_to(dist)) for f in files if f.stat().st_size > FREE_PLAN_MAX_FILE_BYTES], [])

    def test_the_demo_may_show_the_swarm_in_a_frame_and_nobody_else_may(self):
        from devsquad.server.server import SECURITY_HEADERS
        from devsquad.server.swarm_page import HEADERS
        demo, studio, page = ROOT / "cloudflare" / "_headers", dict(SECURITY_HEADERS), dict(HEADERS)
        self.assertIn("frame-src 'self';", studio["Content-Security-Policy"])
        self.assertIn("frame-src 'self';", re.search(r'http-equiv="Content-Security-Policy" content="([^"]*)"', (ROOT / "index.html").read_text(encoding="utf-8"))[1])
        for path in ("/", "/index.html", "/models/city/city.glb", "/swarming"):
            self.assertEqual(headers_for(path, demo), studio, path)
        del page["Cache-Control"]   # Cloudflare's own says the same: ask again every time
        for path in ("/swarm/", "/swarm/app.js", "/swarm/three/three.module.min.js"):
            self.assertEqual(headers_for(path, demo), page, path)

    @unittest.skipUnless(shutil.which("bash") and shutil.which("cp"), "the build step is a shell command")
    def test_the_swarms_public_page_is_the_same_page_as_static_files(self):
        config = wrangler_config(SWARM)
        self.assertEqual((config["name"], config["assets"]), ("devsquad-swarm", {"directory": "./dist"}))   # the name is its address
        self.assertNotIn("main", config)
        with tempfile.TemporaryDirectory() as tmp:
            dist, web = built(SWARM, pathlib.Path(tmp)), ROOT / "devsquad" / "web" / "swarm"
            names = lambda folder: {f.relative_to(folder).as_posix() for f in folder.rglob("*") if f.is_file()}
            self.assertEqual(names(dist), names(web) | {"_headers"})
            for name in names(web):
                self.assertEqual((dist / name).read_bytes(), (web / name).read_bytes(), name)
            self.within_the_free_limits(dist)

    def test_the_swarms_public_page_has_devsquads_policy_and_nobody_may_frame_it(self):
        from devsquad.server.swarm_page import HEADERS
        ours, sent = dict(HEADERS), headers_for("/", SWARM / "_headers")
        self.assertEqual(sent["Content-Security-Policy"], ours["Content-Security-Policy"].replace("frame-ancestors 'self'", "frame-ancestors 'none'"))
        self.assertEqual((sent["X-Frame-Options"], ours["X-Frame-Options"]), ("DENY", "SAMEORIGIN"))
        for name in ("X-Content-Type-Options", "Referrer-Policy"):
            self.assertEqual(sent[name], ours[name])
        self.assertEqual(headers_for("/data.json", SWARM / "_headers"), sent)


if __name__ == "__main__":
    unittest.main()
