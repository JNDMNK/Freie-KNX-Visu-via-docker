# SPDX-License-Identifier: GPL-2.0-only
"""Prints the parts of an ETS project that a visualisation needs, as JSON. See README.md."""

import json
import logging
import resource
import sys
from collections.abc import Iterator
from typing import Any

from xknxproject import XKNXProj
from xknxproject.exceptions import InvalidPasswordException

PASSWORD, UNREADABLE, TOO_LARGE = 3, 4, 5

# A small file can unpack to something huge. The system stops us before that hurts.
MAX_MEMORY = 2 * 1024**3
MAX_CPU_SECONDS = 150


def limit_resources() -> None:
    for limit, value in (
        (resource.RLIMIT_AS, MAX_MEMORY),
        (resource.RLIMIT_CPU, MAX_CPU_SECONDS),
        (resource.RLIMIT_FSIZE, 0),
        (resource.RLIMIT_CORE, 0),
    ):
        resource.setrlimit(limit, (value, value))


def dpt_text(dpt: dict[str, Any] | None) -> str | None:
    if not dpt:
        return None
    return str(dpt["main"]) if dpt["sub"] is None else f"{dpt['main']}.{dpt['sub']:03}"


def walk(spaces: dict[str, Any], parent: str | None = None) -> Iterator[tuple[Any, str | None]]:
    for space in spaces.values():
        yield space, parent
        yield from walk(space["spaces"], space["identifier"])


def export(project: Any) -> dict[str, Any]:
    objects = project["communication_objects"]
    devices = project["devices"]
    # Depending on the project, addresses are written as 1/2/3, 1/515 or 2563.
    raw = {key: ga["raw_address"] for key, ga in project["group_addresses"].items()}

    addresses = []
    for ga in project["group_addresses"].values():
        linked = [objects[key] for key in ga["communication_object_ids"] if key in objects]
        flags = {
            (flag["read"], flag["write"], flag["transmit"])
            for flag in (item["flags"] for item in linked)
            if flag["communication"]
        }
        spaces = {
            devices[item["device_address"]]["space_id"]
            for item in linked
            if item["device_address"] in devices
        }
        addresses.append(
            {
                "address": ga["raw_address"],
                "name": ga["name"],
                "description": ga["description"],
                "dpt": dpt_text(ga["dpt"]),
                "objects": [
                    {"read": read, "write": write, "transmit": transmit}
                    for read, write, transmit in sorted(flags)
                ],
                "spaces": sorted(space for space in spaces if space),
            }
        )

    return {
        "name": project["info"]["name"],
        "addresses": addresses,
        "spaces": [
            {
                "id": space["identifier"],
                "parent": parent,
                "type": space["type"],
                "name": space["name"] or "",
            }
            for space, parent in walk(project["locations"])
        ],
        "functions": [
            {
                "id": function["identifier"],
                "name": function["name"] or "",
                "type": function["function_type"],
                "space": function["space_id"],
                "addresses": [
                    {"address": raw[ref["address"]], "role": ref["role"]}
                    for ref in function["group_addresses"].values()
                    if ref["address"] in raw
                ],
            }
            for function in project["functions"].values()
        ],
    }


def main() -> int:
    limit_resources()
    logging.disable()
    password = sys.stdin.read()
    try:
        project = export(XKNXProj(sys.argv[1], password or None, "de-DE").parse())
    except InvalidPasswordException:
        return PASSWORD
    except MemoryError:
        return TOO_LARGE
    except Exception:
        # Broken files fail in many ways, and the reason may quote the project.
        return UNREADABLE
    json.dump(project, sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
