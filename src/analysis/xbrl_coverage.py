"""XBRL coverage census of the operating-company 10-Ks from the local companyfacts.zip (read only, no network, no sentence text).

Run from the repository root:
  python src/analysis/xbrl_coverage.py
Input: data/xbrl/companyfacts.zip (members are read one at a time with zipfile; nothing is unzipped to disk), data/bulk/filings.parquet,
data/bulk/entities.parquet and data/student/sentence_labels_routed.parquet (AI flag: the accession has at least one AI sentence).
Population: operating-company 10-Ks (SIC 6189 excluded) filed 2022 to 2026; the cik of a 10-K is the smallest cik of its accession.
Join, both versions: (a) by accession: facts whose accn equals the 10-K accession and whose end equals the 10-K's report_date;
(b) by period: facts of form 10-K whose end equals report_date from any accession. A flow item needs a duration of 350 to 380 days and unit USD;
a stock item (Assets) needs an instant (no start) at report_date and unit USD. Only the us-gaap tags listed below are counted (the list is a
proposal, A); a company-specific (custom) tag and every other taxonomy are not counted, and companyfacts holds standard-taxonomy facts only.
Discovery: the most common us-gaap tag names containing "ResearchAndDevelopment" among the population ciks (names and cik counts only).
Output: data/xbrl/coverage.parquet (one row per 10-K, booleans, git-ignored) and docs/results/xbrl_coverage.md (counts and shares).
Stops if the zip cannot be read or if the keys of the first member differ from the expected ones (they are printed first).
"""
import argparse
import json
import os
import sys
import time
import zipfile
from collections import Counter

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import event_counts as EC

ZIP = "data/xbrl/companyfacts.zip"
FILINGS = EC.FILINGS
ENTITIES = EC.ENTITIES
ROUTED = EC.ROUTED
OUT_PARQUET = "data/xbrl/coverage.parquet"
OUT_MD = "docs/results/xbrl_coverage.md"
YEARS = EC.YEARS
EXPECTED_POPULATION = 29900
TAGS = {
    "R&D": ["ResearchAndDevelopmentExpense", "ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost",
            "ResearchAndDevelopmentExpenseSoftwareExcludingAcquiredInProcessCost"],
    "Capex": ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets", "PaymentsToDevelopSoftware", "PaymentsForSoftware"],
    "Revenue": ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "RevenueFromContractWithCustomerIncludingAssessedTax",
                "SalesRevenueNet"],
    "Assets": ["Assets"],
    "NetIncome": ["NetIncomeLoss"],
}
STOCK = {"Assets"}
ALL_TAGS = [t for g in TAGS.values() for t in g]
GROUP_OF = {t: g for g, ts in TAGS.items() for t in ts}
MIN_DAYS, MAX_DAYS = 350, 380
TOP_KEYS = {"cik", "entityName", "facts"}
FACT_KEYS = {"end", "val", "accn", "fy", "fp", "form", "filed"}
DISCOVERY = "ResearchAndDevelopment"


class StopRun(Exception):
    pass


def step0(z, log=print):
    """Print the number of members, the top-level keys and the keys of fact entries of the first member; stop if they differ from the expected."""
    names = z.namelist()
    log(f"Step 0: {len(names)} members; first {names[0]}, last {names[-1]}")
    d = json.loads(z.read(names[0]))
    top = list(d.keys())
    log(f"top-level keys of {names[0]}: {top}; taxonomies: {list(d.get('facts', {}).keys())}")
    flow = stock = None
    for tag, body in d.get("facts", {}).get("us-gaap", {}).items():
        for e in body.get("units", {}).get("USD", []):
            if "start" in e and flow is None:
                flow = e
            if "start" not in e and stock is None:
                stock = e
        if flow is not None and stock is not None:
            break
    log("keys of a duration fact entry: " + (str(list(flow.keys())) if flow else "none found") +
        "; of an instant fact entry: " + (str(list(stock.keys())) if stock else "none found"))
    bad = []
    if not TOP_KEYS <= set(top):
        bad.append(f"top-level keys {top}")
    if flow is None or not (FACT_KEYS | {"start"}) <= set(flow):
        bad.append(f"duration entry keys {list(flow) if flow else None}")
    if stock is None or not FACT_KEYS <= set(stock):
        bad.append(f"instant entry keys {list(stock) if stock else None}")
    if bad:
        raise StopRun("the keys differ from the expected ones: " + "; ".join(bad))
    return names


