import subprocess
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.knx_import import guess_use
from app.knx_project import (
    IMPORTER,
    ImportFailed,
    ObjectFlags,
    ProjectAddress,
    _read_text_export,
    parse_dpt,
)
from app.models import Space

from .conftest import MakeClient

IMPORT = "/api/admin/knx/import"
POINTS = "/api/admin/knx/datapoints"


def sample(folder: Path, password: str = "", changed: bool = False) -> bytes:
    target = folder / "sample.knxproj"
    arguments = [str(target), password, *(["changed"] if changed else [])]
    command = [str(IMPORTER / ".venv/bin/python"), str(IMPORTER / "tests/sample.py"), *arguments]
    subprocess.run(command, check=True)  # noqa: S603
    return target.read_bytes()


def upload(client: TestClient, content: bytes, password: str = "") -> dict[str, Any]:
    headers = {"X-Project-Password": quote(password)} if password else {}
    response = client.post(f"{IMPORT}?file_name=Haus.knxproj", content=content, headers=headers)
    result: dict[str, Any] = response.json()
    return result | {"status": response.status_code}


def apply(client: TestClient, preview: dict[str, Any]) -> dict[str, Any]:
    response = client.post(f"{IMPORT}/apply", json={"token": preview["token"]})
    assert response.status_code == 200
    result: dict[str, Any] = response.json()
    return result


def names(items: list[dict[str, Any]]) -> list[str]:
    return [item["name"] for item in items]


def test_a_project_is_previewed_and_then_imported(
    admin: TestClient, app: FastAPI, tmp_path: Path
) -> None:
    preview = upload(admin, sample(tmp_path))
    assert preview["status"] == 200
    assert preview["project_name"] == "Musterhaus"
    assert names(preview["new"]) == ["Küche Licht", "Küche Licht Rückmeldung", "Temperatur"]
    assert names(preview["open"]) == ["Ohne Typ", "Szene"]
    assert preview["spaces"] == ["Haus", "Haus / EG", "Haus / EG / Küche"]
    assert preview["functions"] == 1
    assert admin.get(POINTS).json() == []  # only a preview

    status = apply(admin, preview)
    assert names(status["open"]) == ["Ohne Typ", "Szene"]
    points = [
        (p["address"], p["dpt"], p["readable"], p["writable"]) for p in admin.get(POINTS).json()
    ]
    assert points == [
        ("1/0/1", "1.001", False, True),
        ("1/4/1", "1.001", True, False),
        ("3/1/1", "9.001", True, False),
    ]
    with DbSession(app.state.engine) as db:
        kitchen = db.scalars(select(Space).where(Space.kind == "room")).one()
        assert kitchen.parent
        assert (kitchen.name, kitchen.parent.name) == ("Küche", "EG")

    # Each preview can be applied once.
    again = admin.post(f"{IMPORT}/apply", json={"token": preview["token"]})
    assert (again.status_code, again.json()["detail"]) == (409, "import_expired")


def test_importing_again_keeps_the_own_work(admin: TestClient, tmp_path: Path) -> None:
    apply(admin, upload(admin, sample(tmp_path)))
    light, status, temperature = admin.get(POINTS).json()
    admin.put(f"{POINTS}/{status['id']}", json={**status, "name": "Mein Name"})
    typed = {"name": "Ohne Typ", "address": "3/1/2", "dpt": "5.001"}
    admin.post(POINTS, json={**typed, "readable": True, "writable": False})

    device = {"kind": "temperature", "name": "Thermometer", "slots": {"value": temperature["id"]}}
    assert admin.post("/api/admin/devices", json=[device]).status_code == 201

    same = upload(admin, sample(tmp_path))
    assert (same["new"], same["changed"], same["missing"]) == ([], [], [])

    preview = upload(admin, sample(tmp_path, changed=True))
    assert preview["changed"] == [
        {"subject": "1/0/1", "field": "name", "old": "Küche Licht", "new": "Küche Licht neu"}
    ]
    assert names(preview["new"]) == ["Flur Licht"]
    assert names(preview["missing"]) == ["Temperatur"]
    assert preview["affected"] == ["Thermometer"]
    assert names(preview["open"]) == ["Szene"]
    result = apply(admin, preview)
    assert names(result["missing"]) == ["Temperatur"]
    assert result["affected"] == ["Thermometer"]
    after = {point["id"]: point["name"] for point in admin.get(POINTS).json()}
    assert after[light["id"]] == "Küche Licht neu"
    assert after[status["id"]] == "Mein Name"
    assert after[temperature["id"]] == "Temperatur"  # reported, not deleted


