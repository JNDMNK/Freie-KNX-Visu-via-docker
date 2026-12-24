# Betrieb

## Passwort vergessen

In Unraid beim Container „Console“ öffnen und eingeben:

```sh
knx-visu reset-password <Benutzername>
```

Alle offenen Sitzungen dieses Benutzers enden dabei.

## Daten und Sicherung

Alle Daten liegen im Ordner, der auf `/data` zeigt. Für eine vollständige Sicherung den Container
stoppen und den Ordner kopieren. Vor jeder Änderung am Datenbankaufbau legt die App selbst eine Kopie
unter `/data/backups` an und behält die letzten zehn.

Zum Zurückspielen den Container stoppen, `knx-visu.db-wal` und `knx-visu.db-shm` löschen und die Kopie
als `knx-visu.db` ablegen. Dazu die Image-Version verwenden, mit der die Kopie entstanden ist.

Zugangsdaten wie die KNX-Schlüsseldatei sind in der Datenbank verschlüsselt. Der Schlüssel dafür liegt in
`/data/secret.key` und gehört zur Sicherung dazu. Fehlt er, musst du nur die Zugangsdaten neu eingeben.
Wer den Schlüssel getrennt von den Daten aufbewahren will, setzt `KNXVISU_SECRET_KEY` auf einen zufälligen
Text mit mindestens 32 Zeichen.

## Sicherheit

- Der Container startet als root, um den Ordner an `PUID` und `PGID` zu übergeben. Danach läuft die App
  ohne root und ohne Sonderrechte.
- Nach fünf falschen Anmeldungen ist dieser Benutzername vom selben Gerät aus 15 Minuten gesperrt.
- Den Port der App nicht am Router freigeben. Für den Zugriff von außen einen Reverse Proxy mit HTTPS
  oder ein VPN verwenden.
