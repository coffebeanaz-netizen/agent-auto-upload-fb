"""Khung thương hiệu: ảnh dọc 4:5 (1080x1350) có logo KHÓI và dòng tiêu đề.

Chỉ dùng Pillow, không gọi AI nên miễn phí và ra kết quả ngay.
"""
import io
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

WIDTH, HEIGHT = 1080, 1350
BAND = 230                      # chiều cao dải chữ phía dưới
INK, ACCENT, PAPER = (20, 20, 20), (140, 90, 53), (246, 243, 238)
LOGO = Path(__file__).with_name("static") / "logo-mark.jpg"
FONT_DIRS = [Path("C:/Windows/Fonts"), Path("/usr/share/fonts/truetype/dejavu"),
             Path("/usr/share/fonts/TTF"), Path("/Library/Fonts")]
BOLD = ["segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf", "Arial Bold.ttf"]
REGULAR = ["segoeui.ttf", "arial.ttf", "DejaVuSans.ttf", "Arial.ttf"]
MAX_TITLE = 90


def _accent():
    from . import brandkit
    try:
        return brandkit.accent_rgb()
    except (ValueError, OSError):
        return ACCENT


def _font(names, size):
    for folder in FONT_DIRS:
        for name in names:
            if (folder / name).is_file():
                return ImageFont.truetype(str(folder / name), size)
    return ImageFont.load_default(size)


def clean_title(text):
    """Bỏ emoji và ký tự font không vẽ được, gộp khoảng trắng."""
    text = "".join(ch for ch in text if ord(ch) < 0x2000 or 0x20A0 <= ord(ch) <= 0x20CF)
    return re.sub(r"\s+", " ", text).strip(" -–|:#")[:MAX_TITLE]


def _wrap(draw, text, font, width, lines=2):
    words, out, line = text.split(), [], ""
    for word in words:
        test = f"{line} {word}".strip()
        if draw.textlength(test, font=font) <= width:
            line = test
            continue
        out.append(line)
        line = word
        if len(out) == lines:
            break
    else:
        out.append(line)
        return [l for l in out if l]
    last = out[-1]
    while last and draw.textlength(last + "…", font=font) > width:
        last = last[:-1]
    return out[:-1] + [last.rstrip() + "…"]


def frame(image_bytes, title, footer="KHÓI Architects"):
    """Trả về ảnh JPEG đã đóng khung."""
    photo = ImageOps.exif_transpose(Image.open(io.BytesIO(image_bytes))).convert("RGB")
    canvas = Image.new("RGB", (WIDTH, HEIGHT), PAPER)
    canvas.paste(ImageOps.fit(photo, (WIDTH, HEIGHT - BAND), Image.LANCZOS), (0, 0))
    draw = ImageDraw.Draw(canvas)
    top = HEIGHT - BAND
    draw.rectangle((0, top, WIDTH, top + 8), fill=_accent())

    # Logo góc trên bên phải, trên nền trắng bo góc để nổi trên mọi ảnh.
    if LOGO.is_file():
        logo = Image.open(LOGO).convert("RGB").resize((96, 96), Image.LANCZOS)
        draw.rounded_rectangle((WIDTH - 140, 36, WIDTH - 36, 140), 14, fill=(255, 255, 255))
        canvas.paste(logo, (WIDTH - 136, 40))

    margin, title = 64, clean_title(title)
    if title:
        font = _font(BOLD, 52)
        lines = _wrap(draw, title, font, WIDTH - 2 * margin)
        if len(lines) > 1:
            font = _font(BOLD, 46)
            lines = _wrap(draw, title, font, WIDTH - 2 * margin)
        y = top + 44
        for line in lines:
            draw.text((margin, y), line, font=font, fill=INK)
            y += font.size + 14
    small = _font(REGULAR, 26)
    draw.text((margin, HEIGHT - 52), footer.upper(), font=small, fill=_accent())
    out = io.BytesIO()
    canvas.save(out, "JPEG", quality=92, optimize=True)
    return out.getvalue()


