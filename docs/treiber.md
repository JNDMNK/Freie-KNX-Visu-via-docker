# Weitere Systeme anbinden

Ein Treiber verbindet KNX-Visu mit einem anderen System, zum Beispiel BACnet. KNX, MQTT, Home Assistant und
Modbus sind dabei.
Der Rest der App kennt nur neutrale Datenpunkte. Karte, Räume und Rechte funktionieren deshalb ohne Änderung weiter.

## Aufbau

Ein Treiber ist eine Klasse in `backend/app/drivers/`, die `Driver` aus `base.py` erfüllt:

Der Konstruktor erhält `config` (die Einstellungen, entschlüsselt), `sink` und `points`.

| Methode | Aufgabe |
| --- | --- |
| `start()` | Verbindung beginnen und sofort zurückkehren. Neu verbinden ist Sache des Treibers. |
| `stop()` | Verbindung und alle Aufgaben beenden |
| `list_datapoints()` | Bekannte Datenpunkte nennen, sonst eine leere Liste |
| `set_points(points)` | Geänderte Datenpunkte übernehmen, ohne neu zu verbinden |
| `read(address)` | Aktuellen Wert anfragen. Die Antwort kommt über `sink.value_reported()`. |
| `write(address, value)` | Sofort senden oder `DriverError` auslösen |

Der Treiber meldet sich über `sink.state_changed()` und `sink.value_reported()`. Mit `sink.value_lost()` sagt
er, dass ein einzelner Wert nicht mehr sicher ist, zum Beispiel weil das Gerät offline ist.
`sink.value_absent()` heißt: Es gibt gerade keinen Wert, wie die Farbe einer ausgeschalteten Lampe.
`state_changed()` nimmt einen Fehlercode an, dessen Text in `de.json` unter `error` steht. Angaben zu einem
Datenpunkt, die nur der Treiber versteht, stehen in `options`, bei KNX zum Beispiel `{"dpt": "9.001"}`.
`read_interval` legt die Pause zwischen den Leseanfragen nach dem Verbinden fest.

Danach die Klasse in `DRIVER_TYPES` in `drivers/__init__.py` eintragen. Die Seite zum Einrichten gehört
in das Frontend. `simulator.py` ist ein vollständiges Beispiel.

## Regeln

- Nur melden, was das System selbst gemeldet hat. Ein gesendeter Wert ist kein Status.
- Befehl und Status sind getrennte Datenpunkte.
- Ohne Verbindung ablehnen. Einen Befehl nie aufheben und später senden.
- Zugangsdaten verschlüsselt in `DriverInstance.secrets` speichern, nie in `config`.
- Zugangsdaten nie in Protokolle oder Fehlermeldungen schreiben.

## Werttypen

| Typ | Wert |
| --- | --- |
| `switch` | `true` = ein |
| `up_down` | `true` = ab |
| `open_closed` | `true` = offen |
| `trigger` | immer `true` |
| `percent` | 0 bis 100, bei Jalousien 100 = geschlossen |
| `number` | Zahl, dazu die Einheit am Datenpunkt |
| `text` | Text bis 200 Zeichen |
| `color` | Farbe als `#rrggbb` |
| `color_white` | Farbe mit Weißanteil als `#rrggbbww` |
| `kelvin` | Farbtemperatur, 1000 bis 20000 |
| `scene` | Szenennummer 1 bis 64, wie in der ETS |
| `mode` | `auto`, `comfort`, `standby`, `economy` oder `building_protection` |
