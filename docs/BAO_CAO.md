# Báo cáo dự án Auto Post Agent

Cập nhật: 17/12/2026. Dành cho phiên làm việc sau: đọc file này trước, rồi đọc [README](../README.md). Nhật ký thay đổi: [NHAT_KY_17-12-2026.md](NHAT_KY_17-12-2026.md).

## 1. Tóm tắt

Công cụ nội bộ tạo bài viết và ảnh bằng Gemini, cho quản trị viên duyệt, rồi đăng lên Page Facebook
**KHÓI Architects**. Tên trên giao diện: **KHOIARC Studio** (logo gốc `logo.jpg`, bản cho web trong `autopost/static/`). Người dùng dự kiến: 10-20 người. Người dùng trao đổi bằng tiếng Việt.

**Tình trạng:** các chức năng ở mục 2 đã chạy được. 34/34 test đạt (17/12/2026).

## 2. Chức năng đã có

| Chức năng | Ghi chú |
|---|---|
| Tạo bài và ảnh mới | 6 phong cách, mỗi phong cách gồm kiểu ảnh và văn phong; 7 góc nhìn; 7 loại không gian; 1-10 ảnh |
| Từ bài tham khảo | Dán link website (tự lấy chữ và ảnh) hoặc dán chữ và tải ảnh chụp màn hình. AI học giọng văn và phong cách thiết kế (màu, vật liệu, ánh sáng), viết bài mới. Nano Banana nhận tối đa 4 ảnh mẫu làm tham khảo phong cách, được dặn tạo bố cục và thiết kế khác. Link Facebook/Instagram bị từ chối |
| Tìm bài tham khảo | Trong tab "Từ bài tham khảo". **Tìm trên web**: Gemini + Google Search (`gemini.search`, tool `google_search`; link trả về là link chuyển hướng `vertexaisearch`, được mở để lấy link thật), hiện tối đa 8 trang, mỗi trang 4 ảnh, chọn một trang để học phong cách. **Tìm ảnh được phép dùng**: Openverse (CC0, CC BY, CC BY-SA; khách không đăng ký tối đa 20 kết quả/lần), giữ nguyên ảnh, cuối bài chỉ một dòng "Ảnh minh họa: tác giả (CC BY …)" cho ảnh CC BY (bắt buộc theo giấy phép; ảnh CC0 không ghi), sửa nhẹ bằng Đổi màu/Đổi góc |
| Từ ảnh trong PDF | Tách ảnh từ PDF của người dùng, chọn 1-10 ảnh, AI xem ảnh và viết bài |
| Đổi góc nhìn | Tạo thêm ảnh từ một ảnh trong bản nháp, giữ ảnh cũ |
| Đổi màu, vật liệu | Như trên, chọn phần cần đổi (tường, sàn, ghế...) và nhập màu hoặc vật liệu |
| Duyệt và đăng | Chỉ quản trị viên, có hộp xác nhận. Chọn **Đăng ngay** hoặc **Hẹn giờ** (10 phút đến 30 ngày; dùng `scheduled_publish_time` của Facebook nên máy tắt vẫn đăng; trạng thái "Đã hẹn giờ"). Muốn hủy hoặc đổi giờ bài đã hẹn: vào Meta Business Suite |
| Lịch nội dung | `planner.py`, bảng `calendar`. AI lên lịch 1-4 tuần, 1-7 bài/tuần theo 4 nhóm (công trình 40%, kiến thức 30%, hậu trường 20%, ưu đãi 10%), tránh trùng ý bài cũ. Mỗi ô có nút "Tạo bài" (bài vào Chờ duyệt, gắn với ô), sửa ngày/tiêu đề; chỉ admin xóa |
| Khung thương hiệu | `brand.py`, Pillow, không tốn phí AI. Thêm ảnh 1080x1350 (4:5) có logo, dải tiêu đề và tên KHÓI Architects; tự bỏ emoji. Font Segoe UI trên Windows, DejaVu trên Linux |
| Bộ ảnh nhất quán | Ô chọn trong "Tạo bài và ảnh mới" (bật sẵn). Ảnh đầu tạo bình thường, các ảnh sau gửi kèm ảnh đầu cho Nano Banana với lệnh giữ nguyên kiến trúc, vật liệu, đồ đạc, chỉ đổi góc máy (`pipeline.CHAIN_RULES`) |
| Trước – sau | Tab mới trong Tạo bài viết. Tải ảnh hiện trạng (phải xác nhận có quyền dùng), chọn phong cách và không gian. AI dựng phương án giữ khung phòng và góc chụp (1 ảnh), viết bài phân tích, ghép ảnh so sánh 4:5 (`brand.compare`). Bài có 3 ảnh: so sánh, sau, trước; cuối bài ghi ảnh sau là phối cảnh ý tưởng |
| Ảnh bìa | Nút trên mỗi ảnh của bản nháp: ảnh 4:5 tiêu đề lớn và dòng phụ (`brand.cover`), tên `00-bia.jpg` nên luôn đứng đầu bài. Không tốn phí |
| Mẫu bài | `content.TEMPLATES`: Tự do, Kiến thức, Sai lầm thường gặp, Ngân sách (chỉ dùng đúng bảng giá), Hỏi đáp từ khách (lấy 12 câu khách hỏi gần nhất trong bảng `leads`), Checklist, Câu chuyện. Chọn trong "Tạo bài và ảnh mới" |
| Chấm điểm bài | Nút "Chấm điểm bài" trong bản nháp (`content.review`): điểm 0-100, đạt/chưa đạt từng tiêu chí (mở đầu, hữu ích, dễ đọc, kêu gọi, hashtag, bịa thông tin/giá sai), 3 câu mở đầu thay thế (bấm để thay dòng đầu), tối đa 3 gợi ý sửa. Không tự lưu |
| Chuỗi bài | Tab "Chuỗi bài": 2-5 phần về cùng một công trình, AI chia theo không gian; ảnh đầu của phần 1 làm mẫu cho mọi ảnh sau (`pipeline.save_draft(seed=...)`); bài ghi "Phần i/N", bản nháp hiện tên chuỗi |
| Hiệu quả bài viết | Mục riêng cho admin (`content.refresh_insights`, `data/insights.json`). Đọc cảm xúc, bình luận, chia sẻ của 30 bài gần nhất (`facebook.post_stats`, không cần quyền insights), điểm = cảm xúc + 3×bình luận + 5×chia sẻ; Gemini rút bài học và giờ đăng hiệu quả. Bài học tự chèn vào prompt viết bài và chấm điểm |
| Bộ nhận diện thương hiệu | Mục "Bộ nhận diện" (admin), `brandkit.py`, `data/brandkit.json`: tự xưng, gọi khách, giọng văn, cụm nên dùng, từ cấm, chữ ký cuối bài, hashtag luôn có, màu nhấn. Chèn vào mọi prompt viết bài; `pipeline.write_draft` tự gắn chữ ký và hashtag; chấm điểm phát hiện từ cấm bằng máy (giới hạn điểm 60); màu nhấn dùng cho khung, bìa, video |
| Một ý tưởng, nhiều kênh | Nút "Chuyển thể" trong bản nháp (`content.repurpose`, lưu `channels.json` trong thư mục bài): chú thích Instagram, kịch bản video ngắn theo cảnh, bài website SEO (tiêu đề, mô tả, đường dẫn, thân bài Markdown), tin nhắn Zalo. Có nút sao chép; dán tay sang từng kênh |
| Nối bài viết với agent | Đăng bài xong, nếu agent đang bật thì lập lại chỉ mục kho kiến thức (bài mới của Page vào RAG). Trong Lịch nội dung, "Khách đang hỏi gì?" gom tin nhắn/bình luận 14 ngày qua (nhật ký agent + bảng `leads`) thành tối đa 5 chủ đề có số khách hỏi, bấm "Thêm vào lịch" |
| Video Reels | **Module riêng** trên thanh bên. Trang chính có hai lối vào: "Tạo từ bài viết" (chọn bài trên lưới có ảnh, bật/tắt từng ảnh, tối đa 10) và "Tạo từ ảnh có sẵn" (kéo thả, đổi thứ tự, bỏ ảnh, mô tả công trình); thanh 3 bước Nguồn → Kịch bản → Dựng và đăng; danh sách video dạng thẻ 9:16 lọc theo Kịch bản / Đã dựng / Đã đăng (`reels.py`, `video.py`, dữ liệu `data/reels/<id>/`). Nguồn: một bài viết (lấy ảnh và nội dung) hoặc ảnh tải lên (xác nhận quyền dùng). Gemini xem ảnh, viết kịch bản 4-7 cảnh (cảnh móc, mỗi cảnh một ý, cảnh kêu gọi), mỗi cảnh: ảnh, tiêu đề trên màn hình, lời đọc; sửa, thêm, xóa, đổi thứ tự cảnh. Giọng nữ Gemini TTS (`gemini.speak`, `gemini-3.8-flash-tts`; Kore, Aoede, Leda, Despina; nút nghe thử, mẫu lưu sẵn), đọc song song từng cảnh, lưu theo mã băm nên chỉ đọc lại cảnh đổi lời. Mỗi cảnh dài đúng bằng lời đọc; khung hình: nền ảnh mờ, ảnh zoom chậm, số cảnh, tiêu đề trong hộp màu nhấn, phụ đề chạy theo lời (cụm tối đa 6 từ), thanh tiến độ, logo, cảnh cuối có chữ ký. Nhạc nền 12% dưới giọng. Admin đăng Reels (`/{page}/video_reels`). Thử thật: bài 6 ảnh → 6 cảnh, 38,9 giây, khoảng 1 phút để đọc và dựng. Lưu ý: model đọc giọng không nhận câu dặn phong cách (gộp vào lời thì bị đọc thành tiếng, chỉ dẫn hệ thống bị từ chối) |
| Video toàn cảnh | Lối tạo thứ ba trong Video Reels (`tour.py`, `video_ai.py`). Từ 1-4 ảnh ngôi nhà, Gemini lên lộ trình 5-9 cảnh (toàn cảnh → góc chéo → lối vào → các phòng → hoàng hôn), mỗi cảnh: không gian, mô tả khung hình (tiếng Anh), ảnh gốc tham chiếu, chuyển động camera (đẩy vào, kéo ra, lia trái/phải, nâng máy, vòng trái/phải), tiêu đề, lời dẫn. Nano Banana dựng ảnh từng cảnh: mỗi cảnh được đánh dấu `visible` (ảnh gốc đã thấy không gian này) hay không. Cảnh đã thấy dùng lệnh "chụp lại đúng công trình, chỉ đổi góc máy" và dựng song song; cảnh không có trong ảnh gốc dựng lần lượt với lệnh thiết kế khớp ngôi nhà. Mỗi cảnh gửi tối đa 4 ảnh mẫu (ảnh gốc của cảnh, các ảnh gốc khác, 2 cảnh thiết kế thêm gần nhất). Bản mô tả thiết kế 80-140 từ chỉ dựa trên ảnh. Cảnh lỗi để trống và báo lại; nút tạo lại từng cảnh. Bộ dựng vẽ từng khung hình bằng Pillow (khung cắt toạ độ thực, ease in-out), hòa cảnh 0,7 giây, lớp chữ kiểu phim tài liệu (nhãn không gian, tiêu đề, phụ đề vàng nhạt, thanh tiến độ), giọng đọc và nhạc. Cảnh chọn "Video AI" lấy đoạn Veo (image-to-video 9:16, 8 giây, kéo giãn vừa lời đọc, lưu theo mã băm); bật bằng `VIDEO_AI_MODEL` trong `.env` — tài khoản hiện chưa có quyền Veo nên phần này mới kiểm thử giả lập. Thử thật: 2 ảnh gốc → 6 cảnh, 37,6 giây, khoảng 2 phút 20 giây (lên lộ trình, 6 ảnh, 6 giọng, dựng); các cảnh giữ đúng một ngôi nhà |
| Chăm sóc khách hàng (agent) | Chỉ admin. Kiểm tra tin nhắn Messenger mỗi 10 giây, bình luận trên 10 bài mới nhất mỗi 60 giây; Facebook báo vượt giới hạn API thì nghỉ 5 phút. Tự phân loại (giá, tư vấn, khen, phàn nàn, spam), tra kho kiến thức (RAG, BM25), trả lời công khai + nhắn riêng người bình luận + trả lời Messenger. Ghi khách tiềm năng (tên, nhu cầu, SĐT), nhật ký, nút bật/tắt. Tab riêng "Huấn luyện và kiểm thử agent" chứa kho kiến thức và ô "Hỏi thử". **Tắt mặc định** Báo Gmail (`notify.py`, SMTP Gmail, gửi ở luồng nền) khi có khách Messenger mới (không phải spam) hoặc khách vừa để lại SĐT; bật, nhập email nhận và "Gửi thử" trong tab Hoạt động |
| Thành viên | Vai trò `admin` và `editor`; editor chỉ sửa bài của mình. Hồ sơ (họ tên, điện thoại, email, chức vụ, ngày vào làm), trạng thái (Đang làm / Tạm khóa / Đã nghỉ: khóa thì đăng xuất ngay), lịch sử đăng nhập (200 lần gần nhất), thống kê bài đã tạo / đã đăng / đã duyệt |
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

