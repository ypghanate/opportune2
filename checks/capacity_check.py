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
assert not capacity.is_capacity(status_error(400, "messages: field required"))
assert not capacity.is_capacity(status_error(500))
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
