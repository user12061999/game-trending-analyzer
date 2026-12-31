"""Run, stop, or inspect the background crawl/backup worker without the dashboard."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.services.background_worker import main  # noqa: E402


if __name__ == '__main__':
    raise SystemExit(main())
