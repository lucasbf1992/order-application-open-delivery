"""Ponta a ponta com um Software Service falso."""

import json

import pytest

from conftest import CREDENTIALS, MENU_URL, MERCHANT_ID, WEBHOOK_URL, new_order, register
from oa import spec
from oa.services import auto, webhook

CONFIRM = {"createdAt": "2026-01-01T10:00:00Z", "orderExternalCode": "A1"}
CANCEL = {"reason": "Item acabou", "code": "UNAVAILABLE_ITEM", "mode": "MANUAL"}
DENY = {"reason": "Já saiu", "code": "OUT_FOR_DELIVERY"}


async def action(client, auth, order_id, name, body=None):
    return await client.post(f"/v1/orders/{order_id}/{name}", headers=auth, json=body)


async def sim(client, name, order_id):
    return await client.post(f"/sim/acoes/{name}", json={"order": order_id})


async def poll(client, auth, **params):
    response = await client.get("/v1/events:polling", headers=auth, params=params)
    return response.json() if response.status_code == 200 else []


async def ack(client, auth, events):
    body = [
        {"id": e["eventId"], "orderId": e["orderId"], "eventType": e["eventType"]} for e in events
    ]
    return await client.post("/v1/events/acknowledgment", headers=auth, json=body)


async def types(client, auth):
    return [event["eventType"] for event in await poll(client, auth)]


@pytest.mark.parametrize(
    ("order_type", "steps"),
    [
        ("DELIVERY", ["readyForPickup", "dispatch", "delivered"]),
        ("TAKEOUT", ["preparing", "readyForPickup", "pickedUp"]),
    ],
)
async def test_order_from_created_to_concluded(client, auth, order_type, steps):
    order_id = await new_order(client, type=order_type)

    assert (await action(client, auth, order_id, "confirm", CONFIRM)).status_code == 202
    for step in steps:
        assert (await action(client, auth, order_id, step)).status_code == 202, step
    assert (await sim(client, "concluir", order_id)).status_code == 200

    events = await poll(client, auth)
    assert events[0]["eventType"] == "CREATED"
    assert events[-1]["eventType"] == "CONCLUDED"
    assert len(events) == len(steps) + 3
    for event in events:
        assert spec.errors("Event", event) == []
        assert event["orderURL"].endswith(f"/v1/orders/{order_id}")
    order = (await client.get(f"/v1/orders/{order_id}", headers=auth)).json()
    assert order["lastEvent"] == "CONCLUDED"
    assert spec.errors("Order", order) == []


@pytest.mark.parametrize("name", ["preparing", "confirm", "pickedUp"])
async def test_refused_action_changes_nothing(client, auth, name):
    order_id = await new_order(client)
    await action(client, auth, order_id, "confirm", CONFIRM)

    refused = await action(client, auth, order_id, name)

    assert refused.status_code == 422
    assert spec.errors("Error", refused.json()) == []
    assert await types(client, auth) == ["CREATED", "CONFIRMED"]


async def test_invalid_body_is_400(client, auth):
    order_id = await new_order(client)

    assert (await action(client, auth, order_id, "confirm", {"reason": 1})).status_code == 400
    assert (await action(client, auth, order_id, "requestCancellation", {})).status_code == 400
    assert (await action(client, auth, "nao-existe", "confirm")).status_code == 404


async def test_polling_keeps_event_until_ack(client, auth):
    await new_order(client)
    first = await poll(client, auth)

    assert await poll(client, auth) == first
    assert (await ack(client, auth, first)).status_code == 202
    assert (await ack(client, auth, first)).status_code == 202
    assert (await client.get("/v1/events:polling", headers=auth)).status_code == 204
    assert (await ack(client, auth, first * 101)).status_code == 400


async def test_polling_filters(client, auth):
    order_id = await new_order(client)
    await action(client, auth, order_id, "confirm")

    other = await client.get("/v1/events:polling", headers=auth | {"x-polling-merchants": "outro"})
    mine = await client.get(
        "/v1/events:polling", headers=auth | {"x-polling-merchants": f"{MERCHANT_ID},outro"}
    )
    invalid = await client.get("/v1/events:polling?eventType=NADA", headers=auth)
    assert (other.status_code, len(mine.json()), invalid.status_code) == (204, 2, 400)

    filtered = await poll(client, auth, eventType="CONFIRMED")
    assert [event["eventType"] for event in filtered] == ["CONFIRMED"]
    assert await types(client, auth) == ["CONFIRMED"]  # os demais receberam ack automático


