"""Expected daily sources and completeness, including sources never attempted."""

from collections import Counter, defaultdict
from datetime import date, datetime, timedelta

from app.config import DEFAULT_CRAWL_COUNTRIES
from app.database.db import get_db_connection

SAMPLE_TYPES = ("search_free", "search_grossing", "activity")


def chart_run_status(source, row):
    """A non-empty discovery sample is collected even if it has fewer than N rows."""
    if not row or (source.get("config_hash") and source["config_hash"] != row["config_hash"]):
        return "missing"
    if row["status"] != "success":
        return "failed"
    if row["items_count"] <= 0 or row["top_n"] != source["top_n"]:
        return "partial"
    if row["is_complete"] or source["ranking_type"] in SAMPLE_TYPES:
        return "complete"
    return "partial"


def expected_sources(countries=None):
    requested_countries = countries
    countries = sorted({c.lower() for c in (countries if countries is not None else DEFAULT_CRAWL_COUNTRIES)} - {"global"})
    sources = [
        {"platform": "pc_steam", "country": "global", "ranking_type": "most_played", "top_n": 50},
        {"platform": "pc_steam", "country": "global", "ranking_type": "activity", "top_n": 50},
    ]
    for country in countries:
        for platform, types, limit in (("mobile_appstore", ("top_free", "top_grossing"), 50),
                                       ("mobile_googleplay", ("search_free", "search_grossing"), 30)):
            sources.extend({"platform": platform, "country": country, "ranking_type": kind, "top_n": limit} for kind in types)
    from app.services.android_source import source_settings, source_fingerprint
    feed = source_settings()
    if feed["enabled"]:
        feed_countries = feed["countries"] if requested_countries is None else set(feed["countries"]) & set(countries)
        for country in sorted(feed_countries):
            sources.extend({"platform": "mobile_googleplay", "country": country, "ranking_type": "external_" + kind,
                            "top_n": feed["top_n"], "source_name": "android_feed", "config_hash": source_fingerprint(feed)} for kind in feed["ranking_types"])
    for source in sources:
        source.setdefault("source_name", "crawler")
        source["key"] = ":".join(source[k] for k in ("platform", "country", "ranking_type"))
    return sources


def source_coverage(source, run, observations, legacy_log=None):
    """Reconcile a manifest with stored daily rows without inventing old manifests."""
    from app.data_quality import infer_rank_source

    run = dict(run) if run is not None else None
    legacy_log = dict(legacy_log) if legacy_log is not None else None
    observed = len(observations)
    result = {**source, 'status': 'missing', 'reason': 'not_attempted',
              'items_count': run['items_count'] if run else observed,
              'recorded_items_count': run['items_count'] if run else None,
              'observed_items_count': observed,
              'last_attempt': run['collected_at'] if run else (legacy_log['crawled_at'] if legacy_log else None),
              'error': run.get('error_message') if run else (legacy_log.get('error_message') if legacy_log else None)}
    if run is None:
        if legacy_log and legacy_log['status'] != 'success':
            result.update(status='failed', reason='legacy_failure')
        elif observed:
            result['reason'] = 'unverified_completeness'
        elif legacy_log:
            result['reason'] = 'legacy_log_without_snapshot'
        return result
    if source.get('config_hash') and source['config_hash'] != run.get('config_hash'):
        return {**result, 'reason': 'configuration_changed'}
    state = chart_run_status(source, run)
    if state == 'failed':
        return {**result, 'status': state, 'reason': 'source_failed'}
    if state != 'complete':
        reason = 'top_n_changed' if run['top_n'] != source['top_n'] else 'incomplete_result'
        return {**result, 'status': state, 'reason': reason}

    expected_provenance = ('external_chart' if source['ranking_type'].startswith('external_')
                           else infer_rank_source(source['platform'], source['ranking_type']))
    if (run.get('rank_source') != expected_provenance
            or any(row.get('rank_source') != expected_provenance for row in observations)):
        return {**result, 'status': 'partial', 'reason': 'provenance_mismatch'}
    ranks = [row.get('rank') for row in observations]
    games = [row.get('game_id') for row in observations]
    is_sample = source['ranking_type'] in SAMPLE_TYPES
    valid_ranks = (all(isinstance(rank, int) and 1 <= rank <= source['top_n'] for rank in ranks)
                   and len(set(ranks)) == observed)
    if (not observed or observed != run['items_count'] or not valid_ranks
            or any(not game for game in games) or len(set(games)) != observed
            or (not is_sample and sorted(ranks) != list(range(1, source['top_n'] + 1)))):
        return {**result, 'status': 'partial', 'reason': 'snapshot_mismatch'}
    urls = {row.get('source_url') or '' for row in observations}
    if run.get('source_url') and (run['source_url'] not in urls or (not is_sample and len(urls) != 1)):
        return {**result, 'status': 'partial', 'reason': 'provenance_mismatch'}
    return {**result, 'status': 'complete', 'reason': 'sample_collected' if is_sample else 'confirmed_complete'}


