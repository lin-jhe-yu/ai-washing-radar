"""Atlas free-tier probe: how many AI sentences, how many vectors and which indexes fit, and how fast are simple queries.

Run from the repository root. The connection string is read only from the environment variable MONGODB_URI; it is never printed,
never written to a file and never logged (error output is reduced to the exception class and the server error code).
Database: aiwr_probe only. Collections: aiwr_sentences (documents and one Atlas Search index on text) and aiwr_vectors (cached
embeddings and one vector search index).

  python src/serve/atlas_probe.py                    # --dry-run (default): no network, counts and an estimated size only
  python src/serve/atlas_probe.py --run --n 5000     # insert n random sentences, one Atlas Search index, three text queries
  python src/serve/atlas_probe.py --run-vectors --n 5000   # add the cached embeddings of the same sentences, one vector index, three queries
  python src/serve/atlas_probe.py --cleanup          # drop the probe collections after confirmation

Sampling: the n sentences are drawn at random from the 145,414 rows of data/student/sentence_labels_routed.parquet with seed 20261125
(numpy default_rng, without replacement), so --run and --run-vectors use the same sentences.
Embeddings: data/student/emb_cache/<model key>/<hash>.npy holds one chunk of 1,000 consecutive rows of the routed file (the order of
src/classify/student_apply.py); the file name is the first 24 hex characters of the sha256 of the chunk's sentence ids joined by newlines.
A row's vector is therefore row (i mod 1000) of the chunk i div 1000. The script stops if a chunk file cannot be found this way.
Output: counts, sizes and times only; no sentence text and no connection string. Sizes and times are measured (M) on the server or
estimated (E) as marked; the free-tier capacity of 512 MB is an unverified assumption (A) until the owner's run.
"""
import argparse
import hashlib
import os
import sys
import time
from urllib.parse import urlsplit

import numpy as np
import pandas as pd

URI_ENV = "MONGODB_URI"
DB_NAME = "aiwr_probe"
COLL_TEXT = "aiwr_sentences"
COLL_VEC = "aiwr_vectors"
TEXT_INDEX = "text_idx"
VEC_INDEX = "vec_idx"
SEED = 20261125
CHUNK = 1000
BATCH = 500
YEARS = (2022, 2023, 2024, 2025, 2026)
ROUTED = "data/student/sentence_labels_routed.parquet"
PARSE_ROOT = "data/parse10k"
EMB_CACHE = "data/student/emb_cache"
FILINGS = "data/bulk/filings.parquet"
TEXT_QUERIES = ("generative artificial intelligence", "machine learning models", "regulation of artificial intelligence")
N_VECTOR_QUERIES = 3
FREE_TIER_MB = 512  # assumption (A), not verified
INDEX_WAIT_S = 600
INDEX_POLL_S = 5


class StopRun(Exception):
    pass


# ---------------------------------------------------------------------------------------------------------------- data

def sentence_id(accession, section, sentence):
    """Same rule as src/classify/teacher_sample.py (a test checks that they agree)."""
    return hashlib.sha256(f"{accession}\n{section}\n{sentence}".encode("utf-8")).hexdigest()[:16]


def load_routed(path=ROUTED):
    if not os.path.exists(path):
        raise StopRun(f"missing {path}")
    return pd.read_parquet(path, columns=["sid", "year", "section", "accession", "final_label"])


def sentence_lengths(root=PARSE_ROOT, years=YEARS):
    """Lengths in characters of all sentences of data/parse10k/<year>/sentences.parquet (only the sentence column is read)."""
    out = []
    for y in years:
        p = os.path.join(root, str(y), "sentences.parquet")
        if not os.path.exists(p):
            raise StopRun(f"missing {p}")
        out.append(pd.read_parquet(p, columns=["sentence"])["sentence"].str.len().to_numpy())
    return np.concatenate(out)


