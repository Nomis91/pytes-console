# Pytes E-BOX Monitor

Die lokale Home-Assistant-Integration liest den Speicher Pytes E-BOX-48100R-C über dessen RS232-Konsole und einen Waveshare **RS232/485/422 TO POE ETH (B)** aus. Für die Einrichtung genügen die TCP-Adresse und der Port des Gateways. Die Integration fragt die Module standardmäßig alle 30 Sekunden ab und legt für jedes gemeldete Modul ein Home-Assistant-Gerät an. Der Treiber verwendet einen direkten TCP-Datenstrom und sendet ausschließlich lesende Pytes-Konsolenbefehle.

Home Assistant startet die erste Abfrage im Hintergrund. Bis zur ersten gültigen Antwort sind die Messwerte unverfügbar. Bei mehreren Modulen stammen Spannung, Strom und Ladezustand vorrangig aus der gemeinsamen Modulliste. Die späteren Einzelabfragen ergänzen fehlende Felder. Zellwerte werden nacheinander gelesen.

Bei vollständigem Konsolenprompt kann der nächste Lesebefehl sofort folgen. Fehlen Details, plant der Monitor einmalig nach fünf Sekunden eine neue Abfrage mit eigener Verbindung. Der Kommunikationsstatus zeigt in den Attributen die Einrichtungszeit (`setup_ms`), die Zeit bis zur ersten gültigen Übersicht (`first_snapshot_ms`) und bis zur ersten erfolgreichen Abfrage aller angeforderten Befehle (`first_complete_ms`). Alle Zeiten beginnen beim Einrichten des Integrationseintrags.

## Pytes-Karte im Dashboard

Ab Version 0.5.0 installiert der Marketplace die Karte **Pytes E-BOX Monitor** zusammen mit der Integration. Nach dem Neustart von Home Assistant das Dashboard im Browser neu laden und über **Bearbeiten → Karte hinzufügen → Pytes E-BOX Monitor** die Karte auswählen. Die Integration stellt das JavaScript selbst bereit. Es genügt auch folgende Karteneinstellung im YAML-Editor:

```yaml
type: custom:pytes-battery-card
```

Über die Modulauswahl wechselst du zwischen den Akkus. Tippe auf einen Balken, um die Spannung der Zelle mit drei Nachkommastellen abzulesen. Blau und Gelb markieren die niedrigste und höchste Spannung im jeweils angezeigten Modul. Die Balken skalieren sich pro Modul, die Differenz Δ zeigt die Spannweite in Millivolt. Bei fehlenden Werten steht dort die Anzahl der verfügbaren Zellen. Die Freigaben zum Laden und Entladen stammen aus den MOSFET-Meldungen des BMS.

Mit `title` lässt sich die Überschrift setzen, mit `module` das Startmodul auswählen. Bei mehreren Konsolen wählst du mit `entity` einen Pytes-Sensor der gewünschten Konsole aus. Die Karte ordnet die Werte über die Entitätsregistrierung zu, auch nach Umbenennungen. Für die Zellanalyse muss die Option **Moduldetails und Zellwerte auslesen** aktiv sein.

## Anschluss

| Pytes Master · Console RJ45 | Waveshare · RS232 DB9 |
| --- | --- |
| Pin 3 · TX | Pin 2 · RX |
| Pin 6 · RX | Pin 3 · TX |
| Pin 4 · Signalmasse | Pin 5 · GND |

