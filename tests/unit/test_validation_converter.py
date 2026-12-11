"""
Unit-тесты для ValidationConverter.
"""

import pytest
from pathlib import Path

from src.converters.validation.converter import ValidationConverter
from src.converters.base.converter import ValidationError, SourceType


def _edt_case(tmp_path, nature, metadata):
    project = tmp_path / 'project'
    (project / 'DT-INF').mkdir(parents=True)
    (project / 'src').mkdir()
    (project / '.project').write_text(
        f'<projectDescription><natures><nature>com._1c.g5.v8.dt.core.{nature}</nature></natures></projectDescription>')
    if metadata:
        path = project / metadata
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('<metadata/>')
    converter = ValidationConverter({'V8_SRC_PATH': str(project), 'V8_DST_PATH': str(tmp_path / 'absent-report')}, silent=True)
    return converter, project


@pytest.mark.parametrize('kind', ['ExternalDataProcessors', 'ExternalReports'])
def test_external_project_rejected_before_report_creation(tmp_path, monkeypatch, kind):
    converter, _ = _edt_case(tmp_path, 'V8ExternalObjectsNature', f'src/{kind}/Test/Test.mdo')
    monkeypatch.setattr(converter, '_find_edt_tool', lambda: pytest.fail('must not start tool'))
    with pytest.raises(ValidationError, match='только конфигурации и расширения'):
        converter._do_convert()
    assert not Path(converter.dst_path).exists()


@pytest.mark.parametrize('nature,metadata', [
    ('V8ExternalObjectsNature', 'src/Configuration/Configuration.mdo'),
    ('V8ConfigurationNature', 'src/Extension/Extension.mdo'),
    ('V8ExtensionNature', 'DT-INF/Configuration.xml'),
    ('UnknownNature', 'src/ExternalReports/Test/Test.mdo'),
])
def test_conflicting_or_unknown_edt_structure(tmp_path, nature, metadata):
    converter, project = _edt_case(tmp_path, nature, metadata)
    with pytest.raises(ValidationError, match='структур|метаданных'):
        converter._validate_edt_structure(project)


def test_malformed_project_xml(tmp_path):
    converter, project = _edt_case(tmp_path, 'V8ConfigurationNature', 'src/Configuration/Configuration.mdo')
    (project / '.project').write_text('<broken>')
    with pytest.raises(ValidationError, match='.project'):
        converter._validate_edt_structure(project)


@pytest.mark.parametrize('metadata', ['DT-INF/Configuration.xml', 'src/Configuration/Configuration.mdo', 'src/Extension/Extension.mdo'])
def test_directory_cannot_be_metadata_file(tmp_path, metadata):
    converter, project = _edt_case(tmp_path, '', '')
    (project / '.project').write_text('<projectDescription/>')
    (project / metadata).mkdir(parents=True)
    with pytest.raises(ValidationError, match='ожидается файл'):
        converter._validate_edt_structure(project)


@pytest.mark.parametrize('relative,external', [
    ('cf/otusJenkinsExampleEDT', False), ('cfe/otusJenkinsExampleEDT.Колонтитулы', False),
    ('epf/ТестоваяОбработка', True),
])
def test_real_edt_fixture_types(relative, external):
    project = Path(__file__).parents[1] / 'fixtures' / relative
    converter = ValidationConverter({'V8_SRC_PATH': str(project), 'V8_DST_PATH': 'unused'}, silent=True)
    if external:
        with pytest.raises(ValidationError, match='только конфигурации и расширения'):
            converter._validate_edt_structure(project)
    else:
        converter._validate_edt_structure(project)


