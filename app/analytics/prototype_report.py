"""Scoped observations and design hypotheses for the one-click playtest."""

from datetime import date, timedelta
from hashlib import sha256
import re

from app.analytics.review_trends import compare_reviews
from app.analytics.segments import get_segments
from app.database.db import get_db_connection


def choose_mode(tags, genre, title):
    for label, text in [('Nhãn do bạn lưu', ' '.join(tags)), ('Thể loại', genre), ('Từ khóa tên game', title)]:
        if re.search(r'idle|tycoon|simulation|management|strategy|4x|farm|tower defense', text, re.I):
            return 'garden', label
        if re.search(r'merge|match|puzzle|sort|block|logic|cube|sudoku|triple', text, re.I):
            return 'prism', label
        if re.search(r'action|surviv|runner|racing|shooter|moba|roguelike|sports|adventure|rpg|surf|dash', text, re.I):
            return 'orbit', label
    return 'prism', 'Chưa nhận diện được cơ chế, dùng mẫu mặc định'


def prototype_report(game_id, platform, country, ranking_type, end: date):
    start = end - timedelta(days=29)
    scope = (game_id, platform, country, ranking_type)
    conn = get_db_connection()
    try:
        rows = [dict(r) for r in conn.execute('''SELECT snapshot_date,rank,rank_source,source_url,title,genre,player_count
            FROM snapshots WHERE game_id=? AND platform=? AND country=? AND ranking_type=?
            AND snapshot_date BETWEEN ? AND ? ORDER BY snapshot_date''', (*scope, start.isoformat(), end.isoformat()))]
        if not rows:
            return None
        events = [dict(r) for r in conn.execute('''SELECT event_date,title,source_url FROM game_events
            WHERE game_id=? AND (coalesce(platform,'')='' OR platform=?) AND (coalesce(country,'')='' OR country=?)
            AND event_date BETWEEN ? AND ? ORDER BY event_date DESC LIMIT 5''',
            (*scope[:3], start.isoformat(), end.isoformat()))]
    finally:
        conn.close()
    latest = rows[-1]
    tags = get_segments(game_id)
    mode, basis = choose_mode(tags['mechanics'], latest['genre'] or '', latest['title'])
    reviews = compare_reviews(*scope[:3], days=15, end_date=end)
    points = [r for r in rows if r['rank_source'] in ('official_chart', 'external_chart')]
    moves = []
    for a, b in zip(points, points[1:]):
        moves.append({'start': a['snapshot_date'], 'end': b['snapshot_date'], 'gain': a['rank'] - b['rank'],
                      'days': (date.fromisoformat(b['snapshot_date']) - date.fromisoformat(a['snapshot_date'])).days})
    trend = None
    if points:
        trend = {'best': min(r['rank'] for r in points), 'top10': sum(r['rank'] <= 10 for r in points),
                 'count': len(points), 'last_move': moves[-1] if moves else None,
                 'largest_move': max(moves, key=lambda m: abs(m['gain']), default=None)}
    return {'title': latest['title'], 'genre': latest['genre'], 'platform': platform, 'country': country,
            'ranking_type': ranking_type, 'start': start, 'end': end, 'points': rows, 'trend': trend,
            'events': events, 'tags': tags, 'reviews': reviews, 'mode': mode, 'basis': basis,
            'seed': int(sha256(f'{platform}/{game_id}'.encode()).hexdigest()[:8], 16)}
