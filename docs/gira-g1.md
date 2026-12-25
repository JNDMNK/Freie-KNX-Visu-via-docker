# Gira G1 testen

Die Testseite prüft, was der Browser des G1 kann. Davon hängt ab, wie der Panel-Modus gebaut wird.

1. Am X1: im Gira Projekt Assistenten die Funktion „URL-Aufruf“ anlegen. Am HomeServer: im Projekt einen
   URL-Aufruf anlegen.
2. Als Adresse `http://<IP-des-Servers>:3004/panel/test` eintragen und das Projekt übertragen.
3. Die Seite auf dem G1 öffnen und auf das Feld „Bitte hier tippen“ tippen.
4. Oben muss „OK: alle Prüfungen bestanden“ stehen.
5. Die Seite ein paar Minuten offen lassen. „Seite offen seit“ zeigt, ob der G1 sie von selbst schließt.

Das Ergebnis erscheint von selbst im Admin-Bereich unter „Panel-Tests“. Es enthält Browser-Version,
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