def days(start, end):
    return (pd.Timestamp(end) - pd.Timestamp(start)).days


def tag_sets(g):
    """For each counted tag: ((accn, end) pairs of acceptable facts, ends of acceptable facts of form 10-K). Acceptable = unit USD and
    the right period kind (flow: duration 350 to 380 days; stock: instant)."""
    out = {}
    for tag in ALL_TAGS:
        pairs, ends10k = set(), set()
        for e in g.get(tag, {}).get("units", {}).get("USD", []):
            if tag in STOCK:
                ok = "start" not in e
            else:
                ok = "start" in e and MIN_DAYS <= days(e["start"], e["end"]) <= MAX_DAYS
            if ok:
                pairs.add((e.get("accn"), e["end"]))
                if e.get("form") == "10-K":
                    ends10k.add(e["end"])
        out[tag] = (pairs, ends10k)
    return out


def census(z, pop, log=print, every=1000):
    """One row per 10-K of pop (accession, cik, report_date, ...) with booleans a_<tag> and b_<tag>, has_file, and the discovery counter."""
    members = set(z.namelist())
    rows, disc = [], Counter()
    ciks = sorted(pop["cik"].unique())
    t0 = time.perf_counter()
    for n, cik in enumerate(ciks, 1):
        sub = pop[pop["cik"] == cik]
        name = f"CIK{int(cik):010d}.json"
        sets, has_file = None, name in members
        if has_file:
            d = json.loads(z.read(name))
            facts = d.get("facts", {})
            sets = tag_sets(facts.get("us-gaap", {}))
            for tax, body in facts.items():
                for tag in body:
                    if DISCOVERY in tag:
                        disc[f"{tax}:{tag}"] += 1
            del d, facts
        for r in sub.itertuples():
            row = {"accession": r.accession, "cik": int(cik), "year": int(r.year), "report_date": r.report_date, "has_ai": bool(r.has_ai), "has_file": has_file}
            for tag in ALL_TAGS:
                if has_file:
                    pairs, ends = sets[tag]
                    row[f"a_{tag}"] = (r.accession, r.report_date) in pairs
                    row[f"b_{tag}"] = r.report_date in ends
                else:
                    row[f"a_{tag}"] = row[f"b_{tag}"] = False
            rows.append(row)
        if every and n % every == 0:
            log(f"  {n} of {len(ciks)} companies read, {time.perf_counter() - t0:.0f} s")
    return pd.DataFrame(rows), disc


def with_groups(df):
    """Add the group indicators for both versions: any_<group> and the two pairs."""
    df = df.copy()
    for v in "ab":
        for g, tags in TAGS.items():
            df[f"{v}_any_{g}"] = df[[f"{v}_{t}" for t in tags]].any(axis=1)
        df[f"{v}_rd_revenue"] = df[f"{v}_any_R&D"] & df[f"{v}_any_Revenue"]
        df[f"{v}_capex_assets"] = df[f"{v}_any_Capex"] & df[f"{v}_any_Assets"]
    return df


def shares(df, cols):
    """Share (percent) of the 10-Ks of df with each column true."""
    n = len(df)
    return {c: (100 * float(df[c].sum()) / n if n else float("nan")) for c in cols}


def build_tables(df):
    df = with_groups(df)
    out = {"n": {}, "tag": {}, "group": {}, "diff": {}, "nofile": {}}
    group_cols = lambda v: [f"{v}_any_R&D", f"{v}_any_Capex", f"{v}_any_Revenue", f"{v}_any_Assets", f"{v}_any_NetIncome", f"{v}_rd_revenue", f"{v}_capex_assets"]
    for ai in (True, False):
        for y in list(YEARS) + ["all"]:
            g = df[(df["has_ai"] == ai) & ((df["year"] == y) if y != "all" else True)]
            out["n"][(ai, y)] = len(g)
            out["nofile"][(ai, y)] = 100 * float((~g["has_file"]).mean()) if len(g) else float("nan")
            for v in "ab":
                out["tag"][(ai, y, v)] = shares(g, [f"{v}_{t}" for t in ALL_TAGS])
                out["group"][(ai, y, v)] = shares(g, group_cols("a" if v == "a" else "b"))
            diffs = {}
            for grp in ("R&D", "Capex", "Revenue", "Assets", "NetIncome"):
                diffs[grp] = int((g[f"a_any_{grp}"] != g[f"b_any_{grp}"]).sum())
            diffs["any of the five"] = int(sum((g[f"a_any_{x}"] != g[f"b_any_{x}"]) for x in ("R&D", "Capex", "Revenue", "Assets", "NetIncome")).gt(0).sum())
            out["diff"][(ai, y)] = diffs
    return out


