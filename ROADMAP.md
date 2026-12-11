# 🗺️ Lộ Trình Phát Triển

Cập nhật: 2026-12-10

Nguyên tắc xuyên suốt: **số liệu nào hiển thị trên dashboard cũng phải cho biết nó là dữ liệu crawl thật, ước tính từ mô hình, mô phỏng giả định hay nội dung sinh tự động.**

---

## ✅ Đã hoàn thành (nhánh hiện tại)

Đợt cải thiện 07/12/2026 (thay đổi trong workspace):

- [x] Lịch sử rank/CCU không tự tạo điểm; đúng cửa sổ ngày gần nhất, tách quốc gia/cửa hàng/loại bảng và thể hiện ngày thiếu.
- [x] Nguồn snapshot có metadata; Google Play Search và mẫu hoạt động SteamSpy tách khỏi BXH, mô hình tài chính, tín hiệu/cảnh báo tăng trưởng.
- [x] Bỏ rating/lượt cài mặc định; giữ nguyên giá trị lịch sử gốc để đối chiếu, ẩn giá trị chưa xác minh khỏi API/file xuất.
- [x] KPI đếm game duy nhất, tách số bản ghi; tỷ trọng thể loại ghi rõ phạm vi mẫu theo dõi.
- [x] Kịch bản doanh thu và mức quy đổi tháng ghi đúng bản chất; hiệu chỉnh riêng theo cửa hàng/quốc gia/loại bảng, có kỳ đo/nguồn và tập kiểm định riêng.
- [x] Báo cáo tuần tổng hợp hai cửa sổ 7 ngày, có độ phủ, vào/rời Top và xu hướng thể loại.
- [x] Nghiên cứu đa thị trường 7/30/90 ngày, mốc sự kiện có nguồn và biểu đồ đối chiếu.
- [x] AI tách snapshot làm bằng chứng bối cảnh và giả thuyết thiết kế; ẩn chỉ số tham khảo và số tăng trưởng LiveOps chưa có căn cứ.
- [x] Đưa báo cáo vào nhóm Thị Trường; gom generator/simulator vào Công Cụ Thử Nghiệm & Tham Khảo.
- [x] Kiểm thử hồi quy và workflow GitHub Actions chạy pytest/cú pháp JavaScript.
- [x] DeepSeek Research theo chủ đề, chỉ gọi thủ công, có cache theo dữ liệu đầu vào và kiểm soát dữ liệu thiếu.
- [x] Crawl bù theo từng nguồn/quốc gia/loại bảng; phát hiện nguồn chưa từng chạy, nguồn lỗi và bảng thiếu rank. Có tiến độ, thử lại riêng từng nguồn và lịch thử lại mỗi giờ khi server mở.
- [x] Radar thêm/sửa thông tin kèm URL và ngày kiểm tra, trạng thái hoãn/ra mắt/hủy; countdown chỉ hiện khi ngày được xác minh. Giữ thông tin người dùng sửa qua các lần crawl.
- [x] DeepSeek đọc lịch sử 7/30/90 ngày đúng ngữ cảnh, liên kết dẫn chứng có kiểm tra ID, lưu riêng mỗi bản phân tích và mở lịch sử không gọi API.
- [x] Kết nối feed CSV Android có Bearer token tùy chọn; kiểm tra đúng ngày/quốc gia/loại bảng, đủ Top N và giữ riêng lịch sử tìm kiếm. Cần người dùng cấu hình nguồn được phép sử dụng.
- [x] Theo dõi đối thủ trực tiếp ngoài Top N, review trước/sau cập nhật, gắn nhãn phân khúc và bản tin nghiên cứu cá nhân.
- [x] Cảnh báo Watchlist theo mục tiêu và loại thay đổi; chống trùng từng kênh, thử lại kênh gửi lỗi và không gửi lịch sử cũ. Mặc định tắt, cần bật trong Cài Đặt.

| Commit | Nội dung |
|---|---|
| `218b245` | Bỏ số ngẫu nhiên trong lịch sử doanh thu (nội suy + nhãn nguồn), nhãn DEMO cho MMP, Steam offline hiển thị N/A; `.env` cho API key; cron crawl + crawl bù; retry crawler; tab **Tín Hiệu Thị Trường** (sức khỏe dữ liệu, bứt phá bền vững, xu hướng thể loại); **Hiệu chỉnh mô hình doanh thu** từ số liệu thật; tách `main.py` → routers, tách JS/CSS; bộ test pytest |
| `6f74add` | Crawl tự động bằng Windows Task Scheduler (06:00 + 18:00, chạy bù khi máy bật lại), sao lưu DB hằng tuần, khóa crawl dùng chung giữa server và task |
| `995c588` | Ghim phiên bản CDN (Tailwind 3.4.17, Chart.js 4.6.1 + SRI, Lucide 1.77.0 + SRI) |
| `3fb69bb` | Cảnh báo Discord/Telegram sau mỗi lần crawl, có chống gửi trùng: bản tin ngày, breakout, bứt phá bền vững, crawl lỗi, bản tin thể loại hằng tuần |
| `6b6a802` | Review Miner chỉ dùng review thật (thêm Google Play), radar ghi rõ nguồn, nhãn loại dữ liệu trên 20 tab, vá XSS |

