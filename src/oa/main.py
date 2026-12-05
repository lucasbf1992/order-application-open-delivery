import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request, Response
from sqlalchemy.ext.asyncio import async_sessionmaker

from oa import db
from oa.api import auth, events, merchant, orders
from oa.api.network import require_local_host
from oa.config import Settings
from oa.context import Context
from oa.errors import register_error_handlers
from oa.services import auto, tokens
from oa.services.webhook import WebhookSender
from oa.sim import routes as sim

logger = logging.getLogger("oa")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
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
        app_id = await db.load_app_id(sessions)
        token_key = await tokens.load_key(sessions, settings)
        async with httpx.AsyncClient() as client:
            webhooks = WebhookSender(sessions, client, settings, app_id)
            context = Context(settings, sessions, client, webhooks, app_id, token_key)
            app.state.context = context
            stop = asyncio.Event()
            worker = asyncio.create_task(auto.run(context, stop)) if settings.auto_avanco else None
            try:
                yield
            finally:
                stop.set()
                if worker:
                    await worker
                await webhooks.close()
        await engine.dispose()

    app = FastAPI(title="Ordering Application – Open Delivery 1.7.1", lifespan=lifespan)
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
