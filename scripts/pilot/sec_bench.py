"""
SEC 10-K 基準測試: 解析耗時、章節縮小比例、章節抽取成功率、AI 候選句數量。
抽樣 2019 與 2025 各 100 份 10-K。
用法: python3 sec_bench.py        輸出: 畫面摘要 + bench.csv
"""
import gzip, random, re, time, statistics, collections
import requests
import pandas as pd
import lxml.html

UA = {"User-Agent": "Lawrence Lin jheyu@uchicago.edu"}
YEARS = (2019, 2025)
N_PER_YEAR = 100
SLEEP = 0.25
random.seed(7)

# 全量 10-K 份數 (你的實測): 用於推算
TOTALS = {"2018–2026": 63095, "2020–2026": 49080, "2022–2026": 35130}

SEC1A = (r"item\s*1a\b[\.\s\-–—:]*risk\s+factors", r"item\s*1b\b|item\s*2\b[\.\s\-–—:]*properties")
SEC7  = (r"item\s*7\b[\.\s\-–—:]*management.{0,2}s\s+discussion", r"item\s*7a\b|item\s*8\b[\.\s\-–—:]*financial\s+statements")
PHRASES = re.compile(r"artificial intelligence|machine learning|generative ai|large language model|deep learning|neural network|chatgpt|\bLLMs?\b", re.I)
ABBR = re.compile(r"\bAI\b")

def get(url):
    for a in range(4):
        try:
            r = requests.get(url, headers=UA, timeout=90)
            if r.status_code in (429, 500, 502, 503):
                time.sleep(2 ** a * 2); continue
            return r
        except requests.RequestException:
            time.sleep(2 ** a * 2)
    return None

def sample_filings(year):
    rows = []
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
            if len(p) == 5 and p[2] == "10-K":
                rows.append(p)
    return random.sample(rows, min(N_PER_YEAR, len(rows)))

def main_doc_path(index_html, form="10-K"):
    """從索引頁表格找主文件連結（處理 /ix?doc=... 格式）。"""
    doc = lxml.html.fromstring(index_html)
    for tr in doc.xpath("//table//tr"):
        tds = tr.xpath("./td")
        if len(tds) >= 5 and tds[3].text_content().strip().upper().startswith(form):
            hrefs = tds[2].xpath(".//a/@href")
            if hrefs:
                h = hrefs[0]
                if "doc=" in h:
                    h = h.split("doc=", 1)[1]
                return h
    return None

def html_to_text(raw):
    doc = lxml.html.fromstring(raw)
    for bad in doc.xpath("//script|//style"):
        bad.drop_tree()
    # 移除 inline XBRL 的隱藏區塊
    for hid in doc.xpath("//*[contains(translate(@style,' ',''),'display:none')]"):
        hid.drop_tree()
    text = doc.text_content()
    return re.sub(r"\s+", " ", text.replace("\xa0", " "))

def find_section(text, pats, min_len=3000):
    starts = [m.start() for m in re.finditer(pats[0], text, re.I)]
    ends = [m.start() for m in re.finditer(pats[1], text, re.I)]
    best = None
    for s in starts:
        e = next((x for x in ends if x > s), None)
        if e is None:
            continue
        if best is None or e - s > best[1] - best[0]:
            best = (s, e)
    if best and best[1] - best[0] >= min_len:
        return text[best[0]:best[1]]
    return None

def ai_sentences(section):
    sents = re.split(r"(?<=[.!?])\s+(?=[A-Z“\"(])", section)
    return [s.strip() for s in sents if PHRASES.search(s) or ABBR.search(s)]

