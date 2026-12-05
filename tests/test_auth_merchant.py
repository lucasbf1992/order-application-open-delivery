import time
import uuid

import httpx
import pytest
from sqlalchemy import update

from conftest import MENU_URL, MERCHANT_ID, WEBHOOK_URL, new_order, register
from oa import spec
from oa.models import Token

ONBOARDING = f"/v1/merchantOnboarding?merchantId={MERCHANT_ID}"
STATUS = f"/v1/merchantStatus?merchantId={MERCHANT_ID}"
INFO = {"getMerchantURL": {"baseURL": MENU_URL, "apiKey": "k"}, "ordersWebhookURL": WEBHOOK_URL}


async def test_health(client):
    assert (await client.get("/health")).status_code == 200


async def test_app_id_survives_restart(settings, software_service):
    from oa.main import create_app

    ids = []
    for _ in range(2):
        app = create_app(settings)
        async with app.router.lifespan_context(app):
            ids.append(app.state.context.app_id)

    assert ids[0] == ids[1]


async def test_merchant_id_is_generated_when_missing(client):
    first = (await client.post("/sim/merchants", json={})).json()
    second = (await client.post("/sim/merchants", json={})).json()

    assert uuid.UUID(first["merchantId"])
    assert first["clientId"] != second["clientId"]
    assert first["clientSecret"] != second["clientSecret"]


async def test_simulator_refuses_remote_calls(app):
    transport = httpx.ASGITransport(app=app, client=("10.0.0.5", 5000))
    async with httpx.AsyncClient(transport=transport, base_url="http://oa.test") as remote:
        assert (await remote.post("/sim/merchants", json={})).status_code == 403


async def test_invalid_credentials_return_401(client, merchant):
    form = {"client_id": merchant[0]["clientId"], "client_secret": "x"}

    response = await client.post("/oauth/token", data=form | {"grant_type": "client_credentials"})

    assert response.status_code == 401
    assert spec.errors("Error", response.json()) == []


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer nada"}])
async def test_protected_route_requires_token(client, headers):
    assert (await client.get("/v1/events:polling", headers=headers)).status_code == 401


async def test_expired_token_is_rejected(app, client, auth):
    async with app.state.context.sessions() as session:
        await session.execute(update(Token).values(expires_at=time.time() - 1))
        await session.commit()

    assert (await client.get("/v1/events:polling", headers=auth)).status_code == 401


async def test_merchants_are_isolated(client, merchant):
    order_id = await new_order(client)
    _, other = await register(client, str(uuid.uuid4()))

    assert (await client.get(STATUS, headers=other)).status_code == 403
    assert (await client.put(ONBOARDING, headers=other, json=INFO)).status_code == 403
    assert (await client.get(f"/v1/orders/{order_id}", headers=other)).status_code == 404
    assert (await client.get("/v1/events:polling", headers=other)).status_code == 204


async def test_onboarding_reads_menu(client, auth, software_service):
    assert (await client.get(STATUS, headers=auth)).status_code == 404

    first = await client.put(ONBOARDING, headers=auth, json=INFO)
    second = await client.put(ONBOARDING, headers=auth, json=INFO)

    assert first.status_code == 201
    assert first.json()["orderingAppMerchantId"]
    assert second.status_code == 204
    assert software_service["menu"].calls.last.request.headers["X-API-KEY"] == "k"
    status = (await client.get(STATUS, headers=auth)).json()
    assert status["status"] == "SUCCESS"
    assert spec.errors("MerchantStatus", status) == []


@pytest.mark.parametrize(
    "answer",
    [
        httpx.Response(403),
        httpx.Response(404),
        httpx.Response(200, json={"id": MERCHANT_ID}),
        httpx.Response(200, text="oi"),
        httpx.ConnectTimeout("demorou"),
    ],
)
async def test_failed_read_is_reported_and_example_menu_is_used(
    client, auth, software_service, answer
):
    route = software_service["menu"]
    route.mock(side_effect=answer) if isinstance(answer, Exception) else route.mock(
        return_value=answer
    )

    await client.put(ONBOARDING, headers=auth, json=INFO)
    status = (await client.get(STATUS, headers=auth)).json()
    created = (await client.post("/sim/pedidos", json={"type": "DELIVERY"})).json()

    assert status["status"] == "FAIL"
    assert status["moreInfo"]
    assert "exemplo" in created["warnings"][0]


@pytest.mark.parametrize("path", ["/v1/menuUpdated", "/v1/merchantUpdate"])
async def test_menu_updated(client, auth, software_service, path):
    await client.put(ONBOARDING, headers=auth, json=INFO)
    calls = software_service["menu"].call_count

    closed = await client.post(path, headers=auth, json={"merchantStatus": "UNAVAILABLE"})
    refused = await client.post("/sim/pedidos", json={"type": "DELIVERY"})
    assert (closed.status_code, software_service["menu"].call_count) == (204, calls)
    assert refused.status_code == 400

    assert (await client.post(path, headers=auth)).status_code == 204
    partial = {"entityType": "ITEM", "updatedObjects": [{}]}
    assert (await client.post(path, headers=auth, json=partial)).status_code == 204
    assert software_service["menu"].call_count == calls + 2
    broken = await client.post(path, headers=auth, json={"entityType": "ITEM"})
    assert broken.status_code == 400
    assert spec.errors("Error", broken.json()) == []
