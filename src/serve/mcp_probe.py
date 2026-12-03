"""MongoDB MCP server probe: start the server over stdio, list the tools, run one read-only call and print the count and the time.

Run from the repository root with the environment that has the package mcp (the dashboard environment):
  ~/.venvs/dash/bin/python src/serve/mcp_probe.py                  # the aggregate call (default tool)
  ~/.venvs/dash/bin/python src/serve/mcp_probe.py --schema         # input schema of the aggregate tool (list_tools only, no call)
  ~/.venvs/dash/bin/python src/serve/mcp_probe.py --schema --tool count
  ~/.venvs/dash/bin/python src/serve/mcp_probe.py --tool count     # the count call

The server is started by running the launcher script named in the environment variable AIWR_MCP_LAUNCHER (default ~/.aiwr/run-mongodb-mcp, with
~ expanded). The launcher reads the read-only connection string from a file outside the repository and starts the server with --readOnly; this
probe never sees the connection string, passes no environment of its own (the SDK adds only its small default set such as PATH and HOME) and
sends the server's stderr to the null device.

What the probe does (nothing else):
  1. lists the tools and prints their names only;
  2. --schema: prints, for the chosen tool, its input schema (property names, JSON types, the required list and the first 80 characters of each
     description, scrubbed) and stops; it needs only list_tools;
  3. otherwise finds the chosen tool and checks that its input schema has the property names the call needs (an ASSUMPTION about the argument names:
     if one is missing, the probe prints the property names and types of that schema and stops without a call);
     connection id: if the schema lists connectionId among its required properties (MongoDB MCP server 3.4.0 does for aggregate and count), the probe
     first calls list-connections (no arguments; if that tool has required properties the probe prints their names and stops), prints "connections
     found: N" and "result structure:" with key names only, and passes the id as connectionId when exactly one id was found. With no connection it
     prints "no connection is listed; connect needs a decision by the owner" and the schema of connect and stops; with several it stops. The probe
     never calls connect and never passes a connection string; an id is kept in memory only and is never printed;
       aggregate: database aiwr, collection sentences, pipeline [{"$match": {"section": "Business", "year": 2026}}, {"$count": "n"}];
       count:     database aiwr, collection sentences, query {"section": "Business", "year": 2026};
     and prints the count (expected 18470) and the elapsed seconds; nothing else of a successful result is printed. The count of the count tool is
     read from the text "Found N documents" or from a field "count" (ASSUMPTION about the result format);
  4. when the tool reports an error, prints the line "tool error (scrubbed):" and the error text after the scrub below;
  5. closes the session and checks, with os and subprocess only, that the probe has no child process left;
  6. gives up after 90 seconds in total.
Scrub of an error text: every mongodb:// or mongodb+srv:// URI, anything between "://" and "@", every host name ending in mongodb.net, every run of
30 or more base64-like characters (letters, digits, + / = _ -) is replaced; whitespace is collapsed; the text is cut to 400 characters. The
environment, the launcher arguments and the result text of a successful call are never printed.
A tool whose name contains none of find, aggregate, count or list is never called (the refusal is printed). Other error output is reduced to the
exception class. Nothing is written to a file.
Exit code: 0 count equals the expected value (or the schema was printed), 1 count differs or the tool reported an error, 2 the probe cannot go on
without a call (tool or argument names differ, no unique connection), 3 setup or other failure, 4 timeout, 5 a child process was left.
"""
import argparse
import asyncio
import json
import os
import re
import subprocess
import sys
import time

LAUNCHER_ENV = "AIWR_MCP_LAUNCHER"
DEFAULT_LAUNCHER = "~/.aiwr/run-mongodb-mcp"
TOTAL_TIMEOUT_S = 90
DATABASE, COLLECTION = "aiwr", "sentences"
FILTER = {"section": "Business", "year": 2026}
PIPELINE = [{"$match": dict(FILTER)}, {"$count": "n"}]
EXPECTED_COUNT = 18470
TOOL_NAME = "aggregate"
NEEDED_ARGS = ("database", "collection", "pipeline")          # of the aggregate tool
CALL_ARGS = {"aggregate": NEEDED_ARGS, "count": ("database", "collection", "query")}
ALLOWED_WORDS = ("find", "aggregate", "count", "list")
ERROR_LIMIT = 400
DESCRIPTION_LIMIT = 80
TOOL_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")


class Refused(Exception):
    """A tool name that is not read-only by its name; the call is not made."""


class ProbeError(Exception):
    """A setup problem with a message that is safe to print."""


def pick(obj, *names, default=None):
    """First attribute (or dict key) of obj that exists; the mcp package changed from camelCase to snake_case between versions."""
    for n in names:
        if isinstance(obj, dict) and n in obj:
            return obj[n]
        if hasattr(obj, n):
            return getattr(obj, n)
    return default