class TestValidationConverter:
    """Тесты для конвертера валидации."""
    
    def test_get_output_extension(self):
        """Тест получения расширения выходного файла."""
        env_vars = {
            'V8_SRC_PATH': 'test',
            'V8_DST_PATH': 'report.txt'
        }
        converter = ValidationConverter(env_vars, silent=True)
        assert converter.get_output_extension() == '.txt'
    
    def test_init_attributes(self):
        """Тест инициализации атрибутов конвертера."""
        env_vars = {
            'V8_SRC_PATH': 'test',
            'V8_DST_PATH': 'report.json'
        }
        converter = ValidationConverter(env_vars, silent=True)
        
        # ValidationConverter больше не имеет edt_tool атрибута
        assert converter.src_path == 'test'
        assert converter.dst_path == 'report.json'
    
    def test_validate_missing_dst_path(self):
        """Тест валидации без указания V8_DST_PATH."""
        import tempfile
        with tempfile.TemporaryDirectory() as tmpdir:
            src_path = Path(tmpdir) / 'edt_project'
            src_path.mkdir()
            
            # Создаем DT-INF
            dt_inf = src_path / 'DT-INF'
            dt_inf.mkdir()
            
            env_vars = {
                'V8_SRC_PATH': str(src_path),
                'V8_DST_PATH': ''  # Пустой путь
            }
            converter = ValidationConverter(env_vars, silent=True)
            
            with pytest.raises(ValidationError) as exc_info:
                converter.validate()
            
            assert 'V8_DST_PATH' in str(exc_info.value)
    
    def test_validate_non_edt_source(self):
        """Тест валидации с источником, который не является EDT проектом."""
        import tempfile
        with tempfile.TemporaryDirectory() as tmpdir:
            # Создаем директорию без DT-INF
            src_path = Path(tmpdir) / 'not_edt'
            src_path.mkdir()
            
            env_vars = {
                'V8_SRC_PATH': str(src_path),
                'V8_DST_PATH': 'report.json'
            }
            converter = ValidationConverter(env_vars, silent=True)
            
            with pytest.raises(ValidationError) as exc_info:
                converter.validate()
            
            assert 'ValidationConverter работает только с EDT проектами' in str(exc_info.value)
    
    def test_validate_missing_dt_inf(self):
        """Тест валидации EDT проекта без директории DT-INF."""
        import tempfile
        with tempfile.TemporaryDirectory() as tmpdir:
            src_path = Path(tmpdir) / 'edt_project'
            src_path.mkdir()
            
            env_vars = {
                'V8_SRC_PATH': str(src_path),
                'V8_DST_PATH': 'report.json'
            }
            converter = ValidationConverter(env_vars, silent=True)
            
            with pytest.raises(ValidationError) as exc_info:
                converter.validate()
            
            assert 'ValidationConverter работает только с EDT проектами' in str(exc_info.value)
    
    def test_validate_success_with_dt_inf(self):
        """Тест успешной валидации EDT проекта с DT-INF."""
        import tempfile
        with tempfile.TemporaryDirectory() as tmpdir:
            src_path = Path(tmpdir) / 'edt_project'
            src_path.mkdir()
            
            # Создаем директорию DT-INF
            dt_inf = src_path / 'DT-INF'
            dt_inf.mkdir()
            (src_path / '.project').write_text('<projectDescription/>')
            (src_path / 'src/Configuration').mkdir(parents=True)
            (src_path / 'src/Configuration/Configuration.mdo').touch()
            
            env_vars = {
                'V8_SRC_PATH': str(src_path),
                'V8_DST_PATH': 'report.json'
            }
            converter = ValidationConverter(env_vars, silent=True)
            
            # Валидация должна пройти без исключений
            converter.validate()


