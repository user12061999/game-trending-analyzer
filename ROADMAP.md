# 🗺️ Lộ Trình Phát Triển

Cập nhật ngày 31/12/2026

Nguyên tắc xuyên suốt: **số liệu nào hiển thị trên dashboard cũng phải cho biết nó là dữ liệu crawl thật, ước tính từ mô hình, mô phỏng giả định hay nội dung sinh tự động.**

Sổ dữ liệu còn thiếu và cách bổ sung nguồn: [DATA_UNCERTAINTIES.md](DATA_UNCERTAINTIES.md).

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
- [x] Chuẩn bị CSV hiệu chỉnh doanh thu: mẫu trống, xem trước, kiểm tra phạm vi/nguồn/kỳ đo/USD, chống trùng và tách game kiểm định; còn chờ dữ liệu thật.
- [x] Đối chiếu ngưỡng cảnh báo 7/14/30 ngày với độ phủ từng BXH, loại nguồn lỗi/thiếu và chỉ đề xuất khi đủ lịch sử; không gửi tin hoặc tự sửa cấu hình.
- [x] Kiểm tra thử feed Android từ cấu hình chưa lưu, đúng ngày/quốc gia/loại bảng/Top N; không ghi dữ liệu hoặc bật crawl.
- [x] Creative/Blue Ocean có danh mục bốn nguồn phương pháp chính thống, ngày đối chiếu và giới hạn; bỏ hứa hẹn hiệu quả/phân loại cơ hội chưa có bằng chứng.
- [x] Rà soát độ phủ crawl theo snapshot thực tế, manifest và nguồn/ngày; tách lịch sử chưa xác minh khỏi ngày thiếu. Khôi phục lịch Windows với retry mỗi giờ/sau đăng nhập; crawl thực tế 30/12 đủ 18 nguồn và chạy tác vụ Windows trả mã 0. Cảnh báo sức khỏe bỏ qua nguồn đã ngừng cấu hình và nhận đúng trạng thái thiếu/chưa xác minh.
- [x] Tải báo cáo tuần PDF từ dashboard: đối chiếu hai kỳ 7 ngày, audit độ phủ, ngày thiếu, phạm vi so sánh từng bảng, nguồn hai kỳ và nhãn doanh thu ước tính. Font đa ngôn ngữ được nhúng; xuất từ dữ liệu đã lưu, không gọi mạng hoặc ghi thêm báo cáo.
- [x] Chuẩn bị dịch vụ Windows có Python riêng, kiểm tra tiến trình và khôi phục lịch cũ khi gỡ. Đã thử worker trên dữ liệu tạm và khôi phục bản sao ngày 31/12 vào SQLite riêng. Thao tác quản trị mới được kiểm thử bằng mô phỏng.

| Commit | Nội dung |
|---|---|
| `218b245` | Bỏ số ngẫu nhiên trong lịch sử doanh thu (nội suy + nhãn nguồn), nhãn DEMO cho MMP, Steam offline hiển thị N/A; `.env` cho API key; cron crawl + crawl bù; retry crawler; tab **Tín Hiệu Thị Trường** (sức khỏe dữ liệu, bứt phá bền vững, xu hướng thể loại); **Hiệu chỉnh mô hình doanh thu** từ số liệu thật; tách `main.py` → routers, tách JS/CSS; bộ test pytest |
| `6f74add` | Crawl tự động bằng Windows Task Scheduler (06:00 + 18:00, chạy bù khi máy bật lại), sao lưu DB hằng tuần, khóa crawl dùng chung giữa server và task |
| `995c588` | Ghim phiên bản CDN (Tailwind 3.4.17, Chart.js 4.6.1 + SRI, Lucide 1.77.0 + SRI) |
| `3fb69bb` | Cảnh báo Discord/Telegram sau mỗi lần crawl, có chống gửi trùng: bản tin ngày, breakout, bứt phá bền vững, crawl lỗi, bản tin thể loại hằng tuần |
| `6b6a802` | Review Miner chỉ dùng review thật (thêm Google Play), radar ghi rõ nguồn, nhãn loại dữ liệu trên 20 tab, vá XSS |

Ngày **31/12/2026** đã thu 730 bản ghi, đủ 9 BXH và 9 mẫu khám phá theo cấu hình. Kỳ 02–31/12 còn 14 ngày không có snapshot và 3 ngày có bảng chưa xác minh đầy đủ. Kỳ 18–31/12 có 42,9% cặp ngày/BXH đủ đối chiếu. Giữ ngưỡng cảnh báo hiện tại và tiếp tục thu thập lịch sử.

---

## 🔜 Việc tiếp theo

### Ưu tiên cao