def bench_one(row, year):
    cik, name, form, date, fn = row
    acc = fn.split("/")[-1].replace(".txt", "")
    idx = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/{acc}-index.htm"
    out = dict(year=year, cik=cik, acc=acc, ok=False, reason="")
    t0 = time.time()
    r = get(idx); time.sleep(SLEEP)
    if r is None or r.status_code != 200:
        out["reason"] = "index_fail"; return out, []
    path = main_doc_path(r.text)
    if not path:
        out["reason"] = "no_main_doc"; return out, []
    r2 = get("https://www.sec.gov" + path); time.sleep(SLEEP)
    if r2 is None or r2.status_code != 200:
        out["reason"] = "doc_fail"; return out, []
    out["dl_sec"] = time.time() - t0
    raw = r2.content
    out["raw_bytes"] = len(raw)
    t1 = time.time()
    try:
        text = html_to_text(raw)
        s1a = find_section(text, SEC1A)
        s7 = find_section(text, SEC7)
        sents = []
        for sec in (s1a, s7):
            if sec:
                sents += ai_sentences(sec)
    except Exception as e:
        out["reason"] = f"parse_error:{type(e).__name__}"; return out, []
    out["parse_sec"] = time.time() - t1
    out["text_bytes"] = len(text.encode("utf-8"))
    out["s1a_bytes"] = len(s1a.encode("utf-8")) if s1a else 0
    out["s7_bytes"] = len(s7.encode("utf-8")) if s7 else 0
    out["has_1a"], out["has_7"] = bool(s1a), bool(s7)
    out["n_ai_sents"] = len(sents)
    out["ok"] = True
    return out, sents

def main():
    results, all_sents = [], collections.defaultdict(list)
    for y in YEARS:
        rows = sample_filings(y)
        print(f"== {y}: 抽到 {len(rows)} 份 10-K，開始量測（每份約 1 到 3 秒）")
        for i, row in enumerate(rows, 1):
            res, sents = bench_one(row, y)
            results.append(res)
            all_sents[y] += sents
            if i % 10 == 0:
                print(f"  {y}: {i}/{len(rows)}")
    df = pd.DataFrame(results)
    df.to_csv("bench.csv", index=False)

    ok = df[df.ok]
    print("\n================ 結果 ================")
    print("失敗原因:", dict(df[~df.ok].reason.value_counts()))
    for y in YEARS:
        d, a = ok[ok.year == y], df[df.year == y]
        print(f"\n--- {y} ---  成功 {len(d)}/{len(a)}")
        if d.empty: continue
        print(f"Item 1A 抽取成功率: {d.has_1a.mean():.0%} | Item 7 抽取成功率: {d.has_7.mean():.0%}")
        print(f"原始 HTML 平均: {d.raw_bytes.mean()/1e6:.2f} MB | 純文字平均: {d.text_bytes.mean()/1e6:.2f} MB "
              f"(純文字/原始 = {d.text_bytes.sum()/d.raw_bytes.sum():.0%})")
        sec = (d.s1a_bytes + d.s7_bytes)
        print(f"1A+7 章節平均: {sec.mean()/1e3:.0f} KB (章節/原始 = {sec.sum()/d.raw_bytes.sum():.1%})")
        print(f"解析耗時(單核): 平均 {d.parse_sec.mean():.2f}s, 中位 {d.parse_sec.median():.2f}s, 最慢 {d.parse_sec.max():.2f}s")
        print(f"每份 AI 候選句: 平均 {d.n_ai_sents.mean():.1f}, 中位 {d.n_ai_sents.median():.0f}, 有提到的比例 {(d.n_ai_sents>0).mean():.0%}")
        ss = all_sents[y]
        if ss:
            uniq = len({s.lower() for s in ss})
            print(f"此樣本內候選句 {len(ss)} 句，去重後 {uniq} 句 ({uniq/len(ss):.0%})（跨公司去重，低估跨年重複）")

    print("\n===== 全量推算（用兩年樣本平均；僅供量級參考）=====")
    mp = ok.parse_sec.mean()
    ms = ok.n_ai_sents.mean()
    print(f"平均解析 {mp:.2f}s/份, 平均 AI 候選句 {ms:.1f}/份")
    for k, n in TOTALS.items():
        core_h = n * mp / 3600
        print(f"{k}: 10-K {n:,} 份 → 解析約 {core_h:.1f} 核心小時 (16 核約 {core_h/16:.1f} 小時); "
              f"AI 候選句約 {n*ms:,.0f} 句(未去重)")
    print("注意: 此推算只含 10-K；8-K 很小，解析量可忽略；樣本各 100 份，誤差不小。")

if __name__ == "__main__":
    main()