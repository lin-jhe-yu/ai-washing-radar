"""Tests for src/serve/mcp_probe.py: a fake session and a fake process table; no network, no server, the package mcp is not needed.
Run from the repo root: python tests/test_mcp_probe.py (or pytest)."""
import asyncio
import json
import os
import sys
from types import SimpleNamespace as NS

sys.path.insert(0, "src/serve")
import mcp_probe as P

# A fake connection string built at run time from pieces, so that no literal user:password@host string stays in this file.
SECRET = "".join(["mongodb", "+srv", "://", "probeuser", ":", "Sup3rSecretPw", chr(64), "cluster-zz9.abcd123.mongodb.net", "/?retryWrites=true"])
SCHEMA = {"type": "object", "properties": {"database": {"type": "string"}, "collection": {"type": "string"}, "pipeline": {"type": "array"}}}


def tool(name, schema=SCHEMA):
    return NS(name=name, description="uses " + SECRET, input_schema=schema)


def result(text, is_error=False):
    return NS(content=[NS(text=text)], is_error=is_error, structured_content=None)


class FakeSession:
    def __init__(self, tools, res=None, delay=0.0, boom=None, by_tool=None):
        self.tools, self.res, self.delay, self.boom, self.calls = tools, res, delay, boom, []
        self.by_tool = by_tool or {}

    async def list_tools(self):
        return NS(tools=self.tools)

    async def call_tool(self, name, arguments=None):
        self.calls.append((name, arguments))
        if self.boom:
            raise self.boom
        if self.delay:
            await asyncio.sleep(self.delay)
        return self.by_tool.get(name, self.res)


def run(session):
    lines = []
    code = asyncio.run(P.probe(session, lines.append))
    return code, lines


GOOD = 'Found 1 documents. <untrusted-user-data-1> [ {"n": 18470} ] </untrusted-user-data-1> ' + SECRET


def test_good_run_prints_names_count_and_time_and_makes_one_call():
    s = FakeSession([tool("aggregate"), tool("find"), tool("insert-many")], result(GOOD))
    code, lines = run(s)
    assert code == 0
    assert lines[0] == "tools (3): aggregate, find, insert-many"
    assert any("n = 18470" in ln and "equals the expected 18470" in ln and "elapsed" in ln for ln in lines)
    assert s.calls == [("aggregate", {"database": "aiwr", "collection": "sentences",
                                      "pipeline": [{"$match": {"section": "Business", "year": 2026}}, {"$count": "n"}]})]
    assert "Found 1 documents" not in " ".join(lines)          # nothing of the result except the count


def test_count_is_read_from_plain_json_ejson_and_structured_content():
    assert P.count_from_result(result('[{"n": 5}]')) == 5
    assert P.count_from_result(result('[{ "n": { "$numberInt": "18470" } }]')) == 18470
    assert P.count_from_result(result('[{"n": {"$numberLong": "7"}}]')) == 7
    assert P.count_from_result(NS(content=[], structured_content=[{"n": 9}])) == 9
    assert P.count_from_result(result("no count here")) is None
    assert P.count_from_result(NS(content=[NS(text="x")], structuredContent=[{"n": 4}])) == 4     # camelCase attribute of older versions


def test_a_different_count_and_an_error_result_give_exit_code_1():
    code, lines = run(FakeSession([tool("aggregate")], result('[{"n": 3}]')))
    assert code == 1 and any("DIFFERS from the expected 18470" in ln for ln in lines)
    code, lines = run(FakeSession([tool("aggregate")], result("Error: bad stage near " + SECRET, is_error=True)))
    assert code == 1 and "tool error (scrubbed):" in lines and "Sup3rSecretPw" not in " ".join(lines)
    code, lines = run(FakeSession([tool("aggregate")], result("nothing")))
    assert code == 1 and any("no count could be read" in ln for ln in lines)


