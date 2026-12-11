"""
Unit-тесты для ConfigurationConverter.
"""

from pathlib import Path
import pytest

from src.converters.configuration.converter import ConfigurationConverter


def test_conf2edt_from_cf_uses_dst_path_as_project_path(tmp_path):
    """Для CF -> EDT V8_DST_PATH используется как путь итогового EDT проекта."""
    src_cf = tmp_path / "demo_otus_edt.cf"
    src_cf.write_text("stub", encoding="utf-8")
    dst_project = tmp_path / "otus_edt"

    env_vars = {
        "ScriptName": "conf2edt",
        "V8_SRC_PATH": str(src_cf),
        "V8_DST_PATH": str(dst_project),
        "V8_TEMP_AFTER_CLEAN": "0",
    }
    converter = ConfigurationConverter(env_vars, silent=True)

    captured = {}

    converter.v8_tool.is_available = lambda: True
    converter.edt_tool.is_available = lambda: True
    converter.v8_tool.create_infobase = lambda ib_connection, log_file: 0
    converter.v8_tool.load_config_from_cf = lambda ib_connection, cf_file, log_file: 0

    def dump_config_to_files(ib_connection, output_dir, log_file):
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "Configuration.xml").write_text("<Configuration/>", encoding="utf-8")
        return 0

    def import_to_edt(xml_source_path, edt_project_path, workspace_path, entity_type):
        captured["edt_project_path"] = edt_project_path
        edt_project_path.mkdir(parents=True, exist_ok=True)
        (edt_project_path / ".project").write_text("stub", encoding="utf-8")
        return 0

    converter.v8_tool.dump_config_to_files = dump_config_to_files
    converter.edt_tool.import_configuration_files_to_edt_project = import_to_edt

    exit_code = converter.convert()

    assert exit_code == 0
    assert captured["edt_project_path"] == dst_project


def test_conf2edt_from_ib_uses_dst_path_as_project_path(tmp_path):
    """Для IB -> EDT V8_DST_PATH используется как путь итогового EDT проекта."""
    src_ib = tmp_path / "demo_ib"
    src_ib.mkdir()
    (src_ib / "1cv8.1cd").write_text("stub", encoding="utf-8")
    dst_project = tmp_path / "otus_edt"

    env_vars = {
        "ScriptName": "conf2edt",
        "V8_SRC_PATH": f"/F{src_ib}",
        "V8_DST_PATH": str(dst_project),
        "V8_TEMP_AFTER_CLEAN": "0",
    }
    converter = ConfigurationConverter(env_vars, silent=True)

    captured = {}

    converter.edt_tool.is_available = lambda: True
    converter.v8_tool.is_available = lambda: True

    def dump_config_to_files(ib_connection, output_dir, log_file):
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "Configuration.xml").write_text("<Configuration/>", encoding="utf-8")
        return 0

    def import_to_edt(xml_source_path, edt_project_path, workspace_path, entity_type):
        captured["edt_project_path"] = edt_project_path
        edt_project_path.mkdir(parents=True, exist_ok=True)
        (edt_project_path / ".project").write_text("stub", encoding="utf-8")
        return 0

    converter.v8_tool.dump_config_to_files = dump_config_to_files
    converter.edt_tool.import_configuration_files_to_edt_project = import_to_edt

    exit_code = converter.convert()

    assert exit_code == 0
    assert captured["edt_project_path"] == dst_project


