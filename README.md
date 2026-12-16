# Auto Post Agent

Bài tham khảo → brief (chủ đề, văn phong) → bài viết mới + ảnh mới → bạn duyệt → đăng lên Page.

Ảnh của bài nguồn không được tải về hay chỉnh sửa. Ảnh được tạo mới từ mô tả của bài viết mới.

## Cài đặt

1. Cài Python 3.10 trở lên từ python.org, chọn "Add to PATH". Nếu dùng Python trong `runtime/` thì bỏ qua bước này.
   Chức năng PDF cần thêm: `python -m pip install -r requirements.txt`.
2. Chạy `copy .env.example .env` rồi điền:
   - `GEMINI_API_KEY`: lấy tại Google AI Studio.
   - `FB_PAGE_ID`, `FB_PAGE_TOKEN`: Page token có quyền `pages_manage_posts`, `pages_read_engagement`.
   - `BRAND_INFO`: thông tin thật về thương hiệu, viết trên một dòng.

## Sử dụng

```
python -m autopost draft --page TEN_PAGE --count 3
python -m autopost draft --file bai_tham_khao.txt --images 6
python -m autopost publish 20261216-213000-123456
```

Bản nháp nằm ở `data/drafts/`. Có thể sửa `message.txt` trước khi đăng.

Mỗi bài có 4 ảnh, đổi bằng `--images` (1-10). Khi đăng, module lấy mọi ảnh JPG/PNG trong thư mục
bản nháp theo thứ tự tên, nên có thể thêm, thay hoặc xóa ảnh. Nếu dùng ảnh công trình thật,
hãy xóa dòng "(Hình ảnh minh họa ý tưởng)" trong `message.txt`.

`--page` dùng Graph API. Page bạn không quản lý cần quyền Page Public Content Access
do Meta duyệt. Khi chưa có quyền, hãy dán nội dung vào file và dùng `--file`.

## Test

`python -m unittest`

## Giao diện web

Nhấp đúp `start_web.bat`, rồi mở http://localhost:8000. Lần đầu, hãy mở trên chính máy này để
tạo quản trị viên, sau đó thêm thành viên ở mục "Thành viên".

Để máy khác trong mạng nội bộ truy cập: `start_web.bat --host 0.0.0.0`, rồi mở
`http://<IP-máy-chủ>:8000`. Kết nối này không mã hóa, không mở cổng này ra Internet.

- Người viết bài: tạo bài, sửa và đổi góc ảnh trong bài của mình.
- Quản trị viên: sửa mọi bài, duyệt đăng, quản lý thành viên.

Phong cách ảnh và văn phong nằm ở `STYLES`, góc nhìn ở `ANGLES` trong `autopost/studio.py`.
Tài khoản và bài viết nằm trong `data/`, nên sao lưu thư mục này.
