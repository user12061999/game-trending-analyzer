"""Active monitoring, external Android charts, review trends, segments and personal briefs."""

import csv
import io
import json
from datetime import date
from typing import Literal, Optional

from fastapi import APIRouter, BackgroundTasks, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field, HttpUrl

from app.analytics.personal_brief import build_brief, get_preferences, save_preferences, save_daily_brief
from app.analytics.review_trends import compare_reviews
from app.analytics.segments import CATALOG, get_segments, set_segments
from app.analytics.gameplay_classifier import classify_gameplay
from app.services.store_client import StoreClient
from app.services import auto_research
from app.services.gameplay_scans import cached_scan, save_scan
from app.database.db import get_db_connection
from app.services.chart_sources import import_android_csv
from app.services.watch_monitor import monitor_status, refresh_watchlist
from app.services.watch_targets import list_targets, upsert_target

router = APIRouter(prefix="/api/intelligence")


class ResearchNote(BaseModel):
    topic: Literal['marketing', 'design']
    observed_on: date
    focus: str = Field(min_length=1, max_length=150, pattern=r'\S')
    observation: str = Field(min_length=1, max_length=2000, pattern=r'\S')
    source_url: Optional[HttpUrl] = None
    hypothesis: str = Field(default='', max_length=1000)


@router.get('/notes/{game_id}')
def research_notes(game_id: str, platform: str, country: str, target_date: Optional[date] = None):
    conn = get_db_connection()
    try:
        return [dict(row) for row in conn.execute('''SELECT * FROM game_research_notes
            WHERE game_id=? AND platform=? AND country=? AND observed_on<=?
            ORDER BY observed_on DESC, id DESC''',
            (game_id, platform, country, (target_date or date.today()).isoformat()))]
    finally:
        conn.close()


@router.post('/notes/{game_id}', status_code=201)
def add_research_note(game_id: str, platform: str, country: str, payload: ResearchNote):
    if payload.observed_on > date.today():
        raise HTTPException(422, 'Ngày quan sát không được ở tương lai.')
    scope = (game_id, platform, country)
    conn = get_db_connection()
    try:
        if not conn.execute('SELECT 1 FROM snapshots WHERE game_id=? AND platform=? AND country=? LIMIT 1', scope).fetchone():
            raise HTTPException(404, 'Chưa có game ở thị trường đã chọn.')
        cursor = conn.execute('''INSERT INTO game_research_notes
            (game_id,platform,country,observed_on,topic,focus,observation,source_url,hypothesis)
            VALUES (?,?,?,?,?,?,?,?,?)''', (*scope, payload.observed_on.isoformat(), payload.topic,
            payload.focus.strip(), payload.observation.strip(), str(payload.source_url or ''), payload.hypothesis.strip()))
        conn.commit()
        return {'id': cursor.lastrowid}
    finally:
        conn.close()


@router.get('/prototype/{game_id}')
def prototype(game_id: str, platform: str, country: str, ranking_type: str, target_date: Optional[date] = None):
    from app.analytics.prototype_report import prototype_report
    end = target_date or date.today()
    if end > date.today():
        raise HTTPException(422, 'Chọn ngày phân tích đến hôm nay.')
    report = prototype_report(game_id, platform, country, ranking_type, end)
    if not report:
        raise HTTPException(404, 'Không có dữ liệu game trong 30 ngày ở bảng đã chọn.')
    return report


class TargetInput(BaseModel):
    game_id: str = Field(min_length=1, max_length=200)
    title: str = Field(default="", max_length=200)
    platform: Literal["pc_steam", "mobile_appstore", "mobile_googleplay"]
    country: str = Field(min_length=2, max_length=6)
    ranking_type: Literal["most_played", "top_free", "top_grossing"]


class TargetSettings(BaseModel):
    active: bool = True
    track_updates: bool = True
    track_price: bool = True
    track_rating: bool = True
    track_rank: bool = True
    rank_threshold: int = Field(default=10, ge=1, le=100)
    notify: bool = True


class AndroidSourceInput(BaseModel):
    enabled: bool = False
    source_name: str = Field(default="", max_length=120)
    feed_url: str = Field(default="", max_length=2000)
    source_url: str = Field(default="", max_length=2000)
    token: Optional[str] = Field(default=None, max_length=4000)
    top_n: int = Field(default=50, ge=1, le=1000)
    countries: list[str] = Field(default_factory=lambda: ["vn", "us"], max_length=20)
    ranking_types: list[Literal["top_free", "top_grossing"]] = Field(default_factory=lambda: ["top_free", "top_grossing"], max_length=2)
    verified: bool = False


