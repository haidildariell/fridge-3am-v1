#!/usr/bin/env python3
"""One Image: The Fridge at 3 A.M. -- "The Great Egg-scape".

Pure-stdlib renderer: draws the scene on a 2048x2048 framebuffer
(2x supersampling), box-downsamples to 1024x1024 and writes a PNG
with a hand-rolled encoder (zlib + struct). No third-party modules.
Deterministic: same bytes every run.
"""

import math
import os
import struct
import zlib

SS = 2                 # supersampling factor
W = 1024               # final width
H = 1024               # final height
IW = W * SS            # internal width
IH = H * SS            # internal height

fb = bytearray(IW * IH * 3)


# ---------------------------------------------------------------- colors
def C(r, g, b):
    return (r, g, b)


# ---------------------------------------------------------------- helpers
def _blend_px(i, col, a):
    """Alpha-blend fb[i:i+3] toward col with alpha a in 0..255."""
    ia = 255 - a
    fb[i] = (col[0] * a + fb[i] * ia) // 255
    fb[i + 1] = (col[1] * a + fb[i + 1] * ia) // 255
    fb[i + 2] = (col[2] * a + fb[i + 2] * ia) // 255


def _span(y, x0, x1, col, a=255):
    """Fill horizontal span on internal row y from x0..x1 inclusive."""
    if y < 0 or y >= IH:
        return
    if x0 < 0:
        x0 = 0
    if x1 >= IW:
        x1 = IW - 1
    if x1 < x0:
        return
    base = (y * IW + x0) * 3
    n = x1 - x0 + 1
    if a >= 255:
        fb[base:base + n * 3] = bytes(col) * n
    else:
        i = base
        for _ in range(n):
            _blend_px(i, col, a)
            i += 3


def rect(x, y, w, h, col, a=255):
    x0, y0 = int(x * SS), int(y * SS)
    x1, y1 = int((x + w) * SS) - 1, int((y + h) * SS) - 1
    for yy in range(y0, y1 + 1):
        _span(yy, x0, x1, col, a)


def vgrad(x, y, w, h, top, bot):
    """Vertical gradient rectangle."""
    y0, y1 = int(y * SS), int((y + h) * SS) - 1
    x0, x1 = int(x * SS), int((x + w) * SS) - 1
    span = max(1, y1 - y0)
    for yy in range(y0, y1 + 1):
        t = (yy - y0) / span
        col = (int(top[0] + (bot[0] - top[0]) * t),
               int(top[1] + (bot[1] - top[1]) * t),
               int(top[2] + (bot[2] - top[2]) * t))
        _span(yy, x0, x1, col)


def ellipse(cx, cy, rx, ry, col, a=255):
    cx, cy, rx, ry = cx * SS, cy * SS, rx * SS, ry * SS
    y0, y1 = int(cy - ry), int(cy + ry)
    for yy in range(y0, y1 + 1):
        t = (yy - cy) / ry
        if t < -1.0 or t > 1.0:
            continue
        dx = rx * math.sqrt(1.0 - t * t)
        _span(yy, int(cx - dx), int(cx + dx), col, a)


def circle(cx, cy, r, col, a=255):
    ellipse(cx, cy, r, r, col, a)


def rrect(x, y, w, h, r, col, a=255):
    """Rounded rectangle."""
    rect(x + r, y, w - 2 * r, h, col, a)
    rect(x, y + r, w, h - 2 * r, col, a)
    circle(x + r, y + r, r, col, a)
    circle(x + w - r, y + r, r, col, a)
    circle(x + r, y + h - r, r, col, a)
    circle(x + w - r, y + h - r, r, col, a)


def polygon(pts, col, a=255):
    """Filled polygon via scanline even-odd rule. pts in final coords."""
    p = [(x * SS, y * SS) for x, y in pts]
    ys = [q[1] for q in p]
    y0, y1 = int(min(ys)), int(max(ys))
    n = len(p)
    for yy in range(y0, y1 + 1):
        yc = yy + 0.5
        nodes = []
        for i in range(n):
            x1, y1e = p[i]
            x2, y2e = p[(i + 1) % n]
            if (y1e <= yc < y2e) or (y2e <= yc < y1e):
                nodes.append(x1 + (yc - y1e) / (y2e - y1e) * (x2 - x1))
        nodes.sort()
        for i in range(0, len(nodes) - 1, 2):
            _span(yy, int(nodes[i]), int(nodes[i + 1]), col, a)


