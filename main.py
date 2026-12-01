#!/usr/bin/env python3
"""
Tiny Robot Coffee Buddy — deterministic generative artwork.

Draws one 1024x1024 PNG of a cute tiny robot buddy holding a cup of
coffee, using only the Python standard library (no Pillow, no network,
no randomness beyond a fixed seed). The program writes the image to
/output/entry.png and is fully deterministic: the same input always
produces the same bytes.

Run:  python3 main.py
"""

import math
import os
import struct
import zlib

# ---------------------------------------------------------------- canvas
SIZE = 1024            # output image is SIZE x SIZE
SS = 3                 # supersampling factor for smooth edges
W = SIZE * SS          # working canvas width (3072)
OUT_PATH = "/output/entry.png"


def S(v):
    """Scale a 1024-space coordinate to working-canvas space."""
    return v * SS


# RGB working buffer (row-major, 3 bytes per pixel).
buf = bytearray(W * W * 3)


def _row_bytes(y, rgb):
    return bytes(rgb) * W


def hline(y, x0, x1, rgb):
    """Fill a horizontal span on working-canvas row y (inclusive)."""
    if y < 0 or y >= W:
        return
    x0 = max(0, int(x0))
    x1 = min(W - 1, int(x1))
    if x1 < x0:
        return
    base = (y * W + x0) * 3
    n = x1 - x0 + 1
    buf[base:base + n * 3] = bytes(rgb) * n


def fill_ellipse(cx, cy, rx, ry, rgb):
    """Filled ellipse, centre/radii given in 1024-space."""
    cx, cy, rx, ry = int(S(cx)), int(S(cy)), int(S(rx)), int(S(ry))
    if rx <= 0 or ry <= 0:
        return
    for dy in range(-ry, ry + 1):
        t = 1.0 - (dy / ry) ** 2
        if t < 0:
            continue
        dx = int(rx * math.sqrt(t))
        hline(cy + dy, cx - dx, cx + dx, rgb)


def fill_circle(cx, cy, r, rgb):
    fill_ellipse(cx, cy, r, r, rgb)


def fill_rounded_rect(x0, y0, x1, y1, r, rgb):
    """Filled rounded rectangle, 1024-space coordinates."""
    x0, y0, x1, y1, r = int(S(x0)), int(S(y0)), int(S(x1)), int(S(y1)), int(S(r))
    r = min(r, (x1 - x0) // 2, (y1 - y0) // 2)
    for y in range(y0, y1 + 1):
        if y < y0 + r:  # top corner zone
            dy = (y0 + r) - y
            dx = int(math.sqrt(max(0, r * r - dy * dy)))
            hline(y, x0 + r - dx, x1 - r + dx, rgb)
        elif y > y1 - r:  # bottom corner zone
            dy = y - (y1 - r)
            dx = int(math.sqrt(max(0, r * r - dy * dy)))
            hline(y, x0 + r - dx, x1 - r + dx, rgb)
        else:
            hline(y, x0, x1, rgb)


def fill_polygon(points, rgb):
    """Scanline-filled polygon, points in 1024-space (x, y)."""
    pts = [(int(S(x)), int(S(y))) for x, y in points]
    if len(pts) < 3:
        return
    ys = [p[1] for p in pts]
    y_min, y_max = max(0, min(ys)), min(W - 1, max(ys))
    edges = []
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        if y1 == y2:
            continue
        edges.append((x1, y1, x2, y2))
    for y in range(y_min, y_max + 1):
        xs = []
        for x1, y1, x2, y2 in edges:
            if (y1 <= y < y2) or (y2 <= y < y1):
                t = (y - y1) / (y2 - y1)
                xs.append(x1 + t * (x2 - x1))
        xs.sort()
        for i in range(0, len(xs) - 1, 2):
            hline(y, int(xs[i]), int(xs[i + 1]), rgb)


def disc(cx, cy, r, rgb):
    """Filled disc at working-canvas coordinates (already scaled)."""
    if r <= 0:
        return
    r = int(r)
    for dy in range(-r, r + 1):
        dx = int(math.sqrt(max(0, r * r - dy * dy)))
        hline(cy + dy, cx - dx, cx + dx, rgb)


def thick_line(x1, y1, x2, y2, width, rgb):
    """Line with round caps, 1024-space coords, width in 1024-space."""
    x1, y1, x2, y2 = S(x1), S(y1), S(x2), S(y2)
    w = S(width) / 2.0
    length = math.hypot(x2 - x1, y2 - y1)
    steps = max(1, int(length / max(1.0, w / 2.0)))
    for i in range(steps + 1):
        t = i / steps
        disc(int(x1 + (x2 - x1) * t), int(y1 + (y2 - y1) * t), w, rgb)


def arc_points(cx, cy, r, a0, a1, step_deg=4.0):
    """Points along an arc (angles in degrees, 0 = east, y grows down)."""
    pts = []
    a = a0
    while a <= a1:
        rad = math.radians(a)
        pts.append((cx + r * math.cos(rad), cy + r * math.sin(rad)))
        a += step_deg
    rad = math.radians(a1)
    pts.append((cx + r * math.cos(rad), cy + r * math.sin(rad)))
    return pts


def thick_arc(cx, cy, r, a0, a1, width, rgb):
    pts = arc_points(cx, cy, r, a0, a1)
    for i in range(len(pts) - 1):
        thick_line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1],
                   width, rgb)