def load_texts(wanted_sids, root=PARSE_ROOT, years=YEARS):
    """{sid: sentence text} for the wanted sids only (the text stays in memory and goes only to the database)."""
    wanted, out = set(wanted_sids), {}
    for y in years:
        d = pd.read_parquet(os.path.join(root, str(y), "sentences.parquet"), columns=["accession", "section", "sentence"])
        for a, s, t in zip(d["accession"], d["section"], d["sentence"]):
            sid = sentence_id(a, s, t)
            if sid in wanted and sid not in out:
                out[sid] = t
    return out


def cik_map(path=FILINGS):
    f = pd.read_parquet(path, columns=["accession", "cik"]).drop_duplicates("accession")
    return dict(zip(f["accession"], f["cik"].astype(str)))


def sample_rows(n_total, n, seed=SEED):
    if n < 1 or n > n_total:
        raise StopRun(f"--n must be between 1 and {n_total}")
    return np.sort(np.random.default_rng(seed).choice(n_total, size=n, replace=False))


def chunk_file(cache_root, sids):
    """Path of the cached chunk of these sids, or None. Every model directory under the cache root is tried."""
    name = hashlib.sha256("\n".join(sids).encode("utf-8")).hexdigest()[:24] + ".npy"
    if not os.path.isdir(cache_root):
        return None
    for d in sorted(os.listdir(cache_root)):
        p = os.path.join(cache_root, d, name)
        if os.path.isfile(p):
            return p
    return None


def first_chunk_info(routed, cache_root=EMB_CACHE, chunk=CHUNK):
    """(dimension, dtype, rows in the chunk) read from the first chunk file; stops if it cannot be mapped to the sentence ids."""
    sids = list(routed["sid"].iloc[:chunk])
    p = chunk_file(cache_root, sids)
    if p is None:
        raise StopRun("the embedding cache does not hold an array that can be mapped back to the sentence ids (no file named by the hash of the first chunk's ids)")
    a = np.load(p, mmap_mode="r")
    if a.ndim != 2 or a.shape[0] != len(sids):
        raise StopRun(f"the first cached chunk has shape {a.shape}, expected {len(sids)} rows and one vector per row")
    return int(a.shape[1]), str(a.dtype), int(a.shape[0])


def embeddings_for(rows, routed, cache_root=EMB_CACHE, chunk=CHUNK):
    """float32 matrix (len(rows) x dim) of the cached embeddings of the given routed rows; stops if a chunk is missing or misshaped."""
    sids = routed["sid"].to_numpy()
    out, cache = None, {}
    for j, i in enumerate(rows):
        k = int(i) // chunk
        if k not in cache:
            part = [str(s) for s in sids[k * chunk:(k + 1) * chunk]]
            p = chunk_file(cache_root, part)
            if p is None:
                raise StopRun(f"the embedding cache has no file for chunk {k}; the array cannot be mapped back to the sentence ids")
            a = np.load(p)
            if a.ndim != 2 or a.shape[0] != len(part):
                raise StopRun(f"cached chunk {k} has shape {a.shape}, expected {len(part)} rows")
            cache = {k: a}
        a = cache[k]
        if out is None:
            out = np.empty((len(rows), a.shape[1]), dtype=np.float32)
        out[j] = a[int(i) - k * chunk]
    return out


def make_documents(rows, routed, texts, ciks):
    docs = []
    for i in rows:
        r = routed.iloc[int(i)]
        docs.append({"sid": str(r["sid"]), "accession": str(r["accession"]), "cik": ciks.get(r["accession"]), "year": int(r["year"]),
                     "section": str(r["section"]), "final_label": str(r["final_label"]), "text": texts[str(r["sid"])]})
    return docs


def bson_size(doc):
    import bson
    return len(bson.encode(doc))


# ------------------------------------------------------------------------------------------------------------- dry run

