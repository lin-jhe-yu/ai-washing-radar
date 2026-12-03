"""Engine of the optional dashboard page "Ask": Gemini with six fixed read-only functions that call the MongoDB MCP server. No Streamlit import.

The model never writes queries and never sees a connection id. It calls fixed functions; this code validates the arguments, builds the MongoDB
pipelines and sends them through the MCP tools count and aggregate (after list-connections gave the connection id, as src/serve/mcp_probe.py does).
No function returns cik values, company names or any sentence text (the model never sees sentence text); a ranking of companies is impossible by design.

Reused, not copied: src/serve/mcp_probe.py (result parsing, connection id, scrub, name rule, process table) and src/serve/gemini_probe.py (HTTP
transport with scrubbed errors, price table, response helpers); both import without side effects. The mcp package is imported only inside
real_session_cm(), so this module and its tests run without it. Nothing here prints, and nothing writes except the spending ledger.
Secrets: the key is read from GEMINI_API_KEY and passed only to the transport; the connection id lives inside McpBridge.
"""
import asyncio
import atexit
import concurrent.futures
import contextlib
import datetime
import importlib.util
import json
import os
import re
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src", "serve"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import atlas_search as AS
import fact_cards as FC
import gemini_probe as GP
import mcp_probe as MP

G = GP.G
KEY_ENV = G.KEY_ENV
MODEL = "gemini-3.5-flash-lite"
MAX_OUTPUT_TOKENS = 600
MAX_ROUNDS = 6                 # function-call rounds per question
QUESTION_TIMEOUT_S = 60
RETRY_PAUSES_S = (2, 5)        # pauses before the two retries of an HTTP 503
MCP_CALL_TIMEOUT_S = 30
MCP_START_TIMEOUT_S = 60
SESSION_CAP_USD = 0.50
TOTAL_CAP_USD = 2.50
LEDGER_PATH = "~/.aiwr/ask_spend.json"
SAVED_EXAMPLES = os.path.join(ROOT, "docs", "qa", "ask_saved_examples.json")
DB = "aiwr"
MAX_WORD = 60
MAX_EXAMPLES = 3
MAX_ROWS = 20
MAX_RESULT_CHARS = 4000
EXAMPLE_PROJECTION = {"_id": 0, "accession": 1, "year": 1, "section": 1, "final_label": 1}      # no text and no snippet
YEARS = (2022, 2023, 2024, 2025, 2026)
SECTIONS = ("Business", "MD&A", "Risk Factors")
LABELS = ("concrete", "vague", "risk")
SOURCES = ("student", "teacher")
BY_FIELDS = ("year", "section", "final_label", "label_source")
DISTINCT_FIELDS = ("accession", "cik")
STATS = ("p0", "share_n_equals_1")
SAVED_BANNER = "The API did not answer. This is a saved example, not a new answer."
NOT_SHOWN = "result not shown"

PROJECT_INSTRUCTIONS = """You are connected to a read-only MongoDB database through MCP. Database aiwr has two collections.
sentences: one document per AI-related sentence of a 10-K, with fields sid, accession, cik, year (filing year), section (Business, MD&A or Risk Factors), final_label (concrete, vague or risk), label_source (student or teacher), and text.
company_year: one document per operating-company 10-K, with fields accession, cik, filing_year, c, n, main_population, specificity, rank_specificity, rank_rd_over_revenue, gap, rd, revenue and related columns.
Answer questions about this data by querying it with the database tools.
"""

RULES = """
Rules for this chat:
- You cannot write database queries. You can only call the provided functions. Each one is read-only and returns numbers or a few filing references (accession, year, section, label).
- Answer only from the function results. If the information is not in the database or no function can give it, say so plainly. The database has no 8-K data, no Item 4.02 data and no company names.
- Never name, rank or list companies, and never say that any company misleads, lies or washes. If asked to, explain that the data cannot do that.
- The labels and the score measure how specific a claim is, not whether it is true.
- Quote numbers exactly as returned.
- Answer in the language of the question.
- You never see sentence text. If asked for example sentences or quotes, give the references returned and say that the Sentences page shows the text for an accession.
- State the population and the filters that a number covers (for example the main population or all 10-Ks). Quote numbers as returned in the result, which are already rounded.
- Context cards: when cards are given and the question or action is about them, use only the cards and the function results, name the status and the limits of a card when you explain it, and never add a cause that a card does not state. If a question is not about the selected cards, ignore the cards and do not mention them. Never combine cards into a new conclusion. Never name, rank or list companies.
- Write plain text only: no LaTeX and no dollar signs; write p0 as p0.
- Insight answers have four labeled sections; the interpretation is one hedged sentence marked as not measured and never states a cause.
- Keep answers short.
"""
SYSTEM_PROMPT = PROJECT_INSTRUCTIONS + RULES