def test_other_argument_names_print_the_schema_and_stop_without_a_call():
    other = {"type": "object", "properties": {"db": {"type": "string"}, "coll": {"type": "string"}, "stages": {"type": "array"}}}
    s = FakeSession([tool("aggregate", other)], result(GOOD))
    code, lines = run(s)
    assert code == 2 and s.calls == []
    assert any("'db': 'string'" in ln and "'stages': 'array'" in ln for ln in lines)
    s = FakeSession([tool("find")], result(GOOD))
    code, lines = run(s)
    assert code == 2 and s.calls == []


def test_tool_names_without_an_allowed_word_are_refused():
    for name in ("insert-many", "update-many", "delete-many", "drop-collection", "create-index", "drop-database", "rename-collection"):
        assert not P.tool_allowed(name), name
    for name in ("aggregate", "find", "count", "list-collections", "list-databases", "db-count"):
        assert P.tool_allowed(name), name
    lines = []
    s = FakeSession([tool("x")], result(GOOD))
    try:
        asyncio.run(P.checked_call(s, "drop-collection", {"collection": "sentences"}, lines.append))
    except P.Refused:
        pass
    else:
        raise AssertionError("must refuse")
    assert s.calls == [] and any(ln.startswith("REFUSED") for ln in lines)


def test_the_timeout_path_prints_a_message_and_returns_4():
    out = []

    async def slow_runner(launcher, o, **kw):
        return await P.probe(FakeSession([tool("aggregate")], result(GOOD), delay=5), o)
    code = P.main(env={}, runner=slow_runner, procs=lambda: [], timeout=0.05, out=out.append)
    assert code == 4 and any(ln.startswith("TIMEOUT") for ln in out)
    assert out[-1].startswith("cleanup check: no child process")


def test_the_cleanup_check_finds_a_left_child_and_walks_the_tree():
    me = os.getpid()
    table = [(1, 0), (me, 1), (500, me), (501, 500), (700, 1)]
    assert P.descendants(me, table) == [500, 501]
    assert P.descendants(me, [(1, 0), (me, 1), (700, 1)]) == []
    out = []

    async def ok_runner(launcher, o, **kw):
        return 0
    assert P.main(env={}, runner=ok_runner, procs=lambda: table, out=out.append) == 5
    assert any("still running (pids [500, 501])" in ln for ln in out)
    out = []
    assert P.main(env={}, runner=ok_runner, procs=lambda: [(1, 0), (me, 1)], out=out.append) == 0
    assert out[-1] == "cleanup check: no child process of the probe is left"


def test_the_real_process_table_is_readable_and_has_no_child_of_this_test():
    rows = P.list_processes()
    assert rows and all(isinstance(a, int) and isinstance(b, int) for a, b in rows)
    assert P.descendants(os.getpid(), rows) == []       # ps itself has exited by now


def test_the_launcher_path_comes_from_the_environment_and_expands_the_home_directory():
    assert P.launcher_path({}) == os.path.expanduser("~/.aiwr/run-mongodb-mcp")
    assert P.launcher_path({"AIWR_MCP_LAUNCHER": "~/x/y"}) == os.path.expanduser("~/x/y")
    assert P.launcher_path({"AIWR_MCP_LAUNCHER": "/opt/z"}) == "/opt/z"


def test_a_missing_package_or_launcher_gives_a_clear_message():
    saved = sys.modules.get("mcp")
    sys.modules["mcp"] = None          # makes "from mcp import ..." raise ImportError
    try:
        out = []
        code = P.main(env={}, procs=lambda: [], out=out.append)
    finally:
        if saved is None:
            sys.modules.pop("mcp", None)
        else:
            sys.modules["mcp"] = saved
    assert code == 3 and any("package mcp is not installed" in ln for ln in out)