def line(x1, y1, x2, y2, w, col, a=255):
    """Thick line with round caps."""
    dist = math.hypot(x2 - x1, y2 - y1)
    steps = max(2, int(dist * SS / max(1.0, w * SS * 0.35)))
    for i in range(steps + 1):
        t = i / steps
        circle(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, w / 2.0, col, a)


def arc(cx, cy, rx, ry, a0, a1, w, col, a=255):
    """Elliptical arc stroke, angles in degrees (0 = right, CCW positive
    in math coords; screen y grows downward so we flip the sine)."""
    steps = max(8, int(abs(a1 - a0) / 4))
    prev = None
    for i in range(steps + 1):
        t = math.radians(a0 + (a1 - a0) * i / steps)
        px = cx + rx * math.cos(t)
        py = cy - ry * math.sin(t)
        if prev is not None:
            line(prev[0], prev[1], px, py, w, col, a)
        prev = (px, py)


def glow(cx, cy, r, col, peak):
    """Radial glow disc with quadratic falloff."""
    cx, cy, r = cx * SS, cy * SS, r * SS
    y0, y1 = max(0, int(cy - r)), min(IH - 1, int(cy + r))
    for yy in range(y0, y1 + 1):
        dy = yy - cy
        if abs(dy) > r:
            continue
        dx = math.sqrt(r * r - dy * dy)
        x0, x1 = max(0, int(cx - dx)), min(IW - 1, int(cx + dx))
        base = (yy * IW + x0) * 3
        i = base
        for xx in range(x0, x1 + 1):
            d = math.hypot(xx - cx, dy) / r
            a = int(peak * (1.0 - d) * (1.0 - d))
            if a > 0:
                _blend_px(i, col, a)
            i += 3


# ---------------------------------------------------------------- palette
NAVY_TOP = C(10, 26, 44)
NAVY_BOT = C(6, 16, 30)
WALL_TOP = C(18, 58, 74)
WALL_BOT = C(10, 38, 54)
WALL_SIDE = C(8, 30, 44)
FRAME = C(24, 84, 96)
FRAME_HI = C(46, 128, 140)
SHELF = C(16, 66, 82)
SHELF_HI = C(64, 150, 160)
SHELF_EDGE = C(120, 200, 205)
BULB = C(255, 214, 110)
BULB_CORE = C(255, 244, 200)
WARM = C(255, 190, 90)
DOOR_LIGHT = C(255, 236, 180)
EGG = C(250, 246, 236)
EGG_SHADE = C(222, 214, 196)
INK = C(24, 28, 40)
RED = C(214, 48, 49)
RED_DK = C(160, 32, 36)
CARTON = C(196, 150, 104)
CARTON_DK = C(158, 116, 76)
CARTON_LT = C(222, 182, 132)
MILK = C(240, 244, 248)
MILK_BLUE = C(70, 130, 200)
MILK_DK = C(48, 96, 160)
PICKLE = C(96, 160, 70)
PICKLE_DK = C(64, 118, 46)
GLASS = C(150, 200, 205)
CAKE = C(246, 200, 150)
FROST = C(250, 160, 180)
CHOCO = C(110, 66, 44)
CHERRY = C(220, 40, 60)
WOOD = C(140, 96, 58)
CLOTH = C(240, 200, 90)
BLUSH = C(248, 170, 160)


# ---------------------------------------------------------------- scene
def draw_fridge():
    # outer darkness
    vgrad(0, 0, W, H, NAVY_TOP, NAVY_BOT)
    # fridge body frame
    rrect(24, 24, 976, 976, 42, FRAME)
    rrect(24, 24, 976, 976, 42, FRAME)  # solid base (keeps corners clean)
    # interior cavity
    vgrad(64, 64, 896, 896, WALL_TOP, WALL_BOT)
    # side wall shading (left darker, right catches door light later)
    rect(64, 64, 46, 896, WALL_SIDE, 140)
    # frame highlight along top + left
    rect(64, 52, 896, 8, FRAME_HI, 160)
    rect(52, 64, 8, 896, FRAME_HI, 110)
    # door seam on the right: the crack of light they are escaping toward
    glow(952, 512, 190, DOOR_LIGHT, 70)
    rect(944, 64, 10, 896, DOOR_LIGHT)
    rect(954, 64, 6, 896, C(255, 250, 225))
    # shelves: top / middle stage / bottom
    for sy in (368, 664, 928):
        rect(64, sy, 880, 16, SHELF)
        rect(64, sy, 880, 5, SHELF_HI)
        rect(64, sy + 16, 880, 10, C(6, 24, 36), 150)


