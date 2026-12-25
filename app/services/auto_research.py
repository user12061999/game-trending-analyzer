"""Rate-limited, opt-in store research shared by the dashboard and crawl task."""
import json
import logging
import time
from contextlib import closing
from datetime import date
from uuid import uuid4

from app.analytics.design_radar import design_radar
from app.analytics.gameplay_classifier import classify_gameplay
from app.database.db import get_db_connection
from app.services.gameplay_scans import attach_scan_summaries, cached_scan, save_scan
from app.services.store_client import StoreClient

logger = logging.getLogger(__name__)
BATCH = 10
DAILY = 20
INTERVAL = 3
STALE = 600


def status():
    with closing(get_db_connection()) as db:
        row = dict(db.execute('SELECT * FROM auto_research WHERE id=1').fetchone())
    row.pop('attempted')
    row.pop('run_id')
    if row['day'] != date.today().isoformat():
        row['used'] = 0
    if row['state'] == 'running' and row['updated'] < time.time() - STALE:
        row['state'] = 'interrupted'
    return dict(row, daily=DAILY, batch=BATCH, interval=INTERVAL)


def configure(enabled):
    with closing(get_db_connection()) as db, db:
        db.execute('UPDATE auto_research SET enabled=? WHERE id=1', (enabled,))
    return status()


def claim():
    day = date.today().isoformat()
    token = uuid4().hex
    with closing(get_db_connection()) as db, db:
        changed = db.execute('''UPDATE auto_research SET run_id=?, state='running', updated=?,
            used=CASE WHEN day=? THEN used ELSE 0 END,
            attempted=CASE WHEN day=? THEN attempted ELSE '[]' END,
            day=?, total=0, done=0, found=0, errors=0, title=''
            WHERE id=1 AND enabled=1 AND (day<>? OR used<?)
            AND (state<>'running' OR updated<?)''',
            (token, time.time(), day, day, day, day, DAILY, time.time()-STALE))
        return token if changed.rowcount else None


def _key(game):
    return [game['platform'], game['country'], game['game_id']]


def run(token):
    with closing(get_db_connection()) as db:
        def update(fields, *args, active=False):
            condition = ' AND enabled=1 AND used<?' if active else ''
            with db:
                return db.execute(f'UPDATE auto_research SET {fields}, updated=? WHERE run_id=?' + condition,
                                  (*args, time.time(), token, *([DAILY] if active else []))).rowcount

        try:
            row = db.execute('SELECT * FROM auto_research WHERE run_id=?', (token,)).fetchone()
            if not row:
                return
            day = date.fromisoformat(row['day'])
            attempted = json.loads(row['attempted'])
            games = design_radar(day)['unclassified']
            attach_scan_summaries(games)
            batch = [g for g in games if 'scan' not in g and _key(g) not in attempted][:min(BATCH, DAILY-row['used'])]
            update('total=?', len(batch))
            for i, game in enumerate(batch):
                if i:
                    time.sleep(INTERVAL)
                attempted.append(_key(game))
                if day != date.today() or not update('title=?, used=used+1, attempted=?',
                        game['title'], json.dumps(attempted), active=True):
                    update("state='stopped', title=''")
                    return
                try:
                    result = cached_scan(*_key(game))
                    if not result:
                        data = StoreClient().metadata(game)
                        store = {'description': data.get('description') or '', 'source_url': data.get('source_url')}
                        result = classify_gameplay(store['description'], 'local')
                        save_scan(*_key(game), store, result)
                    update('done=done+1, found=found+?', bool(result['suggestions']))
                except Exception as exc:
                    logger.warning('Store research failed for %s: %s', game['game_id'], type(exc).__name__)
                    update('done=done+1, errors=errors+1')
            update("state='completed', title=''")
        except Exception:
            update("state='failed', title=''")
            logger.exception('Auto research failed')
