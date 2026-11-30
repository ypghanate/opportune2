"""Sends email through Resend's web API (a plain HTTPS call; Render's free servers block ordinary mail ports).
Set RESEND_API_KEY and MAIL_FROM (an address on a domain you have verified with Resend). Without them nothing is sent."""
import html
import logging
import os

import httpx

import config

log = logging.getLogger("opportune.mail")
API_KEY = os.environ.get("RESEND_API_KEY", "").strip()
MAIL_FROM = os.environ.get("MAIL_FROM", "Springly <onboarding@resend.dev>").strip()


def configured() -> bool:
    return bool(API_KEY)


async def send(to: str, subject: str, text: str, body_html: str) -> bool:
    if not API_KEY:
        log.warning("[mail] RESEND_API_KEY is not set: no email was sent to %s", to)
        return False
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            r = await client.post("https://api.resend.com/emails", headers={"Authorization": f"Bearer {API_KEY}"},
                                  json={"from": MAIL_FROM, "to": [to], "subject": subject, "text": text, "html": body_html})
        if r.status_code >= 300:
            log.error("[mail] Resend refused the email (%s): %s", r.status_code, r.text[:300])
            return False
        return True
    except Exception as e:
        log.error("[mail] could not send the email: %s", e)
        return False


async def send_reset(to: str, token: str) -> bool:
    link = f"{config.FRONTEND_URL.rstrip('/')}/#/reset?token={token}"
    text = (f"Someone asked to reset the password for your Springly account.\n\nChoose a new password here (the link works once and expires in 1 hour):\n{link}\n\n"
            "If this was not you, ignore this email. Your password stays the same.")
    body = (f"<p>Someone asked to reset the password for your Springly account.</p>"
            f"<p><a href=\"{html.escape(link)}\" style=\"display:inline-block;padding:10px 18px;background:#5fd08f;color:#0f2419;border-radius:999px;text-decoration:none;font-weight:600\">Choose a new password</a></p>"
            f"<p>The link works once and expires in 1 hour.</p><p style=\"color:#666\">If this was not you, ignore this email. Your password stays the same.</p>")
    return await send(to, "Reset your Springly password", text, body)
