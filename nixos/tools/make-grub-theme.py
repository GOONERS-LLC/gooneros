#!/usr/bin/env python3
"""Draws the Nova OS boot menu theme (drawn at 4K, saved for 1920x1200) into files/grub/nova-os, plus files/grub/preview*.png.

The menu shows one entry at a time, large: its icon is the logo and its name sits beside it in
big letters. Up and Down switch entries, so the logo changes with them (Nova OS, Windows, the
older versions, an old version). Run again after a change: python3 tools/make-grub-theme.py
Needs Pillow and DejaVu Sans. GRUB draws the text with fonts built in modules/look.nix.
"""
import math
import os
import random

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "files", "grub", "nova-os")
LOGO = os.path.join(HERE, "..", "files", "plymouth", "nova-os", "logo-large.png")
BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
REGULAR = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"

W, H = 3840, 2400                       # 4K at the laptop's 16:10
BG = (6, 6, 11)
ACCENT_A, ACCENT_B = (124, 92, 255), (63, 169, 255)
TEXT, DIM = (215, 215, 224), (150, 150, 168)   # 14.9:1 and 7.6:1 on the background

# Layout shared with theme.txt (pixels at 3840x2400; theme.txt uses the same as percentages).
ICON = 1000
ITEM_H = 1300                  # the panel image has a 40-pixel glow inside this height
GLOW = 40
PAD = 90                      # item_padding: room for the glow, then the icon
MENU = dict(left=160, top=520, width=3520, height=1340)   # room for one entry only
UP_Y, DOWN_Y = 440, 1900      # the arrows above and below the entry
KEYS_Y = 2140                 # the key hints
NAME_SIZE, SMALL_SIZE = 260, 60


