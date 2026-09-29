"""Раскрытие ссылок на поля .env и переменные окружения."""

import os
import re
from typing import Dict, Mapping


class EnvReferenceError(ValueError):
    """Ошибка ссылки в значении .env."""


_REFERENCE = re.compile(r"%%|%([^%\r\n]+)%")
_UNSAFE_FILENAME_CHAR = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def resolve_env_references(values: Mapping[str, str], system_env: Mapping[str, str]) -> Dict[str, str]:
    """Вернуть раскрытые значения, сохранив исходные словари."""
    resolved: Dict[str, str] = {}
    cache: Dict[tuple, str] = {}
    system_names = {name.upper(): name for name in system_env} if os.name == "nt" else {}

    def resolve(name: str, stack: tuple, destination: bool = False) -> str:
        if name in stack:
            raise EnvReferenceError("Циклическая ссылка .env: " + " → ".join(stack + (name,)))
        if (name, destination) in cache:
            return cache[(name, destination)]

        def replace(match: re.Match) -> str:
            ref = match.group(1)
            if ref is None:
                return "%"
            if ref in values:
                value = resolve(ref, stack + (name,), destination)
                if destination and ref == 'GIT_BRANCH_SRC':
                    return _UNSAFE_FILENAME_CHAR.sub('_', value)
                return value
            system_name = system_names.get(ref.upper()) if os.name == "nt" else ref
            if system_name is not None and system_name in system_env:
                return system_env[system_name]
            raise EnvReferenceError("Поле {}: неизвестная ссылка %{}%".format(name, ref))

        cache[(name, destination)] = _REFERENCE.sub(replace, values[name])
        return cache[(name, destination)]

    for field in values:
        resolved[field] = resolve(field, (), field == 'V8_DST_PATH')
    return resolved
