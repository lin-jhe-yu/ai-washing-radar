"""
SEC data funnel measurement (single-file light version): how large the raw data is → how large the data actually used after processing is (2020-2026)
Sampling: 8 10-K + 8 8-K filings per year. Each 10-K is scanned in full and its sections are tagged (Item 1 / 1A / 7 / other);
for 8-K, the main document and the EX-99 exhibits are measured, and earnings releases (Item 2.02) are flagged. XBRL uses API sampling instead of downloading the zip.
Usage: python3 sec_light.py      Output: console summary + funnel_10k.csv, funnel_8k.csv
"""
import gzip, random, re, time, os, json, zipfile, collections
import requests
import pandas as pd
import lxml.html

if "SEC_USER_AGENT" not in os.environ:
    raise SystemExit("Error: the environment variable SEC_USER_AGENT is not set. Set it to the contact string the SEC requires (a name and an e-mail address) and run again.")
UA = {"User-Agent": os.environ["SEC_USER_AGENT"]}
YEARS = list(range(2020, 2027))
N = 8                       # number of filings sampled per form per year (light version)
SLEEP = 0.25
DO_XBRL = False             # light version: do not download the 1.4 GB zip, sample through the API instead
XBRL_PATH = "companyfacts.zip"
MAX_EX99 = 3
random.seed(11)

# Your measured counts (sec_survey.py)
COUNTS_10K = {2020: 6769, 2021: 7181, 2022: 7792, 2023: 7366, 2024: 6878, 2025: 6690, 2026: 6404}
COUNTS_8K = {2020: 72329, 2021: 74563, 2022: 69685, 2023: 72028, 2024: 68462, 2025: 67651, 2026: 52952}

SEC = {
    "1":  (r"item\s*1\b[\.\s\-–—:]*business", r"item\s*1a\b|item\s*1b\b|item\s*2\b[\.\s\-–—:]*properties"),
    "1A": (r"item\s*1a\b[\.\s\-–—:]*risk\s+factors", r"item\s*1b\b|item\s*2\b[\.\s\-–—:]*properties"),
    "7":  (r"item\s*7\b[\.\s\-–—:]*management.{0,2}s\s+discussion", r"item\s*7a\b|item\s*8\b[\.\s\-–—:]*financial\s+statements"),
}
PHRASES = re.compile(r"artificial intelligence|machine learning|generative ai|large language model|deep learning|neural network|chatgpt|\bLLMs?\b", re.I)
ABBR = re.compile(r"\bAI\b")
SENT_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z“\"(])")
RD_TAGS = ("ResearchAndDevelopmentExpense", "ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost")
CAPEX_TAGS = ("PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets")

# ---------------------------------------------------------------- network
def get(url, **kw):
    for a in range(4):
        try:
            r = requests.get(url, headers=UA, timeout=90, **kw)
            if r.status_code in (429, 500, 502, 503):
                time.sleep(2 ** a * 2); continue
            return r
        except requests.RequestException:
            time.sleep(2 ** a * 2)
    return None

def load_master(year):
    out = {"10-K": [], "8-K": []}
    for q in range(1, 5):
        r = get(f"https://www.sec.gov/Archives/edgar/full-index/{year}/QTR{q}/master.gz")
        time.sleep(SLEEP)
        if r is None or r.status_code != 200:
            continue
        data = r.content
        try: data = gzip.decompress(data)
        except OSError: pass
        for line in data.decode("latin-1").splitlines():
            p = line.split("|")
            if len(p) == 5 and p[2] in out:
                out[p[2]].append(p)
    return out

# ---------------------------------------------------------------- parsing
def index_rows(html):
    """Index page table → [(type, href, size)]"""
    doc = lxml.html.fromstring(html)
    rows = []
    for tr in doc.xpath("//table//tr"):
        tds = tr.xpath("./td")
        if len(tds) < 5:
            continue
        typ = tds[3].text_content().strip().upper()
        hrefs = tds[2].xpath(".//a/@href")
        size = tds[4].text_content().strip().replace(",", "")
        if hrefs:
            h = hrefs[0]
            if "doc=" in h:
                h = h.split("doc=", 1)[1]
            rows.append((typ, h, int(size) if size.isdigit() else 0))
    return rows

