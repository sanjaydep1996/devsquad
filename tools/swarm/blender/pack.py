# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Robot, poses and maps in the browser's own axes (y up, facing the viewer), as small as they can be."""
import json, sys, numpy as np
from PIL import Image
OUT = sys.argv[1]; J = json.load(open("poses.json")); names = J["names"]; ax = lambda v: np.stack([v[..., 0], v[..., 2], -v[..., 1]], -1)
meta = {"names": names, "parent": J["parent"], "joint": ax(np.array(J["joint"])).round(5).tolist(), "step": J["step"], "poses": {k: {"move": ax(np.array(p["move"])).round(4).tolist(), "turn": [[q[0], q[2], -q[1], q[3]] for q in p["turn"]]} for k, p in J["poses"].items()}, "lod": {}}
blob = b""
def put(a):
    global blob
    blob += b"\0" * (-len(blob) % 4); at = len(blob); blob += a.tobytes(); return at
for k in ("near", "far"):
    L = np.load(f"lod_{k}.npz"); order = [list(L["names"]).index(n) for n in names]; W = L["W"][:, order]; P, N = ax(L["P"]), ax(L["N"]); n = len(P)
    top = np.argsort(-W, 1)[:, :4]; w = np.take_along_axis(W, top, 1); w /= w.sum(1, keepdims=True); w8 = np.round(w * 255).astype(int); w8[:, 0] += 255 - w8.sum(1)
    lo, hi = P.min(0), P.max(0); q = np.round((P - lo) / (hi - lo) * 65535).astype(np.uint16); pos = np.concatenate([q, L["K"][:, None].astype(np.uint16)], 1); nor = np.concatenate([np.round(N / np.linalg.norm(N, axis=1, keepdims=True) * 127), np.zeros((n, 1))], 1).astype(np.int8)
    assert n < 65536; meta["lod"][k] = {"n": n, "tris": len(L["I"]), "lo": lo.tolist(), "hi": hi.tolist(), "pos": put(pos), "nor": put(nor), "uv": put(np.round(np.clip(L["U"], 0, 1) * 65535).astype(np.uint16)), "bi": put(top.astype(np.uint8)), "bw": put(w8.astype(np.uint8)), "idx": put(L["I"].astype(np.uint16))}
import base64; json.dump({"mesh": base64.b64encode(blob).decode()}, open(f"{OUT}/robot-mesh.json", "w")); json.dump(meta, open(f"{OUT}/robot.json", "w"), separators=(",", ":"))
from PIL import ImageFilter
soft = Image.open("map_mask.png").convert("RGB").filter(ImageFilter.GaussianBlur(1.7)); soft.save("map_mask_soft.png")
m, a, nm = (np.asarray(Image.open(f"map_{k}.png").convert("RGB")).astype(np.float32) / 255 for k in ("mask_soft", "ao", "normal"))
flat = m.sum(2) + a.sum(2) + nm.sum(2) < .01; e = nm * 2 - 1; e = np.stack([e[..., 0], e[..., 2], -e[..., 1]], -1) * .5 + .5; e[flat] = .5
pack = np.stack([m[..., 0], m[..., 1], np.where(flat, 1, a[..., 0])], -1); Image.fromarray((e * 255).astype(np.uint8)).save(f"{OUT}/normal.webp", quality=88, method=6); Image.fromarray((pack * 255).astype(np.uint8)).save(f"{OUT}/mask.webp", quality=86, method=6); print({k: (v["n"], v["tris"]) for k, v in meta["lod"].items()}, len(blob) // 1024, "KB")
