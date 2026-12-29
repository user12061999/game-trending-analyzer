# 🎮 Game Market Trending Analyzer (PC & Mobile)

Hệ thống phân tích xu hướng thị trường game **Mobile (iOS & Android)** và **PC (Steam)** theo chu kỳ **Hàng Ngày (Daily)** và **Hàng Tuần (Weekly)** với Web Dashboard tương tác trực quan.

📍 Lộ trình phát triển, việc tiếp theo và hạn chế đã biết: xem [ROADMAP.md](ROADMAP.md).

---

## 🌟 Tính Năng Nổi Bật

1. **Đa nền tảng toàn diện:**
    - **PC (Steam):** BXH Most Played theo CCU từ Steam; mẫu hoạt động SteamSpy được hiển thị riêng, không gọi là Top Sellers.
    - **Mobile:** BXH Top Grossing / Top Free theo quốc gia từ App Store. Google Play hiện là dữ liệu khám phá tìm kiếm, tách riêng khỏi BXH chính thức và không dùng để suy ra doanh thu/lượt tải hoặc cảnh báo breakout.
2. **Mô Hình Ước Tính Doanh Thu & Lượt Tải ($) (Mới):**
   - Ứng dụng phân bổ Pareto / Power Law Curve: Ước tính khoảng doanh thu theo ngày và theo tháng cho từng game Mobile & PC.
   - Ước tính lượt tải về (Downloads) hàng ngày cho game Mobile Top Free.
   - Ước tính tổng doanh thu trọn đời (Lifetime Gross) cho game PC Steam.
3. **Trợ Lý AI Phân Tích Chuyên Sâu Game (AI Game Deconstructor) (Mới):**
   - Nút **"🤖 Phân Tích Chuyên Sâu Bằng AI"** trên từng tựa game.
   - Bóc tách toàn diện 5 trụ cột:
     1. Vòng lặp trải nghiệm cốt lõi (Core Gameplay Loop & Retention)
     2. Kiến trúc kiếm tiền (Monetization Architecture: Gacha, Battle Pass, IAP, Ads)
     3. Chân dung người chơi mục tiêu (Target Audience & Persona)
     4. Lợi thế cạnh tranh (Competitive Edge)
     5. Bài học đắt giá cho Game Dev / Studio Việt Nam
   - Tích hợp **Google Gemini** (model cấu hình qua `GEMINI_MODEL` trong `.env`) (hoặc tự động dùng Hệ tri thức Heuristic khi chưa có API key).