def test_conf2edt_from_cf_uses_ibcmd_for_intermediate_steps(tmp_path):
    """Для CF -> EDT с V8_CONVERT_TOOL=ibcmd должны использоваться ibcmd create/export."""
    src_cf = tmp_path / "demo_otus_edt.cf"
    src_cf.write_text("stub", encoding="utf-8")
    dst_project = tmp_path / "otus_edt"

    env_vars = {
        "ScriptName": "conf2edt",
        "V8_SRC_PATH": str(src_cf),
        "V8_DST_PATH": str(dst_project),
        "V8_CONVERT_TOOL": "ibcmd",
        "V8_TEMP_AFTER_CLEAN": "0",
    }
    converter = ConfigurationConverter(env_vars, silent=True)

    calls = []

    converter.ibcmd_tool.is_available = lambda: True
    converter.edt_tool.is_available = lambda: True
    converter.v8_tool.is_available = lambda: False
    converter.v8_tool.create_infobase = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("designer create_infobase не должен вызываться"))
    converter.v8_tool.load_config_from_cf = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("designer load_config_from_cf не должен вызываться"))
    converter.v8_tool.dump_config_to_files = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("designer dump_config_to_files не должен вызываться"))

    def create_infobase_with_config(db_path, xml_path=None, cf_file=None):
        calls.append(("create_ib", db_path, xml_path, cf_file))
        return 0

    def export_config_to_files(db_path, output_dir, extension_name=None):
        calls.append(("export_xml", db_path, output_dir, extension_name))
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "Configuration.xml").write_text("<Configuration/>", encoding="utf-8")
        return 0

    def import_to_edt(xml_source_path, edt_project_path, workspace_path, entity_type):
        calls.append(("import_edt", xml_source_path, edt_project_path, workspace_path, entity_type))
        edt_project_path.mkdir(parents=True, exist_ok=True)
        (edt_project_path / ".project").write_text("stub", encoding="utf-8")
        return 0

    converter.ibcmd_tool.create_infobase_with_config = create_infobase_with_config
    converter.ibcmd_tool.import_config_from_cf = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("ibcmd import_config_from_cf не должен вызываться"))
    converter.ibcmd_tool.export_config_to_files = export_config_to_files
    converter.edt_tool.import_configuration_files_to_edt_project = import_to_edt

    exit_code = converter.convert()

    assert exit_code == 0
    assert calls[0][0] == "create_ib"
    assert calls[0][3] == src_cf
    assert calls[1][0] == "export_xml"
    assert calls[2][0] == "import_edt"
    assert calls[2][2] == dst_project

def test_clean_destination_rejects_source_or_workdir_overlap(tmp_path):
    source = tmp_path / 'output' / 'source'
    source.mkdir(parents=True)
    metadata = source / 'Configuration.xml'
    metadata.write_text('<Configuration/>', encoding='utf-8')
    converter = ConfigurationConverter({
        'ScriptName': 'conf2xml', 'V8_SRC_PATH': str(source),
        'V8_DST_PATH': str(source.parent), 'V8_CONF_CLEAN_DST': '1',
        'V8_TEMP': str(tmp_path / 'temp'),
    }, silent=True)

    assert converter.convert() == 1
    assert metadata.read_text(encoding='utf-8') == '<Configuration/>'

def test_ibcmd_export_uses_selected_file_database(tmp_path, monkeypatch):
    from subprocess import CompletedProcess
    from src.converters.base.tools import IbcmdToolWrapper

    converter = ConfigurationConverter({
        'V8_IB_SERVER': 'other-server', 'V8_IB_NAME': 'other-db',
    }, silent=True)
    wrapper = IbcmdToolWrapper(converter.env_vars, converter.logger)
    wrapper.tool_path = tmp_path / 'ibcmd.exe'
    wrapper.tool_path.touch()
    commands = []

    def run(command, **kwargs):
        commands.append(command)
        return CompletedProcess(command, 0, '', '')

    monkeypatch.setattr('src.converters.base.tools.subprocess.run', run)
    db = tmp_path / 'file-db'
    assert wrapper.export_config_to_files(db, tmp_path / 'xml') == 0
    assert f'--db-path={db}' in commands[0]
    assert not any(arg.startswith('--db-server=') for arg in commands[0])

def test_conf2xml_preserves_file_connection_and_rejects_working_directory(tmp_path, monkeypatch):
    from src.converters.base.converter import SourceType

    project = tmp_path / 'project'
    project.mkdir()
    marker = project / 'keep'
    marker.touch()
    db = tmp_path / 'database'
    db.mkdir()
    monkeypatch.chdir(project)
    converter = ConfigurationConverter({
        'ScriptName': 'conf2xml', 'V8_SRC_PATH': f'File="{db}";',
        'V8_DST_PATH': '.', 'V8_CONF_CLEAN_DST': '1',
        'V8_TEMP': str(tmp_path / 'temp'),
    }, silent=True)

    assert converter.detect_source_type() == SourceType.FILE_IB
    assert converter.convert() == 1
    assert marker.exists()
    assert not (tmp_path / 'temp').exists()


