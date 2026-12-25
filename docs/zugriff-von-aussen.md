# Zugriff von außen

Steuerst du Türen, Tore oder eine Alarmanlage, ist ein VPN wie WireGuard oder Tailscale der sicherere Weg. Dann
muss hier nichts eingerichtet werden. Den Port der App nie am Router freigeben.

## Eigene Domain mit HTTPS

Unter „Verwaltung“ und „Zugriff von außen“ führt die App durch fünf Schritte:

1. Domain und die Adresse des Servers im Heimnetz eintragen.
2. Den Proxy einrichten. Für den Nginx Proxy Manager zeigt die App alle Werte zum Abtippen, für ein normales
   Nginx eine fertige Datei.
3. Die Domain einmal öffnen und den gefundenen Proxy bestätigen. Vorher glaubt ihm die App keine Angaben.
4. Festlegen, ob Admins über die Domain eine Zwei-Faktor-Anmeldung brauchen. Das ist voreingestellt.
5. Die Verbindung testen: Domain, Zertifikat, App, Absender, Live-Status und die Sperre der Panel-Seiten.

Der Test kommt aus dem Heimnetz. Manche Router lassen den Aufruf der eigenen Domain von innen nicht zu. Dann
hilft nur ein Test am Handy über das Mobilfunknetz.

Die App legt im Nginx Proxy Manager nichts selbst an. Dessen Schnittstelle ist nicht für andere Programme
zugesagt: Von 2.12 auf 2.13 wurden Pflichtangaben für Zertifikate zu verbotenen. Außerdem müsste die App die
Zugangsdaten eines Kontos kennen, das alle deine Einträge ändern darf. Die Anleitung ist mit Version 2.17.1
geprüft.

`KNXVISU_TRUSTED_PROXIES` in den Einstellungen des Containers geht weiterhin und gilt zusätzlich.

## Zwei-Faktor-Anmeldung

Jeder schaltet sie unter „Mehr“ selbst ein. Danach braucht jede Anmeldung einen Code aus der Authenticator-App.
Jeder Code gilt einmal. Nach fünf falschen Codes ist das Konto 15 Minuten gesperrt. Die Uhren von Handy und Server
dürfen höchstens eine halbe Minute abweichen.

Handy verloren? Der Reihe nach:

1. Mit einem Ersatzcode anmelden. Die zehn Codes erscheinen beim Einschalten.
2. Ein anderer Admin schaltet sie unter „Benutzer“ aus.
3. In der Konsole des Containers: `knx-visu reset-2fa <Benutzername>`

## Wenn etwas falsch eingestellt ist

Direkt im Heimnetz über `http://<IP-des-Servers>:3004` geht die Anmeldung immer. Diese Einstellungen gelten
dort nicht. Alles zurücksetzen: in der Konsole des Containers `knx-visu reset-access` eingeben und den Container
neu starten.