def html_to_text(raw):
    doc = lxml.html.fromstring(raw)
    for bad in doc.xpath("//script|//style"):
        bad.drop_tree()
    for hid in doc.xpath("//*[contains(translate(@style,' ',''),'display:none')]"):
        hid.drop_tree()
    return re.sub(r"\s+", " ", doc.text_content().replace("\xa0", " "))

def find_span(text, pats, min_len=3000):
    starts = [m.start() for m in re.finditer(pats[0], text, re.I)]
    ends = [m.start() for m in re.finditer(pats[1], text, re.I)]
    best = None
    for s in starts:
        e = next((x for x in ends if x > s), None)
        if e is None:
            continue
        if best is None or e - s > best[1] - best[0]:
            best = (s, e)
    return best if best and best[1] - best[0] >= min_len else None

def ai_tagged(text, spans):
    """Return [(section tag, sentence)]; spans = {'1':(s,e), ...}"""
    out, pos = [], 0
    bounds = []
    for m in SENT_SPLIT.finditer(text):
        bounds.append((pos, m.start())); pos = m.end()
    bounds.append((pos, len(text)))
    for s, e in bounds:
        sent = text[s:e]
        if PHRASES.search(sent) or ABBR.search(sent):
            tag = next((k for k, (a, b) in spans.items() if a <= s < b), "other")
            out.append((tag, sent.strip()))
    return out

def fetch_text(href):
    r = get("https://www.sec.gov" + href); time.sleep(SLEEP)
    if r is None or r.status_code != 200:
        return None, 0
    return html_to_text(r.content), len(r.content)

# ---------------------------------------------------------------- 10-K
def bench_10k(row, year):
    cik, name, form, date, fn = row
    acc = fn.split("/")[-1].replace(".txt", "")
    base = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/{acc}-index.htm"
    out = dict(year=year, cik=cik, ok=False, reason="")
    r = get(base); time.sleep(SLEEP)
    if r is None or r.status_code != 200:
        out["reason"] = "index_fail"; return out
    main = next((h for t, h, s in index_rows(r.text) if t.startswith("10-K")), None)
    if not main:
        out["reason"] = "no_main_doc"; return out
    r2 = get("https://www.sec.gov" + main); time.sleep(SLEEP)
    if r2 is None or r2.status_code != 200:
        out["reason"] = "doc_fail"; return out
    out["raw_bytes"] = len(r2.content)
    t0 = time.time()
    try:
        text = html_to_text(r2.content)
        spans = {k: find_span(text, v) for k, v in SEC.items()}
        found = {k: v for k, v in spans.items() if v}
        sents = ai_tagged(text, found)
    except Exception as e:
        out["reason"] = f"parse_error:{type(e).__name__}"; return out
    out["parse_sec"] = time.time() - t0
    out["text_bytes"] = len(text.encode("utf-8"))
    out["sec_bytes"] = sum(len(text[a:b].encode("utf-8")) for a, b in found.values())
    for k in SEC:
        out[f"has_{k}"] = spans[k] is not None
    out["n_ai"] = len(sents)
    out["ai_bytes"] = sum(len(s.encode("utf-8")) for _, s in sents)
    for k in ("1", "1A", "7", "other"):
        out[f"ai_{k}"] = sum(1 for t, _ in sents if t == k)
    out["sents"] = [s.lower() for _, s in sents]
    out["ok"] = True
    return out