def tool_allowed(name):
    return any(w in str(name).lower() for w in ALLOWED_WORDS)


# ------------------------------------------------------------------------------------------------------------------------ scrub

URI_RE = re.compile(r"mongodb(?:\+srv)?://\S*", re.I)
CRED_RE = re.compile(r"://[^\s@]*@")
HOST_RE = re.compile(r"(?:[A-Za-z0-9-]+\.)*mongodb\.net", re.I)
LONG_RE = re.compile(r"[A-Za-z0-9+/=_-]{30,}")


def scrub_text(text, limit=ERROR_LIMIT, hide=()):
    """Text that is safe to print: URIs, credentials in front of an @, mongodb.net host names and long key-like runs are replaced, whitespace is
    collapsed, non-ASCII characters become ?, and the result is cut to limit characters. Every string in hide (connection ids) becomes <id>."""
    t = str(text)
    for h in sorted((str(x) for x in hide if x), key=len, reverse=True):
        t = t.replace(h, "<id>")
    t = URI_RE.sub("<uri>", t)
    t = CRED_RE.sub("://<redacted>@", t)
    t = HOST_RE.sub("<host>", t)
    t = LONG_RE.sub("<key-like>", t)
    t = " ".join(t.split())
    t = t.encode("ascii", "replace").decode("ascii")
    return t[:limit]


# ------------------------------------------------------------------------------------------------------------------------ calls

async def checked_call(session, name, arguments, out=print):
    """The only way this probe calls a tool: refuses (and prints that) when the name contains none of the allowed words."""
    if not tool_allowed(name):
        out(f"REFUSED: the tool name does not contain one of {', '.join(ALLOWED_WORDS)}; no call was made")
        raise Refused(name)
    return await session.call_tool(name, arguments)


def result_texts(res):
    texts = [str(pick(b, "text", default="")) for b in (pick(res, "content", default=None) or [])]
    sc = pick(res, "structured_content", "structuredContent", default=None)
    if sc is not None:
        texts.append(json.dumps(sc, default=str))
    return texts


COUNT_RES = (re.compile(r'"n"\s*:\s*(\d+)'), re.compile(r'"n"\s*:\s*\{\s*"\$number(?:Int|Long)"\s*:\s*"(\d+)"'))
FOUND_RES = (re.compile(r"Found\s+(\d[\d,]*)\s+documents?", re.I), re.compile(r'"count"\s*:\s*(\d+)'),
             re.compile(r'"count"\s*:\s*\{\s*"\$number(?:Int|Long)"\s*:\s*"(\d+)"'))


def count_from_result(res, patterns=COUNT_RES):
    """The integer count of the result, or None. Only this number is taken from the result; the text itself is never printed."""
    for t in result_texts(res):
        for rx in patterns:
            m = rx.search(t)
            if m:
                return int(m.group(1).replace(",", ""))
    return None


def count_of_count_tool(res):
    return count_from_result(res, FOUND_RES)


READERS = {"aggregate": count_from_result, "count": count_of_count_tool}


def call_arguments(tool_name):
    if tool_name == "aggregate":
        return {"database": DATABASE, "collection": COLLECTION, "pipeline": PIPELINE}
    return {"database": DATABASE, "collection": COLLECTION, "query": dict(FILTER)}


def json_type(spec):
    if not isinstance(spec, dict):
        return "?"
    t = spec.get("type")
    if isinstance(t, list):
        return "|".join(str(x) for x in t)
    if t:
        return str(t)
    alts = [a.get("type") for a in spec.get("anyOf", []) if isinstance(a, dict) and a.get("type")]
    return "|".join(str(x) for x in alts) if alts else "?"


def input_schema(tool):
    schema = pick(tool, "input_schema", "inputSchema", default={}) or {}
    return schema if isinstance(schema, dict) else {}


def schema_summary(tool):
    props = input_schema(tool).get("properties", {})
    return {k: json_type(v) for k, v in props.items()} if isinstance(props, dict) else {}


def print_schema(tool, out=print):
    """Property names, JSON types, the required list and the first 80 characters of each description (scrubbed) of one tool."""
    schema = input_schema(tool)
    props = schema.get("properties", {}) if isinstance(schema.get("properties", {}), dict) else {}
    out(f"input schema of {pick(tool, 'name', default='?')} ({len(props)} properties):")
    for k, v in props.items():
        desc = scrub_text(v.get("description", ""), DESCRIPTION_LIMIT) if isinstance(v, dict) else ""
        out(f"  {k}: {json_type(v)}" + (f" - {desc}" if desc else ""))
    req = schema.get("required", [])
    out("  required: " + (", ".join(str(r) for r in req) if isinstance(req, list) and req else "(none)"))