def _observed_window(conn, start, end, now):
    grouped = defaultdict(list)
    records = Counter()
    rows = conn.execute("""SELECT snapshot_date,platform,country,ranking_type,rank,game_id,rank_source,source_url
        FROM snapshots WHERE period_type='daily' AND snapshot_date BETWEEN ? AND ?
        AND datetime(snapshot_time)<=datetime(?)
        ORDER BY id LIMIT 500001""", (start, end, now.isoformat(timespec='microseconds'))).fetchall()
    if len(rows) > 500000:
        raise ValueError('Quá nhiều dữ liệu để đối chiếu; chọn cửa sổ ngắn hơn.')
    for raw in rows:
        row = dict(raw)
        grouped[(row['platform'], row['country'], row['ranking_type'], row['snapshot_date'])].append(row)
        records[row['snapshot_date']] += 1
    runs = {}
    for raw in conn.execute("""SELECT * FROM chart_runs WHERE snapshot_date BETWEEN ? AND ?
        AND datetime(collected_at)<=datetime(?) ORDER BY datetime(collected_at),collected_at,id""",
        (start, end, now.isoformat(timespec='microseconds'))):
        row = dict(raw)
        runs[(row['platform'], row['country'], row['ranking_type'], row['snapshot_date'], row['source_name'])] = row
    logs = {}
    for raw in conn.execute("""SELECT * FROM crawl_history WHERE date(crawled_at) BETWEEN ? AND ?
        AND datetime(crawled_at)<=datetime(?) ORDER BY datetime(crawled_at),id""",
        (start, end, now.isoformat(timespec='microseconds'))):
        row = dict(raw)
        logs[(row['platform'], row['country'], row['ranking_type'], row['crawled_at'][:10])] = row
    return grouped, records, runs, logs


def _day_sources(specs, day, grouped, runs, logs):
    sources = []
    for source in specs:
        key = (source['platform'], source['country'], source['ranking_type'], day)
        sources.append(source_coverage(source, runs.get((*key, source['source_name'])),
                                       grouped.get(key, []), logs.get(key)))
    return sources


def daily_coverage(countries=None, target_date=None):
    day = (target_date or date.today()).isoformat()
    conn = get_db_connection()
    try:
        conn.execute('BEGIN')
        grouped, _, runs, logs = _observed_window(conn, day, day, datetime.now())
        sources = _day_sources(expected_sources(countries), day, grouped, runs, logs)
    finally:
        conn.close()
    complete = sum(source['status'] == 'complete' for source in sources)
    return {'date': day, 'expected': len(sources), 'complete': complete, 'pending': len(sources) - complete,
            'sources': sources, 'all_complete': complete == len(sources)}


