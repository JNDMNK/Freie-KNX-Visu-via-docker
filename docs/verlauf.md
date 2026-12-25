# Verlauf und Diagramme

Die App zeichnet von selbst auf, was Messgeräte melden: Temperatur, Luftfeuchte, Wind, Helligkeit, Zähler und
andere Zahlenwerte. Einzurichten ist nichts. Jeder Benutzer sieht nur den Verlauf der Geräte aus seinen Ansichten.

Tippe auf das Gerät, dann erscheint das Diagramm für Tag, Woche oder Jahr. Mit den Pfeilen gehst du vor und zurück.
Tippe oder ziehe im Diagramm, um einen Zeitpunkt abzulesen. „Als Tabelle“ zeigt die Zahlen. Die ersten Werte
erscheinen nach etwa zehn Minuten.

## Zähler

Bei Geräten der Art „Zähler“ mit Zählerstand, zum Beispiel in kWh oder m³, zeigt die App den Verbrauch je Stunde, Tag
oder Monat. Zeigt der Zähler eine Leistung wie W, erscheint eine Linie.

## Gut zu wissen

- Ohne KNX-Verbindung wird nichts aufgezeichnet, das Diagramm hat dort eine Lücke. Der Verbrauch eines Zählers aus
  dieser Zeit zählt beim nächsten gemeldeten Stand mit.
- Werte in Schritten von zehn Minuten bleiben 40 Tage, Stundenwerte dauerhaft. Ein Messgerät braucht im Jahr etwa
  ein Megabyte.
- Der Verlauf liegt in der Datenbank unter `/data` und ist in der Sicherung enthalten.
- Bekommt ein Datenpunkt eine andere Gruppenadresse oder einen anderen Datentyp, beginnt sein Verlauf neu.
- Auf Wandpanels unter `/panel` gibt es keine Diagramme.
