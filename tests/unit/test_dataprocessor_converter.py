"""
Unit-тесты для DataProcessorConverter.
"""

import pytest
from pathlib import Path
from src.converters.dataprocessor import DataProcessorConverter
from src.converters.base.converter import ValidationError


class TestDataProcessorConverter:
    """Тесты для конвертера обработок и отчетов."""
    
    def test_init(self):
        """Тест инициализации конвертера."""
        env_vars = {
            'V8_SRC_PATH': '/path/to/source',
            'V8_DST_PATH': '/path/to/destination'
        }
        
        converter = DataProcessorConverter(env_vars, silent=True)
        
        assert converter.src_path == '/path/to/source'
        assert converter.dst_path == '/path/to/destination'
        assert converter.base_ib == ''
        assert converter.base_config == ''
    
    def test_init_with_base_ib(self):
        """Тест инициализации с базовой ИБ."""
        env_vars = {
            'V8_SRC_PATH': '/path/to/source',
            'V8_DST_PATH': '/path/to/destination',
            'V8_BASE_IB': '/path/to/base/ib',
            'V8_BASE_CONFIG': '/path/to/base/config'
        }
        
        converter = DataProcessorConverter(env_vars, silent=True)
        
        assert converter.base_ib == '/path/to/base/ib'
        assert converter.base_config == '/path/to/base/config'
    
    def test_get_output_extension(self):
        """Тест получения расширения выходного файла."""
        env_vars = {
            'V8_SRC_PATH': '/path/to/source',
            'V8_DST_PATH': '/path/to/destination'
        }
        
        converter = DataProcessorConverter(env_vars, silent=True)
        
        assert converter.get_output_extension() == '.epf'
    
    def test_validate_specific_directory(self):
        """Тест валидации - dst_path должен быть директорией."""
        env_vars = {
            'V8_SRC_PATH': '/path/to/source',
            'V8_DST_PATH': '/path/to/output'
        }
        
        converter = DataProcessorConverter(env_vars, silent=True)
        
        # Не должно быть ошибки для директории
        converter._validate_specific()
    
    def test_validate_specific_file_error(self):
        """Тест валидации - ошибка если dst_path указывает на файл."""
        env_vars = {
            'V8_SRC_PATH': '/path/to/source',
            'V8_DST_PATH': '/path/to/output.epf'
        }
        
        converter = DataProcessorConverter(env_vars, silent=True)
        
        # Должна быть ошибка для файла .epf
        with pytest.raises(ValidationError) as exc_info:
            converter._validate_specific()
        
        assert 'директорию' in str(exc_info.value)
    
    def test_validate_specific_erf_file_error(self):
        """Тест валидации - ошибка если dst_path указывает на .erf файл."""
        env_vars = {
            'V8_SRC_PATH': '/path/to/source',
            'V8_DST_PATH': '/path/to/output.erf'
        }
        
        converter = DataProcessorConverter(env_vars, silent=True)
        
        # Должна быть ошибка для файла .erf
        with pytest.raises(ValidationError) as exc_info:
            converter._validate_specific()
        
        assert 'директорию' in str(exc_info.value)
    
    def test_find_processor_files_empty(self, tmp_path):
        """Тест поиска файлов обработок - пустая директория."""
        env_vars = {
            'V8_SRC_PATH': str(tmp_path),
            'V8_DST_PATH': '/path/to/output'
        }
        
        converter = DataProcessorConverter(env_vars, silent=True)
        
        files = converter._find_processor_files(tmp_path)
        
        assert files == []
    
    def test_find_processor_files_with_processors(self, tmp_path):
        """Тест поиска файлов обработок - с обработками."""
        # Создаем структуру директорий
        processors_dir = tmp_path / 'ExternalDataProcessors'
        processors_dir.mkdir()
        
        # Создаем тестовые XML файлы
        (processors_dir / 'TestProcessor1.xml').write_text('<MetaDataObject><ExternalDataProcessor/></MetaDataObject>')
        (processors_dir / 'TestProcessor2.xml').write_text('<MetaDataObject><ExternalDataProcessor/></MetaDataObject>')
        
        env_vars = {
            'V8_SRC_PATH': str(tmp_path),
            'V8_DST_PATH': '/path/to/output'
        }
        
        converter = DataProcessorConverter(env_vars, silent=True)
        
        files = converter._find_processor_files(tmp_path)
        
        assert len(files) == 2
        assert all(ext == '.epf' for _, ext, _ in files)
        names = [name for _, _, name in files]
        assert 'TestProcessor1' in names
        assert 'TestProcessor2' in names
    
    def test_find_processor_files_with_reports(self, tmp_path):
        """Тест поиска файлов обработок - с отчетами."""
        # Создаем структуру директорий
        reports_dir = tmp_path / 'ExternalReports'
        reports_dir.mkdir()
        
        # Создаем тестовые XML файлы
        (reports_dir / 'TestReport1.xml').write_text('<MetaDataObject><ExternalReport/></MetaDataObject>')
        (reports_dir / 'TestReport2.xml').write_text('<MetaDataObject><ExternalReport/></MetaDataObject>')
        
        env_vars = {
            'V8_SRC_PATH': str(tmp_path),
            'V8_DST_PATH': '/path/to/output'
        }
        
        converter = DataProcessorConverter(env_vars, silent=True)
        
        files = converter._find_processor_files(tmp_path)
        
        assert len(files) == 2
        assert all(ext == '.erf' for _, ext, _ in files)
        names = [name for _, _, name in files]
        assert 'TestReport1' in names
        assert 'TestReport2' in names
    
    def test_find_processor_files_mixed(self, tmp_path):
        """Тест поиска файлов - смешанные обработки и отчеты."""
        # Создаем структуру директорий
        processors_dir = tmp_path / 'ExternalDataProcessors'
        processors_dir.mkdir()
        reports_dir = tmp_path / 'ExternalReports'
        reports_dir.mkdir()
        
        # Создаем тестовые XML файлы
        (processors_dir / 'Processor1.xml').write_text('<MetaDataObject><ExternalDataProcessor/></MetaDataObject>')
        (reports_dir / 'Report1.xml').write_text('<MetaDataObject><ExternalReport/></MetaDataObject>')
        
        env_vars = {
            'V8_SRC_PATH': str(tmp_path),
            'V8_DST_PATH': '/path/to/output'
        }
        
        converter = DataProcessorConverter(env_vars, silent=True)
        
        files = converter._find_processor_files(tmp_path)
        
        assert len(files) == 2
        
        # Проверяем что есть и .epf и .erf
        extensions = [ext for _, ext, _ in files]
        assert '.epf' in extensions
        assert '.erf' in extensions