def bezier_points(p0, p1, p2, p3, steps=28):
    pts = []
    for i in range(steps + 1):
        t = i / steps
        mt = 1 - t
        x = (mt ** 3 * p0[0] + 3 * mt * mt * t * p1[0]
             + 3 * mt * t * t * p2[0] + t ** 3 * p3[0])
        y = (mt ** 3 * p0[1] + 3 * mt * mt * t * p1[1]
             + 3 * mt * t * t * p2[1] + t ** 3 * p3[1])
        pts.append((x, y))
    return pts


def wavy_steam(x, y0, y1, amp, width, rgb):
    """A rising wavy steam curl, tapering toward the top."""
    pts = bezier_points((x, y0), (x - amp, y0 - (y0 - y1) * 0.35),
                        (x + amp, y0 - (y0 - y1) * 0.65), (x, y1))
    n = len(pts)
    for i, (px, py) in enumerate(pts):
        w = width * (1.0 - 0.55 * i / max(1, n - 1))
        disc(int(S(px)), int(S(py)), S(w) / 2.0, rgb)


def heart(cx, cy, s, rgb):
    """Small heart centred at (cx, cy), size s, 1024-space."""
    fill_circle(cx - 0.45 * s, cy - 0.28 * s, 0.52 * s, rgb)
    fill_circle(cx + 0.45 * s, cy - 0.28 * s, 0.52 * s, rgb)
    fill_polygon([(cx - 0.95 * s, cy - 0.08 * s),
                  (cx + 0.95 * s, cy - 0.08 * s),
                  (cx, cy + 0.95 * s)], rgb)


def sparkle(cx, cy, r, rgb):
    """Four-point star sparkle."""
    k = 0.22
    fill_polygon([(cx, cy - r), (cx + k * r, cy - k * r),
                  (cx + r, cy), (cx + k * r, cy + k * r),
                  (cx, cy + r), (cx - k * r, cy + k * r),
                  (cx - r, cy), (cx - k * r, cy - k * r)], rgb)


def coffee_bean(cx, cy, rx, ry, rgb, line_rgb):
    fill_ellipse(cx, cy, rx, ry, rgb)
    thick_arc(cx, cy, rx * 0.55, 55, 305, 5, line_rgb)


# ---------------------------------------------------------------- palette
CREAM = (255, 253, 246)   # robot body white
CREAM_DK = (255, 243, 222)  # belly panel
OUTLINE = (122, 74, 38)   # warm brown outlines
DARK = (58, 42, 30)       # eyes / coffee
CORAL = (255, 138, 92)    # accents
CORAL_DK = (255, 122, 89)
BLUSH = (255, 179, 160)
GLOW_Y = (255, 197, 61)   # antenna bulb
GLOW_Y_LT = (255, 232, 154)
COFFEE = (107, 66, 38)
BEAN = (122, 82, 48)
BEAN_LINE = (94, 58, 30)
BG_TOP = (255, 247, 233)
BG_BOT = (255, 223, 176)
HALO = (255, 217, 166)
HALO2 = (255, 227, 190)
BOKEH1 = (255, 201, 138)
BOKEH2 = (255, 241, 214)
SHADOW = (240, 192, 145)
SHADOW2 = (232, 174, 114)
STEAM = (255, 233, 201)


