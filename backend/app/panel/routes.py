"""Wall panel pages: plain HTML and ES5, reachable only from the local network."""

import secrets
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import delete, select

from ..deps import ClientDep, DbDep, SettingsDep, require_local
from ..models import PanelTestResult, utcnow
from ..network import identify_client

PANEL_DIR = Path(__file__).parent
KEPT_RESULTS = 20
MAX_WS_MESSAGE = 256

router = APIRouter()
templates = Jinja2Templates(directory=PANEL_DIR / "templates")

NO_STORE = {"Cache-Control": "no-store"}


class TestReport(BaseModel):
    run_id: str = Field(pattern=r"^[A-Za-z0-9_-]{8,32}$")
    results: dict[
        Annotated[str, StringConstraints(max_length=40)],
        Annotated[str, StringConstraints(max_length=300)],
    ] = Field(max_length=40)


@router.get("/test", dependencies=[Depends(require_local)])
def test_page(request: Request, settings: SettingsDep) -> HTMLResponse:
    return templates.TemplateResponse(
        request,
        "test.html",
        {"version": settings.version, "run_id": secrets.token_urlsafe(12)},
        headers=NO_STORE,
    )


@router.get("/test/ping", dependencies=[Depends(require_local)])
def test_ping() -> JSONResponse:
    return JSONResponse({"ok": True}, headers=NO_STORE)


@router.post("/test/report", status_code=204, dependencies=[Depends(require_local)])
def test_report(body: TestReport, request: Request, client: ClientDep, db: DbDep) -> None:
    row = db.scalar(select(PanelTestResult).where(PanelTestResult.run_id == body.run_id))
    if row is None:
        row = PanelTestResult(
            run_id=body.run_id,
            client_ip=client.ip[:64],
            user_agent=request.headers.get("user-agent", "")[:512],
        )
        db.add(row)
    row.results = dict(body.results)
    row.last_seen_at = utcnow()
    db.flush()
    keep = select(PanelTestResult.id).order_by(PanelTestResult.id.desc()).limit(KEPT_RESULTS)
    db.execute(delete(PanelTestResult).where(PanelTestResult.id.not_in(keep)))
    db.commit()


@router.websocket("/test/ws")
async def test_socket(socket: WebSocket) -> None:
    if not identify_client(socket, socket.app.state.settings).is_local:
        await socket.close(code=1008)
        return
    await socket.accept()
    try:
        while True:
            message = await socket.receive_text()
            await socket.send_text(message[:MAX_WS_MESSAGE])
    except WebSocketDisconnect:
        pass
