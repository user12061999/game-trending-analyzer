"""Background scheduling, ownership and stop behavior without launching real jobs."""

from datetime import datetime, timedelta
import json
from pathlib import Path
import threading

import pytest

from app.services import background_worker as worker


class Clock:
    def __init__(self, stamp=datetime(2026, 12, 30, 13, 10)):
        self.stamp = stamp
        self.elapsed = 0
        self.on_sleep = None

    def now(self):
        return self.stamp

    def monotonic(self):
        return self.elapsed

    def sleep(self, seconds):
        self.elapsed += seconds
        self.stamp += timedelta(seconds=seconds)
        if self.on_sleep:
            self.on_sleep()


class Process:
    def __init__(self, pid, code=0, clock=None, finish_after=0):
        self.pid = pid
        self.code = code
        self.clock = clock
        self.finish_at = clock.elapsed + finish_after if clock else None
        self.returncode = None

    def poll(self):
        if self.returncode is None and (not self.clock or self.clock.elapsed >= self.finish_at):
            self.returncode = self.code
        return self.returncode

    def wait(self, timeout=None):
        assert self.poll() is not None
        return self.returncode


class Jobs:
    def __init__(self, codes=(0, 0), clock=None, finish_after=0):
        self.codes = iter(codes)
        self.calls = []
        self.processes = []
        self.clock = clock
        self.finish_after = finish_after

    def __call__(self, command, **options):
        # A backup must never launch while a crawl child is alive.
        assert not self.processes or self.processes[-1].poll() is not None
        process = Process(9000 + len(self.calls), next(self.codes), self.clock, self.finish_after)
        self.calls.append((command, options))
        self.processes.append(process)
        return process


def make_worker(tmp_path, clock=None, jobs=None, **kwargs):
    clock = clock or Clock()
    jobs = jobs or Jobs()
    instance = worker.BackgroundWorker(root=tmp_path, data_dir=tmp_path / 'data', python='service-python.exe',
                                       now=clock.now, monotonic=clock.monotonic, sleep=clock.sleep,
                                       popen=jobs, hour=6, minute=0, **kwargs)
    return instance, clock, jobs


@pytest.mark.parametrize('stamp,expected', [
    (datetime(2026, 12, 30, 5, 59), datetime(2026, 12, 30, 6)),
    (datetime(2026, 12, 30, 6), datetime(2026, 12, 30, 18)),
    (datetime(2026, 12, 30, 23), datetime(2026, 12, 31, 6)),
])
def test_daily_anchors_are_strictly_future_and_roll_to_next_day(stamp, expected):
    assert worker.next_crawl_anchor(stamp, 6, 0) == expected
    assert worker.next_crawl_anchor(datetime(2026, 12, 30, 23), 22, 30) == datetime(2026, 12, 31, 10, 30)


def test_backup_period_handles_sunday_noon_and_year_rollover():
    assert worker.backup_period(datetime(2027, 1, 3, 11, 59)) == datetime(2026, 12, 27, 12)
    assert worker.backup_period(datetime(2027, 1, 3, 12)) == datetime(2027, 1, 3, 12)
    assert worker.backup_period(datetime(2027, 1, 5, 9)) == datetime(2027, 1, 3, 12)


def test_worker_kernel_lock_blocks_duplicate_and_read_only_probe_creates_nothing(tmp_path):
    data_dir = tmp_path / 'data'
    assert not worker.worker_running(data_dir)
    assert not data_dir.exists()
    lock = worker.WorkerLock(data_dir / worker.LOCK_NAME)
    duplicate = worker.WorkerLock(data_dir / worker.LOCK_NAME)
    assert lock.acquire()
    try:
        assert worker.worker_running(data_dir)
        assert not duplicate.acquire()
    finally:
        lock.release()
    assert lock.path.exists() and not worker.worker_running(data_dir)
    assert duplicate.acquire()
    duplicate.release()


