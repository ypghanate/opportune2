import config  # noqa: F401  (loads .env first)

import asyncio
import time
import os
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote_plus, urlparse
from email.utils import parseaddr

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator
import json
import hashlib
import secrets
from typing import Literal

_bg: set = set()  # keeps follow-up tasks alive until they finish

import autopilot
import billing
import capacity
import mailer
import planner
import calendar_api
import db
import google_oauth
import rules
import uk_data
import progress
import runner
import security
from security import current_user

CATEGORIES = ["internship", "spring_week", "degree_apprenticeship"]
MAX_CV_BYTES = 8 * 1024 * 1024  # the frontend says 8 MB


def _warm_up():
    """The search and calendar code (the model client, Google's libraries, the CV readers) takes 20 seconds or more to load on
    the small free server. Loading it once at start-up, in the background, keeps that wait away from the first search or
    stage change after a restart."""
    t0 = time.time()
    try:
        if getattr(db, "PG", False):  # how far away the database is: every page makes several queries, so this adds up
            pool = db._get_pool()
            times = []
            for _ in range(3):
                t1 = time.time()
                with pool.connection() as conn:
                    conn.execute("SELECT 1")
                times.append((time.time() - t1) * 1000)
            runner.log.info("[db] round trip to the database: %s ms (first, then two more)", ", ".join(f"{t:.0f}" for t in times))
    except Exception as e:
        runner.log.warning("[db] latency check failed: %s", e)
    t0 = time.time()
    try:
        import server  # noqa: F401
        from google.auth.credentials import AnonymousCredentials
        from googleapiclient.discovery import build
        build("calendar", "v3", credentials=AnonymousCredentials(), cache_discovery=False)  # builds Google's client once, offline
        runner.log.info("[warm] tool code loaded in %.1fs", time.time() - t0)
    except Exception as e:  # not needed to run: the first real call just loads it then
        runner.log.warning("[warm] skipped: %s", e)


@asynccontextmanager
async def _nothing():
    yield


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init()
    loop = asyncio.create_task(autopilot.run_forever())  # the agent working in the background
    warm = asyncio.create_task(asyncio.to_thread(_warm_up))  # load the heavy tool code now, not on someone's first click
    yield
    loop.cancel()
    warm.cancel()


app = FastAPI(title="Springly", lifespan=lifespan)


def _bad(e: BaseException, text: str) -> HTTPException:
    """502 with a reason, unless Claude or Tavily refused us (keys, credit, limits): then everyone just sees the demand message."""
    return HTTPException(503, capacity.MESSAGE) if capacity.is_capacity(e) else HTTPException(502, text)


@app.exception_handler(Exception)
async def _unhandled(request: Request, exc: Exception):
    from fastapi.responses import JSONResponse
    if capacity.is_capacity(exc):
        capacity.note(exc)
        return JSONResponse({"detail": capacity.MESSAGE}, status_code=503)
    runner.log.exception("Unhandled error")
    return JSONResponse({"detail": "Something went wrong. Try again."}, status_code=500)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in config.CORS_ORIGINS.split(",") if o.strip()],
    allow_methods=["*"],
    allow_headers=["Authorization", "Content-Type"],
    max_age=86400,  # the browser remembers the permission check instead of repeating it before every request
)
@app.middleware("http")
async def _slow_requests(request, call_next):
    """Names any request that takes over 2 seconds, so a slow page can be traced to a route (and the log says how long)."""
    started = time.time()
    response = await call_next(request)
    took = time.time() - started
    if took > 2 and request.method != "OPTIONS":
        runner.log.warning("[slow] %s %s took %.1fs (status %s)", request.method, request.url.path, took, response.status_code)
    return response


app.add_middleware(GZipMiddleware, minimum_size=800)  # the lists of opportunities, applications and companies shrink a lot


# ---------------------------------------------------------------- auth
class _Checked(BaseModel):
    """name / university / degree rules, shared by sign-up and the profile form."""

    @field_validator("name", check_fields=False)
    @classmethod
    def _name(cls, v):
        return rules.full_name(v)

    @field_validator("university", check_fields=False)
    @classmethod
    def _uni(cls, v):
        return rules.university(v)

    @field_validator("degree", check_fields=False)
    @classmethod
    def _degree(cls, v):
        return rules.degree(v)


class RegisterIn(_Checked):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=200)
    password: str = Field(min_length=10, max_length=72)
    name: str
    university: str
    degree: str


class LoginIn(BaseModel):
    email: str = Field(max_length=200)
    password: str = Field(min_length=1, max_length=72)


@app.get("/api/health")
def health():
    """Tiny and instant: for the page's wake-up call and for an uptime monitor that keeps the free server from sleeping."""
    return {"ok": True}


