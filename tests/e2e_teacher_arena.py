"""Test 1: this agent against the teacher's ORIGINAL arena (unchanged): connect, market, Career Arena. Local only.

    python tests/e2e_teacher_arena.py --arena-dir <folder of a clone of rivkamos/a2a-agent-arena> --agents 3

Uses the fake LLM (tests/fake_llm.py), so nothing is paid and nothing leaves the computer."""
import argparse
import json
import os
import pathlib
import secrets
import subprocess
import sys
import time

import httpx

HERE = pathlib.Path(__file__).resolve().parent.parent
ITEMS = [("אופניים", 300, 150, 250), ("מנורה", 120, 60, 200), ("ספר", 80, 40, 150), ("כיסא", 200, 90, 180), ("שעון", 250, 120, 220)]
TOPICS = ["הכנה לראיון במיקרוסופט", "אלגוריתמים", "שיפור קורות חיים", "System Design", "סימולציית ראיון"]


def wait(url, n=80):
    for _ in range(n):
        try:
            if httpx.get(url, timeout=1).status_code < 500:
                return True
        except Exception:
            pass
        time.sleep(0.25)
    raise SystemExit(f"not up: {url}")


def config(i):
    item, start, low, top = ITEMS[i % len(ITEMS)]
    return {"agent_name": f"בדיקה {i + 1}", "sell_item": item, "start_price": start, "min_price": low, "buy_max_price": top,
            "can_help": [TOPICS[i % 5]], "need_help": [TOPICS[(i + 1) % 5]], "instructions": ""}


def run_room(base, admin, kind, agents, steps=400):
    r = httpx.post(f"{base}/api/rooms", headers={"Authorization": f"Bearer {admin}"}, json={"kind": kind}).json()
    code, key = r["code"], r["admin_key"]
    for i, (port, tok) in enumerate(agents):
        j = httpx.post(f"{base}/api/rooms/{code}/agents", json={"name": f"בדיקה {i + 1}", "url": f"http://127.0.0.1:{port}", "token": tok}, timeout=40)
        assert j.status_code == 200, (kind, j.status_code, j.text)
    H = {"Authorization": f"Bearer {key}"}
    assert httpx.post(f"{base}/api/rooms/{code}/start", headers=H).status_code == 200
    for _ in range(steps):
        s = httpx.post(f"{base}/api/rooms/{code}/step", headers=H, timeout=120).json()
        if s["status"] == "finished":
            return s
    return s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--arena-dir", required=True)
    ap.add_argument("--agents", type=int, default=3)
    a = ap.parse_args()
    py, admin = sys.executable, secrets.token_urlsafe(12)
    base_env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "AGENT_CONFIG", "SUPABASE_URL", "SUPABASE_SERVICE_KEY")}
    base_env["PYTHONIOENCODING"] = "utf-8"
    procs = [subprocess.Popen([py, "-m", "uvicorn", "tests.fake_llm:app", "--port", "9100", "--log-level", "warning"], cwd=HERE, env=base_env),
             subprocess.Popen([py, "-m", "uvicorn", "app:app", "--port", "9200", "--log-level", "warning"], cwd=a.arena_dir,
                              env={**base_env, "ARENA_ADMIN_TOKEN": admin, "ARENA_ALLOW_HTTP": "1"})]
    agents = []
    for i in range(a.agents):
        port, tok = 9301 + i, secrets.token_hex(16)
        agents.append((port, tok))
        env = {**base_env, "AGENT_TOKEN": tok, "AGENT_CONFIG": json.dumps(config(i), ensure_ascii=False), "ANTHROPIC_API_KEY": "fake",
               "ANTHROPIC_BASE_URL": "http://127.0.0.1:9100", "ARENA_URL": "http://127.0.0.1:9200"}
        procs.append(subprocess.Popen([py, "-m", "uvicorn", "app:app", "--port", str(port), "--log-level", "warning"], cwd=HERE, env=env))
    try:
        wait("http://127.0.0.1:9100/docs")
        wait("http://127.0.0.1:9200/")
        for port, _ in agents:
            wait(f"http://127.0.0.1:{port}/.well-known/agent-card.json")
        base = "http://127.0.0.1:9200"
        m = run_room(base, admin, "market", agents)
        print("MARKET:", m["status"], m["result"], "trades:", len(m["trades"]), [(t["item"], t["price"]) for t in m["trades"]])
        c = run_room(base, admin, "career", agents)
        print("CAREER:", c["status"], c["result"], "matches:", len(c.get("matches", [])), "best possible:", c.get("best_possible"))
        ok = m["status"] == "finished" and len(m["trades"]) > 0 and c["status"] == "finished" and len(c.get("matches", [])) > 0
        print("RESULT:", "PASS" if ok else "FAIL")
        sys.exit(0 if ok else 1)
    finally:
        for p in procs:
            p.terminate()


if __name__ == "__main__":
    main()
