"""Cache public store scans separately from human-reviewed segments."""
import json
from contextlib import closing
from datetime import datetime, timedelta, timezone

from app.analytics.gameplay_classifier import classify_gameplay
from app.database.db import get_db_connection


RULE_VERSION = 3
TTL = timedelta(days=7)


def init_scan_cache(conn):
    conn.execute('''CREATE TABLE IF NOT EXISTS gameplay_scans (
        platform TEXT NOT NULL, country TEXT NOT NULL, game_id TEXT NOT NULL,
        scanned_at TEXT NOT NULL, version INTEGER NOT NULL, description TEXT NOT NULL,
        source_url TEXT, result_json TEXT NOT NULL,
        PRIMARY KEY(platform, country, game_id))''')


def _cutoff():
    return (datetime.now(timezone.utc) - TTL).isoformat()


def _result(row):
    # Reuse the original description until it expires. A rule change alone
    # should never cause a new store request or advance the scan timestamp.
    if row['version'] != RULE_VERSION:
        return classify_gameplay(row['description'], mode='local')
    return json.loads(row['result_json'])


def cached_scan(platform, country, game_id):
    with closing(get_db_connection()) as conn:
        row = conn.execute('''SELECT * FROM gameplay_scans WHERE platform=? AND country=?
            AND game_id=? AND scanned_at>?''',
            (platform, country, game_id, _cutoff())).fetchone()
    if row:
        return dict(_result(row), description=row['description'],
                    source_url=row['source_url'], scanned_at=row['scanned_at'])


def save_scan(platform, country, game_id, store, result):
    now = datetime.now(timezone.utc).isoformat()
    with closing(get_db_connection()) as conn, conn:
        conn.execute('''INSERT OR REPLACE INTO gameplay_scans
            (platform,country,game_id,scanned_at,version,description,source_url,result_json)
            VALUES (?,?,?,?,?,?,?,?)''', (platform, country, game_id, now, RULE_VERSION,
            store['description'], store.get('source_url'), json.dumps(result, ensure_ascii=False)))
    return dict(result, **store, scanned_at=now)


def attach_scan_summaries(games):
    # Only return labels for the queue. Fetch full evidence when the profile is opened.
    targets = {(g['platform'], g['country'], g['game_id']): g for g in games}
    keys = list(targets)
    with closing(get_db_connection()) as conn:
        for start in range(0, len(keys), 200):
            chunk = keys[start:start+200]
            placeholders = ','.join(['(?,?,?)'] * len(chunk))
            rows = conn.execute(f'''SELECT platform,country,game_id,scanned_at,result_json,version,description
                FROM gameplay_scans WHERE scanned_at>?
                AND (platform,country,game_id) IN (VALUES {placeholders})''',
                [_cutoff(), *(v for key in chunk for v in key)])
            for row in rows:
                items = _result(row)['suggestions']
                targets[tuple(row)[:3]]['scan'] = dict(scanned_at=row['scanned_at'], suggestions=[
                    {'label': item['label'], 'dimension': item['dimension'], 'confidence': item['confidence']}
                    for item in items])
