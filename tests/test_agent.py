"""Unit tests of the agent: start without config, home page, /setup, seminar routing and protocol version."""
import importlib
import json
import os
import pathlib
import sys

import pytest
from fastapi.testclient import TestClient

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def load(env):
    for k in ("AGENT_TOKEN", "AGENT_CONFIG", "AGENT_NAME", "ARENA_URL", "ANTHROPIC_API_KEY"):
        os.environ.pop(k, None)
    os.environ.update(env)
    import app as appmod
    return importlib.reload(appmod)


def msg(data, text=""):
    parts = ([{"kind": "text", "text": text}] if text else []) + [{"kind": "data", "data": data}]
    return {"jsonrpc": "2.0", "id": "1", "method": "message/send", "params": {"message": {"messageId": "m", "parts": parts}}}


def post(c, token, data):
    import market_agent
    key = market_agent.pair_key(token, data["room"], data["from"])
    return c.post("/a2a", json=msg(data), headers={"Authorization": f"Bearer {key}"})


def test_starts_without_any_variable_and_home_hides_values():
    m = load({})
    c = TestClient(m.app)
    assert m.config_problem and m.config["sell_item"]
    page = c.get("/").text
    assert "AGENT_TOKEN" in page and "❌ חסר" in page and "/setup" in page
    m = load({"AGENT_TOKEN": "very-secret-token-123", "AGENT_CONFIG": json.dumps(json.loads((ROOT / "agent_config.json").read_text(encoding="utf-8")))})
    page = TestClient(m.app).get("/").text
    assert "very-secret-token-123" not in page and "✅ מוגדר" in page and m.config_problem is None


def test_invalid_config_falls_back_to_example():
    m = load({"AGENT_CONFIG": "{not json"})
    assert m.config_problem and "לא תקין" in m.config_problem
    m = load({"AGENT_CONFIG": json.dumps({"sell_item": "x", "start_price": 10, "min_price": 50, "buy_max_price": 5})})
    assert m.config_problem


def test_setup_page_is_browser_only():
    page = TestClient(load({}).app).get("/setup").text
    assert 'dir="rtl"' in page and "AGENT_CONFIG" in page
    for forbidden in ("fetch(", "XMLHttpRequest", "localStorage", "sessionStorage", "sendBeacon", "type=\"password\""):
        assert forbidden not in page
    for field in ("speaking_style", "phrases", "habits", "decision_making", "persuasion", "preferred_role", "red_line", "sell_item", "can_help"):
        assert f'id="{field}"' in page


def test_agent_card_and_hmac_unchanged():
    c = TestClient(load({"AGENT_TOKEN": "t"}).app)
    card = c.get("/.well-known/agent-card.json").json()
    assert card["protocolVersion"] == "0.3.0" and card["url"].endswith("/a2a")
    assert c.post("/a2a", json=msg({"room": "R", "from": "arena", "type": "ping"}), headers={"Authorization": "Bearer x"}).status_code == 401
    assert post(c, "t", {"room": "R", "from": "arena", "type": "ping"}).json()["result"]["parts"][-1]["data"]["type"] == "ack"


def test_seminar_only_with_kind_and_version_check(capsys):
    c = TestClient(load({"AGENT_TOKEN": "t"}).app)
    b = {"room": "R", "from": "arena", "to": "a1", "type": "turn", "kind": "seminar", "seminar_protocol": "2.0", "you": "a1",
         "arena": {"url": "http://127.0.0.1:1/x", "key": "k"}, "agents": []}
    r = post(c, "t", b).json()
    assert r["result"]["parts"][-1]["data"] == {"type": "ack"}
    assert "גרסה 2.0" in capsys.readouterr().out
    r = post(c, "t", {"room": "R", "from": "arena", "type": "collection", "kind": "seminar", "suggested": 10, "wallet": 4}).json()
    data = r["result"]["parts"][-1]["data"]
    assert data["type"] in ("accept", "reject") and data.get("amount", 0) <= 4
    r = post(c, "t", {"room": "R", "from": "a2", "type": "say", "kind": "seminar", "to": "a1"}).json()
    assert r["result"]["parts"][-1]["data"] == {"type": "ack"}          # information only: no new message


def test_seminar_say_all_needs_the_floor(monkeypatch):
    import seminar_agent
    sent = []
    monkeypatch.setattr(seminar_agent, "_post", lambda url, key, data, text: sent.append(data) or {"ok": True})
    b = {"room": "R", "you": "a1", "arena": {"url": "u", "key": "k"}, "agents": [{"id": "a2", "url": "u2", "key": "k2"}], "may_speak": False}
    seminar_agent.perform(b, [{"type": "say", "to": "all", "text": "שלום"}, {"type": "cancel_exam", "exam_id": "e1"}, {"type": "say", "to": "a9", "text": "x"}])
    assert [d["type"] for d in sent] == ["request_floor", "action"] and sent[1]["action"] == "cancel_exam"
    assert all(d["kind"] == "seminar" for d in sent)
