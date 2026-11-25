"""The single registered main test of the claim gap against Item 4.02 (docs/decisions.md "Pre-registration: claim-gap score and validation" and
"Pre-registration addendum", 2026-11-25). Nothing of the registered rules is changed here.
Run from the repository root (ONE run; there is no --force option):
  python src/gap/main_test.py --counts-only    # prints the pre-estimation counts and exits, writing nothing
  python src/gap/main_test.py                  # the main run; writes docs/results/gap_main_test.md, refuses if that file exists
Order: (1) the sha256 of data/gap/company_year.parquet must equal the registered value, otherwise stop; (2) the run refuses if the output file exists;
(3) the test population is built: main-population 10-Ks of filing years 2022 to 2025 with a complete 12-month window (the window and the co-registrant rules
are those of src/analysis/event_counts.py, whose functions are used unchanged); (4) before any model the script prints the number of 10-Ks, of events (10-Ks
with an Item 4.02 filing within 12 months after the 10-K filing date) and of companies with an event, without using the gap; fewer than 30 events stop the
run; (5) unpenalised maximum-likelihood logistic regression (statsmodels) of the event indicator on the gap, filing-year dummies (the first year is the base)
and the natural log of revenue in USD; (6) the gap coefficient, the odds ratio per 0.1 of gap and a 95% percentile company-level bootstrap interval
(2,000 resamples of the companies, seed 0, all 10-Ks of a company together); resamples where the model fails are dropped and their share is reported
(flagged above 5%). A fit fails if there is no event or no non-event, the design is rank-deficient, the optimiser does not converge, statsmodels reports
perfect separation, or a coefficient is not finite or exceeds 30 in absolute value (a proxy for quasi-complete separation; A). Only counts and the
registered quantities are reported: no p-value, no other statistic, no sentence text. If statsmodels is not installed the script stops; nothing is installed.
"""
import argparse
import hashlib
import math
import os
import sys
import warnings

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "analysis"))
import event_counts as EC  # the window and co-registrant rules are used unchanged (EC.load, EC.window_flags)

EXPECTED_SHA256 = "0e3220ffa94390fe04a2260d5ec199da10887fcc54ce67dbc8c1577b51717e32"
TABLE = "data/gap/company_year.parquet"
OUT_MD = "docs/results/gap_main_test.md"
ROUTED, FILINGS, ENTITIES = EC.ROUTED, EC.FILINGS, EC.ENTITIES
TEST_YEARS = (2022, 2023, 2024, 2025)
MONTHS = 12
MIN_EVENTS = 30
N_BOOT = 2000
SEED = 0
FLAG_FAILED = 0.05
MAX_ABS_COEF = 30.0
TABLE_COLUMNS = ["accession", "cik", "filing_year", "main_population", "gap", "log_revenue"]


class StopRun(Exception):
    pass


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def check_hash(table_path=TABLE, expected=EXPECTED_SHA256):
    if not os.path.exists(table_path):
        raise StopRun(f"missing {table_path}")
    got = sha256_file(table_path)
    if got != expected:
        raise StopRun(f"the sha256 of {table_path} is {got}, not the registered {expected}")


def outcome_flags(tenk, events, latest):
    """Per 10-K: complete 12-month window and the Item 4.02 indicator ('a'); a thin call of event_counts.window_flags (unchanged logic)."""
    return EC.window_flags(tenk, events, latest, MONTHS)


def build_population(table_path=TABLE, routed_path=ROUTED, filings_path=FILINGS, entities_path=ENTITIES, years=TEST_YEARS):
    """Main-population 10-Ks of the test years with a complete window, with the 4.02 indicator (column 'event'). The gap is carried but not used here."""
    tab = pd.read_parquet(table_path, columns=TABLE_COLUMNS)
    main = tab[tab["main_population"] & tab["filing_year"].isin(years)]
    d = EC.load(routed_path, filings_path, entities_path)
    t = main.merge(d["tenk"][["accession", "date"]], on="accession", how="left")
    if t["date"].isna().any():
        raise StopRun("a main-population 10-K has no filing date in the filings table")
    f = outcome_flags(t.assign(cik=t["cik"]), d["events"], d["latest"])
    t = t.merge(f[["accession", "complete", "a"]], on="accession")
    t = t[t["complete"]].copy()
    t["event"] = t["a"].astype(int)
    return t.drop(columns=["a", "complete"]).reset_index(drop=True), d["latest"]


