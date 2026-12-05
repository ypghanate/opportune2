"""One odd value from Claude (e.g. open_to "second_year", or no title) must not throw away a whole batch of results.
Also: Google tokens are refreshed with the scopes the student actually granted (otherwise Google answers invalid_scope)."""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
os.environ.update(TAVILY_API_KEY="x", ANTHROPIC_API_KEY="x", JWT_SECRET="j" * 32, TOKEN_ENC_KEY="Zm9vYmFyZm9vYmFyZm9vYmFyZm9vYmFyZm9vYmFyMTI=", DATA_DIR="/tmp/ext")
import server, google_oauth

base = {"index": 0, "company": "Acme", "type": "internship", "page_is_this_company_only": True, "location": "London"}

c = server.Candidate.model_validate({**base, "open_to": ["second_year", "first_year", "nonsense", "first_year"]})
assert c.open_to == ["penultimate_year", "first_year"], c.open_to
print("1. unknown open_to values are mapped or dropped ok")

c = server.Candidate.model_validate({**base, "type": "weird thing", "restricted_to": ["women", "zzz"]})
assert c.type == "other" and c.restricted_to == ["women"]
print("2. unknown type and restricted_to values do not fail ok")

c = server.Candidate.model_validate(base)  # no title at all
assert c.title == "Acme internship", c.title
print("3. a missing title is filled in ok")

out = server.Candidates.model_validate({"opportunities": [{**base, "index": n} for n in range(10)]})
assert len(out.opportunities) == 10
print("4. a batch of ten with no titles still gives ten ok")

old = {"token": "t", "refresh_token": "r", "client_id": "c", "client_secret": "s", "token_uri": "https://oauth2.googleapis.com/token",
       "scopes": ["https://www.googleapis.com/auth/calendar"]}
creds = google_oauth.credentials_from(json.dumps(old))
assert list(creds.scopes) == ["https://www.googleapis.com/auth/calendar"], creds.scopes
no_scopes = {k: v for k, v in old.items() if k != "scopes"}
assert list(google_oauth.credentials_from(json.dumps(no_scopes)).scopes) == google_oauth.SCOPES
print("5. refresh uses the scopes the student granted ok")
for t in ("Spring Insight 2027", "Early Insight Programme", "Insight Week for first years", "Discovery Day 2027", "Spring into Banking", "Technology Taster", "Open Insight Day", "EMEA Early Careers Insight"):
    assert server.Candidate.model_validate({**base, "type": "other", "title": t}).type == "spring week", t
for t in ("Summer Analyst Internship 2027", "Software Engineering Placement"):
    assert server.Candidate.model_validate({**base, "type": "internship", "title": t}).type == "internship", t
assert server.Candidate.model_validate({**base, "type": "hackathons", "title": "Spring Insight Hackathon"}).type == "hackathons"
print("6. insight, early insight and similar programmes count as spring weeks ok")
print("ALL EXTRACT CHECKS PASSED")
