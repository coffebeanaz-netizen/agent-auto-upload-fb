import io
import json
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch

from autopost import auth, config, facebook, gemini, pipeline, web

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
        for store in (auth._sessions, auth._failures, web._jobs):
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
        self.assertTrue(message.endswith("Ảnh minh họa: An (CC BY 4.0)"), message)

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


if __name__ == "__main__":
    unittest.main()
