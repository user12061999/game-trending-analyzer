"""Crawler Orchestrator to coordinate multi-platform crawls and calculate DoD / WoW deltas."""

import logging
from typing import List, Dict, Any, Optional
from datetime import datetime, date, timedelta
from app.database.db import get_db_connection, save_snapshot_batch
from app.crawlers.steam_crawler import SteamCrawler
from app.crawlers.app_store_crawler import AppStoreCrawler
from app.crawlers.google_play_crawler import GooglePlayCrawler
from app.crawlers.mobile_radar_crawler import MobileRadarCrawler
from app.data_quality import infer_rank_source

logger = logging.getLogger(__name__)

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

    @staticmethod
    def _validated_batch(records, platform, country, ranking_type, day, top_n):
        """Reject cross-chart observations before they can replace an existing chart."""
        from app.services.crawl_coverage import SAMPLE_TYPES
        expected_source = "external_chart" if ranking_type.startswith("external_") else infer_rank_source(platform, ranking_type)
        normalized, urls = [], set()
        for record in records:
            if not isinstance(record, dict):
                raise ValueError("Nguồn trả về bản ghi không hợp lệ.")
            if any(record.get(key) != expected for key, expected in (
                    ("platform", platform), ("country", country), ("ranking_type", ranking_type),
                    ("snapshot_date", day))):
                raise ValueError("Dữ liệu không khớp cửa hàng/quốc gia/loại bảng/ngày được yêu cầu.")
            source = record.get("rank_source") or expected_source
            if (record.get("period_type", "daily") != "daily" or source != expected_source
                    or record.get("source_country", country) != country):
                raise ValueError("Phạm vi thời gian hoặc xuất xứ dữ liệu không khớp nguồn được yêu cầu.")
            rank = record.get("rank")
            if isinstance(rank, bool) or not isinstance(rank, int) or not 1 <= rank <= top_n:
                raise ValueError("Nguồn trả về thứ hạng ngoài phạm vi Top N được yêu cầu.")
            if not isinstance(record.get("game_id"), str) or not record["game_id"].strip():
                raise ValueError("Nguồn trả về game thiếu ID.")
            if record.get("source_url"):
                urls.add(record["source_url"])
            normalized.append({**record, "rank_source": source})
        if ranking_type not in SAMPLE_TYPES and (len(urls) > 1 or (
                urls and any(record.get("source_url") not in urls for record in normalized))):
            raise ValueError("Một bảng/ngày chứa nhiều URL nguồn không đồng nhất.")
        return normalized

    def _save_batch(self, records: List[Dict[str, Any]], platform: str, country: str, ranking_type: str,
                    top_n=None, source_name="crawler", error_message=None, config_hash=None, snapshot_date=None) -> int:
        """Persist one attempt atomically; a failed attempt preserves earlier observations."""
        from app.services.chart_sources import record_chart_run
        top_n = top_n or (30 if platform == 'mobile_googleplay' else 50)
        day = snapshot_date or date.today().isoformat()
        if records:
            try:
                records = self._validated_batch(records, platform, country, ranking_type, day, top_n)
            except ValueError as exc:
                records, error_message = [], str(exc)
        status = "success" if records else "failed"
        if not records:
            error_message = error_message or "Crawler returned 0 records"
        conn = get_db_connection()
        try:
            conn.execute("BEGIN IMMEDIATE")
            complete = (sorted(row["rank"] for row in records) == list(range(1, top_n + 1))
                        and len({row["game_id"] for row in records}) == len(records))
            # Duplicate IDs collapse in SQLite. Count the observations actually retained,
            # but keep an originally duplicated chart partial even if deduping fills Top N.
            retained = list({row["game_id"]: row for row in records}.values())
            processed = self.calculate_deltas(retained, connection=conn)
            if processed:
                # Partial charts must not inherit unobserved games from an earlier attempt.
                conn.execute("DELETE FROM snapshots WHERE platform=? AND country=? AND ranking_type=? AND snapshot_date=?",
                             (platform, country, ranking_type, day))
                save_snapshot_batch(processed, connection=conn)
            record_chart_run(processed, platform, country, ranking_type, top_n, connection=conn,
                             source_name=source_name, config_hash=config_hash, snapshot_date=day,
                             status=status, error_message=error_message, complete=complete)
            conn.execute("""INSERT INTO crawl_history
                (crawled_at,platform,country,ranking_type,items_count,status,error_message)
                VALUES (?,?,?,?,?,?,?)""",
                (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), platform, country, ranking_type,
                 len(processed), status, error_message))
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
        return len(processed)

    def crawl_steam(self) -> int:
        """Crawls Steam PC most played and top sellers."""
        from app.services.crawl_coverage import expected_sources
        return sum(self.crawl_source(source) for source in expected_sources([]) if source["platform"] == "pc_steam")

    def crawl_mobile(self, countries: Optional[List[str]] = None) -> int:
        """Crawls App Store and Google Play for specified or top countries."""
        from app.services.crawl_coverage import expected_sources
        if not countries:
            countries = ["us", "vn", "kr", "jp", "gb", "global"]
        return sum(self.crawl_source(source) for source in expected_sources(countries)
                   if source["platform"] != "pc_steam")

    def crawl_source(self, source):
        platform, country, kind = (source[k] for k in ("platform", "country", "ranking_type"))
        expected_day = date.today().isoformat()
        try:
            if source["source_name"] == "android_feed":
                from app.services.android_source import fetch_chart, source_settings, source_fingerprint

                def ensure_current_config():
                    if source.get("config_hash") and source_fingerprint(source_settings()) != source["config_hash"]:
                        raise ValueError("Cấu hình nguồn Android đã đổi; tải lại danh sách nguồn trước khi thử lại.")

                ensure_current_config()
                records = fetch_chart(country, kind)
                ensure_current_config()
            elif platform == "pc_steam":
                fetch = self.steam_crawler.fetch_most_played if kind == "most_played" else self.steam_crawler.fetch_top_sellers
                records = fetch(limit=source["top_n"])
            elif platform == "mobile_appstore":
                records = self.app_store_crawler.fetch_rankings(country=country, ranking_type=kind, limit=source["top_n"])
            else:
                records = self.google_play_crawler.fetch_rankings(country=country, ranking_type=kind, limit=source["top_n"])
            return self._save_batch(records, platform, country, kind, source["top_n"], source["source_name"],
                                    config_hash=source.get("config_hash"), snapshot_date=expected_day)
        except Exception as exc:
            # External feed URLs and bearer tokens must never appear in logs or API errors.
            message = str(exc)[:500] if source["source_name"] == "android_feed" and isinstance(exc, ValueError) else "Không thu thập được nguồn dữ liệu."
            return self._save_batch([], platform, country, kind, source["top_n"], source["source_name"], message,
                                    config_hash=source.get("config_hash"), snapshot_date=expected_day)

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
