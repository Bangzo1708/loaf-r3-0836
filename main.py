#!/usr/bin/env python3
"""Loaf Achieved: a flour-dusted robot's first sourdough.

Stdlib-only raster illustration. Renders at 2x with span-fill primitives
(ellipse / polygon / rounded-rect / capsule strokes), box-downsamples to
1024x1024 for anti-aliasing, and writes a PNG via struct+zlib.

Composition (chosen variant A, "tilted trophy overhead"): a big earnest
teal robot fills the centre, both arms hoisting a wooden board that tilts
down to the right; a huge lopsided golden sourdough sags and droops over
the board's low edge, about to slide off. One eye squints with pride, the
other glows wide. Flour everywhere: dusted face and apron, handprints,
a toppled flour sack, floating motes. Warm, uncluttered kitchen behind.
"""
import math
import os
import struct
import zlib

S = 2                      # supersample factor
W = 1024 * S
H = 1024 * S
buf = bytearray(W * H * 3)


def C(hexs):
    return (int(hexs[1:3], 16), int(hexs[3:5], 16), int(hexs[5:7], 16))


def mix(a, b, t):
    return (int(a[0] + (b[0] - a[0]) * t),
            int(a[1] + (b[1] - a[1]) * t),
            int(a[2] + (b[2] - a[2]) * t))


# palette -----------------------------------------------------------------
CREAM_TOP = C("#f9e3b8")
CREAM_BOT = C("#f0b978")
WALL_GLOW = C("#fbeccb")
FLOOR = C("#c97e46")
FLOOR_DK = C("#a8642f")
WOOD = C("#a96a35")
WOOD_DK = C("#7c4a20")
WOOD_LT = C("#c98a4a")
TEAL = C("#2e8f8a")
TEAL_DK = C("#1d5f63")
TEAL_LT = C("#57b8ae")
TEAL_PALE = C("#a8ddd2")
INK = C("#26343a")
APRON = C("#fdf3dd")
APRON_SH = C("#ecd9b4")
FLOUR = C("#ffffff")
FLOUR_SH = C("#f3e7cf")
CRUST = C("#c97c2b")
CRUST_DK = C("#96531a")
CRUST_LT = C("#eda94e")
CRUMB = C("#f7dfae")
AMBER = C("#ffb340")
PINK = C("#f49a8a")
RED = C("#d95f4b")
SACK = C("#e8d3ac")
SACK_DK = C("#c9ab74")


# primitives (coordinates in 1024-space, scaled internally) ---------------
def span(y, x0, x1, col, alpha=255):
    """Fill one horizontal span on supersampled row y (already scaled)."""
    if y < 0 or y >= H:
        return
    x0 = max(0, x0)
    x1 = min(W - 1, x1)
    if x1 < x0:
        return
    i = (y * W + x0) * 3
    n = x1 - x0 + 1
    if alpha >= 255:
        buf[i:i + n * 3] = bytes(col) * n
    else:
        a = alpha / 255.0
        ia = 1.0 - a
        r, g, b = col
        for k in range(i, i + n * 3, 3):
            buf[k] = int(buf[k] * ia + r * a)
            buf[k + 1] = int(buf[k + 1] * ia + g * a)
            buf[k + 2] = int(buf[k + 2] * ia + b * a)


def rect(x, y, w, h, col, alpha=255):
    x0, x1 = int(x * S), int((x + w) * S) - 1
    for yy in range(int(y * S), int((y + h) * S)):
        span(yy, x0, x1, col, alpha)


def ellipse(cx, cy, rx, ry, col, alpha=255):
    cx, cy, rx, ry = cx * S, cy * S, rx * S, ry * S
    y0, y1 = int(cy - ry), int(cy + ry)
    for yy in range(y0, y1 + 1):
        t = (yy - cy) / ry if ry else 0.0
        if t < -1.0 or t > 1.0:
            continue
        dx = rx * math.sqrt(1.0 - t * t)
        span(yy, int(cx - dx), int(cx + dx), col, alpha)


def circle(cx, cy, r, col, alpha=255):
    ellipse(cx, cy, r, r, col, alpha)


