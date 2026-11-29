"""Site icons and the bot avatar: the dnd mark of the voronin.app brand family.

The family grammar (voronin.app.brand, docs/family.md): the shared dark tile (radius 112 of 512,
a thin inner line), one stroke weight (44 of 512), flat cuts, one part of the glyph in the
project's accent. For dnd the glyph is a d20: a hexagon outline in frost and the crimson face.
The same drawing lives in voronin.app.brand as assets/projects/dnd/.

    frontend/public/favicon.svg            the browser tab, drawn on a 16 px grid
    frontend/public/favicon.ico            16 + 32 + 48 for old browsers
    frontend/public/apple-touch-icon.png   180×180, iOS "add to home screen" (square: iOS rounds it)
    frontend/public/icon-192.png           Android / manifest
    frontend/public/icon-512.png           Android / manifest (and maskable)
    branding/icon.svg                      the full-size mark
    branding/bot-avatar.png                640×640 for @BotFather (/setuserpic)

Colors: tile #0c111b (theme.css `--paper`), inner line #243046 (`--line`), frost #e6ecf5
(`--ink`), face #c2323d (`--act`). Our own drawing, no Wizards of the Coast logos or artwork.

    .venv/Scripts/python.exe scripts/make_icons.py
"""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "frontend" / "public"
BRANDING = ROOT / "branding"

TILE = "#0c111b"
TILE_LINE = "#243046"
FROST = "#e6ecf5"
ACT = "#c2323d"

# The 512 grid: hexagon outline (centre line radius 128, stroke 44, mitred) and the face; about
# 265 of 512 wide, the optical size of the IV mark (voronin.app.brand docs/family.md).
FACE = [(256, 200), (190, 312), (322, 312)]
# The 16 grid for the browser tab: centre line radius 5.0, stroke 1.5.
FACE16 = [(8, 5.8), (5.5, 10), (10.5, 10)]


def hexagon(cx: float, cy: float, r: float) -> list[tuple[float, float]]:
    angles = (-90, -30, 30, 90, 150, 210)
    return [(cx + r * math.cos(math.radians(a)), cy + r * math.sin(math.radians(a))) for a in angles]


def outline(cx: float, cy: float, r: float, stroke: float) -> tuple[list, list]:
    """A mitred stroke of a regular hexagon as its outer and inner polygons."""
    k = (stroke / 2) / math.cos(math.radians(30))
    return hexagon(cx, cy, r + k), hexagon(cx, cy, r - k)


def pts(points) -> str:
    return " ".join(f"{x:.1f},{y:.1f}" for x, y in points)


def svg512() -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">'
        f'<rect width="512" height="512" rx="112" fill="{TILE}"/>'
        f'<rect x="16" y="16" width="480" height="480" rx="98" fill="none" stroke="{TILE_LINE}" stroke-width="4"/>'
        f'<polygon points="{pts(hexagon(256, 256, 128))}" fill="none" stroke="{FROST}" stroke-width="44"/>'
        f'<polygon points="{pts(FACE)}" fill="{ACT}"/>'
        "</svg>\n"
    )


def svg16() -> str:
    face = " ".join(f"{x},{y}" for x, y in FACE16)
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">'
        f'<rect width="16" height="16" rx="3" fill="{TILE}"/>'
        f'<polygon points="{pts(hexagon(8, 8, 5.0))}" fill="none" stroke="{FROST}" stroke-width="1.5"/>'
        f'<polygon points="{face}" fill="{ACT}"/>'
        "</svg>\n"
    )


def raster(size: int, *, tile_radius: float | None, grid: float = 512, offset: float = 0) -> Image.Image:
    """Draw four times larger and downscale for smooth edges.

    `grid` is the drawing's unit square (512, or 16 for the small icons); `offset` widens the
    canvas around it (the 640 avatar keeps the 512 glyph at 64, 64). `tile_radius=None` fills
    the whole square, for platforms that crop the icon themselves."""
    small = grid == 16
    big = size * 4
    s = big / (grid + 2 * offset)
    image = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    if tile_radius is None:
        draw.rectangle((0, 0, big, big), fill=TILE)
    else:
        draw.rounded_rectangle((0, 0, big - 1, big - 1), radius=tile_radius * s, fill=TILE)
        if not small:
            inset = 16 * s
            draw.rounded_rectangle(
                (inset, inset, big - 1 - inset, big - 1 - inset),
                radius=98 * s,
                outline=TILE_LINE,
                width=max(1, round(4 * s)),
            )

    if offset:  # the avatar: a thin circle where Telegram's crop keeps everything inside
        c, r = (grid / 2 + offset) * s, 232 * s
        draw.ellipse((c - r, c - r, c + r, c + r), outline=TILE_LINE, width=max(1, round(4 * s)))

    def at(points):
        return [((x + offset) * s, (y + offset) * s) for x, y in points]

    outer, inner = outline(8, 8, 5.0, 1.5) if small else outline(256, 256, 128, 44)
    draw.polygon(at(outer), fill=FROST)
    draw.polygon(at(inner), fill=TILE)
    draw.polygon(at(FACE16 if small else FACE), fill=ACT)
    return image.resize((size, size), Image.LANCZOS)


def main() -> None:
    PUBLIC.mkdir(parents=True, exist_ok=True)
    BRANDING.mkdir(parents=True, exist_ok=True)

    (PUBLIC / "favicon.svg").write_text(svg16(), encoding="utf-8", newline="\n")
    (BRANDING / "icon.svg").write_text(svg512(), encoding="utf-8", newline="\n")

    small = [raster(n, tile_radius=3, grid=16) for n in (16, 32, 48)]
    small[-1].save(PUBLIC / "favicon.ico", sizes=[(16, 16), (32, 32), (48, 48)], append_images=small[:-1])

    # iOS and maskable Android icons are cropped by the platform: a full square, the glyph
    # well inside the 80 % safe zone.
    raster(180, tile_radius=None).convert("RGB").save(PUBLIC / "apple-touch-icon.png")
    raster(192, tile_radius=112).save(PUBLIC / "icon-192.png")
    raster(512, tile_radius=None).save(PUBLIC / "icon-512.png")
    # Telegram crops the avatar to a circle: a full square, the glyph inside the 72 % circle.
    raster(640, tile_radius=None, offset=64).convert("RGB").save(BRANDING / "bot-avatar.png")

    for path in sorted(
        [*PUBLIC.glob("favicon.*"), *PUBLIC.glob("*icon*.png"), BRANDING / "icon.svg", BRANDING / "bot-avatar.png"]
    ):
        print(f"{path.relative_to(ROOT)}: {path.stat().st_size:,} B")


if __name__ == "__main__":
    main()