def test_ibcmd_server_save_preserves_selected_reference_and_db_override(tmp_path, monkeypatch):
    from subprocess import CompletedProcess
    from src.converters.base.tools import IbcmdToolWrapper

    converter = ConfigurationConverter({'V8_IB_SERVER': 'sql-host'}, silent=True)
    wrapper = IbcmdToolWrapper(converter.env_vars, converter.logger)
    wrapper.tool_path = tmp_path / 'ibcmd.exe'
    wrapper.tool_path.touch()
    output = tmp_path / 'module.cfe'
    commands = []

    def run(command, **kwargs):
        commands.append(command)
        output.touch()
        return CompletedProcess(command, 0, '', '')

    monkeypatch.setattr('src.converters.base.tools.subprocess.run', run)
    assert wrapper.save_config(Path('.'), output, 'Module', server_reference='Srvr=cluster;Ref=target;') == 0
    assert '--db-server=sql-host' in commands[0]
    assert '--db-name=target' in commands[0]
    assert commands[0][-2:] == ['--extension', 'Module']
    assert not any(arg.startswith('--db-path=') for arg in commands[0])

def test_incomplete_ibcmd_source_does_not_clear_destination(tmp_path):
    output = tmp_path / 'output'
    output.mkdir()
    existing = output / 'keep.txt'
    existing.touch()
    for source in ('/Scluster', 'Srvr="cluster";Ref="";'):
        converter = ConfigurationConverter({
            'ScriptName': 'conf2xml', 'V8_SRC_PATH': source,
            'V8_DST_PATH': str(output), 'V8_CONF_CLEAN_DST': '1',
            'V8_CONVERT_TOOL': 'ibcmd', 'V8_TEMP': str(tmp_path / 'temp'),
        }, silent=True)
        assert converter.convert() == 1
        assert existing.is_file()


def test_explicit_file_reference_keeps_unc_and_posix_root():
    from src.converters.base.ib_utils import parse_ib_reference

    unc = chr(92) * 2 + 'server' + chr(92) + 'share'
    assert parse_ib_reference('/F' + unc) == (False, '', unc)
    assert parse_ib_reference('/F/tmp/file-db') == (False, '', '/tmp/file-db')
    raw = r'C:\exports\project;Ref=backup'
    assert parse_ib_reference(raw) == (False, '', raw)
    assert parse_ib_reference(f'File="{raw}";') == (False, '', raw)



def test_conf2edt_xml_checks_current_project_before_publication(tmp_path, monkeypatch):
    source = tmp_path / 'xml'
    source.mkdir()
    (source / 'Configuration.xml').write_text('<Configuration/>')
    output = tmp_path / 'result'
    output.mkdir()
    (output / '.project').write_text('old')
    (output / 'src').mkdir()
    (output / 'unrelated.txt').write_text('keep')
    converter = ConfigurationConverter({
        'ScriptName': 'conf2edt', 'V8_SRC_PATH': str(source),
        'V8_DST_PATH': str(output), 'V8_TEMP_AFTER_CLEAN': '0',
    }, silent=True)
    converter.temp_dir = tmp_path / 'work'
    converter.temp_dir.mkdir()
    monkeypatch.setattr(converter.edt_tool, 'is_available', lambda: True)
    monkeypatch.setattr(converter.edt_tool, 'import_configuration_files_to_edt_project', lambda **kwargs: 0)
    import pytest
    with pytest.raises(Exception):
        converter._convert_from_xml()
    assert (output / '.project').read_text() == 'old'
    def import_project(**kwargs):
        project = kwargs['edt_project_path']
        project.mkdir(parents=True, exist_ok=True)
        (project / '.project').write_text('fresh')
        (project / 'src').mkdir()
        (project / 'src/Object.mdo').write_text('object')
        return 0
    monkeypatch.setattr(converter.edt_tool, 'import_configuration_files_to_edt_project', import_project)
    assert converter._convert_from_xml() == 0
    assert (output / '.project').read_text() == 'fresh'
    assert (output / 'src/Object.mdo').is_file()
    assert (output / 'unrelated.txt').read_text() == 'keep'



def test_conf2edt_xml_cleanup_rejects_source_overlap(tmp_path, monkeypatch):
    import pytest
    source = tmp_path / 'xml'
    source.mkdir()
    marker = source / 'Configuration.xml'
    marker.write_text('<Configuration/>')
    for destination in (source, tmp_path):
        converter = ConfigurationConverter({
            'ScriptName': 'conf2edt', 'V8_SRC_PATH': str(source),
            'V8_DST_PATH': str(destination), 'V8_CONF_CLEAN_DST': '1',
        }, silent=True)
        converter.temp_dir = tmp_path / 'work'
        monkeypatch.setattr(converter.edt_tool, 'is_available', lambda: True)
        with pytest.raises(Exception):
            converter._convert_from_xml()
        assert marker.is_file()



