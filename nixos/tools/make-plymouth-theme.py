#!/usr/bin/env python3
"""Draws the Nova OS boot splash (Plymouth) pictures into files/plymouth/nova-os, and a preview
of its animation into files/plymouth/preview.gif.

The splash: the Nova OS G on the boot menu's star background, a violet halo that breathes, a
light that circles the G, "Nova OS" under it with what is happening (Starting, Shutting down,
Restarting), and a violet-to-blue progress bar. nova-os.script draws it; the preview below
follows the same steps and numbers. Run again after a change: python3 tools/make-plymouth-theme.py
"""
import math
import os
import random

from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "files", "plymouth", "nova-os")
LOGO = os.path.join(OUT, "logo-large.png")          # the Nova OS G, kept as it was
BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
REGULAR = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"

W, H = 1920, 1200
BG = (6, 6, 11)
ACCENT_A, ACCENT_B = (124, 92, 255), (63, 169, 255)
DIM = (150, 150, 168)


def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def background():
    w, h = W // 2, H // 2
    img = Image.new("RGB", (w, h), BG)
    px = img.load()
    glows = [((w * 0.5, h * 0.42), 420, (48, 30, 118)), ((w * 0.88, h * 1.0), 420, (10, 42, 96)),
             ((w * 0.06, h * 0.04), 260, (26, 14, 62))]
    for y in range(h):
        for x in range(w):
            r, g, b = BG
            for (cx, cy), rad, col in glows:
                d = math.hypot(x - cx, y - cy) / rad
                if d < 1:
                    k = (1 - d) ** 2.2
                    r += col[0] * k; g += col[1] * k; b += col[2] * k
            px[x, y] = (min(int(r), 255), min(int(g), 255), min(int(b), 255))
    img = img.resize((W, H), Image.BICUBIC)
    d = ImageDraw.Draw(img)
    rnd = random.Random(11)
    for _ in range(380):
        x, y = rnd.randrange(W), rnd.randrange(H)
        if abs(x - W / 2) < 520 and 60 < y < 1110:
            continue                       # keep the middle calm behind the logo and text
        v = rnd.choice([40, 55, 70, 90, 120])
        d.point((x, y), fill=(v, v, v + 20))
    for _ in range(26):
        x, y = rnd.randrange(W), rnd.randrange(H)
        if abs(x - W / 2) < 520 and 60 < y < 1110:
            continue
        d.ellipse((x - 1, y - 1, x + 1, y + 1), fill=(205, 205, 240))
    return img


def halo():
    s = 600
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    ImageDraw.Draw(img).ellipse((120, 120, s - 120, s - 120), fill=ACCENT_A + (255,))
    return img.filter(ImageFilter.GaussianBlur(70))


def ring():
    s = 800
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    ImageDraw.Draw(img).ellipse((6, 6, s - 6, s - 6), outline=(150, 140, 255, 70), width=3)
    return img


def dot():
    s = 64
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    glow = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse((8, 8, s - 8, s - 8), fill=(140, 190, 255, 200))
    img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(8)))
    ImageDraw.Draw(img).ellipse((24, 24, s - 24, s - 24), fill=(255, 255, 255, 255))
    return img


