"""H12: um consumidor (hub) com uma credencial e um webhook para todas as lojas."""

import asyncio
import json
import os
import uuid

import httpx
import pytest

from conftest import CREDENTIALS, MENU_URL, MERCHANT_ID, WEBHOOK_URL, new_order, register, token
from oa import spec
from oa.config import Settings
from oa.main import create_app
from oa.services import merchants, webhook

OTHER_ID = str(uuid.uuid4())
INFO = {"getMerchantURL": {"baseURL": MENU_URL}, "ordersWebhookURL": "http://ss.test/ignorado"}
CONFIRM = {"createdAt": "2026-01-01T10:00:00Z", "orderExternalCode": "A1"}
CANCEL = {"reason": "Item acabou", "code": "UNAVAILABLE_ITEM", "mode": "MANUAL"}


@pytest.fixture
async def stores(client):
    """Duas lojas, um pedido em cada, e o token único."""
    _, auth = await register(client)
    await register(client, OTHER_ID)
    first = await new_order(client, merchantId=MERCHANT_ID)
    second = await new_order(client, merchantId=OTHER_ID)
    return auth, first, second


async def poll(client, headers, query=""):
    response = await client.get(f"/v1/events:polling{query}", headers=headers)
    return response.json() if response.status_code == 200 else []


def orders_of(events):
    return [event["orderId"] for event in events]


async def onboard(client, auth, merchant_id, body=INFO):
    url = f"/v1/merchantOnboarding?merchantId={merchant_id}"
    return await client.put(url, headers=auth, json=body)


@pytest.fixture
def clean_env(monkeypatch):
    for name in list(os.environ):
        if name.startswith("OA_"):
            monkeypatch.delenv(name)
    return monkeypatch


def env_file(tmp_path, text):
    path = tmp_path / ".env"
    path.write_text(text, encoding="utf-8")
    return Settings(_env_file=path)


EMPTY = "".join(f"OA_{name.upper()}=\n" for name in Settings.model_fields)


@pytest.mark.parametrize("text", ["", EMPTY])
def test_absent_or_empty_variables_use_the_default(clean_env, tmp_path, text):
    settings = env_file(tmp_path, text)

    assert (settings.client_id, settings.client_secret) == ("hub-local", "hub-local-secret")
    assert (settings.port, settings.token_ttl, settings.webhook_enabled) == (8100, 3600, True)
    assert (settings.webhook_url, settings.merchant_api_key) == (None, None)


def test_defined_values_prevail(clean_env, tmp_path):
    settings = env_file(tmp_path, "OA_CLIENT_ID=meu\nOA_CLIENT_SECRET=meu-segredo\nOA_PORT=9000\n")

    assert (settings.client_id, settings.client_secret, settings.port) == (
        "meu",
        "meu-segredo",
        9000,
    )


def test_empty_environment_variable_does_not_hide_the_env_file(clean_env, tmp_path):
    clean_env.setenv("OA_CLIENT_ID", "")

    assert env_file(tmp_path, "OA_CLIENT_ID=do-arquivo\n").client_id == "do-arquivo"


@pytest.mark.parametrize(
    ("values", "warned"),
    [
        ({}, "OA_CLIENT_ID e OA_CLIENT_SECRET"),
        ({"client_id": "meu"}, "OA_CLIENT_SECRET"),
        ({"client_secret": "segredo-privado"}, "OA_CLIENT_ID"),
        ({"client_id": "meu", "client_secret": "segredo-privado"}, None),
    ],
)
def test_log_warns_about_default_credential(clean_env, caplog, values, warned):
    create_app(Settings(_env_file=None, **values))

    messages = [r.getMessage() for r in caplog.records if "padrão público" in r.getMessage()]
    assert [warned in m for m in messages] == ([True] if warned else [])
    assert "segredo-privado" not in caplog.text


