"""
SRDE-USA: Tageskurse, Kennzahlen und Fundamentaldaten (EODHD) für den S&P 500.
Schreibt in eigene Dateien, damit der Schweizer und der Europa-Teil unberührt bleiben:
    data/kennzahlen_usa.csv    eine Zeile je Titel (Kurse in USD, Liquidität in CHF)
    data/status_usa.json       Handelstag, Anzahl Titel, Fehler
    data/universum_usa.csv     aktuelle Indexzusammensetzung (Rückfall, wenn der Index nicht abrufbar ist)
    data/historie_usa/<TITEL>.csv   letzte 30 Handelstage (für Stops und das Signaldepot)
Titelbezeichnung: <KÜRZEL>.US, z. B. AAPL.US, JPM.US.
Zusätzliche Spalte boersenwert_usd (Börsenwert in USD, aus den Fundamentaldaten).
Läuft in GitHub Actions (.github/workflows/srde_usa.yml).
Optional: MAX_TITEL=<n> lädt nur die ersten n Titel (Probelauf).
"""
import os, sys, json, time, datetime as dt
import pandas as pd
import srde_abruf as s

INDEX = "GSPC.INDX"
BOERSE = "US"
OUT = s.OUT
UNI = os.path.join(OUT, "universum_usa.csv")
HIST = os.path.join(OUT, "historie_usa")
HIST_ZEILEN = 30
MAX_TITEL = int(os.environ.get("MAX_TITEL", "0") or 0)

def universum():
    """Indexzusammensetzung von EODHD; bei Ausfall die zuletzt gespeicherte Liste."""
    try:
        j = s.hole(f"https://eodhd.com/api/fundamentals/{INDEX}?api_token={s.KEY}&fmt=json")
        comp = (j or {}).get("Components") or {}
        rows = [{"code": v.get("Code"), "boerse": BOERSE, "name": v.get("Name"),
                 "sektor": v.get("Sector"), "industrie": v.get("Industry")} for v in comp.values()]
        rows = [r for r in rows if r["code"]]
        if len(rows) >= 400:
            u = pd.DataFrame(rows).drop_duplicates(["code"]).sort_values(["code"])
            u.to_csv(UNI, index=False)
            return u, "index"
        if rows:
            print(f"Indexzusammensetzung unvollständig: {len(rows)} Titel")
    except RuntimeError:
        raise
    except Exception as e:
        print(f"Indexzusammensetzung nicht abrufbar: {e}")
    if os.path.exists(UNI):
        return pd.read_csv(UNI), "gespeichert"
    sys.exit(f"Indexzusammensetzung {INDEX} nicht abrufbar und keine gespeicherte Liste vorhanden.")

def fx_usdchf():
    von = (dt.date.today() - dt.timedelta(days=10)).isoformat()
    j = s.hole(f"https://eodhd.com/api/eod/USDCHF.FOREX?api_token={s.KEY}&fmt=json&from={von}")
    return float(j[-1]["close"]) if j else None

def main():
    if not s.KEY:
        sys.exit("EODHD_API_KEY fehlt (als GitHub-Secret oder Umgebungsvariable setzen).")
    os.makedirs(HIST, exist_ok=True)
    u, quelle = universum()
    if MAX_TITEL:
        u = u.head(MAX_TITEL)
    fx = fx_usdchf()
    if not fx:
        sys.exit("Wechselkurs USD/CHF nicht abrufbar.")
    zeilen, fehler = [], []
    for _, r in u.iterrows():
        code = str(r["code"]).replace(".", "-")      # z. B. BRK.B -> BRK-B (EODHD-Schreibweise)
        titel = f"{code}.{BOERSE}"
        try:
            d = s.kurse(code, BOERSE)
            if d is None or len(d) < 60:
                fehler.append(f"{titel}: keine oder zu wenig Kursdaten"); continue
            k = s.kennzahlen(d)
            f, boersenwert = {}, None
            if s.FUND:
                try:
                    j = s.hole(f"https://eodhd.com/api/fundamentals/{code}.{BOERSE}?api_token={s.KEY}&fmt=json")
                    if j:
                        f = s.fundamental_auswerten(j)
                        boersenwert = (j.get("Highlights", {}) or {}).get("MarketCapitalization")
                except RuntimeError as e:
                    if "Zugriff verweigert" in str(e):
                        raise
                    fehler.append(f"{titel}: Fundamentaldaten – {e}")
            f["waehrung"] = "USD"
            umsatz_lokal = k.pop("umsatz_median_chf")
            umsatz_chf = round(umsatz_lokal * fx)
            z = {"titel": titel, "name": r.get("name"), "boerse": BOERSE, "waehrung": "USD", "fx_chf": fx,
                 "sektor_index": r.get("sektor"), **k}
            z["atr"] = z.pop("atr_chf")                     # Kurs-, ATR- und Stopwerte in USD
            z["umsatz_median_lokal"] = round(umsatz_lokal)
            z["umsatz_median_chf"] = umsatz_chf
            z["liquiditaet"] = "A" if umsatz_chf >= 1_000_000 else "B"
            z["boersenwert_usd"] = boersenwert
            z.update(f)
            zeilen.append(z)
            d.tail(HIST_ZEILEN).to_csv(os.path.join(HIST, f"{titel}.csv"), index=False)
        except RuntimeError as e:
            if "Zugriff verweigert" in str(e):
                sys.exit(str(e))
            fehler.append(f"{titel}: {e}")
        except Exception as e:
            fehler.append(f"{titel}: {e}")
        time.sleep(0.1)
    if not zeilen:
        sys.exit("Keine US-Titel geladen.")
    t = pd.DataFrame(zeilen)
    if s.FUND:
        try:
            termine = s.zahlentermine(t["titel"].tolist(), tage=90)
            t["naechste_zahlen"] = [termine.get(x) for x in t["titel"]]
            if "naechste_zahlen_fund" in t.columns:
                t["naechste_zahlen"] = t["naechste_zahlen"].fillna(t["naechste_zahlen_fund"])
        except RuntimeError as e:
            fehler.append(f"Kalender: {e}")
    soll = t["datum"].mode().iloc[0]
    t["veraltet"] = t["datum"] != soll
    t.to_csv(os.path.join(OUT, "kennzahlen_usa.csv"), index=False)
    status = {"lauf_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S"), "handelstag": soll,
              "universum": f"{INDEX} ({quelle})" + (f", Probelauf mit {MAX_TITEL} Titeln" if MAX_TITEL else ""),
              "titel_total": int(len(u)), "titel_geladen": int(len(t)), "titel_ok": int((~t["veraltet"]).sum()),
              "veraltet": t.loc[t["veraltet"], "titel"].tolist(),
              "warnung_split_unbereinigt": t.loc[t["warn_split_unbereinigt"], "titel"].tolist(),
              "waehrungen": {"USD": fx},
              "fehler": fehler, "fundamentaldaten": s.FUND}
    with open(os.path.join(OUT, "status_usa.json"), "w") as fh:
        json.dump(status, fh, ensure_ascii=False, indent=2)
    print(json.dumps({k: v for k, v in status.items() if k != "fehler"}, ensure_ascii=False, indent=2))
    print(f"Fehler: {len(fehler)}")
    if status["titel_geladen"] < 0.5 * len(u):
        sys.exit("Weniger als die Hälfte der US-Titel geladen – Lauf als fehlgeschlagen markiert (Daten trotzdem gespeichert).")

if __name__ == "__main__":
    main()
