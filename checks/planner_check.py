"""The planner against a fake Google account: Claude is scripted, the tools and the guardrails are real."""
import asyncio, os, sys, json, tempfile, sqlite3
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
tmp = tempfile.mkdtemp()
os.environ.update(TAVILY_API_KEY="x", ANTHROPIC_API_KEY="x", JWT_SECRET="j" * 32, TOKEN_ENC_KEY="Zm9vYmFyZm9vYmFyZm9vYmFyZm9vYmFyZm9vYmFyMTI=", DATA_DIR=tmp, AGENT_INTERVAL_MIN="0", PLANNER="1")
if os.environ.get("DATABASE_URL"):  # run against a throwaway Postgres: empty it first
    import psycopg
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as _raw:
        _raw.execute("DROP SCHEMA public CASCADE"); _raw.execute("CREATE SCHEMA public")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend"))
import db, server, runner, autopilot, planner, calendar_api
from types import SimpleNamespace

UTC = timezone.utc
now = datetime.now(UTC)
iso = lambda d: d.isoformat()
at = lambda days, h=12, m=0: (now + timedelta(days=days)).replace(hour=h, minute=m, second=0, microsecond=0)

class Ex:
    def __init__(s, v): s.v = v
    def execute(s): return s.v
class Cal:
    def __init__(s): s.ev = {}; s.n = 0; s.mode = "events"
    def events(s): s.mode = "events"; return s
    def calendarList(s): s.mode = "cals"; return s
    def list(s, calendarId="primary", **k):
        if s.mode == "cals": return Ex({"items": [{"id": "me", "primary": True, "selected": True}, {"id": "uni", "selected": True}]})
        return Ex({"items": [e for e in s.ev.values() if e["_cal"] == calendarId]})
    def insert(s, calendarId, body):
        s.n += 1; e = {**body, "id": f"e{s.n}", "htmlLink": f"https://cal/e{s.n}", "_cal": "primary"}; s.ev[e["id"]] = e; return Ex(e)
    def delete(s, calendarId, eventId): s.ev.pop(eventId); return Ex(None)
    def add(s, title, start, end, cal="uni", **kw):
        s.n += 1; e = {"id": f"x{s.n}", "summary": title, "start": {"dateTime": iso(start)}, "end": {"dateTime": iso(end)}, "_cal": cal, **kw}; s.ev[e["id"]] = e; return e
cal = Cal(); server.get_calendar_service = lambda: cal

async def fake_ask(messages, schema, **kw): return server.ScheduleSuggestions(suggestions=[])  # the code finds the slots
server.ask = fake_ask

@asynccontextmanager
async def fake_session(user_id):
    async def call(name, args):
        out = await getattr(server, name)(**args)
        return [out] if isinstance(out, dict) else out
    yield call
runner.tool_session = fake_session
async def fake_plan(uid, items): return await server.plan_application(items)
runner.plan = fake_plan

db.init()
uid = db.create_user("a@b.co", "x"); db.save_google_token(uid, "tok")
db.save_profile(uid, {"name": "Test Student", "university": "UCL", "degree": "CS", "graduation_year": 2028, "autopilot": True})
def sql(q, *a):
    with db.conn() as c:  # works on SQLite and on Postgres
        c.execute(q, a)
def opp(company, title, field, days, **extra):
    d = {"company": company, "title": title, "type": "spring week", "field": field, "deadline": iso(at(days)) if days else None, "url": f"https://x/{company}", "source": "web", **extra}
    ids = db.upsert_opportunities(uid, [d]); return db.get_opportunities(uid, ids)[0]
def tick(**kw): return asyncio.run(autopilot.tick(uid, **kw))
def planned(app_id, *kinds): return sorted((b for b in db.get_applications(uid, app_id)[0]["blocks"] if b["status"] == "planned" and (not kinds or b["kind"] in kinds)), key=lambda b: b["start_at"])
def log_kinds(): return [l["kind"] for l in db.get_log(uid, 100)]

