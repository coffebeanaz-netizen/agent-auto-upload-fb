# Báo cáo dự án Auto Post Agent

Cập nhật: 17/12/2026. Dành cho phiên làm việc sau: đọc file này trước, rồi đọc [README](../README.md). Nhật ký thay đổi: [NHAT_KY_17-12-2026.md](NHAT_KY_17-12-2026.md).

## 1. Tóm tắt

Công cụ nội bộ tạo bài viết và ảnh bằng Gemini, cho quản trị viên duyệt, rồi đăng lên Page Facebook
**KHÓI Architects**. Tên trên giao diện: **KHOIARC Studio** (logo gốc `logo.jpg`, bản cho web trong `autopost/static/`). Người dùng dự kiến: 10-20 người. Người dùng trao đổi bằng tiếng Việt.

**Tình trạng:** các chức năng ở mục 2 đã chạy được. 19/19 test đạt (17/12/2026).

## 2. Chức năng đã có

| Chức năng | Ghi chú |
|---|---|
| Tạo bài và ảnh mới | 6 phong cách, mỗi phong cách gồm kiểu ảnh và văn phong; 7 góc nhìn; 7 loại không gian; 1-10 ảnh |
| Từ bài tham khảo | Dán link website (tự lấy chữ và ảnh) hoặc dán chữ và tải ảnh chụp màn hình. AI học giọng văn và phong cách thiết kế (màu, vật liệu, ánh sáng), viết bài mới. Nano Banana nhận tối đa 4 ảnh mẫu làm tham khảo phong cách, được dặn tạo bố cục và thiết kế khác. Link Facebook/Instagram bị từ chối |
| Tìm bài tham khảo | Trong tab "Từ bài tham khảo". **Tìm trên web**: Gemini + Google Search (`gemini.search`, tool `google_search`; link trả về là link chuyển hướng `vertexaisearch`, được mở để lấy link thật), hiện tối đa 8 trang, mỗi trang 4 ảnh, chọn một trang để học phong cách. **Tìm ảnh được phép dùng**: Openverse (CC0, CC BY, CC BY-SA; khách không đăng ký tối đa 20 kết quả/lần), giữ nguyên ảnh, cuối bài chỉ một dòng "Ảnh minh họa: tác giả (CC BY …)" cho ảnh CC BY (bắt buộc theo giấy phép; ảnh CC0 không ghi), sửa nhẹ bằng Đổi màu/Đổi góc |
| Từ ảnh trong PDF | Tách ảnh từ PDF của người dùng, chọn 1-10 ảnh, AI xem ảnh và viết bài |
| Đổi góc nhìn | Tạo thêm ảnh từ một ảnh trong bản nháp, giữ ảnh cũ |
| Đổi màu, vật liệu | Như trên, chọn phần cần đổi (tường, sàn, ghế...) và nhập màu hoặc vật liệu |
| Duyệt và đăng | Chỉ quản trị viên, có hộp xác nhận |
| Thành viên | Vai trò `admin` và `editor`; editor chỉ sửa bài của mình |
| Dòng lệnh | `draft`, `publish`, `web` |

## 3. Chạy dự án

```powershell
cd d:\Agent-auto-upload-fb
.\start_web.bat                          # chỉ máy này, http://localhost:8000
.\start_web.bat --host 0.0.0.0           # cho cả mạng nội bộ
runtime\python\python.exe -m unittest    # chạy test
```

- Dự án dùng Python 3.12.8 portable (bản embeddable của python.org) trong `runtime/python/`, kèm `pypdfium2` và
  `pillow` (chỉ cần cho chức năng PDF). Phần còn lại chỉ dùng thư viện chuẩn.
- Máy **có** một bản Python khác cài ở `C:\Users\PC\AppData\Local\Programs\Python\Python312`. File
  `runtime/python/python312._pth` buộc bản portable chỉ dùng thư viện của chính nó và thêm thư mục dự án vào
  đường dẫn. **Không được xóa file này** (xem mục 9).
- `runtime/` không còn nằm trong git. Khi chuyển sang máy khác, phải chép nguyên thư mục `runtime/`, hoặc tải
  lại bản embeddable 3.12.8, thêm `Lib/site-packages` (pypdfium2, pillow) và file `_pth` nói trên.
- Phải khởi động lại trang sau khi sửa code Python hoặc `.env`. Mọi người sẽ phải đăng nhập lại, và
  yêu cầu đang tạo dở bị mất.
- Lúc viết báo cáo, trang web **đang tắt**.

## 4. Cấu trúc code

