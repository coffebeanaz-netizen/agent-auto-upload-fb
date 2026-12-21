"""Máy chủ web nội bộ, chỉ dùng thư viện chuẩn."""
import ipaddress
import json
import re
import secrets
import shutil
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from . import agent, auth, brandkit, facebook, knowledge, notify, pdf, pipeline, planner, reels, scrape, studio, tour, video, video_ai
from . import content as writing

STATIC = Path(__file__).parent / "static"
ASSETS = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
          "/style.css": ("style.css", "text/css"), "/logo.jpg": ("logo.jpg", "image/jpeg"),
          "/logo-mark.jpg": ("logo-mark.jpg", "image/jpeg"), "/favicon.png": ("favicon.png", "image/png"),
          **{f"/{n}": (n, "image/jpeg") for n in ("login-hero.jpg", "login-1.jpg", "login-2.jpg", "login-3.jpg")}}
MAX_BODY = 100_000
JOBS_PER_USER = 2

_pool = ThreadPoolExecutor(max_workers=3)  # số yêu cầu Gemini chạy cùng lúc
_jobs, _jobs_lock = {}, threading.Lock()
_page = {}


class HttpError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def start_job(user, label, func, *args):
    with _jobs_lock:
        running = [j for j in _jobs.values() if j["user"] == user and j["status"] == "running"]
        if len(running) >= JOBS_PER_USER:
            raise HttpError(429, f"Bạn đang có {JOBS_PER_USER} yêu cầu chạy. Chờ xong rồi tạo tiếp.")
        for old in [k for k, j in _jobs.items() if j["status"] != "running"][:-100]:
            del _jobs[old]
        job = {"id": secrets.token_hex(8), "user": user, "label": label,
               "status": "running", "error": "", "draft": ""}
        _jobs[job["id"]] = job

    def run():
        try:
            job["draft"] = func(*args)
            job["status"] = "done"
        except Exception as e:
            if not isinstance(e, (RuntimeError, ValueError, FileNotFoundError)):
                traceback.print_exc()
            job["error"] = str(e) or "Lỗi không xác định."
            job["status"] = "failed"
    _pool.submit(run)
    return {"id": job["id"]}


def day_value(body, key):
    try:
        return date.fromisoformat(text(body, key, 10))
    except ValueError:
        raise ValueError("Ngày không hợp lệ.") from None


def schedule_time(body):
    """Giờ hẹn đăng dạng YYYY-MM-DDTHH:MM (giờ máy chủ). Facebook nhận từ 10 phút đến 30 ngày tới."""
    value = text(body, "scheduled", 20)
    if not value:
        return None
    try:
        moment = datetime.fromisoformat(value).timestamp()
    except ValueError:
        raise ValueError("Giờ hẹn đăng không hợp lệ.") from None
    if not time.time() + 600 <= moment <= time.time() + 30 * 86400:
        raise ValueError("Giờ hẹn phải sau ít nhất 10 phút và trong vòng 30 ngày tới.")
    return moment


def page_name():
    if "name" not in _page:
        try:
            _page["name"] = facebook.page_name()
        except (RuntimeError, KeyError):
            return "Page Facebook"
    return _page["name"]


def choice(body, key, allowed):
    value = body.get(key)
    if not isinstance(value, str) or value not in allowed:
        raise ValueError(f"Lựa chọn không hợp lệ: {key}")
    return value


def text(body, key, limit):
    value = body.get(key, "")
    if not isinstance(value, str) or len(value) > limit:
        raise ValueError(f"Nội dung không hợp lệ hoặc quá dài: {key}")
    return value.strip()


MAX_REFS = 4  # số ảnh mẫu tối đa đưa vào Gemini


def staff_list():
    """Nhân viên kèm thống kê: bài đã tạo, bài của mình đã đăng, bài đã duyệt đăng."""
    drafts = studio.list_drafts()
    result = []
    for name, u in auth.users().items():
        mine = [d for d in drafts if d["author"] == name]
        result.append({**auth.public(u), "stats": {
            "created": len(mine), "published": sum(d["status"] == "published" for d in mine),
            "approved": sum(d["approved_by"] == name and d["status"] == "published" for d in drafts)}})
    return result


def upload_folder(upload, owner):
    folder = pdf._root() / upload
    if (not re.fullmatch(r"[0-9a-f]{32}", upload) or not (folder / "owner.txt").is_file()
            or (folder / "owner.txt").read_text(encoding="utf-8") != owner):
        raise FileNotFoundError("Không tìm thấy ảnh đã tải. Hãy tải lại.")
    return folder


def upload_images(folder):
    return sorted(f.name for f in folder.iterdir() if re.fullmatch(r"photo-\d{3}\.jpg", f.name))