def dry_run(routed_path=ROUTED, parse_root=PARSE_ROOT, cache_root=EMB_CACHE, filings=FILINGS, n_probe=5000, log=print):
    routed = load_routed(routed_path)
    n_total = len(routed)
    lens = sentence_lengths(parse_root)
    dim, dtype, _ = first_chunk_info(routed, cache_root)
    log("DRY RUN (no network, nothing written)")
    log(f"{URI_ENV}: {'set' if os.environ.get(URI_ENV) else 'not set'} (the value is never printed)")
    log(f"sentences in {os.path.basename(routed_path)}: {n_total}")
    log(f"sentences in the {len(YEARS)} parse files: {len(lens)}; median sentence length {float(np.median(lens)):.0f} characters (M)")
    log(f"embedding: dimension {dim}, dtype {dtype} (read from one cache file, M)")
    k = min(2000, n_total)
    rows = sample_rows(n_total, k)
    ids = set(routed["sid"].iloc[rows])
    texts = load_texts(ids, parse_root)
    docs = make_documents(rows, routed, texts, cik_map(filings))
    avg = float(np.mean([bson_size(d) for d in docs]))
    itemsize = np.dtype(dtype).itemsize
    vec_bytes = dim * itemsize
    mb = 1024 * 1024
    log(f"average BSON size of a document without a vector: {avg:.0f} bytes (M on a random sample of {k})")
    log(f"estimated documents without vectors: {n_probe} -> {n_probe * avg / mb:.1f} MB; all {n_total} -> {n_total * avg / mb:.1f} MB (E, arithmetic, before any index)")
    log(f"estimated vectors as float32: {vec_bytes} bytes each; {n_probe} -> {n_probe * vec_bytes / mb:.1f} MB; all {n_total} -> {n_total * vec_bytes / mb:.1f} MB (E, arithmetic, without the sid field, the index or overhead)")
    log(f"free-tier capacity assumed {FREE_TIER_MB} MB (A, not verified)")


# ------------------------------------------------------------------------------------------------------- server access

def secrets_of(uri):
    """Substrings of the connection string that must never appear in any output."""
    out = {uri}
    try:
        u = urlsplit(uri)
        out.update(x for x in (u.username, u.password, u.hostname, u.netloc) if x)
        if u.hostname:
            out.update(p for p in u.hostname.split(".") if len(p) >= 4)
    except ValueError:
        pass
    return sorted(out, key=len, reverse=True)


def scrub(text, uri):
    for s in secrets_of(uri):
        if s:
            text = text.replace(s, "<redacted>")
    return text


def describe_error(e, uri):
    """Plain description: class and server error code only (no message, which may contain host or document values)."""
    code = getattr(e, "code", None)
    name = getattr(e, "details", None)
    if isinstance(name, dict) and "codeName" in name:
        name = name["codeName"]
    else:
        name = None
    return scrub(f"{type(e).__name__}" + (f" code {code}" if code is not None else "") + (f" ({name})" if name else ""), uri)


def get_uri():
    uri = os.environ.get(URI_ENV)
    if not uri:
        raise StopRun(f"{URI_ENV} is not set; nothing was done")
    return uri


def open_client(uri):
    try:
        from pymongo import MongoClient
    except ImportError:
        raise StopRun("pymongo is not installed; nothing was installed")
    return MongoClient(uri, serverSelectionTimeoutMS=30000, appname="aiwr-probe")


def coll_stats(db, name):
    s = db.command("collStats", name)
    return {k: s.get(k) for k in ("count", "size", "avgObjSize", "storageSize", "totalIndexSize")}


def wait_queryable(coll, name, clock, sleep, log):
    """Seconds until the Atlas index is queryable (None if not within the wait limit)."""
    t0 = clock()
    while clock() - t0 < INDEX_WAIT_S:
        for ix in coll.list_search_indexes(name):
            if ix.get("queryable"):
                return clock() - t0
            if str(ix.get("status", "")).upper() == "FAILED":
                log(f"index {name}: status FAILED")
                return None
        sleep(INDEX_POLL_S)
    return None


