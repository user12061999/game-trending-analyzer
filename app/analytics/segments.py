"""User-curated mechanics and business models, with optional evidence links."""

from datetime import datetime
from urllib.parse import urlparse

from app.database.db import get_db_connection

CATALOG = {
    "mechanics": ["Idle", "Merge", "4X", "Roguelike", "Gacha", "Puzzle", "Tower Defense", "Match-3",
                  "MOBA", "Survival", "Simulation", "Shooter", "Runner", "Sort", "Block Puzzle", "Word Puzzle",
                  "Solitaire", "Auto Battler", "Battle Royale", "Social Deduction"],
    "monetization": ["Premium", "IAP", "Ads", "Hybrid Casual", "Subscription", "Battle Pass", "Cosmetic"],
}


def set_segments(game_id, mechanics, monetization, source_url="", notes=""):
    for dimension, values in (("mechanics", mechanics), ("monetization", monetization)):
        if not set(values).issubset(CATALOG[dimension]):
            raise ValueError("Nhãn phân khúc không hợp lệ")
    if source_url:
        parsed = urlparse(source_url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError("Nguồn phân khúc phải là URL HTTP(S)")
    conn = get_db_connection()
    try:
        if not conn.execute("SELECT 1 FROM snapshots WHERE game_id=? UNION ALL SELECT 1 FROM watch_targets WHERE game_id=? LIMIT 1", (game_id, game_id)).fetchone():
            raise ValueError("Chưa có game trong dữ liệu hoặc Watchlist")
        conn.execute("DELETE FROM game_segments WHERE game_id=?", (game_id,))
        for dimension, values in (("mechanics", mechanics), ("monetization", monetization)):
            conn.executemany("INSERT INTO game_segments(game_id,dimension,tag,source_url,notes,updated_at) VALUES (?,?,?,?,?,?)",
                [(game_id, dimension, tag, source_url, notes, datetime.now().isoformat(timespec="seconds")) for tag in sorted(set(values))])
        conn.commit()
    finally:
        conn.close()
    return get_segments(game_id)


def get_segments(game_id):
    conn = get_db_connection()
    try:
        rows = [dict(r) for r in conn.execute("SELECT * FROM game_segments WHERE game_id=? ORDER BY dimension,tag", (game_id,))]
        return {"game_id": game_id, "mechanics": [r["tag"] for r in rows if r["dimension"] == "mechanics"],
                "monetization": [r["tag"] for r in rows if r["dimension"] == "monetization"],
                "source_url": rows[0]["source_url"] if rows else "", "notes": rows[0]["notes"] if rows else "",
                "origin": "user_curated", "updated_at": rows[0]["updated_at"] if rows else None}
    finally:
        conn.close()
