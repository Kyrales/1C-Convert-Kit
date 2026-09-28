"""Раскрытие ссылок на поля .env и переменные окружения."""

import os
import re
from typing import Dict, Mapping


class EnvReferenceError(ValueError):
    """Ошибка ссылки в значении .env."""


_REFERENCE = re.compile(r"%%|%([^%\r\n]+)%")


def resolve_env_references(values: Mapping[str, str], system_env: Mapping[str, str]) -> Dict[str, str]:
    """Вернуть раскрытые значения, сохранив исходные словари."""
    resolved: Dict[str, str] = {}
    system_names = {name.upper(): name for name in system_env} if os.name == "nt" else {}

    def resolve(name: str, stack: tuple) -> str:
        if name in resolved:
            return resolved[name]
        if name in stack:
            raise EnvReferenceError("Циклическая ссылка .env: " + " → ".join(stack + (name,)))

        def replace(match: re.Match) -> str:
            ref = match.group(1)
            if ref is None:
                return "%"
            if ref in values:
                return resolve(ref, stack + (name,))
            system_name = system_names.get(ref.upper()) if os.name == "nt" else ref
            if system_name is not None and system_name in system_env:
                return system_env[system_name]
            raise EnvReferenceError("Поле {}: неизвестная ссылка %{}%".format(name, ref))

        resolved[name] = _REFERENCE.sub(replace, values[name])
        return resolved[name]

    for field in values:
        resolve(field, ())
    return resolved
