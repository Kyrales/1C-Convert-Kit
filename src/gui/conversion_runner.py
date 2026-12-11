#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Запуск конвертации проектов
"""

from __future__ import annotations

import json
import os
import threading
import subprocess
import sys
import time
import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .project_scanner import ProjectDict

from .constants import COLORS, SCRIPT_DIR, CONVERT_SCRIPT
from .utils import format_duration


class ConversionRunner:
    """Запуск конвертации проектов"""
    
    def __init__(self, window: object, *, debug: bool = False) -> None:
        self.window = window
        self.debug = debug
        self._stop = threading.Event()
        self.current_process: subprocess.Popen | None = None

    def run_conversions(self, projects: list[ProjectDict]) -> None:
        started = time.monotonic()
        payload = [{
            'name': project['name'],
            'path': project.get('path') or os.path.dirname(project['env_path']),
            'output': project['custom_dst_path'] or None,
            'debug': self.debug,
        } for project in projects]
        process = None
        try:
            if self._stop.is_set():
                return
            process = subprocess.Popen(
                [sys.executable, str(CONVERT_SCRIPT), '--batch'],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                cwd=str(SCRIPT_DIR), env={**os.environ, 'PYTHONIOENCODING': 'utf-8', 'PYTHONUNBUFFERED': '1'},
            )
            assert process.stdin is not None and process.stdout is not None
            try:
                process.stdin.write((json.dumps(payload) + chr(10)).encode('ascii'))
                process.stdin.flush()
            except BrokenPipeError:
                pass
            self.current_process = process
            if self._stop.is_set():
                self.stop()
            total = len(projects)
            for raw in iter(process.stdout.readline, b''):
                line = re.sub(r'\x1b\[[0-9;]*[A-Za-z]', '', raw.decode('utf-8', errors='replace'))
                match = re.match(r'^\[ПРОЕКТ (\d+)/(\d+)\] (.*)', line)
                if match:
                    index, _, name = match.groups()
                    done = int(index) - 1
                    self.window.write_event_value('-UPDATE_STATUS-', (
                        done, total, int(done / total * 100), f'Конвертация: {name}...',
                    ))
                elif line.strip():
                    self.window.write_event_value('-LOG-', {'text': line, 'color': self._get_log_color(line)})
            code = process.wait()
            if code == 0 and not self._stop.is_set():
                self.window.write_event_value('-CONVERSION_DONE-', (
                    total, total, 100, format_duration(time.monotonic() - started),
                ))
            elif not self._stop.is_set():
                self.window.write_event_value('-UPDATE_STATUS-', (0, total, 0, 'Конвертация завершена с ошибкой'))
        except OSError as error:
            self.window.write_event_value('-LOG-', {'text': f'{error}\n', 'color': COLORS['error']})
        finally:
            self.current_process = None
            if process is not None:
                if process.stdin is not None:
                    process.stdin.close()
                if process.stdout is not None:
                    process.stdout.close()
                process.wait()

    def stop(self) -> None:
        self._stop.set()
        process = self.current_process
        if process is not None and process.stdin is not None:
            process.stdin.close()

    def _get_log_color(self, line: str) -> str:
        """
        Определяет цвет для строки лога на основе содержимого
        
        Args:
            line: строка лога
            
        Returns:
            str: цвет из COLORS
        """
        line_lower: str = line.lower()
        
        # Отладка
        if '[ОТЛАДКА]' in line or '[отладка]' in line_lower:
            return COLORS['text_dim']
        
        # Успех
        if any(word in line_lower for word in ['успех', 'завершен', 'completed', 'done', 'ok']):
            if 'ошибк' not in line_lower and 'error' not in line_lower:
                return COLORS['success']
        
        # Ошибка
        if any(word in line_lower for word in ['ошибка', 'failed', 'fail', 'exception', 'исключение']):
            return COLORS['error']
        
        # Предупреждение
        if any(word in line_lower for word in ['внимание', 'предупреждение', 'warn']):
            return COLORS['warning']
        
        # Информация (специальные маркеры)
        if any(marker in line for marker in ['[ИНФО]', 'ℹ', '▶', '●']):
            return COLORS['primary']
        
        # Обычный текст
        return COLORS['text']