def test_mongodb_srv_never_appears_in_any_output_even_when_the_server_fails():
    outputs = []
    run_cases = [FakeSession([tool("aggregate")], result(GOOD)), FakeSession([tool("find")], result(GOOD)),
                 FakeSession([tool("aggregate")], result(SECRET, is_error=True)), FakeSession([tool("aggregate")], result(SECRET))]
    for s in run_cases:
        outputs += run(s)[1]

    async def failing_runner(launcher, o, **kw):
        raise RuntimeError("could not connect to " + SECRET)
    out = []
    code = P.main(env={"AIWR_MCP_LAUNCHER": "/x"}, runner=failing_runner, procs=lambda: [], out=out.append)
    assert code == 3 and any("RuntimeError (message not shown)" in ln for ln in out)
    outputs += out
    boom = FakeSession([tool("aggregate")], boom=RuntimeError(SECRET))

    async def boom_runner(launcher, o, **kw):
        return await P.probe(boom, o)
    out = []
    P.main(env={}, runner=boom_runner, procs=lambda: [], out=out.append)
    outputs += out
    text = "\n".join(outputs)
    assert "mongodb+srv" not in text and "mongodb.net" not in text and "Sup3rSecretPw" not in text


# ------------------------------------------------------------------------------------------------ scrubber, schema, count tool, error text

HOST = "cluster-zz9.abcd123" + ".mongo" + "db.net"                                      # built from pieces: no literal host in this file
CRED_URL = "".join(["https", "://", "someuser", ":", "pw123", chr(64), "internal-host", "/path"])
KEYLIKE = "A" * 8 + "b" * 12 + "7" * 10 + "+/="                                        # 33 base64-like characters


def count_schema(second="query"):
    return {"type": "object", "properties": {"database": {"type": "string", "description": "Database name"},
                                             "collection": {"type": "string", "description": "Collection name"},
                                             second: {"type": "object", "description": "Filter " + "x" * 200}}, "required": ["database", "collection"]}


def test_the_scrubber_removes_uris_credentials_hosts_and_key_like_runs():
    t = P.scrub_text("connect failed: " + SECRET + " retry")
    assert t == "connect failed: <uri> retry"
    t = P.scrub_text("auth to " + CRED_URL + " failed")
    assert "someuser" not in t and "pw123" not in t and "://<redacted>@internal-host/path" in t
    t = P.scrub_text("cannot reach " + HOST + " or bare " + "mongo" + "db.net")
    assert "mongo" + "db.net" not in t and t == "cannot reach <host> or bare <host>"
    t = P.scrub_text("token " + KEYLIKE + " end")
    assert KEYLIKE not in t and "<key-like>" in t
    assert P.scrub_text("x" * 29) == "x" * 29 and P.scrub_text("x" * 30) == "<key-like>"                 # the threshold is 30
    assert P.scrub_text("Unknown field 'foo'  in\n the   pipeline stage $match") == "Unknown field 'foo' in the pipeline stage $match"
    assert len(P.scrub_text("word " * 500)) == 400 and len(P.scrub_text("word " * 500, 80)) == 80
    assert P.scrub_text("caf\u00e9") == "caf?"


def test_the_scrubber_handles_a_uri_inside_json_and_upper_case():
    t = P.scrub_text('{"uri": "' + SECRET.upper() + '", "host": "' + HOST.upper() + '"}')
    assert "SUP3RSECRETPW" not in t and ("mongo" + "db.net") not in t.lower() and "MONGODB" not in t


