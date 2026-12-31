# Những điểm chưa chắc chắn và nguồn cần bổ sung

Rà soát ngày **31/12/2026**. Đây là sổ theo dõi để cập nhật dần khi có nguồn mới. Các công cụ đã có thể kiểm tra và nhập dữ liệu. Các giả thuyết vẫn cần được xác minh bằng nguồn phù hợp.

## Trạng thái và dữ liệu còn thiếu

| Mã | Hạng mục | Đã có | Chưa chắc chắn / cần bổ sung | Cách cập nhật |
|---|---|---|---|---|
| U-REV | Hiệu chỉnh doanh thu | Mẫu CSV trống, xem trước theo phạm vi, kiểm tra kỳ/nguồn/USD, chống trùng và tách tập kiểm định | Chưa có số doanh thu thật được cung cấp trong đợt này. Cần 3–5 game mỗi cửa hàng/quốc gia/loại bảng và game kiểm định riêng; đủ mẫu chưa chứng minh mô hình chính xác | Cài Đặt → Hiệu Chỉnh Mô Hình → nhập CSV |
| U-ALERT | Ngưỡng cảnh báo | Đối chiếu lịch sử 7/14/30 ngày, độ phủ từng BXH và ngưỡng đề xuất khi đủ dữ liệu | Độ phủ hiện tại chưa đủ. Mốc 7 ngày/70% mỗi BXH là quy tắc thận trọng, chưa được kiểm định về khả năng dự báo | Thu thập tiếp BXH đầy đủ; chạy lại phần đối chiếu trong Cấu Hình Cảnh Báo |
| U-CRAWL | Độ phủ và lịch crawl | Đủ 9 BXH và 9 mẫu ngày 31/12 | Kỳ 02–31/12 thiếu 14 ngày, có 3 ngày chưa xác minh. Chưa rõ nguyên nhân từng ngày | Xem Sức Khỏe Dữ Liệu hoặc chạy `scripts/audit_crawl_coverage.py` |
| U-SERVICE | Chạy trước đăng nhập và sao lưu | Bộ chạy độc lập đã sẵn sàng. Khôi phục được bản sao cục bộ ngày 31/12 | Dịch vụ chưa cài. Chưa thử tài khoản LocalService, khởi động lại hoặc sao lưu định kỳ thật | Đối chiếu thời gian khởi động, đăng nhập, nhật ký, trạng thái worker và dữ liệu được khôi phục |
| U-STEAM | Phân loại game Steam | Auto Research ghi 4 lỗi trong 10 lượt mỗi ngày 30 và 31/12 | Nguồn dự phòng chưa chuyển mô tả cho bộ phân loại. Chưa có nội dung phản hồi của từng lượt lỗi để đối chiếu | Ghi nhận lý do thất bại theo từng bước và kiểm tra tỷ lệ phân loại trên dữ liệu mới |
| U-ANDROID | BXH Android | Kiểm tra kết nối thử mọi thị trường/loại bảng đang chọn, không ghi snapshot hoặc bật crawl | Cấu hình hiện chưa có URL/token, tự động tắt. Chưa xác nhận nhà cung cấp, quyền truy cập, tính đúng thứ hạng hay độ ổn định | Bổ sung URL feed CSV, URL nguồn đối chiếu, token nếu cần; kiểm tra rồi lưu cấu hình |
| U-CREATIVE | Hiệu quả mẫu quảng cáo | Thư viện ý tưởng, kịch bản nháp, tài liệu phương pháp từ TikTok/Google có ngày đọc và giới hạn | Chưa có CTR/CVR/CPI đo theo mẫu. Mạng/thể loại gợi ý không phải xác nhận hiệu quả; ưu đãi và gameplay trong mẫu cần đối chiếu | Lưu URL mẫu thực tế qua thư viện creative hiện có; bổ sung báo cáo chiến dịch cùng kỳ và thử nghiệm đối chứng |
| U-NICHE | Creative/Blue Ocean và cơ hội kinh doanh | Thư viện giả thuyết và phương pháp thử nghiệm/benchmark | Chưa có bằng chứng để phân loại ngách xanh/đỏ, cho điểm cạnh tranh, dự báo doanh thu hoặc kết luận đối thủ dễ bị thay thế | Bổ sung tập đối thủ cùng thị trường, nhu cầu người chơi, retention, chi phí UA và doanh thu có nguồn |

