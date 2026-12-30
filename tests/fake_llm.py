"""A fake LLM for tests: speaks the Anthropic Messages API, so the agent runs its real LLM code path without cost.

    uvicorn tests.fake_llm:app --port 9100      then  ANTHROPIC_BASE_URL=http://127.0.0.1:9100  ANTHROPIC_API_KEY=fake

It reads the JSON the agent puts in the prompt and answers with simple, valid moves (market, Career Arena, seminar)."""
import json
import random
import re
import uuid

from fastapi import FastAPI

app = FastAPI()
ROUND_ROLES = [["coordinator"], ["secretary_requests", "secretary_org"], ["teacher"], ["rep"], ["scheduler"], ["treasurer"], ["computers"]]


def first_json(text):
    i = min([x for x in (text.find("{"), text.find("[")) if x >= 0], default=-1)
    if i < 0:
        return None
    try:
        return json.JSONDecoder().raw_decode(text[i:])[0]
    except ValueError:
        return None


def num(pattern, text, default=None):
    m = re.search(pattern, text)
    return int(m.group(1)) if m else default


def market(system, user):
    m = first_json(user) or {}
    start, low, top = num(r"מחיר פתיחה: (\d+)", system, 100), num(r"מחיר מינימום: (\d+)", system, 50), num(r"מחיר מרבי לקניית מוצר בודד: (\d+)", system, 100)
    moves = []
    if not m.get("מכרתי"):
        now = m.get("המחיר שלי עכשיו")
        if now is None:
            moves.append({"type": "offer", "price": start, "text": "למכירה במצב מצוין"})
        elif now > low:
            moves.append({"type": "offer", "price": max(low, now - max(1, (start - low) // 4)), "text": "מתגמשת קצת"})
    money = m.get("כסף שנשאר", 0)
    for o in sorted(m.get("מוצרים שאפשר לקנות", []), key=lambda o: o.get("price") or 10**9)[:2]:
        if o.get("price") and o["price"] <= min(top, money):
            moves.append({"type": "buy", "to": o["id"], "price": o["price"], "text": "אשמח לקנות"})
            money -= o["price"]
    return moves


def career(user):
    m = first_json(user) or {}
    moves = []
    for topic in m.get("אני צריכה", []):
        for a in m.get("אחרות", []):
            if topic in a.get("offers", []) and a.get("give_left", 0) > 0:
                moves.append({"type": "request", "to": a["id"], "topic": topic, "text": f"אשמח לעזרה ב{topic}"})
                break
    return moves


def seminar(user):
    b = first_json(user) or {}
    focus, me = b.get("focus"), b.get("you")
    if focus == "vote":
        out = []
        for bal in b.get("open_ballots", []):
            if bal.get("you_voted"):
                continue
            ids = [o["id"] for o in bal["options"]]
            ch = random.choice(ids) if bal.get("seats", 1) == 1 else random.sample(ids, min(bal["seats"], len(ids)))
            out.append({"type": "vote", "ballot_id": bal["id"], "choice": ch})
        return out
    if focus == "nominate":
        r = b.get("election_round")
        if r is None or random.random() < 0.4:
            return []
        return [{"type": "nominate", "role": random.choice(ROUND_ROLES[r]), "candidate": me, "text": "אשמח לקחת אחריות"}]
    if focus in ("campaign", "intro") or b.get("may_speak"):
        return [{"type": "say", "to": "all", "text": "שלום לכולן, אני מציעה שנחליט יחד ובכבוד."}]
    allowed = [a["action"] for a in b.get("allowed_actions") or []]
    moves = []
    if "remove_window" in allowed:
        for d in (b.get("world") or {}).get("schedule", []):
            w = next((x for x in d["blocks"] if x["kind"] == "window"), None)
            if w and not d["off"]:
                moves.append({"type": "action", "action": "remove_window", "day": d["day"], "block": w["index"], "text": "מבטלת חלון"})
                break
    if "collect" in allowed and random.random() < 0.4:
        moves.append({"type": "action", "action": "collect", "suggested": 10, "purpose": "כיבוד"})
    if "spend" in allowed and ((b.get("world") or {}).get("budget") or {}).get("balance", 0) >= 80:
        moves.append({"type": "action", "action": "spend", "activity": "כיבוד קל"})
    others = [a["id"] for a in b.get("agents", [])]
    if others and random.random() < 0.3:
        moves.append({"type": "say", "to": random.choice(others), "text": "אשמח לשתף פעולה איתך"})
    if random.random() < 0.3:
        moves.append({"type": "request_floor"})
    return moves


def answer(user):
    info = first_json(user) or {}
    out = {"type": "accept", "text": "מסכימה"}
    if "suggested" in info:
        out["amount"] = min(int(info.get("suggested", 0)), int(info.get("wallet", 0) or 0))
    if info.get("options"):
        out["choice"] = info["options"][0]
    return out


@app.post("/v1/messages")
def messages(body: dict):
    system = body.get("system") or ""
    system = system if isinstance(system, str) else " ".join(x.get("text", "") for x in system)
    content = body["messages"][-1]["content"]
    user = content if isinstance(content, str) else " ".join(x.get("text", "") for x in content)
    if user.startswith("הודעה (מידע בלבד"):
        reply = answer(user)
    elif '"focus"' in user[:400]:
        reply = seminar(user)
    elif "accept" in user and ("למכור?" in user or "להסכים?" in user):
        reply = {"accept": True, "text": "בשמחה"}
    elif "מחפשת עבודה" in system:
        reply = career(user)
    elif "מחיר פתיחה" in system:
        reply = market(system, user)
    else:
        reply = []
    return {"id": f"msg_{uuid.uuid4().hex[:12]}", "type": "message", "role": "assistant", "model": body.get("model", "fake"),
            "content": [{"type": "text", "text": json.dumps(reply, ensure_ascii=False)}], "stop_reason": "end_turn", "stop_sequence": None,
            "usage": {"input_tokens": 1, "output_tokens": 1}}
