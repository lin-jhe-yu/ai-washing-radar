"""
SEC 資料漏斗測量 (單一檔案輕量版): 原始資料多大 → 處理後真正使用的資料多大 (2020-2026)
抽樣: 每年 8 份 10-K + 8 份 8-K。10-K 整份掃描並標註章節 (Item 1 / 1A / 7 / other);
8-K 量主文件與 EX-99 附件，並標記是否為財報公告 (Item 2.02)。XBRL 改用 API 抽樣，不下載 zip。
用法: python3 sec_light.py      輸出: 畫面摘要 + funnel_10k.csv, funnel_8k.csv
"""
import gzip, random, re, time, os, json, zipfile, collections
import requests
import pandas as pd
import lxml.html

UA = {"User-Agent": "Lawrence Lin jheyu@uchicago.edu"}
YEARS = list(range(2020, 2027))
N = 8                       # 每年每種表單抽幾份 (輕量版)
SLEEP = 0.25
DO_XBRL = False             # 輕量版: 不下載 1.4 GB 的 zip，改用 API 抽樣
XBRL_PATH = "companyfacts.zip"
MAX_EX99 = 3
random.seed(11)

# 你的實測份數 (sec_survey.py)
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

# ---------------------------------------------------------------- 網路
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

# ---------------------------------------------------------------- 解析
def index_rows(html):
    """索引頁表格 → [(type, href, size)]"""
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
    """回傳 [(章節標籤, 句子)]; spans = {'1':(s,e), ...}"""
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

# ---------------------------------------------------------------- XBRL (完整版, 輕量版不使用)
def xbrl_stats(ciks):
    if not os.path.exists(XBRL_PATH):
        print("下載 companyfacts.zip (約 1.4 GB) ...")
        r = get("https://www.sec.gov/Archives/edgar/daily-index/xbrl/companyfacts.zip", stream=True)
        if r is None or r.status_code != 200:
            print("下載失敗"); return None
        done = 0
        with open(XBRL_PATH, "wb") as f:
            for chunk in r.iter_content(1 << 22):
                f.write(chunk); done += len(chunk)
                if done // (1 << 28) != (done - len(chunk)) // (1 << 28):
                    print(f"  已下載 {done/1e9:.2f} GB")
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

