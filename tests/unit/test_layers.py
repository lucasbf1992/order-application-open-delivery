"""Dependências entre camadas (docs/REFATORACAO.md): conferidas pelos imports de cada arquivo."""

import ast
from pathlib import Path

import pytest

APP = Path(__file__).parents[2] / "app"

# Quem pode importar o quê, por pasta. Prefixos de módulo proibidos.
FORBIDDEN = {
    "routes": ("app.repositories", "app.clients", "app.services.", "httpx", "sqlalchemy"),
    "services": ("app.api", "fastapi", "httpx"),
    "repositories": ("app.services", "app.api", "app.clients", "fastapi", "httpx"),
    "clients": ("app.services", "app.repositories", "app.api", "fastapi", "sqlalchemy"),
    "models": ("app.services", "app.api", "app.repositories", "app.clients", "fastapi", "httpx"),
    "schemas": ("app.services", "app.api", "app.repositories", "app.clients", "fastapi"),
    "core": ("app.services", "app.api", "app.repositories", "app.clients", "httpx"),
}
# Exceções documentadas: o que a camada pode importar apesar da regra acima.
EXCEPTIONS = {
    "services": ("sqlalchemy.ext.asyncio", "sqlalchemy.orm.exc"),  # tipo da sessão; StaleDataError
    "core": ("app.models",),  # database.py cria as tabelas; errors.py conhece FastAPI
    "repositories": ("sqlalchemy", "app.models"),
    "models": ("sqlalchemy", "app.core.clock"),
    "schemas": ("pydantic",),
}


def imports_of(path: Path) -> list[str]:
    names = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.append(node.module)
    return names


def layer_of(path: Path) -> str | None:
    relative = path.relative_to(APP)
    if relative.parts[0] == "api":
        return "routes" if relative.parts[1:2] == ("routes",) else None
    return relative.parts[0] if len(relative.parts) > 1 else None


def problems(path: Path, layer: str) -> list[str]:
    found = []
    for module in imports_of(path):
        if any(module == ok or module.startswith(ok + ".") for ok in EXCEPTIONS.get(layer, ())):
            continue
        for banned in FORBIDDEN[layer]:
            if (
                module == banned
                or module.startswith(banned.rstrip(".") + ".")
                or banned.endswith(".")
                and module.startswith(banned)
            ):
                found.append(module)
    return found


@pytest.mark.parametrize("layer", sorted(FORBIDDEN))
def test_layer_imports_only_what_it_may(layer):
    folder = APP / ("api/routes" if layer == "routes" else layer)
    bad = {
        str(path.relative_to(APP)): problems(path, layer)
        for path in folder.rglob("*.py")
        if problems(path, layer)
    }

    assert bad == {}


def test_only_http_clients_and_the_cli_use_httpx():
    allowed = {APP / "clients", APP / "cli.py"}
    users = [
        str(path.relative_to(APP))
        for path in APP.rglob("*.py")
        if not any(path == a or a in path.parents for a in allowed)
        and any(m == "httpx" or m.startswith("httpx.") for m in imports_of(path))
    ]

    assert users == []


def test_repositories_hold_the_queries():
    """Consultas e gravações (select/update/delete) ficam nos repositórios e em core/database.py."""
    allowed = {APP / "repositories", APP / "core" / "database.py", APP / "models"}
    names = {"select", "update", "delete"}
    found = []
    for path in APP.rglob("*.py"):
        if any(path == a or a in path.parents for a in allowed):
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and node.module == "sqlalchemy":
                found += [alias.name for alias in node.names if alias.name in names]
    assert found == []
