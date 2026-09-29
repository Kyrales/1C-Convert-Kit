# Environment References Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Подставлять `%ИМЯ%` из полей `.env` и системного окружения при конвертации и показывать доступные имена со значениями в редакторе проекта.

**Architecture:** Оставить чтение и сохранение `.env` сырыми. Отдельная чистая функция раскрывает итоговый набор значений после объединения файлов и переопределения `--output`; её используют CLI и GUI-раннер. Редактор собирает текущие значения формы и показывает их вместе с окружением в отдельной справке.

**Tech Stack:** Python, `pathlib`, `os.environ`, `re`, FreeSimpleGUI, pytest; новые зависимости не нужны.

**Spec:** `docs/superpowers/specs/2026-09-28-env-references-design.md`

## Global Constraints

- Проектные `.env` переопределяют базовый; исходный текст с `%...%` сохраняется в файле и в полях редактора.
- Поле `.env` имеет приоритет над одноимённой системной переменной; имена `.env` точные, системные на Windows без учёта регистра.
- Неизвестные и циклические ссылки останавливают запуск без раскрытия значений в сообщении об ошибке; `%%` даёт буквальный `%`.
- При ошибке раскрытия не печатать исходный `--output` или отладочную команду GUI с его значением. При успешном запуске пути источника и назначения остаются в обычном логе, как сейчас.
- Имена между `%` могут содержать кириллицу и скобки, как `%ИМЯ%` и `%ProgramFiles(x86)%`; диагностика merge не выводит значения полей.
- Справка показывает все имена и полные значения `.env` и системных переменных без маскировки по явному выбору пользователя.
- Текущий запрет на назначение внутри переключаемого Git-репозитория сохраняется. Новый код должен быть совместим с Python 3.8 и не требовать новых пакетов.

## Review Focus

- Значение `%GIT_BRANCH_SRC%` в `V8_DST_PATH` должно стать именем ветки после объединения базового и проектного `.env`; тест в Task 2.
- Неизвестное `%NAME%` не должно уходить в путь к файлу или в лог со значением другого поля; тесты в Task 1 и Task 2.
- Прямой и косвенный цикл (`A=%B%`, `B=%A%`) должен завершаться понятной ошибкой, а не рекурсией без конца; тест в Task 1.
- Пустая ссылка, `%%` и одиночный `%` не должны ломать обычное значение; тест в Task 1.
- Если `GIT_BRANCH_SRC=%EMPTY%` раскрывается в пустую строку, остановка GUI должна сохранить прежнее поведение; тест в Task 2.

---

### Task 1: Раскрытие ссылок в наборе параметров

**Files:**
- Create: `src/core/env_references.py`
- Create: `tests/unit/test_env_references.py`

**Interfaces:**
- Produces: `class EnvReferenceError(ValueError)` и `resolve_env_references(values: Mapping[str, str], system_env: Mapping[str, str]) -> Dict[str, str]`.
- Функция не меняет входные словари и не пишет в глобальное окружение. Подстановка полей `.env` рекурсивная; найденное системное значение вставляется буквально.

- [ ] **Step 1: Написать падающие тесты** `test_expands_branch_in_destination`, `test_project_value_wins_over_system`, `test_empty_project_value_wins_over_system`, `test_nested_env_reference`, `test_unicode_and_parenthesized_names`, `test_unknown_reference_names_field`, `test_cycle_reports_chain`, `test_literal_percent` в `tests/unit/test_env_references.py`. Ключевые проверки: `sppr_%GIT_BRANCH_SRC%.cf` → `sppr_develop.cf`; `%ИМЯ%` и `%ProgramFiles(x86)%` раскрываются; пустое поле `EMPTY=` имеет приоритет над системным `EMPTY=secret`; неизвестное `%НЕИЗВЕСТНО%` вызывает ошибку; `%temp%` на Windows берётся из переданного `system_env` с ключом `TEMP`; `%%` → `%`; одиночный `%` остаётся; ошибка не содержит исходных значений.
- [ ] **Step 2: Проверить RED.** Run: `python -m pytest tests/unit/test_env_references.py -q`. Expected: тесты падают из-за отсутствия интерфейса/поведения.
- [ ] **Step 3: Реализовать интерфейс** в `src/core/env_references.py`. Распознавать `%%` и `%<непустое имя без % и перевода строки>%`; разрешать вложенные поля с отслеживанием стека; системные имена на Windows искать без учёта регистра. В ошибке указывать поле и имя/цепочку ссылки, но не исходное значение.
- [ ] **Step 4: Проверить GREEN.** Run: `python -m pytest tests/unit/test_env_references.py -q`. Expected: все тесты проходят.
- [ ] **Step 5: Зафиксировать задачу.** Выполнить по очереди: `git add src/core/env_references.py tests/unit/test_env_references.py` и `git commit -m "feat: resolve env references"`.

### Task 2: Подключение к CLI и GUI-раннеру

**Files:**
- Modify: `src/core/convert.py` (`run_conversion()`)
- Modify: `src/gui/conversion_runner.py` (`_run_single_conversion()`)
- Create: `tests/unit/test_env_reference_conversion.py`
- Modify: `tests/unit/test_conversion_runner_stop.py`

**Interfaces:**
- Consumes: `resolve_env_references()` и `EnvReferenceError` из Task 1.
- `merge_env_files()` и `load_env_file()` сохраняют прежний контракт и возвращают сырой текст.