def search_index_size_lines(coll, name):
    out = []
    for ix in coll.list_search_indexes(name):
        for k, v in ix.items():
            if "size" in k.lower() and isinstance(v, (int, float)):
                out.append(f"{k}: {v}")
    return out


def insert_all(coll, docs, uri, log, label="insert"):
    """Insert in batches; returns (inserted, error count by description). Stops at the first failed batch (free-tier limits show up here)."""
    inserted, errors = 0, {}
    for i in range(0, len(docs), BATCH):
        part = docs[i:i + BATCH]
        try:
            coll.insert_many(part, ordered=True)
            inserted += len(part)
        except Exception as e:  # noqa: BLE001 - reduced to class and code
            d = describe_error(e, uri)
            details = getattr(e, "details", None) or {}
            n_err = len(details.get("writeErrors", [])) or 1
            errors[d] = errors.get(d, 0) + n_err
            inserted += int(details.get("nInserted", 0) or 0)
            log(f"{label}: batch starting at {i} failed ({d}); stopping the inserts")
            break
    return inserted, errors


def print_stats(db, name, log, tag):
    try:
        s = coll_stats(db, name)
        mb = 1024 * 1024
        log(f"{tag} {name}: documents {s['count']}, data size {s['size'] / mb:.2f} MB, average document {s['avgObjSize']:.0f} bytes, "
            f"storage {s['storageSize'] / mb:.2f} MB, regular index size {s['totalIndexSize'] / mb:.2f} MB (M, server statistics)")
        return s
    except Exception as e:  # noqa: BLE001
        log(f"{tag} statistics unavailable ({type(e).__name__})")
        return None


# --------------------------------------------------------------------------------------------------------------- --run

def run_text(client, n, routed_path=ROUTED, parse_root=PARSE_ROOT, filings=FILINGS, uri="", log=print, clock=time.perf_counter, sleep=time.sleep):
    db = client[DB_NAME]
    if COLL_TEXT in db.list_collection_names():
        raise StopRun(f"{DB_NAME}.{COLL_TEXT} already exists; refusing --run (use --cleanup first)")
    routed = load_routed(routed_path)
    rows = sample_rows(len(routed), n)
    texts = load_texts(set(routed["sid"].iloc[rows]), parse_root)
    docs = make_documents(rows, routed, texts, cik_map(filings))
    missing = n - len(texts)
    log(f"documents prepared: {len(docs)} (seed {SEED}); sentences without a text in the parse files: {missing}")
    coll = db[COLL_TEXT]
    t0 = clock()
    inserted, errors = insert_all(coll, docs, uri, log)
    log(f"inserted {inserted} of {len(docs)} in {clock() - t0:.1f} s (M); insert errors: {sum(errors.values())} {errors if errors else ''}".rstrip())
    print_stats(db, COLL_TEXT, log, "after insert")
    index_errors = 0
    if inserted:
        try:
            from pymongo.operations import SearchIndexModel
            t1 = clock()
            coll.create_search_index(SearchIndexModel(definition={"mappings": {"dynamic": False, "fields": {"text": {"type": "string"}}}}, name=TEXT_INDEX))
            built = wait_queryable(coll, TEXT_INDEX, clock, sleep, log)
            if built is None:
                index_errors += 1
                log(f"search index {TEXT_INDEX}: not queryable within {INDEX_WAIT_S} s; queries skipped")
            else:
                log(f"search index {TEXT_INDEX} on text: build time {clock() - t1:.1f} s until queryable (M)")
        except Exception as e:  # noqa: BLE001
            index_errors += 1
            built = None
            log(f"search index creation failed: {describe_error(e, uri)}")
    else:
        built = None
    s = print_stats(db, COLL_TEXT, log, "after index")
    sz = search_index_size_lines(coll, TEXT_INDEX) if built is not None else []
    log("search index size reported by the server: " + ("; ".join(sz) if sz else "not reported by the server statistics (read it in the Atlas UI)"))
    query_errors = 0
    if built is not None:
        for q in TEXT_QUERIES:
            t = clock()
            try:
                res = list(coll.aggregate([{"$search": {"index": TEXT_INDEX, "text": {"query": q, "path": "text"}}}, {"$limit": 10}, {"$project": {"_id": 0, "sid": 1}}]))
                log(f"text query {TEXT_QUERIES.index(q) + 1} of {len(TEXT_QUERIES)}: {len(res)} results, {1000 * (clock() - t):.0f} ms (M, one call each, n = 1)")
            except Exception as e:  # noqa: BLE001
                query_errors += 1
                log(f"text query {TEXT_QUERIES.index(q) + 1} failed: {describe_error(e, uri)}")
    log(f"error counts: insert {sum(errors.values())}, index {index_errors}, query {query_errors}")
    return {"inserted": inserted, "stats": s, "errors": {"insert": sum(errors.values()), "index": index_errors, "query": query_errors}}


