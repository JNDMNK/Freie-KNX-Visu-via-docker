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

Auch Farben (232.600, 251.600), Farbtemperatur (7.600), Szenen (17.001, 18.001) und Betriebsarten der Heizung
(20.102) funktionieren. Hast du dein Projekt importiert, bevor die App diese Typen kannte, importiere es noch
einmal. Dann kommen die Adressen dazu.

Nicht unterstützt sind Datum und Uhrzeit und relatives Dimmen (3.007).

## ETS-Projekt importieren

Unter „ETS-Projekt importieren“ das Projekt (`.knxproj`, auch mit Passwort) oder den Export der
Gruppenadressen (XML oder CSV) hochladen. Das Projekt enthält am meisten: Räume und Funktionen stehen nur
dort, Datenpunkttypen auch im XML.

Vor der Übernahme zeigt die App eine Vorschau. Ob eine Adresse einen Status meldet oder Befehle annimmt,
leitet sie aus den Funktionen, Namen und Flags ab. Das lässt sich bei jedem Datenpunkt ändern.

Beim erneuten Import gilt:

- Neue Adressen kommen dazu, gelöscht wird nichts.
- Namen und Typen ändern sich nur, wenn sie sich seit dem letzten Import im Projekt geändert haben.
- Adressen, die im Projekt fehlen, bleiben erhalten und sind markiert. Geräte, die sie nutzen, nennt die App.
- Einen Datenpunkt, den du in der App gelöscht hast, legt der Import nicht wieder an.

Die hochgeladene Datei und das Passwort werden nicht gespeichert.

## Wenn die Verbindung abbricht

Die App verbindet sich von selbst neu und liest danach alle Statusadressen, höchstens zehn pro Sekunde. In
der Zwischenzeit sind Werte als veraltet markiert. Befehle werden abgelehnt und nie nachgeholt.
