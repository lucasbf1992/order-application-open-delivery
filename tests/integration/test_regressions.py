"""Achados da revisão e do QA."""

import asyncio

import httpx
import pytest
from app import cli
from app.services import webhook_service
from app.services.order_service import OrderService
from sqlalchemy.orm.exc import StaleDataError

from conftest import MENU_URL, WEBHOOK_URL, advancer, new_order, register, settings_of

CONFIRM = {"createdAt": "2026-01-01T10:00:00Z", "orderExternalCode": "A1", "preparationTime": 15}


async def create(client, **body):
    response = await client.post("/sim/pedidos", json=body)
    assert response.status_code == 201, response.text
    return response.json()


@pytest.mark.parametrize("extra", [{}, {"getMerchantURL": MENU_URL}])
async def test_simultaneous_orders_get_unique_display_ids(client, extra):
    await register(client, **extra)

    results = await asyncio.gather(*(create(client, type="DELIVERY") for _ in range(60)))

    assert len({result["orders"][0]["displayId"] for result in results}) == 60


async def test_batch_reads_the_menu_only_once_when_software_service_is_down(
    client, software_service
):
    software_service["menu"].mock(side_effect=httpx.ConnectTimeout("fora do ar"))
    await register(client, getMerchantURL=MENU_URL)

    result = await create(client, quantity=20)

    assert len(result["orders"]) == 20
    assert software_service["menu"].call_count == 1


@pytest.mark.parametrize("ttl", [10**15, 10**30, -1])
async def test_absurd_ttl_does_not_break_orders(client, software_service, menu, ttl):
    software_service["menu"].respond(200, json=menu | {"TTL": ttl})
    await register(client, getMerchantURL=MENU_URL)

    for _ in range(2):
        await create(client, type="DELIVERY")


async def test_merchant_id_with_accent_is_refused(client):
    response = await client.post("/sim/merchants", json={"merchantId": "loja-ção" + "x" * 36})

    assert response.status_code == 400
    assert "ASCII" in response.json()["title"]


async def test_api_key_with_accent_is_reported_as_failed_read(client):
    await register(client, getMerchantURL=MENU_URL, apiKey="chave-ção")

    result = (await client.post("/sim/cardapio", json={})).json()

    assert result["status"] == "FAIL"


async def test_software_service_bodies_show_up_in_status(client, auth):
    order_id = await new_order(client)
    tracking = {"deliveryTrackingInfo": {"trackingURL": "http://ss.test/t"}}
    await client.post(f"/v1/orders/{order_id}/confirm", headers=auth, json=CONFIRM)
    await client.post(f"/v1/orders/{order_id}/dispatch", headers=auth, json=tracking)

    status = (await client.get("/sim/status", params={"order": order_id})).json()

    confirm, dispatch = status["received"]
    assert confirm["body"]["orderExternalCode"] == "A1"
    assert confirm["body"]["preparationTime"] == 15
    assert dispatch["body"] == tracking
    assert "A1" in cli.render(status)


async def test_indoor_order_from_created_to_concluded(client, auth):
    order_id = await new_order(client, type="INDOOR")

    for step in ("confirm", "readyForPickup"):
        response = await client.post(f"/v1/orders/{order_id}/{step}", headers=auth)
        assert response.status_code == 202, step
    done = await client.post("/sim/acoes/concluir", json={"order": order_id})

    assert done.json()["order"]["status"] == "CONCLUDED"


async def test_simultaneous_actions_on_the_same_order(client, auth):
    order_id = await new_order(client)
    url = f"/v1/orders/{order_id}/confirm"

    responses = await asyncio.gather(*(client.post(url, headers=auth) for _ in range(5)))

    assert sorted(r.status_code for r in responses) == [202, 422, 422, 422, 422]
    events = (await client.get("/v1/events:polling", headers=auth)).json()
    assert [e["eventType"] for e in events] == ["CREATED", "CONFIRMED"]


async def test_auto_loop_advances_and_stops(app, client, auth):
    order_id = await new_order(client)
    for step in ("confirm", "dispatch", "delivered"):
        await client.post(f"/v1/orders/{order_id}/{step}", headers=auth)
    settings_of(app).auto_intervalo = 0.01
    stop = asyncio.Event()
    worker = asyncio.create_task(advancer(app).run(stop))

    async with asyncio.timeout(5):
        while (await client.get(f"/v1/orders/{order_id}", headers=auth)).json()[
            "lastEvent"
        ] != "CONCLUDED":
            await asyncio.sleep(0.01)
        stop.set()
        await worker


@pytest.mark.parametrize("failure", ["conflict", "unexpected"])
async def test_auto_loop_survives_failures(app, client, auth, monkeypatch, failure):
    order_id = await new_order(client)
    for step in ("confirm", "dispatch", "delivered"):
        await client.post(f"/v1/orders/{order_id}/{step}", headers=auth)
    calls = []
    stop = asyncio.Event()

    async def failing(*_args, **_kwargs):
        calls.append(1)
        if len(calls) == 2:
            stop.set()
        raise StaleDataError() if failure == "conflict" else RuntimeError("falhou")

    monkeypatch.setattr(OrderService, "act", failing)
    settings_of(app).auto_intervalo = 0.01

    async with asyncio.timeout(5):
        await advancer(app).run(stop)

    assert len(calls) >= 2


async def test_webhook_waits_between_attempts(app, client, software_service, monkeypatch):
    monkeypatch.setattr(webhook_service, "RETRY_DELAYS", (0.05, 0.1))
    software_service["webhook"].mock(
        side_effect=[httpx.ConnectError("x"), httpx.Response(500), httpx.Response(204)]
    )
    settings_of(app).webhook_url = WEBHOOK_URL
    await register(client)
    loop = asyncio.get_running_loop()
    started = loop.time()

    await new_order(client)
    await app.state.webhooks.drain()

    assert software_service["webhook"].call_count == 3
    assert loop.time() - started >= 0.15


async def test_shutdown_with_pending_webhook(app, client, software_service, monkeypatch):
    monkeypatch.setattr(webhook_service, "RETRY_DELAYS", (60,))
    software_service["webhook"].respond(500)
    settings_of(app).webhook_url = WEBHOOK_URL
    await register(client)
    await new_order(client)

    async with asyncio.timeout(5):
        await app.state.webhooks.close(grace=0.2)
