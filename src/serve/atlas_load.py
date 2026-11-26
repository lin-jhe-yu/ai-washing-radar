"""Atlas loader: all AI sentences as text documents and the company-year table, in database aiwr (not aiwr_probe).

Run from the repository root. The connection string is read only from the environment variable MONGODB_URI; it is never printed, never
written to a file and never logged (errors are reduced to the exception class and the server error code). Output is counts, sizes and
times only: no sentence text and no URI. The helpers (sentence id rule, scrub, error description, client, index wait) come from
src/serve/atlas_probe.py and are not copied here.

  python src/serve/atlas_load.py                         # --dry-run (default): no network, counts and an estimated size
  python src/serve/atlas_load.py --run [--max-mb 350]    # insert in batches of 10,000, then the indexes
  python src/serve/atlas_load.py --run --resume          # continue: skips documents already inserted (by sid, by accession)
  python src/serve/atlas_load.py --cleanup               # drop the two collections after typing aiwr

Collections
  sentences     one document per row of data/student/sentence_labels_routed.parquet: sid, accession, cik (the smallest cik of the accession,
                an integer like cik in company_year), year, section, final_label, label_source and text (from data/parse10k/<year>/
                sentences.parquet, found by the sentence id rule of src/classify/teacher_sample.py). No vectors.
  company_year  one document per row of data/gap/company_year.parquet with all its columns (NaN stored as null); it has no event columns.
Stops (before any network call): the sids are not unique, or a sentence has no text in the parse files; the counts are printed.
--run: refuses if a collection exists unless --resume is given; after every batch prints the documents inserted, the elapsed time and the
server statistics (data size, storage); stops with a message when the data size of the two collections passes --max-mb (default 350, the
data size, not the storage); after the load creates the regular indexes (accession; cik and year; section) and one Atlas Search index
text_idx on the text field of sentences. If the load stopped (limit or error) no index is created.
Estimate: 397 bytes per sentence document (M, 5,000-sentence probe, decisions.md "Atlas free tier probe, 5,000 sentences").
"""
import argparse
import os
import sys
import time

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import atlas_probe as P

DB_NAME = "aiwr"
COLL_SENT = "sentences"
COLL_CY = "company_year"
SEARCH_INDEX = "text_idx"
BATCH = 10000
MAX_MB = 350
BYTES_PER_SENTENCE_DOC = 397  # M, probe
ROUTED = P.ROUTED
PARSE_ROOT = P.PARSE_ROOT
FILINGS = P.FILINGS
COMPANY_YEAR = "data/gap/company_year.parquet"
StopRun = P.StopRun


# ---------------------------------------------------------------------------------------------------------------- data

def load_cik_min(path=FILINGS):
    """{accession: smallest cik} (a joint filing repeats its accession with each registrant)."""
    f = pd.read_parquet(path, columns=["accession", "cik"])
    return f.groupby("accession")["cik"].min().astype("int64").to_dict()


def prepare_sentences(routed_path=ROUTED, parse_root=PARSE_ROOT, filings=FILINGS):
    """The routed frame with text and cik columns. Stops if the sids are not unique or a sentence has no text or no cik (counts printed by the caller)."""
    routed = pd.read_parquet(routed_path, columns=["sid", "year", "section", "accession", "final_label", "label_source"])
    n = len(routed)
    dup = int(n - routed["sid"].nunique())
    if dup:
        raise StopRun(f"sids are not unique: {n} rows, {n - dup} distinct sids, {dup} repeated")
    texts = P.load_texts(set(routed["sid"]), parse_root)
    routed["text"] = routed["sid"].map(texts)
    no_text = int(routed["text"].isna().sum())
    if no_text:
        raise StopRun(f"{no_text} of {n} sentences have no text in the parse files")
    ciks = load_cik_min(filings)
    routed["cik"] = routed["accession"].map(ciks)
    no_cik = int(routed["cik"].isna().sum())
    if no_cik:
        raise StopRun(f"{no_cik} of {n} sentences have an accession without a cik in the filings file")
    routed["cik"] = routed["cik"].astype("int64")
    return routed


def sentence_docs(frame):
    return [{"sid": s, "accession": a, "cik": int(c), "year": int(y), "section": sec, "final_label": fl, "label_source": ls, "text": t}
            for s, a, c, y, sec, fl, ls, t in zip(frame["sid"], frame["accession"], frame["cik"], frame["year"], frame["section"],
                                                  frame["final_label"], frame["label_source"], frame["text"])]


def company_year_docs(path=COMPANY_YEAR):
    """One document per row with every column; NaN becomes None and numpy scalars become Python values."""
    df = pd.read_parquet(path)
    cols = list(df.columns)
    out = []
    for rec in df.itertuples(index=False, name=None):
        d = {}
        for k, v in zip(cols, rec):
            if v is None or (isinstance(v, float) and np.isnan(v)) or v is pd.NA:
                d[k] = None
            else:
                d[k] = v.item() if hasattr(v, "item") else v
        out.append(d)
    return out


