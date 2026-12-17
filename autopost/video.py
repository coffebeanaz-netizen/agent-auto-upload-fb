"""Dựng video Reels dọc 9:16 theo cảnh: ảnh zoom chậm, tiêu đề lớn, phụ đề chạy theo giọng đọc,
số thứ tự cảnh, thanh tiến độ, logo, nhạc nền nhỏ dưới giọng đọc.

Dựng bằng ffmpeg trên máy (runtime/ffmpeg/ffmpeg.exe hoặc ffmpeg trong PATH), không tốn phí AI.
"""
import io
import re
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageOps

from . import brand, brandkit, config

W, H, FPS = 1080, 1920, 30
LEAD, TAIL, MIN_SCENE = 0.15, 0.35, 2.0   # giây: chờ trước lời, nghỉ sau lời, cảnh ngắn nhất
MUSIC_KINDS = {".mp3", ".m4a", ".aac", ".wav"}
MAX_MUSIC = 20 * 1024 * 1024
MUSIC_VOLUME = 0.12                       # nhạc nền so với giọng đọc
CAPTION_WORDS = 6


def ffmpeg():
    local = config.ROOT / "runtime" / "ffmpeg" / "ffmpeg.exe"
    found = str(local) if local.is_file() else shutil.which("ffmpeg")
    if not found:
        raise RuntimeError("Chưa cài ffmpeg (runtime/ffmpeg/ffmpeg.exe) nên chưa dựng được video.")
    return found


