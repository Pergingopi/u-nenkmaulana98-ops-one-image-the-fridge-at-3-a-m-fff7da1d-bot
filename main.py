#!/usr/bin/env python3
"""One Image: The Fridge at 3 A.M. -- a program that paints one PNG.

The scene: the inside of a fridge at 3 a.m., its food awake and busy.
Up top the milk carton stands guard with a torch while the cake, one
bite already missing, does its best innocent face. Mid-shelf the
leftovers hold a meeting round a bottle-cap table, one tub chairing
from a matchbox podium with a spoon for a gavel. Down below the
pickles play poker, chips on the table, one of them in a tiny hat.

No words anywhere: the food tells the joke, and the big shapes read
at thumbnail size. Writes exactly one file, ``/output/entry.png``
(or ``$OUTPUT_PATH``), mode 0644.

Standard library only, on purpose: the grader runs the entry in a
stock ``python:3.13-slim`` container, which ships no Pillow (and no
network to install it), so ``from PIL import Image`` fails there
with ``ModuleNotFoundError`` and the run exits 1. This program
therefore draws with a small pure-Python rasterizer below and writes
its PNG with ``zlib`` (both stdlib), producing the same picture.
"""

import math
import os
import random
import struct
import zlib

SIZE = 1024
OUTPUT = os.environ.get("OUTPUT_PATH", "/output/entry.png")

random.seed(300)  # fixed jitter so every run paints the same frame

# ---------------------------------------------------------------- palette
NIGHT = (7, 11, 22)
FRAME = (28, 36, 56)
FRAME_EDGE = (52, 64, 92)
GLOW_TOP = (255, 233, 176)
GLOW_BOT = (122, 158, 186)
SHELF = (226, 238, 244)
BULB = (255, 246, 214)
CAKE_SP = (255, 225, 168)
CAKE_FR = (255, 158, 203)
MILK = (245, 247, 250)
MILK_CAP = (58, 110, 190)
PICKLE = (127, 174, 63)
PICKLE_DK = (94, 138, 44)
TABLE = (192, 198, 205)


def blend(a, b, t):
    """Mix two RGB colours; t=0 gives a, t=1 gives b."""
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def _split(color):
    """A 3-tuple is opaque; a 4-tuple carries its alpha as the last item."""
    if len(color) == 4:
        return color[0], color[1], color[2], color[3]
    return color[0], color[1], color[2], 255


