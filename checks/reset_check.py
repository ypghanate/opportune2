import os; os.environ.setdefault("PULSE_CACHE_S", "0")
"""Forgot password and pausing the agent, over HTTP with a throwaway database. No email is really sent."""
import asyncio, os, sys, tempfile
tmp = tempfile.mkdtemp()
os.environ.update(TAVILY_API_KEY="x", ANTHROPIC_API_KEY="x", JWT_SECRET="j" * 32, TOKEN_ENC_KEY="Zm9vYmFyZm9vYmFyZm9vYmFyZm9vYmFyZm9vYmFyMTI=", DATA_DIR=tmp, FRONTEND_URL="https://app.test")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend"))
import db, mailer
from fastapi.testclient import TestClient
import main

sent = []
async def fake_send(to, subject, text, body_html): sent.append((to, text)); return True
mailer.send = fake_send
c = TestClient(main.app)
body = {"email": "a@b.co", "password": "longenough1", "name": "Ada Lovelace", "university": "University of Oxford", "degree": "Computer Science"}
r = c.post("/api/auth/register", json=body)
assert r.status_code == 200, r.text
token = r.json()["access_token"]

# a link is sent, and the answer is the same for an address with no account
r1 = c.post("/api/auth/forgot", json={"email": "A@B.co"}); r2 = c.post("/api/auth/forgot", json={"email": "nobody@x.co"})
assert r1.status_code == r2.status_code == 200 and r1.json() == r2.json(), "same answer either way"
import time; time.sleep(0.3)
assert len(sent) == 1 and sent[0][0] == "a@b.co", sent
link = [w for w in sent[0][1].split() if "#/reset?token=" in w][0]
assert link.startswith("https://app.test/#/reset?token=")
tok = link.split("token=")[1]
with db.conn() as _c:
    rows = [str(dict(r)) for r in _c.execute("SELECT * FROM password_resets").fetchall()]
assert rows and not any(tok in r for r in rows), "only a hash is stored"

# too many requests are not all emailed
for _ in range(5): c.post("/api/auth/forgot", json={"email": "a@b.co"})
time.sleep(0.3); assert len(sent) == 3, len(sent)

# bad, short and good resets
assert c.post("/api/auth/reset", json={"token": "x" * 30, "password": "newpassword1"}).status_code == 400
assert c.post("/api/auth/reset", json={"token": tok, "password": "short"}).status_code == 422
assert c.post("/api/auth/reset", json={"token": tok, "password": "newpassword1"}).status_code == 200
assert c.post("/api/auth/reset", json={"token": tok, "password": "another-pass1"}).status_code == 400, "the link works once"
assert c.post("/api/auth/login", json={"email": "a@b.co", "password": "longenough1"}).status_code == 401, "old password stops working"
assert c.post("/api/auth/login", json={"email": "a@b.co", "password": "newpassword1"}).status_code == 200
other = [w for w in sent[1][1].split() if "token=" in w][0].split("token=")[1]
assert c.post("/api/auth/reset", json={"token": other, "password": "third-pass-1"}).status_code == 400, "other open links are cancelled"

# an expired link
user = db.get_user_by_email("a@b.co")
from datetime import datetime, timedelta, timezone
past = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
db.create_reset(user["id"], main._hash_token("e" * 40), past, past)
assert c.post("/api/auth/reset", json={"token": "e" * 40, "password": "newpassword2"}).status_code == 400

# pause and resume the agent
h = {"Authorization": f"Bearer {token}"}
assert c.get("/api/agent/pulse", headers=h).json()["enabled"] is True
assert c.post("/api/agent/enabled", json={"enabled": False}, headers=h).json() == {"enabled": False}
assert c.get("/api/agent/pulse", headers=h).json()["enabled"] is False
profile, _ = db.get_profile(user["id"]); assert profile["autopilot"] is False and profile["name"] == "Ada Lovelace", "the rest of the profile is kept"
assert c.post("/api/agent/enabled", json={"enabled": True}, headers=h).json() == {"enabled": True}
print("RESET AND PAUSE CHECKS PASSED")
