"""Máy chủ web nội bộ, chỉ dùng thư viện chuẩn."""
import ipaddress
import json
import re
import secrets
import shutil
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from . import auth, facebook, pdf, pipeline, scrape, studio

STATIC = Path(__file__).parent / "static"
ASSETS = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
          "/style.css": ("style.css", "text/css"), "/logo.jpg": ("logo.jpg", "image/jpeg"),
          "/logo-mark.jpg": ("logo-mark.jpg", "image/jpeg"), "/favicon.png": ("favicon.png", "image/png")}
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
        charset = "" if content_type.startswith("image/") else "; charset=utf-8"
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
        local = ipaddress.ip_address(self.client_address[0]).is_loopback
        if (method, path) == ("GET", "/api/me"):
            self.send_json({"user": auth.current_user(self.token()),
                            "setup": local and not auth.users()})
            return
        if (method, path) in (("POST", "/api/login"), ("POST", "/api/setup")):
            self.sign_in(path, body, local)
            return

        user = auth.current_user(self.token())
        if not user:
            raise HttpError(401, "Phiên đăng nhập đã hết. Hãy đăng nhập lại.")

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
                "spaces": [{"id": k, "name": v} for k, v in studio.SPACES.items()]})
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
                text(body, "topic", studio.MAX_TOPIC), count, user["name"], reference), 202)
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
        elif path == "/api/users":
            need_admin()
            if method == "POST":
                if not isinstance(body.get("password"), str):
                    raise ValueError("Thiếu mật khẩu.")
                auth.save_user(text(body, "name", 30).lower(), body["password"],
                               choice(body, "role", auth.ROLES))
            self.send_json([{"name": k, "role": v["role"]} for k, v in auth.users().items()])
        elif (method, path) == ("POST", "/api/users/delete"):
            need_admin()
            auth.delete_user(text(body, "name", 30))
            self.send_json({"ok": True})
        else:
            self.draft_route(method, path, body, user, need_admin)

    def sign_in(self, path, body, local):
        name, password = text(body, "name", 30).lower(), body.get("password")
        if not isinstance(password, str) or len(password) > 200:
            raise ValueError("Mật khẩu không hợp lệ.")
        if path == "/api/setup":
            if not local:
                raise HttpError(403, "Chỉ tạo quản trị viên đầu tiên trên chính máy chủ.")
            auth.save_user(name, password, "admin", first=True)
        try:
            token = auth.login(name, password, self.client_address[0])
        except PermissionError as e:
            raise HttpError(429, str(e)) from None
        if not token:
            raise HttpError(401, "Sai tên đăng nhập hoặc mật khẩu.")
        self.send_json({"user": auth.current_user(token)}, headers=((
            "Set-Cookie", f"session={token}; HttpOnly; SameSite=Strict; Path=/; "
                          f"Max-Age={auth.SESSION_SECONDS}"),))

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
        if action in ("publish", "reopen"):
            need_admin()
        elif user["role"] != "admin" and draft["author"] != user["name"]:
            raise HttpError(403, "Bạn chỉ sửa được bài do mình tạo.")

        if action == "publish":
            studio.publish(name, text(body, "revision", 64), user["name"])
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
    print(f"Giao diện web: http://localhost:{port}  (Ctrl+C để dừng)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
