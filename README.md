# Fußball-Prognose

Ein privates Prognose-Tool für die 1. Bundesliga, die 2. Bundesliga und die 3. Liga, mit Live-Teil und KI-Einschätzungen.

## Was es macht

| Teil | Wie |
|---|---|
| Prognose pro Spiel | Dixon-Coles-Poisson-Modell, ein gemeinsames Modell für alle drei Ligen, neuere Spiele zählen stärker |
| Buchmacherquoten | football-data.co.uk (1./2. BL, kostenlos), The Odds API (alle Ligen, optional) |
| Zusatz-Einflüsse | Ruhetage und „nichts mehr zu spielen“ – nur aktiv, wenn der Rückwärtstest eine Verbesserung zeigt |
| Ergebnis-Tipp | wahrscheinlichster Spielstand innerhalb der wahrscheinlichsten Tendenz |
| Begründung je Tipp | Zerlegung der Prognose in Heimvorteil, Angriff und Abwehr beider Teams, Spielplan und Quoten (faire Aufteilung, Summe = Prognose), dazu Faktencheck mit Tabelle, Form, Heim-/Auswärtsbilanz, Elo und Ruhetagen |
| Kicktipp-Tipp | Spielstand mit den meisten erwarteten Kicktipp-Punkten (4 exakt / 3 Tordifferenz / 2 Tendenz, bei Remis keine Differenz-Punkte), wird eigens im Tab Treffer geführt |
| Pro Spiel außerdem | Über 2,5 Tore, beide treffen, zu Null, direkter Vergleich (letzte 6 Duelle inkl. Pokal) |
| Spieltag-Highlights | Spitzenspiel, klarster Favorit, offenstes Spiel, größte Abweichung Modell gegen Buchmacher |
| Tabellenprognose | 100.000 simulierte Restsaisons (im Browser live 10.000), Schwere des Restprogramms (Ø Elo der Gegner), Formtabelle der letzten 5 Spiele |
| Stärkewert / Form | Elo-Rating über alle drei Ligen |
| Tab Tippen | Tippzettel des nächsten Spieltags mit Kopier-Knopf, Tipps passend zur eigenen Punkteregel (Kicktipp, 3/2/1, eigene), Buchmacherquoten voll genutzt, Bonusfragen (Meister, Zonen, Torschützenkönig); fehlen noch Quoten, steht das deutlich darüber |
| Tab Statistik | je Liga: Tore pro Spiel, Heimsiege, Remis, Über 2,5, beide treffen (jeweils gegen den Schnitt der 5 Vorjahre), häufigste Ergebnisse, Tore nach Spielminute, Serien, Torjäger, Heim- und Auswärtstabelle |
| Tab Treffer | eingefrorene Prognosen (vor Anpfiff gespeichert), Rückwärtstest über drei Spielzeiten, Liste getesteter Ideen (eingebaut / verworfen), Links zum Selbst-Nachprüfen |
| KI | Google News (RSS) → Gemini (kostenlos) oder Ollama lokal: Infos mit Quellenlink, eigener KI-Tipp, Vorschau |
| Live | die Seite holt während der Spiele jede Minute die Stände von OpenLigaDB und rechnet Siegchancen, Tabelle und Tabellenprognose im Browser neu |

## Aufs Handy (oder den PC) holen

1. <https://fyti-09.github.io/fussball-prognose/> öffnen (oder den QR-Code scannen)
2. Oben auf **⬇ App** tippen: Android und PC installieren direkt, das iPhone zeigt eine Anleitung in 3 Schritten
3. Fertig – die App aktualisiert sich selbst und zeigt ohne Internet den letzten Stand