def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


# ---------------------------------------------------------------- drawing
def draw():
    # 1. Background: warm vertical gradient.
    for y in range(W):
        t = y / max(1, W - 1)
        rgb = lerp(BG_TOP, BG_BOT, t)
        buf[y * W * 3:(y + 1) * W * 3] = bytes(rgb) * W

    # 2. Soft halo disc behind the robot (two opaque steps = soft glow).
    fill_circle(512, 470, 400, HALO)
    fill_circle(512, 470, 330, HALO2)

    # 3. Bokeh dots in the corners.
    for (x, y, r, c) in [(140, 150, 46, BOKEH2), (880, 130, 34, BOKEH1),
                         (905, 830, 52, BOKEH2), (120, 850, 38, BOKEH1),
                         (850, 950, 26, BOKEH1), (180, 950, 22, BOKEH2)]:
        fill_circle(x, y, r, c)

    # 4. Floor shadow (two soft steps).
    fill_ellipse(512, 898, 265, 40, SHADOW)
    fill_ellipse(512, 898, 215, 30, SHADOW2)

    # 5. Left arm (waving) — outline pass, then fill pass.
    thick_line(382, 630, 312, 528, 46, OUTLINE)
    thick_line(382, 630, 312, 528, 32, CREAM)
    # Waving mitt: outline disc + fill disc + three fingers.
    fill_circle(300, 512, 44, OUTLINE)
    fill_circle(300, 512, 34, CREAM)
    for (fx, fy) in [(266, 472), (298, 458), (330, 472)]:
        fill_circle(fx, fy, 19, OUTLINE)
        fill_circle(fx, fy, 13, CREAM)

    # 6. Feet (drawn before the body so the body covers their tops).
    for (x0, x1) in [(398, 482), (542, 626)]:
        fill_rounded_rect(x0 - 6, 788, x1 + 6, 844, 24, OUTLINE)
        fill_rounded_rect(x0, 794, x1, 838, 20, CORAL)

    # 7. Body — outline pass, then fill, then belly panel.
    fill_rounded_rect(366, 534, 658, 806, 66, OUTLINE)
    fill_rounded_rect(372, 540, 652, 800, 60, CREAM)
    fill_rounded_rect(412, 596, 612, 772, 40, CREAM_DK)
    # Chest heart.
    heart(512, 662, 26, CORAL_DK)
    # Two little belly bolts.
    fill_circle(512, 724, 9, OUTLINE)
    fill_circle(512, 724, 5, CORAL)

    # 8. Right arm reaching for the cup (outline + fill).
    thick_line(642, 636, 700, 698, 46, OUTLINE)
    thick_line(642, 636, 700, 698, 32, CREAM)

    # 9. Ears (behind the head).
    for (x0, x1) in [(318, 352), (672, 706)]:
        fill_rounded_rect(x0, 418, x1, 502, 16, OUTLINE)
        fill_rounded_rect(x0 + 4, 424, x1 - 4, 496, 12, CORAL)
    fill_circle(335, 460, 10, GLOW_Y_LT)
    fill_circle(689, 460, 10, GLOW_Y_LT)

    # 10. Antenna (rod first, head will cover its base; bulb on top).
    thick_line(512, 316, 512, 238, 14, OUTLINE)
    thick_line(512, 316, 512, 238, 8, CORAL)
    fill_circle(512, 212, 42, GLOW_Y_LT)
    fill_circle(512, 212, 34, GLOW_Y)
    fill_circle(500, 200, 12, (255, 246, 205))

    # 11. Head — outline pass, then fill.
    fill_rounded_rect(342, 294, 682, 566, 116, OUTLINE)
    fill_rounded_rect(348, 300, 676, 560, 110, CREAM)

    # 12. Face.
    # Happy eyebrows.
    thick_arc(448, 442, 46, 195, 345, 9, OUTLINE)
    thick_arc(576, 442, 46, 195, 345, 9, OUTLINE)
    # Big shiny eyes.
    fill_ellipse(448, 448, 34, 44, DARK)
    fill_ellipse(576, 448, 34, 44, DARK)
    fill_circle(437, 430, 12, (255, 255, 255))
    fill_circle(565, 430, 12, (255, 255, 255))
    fill_circle(459, 458, 5, (255, 255, 255))
    fill_circle(587, 458, 5, (255, 255, 255))
    # Smile.
    thick_arc(512, 452, 48, 25, 155, 10, OUTLINE)
    # Blush cheeks.
    fill_ellipse(394, 506, 30, 18, BLUSH)
    fill_ellipse(630, 506, 30, 18, BLUSH)

    # 13. Coffee cup in the robot's right hand.
    # Saucer.
    fill_ellipse(762, 794, 74, 15, HALO)
    fill_ellipse(762, 792, 66, 12, (255, 236, 200))
    # Handle (behind the cup body).
    thick_arc(822, 722, 30, -70, 70, 22, OUTLINE)
    thick_arc(822, 722, 30, -70, 70, 12, CREAM)
    # Cup body.
    fill_rounded_rect(700, 654, 818, 792, 20, OUTLINE)
    fill_rounded_rect(706, 660, 812, 786, 16, CREAM)
    # Coral band.
    fill_polygon([(706, 700), (812, 700), (812, 738), (706, 738)], CORAL)
    # Coffee surface + latte heart.
    fill_ellipse(759, 664, 48, 13, COFFEE)
    heart(759, 664, 9, (232, 196, 160))
    # Steam curls rising from the cup.
    wavy_steam(736, 648, 566, 16, 11, STEAM)
    wavy_steam(786, 648, 574, 14, 10, STEAM)

    # 14. Floating coffee beans, sparkles and a little heart.
    coffee_bean(214, 330, 30, 20, BEAN, BEAN_LINE)
    coffee_bean(836, 356, 26, 18, BEAN, BEAN_LINE)
    coffee_bean(176, 690, 22, 15, BEAN, BEAN_LINE)
    sparkle(300, 250, 18, GLOW_Y)
    sparkle(716, 250, 14, GLOW_Y)
    sparkle(880, 560, 16, GLOW_Y)
    sparkle(150, 520, 12, GLOW_Y)
    heart(668, 268, 13, CORAL_DK)