@pytest.mark.parametrize('kind,extension', [('ExternalReport', '.erf'), ('ExternalDataProcessor', '.epf')])
def test_single_xml_without_sidecar_uses_metadata_type(tmp_path, kind, extension):
    xml = tmp_path / 'chosen.xml'
    xml.write_text(f'<MetaDataObject xmlns="urn:test"><{kind}><Properties><Name>Chosen</Name></Properties></{kind}></MetaDataObject>')
    (tmp_path / 'other.xml').write_text('<MetaDataObject><ExternalReport/></MetaDataObject>')
    converter = DataProcessorConverter({}, silent=True)
    assert converter._find_processor_files(xml) == [(xml, extension, 'Chosen')]


def test_dp2erf_filters_mixed_directory(tmp_path):
    for kind in ('ExternalReport', 'ExternalDataProcessor'):
        (tmp_path / f'{kind}.xml').write_text(f'<MetaDataObject><{kind}><Properties><Name>{kind}</Name></Properties></{kind}></MetaDataObject>')
    converter = DataProcessorConverter({'ScriptName': 'dp2erf'}, silent=True)
    files = converter._find_processor_files(tmp_path)
    assert len(files) == 1 and files[0][1] == '.erf'


@pytest.mark.parametrize('script', ['dp2xml', 'dp2edt'])
def test_binary_routes_create_declared_result(tmp_path, monkeypatch, script):
    source = tmp_path / 'Test.epf'
    source.touch()
    output = tmp_path / 'output'
    converter = DataProcessorConverter({'ScriptName': script, 'V8_SRC_PATH': str(source),
                                        'V8_DST_PATH': str(output), 'V8_VERSION': '8.3.27'}, silent=True)
    converter.temp_dir = tmp_path / 'work'
    converter.temp_dir.mkdir()
    monkeypatch.setattr(converter, '_prepare_base_ib', lambda: 'base')
    def dump(**kwargs):
        kwargs['output_xml'].write_text('<MetaDataObject><ExternalDataProcessor><Properties><Name>Test</Name></Properties></ExternalDataProcessor></MetaDataObject>')
        return 0
    monkeypatch.setattr(converter.v8_tool, 'dump_external_processor', dump, raising=False)
    def import_project(**kwargs):
        project = kwargs['edt_project_path']
        project.mkdir()
        (project / '.project').touch()
        (project / 'src/ExternalDataProcessors/Test').mkdir(parents=True)
        (project / 'src/ExternalDataProcessors/Test/Test.mdo').touch()
        return 0
    monkeypatch.setattr(converter.edt_tool, 'import_configuration_files_to_edt_project', import_project)
    assert converter._do_convert() == 0
    assert (output / ('Test.xml' if script == 'dp2xml' else '.project')).is_file()