def test_a_deleted_datapoint_does_not_come_back(admin: TestClient, tmp_path: Path) -> None:
    apply(admin, upload(admin, sample(tmp_path)))
    admin.delete(f"{POINTS}/{admin.get(POINTS).json()[0]['id']}")
    assert upload(admin, sample(tmp_path))["new"] == []


def test_password_protected_projects(admin: TestClient, tmp_path: Path) -> None:
    content = sample(tmp_path, password="Schlüssel")
    assert upload(admin, content)["detail"] == "project_password_needed"
    assert upload(admin, content, "falsch")["detail"] == "project_password_wrong"
    assert len(upload(admin, content, "Schlüssel")["new"]) == 3


@pytest.mark.parametrize("content", [b"", b"hello", b"PK\x03\x04 broken", b"<a/>", b"\x00" * 50])
def test_other_files_are_refused(admin: TestClient, content: bytes) -> None:
    result = upload(admin, content)
    assert (result["status"], result["detail"]) == (422, "project_unreadable")


def test_only_admins_import(make_client: MakeClient) -> None:
    client = make_client()
    assert client.get(IMPORT).status_code == 401
    assert client.post(IMPORT, content=b"x").status_code == 401
    assert client.post(f"{IMPORT}/apply", json={"token": "x"}).status_code == 401
    assert client.delete(IMPORT).status_code == 401


HEADER = '"Group name";"Address";"Central";"Unfiltered";"Description";"DatapointType";"Security"\n'


@pytest.mark.parametrize(
    ("text", "dpt"),
    [
        (
            HEADER + '"Licht";"1/-/-";"";"";"";"";"Auto"\n'
            '"Küche; groß";"1/0/1";"";"";"Decke";"DPST-1-1";"Auto"\n',
            "1.001",
        ),
        ('"Licht"\t\t\t"1/-/-"\n\t\t"Küche; groß"\t"1/0/1"\n', None),  # 3/1
        ('"Licht","1","",""\n"Küche; groß","1","0","1"\n', None),  # 1/3
        ('"Licht";;;"1";"";""\n;;"Küche; groß";"1";"0";"1"\n', None),  # 3/3
    ],
)
@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "cp1252", "utf-16"])
def test_address_lists_as_csv(text: str, dpt: str | None, encoding: str) -> None:
    (address,) = _read_text_export(text.encode(encoding)).addresses
    assert (address.address, address.name, address.dpt) == ("1/0/1", "Küche; groß", dpt)


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16"])
def test_address_lists_as_xml(encoding: str) -> None:
    text = f"""<?xml version="1.0" encoding="{encoding.removesuffix("-sig")}"?>
    <GroupAddress-Export xmlns="http://knx.org/xml/ga-export/01"><GroupRange Name="Licht">
    <GroupAddress Name="Küche" Address="1/0/1" DPTs="DPST-1-1,DPST-1-6" />
    <GroupAddress Name="Frei" Address="2563" DPTs="DPT-9" /><GroupAddress Name="Falsch" />
    </GroupRange></GroupAddress-Export>"""
    found = _read_text_export(text.encode(encoding)).addresses
    assert [(a.address, a.name, a.dpt) for a in found] == [
        ("1/0/1", "Küche", "1.001"),
        ("1/2/3", "Frei", "9"),
    ]


def test_xml_with_entities_is_refused() -> None:
    bomb = b'<!DOCTYPE x [<!ENTITY a "aaaa">]><x><GroupAddress Name="&a;" Address="1/0/1"/></x>'
    with pytest.raises(ImportFailed):
        _read_text_export(bomb)


def test_dpt_notations() -> None:
    assert [parse_dpt(text) for text in ("DPST-14-56", "DPT-5", "", None)] == [
        "14.056",
        "5",
        None,
        None,
    ]


@pytest.mark.parametrize(
    ("name", "dpt", "role", "flags", "expected"),
    [
        ("Licht", "1.001", "", "", (False, True)),
        ("Licht Status", "1.001", "", "w", (True, False)),
        ("Licht", "1.001", "InfoOnOff", "w", (True, False)),
        ("Licht", "1.001", "", "w t", (False, True)),
        ("Licht", "1.001", "", "rt w", (True, False)),
        ("Sollwert", "9.001", "", "rwt", (True, True)),
        ("Fenster", "1.019", "", "t", (True, False)),
        ("Außen", "9.001", "", "", (True, False)),
    ],
)
def test_guessing_the_use(
    name: str, dpt: str, role: str, flags: str, expected: tuple[bool, bool]
) -> None:
    objects = [
        ObjectFlags(read="r" in item, write="w" in item, transmit="t" in item)
        for item in flags.split()
    ]
    address = ProjectAddress(address="1/0/1", name=name, dpt=dpt, objects=objects)
    assert guess_use(address, role) == expected
