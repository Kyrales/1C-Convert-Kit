"""
Базовые классы для конвертеров 1С.

Содержит абстрактный базовый класс BaseConverter и вспомогательные классы
для логирования, определения типов источников и управления временными файлами.
"""

import os
import sys
import shutil
import stat
import tempfile
import time
from abc import ABC, abstractmethod
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Dict, Optional, List, Callable, Tuple

# Добавляем корневую директорию src в sys.path для импорта utils
_SRC_DIR = Path(__file__).parent.parent.parent
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from utils.time_utils import format_duration  # type: ignore
from core.conversion_lock import check_conversion_cancelled
from .ib_utils import parse_ib_reference


class Colors:
    """Цветовые коды ANSI для консольного вывода."""
    
    RED: str = '\033[91m'
    GREEN: str = '\033[92m'
    YELLOW: str = '\033[93m'
    BLUE: str = '\033[94m'
    MAGENTA: str = '\033[95m'
    CYAN: str = '\033[96m'
    WHITE: str = '\033[97m'
    RESET: str = '\033[0m'
    
    @staticmethod
    def enable_windows_colors():
        """Включает поддержку ANSI цветов в Windows консоли."""
        if sys.platform == 'win32':
            try:
                import ctypes
                kernel32 = ctypes.windll.kernel32
                kernel32.SetConsoleMode(kernel32.GetStdHandle(-11), 7)
            except Exception:
                pass


class Logger:
    """
    Логгер для единообразного вывода сообщений с цветовым кодированием.
    
    Args:
        silent: Если True, подавляет вывод сообщений
        debug: Если True, выводит отладочную информацию
    """
    
    silent: bool
    debug: bool
    
    def __init__(self, silent: bool = False, debug: bool = False):
        self.silent = silent
        self.debug = debug
        self.secrets = set()
        Colors.enable_windows_colors()
    
    def _get_timestamp(self) -> str:
        """
        Возвращает текущую временную метку в формате YYYY-MM-DD HH:MM:SS.
        
        Returns:
            str: Отформатированная временная метка
        """
        from datetime import datetime
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    def _safe_print(self, prefix: str, message: str, color: str = Colors.RESET):
        """
        Безопасный вывод сообщения с обработкой ошибок кодировки.
        
        Args:
            prefix: Префикс сообщения (например, "[ИНФО]")
            message: Текст сообщения
            color: ANSI код цвета для префикса
        """
        # Получаем временную метку
        timestamp = self._get_timestamp()
        
        # Удаляем BOM (\ufeff) и другие проблемные Unicode символы
        clean_message = message.replace('\ufeff', '').replace('\ufffe', '')
        for secret in sorted(self.secrets, key=len, reverse=True):
            clean_message = clean_message.replace(secret, '***')
        
        # Пытаемся вывести в консоль с обработкой ошибок кодировки
        try:
            print(f"{Colors.CYAN}{timestamp}{Colors.RESET} {color}{prefix}{Colors.RESET} {clean_message}")
        except UnicodeEncodeError:
            # Если не получается, используем замену проблемных символов
            # Пробуем cp1251 (основная кодировка Windows)
            try:
                safe_message = clean_message.encode('cp1251', errors='replace').decode('cp1251')
                print(f"{Colors.CYAN}{timestamp}{Colors.RESET} {color}{prefix}{Colors.RESET} {safe_message}")
            except Exception:
                # В крайнем случае используем ASCII с заменой
                safe_message = clean_message.encode('ascii', errors='replace').decode('ascii')
                print(f"{Colors.CYAN}{timestamp}{Colors.RESET} {color}{prefix}{Colors.RESET} {safe_message}")
    
    def info(self, message: str):
        """Выводит информационное сообщение."""
        if not self.silent:
            self._safe_print("[ИНФО]", message, Colors.GREEN)
    
    def error(self, message: str):
        """Выводит сообщение об ошибке."""
        if not self.silent:
            self._safe_print("[ОШИБКА]", message, Colors.RED)
    
    def warning(self, message: str):
        """Выводит предупреждение."""
        if not self.silent:
            self._safe_print("[ПРЕДУПРЕЖДЕНИЕ]", message, Colors.YELLOW)
    
    def success(self, message: str):
        """Выводит сообщение об успехе."""
        if not self.silent:
            self._safe_print("[УСПЕХ]", message, Colors.GREEN)
    
    def debug_msg(self, message: str):
        """Выводит отладочное сообщение."""
        if not self.silent and self.debug:
            self._safe_print("[ОТЛАДКА]", message, Colors.CYAN)