def draw_bulb():
    # warm cone of light washing the middle stage (layered, soft edges)
    polygon([(432, 150), (592, 150), (940, 680), (90, 680)], WARM, 18)
    polygon([(452, 150), (572, 150), (880, 680), (150, 680)], WARM, 42)
    polygon([(472, 150), (552, 150), (790, 680), (240, 680)], WARM, 40)
    # holder + bulb
    rect(488, 64, 48, 34, C(90, 100, 110))
    rect(488, 88, 48, 8, C(60, 70, 82))
    glow(512, 150, 215, BULB, 120)
    circle(512, 150, 52, BULB)
    circle(512, 142, 34, BULB_CORE)
    # filament squiggle
    line(492, 138, 504, 158, 5, C(200, 130, 40))
    line(504, 158, 516, 138, 5, C(200, 130, 40))
    line(516, 138, 528, 158, 5, C(200, 130, 40))


def egg(cx, cy, rx, ry, look=1, mouth="o", blush=True):
    """One egg character centred at (cx, cy). look: -1 left, 1 right."""
    # soft shadow handled by caller; body with shaded right/bottom rim
    ellipse(cx, cy, rx, ry, EGG)
    ellipse(cx + rx * 0.34, cy + ry * 0.30, rx * 0.72, ry * 0.72, EGG_SHADE, 90)
    ellipse(cx - rx * 0.18, cy - ry * 0.16, rx * 0.80, ry * 0.82, EGG)
    # highlight
    ellipse(cx - rx * 0.38, cy - ry * 0.44, rx * 0.20, ry * 0.30, C(255, 255, 252), 200)
    # eyes: big ovals, pupils glancing toward escape direction
    ex = rx * 0.34
    ey = cy - ry * 0.10
    for s in (-1, 1):
        ellipse(cx + s * ex, ey, rx * 0.21, ry * 0.25, C(255, 255, 255))
        circle(cx + s * ex + look * rx * 0.09, ey + ry * 0.03, rx * 0.125, INK)
        circle(cx + s * ex + look * rx * 0.09 + 3, ey - ry * 0.05, rx * 0.035,
               C(255, 255, 255))
    # mouth
    my = cy + ry * 0.34
    if mouth == "o":
        ellipse(cx, my, rx * 0.13, ry * 0.15, INK)
        ellipse(cx, my + ry * 0.05, rx * 0.08, ry * 0.07, C(190, 90, 90))
    elif mouth == "grin":
        arc(cx, my - ry * 0.10, rx * 0.30, ry * 0.26, 205, 335, 7, INK)
    elif mouth == "flat":
        line(cx - rx * 0.20, my, cx + rx * 0.20, my, 7, INK)
    if blush:
        ellipse(cx - rx * 0.58, cy + ry * 0.22, rx * 0.20, ry * 0.11, BLUSH, 150)
        ellipse(cx + rx * 0.58, cy + ry * 0.22, rx * 0.20, ry * 0.11, BLUSH, 150)


def feet(cx, base_y, phase):
    """Little tiptoe feet under an egg; phase flips the step."""
    for s, lift in ((-1, 0 if phase else 14), (1, 14 if phase else 0)):
        ellipse(cx + s * 26, base_y - lift, 24, 11, C(240, 160, 60))


