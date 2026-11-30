"""Plans, the daily allowance and Stripe.

A student is on a free trial, on Pro or Max (each paid once, lasting a year), or has run out. Every action that costs real money
(a search, planning, a stage change that books time, reading an email screenshot) spends one from today's allowance, counted by
UK day. Reading pages and the background agent are not counted. The plan only ever changes from Stripe's signed webhook, never
because the browser says it paid."""
import asyncio
import json
import os
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import HTTPException

import config
import db

UK = ZoneInfo("Europe/London")
TRIAL_DAYS = int(os.environ.get("TRIAL_DAYS", "5"))
PLAN_DAYS = 365
LIMITS = {"trial": 20, "pro": 20, "max": 100}  # max is "unlimited" with a high ceiling, so a script cannot run up the bill
LABELS = {"trial": "Free trial", "pro": "Pro", "max": "Max", "expired": "No plan"}
PRICES_GBP = {"pro": 25, "max": 50}


def _price_ids() -> dict[str, str]:
    return {"pro": os.environ.get("STRIPE_PRICE_PRO", ""), "max": os.environ.get("STRIPE_PRICE_MAX", "")}


def stripe_ready() -> bool:
    return bool(os.environ.get("STRIPE_SECRET_KEY") and all(_price_ids().values()))


def _utc(text: str | None) -> datetime | None:
    if not text:
        return None
    try:
        d = datetime.fromisoformat(str(text).replace("Z", "+00:00").replace(" ", "T", 1))
    except ValueError:
        return None
    return d.replace(tzinfo=timezone.utc) if d.tzinfo is None else d.astimezone(timezone.utc)


# MVP switch: with PAYMENTS_ENABLED unset, nobody is limited, the trial never expires and the plan UI is hidden.
# Set PAYMENTS_ENABLED=1 on Render to turn the whole paid system on again.
ENABLED = os.environ.get("PAYMENTS_ENABLED", "").strip().lower() in ("1", "true", "yes")


def today() -> str:
    return datetime.now(UK).date().isoformat()


def status(user_id: int, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    row = db.get_billing(user_id)
    if row and not row.get("trial_ends_at"):
        db.start_trial(user_id, (now + timedelta(days=TRIAL_DAYS)).isoformat())
        row = db.get_billing(user_id)
    trial_end, paid_until = _utc(row.get("trial_ends_at")), _utc(row.get("paid_until"))
    if paid_until and paid_until > now and row.get("plan") in ("pro", "max"):
        plan = row["plan"]
    elif trial_end and trial_end > now:
        plan = "trial"
    else:
        plan = "expired"
    limit = LIMITS.get(plan, 0)
    used = db.used_on(user_id, today())
    return {
        "plan": plan, "label": LABELS[plan], "limit": limit, "used_today": used, "left_today": max(limit - used, 0),
        "trial_ends_at": trial_end.isoformat() if trial_end else None,
        "paid_until": paid_until.isoformat() if paid_until and plan in ("pro", "max") else None,
        "trial_days_left": max((trial_end - now).days + 1, 0) if plan == "trial" and trial_end else 0,
        "prices": PRICES_GBP, "checkout_ready": ENABLED and stripe_ready(), "enabled": ENABLED,
    }


def is_expired(user_id: int) -> bool:
    if not ENABLED:
        return False
    return status(user_id)["plan"] == "expired"


@asynccontextmanager
async def spend(user_id: int):
    """Wrap an action that costs money. It takes one from today's allowance first, and gives it back if the action fails."""
    if not ENABLED:
        yield
        return
    s = await asyncio.to_thread(status, user_id)
    if s["plan"] == "expired":
        raise HTTPException(402, "Your free trial has ended. Choose a plan on your Profile page to keep using Opportune.")
    day = today()
    used = await asyncio.to_thread(db.use_add, user_id, day, 1)
    if used > s["limit"]:
        await asyncio.to_thread(db.use_add, user_id, day, -1)
        if s["plan"] == "max":
            raise HTTPException(429, f"You have reached today's limit of {s['limit']}. It resets at midnight UK time.")
        extra = " Upgrade to Max for far more." if s["plan"] in ("trial", "pro") else ""
        raise HTTPException(429, f"You have used your {s['limit']} actions for today. It resets at midnight UK time.{extra}")
    try:
        yield
    except BaseException:
        await asyncio.to_thread(db.use_add, user_id, day, -1)
        raise


# ---- Stripe ----
def create_checkout(user: dict, plan: str) -> str:
    """A Stripe Checkout page for one plan. Returns its URL."""
    if plan not in PRICES_GBP:
        raise HTTPException(422, "Choose Pro or Max")
    if not stripe_ready():
        raise HTTPException(503, "Payments are not switched on yet.")
    import stripe
    stripe.api_key = os.environ["STRIPE_SECRET_KEY"]
    base = config.FRONTEND_URL.rstrip("/")
    session = stripe.checkout.Session.create(
        mode="payment",
        line_items=[{"price": _price_ids()[plan], "quantity": 1}],
        customer_email=user["email"],
        customer_creation="always",
        client_reference_id=str(user["id"]),
        metadata={"user_id": str(user["id"]), "plan": plan},
        allow_promotion_codes=True,
        success_url=f"{base}/#/profile?paid=1",
        cancel_url=f"{base}/#/profile?paid=0",
    )
    return session.url


def handle_event(payload: bytes, signature: str) -> str:
    """Checks that Stripe sent this, then applies it. Returns what happened, for the log."""
    import stripe
    secret = os.environ.get("STRIPE_WEBHOOK_SECRET", "")
    if not secret:
        raise HTTPException(503, "Webhook secret is not set")
    try:
        stripe.Webhook.construct_event(payload, signature, secret)  # raises unless Stripe signed exactly these bytes
    except Exception:  # a bad signature, a bad body or a too-old timestamp: none of them is trusted
        raise HTTPException(400, "Bad signature")
    event = json.loads(payload)
    if not db.first_time_event(event["id"]):
        return "duplicate"
    kind, obj = event["type"], event["data"]["object"]
    if kind in ("checkout.session.completed", "checkout.session.async_payment_succeeded"):
        if obj.get("payment_status") != "paid":
            return "waiting for payment"
        meta = obj.get("metadata") or {}
        plan, uid = meta.get("plan"), meta.get("user_id") or obj.get("client_reference_id")
        if plan not in PRICES_GBP or not str(uid).isdigit() or not db.get_user(int(uid)):
            return "unknown student or plan"
        until = (datetime.now(timezone.utc) + timedelta(days=PLAN_DAYS)).isoformat()
        db.set_paid(int(uid), plan, until, obj.get("customer"), obj.get("payment_intent"))
        return f"{plan} for student {uid}"
    if kind == "charge.refunded" and obj.get("refunded") and obj.get("payment_intent"):
        n = db.end_paid_plan(obj["payment_intent"], datetime.now(timezone.utc).isoformat())
        return f"refund ended {n} plan(s)"
    return "ignored"
