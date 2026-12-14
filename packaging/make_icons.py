"""Draw the PQC PDF Lock app icon and save it for Windows (.ico), macOS (.icns) and as a PNG.

Run from anywhere:   python packaging/make_icons.py
Needs Pillow. The files go to packaging/icons/ and are committed, so a build doesn't need to run this.
Run it again after changing the colors or shapes below, then rebuild the apps.

The icon is the same padlock the app draws for its window (_set_icon in pqc_pdf_lock.py): white, on a
rounded tile in the app's indigo. Each size is drawn from the shapes (not shrunk from the big one), with
heavier lines at 32 px and below so the lock still reads at 16 px.
"""

from __future__ import annotations

import os
import sys

from PIL import Image, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(HERE, "icons")
NAME = "pqc-pdf-lock"

# The tile shades from TOP to BOTTOM; the middle is the app's ACCENT (#4F46E5, see pdf_common.py)
# and BOTTOM is its ACCENT_HOVER.
TOP = (99, 102, 241)  # #6366F1
BOTTOM = (67, 56, 202)  # #4338CA
LOCK = (255, 255, 255)

ICO_SIZES = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)  # what Windows asks for at 100-250% scaling
ICNS_SIZES = (32, 64, 128, 256, 512, 1024)  # Pillow writes these (16/32/128/256/512 pt, 1x and 2x)


def _lock_shapes(small: bool) -> dict:
    """The padlock in tile units (0-1, origin top left). Small sizes get a bigger body and thicker shackle."""
    if small:
        return {"body": (0.18, 0.46, 0.82, 0.86), "body_r": 0.08,
                "shackle_c": (0.5, 0.41), "shackle_r": 0.215, "shackle_w": 0.115, "leg_end": 0.52,
                "hole_c": (0.5, 0.625), "hole_r": 0.085, "slot": None}
    return {"body": (0.24, 0.47, 0.76, 0.81), "body_r": 0.075,
            "shackle_c": (0.5, 0.405), "shackle_r": 0.19, "shackle_w": 0.078, "leg_end": 0.52,
            "hole_c": (0.5, 0.602), "hole_r": 0.054,
            "slot": ((0.476, 0.62), (0.524, 0.62), (0.537, 0.73), (0.463, 0.73))}


def _tile(px: int, radius: float) -> Image.Image:
    """A rounded square, px wide, shaded from TOP to BOTTOM, with the lock on it."""
    shade = Image.linear_gradient("L").resize((px, px), Image.Resampling.BICUBIC)
    tile = Image.composite(Image.new("RGB", (px, px), BOTTOM), Image.new("RGB", (px, px), TOP), shade)

    small = px <= 32 * 16  # the supersampled size of a 32 px icon (see _render)
    s = _lock_shapes(small)
    lock = Image.new("L", (px, px), 0)
    d = ImageDraw.Draw(lock)

    def p(v: float) -> float:
        return v * px

    x0, y0, x1, y1 = s["body"]
    d.rounded_rectangle([p(x0), p(y0), p(x1), p(y1)], radius=p(s["body_r"]), fill=255)
    cx, cy = s["shackle_c"]
    r, w = s["shackle_r"], s["shackle_w"]
    ring = Image.new("L", (px, px), 0)  # the shackle's arch: the top half of a ring, so it meets the legs exactly
    rd = ImageDraw.Draw(ring)
    rd.ellipse([p(cx - r), p(cy - r), p(cx + r), p(cy + r)], fill=255)
    rd.ellipse([p(cx - r + w), p(cy - r + w), p(cx + r - w), p(cy + r - w)], fill=0)
    rd.rectangle([0, p(cy), px, px], fill=0)
    lock.paste(255, (0, 0), ring)
    d.rectangle([p(cx - r), p(cy), p(cx - r + w), p(s["leg_end"])], fill=255)
    d.rectangle([p(cx + r - w), p(cy), p(cx + r), p(s["leg_end"])], fill=255)
    hx, hy = s["hole_c"]
    hr = s["hole_r"]
    d.ellipse([p(hx - hr), p(hy - hr), p(hx + hr), p(hy + hr)], fill=0)  # the keyhole shows the tile through
    if s["slot"]:
        d.polygon([(p(x), p(y)) for x, y in s["slot"]], fill=0)

    tile.paste(Image.new("RGB", (px, px), LOCK), (0, 0), lock)
    mask = Image.new("L", (px, px), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, px - 1, px - 1], radius=radius * px, fill=255)
    tile.putalpha(mask)
    return tile