- [ ] **Triển khai dịch vụ Windows** bằng quyền quản trị theo [README](README.md). Sau lần khởi động lại, kiểm tra mốc hoạt động trước khi đăng nhập, kết quả crawl từng nguồn và bản sao lưu định kỳ. Theo dõi đủ 9 BXH mỗi ngày trong 14 ngày liên tiếp.
- [ ] **Sửa mô tả Steam trong Auto Research**. Ngày 30 và 31/12 đều lỗi 4/10 lượt. Kiểm tra nguồn dự phòng, tách lỗi mạng khỏi thiếu mô tả và đo số game có thể phân loại sau khi sửa.
- [ ] **Cấu hình kênh cảnh báo** *(người dùng)* — điền Discord Webhook hoặc Telegram Bot trong *Cài Đặt → Cấu Hình Cảnh Báo*, bấm "Gửi Thử Nghiệm". Hiện chưa có kênh nào nên chưa có cảnh báo nào được gửi.
- [ ] **Nhập dữ liệu hiệu chỉnh doanh thu** *(người dùng)* — 3–5 game đã biết doanh thu thật cho mỗi thị trường quan tâm (VN, US…) trong *Cài Đặt → Hiệu Chỉnh Mô Hình*.
- [ ] **Chỉnh ngưỡng cảnh báo trên dữ liệu đủ** — công cụ đối chiếu đã xong; lịch sử hiện tại chưa đủ nên giữ ngưỡng. Thu thập bảng đầy đủ rồi chạy lại trong Cài Đặt → Cấu Hình Cảnh Báo.
- [x] **Quản lý Radar có xác minh** — có thể tự thêm/sửa game kèm nguồn, ngày kiểm tra và trạng thái phát hành; thông tin chưa xác minh không có countdown. Khả năng tự khám phá pre-order bằng App Store Search vẫn hạn chế; tiếp tục cần nguồn tự động tốt hơn.
- [x] **CI trên GitHub Actions** — đã có workflow cho push/PR, sẽ chạy trên GitHub khi đẩy thay đổi lên repository.

### Ưu tiên trung bình

- [ ] **Cấu hình nhà cung cấp BXH Android** *(người dùng)* — đã có nhập CSV và connector feed CSV tự động, còn cần URL/token của nguồn có quyền truy cập. Connector chuẩn hóa không phải API Google Play chính thức; API nhà cung cấp trả JSON cần chuyển đổi sang CSV.
- [x] **Khôi phục review Steam** — chuyển endpoint Store đã ngừng khuyến nghị sang `IUserReviewsService/GetAppReviews` chính thức, không cần API key, cho Review Miner, thống kê Steam và Watchlist. Phân biệt lỗi nguồn với mẫu rỗng; lịch sử Watchlist ghi rõ lỗi và giao diện dùng phiếu khuyên/không khuyên chơi thay thang sao.
- [x] **Tự vendor thư viện front-end** — Tailwind CSS được biên dịch sẵn, Chart.js/Lucide được lưu trong `app/static/vendor/` cùng giấy phép và SHA-256; CI kiểm tra build khớp nguồn. Pitch deck HTML nhúng CSS để mở độc lập khi không có mạng. Crawl, AI và ảnh cửa hàng vẫn cần Internet.
- [ ] **Bổ sung bằng chứng đo cho thư viện tham khảo** — đã có nguồn phương pháp TikTok/Google/Apple, ghi rõ giới hạn và danh sách dữ liệu thiếu. Benchmark chiến dịch và bằng chứng cơ hội Creative/Blue Ocean vẫn cần thu thập; không kết luận từ số ít game trong Top.

### Ý tưởng sau này

- [x] Xuất báo cáo tuần dạng PDF.
- [ ] Gửi PDF tuần kèm bản tin (chưa tích hợp; cần người dùng cấu hình kênh).
- [x] So sánh nhiều thị trường cho cùng một game (rank VN vs US vs JP theo thời gian).
- [x] Theo dõi đối thủ cụ thể: cảnh báo riêng khi game trong Watchlist đổi hạng mạnh hoặc ra bản cập nhật.

---

## ⚠️ Hạn chế đã biết

| Hạn chế | Ảnh hưởng | Ghi chú |
|---|---|---|
| Doanh thu & lượt tải là **ước tính** từ thứ hạng | Sai số lớn khi chưa hiệu chỉnh | Dùng tab Hiệu Chỉnh Mô Hình |
| Crawler Google Play vẫn là tìm kiếm; feed BXH bên ngoài chưa tự cấu hình | Không phân tích doanh thu/breakout từ kết quả tìm kiếm | Có connector CSV; cần nguồn được phép dùng và hiệu chỉnh riêng |
| Mobile không có bảng "global" trong crawler hiện tại | Không đại diện dữ liệu US thành toàn cầu | Cả hai crawler bỏ qua global |
| Radar tự khám phá còn hạn chế | Cần biên tập nguồn thông báo/store cho game quan tâm | Có quy trình xác minh, ngày kiểm tra, trạng thái; số hype/lượt đăng ký nhập tay được ẩn |
| Nguồn review Steam có thể lỗi mạng hoặc giới hạn truy cập | Tạm thời không tải được review mới | Hiển thị lý do, không suy ra game chưa có review; lịch sử đã lưu vẫn giữ nguyên |
| Máy hiện dùng Task Scheduler, cần đăng nhập Windows | Dịch vụ đã chuẩn bị nhưng chưa được cài | Cần kiểm tra sau khởi động lại và trước đăng nhập |