def test_dp2edt_single_xml_copies_only_selected_object(tmp_path, monkeypatch):
    source = tmp_path / 'xml'
    source.mkdir()
    descriptor = source / 'Test.xml'
    descriptor.write_text('<MetaDataObject><ExternalDataProcessor><Properties><Name>Test</Name></Properties></ExternalDataProcessor></MetaDataObject>')
    (source / 'Other.xml').write_text('<MetaDataObject><ExternalReport/></MetaDataObject>')
    converter = DataProcessorConverter({'ScriptName': 'dp2edt', 'V8_SRC_PATH': str(descriptor),
                                        'V8_DST_PATH': str(tmp_path / 'out')}, silent=True)
    converter.temp_dir = tmp_path / 'work'
    converter.temp_dir.mkdir()
    def importer(**kwargs):
        assert [p.name for p in kwargs['xml_source_path'].glob('*.xml')] == ['Test.xml']
        return 0
    monkeypatch.setattr(converter.edt_tool, 'import_configuration_files_to_edt_project', importer)
    with pytest.raises(Exception):
        converter._do_convert()
    assert not (tmp_path / 'out').exists()



def test_dp2edt_keeps_same_name_in_different_categories(tmp_path, monkeypatch):
    source = tmp_path / 'xml'
    for folder, kind in [('ExternalDataProcessors', 'ExternalDataProcessor'), ('ExternalReports', 'ExternalReport')]:
        target = source / folder
        target.mkdir(parents=True)
        (target / 'Shared.xml').write_text(f'<MetaDataObject><{kind}><Properties><Name>Shared</Name></Properties></{kind}></MetaDataObject>')
    converter = DataProcessorConverter({'ScriptName': 'dp2edt', 'V8_SRC_PATH': str(source),
                                        'V8_DST_PATH': str(tmp_path / 'out')}, silent=True)
    converter.temp_dir = tmp_path
    def importer(**kwargs):
        xml = kwargs['xml_source_path']
        descriptors = sorted(xml.glob('*.xml'))
        assert len(descriptors) == 2
        assert any('<ExternalDataProcessor>' in path.read_text() for path in descriptors)
        assert any('<ExternalReport>' in path.read_text() for path in descriptors)
        project = kwargs['edt_project_path']
        project.mkdir()
        (project / '.project').touch()
        for folder in ('ExternalDataProcessors', 'ExternalReports'):
            (project / 'src' / folder).mkdir(parents=True)
            (project / 'src' / folder / 'Shared.mdo').touch()
        return 0
    monkeypatch.setattr(converter.edt_tool, 'import_configuration_files_to_edt_project', importer)
    assert converter._do_convert() == 0


@pytest.mark.parametrize('second_name', ['Object', 'object'])
def test_batch_rejects_duplicate_output_before_conversion(tmp_path, monkeypatch, second_name):
    converter = DataProcessorConverter({}, silent=True)
    converter.temp_dir = tmp_path
    calls = []
    monkeypatch.setattr(converter.v8_tool, 'load_external_processor', lambda **kw: calls.append(kw))
    output = tmp_path / 'output'
    output.mkdir()
    previous = output / 'Object.epf'
    previous.write_bytes(b'previous')
    with pytest.raises(ValidationError, match='Повтор'):
        converter._process_files_batch([(tmp_path / 'a.xml', '.epf', 'Object'),
                                        (tmp_path / 'b.xml', '.epf', second_name)], 'unused', output, 0, 100)
    assert calls == []
    assert previous.read_bytes() == b'previous'
    assert list(output.iterdir()) == [previous]


