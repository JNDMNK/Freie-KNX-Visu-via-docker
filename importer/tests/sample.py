# SPDX-License-Identifier: GPL-2.0-only
"""Writes a small made-up ETS 6 project: sample.py <target> [password] [changed]"""

import base64
import hashlib
import io
import sys
import zipfile

import pyzipper

NS = 'xmlns="http://knx.org/xml/project/23"'
PID = "P-0001"

MASTER = f"""<?xml version="1.0" encoding="utf-8"?>
<KNX {NS}><MasterData><Manufacturers/></MasterData></KNX>"""

PROJECT = f"""<?xml version="1.0" encoding="utf-8"?>
<KNX {NS} CreatedBy="ETS6" ToolVersion="6.3"><Project Id="{PID}">
<ProjectInformation Name="Musterhaus" GroupAddressStyle="ThreeLevel" Guid="x"/></Project></KNX>"""


def address(number: int, raw: int, name: str, dpt: str | None) -> str:
    kind = f' DatapointType="{dpt}"' if dpt else ""
    return f'<GroupAddress Id="{PID}-0_GA-{number}" Address="{raw}" Name="{name}"{kind}/>'


def installation(changed: bool) -> str:
    addresses = [
        address(1, 0x0801, "Küche Licht" + (" neu" if changed else ""), "DPST-1-1"),
        address(2, 0x0C01, "Küche Licht Rückmeldung", "DPST-1-1"),
        address(3, 0x1901, "Temperatur", "DPST-9-1"),
        address(4, 0x1902, "Ohne Typ", None),
        address(5, 0x1903, "Szene", "DPST-232-600"),
    ]
    if changed:
        del addresses[2]
        addresses.append(address(6, 0x1905, "Flur Licht", "DPST-1-1"))
    function = f"""<Function Id="{PID}-0_F-1" Name="Deckenlicht" Type="FT-1">
<GroupAddressRef Id="{PID}-0_GF-1" Name="" Role="SwitchOnOff" RefId="{PID}-0_GA-1"/>
<GroupAddressRef Id="{PID}-0_GF-2" Name="" Role="InfoOnOff" RefId="{PID}-0_GA-2"/></Function>"""
    return f"""<?xml version="1.0" encoding="utf-8"?>
<KNX {NS}><Project Id="{PID}"><Installations><Installation Name="">
<Topology/>
<Locations><Space Type="Building" Id="{PID}-0_BP-1" Name="Haus">
<Space Type="Floor" Id="{PID}-0_BP-2" Name="EG">
<Space Type="Room" Id="{PID}-0_BP-3" Name="Küche">{function}</Space></Space></Space></Locations>
<GroupAddresses><GroupRanges>
<GroupRange Id="{PID}-0_GR-1" RangeStart="1" RangeEnd="65535" Name="Alles">
<GroupRange Id="{PID}-0_GR-2" RangeStart="1" RangeEnd="65535" Name="Alles">
{"".join(addresses)}</GroupRange></GroupRange></GroupRanges></GroupAddresses>
</Installation></Installations></Project></KNX>"""


def write(target: str, password: str, changed: bool) -> None:
    files = {"project.xml": PROJECT, "0.xml": installation(changed)}
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("knx_master.xml", MASTER)
        archive.writestr(f"{PID}.signature", "")
        if not password:
            for name, content in files.items():
                archive.writestr(f"{PID}/{name}", content)
            return
        key = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-16-le"), b"21.project.ets.knx.org", 65536, 32
        )
        inner = io.BytesIO()
        with pyzipper.AESZipFile(inner, "w", encryption=pyzipper.WZ_AES) as protected:
            protected.setpassword(base64.b64encode(key))
            for name, content in files.items():
                protected.writestr(name, content)
        archive.writestr(f"{PID}.zip", inner.getvalue())


if __name__ == "__main__":
    write(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "", len(sys.argv) > 3)