async def test_api_starts_and_issues_token_with_the_default_credential(clean_env, tmp_path):
    app = create_app(Settings(_env_file=None, db_path=str(tmp_path / "padrao.sqlite")))
    form = {
        "client_id": "hub-local",
        "client_secret": "hub-local-secret",
        "grant_type": "client_credentials",
    }
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://oa.test") as http:
            assert (await http.post("/oauth/token", data=form)).status_code == 200


async def test_credential_survives_a_database_reset(settings, software_service, tmp_path):
    for name in ("antes.sqlite", "depois.sqlite"):
        settings.db_path = str(tmp_path / name)
        app = create_app(settings)
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://oa.test") as http:
                await token(http)


async def test_one_token_sees_events_and_orders_of_every_store(client, stores):
    auth, first, second = stores

    assert orders_of(await poll(client, auth)) == [first, second]
    for order_id in (first, second):
        assert (await client.get(f"/v1/orders/{order_id}", headers=auth)).status_code == 200


async def test_polling_header_filters_stores(client, stores):
    auth, first, second = stores

    only_other = await poll(client, auth | {"x-polling-merchants": OTHER_ID})
    both = await poll(client, auth | {"x-polling-merchants": f"{OTHER_ID},{MERCHANT_ID}"})
    unknown = await poll(client, auth | {"x-polling-merchants": "nenhuma"})

    assert (orders_of(only_other), orders_of(both), unknown) == ([second], [first, second], [])


async def test_event_type_auto_ack_respects_the_store_filter(client, stores):
    auth, first, _ = stores

    await poll(client, auth | {"x-polling-merchants": OTHER_ID}, "?eventType=CONFIRMED")

    assert orders_of(await poll(client, auth)) == [first]


async def test_ack_and_actions_work_for_any_store(client, stores):
    auth, first, second = stores
    events = await poll(client, auth)
    body = [
        {"id": e["eventId"], "orderId": e["orderId"], "eventType": e["eventType"]} for e in events
    ]

    assert (await poll(client, auth)) == events  # continua até o ack
    assert (await client.post("/v1/events/acknowledgment", headers=auth, json=body)).is_success
    assert await poll(client, auth) == []
    for order_id, action, payload in ((first, "confirm", CONFIRM), (second, "confirm", CONFIRM)):
        url = f"/v1/orders/{order_id}/{action}"
        assert (await client.post(url, headers=auth, json=payload)).status_code == 202
    url = f"/v1/orders/{second}/requestCancellation"
    assert (await client.post(url, headers=auth, json=CANCEL)).status_code == 202


async def test_onboarding_creates_the_store_once(client, software_service, menu):
    auth = await token(client)

    results = await asyncio.gather(*(onboard(client, auth, MERCHANT_ID) for _ in range(5)))
    again = await onboard(client, auth, MERCHANT_ID)
    status = (await client.get("/sim/status")).json()
    read = await client.get(f"/v1/merchantStatus?merchantId={MERCHANT_ID}", headers=auth)

    assert {r.status_code for r in results} <= {201, 204}
    assert again.status_code == 204
    assert "ordersWebhookURL" not in results[0].text
    assert [m["merchantId"] for m in status["merchants"]] == [MERCHANT_ID]
    assert read.json()["status"] == "SUCCESS"
    assert await new_order(client)


async def test_onboarding_that_loses_the_race_reuses_the_store(app, client, monkeypatch):
    await register(client)
    async with app.state.context.sessions() as session:
        real_get, calls = session.get, []

        async def stale_get(*args):
            calls.append(args)
            return None if len(calls) == 1 else await real_get(*args)

        monkeypatch.setattr(session, "get", stale_get)

        assert (await merchants.get_or_create(session, MERCHANT_ID)).id == MERCHANT_ID


@pytest.mark.parametrize("merchant_id", ["curto", "ç" * 40, "x" * 101])
async def test_onboarding_refuses_invalid_id(client, merchant_id):
    response = await onboard(client, await token(client), merchant_id)

    assert response.status_code == 400
    assert spec.errors("Error", response.json()) == []