def _external_object_batch_case(tmp_path, monkeypatch, script, folder):
    source = tmp_path / 'source'
    descriptors = source / folder
    descriptors.mkdir(parents=True)
    kind = 'ExternalReport' if script == 'dp2erf' else 'ExternalDataProcessor'
    extension = '.erf' if kind == 'ExternalReport' else '.epf'
    good = descriptors / 'Good.xml'
    good.write_text(f'<MetaDataObject><{kind}><Properties><Name>Good</Name></Properties></{kind}></MetaDataObject>', encoding='utf-8')
    output = tmp_path / 'output'
    output.mkdir()
    (output / 'keep.txt').write_bytes(b'previous-content')
    (output / ('Good' + extension)).write_bytes(b'previous-object')
    converter = DataProcessorConverter({'ScriptName': script, 'V8_SRC_PATH': str(source),
                                        'V8_DST_PATH': str(output)}, silent=True)
    converter.temp_dir = tmp_path / 'work'
    converter.temp_dir.mkdir()
    calls = []

    def prepare():
        calls.append('prepare')
        return 'unused'

    def load(**kwargs):
        calls.append('designer')
        (kwargs['output_dir'] / ('Good' + extension)).write_bytes(b'fresh-object')
        return 0

    def import_project(**kwargs):
        calls.append('edt')
        target = kwargs['edt_project_path']
        target.mkdir()
        (target / '.project').touch()
        category = target / 'src' / ('ExternalReports' if extension == '.erf' else 'ExternalDataProcessors')
        category.mkdir(parents=True)
        (category / 'Good.mdo').touch()
        return 0

    monkeypatch.setattr(converter, '_prepare_base_ib', prepare)
    monkeypatch.setattr(converter.v8_tool, 'load_external_processor', load)
    monkeypatch.setattr(converter.edt_tool, 'import_configuration_files_to_edt_project', import_project)
    return converter, good, output, calls


@pytest.mark.parametrize('script', ['dp2epf', 'dp2erf', 'dp2edt'])
@pytest.mark.parametrize('folder', ['', 'ExternalDataProcessors', 'ExternalReports'])
@pytest.mark.parametrize('broken_name', ['A_Broken.xml', 'Z_Broken.xml'])
def test_corrupt_xml_stops_entire_batch_before_tools(tmp_path, monkeypatch, script, folder, broken_name):
    import xml.etree.ElementTree as ET

    converter, good, output, calls = _external_object_batch_case(tmp_path, monkeypatch, script, folder)
    broken = good.parent / broken_name
    broken.write_text('<MetaDataObject><ExternalDataProcessor>', encoding='utf-8')
    previous = {path.name: path.read_bytes() for path in output.iterdir()}
    with pytest.raises(ValidationError) as caught:
        converter._do_convert()
    assert str(broken) in str(caught.value)
    assert isinstance(caught.value.__cause__, ET.ParseError)
    assert calls == []
    assert {path.name: path.read_bytes() for path in output.iterdir()} == previous


@pytest.mark.parametrize('script', ['dp2epf', 'dp2erf', 'dp2edt'])
def test_explicit_good_xml_ignores_corrupt_neighbor(tmp_path, monkeypatch, script):
    converter, good, output, calls = _external_object_batch_case(tmp_path, monkeypatch, script, '')
    (good.parent / 'Broken.xml').write_text('<broken>', encoding='utf-8')
    converter.src_path = str(good)
    assert converter._do_convert() == 0
    assert calls == (['edt'] if script == 'dp2edt' else ['prepare', 'designer'])
    assert (output / 'keep.txt').read_bytes() == b'previous-content'


@pytest.mark.parametrize('script', ['dp2epf', 'dp2erf', 'dp2edt'])
def test_batch_still_ignores_well_formed_non_object_xml(tmp_path, monkeypatch, script):
    converter, good, output, calls = _external_object_batch_case(tmp_path, monkeypatch, script, '')
    (good.parent / 'Auxiliary.xml').write_text('<Auxiliary/>', encoding='utf-8')
    assert converter._do_convert() == 0
    assert calls == (['edt'] if script == 'dp2edt' else ['prepare', 'designer'])
    assert (output / 'keep.txt').read_bytes() == b'previous-content'


def _cleanup_case(tmp_path, monkeypatch, script, flag):
    converter, good, output, calls = _external_object_batch_case(tmp_path, monkeypatch, script, '')
    converter.env_vars['V8_DP_CLEAN_DST'] = flag
    if script == 'dp2xml':
        binary = good.with_suffix('.epf')
        binary.write_bytes(b'processor')
        converter.src_path = str(binary)
        def dump(**kwargs):
            calls.append('dump')
            kwargs['output_xml'].write_bytes(good.read_bytes())
            return 0
        monkeypatch.setattr(converter.v8_tool, 'dump_external_processor', dump)
    return converter, good, output, calls


