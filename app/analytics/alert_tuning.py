"""Read-only replay of rank alerts over complete, dated chart observations."""

from collections import defaultdict
from datetime import date, timedelta
import math

from app.database.db import get_db_connection


def _setting(config, key, default, minimum, maximum):
    try:
        value = float(config.get(key, default))
        return max(minimum, min(maximum, value)) if math.isfinite(value) else default
    except (TypeError, ValueError):
        return default


def _observations(start, end):
    conn = get_db_connection()
    try:
        conn.execute('BEGIN')
        rows = [dict(row) for row in conn.execute("""SELECT snapshot_date,platform,country,ranking_type,rank_source,
            game_id,title,rank,source_url FROM snapshots WHERE period_type='daily'
            AND rank_source IN ('official_chart','external_chart') AND snapshot_date BETWEEN ? AND ?
            ORDER BY snapshot_date,id LIMIT 200001""", (start.isoformat(), end.isoformat()))]
        runs = [dict(row) for row in conn.execute("""SELECT * FROM chart_runs
            WHERE snapshot_date BETWEEN ? AND ?
            AND ranking_type IN ('top_free','top_grossing','external_top_free','external_top_grossing','most_played')
            ORDER BY collected_at,id LIMIT 200001""",
            (start.isoformat(), end.isoformat()))]
    finally:
        conn.close()
    if len(rows) > 200000 or len(runs) > 200000:
        raise ValueError("Quá nhiều dữ liệu để xem trước; chọn cửa sổ ngắn hơn.")
    grouped = defaultdict(list)
    for row in rows:
        grouped[(row['platform'], row['country'], row['ranking_type'], row['snapshot_date'])].append(row)
    latest = {}
    for run in runs:
        latest[(run['platform'], run['country'], run['ranking_type'], run['snapshot_date'])] = run
    complete, exclusions = {}, defaultdict(int)
    observed_keys = set(grouped) | set(latest)
    for key in observed_keys:
        sample = grouped.get(key, [])
        run = latest.get(key)
        if not run:
            exclusions['unrecorded_completeness'] += 1
            continue
        if run['status'] != 'success' or not run['is_complete']:
            exclusions['failed_or_partial'] += 1
            continue
        if run['source_url']:
            sample = [row for row in sample if row['source_url'] == run['source_url']]
        if (not 1 <= run['top_n'] <= 1000
                or sorted(row['rank'] for row in sample) != list(range(1, run['top_n'] + 1))
                or len({row['game_id'] for row in sample}) != len(sample)
                or len({row['rank_source'] for row in sample}) != 1
                or sample[0]['rank_source'] != run['rank_source']):
            exclusions['inconsistent_chart'] += 1
            continue
        provider = (run['source_name'], run['rank_source'])
        complete[key] = {row['game_id']: {**row, '_provider': provider} for row in sample}
    return complete, exclusions, observed_keys


def _candidates(charts, day, window):
    previous = (day - timedelta(days=1)).isoformat()
    stamp = day.isoformat()
    breakout, sustained = [], []
    pair_scopes, window_scopes = [], []
    for key, current in charts.items():
        if key[-1] != stamp:
            continue
        scope = key[:3]
        before = charts.get((*scope, previous))
        provider = next(iter(current.values()))['_provider']
        if before is not None and next(iter(before.values()))['_provider'] == provider:
            pair_scopes.append(scope)
            for gid in current.keys() & before.keys():
                row, old = current[gid], before[gid]
                if old['rank_source'] != row['rank_source']:
                    continue
                gain = old['rank'] - row['rank']
                if gain > 0:
                    breakout.append({'identity': (*scope, gid), 'gain': gain, 'rank': row['rank']})
        daily = [charts.get((*scope, (day - timedelta(days=age)).isoformat()))
                 for age in range(window - 1, -1, -1)]
        if any(sample is None or next(iter(sample.values()))['_provider'] != provider for sample in daily):
            continue
        window_scopes.append(scope)
        for gid, row in current.items():
            points = [sample[gid] for sample in daily if gid in sample
                      and sample[gid]['rank_source'] == row['rank_source']]
            if len(points) < 3:
                continue
            ranks = [point['rank'] for point in points]
            gain = ranks[0] - ranks[-1]
            steps = [a - b for a, b in zip(ranks, ranks[1:])]
            consistency = sum(step >= 0 for step in steps) / len(steps)
            if gain <= 0 or consistency < .6:
                continue
            spike = max(steps) / gain > .8 and len(steps) > 1
            sustained.append({'identity': (*scope, gid), 'gain': gain, 'rank': row['rank'],
                              'spike': spike, 'score': round(gain * consistency * (.5 if spike else 1), 1)})
    breakout.sort(key=lambda row: (-row['gain'], row['rank'], row['identity']))
    sustained.sort(key=lambda row: (-row['score'], row['rank'], row['identity']))
    return {'breakout': breakout, 'sustained': sustained, 'pairs': len(pair_scopes),
            'windows': len(window_scopes), 'pair_scopes': pair_scopes, 'window_scopes': window_scopes}


