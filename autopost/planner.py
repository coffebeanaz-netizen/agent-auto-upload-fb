"""Lịch nội dung: AI lên kế hoạch bài đăng theo tuần, mỗi ô bấm một nút là tạo bản nháp."""
import os
from datetime import date, timedelta

from . import db, gemini, studio

MAX_WEEKS, MAX_PER_WEEK = 4, 7
# Nhóm nội dung và tỷ lệ gợi ý, để Page không chỉ toàn khoe công trình.
PILLARS = {
    "showcase": "Công trình, phối cảnh",
    "tips": "Kiến thức, mẹo thiết kế",
    "behind": "Hậu trường, quy trình làm việc",
    "offer": "Ưu đãi, kêu gọi liên hệ",
}
MIX = "khoảng 40% showcase, 30% tips, 20% behind, 10% offer"

PLAN_PROMPT = """Bạn là trưởng phòng nội dung của một studio kiến trúc và nội thất ở Việt Nam.
Lên lịch {total} bài Facebook cho các ngày sau (mỗi ngày đúng một bài, đúng thứ tự): {days}.

Thương hiệu: {brand}
Bảng giá (chỉ nhắc ở bài offer, không tự tính tổng): {price}
Trọng tâm tháng này (có thể trống): {focus}
Các bài đã có gần đây, tránh lặp ý: {recent}

Yêu cầu:
- Nhóm nội dung (pillar) theo tỷ lệ {mix}. Không để hai bài liền nhau cùng nhóm nếu tránh được.
- Mỗi bài một ý cụ thể, hấp dẫn, hữu ích cho người sắp làm nhà (ví dụ "Nhà phố 4x15 m: bố trí cầu thang
  để nhà sáng hơn", "3 sai lầm khi chọn đá bếp"). Không chung chung kiểu "Mẫu phòng khách đẹp".
- Đổi phong cách và không gian giữa các bài cho đa dạng.
- brief: 2-3 câu dặn người viết: góc tiếp cận, ý chính, lời kêu gọi cuối bài.

Trả về JSON: {{"items": [{{"day": "YYYY-MM-DD", "pillar": một trong {pillars},
"title": "tiêu đề ngắn", "brief": "...", "style": một trong {styles}, "space": một trong {spaces}}}]}}"""


def _days(start, weeks, per_week):
    """Chọn ngày đăng cách đều trong tuần, ví dụ 3 bài/tuần: thứ 2, 4, 6."""
    picks = {1: [2], 2: [1, 4], 3: [0, 2, 4], 4: [0, 2, 4, 6], 5: [0, 1, 2, 3, 4],
             6: [0, 1, 2, 3, 4, 5], 7: list(range(7))}[per_week]
    monday = start - timedelta(days=start.weekday())
    days = [monday + timedelta(weeks=w, days=d) for w in range(weeks) for d in picks]
    return [d for d in days if d >= start]


def plan(start, weeks, per_week, focus, author):
    if not 1 <= weeks <= MAX_WEEKS or not 1 <= per_week <= MAX_PER_WEEK:
        raise ValueError(f"Tối đa {MAX_WEEKS} tuần, mỗi tuần 1-{MAX_PER_WEEK} bài.")
    days = _days(start, weeks, per_week)
    if not days:
        raise ValueError("Không còn ngày nào trong khoảng đã chọn.")
    recent = [r["title"] for r in db.rows("SELECT title FROM calendar ORDER BY day DESC LIMIT 30")]
    data = gemini.generate_json(PLAN_PROMPT.format(
        total=len(days), days=", ".join(d.isoformat() for d in days),
        brand=os.environ.get("BRAND_INFO") or "(chưa có)", price=os.environ.get("PRICE_INFO") or "(chưa có)",
        focus=focus or "(không có)", recent="; ".join(recent) or "(chưa có)", mix=MIX,
        pillars=list(PILLARS), styles=list(studio.STYLES), spaces=list(studio.SPACES)))
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list) or not items:
        raise RuntimeError("Gemini chưa trả về lịch. Hãy thử lại.")
    rows = []
    for day, item in zip(days, items):  # dùng ngày của mình, không tin ngày AI trả về
        if not isinstance(item, dict) or not str(item.get("title", "")).strip():
            continue
        rows.append((day.isoformat(), item.get("pillar") if item.get("pillar") in PILLARS else "showcase",
                     str(item["title"]).strip()[:200], str(item.get("brief", "")).strip()[:1000],
                     item.get("style") if item.get("style") in studio.STYLES else "modern",
                     item.get("space") if item.get("space") in studio.SPACES else "home", author))
    with db.connect() as conn, db.transaction(conn):
        conn.executemany("INSERT INTO calendar (day, pillar, title, brief, style, space, created_by)"
                         " VALUES (?, ?, ?, ?, ?, ?, ?)", rows)
    return len(rows)


def items(start=None):
    start = start or (date.today() - timedelta(days=7))
    return db.rows("SELECT * FROM calendar WHERE day >= ? ORDER BY day, id", (start.isoformat(),))


def get(item_id):
    item = db.one("SELECT * FROM calendar WHERE id = ?", (item_id,))
    if not item:
        raise FileNotFoundError("Không tìm thấy bài trong lịch.")
    return item


def update(item_id, title, brief, day):
    get(item_id)
    if not title:
        raise ValueError("Tiêu đề không được trống.")
    db.run("UPDATE calendar SET title = ?, brief = ?, day = ? WHERE id = ?",
           (title, brief, day.isoformat(), item_id))
    return get(item_id)


def add(day, title, brief, pillar, style, space, author):
    if not title:
        raise ValueError("Tiêu đề không được trống.")
    if pillar not in PILLARS or style not in studio.STYLES or space not in studio.SPACES:
        raise ValueError("Lựa chọn không hợp lệ.")
    with db.connect() as conn, db.transaction(conn):
        new_id = conn.execute("INSERT INTO calendar (day, pillar, title, brief, style, space, created_by)"
                              " VALUES (?, ?, ?, ?, ?, ?, ?)",
                              (day.isoformat(), pillar, title, brief, style, space, author)).lastrowid
    return get(new_id)


def delete(item_id):
    if not db.run("DELETE FROM calendar WHERE id = ?", (item_id,)):
        raise FileNotFoundError("Không tìm thấy bài trong lịch.")


def create_draft(item_id, count, author):
    """Chạy trong job nền: viết bài và tạo ảnh theo ô lịch, rồi gắn bản nháp vào ô."""
    item = get(item_id)
    topic = (f"{item['title']}. Nhóm nội dung: {PILLARS[item['pillar']]}. {item['brief']}"
             )[:studio.MAX_TOPIC]
    name = studio.create_post(item["style"], item["space"], "mixed", topic, count, author)
    db.run("UPDATE calendar SET draft = ? WHERE id = ?", (name, item_id))
    return name
