# Wechselrichter und Stromzähler über Modbus einbinden

Die App liest Werte von Geräten mit Modbus TCP und zeigt sie neben den KNX-Geräten an, auch als Verlauf.
Sie liest nur und verstellt nichts am Gerät. Alle Geräte werden etwa alle fünf Sekunden gefragt.

## Fronius (GEN24, Verto, Tauro) mit Batterie und Smart Meter

Zuerst Modbus am Wechselrichter einschalten:

1. Weboberfläche des Wechselrichters öffnen und unter „Kommunikation“ auf „Modbus“ gehen.
2. Modbus TCP einschalten. Port 502 und Zähleradresse 200 so lassen. „Steuerung erlauben“ bleibt aus.
3. Ist „Steuerung einschränken“ eingeschaltet, muss dort die IP-Adresse deines Servers stehen.

Dann in KNX-Visu:

1. „Verwaltung“ und „Modbus“ öffnen, „Gerät hinzufügen“.
2. Die Art „Fronius oder anderer Wechselrichter“ lassen und Name und IP-Adresse eintragen.
3. „Verbindung testen“, dann „Speichern“.
4. „Werte suchen“ zeigt, was es gibt. Wähle nur aus, was du in der App haben möchtest.

Der Smart Meter hängt am Wechselrichter und wird mit gefunden. Du legst ihn nicht eigens an.

| Wert | Bedeutung |
| --- | --- |
| PV-Leistung | Was die Module liefern, zusammen und je String |
| Batterieleistung | Plus: Batterie entlädt. Minus: Batterie lädt |
| Netzleistung | Plus: Strom aus dem Netz. Minus: Einspeisung |
| Hausverbrauch | Berechnet aus Wechselrichterleistung und Netzleistung |

Diese Vorzeichen und der Hausverbrauch stimmen, wenn der Smart Meter am Netzanschluss sitzt. Speisen noch andere
Wechselrichter ein, fehlt deren Leistung im Hausverbrauch.

Andere Wechselrichter mit SunSpec funktionieren auf dieselbe Weise.

## Janitza

Für Geräte mit der üblichen Adressenliste (Werte ab Register 19000, zum Beispiel UMG 96, UMG 604 und UMG 801)
reicht die Art „Janitza“ mit IP-Adresse. „Werte suchen“ findet Leistung, Bezug, Abgabe, Spannung, Strom und
Frequenz, auch von weiteren Stromwandlergruppen.

Beim **UMG 800** hängt die Adressenliste davon ab, welche Module angeschlossen sind. Vergleiche deshalb die gefundenen
Werte mit der Anzeige am Gerät. Passen sie nicht oder findet die App nichts, geht es mit der Liste vom Gerät:

1. Die „DefaultList“ als CSV-Datei auf der Geräte-Homepage herunterladen.
2. In KNX-Visu unter „Einzelne Register“ auf „Register anlegen“ und „Aus einer Adressenliste wählen“.
3. Datei öffnen, den Wert suchen und anklicken. Register und Datentyp trägt die App ein.
4. Einheit eintragen. Zählt das Gerät in Wh, macht der Faktor 0,001 daraus kWh.

Die Datei bleibt in deinem Browser und wird nicht hochgeladen.

## Andere Geräte

Wähle „Anderes Gerät“ und lege die Werte als einzelne Register an. Nummer, Datentyp und Einheit stehen in der
Anleitung des Geräts. Kommt Unsinn heraus, hilft oft eine Nummer weniger oder „Niederwertiges Wort zuerst“.
Geräte mit Modbus RTU über zwei Drähte brauchen einen Umsetzer auf Modbus TCP.

## Gut zu wissen

- Antwortet ein Gerät nicht, gilt sein letzter Wert als veraltet. Die anderen Geräte laufen weiter.
- Nachts schalten manche Wechselrichter ab. Dann ist ihr Wert veraltet, bis die Sonne wieder scheint.
- Modbus kennt kein Passwort und keine Verschlüsselung. Leite den Port nie ins Internet weiter.
