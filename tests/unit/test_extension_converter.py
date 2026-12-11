"""
Unit-тесты для ExtensionConverter.
"""

import pytest
from pathlib import Path

from src.converters.extension.converter import ExtensionConverter
from src.converters.base.converter import ValidationError, SourceType


class TestExtensionConverter:
    """Тесты для конвертера расширений."""
    
    def test_get_output_extension(self):
        """Тест получения расширения выходного файла."""
        env_vars = {
            'V8_SRC_PATH': 'test',
            'V8_DST_PATH': 'test.cfe',
            'V8_EXT_NAME': 'TestExtension'
        }
        converter = ExtensionConverter(env_vars, silent=True)
        assert converter.get_output_extension() == '.cfe'
    
    def test_validate_missing_ext_name(self):
        """Тест валидации без указания имени расширения."""
        import tempfile
        with tempfile.TemporaryDirectory() as tmpdir:
            src_path = Path(tmpdir) / 'test_ext'
            src_path.mkdir()
            
            env_vars = {
                'V8_SRC_PATH': str(src_path),
                'V8_DST_PATH': str(Path(tmpdir) / 'test.cfe')
                # V8_EXT_NAME отсутствует
            }
            converter = ExtensionConverter(env_vars, silent=True)
            
            with pytest.raises(ValidationError) as exc_info:
                converter.validate()
            
            assert 'V8_EXT_NAME' in str(exc_info.value)
    
    def test_validate_wrong_dst_extension(self):
        """Тест валидации с неправильным расширением выходного файла."""
        import tempfile
        with tempfile.TemporaryDirectory() as tmpdir:
            src_path = Path(tmpdir) / 'test_ext'
            src_path.mkdir()
            
            env_vars = {
                'V8_SRC_PATH': str(src_path),
                'V8_DST_PATH': str(Path(tmpdir) / 'test.cf'),  # Должно быть .cfe
                'V8_EXT_NAME': 'TestExtension'
            }
            converter = ExtensionConverter(env_vars, silent=True)
            
            with pytest.raises(ValidationError) as exc_info:
                converter.validate()
            
            assert '.cfe' in str(exc_info.value)
    
    def test_init_attributes(self):
        """Тест инициализации атрибутов конвертера."""
        env_vars = {
            'V8_SRC_PATH': 'test',
            'V8_DST_PATH': 'test.cfe',
            'V8_EXT_NAME': 'TestExtension',
            'V8_BASE_IB': 'C:/Base',
            'V8_BASE_CONFIG': 'C:/Config',
            'V8_CONVERT_TOOL': 'ibcmd'
        }
        converter = ExtensionConverter(env_vars, silent=True)
        
        assert converter.ext_name == 'TestExtension'
        assert converter.base_ib == 'C:/Base'
        assert converter.base_config == 'C:/Config'
        assert converter.convert_tool == 'ibcmd'
    
    def test_init_default_convert_tool(self):
        """Тест инициализации с инструментом по умолчанию."""
        env_vars = {
            'V8_SRC_PATH': 'test',
            'V8_DST_PATH': 'test.cfe',
            'V8_EXT_NAME': 'TestExtension'
        }
        converter = ExtensionConverter(env_vars, silent=True)
        
        assert converter.convert_tool == 'designer'
    
    def test_tools_initialization(self):
        """Тест инициализации инструментов."""
        env_vars = {
            'V8_SRC_PATH': 'test',
            'V8_DST_PATH': 'test.cfe',
            'V8_EXT_NAME': 'TestExtension'
        }
        converter = ExtensionConverter(env_vars, silent=True)
        
        assert converter.v8_tool is not None
        assert converter.ibcmd_tool is not None
        assert converter.edt_tool is not None


