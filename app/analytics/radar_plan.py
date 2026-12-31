"""Five-day design suggestions for the Radar, separate from team estimates and scoring."""

from app.analytics.design_radar import DESIGNS
from app.analytics.unity_blueprints import BLUEPRINTS


# Editorial judgments about the proposed offline slice, not the complete genre.
# Low = local rules, medium = linked states or timing, high = cascading rules,
# paths or multiple autonomous actors. These labels do not estimate person-days.
_PROFILES = {
    'Merge': ('Xưởng mây', 'Vừa',
              'Sau mỗi lần ghép, cần kiểm tra cả ô trống, cặp còn ghép được và giọt có thể giao.'),
    'Puzzle': ('Bưu điện đêm', 'Vừa',
               'Phải giữ đúng số lần mở gợi ý khi đổi bố cục thư qua ba màn liên tiếp.'),
    'Match-3': ('Vườn chuông', 'Cao',
                'Các nốt rơi có thể tạo chuỗi mới. Cần xử lý hết chuỗi trước khi nhận lượt đổi tiếp theo.'),
    'Idle': ('Cảng gió', 'Vừa',
             'Đồng hồ, hàng trong kho và chế độ tự động phải cùng dừng và chạy lại đúng lúc.'),
    'Simulation': ('Trạm sửa sao', 'Vừa',
                   'Hai thợ có thể nhận việc cùng lúc. Cần tránh tính trùng một đơn khi hết ca.'),
    'Survival': ('Đảo triều', 'Vừa',
                 'Việc đặt ván, trừ gỗ và cập nhật vùng an toàn phải khớp lúc nước dâng.'),
    'Runner': ('Chuyển phát trên mái', 'Vừa',
               'Cần đồng bộ mũi tên báo gió với lúc đẩy nhân vật, kể cả khi người chơi đang đổi làn.'),
    'Shooter': ('Đèn biển', 'Vừa',
                'Đường ngắm và tia bắn phải phản xạ cùng góc, mỗi phát chỉ được tính trúng một lần.'),
    'Tower Defense': ('Đê san hô', 'Cao',
                      'Nhiều luồng gió có thể chồng lên nhau và đổi đường đi của cả đợt rác.'),
    'Roguelike': ('Tháp giấy', 'Cao',
                  'Từng nếp gấp vừa đổi kỹ năng vừa thay đường đi. Mọi nhánh phải còn lối sang phòng sau.'),
    'MOBA': ('Kênh đào', 'Cao',
             'Bot phải chọn đường tới van và đổi mục tiêu khi quyền kiểm soát dòng nước thay đổi.'),
    '4X': ('Địa y', 'Vừa',
           'Phải tính lại các ô liền kề có thể chiếm sau mỗi lượt tiêu ánh sáng.'),
    'Gacha': ('Bảo tàng lá', 'Thấp',
              'Chỉ cần quản lý vé và các ô trong một bộ lá. Lá trùng vẫn tiêu đúng một vé.'),
    'Sort': ('Kho hàng ký hiệu', 'Thấp',
             'Mỗi lần chuyển chỉ đổi hai ô. Hoàn tác phải khôi phục đúng cả ô nguồn và ô đích.'),
    'Block Puzzle': ('Nhà kính ghép gạch', 'Vừa',
                     'Cần kiểm tra khối sau khi xoay và xóa đồng thời mọi hàng vừa kín.'),
    'Word Puzzle': ('Mật thư con dấu', 'Thấp',
                    'Một đáp án cố định cho phép kiểm tra từng dấu và trả lại dấu cuối khi sửa từ.'),
    'Solitaire': ('Ba cột bài', 'Vừa',
                  'Phải kiểm tra cả lá đầu cột lẫn bộ bài rút trước khi kết luận hết nước đi.'),
    'Auto Battler': ('Đội robot giữ vườn', 'Cao',
                     'Cần xử lý nhiều robot chọn mục tiêu cùng lúc và lưu đội hình gốc trước giao tranh.'),
    'Battle Royale': ('Đường đua băng tan', 'Cao',
                      'Ba bot và người chơi phải cùng mất chỗ đáp đúng lúc một tảng băng chìm.'),
    'Social Deduction': ('Ai giấu chìa khóa?', 'Thấp',
                         'Với ba lời khai viết sẵn, chỉ cần quản lý lượt hỏi và khóa lựa chọn đầu tiên.'),
}


def unity_scope_level(capacity, effort):
    if capacity <= 2 or (effort and effort > capacity):
        return 'single'
    return 'pair' if capacity <= 5 else 'levels'


def build_plan(mechanic, capacity, effort):
    """Plan a single contributor's five-day trial without filling in missing effort."""
    title, difficulty, reason = _PROFILES[mechanic]
    blueprint = BLUEPRINTS[mechanic]
    metric = DESIGNS[mechanic][4]
    budget = min(capacity, 5)
    single = unity_scope_level(budget, effort) == 'single'
    if effort is None:
        limit = f'Chưa ước tính. Kiểm tra xem khối lượng có vừa {budget} ngày công không.'
    elif effort > budget:
        limit = f'Ước tính {effort} ngày công vượt mức {budget}. Giảm phạm vi và ước tính lại trước khi làm.'
    else:
        limit = f'Ước tính {effort} ngày công trong hạn mức {budget}.'

    measurement = blueprint.measurement
    if single:
        playtest = f'Chỉ thử bản A · {blueprint.variant_a}. Ghi từng ván và chỗ người chơi bị kẹt.'
        if mechanic == 'Social Deduction':
            measurement = 'Ghi lựa chọn sau câu hỏi đầu. Chia số lựa chọn đúng cho tổng số lựa chọn tại mốc đó.'
    else:
        playtest = (f'A · {blueprint.variant_a}. B · {blueprint.variant_b}. '
                    'Giữ nguyên các điều kiện khác và ghi từng ván theo bản.')
    steps = [
        ('Chốt phép thử', f'Kiểm tra nhãn {mechanic} qua cách chơi của game tham khảo. '
                          f'Chốt ngưỡng và chiều so sánh cho “{metric}”.'),
        ('Dựng vòng chơi', blueprint.controls),
        ('Kiểm tra luật', ' '.join(filter(None, (blueprint.check, blueprint.finish, blueprint.setup)))),
        ('Chơi thử bản A' if single else 'Chơi thử A/B', playtest),
        ('Đối chiếu kết quả', 'Kiểm tra số ván và lượt bỏ dở. So KPI với ngưỡng đã chốt để quyết định '
                              'tiếp tục, sửa rồi thử lại hoặc dừng.'),
    ]
    return dict(title=title, difficulty=difficulty, reason=reason,
                constraint='Lịch 5 ngày gợi ý cho một người. ' + limit,
                days=[dict(day=i, title=name, task=task) for i, (name, task) in enumerate(steps, 1)],
                measurement=measurement)
