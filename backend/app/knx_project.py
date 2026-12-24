"""Reads what the ETS exports: a whole project, or its group addresses as XML or CSV.

Projects go through the separate program in /importer, because its library is GPL-2.0-only.
It must never be imported here.
"""

import asyncio
import csv
import re
import sys
from pathlib import Path
from typing import Annotated, Any
from xml.etree import ElementTree

from pydantic import BaseModel, BeforeValidator, Field, ValidationError

from .config import REPO_ROOT
from .drivers.knx import normalize_address

IMPORTER = REPO_ROOT / "importer"
IMPORTER_SECONDS = 180
MAX_TEXT_BYTES = 20_000_000
PASSWORD_EXIT, UNREADABLE_EXIT = 3, 4


class ImportFailed(Exception):
    """The message is an error code for the browser."""


def _short(length: int) -> BeforeValidator:
    return BeforeValidator(lambda text: str(text or "").strip()[:length])


type Name = Annotated[str, _short(200)]
type Address = Annotated[str, BeforeValidator(lambda value: normalize_address(str(value)))]


class ObjectFlags(BaseModel):
    read: bool
    write: bool
    transmit: bool


class ProjectAddress(BaseModel):
    address: Address
    name: Name = ""
    description: Name = ""
    dpt: str | None = None
    # The device objects behind the address, and the rooms of their devices.
    objects: list[ObjectFlags] = []
    spaces: list[str] = []


class ProjectSpace(BaseModel):
    id: str = Field(max_length=100)
    parent: str | None
    type: str = Field(max_length=32)
    name: Name


class FunctionAddress(BaseModel):
    address: Address
    role: str


class ProjectFunction(BaseModel):
    id: str
    name: Name
    type: str
    space: str
    addresses: list[FunctionAddress]


class Project(BaseModel):
    name: Name = ""
    addresses: list[ProjectAddress]
    spaces: list[ProjectSpace] = []
    functions: list[ProjectFunction] = []


async def read_project(path: Path, password: str) -> Project:
    """Raises ImportFailed."""
    start = await asyncio.to_thread(_read_start, path)
    if start.startswith(b"PK"):
        return await _read_knxproj(path, password)
    if len(start) > MAX_TEXT_BYTES:
        raise ImportFailed("project_unreadable")
    return await asyncio.to_thread(_read_text_export, start)


def _read_start(path: Path) -> bytes:
    with path.open("rb") as file:
        return file.read(MAX_TEXT_BYTES + 1)


async def _read_knxproj(path: Path, password: str) -> Project:
    process = await asyncio.create_subprocess_exec(
        IMPORTER / ".venv/bin/python",
        "-I",
        IMPORTER / "knx_project_export.py",
        path,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        env={"LANG": "C.UTF-8"},  # our own environment may hold the secret key
    )
    try:
        async with asyncio.timeout(IMPORTER_SECONDS):
            output, _ = await process.communicate(password.encode())
    except TimeoutError:
        raise ImportFailed("project_too_large") from None
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
    if process.returncode == PASSWORD_EXIT:
        raise ImportFailed("project_password_wrong" if password else "project_password_needed")
    if process.returncode == UNREADABLE_EXIT:
        raise ImportFailed("project_unreadable")
    if process.returncode != 0:
        raise ImportFailed("project_too_large")
    try:
        return await asyncio.to_thread(Project.model_validate_json, output)
    except ValidationError:
        raise ImportFailed("project_unreadable") from None


def _read_text_export(content: bytes) -> Project:
    is_xml = content.lstrip(b"\xef\xbb\xbf \r\n\t").startswith((b"<", b"\xff\xfe<", b"\xfe\xff\0<"))
    rows = _xml_addresses(content) if is_xml else _csv_addresses(_decode(content))
    addresses: dict[str, ProjectAddress] = {}
    for row in rows:
        try:
            address = ProjectAddress.model_validate(row)
        except ValidationError:
            continue
        addresses.setdefault(address.address, address)
    if not addresses:
        raise ImportFailed("project_unreadable")
    return Project(addresses=list(addresses.values()))


def _decode(content: bytes) -> str:
    if content.startswith((b"\xff\xfe", b"\xfe\xff")):
        return content.decode("utf-16", errors="replace")
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return content.decode("cp1252", errors="replace")


def parse_dpt(text: str | None) -> str | None:
    """The ETS writes DPST-9-1 for 9.001 and DPT-9 when only the main type is known."""
    match = re.match(r"\s*DPS?T-(\d+)(?:-(\d+))?", text or "")
    if match is None:
        return None
    main, sub = match.groups()
    return main if sub is None else f"{main}.{int(sub):03}"


class _NoDoctype(ElementTree.TreeBuilder):
    def doctype(self, name: str, pubid: str | None, system: str | None) -> None:
        raise ImportFailed("project_unreadable")  # could define entities that explode


def _xml_addresses(content: bytes) -> list[dict[str, Any]]:
    try:
        root = ElementTree.fromstring(content, ElementTree.XMLParser(target=_NoDoctype()))  # noqa: S314
    except ElementTree.ParseError:
        raise ImportFailed("project_unreadable") from None
    return [
        {
            "address": element.get("Address"),
            "name": element.get("Name"),
            "description": element.get("Description"),
            "dpt": parse_dpt(element.get("DPTs")),
        }
        for element in root.iter()
        if element.tag.rpartition("}")[2] == "GroupAddress"  # whatever the namespace
    ]


def _csv_addresses(text: str) -> list[dict[str, Any]]:
    """All separators and column layouts of the ETS export, with or without a header line."""
    csv.field_size_limit(min(sys.maxsize, 1_000_000))
    best: list[dict[str, Any]] = []
    for separator in ("\t", ";", ","):
        try:
            rows = list(csv.reader(text.splitlines(), delimiter=separator))
        except csv.Error:
            continue
        found = [address for row in rows if (address := _csv_address(row))]
        best = max(best, found, key=len)
    return best


def _csv_address(row: list[str]) -> dict[str, Any] | None:
    cells = [cell.strip() for cell in row]
    for index, cell in enumerate(cells):
        if index and re.fullmatch(r"\d+(/\d+){1,2}", cell):
            address, names, rest = cell, cells[:index], cells[index + 1 :]
            break
    else:
        # The address in three columns, after one or three columns of names.
        split = 1 if re.fullmatch(r"\d+;\d+;\d+", ";".join(cells[1:4])) else 3
        parts = cells[split : split + 3]
        if len(parts) < 3 or not all(part.isdecimal() for part in parts):
            return None  # a header, or the name of a whole group
        address, names, rest = "/".join(parts), cells[:split], cells[split + 3 :]
    return {
        "address": address,
        "name": next((name for name in reversed(names) if name), ""),
        # After the address: Central, Unfiltered, Description, DatapointType, Security.
        "description": rest[2] if len(rest) > 2 else "",
        "dpt": next((dpt for value in rest[2:] if (dpt := parse_dpt(value))), None),
    }
