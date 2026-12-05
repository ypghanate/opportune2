"""The HTTP layer: approve -> applications -> stage change with a screenshot upload, using the fake calendar and Claude."""
import asyncio, os, sys, json, tempfile, base64, types
from datetime import datetime, timedelta, timezone
tmp = tempfile.mkdtemp()
os.environ.update(TAVILY_API_KEY="x", ANTHROPIC_API_KEY="x", JWT_SECRET="j" * 32, TOKEN_ENC_KEY="Zm9vYmFyZm9vYmFyZm9vYmFyZm9vYmFyZm9vYmFyMTI=", DATA_DIR=tmp)
if os.environ.get("DATABASE_URL"):  # run against a throwaway Postgres: empty it first
    import psycopg
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as _raw:
        _raw.execute("DROP SCHEMA public CASCADE"); _raw.execute("CREATE SCHEMA public")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend"))
import db, server, runner
from fastapi.testclient import TestClient
import main

UTC = timezone.utc
now = datetime.now(UTC)
iso = lambda d: d.isoformat()
at = lambda days, h=12: (now + timedelta(days=days)).replace(hour=h, minute=0, second=0, microsecond=0)

class Ex:
    def __init__(s, v): s.v = v
    def execute(s): return s.v
class Cal:
    def __init__(s): s.ev = {}; s.n = 0
    def events(s): return s
    def list(s, **k): return Ex({"items": list(s.ev.values())})
    def insert(s, calendarId, body):
        s.n += 1; e = {**body, "id": f"e{s.n}", "htmlLink": "https://cal/x"}; s.ev[e["id"]] = e; return Ex(e)
    def delete(s, calendarId, eventId): s.ev.pop(eventId, None); return Ex(None)
cal = Cal(); server.get_calendar_service = lambda: cal
facts = {}
async def fake_ask(messages, schema, **kw):
    if schema is server.EmailFacts:
        img = messages[0]["content"][0]; assert img["type"] == "image" and img["source"]["media_type"] == "image/png"
        return server.EmailFacts(is_about_this_company=True, kind="oa", deadline=iso(at(6, 17)), duration_minutes=60, summary="Do the test.")
    return server.ScheduleSuggestions(suggestions=[])
server.ask = fake_ask

async def fake_plan(user_id, items): return await server.plan_application(items)
from contextlib import asynccontextmanager
@asynccontextmanager
async def fake_session(user_id):
    async def call(name, args):
        out = await getattr(server, name)(**args)
        return [out] if isinstance(out, dict) else out
    yield call
runner.tool_session = fake_session
async def fake_change(user_id, args):
    assert os.path.exists(args["screenshot_path"]) if "screenshot_path" in args else True
    return await server.update_stage(**args)
runner.plan, runner.change_stage = fake_plan, fake_change

c = TestClient(main.app)
import uk_data
assert len(uk_data.COMPANIES) > 600
with c:
    assert len(c.get("/api/meta").json()["companies"]) > 600
    r = c.post("/api/auth/register", json={"email": "i@x.co", "password": "longenoughpw1", "name": "Test Student", "university": uk_data.UNIVERSITIES[0], "degree": uk_data.DEGREES[0]})
    H = {"Authorization": "Bearer " + r.json()["access_token"]}
    uid = db.get_user_by_email("i@x.co")["id"]; db.save_google_token(uid, "tok")
    imp = lambda **b: c.post("/api/applications/import", json=b, headers=H)

    r = imp(company="Barclays", kind="spring week", stage="to_apply"); assert r.status_code == 422 and "closing date" in r.text
    r = imp(company="Barclays", kind="spring week", stage="to_apply", deadline=iso(at(-2))[:10]); assert r.status_code == 422 and "passed" in r.text
    r = imp(company="Barclays", kind="spring week", stage="to_apply", deadline=iso(at(15))[:10], applied_on="2026-11-01", note="Referral from a friend")
    assert r.status_code == 200, r.text
    a = r.json(); assert a["stage"] == "to_apply" and any(b["kind"] == "apply" for b in a["blocks"]), a
    print("1. still to apply: apply block + practice planned:", sorted(b["kind"] for b in a["blocks"]))

    assert imp(company="Barclays", kind="spring week", stage="applied").status_code == 409
    print("2. the same company and type twice is refused")

    r = imp(company="Citadel", kind="internship", stage="applied", applied_on="2026-11-10")
    assert r.status_code == 200, r.text
    a = r.json(); assert a["stage"] == "applied" and sorted(b["kind"] for b in a["blocks"] if b["status"] == "planned") == ["practice", "practice"], a
    assert a["colour"] and a["title"] == "Citadel Internship"
    print("3. already applied: practice sessions planned while waiting")

    r = imp(company="Jane Street", kind="internship", stage="oa"); assert r.status_code == 422
    r = imp(company="Jane Street", kind="internship", stage="oa", when=iso(at(6, 17))[:16], duration_minutes=60)
    assert r.status_code == 200, r.text
    a = r.json(); kinds = sorted(b["kind"] for b in a["blocks"]); assert "oa" in kinds and a["stage"] == "oa", kinds
    print("4. online assessment with a typed deadline:", kinds)

    r = imp(company="Optiver", kind="internship", stage="interview", when=iso(at(9, 14))[:16], duration_minutes=45)
    assert r.status_code == 200, r.text
    a = r.json(); kinds = sorted(b["kind"] for b in a["blocks"]); assert kinds.count("interview") == 1 and kinds.count("interview_prep") == 2, kinds
    assert a["stage"] == "interview"
    print("5. interview: the time is booked and two prep sessions before it")

    r = imp(company="HSBC", kind="spring week", stage="assessment_centre", when=iso(at(-3, 10))[:16])
    assert r.status_code == 200, r.text
    a = r.json(); assert a["stage"] == "assessment_centre" and not [b for b in a["blocks"] if b["status"] == "planned"], a["blocks"]
    assert "already passed" in (a["note"] or "")
    print("6. a past assessment centre is recorded, nothing booked for it")

    r = imp(company="Google", kind="internship", stage="offer", applied_on="2026-09-01"); assert r.status_code == 200 and r.json()["stage"] == "offer" and not r.json()["blocks"]
    r = imp(company="Meta", kind="internship", stage="rejected"); assert r.status_code == 200 and r.json()["stage"] == "rejected"
    print("7. offer and rejected need no calendar")

    r = imp(company="Lazard", kind="spring week", stage="oa", when="not a date"); assert r.status_code == 422
    assert not [x for x in c.get("/api/applications", headers=H).json() if x["company"] == "Lazard"], "a failed add left an application behind"
    r = imp(company="Lazard", kind="hackathon", stage="applied"); assert r.status_code == 422
    print("8. bad input is refused and leaves nothing behind")
    apps = c.get("/api/applications", headers=H).json()
    assert len({x["colour"] for x in apps}) == len(apps), "each company has its own colour"
    print("ALL IMPORT CHECKS PASSED")