Không nhập doanh thu giả, không tự thêm BXH Android thay cho nguồn chưa có. Kiểm tra URL đúng định dạng hoặc đọc được feed không đồng nghĩa xác minh nội dung nguồn.

## U-REV — Quy ước nhập doanh thu

Tải mẫu từ giao diện hoặc `GET /api/calibration/import-template`. Mỗi CSV chỉ chứa một cửa hàng/quốc gia/loại bảng, tối đa 100 dòng. Xem trước xong mới xác nhận nhập; cả lô phải hợp lệ và bộ dữ liệu chưa đổi kể từ lần xem trước.

Các cột gồm `game_title,platform,country,ranking_type,rank,actual_monthly_revenue,currency,period_start,period_end,source,is_validation,player_count,price`; hai cột cuối là tùy chọn.

- `actual_monthly_revenue` là tên cột tương thích cũ, chứa **tổng USD trong kỳ đo**, không tự nhân số liệu ngắn ngày thành doanh thu thật cả tháng. Ngày bắt đầu/kết thúc tính cả hai đầu; kỳ dài 1–366 ngày, đã kết thúc.
- `rank` là hạng trung bình cùng kỳ theo dạng số nguyên mà mô hình hiện nhận. Hệ thống chưa tự tính hoặc xác minh hạng trung bình từ nguồn.
- `source` cần URL HTTP(S); hệ thống kiểm tra định dạng, chưa đối chiếu nội dung nguồn.
- Cần giữ cùng định nghĩa doanh thu giữa các game: gross hay net, IAP hay có ads, trước/sau thuế và phí. Hiện chưa có trường riêng tự phân biệt các định nghĩa này. Không dùng doanh thu toàn cầu để hiệu chỉnh một quốc gia.
- `is_validation=0` là tập hiệu chỉnh; `1` là game kiểm định riêng. Cùng game/cửa hàng/loại bảng không được nằm trong cả hai tập, kể cả khác kỳ/quốc gia.
- Chống trùng theo tên game chuẩn hóa và kỳ đo. Tên khác ngôn ngữ, alias hay đổi tên có thể chưa nhận ra là cùng game; cần người nhập đối chiếu.
- Chỉ số sai số trên tập nhỏ hoặc do bạn chọn có thể không đại diện game/ngày ngoài mẫu. Các điều kiện sẵn sàng dữ liệu không phải chứng nhận độ chính xác.

## U-ALERT — Kết quả quan sát hiện tại

Đối chiếu lại ngày **31/12/2026** trên SQLite chỉ đọc với cửa sổ bền vững 7 ngày. Trong kỳ **18–31/12**, 9 BXH có **54/126** cặp ngày/BXH đủ so sánh (42,9%), tập trung vào 6 ngày. Chưa có cửa sổ bền vững nào đủ 7 ngày. Công cụ chưa đề xuất thay ngưỡng.

### Mốc trước đó

Đọc SQLite bằng `mode=ro` ngày 30/12/2026, sau lượt crawl kiểm chứng. Phần đối chiếu không ghi DB hoặc cấu hình:

| Cửa sổ | Phạm vi | Cặp ngày/BXH đủ | Độ phủ | Ngày có ít nhất một cặp | Cửa sổ bền vững đủ |
|---|---|---|---|---|---|
| 17–30/12/2026 | 9 BXH đã quan sát | 45/126 | 35,7% | 5 | 0 |
| 01–30/12/2026 | 9 BXH đã quan sát | 63/270 | 23,3% | 7 | 0 |