def rrect(x, y, w, h, r, col, alpha=255):
    x, y, w, h, r = x * S, y * S, w * S, h * S, r * S
    for yy in range(int(y), int(y + h)):
        cy = min(max(yy, y + r), y + h - r)
        dy = yy - cy
        dx = r - math.sqrt(max(0.0, r * r - dy * dy)) if abs(dy) < r else 0.0
        span(yy, int(x + dx), int(x + w - dx), col, alpha)


def poly(points, col, alpha=255):
    pts = [(x * S, y * S) for x, y in points]
    ys = [p[1] for p in pts]
    n = len(pts)
    for yy in range(int(min(ys)), int(max(ys)) + 1):
        xs = []
        for i in range(n):
            x1, y1 = pts[i]
            x2, y2 = pts[(i + 1) % n]
            if (y1 <= yy < y2) or (y2 <= yy < y1):
                xs.append(x1 + (yy - y1) * (x2 - x1) / (y2 - y1))
        xs.sort()
        for i in range(0, len(xs) - 1, 2):
            span(yy, int(xs[i]), int(xs[i + 1]), col, alpha)


def line(x1, y1, x2, y2, width, col, alpha=255):
    """Capsule stroke: stamp discs along the segment."""
    dist = math.hypot(x2 - x1, y2 - y1)
    steps = max(1, int(dist / max(2.0, width * 0.32)))
    for i in range(steps + 1):
        t = i / steps
        circle(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, width / 2.0, col, alpha)


def polyline(points, width, col, alpha=255, close=False):
    pts = list(points) + ([points[0]] if close else [])
    for a, b in zip(pts, pts[1:]):
        line(a[0], a[1], b[0], b[1], width, col, alpha)


def arc(cx, cy, r, width, a0, a1, col, alpha=255):
    """Arc stroke, angles in degrees, 0 = east, growing clockwise (y down)."""
    steps = max(2, int(abs(a1 - a0) / 4))
    prev = None
    for i in range(steps + 1):
        a = math.radians(a0 + (a1 - a0) * i / steps)
        p = (cx + r * math.cos(a), cy + r * math.sin(a))
        if prev:
            line(prev[0], prev[1], p[0], p[1], width, col, alpha)
        prev = p


def blob(cx, cy, rx, ry, wobble, phase=0.0):
    """Closed organic outline points (for the loaf silhouette)."""
    pts = []
    for i in range(48):
        a = 2 * math.pi * i / 48
        w = 1.0 + wobble * math.sin(3 * a + phase) + 0.5 * wobble * math.sin(5 * a + phase * 2)
        pts.append((cx + rx * w * math.cos(a), cy + ry * w * math.sin(a)))
    return pts


def handprint(cx, cy, scale, col, alpha):
    ellipse(cx, cy + 8 * scale, 17 * scale, 20 * scale, col, alpha)
    for dx, dy, ln in ((-16, -14, 15), (-6, -20, 19), (5, -20, 18), (15, -13, 14)):
        line(cx + dx * scale, cy + dy * scale * 0.4,
             cx + dx * 1.25 * scale, cy + (dy - ln * 0.55) * scale,
             8.5 * scale, col, alpha)
    line(cx - 15 * scale, cy + 6 * scale, cx - 27 * scale, cy - 4 * scale,
         8 * scale, col, alpha)