def bson_mb(docs, k=2000):
    """Average BSON size in bytes of a sample of documents (M, computed locally)."""
    import bson
    sample = docs[:: max(1, len(docs) // k)][:k]
    return float(np.mean([len(bson.encode(d)) for d in sample]))


# ------------------------------------------------------------------------------------------------------------- dry run

def dry_run(routed_path=ROUTED, parse_root=PARSE_ROOT, filings=FILINGS, company_year=COMPANY_YEAR, max_mb=MAX_MB, log=print):
    frame = prepare_sentences(routed_path, parse_root, filings)
    cy = company_year_docs(company_year)
    mb = 1024 * 1024
    log("DRY RUN (no network, nothing written)")
    log(f"{P.URI_ENV}: {'set' if os.environ.get(P.URI_ENV) else 'not set'} (the value is never printed)")
    log(f"{DB_NAME}.{COLL_SENT}: {len(frame)} documents, sids unique (checked), every sentence has a text (checked), every accession has a cik (checked)")
    log("  by year: " + ", ".join(f"{int(y)} {int(c)}" for y, c in frame.groupby("year").size().items()))
    log("  by section: " + ", ".join(f"{s} {int(c)}" for s, c in frame.groupby("section").size().items()))
    log(f"  batches of {BATCH}: {-(-len(frame) // BATCH)}")
    est = len(frame) * BYTES_PER_SENTENCE_DOC / mb
    sample = bson_mb(sentence_docs(frame.iloc[:: max(1, len(frame) // 2000)].head(2000)))
    log(f"  estimated data size {est:.1f} MB at {BYTES_PER_SENTENCE_DOC} bytes per document (E, from the probe); average BSON size of 2,000 sampled documents here {sample:.0f} bytes (M)")
    avg_cy = bson_mb(cy)
    log(f"{DB_NAME}.{COLL_CY}: {len(cy)} documents, {len(cy[0])} fields each, average BSON size {avg_cy:.0f} bytes (M, sample); estimated data size {len(cy) * avg_cy / mb:.1f} MB (E)")
    total = est + len(cy) * avg_cy / mb
    log(f"estimated total data size {total:.1f} MB (E) against --max-mb {max_mb} ({'below' if total < max_mb else 'ABOVE'} the limit); the free-tier limit of 512 MB is an assumption (A)")
    return frame, cy


# ---------------------------------------------------------------------------------------------------------------- run

def total_data_mb(db):
    """(data size MB, storage MB) summed over the two collections, from the server statistics."""
    size = store = 0.0
    for c in (COLL_SENT, COLL_CY):
        try:
            s = db.command("collStats", c)
            size += s.get("size") or 0
            store += s.get("storageSize") or 0
        except Exception:  # noqa: BLE001 - a collection that does not exist yet has no statistics
            pass
    return size / (1024 * 1024), store / (1024 * 1024)


def existing_values(coll, field):
    return {d[field] for d in coll.find({}, {field: 1, "_id": 0})}


def load_collection(db, name, docs, key, resume, max_mb, uri, log, clock):
    """Insert docs in batches of BATCH. Returns (inserted now, skipped as already present, stopped reason or None, error counts)."""
    coll = db[name]
    skipped = 0
    if resume:
        have = existing_values(coll, key)
        before = len(docs)
        docs = [d for d in docs if d[key] not in have]
        skipped = before - len(docs)
        log(f"{name}: --resume skips {skipped} documents already present (by {key}); {len(docs)} to insert")
    inserted, errors, t0 = 0, {}, clock()
    for i in range(0, len(docs), BATCH):
        part = docs[i:i + BATCH]
        n_ok, errs = P.insert_all(coll, part, uri, log, label=f"{name} insert")
        inserted += n_ok
        for k, v in errs.items():
            errors[k] = errors.get(k, 0) + v
        data_mb, store_mb = total_data_mb(db)
        log(f"{name}: batch {i // BATCH + 1}: {inserted} of {len(docs)} inserted, elapsed {clock() - t0:.1f} s, server data size {data_mb:.2f} MB, storage {store_mb:.2f} MB (M, both collections)")
        if errs:
            return inserted, skipped, "insert error", errors
        if data_mb > max_mb:
            log(f"STOP: the data size {data_mb:.1f} MB passed --max-mb {max_mb}; no further documents were inserted")
            return inserted, skipped, "max-mb", errors
    return inserted, skipped, None, errors


def create_indexes(db, uri, log, clock, sleep):
    """Regular indexes and the Atlas Search index; returns the number of index errors."""
    coll, errors = db[COLL_SENT], 0
    for spec in ("accession", [("cik", 1), ("year", 1)], "section"):
        try:
            t = clock()
            name = coll.create_index(spec)
            log(f"index {name}: created in {clock() - t:.1f} s (M)")
        except Exception as e:  # noqa: BLE001
            errors += 1
            log(f"index {spec} failed: {P.describe_error(e, uri)}")
    try:
        if any(True for _ in coll.list_search_indexes(SEARCH_INDEX)):
            log(f"search index {SEARCH_INDEX}: already exists (kept)")
            return errors
        from pymongo.operations import SearchIndexModel
        t = clock()
        coll.create_search_index(SearchIndexModel(definition={"mappings": {"dynamic": False, "fields": {"text": {"type": "string"}}}}, name=SEARCH_INDEX))
        built = P.wait_queryable(coll, SEARCH_INDEX, clock, sleep, log)
        if built is None:
            errors += 1
            log(f"search index {SEARCH_INDEX}: not queryable within {P.INDEX_WAIT_S} s (it may still be building; check the Atlas UI)")
        else:
            log(f"search index {SEARCH_INDEX} on text: queryable after {clock() - t:.1f} s (M)")
    except Exception as e:  # noqa: BLE001
        errors += 1
        log(f"search index creation failed: {P.describe_error(e, uri)}")
    return errors


def run(client, max_mb=MAX_MB, resume=False, routed_path=ROUTED, parse_root=PARSE_ROOT, filings=FILINGS, company_year=COMPANY_YEAR,
        uri="", log=print, clock=time.perf_counter, sleep=time.sleep):
    db = client[DB_NAME]
    present = [c for c in (COLL_SENT, COLL_CY) if c in db.list_collection_names()]
    if present and not resume:
        raise StopRun(f"{DB_NAME}.{', '.join(present)} already exist; refusing --run (use --resume to continue, or --cleanup)")
    frame = prepare_sentences(routed_path, parse_root, filings)
    cy = company_year_docs(company_year)
    log(f"prepared {len(cy)} company-year documents and {len(frame)} sentence documents (sids unique, all with text)")
    out = {}
    for name, docs, key in ((COLL_CY, cy, "accession"), (COLL_SENT, None, "sid")):
        if docs is None:
            docs = sentence_docs(frame)
        n, skipped, why, errs = load_collection(db, name, docs, key, resume, max_mb, uri, log, clock)
        out[name] = {"inserted": n, "skipped": skipped, "stopped": why, "errors": sum(errs.values())}
        if why:
            log(f"load stopped in {name} ({why}); no index was created; continue with --resume (and a larger --max-mb if the limit was the cause)")
            log(f"error counts: insert {sum(e['errors'] for e in out.values())}")
            return out
    index_errors = create_indexes(db, uri, log, clock, sleep)
    data_mb, store_mb = total_data_mb(db)
    log(f"load finished: {COLL_CY} {out[COLL_CY]['inserted']} inserted, {COLL_SENT} {out[COLL_SENT]['inserted']} inserted; "
        f"server data size {data_mb:.2f} MB, storage {store_mb:.2f} MB (M)")
    log(f"error counts: insert 0, index {index_errors}")
    out["index_errors"] = index_errors
    return out


def cleanup(client, confirm=input, log=print):
    db = client[DB_NAME]
    present = [c for c in (COLL_SENT, COLL_CY) if c in db.list_collection_names()]
    if not present:
        log(f"nothing to drop in {DB_NAME}")
        return []
    log(f"collections to drop in {DB_NAME}: {', '.join(present)}")
    if confirm(f"type {DB_NAME} to drop them: ").strip() != DB_NAME:
        log("not confirmed; nothing dropped")
        return []
    for c in present:
        db[c].drop()
    log(f"dropped: {', '.join(present)}")
    return present


def main(argv=None, client_factory=P.open_client, confirm=input, log=print, paths=None):
    ap = argparse.ArgumentParser(description="Atlas loader (database aiwr)")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--dry-run", action="store_true", help="default: no network, counts and an estimated size")
    g.add_argument("--run", action="store_true")
    g.add_argument("--cleanup", action="store_true")
    ap.add_argument("--max-mb", type=float, default=MAX_MB, help="stop when the data size passes this many MB (default 350)")
    ap.add_argument("--resume", action="store_true", help="with --run: skip documents already inserted")
    a = ap.parse_args(argv)
    paths = paths or {}
    pick = lambda *keys: {k: paths[k] for k in keys if k in paths}  # noqa: E731
    if a.resume and not a.run:
        log("STOP: --resume only works with --run")
        return 1
    try:
        if not (a.run or a.cleanup):
            dry_run(max_mb=a.max_mb, log=log, **pick("routed_path", "parse_root", "filings", "company_year"))
            return 0
        uri = P.get_uri()
        try:
            client = client_factory(uri)
            if a.run:
                run(client, max_mb=a.max_mb, resume=a.resume, uri=uri, log=log, **pick("routed_path", "parse_root", "filings", "company_year"))
            else:
                cleanup(client, confirm=confirm, log=log)
        except StopRun:
            raise
        except Exception as e:  # noqa: BLE001
            log(f"STOP: {P.describe_error(e, uri)}")
            return 1
        return 0
    except StopRun as e:
        log(f"STOP: {P.scrub(str(e), os.environ.get(P.URI_ENV) or '')}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
