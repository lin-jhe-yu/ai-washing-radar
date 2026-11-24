"""Outcome event counts for the company-year design (read only; prints tables, no sentence text, writes nothing).

Run from the repository root:
  python src/analysis/event_counts.py
Inputs: data/student/sentence_labels_routed.parquet (accession, year; an accession with a row has at least one AI sentence),
data/bulk/filings.parquet (cik, accession, filing_date, form, items) and data/bulk/entities.parquet (sic).
1. Distinct accessions and ciks with at least one AI sentence per filing year 2022 to 2026 and in total.
2. Operating companies only (SIC 6189 excluded; a company without a SIC value is kept and counted). For each 10-K with AI sentences, whether the
   same cik has, strictly after the 10-K's filing_date, (a) an 8-K with Item 4.02, (b) an NT 10-K, (c) a 10-K/A, within 12 months and within 24 months
   (the window ends on filing_date plus 12 or 24 calendar months, inclusive). A 10-K counts only if its window ended on or before the latest
   filing_date in filings.parquet; the others are listed as excluded, per year and per window.
3. The same counts for the operating-company 10-Ks without AI sentences (base rate).
4. Per year: operating-company 10-Ks and how many have AI sentences.
The cik of a 10-K is the smallest cik of its accession (this equals the cik of data/bulk/download_manifest.parquet for every 10-K); for the events
every (cik, accession) row counts, so a co-registrant of a joint filing is also found. Stops if the cik is missing for more than 1% of the accessions.
"""
import argparse
import sys

import pandas as pd

ROUTED = "data/student/sentence_labels_routed.parquet"
FILINGS = "data/bulk/filings.parquet"
ENTITIES = "data/bulk/entities.parquet"
YEARS = (2022, 2023, 2024, 2025, 2026)
WINDOWS = (12, 24)
EVENTS = (("a", "8-K Item 4.02"), ("b", "NT 10-K"), ("c", "10-K/A"))
ABS_SIC = "6189"
MAX_MISSING = 0.01


class StopRun(Exception):
    pass


def event_type(form, items):
    """'a' for an 8-K whose comma-separated items contain exactly 4.02, 'b' for NT 10-K, 'c' for 10-K/A, else None."""
    if form == "8-K" and "4.02" in [x.strip() for x in str(items).split(",")]:
        return "a"
    return {"NT 10-K": "b", "10-K/A": "c"}.get(form)


def load(routed_path=ROUTED, filings_path=FILINGS, entities_path=ENTITIES, max_missing=MAX_MISSING):
    f = pd.read_parquet(filings_path, columns=["cik", "accession", "filing_date", "form", "items"])
    f["date"] = pd.to_datetime(f["filing_date"])
    r = pd.read_parquet(routed_path, columns=["accession", "year"]).drop_duplicates("accession")
    cik = f.groupby("accession")["cik"].min()
    r["cik"] = r["accession"].map(cik)
    miss = float(r["cik"].isna().mean())
    if miss > max_missing:
        raise StopRun(f"the cik is missing for {100 * miss:.2f}% of the accessions with AI sentences, above {100 * max_missing:.0f}%")
    ent = pd.read_parquet(entities_path, columns=["cik", "sic"]).drop_duplicates("cik").set_index("cik")["sic"]
    k = f[f["form"] == "10-K"].groupby("accession").agg(cik=("cik", "min"), date=("date", "first")).reset_index()
    k["year"] = k["date"].dt.year
    k["sic"] = k["cik"].map(ent)
    k["has_ai"] = k["accession"].isin(set(r["accession"]))
    ev = f.copy()
    ev["etype"] = [event_type(a, b) for a, b in zip(ev["form"], ev["items"])]
    ev = ev[ev["etype"].notna()][["cik", "date", "etype"]]
    return {"routed": r, "tenk": k, "events": ev, "latest": f["date"].max(), "missing_cik": miss}


def step1(r, years=YEARS):
    rows = []
    for y in years:
        g = r[r["year"] == y]
        rows.append({"filing year": y, "accessions": len(g), "ciks": int(g["cik"].nunique())})
    rows.append({"filing year": "total", "accessions": int(sum(x["accessions"] for x in rows)), "ciks": int(r[r["year"].isin(years)]["cik"].nunique())})
    return pd.DataFrame(rows)