# ---------------------------------------------------------------- 8-K
def bench_8k(row, year):
    cik, name, form, date, fn = row
    acc = fn.split("/")[-1].replace(".txt", "")
    base = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/{acc}-index.htm"
    out = dict(year=year, cik=cik, ok=False, reason="")
    r = get(base); time.sleep(SLEEP)
    if r is None or r.status_code != 200:
        out["reason"] = "index_fail"; return out
    rows = index_rows(r.text)
    main = next((h for t, h, s in rows if t.startswith("8-K")), None)
    if not main:
        out["reason"] = "no_main_doc"; return out
    ex = [h for t, h, s in rows if t.startswith("EX-99") and h.lower().endswith((".htm", ".html", ".txt"))][:MAX_EX99]
    try:
        t_main, raw_main = fetch_text(main)
        if t_main is None:
            out["reason"] = "doc_fail"; return out
        t0 = time.time()
        sents = [s for _, s in ai_tagged(t_main, {})]
        text_ex, raw_ex = 0, 0
        for h in ex:
            t, rb = fetch_text(h)
            if t:
                text_ex += len(t.encode("utf-8")); raw_ex += rb
                sents += [s for _, s in ai_tagged(t, {})]
        out["parse_sec"] = time.time() - t0
    except Exception as e:
        out["reason"] = f"parse_error:{type(e).__name__}"; return out
    out["raw_main"], out["raw_ex99"], out["n_ex99"] = raw_main, raw_ex, len(ex)
    out["text_main"], out["text_ex99"] = len(t_main.encode("utf-8")), text_ex
    out["is_202"] = bool(re.search(r"item\s*2\.02", t_main, re.I))
    out["n_ai"] = len(sents)
    out["ai_bytes"] = sum(len(s.encode("utf-8")) for s in sents)
    out["sents"] = [s.lower() for s in sents]
    out["ok"] = True
    return out

# ---------------------------------------------------------------- XBRL (full version, not used by the light version)
def xbrl_stats(ciks):
    if not os.path.exists(XBRL_PATH):
        print("Downloading companyfacts.zip (about 1.4 GB) ...")
        r = get("https://www.sec.gov/Archives/edgar/daily-index/xbrl/companyfacts.zip", stream=True)
        if r is None or r.status_code != 200:
            print("Download failed"); return None
        done = 0
        with open(XBRL_PATH, "wb") as f:
            for chunk in r.iter_content(1 << 22):
                f.write(chunk); done += len(chunk)
                if done // (1 << 28) != (done - len(chunk)) // (1 << 28):
                    print(f"  downloaded {done/1e9:.2f} GB")
    z = zipfile.ZipFile(XBRL_PATH)
    infos = {i.filename: i for i in z.infolist()}
    res = dict(n_files=len(infos), unzipped_gb=sum(i.file_size for i in infos.values()) / 1e9,
               zip_gb=os.path.getsize(XBRL_PATH) / 1e9)

    def facts_of(name):
        d = json.loads(z.read(name))
        n = 0
        for tax in d.get("facts", {}).values():
            for tag in tax.values():
                for lst in tag.get("units", {}).values():
                    n += len(lst)
        return d, n

    def has_tag_z(d, tags):
        g = d.get("facts", {}).get("us-gaap", {})
        for t in tags:
            for lst in g.get(t, {}).get("units", {}).values():
                if any(x.get("fy", 0) and x["fy"] >= 2020 for x in lst):
                    return True
        return False

    names = [n for n in infos if n.endswith(".json")]
    samp = random.sample(names, min(200, len(names)))
    counts = [facts_of(n)[1] for n in samp]
    res["avg_facts_per_company"] = sum(counts) / len(counts)
    res["est_total_facts"] = res["avg_facts_per_company"] * len(names)

    found = rd = cx = either = 0
    for c in ciks:
        nm = f"CIK{int(c):010d}.json"
        if nm not in infos:
            continue
        found += 1
        d, _ = facts_of(nm)
        a, b = has_tag_z(d, RD_TAGS), has_tag_z(d, CAPEX_TAGS)
        rd += a; cx += b; either += (a or b)
    res.update(sampled_filers=len(ciks), found_in_zip=found, rd=rd, capex=cx, either=either)
    return res

# ---------------------------------------------------------------- main program
def project(df, counts, fn):
    """Sample mean per year × actual filing count of that year, summed. fn: returns the quantity to accumulate for one sample"""
    tot = 0.0
    for y, n in counts.items():
        d = df[(df.year == y) & df.ok]
        if len(d):
            tot += n * fn(d).mean()
    return tot

