"""Sensor Tower-style Market Intelligence built strictly on observed snapshots and honest model estimates.

Includes:
1. Top Publishers & Studio Portfolio Intelligence
2. Top Charts Movers Matrix (Gainers, Losers, Newcomers)
3. Unified App Overview (iOS <-> Android <-> Steam Footprint + Store Listing Changes)
4. Source-backed Ad Creative Library & external Ad Library links
"""

import json
import re
from collections import defaultdict
from datetime import datetime
from typing import Any, Dict, List, Optional
from urllib.parse import quote_plus, urlparse

from app.analytics.revenue_estimator import RevenueEstimator
from app.analytics.trend_analyzer import TrendAnalyzer
from app.data_quality import OFFICIAL_RANK_SQL
from app.database.db import get_db_connection
from app.database.rank_changes import RANKED_SNAPSHOTS


_PLACEHOLDER_DEVS = {"", "unknown", "unknown developer", "steam creator", "n/a"}


def _normalize_title_key(title: str) -> str:
    """Strips subtitles/punctuation for cross-store candidate matching."""
    base = re.split(r"[:\-–—|]", (title or ""), maxsplit=1)[0]
    cleaned = re.sub(r"[^a-z0-9\u00c0-\u1ef9\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af]+", "", base.lower())
    return cleaned


def _resolve_target_date(conn, target_date: Optional[str]) -> Optional[str]:
    if target_date:
        return target_date
    row = conn.execute("SELECT MAX(snapshot_date) AS d FROM snapshots").fetchone()
    return row["d"] if row and row["d"] else None


def _chart_filter_clauses(platform: str = "all", country: str = "all", ranking_type: str = "all"):
    conditions = [OFFICIAL_RANK_SQL]
    params: List[Any] = []
    if platform and platform != "all":
        if platform == "pc":
            conditions.append("platform LIKE 'pc%'")
        elif platform == "mobile":
            conditions.append("platform LIKE 'mobile%'")
        else:
            conditions.append("platform = ?")
            params.append(platform)
    if country and country != "all":
        conditions.append("country = ?")
        params.append(country.lower())
    if ranking_type and ranking_type != "all":
        conditions.append("ranking_type = ?")
        params.append(ranking_type)
    return conditions, params


