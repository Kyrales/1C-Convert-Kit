#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Интеграционные тесты для конвертации 1С проектов
Тестируют полный цикл конвертации с реальными инструментами 1С
"""

import os
import subprocess
import sys
import pytest
import shutil
from pathlib import Path

# Добавляем корневую директорию проекта в путь
project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root / 'src'))

from core.convert import run_conversion, load_env_file, merge_env_files
from converters.base.tools import IbcmdToolWrapper, V8ToolWrapper
from converters.base.converter import Logger


def create_directory_link(link: Path, target: Path) -> None:
    if os.name == 'nt':
        result = subprocess.run(
            ['cmd.exe', '/c', 'mklink', '/J', str(link), str(target)],
            capture_output=True,
        )
        if result.returncode != 0:
            pytest.skip('Не удалось создать junction для проверки назначения')
    else:
        link.symlink_to(target, target_is_directory=True)


class TestConversionIntegration:
    """Интеграционные тесты конвертации"""
    
    output_dir: Path = project_root / 'tests' / 'fixtures' / 'output'
    
    @pytest.fixture(autouse=True)
    def setup_and_teardown(self):
        """Подготовка и очистка для каждого теста"""
        # Подготовка: создаем выходную директорию
        self.output_dir = project_root / 'tests' / 'fixtures' / 'output'
        self.output_dir.mkdir(parents=True, exist_ok=True)
        
        # Выполняем тест
        yield
        
        # Очистка: удаляем выходную директорию со всем содержимым
        if self.output_dir.exists():
            shutil.rmtree(self.output_dir, ignore_errors=True)

    def _create_file_ib_from_xml(
        self,
        base_env: Path,
        src_xml: Path,
        ib_dir: Path,
        env_name: str,
        error_message: str
    ) -> None:
        """
        Создает временную файловую информационную базу из XML конфигурации.
        
        Args:
            base_env: Путь к базовому .env файлу для инструментов 1С
            src_xml: Путь к директории с XML файлами конфигурации
            ib_dir: Путь к каталогу создаваемой файловой ИБ
            env_name: Имя временного .env файла для сценария conf2ib
            error_message: Текст ошибки для assert при неуспешной конвертации
        Raises:
            AssertionError: Если конвертация завершилась ошибкой или ИБ не создана корректно
        """
        tmp_env = self.output_dir / env_name
        with open(tmp_env, 'w', encoding='utf-8') as f:
            _ = f.write('ScriptName=conf2ib\n')
            _ = f.write(f'V8_SRC_PATH="{str(src_xml)}"\n')
            _ = f.write(f'V8_DST_PATH="{str(ib_dir)}"\n')
        exit_code = run_conversion([str(base_env), str(tmp_env)])
        assert exit_code == 0, error_message
        assert ib_dir.exists(), f"Директория ИБ не создана: {ib_dir}"
        assert (ib_dir / '1Cv8.1CD').exists(), "Файл 1Cv8.1CD не найден в каталоге ИБ"
    
    def _clear_server_ib_with_cf(self, base_env: Path, server_ib: str, cf_file: Path) -> None:
        """
        Очищает серверную информационную базу загрузкой пустого CF через 1cv8.exe (DESIGNER).
        
        Args:
            base_env: Путь к базовому .env файлу (пути к 1cv8.exe)
            server_ib: Подключение к серверной ИБ в формате /Sserver\\base
            cf_file: Путь к CF файлу пустой конфигурации для загрузки
        Raises:
            AssertionError: Если загрузка CF завершилась с ошибкой
        """
        env_vars = load_env_file(str(base_env), silent=True) or {}
        logger = Logger(silent=False, debug=False)
        v8 = V8ToolWrapper(env_vars, logger)
        log_file = self.output_dir / 'clear_server_ib.log'
        exit_code = v8.load_config_from_cf(server_ib, cf_file, log_file)
        assert exit_code == 0, "Очистка серверной ИБ пустым CF завершилась с ошибкой"
    
    def _dump_server_ib_to_xml_designer(self, base_env: Path, server_ib: str, dst_xml_dir: Path) -> None:
        """
        Выгружает конфигурацию серверной ИБ в XML через 1cv8.exe (DESIGNER) для проверки состояния.
        
        Args:
            base_env: Путь к базовому .env файлу (пути к 1cv8.exe)
            server_ib: Подключение к серверной ИБ в формате /Sserver\\base
            dst_xml_dir: Папка назначения для XML выгрузки конфигурации
        Raises:
            AssertionError: Если выгрузка XML завершилась с ошибкой
        """
        env_vars = load_env_file(str(base_env), silent=True) or {}
        logger = Logger(silent=False, debug=False)
        v8 = V8ToolWrapper(env_vars, logger)
        log_file = self.output_dir / 'dump_server_ib_xml.log'
        exit_code = v8.dump_config_to_files(server_ib, dst_xml_dir, log_file)
        assert exit_code == 0, "Выгрузка XML из серверной ИБ завершилась с ошибкой"
    
    def test_conf2cf_conversion(self):
        """
        Тест конвертации EDT конфигурации в CF файл
        
        Проверяет:
        - Успешное выполнение конвертации
        - Создание выходного .cf файла
        - Размер файла больше 0
        """
        # Arrange: подготовка путей к .env файлам
        base_env = project_root / 'tests' / 'fixtures' / 'base_test.env'
        project_env = project_root / 'tests' / 'fixtures' / 'test_conf2cf.env'
        
        # Проверяем наличие исходных файлов
        assert base_env.exists(), f"Базовый .env не найден: {base_env}"
        assert project_env.exists(), f"Проектный .env не найден: {project_env}"
        
        # Проверяем наличие исходного EDT проекта
        src_path = project_root / 'tests' / 'fixtures' / 'cf' / 'otusJenkinsExampleEDT'
        assert src_path.exists(), f"Исходный EDT проект не найден: {src_path}"
        assert (src_path / '.project').exists(), "Файл .project не найден в EDT проекте"
        
        # Act: выполняем конвертацию
        env_files = [str(base_env), str(project_env)]
        exit_code = run_conversion(env_files)
        
        # Assert: проверяем результат
        assert exit_code == 0, "Конвертация завершилась с ошибкой"
        
        # Проверяем создание выходного файла
        output_file = project_root / 'tests' / 'fixtures' / 'output' / 'otusJenkinsExampleEDT.cf'
        assert output_file.exists(), f"Выходной .cf файл не создан: {output_file}"
        
        # Проверяем размер файла
        file_size = output_file.stat().st_size
        assert file_size > 0, "Выходной файл пустой"
        assert file_size > 1024, f"Выходной файл слишком маленький: {file_size} байт"
        
        print(f"\n[OK] Конфигурация успешно сконвертирована")
        print(f"[OK] Размер файла: {file_size / (1024 * 1024):.2f} МБ")
    
    def test_ext2cfe_conversion(self):
        """
        Тест конвертации EDT расширения в CFE файл
        
        Проверяет:
        - Успешное выполнение конвертации
        - Создание выходного .cfe файла
        - Размер файла больше 0
        """
        # Arrange: подготовка путей к .env файлам
        base_env = project_root / 'tests' / 'fixtures' / 'base_test.env'
        project_env = project_root / 'tests' / 'fixtures' / 'test_ext2cfe.env'
        
        # Проверяем наличие исходных файлов
        assert base_env.exists(), f"Базовый .env не найден: {base_env}"
        assert project_env.exists(), f"Проектный .env не найден: {project_env}"
        
        # Проверяем наличие исходного EDT проекта расширения
        src_path = project_root / 'tests' / 'fixtures' / 'cfe' / 'otusJenkinsExampleEDT.Колонтитулы'
        assert src_path.exists(), f"Исходный EDT проект расширения не найден: {src_path}"
        assert (src_path / '.project').exists(), "Файл .project не найден в EDT проекте расширения"
        
        # Act: выполняем конвертацию
        env_files = [str(base_env), str(project_env)]
        exit_code = run_conversion(env_files)
        
        # Assert: проверяем результат
        assert exit_code == 0, "Конвертация завершилась с ошибкой"
        
        # Проверяем создание выходного файла
        output_file = project_root / 'tests' / 'fixtures' / 'output' / 'otusJenkinsExampleEDT.Колонтитулы.cfe'
        assert output_file.exists(), f"Выходной .cfe файл не создан: {output_file}"
        
        # Проверяем размер файла
        file_size = output_file.stat().st_size
        assert file_size > 0, "Выходной файл пустой"
        assert file_size > 512, f"Выходной файл слишком маленький: {file_size} байт"
        
        print(f"\n[OK] Расширение успешно сконвертировано")
        print(f"[OK] Размер файла: {file_size / 1024:.2f} КБ")
    
    def test_env_files_loading(self):
        """
        Тест загрузки и объединения .env файлов
        
        Проверяет:
        - Корректную загрузку базового .env
        - Корректную загрузку проектного .env
        - Правильное объединение параметров
        - Переопределение параметров из проектного .env
        """
        # Arrange
        base_env = project_root / 'tests' / 'fixtures' / 'base_test.env'
        project_env = project_root / 'tests' / 'fixtures' / 'test_conf2cf.env'
        
        # Act: загружаем файлы
        base_vars = load_env_file(str(base_env), silent=True)
        project_vars = load_env_file(str(project_env), silent=True)
        
        # Assert: проверяем базовый .env
        assert base_vars is not None, "Не удалось загрузить базовый .env"
        assert 'V8_TOOL' in base_vars, "V8_TOOL не найден в базовом .env"
        assert 'EDTCLI_TOOL' in base_vars, "EDTCLI_TOOL не найден в базовом .env"
        assert 'V8_TEMP' in base_vars, "V8_TEMP не найден в базовом .env"
        
        # Assert: проверяем проектный .env
        assert project_vars is not None, "Не удалось загрузить проектный .env"
        assert 'ScriptName' in project_vars, "ScriptName не найден в проектном .env"
        assert 'V8_SRC_PATH' in project_vars, "V8_SRC_PATH не найден в проектном .env"
        assert 'V8_DST_PATH' in project_vars, "V8_DST_PATH не найден в проектном .env"
        
        # Act: объединяем файлы
        merged_vars = merge_env_files([str(base_env), str(project_env)], silent=True)
        
        # Assert: проверяем объединение
        assert merged_vars is not None, "Не удалось объединить .env файлы"
        assert 'V8_TOOL' in merged_vars, "V8_TOOL потерян при объединении"
        assert 'ScriptName' in merged_vars, "ScriptName потерян при объединении"
        assert merged_vars['ScriptName'] == 'conf2cf', "Неверное значение ScriptName"
        
        print(f"\n[OK] Загружено параметров из базового .env: {len(base_vars)}")
        print(f"[OK] Загружено параметров из проектного .env: {len(project_vars)}")
        print(f"[OK] Всего параметров после объединения: {len(merged_vars)}")
    
    def test_dp2epf_conversion(self):
        """
        Тест конвертации EDT обработки в EPF файл
        
        Проверяет:
        - Успешное выполнение конвертации
        - Создание выходного .epf файла
        - Размер файла больше 0
        """
        # Arrange: подготовка путей к .env файлам
        base_env = project_root / 'tests' / 'fixtures' / 'base_test.env'
        project_env = project_root / 'tests' / 'fixtures' / 'test_dp2epf.env'
        
        # Проверяем наличие исходных файлов
        assert base_env.exists(), f"Базовый .env не найден: {base_env}"
        assert project_env.exists(), f"Проектный .env не найден: {project_env}"
        
        # Проверяем наличие исходного EDT проекта обработки
        src_path = project_root / 'tests' / 'fixtures' / 'epf' / 'ТестоваяОбработка'
        assert src_path.exists(), f"Исходный EDT проект обработки не найден: {src_path}"
        assert (src_path / '.project').exists(), "Файл .project не найден в EDT проекте обработки"
        
        # Act: выполняем конвертацию
        env_files = [str(base_env), str(project_env)]
        exit_code = run_conversion(env_files)
        
        # Assert: проверяем результат
        assert exit_code == 0, "Конвертация завершилась с ошибкой"
        
        # Проверяем создание выходного файла
        output_file = project_root / 'tests' / 'fixtures' / 'output' / 'ТестоваяОбработка.epf'
        assert output_file.exists(), f"Выходной .epf файл не создан: {output_file}"
        
        # Проверяем размер файла
        file_size = output_file.stat().st_size
        assert file_size > 0, "Выходной файл пустой"
        assert file_size > 512, f"Выходной файл слишком маленький: {file_size} байт"
        
        print(f"\n[OK] Обработка успешно сконвертирована")
        print(f"[OK] Размер файла: {file_size / 1024:.2f} КБ")
    
    def test_dp2epf_env_config(self):
        """
        Тест конфигурации .env файла для конвертации обработки
        
        Проверяет:
        - Корректность параметров в test_dp2epf.env
        - Наличие исходного EDT проекта
        - Правильность путей
        """
        # Arrange
        base_env = project_root / 'tests' / 'fixtures' / 'base_test.env'
        project_env = project_root / 'tests' / 'fixtures' / 'test_dp2epf.env'
        
        # Act: загружаем и объединяем .env файлы
        merged_vars = merge_env_files([str(base_env), str(project_env)], silent=True)
        
        # Assert: проверяем параметры
        assert merged_vars is not None, "Не удалось загрузить .env файлы"
        assert merged_vars['ScriptName'] == 'dp2epf', "Неверный ScriptName"
        assert 'V8_SRC_PATH' in merged_vars, "V8_SRC_PATH не найден"
        assert 'V8_DST_PATH' in merged_vars, "V8_DST_PATH не найден"
        
        # Проверяем исходный путь
        src_path = project_root / merged_vars['V8_SRC_PATH']
        assert src_path.exists(), f"Исходный путь не существует: {src_path}"
        assert (src_path / '.project').exists(), "Файл .project не найден"
        assert (src_path / 'DT-INF').exists(), "Папка DT-INF не найдена"
        assert (src_path / 'src').exists(), "Папка src не найдена"
        
        print(f"\n[OK] Конфигурация .env корректна")
        print(f"[OK] ScriptName: {merged_vars['ScriptName']}")
        print(f"[OK] Исходный путь: {merged_vars['V8_SRC_PATH']}")
        print(f"[OK] Выходной путь: {merged_vars['V8_DST_PATH']}")
    
    def test_conf2xml_conversion(self, tmp_path):
        """
        Тест конвертации CF конфигурации в XML формат
        
        Проверяет:
        - Успешное выполнение конвертации
        - Создание XML файлов
        - Наличие Configuration.xml
        """
        # Arrange: подготовка путей к .env файлам
        base_env = project_root / 'tests' / 'fixtures' / 'base_test.env'
        project_env = project_root / 'tests' / 'fixtures' / 'test_conf2xml.env'
        
        # Проверяем наличие исходных файлов
        assert base_env.exists(), f"Базовый .env не найден: {base_env}"
        assert project_env.exists(), f"Проектный .env не найден: {project_env}"
        
        # Проверяем наличие исходного CF файла
        src_path = project_root / 'tests' / 'fixtures' / 'edt_xml' / 'demo_otus_edt.cf'
        assert src_path.exists(), f"Исходный CF файл не найден: {src_path}"
        
        # Act: выполняем конвертацию
        env_files = [str(base_env), str(project_env)]
        output_dir = tmp_path / 'configuration.xml-export'
        exit_code = run_conversion(env_files, output_path=str(output_dir))
        
        # Assert: проверяем результат
        assert exit_code == 0, "Конвертация завершилась с ошибкой"
        
        # Проверяем создание XML файлов
        assert output_dir.exists(), f"Выходная директория не создана: {output_dir}"
        
        config_xml = output_dir / 'Configuration.xml'
        assert config_xml.exists(), f"Файл Configuration.xml не создан: {config_xml}"
        
        # Проверяем размер файла
        file_size = config_xml.stat().st_size
        assert file_size > 0, "Файл Configuration.xml пустой"
        
        print(f"\n[OK] Конфигурация успешно сконвертирована в XML")
        print(f"[OK] Размер Configuration.xml: {file_size / 1024:.2f} КБ")
    
    def test_conf2edt_conversion(self):
        """
        Тест конвертации CF конфигурации в EDT проект
        
        Проверяет:
        - Успешное выполнение конвертации
        - Создание EDT проекта
        - Наличие .project файла
        """
        # Arrange: подготовка путей к .env файлам
        base_env = project_root / 'tests' / 'fixtures' / 'base_test.env'
        project_env = project_root / 'tests' / 'fixtures' / 'test_conf2edt.env'
        
        # Проверяем наличие исходных файлов
        assert base_env.exists(), f"Базовый .env не найден: {base_env}"
        assert project_env.exists(), f"Проектный .env не найден: {project_env}"
        
        # Проверяем наличие исходного CF файла
        src_path = project_root / 'tests' / 'fixtures' / 'edt_xml' / 'demo_otus_edt.cf'
        assert src_path.exists(), f"Исходный CF файл не найден: {src_path}"
        
        # Act: выполняем конвертацию
        env_files = [str(base_env), str(project_env)]
        exit_code = run_conversion(env_files)
        
        # Assert: проверяем результат
        assert exit_code == 0, "Конвертация завершилась с ошибкой"
        
        # Проверяем создание EDT проекта
        output_dir = project_root / 'tests' / 'fixtures' / 'output' / 'demo_otus_edt'
        assert output_dir.exists(), f"Выходная директория не создана: {output_dir}"
        
        project_file = output_dir / '.project'
        assert project_file.exists(), f"Файл .project не создан: {project_file}"
        
        dt_inf = output_dir / 'DT-INF'
        assert dt_inf.exists(), f"Папка DT-INF не создана: {dt_inf}"
        
        src_dir = output_dir / 'src'
        assert src_dir.exists(), f"Папка src не создана: {src_dir}"
        
        print(f"\n[OK] Конфигурация успешно сконвертирована в EDT")
        print(f"[OK] EDT проект создан: {output_dir.name}")
    
    def test_ext2xml_conversion(self, tmp_path):
        """
        Тест конвертации CFE расширения в XML формат
        
        Проверяет:
        - Успешное выполнение конвертации
        - Создание XML файлов
        - Наличие Configuration.xml
        """
        # Arrange: подготовка путей к .env файлам
        base_env = project_root / 'tests' / 'fixtures' / 'base_test.env'
        project_env = project_root / 'tests' / 'fixtures' / 'test_ext2xml.env'
        
        # Проверяем наличие исходных файлов
        assert base_env.exists(), f"Базовый .env не найден: {base_env}"
        assert project_env.exists(), f"Проектный .env не найден: {project_env}"
        
        # Проверяем наличие исходного CFE файла
        src_path = project_root / 'tests' / 'fixtures' / 'edt_xml' / 'otusJenkinsExampleEDT.Колонтитулы.cfe'
        assert src_path.exists(), f"Исходный CFE файл не найден: {src_path}"
        
        # Act: выполняем конвертацию
        env_files = [str(base_env), str(project_env)]
        output_dir = tmp_path / 'extension.xml-export'
        output_dir.mkdir()
        marker = output_dir / 'existing.txt'
        marker.write_text('existing', encoding='utf-8')
        exit_code = run_conversion(env_files, output_path=str(output_dir))
        
        # Assert: проверяем результат
        assert exit_code == 0, "Конвертация завершилась с ошибкой"
        
        # Проверяем создание XML файлов
        assert output_dir.exists(), f"Выходная директория не создана: {output_dir}"
        
        config_xml = output_dir / 'Configuration.xml'
        assert config_xml.exists(), f"Файл Configuration.xml не создан: {config_xml}"
        assert not marker.exists()
        assert not (output_dir / src_path.stem).exists()
        
        # Проверяем размер файла
        file_size = config_xml.stat().st_size
        assert file_size > 0, "Файл Configuration.xml пустой"
        
        print(f"\n[OK] Расширение успешно сконвертировано в XML")
        print(f"[OK] Размер Configuration.xml: {file_size / 1024:.2f} КБ")
    
    def test_ext2edt_conversion(self, tmp_path):
        """
        Тест конвертации CFE расширения в EDT проект
        
        Проверяет:
        - Успешное выполнение конвертации
        - Создание EDT проекта
        - Наличие .project файла
        """
        # Arrange: подготовка путей к .env файлам
        base_env = project_root / 'tests' / 'fixtures' / 'base_test.env'
        project_env = project_root / 'tests' / 'fixtures' / 'test_ext2edt.env'
        
        # Проверяем наличие исходных файлов
        assert base_env.exists(), f"Базовый .env не найден: {base_env}"
        assert project_env.exists(), f"Проектный .env не найден: {project_env}"
        
        # Проверяем наличие исходного CFE файла
        src_path = project_root / 'tests' / 'fixtures' / 'edt_xml' / 'otusJenkinsExampleEDT.Колонтитулы.cfe'
        assert src_path.exists(), f"Исходный CFE файл не найден: {src_path}"
        
        # Act: выполняем конвертацию
        env_files = [str(base_env), str(project_env)]
        output_dir = tmp_path / 'extension.edt-project'
        exit_code = run_conversion(env_files, output_path=str(output_dir))
        
        # Assert: проверяем результат
        assert exit_code == 0, "Конвертация завершилась с ошибкой"
        
        # Проверяем создание EDT проекта
        assert output_dir.exists(), f"Выходная директория не создана: {output_dir}"
        
        project_file = output_dir / '.project'
        assert project_file.exists(), f"Файл .project не создан: {project_file}"
        assert not (output_dir / src_path.stem).exists()
        
        dt_inf = output_dir / 'DT-INF'
        assert dt_inf.exists(), f"Папка DT-INF не создана: {dt_inf}"
        
        src_dir = output_dir / 'src'
        assert src_dir.exists(), f"Папка src не создана: {src_dir}"
        
        print(f"\n[OK] Расширение успешно сконвертировано в EDT")
        print(f"[OK] EDT проект создан: {output_dir.name}")
    
    def test_subprocess_encoding(self):
        """
        Тест запуска конвертации через subprocess с проверкой кодировки вывода
        
        Проверяет:
        - Успешный запуск через subprocess (как в GUI)
        - Корректную декодировку вывода в различных кодировках (UTF-8, CP1251, CP866)
        - Отсутствие ошибок кодирования Unicode символов
        - Что все логи корректно выводятся без исключений
        """
        import subprocess
        
        # Arrange: подготовка путей к .env файлам
        base_env = project_root / 'tests' / 'fixtures' / 'base_test.env'
        project_env = project_root / 'tests' / 'fixtures' / 'test_dp2epf.env'
        
        # Проверяем наличие исходных файлов
        assert base_env.exists(), f"Базовый .env не найден: {base_env}"
        assert project_env.exists(), f"Проектный .env не найден: {project_env}"
        
        # Формируем команду для запуска через subprocess
        # Передаем конкретный .env файл, а не папку
        convert_script = project_root / 'src' / 'core' / 'convert.py'
        
        cmd = [
            sys.executable,
            str(convert_script),
            '--env',
            str(project_env)  # Передаем путь к конкретному .env файлу
        ]
        
        # Act: запускаем процесс с перехватом вывода
        process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            cwd=str(project_root)
        )
        
        # Читаем вывод построчно с обработкой разных кодировок
        output_lines = []
        encoding_errors = []
        
        for line in iter(process.stdout.readline, b''):
            if not line:
                break
            
            # Пробуем декодировать в разных кодировках (как в GUI)
            decoded_line = None
            for encoding in ['utf-8', 'cp1251', 'cp866', 'latin-1']:
                try:
                    decoded_line = line.decode(encoding)
                    break
                except (UnicodeDecodeError, AttributeError):
                    continue
            
            # Если не удалось декодировать, используем замену ошибочных символов
            if decoded_line is None:
                try:
                    decoded_line = line.decode('utf-8', errors='replace')
                except Exception as e:
                    encoding_errors.append(f"Ошибка декодирования: {e}")
                    continue
            
            output_lines.append(decoded_line.strip())
        
        process.stdout.close()
        process.wait()
        
        # Assert: проверяем результат
        assert process.returncode == 0, f"Конвертация завершилась с ошибкой (код: {process.returncode})"
        
        # Проверяем что не было ошибок кодирования
        assert len(encoding_errors) == 0, f"Обнаружены ошибки кодирования: {encoding_errors}"
        
        # Проверяем что вывод не пустой
        assert len(output_lines) > 0, "Вывод процесса пустой"
        
        # Проверяем что в выводе есть ключевые сообщения
        output_text = '\n'.join(output_lines)
        
        # Выводим лог для отладки
        print(f"\n[DEBUG] Вывод процесса ({len(output_lines)} строк):")
        for line in output_lines[:20]:  # Первые 20 строк
            print(f"  {line}")
        if len(output_lines) > 20:
            print(f"  ... (еще {len(output_lines) - 20} строк)")
        
        assert 'Начало конвертации' in output_text or 'ИНФО' in output_text or 'INFO' in output_text, \
            "В выводе отсутствуют ожидаемые сообщения о конвертации"
        
        # Проверяем что нет сообщений об ошибках кодировки
        assert 'charmap' not in output_text.lower(), \
            "Обнаружена ошибка кодировки charmap в выводе"
        assert "can't encode" not in output_text.lower(), \
            "Обнаружена ошибка 'can't encode' в выводе"
        
        # Проверяем создание выходного файла
        output_file = project_root / 'tests' / 'fixtures' / 'output' / 'ТестоваяОбработка.epf'
        
        # Если файл не создан, выводим последние строки лога для диагностики
        if not output_file.exists():
            print(f"\n[DEBUG] Файл не создан. Последние 10 строк вывода:")
            for line in output_lines[-10:]:
                print(f"  {line}")
        
        assert output_file.exists(), f"Выходной .epf файл не создан: {output_file}"
        
        print(f"\n[OK] Конвертация через subprocess выполнена успешно")
        print(f"[OK] Обработано строк вывода: {len(output_lines)}")
        print(f"[OK] Ошибок кодирования: {len(encoding_errors)}")
        print(f"[OK] Выходной файл создан: {output_file.name}")
    
    def test_source_projects_exist(self):
        """
        Тест проверки наличия исходных тестовых проектов
        
        Проверяет:
        - Наличие EDT проекта конфигурации
        - Наличие EDT проекта расширения
        - Наличие EDT проекта обработки
        - Наличие XML обработки
        - Наличие CF файла конфигурации
        - Наличие CFE файла расширения
        - Корректную структуру проектов
        """
        # Проверяем конфигурацию (EDT)
        conf_project = project_root / 'tests' / 'fixtures' / 'cf' / 'otusJenkinsExampleEDT'
        assert conf_project.exists(), f"EDT проект конфигурации не найден: {conf_project}"
        assert (conf_project / '.project').exists(), "Файл .project не найден в конфигурации"
        assert (conf_project / 'src').exists(), "Папка src не найдена в конфигурации"
        assert (conf_project / 'DT-INF').exists(), "Папка DT-INF не найдена в конфигурации"
        
        # Проверяем расширение (EDT)
        ext_project = project_root / 'tests' / 'fixtures' / 'cfe' / 'otusJenkinsExampleEDT.Колонтитулы'
        assert ext_project.exists(), f"EDT проект расширения не найден: {ext_project}"
        assert (ext_project / '.project').exists(), "Файл .project не найден в расширении"
        assert (ext_project / 'src').exists(), "Папка src не найдена в расширении"
        assert (ext_project / 'DT-INF').exists(), "Папка DT-INF не найдена в расширении"
        
        # Проверяем обработку (EDT)
        dp_project = project_root / 'tests' / 'fixtures' / 'epf' / 'ТестоваяОбработка'
        assert dp_project.exists(), f"EDT проект обработки не найден: {dp_project}"
        assert (dp_project / '.project').exists(), "Файл .project не найден в обработке"
        assert (dp_project / 'src').exists(), "Папка src не найдена в обработке"
        assert (dp_project / 'DT-INF').exists(), "Папка DT-INF не найдена в обработке"
        
        # Проверяем обработку (XML)
        dp_xml_project = project_root / 'tests' / 'fixtures' / 'epf' / 'ТестоваяОбработка_xml'
        assert dp_xml_project.exists(), f"XML обработка не найдена: {dp_xml_project}"
        xml_file = dp_xml_project / 'ТестоваяОбработка.xml'
        assert xml_file.exists(), f"XML файл обработки не найден: {xml_file}"
        xml_dir = dp_xml_project / 'ТестоваяОбработка'
        assert xml_dir.exists(), f"Каталог обработки не найден: {xml_dir}"
        
        # Проверяем конфигурацию (CF)
        conf_cf = project_root / 'tests' / 'fixtures' / 'edt_xml' / 'demo_otus_edt.cf'
        assert conf_cf.exists(), f"CF файл конфигурации не найден: {conf_cf}"
        assert conf_cf.stat().st_size > 0, "CF файл конфигурации пустой"
        
        # Проверяем расширение (CFE)
        ext_cfe = project_root / 'tests' / 'fixtures' / 'edt_xml' / 'otusJenkinsExampleEDT.Колонтитулы.cfe'
        assert ext_cfe.exists(), f"CFE файл расширения не найден: {ext_cfe}"
        assert ext_cfe.stat().st_size > 0, "CFE файл расширения пустой"
        
        print(f"\n[OK] EDT проект конфигурации найден: {conf_project.name}")
        print(f"[OK] EDT проект расширения найден: {ext_project.name}")
        print(f"[OK] EDT проект обработки найден: {dp_project.name}")
        print(f"[OK] XML обработка найдена: {dp_xml_project.name}")
        print(f"[OK] CF файл конфигурации найден: {conf_cf.name}")
        print(f"[OK] CFE файл расширения найден: {ext_cfe.name}")
    
    def test_dp2epf_xml_conversion(self):
        """
        Тест конвертации XML обработки в EPF файл
        
        Проверяет:
        - Успешное выполнение конвертации из XML формата
        - Создание выходного .epf файла
        - Размер файла больше 0
        - Корректное определение типа источника (XML)
        """
        # Arrange: подготовка путей к .env файлам
        base_env = project_root / 'tests' / 'fixtures' / 'base_test.env'
        project_env = project_root / 'tests' / 'fixtures' / 'test_dp2epf_xml.env'
        
        # Проверяем наличие исходных файлов
        assert base_env.exists(), f"Базовый .env не найден: {base_env}"
        assert project_env.exists(), f"Проектный .env не найден: {project_env}"
        
        # Проверяем наличие исходного XML проекта обработки
        src_path = project_root / 'tests' / 'fixtures' / 'epf' / 'ТестоваяОбработка_xml'
        assert src_path.exists(), f"Исходный XML проект обработки не найден: {src_path}"
        
        xml_file = src_path / 'ТестоваяОбработка.xml'
        assert xml_file.exists(), f"XML файл обработки не найден: {xml_file}"
        
        xml_dir = src_path / 'ТестоваяОбработка'
        assert xml_dir.exists(), f"Каталог обработки не найден: {xml_dir}"
        
        # Act: выполняем конвертацию
        env_files = [str(base_env), str(project_env)]
        exit_code = run_conversion(env_files)
        
        # Assert: проверяем результат
        assert exit_code == 0, "Конвертация завершилась с ошибкой"
        
        # Проверяем создание выходного файла
        output_file = project_root / 'tests' / 'fixtures' / 'output' / 'ТестоваяОбработка.epf'
        assert output_file.exists(), f"Выходной .epf файл не создан: {output_file}"
        
        # Проверяем размер файла
        file_size = output_file.stat().st_size
        assert file_size > 0, "Выходной файл пустой"
        assert file_size > 512, f"Выходной файл слишком маленький: {file_size} байт"
        
        print(f"\n[OK] XML обработка успешно сконвертирована")
        print(f"[OK] Размер файла: {file_size / 1024:.2f} КБ")


    def test_dp2epf_xml_with_base_ib_conversion(self):
        """
        Тест конвертации XML обработки в EPF файл с использованием базовой ИБ
        
        Проверяет:
        - Создание тестовой базовой ИБ
        - Успешное выполнение конвертации из XML формата с V8_BASE_IB
        - Создание выходного .epf файла
        - Размер файла больше 0
        - Очистку тестовой базы после теста
        """
        # Arrange: подготовка путей
        base_ib_dir = project_root / 'tests' / 'fixtures' / 'base_ib'
        base_ib_path = base_ib_dir / 'base_ib'  # prepare_base_infobase создаст эту папку
        
        try:
            # Создаем директорию для базы
            base_ib_dir.mkdir(parents=True, exist_ok=True)
            
            # Загружаем базовый env для получения V8_TOOL
            base_env = project_root / 'tests' / 'fixtures' / 'base_test.env'
            assert base_env.exists(), f"Базовый .env не найден: {base_env}"
            
            env_vars = load_env_file(str(base_env), silent=True)
            
            # Создаем тестовую базовую ИБ используя готовую функцию
            print(f"\n[ПОДГОТОВКА] Создание тестовой базовой ИБ...")
            
            from converters.base.tools import prepare_base_infobase, V8ToolWrapper
            from converters.base.converter import Logger
            
            logger = Logger(silent=False)
            v8_tool = V8ToolWrapper(env_vars, logger)
            
            # Создаем пустую ИБ (base_ib=None, base_config=None)
            ib_connection = prepare_base_infobase(
                base_ib=None,
                base_config=None,
                temp_dir=base_ib_dir,
                v8_tool=v8_tool,
                logger=logger,
                entity_type="тестовых обработок"
            )
            
            print(f"[OK] Тестовая ИБ создана: {ib_connection}")
            
            # Проверяем что база создана
            assert base_ib_path.exists(), f"Тестовая ИБ не создана: {base_ib_path}"
            assert (base_ib_path / '1Cv8.1CD').exists(), "Файл 1Cv8.1CD не найден в тестовой ИБ"
            
            # Подготовка путей к .env файлам для конвертации
            project_env = project_root / 'tests' / 'fixtures' / 'test_dp2epf_xml.env'
            assert project_env.exists(), f"Проектный .env не найден: {project_env}"
            
            # Проверяем наличие исходного XML проекта обработки
            src_path = project_root / 'tests' / 'fixtures' / 'epf' / 'ТестоваяОбработка_xml'
            assert src_path.exists(), f"Исходный XML проект обработки не найден: {src_path}"
            
            # Загружаем env и добавляем V8_BASE_IB
            env_vars_conversion = merge_env_files([str(base_env), str(project_env)], silent=True)
            env_vars_conversion['V8_BASE_IB'] = f"/F{base_ib_path}"
            
            print(f"\n[КОНВЕРТАЦИЯ] Запуск конвертации с базовой ИБ...")
            print(f"V8_BASE_IB: {env_vars_conversion['V8_BASE_IB']}")
            
            # Act: выполняем конвертацию напрямую через конвертер
            from converters.dataprocessor.converter import DataProcessorConverter
            
            converter = DataProcessorConverter(env_vars_conversion, silent=False)
            converter.validate()
            exit_code = converter.convert()
            
            # Assert: проверяем результат
            assert exit_code == 0, "Конвертация завершилась с ошибкой"
            
            # Проверяем создание выходного файла
            output_file = project_root / 'tests' / 'fixtures' / 'output' / 'ТестоваяОбработка.epf'
            assert output_file.exists(), f"Выходной .epf файл не создан: {output_file}"
            
            # Проверяем размер файла
            file_size = output_file.stat().st_size
            assert file_size > 0, "Выходной файл пустой"
            assert file_size > 512, f"Выходной файл слишком маленький: {file_size} байт"
            
            print(f"\n[OK] XML обработка успешно сконвертирована с базовой ИБ")
            print(f"[OK] Размер файла: {file_size / 1024:.2f} КБ")
            print(f"[OK] Использована базовая ИБ: {base_ib_path}")
        
        finally:
            # Cleanup: удаляем тестовую базу
            print(f"\n[ОЧИСТКА] Удаление тестовой базовой ИБ...")
            if base_ib_dir.exists():
                shutil.rmtree(base_ib_dir)
                print(f"[OK] Тестовая ИБ удалена: {base_ib_dir}")


    def test_edt_validate_conversion(self):
        """
        Тест валидации EDT проекта конфигурации
        
        Проверяет:
        - Успешное выполнение валидации EDT проекта
        - Создание отчета валидации
        - Парсинг отчета и вывод статистики
        - Корректное определение типа источника (EDT)
        """
        # Arrange: подготовка путей к .env файлам
        base_env = project_root / 'tests' / 'fixtures' / 'base_test.env'
        project_env = project_root / 'tests' / 'fixtures' / 'test_edt_validate.env'
        
        # Проверяем наличие исходных файлов
        assert base_env.exists(), f"Базовый .env не найден: {base_env}"
        assert project_env.exists(), f"Проектный .env не найден: {project_env}"
        
        # Проверяем наличие исходного EDT проекта
        src_path = project_root / 'tests' / 'fixtures' / 'cf' / 'otusJenkinsExampleEDT'
        assert src_path.exists(), f"Исходный EDT проект не найден: {src_path}"
        assert (src_path / '.project').exists(), "Файл .project не найден в EDT проекте"
        assert (src_path / 'DT-INF').exists(), "Директория DT-INF не найдена в EDT проекте"
        assert (src_path / 'src').exists(), "Директория src не найдена в EDT проекте"
        
        # Act: выполняем валидацию
        env_files = [str(base_env), str(project_env)]
        exit_code = run_conversion(env_files)
        
        # Assert: проверяем результат
        assert exit_code == 0, "Валидация завершилась с ошибкой"
        
        # Проверяем создание отчета валидации
        output_file = project_root / 'tests' / 'fixtures' / 'output' / 'validation_report.txt'
        assert output_file.exists(), f"Отчет валидации не создан: {output_file}"
        
        # Проверяем размер файла (может быть пустым если нет проблем)
        file_size = output_file.stat().st_size
        assert file_size >= 0, "Ошибка при создании отчета валидации"
        
        # Читаем отчет и проверяем формат
        with open(output_file, 'r', encoding='utf-8') as f:
            report_content = f.read()
        
        # Если отчет не пустой, проверяем что это TSV формат
        if report_content.strip():
            lines = report_content.strip().split('\n')
            print(f"\n[OK] Валидация завершена")
            print(f"[OK] Найдено проблем: {len(lines)}")
            
            # Проверяем что строки содержат табуляцию (TSV формат)
            if len(lines) > 0:
                assert '\t' in lines[0], "Отчет не в TSV формате"
                
                # Подсчитываем проблемы по уровням
                critical = sum(1 for line in lines if 'критическая' in line.lower() or 'critical' in line.lower())
                major = sum(1 for line in lines if 'значительная' in line.lower() or 'major' in line.lower())
                minor = sum(1 for line in lines if 'незначительная' in line.lower() or 'minor' in line.lower())
                trivial = sum(1 for line in lines if 'тривиальная' in line.lower() or 'trivial' in line.lower())
                
                print(f"[OK]   Критических: {critical}")
                print(f"[OK]   Значительных: {major}")
                print(f"[OK]   Незначительных: {minor}")
                print(f"[OK]   Тривиальных: {trivial}")
        else:
            print(f"\n[OK] Валидация завершена")
            print(f"[OK] Проблем не найдено")
        
        print(f"[OK] Размер отчета: {file_size / 1024:.2f} КБ")
    
    def test_edt_validate_structure_check(self):
        """
        Тест проверки структуры EDT проекта перед валидацией
        
        Проверяет:
        - Корректное определение типа источника (EDT)
        - Проверку наличия обязательных директорий
        - Проверку наличия метаданных (старая и новая структура)
        - Информативные сообщения об ошибках
        """
        # Arrange: подготовка путей
        base_env = project_root / 'tests' / 'fixtures' / 'base_test.env'
        project_env = project_root / 'tests' / 'fixtures' / 'test_edt_validate.env'
        
        # Загружаем env
        env_vars = merge_env_files([str(base_env), str(project_env)], silent=True)
        
        # Act: создаем конвертер и проверяем валидацию
        from converters.validation.converter import ValidationConverter
        
        converter = ValidationConverter(env_vars, silent=True)
        
        # Assert: проверяем что валидация проходит без ошибок
        try:
            converter.validate()
            print(f"\n[OK] Структура EDT проекта корректна")
            print(f"[OK] Источник: {converter.src_path}")
            print(f"[OK] Тип источника: EDT")
        except Exception as e:
            pytest.fail(f"Валидация структуры завершилась с ошибкой: {e}")
    
    def test_edt_validate_with_explicit_report_path(self):
        """
        Тест валидации с явным указанием пути к отчету
        
        Проверяет:
        - Создание отчета по указанному пути
        - Корректное имя файла отчета
        - Возможность указать файл вместо каталога
        """
        import tempfile
        
        # Arrange: создаем временный файл для отчета
        with tempfile.NamedTemporaryFile(mode='w', suffix='.txt', delete=False) as tmp_file:
            report_path = Path(tmp_file.name)
        
        try:
            # Удаляем временный файл (он будет создан конвертером)
            report_path.unlink()
            
            # Подготовка путей к .env файлам
            base_env = project_root / 'tests' / 'fixtures' / 'base_test.env'
            project_env = project_root / 'tests' / 'fixtures' / 'test_edt_validate.env'
            
            # Загружаем env и переопределяем V8_DST_PATH
            env_vars = merge_env_files([str(base_env), str(project_env)], silent=True)
            env_vars['V8_DST_PATH'] = str(report_path)
            
            # Act: выполняем валидацию напрямую через конвертер
            from converters.validation.converter import ValidationConverter
            
            converter = ValidationConverter(env_vars, silent=False)
            converter.validate()
            exit_code = converter.convert()
            
            # Assert: проверяем результат
            assert exit_code == 0, "Валидация завершилась с ошибкой"
            
            # Проверяем создание отчета по указанному пути
            assert report_path.exists(), f"Отчет не создан по указанному пути: {report_path}"
            
            file_size = report_path.stat().st_size
            assert file_size >= 0, "Ошибка при создании отчета"
            
            print(f"\n[OK] Отчет создан по указанному пути: {report_path}")
            print(f"[OK] Размер отчета: {file_size / 1024:.2f} КБ")
        
        finally:
            # Cleanup: удаляем временный файл
            if report_path.exists():
                report_path.unlink()
    
    def test_edt_validate_subprocess_encoding(self):
        """
        Тест валидации через subprocess с проверкой кодировки вывода
        
        Проверяет:
        - Успешный запуск валидации через subprocess
        - Корректную декодировку вывода в различных кодировках
        - Отсутствие ошибок кодирования Unicode символов
        - Вывод статистики проблем в консоль
        """
        import subprocess
        
        # Arrange: подготовка путей к .env файлам
        base_env = project_root / 'tests' / 'fixtures' / 'base_test.env'
        project_env = project_root / 'tests' / 'fixtures' / 'test_edt_validate.env'
        
        # Проверяем наличие исходных файлов
        assert base_env.exists(), f"Базовый .env не найден: {base_env}"
        assert project_env.exists(), f"Проектный .env не найден: {project_env}"
        
        # Формируем команду для запуска через subprocess
        convert_script = project_root / 'src' / 'core' / 'convert.py'
        
        cmd = [
            sys.executable,
            str(convert_script),
            '--env',
            str(project_env)
        ]
        
        # Act: запускаем процесс с перехватом вывода
        process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            cwd=str(project_root)
        )
        
        # Читаем вывод построчно с обработкой разных кодировок
        output_lines = []
        encoding_errors = []
        
        for line in iter(process.stdout.readline, b''):
            if not line:
                break
            
            # Пробуем декодировать в разных кодировках
            decoded_line = None
            for encoding in ['utf-8', 'cp1251', 'cp866', 'latin-1']:
                try:
                    decoded_line = line.decode(encoding)
                    break
                except (UnicodeDecodeError, AttributeError):
                    continue
            
            # Если не удалось декодировать, используем замену ошибочных символов
            if decoded_line is None:
                try:
                    decoded_line = line.decode('utf-8', errors='replace')
                except Exception as e:
                    encoding_errors.append(f"Ошибка декодирования: {e}")
                    continue
            
            output_lines.append(decoded_line.strip())
        
        process.stdout.close()
        process.wait()
        
        # Assert: проверяем результат
        assert process.returncode == 0, f"Валидация завершилась с ошибкой (код: {process.returncode})"
        
        # Проверяем что не было ошибок кодирования
        assert len(encoding_errors) == 0, f"Обнаружены ошибки кодирования: {encoding_errors}"
        
        # Проверяем что вывод не пустой
        assert len(output_lines) > 0, "Вывод процесса пустой"
        
        # Проверяем что в выводе есть ключевые сообщения
        output_text = '\n'.join(output_lines)
        
        # Выводим лог для отладки
        print(f"\n[DEBUG] Вывод процесса ({len(output_lines)} строк):")
        for line in output_lines[:30]:  # Первые 30 строк
            print(f"  {line}")
        if len(output_lines) > 30:
            print(f"  ... (еще {len(output_lines) - 30} строк)")
        
        # Проверяем наличие ключевых сообщений о валидации
        assert any(keyword in output_text for keyword in ['Валидация', 'валидация', 'ИНФО', 'INFO']), \
            "В выводе отсутствуют ожидаемые сообщения о валидации"
        
        # Проверяем что нет сообщений об ошибках кодировки
        assert 'charmap' not in output_text.lower(), \
            "Обнаружена ошибка кодировки charmap в выводе"
        assert "can't encode" not in output_text.lower(), \
            "Обнаружена ошибка 'can't encode' в выводе"
        
        # Проверяем создание отчета
        output_file = project_root / 'tests' / 'fixtures' / 'output' / 'validation_report.txt'
        assert output_file.exists(), f"Отчет валидации не создан: {output_file}"
        
        print(f"\n[OK] Валидация через subprocess выполнена успешно")
        print(f"[OK] Обработано строк вывода: {len(output_lines)}")
        print(f"[OK] Ошибок кодирования: {len(encoding_errors)}")
        print(f"[OK] Отчет создан: {output_file.name}")

    def test_conf2ib_from_edt(self):
        """
        Конвертация EDT конфигурации в файловую ИБ
        """
        base_env = project_root / 'tests' / 'fixtures' / 'base_test.env'
        src_path = project_root / 'tests' / 'fixtures' / 'cf' / 'otusJenkinsExampleEDT'
        dst_ib_dir = self.output_dir / 'conf_ib'
        tmp_env = self.output_dir / 'conf2ib_edt.env'
        with open(tmp_env, 'w', encoding='utf-8') as f:
            f.write('ScriptName=conf2ib\n')
            f.write(f'V8_SRC_PATH="{str(src_path)}"\n')
            f.write(f'V8_DST_PATH="{str(dst_ib_dir)}"\n')
        env_files = [str(base_env), str(tmp_env)]
        exit_code = run_conversion(env_files)
        assert exit_code == 0, "Конвертация conf2ib завершилась с ошибкой"
        assert dst_ib_dir.exists(), f"Директория ИБ не создана: {dst_ib_dir}"
        assert (dst_ib_dir / '1Cv8.1CD').exists(), "Файл 1Cv8.1CD не найден в каталоге ИБ"

    def test_ib2cf_from_file_ib(self):
        """
        Выгрузка конфигурации из файловой ИБ в CF
        """
        base_env = project_root / 'tests' / 'fixtures' / 'base_test.env'
        src_xml = project_root / 'tests' / 'fixtures' / 'cf' / 'ConfXML'
        ib_dir = self.output_dir / 'ib_for_cf'
        self._create_file_ib_from_xml(
            base_env=base_env,
            src_xml=src_xml,
            ib_dir=ib_dir,
            env_name='conf2ib_from_xml.env',
            error_message="Создание ИБ из XML завершилось с ошибкой"
        )
        dst_cf = self.output_dir / 'ib_dump.cf'
        tmp_env2 = self.output_dir / 'ib2cf.env'
        with open(tmp_env2, 'w', encoding='utf-8') as f:
            f.write('ScriptName=conf2cf\n')
            f.write(f'V8_SRC_PATH="/F{str(ib_dir)}"\n')
            f.write(f'V8_DST_PATH="{str(dst_cf)}"\n')
        exit_code = run_conversion([str(base_env), str(tmp_env2)])
        assert exit_code == 0, "Выгрузка CF из ИБ завершилась с ошибкой"
        assert dst_cf.exists(), f"CF файл не создан: {dst_cf}"
        assert dst_cf.stat().st_size > 0, "CF файл пустой"

    def test_ib2xml_from_file_ib(self):
        """
        Выгрузка конфигурации из файловой ИБ в XML
        """
        base_env = project_root / 'tests' / 'fixtures' / 'base_test.env'
        src_xml = project_root / 'tests' / 'fixtures' / 'cf' / 'ConfXML'
        ib_dir = self.output_dir / 'ib_for_xml'
        self._create_file_ib_from_xml(
            base_env=base_env,
            src_xml=src_xml,
            ib_dir=ib_dir,
            env_name='conf2ib_from_xml_2.env',
            error_message="Создание ИБ из XML завершилось с ошибкой"
        )
        dst_xml_dir = self.output_dir / 'ib_xml'
        tmp_env2 = self.output_dir / 'ib2xml.env'
        with open(tmp_env2, 'w', encoding='utf-8') as f:
            f.write('ScriptName=conf2xml\n')
            f.write(f'V8_SRC_PATH="/F{str(ib_dir)}"\n')
            f.write(f'V8_DST_PATH="{str(dst_xml_dir)}"\n')
            f.write('V8_CONF_CLEAN_DST=1\n')
        exit_code = run_conversion([str(base_env), str(tmp_env2)])
        assert exit_code == 0, "Выгрузка XML из ИБ завершилась с ошибкой"
        config_xml = dst_xml_dir / 'Configuration.xml'
        assert config_xml.exists(), f"Configuration.xml не создан: {config_xml}"
        assert config_xml.stat().st_size > 0, "Configuration.xml пустой"

    def test_ib2edt_via_conf2edt(self):
        """
        Конвертация файловой ИБ в EDT проект через ScriptName=conf2edt
        """
        base_env = project_root / 'tests' / 'fixtures' / 'base_test.env'
        src_xml = project_root / 'tests' / 'fixtures' / 'cf' / 'ConfXML'
        ib_dir = self.output_dir / 'ib_for_edt'
        self._create_file_ib_from_xml(
            base_env=base_env,
            src_xml=src_xml,
            ib_dir=ib_dir,
            env_name='conf2ib_for_edt.env',
            error_message="Создание ИБ для EDT завершилось с ошибкой"
        )
        dst_edt_project = self.output_dir / 'ib_edt'
        tmp_env2 = self.output_dir / 'ib2edt.env'
        with open(tmp_env2, 'w', encoding='utf-8') as f:
            f.write('ScriptName=conf2edt\n')
            f.write(f'V8_SRC_PATH="/F{str(ib_dir)}"\n')
            f.write(f'V8_DST_PATH="{str(dst_edt_project)}"\n')
        exit_code = run_conversion([str(base_env), str(tmp_env2)])
        assert exit_code == 0, "Конвертация IB -> EDT завершилась с ошибкой"
        project_dir = dst_edt_project
        assert project_dir.exists(), f"EDT проект не создан: {project_dir}"
        assert (project_dir / '.project').exists(), ".project не найден в EDT проекте"
        assert (project_dir / 'DT-INF').exists(), "DT-INF не найден в EDT проекте"
        assert (project_dir / 'src').exists(), "src не найден в EDT проекте"

    def test_ib2cf_from_server_ib(self):
        """
        Выгрузка конфигурации из серверной ИБ в CF (без IBCMD; используется 1cv8.exe DESIGNER)
        
        Этапы:
        - Формирование /IBConnectionString Srvr=<server>;Ref=<base>;
        - Выгрузка конфигурации в CF через DESIGNER (/DumpCfg)
        
        Проверяет:
        - Выходной .cf создан и его размер > 0
        """
        base_env = project_root / 'tests' / 'fixtures' / 'base_test.env'
        dst_cf = self.output_dir / 'server_ib_dump.cf'
        tmp_env = self.output_dir / 'server_ib2cf.env'
        with open(tmp_env, 'w', encoding='utf-8') as f:
            f.write('ScriptName=conf2cf\n')
            f.write('V8_IB_USER="Администратор"\n')
            f.write('V8_IB_PWD="123456"\n')
            f.write('V8_SRC_PATH="/Skantor2\\test_for_1c_convert_kit"\n')
            f.write(f'V8_DST_PATH="{str(dst_cf)}"\n')
        exit_code = run_conversion([str(base_env), str(tmp_env)])
        assert exit_code == 0, "Выгрузка CF из серверной ИБ завершилась с ошибкой"
        assert dst_cf.exists(), f"CF файл не создан: {dst_cf}"
        assert dst_cf.stat().st_size > 0, "CF файл пустой"

    def test_ib2xml_from_server_ib(self):
        """
        Выгрузка конфигурации из серверной ИБ в XML (без IBCMD; используется 1cv8.exe DESIGNER)
        
        Этапы:
        - Подготовка выходного каталога; при V8_CONF_CLEAN_DST=1 — очистка каталога
        - Выгрузка конфигурации в XML через DESIGNER (/DumpConfigToFiles)
        
        Проверяет:
        - Наличие Configuration.xml и ненулевой размер
        """
        base_env = project_root / 'tests' / 'fixtures' / 'base_test.env'
        dst_xml_dir = self.output_dir / 'server_ib_xml'
        tmp_env = self.output_dir / 'server_ib2xml.env'
        with open(tmp_env, 'w', encoding='utf-8') as f:
            f.write('ScriptName=conf2xml\n')
            f.write('V8_IB_USER="Администратор"\n')
            f.write('V8_IB_PWD="123456"\n')
            f.write('V8_SRC_PATH="/Skantor2\\test_for_1c_convert_kit"\n')
            f.write(f'V8_DST_PATH="{str(dst_xml_dir)}"\n')
            f.write('V8_CONF_CLEAN_DST=1\n')
        exit_code = run_conversion([str(base_env), str(tmp_env)])
        assert exit_code == 0, "Выгрузка XML из серверной ИБ завершилась с ошибкой"
        config_xml = dst_xml_dir / 'Configuration.xml'
        assert config_xml.exists(), f"Configuration.xml не создан: {config_xml}"
        assert config_xml.stat().st_size > 0, "Configuration.xml пустой"

    def test_ib2edt_from_server_ib(self):
        """
        Выгрузка конфигурации из серверной ИБ в EDT через conf2edt (без IBCMD)
        
        Этапы:
        - ИБ → XML: 1cv8.exe DESIGNER выгружает XML во временный каталог
        - XML → EDT: импорт в EDT проект через 1cedtcli/ring, создаётся workspace
        
        Проверяет:
        - В проекте есть .project, DT-INF, src
        """
        base_env = project_root / 'tests' / 'fixtures' / 'base_test.env'
        dst_edt_project = self.output_dir / 'server_ib_edt'
        tmp_env = self.output_dir / 'server_ib2edt.env'
        with open(tmp_env, 'w', encoding='utf-8') as f:
            f.write('ScriptName=conf2edt\n')
            f.write('V8_IB_USER="Администратор"\n')
            f.write('V8_IB_PWD="123456"\n')
            f.write('V8_SRC_PATH="/Skantor2\\test_for_1c_convert_kit"\n')
            f.write(f'V8_DST_PATH="{str(dst_edt_project)}"\n')
        exit_code = run_conversion([str(base_env), str(tmp_env)])
        assert exit_code == 0, "Выгрузка EDT из серверной ИБ завершилась с ошибкой"
        project_dir = dst_edt_project
        assert project_dir.exists(), f"EDT проект не создан: {project_dir}"
        assert (project_dir / '.project').exists(), ".project не найден в EDT проекте"
        assert (project_dir / 'DT-INF').exists(), "DT-INF не найден в EDT проекте"
        assert (project_dir / 'src').exists(), "src не найден в EDT проекте"

    def test_ib2cf_from_server_ib_ibcmd(self):
        """
        Выгрузка конфигурации из серверной ИБ в CF с использованием IBCMD
        
        Этапы:
        - Формирование /IBConnectionString Srvr=<server>;Ref=<base>;
        - Выгрузка конфигурации в CF через IBCMD
        
        Проверяет:
        - Выходной .cf создан и его размер > 0
        """
        base_env = project_root / 'tests' / 'fixtures' / 'base_test.env'
        base_vars = load_env_file(str(base_env), silent=True)
        if not base_vars or 'IBCMD_TOOL' not in base_vars or not Path(base_vars['IBCMD_TOOL']).exists():
            pytest.skip("IBCMD_TOOL не настроен, тест пропущен")
        dst_cf = self.output_dir / 'server_ib_dump_ibcmd.cf'
        tmp_env = self.output_dir / 'server_ib2cf_ibcmd.env'
        with open(tmp_env, 'w', encoding='utf-8') as f:
            f.write('ScriptName=conf2cf\n')
            f.write('V8_CONVERT_TOOL=ibcmd\n')
            f.write('V8_IB_USER="Администратор"\n')
            f.write('V8_IB_PWD="123456"\n')
            f.write('V8_SRC_PATH="/Skantor2\\test_for_1c_convert_kit"\n')
            f.write(f'V8_DST_PATH="{str(dst_cf)}"\n')
        exit_code = run_conversion([str(base_env), str(tmp_env)])
        assert exit_code == 0, "Выгрузка CF из серверной ИБ через IBCMD завершилась с ошибкой"
        assert dst_cf.exists(), f"CF файл не создан: {dst_cf}"
        assert dst_cf.stat().st_size > 0, "CF файл пустой"

    def test_ib2xml_from_server_ib_ibcmd_with_ib_server(self):
        """
        Выгрузка конфигурации из серверной ИБ в XML с использованием IBCMD
        
        Этапы:
        - Подготовка выходного каталога; при V8_CONF_CLEAN_DST=1 — очистка каталога
        - Выгрузка конфигурации в XML через IBCMD
        
        Проверяет:
        - Наличие Configuration.xml и ненулевой размер
        """
        base_env = project_root / 'tests' / 'fixtures' / 'base_test.env'
        base_vars = load_env_file(str(base_env), silent=True)
        if not base_vars or 'IBCMD_TOOL' not in base_vars or not Path(base_vars['IBCMD_TOOL']).exists():
            pytest.skip("IBCMD_TOOL не настроен, тест пропущен")
        dst_xml_dir = self.output_dir / 'server_ib_xml_ibcmd'
        tmp_env = self.output_dir / 'server_ib2xml_ibcmd.env'
        with open(tmp_env, 'w', encoding='utf-8') as f:
            f.write('ScriptName=conf2xml\n')
            f.write('V8_CONVERT_TOOL=ibcmd\n')
            f.write('V8_IB_USER="Администратор"\n')
            f.write('V8_IB_PWD="123456"\n')
            f.write('V8_SRC_PATH="/Skantor2\\test_for_1c_convert_kit"\n')
            f.write(f'V8_DST_PATH="{str(dst_xml_dir)}"\n')
            f.write('V8_CONF_CLEAN_DST=1\n')
        exit_code = run_conversion([str(base_env), str(tmp_env)])
        assert exit_code == 0, "Выгрузка XML из серверной ИБ через IBCMD завершилась с ошибкой"
        config_xml = dst_xml_dir / 'Configuration.xml'
        assert config_xml.exists(), f"Configuration.xml не создан: {config_xml}"
        assert config_xml.stat().st_size > 0, "Configuration.xml пустой"

    def test_ib2xml_from_file_ib_ibcmd(self):
        """
        Выгрузка конфигурации из файловой ИБ в XML с использованием IBCMD
        
        Этапы:
        - CF → XML: подготовка XML из CF
        - XML → IB: создание временной файловой ИБ
        - IB → XML: выгрузка конфигурации в XML через IBCMD
        
        Проверяет:
        - Наличие Configuration.xml и ненулевой размер
        """
        base_env = project_root / 'tests' / 'fixtures' / 'base_test.env'
        base_vars = load_env_file(str(base_env), silent=True)
        if not base_vars or 'IBCMD_TOOL' not in base_vars or not Path(base_vars['IBCMD_TOOL']).exists():
            pytest.skip("IBCMD_TOOL не настроен, тест пропущен")
        src_cf = project_root / 'tests' / 'fixtures' / 'edt_xml' / 'demo_otus_edt.cf'
        assert src_cf.exists(), f"CF файл не найден: {src_cf}"
        cf_xml_dir = self.output_dir / 'cf_xml_ibcmd'
        tmp_env1 = self.output_dir / 'conf2xml_from_cf_ibcmd.env'
        with open(tmp_env1, 'w', encoding='utf-8') as f:
            f.write('ScriptName=conf2xml\n')
            f.write(f'V8_SRC_PATH="{str(src_cf)}"\n')
            f.write(f'V8_DST_PATH="{str(cf_xml_dir)}"\n')
            f.write('V8_CONF_CLEAN_DST=1\n')
        exit_code = run_conversion([str(base_env), str(tmp_env1)])
        assert exit_code == 0, "Конвертация CF -> XML завершилась с ошибкой"
        assert (cf_xml_dir / 'Configuration.xml').exists(), "Configuration.xml не создан при CF -> XML"
        ib_dir = self.output_dir / 'ib_from_cf_ibcmd'
        self._create_file_ib_from_xml(
            base_env=base_env,
            src_xml=cf_xml_dir,
            ib_dir=ib_dir,
            env_name='conf2ib_from_cf_xml.env',
            error_message="Создание файловой ИБ из XML завершилось с ошибкой"
        )
        dst_xml_dir = self.output_dir / 'ib_xml_ibcmd'
        tmp_env3 = self.output_dir / 'ib2xml_ibcmd.env'
        with open(tmp_env3, 'w', encoding='utf-8') as f:
            f.write('ScriptName=conf2xml\n')
            f.write('V8_CONVERT_TOOL=ibcmd\n')
            f.write('V8_IB_USER=\n')
            f.write('V8_IB_PWD=\n')
            f.write('V8_IB_SERVER=\n')
            f.write('V8_IB_NAME=\n')
            f.write(f'V8_SRC_PATH="/F{str(ib_dir)}"\n')
            f.write(f'V8_DST_PATH="{str(dst_xml_dir)}"\n')
            f.write('V8_CONF_CLEAN_DST=1\n')
        exit_code = run_conversion([str(base_env), str(tmp_env3)])
        assert exit_code == 0, "Выгрузка XML из файловой ИБ через IBCMD завершилась с ошибкой"
        config_xml = dst_xml_dir / 'Configuration.xml'
        assert config_xml.exists(), f"Configuration.xml не создан: {config_xml}"
        assert config_xml.stat().st_size > 0, "Configuration.xml пустой"
    
    def test_conf2ib_from_xml_to_server_ib_designer(self):
        """
        Загрузка XML конфигурации в серверную ИБ через 1cv8.exe (DESIGNER).
        
        Этапы:
        - Очистить базу загрузкой пустого CF
        - Импортировать XML в /Sserver\\base
        - Проверить состояние базы выгрузкой в XML (наличие Configuration.xml)
        """
        base_env = project_root / 'tests' / 'fixtures' / 'base_test.env'
        empty_cf = project_root / 'tests' / 'fixtures' / 'edt_xml' / 'ПустаяКонфигурация.cf'
        server_ib = '/Skantor2\\test_for_1c_convert_kit_2ib'
        self._clear_server_ib_with_cf(base_env, server_ib, empty_cf)
        src_xml = project_root / 'tests' / 'fixtures' / 'cf' / 'ConfXML'
        tmp_env = self.output_dir / 'xml2server_designer.env'
        with open(tmp_env, 'w', encoding='utf-8') as f:
            f.write('ScriptName=conf2ib\n')
            f.write('V8_CONVERT_TOOL=designer\n')
            f.write(f'V8_SRC_PATH="{str(src_xml)}"\n')
            f.write(f'V8_DST_PATH="{server_ib}"\n')
        exit_code = run_conversion([str(base_env), str(tmp_env)])
        assert exit_code == 0, "Загрузка XML в серверную ИБ через designer завершилась с ошибкой"
        dst_xml_dir = self.output_dir / 'server_ib_designer_xml'
        self._dump_server_ib_to_xml_designer(base_env, server_ib, dst_xml_dir)
        config_xml = dst_xml_dir / 'Configuration.xml'
        assert config_xml.exists() and config_xml.stat().st_size > 0
    
    def test_conf2ib_from_xml_to_server_ib_ibcmd(self):
        """
        Загрузка XML конфигурации в серверную ИБ через IBCMD.
        
        Этапы:
        - Очистить базу пустым CF
        - Импортировать XML через ibcmd (серверный режим)
        - Проверить состояние базы выгрузкой в XML через DESIGNER
        
        Примечание:
        - Тест пропускается, если параметры подключения к серверной БД для IBCMD не настроены
        - В некоторых окружениях импорт может быть недоступен, тест корректно помечается skipped
        """
        base_env = project_root / 'tests' / 'fixtures' / 'base_test.env'
        empty_cf = project_root / 'tests' / 'fixtures' / 'edt_xml' / 'ПустаяКонфигурация.cf'
        server_ib = '/Skantor2\\test_for_1c_convert_kit_2ib'
        self._clear_server_ib_with_cf(base_env, server_ib, empty_cf)
        src_xml = project_root / 'tests' / 'fixtures' / 'cf' / 'ConfXML'
        base_vars = load_env_file(str(base_env), silent=True)
        if not base_vars or 'IBCMD_TOOL' not in base_vars or not Path(base_vars['IBCMD_TOOL']).exists():
            pytest.skip("IBCMD_TOOL не настроен, тест пропущен")
        required = ['V8_DB_SRV_DBMS', 'V8_DB_SRV_USR', 'V8_DB_SRV_PWD']
        if any(not base_vars.get(k) for k in required):
            pytest.skip("Параметры серверной БД для ibcmd не настроены, тест пропущен")
        tmp_env = self.output_dir / 'xml2server_ibcmd.env'
        with open(tmp_env, 'w', encoding='utf-8') as f:
            f.write('ScriptName=conf2ib\n')
            f.write('V8_CONVERT_TOOL=ibcmd\n')
            f.write(f'V8_SRC_PATH="{str(src_xml)}"\n')
            f.write(f'V8_DST_PATH="{server_ib}"\n')
        exit_code = run_conversion([str(base_env), str(tmp_env)])
        assert exit_code == 0, "Импорт XML в серверную ИБ через ibcmd завершился с ошибкой"
        dst_xml_dir = self.output_dir / 'server_ib_ibcmd_xml'
        self._dump_server_ib_to_xml_designer(base_env, server_ib, dst_xml_dir)
        config_xml = dst_xml_dir / 'Configuration.xml'
        assert config_xml.exists() and config_xml.stat().st_size > 0
    
    def test_conf2ib_from_cf_to_server_ib_ibcmd(self):
        """
        Загрузка CF конфигурации в серверную ИБ через IBCMD.
        
        Этапы:
        - Очистить базу пустым CF
        - Импортировать CF через ibcmd (серверный режим)
        - Проверить состояние базы выгрузкой в XML через DESIGNER
        
        Примечание:
        - Тест пропускается, если параметры подключения к серверной БД для IBCMD не настроены
        - В некоторых окружениях импорт может быть недоступен, тест корректно помечается skipped
        """
        base_env = project_root / 'tests' / 'fixtures' / 'base_test.env'
        server_ib = '/Skantor2\\test_for_1c_convert_kit_2ib'
        empty_cf = project_root / 'tests' / 'fixtures' / 'edt_xml' / 'ПустаяКонфигурация.cf'
        self._clear_server_ib_with_cf(base_env, server_ib, empty_cf)
        demo_cf = project_root / 'tests' / 'fixtures' / 'edt_xml' / 'demo_otus_edt.cf'
        base_vars = load_env_file(str(base_env), silent=True)
        if not base_vars or 'IBCMD_TOOL' not in base_vars or not Path(base_vars['IBCMD_TOOL']).exists():
            pytest.skip("IBCMD_TOOL не настроен, тест пропущен")
        required = ['V8_DB_SRV_DBMS', 'V8_DB_SRV_USR', 'V8_DB_SRV_PWD']
        if any(not base_vars.get(k) for k in required):
            pytest.skip("Параметры серверной БД для ibcmd не настроены, тест пропущен")
        tmp_env = self.output_dir / 'cf2server_ibcmd.env'
        with open(tmp_env, 'w', encoding='utf-8') as f:
            f.write('ScriptName=conf2ib\n')
            f.write('V8_CONVERT_TOOL=ibcmd\n')
            f.write(f'V8_SRC_PATH="{str(demo_cf)}"\n')
            f.write(f'V8_DST_PATH="{server_ib}"\n')
        exit_code = run_conversion([str(base_env), str(tmp_env)])
        assert exit_code == 0, "Загрузка CF в серверную ИБ через ibcmd завершилась с ошибкой"
        dst_xml_dir = self.output_dir / 'server_ib_cf_ibcmd_xml'
        self._dump_server_ib_to_xml_designer(base_env, server_ib, dst_xml_dir)
        config_xml = dst_xml_dir / 'Configuration.xml'
        assert config_xml.exists() and config_xml.stat().st_size > 0
    
    def test_load_cf_to_server_ib_designer(self):
        """
        Загрузка CF конфигурации в серверную ИБ через 1cv8.exe (DESIGNER).
        
        Этапы:
        - Очистить базу пустым CF
        - Загрузить CF (demo_otus_edt.cf)
        - Проверить состояние базы выгрузкой в XML (наличие Configuration.xml)
        """
        base_env = project_root / 'tests' / 'fixtures' / 'base_test.env'
        server_ib = '/Skantor2\\test_for_1c_convert_kit_2ib'
        empty_cf = project_root / 'tests' / 'fixtures' / 'edt_xml' / 'ПустаяКонфигурация.cf'
        self._clear_server_ib_with_cf(base_env, server_ib, empty_cf)
        demo_cf = project_root / 'tests' / 'fixtures' / 'edt_xml' / 'demo_otus_edt.cf'
        tmp_env = self.output_dir / 'cf2server_designer.env'
        with open(tmp_env, 'w', encoding='utf-8') as f:
            f.write('ScriptName=conf2ib\n')
            f.write('V8_CONVERT_TOOL=designer\n')
            f.write(f'V8_SRC_PATH="{str(demo_cf)}"\n')
            f.write(f'V8_DST_PATH="{server_ib}"\n')
        exit_code = run_conversion([str(base_env), str(tmp_env)])
        assert exit_code == 0, "Загрузка CF в серверную ИБ через designer завершилась с ошибкой"
        dst_xml_dir = self.output_dir / 'server_ib_cf_loaded_xml'
        self._dump_server_ib_to_xml_designer(base_env, server_ib, dst_xml_dir)
        config_xml = dst_xml_dir / 'Configuration.xml'
        assert config_xml.exists() and config_xml.stat().st_size > 0

    def test_ib2edt_from_server_ib_ibcmd(self):
        """
        Выгрузка конфигурации из серверной ИБ в EDT через conf2edt с использованием IBCMD
        
        Этапы:
        - ИБ → XML: выгрузка через IBCMD во временный каталог
        - XML → EDT: импорт в EDT проект через 1cedtcli/ring, создаётся workspace
        
        Проверяет:
        - В проекте есть .project, DT-INF, src
        """
        base_env = project_root / 'tests' / 'fixtures' / 'base_test.env'
        base_vars = load_env_file(str(base_env), silent=True)
        if not base_vars or 'IBCMD_TOOL' not in base_vars or not Path(base_vars['IBCMD_TOOL']).exists():
            pytest.skip("IBCMD_TOOL не настроен, тест пропущен")
        dst_edt_project = self.output_dir / 'server_ib_edt_ibcmd'
        tmp_env = self.output_dir / 'server_ib2edt_ibcmd.env'
        with open(tmp_env, 'w', encoding='utf-8') as f:
            f.write('ScriptName=conf2edt\n')
            f.write('V8_CONVERT_TOOL=ibcmd\n')
            f.write('V8_IB_USER="Администратор"\n')
            f.write('V8_IB_PWD="123456"\n')
            f.write('V8_SRC_PATH="/Skantor2\\test_for_1c_convert_kit"\n')
            f.write(f'V8_DST_PATH="{str(dst_edt_project)}"\n')
        exit_code = run_conversion([str(base_env), str(tmp_env)])
        assert exit_code == 0, "Выгрузка EDT из серверной ИБ через IBCMD завершилась с ошибкой"
        project_dir = dst_edt_project
        assert project_dir.exists(), f"EDT проект не создан: {project_dir}"
        assert (project_dir / '.project').exists(), ".project не найден в EDT проекте"
        assert (project_dir / 'DT-INF').exists(), "DT-INF не найден в EDT проекте"
        assert (project_dir / 'src').exists(), "src не найден в EDT проекте"

    @pytest.mark.parametrize("tool", ["designer", "ibcmd"])
    @pytest.mark.parametrize("clean", ["0", "1"])
    def test_conf2xml_clean_dst(self, tmp_path, tool, clean):
        base_env = project_root / 'tests' / 'fixtures' / 'base_test.env'
        cf_file = project_root / 'tests' / 'fixtures' / 'edt_xml' / 'ПустаяКонфигурация.cf'
        dst_dir = tmp_path / 'ERP_xml'
        dst_dir.mkdir()
        junk = dst_dir / 'existing.txt'
        junk.write_text('existing', encoding='utf-8')
        env_file = tmp_path / 'conf2xml.env'
        env_file.write_text(
            f'ScriptName=conf2xml\n'
            f'V8_SRC_PATH="{cf_file}"\n'
            f'V8_DST_PATH="{dst_dir}"\n'
            f'V8_TEMP="{tmp_path / "temp"}"\n'
            f'V8_CONVERT_TOOL={tool}\n'
            f'V8_CONF_CLEAN_DST={clean}\n',
            encoding='utf-8',
        )

        env_files = [str(base_env), str(env_file)]
        assert run_conversion(env_files) == 0
        assert (dst_dir / 'Configuration.xml').stat().st_size > 0
        assert (dst_dir / 'ConfigDumpInfo.xml').stat().st_size > 0
        assert not (dst_dir / cf_file.stem).exists()
        assert junk.exists() == (clean == '0')
        if tool == 'ibcmd' and clean == '0':
            assert run_conversion(env_files) == 0
            assert junk.read_text(encoding='utf-8') == 'existing'

    @pytest.mark.parametrize(
        "overlap", [
            "source", "source_link", "nested_source_link", "source_link_into_destination",
            "temp", "ibcmd_data",
        ],
    )
    def test_conf2xml_refuses_to_clean_inputs(self, tmp_path, overlap, capsys):
        base_env = project_root / 'tests' / 'fixtures' / 'base_test.env'
        fixture_cf = project_root / 'tests' / 'fixtures' / 'edt_xml' / 'ПустаяКонфигурация.cf'
        dst_dir = tmp_path / 'xml'
        dst_dir.mkdir()
        src_dir = dst_dir if overlap == 'source' else tmp_path
        if overlap in {'source_link', 'nested_source_link'}:
            src_dir = tmp_path / 'sources'
            src_dir.mkdir()
        elif overlap == 'source_link_into_destination':
            src_dir = dst_dir / 'sources'
            src_dir.mkdir()
        cf_file = shutil.copy2(fixture_cf, src_dir)
        if overlap in {'source_link', 'nested_source_link'}:
            create_directory_link(dst_dir / 'sources', src_dir)
            src_parent = dst_dir
            if overlap == 'nested_source_link':
                src_parent = tmp_path / 'xml_alias'
                create_directory_link(src_parent, dst_dir)
            cf_file = src_parent / 'sources' / Path(cf_file).name
        elif overlap == 'source_link_into_destination':
            source_link = tmp_path / 'sources_alias'
            create_directory_link(source_link, src_dir)
            cf_file = source_link / Path(cf_file).name
        temp_dir = (dst_dir if overlap == 'temp' else tmp_path) / 'temp'
        marker = dst_dir / 'existing.txt'
        marker.write_text('existing', encoding='utf-8')
        env_file = tmp_path / 'conf2xml.env'
        env_file.write_text(
            f'ScriptName=conf2xml\n'
            f'V8_SRC_PATH="{cf_file}"\n'
            f'V8_DST_PATH="{dst_dir}"\n'
            f'V8_TEMP="{temp_dir}"\n'
            'V8_CONF_CLEAN_DST=1\n',
            encoding='utf-8',
        )
        if overlap == 'ibcmd_data':
            data_dir = dst_dir / 'ibcmd_data'
            data_dir.mkdir()
            (data_dir / 'existing.txt').write_text('ibcmd', encoding='utf-8')
            with env_file.open('a', encoding='utf-8') as env:
                env.write(f'V8_CONVERT_TOOL=ibcmd\nIBCMD_DATA="{data_dir}"\n')

        assert run_conversion([str(base_env), str(env_file)]) == 1
        assert 'V8_CONF_CLEAN_DST=1' in capsys.readouterr().out
        assert Path(cf_file).read_bytes() == fixture_cf.read_bytes()
        assert marker.read_text(encoding='utf-8') == 'existing'
        assert not (dst_dir / 'Configuration.xml').exists()
        if overlap == 'ibcmd_data':
            assert (data_dir / 'existing.txt').read_text(encoding='utf-8') == 'ibcmd'

    @pytest.mark.parametrize('mode', ['designer', 'ibcmd_staged', 'ibcmd_sync', 'name_collision'])
    def test_conf2xml_rejects_conflicting_destination_entries(self, tmp_path, mode, capsys):
        fixtures = project_root / 'tests' / 'fixtures'
        cf_file = fixtures / 'edt_xml' / 'ПустаяКонфигурация.cf'
        dst_dir = tmp_path / 'xml'
        dst_dir.mkdir()
        outside = tmp_path / 'outside'
        outside.mkdir()
        tool = 'designer' if mode == 'designer' else 'ibcmd'
        env_file = tmp_path / 'conf2xml.env'
        env_file.write_text(
            'ScriptName=conf2xml\n'
            f'V8_SRC_PATH="{cf_file}"\n'
            f'V8_DST_PATH="{dst_dir}"\n'
            f'V8_TEMP="{tmp_path / "temp"}"\n'
            f'V8_CONVERT_TOOL={tool}\n'
            'V8_CONF_CLEAN_DST=0\n',
            encoding='utf-8',
        )

        env_files = [str(fixtures / 'base_test.env'), str(env_file)]
        if mode == 'ibcmd_sync':
            assert run_conversion(env_files) == 0
            env_file.write_text(
                env_file.read_text(encoding='utf-8').replace(str(cf_file), str(cf_file.with_name('demo_otus_edt.cf'))),
                encoding='utf-8',
            )
        entry_names = {
            'name_collision': 'Configuration.xml', 'ibcmd_sync': 'Catalogs',
            'designer': 'Languages', 'ibcmd_staged': 'Languages',
        }
        entry = dst_dir / entry_names[mode]
        if mode == 'name_collision':
            entry.mkdir()
        else:
            create_directory_link(entry, outside)
        capsys.readouterr()

        assert run_conversion(env_files) == 1
        assert str(entry) in capsys.readouterr().out
        assert not list(outside.iterdir())
        if mode == 'name_collision':
            assert not list(entry.iterdir())

    def test_conf2xml_reports_failed_cleanup(self, tmp_path, monkeypatch, capsys):
        fixtures = project_root / 'tests' / 'fixtures'
        cf_file = fixtures / 'edt_xml' / 'ПустаяКонфигурация.cf'
        dst_dir = tmp_path / 'xml'
        dst_dir.mkdir()
        locked_file = dst_dir / 'locked.txt'
        locked_file.write_text('keep', encoding='utf-8')
        unlink = Path.unlink

        def unlink_with_locked_file(path, *args, **kwargs):
            if path == locked_file:
                raise PermissionError('file in use')
            return unlink(path, *args, **kwargs)

        monkeypatch.setattr(Path, 'unlink', unlink_with_locked_file)
        env_file = tmp_path / 'conf2xml.env'
        env_file.write_text(
            'ScriptName=conf2xml\n'
            f'V8_SRC_PATH="{cf_file}"\n'
            f'V8_DST_PATH="{dst_dir}"\n'
            f'V8_TEMP="{tmp_path / "temp"}"\n'
            'V8_CONF_CLEAN_DST=1\n',
            encoding='utf-8',
        )

        assert run_conversion([str(fixtures / 'base_test.env'), str(env_file)]) == 1
        assert str(locked_file) in capsys.readouterr().out
        assert not (dst_dir / 'Configuration.xml').exists()

    @pytest.mark.parametrize('script_name', ['conf2xml', 'ext2xml', 'ext2edt'])
    @pytest.mark.parametrize('clean', ['0', '1'])
    @pytest.mark.parametrize('link_in_parent', [False, True])
    def test_export_rejects_link_as_destination(self, tmp_path, script_name, clean, link_in_parent, capsys):
        fixtures = project_root / 'tests' / 'fixtures'
        source_name = ('ПустаяКонфигурация.cf' if script_name == 'conf2xml'
                       else 'otusJenkinsExampleEDT.Колонтитулы.cfe')
        source = fixtures / 'edt_xml' / source_name
        link = tmp_path / 'destination'
        target = tmp_path / 'outside'
        dst_dir = link / 'project' if link_in_parent else link
        external_output = target / 'project' if link_in_parent else target
        external_output.mkdir(parents=True)
        marker = external_output / 'keep.txt'
        marker.write_text('keep', encoding='utf-8')
        create_directory_link(link, target)
        env_file = tmp_path / 'convert.env'
        env_file.write_text(
            f'ScriptName={script_name}\n'
            f'V8_SRC_PATH="{source}"\n'
            f'V8_DST_PATH="{dst_dir}"\n'
            f'V8_TEMP="{tmp_path / "temp"}"\n'
            f'V8_CONF_CLEAN_DST={clean}\n'
            f'V8_EXT_CLEAN_DST={clean}\n',
            encoding='utf-8',
        )

        assert run_conversion([str(fixtures / 'base_test.env'), str(env_file)]) == 1
        assert str(link) in capsys.readouterr().out
        assert list(external_output.iterdir()) == [marker]

    @pytest.mark.parametrize('base_kind', ['V8_BASE_IB', 'V8_BASE_CONFIG'])
    @pytest.mark.parametrize('destination_inside_base', [False, True])
    def test_ext2xml_refuses_to_clean_base_input(self, tmp_path, base_kind, destination_inside_base, capsys):
        fixtures = project_root / 'tests' / 'fixtures'
        base_env = fixtures / 'base_test.env'
        cfe_file = fixtures / 'edt_xml' / 'otusJenkinsExampleEDT.Колонтитулы.cfe'
        if destination_inside_base:
            base_input = tmp_path / 'base'
            dst_dir = base_input / 'extensions'
            marker = dst_dir / 'existing.txt'
        else:
            dst_dir = tmp_path / 'extensions'
            base_input = dst_dir / 'base'
            marker = base_input / 'existing.txt'
        marker.parent.mkdir(parents=True)
        marker.write_text('base', encoding='utf-8')
        env_file = tmp_path / 'ext2xml.env'
        env_file.write_text(
            'ScriptName=ext2xml\n'
            f'V8_SRC_PATH="{cfe_file}"\n'
            f'V8_DST_PATH="{dst_dir}"\n'
            f'V8_TEMP="{tmp_path / "temp"}"\n'
            f'{base_kind}="{base_input}"\n'
            'V8_EXT_CLEAN_DST=1\n',
            encoding='utf-8',
        )

        assert run_conversion([str(base_env), str(env_file)]) == 1
        assert 'V8_EXT_CLEAN_DST=1' in capsys.readouterr().out
        assert list(marker.parent.iterdir()) == [marker]
        assert not (dst_dir / 'Configuration.xml').exists()

    def test_conf2cf_from_xml_with_ibcmd_when_available(self):
        """
        Конвертация XML → CF с инструментом ibcmd при наличии IBCMD_TOOL
        """
        base_env = project_root / 'tests' / 'fixtures' / 'base_test.env'
        base_vars = load_env_file(str(base_env), silent=True)
        if not base_vars or 'IBCMD_TOOL' not in base_vars or not Path(base_vars['IBCMD_TOOL']).exists():
            pytest.skip("IBCMD_TOOL не настроен, тест пропущен")
        src_xml = project_root / 'tests' / 'fixtures' / 'cf' / 'ConfXML'
        dst_cf = self.output_dir / 'xml_ibcmd.cf'
        tmp_env = self.output_dir / 'xml2cf_ibcmd.env'
        with open(tmp_env, 'w', encoding='utf-8') as f:
            f.write('ScriptName=conf2cf\n')
            f.write('V8_CONVERT_TOOL=ibcmd\n')
            f.write('V8_IB_SERVER=\n')
            f.write('V8_IB_NAME=\n')
            f.write(f'V8_SRC_PATH="{str(src_xml)}"\n')
            f.write(f'V8_DST_PATH="{str(dst_cf)}"\n')
        exit_code = run_conversion([str(base_env), str(tmp_env)])
        assert exit_code == 0
        assert dst_cf.exists() and dst_cf.stat().st_size > 0

    def test_server_ib_dt_roundtrip(self):
        """Проверяет фактическое восстановление тестовой серверной ИБ из DT."""
        if os.environ.get('RUN_DESTRUCTIVE_1C_TESTS') != '1':
            pytest.skip("Установите RUN_DESTRUCTIVE_1C_TESTS=1 для destructive DT restore")
        base_env = project_root / 'projects' / 'base.env'
        project_env = (
            project_root / 'projects' / 'Demo' / 'ibcmd' /
            'Демо_cf_в_server_ib_ibcmd' / 'Демо_cf_в_server_ib_ibcmd_conf2ib.env'
        )
        base_vars = load_env_file(str(base_env), silent=True)
        project_vars = load_env_file(str(project_env), silent=True)
        if not base_vars or not project_vars:
            pytest.skip("Настройки демонстрационной серверной ИБ не найдены")
        merged_vars = {**base_vars, **project_vars}
        required = ['V8_DB_SRV_DBMS', 'V8_IB_SERVER', 'V8_DB_SRV_USR', 'V8_DB_SRV_PWD']
        ibcmd_available = (
            Path(base_vars.get('IBCMD_TOOL', '')).exists() and
            not any(not base_vars.get(key) for key in required)
        )
        if not ibcmd_available:
            pytest.skip("IBCMD или параметры серверной БД не настроены")

        convert_tools = ['ibcmd']
        if (
            Path(base_vars.get('V8_TOOL', '')).exists() and
            merged_vars.get('V8_IB_USER')
        ):
            convert_tools.append('designer')

        def run_scenario(name, lines):
            env_file = self.output_dir / f'{name}.env'
            with open(env_file, 'w', encoding='utf-8') as f:
                f.write('\n'.join(lines) + '\n')
            return run_conversion([str(base_env), str(project_env), str(env_file)])

        def dump_config(server_ib, output_file, name):
            result = run_scenario(name, [
                'ScriptName=conf2cf',
                'V8_CONVERT_TOOL=ibcmd',
                f'V8_SRC_PATH="{server_ib}"',
                f'V8_DST_PATH="{output_file}"',
            ])
            assert result == 0
            assert output_file.exists() and output_file.stat().st_size > 0

        def config_generation_id():
            wrapper = IbcmdToolWrapper(merged_vars, Logger(silent=True))
            assert wrapper.is_available()
            command = [
                str(wrapper.tool_path),
                'infobase', 'config', 'generation-id',
                *wrapper._infobase_connection_args(Path('.'), use_server=True),
            ]
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                encoding='utf-8',
                errors='replace',
            )
            assert result.returncode == 0, result.stderr or result.stdout
            return result.stdout.strip()

        server_ib = project_vars['V8_DST_PATH']
        empty_cf = project_root / 'tests' / 'fixtures' / 'edt_xml' / 'ПустаяКонфигурация.cf'

        for convert_tool in convert_tools:
            dt_file = self.output_dir / f'server_ib_backup_{convert_tool}.dt'
            before_cf = self.output_dir / f'before_{convert_tool}.cf'
            mutated_cf = self.output_dir / f'mutated_{convert_tool}.cf'
            after_cf = self.output_dir / f'after_{convert_tool}.cf'

            assert run_scenario(f'ib2dt_{convert_tool}', [
                'ScriptName=ib2dt',
                f'V8_CONVERT_TOOL={convert_tool}',
                f'V8_SRC_PATH="{server_ib}"',
                f'V8_DST_PATH="{dt_file}"',
            ]) == 0
            assert dt_file.exists() and dt_file.stat().st_size > 0
            dump_config(server_ib, before_cf, f'before_{convert_tool}')
            before_generation = config_generation_id()

            try:
                assert run_scenario(f'mutate_{convert_tool}', [
                    'ScriptName=conf2ib',
                    'V8_CONVERT_TOOL=ibcmd',
                    f'V8_SRC_PATH="{empty_cf}"',
                    f'V8_DST_PATH="{server_ib}"',
                ]) == 0
                dump_config(server_ib, mutated_cf, f'mutated_{convert_tool}')
                assert mutated_cf.read_bytes() != before_cf.read_bytes()
                assert config_generation_id() != before_generation

                assert run_scenario(f'dt2ib_{convert_tool}', [
                    'ScriptName=dt2ib',
                    f'V8_CONVERT_TOOL={convert_tool}',
                    f'V8_SRC_PATH="{dt_file}"',
                    f'V8_DST_PATH="{server_ib}"',
                    'V8_IB_UPDATE=1',
                ]) == 0
                dump_config(server_ib, after_cf, f'after_{convert_tool}')
                assert after_cf.read_bytes() != mutated_cf.read_bytes()
                assert config_generation_id() == before_generation
            finally:
                assert run_scenario(f'cleanup_{convert_tool}', [
                    'ScriptName=dt2ib',
                    'V8_CONVERT_TOOL=ibcmd',
                    f'V8_SRC_PATH="{dt_file}"',
                    f'V8_DST_PATH="{server_ib}"',
                    'V8_IB_UPDATE=1',
                ]) == 0
                assert config_generation_id() == before_generation


if __name__ == '__main__':
    # Запуск тестов с подробным выводом
    pytest.main([__file__, '-v', '-s'])

    def test_demo_edt_cf_debug_commands(self):
        """
        Тест проверки выполнения команд из лога отладки для проекта Демо_edt_в_cf
        
        Проверяет:
        - Успешное выполнение конвертации в режиме отладки
        - Извлечение команд из лога
        - Поэтапное выполнение каждой команды вручную
        - Успешность выполнения каждой команды
        - Создание итогового CF файла
        """
        import subprocess
        import re
        import tempfile
        
        # Arrange: подготовка путей
        demo_project_env = project_root / 'projects' / 'Демо_edt_в_cf' / 'Демо_edt_в_cf_conf2cf.env'
        
        # Проверяем наличие проекта
        assert demo_project_env.exists(), f"Проект Демо_edt_в_cf не найден: {demo_project_env}"
        
        # Создаем временный файл для лога
        with tempfile.NamedTemporaryFile(mode='w+', suffix='.log', delete=False, encoding='utf-8') as log_file:
            log_path = Path(log_file.name)
        
        try:
            # Act 1: Запускаем конвертацию в режиме отладки
            print(f"\n[ЭТАП 1] Запуск конвертации в режиме отладки...")
            
            convert_script = project_root / 'src' / 'core' / 'convert.py'
            cmd = [
                sys.executable,
                str(convert_script),
                '--env', str(demo_project_env),
                '--debug'
            ]
            
            # Запускаем процесс и сохраняем вывод
            process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                cwd=str(project_root)
            )
            
            # Читаем вывод и сохраняем в файл
            output_lines = []
            for line in iter(process.stdout.readline, b''):
                if not line:
                    break
                
                # Декодируем с обработкой разных кодировок
                decoded_line = None
                for encoding in ['utf-8', 'cp1251', 'cp866']:
                    try:
                        decoded_line = line.decode(encoding)
                        break
                    except (UnicodeDecodeError, AttributeError):
                        continue
                
                if decoded_line is None:
                    decoded_line = line.decode('utf-8', errors='replace')
                
                output_lines.append(decoded_line)
                log_file.write(decoded_line)
            
            process.stdout.close()
            exit_code = process.wait()
            log_file.flush()
            
            # Assert 1: Проверяем успешность конвертации
            assert exit_code == 0, f"Конвертация завершилась с ошибкой (код: {exit_code})"
            print(f"[OK] Конвертация завершена успешно (код: {exit_code})")
            
            # Act 2: Извлекаем команды из лога
            print(f"\n[ЭТАП 2] Извлечение команд из лога...")
            
            # Читаем лог-файл
            with open(log_path, 'r', encoding='utf-8', errors='replace') as f:
                log_content = f.read()
            
            # Ищем строки с командами (паттерн: [ОТЛАДКА] Команда: ...)
            # Убираем ANSI escape коды
            ansi_escape = re.compile(r'\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])')
            log_content_clean = ansi_escape.sub('', log_content)
            
            # Извлекаем команды
            command_pattern = r'\[ОТЛАДКА\]\s+Команда:\s+(.+?)(?:\n|$)'
            commands = re.findall(command_pattern, log_content_clean, re.MULTILINE)
            
            # Assert 2: Проверяем что команды найдены
            assert len(commands) > 0, "Команды не найдены в логе отладки"
            print(f"[OK] Найдено команд: {len(commands)}")
            
            # Выводим найденные команды
            for i, cmd_str in enumerate(commands, 1):
                print(f"\n[КОМАНДА {i}] {cmd_str[:100]}...")
            
            # Act 3: Выполняем каждую команду поэтапно
            print(f"\n[ЭТАП 3] Поэтапное выполнение команд...")
            
            executed_commands = []
            failed_commands = []
            
            for i, cmd_str in enumerate(commands, 1):
                print(f"\n[ВЫПОЛНЕНИЕ {i}/{len(commands)}]")
                print(f"Команда: {cmd_str[:80]}...")
                
                try:
                    # Парсим команду (разбиваем на аргументы с учетом кавычек)
                    import shlex
                    cmd_args = shlex.split(cmd_str)
                    
                    # Выполняем команду
                    result = subprocess.run(
                        cmd_args,
                        capture_output=True,
                        text=True,
                        encoding='cp1251',
                        errors='replace',
                        timeout=300  # 5 минут таймаут
                    )
                    
                    # Проверяем результат
                    if result.returncode == 0:
                        print(f"[OK] Команда выполнена успешно (код: {result.returncode})")
                        executed_commands.append({
                            'index': i,
                            'command': cmd_str,
                            'returncode': result.returncode,
                            'success': True
                        })
                    else:
                        print(f"[ОШИБКА] Команда завершилась с ошибкой (код: {result.returncode})")
                        if result.stderr:
                            print(f"Stderr: {result.stderr[:200]}")
                        failed_commands.append({
                            'index': i,
                            'command': cmd_str,
                            'returncode': result.returncode,
                            'stderr': result.stderr,
                            'success': False
                        })
                
                except subprocess.TimeoutExpired:
                    print(f"[ОШИБКА] Команда превысила таймаут (300 сек)")
                    failed_commands.append({
                        'index': i,
                        'command': cmd_str,
                        'error': 'Timeout',
                        'success': False
                    })
                
                except Exception as e:
                    print(f"[ОШИБКА] Исключение при выполнении команды: {e}")
                    failed_commands.append({
                        'index': i,
                        'command': cmd_str,
                        'error': str(e),
                        'success': False
                    })
            
            # Assert 3: Проверяем что все команды выполнены успешно
            print(f"\n[ИТОГИ]")
            print(f"Всего команд: {len(commands)}")
            print(f"Успешно выполнено: {len(executed_commands)}")
            print(f"Завершились с ошибкой: {len(failed_commands)}")
            
            if failed_commands:
                print(f"\n[ОШИБКИ]")
                for cmd_info in failed_commands:
                    print(f"  Команда {cmd_info['index']}: {cmd_info['command'][:60]}...")
                    if 'returncode' in cmd_info:
                        print(f"    Код возврата: {cmd_info['returncode']}")
                    if 'error' in cmd_info:
                        print(f"    Ошибка: {cmd_info['error']}")
            
            # Проверяем что нет ошибок
            assert len(failed_commands) == 0, \
                f"Некоторые команды завершились с ошибкой: {len(failed_commands)} из {len(commands)}"
            
            # Act 4: Проверяем создание итогового файла
            print(f"\n[ЭТАП 4] Проверка создания итогового CF файла...")
            
            # Читаем путь к выходному файлу из .env
            env_vars = load_env_file(str(demo_project_env), silent=True)
            output_file = Path(env_vars['V8_DST_PATH'])
            
            # Assert 4: Проверяем что файл создан
            assert output_file.exists(), f"Выходной CF файл не создан: {output_file}"
            
            file_size = output_file.stat().st_size
            assert file_size > 0, "Выходной файл пустой"
            assert file_size > 1024 * 1024, f"Выходной файл слишком маленький: {file_size} байт"
            
            print(f"[OK] CF файл создан: {output_file.name}")
            print(f"[OK] Размер файла: {file_size / (1024 * 1024):.2f} МБ")
            
            print(f"\n[УСПЕХ] Все команды выполнены успешно!")
        
        finally:
            # Cleanup: удаляем временный лог-файл
            if log_path.exists():
                log_path.unlink()
