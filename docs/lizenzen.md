# Lizenzen

KNX-Visu steht unter der [GNU AGPL 3.0](../LICENSE). Wer eine veränderte Version weitergibt oder anderen
über das Netz anbietet, muss deren Quellcode offenlegen. Der Link „Quellcode“ in der App erfüllt das für
die unveränderte Version. Diese Seite ist keine Rechtsberatung.

## Direkt verwendete Pakete

| Paket | Lizenz |
| --- | --- |
| FastAPI, SQLAlchemy, Alembic, argon2-cffi, xknx | MIT |
| aiomqtt, paho-mqtt | BSD-3-Clause (paho-mqtt wahlweise EPL-2.0) |
| cryptography | Apache-2.0 oder BSD-3-Clause |
| Uvicorn, HTTPX, Jinja, websockets, segno | BSD-3-Clause |
| React, i18next, react-i18next | MIT |
| Pillow | MIT-CMU |
| pdf.js (`pdfjs-dist`), mit Schriften und Decodern unter eigenen Lizenzen | Apache-2.0 |
| Schrift Inter | OFL-1.1 |

## Projektimport

`xknxproject` steht unter GPL-2.0-only und darf nicht mit AGPL-3.0-Code zu einem Programm verbunden
werden. Das Lesen von `.knxproj` übernimmt deshalb ein eigenständiges Programm unter GPL-2.0-only im Ordner
[`importer`](../importer), mit eigener Python-Umgebung. Die App startet es und liest danach eine einfache
JSON-Ausgabe. Beide Programme liegen nur nebeneinander im selben Image.