Snapshot mới nhất tại lần kiểm tra: **30/12/2026**. Kết quả là **chưa đề xuất thay ngưỡng**. Bảng thiếu ngày, crawl lỗi, không xác nhận đủ Top N, đổi nhà cung cấp hoặc dữ liệu Search/SteamSpy không được coi là bằng chứng không có biến động. Bản đối chiếu cục bộ: `data/logs/alert_coverage_2026-12-30_after.json`.

Các giới hạn của đối chiếu:

- Chỉ bao phủ BXH từng có snapshot hoặc lịch sử chạy trong kỳ; nguồn chưa từng thu thập không nằm trong mẫu.
- Lượng tin mô phỏng tính riêng mỗi kênh, giả định gửi thành công một lượt mỗi ngày. Lịch chạy thực tế, giới hạn gửi, lỗi mạng và trạng thái chống trùng có thể làm số thực khác.
- Đủ lịch sử cho phép so sánh lượng tín hiệu trong mẫu; chưa chứng minh cảnh báo có giá trị kinh doanh hay dự báo được game thành công.

## U-CRAWL — Kết quả rà soát và phần chưa xác minh

Đối chiếu ngày **31/12/2026** bằng `scripts/audit_crawl_coverage.py --days 30 --end-date 2026-12-31`. Kỳ 02–31/12 có dữ liệu trong 16/30 ngày. Trong 270 tổ hợp ngày/BXH có 117 đầy đủ, 27 chưa xác minh và 126 thiếu. Ba ngày chưa xác minh là 03, 04 và 07/12. Ngày 01/12 đã ra khỏi cửa sổ thống kê. Ngày 31/12 thu được 730 bản ghi từ 9 BXH và 9 mẫu. Báo cáo cơ hội 25–31/12 chỉ có 3/7 ngày đối chiếu được với ngày liền trước.

### Mốc trước đó

Audit kỳ **01–30/12/2026** sau crawl thực tế ngày 30/12:

- Có snapshot trong 16/30 ngày. Còn 14 ngày không có snapshot: 02, 05–06, 09, 12–13, 16–20 và 26–28/12. Thiếu snapshot/log không đủ kết luận máy tắt, chưa đăng nhập, tác vụ chưa chạy hay nguồn không truy cập được.
- Theo cấu hình hiện tại, 9 BXH mỗi ngày tạo 270 tổ hợp ngày/BXH: **108 đầy đủ, 36 chưa xác minh, 126 thiếu**. Các bảng chưa xác minh thuộc ngày 01, 03, 04 và 07/12; có snapshot nhưng không có manifest xác nhận đầy đủ. Không tự tạo lại chứng nhận cho lịch sử này.
- Ngày 30/12 có **738 bản ghi**, gồm 9 BXH đủ Top 50 và 9 mẫu khám phá đã thu thập. Steam activity và Google Play Search vẫn là mẫu; hai mẫu Google Play chỉ có 29 mục không bị coi là BXH thiếu Top 30. Feed BXH Android bên ngoài chưa được cấu hình.
- Tác vụ crawl Windows đã bật lại: hai mốc 06:00/18:00, thử nguồn chưa đủ mỗi giờ và sau đăng nhập 1 phút. Crawl cần mạng; backup cục bộ vẫn được phép chạy khi không có mạng. Cả hai tác vụ chỉ chạy khi đã đăng nhập Windows. Lịch mới cần quan sát qua nhiều ngày và các lần bỏ lỡ giờ để xác nhận độ ổn định.
- Lượt crawl trực tiếp kết thúc với mã 0, 18/18 nguồn đã thu; tác vụ Windows lúc 14:00 ngày 30/12 cũng trả mã 0 và bỏ qua đúng các nguồn đã đủ. API sức khỏe trả `healthy`, 18 nguồn đạt yêu cầu. Backup vẫn bật, lịch kế tiếp 03/01/2027 lúc 12:00; chưa xác nhận một lượt backup tự động đã chạy.
- Auto Research đã bật từ trước, hoàn tất 10 lượt tra cứu, 4 lượt lỗi. Nhật ký ghi `ConnectTimeout` ở Steam Store và lỗi `ValueError` khi phân tích một số game Steam; các bảng rank/CCU vẫn đầy đủ. Chưa xác minh nguyên nhân chi tiết hoặc độ kéo dài của lỗi mô tả; không coi các game lỗi là đã phân loại thành công.

