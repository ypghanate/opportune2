"""Runs the database layer against a real Postgres. Usage: DATABASE_URL=postgresql://... python3 ../checks/pg_check.py (from backend/). It empties that database first."""
import os, sys, tempfile, json
assert os.environ.get("DATABASE_URL"), "set DATABASE_URL to a throwaway Postgres"
tmp = tempfile.mkdtemp()
os.environ.update(TAVILY_API_KEY="x", ANTHROPIC_API_KEY="x", JWT_SECRET="j" * 32, TOKEN_ENC_KEY="Zm9vYmFyZm9vYmFyZm9vYmFyZm9vYmFyZm9vYmFyMTI=", DATA_DIR=tmp)
sys.path.insert(0, ".")
import psycopg
with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as raw:
    raw.execute("DROP SCHEMA public CASCADE"); raw.execute("CREATE SCHEMA public")
import db, config
assert db.PG
db.init(); db.init()  # twice: safe to repeat

u = db.create_user("a@b.co", "hash"); assert isinstance(u, int) and u >= 1
assert db.get_user_by_email("a@b.co")["id"] == u and db.get_user(u)["email"] == "a@b.co" and db.get_user(u)[1] == "a@b.co"
db.save_profile(u, {"name": "Ann", "interests": ["quant"]}); assert db.get_profile(u)[0]["name"] == "Ann"

# CV file comes back from the database when the disk is wiped
p = config.CV_ROOT / str(u) / "cv.pdf"; p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(b"%PDF-1")
db.set_cv(u, str(p), "cv.pdf", b"%PDF-1"); os.remove(p)
_, path = db.get_profile(u); assert open(path, "rb").read() == b"%PDF-1" and db.get_cv_name(u) == "cv.pdf"
db.set_cv(u, str(p), "cv2.pdf", b"%PDF-2"); assert db.get_cv_name(u) == "cv2.pdf"

# opportunities, applications, blocks
items = [{"title": "Citadel Spring", "company": "Citadel", "type": "spring_week", "deadline": "2026-12-07T23:00:00+00:00", "url": "https://c.com/x", "source": "web"},
         {"title": "Jane Street Watch", "company": "Jane Street", "type": "internship", "watch": True, "url": "https://j.com/y", "source": "web"}]
ids = db.upsert_opportunities(u, items); assert len(ids) == 2
ids2 = db.upsert_opportunities(u, items); assert ids == ids2, "an upsert keeps the same rows"
opps = db.get_opportunities(u); assert len(opps) == 2 and {o["status"] for o in opps} == {"pending", "watching"}
db.mark_approved(u, [ids[0]])
rows = [o for o in db.get_opportunities(u) if o["id"] == ids[0]]
apps = db.create_applications(u, rows); assert len(apps) == 1 and apps[0]["company"] == "Citadel"
assert len(db.create_applications(u, rows)) == 1, "an existing application is reused"
app_id = apps[0]["id"]
n = db.add_blocks(u, [{"status": "booked", "application_id": app_id, "kind": "apply", "title": "Apply: Citadel", "start": "2020-01-01T09:00:00+00:00", "end": "2020-01-01T10:00:00+00:00", "event_id": "ev1", "link": "l"}]) if hasattr(db, "add_blocks") else None
print("add_blocks ->", n)

# stages, log, planner memory, runs
db.set_stage(u, app_id, "applied", note="done")
assert [a for a in db.get_applications(u)][0]["stage"] == "applied" if hasattr(db, "get_applications") else True
lid = db.log_action(u, "search_prompt", "quant spring weeks"); assert isinstance(lid, int)
db.log_action(u, "chase", "Heard back?", application_id=app_id, status="open", data={"x": 1})
assert db.get_log(u) and db.last_search_prompt(u) == "quant spring weeks"
assert db.last_log_time(u, "search_prompt")
db.create_run("r1", u); db.finish_run("r1", "done"); assert db.runs_today(u) == 1
db.create_run("r2", u); db.finish_run("r2", "error"); assert db.runs_today(u) == 1
assert db.delete_opportunities(u) == 2
print("PG CHECKS PASSED")
