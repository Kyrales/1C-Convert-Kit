#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Unit-тесты для ProjectEditorDialog (без GUI)
Тестируют логику без открытия окон
"""

import sys
import unittest
import json
import pytest
from pathlib import Path

# Добавляем корень проекта в путь
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from src.gui.project_editor import ProjectEditorDialog
from src.gui.constants import PARAMS_DESC_FILE
from src.gui.sg_import import sg


class TestProjectEditorLogic(unittest.TestCase):
    """Тесты логики ProjectEditorDialog без GUI"""
    
    @classmethod
    def setUpClass(cls):
        """Загружаем описания параметров один раз для всех тестов"""
        cls.params_descriptions = None
        if PARAMS_DESC_FILE.exists():
            with open(PARAMS_DESC_FILE, 'r', encoding='utf-8') as f:
                cls.params_descriptions = json.load(f)
    
    def test_dialog_creation(self):
        """Тест создания диалога"""
        dialog = ProjectEditorDialog(
            params_descriptions=self.params_descriptions,
            mode='add',
            existing_projects=['Project1', 'Project2']
        )
        
        self.assertIsNotNone(dialog)
        self.assertEqual(dialog.mode, 'add')
        self.assertEqual(len(dialog.existing_projects), 2)
    
    def test_get_available_scripts(self):
        """Тест получения списка доступных скриптов"""
        dialog = ProjectEditorDialog(
            params_descriptions=self.params_descriptions,
            mode='add'
        )
        
        scripts = dialog._get_available_scripts()
        
        self.assertIsInstance(scripts, list)
        self.assertGreater(len(scripts), 0)
        self.assertIn('conf2cf', scripts)
        self.assertIn('dp2epf', scripts)
        self.assertIn('ext2cfe', scripts)
    
    def test_get_script_params(self):
        """Тест получения параметров для скрипта"""
        dialog = ProjectEditorDialog(
            params_descriptions=self.params_descriptions,
            mode='add'
        )
        
        params = dialog._get_script_params('conf2cf')
        
        self.assertIsInstance(params, dict)
        self.assertIn('V8_SRC_PATH', params)
        self.assertIn('V8_DST_PATH', params)
        self.assertTrue(params['V8_SRC_PATH']['required'])
        self.assertTrue(params['V8_DST_PATH']['required'])
    
    def test_detect_param_type(self):
        """Тест определения типа параметра"""
        dialog = ProjectEditorDialog(
            params_descriptions=self.params_descriptions,
            mode='add'
        )
        
        # Булев параметр
        bool_type = dialog._detect_param_type(
            'V8_CONF_CLEAN_DST',
            'Если установлена в 1, то отключает чтение'
        )
        self.assertEqual(bool_type, 'boolean')
        
        # Путь к папке
        folder_type = dialog._detect_param_type(
            'V8_TEMP',
            'Путь к каталогу для создания временных файлов'
        )
        self.assertEqual(folder_type, 'path_folder')
        
        # Путь к файлу
        file_type = dialog._detect_param_type(
            'V8_TOOL',
            'Путь к исполняемому файлу 1С:Предприятие 1Cv8.exe'
        )
        self.assertEqual(file_type, 'path_file')

        # У имени ветки есть описание XML-каталога, но само значение не путь.
        branch_type = dialog._detect_param_type(
            'GIT_BRANCH_SRC', self.params_descriptions['common']['GIT_BRANCH_SRC']
        )
        self.assertEqual(branch_type, 'text')

        self.assertEqual(dialog._detect_param_type(
            'EDTCLI_TOOL', self.params_descriptions['common']['EDTCLI_TOOL']
        ), 'path_file')
        self.assertEqual(dialog._detect_param_type(
            'V8_BASE_IB', self.params_descriptions['common']['V8_BASE_IB']
        ), 'text')
        self.assertEqual(dialog._detect_param_type(
            'V8_SRC_PATH', self.params_descriptions['conf2xml']['V8_SRC_PATH']
        ), 'path_mixed')
        self.assertEqual(dialog._detect_param_type(
            'V8_DST_PATH', self.params_descriptions['conf2ib']['V8_DST_PATH']
        ), 'path_folder')

    def test_branch_field_has_no_browse_button(self):
        dialog = ProjectEditorDialog(params_descriptions=self.params_descriptions, mode='add')
        layout, title = dialog._create_layout(script_name='conf2cf')
        window = sg.Window(title, layout, finalize=True)
        try:
            self.assertIn('-VAL_GIT_BRANCH_SRC-', window.AllKeysDict)
            self.assertNotIn('-BROWSE_GIT_BRANCH_SRC-', window.AllKeysDict)
            self.assertIn('-BROWSE_FOLDER_V8_SRC_PATH-', window.AllKeysDict)
        finally:
            window.close()

    def test_mixed_source_offers_file_and_folder_pickers(self):
        dialog = ProjectEditorDialog(params_descriptions=self.params_descriptions, mode='add')
        layout, title = dialog._create_layout(script_name='conf2xml')
        window = sg.Window(title, layout, finalize=True)
        try:
            self.assertIn('-BROWSE_FILE_V8_SRC_PATH-', window.AllKeysDict)
            self.assertIn('-BROWSE_FOLDER_V8_SRC_PATH-', window.AllKeysDict)
        finally:
            window.close()

    def test_rebuild_keeps_checked_values_and_unchecked_state(self):
        dialog = ProjectEditorDialog(params_descriptions=self.params_descriptions, mode='add')
        state = dialog._capture_form_values({
            '-NAME-': 'Project',
            '-CHK_GIT_BRANCH_SRC-': True,
            '-VAL_GIT_BRANCH_SRC-': 'origin/feature/work',
            '-CHK_EDTCLI_TOOL-': False,
            '-VAL_EDTCLI_TOOL-': 'C:/old/1cedtcli.exe',
        })
        self.assertEqual(state['params'], {'GIT_BRANCH_SRC': 'origin/feature/work'})
        layout, title = dialog._create_layout(script_name='conf2cf', saved_values=state)
        window = sg.Window(title, layout, finalize=True)
        try:
            self.assertEqual(window['-VAL_GIT_BRANCH_SRC-'].get(), 'origin/feature/work')
            self.assertFalse(window['-CHK_EDTCLI_TOOL-'].get())
        finally:
            window.close()
    
    def test_validate_project_name_valid(self):
        """Тест валидации корректного имени проекта"""
        dialog = ProjectEditorDialog(
            params_descriptions=self.params_descriptions,
            mode='add',
            existing_projects=['Project1']
        )
        
        is_valid, error = dialog._validate_project_name('NewProject')
        
        self.assertTrue(is_valid)
        self.assertEqual(error, '')
    
    def test_validate_project_name_empty(self):
        """Тест валидации пустого имени"""
        dialog = ProjectEditorDialog(
            params_descriptions=self.params_descriptions,
            mode='add'
        )
        
        is_valid, error = dialog._validate_project_name('')
        
        self.assertFalse(is_valid)
        self.assertIn('пустым', error)
    
    def test_validate_project_name_invalid_chars(self):
        """Тест валидации имени с недопустимыми символами"""
        dialog = ProjectEditorDialog(
            params_descriptions=self.params_descriptions,
            mode='add'
        )
        
        invalid_names = ['Project/Name', 'Project\\Name', 'Project:Name', 
                        'Project*Name', 'Project?Name', 'Project"Name',
                        'Project<Name', 'Project>Name', 'Project|Name']
        
        for name in invalid_names:
            is_valid, error = dialog._validate_project_name(name)
            self.assertFalse(is_valid, f"Name '{name}' should be invalid")
            self.assertIn('недопустимый символ', error)
    
    def test_validate_project_name_duplicate(self):
        """Тест валидации дублирующегося имени"""
        dialog = ProjectEditorDialog(
            params_descriptions=self.params_descriptions,
            mode='add',
            existing_projects=['ExistingProject']
        )
        
        is_valid, error = dialog._validate_project_name('ExistingProject')
        
        self.assertFalse(is_valid)
        self.assertIn('уже существует', error)
    
    def test_sanitize_filename(self):
        """Тест замены пробелов в имени файла"""
        dialog = ProjectEditorDialog(
            params_descriptions=self.params_descriptions,
            mode='add'
        )
        
        result = dialog._sanitize_filename('My Project Name')
        
        self.assertEqual(result, 'My_Project_Name')
        self.assertNotIn(' ', result)
    
    def test_get_param_description(self):
        """Тест получения описания параметра"""
        dialog = ProjectEditorDialog(
            params_descriptions=self.params_descriptions,
            mode='add'
        )
        
        # Специфичный для скрипта параметр
        desc1 = dialog._get_param_description('V8_SRC_PATH', 'conf2cf')
        self.assertIsInstance(desc1, str)
        self.assertGreater(len(desc1), 0)
        
        # Общий параметр
        desc2 = dialog._get_param_description('V8_VERSION', 'conf2cf')
        self.assertIsInstance(desc2, str)
        self.assertGreater(len(desc2), 0)
    
    def test_load_base_env(self):
        """Тест загрузки базового .env файла"""
        dialog = ProjectEditorDialog(
            params_descriptions=self.params_descriptions,
            mode='add'
        )
        
        base_env = dialog._load_base_env()
        
        self.assertIsInstance(base_env, dict)
        # Может быть пустым если нет базового .env


class TestProjectEditorModes(unittest.TestCase):
    """Тесты различных режимов работы диалога"""
    
    @classmethod
    def setUpClass(cls):
        """Загружаем описания параметров"""
        cls.params_descriptions = None
        if PARAMS_DESC_FILE.exists():
            with open(PARAMS_DESC_FILE, 'r', encoding='utf-8') as f:
                cls.params_descriptions = json.load(f)
    
    def test_mode_add(self):
        """Тест режима добавления"""
        dialog = ProjectEditorDialog(
            params_descriptions=self.params_descriptions,
            mode='add'
        )
        
        self.assertEqual(dialog.mode, 'add')
        self.assertEqual(dialog.project_data, {})
    
    def test_mode_edit(self):
        """Тест режима редактирования"""
        project_data = {
            'name': 'TestProject',
            'script': 'conf2cf',
            'env_path': '/path/to/project.env'
        }
        
        dialog = ProjectEditorDialog(
            params_descriptions=self.params_descriptions,
            mode='edit',
            project_data=project_data
        )
        
        self.assertEqual(dialog.mode, 'edit')
        self.assertEqual(dialog.project_data['name'], 'TestProject')
    
    def test_mode_copy(self):
        """Тест режима копирования"""
        project_data = {
            'name': 'OriginalProject',
            'script': 'dp2epf'
        }
        
        dialog = ProjectEditorDialog(
            params_descriptions=self.params_descriptions,
            mode='copy',
            project_data=project_data
        )
        
        self.assertEqual(dialog.mode, 'copy')
        self.assertEqual(dialog.project_data['name'], 'OriginalProject')


if __name__ == '__main__':
    # Запуск тестов с подробным выводом
    unittest.main(verbosity=2)



def test_save_preserves_inherited_required_paths(tmp_path):
    env = tmp_path / 'project.env'
    env.write_text('ScriptName=conf2cf\n', encoding='utf-8')
    dialog = ProjectEditorDialog.__new__(ProjectEditorDialog)
    dialog.project_data = {'env_path': str(env)}
    dialog.base_env_params = {'V8_SRC_PATH': 'base-source', 'V8_DST_PATH': 'base-output.cf'}
    dialog._get_script_params = lambda script: {'V8_SRC_PATH': {'required': True}, 'V8_DST_PATH': {'required': True}}
    values = {'-CHK_V8_SRC_PATH-': True, '-VAL_V8_SRC_PATH-': 'base-source',
              '-CHK_V8_DST_PATH-': True, '-VAL_V8_DST_PATH-': 'base-output.cf'}
    assert dialog._parameters_for_save(values, 'conf2cf') == {'ScriptName': 'conf2cf'}
    values['-VAL_V8_DST_PATH-'] = 'edited.cf'
    assert dialog._parameters_for_save(values, 'conf2cf') == {'ScriptName': 'conf2cf', 'V8_DST_PATH': 'edited.cf'}
    env.write_text('V8_SRC_PATH=base-source\n', encoding='utf-8')
    assert dialog._parameters_for_save(values, 'conf2cf')['V8_SRC_PATH'] == 'base-source'


@pytest.mark.parametrize('mode', ['add', 'copy', 'edit'])
@pytest.mark.parametrize('name', ['.draft', '__draft', '~draft', '  .draft  '])
def test_service_project_names_rejected(mode, name):
    dialog = ProjectEditorDialog.__new__(ProjectEditorDialog)
    dialog.mode = mode
    dialog.existing_projects = []
    dialog.project_data = {'name': 'Original'}
    valid, reason = dialog._validate_project_name(name)
    assert not valid
    assert 'служебными' in reason
    assert dialog.project_data == {'name': 'Original'}


@pytest.mark.parametrize('name', ['_draft', 'Демо', 'My Project'])
def test_normal_project_names_still_allowed(name):
    dialog = ProjectEditorDialog.__new__(ProjectEditorDialog)
    dialog.mode = 'add'
    dialog.existing_projects = []
    assert dialog._validate_project_name(name)[0]


def test_dp_cleanup_remains_boolean_and_explicit_zero_survives_save(tmp_path):
    descriptions = json.loads(PARAMS_DESC_FILE.read_text(encoding='utf-8'))
    dialog = ProjectEditorDialog.__new__(ProjectEditorDialog)
    assert dialog._detect_param_type('V8_DP_CLEAN_DST', descriptions['common']['V8_DP_CLEAN_DST']) == 'boolean'
    env = tmp_path / 'project.env'
    env.write_text('ScriptName=dp2epf\nV8_DP_CLEAN_DST=0\n', encoding='utf-8')
    dialog.project_data = {'env_path': str(env)}
    dialog.base_env_params = {'V8_DP_CLEAN_DST': '1'}
    dialog._get_script_params = lambda script: {'V8_DP_CLEAN_DST': {'required': False}}
    values = {'-CHK_V8_DP_CLEAN_DST-': True, '-VAL_V8_DP_CLEAN_DST-': '0'}
    saved = dialog._parameters_for_save(values, 'dp2epf')
    assert saved['V8_DP_CLEAN_DST'] == '0'


@pytest.mark.parametrize('stored', ['0', ''])
def test_cleanup_override_survives_reopening_real_editor(tmp_path, monkeypatch, stored):
    descriptions = json.loads(PARAMS_DESC_FILE.read_text(encoding='utf-8'))
    dependencies = json.loads((PARAMS_DESC_FILE.parent / 'params_depend.json').read_text(encoding='utf-8'))
    env = tmp_path / 'project.env'
    env.write_text(f'ScriptName=dp2epf\nV8_DP_CLEAN_DST={stored}\n', encoding='utf-8')
    monkeypatch.setattr(ProjectEditorDialog, '_load_base_env', lambda self: {'V8_DP_CLEAN_DST': '1'})
    for _ in range(2):
        dialog = ProjectEditorDialog(descriptions, dependencies, mode='edit',
                                     project_data={'name': 'Demo', 'script': 'dp2epf', 'env_path': str(env)})
        layout, _ = dialog._create_layout()
        window = sg.Window('Regression test', layout, finalize=True)
        try:
            assert window['-CHK_V8_DP_CLEAN_DST-'].get()
            assert (window['-VAL_V8_DP_CLEAN_DST-'].get() or '') == stored
            _, values = window.read(timeout=1)
            saved = dialog._parameters_for_save(values, 'dp2epf')
            assert saved['V8_DP_CLEAN_DST'] == stored
            env.write_text('\n'.join(f'{key}={value}' for key, value in saved.items()) + '\n', encoding='utf-8')
        finally:
            window.close()