# scene --------------------------------------------------------------------
def background():
    for yy in range(H):
        t = yy / H
        col = mix(CREAM_TOP, CREAM_BOT, min(1.0, t * 1.25))
        span(yy, 0, W - 1, col)
    # warm halo behind the hero (soft washes, drawn first)
    for r, t in ((470, 0.18), (390, 0.32), (315, 0.5)):
        ellipse(512, 430, r, r * 0.92, mix(CREAM_BOT, WALL_GLOW, t))
    # floor + skirting
    rect(0, 884, 1024, 140, FLOOR)
    rect(0, 884, 1024, 10, FLOOR_DK)
    for x in range(-40, 1080, 150):
        line(x, 1024, x + 90, 894, 5, FLOOR_DK, 90)
    # window, left, morning light (kept clear of the loaf)
    rrect(40, 196, 172, 248, 26, WOOD_DK)
    rrect(52, 208, 148, 224, 18, C("#ffe9b0"))
    ellipse(126, 300, 66, 96, C("#fff6d8"))
    circle(94, 252, 26, C("#ffd76a"))
    rect(120, 212, 12, 216, WOOD_DK)
    rect(56, 312, 140, 12, WOOD_DK)
    rect(30, 440, 192, 16, WOOD)
    poly([(52, 456), (200, 456), (300, 884), (20, 884)], C("#ffedb8"), 45)
    # shelf with jars, right, below the board's low end
    rect(796, 612, 204, 16, WOOD)
    rect(796, 628, 204, 7, WOOD_DK)
    for x, w, h, col in ((812, 44, 70, C("#e2725b")), (866, 36, 54, C("#7fb069")),
                         (912, 50, 80, C("#e9c46a"))):
        rrect(x, 612 - h, w, h, 9, col)
        rect(x + 3, 612 - h - 12, w - 6, 14, WOOD_DK)
        ellipse(x + w / 2, 612 - h * 0.45, w * 0.3, h * 0.26, C("#ffffff"), 70)
    # hanging lamp, top-left corner
    line(96, 0, 96, 74, 7, INK)
    poly([(48, 128), (144, 128), (118, 72), (74, 72)], RED)
    ellipse(96, 132, 52, 15, C("#ffd76a"))
    circle(96, 140, 17, C("#fff3c4"))
    # bunting of little flags, top-right (festive, still uncluttered)
    arc(880, -150, 300, 4, 55, 125, WOOD_DK, 160)
    for i, col in enumerate((RED, C("#e9c46a"), TEAL_LT, PINK)):
        a = math.radians(68 + i * 15)
        x, y = 880 + 300 * math.cos(a), -150 + 300 * math.sin(a)
        poly([(x - 24, y), (x + 24, y), (x, y + 44)], col)


def flour_sack():
    """Toppled sack bottom-left, spilling a white puddle."""
    ellipse(215, 952, 185, 42, FLOUR_SH)
    ellipse(205, 940, 150, 36, FLOUR)
    ellipse(300, 928, 80, 26, FLOUR)
    # sack body lying on its side, mouth to the right
    body = [(70, 800), (150, 762), (252, 772), (300, 824), (292, 902),
            (220, 938), (120, 932), (66, 884)]
    poly(body, SACK_DK)
    inner = [(x * 0.97 + 6, y * 0.985 + 8) for x, y in body]
    poly(inner, SACK)
    ellipse(292, 858, 34, 52, SACK_DK)          # open mouth rim
    ellipse(296, 858, 24, 42, FLOUR)            # flour inside the mouth
    ellipse(150, 842, 58, 44, C("#f2e2bc"))     # belly highlight
    # wheat emblem + stitched band (no text needed)
    line(150, 896, 150, 806, 7, C("#b98a3e"))
    for i in range(4):
        y = 818 + i * 20
        line(150, y, 124, y - 16, 8, C("#d9a94e"))
        line(150, y, 176, y - 16, 8, C("#d9a94e"))
    polyline([(78, 884), (140, 916), (226, 918), (288, 892)], 6, SACK_DK, 170)
    # puffs escaping
    for cx, cy, r, a in ((330, 806, 30, 200), (366, 764, 22, 170),
                         (312, 748, 17, 150), (392, 818, 15, 140)):
        circle(cx, cy, r, FLOUR, a)


