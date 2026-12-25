# Geräte aus Home Assistant einbinden

Läuft bei dir schon ein Home Assistant, übernimmst du seine Geräte in die App. Sie erscheinen neben den
KNX-Geräten, mit denselben Räumen, Grundrissen, Ansichten und Zeitschaltuhren. Home Assistant muss dafür
eingeschaltet bleiben.

## Zugangsschlüssel erstellen

Am besten bekommt die App in Home Assistant einen eigenen Benutzer ohne Administratorrechte:

1. In Home Assistant unter „Einstellungen“ und „Personen“ einen Benutzer „KNX-Visu“ anlegen und mit ihm anmelden.
2. Links unten auf den Namen klicken und den Reiter „Sicherheit“ öffnen.
3. Bei „Langlebige Zugangstoken“ auf „Token erstellen“ klicken und den Text kopieren. Er wird nur einmal gezeigt.

## Verbinden

1. In KNX-Visu „Verwaltung“ und „Home Assistant“ öffnen.
2. Adresse eintragen, zum Beispiel `http://192.168.1.50:8123`. Namen mit `.local` gehen im Container nicht.
3. Zugangsschlüssel einfügen, „Verbindung testen“, dann „Speichern und verbinden“.

## Geräte auswählen

„Geräte laden“ zeigt, was Home Assistant kennt. Wähle nur aus, was du in der App haben möchtest. Heißt ein Bereich
in Home Assistant wie ein Raum in der App, ist der Raum schon ausgewählt.

| In Home Assistant | In der App |
| --- | --- |
| Licht | Licht mit Helligkeit, Farbe und Farbtemperatur |
| Schalter, Ventilator | Schalter, nur Ein und Aus |
| Abdeckung | Jalousie oder Rollladen mit Position und Lamellen |
| Klima | Heizung mit Temperatur und Sollwert |
| Sensor, Binärsensor | Messwert, Fenster, Anwesenheit oder Alarm |
| Szene, Skript, Taste | Taste |

Schlösser, Kameras und Mediengeräte übernimmt die App nicht.

## Gut zu wissen

- Geräte, die Home Assistant selbst über KNX kennt, bindest du besser direkt über KNX ein. Dann hängen sie nicht
  von Home Assistant ab.
- Ist ein Gerät in Home Assistant nicht verfügbar, gilt sein Status nicht mehr als sicher, und Befehle werden
  abgelehnt.
- Rät Home Assistant den Zustand eines Geräts nur, zeigt die App keinen Status an.
- Ohne Verbindung wird nichts gesendet und nichts nachgeholt.
- Änderst du in Home Assistant die Entitäts-ID, findet die App das Gerät nicht mehr. Lösche es dann hier und
  wähle es neu aus.
- Der Zugangsschlüssel liegt verschlüsselt auf deinem Server und geht nie an den Browser.
