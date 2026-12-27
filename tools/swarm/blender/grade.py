# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Haze by distance, then one film-like tone curve that the live page uses too."""
import sys, numpy as np, OpenEXR
from PIL import Image
def read(path):
    parts = OpenEXR.File(path, separate_channels=True).parts; out = {}
    for p in parts:
        for n, c in p.channels.items(): out[n.split(".", 1)[-1] if n.count(".") > 1 else n] = c.pixels
    return out
def rgb(c, layer="Combined"):
    k = [n for n in c if n.endswith(f"{layer}.R") or n == "R"][0][:-1]; return np.stack([c[k + x] for x in "RGB"], -1).astype(np.float32)
def tone(x, exposure=1.):
    """ACES-like curve by Narkowicz, on linear light, then sRGB."""
    x = np.maximum(x * exposure, 0) * .72; y = np.clip(x * (2.51 * x + .03) / (x * (2.43 * x + .59) + .14), 0, 1); return np.where(y < .0031308, y * 12.92, 1.055 * y ** (1 / 2.4) - .055)
def haze(img, z, lon, lat=None):
    """Mist after rain: thicker with distance, warmer towards the sun (right)."""
    f = 1 - np.exp(-np.maximum(z - 150, 0) / 900.); f = np.where(z > 5000, 0, np.minimum(f, .93)); low = 0 if lat is None else np.exp(-np.maximum(lat, 0) / 2.6)[:, None]; f = 1 - (1 - f) * np.exp(-np.where(z > 5000, 0, np.maximum(z - 62, 0)) / 210. * low); w = np.clip((np.cos(lon - .62) + .1) / 1.1, 0, 1)[None, :, None] ** 2.4; col = np.array([.84, .90, .97]) * (1 - w) + np.array([2.1, 1.30, .80]) * w; return img * (1 - f[..., None]) + col * f[..., None]
if __name__ == "__main__":
    c = read(sys.argv[1]); img = rgb(c); zk = [n for n in c if n.endswith("Depth.Z") or n.endswith("Depth.V") or n == "Z" or n.endswith(".Z")]
    if zk: z = c[zk[0]].astype(np.float32); img = haze(img, z, np.linspace(-80, 80, img.shape[1]) * np.pi / 180)
    Image.fromarray((tone(img, float(sys.argv[3]) if len(sys.argv) > 3 else 1.) * 255).astype(np.uint8)).save(sys.argv[2]); print(img.shape, "mean", img.mean((0, 1)), list(c)[:8])
