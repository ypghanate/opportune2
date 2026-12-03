"""Claude or Tavily refusing us must show the 'too much demand' message, and nothing else."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
os.environ.update(TAVILY_API_KEY="x", ANTHROPIC_API_KEY="x", JWT_SECRET="j" * 32, TOKEN_ENC_KEY="Zm9vYmFyZm9vYmFyZm9vYmFyZm9vYmFyZm9vYmFyMTI=", DATA_DIR="/tmp/cap")
import httpx, anthropic, capacity
from tavily.errors import InvalidAPIKeyError, UsageLimitExceededError


def status_error(code, text="x"):
    req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    resp = httpx.Response(code, request=req, json={"error": {"type": "e", "message": text}})
    return anthropic.APIStatusError.__mro__ and {401: anthropic.AuthenticationError, 403: anthropic.PermissionDeniedError, 429: anthropic.RateLimitError, 400: anthropic.BadRequestError, 500: anthropic.InternalServerError}[code](text, response=resp, body=None)

assert capacity.is_capacity(status_error(401)); assert capacity.is_capacity(status_error(429)); assert capacity.is_capacity(status_error(403))
assert capacity.is_capacity(status_error(400, "Your credit balance is too low to access the API"))
assert capacity.is_capacity(status_error(400, "messages: field required"))  # any Claude/Tavily failure shows the one calm message
assert capacity.is_capacity(status_error(500))
assert capacity.is_capacity(InvalidAPIKeyError("bad")) and capacity.is_capacity(UsageLimitExceededError("limit"))
assert capacity.is_capacity(ExceptionGroup("g", [status_error(429)]))
assert not capacity.is_capacity(ValueError("nope"))
try:
    try:
        raise status_error(401)
    except Exception as inner:
        raise RuntimeError("wrapped") from inner
except RuntimeError as e:
    assert capacity.is_capacity(e)
import runner
assert runner.describe(status_error(429)) == capacity.MESSAGE
t0 = capacity.mark(); assert not capacity.since(t0)
capacity.note(status_error(401)); assert capacity.since(t0)
print("capacity checks ok")

# ---- CAPACITY_TEST switch (used to try the message on the live site without touching real keys)
import os, asyncio
import capacity as _c, server as _s
os.environ["CAPACITY_TEST"] = "claude"
try:
    asyncio.run(_s.ask([{"role": "user", "content": "hi"}], _s.SearchPlan)); raise SystemExit("claude should have been refused")
except Exception as _e:
    assert _c.is_capacity(_e), _e
os.environ["CAPACITY_TEST"] = "tavily"
_c.simulate("claude")  # not affected
try:
    asyncio.run(_s._tavily_search("x")); raise SystemExit("tavily should have been refused")
except Exception as _e:
    assert _c.is_capacity(_e), _e
os.environ["CAPACITY_TEST"] = ""
_c.simulate("claude"); _c.simulate("tavily")
print("capacity test switch ok")

# ---- the exact out-of-credit errors, as the real libraries raise them
for _mode, _svc in (("claude_credit", "claude"), ("tavily_credit", "tavily"), ("both_credit", "claude"), ("both_credit", "tavily")):
    os.environ["CAPACITY_TEST"] = _mode
    try:
        _c.simulate(_svc); raise SystemExit(f"{_mode}/{_svc} should have raised")
    except Exception as _e:
        assert _c.is_capacity(_e), (_mode, _svc, type(_e).__name__, _e)
os.environ["CAPACITY_TEST"] = "claude_credit"; _c.simulate("tavily")  # the other service is not affected
os.environ["CAPACITY_TEST"] = ""
print("out-of-credit simulation ok")
