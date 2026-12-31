"""Crawl coordination: single-run lock, fixed-time daily schedule and startup catch-up."""

import logging
import threading
from datetime import date, datetime
from typing import List, Optional

from apscheduler.schedulers.background import BackgroundScheduler

from app.config import DAILY_CRAWL_HOUR, DAILY_CRAWL_MINUTE
from app.database.db import get_db_connection
from app.services import crawl_lock

logger = logging.getLogger(__name__)


class CrawlService:
    def __init__(self, orchestrator, analyzer, notifier):
        self.orchestrator = orchestrator
        self.analyzer = analyzer
        self.notifier = notifier
        self._lock = threading.Lock()
        self.last_run: Optional[dict] = None
        self.last_alerts: Optional[dict] = None
        self.scheduler = BackgroundScheduler()

    @property
    def is_crawling(self) -> bool:
        # True if this process is crawling, or another process (e.g. the scheduled task) holds the lock
        return self._lock.locked() or crawl_lock.is_locked()

    def run_crawl(self, countries: Optional[List[str]] = None, reason: str = "manual",
                   skip_if_done_today: bool = False, retry_missing: bool = False, source_key: str = None,
                   android_only: bool = False) -> Optional[dict]:
        """Runs a full crawl unless one is already running (in any process). Returns None if skipped.

        Automatic runs retry only failed, absent or incomplete sources within the shared lock.
        """
        if not self._lock.acquire(blocking=False):
            logger.info("Crawl (%s) skipped: another crawl is running", reason)
            return None
        if not crawl_lock.acquire(owner=reason):
            self._lock.release()
            logger.info("Crawl (%s) skipped: another process holds the crawl lock (%s)", reason, crawl_lock.holder())
            return None
        started = datetime.now()
        try:
            from app.services.crawl_coverage import daily_coverage
            coverage = daily_coverage(countries)
            selected = [s for s in coverage["sources"] if (not (skip_if_done_today or retry_missing) or s["status"] != "complete")
                        and (source_key is None or s["key"] == source_key)
                        and (not android_only or s["source_name"] == "android_feed")]
            if not selected:
                self._monitor_if_needed()
                self._refresh_aso_if_needed()
                self.last_alerts = self._run_alerts(crawl_ok=True)
                logger.info("Crawl (%s) skipped: all selected sources complete", reason)
                self.last_run = {"reason": reason, "started_at": started.isoformat(timespec="seconds"),
                                 "skipped": "all selected sources complete", "coverage": coverage}
                return None
            logger.info("Starting crawl (%s)", reason)
            result = self.orchestrator.run_full_crawl(countries=countries, sources=selected)
            self._monitor_if_needed(force=result.get("total_items", 0) > 0)
            self._refresh_aso_if_needed()
            self.last_alerts = self._run_alerts(crawl_ok=result.get("total_items", 0) > 0)
            self.last_run = {
                "reason": reason,
                "started_at": started.isoformat(timespec="seconds"),
                "finished_at": datetime.now().isoformat(timespec="seconds"),
                "total_items": result.get("total_items", 0),
                "coverage": daily_coverage(countries),
            }
            if result.get('total_items', 0) > 0:
                try:
                    from app.analytics.opportunity_radar import save_morning_report
                    save_morning_report(started.date())
                except Exception:
                    logger.exception('Unable to save opportunity report')
                try:
                    from app.analytics.weekly_prototypes import save_weekly_prototypes
                    save_weekly_prototypes(started.date())
                except Exception:
                    logger.exception('Unable to save weekly prototype report')
                try:
                    from app.services import auto_research
                    token = auto_research.claim()
                    if token:
                        auto_research.run(token)
                except Exception:
                    logger.exception('Auto research unavailable after crawl')
            return result
        except Exception as e:
            logger.error("Crawl (%s) failed: %s", reason, e)
            self.last_alerts = self._run_alerts(crawl_ok=False)
            self.last_run = {
                "reason": reason,
                "started_at": started.isoformat(timespec="seconds"),
                "finished_at": datetime.now().isoformat(timespec="seconds"),
                "error": str(e),
            }
            return None
        finally:
            crawl_lock.release()
            self._lock.release()

    def _run_alerts(self, crawl_ok: bool) -> Optional[dict]:
        """Digest / breakout / sustained / health / weekly alerts, each deduplicated via alert_log."""
        if self.notifier is None:
            return None
        try:
            from app.notifications.alert_engine import AlertEngine
            summary = AlertEngine(self.notifier, self.analyzer).run_after_crawl(crawl_ok=crawl_ok)
            logger.info("Alerts after crawl: %s", summary)
            return summary
        except Exception as e:
            logger.warning("Alert dispatch failed: %s", e)
            return {"error": str(e)}

    @staticmethod
    def _monitor_if_needed(force=False):
        from app.services.watch_monitor import refresh_watchlist
        conn = get_db_connection()
        try:
            has_targets = conn.execute("SELECT 1 FROM watch_targets WHERE active=1 LIMIT 1").fetchone()
            already_done = conn.execute("SELECT 1 FROM monitor_runs WHERE status='completed' AND substr(started_at,1,10)=? LIMIT 1", (date.today().isoformat(),)).fetchone()
        finally:
            conn.close()
        if has_targets and (force or not already_done):
            return refresh_watchlist()
        from app.analytics.personal_brief import save_daily_brief
        return save_daily_brief()

    @staticmethod
    def _refresh_aso_if_needed():
        conn = get_db_connection()
        try:
            has_keywords = conn.execute("SELECT 1 FROM aso_keywords LIMIT 1").fetchone()
        finally:
            conn.close()
        if not has_keywords:
            return None
        try:
            from app.analytics.aso_keyword_tracker import refresh_all_keywords
            return refresh_all_keywords(skip_if_done_today=True)
        except Exception as exc:
            logger.warning("ASO keyword auto-refresh failed: %s", exc)
            return {"error": str(exc)}

    def send_daily_digest_if_needed(self) -> Optional[dict]:
        """08:00 safety net: sends today's digest only if no crawl has sent it yet."""
        if self.notifier is None:
            return None
        from app.notifications.alert_engine import AlertEngine
        config = self.notifier.get_config()
        if not self.notifier.has_channel(config):
            return {"skipped": "no channel"}
        return AlertEngine(self.notifier, self.analyzer).send_daily_digest(config)

    def run_crawl_async(self, countries: Optional[List[str]] = None, reason: str = "manual",
                         skip_if_done_today: bool = False, retry_missing: bool = False, source_key: str = None,
                         android_only: bool = False) -> bool:
        """Starts a crawl in a background thread. Returns False if one is already running."""
        if self.is_crawling:
            return False
        threading.Thread(target=self.run_crawl, kwargs={"countries": countries, "reason": reason,
            "skip_if_done_today": skip_if_done_today, "retry_missing": retry_missing, "source_key": source_key,
            "android_only": android_only}, daemon=True).start()
        return True

    @staticmethod
    def has_snapshot_for(day: date) -> bool:
        from app.services.crawl_coverage import daily_coverage
        return daily_coverage(target_date=day)["all_complete"]

    def catch_up_if_needed(self) -> bool:
        """Repair incomplete sources after startup, including partially successful earlier crawls."""
        if self.has_snapshot_for(date.today()):
            return False
        logger.info("Daily sources incomplete — running catch-up crawl in background")
        return self.run_crawl_async(reason="startup-catch-up", skip_if_done_today=True)

    def start_schedule(self, digest_job) -> None:
        self.scheduler.add_job(
            lambda: self.run_crawl(reason="scheduled", skip_if_done_today=True),
            "cron",
            hour=DAILY_CRAWL_HOUR,
            minute=DAILY_CRAWL_MINUTE,
            id="daily_crawl_job",
            replace_existing=True,
            misfire_grace_time=3600,
            coalesce=True,
            max_instances=1,
        )
        self.scheduler.add_job(
            lambda: self.run_crawl(reason="source-retry", skip_if_done_today=True),
            "interval", hours=1, id="source_retry_job", replace_existing=True,
            coalesce=True, max_instances=1, misfire_grace_time=3600,
        )
        self.scheduler.add_job(
            digest_job, "cron", hour=8, minute=0, id="daily_digest_job",
            replace_existing=True, misfire_grace_time=3600, coalesce=True,
        )
        self.scheduler.start()

    def _next_run(self, job_id: str) -> Optional[str]:
        job = self.scheduler.get_job(job_id) if self.scheduler.running else None
        if job and job.next_run_time:
            return job.next_run_time.isoformat(timespec="seconds")
        return None

    def next_scheduled_run(self) -> Optional[str]:
        return self._next_run('daily_crawl_job')

    def next_retry_run(self) -> Optional[str]:
        return self._next_run('source_retry_job')

    def shutdown(self) -> None:
        if self.scheduler.running:
            self.scheduler.shutdown(wait=False)
