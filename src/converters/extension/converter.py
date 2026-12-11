"""
Конвертер для расширений 1С.

Поддерживает конвертацию расширений между форматами:
- EDT -> CFE
- XML -> CFE
- IB -> CFE
"""

import shutil
import xml.etree.ElementTree as ET
from uuid import uuid4
from pathlib import Path
from typing import Dict, Optional, Callable

from core.conversion_lock import run_tool
from ..base.converter import (
    BaseConverter,
    SourceType,
    ValidationError,
    ToolNotFoundError,
    ToolExecutionError
)
from ..base.tools import V8ToolWrapper, IbcmdToolWrapper, EdtToolWrapper
from ..base.ib_utils import parse_ib_reference


class ExtensionConverter(BaseConverter):
    """
    Конвертер для расширений 1С.
    
    Поддерживает конвертацию из EDT, XML и InfoBase в формат CFE.
    Использует инструменты 1cv8.exe (designer) или ibcmd.exe в зависимости
    от настроек.
    
    Args:
        env_vars: Словарь переменных окружения из .env файлов
        silent: Если True, подавляет вывод в консоль
        progress_callback: Опциональный callback для отчета о прогрессе
    """
    
    ext_name: str
    base_ib: str
    base_config: str
    convert_tool: str
    v8_tool: V8ToolWrapper
    ibcmd_tool: IbcmdToolWrapper
    edt_tool: EdtToolWrapper
    
    def __init__(
        self, 
        env_vars: Dict[str, str], 
        silent: bool = False,
        progress_callback: Optional[Callable[[str, int], None]] = None,
        debug: bool = False
    ):
        super().__init__(env_vars, silent, progress_callback, debug)
        
        # Параметры расширения
        self.ext_name = env_vars.get('V8_EXT_NAME', '')
        self.base_ib = env_vars.get('V8_BASE_IB', '')
        self.base_config = env_vars.get('V8_BASE_CONFIG', '')
        self.convert_tool = env_vars.get(
            'V8_CONVERT_TOOL', 'designer'
        ).strip().lower()
        
        # Инициализация инструментов
        self.v8_tool = V8ToolWrapper(env_vars, self.logger)
        self.ibcmd_tool = IbcmdToolWrapper(env_vars, self.logger)
        self.edt_tool = EdtToolWrapper(env_vars, self.logger)
    
    def get_output_extension(self) -> str:
        """
        Возвращает расширение выходного файла.
        
        Returns:
            str: '.cfe'
        """
        return '.cfe'
    
    
    
    def cleanup_flag(self, source_type: SourceType) -> str:
        script = self.env_vars.get('ScriptName', '').lower()
        return 'V8_EXT_CLEAN_DST' if source_type == SourceType.CFE_FILE and script in ('ext2xml', 'ext2edt') else ''

    def cleanup_paths(self):
        paths = super().cleanup_paths()
        if self.convert_tool == 'ibcmd' and self.env_vars.get('IBCMD_DATA'):
            paths += (Path(self.env_vars['IBCMD_DATA']),)
        if self.base_ib:
            server, _, base_path = parse_ib_reference(self.base_ib)
            if not server:
                paths += (Path(base_path or self.base_ib),)
        elif self.base_config:
            paths += (Path(self.base_config),)
        return paths

    def _validate_specific(self) -> None:
        """
        Специфичная валидация для конвертера расширений.
        
        Проверяет:
        - Для ext2cfe: указан параметр V8_EXT_NAME и dst_path указывает на файл .cfe
        - Для ext2xml, ext2edt: dst_path указывает на директорию
        
        Raises:
            ValidationError: Если параметры некорректны
        """
        # Получаем тип конвертации
        script_name = self.env_vars.get('ScriptName', '').lower()
        if Path(self.src_path).exists():
            self._validate_route(self.detect_source_type())
        
        dst_path_obj = Path(self.dst_path)
        
        if script_name == 'ext2ib':
            if not self.ext_name:
                raise ValidationError(
                    "Не указан параметр V8_EXT_NAME (имя расширения)."
                )
            if self.convert_tool not in ['designer', 'ibcmd']:
                raise ValidationError(
                    "V8_CONVERT_TOOL для ext2ib должен быть designer или ibcmd, "
                    f"получено: {self.convert_tool}"
                )
            self._validate_binary_env_flag('V8_IB_UPDATE')
            is_server, server, base = parse_ib_reference(self.dst_path)
            if is_server and not (server and base):
                raise ValidationError(
                    f"Некорректная серверная ИБ в V8_DST_PATH: {self.dst_path}"
                )
            if not is_server:
                ib_path = Path(base or self.dst_path)
                if not (ib_path / '1cv8.1cd').exists():
                    raise ValidationError(
                        f"V8_DST_PATH должен указывать на существующую файловую ИБ: {self.dst_path}"
                    )
            return

        # Для конвертации в CFE файл
        if script_name == 'ext2cfe':
            # Проверка обязательного параметра V8_EXT_NAME
            if not self.ext_name:
                raise ValidationError(
                    "Не указан параметр V8_EXT_NAME (имя расширения). " +
                    "Этот параметр обязателен для конвертации расширений в CFE."
                )
            
            if dst_path_obj.suffix.lower() != '.cfe':
                raise ValidationError(
                    f"V8_DST_PATH должен указывать на файл .cfe для {script_name}, " +
                    f"получено: {self.dst_path}"
                )
        # Для конвертации в XML или EDT
        elif script_name in ['ext2xml', 'ext2edt']:
            # Для XML и EDT нужна директория, а не файл
            if dst_path_obj.is_file():
                raise ValidationError(
                    f"V8_DST_PATH должен указывать на директорию для {script_name}, " +
                    f"а не на файл. Получено: {self.dst_path}"
                )
        else:
            # Для неизвестных типов конвертации используем старую логику
            if not self.ext_name:
                raise ValidationError(
                    "Не указан параметр V8_EXT_NAME (имя расширения). " +
                    "Этот параметр обязателен для конвертации расширений."
                )
            
            if dst_path_obj.suffix.lower() != '.cfe':
                raise ValidationError(
                    f"V8_DST_PATH должен указывать на файл .cfe, " +
                    f"получено: {self.dst_path}"
                )
    
    def _validate_route(self, source_type: SourceType) -> None:
        script = self.env_vars.get('ScriptName', '').lower()
        allowed = {
            'ext2xml': (SourceType.CFE_FILE,), 'ext2edt': (SourceType.CFE_FILE,),
            'ext2cfe': (SourceType.XML, SourceType.EDT, SourceType.FILE_IB, SourceType.SERVER_IB),
            'ext2ib': (SourceType.CFE_FILE, SourceType.XML, SourceType.EDT),
        }
        if script not in allowed:
            return
        if source_type not in allowed[script]:
            raise ValidationError(f"Режим {script} не поддерживает {source_type.value}; ожидаются {[t.value for t in allowed[script]]}")
        if source_type in (SourceType.XML, SourceType.EDT):
            source = Path(self.src_path)
            metadata = source / ('Configuration.xml' if source_type == SourceType.XML else 'src/Configuration/Configuration.mdo')
            if not metadata.is_file():
                raise ValidationError(f"Ожидается проект расширения: {source}")
            tree = ET.parse(metadata)
            if not any(node.tag.rsplit('}', 1)[-1].lower() == 'configurationextensionpurpose' for node in tree.iter()):
                raise ValidationError(f"Источник не является расширением: {source}")

    def _do_convert(self) -> int:
        """
        Выполняет конвертацию расширения.
        
        Определяет тип источника и вызывает соответствующий метод конвертации.
        
        Returns:
            int: Код возврата (0 - успех, 1 - ошибка)
        """
        # Определяем тип источника
        source_type = self.detect_source_type()
        self._validate_route(source_type)
        self.log_info(f"Тип источника: {source_type.value}")
        self.log_info(f"Имя расширения: {self.ext_name}")

        if self.env_vars.get('ScriptName', '').lower() == 'ext2ib':
            return self._convert_to_ib(source_type)
        
        # Маршрутизация по типу источника
        if source_type == SourceType.EDT:
            return self._convert_from_edt()
        elif source_type == SourceType.XML:
            return self._convert_from_xml()
        elif source_type in [SourceType.FILE_IB, SourceType.SERVER_IB]:
            return self._convert_from_ib()
        elif source_type == SourceType.CFE_FILE:
            return self._convert_from_cfe()
        else:
            raise ValidationError(
                f"Неподдерживаемый тип источника: {source_type.value}. " +
                f"Поддерживаются: EDT, XML, InfoBase, CFE"
            )

    def _convert_to_ib(self, source_type: SourceType) -> int:
        """Загружает расширение из CFE, XML или EDT в целевую ИБ."""
        if source_type not in [SourceType.CFE_FILE, SourceType.XML, SourceType.EDT]:
            raise ValidationError(
                "ext2ib поддерживает источники CFE, XML и EDT"
            )
        assert self.temp_dir is not None, "temp_dir должна быть создана перед конвертацией"

        if self.convert_tool == 'ibcmd':
            if not self.ibcmd_tool.is_available():
                raise ToolNotFoundError("ibcmd.exe не найден в системе")
        elif not self.v8_tool.is_available():
            raise ToolNotFoundError("1cv8.exe не найден в системе")

        source_path = Path(self.src_path)
        if source_type == SourceType.EDT:
            if not self.edt_tool.is_available():
                raise ToolNotFoundError("EDT инструмент (1cedtcli/ring) не найден")
            xml_path = self.temp_dir / 'extension_xml'
            workspace = self.temp_dir / 'edt_ws'
            xml_path.mkdir(parents=True, exist_ok=True)
            workspace.mkdir(parents=True, exist_ok=True)
            result = self.edt_tool.export_to_xml(
                edt_project=source_path,
                xml_output=xml_path,
                workspace=workspace,
            )
            if result != 0:
                raise ToolExecutionError(
                    "Ошибка при экспорте EDT проекта расширения в XML",
                    temp_dir=self.temp_dir,
                )
            source_path = xml_path

        is_server, _, file_path = parse_ib_reference(self.dst_path)
        db_path = Path('.') if is_server else Path(file_path or self.dst_path)
        if self.convert_tool == 'ibcmd':
            if source_type == SourceType.CFE_FILE:
                result = self.ibcmd_tool.import_config_from_cf(
                    db_path=db_path,
                    cf_file=source_path,
                    extension_name=self.ext_name,
                    use_server=is_server,
                )
            else:
                result = self.ibcmd_tool.import_config_from_xml(
                    db_path=db_path,
                    xml_path=source_path,
                    extension_name=self.ext_name,
                    use_server=is_server,
                )
        else:
            log_file = self.temp_dir / 'load_extension.log'
            ib_connection = self.dst_path if is_server else str(db_path)
            if source_type == SourceType.CFE_FILE:
                result = self.v8_tool.load_config_from_cf(
                    ib_connection=ib_connection,
                    cf_file=source_path,
                    log_file=log_file,
                    extension_name=self.ext_name,
                )
            else:
                result = self.v8_tool.load_config_from_files(
                    ib_connection=ib_connection,
                    xml_path=source_path,
                    log_file=log_file,
                    extension_name=self.ext_name,
                )
        if result != 0:
            raise ToolExecutionError(
                "Ошибка при загрузке расширения в информационную базу",
                temp_dir=self.temp_dir,
            )

        self._update_infobase_if_requested(
            self.dst_path,
            self.convert_tool,
            self.v8_tool,
            self.ibcmd_tool,
            extension_name=self.ext_name,
        )
        self.report_progress("Конвертация завершена", 100)
        return 0
    
    def _prepare_base_ib(self) -> str:
        """
        Подготавливает базовую ИБ для загрузки расширения.
        
        Использует общий helper prepare_base_infobase из base.tools.
        
        Returns:
            str: Строка подключения к ИБ
            
        Raises:
            ToolNotFoundError: Если инструмент не найден
            ToolExecutionError: Если ошибка при создании/загрузке ИБ
        """
        from ..base.tools import prepare_base_infobase
        
        # Проверяем что temp_dir создана
        assert self.temp_dir is not None, "temp_dir должна быть создана перед конвертацией"
        
        return prepare_base_infobase(
            base_ib=self.base_ib,
            base_config=self.base_config,
            edt_tool=self.edt_tool,
            temp_dir=self.temp_dir,
            v8_tool=self.v8_tool,
            logger=self.logger,
            entity_type="расширения"
        )
    
    def _convert_from_edt(self) -> int:
        """
        Конвертирует расширение из EDT проекта в CFE файл.
        
        Последовательность: EDT -> XML -> IB -> CFE
        
        Returns:
            int: Код возврата (0 - успех, 1 - ошибка)
        """
        self.log_info("Конвертация EDT -> CFE")
        self.report_progress("Конвертация EDT -> CFE", 0)
        
        # Проверяем доступность EDT инструмента
        if not self.edt_tool.is_available():
            raise ToolNotFoundError(
                "EDT инструмент (1cedtcli/ring) не найден. " +
                "Установите EDT или укажите путь в переменной EDT_TOOL"
            )
        
        # Проверяем что temp_dir создана
        assert self.temp_dir is not None, "temp_dir должна быть создана перед конвертацией"
        
        # Создаем временные директории
        temp_xml = self.temp_dir / 'tmp_xml'
        _ = temp_xml.mkdir(exist_ok=True)
        
        edt_workspace = self.temp_dir / 'edt_ws'
        _ = edt_workspace.mkdir(exist_ok=True)
        
        try:
            # Этап 1: Экспорт EDT -> XML
            self.start_stage("Этап 1/4: Экспорт EDT проекта в XML...")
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
            self.start_stage("Этап 2/4: Подготовка базовой ИБ...")
            self.report_progress("Подготовка базовой ИБ", 40)
            
            ib_connection = self._prepare_base_ib()
            self.end_stage("Базовая ИБ готова")
            self.report_progress("Базовая ИБ готова", 50)
            
            # Этап 3: Загрузка расширения XML -> IB
            self.start_stage("Этап 3/4: Загрузка расширения в ИБ...")
            self.report_progress("Загрузка XML -> IB", 60)
            
            log_file = self.temp_dir / 'load_extension.log'
            
            result = self.v8_tool.load_config_from_files(
                ib_connection=ib_connection,
                xml_path=temp_xml,
                log_file=log_file,
                extension_name=self.ext_name
            )
            
            if result != 0:
                raise ToolExecutionError(
                    "Ошибка при загрузке расширения из XML",
                    temp_dir=self.temp_dir
                )
            
            self.end_stage("Расширение успешно загружено в ИБ")
            self.report_progress("Загрузка XML -> IB завершена", 75)
            
            # Этап 4: Выгрузка IB -> CFE
            self.start_stage("Этап 4/4: Выгрузка расширения в CFE файл...")
            self.report_progress("Выгрузка IB -> CFE", 80)
            
            output_file = Path(self.dst_path)
            dump_log_file = self.temp_dir / 'dump_extension.log'
            
            result = self.v8_tool.dump_config(
                ib_connection=ib_connection,
                output_file=output_file,
                log_file=dump_log_file,
                extension_name=self.ext_name
            )
            
            if result != 0:
                raise ToolExecutionError(
                    "Ошибка при выгрузке расширения в CFE файл",
                    temp_dir=self.temp_dir
                )
            
            # Проверяем что файл создан
            if not output_file.exists():
                raise ToolExecutionError(
                    f"Выходной файл не создан: {output_file}",
                    temp_dir=self.temp_dir
                )
            
            self.end_stage(f"Расширение успешно выгружено в: {output_file}")
            self.report_progress("Конвертация завершена", 100)
            
            return 0
            
        except Exception as e:
            self.log_error(f"Ошибка при конвертации EDT -> CFE: {e}")
            if self.temp_manager:
                self.temp_manager.preserve_on_error()
            raise
    
    def _convert_from_xml(self) -> int:
        """
        Конвертирует расширение из XML файлов в CFE файл.
        
        Последовательность: XML -> IB -> CFE
        
        Returns:
            int: Код возврата (0 - успех, 1 - ошибка)
        """
        self.log_info("Конвертация XML -> CFE")
        self.report_progress("Конвертация XML -> CFE", 0)
        
        # Проверяем доступность инструмента
        if self.convert_tool == 'ibcmd':
            if not self.ibcmd_tool.is_available():
                raise ToolNotFoundError(
                    "ibcmd.exe не найден. " +
                    "Установите платформу 1С или укажите путь в переменной IBCMD_TOOL"
                )
        else:
            if not self.v8_tool.is_available():
                raise ToolNotFoundError(
                    "1cv8.exe не найден. " +
                    "Установите платформу 1С или укажите путь в переменной V8_TOOL"
                )
        
        # Проверяем что temp_dir создана
        assert self.temp_dir is not None, "temp_dir должна быть создана перед конвертацией"
        
        try:
            # Этап 1: Подготовка базовой ИБ
            self.log_info("Этап 1/3: Подготовка базовой ИБ...")
            self.report_progress("Подготовка базовой ИБ", 10)
            
            ib_connection = self._prepare_base_ib()
            self.report_progress("Базовая ИБ готова", 30)
            
            # Этап 2: Загрузка расширения XML -> IB
            self.start_stage("Этап 2/3: Загрузка расширения в ИБ...")
            self.report_progress("Загрузка XML -> IB", 40)
            
            log_file = self.temp_dir / 'load_extension.log'
            
            result = self.v8_tool.load_config_from_files(
                ib_connection=ib_connection,
                xml_path=Path(self.src_path),
                log_file=log_file,
                extension_name=self.ext_name
            )
            
            if result != 0:
                raise ToolExecutionError(
                    "Ошибка при загрузке расширения из XML",
                    temp_dir=self.temp_dir
                )
            
            self.end_stage("Расширение успешно загружено в ИБ")
            self.report_progress("Загрузка XML -> IB завершена", 60)
            
            # Этап 3: Выгрузка IB -> CFE
            self.start_stage("Этап 3/3: Выгрузка расширения в CFE файл...")
            self.report_progress("Выгрузка IB -> CFE", 70)
            
            output_file = Path(self.dst_path)
            dump_log_file = self.temp_dir / 'dump_extension.log'
            
            if self.convert_tool == 'ibcmd':
                # Используем ibcmd для выгрузки
                self.log_info("Использование ibcmd для выгрузки расширения...")
                
                is_server, _, base = parse_ib_reference(ib_connection)
                result = self.ibcmd_tool.save_config(
                    db_path=Path('.') if is_server else Path(base or ib_connection),
                    output_file=output_file,
                    extension_name=self.ext_name,
                    server_reference=ib_connection if is_server else None,
                )

                if result != 0:
                    raise ToolExecutionError(
                        "Ошибка при выгрузке расширения через ibcmd",
                        temp_dir=self.temp_dir
                    )
            else:
                # Используем designer для выгрузки
                self.log_info("Использование designer для выгрузки расширения...")
                
                result = self.v8_tool.dump_config(
                    ib_connection=ib_connection,
                    output_file=output_file,
                    log_file=dump_log_file,
                    extension_name=self.ext_name
                )
                
                if result != 0:
                    raise ToolExecutionError(
                        "Ошибка при выгрузке расширения через designer",
                        temp_dir=self.temp_dir
                    )
            
            # Проверяем что файл создан
            if not output_file.exists():
                raise ToolExecutionError(
                    f"Выходной файл не создан: {output_file}",
                    temp_dir=self.temp_dir
                )
            
            self.end_stage(f"Расширение успешно выгружено в: {output_file}")
            self.report_progress("Конвертация завершена", 100)
            
            return 0
            
        except Exception as e:
            self.log_error(f"Ошибка при конвертации XML -> CFE: {e}")
            if self.temp_manager:
                self.temp_manager.preserve_on_error()
            raise
    
    def _convert_from_ib(self) -> int:
        """
        Конвертирует расширение из информационной базы в CFE файл.
        
        Последовательность: IB -> CFE
        
        Returns:
            int: Код возврата (0 - успех, 1 - ошибка)
        """
        self.log_info("Конвертация IB -> CFE")
        self.report_progress("Конвертация IB -> CFE", 0)
        
        # Проверяем доступность инструмента
        if self.convert_tool == 'ibcmd':
            if not self.ibcmd_tool.is_available():
                raise ToolNotFoundError(
                    "ibcmd.exe не найден. " +
                    "Установите платформу 1С или укажите путь в переменной IBCMD_TOOL"
                )
        else:
            if not self.v8_tool.is_available():
                raise ToolNotFoundError(
                    "1cv8.exe не найден. " +
                    "Установите платформу 1С или укажите путь в переменной V8_TOOL"
                )
        
        # Проверяем что temp_dir создана
        assert self.temp_dir is not None, "temp_dir должна быть создана перед конвертацией"
        
        try:
            output_file = Path(self.dst_path)
            
            from ..base.ib_utils import parse_ib_reference
            is_server, _, base = parse_ib_reference(self.src_path)
            ib_connection = self.src_path if is_server else (base or self.src_path)
            
            self.log_info(f"Подключение к ИБ: {ib_connection}")
            self.log_info(f"Выгрузка расширения: {self.ext_name}")
            
            if self.convert_tool == 'ibcmd':
                # Используем ibcmd для выгрузки
                self.log_info("Использование ibcmd для выгрузки расширения...")
                self.report_progress("Выгрузка расширения", 30)
                
                if not is_server:
                    db_path = Path(base or self.src_path)
                else:
                    db_path = Path(self.src_path)
                
                result = self.ibcmd_tool.save_config(
                    db_path=db_path,
                    output_file=output_file,
                    extension_name=self.ext_name,
                    server_reference=self.src_path if is_server else None,
                )
                
                if result != 0:
                    raise ToolExecutionError(
                        "Ошибка при выгрузке расширения через ibcmd",
                        temp_dir=self.temp_dir
                    )
                
            else:
                # Используем designer для выгрузки
                self.log_info("Использование designer для выгрузки расширения...")
                self.report_progress("Выгрузка расширения", 30)
                
                log_file = self.temp_dir / 'dump_extension.log'
                
                result = self.v8_tool.dump_config(
                    ib_connection=ib_connection,
                    output_file=output_file,
                    log_file=log_file,
                    extension_name=self.ext_name
                )
                
                if result != 0:
                    raise ToolExecutionError(
                        "Ошибка при выгрузке расширения через designer",
                        temp_dir=self.temp_dir
                    )
            
            # Проверяем что файл создан
            if not output_file.exists():
                raise ToolExecutionError(
                    f"Выходной файл не создан: {output_file}",
                    temp_dir=self.temp_dir
                )
            
            self.end_stage(f"Расширение успешно выгружено в: {output_file}")
            self.report_progress("Конвертация завершена", 100)
            
            return 0
            
        except Exception as e:
            self.log_error(f"Ошибка при конвертации IB -> CFE: {e}")
            if self.temp_manager:
                self.temp_manager.preserve_on_error()
            raise

    
    def _convert_from_cfe(self) -> int:
        script = self.env_vars.get('ScriptName', '').lower()
        if script not in ('ext2xml', 'ext2edt'):
            raise ValidationError(f"Неподдерживаемый режим CFE: {script}")
        if self.convert_tool not in ('designer', 'ibcmd'):
            raise ValidationError("V8_CONVERT_TOOL должен быть designer или ibcmd")
        assert self.temp_dir is not None
        self.validate_cleanup()
        self._validate_export_path(Path(self.dst_path))
        if not self.ext_name:
            self.ext_name = Path(self.src_path).stem.split('.', 1)[-1]
        ibcmd = self.ibcmd_tool
        is_server, server, base = parse_ib_reference(self.base_ib)
        if self.convert_tool == 'ibcmd' and is_server:
            if not server or not base:
                raise ValidationError("V8_BASE_IB должна содержать сервер и имя ИБ")
            bound = parse_ib_reference(self.env_vars.get('V8_BASE_IB_DB_REF', ''))
            if bound != (is_server, server, base):
                raise ValidationError("V8_BASE_IB_DB_REF не совпадает с выбранной V8_BASE_IB")
            db_server = self.env_vars.get('V8_BASE_IB_DB_SERVER', '').strip()
            db_name = self.env_vars.get('V8_BASE_IB_DB_NAME', '').strip()
            if not db_server or not db_name:
                raise ValidationError("Для серверной V8_BASE_IB задайте V8_BASE_IB_DB_SERVER и V8_BASE_IB_DB_NAME")
            ibcmd = IbcmdToolWrapper({**self.env_vars, 'V8_IB_SERVER': db_server, 'V8_IB_NAME': db_name}, self.logger)
            ibcmd.work_dir = self.temp_dir
        if script == 'ext2edt' and not self.edt_tool.is_available():
            raise ToolNotFoundError("EDT CLI не найден")
        connection = self._prepare_base_ib()
        is_server, _, file_path = parse_ib_reference(connection)
        work = self.temp_dir / f'extension_{uuid4().hex}'
        work.mkdir()
        xml = work / 'xml'
        xml.mkdir()
        if self.convert_tool == 'ibcmd':
            result = ibcmd.import_config_from_cf(
                db_path=Path(file_path) if not is_server else Path('.'), cf_file=Path(self.src_path),
                extension_name=self.ext_name, use_server=is_server, allow_fallback=False,
            )
        else:
            result = self.v8_tool.load_config_from_cf(connection, Path(self.src_path), work / 'load.log', extension_name=self.ext_name)
        if result != 0:
            raise ToolExecutionError("Ошибка загрузки CFE", temp_dir=self.temp_dir)
        if self.convert_tool == 'ibcmd':
            result = ibcmd.export_config_to_files(
                db_path=Path(file_path) if not is_server else Path('.'), output_dir=xml,
                extension_name=self.ext_name, server_reference=connection if is_server else None,
            )
        else:
            result = self.v8_tool.dump_config_to_files(connection, xml, work / 'dump.log', extension_name=self.ext_name)
        if result != 0 or not (xml / 'Configuration.xml').is_file():
            raise ToolExecutionError("XML расширения не создан", temp_dir=self.temp_dir)
        metadata = ET.parse(xml / 'Configuration.xml').getroot()
        configurations = [node for node in metadata if node.tag.rsplit('}', 1)[-1] == 'Configuration']
        if len(configurations) != 1:
            raise ToolExecutionError("XML не содержит метаданные расширения", temp_dir=self.temp_dir)
        properties = next((node for node in configurations[0] if node.tag.rsplit('}', 1)[-1] == 'Properties'), None)
        fields = {node.tag.rsplit('}', 1)[-1]: node.text for node in properties} if properties is not None else {}
        if fields.get('Name') != self.ext_name or not fields.get('ConfigurationExtensionPurpose'):
            raise ToolExecutionError("Выгружено другое расширение или основная конфигурация", temp_dir=self.temp_dir)
        generated = xml
        if script == 'ext2edt':
            generated = work / 'project'
            result = self.edt_tool.import_configuration_files_to_edt_project(
                xml_source_path=xml, edt_project_path=generated, workspace_path=work / 'workspace', entity_type="расширения",
            )
            if result != 0 or not (generated / '.project').is_file() or not (generated / 'src').is_dir():
                raise ToolExecutionError("EDT-проект расширения не создан", temp_dir=self.temp_dir)
        self._publish_directory(generated, Path(self.dst_path), 'V8_EXT_CLEAN_DST')
        return 0
