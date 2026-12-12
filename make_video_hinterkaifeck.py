#!/usr/bin/env python3
"""Hinterkaifeck — court documentaire d'horreur vertical (540x960, 24 fps, 42 s).

Tout est dessiné en code avec Pillow, puis encodé en H.264 avec ffmpeg.
Aucune violence montrée : la vidéo coupe avant tout intérieur de la ferme le 4 avril.

Voix off optionnelle : audio/scene1.mp3 ... audio/scene6.mp3. Chaque fichier présent
est calé sur la durée de sa scène (complété par du silence s'il est plus court,
accéléré s'il est plus long). Une scène sans fichier reste muette.

Usage : python3 make_video_hinterkaifeck.py
Sortie : output/hinterkaifeck.mp4
"""
import math
import os
import random
import shutil
import subprocess
import sys
import tempfile

from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageOps

W, H, FPS = 540, 960, 24
ROOT = os.path.dirname(os.path.abspath(__file__))
AUDIO_DIR = os.path.join(ROOT, "audio")
OUT_PATH = os.path.join(ROOT, "output", "hinterkaifeck.mp4")

# (durée s, légende, centre de la légende en y, point visé par le zoom, zoom final)
SCENES = [
    (5, "BAVIÈRE, 1922", 820, (270, 580), 1.12),
    (7, "PERSONNE N'A ACHETÉ CE JOURNAL", 870, (280, 690), 1.22),
    (7, "LES BRUITS VIENNENT DU GRENIER", 830, (270, 330), 1.14),
    (8, "DES TRACES ENTRENT. AUCUNE NE SORT.", 270, (200, 580), 1.16),
    (8, "LE 4 AVRIL, ON OUVRE LA PORTE.", 230, (300, 560), 1.10),
    (7, "PLUS DE CENT SUSPECTS. AUCUN COUPABLE.", 470, (270, 480), 1.05),
]

# ---------------------------------------------------------------- palette
K = (0, 0, 0)
OUT = 5
YELLOW = (255, 221, 0)
SNOW = (160, 170, 196)
SNOW_LIGHT = (205, 212, 230)
PLASTER = (92, 96, 114)
ROOF = (44, 38, 46)
TIMBER = (62, 46, 40)
PINE = (16, 30, 32)
WARM = (215, 165, 80)

FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONT_SERIF = "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"
_font_cache = {}


def font(path, size):
    key = (path, size)
    if key not in _font_cache:
        try:
            _font_cache[key] = ImageFont.truetype(path, size)
        except OSError:
            _font_cache[key] = ImageFont.load_default(size)
    return _font_cache[key]


# ---------------------------------------------------------------- utilitaires
def lerp(a, b, t):
    return a + (b - a) * t


def clamp(x, lo=0.0, hi=1.0):
    return max(lo, min(hi, x))


def ease(t):
    t = clamp(t)
    return t * t * (3 - 2 * t)


def poly(d, pts, fill, w=OUT):
    d.polygon(pts, fill=fill, outline=K, width=w)


