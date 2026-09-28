"""Текст справки по доступным переменным."""

from typing import Mapping


def format_variable_help(env_values: Mapping[str, str], system_env: Mapping[str, str]) -> str:
    def entries(values: Mapping[str, str]) -> str:
        return "\n".join("%{}% = {}".format(name, value.replace("\r", "\\r").replace("\n", "\\n"))
                         for name, value in sorted(values.items(), key=lambda item: item[0].lower()))

    return ("Поля .env имеют приоритет над системными переменными с тем же именем.\n\n"
            "Поля .env:\n" + entries(env_values) + "\n\nСистемные переменные:\n" + entries(system_env))
