"""Exercise real service plans and rollback in a checkout with a fake Windows host."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest
from scripts import prepare_windows_service as prepare


pytestmark = pytest.mark.skipif(sys.platform != 'win32', reason='Windows service and task cmdlets required')
SOURCE = Path(__file__).resolve().parents[1] / 'scripts/manage_windows_service.ps1'


def _mock_host(script, overrides=''):
    # Shadow all Windows operations in the copy. No command, including
    # -Install and -Uninstall, can change real tasks, rights or services.
    host = r'''
function Test-Administrator { return $false }
function Get-ServiceRecord { return $null }
function Get-ScheduledTask { return $null }
function Invoke-Wrapper { throw 'Unexpected wrapper command' }
function Invoke-ServiceControl { throw 'Unexpected service command' }
function Get-ServiceSid { return [Security.Principal.SecurityIdentifier]::new('S-1-5-80-1-2-3-4-5') }
function Get-Acl { throw 'Unexpected ACL read' }
function Set-Acl { throw 'Unexpected ACL change' }
function Disable-ScheduledTask { throw 'Unexpected task change' }
function Enable-ScheduledTask { throw 'Unexpected task change' }
function Register-ScheduledTask { throw 'Unexpected task registration' }
function Export-ScheduledTask { throw 'Unexpected task export' }
'''
    source = SOURCE.read_text(encoding='utf-8')
    marker = '$plan = $null'
    assert source.count(marker) == 1
    script.write_text(source.replace(marker, host + overrides + '\n' + marker), encoding='utf-8')


def _powershell(script, *arguments):
    executable = shutil.which('pwsh') or shutil.which('powershell')
    assert executable
    # Python may be running under PowerShell 7. Let Windows PowerShell 5
    # choose its own bundled modules instead of loading incompatible ones.
    environment = os.environ.copy()
    if Path(executable).stem.lower() == 'powershell':
        environment.pop('PSMODULEPATH', None)
    return subprocess.run([executable, '-NoLogo', '-NoProfile', '-NonInteractive', '-ExecutionPolicy',
                           'Bypass', '-File', str(script), *arguments], capture_output=True,
                          encoding='utf-8-sig', timeout=40, env=environment)


@pytest.fixture()
def prepared_service(tmp_path, monkeypatch):
    root = tmp_path / 'service checkout with spaces'
    scripts = root / 'scripts'
    bundle = root / 'data/windows-service'
    scripts.mkdir(parents=True)
    bundle.mkdir(parents=True)
    script = scripts / SOURCE.name
    _mock_host(script)
    worker = scripts / 'background_worker.py'
    worker.write_text('# test fixture only\n', encoding='utf-8')
    fields = prepare.paths(root)
    wrapper = Path(fields['wrapper'])
    python = Path(fields['python'])
    python.parent.mkdir(parents=True)
    wrapper.write_bytes(b'not-an-executable')
    python.write_bytes(b'not-an-executable')
    monkeypatch.setattr(prepare, 'WINSW_SHA256', prepare.digest(wrapper))
    requirements = root / 'requirements.txt'
    requirements.write_bytes(b'example==1.0\n')
    receipt = {'requirements_sha256': prepare.digest(requirements)}
    (bundle / 'bundle.json').write_text(json.dumps(receipt), encoding='utf-8')
    Path(fields['configuration']).write_text(prepare.configuration(fields), encoding='utf-8')
    plan = prepare.plan_status(root, probe=False)
    assert plan['ready'], plan['issues']
    plan_path = bundle / 'plan.json'
    plan_path.write_text(json.dumps(plan), encoding='utf-8')
    return root, script, plan, plan_path


def _fingerprints(root):
    return {str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in root.rglob('*') if path.is_file()}


def test_default_preview_is_read_only_and_describes_legacy_task_migration(prepared_service):
    root, script, _, _ = prepared_service
    before = _fingerprints(root)
    result = _powershell(script)
    assert result.returncode == 0, result.stderr
    preview = json.loads(result.stdout)
    assert preview['mode'] == 'Preview'
    assert preview['runtime_ready'] is True and preview['problems'] == []
    assert preview['service_name'] == 'GameTrendAnalyzerWorker'
    assert isinstance(preview['admin_available'], bool)
    assert {task['name'] for task in preview['legacy_tasks']} == {
        'GameTrendAnalyzer - Daily Crawl', 'GameTrendAnalyzer - Weekly DB Backup'}
    assert _fingerprints(root) == before
    assert not (root / 'data/windows-service/task-backup.json').exists()


@pytest.mark.parametrize('change,expected', [
    ('not_ready', 'not marked ready'),
    ('wrong_root', 'root does not match'),
    ('outside_python', 'private bundle'),
    ('wrong_account', 'LocalService account'),
    ('wrong_domain', 'LocalService account'),
    ('stale_requirements', 'requirements.txt'),
    ('wrong_arguments', 'start/stop arguments'),
    ('override_arguments', 'start/stop arguments'),
])
def test_invalid_prepared_plan_blocks_install_without_creating_recovery_state(prepared_service, change, expected):
    root, script, plan, plan_path = prepared_service
    if change == 'not_ready':
        plan['ready'] = False
    elif change == 'wrong_root':
        plan['root'] = str(root / 'different-checkout')
    elif change == 'outside_python':
        plan['python'] = str(root / 'outside/python.exe')
    elif change == 'stale_requirements':
        (root / 'requirements.txt').write_bytes(b'example==2.0\n')
    else:
        configuration = Path(plan['configuration'])
        text = configuration.read_text(encoding='utf-8')
        replacements = {
            'wrong_account': ('LocalService', 'LocalSystem'),
            'wrong_domain': ('NT AUTHORITY', 'local'),
            'wrong_arguments': (' run</startarguments>', ' unexpected</startarguments>'),
            'override_arguments': ('</service>', '<argument>--once</argument></service>'),
        }
        text = text.replace(*replacements[change])
        configuration.write_text(text, encoding='utf-8')
    plan_path.write_text(json.dumps(plan), encoding='utf-8')
    before = _fingerprints(root)
    preview_result = _powershell(script, '-Preview')
    assert preview_result.returncode == 0, preview_result.stderr
    preview = json.loads(preview_result.stdout)
    assert preview['runtime_ready'] is False
    assert expected in ' '.join(preview['problems'])
    install_result = _powershell(script, '-Install')
    assert install_result.returncode != 0
    assert 'preparation is incomplete' in install_result.stderr
    assert _fingerprints(root) == before


def test_status_handles_missing_plan_without_writing(tmp_path):
    scripts = tmp_path / 'scripts'
    scripts.mkdir()
    script = scripts / SOURCE.name
    _mock_host(script)
    before = _fingerprints(tmp_path)
    result = _powershell(script, '-Status')
    assert result.returncode == 0, result.stderr
    status = json.loads(result.stdout)
    assert status['mode'] == 'Status' and status['runtime_ready'] is False
    assert 'plan is missing' in ' '.join(status['problems'])
    assert _fingerprints(tmp_path) == before


def test_wrong_wrapper_checksum_rejected_before_creating_state(prepared_service):
    root, script, _, _ = prepared_service
    before = _fingerprints(root)
    result = _powershell(script, '-Install')
    assert result.returncode != 0 and 'checksum mismatch' in result.stderr
    assert _fingerprints(root) == before


def _migration_host(script, scenario='normal'):
    _mock_host(script, "$scenario = '" + scenario + "'\n" + r'''
$WrapperSha256 = (Get-FileHash -LiteralPath $WrapperPath -Algorithm SHA256).Hash
$script:record = $null
$script:enabled = @{$TaskNames[0] = $true; $TaskNames[1] = $true}
function Test-Administrator { return $true }
function Write-Event([string]$eventName) { Add-Content -LiteralPath (Join-Path $Root 'events.txt') -Value $eventName }
function Get-ServiceRecord { return $script:record }
function New-Record([string]$state) {
    $script:record = [pscustomobject]@{ PathName = $WrapperPath; StartName = 'NT AUTHORITY\LocalService';
        State = $state; ProcessId = 40 }
}
if ($Uninstall -and $scenario -ne 'already_deleted') {
    New-Record 'Running'
    $script:enabled[$TaskNames[0]] = $false
    $script:enabled[$TaskNames[1]] = $false
}
function Invoke-Wrapper($Plan, $Command) {
    Write-Event $Command
    if ($Command -eq 'install') {
        New-Record 'Stopped'
        if ($scenario -eq 'account') { $script:record.StartName = 'LocalSystem' }
    } elseif ($Command -eq 'start') {
        New-Record 'Running'
        $timestamp = (Get-Date).ToString('s')
        Write-JsonFile $Plan.state_path @{ mode = 'background-worker'; state = 'running'; root = $Root;
            pid = 41; started_at = $timestamp; updated_at = $timestamp }
    } else { throw 'Unexpected wrapper command' }
}
function Get-CimInstance {
    Write-Event 'heartbeat'
    return [pscustomobject]@{ ParentProcessId = 40; ExecutablePath = $plan.python; CommandLine = $plan.worker_script }
}
function Invoke-ServiceControl($Action) {
    Write-Event $Action
    if ($Action -eq 'stop') { $script:record.State = 'Stopped' }
    if ($Action -eq 'delete') { $script:record = $null }
}
function Get-Acl { return [Security.AccessControl.DirectorySecurity]::new() }
function Set-Acl($LiteralPath, $AclObject) {
    if ($LiteralPath -eq $ServiceDirectory) {
        $rules = @($AclObject.GetAccessRules($true, $false, [Security.Principal.SecurityIdentifier]))
        if (-not $rules.Count) { Write-Event 'restore_acl'; return }
        if ($rules[0].AccessControlType -ne 'Deny' -or -not $rules[0].FileSystemRights.HasFlag([Security.AccessControl.FileSystemRights]::Write)) {
            throw 'Service can write to bundle'
        }
        Write-Event 'protect_bundle'
    }
}
function Get-ScheduledTask($TaskName) { return @{ Settings = @{ Enabled = $script:enabled[$TaskName] } } }
function Export-ScheduledTask { return '<Task><Settings><Enabled>true</Enabled></Settings></Task>' }
function Disable-ScheduledTask($TaskName) {
    Write-Event ('disable:' + $TaskName)
    if ($scenario -eq 'partial' -and $TaskName -eq $TaskNames[1]) { throw 'Simulated failure' }
    $script:enabled[$TaskName] = $false
}
function Enable-ScheduledTask($TaskName) {
    Write-Event ('enable:' + $TaskName)
    if ($scenario -eq 'restore_failure' -and $TaskName -eq $TaskNames[0]) { throw 'Cannot restore first task' }
    $script:enabled[$TaskName] = $true
}
''')


def test_wrong_scm_account_never_starts_service_or_disables_tasks(prepared_service):
    root, script, _, _ = prepared_service
    _migration_host(script, 'account')
    result = _powershell(script, '-Install')
    assert result.returncode != 0 and 'LocalService account' in result.stderr, result.stderr
    assert (root / 'events.txt').read_text().splitlines() == ['install', 'delete']


def test_partial_task_migration_rolls_back_only_after_heartbeat(prepared_service):
    root, script, _, plan_path = prepared_service
    _migration_host(script, 'partial')
    result = _powershell(script, '-Install', '-WaitSeconds', '5')
    assert result.returncode != 0 and 'Simulated failure' in result.stderr, result.stderr
    events = (root / 'events.txt').read_text().splitlines()
    assert events == ['install', 'sidtype', 'protect_bundle', 'start', 'heartbeat',
                      'disable:GameTrendAnalyzer - Daily Crawl', 'disable:GameTrendAnalyzer - Weekly DB Backup',
                      'stop', 'delete', 'enable:GameTrendAnalyzer - Daily Crawl', 'restore_acl']
    state = json.loads(plan_path.with_name('task-backup.json').read_text(encoding='utf-8'))
    assert not state['installed'] and not state['tasks_touched'] and state['removed_at']


def test_uninstall_recovers_with_missing_plan_and_allows_retry_after_task_error(prepared_service):
    root, script, _, plan_path = prepared_service
    _migration_host(script)
    install = _powershell(script, '-Install', '-WaitSeconds', '5')
    assert install.returncode == 0, install.stderr
    plan_path.unlink()
    _migration_host(script, 'restore_failure')
    remove = _powershell(script, '-Uninstall')
    assert remove.returncode != 0
    events = (root / 'events.txt').read_text().splitlines()
    assert events[-5:] == ['stop', 'delete', 'enable:GameTrendAnalyzer - Daily Crawl',
                           'enable:GameTrendAnalyzer - Weekly DB Backup', 'restore_acl']
    backup = plan_path.with_name('task-backup.json')
    assert 'removed_at' not in json.loads(backup.read_text(encoding='utf-8'))
    _migration_host(script, 'already_deleted')
    retry = _powershell(script, '-Uninstall')
    assert retry.returncode == 0, retry.stderr
    assert json.loads(backup.read_text(encoding='utf-8'))['removed_at']