Chạy lại audit chỉ đọc bằng `.\.venv\Scripts\python.exe scripts/audit_crawl_coverage.py --days 30`. Kết quả đối chiếu với **cấu hình nguồn hiện tại**, chưa có lịch sử cấu hình đủ để biết chính xác từng nguồn được kỳ vọng từ ngày nào. `chart_runs` lưu kết quả cuối của từng nguồn/ngày, chưa giữ mọi lần thử. Các bản audit trước/sau lưu cục bộ ở `data/logs/coverage_2026-12-30_before.json` và `data/logs/coverage_2026-12-30_after.json`.

## U-SERVICE — Kiểm tra ngày 31/12/2026

- Kiểm tra Python 3.12.10 riêng và WinSW 2.15.0 thành công. Lệnh `--check` đã đối chiếu phiên bản các thư viện, đường dẫn và phụ thuộc. Cả hai lệnh `-Preview` và `-Status` nhận diện bộ chạy đã sẵn sàng. Dịch vụ chưa được đăng ký, phiên làm việc thiếu quyền quản trị. Hai tác vụ cũ vẫn bật.
- Đã thử khởi động, ghi trạng thái, chống trùng và dừng worker bằng Python riêng với crawl giả và SQLite tạm. Đã chạy sao lưu thủ công trên DB thật, khôi phục `data/backups/game_trends_2026-12-31_094318.db` vào tệp tạm, kiểm tra `PRAGMA integrity_check` đạt và đọc được 19.311 dòng trong `snapshots`, gồm 730 dòng ngày 31/12. Chưa có bằng chứng tác vụ sao lưu tự động đã chạy thành công.
- Bộ kiểm thử dự án đạt 474 ca. Phần cài, gỡ, cấp quyền và phục hồi tác vụ dùng mô phỏng Windows. Sau khi triển khai, cần xác nhận dịch vụ hoạt động trước lúc đăng nhập, đọc được cấu hình, ghi được SQLite và tạo bản sao đúng kỳ. Tín hiệu hoạt động chỉ xác nhận tiến trình còn chạy. Kết quả thu thập cần đối chiếu riêng với nhật ký và dữ liệu.

## U-STEAM — Lỗi mô tả khi chạy Auto Research

Ngày 30 và 31/12/2026 đều ghi nhận 4 lỗi trên 10 lượt tra cứu. Nhật ký `data/logs/crawl_2026-12.log` có `ConnectTimeout` từ `appdetails` và `ValueError` ở bước nghiên cứu. Trong mã hiện tại, `_steam_browse_metadata` không trả trường `description`. Khi dùng nhánh này, Auto Research truyền chuỗi rỗng cho bộ phân loại vốn yêu cầu tối thiểu 20 ký tự. Nhật ký chưa lưu nội dung phản hồi để xác minh từng trường hợp. Cần đối chiếu khả năng cung cấp mô tả của nguồn dự phòng và tách lỗi kết nối, phản hồi thiếu dữ liệu và lỗi phân loại. Các lỗi tra cứu này được tính riêng với độ phủ BXH Steam.

## U-REPORT — Giới hạn của bản PDF tuần

PDF dùng cùng dữ liệu tổng hợp với báo cáo tuần, có thêm audit theo cấu hình nguồn hiện tại. Những ngày có snapshot nhưng thiếu manifest vẫn ghi là chưa xác minh; số ngày có quan sát không đồng nghĩa có đủ BXH. So sánh vào/rời Top dùng lần thu thập cuối mỗi kỳ, có ghi ngày và lý do bỏ qua; một số lịch sử chính thức cũ đủ Top 50 vẫn có thể được so sánh theo quy tắc tương thích hiện có. PDF không chứng nhận nguồn hoặc độ chính xác doanh thu và không tạo số liệu cho ngày trống.