@router.get("/android/source")
def android_source():
    from app.services.android_source import source_settings
    return source_settings(public=True)


@router.put("/android/source")
def configure_android_source(payload: AndroidSourceInput):
    from app.services.android_source import save_source_settings
    try:
        return save_source_settings(payload.model_dump())
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/android/source/test")
def test_android_source(payload: AndroidSourceInput):
    from app.services.android_source import test_source_settings
    try:
        return test_source_settings(payload.model_dump())
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


class SegmentInput(BaseModel):
    mechanics: list[str] = Field(default_factory=list, max_length=20)
    monetization: list[str] = Field(default_factory=list, max_length=20)
    source_url: str = Field(default="", max_length=2000)
    notes: str = Field(default="", max_length=2000)


class Preferences(BaseModel):
    countries: list[str] = Field(default_factory=list, max_length=20)
    platforms: list[str] = Field(default_factory=list, max_length=3)
    mechanics: list[str] = Field(default_factory=list, max_length=20)
    monetization: list[str] = Field(default_factory=list, max_length=20)
    watchlist_only: bool = True
    days: Literal[7, 14, 30] = 7
    rank_threshold: int = Field(default=10, ge=1, le=100)


@router.get("/targets")
def targets():
    return {"targets": list_targets(), "monitor": monitor_status()}


@router.get("/games")
def research_games(q: str = "", limit: int = Query(30, ge=1, le=100)):
    conn = get_db_connection()
    try:
        return [dict(r) for r in conn.execute("""SELECT game_id,title,platform FROM (
            SELECT game_id,title,platform,ROW_NUMBER() OVER(PARTITION BY game_id ORDER BY snapshot_date DESC,id DESC) AS n
            FROM snapshots WHERE title LIKE ? OR game_id LIKE ?
        ) WHERE n=1 UNION SELECT game_id,title,platform FROM watch_targets WHERE title LIKE ? OR game_id LIKE ? LIMIT ?""",
            (f"%{q}%", f"%{q}%", f"%{q}%", f"%{q}%", limit))]
    finally:
        conn.close()


@router.post("/targets", status_code=201)
def add_target(payload: TargetInput):
    try:
        return upsert_target(payload.model_dump())
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.put("/targets/{target_id}")
def configure_target(target_id: int, payload: TargetSettings):
    values = payload.model_dump()
    conn = get_db_connection()
    try:
        cur = conn.execute("UPDATE watch_targets SET " + ",".join(f"{key}=?" for key in values) + " WHERE id=?", (*values.values(), target_id))
        if not cur.rowcount:
            raise HTTPException(404, "Không tìm thấy mục tiêu")
        conn.commit()
        return {"status": "saved"}
    finally:
        conn.close()


@router.post("/refresh", status_code=202)
def refresh(background_tasks: BackgroundTasks):
    if monitor_status()["running"]:
        return {"status": "busy"}
    background_tasks.add_task(refresh_watchlist)
    return {"status": "queued", "message": "Đang cập nhật store và review cho các mục tiêu đang bật. Kết quả xuất hiện trong Theo dõi chủ động."}


@router.get("/changes")
def changes(days: int = Query(7, ge=1, le=90), unread_only: bool = False):
    from datetime import timedelta
    conn = get_db_connection()
    try:
        rows = conn.execute("""SELECT * FROM watch_changes WHERE substr(observed_at,1,10)>=?
            AND (?=0 OR acknowledged=0) ORDER BY observed_at DESC,id DESC LIMIT 200""",
            ((date.today() - timedelta(days=days - 1)).isoformat(), int(unread_only)))
        return [dict(r) for r in rows]
    finally:
        conn.close()


@router.post("/changes/{change_id}/acknowledge")
def acknowledge(change_id: int):
    conn = get_db_connection()
    try:
        cur = conn.execute("UPDATE watch_changes SET acknowledged=1 WHERE id=?", (change_id,))
        if not cur.rowcount:
            raise HTTPException(404, "Không tìm thấy thay đổi")
        conn.commit()
        return {"status": "acknowledged"}
    finally:
        conn.close()


