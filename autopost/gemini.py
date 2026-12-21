"""Gọi Gemini Interactions API để sinh chữ và ảnh."""
import base64
import json
import struct
import time

from . import config
from .http import request_json

URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
RETRY_DELAYS = (10, 30, 60)  # giây


def _call(body):
    headers = {
        "x-goog-api-key": config.get("GEMINI_API_KEY"),
        "Content-Type": "application/json",
        "Api-Revision": "2026-05-20",
    }
    for delay in (*RETRY_DELAYS, None):
        try:
            return request_json(URL, json.dumps(body).encode(), headers)
        except RuntimeError as e:
            # Chỉ thử lại khi Gemini quá tải tạm thời.
            if delay is None or "HTTP 503" not in str(e):
                raise
            time.sleep(delay)


def _blocks(response, kind):
    return [block for step in response.get("steps", [])
            if step.get("type") == "model_output"
            for block in step.get("content", []) if block.get("type") == kind]


def generate_json(prompt, images=()):
    """`images` là danh sách (bytes, mime_type) để AI xem khi viết."""
    response = _call({
        "model": config.get("GEMINI_TEXT_MODEL", "gemini-3.8-flash"),
        "input": [{"type": "text", "text": prompt}, *(
            {"type": "image", "mime_type": mime, "data": base64.b64encode(data).decode()}
            for data, mime in images)],
    })
    text = "".join(b["text"] for b in _blocks(response, "text"))
    start, end = text.find("{"), text.rfind("}")
    try:
        return json.loads(text[start:end + 1])
    except ValueError as e:
        raise RuntimeError(f"Gemini không trả JSON hợp lệ: {text[:300]}") from e


def search(prompt):
    """Hỏi Gemini có dùng Google Search. Trả về (chữ, danh sách link nguồn được trích)."""
    response = _call({
        "model": config.get("GEMINI_TEXT_MODEL", "gemini-3.8-flash"),
        "input": prompt,
        "tools": [{"type": "google_search"}],
    })
    blocks = _blocks(response, "text")
    urls = [a["url"] for b in blocks for a in b.get("annotations", [])
            if a.get("type") == "url_citation" and a.get("url")]
    return "".join(b["text"] for b in blocks), urls


_PNG_KEEP = {b"IHDR", b"PLTE", b"tRNS", b"gAMA", b"cHRM", b"sRGB", b"iCCP", b"sBIT", b"pHYs", b"IDAT", b"IEND"}


def strip_metadata(data):
    """Loại bỏ C2PA/JUMBF, EXIF, XMP và comment khỏi ảnh JPEG/PNG mà không giải mã lại điểm ảnh."""
    if data.startswith(b"\xff\xd8"):
        out, i = bytearray(b"\xff\xd8"), 2
        while i < len(data) - 1:
            if data[i] != 0xff:
                return data
            while i < len(data) and data[i] == 0xff:
                i += 1
            if i >= len(data):
                return data
            m = data[i]
            i += 1
            if m == 0xd9:
                out += b"\xff\xd9"
                return bytes(out)
            if m == 0xda:  # từ SOS là luồng dữ liệu ảnh nén tới hết file
                out += b"\xff\xda" + data[i:]
                return bytes(out)
            if m == 0x01 or 0xd0 <= m <= 0xd7:
                out += bytes((0xff, m))
                continue
            if i + 2 > len(data):
                return data
            length = struct.unpack(">H", data[i:i + 2])[0]
            if length < 2 or i + length > len(data):
                return data
            seg = data[i:i + length]
            i += length
            if (not (0xe0 <= m <= 0xef or m == 0xfe)
                    or (m == 0xe0 and seg[2:7] in (b"JFIF\x00", b"JFXX\x00"))
                    or (m == 0xe2 and seg[2:14] == b"ICC_PROFILE\x00")
                    or (m == 0xee and seg[2:7] == b"Adobe")):
                out += bytes((0xff, m)) + seg
        return bytes(out)
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        out, i = bytearray(b"\x89PNG\r\n\x1a\n"), 8
        while i + 12 <= len(data):
            length = struct.unpack(">I", data[i:i + 4])[0]
            end = i + 12 + length
            if end > len(data):
                return data
            kind = data[i + 4:i + 8]
            if kind in _PNG_KEEP:
                out += data[i:end]
            i = end
            if kind == b"IEND":
                return bytes(out)
        return data
    return data


def generate_image(prompt, image=None, image_mime="image/jpeg", extra=(), aspect_ratio=None):
    """Trả về (bytes, mime_type). `image`: ảnh mẫu chính; `extra`: thêm ảnh mẫu (bytes, mime)."""
    content = [{"type": "text", "text": prompt}]
    output = {"type": "image", "mime_type": "image/jpeg"}
    refs = ([(image, image_mime)] if image else []) + list(extra)
    for data, mime in refs:
        content.append({"type": "image", "mime_type": mime, "data": base64.b64encode(data).decode()})
    if aspect_ratio:
        output["aspect_ratio"] = aspect_ratio
    elif not refs:
        output["aspect_ratio"] = "1:1"
    response = _call({
        "model": config.get("GEMINI_IMAGE_MODEL", "gemini-nano-banana-3"),
        "input": content,
        "response_format": output,
    })
    images = _blocks(response, "image")
    if not images:
        texts = "".join(b.get("text", "") for b in _blocks(response, "text")).strip()
        detail = f" ({texts[:180]})" if texts else ""
        raise RuntimeError(f"Gemini không trả về ảnh{detail}.")
    return strip_metadata(base64.b64decode(images[0]["data"])), images[0].get("mime_type", "image/jpeg")


TTS_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


def speak(text, voice="Kore", style=""):
    """Đọc thành giọng nói. Trả về bytes WAV (24 kHz, mono)."""
    body = {"contents": [{"parts": [{"text": f"{style}\n{text}" if style else text}]}],
            "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {
                "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}}}}
    headers = {"x-goog-api-key": config.get("GEMINI_API_KEY"), "Content-Type": "application/json"}
    url = TTS_URL.format(model=config.get("GEMINI_TTS_MODEL", "gemini-3.8-flash-tts"))
    for delay in (*RETRY_DELAYS, None):
        try:
            response = request_json(url, json.dumps(body).encode(), headers)
            break
        except RuntimeError as e:
            if delay is None or not ("HTTP 503" in str(e) or "HTTP 429" in str(e)):
                raise
            time.sleep(delay)
    try:
        part = response["candidates"][0]["content"]["parts"][0]["inlineData"]
    except (KeyError, IndexError):
        raise RuntimeError("Gemini không trả về giọng đọc. Hãy thử lại.") from None
    data = base64.b64decode(part["data"])
    if not data.startswith(b"RIFF"):  # PCM thô: thêm header WAV
        import io
        import wave
        out = io.BytesIO()
        with wave.open(out, "wb") as w:
            w.setnchannels(1), w.setsampwidth(2), w.setframerate(24000)
            w.writeframes(data)
        data = out.getvalue()
    return data