Danh sách biến động trong PDF giới hạn 10 vị trí cho từng nhóm vào/rời Top, có ghi tổng số; các vị trí quốc gia/loại bảng khác nhau được giữ riêng. Font nhúng hỗ trợ tiếng Việt, Nhật, Hàn và Trung theo bộ Noto CJK gốc; ký tự ngoài bộ font hiển thị dưới dạng mã `[U+...]` và có chú thích. Chức năng gửi PDF qua Discord/Telegram chưa được tích hợp.

## U-ANDROID — Điều kiện xác nhận nguồn

Feed nhận CSV, có thể dùng Bearer token. Nguồn trả JSON cần bộ chuyển đổi trước khi sử dụng. Kiểm tra thử chỉ đọc bảng **hôm nay** theo từng quốc gia/loại bảng và Top N đã chọn; feed phải cung cấp đúng ngày, đủ rank 1–N và không trùng game/rank.

Cần xác nhận thêm: độ trễ công bố, múi giờ/ngày thống kê, phạm vi quốc gia/cửa hàng, cách định nghĩa Top Free/Top Grossing, quyền sử dụng và khả năng truy cập nhiều ngày liên tiếp. Kiểm tra thành công một lần không trả lời được các điểm này.

## U-CREATIVE / U-NICHE — Nguồn hiện có và cách bổ sung

Danh mục có thể cập nhật: [`app/analytics/reference_sources.json`](app/analytics/reference_sources.json). Đã mở và đọc đối chiếu bốn trang chính thống ngày 30/12/2026; cả bốn trả HTTP 200 tại thời điểm kiểm tra. Mỗi nguồn ghi rõ phần nó hỗ trợ và phần nó không chứng minh.

- TikTok: cấu trúc và cách thử creative.
- Google Play: thử nghiệm trang store và cách diễn giải kết quả.
- Apple: đối chiếu chỉ số theo nhóm ứng dụng tương đồng và giới hạn số tổng hợp.

Đây là **nguồn phương pháp**. Không có benchmark hiệu quả riêng cho năm mẫu creative hoặc sáu ý tưởng ngách trong ứng dụng. Việc có thêm tài liệu không tự bật số CTR/CVR/CPI, điểm doanh thu hoặc phân loại cơ hội.

Khi có nguồn mới:

1. Ghi URL/file gốc, đơn vị cung cấp, ngày xuất bản và ngày đối chiếu. Với số liệu cần lưu kỳ đo, quốc gia, cửa hàng, mạng quảng cáo, mẫu quan sát, định nghĩa chỉ số và mẫu số.
2. Ghi kết luận được nguồn hỗ trợ cùng giới hạn; tách số quan sát, ước tính từ bên thứ ba và giả thuyết. Nếu chỉ quan sát quảng cáo đang chạy thì chưa suy ra nó sinh lời.
3. Nếu bổ sung tài liệu phương pháp, thêm mục trong `reference_sources.json`: `id` duy nhất, `title`, `publisher`, `url`, `reviewed_on`, `kind=official_methodology`, `tools` (`creative`/`blue_ocean`), `supports`, `does_not_support`. Giao diện đọc danh mục khi tải lại tab, không cần sửa JS.
4. Nếu bổ sung dữ liệu đo thật, giữ bản gốc và liên kết đến creative/ngách/kỳ cụ thể để phát triển luồng đo tương ứng; chưa gắn số tổng hợp cho từng mẫu khi không có liên kết. Hiện chưa có luồng nhập benchmark chiến dịch cho các thẻ tham khảo.
5. Cập nhật dòng tương ứng trong sổ này với bằng chứng và phần còn thiếu. Chạy `python -m pytest -q tests/test_reference_sources.py` sau khi sửa danh mục.

Mẫu ghi nhận lần cập nhật tiếp theo:

```text
Mã hạng mục: U-...
Nguồn / file gốc:
Ngày xuất bản / ngày đối chiếu:
Phạm vi / kỳ đo / định nghĩa chỉ số / cỡ mẫu:
Điều nguồn chứng minh:
Điều vẫn chưa chắc chắn:
Thay đổi được phép áp dụng vào dashboard:
```