# ---- fake calendar_api.list_events: what the planner reads, taken from the same fake calendar the tools use
def fake_list(user_id, start, end):
    out = []
    for e in cal.ev.values():
        props = (e.get("extendedProperties") or {}).get("private") or {}
        out.append({"id": e["id"], "title": e["summary"], "start": e["start"]["dateTime"], "end": e["end"]["dateTime"], "all_day": False, "opportune": props.get("opportune") == "1"})
    return out
calendar_api.list_events = fake_list

# ---- a scripted Claude: each turn is a list of ("tool", name, input) or ("text", str)
class FakeClaude:
    def __init__(s): s.turns = []; s.seen = []; s.n = 0
    def script(s, *turns): s.turns = list(turns); s.seen = []
    @property
    def messages(s): return s
    async def create(s, **kw):
        s.seen.append(list(kw["messages"]))
        if not s.turns: return SimpleNamespace(content=[], stop_reason="end_turn")
        blocks = []
        for b in s.turns.pop(0):
            s.n += 1
            blocks.append(SimpleNamespace(type="tool_use", id=f"t{s.n}", name=b[1], input=b[2]) if b[0] == "tool" else SimpleNamespace(type="text", text=b[1]))
        return SimpleNamespace(content=blocks, stop_reason="tool_use")
    def results(s):  # every tool result the planner was shown on its last turn
        out = []
        for m in s.seen[-1]:
            if m["role"] == "user" and isinstance(m["content"], list):
                out += [json.loads(c["content"]) for c in m["content"] if c.get("type") == "tool_result"]
        return out
fake = FakeClaude(); planner._client = fake
tool = lambda name, **kw: ("tool", name, kw)
def run(force=False): return asyncio.run(planner.run(uid, force=force))
logs = lambda kind: [l for l in db.get_log(uid, 200) if l["kind"] == kind]
def reason_of(l): return json.loads(l["data"]).get("reason")
def age(block, hours):
    end = now - timedelta(hours=hours); cal.ev.pop(block["event_id"], None)
    sql("UPDATE blocks SET start_at = ?, end_at = ? WHERE id = ?", iso(end - timedelta(minutes=45)), iso(end), block["id"])

rows = [opp("Barclays", "Barclays Spring Week", "banking", 20), opp("Optiver", "Optiver Internship", "trading", 25)]
results, booked, apps = asyncio.run(autopilot.plan_opportunities(uid, rows))
barc, opt = apps[0]["id"], apps[1]["id"]
assert len(booked) == 2

# ---- 1. the model reads the situation and chooses to repair a clash; its reason is saved with what it did
victim = planned(barc, "practice")[0]; ev = cal.ev[victim["event_id"]]
cal.add("Econ exam", datetime.fromisoformat(ev["start"]["dateTime"]), datetime.fromisoformat(ev["end"]["dateTime"]) + timedelta(minutes=30))
fake.script([tool("repair_clashes", reason="A new exam clashes with your Barclays practice, so I moved it.")],
            [tool("finish", assessment="Your plan is on track. One block moved for an exam.", concerns=["Barclays deadline is in 20 days"])])
out = run(); print("1.", out)
assert out["ran"] and out["did"].get("moved", 0) >= 1
l = logs("clash")[0]; assert "Econ exam" in l["message"] and reason_of(l).startswith("A new exam clashes"), l
st = db.get_planner_state(uid); assert st["assessment"].startswith("Your plan is on track") and st["concerns"] == ["Barclays deadline is in 20 days"] and st["mode"] == "planner"
snap_seen = fake.seen[0][0]["content"]; assert "Econ exam" in snap_seen and "Barclays" in snap_seen and "quiet_hours_now" in snap_seen
assert victim["id"] not in [b["id"] for b in planned(barc, "practice")], "the old block left the plan"

