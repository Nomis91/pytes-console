# Pytes E-BOX Monitor

Die lokale Home-Assistant-Integration liest den Speicher Pytes E-BOX-48100R-C über dessen RS232-Konsole und einen Waveshare **RS232/485/422 TO POE ETH (B)** aus. Für die Einrichtung genügen die TCP-Adresse und der Port des Gateways. Die Integration fragt die Module standardmäßig alle 30 Sekunden ab und legt für jedes gemeldete Modul ein Home-Assistant-Gerät an. Der Treiber verwendet einen direkten TCP-Datenstrom und sendet ausschließlich lesende Pytes-Konsolenbefehle.

Home Assistant startet die erste Abfrage im Hintergrund. Bei aktivierten Details erscheint zuerst die gemeinsame Modulliste. Die nachfolgenden Einzelabfragen ergänzen fehlende Felder und die Zellwerte. Ab der nächsten Aktualisierung wechselt die Anzeige jeweils zum neuen Datensatz, ohne zwischenzeitlich die Details auszublenden. Die Messungen erfolgen nacheinander. Ein gemeinsamer Abfragezyklus bedeutet daher keine zeitgleiche Messung aller Zellen.

Bei einem Neustart oder einer unterbrochenen Verbindung kann die Karte eine ausdrücklich als gespeichert gekennzeichnete Übersicht mit Zeitstempel zeigen. Die Messwertsensoren erhalten ausschließlich Daten der laufenden Verbindung. Die Integration speichert die letzte Übersicht, die erlernten Wartezeiten und eine begrenzte Diagnosehistorie lokal pro Integrationseintrag. Eine andere Adresse oder ein anderer Port verwirft die Zuordnung. Beim Entfernen des Eintrags wird der Speicher gelöscht.

## Pytes-Karte im Dashboard

Ab Version 0.5.0 installiert der Marketplace die Karte **Pytes E-BOX Monitor** zusammen mit der Integration. Nach dem Neustart von Home Assistant das Dashboard im Browser neu laden und über **Bearbeiten → Karte hinzufügen → Pytes E-BOX Monitor** die Karte auswählen. Die Integration stellt das JavaScript selbst bereit. Es genügt auch folgende Karteneinstellung im YAML-Editor:

```yaml
type: custom:pytes-battery-card
```

Die Karte zeigt Gesamtwerte, Kommunikationsqualität, Hinweise und einen Vergleich der Module mit Temperaturen. Bei fehlenden Messwerten entfallen die davon abhängigen Berechnungen.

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
| Abfrage an Leistung anpassen | Aus | Ein / Aus |
| Intervall unter Last | 10 s | 10–300 s |
| Intervall bei Ruhe | 60 s | 10–300 s |
| Lastschwelle | 500 W | 50–100000 W |
| TCP-Verbindung offen halten | Aus | Ein / Aus |
| Rechnerische SOC-Reserve | 10 % | 0–99 % |

Die eingestellten Wartezeiten sind Untergrenzen. Bei einem Zeitlimit verdoppelt der Monitor die betroffene Wartezeit bis zur jeweiligen Obergrenze. Nach zehn stabilen Durchläufen berücksichtigt er die längste gemessene Antwortzeit mit 50 % Zuschlag und senkt erhöhte Wartezeiten um höchstens 20 % pro Schritt. Bei unveränderten Verbindungs- und Ausleseeinstellungen bleiben erlernte Werte nach einem Neustart erhalten. Der Optionsdialog zeigt die wirksamen Zeiten über den Eingabefeldern. Eine Benachrichtigung nennt die Anpassungen.

Bei adaptiver Abfrage zählt der Betrag der Gesamtleistung. Ab der Lastschwelle gilt das kürzere von Last- und Normalintervall, unter 50 W das längere von Ruhe- und Normalintervall. Dazwischen und bei unbekannter Leistung gilt das Normalintervall. Eine offene TCP-Verbindung ist für eine exklusiv genutzte Konsole vorgesehen. Nach einem Fehler verwendet der Monitor vorübergehend Einzelverbindungen.