def test_schema_printing_shows_names_types_required_and_80_characters_of_each_description():
    sch = {"type": "object", "properties": {"database": {"type": "string", "description": "Database name"},
                                            "pipeline": {"type": "array", "description": "Stages " + SECRET + " " + "y" * 200},
                                            "limit": {"anyOf": [{"type": "number"}, {"type": "null"}]}, "mystery": {}},
           "required": ["database", "pipeline"]}
    s = FakeSession([tool("aggregate", sch), tool("count", count_schema())], result(GOOD))
    lines = []
    code = asyncio.run(P.probe(s, lines.append, schema_only=True))
    text = "\n".join(lines)
    assert code == 0 and s.calls == []                                                            # list_tools only
    assert lines[0].startswith("tools (2): aggregate, count")
    assert "input schema of aggregate (4 properties):" in text
    assert "  database: string - Database name" in text and "  limit: number|null" in text and "  mystery: ?" in text
    assert "  required: database, pipeline" in text
    desc = next(ln for ln in lines if ln.startswith("  pipeline: array"))
    assert len(desc.split(" - ", 1)[1]) <= 80 and "Sup3rSecretPw" not in text and "mongo" + "db" not in text.lower()
    lines = []
    assert asyncio.run(P.probe(s, lines.append, tool="count", schema_only=True)) == 0
    assert "input schema of count (3 properties):" in "\n".join(lines) and "  query: object - Filter " in "\n".join(lines)
    lines = []
    assert asyncio.run(P.probe(s, lines.append, tool="nope", schema_only=True)) == 2 and any("not in the list" in ln for ln in lines)


def test_the_count_tool_path_calls_count_with_the_query_and_prints_the_count():
    for text in ('Found 18470 documents in the collection "sentences"', "Found 18,470 documents", '{"count": 18470}', '{"count": {"$numberInt": "18470"}}'):
        s = FakeSession([tool("aggregate"), tool("count", count_schema())], result(text))
        lines = []
        code = asyncio.run(P.probe(s, lines.append, tool="count"))
        assert code == 0, text
        assert s.calls == [("count", {"database": "aiwr", "collection": "sentences", "query": {"section": "Business", "year": 2026}})]
        assert any("n = 18470" in ln and "equals the expected 18470" in ln and "elapsed" in ln for ln in lines)
        assert "Found" not in " ".join(lines)
    s = FakeSession([tool("count", count_schema())], result("Found 7 documents"))
    lines = []
    assert asyncio.run(P.probe(s, lines.append, tool="count")) == 1 and any("DIFFERS from the expected 18470" in ln for ln in lines)
    s = FakeSession([tool("count", count_schema())], result("nothing useful"))
    assert asyncio.run(P.probe(s, [].append, tool="count")) == 1


def test_the_count_tool_stops_when_the_argument_names_differ_or_the_tool_is_missing():
    s = FakeSession([tool("count", count_schema("filter"))], result("Found 18470 documents"))
    lines = []
    assert asyncio.run(P.probe(s, lines.append, tool="count")) == 2 and s.calls == []
    assert any("'filter': 'object'" in ln and "'query'" in ln for ln in lines)
    s = FakeSession([tool("aggregate")], result(GOOD))
    assert asyncio.run(P.probe(s, [].append, tool="count")) == 2 and s.calls == []
    s = FakeSession([tool("list-databases", {"type": "object", "properties": {}})], result(GOOD))
    lines = []
    assert asyncio.run(P.probe(s, lines.append, tool="list-databases")) == 2 and s.calls == [] and any("no call is defined" in ln for ln in lines)


def test_the_tool_name_rule_still_refuses_other_tools_in_the_count_path():
    s = FakeSession([tool("insert-many")], result(GOOD))
    try:
        asyncio.run(P.checked_call(s, "insert-many", {"database": "aiwr", "collection": "sentences", "documents": []}, [].append))
    except P.Refused:
        pass
    else:
        raise AssertionError("must refuse")
    assert s.calls == []


def test_the_command_line_passes_the_tool_and_the_schema_switch_to_the_runner():
    seen = []

    async def runner(launcher, o, tool=None, schema_only=None):
        seen.append((tool, schema_only))
        return 0
    for argv, want in (([], ("aggregate", False)), (["--schema"], ("aggregate", True)), (["--tool", "count"], ("count", False)),
                       (["--schema", "--tool", "count"], ("count", True))):
        assert P.main(env={}, runner=runner, procs=lambda: [], out=[].append, argv=argv) == 0
        assert seen[-1] == want, argv
    try:
        P.parse_args(["--tool", "bad name;rm"])
    except SystemExit:
        pass
    else:
        raise AssertionError("a bad tool name must be refused")