@pytest.mark.parametrize(
    ("answer", "event"),
    [
        ("aceitar-cancelamento", "CANCELLED"),
        ("negar-cancelamento", "CANCELLATION_REQUEST_DENIED"),
    ],
)
async def test_cancellation_requested_by_software_service(client, auth, answer, event):
    order_id = await new_order(client)

    assert (await action(client, auth, order_id, "requestCancellation", CANCEL)).status_code == 202
    assert (await sim(client, answer, order_id)).status_code == 200
    again = await action(client, auth, order_id, "requestCancellation", CANCEL)

    events = await poll(client, auth)
    assert [e["eventType"] for e in events] == ["CREATED", "CANCELLATION_REQUESTED", event]
    assert events[-1]["metadata"]["code"] == "UNAVAILABLE_ITEM"
    assert all(spec.errors("Event", e) == [] for e in events)
    assert again.status_code == 422
    assert again.json()["cancellationStatus"] == event
    assert spec.errors("CancellationError", again.json()) == []


@pytest.mark.parametrize(
    ("name", "body", "event"),
    [("acceptCancellation", None, "CANCELLED"), ("denyCancellation", DENY, "CANCELLED_DENIED")],
)
async def test_cancellation_requested_by_app(client, auth, name, body, event):
    order_id = await new_order(client)
    assert (await action(client, auth, order_id, name, body)).status_code == 422

    await sim(client, "cancelar-handshake", order_id)
    assert (await action(client, auth, order_id, name, body)).status_code == 204

    events = await poll(client, auth)
    assert [e["eventType"] for e in events] == ["CREATED", "ORDER_CANCELLATION_REQUEST", event]
    assert events[-1]["metadata"]["code"] == "CONSUMER_CANCELLATION_REQUESTED"


async def test_direct_cancellation(client, auth):
    order_id = await new_order(client)

    assert (await sim(client, "cancelar-direto", order_id)).json()["event"] == "CANCELLED"
    assert (await action(client, auth, order_id, "confirm")).status_code == 422


async def test_webhook_is_signed_ordered_and_keeps_event_in_polling(app, client, software_service):
    app.state.context.settings.webhook_url = WEBHOOK_URL
    store, auth = await register(client)
    order_id = await new_order(client)
    await action(client, auth, order_id, "confirm")
    await app.state.context.webhooks.drain()

    calls = software_service["webhook"].calls
    assert [json.loads(c.request.content)["eventType"] for c in calls] == ["CREATED", "CONFIRMED"]
    request = calls[0].request
    expected = webhook.sign(CREDENTIALS["client_secret"], request.content)
    assert request.headers["X-App-Signature"] == expected
    assert request.headers["X-App-Id"] == store["X-App-Id"]
    assert request.headers["X-App-MerchantId"] == MERCHANT_ID
    assert await types(client, auth) == ["CREATED", "CONFIRMED"]


async def test_failed_webhook_is_recorded_and_event_stays(app, client, software_service):
    software_service["webhook"].respond(500)
    app.state.context.settings.webhook_url = WEBHOOK_URL
    _, auth = await register(client)
    order_id = await new_order(client)
    await app.state.context.webhooks.drain()

    history = (await client.get("/sim/status", params={"order": order_id})).json()

    assert [w["result"] for w in history["events"][0]["webhook"]] == [500, 500, 500]
    assert await types(client, auth) == ["CREATED"]


async def test_order_uses_menu_read_from_software_service(client, software_service, menu):
    menu["basicInfo"]["name"] = "Loja do SS"
    software_service["menu"].respond(200, json=menu)
    _, auth = await register(client, getMerchantURL=MENU_URL)

    created = (await client.post("/sim/pedidos", json={"quantity": 3})).json()

    assert created["warnings"] == []
    assert [o["displayId"] for o in created["orders"]] == ["0001", "0002", "0003"]
    order = (await client.get(f"/v1/orders/{created['orders'][0]['id']}", headers=auth)).json()
    assert order["merchant"]["name"] == "Loja do SS"
    assert (await client.get("/sim/status", params={"order": "0002"})).status_code == 200


async def test_auto_advance_only_runs_app_actions(app, client, auth):
    untouched = await new_order(client)
    delivered = await new_order(client)
    pending = await new_order(client)
    marketplace = await new_order(client, deliveredBy="MARKETPLACE")
    for order_id in (delivered, pending, marketplace):
        await action(client, auth, order_id, "confirm")
        await action(client, auth, order_id, "dispatch")
    for order_id in (delivered, pending):
        await action(client, auth, order_id, "delivered")
    await action(client, auth, pending, "requestCancellation", CANCEL)

    await auto.step(app.state.context)

    async def last(order_id):
        return (await client.get(f"/v1/orders/{order_id}", headers=auth)).json()["lastEvent"]

    assert await last(untouched) == "CREATED"
    assert await last(delivered) == "CONCLUDED"
    assert await last(marketplace) == "DELIVERED"
    assert await last(pending) == "CANCELLATION_REQUESTED"
