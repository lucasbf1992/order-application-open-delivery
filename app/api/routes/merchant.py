from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Query, Request, Response
from fastapi.responses import JSONResponse

from app.api.deps import KnownMerchant, MenusDep, MerchantsDep, RequiresToken
from app.api.presenters import api_info
from app.core import spec
from app.models import Merchant
from app.schemas.merchant import MerchantAPIInfo, MerchantUpdate

router = APIRouter(prefix="/v1", tags=["merchant"], dependencies=[RequiresToken])


def _schedule_read(tasks: BackgroundTasks, menus: MenusDep, merchant: Merchant) -> None:
    if merchant.get_merchant_url:
        tasks.add_task(menus.read, merchant.id)


@router.put("/merchantOnboarding", status_code=204, response_model=None)
async def onboarding(
    info: MerchantAPIInfo,
    merchantId: Annotated[str, Query()],
    request: Request,
    stores: MerchantsDep,
    menus: MenusDep,
    tasks: BackgroundTasks,
) -> Response:
    # A loja não precisa existir antes: o onboarding a cria (H12).
    merchant = await stores.get_or_create(merchantId)
    request.state.merchant_id = merchant.id
    first = await stores.onboard(merchant, info)
    _schedule_read(tasks, menus, merchant)
    if first:
        return JSONResponse(api_info(merchant), status_code=201, background=tasks)
    return Response(status_code=204, background=tasks)


@router.get("/merchantStatus")
async def merchant_status(merchant: KnownMerchant, stores: MerchantsDep) -> dict[str, Any]:
    result = await stores.status(merchant.id)
    spec.check("MerchantStatus", result)
    return result


@router.post("/menuUpdated", status_code=204)
@router.post("/merchantUpdate", status_code=204)
async def menu_updated(
    request: Request,
    stores: MerchantsDep,
    menus: MenusDep,
    tasks: BackgroundTasks,
    update: MerchantUpdate | None = None,
    merchantId: Annotated[str | None, Query()] = None,
) -> None:
    # A1: a spec usa os dois nomes para a rota. D2: a loja vem em ?merchantId=.
    merchant = await stores.find(merchantId, hint="?merchantId=")
    request.state.merchant_id = merchant.id
    if await stores.apply_update(merchant, update or MerchantUpdate()):
        _schedule_read(tasks, menus, merchant)
