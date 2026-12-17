"""Nhân viên (bảng users trong data/khoiarc.db) và phiên đăng nhập (trong bộ nhớ)."""
import hashlib
import hmac
import re
import secrets
import threading
import time
from datetime import datetime

from . import db

ROLES = ("admin", "editor")
STATUSES = ("active", "locked", "left")       # đang làm, tạm khóa, đã nghỉ
PROFILE = ("full_name", "phone", "email", "position", "joined_on")
# Phiên không hết hạn. Cookie đặt 400 ngày (mức tối đa trình duyệt cho phép) và được gia hạn mỗi lần
# mở trang, nên người dùng thường xuyên không phải đăng nhập lại.
SESSION_SECONDS = 400 * 24 * 3600
TOUCH_EVERY = 3600                              # cập nhật "lần cuối dùng" tối đa 1 lần/giờ
MAX_FAILURES, FAILURE_WINDOW = 5, 300
HISTORY_KEEP = 200                              # số lần đăng nhập giữ lại mỗi người
_lock = threading.RLock()
_failures = {}


def users():
    """{tên: hồ sơ} của mọi nhân viên, kể cả đã khóa hoặc đã nghỉ."""
    return {u["name"]: u for u in db.rows("SELECT * FROM users ORDER BY status, name")}


def public(user):
    """Hồ sơ không kèm mật khẩu băm."""
    return {k: v for k, v in user.items() if k not in ("salt", "hash")}


def _hash(password, salt):
    return hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1).hex()


def _token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def _end_sessions(name):
    db.run("DELETE FROM sessions WHERE name = ?", (name,))


def _check_admin_left(conn):
    if not conn.execute("SELECT 1 FROM users WHERE role = 'admin' AND status = 'active'").fetchone():
        raise ValueError("Cần giữ lại ít nhất một quản trị viên đang làm việc.")


def _clean_profile(profile):
    value = {k: str(profile.get(k) or "").strip()[:120] for k in PROFILE if k in profile}
    if value.get("email") and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value["email"]):
        raise ValueError("Email không hợp lệ.")
    if value.get("phone") and not re.fullmatch(r"[0-9+ .()-]{8,20}", value["phone"]):
        raise ValueError("Số điện thoại không hợp lệ.")
    if value.get("joined_on") and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value["joined_on"]):
        raise ValueError("Ngày vào làm không hợp lệ.")
    return value


def save_user(name, password, role, first=False, profile=None, status=None):
    """Tạo nhân viên, hoặc cập nhật người đã có.

    Người mới bắt buộc có mật khẩu. Người cũ: mật khẩu trống thì giữ nguyên.
    `first` chỉ chạy khi chưa có ai (tạo quản trị viên đầu tiên).
    """
    if not re.fullmatch(r"[a-z0-9._-]{3,30}", name):
        raise ValueError("Tên đăng nhập gồm 3-30 ký tự: chữ thường không dấu, số, dấu . _ -")
    if password and not 8 <= len(password) <= 200:
        raise ValueError("Mật khẩu cần từ 8 đến 200 ký tự.")
    if role not in ROLES:
        raise ValueError("Vai trò không hợp lệ.")
    if status is not None and status not in STATUSES:
        raise ValueError("Trạng thái không hợp lệ.")
    fields = _clean_profile(profile or {})
    with db.connect() as conn, db.transaction(conn):
        exists = conn.execute("SELECT role FROM users WHERE name = ?", (name,)).fetchone()
        if first and conn.execute("SELECT 1 FROM users").fetchone():
            raise ValueError("Đã có tài khoản quản trị.")
        if not exists and not password:
            raise ValueError("Nhân viên mới cần có mật khẩu.")
        fields.update(role=role, **({"status": status} if status else {}))
        if password:
            salt = secrets.token_hex(16)
            fields.update(salt=salt, hash=_hash(password, salt))
        if exists:
            conn.execute(f"UPDATE users SET {', '.join(f'{k} = ?' for k in fields)} WHERE name = ?",
                         (*fields.values(), name))
        else:
            conn.execute(f"INSERT INTO users (name, {', '.join(fields)}) VALUES (?{', ?' * len(fields)})",
                         (name, *fields.values()))
        _check_admin_left(conn)
    if password or status in ("locked", "left") or (exists and exists["role"] != role):
        _end_sessions(name)  # đổi mật khẩu, vai trò hay khóa: phải đăng nhập lại


def delete_user(name):
    with db.connect() as conn, db.transaction(conn):
        if not conn.execute("DELETE FROM users WHERE name = ?", (name,)).rowcount:
            raise ValueError("Không tìm thấy tài khoản.")
        _check_admin_left(conn)
    _end_sessions(name)


def _record(name, ip, success):
    with db.connect() as conn, db.transaction(conn):
        conn.execute("INSERT INTO login_history (name, ip, success) VALUES (?, ?, ?)", (name, ip, int(success)))
        conn.execute("DELETE FROM login_history WHERE name = ? AND id NOT IN (SELECT id FROM login_history "
                     "WHERE name = ? ORDER BY id DESC LIMIT ?)", (name, name, HISTORY_KEEP))
        if success:
            conn.execute("UPDATE users SET last_login_at = ?, last_login_ip = ? WHERE name = ?",
                         (datetime.now().isoformat(sep=" ", timespec="seconds"), ip, name))


def login_history(name, limit=50):
    return db.rows("SELECT at, ip, success FROM login_history WHERE name = ? ORDER BY id DESC LIMIT ?",
                   (name, limit))


def login(name, password, address):
    """Trả về token phiên, hoặc None nếu sai. PermissionError khi sai quá nhiều lần hoặc bị khóa."""
    now, key = time.time(), (name, address)
    with _lock:
        for k in [k for k, v in _failures.items() if now - v[-1] > FAILURE_WINDOW]:
            del _failures[k]
        if len(_failures.get(key, [])) >= MAX_FAILURES:
            raise PermissionError("Sai quá nhiều lần. Thử lại sau 5 phút.")
    user = db.one("SELECT * FROM users WHERE name = ?", (name,))
    actual = _hash(password, user["salt"] if user else "00" * 16)
    if not user or not hmac.compare_digest(actual, user["hash"]):
        with _lock:
            _failures.setdefault(key, []).append(now)
        if user:
            _record(name, address, False)
        return None
    if user["status"] != "active":
        _record(name, address, False)
        raise PermissionError("Tài khoản đã bị khóa. Hãy liên hệ quản trị viên.")
    _record(name, address, True)
    with _lock:
        _failures.pop(key, None)
    token = secrets.token_urlsafe(32)
    db.run("INSERT INTO sessions (token_hash, name, ip) VALUES (?, ?, ?)", (_token_hash(token), name, address))
    return token


def current_user(token):
    if not token:
        return None
    row = db.one("SELECT u.name, u.role, u.status, u.full_name, s.last_seen FROM sessions s "
                 "JOIN users u ON u.name = s.name WHERE s.token_hash = ?", (_token_hash(token),))
    if not row or row["status"] != "active":
        return None
    now = datetime.now()
    if (now - datetime.fromisoformat(row["last_seen"])).total_seconds() > TOUCH_EVERY:
        db.run("UPDATE sessions SET last_seen = ? WHERE token_hash = ?",
               (now.isoformat(sep=" ", timespec="seconds"), _token_hash(token)))
    return {"name": row["name"], "role": row["role"], "full_name": row["full_name"]}


def logout(token):
    db.run("DELETE FROM sessions WHERE token_hash = ?", (_token_hash(token),))