def test_publish_failure_preserves_previous_project(tmp_path, monkeypatch):
    import shutil
    import pytest
    output = tmp_path / 'output'
    output.mkdir()
    (output / 'old.txt').write_text('old')
    fresh = tmp_path / 'fresh'
    fresh.mkdir()
    (fresh / 'new.txt').write_text('new')
    converter = ConfigurationConverter({'V8_DST_PATH': str(output), 'V8_CONF_CLEAN_DST': '1'}, silent=True)
    monkeypatch.setattr(converter, '_check_cleanup', lambda *args: None)
    def fail(*args, **kwargs):
        raise OSError('disk error')
    monkeypatch.setattr(shutil, 'copytree', fail)
    with pytest.raises(OSError):
        converter._publish_directory(fresh, output, 'V8_CONF_CLEAN_DST')
    assert (output / 'old.txt').read_text() == 'old'


def test_clean_publish_replaces_file_directory_collision(tmp_path, monkeypatch):
    output = tmp_path / 'output'
    output.mkdir()
    (output / 'src').write_text('old file')
    fresh = tmp_path / 'fresh'
    (fresh / 'src').mkdir(parents=True)
    (fresh / 'src/object.mdo').touch()
    converter = ConfigurationConverter({'V8_DST_PATH': str(output), 'V8_CONF_CLEAN_DST': '1'}, silent=True)
    monkeypatch.setattr(converter, '_check_cleanup', lambda *args: None)
    converter._publish_directory(fresh, output, 'V8_CONF_CLEAN_DST')
    assert (output / 'src/object.mdo').is_file()



def test_publish_into_current_directory_preserves_cwd(tmp_path, monkeypatch):
    output = tmp_path / 'output'
    output.mkdir()
    generated = tmp_path / 'generated'
    (generated / 'src').mkdir(parents=True)
    (generated / 'src/new.mdo').write_text('new')
    (output / 'keep.txt').write_text('keep')
    monkeypatch.chdir(output)
    converter = ConfigurationConverter({}, silent=True)
    converter._publish_directory(generated, Path('.'))
    assert Path.cwd() == output
    assert (output / 'src/new.mdo').read_text() == 'new'
    assert (output / 'keep.txt').read_text() == 'keep'
    assert not list(output.rglob('.convert-*'))


def test_current_directory_publication_rolls_back(tmp_path, monkeypatch):
    import shutil
    import pytest
    output = tmp_path / 'output'
    output.mkdir()
    generated = tmp_path / 'generated'
    generated.mkdir()
    for name in ('a', 'b'):
        (output / name).write_text('old')
        (generated / name).write_text('new')
    copy = shutil.copy2
    def fail_second(source, target):
        if source.name == 'b':
            raise OSError('disk failure')
        return copy(source, target)
    monkeypatch.setattr(shutil, 'copy2', fail_second)
    monkeypatch.chdir(output)
    converter = ConfigurationConverter({}, silent=True)
    with pytest.raises(OSError):
        converter._publish_directory(generated, Path('.'))
    assert all((output / name).read_text() == 'old' for name in ('a', 'b'))



def test_publication_cancellation_rolls_back(tmp_path, monkeypatch):
    import sys
    import pytest
    output = tmp_path / 'output'
    output.mkdir()
    generated = tmp_path / 'generated'
    generated.mkdir()
    for name in ('a', 'b'):
        (output / name).write_text('old')
        (generated / name).write_text('new')
    converter = ConfigurationConverter({}, silent=True)
    calls = []
    def cancel():
        calls.append(1)
        if len(calls) == 5:
            assert (output / 'a').read_text() == 'new'
            raise RuntimeError('cancelled')
    from src.converters.base.converter import BaseConverter
    monkeypatch.setattr(sys.modules[BaseConverter.__module__], 'check_conversion_cancelled', cancel)
    with pytest.raises(RuntimeError, match='cancelled'):
        converter._publish_directory(generated, output)
    assert all((output / name).read_text() == 'old' for name in ('a', 'b'))