def test_startup_crawl_and_weekly_backup_are_serial_and_success_period_survives_restart(tmp_path):
    instance, clock, jobs = make_worker(tmp_path)
    assert instance.run(once=True) == 0
    assert [Path(command[5]).name for command, _ in jobs.calls] == ['crawl_once.py', 'backup_db.py']
    assert all(command[0] == 'service-python.exe' and options['cwd'] == str(tmp_path.resolve())
               for command, options in jobs.calls)
    assert jobs.calls[1][0][6:] == ['--keep', '8']
    status = worker.read_state(instance.data_dir)
    assert status['state'] == 'stopped' and status['mode'] == 'background-worker'
    assert status['root'] == str(tmp_path.resolve()) and isinstance(status['pid'], int)
    assert status['last_backup_period'] == '2026-12-27T12:00:00'
    assert status['next_backup'] == '2027-01-03T12:00:00'
    assert not list(instance.data_dir.glob('*.tmp'))
    assert not worker.worker_running(instance.data_dir)

    following_day = Clock(clock.stamp + timedelta(days=1))
    restarted, _, jobs = make_worker(tmp_path, clock=following_day, jobs=Jobs((0,)))
    assert restarted.run(once=True) == 0
    assert [Path(command[5]).name for command, _ in jobs.calls] == ['crawl_once.py']

    next_week, _, jobs = make_worker(tmp_path, clock=Clock(datetime(2027, 1, 5, 9)))
    assert next_week.run(once=True) == 0
    assert [Path(command[5]).name for command, _ in jobs.calls] == ['crawl_once.py', 'backup_db.py']
    assert worker.read_state(next_week.data_dir)['last_backup_period'] == '2027-01-03T12:00:00'


@pytest.mark.parametrize('code,delay', [(0, 3600), (1, 3600), (2, 60)])
def test_busy_crawl_retries_soon_while_other_results_wait_for_hour_or_anchor(tmp_path, code, delay):
    instance, clock, _ = make_worker(tmp_path, jobs=Jobs((code, 0)))
    assert instance.run(once=True) == 0
    status = worker.read_state(instance.data_dir)
    assert datetime.fromisoformat(status['next_crawl']) == clock.now() + timedelta(seconds=delay)
    assert status['last_crawl']['exit_code'] == code

    anchor_worker, _, _ = make_worker(tmp_path / 'near-anchor', clock=Clock(datetime(2026, 12, 30, 5, 59, 30)))
    assert anchor_worker.run(once=True) == 0
    assert worker.read_state(anchor_worker.data_dir)['next_crawl'] == '2026-12-30T06:00:00'


def test_failed_backup_does_not_mark_week_done_and_retries_in_one_hour(tmp_path):
    instance, clock, _ = make_worker(tmp_path, jobs=Jobs((0, 1)))
    assert instance.run(once=True) == 0
    status = worker.read_state(instance.data_dir)
    assert 'last_backup_period' not in status
    assert status['last_backup']['exit_code'] == 1
    assert datetime.fromisoformat(status['next_backup']) == clock.now() + timedelta(hours=1)


def test_stop_during_crawl_allows_completion_then_skips_backup(tmp_path):
    clock = Clock()
    event = threading.Event()
    clock.on_sleep = event.set
    jobs = Jobs((0,), clock=clock, finish_after=3)
    killed = []
    instance, _, _ = make_worker(tmp_path, clock=clock, jobs=jobs, stop_event=event,
                                  terminate_tree=lambda process: killed.append(process.pid))
    assert instance.run() == 0
    assert len(jobs.calls) == 1 and not killed
    status = worker.read_state(instance.data_dir)
    assert status['state'] == 'stopped' and status['last_crawl']['exit_code'] == 0
    assert not status['last_crawl']['interrupted'] and 'child_pid' not in status


