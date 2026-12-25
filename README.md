# KNX-Visu

Freie, selbst gehostete Visualisierung für KNX. Sie läuft als einzelner Docker-Container, zum Beispiel
auf Unraid, und wird komplett im Browser eingerichtet.

> **Stand:** Alle geplanten Funktionen sind da: KNX-Verbindung, Import aus der ETS, Geräte über MQTT und
> aus Home Assistant, Wechselrichter und Zähler über Modbus, Räume und Grundrisse, Licht mit Farbe, Jalousien, Heizung, Szenen, Zeitschaltuhren, Verlauf mit Diagrammen, Benutzer mit
> eigenen Ansichten, Zugriff von außen und Sicherung. Bis Version 1.0.0 folgt die Erprobung an echten Anlagen. Der Panel-Modus für das Gira G1 ist noch
> nicht auf einem echten Gerät geprüft.

## Starten

### Unraid

1. In Unraid oben rechts das Terminal öffnen und die Vorlage laden:

   ```sh
   wget -O /boot/config/plugins/dockerMan/templates-user/my-knx-visu.xml https://raw.githubusercontent.com/JNDMNK/Freie-KNX-Visu-via-docker/main/unraid/knx-visu.xml
   ```

2. Unter „Docker“ auf „Add Container“ klicken und bei „Template“ den Eintrag `knx-visu` wählen.
3. Auf „Apply“ klicken und danach die WebUI öffnen.

Die Vorlage nutzt bis Version 1.0.0 das Image `edge`, also den aktuellen Entwicklungsstand.

### Anderes Docker-System

```sh
docker run -d --name knx-visu --restart unless-stopped \
  -p 3004:3004 -v /mnt/user/appdata/knx-visu:/data \
  ghcr.io/jndmnk/freie-knx-visu-via-docker:latest
```

Danach `http://<IP-des-Servers>:3004` öffnen und das Admin-Konto anlegen. Die App führt dich dann durch die
weiteren Schritte. Das Anlegen geht aus
Sicherheitsgründen nur direkt im Heimnetz, nicht über einen Reverse Proxy.

Alternativ liegt eine [docker-compose.yml](docker-compose.yml) bei.
`edge` statt `latest` ist der aktuelle Entwicklungsstand.

| Variable | Standard | Bedeutung |
| --- | --- | --- |
| `PUID`, `PGID` | `99`, `100` | Benutzer und Gruppe, denen die Daten gehören |
| `TZ` | `Europe/Berlin` | Zeitzone, bis der Admin in der Oberfläche eine festlegt |
| `PORT` | `3004` | Port im Container, nur bei Host-Netzwerk nötig |
| `KNXVISU_SECRET_KEY` | leer | Schlüssel für gespeicherte Zugangsdaten, mindestens 32 Zeichen. Leer: Die App erzeugt `/data/secret.key`. |
| `KNXVISU_TRUSTED_PROXIES` | leer | IP des Reverse Proxy, bis dessen Einrichtung in der Oberfläche fertig ist |

## Weitere Themen

- [KNX-Verbindung einrichten](docs/knx.md)
- [Geräte über MQTT einbinden](docs/mqtt.md)
- [Geräte aus Home Assistant einbinden](docs/home-assistant.md)
- [Wechselrichter und Stromzähler über Modbus einbinden](docs/modbus.md)
- [Räume und Geräte](docs/raeume-und-geraete.md)
- [Grundrisse](docs/grundrisse.md)
- [Zeitschaltuhren](docs/zeitschaltuhren.md)
- [Verlauf und Diagramme](docs/verlauf.md)
- [Benutzer, Ansichten, App und Kiosk-Modus](docs/benutzer-und-ansichten.md)
- [Gira G1 und andere Wandpanels](docs/gira-g1.md)
- [Zugriff von außen und Zwei-Faktor-Anmeldung](docs/zugriff-von-aussen.md)
- [Passwort vergessen, Sicherung, Umzug und Protokoll](docs/betrieb.md)
- [Weitere Systeme anbinden](docs/treiber.md)
- [Versionen, Updates und GitHub-Einstellungen](docs/releases.md)
- [Lizenzen](docs/lizenzen.md)

## Lizenz

[AGPL 3.0](LICENSE). KNX ist eine Marke der KNX Association, Gira eine Marke der Gira Giersiepen
GmbH & Co. KG. Dieses Projekt ist mit beiden nicht verbunden.
