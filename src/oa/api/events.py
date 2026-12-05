import logging
from typing import Annotated, get_args

from fastapi import APIRouter, Header, Query, Response
from fastapi.responses import JSONResponse
from pydantic import Field

from oa.api.deps import RequiresToken, Session
from oa.errors import BadRequest
from oa.schemas import AckEvent, EventType
from oa.services import events

router = APIRouter(prefix="/v1/events", tags=["events"], dependencies=[RequiresToken])
logger = logging.getLogger("oa.events")


def _split(values: list[str] | None) -> set[str]:
    """Aceita o parâmetro repetido ou separado por vírgulas."""
    return {part.strip() for value in values or [] for part in value.split(",") if part.strip()}


@router.get(":polling", response_model=None)
async def polling(
    session: Session,
    eventType: Annotated[list[str] | None, Query()] = None,
    x_polling_merchants: Annotated[list[str] | None, Header()] = None,
) -> Response:
    types = _split(eventType)
    if (eventType is not None and not types) or types - set(get_args(EventType)):
        raise BadRequest("eventType inválido")
    wanted = _split(x_polling_merchants)
    if x_polling_merchants is not None and not wanted:
        raise BadRequest("x-polling-merchants não pode ser vazio")
    # D1: sem o cabeçalho, devolve os eventos de todas as lojas.
    found = await events.poll(session, wanted, types)
    return JSONResponse(found) if found else Response(status_code=204)


@router.post("/acknowledgment", status_code=202)
async def acknowledgment(
    acks: Annotated[list[AckEvent], Field(max_length=100)],
    session: Session,
) -> Response:
    if ignored := await events.acknowledge(session, acks):
        logger.warning("ack ignorou %s evento(s) desconhecido(s)", ignored)
    return Response(status_code=202)
