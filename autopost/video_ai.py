"""Tạo đoạn video AI từ một ảnh (image-to-video), dùng cho cảnh "Video AI" của video toàn cảnh.

Hiện hỗ trợ Veo qua Gemini API (predictLongRunning). Bật bằng .env:
    VIDEO_AI_MODEL=veo-3.1-generate-preview   (tên model mà tài khoản được dùng)
    VIDEO_AI_KEY=...                           (không bắt buộc; mặc định dùng GEMINI_API_KEY)
Tài khoản hiện tại chưa có quyền dùng Veo (đã kiểm tra 17/12/2026), nên phần này chưa chạy thật lần nào.
"""
import base64
import json
import os
import time
import urllib.request

from . import config
from .http import request_json

BASE = "https://generativelanguage.googleapis.com/v1beta/"
POLL_EVERY, MAX_WAIT = 10, 600  # giây
CLIP_SECONDS = 8
MOTION_TEXT = {
    "push_in": "slow forward dolly push into the space",
    "pull_out": "slow backward dolly pull out revealing the whole space",
    "pan_left": "smooth lateral tracking shot moving left",
    "pan_right": "smooth lateral tracking shot moving right",
    "rise": "slow crane up rising shot",
    "orbit_left": "slow orbit around the subject to the left",
    "orbit_right": "slow orbit around the subject to the right",
}


def ready():
    return bool(os.environ.get("VIDEO_AI_MODEL"))


def _key():
    return os.environ.get("VIDEO_AI_KEY") or config.get("GEMINI_API_KEY")


def prompt_for(view, motion):
    return (f"{MOTION_TEXT.get(motion, 'slow cinematic camera move')}, steady gimbal, real-estate architecture "
            f"walkthrough. {view} Keep the architecture, materials and furniture exactly as in the image. "
            "Photorealistic, natural light, no people, no text, no logos, no sudden cuts.")


def generate_clip(image, mime, view, motion):
    """Trả về bytes MP4. Chặn tới khi xong (thường 1-5 phút)."""
    if not ready():
        raise RuntimeError("Chưa bật video AI: thêm VIDEO_AI_MODEL vào .env.")
    headers = {"x-goog-api-key": _key(), "Content-Type": "application/json"}
    body = {"instances": [{"prompt": prompt_for(view, motion),
                           "image": {"bytesBase64Encoded": base64.b64encode(image).decode(), "mimeType": mime}}],
            "parameters": {"aspectRatio": "9:16", "durationSeconds": CLIP_SECONDS, "personGeneration": "dont_allow"}}
    operation = request_json(f"{BASE}models/{os.environ['VIDEO_AI_MODEL']}:predictLongRunning",
                             json.dumps(body).encode(), headers, timeout=120)
    name, waited = operation.get("name"), 0
    if not name:
        raise RuntimeError("Dịch vụ video AI không nhận yêu cầu.")
    while not operation.get("done"):
        if waited >= MAX_WAIT:
            raise RuntimeError("Video AI chạy quá lâu, đã dừng chờ.")
        time.sleep(POLL_EVERY)
        waited += POLL_EVERY
        operation = request_json(f"{BASE}{name}", headers={"x-goog-api-key": _key()}, timeout=60)
    if operation.get("error"):
        raise RuntimeError("Video AI báo lỗi: " + str(operation["error"].get("message", ""))[:300])
    response = operation.get("response") or {}
    samples = (response.get("generateVideoResponse") or response).get("generatedSamples") or \
        response.get("videos") or []
    if not samples:
        raise RuntimeError("Video AI không trả về video (có thể bị bộ lọc nội dung chặn).")
    video = samples[0].get("video", samples[0])
    if video.get("bytesBase64Encoded"):
        return base64.b64decode(video["bytesBase64Encoded"])
    req = urllib.request.Request(video["uri"], headers={"x-goog-api-key": _key()})
    with urllib.request.urlopen(req, timeout=300) as res:
        return res.read()
