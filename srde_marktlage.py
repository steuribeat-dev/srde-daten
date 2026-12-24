"""
SRDE-Marktlage: Marktfilter und relative Stärke der gehaltenen Positionen.
Lädt die Vergleichsindizes STOXX Europe 600 (SXXP.INDX) und S&P 500 (GSPC.INDX) von EODHD
(Schweiz: SPI-ETF CHSPI aus data/historie) und berechnet:
  - je Markt: Abstand zum 50-Tage-Schnitt, Rendite 5 und 10 Tage, «korrektur» (unter 50-Tage-Schnitt
    oder mehr als 3 % Verlust in 10 Tagen)
  - je Position aus data/positionen.csv: Rendite 10 und 20 Tage, relative Stärke gegenüber dem Index
    (Titel minus Index, Prozentpunkte) und Einstufung «marktbedingt» / «titelspezifisch» / «stark titelspezifisch»
Schreibt: data/indizes/<INDEX>.csv und data/marktlage.json. Braucht EODHD_API_KEY (für die Indizes).
"""
import os, json, datetime as dt
import numpy as np, pandas as pd
import srde_abruf as s

OUT = s.OUT
IDX_DIR = os.path.join(OUT, "indizes")
INDIZES = {"EU": "SXXP.INDX", "US": "GSPC.INDX"}
KORREKTUR_10T = -3.0
SCHWELLE_TITEL = -3.0
SCHWELLE_STARK = -5.0

def index_laden(markt):
    """Schlusskurse des Vergleichsindex als Series (Datum -> Kurs)."""
    if markt == "CH":
        d = pd.read_csv(os.path.join(OUT, "historie", "CHSPI.csv"), parse_dates=["date"])
        return d.set_index("date")["adjusted_close"].astype(float), "CHSPI (SPI-ETF)"
    code = INDIZES[markt]
    pfad = os.path.join(IDX_DIR, code.replace(".INDX", "") + ".csv")
    try:
        if s.KEY:
            von = (dt.date.today() - dt.timedelta(days=200)).isoformat()
            j = s.hole(f"https://eodhd.com/api/eod/{code}?api_token={s.KEY}&fmt=json&from={von}")
            if j:
                d = pd.DataFrame(j)[["date", "close"]]
                os.makedirs(IDX_DIR, exist_ok=True)
                d.to_csv(pfad, index=False)
    except Exception as e:
        print(f"{code}: Abruf fehlgeschlagen ({e}), verwende gespeicherte Daten")
    if not os.path.exists(pfad):
        return None, code
    d = pd.read_csv(pfad, parse_dates=["date"])
    return d.set_index("date")["close"].astype(float), code

def rendite(serie, n):
    return (serie.iloc[-1] / serie.iloc[-1 - n] - 1) * 100 if len(serie) > n else np.nan

def r2(x):
    return None if x is None or (isinstance(x, float) and np.isnan(x)) else round(float(x), 2)

def main():
    maerkte, idx = {}, {}
    for m in ("CH", "EU", "US"):
        serie, name = index_laden(m)
        if serie is None or len(serie) < 55:
            maerkte[m] = {"index": name, "fehler": "keine oder zu wenig Indexdaten"}
            continue
        serie = serie.sort_index()
        idx[m] = serie
        ma50 = serie.rolling(50).mean()
        abst = (serie.iloc[-1] / ma50.iloc[-1] - 1) * 100
        r10 = rendite(serie, 10)
        maerkte[m] = {"index": name, "datum": serie.index[-1].date().isoformat(), "schluss": r2(serie.iloc[-1]),
                      "ma50": r2(ma50.iloc[-1]), "abstand_ma50_pct": r2(abst),
                      "rendite_5t_pct": r2(rendite(serie, 5)), "rendite_10t_pct": r2(r10),
                      "korrektur": bool(abst < 0 or r10 < KORREKTUR_10T)}
    pos = []
    pp = os.path.join(OUT, "positionen.csv")
    if os.path.exists(pp):
        p = pd.read_csv(pp, skipinitialspace=True)
        for _, z in p.iterrows():
            t = str(z["titel"]).strip()
            m = "US" if t.endswith(".US") else ("EU" if "." in t else "CH")
            ordner = {"CH": "historie", "EU": "historie_europa", "US": "historie_usa"}[m]
            f = os.path.join(OUT, ordner, f"{t}.csv")
            e = {"titel": t, "markt": m}
            if not os.path.exists(f) or m not in idx:
                e["fehler"] = "keine Kurs- oder Indexdaten"
                pos.append(e); continue
            h = pd.read_csv(f, parse_dates=["date"]).set_index("date")["adjusted_close"].astype(float).sort_index()
            i = idx[m].reindex(h.index).ffill()
            r10, r20 = rendite(h, 10), rendite(h, 20)
            i10, i20 = rendite(i, 10), rendite(i, 20)
            rel10 = r10 - i10 if not np.isnan(r10) and not np.isnan(i10) else np.nan
            rel20 = r20 - i20 if not np.isnan(r20) and not np.isnan(i20) else np.nan
            if np.isnan(rel10):
                stufe = "unbekannt"
            elif rel10 < SCHWELLE_STARK:
                stufe = "stark titelspezifisch"
            elif rel10 < SCHWELLE_TITEL:
                stufe = "titelspezifisch"
            else:
                stufe = "marktbedingt"
            e.update({"datum": h.index[-1].date().isoformat(), "rendite_10t_pct": r2(r10), "rendite_20t_pct": r2(r20),
                      "index_10t_pct": r2(i10), "rel_10t_pct": r2(rel10), "rel_20t_pct": r2(rel20),
                      "einstufung": stufe, "markt_korrektur": maerkte.get(m, {}).get("korrektur")})
            pos.append(e)
    erg = {"lauf_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S"),
           "regeln": {"korrektur": "Index unter 50-Tage-Schnitt oder Rendite 10 Tage < -3 %",
                      "titelspezifisch": "relative Stärke 10 Tage < -3 Prozentpunkte",
                      "stark titelspezifisch": "relative Stärke 10 Tage < -5 Prozentpunkte"},
           "maerkte": maerkte, "positionen": pos}
    with open(os.path.join(OUT, "marktlage.json"), "w") as fh:
        json.dump(erg, fh, ensure_ascii=False, indent=2)
    print(json.dumps(erg, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