async def test_status_of_unknown_store_is_404(client):
    auth = await token(client)

    response = await client.get(f"/v1/merchantStatus?merchantId={OTHER_ID}", headers=auth)

    assert response.status_code == 404


async def test_each_store_keeps_its_own_menu(client, software_service, menu):
    menu["basicInfo"]["name"] = "Loja com cardápio"
    software_service["menu"].respond(200, json=menu)
    auth, _ = await token(client), await register(client, OTHER_ID)
    await onboard(client, auth, MERCHANT_ID)

    with_menu = (await client.post("/sim/pedidos", json={"merchantId": MERCHANT_ID})).json()
    without = (await client.post("/sim/pedidos", json={"merchantId": OTHER_ID})).json()

    assert (with_menu["merchant"]["name"], with_menu["warnings"]) == ("Loja com cardápio", [])
    assert without["merchant"]["name"] != "Loja com cardápio"
    assert "exemplo" in without["warnings"][0]


async def test_order_store_is_drawn_and_shown(client, stores):
    seen = set()
    for _ in range(30):
        result = (await client.post("/sim/pedidos", json={"quantity": 2})).json()
        drawn = result["merchant"]["merchantId"]
        assert {order["merchantId"] for order in result["orders"]} == {drawn}
        seen.add(drawn)

    assert seen == {MERCHANT_ID, OTHER_ID}


async def test_orders_without_stores_or_with_unknown_store_explain(client):
    empty = await client.post("/sim/pedidos", json={})
    unknown = await client.post("/sim/pedidos", json={"merchantId": OTHER_ID})

    assert (empty.status_code, unknown.status_code) == (404, 404)
    assert "make merchant" in empty.json()["title"]
    assert OTHER_ID in unknown.json()["title"]


async def test_menu_updated_needs_the_store_when_there_are_several(client):
    _, auth = await register(client)
    closed = {"merchantStatus": "UNAVAILABLE"}
    alone = await client.post("/v1/menuUpdated", headers=auth, json=closed)
    await register(client, OTHER_ID)

    ambiguous = await client.post("/v1/menuUpdated", headers=auth, json=closed)
    chosen = await client.post(f"/v1/menuUpdated?merchantId={OTHER_ID}", headers=auth, json=closed)
    unknown = await client.post("/v1/menuUpdated?merchantId=nada", headers=auth, json=closed)

    codes = [r.status_code for r in (alone, ambiguous, chosen, unknown)]
    assert codes == [204, 400, 204, 404]
    assert "merchantId" in ambiguous.json()["title"]


async def test_single_webhook_receives_every_store(app, client, software_service):
    app.state.context.settings.webhook_url = WEBHOOK_URL
    auth = await token(client)
    ignored = software_service.post("http://ss.test/ignorado").respond(204)
    await onboard(client, auth, MERCHANT_ID)
    await onboard(client, auth, OTHER_ID, {"ordersWebhookURL": "http://ss.test/ignorado"})

    await new_order(client, merchantId=MERCHANT_ID)
    await new_order(client, merchantId=OTHER_ID)
    await app.state.context.webhooks.drain()

    requests = [call.request for call in software_service["webhook"].calls]
    assert sorted(r.headers["X-App-MerchantId"] for r in requests) == sorted(
        [MERCHANT_ID, OTHER_ID]
    )
    for request in requests:
        expected = webhook.sign(CREDENTIALS["client_secret"], request.content)
        assert request.headers["X-App-Signature"] == expected
        assert spec.errors("Event", json.loads(request.content)) == []
    assert ignored.call_count == 0


async def test_without_webhook_url_there_is_only_polling(app, client, software_service):
    _, auth = await register(client)

    await new_order(client)
    await app.state.context.webhooks.drain()

    assert software_service["webhook"].call_count == 0
    assert len(await poll(client, auth)) == 1