def _shade(canvas, top, bottom, strength=215):
    """Phủ dải tối dần từ `top` xuống `bottom` để chữ trắng đọc rõ trên mọi ảnh."""
    shade = Image.new("L", (1, bottom - top))
    for y in range(bottom - top):
        shade.putpixel((0, y), int(strength * (y / max(1, bottom - top - 1)) ** 1.4))
    black = Image.new("RGB", (WIDTH, bottom - top), (0, 0, 0))
    canvas.paste(black, (0, top), shade.resize((WIDTH, bottom - top)))


def _logo(canvas, draw, x, y, size=96):
    if LOGO.is_file():
        logo = Image.open(LOGO).convert("RGB").resize((size, size), Image.LANCZOS)
        draw.rounded_rectangle((x - 4, y - 4, x + size + 4, y + size + 4), 14, fill=(255, 255, 255))
        canvas.paste(logo, (x, y))


def cover(image_bytes, title, subtitle="", footer="KHÓI Architects"):
    """Ảnh bìa carousel 4:5: ảnh tràn viền, tiêu đề lớn màu trắng ở nửa dưới."""
    photo = ImageOps.exif_transpose(Image.open(io.BytesIO(image_bytes))).convert("RGB")
    canvas = ImageOps.fit(photo, (WIDTH, HEIGHT), Image.LANCZOS)
    _shade(canvas, HEIGHT // 3, HEIGHT)
    draw = ImageDraw.Draw(canvas)
    _logo(canvas, draw, WIDTH - 136, 40)
    margin, y = 72, HEIGHT - 120
    small = _font(REGULAR, 30)
    draw.text((margin, y), footer.upper(), font=small, fill=(230, 214, 196))
    sub = clean_title(subtitle)
    font = _font(BOLD, 76)
    lines = _wrap(draw, clean_title(title), font, WIDTH - 2 * margin, lines=3)
    sub_lines = _wrap(draw, sub, _font(REGULAR, 36), WIDTH - 2 * margin, lines=2) if sub else []
    y -= 30 + len(sub_lines) * 48
    for line in sub_lines:
        y_line = y
        draw.text((margin, y_line), line, font=_font(REGULAR, 36), fill=(240, 236, 230))
        y += 48
    y -= len(sub_lines) * 48 + 20 + len(lines) * 90
    draw.rectangle((margin, y - 34, margin + 90, y - 26), fill=_accent())
    for line in lines:
        draw.text((margin, y), line, font=font, fill=(255, 255, 255))
        y += 90
    out = io.BytesIO()
    canvas.save(out, "JPEG", quality=92, optimize=True)
    return out.getvalue()


def compare(before_bytes, after_bytes, title=""):
    """Ảnh so sánh 4:5: trên là TRƯỚC, dưới là SAU, có nhãn và logo."""
    half = (HEIGHT - 10) // 2
    canvas = Image.new("RGB", (WIDTH, HEIGHT), (255, 255, 255))
    for i, data in enumerate((before_bytes, after_bytes)):
        photo = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
        canvas.paste(ImageOps.fit(photo, (WIDTH, half), Image.LANCZOS), (0, i * (half + 10)))
    draw = ImageDraw.Draw(canvas)
    label = _font(BOLD, 34)
    for i, (text, color) in enumerate((("TRƯỚC", INK), ("SAU", _accent()))):
        top = i * (half + 10) + 32
        width = draw.textlength(text, font=label)
        draw.rounded_rectangle((32, top, 32 + width + 44, top + 60), 30, fill=color)
        draw.text((54, top + 8), text, font=label, fill=(255, 255, 255))
    _logo(canvas, draw, WIDTH - 120, 32, 80)
    title = clean_title(title)
    if title:
        _shade(canvas, HEIGHT - 260, HEIGHT, 200)
        draw = ImageDraw.Draw(canvas)
        font = _font(BOLD, 48)
        lines = _wrap(draw, title, font, WIDTH - 128)
        y = HEIGHT - 50 - len(lines) * 60
        for line in lines:
            draw.text((64, y), line, font=font, fill=(255, 255, 255))
            y += 60
    out = io.BytesIO()
    canvas.save(out, "JPEG", quality=92, optimize=True)
    return out.getvalue()