def counts(t):
    ev = t[t["event"] == 1]
    by = t.groupby("filing_year").agg(tenks=("event", "size"), events=("event", "sum"))
    return {"10-Ks": len(t), "events": int(ev.shape[0]), "companies with an event": int(ev["cik"].nunique()), "companies": int(t["cik"].nunique()), "by_year": by}


def design(t, years=None):
    """Design matrix: constant, gap, filing-year dummies (the first year present is the base), natural log of revenue."""
    years = sorted(t["filing_year"].unique()) if years is None else years
    cols = {"const": np.ones(len(t)), "gap": t["gap"].to_numpy(float)}
    for y in years[1:]:
        cols[f"year_{y}"] = (t["filing_year"].to_numpy() == y).astype(float)
    cols["log_revenue"] = t["log_revenue"].to_numpy(float)
    return pd.DataFrame(cols, index=t.index)


def _statsmodels():
    try:
        import statsmodels.api as sm
        return sm
    except ImportError:
        raise StopRun("statsmodels is not installed; nothing was installed (install it yourself and rerun)") from None


def fit_logit(X, y, sm=None):
    """Coefficients of the unpenalised logistic regression, or None if the fit fails (no event or no non-event, rank-deficient design, no convergence,
    perfect separation, non-finite or very large coefficient)."""
    sm = sm or _statsmodels()
    X = np.asarray(X, dtype=float)
    y = np.asarray(y, dtype=float)
    if y.sum() == 0 or y.sum() == len(y) or np.linalg.matrix_rank(X) < X.shape[1]:
        return None
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error")  # a perfect-separation or convergence warning is a failure
            res = sm.Logit(y, X).fit(disp=0, maxiter=200)
    except Exception:
        return None
    b = np.asarray(res.params)
    if not res.mle_retvals.get("converged", False) or not np.isfinite(b).all() or np.abs(b).max() > MAX_ABS_COEF:
        return None
    return b


def bootstrap(t, X, n_boot=N_BOOT, seed=SEED, sm=None):
    """Company-level bootstrap of the gap coefficient (column 1 of X): the companies are resampled with replacement, all 10-Ks of a company together.
    Returns (coefficients of the successful resamples, number of failed resamples)."""
    sm = sm or _statsmodels()
    groups = {c: np.asarray(ix) for c, ix in t.groupby("cik").indices.items()}
    ciks = list(groups)
    Xa, ya = X.to_numpy(float), t["event"].to_numpy(float)
    rng = np.random.default_rng(seed)
    coefs, failed = [], 0
    for _ in range(n_boot):
        draw = rng.integers(0, len(ciks), len(ciks))
        idx = np.concatenate([groups[ciks[i]] for i in draw])
        b = fit_logit(Xa[idx], ya[idx], sm)
        if b is None:
            failed += 1
        else:
            coefs.append(b[1])
    return np.asarray(coefs), failed


