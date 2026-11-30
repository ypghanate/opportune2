"""When Claude or Tavily cannot be used (key wrong or revoked, credit or spend limit reached, rate limited, overloaded),
people are told one calm thing: there is too much demand. The real reason goes to the server log only."""
import logging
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
    for x in _chain(e):
        if type(x).__name__ in _BAD_NAMES:
            return True
        if getattr(x, "status_code", None) in _BAD_STATUS and type(x).__module__.split(".")[0] in ("anthropic", "tavily"):
            return True
        if type(x).__name__ == "BadRequestError" and any(w in str(x).lower() for w in _BILLING_WORDS):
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