# ---------------------------------------------------------------- 主程式
def project(df, counts, fn):
    """每年樣本平均 × 該年實際份數，加總。fn: 對一份樣本回傳要累加的量"""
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
        print(f"== {y}: 量測 {len(s10)} 份 10-K 與 {len(s8)} 份 8-K")
        for r in s10: rows10.append(bench_10k(r, y))
        for r in s8: rows8.append(bench_8k(r, y))
    d10, d8 = pd.DataFrame(rows10), pd.DataFrame(rows8)
    d10.drop(columns=["sents"], errors="ignore").to_csv("funnel_10k.csv", index=False)
    d8.drop(columns=["sents"], errors="ignore").to_csv("funnel_8k.csv", index=False)
    o10, o8 = d10[d10.ok].copy(), d8[d8.ok].copy()
    o8["text_202"] = (o8.text_main + o8.text_ex99) * o8.is_202

    print("\n失敗原因 10-K:", dict(d10[~d10.ok].reason.value_counts()), "| 8-K:", dict(d8[~d8.ok].reason.value_counts()))
    print("\n--- 10-K 每年樣本平均 ---")
    for y in YEARS:
        d = o10[o10.year == y]
        if d.empty: continue
        print(f"{y} n={len(d)} 原始={d.raw_bytes.mean()/1e6:.2f}MB 純文字={d.text_bytes.mean()/1e6:.2f}MB "
              f"章節(1+1A+7)={d.sec_bytes.mean()/1e3:.0f}KB 有AI={ (d.n_ai>0).mean():.0%} AI句={d.n_ai.mean():.1f} "
              f"抽取成功 1:{d.has_1.mean():.0%} 1A:{d.has_1A.mean():.0%} 7:{d.has_7.mean():.0%}")
    print("\n--- 8-K 每年樣本平均 ---")
    for y in YEARS:
        d = o8[o8.year == y]
        if d.empty: continue
        print(f"{y} n={len(d)} 主文件={d.raw_main.mean()/1e3:.0f}KB EX-99={d.raw_ex99.mean()/1e3:.0f}KB "
              f"財報公告(2.02)={d.is_202.mean():.0%} 有AI={(d.n_ai>0).mean():.0%} AI句={d.n_ai.mean():.1f}")

    # AI 句子的章節分佈
    tot = {k: o10[f"ai_{k}"].sum() for k in ("1", "1A", "7", "other")}
    s = sum(tot.values()) or 1
    print("\n10-K 的 AI 句子章節分佈:", {k: f"{v/s:.0%}" for k, v in tot.items()}, f"(樣本共 {s} 句)")
    allsents = [x for l in o10.sents for x in l]
    if allsents:
        print(f"10-K 樣本內去重比例: {len(set(allsents))/len(allsents):.0%}（跨公司，低估跨年重複）")

    # ---------------- 漏斗 (推算 2020–2026) ----------------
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
    print("\n================ 資料漏斗：2020–2026 推算（樣本外推，誤差不小）================")
    print(f"[1] 原始 HTML 下載量  10-K 主文件 {raw10/G:6.1f} GB | 8-K 主文件 {raw8m/G:5.1f} GB | 8-K EX-99(最多取{MAX_EX99}個) {raw8e/G:5.1f} GB"
          f"  → 合計 {(raw10+raw8m+raw8e)/G:.1f} GB")
    print(f"[2] 去標籤後純文字    10-K {txt10/G:6.1f} GB | 8-K(主文件+EX-99) {txt8/G:5.1f} GB → 合計 {(txt10+txt8)/G:.1f} GB   ← 實際「掃描」的量")
    print(f"[3] 長期工作集        10-K 的 Item 1+1A+7 {sec10/G:5.1f} GB + 8-K 財報公告(2.02)文字 {txt202/G:5.1f} GB → 合計 {(sec10+txt202)/G:.1f} GB")
    print(f"[4] AI 候選句         10-K {ai10:,.0f} 句 + 8-K {ai8:,.0f} 句 = {ai10+ai8:,.0f} 句, 約 {(aib10+aib8)/1e6:,.0f} MB (未去重)")
    print(f"[5] 公司×年度分數表   約 {sum(COUNTS_10K.values()):,} 列 (每份 10-K 一列)")

    if DO_XBRL:
        x = xbrl_stats(list(o10.cik.unique()))
        if x:
            print("\n================ XBRL companyfacts ================")
            print(f"壓縮檔 {x['zip_gb']:.2f} GB → 解壓後 {x['unzipped_gb']:.1f} GB, 共 {x['n_files']:,} 家公司檔")
            print(f"平均每家 {x['avg_facts_per_company']:,.0f} 筆事實, 全部約 {x['est_total_facts']/1e6:,.0f} 百萬筆（200 家抽樣推算）")
            n = x["sampled_filers"]
            print(f"抽樣的 10-K 申報公司 {n} 家: 在 XBRL 檔內 {x['found_in_zip']} 家 | "
                  f"有研發費用(FY2020+) {x['rd']} | 有資本支出 {x['capex']} | 至少一個 {x['either']}")
    print("\n完成。funnel_10k.csv、funnel_8k.csv 已存檔。")

# ---------------------------------------------------------------- XBRL 輕量版 (API 抽樣)
N_FILES_ASSUMED = 15000   # companyfacts.zip 內的公司檔數: 舊社群回報 (未驗證)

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
        print("XBRL API 沒有回應，略過"); return
    print("\n================ XBRL（API 抽樣，未下載 zip）================")
    print(f"抽 {k} 家申報公司, 成功 {n} 家")
    print(f"平均每家 JSON {sum(sizes)/n/1e6:.2f} MB, {sum(facts)/n:,.0f} 筆事實")
    print(f"若全部約 {N_FILES_ASSUMED:,} 家(假設): 解壓後約 {sum(sizes)/n*N_FILES_ASSUMED/1e9:.0f} GB, 約 {sum(facts)/n*N_FILES_ASSUMED/1e6:,.0f} 百萬筆事實")
    print("  ↑ 樣本是『有申報 10-K 的公司』，比 zip 裡所有公司(含小型/停止申報)偏大，這個推算偏高")
    print(f"有研發費用(FY2020+): {rd}/{n} | 有資本支出: {cx}/{n} | 至少一個: {either}/{n}")

if __name__ == "__main__":
    main()
    d10 = pd.read_csv("funnel_10k.csv")
    xbrl_light(d10[d10.ok].cik.unique())
    print("\n=== 全部完成 ===")