#!/usr/bin/env python3
"""Draw the Grey Rock branding set for Pocket ID, using the parts of the Silo set.

Usage: python3 generate.py    (needs google-chrome-stable; no Python packages)
"""
import importlib.util
import random
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("silo", HERE.parent / "silo" / "generate.py")
silo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(silo)
silo.HERE = HERE  # export() writes next to this script
NAVY, CREAM, SKY, LEAF_HI, LEAF_LO, STONE = silo.NAVY, silo.CREAM, silo.SKY, silo.LEAF_HI, silo.LEAF_LO, silo.STONE
LIT = "#fff3c9"


def keyhole(x, y, r, fill):
    """The Pocket ID keyhole, used as the door of the house; (x, y) is the center of the round part."""
    return (f'<g fill="{fill}"><circle cx="{x}" cy="{y}" r="{r}"/>'
            f'<path d="M{x - r * .42:.2f} {y}H{x + r * .42:.2f}L{x + r * .85:.2f} {y + r * 2.5:.2f}H{x - r * .85:.2f}Z"/></g>')


def mark(leaf, trunk, wall, hole, stones):
    """Tree, house and wall on a 64 grid, for 16-32 px: nothing thinner than a pixel at 24."""
    roof = "M25.5 32L44 11L62.5 32H59V49H29V32Z"
    return (f'<mask id="m" maskUnits="userSpaceOnUse" x="0" y="0" width="64" height="64"><rect width="64" height="64" fill="#fff"/>'
            f'<path d="{roof}" stroke="#000" stroke-width="5" stroke-linejoin="round"/></mask>'
            f'<g mask="url(#m)"><path d="M13.5 24H21.5L23.5 49H11.5Z" fill="{trunk}"/>'
            f'<g fill="{leaf}"><circle cx="11" cy="24" r="9.5"/><circle cx="18.5" cy="13.5" r="11"/><circle cx="26" cy="23" r="9.5"/></g></g>'
            f'<path d="{roof}" fill="{wall}" stroke="{wall}" stroke-width="1.5" stroke-linejoin="round"/>' + keyhole(44, 30, 5.2, hole)
            + f'<g fill="{stones}"><rect x="1.5" y="52" width="18" height="9.5" rx="4"/><rect x="22" y="52" width="21" height="9.5" rx="4"/>'
              f'<rect x="45.5" y="52" width="17" height="9.5" rx="4"/></g>')


def logo_light():
    return silo.svg(64, 64, mark(LEAF_HI, NAVY, NAVY, CREAM, SKY))


def logo_dark():
    return silo.svg(64, 64, mark(LEAF_HI, CREAM, CREAM, NAVY, STONE))


def favicon():
    # Browser tabs show this at 16 px, too small for the tree: the house and keyhole fill the tile.
    return silo.svg(64, 64, f'<rect width="64" height="64" rx="13" fill="{SKY}"/>'
                    f'<path d="M5 31L32 6L59 31H53V50H11V31Z" fill="{CREAM}" stroke="{CREAM}" stroke-width="2" stroke-linejoin="round"/>'
                    + keyhole(32, 27, 7.5, NAVY)
                    + f'<path d="M0 50H64V51A13 13 0 0 1 51 64H13A13 13 0 0 1 0 51Z" fill="{NAVY}"/>'
                      f'<g fill="{STONE}"><rect x="7" y="53" width="22" height="7" rx="3"/><rect x="34" y="53" width="22" height="7" rx="3"/></g>')


def email_logo():
    # Carries its own background, because mail clients can turn the white card dark.
    return silo.svg(64, 64, f'<rect width="64" height="64" rx="13" fill="{NAVY}"/>'
                    f'<g transform="translate(6.4 5.6) scale(.8)">{mark(LEAF_HI, CREAM, CREAM, NAVY, STONE)}</g>')


