"""Cơ sở dữ liệu SQLite: data/khoiarc.db.

Mọi truy cập dữ liệu có cấu trúc (nhân viên, khách hàng) đi qua module này, để sau này đổi sang
PostgreSQL chỉ cần sửa ở đây. Ảnh và tài liệu vẫn để dạng file; bảng chỉ lưu đường dẫn nếu cần.
Lần đầu mở, dữ liệu cũ trong users.json và agent/leads.json được tự chuyển vào và đổi tên file cũ.
"""
import json
import sqlite3
import threading
from contextlib import contextmanager

from . import config

_ready, _ready_lock = set(), threading.Lock()

# Mỗi phần tử là một bước nâng cấp; chỉ thêm vào cuối, không sửa bước cũ.
MIGRATIONS = [
    """
    CREATE TABLE users (
        name TEXT PRIMARY KEY,
        role TEXT NOT NULL CHECK (role IN ('admin', 'editor')),
        salt TEXT NOT NULL,
        hash TEXT NOT NULL,
        full_name TEXT NOT NULL DEFAULT '',
        phone TEXT NOT NULL DEFAULT '',
        email TEXT NOT NULL DEFAULT '',
        position TEXT NOT NULL DEFAULT '',
        joined_on TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'locked', 'left')),
        created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
        last_login_at TEXT NOT NULL DEFAULT '',
        last_login_ip TEXT NOT NULL DEFAULT ''
    );
    CREATE TABLE login_history (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL,
        at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
        ip TEXT NOT NULL DEFAULT '',
        success INTEGER NOT NULL
    );
    CREATE INDEX login_history_name ON login_history (name, id);
    CREATE TABLE leads (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL DEFAULT '',
        phone TEXT NOT NULL DEFAULT '',
        need TEXT NOT NULL DEFAULT '',
        source TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'new' CHECK (status IN ('new', 'contacted', 'won', 'lost')),
        link TEXT NOT NULL DEFAULT '',
        last_message TEXT NOT NULL DEFAULT '',
        first_seen TEXT NOT NULL,
        last_seen TEXT NOT NULL
    );
    CREATE INDEX leads_last_seen ON leads (last_seen);
    """,
    # 2: phiên đăng nhập lưu bền, khởi động lại server không đăng xuất ai. Chỉ lưu mã băm của token.
    """
    CREATE TABLE sessions (
        token_hash TEXT PRIMARY KEY,
        name TEXT NOT NULL REFERENCES users (name) ON DELETE CASCADE,
        created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
        last_seen TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
        ip TEXT NOT NULL DEFAULT ''
    );
    CREATE INDEX sessions_name ON sessions (name);
    """,
    # 3: lịch nội dung. Mỗi dòng là một bài dự kiến; draft là bản nháp đã tạo từ dòng đó.
    """
    CREATE TABLE calendar (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        day TEXT NOT NULL,
        pillar TEXT NOT NULL DEFAULT '',
        title TEXT NOT NULL,
        brief TEXT NOT NULL DEFAULT '',
        style TEXT NOT NULL,
        space TEXT NOT NULL,
        draft TEXT NOT NULL DEFAULT '',
        created_by TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
    );
    CREATE INDEX calendar_day ON calendar (day);
    """,
]


def path():
    return config.DRAFTS.parent / "khoiarc.db"


def _open():
    target = path()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(target, timeout=30, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn


def _prepare(conn):
    conn.execute("PRAGMA journal_mode = WAL")  # đọc không chặn ghi
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    for number, sql in enumerate(MIGRATIONS[version:], version + 1):
        try:  # cả bước nâng cấp trong một giao dịch: lỗi thì không đổi gì
            conn.executescript(f"BEGIN IMMEDIATE;\n{sql}\nPRAGMA user_version = {number};\nCOMMIT;")
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
    _import_json(conn)


def _import_json(conn):
    """Chuyển dữ liệu từ các file JSON cũ (chỉ chạy một lần, khi file cũ còn)."""
    base = config.DRAFTS.parent
    users = base / "users.json"
    if users.exists():
        with transaction(conn):
            for name, u in json.loads(users.read_text(encoding="utf-8")).items():
                conn.execute("INSERT OR IGNORE INTO users (name, role, salt, hash) VALUES (?, ?, ?, ?)",
                             (name, u["role"], u["salt"], u["hash"]))
        users.rename(users.with_name("users.json.migrated"))
    leads = base / "agent" / "leads.json"
    if leads.exists():
        with transaction(conn):
            for lead in json.loads(leads.read_text(encoding="utf-8")).values():
                conn.execute(
                    "INSERT OR IGNORE INTO leads (id, name, phone, need, source, status, link, last_message,"
                    " first_seen, last_seen) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    tuple(lead.get(k, "") for k in ("id", "name", "phone", "need", "source")) +
                    (lead.get("status") or "new", lead.get("link", ""), lead.get("last_message", ""),
                     lead["first_seen"], lead["last_seen"]))
        leads.rename(leads.with_name("leads.json.migrated"))


@contextmanager
def transaction(conn):
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


@contextmanager
def connect():
    """Mở kết nối (mỗi lần gọi một kết nối, an toàn giữa các luồng)."""
    conn = _open()
    try:
        key = str(path())
        if key not in _ready:
            with _ready_lock:
                if key not in _ready:
                    _prepare(conn)
                    _ready.add(key)
        yield conn
    finally:
        conn.close()


def rows(sql, params=()):
    with connect() as conn:
        return [dict(r) for r in conn.execute(sql, params)]


def one(sql, params=()):
    found = rows(sql, params)
    return found[0] if found else None


def run(sql, params=()):
    """Một câu lệnh ghi. Trả về số dòng bị ảnh hưởng."""
    with connect() as conn, transaction(conn):
        return conn.execute(sql, params).rowcount
