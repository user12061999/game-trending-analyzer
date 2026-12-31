"""Crawl trigger and status."""

from typing import Optional, List
from datetime import date, datetime

from fastapi import APIRouter, Query, BackgroundTasks, Request, HTTPException
from fastapi.responses import HTMLResponse, StreamingResponse, Response

from app.config import SUPPORTED_COUNTRIES, PLATFORMS, RANKING_TYPES, BASE_DIR, DEFAULT_CRAWL_COUNTRIES
from app.database.db import (
    get_db_connection,
    add_to_watchlist,
    remove_from_watchlist,
    is_game_in_watchlist,
    get_upcoming_mobile_games,
    get_upcoming_game_by_id,
    toggle_track_upcoming_game,
    get_radar_threat_stats,
)
from app.services.container import (
    crawl_service,
)

router = APIRouter()


def _countries(value):
    if value is None:
        return None
    codes = [c.strip().lower() for c in value.split(",") if c.strip()]
    if not codes or not set(codes).issubset({c["code"] for c in SUPPORTED_COUNTRIES}):
        raise HTTPException(422, "Quốc gia crawl không hợp lệ")
    return codes


@router.post("/api/crawl")
async def trigger_crawl(countries: Optional[str] = None):
    country_list = _countries(countries)
    if not crawl_service.run_crawl_async(countries=country_list, reason="manual"):
        return {"status": "busy", "message": "Một tác vụ crawl đang chạy trong nền, vui lòng đợi."}
    return {"status": "started", "message": f"Đang bắt đầu crawl dữ liệu cho: {', '.join(country_list or DEFAULT_CRAWL_COUNTRIES)}"}


@router.post("/api/crawl/retry")
async def retry_crawl(countries: Optional[str] = None, source_key: Optional[str] = None, android_only: bool = False):
    from app.services.crawl_coverage import expected_sources
    selected = _countries(countries)
    if source_key and source_key not in {s["key"] for s in expected_sources(selected)}:
        raise HTTPException(422, "Nguồn crawl không nằm trong cấu hình hiện tại")
    if not crawl_service.run_crawl_async(countries=selected, reason="retry-missing", retry_missing=True,
                                         source_key=source_key, android_only=android_only):
        return {"status": "busy", "message": "Một tác vụ crawl đang chạy."}
    return {"status": "started", "message": "Đang crawl lại nguồn lỗi, thiếu hoặc chưa đầy đủ."}

@router.get("/api/crawl/status")
async def get_crawl_status():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM crawl_history ORDER BY id DESC LIMIT 15")
    logs = [dict(row) for row in cursor.fetchall()]
    conn.close()
    from app.services.crawl_coverage import daily_coverage
    return {
        "coverage": daily_coverage(),
        "is_crawling": crawl_service.is_crawling,
        "last_run": crawl_service.last_run,
        "last_alerts": crawl_service.last_alerts,
        "next_scheduled_run": crawl_service.next_scheduled_run(),
        "next_source_retry": crawl_service.next_retry_run(),
        "recent_logs": logs
    }


@router.get('/api/crawl/coverage')
def get_crawl_coverage(days: int = Query(30, ge=1, le=90), end_date: Optional[date] = None):
    from app.services.crawl_coverage import coverage_history
    try:
        return coverage_history(days=days, end_date=end_date)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