4. **Biểu Đồ Lịch Sử & Modal Phân Tích Game:**
   - Nhấp vào bất kỳ tựa game nào để mở **Game Intelligence Modal**.
   - Biểu đồ đường **Rank Trendline** (trục Y đảo ngược với vị trí #1 ở đỉnh) và đường cong **CCU** theo thời gian.
   - Bảng thống kê lịch sử: Kỷ lục rank tốt nhất, rank trung bình, ngày theo dõi.
5. **So Sánh Đối Thủ Đối Đầu (Head-to-Head Comparison):**
   - Đặt 2 tựa game cạnh nhau (ví dụ: *CS2* vs *Dota 2*, hoặc *Free Fire* vs *Liên Quân Mobile*).
   - Biểu đồ đường kép (Dual Line Chart) so sánh trực quan quỹ đạo thứ hạng trên cùng trục thời gian.
6. **Hệ Thống Cảnh Báo & Bot Tự Động:**
   - **Discord Webhook:** Gửi thẻ tin nhắn Rich Embed cực đẹp vào kênh Discord của studio.
   - **Telegram Bot:** Gửi tin nhắn định dạng HTML vào nhóm Telegram.
   - **Bản tin hằng ngày:** Tự động tổng kết Top bứt phá, PC đỉnh CCU, Mobile đỉnh doanh thu sau lần crawl đầu tiên mỗi ngày.
   - **Cảnh báo Breakout khẩn cấp:** Bắn tin nhắn ngay khi có game nhảy vọt $\ge 15$ bậc trong 24 giờ.
7. **Theo dõi tất cả thị trường & Quốc gia:**
   - Hỗ trợ chọn nhanh các thị trường trọng điểm: 🌐 **Toàn cầu (Global)**, 🇻🇳 **Việt Nam**, 🇺🇸 **United States**, 🇰🇷 **Hàn Quốc**, 🇯🇵 **Nhật Bản**, 🇬🇧 **Anh**, 🇩🇪 **Đức**, 🇧🇷 **Brazil**, v.v.
8. **Phân tích Thị phần Thể loại (Genre Analytics):**
   - Biểu đồ tròn (Doughnut Chart) trực quan hóa các dòng game đang chiếm ưu thế.
9. **Báo cáo Thị trường Tự động & Xuất Dữ liệu:**
    - Báo cáo ngày và báo cáo tuần thực sự tổng hợp 7 ngày, so với 7 ngày trước, kèm độ phủ, game vào/rời Top và biến động thể loại.
    - Xuất dữ liệu ra file **Excel (.xlsx)** hoặc **CSV** chỉ với 1 click.
10. **Nghiên cứu đa thị trường & mốc sự kiện:**
    - So sánh cùng game giữa các quốc gia trong cửa sổ 7/30/90 ngày; mỗi biểu đồ giữ cùng cửa hàng và loại bảng.
    - Lưu mốc cập nhật, giảm giá, ra mắt hoặc LiveOps kèm ngày và URL nguồn; mốc được vẽ trên biểu đồ và có thể xóa riêng.
    - Ngày thiếu dữ liệu được để trống, không tự tạo lịch sử rank/CCU.
11. **Đề xuất prototype Unity theo tuần**
    - Trong **Game Opportunity Radar**, chọn thị trường, tín hiệu, cơ chế, nhãn và ngân sách. Bấm **Đề xuất prototype tuần** để xem hoặc tải bản Markdown cho 7 ngày kết thúc vào ngày đang chọn. Cũng có thể mở từ **Báo Cáo Ngày / Tuần**.
    - Báo cáo xếp tối đa 3 cơ chế theo tổng điểm Radar của các ngày có tín hiệu. Mỗi cơ chế được tính một lần mỗi ngày, kể cả khi nằm ngoài Top 5 ngày đó. Báo cáo ghi rõ ngày thiếu bảng đối chiếu, ngày có tín hiệu gần nhất, game tham khảo, phạm vi Unity, ngày công và KPI cần đo.
    - Chọn **Mở Radar ngày…** để kiểm chứng và lưu ý tưởng vào sổ. Khi bật **Ưu tiên theo kết quả của đội**, báo cáo dùng sổ hiện tại ở mọi thị trường, kể cả khi xem ngày cũ. Mỗi tiêu chí cần ít nhất 3 vòng có số liệu. Các phiên bản A/B cùng một vòng chỉ tính một lần.
    - Sau mỗi lần crawl có dữ liệu, ứng dụng cập nhật `data/opportunities/weekly-latest.md` cho mọi thị trường với hạn mức mặc định 5 ngày công mỗi prototype. Bản chung không dùng kế hoạch của trình duyệt hay lịch sử thử nghiệm của đội.
12. **Tài liệu thiết kế game và công việc Unity**
    - Trong **Game Opportunity Radar**, bấm **Lưu ý tưởng**. Vào **Sổ ý tưởng & prototype → Tài liệu thiết kế (GDD) và công việc Unity** để xem bản nháp. Ứng dụng dùng mẫu cục bộ cho 20 cơ chế và dữ liệu Radar khi lưu. Các thao tác chơi, luật và cách triển khai là đề xuất.
    - Sau khi chọn prototype, GDD mở vòng mới nhất. Chọn vòng cũ để xem giả thuyết, ngưỡng KPI, kết quả từng phiên bản, quyết định của đội và chi phí đã cập nhật của riêng vòng đó. Với kế hoạch tối đa 2 ngày công hoặc vượt hạn mức ngày công ban đầu, tài liệu đề xuất thử một biến thể trước.
    - Mở **Công việc Unity** để đánh dấu từng việc theo tiêu chí nghiệm thu. Tiến độ lưu riêng theo ý tưởng và vòng thử trên trình duyệt đang dùng. Bấm **Tải GDD và công việc .md** để chia sẻ cả tài liệu và các dấu đã hoàn thành. Tệp có thể chứa chi phí và ghi chú nội bộ.
13. **Xuất project Unity và nhập kết quả chơi thử**
    - Trong GDD của **Merge**, **Sort** hoặc **Block Puzzle**, chọn **Tải project Unity .zip**. ZIP gồm mã C# của các mẫu, cấu hình vòng đang xem, công cụ dựng scene và bản GDD kèm ghi chú, chi phí. Đội tự điều chỉnh mã nếu giả thuyết yêu cầu luật khác mẫu. Luồng này chạy cục bộ, không cần dịch ngược game hay gọi AI.
    - Giải nén vào thư mục mới. Mở thư mục chứa `Assets` bằng Unity **2022.3.62f3**. Sau khi biên dịch, chọn **Tools → Radar → Open Prototype** nếu scene chưa tự mở, rồi bấm **Play**. Cấu hình, prefab và scene nằm trong `Assets/Playtest`. Tuỳ phạm vi GDD, có một hoặc hai biến thể và một hoặc ba màn.
    - **Merge** đếm số lượt đến khi giao được giọt, gồm lượt giao. **Sort** đếm số lần hoàn tác thành công. **Block Puzzle** đếm số hàng ngang đã xóa. Trong Editor, mỗi phiên Play ghi một tệp `Playtests/runs-…csv` ở gốc project khi có ván hoàn tất hoặc bị bỏ dở sau thao tác hợp lệ đầu tiên.
    - Để đưa số liệu về sổ, chọn prototype trước khi xuất ZIP. Trong GDD của vòng đang thử, chọn **Nhập kết quả Unity từ CSV**, kiểm tra bản xem trước rồi bấm **Lưu kết quả vào sổ**. Mỗi lần nhập tạo một kết quả trung bình cho từng cặp phiên bản và màn, chỉ tính các ván hoàn thành mới trong tệp. Mỗi tệp tối đa 1 MB và 5.000 ván. Sổ bỏ qua mã ván đã lưu. Các lần nhập tách riêng, nên tính năng đánh giá vòng vẫn ghi nhận đạt KPI nếu có ít nhất một kết quả đạt ngưỡng.
    - ZIP bản nháp dùng để thử cơ chế. Khi KPI đã đổi tên hoặc cách tính thay đổi, ghi kết quả thủ công theo kế hoạch. Các vòng cũ vẫn có thể tải project để tham khảo.

**Điều hướng:** nhóm Thị Trường chứa các công cụ nghiên cứu và Báo Cáo Ngày/Tuần. Các generator, simulator và thư viện ý tưởng được chuyển sang **Công Cụ Thử Nghiệm & Tham Khảo**.

**Cập nhật 10/12/2026:** crawl bù theo từng nguồn; Radar có quản lý/xác minh nguồn phát hành; DeepSeek có lịch sử 7/30/90 ngày, dẫn chứng và bản phân tích đã lưu; kết nối feed CSV BXH Android tự động; cảnh báo riêng cho Watchlist.

---

## 🚀 Hướng Dẫn Cài Đặt & Chạy

### Cách 1: Chạy nhanh bằng file Batch (Khuyên dùng trên Windows)
Chỉ cần nhấp đúp chuột vào file:
```
start.bat
```
File sẽ tự động kích hoạt môi trường ảo và mở trình duyệt tại: `http://127.0.0.1:8888`.

### Cách 2: Chạy bằng dòng lệnh (Terminal / PowerShell)
```powershell
# 1. Kích hoạt môi trường ảo
.\.venv\Scripts\activate

# 2. Khởi động Web Dashboard
python run.py
```

Sau khi chạy, mở trình duyệt web và truy cập: **`http://127.0.0.1:8888`**

---

## ⚙️ Cấu Hình (.env)

Sao chép `.env.example` thành `.env` rồi điền giá trị. File `.env` và `data/*.json` đã được git-ignore để API key không bị commit nhầm.

| Biến | Ý nghĩa | Mặc định |
|---|---|---|
| `GEMINI_API_KEY` | Key Google Gemini cho các tính năng AI (để trống → dùng hệ tri thức nội bộ, có ghi rõ "không dùng LLM") | trống |
| `GEMINI_MODEL` | Tên model Gemini dùng cho mọi lời gọi AI | `gemini-3.5-flash-lite` |
| `DEEPSEEK_API_KEY` | Key DeepSeek cho chức năng phân tích theo chủ đề (tùy chọn) | trống |
| `DEEPSEEK_MODEL` | Model DeepSeek | `deepseek-chat` |
| `DEEPSEEK_BASE_URL` | Endpoint tương thích OpenAI của DeepSeek | `https://api.deepseek.com` |
| `STEAM_API_KEY` | Steam Web API key (tùy chọn) | trống |
| `HOST` / `PORT` | Địa chỉ web server | `127.0.0.1` / `8888` |
| `DAILY_CRAWL_HOUR` / `DAILY_CRAWL_MINUTE` | Giờ crawl hằng ngày (giờ máy) | `6` / `0` |
| `CRAWL_COUNTRIES` | Quốc gia crawl mặc định | `us,vn,kr,jp,global` |

**Lịch crawl:** crawl chạy theo cron vào giờ cố định mỗi ngày. Nếu máy tắt đúng giờ đó, lần khởi động kế tiếp sẽ tự **crawl bù** cho các nguồn hôm nay chưa đầy đủ. Các crawler tích hợp sẵn có retry + backoff (429/5xx/lỗi mạng); feed Android được kiểm tra lại theo cơ chế crawl bù từng nguồn.

Việc crawl bù được kiểm tra theo **cửa hàng + quốc gia + loại bảng**, không dựa vào một snapshot bất kỳ. Nguồn chính thức thiếu rank trong Top N vẫn được đánh dấu chưa đầy đủ; mẫu tìm kiếm/SteamSpy có dữ liệu được tính là đã thu thập, không mang nghĩa có BXH đầy đủ. Server thử lại các nguồn thiếu mỗi giờ. Tại **Tín Hiệu Thị Trường → Sức Khỏe Dữ Liệu**, xem tiến độ từng nguồn và bấm **Crawl lại nguồn lỗi / thiếu**, hoặc thử lại riêng một nguồn. Các bảng đã đầy đủ được giữ nguyên khi chạy bù.

### 🕕 Crawl tự động kể cả khi không mở Dashboard

Chạy một lần (không cần quyền admin):

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install_scheduled_tasks.ps1
```

Lệnh này tạo 2 tác vụ trong Windows Task Scheduler (thư mục `\GameTrendAnalyzer\`):

- **Daily Crawl** — chạy `scripts\crawl_once.py` lúc 06:00 và 18:00 (lần 18:00 là lưới an toàn). Script chỉ chạy lại nguồn thiếu/lỗi/chưa đủ Top N và Windows tự chạy bù khi máy bật lại nếu lỡ giờ. Lượt crawl còn nguồn thiếu trả exit code 1 để tiện giám sát. Log ở `data\logs\`.
- **Weekly DB Backup** — Chủ nhật 12:00 sao lưu database vào `dataackups\`, giữ 8 bản mới nhất.

Web server và tác vụ dùng chung khóa `data\crawl.lock` nên không bao giờ crawl trùng nhau. Tùy chọn: `-CrawlTime 07:30` để đổi giờ, `-Uninstall` để gỡ. Crawl thủ công: `.\.venv\Scripts\python scripts\crawl_once.py --force`.

### 🔔 Cảnh báo Discord / Telegram

Điền Webhook Discord hoặc Bot Token + Chat ID Telegram trong tab **Cài Đặt → Cấu Hình Cảnh Báo**. Sau mỗi lần crawl (của web server hoặc tác vụ tự động), hệ thống gửi:

| Cảnh báo | Khi nào | Chống gửi trùng |
|---|---|---|
| 📊 Bản tin ngày | Sau lần crawl thành công đầu tiên trong ngày (08:00 là lưới an toàn nếu Dashboard mở) | 1 lần/ngày |
| 🚀 Breakout | Game tăng ≥ N bậc trong 1 ngày | Không báo lại cùng game trong X ngày |
| 📈 Bứt phá bền vững | Game tăng ≥ N bậc đều đặn trong cửa sổ ngày (bỏ qua cú nhảy đơn lẻ) | 1 lần/cửa sổ |
| ⚠️ Crawl lỗi | Nguồn crawl lỗi hoặc dữ liệu cũ > 36 giờ | 1 lần/ngày cho mỗi nhóm lỗi |
| 🗓️ Bản tin tuần | Xu hướng thể loại, vào lần crawl đầu tiên từ ngày đã chọn trở đi | 1 lần/tuần |
| 🔔 Watchlist | Phiên bản, giá, rating, rank/vào/rời Top của mục tiêu đang bật | Theo thay đổi/ngày/kênh; chỉ thử lại kênh chưa gửi thành công |

Mọi cảnh báo đã gửi được lưu trong bảng `alert_log` và hiển thị ở mục "Cảnh Báo Đã Gửi Gần Đây".

Cảnh báo Watchlist mặc định tắt. Bật **Cài Đặt → Cấu Hình Cảnh Báo → Gửi thay đổi Watchlist**, rồi chọn **Gửi cảnh báo** và các loại thay đổi cần theo dõi tại **Đối thủ & Nghiên cứu cá nhân → Theo dõi chủ động**. Chỉ gửi thay đổi phát hiện trong ngày hiện tại, không gửi bù lịch sử cũ. Lần cập nhật đầu tiên chỉ lập mốc nền. Cập nhật Watchlist thủ công cũng chạy kiểm tra cảnh báo. Một thay đổi phiên bản/giá chung cho cả mục tiêu Free/Grossing chỉ gửi một thông báo cho mỗi thị trường và kênh.

### Radar có nguồn xác minh

Trong **Radar Mobile → Thêm game / xác minh thông tin phát hành**, thêm game hoặc bấm **Sửa / xác minh nguồn** trên thẻ hiện có. Ghi URL thông báo chính thức/store, ngày kiểm tra, khu vực và trạng thái (đăng ký trước, thử nghiệm, đã hoãn, đã ra mắt hoặc đã hủy). Nguồn do người dùng xác minh được ghi rõ; đây không phải xác minh độc lập của hệ thống. Countdown chỉ hiện với ngày phát hành đã xác minh, và tắt khi game hoãn/ra mắt/hủy. Có bộ lọc nguồn và tùy chọn xem các mục đã lưu trữ. Các lần crawl không ghi đè thông tin người dùng đã sửa, kể cả khi đã đổi tên game. Các số hype/lượt đăng ký nhập tay không được hiển thị như số đo thật.

### Kết nối BXH Android tự động

Tại **Đối thủ & Nghiên cứu cá nhân → Nguồn Android**, cấu hình URL feed CSV từ nguồn bạn có quyền sử dụng, URL nguồn đối chiếu, Top N, quốc gia và loại bảng; Bearer token là tùy chọn và API cấu hình chỉ trả trạng thái có token. URL hỗ trợ `{country}`, `{ranking_type}`, `{date}` (YYYY-MM-DD). Xác nhận nguồn là BXH theo quốc gia rồi bật crawl tự động. Có thể bấm **Crawl các bảng Android còn thiếu** để chạy ngay nguồn này.

Mỗi response cần CSV UTF-8 tối đa 2 MB, có đúng một bảng cho thị trường, loại bảng và ngày đang yêu cầu; đầy đủ rank 1–N, không trùng game/rank. Các cột giống file CSV mẫu: `snapshot_date,country,ranking_type,rank,game_id,title`, tùy chọn `developer,genre,score,price`. Feed sai ngày/thiếu dữ liệu/lỗi truy cập không thay thế dữ liệu đã lưu. Nguồn được ghi là `external_chart`, tách khỏi `search_results`. Connector này nhận CSV chuẩn hóa; API thương mại trả JSON cần adapter chuyển đổi tại nguồn, và không có tài khoản/nhà cung cấp thương mại được tích hợp sẵn. Mô hình tài chính Android vẫn cần hiệu chỉnh riêng.

---

## Auto Research

Tại **Tổng quan → Cạnh tranh & ý tưởng trong ngày**, bật **Auto Research sau khi crawl**. Tùy chọn được lưu trong SQLite, mặc định tắt trên cơ sở dữ liệu mới. Sau khi crawl có dữ liệu, máy chủ hoặc tác vụ Windows quét tối đa 10 game chưa phân loại thuộc Top 50 hôm nay trên mọi thị trường, ưu tiên game tăng hạng mạnh. Lượt crawl bị bỏ qua hoặc không thu được dữ liệu sẽ không kích hoạt quét. **Quét ngay** dùng chung hạn mức 20 game/ngày với các lượt tự động, kể cả lỗi. Giữa hai game trong một lượt có khoảng nghỉ 3 giây. Tắt tùy chọn để dừng sau game hiện tại.

Ứng dụng tải mô tả từ cửa hàng và phân loại bằng từ khóa cục bộ. Kết quả thành công được dùng lại 7 ngày theo game, nền tảng và quốc gia. Lỗi có thể thử lại thủ công trong **Chờ phân loại**. Chế độ quét thủ công trong danh sách này có hạn mức riêng 10 game/lượt. Xem trích dẫn và duyệt nhãn trước khi đưa vào thống kê. Thanh tiến độ hiển thị lượt Auto Research gần nhất, không phụ thuộc bộ lọc ngày hoặc quốc gia của dashboard.

## 🧭 Về Độ Tin Cậy Của Dữ Liệu

- **Nguồn:** snapshot lưu `rank_source`, `source_url`, `source_country`, `source_query`, `score_source` và `installs_source`. BXH chính thức, kết quả tìm kiếm và mẫu hoạt động được phân biệt cả trong API lẫn file xuất.
- **Rating/lượt cài:** thiếu nguồn đo thì hiển thị `N/A`, không tự điền 4.6 sao hay một triệu lượt cài. Giá trị cũ được giữ trong database để đối chiếu nhưng không được hiển thị như số đo đã xác minh.
- **Ước tính:** doanh thu & lượt tải là kịch bản Power-law, không phải số thực tế hay khoảng tin cậy thống kê đã kiểm định. Mức tháng trên hồ sơ game = mức ngày ×30; tổng kỳ trong lịch sử là tổng các ước tính từng ngày. Ngày thiếu snapshot tài chính vẫn được nội suy/giữ rank và vẽ nét đứt, có nhãn riêng. Không phân bổ doanh thu của một quốc gia thành các Tier toàn cầu.
- **KPI:** đếm game duy nhất theo ID cửa hàng, tách số vị trí BXH chính thức và số bản ghi khám phá. Tỷ trọng thể loại chỉ mô tả mẫu game đang theo dõi, không đại diện thị phần toàn ngành.
- **Lịch sử:** lọc theo game + cửa hàng + quốc gia + loại bảng, lấy các ngày gần nhất. Một snapshot chỉ tạo một điểm; ngày thiếu giữ `null`.
- **AI:** kết quả phân tích tách bằng chứng snapshot có nguồn khỏi các giả thuyết gameplay, kiếm tiền và người chơi. Các giả thuyết cần kiểm chứng bằng nghiên cứu riêng.
- **DeepSeek:** là chức năng gọi theo yêu cầu riêng; không tự chạy khi crawl, mở modal, tải review hay tạo báo cáo. Người dùng phải chọn một chủ đề rồi bấm phân tích. Kết quả được cache theo game, ngữ cảnh, chủ đề và model; nút "Gọi lại API" mới bỏ qua cache.
- **Dẫn chứng DeepSeek:** chọn cửa sổ 7/30/90 ngày; snapshot giữ đúng cửa hàng/quốc gia/loại bảng, review và sự kiện giữ đúng kỳ. Nhận định liên kết tới ID dữ liệu đã gửi và URL gốc nếu có; ID dẫn chứng không tồn tại bị loại bỏ và nhận định thiếu dẫn chứng được ghi thành giả thuyết. Có dẫn chứng không bảo đảm diễn giải AI đúng. Mỗi lần gọi thành công lưu một bản riêng; mở lịch sử không gọi LLM.
- **Giả lập:** dữ liệu tạo bởi nút "Simulate" trong MMP Stream được gắn nhãn **DEMO** và đếm riêng.
- **Steam offline:** khi không gọi được Steam API, giao diện hiển thị `N/A` kèm cảnh báo thay vì số liệu mẫu.
- **Mobile "global":** cả hai crawler mobile đều bỏ qua `global`; không dùng dữ liệu US để đại diện toàn cầu. Dữ liệu Google Play cũ ghi `global` được giữ nguyên để đối chiếu, với `source_country=us`.
- **Google Play:** thứ tự tìm kiếm được lưu là `search_free` / `search_grossing`, hiển thị riêng. Các bản ghi cũ được nhận diện là `search_results` khi nâng cấp schema và cũng bị loại khỏi mô hình tài chính/tín hiệu thị trường.
- **SteamSpy:** mẫu hoạt động không phải BXH bán chạy; không dùng mẫu này cho breakout hay ước tính doanh thu theo rank.
- **LiveOps/tham khảo:** không tự tạo changelog, lịch cập nhật đối thủ hoặc tỷ lệ tăng doanh thu. Creative Spy và Blue Ocean giữ ý tưởng tham khảo, ẩn chỉ số chưa có nguồn xác minh.

**Hiệu chỉnh mô hình:** ở **Cài Đặt → Hiệu Chỉnh Mô Hình**, chọn cửa hàng, quốc gia, loại bảng và nhập doanh thu thật trong kỳ, thứ hạng trung bình đại diện, ngày bắt đầu/kết thúc và URL nguồn. Hệ số trung vị *thật / mô hình* được tính riêng theo (cửa hàng, quốc gia, loại bảng), giới hạn ×0.1–×10; fallback chỉ trong cùng cửa hàng và loại bảng. Điểm mobile/pc cũ chưa tách cửa hàng được giữ riêng, không tự áp dụng sang iOS/Android. Chọn **Dành riêng để kiểm định** để đo MAPE ngoài tập hiệu chỉnh; cùng game và kỳ đo không được dùng đồng thời cho cả hai tập. Chưa có tập kiểm định thì giao diện ghi rõ chưa đánh giá được sai số dự báo.

Tab **Thị Trường → Tín Hiệu Thị Trường** hiển thị: sức khỏe từng nguồn crawl (OK / cũ / lỗi), game **bứt phá bền vững** (tăng hạng đều qua nhiều lần crawl) và **xu hướng thể loại** tuần này so với tuần trước.

---

## 🧪 Kiểm Thử

```powershell
.\.venv\Scripts\pip install -r requirements-dev.txt
.\.venv\Scripts\python -m pytest -q
```

GitHub Actions chạy pytest và kiểm tra cú pháp JavaScript trên mỗi push/PR. Các kiểm thử dùng database tạm và không gửi cảnh báo thật.

---

## 📁 Cấu Trúc Dự Án

```
d:\game-trending-analyzer\
├── run.py / start.bat           # Khởi động Web Dashboard
├── requirements.txt             # Thư viện chạy app
├── requirements-dev.txt         # Thư viện test (pytest)
├── .env.example                 # Mẫu cấu hình (copy thành .env)
├── data/game_trends.db          # SQLite snapshot lịch sử (git-ignored)
├── scripts/                     # crawl_once.py, backup_db.py, install_scheduled_tasks.ps1
├── tests/                       # Pytest: delta rank, mô hình doanh thu, tín hiệu thị trường, smoke test API
└── app/
    ├── main.py                  # Tạo FastAPI app, lifespan (lịch crawl), mount static, gắn routers
    ├── config.py                # Cấu hình + nạp .env
    ├── routers/                 # API chia theo nhóm: market, crawl, settings, watchlist,
    │                            #   mobile_growth, mobile_economy, mmp, steam, studio
    ├── services/
    │   ├── container.py         # Các service singleton dùng chung
    │   └── crawl_service.py     # Khóa chống crawl trùng, cron hằng ngày, crawl bù khi khởi động
    ├── database/db.py           # SQLite schema và truy vấn
    ├── crawlers/                # Steam, App Store, Google Play, Mobile Radar, retry helper
    ├── analytics/               # Các module phân tích (market_signals, revenue_*, gemini_client, ...)
    ├── static/                  # css/app.css + js/*.js chia theo tính năng (core.js nạp đầu, init.js nạp cuối)
    └── templates/index.html     # Giao diện Web Dashboard (TailwindCSS, Chart.js)
```

---

## 📡 REST API Tham Khảo

- `GET /`: Giao diện Web Dashboard.
- `GET /api/overview?target_date=YYYY-MM-DD`: Tổng hợp chỉ số KPI, Top PC, Top Mobile, Rising Games.
- `GET /api/rankings`: Lọc bảng xếp hạng (`platform`, `country`, `ranking_type`, `genre`, `search`, `target_date`, `limit`).
- `GET /api/genres`: Dữ liệu phân bổ thể loại cho biểu đồ.
- `POST /api/crawl`: Kích hoạt crawl dữ liệu mới ngay lập tức.
- `GET /api/crawl/status`: Xem lịch sử và trạng thái crawl gần nhất.
- `POST /api/crawl/retry`: chạy lại nguồn lỗi/thiếu; nhận `source_key` để chọn một nguồn hoặc `android_only=true` để chỉ chạy feed Android.
- `GET /api/report`: Bản tóm tắt thị trường dạng bài viết.
- `GET /api/export/excel`: Tải toàn bộ bảng xếp hạng ra file `.xlsx`.
- `GET /api/export/csv`: Tải bảng xếp hạng ra file `.csv`.
- `GET /api/signals/data-health`: Trạng thái từng nguồn crawl, số ngày có dữ liệu trong 30 ngày.
- `GET /api/signals/sustained-breakouts`: Game tăng hạng bền vững (`window_days`, `platform`, `country`, `min_net_gain`).
- `GET /api/signals/genre-trends`: Tỷ trọng thể loại tuần này vs tuần trước (`platform`, `country`, `top_n_rank`).
- `GET /api/calibration` · `POST /api/calibration` · `DELETE /api/calibration/{id}`: Quản lý điểm doanh thu thật & hệ số hiệu chỉnh.
- `GET /api/game/{game_id}/revenue-history`: Doanh thu/lượt tải **ước tính** theo ngày, kèm `data_quality`.
- `GET /api/game/{game_id}` và `/history`: nhận `platform`, `country`, `ranking_type`, `days`, `target_date` để giữ đúng ngữ cảnh bảng.
- `GET /api/deepseek/topics` · `GET/POST /api/deepseek/config`: danh sách chủ đề và cấu hình DeepSeek, API chỉ trả key đã che.
- `POST /api/deepseek/analyze`: phân tích một game theo chủ đề đã chọn; không gọi tự động và trả `cache_hit` để biết có phát sinh request hay không.
- `GET /api/deepseek/history?game_id=...&platform=...&country=...&ranking_type=...` · `GET /api/deepseek/history/{id}`: xem các bản phân tích và dẫn chứng đã lưu.
- `POST /api/radar/entries` · `PUT /api/radar/entries/{id}`: quản lý thông tin game sắp ra mắt, nguồn và trạng thái xác minh.
- `GET/PUT /api/intelligence/android/source`: cấu hình feed Android (không trả token thô).
- `GET /api/research/game/{game_id}?days=30&platform=mobile_appstore&ranking_type=top_grossing`: các chuỗi quốc gia cùng định nghĩa bảng và mốc sự kiện.
- `POST /api/research/game/{game_id}/events`: thêm mốc với `event_date`, `event_type`, `title`, `source_url` HTTP(S), `notes` tùy chọn.
- `DELETE /api/research/events/{event_id}`: xóa riêng một mốc sự kiện.
- `GET /api/report?period=weekly&target_date=YYYY-MM-DD`: báo cáo 7 ngày kết thúc tại ngày đã chọn.
- `GET /api/intelligence/ideas/{idea_id}/gdd` trả về GDD, danh sách công việc Unity và bản Markdown chưa đánh dấu. Bỏ qua `plan_version` để lấy vòng mới nhất hoặc bản nháp nếu chưa có vòng. Muốn xem vòng cũ, truyền `?plan_version=5` với giá trị lấy từ `rounds[].plan_version` trong chi tiết ý tưởng. Mỗi giá trị là phiên bản sự kiện bắt đầu vòng, có thể khác số thứ tự vòng.
- `GET /api/intelligence/ideas/{idea_id}/unity` xuất ZIP theo `plan_version`. Gửi thêm `version` và `revision` của sổ và chi phí để phát hiện dữ liệu cũ.
- `POST /api/intelligence/ideas/{idea_id}/unity/results` nhận JSON gồm `version`, `plan_version` và `content` là nội dung CSV. Mặc định chỉ xem trước. Gửi lại cùng dữ liệu với `save=true` để ghi toàn bộ kết quả hợp lệ trong một giao dịch.