class SourceType(Enum):
    """Типы источников конвертации 1С."""
    
    EDT = "edt"              # 1C:EDT проект
    XML = "xml"              # 1C:Designer XML файлы
    FILE_IB = "file_ib"      # Файловая информационная база
    SERVER_IB = "server_ib"  # Серверная информационная база
    CF_FILE = "cf"           # Файл конфигурации .cf
    CFE_FILE = "cfe"         # Файл расширения .cfe
    DT_FILE = "dt"           # Выгрузка информационной базы .dt
    UNKNOWN = "unknown"


class SourceDetector:
    """Определяет тип источника по пути."""
    
    @staticmethod
    def detect(path: str) -> SourceType:
        """
        Определяет тип источника по пути.
        
        Args:
            path: Путь к источнику
            
        Returns:
            SourceType: Тип источника
        """
        path_obj = Path(path)
        
        # Проверка на EDT проект
        if path_obj.is_dir() and (path_obj / 'DT-INF').exists():
            return SourceType.EDT
        
        # Проверка на XML файлы конфигурации
        if path_obj.is_dir() and (path_obj / 'Configuration.xml').exists():
            return SourceType.XML
        
        # Проверка на XML файлы обработок/отчетов
        # Вариант 1: Указан каталог с XML файлом и подкаталогом с тем же именем
        if path_obj.is_dir():
            # Ищем XML файлы в директории
            xml_files = list(path_obj.glob('*.xml'))
            if xml_files:
                # Проверяем, есть ли каталог с таким же именем как у XML файла
                for xml_file in xml_files:
                    xml_name = xml_file.stem  # Имя без расширения
                    matching_dir = path_obj / xml_name
                    if matching_dir.is_dir():
                        # Найден паттерн: файл.xml + каталог с именем файла
                        return SourceType.XML
        
        # Отдельный XML может описывать объект без дополнительных файлов.
        if path_obj.is_file() and path_obj.suffix.lower() == '.xml':
            return SourceType.XML

        # Проверка на файловую ИБ
        if path_obj.is_dir() and (path_obj / '1cv8.1cd').exists():
            return SourceType.FILE_IB
        
        # Проверка на серверную ИБ
        is_server, _, file_path = parse_ib_reference(path)
        if is_server:
            return SourceType.SERVER_IB
        
        # Проверка на файловую ИБ (формат /Fpath)
        if file_path and file_path != path.strip():
            return SourceType.FILE_IB
        
        # Проверка на .cf файл
        if path_obj.is_file() and path_obj.suffix.lower() == '.cf':
            return SourceType.CF_FILE
        
        # Проверка на .cfe файл
        if path_obj.is_file() and path_obj.suffix.lower() == '.cfe':
            return SourceType.CFE_FILE

        # Проверка на файл выгрузки информационной базы
        if path_obj.is_file() and path_obj.suffix.lower() == '.dt':
            return SourceType.DT_FILE
        
        return SourceType.UNKNOWN


class TempFileManager:
    """
    Менеджер временных файлов для конвертации.
    
    Args:
        base_temp_dir: Базовая директория для временных файлов
        converter_name: Имя конвертера (для создания уникальной папки)
    """
    
    base_temp_dir: Path
    converter_name: str
    temp_dir: Optional[Path]
    
    def __init__(self, base_temp_dir: str, converter_name: str):
        self.base_temp_dir = Path(base_temp_dir)
        self.converter_name = converter_name
        self.temp_dir = None
    
    def create_temp_dir(self) -> Path:
        """
        Создает временную директорию.
        
        Returns:
            Path: Путь к созданной временной директории
        """
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        self.base_temp_dir.mkdir(parents=True, exist_ok=True)
        self.temp_dir = Path(tempfile.mkdtemp(
            prefix=f"{self.converter_name}_{timestamp}_", dir=self.base_temp_dir.resolve(),
        ))
        return self.temp_dir
    
    def cleanup(self, force: bool = False):
        """
        Удаляет временные файлы.
        
        Args:
            force: Если True, удаляет без проверок (не используется в текущей реализации)
        """
        _ = force  # Параметр зарезервирован для будущего использования
        if self.temp_dir and self.temp_dir.exists():
            try:
                shutil.rmtree(self.temp_dir)
            except Exception:
                # Игнорируем ошибки при удалении
                pass
    
    def preserve_on_error(self):
        """Сохраняет временные файлы при ошибке с маркером."""
        if self.temp_dir and self.temp_dir.exists():
            error_marker = self.temp_dir / 'ERROR.txt'
            try:
                error_text = (
                    f"Конвертация завершилась с ошибкой\n" +
                    f"Время: {datetime.now()}\n" +
                    f"Конвертер: {self.converter_name}\n"
                )
                _ = error_marker.write_text(error_text, encoding='utf-8')
            except Exception:
                pass


