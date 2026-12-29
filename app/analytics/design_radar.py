"""Observed Top 50 density and design hypotheses. No external AI requests."""
from collections import defaultdict
from datetime import timedelta

from app.analytics.gameplay_classifier import mechanic_labels
from app.database.db import get_db_connection
from app.database.rank_changes import chart_usable_sql


# Loop, progression, return incentive, original experiment, evaluation metric.
DESIGNS = {
    'Merge': ('Ghép vật phẩm → hoàn tất đơn', 'Mở chuỗi vật phẩm', 'Đơn hàng theo ngày',
              'Xưởng mây: ghép giọt mưa để tưới các đảo khô. Thử giới hạn bàn 4×4 và 5×5.', 'Số lượt đến đơn đầu tiên'),
    'Puzzle': ('Tìm quy luật → giải màn', 'Thêm một ràng buộc mỗi cụm màn', 'Câu đố hằng ngày',
               'Bưu điện đêm: phân thư theo dấu mực chỉ hiện dưới đèn. Thử 2 hoặc 3 màu mực.', 'Tỷ lệ giải 3 màn không cần gợi ý'),
    'Match-3': ('Đổi ô → tạo chuỗi', 'Mở ô đặc biệt', 'Thử thách chuỗi dài',
                'Vườn chuông: ghép ba nốt để đánh thức chim. Thử thưởng chuỗi ngay hoặc cuối lượt.', 'Số chuỗi mỗi ván'),
    'Idle': ('Thu tài nguyên → tái đầu tư', 'Tự động hoá từng trạm', 'Thu nhập khi quay lại',
             'Cảng gió: chia năng lượng giữa cánh buồm và kho hàng. Thử mở tự động sau 2 hoặc 4 chuyến.', 'Thời gian đến nâng cấp đầu'),
    'Simulation': ('Phân bổ nguồn lực → xử lý nhu cầu', 'Mở thêm trạm', 'Mục tiêu theo ca',
                   'Trạm sửa sao: điều phối hai thợ theo độ nóng của sao. Thử xếp hàng thủ công và tự động.', 'Số đơn hoàn tất trong 90 giây'),
    'Survival': ('Né nguy hiểm → thu tài nguyên', 'Chọn kỹ năng sau mỗi đợt', 'Kỷ lục cá nhân',
                 'Đảo triều: dựng cầu bằng gỗ trôi trước khi nước dâng. Thử hai tốc độ thủy triều.', 'Tỷ lệ sống qua đợt thứ ba'),
    'Runner': ('Đổi làn → tránh vật cản', 'Tăng tốc theo chặng', 'Đường chạy thay đổi mỗi ngày',
               'Chuyển phát trên mái: gió đổi hướng khi nhận hàng. Thử báo gió trước 1 hoặc 2 giây.', 'Tỷ lệ chơi lại sau lần rơi đầu'),
    'Shooter': ('Ngắm → bắn → đổi vị trí', 'Mở kiểu đạn', 'Thử thách độ chính xác',
                'Đèn biển: bắn tia sáng phản chiếu qua phao để dẫn tàu. Thử bật và tắt đường ngắm.', 'Tỷ lệ trúng trong 10 lần đầu'),
    'Tower Defense': ('Đặt tháp → chặn đợt tấn công', 'Nâng cấp tầm phủ', 'Bản đồ luân phiên',
                      'Đê san hô: đặt quạt để đổi hướng dòng rác. Thử cho di chuyển quạt giữa đợt.', 'Số đợt bảo vệ thành công'),
    'Roguelike': ('Vượt phòng → chọn nâng cấp', 'Kết hợp kỹ năng', 'Thử bộ kỹ năng mới',
                  'Tháp giấy: mỗi lần gấp bản đồ đổi cả lối đi và kỹ năng. Thử 2 hoặc 3 lựa chọn.', 'Số phòng vượt qua mỗi lượt'),
    'MOBA': ('Giữ đường → chiếm mục tiêu', 'Mở kỹ năng trong trận', 'Đổi vai trò',
             'Kênh đào: đấu với bot để đổi hướng dòng nước về vườn. Thử một và hai đường.', 'Tỷ lệ hiểu mục tiêu sau trận đầu'),
    '4X': ('Khám phá → khai thác → mở rộng', 'Mở nhánh công nghệ', 'Mục tiêu lãnh thổ',
           'Địa y: mở rộng thuộc địa trên đá bằng ánh sáng. Thử bản đồ có và không có sương mù.', 'Số lượt đến vùng thứ hai'),
    'Gacha': ('Thu vé → nhận vật phẩm → phối bộ', 'Hoàn thiện bộ sưu tập', 'Nhiệm vụ sưu tầm',
              'Bảo tàng lá: đổi vé miễn phí lấy lá theo mùa. Thử cho chọn một trong ba lá hoặc nhận ngẫu nhiên.', 'Tỷ lệ hoàn thành bộ đầu tiên'),
    'Sort': ('Chọn vật → chuyển vào nhóm phù hợp', 'Tăng số nhóm', 'Bố cục mới mỗi ngày',
             'Phân loại kiện hàng theo ký hiệu. Thử một hoặc hai ô trống để chuyển hàng tạm.', 'Số lần phải hoàn tác mỗi màn'),
    'Block Puzzle': ('Đặt khối → lấp đầy hàng', 'Thêm hình khối mới', 'Kỷ lục số hàng liên tiếp',
                     'Lát sàn nhà kính trên lưới 6×6. Thử cho xoay khối tự do hoặc một lần mỗi lượt.', 'Số hàng hoàn thành mỗi ván'),
    'Word Puzzle': ('Tìm manh mối → ghép chữ thành từ', 'Mở chủ đề từ vựng', 'Một bộ chữ mỗi ngày',
                    'Giải mật thư từ các con dấu. Thử gợi ý chữ đầu hoặc hình minh họa.', 'Thời gian tìm được từ đầu tiên'),
    'Solitaire': ('Chọn lá hợp lệ → dọn bàn bài', 'Mở cách xếp bài mới', 'Thử lại cùng một bộ bài',
                  'Dọn các lá có số liền kề trên ba cột. Thử cho xem trước một hoặc hai lá kế tiếp.', 'Tỷ lệ dọn hết bàn'),
    'Auto Battler': ('Chọn đội → xếp vị trí → xem giao tranh', 'Mở tổ hợp kỹ năng', 'Đổi đội hình đối thủ',
                     'Xếp ba robot bảo vệ vườn. Thử cho xem trước hướng tấn công của đối phương trước khi xếp.', 'Tỷ lệ đổi đội hình sau thất bại'),
    'Battle Royale': ('Tìm trang bị → vào vùng an toàn → trụ lại', 'Thêm địa hình', 'Điểm khởi đầu thay đổi',
                      'Đua cùng ba bot trên các tảng băng tan. Thử báo trước ô sắp chìm một hoặc ba giây.', 'Thời gian trụ lại mỗi ván'),
    'Social Deduction': ('Quan sát → chất vấn → bỏ phiếu', 'Thêm vai trò', 'Thông tin riêng thay đổi mỗi ván',
                         'Tìm người giấu chìa khóa qua lời khai của ba nhân vật. Thử cho hỏi một hoặc hai câu.', 'Tỷ lệ chọn đúng sau lượt hỏi đầu'),
}