def robot_body():
    # ground shadow
    ellipse(512, 962, 265, 40, C("#8a5526"), 130)
    # feet / legs
    for cx in (428, 596):
        rrect(cx - 34, 856, 68, 74, 20, TEAL_DK)
        ellipse(cx, 940, 62, 26, INK)
        ellipse(cx, 930, 58, 22, C("#3c4c54"))
    # torso: big rounded barrel
    rrect(338, 596, 348, 300, 96, TEAL_DK)
    rrect(350, 606, 324, 282, 88, TEAL)
    ellipse(512, 700, 150, 118, TEAL_LT, 120)   # belly light
    # side vents
    for sx in (372, 652):
        for i in range(3):
            line(sx - 14, 700 + i * 26, sx + 14, 700 + i * 26, 8, TEAL_DK, 160)
    # apron: bib + skirt + straps + pocket
    poly([(438, 622), (586, 622), (612, 742), (648, 884), (376, 884), (412, 742)], APRON_SH)
    poly([(446, 630), (578, 630), (602, 740), (636, 872), (388, 872), (422, 740)], APRON)
    line(452, 632, 428, 586, 17, APRON)          # neck straps
    line(572, 632, 596, 586, 17, APRON)
    line(424, 746, 600, 746, 13, RED)            # waist tie
    circle(512, 746, 15, RED)
    rrect(458, 788, 108, 66, 14, APRON_SH)       # pocket
    rrect(466, 796, 92, 50, 10, APRON)
    line(466, 812, 558, 812, 6, APRON_SH)
    # flour all over the apron: handprints + smears
    handprint(452, 700, 0.95, FLOUR, 215)
    handprint(578, 826, 0.8, FLOUR, 200)
    ellipse(520, 668, 44, 20, FLOUR, 150)
    ellipse(430, 838, 36, 17, FLOUR, 160)
    ellipse(596, 692, 28, 14, FLOUR, 150)
    for cx, cy, r in ((486, 726, 9), (548, 764, 7), (472, 778, 6), (590, 758, 6)):
        circle(cx, cy, r, FLOUR, 190)


def arms_and_board():
    # arms raised high, elbows bent, hands gripping the board underside.
    # board tilts down to the right: left hand higher than right hand.
    for sh, el, hd in (((372, 650), (238, 512), (252, 318)),
                       ((652, 650), (792, 540), (778, 392))):
        line(sh[0], sh[1], el[0], el[1], 62, TEAL_DK)
        line(sh[0], sh[1], el[0], el[1], 50, TEAL)
        line(el[0], el[1], hd[0], hd[1], 54, TEAL_DK)
        line(el[0], el[1], hd[0], hd[1], 42, TEAL)
        circle(el[0], el[1], 34, TEAL_DK)        # elbow joint
        circle(el[0], el[1], 24, TEAL_LT)
        circle(sh[0], sh[1], 44, TEAL_DK)        # shoulder ball
        circle(sh[0], sh[1], 34, TEAL)
        ellipse(sh[0] - 10, sh[1] - 12, 15, 11, TEAL_PALE, 170)
    # board: long thick plank, left end high, right end low (loaf sliding
    # right); ends stick out well past the loaf so the tilt reads instantly
    poly([(138, 268), (892, 398), (884, 442), (130, 312)], WOOD_DK)
    poly([(146, 262), (888, 390), (882, 426), (140, 300)], WOOD)
    poly([(146, 262), (888, 390), (886, 404), (144, 278)], WOOD_LT)
    for t in (0.1, 0.34, 0.58, 0.82):           # grain lines following tilt
        x = 190 + 620 * t
        y = 282 + 108 * t
        line(x, y, x + 70, y + 12, 5, WOOD_DK, 130)
    ellipse(848, 404, 30, 11, FLOUR, 190)        # flour dust on low end
    ellipse(196, 288, 36, 11, FLOUR, 160)
    # mitten hands wrapping the board edge (drawn over plank)
    for hx, hy in ((252, 322), (778, 396)):
        circle(hx, hy, 34, TEAL_DK)
        circle(hx, hy - 4, 28, TEAL)
        for dx in (-18, 0, 18):
            line(hx + dx, hy - 16, hx + dx, hy - 40, 15, TEAL)
            circle(hx + dx, hy - 42, 9, TEAL_LT)
        ellipse(hx - 8, hy - 14, 13, 9, TEAL_PALE, 180)
        circle(hx + 14, hy + 12, 10, FLOUR, 200)  # floury knuckles


