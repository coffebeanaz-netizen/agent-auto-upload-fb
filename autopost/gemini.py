"""Gọi Gemini Interactions API để sinh chữ và ảnh."""
import base64
import json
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


def generate_image(prompt, image=None, image_mime="image/jpeg", extra=()):
    """Trả về (bytes, mime_type). `image`: ảnh mẫu chính; `extra`: thêm ảnh mẫu (bytes, mime)."""
    content = [{"type": "text", "text": prompt}]
    output = {"type": "image", "mime_type": "image/jpeg"}
    for data, mime in ([(image, image_mime)] if image else []) + list(extra):
        content.append({"type": "image", "mime_type": mime, "data": base64.b64encode(data).decode()})
    else:
        output["aspect_ratio"] = "1:1"
    response = _call({
        "model": config.get("GEMINI_IMAGE_MODEL", "gemini-nano-banana-3"),
        "input": content,
        "response_format": output,
    })
    images = _blocks(response, "image")
    if not images:
        raise RuntimeError("Gemini không trả về ảnh (có thể prompt bị chặn).")
    return base64.b64decode(images[0]["data"]), images[0].get("mime_type", "image/jpeg")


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
