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
        assert (xml / 'ExternalDataProcessors/Shared.xml').is_file()
        assert (xml / 'ExternalReports/Shared.xml').is_file()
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
