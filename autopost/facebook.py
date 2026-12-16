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


def publish_post(message, photo_ids):
    """Đăng một bài công khai gồm các ảnh đã tải lên."""
    fields = {"message": message}
    for i, photo_id in enumerate(photo_ids):
        fields[f"attached_media[{i}]"] = json.dumps({"media_fbid": photo_id})
    return request_json(_url(f"{config.get('FB_PAGE_ID')}/feed"),
                        urlencode(fields).encode(),
                        {"Authorization": f"Bearer {config.get('FB_PAGE_TOKEN')}"})
