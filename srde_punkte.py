"""
SRDE-Punkte: berechnet für alle Titel (Schweiz, Europa inkl. London, USA) die Punktzahl 0–100
ausschliesslich aus den EODHD-Daten im Repository. Keine Webdaten, kein API-Schlüssel nötig.
Ergebnis ist bei gleichen Eingangsdaten immer gleich (nachprüfbar).

Liest:    data/kennzahlen.csv, data/kennzahlen_europa.csv, data/kennzahlen_usa.csv
Schreibt: data/punkte.csv           eine Zeile je Titel mit Teilpunkten, Punktzahl, Rang und Prüfflags
          data/status_punkte.json   Datenstand, Anzahl Titel, Version der Formel

Gewichte (wie Sonntags-Rangliste, Schritt 2): Qualität 30 %, Bewertung 25 %, Gewinndynamik 25 %, Kurstrend 20 %.
Alle Teilpunkte sind Perzentilränge (0–100) innerhalb des Markts (CH, EU, US); Bewertung und Marge
innerhalb der Branche, wenn die Branche im Markt mindestens 5 Titel hat. Fehlende Werte zählen nicht;
fehlt ein ganzer Bereich, gilt er neutral mit 50.
"""
import os, json, datetime as dt
import numpy as np, pandas as pd

VERSION = "1.0"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
GEWICHTE = {"qualitaet": 0.30, "bewertung": 0.25, "dynamik": 0.25, "kurstrend": 0.20}
SCHWELLE = {"CH": 65, "EU": 70, "US": 70}
FINANZ = {"Financial Services"}          # Nettoverschuldung/EBITDA und EV/EBITDA hier nicht aussagekräftig
MIN_BRANCHE = 5
BOERSENWERT_MIN_USD = 10e9

def lade(datei, markt):
    p = os.path.join(OUT, datei)
    if not os.path.exists(p):
        return None
    d = pd.read_csv(p)
    d["markt"] = markt
    return d

def perzentil(s, hoch_gut=True):
    """Perzentilrang 0–100; NaN bleibt NaN."""
    r = s.rank(pct=True, ascending=hoch_gut, method="average")
    return (r * 100).where(s.notna())

def gruppenweise(d, spalte, hoch_gut, nach_branche):
    if not nach_branche:
        return d.groupby("markt", group_keys=False)[spalte].apply(lambda s: perzentil(s, hoch_gut))
    gross = d.groupby(["markt", "branche"])["titel"].transform("count") >= MIN_BRANCHE
    schluessel = np.where(gross, d["markt"] + "|" + d["branche"].fillna("?"), d["markt"])
    return d.groupby(schluessel, group_keys=False)[spalte].apply(lambda s: perzentil(s, hoch_gut))

def mittel(spalten):
    m = pd.concat(spalten, axis=1).mean(axis=1, skipna=True)
    return m.fillna(50.0)