def draw_carton_and_eggs():
    shelf_y = 664
    # ---- open egg carton, left of stage
    # lid flipped open behind
    polygon([(96, 560), (150, 452), (330, 452), (352, 560)], CARTON_DK)
    polygon([(118, 548), (162, 472), (316, 472), (332, 548)], CARTON)
    for i in range(4):  # lid cups
        ellipse(180 + i * 42, 512, 17, 12, CARTON_DK, 160)
    # carton base
    polygon([(84, 560), (364, 560), (344, 664), (104, 664)], CARTON)
    polygon([(84, 560), (364, 560), (356, 600), (92, 600)], CARTON_LT)
    for i in range(5):  # front scallops
        ellipse(128 + i * 50, 636, 22, 16, CARTON_DK, 130)
    rect(84, 552, 280, 12, CARTON_LT)

    # ---- the escape line: five eggs tiptoeing right toward the door light
    # egg 5 (last, still half in the carton, face fully visible over the lip)
    ellipse(300, 664, 52, 10, C(4, 18, 28), 120)
    egg(300, 512, 54, 70, look=1, mouth="o")
    polygon([(84, 560), (364, 560), (356, 612), (92, 612)], CARTON)  # front lip over it
    rect(84, 552, 280, 12, CARTON_LT)

    # ---- leader's bindle first, so the stick sits behind his shoulder
    lx, ly = 838, shelf_y - 80 - 16
    line(lx - 30, ly + 52, lx - 98, ly - 66, 11, WOOD)
    circle(lx - 108, ly - 80, 34, CLOTH)
    circle(lx - 126, ly - 62, 23, CLOTH)
    circle(lx - 90, ly - 100, 21, C(248, 216, 120))
    polygon([(lx - 108, ly - 112), (lx - 94, ly - 136), (lx - 82, ly - 110)],
            CLOTH)
    line(lx - 84, ly - 92, lx - 98, ly - 66, 7, C(190, 140, 60))

    line_up = [
        # cx, rx, ry, mouth, phase
        (452, 56, 74, "flat", 0),
        (580, 58, 76, "o", 1),      # the shusher
        (706, 56, 74, "grin", 0),
        (838, 60, 80, "grin", 1),   # leader, closest to the light
    ]
    for cx, rx, ry, mouth, phase in line_up:
        ellipse(cx, shelf_y + 4, rx * 0.95, 12, C(4, 18, 28), 130)
        feet(cx, shelf_y + 2, phase)
        egg(cx, shelf_y - ry - 16, rx, ry, look=1, mouth=mouth)

    # ---- shusher detail: wing + hush finger pressed to its mouth,
    # shaded outline so white-on-white still reads at thumbnail size
    sx, sy = 580, shelf_y - 76 - 16
    ellipse(sx + 36, sy + 44, 27, 16, C(196, 184, 162))
    ellipse(sx + 30, sy + 38, 23, 14, EGG_SHADE)
    line(sx + 6, sy + 14, sx + 6, sy + 46, 13, C(196, 184, 162))
    line(sx + 6, sy + 14, sx + 6, sy + 46, 8, EGG)

    # ---- leader detail: red bandana with knot tails flying behind
    # (bindle already drawn behind him, above)
    polygon([(lx - 58, ly - 34), (lx - 40, ly - 78), (lx + 6, ly - 92),
             (lx + 48, ly - 72), (lx + 58, ly - 30), (lx + 30, ly - 46),
             (lx - 6, ly - 40), (lx - 38, ly - 48)], RED)
    polygon([(lx - 54, ly - 40), (lx - 104, ly - 18), (lx - 96, ly + 16),
             (lx - 58, ly - 8)], RED_DK)
    polygon([(lx - 50, ly - 22), (lx - 92, ly + 22), (lx - 66, ly + 40),
             (lx - 46, ly + 6)], RED)
    circle(lx - 52, ly - 34, 13, RED_DK)
    for dx, dy in ((-24, -66), (14, -72), (36, -52)):  # bandana dots
        circle(lx + dx, ly + dy, 5, C(255, 220, 210), 220)


