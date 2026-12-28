"""Trend Analytics Engine for PC and Mobile Market Intelligence."""

import sqlite3
from typing import List, Dict, Any, Optional
from datetime import datetime, date, timedelta
from app.database.db import get_db_connection, is_game_in_watchlist
from app.database.rank_changes import RANKED_SNAPSHOTS, chart_usable_sql
from app.analytics.revenue_estimator import RevenueEstimator
from app.data_quality import OFFICIAL_RANK_SQL, SEARCH_TYPES, public_snapshot, can_estimate

class TrendAnalyzer:
    def __init__(self):
        pass

    @staticmethod
    def enrich_record_with_estimates(rec: Dict[str, Any]) -> Dict[str, Any]:
        """Calculates estimated revenue and downloads for a game record."""
        rec = public_snapshot(rec)
        if not can_estimate(rec):
            rec.update({
                "estimated_revenue_daily": None, "estimated_revenue_daily_formatted": "N/A",
                "estimated_revenue_monthly": None, "estimated_revenue_monthly_formatted": "N/A",
                "estimated_downloads_daily": None, "estimated_downloads_formatted": rec.get("estimated_downloads") or "N/A",
                "estimate_status": "unavailable",
                "estimate_note": "Nguồn này không có thứ hạng phù hợp để ước tính doanh thu/lượt tải.",
            })
            return rec
        platform = (rec.get("platform") or "").lower()
        rank = rec.get("rank") or 1
        country = rec.get("country") or "us"
        ranking_type = (rec.get("ranking_type") or "top_grossing").removeprefix("external_")

        if "pc" in platform:
            rev_info = RevenueEstimator.estimate_pc_revenue(
                price_str=rec.get("price", "Free"),
                estimated_downloads_str=rec.get("estimated_downloads", ""),
                player_count=rec.get("player_count", 0),
                rank=rank
            )
            rec["estimated_revenue_daily"] = rev_info["daily_revenue"]
            rec["estimated_revenue_daily_formatted"] = rev_info["daily_revenue_formatted"]
            rec["estimated_revenue_monthly"] = rev_info["monthly_revenue"]
            rec["estimated_revenue_monthly_formatted"] = rev_info["monthly_revenue_formatted"]
            rec["estimated_lifetime_gross"] = rev_info["lifetime_gross"]
            rec["estimated_lifetime_formatted"] = rev_info["lifetime_formatted"]
            rec["estimated_downloads_formatted"] = f"{rec.get('player_count', 0):,} CCU"
        else:
            rev_info = RevenueEstimator.estimate_mobile_revenue(rank=rank, country=country, ranking_type=ranking_type, platform=platform)
            dl_info = RevenueEstimator.estimate_mobile_downloads(rank=rank, country=country, ranking_type=ranking_type)
            rec["estimated_revenue_daily"] = rev_info["daily_revenue"]
            rec["estimated_revenue_daily_formatted"] = rev_info["daily_revenue_formatted"]
            rec["estimated_revenue_monthly"] = rev_info["monthly_revenue"]
            rec["estimated_revenue_monthly_formatted"] = rev_info["monthly_revenue_formatted"]
            rec["estimated_downloads_daily"] = dl_info["daily_downloads"]
            rec["estimated_downloads_formatted"] = dl_info["daily_downloads_formatted"]
        rec["estimate_status"] = "scenario"
        rec["estimate_note"] = "Kịch bản theo mô hình; mức tháng = mức ngày ×30, không phải doanh thu tháng đã quan sát."
        rec["calibration_factor"] = rev_info.get("calibration_factor", 1.0)
        rec["calibration_status"] = rev_info.get("calibration_status", "uncalibrated")
        rec["range_kind"] = rev_info.get("range_kind", "scenario_bounds")
        rec["monthly_basis"] = "daily_run_rate_30d"
        return rec

    def get_latest_snapshot_date(self) -> Optional[str]:
        """Gets the most recent date recorded in snapshots."""
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT MAX(snapshot_date) as max_date FROM snapshots")
        row = cursor.fetchone()
        conn.close()
        return row["max_date"] if row and row["max_date"] else date.today().isoformat()

    def get_market_overview(self, target_date: Optional[str] = None, country: str = "us", mobile_platform: str = "mobile_appstore") -> Dict[str, Any]:
        """Returns high-level metrics for dashboard cards and quick insights."""
        if not target_date:
            target_date = self.get_latest_snapshot_date()

        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute(f"""SELECT COUNT(DISTINCT game_id) AS total, COUNT(*) AS records,
            COUNT(CASE WHEN {OFFICIAL_RANK_SQL} THEN 1 END) AS chart_entries
            FROM snapshots WHERE snapshot_date = ? AND period_type = 'daily'""", (target_date,))
        counts = dict(cursor.fetchone())

        # Platform count breakdown
        cursor.execute("""
        SELECT platform, COUNT(DISTINCT game_id) as count
        FROM snapshots 
        WHERE snapshot_date = ? AND period_type = 'daily'
        GROUP BY platform
        """, (target_date,))
        platform_counts = {row["platform"]: row["count"] for row in cursor.fetchall()}

        # Report coverage separately so an empty list is not mistaken for a quiet market.
        cursor.execute(f"""SELECT MAX(snapshot_date) AS latest_chart_date FROM snapshots
            WHERE {OFFICIAL_RANK_SQL} AND period_type = 'daily'""")
        latest_chart_date = cursor.fetchone()[0]
        cursor.execute(f"""SELECT MAX(snapshot_time) AS last_observed_at,
            SUM({chart_usable_sql('s')}) AS usable_entries, COUNT(rank_change_day) AS comparable_entries
            FROM {RANKED_SNAPSHOTS} AS s
            WHERE snapshot_date = ? AND period_type = 'daily' AND {OFFICIAL_RANK_SQL}""", (target_date,))
        coverage = dict(cursor.fetchone())
        coverage['usable_entries'] = coverage['usable_entries'] or 0
        coverage.update(latest_chart_date=latest_chart_date, today=date.today().isoformat())

        cursor.execute(f"""
        SELECT game_id, title, developer, platform, country, ranking_type, rank, rank_change_day,
               snapshot_date, previous_snapshot_date, icon_url, genre
        FROM {RANKED_SNAPSHOTS}
        WHERE snapshot_date = ? AND period_type = 'daily' AND rank_change_day > 0 AND {OFFICIAL_RANK_SQL}
        ORDER BY rank_change_day DESC
        LIMIT 6
        """, (target_date,))
        rising_games = [dict(row) for row in cursor.fetchall()]

        # First observations within this chart's available history.
        cursor.execute(f"""
        SELECT game_id, title, developer, platform, country, ranking_type, rank, icon_url, genre
        FROM {RANKED_SNAPSHOTS}
        WHERE snapshot_date = ? AND period_type = 'daily' AND is_new_entry = 1 AND {OFFICIAL_RANK_SQL}
        ORDER BY rank ASC
        LIMIT 6
        """, (target_date,))
        new_entries = [dict(row) for row in cursor.fetchall()]

        # Top Steam CCU (Current Concurrent Users)
        cursor.execute(f"""
        SELECT *
        FROM {RANKED_SNAPSHOTS} AS s
        WHERE snapshot_date = ? AND period_type = 'daily' AND platform = 'pc_steam' AND ranking_type = 'most_played'
          AND {OFFICIAL_RANK_SQL} AND {chart_usable_sql('s')}
        ORDER BY player_count DESC
        LIMIT 5
        """, (target_date,))
        top_steam_ccu = [self.enrich_record_with_estimates(dict(row)) for row in cursor.fetchall()]

        # Top Mobile Grossing Global/US
        cursor.execute(f"""
        SELECT *
        FROM {RANKED_SNAPSHOTS} AS s
        WHERE snapshot_date = ? AND period_type = 'daily' AND ranking_type IN ('top_grossing','external_top_grossing')
          AND country = ? AND platform = ? AND {OFFICIAL_RANK_SQL} AND {chart_usable_sql('s')}
        ORDER BY rank ASC
        LIMIT 5
        """, (target_date, country, mobile_platform))
        top_mobile_grossing = [self.enrich_record_with_estimates(dict(row)) for row in cursor.fetchall()]

        conn.close()

        return {
            "target_date": target_date,
            "chart_coverage": coverage,
            "total_tracked": counts["total"],
            "snapshot_records": counts["records"],
            "chart_entries": counts["chart_entries"],
            "discovery_entries": counts["records"] - counts["chart_entries"],
            "mobile_chart": {"country": country, "platform": mobile_platform, "ranking_type": "top_grossing"},
            "platform_counts": platform_counts,
            "rising_games": rising_games,
            "new_entries": new_entries,
            "top_steam_ccu": top_steam_ccu,
            "top_mobile_grossing": top_mobile_grossing
        }

    def get_rankings(
        self,
        platform: Optional[str] = None,
        country: Optional[str] = None,
        ranking_type: Optional[str] = None,
        genre: Optional[str] = None,
        search_query: Optional[str] = None,
        target_date: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
        mechanics: Optional[str] = None,
        monetization: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Filters and retrieves game rankings based on user selection."""
        if not target_date:
            target_date = self.get_latest_snapshot_date()

        conn = get_db_connection()
        cursor = conn.cursor()

        conditions = ["snapshot_date = ?"]
        params = [target_date]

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
            if platform == "mobile_googleplay" and ranking_type.startswith("search_"):
                original = {v: k for k, v in SEARCH_TYPES.items()}.get(ranking_type, ranking_type)
                conditions.append("ranking_type IN (?, ?)")
                params.extend([original, SEARCH_TYPES.get(original, original)])
                conditions.append("rank_source = 'search_results'")
            elif ranking_type == "activity":
                conditions.append("ranking_type IN ('activity', 'top_sellers')")
            else:
                conditions.append("ranking_type IN (?, ?)")
                params.extend([ranking_type, "external_" + ranking_type])
                if ranking_type in ("top_free", "top_grossing", "most_played"):
                    conditions.append(OFFICIAL_RANK_SQL)

        if genre and genre != "all":
            conditions.append("genre LIKE ?")
            params.append(f"%{genre}%")

        if search_query:
            conditions.append("(title LIKE ? OR developer LIKE ?)")
            params.extend([f"%{search_query}%", f"%{search_query}%"])

        for dimension, tag in (("mechanics", mechanics), ("monetization", monetization)):
            if tag and tag != "all":
                conditions.append("EXISTS (SELECT 1 FROM game_segments seg WHERE seg.game_id=snapshots.game_id AND seg.dimension=? AND seg.tag=?)")
                params.extend([dimension, tag])

        where_clause = " AND ".join(conditions)
        query = f"""
        SELECT * FROM {RANKED_SNAPSHOTS} AS snapshots
        WHERE {where_clause}
        ORDER BY rank ASC
        LIMIT ? OFFSET ?
        """
        params.extend([limit, offset])

        cursor.execute(query, params)
        records = [self.enrich_record_with_estimates(dict(row)) for row in cursor.fetchall()]
        conn.close()
        return records

    def get_genre_distribution(self, platform: Optional[str] = None, country: Optional[str] = None, target_date: Optional[str] = None) -> List[Dict[str, Any]]:
        """Aggregates game count by genre for market share charts."""
        if not target_date:
            target_date = self.get_latest_snapshot_date()

        conn = get_db_connection()
        cursor = conn.cursor()

        conditions = ["snapshot_date = ?", "period_type = 'daily'", OFFICIAL_RANK_SQL]
        params = [target_date]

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

        where_clause = " AND ".join(conditions)
        query = f"""
        SELECT game_id, genre, snapshot_time
        FROM snapshots AS s
        WHERE {where_clause} AND genre IS NOT NULL AND genre != '' AND {chart_usable_sql('s')}
        ORDER BY snapshot_time DESC, id DESC
        """
        cursor.execute(query, params)
        from collections import Counter
        from app.analytics.market_signals import MarketSignals
        seen = set()
        genres = Counter()
        for row in cursor.fetchall():
            if row["game_id"] not in seen:
                seen.add(row["game_id"])
                genres[MarketSignals._normalize_genre(row["genre"])] += 1
        total = len(seen)
        data = [{"genre": genre, "count": n, "share_pct": round(n / total * 100, 2), "basis": "unique_games_in_tracked_sample"} for genre, n in genres.most_common(10)]
        conn.close()
        return data

    def _latest_chart_record(self, game_id, platform=None, country=None, ranking_type=None, target_date=None):
        conditions, params = ["game_id = ?"], [game_id]
        for key, value in (("platform", platform), ("country", country), ("ranking_type", ranking_type)):
            if value and value != "all":
                conditions.append(f"{key} = ?")
                params.append(value)
        if target_date:
            conditions.append("snapshot_date <= ?")
            params.append(target_date)
        conn = get_db_connection()
        try:
            row = conn.execute(f"""SELECT * FROM {RANKED_SNAPSHOTS} WHERE {' AND '.join(conditions)}
                ORDER BY snapshot_date DESC, CASE WHEN rank_source = 'official_chart' THEN 0 ELSE 1 END,
                CASE ranking_type WHEN 'top_grossing' THEN 0 WHEN 'most_played' THEN 1 ELSE 2 END,
                snapshot_time DESC, id DESC LIMIT 1""", params).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()

    def get_game_history(self, game_id: str, limit_days: int = 30, platform=None, country=None, ranking_type=None, target_date=None) -> List[Dict[str, Any]]:
        """One chart, recent calendar days, explicit gaps and no fabricated observations."""
        latest = self._latest_chart_record(game_id, platform, country, ranking_type, target_date)
        if not latest:
            return []
        end = date.fromisoformat(target_date or latest["snapshot_date"])
        start = end - timedelta(days=max(1, min(365, limit_days)) - 1)
        conn = get_db_connection()
        try:
            rows = conn.execute(f"""SELECT * FROM {RANKED_SNAPSHOTS} WHERE game_id = ? AND platform = ?
                AND country = ? AND ranking_type = ? AND snapshot_date BETWEEN ? AND ?
                ORDER BY snapshot_date""", (game_id, latest["platform"], latest["country"], latest["ranking_type"], start.isoformat(), end.isoformat())).fetchall()
        finally:
            conn.close()
        if not rows:
            return []
        by_day = {r["snapshot_date"]: public_snapshot(dict(r)) for r in rows}
        first = date.fromisoformat(rows[0]["snapshot_date"])
        history = []
        for i in range((end - first).days + 1):
            day = (first + timedelta(days=i)).isoformat()
            point = by_day.get(day, {"snapshot_date": day, "rank": None, "player_count": None, "score": None,
                                     "platform": latest["platform"], "country": latest["country"], "ranking_type": latest["ranking_type"], "is_missing": True})
            history.append(point)
        return history

    def get_game_details(self, game_id: str, platform=None, country=None, ranking_type=None, days=30, target_date=None, *, include_estimates=True) -> Optional[Dict[str, Any]]:
        """Returns full detailed profile and analytics for a game."""
        latest = self._latest_chart_record(game_id, platform, country, ranking_type, target_date)
        if not latest:
            return None

        latest_dict = self.enrich_record_with_estimates(latest) if include_estimates else public_snapshot(latest)
        latest_dict["is_in_watchlist"] = is_game_in_watchlist(game_id)

        # Get historical stats
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
        SELECT 
            MIN(rank) as best_rank,
            MAX(rank) as worst_rank,
            ROUND(AVG(rank), 1) as avg_rank,
            MAX(player_count) as peak_ccu,
            COUNT(DISTINCT snapshot_date) as days_tracked
        FROM snapshots
        WHERE game_id = ? AND platform = ? AND country = ? AND ranking_type = ? AND snapshot_date <= ?
        """, (game_id, latest["platform"], latest["country"], latest["ranking_type"], target_date or latest["snapshot_date"]))
        stats = dict(cursor.fetchone())
        conn.close()

        history = self.get_game_history(game_id, days, latest["platform"], latest["country"], latest["ranking_type"], target_date)

        return {
            "game": latest_dict,
            "stats": stats,
            "history": history,
            "chart": {key: latest[key] for key in ("platform", "country", "ranking_type", "rank_source")},
        }

    def search_games(self, query: str, limit: int = 15) -> List[Dict[str, Any]]:
        """Searches distinct games by title or developer for comparison selection."""
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(f"""
        SELECT * FROM (
            SELECT *, ROW_NUMBER() OVER (PARTITION BY game_id ORDER BY snapshot_date DESC, id DESC) AS rn
            FROM {RANKED_SNAPSHOTS} WHERE title LIKE ? OR developer LIKE ?
        ) WHERE rn = 1
        ORDER BY rank ASC
        LIMIT ?
        """, (f"%{query}%", f"%{query}%", limit))
        results = [public_snapshot(dict(row)) for row in cursor.fetchall()]
        conn.close()
        return results

    def compare_games(self, game_id_a: str, game_id_b: str, country=None, ranking_type=None, days=30) -> Dict[str, Any]:
        """Returns side-by-side comparison data and aligned historical charts."""
        detail_a = self.get_game_details(game_id_a, country=country, ranking_type=ranking_type, days=days)
        detail_b = self.get_game_details(game_id_b, country=country, ranking_type=ranking_type, days=days)

        if not detail_a or not detail_b:
            return {"error": "Một hoặc cả hai tựa game không tồn tại"}

        # Align history by date
        dates = sorted(list(set(
            [h["snapshot_date"] for h in detail_a["history"]] +
            [h["snapshot_date"] for h in detail_b["history"]]
        )))

        history_map_a = {h["snapshot_date"]: h for h in detail_a["history"]}
        history_map_b = {h["snapshot_date"]: h for h in detail_b["history"]}

        aligned = []
        for d in dates:
            aligned.append({
                "date": d,
                "game_a_rank": history_map_a.get(d, {}).get("rank"),
                "game_a_ccu": history_map_a.get(d, {}).get("player_count"),
                "game_b_rank": history_map_b.get(d, {}).get("rank"),
                "game_b_ccu": history_map_b.get(d, {}).get("player_count"),
            })

        return {
            "game_a": detail_a["game"],
            "stats_a": detail_a["stats"],
            "game_b": detail_b["game"],
            "stats_b": detail_b["stats"],
            "timeline": aligned,
            "chart_a": detail_a["chart"], "chart_b": detail_b["chart"],
        }

    def get_watchlist_dashboard_data(self) -> List[Dict[str, Any]]:
        """Returns all watchlisted games enriched with latest rank, estimates, and trends."""
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM watchlist ORDER BY is_rival ASC, added_at DESC")
        items = [dict(row) for row in cursor.fetchall()]

        enriched = []
        for item in items:
            gid = item["game_id"]
            snap = self._latest_chart_record(gid, platform=item.get("platform"), country=item.get("country"))
            if snap:
                snap_dict = self.enrich_record_with_estimates(dict(snap))
                # Preserve watchlist specific fields (notes, is_rival, added_at)
                merged = {**snap_dict, "notes": item.get("notes"), "is_rival": item.get("is_rival"), "added_at": item.get("added_at")}
            else:
                merged = {**item, "rank": "--", "rank_change_day": None, "estimated_revenue_daily_formatted": "Chưa có snapshot"}
            enriched.append(merged)

        conn.close()
        return enriched
