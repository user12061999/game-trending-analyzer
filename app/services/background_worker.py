"""One background supervisor for crawl recovery and weekly SQLite backups.

The worker has no HTTP server and imports no crawler. Each job runs in its own
Python child so an interrupted service cannot leave in-process work running.
"""

import argparse
from datetime import datetime, timedelta
import errno
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time

from app import config


LOGGER = logging.getLogger(__name__)
STATE_NAME = 'background-worker-state.json'
LOCK_NAME = 'background-worker.lock'
STOP_NAME = 'background-worker.stop'
POLL_SECONDS = 1
HEARTBEAT_SECONDS = 30
STOP_GRACE_SECONDS = 90


def next_crawl_anchor(now, hour, minute):
    """Next of the two daily wall-clock anchors, strictly after now."""
    candidates = []
    for offset in (0, 1):
        day = now + timedelta(days=offset)
        for anchor_hour in (hour, (hour + 12) % 24):
            candidate = day.replace(hour=anchor_hour, minute=minute, second=0, microsecond=0)
            if candidate > now:
                candidates.append(candidate)
    return min(candidates)


def backup_period(now):
    """Most recent Sunday noon: one catch-up period, never a historical backlog."""
    sunday = (now - timedelta(days=(now.weekday() + 1) % 7)).replace(
        hour=12, minute=0, second=0, microsecond=0)
    return sunday if sunday <= now else sunday - timedelta(days=7)


def _file_lock(stream, acquire):
    stream.seek(0)
    if os.name == 'nt':
        import msvcrt
        msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK if acquire else msvcrt.LK_UNLCK, 1)
    else:
        import fcntl
        fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB if acquire else fcntl.LOCK_UN)


class WorkerLock:
    """A kernel lock that is released on process exit, with no age-based stealing."""

    def __init__(self, path):
        self.path = Path(path)
        self.stream = None

    def acquire(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        stream = self.path.open('a+b')
        try:
            if self.path.stat().st_size == 0:
                stream.write(b'0')
                stream.flush()
            _file_lock(stream, True)
        except OSError as exc:
            stream.close()
            if exc.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                return False
            raise
        self.stream = stream
        return True

    def release(self):
        if self.stream is not None:
            try:
                _file_lock(self.stream, False)
            finally:
                self.stream.close()
                self.stream = None
        # Never unlink a lock file: another process may already be locking it.


def worker_running(data_dir):
    """Probe an existing lock without creating or changing any files."""
    path = Path(data_dir) / LOCK_NAME
    try:
        stream = path.open('r+b')
    except FileNotFoundError:
        return False
    try:
        try:
            _file_lock(stream, True)
        except OSError as exc:
            if exc.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                return True
            raise
        _file_lock(stream, False)
        return False
    finally:
        stream.close()


def read_state(data_dir):
    try:
        value = json.loads((Path(data_dir) / STATE_NAME).read_text(encoding='utf-8'))
        return value if isinstance(value, dict) else {}
    except (FileNotFoundError, ValueError, OSError):
        return {}


def request_stop(data_dir):
    # WinSW may launch its stop command while the first Python process is
    # still starting. Wait for our own child to finish clearing old markers.
    data_dir = Path(data_dir)
    base = os.environ.get('BASE')
    supervised = bool(base and Path(base).resolve() == (data_dir / 'windows-service').resolve())
    deadline = time.monotonic() + 10
    while True:
        if worker_running(data_dir):
            state = read_state(data_dir)
            if not supervised or (state.get('parent_pid') == os.getppid()
                                  and state.get('state') in ('starting', 'idle', 'running', 'stopping')):
                (data_dir / STOP_NAME).write_text(datetime.now().isoformat(timespec='seconds'), encoding='utf-8')
                return True
        if not supervised or time.monotonic() >= deadline:
            return False
        time.sleep(0.1)


def _atomic_state(data_dir, value):
    path = Path(data_dir) / STATE_NAME
    temporary = path.with_name(f'.{path.name}.{os.getpid()}.tmp')
    try:
        with temporary.open('w', encoding='utf-8') as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2)
            stream.write(chr(10))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass


