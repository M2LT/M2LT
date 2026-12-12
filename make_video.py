#!/usr/bin/env python3
"""The Watcher — courte vidéo d'horreur verticale (540x960, 24 fps, ~45 s).

Tout est dessiné en code avec Pillow, puis encodé en H.264 avec ffmpeg.
Voix off optionnelle : audio/scene1.mp3 ... audio/scene7.mp3 (chaque fichier
présent est calé sur la durée de sa scène ; les scènes sans fichier sont muettes).

Usage : python3 make_video.py
Sortie : output/the-watcher-horror.mp4
"""
import math
import os
import shutil
import subprocess
import sys
import tempfile

from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageOps

W, H, FPS = 540, 960, 24
ROOT = os.path.dirname(os.path.abspath(__file__))
AUDIO_DIR = os.path.join(ROOT, "audio")
OUT_PATH = os.path.join(ROOT, "output", "the-watcher-horror.mp4")

# (durée en s, légende, point visé par le zoom caméra, zoom final)
SCENES = [
    (5, "CHAQUE MATIN", (200, 470), 1.12),
    (7, "LA PREMIÈRE FOIS", (300, 520), 1.10),
    (7, "LA PORTE ÉTAIT FERMÉE", (190, 330), 1.22),
    (8, "IL REGARDE LE LIT", (195, 300), 1.28),
    (8, "RIEN SUR LA VIDÉO", (300, 500), 1.10),
    (7, "JE NE LA PRENDS PAS", (270, 470), 1.25),
    (3, "ET TOI, TU DORS AVEC LA PORTE FERMÉE\u00a0?", (270, 480), 1.05),
]

# ---------------------------------------------------------------- palette
K = (0, 0, 0)
OUT = 5
SKIN = (214, 172, 146)
HAIR = (88, 54, 36)
PJ = (58, 98, 190)
PJ_LIGHT = (98, 140, 225)
WALL = (30, 34, 62)
FLOOR = (21, 21, 36)
WOOD = (72, 46, 40)
SHEET = (128, 132, 160)
BLANKET = (92, 62, 112)
YELLOW = (255, 221, 0)

# ---------------------------------------------------------------- polices
FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONT_REG = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FONT_MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"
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


def thick_line(d, pts, color, w):
    """Trait épais avec contour noir (bras, pieds de trépied...)."""
    d.line(pts, fill=K, width=w + 10, joint="curve")
    for p in (pts[0], pts[-1]):
        r = (w + 10) / 2
        d.ellipse((p[0] - r, p[1] - r, p[0] + r, p[1] + r), fill=K)
    d.line(pts, fill=color, width=w, joint="curve")
    for p in (pts[0], pts[-1]):
        r = w / 2
        d.ellipse((p[0] - r, p[1] - r, p[0] + r, p[1] + r), fill=color)


