import os
from pathlib import Path

import pytest

from src.converters.base.tools import EdtToolWrapper, find_edt_tool
from src.converters.base.converter import Logger
from src.converters.base.converter import ToolNotFoundError
from src.converters.validation.converter import ValidationConverter


@pytest.mark.parametrize('version,expected', [('2025.2.3', '2025.2.3'), ('', '2025.2.30')])
def test_discovery_agrees_across_wrapper_and_validator(tmp_path, monkeypatch, version, expected):
    monkeypatch.setenv('PROGRAMW6432', str(tmp_path))
    monkeypatch.setenv('PATH', '')
    for installed in ('2025.2.3', '2025.2.30'):
        tool = tmp_path / '1C/1CE/components' / f'1c-edt-{installed}' / ('1cedtcli.exe' if os.name == 'nt' else '1cedtcli')
        tool.parent.mkdir(parents=True)
        tool.touch()
    env = {'V8_EDT_VERSION': version}
    selected = tmp_path / '1C/1CE/components' / f'1c-edt-{expected}' / ('1cedtcli.exe' if os.name == 'nt' else '1cedtcli')
    assert find_edt_tool(env) == ('edtcli', selected)
    wrapper = EdtToolWrapper(env, Logger(silent=True))
    assert wrapper.is_available()
    assert wrapper.tool_path == selected
    assert wrapper.use_edtcli
    assert wrapper.find_tool() == selected
    validator = ValidationConverter(env, silent=True)
    assert validator._find_edt_tool() == ('edtcli', str(selected))


def test_explicit_tool_takes_priority(tmp_path):
    tool = tmp_path / 'custom cli.exe'
    tool.touch()
    assert find_edt_tool({'EDTCLI_TOOL': str(tool)}) == ('edtcli', tool)


def test_ring_search_requires_path_and_version(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('PROGRAMW6432', str(tmp_path))
    monkeypatch.setenv('PATH', '')
    tool = tmp_path / ('ring.bat' if os.name == 'nt' else 'ring')
    tool.touch()
    tool.chmod(0o755)
    assert find_edt_tool({'V8_EDT_VERSION': '2025.2.3'}) is None
    monkeypatch.setenv('PATH', str(tmp_path))
    assert find_edt_tool({'V8_EDT_VERSION': '2025.2.3'}) == ('ring', tool)
    with pytest.raises(ToolNotFoundError, match='V8_EDT_VERSION'):
        find_edt_tool({})


def test_legacy_location_and_invalid_explicit_path(tmp_path, monkeypatch):
    monkeypatch.setenv('PROGRAMW6432', str(tmp_path))
    monkeypatch.setenv('PATH', '')
    tool = tmp_path / '1cv8/2025.2.3' / ('1cedtcli.exe' if os.name == 'nt' else '1cedtcli')
    tool.parent.mkdir(parents=True)
    tool.touch()
    assert find_edt_tool({
        'EDTCLI_TOOL': str(tmp_path / 'missing'),
        'V8_EDT_VERSION': '2025.2.3',
    }) == ('edtcli', tool)



def test_ring_import_and_validation_use_same_version(tmp_path, monkeypatch):
    import sys
    from types import SimpleNamespace
    tool = tmp_path / ('ring.bat' if os.name == 'nt' else 'ring')
    tool.touch()
    commands = []
    def run(cmd, **kwargs):
        commands.append(cmd)
        if 'import' in cmd:
            project = Path(cmd[cmd.index('--project') + 1])
            project.mkdir()
            (project / '.project').touch()
        else:
            Path(cmd[cmd.index('--file') + 1]).touch()
        return SimpleNamespace(returncode=0, stdout='', stderr='')
    monkeypatch.setattr(sys.modules[EdtToolWrapper.__module__], 'run_tool', run)
    monkeypatch.setattr(sys.modules[ValidationConverter.__module__], 'run_tool', run)
    env = {'V8_EDT_VERSION': '2025.2.3', 'V8_SRC_PATH': str(tmp_path / 'source'),
           'V8_DST_PATH': str(tmp_path / 'report.tsv')}
    wrapper = EdtToolWrapper(env, Logger(silent=True))
    wrapper.tool_path = tool
    wrapper.use_ring = True
    assert wrapper.import_configuration_files_to_edt_project(tmp_path / 'xml', tmp_path / 'project', tmp_path / 'workspace') == 0
    validator = ValidationConverter(env, silent=True)
    validator.temp_dir = tmp_path
    monkeypatch.setattr(validator, '_find_edt_tool', lambda: ('ring', str(tool)))
    monkeypatch.setattr(validator, '_validate_edt_structure', lambda path: None)
    assert validator._do_convert() == 0
    assert len(commands) == 2
    assert all(command[1] == 'edt@2025.2.3' for command in commands)