class Canvas:
    """An RGB canvas (one flat bytearray) with Pillow-like drawing calls.

    Boxes are inclusive, like Pillow's: ``[x0, y0, x1, y1]`` paints
    pixels x0..x1 and y0..y1. Angles are degrees, 0 at 3 o'clock,
    increasing clockwise, like Pillow's arc/pieslice.
    """

    def __init__(self, size, color=(0, 0, 0)):
        self.size = size
        self.px = bytearray(bytes(color) * (size * size))

    # ------------------------------------------------------------ spans
    def fill_span(self, x0, x1, y, r, g, b):
        """Paint one solid horizontal run of pixels."""
        size = self.size
        if y < 0 or y >= size:
            return
        if x0 < 0:
            x0 = 0
        if x1 >= size:
            x1 = size - 1
        if x1 < x0:
            return
        n = x1 - x0 + 1
        o = (y * size + x0) * 3
        self.px[o:o + n * 3] = bytes((r, g, b)) * n

    def blend_span(self, x0, x1, y, r, g, b, a):
        """Paint one horizontal run, source-over blended at alpha a."""
        if a <= 0:
            return
        if a >= 255:
            self.fill_span(x0, x1, y, r, g, b)
            return
        size = self.size
        if y < 0 or y >= size:
            return
        if x0 < 0:
            x0 = 0
        if x1 >= size:
            x1 = size - 1
        if x1 < x0:
            return
        px = self.px
        inv = 255 - a
        o = (y * size + x0) * 3
        for _ in range(x1 - x0 + 1):
            px[o] = (r * a + px[o] * inv) // 255
            px[o + 1] = (g * a + px[o + 1] * inv) // 255
            px[o + 2] = (b * a + px[o + 2] * inv) // 255
            o += 3

    def span(self, x0, x1, y, color):
        """Paint one horizontal run.

        A colour's alpha is dropped here, on purpose: Pillow draws
        onto an RGBA image by *replacing* pixels, and this program's
        canvas is converted to RGB at the end, so a translucent
        colour painted straight onto the main image ends up opaque
        in its RGB channels (the old Pillow render's bright white
        droplets and solid pickle jar are exactly that). Real
        blending happens only when a Layer is composited (below).
        """
        r, g, b, _a = _split(color)
        self.fill_span(x0, x1, y, r, g, b)

    # ------------------------------------------------------------ shapes
    def rectangle(self, box, fill=None, outline=None, width=1):
        """Fill and/or outline a box (inclusive coordinates)."""
        x0, y0, x1, y1 = (int(round(v)) for v in box)
        if fill is not None:
            r, g, b, a = _split(fill)
            for y in range(max(0, y0), min(self.size, y1 + 1)):
                if a >= 255:
                    self.fill_span(x0, x1, y, r, g, b)
                else:
                    self.blend_span(x0, x1, y, r, g, b, a)
        if outline is not None:
            # top / bottom / left / right bands, solid or blended
            for y in range(y0, y0 + width):
                self.span(x0, x1, y, outline)
            for y in range(y1 - width + 1, y1 + 1):
                self.span(x0, x1, y, outline)
            for y in range(y0 + width, y1 - width + 1):
                self.span(x0, x0 + width - 1, y, outline)
                self.span(x1 - width + 1, x1, y, outline)

    def ellipse(self, box, fill=None, outline=None, width=1):
        """Fill and/or outline an ellipse inscribed in a box."""
        x0, y0, x1, y1 = (float(v) for v in box)
        cx = (x0 + x1) / 2.0
        cy = (y0 + y1) / 2.0
        rx = (x1 - x0) / 2.0
        ry = (y1 - y0) / 2.0
        if rx <= 0 or ry <= 0:
            return
        size = self.size
        ya = max(0, int(math.ceil(cy - ry)))
        yb = min(size - 1, int(math.floor(cy + ry)))
        irx = rx - width
        iry = ry - width
        for y in range(ya, yb + 1):
            t = 1.0 - ((y - cy) / ry) ** 2
            if t < 0:
                continue
            dx = rx * math.sqrt(t)
            ex0 = int(math.ceil(cx - dx))
            ex1 = int(math.floor(cx + dx))
            if fill is not None:
                self.span(ex0, ex1, y, fill)
            elif outline is not None:
                if irx <= 0 or iry <= 0:
                    self.span(ex0, ex1, y, outline)
                else:
                    ti = 1.0 - ((y - cy) / iry) ** 2
                    if ti < 0:
                        self.span(ex0, ex1, y, outline)
                    else:
                        dix = irx * math.sqrt(ti)
                        ix0 = int(math.ceil(cx - dix))
                        ix1 = int(math.floor(cx + dix))
                        self.span(ex0, ix0 - 1, y, outline)
                        self.span(ix1 + 1, ex1, y, outline)
        if fill is not None and outline is not None:
            # outline ring over the filled ellipse
            for y in range(ya, yb + 1):
                t = 1.0 - ((y - cy) / ry) ** 2
                if t < 0:
                    continue
                dx = rx * math.sqrt(t)
                ex0 = int(math.ceil(cx - dx))
                ex1 = int(math.floor(cx + dx))
                if irx <= 0 or iry <= 0:
                    continue
                ti = 1.0 - ((y - cy) / iry) ** 2
                if ti < 0:
                    self.span(ex0, ex1, y, outline)
                else:
                    dix = irx * math.sqrt(ti)
                    ix0 = int(math.ceil(cx - dix))
                    ix1 = int(math.floor(cx + dix))
                    self.span(ex0, ix0 - 1, y, outline)
                    self.span(ix1 + 1, ex1, y, outline)

    def polygon(self, points, fill=None, outline=None):
        """Fill a polygon (scanline fill); points are (x, y) pairs."""
        pts = [(int(round(x)), int(round(y))) for x, y in points]
        if len(pts) < 3:
            return
        size = self.size
        ys = [p[1] for p in pts]
        ya = max(0, min(ys))
        yb = min(size - 1, max(ys))
        n = len(pts)
        for y in range(ya, yb + 1):
            xs = []
            for i in range(n):
                x0, y0 = pts[i]
                x1, y1 = pts[(i + 1) % n]
                if (y0 <= y < y1) or (y1 <= y < y0):
                    t = (y - y0) / (y1 - y0)
                    xs.append(x0 + t * (x1 - x0))
            xs.sort()
            for k in range(0, len(xs) - 1, 2):
                if fill is not None:
                    self.span(int(math.ceil(xs[k])), int(math.floor(xs[k + 1])), y, fill)
        if outline is not None:
            self.line(pts + [pts[0]], fill=outline, width=1)

    def line(self, points, fill=None, width=1):
        """Draw a polyline; thick segments are quads with round ends."""
        pts = [(float(x), float(y)) for x, y in points]
        if fill is None:
            return
        if width <= 1:
            for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
                self._thin_line(int(round(x0)), int(round(y0)),
                                int(round(x1)), int(round(y1)), fill)
            return
        r = width / 2.0
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            dx, dy = x1 - x0, y1 - y0
            leng = math.hypot(dx, dy)
            if leng == 0:
                self.ellipse([x0 - r, y0 - r, x0 + r, y0 + r], fill=fill)
                continue
            nx, ny = -dy / leng * r, dx / leng * r
            self.polygon([(x0 + nx, y0 + ny), (x1 + nx, y1 + ny),
                          (x1 - nx, y1 - ny), (x0 - nx, y0 - ny)], fill=fill)
            self.ellipse([x0 - r, y0 - r, x0 + r, y0 + r], fill=fill)
            self.ellipse([x1 - r, y1 - r, x1 + r, y1 + r], fill=fill)

    def _thin_line(self, x0, y0, x1, y1, color):
        """One-pixel Bresenham line."""
        dx = abs(x1 - x0)
        dy = -abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx + dy
        while True:
            self.span(x0, x0, y0, color)
            if x0 == x1 and y0 == y1:
                break
            e2 = 2 * err
            if e2 >= dy:
                err += dy
                x0 += sx
            if e2 <= dx:
                err += dx
                y0 += sy

    def arc(self, box, start, end, fill=None, width=1):
        """Draw an arc; angles in degrees, 0 at 3 o'clock, clockwise."""
        if fill is None:
            return
        x0, y0, x1, y1 = (float(v) for v in box)
        cx = (x0 + x1) / 2.0
        cy = (y0 + y1) / 2.0
        rx = (x1 - x0) / 2.0
        ry = (y1 - y0) / 2.0
        if end < start:
            end += 360
        span = end - start
        steps = max(8, int(span / 3) + 1)
        r = max(1.0, width / 2.0)
        for i in range(steps + 1):
            a = math.radians(start + span * i / steps)
            px = cx + rx * math.cos(a)
            py = cy + ry * math.sin(a)
            self.ellipse([px - r, py - r, px + r, py + r], fill=fill)

    def pieslice(self, box, start, end, fill=None):
        """Fill a pie slice; same angle convention as arc()."""
        if fill is None:
            return
        x0, y0, x1, y1 = (float(v) for v in box)
        cx = (x0 + x1) / 2.0
        cy = (y0 + y1) / 2.0
        rx = (x1 - x0) / 2.0
        ry = (y1 - y0) / 2.0
        if end < start:
            end += 360
        span = end - start
        steps = max(8, int(span / 3) + 1)
        pts = [(cx, cy)]
        for i in range(steps + 1):
            a = math.radians(start + span * i / steps)
            pts.append((cx + rx * math.cos(a), cy + ry * math.sin(a)))
        self.polygon(pts, fill=fill)

    def _rr_span(self, x0, y0, x1, y1, radius, y):
        """Inclusive x-span of a rounded rectangle's row y, or None."""
        cx0 = x0 + radius
        cx1 = x1 - radius
        cy0 = y0 + radius
        cy1 = y1 - radius
        if y < cy0:
            dy = cy0 - y
            if dy > radius:
                return None
            dx = math.sqrt(radius * radius - dy * dy)
            return (int(math.ceil(cx0 - dx)), int(math.floor(cx1 + dx)))
        if y > cy1:
            dy = y - cy1
            if dy > radius:
                return None
            dx = math.sqrt(radius * radius - dy * dy)
            return (int(math.ceil(cx0 - dx)), int(math.floor(cx1 + dx)))
        return (x0, x1)

    def rounded_rectangle(self, box, radius=0, fill=None, outline=None, width=1):
        """Fill and/or outline a rounded rectangle."""
        x0, y0, x1, y1 = (int(round(v)) for v in box)
        radius = max(0, min(radius, (x1 - x0) // 2, (y1 - y0) // 2))
        size = self.size
        ya = max(0, y0)
        yb = min(size - 1, y1)
        for y in range(ya, yb + 1):
            sp = self._rr_span(x0, y0, x1, y1, radius, y)
            if sp is None:
                continue
            if fill is not None:
                self.span(sp[0], sp[1], y, fill)
            if outline is not None:
                ir = max(0, radius - width)
                isp = self._rr_span(x0 + width, y0 + width, x1 - width,
                                    y1 - width, ir, y)
                if isp is None:
                    self.span(sp[0], sp[1], y, outline)
                else:
                    self.span(sp[0], isp[0] - 1, y, outline)
                    self.span(isp[1] + 1, sp[1], y, outline)


class Layer(Canvas):
    """A transparent RGBA layer, like Pillow's RGBA scratch images.

    Drawing on it *replaces* pixels (Pillow's ImageDraw behaviour on
    an RGBA image), and ``composite_onto`` blends the whole layer over
    an RGB canvas in one source-over pass -- the same two steps the
    old Pillow code did with a scratch image + ``alpha_composite``.
    """

    def __init__(self, size):
        self.size = size
        self.px = bytearray(size * size * 4)

    def fill_span(self, x0, x1, y, r, g, b, a=255):
        """Paint one solid RGBA run of pixels, replacing what was there."""
        size = self.size
        if y < 0 or y >= size:
            return
        if x0 < 0:
            x0 = 0
        if x1 >= size:
            x1 = size - 1
        if x1 < x0:
            return
        n = x1 - x0 + 1
        o = (y * size + x0) * 4
        self.px[o:o + n * 4] = bytes((r, g, b, a)) * n

    def span(self, x0, x1, y, color):
        """Paint one horizontal run, replacing pixels with the RGBA colour."""
        r, g, b, a = _split(color)
        self.fill_span(x0, x1, y, r, g, b, a)

    def composite_onto(self, canvas):
        """Source-over blend this layer onto an RGB canvas."""
        spx = self.px
        dpx = canvas.px
        for i in range(self.size * self.size):
            a = spx[i * 4 + 3]
            if a == 0:
                continue
            o = i * 3
            q = i * 4
            if a == 255:
                dpx[o] = spx[q]
                dpx[o + 1] = spx[q + 1]
                dpx[o + 2] = spx[q + 2]
            else:
                inv = 255 - a
                dpx[o] = (spx[q] * a + dpx[o] * inv) // 255
                dpx[o + 1] = (spx[q + 1] * a + dpx[o + 1] * inv) // 255
                dpx[o + 2] = (spx[q + 2] * a + dpx[o + 2] * inv) // 255


def radial_glow(canvas, centre, radius, colour, alpha):
    """Lay a soft round glow onto a layer, brightest at centre."""
    cx, cy = centre
    steps = 24
    for i in range(steps, 0, -1):
        r = radius * i / steps
        a = int(alpha * (1 - i / steps) ** 2)
        canvas.ellipse(
            [cx - r, cy - r, cx + r, cy + r],
            fill=colour + (a,),
        )


def paint_wall(d, box):
    """Fill the fridge interior with a warm-to-cool vertical gradient."""
    x0, y0, x1, y1 = box
    for y in range(y0, y1):
        t = (y - y0) / (y1 - y0)
        d.line([(x0, y), (x1, y)], fill=blend(GLOW_TOP, GLOW_BOT, t))


def paint_backdrop(base):
    """Paint the night kitchen behind the fridge, then its lit interior."""
    d = base
    d.rectangle([0, 0, SIZE, SIZE], fill=NIGHT)
    # faint moonlit tiles behind the fridge
    for y in range(0, SIZE, 128):
        d.line([(0, y), (SIZE, y)], fill=(13, 19, 34), width=3)
    for x in range(0, SIZE, 128):
        d.line([(x, 0), (x, SIZE)], fill=(13, 19, 34), width=3)
    box = (118, 86, 906, 946)
    paint_wall(d, box)
    # warm halo from the bulb, on its own layer like the old code
    halo = Layer(SIZE)
    radial_glow(halo, (512, 128), 330, (255, 214, 130), 110)
    halo.composite_onto(base)
    return box


def paint_frame(d, box):
    """Thick dark frame of the open fridge around the interior."""
    x0, y0, x1, y1 = box
    d.rounded_rectangle(
        [x0 - 26, y0 - 26, x1 + 26, y1 + 26],
        radius=34, outline=FRAME_EDGE, width=10,
    )
    d.rounded_rectangle(
        [x0 - 26, y0 - 26, x1 + 26, y1 + 26],
        radius=34, outline=FRAME, width=26,
    )
    d.rounded_rectangle([x0, y0, x1, y1], radius=18, outline=(70, 84, 116), width=4)
    # door handle stub on the right edge
    d.rounded_rectangle([x1 + 26, 300, x1 + 52, 700], radius=12, fill=FRAME_EDGE)


def paint_shelf(d, y, box):
    """One glass shelf across the interior: thin pale band, dark edge."""
    x0, _, x1, _ = box
    d.rectangle([x0 + 8, y, x1 - 8, y + 6], fill=(238, 244, 248))
    d.line([(x0 + 8, y + 6), (x1 - 8, y + 6)], fill=(110, 128, 146), width=2)


def draw_face(d, cx, cy, r, look="worried", ink=(30, 32, 40)):
    """Two dot eyes plus a mouth; the joke lives in these faces."""
    ex = r * 0.45
    ey = r * 0.55
    d.ellipse([cx - ex - 4, cy - ey - 4, cx - ex + 4, cy - ey + 4], fill=ink)
    d.ellipse([cx + ex - 4, cy - ey - 4, cx + ex + 4, cy - ey + 4], fill=ink)
    if look == "worried":
        d.arc([cx - 9, cy + 2, cx + 9, cy + 16], 200, 340, fill=ink, width=3)
    elif look == "happy":
        d.arc([cx - 9, cy - 2, cx + 9, cy + 14], 0, 180, fill=ink, width=3)
    elif look == "sleepy":
        d.line([(cx - ex - 5, cy - ey), (cx - ex + 5, cy - ey)], fill=ink, width=3)
        d.line([(cx + ex - 5, cy - ey), (cx + ex + 5, cy - ey)], fill=ink, width=3)
        d.ellipse([cx - 4, cy + 6, cx + 4, cy + 10], fill=ink)
    elif look == "stern":
        d.line([(cx - ex - 5, cy - ey - 4), (cx - ex + 5, cy - ey)], fill=ink, width=3)
        d.line([(cx + ex - 5, cy - ey), (cx + ex + 5, cy - ey - 4)], fill=ink, width=3)
        d.line([(cx - 8, cy + 8), (cx + 8, cy + 8)], fill=ink, width=3)


def paint_bulb_clock(d):
    """Fridge bulb glowing at top, wall clock reading three o'clock."""
    # bulb socket + bulb
    d.rectangle([492, 96, 532, 112], fill=(60, 66, 80))
    d.ellipse([486, 108, 538, 156], fill=BULB, outline=(255, 220, 140), width=3)
    d.ellipse([500, 120, 524, 144], fill=(255, 255, 240))
    # little round clock, hands at 3:00, no numbers
    cx, cy, r = 205, 150, 42
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(250, 250, 244),
              outline=(50, 56, 70), width=4)
    for ang in range(0, 360, 30):
        a = math.radians(ang)
        d.line([(cx + 34 * math.sin(a), cy - 34 * math.cos(a)),
                (cx + 38 * math.sin(a), cy - 38 * math.cos(a))],
               fill=(50, 56, 70), width=3)
    d.line([(cx, cy), (cx + 20, cy)], fill=(30, 32, 40), width=5)   # to 3
    d.line([(cx, cy), (cx, cy - 28)], fill=(30, 32, 40), width=4)   # to 12
    d.ellipse([cx - 4, cy - 4, cx + 4, cy + 4], fill=(30, 32, 40))


def paint_milk_guard(d):
    """Top shelf, right: the milk carton on guard duty.

    Returns the flashlight beam polygon; the caller paints it after
    the carton so the beam lies over the shelf, as before.
    """
    x0, y0 = 640, 176
    # body
    d.polygon([(x0, y0 + 140), (x0 + 96, y0 + 140), (x0 + 96, y0 + 34),
               (x0 + 78, y0), (x0 + 18, y0), (x0, y0 + 34)], fill=MILK,
              outline=(120, 130, 145))
    d.rectangle([x0 + 18, y0, x0 + 78, y0 + 12], fill=MILK_CAP)
    d.rectangle([x0, y0 + 92, x0 + 96, y0 + 112], fill=(214, 60, 70))
    draw_face(d, x0 + 48, y0 + 66, 26, look="stern")
    # tiny helmet (a bottle cap)
    d.pieslice([x0 + 18, y0 - 16, x0 + 78, y0 + 14], 180, 360, fill=(150, 160, 175))
    d.line([(x0 + 18, y0 - 1), (x0 + 78, y0 - 1)], fill=(110, 120, 135), width=3)
    # arm + torch
    d.line([(x0 + 4, y0 + 96), (x0 - 22, y0 + 112)], fill=(30, 32, 40), width=7)
    d.rounded_rectangle([x0 - 40, y0 + 104, x0 - 14, y0 + 124], radius=6,
                        fill=(70, 74, 88))
    d.ellipse([x0 - 44, y0 + 108, x0 - 34, y0 + 120], fill=(255, 250, 200))
    # flashlight beam sweeping left across the shelf
    return [(x0 - 6, y0 + 118), (x0 - 6, y0 + 132),
            (430, y0 + 168), (430, y0 + 84)]


def paint_cake(d):
    """Top shelf, left: the cake, one bite gone, acting innocent."""
    x0, y0 = 168, 214
    # plate
    d.ellipse([x0 - 18, y0 + 104, x0 + 168, y0 + 128], fill=(235, 238, 242),
              outline=(150, 160, 175))
    # slice: sponge triangle, pink frosting, cherry
    d.polygon([(x0, y0 + 100), (x0 + 150, y0 + 100), (x0 + 150, y0 + 26),
               (x0, y0 + 26)], fill=CAKE_SP, outline=(190, 150, 90))
    d.polygon([(x0, y0 + 26), (x0 + 150, y0 + 26), (x0 + 150, y0 + 48),
               (x0, y0 + 48)], fill=CAKE_FR)
    d.polygon([(x0, y0 + 48), (x0 + 26, y0 + 48), (x0 + 26, y0 + 100)],
              fill=(255, 190, 220))
    d.ellipse([x0 + 118, y0 + 2, x0 + 140, y0 + 24], fill=(214, 40, 60))
    # the missing bite, top-right corner
    d.pieslice([x0 + 118, y0 + 26, x0 + 158, y0 + 66], 270, 90,
               fill=GLOW_TOP)
    # crumbs leading away, the evidence
    for cx, cy, r in [(330, 306, 5), (352, 312, 4), (372, 302, 5), (392, 312, 3)]:
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(150, 110, 60))
    # wide innocent eyes
    draw_face(d, x0 + 62, y0 + 70, 26, look="worried")
    # tiny arms held up: "wasn't me"
    d.line([(x0 + 8, y0 + 84), (x0 - 14, y0 + 58)], fill=(30, 32, 40), width=6)
    d.line([(x0 + 142, y0 + 84), (x0 + 164, y0 + 58)], fill=(30, 32, 40), width=6)


