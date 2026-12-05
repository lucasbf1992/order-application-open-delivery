import logging
from typing import Annotated, get_args

from fastapi import APIRouter, Header, Query, Response
from fastapi.responses import JSONResponse
from pydantic import Field

from oa.api.deps import Authenticated, Session
from oa.errors import BadRequest
from oa.schemas import AckEvent, EventType
from oa.services import events

router = APIRouter(prefix="/v1/events", tags=["events"])
logger = logging.getLogger("oa.events")


def _split(values: list[str] | None) -> set[str]:
    """Aceita o parâmetro repetido ou separado por vírgulas."""
    return {part.strip() for value in values or [] for part in value.split(",") if part.strip()}


@router.get(":polling", response_model=None)
async def polling(
    merchant: Authenticated,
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
    # Só o merchant do token é considerado.
    if wanted and merchant.id not in wanted:
        return Response(status_code=204)
    found = await events.poll(session, merchant.id, types)
    return JSONResponse(found) if found else Response(status_code=204)


@router.post("/acknowledgment", status_code=202)
async def acknowledgment(
    acks: Annotated[list[AckEvent], Field(max_length=100)],
    merchant: Authenticated,
    session: Session,
) -> Response:
    if ignored := await events.acknowledge(session, merchant.id, acks):
        logger.warning("ack ignorou %s evento(s) desconhecido(s)", ignored)
    return Response(status_code=202)
