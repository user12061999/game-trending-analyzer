"""Validated watch targets, independent of membership in crawled ranking lists."""

import re
from datetime import datetime

from app.config import SUPPORTED_COUNTRIES
from app.database.db import get_db_connection


def upsert_target(data):
    platform, country = data["platform"], data["country"].lower()
    gid = data["game_id"].strip()
    rtype = data["ranking_type"]
    title = data.get("title", "").strip() or gid
    if platform == "mobile_appstore":
        gid = "ios_" + gid.removeprefix("ios_")
        valid = re.fullmatch(r"ios_\d+", gid)
    elif platform == "mobile_googleplay":
        gid = "gp_" + gid.removeprefix("gp_")
        valid = re.fullmatch(r"gp_[A-Za-z][\w]*(?:\.[A-Za-z_][\w]*)+", gid)
    else:
        valid = re.fullmatch(r"\d+", gid)
    if not valid:
        raise ValueError("ID game không đúng định dạng cửa hàng")
    if country not in {c["code"] for c in SUPPORTED_COUNTRIES}:
        raise ValueError("Quốc gia không được hỗ trợ")
    if platform == "pc_steam" and (country != "global" or rtype != "most_played"):
        raise ValueError("Steam dùng global / most_played; giá theo cửa hàng US được ghi là USD")
    if platform != "pc_steam" and (country == "global" or rtype not in ("top_free", "top_grossing")):
        raise ValueError("Mobile cần quốc gia cụ thể và Top Free hoặc Top Grossing")
    conn = get_db_connection()
    try:
        conn.execute("""INSERT INTO watch_targets(game_id,title,platform,country,ranking_type,created_at)
            VALUES (?,?,?,?,?,?) ON CONFLICT(game_id,platform,country,ranking_type) DO UPDATE SET active=1,title=excluded.title""",
            (gid, title[:200], platform, country, rtype, datetime.now().isoformat(timespec="seconds")))
        conn.execute("""INSERT OR IGNORE INTO watchlist(game_id,title,platform,country,added_at)
            VALUES(?,?,?,?,?)""", (gid, title[:200], platform, country, datetime.now().isoformat(timespec="seconds")))
        target = dict(conn.execute("SELECT * FROM watch_targets WHERE game_id=? AND platform=? AND country=? AND ranking_type=?", (gid, platform, country, rtype)).fetchone())
        conn.commit()
        return target
    finally:
        conn.close()


def list_targets():
    conn = get_db_connection()
    try:
        rows = [dict(r) for r in conn.execute("SELECT * FROM watch_targets ORDER BY active DESC,title,country,ranking_type")]
        for row in rows:
            latest = conn.execute("SELECT * FROM watch_observations WHERE target_id=? ORDER BY id DESC LIMIT 1", (row["id"],)).fetchone()
            row["latest_observation"] = dict(latest) if latest else None
        return rows
    finally:
        conn.close()
