"""Crawler Orchestrator to coordinate multi-platform crawls and calculate DoD / WoW deltas."""

import logging
from typing import List, Dict, Any, Optional
from datetime import datetime, date, timedelta
from app.database.db import get_db_connection, save_snapshot_batch, log_crawl
from app.crawlers.steam_crawler import SteamCrawler
from app.crawlers.app_store_crawler import AppStoreCrawler
from app.crawlers.google_play_crawler import GooglePlayCrawler
from app.crawlers.mobile_radar_crawler import MobileRadarCrawler
from app.config import SUPPORTED_COUNTRIES
from app.data_quality import SEARCH_TYPES, infer_rank_source

logger = logging.getLogger(__name__)

# iTunes RSS has no worldwide chart: requesting it always returns 0 entries.
APP_STORE_UNSUPPORTED_COUNTRIES = {"global"}

class CrawlerOrchestrator:
    def __init__(self):
        self.steam_crawler = SteamCrawler()
        self.app_store_crawler = AppStoreCrawler()
        self.google_play_crawler = GooglePlayCrawler()
        self.mobile_radar_crawler = MobileRadarCrawler()

    def calculate_deltas(self, records: List[Dict[str, Any]], connection=None) -> List[Dict[str, Any]]:
        """
        Calculates DoD (Day-over-Day) and WoW (Week-over-Week) rank changes.
        Positive value (+X): climbed X ranks.
        Negative value (-X): dropped X ranks.

        Missing calendar comparisons are None. A change since the previous
        observation is only comparable when the game appears in both charts.
        """
        if not records:
            return records

        charts: Dict[tuple, List[Dict[str, Any]]] = {}
        for rec in records:
            source = rec.get("rank_source") or infer_rank_source(rec["platform"], rec["ranking_type"])
            key = (rec["platform"], rec["country"], rec["ranking_type"], rec.get("period_type", "daily"),
                   source, rec.get("snapshot_date") or date.today().isoformat())
            charts.setdefault(key, []).append(rec)

        conn = connection or get_db_connection()
        try:
            cursor = conn.cursor()
            for (*chart_args, snap_date), chart_recs in charts.items():
                today = date.fromisoformat(snap_date)
                yesterday = (today - timedelta(days=1)).isoformat()
                last_week_str = (today - timedelta(days=7)).isoformat()

                # Most recent earlier snapshot date *for this chart*
                cursor.execute("""
                    SELECT MAX(snapshot_date) AS d FROM snapshots
                    WHERE platform = ? AND country = ? AND ranking_type = ?
                      AND period_type = ? AND rank_source = ? AND snapshot_date < ?
                """, (*chart_args, snap_date))
                row = cursor.fetchone()
                prev_date_str = row["d"] if row and row["d"] else None

                def ranks_on(day: Optional[str]) -> Dict[str, int]:
                    if not day:
                        return {}
                    cursor.execute("""
                        SELECT game_id, MIN(rank) AS rank FROM snapshots
                        WHERE platform = ? AND country = ? AND ranking_type = ?
                          AND period_type = ? AND rank_source = ? AND snapshot_date = ?
                        GROUP BY game_id
                    """, (*chart_args, day))
                    return {r["game_id"]: r["rank"] for r in cursor.fetchall()}

                prev_ranks = ranks_on(prev_date_str)
                week_ranks = ranks_on(last_week_str)

                game_ids = [r["game_id"] for r in chart_recs]
                placeholders = ",".join("?" * len(game_ids))
                cursor.execute(f"""
                    SELECT DISTINCT game_id FROM snapshots
                    WHERE platform = ? AND country = ? AND ranking_type = ?
                      AND period_type = ? AND rank_source = ? AND snapshot_date < ?
                      AND game_id IN ({placeholders})
                """, (*chart_args, snap_date, *game_ids))
                seen_before = {r["game_id"] for r in cursor.fetchall()}

                for rec in chart_recs:
                    gid = rec["game_id"]
                    cur = rec["rank"]
                    previous = prev_ranks[gid] - cur if gid in prev_ranks else None
                    rec["previous_snapshot_date"] = prev_date_str if previous is not None else None
                    rec["rank_change_previous"] = previous
                    rec["rank_change_day"] = previous if prev_date_str == yesterday else None
                    rec["rank_change_week"] = week_ranks[gid] - cur if gid in week_ranks else None
                    rec["is_new_entry"] = int(gid not in seen_before)
        finally:
            if connection is None:
                conn.close()
        return records

    def _save_batch(self, records: List[Dict[str, Any]], platform: str, country: str, ranking_type: str,
                    top_n=None, source_name="crawler", error_message=None, config_hash=None) -> int:
        """Computes deltas, saves and logs one chart. Empty results are logged as failures
        (crawlers swallow their own errors) so they surface in the data-health view."""
        from app.services.chart_sources import record_chart_run
        top_n = top_n or (30 if platform == 'mobile_googleplay' else 50)
        if not records:
            error_message = error_message or "Crawler returned 0 records"
            log_crawl(platform, country, ranking_type, 0, "failed", error_message)
            record_chart_run([], platform, country, ranking_type, top_n, status="failed",
                             source_name=source_name, error_message=error_message, config_hash=config_hash)
            return 0
        conn = get_db_connection()
        try:
            conn.execute("BEGIN IMMEDIATE")
            processed = self.calculate_deltas(records, connection=conn)
            # Only the latest non-empty observation represents this chart/day. Partial charts
            # must not inherit unobserved games from an earlier run and imply false completeness.
            conn.execute("DELETE FROM snapshots WHERE platform=? AND country=? AND ranking_type=? AND snapshot_date=?",
                         (platform, country, ranking_type, processed[0]["snapshot_date"]))
            save_snapshot_batch(processed, connection=conn)
            record_chart_run(processed, platform, country, ranking_type, top_n, connection=conn,
                             source_name=source_name, config_hash=config_hash)
            conn.commit()
        finally:
            conn.close()
        log_crawl(platform, country, ranking_type, len(processed), "success")
        return len(processed)

    def crawl_steam(self) -> int:
        """Crawls Steam PC most played and top sellers."""
        total = 0
        try:
            total += self._save_batch(self.steam_crawler.fetch_most_played(limit=50), "pc_steam", "global", "most_played")
            total += self._save_batch(self.steam_crawler.fetch_top_sellers(limit=50), "pc_steam", "global", "activity")
        except Exception as e:
            logger.error(f"Error in Steam crawl: {e}")
            log_crawl("pc_steam", "global", "all", 0, "failed", str(e))
        return total

    def crawl_mobile(self, countries: Optional[List[str]] = None) -> int:
        """Crawls App Store and Google Play for specified or top countries."""
        if not countries:
            countries = ["us", "vn", "kr", "jp", "gb", "global"]

        total = 0
        for country in countries:
            # 1. App Store (Apple publishes per-country charts only; there is no "global" feed)
            app_store_types = [] if country.lower() in APP_STORE_UNSUPPORTED_COUNTRIES else ["top_grossing", "top_free"]
            for r_type in app_store_types:
                try:
                    records = self.app_store_crawler.fetch_rankings(country=country, ranking_type=r_type, limit=50)
                    total += self._save_batch(records, "mobile_appstore", country, r_type)
                except Exception as e:
                    logger.error(f"Error crawling App Store for {country} {r_type}: {e}")
                    log_crawl("mobile_appstore", country, r_type, 0, "failed", str(e))

            # 2. Google Play
            if country.lower() == "global":
                continue
            for r_type in ["top_free", "top_grossing"]:
                try:
                    records = self.google_play_crawler.fetch_rankings(country=country, ranking_type=r_type, limit=30)
                    total += self._save_batch(records, "mobile_googleplay", country, SEARCH_TYPES[r_type])
                except Exception as e:
                    logger.error(f"Error crawling Google Play for {country} {r_type}: {e}")
                    log_crawl("mobile_googleplay", country, SEARCH_TYPES[r_type], 0, "failed", str(e))

        return total

    def crawl_source(self, source):
        platform, country, kind = (source[k] for k in ("platform", "country", "ranking_type"))
        try:
            if source["source_name"] == "android_feed":
                from app.services.android_source import fetch_chart
                records = fetch_chart(country, kind)
            elif platform == "pc_steam":
                fetch = self.steam_crawler.fetch_most_played if kind == "most_played" else self.steam_crawler.fetch_top_sellers
                records = fetch(limit=source["top_n"])
            elif platform == "mobile_appstore":
                records = self.app_store_crawler.fetch_rankings(country=country, ranking_type=kind, limit=source["top_n"])
            else:
                records = self.google_play_crawler.fetch_rankings(country=country, ranking_type=kind, limit=source["top_n"])
            return self._save_batch(records, platform, country, kind, source["top_n"], source["source_name"],
                                    config_hash=source.get("config_hash"))
        except Exception as exc:
            # External feed URLs and bearer tokens must never appear in logs or API errors.
            message = str(exc)[:500] if source["source_name"] == "android_feed" and isinstance(exc, ValueError) else "Không thu thập được nguồn dữ liệu."
            return self._save_batch([], platform, country, kind, source["top_n"], source["source_name"], message,
                                    config_hash=source.get("config_hash"))

    def run_full_crawl(self, countries: Optional[List[str]] = None, sources=None) -> Dict[str, Any]:
        """Collect explicitly selected sources, preserving every other chart."""
        from app.services.crawl_coverage import expected_sources, daily_coverage
        selected = expected_sources(countries) if sources is None else sources
        steam_count = mobile_count = 0
        for source in selected:
            count = self.crawl_source(source)
            if source["platform"] == "pc_steam":
                steam_count += count
            else:
                mobile_count += count
        
        radar_result = {}
        try:
            conn = get_db_connection()
            try:
                refreshed = conn.execute("SELECT 1 FROM radar_refresh_runs WHERE substr(finished_at,1,10)=? LIMIT 1",
                                         (date.today().isoformat(),)).fetchone()
            finally:
                conn.close()
            if not refreshed:
                radar_result = self.mobile_radar_crawler.run_radar_update()
        except Exception as e:
            logger.error(f"Error running mobile radar crawl: {e}")

        coverage = daily_coverage(countries)
        return {
            "status": "success" if coverage["all_complete"] else "partial",
            "timestamp": datetime.now().isoformat(),
            "steam_items_crawled": steam_count,
            "mobile_items_crawled": mobile_count,
            "upcoming_mobile_radar": radar_result,
            "total_items": steam_count + mobile_count,
            "coverage": coverage,
            "sources_attempted": len(selected),
        }