def pop_frame(routed_path=ROUTED, filings_path=FILINGS, entities_path=ENTITIES, years=YEARS):
    d = EC.load(routed_path, filings_path, entities_path)
    op, n_abs, n_nosic = EC.operating(d["tenk"][d["tenk"]["year"].isin(years)])
    f = pd.read_parquet(filings_path, columns=["accession", "cik", "report_date", "form"])
    rd = f[f["form"] == "10-K"].sort_values("cik").drop_duplicates("accession").set_index("accession")["report_date"]
    op = op.copy()
    op["report_date"] = op["accession"].map(rd)
    return op[["accession", "cik", "year", "report_date", "has_ai"]], {"n_abs": n_abs, "n_nosic": n_nosic, "missing_cik": d["missing_cik"]}


pct = lambda v: "n/a" if pd.isna(v) else f"{v:.1f}"


def md_group_table(t, v):
    cols = ["n 10-Ks", "any R&D", "any capex", "any revenue", "Assets", "NetIncomeLoss", "R&D and revenue", "capex and assets", "cik without file"]
    L = ["| group | filing year | " + " | ".join(cols) + " |", "|" + "---|" * (len(cols) + 2)]
    for ai, name in ((True, "AI sentences"), (False, "no AI sentences")):
        for y in list(YEARS) + ["all"]:
            g = t["group"][(ai, y, v)]
            vals = list(g.values())
            L.append(f"| {name} | {y if y != 'all' else '2022 to 2026'} | {t['n'][(ai, y)]} | " + " | ".join(pct(x) for x in vals) + f" | {pct(t['nofile'][(ai, y)])} |")
    return "\n".join(L)


def md_tag_table(t, v):
    heads = [f"{'AI' if ai else 'no AI'} {y if y != 'all' else 'all'}" for ai in (True, False) for y in list(YEARS) + ["all"]]
    L = ["| tag | " + " | ".join(heads) + " |", "|" + "---|" * (len(heads) + 1)]
    for tag in ALL_TAGS:
        cells = [pct(t["tag"][(ai, y, v)][f"{v}_{tag}"]) for ai in (True, False) for y in list(YEARS) + ["all"]]
        L.append(f"| {tag} | " + " | ".join(cells) + " |")
    return "\n".join(L)


def md_diff_table(t):
    cols = ["R&D", "Capex", "Revenue", "Assets", "NetIncome", "any of the five"]
    L = ["| group | filing year | n 10-Ks | " + " | ".join(cols) + " |", "|" + "---|" * (len(cols) + 3)]
    for ai, name in ((True, "AI sentences"), (False, "no AI sentences")):
        for y in list(YEARS) + ["all"]:
            d = t["diff"][(ai, y)]
            L.append(f"| {name} | {y if y != 'all' else '2022 to 2026'} | {t['n'][(ai, y)]} | " + " | ".join(str(d[c]) for c in cols) + " |")
    return "\n".join(L)