Ein Zeitlimit überwacht den gesamten Abruf. Bei einem Verbindungsfehler versucht der Monitor nach einer Sekunde einen neuen Verbindungsaufbau. Fehlen Details, kann eine Folgeabfrage nach fünf Sekunden erfolgen. Nach drei fehlgeschlagenen oder unvollständigen Durchläufen beschränkt sich der Monitor bei aktivierten Details auf die Modulliste. Nach zwei erfolgreichen Übersichten versucht er wieder die vollständige Abfrage.

Auch bei ausgeschalteten Details liest jede Abfrage die Modulliste samt den darin enthaltenen Messwerten wie Spannung, Strom und Ladezustand. Bereits angelegte Detail- und Zellsensoren werden als unverfügbar angezeigt. IP-Adresse und TCP-Port lassen sich über **Neu konfigurieren** ändern. Baudrate und die übrigen RS232-Parameter werden am Gateway eingestellt.

Am Konsolengerät unter **Diagnose** zeigt **Gemeldete Module** die Anzahl der vom Master in der jüngsten Modulliste gemeldeten Module. **Kommunikationsstatus** unterscheidet drei Zustände.

- **Verbunden** – die Modulliste und alle angeforderten Detailabfragen liefern auswertbare Daten.
- **Eingeschränkt** – die Modulliste ist lesbar, aber mindestens ein gemeldetes Modul liefert keine Livewerte oder mindestens eine Detailabfrage blieb unvollständig. Bereits gelesene Messwerte bleiben verfügbar.
- **Unterbrochen** – die letzte Abfrage lieferte keine auswertbare Modulliste. Die Integration versucht es beim nächsten Abfrageintervall erneut.

Der Kommunikationsstatus enthält die Einrichtungszeit (`setup_ms`), die Zeit bis zur ersten gültigen Übersicht (`first_snapshot_ms`) und bis zur ersten vollständigen Abfrage (`first_complete_ms`). Alle drei Zeiten beginnen beim Einrichten des Integrationseintrags. Die Anzeige im Browser hat zusätzliche Ladezeiten. Weitere Attribute zeigen Abfragephase, Zyklusnummer seit dem Start, Messzeit der Übersicht, nächstes Intervall, wirksame Wartezeiten, gemessene Befehlszeiten und die Wiederverwendung einer TCP-Verbindung.

Die **Kommunikationsqualität** gibt den Anteil erfolgreicher Leseversuche über die letzten 24 Stunden in Minutenblöcken an. Wiederholungen zählen einzeln. Im Notbetrieb gilt eine vollständige Übersicht als erfolgreicher Leseversuch. Die Attribute enthalten Anzahl, Fehler, mittlere und längste Dauer in Millisekunden. Die Plausibilität der Messwerte wird getrennt beurteilt.

## Gesamtwerte und Modulabweichungen

Am Konsolengerät stehen **Gesamt-SOC**, **Gesamt-SOH** und **Batteriespannung im Mittel**. Jeder Wert ist das arithmetische Mittel der gemeldeten Module und erscheint, sobald alle Module den betreffenden Wert liefern. Für SOH verwendet der Monitor den BMS-Wert oder schätzt ihn aus dem Verhältnis von gemessener Kapazität zu Nennkapazität, begrenzt auf 100 %. Der **Gesamtladestatus** folgt dem mittleren Modulstrom und zeigt bei bis zu ±0,1 A **Ruht** an.

Der Diagnosesensor **Modulabweichungen** nennt bei einer bestätigten Abweichung die beiden Module mit dem niedrigsten und höchsten Wert. Der Monitor meldet eine Differenz ab 0,5 V Batteriespannung oder ab 10 Prozentpunkten SOC oder SOH, wenn dieselben Module in drei aufeinanderfolgenden Abrufen betroffen sind. Für jedes Merkmal müssen dabei Werte von allen gemeldeten Modulen vorliegen. Home Assistant zeigt einen Hinweis mit Link zum Konsolengerät. Drei unauffällige Vergleichsabrufe schließen die Meldung. Die Schwellen dienen der Beobachtung des Modulverbunds.