def scenery(w, ground, seed):
    rng = random.Random(seed)
    stars = "".join(f'<circle cx="{rng.uniform(0, w):.0f}" cy="{rng.uniform(0, ground * .6):.0f}" r="{rng.uniform(1.5, 4.5):.1f}"'
                    f' opacity="{rng.uniform(.4, .95):.2f}"/>' for _ in range(120))
    shrubs = "".join(f'<circle cx="{x + rng.uniform(-12, 12):.0f}" cy="{ground + rng.uniform(-22, 0):.0f}" r="{rng.uniform(26, 52):.0f}"/>'
                     for x in range(0, w + 40, 46))
    return stars, shrubs


def background():
    # Panel layout crops this to about 4:5 around the center, the card layout to 16:9, phones to a short strip:
    # everything that matters stays in the middle 1440x1440.
    stars, shrubs = scenery(2560, 1480, 9)
    k, tx, ty = 3.9, 289, 341
    return silo.svg(2560, 1920, f'''<defs>
<linearGradient id="sky" x2="0" y2="1"><stop stop-color="#235a6b"/><stop offset=".45" stop-color="#6aa5b3"/><stop offset=".75" stop-color="#d9e9e6"/></linearGradient>
<radialGradient id="halo"><stop stop-color="{CREAM}" stop-opacity=".55"/><stop offset="1" stop-color="{CREAM}" stop-opacity="0"/></radialGradient></defs>
<rect width="2560" height="1920" fill="url(#sky)"/><g fill="{CREAM}">{stars}</g>
<circle cx="1660" cy="520" r="340" fill="url(#halo)"/><circle cx="1660" cy="520" r="96" fill="{CREAM}"/>
<path d="M0 1130C260 1020 520 1050 800 1120C1100 1030 1400 990 1720 1090C2020 1010 2300 1020 2560 1110V1920H0Z" fill="#a3c8ce"/>
<path d="M0 1260C330 1150 640 1180 960 1240C1330 1160 1700 1170 2010 1230C2230 1180 2420 1190 2560 1220V1920H0Z" fill="#73a7b3"/>
<path d="M0 1380C420 1290 860 1320 1280 1360C1720 1300 2180 1310 2560 1370V1920H0Z" fill="#4b8495"/>
<g transform="translate({tx} {ty}) scale({k})"><g fill="{NAVY}" stroke="{NAVY}" stroke-width="7" stroke-linejoin="round">{silo.silhouette()}</g>
{silo.tree("bt")}{silo.house(glass=LIT)}<rect x="284" y="266" width="7" height="8" fill="{silo.ROOF}"/>{keyhole(282.5, 262, 4.6, LIT)}</g>
<g fill="{LEAF_LO}">{shrubs}</g><rect y="1480" width="2560" height="440" fill="{NAVY}"/>
{silo.wall("bw", -40, 2620, 1496, 4, 92, 150, 290, 14, 7)}''')


def profile():
    # Shown in a circle at about 36 px in place of the user's initials.
    return silo.svg(512, 512, f'<defs><linearGradient id="g" x2="0" y2="1"><stop stop-color="#2c6272"/><stop offset="1" stop-color="{silo.SKY_HI}"/>'
                    f'</linearGradient></defs><rect width="512" height="512" fill="url(#g)"/>'
                    f'<g fill="{CREAM}"><circle cx="256" cy="190" r="86"/><path d="M96 512V440A132 132 0 0 1 228 308H284A132 132 0 0 1 416 440V512Z"/></g>'
                    f'<rect y="392" width="512" height="120" fill="{NAVY}"/>' + silo.wall("ps", -14, 540, 404, 1, 84, 118, 165, 12, 5))


if __name__ == "__main__":
    for name, source in (("logo-light.svg", logo_light()), ("logo-dark.svg", logo_dark()), ("favicon.svg", favicon())):
        (HERE / name).write_text(source + "\n")
        print(name)
    silo.export("email-logo.png", email_logo(), 512, 512)
    silo.export("default-profile-picture.png", profile(), 512, 512)
    silo.export("sign-in-background.webp", background(), 2560, 1920, "webp")
