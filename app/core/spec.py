"""Valida JSON contra os schemas do próprio YAML da spec 1.7.1."""

import re
from functools import cache
from pathlib import Path
from typing import Any

import yaml
from jsonschema import FormatChecker
from openapi_schema_validator import OAS30Validator, oas30_format_checker

SPEC_PATH = Path(__file__).parents[2] / "docs" / "spec" / "opendelivery-1.7.1.yaml"


_TIME = re.compile(r"([01]\d|2[0-3]):[0-5]\d(:[0-5]\d(\.\d+)?)?(Z|[+-]\d{2}:\d{2})?")
_FORMATS = FormatChecker(formats=())
_FORMATS.checkers = dict(oas30_format_checker.checkers)


@_FORMATS.checks("time")
def _is_time(value: object) -> bool:
    # A spec usa horas como "10:00:00.000Z" (e o próprio exemplo dela).
    return not isinstance(value, str) or _TIME.fullmatch(value) is not None


@cache
def document() -> dict[str, Any]:
    return yaml.load(SPEC_PATH.read_text(encoding="utf-8"), Loader=yaml.CSafeLoader)


@cache
def _validator(name: str) -> OAS30Validator:
    schema = {"$ref": f"#/components/schemas/{name}", "components": document()["components"]}
    return OAS30Validator(schema, format_checker=_FORMATS)


def errors(name: str, data: Any, limit: int = 5) -> list[str]:
    found = []
    for error in _validator(name).iter_errors(data):
        path = ".".join(str(part) for part in error.absolute_path) or "(raiz)"
        found.append(f"{path}: {error.message[:200]}")
        if len(found) == limit:
            break
    return found


class SpecViolation(ValueError):
    """Algo que a própria aplicação produziu saiu da spec."""


def check(name: str, data: Any) -> None:
    """Garante que o que a aplicação produz segue a spec."""
    if found := errors(name, data):
        raise SpecViolation(f"{name} fora da spec: {'; '.join(found)}")
