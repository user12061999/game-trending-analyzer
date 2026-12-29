"""Rank distinct prototype directions from the full filtered research shortlist."""
from app.analytics.design_radar import DESIGNS, design_radar
from app.analytics.prototype_performance import team_fit
from app import config


def prototype_fit(capacity, effort):
    return 12 if effort is None else min(25, 25 * capacity // effort)


def unity_scope_level(capacity, effort):
    if capacity <= 2 or (effort and effort > capacity):
        return 'single'
    return 'pair' if capacity <= 5 else 'levels'


def unity_scope(capacity, effort):
    level = unity_scope_level(capacity, effort)
    if level == 'single':
        return 'Một scene với hình khối đơn giản, một thao tác chính và nút chơi lại. Chỉ thử một biến thể trước.'
    if level == 'pair':
        return 'Một scene, một màn ngắn, hai cấu hình A/B bằng ScriptableObject. Ghi chỉ số từng lượt vào CSV.'
    return 'Ba màn tăng dần độ khó, hai cấu hình A/B, hướng dẫn ngắn và ghi kết quả từng màn. Hoãn cửa hàng và dịch vụ mạng.'


def _group_score(group, games, total, labeled, capacity, effort):
    """Score observed evidence, without extending a single hit to an entire mechanic."""
    count = group['count']
    # Pool all matching signals before truncating the list of examples. The
    # underlying game scores cap movement at 30 and streak length at 20.
    # Require at least three observations to earn full credit on each term.
    signal = sum(g['score_breakdown']['momentum'] + g['score_breakdown']['consistency'] for g in games)
    momentum = round(15 * signal / (50 * max(3, len(games)))
                     + 12 * group['rising'] / max(3, group['compared'])
                     + 8 * group['week_rising'] / max(3, group['week_compared']))

    # Sparse coverage can hide competitors. Keep the penalty for observed
    # crowding but cap any reward for apparent scarcity in a thin sample.
    limited = total < 50 or labeled * 2 < total or count < 3 or group['studios'] < 2
    competition = max(0, 15 - round(100 * count / total))
    if limited:
        competition = min(7, competition)

    observed = sum(rank is not None for g in games for rank in g['ranks'])
    possible = sum(len(g['ranks']) for g in games)
    evidence = round((10 * group['curated'] + 5 * group['compared'] + 5 * group['week_compared'])
                     / max(3, count) + 5 * observed / possible)
    parts = dict(momentum=momentum, competition=competition, evidence=evidence,
                 prototype_fit=prototype_fit(capacity, effort))
    return dict(score=sum(parts.values()), score_breakdown=parts, density_limited=limited,
                observed_ranks=observed, possible_ranks=possible)


def _recommendation(card, capacity):
    effort = card['effort']
    if effort is not None and effort > capacity:
        return 'Cần giảm phạm vi', 'Giữ một vòng chơi và ước tính lại cho một biến thể.'
    if card['references'][0]['origin'] != 'curated' or card['curated'] * 2 < card['count']:
        return 'Cần xác minh nhãn', 'Mở hồ sơ game tham khảo, kiểm tra cách chơi và duyệt nhãn phù hợp.'
    if effort is None:
        return 'Cần ước tính', 'Ước tính số ngày công để dựng và đo một vòng chơi trong Unity.'
    if card['score_breakdown']['evidence'] < 18 or card['week_compared'] < 2 or card['rising'] < 2:
        return 'Cần thêm dữ liệu', 'Đối chiếu thêm game cùng cơ chế với hôm trước và đúng 7 ngày trước.'
    team = card.get('team')
    if team:
        for key, unit in [('effort', 'ngày công'), ('cost', 'USD')]:
            factor = team[key]
            if factor and factor['count'] >= team['minimum'] and 2 * factor['hits'] < factor['count']:
                return 'Cần rà soát ngân sách', (
                    f'Quá nửa số vòng có số liệu đã vượt mức {unit} hiện tại. Kiểm tra lại phạm vi và chi phí.')
    if card.get('priority_score', card['score']) >= 70:
        return 'Đáng thử prototype', 'Thử vòng chơi trong ngân sách và ghi chỉ số sau từng lượt.'
    return 'Theo dõi thêm', 'Kiểm tra lại đà tăng và mật độ ở lần cập nhật tiếp theo.'


def opportunity_radar(end, country, picks, capacity, mechanic='', curated_only=False, mechanic_estimates=None,
                      team_rounds=None, cost_limit=None, limit=5):
    radar = design_radar(end, country, curated_only=curated_only)
    groups = {s['name']: s for s in radar['segments']}
    labeled = radar['curated'] if curated_only else radar['identified']
    references = {}
    for game in picks:
        for name in game['mechanics']:
            if name in groups and name in DESIGNS and (not mechanic or mechanic == name):
                references.setdefault(name, []).append(game)

    cards = []
    for name, games in references.items():
        group = groups[name]
        # Localized titles on different charts can imply different mechanics.
        # Only count references that also belong to the observed Top 50 group.
        members = {(g['platform'], g['game_id']) for g in group['members']}
        games = [g for g in games if (g['platform'], g['game_id']) in members]
        if not games:
            continue
        effort = (mechanic_estimates or {}).get(name)
        source = 'mechanic'
        if effort is None:
            effort = games[0]['effort']
            source = 'lead' if effort is not None else 'default'
        loop, _, _, experiment, metric = DESIGNS[name]
        card = dict(mechanic=name, loop=loop, experiment=experiment, metric=metric,
                    scope=unity_scope(capacity, effort), effort=effort, effort_source=source,
                    references=games[:3], candidates=len(games), count=group['count'],
                    curated=group['curated'], studios=group['studios'], share=group['share'],
                    rising=group['rising'], compared=group['compared'],
                    week_rising=group['week_rising'], week_compared=group['week_compared'],
                    **_group_score(group, games, radar['total'], labeled, capacity, effort))
        cards.append(card)
    cards.sort(key=lambda c: (-c['score'], -c['score_breakdown']['evidence'], -c['candidates'], c['mechanic']))
    if team_rounds is not None:
        # Re-rank the entire shortlist. Stable sorting keeps the original order on ties.
        for rank, card in enumerate(cards, 1):
            team = team_fit(team_rounds.get(card['mechanic'], []), capacity, cost_limit)
            card['team'] = dict(team, base_rank=rank)
            card['priority_score'] = min(100, max(0, card['score'] + team['points']))
        cards.sort(key=lambda c: -c['priority_score'])
        for rank, card in enumerate(cards, 1):
            card['team']['rank'] = rank
    selected = cards[:limit]
    for card in selected:
        card['decision'], card['next_step'] = _recommendation(card, capacity)
    return dict(date=end.isoformat(), capacity=capacity, total=radar['total'], identified=radar['identified'],
                curated=radar['curated'], labeled=labeled, curated_only=curated_only, eligible=len(cards), items=selected)


def save_morning_report(day):
    """All markets, default budget; browser-specific plans stay in the browser."""
    from app.analytics.research_picks import research_picks
    data = research_picks(day, include_opportunities=True)['opportunities']
    folder = config.DB_PATH.parent / 'opportunities'
    folder.mkdir(exist_ok=True)
    path = folder / f'{day.isoformat()}.txt'
    lines = [f"Game Opportunity Radar · {day} · Mọi thị trường · {data['capacity']} ngày công",
             f"Nhận diện {data['identified']}/{data['total']} game Top 50, đã duyệt {data['curated']} game.",
             'Điểm ưu tiên nhóm dùng 12/25 điểm khả thi mặc định. Mật độ có thể bị đánh giá thấp do thiếu nhãn.']
    if not data['items']:
        lines.append('Chưa đủ tín hiệu để đề xuất cơ chế.')
    for i, item in enumerate(data['items'], 1):
        parts = item['score_breakdown']
        daily = f"{item['rising']}/{item['compared']} tăng" if item['compared'] else 'thiếu mốc'
        weekly = f"{item['week_rising']}/{item['week_compared']} tăng" if item['week_compared'] else 'thiếu mốc'
        lines.extend(['', f"{i}. {item['mechanic']} · {item['score']}/100 · {item['decision']}",
                      f"Đà tăng {parts['momentum']}/35 · Mật độ {parts['competition']}/15 · "
                      f"Tin cậy {parts['evidence']}/25 · Khả thi {parts['prototype_fit']}/25",
                      f"{item['count']} game · {item['curated']} đã duyệt · {item['studios']} studio có tên · "
                      f"{item['share']}% mẫu" + (' · Điểm mật độ giới hạn ở 7/15' if item['density_limited'] else ''),
                      f"So với hôm trước {daily} · So với 7 ngày trước {weekly} · "
                      f"Có hạng ở {item['observed_ranks']}/{item['possible_ranks']} lượt đối chiếu trong 7 ngày",
                      item['next_step'],
                      item['experiment'], f"Unity: {item['loop']}. {item['scope']}", f"Đo: {item['metric']}"])
        for game in item['references']:
            change = 'vào Top 50' if game['entry'] else f"+{game['gain']} bậc"
            lines.append(f"- {game['title']} · {game['platform']}/{game['country']}/{game['ranking_type']}"
                         f" #{game['rank']} · {change} · {game['basis']}")
    tmp = path.with_suffix('.tmp')
    tmp.write_text('\n'.join(lines) + '\n', encoding='utf-8-sig')
    tmp.replace(path)
    return path
