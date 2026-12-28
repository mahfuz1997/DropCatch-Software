import io
import json
import shutil
import subprocess
import threading
import time
import zipfile
from datetime import timedelta

import httpx
import pytest
import uvicorn

from dropcatch.claude import FILE, NEW, TOOLS
from dropcatch.clock import utcnow
from dropcatch.web.app import create_app

SITE = "http://127.0.0.1"
META = {"io.modelcontextprotocol/protocolVersion": NEW, "io.modelcontextprotocol/clientInfo": {"name": "t", "version": "1"}, "io.modelcontextprotocol/clientCapabilities": {}}


@pytest.fixture
def app(tmp_path):
    app = create_app(str(tmp_path / "a.db"), start_services=False)
    db, soon = app.state.svc.db, (utcnow() + timedelta(hours=9)).isoformat()
    db.save_account("porkbun", {"api_key": "SECRET-K", "secret_key": "SECRET-S"})
    row = lambda d, score, **k: {"domain": d, "score": score, "grade": "A", "type": "words", "words": ["blue", "harbor"], **k}  # noqa: E731
    db.set_setting("droplists_state", {"finished": utcnow().isoformat(), "kept": 4, "rows": [
        row("blueharbor.com", 96, kind="dropped", status="available"), row("goneharbor.com", 95, kind="dropped", status="taken"),
        row("nextharbor.com", 90, kind="expiring", status="pending_delete", drop_day=soon[:10], tlds=3, all_list=["net", "org", "io"]), row("lowharbor.com", 40, kind="dropped", status="available")]})
    db.set_setting("closeouts_state", {"godaddy": {"finished": utcnow().isoformat(), "rows": [
        row("cheapharbor.com", 85, price="$11", ends=soon, link="https://example.com/1"), row("dearharbor.com", 88, price="$1,050", ends=soon),
        row("pastharbor.com", 99, price="$5", ends="2020-01-01T00:00:00Z")]}})
    return app


@pytest.fixture
def ask(app):
    async def ask(name, **args):
        r = (await app.state.svc.claude.answer({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}}))["result"]
        text = r["content"][0]["text"]
        return text if r["isError"] else json.loads(text)
    return ask


def found(got):
    return [n["domain"] for n in got["names"]]


async def test_the_key_opens_one_route_and_a_new_file_ends_the_old_key(app):
    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=SITE, headers={"x-requested-with": "dropcatch"})
    assert (await c.post("/api/claude/file")).status_code == 401
    await c.post("/api/auth/setup", json={"username": "a", "password": "password1"})
    key = lambda r: json.loads(zipfile.ZipFile(io.BytesIO(__import__("base64").b64decode(r.json()["b64"]))).read("server/setup.json"))["key"]  # noqa: E731
    first, state = key(await c.post("/api/claude/file")), (await c.get("/api/claude")).json()
    assert state["file"] == FILE and state["made"] and first not in json.dumps(app.state.svc.db.setting("claude_key"))
    assert "claude_key" not in (await c.get("/api/settings")).json()
    out = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=SITE)
    asked = lambda k, p="/api/claude/ask": out.post(p, headers={"Authorization": f"Bearer {k}"}, json={"jsonrpc": "2.0", "id": 1, "method": "ping"})  # noqa: E731
    assert (await asked(first)).json() == {"jsonrpc": "2.0", "id": 1, "result": {}}
    for p in ("/api/claude/file", "/api/watches", "/api/link/watches", "/api/spending/stop", "/api/drops/register"):
        assert (await asked(first, p)).status_code == 401
    assert (await out.get("/api/accounts", headers={"Authorization": f"Bearer {first}"})).status_code == 401
    assert (await c.post("/api/claude/ask", json={"jsonrpc": "2.0", "id": 1, "method": "ping"})).status_code == 401  # nor does the login open this one
    second = key(await c.post("/api/claude/file"))
    assert (await asked(first)).status_code == 401 and (await asked(second)).status_code == 200
    await c.delete("/api/claude")
    assert (await asked(second)).status_code == 401 and (await asked("")).status_code == 401
    assert (await c.post("https://drops.example.com/api/claude/file")).status_code in (400, 401)


