"""Tài khoản (data/users.json) và phiên đăng nhập (trong bộ nhớ)."""
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time

from . import config

ROLES = ("admin", "editor")
SESSION_SECONDS = 12 * 3600
MAX_FAILURES, FAILURE_WINDOW = 5, 300
_lock = threading.RLock()
_sessions = {}
_failures = {}


def _path():
    return config.DRAFTS.parent / "users.json"


def users():
    with _lock:
        path = _path()
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _write(data):
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _hash(password, salt):
    return hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1).hex()


def _end_sessions(name):
    for token in [t for t, (user, _) in _sessions.items() if user == name]:
        del _sessions[token]


def _require_admin(data):
    if not any(u["role"] == "admin" for u in data.values()):
        raise ValueError("Cần giữ lại ít nhất một quản trị viên.")


def save_user(name, password, role, first=False):
    """Tạo tài khoản hoặc đặt lại mật khẩu. `first` chỉ chạy khi chưa có ai."""
    if not re.fullmatch(r"[a-z0-9._-]{3,30}", name):
        raise ValueError("Tên đăng nhập gồm 3-30 ký tự: chữ thường không dấu, số, dấu . _ -")
    if not 8 <= len(password) <= 200:
        raise ValueError("Mật khẩu cần từ 8 đến 200 ký tự.")
    if role not in ROLES:
        raise ValueError("Vai trò không hợp lệ.")
    salt = secrets.token_hex(16)
    entry = {"role": role, "salt": salt, "hash": _hash(password, salt)}
    with _lock:
        data = users()
        if first and data:
            raise ValueError("Đã có tài khoản quản trị.")
        data[name] = entry
        _require_admin(data)
        _write(data)
        _end_sessions(name)


def delete_user(name):
    with _lock:
        data = users()
        if data.pop(name, None) is None:
            raise ValueError("Không tìm thấy tài khoản.")
        _require_admin(data)
        _write(data)
        _end_sessions(name)


def login(name, password, address):
    """Trả về token phiên, hoặc None nếu sai. PermissionError khi sai quá nhiều lần."""
    now, key = time.time(), (name, address)
    with _lock:
        for k in [k for k, v in _failures.items() if now - v[-1] > FAILURE_WINDOW]:
            del _failures[k]
        if len(_failures.get(key, [])) >= MAX_FAILURES:
            raise PermissionError("Sai quá nhiều lần. Thử lại sau 5 phút.")
    user = users().get(name)
    actual = _hash(password, user["salt"] if user else "00" * 16)
    with _lock:
        if not user or not hmac.compare_digest(actual, user["hash"]):
            _failures.setdefault(key, []).append(now)
            return None
        _failures.pop(key, None)
        for t in [t for t, (_, end) in _sessions.items() if end < now]:
            del _sessions[t]
        token = secrets.token_urlsafe(32)
        _sessions[token] = (name, now + SESSION_SECONDS)
        return token


def current_user(token):
    with _lock:
        name, end = _sessions.get(token, (None, 0))
        user = users().get(name) if end > time.time() else None
        return {"name": name, "role": user["role"]} if user else None


def logout(token):
    with _lock:
        _sessions.pop(token, None)
