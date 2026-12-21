import io
import json
import os
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch

from autopost import auth, config, content, db, facebook, gemini, pipeline, web

try:
    import pypdfium2  # noqa: F401
    from PIL import Image
except ImportError:
    Image = None

PASSWORD = "mat-khau-thu"


class WebTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for p in (patch.object(config, "DRAFTS", Path(tmp.name) / "drafts"),
                  patch.dict("os.environ", {"FB_PAGE_ID": "1", "FB_PAGE_TOKEN": "t"})):
            p.start()
            self.addCleanup(p.stop)
        for store in (auth._failures, web._jobs):
            store.clear()
        self.server = web.Server(("127.0.0.1", 0), web.Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        for name, role in (("sep", "admin"), ("nhanvien", "editor"), ("khac", "editor")):
            auth.save_user(name, PASSWORD, role)
        self.cookies = {n: self.login(n) for n in ("sep", "nhanvien", "khac")}

    def raw(self, path, body=None, cookie="", header=True, ctype=None):
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.server.server_port}{path}",
            body if body is None or isinstance(body, bytes) else json.dumps(body).encode(),
            {"Cookie": cookie, **({"X-AutoPost": "1"} if header else {}),
             **({"Content-Type": ctype} if ctype else {})})
        try:
            with urllib.request.urlopen(req, timeout=10) as res:
                return res.status, res.read(), res.headers
        except urllib.error.HTTPError as e:
            with e:
                return e.code, e.read(), e.headers

    def call(self, user, path, body=None):
        status, data, _ = self.raw(path, body, self.cookies.get(user, ""))
        return status, json.loads(data)

    def login(self, name):
        status, _, headers = self.raw("/api/login", {"name": name, "password": PASSWORD})
        self.assertEqual(status, 200)
        return headers["Set-Cookie"].split(";")[0]

    def wait(self, user):
        for _ in range(100):
            job = self.call(user, "/api/jobs")[1][-1]
            if job["status"] != "running":
                return job
            time.sleep(0.02)
        self.fail("job did not finish")

    def make(self, count=2):
        post = {"message": "Bài mới", "image_prompts": ["a"] * count}
        with patch.object(gemini, "generate_json", return_value=post), \
                patch.object(gemini, "generate_image", return_value=(b"img", "image/jpeg")):
            status, _ = self.call("nhanvien", "/api/drafts", {
                "style": "modern", "space": "living", "angle": "mixed", "topic": "", "count": count})
            self.assertEqual(status, 202)
            job = self.wait("nhanvien")
        self.assertEqual(job["status"], "done", job)
        return "/api/drafts/" + job["draft"]

    def test_login_required(self):
        self.assertEqual(self.call("", "/api/drafts")[0], 401)
        self.assertEqual(self.raw(self.make() + "/images/image-01.jpg")[0], 401)

    def test_only_admin_publishes_exact_revision_once(self):
        path = self.make()
        old = self.call("sep", path)[1]["revision"]
        with patch.object(facebook, "request_json",
                          side_effect=[{"id": "1"}, {"id": "2"}, {"id": "9"}]) as fb:
            self.assertEqual(self.call("nhanvien", path + "/publish", {"revision": old})[0], 403)
            self.call("nhanvien", path + "/message", {"message": "Đã sửa"})
            self.assertEqual(self.call("sep", path + "/publish", {"revision": old})[0], 409)
            self.assertEqual(self.call("sep", path + "/publish", {})[0], 409)
            fb.assert_not_called()
            new = self.call("sep", path)[1]["revision"]
            status, draft = self.call("sep", path + "/publish", {"revision": new})
            self.assertEqual((status, draft["status"], draft["approved_by"]),
                             (200, "published", "sep"))
            self.assertEqual(self.call("sep", path + "/publish", {"revision": new})[0], 409)
            self.assertEqual(fb.call_count, 3)
        self.assertEqual(self.call("nhanvien", path + "/message", {"message": "x"})[0], 409)

    def test_editor_cannot_touch_others_drafts_or_users(self):
        path = self.make()
        for action in ("message", "remove", "delete", "angle", "material"):
            self.assertEqual(self.call("khac", f"{path}/{action}", {"message": "x"})[0], 403)
        self.assertEqual(self.call("khac", "/api/users")[0], 403)

    def test_change_angle_keeps_original(self):
        path = self.make()
        with patch.object(gemini, "generate_image", return_value=(b"new", "image/jpeg")) as gen:
            self.call("nhanvien", path + "/angle", {"image": "image-01.jpg", "angle": "low"})
            self.assertEqual(self.wait("nhanvien")["status"], "done")
        self.assertEqual(gen.call_args.args[1], b"img")
        self.assertEqual(self.call("sep", path)[1]["images"],
                         ["image-01.jpg", "image-01_1.jpg", "image-02.jpg"])

    def test_price_is_always_in_post(self):
        with patch.dict("os.environ", {"PRICE_INFO": "Giá thử: 5đ/m²"}):
            path = self.make()
        self.assertEqual(self.call("sep", path)[1]["message"].count("Giá thử: 5đ/m²"), 1)

    def test_reference_only_teaches_style(self):
        source = " ".join(f"từ{i}" for i in range(40))
        body = {"style": "modern", "space": "living", "angle": "mixed", "topic": "", "count": 1}
        self.assertEqual(self.call("sep", "/api/drafts", {**body, "reference": "ngắn"})[0], 400)
        copied, fresh = ({"message": m, "image_prompts": ["a"]} for m in (source, "Bài mới"))
        with patch.object(gemini, "generate_json",
                          side_effect=[{"topic": "nhà", "tone": "ấm"}, copied, fresh]) as gen, \
                patch.object(gemini, "generate_image", return_value=(b"img", "image/jpeg")) as image:
            self.call("sep", "/api/drafts", {**body, "reference": source})
            job = self.wait("sep")
        self.assertEqual(job["status"], "done", job)
        self.assertEqual([source in c.args[0] for c in gen.call_args_list], [True, False, False])
        self.assertEqual(len(image.call_args.args), 1)  # không gửi ảnh nguồn
        self.assertIn("Bài mới", self.call("sep", "/api/drafts/" + job["draft"])[1]["message"])

    def test_own_contact_line_is_not_a_copy(self):
        line = "Số 1 phố Thử quận Mẫu thành phố Ví Dụ"
        self.assertTrue(pipeline.overlaps(line, line))
        self.assertFalse(pipeline.overlaps(line, line, ignore=line))

    def test_change_material_keeps_original(self):
        path = self.make(1)
        with patch.object(gemini, "generate_image", return_value=(b"new", "image/jpeg")) as gen:
            body = {"image": "image-01.jpg", "item": "seat", "change": ""}
            self.assertEqual(self.call("nhanvien", path + "/material", body)[0], 400)
            self.call("nhanvien", path + "/material", {**body, "change": "da nâu"})
            self.assertEqual(self.wait("nhanvien")["status"], "done")
        self.assertIn("da nâu", gen.call_args.args[0])
        self.assertEqual(self.call("sep", path)[1]["images"], ["image-01.jpg", "image-01_1.jpg"])

    @unittest.skipUnless(Image, "cần pypdfium2 và pillow")
    def test_pdf_photos_to_draft(self):
        big = [Image.new("RGB", (800, 600), c) for c in ("red", "green", "red")]
        out = io.BytesIO()
        big[0].save(out, "PDF", save_all=True, append_images=[*big[1:], Image.new("RGB", (90, 90))])
        self.assertEqual(self.call("", "/api/pdfs", out.getvalue())[0], 401)
        self.assertEqual(self.call("nhanvien", "/api/pdfs", b"not a pdf")[0], 400)
        status, up = self.call("nhanvien", "/api/pdfs", out.getvalue())
        self.assertEqual((status, len(up["images"])), (200, 2))  # bỏ ảnh trùng và ảnh nhỏ
        self.assertEqual(sorted(f.name for f in (config.DRAFTS.parent / "uploads" / up["id"]).iterdir()),
                         ["owner.txt", "photo-001.jpg", "photo-002.jpg"])
        url = f"/api/pdfs/{up['id']}/photo-002.jpg"
        green = self.raw(url, cookie=self.cookies["nhanvien"])[1]
        self.assertEqual(self.raw(url, cookie=self.cookies["khac"])[0], 404)

        body = {"id": up["id"], "images": ["photo-002.jpg", "photo-001.jpg"], "style": "modern",
                "kind": "render", "topic": "", "owned": True}
        self.assertEqual(self.call("nhanvien", "/api/pdfs/draft", {**body, "owned": False})[0], 400)
        self.assertEqual(self.call("khac", "/api/pdfs/draft", body)[0], 404)
        self.assertEqual(
            self.call("nhanvien", "/api/pdfs/draft", {**body, "images": ["../owner.txt"]})[0], 404)
        with patch.object(gemini, "generate_json", return_value={"message": "Bài PDF"}) as gen:
            self.call("nhanvien", "/api/pdfs/draft", body)
            job = self.wait("nhanvien")
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(gen.call_args.args[1][0][0], green)
        path = "/api/drafts/" + job["draft"]
        draft = self.call("nhanvien", path)[1]
        self.assertIn("(Phối cảnh 3D)", draft["message"])
        self.assertEqual(self.raw(path + "/images/image-01.jpg", cookie=self.cookies["sep"])[1], green)
        with patch.object(gemini, "generate_image", return_value=(b"new", "image/jpeg")):
            self.call("nhanvien", path + "/angle", {"image": "image-01.jpg", "angle": "low"})
            self.assertEqual(self.wait("nhanvien")["status"], "done")
        self.assertIn("chỉnh sửa bằng AI", self.call("nhanvien", path)[1]["message"])

    @unittest.skipUnless(Image, "cần pillow")
    def test_reference_post_learns_style_from_images(self):
        def jpeg(color, size=(800, 600)):
            out = io.BytesIO()
            Image.new("RGB", size, color).save(out, "JPEG")
            return out.getvalue()
        cookie = self.cookies["nhanvien"]
        upload = lambda q, data, ct="image/jpeg", c=cookie: json.loads(
            self.raw("/api/refs/image" + q, data, c, ctype=ct)[1])
        self.assertIn("error", upload("", jpeg("red", (100, 100))))  # ảnh quá nhỏ
        self.assertIn("error", upload("", b"x", "application/pdf"))
        first = upload("", jpeg("red"))
        both = upload("?id=" + first["id"], jpeg("blue"))
        self.assertEqual((both["id"], both["images"]), (first["id"], ["photo-001.jpg", "photo-002.jpg"]))
        self.assertIn("error", upload("?id=" + first["id"], jpeg("green"), c=self.cookies["khac"]))

        source = " ".join(f"từ{i}" for i in range(40))
        body = {"id": first["id"], "images": ["photo-002.jpg"], "reference": source, "space": "living",
                "angle": "mixed", "topic": "", "count": 2, "ack": True, "source_url": ""}
        self.assertEqual(self.call("nhanvien", "/api/refs/draft", {**body, "ack": False})[0], 400)
        self.assertEqual(self.call("khac", "/api/refs/draft", body)[0], 404)
        brief = {"topic": "nhà", "tone": "ấm", "design": "warm walnut and linen"}
        post = {"message": "Bài theo mẫu", "image_prompts": ["room one", "room two"]}
        with patch.object(gemini, "generate_json", side_effect=[brief, post]) as gen, \
                patch.object(gemini, "generate_image", return_value=(b"img", "image/jpeg")) as image:
            self.assertEqual(self.call("nhanvien", "/api/refs/draft", body)[0], 202)
            job = self.wait("nhanvien")
        self.assertEqual(job["status"], "done", job)
        blue = (config.DRAFTS.parent / "uploads" / first["id"] / "photo-002.jpg").read_bytes()
        self.assertEqual(gen.call_args_list[0].args[1], [(blue, "image/jpeg")])
        self.assertNotIn(source, gen.call_args_list[1].args[0])  # bước viết chỉ thấy brief
        prompt, ref = image.call_args.args
        self.assertEqual(ref, blue)
        self.assertIn("warm walnut and linen", prompt)
        self.assertIn("different layout", prompt)
        draft = self.call("sep", "/api/drafts/" + job["draft"])[1]
        self.assertEqual((draft["style"], len(draft["images"])), ("theo bài mẫu", 2))

    @unittest.skipUnless(Image, "cần pillow")
    def test_search_web_and_licensed_images(self):
        from autopost import scrape

        def jpeg(color):
            out = io.BytesIO()
            Image.new("RGB", (800, 600), color).save(out, "JPEG")
            return out.getvalue()
        pages = {"https://a.example/1": ("Bài A", "chữ " * 30, ["https://a.example/x.jpg"], "https://a.example/1"),
                 "https://b.example/2": ("Bài B", "", [], "https://b.example/2")}
        answer = '{"results": [{"url": "https://a.example/1", "title": "A"}, {"url": "https://www.facebook.com/p"}]}'
        with patch.object(gemini, "search", return_value=(answer, ["https://b.example/2"])), \
                patch.object(scrape, "read_page", side_effect=lambda u: pages[u]), \
                patch.object(scrape, "_download", return_value=(jpeg("red"), "", "")):
            status, data = self.call("nhanvien", "/api/refs/search", {"query": "nhà phố", "mode": "web"})
        self.assertEqual(status, 200, data)
        self.assertEqual([r["url"] for r in data["results"]], ["https://a.example/1"])  # bỏ Facebook, trang rỗng
        self.assertEqual(data["results"][0]["images"], ["photo-001.jpg"])

        openverse = json.dumps({"results": [
            {"url": "https://img.example/1.jpg", "license": "by", "license_version": "4.0",
             "creator": "An", "attribution": "Nhà, An, CC BY 4.0", "foreign_landing_url": "https://img.example/p1"},
            {"url": "https://img.example/2.jpg", "license": "cc0", "creator": "Bình",
             "foreign_landing_url": "https://img.example/p2"}]}).encode()
        def fake(url, limit, kinds):
            return (openverse if "openverse" in url else jpeg("blue" if "1.jpg" in url else "green")), "", url
        with patch.object(gemini, "generate_json", return_value={"q": "modern house"}), \
                patch.object(scrape, "_download", side_effect=fake):
            status, data = self.call("nhanvien", "/api/refs/search", {"query": "nhà phố", "mode": "free"})
        self.assertEqual((status, data["keywords"], len(data["items"])), (200, "modern house", 2))
        names = [i["image"] for i in data["items"]]
        body = {"id": data["id"], "images": names[::-1], "style": "modern", "topic": ""}
        self.assertEqual(self.call("khac", "/api/licensed/draft", body)[0], 404)
        with patch.object(gemini, "generate_json", return_value={"message": "Bài ý tưởng"}):
            self.call("nhanvien", "/api/licensed/draft", body)
            job = self.wait("nhanvien")
        self.assertEqual(job["status"], "done", job)
        message = self.call("sep", "/api/drafts/" + job["draft"])[1]["message"]
        self.assertNotIn("Bình", message)  # CC0 không cần ghi tác giả
        self.assertTrue(message.endswith("Ảnh minh họa: An (CC BY 4.0)\n#KHOIArchitects"), message)

    def test_reference_url_rules(self):
        from autopost import scrape
        for url in ("ftp://a.com/x", "https://www.facebook.com/abc/posts/1", "http://127.0.0.1:8000/",
                    "http://localhost/", "http://192.168.1.10/"):
            with self.assertRaises(ValueError, msg=url):
                scrape.check_url(url)
        page = scrape._Page("https://site.example/bai/")
        page.feed('<html><head><title>T</title><meta property="og:image" content="/a.jpg"></head>'
                  '<body><nav><p>menu</p></nav><article><h1>Nhà phố</h1><p>Đoạn <b>một</b>.</p>'
                  '<img data-src="b.png"><script>x()</script></article></body></html>')
        self.assertEqual(page.title, "T")
        self.assertEqual(page.parts, ["Nhà phố", "Đoạn một."])
        self.assertEqual(page.images, ["https://site.example/a.jpg", "https://site.example/bai/b.png"])

    def test_only_admin_manages_agent(self):
        self.assertEqual(self.call("nhanvien", "/api/agent")[0], 403)
        self.assertEqual(self.call("nhanvien", "/api/agent/settings", {"enabled": True})[0], 403)
        status, data = self.call("sep", "/api/agent")
        self.assertEqual((status, data["settings"]["enabled"]), (200, False))  # tắt mặc định
        status, _ = self.call("sep", "/api/knowledge/text", {"name": "FAQ", "text": "Thiết kế mất 20 ngày làm việc."})
        self.assertEqual(status, 200)
        self.assertIn("FAQ.txt", self.call("sep", "/api/agent")[1]["files"])
        self.assertEqual(self.call("sep", "/api/knowledge/delete", {"name": "../users.json"})[0], 404)

    def test_proxy_requests_are_not_local(self):
        import urllib.request
        def post(path, body, headers):
            req = urllib.request.Request(f"http://127.0.0.1:{self.server.server_port}{path}",
                                         json.dumps(body).encode(), {"X-AutoPost": "1", **headers})
            try:
                with urllib.request.urlopen(req, timeout=10) as res:
                    return res.status, res.headers
            except urllib.error.HTTPError as e:
                return e.code, e.headers
        cf = {"CF-Connecting-IP": "203.0.113.5", "CF-Visitor": '{"scheme":"https"}'}
        db.run("DELETE FROM users")  # chưa có tài khoản: chỉ người ngồi tại máy chủ được tạo admin
        status, _ = post("/api/setup", {"name": "hacker", "password": "12345678"}, cf)
        self.assertEqual(status, 403)
        auth.save_user("sep", PASSWORD, "admin")
        status, headers = post("/api/login", {"name": "sep", "password": PASSWORD}, cf)
        self.assertEqual(status, 200)
        self.assertIn("Secure", headers["Set-Cookie"])
        for _ in range(auth.MAX_FAILURES):
            post("/api/login", {"name": "sep", "password": "sai"}, cf)
        self.assertEqual(post("/api/login", {"name": "sep", "password": PASSWORD}, cf)[0], 429)
        other = {"CF-Connecting-IP": "198.51.100.7"}  # khóa theo IP thật, người khác vẫn vào được
        self.assertEqual(post("/api/login", {"name": "sep", "password": PASSWORD}, other)[0], 200)

    def test_staff_profile_status_history_and_stats(self):
        body = {"name": "kts.an", "password": PASSWORD, "role": "editor", "full_name": "Trần An",
                "phone": "0912 345 678", "email": "an@khoi.vn", "position": "Kiến trúc sư",
                "joined_on": "2026-01-05", "status": "active"}
        self.assertEqual(self.call("nhanvien", "/api/users", body)[0], 403)
        self.assertEqual(self.call("sep", "/api/users", {**body, "email": "sai"})[0], 400)
        status, staff = self.call("sep", "/api/users", body)
        self.assertEqual(status, 200)
        an = next(u for u in staff if u["name"] == "kts.an")
        self.assertEqual((an["full_name"], an["position"], an["status"]), ("Trần An", "Kiến trúc sư", "active"))
        self.assertNotIn("hash", an)
        cookie = self.login("kts.an")
        self.assertEqual(self.call("sep", "/api/users/history?name=kts.an")[1][0]["success"], 1)
        # sửa hồ sơ không đăng xuất; khóa thì đăng xuất và không đăng nhập lại được
        self.call("sep", "/api/users", {**body, "password": "", "phone": "0987 654 321"})
        self.assertEqual(self.raw("/api/drafts", cookie=cookie)[0], 200)
        self.call("sep", "/api/users", {**body, "password": "", "status": "locked"})
        self.assertEqual(self.raw("/api/drafts", cookie=cookie)[0], 401)
        status, _, _ = self.raw("/api/login", {"name": "kts.an", "password": PASSWORD})
        self.assertEqual(status, 429)
        self.assertEqual(self.call("sep", "/api/users", {"name": "sep", "role": "admin", "status": "left"})[0], 400)
        # thống kê công việc
        self.make(1)
        nv = next(u for u in self.call("sep", "/api/users")[1] if u["name"] == "nhanvien")
        self.assertEqual(nv["stats"], {"created": 1, "published": 0, "approved": 0})

    def test_old_json_data_is_migrated(self):
        import json as j
        base = config.DRAFTS.parent
        db._ready.clear()
        db.path().unlink()
        (base / "users.json").write_text(j.dumps({"cu": {"role": "admin", "salt": "00" * 16,
                                                         "hash": auth._hash("mat-khau-cu", "00" * 16)}}))
        (base / "agent").mkdir(exist_ok=True)
        (base / "agent" / "leads.json").write_text(j.dumps({"9": {"id": "9", "name": "Lan", "phone": "0912",
            "need": "nhà", "source": "Messenger", "status": "won", "first_seen": "2026-12-16T10:00:00",
            "last_seen": "2026-12-16T11:00:00"}}))
        self.assertIn("cu", auth.users())
        self.assertTrue(auth.login("cu", "mat-khau-cu", "1.1.1.1"))
        from autopost import agent
        self.assertEqual(agent.leads()[0]["status"], "won")
        self.assertTrue((base / "users.json.migrated").exists())
        self.assertFalse((base / "users.json").exists())

    def test_session_survives_restart_and_ends_on_logout(self):
        cookie = self.cookies["nhanvien"]
        status, _, headers = self.raw("/api/me", cookie=cookie)
        self.assertIn("Max-Age=34560000", headers["Set-Cookie"])  # gia hạn 400 ngày mỗi lần mở trang
        db._ready.clear()  # như khởi động lại server: phiên vẫn còn trong cơ sở dữ liệu
        self.assertEqual(self.raw("/api/drafts", cookie=cookie)[0], 200)
        token = cookie.split("=", 1)[1]
        self.assertFalse(db.one("SELECT 1 FROM sessions WHERE token_hash = ?", (token,)))  # chỉ lưu mã băm
        self.call("nhanvien", "/api/logout", {})
        self.assertEqual(self.raw("/api/drafts", cookie=cookie)[0], 401)

    def test_request_protections(self):
        cookie = self.cookies["sep"]
        self.assertEqual(self.raw("/api/logout", {}, cookie, header=False)[0], 403)
        self.assertEqual(
            self.call("", "/api/setup", {"name": "hacker", "password": PASSWORD})[0], 400)
        for bad in ("/api/drafts/..%2f..%2fusers.json", "/..%2fconfig.py",
                    self.make() + "/images/meta.json"):
            self.assertEqual(self.raw(bad, cookie=cookie)[0], 404)
        for _ in range(auth.MAX_FAILURES):
            self.assertEqual(self.raw("/api/login", {"name": "sep", "password": "sai"})[0], 401)
        self.assertEqual(self.raw("/api/login", {"name": "sep", "password": PASSWORD})[0], 429)

    def test_removed_user_is_signed_out_and_last_admin_kept(self):
        self.call("sep", "/api/users/delete", {"name": "khac"})
        self.assertEqual(self.call("khac", "/api/drafts")[0], 401)
        self.assertEqual(self.call("sep", "/api/users/delete", {"name": "sep"})[0], 400)


    # ---------- Lịch nội dung, hẹn giờ đăng, khung thương hiệu ----------
    def test_calendar_plan_then_create_draft(self):
        plan = {"items": [{"pillar": "tips", "title": f"Bài {i}", "brief": "Dặn", "style": "japandi",
                           "space": "kitchen"} for i in range(6)] + [{"title": ""}]}
        with patch.object(gemini, "generate_json", return_value=plan) as gen:
            status, r = self.call("nhanvien", "/api/calendar/plan", {
                "start": "2099-01-05", "weeks": 2, "per_week": 3, "focus": "nhà phố"})
        self.assertEqual((status, r["added"]), (200, 6), r)
        self.assertIn("nhà phố", gen.call_args.args[0])
        days = [i["day"] for i in r["items"]]
        self.assertEqual(days[:3], ["2099-01-05", "2099-01-07", "2099-01-09"])  # T2, T4, T6
        self.assertEqual(self.call("nhanvien", "/api/calendar/plan", {
            "start": "2099-01-05", "weeks": 9, "per_week": 3})[0], 400)
        item = r["items"][0]
        self.assertEqual(self.call("nhanvien", "/api/calendar/delete", {"id": item["id"]})[0], 403)
        post = {"message": "Bài theo lịch", "image_prompts": ["a", "b"]}
        with patch.object(gemini, "generate_json", return_value=post) as gen, \
                patch.object(gemini, "generate_image", return_value=(b"img", "image/jpeg")):
            self.assertEqual(self.call("nhanvien", "/api/calendar/draft", {"id": item["id"], "count": 2})[0], 202)
            job = self.wait("nhanvien")
        self.assertEqual(job["status"], "done", job)
        self.assertIn("Bài 0", gen.call_args.args[0])
        saved = self.call("nhanvien", "/api/calendar")[1]["items"][0]
        self.assertEqual(saved["draft"], job["draft"])
        self.assertEqual(self.call("sep", "/api/calendar/delete", {"id": item["id"]})[0], 200)

    def test_scheduled_publish(self):
        path = self.make()
        rev = self.call("sep", path)[1]["revision"]
        self.assertEqual(self.call("sep", path + "/publish", {"revision": rev, "scheduled": "2000-01-01T10:00"})[0], 400)
        when = time.strftime("%Y-%m-%dT%H:%M", time.localtime(time.time() + 86400))
        with patch.object(facebook, "request_json", side_effect=[{"id": "1"}, {"id": "2"}, {"id": "9"}]) as fb:
            status, draft = self.call("sep", path + "/publish", {"revision": rev, "scheduled": when})
        self.assertEqual((status, draft["status"], draft["scheduled_at"]), (200, "scheduled", when))
        body = fb.call_args.args[1].decode()
        self.assertIn("published=false", body)
        self.assertIn("scheduled_publish_time=", body)

    @unittest.skipIf(Image is None, "cần Pillow")
    def test_brand_frame_adds_4x5_image(self):
        path = self.make(1)
        folder = config.DRAFTS / path.rsplit("/", 1)[1]
        buf = io.BytesIO()
        Image.new("RGB", (800, 600), (200, 180, 160)).save(buf, "JPEG")
        (folder / "image-01.jpg").write_bytes(buf.getvalue())
        status, draft = self.call("nhanvien", path + "/frame", {"image": "image-01.jpg", "title": "🏡 Nhà phố đẹp"})
        self.assertEqual((status, draft["images"]), (200, ["image-01.jpg", "image-01_khung.jpg"]))
        with Image.open(folder / "image-01_khung.jpg") as framed:
            self.assertEqual(framed.size, (1080, 1350))
        self.assertEqual(self.call("khac", path + "/frame", {"image": "image-01.jpg"})[0], 403)

    # ---------- Đợt 2: bộ ảnh nhất quán, trước – sau, ảnh bìa ----------
    def test_consistent_set_uses_first_image_as_reference(self):
        post = {"message": "Bài", "image_prompts": ["a", "b", "c"]}
        with patch.object(gemini, "generate_json", return_value=post), \
                patch.object(gemini, "generate_image", return_value=(b"first", "image/png")) as gen:
            self.call("nhanvien", "/api/drafts", {"style": "modern", "space": "living", "angle": "mixed",
                                                  "topic": "", "count": 3, "consistent": True})
            self.assertEqual(self.wait("nhanvien")["status"], "done")
        self.assertEqual(len(gen.call_args_list[0].args), 1)
        for call in gen.call_args_list[1:]:
            self.assertEqual(call.args[1:], (b"first", "image/png"))
            self.assertIn("SAME project", call.args[0])

    def jpeg(self, color=(200, 180, 160)):
        buf = io.BytesIO()
        Image.new("RGB", (900, 700), color).save(buf, "JPEG")
        return buf.getvalue()

    @unittest.skipIf(Image is None, "cần Pillow")
    def test_before_after_draft(self):
        status, up, _ = self.raw("/api/refs/image", self.jpeg(), self.cookies["nhanvien"], ctype="image/jpeg")
        up = json.loads(up)
        body = {"id": up["id"], "image": up["images"][0], "style": "japandi", "space": "living", "topic": ""}
        self.assertEqual(self.call("nhanvien", "/api/before-after/draft", body)[0], 400)  # chưa xác nhận
        self.assertEqual(self.call("khac", "/api/before-after/draft", {**body, "owned": True})[0], 404)
        with patch.object(gemini, "generate_image", return_value=(self.jpeg((90, 80, 70)), "image/jpeg")), \
                patch.object(gemini, "generate_json", return_value={"message": "Trước và sau", "title": "Phòng khách"}):
            self.assertEqual(self.call("nhanvien", "/api/before-after/draft", {**body, "owned": True})[0], 202)
            job = self.wait("nhanvien")
        self.assertEqual(job["status"], "done", job)
        draft = self.call("nhanvien", "/api/drafts/" + job["draft"])[1]
        self.assertEqual(len(draft["images"]), 3)
        self.assertIn("phối cảnh ý tưởng", draft["message"])
        with Image.open(config.DRAFTS / job["draft"] / draft["images"][0]) as first:
            self.assertEqual(first.size, (1080, 1350))

    @unittest.skipIf(Image is None, "cần Pillow")
    def test_cover_goes_first(self):
        path = self.make(1)
        (config.DRAFTS / path.rsplit("/", 1)[1] / "image-01.jpg").write_bytes(self.jpeg())
        self.assertEqual(self.call("nhanvien", path + "/cover", {"image": "image-01.jpg", "title": "🏠"})[0], 400)
        status, draft = self.call("nhanvien", path + "/cover", {"image": "image-01.jpg", "title": "Nhà phố đẹp",
                                                                 "subtitle": "5 mẹo"})
        self.assertEqual((status, draft["images"]), (200, ["00-bia.jpg", "image-01.jpg"]))

    # ---------- Đợt 3: mẫu bài, chấm điểm, chuỗi bài, hiệu quả ----------
    def test_template_and_insights_flow_into_prompt(self):
        stats = [{"id": f"p{i}", "message": f"Bài {i}", "created_time": "2026-12-01T12:00:00+0000",
                  "reactions": {"summary": {"total_count": i}}, "comments": {"summary": {"total_count": 1}},
                  "shares": {"count": i}} for i in range(4)]
        self.assertEqual(self.call("nhanvien", "/api/insights/refresh", {})[0], 403)
        with patch.object(facebook, "post_stats", return_value=stats), \
                patch.object(gemini, "generate_json", return_value={"lessons": "Mở đầu bằng câu hỏi; bài ngắn",
                                                                    "best_hours": "20h"}):
            status, r = self.call("sep", "/api/insights/refresh", {})
        self.assertEqual((status, r["posts"][0]["id"], r["posts"][0]["score"]), (200, "p3", 3 + 3 + 15))
        post = {"message": "Bài", "image_prompts": ["a"]}
        with patch.object(gemini, "generate_json", return_value=post) as gen, \
                patch.object(gemini, "generate_image", return_value=(b"img", "image/jpeg")):
            self.call("nhanvien", "/api/drafts", {"style": "modern", "space": "living", "angle": "mixed",
                                                  "topic": "", "count": 1, "template": "mistakes"})
            self.assertEqual(self.wait("nhanvien")["status"], "done")
        prompt = gen.call_args.args[0]
        self.assertIn("sai lầm", prompt)
        self.assertIn("Mở đầu bằng câu hỏi", prompt)
        self.assertEqual(self.call("nhanvien", "/api/drafts", {"style": "modern", "space": "living", "angle": "mixed",
                                                               "count": 1, "template": "xyz"})[0], 400)

    def test_review_returns_score_and_hooks(self):
        path = self.make(1)
        result = {"score": 140, "checks": [{"name": "Mở đầu", "ok": False, "note": "Nhạt"}],
                  "hooks": ["Nhà 4 m có sáng được không?", "3 mẹo", "Bí mật"], "suggestions": ["Thêm CTA"]}
        with patch.object(gemini, "generate_json", return_value=result) as gen:
            status, r = self.call("khac", path + "/review", {})
        self.assertEqual((status, r["score"], len(r["hooks"])), (200, 100, 3))
        self.assertIn("Bài mới", gen.call_args.args[0])

    def test_series_makes_linked_drafts_with_same_seed(self):
        plan = {"title": "Nhà phố xanh", "parts": [{"space": "facade", "focus": "Mặt tiền"},
                                                  {"space": "living", "focus": "Phòng khách"},
                                                  {"space": "nope", "focus": "Bếp"}]}
        post = {"message": "Phần", "image_prompts": ["a", "b"]}
        with patch.object(gemini, "generate_json", side_effect=[plan, post, post, post]), \
                patch.object(gemini, "generate_image", return_value=(b"seed", "image/jpeg")) as img:
            self.assertEqual(self.call("nhanvien", "/api/series", {"style": "tropical", "topic": "nhà phố",
                                                                   "parts": 3, "count": 2})[0], 202)
            job = self.wait("nhanvien")
        self.assertEqual(job["status"], "done", job)
        drafts = [d for d in self.call("nhanvien", "/api/drafts")[1] if d["series"]]
        self.assertEqual(sorted(d["series"]["part"] for d in drafts), [1, 2, 3])
        self.assertEqual(len({d["series"]["id"] for d in drafts}), 1)
        self.assertEqual(len(img.call_args_list[0].args), 1)  # chỉ ảnh đầu tiên tạo tự do
        self.assertTrue(all(c.args[1] == b"seed" for c in img.call_args_list[1:]))
        self.assertEqual(self.call("nhanvien", "/api/series", {"style": "tropical", "parts": 9, "count": 2})[0], 400)

    # ---------- Đợt 4: bộ nhận diện, chuyển thể, nối agent, video ----------
    def test_brandkit_applies_to_new_posts_and_review(self):
        self.assertEqual(self.call("nhanvien", "/api/brandkit", {"signature": "x"})[0], 403)
        self.assertEqual(self.call("sep", "/api/brandkit", {"accent": "đỏ"})[0], 400)
        self.assertEqual(self.call("sep", "/api/brandkit", {"hashtags": "khong-co-thang"})[0], 400)
        status, kit = self.call("sep", "/api/brandkit", {"signature": "Hotline: 0900 000 000",
                                                        "hashtags": "#KHOI #NhaDep", "banned_words": "giá rẻ"})
        self.assertEqual(status, 200)
        post = {"message": "Thiết kế giá rẻ cho bạn #nhadep", "image_prompts": ["a"]}
        with patch.object(gemini, "generate_json", return_value=post) as gen, \
                patch.object(gemini, "generate_image", return_value=(b"img", "image/jpeg")):
            self.call("nhanvien", "/api/drafts", {"style": "modern", "space": "living", "angle": "mixed",
                                                  "topic": "", "count": 1})
            job = self.wait("nhanvien")
        self.assertIn("Tuyệt đối không dùng", gen.call_args.args[0])
        draft = self.call("nhanvien", "/api/drafts/" + job["draft"])[1]
        self.assertIn("Hotline: 0900 000 000", draft["message"])
        self.assertTrue(draft["message"].endswith("#KHOI"), draft["message"])  # #NhaDep đã có (khác hoa thường)
        with patch.object(gemini, "generate_json", return_value={"score": 95, "checks": [], "hooks": ["a"]}):
            r = self.call("nhanvien", f"/api/drafts/{job['draft']}/review", {})[1]
        self.assertEqual((r["score"], r["checks"][0]["name"]), (60, "Từ cấm"))

    def test_posts_lead_with_price_by_default(self):
        self.assertEqual(self.call("sep", "/api/brandkit", {"offer": "Phối cảnh 3D\nBản vẽ mặt bằng",
                                                               "market_price": "300-500K/m²"})[0], 200)
        post = {"message": "Bài", "image_prompts": ["a"]}
        body = {"style": "indochine", "space": "living", "angle": "mixed", "topic": "", "count": 1}
        with patch.dict(os.environ, {"PRICE_INFO": "Giá thiết kế: 100.000đ/m²"}), \
                patch.object(gemini, "generate_json", return_value=post) as gen, \
                patch.object(gemini, "generate_image", return_value=(b"img", "image/jpeg")):
            for template, led in (("", True), ("free", False), ("story", False)):
                self.call("nhanvien", "/api/drafts", {**body, "template": template})
                self.assertEqual(self.wait("nhanvien")["status"], "done")
                prompt = gen.call_args.args[0]
                self.assertEqual("TIẾP CẬN KHÁCH BẰNG GIÁ" in prompt, led, template)
                self.assertEqual("300-500K/m²" in prompt, led, template)
                self.assertEqual("Phối cảnh 3D; Bản vẽ mặt bằng" in prompt, led, template)
        self.assertNotIn("TIẾP CẬN", content.price_rules(""))  # chưa khai báo giá thì không mở bài bằng giá

    def test_channels_saved_on_draft(self):
        path = self.make(1)
        out = {"instagram": "IG", "video": "[0-3s] ...", "zalo": "Chào anh",
               "website": {"title": "T", "meta": "M", "slug": "t", "body": "## A"}}
        with patch.object(gemini, "generate_json", return_value=out):
            status, draft = self.call("khac", path + "/channels", {})
        self.assertEqual((status, draft["channels"]["website"]["body"]), (200, "## A"))
        self.assertEqual(self.call("khac", path)[1]["channels"]["zalo"], "Chào anh")

    def test_question_topics_and_add_to_calendar(self):
        from autopost import agent
        with patch.object(agent, "recent_log", return_value=[
                {"time": "2099-01-01T00:00:00", "kind": "message", "text": "Nhà 4m ngang thiết kế sao?"}]), \
                patch.object(gemini, "generate_json", return_value={"topics": [
                    {"question": "Nhà 4m", "count": 5, "title": "Nhà 4 m ngang", "brief": "B", "space": "home"}]}) as gen:
            status, r = self.call("nhanvien", "/api/calendar/suggest", {})
        self.assertEqual((status, r["topics"][0]["count"]), (200, 5))
        self.assertIn("Nhà 4m ngang thiết kế sao?", gen.call_args.args[0])
        status, item = self.call("nhanvien", "/api/calendar/add", {"day": "2099-02-01", "title": "Nhà 4 m ngang",
                                                                  "brief": "B", "pillar": "tips", "style": "modern",
                                                                  "space": "home"})
        self.assertEqual((status, item["day"]), (200, "2099-02-01"))
        self.assertEqual(self.call("nhanvien", "/api/calendar/add", {"day": "2099-02-01", "title": "x",
                                                                    "pillar": "bad"})[0], 400)

    @staticmethod
    def wav(seconds=1.0):
        import wave
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1), w.setsampwidth(2), w.setframerate(24000)
            w.writeframes(b"\x00\x00" * int(24000 * seconds))
        return buf.getvalue()

    @unittest.skipIf(Image is None, "cần Pillow")
    def test_reels_module_script_voice_build_publish(self):
        from autopost import video
        try:
            video.ffmpeg()
        except RuntimeError:
            self.skipTest("chưa có ffmpeg")
        path = self.make(2)
        name = path.rsplit("/", 1)[1]
        for i, color in ((1, (200, 150, 100)), (2, (60, 90, 120))):
            (config.DRAFTS / name / f"image-0{i}.jpg").write_bytes(self.jpeg(color))
        script = {"title": "Nhà phố sáng", "caption": "Xem ngay",
                  "scenes": [{"image": 1, "headline": "Nhà 4 m vẫn sáng?", "narration": "Nhà bốn mét có sáng được không?"},
                             {"image": 9, "headline": "Giếng trời", "narration": "Giếng trời đưa nắng xuống sâu."},
                             {"image": 2, "headline": "", "narration": ""}]}
        self.assertEqual(self.call("khac", "/api/reels", {"draft": name, "voice": "Kore"})[0], 403)
        with patch.object(gemini, "generate_json", return_value=script) as gen:
            status, reel = self.call("nhanvien", "/api/reels", {"draft": name, "voice": "Kore", "topic": "giếng trời"})
        self.assertEqual(status, 200, reel)
        self.assertEqual(len(gen.call_args.args[1]), 2)  # AI được xem ảnh
        self.assertEqual([s["image"] for s in reel["scenes"]], ["01.jpg", "02.jpg"])  # ảnh 9 kẹp về 2, cảnh rỗng bỏ
        self.assertIn("#KHOIArchitects", reel["caption"])
        rid = reel["id"]
        scenes = reel["scenes"] + [{"image": "02.jpg", "headline": "Nhắn KHÓI", "narration": "Nhắn tin cho KHÓI nhé."}]
        status, reel = self.call("nhanvien", f"/api/reels/{rid}/save", {"title": "Tên mới", "caption": "Mô tả",
                                                                        "voice": "Leda", "music": "", "scenes": scenes})
        self.assertEqual((status, len(reel["scenes"]), reel["voice"]), (200, 3, "Leda"))
        self.assertEqual(self.call("nhanvien", f"/api/reels/{rid}/save", {"voice": "Bob", "scenes": scenes})[0], 400)
        with patch.object(video, "MIN_SCENE", 0.5), \
                patch.object(gemini, "speak", return_value=self.wav(0.6)) as speak:
            self.assertEqual(self.call("nhanvien", f"/api/reels/{rid}/build", {})[0], 202)
            job = self.wait_long("nhanvien")
            self.assertEqual(job["status"], "done", job)
            self.assertEqual(speak.call_count, 3)
            self.assertEqual(speak.call_args.args[1], "Leda")
            # Dựng lại không đổi lời: dùng giọng đã lưu, không gọi Gemini nữa
            self.call("nhanvien", f"/api/reels/{rid}/build", {})
            self.assertEqual(self.wait_long("nhanvien")["status"], "done")
            self.assertEqual(speak.call_count, 3)
        reel = self.call("nhanvien", f"/api/reels/{rid}")[1]
        self.assertEqual(reel["status"], "ready")
        self.assertAlmostEqual(reel["seconds"], 3 * (0.15 + 0.6 + 0.35), places=1)
        status, data, headers = self.raw(f"/api/reels/{rid}/video", cookie=self.cookies["nhanvien"])
        self.assertEqual((status, headers["Content-Type"], data[4:8]), (200, "video/mp4", b"ftyp"))
        self.assertEqual(self.call("nhanvien", f"/api/reels/{rid}/publish", {})[0], 403)
        with patch.object(facebook, "request_json", side_effect=[
                {"video_id": "v1", "upload_url": "https://rupload.facebook.com/x/v1"}, {"success": True},
                {"success": True}]) as fb:
            status, reel = self.call("sep", f"/api/reels/{rid}/publish", {})
        self.assertEqual((status, reel["reel"]["id"]), (200, "v1"))
        self.assertEqual(fb.call_args_list[1].args[1], data)
        self.assertIn("description=M", fb.call_args_list[2].args[1].decode())
        self.assertEqual(self.call("sep", f"/api/reels/{rid}/publish", {})[0], 400)
        self.assertEqual(self.call("khac", f"/api/reels/{rid}/delete", {})[0], 403)
        self.assertEqual(self.call("nhanvien", f"/api/reels/{rid}/delete", {})[0], 200)

    @unittest.skipIf(Image is None, "cần Pillow")
    def test_reel_from_post_uses_picked_images_in_order(self):
        path = self.make(3)
        name = path.rsplit("/", 1)[1]
        script = {"title": "T", "scenes": [{"image": 1, "headline": "A", "narration": "Một"},
                                           {"image": 2, "headline": "B", "narration": "Hai"}]}
        with patch.object(gemini, "generate_json", return_value=script) as gen:
            status, reel = self.call("nhanvien", "/api/reels", {"draft": name, "voice": "Aoede",
                                                                "images": ["image-03.jpg", "image-01.jpg"]})
        self.assertEqual((status, len(reel["images"])), (200, 2), reel)
        self.assertEqual(len(gen.call_args.args[1]), 2)
        self.assertEqual(self.call("nhanvien", "/api/reels", {"draft": name, "voice": "Aoede",
                                                              "images": ["khong-co.jpg"]})[0], 404)

    @unittest.skipIf(Image is None, "cần Pillow")
    def test_tour_plan_shots_regen_and_build_with_ai_clip(self):
        from autopost import video, video_ai
        try:
            video.ffmpeg()
        except RuntimeError:
            self.skipTest("chưa có ffmpeg")
        status, up, _ = self.raw("/api/refs/image", self.jpeg(), self.cookies["nhanvien"], ctype="image/jpeg")
        up = json.loads(up)
        plan = {"title": "Tham quan nhà phố", "caption": "Cùng xem", "design": "modern white house, timber",
                "shots": [{"space": "Mặt tiền", "view": "Wide view of the facade", "ref": 1, "motion": "pull_out",
                           "headline": "Nhà phố xanh", "narration": "Chào mừng đến ngôi nhà."},
                          {"space": "Phòng khách", "view": "Living room", "ref": 5, "motion": "bay", "visible": False,
                           "headline": "Phòng khách", "narration": "Phòng khách rộng và sáng."},
                          {"space": "Bếp", "view": "Kitchen", "ref": 1, "motion": "pan_left", "visible": False,
                           "headline": "Bếp", "narration": "Bếp nhìn ra sân trong."},
                          {"space": "Sai", "view": "", "narration": "thiếu view"}]}
        calls = []

        def fake_image(prompt, image=None, mime="image/jpeg", extra=()):
            calls.append((prompt, image, len(extra)))
            if "Kitchen" in prompt and len([c for c in calls if "Kitchen" in c[0]]) == 1:
                raise RuntimeError("bị chặn")
            return self.jpeg((90, 120, 150)), "image/jpeg"
        body = {"id": up["id"], "images": up["images"], "owned": True, "mode": "tour", "shots": 6, "voice": "Kore"}
        with patch.object(gemini, "generate_json", return_value=plan), \
                patch.object(gemini, "generate_image", side_effect=fake_image):
            status, reel = self.call("nhanvien", "/api/reels", body)
            self.assertEqual(status, 200, reel)
            self.assertEqual((reel["kind"], len(reel["scenes"])), ("tour", 3))
            self.assertEqual(reel["scenes"][1]["motion"], "push_in")  # chuyển động lạ -> mặc định
            job = self.wait_long("nhanvien")
        self.assertEqual(job["status"], "done", job)
        reel = self.call("nhanvien", f"/api/reels/{reel['id']}")[1]
        rid = reel["id"]
        self.assertEqual([bool(x["image"]) for x in reel["scenes"]], [True, True, False])
        self.assertIn("Cảnh 3", reel["error"])
        self.assertTrue(all(c[1] for c in calls))  # luôn gửi ảnh gốc làm mẫu
        self.assertIn("Re-photograph the EXACT same Mặt tiền", calls[0][0])  # ảnh gốc đã thấy: chụp lại
        living = next(c for c in calls if "Living room" in c[0])
        self.assertIn("SAME house", living[0])  # không gian mới: thiết kế cho khớp
        self.assertEqual(living[2], 0)  # chưa có phòng nào dựng trước để làm mẫu
        self.assertEqual(self.call("nhanvien", f"/api/reels/{rid}/build", {})[0], 400)  # còn cảnh thiếu ảnh
        with patch.object(gemini, "generate_image", side_effect=fake_image):
            self.assertEqual(self.call("nhanvien", f"/api/reels/{rid}/shots", {"scenes": [2]})[0], 202)
            self.assertEqual(self.wait_long("nhanvien")["status"], "done")
        kitchen = [c for c in calls if "Kitchen" in c[0]][-1]
        self.assertEqual(kitchen[2], 1)  # làm lại bếp: lấy phòng khách đã dựng làm mẫu thêm
        reel = self.call("nhanvien", f"/api/reels/{rid}")[1]
        self.assertTrue(all(x["image"] for x in reel["scenes"]))
        for name in [x["image"] for x in reel["scenes"]] + reel["refs"]:  # ảnh cảnh và ảnh gốc tải được
            status, _, headers = self.raw(f"/api/reels/{rid}/images/{name}", cookie=self.cookies["nhanvien"])
            self.assertEqual((status, headers["Content-Type"]), (200, "image/jpeg"), name)
        scenes = reel["scenes"]
        scenes[1]["engine"], scenes[1]["motion"] = "ai", "orbit_left"
        status, reel = self.call("nhanvien", f"/api/reels/{rid}/save", {"title": "T", "caption": "C", "voice": "Kore",
                                                                        "music": "", "scenes": scenes})
        self.assertEqual((reel["scenes"][1]["engine"], reel["scenes"][1]["motion"]), ("ai", "orbit_left"))
        clip = config.DRAFTS.parent / "clip.mp4"
        video._run(["-f", "lavfi", "-i", "color=c=red:s=720x1280:d=2:r=24", "-pix_fmt", "yuv420p", str(clip)])
        with patch.object(video, "MIN_SCENE", 0.5), patch.object(gemini, "speak", return_value=self.wav(0.5)), \
                patch.object(video_ai, "generate_clip", return_value=clip.read_bytes()) as gen_clip:
            self.call("nhanvien", f"/api/reels/{rid}/build", {})
            job = self.wait_long("nhanvien")
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(gen_clip.call_count, 1)
        self.assertEqual(gen_clip.call_args.args[3], "orbit_left")
        reel = self.call("nhanvien", f"/api/reels/{rid}")[1]
        self.assertAlmostEqual(reel["seconds"], 3 * 1.0, places=1)
        status, data, _ = self.raw(f"/api/reels/{rid}/video", cookie=self.cookies["nhanvien"])
        self.assertEqual((status, data[4:8]), (200, b"ftyp"))

    def test_video_ai_operation_flow(self):
        from autopost import video_ai
        with patch.dict("os.environ", {"VIDEO_AI_MODEL": "veo-test", "GEMINI_API_KEY": "k"}), \
                patch.object(video_ai, "POLL_EVERY", 0), \
                patch.object(video_ai, "request_json", side_effect=[
                    {"name": "operations/1"}, {"name": "operations/1", "done": False},
                    {"done": True, "response": {"generateVideoResponse": {"generatedSamples": [
                        {"video": {"bytesBase64Encoded": "AAAA"}}]}}}]) as req:
            self.assertEqual(video_ai.generate_clip(b"img", "image/jpeg", "Facade", "rise"), b"\x00\x00\x00")
        body = json.loads(req.call_args_list[0].args[1])
        self.assertIn("veo-test:predictLongRunning", req.call_args_list[0].args[0])
        self.assertEqual(body["parameters"]["aspectRatio"], "9:16")
        self.assertIn("crane up", body["instances"][0]["prompt"])
        with patch.dict("os.environ", {"VIDEO_AI_MODEL": ""}):
            self.assertFalse(video_ai.ready())

    def test_caption_chunks_follow_speech(self):
        from autopost import video
        chunks = video.caption_chunks("Nhà bốn mét vẫn sáng. Nhờ giếng trời và cửa kính lớn ở cả hai đầu nhà", 4.0)
        self.assertEqual(chunks[0][0], "Nhà bốn mét vẫn sáng.")
        self.assertEqual(chunks[0][1], 0.15)
        self.assertAlmostEqual(chunks[-1][2], 4.15, places=1)
        self.assertTrue(all(len(c[0].split()) <= 6 for c in chunks))

    def wait_long(self, user):
        for _ in range(600):
            job = self.call(user, "/api/jobs")[1][-1]
            if job["status"] != "running":
                return job
            time.sleep(0.1)
        self.fail("job did not finish")

    def test_music_upload_checks_type(self):
        status, _, _ = self.raw("/api/music?name=bai.exe", b"x", self.cookies["nhanvien"], ctype="audio/mpeg")
        self.assertEqual(status, 400)
        status, data, _ = self.raw("/api/music?name=nhac%20nen.mp3", b"ID3", self.cookies["nhanvien"], ctype="audio/mpeg")
        self.assertEqual((status, json.loads(data)["music"]), (200, ["nhac-nen.mp3"]))

    @unittest.skipUnless(Image, "cần pillow")
    def test_paste_clean_removes_old_logo_without_stamping(self):
        def png(color, size=(900, 600)):
            out = io.BytesIO()
            Image.new("RGB", size, color).save(out, "PNG")
            return out.getvalue()

        def jpeg(color, size=(900, 600)):
            out = io.BytesIO()
            Image.new("RGB", size, color).save(out, "JPEG")
            return out.getvalue()

        # Giả lập người dùng Ctrl+V lần lượt 2 ảnh chụp màn hình vào cùng 1 khung upload
        cookie = self.cookies["nhanvien"]
        s1, u1, _ = self.raw("/api/refs/image", png("#dcd6ce"), cookie, ctype="image/png")
        self.assertEqual(s1, 200)
        up = json.loads(u1)
        s2, u2, _ = self.raw(f"/api/refs/image?id={up['id']}", png("#c2b8ab"), cookie, ctype="image/png")
        self.assertEqual(s2, 200)
        up2 = json.loads(u2)
        self.assertEqual(up2["images"], ["photo-001.jpg", "photo-002.jpg"])

        # Kiểm tra bắt buộc xác nhận quyền sở hữu ảnh
        bad_body = {"id": up["id"], "images": up2["images"], "owned": False}
        self.assertEqual(self.call("nhanvien", "/api/rebrand/draft", bad_body)[0], 400)

        # Chế độ AI gỡ logo cũ (2 bước: nhận diện tọa độ + inpaint) + AI tự viết bài, KHÔNG đè thêm logo mới
        cleaned_img = jpeg("#e5e0d8", (900, 600))
        json_replies = [
            {"boxes": [{"box_2d": [490, 60, 515, 940]}, {"box_2d": [880, 430, 970, 570]}]},
            {"boxes": [[880, 430, 970, 570]]},
            {"message": "Bài biệt thự mới"},
        ]
        with patch.object(gemini, "generate_image", return_value=(cleaned_img, "image/jpeg")) as gen_img, \
                patch.object(gemini, "generate_json", side_effect=json_replies) as gen_txt:
            status, _ = self.call("nhanvien", "/api/rebrand/draft", {
                "id": up["id"],
                "images": up2["images"],
                "remove_old": True,
                "logo_hint": "logo góc dưới",
                "style": "modern",
                "kind": "photo",
                "topic": "Biệt thự 3 tầng Hà Đông",
                "message": "",
                "owned": True,
            })
            self.assertEqual(status, 202)
            job = self.wait("nhanvien")
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(gen_img.call_count, 2)
        self.assertIn("logo góc dưới", gen_txt.call_args_list[0].args[0])
        self.assertNotIn("watermark", gen_img.call_args_list[0].args[0].lower())
        self.assertEqual(gen_txt.call_count, 3)

        draft_path = "/api/drafts/" + job["draft"]
        draft = self.call("sep", draft_path)[1]
        self.assertEqual(len(draft["images"]), 2)
        self.assertIn("Bài biệt thự mới", draft["message"])
        # Ảnh xuất ra giữ đúng kích thước gốc 900x600 và góc trên phải sạch hoàn toàn (không bị đè logo mới)
        out_bytes = self.raw(f"{draft_path}/images/{draft['images'][0]}", cookie=self.cookies["sep"])[1]
        out_pil = Image.open(io.BytesIO(out_bytes))
        self.assertEqual(out_pil.size, (900, 600))
        tr_crop = out_pil.crop((680, 15, 885, 85))
        self.assertLessEqual(len(tr_crop.getcolors(maxcolors=50000) or []), 5)

        # Chế độ tự nhập nội dung + tắt gỡ logo
        with patch.object(gemini, "generate_image") as no_ai_img, \
                patch.object(gemini, "generate_json") as no_ai_txt:
            status, _ = self.call("nhanvien", "/api/rebrand/draft", {
                "id": up["id"],
                "images": ["photo-001.jpg"],
                "remove_old": False,
                "message": "Nội dung tự soạn sẵn",
                "owned": True,
            })
            self.assertEqual(status, 202)
            job2 = self.wait("nhanvien")
        self.assertEqual(job2["status"], "done", job2)
        no_ai_img.assert_not_called()
        no_ai_txt.assert_not_called()
        draft2 = self.call("sep", "/api/drafts/" + job2["draft"])[1]
        self.assertIn("Nội dung tự soạn sẵn", draft2["message"])

        # Thao tác gỡ logo trực tiếp trên ảnh trong bản nháp Chờ duyệt
        with patch.object(gemini, "generate_json", return_value={"boxes": [[850, 400, 960, 600]]}), \
                patch.object(gemini, "generate_image", side_effect=RuntimeError("blocked")):
            status, _ = self.call("nhanvien", f"/api/drafts/{job2['draft']}/rebrand", {
                "image": "image-01.jpg",
                "replace": False,
            })
            self.assertEqual(status, 202)
            job3 = self.wait("nhanvien")
        self.assertEqual(job3["status"], "done", job3)
        self.assertEqual(len(self.call("sep", "/api/drafts/" + job2["draft"])[1]["images"]), 2)


if __name__ == "__main__":
    unittest.main()