| File | Vai trò |
|---|---|
| `autopost/config.py` | Đọc `.env`, đường dẫn bản nháp |
| `autopost/http.py` | Gọi API, trả JSON |
| `autopost/gemini.py` | Sinh chữ và ảnh; tự thử lại khi gặp lỗi 503 |
| `autopost/facebook.py` | Đọc bài, tải ảnh, đăng bài qua Graph API |
| `autopost/pipeline.py` | Tạo, lưu và đăng bản nháp; kiểm tra trùng câu chữ |
| `autopost/studio.py` | Phong cách, góc nhìn, prompt và nghiệp vụ của web |
| `autopost/pdf.py` | Tách ảnh từ PDF; thư mục tạm `data/uploads/` dùng chung cho ảnh mẫu |
| `autopost/scrape.py` | Đọc chữ và ảnh từ link website công khai; chặn địa chỉ mạng nội bộ và Facebook |
| `autopost/auth.py` | Tài khoản, phiên đăng nhập |
| `autopost/web.py` | Máy chủ HTTP, API, hàng đợi (3 yêu cầu Gemini cùng lúc, mỗi người tối đa 2) |
| `autopost/static/` | Giao diện HTML, CSS, JavaScript thuần |
| `tests/` | Test giả lập, không gọi API thật |

Thêm hoặc sửa phong cách, góc nhìn, không gian: sửa `STYLES`, `ANGLES`, `SPACES`, `ITEMS` ở đầu
`autopost/studio.py`. Giao diện tự cập nhật theo.

### Dữ liệu

- `data/drafts/<ngày-giờ>/`: `message.txt`, các ảnh, `meta.json`.
- `data/users.json`: tài khoản, mật khẩu đã băm.
- `data/uploads/`: ảnh tách từ PDF, tự dọn sau 24 giờ (khi có lần tải lên mới).
- Trạng thái bài: `draft` (chờ duyệt) → `publishing` → `published`. Bài kẹt ở `publishing` nghĩa là lỗi giữa
  chừng: phải xem Page trước, rồi mới bấm "Đưa về chờ duyệt".

## 5. Cấu hình `.env`

Không ghi giá trị bí mật vào tài liệu hay khung chat.

| Biến | Tình trạng | Ghi chú |
|---|---|---|
| `GEMINI_API_KEY` | Đã có | Tài khoản đã bật thanh toán (gói miễn phí không tạo được ảnh) |
| `GEMINI_TEXT_MODEL` | `gemini-3.8-flash` | |
| `GEMINI_IMAGE_MODEL` | `gemini-nano-banana-3` | |
| `FB_GRAPH_VERSION` | `v26.0` | |
| `FB_PAGE_ID` | Đã có | KHÓI Architects. Số trong link `profile.php?id=` không dùng được với API |
| `FB_PAGE_TOKEN` | Đã có | Token Page, không hết hạn; quyền truy cập dữ liệu đến khoảng 16/03/2027 |
| `FB_READ_TOKEN` | Trống | Không bắt buộc |
| `BRAND_INFO` | Đã có | Dịch vụ, khu vực, phong cách, liên hệ |
| `PRICE_INFO` | `Giá thiết kế: 100.000đ/m²` | Chèn nguyên văn vào mọi bài tạo từ web |

File mẫu `.env.example` đã bị xóa khỏi thư mục, nhưng README vẫn nhắc đến.

Link website (`chatgpt.site`) nằm trong `BRAND_INFO`. Ngày 17/12 đã xóa một dòng lạc lặp lại link này ở cuối `.env`.

## 6. Quy tắc cần giữ

- **Chỉ đăng khi người dùng xác nhận.** Hệ thống chỉ đăng đúng phiên bản mà người duyệt đã xem.
- **Không tự đăng lại khi lỗi**, để tránh bài bị trùng.
- Ảnh mẫu của bên khác chỉ làm tham khảo phong cách (prompt `STYLE_REF_RULES` trong `studio.py`). Không đổi thành "vẽ lại giống ảnh gốc". Người dùng phải tick xác nhận trước khi gửi ảnh mẫu.
- Chỉ ảnh có giấy phép cho phép dùng thương mại và chỉnh sửa (chế độ "Tìm ảnh được phép dùng") mới được giữ nguyên hoặc sửa nhẹ rồi đăng, và bài phải ghi nguồn, không nói như công trình của KHÓI. Ảnh từ "Tìm trên web" chỉ để học phong cách.
- **Không lấy ảnh hay bài của bên khác để sửa nhẹ rồi đăng lại.** Người dùng từng yêu cầu dán link bài của
  đối thủ để làm việc này; yêu cầu đã bị từ chối và được thay bằng tab "Từ bài tham khảo" (chỉ học văn phong)
  và tab PDF (ảnh của chính người dùng).