def _replay(events, start, settings):
    sent = {'breakout': {}, 'sustained': {}}
    days, scope_counts = [], defaultdict(lambda: {'breakout': 0, 'sustained': 0})
    for day, observed in events.items():
        counts, candidates = {}, {}
        for kind, threshold, cooldown, enabled in (
            ('breakout', settings['breakout_threshold'], settings['breakout_cooldown_days'], settings['enable_breakout_alerts']),
            ('sustained', settings['sustained_min_gain'], settings['sustained_window_days'], settings['enable_sustained_alerts']),
        ):
            found = [row for row in observed[kind] if row['gain'] >= threshold] if enabled else []
            if kind == 'sustained':
                # Production ranks the first 50 before excluding single spikes.
                found = [row for row in found[:50] if not row['spike']]
            candidates[kind] = len(found)
            fresh = [row for row in found if row['identity'] not in sent[kind]
                     or (day - sent[kind][row['identity']]).days >= cooldown][:5]
            counts[kind] = len(fresh)
            for row in fresh:
                sent[kind][row['identity']] = day
                if day >= start:
                    scope_counts[row['identity'][:3]][kind] += 1
        if day >= start:
            days.append({'date': day.isoformat(), 'comparable_charts': observed['pairs'],
                         'complete_sustained_windows': observed['windows'],
                         'breakout_candidates': candidates['breakout'], 'sustained_candidates': candidates['sustained'],
                         'breakout_items': counts['breakout'], 'sustained_items': counts['sustained'],
                         'items': sum(counts.values()),
                         'messages': counts['breakout'] + int(counts['sustained'] > 0)})
    covered = sum((settings['enable_breakout_alerts'] and row['comparable_charts'] > 0)
                  or (settings['enable_sustained_alerts'] and row['complete_sustained_windows'] > 0) for row in days)
    total = sum(row['items'] for row in days)
    return {'settings': settings, 'items': total, 'messages': sum(row['messages'] for row in days),
            'covered_days': covered,
            'items_per_covered_day': round(total / covered, 3) if covered else None,
            'daily': days, 'by_chart': [dict(platform=key[0], country=key[1], ranking_type=key[2], **counts)
                                       for key, counts in sorted(scope_counts.items())]}


