import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.orm.exc import StaleDataError
from starlette.exceptions import HTTPException

from app.core.spec import SpecViolation

logger = logging.getLogger("oa.errors")


class ApiError(Exception):
    """Erro de negócio, respondido no schema `Error` da spec."""

    status = 400

    def __init__(self, title: str, **extra: Any) -> None:
        super().__init__(title)
        self.title = title
        self.extra = extra


class BadRequest(ApiError):
    status = 400


class Unauthorized(ApiError):
    status = 401


class Forbidden(ApiError):
    status = 403


class NotFound(ApiError):
    status = 404


class InvalidTransition(ApiError):
    """422: o estado do pedido não permite a ação."""

    status = 422


def problem(status: int, title: str, **extra: Any) -> JSONResponse:
    return JSONResponse(
        {"title": title, "status": status, **extra},
        status_code=status,
        media_type="application/problem+json",
    )


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def api_error(_request: Request, error: ApiError) -> JSONResponse:
        return problem(error.status, error.title, **error.extra)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request: Request, error: RequestValidationError) -> JSONResponse:
        # Na spec, 422 é "estado não permite"; corpo ou parâmetro inválido é 400.
        details = "; ".join(
            f"{'.'.join(str(part) for part in item['loc'])}: {item['msg']}"
            for item in error.errors()
        )
        return problem(400, f"Requisição inválida: {details}")

    @app.exception_handler(HTTPException)
    async def http_error(_request: Request, error: HTTPException) -> JSONResponse:
        return problem(error.status_code, str(error.detail))

    @app.exception_handler(StaleDataError)
    async def concurrent_change(_request: Request, _error: StaleDataError) -> JSONResponse:
        return problem(422, "O pedido foi alterado por outra ação ao mesmo tempo")

    @app.exception_handler(SpecViolation)
    async def spec_violation(request: Request, error: SpecViolation) -> JSONResponse:
        logger.error("%s %s: %s", request.method, request.url.path, error)
        return problem(500, str(error))