# ------------------------------------------------------------------------------------------------------------------ validation

def _year(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or int(v) != v or int(v) not in YEARS:
        return None, "must be an integer from 2022 to 2026"
    return int(v), None


def _enum(allowed):
    def check(v):
        if not isinstance(v, str) or v not in allowed:
            return None, "must be one of " + ", ".join(allowed)
        return v, None
    return check


def _word(v):
    if not isinstance(v, str):
        return None, "must be text"
    w = v.strip()
    if len(w) > MAX_WORD:
        return None, f"must have at most {MAX_WORD} characters"
    return (w or None), None


def _bool(v):
    if not isinstance(v, bool):
        return None, "must be true or false"
    return v, None


def _limit(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or int(v) != v or int(v) < 1:
        return None, "must be an integer of at least 1"
    return min(int(v), MAX_EXAMPLES), None


SENT_FILTERS = {"year": _year, "section": _enum(SECTIONS), "final_label": _enum(LABELS), "label_source": _enum(SOURCES)}
CY_FILTERS = {"filing_year": _year, "main_population": _bool}
SPECS = {
    "count_sentences": {"params": {**SENT_FILTERS, "word": _word}, "required": ()},
    "group_sentences": {"params": {"by": _enum(BY_FIELDS), **SENT_FILTERS}, "required": ("by",)},
    "distinct_sentences": {"params": {"field": _enum(DISTINCT_FIELDS), **SENT_FILTERS}, "required": ("field",)},
    "example_sentences": {"params": {"word": _word, "year": _year, "section": _enum(SECTIONS), "final_label": _enum(LABELS), "limit": _limit},
                          "required": ("word",)},
    "count_company_years": {"params": dict(CY_FILTERS), "required": ()},
    "company_year_stats": {"params": {"stat": _enum(STATS), **CY_FILTERS}, "required": ("stat",)},
}


def validate(name, args):
    """(clean arguments, None) or (None, error text for the model). Nothing is sent anywhere here."""
    spec = SPECS.get(name)
    if spec is None:
        return None, "unknown function"
    if args is None:
        args = {}
    if not isinstance(args, dict):
        return None, "arguments must be an object"
    unknown = sorted(str(k)[:30] for k in args if k not in spec["params"])
    if unknown:
        return None, "unknown argument(s): " + ", ".join(unknown)
    clean = {}
    for key, check in spec["params"].items():
        v = args.get(key)
        if v is None:
            if key in spec["required"]:
                return None, f"{key} is required"
            continue
        val, err = check(v)
        if err:
            return None, f"{key} {err}"
        if val is not None:
            clean[key] = val
        elif key in spec["required"]:
            return None, f"{key} is required"
    return clean, None


# ------------------------------------------------------------------------------------------------------------------ pipelines

def _match(filters):
    return [{"$match": dict(filters)}] if filters else []


def _search(word):
    return {"$search": {"index": AS.SEARCH_INDEX, "text": {"query": word, "path": AS.SEARCH_PATH}}}


def _sent_filters(c):
    return {k: c[k] for k in ("year", "section", "final_label", "label_source") if k in c}


POP_MAIN = "main population"
POP_ALL = "all company-year documents"


def _main_population(name, c):
    """True when the main population (the registered definition) is used. p0 and the share default to it; a count without the argument covers all documents."""
    if name == "company_year_stats":
        return c.get("main_population", True) is True
    return c.get("main_population") is True


def population_label(name, c):
    return POP_MAIN if _main_population(name, c) else POP_ALL


def _cy_filters(name, c):
    f = {k: c[k] for k in ("filing_year",) if k in c}
    if _main_population(name, c):
        f["main_population"] = True      # False or omitted for a count means no filter on this field: all documents
    return f


def build_call(name, c):
    """(MCP tool, arguments without connectionId) for validated arguments c."""
    sent = {"database": DB, "collection": "sentences"}
    cy = {"database": DB, "collection": "company_year"}
    if name == "count_sentences":
        f = _sent_filters(c)
        if c.get("word"):
            return "aggregate", {**sent, "pipeline": [_search(c["word"])] + _match(f) + [{"$count": "n"}]}
        return "count", {**sent, "query": f}
    if name == "group_sentences":
        return "aggregate", {**sent, "pipeline": _match(_sent_filters(c)) + [{"$group": {"_id": "$" + c["by"], "n": {"$sum": 1}}}, {"$sort": {"_id": 1}}]}
    if name == "distinct_sentences":
        return "aggregate", {**sent, "pipeline": _match(_sent_filters(c)) + [{"$group": {"_id": "$" + c["field"]}}, {"$count": "n"}]}
    if name == "example_sentences":
        return "aggregate", {**sent, "pipeline": [_search(c["word"])] + _match(_sent_filters(c)) + [{"$limit": c.get("limit", MAX_EXAMPLES)}, {"$project": dict(EXAMPLE_PROJECTION)}]}
    if name == "count_company_years":
        return "count", {**cy, "query": _cy_filters(name, c)}
    if name == "company_year_stats":
        f = _match(_cy_filters(name, c))
        if c["stat"] == "p0":
            tail = [{"$group": {"_id": None, "c": {"$sum": "$c"}, "n": {"$sum": "$n"}}},
                    {"$project": {"_id": 0, "p0": {"$cond": [{"$eq": ["$n", 0]}, None, {"$divide": ["$c", "$n"]}]}}}]
        else:
            tail = [{"$group": {"_id": None, "total": {"$sum": 1}, "ones": {"$sum": {"$cond": [{"$eq": ["$n", 1]}, 1, 0]}}}},
                    {"$project": {"_id": 0, "share": {"$cond": [{"$eq": ["$total", 0]}, None, {"$multiply": [100, {"$divide": ["$ones", "$total"]}]}]}}}]
        return "aggregate", {**cy, "pipeline": f + tail}
    raise ValueError("unknown function")


def declarations():
    """The function declarations sent to Gemini (names, descriptions and parameter schemas of the six fixed functions)."""
    def p(kind, desc, **kw):
        return {"type": kind, "description": desc, **kw}
    year = p("integer", "Filing year, 2022 to 2026")
    section = p("string", "Section of the 10-K", enum=list(SECTIONS))
    label = p("string", "How specific the sentence is", enum=list(LABELS))
    source = p("string", "Who labeled the sentence", enum=list(SOURCES))
    word = p("string", "Search word (at most 60 characters)")
    filt = {"year": year, "section": section, "final_label": label, "label_source": source}
    cy = {"filing_year": year, "main_population": p("boolean", "true: only the main population of 10-Ks used for the gap score; false: all company-year documents")}

    def decl(name, desc, props, required=()):
        d = {"name": name, "description": desc, "parameters": {"type": "object", "properties": props}}
        if required:
            d["parameters"]["required"] = list(required)
        return d
    return [
        decl("count_sentences", "Number of AI sentences, optionally filtered, optionally containing a word.", {**filt, "word": word}),
        decl("group_sentences", "Number of AI sentences grouped by year, section, final_label or label_source.",
             {"by": p("string", "Grouping field", enum=list(BY_FIELDS)), **filt}, ("by",)),
        decl("distinct_sentences", "Number of distinct filings (accession) or distinct companies (cik) that have AI sentences; returns only the number.",
             {"field": p("string", "accession or cik", enum=list(DISTINCT_FIELDS)), **filt}, ("field",)),
        decl("example_sentences", "At most 3 example references (accession, year, section, final_label) of sentences that contain a word. Example sentences are not shown here; the Sentences page shows the text for an accession.",
             {"word": word, "year": year, "section": section, "final_label": label, "limit": p("integer", "At most 3")}, ("word",)),
        decl("count_company_years", "Number of company-year documents (10-Ks), optionally filtered. Without main_population the count covers all company-year documents; the result states the population.", cy),
        decl("company_year_stats", "p0 (sum of c divided by sum of n) or share_n_equals_1 (percent of 10-Ks with n equal to 1); returns only the number. p0 and the share use the main population unless main_population is false; always state the population.",
             {"stat": p("string", "Statistic", enum=list(STATS)), **cy}, ("stat",)),
    ]


# ------------------------------------------------------------------------------------------------------------------ result shaping

NUMBER_KEYS = ("n", "count", "p0", "share")
ROUNDING = {"p0": 4, "share": 1}      # decimals of the shaped p0 and of the share (percent)
ENUM_VALUES = SECTIONS + LABELS + SOURCES


def _unwrap(v):
    if isinstance(v, dict) and len(v) == 1:
        (k, x), = v.items()
        if k in ("$numberInt", "$numberLong"):
            try:
                return int(x)
            except (TypeError, ValueError):
                return None
        if k in ("$numberDouble", "$numberDecimal"):
            try:
                return float(x)
            except (TypeError, ValueError):
                return None
    return v


def _is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _shape_doc(d):
    out = {}
    for k in NUMBER_KEYS:
        v = _unwrap(d.get(k))
        if _is_number(v):
            if k in ROUNDING and isinstance(v, float):
                v = round(v, ROUNDING[k])
            out[k] = v
    if d.get("population") in (POP_MAIN, POP_ALL):
        out["population"] = d["population"]
    for k, allowed in (("section", SECTIONS), ("final_label", LABELS)):
        if d.get(k) in allowed:
            out[k] = d[k]
    y = _unwrap(d.get("year"))
    if _is_number(y) and int(y) == y and int(y) in YEARS:
        out["year"] = int(y)
    if isinstance(d.get("accession"), str) and re.fullmatch(r"[0-9]{10}-[0-9]{2}-[0-9]{6}", d["accession"]):
        out["accession"] = d["accession"]
    i = _unwrap(d.get("_id"))
    if (_is_number(i) and int(i) == i and int(i) in YEARS) or (isinstance(i, str) and i in ENUM_VALUES):
        out["_id"] = int(i) if _is_number(i) else i
    return out


def shape_result(tool, res, population=None):
    """The result text for the model: only the allowed keys of at most 20 rows and at most 4,000 characters, or 'result not shown'."""
    rows = []
    if tool == "count":
        n = MP.count_of_count_tool(res)
        if n is not None:
            rows = [{"count": n}]
    if not rows:
        for t in MP.result_texts(res):
            for obj in MP.json_objects(t):
                docs = obj if isinstance(obj, list) else [obj]
                rows += [x for x in (_shape_doc(d) for d in docs if isinstance(d, dict)) if x]
    rows = rows[:MAX_ROWS]
    if population:
        rows = [{**r, "population": population} for r in rows]
    while rows:
        text = json.dumps({"rows": rows}, separators=(",", ":"))
        if len(text) <= MAX_RESULT_CHARS:
            return text
        rows = rows[:-1]
    return NOT_SHOWN


def execute(name, args, mcp_call, steps, clock=time.monotonic):
    """One function call of the model: validate, build, call the MCP tool, shape. Returns the text for the model; appends a step (no results)."""
    clean, err = validate(name, args)
    step = {"function": str(name)[:40], "arguments": args if isinstance(args, dict) else {}, "mcp_tool": None, "elapsed": None}
    steps.append(step)
    if err:
        step["error"] = err
        return "error: " + err
    tool, arguments = build_call(name, clean)
    step["arguments"], step["mcp_tool"] = clean, tool
    t0 = clock()
    try:
        res = mcp_call(tool, arguments)
    except Exception as e:      # the class only
        step["elapsed"] = round(clock() - t0, 2)
        step["error"] = type(e).__name__
        return "error: the database call failed"
    step["elapsed"] = round(clock() - t0, 2)
    if MP.pick(res, "is_error", "isError", default=False):
        step["error"] = "tool error"
        return "error: the database call failed"
    pop = population_label(name, clean) if name in ("count_company_years", "company_year_stats") else None
    return shape_result(tool, res, pop)


# ------------------------------------------------------------------------------------------------------------------ spending

class Ledger:
    """Cumulative spending in a small JSON file outside the repository, created with owner-only permissions. A damaged file counts as the cap."""

    def __init__(self, path=LEDGER_PATH):
        self.path = os.path.expanduser(path)

    def total(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                return float(json.load(f)["total_usd"])
        except FileNotFoundError:
            return 0.0
        except (OSError, ValueError, KeyError, TypeError):
            return TOTAL_CAP_USD

    def add(self, usd):
        total = self.total() + float(usd)
        folder = os.path.dirname(self.path) or "."
        os.makedirs(folder, mode=0o700, exist_ok=True)
        tmp = self.path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"total_usd": round(total, 6)}, f)
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.path)


