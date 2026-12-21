"""Draws the JARVIS app icon: a minimal mark, an open ring around a warm core.
Writes assets/jarvis.ico, assets/jarvis.png and ui/web/icon.png.   Run:  python tools/make_icon.py"""
import io
import math
import struct
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
BIG = 1024
C = BIG / 2


def lerp(a, b, t):
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def blank():
    img = Image.new("RGBA", (BIG, BIG), (0, 0, 0, 0))
    return img, ImageDraw.Draw(img)


def glow(img, radius, k=1.0):
    out = img.filter(ImageFilter.GaussianBlur(radius))
    out.putalpha(out.getchannel("A").point(lambda v: min(255, int(v * k))))
    return out


def draw() -> Image.Image:
    base = Image.new("RGBA", (BIG, BIG), (0, 0, 0, 0))

    # tile: soft vertical gradient, hairline edge
    grad = Image.new("RGBA", (BIG, BIG))
    gd = ImageDraw.Draw(grad)
    for y in range(BIG):
        gd.line([(0, y), (BIG, y)], fill=(*lerp((22, 33, 41), (8, 13, 17), y / BIG), 255))
    mask = Image.new("L", (BIG, BIG), 0)
    ImageDraw.Draw(mask).rounded_rectangle([40, 40, BIG - 40, BIG - 40], radius=226, fill=255)
    tile = Image.new("RGBA", (BIG, BIG), (0, 0, 0, 0))
    tile.paste(grad, (0, 0), mask)
    base = Image.alpha_composite(base, tile)
    edge, d = blank()
    d.rounded_rectangle([40, 40, BIG - 40, BIG - 40], radius=226, outline=(255, 255, 255, 30), width=4)
    base = Image.alpha_composite(base, edge)

    # open ring: a cyan-to-teal gradient with rounded ends
    ring, d = blank()
    radius, width = 286, 44
    start, end = math.radians(-35), math.radians(255)            # the opening faces the upper right
    steps = 600
    for i in range(steps + 1):
        t = i / steps
        a = start + (end - start) * t
        x, y = C + math.cos(a) * radius, C + math.sin(a) * radius
        col = lerp((105, 191, 218), (46, 136, 161), t)
        d.ellipse([x - width / 2, y - width / 2, x + width / 2, y + width / 2], fill=(*col, 255))
    base = Image.alpha_composite(base, glow(ring, 20, 0.55))
    base = Image.alpha_composite(base, ring)

    # warm core with depth
    core_r = 128
    core = Image.new("RGBA", (BIG, BIG), (0, 0, 0, 0))
    cd = ImageDraw.Draw(core)
    for i in range(core_r, 0, -1):
        t = 1 - i / core_r
        col = lerp((196, 98, 28), (255, 218, 150), t ** 1.6)
        ox, oy = -t * 34, -t * 34                                  # light from the upper left
        cd.ellipse([C + ox - i, C + oy - i, C + ox + i, C + oy + i], fill=(*col, 255))
    cmask = Image.new("L", (BIG, BIG), 0)
    ImageDraw.Draw(cmask).ellipse([C - core_r, C - core_r, C + core_r, C + core_r], fill=255)
    core.putalpha(cmask)
    halo, d = blank()
    d.ellipse([C - core_r, C - core_r, C + core_r, C + core_r], fill=(255, 150, 60, 255))
    base = Image.alpha_composite(base, glow(halo, 46, 0.8))
    base = Image.alpha_composite(base, core)
    return base


def ico_bytes(frames):
    blobs = []
    for size, im in frames:
        buf = io.BytesIO()
        im.save(buf, "PNG")
        blobs.append((size, buf.getvalue()))
    out = struct.pack("<HHH", 0, 1, len(blobs))
    offset = 6 + 16 * len(blobs)
    for size, blob in blobs:
        out += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(blob), offset)
        offset += len(blob)
    return out + b"".join(blob for _, blob in blobs)


def main():
    art = draw()
    frames = [(s, art.resize((s, s), Image.LANCZOS)) for s in (16, 24, 32, 48, 64, 128, 256)]
    (ROOT / "assets").mkdir(exist_ok=True)
    (ROOT / "assets" / "jarvis.ico").write_bytes(ico_bytes(frames))
    art.resize((512, 512), Image.LANCZOS).save(ROOT / "assets" / "jarvis.png")
    art.resize((256, 256), Image.LANCZOS).save(ROOT / "ui" / "web" / "icon.png")
    print("Wrote assets/jarvis.ico, assets/jarvis.png, ui/web/icon.png")


if __name__ == "__main__":
    main()