@router.get("/android/template")
def android_template():
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["snapshot_date", "country", "ranking_type", "rank", "game_id", "title", "developer", "genre", "score", "price"])
    writer.writerow([date.today().isoformat(), "vn", "top_grossing", 1, "com.example.game", "Replace with actual chart data", "", "", "", ""])
    return Response(output.getvalue(), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=android_chart_template.csv"})


@router.post("/android/import")
def android_import(file: UploadFile = File(...), source_name: str = Form(...), source_url: str = Form(...),
                   top_n: int = Form(..., ge=1, le=1000), complete: bool = Form(False), verified: bool = Form(False),
                   preview: bool = Form(True), expected_digest: Optional[str] = Form(None)):
    content = file.file.read(2 * 1024 * 1024 + 1)
    if len(content) > 2 * 1024 * 1024:
        raise HTTPException(413, "File CSV tối đa 2 MB")
    try:
        return import_android_csv(content.decode("utf-8-sig"), source_name, source_url, top_n,
                                  complete, verified, preview, expected_digest)
    except (ValueError, UnicodeDecodeError, csv.Error) as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/android/imports")
def android_imports():
    conn = get_db_connection()
    try:
        return [dict(r) for r in conn.execute("SELECT * FROM chart_imports ORDER BY id DESC LIMIT 30")]
    finally:
        conn.close()


@router.get("/reviews/{game_id}")
def review_trends(game_id: str, platform: Literal["pc_steam", "mobile_appstore", "mobile_googleplay"], country: str,
                  days: int = Query(7, ge=3, le=30), end_date: Optional[date] = None, event_date: Optional[date] = None):
    if (event_date and event_date > (end_date or date.today())) or (end_date and end_date > date.today()):
        raise HTTPException(422, "Ngày kết thúc/mốc cập nhật không được ở tương lai")
    return compare_reviews(game_id, platform, country, days, end_date, event_date)


class GameplayText(BaseModel):
    text: str = Field(max_length=6000)
    mode: Literal['local', 'deepseek'] = 'deepseek'


@router.post('/classify-gameplay')
def suggest_gameplay(payload: GameplayText):
    try:
        return classify_gameplay(payload.text, payload.mode)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(502, str(exc)) from exc


@router.get('/store-description/{game_id}')
def store_description(game_id: str, platform: Literal['mobile_appstore', 'mobile_googleplay', 'pc_steam'], country: str):
    conn = get_db_connection()
    try:
        row = conn.execute('SELECT game_id,platform,country FROM snapshots WHERE game_id=? AND platform=? AND country=? LIMIT 1',
                           (game_id, platform, country)).fetchone()
    finally:
        conn.close()
    if not row:
        raise HTTPException(404, 'Không có game ở thị trường này.')
    try:
        data = StoreClient().metadata(dict(row))
    except Exception as exc:
        raise HTTPException(502, 'Không tải được mô tả. Bạn có thể nhập trực tiếp.') from exc
    if not data.get('description'):
        raise HTTPException(404, 'Cửa hàng chưa trả về mô tả. Bạn có thể nhập trực tiếp.')
    return {'description': data['description'], 'source_url': data.get('source_url')}


@router.get('/auto-research')
def research_status():
    return auto_research.status()


@router.put('/auto-research')
def research_config(enabled: bool):
    return auto_research.configure(enabled)


@router.post('/auto-research')
def research_start(background: BackgroundTasks):
    token = auto_research.claim()
    if token:
        background.add_task(auto_research.run, token)
    return auto_research.status()


@router.post('/gameplay-scan/{game_id}')
def scan_gameplay(game_id: str, platform: Literal['mobile_appstore', 'mobile_googleplay', 'pc_steam'],
                  country: str, refresh: bool = False):
    if not refresh:
        cached = cached_scan(platform, country, game_id)
        if cached:
            return cached
    store = store_description(game_id, platform, country)
    try:
        result = classify_gameplay(store['description'], 'local')
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return save_scan(platform, country, game_id, store, result)


@router.get("/segments")
def segment_catalog():
    return CATALOG


@router.get("/segments/{game_id}")
def game_segments(game_id: str):
    return get_segments(game_id)


@router.put("/segments/{game_id}")
def update_segments(game_id: str, payload: SegmentInput):
    try:
        return set_segments(game_id, **payload.model_dump())
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/preferences")
def preferences():
    return get_preferences()


@router.put("/preferences")
def update_preferences(payload: Preferences):
    try:
        return save_preferences(payload.model_dump())
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/brief")
def brief(target_date: Optional[date] = None):
    return build_brief(target_date)


@router.post("/brief")
def store_brief():
    return save_daily_brief()


@router.get("/brief/history")
def brief_history():
    conn = get_db_connection()
    try:
        return [json.loads(r[0]) for r in conn.execute("SELECT payload_json FROM research_briefs ORDER BY generated_at DESC LIMIT 30")]
    finally:
        conn.close()