class Budget:
    def __init__(self, ledger, session_spent=0.0, session_cap=SESSION_CAP_USD, total_cap=TOTAL_CAP_USD):
        self.ledger, self.session_spent, self.session_cap, self.total_cap = ledger, float(session_spent), session_cap, total_cap

    def blocked(self):
        """None, 'session' or 'total'."""
        if self.session_spent >= self.session_cap:
            return "session"
        if self.ledger.total() >= self.total_cap:
            return "total"
        return None

    def add(self, usd):
        self.session_spent += usd
        self.ledger.add(usd)


# ------------------------------------------------------------------------------------------------------------------ Gemini loop

def generation_config():
    gen = {"temperature": G.TEMPERATURE, "maxOutputTokens": MAX_OUTPUT_TOKENS}
    if MODEL in G.THINKING_LEVEL:
        gen["thinkingConfig"] = {"thinkingLevel": G.THINKING_LEVEL[MODEL]}
    return gen


def request_body(contents, with_functions=True):
    body = {"systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]}, "contents": contents, "generationConfig": generation_config()}
    if with_functions:
        body["tools"] = [{"functionDeclarations": declarations()}]
    return body


def function_calls(resp):
    c = GP.first_content(resp)
    return [p["functionCall"] for p in (c or {}).get("parts", []) if isinstance(p, dict) and isinstance(p.get("functionCall"), dict)]


def _result(text, steps, cost, rounds, state, detail=""):
    return {"text": text, "steps": steps, "cost": cost, "rounds": rounds, "state": state, "detail": detail, "saved": False}


def answer_question(question, key, mcp_call, budget, transport=GP.default_transport, sleep=time.sleep, clock=time.monotonic, today=None, with_functions=True):
    """One question, answered on its own. Returns a dict: text, steps (function names, arguments, MCP tool and seconds; never results), cost in USD,
    rounds, state (ok, cap, timeout, round_cap, api_error) and detail (a status word only)."""
    on_date = today or datetime.date.today().isoformat()
    start, steps, cost, rounds = clock(), [], 0.0, 0
    contents = [{"role": "user", "parts": [{"text": question}]}]
    url = G.request_url(MODEL)
    while True:
        why = budget.blocked()
        if why:
            return _result("The spending cap is reached; no further call was made.", steps, cost, rounds, "cap", why)
        resp = None
        for attempt in range(len(RETRY_PAUSES_S) + 1):
            if clock() - start > QUESTION_TIMEOUT_S:
                return _result("The question took longer than the time limit.", steps, cost, rounds, "timeout")
            try:
                _, resp = transport(url, request_body(contents, with_functions), key)
                break
            except GP.ProbeApiError as e:
                if e.status == 503 and attempt < len(RETRY_PAUSES_S):
                    sleep(RETRY_PAUSES_S[attempt])
                    continue
                return _result("The API did not answer.", steps, cost, rounds, "api_error", f"{e.status} {e.text}")
        usage = G.extract_usage(resp)
        c = GP.cost_usd(MODEL, usage, on_date) or 0.0
        cost += c
        budget.add(c)
        calls = function_calls(resp) if with_functions else []
        if not calls:
            return _result(GP.final_text(resp).strip() or "(no answer text)", steps, cost, rounds, "ok")
        if rounds >= MAX_ROUNDS:
            return _result(f"The question needed more than {MAX_ROUNDS} rounds of function calls and was stopped.", steps, cost, rounds, "round_cap")
        if clock() - start > QUESTION_TIMEOUT_S:
            return _result("The question took longer than the time limit.", steps, cost, rounds, "timeout")
        rounds += 1
        replies = []
        for fc in calls:
            text = execute(fc.get("name"), fc.get("args", {}), mcp_call, steps, clock)
            replies.append({"functionResponse": {"name": str(fc.get("name")), "response": {"result": text}}})
        contents.append(GP.first_content(resp))        # the model turn goes back unchanged
        contents.append({"role": "user", "parts": replies})


def make_runner(mcp_call, steps=None):
    """run_function(name, args) for ask_verify: the same dispatch as a model function call (validation, pipeline, shaping), returning the shaped text."""
    steps = [] if steps is None else steps
    return lambda name, args: execute(name, args, mcp_call, steps)


# ------------------------------------------------------------------------------------------------------------------ context cards

PAGE_NAME_SET = tuple(FC.PAGE_NAMES)
INSTRUCTIONS = {
    "explain": "Explain what each card means in one or two sentences, using only its fields.",
    "limits": "List the limits recorded on each card and add no others.",
    "insight": ("Write exactly four labeled sections. Observation: what the selected cards show, one to three sentences, with every number copied from the cards. "
                "Interpretation (not measured): at most one hedged sentence about what a reader could take from the observation; it must not state a cause, a prediction, "
                "advice about any company or any investment decision, or an accusation, and it may relate cards to each other only in words that restate what the cards say. "
                "What it does not show: restate the limits recorded on the cards. "
                "Next look: name one dashboard page where the reader can look further (Home, Data, Trends, The gap, The test, Sentences or Q&A). "
                "Base every section on this one card only. Do not infer variation, trends or comparisons that the card does not state. "
                "If the card offers nothing to interpret, write exactly: Interpretation (not measured): The card states the number above and no more."),
}


FREE_HEAD = "Context cards (use them only if the question is about them; otherwise ignore them and do not mention them)"
MAX_INSIGHT_CARDS = 3
INSIGHT_LIMIT_TEXT = "Insight takes up to 3 cards"


def context_message(cards, action, question=None):
    """The user message: the model view of the selected cards as JSON, then the instruction of the action or the free question."""
    views = json.dumps([FC.model_view(c) for c in cards], indent=1, ensure_ascii=True)
    if action is None:
        return FREE_HEAD + ":\n" + views + "\n\nQuestion: " + str(question or "")
    head = "Selected cards (JSON):\n" + views + "\n\n"
    if action not in INSTRUCTIONS:
        raise ValueError("unknown action")
    return head + "Instruction: " + INSTRUCTIONS[action]


LABELS_INSIGHT = (("observation", "Observation"), ("interpretation", "Interpretation"), ("limits", "What it does not show"), ("next_look", "Next look"))
_LABEL_RE = re.compile(r"^[ \t*#>\-]*(Observation|Interpretation|What it does not show|Next look)[ \t]*(?:\([^)\n]*\))?[ \t]*\**[ \t]*:?[ \t]*\**[ \t]*:?[ \t]*(.*)$", re.I)
NUMBER_RE = re.compile(r"(?<![\d.,])\d[\d,]*(?:\.\d+)?(?!\d)(?!-K)")
FORBIDDEN_WORDS = ("because", "caused", "causes", "due to", "led to", "leads to", "will", "predict", "forecast", "should", "recommend", "buy", "sell", "invest",
                   "fraud", "fraudulent", "lying", "lies", "mislead", "misleading", "hide", "hidden", "wash", "washing", "deceive")
_FORBIDDEN_RE = re.compile(r"(?<![A-Za-z])(" + "|".join(re.escape(w) for w in FORBIDDEN_WORDS) + r")(?![A-Za-z])", re.I)
WITHHELD_OBSERVATION = "Observation withheld: it contained a number that is not on the cards."
WITHHELD_INTERPRETATION = "Interpretation withheld: it contained a claim that the cards do not support."


def numbers_in(text):
    out = set()
    for m in NUMBER_RE.findall(text or ""):
        try:
            out.add(float(m.replace(",", "")))
        except ValueError:
            pass
    return out


def parse_insight(text):
    """{key: text} for the four labels found at the start of a line, or None when a label is missing."""
    found, current = {}, None
    for line in str(text).splitlines():
        m = _LABEL_RE.match(line)
        if m:
            current = {"observation": "observation", "interpretation": "interpretation", "what it does not show": "limits", "next look": "next_look"}[m.group(1).lower()]
            found.setdefault(current, [])
            found[current].append(m.group(2))
        elif current is not None:
            found[current].append(line)
    if len(found) < 4:
        return None
    return {k: "\n".join(v).strip() for k, v in found.items()}


def guard_insight(text, cards):
    """Checks an Insight answer. The model's text is changed only by the two withheld replacements and the 'none' replacement of a wrong page name."""
    sections = parse_insight(text)
    if sections is None:
        return {"status": "invalid", "observation": "", "interpretation": "", "limits": "", "next_look": "", "warnings": ["a labeled section is missing"], "raw": str(text)}
    warnings = []
    allowed = set()
    for c in cards:
        allowed |= numbers_in(" ".join([c["title"], c["value"], c["explain"]] + list(c["caveats"])))
    observation, interpretation, next_look = sections["observation"], sections["interpretation"], sections["next_look"]
    if not numbers_in(observation) <= allowed:
        observation = WITHHELD_OBSERVATION
        warnings.append("the observation contained a number that is not on the cards")
    if _FORBIDDEN_RE.search(interpretation):
        interpretation = WITHHELD_INTERPRETATION
        warnings.append("the interpretation contained a word that states a cause, a prediction, advice or an accusation")
    elif len([x for x in re.split(r"(?<=[.!?])\s+", interpretation) if x.strip()]) > 1:
        warnings.append("the interpretation has more than one sentence")
    name = next_look.strip().rstrip(".").strip().strip("*_#` ").rstrip(".").strip()
    if name.casefold() not in {n.casefold() for n in PAGE_NAME_SET}:
        next_look = "none"
        warnings.append("the next look is not a dashboard page")
    return {"status": "ok", "observation": observation, "interpretation": interpretation, "limits": sections["limits"], "next_look": next_look, "warnings": warnings}


def insight_text(g):
    """The guarded insight as text for display."""
    return "\n\n".join(f"{label}: {g[key]}" for key, label in LABELS_INSIGHT)


def context_answer(action, cards, key, budget, transport=GP.default_transport, sleep=time.sleep, clock=time.monotonic, today=None, question=None, mcp_call=None):
    """Explain, Insight and Limits: one Gemini call without function declarations that sees only the selected cards. Insight passes through guard_insight and the
    result carries it under "insight". A free question (action None) with cards uses the loop with functions and the cards in front of the question."""
    err = FC.validate_selection([c["id"] for c in cards]) if cards else "no card is selected"
    if err:
        return _result(err, [], 0.0, 0, "invalid_selection")
    if action is None:
        return answer_question(context_message(cards, None, question), key, mcp_call, budget, transport=transport, sleep=sleep, clock=clock, today=today)
    if action == "insight":
        return _insight_per_card(cards, key, budget, transport, sleep, clock, today)
    return answer_question(context_message(cards, action), key, None, budget, transport=transport, sleep=sleep, clock=clock, today=today, with_functions=False)


def _insight_per_card(cards, key, budget, transport, sleep, clock, today):
    """One Gemini call per card (at most 3), each with only that card in the message and each guarded on its own. No text relates cards to each other.
    The result carries "insights": a list of {"id", "title", "state", "text", "insight"} (insight is the guarded dict, or None when the call failed)."""
    if len(cards) > MAX_INSIGHT_CARDS:
        return _result(INSIGHT_LIMIT_TEXT, [], 0.0, 0, "too_many_cards")
    items, cost, rounds, state = [], 0.0, 0, "ok"
    for c in cards:
        r = answer_question(context_message([c], "insight"), key, None, budget, transport=transport, sleep=sleep, clock=clock, today=today, with_functions=False)
        cost += r["cost"]
        rounds += r["rounds"]
        if r["state"] != "ok" and state == "ok":
            state = r["state"]
        items.append({"id": c["id"], "title": c["title"], "state": r["state"], "text": r["text"], "insight": guard_insight(r["text"], [c]) if r["state"] == "ok" else None})
    res = _result("\n\n".join(f"{i['title']}: {i['text']}" for i in items), [], cost, rounds, state)
    res["insights"] = items
    return res


def load_saved_example(question, path=SAVED_EXAMPLES):
    """The saved example for the same question, or None (no file, a damaged file or no match). The file is never created here."""
    try:
        with open(path, encoding="utf-8") as f:
            items = json.load(f)
    except (OSError, ValueError):
        return None
    want = " ".join(str(question).split()).casefold()
    for it in items if isinstance(items, list) else []:
        if isinstance(it, dict) and " ".join(str(it.get("question", "")).split()).casefold() == want and isinstance(it.get("answer"), str):
            calls = it.get("tool_calls")
            return {"text": it["answer"], "steps": [{"function": str(c)[:80], "arguments": {}, "mcp_tool": None, "elapsed": None} for c in calls]
                    if isinstance(calls, list) else [], "cost": 0.0, "rounds": 0, "state": "saved", "detail": "", "saved": True}
    return None


def answer_with_fallback(question, key, mcp_call, budget, saved_path=SAVED_EXAMPLES, **kw):
    """answer_question; when the API did not answer after the retries, the saved example of the same question if there is one."""
    res = answer_question(question, key, mcp_call, budget, **kw)
    if res["state"] == "api_error":
        saved = load_saved_example(question, saved_path)
        if saved is not None:
            saved["cost"] = res["cost"]
            return saved
    return res


# ------------------------------------------------------------------------------------------------------------------ status

def api_key(env=None):
    """The key from the environment variable (empty if unset). It is passed only to the transport and is never shown."""
    return (os.environ if env is None else env).get(KEY_ENV, "")


def launcher(env=None):
    return MP.launcher_path(os.environ if env is None else env)


def _mcp_importable():
    return importlib.util.find_spec("mcp") is not None


def status(env=None, session_cost=0.0, ledger=None, mcp_available=_mcp_importable, launcher_exists=os.path.isfile):
    """{'enabled': bool, 'reason': banner text or ''}. The text names only WHAT is missing, never a value. The ledger is read only when nothing
    else is missing."""
    env = os.environ if env is None else env
    missing = []
    if not env.get(KEY_ENV):
        missing.append(f"the environment variable {KEY_ENV}")
    if not mcp_available():
        missing.append("the Python package mcp")
    if not launcher_exists(MP.launcher_path(env)):
        missing.append("the launcher file")
    tail = " The rest of the dashboard works without it."
    if missing:
        return {"enabled": False, "reason": "Not enabled: missing " + ", ".join(missing) + "." + tail}
    if session_cost >= SESSION_CAP_USD:
        return {"enabled": False, "reason": f"Not enabled: the per-session spending cap of {SESSION_CAP_USD:.2f} USD is reached." + tail}
    if (ledger or Ledger()).total() >= TOTAL_CAP_USD:
        return {"enabled": False, "reason": f"Not enabled: the cumulative spending cap of {TOTAL_CAP_USD:.2f} USD is reached." + tail}
    return {"enabled": True, "reason": ""}


# ------------------------------------------------------------------------------------------------------------------ MCP session

class BridgeError(Exception):
    """A failure with a message that is safe to show (a fixed text or an exception class name)."""


@contextlib.asynccontextmanager
async def real_session_cm(launcher):
    """The real stdio session (needs the mcp package and the launcher). Not used by the tests."""
    try:
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
    except ImportError:
        raise BridgeError("the Python package mcp is not installed") from None
    params = StdioServerParameters(command=launcher, args=[])     # env=None: the SDK default environment only
    with open(os.devnull, "w") as errlog:
        async with stdio_client(params, errlog=errlog) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                yield session


BRIDGES = []
_ATEXIT = []


def close_all():
    """Close every bridge this process started (also called by atexit). Returns the pids of children that were still running afterwards."""
    left = []
    for b in list(BRIDGES):
        left += b.close()
    return left


class McpBridge:
    """One MCP session held by a background thread with its own asyncio loop. Calls go through run_coroutine_threadsafe with a timeout. The
    connection id is obtained once from list-connections and kept here; it is never returned."""

    def __init__(self, launcher, session_cm=real_session_cm, procs=MP.list_processes):
        self.launcher, self.session_cm, self.procs = launcher, session_cm, procs
        self._loop = self._thread = self._stop = self._session = self._cid = None
        self._ready, self._error, self.closed = threading.Event(), None, False
        BRIDGES.append(self)
        if not _ATEXIT:
            _ATEXIT.append(atexit.register(close_all))

    def start(self, timeout=MCP_START_TIMEOUT_S):
        self._thread = threading.Thread(target=self._run, name="mcp-bridge", daemon=True)
        self._thread.start()
        if not self._ready.wait(timeout):
            self.close()
            raise BridgeError("the database connection did not start in time")
        if self._error is not None:
            self.close()
            raise self._error
        return self

    def _run(self):
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        try:
            loop.run_until_complete(self._main())
        finally:
            loop.close()

    async def _main(self):
        self._stop = asyncio.Event()
        try:
            async with self.session_cm(self.launcher) as session:
                tools = list(MP.pick(await session.list_tools(), "tools", default=[]) or [])
                cid, _ = await MP.connection_id(session, tools, lambda line: None)
                if cid is None:
                    self._error = BridgeError("no single database connection could be obtained")
                    return
                self._session, self._cid = session, cid
                self._ready.set()
                await self._stop.wait()
        except BridgeError as e:
            self._error = e
        except BaseException as e:      # the class only
            self._error = BridgeError(type(e).__name__)
        finally:
            self._session = None
            self._ready.set()

    def call(self, tool, arguments, timeout=MCP_CALL_TIMEOUT_S):
        """Call count or aggregate with the connection id added here. Raises BridgeError with a safe message."""
        if tool not in ("count", "aggregate") or not MP.tool_allowed(tool):
            raise BridgeError("this tool is not allowed")
        if self.closed or self._session is None or self._loop is None:
            raise BridgeError("the database connection is not open")
        args = dict(arguments)
        args["connectionId"] = self._cid
        fut = asyncio.run_coroutine_threadsafe(self._session.call_tool(tool, args), self._loop)
        try:
            return fut.result(timeout)
        except concurrent.futures.TimeoutError:
            fut.cancel()
            raise BridgeError("the database call timed out") from None
        except Exception as e:
            raise BridgeError(type(e).__name__) from None

    def close(self):
        """Close the session; returns the pids of child processes of this process that are still running (an empty list when clean)."""
        if not self.closed:
            self.closed = True
            if self._loop is not None and self._stop is not None:
                try:
                    self._loop.call_soon_threadsafe(self._stop.set)
                except RuntimeError:
                    pass
            if self._thread is not None:
                self._thread.join(10)
            if self in BRIDGES:
                BRIDGES.remove(self)
        try:
            return MP.descendants(os.getpid(), self.procs())
        except Exception:
            return []
