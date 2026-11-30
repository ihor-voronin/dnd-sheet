#!/usr/bin/env python3
"""The picture the bot sends a new player (1280×720): "your hero — right in Telegram".

    python scripts/make_telegram_welcome.py      # any Python with Pillow, like make_og_image.py

Left: what the Mini App is, in the family fonts (Alegreya, Onest, JetBrains Mono from @fontsource —
`npm ci` in frontend/ first) and the voronin.app family colors. Right: a phone with the real sheet as it
looks on a phone (`branding/sheet-mobile.png`, the demo character in a local build, taken with
`scripts/mobile_screenshot.mjs`), in front of the real printed sheet
(`frontend/public/previews/sheet-front.png`). No Telegram or Wizards of the Coast logos.

Output: `backend/src/dndsheet/identity/infrastructure/telegram-welcome.png` — the backend
reads it from there (identity/infrastructure/telegram_bot.py).
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "frontend" / "public"
FONTS = ROOT / "frontend" / "node_modules" / "@fontsource"
SCREEN = ROOT / "branding" / "sheet-mobile.png"
OUT = ROOT / "backend" / "src" / "dndsheet" / "identity" / "infrastructure" / "telegram-welcome.png"

WIDTH, HEIGHT = 1280, 720
#: Everything is drawn twice as large and scaled down: smooth edges on the phone and the chips.
K = 2

# voronin.app family tokens (voronin.app.brand css/tokens.css + css/projects/dnd.css)
PAPER = "#0c111b"
LEAF = "#131a27"
LEAF_HI = "#1a2333"
LINE = "#243046"
INK = "#e6ecf5"
MUTED = "#8e9ab0"
GRAPHITE = "#8e9ab0"
ACCENT_TEXT = "#f47c84"
ACT = "#c2323d"

Faces = tuple[ImageFont.FreeTypeFont, ImageFont.FreeTypeFont]


def font(family: str, weight: int, size: int) -> Faces:
    """(Latin, Cyrillic) files of one face, already at the drawing scale."""
    folder = FONTS / family / "files"
    return tuple(  # type: ignore[return-value]
        ImageFont.truetype(str(folder / f"{family}-{subset}-{weight}-normal.woff"), size * K)
        for subset in ("latin", "cyrillic")
    )


def _face(char: str, faces: Faces) -> ImageFont.FreeTypeFont:
    latin, cyrillic = faces
    return cyrillic if "Ѐ" <= char <= "ӿ" or char in "ʼ" else latin


def text_width(text: str, faces: Faces, tracking: float = 0) -> float:
    return sum(_face(char, faces).getlength(char) + tracking * K for char in text) / K


def draw_text(
    draw: ImageDraw.ImageDraw, xy: tuple[float, float], text: str, faces: Faces, fill: str, tracking: float = 0
) -> float:
    """Text from (x, y) on the baseline, character by character; returns the width drawn (1× units)."""
    x, y = xy[0] * K, xy[1] * K
    for char in text:
        face = _face(char, faces)
        draw.text((x, y), char, font=face, fill=fill, anchor="ls")
        x += face.getlength(char) + tracking * K
    return x / K - xy[0]


def box(xy: tuple[float, float, float, float]) -> tuple[int, int, int, int]:
    return tuple(round(v * K) for v in xy)  # type: ignore[return-value]


def glow(
    image: Image.Image, center: tuple[float, float], radius: float, color: tuple[int, int, int], alpha: int
) -> None:
    layer = Image.new("RGBA", image.size, (0, 0, 0, 0))
    cx, cy = center
    ImageDraw.Draw(layer).ellipse(box((cx - radius, cy - radius, cx + radius, cy + radius)), fill=(*color, alpha))
    layer = layer.filter(ImageFilter.GaussianBlur(radius * K * 0.45))
    image.alpha_composite(layer)


def shadow(image: Image.Image, shape: Image.Image, offset: tuple[float, float], blur: float, alpha: int) -> None:
    """Soft shadow under an RGBA shape placed at `offset`."""
    mask = shape.getchannel("A").point(lambda value: value * alpha // 255)
    layer = Image.new("RGBA", image.size, (0, 0, 0, 0))
    black = Image.new("RGBA", shape.size, (0, 0, 0, 255))
    black.putalpha(mask)
    layer.paste(black, (round(offset[0] * K), round(offset[1] * K)), black)
    image.alpha_composite(layer.filter(ImageFilter.GaussianBlur(blur * K)))


def printed_sheet(height: float, angle: float) -> Image.Image:
    sheet = Image.open(PUBLIC / "previews" / "sheet-front.png").convert("RGBA")
    scale = height * K / sheet.height
    sheet = sheet.resize((round(sheet.width * scale), round(sheet.height * scale)), Image.LANCZOS)
    # Dim the paper a little so the phone stays the brightest thing on the right.
    sheet = Image.blend(sheet, Image.new("RGBA", sheet.size, (17, 20, 27, 255)), 0.18)
    return sheet.rotate(angle, resample=Image.BICUBIC, expand=True)


def phone(width: float, height: float) -> Image.Image:
    """Phone with the Mini App: a header like any Mini App has (close, title, menu) over the real sheet."""
    w, h = round(width * K), round(height * K)
    body = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(body)
    radius, bezel = 46 * K, 11 * K
    draw.rounded_rectangle((0, 0, w - 1, h - 1), radius=radius, fill="#06080c", outline="#3a4152", width=2 * K)

    screen_box = (bezel, bezel, w - bezel, h - bezel)
    sw, sh = screen_box[2] - screen_box[0], screen_box[3] - screen_box[1]
    screen = Image.new("RGBA", (sw, sh), PAPER)
    sdraw = ImageDraw.Draw(screen)

    # Status bar and the Mini App header.
    status, header = 30 * K, 50 * K
    sdraw.rectangle((0, 0, sw, status + header), fill=LEAF)
    sdraw.line((0, status + header, sw, status + header), fill=LINE, width=K)
    small = font("onest", 600, 13)
    _draw_on(sdraw, (22, 21), "9:41", small, INK)
    for index, level in enumerate((5, 8, 11, 14)):  # signal bars
        x = sw / K - 58 + index * 6
        sdraw.rounded_rectangle(box((x, 21 - level, x + 4, 21)), radius=K, fill=INK)
    sdraw.rounded_rectangle(box((sw / K - 30, 10, sw / K - 10, 21)), radius=3 * K, outline=INK, width=K)
    sdraw.rectangle(box((sw / K - 28, 12, sw / K - 16, 19)), fill=INK)
    # The camera island.
    sdraw.rounded_rectangle(box((sw / K / 2 - 44, 8, sw / K / 2 + 44, 30)), radius=11 * K, fill="#000000")

    title = font("onest", 600, 15)
    subtitle = font("onest", 400, 12)
    mid = sw / K / 2
    label = "Лист персонажа"
    _draw_on(sdraw, (mid - text_width(label, title) / 2, status / K + 23), label, title, INK)
    note = "міні-застосунок"
    _draw_on(sdraw, (mid - text_width(note, subtitle) / 2, status / K + 40), note, subtitle, GRAPHITE)
    _draw_on(sdraw, (16, status / K + 31), "Закрити", font("onest", 500, 13), ACCENT_TEXT)
    for index in range(3):  # "⋯" menu
        cx = sw / K - 22 + (index - 1) * 6
        sdraw.ellipse(box((cx - 2, status / K + 25 - 2, cx + 2, status / K + 25 + 2)), fill=ACCENT_TEXT)

    shot = Image.open(SCREEN).convert("RGBA")
    top = status + header + K
    shot = shot.resize((sw, round(shot.height * sw / shot.width)), Image.LANCZOS).crop((0, 0, sw, sh - top))
    screen.paste(shot, (0, top))

    mask = Image.new("L", (sw, sh), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, sw - 1, sh - 1), radius=radius - bezel, fill=255)
    screen.putalpha(ImageChops.multiply(screen.getchannel("A"), mask))
    body.alpha_composite(screen, (bezel, bezel))
    return body


def _draw_on(draw: ImageDraw.ImageDraw, xy: tuple[float, float], text: str, faces: Faces, fill: str) -> None:
    draw_text(draw, xy, text, faces, fill)


def chip(draw: ImageDraw.ImageDraw, x: float, y: float, text: str, faces: Faces) -> float:
    """A rounded tag like the site's buttons; returns its width."""
    width = text_width(text, faces) + 30
    draw.rounded_rectangle(box((x, y, x + width, y + 38)), radius=19 * K, fill=LEAF_HI, outline=LINE, width=K)
    draw_text(draw, (x + 15, y + 26), text, faces, INK)
    return width


