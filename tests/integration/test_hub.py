"""H12: um consumidor (hub) com uma credencial e um webhook para todas as lojas."""

import asyncio
import contextlib
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import time
import uuid

import httpx
import pytest
from app.api import network
from app.core import database as db
from app.core import security, spec
from app.core.config import Settings
from app.core.errors import Forbidden
from app.main import create_app
from app.services.merchant_service import MerchantService
from fastapi import Request

from conftest import (
    CREDENTIALS,
    MENU_URL,
    MERCHANT_ID,
    WEBHOOK_URL,
    new_order,
    register,
    settings_of,
    token,
)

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
        async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as http:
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

    assert sorted(r.status_code for r in results) == [201, 204, 204, 204, 204]
    assert again.status_code == 204
    assert "ordersWebhookURL" not in results[0].text
    assert [m["merchantId"] for m in status["merchants"]] == [MERCHANT_ID]
    assert read.json()["status"] == "SUCCESS"
    assert await new_order(client)


async def test_onboarding_that_loses_the_race_reuses_the_store(app, client, monkeypatch):
    await register(client)
    async with app.state.sessions() as session:
        real_get, calls = session.get, []

        async def stale_get(*args):
            calls.append(args)
            return None if len(calls) == 1 else await real_get(*args)

        monkeypatch.setattr(session, "get", stale_get)

        assert (await MerchantService(session).get_or_create(MERCHANT_ID)).id == MERCHANT_ID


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


async def set_status(client, auth, merchant_id, status):
    url = f"/v1/menuUpdated?merchantId={merchant_id}"
    response = await client.post(url, headers=auth, json={"merchantStatus": status})
    assert response.status_code == 204, response.text


@pytest.mark.parametrize("quantity", [1, 3])
async def test_draw_only_picks_open_stores(client, stores, quantity):
    auth, _, _ = stores
    await set_status(client, auth, OTHER_ID, "UNAVAILABLE")

    results = [await client.post("/sim/pedidos", json={"quantity": quantity}) for _ in range(30)]

    assert {r.status_code for r in results} == {201}
    assert {r.json()["merchant"]["merchantId"] for r in results} == {MERCHANT_ID}

    await set_status(client, auth, OTHER_ID, "AVAILABLE")
    drawn = set()
    for _ in range(30):
        drawn.add((await client.post("/sim/pedidos", json={})).json()["merchant"]["merchantId"])
    assert drawn == {MERCHANT_ID, OTHER_ID}


async def test_draw_with_every_store_closed_explains(client, stores):
    auth, _, _ = stores
    for merchant_id in (MERCHANT_ID, OTHER_ID):
        await set_status(client, auth, merchant_id, "UNAVAILABLE")

    response = await client.post("/sim/pedidos", json={"quantity": 5})

    assert response.status_code == 400
    assert "Todas as lojas estão fechadas" in response.json()["title"]


async def test_closed_store_asked_by_id_is_named(client, stores):
    auth, _, _ = stores
    await set_status(client, auth, OTHER_ID, "UNAVAILABLE")

    response = await client.post("/sim/pedidos", json={"merchantId": OTHER_ID})

    assert response.status_code == 400
    assert OTHER_ID in response.json()["title"]
    assert "fechada" in response.json()["title"]


async def test_draw_skips_a_store_closed_by_the_menu_reread(client, software_service, menu):
    """A loja consta como aberta, mas o cardápio vencido, relido na hora, diz que fechou."""
    software_service["menu"].respond(200, json=menu | {"TTL": 0})
    auth, _ = await token(client), await register(client, OTHER_ID)
    await onboard(client, auth, MERCHANT_ID)
    software_service["menu"].respond(200, json=menu | {"TTL": 0, "status": "UNAVAILABLE"})
    await set_status(client, auth, MERCHANT_ID, "AVAILABLE")

    results = [await client.post("/sim/pedidos", json={}) for _ in range(20)]

    assert {r.status_code for r in results} == {201}
    assert {r.json()["merchant"]["merchantId"] for r in results} == {OTHER_ID}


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
    settings_of(app).webhook_url = WEBHOOK_URL
    auth = await token(client)
    ignored = software_service.post("http://ss.test/ignorado").respond(204)
    await onboard(client, auth, MERCHANT_ID)
    await onboard(client, auth, OTHER_ID, {"ordersWebhookURL": "http://ss.test/ignorado"})

    await new_order(client, merchantId=MERCHANT_ID)
    await new_order(client, merchantId=OTHER_ID)
    await app.state.webhooks.drain()

    requests = [call.request for call in software_service["webhook"].calls]
    assert sorted(r.headers["X-App-MerchantId"] for r in requests) == sorted(
        [MERCHANT_ID, OTHER_ID]
    )
    for request in requests:
        expected = security.sign(CREDENTIALS["client_secret"], request.content)
        assert request.headers["X-App-Signature"] == expected
        assert spec.errors("Event", json.loads(request.content)) == []
    assert ignored.call_count == 0


