# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""The free Cloudflare demo website (wrangler.jsonc): static files only, inside the Free plan's limits, with the Studio
as the home page, its 3D models, the server's security headers, and no mock usage data shown as real."""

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


def wrangler_config():
    text = "\n".join(line for line in (ROOT / "wrangler.jsonc").read_text(encoding="utf-8").splitlines()
                     if not line.lstrip().startswith("//"))
    return json.loads(text)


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
            work = pathlib.Path(tmp)
            shutil.copytree(ROOT / "devsquad" / "web", work / "devsquad" / "web")
            shutil.copytree(ROOT / "cloudflare", work / "cloudflare")
            subprocess.run(["bash", "-c", wrangler_config()["build"]["command"]], cwd=work, check=True)
            dist = work / "dist"
            self.assertEqual((dist / "index.html").read_bytes(), (ROOT / "devsquad" / "web" / "studio.html").read_bytes())
            page = (dist / "index.html").read_text(encoding="utf-8")
            for model in sorted((ROOT / "devsquad" / "web" / "models").rglob("*.glb")):
                rel = model.relative_to(ROOT / "devsquad" / "web").as_posix()
                self.assertTrue((dist / rel).is_file(), rel)
            self.assertIn("models/people/", page)
            self.assertFalse((dist / "data" / "usage.json").exists())   # mock data must not show as "Your data"
            self.assertTrue((dist / "_headers").is_file())
            files = [f for f in dist.rglob("*") if f.is_file()]
            self.assertLessEqual(len(files), FREE_PLAN_MAX_FILES)
            too_big = [str(f.relative_to(dist)) for f in files if f.stat().st_size > FREE_PLAN_MAX_FILE_BYTES]
            self.assertEqual(too_big, [])


if __name__ == "__main__":
    unittest.main()
