"""Market data: dashboard page, rankings, game details, reports, exports, market signals."""

from typing import Annotated, Optional, List, Literal
from datetime import date, datetime
from decimal import Decimal

from fastapi import APIRouter, Query, BackgroundTasks, Request, HTTPException
from pydantic import BaseModel, Field, PositiveInt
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
    analyzer,
    report_generator,
)

from app.analytics.market_signals import MarketSignals
from app.analytics.opportunity_radar import daily_brief
from app.analytics.research_picks import research_picks
from app.analytics.weekly_prototypes import weekly_prototypes
from app.analytics.design_radar import design_radar, game_dna
from app.analytics.segments import CATALOG, get_segments
from app.services.gameplay_scans import attach_scan_summaries, cached_scan
from app.analytics.revenue_history_engine import RevenueHistoryEngine

router = APIRouter()

from fastapi.templating import Jinja2Templates
templates = Jinja2Templates(directory=str(BASE_DIR / "app" / "templates"))


# --- Web UI Route ---
@router.get("/", response_class=HTMLResponse)
async def home(request: Request):
    from app.analytics.deepseek_analysis import topic_catalog
    latest_date = analyzer.get_latest_snapshot_date()
    return templates.TemplateResponse(request, "index.html", {
        "latest_date": latest_date,
        "analysis_topics": topic_catalog(),
        "mechanics": CATALOG['mechanics'],
        "supported_countries": SUPPORTED_COUNTRIES,
        "platforms": PLATFORMS,
        "ranking_types": RANKING_TYPES
    })

# --- API Endpoints ---
ResearchSignal = Literal['all', 'entry', 'surge', 'steady', 'multi', 'early']
Amount = Annotated[Decimal, Field(ge=0, max_digits=11, decimal_places=2)]


class PrototypePlan(BaseModel):
    capacity: int = Field(5, ge=1, le=3650)
    estimates: dict[str, PositiveInt] = Field(default_factory=dict, max_length=5000)
    mechanic_estimates: dict[str, PositiveInt] = Field(default_factory=dict, max_length=100)
    use_team_history: bool = False
    cost_limit: Optional[Amount] = None


@router.post('/api/signals/research-picks')
@router.get('/api/signals/research-picks')
def get_research_picks(target_date: date = Query(ge=date(1, 1, 8)), country: str = Query('', max_length=6),
                       signal: ResearchSignal = 'all',
                       limit: int = Query(6, ge=1, le=50), offset: int = Query(0, ge=0),
                       plan: Optional[PrototypePlan] = None, mechanic: str = Query('', max_length=80), include_opportunities: bool = False,
                       curated_only: bool = False):
    plan = plan or PrototypePlan()
    result = research_picks(target_date, country, signal, limit, offset, mechanic=mechanic,
                            include_opportunities=include_opportunities, curated_only=curated_only, **plan.model_dump())
    if include_opportunities:
        # The download and the displayed cards must describe the same observation,
        # even when a crawl or a change of labels happens after the request.
        result['radar_brief'] = daily_brief(result['opportunities'], country, signal, mechanic)
    return result


@router.get('/api/signals/design-radar')
def get_design_radar(target_date: date = Query(ge=date(1, 1, 8)), country: str = '', ranking_type: str = 'all', curated_only: bool = False):
    radar = design_radar(target_date, country, ranking_type, curated_only)
    attach_scan_summaries(radar['unclassified'])
    return radar


@router.get("/api/overview")
async def get_overview(target_date: Optional[date] = None, country: str = "us", mobile_platform: str = "mobile_appstore"):
    return analyzer.get_market_overview(target_date=target_date.isoformat() if target_date else None, country=country, mobile_platform=mobile_platform)

@router.get("/api/rankings")
async def get_rankings(
    platform: Optional[str] = "all",
    country: Optional[str] = "all",
    ranking_type: Optional[str] = "all",
    genre: Optional[str] = "all",
    search: Optional[str] = None,
    target_date: Optional[str] = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    mechanics: Optional[str] = None, monetization: Optional[str] = None
):
    return analyzer.get_rankings(
        platform=platform,
        country=country,
        ranking_type=ranking_type,
        genre=genre,
        search_query=search,
        target_date=target_date,
        limit=limit,
        offset=offset,
        mechanics=mechanics, monetization=monetization
    )

@router.get("/api/genres")
async def get_genres(platform: Optional[str] = "all", country: Optional[str] = "all", target_date: Optional[str] = None):
    return analyzer.get_genre_distribution(platform=platform, country=country, target_date=target_date)

@router.get("/api/report")
def get_report(target_date: Optional[date] = None, period: str = Query("daily", pattern="^(daily|weekly)$")):
    try:
        return report_generator.generate_market_report(target_date=target_date.isoformat() if target_date else None, period=period)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get('/api/report/weekly.pdf')
def get_weekly_report_pdf(target_date: Optional[date] = None):
    from app.analytics.weekly_report_pdf import render_weekly_pdf

    try:
        report = report_generator.generate_market_report(
            target_date=target_date.isoformat() if target_date else None, period='weekly', persist=False)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return Response(render_weekly_pdf(report), media_type='application/pdf', headers={
        'Content-Disposition': f'attachment; filename="game_market_weekly_{report["target_date"]}.pdf"',
        'Cache-Control': 'no-store',
        'X-Content-Type-Options': 'nosniff',
    })


@router.post('/api/report/weekly-prototypes')
def get_weekly_prototypes(target_date: date = Query(ge=date(1, 1, 14)), country: str = Query('', max_length=6),
                          signal: ResearchSignal = 'all', mechanic: str = Query('', max_length=80),
                          curated_only: bool = False, plan: Optional[PrototypePlan] = None):
    return weekly_prototypes(target_date, country=country, signal=signal, mechanic=mechanic,
                             curated_only=curated_only, **(plan or PrototypePlan()).model_dump())