@app.get("/api/meta")
def meta():
    """The dropdown lists, so the frontend and the API always agree."""
    return {"universities": uk_data.UNIVERSITIES, "degrees": uk_data.DEGREES, "companies": uk_data.COMPANIES}


@app.post("/api/auth/register")
def register(body: RegisterIn):
    email = body.email.strip().lower()
    if db.get_user_by_email(email):
        raise HTTPException(409, "An account with this email already exists")
    user_id = db.create_user(email, security.hash_password(body.password))
    db.save_profile(user_id, {"name": body.name, "university": body.university, "degree": body.degree})
    return {"access_token": security.make_session(user_id), "token_type": "bearer"}


@app.post("/api/auth/login")
def login(body: LoginIn):
    user = db.get_user_by_email(body.email.strip().lower())
    if not user or not security.check_password(body.password, user["password_hash"]):
        raise HTTPException(401, "Wrong email or password")
    if security.needs_rehash(user["password_hash"]):  # an older, slower hash: store it again at the quicker setting so the next login is fast
        try:
            db.set_password_hash(user["id"], security.hash_password(body.password))
        except Exception:
            pass
    return {"access_token": security.make_session(user["id"]), "token_type": "bearer"}


RESET_MINUTES = 60
RESET_PER_HOUR = 3  # at most this many reset emails per account per hour


class ForgotIn(BaseModel):
    email: str = Field(max_length=200)