def draw_milk_guard():
    """Sleeping milk carton guard, top-left shelf."""
    base = 368
    x0, x1 = 120, 308
    # body
    rrect(x0, 196, x1 - x0, base - 196, 10, MILK)
    rect(x0, 300, x1 - x0, base - 300, MILK_BLUE)
    rect(x0, 292, x1 - x0, 10, MILK_DK)
    ellipse(214, 332, 52, 24, C(240, 244, 248), 235)  # label
    ellipse(214, 332, 34, 14, C(150, 190, 230), 235)
    # gable roof
    polygon([(x0, 200), (x0 + 30, 138), (x1 - 30, 138), (x1, 200)], MILK)
    polygon([(x0 + 30, 138), (x1 - 30, 138), (x1 - 30, 158), (x0 + 30, 158)],
            C(214, 226, 238))
    rect(x0 + 30, 130, x1 - x0 - 60, 12, C(196, 210, 226))
    # tilted nightcap sliding off
    polygon([(x0 + 96, 140), (x0 + 168, 96), (x0 + 196, 128), (x0 + 150, 152)],
            C(90, 110, 190))
    circle(x0 + 196, 128, 15, C(240, 244, 248))
    line(x0 + 92, 146, x0 + 168, 122, 14, C(70, 88, 160))
    # sleeping face: closed arc eyes, tiny open mouth, blush
    arc(172, 238, 20, 14, 200, 340, 7, INK)
    arc(256, 238, 20, 14, 200, 340, 7, INK)
    ellipse(214, 272, 11, 14, INK)
    ellipse(214, 278, 7, 7, C(190, 90, 90))
    ellipse(146, 264, 17, 10, BLUSH, 150)
    ellipse(282, 264, 17, 10, BLUSH, 150)
    # drool bubble
    circle(232, 292, 8, C(190, 225, 245), 200)
    # Z z z drifting up-right (drawn as strokes, growing)
    def zed(cx, cy, s, col, w):
        line(cx - s, cy - s, cx + s, cy - s, w, col)
        line(cx + s, cy - s, cx - s, cy + s, w, col)
        line(cx - s, cy + s, cx + s, cy + s, w, col)
    zed(348, 196, 13, C(170, 215, 235), 7)
    zed(392, 152, 18, C(190, 228, 245), 8)
    zed(448, 100, 24, C(215, 240, 252), 10)


def draw_cheese():
    """Big sleepy cheese wedge on the top-right shelf, half-awake witness."""
    base = 368
    # wedge body: tall cut face on the right, sloping top to the left point
    polygon([(588, base), (916, base), (916, 168), (588, 300)], C(248, 196, 84))
    polygon([(588, 300), (916, 168), (916, 204), (588, 330)], C(252, 216, 120))
    polygon([(880, base), (916, base), (916, 168), (880, 184)], C(232, 168, 60))
    # holes
    for hx, hy, hr in ((700, 322, 20), (660, 326, 15), (742, 262, 14),
                       (884, 318, 13), (636, 316, 10)):
        circle(hx, hy, hr, C(226, 160, 54))
        circle(hx - 3, hy - 3, hr - 5, C(238, 178, 68))
    # half-mast eyelids, pupils drooping toward the eggs below-left
    for ex in (762, 836):
        ellipse(ex, 238, 17, 15, C(255, 252, 244))
        circle(ex - 5, 244, 7, INK)
        polygon([(ex - 19, 222), (ex + 19, 222), (ex + 19, 238),
                 (ex - 19, 242)], C(248, 196, 84))
        line(ex - 19, 240, ex + 19, 236, 6, C(190, 128, 44))
    arc(798, 282, 18, 12, 205, 335, 6, C(150, 96, 36))
    ellipse(716, 272, 16, 10, BLUSH, 130)
    ellipse(880, 272, 16, 10, BLUSH, 130)