# ---- 2. nothing changed -> no model call at all; something changed -> a pass
calls = len(fake.seen)
assert run() == {"skipped": "nothing changed"} and len(fake.seen) == calls, "no model call when nothing changed"
cal.add("Society dinner", at(3, 19), at(3, 21)); fake.script([tool("finish", assessment="Dinner is fine.")])
assert run().get("ran") and len(fake.seen) == 1; print("2. skipped when unchanged, ran when an event appeared")

# ---- 3. guardrail: an interview cannot be moved
sql("INSERT INTO blocks(application_id, user_id, kind, title, start_at, end_at, status) VALUES (?, ?, 'interview', 'Interview: Barclays', ?, ?, 'planned')", barc, uid, iso(at(9, 10)), iso(at(9, 11)))
iv = [b for b in db.blocks_with_app(uid, ("planned",)) if b["kind"] == "interview"][0]
fake.script([tool("move_block", block_id=iv["id"], reason="try")], [tool("finish", assessment="ok")]); run(force=True)
r = fake.results()[0]; print("3.", r); assert "cannot be moved" in r["refused"]

# ---- 4. a session is moved at most twice a day (no thrashing), even though each move creates a new block; the model is told why
for n in range(2):
    bid = planned(opt, "practice")[0]["id"]
    fake.script([tool("move_block", block_id=bid, reason=f"Making room, move {n}.")], [tool("finish", assessment="ok")]); run(force=True)
    assert fake.results()[0].get("moved"), fake.results()
bid = planned(opt, "practice")[0]["id"]
fake.script([tool("move_block", block_id=bid, reason="again")], [tool("finish", assessment="ok")]); run(force=True)
r = fake.results()[0]; print("4. third move today ->", r); assert "already moved" in r["refused"]
assert len(logs("move")) == 2 and reason_of(logs("move")[0]) == "Making room, move 1."

# ---- 5. no nudges in quiet hours or inside the cooldown; the planner writes the message
old = planned(barc, "practice")[0]; age(old, 2)
due = db.blocks_with_app(uid, ("due",))[0]
real_quiet = planner.Ctx._quiet
planner.Ctx._quiet = lambda self: True
fake.script([tool("nudge", block_id=due["id"], message="hi", reason="r")], [tool("finish", assessment="ok")]); run(force=True)
assert "quiet hours" in fake.results()[0]["refused"]; print("5. quiet hours refused")
planner.Ctx._quiet = lambda self: False
fake.script([tool("nudge", block_id=due["id"], message="You finished your Barclays practice a couple of hours ago. Did you get it done?", reason="It ended two hours ago.")],
            [tool("nudge", block_id=due["id"], message="again", reason="r")], [tool("finish", assessment="ok")]); run(force=True)
n = logs("nudge"); assert len(n) == 1 and n[0]["message"].startswith("You finished your Barclays") and reason_of(n[0]) == "It ended two hours ago.", n
assert "nudged that block" in fake.results()[1]["refused"]; print("5. cooldown refused")
planner.Ctx._quiet = real_quiet

# ---- 6. start_application: strong + open is allowed; a partial match is refused
ids = db.upsert_opportunities(uid, [
    {"company": "Alpha", "title": "Alpha Internship", "type": "internship", "field": "software", "deadline": iso(at(15)), "url": "https://x/a", "match": "strong", "open_status": "open", "source": "web"},
    {"company": "Beta", "title": "Beta Internship", "type": "internship", "field": "software", "deadline": iso(at(15)), "url": "https://x/b", "match": "partial", "open_status": "open", "source": "web"}])
alpha, beta = ids
fake.script([tool("start_application", opportunity_id=beta, reason="r")], [tool("start_application", opportunity_id=alpha, reason="Strong match, open, and the deadline is in 15 days.")], [tool("finish", assessment="ok")])
run(force=True)
status_of = lambda i: [x for x in db.get_opportunities(uid) if x["id"] == i][0]["status"]
assert status_of(alpha) == "approved" and status_of(beta) == "pending"
s = logs("start"); assert s and "Alpha" in s[0]["message"] and reason_of(s[0]).startswith("Strong match"); print("6.", s[0]["message"])
assert any(a["company"] == "Alpha" and [b for b in a["blocks"] if b["kind"] == "apply"] for a in db.get_applications(uid))