## Lokal ausführen

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python run.py
python -m http.server 8765 --directory site
```

Dann <http://localhost:8765> öffnen.

Weitere Aufrufe:

| Befehl | Wirkung |
|---|---|
| `run.py --backtest` | Rückwärtstest erzwingen (läuft sonst automatisch alle 7 Tage) |
| `run.py --ohne-ki` | KI-Teil auslassen |
| `run.py --nur-ki` | nur den KI-Teil ausführen |

## Tests

```powershell
.\.venv\Scripts\pip install pytest
.\.venv\Scripts\python -m pytest tests -q
```

Geprüft wird u. a.: Kicktipp-Punkteregel, erwartete Punkte und Tipp-Auswahl, Wahrscheinlichkeiten,
Mischen mit Quoten, Saisonwechsel, Tabellenprognose, dass der Rückwärtstest nicht in die Zukunft
schaut, dass eingefrorene Prognosen nach Anpfiff unverändert bleiben und dass die Webseite
(Tab Tippen) exakt dieselben Tipps rechnet wie Python (braucht Node.js). Läuft auch vor jedem
automatischen Lauf auf GitHub.

## Getestet und verworfen

Rückwärtstest 2023–2025, 1./2. Bundesliga, 1.836 Spiele, Kicktipp-Punkte pro Spiel (Stand heute 1,342):

| Idee | Ergebnis |
|---|---|
| Über/Unter-2,5-Tore-Quoten für die Ergebniswahl | 1,331 – kein Gewinn |
| Schüsse aufs Tor für die Teamstärke (A. Heuer, Grundlage von Kickform), Anteil 30–100 % | 1,336 bis 1,345 – im Zufallsbereich |
| Mehr als 100.000 Simulationen der Restsaison | ändert die Prozente um weniger als 0,3 Punkte, kostet ein Vielfaches an Rechenzeit |

Einzelne Spiele werden nicht simuliert, sondern exakt aus der Ergebnis-Matrix berechnet.

## Optionale Schlüssel

Als Umgebungsvariablen oder als GitHub-Secrets. Ohne Schlüssel läuft alles, nur ohne den jeweiligen Zusatz.

| Variable | Wofür | Anbieter |
|---|---|---|
| `GEMINI_API_KEY` | KI-Auswertung in der Cloud | Google AI Studio (kostenlos) |
| `ODDS_API_KEY` | aktuelle Quoten aller drei Ligen | the-odds-api.com (kostenlos, 500 Abrufe/Monat) |
| `API_FOOTBALL_KEY` | Verletzungen und Sperren | api-football.com (kostenlos, 100 Abrufe/Tag) |

## Aufbau

```
run.py                 ein kompletter Lauf
prognose/
  config.py            Ligen, Regeln, Einstellungen
  daten.py             OpenLigaDB laden
  modell.py            Dixon-Coles-Modell
  vorhersage.py        Training, Prognose, Tipp, Begründung
  einfluesse.py        Ruhetage, Motivation
  quoten.py            Buchmacherquoten
  backtest.py          Rückwärtstest, wählt Einflüsse und Quoten-Gewicht
  simulation.py        Tabellenprognose
  elo.py               Elo-Rating
  ki.py                Nachrichten + KI
  verletzungen.py      API-Football
  archiv.py            eingefrorene Prognosen, Trefferquote
  statistik.py         Vergleichszahlen der Vorjahre für den Tab Statistik
