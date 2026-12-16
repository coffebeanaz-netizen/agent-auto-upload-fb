import base64
import json
import os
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


if __name__ == "__main__":
    unittest.main()
