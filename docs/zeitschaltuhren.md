# Zeitschaltuhren

Unter „Verwaltung“ und „Zeitschaltuhren“ schaltest du Geräte zu einer Uhrzeit oder mit der Sonne. Nur Admins
sehen und ändern sie.

## Zeitzone und Standort

Die Zeitzone gilt für alle Zeitschaltuhren und alle Zeiten in der App. Sommer- und Winterzeit stellt die App
selbst um. Für Sonnenaufgang und Sonnenuntergang braucht sie den Standort des Hauses. Er bleibt auf deinem Server.

## Anlegen

1. „Zeitschaltuhr anlegen“ wählen, Namen und Tage festlegen.
2. Uhrzeit, Sonnenaufgang oder Sonnenuntergang wählen. Bei der Sonne gibt es eine Verschiebung in Minuten und auf
   Wunsch Grenzen, zum Beispiel „frühestens 07:00 Uhr“.
3. Geräte und Befehle wählen. Ein Knopf fügt alle übrigen Geräte derselben Art mit demselben Befehl hinzu.

Mit „Jetzt ausführen“ probierst du die gespeicherte Zeitschaltuhr aus. Der Haken davor schaltet sie ab, ohne sie
zu löschen.

## Gut zu wissen

- Läuft die App zur Schaltzeit nicht oder fehlt die KNX-Verbindung, wird nicht geschaltet und auch nichts
  nachgeholt. Der Fehler steht in der Liste und im Protokoll.
- „Vor jedem Befehl nachfragen“ gilt nicht für Zeitschaltuhren.
- Die App weiß nicht, ob jemand auf der Terrasse steht oder ein Fenster offen ist. Schutzfunktionen wie Windalarm
  und Aussperrschutz gehören in den KNX-Aktor.
- Schaltet dein HomeServer oder ein anderes Gerät dieselben Adressen nach Zeit, stelle eins von beiden ab.