def add_glow(img, center, size, color, strength=1.0):
    g = Image.radial_gradient("L").resize((size, size))
    g = ImageOps.invert(g).point(lambda v: int(clamp((v - 128) / 127) ** 1.6 * 255 * strength))
    glow = Image.merge("RGB", [g.point(lambda v, c=c: v * c // 255) for c in color])
    layer = Image.new("RGB", img.size, K)
    layer.paste(glow, (int(center[0] - size / 2), int(center[1] - size / 2)))
    return ImageChops.add(img, layer)


def overlay_poly(img, pts, color, alpha):
    mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(mask).polygon(pts, fill=int(alpha * 255))
    img.paste(Image.new("RGB", img.size, color), (0, 0), mask)


def darken(img, amount):
    return Image.blend(img, Image.new("RGB", img.size, K), clamp(amount))


# ---------------------------------------------------------------- éléments de décor
def make_sky(top, bottom):
    sky = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(sky)
    for y in range(H):
        k = y / H
        d.line((0, y, W, y), fill=tuple(int(lerp(a, b, k)) for a, b in zip(top, bottom)))
    rnd = random.Random(7)
    for _ in range(90):
        x, y = rnd.randrange(W), rnd.randrange(int(H * 0.5))
        v = rnd.randrange(120, 220)
        d.point((x, y), fill=(v, v, v + 20 if v < 235 else 255))
    return sky


NIGHT_SKY = make_sky((6, 8, 22), (34, 38, 64))
GREY_SKY = make_sky((34, 38, 52), (78, 82, 98))

_rnd = random.Random(1922)
FLAKES = [(_rnd.uniform(0, W), _rnd.uniform(0, H), _rnd.uniform(30, 90), _rnd.uniform(1.2, 3.6), _rnd.uniform(0, 6.28))
          for _ in range(170)]


def snowfall(d, t, box=(0, 0, W, H), density=1.0, color=(225, 230, 240)):
    x0, y0, x1, y1 = box
    bw, bh = x1 - x0, y1 - y0
    for i, (fx, fy, speed, size, ph) in enumerate(FLAKES):
        if i > len(FLAKES) * density:
            break
        y = y0 + (fy + speed * t) % bh
        x = x0 + (fx * bw / W + math.sin(t * 0.9 + ph) * 8) % bw
        d.ellipse((x - size, y - size, x + size, y + size), fill=color)


def pine(d, x, base, h, snow=True):
    w = h * 0.42
    for i in range(3):
        top = base - h + i * h * 0.24
        bot = base - h * 0.25 + i * h * 0.1 - (2 - i) * h * 0.12
        ww = w * (0.55 + i * 0.25)
        poly(d, [(x, top), (x + ww, bot), (x - ww, bot)], PINE, 3)
        if snow:
            d.polygon([(x, top + 2), (x + ww * 0.3, top + (bot - top) * 0.3), (x - ww * 0.3, top + (bot - top) * 0.3)], fill=SNOW_LIGHT)
    d.rectangle((x - 3, base - h * 0.25, x + 3, base), fill=(30, 22, 20))


def forest(d, y, x0, x1, hmin, hmax, seed):
    rnd = random.Random(seed)
    x = x0
    while x < x1:
        pine(d, x, y + rnd.uniform(-6, 6), rnd.uniform(hmin, hmax))
        x += rnd.uniform(18, 34)


def gable_roof(d, x0, x1, base, apex_y):
    """Toit à deux pans couvert de neige, avec avant-toit sombre."""
    mid = (x0 + x1) / 2
    poly(d, [(x0, base), (mid, apex_y), (x1, base)], SNOW_LIGHT)
    poly(d, [(x0, base), (x1, base), (x1 - 8, base + 10), (x0 + 8, base + 10)], ROOF, 4)


def farm(img, ox, oy, s, lit=True, smoke_t=None, door_gap=0.0):
    """Ferme bavaroise : maison d'habitation + grange accolée. (ox, oy) = coin bas gauche."""
    d = ImageDraw.Draw(img)
    S = lambda v: v * s
    # grange
    d.rectangle((ox + S(150), oy - S(118), ox + S(345), oy), fill=TIMBER, outline=K, width=OUT)
    for x in range(int(ox + S(165)), int(ox + S(345)), int(S(22))):
        d.line((x, oy - S(112), x, oy - 3), fill=(52, 38, 34), width=3)
    poly(d, [(ox + S(140), oy - S(118)), (ox + S(355), oy - S(118)), (ox + S(320), oy - S(178)), (ox + S(175), oy - S(178))], SNOW_LIGHT)
    poly(d, [(ox + S(140), oy - S(118)), (ox + S(355), oy - S(118)), (ox + S(348), oy - S(108)), (ox + S(147), oy - S(108))], ROOF, 4)
    d.rectangle((ox + S(215), oy - S(82), ox + S(290), oy), fill=(46, 34, 30), outline=K, width=OUT)
    d.line((ox + S(215), oy - S(82), ox + S(290), oy), fill=K, width=4)
    d.line((ox + S(290), oy - S(82), ox + S(215), oy), fill=K, width=4)
    # maison
    d.rectangle((ox, oy - S(132), ox + S(160), oy), fill=PLASTER, outline=K, width=OUT)
    d.rectangle((ox + S(110), oy - S(238), ox + S(128), oy - S(180)), fill=(70, 60, 64), outline=K, width=4)  # cheminée
    gable_roof(d, ox - S(16), ox + S(176), oy - S(132), oy - S(232))
    for i, wx in enumerate((ox + S(18), ox + S(112))):
        on = lit and i == 0
        d.rectangle((wx, oy - S(105), wx + S(32), oy - S(70)), fill=WARM if on else (22, 24, 34), outline=K, width=4)
        d.line((wx + S(16), oy - S(105), wx + S(16), oy - S(70)), fill=K, width=3)
    dx0, dx1 = ox + S(62), ox + S(96)
    d.rectangle((dx0, oy - S(66), dx1, oy), fill=(70, 52, 42), outline=K, width=OUT)
    if door_gap > 0:
        d.rectangle((dx1 - door_gap * (dx1 - dx0), oy - S(66) + 3, dx1 - 3, oy - 3), fill=K)
    # neige au pied des murs
    d.ellipse((ox - S(30), oy - S(14), ox + S(380), oy + S(22)), fill=SNOW)
    if smoke_t is not None:
        for i in range(4):
            ph = (smoke_t * 0.25 + i / 4) % 1
            cx = ox + S(119) + math.sin(ph * 6 + i) * S(10) + ph * S(30)
            cy = oy - S(245) - ph * S(110)
            r = S(8 + ph * 14)
            overlay_poly(img, [(cx - r, cy), (cx, cy - r), (cx + r, cy), (cx, cy + r)], (120, 125, 140), 0.25 * (1 - ph))
    if lit:
        return add_glow(img, (ox + S(34), oy - S(88)), int(S(140)), (110, 80, 30), 0.7)
    return img


def snow_ground(d, y, color=SNOW):
    d.polygon([(0, y + 20), (120, y), (300, y + 14), (430, y - 4), (W, y + 10), (W, H), (0, H)], fill=color)
    d.line([(0, y + 20), (120, y), (300, y + 14), (430, y - 4), (W, y + 10)], fill=K, width=4)


def footprint(d, x, y, sc, angle, color=(72, 80, 112)):
    w, h = 6 * sc, 13 * sc
    ca, sa = math.cos(angle), math.sin(angle)
    pts = []
    for k in range(12):
        a = k / 12 * 2 * math.pi
        px, py = math.cos(a) * w, math.sin(a) * h
        pts.append((x + px * ca - py * sa, y + px * sa + py * ca))
    d.polygon(pts, fill=color)


def oil_lamp(img, x, y, strength):
    d = ImageDraw.Draw(img)
    d.ellipse((x - 26, y + 40, x + 26, y + 62), fill=(110, 80, 40), outline=K, width=4)  # pied
    d.rectangle((x - 6, y + 22, x + 6, y + 44), fill=(110, 80, 40), outline=K, width=3)
    d.ellipse((x - 22, y - 30, x + 22, y + 28), fill=(250, 220, 150) if strength > 0.5 else (200, 160, 100), outline=K, width=4)
    d.ellipse((x - 5, y - 8, x + 5, y + 10), fill=(255, 245, 200))
    d.rectangle((x - 10, y - 44, x + 10, y - 28), fill=(60, 60, 66), outline=K, width=3)
    return add_glow(img, (x, y), 520, (150, 105, 45), strength)


def interior(img, beams=False, shake=0.0):
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, W, H), fill=(46, 34, 30))
    for x in range(0, W, 46):  # planches
        d.line((x, 0, x, 780), fill=(38, 28, 25), width=4)
    d.rectangle((0, 780, W, H), fill=(32, 24, 22))
    d.line((0, 780, W, 780), fill=K, width=OUT)
    if beams:
        d.rectangle((0, 0, W, 140 + shake), fill=(30, 22, 20))
        for x in range(-20, W, 110):
            poly(d, [(x, 0), (x + 44, 0), (x + 44, 150 + shake), (x, 150 + shake)], (58, 42, 36), 4)
        d.rectangle((0, 140 + shake, W, 168 + shake), fill=(66, 48, 40), outline=K, width=OUT)
        # trappe du grenier
        poly(d, [(250, 60 + shake), (370, 60 + shake), (370, 132 + shake), (250, 132 + shake)], (36, 26, 22), 4)
        d.line((262, 96 + shake, 358, 96 + shake), fill=(24, 18, 16), width=4)
        d.rectangle((300, 86 + shake, 320, 92 + shake), fill=(120, 110, 90), outline=K, width=2)


def window(img, t, box):
    d = ImageDraw.Draw(img)
    x0, y0, x1, y1 = box
    d.rectangle(box, fill=(18, 22, 44), outline=K, width=OUT)
    snowfall(d, t, (x0 + 4, y0 + 4, x1 - 4, y1 - 4), density=0.25)
    d.line(((x0 + x1) / 2, y0, (x0 + x1) / 2, y1), fill=K, width=OUT)
    d.line((x0, (y0 + y1) / 2, x1, (y0 + y1) / 2), fill=K, width=OUT)
    d.rectangle((x0 - 8, y1, x1 + 8, y1 + 12), fill=(70, 52, 44), outline=K, width=3)


def door_closed(d, box):
    x0, y0, x1, y1 = box
    d.rectangle((x0 - 12, y0 - 12, x1 + 12, y1), fill=(30, 22, 20), outline=K, width=OUT)
    d.rectangle(box, fill=(84, 62, 48), outline=K, width=OUT)
    for x in range(x0 + 30, x1, 30):
        d.line((x, y0 + 4, x, y1 - 4), fill=(66, 48, 38), width=4)
    for y in (y0 + 70, y1 - 90):
        d.rectangle((x0 + 6, y, x1 - 6, y + 16), fill=(60, 60, 66), outline=K, width=3)
    d.rectangle((x1 - 40, (y0 + y1) / 2 - 6, x1 - 12, (y0 + y1) / 2 + 6), fill=(110, 110, 116), outline=K, width=3)


def newspaper():
    """Journal plié (texte générique, pas de titre inventé)."""
    p = Image.new("RGBA", (250, 170), (0, 0, 0, 0))
    d = ImageDraw.Draw(p)
    d.rectangle((0, 0, 249, 169), fill=(222, 214, 190, 255), outline=(0, 0, 0, 255), width=4)
    d.text((125, 26), "ZEITUNG", font=font(FONT_SERIF, 32), fill=(25, 22, 20, 255), anchor="mm")
    d.line((12, 48, 238, 48), fill=(25, 22, 20, 255), width=3)
    d.text((14, 54), "MÜNCHEN", font=font(FONT_BOLD, 12), fill=(60, 55, 50, 255))
    d.text((236, 54), "1922", font=font(FONT_BOLD, 12), fill=(60, 55, 50, 255), anchor="ra")
    d.line((12, 72, 238, 72), fill=(25, 22, 20, 255), width=2)
    for col in range(3):
        cx = 14 + col * 76
        for y in range(82, 160, 9):
            d.line((cx, y, cx + 64 - (y * 7 % 19), y), fill=(120, 112, 100, 255), width=3)
    return p.rotate(-8, resample=Image.BICUBIC, expand=True)


NEWSPAPER = newspaper()


def table(d):
    poly(d, [(20, 640), (520, 640), (540, 720), (0, 720)], (86, 60, 44))
    d.rectangle((0, 720, W, 744), fill=(60, 42, 32), outline=K, width=OUT)
    for x in (30, 490):
        d.rectangle((x, 744, x + 24, 900), fill=(60, 42, 32), outline=K, width=4)


def back_silhouette(d, x, y, h, color=(8, 8, 12)):
    """Silhouette de dos : manteau long et chapeau, (x, y) = pieds au centre."""
    s = h / 300
    d.polygon([(x - 70 * s, y), (x + 70 * s, y), (x + 52 * s, y - 200 * s), (x + 40 * s, y - 226 * s),
               (x - 40 * s, y - 226 * s), (x - 52 * s, y - 200 * s)], fill=color, outline=(70, 74, 92))
    d.ellipse((x - 30 * s, y - 280 * s, x + 30 * s, y - 214 * s), fill=color)
    d.ellipse((x - 52 * s, y - 266 * s, x + 52 * s, y - 248 * s), fill=color)
    d.rounded_rectangle((x - 30 * s, y - 300 * s, x + 30 * s, y - 252 * s), 8 * s, fill=color)


# ---------------------------------------------------------------- scènes
def scene1(t, dur):
    img = NIGHT_SKY.copy()
    d = ImageDraw.Draw(img)
    d.ellipse((400, 120, 450, 170), fill=(225, 228, 205), outline=K, width=3)
    img = add_glow(img, (425, 145), 220, (50, 55, 70), 0.8)
    d = ImageDraw.Draw(img)
    forest(d, 560, -10, W + 20, 70, 120, 3)
    snow_ground(d, 560)
    img = farm(img, 100, 700, 1.0, lit=True, smoke_t=t)
    d = ImageDraw.Draw(img)
    forest(d, 940, -20, 120, 160, 230, 11)
    forest(d, 950, 450, W + 40, 150, 210, 12)
    snowfall(d, t)
    return img


def scene2(t, dur):
    img = Image.new("RGB", (W, H))
    interior(img)
    d = ImageDraw.Draw(img)
    door_closed(d, (50, 250, 210, 780))
    window(img, t, (300, 240, 480, 430))
    d = ImageDraw.Draw(img)
    table(d)
    img.paste(NEWSPAPER, (130, 560), NEWSPAPER)
    img = oil_lamp(img, 440, 570, 0.85)
    return img


def scene3(t, dur):
    knocks = (1.2, 2.0, 3.6, 4.1, 5.6)
    hit = max((clamp(1 - (t - k) / 0.35) if t >= k else 0.0) for k in knocks)
    shake = math.sin(t * 80) * 3 * hit
    img = Image.new("RGB", (W, H))
    interior(img, beams=True, shake=shake)
    d = ImageDraw.Draw(img)
    door_closed(d, (40, 300, 190, 780))
    table(d)
    # poussière qui tombe des poutres après chaque bruit
    rnd = random.Random(5)
    for k in knocks:
        if t >= k:
            age = t - k
            for _ in range(14):
                x = rnd.uniform(240, 380)
                y = 150 + age * rnd.uniform(90, 200)
                if y < 640 and age < 3:
                    r = rnd.uniform(1, 2.6)
                    d.ellipse((x - r, y - r, x + r, y + r), fill=(150, 130, 110))
        else:
            for _ in range(14):
                rnd.uniform(0, 1), rnd.uniform(0, 1), rnd.uniform(0, 1)
    if hit > 0.2:  # traits de vibration autour de la trappe
        for sx in (-1, 1):
            cx = 310 + sx * 90
            for j in range(3):
                d.line((cx + sx * j * 12, 50 + j * 18, cx + sx * (j * 12 + 22), 44 + j * 18), fill=(230, 220, 200), width=4)
    flicker = 0.62 + 0.18 * math.sin(t * 13) + 0.12 * math.sin(t * 31 + 1) + 0.08 * math.sin(t * 57)
    if 2.9 < t < 3.15 or 5.0 < t < 5.12:
        flicker = 0.12
    img = darken(img, 0.55 - flicker * 0.4)
    img = oil_lamp(img, 270, 570, clamp(flicker, 0.05, 1.0))
    return img


def scene4(t, dur):
    img = NIGHT_SKY.copy()
    d = ImageDraw.Draw(img)
    forest(d, 450, -10, W + 20, 60, 110, 21)
    snow_ground(d, 450)
    img = farm(img, 205, 640, 0.92, lit=False)
    d = ImageDraw.Draw(img)
    # chemin des traces : de la forêt vers la porte de la ferme, à sens unique
    p0, p1, p2 = (50, 466), (80, 720), (272, 644)
    n = 18
    shown = int(n * clamp(t / 4.0))
    for i in range(n):
        if i >= shown:
            break
        u = (i + 0.5) / n
        x = (1 - u) ** 2 * p0[0] + 2 * (1 - u) * u * p1[0] + u ** 2 * p2[0]
        y = (1 - u) ** 2 * p0[1] + 2 * (1 - u) * u * p1[1] + u ** 2 * p2[1]
        dx = 2 * (1 - u) * (p1[0] - p0[0]) + 2 * u * (p2[0] - p1[0])
        dy = 2 * (1 - u) * (p1[1] - p0[1]) + 2 * u * (p2[1] - p1[1])
        ang = math.atan2(dy, dx) - math.pi / 2
        side = 1 if i % 2 else -1
        sc = 0.45 + (y - 466) / 420
        footprint(d, x + math.cos(ang) * side * 5 * sc, y + math.sin(ang) * side * 5 * sc, sc, ang)
    back_silhouette(d, 400, 1010, 380)
    snowfall(d, t, density=0.6)
    return img


def scene5(t, dur):
    if t >= 7.2:  # coupe nette avant tout intérieur
        return Image.new("RGB", (W, H), K)
    if t < 4.5:
        img = GREY_SKY.copy()
        d = ImageDraw.Draw(img)
        forest(d, 560, -10, W + 20, 70, 120, 31)
        snow_ground(d, 560, (150, 158, 178))
        img = farm(img, 100, 700, 1.0, lit=False)
        d = ImageDraw.Draw(img)
        # courrier accumulé devant la porte
        rnd = random.Random(4)
        for _ in range(9):
            x, y = rnd.uniform(158, 196), rnd.uniform(688, 702)
            d.rectangle((x - 9, y - 6, x + 9, y + 6), fill=(215, 210, 196), outline=K, width=2)
        # le voisin approche, de loin
        x = lerp(20, 70, ease(t / 4.5))
        back_silhouette(d, x, 760 + math.sin(t * 6) * 1.5, 110, color=(14, 14, 20))
        return img
    img = Image.new("RGB", (W, H), PLASTER)
    d = ImageDraw.Draw(img)
    for y in range(40, 800, 70):
        d.line((0, y, W, y + 6), fill=(84, 88, 106), width=3)
    box = (130, 150, 410, 820)
    k = ease((t - 5.4) / 1.6)
    d.rectangle((box[0] - 14, box[1] - 14, box[2] + 14, box[3]), fill=K)
    door_closed(d, box)
    if k > 0:  # la porte s'entrouvre : on ne voit que du noir
        gap = 70 * k
        d.rectangle((box[2] - gap, box[1], box[2] + 2, box[3]), fill=K)
        d.line((box[2] - gap, box[1], box[2] - gap, box[3]), fill=(30, 22, 20), width=6)
    d.rectangle((90, 820, 450, 870), fill=(110, 112, 126), outline=K, width=OUT)
    d.rectangle((0, 870, W, H), fill=(150, 158, 178))
    rnd = random.Random(9)
    for _ in range(14):  # lettres et journaux sur la marche
        x, y = rnd.uniform(150, 390), rnd.uniform(800, 832)
        a = rnd.uniform(-0.3, 0.3)
        d.polygon([(x - 20, y - 10 + a * 20), (x + 20, y - 10 - a * 20), (x + 20, y + 10 - a * 20), (x - 20, y + 10 + a * 20)],
                  fill=(218, 212, 196), outline=K)
    # main gantée sur la poignée
    reach = ease((t - 4.6) / 0.8)
    hx = lerp(560, 392, reach)
    hy = 485
    d.line((hx + 20, hy + 6, W + 40, hy + 40), fill=K, width=48)
    d.line((hx + 20, hy + 6, W + 40, hy + 40), fill=(30, 30, 38), width=38)
    d.rounded_rectangle((hx - 20, hy - 14, hx + 26, hy + 22), 12, fill=(52, 40, 34), outline=K, width=4)
    snowfall(d, t, density=0.3)
    return darken(img, 0.15)


def scene6(t, dur):
    img = Image.new("RGB", (W, H), (6, 8, 14))
    d = ImageDraw.Draw(img)
    snowfall(d, t, density=0.5, color=(70, 76, 92))
    return img


RENDER = [scene1, scene2, scene3, scene4, scene5, scene6]


# ---------------------------------------------------------------- post-traitements
def make_vignette():
    g = Image.radial_gradient("L").resize((int(W * 1.25), int(H * 1.12)))
    g = g.crop(((g.width - W) // 2, (g.height - H) // 2, (g.width - W) // 2 + W, (g.height - H) // 2 + H))
    return g.point(lambda v: int(clamp((v - 70) / 150) ** 1.5 * 235))


VIGNETTE = make_vignette()
BLACK = Image.new("RGB", (W, H), K)
GRAIN = [Image.merge("RGB", [Image.effect_noise((W, H), 22)] * 3) for _ in range(8)]


def camera(img, t, dur, focus, zmax):
    z = lerp(1.0, zmax, ease(t / dur) * 0.85 + 0.15 * t / dur)
    cw, ch = W / z, H / z
    fx = lerp(W / 2, focus[0], ease(t / dur))
    fy = lerp(H / 2, focus[1], ease(t / dur))
    x0 = clamp(fx - cw / 2, 0, W - cw)
    y0 = clamp(fy - ch / 2, 0, H - ch)
    return img.resize((W, H), Image.BICUBIC, box=(x0, y0, x0 + cw, y0 + ch))


def wrap(text, f, maxw):
    lines, cur = [], ""
    for word in text.split(" "):
        test = (cur + " " + word).strip()
        if f.getlength(test) <= maxw or not cur:
            cur = test
        else:
            lines.append(cur)
            cur = word
    lines.append(cur)
    return lines


def caption(img, text, t, y_center):
    k = ease(t / 0.3)
    if k <= 0:
        return
    size = int(50 * lerp(0.75, 1.0, k))
    f = font(FONT_BOLD, size)
    lines = wrap(text, f, W - 60)
    d = ImageDraw.Draw(img)
    lh = size * 1.18
    y = y_center - lh * len(lines) / 2
    for line in lines:
        d.text((W / 2, y + lh / 2), line, font=f, fill=YELLOW, anchor="mm", stroke_width=6, stroke_fill=K)
        y += lh


def finish(img, idx, t, dur, frame_no):
    _dur, text, cap_y, focus, zmax = SCENES[idx]
    img = camera(img, t, dur, focus, zmax)
    img = ImageChops.add(img, GRAIN[frame_no % len(GRAIN)], 1.0, -128)
    img = Image.composite(BLACK, img, VIGNETTE)
    fade = min(clamp(t / 0.3), clamp((dur - t) / 0.25))
    if idx == 0:
        fade = min(fade, clamp(t / 0.8))
    if fade < 1:
        img = Image.blend(BLACK, img, fade)
    caption(img, text, t - 0.3, cap_y)
    return img


# ---------------------------------------------------------------- audio
def probe_duration(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                         capture_output=True, text=True)
    try:
        return float(out.stdout.strip())
    except ValueError:
        return None


def atempo_chain(factor):
    parts = []
    while factor > 2.0:
        parts.append("atempo=2.0")
        factor /= 2.0
    parts.append(f"atempo={factor:.5f}")
    return ",".join(parts)


def build_audio_args():
    """Une piste par scène, calée sur sa durée ; silence si le fichier manque."""
    inputs, filters, labels = [], [], []
    for i, (dur, *_rest) in enumerate(SCENES, start=1):
        path = os.path.join(AUDIO_DIR, f"scene{i}.mp3")
        src_dur = probe_duration(path) if os.path.isfile(path) else None
        if src_dur:
            inputs += ["-i", path]
            chain = "aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo"
            if src_dur > dur:
                chain += "," + atempo_chain(src_dur / dur)
            print(f"  voix off scene{i}.mp3 ({src_dur:.1f} s -> {dur} s)")
        else:
            inputs += ["-f", "lavfi", "-t", str(dur), "-i", "anullsrc=r=44100:cl=stereo"]
            chain = "aformat=sample_fmts=fltp:channel_layouts=stereo"
            print(f"  scene{i}.mp3 absent ou illisible : scène sans voix")
        filters.append(f"[{i}:a]{chain},apad,atrim=0:{dur},asetpts=PTS-STARTPTS[a{i}]")
        labels.append(f"[a{i}]")
    filters.append("".join(labels) + f"concat=n={len(SCENES)}:v=0:a=1[aout]")
    return inputs, ";".join(filters)


# ---------------------------------------------------------------- main
def main():
    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            sys.exit(f"{tool} introuvable")
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    total = sum(s[0] for s in SCENES)
    tmpdir = tempfile.mkdtemp()
    silent = os.path.join(tmpdir, "video.mp4")
    enc = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
         "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "24",
         "-maxrate", "3M", "-bufsize", "6M", "-pix_fmt", "yuv420p", "-r", str(FPS), silent],
        stdin=subprocess.PIPE)
    frame_no = 0
    for idx, (dur, *_rest) in enumerate(SCENES):
        for f in range(dur * FPS):
            t = f / FPS
            enc.stdin.write(finish(RENDER[idx](t, dur), idx, t, dur, frame_no).tobytes())
            frame_no += 1
        print(f"scène {idx + 1}/{len(SCENES)} rendue")
    enc.stdin.close()
    if enc.wait() != 0:
        sys.exit("échec de l'encodage vidéo")

    inputs, graph = build_audio_args()
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", silent, *inputs, "-filter_complex", graph,
         "-map", "0:v", "-map", "[aout]", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k",
         "-t", str(total), "-movflags", "+faststart", OUT_PATH],
        check=True)
    shutil.rmtree(tmpdir, ignore_errors=True)
    print(f"OK -> {OUT_PATH} ({total} s, {frame_no} images)")


if __name__ == "__main__":
    main()
