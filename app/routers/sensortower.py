"""Sensor Tower-style Intelligence endpoints: Publishers, Movers Matrix, Unified App Overview, ASO Keywords, Ad Library."""

from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.analytics import aso_keyword_tracker, sensortower_intel
from app.services.watch_monitor import capture_listing_snapshot

router = APIRouter(prefix="/api/st")


class LinkGamesInput(BaseModel):
    ios_game_id: str = ""
    android_game_id: str = ""
    steam_game_id: str = ""
    label: str = ""


class AsoKeywordInput(BaseModel):
    keyword: str = Field(min_length=1, max_length=80)
    platform: str = "mobile_appstore"
    country: str = "vn"
    target_game_id: str = ""


class AdCreativeInput(BaseModel):
    game_id: str = ""
    game_title: str = Field(min_length=1, max_length=200)
    network: str = Field(min_length=1, max_length=80)
    format: str = "Video"
    ad_url: str = ""
    media_url: str = ""
    hook_text: str = ""
    cta_text: str = ""
    observed_on: str = Field(min_length=8, max_length=20)
    source_url: str = Field(min_length=8, max_length=1000)
    notes: str = ""


@router.get("/publishers")
def top_publishers_api(
    target_date: Optional[str] = None,
    platform: str = "all",
    country: str = "all",
    ranking_type: str = "all",
    search: Optional[str] = None,
    sort_by: str = "revenue",
    limit: int = Query(40, ge=1, le=100),
):
    return sensortower_intel.get_top_publishers(
        target_date=target_date,
        platform=platform,
        country=country,
        ranking_type=ranking_type,
        search=search,
        sort_by=sort_by,
        limit=limit,
    )


@router.get("/publisher")
def publisher_portfolio_api(developer: str = Query(..., min_length=1), target_date: Optional[str] = None):
    return sensortower_intel.get_publisher_portfolio(developer=developer, target_date=target_date)


@router.get("/movers")
def movers_matrix_api(
    target_date: Optional[str] = None,
    platform: str = "all",
    country: str = "all",
    ranking_type: str = "all",
    limit: int = Query(20, ge=1, le=50),
):
    return sensortower_intel.get_movers_matrix(
        target_date=target_date,
        platform=platform,
        country=country,
        ranking_type=ranking_type,
        limit=limit,
    )


@router.get("/app/{game_id}/unified")
def unified_app_overview_api(game_id: str, target_date: Optional[str] = None):
    res = sensortower_intel.get_unified_app_overview(game_id=game_id, target_date=target_date)
    if res.get("error"):
        raise HTTPException(404, res["error"])
    return res


@router.post("/app/link")
def link_cross_store_api(payload: LinkGamesInput):
    try:
        return sensortower_intel.link_cross_store_games(
            ios_game_id=payload.ios_game_id,
            android_game_id=payload.android_game_id,
            steam_game_id=payload.steam_game_id,
            label=payload.label,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/app/{game_id}/capture-listing")
def capture_listing_api(game_id: str, platform: str = "mobile_appstore", country: str = "us"):
    try:
        return capture_listing_snapshot(game_id=game_id, platform=platform, country=country)
    except Exception as exc:
        return JSONResponse(status_code=502, content={"status": "error", "message": str(exc)[:300]})


@router.get("/aso/keywords")
def list_aso_keywords_api():
    return {"keywords": aso_keyword_tracker.list_keywords()}


@router.post("/aso/keywords", status_code=201)
def add_aso_keyword_api(payload: AsoKeywordInput):
    try:
        kw = aso_keyword_tracker.add_keyword(
            keyword=payload.keyword,
            platform=payload.platform,
            country=payload.country,
            target_game_id=payload.target_game_id,
        )
        return kw
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/aso/keywords/{keyword_id}/refresh")
def refresh_aso_keyword_api(keyword_id: int):
    try:
        return aso_keyword_tracker.refresh_keyword(keyword_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    except Exception as exc:
        return JSONResponse(status_code=502, content={"status": "error", "message": str(exc)[:300]})


@router.post("/aso/refresh-all")
def refresh_all_aso_keywords_api(force: bool = False):
    return aso_keyword_tracker.refresh_all_keywords(skip_if_done_today=not force)


@router.get("/aso/keywords/{keyword_id}")
def get_aso_keyword_report_api(keyword_id: int):
    res = aso_keyword_tracker.get_keyword_report(keyword_id)
    if res.get("error"):
        raise HTTPException(404, res["error"])
    return res


@router.delete("/aso/keywords/{keyword_id}")
def delete_aso_keyword_api(keyword_id: int):
    if not aso_keyword_tracker.delete_keyword(keyword_id):
        raise HTTPException(404, "Không tìm thấy từ khóa.")
    return {"status": "deleted"}


@router.get("/ad-library/links")
def ad_library_links_api(title: str = Query(..., min_length=1)):
    return sensortower_intel.build_ad_library_links(title)


@router.get("/ad-creatives")
def list_ad_creatives_api(game_id: Optional[str] = None, network: Optional[str] = None):
    return {"creatives": sensortower_intel.list_ad_creatives(game_id=game_id, network=network)}


@router.post("/ad-creatives", status_code=201)
def create_ad_creative_api(payload: AdCreativeInput):
    try:
        return sensortower_intel.save_ad_creative(payload.model_dump())
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.delete("/ad-creatives/{creative_id}")
def delete_ad_creative_api(creative_id: int):
    if not sensortower_intel.delete_ad_creative(creative_id):
        raise HTTPException(404, "Không tìm thấy creative.")
    return {"status": "deleted"}
