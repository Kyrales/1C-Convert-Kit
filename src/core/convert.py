#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Ядро системы конвертации 1С файлов

Обеспечивает:
- Загрузку и объединение .env конфигураций
- Интеграцию с ConverterRegistry для автоматического выбора конвертера
- CLI интерфейс для запуска конвертаций из командной строки
- Поддержку всех типов конвертации:
  * Конфигурации (EDT/XML/IB → CF, DT ↔ IB)
  * Обработки и отчеты (EDT/XML → EPF/ERF)
  * Расширения (EDT/XML/IB → CFE)
  * Валидация EDT проектов

Использование CLI:
    python src/core/convert.py --env projects/MyProject/project.env
    python src/core/convert.py --env projects/MyProject/project.env --output /path/to/output
"""

import os
import sys
import argparse
import json
import threading
import subprocess
from contextlib import contextmanager
from pathlib import Path
from typing import Dict, List, Optional, Tuple

# Добавляем корневую директорию проекта в sys.path для корректных импортов
_SCRIPT_DIR = Path(__file__).parent.parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

# Импортируем Logger из базового конвертера
from converters.base.converter import Logger, SourceDetector, SourceType, ValidationError  # type: ignore
from core.conversion_lock import (
    ConversionBusy, check_conversion_cancelled, conversion_lock, has_conversion_lock, run_tool,
)
from converters.base.ib_utils import is_explicit_ib_reference
from core.env_references import EnvReferenceError, resolve_env_references

# Создаем глобальный экземпляр логгера для CLI
logger = Logger(silent=False, debug=False)


@contextmanager
def source_git_branch(src_path: str, branch: str, dst_path: str):
    """Временно переключает Git-репозиторий XML/EDT источника на ветку."""
    if not branch:
        yield
        return

    source = Path(src_path)
    source_type = SourceDetector.detect(src_path)
    if (source_type not in (SourceType.XML, SourceType.EDT, SourceType.UNKNOWN)
            or source.is_file() or source.suffix.lower() in ('.cf', '.cfe', '.epf', '.erf', '.dt', '.xml')):
        yield
        return

    git_dir = source
    while not git_dir.is_dir():
        parent = git_dir.parent
        if parent == git_dir:
            raise RuntimeError(f'Не найден существующий каталог для источника: {src_path}')
        git_dir = parent

    def git(*args: str) -> str:
        result = run_tool(
            ['git', '-C', str(git_dir), *args], capture_output=True,
            text=True, encoding='utf-8', errors='replace', respect_cancel=False,
        )
        if result.returncode:
            details = result.stderr.strip() or result.stdout.strip()
            raise RuntimeError(f"Ошибка Git ({' '.join(args)}): {details}")
        return result.stdout.strip()

    repo = git('rev-parse', '--show-toplevel')
    git_dir = Path(repo)
    original_branch = git('branch', '--show-current')
    original_commit = git('rev-parse', 'HEAD') if not original_branch else ''
    if git('status', '--porcelain', '--untracked-files=all'):
        raise RuntimeError(f'В репозитории есть незакоммиченные изменения: {repo}')
    def ref_exists(ref: str) -> bool:
        return subprocess.run(
            ['git', '-C', str(git_dir), 'show-ref', '--verify', '--quiet', ref],
            capture_output=True,
        ).returncode == 0

    def destination_is_ignored() -> bool:
        return subprocess.run(
            ['git', '-C', str(git_dir), 'check-ignore', '--quiet', '--', str(Path(dst_path).resolve())],
            capture_output=True,
        ).returncode == 0

    local_ref = f'refs/heads/{branch}'
    remote_ref = f'refs/remotes/{branch}'
    if ref_exists(local_ref):
        switch_target = branch
        remote_tracking = False
    elif ref_exists(remote_ref):
        switch_target = remote_ref
        remote_tracking = True
    else:
        raise RuntimeError(f'Ветка Git недоступна локально: {branch}. Проверьте имя или выполните git fetch.')

    switched = branch != original_branch
    destination_inside_repo = False
    if switched:
        try:
            Path(dst_path).resolve().relative_to(git_dir.resolve())
        except ValueError:
            pass
        else:
            destination_inside_repo = True
            if not destination_is_ignored():
                raise RuntimeError(f'Путь назначения внутри Git-репозитория не игнорируется Git: {dst_path}')
    check_conversion_cancelled()
    try:
        if switched:
            if remote_tracking:
                git('switch', '--detach', switch_target)
                logger.info(f'Git: переключено на удалённую ветку {branch} в режиме detached HEAD ({repo})')
            else:
                git('switch', '--', switch_target)
                logger.info(f'Git: переключено на ветку {branch} ({repo})')
        else:
            logger.info(f'Git: ветка {branch} уже активна, переключение не требуется ({repo})')
        check_conversion_cancelled()
        if destination_inside_repo and not destination_is_ignored():
            raise RuntimeError(f'Путь назначения в целевой ветке не игнорируется Git: {dst_path}')
        if SourceDetector.detect(src_path) not in (SourceType.XML, SourceType.EDT):
            raise RuntimeError(f'В ветке {branch} источник не является XML-каталогом или EDT-проектом: {src_path}')
        yield
    finally:
        if switched:
            if original_branch:
                git('switch', '--', original_branch)
            else:
                git('switch', '--detach', original_commit)
            logger.info(f'Git: восстановлена исходная ветка ({repo})')


def load_env_file(env_path: str, silent: bool = False) -> Optional[Dict[str, str]]:
    """
    Загружает переменные из .env файла
    
    Поддерживает:
    - UTF-8 с BOM и без BOM
    - Fallback на CP1251 для старых файлов
    - Комментарии (строки начинающиеся с #)
    - Значения в кавычках (одинарных и двойных)
    
    Args:
        env_path: путь к .env файлу
        silent: если True, не выводить сообщения (для GUI)
        
    Returns:
        dict: словарь с переменными окружения, или None при ошибке
    """
    env_vars: Dict[str, str] = {}
    
    if not os.path.exists(env_path):
        if not silent:
            logger.error(f"Файл .env не найден: {env_path}")
        return None
    
    if not silent:
        logger.info(f"Чтение переменных окружения из: {env_path}")
    
    # Пробуем разные кодировки
    encodings = ['utf-8-sig', 'utf-8', 'cp1251']
    content = None
    
    for encoding in encodings:
        try:
            with open(env_path, 'r', encoding=encoding) as f:
                content = f.read()
            break
        except (UnicodeDecodeError, LookupError):
            continue
    
    if content is None:
        if not silent:
            logger.error(f"Не удалось прочитать файл {env_path} ни в одной из кодировок: {encodings}")
        return None
    
    # Парсим содержимое
    for line in content.splitlines():
        line = line.strip()
        if line and not line.startswith('#') and '=' in line:
            key, value = line.split('=', 1)
            key = key.strip()
            value = value.strip()
            # Убираем кавычки если есть (одинарные или двойные)
            if (value.startswith('"') and value.endswith('"')) or \
               (value.startswith("'") and value.endswith("'")):
                value = value[1:-1]
            env_vars[key] = value
    
    return env_vars


def find_env_files(path: str) -> List[str]:
    """
    Находит .env файлы по указанному пути
    
    Args:
        path: путь к .env файлу или каталогу с .env файлами
        
    Returns:
        list: список путей к найденным .env файлам
    """
    path_obj = Path(path)
    
    # Если это файл, возвращаем его
    if path_obj.is_file():
        if path_obj.suffix == '.env' or path_obj.name.endswith('.env'):
            return [str(path_obj)]
        else:
            logger.error(f"Файл {path_obj} не является .env файлом")
            return []
    
    # Если это каталог, ищем все .env файлы
    if path_obj.is_dir():
        env_files = sorted(path_obj.glob('*.env'))
        if env_files:
            logger.info(f"Найдено {len(env_files)} .env файлов в каталоге {path_obj}:")
            for env_file in env_files:
                logger.info(f"  - {env_file.name}")
            return [str(f) for f in env_files]
        else:
            logger.error(f"Не найдено .env файлов в каталоге {path_obj}")
            return []
    
    logger.error(f"Путь не существует: {path_obj}")
    return []


def load_base_env(projects_dir: Path, *, silent: bool = False) -> Tuple[Dict[str, str], Dict[str, Path]]:
    """Загружает все базовые файлы, запрещая повтор ключа на одном уровне."""
    values: Dict[str, str] = {}
    sources: Dict[str, Path] = {}
    for path in sorted(projects_dir.glob('*.env')):
        if not path.is_file():
            continue
        current = load_env_file(str(path), silent=silent)
        if current is None:
            raise ValueError(f"Не удалось прочитать настройки: {path}")
        for key in current:
            if key in sources:
                raise ValueError(f"Параметр {key} повторяется в {sources[key]} и {path}")
            sources[key] = path
        values.update(current)
    return values, sources


def merge_env_files(env_files: List[str], silent: bool = False) -> Optional[Dict[str, str]]:
    """
    Объединяет несколько .env файлов в один словарь
    Более вложенные файлы (из папки проекта) имеют приоритет над базовыми
    При совпадении параметров используется значение из более вложенного файла
    
    Args:
        env_files: список путей к .env файлам (от базовых к вложенным)
        silent: если True, не выводить сообщения (для GUI)
        
    Returns:
        dict: объединенный словарь с переменными окружения
    """
    merged_vars: Dict[str, str] = {}
    base_root = Path(__file__).resolve().parents[2] / 'projects'
    base_owners: Dict[str, str] = {}
    
    for env_file in env_files:
        env_vars = load_env_file(env_file, silent=silent)
        if env_vars is None:
            return None
        
        if Path(env_file).resolve().parent == base_root:
            for key in env_vars:
                if key in base_owners:
                    raise ValueError(f"Параметр {key} повторяется в {base_owners[key]} и {env_file}")
                base_owners[key] = env_file

        # Проверяем на дубли и выводим информацию о переопределении
        for key, value in env_vars.items():
            if key in merged_vars and merged_vars[key] != value:
                if not silent:
                    logger.info(f"Параметр '{key}' переопределен")
        
        # Объединяем, переопределяя существующие значения
        # Более поздние файлы (вложенные) имеют приоритет
        merged_vars.update(env_vars)
    
    if len(env_files) > 1 and not silent:
        logger.info(f"Объединено {len(env_files)} файлов конфигурации")
    
    return merged_vars


def project_env_file(project_dir: Path) -> Path:
    files = sorted(
        path for path in project_dir.iterdir()
        if path.is_file() and os.path.normcase(path.name).endswith('.env')
    )
    if len(files) != 1:
        names = ', '.join(path.name for path in files) or 'файлы отсутствуют'
        raise ValueError(f'В проекте {project_dir} должен быть один .env: {names}')
    return files[0]


def validate_project_cleanup(env_vars: Dict[str, str], base_dir: Path) -> None:
    from converters.base.ib_utils import parse_ib_reference
    from converters.registry import ConverterRegistry

    values = resolve_env_references(env_vars, os.environ)
    if not values.get('V8_SRC_PATH') or not values.get('V8_DST_PATH'):
        return
    for key in ('V8_SRC_PATH', 'V8_DST_PATH', 'V8_TEMP', 'V8_BASE_IB', 'V8_BASE_CONFIG', 'IBCMD_DATA'):
        value = values.get(key)
        if not value:
            continue
        server, _, path = parse_ib_reference(value) if key in ('V8_SRC_PATH', 'V8_BASE_IB') else (False, '', value)
        if not server:
            values[key] = str(base_dir / path)
    converter_class = ConverterRegistry().get_converter(values.get('ScriptName', ''))
    if converter_class:
        converter_class(values, silent=True).validate_cleanup(working_directory=base_dir)


def run_conversion(
    env_files: List[str], output_path: Optional[str] = None, debug: bool = False,
    *, project_dir: Optional[Path] = None,
) -> int:
    try:
        with conversion_lock():
            return _run_conversion(env_files, output_path, debug, project_dir=project_dir)
    except (ConversionBusy, OSError) as error:
        logger.warning(str(error))
        return 1


def _run_conversion(
    env_files: List[str], output_path: Optional[str] = None, debug: bool = False,
    *, project_dir: Optional[Path] = None,
) -> int:
    """
    Запускает конвертацию используя Python конвертеры
    
    Args:
        env_files: список путей к .env файлам
        output_path: путь для сохранения результата (опционально)
        debug: режим отладки (опционально)
        
    Returns:
        int: код возврата (0 - успех, 1 - ошибка)
    """
    if not has_conversion_lock():
        raise RuntimeError('Для конвертации требуется блокировка запуска')
    # Получаем абсолютные пути к .env файлам
    if project_dir is not None:
        try:
            project_env_file(project_dir)
        except (OSError, ValueError) as error:
            logger.warning(str(error))
            return 1
    env_files_abs: List[str] = [os.path.abspath(f) for f in env_files]
    
    # Загружаем и объединяем переменные из всех .env файлов
    try:
        env_vars = merge_env_files(env_files_abs)
    except (OSError, ValueError) as error:
        logger.warning(str(error))
        return 1
    if env_vars is None:
        return 1
    
    # Переопределяем путь назначения если передан
    if output_path:
        env_vars['V8_DST_PATH'] = output_path
        logger.info("Используется переданный путь назначения")

    try:
        env_vars = resolve_env_references(env_vars, os.environ)
    except EnvReferenceError as error:
        logger.error(str(error))
        return 1
    if output_path:
        ib_mode = env_vars.get('ScriptName', '').lower() in ('conf2ib', 'dt2ib', 'ext2ib')
        if not (ib_mode and is_explicit_ib_reference(env_vars['V8_DST_PATH'])):
            env_vars['V8_DST_PATH'] = os.path.abspath(env_vars['V8_DST_PATH'])
    
    # Получаем тип конвертации из ScriptName
    script_name = env_vars.get('ScriptName')
    if not script_name:
        logger.error("Переменная ScriptName не определена в .env файлах")
        return 1
    
    # Получаем конвертер из реестра
    from converters.registry import ConverterRegistry  # type: ignore
    
    registry = ConverterRegistry()
    converter_class = registry.get_converter(script_name)
    
    if not converter_class:
        logger.error(f"Конвертер для '{script_name}' не найден")
        logger.error(f"Доступные конвертеры: {', '.join(registry.list_converters())}")
        return 1
    
    logger.info(f"Используется Python конвертер: {converter_class.__name__}")
    
    # Получаем пути из переменных окружения
    src_path = env_vars.get('V8_SRC_PATH', '')
    dst_path = env_vars.get('V8_DST_PATH', '')
    
    if not src_path:
        logger.error("Переменная V8_SRC_PATH не определена в .env файле")
        return 1
    
    if not dst_path:
        logger.error("Путь назначения не указан (V8_DST_PATH в .env или параметр --output)")
        return 1
    
    logger.info("Запуск конвертации...")
    logger.info(f"Источник: {src_path}")
    logger.info(f"Назначение: {dst_path}")
    
    # Создаем и запускаем конвертер
    try:
        check_conversion_cancelled()
        converter = converter_class(env_vars, silent=False, debug=debug)
        validate_cleanup = getattr(converter, 'validate_cleanup', None)
        if validate_cleanup:
            validate_cleanup()
        with source_git_branch(src_path, env_vars.get('GIT_BRANCH_SRC', '').strip(), dst_path):
            converter.validate()
            exit_code = converter.convert()
        
        if exit_code == 0:
            # Проверяем наличие выходного файла
            dst_path_obj = Path(dst_path)
            if dst_path_obj.exists():
                if dst_path_obj.is_file():
                    print()
                    logger.success(f"Конвертация завершена успешно: {dst_path}")
                    logger.info(f"Размер файла: {dst_path_obj.stat().st_size / (1024 * 1024):.2f} МБ")
                else:
                    print()
                    logger.success(f"Конвертация завершена успешно")
                    logger.info(f"Результаты сохранены в: {dst_path}")
            else:
                print()
                logger.success("Конвертация завершена успешно")
            
            # Очистка уже выполнена внутри converter.convert() в зависимости от V8_TEMP_AFTER_CLEAN
        
        return exit_code
        
    except ValidationError as error:
        logger.warning(str(error))
        return 1
    except Exception as e:
        logger.error(f"Ошибка при выполнении конвертации: {e}")
        import traceback
        traceback.print_exc()
        return 1


def main() -> None:
    """Главная функция"""
    parser = argparse.ArgumentParser(
        description='Конвертация файлов 1С (обработки, отчеты, конфигурации, расширения)',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Примеры использования:
  python convert.py
  python convert.py --env F:\\Projects\\MyProject
  python convert.py --env F:\\Projects\\MyProject --output F:\\Output

Поддерживаемые типы конвертации (определяются по ScriptName в .env):
  - dp2epf / dp2erf - обработки и отчеты в бинарный формат (.epf, .erf)
  - conf2cf - конфигурация в бинарный формат (.cf)
  - dt2ib / ib2dt - восстановление и выгрузка информационной базы (.dt)
  - ext2cfe - расширение в бинарный формат (.cfe)
        """
    )
    
    _ = parser.add_argument(
        '-e', '--env',
        dest='project_path',
        help='Путь к папке проекта (с .env файлами и скриптом конвертации)'
    )
    
    _ = parser.add_argument(
        '-o', '--output',
        help='Путь для сохранения результата (переопределяет V8_DST_PATH из .env)'
    )
    
    _ = parser.add_argument(
        '-d', '--debug',
        action='store_true',
        help='Режим отладки (выводит выполняемые команды)'
    )
    
    parser.add_argument('--batch', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.batch:
        sys.exit(run_batch())
    
    # Извлекаем аргументы с явными типами
    project_path_arg: Optional[str] = getattr(args, 'project_path', None)
    output_arg: Optional[str] = getattr(args, 'output', None)
    debug_arg: bool = getattr(args, 'debug', False)
    
    sys.exit(_run_project(project_path_arg, output_arg, debug_arg))


def _run_project(project_path_arg, output_arg, debug_arg, *, in_batch=False):
    # Собираем все .env файлы
    all_env_files: List[str] = []
    script_dir = Path(__file__).parent.parent.parent  # Корень проекта
    projects_dir = script_dir / 'projects'
    try:
        _, base_sources = load_base_env(projects_dir)
    except (OSError, ValueError) as error:
        logger.warning(str(error))
        return 1
    base_files = sorted(set(base_sources.values()))
    
    project_dir = None
    if not project_path_arg:
        # Если путь не указан, ищем все .env в папке projects
        logger.info(f"Параметр --env не указан, поиск .env файлов в: {projects_dir}")
        env_files = find_env_files(str(projects_dir))
        
        if not env_files:
            logger.error("Не найдено ни одного .env файла")
            return 1
        
        all_env_files.extend(env_files)
    else:
        # Указан путь к папке проекта
        project_path = Path(project_path_arg)
        
        if not project_path.is_absolute():
            project_path = Path(os.getcwd()) / project_path
        
        if not project_path.exists():
            logger.error(f"Папка проекта не существует: {project_path}")
            return 1
        
        logger.info(f"Папка проекта: {project_path}")
        
        all_env_files.extend(str(path) for path in base_files)

        selected_dir = project_path if project_path.is_dir() else project_path.parent
        if selected_dir.resolve() == projects_dir.resolve():
            if not project_path.is_dir() and not (project_path.is_file() and os.path.normcase(project_path.name).endswith('.env')):
                logger.warning(f"Ожидается базовый .env: {project_path}")
                return 1
            project_env_files = [str(path) for path in base_files]
            all_env_files.clear()
        else:
            project_dir = selected_dir
            try:
                env_file = project_env_file(project_dir)
            except (OSError, ValueError) as error:
                logger.warning(str(error))
                return 1
            project_env_files = [str(env_file)] if project_path.is_dir() or project_path == env_file else []
        if not project_env_files:
            logger.error(f"Не найдено .env файлов в папке проекта: {project_path}")
            return 1
        
        all_env_files.extend(project_env_files)
    
    if not all_env_files:
        logger.error("Не найдено ни одного .env файла для обработки")
        return 1
    
    # Запускаем конвертацию
    convert = _run_conversion if in_batch else run_conversion
    return convert(all_env_files, output_arg, debug_arg, project_dir=project_dir)


def run_batch() -> int:
    projects = json.loads(sys.stdin.readline())
    cancelled = threading.Event()

    def watch_stop():
        os.read(sys.stdin.fileno(), 1)
        cancelled.set()

    threading.Thread(target=watch_stop, daemon=True).start()
    try:
        with conversion_lock(cancelled):
            result = 0
            for index, project in enumerate(projects, 1):
                if cancelled.is_set():
                    return 1
                print(f'[ПРОЕКТ {index}/{len(projects)}] {project["name"]}', flush=True)
                code = _run_project(project['path'], project['output'], project['debug'], in_batch=True)
                result = result or code
            return result
    except (ConversionBusy, OSError) as error:
        logger.warning(str(error))
        return 1


if __name__ == '__main__':
    main()
