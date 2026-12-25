"""Real ASO Keyword Rank Tracker & Share of Voice engine (App Store & Google Play)."""

from collections import defaultdict
from datetime import date, datetime
from typing import Any, Dict, List, Optional
from urllib.parse import quote

import httpx
from google_play_scraper import search as gp_search

from app.crawlers.google_play_crawler import COUNTRY_LANG_MAP
from app.crawlers.http_utils import call_with_retry, get_with_retry
from app.database.db import get_db_connection


def list_keywords() -> List[Dict[str, Any]]:
    conn = get_db_connection()
    try:
        rows = conn.execute(
            """SELECT k.*,
                      (SELECT MAX(snapshot_date) FROM aso_keyword_ranks r WHERE r.keyword_id = k.id) AS last_date,
                      (SELECT COUNT(*) FROM aso_keyword_ranks r
                       WHERE r.keyword_id = k.id
                         AND r.snapshot_date = (SELECT MAX(snapshot_date) FROM aso_keyword_ranks r2 WHERE r2.keyword_id = k.id)
                      ) AS last_results_count
               FROM aso_keywords k
               ORDER BY k.id DESC"""
        ).fetchall()
        out = []
        for r in rows:
            item = dict(r)
            target_rank = None
            if item.get("target_game_id") and item.get("last_date"):
                tr = conn.execute(
                    "SELECT rank FROM aso_keyword_ranks WHERE keyword_id = ? AND snapshot_date = ? AND game_id = ?",
                    (item["id"], item["last_date"], item["target_game_id"]),
                ).fetchone()
                if tr:
                    target_rank = tr["rank"]
            item["target_current_rank"] = target_rank
            out.append(item)
        return out
    finally:
        conn.close()


def add_keyword(keyword: str, platform: str = "mobile_appstore", country: str = "vn", target_game_id: str = "") -> Dict[str, Any]:
    kw = (keyword or "").strip()
    if not kw or len(kw) > 80:
        raise ValueError("Từ khóa phải dài từ 1 đến 80 ký tự.")
    if platform not in ("mobile_appstore", "mobile_googleplay"):
        raise ValueError("Nền tảng ASO hỗ trợ mobile_appstore hoặc mobile_googleplay.")
    cc = (country or "vn").strip().lower()
    if len(cc) != 2:
        raise ValueError("Mã quốc gia phải gồm 2 ký tự (vd: vn, us, jp, kr).")

    conn = get_db_connection()
    try:
        cur = conn.execute(
            """INSERT INTO aso_keywords (keyword, platform, country, target_game_id, created_at)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(keyword, platform, country) DO UPDATE SET
                   target_game_id = CASE WHEN excluded.target_game_id != '' THEN excluded.target_game_id ELSE aso_keywords.target_game_id END""",
            (kw, platform, cc, (target_game_id or "").strip(), datetime.now().isoformat(timespec="seconds")),
        )
        row = conn.execute(
            "SELECT * FROM aso_keywords WHERE keyword = ? AND platform = ? AND country = ?",
            (kw, platform, cc),
        ).fetchone()
        conn.commit()
        return dict(row) if row else {"id": cur.lastrowid, "keyword": kw, "platform": platform, "country": cc}
    finally:
        conn.close()


