"""Проверки P2 на небольших артефактах с реальными инструментами 1С."""
import sys
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'src'))

from core.convert import load_env_file, run_conversion


@pytest.fixture(scope='module')
def small_base_formats(tmp_path_factory):
    work = tmp_path_factory.mktemp('p2-base-formats')
    settings = ROOT / 'tests/fixtures/base_test.env'
    values = load_env_file(str(settings), silent=True) or {}
    for key in ('V8_TOOL', 'EDTCLI_TOOL'):
        if not Path(values.get(key, '')).is_file():
            pytest.skip(f'{key} не настроен')
    xml = ROOT / 'tests/fixtures/cf/ConfXML'
    artifacts = {'xml': xml, 'cf': work / 'base.cf', 'edt': work / 'edt'}
    for kind in ('cf', 'edt'):
        env = work / f'{kind}.env'
        env.write_text(f'ScriptName=conf2{kind}\nV8_SRC_PATH={xml}\n'
                       f'V8_DST_PATH={artifacts[kind]}\nV8_TEMP={work / "temp"}\n', encoding='utf-8')
        assert run_conversion([str(settings), str(env)]) == 0
    return values, artifacts


@pytest.mark.parametrize('kind', ['cf', 'xml', 'edt'])
@pytest.mark.parametrize('consumer', ['processor', 'extension'])
def test_base_config_real(tmp_path, small_base_formats, kind, consumer):
    from core.conversion_lock import conversion_lock, run_tool
    from converters.dataprocessor.converter import DataProcessorConverter
    from converters.extension.converter import ExtensionConverter
    values, formats = small_base_formats
    cls = DataProcessorConverter if consumer == 'processor' else ExtensionConverter
    converter = cls({**values, 'V8_BASE_IB': '', 'V8_BASE_CONFIG': str(formats[kind])}, silent=True)
    converter.temp_dir = tmp_path
    with conversion_lock():
        connection = converter._prepare_base_ib()
        # DumpDBCfg выгружает применённую конфигурацию базы данных.
        applied = tmp_path / 'applied.cf'
        command = [str(converter.v8_tool.tool_path), 'DESIGNER', '/IBConnectionString',
                   converter.v8_tool._build_ib_connection_string(connection),
                   '/DisableStartupDialogs', '/Out', str(tmp_path / 'dump.log'), '/DumpDBCfg', str(applied)]
        converter.v8_tool._append_ib_credentials(command)
        assert run_tool(command, capture_output=True).returncode == 0
        assert applied.is_file()
        inspection = tmp_path / 'inspection'
        inspection.mkdir()
        assert converter.v8_tool.create_infobase(f'File={inspection};', tmp_path / 'create.log') == 0
        assert converter.v8_tool.load_config_from_cf(str(inspection), applied, tmp_path / 'load.log') == 0
        exported = tmp_path / 'verified'
        exported.mkdir()
        assert converter.v8_tool.dump_config_to_files(str(inspection), exported, tmp_path / 'export.log') == 0
        assert (exported / 'Catalogs/Справочник1.xml').is_file()
        converter._prepare_base_ib = lambda: connection
        converter.dst_path = str(tmp_path / ('objects' if consumer == 'processor' else 'extension.cfe'))
        if consumer == 'processor':
            converter.src_path = str(ROOT / 'tests/fixtures/erf/TestReport_xml/TestReport.xml')
            converter.env_vars['ScriptName'] = 'dp2erf'
            assert converter._do_convert() == 0
            assert (Path(converter.dst_path) / 'TestReport.erf').is_file()
        else:
            converter.src_path = str(ROOT / 'tests/fixtures/cfe/MinimalExtension_xml')
            converter.ext_name = 'BaseConfigProbe'
            converter.env_vars['ScriptName'] = 'ext2cfe'
            assert converter._do_convert() == 0
            assert Path(converter.dst_path).stat().st_size > 0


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