def main():
    rows10, rows8 = [], []
    for y in YEARS:
        m = load_master(y)
        s10 = random.sample(m["10-K"], min(N, len(m["10-K"])))
        s8 = random.sample(m["8-K"], min(N, len(m["8-K"])))
        print(f"== {y}: measuring {len(s10)} 10-K and {len(s8)} 8-K filings")
        for r in s10: rows10.append(bench_10k(r, y))
        for r in s8: rows8.append(bench_8k(r, y))
    d10, d8 = pd.DataFrame(rows10), pd.DataFrame(rows8)
    d10.drop(columns=["sents"], errors="ignore").to_csv("funnel_10k.csv", index=False)
    d8.drop(columns=["sents"], errors="ignore").to_csv("funnel_8k.csv", index=False)
    o10, o8 = d10[d10.ok].copy(), d8[d8.ok].copy()
    o8["text_202"] = (o8.text_main + o8.text_ex99) * o8.is_202

    print("\nFailure reasons 10-K:", dict(d10[~d10.ok].reason.value_counts()), "| 8-K:", dict(d8[~d8.ok].reason.value_counts()))
    print("\n--- 10-K yearly sample means ---")
    for y in YEARS:
        d = o10[o10.year == y]
        if d.empty: continue
        print(f"{y} n={len(d)} raw={d.raw_bytes.mean()/1e6:.2f}MB plain text={d.text_bytes.mean()/1e6:.2f}MB "
              f"sections (1+1A+7)={d.sec_bytes.mean()/1e3:.0f}KB has AI={ (d.n_ai>0).mean():.0%} AI sentences={d.n_ai.mean():.1f} "
              f"extraction success 1:{d.has_1.mean():.0%} 1A:{d.has_1A.mean():.0%} 7:{d.has_7.mean():.0%}")
    print("\n--- 8-K yearly sample means ---")
    for y in YEARS:
        d = o8[o8.year == y]
        if d.empty: continue
        print(f"{y} n={len(d)} main document={d.raw_main.mean()/1e3:.0f}KB EX-99={d.raw_ex99.mean()/1e3:.0f}KB "
              f"earnings release (2.02)={d.is_202.mean():.0%} has AI={(d.n_ai>0).mean():.0%} AI sentences={d.n_ai.mean():.1f}")

    # Section distribution of AI sentences
    tot = {k: o10[f"ai_{k}"].sum() for k in ("1", "1A", "7", "other")}
    s = sum(tot.values()) or 1
    print("\nSection distribution of AI sentences in 10-K:", {k: f"{v/s:.0%}" for k, v in tot.items()}, f"(sample total {s} sentences)")
    allsents = [x for l in o10.sents for x in l]
    if allsents:
        print(f"Share of unique sentences within the 10-K sample: {len(set(allsents))/len(allsents):.0%} (across companies; underestimates repetition across years)")

    # ---------------- funnel (projected 2020–2026) ----------------
    G = 1e9
    raw10 = project(o10, COUNTS_10K, lambda d: d.raw_bytes)
    raw8m = project(o8, COUNTS_8K, lambda d: d.raw_main)
    raw8e = project(o8, COUNTS_8K, lambda d: d.raw_ex99)
    txt10 = project(o10, COUNTS_10K, lambda d: d.text_bytes)
    txt8 = project(o8, COUNTS_8K, lambda d: d.text_main + d.text_ex99)
    sec10 = project(o10, COUNTS_10K, lambda d: d.sec_bytes)
    txt202 = project(o8, COUNTS_8K, lambda d: d.text_202)
    ai10 = project(o10, COUNTS_10K, lambda d: d.n_ai)
    ai8 = project(o8, COUNTS_8K, lambda d: d.n_ai)
    aib10 = project(o10, COUNTS_10K, lambda d: d.ai_bytes)
    aib8 = project(o8, COUNTS_8K, lambda d: d.ai_bytes)
    print("\n================ Data funnel: 2020–2026 projection (extrapolated from the sample, large error) ================")
    print(f"[1] Raw HTML download  10-K main documents {raw10/G:6.1f} GB | 8-K main documents {raw8m/G:5.1f} GB | 8-K EX-99 (at most {MAX_EX99} each) {raw8e/G:5.1f} GB"
          f"  → total {(raw10+raw8m+raw8e)/G:.1f} GB")
    print(f"[2] Plain text after removing tags  10-K {txt10/G:6.1f} GB | 8-K (main document+EX-99) {txt8/G:5.1f} GB → total {(txt10+txt8)/G:.1f} GB   ← amount actually 'scanned'")
    print(f"[3] Long-term working set  10-K Item 1+1A+7 {sec10/G:5.1f} GB + 8-K earnings release (2.02) text {txt202/G:5.1f} GB → total {(sec10+txt202)/G:.1f} GB")
    print(f"[4] AI candidate sentences  10-K {ai10:,.0f} + 8-K {ai8:,.0f} = {ai10+ai8:,.0f} sentences, about {(aib10+aib8)/1e6:,.0f} MB (not deduplicated)")
    print(f"[5] Company × year score table  about {sum(COUNTS_10K.values()):,} rows (one row per 10-K)")

    if DO_XBRL:
        x = xbrl_stats(list(o10.cik.unique()))
        if x:
            print("\n================ XBRL companyfacts ================")
            print(f"Zip {x['zip_gb']:.2f} GB → unzipped {x['unzipped_gb']:.1f} GB, {x['n_files']:,} company files in total")
            print(f"Average {x['avg_facts_per_company']:,.0f} facts per company, about {x['est_total_facts']/1e6:,.0f} million in total (extrapolated from a sample of 200 companies)")
            n = x["sampled_filers"]
            print(f"Sampled 10-K filers {n}: {x['found_in_zip']} found in the XBRL file | "
                  f"with R&D expense (FY2020+) {x['rd']} | with capital expenditure {x['capex']} | at least one {x['either']}")
    print("\nDone. funnel_10k.csv and funnel_8k.csv were saved.")