def test_stop_timeout_terminates_only_supervised_tree_and_leaves_crawl_lock_untouched(tmp_path):
    clock = Clock()
    event = threading.Event()
    clock.on_sleep = event.set
    jobs = Jobs((0,), clock=clock, finish_after=1000)
    killed = []

    def terminate(process):
        killed.append(process.pid)
        process.returncode = -15

    instance, _, _ = make_worker(tmp_path, clock=clock, jobs=jobs, stop_event=event,
                                  terminate_tree=terminate, stop_grace=2)
    instance.data_dir.mkdir()
    crawl_lock = instance.data_dir / 'crawl.lock'
    crawl_lock.write_text('{"pid": 42}', encoding='utf-8')
    assert instance.run() == 0
    assert killed == [jobs.processes[0].pid]
    status = worker.read_state(instance.data_dir)
    assert status['last_crawl']['interrupted'] and status['last_crawl']['exit_code'] == -15
    assert crawl_lock.read_text(encoding='utf-8') == '{"pid": 42}'


def test_process_launch_failure_is_visible_and_does_not_leave_worker_lock(tmp_path):
    def fail_start(*args, **kwargs):
        raise FileNotFoundError('missing runtime')

    instance, _, _ = make_worker(tmp_path, jobs=fail_start)
    assert instance.run(once=True) == 1
    status = worker.read_state(instance.data_dir)
    assert status['state'] == 'failed' and status['error'] == 'FileNotFoundError'
    assert not worker.worker_running(instance.data_dir)


def test_heartbeat_failure_after_spawn_does_not_detach_live_child(tmp_path, monkeypatch):
    clock = Clock()
    jobs = Jobs((0,), clock=clock, finish_after=1000)
    killed = []

    def terminate(process):
        killed.append(process.pid)
        process.returncode = -15

    instance, _, _ = make_worker(tmp_path, clock=clock, jobs=jobs, terminate_tree=terminate)
    original_save = instance._save

    def fail_child_heartbeat(state=None):
        if instance.state.get('child_pid'):
            raise OSError('state write failed')
        original_save(state)

    monkeypatch.setattr(instance, '_save', fail_child_heartbeat)
    assert instance.run(once=True) == 1
    assert killed == [jobs.processes[0].pid]
    assert not worker.worker_running(instance.data_dir)


def test_live_loop_retries_busy_crawl_without_repeating_successful_backup(tmp_path):
    clock = Clock()
    event = threading.Event()
    jobs = Jobs((2, 0, 0))

    def stop_after_retry():
        if len(jobs.calls) >= 3:
            event.set()

    clock.on_sleep = stop_after_retry
    instance, _, _ = make_worker(tmp_path, clock=clock, jobs=jobs, stop_event=event)
    assert instance.run() == 0
    assert [Path(command[5]).name for command, _ in jobs.calls] == [
        'crawl_once.py', 'backup_db.py', 'crawl_once.py']
    assert clock.elapsed == 61
    status = worker.read_state(instance.data_dir)
    assert status['last_crawl']['exit_code'] == 0
    assert status['last_backup_period'] == '2026-12-27T12:00:00'


def test_check_and_stop_commands_do_not_start_jobs_or_create_data_when_worker_absent(tmp_path, monkeypatch, capsys):
    data_dir = tmp_path / 'absent-data'
    monkeypatch.setattr(worker.config, 'DATA_DIR', data_dir)

    def unexpected(*args, **kwargs):
        raise AssertionError('read-only control must not spawn a child')

    monkeypatch.setattr(worker.subprocess, 'Popen', unexpected)
    assert worker.main(['--check']) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload['worker_running'] is False and payload['status'] == {}
    assert not data_dir.exists()
    assert worker.main(['stop']) == 0
    assert json.loads(capsys.readouterr().out) == {'stop_requested': False}
    assert not data_dir.exists()


def test_stop_command_requests_existing_worker_and_start_discards_old_marker(tmp_path, monkeypatch, capsys):
    instance, _, _ = make_worker(tmp_path)
    monkeypatch.setattr(worker.config, 'DATA_DIR', instance.data_dir)
    lock = worker.WorkerLock(instance.data_dir / worker.LOCK_NAME)
    assert lock.acquire()
    try:
        assert worker.main(['stop']) == 0
        assert json.loads(capsys.readouterr().out) == {'stop_requested': True}
        assert (instance.data_dir / worker.STOP_NAME).is_file()
    finally:
        lock.release()
    assert instance.run(once=True) == 0
    assert not (instance.data_dir / worker.STOP_NAME).exists()