async def test_without_webhook_url_there_is_only_polling(app, client, software_service):
    _, auth = await register(client)

    await new_order(client)
    await app.state.webhooks.drain()

    assert software_service["webhook"].call_count == 0
    assert len(await poll(client, auth)) == 1


@contextlib.asynccontextmanager
async def running(tmp_path, **values):
    """API com banco próprio; devolve uma fábrica de clientes por IP de origem."""
    app = create_app(Settings(_env_file=None, db_path=str(tmp_path / "rede.sqlite"), **values))
    async with app.router.lifespan_context(app):

        def from_ip(host):
            transport = httpx.ASGITransport(app=app, client=(host, 5000) if host else None)
            return httpx.AsyncClient(transport=transport, base_url="http://localhost:8100")

        yield from_ip


def form(settings_secret, client_id="hub-local"):
    return {
        "client_id": client_id,
        "client_secret": settings_secret,
        "grant_type": "client_credentials",
    }


SPOOF = {"X-Forwarded-For": "127.0.0.1", "Forwarded": "for=127.0.0.1", "Host": "localhost"}


@pytest.mark.parametrize("client_id", ["hub-local", "meu-id"])
async def test_default_secret_is_refused_from_the_network(clean_env, tmp_path, caplog, client_id):
    async with (
        running(tmp_path, client_id=client_id) as from_ip,
        from_ip("127.0.0.1") as local,
        from_ip("192.168.0.9") as remote,
    ):
        data = form("hub-local-secret", client_id)
        issued = await local.post("/oauth/token", data=data)
        stolen = {"Authorization": f"Bearer {issued.json()['access_token']}"} | SPOOF
        refused = [
            await remote.post("/oauth/token", data=data, headers=SPOOF),
            await remote.get("/v1/events:polling", headers=stolen),
            await onboard(remote, stolen, MERCHANT_ID),
            await remote.get(f"/v1/merchantStatus?merchantId={MERCHANT_ID}", headers=stolen),
            await remote.post("/v1/menuUpdated", headers=stolen),
            await remote.get(f"/v1/orders/{MERCHANT_ID}", headers=stolen),
            await remote.post(f"/v1/orders/{MERCHANT_ID}/confirm", headers=stolen),
            await remote.post("/v1/events/acknowledgment", headers=stolen, json=[]),
        ]
        stores = (await local.get("/sim/status")).json()["merchants"]

    assert issued.status_code == 200
    assert [r.status_code for r in refused] == [403] * len(refused)
    assert "OA_CLIENT_SECRET" in refused[0].json()["title"]
    assert spec.errors("Error", refused[0].json()) == []
    assert stores == []
    assert "192.168.0.9" in caplog.text
    assert "hub-local-secret" not in caplog.text


@pytest.mark.parametrize("host", ["127.0.0.1", "127.0.1.1", "::1"])
async def test_default_secret_works_on_the_same_machine(clean_env, tmp_path, host):
    async with running(tmp_path) as from_ip, from_ip(host) as http:
        issued = await http.post("/oauth/token", data=form("hub-local-secret"))
        auth = {"Authorization": f"Bearer {issued.json()['access_token']}"}

        assert (await onboard(http, auth, MERCHANT_ID, {})).status_code == 201


async def test_own_secret_allows_the_network(clean_env, tmp_path, caplog):
    async with (
        running(tmp_path, client_secret="segredo-privado") as from_ip,
        from_ip("192.168.0.9") as remote,
    ):
        remote.headers["Host"] = "oa.minha-rede:8100"  # com segredo próprio, qualquer Host
        issued = await remote.post("/oauth/token", data=form("segredo-privado"))
        auth = {"Authorization": f"Bearer {issued.json()['access_token']}"}

        assert (await onboard(remote, auth, MERCHANT_ID, {})).status_code == 201
        assert (await remote.get("/sim/status")).status_code == 403

    assert "segredo-privado" not in caplog.text