class Handler(BaseHTTPRequestHandler):
    server_version, sys_version = "AutoPost", ""
    timeout = 60

    def log_message(self, fmt, *args):
        pass

    def send(self, status, data, content_type="application/json", headers=()):
        self.send_response(status)
        charset = "" if content_type.startswith(("image/", "video/", "audio/")) else "; charset=utf-8"
        for key, value in (("Content-Type", content_type + charset),
                           ("Content-Length", str(len(data))),
                           ("X-Content-Type-Options", "nosniff"),
                           ("X-Frame-Options", "DENY"), ("Referrer-Policy", "no-referrer"),
                           ("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'"),
                           *headers):
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(data)

    def send_json(self, value, status=200, headers=()):
        self.send(status, json.dumps(value, ensure_ascii=False).encode(),
                  headers=(("Cache-Control", "no-store"), *headers))

    # Sau Cloudflare Tunnel hoặc Caddy, mọi yêu cầu đến từ 127.0.0.1 kèm header của proxy.
    PROXY_HEADERS = ("CF-Connecting-IP", "X-Forwarded-For", "X-Real-IP", "Forwarded")

    def proxied(self):
        return any(self.headers.get(h) for h in self.PROXY_HEADERS)

    def client_ip(self):
        """IP thật của người dùng. Chỉ tin header proxy khi yêu cầu đến từ chính máy chủ."""
        direct = self.client_address[0]
        if not ipaddress.ip_address(direct).is_loopback:
            return direct
        forwarded = (self.headers.get("CF-Connecting-IP") or self.headers.get("X-Real-IP")
                     or (self.headers.get("X-Forwarded-For") or "").split(",")[0]).strip()
        try:
            return str(ipaddress.ip_address(forwarded))
        except ValueError:
            return "proxy" if self.proxied() else direct

    def is_local(self):
        """Người dùng ngồi tại máy chủ: kết nối trực tiếp từ 127.0.0.1, không qua proxy."""
        return ipaddress.ip_address(self.client_address[0]).is_loopback and not self.proxied()

    def secure(self):
        return (self.headers.get("X-Forwarded-Proto") == "https"
                or "https" in (self.headers.get("CF-Visitor") or ""))

    def token(self):
        try:
            cookie = SimpleCookie(self.headers.get("Cookie", ""))
        except CookieError:
            return ""
        return cookie["session"].value if "session" in cookie else ""

    def body_size(self, limit):
        # Header riêng buộc trình duyệt kiểm tra CORS, nên trang lạ không gửi lệnh thay được.
        if self.headers.get("X-AutoPost") != "1":
            raise HttpError(403, "Yêu cầu không hợp lệ.")
        size = int(self.headers.get("Content-Length") or 0)
        if not 0 <= size <= limit:
            raise HttpError(413, f"Nội dung quá lớn, tối đa {limit // 1_000_000 or 1} MB.")
        return size

    def upload_pdf(self):
        size, user = self.body_size(pdf.MAX_PDF), auth.current_user(self.token())
        if not user:
            raise HttpError(401, "Phiên đăng nhập đã hết. Hãy đăng nhập lại.")
        folder = pdf.create(user["name"])
        source = folder / "source.pdf"
        try:
            with source.open("wb") as out:
                while size:
                    chunk = self.rfile.read(min(size, 1 << 20))
                    if not chunk:
                        raise ValueError("File tải lên bị gián đoạn.")
                    out.write(chunk)
                    size -= len(chunk)
            images = pdf.extract(source)
            if not images:
                raise ValueError("Không tìm thấy ảnh nào trong PDF.")
        except Exception:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        source.unlink()
        self.send_json({"id": folder.name, "images": images})

    def upload_image(self):
        """Ảnh chụp màn hình bài mẫu. Thêm vào lần tải lên `id` nếu có, không thì tạo mới."""
        size, user = self.body_size(scrape.MAX_IMAGE), auth.current_user(self.token())
        if not user:
            raise HttpError(401, "Phiên đăng nhập đã hết. Hãy đăng nhập lại.")
        if not self.headers.get("Content-Type", "").startswith("image/"):
            raise ValueError("Chỉ nhận ảnh JPG hoặc PNG.")
        data = self.rfile.read(size)
        if len(data) != size:
            raise ValueError("File tải lên bị gián đoạn.")
        upload = parse_qs(urlsplit(self.path).query).get("id", [""])[0]
        folder = upload_folder(upload, user["name"]) if upload else pdf.create(user["name"])
        if not scrape.save_image(folder, data):
            raise ValueError(f"Ảnh hỏng hoặc nhỏ hơn {scrape.MIN_SIDE} px.")
        self.send_json({"id": folder.name, "images": upload_images(folder)})

    def upload_knowledge(self):
        size, user = self.body_size(knowledge.MAX_FILE), auth.current_user(self.token())
        if not user or user["role"] != "admin":
            raise HttpError(403, "Chỉ quản trị viên được làm việc này.")
        name = Path(parse_qs(urlsplit(self.path).query).get("name", [""])[0]).name.strip()
        if not re.fullmatch(r"[\w .()-]{1,120}", name) or Path(name).suffix.lower() not in knowledge.KINDS:
            raise ValueError("Tên file không hợp lệ. Chỉ nhận .txt, .md, .pdf, .docx")
        data = self.rfile.read(size)
        target = knowledge.folder() / name
        target.write_bytes(data)
        try:
            knowledge.read_file(target)
        except Exception:
            target.unlink()
            raise ValueError("Không đọc được nội dung file này.") from None
        self.send_json({"sources": agent.reindex()})

    def upload_music(self):
        size, user = self.body_size(video.MAX_MUSIC), auth.current_user(self.token())
        if not user:
            raise HttpError(401, "Phiên đăng nhập đã hết. Hãy đăng nhập lại.")
        name = Path(parse_qs(urlsplit(self.path).query).get("name", [""])[0]).name.strip()
        data = self.rfile.read(size)
        if len(data) != size:
            raise ValueError("File tải lên bị gián đoạn.")
        self.send_json({"music": video.save_music(name, data)})

    def body(self):
        size = self.body_size(MAX_BODY)
        value = json.loads(self.rfile.read(size) or b"{}")
        if not isinstance(value, dict):
            raise ValueError("Yêu cầu không hợp lệ.")
        return value

    def do_GET(self):
        self.handle_request("GET")

    def do_POST(self):
        self.handle_request("POST")

    def handle_request(self, method):
        try:
            path = unquote(urlsplit(self.path).path)
            if method == "GET" and path in ASSETS:
                name, kind = ASSETS[path]
                self.send(200, (STATIC / name).read_bytes(), kind,
                          headers=(("Cache-Control", "no-cache"),))
                return
            if (method, path) == ("POST", "/api/pdfs"):
                self.upload_pdf()
                return
            if (method, path) == ("POST", "/api/refs/image"):
                self.upload_image()
                return
            if (method, path) == ("POST", "/api/knowledge"):
                self.upload_knowledge()
                return
            if (method, path) == ("POST", "/api/music"):
                self.upload_music()
                return
            self.route(method, path, self.body() if method == "POST" else {})
        except HttpError as e:
            self.send_json({"error": str(e)}, e.status)
        except FileNotFoundError as e:
            self.send_json({"error": "Không tìm thấy dữ liệu." if e.errno else str(e)}, 404)
        except studio.Conflict as e:
            self.send_json({"error": str(e)}, 409)
        except ValueError as e:
            self.send_json({"error": str(e)}, 400)
        except RuntimeError as e:
            self.send_json({"error": str(e)}, 502)
        except (ConnectionError, TimeoutError):
            pass
        except Exception:
            traceback.print_exc()
            self.send_json({"error": "Lỗi máy chủ."}, 500)

    def route(self, method, path, body):
        local = self.is_local()
        if (method, path) == ("GET", "/api/me"):
            user = auth.current_user(self.token())
            # Mỗi lần mở trang gia hạn cookie thêm 400 ngày: phiên không bao giờ tự hết.
            self.send_json({"user": user, "setup": local and not auth.users()},
                           headers=(("Set-Cookie", self.session_cookie(self.token())),) if user else ())
            return
        if (method, path) in (("POST", "/api/login"), ("POST", "/api/setup")):
            self.sign_in(path, body, local)
            return

        user = auth.current_user(self.token())
        if not user:
            raise HttpError(401, "Phiên đăng nhập đã hết. Hãy đăng nhập lại.")
        self.user_name = user["name"]

        def need_admin():
            if user["role"] != "admin":
                raise HttpError(403, "Chỉ quản trị viên được làm việc này.")

        if (method, path) == ("POST", "/api/logout"):
            auth.logout(self.token())
            self.send_json({"ok": True})
        elif (method, path) == ("GET", "/api/options"):
            self.send_json({
                "page": page_name(), "max_images": pipeline.MAX_IMAGES,
                "styles": [{"id": k, **{f: v[f] for f in ("name", "colors", "voice_name", "voice")}}
                           for k, v in studio.STYLES.items()],
                "angles": [{"id": k, "name": v[0]} for k, v in studio.ANGLES.items()],
                "photo_kinds": [{"id": k, "name": v[0]} for k, v in studio.PHOTO_KINDS.items()],
                "items": [{"id": k, "name": v[0]} for k, v in studio.ITEMS.items()],
                "spaces": [{"id": k, "name": v} for k, v in studio.SPACES.items()],
                "templates": [{"id": k, "name": v[0]} for k, v in writing.TEMPLATES.items()]})
        elif (method, path) == ("GET", "/api/jobs"):
            with _jobs_lock:
                self.send_json([dict(j) for j in _jobs.values() if j["user"] == user["name"]])
        elif (method, path) == ("GET", "/api/drafts"):
            self.send_json(studio.list_drafts())
        elif (method, path) == ("POST", "/api/drafts"):
            count = body.get("count")
            if type(count) is not int or not 1 <= count <= pipeline.MAX_IMAGES:
                raise ValueError(f"Số ảnh phải từ 1 đến {pipeline.MAX_IMAGES}.")
            style = choice(body, "style", studio.STYLES)
            reference = text(body, "reference", studio.MAX_MESSAGE)
            if "reference" in body and len(reference) < 50:
                raise ValueError("Hãy dán phần chữ của bài tham khảo, ít nhất 50 ký tự.")
            self.send_json(start_job(
                user["name"], f"Tạo bài {studio.STYLES[style]['name']}, {count} ảnh",
                studio.create_post, style, choice(body, "space", studio.SPACES),
                choice(body, "angle", [*studio.ANGLES, "mixed"]),
                text(body, "topic", studio.MAX_TOPIC), count, user["name"], reference,
                body.get("consistent") is True,
                choice({"template": body.get("template", "")}, "template", writing.TEMPLATES)), 202)
        elif (method, path) == ("POST", "/api/series"):
            parts, count = body.get("parts"), body.get("count")
            if type(parts) is not int or not 2 <= parts <= writing.MAX_PARTS:
                raise ValueError(f"Chuỗi bài có từ 2 đến {writing.MAX_PARTS} phần.")
            if type(count) is not int or not 1 <= count <= 6:
                raise ValueError("Mỗi phần từ 1 đến 6 ảnh.")
            style = choice(body, "style", studio.STYLES)
            self.send_json(start_job(user["name"], f"Chuỗi {parts} bài {studio.STYLES[style]['name']}",
                                     writing.create_series, style, text(body, "topic", studio.MAX_TOPIC),
                                     parts, count, user["name"]), 202)
        elif (method, path) == ("GET", "/api/brandkit"):
            self.send_json(brandkit.load())
        elif (method, path) == ("POST", "/api/brandkit"):
            need_admin()
            self.send_json(brandkit.save(body))
        elif (method, path) == ("GET", "/api/music"):
            self.send_json({"music": video.music_list()})
        elif (method, path) == ("GET", "/api/insights"):
            self.send_json(writing.load_insights())
        elif (method, path) == ("POST", "/api/insights/refresh"):
            need_admin()
            self.send_json(writing.refresh_insights())
        elif path.startswith("/api/reels"):
            self.reels_route(method, path, body, user, need_admin)
        elif path.startswith("/api/calendar"):
            self.calendar_route(method, path, body, user, need_admin)
        elif (method, path) == ("POST", "/api/before-after/draft"):
            if body.get("owned") is not True:
                raise ValueError("Hãy xác nhận bạn có quyền sử dụng ảnh hiện trạng này.")
            photo = pdf.image_path(text(body, "id", 32), text(body, "image", 40), user["name"])
            self.send_json(start_job(
                user["name"], "Tạo bài trước và sau", studio.create_before_after, photo,
                choice(body, "style", studio.STYLES), choice(body, "space", studio.SPACES),
                text(body, "topic", studio.MAX_TOPIC), user["name"]), 202)
        elif (method, path) == ("POST", "/api/pdfs/draft"):
            names = body.get("images")
            if (not isinstance(names, list) or not 1 <= len(names) <= pipeline.MAX_IMAGES
                    or not all(isinstance(n, str) for n in names) or len(set(names)) != len(names)):
                raise ValueError(f"Hãy chọn từ 1 đến {pipeline.MAX_IMAGES} ảnh.")
            if body.get("owned") is not True:
                raise ValueError("Hãy xác nhận bạn có quyền sử dụng các ảnh này.")
            upload = text(body, "id", 32)
            paths = [pdf.image_path(upload, n, user["name"]) for n in names]
            self.send_json(start_job(
                user["name"], f"Viết bài từ PDF, {len(paths)} ảnh", studio.create_from_photos, paths,
                choice(body, "style", studio.STYLES), choice(body, "kind", studio.PHOTO_KINDS),
                text(body, "topic", studio.MAX_TOPIC), user["name"]), 202)
        elif (method, path) == ("POST", "/api/rebrand/draft"):
            names = body.get("images")
            if (not isinstance(names, list) or not 1 <= len(names) <= pipeline.MAX_IMAGES
                    or not all(isinstance(n, str) for n in names) or len(set(names)) != len(names)):
                raise ValueError(f"Hãy dán hoặc tải lên từ 1 đến {pipeline.MAX_IMAGES} ảnh.")
            if body.get("owned") is not True:
                raise ValueError("Hãy xác nhận đây là ảnh của bạn hoặc bạn có quyền sử dụng.")
            upload = text(body, "id", 32)
            paths = [pdf.image_path(upload, n, user["name"]) for n in names]
            style = choice(body, "style", studio.STYLES) if body.get("style") else "modern"
            kind = choice(body, "kind", studio.PHOTO_KINDS) if body.get("kind") else "photo"
            remove_old = body.get("remove_old", True) is True
            logo_hint = text(body, "logo_hint", 200)
            custom_message = text(body, "message", studio.MAX_MESSAGE)
            topic = text(body, "topic", studio.MAX_TOPIC)
            label = f"Gỡ logo & tạo bài ({len(paths)} ảnh)" if remove_old else f"Tạo bài từ ảnh đã dán ({len(paths)} ảnh)"
            self.send_json(start_job(
                user["name"], label, studio.create_cleaned_post, paths, style, kind,
                topic, custom_message, remove_old, logo_hint, user["name"]), 202)
        elif (method, path) == ("POST", "/api/refs/url"):
            url = text(body, "url", 2000)
            title, content, urls, _ = scrape.read_page(url)
            folder = pdf.create(user["name"])
            images = scrape.save_images(folder, urls)
            if len(content) < 50 and not images:
                raise ValueError("Không lấy được chữ hay ảnh từ trang này. Hãy dán chữ và tải ảnh lên.")
            self.send_json({"id": folder.name, "title": title, "text": content, "images": images})
        elif (method, path) == ("POST", "/api/refs/search"):
            query, mode = text(body, "query", 300), choice(body, "mode", ("web", "free"))
            if len(query) < 3:
                raise ValueError("Hãy nhập nội dung cần tìm, ít nhất 3 ký tự.")
            folder = pdf.create(user["name"])
            if mode == "web":
                self.send_json({"id": folder.name, "results": scrape.search_web(folder, query)})
            else:
                keywords, items = scrape.search_free(folder, query)
                self.send_json({"id": folder.name, "keywords": keywords, "items": items})
        elif (method, path) == ("POST", "/api/licensed/draft"):
            names = body.get("images")
            if (not isinstance(names, list) or not 1 <= len(names) <= pipeline.MAX_IMAGES
                    or not all(isinstance(n, str) for n in names) or len(set(names)) != len(names)):
                raise ValueError(f"Hãy chọn từ 1 đến {pipeline.MAX_IMAGES} ảnh.")
            upload = text(body, "id", 32)
            paths = [pdf.image_path(upload, n, user["name"]) for n in names]
            licenses = json.loads((upload_folder(upload, user["name"]) / "licenses.json")
                                  .read_text(encoding="utf-8"))
            if not all(n in licenses for n in names):
                raise ValueError("Chỉ dùng được ảnh có giấy phép từ kết quả tìm kiếm.")
            self.send_json(start_job(
                user["name"], f"Viết bài với {len(paths)} ảnh được phép dùng", studio.create_from_licensed,
                paths, [licenses[n] for n in names], choice(body, "style", studio.STYLES),
                text(body, "topic", studio.MAX_TOPIC), user["name"]), 202)
        elif (method, path) == ("POST", "/api/refs/draft"):
            count, names = body.get("count"), body.get("images", [])
            if type(count) is not int or not 1 <= count <= pipeline.MAX_IMAGES:
                raise ValueError(f"Số ảnh phải từ 1 đến {pipeline.MAX_IMAGES}.")
            if (not isinstance(names, list) or len(names) > MAX_REFS
                    or not all(isinstance(n, str) for n in names) or len(set(names)) != len(names)):
                raise ValueError(f"Chọn tối đa {MAX_REFS} ảnh mẫu.")
            reference = text(body, "reference", studio.MAX_MESSAGE)
            if len(reference) < 50:
                raise ValueError("Hãy dán phần chữ của bài mẫu, ít nhất 50 ký tự.")
            if names and body.get("ack") is not True:
                raise ValueError("Hãy xác nhận ảnh mẫu chỉ dùng để tham khảo phong cách.")
            paths = [pdf.image_path(text(body, "id", 32), n, user["name"]) for n in names]
            self.send_json(start_job(
                user["name"], f"Tạo bài theo bài mẫu, {count} ảnh", studio.create_from_reference,
                paths, reference, choice(body, "space", studio.SPACES),
                choice(body, "angle", [*studio.ANGLES, "mixed"]), text(body, "topic", studio.MAX_TOPIC),
                count, user["name"], text(body, "source_url", 2000)), 202)
        elif method == "GET" and (found := re.fullmatch(r"/api/pdfs/(\w+)/([\w.-]+)", path)):
            self.send(200, pdf.image_path(*found.groups(), user["name"]).read_bytes(), "image/jpeg",
                      headers=(("Cache-Control", "private, max-age=3600"),))
        elif path.startswith(("/api/agent", "/api/knowledge")):
            need_admin()
            self.agent_route(method, path, body)
        elif path == "/api/users":
            need_admin()
            if method == "POST":
                password = body.get("password") or ""
                if not isinstance(password, str):
                    raise ValueError("Mật khẩu không hợp lệ.")
                name = text(body, "name", 30).lower()
                status = choice(body, "status", auth.STATUSES) if body.get("status") else None
                if name == user["name"] and status and status != "active":
                    raise ValueError("Không tự khóa tài khoản của chính mình.")
                auth.save_user(name, password, choice(body, "role", auth.ROLES),
                               profile={k: text(body, k, 120) for k in auth.PROFILE if k in body},
                               status=status)
            self.send_json(staff_list())
        elif (method, path) == ("GET", "/api/users/history"):
            need_admin()
            name = parse_qs(urlsplit(self.path).query).get("name", [""])[0]
            self.send_json(auth.login_history(name))
        elif (method, path) == ("POST", "/api/users/delete"):
            need_admin()
            auth.delete_user(text(body, "name", 30))
            self.send_json({"ok": True})
        else:
            self.draft_route(method, path, body, user, need_admin)

    def agent_route(self, method, path, body):
        if (method, path) == ("GET", "/api/agent"):
            self.send_json({"settings": agent.settings(), "status": {
                **agent.status, "warnings": list(agent.status["warnings"].values())},
                "sources": knowledge.sources(), "leads": agent.leads(), "log": agent.recent_log(),
                "files": sorted(f.name for f in knowledge.folder().iterdir()
                                if f.suffix.lower() in knowledge.KINDS),
                "email_ready": notify.ready()})
        elif (method, path) == ("POST", "/api/agent/settings"):
            value = agent.update_settings(body)
            agent.log("settings", by=self.user_name, **value)
            self.send_json(value)
        elif (method, path) == ("POST", "/api/agent/test-email"):
            to = agent.settings().get("notify_email")
            if not to:
                raise ValueError("Hãy nhập và lưu email nhận thông báo trước.")
            notify.send(to, "[KHOIARC] Email thử thông báo khách hàng",
                        "Nếu bạn nhận được thư này, KHOIARC Studio đã gửi được email báo khách mới.")
            self.send_json({"ok": True, "to": to})
        elif (method, path) == ("POST", "/api/agent/ask"):
            question = text(body, "text", 2000)
            if not question:
                raise ValueError("Hãy nhập câu hỏi thử.")
            comment = body.get("mode") == "comment"
            self.send_json(agent.answer(question, "Khách bình luận dưới bài viết của Page." if comment
                                        else "Khách nhắn tin cho Page qua Messenger.", comment=comment))
        elif (method, path) == ("POST", "/api/agent/reindex"):
            self.send_json({"sources": agent.reindex()})
        elif (method, path) == ("POST", "/api/agent/lead"):
            agent.set_lead_status(text(body, "id", 64), text(body, "status", 20))
            self.send_json({"ok": True})
        elif (method, path) == ("POST", "/api/knowledge/text"):
            name = re.sub(r"[^\w .()-]", "", text(body, "name", 80)).strip() or "ghi-chu"
            content = text(body, "text", 30_000)
            if len(content) < 20:
                raise ValueError("Nội dung quá ngắn.")
            (knowledge.folder() / f"{name}.txt").write_text(content, encoding="utf-8")
            self.send_json({"sources": agent.reindex()})
        elif (method, path) == ("POST", "/api/knowledge/delete"):
            name = Path(text(body, "name", 120)).name
            target = knowledge.folder() / name
            if target.suffix.lower() not in knowledge.KINDS or not target.is_file():
                raise FileNotFoundError("Không tìm thấy file.")
            target.unlink()
            self.send_json({"sources": agent.reindex()})
        else:
            raise HttpError(404, "Không tìm thấy.")

    def sign_in(self, path, body, local):
        name, password = text(body, "name", 30).lower(), body.get("password")
        if not isinstance(password, str) or len(password) > 200:
            raise ValueError("Mật khẩu không hợp lệ.")
        if path == "/api/setup":
            if not local:
                raise HttpError(403, "Chỉ tạo quản trị viên đầu tiên trên chính máy chủ.")
            auth.save_user(name, password, "admin", first=True)
        try:
            token = auth.login(name, password, self.client_ip())
        except PermissionError as e:
            raise HttpError(429, str(e)) from None
        if not token:
            raise HttpError(401, "Sai tên đăng nhập hoặc mật khẩu.")
        self.send_json({"user": auth.current_user(token)},
                       headers=(("Set-Cookie", self.session_cookie(token)),))

    def session_cookie(self, token):
        return (f"session={token}; HttpOnly; SameSite=Strict; Path=/; "
                f"{'Secure; ' if self.secure() else ''}Max-Age={auth.SESSION_SECONDS}")

    def reels_route(self, method, path, body, user, need_admin):
        if (method, path) == ("GET", "/api/reels"):
            self.send_json({"reels": reels.list_all(), "voices": reels.VOICES, "music": video.music_list(),
                            "motions": tour.MOTIONS, "video_ai": video_ai.ready()})
            return
        if (method, path) == ("GET", "/api/reels/sample"):
            voice = parse_qs(urlsplit(self.path).query).get("voice", [""])[0]
            self.send(200, reels.sample(voice), "audio/wav", headers=(("Cache-Control", "private, max-age=86400"),))
            return
        if (method, path) == ("POST", "/api/reels"):
            source, draft_name = "", text(body, "draft", 40)
            if draft_name:
                draft = studio.get_draft(draft_name)
                if user["role"] != "admin" and draft["author"] != user["name"]:
                    raise HttpError(403, "Bạn chỉ làm video từ bài do mình tạo.")
                source = draft["message"]
                chosen = body.get("images") or draft["images"]
                if not isinstance(chosen, list) or not all(isinstance(n, str) for n in chosen):
                    raise ValueError("Danh sách ảnh không hợp lệ.")
                paths = [studio.image_path(draft_name, n) for n in dict.fromkeys(chosen)]
            else:
                names = body.get("images")
                if not isinstance(names, list) or not names or not all(isinstance(n, str) for n in names):
                    raise ValueError("Hãy chọn bài viết hoặc tải ảnh lên.")
                if body.get("owned") is not True:
                    raise ValueError("Hãy xác nhận bạn có quyền sử dụng các ảnh này.")
                paths = [pdf.image_path(text(body, "id", 32), n, user["name"]) for n in names]
            args = (paths, source, text(body, "topic", studio.MAX_TOPIC), text(body, "voice", 20),
                    text(body, "music", 100), user["name"], draft_name)
            if body.get("mode") == "tour":
                shots = body.get("shots", 8)
                if type(shots) is not int:
                    raise ValueError("Số cảnh không hợp lệ.")
                reel_id = reels.create_tour(*args, shots=shots)
                try:
                    start_job(user["name"], "Dựng ảnh các cảnh toàn cảnh", reels.generate_shots, reel_id)
                except HttpError as e:  # đang chạy quá nhiều việc: giữ lộ trình, cho bấm tạo ảnh sau
                    reels.mark_waiting(reel_id, str(e))
            else:
                reel_id = reels.create(*args)
            self.send_json(reels.get(reel_id))
            return
        match = re.fullmatch(r"/api/reels/([\w-]+)(?:/(\w+)(?:/([\w.-]+))?)?", path)
        if not match:
            raise HttpError(404, "Không tìm thấy.")
        reel_id, action, extra = match.groups()
        reel = reels.get(reel_id)
        if method == "GET":
            if action is None:
                self.send_json(reel)
            elif action == "images" and extra:
                file = reels.image_path(reel_id, extra)
                self.send(200, file.read_bytes(), pipeline.MIMES[file.suffix.lower()],
                          headers=(("Cache-Control", "private, max-age=3600"),))
            elif action == "video":
                self.send(200, reels.video_path(reel_id).read_bytes(), "video/mp4",
                          headers=(("Cache-Control", "private, no-cache"),
                                   ("Content-Disposition", f'inline; filename="khoi-reels-{reel_id}.mp4"')))
            else:
                raise HttpError(404, "Không tìm thấy.")
            return
        if action in ("publish", "reset"):
            need_admin()
        elif user["role"] != "admin" and reel["author"] != user["name"]:
            raise HttpError(403, "Bạn chỉ sửa được video do mình tạo.")
        if action == "save":
            scenes = body.get("scenes")
            if not isinstance(scenes, list) or len(scenes) > reels.MAX_SCENES:
                raise ValueError(f"Tối đa {reels.MAX_SCENES} cảnh.")
            self.send_json(reels.update(reel_id, text(body, "title", 100), text(body, "caption", 2200),
                                        text(body, "voice", 20), text(body, "music", 100), scenes))
        elif action == "shots":
            which = body.get("scenes")
            if not isinstance(which, list) or not which or not all(type(i) is int for i in which):
                raise ValueError("Hãy chọn cảnh cần tạo lại ảnh.")
            if reel.get("kind") != "tour" or reel.get("status") in ("building", "generating"):
                raise ValueError("Chưa tạo lại ảnh được lúc này.")
            self.send_json(start_job(user["name"], f"Tạo lại ảnh {len(which)} cảnh", reels.generate_shots,
                                     reel_id, set(which)), 202)
        elif action == "build":
            if reel.get("status") in ("building", "generating"):
                raise ValueError("Video đang được dựng.")
            if reel.get("kind") == "tour" and any(not x.get("image") for x in reel["scenes"]):
                raise ValueError("Còn cảnh chưa có ảnh. Hãy tạo ảnh cho cảnh đó hoặc xóa cảnh.")
            self.send_json(start_job(user["name"], f"Dựng video: {reel['title'][:50]}", reels.build, reel_id), 202)
        elif action == "publish":
            self.send_json(reels.publish(reel_id, user["name"]))
        elif action == "reset":
            self.send_json(reels.reset_publishing(reel_id))
        elif action == "delete":
            reels.delete(reel_id)
            self.send_json({"ok": True})
        else:
            raise HttpError(404, "Không tìm thấy.")

    def calendar_route(self, method, path, body, user, need_admin):
        if (method, path) == ("GET", "/api/calendar"):
            self.send_json({"items": planner.items(), "pillars": planner.PILLARS})
            return
        if method != "POST":
            raise HttpError(404, "Không tìm thấy.")
        if path == "/api/calendar/plan":
            weeks, per_week = body.get("weeks"), body.get("per_week")
            if type(weeks) is not int or type(per_week) is not int:
                raise ValueError("Số tuần và số bài mỗi tuần phải là số.")
            added = planner.plan(day_value(body, "start"), weeks, per_week,
                                 text(body, "focus", 500), user["name"])
            self.send_json({"added": added, "items": planner.items()})
            return
        if path == "/api/calendar/suggest":
            self.send_json({"topics": writing.question_topics()})
            return
        if path == "/api/calendar/add":
            self.send_json(planner.add(day_value(body, "day"), text(body, "title", 200), text(body, "brief", 1000),
                                       body.get("pillar", "tips"), body.get("style", "modern"),
                                       body.get("space", "home"), user["name"]))
            return
        item_id = body.get("id")
        if type(item_id) is not int:
            raise ValueError("Thiếu mã bài trong lịch.")
        if path == "/api/calendar/update":
            self.send_json(planner.update(item_id, text(body, "title", 200),
                                          text(body, "brief", 1000), day_value(body, "day")))
        elif path == "/api/calendar/delete":
            need_admin()
            planner.delete(item_id)
            self.send_json({"ok": True})
        elif path == "/api/calendar/draft":
            count = body.get("count", 4)
            if type(count) is not int or not 1 <= count <= pipeline.MAX_IMAGES:
                raise ValueError(f"Số ảnh phải từ 1 đến {pipeline.MAX_IMAGES}.")
            item = planner.get(item_id)
            self.send_json(start_job(user["name"], f"Tạo bài theo lịch: {item['title'][:60]}",
                                     planner.create_draft, item_id, count, user["name"]), 202)
        else:
            raise HttpError(404, "Không tìm thấy.")

    def draft_route(self, method, path, body, user, need_admin):
        match = re.fullmatch(r"/api/drafts/([\d-]+)(?:/(\w+)(?:/([\w.-]+))?)?", path)
        if not match:
            raise HttpError(404, "Không tìm thấy.")
        name, action, extra = match.groups()
        if method == "GET":
            if action == "images" and extra:
                file = studio.image_path(name, extra)
                self.send(200, file.read_bytes(), pipeline.MIMES[file.suffix.lower()],
                          headers=(("Cache-Control", "private, max-age=3600"),))
            elif action is None:
                self.send_json(studio.get_draft(name))
            else:
                raise HttpError(404, "Không tìm thấy.")
            return

        draft = studio.get_draft(name)
        if action == "review":
            self.send_json(writing.review(draft["message"]))
            return
        if action == "channels":
            studio.save_channels(name, writing.repurpose(draft["message"]))
            self.send_json(studio.get_draft(name))
            return
        if action in ("publish", "reopen"):
            need_admin()
        elif user["role"] != "admin" and draft["author"] != user["name"]:
            raise HttpError(403, "Bạn chỉ sửa được bài do mình tạo.")

        if action == "publish":
            studio.publish(name, text(body, "revision", 64), user["name"], schedule_time(body))
            # Bài mới vào kho kiến thức của agent, để agent trả lời đúng khi khách hỏi về bài này.
            if agent.settings().get("enabled"):
                threading.Thread(target=agent.reindex, daemon=True, name="reindex").start()
        elif action == "reopen":
            studio.reopen(name)
        elif action == "message":
            studio.set_message(name, text(body, "message", studio.MAX_MESSAGE))
        elif action == "angle":
            image, angle = text(body, "image", 100), choice(body, "angle", studio.ANGLES)
            studio.check_can_add_image(name, image)
            self.send_json(start_job(user["name"], f"Đổi góc nhìn: {studio.ANGLES[angle][0]}",
                                     studio.change_angle, name, image, angle), 202)
            return
        elif action == "material":
            image, item = text(body, "image", 100), choice(body, "item", studio.ITEMS)
            change = text(body, "change", studio.MAX_CHANGE)
            if not change:
                raise ValueError("Hãy nhập màu hoặc vật liệu mới.")
            studio.check_can_add_image(name, image)
            self.send_json(start_job(user["name"], f"Đổi {studio.ITEMS[item][0].lower()}: {change}",
                                     studio.change_material, name, image, item, change), 202)
            return
        elif action == "frame":
            image = text(body, "image", 100)
            studio.check_can_add_image(name, image)
            studio.add_brand_frame(name, image, text(body, "title", 200))
        elif action == "cover":
            studio.add_cover(name, text(body, "image", 100), text(body, "title", 200),
                             text(body, "subtitle", 200))
        elif action == "rebrand":
            image = text(body, "image", 100)
            studio.image_path(name, image)
            replace = body.get("replace", True) is True
            if not replace:
                studio.check_can_add_image(name, image)
            logo_hint = text(body, "logo_hint", 200)
            self.send_json(start_job(
                user["name"], "Gỡ logo trên ảnh", studio.clean_draft_image,
                name, image, logo_hint, replace), 202)
            return
        elif action == "remove":
            studio.delete_image(name, text(body, "image", 100))
        elif action == "delete":
            studio.delete_draft(name)
            self.send_json({"ok": True})
            return
        else:
            raise HttpError(404, "Không tìm thấy.")
        self.send_json(studio.get_draft(name))


class Server(ThreadingHTTPServer):
    allow_reuse_address = False  # trên Windows, True cho phép hai máy chủ chung một cổng
    daemon_threads = True


def serve(host, port):
    server = Server((host, port), Handler)
    agent.start()
    reels.recover()
    print(f"Giao diện web: http://localhost:{port}  (Ctrl+C để dừng)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