def coverage_history(days=30, end_date=None, countries=None, connection=None, now=None):
    """Read-only audit against today's source configuration, including unknown old days."""
    now = now or datetime.now()
    end = end_date or now.date()
    if isinstance(days, bool) or not isinstance(days, int) or not 1 <= days <= 90 or end > now.date():
        raise ValueError('Chọn 1–90 ngày và ngày cuối không ở tương lai.')
    start = end - timedelta(days=days - 1)
    specs = expected_sources(countries)
    ranked = [source for source in specs if source['ranking_type'] not in SAMPLE_TYPES]
    samples = len(specs) - len(ranked)
    conn = connection or get_db_connection()
    try:
        if not conn.in_transaction:
            conn.execute('BEGIN')
        grouped, records, runs, logs = _observed_window(conn, start.isoformat(), end.isoformat(), now)
    finally:
        if connection is None:
            conn.close()
    by_source = {source['key']: {**source, 'counts': Counter(), 'days_with_snapshots': 0,
                 'first_run_date': None, 'last_observed_date': None, 'last_complete_date': None}
                 for source in specs}
    buckets = ('complete', 'unverified', 'failed', 'partial', 'missing', 'configuration_changed')
    total = Counter({bucket: 0 for bucket in buckets})
    daily = []
    for offset in range(days):
        day = (start + timedelta(days=offset)).isoformat()
        counts = Counter({bucket: 0 for bucket in buckets})
        collected = 0
        for source in _day_sources(specs, day, grouped, runs, logs):
            summary = by_source[source['key']]
            if source['reason'] == 'unverified_completeness':
                bucket = 'unverified'
            elif source['reason'] == 'configuration_changed':
                bucket = 'configuration_changed'
            else:
                bucket = source['status']
            summary['counts'][bucket] += 1
            if source['observed_items_count']:
                summary['days_with_snapshots'] += 1
                summary['last_observed_date'] = day
            if source['recorded_items_count'] is not None and summary['first_run_date'] is None:
                summary['first_run_date'] = day
            if source['status'] == 'complete':
                summary['last_complete_date'] = day
            if source['ranking_type'] in SAMPLE_TYPES:
                collected += source['status'] == 'complete'
            else:
                counts[bucket] += 1
                total[bucket] += 1
        daily.append({'date': day, 'records': records[day], 'complete_charts': counts['complete'],
                      'unverified_charts': counts['unverified'], 'failed_charts': counts['failed'],
                      'partial_charts': counts['partial'], 'missing_charts': counts['missing'],
                      'changed_config_charts': counts['configuration_changed'], 'samples_collected': collected,
                      'is_current_day': day == now.date().isoformat()})
    return {'start': start.isoformat(), 'end': end.isoformat(), 'days': days,
            'expected_charts': len(ranked), 'expected_samples': samples,
            'ranked_chart_days': dict(total), 'expected_ranked_chart_days': len(ranked) * days,
            'days_with_any_snapshot': sum(row['records'] > 0 for row in daily),
            'days_without_any_snapshot': sum(row['records'] == 0 for row in daily),
            'missing_snapshot_dates': [row['date'] for row in daily if row['records'] == 0],
            'days_with_unverified_charts': sum(row['unverified_charts'] > 0 for row in daily),
            'daily': daily, 'sources': list(by_source.values()),
            'generated_at': now.isoformat(timespec='seconds'),
            'limitations': [
                'Đối chiếu với cấu hình nguồn hiện tại; chưa có lịch sử đầy đủ về thời điểm từng nguồn được bật/tắt.',
                'Snapshot cũ không có xác nhận đầy đủ được giữ là chưa kiểm chứng; không tự tạo lại chart_runs quá khứ.',
                'Ngày hiện tại còn đang diễn ra. Không có snapshot hoặc log không đủ xác định máy tắt, chưa đăng nhập hay tác vụ không chạy.',
                'Google Play Search và Steam activity là mẫu khám phá; thu được mẫu không chứng minh đủ một bảng xếp hạng.',
                'chart_runs lưu kết quả cuối mỗi nguồn/ngày, không lưu toàn bộ lịch sử từng lần thử.',
            ]}
