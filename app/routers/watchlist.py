"""Watchlist and upcoming-games radar."""

from typing import Optional, List
from datetime import date, datetime

from fastapi import APIRouter, Query, BackgroundTasks, Request, HTTPException
from pydantic import BaseModel, Field
from typing import Literal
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
    orchestrator,
    analyzer,
    notifier,
)

router = APIRouter()


class RadarEntry(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    developer: str = Field(default="", max_length=200)
    publisher: str = Field(default="", max_length=200)
    platform: Literal["iOS", "Android", "iOS / Android", "iOS / Android / PC"] = "iOS / Android"
    regions: str = Field(default="VN", min_length=1, max_length=200)
    genre: str = Field(default="", max_length=120)
    expected_release_date: Optional[date] = None
    status: Literal["ANNOUNCED", "PRE_REGISTRATION", "CBT", "POSTPONED", "RELEASED", "CANCELLED"] = "ANNOUNCED"
    verification_status: Literal["unverified", "verified"] = "unverified"
    source_url: str = Field(default="", max_length=2000)
    last_verified_at: Optional[date] = None
    verification_notes: str = Field(default="", max_length=2000)
    store_url: str = Field(default="", max_length=2000)
    icon_url: str = Field(default="", max_length=2000)
    banner_url: str = Field(default="", max_length=2000)


# --- Watchlist & Rival Tracker Endpoints ---
@router.get("/api/watchlist")
async def get_watchlist_api():
    return analyzer.get_watchlist_dashboard_data()

@router.post("/api/watchlist")
async def add_watchlist_api(request: Request):
    payload = await request.json()
    game_id = payload.get("game_id")
    notes = payload.get("notes", "")
    is_rival = int(payload.get("is_rival", 0))

    if not game_id:
        return {"error": "Thiếu game_id"}

    details = analyzer.get_game_details(game_id, platform=payload.get("platform"), country=payload.get("country"), ranking_type=payload.get("ranking_type"))
    if not details or not details.get("game"):
        return {"error": "Không tìm thấy tựa game này"}

    g = details["game"]
    add_to_watchlist(
        game_id=game_id,
        title=g.get("title", ""),
        developer=g.get("developer", ""),
        platform=g.get("platform", ""),
        country=g.get("country", ""),
        genre=g.get("genre", ""),
        icon_url=g.get("icon_url", ""),
        store_url=g.get("store_url", ""),
        notes=notes,
        is_rival=is_rival
    )
    from app.services.watch_targets import upsert_target
    try:
        upsert_target({"game_id": game_id, "title": g["title"], "platform": g["platform"], "country": g["country"],
                       "ranking_type": g["ranking_type"].removeprefix("external_") if g["ranking_type"] in ("top_free", "external_top_free") else ("most_played" if g["platform"] == "pc_steam" else "top_grossing")})
    except ValueError:
        pass  # Preserve support for legacy non-store IDs, which cannot be fetched directly.
    return {"status": "success", "message": f"Đã thêm {g.get('title')} vào danh sách theo dõi", "is_in_watchlist": True}

# --- Mobile Upcoming & Pre-registration Radar Endpoints ---
@router.get("/api/radar/upcoming")
async def get_upcoming_radar(
    region: Optional[str] = Query(None),
    genre: Optional[str] = Query(None),
    threat_level: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    verification_status: Optional[Literal["all", "verified", "unverified"]] = None,
    include_archived: bool = False,
):
    games = get_upcoming_mobile_games(region=region, genre=genre, threat_level=threat_level, search=search,
                                     verification_status=verification_status, include_archived=include_archived)
    return {"games": games, "total": len(games)}


@router.post("/api/radar/entries", status_code=201)
def create_radar_entry(payload: RadarEntry):
    from app.services.radar_registry import save_entry
    try:
        return save_entry(payload.model_dump())
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.put("/api/radar/entries/{entry_id}")
def update_radar_entry(entry_id: int, payload: RadarEntry):
    from app.services.radar_registry import save_entry
    try:
        return save_entry(payload.model_dump(), entry_id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc

@router.get("/api/radar/stats")
async def get_radar_stats():
    return get_radar_threat_stats()

@router.post("/api/radar/refresh")
async def refresh_radar_data():
    res = orchestrator.mobile_radar_crawler.run_radar_update()
    return {"status": "success", "result": res}

@router.delete("/api/watchlist/{game_id}")
async def remove_watchlist_api(game_id: str):
    remove_from_watchlist(game_id)
    conn = get_db_connection()
    try:
        conn.execute("UPDATE watch_targets SET active=0 WHERE game_id=?", (game_id,))
        conn.commit()
    finally:
        conn.close()
    return {"status": "success", "message": "Đã xóa khỏi danh sách theo dõi", "is_in_watchlist": False}

@router.get("/api/watchlist/check/{game_id}")
async def check_watchlist_api(game_id: str):
    return {"game_id": game_id, "in_watchlist": is_game_in_watchlist(game_id)}

@router.get("/api/radar/game/{game_id}")
async def get_radar_game(game_id: int):
    game = get_upcoming_game_by_id(game_id)
    if not game:
        return {"error": "Không tìm thấy game trong radar"}
    return game

@router.post("/api/radar/track/{game_id}")
async def track_radar_game(game_id: int):
    is_tracked = toggle_track_upcoming_game(game_id)
    return {"status": "success", "game_id": game_id, "is_tracked": is_tracked}

@router.post("/api/radar/alert-test/{game_id}")
async def send_radar_alert_test(game_id: int):
    game = get_upcoming_game_by_id(game_id)
    if not game:
        return {"error": "Không tìm thấy game"}
    sent = notifier.dispatch_radar_threat_alert(game)
    return {"status": "success", "alert_dispatched": sent}