Die Pinzuordnung folgt der für die E-BOX-48100R-C getesteten [Pytes-Konsolenanbindung](https://github.com/oxynatOr/esphome-pytes_e_box#hardware-setup) und dem [Waveshare-DB9-Anschlussbild](https://www.waveshare.com/wiki/File:RS232-485-422_TO_POE_ETH_(B)_Test07.png). Das Kabel benötigt eine DB9-Buchse. Der Waveshare arbeitet als **TCP Server** mit transparentem Protokoll (**Protocol: None**), **115200 Baud**, **8 Datenbits**, **keiner Parität**, **1 Stoppbit** und **keiner Flusskontrolle**. `4196` ist der in der Waveshare-Anleitung verwendete Beispielport. Der Einrichtungsdialog akzeptiert den tatsächlich konfigurierten Port. [Waveshare-Handbuch](https://www.waveshare.com/wiki/RS232/485/422_TO_POE_ETH_(B))

## Einrichtung und Prüfung nach dem Anschluss

1. In Home Assistant unter **Einstellungen → Marketplace** das Repository `Nomis91/pytes-console` per GitHub-Link hinzufügen, die Integration herunterladen und Home Assistant neu starten.
2. Unter **Einstellungen → Geräte & Dienste → Integration hinzufügen** **Pytes E-BOX Monitor** auswählen. IP-Adresse und Datenport des Waveshare eingeben. Der Dialog prüft die Verbindung anhand einer auswertbaren BMS-Antwort.
3. Die Zahl der Module sowie Spannung, Strom, Ladezustand, Temperatur und Zellwerte mit der Ausgabe der Masterkonsole vergleichen. Die Zustände über mindestens zwei Abfragezyklen kontrollieren.

Zu den möglichen Entitäten gehören Messwerte für Module und Einzelzellen sowie vom BMS gemeldete Zustände, Kapazitätswerte und Identifikationsdaten. Firmwareabhängige Felder erscheinen erst, wenn die Konsole sie tatsächlich liefert. Bei einer Verbindungsstörung oder einem fehlenden Wert zeigt Home Assistant die betroffenen Entitäten als unverfügbar.

## Neue Module finden

Beim Start und bei jeder regulären Abfrage liest die Integration die vollständige Modulliste der Master-Konsole. Sobald der Master ein neues Modul meldet, erscheinen dessen Gerät und die verfügbaren Sensoren automatisch in Home Assistant, auch bei einer bereits eingerichteten Integration.

Für eine sofortige Suche unter **Einstellungen → Geräte & Dienste → Pytes E-BOX Monitor** das Konsolengerät **Pytes (Adresse:Port)** öffnen und unter **Konfiguration** auf **Nach neuen Modulen suchen** drücken. Der Knopf startet dieselbe lesende Abfrage und meldet, wenn die Modulliste nicht gelesen werden kann. Die Master-Konsole muss das neue Modul in ihrer Modulliste melden, damit Home Assistant es anzeigen kann.

## Kommunikation einstellen

Unter **Einstellungen → Geräte & Dienste → Pytes E-BOX Monitor** öffnet das Zahnrad am Integrationseintrag die Abfrageoptionen. Beim Speichern lädt Home Assistant den Integrationseintrag mit den neuen Werten. Bereits eingerichtete Einträge beginnen mit diesen Standardwerten.

| Einstellung | Standard | Einstellbereich |
| --- | --- | --- |
| Abfrageintervall | 30 s | 10–300 s |
| Wartezeit für den TCP-Verbindungsaufbau | 3 s | 1–15 s |
| Wartezeit für die Modulliste | 7 s | 1–30 s |
| Wartezeit pro Detailbefehl | 3 s | 1–15 s |
| Zeitlimit für alle Detailabfragen pro Durchlauf | 30 s | 5–120 s |
| Moduldetails und Zellwerte auslesen | Ein | Ein / Aus |

Die eingestellten Wartezeiten sind Startwerte. Bei einem Zeitlimit erhöht der Monitor die Wartezeit für den betroffenen Schritt bis zur Obergrenze in der Tabelle. Die nächste reguläre Abfrage öffnet eine neue TCP-Verbindung. Nach jeweils zehn vollständigen Abfragen nähert sich die Wartezeit wieder dem eingestellten Wert. Beim Neuladen beginnt der Monitor erneut mit den gespeicherten Werten. Über den Eingabefeldern zeigt Home Assistant die aktuell wirksamen Wartezeiten an. Erhöht der Monitor eine Wartezeit, erstellt er einen Hinweis in Home Assistant mit einem Link zum Konsolengerät, sobald dieses registriert ist.

Auch bei ausgeschalteten Details liest jede Abfrage die Modulliste samt den darin enthaltenen Messwerten wie Spannung, Strom und Ladezustand. Bereits angelegte Detail- und Zellsensoren werden als unverfügbar angezeigt. IP-Adresse und TCP-Port lassen sich über **Neu konfigurieren** ändern. Baudrate und die übrigen RS232-Parameter werden am Gateway eingestellt.

Am Konsolengerät unter **Diagnose** zeigt **Gemeldete Module** die Anzahl der vom Master in der jüngsten Modulliste gemeldeten Module. **Kommunikationsstatus** unterscheidet drei Zustände.

- **Verbunden** – die Modulliste und alle angeforderten Detailabfragen liefern auswertbare Daten.
- **Eingeschränkt** – die Modulliste ist lesbar, aber mindestens ein gemeldetes Modul liefert keine Livewerte oder mindestens eine Detailabfrage blieb unvollständig. Bereits gelesene Messwerte bleiben verfügbar.
- **Unterbrochen** – die letzte Abfrage lieferte keine auswertbare Modulliste. Die Integration versucht es beim nächsten Abfrageintervall erneut.

## Gesamtwerte und Modulabweichungen

Am Konsolengerät stehen **Gesamt-SOC**, **Gesamt-SOH** und **Batteriespannung im Mittel**. Jeder Wert ist das arithmetische Mittel der gemeldeten Module und erscheint, sobald alle Module den betreffenden Wert liefern. Für SOH verwendet der Monitor den BMS-Wert oder schätzt ihn aus dem Verhältnis von gemessener Kapazität zu Nennkapazität, begrenzt auf 100 %. Der **Gesamtladestatus** folgt dem mittleren Modulstrom und zeigt bei bis zu ±0,1 A **Ruht** an.

Der Diagnosesensor **Modulabweichungen** nennt bei einer bestätigten Abweichung die beiden Module mit dem niedrigsten und höchsten Wert. Der Monitor meldet eine Differenz ab 0,5 V Batteriespannung oder ab 10 Prozentpunkten SOC oder SOH, wenn dieselben Module in drei aufeinanderfolgenden Abrufen betroffen sind. Für jedes Merkmal müssen dabei Werte von allen gemeldeten Modulen vorliegen. Home Assistant zeigt einen Hinweis mit Link zum Konsolengerät. Drei unauffällige Vergleichsabrufe schließen die Meldung. Die Schwellen dienen der Beobachtung des Modulverbunds.

## Updates

Der Marketplace meldet neue GitHub-Releases als verfügbare Updates. Bei einer manuellen Vorinstallation derselben Integration bleibt der vorhandene Eintrag nach dem Marketplace-Download bestehen. Updates können im Marketplace installiert werden. Wenn Home Assistant anschließend einen Neustart anzeigt, wird die neue Version beim Neustart geladen.

Für ein neues Release die Versionsnummer in `custom_components/pytes_console/manifest.json` erhöhen. Der Workflow prüft bei Änderungen das Protokoll und veröffentlicht von `main` eine GitHub-Version, sobald die Prüfungen erfolgreich waren und für diese Versionsnummer noch kein Release existiert.

## Protokolltests

`python -m unittest discover -s tests -v` prüft das Konsolenprotokoll mit Beispieldaten.
