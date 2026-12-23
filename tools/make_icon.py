"""Regenerate assets/app.ico (requires Pillow; a build-time tool only)."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter

BASE = Path(__file__).resolve().parents[1]
OUT = BASE / "assets" / "app.ico"
S = 1024


def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(len(a)))


def main():
    OUT.parent.mkdir(parents=True, exist_ok=True)
    bg = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    px = bg.load()
    for y in range(S):
        for x in range(S):
            t = (x + y) / (2 * S)
            base = lerp((13, 35, 50), (6, 17, 27), t)
            glow = max(0.0, 1 - (((x - 330) ** 2 + (y - 300) ** 2) ** 0.5) / 760)
            c = lerp(base, (26, 108, 102), glow * 0.55)
            px[x, y] = (*c, 255)
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle((64, 64, S - 64, S - 64), radius=210, fill=255)
    bg.putalpha(mask)
    d = ImageDraw.Draw(bg)

    # soft radial highlight + border
    overlay = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    od.ellipse((-220, -360, 760, 650), fill=(65, 230, 185, 44))
    overlay = overlay.filter(ImageFilter.GaussianBlur(130))
    bg.alpha_composite(Image.composite(overlay, Image.new("RGBA", (S, S)), mask))
    d = ImageDraw.Draw(bg)
    d.rounded_rectangle((70, 70, S - 70, S - 70), radius=205, outline=(66, 122, 134, 170), width=7)

    # battery body
    teal = (62, 230, 176)
    pale = (175, 255, 228)
    d.rounded_rectangle((177, 296, 812, 735), radius=102, fill=(14, 41, 55, 250), outline=teal, width=26)
    d.rounded_rectangle((837, 430, 918, 602), radius=30, fill=teal)
    # cells inside
    for i, x in enumerate((230, 420, 610)):
        c1 = lerp((29, 156, 142), (77, 197, 232), i / 2)
        c2 = lerp((60, 222, 173), (128, 237, 250), i / 2)
        d.rounded_rectangle((x, 352, x + 156, 679), radius=24, fill=(*c1, 255))
        d.rounded_rectangle((x + 14, 366, x + 142, 436), radius=16, fill=(*c2, 160))
    # lightning bolt
    bolt = [(548, 211), (318, 544), (480, 544), (410, 822), (704, 444), (536, 444), (604, 211)]
    # soft glow shadow
    glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(glow).polygon(bolt, fill=(140, 255, 226, 130))
    glow = glow.filter(ImageFilter.GaussianBlur(30))
    bg.alpha_composite(glow)
    d = ImageDraw.Draw(bg)
    d.polygon(bolt, fill=(246, 255, 252, 255))
    d.line(bolt + [bolt[0]], fill=(235, 255, 247, 255), width=4, joint="curve")

    bg.save(OUT, format="ICO", sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)])
    # PNG for readme / docs
    bg.resize((512, 512), Image.Resampling.LANCZOS).save(BASE / "assets" / "icon.png")
    print(OUT)


if __name__ == "__main__":
    main()
