"""Draws the JARVIS app icon: the silver and cyan A mark.
Writes assets/jarvis.ico, assets/jarvis.png and ui/web/icon.png.   Run:  python tools/make_icon.py"""
import io
import struct
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
BIG = 1024
C = BIG / 2


def lerp(a, b, t):
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def draw() -> Image.Image:
    """The JARVIS mark (assets/jarvis_mark.png, taken from the banner) centred on a near-black rounded tile."""
    mask = Image.new("L", (BIG, BIG), 0)
    ImageDraw.Draw(mask).rounded_rectangle([16, 16, BIG - 16, BIG - 16], radius=220, fill=255)
    grad = Image.new("RGBA", (BIG, BIG))
    gd = ImageDraw.Draw(grad)
    for y in range(BIG):
        gd.line([(0, y), (BIG, y)], fill=(*lerp((17, 26, 34), (2, 6, 10), y / BIG), 255))
    tile = Image.new("RGBA", (BIG, BIG), (0, 0, 0, 0))
    tile.paste(grad, (0, 0), mask)
    mark = Image.open(ROOT / "assets" / "jarvis_mark.png").convert("RGBA")
    width = 820                                    # large, so it stays readable at 16 px
    mark = mark.resize((width, round(mark.height * width / mark.width)), Image.LANCZOS)
    tile.alpha_composite(mark, ((BIG - mark.width) // 2, (BIG - mark.height) // 2 - 10))
    return tile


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
