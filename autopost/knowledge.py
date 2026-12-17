"""Kho kiến thức cho agent tư vấn (RAG): tài liệu tải lên, thông tin thương hiệu, bài đã đăng.

Tìm đoạn liên quan bằng BM25 trên từ đơn và cặp từ (tiếng Việt nhiều từ ghép hai âm tiết).
Không cần API embedding, không tốn phí. Kho lớn dần thì có thể đổi sang embedding.
"""
import math
import re
import threading
import zipfile
from collections import Counter

from . import config

KINDS = (".txt", ".md", ".pdf", ".docx")
MAX_FILE = 10 * 1024 * 1024
CHUNK, OVERLAP = 900, 150
_lock = threading.Lock()
_index = {"chunks": [], "df": Counter(), "avg": 1.0, "sources": {}}


def folder():
    path = config.DRAFTS.parent / "knowledge"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _tokens(text):
    words = re.findall(r"\w+", text.lower())
    return words + [f"{a}_{b}" for a, b in zip(words, words[1:])]


def _split(text, source):
    text = re.sub(r"[ \t]+", " ", text).strip()
    parts, start = [], 0
    while start < len(text):
        end = min(len(text), start + CHUNK)
        if end < len(text):  # cắt ở cuối câu hoặc dòng nếu được
            cut = max(text.rfind("\n", start, end), text.rfind(". ", start, end))
            end = cut + 1 if cut > start + CHUNK // 2 else end
        parts.append({"source": source, "text": text[start:end].strip()})
        start = max(end - OVERLAP, start + 1) if end < len(text) else end
    return [p for p in parts if len(p["text"]) > 20]


def read_file(path):
    suffix = path.suffix.lower()
    if suffix in (".txt", ".md"):
        return path.read_text(encoding="utf-8-sig", errors="replace")
    if suffix == ".docx":
        with zipfile.ZipFile(path) as z:
            xml = z.read("word/document.xml").decode("utf-8", "replace")
        xml = re.sub(r"</w:p>", "\n", xml)
        return re.sub(r"<[^>]+>", "", xml)
    if suffix == ".pdf":
        from .pdf import _pdfium_lock
        import pypdfium2 as pdfium
        with _pdfium_lock:
            doc = pdfium.PdfDocument(path)
            try:
                return "\n".join(doc[i].get_textpage().get_text_range() for i in range(min(len(doc), 200)))
            finally:
                doc.close()
    raise ValueError("Chỉ nhận file .txt, .md, .pdf, .docx")


def _documents(page_posts):
    import os
    docs = []
    brand, price = os.environ.get("BRAND_INFO", ""), os.environ.get("PRICE_INFO", "")
    if brand or price:
        docs.append(("Thông tin thương hiệu", f"{brand}\n{price}"))
    for path in sorted(folder().iterdir()):
        if path.suffix.lower() in KINDS:
            try:
                docs.append((f"Tài liệu: {path.name}", read_file(path)))
            except Exception as e:  # file hỏng không làm hỏng cả kho
                docs.append((f"Tài liệu lỗi: {path.name}", ""))
                print(f"Không đọc được {path.name}: {e}", flush=True)
    for post in page_posts:
        if post.get("message"):
            docs.append((f"Bài đã đăng {post.get('created_time', '')[:10]}", post["message"]))
    return docs


def rebuild(page_posts=()):
    """Đọc lại toàn bộ nguồn và lập chỉ mục. Trả về số đoạn theo từng nguồn."""
    chunks = [c for source, text in _documents(page_posts) for c in _split(text, source)]
    df = Counter()
    for c in chunks:
        c["tokens"] = Counter(_tokens(c["text"]))
        c["length"] = sum(c["tokens"].values())
        df.update(c["tokens"].keys())
    with _lock:
        _index.update(chunks=chunks, df=df, sources=Counter(c["source"] for c in chunks),
                      avg=sum(c["length"] for c in chunks) / len(chunks) if chunks else 1.0)
    return dict(_index["sources"])


def search(query, k=5, k1=1.5, b=0.75):
    """Các đoạn liên quan nhất tới câu hỏi, theo điểm BM25."""
    with _lock:
        chunks, df, avg = _index["chunks"], _index["df"], _index["avg"]
    n, terms = len(chunks), set(_tokens(query))
    scored = []
    for c in chunks:
        score = 0.0
        for t in terms:
            tf = c["tokens"].get(t)
            if tf:
                idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
                score += idf * tf * (k1 + 1) / (tf + k1 * (1 - b + b * c["length"] / avg))
        if score > 0:
            scored.append((score, c))
    scored.sort(key=lambda x: -x[0])
    return [{"source": c["source"], "text": c["text"]} for _, c in scored[:k]]


def sources():
    with _lock:
        return dict(_index["sources"])
