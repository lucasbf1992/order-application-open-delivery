import json
import uuid

import httpx
import pytest
import respx

from oa.config import Settings
from oa.main import create_app
from oa.services import order_factory, webhook

MERCHANT_ID = str(uuid.uuid4())
MENU_URL = "http://ss.test/v1/merchant"
WEBHOOK_URL = "http://ss.test/v1/newEvent"
CREDENTIALS = {"client_id": "hub", "client_secret": "segredo-do-hub"}


@pytest.fixture
def settings(tmp_path):
    return Settings(
        _env_file=None,
        db_path=str(tmp_path / "oa.sqlite"),
        merchant_api_key=None,
        webhook_url=None,
        **CREDENTIALS,
    )


@pytest.fixture
def menu():
    data = json.loads(order_factory.EXAMPLE_PATH.read_text(encoding="utf-8"))
    return data | {"id": MERCHANT_ID}


@pytest.fixture
def software_service(menu, monkeypatch):
    """Software Service falso."""
    monkeypatch.setattr(webhook, "RETRY_DELAYS", (0, 0, 0))
    with respx.mock(assert_all_called=False) as router:
        router.get(MENU_URL, name="menu").respond(200, json=menu)
        router.post(WEBHOOK_URL, name="webhook").respond(204)
        yield router


@pytest.fixture
async def app(settings, software_service):
    application = create_app(settings)
    async with application.router.lifespan_context(application):
        yield application


@pytest.fixture
async def client(app):
    transport = httpx.ASGITransport(app=app, client=("127.0.0.1", 5000))
    async with httpx.AsyncClient(transport=transport, base_url="http://oa.test") as http:
        yield http


async def token(client):
    """Cabeçalho Authorization obtido com a credencial do hub."""
    form = CREDENTIALS | {"grant_type": "client_credentials"}
    response = await client.post("/oauth/token", data=form)
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


async def register(client, merchant_id=MERCHANT_ID, **extra):
    """Cria a loja e devolve (dados da loja, cabeçalho Authorization)."""
    created = await client.post("/sim/merchants", json={"merchantId": merchant_id, **extra})
    assert created.status_code == 201, created.text
    return created.json(), await token(client)


@pytest.fixture
async def merchant(client):
    return await register(client)


@pytest.fixture
def auth(merchant):
    return merchant[1]


async def new_order(client, **body):
    response = await client.post("/sim/pedidos", json={"type": "DELIVERY", **body})
    assert response.status_code == 201, response.text
    return response.json()["orders"][0]["id"]