def test_edt_validation_report_real(tmp_path, small_base_formats):
    settings = ROOT / 'tests/fixtures/base_test.env'
    _, formats = small_base_formats
    report = tmp_path / 'validation.tsv'
    report.write_text('old sentinel', encoding='utf-8')
    env = tmp_path / 'validation.env'
    env.write_text(f'ScriptName=edt-validate\nV8_SRC_PATH={formats["edt"]}\n'
                   f'V8_DST_PATH={report}\nV8_TEMP={tmp_path / "work"}\n', encoding='utf-8')
    assert run_conversion([str(settings), str(env)]) == 0
    assert report.is_file()
    assert report.read_text(encoding='utf-8') != 'old sentinel'


@pytest.mark.parametrize('script', ['dp2epf', 'dp2erf', 'dp2edt', 'dp2xml'])
@pytest.mark.parametrize('clean', ['0', '1'])
def test_mixed_external_objects_real(tmp_path, script, clean):
    import shutil
    settings = ROOT / 'tests/fixtures/base_test.env'
    values = load_env_file(str(settings), silent=True) or {}
    if not Path(values.get('V8_TOOL', '')).is_file() or not Path(values.get('EDTCLI_TOOL', '')).is_file():
        pytest.skip('Designer/EDT CLI не настроены')
    source = tmp_path / 'mixed'
    if script == 'dp2xml':
        source.mkdir()
        shutil.copy2(ROOT / 'tests/fixtures/edt_xml/ТестоваяОбработка.epf', source / 'ТестоваяОбработка.epf')
        shutil.copy2(ROOT / 'tests/fixtures/erf/TestReport.erf', source / 'TestReport.erf')
    else:
        shutil.copytree(ROOT / 'tests/fixtures/epf/ТестоваяОбработка_xml', source)
        shutil.copy2(ROOT / 'tests/fixtures/erf/TestReport_xml/TestReport.xml', source / 'TestReport.xml')
    output = tmp_path / 'output'
    output.mkdir()
    (output / 'previous.txt').write_bytes(b'previous')
    env = tmp_path / 'conversion.env'
    env.write_text(f'ScriptName={script}\nV8_SRC_PATH={source}\nV8_DST_PATH={output}\n'
                   f'V8_TEMP={tmp_path / "work"}\nV8_BASE_IB=\nV8_BASE_CONFIG=\nV8_DP_CLEAN_DST={clean}\n', encoding='utf-8')
    assert run_conversion([str(settings), str(env)]) == 0
    assert (output / 'previous.txt').exists() == (clean == '0')
    if script == 'dp2edt':
        assert list((output / 'src/ExternalReports').rglob('TestReport.mdo'))
        assert list((output / 'src/ExternalDataProcessors').rglob('ТестоваяОбработка.mdo'))
        assert list((output / 'src/ExternalDataProcessors').rglob('ObjectModule.bsl'))
        assert list((output / 'src/ExternalDataProcessors').rglob('*.form'))
    elif script == 'dp2xml':
        assert (output / 'TestReport.xml').is_file()
        assert (output / 'ТестоваяОбработка.xml').is_file()
    else:
        assert (output / 'TestReport.erf').is_file()
        assert (output / 'ТестоваяОбработка.epf').is_file() == (script == 'dp2epf')


@pytest.mark.parametrize('clean', ['0', '1'])
def test_conf2edt_repeated_real(tmp_path, small_base_formats, clean):
    settings = ROOT / 'tests/fixtures/base_test.env'
    _, formats = small_base_formats
    output = tmp_path / 'project'
    for kind in ('cf', 'xml'):
        env = tmp_path / 'conversion.env'
        env.write_text(f'ScriptName=conf2edt\nV8_SRC_PATH={formats[kind]}\nV8_DST_PATH={output}\n'
                       f'V8_TEMP={tmp_path / "work"}\nV8_CONF_CLEAN_DST={clean}\n', encoding='utf-8')
        assert run_conversion([str(settings), str(env)]) == 0
        assert (output / '.project').is_file()
        assert list((output / 'src').rglob('Справочник1.mdo'))
        sentinel = output / 'sentinel.txt'
        if kind == 'cf':
            sentinel.write_text('keep', encoding='utf-8')
        else:
            assert sentinel.exists() == (clean == '0')


