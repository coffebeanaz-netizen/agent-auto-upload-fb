"""Đọc và đăng bài qua Graph API chính thức."""
import json
import os
import uuid
from urllib.parse import quote, urlencode

from . import config
from .http import request_json


def _url(path):
    return f"https://graph.facebook.com/{config.get('FB_GRAPH_VERSION', 'v26.0')}/{path}"


def fetch_posts(page, limit=5):
    """Lấy các bài có chữ gần nhất của một Page (ID hoặc username)."""
    token = os.environ.get("FB_READ_TOKEN") or config.get("FB_PAGE_TOKEN")
    query = urlencode({"fields": "id,message,permalink_url,created_time", "limit": limit})
    result = request_json(_url(f"{quote(page, safe='')}/posts?{query}"),
                          headers={"Authorization": f"Bearer {token}"})
    return [p for p in result.get("data", []) if p.get("message")]


def page_name():
    result = request_json(_url(f"{config.get('FB_PAGE_ID')}?fields=name"),
                          headers={"Authorization": f"Bearer {config.get('FB_PAGE_TOKEN')}"},
                          timeout=15)
    return result["name"]


def upload_photo(image, mime):
    """Tải ảnh lên ở trạng thái chưa đăng, trả về ID ảnh."""
    boundary = uuid.uuid4().hex
    body = (
        f'--{boundary}\r\nContent-Disposition: form-data; name="published"\r\n\r\n'
        f'false\r\n--{boundary}\r\n'
        f'Content-Disposition: form-data; name="source"; filename="image"\r\n'
        f'Content-Type: {mime}\r\n\r\n'
    ).encode("utf-8") + image + f"\r\n--{boundary}--\r\n".encode()
    return request_json(_url(f"{config.get('FB_PAGE_ID')}/photos"), body, {
        "Authorization": f"Bearer {config.get('FB_PAGE_TOKEN')}",
        "Content-Type": f"multipart/form-data; boundary={boundary}",
    })["id"]


def publish_post(message, photo_ids, scheduled=None):
    """Đăng một bài công khai gồm các ảnh đã tải lên.

    `scheduled`: thời điểm Unix để Facebook tự đăng (10 phút đến 30 ngày tới); máy tắt vẫn đăng.
    """
    fields = {"message": message}
    if scheduled:
        fields.update(published="false", scheduled_publish_time=str(int(scheduled)))
    for i, photo_id in enumerate(photo_ids):
        fields[f"attached_media[{i}]"] = json.dumps({"media_fbid": photo_id})
    return request_json(_url(f"{config.get('FB_PAGE_ID')}/feed"),
                        urlencode(fields).encode(),
                        {"Authorization": f"Bearer {config.get('FB_PAGE_TOKEN')}"})


def publish_reel(video, description):
    """Đăng Reels lên Page: khởi tạo, tải video lên rupload, rồi công bố. Trả về {"id": video_id, ...}."""
    page, token = config.get("FB_PAGE_ID"), config.get("FB_PAGE_TOKEN")
    auth = {"Authorization": f"Bearer {token}"}
    start = request_json(_url(f"{page}/video_reels"), urlencode({"upload_phase": "start"}).encode(), auth)
    video_id = start["video_id"]
    upload_url = start.get("upload_url") or \
        f"https://rupload.facebook.com/video-upload/{config.get('FB_GRAPH_VERSION', 'v26.0')}/{video_id}"
    uploaded = request_json(upload_url, video, {"Authorization": f"OAuth {token}", "offset": "0",
                                                "file_size": str(len(video)),
                                                "Content-Type": "application/octet-stream"}, timeout=600)
    if not uploaded.get("success", True):
        raise RuntimeError("Facebook không nhận video. Hãy thử lại.")
    done = request_json(_url(f"{page}/video_reels"), urlencode({
        "upload_phase": "finish", "video_id": video_id, "video_state": "PUBLISHED",
        "description": description}).encode(), auth)
    return {"id": video_id, **{k: v for k, v in done.items() if k != "id"}}


# ---------- Dùng cho agent chăm sóc khách hàng ----------
def _get(path, **params):
    query = urlencode(params)
    return request_json(_url(f"{path}?{query}"),
                        headers={"Authorization": f"Bearer {config.get('FB_PAGE_TOKEN')}"}, timeout=30)


def _post(path, fields):
    return request_json(_url(path), urlencode(fields).encode(),
                        {"Authorization": f"Bearer {config.get('FB_PAGE_TOKEN')}"}, timeout=30)


def recent_posts(limit=10):
    return _get(f"{config.get('FB_PAGE_ID')}/published_posts",
                fields="id,message,created_time,permalink_url", limit=limit).get("data", [])


def post_stats(limit=30):
    """Bài đã đăng kèm tổng cảm xúc, bình luận, chia sẻ (không cần quyền read_insights)."""
    return _get(f"{config.get('FB_PAGE_ID')}/published_posts",
                fields="id,message,created_time,permalink_url,shares,"
                       "reactions.summary(total_count).limit(0),comments.summary(total_count).limit(0)",
                limit=limit).get("data", [])


def post_comments(post_id, limit=50):
    """Bình luận mới nhất của một bài, kể cả trả lời trong luồng."""
    return _get(f"{post_id}/comments", fields="id,from,message,created_time,can_reply_privately",
                filter="stream", order="reverse_chronological", limit=limit).get("data", [])


def reply_comment(comment_id, message):
    """Trả lời công khai dưới bình luận."""
    return _post(f"{comment_id}/comments", {"message": message})


def private_reply(comment_id, message):
    """Nhắn riêng cho người bình luận (mỗi bình luận 1 lần, trong 7 ngày). Cần pages_messaging."""
    return _post(f"{config.get('FB_PAGE_ID')}/messages", {
        "recipient": json.dumps({"comment_id": comment_id}),
        "message": json.dumps({"text": message})})


def conversations(limit=20):
    """Hội thoại Messenger gần nhất, kèm 10 tin cuối. Cần pages_messaging."""
    return _get(f"{config.get('FB_PAGE_ID')}/conversations", platform="messenger", limit=limit,
                fields="id,updated_time,participants,messages.limit(10){id,from,message,created_time}"
                ).get("data", [])


def send_message(psid, message):
    """Trả lời tin nhắn của khách, chỉ trong 24 giờ kể từ tin cuối của khách."""
    return _post(f"{config.get('FB_PAGE_ID')}/messages", {
        "recipient": json.dumps({"id": psid}), "messaging_type": "RESPONSE",
        "message": json.dumps({"text": message})})
