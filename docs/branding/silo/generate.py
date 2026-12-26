#!/usr/bin/env python3
"""Draw the Grey Rock branding set for Silo (SVG) and export it with headless Chrome.

Usage: python3 generate.py    (needs google-chrome-stable; no Python packages)
"""
import base64
import math
import random
import re
import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
NAVY, CREAM = "#01202e", "#fdfaf0"
SKY, SKY_HI = "#37707f", "#5d9aaa"
LEAF, LEAF_HI, LEAF_LO = "#4b8495", "#69a1af", "#326877"
ROOF, SIDING, SIDING_LO = "#487686", "#dbe5e4", "#8ba6ae"
STONE, STONE_LO = "#c9d6d4", "#8fa9b1"

# --- parts, all in the 512x512 coordinates of the Grey Rock Labs badge ---
LOBES = [(98, 184, 20), (100, 150, 24), (120, 112, 30), (154, 84, 32), (198, 80, 32),
         (234, 106, 28), (250, 146, 26), (226, 166, 24), (176, 134, 56), (136, 168, 30)]
HI_LOBES = [(112, 136, 23), (126, 108, 27), (158, 84, 27), (198, 80, 27), (232, 106, 23),
            (170, 112, 30), (205, 112, 26)]
LO_LOBES = [(88, 200, 24), (112, 192, 22), (136, 182, 22), (166, 176, 20), (198, 172, 20), (228, 172, 20), (258, 170, 24)]
TRUNK = ("M154 290C169 272 174 250 172 226C170 209 160 197 145 185L150 179C162 187 172 193 178 199"
         "C180 187 178 175 171 160L178 157C185 171 188 183 190 193C194 179 202 167 212 151L218 155"
         "C210 171 205 183 203 195C212 187 226 181 240 177L243 183C228 190 214 201 209 215"
         "C203 232 205 268 221 290Z")
HOUSE = "M204 233L262 177L318 170V140H343V167L390 161L431 229L421 231V292H214V235Z"


def circles(cs, extra=""):
    return "".join(f'<circle cx="{x}" cy="{y}" r="{r}" {extra}/>' for x, y, r in cs)


def tree(uid, trunk=CREAM):
    return (f'<clipPath id="{uid}">{circles(LOBES)}</clipPath>'
            f'<g fill="{LEAF}">{circles(LOBES)}</g>'
            f'<g clip-path="url(#{uid})"><g fill="{LEAF_LO}">{circles(LO_LOBES)}</g>'
            f'<g fill="{LEAF_HI}">{circles(HI_LOBES)}</g></g>'
            f'<path d="{TRUNK}" fill="{trunk}" stroke="{NAVY}" stroke-width="5" paint-order="stroke" stroke-linejoin="round"/>')


def window(x, y, w, h, glass, bars=True):
    s = f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{glass}" stroke="{NAVY}" stroke-width="4"/>'
    if bars:
        s += (f'<path d="M{x + w / 2} {y}V{y + h}M{x} {y + h / 2}H{x + w}" stroke="{NAVY if glass != NAVY else CREAM}"'
              ' stroke-width="2.4"/>')
    return s


def house(glass=NAVY, detail=True):
    s = f'<path d="M214 230H352V292H214Z" fill="{SIDING}"/><path d="M352 229L390 168L421 226V292H352Z" fill="{SIDING}"/>'
    if detail:
        lines = "".join(f"M216 {y}H350" for y in range(244, 290, 9))
        for y in range(196, 290, 9):
            inset = max(0, (229 - y) * 38 / 61)
            lines += f"M{354 + inset:.1f} {y}H{420 - inset * .84:.1f}"
        s += f'<path d="{lines}" stroke="{SIDING_LO}" stroke-width="2"/>'
    s += f'<path d="M352 230V292" stroke="{NAVY}" stroke-width="4"/>'
    s += f'<path d="M318 142H343V176H318Z" fill="{SIDING}" stroke="{NAVY}" stroke-width="5"/>'
    s += f'<path d="M314 142H347" stroke="{NAVY}" stroke-width="7"/>'
    s += f'<path d="M206 232L263 179L390 163L352 229Z" fill="{ROOF}" stroke="{NAVY}" stroke-width="6" stroke-linejoin="round"/>'
    s += f'<path d="M352 230L390 166L428 229" fill="none" stroke="{NAVY}" stroke-width="8" stroke-linejoin="round" stroke-linecap="round"/>'
    s += window(231, 247, 20, 27, glass) + window(314, 247, 20, 27, glass) + window(376, 247, 20, 27, glass)
    s += f'<rect x="272" y="245" width="21" height="47" fill="{ROOF}" stroke="{NAVY}" stroke-width="4"/><circle cx="288" cy="270" r="2" fill="{CREAM}"/>'
    if detail:
        s += window(384, 199, 11, 17, glass, False)
    return s