### Đưa lên mạng
Đang dùng cách: máy văn phòng + Cloudflare Tunnel. Hướng dẫn chi tiết ở [TRIEN_KHAI.md](TRIEN_KHAI.md).
- Script: `run_forever.bat` (chạy liên tục, đặt trong Task Scheduler), `tunnel_quick.bat` (thử nhanh), `backup_data.bat` (sao lưu vào `backups/`).
- Server nhận biết proxy: người truy cập qua tunnel không tạo được admin đầu tiên; khóa đăng nhập theo IP thật; cookie `Secure` khi dùng HTTPS.
- Tạo tài khoản từ dòng lệnh: `python -m autopost adduser <tên> --role admin`.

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
| `autopost/agent.py` | Agent chăm sóc khách: vòng kiểm tra, prompt tư vấn, giới hạn, khách tiềm năng, nhật ký |
| `autopost/knowledge.py` | Kho kiến thức: đọc .txt/.md/.pdf/.docx, thông tin thương hiệu, bài đã đăng; tìm bằng BM25 |
| `autopost/auth.py` | Tài khoản, phiên đăng nhập |
| `autopost/web.py` | Máy chủ HTTP, API, hàng đợi (3 yêu cầu Gemini cùng lúc, mỗi người tối đa 2) |
| `autopost/static/` | Giao diện HTML, CSS, JavaScript thuần |
| `tests/` | Test giả lập, không gọi API thật |