def test_the_error_path_prints_only_the_scrubbed_text():
    bad = "Error running aggregate: invalid stage near " + SECRET + " on " + HOST + " key " + KEYLIKE + " ok"
    s = FakeSession([tool("aggregate")], result(bad, is_error=True))
    code, lines = run(s)
    assert code == 1
    i = lines.index("tool error (scrubbed):")
    assert lines[i + 1] == "Error running aggregate: invalid stage near <uri> on <host> key <key-like> ok"
    text = "\n".join(lines)
    assert "Sup3rSecretPw" not in text and KEYLIKE not in text and "mongo" + "db" not in text.lower()
    empty = FakeSession([tool("aggregate")], NS(content=[], is_error=True, structured_content=None))
    assert run(empty)[1][-1] == "(no text)"
    ok = FakeSession([tool("aggregate")], result("secret success text " + GOOD))
    assert "secret success text" not in " ".join(run(ok)[1])                                       # a successful result is never printed


def test_mongodb_names_never_appear_in_any_output_of_the_new_paths():
    outputs = []
    cases = [(FakeSession([tool("aggregate"), tool("count", count_schema())], result("Error " + SECRET + " " + HOST, is_error=True)), {}),
             (FakeSession([tool("count", count_schema())], result("Error " + HOST + " " + SECRET, is_error=True)), {"tool": "count"}),
             (FakeSession([tool("aggregate", {"type": "object", "properties": {"database": {"description": SECRET + HOST}}})], result(GOOD)), {"schema_only": True}),
             (FakeSession([tool("count", count_schema())], result("Found 18470 documents " + SECRET)), {"tool": "count"})]
    for s, kw in cases:
        lines = []
        asyncio.run(P.probe(s, lines.append, **kw))
        outputs += lines
    text = "\n".join(outputs)
    assert "mongodb+srv" not in text and ("mongo" + "db.net") not in text and "Sup3rSecretPw" not in text and "cluster-zz9" not in text


# ------------------------------------------------------------------------------------------------ connection id (MongoDB MCP server 3.4.0)

ID1 = "".join(["conn", "-", "7f3a", "9c21", "-", "b4e5", "-", "d00d"])         # fake ids built from pieces; they contain digits and hyphens
ID2 = "".join(["conn", "-", "1b2c", "3d4e", "-", "f5a6", "-", "c0de"])
CONN_PROPS = {"database": {"type": "string"}, "collection": {"type": "string"}, "connectionId": {"type": "string", "description": "Connection id"}}


def agg_schema(required=True):
    props = dict(CONN_PROPS, pipeline={"type": "array"})
    return {"type": "object", "properties": props, "required": (["connectionId"] if required else []) + ["database", "collection", "pipeline"]}


def cnt_schema():
    props = dict(CONN_PROPS, query={"type": "object"})
    return {"type": "object", "properties": props, "required": ["connectionId", "database", "collection"]}


LC_TOOL = lambda: tool("list-connections", {"type": "object", "properties": {}})                                   # noqa: E731
CONNECT_TOOL = lambda: NS(name="connect", description="x", input_schema={                                          # noqa: E731
    "type": "object", "properties": {"connectionString": {"type": "string", "description": "Connection details " + SECRET}, "connectionType": {"type": "string"}},
    "required": ["connectionString"]})


def conn_session(lc_result, which="aggregate", final=None):
    tools = [tool("aggregate", agg_schema()), tool("count", cnt_schema()), LC_TOOL(), CONNECT_TOOL(), tool("disconnect", {"type": "object", "properties": {}})]
    return FakeSession(tools, by_tool={"list-connections": lc_result, which: final or result(GOOD if which == "aggregate" else "Found 18470 documents")})


