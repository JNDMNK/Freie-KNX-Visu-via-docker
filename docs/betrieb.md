# Betrieb

## Passwort vergessen

In Unraid beim Container „Console“ öffnen und eingeben:

```sh
knx-visu reset-password <Benutzername>
```

Alle offenen Sitzungen dieses Benutzers enden dabei. Eine Zwei-Faktor-Anmeldung bleibt an, dafür gibt es
`knx-visu reset-2fa <Benutzername>`.

## Sicherung

Unter „Verwaltung“ und „Sicherung“ lädst du alles als eine Datei herunter: Räume, Geräte, Grundrisse,
Ansichten, Benutzer und Zugangsdaten. Die Datei ist mit dem Passwort verschlüsselt, das du dabei festlegst.
Ohne dieses Passwort lässt sie sich nicht mehr öffnen. Bewahre sie außerhalb des Servers auf.

Vor jeder Änderung am Datenbankaufbau legt die App selbst eine Kopie unter `/data/backups` an und behält die
letzten zehn. Dazu kommen die letzten fünf Stände vor einem Wiederherstellen.

## Wiederherstellen und umziehen

- **Früherer Stand:** Unter „Sicherung“ die heruntergeladene Datei oder eine Kopie vom Server wählen.
  Danach melden sich alle neu an.
- **Neuer Server:** Den Container dort starten und auf der ersten Seite statt eines neuen Kontos die
  Sicherungsdatei einspielen. Das geht nur direkt im Heimnetz.
- Eine ältere Sicherung passt die App von selbst an. Eine Sicherung aus einer neueren Version lehnt sie ab.

Startet die App nicht mehr, geht es auch von Hand: den Container stoppen, `knx-visu.db-wal` und
`knx-visu.db-shm` löschen und die Kopie als `knx-visu.db` ablegen. Dazu die Image-Version verwenden, mit der
die Kopie entstanden ist.

## Schlüssel für Zugangsdaten

Zugangsdaten wie die KNX-Schlüsseldatei sind in der Datenbank verschlüsselt. Der Schlüssel dafür liegt in
`/data/secret.key`. Wer den Ordner selbst kopiert, braucht ihn dazu. In der Sicherungsdatei ist er enthalten.
Fehlt er, musst du nur die Zugangsdaten neu eingeben.
Wer den Schlüssel getrennt von den Daten aufbewahren will, setzt `KNXVISU_SECRET_KEY` auf einen zufälligen
Text mit mindestens 32 Zeichen.

## Protokoll

Unter „Verwaltung“ und „Protokoll“ steht, wer wann was geschaltet hat, auch über Panels und Zeitschaltuhren. Einträge bleiben 90 Tage,
höchstens 20.000. Wandtaster fehlen darin, weil KNX nicht meldet, wer gedrückt hat.

## Sicherheit

- Der Container startet als root, um den Ordner an `PUID` und `PGID` zu übergeben. Danach läuft die App
  ohne root und ohne Sonderrechte.
- Nach fünf falschen Anmeldungen ist dieser Benutzername vom selben Gerät aus 15 Minuten gesperrt.
- Den Port der App nicht am Router freigeben. Wie es richtig geht, steht unter
  [Zugriff von außen](zugriff-von-aussen.md).
