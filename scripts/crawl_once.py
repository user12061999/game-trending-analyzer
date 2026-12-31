"""Run one daily crawl without starting the web server, then exit.

Used by the Windows scheduled task (see scripts/install_scheduled_tasks.ps1).
Retries only incomplete daily sources, unless --force is given.

Exit codes: 0 = crawled or skipped, 1 = failed/incomplete crawl, 2 = another crawl is running.
"""

import argparse
import logging
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import config  # noqa: E402


def setup_logging() -> Path:
    log_dir = Path(config.DATA_DIR) / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / f"crawl_{date.today():%Y-%m}.log"
    handlers = [logging.FileHandler(log_file, encoding="utf-8")]
    if sys.stdout is not None:  # pythonw.exe has no console
        handlers.append(logging.StreamHandler(sys.stdout))
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                        handlers=handlers, force=True)
    return log_file


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Run one market crawl and exit.")
    parser.add_argument("--force", action="store_true", help="Crawl all sources, including sources already complete today")
    parser.add_argument("--countries", help="Comma-separated country codes (default: CRAWL_COUNTRIES from .env)")
    parser.add_argument("--no-notifications", action="store_true",
                        help="Collect data without sending Discord/Telegram notifications")
    args = parser.parse_args(argv)
    countries = None
    if args.countries is not None:
        countries = sorted({c.strip().lower() for c in args.countries.split(',') if c.strip()})
        supported = {country['code'] for country in config.SUPPORTED_COUNTRIES}
        if not countries or set(countries) - supported:
            parser.error("--countries must contain supported country codes")

    log_file = setup_logging()
    log = logging.getLogger("crawl_once")

    from app.database.db import init_db
    from app.crawlers.orchestrator import CrawlerOrchestrator
    from app.analytics.trend_analyzer import TrendAnalyzer
    from app.notifications.notifier import AlertNotifier
    from app.services.crawl_service import CrawlService
    from app.services import crawl_lock

    init_db()
    service = CrawlService(CrawlerOrchestrator(), TrendAnalyzer(), None if args.no_notifications else AlertNotifier())
    log.info("Starting scheduled runner; notifications=%s; countries=%s",
             "disabled" if args.no_notifications else "configured channels", countries or "defaults")

    if crawl_lock.is_locked():
        log.info("Another crawl is running (%s) - exiting", crawl_lock.holder())
        return 2

    result = service.run_crawl(countries=countries, reason="windows-task",
                               skip_if_done_today=not args.force)
    last = service.last_run or {}
    if result is not None:
        coverage = last.get('coverage') or result.get('coverage') or {}
        incomplete = (result.get('status') not in (None, 'success')
                      or (coverage and not coverage.get('all_complete', False))
                      or (not coverage and not result.get('total_items')))
        log.info("Crawl finished: %s items; status=%s; complete=%s/%s; pending=%s (log: %s)",
                 result.get('total_items', 0), "incomplete" if incomplete else "complete",
                 coverage.get('complete', 'unknown'), coverage.get('expected', 'unknown'),
                 coverage.get('pending', 'unknown'), log_file)
        return 1 if incomplete else 0
    if last.get("skipped"):
        log.info("Skipped: %s", last["skipped"])
        return 0
    if last.get("error"):
        log.error("Crawl failed: %s", last["error"])
        return 1
    log.info("Another crawl is running - exiting")
    return 2


if __name__ == "__main__":
    sys.exit(main())