def radial_glow(size, color, strength=1.0):
    """Halo lumineux circulaire (RGB) à ajouter à l'image."""
    g = Image.radial_gradient("L").resize((size, size))
    g = ImageOps.invert(g).point(lambda v: int(clamp((v - 128) / 127) ** 1.6 * 255 * strength))
    return Image.merge("RGB", [g.point(lambda v, c=c: v * c // 255) for c in color])


def add_glow(img, center, size, color, strength=1.0):
    glow = radial_glow(size, color, strength)
    layer = Image.new("RGB", img.size, K)
    layer.paste(glow, (int(center[0] - size / 2), int(center[1] - size / 2)))
    return ImageChops.add(img, layer)


def overlay_poly(img, pts, color, alpha):
    """Polygone semi-transparent (rayons de lune, etc.)."""
    mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(mask).polygon(pts, fill=int(alpha * 255))
    img.paste(Image.new("RGB", img.size, color), (0, 0), mask)


# ---------------------------------------------------------------- Léa
def face(d, cx, cy, r, expr):
    ex, ey = r * 0.36, cy + r * 0.12
    if expr == "sleep":
        for s in (-1, 1):
            x = cx + s * ex
            d.arc((x - r * 0.2, ey - r * 0.2, x + r * 0.2, ey + r * 0.12), 20, 160, fill=K, width=4)
        d.line((cx - r * 0.12, cy + r * 0.55, cx + r * 0.12, cy + r * 0.55), fill=K, width=3)
    elif expr == "neutral":
        for s in (-1, 1):
            x = cx + s * ex
            d.ellipse((x - r * 0.08, ey - r * 0.11, x + r * 0.08, ey + r * 0.11), fill=K)
        d.arc((cx - r * 0.2, cy + r * 0.38, cx + r * 0.2, cy + r * 0.6), 20, 160, fill=K, width=4)
    elif expr in ("surprise", "fear", "stare"):
        er = r * (0.2 if expr != "stare" else 0.23)
        for s in (-1, 1):
            x = cx + s * ex
            d.ellipse((x - er, ey - er * 1.15, x + er, ey + er * 1.15), fill=(245, 245, 240), outline=K, width=3)
            pr = er * (0.32 if expr != "stare" else 0.22)
            d.ellipse((x - pr, ey - pr, x + pr, ey + pr), fill=K)
            # sourcils
            by = ey - er * 1.15 - r * 0.12
            if expr == "fear":
                d.line((x - er, by + s * -r * 0.02 + r * 0.06 * (s > 0), x + er, by + r * 0.06 * (s < 0)), fill=K, width=4)
            elif expr == "surprise":
                d.arc((x - er, by - r * 0.08, x + er, by + r * 0.1), 200, 340, fill=K, width=4)
        if expr == "stare":
            d.line((cx - r * 0.15, cy + r * 0.55, cx + r * 0.15, cy + r * 0.55), fill=K, width=4)
        else:
            mh = r * (0.13 if expr == "surprise" else 0.2)
            d.ellipse((cx - r * 0.1, cy + r * 0.5 - mh, cx + r * 0.1, cy + r * 0.5 + mh), fill=(60, 20, 25), outline=K, width=3)


def lea_head(d, cx, cy, r, expr, bun=True):
    if bun:
        br = r * 0.42
        bx, by = cx + r * 0.1, cy - r * 1.12
        d.ellipse((bx - br, by - br, bx + br, by + br), fill=HAIR, outline=K, width=OUT)
        d.rounded_rectangle((bx - br * 0.7, by + br * 0.6, bx + br * 0.7, by + br * 0.95), 4, fill=(190, 60, 80), outline=K, width=3)
    d.ellipse((cx - r * 1.05, cy - r * 1.02, cx + r * 1.05, cy + r * 0.75), fill=HAIR, outline=K, width=OUT)
    d.ellipse((cx - r * 0.88, cy - r * 0.72, cx + r * 0.88, cy + r * 0.95), fill=SKIN, outline=K, width=OUT)
    # frange
    d.chord((cx - r * 0.95, cy - r * 1.0, cx + r * 0.95, cy + r * 0.05), 180, 360, fill=HAIR, outline=K, width=4)
    d.polygon([(cx - r * 0.3, cy - r * 0.48), (cx - r * 0.05, cy - r * 0.48), (cx - r * 0.2, cy - r * 0.25)], fill=HAIR)
    # joues
    for s in (-1, 1):
        x = cx + s * r * 0.55
        d.ellipse((x - r * 0.14, cy + r * 0.32, x + r * 0.14, cy + r * 0.45), fill=(200, 140, 130))
    face(d, cx, cy, r, expr)


def lea_torso(d, cx, hip_y, top_y):
    poly(d, [(cx - 48, hip_y), (cx + 48, hip_y), (cx + 42, top_y + 12), (cx + 30, top_y), (cx - 30, top_y), (cx - 42, top_y + 12)], PJ)
    # rayures du pyjama
    for x in (cx - 24, cx, cx + 24):
        d.line((x, top_y + 14, x, hip_y - 4), fill=PJ_LIGHT, width=5)
    # col
    poly(d, [(cx - 22, top_y), (cx, top_y + 26), (cx + 22, top_y), (cx + 14, top_y - 4), (cx - 14, top_y - 4)], PJ_LIGHT, 4)
    for y in (top_y + 45, top_y + 80, top_y + 115):
        if y < hip_y - 8:
            d.ellipse((cx - 4, y - 4, cx + 4, y + 4), fill=(230, 230, 240), outline=K, width=2)


def lea(d, cx, hip_y, expr, arm_r=None, arm_l=None, legs=False, r=44):
    top_y = hip_y - 140
    if legs:
        for s in (-1, 1):
            x0 = cx + s * 24
            poly(d, [(x0 - 20, hip_y - 6), (x0 + 20, hip_y - 6), (x0 + 18, hip_y + 120), (x0 - 18, hip_y + 120)], PJ)
            d.ellipse((x0 - 22 + s * 6, hip_y + 112, x0 + 22 + s * 6, hip_y + 134), fill=SKIN, outline=K, width=OUT)
    if arm_l:
        thick_line(d, arm_l, PJ, 16)
        hx, hy = arm_l[-1]
        d.ellipse((hx - 11, hy - 11, hx + 11, hy + 11), fill=SKIN, outline=K, width=4)
    lea_torso(d, cx, hip_y, top_y)
    d.rectangle((cx - 10, top_y - 22, cx + 10, top_y + 4), fill=SKIN, outline=K, width=4)
    lea_head(d, cx, top_y - r * 0.95, r, expr)
    if arm_r:
        thick_line(d, arm_r, PJ, 16)
        hx, hy = arm_r[-1]
        d.ellipse((hx - 11, hy - 11, hx + 11, hy + 11), fill=SKIN, outline=K, width=4)


# ---------------------------------------------------------------- décors
def bedroom_front(d, img, dawn=False):
    d.rectangle((0, 0, W, 720), fill=WALL)
    for x in range(-40, W, 90):  # motif papier peint
        d.line((x, 0, x, 720), fill=(34, 38, 68), width=30)
    d.rectangle((0, 720, W, H), fill=FLOOR)
    d.line((0, 720, W, 720), fill=K, width=OUT)
    for y in (790, 880):
        d.line((0, y, W, y), fill=(28, 28, 46), width=3)
    # fenêtre
    sky = (70, 88, 135) if dawn else (16, 24, 58)
    d.rectangle((330, 160, 492, 372), fill=sky, outline=K, width=OUT)
    if not dawn:
        d.ellipse((420, 190, 466, 236), fill=(225, 225, 195), outline=K, width=3)
    else:
        d.rectangle((335, 300, 487, 367), fill=(110, 105, 140))
    d.line((411, 160, 411, 372), fill=K, width=OUT)
    d.line((330, 266, 492, 266), fill=K, width=OUT)
    d.rectangle((316, 150, 506, 164), fill=WOOD, outline=K, width=4)
    for x0, x1 in ((300, 345), (477, 522)):  # rideaux
        poly(d, [(x0, 160), (x1, 160), (x1 - 4, 400), (x0 + 8, 410)], (52, 42, 78), 4)
    # rayon de lumière
    overlay_poly(img, [(335, 372), (487, 372), (540, 860), (380, 860)], (150, 160, 210), 0.07 if not dawn else 0.1)


def bed_side(d, img):
    d.rounded_rectangle((38, 470, 96, 760), 10, fill=WOOD, outline=K, width=OUT)
    d.rounded_rectangle((466, 560, 504, 760), 8, fill=WOOD, outline=K, width=OUT)
    d.rectangle((90, 622, 474, 684), fill=SHEET, outline=K, width=OUT)
    d.rectangle((90, 684, 474, 720), fill=WOOD, outline=K, width=OUT)
    for x in (100, 450):
        d.rectangle((x, 720, x + 16, 755), fill=WOOD, outline=K, width=4)
    d.rounded_rectangle((96, 576, 190, 628), 20, fill=(150, 154, 182), outline=K, width=OUT)


def blanket_side(d, top=598, left=138):
    pts = [(left, top + 18), (left + 50, top - 6), (210, top - 4), (300, top + 2), (360, top - 10), (420, top - 2), (470, top + 8),
           (478, 696), (left, 696)]
    poly(d, pts, BLANKET)
    for x in range(left + 40, 470, 60):
        d.line((x, top + 20, x + 14, 690), fill=(110, 78, 132), width=4)


def phone(d, x, y, lit):
    d.rounded_rectangle((x, y, x + 34, y + 58), 7, fill=(25, 25, 30), outline=K, width=4)
    d.rounded_rectangle((x + 5, y + 7, x + 29, y + 50), 4, fill=(170, 230, 255) if lit else (35, 40, 55))


def notification(img, y, title, body, alpha=1.0):
    card = Image.new("RGBA", (W - 60, 104), (0, 0, 0, 0))
    cd = ImageDraw.Draw(card)
    cd.rounded_rectangle((0, 0, W - 61, 103), 22, fill=(232, 232, 238, 255), outline=(0, 0, 0, 255), width=4)
    cd.rounded_rectangle((16, 22, 74, 80), 14, fill=(40, 44, 70, 255), outline=(0, 0, 0, 255), width=3)
    cd.rounded_rectangle((28, 40, 62, 66), 5, fill=(230, 230, 240, 255))
    cd.ellipse((37, 45, 53, 61), fill=(40, 44, 70, 255))
    cd.rectangle((32, 36, 42, 41), fill=(230, 230, 240, 255))
    cd.text((90, 20), title, font=font(FONT_REG, 17), fill=(90, 90, 100, 255))
    cd.text((W - 180, 20), "maintenant", font=font(FONT_REG, 15), fill=(110, 110, 120, 255))
    cd.text((90, 48), body, font=font(FONT_BOLD, 21), fill=(20, 20, 25, 255))
    if alpha < 1:
        a = card.getchannel("A").point(lambda v: int(v * alpha))
        card.putalpha(a)
    img.paste(card, (30, int(y)), card)


# ---------------------------------------------------------------- vue plafond
def wall_top(x):
    return 0.2 * x


def wall_bot(x):
    return 470 - 0.3667 * x


def door_y(x, frac):
    """Hauteur sur le mur gauche (0 = sol, 1 = plafond)."""
    return wall_bot(x) - frac * (wall_bot(x) - wall_top(x))


def room_overhead(img, gap, figure=False, t=0.0):
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, W, H), fill=(26, 28, 44))
    poly(d, [(0, 0), (300, 60), (300, 360), (0, 470)], (46, 50, 80))          # mur gauche
    poly(d, [(300, 60), (540, 0), (540, 440), (300, 360)], (38, 42, 70))      # mur droit
    poly(d, [(0, 470), (300, 360), (540, 440), (540, H), (0, H)], (30, 30, 46))  # sol
    for i in range(1, 8):  # lames de parquet
        x = i * 90
        d.line((300 + (x - 300) * 0.08, 360 + i * 6, x - 220, H), fill=(36, 36, 54), width=3)
    # fenêtre (mur droit) + reflet au sol
    poly(d, [(400, 120), (500, 95), (500, 270), (400, 285)], (90, 100, 140))
    d.line((450, 108, 450, 278), fill=K, width=4)
    overlay_poly(img, [(330, 560), (470, 600), (540, 760), (380, 700)], (190, 200, 230), 0.16)

    # porte (mur gauche)
    x0, x1 = 120, 225
    frame = [(x0 - 8, door_y(x0 - 8, 0.8)), (x1 + 8, door_y(x1 + 8, 0.8)), (x1 + 8, wall_bot(x1 + 8)), (x0 - 8, wall_bot(x0 - 8))]
    poly(d, frame, (60, 50, 50))
    opening = [(x0, door_y(x0, 0.77)), (x1, door_y(x1, 0.77)), (x1, wall_bot(x1)), (x0, wall_bot(x0))]
    poly(d, opening, (8, 8, 12), 3)
    split = x1 - gap
    if gap > 0:
        corridor = (58, 60, 74) if figure else (14, 14, 20)
        gap_pts = [(split, door_y(split, 0.77)), (x1, door_y(x1, 0.77)), (x1, wall_bot(x1)), (split, wall_bot(split))]
        d.polygon(gap_pts, fill=corridor)
        if figure:
            mask = Image.new("L", img.size, 0)
            ImageDraw.Draw(mask).polygon(gap_pts, fill=255)
            fig = Image.new("L", img.size, 0)
            fd = ImageDraw.Draw(fig)
            top = door_y(196, 0.77)
            sway = math.sin(t * 1.3) * 1.5
            hx, hy = 186 + sway, top + 20
            fd.ellipse((hx - 15, hy - 18, hx + 15, hy + 16), fill=255)                 # tête penchée
            fd.line((hx + 6, hy + 10, 200, top + 52), fill=255, width=12)             # cou tordu
            fd.polygon([(184, top + 50), (222, top + 46), (220, wall_bot(220) - 60), (186, wall_bot(186) - 50)], fill=255)
            fd.line((214, top + 56, 228, top + 150, 222, wall_bot(222) - 28), fill=255, width=7)  # bras trop long
            fd.line((190, wall_bot(190) - 60, 192, wall_bot(192)), fill=255, width=12)
            fd.line((210, wall_bot(210) - 60, 212, wall_bot(212)), fill=255, width=12)
            sil = Image.new("RGB", img.size, (4, 4, 6))
            img.paste(sil, (0, 0), ImageChops.multiply(mask, fig))
            d = ImageDraw.Draw(img)
            for ex in (hx + 4, hx + 11):  # reflets des yeux, tournés vers le lit
                d.ellipse((ex - 2, hy + 1, ex + 2, hy + 4), fill=(210, 210, 200))
    door = [(x0, door_y(x0, 0.77)), (split, door_y(split, 0.77)), (split, wall_bot(split)), (x0, wall_bot(x0))]
    poly(d, door, (92, 70, 60), 4)
    kx = split - 12
    d.ellipse((kx - 5, door_y(kx, 0.38) - 5, kx + 5, door_y(kx, 0.38) + 5), fill=(170, 160, 120), outline=K, width=2)

    # commode
    poly(d, [(20, 520), (120, 485), (130, 560), (30, 605)], (70, 50, 46))
    poly(d, [(30, 605), (130, 560), (130, 610), (32, 660)], (52, 38, 36))

    # lit vu d'en haut
    A, B, C, Dd = (240, 430), (440, 470), (460, 800), (190, 760)
    poly(d, [(240, 430), (440, 470), (440, 400), (240, 355)], (74, 50, 44))   # tête de lit
    poly(d, [Dd, C, (460, 840), (190, 800)], (56, 40, 36))                    # pied du lit
    poly(d, [A, B, C, Dd], (130, 134, 160))                                    # drap
    poly(d, [(262, 448), (420, 482), (414, 528), (256, 494)], (165, 168, 190), 4)  # oreiller
    lea_head(d, 338, 492, 30, "sleep", bun=False)
    poly(d, [(222, 528), (446, 566), (462, 806), (186, 766)], BLANKET)
    d.ellipse((260, 560, 400, 720), fill=(104, 72, 126))
    for i in range(5):
        y = 590 + i * 45
        d.line((214 - i * 6, y - 20, 452 + i * 2, y + 22), fill=(110, 78, 132), width=4)
    thick_line(d, [(268, 556), (300, 560), (330, 548)], PJ, 12)  # bras posé sur la couverture
    d.ellipse((322, 540, 340, 558), fill=SKIN, outline=K, width=3)


def photo_grade(img, flash):
    g = ImageOps.grayscale(img)
    g = ImageOps.autocontrast(g, cutoff=1)
    out = ImageOps.colorize(g, black=(4, 9, 7), mid=(60, 84, 70), white=(190, 214, 190))
    if flash > 0:
        out = Image.blend(out, Image.new("RGB", out.size, (255, 255, 255)), flash)
    return out


def timestamp(img, text):
    d = ImageDraw.Draw(img)
    f = font(FONT_MONO, 26)
    d.text((W - 26, H - 40), text, font=f, fill=(255, 150, 40), anchor="rs", stroke_width=2, stroke_fill=(40, 10, 0))


# ---------------------------------------------------------------- scènes
def scene1(t, dur):
    img = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(img)
    bedroom_front(d, img, dawn=True)
    bed_side(d, img)
    awake = t > 1.3
    cx = 168
    arm = [(cx + 30, 515), (cx + 62, 578), (cx + 84, 528)]
    lea(d, cx, 640, "surprise" if awake else "sleep", arm_r=None)
    blanket_side(d)
    buzz = 0.6 < t < 1.6
    px = cx + 70 + (math.sin(t * 90) * 3 if buzz else 0)
    phone(d, px, 470, lit=t > 0.6)
    thick_line(d, arm, PJ, 16)
    d.ellipse((arm[-1][0] - 11, arm[-1][1] - 11, arm[-1][0] + 11, arm[-1][1] + 11), fill=SKIN, outline=K, width=4)
    if buzz:
        for s in (-1, 1):
            x = px + 17 + s * 34
            d.arc((x - 10, 480, x + 10, 520), 270 - 60 * s if s < 0 else -60, 270 + 60 if s < 0 else 60, fill=(230, 230, 240), width=3)
    if t > 0.6:
        img = add_glow(img, (px + 17, 500), 300, (90, 150, 200), 0.8)
    if t > 0.9:
        k = ease((t - 0.9) / 0.4)
        notification(img, lerp(-120, 70, k), "PHOTOS", "Nouvelle photo · 03:12")
    return img


def photo_scene(gap, figure):
    def render(t, dur):
        img = Image.new("RGB", (W, H))
        room_overhead(img, gap, figure, t)
        flash = clamp(1 - t / 0.35) * 0.9
        return photo_grade(img, flash)
    return render


def scene5(t, dur):
    img = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(img)
    bedroom_front(d, img)
    bed_side(d, img)
    # trépied + caméra
    cam_x, cam_y = 408, 440
    for dx in (-30, 0, 30):
        thick_line(d, [(cam_x + 30, cam_y + 40), (cam_x + 30 + dx, 750)], (60, 60, 70), 5)
    d.rounded_rectangle((cam_x, cam_y, cam_x + 72, cam_y + 44), 8, fill=(40, 40, 48), outline=K, width=OUT)
    d.ellipse((cam_x - 16, cam_y + 6, cam_x + 16, cam_y + 38), fill=(20, 20, 26), outline=K, width=OUT)
    d.ellipse((cam_x - 7, cam_y + 15, cam_x + 7, cam_y + 29), fill=(70, 90, 130))
    rec_on = (t > 2.0) and (int(t * 2) % 2 == 0)
    d.ellipse((cam_x + 54, cam_y + 8, cam_x + 64, cam_y + 18), fill=(255, 40, 40) if rec_on else (80, 20, 20), outline=K, width=2)
    if rec_on:
        img = add_glow(img, (cam_x + 59, cam_y + 13), 90, (200, 20, 20), 0.6)
        d = ImageDraw.Draw(img)

    if t < 4.0:
        cx = 300
        reach = ease(t / 1.2)
        hand = (lerp(cx + 50, cam_x + 50, reach), lerp(560, cam_y + 46, reach))
        lea(d, cx, 600, "neutral", legs=True,
            arm_r=[(cx + 32, 476), (lerp(cx + 60, cx + 75, reach), lerp(540, 490, reach)), hand],
            arm_l=[(cx - 32, 476), (cx - 52, 530), (cx - 46, 590)])
    else:
        lea_head(d, 146, 588, 36, "sleep")
        blanket_side(d, top=600, left=110)
        for i in range(3):
            ph = ((t - 4.0) * 0.6 + i / 3) % 1.0
            zx, zy = 200 + ph * 70 + i * 4, 540 - ph * 120
            d.text((zx, zy), "z", font=font(FONT_BOLD, int(22 + ph * 18)), fill=(220, 220, 240), stroke_width=3, stroke_fill=K)
        img = Image.blend(img, Image.new("RGB", img.size, K), 0.25)
        d = ImageDraw.Draw(img)
        if t > 5.6:
            k = ease((t - 5.6) / 0.5)
            y = lerp(-280, 60, k)
            panel = Image.new("RGB", (W - 80, 250), (12, 14, 16))
            pd = ImageDraw.Draw(panel)
            pd.rectangle((0, 0, W - 81, 249), outline=K, width=6)
            # mini-vue fixe de la chambre : rien ne bouge
            pd.rectangle((20, 50, W - 101, 230), fill=(34, 40, 38), outline=(90, 100, 95), width=2)
            pd.rectangle((60, 150, 300, 200), fill=(60, 68, 64))
            pd.rectangle((330, 70, 400, 200), fill=(24, 28, 26))
            pd.text((20, 14), "CAM 01", font=font(FONT_MONO, 20), fill=(220, 220, 220))
            if int(t * 2) % 2 == 0:
                pd.ellipse((W - 210, 18, W - 196, 32), fill=(255, 40, 40))
            pd.text((W - 190, 14), "REC 03:12", font=font(FONT_MONO, 20), fill=(220, 220, 220))
            pd.text((40, 205), "AUCUN MOUVEMENT", font=font(FONT_MONO, 18), fill=(120, 230, 140))
            img.paste(panel, (40, int(y)))
    return img


def scene6(t, dur):
    img = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, W, H), fill=(14, 14, 20))                       # couloir
    dx0, dy0, dx1, dy1 = 120, 170, 420, 900
    d.rectangle((dx0, dy0, dx1, dy1), fill=(40, 44, 74))                # chambre
    d.rectangle((dx0, 640, dx1, dy1), fill=(30, 30, 48))
    d.rectangle((300, 260, 390, 380), fill=(95, 105, 150), outline=K, width=4)  # fenêtre
    overlay_poly(img, [(300, 380), (390, 380), (420, 600), (250, 600)], (190, 200, 230), 0.12)
    # lit vu depuis le pied
    poly(d, [(150, 480), (390, 480), (390, 560), (150, 560)], (74, 50, 44))      # tête de lit
    poly(d, [(170, 520), (370, 520), (410, 760), (130, 760)], (130, 134, 160))  # matelas
    poly(d, [(200, 530), (340, 530), (345, 575), (195, 575)], (165, 168, 190), 4)
    lea_head(d, 270, 556, 34, "stare", bun=False)
    poly(d, [(165, 590), (375, 590), (412, 770), (128, 770)], BLANKET)
    poly(d, [(128, 770), (412, 770), (412, 820), (128, 820)], (56, 40, 36))
    # chambranle + porte entrouverte au premier plan
    d.rectangle((dx0 - 22, dy0 - 22, dx1 + 22, dy1), outline=(30, 26, 26), width=22)
    d.rectangle((dx0 - 34, dy0 - 34, dx1 + 34, dy1), outline=K, width=4)
    poly(d, [(dx0 - 10, dy0 - 10), (dx0 + 70, dy0 + 30), (dx0 + 70, dy1 + 40), (dx0 - 10, dy1 + 60)], (50, 40, 36))
    # doigts trop longs sur le chambranle
    for i in range(4):
        y = 470 + i * 20
        d.line((W, y + 10, dx1 + 30, y, dx1 + 12, y + 8), fill=(120, 120, 128), width=9, joint="curve")
        d.line((W, y + 10, dx1 + 30, y, dx1 + 12, y + 8), fill=(80, 80, 88), width=3)
    flash = clamp(1 - t / 0.35) * 0.9
    return photo_grade(img, flash)