def draw_tub(d, cx, base_y, w, h, body, lid, look):
    """One leftover tub with a lid and a face, sitting on a shelf."""
    x0 = cx - w // 2
    d.rounded_rectangle([x0, base_y - h, x0 + w, base_y], radius=14,
                        fill=body, outline=(40, 44, 58), width=3)
    d.rounded_rectangle([x0 - 6, base_y - h - 12, x0 + w + 6, base_y - h + 8],
                        radius=8, fill=lid, outline=(40, 44, 58), width=3)
    draw_face(d, cx, base_y - h + 34, 24, look=look)


def paint_meeting(d):
    """Middle shelf: the leftovers' meeting around a bottle-cap table."""
    # matchbox podium for the chair-tub
    d.rectangle([236, 560, 316, 612], fill=(214, 150, 60), outline=(120, 80, 30))
    d.rectangle([236, 560, 316, 578], fill=(180, 60, 50))
    # chair-tub on the podium, waving a spoon
    draw_tub(d, 276, 560, 84, 66, (255, 176, 92), (214, 120, 60), "happy")
    d.line([(318, 512), (348, 484)], fill=(30, 32, 40), width=6)
    d.ellipse([344, 470, 366, 492], fill=(200, 206, 214), outline=(120, 128, 140))
    # three tubs listening around the table
    draw_tub(d, 400, 624, 88, 70, (146, 200, 110), (90, 150, 70), "worried")
    draw_tub(d, 512, 624, 88, 70, (178, 140, 220), (130, 90, 180), "happy")
    draw_tub(d, 636, 624, 88, 70, (120, 180, 220), (70, 130, 190), "worried")
    # bottle-cap table in front of them, so the circle reads as a meeting
    d.rectangle([506, 618, 518, 640], fill=(140, 148, 160))
    d.ellipse([452, 592, 572, 622], fill=TABLE, outline=(120, 128, 140), width=3)
    d.ellipse([468, 598, 556, 616], fill=(214, 220, 228))
    # one sleepy egg carton nodding off at the edge
    d.rounded_rectangle([700, 586, 812, 624], radius=12, fill=(240, 232, 210),
                        outline=(150, 140, 110), width=3)
    for ex in (722, 752, 782):
        d.ellipse([ex, 592, ex + 18, 610], fill=(250, 246, 232),
                  outline=(180, 170, 140))
    draw_face(d, 756, 600, 12, look="sleepy")