def preview_alert_tuning(config, days=14, target_per_day=3, end_date=None):
    """Replay one successful delivery run/day; never send alerts or alter settings."""
    if days not in (7, 14, 30) or type(target_per_day) is not int or not 1 <= target_per_day <= 10:
        raise ValueError("Chọn 7/14/30 ngày và mục tiêu 1–10 mục game/ngày.")
    end = end_date or date.today()
    if end > date.today() or end < date(1, 3, 1):
        raise ValueError("Ngày cuối không hợp lệ hoặc ở tương lai.")
    start = end - timedelta(days=days - 1)
    settings = {
        'breakout_threshold': int(_setting(config, 'breakout_threshold', 15, 1, 1000)),
        'breakout_cooldown_days': _setting(config, 'breakout_cooldown_days', 3, 0, 30),
        'sustained_min_gain': int(_setting(config, 'sustained_min_gain', 10, 1, 1000)),
        'sustained_window_days': int(_setting(config, 'sustained_window_days', 7, 3, 30)),
        'enable_breakout_alerts': bool(config.get('enable_breakout_alerts', True)),
        'enable_sustained_alerts': bool(config.get('enable_sustained_alerts', True)),
    }
    warmup = max(math.ceil(settings['breakout_cooldown_days']), settings['sustained_window_days'])
    try:
        history_start = start - timedelta(days=warmup + settings['sustained_window_days'] - 1)
    except OverflowError as exc:
        raise ValueError('Ngày cuối quá sớm để có cửa sổ đối chiếu.') from exc
    charts, excluded, observed_keys = _observations(history_start, end)
    scope = {key[:3] for key in observed_keys if start.isoformat() <= key[-1] <= end.isoformat()}
    events = {}
    for age in range((end - history_start).days + 1):
        day = history_start + timedelta(days=age)
        events[day] = _candidates(charts, day, settings['sustained_window_days'])
    current = _replay(events, start, settings)
    daily = current['daily']
    total_chart_days = len(scope) * days
    pairs = sum(row['comparable_charts'] for row in daily)
    windows = sum(row['complete_sustained_windows'] for row in daily)
    pair_days = sum(row['comparable_charts'] > 0 for row in daily)
    window_days = sum(row['complete_sustained_windows'] > 0 for row in daily)
    chart_coverage = []
    for chart in sorted(scope):
        chart_pairs = sum(chart in observed['pair_scopes'] for day, observed in events.items() if day >= start)
        chart_windows = sum(chart in observed['window_scopes'] for day, observed in events.items() if day >= start)
        chart_coverage.append({'platform': chart[0], 'country': chart[1], 'ranking_type': chart[2],
                               'days_with_pairs': chart_pairs, 'days_with_sustained_windows': chart_windows,
                               'pair_coverage_pct': round(chart_pairs / days * 100, 1),
                               'sustained_coverage_pct': round(chart_windows / days * 100, 1)})
    enough_breakout = all(row['days_with_pairs'] >= 7 and row['days_with_pairs'] >= days * .7
                          for row in chart_coverage)
    enough_sustained = all(row['days_with_sustained_windows'] >= 7 and row['days_with_sustained_windows'] >= days * .7
                           for row in chart_coverage)
    sufficient = (bool(scope) and (settings['enable_breakout_alerts'] or settings['enable_sustained_alerts'])
                  and (not settings['enable_breakout_alerts'] or enough_breakout)
                  and (not settings['enable_sustained_alerts'] or enough_sustained))
    recommendation = None
    if sufficient:
        grid = [3, 5, 8, 10, 15, 20, 25, 30, 40, 50, 75, 100]
        breakout_values = sorted(set(grid + [settings['breakout_threshold']])) if settings['enable_breakout_alerts'] else [settings['breakout_threshold']]
        sustained_values = sorted(set(grid + [settings['sustained_min_gain']])) if settings['enable_sustained_alerts'] else [settings['sustained_min_gain']]
        best, best_score = current, None
        for breakout in breakout_values:
            for sustained in sustained_values:
                candidate = _replay(events, start, {**settings, 'breakout_threshold': breakout, 'sustained_min_gain': sustained})
                average = candidate['items_per_covered_day'] or 0
                score = (abs(average - target_per_day), average > target_per_day,
                         abs(breakout - settings['breakout_threshold']) + abs(sustained - settings['sustained_min_gain']))
                if best_score is None or score < best_score:
                    best, best_score = candidate, score
        recommendation = {
            'settings': {key: best['settings'][key] for key in ('breakout_threshold', 'sustained_min_gain')},
            'replay': best,
            'target_reached': abs((best['items_per_covered_day'] or 0) - target_per_day) <= .5,
        }
    return {'start': start.isoformat(), 'end': end.isoformat(), 'days': days, 'target_per_day': target_per_day,
            'coverage': {'charts': len(scope), 'comparable_chart_days': pairs, 'expected_chart_days': total_chart_days,
                         'days_with_pairs': pair_days, 'days_with_sustained_windows': window_days,
                         'pair_coverage_pct': round(pairs / total_chart_days * 100, 1) if total_chart_days else None,
                         'sustained_coverage_pct': round(windows / total_chart_days * 100, 1) if total_chart_days else None,
                         'by_chart': chart_coverage,
                         'missing_pair_days': [row['date'] for row in daily if not row['comparable_charts']],
                         'excluded_chart_days_including_warmup': dict(excluded)},
            'current': current, 'recommendation': recommendation, 'sufficient_data': sufficient,
            'limitations': [
                'Chỉ đánh giá các BXH xuất hiện trong snapshot hoặc nhật ký thu thập của kỳ xem; chưa đo được độ phủ của nguồn chưa từng thu thập.',
                'Mô phỏng dùng cùng tên nhà cung cấp trong mỗi cặp/cửa sổ; thay nhà cung cấp cần tích lũy lại dữ liệu so sánh.',
                'Mức ≥7 ngày và ≥70% là quy tắc thận trọng của công cụ, chưa được kiểm định để dự báo lượng tin tương lai.',
                'Số tin là mỗi kênh với giả định gửi thành công một lượt/ngày; thực tế có thể khác do crawl nhiều lần, lỗi gửi, giờ gửi và lịch sử chống trùng.',
            ],
            'note': 'Đối chiếu lịch sử đã lưu, không phải dự báo hoặc số tin đã gửi. Chỉ dùng BXH có lần thu thập thành công, đầy đủ và đúng các rank đã lưu; bỏ Search/SteamSpy và ngày không rõ độ phủ. Một lượt gửi thành công/ngày, tối đa 5 mục mỗi loại, giữ thời gian chờ; bền vững gộp thành một tin. Bộ đếm bắt đầu trước kỳ xem, không đọc hay sửa lịch sử gửi thật. Mỗi game/cửa hàng/quốc gia/BXH tính riêng. Đề xuất cần ≥7 ngày đối chiếu và ≥70% ngày đủ dữ liệu cho từng loại đang bật trên từng BXH. Quy tắc độ phủ nghiêm hơn cảnh báo đang chạy, vốn còn chấp nhận một số dữ liệu lịch sử cũ. Không gửi thông báo hoặc thay đổi cấu hình khi xem trước.'}
