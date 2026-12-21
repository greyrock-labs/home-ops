#!/usr/bin/env python3
"""Write background.svg: low-poly dark rock with a teal glow and a faint copy of the G mark.

Run from this folder: python3 background.py > background.svg
The fixed seed keeps the output identical between runs.
"""

import math
import random

random.seed(7)
W, H = 1920, 1080
GLOW_X, GLOW_Y = 1380, 420

# Jittered grid of points, split into triangles.
cols, rows = 14, 9
pts = [
    [
        (
            min(W, max(0, c * W / cols + (random.uniform(-45, 45) if 0 < c < cols else 0))),
            min(H, max(0, r * H / rows + (random.uniform(-40, 40) if 0 < r < rows else 0))),
        )
        for c in range(cols + 1)
    ]
    for r in range(rows + 1)
]


def shade(x, y):
    """Darker toward the left, with a teal lift around the glow."""
    base = 14 + int(10 * (x / W)) + random.randint(-4, 4)
    t = max(0, 1 - math.hypot(x - GLOW_X, y - GLOW_Y) / 900)
    return (base, base + 3 + int(18 * t), base + 8 + int(16 * t))


out = [
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1920 1080" preserveAspectRatio="xMidYMid slice">',
    "  <defs>",
    f'    <radialGradient id="glow" cx="{GLOW_X}" cy="{GLOW_Y}" r="760" gradientUnits="userSpaceOnUse">',
    '      <stop offset="0" stop-color="#2dd4bf" stop-opacity="0.22"/>',
    '      <stop offset="1" stop-color="#2dd4bf" stop-opacity="0"/>',
    "    </radialGradient>",
    "  </defs>",
    '  <rect width="1920" height="1080" fill="#0b1015"/>',
    '  <g stroke="#ffffff" stroke-opacity="0.035" stroke-width="1">',
]
for r in range(rows):
    for c in range(cols):
        a, b, cc, d = pts[r][c], pts[r][c + 1], pts[r + 1][c], pts[r + 1][c + 1]
        tris = ((a, b, d), (a, d, cc)) if (r + c) % 2 else ((a, b, cc), (b, d, cc))
        for tri in tris:
            cx = sum(p[0] for p in tri) / 3
            cy = sum(p[1] for p in tri) / 3
            points = " ".join("%.0f,%.0f" % p for p in tri)
            out.append('    <polygon points="%s" fill="#%02x%02x%02x"/>' % ((points,) + shade(cx, cy)))
out.append("  </g>")
out.append('  <rect width="1920" height="1080" fill="url(#glow)"/>')

# The logo's geometry (512 viewBox, see logo-dark.svg) scaled about the glow centre.
s = 1.9
ox, oy = GLOW_X - 256 * s, GLOW_Y - 256 * s


def P(x, y):
    return "%.1f %.1f" % (ox + x * s, oy + y * s)


out += [
    '  <g opacity="0.06">',
    '    <path fill="none" stroke="#e5e7eb" d="M%sA%.0f %.0f 0 1 0 %s" stroke-width="%.0f"/>'
    % (P(401.5, 133.9), 190 * s, 190 * s, P(443.7, 226.3), 56 * s),
    '    <rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="#e5e7eb"/>'
    % (ox + 272 * s, oy + 228 * s, 174 * s, 56 * s),
    "  </g>",
    '  <path d="M%sA%.0f %.0f 0 1 0 %s" fill="none" stroke="#2dd4bf" stroke-opacity="0.18" stroke-width="%.0f" stroke-linecap="round"/>'
    % (P(371.8, 168.7), 145 * s, 145 * s, P(395.4, 296), 12 * s),
    "</svg>",
]
print("\n".join(out))