def operating(k):
    """Operating-company 10-Ks: SIC 6189 removed. Returns (frame, number removed, number kept without a SIC value)."""
    abs_ = k["sic"].astype(str).str.strip() == ABS_SIC
    return k[~abs_].copy(), int(abs_.sum()), int(k.loc[~abs_, "sic"].isna().sum())


def window_flags(tenk, ev, latest, months):
    """For each 10-K: whether its window ended on or before `latest`, and for each event type whether the same cik has an event strictly after
    the filing date and on or before the window end. Returns a frame aligned with tenk."""
    t = tenk[["accession", "cik", "date"]].copy()
    t["end"] = t["date"] + pd.DateOffset(months=months)
    t["complete"] = t["end"] <= latest
    t = t.sort_values("date")
    for code, _ in EVENTS:
        e = ev[ev["etype"] == code][["cik", "date"]].rename(columns={"date": "edate"}).sort_values("edate")
        m = pd.merge_asof(t[["accession", "cik", "date"]], e, left_on="date", right_on="edate", by="cik", direction="forward",
                          allow_exact_matches=False)  # the first event strictly after the filing date
        t[code] = (m["edate"].values <= t["end"].values) & m["edate"].notna().values
    return t.sort_values("accession").reset_index(drop=True)


def event_table(tenk, ev, latest, months, years=YEARS):
    """Per year: 10-Ks, excluded (window not complete), eligible, and the number and share with each event type."""
    fl = window_flags(tenk, ev, latest, months).merge(tenk[["accession", "year"]], on="accession")
    rows = []
    for y in list(years) + ["total"]:
        g = fl if y == "total" else fl[fl["year"] == y]
        e = g[g["complete"]]
        r = {"filing year": y, "10-Ks": len(g), "excluded (window open)": len(g) - len(e), "eligible": len(e)}
        for code, label in EVENTS:
            n = int(e[code].sum())
            r[f"{label} n"], r[f"{label} %"] = n, (100 * n / len(e) if len(e) else float("nan"))
        rows.append(r)
    return pd.DataFrame(rows)


def counts_table(op, years=YEARS):
    rows = []
    for y in years:
        g = op[op["year"] == y]
        n, a = len(g), int(g["has_ai"].sum())
        rows.append({"filing year": y, "operating-company 10-Ks": n, "with AI sentences": a, "share %": 100 * a / n if n else float("nan")})
    n, a = sum(r["operating-company 10-Ks"] for r in rows), sum(r["with AI sentences"] for r in rows)
    rows.append({"filing year": "total", "operating-company 10-Ks": n, "with AI sentences": a, "share %": 100 * a / n if n else float("nan")})
    return pd.DataFrame(rows)


def fmt(t):
    return t.to_string(index=False, float_format=lambda v: f"{v:.1f}")


def run(routed_path=ROUTED, filings_path=FILINGS, entities_path=ENTITIES, years=YEARS, log=print):
    d = load(routed_path, filings_path, entities_path)
    op, n_abs, n_nosic = operating(d["tenk"][d["tenk"]["year"].isin(years)])
    out = {"step1": step1(d["routed"], years), "counts": counts_table(op, years)}
    log(f"cik missing for {100 * d['missing_cik']:.3f}% of the accessions with AI sentences; latest filing_date in filings.parquet: {d['latest'].date()}")
    log(f"10-Ks of {years[0]} to {years[-1]}: {len(op) + n_abs}; SIC 6189 removed: {n_abs}; kept without a SIC value: {n_nosic}\n")
    log("1. Accessions and ciks with at least one AI sentence, by filing year\n" + fmt(out["step1"]) + "\n")
    log("4. Operating-company 10-Ks and 10-Ks with AI sentences, by filing year\n" + fmt(out["counts"]) + "\n")
    for has_ai, title in ((True, "2. Operating-company 10-Ks WITH AI sentences"), (False, "3. Operating-company 10-Ks WITHOUT AI sentences (base rate)")):
        sub = op[op["has_ai"] == has_ai]
        for months in WINDOWS:
            t = event_table(sub, d["events"], d["latest"], months, years)
            out[(has_ai, months)] = t
            log(f"{title}: events within {months} months after the filing date (strictly after, window end inclusive)\n" + fmt(t) + "\n")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.parse_args(argv)
    try:
        run()
    except StopRun as e:
        print(f"STOP: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