def _server_test_settings():
    """Серверные тесты с записью требуют отдельной настройки и явного разрешения."""
    if os.environ.get('CONVERT_KIT_ALLOW_SERVER_WRITE') != '1':
        pytest.skip('Серверная запись отключена: требуется CONVERT_KIT_ALLOW_SERVER_WRITE=1')
    configured = os.environ.get('CONVERT_KIT_SERVER_TEST_ENV', '')
    if not configured or not Path(configured).is_file():
        pytest.fail('Задайте CONVERT_KIT_SERVER_TEST_ENV: отдельный .env выделенной тестовой ИБ')
    project = Path(configured).resolve()
    if project == ROOT / 'projects' or ROOT / 'projects' in project.parents:
        pytest.fail('Серверные тесты не используют .env из projects/: задайте отдельный тестовый файл')
    target = load_env_file(str(project), silent=True) or {}
    from converters.base.ib_utils import parse_ib_reference
    server, host, name = parse_ib_reference(target.get('V8_DST_PATH', ''))
    if not (server and host and name):
        pytest.fail('В отдельном тестовом .env нужна серверная V8_DST_PATH')
    if not all(target.get(key, '').strip() for key in ('V8_IB_SERVER', 'V8_IB_NAME')):
        pytest.fail('В отдельном тестовом .env нужны V8_IB_SERVER и V8_IB_NAME для ibcmd')
    return project, target


def _server_test_tool_values():
    values = load_env_file(str(ROOT / 'tests/fixtures/base_test.env'), silent=True) or {}
    tool_keys = ('V8_TOOL', 'IBCMD_TOOL', 'EDTCLI_TOOL', 'V8_VERSION', 'V8_EDT_VERSION')
    return {key: values[key] for key in tool_keys if key in values}


@pytest.mark.parametrize('tool', ['designer', 'ibcmd'])
@pytest.mark.parametrize('script', ['ext2xml', 'ext2edt'])
def test_cfe_export_server_real(tmp_path, tool, script):
    from converters.base.ib_utils import parse_ib_reference
    project, target = _server_test_settings()
    settings = tmp_path / 'tools.env'
    settings.write_text(''.join(f'{key}={value}\n' for key, value in _server_test_tool_values().items()), encoding='utf-8')
    reference = target.get('V8_DST_PATH', '')
    server, host, name = parse_ib_reference(reference)
    assert server and host and name, 'Нужна заданная пользователем серверная тестовая ИБ'
    setup = tmp_path / 'setup.env'
    setup.write_text('ScriptName=conf2ib\nV8_CONVERT_TOOL=designer\n'
                     f'V8_SRC_PATH={ROOT / "tests/fixtures/edt_xml/demo_otus_edt.cf"}\n'
                     f'V8_DST_PATH={reference}\nV8_IB_UPDATE=1\nV8_TEMP={tmp_path / "setup-work"}\n', encoding='utf-8')
    assert run_conversion([str(settings), str(project), str(setup)]) == 0
    output = tmp_path / 'output'
    scenario = tmp_path / 'conversion.env'
    scenario.write_text(f'ScriptName={script}\nV8_CONVERT_TOOL={tool}\n'
                        f'V8_SRC_PATH={ROOT / "tests/fixtures/edt_xml/otusJenkinsExampleEDT.Колонтитулы.cfe"}\n'
                        f'V8_DST_PATH={output}\nV8_BASE_IB={reference}\n'
                        f'V8_BASE_IB_DB_REF={reference}\nV8_BASE_IB_DB_SERVER={target["V8_IB_SERVER"]}\n'
                        f'V8_BASE_IB_DB_NAME={target["V8_IB_NAME"]}\n'
                        f'V8_TEMP={tmp_path / "work"}\n', encoding='utf-8')
    assert run_conversion([str(settings), str(project), str(scenario)]) == 0
    assert (output / ('Configuration.xml' if script == 'ext2xml' else '.project')).is_file()