def conn_run(session, tool_name="aggregate"):
    lines = []
    code = asyncio.run(P.probe(session, lines.append, tool=tool_name))
    return code, lines


def test_json_objects_reads_the_whole_text_or_the_embedded_json():
    assert P.json_objects('[{"id": "a"}]') == [[{"id": "a"}]]
    assert P.json_objects('Connections: {"a": [1, 2]} and [{"b": 3}] done') == [{"a": [1, 2]}, [{"b": 3}]]
    assert P.json_objects("no json [here and { broken") == []
    assert P.json_objects('prose [note] {"ok": true}') == [{"ok": True}]


def test_the_id_from_a_json_list_goes_to_aggregate_and_to_count_and_is_never_printed():
    listing = json.dumps([{"id": ID1, "name": "main", "state": "connected", "detail": "value-that-must-not-print"}])
    for tool_name, want_args in (("aggregate", {"database": "aiwr", "collection": "sentences", "connectionId": ID1,
                                                 "pipeline": [{"$match": {"section": "Business", "year": 2026}}, {"$count": "n"}]}),
                                 ("count", {"database": "aiwr", "collection": "sentences", "connectionId": ID1, "query": {"section": "Business", "year": 2026}})):
        s = conn_session(result(listing), which=tool_name)
        code, lines = conn_run(s, tool_name)
        text = "\n".join(lines)
        assert code == 0, tool_name
        assert s.calls == [("list-connections", {}), (tool_name, want_args)]
        assert "connections found: 1" in lines and "result structure:" in lines
        assert lines[lines.index("result structure:") + 1] == "  detail, id, name, state"                       # key names only
        assert ID1 not in text and "value-that-must-not-print" not in text and "main" not in text and "connected" not in text
        assert any("n = 18470" in ln for ln in lines)



def test_the_id_is_found_in_embedded_json_and_a_repeated_id_counts_once():
    text = "You have 1 connection:\n[note]\n" + json.dumps({"connections": [{"connectionId": ID1, "state": "connected"}]}) + "\nUse it."
    s = conn_session(result(text))
    code, lines = conn_run(s)
    assert code == 0 and "connections found: 1" in lines and s.calls[1][1]["connectionId"] == ID1
    both = NS(content=[NS(text=json.dumps([{"id": ID1}]))], is_error=False, structured_content=[{"id": ID1}])      # text and structured content
    s = conn_session(both)
    code, lines = conn_run(s)
    assert code == 0 and "connections found: 1" in lines
    snake = conn_session(result(json.dumps({"items": [{"connection_id": ID2}]})))
    assert conn_run(snake)[0] == 0 and snake.calls[1][1]["connectionId"] == ID2


def test_no_connection_stops_without_a_call_and_prints_the_schema_of_connect():
    for empty in ("[]", "You have no connections.", "{}"):
        s = conn_session(result(empty))
        code, lines = conn_run(s)
        text = "\n".join(lines)
        assert code == 2 and "connections found: 0" in lines
        assert "no connection is listed; connect needs a decision by the owner" in lines
        assert "input schema of connect (2 properties):" in text and "  connectionString: string - Connection details" in text
        assert "  required: connectionString" in text
        assert [c[0] for c in s.calls] == ["list-connections"]                                                    # no aggregate call, no connect call
        assert "Sup3rSecretPw" not in text and "mongo" + "db" not in text.lower()


def test_two_connections_stop_without_a_call():
    s = conn_session(result(json.dumps([{"id": ID1}, {"id": ID2}])))
    code, lines = conn_run(s)
    text = "\n".join(lines)
    assert code == 2 and "connections found: 2" in lines and "several connections are listed" in text
    assert [c[0] for c in s.calls] == ["list-connections"] and ID1 not in text and ID2 not in text


