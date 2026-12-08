# 🗺️ Lộ Trình Phát Triển

Cập nhật: 2026-12-08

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
- [ ] **Làm lại crawl radar game sắp ra mắt** — luồng tìm pre-order qua App Store Search hiện không tìm được game nào, nên 100% radar là danh sách nhập tay chưa xác minh. Đã bổ sung kiểm tra ngày, tính lại countdown và chống trùng game giữa các truy vấn/khu vực; vẫn cần nguồn pre-order chính thức hơn từ App Store/Google Play hoặc cho phép người dùng tự thêm/sửa game kèm nguồn.
- [x] **CI trên GitHub Actions** — đã có workflow cho push/PR, sẽ chạy trên GitHub khi đẩy thay đổi lên repository.

### Ưu tiên trung bình

- [ ] **Bảng xếp hạng Google Play chính thức** — dữ liệu hiện có đã được tách thành khám phá tìm kiếm; vẫn cần tích hợp nguồn BXH thật trước khi mở phân tích tài chính Android từ rank.
- [ ] **Review Steam bị chặn** — endpoint `store.steampowered.com/appreviews` chuyển hướng về trang chủ từ mạng hiện tại (các API Steam khác vẫn chạy). Thử Steam Web API chính thức với API key, hoặc ghi rõ hạn chế.
- [ ] **Tự vendor thư viện front-end** — tải Tailwind/Chart.js/Lucide về `app/static/vendor/` để dashboard chạy được khi không có mạng và không phụ thuộc CDN (Tailwind CDN không hỗ trợ SRI).
- [ ] **Bổ sung nguồn xác minh cho thư viện tham khảo** — đã gom công cụ, ẩn các chỉ số không có căn cứ và bỏ lịch/changelog giả. Nguồn thực tế cho benchmark Creative/Blue Ocean vẫn cần thu thập; không kết luận cơ hội kinh doanh chỉ từ ít game trong Top.

### Ý tưởng sau này

- [ ] Xuất báo cáo tuần dạng PDF / gửi kèm bản tin.
- [x] So sánh nhiều thị trường cho cùng một game (rank VN vs US vs JP theo thời gian).
- [ ] Theo dõi đối thủ cụ thể: cảnh báo riêng khi game trong Watchlist đổi hạng mạnh hoặc ra bản cập nhật.
- [ ] Đóng gói chạy nền như Windows service / Docker để không cần đăng nhập Windows.

---

## ⚠️ Hạn chế đã biết

| Hạn chế | Ảnh hưởng | Ghi chú |
|---|---|---|
| Doanh thu & lượt tải là **ước tính** từ thứ hạng | Sai số lớn khi chưa hiệu chỉnh | Dùng tab Hiệu Chỉnh Mô Hình |
| Google Play chỉ có thứ tự tìm kiếm | Không phân tích doanh thu/breakout từ nguồn này | Đã tách riêng, còn thiếu nguồn BXH thật |
| Mobile không có bảng "global" trong crawler hiện tại | Không đại diện dữ liệu US thành toàn cầu | Cả hai crawler bỏ qua global |
| Radar sắp ra mắt chủ yếu là dữ liệu nhập tay | Ngày ra mắt / lượt đăng ký chưa xác minh | Có nhãn "Thủ công · chưa xác minh" |
| Review Steam bị chặn từ mạng hiện tại | Tab review game PC trống | Hiển thị lý do, không dùng review giả |
| Task tự động chỉ chạy khi đã đăng nhập Windows | Máy ở màn hình khóa đăng nhập thì task chờ | Không lưu mật khẩu Windows |
