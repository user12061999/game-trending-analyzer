"""Prioritize chart movements for research, using only the selected week."""
from collections import defaultdict
from datetime import date, timedelta

from app.database.db import get_db_connection
from app.analytics.design_radar import design_summary, saved_mechanics
from app.analytics.gameplay_classifier import mechanic_labels
from app.analytics.opportunity_radar import opportunity_radar, prototype_fit
from app.analytics.prototype_performance import tested_by_mechanic
from app.analytics.radar_sources import radar_observations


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
    last_week = (end - timedelta(days=7)).isoformat()
    conn = get_db_connection()
    try:
        conn.execute('BEGIN')
        tags = saved_mechanics(conn)
        if include_opportunities and use_team_history and team_rounds is None:
            team_rounds = tested_by_mechanic(conn)
        current, history, coverage = radar_observations(conn, [last_week, *days])
    finally:
        conn.close()

    candidates = []
    markets = defaultdict(set)
    for chart, row in current:
        observed = history[chart, row['game_id']]
        ranks = [observed.get(d) for d in days]
        gain = ranks[-2] - ranks[-1] if ranks[-2] else None
        entry = gain is None and len(coverage[chart, days[-2]]) == 50
        streak = 0
        for i in range(6, 0, -1):
            if ranks[i-1] is None or ranks[i-1] <= ranks[i]:
                break
            streak += 1
        if not (entry or streak):
            continue
        key = (*chart[:2], chart[3], row['game_id'])
        if streak:
            markets[key].add(chart[2])
        game = dict(row, ranks=ranks, gain=gain, entry=entry, streak=streak, week_rank=observed.get(last_week))
        game.pop('developer')
        candidates.append((key, chart, game))

    top10 = set(range(1, 11))
    checked_days = {}
    for chart in {chart for chart, _ in current}:
        checked_days[chart] = sum(top10 <= coverage.get((chart, d), set()) for d in days)
    picks = []
    for key, chart, game in candidates:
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
        # Count the whole selected market, including games that did not match the signal filter.
        scoped = [(chart, row) for chart, row in current if not country or row['country'] == country]
        design = design_summary(end, scoped, history, tags, curated_only)
        radar = opportunity_radar(end, design, unique.values(), capacity, mechanic,
                                  mechanic_estimates, team_rounds if use_team_history else None, cost_limit,
                                  limit=opportunity_limit)
        charts = {chart for chart, _ in scoped}
        if charts and not any(coverage.get((chart, days[-2])) for chart in charts):
            radar['missing_previous'] = days[-2]
        result['opportunities'] = radar
    return result
