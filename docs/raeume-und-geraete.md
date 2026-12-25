# Räume und Geräte

Einrichten unter „Verwaltung“ und „Räume und Geräte“.

## Räume

Der Import eines ETS-Projekts übernimmt Gebäude, Etagen und Räume. Du kannst sie umbenennen, verschieben,
sortieren und ausblenden oder eigene anlegen. Löschst du einen Raum, bleiben seine Geräte ohne Raum erhalten.

## Geräte aus Vorschlägen anlegen

Mit „Vorschläge suchen“ fasst die App passende Datenpunkte zu Geräten zusammen. Funktionen aus der ETS sind
am genauesten. Ohne Funktionen entscheiden die Namen: „Küche Licht schalten“ und „Küche Licht Status“ werden
ein Gerät. Prüfe die Vorschläge, ändere Name oder Raum und lege die gewünschten an.

Ein Gerät lässt sich auch von Hand anlegen und jederzeit ändern. Es gibt Licht, Schalter, Jalousie oder
Rollladen, Heizung, Szene, Taster und reine Anzeigen.

### Farbiges Licht

Ein Licht nimmt zusätzlich eine Farbe (RGB oder RGBW in einer Gruppenadresse) und eine Farbtemperatur auf. Hat
jeder Farbkanal eine eigene Dimmadresse, legst du je Kanal ein eigenes Licht an.

### Heizung

Die Heizung verbindet gemessene Temperatur, Solltemperatur, Betriebsart und die Meldung, ob gerade geheizt wird.
Nur die gemessene Temperatur ist Pflicht. Die Solltemperatur muss eine absolute Temperatur sein (Typ 9.001).
Eine Sollwertverschiebung in Stufen kann die App nicht.

### Szenen und Taster

- **Szene:** Wähle die Gruppenadresse und die Szenennummer aus der ETS, 1 bis 64. Für jede Nummer legst du ein
  eigenes Gerät an. Die App schlägt Szenen nicht vor, weil die Nummern nicht im Projekt stehen. Sie ruft
  Szenen nur ab und speichert keine neuen.
- **Taster:** Sendet immer denselben Befehl, zum Beispiel „Alles aus“. Ob Ein oder Aus, legst du fest.

Beide stehen auf einer eigenen Seite „Szenen“ und auf Wunsch auf der Startseite. Sie haben keinen Status, die App
bestätigt nur „Gesendet“.

## Bedienen

- Antippen des Symbols schaltet. Antippen der Kachel öffnet Regler und Einzelheiten.
- Die Kachel zeigt nur, was der Bus meldet. Bis dahin steht dort „Wird ausgeführt“.
- Ohne Statusadresse steht dort „Keine Statusadresse“. Das Gerät lässt sich dann nur über die geöffnete Kachel bedienen.
- Nach einer Unterbrechung sind Werte als veraltet markiert, bis der Bus sie neu meldet.
- „Vor jedem Befehl nachfragen“ schützt zum Beispiel ein Garagentor vor versehentlichem Antippen.
- Meldet ein Fensterkontakt „offen“, obwohl das Fenster zu ist, hilft „Meldung umkehren“.

Wer welche Räume und Geräte sieht, legst du mit [Ansichten](benutzer-und-ansichten.md) fest.