def paint_poker(d):
    """Bottom shelf: the pickles' poker game, chips on the table."""
    # the jar they climbed out of, tipped on its side
    d.rounded_rectangle([150, 700, 330, 800], radius=26,
                        fill=(200, 220, 190, 90), outline=(120, 140, 110), width=4)
    for i in range(3):
        px = 176 + i * 46
        d.ellipse([px, 716, px + 40, 788], fill=PICKLE, outline=PICKLE_DK, width=3)
        for bx, by in [(px + 10, 736), (px + 26, 762), (px + 14, 776)]:
            d.ellipse([bx - 3, by - 3, bx + 3, by + 3], fill=PICKLE_DK)
    # bottle-cap poker table
    d.ellipse([470, 742, 640, 786], fill=TABLE, outline=(120, 128, 140), width=3)
    d.rectangle([548, 786, 562, 812], fill=(140, 148, 160))
    # two pickle players, one in a tiny hat
    for cx, hat in [(500, False), (612, True)]:
        d.rounded_rectangle([cx - 26, 668, cx + 26, 742], radius=20,
                            fill=PICKLE, outline=PICKLE_DK, width=3)
        for bx, by in [(cx - 12, 690), (cx + 12, 712), (cx - 4, 728)]:
            d.ellipse([bx - 3, by - 3, bx + 3, by + 3], fill=PICKLE_DK)
        draw_face(d, cx, 700, 20, look="happy")
        if hat:
            d.rectangle([cx - 20, 656, cx + 20, 666], fill=(60, 60, 70))
            d.rectangle([cx - 13, 638, cx + 13, 658], fill=(60, 60, 70))
    # cards on the table + a pot of chips
    for cx, cy, rot in [(520, 756, -12), (548, 752, 0), (576, 756, 12)]:
        d.rounded_rectangle([cx - 13, cy - 18, cx + 13, cy + 18], radius=4,
                            fill=(250, 250, 244), outline=(180, 60, 60), width=2)
        d.ellipse([cx - 4, cy - 5, cx + 4, cy + 3], fill=(200, 50, 50))
    for cx, cy, col in [(600, 748, (214, 60, 70)), (600, 760, (60, 120, 200)),
                        (600, 772, (240, 200, 60))]:
        d.ellipse([cx - 11, cy - 5, cx + 11, cy + 5], fill=col,
                  outline=(40, 44, 58), width=2)
    # a tomato asleep under a lettuce blanket in the corner
    d.ellipse([726, 748, 830, 812], fill=(226, 70, 60), outline=(160, 40, 40), width=3)
    d.pieslice([726, 748, 830, 800], 180, 360, fill=(120, 190, 90))
    draw_face(d, 778, 782, 20, look="sleepy")