class TestExtensionConverterValidation:
    """Тесты валидации параметров ExtensionConverter."""
    
    def test_validate_success_with_cfe_extension(self):
        """Тест успешной валидации с правильным расширением."""
        # Создаем временную директорию для теста
        import tempfile
        with tempfile.TemporaryDirectory() as tmpdir:
            src_path = Path(tmpdir) / 'test_ext'
            src_path.mkdir()
            
            env_vars = {
                'V8_SRC_PATH': str(src_path),
                'V8_DST_PATH': str(Path(tmpdir) / 'output.cfe'),
                'V8_EXT_NAME': 'TestExtension'
            }
            converter = ExtensionConverter(env_vars, silent=True)
            
            # Валидация должна пройти без исключений
            # (кроме проверки типа источника, которая требует DT-INF)
            try:
                converter.validate()
            except ValidationError as e:
                # Ожидаем ошибку о типе источника, но не о параметрах
                assert 'V8_EXT_NAME' not in str(e)
                assert '.cfe' not in str(e)
    
    def test_validate_cfe_extension_case_insensitive(self):
        """Тест валидации с расширением .CFE в верхнем регистре."""
        import tempfile
        with tempfile.TemporaryDirectory() as tmpdir:
            src_path = Path(tmpdir) / 'test_ext'
            src_path.mkdir()
            
            env_vars = {
                'V8_SRC_PATH': str(src_path),
                'V8_DST_PATH': str(Path(tmpdir) / 'output.CFE'),
                'V8_EXT_NAME': 'TestExtension'
            }
            converter = ExtensionConverter(env_vars, silent=True)
            
            # Валидация должна пройти (расширение проверяется без учета регистра)
            try:
                converter.validate()
            except ValidationError as e:
                # Не должно быть ошибки о расширении
                assert '.cfe' not in str(e).lower()


@pytest.mark.parametrize('script', ['ext2xml', 'ext2edt', 'ext2cfe', 'ext2ib'])
def test_extension_rejects_external_processor_xml(tmp_path, script):
    source = tmp_path / 'processor.xml'
    source.write_text('<MetaDataObject><ExternalDataProcessor/></MetaDataObject>')
    converter = ExtensionConverter({'ScriptName': script, 'V8_SRC_PATH': str(source),
                                     'V8_DST_PATH': str(tmp_path / 'output'), 'V8_EXT_NAME': 'Test'}, silent=True)
    with pytest.raises(ValidationError):
        converter._do_convert()


def test_server_binding_must_match_selected_base(tmp_path):
    converter = ExtensionConverter({'ScriptName': 'ext2xml', 'V8_SRC_PATH': str(tmp_path / 'test.cfe'),
        'V8_DST_PATH': str(tmp_path / 'output'), 'V8_CONVERT_TOOL': 'ibcmd',
        'V8_BASE_IB': '/Scluster/Chosen', 'V8_BASE_IB_DB_REF': '/Scluster/Other',
        'V8_BASE_IB_DB_SERVER': 'sql', 'V8_BASE_IB_DB_NAME': 'ChosenSQL'}, silent=True)
    converter.temp_dir = tmp_path
    with pytest.raises(ValidationError):
        converter._convert_from_cfe()