def game_dna(game, tags):
    labels = mechanic_labels(game, tags.get('mechanics'))
    hypotheses = []
    for name in labels['mechanics']:
        if name in DESIGNS:
            loop, progress, hook, idea, metric = DESIGNS[name]
            hypotheses.append(dict(name=name, loop=loop, progress=progress, return_hook=hook,
                                   experiment=idea, metric=metric))
    return dict(**labels, monetization=tags.get('monetization', []),
                hypotheses=hypotheses)


def saved_mechanics(conn):
    tags = defaultdict(list)
    for row in conn.execute("SELECT game_id,tag FROM game_segments WHERE dimension='mechanics' ORDER BY tag"):
        tags[row['game_id']].append(row['tag'])
    return tags


def design_radar(end, country='', ranking_type='all', curated_only=False):
    yesterday = (end - timedelta(days=1)).isoformat()
    last_week = (end - timedelta(days=7)).isoformat()
    conn = get_db_connection()
    try:
        tags = saved_mechanics(conn)
        rows = conn.execute(f'''SELECT snapshot_date,platform,country,ranking_type,game_id,title,genre,developer,rank
            FROM snapshots AS s WHERE snapshot_date IN (?,?,?) AND period_type='daily' AND rank BETWEEN 1 AND 50
            AND {chart_usable_sql('s')}
            AND rank_source IN ('official_chart','external_chart') AND (?='' OR country=?)
            AND (?='all' OR ranking_type=?) ORDER BY rank,platform,game_id,country,ranking_type''',
            (last_week, yesterday, end.isoformat(), country, country, ranking_type, ranking_type)).fetchall()
    finally:
        conn.close()
    def scope(row):
        return (row['platform'], row['game_id'], row['country'], row['ranking_type'])

    previous = {scope(r): r['rank'] for r in rows if r['snapshot_date'] == yesterday}
    weekly = {scope(r): r['rank'] for r in rows if r['snapshot_date'] == last_week}
    games = {}
    for row in rows:
        if row['snapshot_date'] != end.isoformat():
            continue
        key = scope(row)[:2]
        before = previous.get(scope(row))
        gain = before - row['rank'] if before else None
        # Keep one comparable observation per game, preferring its strongest move.
        if key not in games or (gain is not None and (games[key]['gain'] is None or gain > games[key]['gain'])):
            week_rank = weekly.get(scope(row))
            games[key] = dict(row, gain=gain, week_gain=week_rank - row['rank'] if week_rank else None)

    groups = defaultdict(list)
    unclassified = []
    origins = dict(curated=0, title=0, genre=0, unknown=0)
    for game in games.values():
        labels = mechanic_labels(game, tags[game['game_id']])
        origins[labels['origin']] += 1
        if not labels['mechanics']:
            unclassified.append(game)
        if curated_only and labels['origin'] != 'curated':
            continue
        for name in labels['mechanics']:
            groups[name].append(dict(game, **labels))

    segments, ideas = [], []
    constraints = ('Chỉ dùng thao tác chạm.', 'Giới hạn mỗi ván trong 90 giây.',
                   'Hướng dẫn bằng hình ảnh, không dùng chữ.', 'Cho phép hoàn tác đúng một lần.',
                   'Đưa ra lựa chọn đầu tiên trong 5 giây.', 'Chỉ dùng ba loại vật phẩm.',
                   'Cho phép chơi bằng một tay.')
    for name, members in groups.items():
        studios = {g['developer'].strip().casefold() for g in members if g['developer'] and
                   g['developer'].strip().casefold() not in ('', 'n/a', 'unknown', 'không rõ')}
        compared = [g for g in members if g['gain'] is not None]
        changes = [g['week_gain'] for g in members if g['week_gain'] is not None]
        rising = sorted((g for g in compared if g['gain'] > 0), key=lambda g: (-g['gain'], g['rank']))
        segments.append(dict(name=name, count=len(members), studios=len(studios), compared=len(compared),
                             curated=sum(g['origin'] == 'curated' for g in members),
                             week_compared=len(changes), week_rising=sum(v > 0 for v in changes),
                             rising=len(rising), share=round(100 * len(members) / len(games), 1), members=members))
        if rising and name in DESIGNS:
            constraint = constraints[(end.toordinal() + sum(map(ord, name))) % len(constraints)]
            ideas.append(dict(name=name, source=rising[0], experiment=DESIGNS[name][3],
                              constraint=constraint, metric=DESIGNS[name][4]))
    segments.sort(key=lambda s: (-s['count'], s['name']))
    ideas.sort(key=lambda i: (-i['source']['gain'], i['source']['rank'], i['name']))
    unclassified.sort(key=lambda g: (-max(0, g['gain'] or 0), g['rank'], g['platform'], g['game_id']))
    return dict(total=len(games), identified=len(games) - origins['unknown'], curated=origins['curated'],
                origins=origins, curated_only=curated_only, segments=segments,
                ideas=ideas[:5], unclassified=unclassified)