def delete_keyword(keyword_id: int) -> bool:
    conn = get_db_connection()
    try:
        conn.execute("DELETE FROM aso_keyword_ranks WHERE keyword_id = ?", (keyword_id,))
        cur = conn.execute("DELETE FROM aso_keywords WHERE id = ?", (keyword_id,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def _search_appstore(keyword: str, country: str, limit: int = 50) -> List[Dict[str, Any]]:
    url = (
        f"https://itunes.apple.com/search?term={quote(keyword)}"
        f"&country={country}&media=software&entity=software&genreId=6014&limit={limit}"
    )
    with httpx.Client(timeout=12, headers={"User-Agent": "GameMarketRadar/1.2"}) as client:
        resp = get_with_retry(client, url)
        resp.raise_for_status()
        results = resp.json().get("results", [])

    items = []
    seen = set()
    for item in results:
        app_id = str(item.get("trackId") or "").strip()
        if not app_id:
            continue
        gid = f"ios_{app_id}"
        if gid in seen:
            continue
        seen.add(gid)
        items.append({
            "rank": len(items) + 1,
            "game_id": gid,
            "title": item.get("trackName") or f"App {app_id}",
            "developer": item.get("artistName") or "",
            "icon_url": item.get("artworkUrl100") or item.get("artworkUrl60") or "",
            "store_url": item.get("trackViewUrl") or f"https://apps.apple.com/{country}/app/id{app_id}",
            "source_url": url,
        })
    return items


def _search_googleplay(keyword: str, country: str, limit: int = 30) -> List[Dict[str, Any]]:
    lang = COUNTRY_LANG_MAP.get(country, "en")
    results = call_with_retry(
        lambda: gp_search(keyword, lang=lang, country=country, n_hits=min(limit, 50)),
        label=f"ASO Google Play search {country}/{keyword}",
    )
    items = []
    seen = set()
    for item in results or []:
        pkg = item.get("appId")
        if not pkg:
            continue
        gid = f"gp_{pkg}"
        if gid in seen:
            continue
        seen.add(gid)
        store_url = f"https://play.google.com/store/apps/details?id={quote(pkg)}&hl={lang}&gl={country}"
        items.append({
            "rank": len(items) + 1,
            "game_id": gid,
            "title": item.get("title") or pkg,
            "developer": item.get("developer") or "",
            "icon_url": item.get("icon") or "",
            "store_url": store_url,
            "source_url": f"https://play.google.com/store/search?q={quote(keyword)}&c=apps&gl={country}",
        })
    return items


def refresh_keyword(keyword_id: int, snapshot_date: Optional[str] = None) -> Dict[str, Any]:
    """Queries live store search API and records today's real search rankings."""
    conn = get_db_connection()
    try:
        kw = conn.execute("SELECT * FROM aso_keywords WHERE id = ?", (keyword_id,)).fetchone()
        if not kw:
            raise ValueError("Không tìm thấy từ khóa ASO.")
        kw_dict = dict(kw)
    finally:
        conn.close()

    if kw_dict["platform"] == "mobile_appstore":
        items = _search_appstore(kw_dict["keyword"], kw_dict["country"])
    else:
        items = _search_googleplay(kw_dict["keyword"], kw_dict["country"])

    day = snapshot_date or date.today().isoformat()
    now = datetime.now().isoformat(timespec="seconds")

    conn = get_db_connection()
    try:
        conn.execute("DELETE FROM aso_keyword_ranks WHERE keyword_id = ? AND snapshot_date = ?", (keyword_id, day))
        conn.executemany(
            """INSERT INTO aso_keyword_ranks
               (keyword_id, snapshot_date, rank, game_id, title, developer, icon_url, store_url, source_url, collected_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                (
                    keyword_id,
                    day,
                    it["rank"],
                    it["game_id"],
                    it["title"],
                    it["developer"],
                    it["icon_url"],
                    it["store_url"],
                    it["source_url"],
                    now,
                )
                for it in items
            ],
        )
        conn.commit()
    finally:
        conn.close()

    return {"keyword_id": keyword_id, "snapshot_date": day, "items_count": len(items), "status": "success"}


def refresh_all_keywords(snapshot_date: Optional[str] = None, skip_if_done_today: bool = True) -> Dict[str, Any]:
    """Refreshes all tracked ASO keywords, skipping any already scanned on snapshot_date if requested."""
    day = snapshot_date or date.today().isoformat()
    conn = get_db_connection()
    try:
        keywords = [dict(r) for r in conn.execute("SELECT * FROM aso_keywords ORDER BY id ASC").fetchall()]
        done_ids = set()
        if skip_if_done_today and keywords:
            done_ids = {
                r["keyword_id"]
                for r in conn.execute(
                    "SELECT DISTINCT keyword_id FROM aso_keyword_ranks WHERE snapshot_date = ?",
                    (day,),
                ).fetchall()
            }
    finally:
        conn.close()

    refreshed, skipped, failed = 0, 0, 0
    details = []
    for kw in keywords:
        if kw["id"] in done_ids:
            skipped += 1
            continue
        try:
            res = refresh_keyword(kw["id"], snapshot_date=day)
            refreshed += 1
            details.append({"keyword_id": kw["id"], "keyword": kw["keyword"], **res})
        except Exception as exc:
            failed += 1
            details.append({"keyword_id": kw["id"], "keyword": kw["keyword"], "status": "failed", "error": str(exc)[:200]})
    return {
        "date": day,
        "total": len(keywords),
        "refreshed": refreshed,
        "skipped": skipped,
        "failed": failed,
        "details": details,
    }


def get_aso_rank_changes(today: Optional[date] = None, min_delta: int = 3) -> List[Dict[str, Any]]:
    """Returns tracked keywords whose target_game_id moved by >= min_delta ranks on `today`."""
    day = (today or date.today()).isoformat()
    conn = get_db_connection()
    try:
        keywords = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM aso_keywords WHERE target_game_id IS NOT NULL AND TRIM(target_game_id) != ''"
            ).fetchall()
        ]
        changes: List[Dict[str, Any]] = []
        for kw in keywords:
            prev_row = conn.execute(
                "SELECT MAX(snapshot_date) AS d FROM aso_keyword_ranks WHERE keyword_id = ? AND snapshot_date < ?",
                (kw["id"], day),
            ).fetchone()
            prev_date = prev_row["d"] if prev_row else None
            if not prev_date:
                continue
            today_has_data = conn.execute(
                "SELECT 1 FROM aso_keyword_ranks WHERE keyword_id = ? AND snapshot_date = ? LIMIT 1",
                (kw["id"], day),
            ).fetchone()
            if not today_has_data:
                continue

            gid = kw["target_game_id"].strip()
            cur = conn.execute(
                "SELECT rank, title, store_url, icon_url FROM aso_keyword_ranks WHERE keyword_id = ? AND snapshot_date = ? AND game_id = ?",
                (kw["id"], day, gid),
            ).fetchone()
            prev = conn.execute(
                "SELECT rank, title FROM aso_keyword_ranks WHERE keyword_id = ? AND snapshot_date = ? AND game_id = ?",
                (kw["id"], prev_date, gid),
            ).fetchone()

            cur_rank = cur["rank"] if cur else None
            prev_rank = prev["rank"] if prev else None
            if cur_rank is None and prev_rank is None:
                continue
            if cur_rank is not None and prev_rank is not None:
                delta = prev_rank - cur_rank
                if abs(delta) < min_delta:
                    continue
                kind = "rank_move"
            elif cur_rank is not None and prev_rank is None:
                delta = None
                kind = "entered_top"
            else:
                delta = None
                kind = "dropped_out"

            changes.append({
                "keyword_id": kw["id"],
                "keyword": kw["keyword"],
                "platform": kw["platform"],
                "country": kw["country"],
                "target_game_id": gid,
                "title": (cur["title"] if cur else None) or (prev["title"] if prev else None) or gid,
                "store_url": cur["store_url"] if cur else "",
                "icon_url": cur["icon_url"] if cur else "",
                "snapshot_date": day,
                "prev_date": prev_date,
                "prev_rank": prev_rank,
                "cur_rank": cur_rank,
                "rank_change": delta,
                "kind": kind,
            })
        return changes
    finally:
        conn.close()


def get_keyword_report(keyword_id: int) -> Dict[str, Any]:
    """Returns latest search rankings, rank delta vs previous check, and publisher Share of Voice."""
    conn = get_db_connection()
    try:
        kw = conn.execute("SELECT * FROM aso_keywords WHERE id = ?", (keyword_id,)).fetchone()
        if not kw:
            return {"error": "Không tìm thấy từ khóa."}
        kw_dict = dict(kw)

        dates = [
            r["snapshot_date"]
            for r in conn.execute(
                "SELECT DISTINCT snapshot_date FROM aso_keyword_ranks WHERE keyword_id = ? ORDER BY snapshot_date DESC LIMIT 30",
                (keyword_id,),
            ).fetchall()
        ]
        if not dates:
            return {"keyword": kw_dict, "dates": [], "results": [], "share_of_voice": [], "history": []}

        latest_date = dates[0]
        prev_date = dates[1] if len(dates) > 1 else None

        latest_rows = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM aso_keyword_ranks WHERE keyword_id = ? AND snapshot_date = ? ORDER BY rank ASC",
                (keyword_id, latest_date),
            ).fetchall()
        ]
        prev_map = {}
        if prev_date:
            prev_map = {
                r["game_id"]: r["rank"]
                for r in conn.execute(
                    "SELECT game_id, rank FROM aso_keyword_ranks WHERE keyword_id = ? AND snapshot_date = ?",
                    (keyword_id, prev_date),
                ).fetchall()
            }

        target_id = (kw_dict.get("target_game_id") or "").strip()
        history = []
        if target_id:
            history = [
                dict(r)
                for r in conn.execute(
                    "SELECT snapshot_date, rank FROM aso_keyword_ranks WHERE keyword_id = ? AND game_id = ? ORDER BY snapshot_date ASC LIMIT 30",
                    (keyword_id, target_id),
                ).fetchall()
            ]
    finally:
        conn.close()

    # Share of Voice across publishers in the search results (weighted 1/rank)
    total_weight = sum(1.0 / max(1, r["rank"]) for r in latest_rows) or 1.0
    sov_acc: Dict[str, Dict[str, Any]] = defaultdict(lambda: {"developer": "", "weight": 0.0, "titles": 0, "best_rank": 999})
    for r in latest_rows:
        prev_r = prev_map.get(r["game_id"])
        r["rank_change"] = (prev_r - r["rank"]) if prev_r is not None else None
        r["is_target"] = bool(kw_dict.get("target_game_id") and r["game_id"] == kw_dict["target_game_id"])
        dev = (r.get("developer") or "").strip() or "Chưa rõ NPH"
        entry = sov_acc[dev]
        entry["developer"] = dev
        entry["weight"] += 1.0 / max(1, r["rank"])
        entry["titles"] += 1
        entry["best_rank"] = min(entry["best_rank"], r["rank"])

    sov = sorted(
        [
            {
                "developer": v["developer"],
                "share_pct": round(v["weight"] / total_weight * 100, 1),
                "titles_in_results": v["titles"],
                "best_rank": v["best_rank"],
            }
            for v in sov_acc.values()
        ],
        key=lambda x: (-x["share_pct"], x["best_rank"]),
    )[:10]

    return {
        "keyword": kw_dict,
        "latest_date": latest_date,
        "prev_date": prev_date,
        "dates": list(reversed(dates)),
        "results": latest_rows,
        "share_of_voice": sov,
        "history": history,
    }