Thêm hoặc sửa phong cách, góc nhìn, không gian: sửa `STYLES`, `ANGLES`, `SPACES`, `ITEMS` ở đầu
`autopost/studio.py`. Giao diện tự cập nhật theo.

### Dữ liệu

- `data/drafts/<ngày-giờ>/`: `message.txt`, các ảnh, `meta.json`.
- `data/khoiarc.db` (SQLite, `autopost/db.py`): bảng `users` (nhân viên, mật khẩu đã băm), `login_history`, `leads` (khách tiềm năng), `sessions` (phiên đăng nhập: không hết hạn, chỉ lưu mã băm của token, cookie 400 ngày được gia hạn mỗi lần mở trang; mất khi đăng xuất, đổi mật khẩu, đổi vai trò, khóa). Thêm cột hoặc bảng mới bằng cách thêm một bước vào cuối `MIGRATIONS`. File cũ `users.json`, `agent/leads.json` được tự chuyển vào và đổi tên thành `.migrated`.
- Ảnh, bài nháp và tài liệu vẫn để dạng file. Đợt sau dự kiến chuyển bài viết và nhật ký agent vào cơ sở dữ liệu.
- `data/knowledge/`: tài liệu cho agent tư vấn.
- `data/agent/`: `settings.json` (bật/tắt), `state.json` (bình luận, tin đã xử lý), `log.jsonl` (nhật ký, giữ 5.000 dòng).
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
| `VIDEO_AI_MODEL` | Trống | Tên model Veo khi tài khoản có quyền (ví dụ `veo-3.1-generate-preview`); bật lựa chọn "Video AI" trong video toàn cảnh. `VIDEO_AI_KEY` nếu dùng key khác |
| `GEMINI_TTS_MODEL` | Không bắt buộc | Mặc định `gemini-3.8-flash-tts` |
| `PRICE_INFO` | `Giá thiết kế: 100.000đ/m²` | Chèn nguyên văn vào mọi bài tạo từ web |
| `SMTP_USER` | Chưa có | Địa chỉ Gmail dùng để gửi email báo khách |
| `SMTP_APP_PASSWORD` | Chưa có | Mật khẩu ứng dụng 16 ký tự của Google (cần bật Xác minh 2 bước), không phải mật khẩu Gmail |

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

**Agent chăm sóc khách hàng**
- Token hiện **thiếu quyền `pages_messaging`**: agent mới trả lời công khai dưới bình luận được; nhắn riêng và
  Messenger sẽ báo cảnh báo trên trang. Cần tạo lại token có `pages_messaging`, và để nhắn cho khách bất kỳ thì
  app phải được Meta duyệt quyền này (Advanced Access, có thể cần xác minh doanh nghiệp).
- Bổ sung tài liệu vào kho kiến thức (FAQ, gói dịch vụ, quy trình, thời gian) trước khi bật agent.
- Quy tắc Meta: nhắn riêng người bình luận 1 lần trong 7 ngày; Messenger chỉ trả lời trong 24 giờ từ tin cuối của khách.
  Agent không nhắn cho người chỉ thích bài hay xem Page (Facebook không cung cấp).
- Lần bật đầu tiên chỉ ghi nhận bình luận/tin cũ, không trả lời. Nhân viên nhắn tay thì agent im 30 phút.
  Mỗi khách tối đa 6 tin tự động mỗi giờ, mỗi lượt kiểm tra tối đa 20 tin.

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