site/                  statische Webseite (index.html, app.js, style.css)
data/                  Archiv, KI-Ergebnisse, Einstellungen, Zwischenspeicher
.github/workflows/     automatische Läufe und Veröffentlichung
ki_lokal.ps1           KI-Teil auf dem eigenen PC mit Ollama
```


## Stichtagsauswertung und Oberfläche

Im Bereich **Treffer → Prognose-Zeitpunkte** sind 72- und 24-Stunden-Stände separat sichtbar. Ein Stichtag wird nur dann gespeichert, wenn tatsächlich zwischen 78 und 72 bzw. 30 und 24 Stunden vor Anpfiff ein Rechenlauf stattgefunden hat. Der jeweils jüngste gültige Stand wird gehalten. Alte Archive werden nicht rückwirkend ergänzt. Die Trefferkennzahlen vergleichen ausschließlich Spiele, für die beide Stichtage vorliegen. Die Abdeckung zeigt auch unvollständige Fälle. Bei weniger als 30 Paaren ist die Stichprobe ausdrücklich vorläufig.

Das Prognosemodell und die vorhandene Punkteregel werden durch diese Änderung nicht modifiziert. Das Archiv wird atomar geschrieben; die Oberfläche behandelt fehlende Daten, schnelle Ligawechsel und Offline-Status explizit. Die Farben, Navigation und Abstände wurden für helle und dunkle Darstellung überarbeitet.


## Dashboard 2.0

Die App startet mit einer Ligaübersicht: Spieltag-Fortschritt, Live-Spiele, kommende Prognosen, echte Trefferquote und die ersten fünf Tabellenplätze. Auf dem Desktop gibt es eine feste Seitenleiste, mobil eine kompakte Navigation mit zusätzlichem Analyse-Menü. Spiele können nach Spieltag, Status und Vereinsname gefiltert werden. Der direkte Sprung vom Dashboard öffnet die vollständige Spielanalyse. Das bisherige Modell und sämtliche Detailansichten bleiben erhalten.


## Scoreboard 3

Die Hauptnavigation besteht aus Spiele, Tippcenter, Tabelle und Analyse. Die Spielübersicht zeigt nur Spielstand bzw. Tipp, Mannschaften, Uhrzeit und 1X2-Wahrscheinlichkeiten. Jede Partie öffnet eine eigene Detailansicht mit einzeln aufklappbaren Analysen. Tabelle, Saisonprognose und Form werden separat gewählt. Die Analyse bündelt Trefferquote, Mannschaften und Statistik. Modell, Archive und Datenquellen bleiben unverändert.


## Prognoselabor und Qualitätsmonitor

Unter Analyse werden Datenabdeckung, echte Kicktipp-Stichtage (168/72/48/24/6/1 Stunden vor Anstoß) und gepaarte Modellvergleiche angezeigt. Experimente: Dixon-Coles und bestehendes Ensemble, Marktgewicht 40/60/80/100 %, volle dynamische Gamma-Poisson-/Negativbinomial-Matrizen (90/180 Tage) und xG-Matrixvarianten (nur 1./2. BL bei verfügbarem xG). Kandidaten laufen prospektiv parallel, ohne den produktiven Tipp zu ersetzen. Der 95%-Bereich der Punktedifferenz ist deskriptiv, keine Freigaberegel; mindestens 300 gepaarte Spiele und eine getrennte Folgeprüfung sind erforderlich.

Quotenarchiv: tatsächliche Abrufzeit bleibt bei Cache-Nutzung erhalten. Markt-Konsens aus vollständigen, entmarginierten Anbieterquoten läuft als experimentelle Variante; das bisherige produktive Quotenverfahren bleibt unverändert. Die bisherige historische 1X2-Basis bleibt erhalten. Neu erhobene Aufstellungen und KI-Daten dienen weiterhin als Zusatzinformationen. Das Tippcenter zeigt im Spiel-Detail erwartete Punkte, exakte Chance und alternative Tipps.

### Weitere geplante Forschung (noch nicht produktiv)
- Mehrmarkt-Kalibrierung (Totals, Handicap, BTTS), historische Quotenzeitpunkte und Walk-forward über mehrere unabhängige Saisons.
- Spieler-/Trainer-/Transferdaten und taktische Faktoren als zeitlich versionierte Merkmale; Datenzugang und Lizenz prüfen.
- Hierarchische Bayes-, bivariate Poisson- und ML-Kandidaten nach unabhängiger Validierung; Tipprunden-Rangstrategie nur mit tatsächlichen Teilnehmerdaten.
- Browser-/Gerätetests, Live-Kalibrierung, Abhängigkeits- und Mehrfachtestkorrekturen.

Weitere aktive Forschungskandidaten: bivariate Poisson-Matrizen (gemeinsame Komponente 0,1/0,2 Tore) und 1X2 plus Over/Under 2,5 via iterativer Matrixkalibrierung, sofern echte Fixtures-Torquoten vorliegen. Historische Öffnungs-/Schlussfelder werden getrennt eingelesen (noch keine stichtagsgenaue historische Evaluation). Bestätigte Startelf wird mit Vor-Anpfiff-Zeit archiviert. Das Tippcenter erlaubt erwartete Punkte, wahrscheinlichste Tendenz oder exaktes Ergebnis als persönliche Strategie; die Standardstrategie bleibt unverändert.

Der Rückwärtstest maskiert Ergebnisse, die zum gemeinsamen Wochen-Stichtag noch nicht verfügbar waren, für die Prognose-Merkmale. Das behebt einen möglichen Blick auf frühere Partien derselben Woche. Historische Spielplanstände und tatsächliche Veröffentlichungszeitpunkte der CSV-Quoten bleiben unbekannt. Marktphasen und der Mehrmarkt-Kandidat werden beim nächsten Backtest auf identischen Testspielen separat ausgewertet.

## Tippoptimierung 4.1
Validierungsversion 4 erzwingt einen erneuten produktiven Backtest. Die ligaweise Punkteoptimierung vergleicht marktfreie, gemischte, bivariate, dynamische und Mehrmarkt-Torverteilungen gegen den Standardtipp auf identischen Spielen. Kandidaten werden nur anhand der früheren Optimierungssaisons ausgewählt (mindestens 250 gepaarte Spiele, mindestens 50 je Saison, in keiner Saison negativer Vorteil, mindestens 0,025 zusätzliche Punkte pro Spiel im Mittel). Die spätere Saison wird erst danach ausgewertet. Da die historische Testsaison schon betrachtet wurde, bleibt die Auswahl experimentell; das aktive Tippverfahren wird nicht durch diese Auswahl ersetzt. Die Analyse zeigt Stichprobengrößen und Punktedifferenzen. Bei Quellenausfällen werden nur echte, zeitlich gültige Quoten aus dem Archiv mit identischem Anstoß verwendet, niemals rückdatierte Werte. Leere Odds-API-Antworten werden ebenfalls zwischengespeichert, um unnötige Abrufe zu vermeiden.

## 4.2 Fehlerdiagnose und Modellübereinstimmung
Die Analyse zeigt Punktekategorien, Tendenz-Konfusionsmatrix, Kalibrierung der tatsächlich empfohlenen Tendenz und des exakten Ergebnisses, erwartete vs. tatsächliche Punkte (nur neu archivierte Werte), letzte 30 vs. vorherige 30 Spiele und Überraschungen. Quellengruppen sind beschreibend, kein kausaler Vergleich. Einzelspiele zeigen die Übereinstimmung verwandter Testmodelle, nicht eine neue Trefferchance. Ein gleichgewichtetes Familienensemble wird separat archiviert. Startelf-Kontinuität wird ausschließlich anhand tatsächlich vor Anpfiff beobachteter Aufstellungen berechnet; kein künstlicher Spielerstärke-Effekt. Aufstellungsabrufzeit wird nach Empfang erfasst. Der produktive Standardtipp bleibt unverändert.

## 4.3 Handicap und Torverteilung
Football-Data (`notes.txt`: AHh, AvgAHH, AvgAHA) liefert zusätzliche historische bzw. Fixtures-Handicap-Felder, sofern vorhanden. Ganz-, Halb- und Viertellinien werden anhand erwarteter Gewinn-/Verlustanteile einschließlich Push modelliert. Eine Entropie-Kalibrierung passt die Matrix gleichzeitig an 1X2, Handicap und ggf. Über/Unter 2,5 an; widersprüchliche Vorgaben werden verworfen. BTTS wird mathematisch unterstützt, derzeit aber nicht aus einer realen Quelle bezogen. Zwei Temperatur-Kandidaten vergleichen schärfere/flachere Torverteilungen bei gleichbleibenden Tendenzwahrscheinlichkeiten. Validierungsversion 5 startet einen neuen historischen Vergleich, die produktive Auswahl bleibt unverändert. Keine zusätzlichen API-Kosten aktiviert; tatsächliche Handicap-Abdeckung hängt von den gelieferten Daten ab.

## 4.4 Hierarchische Mannschaftsstärken
Ein zusätzlicher approximativer Empirical-Bayes-Kandidat (150 Tage Halbwertszeit) kombiniert Liga-Basisraten, gegnerbereinigte Angriff-/Gegentor-Raten, konservativ geschrumpfte Vorinformation aus anderen Ligen und Gamma-Poisson-/Negativbinomial-Unsicherheit. Kein vollständiger gemeinsamer Bayes-Posterior, keine behauptete exakte Ligastärke-Übersetzung. 50/100%-Matrizen, jeweils mit Marktanpassung falls verfügbar, laufen prospektiv parallel und in der ligaweisen historischen Punkteprüfung; das produktive Modell wird dadurch nicht automatisch ersetzt. Im Spieldetail sind effektive Spielgewichte und Transferprior sichtbar. Die Kicktipp-Erwartungsrechnung wurde algebraisch vektorisiert (gleiche Punktelogik, Tests gegen vollständige Ergebnissummen). Validierungsversion 6 aktualisiert den Rückwärtstest.

## 4.5 Adaptive Gewichtung im Testbetrieb
Fester Vergleichssatz (Basis, dynamisch90, hierarchie150, bivariat10), je Liga und Marktverfügbarkeit separat. Nur echte archivierte Vor-Anpfiff-Tipps auf identischen, abgeschlossenen Spielen der letzten 365 Tage; Halbwertszeit 180 Tage. Mindeststichprobe 50 Spiele, Shrinkage mit 100 Prior-Spielen, Standardanteil mindestens 50 %. Gewichte sind heuristisch und werden mit jedem Lauf neu aus den zulässigen vergangenen Ergebnissen berechnet. Die resultierende vollständige Torverteilung wird als `adaptiv_v1` im Labor gespeichert und unabhängig mit dem Standard verglichen. Keine neue Modellfreigabe, kein erneuter historischer Backtest allein für dieses Modul. Der Qualitätsmonitor zeigt auch bei unzureichenden Daten den Lernstand.

## 4.6 Personal- und ML-Forschung
Das Personalmodell lernt regularisierte Poisson-Offsets aus tatsächlich vor Anpfiff archivierten Startelf-Daten und Basisraten. Spieler, Trainer, Formation und vorhandener Schiedsrichter sind Merkmale; mindestens 200 Spiele, mindestens acht Beobachtungen je Merkmal und begrenzte Anpassungen. Keine kausalen Spielerwerte, keine rückwirkend erfundenen Aufstellungen. CatBoost/XGBoost werden optional installiert und auf identischen marktfreien historischen Merkmalen getestet; Ausfälle werden im Qualitätsmonitor ausgewiesen. Keine automatische Produktivfreigabe. Transferregister, Wetterdaten, tatsächliche Teilnehmer-Ranglisten und vollständige Live-Ereignisdaten bleiben externe Datenabhängigkeiten.

Ergänzend: Vorab festgelegte Freigabeprüfung für adaptiv_v1 ab 28.12.2026 UTC, zwei Phasen mit fester Grenze nach 180 Tagen, jeweils 150 Spiele und 20 Kalenderwochen, konservative Wochen-Cluster-Untergrenze. Das Ergebnis ist ein Prüfhinweis, kein automatischer Modellwechsel. Beobachtete Trainerwechsel werden angezeigt; Live-Minutenquelle und verfügbare Kartenereignisse werden ausgewiesen, ohne ungetestete Kartenkorrektur. Lokaler Ein-Spiel-Duellrechner mit manuell eingegebenem Rivalentipp und Rückstand (Überholchance plus halbe Gleichstandschance). Keine Teilnehmerdaten werden übertragen; keine vollständige Ranglistenoptimierung.

## 4.7 · Vergleich und Szenarien

- **Tabelle → Prognose → Saison-Simulator** übernimmt mehrere Ergebnisse lokal. Eine erneute Eingabe ersetzt das Ergebnis derselben Partie. Die übrigen Spiele werden 10.000-mal simuliert. Die veröffentlichte Prognose bleibt unverändert. Bei einem Ansichtswechsel gehen Eingaben verloren.
- **Analyse → Mannschaften** vergleicht zwei Teams. Die gewichteten xG- und xGA-Mittel stammen aus dem 11footy-Cache (CC BY-NC 4.0). Das experimentelle Modell schätzt Angriff und Abwehr gemeinsam per Ridge-Regression mit getrennten Heim- und Gastmittelwerten. Mindestumfang sind sechs Spiele und drei zeitgewichtete Spiele im letzten Jahr.
- **Spieldetails** zeigen gespeicherte Rechenläufe und echte Stichtage. Jeder verfügbare Datenbereich zählt 25 Prozentpunkte. Der Index misst weder Aktualität noch Prognosegenauigkeit.
- **Live-Rechner** verwendet bei passender Spielminute und passendem Ergebnis gemeldete Karten und xG, sofern die Fixture-Antwort sie enthält. Die Restzeit kann manuell korrigiert werden. Der Rechner gewichtet die bedingte Resttorverteilung neu. Die Faktoren bleiben zwischen 0,25 und 3. Es gibt keine automatische taktische Erkennung oder garantierte Nachspielzeit.
- **Analyse** vergleicht den Standardtipp je Alternative auf identischen Spielen. Der strenge Marktvergleich benötigt bei 72, 24, 6 und 1 Stunde jeweils einen dokumentierten Abruf spätestens zum gespeicherten Stand und passende Wahrscheinlichkeiten. Historische CSV-Quoten allein erfüllen diese Bedingung nicht.
- Neue KI-Meldungen erfordern eine wortgleiche Schlagzeile mit passender Teamzuordnung. Eine inhaltliche Überprüfung von Originalartikeln und frei generierten Vorschauen steht aus.

### Testbericht für die Saison 2025/26

Optimierung auf 2023/24 und 2024/25. Der erneute historische Lauf über 992 Spiele ergab 1,370 Punkte je Spiel für die Endprognose, 1,380 für das Tippcenter und 1,226 für den festen Heimtipp 2:1. Die Testsaison ist bereits bekannt. Die Ergebnisse eignen sich zur Kontrolle, eine unabhängige Bestätigung steht aus.

| Liga | Spiele | Tippcenter | CatBoost | XGBoost | Ensemble 50/50 |
|---|---:|---:|---:|---:|---:|
| Bundesliga | 306 | 1,415 | 1,425 | 1,353 | 1,376 |
| 2. Bundesliga | 306 | 1,408 | 1,255 | 1,229 | 1,239 |
| 3. Liga | 380 | 1,329 | 1,329 | 1,295 | 1,316 |

Die ML-Varianten arbeiten ohne Marktquoten. Das Tippcenter nutzt verfügbare Quoten. Der Vergleich beschreibt die Leistung des jeweiligen Gesamtsystems.

Der zusätzliche xG-Wochenvergleich umfasst 294 gemeinsame Bundesliga-Partien in 33 Wochenblöcken. Gegenüber xG120 steigen die Punkte von 1,429 auf 1,469. Das näherungsweise 95%-Intervall der Differenz mit Wochenclustern beträgt −0,0265 bis +0,1082. Der Log-Loss steigt von 0,9799 auf 0,9826. Im Cache fehlen für die 2. Bundesliga passende historische Werte. Eine Freigabe lässt sich daraus nicht ableiten.

Der nächste reguläre Lauf aktualisiert die Auswertung auf Version 8.

## 4.8 · Überprüfbare Qualitätsziele

Unter Analyse zeigt die Datenprüfung, welche der drei ML-Vergleiche abgeschlossen sind, wie viele Spiele in den nächsten 72 Stunden Marktquoten haben und für wie viele Saisonspiele xG vorliegen. Die Integration prüft alle drei ML-Ergebnisse. Der stündliche Lauf kann bei einem Ausfall der Forschungsmodelle weiterhin Tipps veröffentlichen.

Für den exakten Spielstand wird eine Mischung aus Dixon-Coles und der dynamischen 90-Tage-Matrix auf früheren Spielzeiten nach dem Log-Loss der Torverteilung ausgewählt. Getestet wird auf dem jüngsten abgeschlossenen Jahr. Die Mischung bleibt experimentell.

API-Football kann die xG-Abdeckung aller drei Ligen ergänzen. Nach den Live-Abfragen wird innerhalb des bestehenden Tageslimits eine Sammelabfrage für bereits zugeordnete Begegnungen versucht. Voraussetzung sind Status FT, passender Anpfiff, identischer Endstand und zwei verfügbare xG-Werte. Der historische Vergleich verwendet weiterhin den getrennten 11footy-Datensatz. Ab Minute 90 pausiert die Anzeige der Live-Siegchancen bis zur Bestätigung des Ergebnisses. Die Restzeit für Szenarien muss dann manuell gewählt werden.

Für einen belastbaren Modellwechsel sind vollständige Zeitnachweise und neue, unabhängige Spiele erforderlich. Fehlende Daten, die 200 Trainingsspiele für das Personalmodell und die beiden Prüfphasen des adaptiven Modells werden getrennt von technischen Tests bewertet.