@pytest.mark.parametrize(
    "host",
    ["localhost", "LocalHost:8100", "127.0.0.1", "127.0.0.1:8100", "[::1]", "[::1]:8100"],
)
async def test_default_secret_accepts_local_host_names(clean_env, tmp_path, host):
    async with running(tmp_path) as from_ip, from_ip("127.0.0.1") as http:
        http.headers["Host"] = host
        issued = await http.post("/oauth/token", data=form("hub-local-secret"))
        auth = {"Authorization": f"Bearer {issued.json()['access_token']}"}

        assert (await onboard(http, auth, MERCHANT_ID, {})).status_code == 201
        assert (await http.get("/sim/status")).status_code == 200


@pytest.mark.parametrize(
    "host",
    [
        "evil.example:8100",
        "localhost.evil.example",
        "127.0.0.1.evil.example",
        "evil.localhost",
        "localhost@evil.example",
        "192.168.0.9:8100",
        "[::2]:8100",
        "::1",
        "[::1].evil.example",
        "localhost:porta",
        "",
    ],
)
async def test_default_secret_refuses_other_host_names(clean_env, tmp_path, caplog, host):
    caplog.set_level("INFO", logger="oa")
    async with running(tmp_path) as from_ip, from_ip("127.0.0.1") as http:
        headers = {"Host": host}
        refused = [
            await http.post("/oauth/token", data=form("hub-local-secret"), headers=headers),
            await http.get("/v1/events:polling", headers=headers),
            await http.get("/sim/status", headers=headers),
            await http.post("/sim/merchants", json={"merchantId": MERCHANT_ID}, headers=headers),
            await http.post("/sim/pedidos", json={}, headers=headers),
            await http.get("/health", headers=headers),
            await http.get("/docs", headers=headers),
        ]
        stores = (await http.get("/sim/status")).json()["merchants"]

    assert [r.status_code for r in refused] == [403] * len(refused)
    assert "localhost, 127.0.0.1 ou [::1]" in refused[0].json()["title"]
    assert "OA_CLIENT_SECRET" in refused[0].json()["title"]
    assert spec.errors("Error", refused[0].json()) == []
    assert stores == []
    assert "recusado em /oauth/token" in caplog.text
    assert "POST /oauth/token merchant=- -> 403" in caplog.text
    assert "hub-local-secret" not in caplog.text


async def test_default_secret_refuses_a_request_without_host(clean_env, tmp_path):
    async with running(tmp_path) as from_ip, from_ip("127.0.0.1") as http:
        request = http.build_request("GET", "/health")
        del request.headers["Host"]

        assert (await http.send(request)).status_code == 403


@pytest.mark.parametrize("origin", [None, "nao-e-ip"])
async def test_default_secret_refuses_unknown_origin(clean_env, tmp_path, origin):
    async with running(tmp_path) as from_ip, from_ip(origin) as http:
        issued = await http.post("/oauth/token", data=form("hub-local-secret"))
        simulator = await http.get("/sim/status")

    assert (issued.status_code, simulator.status_code) == (403, 403)


def test_connection_without_origin_is_not_local(caplog):
    request = Request({"type": "http", "path": "/x", "headers": [], "client": None})

    with pytest.raises(Forbidden, match="motivo"):
        network.require_local(request, "motivo")

    assert "desconhecida" in caplog.text


@contextlib.asynccontextmanager
async def restarted(tmp_path, **values):
    """Sobe a API de novo no mesmo banco; devolve um cliente desta máquina."""
    async with running(tmp_path, **values) as from_ip, from_ip("127.0.0.1") as http:
        yield http


async def bearer(http, secret, client_id="hub-local"):
    issued = await http.post("/oauth/token", data=form(secret, client_id))
    return {"Authorization": f"Bearer {issued.json()['access_token']}"}


async def polling_status(http, headers):
    return (await http.get("/v1/events:polling", headers=headers)).status_code


OWN = {"client_id": "hub-local", "client_secret": "segredo-privado"}


@pytest.mark.parametrize(
    "changed",
    [OWN | {"client_secret": "outro-segredo"}, OWN | {"client_id": "outro-id"}],
)
async def test_changing_the_credential_revokes_tokens(clean_env, tmp_path, caplog, changed):
    async with restarted(tmp_path, **OWN) as http:
        old = await bearer(http, "segredo-privado")

    async with restarted(tmp_path, **changed) as http:
        new = await bearer(http, changed["client_secret"], changed["client_id"])
        assert [await polling_status(http, h) for h in (old, new)] == [401, 204]

    async with restarted(tmp_path, **OWN) as http:  # voltar atrás não revive o token
        assert [await polling_status(http, h) for h in (old, new)] == [401, 401]

    assert "A credencial mudou" in caplog.text
    assert "segredo-privado" not in caplog.text
    assert "outro-segredo" not in caplog.text


