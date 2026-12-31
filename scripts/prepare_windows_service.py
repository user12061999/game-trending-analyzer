"""Prepare a private Windows worker runtime; never install or start a service."""

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import platform
import shutil
import subprocess
import sys
import tempfile
import uuid
import xml.etree.ElementTree as ET
import zipfile

import httpx


ROOT = Path(__file__).resolve().parent.parent
SERVICE_NAME = 'GameTrendAnalyzerWorker'
PYTHON_VERSION = '3.12.10'
PYTHON_URL = f'https://api.nuget.org/v3-flatcontainer/python/{PYTHON_VERSION}/python.{PYTHON_VERSION}.nupkg'
PYTHON_SHA256 = '0eb85c2dfccccf1b17352de4c397f69194035b7d37149eacc16f1147d93de3b8'
WINSW_VERSION = '2.15.0'
WINSW_URL = f'https://github.com/winsw/winsw/releases/download/v{WINSW_VERSION}/WinSW-x64.exe'
WINSW_SHA256 = '224bc2a25e9a7897cd465fa77e1e042d8fe317e48ab45c6f8ae1f15452f8f99a'
LICENSE_URL = f'https://raw.githubusercontent.com/winsw/winsw/v{WINSW_VERSION}/LICENSE.txt'


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def paths(root=ROOT):
    root = Path(root).resolve()
    directory = root / 'data/windows-service'
    return {'root': str(root), 'service_name': SERVICE_NAME, 'wrapper': str(directory / f'{SERVICE_NAME}.exe'),
            'configuration': str(directory / f'{SERVICE_NAME}.xml'),
            'python': str(directory / 'runtime/tools/python.exe'),
            'state_path': str(root / 'data/background-worker-state.json'),
            'worker_script': str(root / 'scripts/background_worker.py')}


def configuration(plan):
    service = ET.Element('service')
    def element(tag, value=None, **attributes):
        item = ET.SubElement(service, tag, attributes)
        item.text = value
        return item
    element('id', SERVICE_NAME)
    element('name', 'Game Trend Analyzer - Background Worker')
    element('description', 'Crawl nguồn còn thiếu và sao lưu SQLite, kể cả khi chưa đăng nhập Windows.')
    element('executable', plan['python'])
    element('startarguments', f'-I -B -u -X utf8 "{plan["worker_script"]}" run')
    element('stopexecutable', plan['python'])
    element('stoparguments', f'-I -B -X utf8 "{plan["worker_script"]}" stop')
    element('workingdirectory', plan['root'])
    element('startmode', 'Automatic')
    element('delayedAutoStart')
    element('stoptimeout', '120 sec')
    element('onfailure', action='restart', delay='30 sec')
    element('resetfailure', '1 hour')
    account = element('serviceaccount')
    ET.SubElement(account, 'domain').text = 'NT AUTHORITY'
    ET.SubElement(account, 'user').text = 'LocalService'
    element('logpath', str(Path(plan['root']) / 'data/logs/windows-service'))
    log = element('log', mode='roll-by-size')
    ET.SubElement(log, 'sizeThreshold').text = '10240'
    ET.SubElement(log, 'keepFiles').text = '5'
    ET.indent(service, space='  ')
    return ET.tostring(service, encoding='unicode', xml_declaration=True) + chr(10)


def _pip(executable, *args, timeout=60):
    return subprocess.run([str(executable), '-I', '-B', '-X', 'utf8', '-m', 'pip', '--isolated',
                           '--disable-pip-version-check', '--no-input', *args],
                          creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
                          capture_output=True, encoding='utf-8', errors='replace', timeout=timeout)


def install_dependencies(executable, requirements):
    # Only call pip bundled with the freshly extracted Python. The target is
    # explicit even when pip is configured to install to a user profile.
    packages = Path(executable).parent / 'Lib/site-packages'
    result = _pip(executable, 'install', '--target', str(packages), '--ignore-installed',
                  '--only-binary=:all:', '--no-compile', '-r', str(requirements), timeout=900)
    if result.returncode:
        raise ValueError('Không cài được thư viện riêng. ' + result.stderr[-800:])


