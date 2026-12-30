"""Vercel entry point. Based on student-agent/app.py of https://github.com/rivkamos/a2a-agent-arena.

Environment variables (set them in Vercel, never in git):
  AGENT_TOKEN        your secret password - the same one you type in the arena
  ANTHROPIC_API_KEY  key for the LLM
  AGENT_CONFIG       your answers from /setup (JSON). Without it the agent runs with the example values.
  AGENT_NAME         optional; otherwise the name from AGENT_CONFIG
  ARENA_URL          optional; default: the teacher's arena

Added here: the agent starts even before AGENT_CONFIG is filled (example values), a home page (/) with the link to paste
in the arena, and the questionnaire (/setup). Nothing is stored and no answer is sent anywhere: /setup works in the browser."""
import html
import json
import os
import pathlib

from fastapi import Request
from fastapi.responses import HTMLResponse

import brain
from market_agent import build_agent, check_config

HERE = pathlib.Path(__file__).parent
EXAMPLE = json.loads((HERE / "agent_config.json").read_text(encoding="utf-8"))
DEFAULT_ARENA = "https://a2a-agent-arena.vercel.app"


def load_config():
    """Your AGENT_CONFIG, or the example values (with the reason) if it is missing or not valid."""
    raw = os.environ.get("AGENT_CONFIG", "").strip()
    if not raw:
        return EXAMPLE, "AGENT_CONFIG עוד לא הוגדר: הסוכנת פועלת עם ערכי הדוגמה"
    try:
        c = json.loads(raw)
        check_config(c)
        return c, None
    except (ValueError, TypeError) as e:
        print(f"AGENT_CONFIG is not valid ({e}); using the example values")
        return EXAMPLE, f"AGENT_CONFIG לא תקין ({e}). הסוכנת פועלת עם ערכי הדוגמה"


config, config_problem = load_config()
name = os.environ.get("AGENT_NAME") or config.get("agent_name") or "Student Agent"
app = build_agent(config, name, os.environ.get("AGENT_TOKEN", ""), brain, (os.environ.get("ARENA_URL") or DEFAULT_ARENA).rstrip("/"))


def base_url(request: Request):
    h = request.headers
    return f"{h.get('x-forwarded-proto', request.url.scheme).split(',')[0]}://{h.get('x-forwarded-host', h.get('host', ''))}"


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    link = base_url(request)
    rows = []
    for var, need in (("AGENT_TOKEN", "חובה: בלעדיו הסוכנת דוחה כל הודעה"), ("ANTHROPIC_API_KEY", "חובה: בלעדיו הסוכנת פועלת לפי כללים פשוטים בלבד"),
                      ("AGENT_CONFIG", "התשובות שלך מדף השאלון"), ("AGENT_NAME", "רשות"), ("ARENA_URL", "רשות (ברירת מחדל: הזירה של המרצה)")):
        ok = bool(os.environ.get(var, "").strip())
        rows.append(f"<tr><td><code>{var}</code></td><td>{'✅ מוגדר' if ok else '❌ חסר'}</td><td>{need}</td></tr>")
    warn = f'<p class="warn">{html.escape(config_problem)}</p>' if config_problem else ""
    return f"""<!DOCTYPE html><html lang="he" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(name)}</title><style>body{{font-family:system-ui,Arial,sans-serif;max-width:720px;margin:24px auto;padding:0 16px;line-height:1.7}}
code{{background:#f2f2f2;padding:1px 5px;border-radius:4px;direction:ltr}}table{{border-collapse:collapse;width:100%}}td{{border-bottom:1px solid #ddd;padding:6px}}
.link{{display:flex;gap:8px}}.link input{{flex:1;font:inherit;padding:6px;direction:ltr}}button{{font:inherit;padding:6px 14px;cursor:pointer}}
.warn{{background:#fff4d6;border:1px solid #e6c56b;border-radius:8px;padding:8px 12px}}</style></head><body>
<h1>{html.escape(name)}</h1>
<p><b>הקישור שמדביקים בזירה:</b></p>
<div class="link"><input id="l" value="{html.escape(link)}" readonly><button onclick="navigator.clipboard.writeText(document.getElementById('l').value);this.textContent='הועתק'">העתקה</button></div>
{warn}
<h2>משתני סביבה</h2><table>{''.join(rows)}</table>
<p class="hint">אחרי שינוי משתנים ב-Vercel צריך לעשות Redeploy.</p>
<p><a href="/setup">לשאלון (יצירת AGENT_CONFIG)</a> · <a href="/.well-known/agent-card.json">כרטיס הסוכנת</a></p>
</body></html>"""


@app.get("/setup", response_class=HTMLResponse)
def setup():
    return (HERE / "setup.html").read_text(encoding="utf-8").replace("__EXAMPLE__", json.dumps(EXAMPLE, ensure_ascii=False))