# ---------------------------------------------------------------- XBRL light version (API sampling)
N_FILES_ASSUMED = 15000   # number of company files in companyfacts.zip: old community report (unverified)

def facts_count(d):
    n = 0
    for tax in d.get("facts", {}).values():
        for tag in tax.values():
            for lst in tag.get("units", {}).values():
                n += len(lst)
    return n

def has_tag(d, tags):
    g = d.get("facts", {}).get("us-gaap", {})
    for t in tags:
        for lst in g.get(t, {}).get("units", {}).values():
            if any(x.get("fy", 0) and x["fy"] >= 2020 for x in lst):
                return True
    return False

def xbrl_light(ciks, k=30):
    sample = random.sample(list(ciks), min(k, len(ciks)))
    sizes, facts, rd, cx, either = [], [], 0, 0, 0
    for c in sample:
        r = get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{int(c):010d}.json")
        time.sleep(0.25)
        if r is None or r.status_code != 200:
            continue
        d = r.json()
        sizes.append(len(r.content)); facts.append(facts_count(d))
        a, b = has_tag(d, RD_TAGS), has_tag(d, CAPEX_TAGS)
        rd += a; cx += b; either += (a or b)
    n = len(sizes)
    if not n:
        print("The XBRL API did not respond, skipping"); return
    print("\n================ XBRL (API sampling, zip not downloaded) ================")
    print(f"Sampled {k} filers, {n} succeeded")
    print(f"Average JSON per company {sum(sizes)/n/1e6:.2f} MB, {sum(facts)/n:,.0f} facts")
    print(f"If all about {N_FILES_ASSUMED:,} companies (assumed): about {sum(sizes)/n*N_FILES_ASSUMED/1e9:.0f} GB unzipped, about {sum(facts)/n*N_FILES_ASSUMED/1e6:,.0f} million facts")
    print("  ↑ The sample is 'companies that filed a 10-K', which is larger than all companies in the zip (including small and inactive ones), so this projection is too high")
    print(f"With R&D expense (FY2020+): {rd}/{n} | with capital expenditure: {cx}/{n} | at least one: {either}/{n}")

if __name__ == "__main__":
    main()
    d10 = pd.read_csv("funnel_10k.csv")
    xbrl_light(d10[d10.ok].cik.unique())
    print("\n=== All done ===")