def stone(rng, uid, x, y, w, h):
    """An irregular rounded field stone: shaded base with a lit face clipped inside it."""
    pts = []
    for i in range(12):
        a = 2 * math.pi * i / 12
        c, s = math.cos(a), math.sin(a)
        k = rng.uniform(.94, 1.0)
        pts.append((x + w / 2 + w / 2 * k * math.copysign(abs(c) ** .62, c),
                    y + h / 2 + h / 2 * k * math.copysign(abs(s) ** .7, s)))
    d = f"M{pts[0][0]:.1f} {pts[0][1]:.1f}"
    n = len(pts)
    for i in range(n):
        p0, p1, p2, p3 = (pts[(i + j) % n] for j in (-1, 0, 1, 2))
        d += (f"C{p1[0] + (p2[0] - p0[0]) / 6:.1f} {p1[1] + (p2[1] - p0[1]) / 6:.1f} "
              f"{p2[0] - (p3[0] - p1[0]) / 6:.1f} {p2[1] - (p3[1] - p1[1]) / 6:.1f} {p2[0]:.1f} {p2[1]:.1f}")
    d += "Z"
    return (f'<clipPath id="{uid}"><path d="{d}"/></clipPath><path d="{d}" fill="{STONE_LO}"/>'
            f'<g clip-path="url(#{uid})"><path d="{d}" fill="{STONE}" transform="translate({-w * .03:.1f} {-h * .24:.1f})"/></g>')


def wall(uid, x0, x1, y0, rows, h, wmin, wmax, gap, seed, bleed=True):
    rng, out = random.Random(seed), []
    for r in range(rows):
        x = x0 - (rng.uniform(.2, .6) * wmin if r % 2 and bleed else 0)
        while x < x1 - wmin * .3:
            w = rng.uniform(wmin, wmax)
            if x1 - (x + w) < wmin * .6:
                w = x1 - x
            out.append(stone(rng, f"{uid}{r}_{len(out)}", x, y0 + r * (h + gap) + rng.uniform(-.05, .05) * h, w - gap, h))
            x += w
    return "".join(out)


def silhouette(extra=""):
    return circles(LOBES) + f'<path d="{TRUNK}"/><path d="{HOUSE}"/><path d="M206 234L200 200L262 177Z"/>' + extra


def sticker(body, extra, outer, inner):
    """Badge look: cream keyline outside a navy outline, both around the whole shape."""
    sil = silhouette(extra)
    return (f'<g fill="{CREAM}" stroke="{CREAM}" stroke-width="{outer}" stroke-linejoin="round">{sil}</g>'
            f'<g fill="{NAVY}" stroke="{NAVY}" stroke-width="{inner}" stroke-linejoin="round">{sil}</g>{body}')


def emblem(uid, detail=True):
    base = '<rect x="72" y="292" width="368" height="76" rx="18"/>'
    body = tree(uid + "t") + house(detail=detail) + wall(uid + "s", 81, 437, 293, 2, 32, 46, 84, 6, 11, bleed=False)
    return sticker(body, base, 30, 14)