@router.get("/api/export/excel")
async def export_excel(target_date: Optional[str] = None):
    if not target_date:
        target_date = analyzer.get_latest_snapshot_date()
    content = report_generator.export_to_excel(target_date=target_date)
    filename = f"game_market_report_{target_date}.xlsx"
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )

@router.get("/api/export/csv")
async def export_csv(target_date: Optional[str] = None):
    if not target_date:
        target_date = analyzer.get_latest_snapshot_date()
    content = report_generator.export_to_csv(target_date=target_date)
    filename = f"game_market_report_{target_date}.csv"
    return Response(
        content=content,
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )

@router.get("/api/games/search")
async def search_games_api(q: str = Query("", min_length=1), limit: int = Query(15, ge=1, le=50)):
    return analyzer.search_games(query=q, limit=limit)

@router.get("/api/compare")
async def compare_games_api(game_a: str = Query(...), game_b: str = Query(...), country: Optional[str] = None,
                            ranking_type: Optional[str] = None, days: int = Query(30, ge=7, le=90)):
    return analyzer.compare_games(game_id_a=game_a, game_id_b=game_b, country=country, ranking_type=ranking_type, days=days)

@router.get("/api/meta")
async def get_metadata():
    return {
        "supported_countries": SUPPORTED_COUNTRIES,
        "platforms": PLATFORMS,
        "ranking_types": RANKING_TYPES,
        "latest_date": analyzer.get_latest_snapshot_date()
    }

@router.get("/api/game/{game_id}/history")
async def get_game_history(game_id: str, days: int = Query(30, ge=1, le=365), platform: Optional[str] = None,
                            country: Optional[str] = None, ranking_type: Optional[str] = None, target_date: Optional[date] = None):
    return analyzer.get_game_history(game_id, days, platform, country, ranking_type, target_date.isoformat() if target_date else None)

@router.get("/api/game/{game_id}/screenshots")
def get_game_screenshots_api(
    game_id: str,
    limit: int = Query(8, ge=1, le=20),
    refresh: bool = False,
    platform: Optional[str] = None,
    country: Optional[str] = None,
):
    """Fetches real store gameplay screenshots for a game (with SQLite cache)."""
    from app.crawlers.media_fetcher import fetch_game_screenshots

    conn = get_db_connection()
    try:
        row = conn.execute(
            """SELECT platform, country, store_url FROM snapshots WHERE game_id = ?
               AND (? IS NULL OR platform=?) AND (? IS NULL OR country=?)
               ORDER BY snapshot_date DESC, id DESC LIMIT 1""",
            (game_id, platform, platform, country, country),
        ).fetchone()
        if not row and (platform or country):
            return {"screenshots": [], "note": "Chưa có ảnh cho thị trường này."}
        if not row:
            row = conn.execute(
                "SELECT platform, country, store_url FROM watchlist WHERE game_id = ? LIMIT 1",
                (game_id,),
            ).fetchone()
    finally:
        conn.close()

    platform = row["platform"] if row else ""
    country = row["country"] if row else "us"
    store_url = row["store_url"] if row else ""
    return fetch_game_screenshots(
        game_id=game_id,
        platform=platform,
        country=country,
        store_url=store_url,
        limit=limit,
        force_refresh=refresh,
    )

@router.get("/api/game/{game_id}")
async def get_game_details_api(game_id: str, platform: Optional[str] = None, country: Optional[str] = None,
                               ranking_type: Optional[str] = None, days: int = Query(30, ge=1, le=365), target_date: Optional[date] = None):
    details = analyzer.get_game_details(game_id, platform, country, ranking_type, days,
                                        target_date.isoformat() if target_date else None, include_estimates=False)
    if not details:
        return {"error": "Game not found"}
    game = details['game']
    details['dna'] = game_dna(game, get_segments(game_id))
    details['gameplay_scan'] = cached_scan(game['platform'], game['country'], game_id)
    return details

# --- Estimated Revenue & Download History (rank-based model) ---
@router.get("/api/game/{game_id}/revenue-history")
async def get_game_revenue_history_api(game_id: str, days: int = Query(30, ge=7, le=90), platform: Optional[str] = None,
                                      country: Optional[str] = None, ranking_type: Optional[str] = None, target_date: Optional[date] = None):
    """Returns 30-day historical revenue, download curves, ARPU and lifecycle phase."""
    return RevenueHistoryEngine.get_game_revenue_history(game_id=game_id, days=days, platform=platform, country=country,
        ranking_type=ranking_type, target_date=target_date.isoformat() if target_date else None)


# --- Market signals (built only from real crawl data) ---
@router.get("/api/signals/data-health")
async def get_data_health_api():
    return MarketSignals.get_data_health()


@router.get("/api/signals/sustained-breakouts")
async def get_sustained_breakouts_api(
    window_days: int = Query(7, ge=3, le=60),
    platform: Optional[str] = "all",
    country: Optional[str] = "all",
    min_net_gain: int = Query(5, ge=1, le=100),
    limit: int = Query(20, ge=1, le=100),
    target_date: Optional[date] = None,
):
    return MarketSignals.get_sustained_breakouts(
        window_days=window_days, platform=platform, country=country,
        min_net_gain=min_net_gain, limit=limit, today=target_date,
    )


@router.get("/api/signals/genre-trends")
async def get_genre_trends_api(
    platform: Optional[str] = "all",
    country: Optional[str] = "all",
    top_n_rank: int = Query(50, ge=5, le=200),
    target_date: Optional[date] = None,
):
    return MarketSignals.get_genre_trends(platform=platform, country=country, top_n_rank=top_n_rank, today=target_date)