def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def background():
    # Drawn at half size and scaled up: the glows are soft, so nothing is lost.
    w, h = W // 2, H // 2
    img = Image.new("RGB", (w, h), BG)
    px = img.load()
    glows = [((w * 0.36, h * 0.40), 760, (58, 36, 138)), ((w * 0.85, h * 0.98), 820, (12, 50, 110)),
             ((w * 0.08, h * 0.05), 520, (30, 16, 70))]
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
    draw = ImageDraw.Draw(img)
    rnd = random.Random(7)

    def clear(x, y):  # no stars behind the brand, heading, arrows, entry, hints or countdown
        return (MENU["left"] - 80 <= x <= MENU["left"] + MENU["width"] + 80 and
                340 <= y <= 2300) or (x < 1000 and y < 360)

    for _ in range(900):
        x, y = rnd.randrange(W), rnd.randrange(H)
        if not clear(x, y):
            v = rnd.choice([40, 55, 70, 90, 120])
            draw.ellipse((x - 1, y - 1, x + 1, y + 1), fill=(v, v, v + 20))
    for _ in range(60):
        x, y = rnd.randrange(W), rnd.randrange(H)
        if not clear(x, y):
            draw.ellipse((x - 3, y - 3, x + 3, y + 3), fill=(205, 205, 240))
    img = img.convert("RGBA")
    # Top left: the G and "Nova OS", small.
    img.alpha_composite(logo(220), (140, 110))
    draw = ImageDraw.Draw(img)
    draw.text((400, 148), "Nova OS", font=ImageFont.truetype(BOLD, 120), fill=(255, 255, 255))
    # Arrows above and below the entry: Up and Down switch it.
    img.alpha_composite(chevron(True, ACCENT_A), ((W - 260) // 2, UP_Y - 70))
    img.alpha_composite(chevron(False, ACCENT_B), ((W - 260) // 2, DOWN_Y - 30))
    # Key hints as key caps.
    keycaps(img, [("\u25b2 \u25bc", "switch"), ("Enter", "start"), ("E", "edit"), ("C", "command line")], KEYS_Y)
    return img.convert("RGB")


def chevron(up, colour):
    """An arrow head 260 wide with a soft glow of its colour."""
    w, h = 260, 140
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    y1, y2 = (100, 40) if up else (40, 100)
    pts = [(50, y1), (130, y2), (210, y1)]
    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(glow).line(pts, fill=colour + (200,), width=30, joint="curve")
    img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(16)))
    d = ImageDraw.Draw(img)
    d.line(pts, fill=(235, 235, 255, 255), width=14, joint="curve")
    for x, y in (pts[0], pts[2]):
        d.ellipse((x - 7, y - 7, x + 7, y + 7), fill=(235, 235, 255, 255))
    d.ellipse((pts[1][0] - 7, pts[1][1] - 7, pts[1][0] + 7, pts[1][1] + 7), fill=(235, 235, 255, 255))
    return img


def keycaps(img, keys, y):
    d = ImageDraw.Draw(img)
    kf, lf = ImageFont.truetype(BOLD, 56), ImageFont.truetype(REGULAR, 60)
    parts = []
    for key, label in keys:
        kw = int(d.textlength(key, font=kf)) + 60
        parts.append((key, label, kw, int(d.textlength(label, font=lf))))
    gap, inner = 110, 28
    total = sum(kw + inner + lw for _, _, kw, lw in parts) + gap * (len(parts) - 1)
    x = (W - total) // 2
    for key, label, kw, lw in parts:
        d.rounded_rectangle((x, y, x + kw, y + 104), 20, fill=(24, 22, 40), outline=(90, 84, 140), width=4)
        d.line((x + 18, y + 100, x + kw - 18, y + 100), fill=(60, 56, 96), width=4)
        d.text((x + 30, y + 16), key, font=kf, fill=(235, 235, 245))
        d.text((x + kw + inner, y + 14), label, font=lf, fill=DIM)
        x += kw + inner + lw + gap


def glow_behind(icon, colour):
    """The icon on a soft halo of its own colour."""
    size = ICON
    base = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    halo = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(halo).ellipse((40, 40, size - 40, size - 40), fill=colour + (110,))
    halo = halo.filter(ImageFilter.GaussianBlur(50))
    base.alpha_composite(halo)
    inner = icon.resize((int(size * 0.9), int(size * 0.9)), Image.LANCZOS)
    base.alpha_composite(inner, ((size - inner.width) // 2, (size - inner.height) // 2))
    return base


def logo(size=640):
    return Image.open(LOGO).convert("RGBA").resize((size, size), Image.LANCZOS)


def icon_windows():
    s = 640
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    gap, tile = 36, (s - 36 - 80) // 2
    for i in range(2):
        for j in range(2):
            x, y = 40 + i * (tile + gap), 40 + j * (tile + gap)
            d.rounded_rectangle((x, y, x + tile, y + tile), 28, fill=(80, 170, 255))
    return img


def icon_older():  # the list of older versions: the logo stacked three deep
    s = 640
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    lg = logo(420)
    for k, a in enumerate((0.35, 0.6, 1.0)):
        layer = lg.copy()
        layer.putalpha(layer.getchannel("A").point(lambda v, a=a: int(v * a)))
        img.alpha_composite(layer, (40 + k * 60, 40 + k * 60))
    return img


def icon_old():  # one old version: the logo in amber, with a clock
    lg = logo()
    amber = Image.new("RGBA", lg.size, (255, 186, 90, 255))
    amber.putalpha(lg.getchannel("A"))
    d = ImageDraw.Draw(amber)
    cx, cy, r = 480, 480, 140
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(20, 16, 10, 255), outline=(255, 186, 90, 255), width=22)
    d.line((cx, cy, cx, cy - 90), fill=(255, 186, 90, 255), width=22)
    d.line((cx, cy, cx + 70, cy + 30), fill=(255, 186, 90, 255), width=22)
    return amber


def icon_gear():
    s = 640
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    c, R = s / 2, 210
    for k in range(8):
        a = k * math.pi / 4
        x, y = c + math.cos(a) * R, c + math.sin(a) * R
        d.ellipse((x - 70, y - 70, x + 70, y + 70), fill=(200, 200, 215))
    d.ellipse((c - R, c - R, c + R, c + R), fill=(200, 200, 215))
    d.ellipse((c - 90, c - 90, c + 90, c + 90), fill=(0, 0, 0, 0))
    return img


def pill(w, h, colours, radius, outline=None, alpha=255):
    grad = Image.new("RGBA", (w, h))
    gp = grad.load()
    for x in range(w):
        c = lerp(colours[0], colours[1], x / max(w - 1, 1))
        for y in range(h):
            gp[x, y] = c + (alpha,)
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), radius, fill=255)
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    out.paste(grad, (0, 0), mask)
    if outline:
        ImageDraw.Draw(out).rounded_rectangle((2, 2, w - 3, h - 3), radius, outline=outline, width=6)
    return out


def nine_slice(img, prefix, r):
    w, h = img.size
    boxes = {"nw": (0, 0, r, r), "n": (r, 0, w - r, r), "ne": (w - r, 0, w, r),
             "w": (0, r, r, h - r), "c": (r, r, w - r, h - r), "e": (w - r, r, w, h - r),
             "sw": (0, h - r, r, h), "s": (r, h - r, w - r, h), "se": (w - r, h - r, w, h)}
    for name, box in boxes.items():
        img.crop(box).save(os.path.join(OUT, f"{prefix}_{name}.png"))


ICONS = {}


def main():
    os.makedirs(os.path.join(OUT, "icons"), exist_ok=True)
    for folder in (OUT, os.path.join(OUT, "icons")):
        for old in os.listdir(folder):
            if old.endswith(".png"):
                os.remove(os.path.join(folder, old))
    background().save(os.path.join(OUT, "background.png"), optimize=True)

    # The panel behind the entry: dark glass with a violet-to-blue edge.
    pw, ph = 400 - 2 * GLOW, ITEM_H - 2 * GLOW
    glass = pill(pw, ph, ((28, 22, 52), (12, 24, 50)), 60, alpha=220)
    # A lighter top half, like glass catching light.
    sheen = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sheen)
    for yy in range(8, ph // 2):              # fades out towards the middle
        sd.line((8, yy, pw - 9, yy), fill=(255, 255, 255, int(16 * (1 - yy / (ph / 2)))))
    smask = Image.new("L", (pw, ph), 0)
    ImageDraw.Draw(smask).rounded_rectangle((0, 0, pw - 1, ph - 1), 60, fill=255)
    sheen.putalpha(Image.composite(sheen.getchannel("A"), Image.new("L", (pw, ph), 0), smask))
    glass.alpha_composite(sheen)
    edge = pill(pw, ph, (ACCENT_A, ACCENT_B), 60)
    mask = Image.new("L", (pw, ph), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, pw - 1, ph - 1), 60, outline=255, width=8)
    glass.paste(edge, (0, 0), mask)
    panel = Image.new("RGBA", (400, ITEM_H), (0, 0, 0, 0))
    halo = Image.new("RGBA", (400, ITEM_H), (0, 0, 0, 0))
    ImageDraw.Draw(halo).rounded_rectangle((GLOW, GLOW, 399 - GLOW, ITEM_H - 1 - GLOW), 60,
                                           outline=(110, 110, 255, 150), width=22)
    panel.alpha_composite(halo.filter(ImageFilter.GaussianBlur(14)))
    panel.alpha_composite(glass, (GLOW, GLOW))
    nine_slice(panel, "select", 110)
    nine_slice(pill(120, 32, ((40, 40, 56), (40, 40, 56)), 13), "track", 14)
    nine_slice(pill(120, 32, (ACCENT_A, ACCENT_B), 13), "fill", 14)

    ICONS.update({
        "nixos": glow_behind(logo(), (124, 92, 255)),
        "windows": glow_behind(icon_windows(), (63, 140, 255)),
        "submenu": glow_behind(icon_older(), (124, 92, 255)),
        "oldversion": glow_behind(icon_old(), (255, 170, 60)),
        "efi": glow_behind(icon_gear(), (120, 120, 150)),
    })
    ICONS["uefi"] = ICONS["efi"]
    for name, im in ICONS.items():
        im.save(os.path.join(OUT, "icons", f"{name}.png"), optimize=True)

    for f in os.listdir(os.path.join(HERE, "..", "files", "grub")):
        if f.startswith("preview"):
            os.remove(os.path.join(HERE, "..", "files", "grub", f))
    preview("nixos", "Nova OS", "preview.png")
    preview("windows", "Windows", "preview-windows.png")
    preview("submenu", "Older versions", "preview-older.png")
    preview("oldversion", "Old version 41", "preview-old.png")
    names = ["preview.png", "preview-windows.png", "preview-older.png", "preview-old.png"]
    grub = os.path.join(HERE, "..", "files", "grub")
    tiles = [Image.open(os.path.join(grub, n)).resize((1600, 1000)) for n in names]
    sheet = Image.new("RGB", (3200, 2000))
    for i, t in enumerate(tiles):
        sheet.paste(t, ((i % 2) * 1600, (i // 2) * 1000))
    sheet.save(os.path.join(grub, "preview-all.png"), optimize=True)

    # The laptop's panel is 1920x1200 and GRUB cannot go above it, so the theme's pictures are
    # drawn at 4K (sharp previews) and saved at half size; theme.txt uses half the sizes too.
    for folder in (OUT, os.path.join(OUT, "icons")):
        for f in os.listdir(folder):
            if f.endswith(".png"):
                path = os.path.join(folder, f)
                im = Image.open(path)
                im.resize((max(im.width // 2, 1), max(im.height // 2, 1)), Image.LANCZOS).save(path, optimize=True)


def preview(cls, name, filename):
    img = Image.open(os.path.join(OUT, "background.png")).convert("RGBA")
    d = ImageDraw.Draw(img)
    x, y = MENU["left"], MENU["top"]
    # GRUB stretches the panel's middle pieces to the entry's size.
    r, w = 110, MENU["width"]
    parts = {n: Image.open(os.path.join(OUT, f"select_{n}.png")) for n in
             ("nw", "n", "ne", "w", "c", "e", "sw", "s", "se")}
    sel = Image.new("RGBA", (w, ITEM_H), (0, 0, 0, 0))
    for n, pos, size in (("nw", (0, 0), None), ("ne", (w - r, 0), None), ("sw", (0, ITEM_H - r), None),
                         ("se", (w - r, ITEM_H - r), None), ("n", (r, 0), (w - 2 * r, r)),
                         ("s", (r, ITEM_H - r), (w - 2 * r, r)), ("w", (0, r), (r, ITEM_H - 2 * r)),
                         ("e", (w - r, r), (r, ITEM_H - 2 * r)), ("c", (r, r), (w - 2 * r, ITEM_H - 2 * r))):
        piece = parts[n].resize(size) if size else parts[n]
        sel.alpha_composite(piece, pos)
    img.alpha_composite(sel, (x, y))
    img.alpha_composite(ICONS[cls], (x + PAD, y + (ITEM_H - ICON) // 2))
    f = ImageFont.truetype(BOLD, NAME_SIZE)
    d.text((x + PAD + ICON + 60, y + (ITEM_H - NAME_SIZE * 1.2) / 2), name, font=f, fill=(255, 255, 255))
    img.convert("RGB").save(os.path.join(HERE, "..", "files", "grub", filename), optimize=True)


if __name__ == "__main__":
    main()
