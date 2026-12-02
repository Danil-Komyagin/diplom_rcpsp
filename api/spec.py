"""
Загрузка OpenAPI-спецификации и проверка данных по её схемам.

Спецификация `openapi.yaml` в корне репозитория — единый источник правды
для клиента и сервера. Сервер и заглушка не дублируют схемы в коде,
а проверяют входящие данные прямо по разделу `components/schemas`.
"""
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List

import yaml
from jsonschema import Draft7Validator

SPEC_PATH = Path(__file__).resolve().parent.parent / "openapi.yaml"
API_PREFIX = "/v1"


@lru_cache(maxsize=1)
def load_spec() -> Dict[str, Any]:
    """Читает openapi.yaml (один раз за процесс)."""
    with SPEC_PATH.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


def _validator_for(schema_name: str) -> Draft7Validator:
    spec = load_spec()
    # Ссылки вида #/components/schemas/X разрешаются внутри этого же документа
    schema = {
        "$ref": f"#/components/schemas/{schema_name}",
        "components": spec["components"],
    }
    return Draft7Validator(schema)


def _format_path(path) -> str:
    out = ""
    for part in path:
        if isinstance(part, int):
            out += f"[{part}]"
        else:
            out += ("." if out else "") + str(part)
    return out or "(тело запроса)"


_MESSAGES = {
    "required": "отсутствует обязательное поле",
    "type": "неверный тип значения",
    "minimum": "значение слишком мало",
    "minLength": "строка не может быть пустой",
    "maxLength": "строка слишком длинная",
    "enum": "недопустимое значение",
    "minProperties": "должен содержать хотя бы один элемент",
}


def _humanize(error) -> str:
    where = _format_path(error.absolute_path)
    validator = error.validator
    if validator == "required":
        # error.message: "'name' is a required property"
        field = error.message.split("'")[1] if "'" in error.message else ""
        target = f"{where}.{field}" if error.absolute_path else field
        return f"{target}: отсутствует обязательное поле"
    if validator == "minimum":
        return f"{where}: значение должно быть не меньше {error.validator_value}"
    if validator == "type":
        return f"{where}: ожидается тип {error.validator_value}"
    if validator == "enum":
        allowed = ", ".join(map(str, error.validator_value))
        return f"{where}: недопустимое значение, допустимо: {allowed}"
    return f"{where}: {_MESSAGES.get(validator, error.message)}"


def schema_errors(schema_name: str, data: Any) -> List[str]:
    """Возвращает список понятных сообщений о несоответствии data схеме."""
    validator = _validator_for(schema_name)
    errors = sorted(validator.iter_errors(data), key=lambda e: list(e.absolute_path))
    return [_humanize(e) for e in errors]
