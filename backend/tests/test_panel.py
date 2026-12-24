import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from .conftest import PROXY_IP, MakeClient

REPORT = {"run_id": "abcdefgh12", "results": {"Browser": "Chromium 40", "WebSocket": "OK"}}


def test_page_and_files_load(client: TestClient) -> None:
    page = client.get("/panel/test")
    assert page.status_code == 200
    assert "Panel-Test" in page.text
    for name in ("test.js", "test.css", "test.png", "test.jpg", "test.svg"):
        assert client.get(f"/panel/static/{name}").status_code == 200


def test_socket_echoes(client: TestClient) -> None:
    with client.websocket_connect("/panel/test/ws") as socket:
        socket.send_text("hallo")
        assert socket.receive_text() == "hallo"


def test_report_reaches_admin_without_login(admin: TestClient, make_client: MakeClient) -> None:
    panel = make_client("192.168.1.77", csrf=False)
    panel.headers["User-Agent"] = "old panel"
    assert panel.post("/panel/test/report", json=REPORT).status_code == 204
    longer = {**REPORT, "results": {"Seite offen seit": "15 s"}}
    assert panel.post("/panel/test/report", json=longer).status_code == 204
    (row,) = admin.get("/api/admin/panel-tests").json()
    assert row["client_ip"] == "192.168.1.77"
    assert row["user_agent"] == "old panel"
    assert row["results"] == {"Seite offen seit": "15 s"}


def test_only_recent_reports_are_kept(admin: TestClient) -> None:
    for number in range(25):
        admin.post("/panel/test/report", json={"run_id": f"run-{number:04}", "results": {}})
    rows = admin.get("/api/admin/panel-tests").json()
    assert {row["run_id"] for row in rows} == {f"run-{n:04}" for n in range(5, 25)}


@pytest.mark.parametrize("ip", ["203.0.113.9", PROXY_IP])
def test_panel_is_closed_from_outside(make_client: MakeClient, ip: str) -> None:
    client = make_client(ip)
    if ip == PROXY_IP:
        client.headers["X-Forwarded-For"] = "192.168.1.20"
    assert client.get("/panel/test").status_code == 403
    assert client.get("/panel/test/ping").status_code == 403
    assert client.post("/panel/test/report", json=REPORT).status_code == 403
    with pytest.raises(WebSocketDisconnect), client.websocket_connect("/panel/test/ws"):
        pass
