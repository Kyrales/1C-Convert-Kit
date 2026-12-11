"""Проверки P2 на небольших артефактах с реальными инструментами 1С."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'src'))

from core.convert import load_env_file, run_conversion


def test_conf2edt_real(tmp_path):
    settings = ROOT / 'tests/fixtures/base_test.env'
    values = load_env_file(str(settings), silent=True) or {}
    if not Path(values.get('EDTCLI_TOOL', '')).is_file():
        pytest.skip('EDTCLI_TOOL не настроен')
    output = tmp_path / 'project'
    env = tmp_path / 'conversion.env'
    env.write_text(
        f'ScriptName=conf2edt\nV8_SRC_PATH={ROOT / "tests/fixtures/cf/ConfXML"}\n'
        f'V8_DST_PATH={output}\nV8_TEMP={tmp_path / "work"}\n', encoding='utf-8',
    )
    assert run_conversion([str(settings), str(env)]) == 0
    assert (output / '.project').is_file()
    assert (output / 'src').is_dir()
    assert list((output / 'src').rglob('*.mdo'))


def test_single_processor_xml_real(tmp_path):
    settings = ROOT / 'tests/fixtures/base_test.env'
    values = load_env_file(str(settings), silent=True) or {}
    if not Path(values.get('V8_TOOL', '')).is_file():
        pytest.skip('Designer не настроен')
    source = ROOT / 'tests/fixtures/epf/ТестоваяОбработка_xml/ТестоваяОбработка.xml'
    output = tmp_path / 'output'
    env = tmp_path / 'conversion.env'
    env.write_text(
        f'ScriptName=dp2epf\nV8_SRC_PATH={source}\nV8_DST_PATH={output}\n'
        f'V8_TEMP={tmp_path / "work"}\nV8_BASE_IB=\nV8_BASE_CONFIG=\n', encoding='utf-8',
    )
    assert run_conversion([str(settings), str(env)]) == 0
    result = output / 'ТестоваяОбработка.epf'
    assert result.is_file() and result.stat().st_size > 0


@pytest.mark.parametrize('script,kind', [('dp2xml', 'epf'), ('dp2edt', 'epf'), ('dp2edt', 'xml'), ('dp2xml', 'erf'), ('dp2edt', 'erf'), ('dp2edt', 'report_xml')])
def test_external_object_routes_real(tmp_path, script, kind):
    settings = ROOT / 'tests/fixtures/base_test.env'
    values = load_env_file(str(settings), silent=True) or {}
    for key in ('V8_TOOL', 'EDTCLI_TOOL'):
        if not Path(values.get(key, '')).is_file():
            pytest.skip(f'{key} не настроен')
    sources = {
        'epf': 'tests/fixtures/edt_xml/ТестоваяОбработка.epf',
        'xml': 'tests/fixtures/epf/ТестоваяОбработка_xml/ТестоваяОбработка.xml',
        'erf': 'tests/fixtures/erf/TestReport.erf',
        'report_xml': 'tests/fixtures/erf/TestReport_xml/TestReport.xml',
    }
    source = ROOT / sources[kind]
    name = 'TestReport' if kind in ('erf', 'report_xml') else 'ТестоваяОбработка'
    group = 'ExternalReports' if name == 'TestReport' else 'ExternalDataProcessors'
    output = tmp_path / 'output'
    env = tmp_path / 'conversion.env'
    env.write_text(
        f'ScriptName={script}\nV8_SRC_PATH={source}\nV8_DST_PATH={output}\n'
        f'V8_TEMP={tmp_path / "work"}\nV8_BASE_IB=\nV8_BASE_CONFIG=\n', encoding='utf-8',
    )
    assert run_conversion([str(settings), str(env)]) == 0
    if script == 'dp2xml':
        assert (output / f'{name}.xml').is_file()
    else:
        assert (output / '.project').is_file()
        assert list((output / 'src' / group).rglob(f'{name}.mdo'))


@pytest.mark.parametrize('tool', ['designer', 'ibcmd'])
@pytest.mark.parametrize('script', ['ext2xml', 'ext2edt'])
def test_cfe_export_real(tmp_path, tool, script):
    settings = ROOT / 'tests/fixtures/base_test.env'
    values = load_env_file(str(settings), silent=True) or {}
    for key in ('V8_TOOL', 'IBCMD_TOOL', 'EDTCLI_TOOL'):
        if not Path(values.get(key, '')).is_file():
            pytest.skip(f'{key} не настроен')
    output = tmp_path / 'output'
    env = tmp_path / 'conversion.env'
    env.write_text(
        f'ScriptName={script}\nV8_CONVERT_TOOL={tool}\n'
        f'V8_SRC_PATH={ROOT / "tests/fixtures/edt_xml/otusJenkinsExampleEDT.Колонтитулы.cfe"}\n'
        f'V8_BASE_CONFIG={ROOT / "tests/fixtures/edt_xml/demo_otus_edt.cf"}\n'
        f'V8_BASE_IB=\nV8_DST_PATH={output}\nV8_TEMP={tmp_path / "work"}\n', encoding='utf-8',
    )
    assert run_conversion([str(settings), str(env)]) == 0
    assert (output / ('Configuration.xml' if script == 'ext2xml' else '.project')).is_file()
    if script == 'ext2edt':
        assert (output / 'src').is_dir()
