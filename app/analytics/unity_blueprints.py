"""Original prototype suggestions for the experiments in design_radar.DESIGNS."""
from typing import NamedTuple


class Blueprint(NamedTuple):
    component: str
    controls: str
    finish: str
    variant_a: str
    variant_b: str
    check: str
    measurement: str
    # A metric may need several layouts even when the prototype reuses one scene.
    setup: str = ''


BLUEPRINTS = {
    'Merge': Blueprint(
        'MergeBoard', 'Kéo hai giọt cùng cấp vào một ô để tạo giọt lớn hơn. Thả giọt đủ cấp lên đảo khô.',
        'Đảo hồi sinh khi nhận đủ nước. Báo kẹt nếu hết ô và hết nước đi.', 'Bàn 4×4', 'Bàn 5×5',
        'Ghép đúng thay hai giọt bằng một giọt cấp kế tiếp. Thả sai giữ nguyên bàn.',
        'Đếm lượt hợp lệ tới lần giao nước đầu tiên. Tách riêng ván chưa giao được.'),
    'Puzzle': Blueprint(
        'LetterSorter', 'Kéo thư dưới đèn để đọc dấu mực rồi thả vào đúng hòm.',
        'Thư sai quay về bàn. Qua màn khi đã phát hết thư.', 'Hai màu mực', 'Ba màu mực',
        'Dấu chỉ hiện trong vùng sáng. Hòm sai không nhận thư và không tăng số thư đã phát.',
        'Chia số người qua đủ ba màn không mở gợi ý cho số người bắt đầu chuỗi ba màn.',
        'Dùng lại một scene với ba bố cục thư liên tiếp. Ghi số màn đã qua và số lần mở gợi ý trong cả chuỗi.'),
    'Match-3': Blueprint(
        'BellGrid', 'Vuốt đổi hai nốt kề nhau để tạo hàng từ ba nốt giống nhau và rung chuông.',
        'Đánh thức đủ chim để thắng. Hết lượt thì tổng kết.', 'Thưởng ngay khi tạo chuỗi', 'Thưởng cuối lượt',
        'Đổi không tạo hàng phải hoàn lại. Nốt rơi tạo chuỗi tiếp chỉ nhận thưởng một lần.',
        'Đếm các lần xóa hàng sau mỗi lần đổi hợp lệ, kể cả chuỗi do nốt rơi. Cộng theo ván.'),
    'Idle': Blueprint(
        'HarborFlow', 'Chạm chia năng lượng cho buồm và kho. Dùng hàng thu được để nâng cấp cảng.',
        'Hiện thời gian khi mua nâng cấp đầu tiên.', 'Tự động sau hai chuyến', 'Tự động sau bốn chuyến',
        'Mỗi chuyến chỉ cộng hàng một lần. Nút nâng cấp bị khóa khi thiếu hàng.',
        'Tính giây chơi từ lúc nhận điều khiển đến lần mua đầu. Loại thời gian tạm dừng.'),
    'Simulation': Blueprint(
        'RepairQueue', 'Kéo một trong hai thợ vào sao cần sửa. Màu sao cho biết độ nóng còn lại.',
        'Hết 90 giây thì khóa phân công và tổng kết đơn đã xong.', 'Xếp hàng thủ công', 'Xếp hàng tự động',
        'Một thợ chỉ sửa một sao cùng lúc. Đơn dở dang khi hết giờ không được cộng.',
        'Đếm mã đơn hoàn tất duy nhất trong 90 giây của từng ca.'),
    'Survival': Blueprint(
        'TideBridge', 'Kéo nhân vật nhặt gỗ trôi. Chạm mép đảo để đặt ván nối sang vùng cao.',
        'Sống qua ba đợt nước dâng để thắng. Chìm khi đứng ngoài vùng an toàn.',
        'Nước dâng chậm', 'Nước dâng nhanh',
        'Mỗi tấm ván đặt xuống tiêu tốn một khúc gỗ. Nhân vật trên cầu an toàn khi nước qua đảo cũ.',
        'Chia số ván sống hết đợt ba cho tổng số ván đã bắt đầu.'),
    'Runner': Blueprint(
        'WindLane', 'Vuốt ngang để đổi làn trên mái. Nhận hàng làm gió đổi hướng theo mũi tên báo trước.',
        'Về đích với kiện hàng hoặc rơi khỏi mái. Cho chơi lại ngay.', 'Báo gió trước 1 giây', 'Báo trước 2 giây',
        'Một lần vuốt chỉ đổi một làn. Hướng gió khi đẩy phải khớp mũi tên.',
        'Trong nhóm người rơi lần đầu, tính tỷ lệ bấm chơi lại ngay trên màn kết quả.'),
    'Shooter': Blueprint(
        'BeaconBeam', 'Kéo để xoay đèn biển, thả để chiếu tia qua phao phản xạ về phía tàu.',
        'Tàu tiến một chặng khi tia phản xạ chạm đích. Tổng kết sau 10 lần bắn.',
        'Ẩn đường ngắm', 'Hiện đường ngắm',
        'Tia bật đúng góc tại phao. Một phát chạm nhiều collider của tàu chỉ tính một lần trúng.',
        'Đếm phát trúng trong 10 phát đầu và chia cho 10. Ghi riêng lượt bỏ dở trước phát thứ 10.'),
    'Tower Defense': Blueprint(
        'ReefFan', 'Chạm ô trống để đặt quạt và xoay luồng rác ra khỏi rạn san hô.',
        'Tính một đợt thành công khi san hô còn sức sống. Kết thúc khi vỡ đê hoặc hết đợt.',
        'Khóa vị trí quạt trong đợt', 'Cho dời quạt trong đợt',
        'Chỉ rác trong vùng thổi đổi hướng. Mỗi vật lọt qua chỉ trừ sức sống một lần.',
        'Ghi số đợt đã bảo vệ trọn vẹn trước khi kết thúc ván.'),
    'Roguelike': Blueprint(
        'FoldMap', 'Chọn nếp gấp sau mỗi phòng để đổi đường đi và nhận kỹ năng tương ứng.',
        'Thoát khỏi tháp để thắng. Hết sinh lực thì kết thúc lượt.', 'Hai nếp gấp', 'Ba nếp gấp',
        'Chọn một nếp chỉ nhận một kỹ năng và luôn mở được đường tới phòng kế.',
        'Ghi số phòng đã rời thành công theo từng lượt, bỏ phòng đang chơi khi thua.'),
    'MOBA': Blueprint(
        'CanalGate', 'Chạm điểm đến để tranh van nước với bot. Giữ van để tưới vườn của mình.',
        'Vườn nào đầy nước trước sẽ thắng.', 'Một đường', 'Hai đường',
        'Van chỉ cấp nước cho bên đang chiếm. Chuyển chủ phải ngừng dòng nước cũ.',
        'Sau trận đầu, hỏi cách thắng trước khi giải thích. Tính tỷ lệ người trả lời đúng trong số đã hỏi.'),
    '4X': Blueprint(
        'LichenMap', 'Chọn ô đá liền kề và tiêu ánh sáng để mở rộng thuộc địa địa y.',
        'Đến vùng đá thứ hai để thắng. Báo kẹt khi hết phương án mở rộng.', 'Hiện toàn bản đồ', 'Có sương mù',
        'Chỉ ô hợp lệ mới tiêu ánh sáng. Mở vùng mới đúng một lần khi vượt ranh giới.',
        'Đếm lượt đến lần đầu chiếm ô thuộc vùng hai và ghi riêng số ván kẹt.'),
    'Gacha': Blueprint(
        'LeafAlbum', 'Dùng vé miễn phí để nhận lá theo mùa rồi xếp vào bộ sưu tập.',
        'Hiện kết quả khi đủ bộ đầu tiên hoặc hết vé.', 'Chọn một trong ba lá', 'Nhận một lá ngẫu nhiên',
        'Mỗi vé cho đúng một lá. Lá trùng không lấp ô của lá còn thiếu.',
        'Tính tỷ lệ người hoàn thành bộ đầu trong cùng hạn mức vé miễn phí.'),
    'Sort': Blueprint(
        'ParcelSlots', 'Chạm kiện rồi chạm ô đích. Dùng ô trống làm nơi tạm giữ khi đổi nhóm.',
        'Sáng đèn khi mọi kiện đã vào nhóm đúng ký hiệu. Cho hoàn tác nếu kẹt.', 'Một ô tạm', 'Hai ô tạm',
        'Ô đầy từ chối kiện mới. Hoàn tác trả đúng kiện về ô trước và giữ nguyên tổng số kiện.',
        'Mỗi lần khôi phục thành công tăng bộ đếm một lần. Ghi cả màn hoàn thành với 0 lần hoàn tác.'),
    'Block Puzzle': Blueprint(
        'TileGrid', 'Kéo khối lên lưới nhà kính 6×6. Chạm để xoay trước khi đặt.',
        'Xóa hàng kín và tổng kết khi không còn cách đặt khối.', 'Xoay tự do', 'Xoay một lần mỗi lượt',
        'Từ chối ô chồng hoặc ngoài lưới. Đặt kín hai hàng cùng lúc phải tính cả hai.',
        'Cộng số hàng được xóa trong từng ván, kể cả khi xóa nhiều hàng trong một lượt.'),
    'Word Puzzle': Blueprint(
        'SealWord', 'Chạm các con dấu theo thứ tự để giải mật thư. Chạm lại để gỡ dấu cuối.',
        'Từ đúng đầu tiên mở khóa thư và dừng đồng hồ.', 'Gợi ý chữ đầu', 'Gợi ý bằng hình',
        'Không dùng trùng một con dấu. Từ sai vẫn cho sửa và đồng hồ chạy tiếp.',
        'Ghi số giây từ lúc hiện bộ dấu đến từ đúng đầu tiên. Đánh dấu riêng lượt bỏ dở.'),
    'Solitaire': Blueprint(
        'CardColumns', 'Chạm lá trên cùng có số liền trước hoặc sau lá đích. Rút lá khi bí.',
        'Thắng khi dọn hết ba cột. Thua khi cạn bài rút và hết nước đi.', 'Xem trước một lá', 'Xem trước hai lá',
        'Chỉ lá trên cùng mới chọn được. Đánh sai giữ nguyên bài đích và các cột.',
        'Chia số lần dọn hết bàn cho số ván bắt đầu trên cùng bộ bài.'),
    'Auto Battler': Blueprint(
        'RobotFormation', 'Kéo ba robot vào ô bảo vệ vườn rồi chạm bắt đầu để xem giao tranh tự động.',
        'Khi một đội bị hạ, hiển thị kết quả và cho xếp lại.', 'Ẩn hướng đánh của địch', 'Hiện hướng đánh của địch',
        'Mỗi ô chứa tối đa một robot. Khóa đội hình khi giao tranh bắt đầu.',
        'Sau mỗi trận thua có chơi lại, so sánh các ô xuất phát để tính tỷ lệ đổi đội hình.'),
    'Battle Royale': Blueprint(
        'IceArena', 'Chạm để nhảy sang tảng băng kề bên và tránh ô báo sắp chìm khi đua với ba bot.',
        'Thắng nếu còn lại cuối cùng. Rơi xuống nước thì dừng tính giờ.', 'Báo trước 1 giây', 'Báo trước 3 giây',
        'Ô chìm mất va chạm đúng lúc với cả người chơi và bot. Không thể đáp xuống ô đã chìm.',
        'Ghi số giây từ lúc được di chuyển tới lúc rơi hoặc thắng ván.'),
    'Social Deduction': Blueprint(
        'KeyWitness', 'Chạm một trong ba nhân vật để hỏi rồi chọn người nghi giấu chìa khóa.',
        'Khóa phiếu và tiết lộ người giữ chìa sau lần chọn đầu.', 'Một câu hỏi', 'Hai câu hỏi',
        'Chỉ trừ lượt khi hiện câu trả lời. Không thể sửa phiếu sau khi xem đáp án.',
        'Ghi lựa chọn sau câu hỏi đầu ở cả hai bản. Chia số lựa chọn đúng cho tổng số lựa chọn tại mốc đó.'),
}