def terminate_process_tree(process):
    """Only stop a child tree spawned by this worker after its grace period."""
    if process.poll() is not None:
        return
    if os.name == 'nt':
        common = {'stdout': subprocess.DEVNULL, 'stderr': subprocess.DEVNULL,
                  'creationflags': subprocess.CREATE_NO_WINDOW, 'timeout': 5, 'check': False}
        try:
            subprocess.run(['taskkill', '/PID', str(process.pid), '/T'], **common)
        except subprocess.TimeoutExpired:
            pass
        try:
            process.wait(timeout=2)
            return
        except subprocess.TimeoutExpired:
            subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'], **common)
    else:
        os.killpg(process.pid, signal.SIGTERM)
        try:
            process.wait(timeout=5)
            return
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
    process.wait(timeout=3)


class BackgroundWorker:
    def __init__(self, root=None, data_dir=None, python=None, *, now=None, monotonic=None,
                 sleep=None, popen=None, terminate_tree=None, stop_event=None,
                 hour=None, minute=None, stop_grace=STOP_GRACE_SECONDS):
        self.root = Path(root or config.BASE_DIR).resolve()
        self.data_dir = Path(data_dir or config.DATA_DIR).resolve()
        self.python = str(python or sys.executable)
        self.now = now or datetime.now
        self.monotonic = monotonic or time.monotonic
        self.sleep = sleep or time.sleep
        self.popen = popen or subprocess.Popen
        self.terminate_tree = terminate_tree or terminate_process_tree
        self.stop_event = stop_event or threading.Event()
        self.hour = config.DAILY_CRAWL_HOUR if hour is None else hour
        self.minute = config.DAILY_CRAWL_MINUTE if minute is None else minute
        if not (0 <= self.hour <= 23 and 0 <= self.minute <= 59):
            raise ValueError('Daily crawl hour/minute is outside the supported range.')
        self.stop_grace = stop_grace
        self.state = {}
        self.next_crawl = self.now()
        self.next_backup = self.now()
        self._last_heartbeat = 0

    def _stopping(self):
        return self.stop_event.is_set() or (self.data_dir / STOP_NAME).exists()

    def _save(self, state=None):
        if state:
            self.state['state'] = state
        self.state.update(updated_at=self.now().isoformat(timespec='seconds'),
                          next_crawl=self.next_crawl.isoformat(timespec='seconds'),
                          next_backup=self.next_backup.isoformat(timespec='seconds'))
        _atomic_state(self.data_dir, self.state)
        self._last_heartbeat = self.monotonic()

    def _heartbeat(self):
        if self.monotonic() - self._last_heartbeat >= HEARTBEAT_SECONDS:
            self._save()

    def _run_job(self, job):
        script = 'crawl_once.py' if job == 'crawl' else 'backup_db.py'
        command = [self.python, '-I', '-B', '-X', 'utf8', str(self.root / 'scripts' / script)]
        if job == 'backup':
            command += ['--keep', '8']
        options = {'cwd': str(self.root), 'close_fds': True}
        if os.name == 'nt':
            options['creationflags'] = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
        else:
            options['start_new_session'] = True
        self.state['current_job'] = job
        self._save('running')
        LOGGER.info('Starting %s child', job)
        child = self.popen(command, **options)
        self.state['child_pid'] = child.pid
        stop_started = None
        interrupted = False
        try:
            self._save()
            while child.poll() is None:
                if self._stopping():
                    if stop_started is None:
                        stop_started = self.monotonic()
                        self._save('stopping')
                        LOGGER.info('Stop requested; allowing current %s up to %ss to finish', job, self.stop_grace)
                    elif self.monotonic() - stop_started >= self.stop_grace:
                        LOGGER.warning('Stopping supervised %s child tree after grace period', job)
                        self.terminate_tree(child)
                        interrupted = True
                        break
                self._heartbeat()
                self.sleep(POLL_SECONDS)
            code = child.wait()
        except BaseException:
            # A state/logging error must not detach the child from its supervisor.
            if child.poll() is None:
                self.terminate_tree(child)
            raise
        finally:
            self.state.pop('child_pid', None)
            self.state.pop('current_job', None)
        self.state[f'last_{job}'] = {'finished_at': self.now().isoformat(timespec='seconds'),
                                   'exit_code': code, 'interrupted': interrupted}
        LOGGER.info('%s child finished with code=%s, interrupted=%s', job, code, interrupted)
        return code, interrupted

    def run(self, once=False):
        starting_ns = time.time_ns()
        lock = WorkerLock(self.data_dir / LOCK_NAME)
        if not lock.acquire():
            LOGGER.info('Another background worker already holds the lock')
            return 2
        try:
            previous = read_state(self.data_dir)
            self.state = {key: previous[key] for key in ('last_crawl', 'last_backup', 'last_backup_period')
                          if key in previous}
            self.state.update(version=1, mode='background-worker', root=str(self.root), pid=os.getpid(), parent_pid=os.getppid(),
                              started_at=self.now().isoformat(timespec='seconds'))
            # Only discard requests written before this start. A stop can arrive
            # while the worker is still acquiring the lock or reading its state.
            marker = self.data_dir / STOP_NAME
            if marker.is_file() and marker.stat().st_mtime_ns <= starting_ns:
                marker.unlink(missing_ok=True)
            self.next_crawl = self.now()
            period = backup_period(self.now())
            self.next_backup = (period + timedelta(days=7) if self.state.get('last_backup_period') == period.isoformat()
                                else self.now())
            self._save('starting')
            while not self._stopping():
                if self.now() >= self.next_crawl:
                    code, interrupted = self._run_job('crawl')
                    delay = timedelta(seconds=60) if code == 2 else timedelta(hours=1)
                    self.next_crawl = min(self.now() + delay, next_crawl_anchor(self.now(), self.hour, self.minute))
                    self._save('stopping' if self._stopping() else 'idle')
                    if interrupted or self._stopping():
                        break
                if self.now() >= self.next_backup:
                    period = backup_period(self.now())
                    code, interrupted = self._run_job('backup')
                    if code == 0 and not interrupted:
                        self.state['last_backup_period'] = period.isoformat()
                        self.next_backup = period + timedelta(days=7)
                    else:
                        self.next_backup = self.now() + timedelta(hours=1)
                    self._save('stopping' if self._stopping() else 'idle')
                    if interrupted or self._stopping():
                        break
                if once:
                    break
                self._heartbeat()
                self.sleep(POLL_SECONDS)
            self._save('stopped')
            return 0
        except Exception as exc:
            LOGGER.exception('Background worker failed')
            self.state['error'] = type(exc).__name__
            try:
                self._save('failed')
            except OSError:
                LOGGER.exception('Unable to persist failed worker status')
            return 1
        finally:
            lock.release()


