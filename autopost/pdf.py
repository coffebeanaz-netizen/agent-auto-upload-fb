"""Tách ảnh từ PDF người dùng tải lên, lưu tạm trong data/uploads."""
import hashlib
import re
import secrets
import shutil
import threading
import time

from . import config

MAX_PDF = 100 * 1024 * 1024
MAX_PAGES, MAX_FOUND = 200, 60
MIN_SIDE, MAX_SIDE, MAX_PIXELS = 400, 2048, 80_000_000
KEEP_SECONDS = 24 * 3600
_pdfium_lock = threading.Lock()  # PDFium không chạy được trên nhiều luồng


def _root():
    return config.DRAFTS.parent / "uploads"


def create(owner):
    """Tạo thư mục cho một lần tải lên, đồng thời dọn các thư mục quá 24 giờ."""
    root = _root()
    root.mkdir(parents=True, exist_ok=True)
    for old in root.iterdir():
        if time.time() - old.stat().st_mtime > KEEP_SECONDS:
            shutil.rmtree(old, ignore_errors=True)
    folder = root / secrets.token_hex(16)
    folder.mkdir()
    (folder / "owner.txt").write_text(owner, encoding="utf-8")
    return folder


def image_path(upload, image, owner):
    folder = _root() / upload
    if (not re.fullmatch(r"[0-9a-f]{32}", upload) or not re.fullmatch(r"photo-\d{3}\.jpg", image)
            or not (folder / image).is_file()
            or (folder / "owner.txt").read_text(encoding="utf-8") != owner):
        raise FileNotFoundError("Không tìm thấy ảnh. Hãy tải lại file PDF.")
    return folder / image


def extract(path):
    """Lưu các ảnh đủ lớn trong PDF thành JPEG cạnh file, trả về tên theo thứ tự trang."""
    try:
        import pypdfium2 as pdfium
        from PIL import Image
    except ImportError:
        raise RuntimeError("Máy chủ thiếu thư viện đọc PDF. Xem phần cài đặt trong README.") from None
    names, seen = [], set()

    def keep(bitmap):
        image = bitmap.to_pil().convert("RGB")
        image.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
        digest = hashlib.sha256(image.tobytes()).digest()
        if digest not in seen:
            seen.add(digest)
            name = f"photo-{len(names) + 1:03}.jpg"
            image.save(path.parent / name, quality=92)
            names.append(name)

    with _pdfium_lock:
        try:
            document = pdfium.PdfDocument(path)
        except pdfium.PdfiumError:
            raise ValueError("Không đọc được PDF. File có thể bị hỏng hoặc có mật khẩu.") from None
        try:
            pages = min(len(document), MAX_PAGES)
            for number in range(pages):
                page = document[number]
                for item in page.get_objects(filter=[pdfium.raw.FPDF_PAGEOBJ_IMAGE]):
                    if len(names) >= MAX_FOUND:
                        break
                    try:
                        width, height = item.get_px_size()
                        if min(width, height) >= MIN_SIDE and width * height <= MAX_PIXELS:
                            keep(item.get_bitmap())
                    except (pdfium.PdfiumError, OSError, ValueError):
                        continue  # bỏ qua ảnh hỏng, vẫn lấy các ảnh khác
                page.close()
            if not names:  # bản vẽ vector: dùng ảnh chụp từng trang
                for number in range(min(pages, MAX_FOUND)):
                    page = document[number]
                    keep(page.render(scale=MAX_SIDE / max(page.get_size())))
                    page.close()
        finally:
            document.close()
    return names
