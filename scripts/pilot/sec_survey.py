"""
SEC EDGAR 資料規模調查：2018-2026 的 10-K / 8-K 份數、抽樣大小、companyfacts.zip 大小。
用法: python3 sec_survey.py
輸出: 畫面摘要 + counts.csv + samples.csv
"""
import gzip, random, time, statistics, collections
from io import StringIO
import requests
import pandas as pd

UA = {"User-Agent": "Lawrence Lin jheyu@uchicago.edu"}   # SEC 要求: 姓名 + email
YEARS = range(2018, 2027)
SAMPLES_PER_YEAR_FORM = 20
FORMS = ("10-K", "8-K")
VARIANTS = ("10-K/A", "10-KT", "8-K/A")
SLEEP = 0.25            # 每次請求間隔，遠低於每秒 10 次的上限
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
    """回傳 master 檔的文字；該季不存在回傳 None。"""
    url = f"https://www.sec.gov/Archives/edgar/full-index/{year}/QTR{q}/master.gz"
    r = get(url)
    time.sleep(SLEEP)
    if r is None or r.status_code != 200:
        return None
    data = r.content
    try:
        data = gzip.decompress(data)
    except OSError:
        pass                       # 已被自動解壓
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
    # ---------- 1. 份數 ----------
    counts, pool, partial = [], collections.defaultdict(list), []
    for y in YEARS:
        for q in range(1, 5):
            text = fetch_master(y, q)
            if text is None:
                print(f"{y} Q{q}: 不存在，略過")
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

    # ---------- 2. 抽樣大小 ----------
    out = []
    for (y, form), files in sorted(pool.items()):
        sample = random.sample(files, min(SAMPLES_PER_YEAR_FORM, len(files)))
        print(f"量測 {y} {form}: {len(sample)} 份 ...")
        for f in sample:
            m = measure(f, form)
            if m:
                out.append(dict(year=y, form=form, filename=f, **m))
    sdf = pd.DataFrame(out)
    sdf.to_csv("samples.csv", index=False)

    # ---------- 3. 彙整 ----------
    print("\n===== 每年份數 =====")
    print(by_year.to_string())

    print("\n===== 每年平均大小 (KB) 與估計總量 (GB) =====")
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
            lines.append(f"{y} {form:5s} n={n:6d} 樣本={len(s):2d} 主文件平均={mm/1e3:8.0f}KB 中位={med/1e3:8.0f}KB "
                         f"EX-99平均={ee/1e3:7.0f}KB  估計主文件={gb_main:6.1f}GB EX-99={gb_ex99:5.1f}GB")
    print("\n".join(lines))
    tot_n = int(by_year[list(FORMS)].sum().sum())
    print(f"\n總份數 (10-K+8-K, {min(YEARS)}-{max(YEARS)}): {tot_n:,}")
    print(f"估計 主文件 合計: {total_main:,.0f} GB | 另加 8-K/10-K 的 EX-99: {total_ex99:,.0f} GB")
    print("注意: 2026 年只有部分季度；樣本誤差未計；10-K 大小離散度大。")

    # ---------- 4. companyfacts.zip ----------
    r = get("https://www.sec.gov/Archives/edgar/daily-index/xbrl/companyfacts.zip", stream=True)
    if r is not None and r.status_code == 200:
        size = r.headers.get("Content-Length")
        r.close()
        print(f"\ncompanyfacts.zip 大小: {int(size)/1e9:.2f} GB" if size else "\ncompanyfacts.zip: 伺服器沒回傳大小")
    else:
        print("\ncompanyfacts.zip: 無法取得")

if __name__ == "__main__":
    main()