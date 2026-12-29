# Radar • Prototype Unity

## Chạy thử

1. Giải nén toàn bộ vào một thư mục mới. Mở thư mục chứa Assets, Packages và ProjectSettings bằng Unity 2022.3.62f3.
2. Sau khi Unity biên dịch, nếu scene chưa mở, chọn **Tools → Radar → Open Prototype**. Lần đầu công cụ tạo scene, prefab và cấu hình trong Assets/Playtest. Các lần mở sau giữ nguyên nội dung đã có.
3. Bấm Play. Chọn biến thể, màn chơi rồi thao tác trên bàn. Đổi màn, đổi biến thể, chơi lại hoặc thoát khi ván còn dang dở sẽ ghi nhận ván bỏ dở kể từ thao tác hợp lệ đầu tiên.

## Cách chơi

- **Xưởng mây** • Kéo hoặc chọn hai giọt bằng nhau liền cạnh để ghép. Dời giọt đến ô trống để sắp xếp lại. Giao giọt đạt mục tiêu bằng nút Tưới đảo. Mỗi lần di chuyển, ghép hoặc giao hợp lệ tính một lượt.
- **Kho chuyển phát** • Chuyển kiện sai cột vào ô tạm. Lấp ô trống bằng kiện đúng chữ. Đếm mỗi lần hoàn tác thành công.
- **Nhà kính** • Kéo khối từ khay hoặc chọn ô góc trên trái của khối. Xoay khi cần. Mỗi hàng ngang kín được xóa và cộng một điểm. Ván kết thúc khi khối tiếp theo hết chỗ đặt với số lần xoay còn lại.

## Dữ liệu thử nghiệm

GDD.md chứa giả thuyết và nhật ký lúc xuất. Assets/Trial.json mô tả mẫu khi khởi tạo. Mã gameplay thực thi luật có sẵn cho cơ chế đã chọn. Hãy đối chiếu các thay đổi tự viết trong GDD với luật của mẫu trước khi thử.

Mỗi phiên Play có một tệp CSV trong **Playtests** ở thư mục gốc project. Với bản build, xem thư mục Playtests trong Application.persistentDataPath. Đường dẫn đầy đủ hiện ở Console. Cột seconds tính từ thao tác hợp lệ đầu. Không gửi dữ liệu qua mạng.

Trong Sổ ý tưởng, mở đúng vòng đang thử và chọn tệp CSV để xem trước rồi lưu. Chỉ nhập khi KPI của vòng khớp chỉ số mẫu. Sổ lấy trung bình ván hoàn thành theo phiên bản và màn của từng lần nhập, bỏ qua ván đã lưu và ván bỏ dở. Với bản nháp, KPI tùy chỉnh hoặc vòng đã đóng, dùng CSV để tự phân tích. Nếu đổi cách tính điểm trong mã, hãy ghi kết quả thủ công.
