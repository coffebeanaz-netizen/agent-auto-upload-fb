"""Đọc cấu hình từ .env và biến môi trường (biến môi trường được ưu tiên)."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DRAFTS = ROOT / "data" / "drafts"


def load_env(path=ROOT / ".env"):
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def get(key, default=None):
    value = os.environ.get(key) or default
    if value is None:
        raise RuntimeError(f"Thiếu {key} trong file .env")
    return value
