# Gira G1 und andere Wandpanels

Für Wandpanels gibt es eine eigene, einfache Oberfläche ohne Anmeldung. Sie ist für alte Browser gebaut und
für 800 x 1280 und 480 x 800 Pixel geprüft. Auf einem echten G1 ist sie noch nicht bestätigt.

## Panel einrichten

1. Unter „Verwaltung“ und „Ansichten“ eine Ansicht anlegen. Unter „Darstellung je Gerät“ gilt „Gira G1“ für
   Startseite, Kachelgröße und sichtbare Teile.
2. Unter „Panels“ „Panel anlegen“ wählen und Name, Ansicht und Rechte festlegen.
3. Die angezeigte Adresse als URL-Aufruf ins Gira-Projekt eintragen. Sie erscheint nur einmal. Geht sie
   verloren, erzeugst du eine neue. Die alte gilt dann sofort nicht mehr.

Wer die Adresse kennt, kann im Heimnetz diese Ansicht nutzen. Behandle sie wie ein Passwort. Panels gehen nur
direkt über `http://<IP-des-Servers>:3004`, nie über den Reverse Proxy. Die Verbindung ist nicht verschlüsselt.

## Bedienen

- Ein Tipp auf das Symbol eines Geräts schaltet. Ist der Status unsicher, öffnet er die Einzelseite.
- Ein Tipp auf den Namen oder ein langer Druck auf das Symbol öffnet die Seite mit großen Tasten und Reglern.
- Farben gibt es als feste Auswahl, die Solltemperatur mit „+“ und „−“. Die App sendet kurz nach dem letzten Tipp.
- Szenen und Taster stehen auf einer eigenen Seite.
- Nach zwei Minuten ohne Berührung erscheint wieder die Startseite.
- Ohne Verbindung steht oben ein Hinweis, alle Werte gelten als veraltet und Befehle werden abgelehnt.
- Klappt der WebSocket nicht, fragt die Seite alle drei Sekunden nach.

## Browser des G1 testen

Die Testseite prüft, was der Browser des G1 kann. Mach diesen Test zuerst.

1. Am X1: im Gira Projekt Assistenten die Funktion „URL-Aufruf“ anlegen. Am HomeServer: im Projekt einen
   URL-Aufruf anlegen.
2. Als Adresse `http://<IP-des-Servers>:3004/panel/test` eintragen und das Projekt übertragen.
3. Die Seite auf dem G1 öffnen und auf das Feld „Bitte hier tippen“ tippen.
4. Oben muss „OK: alle Prüfungen bestanden“ stehen.
5. Die Seite ein paar Minuten offen lassen. „Seite offen seit“ zeigt, ob der G1 sie von selbst schließt.

Das Ergebnis erscheint von selbst unter „Verwaltung“ und „Panels“. Es enthält Browser-Version,
nutzbare Fläche, WebSocket, Touch und Bildanzeige. Gespeichert werden die letzten 20 Tests.

Die Seite ist nur direkt im Heimnetz erreichbar, nicht über den Reverse Proxy.

## Was Gira dokumentiert

| Gerät | Belegt | Offen |
| --- | --- | --- |
| G1, 2. Generation | [800 x 1280 px](https://katalog.gira.de/de-DE/datenblatt/4010337125310). Der URL-Aufruf erscheint als [Overlay im Kompatibilitätsmodus](https://partner.gira.de/data3/releasenotes-gigsrvkx02-4.0.350-de.pdf) | Browser-Version, nutzbare Fläche, Zeitablauf |
| G1 als HomeServer-Client | URL-Aufrufe zu externen Seiten sind [derzeit nicht möglich](https://partner.gira.com/data3/InbetriebnahmeHSClient_DE.pdf) (Stand 01.10.2025) | Ob Seiten im eigenen Netz gehen |
| G1 XS und 1. Generation | URL-Aufruf steht in der KNX-Dokumentation ([XS](https://partner.gira.de/data3/20733110.pdf), [1. Generation](https://partner.gira.de/data3/20693710.pdf)) | Ob er als Client eines X1 gleich arbeitet |

Laut Gira unterstützt [nur die 2. Generation](https://partner.gira.de/data3/gpa_readme_6.1_de.pdf) die
neuen Funktionen ab Server-Version 4.0. Stand der Recherche: 24.12.2026.