def loaf():
    """Huge lopsided sourdough: proud dome left, sagging droop right."""
    # main silhouette: wobbled blob, stretched, then a droop lobe low-right
    main = blob(478, 212, 272, 120, 0.045, 0.7)
    droop = blob(716, 292, 118, 92, 0.06, 2.1)
    poly([(x + 3, y + 7) for x, y in main], CRUST_DK)
    poly([(x + 3, y + 7) for x, y in droop], CRUST_DK)
    poly(main, CRUST)
    poly(droop, CRUST)
    # golden top light + pale belly where it sags
    ellipse(452, 172, 205, 82, CRUST_LT, 200)
    ellipse(420, 150, 130, 52, C("#f6c26e"), 190)
    ellipse(738, 322, 76, 52, C("#e0a052"), 210)
    ellipse(486, 292, 220, 46, C("#b06a22"), 150)   # toasted underside shade
    # scoring slashes: three cream crescents curving open along the dome
    for cx, cy, r in ((332, 232, 88), (482, 206, 108), (626, 232, 84)):
        arc(cx, cy, r, 23, 222, 308, CRUMB)
        arc(cx, cy, r, 10, 228, 302, C("#fff3d4"))
        arc(cx, cy + 7, r, 6, 230, 300, CRUST_DK, 110)
    # one slash on the droop, stretched by the sag
    arc(726, 362, 88, 19, 228, 318, CRUMB)
    arc(726, 362, 88, 8, 234, 312, C("#fff3d4"))
    # flour dusting on the crust
    for cx, cy, rx, ry, a in ((392, 128, 66, 20, 150), (560, 116, 52, 16, 140),
                              (700, 212, 40, 15, 130), (300, 214, 36, 14, 120)):
        ellipse(cx, cy, rx, ry, FLOUR, a)
    # steam wisps rising off the fresh loaf: gentle vertical S-curves
    for cx, top in ((368, 30), (524, 16), (668, 38)):
        pts = [(cx + 17 * math.sin(i * 1.15), top + i * 15) for i in range(6)]
        polyline(pts, 13, FLOUR, 140)
        polyline([(x + 3, y) for x, y in pts], 6, FLOUR, 170)
    # motion ticks: it is slipping!
    for x, y in ((862, 300), (884, 356), (856, 470)):
        line(x, y, x + 34, y + 14, 10, WOOD_DK, 170)
    # a crumb escaping over the edge
    circle(838, 452, 13, CRUST)
    circle(862, 506, 9, CRUST_LT)
    circle(826, 540, 7, CRUST)


def head_and_face():
    # neck + collar
    rrect(472, 556, 80, 62, 16, TEAL_DK)
    ellipse(512, 612, 86, 24, TEAL_DK)
    # ear knobs
    for cx in (322, 702):
        circle(cx, 478, 40, TEAL_DK)
        circle(cx, 478, 30, TEAL)
        circle(cx, 478, 15, AMBER)
        circle(cx - 5, 472, 6, C("#ffe1a0"))
    # head: big rounded dome (outline layer, then face plate)
    rrect(318, 322, 388, 300, 128, TEAL_DK)
    rrect(330, 334, 364, 276, 118, TEAL)
    ellipse(512, 470, 158, 122, TEAL_LT, 110)
    rrect(368, 378, 288, 204, 92, C("#eaf7f2"))   # pale face screen
    ellipse(512, 452, 128, 92, C("#f6fcfa"), 160)
    # a flour puff plopped on the head's top corner — lost the fight,
    # still proud (kept clear of the loaf so it reads as part of the robot)
    ellipse(398, 332, 44, 22, FLOUR, 235)
    ellipse(368, 344, 26, 15, FLOUR, 220)
    ellipse(430, 344, 24, 14, FLOUR, 220)
    # flour dusted across forehead + one cheek
    ellipse(446, 398, 74, 30, FLOUR, 225)
    ellipse(560, 386, 52, 22, FLOUR, 200)
    ellipse(622, 520, 40, 26, FLOUR, 210)
    ellipse(402, 532, 30, 20, FLOUR, 180)
    for cx, cy, r in ((512, 376, 11), (636, 448, 9), (386, 462, 8), (580, 560, 8)):
        circle(cx, cy, r, FLOUR, 210)
    # brows: raised, earnest
    arc(448, 446, 40, 11, 205, 320, INK)
    arc(584, 442, 42, 11, 218, 335, INK)
    # LEFT eye: squinting with pride — a glowing amber inverted crescent
    arc(448, 502, 34, 18, 192, 348, AMBER)
    arc(448, 502, 34, 9, 192, 348, INK)
    circle(414, 496, 6, INK)
    circle(482, 496, 6, INK)
    # RIGHT eye: wide, glowing, hopeful
    ellipse(584, 486, 37, 44, INK)
    ellipse(584, 490, 27, 34, C("#274b52"))
    circle(584, 492, 17, AMBER)
    circle(584, 492, 8, INK)
    circle(574, 474, 9, FLOUR)
    circle(596, 506, 5, C("#ffe1a0"))
    # tiny nose rivet + proud lopsided smile (mirrors the loaf)
    circle(518, 516, 8, TEAL_DK)
    arc(512, 522, 44, 12, 24, 138, INK)
    ellipse(534, 562, 17, 9, C("#ffffff"), 0)     # (kept flat; smile carries it)
    circle(556, 552, 7, INK)                      # smile dimple, high side
    # cheeks
    ellipse(404, 534, 30, 18, PINK, 190)
    ellipse(628, 534, 30, 18, PINK, 190)
    # flour handprint smudged on the left cheek — battle evidence
    handprint(398, 492, 0.55, FLOUR, 190)


