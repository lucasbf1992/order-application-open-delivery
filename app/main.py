import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.api.network import require_local_host
from app.api.routes import auth, events, merchant, orders
from app.api.routes import simulator as sim
from app.clients.http import create_http_client
from app.clients.webhook_client import WebhookClient
from app.core import database as db
from app.core.config import Settings, get_settings
from app.core.errors import register_error_handlers
from app.services.auth_service import load_token_key
from app.services.auto_advance import AutoAdvance
from app.services.startup import load_app_id
from app.services.webhook_service import WebhookService

logger = logging.getLogger("oa")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    # O log do httpx mostraria URLs completas de saída; os envios já são registrados.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    if names := settings.default_credentials():
        logger.warning("Usando o padrão público em %s", " e ".join(names))
    if settings.local_access_only:
        logger.warning(
            "A API só aceita chamadas desta máquina; defina OA_CLIENT_SECRET para liberar a rede"
        )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        db.check_schema(settings.db_path)
        engine = db.create_engine(settings.db_path)
        await db.init_db(engine)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        app.state.sessions = sessions
        app.state.app_id = await load_app_id(sessions)
        app.state.token_key = await load_token_key(sessions, settings)
        http = create_http_client()
        async with http:
            app.state.http = http
            app.state.webhooks = WebhookService(
                sessions, WebhookClient(http), settings, app.state.app_id
            )
            stop = asyncio.Event()
            advance = AutoAdvance(sessions, settings, app.state.app_id, app.state.webhooks)
            worker = asyncio.create_task(advance.run(stop)) if settings.auto_avanco else None
            try:
                yield
            finally:
                stop.set()
                if worker:
                    await worker
                await app.state.webhooks.close()
        await engine.dispose()

    app = FastAPI(title="Ordering Application – Open Delivery 1.7.1", lifespan=lifespan)
    # Mesmo objeto para todas as rotas: quem testa troca só este ponto.
    app.dependency_overrides[get_settings] = lambda: settings
    register_error_handlers(app)
    if settings.local_access_only:
        # Registrado antes do log, para que a recusa também apareça nele.
        app.middleware("http")(require_local_host)
    app.middleware("http")(log_request)
    for module in (auth, merchant, events, orders):
        app.include_router(module.router)
    if settings.sim_enabled:
        app.include_router(sim.router)

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


async def log_request(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    response = await call_next(request)
    merchant_id = getattr(request.state, "merchant_id", "-")
    logger.info(
        "%s %s merchant=%s -> %s",
        request.method,
        request.url.path,
        merchant_id,
        response.status_code,
    )
    return response