# ------------------------------------------------------------------------------------------------------- --run-vectors

def binary_vector(v):
    """BSON binary float32 vector, or raises (the caller reports and falls back to a plain list)."""
    from bson.binary import Binary, BinaryVectorDtype
    return Binary.from_vector(v.astype(np.float32).tolist(), BinaryVectorDtype.FLOAT32)


def run_vectors(client, n, routed_path=ROUTED, cache_root=EMB_CACHE, uri="", log=print, clock=time.perf_counter, sleep=time.sleep, to_binary=binary_vector):
    db = client[DB_NAME]
    if COLL_VEC in db.list_collection_names():
        raise StopRun(f"{DB_NAME}.{COLL_VEC} already exists; refusing --run-vectors (use --cleanup first)")
    routed = load_routed(routed_path)
    dim, dtype, _ = first_chunk_info(routed, cache_root)
    rows = sample_rows(len(routed), n)
    emb = embeddings_for(rows, routed, cache_root)
    sids = [str(s) for s in routed["sid"].to_numpy()[rows]]
    log(f"embeddings read from the cache: {emb.shape[0]} x {emb.shape[1]}, dtype {emb.dtype} (cached dtype {dtype}); same sentences as --run (seed {SEED})")
    fmt = "binary float32"
    try:
        to_binary(emb[0])
    except Exception as e:  # noqa: BLE001
        fmt = f"plain float array (binary vector format unavailable: {type(e).__name__})"
    log(f"vector format: {fmt}")
    coll = db[COLL_VEC]

    def docs_in(binary):
        return [{"sid": s, "embedding": (to_binary(v) if binary else v.tolist())} for s, v in zip(sids, emb)]

    t0 = clock()
    inserted, errors = insert_all(coll, docs_in(fmt.startswith("binary")), uri, log)
    if fmt.startswith("binary") and inserted == 0 and errors:
        log("the server refused the binary format; dropping the empty collection and retrying with plain float arrays")
        coll.drop()
        fmt = "plain float array (the server refused the binary format)"
        inserted, errors = insert_all(coll, docs_in(False), uri, log)
    log(f"inserted {inserted} of {len(sids)} vectors in {clock() - t0:.1f} s, format {fmt} (M); insert errors: {sum(errors.values())} {errors if errors else ''}".rstrip())
    s = print_stats(db, COLL_VEC, log, "after insert")
    if s and s.get("count"):
        log(f"storage per vector: {s['storageSize'] / s['count']:.0f} bytes of storage, {s['size'] / s['count']:.0f} bytes of data; a float32 vector alone is {dim * 4} bytes (M, E for the division)")
    index_errors, built = 0, None
    if inserted:
        try:
            from pymongo.operations import SearchIndexModel
            t1 = clock()
            coll.create_search_index(SearchIndexModel(definition={"fields": [{"type": "vector", "path": "embedding", "numDimensions": dim, "similarity": "cosine"}]},
                                                      name=VEC_INDEX, type="vectorSearch"))
            built = wait_queryable(coll, VEC_INDEX, clock, sleep, log)
            if built is None:
                index_errors += 1
                log(f"vector index {VEC_INDEX}: not queryable within {INDEX_WAIT_S} s; queries skipped")
            else:
                log(f"vector index {VEC_INDEX} ({dim} dimensions, cosine): build time {clock() - t1:.1f} s until queryable (M)")
        except Exception as e:  # noqa: BLE001
            index_errors += 1
            log(f"vector index creation failed: {describe_error(e, uri)}")
    sz = search_index_size_lines(coll, VEC_INDEX) if built is not None else []
    log("vector index size reported by the server: " + ("; ".join(sz) if sz else "not reported by the server statistics (read it in the Atlas UI)"))
    query_errors = 0
    if built is not None:
        qrows = range(min(N_VECTOR_QUERIES, len(sids)))
        for j in qrows:
            qv = to_binary(emb[j]) if fmt.startswith("binary") else emb[j].tolist()
            t = clock()
            try:
                res = list(coll.aggregate([{"$vectorSearch": {"index": VEC_INDEX, "path": "embedding", "queryVector": qv, "numCandidates": 100, "limit": 10}},
                                           {"$project": {"_id": 0, "sid": 1}}]))
                log(f"nearest-neighbour query {j + 1} of {len(qrows)}: {len(res)} results, {1000 * (clock() - t):.0f} ms (M, one call each, n = 1)")
            except Exception as e:  # noqa: BLE001
                query_errors += 1
                log(f"nearest-neighbour query {j + 1} failed: {describe_error(e, uri)}")
    log(f"error counts: insert {sum(errors.values())}, index {index_errors}, query {query_errors}")
    return {"inserted": inserted, "format": fmt, "stats": s, "errors": {"insert": sum(errors.values()), "index": index_errors, "query": query_errors}}


