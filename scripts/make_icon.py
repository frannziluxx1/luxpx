"""Generate assets/lux.ico (and lux.png) — a glowing orb on transparency."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

SIZE = 256
img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
draw = ImageDraw.Draw(img)

# Glow
glow = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
ImageDraw.Draw(glow).ellipse([28, 28, SIZE - 28, SIZE - 28], fill=(120, 150, 255, 130))
img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(28)))

# Core sphere with radial-ish shading (concentric ellipses)
centre, radius = SIZE // 2, 78
for i in range(radius, 0, -2):
    t = i / radius
    r = int(20 + 150 * (1 - t))
    g = int(28 + 160 * (1 - t))
    b = int(60 + 195 * (1 - t))
    offset = int((1 - t) * 26)
    draw.ellipse(
        [centre - i - offset, centre - i - offset, centre + i - offset, centre + i - offset],
        fill=(min(r, 255), min(g, 255), min(b, 255), 255),
    )

# Highlight
highlight = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
ImageDraw.Draw(highlight).ellipse([centre - 52, centre - 60, centre - 6, centre - 16],
                                  fill=(255, 255, 255, 190))
img.alpha_composite(highlight.filter(ImageFilter.GaussianBlur(12)))

assets = Path(__file__).resolve().parent.parent / "assets"
assets.mkdir(exist_ok=True)
img.save(assets / "lux.png")
img.save(assets / "lux.ico", sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print(f"Wrote {assets / 'lux.ico'} and {assets / 'lux.png'}")
