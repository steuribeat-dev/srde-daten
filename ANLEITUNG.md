# SRDE-Datenabruf mit GitHub Actions – Einrichtung

Dauer: ca. 30–60 Minuten. Kosten: für ein privates Repository mit dieser Nutzung in der Regel kostenlos.
Ihr EODHD-API-Schlüssel wird nur in GitHub als verschlüsseltes «Secret» hinterlegt – nie im Code, nie im Chat.

## 1. GitHub-Konto
Falls noch nicht vorhanden: auf https://github.com ein Konto eröffnen (Zwei-Faktor-Anmeldung einschalten).

## 2. Privates Repository anlegen
1. Oben rechts «+» → «New repository».
2. Name: `srde-daten`. Sichtbarkeit: **Private**. «Add a README» nicht anhaken.
3. «Create repository».

## 3. Dateien hochladen
1. Im neuen Repository auf «uploading an existing file» klicken.
2. Den **Inhalt** des entpackten Ordners `srde-daten` hineinziehen: `srde_abruf.py`, `ANLEITUNG.md`, den Ordner `data` und den Ordner `.github`.
   Hinweis: Der Ordner `.github` ist auf dem Mac versteckt. Im Finder mit **Cmd + Shift + .** sichtbar machen.
   Falls der Upload den Ordner `.github` nicht übernimmt: «Add file» → «Create new file», als Namen
   `.github/workflows/srde_abruf.yml` eintippen und den Inhalt der gleichnamigen Datei hineinkopieren.
3. «Commit changes».

## 4. API-Schlüssel als Secret hinterlegen
1. Im Repository: «Settings» → «Secrets and variables» → «Actions».
2. Reiter «Secrets» → «New repository secret».
3. Name: `EODHD_API_KEY`, Wert: Ihr EODHD-Schlüssel → «Add secret».

## 5. Optional: Fundamentaldaten
Nur wenn Ihr EODHD-Abo Fundamentaldaten enthält (im EODHD-Konto unter Ihrem Plan ersichtlich):
«Settings» → «Secrets and variables» → «Actions» → Reiter «Variables» → «New repository variable»:
Name `FUNDAMENTALS`, Wert `true`. Ohne diese Variable werden nur Kursdaten geladen.

## 6. Erster Testlauf
1. Reiter «Actions». Falls GitHub fragt, Workflows aktivieren.
2. Links «SRDE Datenabruf» → rechts «Run workflow» → «Run workflow».
3. Nach 1–3 Minuten erscheint ein grüner Haken. Im Ordner `data` liegen dann:
   - `kennzahlen.csv` – eine Zeile pro Titel mit Kurs, 50/200-Tage-Schnitt, Abständen, Renditen 3/6/12 Monate, Schwankung, Liquidität, Warnungen
   - `status.json` – Handelstag, Anzahl aktueller Titel, veraltete Titel, Split-Warnungen, Fehler
   - `historie/` – Kurshistorie pro Titel (ca. 14 Monate)
4. Roter Fehler? Auf den Lauf klicken, die Meldung kopieren und im Chat schicken (der Schlüssel erscheint dort nicht).

## 7. Danach läuft es automatisch
Werktags um 17:45 UTC (18:45 Uhr Zürich im Winter, 19:45 Uhr im Sommer). Bei einem Fehler schickt GitHub
eine E-Mail an Ihre GitHub-Adresse (Einstellung unter «Settings» → «Notifications» → «Actions»).

## 8. Verbindung zur Montags-Rangliste
Schicken Sie im Chat Ihren GitHub-Benutzernamen und den Repository-Namen (z. B. `ihrname/srde-daten`).
Die wöchentliche Rangliste liest dann die Kursdaten aus `data/kennzahlen.csv` statt aus Webquellen.

## 9. Grossbritannien, Italien und USA (seit Dezember 2026)
- Europa (`srde_europa.py`) umfasst neu auch London (.LSE). Mailand (.MI) bleibt ausgeschlossen: EODHD lieferte im Test
  vom 24.12.2026 für keinen italienischen Titel Kurse. Londoner Kurse sind in Pence
  (Währung «GBX», fx_chf = GBP/CHF ÷ 100); ein Kursziel in Pfund wird in Pence umgerechnet und in
  `status_europa.json` unter «hinweise» vermerkt.
- USA (`srde_usa.py`, Workflow «SRDE Datenabruf USA», werktags 22:15 UTC nach US-Börsenschluss):
  S&P 500, Titel als KÜRZEL.US, Kurse in USD. Dateien `data/kennzahlen_usa.csv`, `data/status_usa.json`,
  `data/historie_usa/`. Probelauf mit wenigen Titeln: Umgebungsvariable `MAX_TITEL`.
- Der Workflow «EODHD Test» prüft zusätzlich London, Mailand, USA und die Indizes S&P 500 und FTSE MIB.

## 10. Punkte aus EODHD-Daten (Parallelbetrieb ab Dezember 2026)
- `srde_punkte.py` berechnet für alle Titel (Schweiz, Europa inkl. London, USA) die Punktzahl 0–100 nur aus den
  Kennzahldateien: Qualität 30 % (Eigenkapitalrendite, Marge, Verschuldung, Free Cashflow), Bewertung 25 %
  (erwartetes KGV, EV/EBITDA, Dividendenrendite, je Branche), Gewinndynamik 25 % (Schätzungsänderung 90 Tage,
  erwartetes Gewinnwachstum), Kurstrend 20 % (wie Sonntags-Rangliste). Perzentilränge je Markt.
- Ergebnis: `data/punkte.csv` (Teilpunkte, Punkte, Rang, `fundamental_ok` mit Grund) und `data/status_punkte.json`.
- Workflow «SRDE Punkte» läuft automatisch nach jedem Datenabruf; zusätzlich um 03:30 UTC als Rückfall.
- Im Parallelbetrieb ist die Punktzahl der Sonntags-Rangliste weiter massgebend; die Rangliste zeigt die Abweichungen.

## 11. Marktlage und relative Stärke (ab Dezember 2026)
- `srde_marktlage.py` lädt STOXX Europe 600 (SXXP.INDX) und S&P 500 (GSPC.INDX) nach `data/indizes/` (Schweiz: CHSPI)
  und schreibt `data/marktlage.json`: je Markt Abstand zum 50-Tage-Schnitt, Rendite 5/10 Tage und «korrektur»;
  je Position relative Stärke über 10 und 20 Tage gegenüber dem Index und die Einstufung
  «marktbedingt» (besser als −3 Prozentpunkte), «titelspezifisch» (bis −5) oder «stark titelspezifisch» (unter −5).
- Läuft im Workflow «SRDE Punkte» nach jedem Datenabruf.