class ToolOutputParser:
    """Парсер вывода инструментов 1С."""
    
    # Список кодировок для попытки чтения (в порядке приоритета)
    ENCODINGS: List[str] = ['utf-8', 'cp1251', 'cp866', 'latin-1']
    
    @staticmethod
    def read_file_with_encoding(file_path: Path) -> Optional[str]:
        """
        Читает файл, пробуя разные кодировки.
        
        Args:
            file_path: Путь к файлу
            
        Returns:
            str или None: Содержимое файла или None если не удалось прочитать
        """
        if not file_path.exists():
            return None
        
        # Пробуем разные кодировки
        for encoding in ToolOutputParser.ENCODINGS:
            try:
                with open(file_path, 'r', encoding=encoding) as f:
                    content = f.read()
                    # Удаляем BOM если присутствует
                    content = content.lstrip('\ufeff\ufffe')
                    return content
            except (UnicodeDecodeError, LookupError):
                continue
        
        # Если ни одна кодировка не подошла, используем замену ошибочных символов
        try:
            with open(file_path, 'r', encoding='utf-8', errors='replace') as f:
                content = f.read()
                # Удаляем BOM если присутствует
                content = content.lstrip('\ufeff\ufffe')
                return content
        except Exception:
            return None
    
    @staticmethod
    def parse_designer_log(log_file: Path, logger: Optional[Logger] = None) -> Tuple[List[str], List[str]]:
        """
        Парсит лог файл designer и извлекает ошибки и предупреждения.
        
        Функция анализирует лог-файл инструмента 1С (designer/ibcmd/1cedtcli) и разделяет
        сообщения на критические ошибки и некритические предупреждения.
        
        Логика работы:
        1. Читает файл с автоопределением кодировки (UTF-8/CP1251/CP866)
        2. Фильтрует информационные сообщения ([INFO]) и сообщения об успехе
        3. Ищет строки с ключевыми словами ошибок (ошибка, error, не найден и т.д.)
        4. Разделяет найденные строки на:
           - Критические ошибки: блокируют выполнение конвертации
           - Предупреждения: не блокируют, но информируют пользователя
        
        Паттерны предупреждений (не критические):
        - "возможно неверная ссылка" - проблемы со ссылками в справке
        - "внутри справки" - проблемы в документации конфигурации
        
        Ключевые слова ошибок:
        - Русские: ошибка, неверн, отсутствующ, не найден, не удалось
        - Английские: error, failed
        
        Args:
            log_file: Путь к лог-файлу инструмента 1С
            logger: Логгер для вывода предупреждений в консоль (опционально).
                   Если передан, предупреждения будут выведены через logger.warning()
            
        Returns:
            Tuple[List[str], List[str]]: Кортеж из двух списков:
                - [0] errors: Список критических ошибок (блокируют конвертацию)
                - [1] warnings: Список предупреждений (не блокируют конвертацию)
        
        Example:
            >>> errors, warnings = ToolOutputParser.parse_designer_log(log_path)
            >>> if errors:
            >>>     print(f"Найдено {len(errors)} ошибок")
            >>> if warnings:
            >>>     print(f"Найдено {len(warnings)} предупреждений")
        """
        errors: List[str] = []
        warnings: List[str] = []
        
        content = ToolOutputParser.read_file_with_encoding(log_file)
        
        # Ключевые слова, указывающие на успешное завершение
        success_keywords = [
            'успешно завершено',
            'успешно выполнено',
            'successfully completed',
            'Создание информационной базы',
        ]
        
        # Ключевые слова, указывающие на ошибку
        error_keywords = [
            'ошибка',
            'error',
            'неверн',
            'отсутствующ',
            'не найден',
            'не удалось',
            'failed',
        ]
        
        # Паттерны предупреждений, которые НЕ являются критическими ошибками
        warning_patterns = [
            'возможно неверная ссылка',  # Предупреждения о ссылках в справке
            'внутри справки',             # Предупреждения о справке
        ]
        
        if content:
            lines = content.split('\n')
            
            for line in lines:
                line = line.strip()
                if not line:
                    continue
                    
                # Пропускаем информационные сообщения
                if line.startswith('[INFO]'):
                    continue
                
                # Пропускаем сообщения об успешном завершении
                line_lower = line.lower()
                if any(kw.lower() in line_lower for kw in success_keywords):
                    continue
                
                # Проверяем, является ли это предупреждением (не критической ошибкой)
                is_warning = any(pattern.lower() in line_lower for pattern in warning_patterns)
                
                # Проверяем наличие ключевых слов ошибки
                has_error_keyword = any(kw.lower() in line_lower for kw in error_keywords)
                
                if has_error_keyword:
                    if is_warning:
                        # Это предупреждение
                        warnings.append(line)
                        if logger:
                            logger.warning(line)
                    else:
                        # Это ошибка
                        errors.append(line)
        
        return errors, warnings
    
    @staticmethod
    def has_errors(log_file: Path) -> bool:
        """
        Проверяет наличие критических ошибок в логе.
        
        Args:
            log_file: Путь к лог-файлу
            
        Returns:
            bool: True если есть критические ошибки (предупреждения не учитываются)
        """
        errors, _ = ToolOutputParser.parse_designer_log(log_file)
        return len(errors) > 0