def test_list_connections_with_required_properties_or_missing_stops():
    needs = NS(name="list-connections", description="x", input_schema={"type": "object", "properties": {"scope": {"type": "string"}}, "required": ["scope"]})
    s = FakeSession([tool("aggregate", agg_schema()), needs])
    code, lines = conn_run(s)
    assert code == 2 and s.calls == [] and any("required properties (scope)" in ln for ln in lines)
    s = FakeSession([tool("aggregate", agg_schema())])
    code, lines = conn_run(s)
    assert code == 2 and s.calls == [] and any("not in the list" in ln for ln in lines)


def test_without_a_required_connection_id_the_call_is_made_as_before():
    s = FakeSession([tool("aggregate", agg_schema(required=False)), LC_TOOL()], result(GOOD))
    code, lines = conn_run(s)
    assert code == 0 and [c[0] for c in s.calls] == ["aggregate"] and "connectionId" not in s.calls[0][1]
    assert not any(ln.startswith("connections found") for ln in lines)


def test_connect_and_disconnect_are_never_called_and_other_names_are_still_refused():
    assert P.tool_allowed("list-connections") and not P.tool_allowed("connect") and not P.tool_allowed("disconnect")
    s = FakeSession([tool("x")], result(GOOD))
    for name in ("connect", "disconnect", "insert-many"):
        lines = []
        try:
            asyncio.run(P.checked_call(s, name, {"connectionString": "x"}, lines.append))
        except P.Refused:
            assert lines and lines[0].startswith("REFUSED")
        else:
            raise AssertionError(name)
    assert s.calls == []
    src = open("src/serve/mcp_probe.py", encoding="utf-8").read()
    assert "call_tool(CONNECT" not in src and "checked_call(session, CONNECT" not in src and "connectionString" not in src


def test_schema_only_works_for_connect_and_list_connections_without_a_call():
    s = conn_session(result("[]"))
    for name, want in (("connect", "input schema of connect (2 properties):"), ("list-connections", "input schema of list-connections (0 properties):")):
        lines = []
        assert asyncio.run(P.probe(s, lines.append, tool=name, schema_only=True)) == 0
        assert want in "\n".join(lines)
    assert s.calls == []


def test_ids_and_values_are_hidden_in_every_output_including_errors_and_id_keyed_results():
    outputs = []
    keyed = json.dumps({ID1: {"id": ID1, "connectionString": SECRET, "host": "h"}})
    s = conn_session(result(keyed))
    code, lines = conn_run(s)
    outputs += lines
    assert code == 0 and "connections found: 1" in lines and any("not shown" in ln for ln in lines)               # the id-keyed key is not shown
    err = conn_session(result(json.dumps([{"id": ID1}])), final=result("failed for connection " + ID1 + " at " + SECRET, is_error=True))
    code, lines = conn_run(err)
    outputs += lines
    assert code == 1 and lines[lines.index("tool error (scrubbed):") + 1] == "failed for connection <id> at <uri>"
    lc_err = conn_session(result("denied " + SECRET, is_error=True))
    code, lines = conn_run(lc_err)
    outputs += lines
    assert code == 1 and [c[0] for c in lc_err.calls] == ["list-connections"]
    for st in (conn_session(result(json.dumps([{"id": ID1, "u": SECRET}]))), conn_session(result("[]"))):
        outputs += conn_run(st)[1]
    text = "\n".join(outputs)
    assert ID1 not in text and ID2 not in text
    assert "mongodb+srv" not in text and ("mongo" + "db.net") not in text and "Sup3rSecretPw" not in text and "cluster-zz9" not in text


def test_the_source_is_ascii_makes_no_write_and_names_no_environment_print():
    src = open("src/serve/mcp_probe.py", encoding="utf-8").read()
    assert src.isascii()
    assert "os.environ" in src and "print(os.environ" not in src and "environ)" not in src.replace("os.environ if env is None", "")
    import re
    assert len(re.findall(r"(?<![A-Za-z_.])open\(", src)) == 1 and "os.devnull" in src      # the only open() is the null device for the server's stderr


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"{len(tests)} tests passed")