**Trạng thái dữ liệu:** crawl tự động chạy ổn định từ 23/11/2026 (~770 bản ghi/ngày).

---

## 🔜 Việc tiếp theo

### Ưu tiên cao

- [ ] **Cấu hình kênh cảnh báo** *(người dùng)* — điền Discord Webhook hoặc Telegram Bot trong *Cài Đặt → Cấu Hình Cảnh Báo*, bấm "Gửi Thử Nghiệm". Hiện chưa có kênh nào nên chưa có cảnh báo nào được gửi.
- [ ] **Nhập dữ liệu hiệu chỉnh doanh thu** *(người dùng)* — 3–5 game đã biết doanh thu thật cho mỗi thị trường quan tâm (VN, US…) trong *Cài Đặt → Hiệu Chỉnh Mô Hình*.
- [ ] **Chỉnh ngưỡng cảnh báo** — sau ~1 tuần dữ liệu (từ ~30/11/2026), xem tab Tín Hiệu Thị Trường và điều chỉnh ngưỡng breakout / bứt phá bền vững cho phù hợp lượng tin mong muốn.
- [x] **Quản lý Radar có xác minh** — có thể tự thêm/sửa game kèm nguồn, ngày kiểm tra và trạng thái phát hành; thông tin chưa xác minh không có countdown. Khả năng tự khám phá pre-order bằng App Store Search vẫn hạn chế; tiếp tục cần nguồn tự động tốt hơn.
- [x] **CI trên GitHub Actions** — đã có workflow cho push/PR, sẽ chạy trên GitHub khi đẩy thay đổi lên repository.

### Ưu tiên trung bình

- [ ] **Cấu hình nhà cung cấp BXH Android** *(người dùng)* — đã có nhập CSV và connector feed CSV tự động, còn cần URL/token của nguồn có quyền truy cập. Connector chuẩn hóa không phải API Google Play chính thức; API nhà cung cấp trả JSON cần chuyển đổi sang CSV.
- [ ] **Review Steam bị chặn** — endpoint `store.steampowered.com/appreviews` chuyển hướng về trang chủ từ mạng hiện tại (các API Steam khác vẫn chạy). Thử Steam Web API chính thức với API key, hoặc ghi rõ hạn chế.
- [ ] **Tự vendor thư viện front-end** — tải Tailwind/Chart.js/Lucide về `app/static/vendor/` để dashboard chạy được khi không có mạng và không phụ thuộc CDN (Tailwind CDN không hỗ trợ SRI).
- [ ] **Bổ sung nguồn xác minh cho thư viện tham khảo** — đã gom công cụ, ẩn các chỉ số không có căn cứ và bỏ lịch/changelog giả. Nguồn thực tế cho benchmark Creative/Blue Ocean vẫn cần thu thập; không kết luận cơ hội kinh doanh chỉ từ ít game trong Top.

### Ý tưởng sau này

- [ ] Xuất báo cáo tuần dạng PDF / gửi kèm bản tin.
- [x] So sánh nhiều thị trường cho cùng một game (rank VN vs US vs JP theo thời gian).
- [x] Theo dõi đối thủ cụ thể: cảnh báo riêng khi game trong Watchlist đổi hạng mạnh hoặc ra bản cập nhật.
- [ ] Đóng gói chạy nền như Windows service / Docker để không cần đăng nhập Windows.

---

## ⚠️ Hạn chế đã biết

| Hạn chế | Ảnh hưởng | Ghi chú |
|---|---|---|
| Doanh thu & lượt tải là **ước tính** từ thứ hạng | Sai số lớn khi chưa hiệu chỉnh | Dùng tab Hiệu Chỉnh Mô Hình |
| Crawler Google Play vẫn là tìm kiếm; feed BXH bên ngoài chưa tự cấu hình | Không phân tích doanh thu/breakout từ kết quả tìm kiếm | Có connector CSV; cần nguồn được phép dùng và hiệu chỉnh riêng |
| Mobile không có bảng "global" trong crawler hiện tại | Không đại diện dữ liệu US thành toàn cầu | Cả hai crawler bỏ qua global |
| Radar tự khám phá còn hạn chế | Cần biên tập nguồn thông báo/store cho game quan tâm | Có quy trình xác minh, ngày kiểm tra, trạng thái; số hype/lượt đăng ký nhập tay được ẩn |
| Review Steam bị chặn từ mạng hiện tại | Tab review game PC trống | Hiển thị lý do, không dùng review giả |
| Task tự động chỉ chạy khi đã đăng nhập Windows | Máy ở màn hình khóa đăng nhập thì task chờ | Không lưu mật khẩu Windows |