class TestValidationConverterStructureCheck:
    """Тесты проверки структуры EDT проекта."""
    
    def test_validate_structure_missing_dt_inf(self):
        """Тест проверки структуры без DT-INF."""
        import tempfile
        with tempfile.TemporaryDirectory() as tmpdir:
            src_path = Path(tmpdir) / 'edt_project'
            src_path.mkdir()
            
            env_vars = {
                'V8_SRC_PATH': str(src_path),
                'V8_DST_PATH': 'report.json'
            }
            converter = ValidationConverter(env_vars, silent=True)
            
            with pytest.raises(ValidationError) as exc_info:
                converter._validate_edt_structure(src_path)
            
            assert 'DT-INF' in str(exc_info.value)
    
    def test_validate_structure_missing_project_file(self):
        """Тест проверки структуры без файла .project."""
        import tempfile
        with tempfile.TemporaryDirectory() as tmpdir:
            src_path = Path(tmpdir) / 'edt_project'
            src_path.mkdir()
            
            # Создаем DT-INF
            dt_inf = src_path / 'DT-INF'
            dt_inf.mkdir()
            
            env_vars = {
                'V8_SRC_PATH': str(src_path),
                'V8_DST_PATH': 'report.json'
            }
            converter = ValidationConverter(env_vars, silent=True)
            
            with pytest.raises(ValidationError) as exc_info:
                converter._validate_edt_structure(src_path)
            
            assert '.project' in str(exc_info.value)
    
    def test_validate_structure_missing_src_directory(self):
        """Тест проверки структуры без директории src."""
        import tempfile
        with tempfile.TemporaryDirectory() as tmpdir:
            src_path = Path(tmpdir) / 'edt_project'
            src_path.mkdir()
            
            # Создаем DT-INF и .project
            dt_inf = src_path / 'DT-INF'
            dt_inf.mkdir()
            
            project_file = src_path / '.project'
            project_file.write_text('<projectDescription/>')
            
            env_vars = {
                'V8_SRC_PATH': str(src_path),
                'V8_DST_PATH': 'report.json'
            }
            converter = ValidationConverter(env_vars, silent=True)
            
            with pytest.raises(ValidationError) as exc_info:
                converter._validate_edt_structure(src_path)
            
            assert 'src' in str(exc_info.value)
    
    def test_validate_structure_missing_metadata_files(self):
        """Тест проверки структуры без файлов метаданных."""
        import tempfile
        with tempfile.TemporaryDirectory() as tmpdir:
            src_path = Path(tmpdir) / 'edt_project'
            src_path.mkdir()
            
            # Создаем DT-INF, .project и src
            dt_inf = src_path / 'DT-INF'
            dt_inf.mkdir()
            
            project_file = src_path / '.project'
            project_file.write_text('<projectDescription/>')
            
            src_dir = src_path / 'src'
            src_dir.mkdir()
            
            env_vars = {
                'V8_SRC_PATH': str(src_path),
                'V8_DST_PATH': 'report.json'
            }
            converter = ValidationConverter(env_vars, silent=True)
            
            with pytest.raises(ValidationError) as exc_info:
                converter._validate_edt_structure(src_path)
            
            error_msg = str(exc_info.value)
            assert 'метаданных' in error_msg or 'Configuration' in error_msg or 'Extension' in error_msg
    
    def test_validate_structure_success_with_old_configuration(self):
        """Тест успешной проверки структуры с Configuration.xml (старая структура)."""
        import tempfile
        with tempfile.TemporaryDirectory() as tmpdir:
            src_path = Path(tmpdir) / 'edt_project'
            src_path.mkdir()
            
            # Создаем полную структуру (старая)
            dt_inf = src_path / 'DT-INF'
            dt_inf.mkdir()
            
            project_file = src_path / '.project'
            project_file.write_text('<projectDescription/>')
            
            src_dir = src_path / 'src'
            src_dir.mkdir()
            
            config_xml = dt_inf / 'Configuration.xml'
            config_xml.write_text('<?xml version="1.0" encoding="UTF-8"?>')
            
            env_vars = {
                'V8_SRC_PATH': str(src_path),
                'V8_DST_PATH': 'report.json'
            }
            converter = ValidationConverter(env_vars, silent=True)
            
            # Не должно быть исключений
            converter._validate_edt_structure(src_path)
    
    def test_validate_structure_success_with_new_configuration(self):
        """Тест успешной проверки структуры с Configuration.mdo (новая структура)."""
        import tempfile
        with tempfile.TemporaryDirectory() as tmpdir:
            src_path = Path(tmpdir) / 'edt_project'
            src_path.mkdir()
            
            # Создаем полную структуру (новая)
            dt_inf = src_path / 'DT-INF'
            dt_inf.mkdir()
            
            project_file = src_path / '.project'
            project_file.write_text('<projectDescription/>')
            
            src_dir = src_path / 'src'
            src_dir.mkdir()
            
            config_dir = src_dir / 'Configuration'
            config_dir.mkdir()
            
            config_mdo = config_dir / 'Configuration.mdo'
            config_mdo.write_text('<?xml version="1.0" encoding="UTF-8"?>')
            
            env_vars = {
                'V8_SRC_PATH': str(src_path),
                'V8_DST_PATH': 'report.json'
            }
            converter = ValidationConverter(env_vars, silent=True)
            
            # Не должно быть исключений
            converter._validate_edt_structure(src_path)
    
    def test_validate_structure_success_with_extension(self):
        """Тест успешной проверки структуры с Extension.xml."""
        import tempfile
        with tempfile.TemporaryDirectory() as tmpdir:
            src_path = Path(tmpdir) / 'edt_project'
            src_path.mkdir()
            
            # Создаем полную структуру
            dt_inf = src_path / 'DT-INF'
            dt_inf.mkdir()
            
            project_file = src_path / '.project'
            project_file.write_text('<projectDescription/>')
            
            src_dir = src_path / 'src'
            src_dir.mkdir()
            
            extension_xml = dt_inf / 'Extension.xml'
            extension_xml.write_text('<?xml version="1.0" encoding="UTF-8"?>')
            
            env_vars = {
                'V8_SRC_PATH': str(src_path),
                'V8_DST_PATH': 'report.json'
            }
            converter = ValidationConverter(env_vars, silent=True)
            
            # Не должно быть исключений
            converter._validate_edt_structure(src_path)
    
    def test_validate_structure_with_src_directory(self):
        """Тест проверки структуры с директорией src и файлами."""
        import tempfile
        with tempfile.TemporaryDirectory() as tmpdir:
            src_path = Path(tmpdir) / 'edt_project'
            src_path.mkdir()
            
            # Создаем полную структуру
            dt_inf = src_path / 'DT-INF'
            dt_inf.mkdir()
            
            project_file = src_path / '.project'
            project_file.write_text('<projectDescription/>')
            
            src_dir = src_path / 'src'
            src_dir.mkdir()
            
            config_dir = src_dir / 'Configuration'
            config_dir.mkdir()
            
            config_mdo = config_dir / 'Configuration.mdo'
            config_mdo.write_text('<?xml version="1.0" encoding="UTF-8"?>')
            
            # Создаем файлы в src
            (src_dir / 'test1.bsl').write_text('// Test file 1')
            (src_dir / 'test2.bsl').write_text('// Test file 2')
            
            env_vars = {
                'V8_SRC_PATH': str(src_path),
                'V8_DST_PATH': 'report.json'
            }
            converter = ValidationConverter(env_vars, silent=True)
            
            # Не должно быть исключений
            converter._validate_edt_structure(src_path)


