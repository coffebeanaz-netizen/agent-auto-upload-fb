import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from autopost import agent, config, facebook, gemini, knowledge

PAGE = "999"


def stamp(minutes_ago=1):
    return (datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)).strftime("%Y-%m-%dT%H:%M:%S+0000")


def comment(cid, text, user="1", name="Lan"):
    return {"id": cid, "message": text, "from": {"id": user, "name": name}, "created_time": stamp(),
            "can_reply_privately": True}


class AgentTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for p in (patch.object(config, "DRAFTS", Path(tmp.name) / "drafts"),
                  patch.dict("os.environ", {"FB_PAGE_ID": PAGE, "FB_PAGE_TOKEN": "t",
                                            "BRAND_INFO": "KHÓI Architects. Thiết kế nhà phố.",
                                            "PRICE_INFO": "Giá thiết kế: 100.000đ/m²"})):
            p.start()
            self.addCleanup(p.stop)
        agent.status["warnings"].clear()
        agent.status["last_comments"] = 0.0
        patch.object(agent, "COMMENT_EVERY", 0).start()
        self.comments = []
        self.convs = []
        self.fb = {name: patch.object(facebook, name).start() for name in
                   ("reply_comment", "private_reply", "send_message")}
        self.fb["private_reply"].return_value = {"message_id": "m-agent"}
        self.fb["send_message"].return_value = {"message_id": "m-agent2"}
        patch.object(facebook, "recent_posts", return_value=[
            {"id": "p1", "message": "Nhà phố 3 tầng", "permalink_url": "https://fb/p1"}]).start()
        patch.object(facebook, "post_comments", side_effect=lambda pid: list(reversed(self.comments))).start()
        patch.object(facebook, "conversations", side_effect=lambda: self.convs).start()
        self.addCleanup(patch.stopall)
        agent.update_settings({"enabled": True})

    def reply(self, intent="price", handoff=False):
        return {"intent": intent, "handoff": handoff, "reply": "Dạ KHÓI gửi anh/chị", "private_message": "Chi tiết",
                "lead": {"phone": "", "need": "nhà phố"}}

    def test_knowledge_finds_relevant_chunk(self):
        (knowledge.folder() / "faq.txt").write_text(
            "Thời gian thiết kế nhà phố khoảng 20 ngày làm việc.\n\n" + "Nội dung khác không liên quan. " * 60,
            encoding="utf-8")
        sources = knowledge.rebuild([{"message": "Bài về phòng tắm đẹp", "created_time": "2026-12-16"}])
        self.assertIn("Tài liệu: faq.txt", sources)
        self.assertIn("Thông tin thương hiệu", sources)
        top = knowledge.search("thiết kế nhà phố mất bao lâu", k=3)
        self.assertTrue(any("20 ngày" in c["text"] for c in top), top)

    def test_first_poll_only_records_old_comments(self):
        self.comments = [comment("c1", "Giá bao nhiêu?")]
        with patch.object(gemini, "generate_json", return_value=self.reply()) as gen:
            agent.poll_once()
        gen.assert_not_called()
        self.fb["reply_comment"].assert_not_called()

    def test_new_comment_gets_public_and_private_reply_once(self):
        agent.poll_once()  # ghi nhận
        self.comments = [comment("c1", "Thiết kế nhà 5x20 giá sao ạ, sđt 0912 345 678"),
                         comment("c2", "Bài của Page", user=PAGE)]
        with patch.object(gemini, "generate_json", return_value=self.reply()) as gen:
            agent.poll_once()
            agent.poll_once()  # không trả lời lại
        self.assertEqual(gen.call_count, 1)
        self.assertIn("100.000đ/m²", gen.call_args.args[0])
        self.fb["reply_comment"].assert_called_once_with("c1", "Dạ KHÓI gửi anh/chị")
        self.fb["private_reply"].assert_called_once_with("c1", "Chi tiết")
        lead = agent.leads()[0]
        self.assertEqual((lead["name"], lead["phone"], lead["need"]), ("Lan", "0912345678", "nhà phố"))
        self.assertEqual([e["kind"] for e in agent.recent_log()][:2], ["private", "reply"])

    def test_comment_without_sender_is_still_answered(self):
        agent.poll_once()
        self.comments = [{"id": "c9", "message": "Cho mình xin báo giá", "created_time": stamp()}]
        with patch.object(gemini, "generate_json", return_value=self.reply()):
            agent.poll_once()
        self.fb["reply_comment"].assert_called_once_with("c9", "Dạ KHÓI gửi anh/chị")
        self.fb["private_reply"].assert_called_once()
        self.assertEqual(agent.leads()[0]["name"], "Khách (Facebook ẩn tên)")

    def test_spam_and_complaints_are_not_answered(self):
        agent.poll_once()
        self.comments = [comment("c1", "Mua follow giá rẻ", user="2"), comment("c2", "Làm ăn tệ quá", user="3")]
        with patch.object(gemini, "generate_json", side_effect=[self.reply("spam"), self.reply("complaint", True)]):
            agent.poll_once()
        self.fb["reply_comment"].assert_not_called()
        self.assertEqual([e["kind"] for e in agent.recent_log()][:2], ["handoff", "skip"])
        self.assertEqual([l["id"] for l in agent.leads()], ["3"])  # spam không thành khách

    def test_per_user_limit(self):
        agent.poll_once()
        self.comments = [comment(f"c{i}", "hỏi giá") for i in range(agent.MAX_PER_USER_HOUR + 2)]
        with patch.object(gemini, "generate_json", return_value=self.reply()):
            agent.poll_once()
        self.assertEqual(self.fb["reply_comment"].call_count, agent.MAX_PER_USER_HOUR)

    def test_log_keeps_last_lines(self):
        with patch.object(agent, "LOG_KEEP", 50), patch.object(agent, "LOG_CHECK_EVERY", 10):
            for i in range(120):
                agent.log("skip", n=i)
        lines = (agent._dir() / "log.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertLessEqual(len(lines), 50 + 10)
        self.assertEqual(agent.recent_log(1)[0]["n"], 119)

    def test_dashboard_is_not_blocked_while_agent_answers(self):
        import threading, time as t
        agent.poll_once()
        self.comments = [comment("c1", "giá?")]
        started, release = threading.Event(), threading.Event()
        def slow(*a, **k):
            started.set()
            release.wait(5)
            return self.reply()
        with patch.object(gemini, "generate_json", side_effect=slow):
            worker = threading.Thread(target=agent.poll_once)
            worker.start()
            started.wait(5)
            begin = t.time()
            agent.recent_log(); agent.leads(); agent.settings()  # trang web đọc trong lúc agent đang chờ Gemini
            self.assertLess(t.time() - begin, 1)
            release.set()
            worker.join(5)
        self.fb["reply_comment"].assert_called_once()

    def test_disabled_agent_does_nothing(self):
        agent.update_settings({"enabled": False})
        with patch.object(facebook, "recent_posts") as posts:
            agent.poll_once()
        posts.assert_not_called()

    def test_messenger_replies_within_24h_and_respects_staff(self):
        def conv(mid, text, minutes, page_msg=None):
            msgs = [{"id": mid, "message": text, "from": {"id": "7", "name": "Minh"}, "created_time": stamp(minutes)}]
            if page_msg:
                msgs.append({"id": page_msg[0], "message": "Nhân viên trả lời", "from": {"id": PAGE},
                             "created_time": stamp(page_msg[1])})
            return {"id": "t" + mid, "messages": {"data": msgs}}
        agent.poll_once()
        self.convs = [conv("m1", "Tư vấn giúp em nhà 4 tầng", 2),
                      conv("m2", "Cũ quá rồi", 60 * 25),
                      conv("m3", "Còn câu nữa", 1, page_msg=("staff", 5))]
        with patch.object(gemini, "generate_json", return_value=self.reply("consult")) as gen:
            agent.poll_once()
        self.fb["send_message"].assert_called_once_with("7", "Dạ KHÓI gửi anh/chị")
        self.assertIn("trợ lý tự động", gen.call_args.args[0])  # tin đầu tiên tự giới thiệu
        self.assertEqual(agent.recent_log()[0]["reason"], "nhân viên đang trả lời")

    def test_meta_label_message_is_not_staff_and_phone_is_kept(self):
        agent.poll_once()
        msgs = [{"id": "k2", "message": "tôi ở 120 Yên Lãng", "from": {"id": "7", "name": "Minh"}, "created_time": stamp(1)},
                {"id": "sys", "message": "Đã thêm nhãn tự động: Đã đặt giai đoạn", "from": {"id": PAGE}, "created_time": stamp(1)},
                {"id": "k1", "message": "0328422871", "from": {"id": "7", "name": "Minh"}, "created_time": stamp(2)},
                {"id": "m-agent", "message": "Dạ em là trợ lý", "from": {"id": PAGE}, "created_time": stamp(3)}]
        self.convs = [{"id": "t", "messages": {"data": msgs}}]
        with open(agent._dir() / "state.json", "r+", encoding="utf-8") as f:
            import json
            state = json.load(f); state["agent_messages"].append("m-agent"); f.seek(0); json.dump(state, f); f.truncate()
        with patch.object(gemini, "generate_json", return_value=self.reply("consult")) as gen:
            agent.poll_once()
        self.fb["send_message"].assert_called_once()
        self.assertIn("0328422871\ntôi ở 120 Yên Lãng", gen.call_args.args[0])
        self.assertEqual(agent.leads()[0]["phone"], "0328422871")

    def test_messenger_spam_gets_one_polite_decline_per_day(self):
        def conv(mid):
            return {"id": "t", "messages": {"data": [{"id": mid, "message": "Mua follow giá rẻ",
                    "from": {"id": "8", "name": "Bot"}, "created_time": stamp(1)}]}}
        agent.poll_once()
        spam = {**self.reply("spam"), "reply": ""}
        with patch.object(gemini, "generate_json", return_value=spam):
            self.convs = [conv("s1")]
            agent.poll_once()
            self.convs = [conv("s2")]
            agent.poll_once()
        self.fb["send_message"].assert_called_once_with("8", agent.SPAM_REPLY)
        self.assertEqual(agent.leads(), [])
        self.assertIn("đã trả lời từ chối", agent.recent_log()[0]["reason"])

    def test_email_alert_for_new_customer_and_new_phone(self):
        from autopost import notify
        with self.assertRaises(ValueError):
            agent.update_settings({"notify_email": "khong-hop-le"})
        agent.update_settings({"email_alerts": True, "notify_email": "boss@example.com"})
        sent = patch.object(notify, "send_later").start()
        patch.object(notify, "ready", return_value=True).start()

        def msg(mid, text):
            return {"id": "t" + mid, "messages": {"data": [
                {"id": mid, "message": text, "from": {"id": "8", "name": "Hà"}, "created_time": stamp(1)}]}}
        agent.poll_once()
        with patch.object(gemini, "generate_json", return_value=self.reply("consult")):
            self.convs = [msg("m1", "Tư vấn nhà phố giúp em")]
            agent.poll_once()
            self.convs = [msg("m2", "Em hỏi thêm chút")]
            agent.poll_once()  # khách cũ, chưa có SĐT: không gửi
            self.convs = [msg("m3", "Sđt em 0987 654 321")]
            agent.poll_once()
        self.assertEqual(sent.call_count, 2)
        self.assertIn("Khách mới", sent.call_args_list[0].args[1])
        self.assertEqual(sent.call_args_list[0].args[0], "boss@example.com")
        self.assertIn("0987654321", sent.call_args_list[1].args[1])
        self.assertIn("Tư vấn nhà phố", sent.call_args_list[0].args[2])

    def test_missing_messaging_permission_is_reported(self):
        agent.poll_once()
        self.comments = [comment("c1", "giá?")]
        self.fb["private_reply"].side_effect = RuntimeError("API trả lỗi HTTP 403: (#200) Requires pages_messaging")
        with patch.object(gemini, "generate_json", return_value=self.reply()):
            agent.poll_once()
        self.fb["reply_comment"].assert_called_once()
        self.assertIn("pages_messaging", agent.status["warnings"]["private"])


if __name__ == "__main__":
    unittest.main()