def draw_bottom_shelf():
    base = 928
    # ---- pickle jar, left: pickles peeking with eyes
    jx, jy, jw, jh = 150, 716, 170, base - 716
    rrect(jx, jy, jw, jh, 18, C(120, 170, 150), 90)
    for i, px in enumerate((jx + 42, jx + 86, jx + 130)):
        ellipse(px, jy + 118, 21, 88, PICKLE if i != 1 else PICKLE_DK)
        for dy in (-52, -8, 40):
            circle(px - 6, jy + 118 + dy, 4, PICKLE_DK, 160)
    # middle pickle face pressed to the glass
    circle(jx + 74, jy + 66, 6, INK)
    circle(jx + 98, jy + 66, 6, INK)
    ellipse(jx + 86, jy + 92, 8, 10, INK)
    rrect(jx, jy, jw, jh, 18, GLASS, 46)
    rect(jx + 14, jy + 16, 16, jh - 40, C(235, 250, 252), 90)  # glass shine
    rrect(jx - 6, jy - 26, jw + 12, 30, 8, C(200, 70, 60))      # lid
    rect(jx - 6, jy - 6, jw + 12, 6, C(160, 48, 42))

    # ---- cake slice, right: big wedge, eyes peeking over the frosting
    cx0, cy0 = 452, 742   # left point of the wedge; top edge slopes up-right
    cx1 = 828             # tall cut face on the right
    polygon([(cx0, base), (cx1, base), (cx1, cy0), (cx0, cy0 + 128)], CAKE)
    # chocolate layer following the slope, kept inside the body
    polygon([(cx0, cy0 + 152), (cx1, cy0 + 26), (cx1, cy0 + 52),
             (cx0, cy0 + 178)], CHOCO)
    # frosting cap + drips
    polygon([(cx0, cy0 + 128), (cx1, cy0), (cx1, cy0 - 34),
             (cx0, cy0 + 94)], FROST)
    for i in range(6):
        dx = cx0 + 34 + i * 64
        dy = cy0 + 116 - i * 21
        ellipse(dx, dy, 16, 24 - (i % 2) * 7, FROST)
    rect(cx1 - 10, cy0 - 34, 10, base - cy0 + 34, C(238, 138, 162))  # cut edge
    # cherry on top + peeking eyes in the frosting
    line(cx0 + 292, cy0 - 30, cx0 + 312, cy0 - 66, 6, C(90, 60, 40))
    circle(cx0 + 286, cy0 - 26, 26, CHERRY)
    circle(cx0 + 277, cy0 - 35, 8, C(255, 190, 195))
    circle(cx0 + 150, cy0 + 34, 9, INK)
    circle(cx0 + 200, cy0 + 18, 9, INK)
    circle(cx0 + 153, cy0 + 31, 3, C(255, 255, 255))
    circle(cx0 + 203, cy0 + 15, 3, C(255, 255, 255))
    arc(cx0 + 175, cy0 + 48, 17, 12, 205, 335, 6, INK)

    # ---- small jam jar far right, waving lid (tiny beat, keep quiet)
    gx = 864
    rrect(gx, 812, 72, base - 812, 12, C(190, 60, 90), 235)
    rrect(gx, 812, 72, base - 812, 12, GLASS, 40)
    rrect(gx - 4, 788, 80, 26, 7, C(240, 200, 90))
    circle(gx + 26, 862, 5, INK)
    circle(gx + 48, 862, 5, INK)
    arc(gx + 37, 876, 10, 8, 205, 335, 5, INK)


def draw_vignette():
    # darken corners so the bulb + door light own the frame
    glow(64, 64, 340, C(2, 8, 16), 90)
    glow(960, 960, 320, C(2, 8, 16), 80)
    glow(64, 960, 320, C(2, 8, 16), 80)


# ---------------------------------------------------------------- output
def downsample():
    """Box-average the 2048 framebuffer down to 1024 RGB bytes."""
    out = bytearray(W * H * 3)
    row = IW * 3
    src = fb
    o = 0
    for y in range(H):
        r0 = (2 * y) * row
        r1 = r0 + row
        for x in range(W):
            i = r0 + x * 6
            j = r1 + x * 6
            out[o] = (src[i] + src[i + 3] + src[j] + src[j + 3]) >> 2
            out[o + 1] = (src[i + 1] + src[i + 4] + src[j + 1] + src[j + 4]) >> 2
            out[o + 2] = (src[i + 2] + src[i + 5] + src[j + 2] + src[j + 5]) >> 2
            o += 3
    return bytes(out)


def png_bytes(rgb):
    raw = bytearray()
    stride = W * 3
    for y in range(H):
        raw.append(0)  # filter: none
        raw += rgb[y * stride:(y + 1) * stride]

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        c += struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        return c

    ihdr = struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
            + chunk(b"IEND", b""))


def main():
    draw_fridge()
    draw_bulb()
    draw_milk_guard()
    draw_cheese()
    draw_carton_and_eggs()
    draw_bottom_shelf()
    draw_vignette()
    data = png_bytes(downsample())
    try:
        os.makedirs("/output", exist_ok=True)
        with open("/output/entry.png", "wb") as f:
            f.write(data)
    except OSError:
        with open("entry.png", "wb") as f:
            f.write(data)


if __name__ == "__main__":
    main()
