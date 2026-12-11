#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Тесты для функции load_env_file с поддержкой BOM и различных кодировок
"""

import os
import sys
from pathlib import Path
import tempfile
import pytest

# Добавляем корневую директорию проекта в sys.path
_SCRIPT_DIR = Path(__file__).parent.parent.parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

from src.core.convert import load_env_file  # type: ignore


class TestEnvFileLoading:
    """Тесты загрузки .env файлов с различными кодировками"""
    
    def test_load_utf8_without_bom(self):
        """Тест чтения UTF-8 файла без BOM"""
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', suffix='.env', delete=False) as f:
            f.write('ScriptName=conf2cf\n')
            f.write('V8_DST_PATH=C:\\output\\test.cf\n')
            f.write('# Комментарий\n')
            f.write('V8_VERSION=8.3.27.1989\n')
            temp_path = f.name
        
        try:
            result = load_env_file(temp_path, silent=True)
            
            assert result is not None
            assert result['ScriptName'] == 'conf2cf'
            assert result['V8_DST_PATH'] == 'C:\\output\\test.cf'
            assert result['V8_VERSION'] == '8.3.27.1989'
            assert '# Комментарий' not in result
        finally:
            Path(temp_path).unlink()
    
    def test_load_utf8_with_bom(self):
        """Тест чтения UTF-8 файла с BOM"""
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8-sig', suffix='.env', delete=False) as f:
            f.write('ScriptName=dp2epf\n')
            f.write('V8_DST_PATH=D:\\projects\\output\n')
            temp_path = f.name
        
        try:
            result = load_env_file(temp_path, silent=True)
            
            assert result is not None
            assert result['ScriptName'] == 'dp2epf'
            assert result['V8_DST_PATH'] == 'D:\\projects\\output'
        finally:
            Path(temp_path).unlink()
    
    def test_load_cp1251_encoding(self):
        """Тест чтения файла в кодировке CP1251"""
        with tempfile.NamedTemporaryFile(mode='w', encoding='cp1251', suffix='.env', delete=False) as f:
            f.write('ScriptName=ext2cfe\n')
            f.write('V8_DST_PATH=C:\\Проекты\\расширение.cfe\n')
            temp_path = f.name
        
        try:
            result = load_env_file(temp_path, silent=True)
            
            assert result is not None
            assert result['ScriptName'] == 'ext2cfe'
            assert 'V8_DST_PATH' in result
        finally:
            Path(temp_path).unlink()
    
    def test_load_with_quotes(self):
        """Тест чтения значений в кавычках"""
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', suffix='.env', delete=False) as f:
            f.write('ScriptName="conf2cf"\n')
            f.write("V8_DST_PATH='C:\\output\\test.cf'\n")
            f.write('V8_VERSION=8.3.27.1989\n')
            temp_path = f.name
        
        try:
            result = load_env_file(temp_path, silent=True)
            
            assert result is not None
            assert result['ScriptName'] == 'conf2cf'
            assert result['V8_DST_PATH'] == 'C:\\output\\test.cf'
            assert result['V8_VERSION'] == '8.3.27.1989'
        finally:
            Path(temp_path).unlink()
    
    def test_load_with_comments(self):
        """Тест игнорирования комментариев"""
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', suffix='.env', delete=False) as f:
            f.write('# Это комментарий\n')
            f.write('ScriptName=conf2cf\n')
            f.write('# Еще комментарий\n')
            f.write('V8_DST_PATH=C:\\output\n')
            temp_path = f.name
        
        try:
            result = load_env_file(temp_path, silent=True)
            
            assert result is not None
            assert len(result) == 2
            assert result['ScriptName'] == 'conf2cf'
            assert result['V8_DST_PATH'] == 'C:\\output'
        finally:
            Path(temp_path).unlink()
    
    def test_load_empty_lines(self):
        """Тест игнорирования пустых строк"""
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', suffix='.env', delete=False) as f:
            f.write('\n')
            f.write('ScriptName=conf2cf\n')
            f.write('\n')
            f.write('V8_DST_PATH=C:\\output\n')
            f.write('\n')
            temp_path = f.name
        
        try:
            result = load_env_file(temp_path, silent=True)
            
            assert result is not None
            assert len(result) == 2
        finally:
            Path(temp_path).unlink()
    
    def test_load_nonexistent_file(self):
        """Тест обработки несуществующего файла"""
        result = load_env_file('/nonexistent/path/file.env', silent=True)
        
        assert result is None
    
    def test_load_with_spaces(self):
        """Тест обработки пробелов вокруг ключей и значений"""
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', suffix='.env', delete=False) as f:
            f.write('  ScriptName  =  conf2cf  \n')
            f.write('V8_DST_PATH=  C:\\output  \n')
            temp_path = f.name
        
        try:
            result = load_env_file(temp_path, silent=True)
            
            assert result is not None
            assert result['ScriptName'] == 'conf2cf'
            assert result['V8_DST_PATH'] == 'C:\\output'
        finally:
            Path(temp_path).unlink()
    
    def test_load_multiline_value(self):
        """Тест обработки значений с символом = внутри"""
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', suffix='.env', delete=False) as f:
            f.write('ScriptName=conf2cf\n')
            f.write('V8_COMMAND=/C "echo test=value"\n')
            temp_path = f.name
        
        try:
            result = load_env_file(temp_path, silent=True)
            
            assert result is not None
            assert result['ScriptName'] == 'conf2cf'
            assert result['V8_COMMAND'] == '/C "echo test=value"'
        finally:
            Path(temp_path).unlink()

def test_project_env_conflict_blocks_project_api(tmp_path, capsys):
    from src.core.convert import run_conversion
    project = tmp_path / 'project.env'
    project.write_text('ScriptName=conf2xml', encoding='utf-8')
    (tmp_path / '.env').write_text('invalid', encoding='utf-8')

    assert run_conversion([str(project)], project_dir=tmp_path) == 1
    assert 'project.env' in capsys.readouterr().out
    assert (tmp_path / '.env').read_text() == 'invalid'

@pytest.mark.parametrize('select_file', [False, True])
def test_cli_rejects_multiple_project_env_before_reading(tmp_path, select_file):
    import subprocess

    project = tmp_path / 'project.env'
    project.write_bytes(b'ScriptName=conf2xml')
    (tmp_path / '.env').write_bytes(b'invalid')
    cli = _SCRIPT_DIR / 'src' / 'core' / 'convert.py'
    result = subprocess.run(
        [sys.executable, str(cli), '--env', str(project if select_file else tmp_path)],
        capture_output=True, env={**os.environ, 'PYTHONIOENCODING': 'utf-8'},
    )
    assert result.returncode == 1
    assert b'project.env' in result.stdout
    assert 'должен быть один .env' in result.stdout.decode('utf-8')
    assert project.read_bytes() == b'ScriptName=conf2xml'


@pytest.mark.parametrize('second', ['same', 'different'])
def test_base_env_rejects_duplicate_keys(tmp_path, second):
    from src.core.convert import load_base_env
    (tmp_path / 'a.env').write_text('KEY=same\n', encoding='utf-8')
    (tmp_path / 'b.env').write_text(f'KEY={second}\n', encoding='utf-8')
    with pytest.raises(ValueError) as error:
        load_base_env(tmp_path, silent=True)
    assert 'KEY' in str(error.value)
    assert 'a.env' in str(error.value) and 'b.env' in str(error.value)
    assert second not in str(error.value)


def test_base_env_combines_disjoint_files(tmp_path):
    from src.core.convert import load_base_env
    (tmp_path / 'a.env').write_text('FIRST=1\n', encoding='utf-8-sig')
    (tmp_path / 'b.env').write_text('SECOND=2\n', encoding='cp1251')
    values, sources = load_base_env(tmp_path, silent=True)
    assert values == {'FIRST': '1', 'SECOND': '2'}
    assert sources == {'FIRST': tmp_path / 'a.env', 'SECOND': tmp_path / 'b.env'}


@pytest.mark.parametrize('selection', ['none', 'root', 'base_file', 'project', 'project_file'])
@pytest.mark.parametrize('batch', [False, True])
def test_base_conflict_blocks_cli_before_conversion(tmp_path, monkeypatch, selection, batch):
    from src.core import convert
    root = tmp_path / 'projects'
    project = root / 'Demo'
    project.mkdir(parents=True)
    first = root / 'a.env'
    first.write_text('KEY=firstsecret\n', encoding='utf-8')
    (root / 'b.env').write_text('KEY=secondsecret\n', encoding='utf-8')
    env = project / 'Demo.env'
    env.write_text('ScriptName=conf2cf\n', encoding='utf-8')
    monkeypatch.setattr(convert, '__file__', str(tmp_path / 'src/core/convert.py'))
    def forbidden(*args, **kwargs):
        pytest.fail('conversion called with conflicting base files')
    monkeypatch.setattr(convert, 'run_conversion', forbidden)
    monkeypatch.setattr(convert, '_run_conversion', forbidden)
    selected = {'none': None, 'root': root, 'base_file': first, 'project': project, 'project_file': env}[selection]
    assert convert._run_project(str(selected) if selected else None, None, False, in_batch=batch) == 1


def test_all_base_files_precede_project_override(tmp_path, monkeypatch):
    from src.core import convert
    root = tmp_path / 'projects'
    project = root / 'Demo'
    project.mkdir(parents=True)
    (root / 'a.env').write_text('FIRST=base\n', encoding='utf-8')
    (root / 'b.env').write_text('SECOND=2\n', encoding='utf-8')
    (project / 'Demo.env').write_text('FIRST=project\n', encoding='utf-8')
    monkeypatch.setattr(convert, '__file__', str(tmp_path / 'src/core/convert.py'))
    seen = []
    def capture(files, *args, **kwargs):
        seen.append(convert.merge_env_files(files, silent=True))
        return 0
    monkeypatch.setattr(convert, 'run_conversion', capture)
    assert convert._run_project(str(project), None, False) == 0
    assert seen == [{'FIRST': 'project', 'SECOND': '2'}]



def test_scanner_inherits_base_script_and_destination(tmp_path, monkeypatch):
    from src.gui import project_scanner
    (tmp_path / 'base.env').write_text('ScriptName=ib2dt\nV8_DST_PATH=result.dt\n', encoding='utf-8')
    project = tmp_path / 'Demo'
    project.mkdir()
    env = project / 'Demo.env'
    env.write_text('V8_SRC_PATH=source\n', encoding='utf-8')
    monkeypatch.setattr(project_scanner, 'PROJECTS_DIR', tmp_path)
    assert project_scanner.ProjectScanner._read_env_data(env) == ('ib2dt', 'result.dt')


def test_editor_warns_on_base_conflict(tmp_path, monkeypatch):
    from src.gui import project_editor
    for name in ('a.env', 'b.env'):
        (tmp_path / name).write_text('KEY=secret\n', encoding='utf-8')
    monkeypatch.setattr(project_editor, 'PROJECTS_DIR', tmp_path)
    messages = []
    monkeypatch.setattr(project_editor.sg, 'popup_error', messages.append)
    editor = project_editor.ProjectEditorDialog.__new__(project_editor.ProjectEditorDialog)
    assert editor._load_base_env() == {}
    assert editor.base_env_error
    assert editor.show() is None
    assert len(messages) == 1 and 'KEY' in messages[0]
    assert 'secret' not in messages[0]



def test_selecting_base_file_keeps_all_disjoint_base_settings(tmp_path, monkeypatch):
    from src.core import convert
    root = tmp_path / 'projects'
    root.mkdir()
    first = root / 'first.env'
    first.write_text('FIRST=1\n', encoding='utf-8')
    (root / 'second.env').write_text('SECOND=2\n', encoding='utf-8')
    monkeypatch.setattr(convert, '__file__', str(tmp_path / 'src/core/convert.py'))
    seen = []
    monkeypatch.setattr(convert, 'run_conversion', lambda files, *a, **k: seen.append(convert.merge_env_files(files)) or 0)
    assert convert._run_project(str(first), None, False) == 0
    assert seen == [{'FIRST': '1', 'SECOND': '2'}]


def test_scanner_keeps_project_visible_on_base_conflict(tmp_path, monkeypatch):
    from src.gui import project_scanner
    for name in ('a.env', 'b.env'):
        (tmp_path / name).write_text('KEY=1\n', encoding='utf-8')
    project = tmp_path / 'Demo'
    project.mkdir()
    env = project / 'Demo.env'
    env.write_text('V8_SRC_PATH=source\n', encoding='utf-8')
    monkeypatch.setattr(project_scanner, 'PROJECTS_DIR', tmp_path)
    assert project_scanner.ProjectScanner._build_project(project, [env], 1) is not None
