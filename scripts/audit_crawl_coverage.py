"""Audit stored coverage in SQLite read-only mode, without starting a crawl."""

import argparse
from datetime import date
import json
from pathlib import Path
import sqlite3
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--days', type=int, default=30)
    parser.add_argument('--end-date', type=date.fromisoformat)
    args = parser.parse_args(argv)
    from app import config
    from app.services.crawl_coverage import coverage_history

    if not config.DB_PATH.is_file():
        parser.error('Chưa có database; audit không tự tạo database hoặc crawl dữ liệu.')
    try:
        with sqlite3.connect(config.DB_PATH.resolve().as_uri() + '?mode=ro', uri=True) as conn:
            conn.row_factory = sqlite3.Row
            result = coverage_history(args.days, args.end_date, connection=conn)
    except (ValueError, sqlite3.DatabaseError) as exc:
        parser.error(str(exc))
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