def build_report(c, est, boot, latest):
    lo, hi = np.percentile(boot["coefs"], [2.5, 97.5]) if len(boot["coefs"]) else (float("nan"), float("nan"))
    share = boot["failed"] / boot["n"]
    L = ["# Main test: claim gap against Item 4.02 (single registered run)", "",
         "Counts and the registered quantities only; no sentence text; no other statistic is promoted to a main result. Registered in docs/decisions.md "
         "\"Pre-registration: claim-gap score and validation\" (2026-11-25) and its addendum, without any change. Script: src/gap/main_test.py. "
         f"Table: data/gap/company_year.parquet, sha256 {EXPECTED_SHA256}.", "",
         "## Test population (counted before any model, without the gap)", "",
         f"Main-population 10-Ks of filing years 2022 to 2025 with a complete 12-month window (a window counts only if it ended on or before {latest.date()}).", "",
         f"- 10-Ks: {c['10-Ks']}; companies: {c['companies']}",
         f"- Events (10-Ks with an Item 4.02 filing strictly after the 10-K filing date and within 12 months, window end inclusive): {c['events']}",
         f"- Companies with an event: {c['companies with an event']}", "",
         "| filing year | 10-Ks | events |", "|---|---|---|"]
    L += [f"| {y} | {int(r.tenks)} | {int(r.events)} |" for y, r in c["by_year"].iterrows()]
    L += ["", "## Registered quantities", "",
          "Unpenalised maximum-likelihood logistic regression of the Item 4.02 indicator on the gap, filing-year dummies (2022 is the base) and the natural log of revenue (USD).", "",
          f"- Coefficient of the gap (the gap runs from -1 to +1): {est[1]:.4f}",
          f"- Odds ratio per 0.1 of gap: {math.exp(0.1 * est[1]):.4f}",
          f"- 95% percentile company-level bootstrap interval of the coefficient: [{lo:.4f}, {hi:.4f}]; of the odds ratio per 0.1 of gap: "
          f"[{math.exp(0.1 * lo):.4f}, {math.exp(0.1 * hi):.4f}] ({len(boot['coefs'])} successful resamples of {boot['n']}, seed {SEED})",
          f"- The interval {'includes' if lo <= 0 <= hi else 'excludes'} zero (two-sided, 5% level).",
          f"- Failed bootstrap resamples (separation or no event; dropped): {boot['failed']} of {boot['n']} ({100 * share:.1f}%)"
          + (" FLAG: above 5%; the model is not changed." if share > FLAG_FAILED else "."), "",
          "The sign of the coefficient is description only: no direction was hypothesized. Limits stated before the run: low power; R&D missing for about half of the AI 10-Ks and "
          "not at random; Item 4.02 is mostly accounting errors unrelated to AI claims, so even an association is not evidence about AI claims and says nothing about any company; "
          "the claim score measures specificity, not truth.", ""]
    return "\n".join(L)


def run(counts_only=False, table_path=TABLE, routed_path=ROUTED, filings_path=FILINGS, entities_path=ENTITIES, out_md=OUT_MD, expected_sha=EXPECTED_SHA256,
        n_boot=N_BOOT, log=print):
    check_hash(table_path, expected_sha)
    if not counts_only and os.path.exists(out_md):
        raise StopRun(f"{out_md} exists: the main test is run once; this script has no option to run it again")
    t, latest = build_population(table_path, routed_path, filings_path, entities_path)
    c = counts(t)
    log(f"test population: {c['10-Ks']} 10-Ks, {c['events']} events, {c['companies with an event']} companies with an event ({c['companies']} companies); "
        f"window ended on or before {latest.date()}")
    if c["events"] < MIN_EVENTS:
        raise StopRun(f"only {c['events']} events in the test population, fewer than {MIN_EVENTS}: the owner decides")
    if counts_only:
        log("counts only: nothing was estimated and nothing was written")
        return c
    if t[["gap", "log_revenue"]].isna().any().any():
        raise StopRun("the gap or the log revenue is missing for a test 10-K")
    sm = _statsmodels()
    X = design(t)
    est = fit_logit(X, t["event"], sm)
    if est is None:
        raise StopRun("the model fit failed on the full test population; nothing was written")
    coefs, failed = bootstrap(t, X, n_boot, SEED, sm)
    report = build_report(c, est, {"coefs": coefs, "failed": failed, "n": n_boot}, latest)
    os.makedirs(os.path.dirname(out_md) or ".", exist_ok=True)
    with open(out_md, "x", encoding="utf-8") as f:  # 'x': never overwrites
        f.write(report)
    log(report)
    log(f"written: {out_md}")
    return c, est, coefs, failed


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--counts-only", action="store_true", help="print the pre-estimation counts and exit, writing nothing")
    a = ap.parse_args(argv)
    try:
        run(counts_only=a.counts_only)
    except (StopRun, EC.StopRun) as e:
        print(f"STOP: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