# ---------------------------------------------------------------------------------------------------------------- cleanup

def cleanup(client, confirm=input, log=print):
    db = client[DB_NAME]
    present = [c for c in (COLL_TEXT, COLL_VEC) if c in db.list_collection_names()]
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


# -------------------------------------------------------------------------------------------------------------------- main

def main(argv=None, client_factory=open_client, confirm=input, log=print, paths=None):
    ap = argparse.ArgumentParser(description="Atlas free-tier probe (database aiwr_probe only)")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--dry-run", action="store_true", help="default: no network, counts and an estimated size")
    g.add_argument("--run", action="store_true")
    g.add_argument("--run-vectors", action="store_true")
    g.add_argument("--cleanup", action="store_true")
    ap.add_argument("--n", type=int, default=5000)
    a = ap.parse_args(argv)
    paths = paths or {}  # for tests: routed_path, parse_root, cache_root, filings
    pick = lambda *keys: {k: paths[k] for k in keys if k in paths}  # noqa: E731
    try:
        if not (a.run or a.run_vectors or a.cleanup):
            dry_run(n_probe=a.n, log=log, **pick("routed_path", "parse_root", "cache_root", "filings"))
            return 0
        uri = get_uri()
        try:
            client = client_factory(uri)
            if a.run:
                run_text(client, a.n, uri=uri, log=log, **pick("routed_path", "parse_root", "filings"))
            elif a.run_vectors:
                run_vectors(client, a.n, uri=uri, log=log, **pick("routed_path", "cache_root"))
            else:
                cleanup(client, confirm=confirm, log=log)
        except StopRun:
            raise
        except Exception as e:  # noqa: BLE001
            log(f"STOP: {describe_error(e, uri)}")
            return 1
        return 0
    except StopRun as e:
        log(f"STOP: {scrub(str(e), os.environ.get(URI_ENV) or '')}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
