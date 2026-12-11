"""
Конвертер для обработок и отчетов 1С.

Поддерживает конвертацию обработок и отчетов между форматами:
- EDT -> EPF/ERF
- XML -> EPF/ERF
"""

import shutil
import xml.etree.ElementTree as ET
from uuid import uuid4
from pathlib import Path
from typing import Dict, Optional, List, Tuple, Callable

from ..base.converter import (
    BaseConverter,
    SourceType,
    ValidationError,
    ToolNotFoundError,
    ToolExecutionError
)
from ..base.tools import V8ToolWrapper, EdtToolWrapper
from ..base.ib_utils import parse_ib_reference


class DataProcessorConverter(BaseConverter):
    """
    Конвертер для обработок и отчетов 1С.
    
    Поддерживает конвертацию из EDT и XML в форматы EPF (обработки) и ERF (отчеты).
    Может обрабатывать множественные файлы обработок/отчетов.
    
    Args:
        env_vars: Словарь переменных окружения из .env файлов
        silent: Если True, подавляет вывод в консоль
        progress_callback: Опциональный callback для отчета о прогрессе
    """
    
    base_ib: str
    base_config: str
    v8_tool: V8ToolWrapper
    edt_tool: EdtToolWrapper
    
    def __init__(
        self, 
        env_vars: Dict[str, str], 
        silent: bool = False,
        progress_callback: Optional[Callable[[str, int], None]] = None,
        debug: bool = False
    ):
        super().__init__(env_vars, silent, progress_callback, debug)
        
        # Параметры базовой ИБ
        self.base_ib = env_vars.get('V8_BASE_IB', '')
        self.base_config = env_vars.get('V8_BASE_CONFIG', '')
        
        # Инициализация инструментов
        self.v8_tool = V8ToolWrapper(env_vars, self.logger)
        self.edt_tool = EdtToolWrapper(env_vars, self.logger)
    
    def get_output_extension(self) -> str:
        """
        Возвращает расширение выходного файла.
        
        Returns:
            str: '.epf' (по умолчанию, может быть .erf для отчетов)
        """
        return '.epf'
    
    def _validate_specific(self) -> None:
        """
        Специфичная валидация для конвертера обработок/отчетов.
        
        Проверяет:
        - Что dst_path указывает на директорию, а не на файл
        
        Raises:
            ValidationError: Если параметры некорректны
        """
        self._normalize_cleanup_flag()
        # Проверка что dst_path - это директория, а не файл
        dst_path_obj = Path(self.dst_path)
        if dst_path_obj.suffix in ['.epf', '.erf']:
            raise ValidationError(
                f"V8_DST_PATH должен указывать на директорию для выходных файлов, " +
                f"а не на конкретный файл. Получено: {self.dst_path}"
            )
    
    def _normalize_cleanup_flag(self) -> None:
        self._validate_binary_env_flag('V8_DP_CLEAN_DST')
        self.env_vars['V8_DP_CLEAN_DST'] = self.env_vars.get('V8_DP_CLEAN_DST', '0').strip()

    def cleanup_flag(self, source_type: SourceType) -> str:
        self._normalize_cleanup_flag()
        return 'V8_DP_CLEAN_DST'

    def cleanup_paths(self) -> Tuple[Path, ...]:
        paths = super().cleanup_paths()
        if self.base_ib:
            server, _, source = parse_ib_reference(self.base_ib)
            if not server:
                paths += (Path(source or self.base_ib),)
        elif self.base_config:
            paths += (Path(self.base_config),)
        return paths

    def detect_source_type(self) -> SourceType:
        source = Path(self.src_path)
        if source.is_file() and source.suffix.lower() == '.xml':
            return SourceType.XML
        if source.is_dir() and not (source / 'DT-INF').exists():
            if list(source.glob('*.xml')) or any(
                (source / folder).is_dir() for folder in ('ExternalDataProcessors', 'ExternalReports')
            ):
                return SourceType.XML
        return super().detect_source_type()

    def _do_convert(self) -> int:
        """
        Выполняет конвертацию обработок/отчетов.
        
        Определяет тип источника и вызывает соответствующий метод конвертации.
        
        Returns:
            int: Код возврата (0 - успех, 1 - ошибка)
        """
        self._normalize_cleanup_flag()
        self.validate_cleanup()
        script = self.env_vars.get('ScriptName', '').lower()
        if script in ('dp2xml', 'dp2edt'):
            return self._export_external_objects(script)
        # Определяем тип источника
        source_type = self.detect_source_type()
        self.log_info(f"Тип источника: {source_type.value}")
        
        # Маршрутизация по типу источника
        if source_type == SourceType.EDT:
            return self._convert_from_edt()
        elif source_type == SourceType.XML:
            return self._convert_from_xml()
        else:
            raise ValidationError(
                f"Неподдерживаемый тип источника: {source_type.value}. " +
                f"Поддерживаются: EDT, XML"
            )
    
    def _export_external_objects(self, script: str) -> int:
        source = Path(self.src_path)
        binaries = [source] if source.is_file() and source.suffix.lower() in ('.epf', '.erf') else []
        if source.is_dir():
            binaries = sorted(path for path in source.iterdir() if path.is_file() and path.suffix.lower() in ('.epf', '.erf'))
        if script == 'dp2xml' and not binaries:
            raise ValidationError(f"Для dp2xml нужны EPF или ERF: {source}")
        assert self.temp_dir is not None
        staging = self.temp_dir / f'external_{uuid4().hex}'
        staging.mkdir()
        xml = staging / 'xml'
        xml.mkdir()
        if binaries:
            names = [binary.stem.casefold() for binary in binaries]
            if script == 'dp2xml' and len(names) != len(set(names)):
                raise ValidationError("Повтор имён XML внешних объектов")
            connection = self._prepare_base_ib()
            for index, binary in enumerate(binaries):
                # EDT imports platform descriptors from the root directory.
                # Transport names must not collide across object categories.
                filename = f'object_{index}.xml' if script == 'dp2edt' else f'{binary.stem}.xml'
                target = xml / filename
                if target.exists():
                    raise ValidationError(f"Повтор имени внешнего объекта: {binary.stem}")
                result = self.v8_tool.dump_external_processor(
                    ib_connection=connection, source_file=binary, output_xml=target,
                    log_file=staging / f'export_{index}.log',
                )
                if result != 0 or not target.is_file():
                    raise ToolExecutionError(f"XML не создан: {target}", temp_dir=self.temp_dir)
                descriptors = self._find_processor_files(target)
                if len(descriptors) != 1 or descriptors[0][1] != binary.suffix.lower():
                    raise ToolExecutionError(f"Неверный тип выгрузки внешнего объекта: {binary}", temp_dir=self.temp_dir)
        else:
            selected = self._find_processor_files(source)
            if not selected:
                raise ValidationError(f"Не найдены внешние объекты: {source}")
            for index, (descriptor, _, name) in enumerate(selected):
                target = xml / f'object_{index}.xml'
                shutil.copy2(descriptor, target)
                sidecar = descriptor.with_suffix('')
                if sidecar.is_dir():
                    shutil.copytree(sidecar, target.with_suffix(''))
        selected = self._find_processor_files(xml)
        if not selected:
            raise ToolExecutionError("Выгрузка не содержит внешних объектов", temp_dir=self.temp_dir)
        generated = xml
        if script == 'dp2edt':
            names = [(extension, name.casefold()) for _, extension, name in selected]
            if len(names) != len(set(names)):
                raise ValidationError("Повтор имён EDT внешних объектов")
            generated = staging / 'project'
            result = self.edt_tool.import_configuration_files_to_edt_project(
                xml_source_path=xml, edt_project_path=generated, workspace_path=staging / 'workspace',
                entity_type="обработок/отчётов", platform_version=self.env_vars.get('V8_VERSION', ''),
            )
            if result != 0 or not (generated / '.project').is_file() or not (generated / 'src').is_dir():
                raise ToolExecutionError("Проект EDT не создан", temp_dir=self.temp_dir)
            for _, extension, name in selected:
                group = 'ExternalReports' if extension == '.erf' else 'ExternalDataProcessors'
                if not list((generated / 'src' / group).rglob(f'{name}.mdo')):
                    raise ToolExecutionError(f"Исходники EDT не созданы для {name}", temp_dir=self.temp_dir)
        self._publish_directory(generated, Path(self.dst_path), 'V8_DP_CLEAN_DST')
        return 0

    def _prepare_base_ib(self) -> str:
        """
        Подготавливает базовую ИБ для загрузки обработок/отчетов.
        
        Использует общий helper prepare_base_infobase из base.tools.
        
        Returns:
            str: Строка подключения к ИБ
            
        Raises:
            ToolNotFoundError: Если инструмент не найден
            ToolExecutionError: Если ошибка при создании/загрузке ИБ
        """
        from ..base.tools import prepare_base_infobase
        
        assert self.temp_dir is not None, "temp_dir должен быть инициализирован"
        
        return prepare_base_infobase(
            base_ib=self.base_ib,
            base_config=self.base_config,
            edt_tool=self.edt_tool,
            temp_dir=self.temp_dir,
            v8_tool=self.v8_tool,
            logger=self.logger,
            entity_type="обработок/отчетов"
        )
    
    def _find_processor_files(self, xml_path: Path) -> List[Tuple[Path, str, str]]:
        """
        Находит все файлы обработок и отчетов в XML директории.
        
        Поддерживает две структуры:
        1. EDT структура: ExternalDataProcessors/*.xml и ExternalReports/*.xml
        2. Обычная XML структура: файл.xml + каталог файл/ в той же директории
        
        Args:
            xml_path: Путь к директории с XML файлами
            
        Returns:
            list: Список кортежей (xml_file_path, output_extension, output_name)
        """
        files = []
        if xml_path.is_file():
            candidates = [xml_path]
        else:
            candidates = sorted(xml_path.glob('*.xml'))
            for folder in ('ExternalDataProcessors', 'ExternalReports'):
                candidates.extend(sorted((xml_path / folder).glob('*.xml')))
        for xml_file in candidates:
            try:
                root = ET.parse(xml_file).getroot()
            except ET.ParseError as error:
                raise ValidationError(f"Некорректный XML: {xml_file}") from error
            objects = [node for node in root if node.tag.rsplit('}', 1)[-1] in ('ExternalDataProcessor', 'ExternalReport')]
            if not objects:
                if xml_path.is_file():
                    raise ValidationError(f"XML не содержит внешнюю обработку или отчёт: {xml_file}")
                continue
            node = objects[0]
            extension = '.erf' if node.tag.rsplit('}', 1)[-1] == 'ExternalReport' else '.epf'
            if self.env_vars.get('ScriptName', '').lower() == 'dp2erf' and extension != '.erf':
                continue
            name = xml_file.stem
            for prop in node:
                if prop.tag.rsplit('}', 1)[-1] == 'Properties':
                    for field in prop:
                        if field.tag.rsplit('}', 1)[-1] == 'Name' and field.text:
                            name = field.text
            if name in ('.', '..') or any(char in name for char in '/\\:'):
                raise ValidationError(f"Недопустимое имя внешнего объекта: {xml_file}")
            files.append((xml_file, extension, name))
        return files

    def _process_files_batch(
        self,
        processor_files: List[Tuple[Path, str, str]],
        ib_connection: str,
        output_dir: Path,
        progress_base: int,
        progress_span: int
    ) -> None:
        """
        Обрабатывает пакет файлов обработок/отчетов.
        
        Args:
            processor_files: Список кортежей (xml_file, extension, name)
            ib_connection: Строка подключения к ИБ
            output_dir: Директория для выходных файлов
            progress_base: Базовое значение прогресса (начало диапазона)
            progress_span: Диапазон прогресса (размер диапазона)
        
        Raises:
            ToolExecutionError: Если ошибка при конвертации файла
        """
        output_names = [f'{name}{extension}'.casefold() for _, extension, name in processor_files]
        if len(output_names) != len(set(output_names)):
            raise ValidationError("Повтор имён выходных файлов внешних объектов")

        self._normalize_cleanup_flag()
        assert self.temp_dir is not None, "temp_dir должен быть инициализирован"
        generated = self.temp_dir / f'batch_{uuid4().hex}'
        generated.mkdir()
        
        # Конвертируем каждый файл
        total_files = len(processor_files)
        for idx, (xml_file, extension, name) in enumerate(processor_files, 1):
            self.log_info(f"Конвертация {idx}/{total_files}: {name}{extension}")
            
            assert self.temp_dir is not None, "temp_dir должен быть инициализирован"
            log_file = self.temp_dir / f'load_{name}.log'
            
            staging = self.temp_dir / f'object_{uuid4().hex}'
            staging.mkdir()
            result = self.v8_tool.load_external_processor(
                ib_connection=ib_connection, xml_file=xml_file,
                output_dir=staging, log_file=log_file,
            )
            created = staging / f'{name}{extension}'
            if result != 0 or not created.is_file():
                raise ToolExecutionError(f"Выходной файл не создан: {name}{extension}", temp_dir=self.temp_dir)
            destination = generated / created.name
            self._validate_export_path(destination)
            shutil.copy2(created, destination)
            self.log_success(f"Создан файл: {destination}")

            # Обновляем прогресс
            progress = progress_base + int((idx / total_files) * progress_span)
            self.report_progress(f"Обработано {idx}/{total_files}", progress)
        self._publish_directory(generated, output_dir, 'V8_DP_CLEAN_DST')
    
    def _convert_from_edt(self) -> int:
        """
        Конвертирует обработки/отчеты из EDT проекта в EPF/ERF файлы.
        
        Последовательность: EDT -> XML -> EPF/ERF
        
        Returns:
            int: Код возврата (0 - успех, 1 - ошибка)
        """
        self.log_info("Конвертация EDT -> EPF/ERF")
        self.report_progress("Конвертация EDT -> EPF/ERF", 0)
        
        # Проверяем доступность EDT инструмента
        if not self.edt_tool.is_available():
            raise ToolNotFoundError(
                "EDT инструмент (1cedtcli) не найден. " +
                "Установите EDT или укажите путь в переменной EDTCLI_TOOL"
            )
        
        # Создаем временные директории
        assert self.temp_dir is not None, "temp_dir должен быть инициализирован"
        temp_xml = self.temp_dir / 'tmp_xml'
        _ = temp_xml.mkdir(exist_ok=True)
        
        edt_workspace = self.temp_dir / 'edt_ws'
        _ = edt_workspace.mkdir(exist_ok=True)
        
        try:
            # Этап 1: Экспорт EDT -> XML
            self.start_stage("Этап 1/3: Экспорт EDT проекта в XML...")
            self.report_progress("Экспорт EDT -> XML", 10)
            
            result = self.edt_tool.export_to_xml(
                edt_project=Path(self.src_path),
                xml_output=temp_xml,
                workspace=edt_workspace
            )
            
            if result != 0:
                raise ToolExecutionError(
                    "Ошибка при экспорте EDT проекта в XML",
                    temp_dir=self.temp_dir
                )
            
            self.end_stage("EDT проект успешно экспортирован в XML")
            self.report_progress("Экспорт EDT -> XML завершен", 30)
            
            # Этап 2: Подготовка базовой ИБ
            self.start_stage("Этап 2/3: Подготовка базовой ИБ...")
            self.report_progress("Подготовка базовой ИБ", 40)
            
            ib_connection = self._prepare_base_ib()
            self.end_stage("Базовая ИБ готова")
            self.report_progress("Базовая ИБ готова", 50)
            
            # Этап 3: Конвертация XML -> EPF/ERF
            self.start_stage("Этап 3/3: Конвертация обработок и отчетов...")
            self.report_progress("Конвертация XML -> EPF/ERF", 60)
            
            # Находим все файлы обработок и отчетов
            processor_files = self._find_processor_files(temp_xml)
            
            if not processor_files:
                raise ValidationError(f"Не найдено подходящих обработок или отчётов: {self.src_path}")
            
            self.log_info(f"Найдено файлов для конвертации: {len(processor_files)}")
            
            # Используем общий метод для обработки файлов
            self._process_files_batch(
                processor_files=processor_files,
                ib_connection=ib_connection,
                output_dir=Path(self.dst_path),
                progress_base=60,
                progress_span=35
            )
            
            self.end_stage(f"Все файлы успешно сконвертированы в: {self.dst_path}")
            self.report_progress("Конвертация завершена", 100)
            
            return 0
            
        except Exception as e:
            self.log_error(f"Ошибка при конвертации EDT -> EPF/ERF: {e}")
            if self.temp_manager:
                self.temp_manager.preserve_on_error()
            raise
    
    def _convert_from_xml(self) -> int:
        """
        Конвертирует обработки/отчеты из XML файлов в EPF/ERF файлы.
        
        Последовательность: XML -> EPF/ERF
        
        Returns:
            int: Код возврата (0 - успех, 1 - ошибка)
        """
        self.log_info("Конвертация XML -> EPF/ERF")
        self.report_progress("Конвертация XML -> EPF/ERF", 0)
        
        processor_files = self._find_processor_files(Path(self.src_path))
        if not processor_files:
            raise ValidationError(f"Не найдено подходящих обработок или отчётов: {self.src_path}")
        try:
            # Этап 1: Подготовка базовой ИБ
            self.start_stage("Этап 1/2: Подготовка базовой ИБ...")
            self.report_progress("Подготовка базовой ИБ", 10)
            
            ib_connection = self._prepare_base_ib()
            self.end_stage("Базовая ИБ готова")
            self.report_progress("Базовая ИБ готова", 30)
            
            # Этап 2: Конвертация XML -> EPF/ERF
            self.start_stage("Этап 2/2: Конвертация обработок и отчетов...")
            self.report_progress("Конвертация XML -> EPF/ERF", 40)
            
            # Находим все файлы обработок и отчетов
            xml_path = Path(self.src_path)
            processor_files = self._find_processor_files(xml_path)
            
            if not processor_files:
                raise ValidationError(f"Не найдено подходящих обработок или отчётов: {self.src_path}")
            
            self.log_info(f"Найдено файлов для конвертации: {len(processor_files)}")
            
            # Используем общий метод для обработки файлов
            self._process_files_batch(
                processor_files=processor_files,
                ib_connection=ib_connection,
                output_dir=Path(self.dst_path),
                progress_base=40,
                progress_span=55
            )
            
            self.end_stage(f"Все файлы успешно сконвертированы в: {self.dst_path}")
            self.report_progress("Конвертация завершена", 100)
            
            return 0
            
        except Exception as e:
            self.log_error(f"Ошибка при конвертации XML -> EPF/ERF: {e}")
            if self.temp_manager:
                self.temp_manager.preserve_on_error()
            raise
