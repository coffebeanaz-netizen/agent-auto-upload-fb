import argparse
import sys
from pathlib import Path

from . import config, facebook, pipeline


def main():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="autopost")
    commands = parser.add_subparsers(dest="command", required=True)
    draft = commands.add_parser("draft", help="tạo bản nháp từ bài tham khảo")
    source = draft.add_mutually_exclusive_group(required=True)
    source.add_argument("--page", help="ID/username của Page nguồn")
    source.add_argument("--file", help="file .txt chứa bài tham khảo")
    draft.add_argument("--count", type=int, default=1, help="số bài (với --page)")
    draft.add_argument("--images", type=int, default=4, help="số ảnh mỗi bài, 1-10")
    publish = commands.add_parser("publish", help="đăng bản nháp đã duyệt")
    publish.add_argument("name", help="tên thư mục trong data/drafts")
    web = commands.add_parser("web", help="mở giao diện web")
    web.add_argument("--host", default="127.0.0.1", help="0.0.0.0 để máy khác trong mạng truy cập")
    web.add_argument("--port", type=int, default=8000)
    adduser = commands.add_parser("adduser", help="tạo tài khoản hoặc đặt lại mật khẩu (dùng trên server)")
    adduser.add_argument("name")
    adduser.add_argument("--role", choices=("admin", "editor"), default="admin")
    args = parser.parse_args()
    config.load_env()
    try:
        if args.command == "web":
            from .web import serve
            serve(args.host, args.port)
            return
        if args.command == "adduser":
            import getpass
            from . import auth
            password = getpass.getpass("Mật khẩu (ít nhất 8 ký tự): ")
            if password != getpass.getpass("Nhập lại mật khẩu: "):
                sys.exit("Hai lần nhập không khớp.")
            auth.save_user(args.name.lower(), password, args.role)
            print(f"Đã lưu tài khoản {args.name.lower()} ({args.role}).")
            return
        if args.command == "publish":
            print("Đã đăng:", pipeline.publish_draft(args.name))
            return
        if args.file:
            posts = [{"message": Path(args.file).read_text(encoding="utf-8-sig")}]
        else:
            posts = facebook.fetch_posts(args.page, max(args.count, 10))[:args.count]
        if not posts:
            raise RuntimeError("Không có bài nào có nội dung chữ.")
        for post in posts:
            folder = pipeline.create_draft(post["message"], post.get("permalink_url", ""),
                                           args.images)
            print("Bản nháp:", folder)
    except (RuntimeError, OSError, ValueError) as e:
        sys.exit(f"Lỗi: {e}")


if __name__ == "__main__":
    main()