- [ ] **Step 1: Написать падающие тесты** на запуск `run_conversion()` с подменой только внешнего конвертера: после merge базового `GIT_BRANCH_SRC=main` и проектного `GIT_BRANCH_SRC=develop` конвертер получает `V8_DST_PATH=...sppr_develop.cf`; `--output=...%GIT_BRANCH_SRC%.cf` тоже раскрывается; `--output=%ROOT%\out.cf` при абсолютном `ROOT` раскрывается до абсолютного пути без префикса текущего каталога; неизвестное имя даёт код 1 до создания конвертера. Проверить, что при переопределении `V8_DST_PATH=private%UNKNOWN%` в логе нет ни `private`, ни старого значения из базового файла; сырой `--output` при ошибке тоже не выводится. Тесты GUI-раннера задают `GIT_BRANCH_SRC=%EMPTY%`, `EMPTY=` при системном `EMPTY=secret` и проверяют прежний `terminate()`; отдельный сценарий проверяет одинаковое раскрытие конфликтующего `.env`/системного имени в `run_conversion()` и решении GUI-раннера об отмене при переданном `custom_dst_path`. Отладочная команда GUI не выводит значение `--output`.
- [ ] **Step 2: Проверить RED.** Run: `python -m pytest tests/unit/test_env_reference_conversion.py tests/unit/test_conversion_runner_stop.py -q`. Expected: новые проверки падают по конкретному несовпадению значений/поведения.
- [ ] **Step 3: Подключить раскрытие** в `run_conversion()` после merge и `--output`, до выбора конвертера и Git-проверок. Убрать существующий ранний `os.path.abspath(output_path)`: сначала записать сырой `--output` в набор, раскрыть ссылки, затем сделать итоговый `V8_DST_PATH` абсолютным путём только при переданном `--output`. При `EnvReferenceError` логировать ошибку без значения и возвращать 1. Убрать значения из сообщения о переопределении в `merge_env_files()`; оставлять только имя поля. Сообщение о применении `--output` сделать без исходного пути; в отладочном сообщении GUI скрывать значение `--output`. В `_run_single_conversion()` раскрывать тот же итоговый набор с тем же приоритетом до определения, нужно ли ждать завершения процесса при отмене; если раскрытие не удалось, оставить консервативное ожидание при непустом сыром `GIT_BRANCH_SRC`.
- [ ] **Step 4: Проверить GREEN и регрессию.** Run: `python -m pytest tests/unit/test_env_reference_conversion.py tests/unit/test_conversion_runner_stop.py tests/unit/test_git_branch_src.py -q`. Expected: все тесты проходят; при пустом `GIT_BRANCH_SRC` Git-код не вызывается.
- [ ] **Step 5: Зафиксировать задачу.** Добавить только файлы Task 2 и сделать `git commit -m "feat: apply env references in conversion"`.

### Task 3: Справка по доступным переменным в редакторе

**Files:**
- Modify: `src/gui/project_editor.py` (`_create_layout()`, `_show_window()` и сбор значений формы)
- Create: `src/gui/variable_help.py` (форматирование списка)
- Modify: `src/config/base.env.template` (пример `%GIT_BRANCH_SRC%`)
- Create: `tests/unit/test_env_reference_help.py`

**Interfaces:**
- Produces: `format_variable_help(env_values: Mapping[str, str], system_env: Mapping[str, str]) -> str` в `src/gui/variable_help.py`.
- Сбор данных для справки: базовый `.env`, затем все проектные `*.env` по имени, как в CLI, затем непустые активные значения формы; `ScriptName` берётся из текущего выбора. Выключенные, пустые и информационные поля формы не меняют снимок значений с диска; неизвестные редактору ключи из файлов сохраняются. Разделы `.env` и «Система» перечисляют все имена и значения; одинаковые имена видны в обоих разделах.

- [ ] **Step 1: Написать падающие тесты** на `format_variable_help()` и сбор данных формы: `%GIT_BRANCH_SRC% = develop`, `%TEMP% = C:\Temp`, секретное значение показывается полностью по требованию пользователя, переводы строк экранируются. Два проектных `.env` с одинаковым ключом дают значение из последнего по имени; несохранённый непустой активный ввод перекрывает его; выключенное/пустое поле не вносит текст `(base_1.env)` или пустую строку; произвольный ключ из файлов, отсутствующий в форме, остаётся.
- [ ] **Step 2: Проверить RED.** Run: `python -m pytest tests/unit/test_env_reference_help.py -q`. Expected: отсутствие интерфейса/поведения.
- [ ] **Step 3: Реализовать справку.** Добавить кнопку `Переменные %` рядом с заголовком «Параметры проекта», обработчик события и модальное окно с прокручиваемым текстом и кнопкой закрытия. Использовать тот же порядок файлов, что CLI, и накладывать лишь непустые активные значения формы. Показывать полные значения из текущей формы/`.env` и `os.environ` без маскировки или усечения; подписать приоритет `.env`. Дополнить шаблон закомментированным примером пути с `%GIT_BRANCH_SRC%` (активный пример без определения ветки вызвал бы ошибку).
- [ ] **Step 4: Проверить GREEN и GUI.** Run: `python -m pytest tests/unit/test_env_reference_help.py tests/unit/test_project_editor_unit.py -q`. Expected: все тесты проходят. Затем открыть редактор, проверить кнопку, прокрутку и сохранение исходного `%...%` без подстановки.
- [ ] **Step 5: Общая проверка и фиксация.** Run: `python -m pytest tests/unit -q` и `git diff --check`. Expected: 0 failures, 0 diff errors. Добавить только файлы Task 3 и сделать `git commit -m "feat: show available env references"`.
