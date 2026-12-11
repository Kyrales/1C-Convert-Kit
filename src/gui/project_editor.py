#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Диалог редактирования проекта
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .project_scanner import ProjectDict

from .sg_import import sg
from ..core.convert import load_env_file, load_base_env, merge_env_files
from .constants import COLORS, PROJECTS_DIR
from .variable_help import format_variable_help
from .text_shortcuts import handle_control_keypress, install_text_shortcuts, prepare_text_widget
from .project_scanner import ProjectScanner


def copy_selected_help_text(widget: object) -> str:
    """Копирует выделение справки в системный буфер обмена."""
    try:
        selected = widget.get('sel.first', 'sel.last')
    except Exception:
        return 'break'
    widget.clipboard_clear()
    widget.clipboard_append(selected)
    return 'break'


class ProjectEditorDialog:
    """Диалог добавления/изменения/копирования проекта"""
    
    def __init__(
        self, 
        params_descriptions: "dict[str, dict[str, str]] | None",
        params_depend: "dict[str, dict[str, list[str]]] | None" = None,
        mode: str = 'add', 
        project_data: "dict[str, str] | ProjectDict | None" = None,
        existing_projects: "list[str] | None" = None,
        current_group_path: str | None = None,
    ) -> None:
        """
        Args:
            params_descriptions: словарь с описаниями параметров из JSON
            mode: режим работы ('add', 'edit', 'copy')
            project_data: данные проекта для режимов 'edit' и 'copy'
            existing_projects: список существующих проектов для проверки дубликатов
        """
        self.params_descriptions = params_descriptions
        self.params_depend = params_depend
        self.mode = mode
        self.project_data = project_data or {}
        self.existing_projects = existing_projects or []
        self.current_group_path = current_group_path or '/projects'
        self.result: "dict[str, str | dict[str, str]] | None" = None
        self.window: object = None  # type: ignore[assignment]
        
        # Получаем список доступных скриптов
        self.available_scripts: "list[str]" = self._get_available_scripts()
        
        # Загружаем базовый .env если есть
        self.base_env_params: "dict[str, str]" = self._load_base_env()
    
    def _parameters_for_save(self, values: dict[str, object], script: str) -> dict[str, str]:
        params = {'ScriptName': script}
        original = {}
        env_path = self.project_data.get('env_path')
        if env_path:
            original = load_env_file(str(env_path), silent=True) or {}
        for param, info in self._get_script_params(script).items():
            if not values.get(f'-CHK_{param}-'):
                continue
            value = str(values.get(f'-VAL_{param}-') or '')
            inherited = info.get('required', False) and param not in original and value == self.base_env_params.get(param)
            if (value or param == 'V8_DP_CLEAN_DST') and not inherited:
                params[param] = value
        return params

    def _get_available_scripts(self) -> "list[str]":
        """Получает список доступных скриптов из params_descriptions"""
        if not self.params_descriptions:
            return []
        
        scripts = []
        for key in self.params_descriptions.keys():
            if key != 'common':
                scripts.append(key)
        
        return sorted(scripts)
    
    def _load_base_env(self) -> "dict[str, str]":
        """Загружает параметры из базового .env файла"""
        self.base_env_error = None
        self.base_env_sources = {}
        try:
            values, self.base_env_sources = load_base_env(PROJECTS_DIR, silent=True)
        except (OSError, ValueError) as error:
            sg.popup_error(str(error))
            self.base_env_error = str(error)
            return {}
        return values

    def _get_saved_params(self, saved_values: "dict[str, str | dict[str, str]] | None") -> "dict[str, str]":
        if not saved_values:
            return {}
        params_value = saved_values.get('params')
        if isinstance(params_value, dict):
            return {str(k): str(v) for k, v in params_value.items()}
        return {}

    def _capture_form_values(self, values: "dict[str, object]") -> "dict[str, str | dict[str, str]]":
        """Сохраняет значения и состояние флажков при пересоздании окна."""
        enabled = {
            key[5:-1]: '1' if value else '0'
            for key, value in values.items()
            if isinstance(key, str) and key.startswith('-CHK_') and key.endswith('-')
        }
        params = {
            key[5:-1]: str(value or '')
            for key, value in values.items()
            if isinstance(key, str) and key.startswith('-VAL_') and key.endswith('-')
            and enabled.get(key[5:-1]) == '1'

        }
        return {'name': str(values.get('-NAME-', '')), 'params': params, 'enabled': enabled}
    
    def _resolve_convert_tool(
        self,
        project_params: "dict[str, str]",
        saved_values: "dict[str, str | dict[str, str]] | None"
    ) -> str:
        saved_params = self._get_saved_params(saved_values)
        if 'V8_CONVERT_TOOL' in saved_params and saved_params['V8_CONVERT_TOOL']:
            return saved_params['V8_CONVERT_TOOL']
        if 'V8_CONVERT_TOOL' in project_params and project_params['V8_CONVERT_TOOL']:
            return project_params['V8_CONVERT_TOOL']
        base_value = self.base_env_params.get('V8_CONVERT_TOOL', '')
        if base_value:
            return base_value
        return 'designer'
    
    def _is_param_visible(self, param_name: str, script_name: str, convert_tool: str) -> bool:
        if not self.params_depend:
            return True
        
        script_depend = self.params_depend.get('ScriptName', {})
        tool_depend = self.params_depend.get('V8_CONVERT_TOOL', {})
        
        script_params_all: set[str] = set()
        for params in script_depend.values():
            script_params_all.update(params)
        
        tool_params_all: set[str] = set()
        for params in tool_depend.values():
            tool_params_all.update(params)
        
        script_visible = set(script_depend.get(script_name, []))
        tool_visible = set(tool_depend.get(convert_tool, []))
        
        script_ok = param_name not in script_params_all or param_name in script_visible
        tool_ok = param_name not in tool_params_all or param_name in tool_visible
        
        return script_ok and tool_ok
    
    def _get_depend_params(self, script_name: str, convert_tool: str) -> "set[str]":
        if not self.params_depend:
            return set()
        
        depend_params: set[str] = set()
        script_depend = self.params_depend.get('ScriptName', {})
        tool_depend = self.params_depend.get('V8_CONVERT_TOOL', {})
        
        depend_params.update(script_depend.get(script_name, []))
        depend_params.update(tool_depend.get(convert_tool, []))
        
        return depend_params
    
    def _get_depend_tooltip(self, param_name: str, script_name: str, convert_tool: str) -> str:
        if not self.params_depend:
            return ''
        
        reasons: list[str] = []
        script_depend = self.params_depend.get('ScriptName', {})
        tool_depend = self.params_depend.get('V8_CONVERT_TOOL', {})
        
        if param_name in script_depend.get(script_name, []):
            reasons.append(f'ScriptName={script_name}')
        if param_name in tool_depend.get(convert_tool, []):
            reasons.append(f'V8_CONVERT_TOOL={convert_tool}')
        
        if not reasons:
            return ''
        
        return f"Depend - Зависимый от параметра {'; '.join(reasons)}"
    
    def _get_script_params(self, script_name: str) -> "dict[str, dict[str, str | bool]]":
        """
        Получает список параметров для скрипта
        
        Returns:
            dict: {param_name: {'description': str, 'required': bool, 'type': str}}
        """
        if not self.params_descriptions:
            return {}
        
        params = {}
        
        # Добавляем общие параметры
        if 'common' in self.params_descriptions:
            for param, desc in self.params_descriptions['common'].items():
                if param != 'ScriptName':
                    params[param] = {
                        'description': desc,
                        'required': False,
                        'type': self._detect_param_type(param, desc)
                    }
        
        # Добавляем специфичные для скрипта параметры
        if script_name in self.params_descriptions:
            for param, desc in self.params_descriptions[script_name].items():
                params[param] = {
                    'description': desc,
                    'required': param in ['V8_SRC_PATH', 'V8_DST_PATH', 'V8_EXT_NAME'],
                    'type': self._detect_param_type(param, desc)
                }
        
        return params
    
    def _detect_param_type(self, param_name: str, description: str) -> str:
        """
        Определяет тип параметра
        
        Returns:
            str: 'path_file', 'path_folder', 'path_mixed', 'boolean', 'text'
        """
        desc_lower = description.lower()
        
        if param_name in ('V8_CONVERT_TOOL', 'GIT_BRANCH_SRC', 'V8_BASE_IB'):
            return 'text'

        if param_name.endswith('_TOOL'):
            return 'path_file'

        if (param_name in ('V8_SRC_PATH', 'V8_DST_PATH')
                and 'информационной базе' in desc_lower
                and ('/s' in desc_lower or 'серверная' in desc_lower)):
            return 'path_folder'

        if (param_name == 'V8_SRC_PATH'
                and ('каталог' in desc_lower or 'проект' in desc_lower)
                and 'файл' in desc_lower):
            return 'path_mixed'
        
        # Булевы параметры (0 или 1)
        if 'установлена в 1' in desc_lower or 'если установлена' in desc_lower:
            return 'boolean'
        
        # Пути к файлам
        if param_name.endswith('_TOOL') or 'файл' in desc_lower:
            if 'каталог' not in desc_lower and 'папк' not in desc_lower:
                return 'path_file'
        
        # Пути к папкам
        if 'каталог' in desc_lower or 'папк' in desc_lower or param_name.endswith('_PATH'):
            # Исключения - это файлы
            if '.cf' in desc_lower or '.cfe' in desc_lower or '.epf' in desc_lower or '.erf' in desc_lower:
                return 'path_file'
            return 'path_folder'
        
        return 'text'
    
    def _get_param_category(self, param_name: str, script_name: str) -> str:
        """
        Определяет категорию параметра
        
        Returns:
            str: 'common' - общий параметр
                 'special' - специальный параметр проекта (не common)
                 'not_described' - параметр отсутствует в описании
        """
        if not self.params_descriptions:
            return 'not_described'
        
        # Проверяем в common
        if 'common' in self.params_descriptions:
            if param_name in self.params_descriptions['common']:
                return 'common'
        
        # Проверяем в специфичных для скрипта
        if script_name in self.params_descriptions:
            if param_name in self.params_descriptions[script_name]:
                return 'special'
        
        # Параметр не найден в описании
        return 'not_described'
    
    def _validate_project_name(self, name: str) -> "tuple[bool, str]":
        """
        Валидирует имя проекта
        
        Returns:
            tuple: (is_valid, error_message)
        """
        if not name or not name.strip():
            return False, "Наименование не может быть пустым"
        name = name.strip()
        renamed = self.mode != 'edit' or name != self.project_data.get('name', '')
        if renamed and ProjectScanner.is_service_name(name):
            return False, (
                "Имя проекта не может начинаться с '.', '__' или '~': "
                "такие каталоги сканер считает служебными и не показывает в дереве"
            )
        
        # Проверка на недопустимые символы
        invalid_chars = r'/\:*?"<>|'
        for char in invalid_chars:
            if char in name:
                return False, f"Наименование содержит недопустимый символ: {char}"
        
        # Проверка на дубликаты (только для режимов add и copy, или при изменении имени)
        if self.mode in ['add', 'copy']:
            if name in self.existing_projects:
                return False, f"Проект с именем '{name}' уже существует"
        elif self.mode == 'edit':
            original_name = self.project_data.get('name', '')
            if name != original_name and name in self.existing_projects:
                return False, f"Проект с именем '{name}' уже существует"
        
        return True, ""
    
    def _sanitize_filename(self, name: str) -> str:
        """Заменяет пробелы на подчеркивания в имени файла"""
        return name.replace(' ', '_')

    def _get_focused_widget(self):
        """Возвращает активный Tk-виджет поля ввода, если он доступен."""
        if not self.window:
            return None
        try:
            focused_element = self.window.find_element_with_focus()  # type: ignore[attr-defined]
        except Exception:
            return None
        if focused_element and hasattr(focused_element, 'Widget'):  # type: ignore[attr-defined]
            return focused_element.Widget  # type: ignore[attr-defined]
        return None

    def _invoke_widget_action(self, sequence: str) -> bool:
        """Передает действие нативному Tk-виджету для стандартной работы буфера обмена."""
        widget = self._get_focused_widget()
        if widget is None:
            return False
        try:
            _ = widget.focus_set()
            if sequence == '<<Undo>>' and hasattr(widget, '_convert_kit_entry_history'):
                widget._convert_kit_entry_history.undo()
                return True
            _ = widget.event_generate(sequence)
            return True
        except Exception:
            return False

    def _select_all_in_focused_widget(self) -> bool:
        """Выделяет весь текст в активном поле стандартным для Tk способом."""
        widget = self._get_focused_widget()
        if widget is None:
            return False
        try:
            _ = widget.focus_set()
            if hasattr(widget, 'select_range'):
                _ = widget.select_range(0, 'end')
                if hasattr(widget, 'icursor'):
                    _ = widget.icursor('end')
            else:
                _ = widget.event_generate('<<SelectAll>>')
            return True
        except Exception:
            return False

    def _handle_control_keypress(self, event):
        return handle_control_keypress(event)

    def _prepare_input_widget(self, widget) -> None:
        """Сохраняет совместимость с проверками поля ввода."""
        prepare_text_widget(widget)
    
    def _create_layout(
        self,
        script_name: str | None = None,
        saved_values: "dict[str, str | dict[str, str]] | None" = None
    ) -> "tuple[list[list[object]], str]":
        """Создает layout диалога"""
        # Заголовок окна
        if self.mode == 'add':
            title = 'Добавить проект'
        elif self.mode == 'edit':
            title = 'Изменить проект'
        else:  # copy
            title = 'Копировать проект'
        
        # Получаем данные проекта
        current_name = self.project_data.get('name', '')
        current_script = script_name or self.project_data.get('script', self.available_scripts[0] if self.available_scripts else '')
        
        # Загружаем параметры проекта из .env если режим edit или copy
        project_params = {}
        if self.mode in ['edit', 'copy'] and 'env_path' in self.project_data:
            try:
                project_params = load_env_file(self.project_data['env_path'], silent=True) or {}
            except:
                pass
        
        saved_params = self._get_saved_params(saved_values)
        saved_enabled = saved_values.get('enabled', {}) if saved_values else {}
        convert_tool = self._resolve_convert_tool(project_params, saved_values)
        
        # Получаем параметры для выбранного скрипта
        script_params = self._get_script_params(current_script)
        
        depend_params = self._get_depend_params(current_script, convert_tool)
        
        # Сортируем параметры: обязательные, включенные, выключенные
        required_params = []
        enabled_params = []
        disabled_params = []
        
        for param, info in script_params.items():
            if not self._is_param_visible(param, current_script, convert_tool):
                continue
            
            if isinstance(saved_enabled, dict) and param in saved_enabled:
                param_enabled = saved_enabled[param] == '1'
            else:
                param_enabled = param in project_params or param in saved_params
            
            if info['required']:
                required_params.append((param, info, param_enabled))
            elif param_enabled:
                enabled_params.append((param, info, param_enabled))
            else:
                disabled_params.append((param, info, param_enabled))
        
        def param_sort_key(item: "tuple[str, dict[str, str | bool], bool]") -> "tuple[int, int, str]":
            param_name = item[0]
            category = self._get_param_category(param_name, current_script)
            category_rank = 0 if category == 'special' else 2
            tool_rank = 1 if param_name == 'V8_CONVERT_TOOL' else 2
            return (category_rank, tool_rank, param_name)
        
        required_params.sort(key=param_sort_key)
        enabled_params.sort(key=param_sort_key)
        disabled_params.sort(key=param_sort_key)
        
        all_params = required_params + enabled_params + disabled_params
        
        # Layout
        layout = []
        
        # Контекстное меню для поддержки Ctrl+C/V/X/A
        right_click_menu = ['', ['Копировать', 'Вставить', 'Вырезать', 'Выделить все', '---', 'Отменить']]
        
        # Обязательные поля
        layout.append([
            sg.Text('Текущая папка:', size=(20, 1), text_color=COLORS['primary'], background_color=COLORS['bg']),
            sg.Text(self.current_group_path, size=(60, 1), text_color=COLORS['text'], background_color=COLORS['bg'])
        ])

        layout.append([
            sg.Text('Наименование:', size=(20, 1), text_color=COLORS['text'], background_color=COLORS['bg']),
            sg.Input(current_name, key='-NAME-', size=(60, 1), 
                    background_color=COLORS['bg_secondary'], text_color=COLORS['text'],
                    right_click_menu=right_click_menu)
        ])
        
        layout.append([
            sg.Text('Скрипт:', size=(20, 1), text_color=COLORS['text'], background_color=COLORS['bg']),
            sg.Combo(self.available_scripts, default_value=current_script, key='-SCRIPT-', 
                    size=(58, 1), readonly=True, enable_events=True,
                    background_color=COLORS['bg_secondary'], text_color=COLORS['text'])
        ])
        
        layout.append([sg.HorizontalSeparator(color=COLORS['primary'])])
        
        # Заголовок для параметров
        layout.append([
            sg.Text('Параметры проекта:', text_color=COLORS['primary'], 
                   background_color=COLORS['bg'], font=('Consolas', 10, 'bold')),
            sg.Button('Переменные %', key='-VARIABLE_HELP-')
        ])
        
        # Создаем колонку с прокруткой для параметров
        params_column = []
        
        for param, info, is_enabled in all_params:
            param_value = saved_params.get(param, project_params.get(param, self.base_env_params.get(param, '') if info['required'] else ''))
            is_required = info['required']
            param_type = info['type']
            
            # Получаем значение из базового .env для информации
            base_value = self.base_env_params.get(param, '')
            
            # Определяем отображаемое значение:
            # - Если чекбокс включен или обязательный параметр - показываем значение из проекта
            # - Если чекбокс выключен и есть значение в base_env - показываем его с пометкой
            if is_enabled or is_required:
                display_value = param_value
            else:
                if param == 'V8_CONVERT_TOOL':
                    display_value = base_value or convert_tool
                else:
                    display_value = f"{base_value} ({self.base_env_sources[param].name})" if base_value else ''
            
            # Определяем категорию параметра для маркера
            param_category = self._get_param_category(param, current_script)
            
            # Чекбокс (для обязательных - disabled)
            checkbox = sg.Checkbox('', key=f'-CHK_{param}-', default=is_enabled or is_required,
                                  disabled=is_required, enable_events=True,
                                  background_color=COLORS['bg'])
            
            # Маркер категории параметра (S - special, N - not described)
            marker_elements = []
            if param in depend_params:
                depend_tooltip = self._get_depend_tooltip(param, current_script, convert_tool)
                marker = sg.Text('D', size=(2, 1), text_color=COLORS['accent'], 
                               background_color=COLORS['bg'], font=('Consolas', 10, 'bold'),
                               tooltip=depend_tooltip or 'Depend - зависимый от параметра')
                marker_elements.append(marker)
            elif param_category == 'special':
                marker = sg.Text('S', size=(2, 1), text_color=COLORS['cyan'], 
                               background_color=COLORS['bg'], font=('Consolas', 10, 'bold'),
                               tooltip='Special - специальная настройка проекта')
                marker_elements.append(marker)
            elif param_category == 'not_described':
                marker = sg.Text('N', size=(2, 1), text_color=COLORS['yellow'], 
                               background_color=COLORS['bg'], font=('Consolas', 10, 'bold'),
                               tooltip='Not described - параметр отсутствует в описании')
                marker_elements.append(marker)
            else:
                # Для common параметров - пустое место
                marker = sg.Text('', size=(2, 1), background_color=COLORS['bg'])
                marker_elements.append(marker)
            
            # Метка параметра (без tooltip, будет кнопка ?)
            label = sg.Text(f'{param}:', size=(25, 1), text_color=COLORS['text'], 
                          background_color=COLORS['bg'])
            
            # Поле ввода в зависимости от типа
            # Цвет фона для disabled полей - темнее
            disabled_bg = COLORS['bg']  # Темный фон для недоступных полей
            enabled_bg = COLORS['bg_secondary']  # Светлее для доступных
            
            # Цвет текста для информационных значений из base_env
            text_color = COLORS['text'] if (is_enabled or is_required) else COLORS['text_dim']
            
            # Контекстное меню для поддержки Ctrl+C/V/X/A
            right_click_menu = ['', ['Копировать', 'Вставить', 'Вырезать', 'Выделить все', '---', 'Отменить']]
            
            if param == 'V8_CONVERT_TOOL':
                input_field = sg.Combo(['designer', 'ibcmd'], default_value=display_value or convert_tool, 
                                      key=f'-VAL_{param}-', size=(45, 1), readonly=True, enable_events=True,
                                      background_color=enabled_bg if (is_enabled or is_required) else disabled_bg,
                                      text_color=text_color,
                                      disabled=not (is_enabled or is_required),
                                      metadata={'base_value': base_value})
            elif param_type == 'boolean':
                explicit = param in project_params or param in saved_params
                preserve_blank = param == 'V8_DP_CLEAN_DST' and explicit and display_value == ''
                choices = ['', '0', '1'] if preserve_blank else ['0', '1']
                input_field = sg.Combo(choices, default_value=display_value if preserve_blank else display_value or '0',
                                      key=f'-VAL_{param}-', size=(45, 1), readonly=True,
                                      background_color=enabled_bg if (is_enabled or is_required) else disabled_bg,
                                      text_color=text_color,
                                      disabled=not (is_enabled or is_required),
                                      metadata={'base_value': base_value})
            else:
                input_field = sg.Input(display_value, key=f'-VAL_{param}-', size=(45, 1),
                                      background_color=enabled_bg if (is_enabled or is_required) else disabled_bg,
                                      text_color=text_color,
                                      disabled=not (is_enabled or is_required),
                                      enable_events=False,
                                      right_click_menu=right_click_menu,
                                      metadata={'base_value': base_value})
            
            # Кнопка помощи "?" с описанием параметра
            help_btn = sg.Button('?', key=f'-HELP_{param}-', size=(2, 1),
                                button_color=(COLORS['primary'], COLORS['bg']),
                                tooltip='Показать описание параметра')
            
            # Кнопка выбора для путей
            if param_type in ['path_file', 'path_folder']:
                browse_btn = sg.Button('...', key=f'-BROWSE_{param}-', size=(3, 1),
                                      button_color=(COLORS['text'], COLORS['bg_secondary']),
                                      disabled=not (is_enabled or is_required),
                                      metadata={'type': param_type})  # Сохраняем тип для обработки
                params_column.append([checkbox] + marker_elements + [label, input_field, help_btn, browse_btn])
            elif param_type == 'path_mixed':
                file_btn = sg.Button('Ф', key=f'-BROWSE_FILE_{param}-', size=(2, 1),
                                     tooltip='Выбрать файл', disabled=not (is_enabled or is_required))
                folder_btn = sg.Button('П', key=f'-BROWSE_FOLDER_{param}-', size=(2, 1),
                                       tooltip='Выбрать папку', disabled=not (is_enabled or is_required))
                params_column.append([checkbox] + marker_elements + [label, input_field, help_btn, file_btn, folder_btn])
            else:
                params_column.append([checkbox] + marker_elements + [label, input_field, help_btn])
        
        # Добавляем колонку с прокруткой
        layout.append([
            sg.Column(params_column, size=(900, 400), scrollable=True, vertical_scroll_only=True,
                     background_color=COLORS['bg'], key='-PARAMS_COLUMN-')
        ])
        
        layout.append([sg.HorizontalSeparator(color=COLORS['primary'])])
        
        # Таблица базового .env
        if self.base_env_params:
            layout.append([
                sg.Text('Базовый .env (только для просмотра):', text_color=COLORS['accent'], 
                       background_color=COLORS['bg'], font=('Consolas', 10, 'bold'))
            ])
            
            base_env_data = []
            for param, value in sorted(self.base_env_params.items()):
                description = self._get_param_description(param, current_script)
                base_env_data.append([param, value, description])
            
            layout.append([
                sg.Table(base_env_data, headings=['Параметр', 'Значение', 'Описание'],
                        auto_size_columns=False, col_widths=[25, 40, 60],
                        num_rows=10, font=('Consolas', 9),
                        background_color=COLORS['bg_secondary'], text_color=COLORS['text_dim'],
                        alternating_row_color=COLORS['bg'],
                        header_background_color=COLORS['bg'],
                        header_text_color=COLORS['accent'],
                        justification='left')
            ])
        
        layout.append([sg.HorizontalSeparator(color=COLORS['primary'])])
        
        # Кнопки
        layout.append([
            sg.Button('Сохранить', key='-SAVE-', size=(15, 1),
                     button_color=(COLORS['bg'], COLORS['success']),
                     font=('Arial', 11, 'bold')),
            sg.Button('Отменить', key='-CANCEL-', size=(15, 1),
                     button_color=(COLORS['bg'], COLORS['error']),
                     font=('Arial', 11, 'bold'))
        ])
        
        return layout, title
    
    def _get_param_description(self, param_name: str, script_name: str) -> str:
        """Получает описание параметра"""
        if not self.params_descriptions:
            return ''
        
        # Сначала ищем в специфичных для скрипта
        if script_name in self.params_descriptions:
            if param_name in self.params_descriptions[script_name]:
                return self.params_descriptions[script_name][param_name]
        
        # Затем ищем в общих
        if 'common' in self.params_descriptions:
            if param_name in self.params_descriptions['common']:
                return self.params_descriptions['common'][param_name]
        
        return ''
    
    def _update_params_visibility(self, window: object, script_name: str) -> None:
        """Обновляет видимость и доступность полей при смене скрипта"""
        script_params = self._get_script_params(script_name)
        
        # Проходим по всем параметрам и обновляем их состояние
        for param, info in script_params.items():
            checkbox_key = f'-CHK_{param}-'
            value_key = f'-VAL_{param}-'
            browse_key = f'-BROWSE_{param}-'
            
            if checkbox_key in window.AllKeysDict:  # type: ignore[attr-defined, union-attr]
                is_checked: bool = bool(window[checkbox_key].get())  # type: ignore[index, attr-defined, union-attr]
                is_required: bool = bool(info.get('required', False))
                is_enabled: bool = is_checked or is_required
                
                # Определяем цвет фона
                new_bg = COLORS['bg_secondary'] if is_enabled else COLORS['bg']
                
                # Обновляем доступность поля ввода и цвет фона
                _ = window[value_key].update(disabled=not is_enabled, background_color=new_bg)  # type: ignore[index, attr-defined, union-attr, call-overload]
                
                # Обновляем доступность кнопки browse если есть
                for key in (browse_key, f'-BROWSE_FILE_{param}-', f'-BROWSE_FOLDER_{param}-'):
                    if key in window.AllKeysDict:  # type: ignore[attr-defined, union-attr]
                        _ = window[key].update(disabled=not is_enabled)  # type: ignore[index, attr-defined, union-attr, call-overload]
    
    def show(self) -> "dict[str, str | dict[str, str]] | None":
        """Показывает диалог и возвращает результат"""
        # Используем цикл для пересоздания окна при смене скрипта
        current_script: str | None = None
        saved_values: "dict[str, str | dict[str, str]] | None" = None
        
        if getattr(self, 'base_env_error', None):
            return None
        try:
            while True:
                result = self._show_window(script_name=current_script, saved_values=saved_values)
                
                # Если результат - это запрос на смену скрипта
                if isinstance(result, dict) and result.get('_action') == 'change_script':
                    script_value = result.get('script')
                    if isinstance(script_value, str):
                        current_script = script_value
                    values_value = result.get('values')
                    if isinstance(values_value, dict):
                        saved_values = values_value  # type: ignore[assignment, type-var]
                    continue
                
                if isinstance(result, dict) and result.get('_action') == 'change_convert_tool':
                    script_value = result.get('script')
                    if isinstance(script_value, str):
                        current_script = script_value
                    values_value = result.get('values')
                    if isinstance(values_value, dict):
                        saved_values = values_value  # type: ignore[assignment, type-var]
                    continue
                
                # Иначе возвращаем результат (None или данные проекта)
                return result
                
        except Exception as e:
            import traceback
            traceback.print_exc()
            _ = sg.popup_error(f"Критическая ошибка в диалоге:\n{e}\n\nПодробности в консоли",
                          background_color=COLORS['bg'],
                          text_color=COLORS['error'])
            return None
    
    def _collect_variable_help_values(self, form_values: "dict[str, object]") -> "dict[str, str]":
        _, base_sources = load_base_env(PROJECTS_DIR, silent=True)
        files = sorted(set(base_sources.values()))
        initial_values = dict(self.base_env_params)
        if self.mode in ('edit', 'copy') and self.project_data.get('env_path'):
            project_path = Path(str(self.project_data['env_path']))
            project_dir = project_path.parent
            files += sorted(project_dir.glob('*.env'))
            initial_values.update(load_env_file(str(project_path), silent=True) or {})
        values = merge_env_files([str(path) for path in files], silent=True) or {}
        script = form_values.get('-SCRIPT-')
        if script:
            values['ScriptName'] = str(script)
        for key, checked in form_values.items():
            if not isinstance(key, str) or not key.startswith('-CHK_') or not key.endswith('-') or not checked:
                continue
            name = key[5:-1]
            value = str(form_values.get('-VAL_{}-'.format(name), ''))
            if value and value != initial_values.get(name):
                values[name] = value
        return values

    def _show_variable_help(self, form_values: "dict[str, object]") -> None:
        content = format_variable_help(self._collect_variable_help_values(form_values), os.environ)
        window = sg.Window(
            'Доступные переменные',
            [[sg.Multiline(content, key='-HELP_TEXT-', size=(100, 30), horizontal_scroll=True,
                           font=('Consolas', 10), disabled=True,
                           right_click_menu=['', ['Копировать']])],
             [sg.Button('Закрыть')]],
            modal=True, resizable=True, finalize=True,
        )
        widget = window['-HELP_TEXT-'].Widget
        install_text_shortcuts(window)
        widget.bind('<Control-c>', lambda event: copy_selected_help_text(event.widget))
        widget.bind('<Control-C>', lambda event: copy_selected_help_text(event.widget))
        while True:
            event, _ = window.read()
            if event == 'Копировать':
                copy_selected_help_text(widget)
            elif event in (sg.WIN_CLOSED, 'Закрыть'):
                break
        window.close()

    def _show_window(self, script_name: str | None = None, saved_values: "dict[str, str | dict[str, str]] | None" = None) -> "dict[str, str | dict[str, str]] | None":
        """Внутренний метод для показа окна"""
        layout, title = self._create_layout(script_name=script_name, saved_values=saved_values)
        
        icon_path = PROJECTS_DIR.parent / 'docs' / 'images' / 'icons8-cyberpunk-gradient-16.ico'
        self.window = sg.Window(  # type: ignore[assignment, attr-defined]
            title,
            layout,
            size=(950, 800),
            finalize=True,
            modal=True,
            background_color=COLORS['bg'],
            resizable=False,
            icon=str(icon_path) if icon_path.exists() else None
        )
        
        install_text_shortcuts(self.window)
        
        # Восстанавливаем сохраненные значения если есть
        if saved_values:
            name_value = saved_values.get('name')
            if isinstance(name_value, str):
                _ = self.window['-NAME-'].update(value=name_value)  # type: ignore[index, attr-defined, union-attr, call-overload]
            
            params_value = saved_values.get('params')
            if isinstance(params_value, dict):
                for param, value in params_value.items():  # type: ignore[union-attr]
                    value_key = f'-VAL_{param}-'
                    if value_key in self.window.AllKeysDict:  # type: ignore[attr-defined, union-attr]
                        _ = self.window[value_key].update(value=value)  # type: ignore[index, attr-defined, union-attr, call-overload]

        # Явно ставим фокус в поле наименования, чтобы курсор сразу был готов к вводу
        try:
            name_element = self.window['-NAME-']  # type: ignore[index, union-attr]
            if hasattr(name_element, 'set_focus'):
                _ = name_element.set_focus()  # type: ignore[attr-defined]
            if hasattr(name_element, 'Widget'):
                _ = name_element.Widget.focus_set()  # type: ignore[attr-defined]
                _ = name_element.Widget.icursor('end')  # type: ignore[attr-defined]
        except Exception:
            pass
        
        while True:
            event, values = self.window.read()  # type: ignore[attr-defined, misc, union-attr]
            
            if event in (sg.WIN_CLOSED, '-CANCEL-'):  # type: ignore[attr-defined]
                self.window.close()  # type: ignore[attr-defined]
                return None

            elif event == '-VARIABLE_HELP-':
                self._show_variable_help(values)
            
            # Изменение скрипта - возвращаем специальный результат для пересоздания окна
            elif event == '-SCRIPT-':
                try:
                    new_script: str = values['-SCRIPT-']  # type: ignore[index]
                    
                    # Сохраняем текущие значения полей
                    current_values = self._capture_form_values(values)
                    
                    # Обновляем project_data с новым скриптом
                    self.project_data['script'] = new_script
                    
                    # Закрываем текущее окно
                    _ = self.window.close()  # type: ignore[attr-defined]
                    
                    # Возвращаем специальный результат для пересоздания окна
                    return {  # type: ignore[return-value]
                        '_action': 'change_script',
                        'script': new_script,
                        'values': current_values
                    }
                    
                except Exception as e:
                    import traceback
                    traceback.print_exc()
                    _ = sg.popup_error(f"Ошибка при смене скрипта:\n{e}\n\nПодробности в консоли",  # type: ignore[attr-defined]
                                  background_color=COLORS['bg'],
                                  text_color=COLORS['error'])
                    # Не закрываем окно, продолжаем работу
                    continue
            
            elif event == '-VAL_V8_CONVERT_TOOL-':
                try:
                    current_values = self._capture_form_values(values)
                    
                    selected_tool = None
                    if '-VAL_V8_CONVERT_TOOL-' in self.window.AllKeysDict:  # type: ignore[attr-defined, union-attr]
                        selected_tool_value = self.window['-VAL_V8_CONVERT_TOOL-'].get()  # type: ignore[index, attr-defined, union-attr]
                        if selected_tool_value:
                            selected_tool = str(selected_tool_value)
                    if selected_tool:
                        params_dict = current_values['params']
                        if isinstance(params_dict, dict):
                            params_dict['V8_CONVERT_TOOL'] = selected_tool
                    
                    current_script_name: str = values['-SCRIPT-']  # type: ignore[index]
                    
                    _ = self.window.close()  # type: ignore[attr-defined]
                    
                    return {  # type: ignore[return-value]
                        '_action': 'change_convert_tool',
                        'script': current_script_name,
                        'values': current_values
                    }
                except Exception as e:
                    import traceback
                    traceback.print_exc()
                    _ = sg.popup_error(f"Ошибка при смене инструмента:\n{e}\n\nПодробности в консоли",  # type: ignore[attr-defined]
                                  background_color=COLORS['bg'],
                                  text_color=COLORS['error'])
                    continue
            
            # Изменение чекбокса - обновляем доступность поля и цвет фона
            elif isinstance(event, str) and event.startswith('-CHK_'):
                param_name = event[5:-1]  # Убираем '-CHK_' и '-'
                is_checked: bool = bool(values[event])  # type: ignore[index]
                
                value_key = f'-VAL_{param_name}-'
                browse_key = f'-BROWSE_{param_name}-'
                
                # Получаем значение из базового .env
                base_value = self.base_env_params.get(param_name, '')
                
                # Обновляем цвет фона и текста в зависимости от состояния
                new_bg = COLORS['bg_secondary'] if is_checked else COLORS['bg']
                new_text_color = COLORS['text'] if is_checked else COLORS['text_dim']
                
                # Обновляем значение поля:
                # - Если включаем чекбокс - очищаем поле (пользователь будет вводить свое значение)
                # - Если выключаем чекбокс - показываем значение из base_env с пометкой
                if is_checked:
                    if param_name == 'V8_CONVERT_TOOL':
                        new_value = base_value or 'designer'
                    else:
                        new_value = ''
                else:
                    if param_name == 'V8_CONVERT_TOOL':
                        new_value = base_value or 'designer'
                    else:
                        new_value = f"{base_value} ({self.base_env_sources[param_name].name})" if base_value else ''
                
                _ = self.window[value_key].update(value=new_value, disabled=not is_checked,  # type: ignore[index, attr-defined, call-overload]
                                             background_color=new_bg, text_color=new_text_color)
                for key in (browse_key, f'-BROWSE_FILE_{param_name}-', f'-BROWSE_FOLDER_{param_name}-'):
                    if key in self.window.AllKeysDict:  # type: ignore[attr-defined]
                        _ = self.window[key].update(disabled=not is_checked)  # type: ignore[index, attr-defined]
            
            # Кнопка помощи "?" - показываем описание параметра
            elif isinstance(event, str) and event.startswith('-HELP_'):
                param_name = event[6:-1]  # Убираем '-HELP_' и '-'
                help_script_name: str = values['-SCRIPT-']  # type: ignore[index]
                if help_script_name:
                    description = self._get_param_description(param_name, help_script_name)
                    
                    if description:
                        _ = sg.popup(f'Параметр: {param_name}\n\n{description}',  # type: ignore[attr-defined]
                                title='Описание параметра',
                                background_color=COLORS['bg'],
                                text_color=COLORS['text'],
                                button_color=(COLORS['bg'], COLORS['primary']))
                    else:
                        _ = sg.popup(f'Параметр: {param_name}\n\nОписание отсутствует',  # type: ignore[attr-defined]
                                title='Описание параметра',
                                background_color=COLORS['bg'],
                                text_color=COLORS['text_dim'],
                                button_color=(COLORS['bg'], COLORS['primary']))
            
            # Кнопка выбора пути
            elif isinstance(event, str) and event.startswith('-BROWSE_'):
                picker_type = None
                if event.startswith('-BROWSE_FILE_'):
                    param_name = event[len('-BROWSE_FILE_'):-1]
                    picker_type = 'path_file'
                elif event.startswith('-BROWSE_FOLDER_'):
                    param_name = event[len('-BROWSE_FOLDER_'):-1]
                    picker_type = 'path_folder'
                else:
                    param_name = event[len('-BROWSE_'):-1]
                value_key = f'-VAL_{param_name}-'
                
                # Получаем текущее значение для initial_folder
                current_value: str = values[value_key]  # type: ignore[index]
                initial_folder: str | None = None
                
                if current_value:
                    from pathlib import Path as PathType
                    current_path = PathType(current_value)
                    if current_path.exists():
                        if current_path.is_file():
                            initial_folder = str(current_path.parent)
                        else:
                            initial_folder = str(current_path)
                    else:
                        # Если путь не существует, берем родительскую папку
                        initial_folder = str(current_path.parent)
                
                # Определяем тип параметра
                current_script_name = values['-SCRIPT-']  # type: ignore[index]
                if current_script_name:
                    from pathlib import Path as PathType
                    script_params = self._get_script_params(current_script_name)  # type: ignore[arg-type]
                    param_info = script_params.get(param_name, {})
                    param_type_value = param_info.get('type', 'text')
                    param_type: str = picker_type or (str(param_type_value) if param_type_value else 'text')
                    
                    # Открываем диалог выбора
                    if param_type == 'path_folder':
                        path = sg.popup_get_folder(  # type: ignore[attr-defined]
                            'Выберите папку',
                            default_path=initial_folder or '',
                            background_color=COLORS['bg'],
                            text_color=COLORS['text']
                        )
                    else:  # path_file
                        path = sg.popup_get_file(  # type: ignore[attr-defined]
                            'Выберите файл',
                            default_path=current_value or initial_folder or '',
                            background_color=COLORS['bg'],
                            text_color=COLORS['text']
                        )
                    
                    if path:
                        _ = self.window[value_key].update(value=path)  # type: ignore[index, attr-defined, union-attr, call-overload]
            
            # Обработка контекстного меню (правый клик)
            elif event == 'Копировать':
                _ = self._invoke_widget_action('<<Copy>>')
            
            elif event == 'Вставить':
                _ = self._invoke_widget_action('<<Paste>>')
            
            elif event == 'Вырезать':
                _ = self._invoke_widget_action('<<Cut>>')
            
            elif event == 'Выделить все':
                _ = self._select_all_in_focused_widget()
            
            elif event == 'Отменить':
                if not self._invoke_widget_action('<<Undo>>'):
                    widget = self._get_focused_widget()
                    if widget is not None:
                        try:
                            _ = widget.edit_undo()
                        except Exception:
                            pass
            
            # Сохранение
            elif event == '-SAVE-':
                # Валидация имени
                project_name: str = str(values['-NAME-']).strip()  # type: ignore[index]
                is_valid, error_msg = self._validate_project_name(project_name)
                
                if not is_valid:
                    _ = sg.popup_error(error_msg, background_color=COLORS['bg'],  # type: ignore[attr-defined]
                                  text_color=COLORS['error'])
                    continue
                
                # Собираем параметры
                save_script_name: str = str(values['-SCRIPT-'])  # type: ignore[index]
                params = self._parameters_for_save(values, save_script_name)
                if save_script_name in ('dp2epf', 'dp2erf', 'dp2xml', 'dp2edt'):
                    flag = params.get('V8_DP_CLEAN_DST', self.base_env_params.get('V8_DP_CLEAN_DST', '0')).strip()
                    if flag not in ('0', '1'):
                        sg.popup_error('V8_DP_CLEAN_DST должен быть равен 0 или 1',
                                       background_color=COLORS['bg'], text_color=COLORS['error'])
                        continue
                if save_script_name:
                    script_params = self._get_script_params(save_script_name)
                    # Проверяем обязательные поля
                    missing_required: "list[str]" = []
                    for param, info in script_params.items():
                        if info.get('required', False) and not params.get(param, self.base_env_params.get(param)):
                            missing_required.append(param)
                    
                    if missing_required:
                        _ = sg.popup_error(f"Не заполнены обязательные поля:\n" + "\n".join(missing_required),  # type: ignore[attr-defined]
                                      background_color=COLORS['bg'], text_color=COLORS['error'])
                        continue
                
                # Формируем результат
                result: "dict[str, str | dict[str, str]]" = {
                    'name': project_name,
                    'script': save_script_name,
                    'params': params
                }
                
                # Добавляем original_name только для режима edit
                if self.mode == 'edit':
                    original_name_value = self.project_data.get('name', '')
                    if isinstance(original_name_value, str):
                        result['original_name'] = original_name_value
                
                # Закрываем окно и возвращаем результат
                _ = self.window.close()  # type: ignore[attr-defined]
                return result
