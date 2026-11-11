"""
SEC EDGAR data scale survey: number of 10-K / 8-K filings in 2018-2026, sample sizes, size of companyfacts.zip.
Usage: python3 sec_survey.py
Output: console summary + counts.csv + samples.csv
"""
import gzip, random, time, statistics, collections
import os
from io import StringIO
import requests
import pandas as pd

if "SEC_USER_AGENT" not in os.environ:
    raise SystemExit("Error: the environment variable SEC_USER_AGENT is not set. Set it to the contact string the SEC requires (a name and an e-mail address) and run again.")
UA = {"User-Agent": os.environ["SEC_USER_AGENT"]}
YEARS = range(2018, 2027)
SAMPLES_PER_YEAR_FORM = 20
FORMS = ("10-K", "8-K")
VARIANTS = ("10-K/A", "10-KT", "8-K/A")
SLEEP = 0.25            # delay between requests, far below the limit of 10 per second
random.seed(42)

def get(url, **kw):
    for attempt in range(4):
        try:
            r = requests.get(url, headers=UA, timeout=60, **kw)
            if r.status_code in (429, 500, 502, 503):
                time.sleep(2 ** attempt * 2)
                continue
            return r
        except requests.RequestException:
            time.sleep(2 ** attempt * 2)
    return None

def fetch_master(year, q):
    """Return the text of the master file; return None if that quarter does not exist."""
    url = f"https://www.sec.gov/Archives/edgar/full-index/{year}/QTR{q}/master.gz"
    r = get(url)
    time.sleep(SLEEP)
    if r is None or r.status_code != 200:
        return None
    data = r.content
    try:
        data = gzip.decompress(data)
    except OSError:
        pass                       # already decompressed automatically
    return data.decode("latin-1")

def parse_master(text):
    rows = []
    for line in text.splitlines():
        p = line.split("|")
        if len(p) == 5 and p[2] in FORMS + VARIANTS:
            rows.append(p)         # cik, name, form, date, filename
    return rows

def index_url(filename):
    cik = filename.split("/")[2]
    acc = filename.split("/")[-1].replace(".txt", "")
    return f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/{acc}-index.htm"

def parse_index_page(html):
    rows = []
    for t in pd.read_html(StringIO(html)):
        t.columns = [str(c).strip().lower() for c in t.columns]
        if "size" in t.columns and "document" in t.columns and "type" in t.columns:
            for _, r in t.iterrows():
                try:
                    size = int(str(r["size"]).replace(",", "").strip())
                except ValueError:
                    continue
                rows.append((str(r["type"]).upper(), size))
    return rows

def measure(filename, form):
    r = get(index_url(filename))
    time.sleep(SLEEP)
    if r is None or r.status_code != 200:
        return None
    rows = parse_index_page(r.text)
    if not rows:
        return None
    main = [s for t, s in rows if t.startswith(form)]
    ex99 = [s for t, s in rows if t.startswith("EX-99")]
    return dict(main=max(main) if main else 0, ex99=sum(ex99),
                total=sum(s for _, s in rows), n_files=len(rows))

def main():
    # ---------- 1. Counts ----------
    counts, pool, partial = [], collections.defaultdict(list), []
    for y in YEARS:
        for q in range(1, 5):
            text = fetch_master(y, q)
            if text is None:
                print(f"{y} Q{q}: does not exist, skipping")
                continue
            rows = parse_master(text)
            c = collections.Counter(r[2] for r in rows)
            counts.append(dict(year=y, q=q, **{f: c.get(f, 0) for f in FORMS + VARIANTS}))
            for r in rows:
                if r[2] in FORMS:
                    pool[(y, r[2])].append(r[4])
            print(f"{y} Q{q}: 10-K={c.get('10-K',0)} 8-K={c.get('8-K',0)}")
    cdf = pd.DataFrame(counts)
    cdf.to_csv("counts.csv", index=False)
    by_year = cdf.groupby("year")[list(FORMS + VARIANTS)].sum()

    # ---------- 2. Sample sizes ----------
    out = []
    for (y, form), files in sorted(pool.items()):
        sample = random.sample(files, min(SAMPLES_PER_YEAR_FORM, len(files)))
        print(f"Measuring {y} {form}: {len(sample)} filings ...")
        for f in sample:
            m = measure(f, form)
            if m:
                out.append(dict(year=y, form=form, filename=f, **m))
    sdf = pd.DataFrame(out)
    sdf.to_csv("samples.csv", index=False)

    # ---------- 3. Summary ----------
    print("\n===== Filings per year =====")
    print(by_year.to_string())

    print("\n===== Mean size per year (KB) and estimated total (GB) =====")
    total_main = total_ex99 = 0.0
    lines = []
    for y in YEARS:
        for form in FORMS:
            s = sdf[(sdf.year == y) & (sdf.form == form)]
            if s.empty or y not in by_year.index:
                continue
            n = int(by_year.loc[y, form])
            mm, ee = s.main.mean(), s.ex99.mean()
            med = s.main.median()
            gb_main, gb_ex99 = n * mm / 1e9, n * ee / 1e9
            total_main += gb_main
            total_ex99 += gb_ex99
            lines.append(f"{y} {form:5s} n={n:6d} sample={len(s):2d} main document mean={mm/1e3:8.0f}KB median={med/1e3:8.0f}KB "
                         f"EX-99 mean={ee/1e3:7.0f}KB  estimated main={gb_main:6.1f}GB EX-99={gb_ex99:5.1f}GB")
    print("\n".join(lines))
    tot_n = int(by_year[list(FORMS)].sum().sum())
    print(f"\nTotal filings (10-K+8-K, {min(YEARS)}-{max(YEARS)}): {tot_n:,}")
    print(f"Estimated main documents total: {total_main:,.0f} GB | plus EX-99 of 8-K/10-K: {total_ex99:,.0f} GB")
    print("Note: 2026 has only some quarters; sampling error is not included; 10-K sizes are widely dispersed.")

    # ---------- 4. companyfacts.zip ----------
    r = get("https://www.sec.gov/Archives/edgar/daily-index/xbrl/companyfacts.zip", stream=True)
    if r is not None and r.status_code == 200:
        size = r.headers.get("Content-Length")
        r.close()
        print(f"\ncompanyfacts.zip size: {int(size)/1e9:.2f} GB" if size else "\ncompanyfacts.zip: the server did not return a size")
    else:
        print("\ncompanyfacts.zip: not available")

if __name__ == "__main__":
    main()