def _render(size: int, platform: str) -> Image.Image:
    """The icon at size x size pixels. platform: "windows" (fills the square) or "macos" (Apple's grid)."""
    ss = max(4, min(16, 4096 // size))  # draw this much bigger, then shrink: Pillow doesn't antialias shapes
    big = size * ss
    canvas = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    if platform == "macos":
        # Apple's icon grid: an 824 px tile centered on 1024, with a soft shadow below it.
        px = round(big * 824 / 1024)
        off = (big - px) // 2
        tile = _tile(px, radius=0.2237)
        shadow = Image.new("RGBA", (big, big), (0, 0, 0, 0))
        alpha = Image.new("L", (big, big), 0)
        alpha.paste(tile.getchannel("A"), (off, off + round(big * 0.012)))
        alpha = alpha.filter(ImageFilter.GaussianBlur(big * 0.016)).point(lambda a: a * 0.32)
        shadow.putalpha(alpha)
        canvas = Image.alpha_composite(canvas, shadow)
        canvas.alpha_composite(tile, (off, off))
    else:
        margin = 0 if size <= 24 else round(big * 0.03)
        px = big - 2 * margin
        canvas.alpha_composite(_tile(px, radius=0.2 if size <= 32 else 0.18), (margin, margin))
    return canvas.resize((size, size), Image.Resampling.LANCZOS)


def _preview(path: str) -> None:
    """One picture of every size, on light and dark, for checking the drawing."""
    sizes = list(ICO_SIZES)
    pad, zoom = 16, 4
    w = sum(max(s, 64) * (zoom if s <= 48 else 1) + pad for s in sizes) + pad
    h = 2 * (256 + 2 * pad)
    sheet = Image.new("RGBA", (w, h), (255, 255, 255, 255))
    ImageDraw.Draw(sheet).rectangle([0, h // 2, w, h], fill=(32, 33, 40, 255))
    x = pad
    for s in sizes:
        icon = _render(s, "windows")
        shown = icon.resize((s * zoom, s * zoom), Image.Resampling.NEAREST) if s <= 48 else icon
        for row in (0, 1):
            sheet.alpha_composite(shown, (x, row * (h // 2) + pad))
        x += max(s, 64) * (zoom if s <= 48 else 1) + pad
    sheet.save(path)


def main() -> int:
    os.makedirs(OUT_DIR, exist_ok=True)
    win = {s: _render(s, "windows") for s in ICO_SIZES}
    win[256].save(os.path.join(OUT_DIR, f"{NAME}.ico"), sizes=[(s, s) for s in ICO_SIZES],
                  append_images=[win[s] for s in ICO_SIZES if s != 256])

    mac = {s: _render(s, "macos") for s in ICNS_SIZES}
    mac[1024].save(os.path.join(OUT_DIR, f"{NAME}.icns"), append_images=[mac[s] for s in ICNS_SIZES if s != 1024])

    _render(1024, "windows").save(os.path.join(OUT_DIR, f"{NAME}.png"))  # for docs and the GitHub page
    win[256].save(os.path.join(OUT_DIR, f"{NAME}-256.png"))  # a window icon the app can load (iconphoto)

    if "--preview" in sys.argv:
        _preview(os.path.join(OUT_DIR, "preview.png"))
    print(f"Wrote {NAME}.ico, {NAME}.icns, {NAME}.png and {NAME}-256.png in {OUT_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