def comet():
    """A 270-degree arc that brightens towards its head; the script turns it round the G."""
    s, wdt = 800, 14
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    glow = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    gd, d = ImageDraw.Draw(glow), ImageDraw.Draw(img)
    steps = 270
    for k in range(steps):
        f = k / steps
        col = lerp(ACCENT_A, ACCENT_B, f)
        a0, a1 = -90 - 270 + k, -90 - 270 + k + 1.5
        gd.arc((20, 20, s - 20, s - 20), a0, a1, fill=col + (int(200 * f ** 1.2),), width=wdt * 3)
        d.arc((20, 20, s - 20, s - 20), a0, a1, fill=lerp(col, (255, 255, 255), f) + (int(255 * f ** 0.9),), width=wdt)
    out = glow.filter(ImageFilter.GaussianBlur(12))
    out.alpha_composite(img)
    # The head: a bright point at the top.
    head = dot()
    out.alpha_composite(head, (s // 2 - 32, 20 - 32 + wdt // 2))
    return out


def star():
    s = 24
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    ImageDraw.Draw(img).ellipse((4, 4, s - 4, s - 4), fill=(200, 210, 255, 160))
    img = img.filter(ImageFilter.GaussianBlur(3))
    ImageDraw.Draw(img).ellipse((10, 10, s - 10, s - 10), fill=(255, 255, 255, 255))
    return img


def text(words, font, size, colour):
    f = ImageFont.truetype(font, size)
    box = ImageDraw.Draw(Image.new("RGBA", (1, 1))).textbbox((0, 0), words, font=f)
    img = Image.new("RGBA", (box[2] + 8, box[3] + 12), (0, 0, 0, 0))
    ImageDraw.Draw(img).text((4, 2), words, font=f, fill=colour + (255,))
    return img


def bar(w, h, colours):
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    grad = Image.new("RGBA", (w, h))
    gp = grad.load()
    for x in range(w):
        c = lerp(colours[0], colours[1], x / max(w - 1, 1))
        for y in range(h):
            gp[x, y] = c + (255,)
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), h // 2, fill=255)
    img.paste(grad, (0, 0), mask)
    return img


def main():
    background().save(os.path.join(OUT, "background.png"), optimize=True)
    halo().save(os.path.join(OUT, "halo.png"))
    ring().save(os.path.join(OUT, "ring.png"))
    dot().save(os.path.join(OUT, "dot.png"))
    comet().save(os.path.join(OUT, "comet.png"))
    star().save(os.path.join(OUT, "star.png"))
    text("Nova OS", BOLD, 130, (255, 255, 255)).save(os.path.join(OUT, "wordmark.png"))
    for mode, words in (("boot", "Starting"), ("shutdown", "Shutting down"), ("reboot", "Restarting"),
                        ("updates", "Updating")):
        text(words, REGULAR, 50, DIM).save(os.path.join(OUT, f"mode-{mode}.png"))
    bar(600, 14, ((40, 40, 56), (40, 40, 56))).save(os.path.join(OUT, "track.png"))
    bar(600, 14, (ACCENT_A, ACCENT_B)).save(os.path.join(OUT, "fill.png"))
    preview()


# Twinkling stars, as fractions of the screen, with speed and phase; the script has the same list.
STARS = [(0.08, 0.18, 0.031, 0.0), (0.17, 0.72, 0.043, 1.3), (0.27, 0.12, 0.027, 2.1), (0.12, 0.45, 0.05, 0.7),
         (0.86, 0.15, 0.037, 2.9), (0.92, 0.52, 0.029, 1.1), (0.78, 0.78, 0.045, 0.4), (0.70, 0.08, 0.033, 2.4),
         (0.05, 0.88, 0.039, 1.8), (0.95, 0.90, 0.026, 0.9), (0.33, 0.92, 0.041, 2.6), (0.64, 0.94, 0.035, 1.5)]


def frame(t, progress, assets):
    """One frame, as nova-os.script lays it out on a 1920x1200 screen (all sizes from h)."""
    w, h = 960, 600                     # the preview is half size
    img = assets["bg"].copy()
    size = int(h * 0.36)
    cx, cy = w // 2, int(h * 0.37)
    # Halo: 1.9 times the logo, breathing between 25% and 65%.
    hs = int(size * 1.9)
    halo_op = 0.40 + 0.30 * math.cos(t * 0.025)     # with the G
    hl = assets["halo"].resize((hs, hs))
    hl.putalpha(hl.getchannel("A").point(lambda v: int(v * halo_op)))
    img.alpha_composite(hl, (cx - hs // 2, cy - hs // 2))
    # Ring and the light going round it, with a fading tail.
    rs = int(size * 1.5)
    img.alpha_composite(assets["ring"].resize((rs, rs)), (cx - rs // 2, cy - rs // 2))
    cs = int(rs * 1.02)
    cm = assets["comet"].resize((cs, cs)).rotate(-math.degrees(t * 0.06), resample=Image.BICUBIC)
    img.alpha_composite(cm, (cx - cs // 2, cy - cs // 2))
    # Twinkling stars: fixed places, each with its own speed.
    ss = max(int(h * 0.02), 6)
    for sx, sy, sp, ph in STARS:
        op = 0.15 + 0.85 * abs(math.sin(t * sp + ph))
        st = assets["star"].resize((ss, ss))
        st.putalpha(st.getchannel("A").point(lambda v, op=op: int(v * op)))
        img.alpha_composite(st, (int(sx * w), int(sy * h)))
    # The G fades in over the first 40 frames, then slowly goes light and dark (5 seconds a round).
    lg = assets["logo"].resize((size, size))
    fade = min(t / 40, 1.0) * (0.675 + 0.325 * math.cos(t * 0.025))
    lg.putalpha(lg.getchannel("A").point(lambda v: int(v * fade)))
    img.alpha_composite(lg, (cx - size // 2, cy - size // 2))
    # "Nova OS" and the mode under it.
    wm = assets["word"]
    wm = wm.resize((int(wm.width * h / 1200), int(wm.height * h / 1200)))
    wy = cy + int(size * 0.75) + int(h * 0.02)
    img.alpha_composite(wm, (cx - wm.width // 2, wy))
    md = assets["mode"]
    md = md.resize((int(md.width * h / 1200), int(md.height * h / 1200)))
    img.alpha_composite(md, (cx - md.width // 2, wy + wm.height + int(h * 0.01)))
    # Progress bar.
    bw, bh = int(w * 0.22), max(int(h * 0.0117), 4)
    bx, by = cx - bw // 2, int(h * 0.89)
    img.alpha_composite(assets["track"].resize((bw, bh)), (bx, by))
    fw = max(int(bw * progress), bh)
    img.alpha_composite(assets["fill"].resize((fw, bh)), (bx, by))
    ks = bh * 4
    img.alpha_composite(assets["dot"].resize((ks, ks)), (bx + fw - ks // 2, by + bh // 2 - ks // 2))
    return img.convert("RGB")


def preview():
    assets = {
        "bg": Image.open(os.path.join(OUT, "background.png")).convert("RGBA").resize((960, 600)),
        "halo": Image.open(os.path.join(OUT, "halo.png")), "ring": Image.open(os.path.join(OUT, "ring.png")),
        "dot": Image.open(os.path.join(OUT, "dot.png")), "comet": Image.open(os.path.join(OUT, "comet.png")),
        "star": Image.open(os.path.join(OUT, "star.png")), "logo": Image.open(LOGO).convert("RGBA"),
        "word": Image.open(os.path.join(OUT, "wordmark.png")), "mode": Image.open(os.path.join(OUT, "mode-boot.png")),
        "track": Image.open(os.path.join(OUT, "track.png")), "fill": Image.open(os.path.join(OUT, "fill.png")),
    }
    frames, shown = [], 0.0
    for t in range(0, 210, 3):
        target = min(t / 200, 1.0)
        shown += (target - shown) * 0.16
        frames.append(frame(t, shown, assets))
    gif = os.path.join(HERE, "..", "files", "plymouth", "preview.gif")
    small = [f.resize((640, 400), Image.LANCZOS).quantize(256, method=Image.Quantize.MEDIANCUT) for f in frames]
    small[0].save(gif, save_all=True, append_images=small[1:], duration=40, loop=0, optimize=True)
    frames[54].save(os.path.join(HERE, "..", "files", "plymouth", "preview.png"))


if __name__ == "__main__":
    main()
