"""Comparable market series and user-supplied event annotations with source links."""

from datetime import date, datetime
from typing import Literal, Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field, HttpUrl

from app.analytics.trend_analyzer import TrendAnalyzer
from app.database.db import get_db_connection

router = APIRouter()


class EventInput(BaseModel):
    event_date: date
    event_type: Literal["update", "sale", "release", "liveops", "other"]
    title: str = Field(min_length=1, max_length=160)
    source_url: HttpUrl
    notes: str = Field(default="", max_length=2000)


def game_events(game_id):
    conn = get_db_connection()
    try:
        return [dict(r) for r in conn.execute("SELECT * FROM game_events WHERE game_id = ? ORDER BY event_date, id", (game_id,)).fetchall()]
    finally:
        conn.close()


@router.get("/api/research/game/{game_id}")
def research_game(game_id: str, days: int = Query(30, ge=7, le=90), platform: Optional[str] = None,
                  ranking_type: Optional[str] = None, target_date: Optional[date] = None):
    analyzer = TrendAnalyzer()
    conditions, params = ["game_id = ?"], [game_id]
    for column, value in (("platform", platform), ("ranking_type", ranking_type)):
        if value:
            conditions.append(f"{column} = ?")
            params.append(value)
    if target_date:
        conditions.append("snapshot_date <= ?")
        params.append(target_date.isoformat())
    conn = get_db_connection()
    try:
        charts = [dict(r) for r in conn.execute(f"""SELECT platform, country, ranking_type, rank_source,
            MAX(snapshot_date) AS last_date FROM snapshots WHERE {' AND '.join(conditions)}
            GROUP BY platform, country, ranking_type, rank_source ORDER BY platform, ranking_type, country""", params).fetchall()]
    finally:
        conn.close()
    # One chart definition per plot; users can explicitly switch to another definition.
    if charts and not (platform and ranking_type):
        latest = analyzer._latest_chart_record(game_id, platform=platform, ranking_type=ranking_type,
                                                target_date=target_date.isoformat() if target_date else None)
        selected_platform, selected_type = latest["platform"], latest["ranking_type"]
    else:
        selected_platform, selected_type = platform, ranking_type
    end = target_date.isoformat() if target_date else max((c["last_date"] for c in charts), default=date.today().isoformat())
    selected = [c for c in charts if c["platform"] == selected_platform and c["ranking_type"] == selected_type]
    series = [{**c, "points": analyzer.get_game_history(game_id, days, c["platform"], c["country"], c["ranking_type"], end)} for c in selected]
    return {"game_id": game_id, "days": days, "end_date": end, "charts": charts, "series": series,
            "events": game_events(game_id), "note": "So sánh cùng cửa hàng và loại bảng. Sự kiện do người dùng nhập kèm nguồn; mốc trùng biến động không chứng minh quan hệ nhân quả."}


@router.post("/api/research/game/{game_id}/events", status_code=201)
def add_event(game_id: str, payload: EventInput):
    if not payload.title.strip():
        raise HTTPException(422, "Cần tiêu đề sự kiện")
    conn = get_db_connection()
    try:
        if not conn.execute("SELECT 1 FROM snapshots WHERE game_id = ? LIMIT 1", (game_id,)).fetchone():
            raise HTTPException(404, "Không tìm thấy game")
        cur = conn.execute("""INSERT INTO game_events (game_id, event_date, event_type, title, source_url, notes, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)""", (game_id, payload.event_date.isoformat(), payload.event_type,
            payload.title.strip(), str(payload.source_url), payload.notes.strip(), datetime.now().isoformat(timespec="seconds")))
        conn.commit()
        return {"id": cur.lastrowid, "status": "created"}
    finally:
        conn.close()


@router.delete("/api/research/events/{event_id}")
def delete_event(event_id: int):
    conn = get_db_connection()
    try:
        cur = conn.execute("DELETE FROM game_events WHERE id = ?", (event_id,))
        conn.commit()
        if not cur.rowcount:
            raise HTTPException(404, "Không tìm thấy sự kiện")
        return {"status": "deleted"}
    finally:
        conn.close()
