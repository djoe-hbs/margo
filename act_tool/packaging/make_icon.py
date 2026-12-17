"""Draw the Margo app icon (navy tile, serif "M", highlighter stroke) as a multi-size .ico."""
import os
import sys

from PIL import Image, ImageDraw, ImageFont

OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "margo.ico")
S = 512


def font(size):
    for name in ("georgiab.ttf", "georgia.ttf", "cambriab.ttf", "timesbd.ttf"):
        try:
            return ImageFont.truetype(os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", name), size)
        except OSError:
            pass
    return ImageFont.load_default()


img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
# vertical navy gradient inside a rounded tile
grad = Image.new("RGBA", (S, S))
gd = ImageDraw.Draw(grad)
top, bot = (0x3c, 0x53, 0x9a), (0x19, 0x25, 0x5a)
for y in range(S):
    t = y / (S - 1)
    gd.line([(0, y), (S, y)], fill=tuple(round(a + (b - a) * t) for a, b in zip(top, bot)) + (255,))
mask = Image.new("L", (S, S), 0)
ImageDraw.Draw(mask).rounded_rectangle([16, 16, S - 16, S - 16], radius=118, fill=255)
img.paste(grad, (0, 0), mask)

d = ImageDraw.Draw(img)
# highlighter stroke under the letter
stroke = Image.new("RGBA", (S, S), (0, 0, 0, 0))
ImageDraw.Draw(stroke).rounded_rectangle([110, 342, S - 110, 392], radius=25, fill=(0xf3, 0xb8, 0x43, 250))
img.alpha_composite(stroke.rotate(4, resample=Image.BICUBIC, center=(S / 2, 367)))
# the M
f = font(330)
box = d.textbbox((0, 0), "M", font=f)
w, h = box[2] - box[0], box[3] - box[1]
d.text(((S - w) / 2 - box[0], (S - h) / 2 - box[1] - 18), "M", font=f, fill=(255, 255, 255, 255))

img.save(OUT, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
img.resize((256, 256), Image.LANCZOS).save(os.path.splitext(OUT)[0] + ".png")
print("icon:", OUT)
