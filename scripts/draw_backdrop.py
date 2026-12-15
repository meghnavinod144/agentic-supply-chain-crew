"""Draws the original warehouse background, in morning sunlight, as SVG.

    python scripts/draw_backdrop.py > webapp/control-room/public/backdrop.svg
"""
import random
import sys

W, H = 1600, 1000
VX, VY = 800, 430            # vanishing point at the far end of the aisle
random.seed(7)
out = []
add = out.append


def toward(x, y, f):
    """A point moved toward the vanishing point: f=1 is near, smaller is further away."""
    return VX + (x - VX) * f, VY + (y - VY) * f


def poly(points, fill, extra=""):
    add(f'<polygon points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in points)}" fill="{fill}" {extra}/>')


add(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" preserveAspectRatio="xMidYMid slice">')
add("<!-- An original drawing of a warehouse aisle, generated for this project. -->")
add("""<defs>
 <linearGradient id="ceiling" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#6f6658"/><stop offset="1" stop-color="#b9a588"/></linearGradient>
 <linearGradient id="floor" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#d8cbb4"/><stop offset="1" stop-color="#9c9180"/></linearGradient>
 <radialGradient id="lamp"><stop offset="0" stop-color="#fff6dc"/><stop offset="0.35" stop-color="#ffd98a" stop-opacity="0.85"/><stop offset="1" stop-color="#ffb347" stop-opacity="0"/></radialGradient>
 <radialGradient id="haze" cx="0.5" cy="0.43" r="0.6"><stop offset="0" stop-color="#fff1cf" stop-opacity="0.75"/><stop offset="1" stop-color="#ffe3a8" stop-opacity="0"/></radialGradient>
 <linearGradient id="beam" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff4d6" stop-opacity="0.6"/><stop offset="1" stop-color="#ffe6a8" stop-opacity="0"/></linearGradient>
 <linearGradient id="window" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fffdf3"/><stop offset="1" stop-color="#ffe9b8"/></linearGradient>
 <linearGradient id="morning" x1="1" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ffd27a" stop-opacity="0.35"/><stop offset="0.6" stop-color="#ffd27a" stop-opacity="0.08"/><stop offset="1" stop-color="#7fa7d9" stop-opacity="0.12"/></linearGradient>
</defs>""")
add(f'<rect width="{W}" height="{H}" fill="url(#ceiling)"/>')
poly([(0, H), (W, H), toward(W, H, 0.12), toward(0, H, 0.12)], "url(#floor)")

# yellow safety lines on the floor, running to the far end
for x0 in (520, 1080):
    near_a, near_b = (x0 - 10, H), (x0 + 10, H)
    poly([near_a, near_b, toward(*near_b, 0.12), toward(*near_a, 0.12)], "#e7b416", 'opacity="0.9"')
# dashed centre line
for i in range(12):
    f1, f2 = 1 - i * 0.075, 1 - i * 0.075 - 0.035
    if f2 < 0.12:
        break
    poly([toward(796, H, f1), toward(804, H, f1), toward(804, H, f2), toward(796, H, f2)], "#f1f1ea", 'opacity="0.8"')

BOX_COLOURS = ["#b07a45", "#c48b52", "#a66a3a", "#d39a5c", "#2f6db5", "#3a7fd0", "#c0442f", "#8f9aa6"]


def rack(side):
    """One side of the aisle: uprights, beams and boxes, near to far."""
    sign = -1 if side == "left" else 1
    near_x = VX + sign * 820           # the rack's face, close to the viewer
    top, bottom = 40, 930
    depths = [1.0, 0.72, 0.54, 0.42, 0.33, 0.27, 0.22, 0.18, 0.15]
    levels = [bottom, 760, 590, 420, 250, top]
    for d_near, d_far in zip(depths, depths[1:], strict=False):
        for lv in range(len(levels) - 1):
            y_low, y_high = levels[lv], levels[lv + 1]
            # a few boxes and pallets on each shelf
            slots = random.choice([2, 3, 3, 4])
            for s in range(slots):
                if random.random() < 0.12:
                    continue
                a = d_near + (d_far - d_near) * (s / slots)
                b = d_near + (d_far - d_near) * ((s + 0.86) / slots)
                fill_h = random.uniform(0.55, 0.9)
                y_top = y_low + (y_high - y_low) * fill_h
                colour = random.choice(BOX_COLOURS)
                poly([toward(near_x, y_low - 8, a), toward(near_x, y_top, a),
                      toward(near_x, y_top, b), toward(near_x, y_low - 8, b)], colour)
                # pallet strip under the boxes
                poly([toward(near_x, y_low, a), toward(near_x, y_low - 10, a),
                      toward(near_x, y_low - 10, b), toward(near_x, y_low, b)], "#6b5a43")
    # orange beams along each shelf level
    for y in levels[1:-1] + [bottom]:
        poly([toward(near_x, y, 1.0), toward(near_x, y - 14, 1.0),
              toward(near_x, y - 14, depths[-1]), toward(near_x, y, depths[-1])], "#e0772b")
    # blue uprights at each bay
    for d in depths:
        x1, _ = toward(near_x, 0, d)
        _, yt = toward(near_x, top, d)
        _, yb = toward(near_x, bottom, d)
        w = 16 * d
        poly([(x1 - w, yt), (x1 + w, yt), (x1 + w, yb), (x1 - w, yb)], "#24508f")


rack("left")
rack("right")

# rows of ceiling lights getting smaller towards the far end
for x in (420, 800, 1180):
    for f in (1.0, 0.7, 0.5, 0.37, 0.28, 0.21):
        cx, cy = toward(x, 20, f)
        r = 95 * f
        add(f'<ellipse cx="{cx:.1f}" cy="{cy:.1f}" rx="{r * 1.6:.1f}" ry="{r:.1f}" fill="url(#lamp)"/>')
        poly([(cx - 40 * f, cy - 4 * f), (cx + 40 * f, cy - 4 * f), (cx + 40 * f, cy + 4 * f), (cx - 40 * f, cy + 4 * f)], "#fffbe8")

add(f'<rect width="{W}" height="{H}" fill="url(#haze)"/>')
# morning sun: high windows on the upper right, with light beams falling across the aisle
for i, (wx, f) in enumerate(((1330, 1.0), (1150, 0.78), (1020, 0.62), (940, 0.5))):
    x0, y0 = toward(wx, 25, f)
    w, h = 150 * f, 70 * f
    add(f'<rect x="{x0 - w / 2:.1f}" y="{y0:.1f}" width="{w:.1f}" height="{h:.1f}" rx="4" fill="url(#window)" opacity="0.95"/>')
    poly([(x0 - w / 2, y0 + h), (x0 + w / 2, y0 + h),
          (x0 - 260 - 420 * f, 1000), (x0 - 620 - 520 * f, 1000)], "url(#beam)", 'opacity="0.8"')
add(f'<rect width="{W}" height="{H}" fill="url(#morning)"/>')
# a forklift far down the aisle
fx, fy = toward(800, 900, 0.32)
add(f'<rect x="{fx - 34:.1f}" y="{fy - 54:.1f}" width="68" height="48" rx="6" fill="#e9b81a"/>')
add(f'<rect x="{fx - 22:.1f}" y="{fy - 90:.1f}" width="44" height="38" rx="4" fill="#20252c"/>')
add(f'<circle cx="{fx - 20:.1f}" cy="{fy - 4:.1f}" r="9" fill="#1b1d21"/><circle cx="{fx + 20:.1f}" cy="{fy - 4:.1f}" r="9" fill="#1b1d21"/>')
add("</svg>")
sys.stdout.write("\n".join(out))
