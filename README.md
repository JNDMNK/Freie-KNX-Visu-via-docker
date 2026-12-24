# KNX-Visu

Freie, selbst gehostete Visualisierung für KNX. Sie läuft als einzelner Docker-Container, zum Beispiel
auf Unraid, und wird komplett im Browser eingerichtet.

> **Stand:** Im Aufbau. Fertig sind Anmeldung, Update-Hinweis und die Testseite für den Gira G1.
> KNX lässt sich noch nicht steuern.

## Starten

```sh
docker run -d --name knx-visu --restart unless-stopped \
  -p 8080:8080 -v /mnt/user/appdata/knx-visu:/data \
  ghcr.io/jndmnk/freie-knx-visu-via-docker:latest
```

Danach `http://<IP-des-Servers>:8080` öffnen und das Admin-Konto anlegen. Das geht aus
Sicherheitsgründen nur direkt im Heimnetz, nicht über einen Reverse Proxy.

Alternativ liegt eine [docker-compose.yml](docker-compose.yml) bei.
`edge` statt `latest` ist der aktuelle Entwicklungsstand.

| Variable | Standard | Bedeutung |
| --- | --- | --- |
| `PUID`, `PGID` | `99`, `100` | Benutzer und Gruppe, denen die Daten gehören |
| `TZ` | `Europe/Berlin` | Zeitzone |
| `PORT` | `8080` | Port im Container, nur bei Host-Netzwerk nötig |
| `KNXVISU_TRUSTED_PROXIES` | leer | IP des Reverse Proxy, bis dessen Einrichtung in der Oberfläche fertig ist |

## Weitere Themen

- [Gira G1 testen](docs/gira-g1.md)
- [Passwort vergessen und Datensicherung](docs/betrieb.md)
- [Versionen, Updates und GitHub-Einstellungen](docs/releases.md)
- [Lizenzen](docs/lizenzen.md)

## Lizenz

[AGPL 3.0](LICENSE). KNX ist eine Marke der KNX Association, Gira eine Marke der Gira Giersiepen
GmbH & Co. KG. Dieses Projekt ist mit beiden nicht verbunden.