async def test_token_of_the_default_secret_is_useless_from_the_network(clean_env, tmp_path):
    async with restarted(tmp_path) as http:
        old = await bearer(http, "hub-local-secret")

    async with running(tmp_path, **OWN) as from_ip, from_ip("192.168.0.9") as remote:
        assert await polling_status(remote, old) == 401


@pytest.mark.parametrize("values", [{}, OWN])
async def test_restart_with_the_same_credential_keeps_tokens(clean_env, tmp_path, caplog, values):
    secret = values.get("client_secret", "hub-local-secret")
    async with restarted(tmp_path, **values) as http:
        issued = await bearer(http, secret)

    for _ in range(2):
        async with restarted(tmp_path, **values) as http:
            assert await polling_status(http, issued) == 204

    assert "A credencial mudou" not in caplog.text


async def test_database_has_no_secret_or_token_in_clear(clean_env, tmp_path):
    async with restarted(tmp_path, **OWN) as http:
        issued = await bearer(http, "segredo-privado")

    with contextlib.closing(sqlite3.connect(tmp_path / "rede.sqlite")) as connection:
        dump = "\n".join(connection.iterdump())
    assert "segredo-privado" not in dump
    assert b"segredo-privado".hex() not in dump
    assert issued["Authorization"].split()[1] not in dump


async def test_database_without_token_key_asks_for_a_new_token(clean_env, tmp_path):
    """Banco da versão anterior (mesmas tabelas, sem a chave): sobe sem make reset."""
    token_value = "token-da-versao-anterior"
    async with restarted(tmp_path, **OWN):
        pass
    with contextlib.closing(sqlite3.connect(tmp_path / "rede.sqlite")) as connection, connection:
        connection.execute("DELETE FROM app_config WHERE key = 'token_key'")
        connection.execute(
            "INSERT INTO tokens VALUES (?, ?)",
            (hashlib.sha256(token_value.encode()).hexdigest(), time.time() + 600),
        )

    db.check_schema(str(tmp_path / "rede.sqlite"))
    async with restarted(tmp_path, **OWN) as http:
        assert await polling_status(http, {"Authorization": f"Bearer {token_value}"}) == 401
        assert await polling_status(http, await bearer(http, "segredo-privado")) == 204


def old_database(path):
    """Tabelas com credencial por loja, como antes do modo hub."""
    with contextlib.closing(sqlite3.connect(path)) as connection, connection:
        connection.execute(
            "CREATE TABLE tokens (token_hash TEXT PRIMARY KEY, merchant_id TEXT, expires_at REAL)"
        )
        connection.execute("INSERT INTO tokens VALUES ('h', 'm', 1)")


def test_old_database_is_reported_and_kept(tmp_path):
    path = tmp_path / "antigo.sqlite"
    old_database(path)
    before = path.read_bytes()

    with pytest.raises(db.OutdatedDatabase, match="make reset"):
        db.check_schema(str(path))

    assert path.read_bytes() == before


async def test_api_does_not_start_with_an_old_database(settings, software_service):
    old_database(settings.db_path)
    app = create_app(settings)

    with pytest.raises(db.OutdatedDatabase):
        async with app.router.lifespan_context(app):
            pass


def test_start_command_exits_with_the_warning(clean_env, tmp_path):
    """O mesmo comando do make run, em processo próprio e fora da pasta do projeto (sem .env)."""
    path = tmp_path / "antigo.sqlite"
    old_database(path)
    before = path.read_bytes()
    clean_env.setenv("OA_DB_PATH", str(path))
    clean_env.setenv("OA_PORT", "0")  # se a API subisse por engano, não usaria a porta padrão

    result = subprocess.run(
        [sys.executable, "-m", "app"], cwd=tmp_path, capture_output=True, text=True, timeout=30
    )

    assert result.returncode == 1
    assert result.stderr.startswith("Erro: ")
    assert "make reset" in result.stderr
    assert "Traceback" not in result.stderr
    assert path.read_bytes() == before


@pytest.mark.parametrize("exists", [False, True])
async def test_missing_or_current_database_is_accepted(settings, software_service, exists):
    if exists:
        app = create_app(settings)
        async with app.router.lifespan_context(app):
            pass

    db.check_schema(settings.db_path)
