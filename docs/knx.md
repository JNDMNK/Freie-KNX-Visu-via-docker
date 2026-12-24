# KNX-Verbindung

Im Admin-Bereich unter „KNX“ einrichten. Die App braucht ein KNX-IP-Interface oder einen KNX-IP-Router und
darin dauerhaft einen freien Tunnel.

## Welche Verbindungsart?

| Art | Wann |
| --- | --- |
| Tunneling (UDP) | Standard, funktioniert mit fast jedem Gerät und im Bridge-Netz von Docker |
| Tunneling (TCP) | Wenn das Gerät es kann. Stabiler, braucht kein Route-Back |
| Tunneling mit KNX Secure | Wenn im Gerät die sichere Inbetriebnahme aktiv ist |
| Routing, Routing mit KNX Secure | Nur mit KNX-IP-Router und nur im Host-Netz |

## Bridge oder Host?

**Bridge** ist die Voreinstellung und reicht für Tunneling. „Route-Back“ muss dabei eingeschaltet bleiben,
weil das KNX-Gerät die interne Adresse des Containers nicht erreicht.

**Host** ist nötig für Routing. Auch die automatische Suche braucht Multicast und findet im Bridge-Netz
meist nichts. Die IP-Adresse steht dann in der ETS, in der Oberfläche des Geräts oder im Router.

In Unraid lässt sich das Netz in den Container-Einstellungen bei „Network Type“ ändern. Im Host-Netz muss
der Port 3004 auf dem Server frei sein.

## KNX Secure

In der ETS die Schlüsseldatei (`.knxkeys`) des Projekts exportieren und mit ihrem Passwort hochladen. Beides
wird verschlüsselt gespeichert und nie wieder angezeigt.

## Datenpunkte

Jede Gruppenadresse wird ein Datenpunkt mit einem Datenpunkttyp, zum Beispiel `1.001`. Lege Schaltadresse
und Statusadresse getrennt an. Eine Schaltadresse zeigt keinen Status, weil die App nur anzeigt, was der Bus
meldet. Statusadressen brauchen in der ETS das L-Flag (Lesen) am Aktor, damit die App sie beim Start abfragen
kann.

Fehlt noch: Farben, Datum und Uhrzeit und relatives Dimmen (3.007).

## Wenn die Verbindung abbricht

Die App verbindet sich von selbst neu und liest danach alle Statusadressen, höchstens zehn pro Sekunde. In
der Zwischenzeit sind Werte als veraltet markiert. Befehle werden abgelehnt und nie nachgeholt.