# Исключения

class ConversionError(Exception):
    """Базовое исключение для ошибок конвертации."""
    
    def __init__(self, message: str, temp_dir: Optional[Path] = None):
        super().__init__(message)
        self.temp_dir = temp_dir


class ValidationError(ConversionError):
    """Ошибка валидации параметров."""
    pass


class ToolNotFoundError(ConversionError):
    """Инструмент не найден."""
    pass


class ToolExecutionError(ConversionError):
    """Ошибка выполнения инструмента."""
    
    tool_output: str
    
    def __init__(self, message: str, tool_output: str = "", temp_dir: Optional[Path] = None):
        super().__init__(message, temp_dir)
        self.tool_output = tool_output


# Базовый класс конвертера

class BaseConverter(ABC):
    """
    Абстрактный базовый класс для всех конвертеров 1С.
    
    Предоставляет общую логику для валидации, логирования,
    управления временными файлами и обработки ошибок.
    
    Args:
        env_vars: Словарь переменных окружения из .env файлов
        silent: Если True, подавляет вывод в консоль
        progress_callback: Опциональный callback для отчета о прогрессе
        debug: Если True, выводит отладочную информацию
    """
    
    env_vars: Dict[str, str]
    silent: bool
    progress_callback: Optional[Callable[[str, int], None]]
    debug: bool
    src_path: str
    dst_path: str
    temp_dir: Optional[Path]
    logger: Logger
    cleanup_on_success: bool
    cleanup_on_error: bool
    temp_manager: Optional[TempFileManager]
    stage_start_time: Optional[float]
    conversion_start_time: Optional[float]
    
    def __init__(
        self, 
        env_vars: Dict[str, str], 
        silent: bool = False,
        progress_callback: Optional[Callable[[str, int], None]] = None,
        debug: bool = False
    ):
        self.env_vars = env_vars
        self.silent = silent
        self.progress_callback = progress_callback
        self.debug = debug
        self.src_path = env_vars.get('V8_SRC_PATH', '')
        self.dst_path = env_vars.get('V8_DST_PATH', '')
        self.temp_dir = None
        self.logger = Logger(silent, debug)
        
        # Проверяем параметр V8_TEMP_AFTER_CLEAN
        temp_after_clean = env_vars.get('V8_TEMP_AFTER_CLEAN', '0')
        self.cleanup_on_success = temp_after_clean == '1'
        self.cleanup_on_error = False
        self.temp_manager = None
        
        # Отслеживание времени
        self.stage_start_time = None
        self.conversion_start_time = None
    
    def validate(self) -> None:
        """
        Валидирует параметры конвертации.
        
        Raises:
            ValidationError: Если параметры некорректны
        """
        # Проверка обязательных параметров
        if not self.src_path:
            raise ValidationError("Не указан параметр V8_SRC_PATH (путь к источнику)")
        
        if not self.dst_path:
            raise ValidationError("Не указан параметр V8_DST_PATH (путь назначения)")
        
        # Проверка существования источника
        src_path_obj = Path(self.src_path)
        is_server, _, base = parse_ib_reference(self.src_path)
        if not src_path_obj.exists() and not is_server and not (base and Path(base).exists()):
            raise ValidationError(f"Источник не найден: {self.src_path}")
        
        # Специфичная валидация конвертера
        self._validate_specific()
    
    @abstractmethod
    def _validate_specific(self) -> None:
        """
        Специфичная валидация для конкретного конвертера.
        Переопределяется в наследниках.
        
        Raises:
            ValidationError: Если параметры некорректны
        """
        pass
    
    def convert(self) -> int:
        """
        Главный метод конвертации (шаблонный метод).
        
        Returns:
            int: Код возврата (0 - успех, 1 - ошибка)
        """
        try:
            check_conversion_cancelled()
            self.logger.info("Начало конвертации...")
            self.validate_cleanup()
            
            # Создаем временную директорию
            self.temp_dir = self.create_temp_dir()
            ibcmd = getattr(self, "ibcmd_tool", None)
            if ibcmd is not None:
                ibcmd.work_dir = self.temp_dir
            
            # Выполняем конвертацию
            result = self._do_convert()
            
            if result == 0:
                self.logger.success("Конвертация завершена успешно")
                if self.cleanup_on_success:
                    self.cleanup()
                else:
                    self.logger.info(f"Временные файлы сохранены (V8_TEMP_AFTER_CLEAN=0): {self.temp_dir}")
            else:
                self.logger.error(f"Конвертация завершилась с ошибкой (код: {result})")
                if not self.cleanup_on_error and self.temp_dir:
                    self.logger.warning(f"Временные файлы сохранены для отладки: {self.temp_dir}")
            
            return result
            
        except ValidationError as e:
            self.logger.error(f"Ошибка валидации: {e}")
            return 1
            
        except ToolNotFoundError as e:
            self.logger.error(f"Инструмент не найден: {e}")
            return 1
            
        except ToolExecutionError as e:
            self.logger.error(f"Ошибка выполнения инструмента: {e}")
            if e.tool_output:
                self.logger.error("Вывод инструмента:")
                for line in e.tool_output.split('\n'):
                    if line.strip():
                        self.logger.error(f"  {line}")
            error_temp_dir = e.temp_dir or self.temp_dir
            if error_temp_dir:
                self.logger.warning(
                    f"Временные файлы сохранены для отладки: {error_temp_dir}"
                )
            return 1
            
        except Exception as e:
            self.logger.error(f"Неожиданная ошибка: {e}")
            if self.temp_dir:
                self.logger.warning(f"Временные файлы сохранены для отладки: {self.temp_dir}")
            return 1
    
    @abstractmethod
    def _do_convert(self) -> int:
        """
        Реализация конвертации. Переопределяется в наследниках.
        
        Returns:
            int: Код возврата (0 - успех, 1 - ошибка)
        """
        pass
    
    @abstractmethod
    def get_output_extension(self) -> str:
        """
        Возвращает расширение выходного файла.
        Переопределяется в наследниках.
        
        Returns:
            str: Расширение файла (например, '.cf', '.cfe', '.epf')
        """
        pass
    
    def detect_source_type(self) -> SourceType:
        """
        Определяет тип источника.
        
        Returns:
            SourceType: Тип источника
        """
        return SourceDetector.detect(self.src_path)
    
    def create_temp_dir(self) -> Path:
        """
        Создает временную директорию для конвертации.
        
        Returns:
            Path: Путь к временной директории
        """
        v8_temp = self.env_vars.get('V8_TEMP', os.path.join(tempfile.gettempdir(), '1c'))
        converter_name = self.__class__.__name__
        
        self.temp_manager = TempFileManager(v8_temp, converter_name)
        return self.temp_manager.create_temp_dir()
    
    def cleanup(self):
        """Очистка временных файлов."""
        if self.temp_manager:
            self.temp_manager.cleanup(force=True)
            self.logger.info("Временные файлы удалены")
    
    def report_progress(self, stage: str, percent: int):
        """
        Отправляет информацию о прогрессе.
        
        Args:
            stage: Название текущего этапа
            percent: Процент выполнения (0-100)
        """
        if self.progress_callback:
            self.progress_callback(stage, percent)
        if not self.silent:
            self.logger.info(f"{stage}: {percent}%")

    def cleanup_flag(self, source_type: SourceType) -> str:
        return ''

    def cleanup_paths(self) -> Tuple[Path, ...]:
        server, _, source = parse_ib_reference(self.src_path)
        paths = () if server else (Path(source),)
        paths += (Path(self.env_vars.get('V8_TEMP', os.path.join(tempfile.gettempdir(), '1c'))),)
        return paths + ((self.temp_dir,) if self.temp_dir is not None else ())

    def validate_cleanup(self, *, working_directory: Optional[Path] = None) -> None:
        flag = self.cleanup_flag(self.detect_source_type())
        if flag and self.env_vars.get(flag) == '1':
            self._check_cleanup(Path(self.dst_path), flag, working_directory or Path.cwd())

    def _check_cleanup(self, path: Path, flag: str, working_directory: Path) -> None:
        self._validate_output_cleanup(path, flag, self.cleanup_paths())
        destination = path.resolve()
        cwd = working_directory.resolve()
        if destination == cwd or destination in cwd.parents:
            raise ValidationError(
                f"Нельзя очистить каталог назначения ({flag}=1): {path} содержит рабочий каталог {cwd}"
            )

    def _validate_output_cleanup(
        self, path: Path, flag_name: str, protected_paths: Tuple[Path, ...]
    ) -> None:
        if self.env_vars.get(flag_name, '0') != '1':
            return
        self._validate_export_path(path)
        destination = path.resolve()
        if destination == destination.parent:
            raise ValidationError(f"Очистка корневого каталога запрещена ({flag_name}=1): {path}")
        for protected in protected_paths:
            absolute = protected.absolute()
            if absolute.resolve() in destination.parents:
                raise ValidationError(
                    f"Нельзя очистить каталог назначения ({flag_name}=1): "
                    f"{path} находится внутри используемого пути {protected}"
                )
            for candidate in (absolute, *absolute.parents):
                resolved = candidate.resolve()
                if resolved == destination or destination in resolved.parents:
                    raise ValidationError(
                        f"Нельзя очистить каталог назначения ({flag_name}=1): "
                        f"{path} содержит используемый путь {protected}"
                    )

    def _validate_export_entry(self, path: Path) -> None:
        try:
            entry = path.lstat()
        except FileNotFoundError:
            return
        if (
            stat.S_ISLNK(entry.st_mode)
            or getattr(entry, 'st_reparse_tag', None) == getattr(stat, 'IO_REPARSE_TAG_MOUNT_POINT', -1)
            or (stat.S_ISREG(entry.st_mode) and entry.st_nlink > 1)
        ):
            raise ValidationError(f"Нельзя записать результат по ссылке: {path}")

    def _validate_export_tree(self, path: Path) -> None:
        for child in path.iterdir():
            self._validate_export_entry(child)
            if child.is_dir():
                self._validate_export_tree(child)

    def _validate_export_path(self, path: Path) -> None:
        absolute_path = path.absolute()
        for parent in reversed(absolute_path.parents):
            self._validate_export_entry(parent)
        self._validate_export_entry(absolute_path)

    def _merge_directory_in_place(self, generated: Path, output: Path) -> None:
        """Обновляет файлы без переименования рабочего каталога, с откатом записей."""
        check_conversion_cancelled()
        journal = []
        created_dirs = []
        try:
            for source in sorted(generated.rglob('*')):
                check_conversion_cancelled()
                target = output / source.relative_to(generated)
                self._validate_export_path(target)
                if source.is_dir():
                    if not target.exists():
                        target.mkdir()
                        created_dirs.append(target)
                    elif not target.is_dir():
                        raise ValidationError(f"Ожидается каталог: {target}")
                    continue
                if target.exists() and not target.is_file():
                    raise ValidationError(f"Ожидается файл: {target}")
                fd, name = tempfile.mkstemp(prefix='.convert-file-', dir=target.parent)
                os.close(fd)
                staged = Path(name)
                backup = None
                try:
                    shutil.copy2(source, staged)
                    check_conversion_cancelled()
                    if target.exists():
                        fd, name = tempfile.mkstemp(prefix='.convert-backup-', dir=target.parent)
                        os.close(fd)
                        backup = Path(name)
                        try:
                            target.replace(backup)
                        except BaseException:
                            backup.unlink()
                            raise
                    journal.append((target, backup))
                    staged.replace(target)
                    check_conversion_cancelled()
                finally:
                    staged.unlink(missing_ok=True)
        except BaseException:
            for target, backup in reversed(journal):
                try:
                    if backup is not None:
                        backup.replace(target)
                    else:
                        target.unlink(missing_ok=True)
                except OSError as error:
                    self.log_error(f"Не удалось откатить {target}; резервная копия: {backup}. {error}")
            for directory in reversed(created_dirs):
                try:
                    directory.rmdir()
                except OSError as error:
                    self.log_warning(f"Каталог после отказа публикации сохранён: {directory}. {error}")
            raise
        else:
            for _, backup in journal:
                if backup is not None:
                    try:
                        backup.unlink()
                    except OSError as error:
                        self.log_warning(f"Результат опубликован, резервный файл сохранён: {backup}. {error}")

    def _publish_directory(self, generated: Path, output: Path, cleanup_flag: str = '') -> None:
        """Подготавливает замену на томе назначения и восстанавливает старый результат при отказе."""
        output = output.absolute()
        self._validate_export_path(output)
        clean = bool(cleanup_flag and self.env_vars.get(cleanup_flag, '0') == '1')
        if cleanup_flag:
            self._check_cleanup(output, cleanup_flag, Path.cwd())
        if output.exists():
            if not output.is_dir():
                raise ValidationError(f"Ожидается каталог назначения: {output}")
            if clean:
                self._validate_export_tree(output)
        self._validate_export_tree(generated)
        cwd = Path.cwd().resolve()
        if not clean or output.resolve() == cwd or output.resolve() in cwd.parents:
            check_conversion_cancelled()
            existed = output.exists()
            try:
                output.mkdir(parents=True, exist_ok=True)
                self._merge_directory_in_place(generated, output)
            except BaseException:
                if not existed and output.exists():
                    try:
                        output.rmdir()
                    except OSError as error:
                        self.log_warning(f"Каталог после отказа публикации сохранён: {output}. {error}")
                raise
            return
        output.parent.mkdir(parents=True, exist_ok=True)
        workspace = Path(tempfile.mkdtemp(prefix='.convert-publish-', dir=output.parent))
        candidate = workspace / 'candidate'
        backup = workspace / 'previous'
        published = False
        try:
            if output.exists() and not clean:
                shutil.copytree(output, candidate)
                shutil.copytree(generated, candidate, dirs_exist_ok=True)
            else:
                shutil.copytree(generated, candidate)
            check_conversion_cancelled()
            self._validate_export_path(output)
            if cleanup_flag:
                self._check_cleanup(output, cleanup_flag, Path.cwd())
            if output.exists():
                self._validate_export_tree(output)
                check_conversion_cancelled()
                output.rename(backup)
            try:
                check_conversion_cancelled()
                candidate.rename(output)
                try:
                    check_conversion_cancelled()
                except BaseException:
                    output.rename(candidate)
                    raise
                published = True
            except BaseException:
                if backup.exists():
                    backup.rename(output)
                raise
        finally:
            # Если восстановление не удалось, сохраняем резервную копию для диагностики.
            if backup.exists() and not published:
                self.log_error(f"Предыдущий результат сохранён: {backup}")
            else:
                shutil.rmtree(workspace, ignore_errors=True)

    def _maybe_clean_dir(
        self, path: Path, env_key: str, flag_name: str, *, strict: bool = False,
    ) -> None:
        """
        Очищает содержимое каталога, если соответствующая переменная окружения установлена в '1'.
        
        Args:
            path: Каталог, который потенциально нужно очистить
            env_key: Имя переменной окружения-флага (например, 'V8_CONF_CLEAN_DST')
            flag_name: Имя флага для логирования (обычно совпадает с env_key)
            strict: Останавливает выгрузку, если элемент каталога не удалось удалить
        """
        if self.env_vars.get(env_key, '0') != '1':
            return
        check_conversion_cancelled()
        self._check_cleanup(path, env_key, Path.cwd())
        self.logger.info(f"Очистка каталога назначения ({flag_name}=1): {path}")
        if path.exists():
            for child in path.iterdir():
                check_conversion_cancelled()
                try:
                    if child.is_file() or child.is_symlink():
                        _ = child.unlink()
                    else:
                        _ = shutil.rmtree(child)
                except Exception as error:
                    if strict:
                        raise ValidationError(f"Не удалось очистить каталог назначения: {child}. {error}") from error
        else:
            _ = path.mkdir(parents=True, exist_ok=True)

    def _validate_binary_env_flag(self, name: str) -> None:
        """Проверяет, что необязательный флаг окружения равен 0 или 1."""
        value = self.env_vars.get(name, '0').strip()
        if value not in {'0', '1'}:
            raise ValidationError(
                f"{name} должен быть равен 0 или 1, получено: {value}"
            )

    def _update_infobase_if_requested(
        self,
        ib_reference: str,
        convert_tool: str,
        v8_tool,
        ibcmd_tool,
        extension_name: Optional[str] = None,
    ) -> None:
        """Обновляет конфигурацию целевой ИБ при V8_IB_UPDATE=1."""
        if self.env_vars.get('V8_IB_UPDATE', '0').strip() != '1':
            return
        assert self.temp_dir is not None, "temp_dir должна быть создана перед конвертацией"

        target = (
            f"расширения '{extension_name}'"
            if extension_name
            else "информационной базы"
        )
        self.logger.info(f"Обновление конфигурации {target}...")

        is_server, _, file_path = parse_ib_reference(ib_reference)
        effective_tool = convert_tool
        if (
            convert_tool == 'ibcmd'
            and getattr(ibcmd_tool, 'last_import_tool', 'ibcmd') == 'designer'
        ):
            effective_tool = 'designer'

        if effective_tool == 'ibcmd':
            result = ibcmd_tool.update_database_configuration(
                db_path=Path('.') if is_server else Path(file_path or ib_reference),
                use_server=is_server,
                extension_name=extension_name,
            )
        else:
            connection = ib_reference if is_server else str(Path(file_path or ib_reference))
            result = v8_tool.update_database_configuration(
                connection,
                self.temp_dir / 'update_db_cfg.log',
                extension_name=extension_name,
            )
        if result != 0:
            raise ToolExecutionError(
                "Ошибка при обновлении конфигурации информационной базы",
                temp_dir=self.temp_dir,
            )
        self.logger.success(f"Обновление конфигурации {target} завершено")
    
    # Методы логирования для удобства
    
    def log_info(self, message: str):
        """Логирует информационное сообщение."""
        self.logger.info(message)
    
    def log_error(self, message: str):
        """Логирует сообщение об ошибке."""
        self.logger.error(message)
    
    def log_warning(self, message: str):
        """Логирует предупреждение."""
        self.logger.warning(message)
    
    def log_success(self, message: str):
        """Логирует сообщение об успехе."""
        self.logger.success(message)
    
    def start_stage(self, stage_name: str):
        """
        Начинает новый этап с измерением времени.
        
        Args:
            stage_name: название этапа
        """
        self.stage_start_time = time.time()
        self.log_info(stage_name)
    
    def end_stage(self, success_message: str):
        """
        Завершает этап и выводит время выполнения.
        
        Args:
            success_message: сообщение об успешном завершении
        """
        if self.stage_start_time is not None:
            duration = time.time() - self.stage_start_time
            duration_str = format_duration(duration)
            self.log_success(f"{success_message}. Время выполнения: {duration_str}")
            self.stage_start_time = None
        else:
            self.log_success(success_message)
