"""Atlas Search access for the optional dashboard page "Sentences". No Streamlit import; pymongo is imported only inside the default client
factory and inside enabled(), so the dashboard runs without the package.

The connection string comes only from the environment variable MDB_MCP_CONNECTION_STRING (the read-only user of the MongoDB MCP server); it is read
inside default_client_factory(), is never printed, logged or returned, and nothing here writes it anywhere. Database aiwr, collection sentences.

search_sentences(client_factory, year, section, label, word, limit=5) returns (total, rows):
  total: int, the number of matching sentences; rows: at most 5 dicts with exactly the keys accession, year, section, final_label, snippet
  (snippet = the first 300 characters of the sentence). The full sentence field and cik are never returned; the snippet is public filing text and can name companies or products.
  On any exception it returns ("error", "<exception class name>") and nothing else of the exception.
With a non-empty word (stripped, at most 60 characters, no other processing) the search is one Atlas Search stage on the index text_idx (field text)
followed by a $match with the chosen filters (year as int, section, final_label; only chosen values; no $match stage when nothing is chosen):
the filters come after $search because the field mapping of text_idx for filters was not checked. Without a word: countDocuments and find with the
same filters. serverSelectionTimeoutMS 5000 and maxTimeMS 8000. Assumptions about pymongo: aggregate(pipeline, maxTimeMS=...),
count_documents(filter, maxTimeMS=...), find(filter, projection, limit=..., max_time_ms=...).
"""
import os

URI_ENV = "MDB_MCP_CONNECTION_STRING"
DB_NAME = "aiwr"
COLLECTION = "sentences"
SEARCH_INDEX = "text_idx"
SEARCH_PATH = "text"
MAX_WORD = 60
MAX_ROWS = 5
SNIPPET_CHARS = 300
SERVER_SELECTION_TIMEOUT_MS = 5000
MAX_TIME_MS = 8000
FIELDS = ("accession", "year", "section", "final_label", "snippet")
PROJECTION = {"_id": 0, "accession": 1, "year": 1, "section": 1, "final_label": 1, "snippet": {"$substrCP": ["$text", 0, SNIPPET_CHARS]}}
ALL = "All"


def enabled():
    """True only if the environment variable is set and pymongo imports."""
    if not os.environ.get(URI_ENV):
        return False
    try:
        import pymongo  # noqa: F401
    except ImportError:
        return False
    return True


def default_client_factory():
    import pymongo
    return pymongo.MongoClient(os.environ[URI_ENV], serverSelectionTimeoutMS=SERVER_SELECTION_TIMEOUT_MS)


def clean_word(word):
    """The search word: stripped and cut to 60 characters; nothing else is done to it."""
    return (word or "").strip()[:MAX_WORD]


def build_filters(year=None, section=None, label=None):
    """Filters for the chosen values only (None, an empty string and 'All' mean not chosen)."""
    f = {}
    if year not in (None, "", ALL):
        f["year"] = int(year)
    if section not in (None, "", ALL):
        f["section"] = str(section)
    if label not in (None, "", ALL):
        f["final_label"] = str(label)
    return f


def search_stages(word, filters):
    stages = [{"$search": {"index": SEARCH_INDEX, "text": {"query": word, "path": SEARCH_PATH}}}]
    if filters:
        stages.append({"$match": dict(filters)})
    return stages


def pipelines(word, filters, limit=MAX_ROWS):
    """(total pipeline, rows pipeline) of the search with a word."""
    base = search_stages(word, filters)
    return base + [{"$count": "n"}], base + [{"$limit": limit}, {"$project": dict(PROJECTION)}]


def clean_row(doc):
    """Exactly the five allowed fields, the snippet cut to 300 characters; every other field of the document is dropped."""
    row = {k: doc.get(k) for k in FIELDS}
    if row["snippet"] is not None:
        row["snippet"] = str(row["snippet"])[:SNIPPET_CHARS]
    return row


def search_sentences(client_factory, year, section, label, word, limit=MAX_ROWS):
    client = None
    try:
        limit = max(1, min(int(limit), MAX_ROWS))
        filters, word = build_filters(year, section, label), clean_word(word)
        client = client_factory()
        coll = client[DB_NAME][COLLECTION]
        if word:
            total_pipe, rows_pipe = pipelines(word, filters, limit)
            counted = list(coll.aggregate(total_pipe, maxTimeMS=MAX_TIME_MS))
            total = int(counted[0]["n"]) if counted else 0
            docs = list(coll.aggregate(rows_pipe, maxTimeMS=MAX_TIME_MS))
        else:
            total = int(coll.count_documents(filters, maxTimeMS=MAX_TIME_MS))
            docs = list(coll.find(filters, dict(PROJECTION), limit=limit, max_time_ms=MAX_TIME_MS))
        return total, [clean_row(d) for d in docs][:limit]
    except Exception as e:      # the class name only: a message could contain the connection string
        return "error", type(e).__name__
    finally:
        try:
            if client is not None:
                client.close()
        except Exception:
            pass
