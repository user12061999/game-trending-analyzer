"""Check that provisioning is confined to staging even on an interrupted upgrade."""

from pathlib import Path
import subprocess
import zipfile

import pytest

from scripts import prepare_windows_service as service


@pytest.mark.parametrize('failure', ['pip', 'staging', 'relocation', None])
def test_private_runtime_is_staged_and_rollback_preserves_previous_install(tmp_path, monkeypatch, failure):
    bundle = tmp_path.resolve() / 'service files'
    live = bundle / 'runtime/tools/python.exe'
    live.parent.mkdir(parents=True)
    live.write_bytes(b'old')
    package = tmp_path / 'python.nupkg'
    with zipfile.ZipFile(package, 'w') as archive:
        archive.writestr('tools/python.exe', b'new')
    requirements = tmp_path / 'requirements.txt'
    requirements.write_text('pydantic==2.10.4', encoding='utf-8')

    def simulate_pip(command, **kwargs):
        exe = Path(command[0])
        assert exe.is_relative_to(bundle) and exe != live and exe.read_bytes() == b'new'
        assert live.read_bytes() == b'old'
        assert '-I' in command[:command.index('-m')] and '--python' not in command
        assert {'--isolated', '--ignore-installed', '--only-binary=:all:'} <= set(command)
        target = Path(command[command.index('--target') + 1])
        assert target == exe.parent / 'Lib/site-packages'
        target.mkdir(parents=True)
        (target / 'dependency').write_bytes(b'private')
        return subprocess.CompletedProcess(command, int(failure == 'pip'), stderr='pip failure')

    def probe(executable, requirements_path):
        assert requirements_path == requirements
        assert (executable.parent / 'Lib/site-packages/dependency').read_bytes() == b'private'
        if failure == ('relocation' if executable == live else 'staging'):
            raise ValueError('probe failure')
        return {'executable': str(executable)}

    monkeypatch.setattr(service.subprocess, 'run', simulate_pip)
    monkeypatch.setattr(service, 'probe_runtime', probe)
    if failure:
        with pytest.raises(ValueError, match='failure'):
            service.provision_runtime(bundle, package, requirements)
        assert live.read_bytes() == b'old'
    else:
        assert service.provision_runtime(bundle, package, requirements) == {'executable': str(live)}
        assert live.read_bytes() == b'new'
    assert list(bundle.iterdir()) == [bundle / 'runtime']


def test_archive_rejected_before_extracting_any_files(tmp_path):
    package = tmp_path / 'python.nupkg'
    with zipfile.ZipFile(package, 'w') as archive:
        archive.writestr('tools/python.exe', b'python')
        archive.writestr('tools/../../unexpected', b'outside')
    with pytest.raises(ValueError):
        service.extract_python(package, tmp_path / 'runtime')
    assert list(tmp_path.iterdir()) == [package]
