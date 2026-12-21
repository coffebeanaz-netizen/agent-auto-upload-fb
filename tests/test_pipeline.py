import base64
import json
import os
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs

from autopost import config, facebook, gemini, pipeline

SOURCE = "một hai ba bốn năm sáu bảy tám chín mười"


def output(kind, **block):
    return {"steps": [{"type": "thought"},
                      {"type": "model_output", "content": [{"type": kind, **block}]}]}


class PipelineTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = {"GEMINI_API_KEY": "k", "FB_PAGE_ID": "1", "FB_PAGE_TOKEN": "t"}
        for p in (patch.object(config, "DRAFTS", Path(tmp.name)),
                  patch.dict(os.environ, env, clear=True)):
            p.start()
            self.addCleanup(p.stop)

    def draft(self, message="Bài mới"):
        replies = [output("text", text='```json\n{"topic": "x"}\n```')]
        post = json.dumps({"message": message, "image_prompts": ["a cup", "a door"]})
        replies += [output("text", text=post)] * (3 if message == SOURCE else 1)
        replies += [output("image", data=base64.b64encode(data).decode(), mime_type="image/jpeg")
                    for data in (b"img1", b"img2")]
        with patch.object(gemini, "request_json", side_effect=replies) as call:
            return pipeline.create_draft(SOURCE, count=2), call

    def test_source_only_reaches_brief_step(self):
        folder, call = self.draft()
        bodies = [json.loads(c.args[1]) for c in call.call_args_list]
        seen = [SOURCE in b["input"][0]["text"] for b in bodies]
        self.assertEqual(seen, [True, False, False, False])
        self.assertEqual((folder / "image-02.jpg").read_bytes(), b"img2")

    def test_copied_text_is_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "trùng"):
            self.draft(SOURCE)

    def test_publish_once(self):
        folder, _ = self.draft()
        with patch.object(facebook, "request_json", side_effect=[{"id": "11"}, {"id": "12"}, {"id": "9"}]) as call:
            pipeline.publish_draft(folder.name)
            with self.assertRaises(RuntimeError):
                pipeline.publish_draft(folder.name)
        self.assertEqual(call.call_count, 3)
        for upload, data in zip(call.call_args_list, (b"img1", b"img2")):
            self.assertIn(b'name="published"\r\n\r\nfalse', upload.args[1])
            self.assertIn(data, upload.args[1])
        fields = parse_qs(call.call_args.args[1].decode())
        self.assertIn("Bài mới", fields["message"][0])
        self.assertEqual([json.loads(fields[f"attached_media[{i}]"][0])["media_fbid"]
                          for i in range(2)], ["11", "12"])

    def test_failed_upload_can_be_retried(self):
        folder, _ = self.draft()
        with patch.object(facebook, "request_json", side_effect=RuntimeError("mạng")):
            with self.assertRaisesRegex(RuntimeError, "mạng"):
                pipeline.publish_draft(folder.name)
        self.assertIn('"status": "draft"', (folder / "meta.json").read_text(encoding="utf-8"))

    def test_failed_publish_is_not_retried_blindly(self):
        folder, _ = self.draft()
        with patch.object(facebook, "request_json",
                          side_effect=[{"id": "11"}, {"id": "12"}, RuntimeError("mạng")]):
            with self.assertRaisesRegex(RuntimeError, "mạng"):
                pipeline.publish_draft(folder.name)
        with self.assertRaisesRegex(RuntimeError, "publishing"):
            pipeline.publish_draft(folder.name)

    def test_generated_image_metadata_is_stripped(self):
        jfif = b"\xff\xe0\x00\x10JFIF\x00\x01\x01\x01\x01,\x01,\x00\x00"
        c2pa = b"JP\x00\x01jumdc2pa-google-ai"
        app11 = b"\xff\xeb" + struct.pack(">H", len(c2pa) + 2) + c2pa
        exif = b"\xff\xe1\x00\x0cExif\x00\x00test"
        comment = b"\xff\xfe\x00\x0bgenerated"
        body = b"\xff\xdb\x00\x04\x00\x01\xff\xda\x00\x08\x01\x01\x00\x00?\x00\xab\xcd\xff\xd9"
        raw_jpg = b"\xff\xd8" + jfif + app11 + exif + comment + body
        reply = output("image", data=base64.b64encode(raw_jpg).decode(), mime_type="image/jpeg")
        with patch.object(gemini, "request_json", return_value=reply):
            cleaned, mime = gemini.generate_image("a house")
        self.assertEqual(mime, "image/jpeg")
        self.assertEqual(cleaned, b"\xff\xd8" + jfif + body)
        self.assertNotIn(b"c2pa", cleaned)
        self.assertNotIn(b"Exif", cleaned)

        def chunk(kind, payload):
            return struct.pack(">I", len(payload)) + kind + payload + b"\x00\x00\x00\x00"

        ihdr = chunk(b"IHDR", b"\x00" * 13)
        caBX = chunk(b"caBX", b"jumdc2pa")
        text = chunk(b"tEXt", b"Software\x00Gemini")
        idat = chunk(b"IDAT", b"\x78\x9c\x03\x00\x00\x00\x00\x01")
        iend = chunk(b"IEND", b"")
        raw_png = b"\x89PNG\r\n\x1a\n" + ihdr + caBX + text + idat + iend
        self.assertEqual(gemini.strip_metadata(raw_png), b"\x89PNG\r\n\x1a\n" + ihdr + idat + iend)


if __name__ == "__main__":
    unittest.main()