async def test_it_speaks_the_versions_before_and_from_july_2026(app):
    say = lambda method, mid=1, **p: app.state.svc.claude.answer({"jsonrpc": "2.0", "id": mid, "method": method, "params": p})  # noqa: E731
    assert (await say("initialize", protocolVersion="2025-06-18"))["result"]["protocolVersion"] == "2025-06-18"
    assert (await say("initialize", protocolVersion="1999-01-01"))["result"]["protocolVersion"] == "2025-11-25"
    assert (await say("server/discover", _meta=META))["result"]["supportedVersions"] == [NEW]
    err = (await say("tools/list", _meta={**META, "io.modelcontextprotocol/protocolVersion": "2030-01-01"}))["error"]
    assert err["code"] == -32022 and err["data"] == {"supported": [NEW], "requested": "2030-01-01"}
    assert [t["name"] for t in (await say("tools/list"))["result"]["tools"]] == [t["name"] for t in TOOLS]
    assert all(t["annotations"]["readOnlyHint"] for t in TOOLS)
    assert (await say("resources/list"))["error"]["code"] == -32601 and (await say("tools/call", name="buy"))["error"]["code"] == -32602
    assert await app.state.svc.claude.answer({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    for odd in ([], 3, None, {}, {"id": 1}, {"id": 1, "method": 5}):
        assert (await app.state.svc.claude.answer(odd))["error"]["code"] == -32600


async def test_names_are_found_over_all_lists_without_taken_ended_and_hidden_ones(app, ask):
    got = await ask("find_names")
    assert found(got) == ["blueharbor.com", "nextharbor.com", "dearharbor.com", "cheapharbor.com"] and got["total"] == 4
    assert got["names"][0]["state"] == "free to register" and got["names"][3]["price"] == 11 and got["names"][3]["link"] == "https://example.com/1"
    assert found(await ask("find_names", max_price=50)) == ["blueharbor.com", "nextharbor.com", "cheapharbor.com"]
    assert found(await ask("find_names", kinds=["closeout"], sort="price")) == ["cheapharbor.com", "dearharbor.com"]
    page = await ask("find_names", limit=1, start=1)
    assert found(page) == ["nextharbor.com"] and page["total"] == 4
    app.state.svc.rejected.add(["blueharbor.com"])
    assert "blueharbor.com" not in found(await ask("find_names"))
    assert "Nothing fits" in (await ask("find_names", contains=["zzz"]))["note"]


@pytest.mark.parametrize("args, why", [({"max_prise": 5}, "unknown argument: max_prise"), ({"kinds": ["free"]}, "kinds must be"), ({"kinds": "dropped"}, "kinds must be"), ({"sort": "best"}, "sort must be"), ({"min_score": "high"}, "not a number"),
                                       ({"min_score": 900}, "0 to 100"), ({"words": [7]}, "words must be"), ({"words": [[1]]}, "words must be"), ({"tlds": 5}, "tlds must be a list"), ({"limit": "x"}, "not a whole number"), ({"max_price": 1e999}, "max price"),
                                       ({"min_length": 1e999}, "")])
async def test_a_wrong_question_is_refused_with_the_reason(ask, args, why):
    got = await ask("find_names", **args)
    assert isinstance(got, str) and why in got and "log" not in got


async def test_details_and_own_names_show_no_secrets_and_change_nothing(app, ask):
    db = app.state.svc.db
    app.state.svc.shortlist.add(["blueharbor.com"], "ask the clinic")
    db.x("INSERT INTO portfolio(domain, registrar, cost, status) VALUES ('mine.com', 'porkbun', 11, 'owned')")
    db.x("INSERT INTO offers(domain, at, who, contact, amount) VALUES ('mine.com', 'x', 'PERSON', 'person@example.com', 500)")
    db.x("INSERT INTO watches(domain, registrar) VALUES ('watched.com', 'auto')")
    tables = [r["name"] for r in db.q("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite%'") if r["name"] != "domain_scores"]  # that one only remembers a score worked out before
    count = lambda: {t: db.one(f"SELECT COUNT(*) n FROM {t}")["n"] for t in tables}  # noqa: E731
    before = count()
    one, own = (await ask("name_details", domains=["https://www.BlueHarbor.com/", "mine.com", "nobody-knows-this.org"]))["names"], {}
    assert [n["domain"] for n in one] == ["blueharbor.com", "mine.com", "nobody-knows-this.org"]
    assert one[0]["yours"] == {"starred": True, "note": "ask the clinic"} and one[1]["yours"]["portfolio"] == "owned" and one[0]["why_this_score"]
    assert (await ask("name_details", domains=["nextharbor.com"]))["names"][0]["taken_in_other_extensions"] == ["net", "org", "io"]
    for which in ("shortlist", "watching", "portfolio", "backorders"):
        own[which] = await ask("my_names", which=which)
    assert [own[w]["total"] for w in own] == [1, 1, 1, 0]
    everything = json.dumps([one, own, await ask("overview"), await ask("day_plan"), await ask("find_names")])
    assert "SECRET" not in everything and "PERSON" not in everything and "person@" not in everything
    assert count() == before
    assert "which must be" in await ask("my_names") and "at most 10" in await ask("name_details", domains=[f"a{i}.com" for i in range(11)])
    assert "not a domain name" in await ask("name_details", domains=["hello there"]) and "must be a list" in await ask("name_details")


async def test_the_registry_is_asked_only_while_no_race_is_near(app, ask):
    svc, asked = app.state.svc, []

    async def look(rdap, names):
        asked.append(names)
        return {names[0]: "available"}
    svc.shortlist.look = look
    got = await ask("check_names", domains=["a.com", "b.com"])
    assert got["names"] == {"a.com": "free to register", "b.com": "the registry did not answer: ask again later"}
    now = utcnow()
    svc.db.x("INSERT INTO schedules(domain, start_at, end_at, interval_ms, registrar, status) VALUES ('c.com', ?, ?, 500, 'auto', 'armed')",
             (now.isoformat(), (now + timedelta(minutes=5)).isoformat()))
    assert "racing" in await ask("check_names", domains=["a.com"]) and len(asked) == 1


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node, which the Claude app brings along")
def test_the_file_works_as_the_claude_app_runs_it(app, tmp_path):
    server = uvicorn.Server(uvicorn.Config(app, port=0, log_level="error"))
    running = threading.Thread(target=server.run)
    running.start()
    while not server.started:
        time.sleep(.02)
    port = server.servers[0].sockets[0].getsockname()[1]
    (tmp_path / "port.txt").write_text(str(port))
    pack = zipfile.ZipFile(io.BytesIO(app.state.svc.claude.bundle(1)))  # made while it was at another port
    pack.extractall(tmp_path / "x")
    entry = json.loads(pack.read("manifest.json"))["server"]["entry_point"]

    def talk(*messages):
        p = subprocess.run(["node", str(tmp_path / "x" / entry)], input="\n".join(map(json.dumps, messages)) + "\nnot json\n", capture_output=True, text=True, encoding="utf-8", timeout=60)
        assert not p.stderr
        return {m["id"]: m for m in map(json.loads, p.stdout.splitlines())}
    talked = ({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}}, {"jsonrpc": "2.0", "method": "notifications/initialized"},
              {"jsonrpc": "2.0", "id": "two", "method": "tools/list"}, {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "find_names", "arguments": {"contains": ["blue", "zürich"]}}})
    try:
        got = talk(*talked)
        assert set(got) == {1, "two", 3, None} and got[1]["result"]["protocolVersion"] == "2025-06-18"
        assert "blueharbor.com" in got[3]["result"]["content"][0]["text"]
        app.state.svc.claude.disconnect()
        refused = talk(*talked)[3]["result"]
        assert refused["isError"] and "get a new file" in refused["content"][0]["text"]
    finally:
        server.should_exit = True
        running.join()
    closed = talk(*talked)
    assert closed[1] == got[1] and closed["two"] == got["two"]
    assert closed[3]["result"]["isError"] and "isn't running" in closed[3]["result"]["content"][0]["text"]