def build_report(t, disc, info, zip_info):
    L = ["# XBRL coverage census (companyfacts.zip)", "",
         "Counts and shares only, no sentence text. M = measured. Shares in percent of the 10-Ks of the row. Source: the local data/xbrl/companyfacts.zip "
         "(read member by member, never unzipped), data/bulk/filings.parquet (report_date), data/bulk/entities.parquet (SIC), "
         "data/student/sentence_labels_routed.parquet (AI flag). Script: src/analysis/xbrl_coverage.py; per-10-K booleans: data/xbrl/coverage.parquet (git-ignored).", "",
         "## Population and rules", "",
         f"- Operating-company 10-Ks filed 2022 to 2026: {info['population']} (the expected number is {EXPECTED_POPULATION}); SIC 6189 removed: {info['n_abs']}; "
         f"with an AI sentence: {info['n_ai']}; cik = the smallest cik of the accession.",
         f"- companyfacts.zip: {zip_info['members']} members; top-level keys {zip_info['top']}; a duration fact entry has the keys {zip_info['flow']}; an instant entry {zip_info['stock']}.",
         "- (a) by accession: facts whose accn equals the 10-K accession and whose end equals the 10-K's report_date. (b) by period: facts of form 10-K whose end equals "
         "report_date from any accession.",
         f"- Flow items need a duration of {MIN_DAYS} to {MAX_DAYS} days and unit USD; Assets needs an instant at report_date and unit USD.",
         "- Tags (a proposal, A): " + "; ".join(f"{g}: {', '.join(ts)}" for g, ts in TAGS.items()) + ".",
         "- Not counted: company-specific (custom) tags and every taxonomy other than us-gaap; companyfacts holds standard-taxonomy facts only, so a company that reports "
         "its R&D or capex under a custom tag counts as having no value here.", ""]
    for v, title in (("a", "(a) by accession"), ("b", "(b) by period")):
        L += [f"## Coverage {title}", "", "Share of 10-Ks with a value, by group and filing year:", "", md_group_table(t, v), "",
              "Share of 10-Ks with a value, by tag (columns: AI sentences / no AI sentences, by filing year):", "", md_tag_table(t, v), ""]
    L += ["## 10-Ks whose coverage differs between (a) and (b)", "",
          "Number of 10-Ks for which the indicator (any tag of the group has a value) differs between the two versions:", "", md_diff_table(t), "",
          "## Discovery: us-gaap and other tag names containing \"ResearchAndDevelopment\", most common among the population ciks", "",
          "| tag (taxonomy:name) | ciks |", "|---|---|"]
    L += [f"| {k} | {v} |" for k, v in disc.most_common(20)]
    L += ["", "Reading (descriptive, not a finding): the tags above are a proposal; a tag that is missing from this list but common in the discovery table "
          "should be considered before a ratio is built. Coverage of the 2026 10-Ks reflects a partial year and companyfacts as downloaded on the date of the "
          "file; a 10-K filed shortly before the download may not be in it yet.", ""]
    return "\n".join(L)


def run(zip_path=ZIP, filings_path=FILINGS, entities_path=ENTITIES, routed_path=ROUTED, out_parquet=OUT_PARQUET, out_md=OUT_MD, log=print, every=1000):
    try:
        z = zipfile.ZipFile(zip_path)
    except (OSError, zipfile.BadZipFile) as e:
        raise StopRun(f"the zip cannot be read ({type(e).__name__}): {zip_path}") from None
    names = step0(z, log)
    d0 = json.loads(z.read(names[0]))
    flow = next(e for b in d0["facts"]["us-gaap"].values() for e in b["units"].get("USD", []) if "start" in e)
    stock = next(e for b in d0["facts"]["us-gaap"].values() for e in b["units"].get("USD", []) if "start" not in e)
    zip_info = {"members": len(names), "top": list(d0.keys()), "flow": list(flow.keys()), "stock": list(stock.keys())}
    pop, pinfo = pop_frame(routed_path, filings_path, entities_path)
    info = {"population": len(pop), "n_ai": int(pop["has_ai"].sum()), **pinfo}
    log(f"population: {len(pop)} operating-company 10-Ks (expected {EXPECTED_POPULATION}); with AI sentences {info['n_ai']}; SIC 6189 removed {pinfo['n_abs']}; "
        f"companies {pop['cik'].nunique()}")
    df, disc = census(z, pop, log, every)
    os.makedirs(os.path.dirname(out_parquet) or ".", exist_ok=True)
    df.to_parquet(out_parquet, index=False)
    t = build_tables(df)
    report = build_report(t, disc, info, zip_info)
    os.makedirs(os.path.dirname(out_md) or ".", exist_ok=True)
    with open(out_md, "w", encoding="utf-8") as f:
        f.write(report)
    log(report)
    log(f"written: {out_parquet} and {out_md}")
    return df, t, disc


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.parse_args(argv)
    try:
        run()
    except (StopRun, EC.StopRun) as e:
        print(f"STOP: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