@pytest.mark.parametrize('tool', ['designer', 'ibcmd'])
@pytest.mark.parametrize('server', [False, True])
@pytest.mark.parametrize('script', ['ext2xml', 'ext2edt'])
def test_cfe_export_uses_one_selected_infobase(tmp_path, monkeypatch, tool, server, script):
    import sys
    from types import SimpleNamespace
    from src.converters.base.tools import V8ToolWrapper
    binary = tmp_path / 'tool.exe'
    binary.touch()
    connection = '/Scluster/Chosen' if server else str(tmp_path / 'chosen')
    converter = ExtensionConverter({'ScriptName': script, 'V8_SRC_PATH': str(tmp_path / 'Test.cfe'),
        'V8_DST_PATH': str(tmp_path / 'output'), 'V8_CONVERT_TOOL': tool,
        'V8_BASE_IB': connection, 'V8_BASE_IB_DB_REF': connection,
        'V8_BASE_IB_DB_SERVER': 'chosenSQL', 'V8_BASE_IB_DB_NAME': 'chosenDB',
        'V8_IB_SERVER': 'wrongSQL', 'V8_IB_NAME': 'wrongDB',
        'V8_IB_USER': 'User', 'V8_IB_PWD': 'Password',
        'V8_TOOL': str(binary), 'IBCMD_TOOL': str(binary)}, silent=True)
    converter.temp_dir = tmp_path
    monkeypatch.setattr(converter, '_prepare_base_ib', lambda: connection)
    monkeypatch.setattr(converter.edt_tool, 'is_available', lambda: True)
    commands = []
    def run(cmd, **kwargs):
        commands.append(cmd)
        if '/DumpConfigToFiles' in cmd:
            output = Path(cmd[cmd.index('/DumpConfigToFiles') + 1])
            (output / 'Configuration.xml').write_text('<MetaDataObject><Configuration><Properties><Name>Test</Name><ConfigurationExtensionPurpose>AddOn</ConfigurationExtensionPurpose></Properties></Configuration></MetaDataObject>')
        elif 'export' in cmd:
            (Path(cmd[-1]) / 'Configuration.xml').write_text('<MetaDataObject><Configuration><Properties><Name>Test</Name><ConfigurationExtensionPurpose>AddOn</ConfigurationExtensionPurpose></Properties></Configuration></MetaDataObject>')
        return SimpleNamespace(returncode=0, stderr='', stdout='')
    monkeypatch.setattr(sys.modules[V8ToolWrapper.__module__], 'run_tool', run)
    def importer(**kwargs):
        output = kwargs['edt_project_path']
        output.mkdir()
        (output / '.project').touch()
        (output / 'src').mkdir()
        return 0
    monkeypatch.setattr(converter.edt_tool, 'import_configuration_files_to_edt_project', importer)
    assert converter._convert_from_cfe() == 0
    assert len(commands) == 2
    for command in commands:
        assert not any('wrong' in str(arg) for arg in command)
        if tool == 'ibcmd':
            assert '--user=User' in command and '--password=Password' in command
            if server:
                assert f'--data={tmp_path / "ibcmd_data"}' in command
            if server:
                assert '--db-server=chosenSQL' in command and '--db-name=chosenDB' in command
            else:
                assert f'--db-path={connection}' in command
        else:
            assert 'User' in command or '/NUser' in command
            assert 'Srvr=cluster;Ref=Chosen;' in command if server else any(connection.replace('\\', '/') in str(arg) for arg in command)



def test_ibcmd_load_error_has_no_designer_fallback(tmp_path, monkeypatch):
    import sys
    from types import SimpleNamespace
    from src.converters.base.tools import IbcmdToolWrapper
    tool = tmp_path / 'ibcmd.exe'
    tool.touch()
    wrapper = IbcmdToolWrapper({'IBCMD_TOOL': str(tool), 'V8_IB_SERVER': 'sql', 'V8_IB_NAME': 'db'}, None)
    from src.converters.base.converter import Logger
    wrapper.logger = Logger(silent=True)
    commands = []
    def run(cmd, **kwargs):
        commands.append(cmd)
        return SimpleNamespace(returncode=1, stderr='load failed', stdout='')
    monkeypatch.setattr(sys.modules[IbcmdToolWrapper.__module__], 'run_tool', run)
    with pytest.raises(Exception):
        wrapper.import_config_from_cf(tmp_path, tmp_path / 'test.cfe', extension_name='Test', use_server=True, allow_fallback=False)
    assert len(commands) == 1
    assert 'DESIGNER' not in commands[0]



def test_tool_output_and_designer_log_hide_credentials(capsys):
    from src.converters.base.tools import IbcmdToolWrapper
    from src.converters.base.converter import Logger
    logger = Logger(debug=True)
    IbcmdToolWrapper({'V8_IB_PWD': 'private_ib_password', 'V8_DB_SRV_PWD': 'private_db_password'}, logger)
    logger.error('tool stderr: private_ib_password')
    logger.warning('Designer log: private_db_password')
    logger.debug_msg('stdout: private_ib_password private_db_password')
    output = capsys.readouterr().out
    assert 'private_ib_password' not in output and 'private_db_password' not in output
    assert '***' in output



def test_cfe_cleanup_protects_explicit_ibcmd_data(tmp_path):
    source = tmp_path / 'Test.cfe'
    source.touch()
    output = tmp_path / 'output'
    data = output / 'ibcmd-data'
    data.mkdir(parents=True)
    marker = data / 'state'
    marker.write_text('keep')
    converter = ExtensionConverter({'ScriptName': 'ext2xml', 'V8_SRC_PATH': str(source),
        'V8_DST_PATH': str(output), 'V8_CONVERT_TOOL': 'ibcmd', 'V8_EXT_CLEAN_DST': '1',
        'IBCMD_DATA': str(data)}, silent=True)
    with pytest.raises(ValidationError):
        converter.validate_cleanup()
    assert marker.read_text() == 'keep'