def paint_droplets(d, box):
    """Cold droplets on the fridge walls, for the 3 a.m. chill."""
    x0, y0, x1, y1 = box
    for _ in range(26):
        cx = random.randint(x0 + 14, x1 - 14)
        cy = random.randint(y0 + 170, y1 - 30)
        r = random.randint(2, 3)
        d.ellipse([cx - r, cy - r, cx + r, cy + r],
                  fill=(255, 255, 255, 70))


def paint_vignette(base):
    """Darken the corners so the bulb-lit middle pops at thumbnail size.

    Concentric outlines, darkest at the outer edge and fading to
    transparent toward the middle of the frame. Drawn on their own
    layer, like the old code, then composited once.
    """
    shade = Layer(SIZE)
    for i in range(60):
        a = int(150 * (1 - i / 60) ** 2)
        shade.rounded_rectangle([i * 4, i * 4, SIZE - i * 4, SIZE - i * 4],
                                radius=40, outline=(4, 6, 12, a), width=5)
    shade.composite_onto(base)


def compose():
    """Assemble the whole fridge-night frame, shelf by shelf, and return it."""
    img = Canvas(SIZE, NIGHT)
    box = paint_backdrop(img)
    paint_bulb_clock(img)
    paint_cake(img)
    beam = paint_milk_guard(img)
    beam_layer = Layer(SIZE)
    beam_layer.polygon(beam, fill=(255, 244, 190, 70))
    beam_layer.composite_onto(img)
    paint_shelf(img, 330, box)
    paint_meeting(img)
    paint_shelf(img, 640, box)
    paint_poker(img)
    paint_shelf(img, 830, box)
    # crisper drawer: dark, only a carrot nose peeking out
    img.rounded_rectangle([170, 856, 854, 930], radius=16,
                          fill=(40, 52, 72), outline=(70, 84, 116), width=3)
    img.polygon([(300, 856), (330, 856), (318, 826)], fill=(240, 130, 40))
    img.polygon([(312, 828), (318, 808), (324, 828)], fill=(90, 160, 70))
    paint_droplets(img, box)
    paint_frame(img, box)
    paint_vignette(img)
    return img


