"""Prioritize chart movements for research, using only the selected week."""
from collections import defaultdict
from datetime import date, timedelta

from app.database.db import get_db_connection
from app.database.rank_changes import chart_usable_sql
from app.analytics.design_radar import saved_mechanics
from app.analytics.gameplay_classifier import mechanic_labels
from app.analytics.opportunity_radar import opportunity_radar, prototype_fit
from app.analytics.prototype_performance import tested_by_mechanic


def _opportunity_score(game, markets, capacity, effort):
    """Return a transparent prioritization score, never a success probability."""
    parts = {
        'momentum': 10 if game['entry'] else min(30, 2 * game['gain']),
        'consistency': min(20, game['streak'] * 5),
        'market_breadth': min(15, max(0, len(markets) - 1) * 8),
        'position': 10 if game['rank'] <= 10 else 5 if game['rank'] <= 25 else 0,
        'prototype_fit': prototype_fit(capacity, effort),
    }
    return sum(parts.values()), parts


def research_picks(end: date, country='', signal='all', limit=6, offset=0, capacity=5, estimates=None, mechanic='',
                   include_opportunities=False, curated_only=False, mechanic_estimates=None,
                   use_team_history=False, cost_limit=None, *, opportunity_limit=5, team_rounds=None):
    days = [(end - timedelta(days=i)).isoformat() for i in reversed(range(7))]
    history = defaultdict(dict)
    coverage = defaultdict(set)
    current = []
    conn = get_db_connection()
    try:
        tags = saved_mechanics(conn)
        if include_opportunities and use_team_history and team_rounds is None:
            team_rounds = tested_by_mechanic(conn)
        for row in conn.execute(f'''SELECT snapshot_date, platform, ranking_type, country,
                game_id, title, genre, icon_url, rank FROM snapshots AS s
                WHERE snapshot_date BETWEEN ? AND ? AND period_type='daily'
                AND {chart_usable_sql('s')}
                AND rank_source IN ('official_chart','external_chart') AND rank BETWEEN 1 AND 50''',
                (days[0], days[-1])):
            chart = (row['platform'], row['ranking_type'], row['country'])
            day = row['snapshot_date']
            history[chart, row['game_id']][day] = row['rank']
            coverage[chart, day].add(row['rank'])
            if day == days[-1]:
                current.append((chart, dict(row)))
    finally:
        conn.close()

    candidates = []
    markets = defaultdict(set)
    for chart, game in current:
        ranks = [history[chart, game['game_id']].get(d) for d in days]
        gain = ranks[-2] - ranks[-1] if ranks[-2] else None
        entry = gain is None and len(coverage[chart, days[-2]]) == 50
        streak = 0
        for i in range(6, 0, -1):
            if ranks[i-1] is None or ranks[i-1] <= ranks[i]:
                break
            streak += 1
        if not (entry or streak):
            continue
        key = (*chart[:2], game['game_id'])
        if streak:
            markets[key].add(chart[2])
        game.update(ranks=ranks, gain=gain, entry=entry, streak=streak)
        candidates.append((key, game))

    top10 = set(range(1, 11))
    checked_days = {}
    for chart in {chart for chart, _ in current}:
        checked_days[chart] = sum(top10 <= coverage.get((chart, d), set()) for d in days)
    picks = []
    for key, game in candidates:
        if country and game['country'] != country:
            continue
        rising = sorted(markets[key]) if game['streak'] else []
        ranks = game['ranks']
        gain_2d = ranks[-3] - game['rank'] if game['streak'] >= 2 else None
        early = (not any(rank and rank <= 10 for rank in ranks)
                 and ((gain_2d or 0) >= 5 or ((game['gain'] or 0) >= 5 and len(rising) >= 2)))
        signals = {'early': early, 'entry': game['entry'], 'surge': (game['gain'] or 0) >= 5,
                   'steady': game['streak'] >= 2, 'multi': len(rising) >= 2}
        if not (any(signals.values()) if signal == 'all' else signals[signal]):
            continue
        labels = mechanic_labels(game, tags[game['game_id']])
        if curated_only and labels['origin'] != 'curated':
            continue
        if mechanic and mechanic not in labels['mechanics']:
            continue
        game.update(labels)
        effort = (estimates or {}).get(f"{game['platform']}:{game['game_id']}")
        opportunity_score, score_breakdown = _opportunity_score(game, rising, capacity, effort)
        chart = (game['platform'], game['ranking_type'], game['country'])
        picks.append(dict(game, markets=rising, priority=opportunity_score, effort=effort,
                          early=early, gain_2d=gain_2d, top10_days=checked_days[chart],
                          opportunity_score=opportunity_score,
                          score_breakdown=score_breakdown,
                          score_label=('Cần ước tính' if effort is None
                                       else 'Cần giảm phạm vi' if effort > capacity
                                       else 'Ưu tiên thử ngay' if opportunity_score >= 70
                                       else 'Đáng làm prototype' if opportunity_score >= 45
                                       else 'Theo dõi thêm')))
    picks.sort(key=lambda g: (-g['priority'], g['rank'], g['game_id'], g['country'], g['ranking_type'], g['platform']))
    unique = {}
    for game in picks:
        unique.setdefault((game['platform'], game['game_id']), game)
    result = {'days': days, 'total': len(unique), 'games': list(unique.values())[offset:offset+limit]}
    if include_opportunities:
        radar = opportunity_radar(end, country, unique.values(), capacity, mechanic, curated_only,
                                  mechanic_estimates, team_rounds if use_team_history else None, cost_limit,
                                  limit=opportunity_limit)
        charts = {chart for chart, _ in current if not country or chart[2] == country}
        if charts and not any(coverage.get((chart, days[-2])) for chart in charts):
            radar['missing_previous'] = days[-2]
        result['opportunities'] = radar
    return result