# ---- 7. it asks when unsure, and reads the answer next time
fake.script([tool("ask_student", question="Do you still want to apply to Beta?", options=["Yes", "No, drop it"], reason="It is only a partial match.")], [tool("finish", assessment="ok")]); run(force=True)
q = [x for x in db.get_open_questions(uid) if x["kind"] == "ask"]; assert len(q) == 1 and json.loads(q[0]["data"])["options"] == ["Yes", "No, drop it"]
assert db.answer_log(uid, q[0]["id"], "done", "No, drop it")
fake.script([tool("finish", assessment="ok")]); run(force=True)
assert "No, drop it" in fake.seen[0][0]["content"] and "Do you still want to apply to Beta?" in fake.seen[0][0]["content"]; print("7. asked, answered, remembered")
for _ in range(2): db.log_action(uid, "ask", "q", status="open", data={"options": ["a", "b"]})
fake.script([tool("ask_student", question="one more?", options=["a", "b"], reason="r")], [tool("finish", assessment="ok")]); run(force=True)
assert "open questions" in fake.results()[0]["refused"]; sql("UPDATE agent_log SET status = 'done' WHERE kind = 'ask'")

# ---- 8. at most MAX_ACTIONS changes per pass
planner.MAX_ACTIONS = 1
fake.script([tool("ask_student", question="A?", options=["a", "b"], reason="r"), tool("ask_student", question="B?", options=["a", "b"], reason="r")], [tool("finish", assessment="ok")]); run(force=True)
assert "already made" in fake.results()[1]["refused"], fake.results(); print("8. action limit")
planner.MAX_ACTIONS = 6; sql("UPDATE agent_log SET status = 'done' WHERE kind = 'ask'")

# ---- 9. a model that never calls finish still leaves an assessment; one that errors falls back to the fixed steps
fake.script([("text", "Everything looks fine to me.")]); run(force=True)
assert db.get_planner_state(uid)["assessment"] == "Everything looks fine to me."; print("9. text-only ending")
async def boom(**kw): raise RuntimeError("API down")
fake.create = boom
old2 = planned(opt, "practice")[0]; age(old2, 30)  # unanswered for 30 hours: the safety net rebooks it
out = asyncio.run(autopilot.tick(uid, force=True)); print("9. fallback ->", out)
assert "planner_failed" in out and out.get("rebooked") == 1 and db.get_planner_state(uid)["mode"] == "rules"
del fake.create

# ---- 10. a normal tick: the planner decides, and the safety net does not double up
fake.script([tool("finish", assessment="All good.")])
out = asyncio.run(autopilot.tick(uid, force=True)); print("10.", out); assert out.get("planner") == 1 and "planner_failed" not in out
lines = {s["key"]: s for s in autopilot.status(uid)}; assert lines["planner"]["on"] and "Looked at" in lines["planner"]["text"]

# ---- 11. new programmes: the Planner Agent suggests the good ones, passes on the rest with a reason, and the student sees both as pop-ups
sql("UPDATE agent_log SET status = 'done' WHERE kind = 'opportunity'")
good = opp("Jane Street", "Jane Street Quant Spring Week", "quantitative trading", 12, match="strong", open_status="open", location="London", country="United Kingdom")
far = opp("Sheffield Steel", "Sheffield Engineering Insight", "engineering", 15, match="partial", open_status="open", location="Sheffield", country="United Kingdom")
snap, _ = planner.build_snapshot(uid, now, [])
assert {p["opportunity_id"] for p in snap["programmes_to_review"]} >= {good["id"], far["id"]}
fake.script([tool("review_programme", opportunity_id=good["id"], verdict="recommend", reason="It is a quant trading spring week, the field you picked first, and it closes in 12 days."),
             tool("review_programme", opportunity_id=far["id"], verdict="pass", reason="It is only in Sheffield and you are based in London."),
             tool("review_programme", opportunity_id=far["id"], verdict="pass", reason="Telling them twice should not work."),
             tool("review_programme", opportunity_id=good["id"], verdict="recommend", reason="short")],
            [tool("finish", assessment="ok")]); run(force=True)
