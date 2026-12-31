"""Read dated Radar observations without publishing provider credentials."""
from collections import Counter, defaultdict
from itertools import groupby
from operator import itemgetter

from app.services.crawl_coverage import source_coverage


_CHART_DAY = itemgetter('platform', 'ranking_type', 'country', 'snapshot_date')
_GAME_ORDER = itemgetter('rank', 'platform', 'game_id', 'country', 'ranking_type')
_GAME_FIELDS = ('snapshot_date', 'platform', 'ranking_type', 'country', 'game_id', 'title', 'genre',
                'developer', 'icon_url', 'rank')


def _provider(row, run):
    if row['rank_source'] == 'official_chart':
        return ('official_chart', run.get('source_name') or 'crawler')
    # The feed fingerprint covers the URL template before country/date substitution.
    # A manual CSV has no fingerprint, so compare its declared name and URL instead.
    name = (row['source_query'] or '').strip().casefold()
    identity = run.get('config_hash') or row['source_url']
    if identity or name:
        return ('external_chart', run.get('source_name'), name, identity)


def _observed_rows(sample, run):
    if run:
        # Use the Top N requested on the observation date, even if settings changed since.
        source = {field: run[field] for field in ('platform', 'country', 'ranking_type', 'top_n')}
        if source_coverage(source, run, sample)['status'] != 'complete':
            return
        if len({_provider(row, run) for row in sample}) != 1:
            return
    # Before manifests, repeated crawls sometimes left two games at the same rank.
    # Keep unambiguous observations but never use the conflict as a full Top 50.
    positions = Counter(row['rank'] for row in sample)
    for row in sample:
        rank = row['rank']
        if isinstance(rank, int) and 1 <= rank <= 50 and positions[rank] == 1 and row['game_id']:
            yield row


def radar_observations(conn, days, *, country='', ranking_type='all'):
    """Return current games and rank histories from one read transaction, ending on days[-1]."""
    dates = ','.join('?' for _ in days)
    scope = f"snapshot_date IN ({dates}) AND (?='' OR country=?) AND (?='all' OR ranking_type=?)"
    params = (*days, country, country, ranking_type, ranking_type)
    # The latest attempt wins, including a failed retry that left old rows in place.
    runs = {_CHART_DAY(r): dict(r) for r in conn.execute(
        f'SELECT * FROM chart_runs WHERE {scope} ORDER BY collected_at, id', params)}
    rows = conn.execute(f'''SELECT snapshot_date, platform, ranking_type, country, game_id, title, genre,
            developer, icon_url, rank, rank_source, source_query, source_url, source_country
        FROM snapshots WHERE {scope} AND period_type='daily' AND rank_source IN ('official_chart','external_chart')
        ORDER BY snapshot_date, platform, country, ranking_type''', params)
    history = defaultdict(dict)
    coverage = defaultdict(set)
    current = []
    for key, group in groupby(rows, _CHART_DAY):
        run = runs.get(key, {})
        sample = [dict(row) for row in group if not row['source_country'] or row['source_country'] == row['country']]
        for row in _observed_rows(sample, run):
            provider = _provider(row, run)
            if not provider:
                continue
            chart = (*key[:3], provider)
            day, rank = row['snapshot_date'], row['rank']
            history[chart, row['game_id']][day] = rank
            coverage[chart, day].add(rank)
            if day == days[-1]:
                current.append((chart, {field: row[field] for field in _GAME_FIELDS}))
    current.sort(key=lambda pair: _GAME_ORDER(pair[1]))
    return current, history, coverage