def configure_logging(data_dir):
    log_dir = Path(data_dir) / 'logs'
    log_dir.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(log_dir / 'background_worker.log', maxBytes=2_000_000,
                                  backupCount=5, encoding='utf-8')
    handlers = [handler]
    if sys.stdout is not None:
        handlers.append(logging.StreamHandler(sys.stdout))
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s: %(message)s',
                        handlers=handlers, force=True)


def check_status(data_dir=None):
    data_dir = Path(data_dir or config.DATA_DIR)
    return {'root': str(config.BASE_DIR), 'data_dir': str(data_dir), 'python': sys.executable,
            'daily_times': [f'{config.DAILY_CRAWL_HOUR:02d}:{config.DAILY_CRAWL_MINUTE:02d}',
                            f'{(config.DAILY_CRAWL_HOUR + 12) % 24:02d}:{config.DAILY_CRAWL_MINUTE:02d}'],
            'retry_seconds': 3600, 'busy_retry_seconds': 60, 'stop_grace_seconds': STOP_GRACE_SECONDS,
            'backup': {'day': 'Sunday', 'time': '12:00', 'keep': 8},
            'worker_running': worker_running(data_dir), 'status': read_state(data_dir)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', nargs='?', choices=('run', 'stop', 'check'), default='run')
    parser.add_argument('--check', action='store_true', help='Read worker configuration/status without starting jobs')
    parser.add_argument('--once', action='store_true', help='Run startup crawl and any due backup, then exit')
    args = parser.parse_args(argv)
    if args.check and args.command != 'run':
        parser.error('--check cannot be combined with a command')
    command = 'check' if args.check else args.command
    if args.once and command != 'run':
        parser.error('--once is supported only for run')
    if command == 'check':
        print(json.dumps(check_status(), ensure_ascii=True, indent=2))
        return 0
    if command == 'stop':
        print(json.dumps({'stop_requested': request_stop(config.DATA_DIR)}))
        return 0
    configure_logging(config.DATA_DIR)
    stop_event = threading.Event()
    for signum in (signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, lambda *_: stop_event.set())
    return BackgroundWorker(stop_event=stop_event).run(once=args.once)
