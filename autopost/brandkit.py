"""Bộ nhận diện thương hiệu: giọng văn, từ cấm, chữ ký, hashtag cố định, màu nhấn.

Khai báo một lần trên giao diện (data/brandkit.json); mọi chức năng viết bài đều tuân theo.
"""
import json
import re
import threading

from . import config

DEFAULTS = {
    "self_name": "KHÓI",            # thương hiệu tự xưng
    "customer_name": "anh/chị",     # gọi khách
    "tone": "Chuyên nghiệp, ấm áp, rõ ràng; không phô trương, không sáo rỗng.",
    "preferred_words": "",          # mỗi dòng/dấu phẩy một cụm
    "banned_words": "giá rẻ, rẻ nhất, số 1, cam kết 100%, tốt nhất",
    "market_price": "",             # phí thiết kế phổ biến trên thị trường, để so sánh trong bài
    "offer": "",                    # gói thiết kế gồm những gì, mỗi dòng một quyền lợi có thật
    "signature": "",                # chữ ký cuối bài: hotline, địa chỉ, website
    "hashtags": "#KHOIArchitects",  # luôn có ở cuối bài
    "accent": "#8c5a35",            # màu nhấn cho khung ảnh, ảnh bìa, video
}
LIMITS = {"self_name": 40, "customer_name": 40, "tone": 500, "preferred_words": 1000,
          "banned_words": 1000, "offer": 1000, "market_price": 100, "signature": 600, "hashtags": 300, "accent": 7}
_lock = threading.Lock()


def _path():
    return config.DRAFTS.parent / "brandkit.json"


def load():
    try:
        saved = json.loads(_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    return {**DEFAULTS, **{k: v for k, v in saved.items() if k in DEFAULTS and isinstance(v, str)}}


def save(changes):
    value = load()
    for key, limit in LIMITS.items():
        if key in changes:
            text = str(changes[key] or "").strip()
            if len(text) > limit:
                raise ValueError(f"Mục {key} quá dài (tối đa {limit} ký tự).")
            value[key] = text
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", value["accent"]):
        raise ValueError("Màu nhấn phải có dạng #RRGGBB.")
    tags = value["hashtags"].split()
    if any(not re.fullmatch(r"#\w+", t) for t in tags):
        raise ValueError("Hashtag phải bắt đầu bằng # và không có dấu cách bên trong.")
    with _lock:
        _path().parent.mkdir(parents=True, exist_ok=True)
        _path().write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    return value


def words(text):
    return [w.strip() for w in re.split(r"[,\n;]", text) if w.strip()]


def prompt_rules(kit=None):
    """Đoạn dặn thêm vào mọi prompt viết bài."""
    kit = kit or load()
    lines = [f"Bộ nhận diện thương hiệu: tự xưng là \"{kit['self_name']}\", gọi khách là \"{kit['customer_name']}\". "
             f"Giọng văn: {kit['tone']}"]
    if words(kit["preferred_words"]):
        lines.append("Ưu tiên dùng các cụm: " + ", ".join(words(kit["preferred_words"])) + ".")
    if words(kit["banned_words"]):
        lines.append("Tuyệt đối không dùng các từ/cụm: " + ", ".join(words(kit["banned_words"])) + ".")
    if kit["signature"]:
        lines.append("Không tự viết phần liên hệ/chữ ký cuối bài; hệ thống sẽ tự thêm.")
    return "\n".join(lines)


def banned_found(message, kit=None):
    kit = kit or load()
    low = message.lower()
    return [w for w in words(kit["banned_words"]) if w.lower() in low]


def finish(message, kit=None):
    """Gắn chữ ký và hashtag cố định vào cuối bài (không lặp nếu đã có)."""
    kit = kit or load()
    text = message.rstrip()
    if kit["signature"] and kit["signature"] not in text:
        text += "\n\n" + kit["signature"]
    missing = [t for t in kit["hashtags"].split() if t.lower() not in text.lower()]
    if missing:
        text += "\n" + " ".join(missing)
    return text


def accent_rgb(kit=None):
    value = (kit or load())["accent"].lstrip("#")
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))