- Ảnh AI, phối cảnh 3D và ảnh đã chỉnh bằng AI đều có dòng ghi chú trong bài.
- AI không được bịa giá, số liệu, ưu đãi, vật liệu hay công trình đã hoàn thành.
- Mỗi lần tìm trên web tốn phí Gemini và lượt Google Search (5.000 lượt miễn phí/tháng, sau đó khoảng 14 USD/1.000 lượt). Mỗi lần tạo hoặc đổi ảnh đều tốn phí. Test tự động không tốn phí.

## 7. Bài viết hiện có

| Bản nháp | Trạng thái | Ghi chú |
|---|---|---|
| `20261216-222750-013927` | Chờ duyệt | Bài thử đầu tiên, ảnh kiểu châu Âu, có thể xóa |
| `20261216-223006-567143` | Đã đăng | 4 ảnh, đăng bằng lệnh, đã đọc lại để xác nhận |
| `20261216-230126-984886` | Đã đăng | 5 ảnh, phong cách tân cổ điển, quản trị viên đăng từ web |
| `20261216-230658-160402` | Chờ duyệt | 1 ảnh, phong cách hiện đại |
| `20261216-235928-004309` | Đã đăng | 8 ảnh, phong cách luxury |

## 8. Việc còn lại

**Cần người dùng trả lời**
1. Giá 100.000đ/m² áp dụng cho kiến trúc, nội thất hay cả hai? Đã gồm VAT chưa?
2. 10-20 người dùng chung mạng văn phòng hay truy cập từ xa? Từ xa thì cần máy chủ có HTTPS.

**Cần kiểm tra**
- Thử với PDF thật của KHÓI (mới thử với PDF mẫu 4 trang). Ảnh có thể bị cắt mảnh hoặc lệch màu.
- Nhờ người ngoài xem các bài đã đăng. Nếu họ không thấy, chuyển app Meta từ Development sang Live.
- Link website trong bài trông như địa chỉ tạm; cần mở thử ở cửa sổ ẩn danh.
- Chưa thử nhiều người dùng cùng lúc. Hiện chỉ có 1 tài khoản quản trị.

**Nên làm**
- **Khẩn:** repo GitHub `coffebeanaz-netizen/agent-auto-upload-fb` đang **Public**. Hai commit đầu đã đưa
  `data/` (gồm `users.json` chứa mật khẩu đã băm, bài nháp, ảnh) và `runtime/` lên. Ngày 17/12 đã sửa
  `.gitignore` (loại `.env`, `data/`, `runtime/`, `__pycache__/`) và gỡ các file này khỏi git, nhưng **lịch sử
  cũ vẫn còn trên GitHub**. Cần chuyển repo sang Private, rồi xóa khỏi lịch sử (viết lại lịch sử và force
  push) hoặc tạo repo mới. Nên đổi mật khẩu các tài khoản trong web. `.env` chưa từng bị commit.
- Sao lưu riêng `data/`, `.env` và `runtime/`, vì git không lưu các mục này.
- Thay token Facebook bằng token từ app chỉ có quyền quản lý Trang. Token hiện tại kèm quyền quảng cáo,
  WhatsApp và tin nhắn.
- Tạo lại `.env.example` hoặc sửa README cho khớp.

**Ý tưởng đã đề xuất, chưa làm**
- Tải thẳng ảnh JPG/PNG lên, không cần qua PDF.
- Làm mới bài cũ của chính Page KHÓI bằng link bài.
- Thêm ô chọn màu chủ đạo, vật liệu, kiểu bàn ghế, ánh sáng, loại nhà khi tạo ảnh.

## 9. Lưu ý kỹ thuật

- Gemini dùng Interactions API (`/v1beta/interactions`), không phải `generateContent`.
- Đọc bài của Page không quản lý cần quyền Page Public Content Access do Meta duyệt; app hiện chưa có.
- Đăng nhiều ảnh: tải từng ảnh với `published=false`, rồi đăng lên `/feed` kèm `attached_media`.
- Tên ảnh quyết định thứ tự đăng. Ảnh biến thể có dạng `image-01_1.jpg`, đứng ngay sau ảnh gốc.
- **Lỗi Python crash (đã sửa 17/12):** `import ctypes` làm Python crash (access violation), nên `tests.test_web`
  và chức năng PDF hỏng. Nguyên nhân: thiếu `python312._pth`, nên Python đọc registry và thêm `Lib`, `DLLs`
  của bản Python cài trên máy, rồi nạp nhầm `_ctypes.pyd`. Các file trong `runtime/` giống hệt bản chính thức,
  nên tải lại Python không giải quyết được. Đã sửa bằng cách thêm file `_pth`.
- Nếu PowerShell báo không tìm thấy `git`, mở lại IDE. Git nằm ở `C:\Program Files\Git\cmd`.
