"""Проверки допуска серверных интеграций без обращения к серверу."""
import runpy
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def server_settings(monkeypatch):
    monkeypatch.delenv('CONVERT_KIT_ALLOW_SERVER_WRITE', raising=False)
    monkeypatch.delenv('CONVERT_KIT_SERVER_TEST_ENV', raising=False)
    return runpy.run_path(str(ROOT / 'tests/integration/test_p2_conversion.py'))['_server_test_settings']


def test_server_write_disabled_by_default(server_settings):
    with pytest.raises(pytest.skip.Exception):
        server_settings()


def test_server_write_requires_separate_settings(server_settings, monkeypatch):
    monkeypatch.setenv('CONVERT_KIT_ALLOW_SERVER_WRITE', '1')
    with pytest.raises(pytest.fail.Exception, match='CONVERT_KIT_SERVER_TEST_ENV'):
        server_settings()


def test_server_write_rejects_projects_settings(server_settings, monkeypatch):
    monkeypatch.setenv('CONVERT_KIT_ALLOW_SERVER_WRITE', '1')
    monkeypatch.setenv('CONVERT_KIT_SERVER_TEST_ENV', str(ROOT / 'projects/README.md'))
    with pytest.raises(pytest.fail.Exception, match='projects/'):
        server_settings()


@pytest.mark.parametrize('reference', ['', '/tmp/database', 'Srvr=test;Ref=dedicated;'])
def test_server_write_uses_only_explicit_settings(server_settings, monkeypatch, tmp_path, reference):
    config = tmp_path / 'server.env'
    config.write_text(f'V8_DST_PATH={reference}\nV8_IB_SERVER=test-db\nV8_IB_NAME=dedicated\n', encoding='utf-8')
    monkeypatch.setenv('CONVERT_KIT_ALLOW_SERVER_WRITE', '1')
    monkeypatch.setenv('CONVERT_KIT_SERVER_TEST_ENV', str(config))
    if reference.startswith('Srvr='):
        path, values = server_settings()
        assert path == config
        assert values['V8_DST_PATH'] == reference
    else:
        with pytest.raises(pytest.fail.Exception, match='V8_DST_PATH'):
            server_settings()


def test_server_write_requires_explicit_database_binding(server_settings, monkeypatch, tmp_path):
    config = tmp_path / 'server.env'
    config.write_text('V8_DST_PATH=Srvr=test;Ref=dedicated;\n', encoding='utf-8')
    monkeypatch.setenv('CONVERT_KIT_ALLOW_SERVER_WRITE', '1')
    monkeypatch.setenv('CONVERT_KIT_SERVER_TEST_ENV', str(config))
    with pytest.raises(pytest.fail.Exception, match='V8_IB_SERVER'):
        server_settings()


def test_server_tools_do_not_inherit_connection(monkeypatch):
    module = runpy.run_path(str(ROOT / 'tests/integration/test_p2_conversion.py'))
    helper = module['_server_test_tool_values']
    values = {'V8_TOOL': 'designer', 'IBCMD_TOOL': 'ibcmd', 'EDTCLI_TOOL': 'edt',
              'V8_VERSION': '8.5', 'V8_EDT_VERSION': '2026.2.2',
              'V8_IB_SERVER': 'other-server', 'V8_IB_NAME': 'other-db',
              'V8_DB_SRV_DBMS': 'other-dbms', 'V8_DB_SRV_USR': 'other-user',
              'V8_DB_SRV_PWD': 'other-password', 'V8_IB_PWD': 'other-password'}
    monkeypatch.setitem(helper.__globals__, 'load_env_file', lambda *args, **kwargs: values)
    selected = helper()
    assert set(selected) == {'V8_TOOL', 'IBCMD_TOOL', 'EDTCLI_TOOL', 'V8_VERSION', 'V8_EDT_VERSION'}
