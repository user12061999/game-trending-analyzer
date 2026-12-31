"""Exercise the worker CLI, OS lock and real SQLite backup entirely offline."""

from contextlib import closing
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import time


ROOT = Path(__file__).resolve().parents[1]


def test_worker_process_backs_up_isolated_crawl_and_stops_cleanly(tmp_path):
    checkout = tmp_path / 'kiểm tra worker'
    for name in ('app/__init__.py', 'app/config.py', 'app/services/__init__.py',
                 'app/services/background_worker.py', 'scripts/background_worker.py', 'scripts/backup_db.py'):
        target = checkout / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, target)

    # Only the fake crawl creates data. Its row must reach the real backup unchanged.
    (checkout / 'scripts/crawl_once.py').write_text('''
import sqlite3
import sys
from pathlib import Path

with sqlite3.connect(Path(__file__).resolve().parents[1] / 'data/game_trends.db') as db:
    db.execute('CREATE TABLE IF NOT EXISTS sample(title TEXT, isolated INTEGER, utf8 INTEGER)')
    db.execute('INSERT INTO sample VALUES (?, ?, ?)', ('Trò chơi', sys.flags.isolated, sys.flags.utf8_mode))
''', encoding='utf-8')

    python = os.environ.get('GTA_TEST_WORKER_PYTHON', sys.executable)
    cli = [str(Path(python).absolute()), '-I', '-B', '-X', 'utf8', str(checkout / 'scripts/background_worker.py')]
    # Keep both daily anchors away from the startup crawl, even on scheduled CI runs.
    env = dict(os.environ, DAILY_CRAWL_HOUR=str((datetime.now().hour + 2) % 24), DAILY_CRAWL_MINUTE='0')
    redirector = os.name == 'nt' and (Path(cli[0]).parents[1] / 'pyvenv.cfg').exists()
    if not redirector:
        env['BASE'] = str(checkout / 'data/windows-service')

    def invoke(*args, expected=0):
        result = subprocess.run([*cli, *args], cwd=checkout, env=env, capture_output=True,
                                encoding='utf-8', timeout=15)
        assert result.returncode == expected, (result.stdout, result.stderr)
        return result.stdout

    log = tmp_path / 'worker.log'
    with log.open('wb') as output:
        worker = subprocess.Popen([*cli, 'run'], cwd=checkout, env=env, stdout=output, stderr=subprocess.STDOUT)
        try:
            deadline = time.monotonic() + 30
            while True:
                assert worker.poll() is None, log.read_text(encoding='utf-8')
                check = json.loads(invoke('check'))
                state = check['status']
                if 'last_backup' in state and state['state'] == 'idle':
                    break
                assert time.monotonic() < deadline, (state, log.read_text(encoding='utf-8'))
                time.sleep(0.2)

            # A Windows venv can launch Python through a separate redirector process.
            assert check['worker_running'] and state['pid'] > 0
            if not redirector:
                assert state['pid'] == worker.pid
                assert state['parent_pid'] == os.getpid()
            assert Path(state['root']) == checkout.resolve()
            assert state['updated_at'] >= state['started_at']
            assert state['last_crawl']['exit_code'] == state['last_backup']['exit_code'] == 0
            invoke('run', '--once', expected=2)
            assert json.loads(invoke('check'))['status']['pid'] == state['pid']
        finally:
            if worker.poll() is None:
                try:
                    assert json.loads(invoke('stop'))['stop_requested']
                    worker.wait(timeout=15)
                finally:
                    if worker.poll() is None:
                        worker.kill()
                        worker.wait(timeout=5)

    assert worker.returncode == 0, log.read_text(encoding='utf-8')
    stopped = json.loads(invoke('check'))
    assert not stopped['worker_running'] and stopped['status']['state'] == 'stopped'
    backup, = (checkout / 'data/backups').glob('game_trends_*.db')
    with closing(sqlite3.connect(backup.as_uri() + '?mode=ro', uri=True)) as db:
        assert db.execute('PRAGMA integrity_check').fetchall() == [('ok',)]
        assert db.execute('SELECT * FROM sample').fetchall() == [('Trò chơi', 1, 1)]