def main():
    teile = [lade("kennzahlen.csv", "CH"), lade("kennzahlen_europa.csv", "EU"), lade("kennzahlen_usa.csv", "US")]
    teile = [t for t in teile if t is not None]
    d = pd.concat(teile, ignore_index=True, sort=False)
    chspi = d.loc[d["titel"] == "CHSPI", "rendite_12m_ohne_1m_pct"]
    massstab = {"CH": float(chspi.iloc[0]) if len(chspi) else np.nan}
    d = d[d["titel"] != "CHSPI"].copy()
    for m in ("EU", "US"):
        massstab[m] = float(d.loc[d["markt"] == m, "rendite_12m_ohne_1m_pct"].median())
    num = ["roe_pct", "operative_marge_pct", "nettoschuld_ebitda", "free_cashflow_letztes_jahr", "kgv_erwartet",
           "ev_ebitda", "dividendenrendite_pct", "schaetzung_aenderung_90t", "gewinn_je_aktie_schaetzung_jahr",
           "gewinn_je_aktie_schaetzung_folgejahr", "abstand_ma200_pct", "rendite_12m_ohne_1m_pct", "boersenwert_usd"]
    for c in num:
        if c not in d.columns:
            d[c] = np.nan
        d[c] = pd.to_numeric(d[c], errors="coerce")
    fin = d["branche"].isin(FINANZ)

    # Qualität: Eigenkapitalrendite, Marge (Branche), tiefe Verschuldung (ohne Finanz), positiver Free Cashflow
    q_roe = gruppenweise(d, "roe_pct", True, False)
    q_marge = gruppenweise(d, "operative_marge_pct", True, True)
    d["_ns"] = d["nettoschuld_ebitda"].where(~fin)
    q_schuld = gruppenweise(d, "_ns", False, False)
    q_fcf = np.where(d["free_cashflow_letztes_jahr"].isna(), np.nan,
                     np.where(d["free_cashflow_letztes_jahr"] > 0, 100.0, 0.0))
    d["qualitaet"] = mittel([q_roe, q_marge, q_schuld, pd.Series(q_fcf, index=d.index)])

    # Bewertung: erwartetes KGV und EV/EBITDA tief (Branche; negative Werte = schlechteste Bewertung), Dividendenrendite hoch
    d["_kgv"] = d["kgv_erwartet"].where(d["kgv_erwartet"] > 0, np.where(d["kgv_erwartet"].notna(), 1e6, np.nan))
    d["_ev"] = d["ev_ebitda"].where(~fin)
    d["_ev"] = d["_ev"].where(d["_ev"] > 0, np.where(d["_ev"].notna(), 1e6, np.nan))
    b_kgv = gruppenweise(d, "_kgv", False, True)
    b_ev = gruppenweise(d, "_ev", False, True)
    b_div = gruppenweise(d, "dividendenrendite_pct", True, True)
    d["bewertung"] = mittel([b_kgv, b_ev, b_div])

    # Gewinndynamik: Änderung der Gewinnschätzung (90 Tage) und erwartetes Gewinnwachstum Folgejahr
    j, f = d["gewinn_je_aktie_schaetzung_jahr"], d["gewinn_je_aktie_schaetzung_folgejahr"]
    d["eps_wachstum_pct"] = ((f / j - 1) * 100).where(j > 0)
    dy_rev = gruppenweise(d, "schaetzung_aenderung_90t", True, False)
    dy_wachs = gruppenweise(d, "eps_wachstum_pct", True, False)
    d["dynamik"] = mittel([dy_rev, dy_wachs])

    # Kurstrend (wie Sonntags-Rangliste): 25 über 200-Tage-Schnitt, 25 Rendite 12-1 positiv,
    # 25 besser als Massstab des Markts, 25 × Perzentilrang der Rendite 12-1 im Markt
    r = d["rendite_12m_ohne_1m_pct"]
    mass = d["markt"].map(massstab)
    pr = gruppenweise(d, "rendite_12m_ohne_1m_pct", True, False).fillna(50) / 100
    d["kurstrend"] = (25 * (d["abstand_ma200_pct"] > 0) + 25 * (r > 0) + 25 * (r > mass) + 25 * pr).astype(float)

    d["punkte"] = sum(d[k] * g for k, g in GEWICHTE.items())
    d["rang"] = d.groupby("markt")["punkte"].rank(ascending=False, method="min").astype(int)
    d["schaetzungen"] = np.select([d["schaetzung_aenderung_90t"] < -2, d["schaetzung_aenderung_90t"] > 2],
                                  ["gesenkt", "gestiegen"], "unverändert")
    d.loc[d["schaetzung_aenderung_90t"].isna(), "schaetzungen"] = "fehlt"
    d["schwelle"] = d["markt"].map(SCHWELLE)
    gruende = []
    for _, z in d.iterrows():
        g = []
        if z["punkte"] < z["schwelle"]: g.append(f"Punkte < {int(z['schwelle'])}")
        if z["qualitaet"] < 50: g.append("Qualität < 50")
        if z["bewertung"] < 50: g.append("Bewertung < 50")
        if z["schaetzungen"] == "gesenkt": g.append("Schätzungen gesenkt")
        if z.get("liquiditaet") != "A": g.append("Liquidität B")
        if z["markt"] == "US" and not (z["boersenwert_usd"] >= BOERSENWERT_MIN_USD): g.append("Börsenwert < USD 10 Mrd.")
        gruende.append("; ".join(g))
    d["fundamental_grund"] = gruende
    d["fundamental_ok"] = d["fundamental_grund"] == ""
    for k in ("qualitaet", "bewertung", "dynamik", "kurstrend", "punkte", "eps_wachstum_pct"):
        d[k] = d[k].round(2)
    spalten = ["titel", "markt", "branche", "datum", "kurs", "waehrung", "punkte", "rang", "qualitaet", "bewertung",
               "dynamik", "kurstrend", "schaetzungen", "eps_wachstum_pct", "fundamental_ok", "fundamental_grund"]
    if "name" in d.columns:
        spalten.insert(1, "name")
    d = d.sort_values(["markt", "rang"])
    d[spalten].to_csv(os.path.join(OUT, "punkte.csv"), index=False)
    status = {"lauf_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S"), "version": VERSION,
              "datum_je_markt": d.groupby("markt")["datum"].max().to_dict(),
              "titel_je_markt": d["markt"].value_counts().to_dict(),
              "fundamental_ok_je_markt": d[d["fundamental_ok"]].groupby("markt")["titel"].count().to_dict(),
              "massstab_rendite_12_1": {k: (round(v, 2) if v == v else None) for k, v in massstab.items()},
              "gewichte": GEWICHTE, "schwellen": SCHWELLE}
    with open(os.path.join(OUT, "status_punkte.json"), "w") as fh:
        json.dump(status, fh, ensure_ascii=False, indent=2)
    print(json.dumps(status, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
