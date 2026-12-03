"""MongoDB MCP server probe: start the server over stdio, list the tools, run one read-only count and print the count and the time.

Run from the repository root with the environment that has the package mcp (the dashboard environment):
  ~/.venvs/dash/bin/python src/serve/mcp_probe.py

The server is started by running the launcher script named in the environment variable AIWR_MCP_LAUNCHER (default ~/.aiwr/run-mongodb-mcp, with
~ expanded). The launcher reads the read-only connection string from a file outside the repository and starts the server with --readOnly; this
probe never sees the connection string, passes no environment of its own (the SDK adds only its small default set such as PATH and HOME) and
sends the server's stderr to the null device.

What the probe does (nothing else):
  1. lists the tools and prints their names only;
  2. finds the tool "aggregate" and checks that its input schema has the properties database, collection and pipeline (an ASSUMPTION about the
     argument names: if one is missing, the probe prints the property names and types of that schema and stops);
  3. calls it once: database aiwr, collection sentences, pipeline [{"$match": {"section": "Business", "year": 2026}}, {"$count": "n"}], and prints
     the count n (expected 18470) and the elapsed seconds; nothing else of the result is printed;
  4. closes the session and checks, with os and subprocess only, that the probe has no child process left;
  5. gives up after 90 seconds in total.
A tool whose name contains none of find, aggregate, count or list is never called (the refusal is printed). Error output is reduced to the
exception class: no environment, no connection string and no result text is printed. Nothing is written to a file.
Exit code: 0 count equals the expected value, 1 count differs or the tool reported an error, 2 argument names differ, 3 setup or other failure,
4 timeout, 5 a child process was left.
"""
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
PIPELINE = [{"$match": {"section": "Business", "year": 2026}}, {"$count": "n"}]
EXPECTED_COUNT = 18470
TOOL_NAME = "aggregate"
NEEDED_ARGS = ("database", "collection", "pipeline")
ALLOWED_WORDS = ("find", "aggregate", "count", "list")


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


def count_from_result(res):
    """The integer n of the $count stage, or None. Only this number is taken from the result; the text itself is never printed."""
    for t in result_texts(res):
        for rx in COUNT_RES:
            m = rx.search(t)
            if m:
                return int(m.group(1))
    return None


def schema_summary(tool):
    schema = pick(tool, "input_schema", "inputSchema", default={}) or {}
    props = schema.get("properties", {}) if isinstance(schema, dict) else {}
    return {k: (v.get("type", "?") if isinstance(v, dict) else "?") for k, v in props.items()}


async def probe(session, out=print, clock=time.monotonic):
    """Steps 1 to 3 on an open session (a fake in the tests). Returns the exit code."""
    listing = await session.list_tools()
    tools = list(pick(listing, "tools", default=[]) or [])
    names = [str(pick(t, "name", default="?")) for t in tools]
    out("tools (" + str(len(names)) + "): " + ", ".join(names))
    tool = next((t for t in tools if pick(t, "name") == TOOL_NAME), None)
    if tool is None:
        out(f"the tool {TOOL_NAME!r} is not in the list; nothing was called")
        return 2
    props = schema_summary(tool)
    if not all(a in props for a in NEEDED_ARGS):
        out(f"the argument names {list(NEEDED_ARGS)} are an assumption and do not all exist; input schema of {TOOL_NAME} (property: type): {props}")
        return 2
    t0 = clock()
    res = await checked_call(session, TOOL_NAME, {"database": DATABASE, "collection": COLLECTION, "pipeline": PIPELINE}, out)
    elapsed = clock() - t0
    if pick(res, "is_error", "isError", default=False):
        out(f"the tool reported an error (text not shown); elapsed {elapsed:.2f} s")
        return 1
    n = count_from_result(res)
    if n is None:
        out(f"no count n could be read from the result (text not shown); elapsed {elapsed:.2f} s")
        return 1
    verdict = "equals" if n == EXPECTED_COUNT else "DIFFERS from"
    out(f"count n = {n} ({verdict} the expected {EXPECTED_COUNT}); elapsed {elapsed:.2f} s")
    return 0 if n == EXPECTED_COUNT else 1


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


async def real_run(launcher, out=print):
    """Steps 1 to 4 against the real server (needs the package mcp and the launcher). Not used by the tests."""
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
                return await probe(session, out)


def main(env=None, runner=real_run, procs=list_processes, timeout=TOTAL_TIMEOUT_S, out=print):
    env = os.environ if env is None else env
    launcher = launcher_path(env)
    code = 3
    try:
        code = asyncio.run(asyncio.wait_for(runner(launcher, out), timeout))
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
    sys.exit(main())