class ResetIn(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    password: str = Field(min_length=10, max_length=72)


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@app.post("/api/auth/forgot")
async def forgot_password(body: ForgotIn):
    """Emails a reset link. The answer is the same whether or not the address has an account, so this cannot be used to find out who has one."""
    email = body.email.strip().lower()
    user = await asyncio.to_thread(db.get_user_by_email, email) if "@" in email else None
    if user:
        now = datetime.now(timezone.utc)
        recent = await asyncio.to_thread(db.resets_since, user["id"], (now - timedelta(hours=1)).isoformat())
        if recent < RESET_PER_HOUR:
            token = secrets.token_urlsafe(32)
            await asyncio.to_thread(db.create_reset, user["id"], _hash_token(token), (now + timedelta(minutes=RESET_MINUTES)).isoformat(), now.isoformat())
            _bg.add(t := asyncio.create_task(mailer.send_reset(email, token)))  # sent in the background, so the reply takes the same time either way
            t.add_done_callback(_bg.discard)
    return {"ok": True, "message": "If that email has an account, a reset link is on its way. It expires in 1 hour."}


@app.post("/api/auth/reset")
async def reset_password(body: ResetIn):
    row = await asyncio.to_thread(db.get_reset, _hash_token(body.token))
    expired = not row or datetime.fromisoformat(row["expires_at"]) < datetime.now(timezone.utc)
    if expired:
        raise HTTPException(400, "This reset link is invalid or has expired. Ask for a new one.")
    await asyncio.to_thread(db.set_password_hash, row["user_id"], security.hash_password(body.password))
    await asyncio.to_thread(db.clear_resets, row["user_id"])  # the link works once, and any other open links stop working
    return {"ok": True}


# ---------------------------------------------------------------- profile
class ProfileIn(_Checked):
    name: str
    university: str
    degree: str
    year: str = Field(default="", max_length=30)
    graduation_year: int = Field(ge=2020, le=2040)
    location: str = Field(default="", max_length=100)
    gender: Literal["", "Female", "Male", "Non-binary", "Prefer not to say"] = ""  # only used to hide schemes you can't apply to
    interests: list[str] = Field(default=[], max_length=20)
    autopilot: bool = True  # lets the agent move, rebook and book things on its own


@app.api_route("/health", methods=["GET", "HEAD"])
def health():
    """For an uptime pinger: keeps the free server awake, and one tiny query keeps the free database awake too."""
    try:
        db.ping()
    except Exception:
        pass
    return {"ok": True}


@app.get("/api/profile")
def get_profile(user=Depends(current_user)):
    page = db.get_profile_page(user["id"])
    path = page["cv_path"]
    if path and not Path(path).exists():  # the server's disk was wiped (a restart or redeploy): db.get_profile puts the CV back from the database
        db.get_profile(user["id"])
    has_cv = bool(path and Path(path).exists())
    return {
        **page["profile"],
        "email": user["email"],
        "cv_name": page["cv_name"] if has_cv else None,
        "storage": "postgres" if db.PG else "sqlite",  # sqlite on a hosted server means the data is erased on every restart
        "google_connected": page["google"],
    }


@app.put("/api/profile")
def save_profile(body: ProfileIn, user=Depends(current_user)):
    data = body.model_dump()
    data["interests"] = [i.strip()[:60] for i in data["interests"] if i.strip()]
    db.save_profile(user["id"], data)
    return {"ok": True}


@app.post("/api/profile/cv")
async def upload_cv(file: UploadFile = File(...), user=Depends(current_user)):
    name = (file.filename or "").lower()
    ext = ".pdf" if name.endswith(".pdf") else ".docx" if name.endswith(".docx") else None
    if not ext:
        raise HTTPException(400, "Upload a PDF or Word (.docx) file")
    data = await file.read(MAX_CV_BYTES + 1)
    if len(data) > MAX_CV_BYTES:
        raise HTTPException(413, "The CV must be under 8 MB")
    if not (data.startswith(b"%PDF") if ext == ".pdf" else data.startswith(b"PK")):
        raise HTTPException(400, "That file does not look like a real PDF or Word document")

    folder = config.CV_ROOT / str(user["id"])
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("cv.*"):
        old.unlink()
    path = folder / f"cv{ext}"
    path.write_bytes(data)
    original = Path(file.filename).name[:120]
    db.set_cv(user["id"], str(path), original, data)
    return {"ok": True, "filename": original}


# ---------------------------------------------------------------- google
@app.get("/api/google/connect")
def google_connect(user=Depends(current_user)):
    return {"url": google_oauth.start(user["id"])}


@app.get("/api/google/callback")
def google_callback(request: Request):
    # Google redirects the browser here, so there is no Authorization header: the state value identifies the user.
    params = request.query_params
    back = f"{config.FRONTEND_URL}/#/profile"
    if params.get("error"):
        return RedirectResponse(f"{back}?google=error&reason=Google+sign-in+was+cancelled")
    try:
        google_oauth.finish(params.get("state", ""), params.get("code", ""))
    except Exception as e:
        return RedirectResponse(f"{back}?google=error&reason={quote_plus(str(e))}")
    return RedirectResponse(f"{back}?google=connected")


@app.delete("/api/google")
def google_disconnect(user=Depends(current_user)):
    google_oauth.disconnect(user["id"])
    return {"ok": True}


# ---------------------------------------------------------------- opportunities
CATEGORY_OF = {"spring week": "spring_week", "degree apprenticeship": "degree_apprenticeship", "hackathons": "hackathon", "other_competitions": "other"}


def view(row: dict) -> dict:
    """Turns a stored agent item into the shape the Springly UI shows."""
    d = json.loads(row["data"])
    kind = d.get("type") or "other"
    url = d.get("url") or d.get("link")
    if d.get("source") == "gmail":
        sender = parseaddr(d.get("sender") or "")
        company = sender[0] or (sender[1].split("@")[-1] if "@" in sender[1] else "")
        description = d.get("snippet") or d.get("subject") or ""
        location = ""
    else:
        company = d.get("company") or (urlparse(url or "").hostname or "").removeprefix("www.")
        start = (d.get("date") or "")[:10]
        opens = (d.get("opens_on") or "")[:10]
        description = " ".join(x for x in (
            f"Applications open {opens}." if d.get("watch") and opens else "",
            f"Starts {start}." if start else "",
            d.get("note") or "",
            "No closing date found, so this is a rough reminder date." if d.get("deadline_assumed") else "",
            d.get("why") or "",
        ) if x)
        location = "Online" if d.get("online") else d.get("location") or ""
    return {
        "id": row["id"],
        "title": d.get("title"),
        "company": company,
        "category": CATEGORY_OF.get(kind, kind),
        "location": location,
        "description": description,
        "url": url,
        "deadline": d.get("deadline"),
        "status": row["status"],
    }


class SearchIn(BaseModel):
    query: str = Field(default="", max_length=500)
    categories: list[str] = Field(default=["internship", "spring_week"])


@app.post("/api/opportunities/search")
async def search(body: SearchIn, user=Depends(current_user)):
    profile, cv_path = db.get_profile(user["id"])
    labels = {"name": "name", "university": "university", "degree": "degree", "graduation_year": "graduation year"}
    gaps = [v for k, v in labels.items() if not profile.get(k)]
    if gaps:
        raise HTTPException(400, "Complete your profile first. Missing: " + ", ".join(gaps))
    if not cv_path or not Path(cv_path).exists():
        raise HTTPException(400, "Upload your CV on the Profile page first")
    if not db.get_google_token(user["id"]):
        raise HTTPException(400, "Connect your Google account on the Profile page first")
    cats = [c for c in body.categories if c in CATEGORIES]
    if not cats:
        raise HTTPException(422, "Pick at least one type of opportunity")
    missing = [k for k in ("ANTHROPIC_API_KEY", "TAVILY_API_KEY") if not os.environ.get(k)]
    if missing:
        raise HTTPException(503, f"The server is missing {' and '.join(missing)} in backend/.env")
    if runner.active_run_for(user["id"]):
        raise HTTPException(409, "A search is already running. Wait for it to finish")

    if body.query.strip():
        db.log_action(user["id"], "search_prompt", body.query.strip()[:300])  # the background searches reuse it
    try:
        async with billing.spend(user["id"]):
            result = await runner.search(user["id"], profile, cv_path, body.query.strip(), cats)
    except RuntimeError as e:
        raise HTTPException(503 if str(e) == capacity.MESSAGE else 502, str(e))
    known = {r["key"] for r in db.get_opportunities(user["id"])}
    fresh = [it for it in result["items"] if db.item_key(it) not in known]
    ids = db.upsert_opportunities(user["id"], result["items"])  # refreshes details of old ones; their status is kept
    shown = {db.item_key(it) for it in fresh}
    rows = [r for r in db.get_opportunities(user["id"], ids) if r["key"] in shown]
    message = result["message"]
    repeats = len(result["items"]) - len(fresh)
    if repeats:
        message += f"\n\n{repeats} of what the agent found {'was' if repeats == 1 else 'were'} already in My opportunities, so not shown again."
    if autopilot.note_search(user["id"]) and autopilot.FOLLOW_UP_MIN > 0:  # only the first search of a session
        _bg.add(t := asyncio.create_task(autopilot.follow_up(user["id"])))  # looks again in a couple of minutes
        t.add_done_callback(_bg.discard)
    return {"items": [view(r) for r in rows], "message": message}


@app.get("/api/opportunities")
def list_opportunities(user=Depends(current_user)):
    return [view(r) for r in db.get_opportunities(user["id"])]


@app.delete("/api/opportunities")
def delete_all_opportunities(user=Depends(current_user)):
    """Clears My opportunities. Events already booked in Google Calendar are left alone."""
    return {"deleted": db.delete_opportunities(user["id"])}


@app.get("/api/progress/{kind}")
def live_progress(kind: str, user=Depends(current_user)):
    """What the search or the planner has done so far, for the page to show while it waits."""
    if kind not in ("search", "plan"):
        raise HTTPException(404, "Unknown progress")
    return progress.read(user["id"], kind)


@app.post("/api/opportunities/approve")
async def approve(ids: list[int], user=Depends(current_user)):
    """Approving an opportunity starts an application: its apply block and, until an online assessment arrives, practice sessions."""
    rows = [r for r in db.get_opportunities(user["id"], ids) if r["status"] == "pending"]
    if not rows:
        raise HTTPException(400, "Nothing to approve")
    if len(rows) > 25:
        raise HTTPException(400, "Approve at most 25 at a time")
    progress.clear(user["id"], "plan")
    try:
        async with billing.spend(user["id"]):
            results, booked, _ = await autopilot.plan_opportunities(user["id"], rows)
    except HTTPException:
        raise
    except Exception as e:
        runner.log.exception("Planning failed")
        raise _bad(e, f"Could not plan these in your calendar: {runner.describe(e)}")
    db.mark_approved(user["id"], booked)
    report = [f"{r['title']}: {r['status']}" + (f" ({r['reason']})" if r.get("status") in ("failed", "skipped") and r.get("reason") else "")
              for r in results]
    if not booked:
        raise HTTPException(422, "No free slot was found for these before their deadlines. " + " ".join(report))
    return {"ok": True, "booked": booked, "report": report}


# ---------------------------------------------------------------- applications
SHOT_TYPES = {b"\x89PNG": ".png", b"\xff\xd8\xff": ".jpg", b"RIFF": ".webp", b"GIF8": ".gif"}
MAX_SHOT_BYTES = 5 * 1024 * 1024


def _blocks_for_tool(app_row: dict) -> list[dict]:
    return [{"id": b["id"], "kind": b["kind"], "status": b["status"], "start": b["start_at"], "event_id": b["event_id"]}
            for b in app_row["blocks"]]


class CheckinIn(BaseModel):
    done: bool
    note: str = Field(default="", max_length=300)  # e.g. "numerical 9/12"


@app.get("/api/checkins")
def checkins(user=Depends(current_user)):
    """Blocks that have finished and are waiting for 'did you do it?'."""
    return db.get_checkins(user["id"])


@app.post("/api/blocks/{block_id}/checkin")
async def checkin(block_id: int, body: CheckinIn, user=Depends(current_user)):
    """Yes: the block is done. No: the agent books it again (an interview or assessment centre is only marked missed)."""
    b = db.get_block(user["id"], block_id)
    if not b:
        raise HTTPException(404, "That block is not waiting for an answer")
    note = body.note.strip() or None
    if body.done:
        db.finish_block(user["id"], block_id, "done", note)
        return {"status": "done", "message": "Marked as done."}

    due = next((x for x in db.blocks_with_app(user["id"], ("due",)) if x["id"] == block_id), None)
    if not due:
        raise HTTPException(404, "That block is not waiting for an answer")
    try:
        async with billing.spend(user["id"]):
            async with runner.tool_session(user["id"]) as call:
                res = (await call("rebook_missed_blocks", {"blocks": [due]}) or [{}])[0]
    except HTTPException:
        raise
    except Exception as e:
        runner.log.exception("Reschedule failed")
        raise _bad(e, f"Could not rebook it: {runner.describe(e)}")
    action = (res.get("actions") or [{}])[0]
    if action.get("action") == "failed":
        raise HTTPException(422, "No free slot was found before the deadline. It stays on your list, so try again after freeing some time.")
    if note:
        db.update_block(user["id"], block_id, note=note)
    saved = autopilot.save_rebooks(user["id"], [action], {block_id: due}, silent=False)[0]
    return {"status": "rescheduled" if action.get("action") == "rebooked" else "missed", "message": saved["message"]}


# ---------------------------------------------------------------- the agent's activity
@app.get("/api/agent/log")
def agent_log(user=Depends(current_user)):
    """What the agent did on its own, newest first."""
    return db.get_log(user["id"], 40)


@app.get("/api/agent/status")
def agent_status(user=Depends(current_user)):
    """What the agent is doing for the student right now, one line per behaviour."""
    return autopilot.status(user["id"])


class AgentSwitch(BaseModel):
    enabled: bool


@app.post("/api/agent/enabled")
async def agent_enabled(body: AgentSwitch, user=Depends(current_user)):
    """Pause or resume the agent's own actions (looking for programmes, rebooking, moving sessions). Running it by hand still works."""
    profile, _cv = await asyncio.to_thread(db.get_profile, user["id"])
    profile["autopilot"] = body.enabled
    await asyncio.to_thread(db.save_profile, user["id"], profile)
    return {"enabled": body.enabled}


@app.get("/api/agent/pulse")
def agent_pulse(user=Depends(current_user)):
    """Small and cheap: the 'agent is awake' bar polls this every 15 seconds. Several database reads, so the answer is kept for 10 seconds."""
    hit = _pulse_cache.get(user["id"])
    if hit and time.monotonic() - hit[0] < PULSE_CACHE_S:
        return hit[1]
    out = autopilot.pulse(user["id"])
    _pulse_cache[user["id"]] = (time.monotonic(), out)
    return out


PULSE_CACHE_S = float(os.environ.get("PULSE_CACHE_S", "10"))
_pulse_cache: dict[int, tuple[float, dict]] = {}


@app.get("/api/agent/questions")
def agent_questions(user=Depends(current_user)):
    """Things the agent is waiting for an answer on, e.g. 'Have you heard anything from Barclays?'."""
    out = []
    for q in db.get_open_questions(user["id"]):
        if q["kind"] == "opportunity":  # the student already dealt with it elsewhere, or the planner started it: close the question
            opp_id = json.loads(q["data"] or "{}").get("opportunity_id")
            rows = db.get_opportunities(user["id"], [opp_id]) if opp_id else []
            if not rows or rows[0]["status"] != "pending":
                db.answer_log(user["id"], q["id"], "done", "handled")
                continue
        out.append(q)
    return out


@app.post("/api/opportunities/{opp_id}/skip")
def skip_opportunity(opp_id: int, user=Depends(current_user)):
    """'Not for me': keeps it in My opportunities, marked skipped, and the agent stops asking about it."""
    rows = db.get_opportunities(user["id"], [opp_id])
    if not rows or rows[0]["status"] != "pending":
        raise HTTPException(404, "That opportunity is not waiting for approval.")
    db.update_opportunity(user["id"], opp_id, status="skipped")
    return {"ok": True}


class AnswerIn(BaseModel):
    answer: str = Field(default="", max_length=60)


@app.get("/api/agent/thinking")
def agent_thinking(user=Depends(current_user)):
    """How the planner currently sees the student's plan: its assessment and concerns, and whether it is running."""
    s = db.get_planner_state(user["id"])
    return {"assessment": s.get("assessment") or "", "concerns": s.get("concerns") or [], "at": s.get("ran_at"),
            "mode": s.get("mode") or ("planner" if planner.ENABLED else "rules")}


@app.post("/api/agent/log/{log_id}/answer")
def answer_question(log_id: int, body: AnswerIn | None = None, user=Depends(current_user)):
    if not db.answer_log(user["id"], log_id, "done", (body.answer.strip() if body else "") or None):
        raise HTTPException(404, "That question is not open")
    return {"ok": True}


_last_manual: dict[int, float] = {}


@app.post("/api/agent/run")
async def run_agent_now(user=Depends(current_user)):
    """Runs the autopilot once for the signed-in student, instead of waiting for the next pass."""
    import time
    if time.time() - _last_manual.get(user["id"], 0) < 60:
        raise HTTPException(429, "Wait a minute before running it again")
    _last_manual[user["id"]] = time.time()
    if not db.get_google_token(user["id"]):
        raise HTTPException(400, "Connect your Google account on the Profile page first")
    db.log_action(user["id"], "search_prompt", db.last_search_prompt(user["id"]) or "Find new spring weeks and internships for me.")  # running the agent counts as a search
    async with billing.spend(user["id"]):
        done = await autopilot.tick(user["id"], force=True)
    return {"done": done}


@app.get("/api/applications")
def list_applications(user=Depends(current_user)):
    return db.get_applications(user["id"])


SHOT_ONLY_STAGES = ("oa", "interview", "assessment_centre")  # the details come from a screenshot of the employer's email, never from typing


@app.post("/api/applications/{application_id}/stage")
async def change_stage(
    application_id: int,
    stage: str = Form(...),
    deadline: str = Form(default=""),
    start_time: str = Form(default=""),
    duration_minutes: int | None = Form(default=None),
    screenshot: UploadFile | None = File(default=None),
    user=Depends(current_user),
):
    """Moves one application to a new stage. A screenshot of the employer's email fills in the deadline or interview time."""
    t_start = time.time()
    found = await asyncio.to_thread(db.get_applications, user["id"], application_id)
    if not found:
        raise HTTPException(404, "Application not found")
    current = found[0]
    if stage not in db.STAGES:
        raise HTTPException(422, "Unknown stage")
    if duration_minutes is not None and not 5 <= duration_minutes <= 600:
        raise HTTPException(422, "Duration must be between 5 and 600 minutes")
    if not await asyncio.to_thread(db.get_google_token, user["id"]):
        raise HTTPException(400, "Connect your Google account on the Profile page first")

    if stage in SHOT_ONLY_STAGES and not (screenshot is not None and screenshot.filename):
        raise HTTPException(422, "Add a screenshot of the employer's email. I read the date and time from it.")
    if stage in SHOT_ONLY_STAGES:
        deadline = start_time = ""  # nothing is typed for these stages: the email is the only source
        duration_minutes = None

    shot_path = None
    if screenshot is not None and screenshot.filename:
        data = await screenshot.read(MAX_SHOT_BYTES + 1)
        if len(data) > MAX_SHOT_BYTES:
            raise HTTPException(413, "The screenshot must be under 5 MB")
        ext = next((e for magic, e in SHOT_TYPES.items() if data.startswith(magic)), None)
        if not ext or (ext == ".webp" and data[8:12] != b"WEBP"):
            raise HTTPException(400, "The screenshot must be a PNG, JPG, WEBP or GIF image")
        folder = config.SHOT_ROOT / str(user["id"])
        folder.mkdir(parents=True, exist_ok=True)
        shot_path = folder / f"{uuid.uuid4().hex}{ext}"
        shot_path.write_bytes(data)

    args = {
        "application": {"id": current["id"], "company": current["company"], "title": current["title"], "url": current["url"],
                        "colour_id": current["colour_id"], "field": current.get("field"), "stage": current.get("stage")},
        "new_stage": stage,
        "blocks": _blocks_for_tool(current),
    }
    if deadline.strip():
        args["deadline"] = deadline.strip()
    if start_time.strip():
        args["start_time"] = start_time.strip()
    if duration_minutes:
        args["duration_minutes"] = duration_minutes
    if shot_path:
        args["screenshot_path"] = str(shot_path)
    t_tools = time.time()
    counted = stage in ("applied", "oa", "interview", "assessment_centre")  # these book time (and may read a screenshot); the rest are free
    try:
        async with (billing.spend(user["id"]) if counted else _nothing()):
            try:
                result = await runner.change_stage(user["id"], args)
            except Exception as e:
                runner.log.exception("Stage change failed")
                raise _bad(e, f"Could not update the stage: {runner.describe(e)}")
            if result.get("error"):
                raise HTTPException(422, result["error"])  # a failed change is not counted
    finally:
        if shot_path:
            shot_path.unlink(missing_ok=True)  # the screenshot is only needed to read it

    t_save = time.time()
    facts = result.get("extracted") or {}

    def save():
        db.cancel_blocks(user["id"], result.get("cancelled") or [])
        db.add_blocks(user["id"], result.get("blocks") or [])
        db.set_stage(
            user["id"], application_id, stage,
            deadline=deadline.strip() or facts.get("deadline"), start=start_time.strip() or facts.get("start_time"),
            assumed=bool(result.get("deadline_assumed")), note=" ".join(result.get("notes") or []) or None,
        )

    await asyncio.to_thread(save)
    failed = [b for b in result.get("blocks") or [] if b.get("status") == "failed"]
    out = (await asyncio.to_thread(db.get_applications, user["id"], application_id))[0]
    out["warnings"] = [f"No free slot was found for '{b['title']}' before its deadline." for b in failed]
    runner.log.info("[stage] user %s %s: read %.1fs, calendar+model %.1fs, save %.1fs, total %.1fs", user["id"], stage,
                    t_tools - t_start, t_save - t_tools, time.time() - t_save, time.time() - t_start)
    return out


class ImportIn(BaseModel):
    """An application the student already had before using Springly."""
    company: str = Field(min_length=1, max_length=80)
    kind: Literal["spring week", "internship", "degree apprenticeship"]
    stage: Literal["to_apply", "applied", "oa", "interview", "assessment_centre", "offer", "rejected"]
    title: str = Field(default="", max_length=120)
    url: str = Field(default="", max_length=500)
    deadline: str = Field(default="", max_length=40)    # when applications close (needed for 'still to apply')
    applied_on: str = Field(default="", max_length=40)  # the day they applied
    when: str = Field(default="", max_length=40)        # the OA deadline, or the interview / assessment centre date and time
    duration_minutes: int | None = Field(default=None, ge=5, le=600)
    note: str = Field(default="", max_length=200)


@app.post("/api/applications/import")
async def import_application(body: ImportIn, user=Depends(current_user)):
    """Adds an application the student already has, at the stage it is at, and plans what comes next in their calendar.
    Nothing is searched. The planner looks after it from then on, like any other."""
    import server as tools
    uid = user["id"]
    company = " ".join(body.company.split())
    kind_word = {"spring week": "Spring Week", "degree apprenticeship": "Degree Apprenticeship"}.get(body.kind, "Internship")
    title = body.title.strip() or f"{company} {kind_word}"
    key = db.web_key(company, body.kind)
    if await asyncio.to_thread(db.application_exists, uid, key):
        raise HTTPException(409, f"You already have a {body.kind} application with {company}. Change its stage from the board instead.")
    books = body.stage not in ("offer", "rejected")
    if books and not await asyncio.to_thread(db.get_google_token, uid):
        raise HTTPException(400, "Connect your Google account on the Profile page first")

    def when_of(text: str, name: str, end_of_day: bool = False):
        if not text.strip():
            return None
        try:
            return tools._london(text.strip(), end_of_day=end_of_day)
        except Exception:
            raise HTTPException(422, f"'{text}' is not a valid {name}")

    closes = when_of(body.deadline, "closing date", True)
    when = when_of(body.when, "date")
    applied = when_of(body.applied_on, "date applied")
    now = datetime.now(timezone.utc)
    if body.stage == "to_apply":
        if closes is None:
            raise HTTPException(422, "Add the closing date, so I know when to plan the application for.")
        if closes <= now:
            raise HTTPException(422, "That closing date has already passed.")
    if body.stage == "oa" and when is None:
        raise HTTPException(422, "Add the online assessment deadline.")
    if body.stage in ("interview", "assessment_centre") and when is None:
        raise HTTPException(422, "Add the date and time, so it can go in your calendar.")

    item = {"title": title, "company": company, "type": body.kind, "field": "", "location": "", "source": "manual",
            "url": body.url.strip() or None, "deadline": closes.isoformat() if closes else None, "note": body.note.strip() or None}
    ids = await asyncio.to_thread(db.upsert_opportunities, uid, [item])
    await asyncio.to_thread(db.mark_approved, uid, ids)
    row = (await asyncio.to_thread(db.get_opportunities, uid, ids))[0]
    note_bits = ([f"Applied on {applied.astimezone(tools.LONDON):%d %b}."] if applied else []) + ([body.note.strip()] if body.note.strip() else [])
    warnings: list[str] = []
    app_id = None
    try:
        if body.stage == "to_apply":
            progress.clear(uid, "plan")
            async with billing.spend(uid):
                results, booked, apps = await autopilot.plan_opportunities(uid, [row])
            app_id = apps[0]["id"]
            warnings = [f"No free slot was found for '{b['title']}' before its deadline." for b in results if b.get("status") == "failed"]
            if note_bits:
                await asyncio.to_thread(db.set_stage, uid, app_id, "to_apply", deadline=None, start=None, assumed=False, note=" ".join(note_bits))
        else:
            apps = await asyncio.to_thread(db.create_applications, uid, [{"id": row["id"], "key": row["key"], "data": row["data"]}])
            app_id = apps[0]["id"]
            if books:
                args = {"application": {"id": app_id, "company": company, "title": title, "url": item["url"], "colour_id": apps[0]["colour_id"],
                                        "field": None, "stage": None},
                        "new_stage": body.stage, "blocks": [], "manual": True}
                if body.stage == "oa":
                    args["deadline"] = body.when.strip()
                if body.stage in ("interview", "assessment_centre"):
                    args["start_time"] = body.when.strip()
                if body.duration_minutes:
                    args["duration_minutes"] = body.duration_minutes
                async with billing.spend(uid):
                    result = await runner.change_stage(uid, args)
                    if result.get("error"):
                        raise HTTPException(422, result["error"])
                await asyncio.to_thread(db.add_blocks, uid, result.get("blocks") or [])
                warnings = [f"No free slot was found for '{b['title']}' before its deadline." for b in result.get("blocks") or [] if b.get("status") == "failed"]
                note_bits += result.get("notes") or []
                await asyncio.to_thread(db.set_stage, uid, app_id, body.stage,
                                        deadline=when.isoformat() if body.stage == "oa" and when else None,
                                        start=when.isoformat() if body.stage in ("interview", "assessment_centre") and when else None,
                                        assumed=bool(result.get("deadline_assumed")), note=" ".join(note_bits) or None)
            else:
                await asyncio.to_thread(db.set_stage, uid, app_id, body.stage, deadline=None, start=None, assumed=False, note=" ".join(note_bits) or None)
    except BaseException:
        await asyncio.to_thread(db.discard_application, uid, app_id, row["id"])  # nothing half-added is left behind
        raise
    out = (await asyncio.to_thread(db.get_applications, uid, app_id))[0]
    out["warnings"] = warnings
    return out


# ---------------------------------------------------------------- calendar
@app.get("/api/calendar")
async def calendar_events(start: str, end: str, user=Depends(current_user)):
    """The signed-in user's Google Calendar events between two ISO 8601 times (at most 62 days apart)."""
    def parse(v: str) -> datetime:
        d = datetime.fromisoformat(v.replace("Z", "+00:00"))
        return d.replace(tzinfo=timezone.utc) if d.tzinfo is None else d

    try:
        s, e = parse(start), parse(end)
    except ValueError:
        raise HTTPException(422, "start and end must be ISO 8601 dates")
    if not s < e or e - s > timedelta(days=62):
        raise HTTPException(422, "Ask for between 1 and 62 days at a time")
    if not db.get_google_token(user["id"]):
        raise HTTPException(400, "Connect your Google account on the Profile page first")

    loop = asyncio.get_running_loop()
    try:
        events = await loop.run_in_executor(None, calendar_api.list_events, user["id"], s, e)
    except PermissionError as err:
        raise HTTPException(400, str(err))
    except Exception as err:
        runner.log.exception("Calendar read failed")
        raise HTTPException(502, f"Could not read your Google Calendar: {runner.describe(err)}")
    return {"events": events}




# ---------------------------------------------------------------- plans and payment
@app.get("/api/billing")
async def my_plan(user=Depends(current_user)):
    return await asyncio.to_thread(billing.status, user["id"])


class CheckoutIn(BaseModel):
    plan: str


@app.post("/api/billing/checkout")
async def checkout(body: CheckoutIn, user=Depends(current_user)):
    """The Stripe page for Pro or Max. The browser is sent there; the plan only changes when Stripe's webhook arrives."""
    try:
        url = await asyncio.to_thread(billing.create_checkout, user, body.plan)
    except HTTPException:
        raise
    except Exception as e:
        runner.log.exception("Stripe checkout failed")
        raise HTTPException(502, f"Could not start the payment: {type(e).__name__}")
    return {"url": url}


@app.post("/api/stripe/webhook")
async def stripe_webhook(request: Request):
    """Stripe tells us a payment happened. The signature proves it really came from Stripe."""
    payload = await request.body()
    try:
        what = await asyncio.to_thread(billing.handle_event, payload, request.headers.get("stripe-signature", ""))
    except HTTPException:
        raise
    except Exception:
        runner.log.exception("Stripe webhook failed")
        raise HTTPException(500, "Could not apply the event")  # Stripe retries on an error
    runner.log.info("[stripe] %s", what)
    return {"ok": True}


# Serve the built frontend in production (cd frontend && npm run build)
DIST = Path(__file__).parent.parent / "frontend" / "dist"
if DIST.exists():
    app.mount("/", StaticFiles(directory=DIST, html=True), name="frontend")
