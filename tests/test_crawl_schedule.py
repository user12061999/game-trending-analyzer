"""Exercise paused scheduler jobs and the Windows installer's read-only preview."""

import json
import shutil
import subprocess
import sys
from datetime import timedelta
from pathlib import Path

import pytest

from app.services import crawl_service


def test_retry_survives_resume_and_preserves_source_recovery(monkeypatch):
    service = crawl_service.CrawlService(None, None, None)
    assert service.next_retry_run() is None
    calls = []
    monkeypatch.setattr(service, 'run_crawl', lambda **kwargs: calls.append(kwargs))
    original_start = service.scheduler.start
    monkeypatch.setattr(service.scheduler, 'start', lambda: original_start(paused=True))
    try:
        service.start_schedule(lambda: None)
        retry = service.scheduler.get_job('source_retry_job')
        assert retry.misfire_grace_time == 3600
        assert retry.coalesce is True and retry.max_instances == 1
        assert retry.trigger.interval == timedelta(hours=1)
        retry.func()
        assert calls == [{'reason': 'source-retry', 'skip_if_done_today': True}]
        daily = service.scheduler.get_job('daily_crawl_job')
        assert daily.max_instances == 1
        assert service.next_scheduled_run() is not None
        assert service.next_retry_run() == retry.next_run_time.isoformat(timespec='seconds')
    finally:
        service.shutdown()


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows Task Scheduler cmdlets required')
def test_installer_preview_uses_hourly_and_logon_recovery_and_offline_backup():
    powershell = shutil.which('pwsh') or shutil.which('powershell')
    assert powershell
    script = Path(__file__).resolve().parents[1] / 'scripts' / 'install_scheduled_tasks.ps1'
    result = subprocess.run([powershell, '-NoLogo', '-NoProfile', '-NonInteractive',
                             '-ExecutionPolicy', 'Bypass', '-File', str(script), '-Preview'],
                            capture_output=True, encoding='utf-8-sig', timeout=30)
    assert result.returncode == 0, result.stderr
    plan = json.loads(result.stdout)
    assert plan['user_logon'] == 'Interactive' and plan['run_level'] == 'Limited'
    assert plan['crawl']['daily_times'] == ['06:00', '18:00']
    assert plan['crawl']['retry_interval'] == 'PT1H'
    assert plan['crawl']['retry_duration'] == 'PT11H59M59S'
    assert plan['crawl']['logon_delay'] == 'PT1M'
    assert plan['crawl']['start_when_available'] is True
    assert plan['crawl']['restart_count'] == 3 and plan['crawl']['restart_interval'] == 'PT15M'
    assert plan['crawl']['network_required'] is True
    assert plan['backup']['network_required'] is False
    assert plan['backup']['day'] == 'Sunday' and plan['backup']['time'] == '12:00'
    assert '--force' not in plan['crawl']['arguments']
    assert '--no-notifications' not in plan['crawl']['arguments']