ID_KEYS = ("connectionId", "id", "connection_id")
SAFE_KEY_RE = re.compile(r"[A-Za-z][A-Za-z_]{0,39}")      # letters and underscores only: a key that holds digits or hyphens could be an id
LIST_CONNECTIONS = "list-connections"
CONNECT = "connect"


def json_objects(text):
    """All JSON objects and arrays in text: the whole text if it is JSON, otherwise every object or array found by scanning (first to last)."""
    try:
        whole = json.loads(text.strip())
        if isinstance(whole, (dict, list)):
            return [whole]
    except ValueError:
        pass
    found, dec, i = [], json.JSONDecoder(), 0
    while i < len(text):
        if text[i] in "{[":
            try:
                obj, end = dec.raw_decode(text, i)
            except ValueError:
                i += 1
                continue
            if isinstance(obj, (dict, list)):
                found.append(obj)
            i = end
        else:
            i += 1
    return found


def collect(obj, ids, keys):
    """Candidate ids (values of the keys in ID_KEYS, any depth) into ids and every key name into keys."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            keys.add(str(k))
            if k in ID_KEYS and isinstance(v, (str, int)) and not isinstance(v, bool) and str(v):
                ids.append(str(v))
            collect(v, ids, keys)
    elif isinstance(obj, list):
        for v in obj:
            collect(v, ids, keys)


def parse_connections(res):
    """(distinct ids in order of appearance, key names that are safe to print, number of key names not shown) from a list-connections result."""
    ids, keys = [], set()
    for t in result_texts(res):
        for obj in json_objects(t):
            collect(obj, ids, keys)
    ids = list(dict.fromkeys(ids))
    safe = sorted(k for k in keys if SAFE_KEY_RE.fullmatch(k) and k not in ids)
    return ids, safe, len(keys) - len(safe)


def find_tool(tools, name):
    return next((t for t in tools if pick(t, "name") == name), None)


async def connection_id(session, tools, out):
    """Step connections. Returns (id or None, exit code or None): an id when exactly one connection is listed, otherwise a code and a stop."""
    lc = find_tool(tools, LIST_CONNECTIONS)
    if lc is None:
        out(f"the tool {LIST_CONNECTIONS} is not in the list, so no connection id can be obtained; nothing was called")
        return None, 2
    required = input_schema(lc).get("required", [])
    if isinstance(required, list) and required:
        out(f"{LIST_CONNECTIONS} has required properties ({', '.join(scrub_text(r, 40) for r in required)}); stopped without a call")
        return None, 2
    res = await checked_call(session, LIST_CONNECTIONS, {}, out)
    if pick(res, "is_error", "isError", default=False):
        out(f"{LIST_CONNECTIONS} reported an error")
        out("tool error (scrubbed):")
        out(scrub_text(" ".join(result_texts(res))) or "(no text)")
        return None, 1
    ids, safe, hidden = parse_connections(res)
    out(f"connections found: {len(ids)}")
    out("result structure:")
    out("  " + (", ".join(safe) if safe else "(no key names)") + (f" (+{hidden} key names not shown)" if hidden else ""))
    if not ids:
        out("no connection is listed; connect needs a decision by the owner")
        c = find_tool(tools, CONNECT)
        if c is None:
            out(f"the tool {CONNECT} is not in the list")
        else:
            print_schema(c, out)
        return None, 2
    if len(ids) > 1:
        out("several connections are listed; the probe does not choose one and stops without a call")
        return None, 2
    return ids[0], None


async def probe(session, out=print, clock=time.monotonic, tool=TOOL_NAME, schema_only=False):
    """Steps 1 to 4 on an open session (a fake in the tests). Returns the exit code."""
    listing = await session.list_tools()
    tools = list(pick(listing, "tools", default=[]) or [])
    names = [str(pick(t, "name", default="?")) for t in tools]
    out("tools (" + str(len(names)) + "): " + ", ".join(names))
    chosen = next((t for t in tools if pick(t, "name") == tool), None)
    if chosen is None:
        out(f"the tool {tool!r} is not in the list; nothing was called")
        return 2
    if schema_only:
        print_schema(chosen, out)
        return 0
    if tool not in CALL_ARGS:
        out(f"no call is defined for the tool {tool!r} (only {', '.join(CALL_ARGS)}); use --schema to see its input schema")
        return 2
    props = schema_summary(chosen)
    if not all(a in props for a in CALL_ARGS[tool]):
        out(f"the argument names {list(CALL_ARGS[tool])} are an assumption and do not all exist; input schema of {tool} (property: type): {props}")
        return 2
    arguments, cid = call_arguments(tool), None
    required = input_schema(chosen).get("required", [])
    if isinstance(required, list) and "connectionId" in required:
        cid, code = await connection_id(session, tools, out)
        if cid is None:
            return code
        arguments["connectionId"] = cid                       # kept in memory only; never printed
    hide = [cid] if cid else []
    t0 = clock()
    res = await checked_call(session, tool, arguments, out)
    elapsed = clock() - t0
    if pick(res, "is_error", "isError", default=False):
        out(f"the tool reported an error; elapsed {elapsed:.2f} s")
        out("tool error (scrubbed):")
        out(scrub_text(" ".join(result_texts(res)), hide=hide) or "(no text)")
        return 1
    n = READERS[tool](res)
    if n is None:
        out(f"no count could be read from the result (text not shown); elapsed {elapsed:.2f} s")
        return 1
    verdict = "equals" if n == EXPECTED_COUNT else "DIFFERS from"
    out(f"count n = {n} ({verdict} the expected {EXPECTED_COUNT}); elapsed {elapsed:.2f} s")
    return 0 if n == EXPECTED_COUNT else 1


# ------------------------------------------------------------------------------------------------------------------------ process check and main

def list_processes():
    """[(pid, ppid)] of all processes, from ps (subprocess only; no third-party package)."""
    proc = subprocess.Popen(["ps", "-axo", "pid=,ppid="], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    stdout, _ = proc.communicate(timeout=10)
    rows = []
    for ln in stdout.splitlines():
        parts = ln.split()
        if len(parts) == 2 and all(x.isdigit() for x in parts) and int(parts[0]) != proc.pid:     # the ps process is our own child; leave it out
            rows.append((int(parts[0]), int(parts[1])))
    return rows


def descendants(root, rows):
    """Pids of all descendants of root in the process table rows."""
    kids = {}
    for pid, ppid in rows:
        kids.setdefault(ppid, []).append(pid)
    found, todo = [], [root]
    while todo:
        for c in kids.get(todo.pop(), []):
            if c not in found:
                found.append(c)
                todo.append(c)
    return sorted(found)


def launcher_path(env):
    return os.path.expanduser(env.get(LAUNCHER_ENV) or DEFAULT_LAUNCHER)


async def real_run(launcher, out=print, tool=TOOL_NAME, schema_only=False):
    """Steps 1 to 5 against the real server (needs the package mcp and the launcher). Not used by the tests."""
    try:
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
    except ImportError:
        raise ProbeError("the Python package mcp is not installed in this environment; run with ~/.venvs/dash/bin/python") from None
    if not (os.path.isfile(launcher) and os.access(launcher, os.X_OK)):
        raise ProbeError(f"the launcher {launcher} does not exist or is not executable (set {LAUNCHER_ENV})")
    params = StdioServerParameters(command=launcher, args=[])     # env=None: the SDK default environment only
    with open(os.devnull, "w") as errlog:
        async with stdio_client(params, errlog=errlog) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                return await probe(session, out, tool=tool, schema_only=schema_only)


def parse_args(argv):
    ap = argparse.ArgumentParser(description="MongoDB MCP server probe (read-only).")
    ap.add_argument("--schema", action="store_true", help="print the input schema of the chosen tool and stop (list_tools only)")
    ap.add_argument("--tool", default=TOOL_NAME, help="tool to use: aggregate (default) or count; with --schema any tool name")
    args = ap.parse_args(argv)
    if not TOOL_RE.fullmatch(args.tool):
        ap.error("--tool has characters that are not allowed in a tool name")
    return args


def main(env=None, runner=real_run, procs=list_processes, timeout=TOTAL_TIMEOUT_S, out=print, argv=None):
    env = os.environ if env is None else env
    args = parse_args([] if argv is None else argv)
    launcher = launcher_path(env)
    code = 3
    try:
        code = asyncio.run(asyncio.wait_for(runner(launcher, out, tool=args.tool, schema_only=args.schema), timeout))
    except asyncio.TimeoutError:
        out(f"TIMEOUT: no result after {timeout} s; the session was cancelled")
        code = 4
    except Refused:
        code = 3
    except ProbeError as e:
        out(f"STOP: {e}")
    except Exception as e:      # the class only: a message could contain a connection string
        out(f"STOP: {type(e).__name__} (message not shown)")
    left = descendants(os.getpid(), procs())
    if left:
        out(f"WARNING: {len(left)} child process(es) of the probe are still running (pids {left}); stop them by hand")
        return 5
    out("cleanup check: no child process of the probe is left")
    return code


if __name__ == "__main__":
    sys.exit(main(argv=sys.argv[1:]))