@pytest.mark.parametrize('script', ['dp2epf', 'dp2erf', 'dp2xml', 'dp2edt'])
@pytest.mark.parametrize('flag', ['0', '1', ' 0 ', ' 1 '])
def test_dp_cleanup_all_modes(tmp_path, monkeypatch, script, flag):
    converter, _, output, _ = _cleanup_case(tmp_path, monkeypatch, script, flag)
    assert converter._do_convert() == 0
    assert (output / 'keep.txt').exists() == (flag.strip() == '0')
    assert not (output / '1cv8').exists()
    expected = '.project' if script == 'dp2edt' else ('Good.xml' if script == 'dp2xml' else 'Good' + ('.erf' if script == 'dp2erf' else '.epf'))
    assert (output / expected).is_file()


@pytest.mark.parametrize('flag', ['', 'yes', '2'])
def test_dp_invalid_cleanup_before_tools(tmp_path, monkeypatch, flag):
    converter, _, output, calls = _cleanup_case(tmp_path, monkeypatch, 'dp2epf', flag)
    with pytest.raises(ValidationError, match='V8_DP_CLEAN_DST'):
        converter._do_convert()
    assert calls == []
    assert (output / 'keep.txt').read_bytes() == b'previous-content'


@pytest.mark.parametrize('flag', ['0', '1'])
@pytest.mark.parametrize('script', ['dp2epf', 'dp2erf'])
def test_dp_second_failure_preserves_entire_destination(tmp_path, monkeypatch, flag, script):
    converter, good, output, _ = _cleanup_case(tmp_path, monkeypatch, script, flag)
    good.with_name('Second.xml').write_text(good.read_text().replace('Good', 'Second'))
    previous = {p.name: p.read_bytes() for p in output.iterdir()}
    def load(**kwargs):
        if kwargs['xml_file'].stem == 'Second':
            return 1
        (kwargs['output_dir'] / ('Good' + ('.erf' if script == 'dp2erf' else '.epf'))).write_bytes(b'new')
        return 0
    monkeypatch.setattr(converter.v8_tool, 'load_external_processor', load)
    with pytest.raises(Exception, match='Second'):
        converter._do_convert()
    assert {p.name: p.read_bytes() for p in output.iterdir()} == previous


@pytest.mark.parametrize('key', ['V8_BASE_IB', 'V8_BASE_CONFIG', 'V8_SRC_PATH'])
def test_dp_cleanup_preflight_protects_inputs(tmp_path, monkeypatch, key):
    converter, _, output, calls = _cleanup_case(tmp_path, monkeypatch, 'dp2epf', ' 1 ')
    protected = output / 'protected'
    protected.mkdir()
    (protected / 'input').write_bytes(b'original')
    converter.env_vars[key] = str(protected)
    if key == 'V8_SRC_PATH':
        converter.src_path = str(protected)
    else:
        setattr(converter, 'base_ib' if key == 'V8_BASE_IB' else 'base_config', str(protected))
    with pytest.raises(ValidationError):
        converter.validate_cleanup()
    assert calls == []
    assert (protected / 'input').read_bytes() == b'original'


def test_dp2edt_same_binary_name_in_two_categories(tmp_path, monkeypatch):
    converter, good, output, _ = _cleanup_case(tmp_path, monkeypatch, 'dp2edt', '1')
    good.unlink()
    (good.parent / 'Shared.epf').touch()
    (good.parent / 'Shared.erf').touch()
    def dump(**kwargs):
        kind = 'ExternalReport' if kwargs['source_file'].suffix == '.erf' else 'ExternalDataProcessor'
        kwargs['output_xml'].write_text(f'<MetaDataObject><{kind}><Properties><Name>Shared</Name></Properties></{kind}></MetaDataObject>')
        return 0
    def edt(**kwargs):
        target = kwargs['edt_project_path']
        target.mkdir()
        (target / '.project').touch()
        for folder in ('ExternalDataProcessors', 'ExternalReports'):
            path = target / 'src' / folder
            path.mkdir(parents=True)
            (path / 'Shared.mdo').touch()
        return 0
    monkeypatch.setattr(converter.v8_tool, 'dump_external_processor', dump)
    monkeypatch.setattr(converter.edt_tool, 'import_configuration_files_to_edt_project', edt)
    assert converter._do_convert() == 0
    assert len(list((output / 'src').rglob('Shared.mdo'))) == 2