def _run(args):
    result = subprocess.run([ffmpeg(), "-y", "-loglevel", "error", *args], capture_output=True, text=True,
                            encoding="utf-8", errors="replace", timeout=900,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if result.returncode != 0:
        raise RuntimeError("Dựng video lỗi: " + (result.stderr or "")[-500:])


# ---------- Nhạc nền ----------
def music_folder():
    folder = config.DRAFTS.parent / "music"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def music_list():
    return sorted(f.name for f in music_folder().iterdir() if f.suffix.lower() in MUSIC_KINDS)


def save_music(name, data):
    stem = re.sub(r"[^\w.-]+", "-", Path(name).stem, flags=re.UNICODE).strip("-.")[:60] or "nhac"
    suffix = Path(name).suffix.lower()
    if suffix not in MUSIC_KINDS:
        raise ValueError("Chỉ nhận nhạc MP3, M4A, AAC hoặc WAV.")
    (music_folder() / f"{stem}{suffix}").write_bytes(data)
    return music_list()


# ---------- Thời lượng và phụ đề ----------
def wav_seconds(data):
    with wave.open(io.BytesIO(data)) as w:
        return w.getnframes() / w.getframerate()


def scene_length(speech_seconds):
    return round(max(MIN_SCENE, LEAD + speech_seconds + TAIL), 2)


def caption_chunks(text, speech_seconds):
    """Chia lời đọc thành cụm ngắn, mỗi cụm hiện đúng lúc được đọc (ước theo số ký tự)."""
    chunks = []
    for sentence in re.split(r"(?<=[.!?…;:,])\s+", text.strip()):
        words = sentence.split()
        for i in range(0, len(words), CAPTION_WORDS):
            chunks.append(" ".join(words[i:i + CAPTION_WORDS]))
    chunks = [c for c in chunks if c]
    total = sum(len(c) for c in chunks) or 1
    start, result = LEAD, []
    for c in chunks:
        end = start + speech_seconds * len(c) / total
        result.append((c, round(start, 2), round(end, 2)))
        start = end
    return result


# ---------- Vẽ khung hình ----------
def _background(data):
    photo = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    canvas = ImageOps.fit(photo, (W, H), Image.LANCZOS).filter(ImageFilter.GaussianBlur(45))
    canvas = Image.blend(canvas, Image.new("RGB", (W, H), (0, 0, 0)), 0.45)
    fitted = ImageOps.contain(photo, (W, 1240), Image.LANCZOS)
    canvas.paste(fitted, ((W - fitted.width) // 2, 560 + (1240 - fitted.height) // 2))
    return canvas


def _stroke_text(draw, xy, text, font, fill=(255, 255, 255), stroke=5):
    draw.text(xy, text, font=font, fill=fill, stroke_width=stroke, stroke_fill=(0, 0, 0))


def _overlay(headline, index, total, signature=""):
    """Lớp chữ cố định của cảnh: số cảnh, tiêu đề lớn trong hộp màu, logo; cảnh cuối thêm chữ ký."""
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    accent = brand._accent()
    small = brand._font(brand.BOLD, 34)
    badge = f"{index:02}/{total:02}"
    draw.rounded_rectangle((60, 70, 60 + draw.textlength(badge, font=small) + 40, 126), 28, fill=(0, 0, 0, 150))
    draw.text((80, 76), badge, font=small, fill=(255, 255, 255))
    brand._logo(layer, draw, W - 150, 50, 96)
    title = brand.clean_title(headline)
    if title:
        font = brand._font(brand.BOLD, 76)
        lines = brand._wrap(draw, title, font, W - 200, lines=3)
        height = len(lines) * 92 + 50
        top = 180 + (360 - height) // 2
        draw.rounded_rectangle((60, top, W - 60, top + height), 26, fill=(*accent, 235))
        y = top + 22
        for line in lines:
            draw.text(((W - draw.textlength(line, font=font)) // 2, y), line, font=font, fill=(255, 255, 255))
            y += 92
    if signature:
        font = brand._font(brand.BOLD, 40)
        lines = [brand.clean_title(l) for l in signature.splitlines() if brand.clean_title(l)][:4]
        if lines:
            top = 1480
            draw.rounded_rectangle((60, top, W - 60, top + 40 + len(lines) * 60), 26, fill=(255, 255, 255, 235))
            y = top + 22
            for line in lines:
                draw.text(((W - draw.textlength(line, font=font)) // 2, y), line, font=font, fill=brand.INK)
                y += 60
    return layer


def _caption(text, low=False):
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    font = brand._font(brand.BOLD, 62)
    lines = brand._wrap(draw, brand.clean_title(text), font, W - 140, lines=2)
    y = (1330 if low else 1630) - len(lines) * 76 // 2
    for line in lines:
        _stroke_text(draw, ((W - draw.textlength(line, font=font)) // 2, y), line, font)
        y += 76
    return layer


# ---------- Dựng ----------
def build_reel(scenes, out, music=None):
    """`scenes`: [{"image": Path, "headline": str, "narration": str, "audio": bytes WAV}].

    Trả về tổng số giây. Mỗi cảnh dài đúng bằng lời đọc của nó.
    """
    if not scenes:
        raise ValueError("Kịch bản chưa có cảnh nào.")
    kit = brandkit.load()
    lengths = [scene_length(wav_seconds(s["audio"])) for s in scenes]
    total = round(sum(lengths), 2)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        bar = Image.new("RGB", (W, 12), brand._accent())
        bar.save(tmp / "bar.png")
        clips, offset = [], 0.0
        for i, (scene, length) in enumerate(zip(scenes, lengths)):
            last = i == len(scenes) - 1
            _background(Path(scene["image"]).read_bytes()).save(tmp / f"bg{i}.jpg", quality=92)
            _overlay(scene["headline"], i + 1, len(scenes), kit["signature"] if last else "").save(tmp / f"ov{i}.png")
            (tmp / f"a{i}.wav").write_bytes(scene["audio"])
            caps = caption_chunks(scene["narration"], wav_seconds(scene["audio"]))
            args = ["-i", str(tmp / f"bg{i}.jpg"), "-i", str(tmp / f"ov{i}.png"), "-i", str(tmp / "bar.png")]
            frames = int(round(length * FPS))
            zoom = "min(zoom+0.0006,1.07)" if i % 2 == 0 else "if(eq(on,0),1.07,max(zoom-0.0006,1))"
            parts = [f"[0:v]scale={W * 2}:{H * 2},zoompan=z='{zoom}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
                     f"d={frames}:s={W}x{H}:fps={FPS},setsar=1[b]",
                     "[b][1:v]overlay=0:0[s0]",
                     f"[s0][2:v]overlay=x='-{W}+{W}*({offset:.3f}+t)/{total:.3f}':y=0[c0]"]
            for k, (text, start, end) in enumerate(caps):
                _caption(text, low=last).save(tmp / f"cap{i}_{k}.png")
                args += ["-i", str(tmp / f"cap{i}_{k}.png")]
                parts.append(f"[c{k}][{3 + k}:v]overlay=0:0:enable='between(t,{start},{end})'[c{k + 1}]")
            parts.append(f"[c{len(caps)}]format=yuv420p[v]")
            clip = tmp / f"clip{i}.mp4"
            _run([*args, "-filter_complex", ";".join(parts), "-map", "[v]", "-t", f"{length:.2f}", "-r", str(FPS),
                  "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", "-an", str(clip)])
            clips.append(clip)
            offset += length
        (tmp / "list.txt").write_text("".join(f"file '{c.as_posix()}'\n" for c in clips), encoding="utf-8")
        _run(["-f", "concat", "-safe", "0", "-i", str(tmp / "list.txt"), "-c", "copy", str(tmp / "video.mp4")])

        args = ["-i", str(tmp / "video.mp4")]
        parts = []
        for i, length in enumerate(lengths):
            args += ["-i", str(tmp / f"a{i}.wav")]
            delay = int(LEAD * 1000)
            parts.append(f"[{i + 1}:a]aresample=44100,aformat=channel_layouts=stereo,adelay={delay}|{delay},"
                         f"apad=whole_dur={length:.3f},atrim=0:{length:.3f}[a{i}]")
        parts.append("".join(f"[a{i}]" for i in range(len(lengths))) + f"concat=n={len(lengths)}:v=0:a=1[voice]")
        if music:
            args += ["-stream_loop", "-1", "-i", str(music)]
            m = len(lengths) + 1
            parts.append(f"[{m}:a]aresample=44100,aformat=channel_layouts=stereo,volume={MUSIC_VOLUME},"
                         f"atrim=0:{total:.3f},afade=t=in:d=0.8,afade=t=out:st={max(0, total - 1.5):.3f}:d=1.5[bg]")
            parts.append("[voice][bg]amix=inputs=2:duration=first:normalize=0[a]")
        else:
            parts.append("[voice]anull[a]")
        _run([*args, "-filter_complex", ";".join(parts), "-map", "0:v", "-map", "[a]", "-c:v", "copy",
              "-c:a", "aac", "-b:a", "192k", "-t", f"{total:.2f}", "-movflags", "+faststart", str(out)])
    return total
