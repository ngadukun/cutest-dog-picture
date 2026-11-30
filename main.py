#!/usr/bin/env python3
"""Cutest Dog Picture Showdown - make.fun entry.

Draws an original cute golden puppy face, purely in code, with the
Python standard library only: a small software rasterizer (ellipses,
rotated ellipses, polygons, thick curves) paints a 900x900 RGB canvas,
and a hand-rolled zlib+struct PNG encoder writes it out.

No Pillow, no numpy, no font files, no network, no clock, no random
numbers: the output is fully deterministic.

Usage: python3 main.py
Writes entry.png into $MAKEFUN_OUTPUT_DIR (or ./output/ next to this
file) and prints a one-line summary.
"""

import math
import os
import struct
import sys
import zlib

W = 900
H = 900

# ---------------------------------------------------------------- palette
CREAM_TOP = (255, 246, 220)
CREAM_BOTTOM = (255, 223, 158)
GOLD = (242, 181, 68)
GOLD_LIGHT = (247, 201, 107)
EAR_BROWN = (138, 90, 43)
EAR_DARK = (110, 69, 31)
EAR_INNER = (176, 122, 69)
MUZZLE = (255, 241, 207)
DARK = (43, 26, 18)
NOSE = (36, 22, 16)
MOUTH = (90, 58, 34)
TONGUE = (242, 125, 143)
TONGUE_DARK = (214, 96, 116)
BLUSH = (246, 164, 143)
BANDANA = (228, 87, 46)
BANDANA_DARK = (198, 62, 30)
WHITE = (255, 255, 255)
BALL = (242, 209, 61)
BALL_STRIPE = (255, 255, 255)
PAW = (232, 164, 92)


class Canvas:
    """A plain RGB pixel buffer with simple filled-shape drawing."""

    def __init__(self, width, height):
        self.w = width
        self.h = height
        self.px = bytearray(width * height * 3)

    def _idx(self, x, y):
        return (y * self.w + x) * 3

    def set(self, x, y, color, alpha=1.0):
        if x < 0 or y < 0 or x >= self.w or y >= self.h:
            return
        i = self._idx(x, y)
        if alpha >= 1.0:
            self.px[i] = color[0]
            self.px[i + 1] = color[1]
            self.px[i + 2] = color[2]
        else:
            inv = 1.0 - alpha
            self.px[i] = int(color[0] * alpha + self.px[i] * inv)
            self.px[i + 1] = int(color[1] * alpha + self.px[i + 1] * inv)
            self.px[i + 2] = int(color[2] * alpha + self.px[i + 2] * inv)

    def fill_rect(self, x0, y0, x1, y1, color, alpha=1.0):
        for y in range(max(0, y0), min(self.h, y1)):
            for x in range(max(0, x0), min(self.w, x1)):
                self.set(x, y, color, alpha)

    def ellipse(self, cx, cy, rx, ry, color, alpha=1.0):
        """Axis-aligned filled ellipse."""
        for y in range(max(0, cy - ry), min(self.h, cy + ry + 1)):
            dy = (y - cy) / ry
            rem = 1.0 - dy * dy
            if rem < 0:
                continue
            dx = rx * math.sqrt(rem)
            x0 = int(math.ceil(cx - dx))
            x1 = int(math.floor(cx + dx))
            for x in range(max(0, x0), min(self.w, x1 + 1)):
                self.set(x, y, color, alpha)

    def circle(self, cx, cy, r, color, alpha=1.0):
        self.ellipse(cx, cy, r, r, color, alpha)

    def ellipse_rot(self, cx, cy, rx, ry, angle_deg, color, alpha=1.0):
        """Filled ellipse rotated by angle_deg (clockwise, degrees)."""
        a = math.radians(angle_deg)
        ca, sa = math.cos(a), math.sin(a)
        # Bounding radius of the rotated ellipse.
        br = int(math.ceil(math.sqrt((rx * ca) ** 2 + (ry * sa) ** 2)))
        bh = int(math.ceil(math.sqrt((rx * sa) ** 2 + (ry * ca) ** 2)))
        for y in range(max(0, cy - bh), min(self.h, cy + bh + 1)):
            for x in range(max(0, cx - br), min(self.w, cx + br + 1)):
                dx = x - cx
                dy = y - cy
                # Rotate the point back by -angle.
                ux = dx * ca + dy * sa
                uy = -dx * sa + dy * ca
                if (ux / rx) ** 2 + (uy / ry) ** 2 <= 1.0:
                    self.set(x, y, color, alpha)

    def polygon(self, points, color, alpha=1.0):
        """Filled polygon via a scanline fill."""
        ys = [p[1] for p in points]
        y0, y1 = max(0, min(ys)), min(self.h - 1, max(ys))
        n = len(points)
        for y in range(y0, y1 + 1):
            xs = []
            for i in range(n):
                x1, y1p = points[i]
                x2, y2p = points[(i + 1) % n]
                if (y1p <= y < y2p) or (y2p <= y < y1p):
                    t = (y - y1p) / (y2p - y1p)
                    xs.append(x1 + t * (x2 - x1))
            xs.sort()
            for j in range(0, len(xs) - 1, 2):
                for x in range(max(0, int(math.ceil(xs[j]))),
                               min(self.w, int(math.floor(xs[j + 1])) + 1)):
                    self.set(x, y, color, alpha)

    def thick_line(self, x0, y0, x1, y1, width, color, alpha=1.0):
        """A line drawn as a chain of filled circles."""
        dist = math.hypot(x1 - x0, y1 - y0)
        steps = max(1, int(dist * 2))
        r = width / 2.0
        for i in range(steps + 1):
            t = i / steps
            self.circle(int(x0 + (x1 - x0) * t), int(y0 + (y1 - y0) * t),
                        int(math.ceil(r)), color, alpha)

    def bezier(self, p0, p1, p2, width, color, alpha=1.0):
        """Quadratic Bezier curve drawn thick."""
        steps = 60
        prev = None
        for i in range(steps + 1):
            t = i / steps
            x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0]
            y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1]
            if prev is not None:
                self.thick_line(int(prev[0]), int(prev[1]), int(x), int(y),
                                width, color, alpha)
            prev = (x, y)