### Energie und Restzeit

Gesamtstrom und Gesamtleistung sind Summen der Modulwerte. Positive Leistung bedeutet Laden. Pro Modul schätzt der Monitor den Energieinhalt aus gemessener Kapazität in Ah und aktueller Spannung. Fehlt die gemessene Kapazität, verwendet er die Nennkapazität. Die nutzbare Energie reicht bis zur eingestellten SOC-Reserve, die freie Kapazität bis 100 %. Die Reserve verändert keine Einstellung des BMS. Ab 50 W schätzt der Monitor die verbleibende Zeit bei gleichbleibender Leistung bis zur jeweiligen Grenze. Verluste und Änderungen der Last oder der Ladestrategie sind in der Schätzung unberücksichtigt.

### Plausibilität und Hinweise

- Ab einem Sprung von 1 V, 5 °C oder 5 SOC-Prozentpunkten oder bei mehr als 100 mV Differenz zwischen der Summe aller 16 Zellen und der Modulspannung wiederholt der Monitor die Abfrage. Er übernimmt den zweiten Datensatz als Ganzes. Eine weiterhin abweichende Zellsumme führt zu einer Warnung und einer eingeschränkten Messung.
- Ab 2 A mittlerem Modulstrom im Betrag meldet der Monitor nach drei aufeinanderfolgenden Abrufen, wenn dieselben Module weniger als die Hälfte des mittleren Stroms in der gemeinsamen Richtung liefern.
- Die Zellanalyse betrachtet sieben UTC-Kalendertage. Eine Zelle fällt auf, wenn sie an mindestens zwei Tagen bei mindestens der Hälfte der Messungen um 30 mV oder mehr vom Median ihres Moduls abweicht. Pro Tag sind mindestens fünf vollständige, plausible Zellmessungen erforderlich.
- Der **Gesundheitswert** ist eine Orientierungshilfe. Vom mittleren SOH gehen für die größte Zellspreizung über 20 mV je 0,5 Punkte pro weiterem mV ab, maximal 25. Dazu kommen je ein Punkt pro Grad Temperaturspreizung über 5 °C und pro SOC-Prozentpunkt Spreizung über 3, jeweils maximal 15, sowie 10 Punkte bei ungleicher Lastverteilung. Die Attribute zeigen alle Abzüge. Bei fehlenden Eingangswerten oder unplausibler Zellsumme entfällt der Wert.
- Der Meldesensor am Hauptgerät bündelt Hinweise, Warnungen und kritische Ereignisse wie einen BMS-Systemfehler. Gleiche Meldungen erscheinen nur einmal. Sobald keine Meldung mehr vorliegt, verschwindet die Benachrichtigung. Die Integration liest ausschließlich Messdaten und greift nicht in die Schutzfunktionen ein.

## Updates

Der Marketplace meldet neue GitHub-Releases als verfügbare Updates. Bei einer manuellen Vorinstallation derselben Integration bleibt der vorhandene Eintrag nach dem Marketplace-Download bestehen. Updates können im Marketplace installiert werden. Wenn Home Assistant anschließend einen Neustart anzeigt, wird die neue Version beim Neustart geladen.

Für ein neues Release die Versionsnummer in `custom_components/pytes_console/manifest.json` erhöhen. Der Workflow prüft bei Änderungen das Protokoll und veröffentlicht von `main` eine GitHub-Version, sobald die Prüfungen erfolgreich waren und für diese Versionsnummer noch kein Release existiert.

## Lokale Tests

`python -m unittest discover -s tests -v` prüft Protokoll, Berechnungen und Überwachung mit Beispieldaten. `node --test tests/card.test.mjs` prüft die Karte mit simulierten Home-Assistant-Zuständen.
