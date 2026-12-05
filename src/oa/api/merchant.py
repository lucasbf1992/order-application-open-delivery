from typing import Any

from fastapi import APIRouter, BackgroundTasks, Response
from fastapi.responses import JSONResponse

from oa import spec
from oa.api.deps import Authenticated, Ctx, OwnMerchant, Session
from oa.context import Context
from oa.models import Merchant
from oa.schemas import MerchantAPIInfo, MerchantUpdate
from oa.services import merchants

router = APIRouter(prefix="/v1", tags=["merchant"])


def _schedule_read(tasks: BackgroundTasks, context: Context, merchant: Merchant) -> None:
    if merchant.get_merchant_url:
        tasks.add_task(
            merchants.read_menu,
            context.sessions,
            context.client,
            merchant.id,
            context.settings.merchant_timeout,
        )


@router.put("/merchantOnboarding", status_code=204, response_model=None)
async def onboarding(
    info: MerchantAPIInfo,
    merchant: OwnMerchant,
    context: Ctx,
    session: Session,
    tasks: BackgroundTasks,
) -> Response:
    first = await merchants.onboard(session, merchant, info)
    _schedule_read(tasks, context, merchant)
    if first:
        return JSONResponse(merchants.api_info(merchant), status_code=201, background=tasks)
    return Response(status_code=204, background=tasks)


@router.get("/merchantStatus")
async def merchant_status(merchant: OwnMerchant, session: Session) -> dict[str, Any]:
    result = await merchants.status(session, merchant.id)
    spec.check("MerchantStatus", result)
    return result


@router.post("/menuUpdated", status_code=204)
@router.post("/merchantUpdate", status_code=204)
async def menu_updated(
    merchant: Authenticated,
    context: Ctx,
    session: Session,
    tasks: BackgroundTasks,
    update: MerchantUpdate | None = None,
) -> None:
    # A1: a spec usa os dois nomes para a rota.
    if await merchants.apply_update(session, merchant, update or MerchantUpdate()):
        _schedule_read(tasks, context, merchant)
