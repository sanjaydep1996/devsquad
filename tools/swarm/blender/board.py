# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

import json, html
B = {**json.load(open("out/board0.json")), **json.load(open("out/board1.json"))}; names = sorted(B); E = lambda s: html.escape(str(s), quote=True); out = []
rgb = lambda f: "#%02x%02x%02x" % tuple(int(v) for v in f[:3]); op = lambda f, k="fill": f' {k}-opacity="{f[3]:.2f}"' if f[3] < .995 else ""
def frame(name, X, Y):
    b = B[name]; cid = "c" + name.split()[0]; o = [f'<g id="{E(name)}" transform="translate({X} {Y})">', f'<text x="0" y="-22" font-family="Archivo" font-size="26" font-weight="600" fill="#12202e">{E(name[2:])}</text>', f'<g id="{E(name)} frame"><image id="scene" width="{b["w"]}" height="{b["h"]}" href="data:image/jpeg;base64,{b["bg"]}"/>']
    for p in b["parts"]:
        if p["k"] == "box":
            l = p.get("line"); a = f'<rect id="{E(str(p["n"])[:30])}" x="{p["x"]:.1f}" y="{p["y"]:.1f}" width="{p["w"]:.1f}" height="{p["h"]:.1f}"' + (f' rx="{p["r"]:.1f}"' if p["r"] else "") + (f' fill="{rgb(p["f"])}"{op(p["f"])}' if p["f"][3] > .02 else ' fill="none"'); o.append(a + (f' stroke="{rgb(l[0])}" stroke-width="{l[1]}"' if l else "") + "/>")
        elif p["k"] == "icon": o.append(f'<path id="icon" transform="translate({p["x"]:.1f} {p["y"]:.1f}) scale({p["s"]:.3f})" d="{E(p["d"])}" ' + (f'fill="{rgb(p["f"])}"' if p["f"] else f'fill="none" stroke="{rgb(p["line"])}" stroke-width="2"') + "/>")
        else: o.append(f'<text x="{p["x"]:.1f}" y="{p["b"]:.1f}" font-family="{p["ff"]}" font-size="{p["z"]:g}" font-weight="{p["w"]}" fill="{rgb(p["f"])}"{op(p["f"])}' + (f' letter-spacing="{p["ls"]:.2f}"' if p["ls"] else "") + f' xml:space="preserve">{E(p["t"].rstrip())}</text>')
    return o + ["</g></g>"]
def style(X, Y):
    o = [f'<g id="Style" transform="translate({X} {Y})">']; t = lambda x, y, s, z=16, w=400, f="#12202e": o.append(f'<text x="{x}" y="{y}" font-family="Archivo" font-size="{z}" font-weight="{w}" fill="{f}">{E(s)}</text>')
    t(0, 0, "Colours", 26, 600)
    for i, (n, c, u) in enumerate((("Ink", "#12202e", "Text, main button"), ("Slate", "#47596a", "Second text"), ("Porcelain", "#f5f4f0", "Panels"), ("Failure", "#b8180d", "Only for failures"), ("Highlight", "#ffb02e", "The word Swarm"), ("Apex", "#e8920c", "Plans, reviews"), ("Gamma", "#0a9384", "Tests"), ("Alpha", "#2766dd", "Writes code"), ("Delta", "#8b52cf", "Packs it up"))): x = i * 190; o.append(f'<rect id="{n}" x="{x}" y="30" width="166" height="110" fill="{c}"/>'); t(x, 170, n, 18, 640); t(x, 194, c, 16); t(x, 218, u, 16, 400, "#47596a")
    t(0, 320, "Type", 26, 600); t(0, 392, "Archivo 600, 50 px headline", 50, 600); t(0, 446, "Archivo 620, 26 px panel title", 26, 620); t(0, 484, "Archivo 400, 17 px text", 17); o.append('<text x="0" y="518" font-family="B612 Mono" font-size="14" fill="#47596a">B612 Mono, 14 px: only for what was recorded</text>')
    t(900, 320, "Gaps", 26, 600)
    for i, k in enumerate((8, 16, 24, 32, 48)): x = 900 + i * 130; o.append(f'<rect id="gap {k}" x="{x}" y="350" width="{k}" height="{k}" fill="#12202e"/>'); t(x, 430, f"{k} px", 16)
    t(900, 484, "Every gap is a multiple of 8. Buttons are at least 44 px high.", 17); return o + ["</g>"]
W, H = 5 * 1520 + 60, 2560; big, small = [n for n in names if "Phone" not in n], [n for n in names if "Phone" in n]
out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">', f'<rect id="board" width="{W}" height="{H}" fill="#e6eaec"/>', '<text x="60" y="110" font-family="Archivo" font-size="56" font-weight="600" fill="#12202e">ai-agent-dashcam, version 0.2.0: screens and style</text>']
for i, n in enumerate(big): out += frame(n, 60 + i * 1520, 220)
for i, n in enumerate(small): out += frame(n, 60 + i * 470, 1260)
out += style(1560, 1290) + ["</svg>"]; open("out/figma-board.svg", "w").write("\n".join(out)); print(len("\n".join(out)) >> 10, "KB")
