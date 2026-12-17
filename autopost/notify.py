"""Gửi email thông báo qua Gmail (SMTP), ví dụ khi có khách tiềm năng mới nhắn tin.

Cần trong .env: SMTP_USER (địa chỉ Gmail gửi đi) và SMTP_APP_PASSWORD (Mật khẩu ứng dụng 16 ký tự
của Google, không phải mật khẩu đăng nhập Gmail). Có thể đổi máy chủ bằng SMTP_HOST, SMTP_PORT.
"""
import os
import smtplib
import ssl
import threading
from email.message import EmailMessage
from email.utils import formataddr


def ready():
    return bool(os.environ.get("SMTP_USER") and os.environ.get("SMTP_APP_PASSWORD"))


def send(to, subject, text):
    """Gửi ngay; lỗi thì ném RuntimeError với lời giải thích dễ hiểu."""
    if not ready():
        raise RuntimeError("Chưa cấu hình SMTP_USER và SMTP_APP_PASSWORD trong file .env.")
    user = os.environ["SMTP_USER"]
    message = EmailMessage()
    message["From"] = formataddr(("KHOIARC Studio", user))
    message["To"] = to
    message["Subject"] = subject
    message.set_content(text)
    host = os.environ.get("SMTP_HOST", "smtp.gmail.com")
    port = int(os.environ.get("SMTP_PORT", "465"))
    try:
        with smtplib.SMTP_SSL(host, port, context=ssl.create_default_context(), timeout=30) as smtp:
            smtp.login(user, os.environ["SMTP_APP_PASSWORD"].replace(" ", ""))
            smtp.send_message(message)
    except smtplib.SMTPAuthenticationError:
        raise RuntimeError("Gmail từ chối đăng nhập. Kiểm tra SMTP_USER và Mật khẩu ứng dụng "
                           "(cần bật Xác minh 2 bước để tạo Mật khẩu ứng dụng).") from None
    except (smtplib.SMTPException, OSError) as e:
        raise RuntimeError(f"Không gửi được email: {e}") from None


def send_later(to, subject, text, on_error=None):
    """Gửi ở luồng nền để không làm chậm agent."""
    def run():
        try:
            send(to, subject, text)
        except RuntimeError as e:
            if on_error:
                on_error(str(e))
    threading.Thread(target=run, daemon=True, name="email").start()