res = fake.results(); print("11.", res)
assert res[0].get("shown_to_student") == "recommend" and res[1].get("shown_to_student") == "pass" and "already been told" in res[2]["refused"] and "already been told" in res[3]["refused"] or "real reason" in res[3]["refused"]
qs = {json.loads(q["data"])["opportunity_id"]: q for q in db.get_open_questions(uid) if q["kind"] == "opportunity"}
assert json.loads(qs[good["id"]]["data"])["verdict"] == "recommend" and "quant trading" in json.loads(qs[good["id"]]["data"])["reason"]
assert json.loads(qs[far["id"]]["data"])["verdict"] == "pass" and "Sheffield" in json.loads(qs[far["id"]]["data"])["reason"]
assert qs[far["id"]]["message"].startswith("I would skip")
snap, _ = planner.build_snapshot(uid, now, [])
assert not {p["opportunity_id"] for p in snap["programmes_to_review"]} & {good["id"], far["id"]}, "reviewed ones are not shown to the planner again"
fake.script([tool("review_programme", opportunity_id=good["id"], verdict="maybe", reason="a perfectly fine reason here")], [tool("finish", assessment="ok")]); run(force=True)
assert "recommend or pass" in fake.results()[0]["refused"]

# ---- 12. the Planner Agent asks the Researcher on its own: only when due, always after the student's own search; announces nothing itself
calls = []
async def fake_discover(user_id, profile, summary, force=False, auto_plan=True, announce=True):
    calls.append((force, auto_plan, announce)); db.log_action(user_id, "discover", "Searched for new programmes and found 1 new.")
autopilot._discover = fake_discover
fake.script([tool("finish", assessment="ok")]); asyncio.run(planner.run(uid, force=True, research_now=True))
assert calls[-1] == (True, False, False), calls
assert json.loads(logs("discover")[0]["data"])["reason"].startswith("The Planner Agent asked the Researcher")
fake.script([tool("finish", assessment="ok")]); asyncio.run(planner.run(uid))
assert calls[-1] == (False, False, False), "a normal pass lets the Researcher decide whether it is due"

# ---- 13. activity: set while it works, cleared after the pass, shown by the pulse
autopilot.set_activity(uid, "Planner Agent is reviewing X for you…")
assert autopilot.pulse(uid)["activity"]["text"].startswith("Planner Agent is reviewing"); autopilot.clear_activity(uid)
assert autopilot.pulse(uid)["activity"] is None
fake.script([tool("review_programme", opportunity_id=good["id"], verdict="recommend", reason="Already told, so it is refused.")], [tool("finish", assessment="ok")])
asyncio.run(autopilot.tick(uid, force=True)); assert autopilot.pulse(uid)["activity"] is None, "cleared when the pass ends"

# ---- 14. safety net: a programme the planner never got to is announced the plain way after half an hour
late = opp("Late Co", "Late Co Internship", "banking", 18, match="strong", open_status="open", location="London", country="United Kingdom")
assert autopilot._announce_stale(uid) == 0
sql("UPDATE opportunities SET created_at = datetime('now', '-2 hours') WHERE id = ?", late["id"])
assert autopilot._announce_stale(uid) == 1 and db.log_exists(uid, "opportunity", f'"opportunity_id": {late["id"]},')
print("11-14 ok")
print("ALL PLANNER CHECKS PASSED")
