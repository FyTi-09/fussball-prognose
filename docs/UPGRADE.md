# Ausbau der Fußball-Prognose

Dieser PR implementiert die erste Qualitätsstufe: gepaarte Vergleiche, Zeitfenster-Auswertung, Wilson-Intervalle, Wochen-Bootstrap, atomare Archivspeicherung, Erststart-Fallback und vollständige Einflusszerlegung. Bestehende Modelle bleiben aktiv, bis neue Modelle prospektiv besser abschneiden.

## Weitere Arbeit (noch nicht implementiert)
- Quoten mit tatsächlichen Anbieter-/Abrufzeiten und festen Prognosehorizonten archivieren; historische CSV-Werte getrennt ausweisen.
- Rolling-Origin-Validierung mit mehreren unabhängigen Testperioden und Unsicherheitsintervallen bei Modellwahl.
- xG, Spielerqualität, Handicap- und Torquoten mit belastbarer Abdeckung erfassen; alternative Torverteilungen und ML-Modelle testen.
- Live-Ereignisse (Karten, tatsächliche Spielminute, xG), Quellenprüfung für KI und robuste Datenvalidierung.
- Prognoseverlauf, Datenqualitätsindex, Teamvergleich, Szenario-Simulator, Kicktipp-Risikostrategien; bestehendes Modell-Labor ergänzen.
- Frontend modularisieren, Service-Worker-Cache versionieren, Browser-/Integrationstests.

Keine unbestätigten Daten oder Leistungssteigerungen als produktiv deklarieren.