def probe_runtime(executable, requirements):
    code = """
import importlib.metadata as metadata
import json,site,sqlite3,ssl,sys
from pathlib import Path
import apscheduler,bs4,fastapi,google_play_scraper,httpx,jinja2,multipart,openpyxl,pandas,pydantic,reportlab,uvicorn
prefix = Path(sys.executable).resolve().parent
if site.ENABLE_USER_SITE or any(not Path(p).resolve().is_relative_to(prefix) for p in sys.path):
    raise ValueError('Python path outside service runtime')
packages = {}
for line in Path(sys.argv[1]).read_text(encoding='utf-8').splitlines():
    line = line.partition('#')[0].strip()
    if line:
        name, expected = line.split('==')
        packages[name] = metadata.version(name)
        if packages[name] != expected:
            raise ValueError(f'{name}: expected {expected}, found {packages[name]}')
print(json.dumps({'version':sys.version.split()[0], 'executable':sys.executable,
                  'base_executable':sys._base_executable,
                  'packages':packages}))
"""
    result = subprocess.run([str(executable), '-I', '-B', '-X', 'utf8', '-c', code, str(requirements)], capture_output=True,
                            encoding='utf-8', timeout=60,
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if result.returncode:
        raise ValueError('Runtime chưa tải đủ thư viện; chạy lại --prepare. ' + result.stderr[-600:])
    data = json.loads(result.stdout)
    if data['version'] != PYTHON_VERSION or Path(data['base_executable']).resolve() != Path(executable).resolve():
        raise ValueError('Runtime phải độc lập với Python Microsoft Store/môi trường người dùng.')
    check = _pip(executable, 'check')
    if check.returncode:
        raise ValueError('Thư viện phụ thuộc chưa đầy đủ. ' + (check.stdout + check.stderr)[-800:])
    return data


def plan_status(root=ROOT, probe=True):
    plan = paths(root)
    directory = Path(plan['wrapper']).parent
    issues = []
    requirements = Path(plan['root']) / 'requirements.txt'
    try:
        receipt = json.loads((directory / 'bundle.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        receipt = {}
    if not isinstance(receipt, dict):
        receipt = {}
    if not Path(plan['worker_script']).is_file():
        issues.append('Chưa có script chạy nền.')
    if not Path(plan['wrapper']).is_file() or digest(plan['wrapper']) != WINSW_SHA256:
        issues.append('Chưa có WinSW đúng phiên bản và checksum.')
    expected = configuration(plan)
    try:
        if Path(plan['configuration']).read_text(encoding='utf-8') != expected:
            issues.append('Cấu hình service chưa khớp thư mục dự án hiện tại.')
    except OSError:
        issues.append('Chưa có cấu hình service.')
    if not Path(plan['python']).is_file():
        issues.append('Chưa có Python riêng cho service.')
    plan['requirements_sha256'] = digest(requirements) if requirements.is_file() else None
    if not plan['requirements_sha256'] or receipt.get('requirements_sha256') != plan['requirements_sha256']:
        issues.append('Thư viện runtime chưa được kiểm tra với requirements.txt hiện tại.')
    runtime = None
    if probe and Path(plan['python']).is_file():
        try:
            runtime = probe_runtime(plan['python'], requirements)
        except (ValueError, OSError, subprocess.SubprocessError) as exc:
            issues.append(str(exc))
    plan.update(ready=not issues, issues=issues, runtime=runtime,
                account='NT AUTHORITY\\LocalService', requires_administrator_to_install=True,
                python_version=PYTHON_VERSION, winsw_version=WINSW_VERSION)
    return plan


def download(url, target, expected_sha256, client):
    target = Path(target)
    if target.is_file() and digest(target) == expected_sha256:
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + '.download')
    try:
        size = 0
        with client.stream('GET', url) as response:
            response.raise_for_status()
            with temporary.open('wb') as stream:
                for chunk in response.iter_bytes():
                    size += len(chunk)
                    if size > 100 * 1024 * 1024:
                        raise ValueError('Gói runtime vượt giới hạn tải 100 MB.')
                    stream.write(chunk)
        if digest(temporary) != expected_sha256:
            raise ValueError('Checksum gói runtime không khớp; dừng chuẩn bị service.')
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    return target


def extract_python(package, destination):
    """Extract only the trusted tools tree after verifying every archive path."""
    destination = Path(destination).resolve()
    with zipfile.ZipFile(package) as archive:
        members = []
        total = 0
        for item in archive.infolist():
            name = PurePosixPath(item.filename)
            if name.is_absolute() or '..' in name.parts or '\\' in item.filename:
                raise ValueError('Gói runtime chứa đường dẫn không hợp lệ.')
            if not name.parts or name.parts[0] != 'tools':
                continue
            target = destination.joinpath(*name.parts).resolve()
            if not target.is_relative_to(destination) or (item.external_attr >> 16) & 0o170000 == 0o120000:
                raise ValueError('Gói runtime chứa liên kết hoặc đường dẫn ngoài thư mục đích.')
            total += item.file_size
            if total > 250 * 1024 * 1024:
                raise ValueError('Gói runtime giải nén vượt giới hạn 250 MB.')
            members.append((item, target))
        if not any(str(target).endswith('python.exe') for _, target in members):
            raise ValueError('Gói runtime thiếu python.exe.')
        for item, target in members:
            if item.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(archive.read(item))


def provision_runtime(directory, package, requirements):
    runtime = directory / 'runtime'
    if runtime.is_symlink() or runtime.resolve() != runtime or (runtime.exists() and not runtime.is_dir()):
        raise ValueError('Đường dẫn runtime không hợp lệ.')
    with tempfile.TemporaryDirectory(dir=directory, prefix='prepare-') as temporary:
        staging = Path(temporary) / 'runtime'
        extract_python(package, staging)
        executable = staging / 'tools/python.exe'
        install_dependencies(executable, requirements)
        probe_runtime(executable, requirements)
        # Preserve the previous installation until the replacement has passed
        # both the staging checks and a check at its final path.
        previous = directory / f'runtime.previous-{uuid.uuid4().hex}'
        if runtime.exists():
            runtime.rename(previous)
        try:
            staging.rename(runtime)
            result = probe_runtime(runtime / 'tools/python.exe', requirements)
        except BaseException:
            if not staging.exists() and runtime.exists():
                runtime.rename(staging)
            if previous.exists():
                previous.rename(runtime)
            raise
        if previous.exists():
            if previous.resolve().parent != directory or previous.is_symlink():
                raise ValueError('Đường dẫn runtime cũ không hợp lệ.')
            shutil.rmtree(previous)
        return result


def prepare(root=ROOT):
    if sys.platform != 'win32' or platform.machine().lower() not in ('amd64', 'x86_64'):
        raise ValueError('Bộ chuẩn bị này dành cho Windows x64.')
    sc = Path(os.environ['SystemRoot']) / 'System32/sc.exe'
    status = subprocess.run([str(sc), 'query', SERVICE_NAME], capture_output=True,
                            creationflags=subprocess.CREATE_NO_WINDOW, timeout=15)
    if status.returncode == 0:
        raise ValueError('Service đã được đăng ký. Gỡ service bằng manage_windows_service.ps1 trước khi cập nhật runtime.')
    if status.returncode != 1060:
        raise ValueError('Chưa xác nhận được trạng thái Service Control Manager; không sửa runtime.')
    plan = paths(root)
    directory = Path(plan['wrapper']).parent
    directory.mkdir(parents=True, exist_ok=True)
    with httpx.Client(timeout=90, follow_redirects=True) as client:
        package = download(PYTHON_URL, directory / 'downloads' / f'python.{PYTHON_VERSION}.nupkg', PYTHON_SHA256, client)
        download(WINSW_URL, plan['wrapper'], WINSW_SHA256, client)
        license_file = directory / 'WinSW-LICENSE.txt'
        if not license_file.is_file():
            license_response = client.get(LICENSE_URL)
            license_response.raise_for_status()
            license_file.write_text(license_response.text, encoding='utf-8')
    requirements = Path(plan['root']) / 'requirements.txt'
    runtime_info = provision_runtime(directory, package, requirements)
    Path(plan['configuration']).write_text(configuration(plan), encoding='utf-8')
    (Path(plan['root']) / 'data/logs/windows-service').mkdir(parents=True, exist_ok=True)
    receipt = {'python_source': PYTHON_URL, 'python_archive_sha256': PYTHON_SHA256,
               'winsw_source': WINSW_URL, 'winsw_sha256': WINSW_SHA256,
               'requirements_sha256': digest(requirements), 'runtime': runtime_info}
    (directory / 'bundle.json').write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding='utf-8')
    plan = plan_status(root)
    if not plan['ready']:
        raise ValueError('; '.join(plan['issues']))
    (directory / 'plan.json').write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding='utf-8')
    return plan


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--prepare', action='store_true', help='Download/verify the private runtime and prepare service files')
    group.add_argument('--check', action='store_true', help='Read-only bundle/runtime status (default)')
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    try:
        result = prepare() if args.prepare else plan_status()
    except (OSError, ValueError, httpx.HTTPError, subprocess.SubprocessError, zipfile.BadZipFile) as exc:
        print(json.dumps({'ready': False, 'error': str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result['ready'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