def _png_chunk(kind, data):
    """One PNG chunk: length, type, data, CRC32."""
    return (struct.pack(">I", len(data)) + kind + data +
            struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))


def write_png(canvas, path):
    """Write the canvas as a deterministic 1024x1024 RGB PNG.

    Filter 0 (None) on every scanline: the image is mostly flat
    colour and smooth gradients, so zlib still packs it far under
    the 1 MiB cap, and the bytes are identical on every run.
    """
    size = canvas.size
    px = canvas.px
    raw = bytearray()
    row_len = size * 3
    for y in range(size):
        raw.append(0)
        raw += px[y * row_len:(y + 1) * row_len]
    ihdr = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    png = (b"\x89PNG\r\n\x1a\n" + _png_chunk(b"IHDR", ihdr) +
           _png_chunk(b"IDAT", zlib.compress(bytes(raw), 6)) +
           _png_chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)


def main():
    """Write the one image; clear the folder's contents, never the folder."""
    out_dir = os.path.dirname(OUTPUT) or "."
    os.makedirs(out_dir, exist_ok=True)
    for name in os.listdir(out_dir):
        path = os.path.join(out_dir, name)
        if os.path.isfile(path):
            os.remove(path)
    img = compose()
    write_png(img, OUTPUT)
    os.chmod(OUTPUT, 0o644)
    print(f"wrote {OUTPUT} ({os.path.getsize(OUTPUT)} bytes)")


if __name__ == "__main__":
    main()