def gradient_background(cv):
    """Warm cream vertical gradient, lighter at the top."""
    for y in range(H):
        t = y / (H - 1)
        r = int(CREAM_TOP[0] + (CREAM_BOTTOM[0] - CREAM_TOP[0]) * t)
        g = int(CREAM_TOP[1] + (CREAM_BOTTOM[1] - CREAM_TOP[1]) * t)
        b = int(CREAM_TOP[2] + (CREAM_BOTTOM[2] - CREAM_TOP[2]) * t)
        base = y * W * 3
        for x in range(W):
            i = base + x * 3
            cv.px[i] = r
            cv.px[i + 1] = g
            cv.px[i + 2] = b


def paw_print(cv, cx, cy, scale, color, alpha):
    """One little paw print: a pad plus three toe beans."""
    cv.ellipse(int(cx), int(cy + 12 * scale), int(20 * scale),
               int(15 * scale), color, alpha)
    for dx, dy in ((-24, -12), (0, -20), (24, -12)):
        cv.ellipse(int(cx + dx * scale), int(cy + dy * scale),
                   int(9 * scale), int(12 * scale), color, alpha)


def draw_puppy(cv):
    # --- soft bokeh dots, faint, for a warm sunny feel ---
    for (x, y, r) in ((140, 180, 70), (780, 150, 85), (830, 430, 55),
                      (80, 480, 48), (180, 780, 60), (760, 700, 40)):
        cv.circle(x, y, r, WHITE, 0.10)

    # --- faint paw prints in the corners ---
    paw_print(cv, 95, 110, 1.0, PAW, 0.20)
    paw_print(cv, 805, 105, 0.9, PAW, 0.20)
    paw_print(cv, 100, 800, 0.9, PAW, 0.18)

    # --- floppy ears, behind the head ---
    cv.ellipse_rot(228, 440, 100, 178, -18, EAR_BROWN)
    cv.ellipse_rot(672, 440, 100, 178, 18, EAR_BROWN)
    cv.ellipse_rot(228, 440, 100, 178, -18, EAR_DARK, 0.25)
    cv.ellipse_rot(672, 440, 100, 178, 18, EAR_DARK, 0.25)
    cv.ellipse_rot(255, 445, 58, 120, -18, EAR_INNER)
    cv.ellipse_rot(645, 445, 58, 120, 18, EAR_INNER)

    # --- head ---
    cv.ellipse(450, 430, 248, 232, GOLD)
    # lighter forehead patch and a little tuft on top
    cv.ellipse(450, 320, 150, 78, GOLD_LIGHT, 0.85)
    cv.ellipse(450, 218, 42, 34, GOLD_LIGHT)
    cv.ellipse(478, 224, 30, 26, GOLD_LIGHT)

    # --- muzzle ---
    cv.ellipse(450, 545, 152, 106, MUZZLE)

    # --- blush cheeks ---
    cv.ellipse(298, 522, 40, 25, BLUSH, 0.55)
    cv.ellipse(602, 522, 40, 25, BLUSH, 0.55)

    # --- eyes: big, dark and glossy ---
    for ex in (348, 552):
        cv.circle(ex, 398, 43, DARK)
        cv.circle(ex - 13, 384, 14, WHITE)
        cv.circle(ex + 13, 412, 6, WHITE)
    # happy eyebrow arcs above the eyes
    cv.bezier((312, 336), (348, 318), (384, 336), 9, GOLD_LIGHT)
    cv.bezier((516, 336), (552, 318), (588, 336), 9, GOLD_LIGHT)

    # --- nose ---
    cv.ellipse(450, 505, 54, 37, NOSE)
    cv.ellipse(432, 494, 15, 9, WHITE, 0.85)
    # --- smile: a little "w" curving down from the nose ---
    cv.bezier((450, 542), (450, 570), (424, 588), 8, MOUTH)
    cv.bezier((424, 588), (404, 602), (382, 596), 8, MOUTH)
    cv.bezier((450, 542), (450, 570), (476, 588), 8, MOUTH)
    cv.bezier((476, 588), (496, 602), (518, 596), 8, MOUTH)

    # --- tongue lolling out, with a centre line ---
    cv.ellipse(450, 632, 47, 58, TONGUE)
    cv.thick_line(450, 606, 450, 668, 6, TONGUE_DARK)

    # --- tiny freckles on the muzzle ---
    for (fx, fy) in ((368, 528), (392, 548), (532, 528), (508, 548)):
        cv.circle(fx, fy, 4, MOUTH, 0.55)

    # --- red bandana with white polka dots under the chin ---
    cv.polygon([(296, 690), (604, 690), (450, 838)], BANDANA)
    cv.polygon([(296, 690), (604, 690), (450, 838)], BANDANA_DARK, 0.18)
    cv.circle(450, 692, 24, BANDANA_DARK)
    cv.circle(450, 692, 18, BANDANA)
    for (dx, dy) in ((-110, 42), (110, 42), (0, 62), (-58, 92), (58, 92),
                     (0, 118)):
        cv.circle(450 + dx, 700 + dy, 10, WHITE)

    # --- a little ball to play with, bottom right ---
    cv.circle(772, 798, 56, BALL)
    cv.bezier((724, 760), (772, 800), (724, 838), 12, BALL_STRIPE)
    cv.bezier((820, 760), (772, 800), (820, 838), 12, BALL_STRIPE)
    cv.circle(752, 776, 12, WHITE, 0.8)


def write_png(path, cv):
    """Encode the canvas as a 900x900 RGB PNG (filter 0 rows)."""
    def chunk(tag, data):
        out = struct.pack(">I", len(data)) + tag + data
        out += struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        return out

    ihdr = struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)
    raw = bytearray()
    for y in range(H):
        raw.append(0)  # no filter
        raw += cv.px[y * W * 3:(y + 1) * W * 3]
    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", ihdr)
    png += chunk(b"IDAT", zlib.compress(bytes(raw), 9))
    png += chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR")
    if not out_dir:
        out_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                               "output")
    os.makedirs(out_dir, exist_ok=True)
    cv = Canvas(W, H)
    gradient_background(cv)
    draw_puppy(cv)
    path = os.path.join(out_dir, "entry.png")
    size = write_png(path, cv)
    print("cutest dog picture: 900x900 PNG, %d bytes -> %s" % (size, path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