def atmosphere():
    # floating flour motes + pride sparkles
    motes = [(180, 520, 7), (238, 612, 5), (150, 668, 6), (806, 612, 6),
             (862, 700, 8), (760, 176, 6), (196, 210, 5), (700, 560, 5),
             (300, 420, 5), (736, 452, 6), (120, 470, 5), (900, 300, 6),
             (420, 96, 5), (620, 84, 6), (262, 300, 5)]
    for cx, cy, r in motes:
        circle(cx, cy, r, FLOUR, 200)
    for cx, cy, r in ((252, 452, 20), (788, 520, 17), (168, 330, 14)):
        poly([(cx, cy - r), (cx + r * 0.28, cy - r * 0.28), (cx + r, cy),
              (cx + r * 0.28, cy + r * 0.28), (cx, cy + r),
              (cx - r * 0.28, cy + r * 0.28), (cx - r, cy),
              (cx - r * 0.28, cy - r * 0.28)], C("#ffd76a"))
    # small mixing bowl bottom-right with dough ball, sitting on the floor
    poly([(812, 812), (952, 812), (924, 884), (840, 884)], RED)
    ellipse(882, 812, 70, 17, C("#b84a38"))
    ellipse(882, 804, 52, 22, CRUMB)
    ellipse(882, 794, 34, 16, C("#fbeccb"))
    # rolling pin lying flat in front of the bowl
    line(786, 934, 936, 934, 32, WOOD_LT)
    line(786, 926, 936, 926, 10, C("#deb078"))
    line(748, 934, 792, 934, 16, WOOD_DK)
    line(930, 934, 974, 934, 16, WOOD_DK)
    ellipse(862, 928, 56, 10, FLOUR, 150)


def render():
    background()
    flour_sack()
    robot_body()
    arms_and_board()      # arms behind board, hands over it
    loaf()                # loaf sits on the board, drooping past its edge
    head_and_face()
    atmosphere()


def downsample():
    out = bytearray(1024 * 1024 * 3)
    stride = W * 3
    for y in range(1024):
        r0 = (2 * y) * stride
        r1 = r0 + stride
        o = y * 1024 * 3
        for x in range(1024):
            i0 = r0 + x * 6
            i1 = r1 + x * 6
            out[o] = (buf[i0] + buf[i0 + 3] + buf[i1] + buf[i1 + 3]) >> 2
            out[o + 1] = (buf[i0 + 1] + buf[i0 + 4] + buf[i1 + 1] + buf[i1 + 4]) >> 2
            out[o + 2] = (buf[i0 + 2] + buf[i0 + 5] + buf[i1 + 2] + buf[i1 + 5]) >> 2
            o += 3
    return out


def write_png(path, rgb):
    raw = bytearray()
    row = 1024 * 3
    for y in range(1024):
        raw.append(0)
        raw += rgb[y * row:(y + 1) * row]

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", 1024, 1024, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 6))
           + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)


def main():
    render()
    rgb = downsample()
    path = os.environ.get("ENTRY_OUTPUT") or "/output/entry.png"
    write_png(path, rgb)


if __name__ == "__main__":
    main()