GLYPHS = {  # 100-unit cap height, drawn as 20-unit strokes: (width, path)
    "G": (92, "M80.6 24.3A40 40 0 1 0 80 76.5V53H52"),
    "R": (80, "M10 100V10H42A25 25 0 0 1 42 60H10M40 56L72 106"),
    "E": (74, "M72 10H10V90H73M10 50H66"),
    "Y": (90, "M5 -8L45 58L85 -8M45 54V100"),
    "O": (100, "M50 10A40 40 0 1 0 50 90A40 40 0 1 0 50 10Z"),
    "C": (88, "M80.6 24.3A40 40 0 1 0 80.6 75.7"),
    "K": (86, "M10 0V100M79 -8L12 64M37 39L83 108"),
}


def word(text, x, y, width, uid, gap):
    total = sum(GLYPHS[c][0] for c in text) + gap * (len(text) - 1)
    k, cx, out = width / total, 0, ""
    for c in text:
        out += f'<path transform="translate({cx})" d="{GLYPHS[c][1]}"/>'
        cx += GLYPHS[c][0] + gap
    return (f'<clipPath id="{uid}"><rect x="-5" width="{total + 10}" height="100"/></clipPath>'
            f'<g transform="translate({x} {y}) scale({k:.4f})"><g clip-path="url(#{uid})" fill="none" stroke="{CREAM}"'
            f' stroke-width="20">{out}</g></g>'), 100 * k


def svg(w, h, body):
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">{body}</svg>'


def wordmark():
    # Silo shows this at 112x48, so the canvas is 7:3 and the name is stacked.
    grey, gh = word("GREY", 590, 0, 520, "wg", 15)  # wider tracking gives both lines the same letter height
    rock, rh = word("ROCK", 590, 0, 520, "wr", 9)
    top = (480 - gh - rh - 44) / 2
    grey = grey.replace("translate(590 0)", f"translate(590 {top:.1f})")
    rock = rock.replace("translate(590 0)", f"translate(590 {top + gh + 44:.1f})")
    return svg(1120, 480, f'<g transform="translate(-52 -30) scale(1.29)">{emblem("w")}</g>{grey}{rock}')


def icon():
    sky = (f'<defs><linearGradient id="g" x2="0" y2="1"><stop stop-color="#2c6272"/><stop offset="1" stop-color="{SKY_HI}"/>'
           f'</linearGradient></defs><rect width="512" height="512" fill="url(#g)"/>')
    # The wall runs edge to edge so the tree and house can fill the frame at 36 px.
    scene = sticker(tree("it") + house(detail=False), "", 26, 13)
    return svg(512, 512, sky + f'<circle cx="396" cy="92" r="30" fill="{CREAM}"/>'
               f'<rect y="335" width="512" height="177" fill="{CREAM}"/>'
               f'<g transform="translate(-30 5) scale(1.16)">{scene}</g><rect y="343" width="512" height="169" fill="{NAVY}"/>'
               + wall("is", -14, 540, 354, 2, 72, 105, 165, 11, 5))


def favicon():
    # Redrawn for 16-32 px: two shapes and a wall, nothing thinner than a pixel at 32.
    return svg(64, 64, f'<rect width="64" height="64" rx="13" fill="{SKY}"/>'
               f'<path d="M15 28H22L23 48H14Z" fill="{CREAM}"/>'
               f'<g fill="{CREAM}"><circle cx="13" cy="25" r="8"/><circle cx="19" cy="16" r="10"/><circle cx="26" cy="24" r="8"/></g>'
               f'<path d="M27 34L43 18L59 34H56V48H30V34Z" fill="{CREAM}" stroke="{SKY}" stroke-width="3" paint-order="stroke"/>'
               f'<rect x="39" y="36" width="8" height="12" fill="{NAVY}"/>'
               f'<path d="M0 48H64V51A13 13 0 0 1 51 64H13A13 13 0 0 1 0 51Z" fill="{NAVY}"/>'
               f'<g fill="{STONE}"><rect x="5" y="51" width="16" height="8" rx="3.5"/><rect x="24" y="51" width="18" height="8" rx="3.5"/>'
               f'<rect x="45" y="51" width="14" height="8" rx="3.5"/></g>')


