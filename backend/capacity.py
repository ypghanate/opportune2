"""When Claude or Tavily cannot be used (key wrong or revoked, credit or spend limit reached, rate limited, overloaded),
people are told one calm thing: there is too much demand. The real reason goes to the server log only."""
import logging
import os
import time

log = logging.getLogger("opportune.capacity")

MESSAGE = "There is too much demand at the moment for this service, please try again later."

_BAD_STATUS = {401, 402, 403, 429, 529}
_BAD_NAMES = {  # class names from the anthropic and tavily libraries
    "AuthenticationError", "PermissionDeniedError", "PaymentRequiredError", "RateLimitError", "OverloadedError",
    "OrganizationOnHoldError", "RampLimitExceededError", "EnforcedSpendLimitReachedError", "ContractSpendLimitReachedError",
    "LinkedOrganizationSpendLimitReachedError", "LinkedOrganizationBillingUnavailableError",
    "InvalidAPIKeyError", "MissingAPIKeyError", "UsageLimitExceededError", "ForbiddenError", "TavilyKeylessLimitError",
}
_BILLING_WORDS = ("credit balance", "billing", "usage limit", "spend limit", "plan limit", "quota")

class RateLimitError(Exception):
    """Only raised by simulate(). Named like the real library error so is_capacity() treats it the same way."""


def _fake_error(service: str, mode: str):
    """The error each service really sends. 'credit' = the balance or plan allowance has run out."""
    if mode.endswith("credit"):
        if service == "claude":
            import anthropic, httpx
            msg = "Your credit balance is too low to access the Anthropic API. Please go to Plans & Billing to upgrade or purchase credits."
            resp = httpx.Response(400, request=httpx.Request("POST", "https://api.anthropic.com/v1/messages"))
            return anthropic.BadRequestError(msg, response=resp, body={"type": "error", "error": {"type": "invalid_request_error", "message": msg}})
        from tavily.errors import UsageLimitExceededError
        return UsageLimitExceededError("This request exceeds your plan's set usage limit. Please upgrade your plan or contact support@tavily.com")
    return RateLimitError(f"CAPACITY_TEST={mode}: pretending {service} refused the request")


def simulate(service: str) -> None:
    """For testing on the live site without touching real keys. Set the environment variable CAPACITY_TEST to one of:
    claude_credit / tavily_credit (out of credit: the exact error the service sends), claude / tavily (generic refusal), both.
    Delete the variable to go back to normal."""
    mode = os.environ.get("CAPACITY_TEST", "").strip().lower()
    if not mode:
        return
    if mode in (service, f"{service}_credit", "both", "all", "both_credit"):
        raise _fake_error(service, "credit" if mode.endswith("credit") else mode)


_last = 0.0
_logged = 0.0


def _chain(e):
    seen = set()
    stack = [e]
    while stack:
        x = stack.pop()
        if x is None or id(x) in seen:
            continue
        seen.add(id(x))
        yield x
        stack.extend(getattr(x, "exceptions", None) or [])
        stack.append(x.__cause__)
        stack.append(x.__context__)


def is_capacity(e: BaseException) -> bool:
    """True for ANY failure that comes from the Claude (anthropic) or Tavily libraries: wrong or revoked key, no credit,
    limits, overload, timeouts, bad requests. People see one calm message; the real reason goes to the server log."""
    for x in _chain(e):
        if type(x).__name__ in _BAD_NAMES:
            return True
        if type(x).__module__.split(".")[0] in ("anthropic", "tavily") and isinstance(x, Exception):
            return True
    return False


def note(e: BaseException) -> None:
    """Call where a Claude or Tavily request fails. Remembers it, and logs the true reason (at most once a minute)."""
    global _last, _logged
    if not is_capacity(e):
        return
    _last = time.time()
    if _last - _logged > 60:
        _logged = _last
        log.error("[capacity] Claude/Tavily refused a request, users now see the 'too much demand' message. Check keys, credit and limits. Cause: %s: %s",
                  type(e).__name__, str(e)[:300])


def mark() -> float:
    return time.time()


def since(t0: float) -> bool:
    """True if a Claude or Tavily request has been refused since mark() was taken."""
    return _last >= t0