def test_failed_publish_and_restore_retains_backup(tmp_path, monkeypatch):
    import pytest
    output = tmp_path / 'output'
    output.mkdir()
    (output / 'old.txt').write_text('old')
    generated = tmp_path / 'generated'
    generated.mkdir()
    (generated / 'new.txt').touch()
    converter = ConfigurationConverter({'V8_CONF_CLEAN_DST': '1'}, silent=True)
    monkeypatch.setattr(converter, '_check_cleanup', lambda *args: None)
    rename = Path.rename
    def fail(source, target):
        if source.name in ('candidate', 'previous'):
            output.mkdir(exist_ok=True)
            raise PermissionError('blocked')
        return rename(source, target)
    monkeypatch.setattr(Path, 'rename', fail)
    with pytest.raises(PermissionError):
        converter._publish_directory(generated, output, 'V8_CONF_CLEAN_DST')
    backups = list(tmp_path.glob('.convert-publish-*/previous/old.txt'))
    assert len(backups) == 1 and backups[0].read_text() == 'old'


@pytest.mark.parametrize('before_creation', [True, False])
def test_failed_merge_removes_previously_absent_output(tmp_path, monkeypatch, before_creation):
    import sys
    from src.converters.base.converter import BaseConverter
    converter = ConfigurationConverter({}, silent=True)
    generated = tmp_path / 'generated'
    generated.mkdir()
    (generated / 'object').write_bytes(b'new')
    output = tmp_path / 'output'
    if before_creation:
        def cancel():
            raise RuntimeError('cancelled')
        monkeypatch.setattr(sys.modules[BaseConverter.__module__], 'check_conversion_cancelled', cancel)
    else:
        def fail(*args):
            raise OSError('merge failure')
        monkeypatch.setattr(converter, '_merge_directory_in_place', fail)
    with pytest.raises((RuntimeError, OSError)):
        converter._publish_directory(generated, output)
    assert not output.exists()


@pytest.mark.parametrize('clean', ['0', '1'])
@pytest.mark.parametrize('existed', [True, False])
def test_cancel_after_final_move_restores_destination(tmp_path, monkeypatch, clean, existed):
    import sys
    from src.converters.base.converter import BaseConverter
    converter = ConfigurationConverter({'V8_CONF_CLEAN_DST': clean}, silent=True)
    monkeypatch.setattr(converter, '_check_cleanup', lambda *args: None)
    generated = tmp_path / 'generated'
    generated.mkdir()
    (generated / 'new.txt').write_bytes(b'new')
    output = tmp_path / 'output'
    if existed:
        output.mkdir()
        (output / 'old.txt').write_bytes(b'old')
    cancelled = False
    rename, replace = Path.rename, Path.replace
    def moved(source, target):
        nonlocal cancelled
        result = rename(source, target)
        if source.name == 'candidate':
            cancelled = True
        return result
    def replaced(source, target):
        nonlocal cancelled
        result = replace(source, target)
        if source.name.startswith('.convert-file-'):
            cancelled = True
        return result
    def check():
        if cancelled:
            raise RuntimeError('cancelled')
    monkeypatch.setattr(Path, 'rename', moved)
    monkeypatch.setattr(Path, 'replace', replaced)
    monkeypatch.setattr(sys.modules[BaseConverter.__module__], 'check_conversion_cancelled', check)
    with pytest.raises(RuntimeError, match='cancelled'):
        converter._publish_directory(generated, output, 'V8_CONF_CLEAN_DST')
    if existed:
        assert {p.name: p.read_bytes() for p in output.iterdir()} == {'old.txt': b'old'}
    else:
        assert not output.exists()


def test_backup_creation_failure_does_not_leave_empty_file(tmp_path, monkeypatch):
    output, generated = tmp_path / 'output', tmp_path / 'generated'
    output.mkdir()
    generated.mkdir()
    for folder, content in ((output, b'old'), (generated, b'new')):
        for name in ('one.txt', 'two.txt'):
            (folder / name).write_bytes(content)
    converter = ConfigurationConverter({}, silent=True)
    replace = Path.replace
    def blocked(source, target):
        if source == output / 'two.txt':
            raise PermissionError('file locked')
        return replace(source, target)
    monkeypatch.setattr(Path, 'replace', blocked)
    with pytest.raises(PermissionError):
        converter._publish_directory(generated, output)
    assert {p.name: p.read_bytes() for p in output.iterdir()} == {'one.txt': b'old', 'two.txt': b'old'}
