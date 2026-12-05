"""Plans, the daily allowance and Stripe's webhook, with Stripe's own signing code and a throwaway database."""
import asyncio, os, sys, json, tempfile, time
from datetime import datetime, timedelta, timezone
tmp = tempfile.mkdtemp()
os.environ.update(PAYMENTS_ENABLED="1", TAVILY_API_KEY="x", ANTHROPIC_API_KEY="x", JWT_SECRET="j" * 32, TOKEN_ENC_KEY="Zm9vYmFyZm9vYmFyZm9vYmFyZm9vYmFyZm9vYmFyMTI=", DATA_DIR=tmp,
                  STRIPE_SECRET_KEY="sk_test_x", STRIPE_WEBHOOK_SECRET="whsec_test", STRIPE_PRICE_PRO="price_pro", STRIPE_PRICE_MAX="price_max")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend"))
import db, billing, stripe
from fastapi import HTTPException
db.init()
uid = db.create_user("a@b.ac.uk", "x")
uid2 = db.create_user("c@d.ac.uk", "x")
UTC = timezone.utc

s = billing.status(uid)
assert s["plan"] == "trial" and s["limit"] == 20 and s["trial_days_left"] in (5, 6), s
print("1. new student is on a 5 day trial")

async def spend_n(u, n):
    got = 0
    for _ in range(n):
        async with billing.spend(u):
            got += 1
    return got
assert asyncio.run(spend_n(uid, 20)) == 20
try:
    asyncio.run(spend_n(uid, 1)); raise SystemExit("21st action was allowed")
except HTTPException as e:
    assert e.status_code == 429 and "20" in e.detail and "Max" in e.detail, e.detail
assert billing.status(uid)["used_today"] == 20, "a refused action must not be counted"
print("2. the 21st action of the day is refused, and not counted")

async def failing():
    try:
        async with billing.spend(uid2):
            raise RuntimeError("boom")
    except RuntimeError:
        pass
asyncio.run(failing())
assert billing.status(uid2)["used_today"] == 0
print("3. a failed action is given back")

# a new UK day starts from zero
db.use_add(uid, "2000-01-01", 5)
assert db.used_on(uid, "2000-01-01") == 5 and billing.status(uid)["used_today"] == 20
print("4. counts are per UK day")

# trial over
with db.conn() as c:
    c.execute("UPDATE users SET trial_ends_at = ? WHERE id = ?", ((datetime.now(UTC) - timedelta(days=1)).isoformat(), uid2))
assert billing.status(uid2)["plan"] == "expired" and billing.is_expired(uid2)
try:
    asyncio.run(spend_n(uid2, 1)); raise SystemExit("expired student was allowed")
except HTTPException as e:
    assert e.status_code == 402
print("5. after the trial nothing that costs money is allowed")

def event(id, type, obj):
    payload = json.dumps({"id": id, "object": "event", "type": type, "data": {"object": obj}}).encode()
    ts = int(time.time())
    sig = stripe.WebhookSignature._compute_signature(f"{ts}.{payload.decode()}", "whsec_test")
    return payload, f"t={ts},v1={sig}"

payload, sig = event("evt_1", "checkout.session.completed",
                     {"payment_status": "paid", "metadata": {"user_id": str(uid2), "plan": "pro"}, "customer": "cus_1", "payment_intent": "pi_1"})
try:
    billing.handle_event(payload, "t=1,v1=bad"); raise SystemExit("bad signature accepted")
except HTTPException as e:
    assert e.status_code == 400
assert billing.status(uid2)["plan"] == "expired", "an unsigned event changed the plan"
print("6. a forged webhook is rejected")

assert billing.handle_event(payload, sig).startswith("pro")
s = billing.status(uid2)
assert s["plan"] == "pro" and s["limit"] == 20 and s["paid_until"], s
assert billing.handle_event(payload, sig) == "duplicate"
print("7. a signed payment unlocks Pro; a replay is ignored")

p2, s2 = event("evt_2", "checkout.session.completed", {"payment_status": "unpaid", "metadata": {"user_id": str(uid2), "plan": "max"}})
assert billing.handle_event(p2, s2) == "waiting for payment" and billing.status(uid2)["plan"] == "pro"
p3, s3 = event("evt_3", "checkout.session.completed", {"payment_status": "paid", "metadata": {"user_id": str(uid2), "plan": "max"}, "payment_intent": "pi_2"})
billing.handle_event(p3, s3)
s = billing.status(uid2)
assert s["plan"] == "max" and s["limit"] == 100, s
print("8. unpaid sessions change nothing; upgrading to Max raises the limit to 100")

p4, s4 = event("evt_4", "charge.refunded", {"refunded": True, "payment_intent": "pi_2"})
assert billing.handle_event(p4, s4).startswith("refund")
assert billing.status(uid2)["plan"] == "expired"
print("9. a refund ends the plan")

p5, s5 = event("evt_5", "checkout.session.completed", {"payment_status": "paid", "metadata": {"user_id": "99999", "plan": "pro"}})
assert billing.handle_event(p5, s5) == "unknown student or plan"
p6, s6 = event("evt_6", "checkout.session.completed", {"payment_status": "paid", "metadata": {"user_id": str(uid), "plan": "free"}})
assert billing.handle_event(p6, s6) == "unknown student or plan"
print("10. unknown students and plans are ignored")

# the HTTP layer
from fastapi.testclient import TestClient
import main, security
c = TestClient(main.app)
r = c.post("/api/stripe/webhook", content=payload, headers={"stripe-signature": "nope"})
print(r.status_code, r.text[:200])
assert r.status_code == 400
print("11. webhook endpoint rejects a bad signature")
print("ALL BILLING CHECKS PASSED")
