# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Pictures from Blender to the browser: haze, film tone, webp."""
import sys, numpy as np
from PIL import Image
from grade import read, rgb, tone, haze
which, src, out, size, q = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]), int(sys.argv[5]); c = read(src); img = rgb(c)
if which == "pano": z = c[[n for n in c if n.endswith("Depth.Z")][0]].astype(np.float32); img = haze(img, z, np.linspace(-80, 80, img.shape[1]) * np.pi / 180, np.linspace(44, -6, img.shape[0]))
img = img[:, ::-1]                      # the sunrise belongs on the left, behind the words
im = Image.fromarray((tone(img) * 255 + .5).astype(np.uint8)); im = im if im.width <= size else im.resize((size, round(im.height * size / im.width)), Image.LANCZOS); im.save(out, quality=q, method=6); print(out, im.size)