def scene7(t, dur):
    img = Image.new("RGB", (W, H), K)
    if t > 0.3:
        k = ease((t - 0.3) / 0.35)
        notification(img, lerp(-120, 80, k), "PHOTOS", "Nouvelle photo · 03:12")
    return img


# horodatage des photos (dessiné après le zoom pour rester lisible)
STAMPS = {1: "12.11  03:12", 2: "13.11  03:12", 3: "14.11  03:12", 5: "17.11  03:12"}

RENDER = [
    scene1,
    photo_scene(0, False),
    photo_scene(16, False),
    photo_scene(48, True),
    scene5,
    scene6,
    scene7,
]


# ---------------------------------------------------------------- post-traitements
def make_vignette():
    g = Image.radial_gradient("L").resize((int(W * 1.25), int(H * 1.12)))
    g = g.crop(((g.width - W) // 2, (g.height - H) // 2, (g.width - W) // 2 + W, (g.height - H) // 2 + H))
    return g.point(lambda v: int(clamp((v - 70) / 150) ** 1.5 * 235))


VIGNETTE = make_vignette()
BLACK = Image.new("RGB", (W, H), K)
GRAIN = [Image.merge("RGB", [Image.effect_noise((W, H), 22)] * 3) for _ in range(8)]


def camera(img, t, dur, focus, zmax, shake=0.0):
    z = lerp(1.0, zmax, ease(t / dur) * 0.85 + 0.15 * t / dur)
    cw, ch = W / z, H / z
    fx = lerp(W / 2, focus[0], ease(t / dur))
    fy = lerp(H / 2, focus[1], ease(t / dur))
    if shake:
        fx += math.sin(t * 37.0) * shake
        fy += math.cos(t * 29.0) * shake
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
    size = int(54 * lerp(0.75, 1.0, k))
    f = font(FONT_BOLD, size)
    lines = wrap(text, f, W - 60)
    d = ImageDraw.Draw(img)
    lh = size * 1.18
    y = y_center - lh * len(lines) / 2
    for line in lines:
        d.text((W / 2, y + lh / 2), line, font=f, fill=YELLOW, anchor="mm", stroke_width=6, stroke_fill=K)
        y += lh


def finish(img, idx, t, dur, frame_no):
    focus, zmax = SCENES[idx][2], SCENES[idx][3]
    shake = 1.2 if idx in (3, 5) else 0.0
    img = camera(img, t, dur, focus, zmax, shake)
    if idx in STAMPS:
        timestamp(img, STAMPS[idx])
    img = ImageChops.add(img, GRAIN[frame_no % len(GRAIN)], 1.0, -128)
    img = Image.composite(BLACK, img, VIGNETTE)
    # fondu au noir court entre les scènes
    fade = min(clamp(t / 0.25), clamp((dur - t) / 0.2))
    if idx == 0:
        fade = min(fade, clamp(t / 0.6))
    if fade < 1:
        img = Image.blend(BLACK, img, fade)
    cap_y = 480 if idx == 6 else 730
    caption(img, SCENES[idx][1], t - 0.25, cap_y)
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
    """Entrées et filtre ffmpeg : une piste par scène, calée sur sa durée."""
    inputs, filters, labels = [], [], []
    n = 1  # l'entrée 0 est la vidéo
    for i, (dur, *_rest) in enumerate(SCENES, start=1):
        path = os.path.join(AUDIO_DIR, f"scene{i}.mp3")
        if os.path.isfile(path):
            inputs += ["-i", path]
            chain = "aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo"
            src_dur = probe_duration(path)
            if src_dur and src_dur > dur:
                chain += "," + atempo_chain(src_dur / dur)  # accélère pour tenir dans la scène
            print(f"  voix off scene{i}.mp3 ({src_dur or 0:.1f} s -> {dur} s)")
        else:
            inputs += ["-f", "lavfi", "-t", str(dur), "-i", "anullsrc=r=44100:cl=stereo"]
            chain = "aformat=sample_fmts=fltp:channel_layouts=stereo"
        filters.append(f"[{n}:a]{chain},apad,atrim=0:{dur},asetpts=PTS-STARTPTS[a{i}]")
        labels.append(f"[a{i}]")
        n += 1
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
         "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "24", "-maxrate", "3M", "-bufsize", "6M",
         "-pix_fmt", "yuv420p", "-r", str(FPS), silent],
        stdin=subprocess.PIPE)
    frame_no = 0
    for idx, (dur, *_rest) in enumerate(SCENES):
        for f in range(dur * FPS):
            t = f / FPS
            img = finish(RENDER[idx](t, dur), idx, t, dur, frame_no)
            enc.stdin.write(img.tobytes())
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