# ---------------------------------------------------------------- downsample
def downsample():
    """Box-average the SSx working canvas down to SIZE x SIZE (RGB)."""
    out = bytearray(SIZE * SIZE * 3)
    for oy in range(SIZE):
        rows = []
        for sy in range(oy * SS, oy * SS + SS):
            base = sy * W * 3
            rows.append(buf[base:base + W * 3])
        # Horizontal pass per source row, then vertical average.
        acc = [0] * (SIZE * 3)
        for row in rows:
            r = row[0::3]
            g = row[1::3]
            b = row[2::3]
            rh = bytes((a + b + c) // 3 for a, b, c in
                       zip(r[0::3], r[1::3], r[2::3]))
            gh = bytes((a + b + c) // 3 for a, b, c in
                       zip(g[0::3], g[1::3], g[2::3]))
            bh = bytes((a + b + c) // 3 for a, b, c in
                       zip(b[0::3], b[1::3], b[2::3]))
            for i in range(SIZE):
                acc[i * 3] += rh[i]
                acc[i * 3 + 1] += gh[i]
                acc[i * 3 + 2] += bh[i]
        obase = oy * SIZE * 3
        for i in range(SIZE * 3):
            out[obase + i] = acc[i] // SS
    return bytes(out)


# ---------------------------------------------------------------- PNG encode
def write_png(path, rgb):
    """Encode raw RGB bytes as a PNG (filter 0, zlib level 9)."""
    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2, 0, 0, 0)
    raw = bytearray()
    stride = SIZE * 3
    for y in range(SIZE):
        raw.append(0)  # filter: None
        raw += rgb[y * stride:(y + 1) * stride]
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


def main():
    draw()
    rgb = downsample()
    n = write_png(OUT_PATH, rgb)
    print(f"wrote {OUT_PATH}: {SIZE}x{SIZE}, {n} bytes")


if __name__ == "__main__":
    main()