def _aggregate_portfolio_estimates(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Deduplicates per (game_id, platform, country) so top_free + top_grossing never double-count."""
    rev_by_market: Dict[tuple, Dict[str, Any]] = {}
    dl_by_market: Dict[tuple, Dict[str, Any]] = {}

    rev_priority = {"top_grossing": 3, "external_top_grossing": 3, "most_played": 2, "top_free": 1, "external_top_free": 1}
    dl_priority = {"top_free": 3, "external_top_free": 3, "top_grossing": 2, "external_top_grossing": 2, "most_played": 1}

    for raw in rows:
        enriched = TrendAnalyzer.enrich_record_with_estimates(dict(raw))
        key = (enriched["game_id"], enriched["platform"], enriched["country"])
        rtype = enriched.get("ranking_type") or ""
        if enriched.get("estimated_revenue_daily") is not None:
            cur = rev_by_market.get(key)
            if not cur or rev_priority.get(rtype, 0) > rev_priority.get(cur.get("ranking_type", ""), 0):
                rev_by_market[key] = enriched
        if enriched.get("estimated_downloads_daily") is not None:
            cur = dl_by_market.get(key)
            if not cur or dl_priority.get(rtype, 0) > dl_priority.get(cur.get("ranking_type", ""), 0):
                dl_by_market[key] = enriched

    daily_rev = sum(r["estimated_revenue_daily"] or 0 for r in rev_by_market.values())
    daily_dl = sum(r["estimated_downloads_daily"] or 0 for r in dl_by_market.values())
    return {
        "estimated_daily_revenue": daily_rev if rev_by_market else None,
        "estimated_daily_revenue_formatted": RevenueEstimator._format_currency_range(int(daily_rev * 0.85), int(daily_rev * 1.20)) if rev_by_market else "N/A",
        "estimated_monthly_revenue": daily_rev * 30 if rev_by_market else None,
        "estimated_monthly_revenue_formatted": RevenueEstimator._format_currency_range(int(daily_rev * 30 * 0.85), int(daily_rev * 30 * 1.20)) if rev_by_market else "N/A",
        "estimated_daily_downloads": daily_dl if dl_by_market else None,
        "estimated_daily_downloads_formatted": (
            f"{RevenueEstimator._format_number(int(daily_dl * 0.85))} - {RevenueEstimator._format_number(int(daily_dl * 1.20))}/ngày"
            if dl_by_market else "N/A"
        ),
        "revenue_markets_estimated": len(rev_by_market),
        "downloads_markets_estimated": len(dl_by_market),
        "is_model_estimate": True,
    }


def get_top_publishers(
    target_date: Optional[str] = None,
    platform: str = "all",
    country: str = "all",
    ranking_type: str = "all",
    search: Optional[str] = None,
    sort_by: str = "revenue",
    limit: int = 40,
) -> Dict[str, Any]:
    """Aggregates Top Publishers from official/external chart snapshots."""
    conn = get_db_connection()
    try:
        day = _resolve_target_date(conn, target_date)
        if not day:
            return {"target_date": None, "publishers": [], "total_publishers": 0}

        conditions, params = _chart_filter_clauses(platform, country, ranking_type)
        conditions.insert(0, "snapshot_date = ?")
        params.insert(0, day)
        if search:
            conditions.append("LOWER(developer) LIKE ?")
            params.append(f"%{search.strip().lower()}%")

        rows = [
            dict(r)
            for r in conn.execute(
                f"SELECT * FROM snapshots WHERE {' AND '.join(conditions)} ORDER BY rank ASC",
                params,
            ).fetchall()
        ]
    finally:
        conn.close()

    by_dev: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for row in rows:
        dev = (row.get("developer") or "").strip()
        if dev.lower() in _PLACEHOLDER_DEVS:
            continue
        by_dev[dev].append(row)

    publishers = []
    for dev, items in by_dev.items():
        est = _aggregate_portfolio_estimates(items)
        unique_games = {}
        for it in items:
            gid = it["game_id"]
            if gid not in unique_games or it["rank"] < unique_games[gid]["rank"]:
                unique_games[gid] = it
        top_titles = sorted(unique_games.values(), key=lambda x: x["rank"])[:4]

        publishers.append({
            "developer": dev,
            "unique_games": len(unique_games),
            "chart_appearances": len(items),
            "countries": sorted({it["country"] for it in items if it.get("country")}),
            "platforms": sorted({it["platform"] for it in items if it.get("platform")}),
            "genres": sorted({it["genre"] for it in items if it.get("genre")})[:4],
            "best_rank": min(it["rank"] for it in items),
            "avg_rank": round(sum(it["rank"] for it in items) / len(items), 1),
            "top_10_count": sum(1 for it in items if it["rank"] <= 10),
            "top_titles": [
                {
                    "game_id": t["game_id"],
                    "title": t["title"],
                    "platform": t["platform"],
                    "country": t["country"],
                    "ranking_type": t["ranking_type"],
                    "rank": t["rank"],
                    "icon_url": t.get("icon_url") or "",
                }
                for t in top_titles
            ],
            **est,
        })

    if sort_by == "games":
        publishers.sort(key=lambda p: (-p["unique_games"], -p["chart_appearances"], p["best_rank"]))
    elif sort_by == "downloads":
        publishers.sort(key=lambda p: (-(p["estimated_daily_downloads"] or 0), -p["unique_games"], p["best_rank"]))
    else:
        publishers.sort(key=lambda p: (-(p["estimated_daily_revenue"] or 0), -p["unique_games"], p["best_rank"]))

    return {
        "target_date": day,
        "total_publishers": len(publishers),
        "publishers": publishers[:limit],
        "note": "Tổng hợp chỉ từ bảng xếp hạng chính thức / BXH khai báo. Doanh thu & lượt tải là ước tính mô hình theo hạng, không cộng trùng khi 1 game nằm cả Top Free và Top Grossing tại cùng thị trường.",
    }


def _chart_rivals(conn, day, dev):
    # Each studio contributes one best rank per chart, regardless of portfolio size.
    return [dict(row) for row in conn.execute(f'''
        WITH best AS (
            SELECT platform, country, ranking_type, LOWER(TRIM(developer)) AS studio,
                   MIN(TRIM(developer)) AS name, MIN(rank) AS best_rank
            FROM snapshots WHERE snapshot_date=? AND period_type='daily'
              AND rank BETWEEN 1 AND 50 AND {OFFICIAL_RANK_SQL}
            GROUP BY platform, country, ranking_type, LOWER(TRIM(developer))
        )
        SELECT MIN(b.name) AS developer, COUNT(*) AS shared,
               SUM(b.best_rank < a.best_rank) AS ahead,
               SUM(b.best_rank > a.best_rank) AS behind
        FROM best a JOIN best b USING (platform, country, ranking_type)
        WHERE a.studio=LOWER(?) AND b.studio<>a.studio
          AND b.studio NOT IN ({','.join('?' for _ in _PLACEHOLDER_DEVS)})
        GROUP BY b.studio ORDER BY shared DESC, ahead DESC, b.studio LIMIT 5
    ''', (day, dev, *_PLACEHOLDER_DEVS))]


def get_publisher_portfolio(developer: str, target_date: Optional[str] = None) -> Dict[str, Any]:
    """Returns full portfolio, country footprint, and historical trend for one publisher."""
    dev = (developer or "").strip()
    conn = get_db_connection()
    try:
        day = _resolve_target_date(conn, target_date)
        if not day:
            return {"error": "Chưa có dữ liệu snapshot"}
        rows = [
            dict(r)
            for r in conn.execute(
                f"""SELECT * FROM {RANKED_SNAPSHOTS}
                    WHERE snapshot_date = ? AND LOWER(TRIM(developer)) = LOWER(?) AND {OFFICIAL_RANK_SQL}
                    ORDER BY rank ASC""",
                (day, dev),
            ).fetchall()
        ]
        rivals = _chart_rivals(conn, day, dev) if rows else []
        history = [
            dict(r)
            for r in conn.execute(
                f"""SELECT snapshot_date, COUNT(DISTINCT game_id) AS unique_games,
                           COUNT(*) AS appearances, MIN(rank) AS best_rank
                    FROM snapshots
                    WHERE LOWER(TRIM(developer)) = LOWER(?) AND snapshot_date <= ? AND {OFFICIAL_RANK_SQL}
                    GROUP BY snapshot_date
                    ORDER BY snapshot_date DESC LIMIT 30""",
                (dev, day),
            ).fetchall()
        ]
    finally:
        conn.close()

    if not rows:
        return {"error": f"Không tìm thấy dữ liệu BXH chính thức cho nhà phát hành '{dev}' vào ngày {day}."}

    est = _aggregate_portfolio_estimates(rows)
    enriched_rows = [TrendAnalyzer.enrich_record_with_estimates(r) for r in rows]

    by_country: Dict[str, Dict[str, Any]] = {}
    for r in enriched_rows:
        c = r["country"]
        bucket = by_country.setdefault(c, {"country": c, "games": set(), "appearances": 0, "best_rank": 999})
        bucket["games"].add(r["game_id"])
        bucket["appearances"] += 1
        bucket["best_rank"] = min(bucket["best_rank"], r["rank"])
    footprint = [
        {"country": v["country"], "unique_games": len(v["games"]), "appearances": v["appearances"], "best_rank": v["best_rank"]}
        for v in sorted(by_country.values(), key=lambda x: (x["best_rank"], -x["appearances"]))
    ]

    return {
        "developer": rows[0]["developer"],
        "target_date": day,
        "summary": {
            "unique_games": len({r["game_id"] for r in rows}),
            "chart_appearances": len(rows),
            "countries": sorted({r["country"] for r in rows}),
            "best_rank": min(r["rank"] for r in rows),
            **est,
        },
        "country_footprint": footprint,
        "rivals": rivals,
        "titles": enriched_rows,
        "history": list(reversed(history)),
    }


def get_movers_matrix(
    target_date: Optional[str] = None,
    platform: str = "all",
    country: str = "all",
    ranking_type: str = "all",
    limit: int = 20,
) -> Dict[str, Any]:
    """Returns Top Gainers, Top Losers, and Newcomers on official/external charts."""
    conn = get_db_connection()
    try:
        day = _resolve_target_date(conn, target_date)
        if not day:
            return {"target_date": None, "gainers": [], "losers": [], "newcomers": []}

        base_conds, base_params = _chart_filter_clauses(platform, country, ranking_type)
        base_conds.insert(0, "snapshot_date = ? AND period_type = 'daily'")
        base_params.insert(0, day)
        where_base = " AND ".join(base_conds)

        gainers = [
            TrendAnalyzer.enrich_record_with_estimates(dict(r))
            for r in conn.execute(
                f"SELECT * FROM {RANKED_SNAPSHOTS} WHERE {where_base} AND rank_change_day > 0 ORDER BY rank_change_day DESC, rank ASC LIMIT ?",
                [*base_params, limit],
            ).fetchall()
        ]
        losers = [
            TrendAnalyzer.enrich_record_with_estimates(dict(r))
            for r in conn.execute(
                f"SELECT * FROM {RANKED_SNAPSHOTS} WHERE {where_base} AND rank_change_day < 0 ORDER BY rank_change_day ASC, rank DESC LIMIT ?",
                [*base_params, limit],
            ).fetchall()
        ]
        newcomers = [
            TrendAnalyzer.enrich_record_with_estimates(dict(r))
            for r in conn.execute(
                f"SELECT * FROM {RANKED_SNAPSHOTS} WHERE {where_base} AND is_new_entry = 1 ORDER BY rank ASC LIMIT ?",
                [*base_params, limit],
            ).fetchall()
        ]
    finally:
        conn.close()

    return {
        "target_date": day,
        "gainers": gainers,
        "losers": losers,
        "newcomers": newcomers,
        "counts": {
            "gainers": len(gainers),
            "losers": len(losers),
            "newcomers": len(newcomers),
        },
        "note": "Tăng, giảm so với ngày liền trước trên cùng BXH chính thức hoặc nhập ngoài. Bỏ qua bảng báo lỗi hoặc thiếu hạng.",
    }


def link_cross_store_games(ios_game_id: str = "", android_game_id: str = "", steam_game_id: str = "", label: str = "") -> Dict[str, Any]:
    """Saves an explicit cross-store link between iOS, Android, and Steam IDs of the same game."""
    ids = [i.strip() for i in (ios_game_id, android_game_id, steam_game_id) if i and i.strip()]
    if len(ids) < 2:
        raise ValueError("Cần ít nhất 2 ID khác nền tảng (iOS / Android / Steam) để liên kết.")

    conn = get_db_connection()
    try:
        # Remove overlapping partial links so each game group stays unified
        conn.execute(
            """DELETE FROM game_links
               WHERE (ios_game_id != '' AND ios_game_id IN (?,?,?))
                  OR (android_game_id != '' AND android_game_id IN (?,?,?))
                  OR (steam_game_id != '' AND steam_game_id IN (?,?,?))""",
            (ios_game_id, android_game_id, steam_game_id) * 3,
        )
        cur = conn.execute(
            """INSERT INTO game_links (ios_game_id, android_game_id, steam_game_id, label, created_at)
               VALUES (?, ?, ?, ?, ?)""",
            (
                ios_game_id.strip(),
                android_game_id.strip(),
                steam_game_id.strip(),
                label.strip(),
                datetime.now().isoformat(timespec="seconds"),
            ),
        )
        conn.commit()
        return {"id": cur.lastrowid, "status": "linked"}
    finally:
        conn.close()


def get_unified_app_overview(game_id: str, target_date: Optional[str] = None) -> Dict[str, Any]:
    """Cross-store Country Footprint, IAP/Store Listing History, and suggested platform links."""
    conn = get_db_connection()
    try:
        day = _resolve_target_date(conn, target_date)
        seed = conn.execute(
            "SELECT * FROM snapshots WHERE game_id = ? ORDER BY snapshot_date DESC, id DESC LIMIT 1",
            (game_id,),
        ).fetchone()
        if not seed:
            return {"error": "Không tìm thấy tựa game này."}
        seed_dict = dict(seed)

        link_row = conn.execute(
            """SELECT * FROM game_links
               WHERE ios_game_id = ? OR android_game_id = ? OR steam_game_id = ?
               ORDER BY id DESC LIMIT 1""",
            (game_id, game_id, game_id),
        ).fetchone()

        linked_ids = [game_id]
        if link_row:
            for col in ("ios_game_id", "android_game_id", "steam_game_id"):
                val = (link_row[col] or "").strip()
                if val and val not in linked_ids:
                    linked_ids.append(val)

        placeholders = ",".join("?" for _ in linked_ids)
        footprint_rows = []
        if day:
            footprint_rows = [
                TrendAnalyzer.enrich_record_with_estimates(dict(r))
                for r in conn.execute(
                    f"""SELECT * FROM {RANKED_SNAPSHOTS}
                        WHERE game_id IN ({placeholders}) AND snapshot_date = ?
                        ORDER BY platform ASC, country ASC, ranking_type ASC, rank ASC""",
                    [*linked_ids, day],
                ).fetchall()
            ]

        # If target_date has no entries for a linked ID, also pull latest known row per ID for summary
        linked_profiles = []
        for lid in linked_ids:
            latest_row = conn.execute(
                "SELECT game_id, title, developer, platform, country, icon_url, store_url, price, genre FROM snapshots WHERE game_id = ? ORDER BY snapshot_date DESC, id DESC LIMIT 1",
                (lid,),
            ).fetchone()
            if latest_row:
                linked_profiles.append(dict(latest_row))

        # Suggest cross-store candidates by normalized title on other platforms
        norm_key = _normalize_title_key(seed_dict["title"])
        suggested_links = []
        if norm_key and len(norm_key) >= 3:
            others = conn.execute(
                """SELECT game_id, title, developer, platform, icon_url, store_url, MAX(snapshot_date) AS last_seen
                   FROM snapshots
                   WHERE platform != ? AND game_id NOT IN ({})
                   GROUP BY game_id, platform
                   ORDER BY last_seen DESC LIMIT 250""".format(placeholders),
                [seed_dict["platform"], *linked_ids],
            ).fetchall()
            for cand in others:
                if _normalize_title_key(cand["title"]) == norm_key:
                    suggested_links.append(dict(cand))
                if len(suggested_links) >= 5:
                    break

        listing_snaps = [
            dict(r)
            for r in conn.execute(
                f"""SELECT * FROM store_listing_snapshots
                    WHERE game_id IN ({placeholders})
                    ORDER BY observed_at DESC, id DESC LIMIT 20""",
                linked_ids,
            ).fetchall()
        ]
    finally:
        conn.close()

    # Annotate listing snapshot changes chronologically
    chronological = list(reversed(listing_snaps))
    prev_by_scope: Dict[tuple, Dict[str, Any]] = {}
    for snap in chronological:
        try:
            snap["screenshots"] = json.loads(snap.get("screenshots_json") or "[]")
        except Exception:
            snap["screenshots"] = []
        scope = (snap["game_id"], snap["platform"], snap["country"])
        prev = prev_by_scope.get(scope)
        diffs = []
        if prev:
            if (snap.get("version") or "") and (prev.get("version") or "") and snap["version"] != prev["version"]:
                diffs.append(f"Version {prev['version']} → {snap['version']}")
            if (snap.get("icon_url") or "") and (prev.get("icon_url") or "") and snap["icon_url"] != prev["icon_url"]:
                diffs.append("Đổi Icon")
            if (snap.get("screenshots_hash") or "") and (prev.get("screenshots_hash") or "") and snap["screenshots_hash"] != prev["screenshots_hash"]:
                diffs.append("Đổi Screenshots")
            if (snap.get("price_str") or "") and (prev.get("price_str") or "") and snap["price_str"] != prev["price_str"]:
                diffs.append(f"Giá {prev['price_str']} → {snap['price_str']}")
        snap["detected_changes"] = diffs
        prev_by_scope[scope] = snap

    official_footprint = [r for r in footprint_rows if r.get("rank_source") in ("official_chart", "external_chart")]
    portfolio_est = _aggregate_portfolio_estimates(official_footprint) if official_footprint else {}

    return {
        "game_id": game_id,
        "title": seed_dict["title"],
        "developer": seed_dict.get("developer") or "",
        "target_date": day,
        "linked_ids": linked_ids,
        "linked_profiles": linked_profiles,
        "suggested_links": suggested_links,
        "country_footprint": footprint_rows,
        "portfolio_estimate": portfolio_est,
        "listing_history": list(reversed(chronological)),
    }


def build_ad_library_links(game_title: str) -> Dict[str, str]:
    """Direct external links to real ad libraries for manual inspection."""
    q = quote_plus((game_title or "").strip())
    return {
        "meta_ad_library": f"https://www.facebook.com/ads/library/?active_status=active&ad_type=all&country=ALL&q={q}&search_type=keyword_unordered",
        "tiktok_creative_center": f"https://ads.tiktok.com/business/creativecenter/inspiration/topads/pc/en?keyword={q}",
        "google_ads_transparency": f"https://adstransparency.google.com/?text={q}",
        "youtube_search": f"https://www.youtube.com/results?search_query={q}+mobile+game+ad",
    }


def list_ad_creatives(game_id: Optional[str] = None, network: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
    conn = get_db_connection()
    try:
        conditions = []
        params: List[Any] = []
        if game_id:
            conditions.append("game_id = ?")
            params.append(game_id)
        if network and network != "all":
            conditions.append("LOWER(network) LIKE ?")
            params.append(f"%{network.lower()}%")
        where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        rows = conn.execute(
            f"SELECT * FROM ad_creatives {where} ORDER BY observed_on DESC, id DESC LIMIT ?",
            [*params, limit],
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def save_ad_creative(payload: Dict[str, Any]) -> Dict[str, Any]:
    title = (payload.get("game_title") or "").strip()
    network = (payload.get("network") or "").strip()
    fmt = (payload.get("format") or "Video").strip()
    observed_on = (payload.get("observed_on") or "").strip()
    source_url = (payload.get("source_url") or "").strip()
    if not title or not network or not observed_on or not source_url:
        raise ValueError("Cần tên game, mạng quảng cáo, ngày quan sát và URL nguồn.")
    parsed = urlparse(source_url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("URL nguồn creative phải là địa chỉ HTTP(S) hợp lệ.")

    ad_url = (payload.get("ad_url") or "").strip()
    media_url = (payload.get("media_url") or "").strip()
    for extra in (ad_url, media_url):
        if extra:
            p = urlparse(extra)
            if p.scheme not in ("http", "https") or not p.netloc:
                raise ValueError("Link video/ảnh minh họa phải là HTTP(S) hợp lệ.")

    conn = get_db_connection()
    try:
        cur = conn.execute(
            """INSERT INTO ad_creatives
               (game_id, game_title, network, format, ad_url, media_url, hook_text, cta_text, observed_on, source_url, notes, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                (payload.get("game_id") or "").strip(),
                title,
                network,
                fmt,
                ad_url,
                media_url,
                (payload.get("hook_text") or "").strip(),
                (payload.get("cta_text") or "").strip(),
                observed_on,
                source_url,
                (payload.get("notes") or "").strip(),
                datetime.now().isoformat(timespec="seconds"),
            ),
        )
        conn.commit()
        return {"id": cur.lastrowid, "status": "created"}
    finally:
        conn.close()


def delete_ad_creative(creative_id: int) -> bool:
    conn = get_db_connection()
    try:
        cur = conn.execute("DELETE FROM ad_creatives WHERE id = ?", (creative_id,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()
