"""Rank distinct prototype directions from the full filtered research shortlist."""
from app.analytics.design_radar import DESIGNS, design_radar
from app import config


def unity_scope(capacity, effort):
    if capacity <= 2 or (effort and effort > capacity):
        return 'Một scene với hình khối đơn giản, một thao tác chính và nút chơi lại. Chỉ thử một biến thể trước.'
    if capacity <= 5:
        return 'Một scene, một màn ngắn, hai cấu hình A/B bằng ScriptableObject. Ghi chỉ số từng lượt vào CSV.'
    return 'Ba màn tăng dần độ khó, hai cấu hình A/B, hướng dẫn ngắn và ghi kết quả từng màn. Hoãn cửa hàng và dịch vụ mạng.'


def opportunity_radar(end, country, picks, capacity, mechanic=''):
    radar = design_radar(end, country)
    groups = {s['name']: s for s in radar['segments']}
    references = {}
    for game in picks:
        for name in game['mechanics']:
            if name in groups and name in DESIGNS and (not mechanic or mechanic == name):
                references.setdefault(name, []).append(game)

    cards = []
    for name, games in references.items():
        group = groups[name]
        lead = games[0]
        loop, _, _, experiment, metric = DESIGNS[name]
        cards.append(dict(mechanic=name, loop=loop, experiment=experiment, metric=metric,
                          scope=unity_scope(capacity, lead['effort']), references=games[:3],
                          candidates=len(games), count=group['count'], studios=group['studios'],
                          rising=group['rising'], compared=group['compared'], share=group['share']))
    cards.sort(key=lambda c: (-c['references'][0]['opportunity_score'], -c['candidates'], c['mechanic']))
    return dict(date=end.isoformat(), capacity=capacity, total=radar['total'], identified=radar['identified'],
                eligible=len(cards), items=cards[:5])


def save_morning_report(day):
    """All markets, default budget; browser-specific plans stay in the browser."""
    from app.analytics.research_picks import research_picks
    data = research_picks(day, include_opportunities=True)['opportunities']
    folder = config.DB_PATH.parent / 'opportunities'
    folder.mkdir(exist_ok=True)
    path = folder / f'{day.isoformat()}.txt'
    lines = [f"Game Opportunity Radar · {day} · Mọi thị trường · {data['capacity']} ngày công",
             f"Nhận diện {data['identified']}/{data['total']} game Top 50. Mật độ có thể bị đánh giá thấp do thiếu nhãn.",
             'Điểm ưu tiên của game dẫn đầu dùng 12/25 điểm khả thi mặc định. Ý tưởng cần kiểm chứng.']
    if not data['items']:
        lines.append('Chưa đủ tín hiệu để đề xuất cơ chế.')
    for i, item in enumerate(data['items'], 1):
        lines.extend(['', f"{i}. {item['mechanic']} · {item['references'][0]['opportunity_score']}/100",
                      f"{item['count']} game · {item['studios']} studio có tên · {item['share']}% mẫu",
                      item['experiment'], f"Unity: {item['loop']}. {item['scope']}", f"Đo: {item['metric']}"])
        for game in item['references']:
            change = 'vào Top 50' if game['entry'] else f"+{game['gain']} bậc"
            lines.append(f"- {game['title']} · {game['platform']}/{game['country']}/{game['ranking_type']}"
                         f" #{game['rank']} · {change} · {game['basis']}")
    tmp = path.with_suffix('.tmp')
    tmp.write_text('\n'.join(lines) + '\n', encoding='utf-8-sig')
    tmp.replace(path)
    return path