def main() -> None:
    image = Image.new("RGBA", (WIDTH * K, HEIGHT * K), PAPER)

    # Right: warm light behind the printed sheet and the phone.
    glow(image, (1000, 360), 340, (209, 166, 84), 58)
    glow(image, (930, 640), 220, (194, 50, 61), 34)

    sheet = printed_sheet(545, 7)
    sheet_xy = (742, 74)
    shadow(image, sheet, (sheet_xy[0] + 10, sheet_xy[1] + 22), 18, 190)
    image.alpha_composite(sheet, (round(sheet_xy[0] * K), round(sheet_xy[1] * K)))

    device = phone(318, 660)
    device_xy = (902, 36)
    shadow(image, device, (device_xy[0] - 6, device_xy[1] + 26), 26, 230)
    image.alpha_composite(device, (round(device_xy[0] * K), round(device_xy[1] * K)))

    # Left: what it is.
    draw = ImageDraw.Draw(image)
    icon = Image.open(PUBLIC / "icon-192.png").convert("RGBA").resize((76 * K, 76 * K), Image.LANCZOS)
    image.alpha_composite(icon, (72 * K, 70 * K))
    # Family eyebrow: JetBrains Mono 500, caps, tracking 0.08em, ink-muted.
    draw_text(draw, (166, 103), "ЛИСТ ПЕРСОНАЖА · D&D 5E", font("jetbrains-mono", 500, 19), MUTED, tracking=1.5)
    draw_text(draw, (166, 133), "українською, за правилами 2014", font("onest", 400, 21), MUTED)

    title = font("alegreya", 800, 68)
    draw_text(draw, (72, 262), "Ваш герой —", title, INK)
    draw_text(draw, (72, 340), "просто в Telegram", title, INK)
    draw.rectangle(box((74, 372, 194, 378)), fill=ACT)

    body = font("onest", 400, 26)
    lines = ("Відкрийте лист одним дотиком: вхід", "автоматичний, персонажі — ті самі, що й на сайті.")
    for row, line in enumerate(lines):
        draw_text(draw, (72, 428 + row * 38), line, body, MUTED)

    tag = font("onest", 500, 19)
    x, y = 72.0, 512.0
    for label in ("Створення героя", "Хіти й відпочинки", "Заклинання"):
        x += chip(draw, x, y, label, tag) + 10
    x, y = 72.0, 560.0
    for label in ("Підвищення рівня", "PDF і друк", "Поділитися в чат"):
        x += chip(draw, x, y, label, tag) + 10

    # The address as in the header: «dnd» in ink, «.voronin.app» in accent-text, JetBrains Mono.
    mono = font("jetbrains-mono", 500, 26)
    draw_text(draw, (72, 662), "dnd", mono, INK)
    draw_text(draw, (72 + text_width("dnd", mono), 662), ".voronin.app", mono, ACCENT_TEXT)

    final = image.convert("RGB").resize((WIDTH, HEIGHT), Image.LANCZOS)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    final.save(OUT, optimize=True)
    print(f"{OUT.relative_to(ROOT)}: {OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
