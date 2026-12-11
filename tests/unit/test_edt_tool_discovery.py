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
    assert wrapper.find_tool() == selected
    validator = ValidationConverter(env, silent=True)
    assert validator._find_edt_tool() == ('edtcli', str(selected))


def test_explicit_tool_takes_priority(tmp_path):
    tool = tmp_path / 'custom cli.exe'
    tool.touch()
    assert find_edt_tool({'EDTCLI_TOOL': str(tool)}) == ('edtcli', tool)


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



def test_missing_cli_does_not_use_other_path_tools(tmp_path, monkeypatch):
    monkeypatch.setenv('PROGRAMW6432', str(tmp_path))
    monkeypatch.setenv('PATH', str(tmp_path))
    assert find_edt_tool({'V8_EDT_VERSION': '2025.2.3'}) is None


@pytest.mark.parametrize('requested,expected', [('2026.2.2', '2026.2.2.15'), ('2026.2.2.15', '2026.2.2.15'), ('2026.2.20', '2026.2.20')])
def test_discovery_matches_numeric_version_prefix(tmp_path, monkeypatch, requested, expected):
    monkeypatch.setenv('PROGRAMW6432', str(tmp_path))
    for version in ('2026.2.2.3', '2026.2.2.15', '2026.2.20'):
        tool = tmp_path / '1C/1CE/components' / f'1c-edt-{version}' / ('1cedtcli.exe' if os.name == 'nt' else '1cedtcli')
        tool.parent.mkdir(parents=True)
        tool.touch()
    result = find_edt_tool({'V8_EDT_VERSION': requested})
    assert result is not None
    assert result[1].parent.name == f'1c-edt-{expected}'
