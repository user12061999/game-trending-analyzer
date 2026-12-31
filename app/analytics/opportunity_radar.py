"""Rank distinct prototype directions from the full filtered research shortlist."""
from datetime import timedelta

from app.analytics.design_radar import DESIGNS
from app.analytics.prototype_performance import team_fit
from app.analytics.prototype_text import SIGNAL_NAMES, reference_text
from app.analytics.radar_plan import build_plan, unity_scope_level
from app.analytics.unity_project import SUPPORTED
from app import config


def prototype_fit(capacity, effort):
    return 12 if effort is None else min(25, 25 * capacity // effort)


def unity_scope(capacity, effort, mechanic=''):
    level = unity_scope_level(capacity, effort)
    if level == 'single':
        return 'Một scene với hình khối đơn giản, một thao tác chính và nút chơi lại. Chỉ thử một biến thể trước.'
    if level == 'pair':
        if mechanic == 'Puzzle':
            return 'Một scene với ba bố cục thư liên tiếp, hai cấu hình A/B. Ghi số lần mở gợi ý trong cả chuỗi.'
        return 'Một scene, một màn ngắn, hai cấu hình A/B bằng ScriptableObject. Ghi chỉ số từng lượt vào CSV.'
    return 'Ba màn tăng dần độ khó, hai cấu hình A/B, hướng dẫn ngắn và ghi kết quả từng màn. Hoãn cửa hàng và dịch vụ mạng.'


def _density(group, groups, total, labeled):
    """Compare the observed sample, including groups outside today's shortlist."""
    limits = []
    if total < 50:
        limits.append('Mẫu dưới 50 game')
    if labeled * 2 < total:
        limits.append('Dưới một nửa số game có nhãn dùng được')
    if group['count'] < 3:
        limits.append('Nhóm có dưới 3 game')
    if group['studios'] < 2:
        limits.append('Xác định được dưới 2 studio')
    # Equal counts share a position. Labels overlap, so these are not market shares.
    position = 1 + sum(peer['count'] > group['count'] for peer in groups.values())
    return dict(position=position, groups=len(groups), limits=limits, total=total, labeled=labeled)


def _group_score(group, games, density, capacity, effort):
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
    limited = bool(density['limits'])
    competition = max(0, 15 - round(100 * count / density['total']))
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


def opportunity_radar(end, radar, picks, capacity, mechanic='', mechanic_estimates=None,
                      team_rounds=None, cost_limit=None, limit=5):
    curated_only = radar['curated_only']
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
        density = _density(group, groups, radar['total'], labeled)
        card = dict(mechanic=name, loop=loop, experiment=experiment, metric=metric, density=density,
                    scope=unity_scope(capacity, effort, name), effort=effort, effort_source=source,
                    references=games[:3], candidates=len(games), count=group['count'],
                    curated=group['curated'], studios=group['studios'], share=group['share'],
                    rising=group['rising'], compared=group['compared'],
                    week_rising=group['week_rising'], week_compared=group['week_compared'],
                    **_group_score(group, games, density, capacity, effort))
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
        card['five_day_plan'] = build_plan(card['mechanic'], capacity, card['effort'])
        card['unity_template'] = card['mechanic'] in SUPPORTED
        card['rank_dates'] = [(end - timedelta(days=age)).isoformat() for age in range(7, -1, -1)]
    return dict(date=end.isoformat(), capacity=capacity, total=radar['total'], identified=radar['identified'],
                curated=radar['curated'], labeled=labeled, curated_only=curated_only, eligible=len(cards), items=selected)


def daily_brief(data, country='', signal='all', mechanic=''):
    """Render the exact same observation shown on the dashboard, without another query."""
    scope = ' · '.join([country.upper() or 'Mọi thị trường', SIGNAL_NAMES[signal], mechanic or 'Mọi cơ chế',
                        'Chỉ nhãn đã duyệt' if data['curated_only'] else 'Gồm cả nhãn suy đoán'])
    lines = [f"Game Opportunity Radar · {data['date']} · {data['capacity']} ngày công mỗi prototype",
             ' '.join(scope.split())]
    if data['total']:
        lines.append(f"Có nhãn dùng được cho {data['labeled']}/{data['total']} game Top 50, "
                     f"đã duyệt {data['curated']} game.")
    else:
        lines.append('Chưa có bảng xếp hạng dùng được cho ngày và thị trường đã chọn.')
    if data.get('missing_previous'):
        lines.append(f"Thiếu bảng ngày {data['missing_previous']} cùng nguồn và phạm vi để đối chiếu.")
    if not data['items']:
        lines.append('Chưa đủ tín hiệu để đề xuất cơ chế. Kiểm tra lại ngày, thị trường và bộ lọc nhãn.')
        return '\n'.join(lines) + '\n'
    lines.extend([
        f"Hiển thị {len(data['items'])}/{data['eligible']} nhóm khớp bộ lọc. "
        'Điểm dùng để chọn hướng nghiên cứu theo nhãn và ước tính hiện tại. Độ khó và kế hoạch Unity là gợi ý.',
        'Mật độ tính theo số game cùng cơ chế trong mẫu. Các nhóm có thể trùng game và thiếu nhãn.',
        'Khi tính biến động của nhóm, mỗi game trên một nền tảng lấy mức thay đổi ngày tốt nhất '
        'trong thị trường đã chọn. Game tham khảo được chọn theo điểm và bộ lọc tín hiệu.',
    ])
    if team := data['items'][0].get('team'):
        lines.append(f"Dùng sổ hiện tại của đội ở mọi thị trường. Mỗi tiêu chí cần ít nhất {team['minimum']} "
                     'vòng có số liệu để điều chỉnh điểm.')
    for i, item in enumerate(data['items'], 1):
        parts = item['score_breakdown']
        daily = f"{item['rising']}/{item['compared']} tăng" if item['compared'] else 'thiếu mốc'
        weekly = f"{item['week_rising']}/{item['week_compared']} tăng" if item['week_compared'] else 'thiếu mốc'
        plan = item['five_day_plan']
        density = item['density']
        score = item.get('priority_score', item['score'])
        experiment = item['experiment']
        if not experiment.startswith(plan['title']):
            experiment = f"{plan['title']} · {experiment}"
        lines.extend(['', f"{i}. {item['mechanic']} · {score}/100 · {item['decision']}",
                      experiment, item['next_step']])
        if team := item.get('team'):
            delta = score - item['score']
            cap = ' · Điểm giới hạn trong khoảng 0–100' if delta != team['points'] else ''
            lines.append(f"Điểm gốc {item['score']} · Điều chỉnh theo đội {delta:+d} điểm · "
                         f"Hạng {team['base_rank']} → {team['rank']}{cap}")
            factors = [('Đạt KPI', team['kpi']), (f"Trong {team['effort']['limit']:g} ngày công", team['effort'])]
            if team['cost']:
                factors.append((f"Trong {team['cost']['limit']:,.2f} USD", team['cost']))
            for label, factor in factors:
                ratio = f"{factor['hits']}/{factor['count']} vòng" if factor['count'] else 'chưa ghi nhận'
                effect = f"{factor['points']:+d} điểm" if factor['count'] >= team['minimum'] else 'chưa đủ mẫu'
                lines.append(f'  {label} · {ratio} · {effect}')
        lines.extend([
            f"Đà tăng {parts['momentum']}/35 · Mật độ {parts['competition']}/15 · "
            f"Tin cậy {parts['evidence']}/25 · Khả thi {parts['prototype_fit']}/25",
            f"Cả nhóm · {item['count']} game · {item['curated']} đã duyệt · {item['studios']} studio có tên · "
            f"{item['share']}% mẫu · Đứng thứ {density['position']}/{density['groups']} nhóm theo số game",
            f"So với hôm trước {daily} · So với 7 ngày trước {weekly}",
        ])
        if density['limits']:
            lines.append('Chưa đủ dữ liệu đánh giá cạnh tranh. Điểm mật độ tối đa 7/15. '
                         + '. '.join(density['limits']) + '.')
        lines.append(f"{item['candidates']} game khớp bộ lọc · {item['observed_ranks']}/{item['possible_ranks']} "
                     f"lượt ghi nhận hạng Top 50 trong 7 ngày · {len(item['references'])} game tham khảo")
        lines.append(f"Hạng từ {item['rank_dates'][0]} đến {data['date']} · Mốc đầu là 7 ngày trước. "
                     'Dấu — là ngày chưa có hạng Top 50 cùng nguồn và phạm vi.')
        for game in item['references']:
            ranks = ' → '.join(str(r) if r is not None else '—' for r in [game['week_rank'], *game['ranks']])
            lines.extend(['- ' + ' '.join(reference_text(game).split()), '  ' + ranks])
        if item['effort'] is None:
            lines.append(f"Chưa ước tính ngày công. Điểm khả thi tạm tính {parts['prototype_fit']}/25.")
        else:
            source = 'theo cơ chế' if item['effort_source'] == 'mechanic' else 'theo game dẫn đầu'
            lines.append(f"Ước tính {item['effort']}/{data['capacity']} ngày công {source}.")
        lines.extend([f"Phạm vi Unity với {data['capacity']} ngày công · {item['loop']}. {item['scope']}",
                      f"Độ khó dự kiến · {plan['difficulty']}. {plan['reason']}",
                      f"KPI · {item['metric']}. {plan['measurement']}", plan['constraint']])
        lines.extend(f"Ngày {step['day']} · {step['title']} — {step['task']}" for step in plan['days'])
    return '\n'.join(lines) + '\n'


def save_morning_report(day):
    """All markets, default budget; browser-specific plans stay in the browser."""
    from app.analytics.research_picks import research_picks
    data = research_picks(day, include_opportunities=True)['opportunities']
    folder = config.DB_PATH.parent / 'opportunities'
    folder.mkdir(exist_ok=True)
    path = folder / f'{day.isoformat()}.txt'
    tmp = path.with_suffix('.tmp')
    tmp.write_text(daily_brief(data), encoding='utf-8-sig')
    tmp.replace(path)
    return path
