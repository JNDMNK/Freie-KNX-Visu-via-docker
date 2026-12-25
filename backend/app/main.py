import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator

from fastapi import APIRouter, FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.orm import Session as DbSession

from . import remote_access, update_check
from .api import (
    access,
    activity,
    admin,
    auth,
    backup,
    guide,
    history,
    home,
    home_assistant,
    knx,
    knx_import,
    live,
    modbus,
    mqtt,
    panels,
    plans,
    rooms,
    schedules,
    two_factor,
    users,
    views,
)
from .config import Settings, load_settings
from .db import make_engine, migrate
from .deps import DbDep
from .driver_setup import start_enabled
from .history import Recorder
from .live import LiveHub
from .middleware import guard
from .panel import pages
from .panel.routes import PANEL_DIR
from .panel.routes import router as panel_router
from .schedules import Scheduler
from .secret_box import load_secret_box
from .security import LoginLimiter

log = logging.getLogger(__name__)
health_router = APIRouter()


@health_router.get("/health")
def health(db: DbDep) -> dict[str, str]:
    db.execute(text("SELECT 1"))
    return {"status": "ok"}


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    engine = make_engine(settings.database_path)
    hub = LiveHub()

    @contextlib.asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        kept = migrate(settings, engine)
        if kept:
            log.info("Database migrated, backup kept as %s", kept.name)
        with DbSession(engine) as db:
            remote_access.apply(app, remote_access.read(db))
        await start_enabled(engine, hub, app.state.secret_box)
        recorder = Recorder(engine, hub)
        tasks = [
            asyncio.create_task(Scheduler(engine, hub).run_forever()),
            asyncio.create_task(recorder.run_forever()),
        ]
        if settings.update_check_loop:
            tasks.append(asyncio.create_task(update_check.run_forever(engine)))
        yield
        for task in tasks:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        recorder.save()
        await hub.stop()
        engine.dispose()

    app = FastAPI(
        title="KNX-Visu",
        version=settings.version,
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.settings = settings
    app.state.fixed_proxies = settings.trusted_proxies
    app.state.seen_proxies = remote_access.SeenProxies()
    app.state.probes = remote_access.Probes()
    app.state.engine = engine
    app.state.live = hub
    app.state.secret_box = load_secret_box(settings)
    app.state.driver_lock = asyncio.Lock()
    app.state.import_lock = asyncio.Lock()
    app.state.pending_import = None
    app.state.login_limiter = LoginLimiter(max_failures=5)
    app.state.login_ip_limiter = LoginLimiter(max_failures=30)
    app.middleware("http")(guard)

    for router in (
        health_router,
        auth.router,
        admin.router,
        knx.router,
        knx_import.router,
        mqtt.router,
        home_assistant.router,
        modbus.router,
        live.router,
        home.router,
        history.router,
        rooms.router,
        schedules.router,
        plans.router,
        users.router,
        views.router,
        panels.router,
        access.router,
        two_factor.router,
        activity.router,
        backup.router,
        guide.router,
    ):
        app.include_router(router, prefix="/api")
    app.include_router(panel_router, prefix="/panel")
    app.include_router(pages.router, prefix="/panel")
    app.mount("/panel/static", StaticFiles(directory=PANEL_DIR / "static"))
    app.mount("/assets", StaticFiles(directory=settings.static_dir / "assets", check_dir=False))

    @app.get("/{path:path}", include_in_schema=False)
    def frontend(path: str) -> FileResponse:
        if path.split("/", 1)[0] in {"api", "panel", "assets"}:
            raise HTTPException(404, "not_found")
        root = settings.static_dir.resolve()
        file = (root / path).resolve()
        if path and file.is_relative_to(root) and file.is_file():
            return FileResponse(file)
        if not (root / "index.html").is_file():
            raise HTTPException(503, "frontend_not_built")
        return FileResponse(root / "index.html", headers={"Cache-Control": "no-cache"})

    return app
