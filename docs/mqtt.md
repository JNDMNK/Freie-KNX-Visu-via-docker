# Geräte über MQTT einbinden

Über MQTT holst du Geräte ohne KNX in die App, zum Beispiel aus Zigbee2MQTT, Tasmota, ESPHome oder von Shelly.
Sie erscheinen neben den KNX-Geräten, mit denselben Räumen, Grundrissen, Ansichten und Zeitschaltuhren.

Du brauchst einen MQTT-Server im Heimnetz. Üblich ist Mosquitto, den es auch als Vorlage für Unraid gibt.

## Verbinden

1. „Verwaltung“ und „MQTT“ öffnen.
2. IP-Adresse des MQTT-Servers eintragen, dazu Benutzername und Passwort, falls er sie verlangt.
3. „Verbindung testen“, dann „Speichern und verbinden“.

Läuft die App im Bridge-Netz von Docker, ist `localhost` nicht dein Server. Nimm die IP-Adresse. Mit TLS braucht der
MQTT-Server ein gültiges Zertifikat.

## Geräte suchen

„Suche starten“ findet Geräte, die sich so melden, wie Home Assistant es erwartet. Home Assistant selbst brauchst
du dafür nicht. Schalte die Meldung im Gerät oder Programm ein:

- Zigbee2MQTT: „Home Assistant integration“ in den Einstellungen
- Tasmota: `SetOption19 1` in der Konsole
- ESPHome: Abschnitt `mqtt:` in der Konfiguration

Erkannt werden Schalter, Lampen mit Helligkeit und Farbtemperatur, Jalousien, Thermostate, Messwerte und Kontakte.
Farben und eigene Rechenvorschriften der Geräte kennt die App nicht und lässt diese Teile weg.

## Datenpunkte von Hand

Für alle anderen Geräte legst du Befehl und Status als zwei Datenpunkte an. Nach einer Suche stehen die gefundenen
Themen zur Auswahl, mit ihrer letzten Nachricht. Danach fasst du sie unter „Räume und Geräte“ zu einem Gerät zusammen.

Beispiel für eine Lampe an einem Shelly der ersten Generation:

| | Befehl | Status |
| --- | --- | --- |
| Thema | `shellies/flur/relay/0/command` | `shellies/flur/relay/0` |
| Nachricht für Ein und Aus | `on`, `off` | `on`, `off` |

## Gut zu wissen

- Beim Verbinden liefert der MQTT-Server den letzten Stand, den er gespeichert hat. Sendet ein Gerät ohne „Retain“,
  steht dort „Status unbekannt“, bis es sich wieder meldet.
- Meldet sich ein gefundenes Gerät als offline, gilt sein Status nicht mehr als sicher, und Befehle werden abgelehnt.
- Ohne Verbindung wird nichts gesendet und nichts nachgeholt.
- Das Passwort liegt verschlüsselt auf deinem Server und geht nie an den Browser.