def background():
    # Silo lays a 70% dark scrim and a centred 448px card on top: keep it bright, and flank the card.
    rng = random.Random(4)
    stars = "".join(f'<circle cx="{rng.uniform(0, 2560):.0f}" cy="{rng.uniform(0, 640):.0f}" r="{rng.uniform(1.5, 4):.1f}"'
                    f' opacity="{rng.uniform(.4, .95):.2f}"/>' for _ in range(110))
    shrubs = "".join(f'<circle cx="{x + rng.uniform(-12, 12):.0f}" cy="{rng.uniform(1108, 1130):.0f}" r="{rng.uniform(26, 52):.0f}"/>'
                     for x in range(0, 2600, 46))
    return svg(2560, 1440, f'''<defs>
<linearGradient id="sky" x2="0" y2="1"><stop stop-color="#2f6d80"/><stop offset=".5" stop-color="#76b0bd"/><stop offset=".8" stop-color="#d9e9e6"/></linearGradient>
<radialGradient id="halo"><stop stop-color="{CREAM}" stop-opacity=".6"/><stop offset="1" stop-color="{CREAM}" stop-opacity="0"/></radialGradient></defs>
<rect width="2560" height="1440" fill="url(#sky)"/><g fill="{CREAM}">{stars}</g>
<circle cx="1280" cy="250" r="330" fill="url(#halo)"/><circle cx="1280" cy="250" r="92" fill="{CREAM}"/>
<path d="M0 800C260 690 520 720 800 790C1100 700 1400 660 1720 760C2020 680 2300 690 2560 780V1440H0Z" fill="#a3c8ce"/>
<path d="M0 930C330 820 640 850 960 910C1330 830 1700 840 2010 900C2230 850 2420 860 2560 890V1440H0Z" fill="#73a7b3"/>
<path d="M0 1050C420 960 860 990 1280 1030C1720 970 2180 980 2560 1040V1440H0Z" fill="#4b8495"/>
<g transform="translate(-104 60) scale(3.62)"><g fill="{NAVY}" stroke="{NAVY}" stroke-width="7">{circles(LOBES)}</g>{tree("bt")}</g>
<g transform="translate(1000 152) scale(3.3)"><path d="{HOUSE}" fill="{NAVY}" stroke="{NAVY}" stroke-width="7" stroke-linejoin="round"/>{house(glass="#fff3c9")}</g>
<g fill="{LEAF_LO}">{shrubs}</g><rect y="1138" width="2560" height="302" fill="{NAVY}"/>
{wall("bw", -40, 2620, 1152, 3, 86, 150, 290, 14, 7)}''')


def export(name, source, w, h, fmt="png"):
    uri = "data:image/svg+xml;base64," + base64.b64encode(source.encode()).decode()
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp, "p.html")
        page.write_text(f'<pre id=o></pre><script>const i=new Image();i.onload=()=>{{const c=document.createElement("canvas");'
                        f'c.width={w};c.height={h};c.getContext("2d").drawImage(i,0,0,{w},{h});'
                        f'o.textContent=c.toDataURL("image/{fmt}")}};i.src="{uri}"</script>')
        dom = subprocess.run(["google-chrome-stable", "--headless=new", "--disable-gpu", f"--user-data-dir={tmp}/prof",
                              "--virtual-time-budget=5000", "--dump-dom", page.as_uri()],
                             capture_output=True, text=True, timeout=60, check=True).stdout
    data = re.search(rf'<pre id="o">data:image/{fmt};base64,([^<]+)', dom)
    if not data:
        raise SystemExit(f"{name}: Chrome returned no image")
    (HERE / name).write_bytes(base64.b64decode(data[1]))
    print(name, f"{w}x{h}", (HERE / name).stat().st_size, "bytes")


if __name__ == "__main__":
    export("wordmark.png", wordmark(), 1120, 480)
    export("icon.png", icon(), 1024, 1024)
    (HERE / "favicon.svg").write_text(favicon() + "\n")
    export("sign-in-background.png", background(), 2560, 1440)