@pytest.mark.parametrize('directory', [False, True])
@pytest.mark.parametrize('old', [False, True])
@pytest.mark.parametrize('generated,code', [(None, 0), ('', 0), ('fresh', 0), ('partial', 1)])
def test_validation_publishes_only_current_report(tmp_path, monkeypatch, old, generated, code, directory):
    import sys
    from types import SimpleNamespace
    report = tmp_path / ('validation_report.txt' if directory else 'report.txt')
    if old:
        report.write_text('old', encoding='utf-8')
    converter = ValidationConverter({'V8_SRC_PATH': str(tmp_path), 'V8_DST_PATH': str(tmp_path if directory else report)}, silent=True)
    converter.temp_dir = tmp_path
    monkeypatch.setattr(converter, '_validate_edt_structure', lambda path: None)
    monkeypatch.setattr(converter, '_find_edt_tool', lambda: ('edtcli', 'cli'))
    monkeypatch.setattr(converter, '_parse_validation_report', lambda path: None)
    warnings = []
    monkeypatch.setattr(converter, 'log_warning', warnings.append)
    def run(cmd, **kwargs):
        output = Path(cmd[cmd.index('--file') + 1])
        if generated is not None:
            output.write_text(generated, encoding='utf-8')
        return SimpleNamespace(returncode=code, stderr='')
    monkeypatch.setattr(sys.modules[ValidationConverter.__module__], 'run_tool', run)
    if generated is None and code == 0:
        with pytest.raises(Exception):
            converter._do_convert()
    else:
        assert converter._do_convert() == (0 if code == 0 else 1)
    if generated is not None and code == 0:
        assert report.read_text(encoding='utf-8') == generated
    elif old:
        assert report.read_text(encoding='utf-8') == 'old'
    else:
        assert not report.exists()
    retained = list(tmp_path.glob('.edt-report-*/*'))
    if code != 0 and generated is not None:
        assert len(retained) == 1
        assert retained[0].read_text(encoding='utf-8') == generated
        assert any(str(retained[0]) in message for message in warnings)
    else:
        assert retained == []


def test_validation_counts_exact_severity(tmp_path, monkeypatch):
    report = tmp_path / 'levels.tsv'
    levels = ['Значительная', 'Незначительная', ' major ', 'MINOR', 'critical', 'Критическая', 'trivial', 'Тривиальная', 'not_major']
    report.write_text(''.join(f'date\t{level}\tx\n' for level in levels), encoding='utf-8')
    converter = ValidationConverter({}, silent=True)
    messages = []
    monkeypatch.setattr(converter, 'log_info', messages.append)
    converter._parse_validation_report(report)
    assert 'Найдено проблем: 8' in messages
    for label in ('Критических', 'Значительных', 'Незначительных', 'Тривиальных'):
        assert f'  {label}: 2' in messages



def test_report_publication_failure_preserves_previous(tmp_path, monkeypatch):
    import sys
    from types import SimpleNamespace
    report = tmp_path / 'report.txt'
    report.write_text('old', encoding='utf-8')
    converter = ValidationConverter({'V8_SRC_PATH': str(tmp_path), 'V8_DST_PATH': str(report)}, silent=True)
    converter.temp_dir = tmp_path
    monkeypatch.setattr(converter, '_validate_edt_structure', lambda path: None)
    monkeypatch.setattr(converter, '_find_edt_tool', lambda: ('edtcli', 'cli'))
    def run(cmd, **kwargs):
        Path(cmd[cmd.index('--file') + 1]).write_text('fresh', encoding='utf-8')
        return SimpleNamespace(returncode=0, stderr='')
    monkeypatch.setattr(sys.modules[ValidationConverter.__module__], 'run_tool', run)
    def fail(source, target):
        raise PermissionError('publication refused')
    monkeypatch.setattr(Path, 'replace', fail)
    with pytest.raises(PermissionError):
        converter._do_convert()
    assert report.read_text(encoding='utf-8') == 'old'
    retained = list(tmp_path.glob('.edt-report-*/*'))
    assert len(retained) == 1
    assert retained[0].read_text(encoding='utf-8') == 'fresh'
