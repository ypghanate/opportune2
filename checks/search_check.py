import asyncio, os, sys
os.environ.update(TAVILY_API_KEY="x", ANTHROPIC_API_KEY="x")
sys.path.insert(0, "/home/claude/opp2/backend")
from datetime import datetime, timedelta, timezone
import server
fut = lambda d: (datetime.now(timezone.utc) + timedelta(days=d)).isoformat()
async def cv(p): return {"text": "cv"}
server.cv_to_text = cv
async def ok(u): return True
server.verify_url = ok
async def fp(u): return True, ""
server._fetch_page = fp
calls = []
async def tav(q, max_results=10):
    calls.append(q)
    if "apply" in q and "Barclays" in q: return [{"url": "https://search.barclays.com/spring", "title": "Barclays spring", "content": "Barclays spring week"}]
    return [{"url": f"https://list.com/{len(calls)}", "title": "Top spring weeks", "content": "Goldman Sachs, Barclays and JP Morgan"}]
_real_tavily = server.tavily_search_opportunities
server.tavily_search_opportunities = tav
C = server.Candidate
async def ask(messages, schema, model=None, max_tokens=8192):
    if schema is server.SearchPlan: return server.SearchPlan(queries=["spring week 2027 UK", "tech spring week 2027"])
    if schema is server.Candidates:
        if "run by these companies" in messages[0]["content"]:
            return server.Candidates(opportunities=[C(index=0, company="Barclays", title="Spring Week 2027", type="spring week", page_is_this_company_only=True, location="London", deadline=fut(20))])
        return server.Candidates(opportunities=[
            C(index=0, company="Goldman Sachs", title="Spring into Banking", type="spring week", page_is_this_company_only=True, location="London", deadline=fut(10)),
            C(index=0, company="Barclays", title="Spring Week", type="spring week", page_is_this_company_only=False, location="London"),
            C(index=0, company="Old Co", title="Spring Week", type="spring week", page_is_this_company_only=True, location="London", deadline=fut(-3)),
            C(index=1, company="Goldman Sachs", title="Spring into Banking", type="spring week", page_is_this_company_only=True, location="London", deadline=fut(10)),
            C(index=1, company="Bakery", title="Baking intern", type="internship", page_is_this_company_only=True, location="Leeds")])
    if schema is server.Scores:
        import json; items = json.loads(messages[1]["content"])
        return server.Scores(scores=[server.Score(index=i["index"], match="none" if i["company"] == "Bakery" else "strong", score=1 if i["company"] == "Bakery" else 9, reason="fit") for i in items])
server.ask = ask
out = asyncio.run(server.search_opportunities(cv_file_path="x", interests="finance, tech", eligibility_info={"graduation_year": 2028, "location": "London"}, query="", types=["spring week"]))
for o in out: print(o["company"], "|", o["title"], "|", o["url"], "|", o["score"], o["deadline_assumed"])
assert [o["company"] for o in out] == ["Goldman Sachs", "Barclays"], out
assert out[1]["url"] == "https://search.barclays.com/spring"
print("SEARCH CHECKS PASSED")

# ---- caches: the same web search and the same page are not paid for twice
import asyncio as _a
_n = {"t": 0}
async def _fake_tavily(q, m=10): _n["t"] += 1; return [{"url": "https://x.com/a", "title": "t", "content": "c"}]
server._tavily_search = _fake_tavily; server._CACHE.clear(); server.SEARCH_CACHE_MIN = 30
server.tavily_search_opportunities = _real_tavily
_a.run(server.tavily_search_opportunities("spring week 2027 UK")); _a.run(server.tavily_search_opportunities("spring week 2027 UK"))
assert _n["t"] == 1, "second identical search comes from the cache"
_a.run(server.tavily_search_opportunities("internship 2027 London")); assert _n["t"] == 2
server.SEARCH_CACHE_MIN = 0; _a.run(server.tavily_search_opportunities("spring week 2027 UK")); assert _n["t"] == 3, "0 turns the cache off"
print("CACHE CHECKS PASSED")

# ---- relevance: strong matches only when there are enough; otherwise only decent adjacent ones fill the gap
mk = lambda name, match, score: {"company": name, "match": match, "score": score}
many = [mk(f"Q{i}", "strong", 8) for i in range(5)] + [mk("Bank", "partial", 9), mk("Unscored", "partial", 3)]
assert [e["company"] for e in server._keep_relevant(many)] == [f"Q{i}" for i in range(5)], "5 strong: no partial ones"
few = [mk("Q1", "strong", 8), mk("Q2", "strong", 7), mk("Adjacent", "partial", 7), mk("Weak", "partial", 4), mk("Unscored", "partial", 3)]
assert [e["company"] for e in server._keep_relevant(few)] == ["Q1", "Q2", "Adjacent"], "few strong: only decent adjacent fill the gap"
print("RELEVANCE CHECKS PASSED")

# ---- a thin result never stays thin: at least MIN_WANTED come back when there are eligible programmes at all
import json as _json, importlib
server.tavily_search_opportunities = tav; server._CACHE.clear()
os.environ["KNOWN_OPPS"] = _json.dumps(["web|%s|spring week" % server._norm("KnownOne"), "web|%s|spring week" % server._norm("KnownTwo")])
async def ask_thin(messages, schema, model=None, max_tokens=8192):
    if schema is server.SearchPlan: return server.SearchPlan(queries=["quant spring week 2027 UK"])
    if schema is server.Candidates:
        names = [("Optiver", "quant trading"), ("Bakery Co", "baking"), ("Law Firm", "law"), ("Audit Co", "audit"), ("KnownOne", "quant"), ("KnownTwo", "quant")]
        return server.Candidates(opportunities=[C(index=0, company=n, title="Spring Week", type="spring week", page_is_this_company_only=True, location="London", deadline=fut(15), field=f) for n, f in names])
    if schema is server.Scores:
        items = _json.loads(messages[1]["content"])
        pick = lambda c: ("strong", 9) if c in ("Optiver", "KnownOne", "KnownTwo") else ("none", 2)
        return server.Scores(scores=[server.Score(index=i["index"], match=pick(i["company"])[0], score=pick(i["company"])[1], reason="r") for i in items])
server.ask = ask_thin
out = asyncio.run(server.search_opportunities(cv_file_path="x", interests="quant", eligibility_info={"graduation_year": 2028, "location": "London"}, query="quant", types=["spring week"]))
names = [o["company"] for o in out if not o.get("watch")]
print("thin ->", names)
assert len(names) >= 4, names
assert names[0] == "Optiver", "the real match stays first"
assert set(names[1:3]) == {"KnownOne", "KnownTwo"}, "relevant ones you already have come before unrelated new ones"
assert [n for n in names if n.startswith("Known")] and "Already in My opportunities" in [o for o in out if o["company"] == "KnownOne"][0]["note"]
assert "Outside your usual interests" in [o for o in out if o["company"] in ("Bakery Co", "Law Firm", "Audit Co")][0]["note"]
# ---- a slow planning step (9 seconds) must not starve the web search of its time at the 60 second budget
server.SEARCH_BUDGET = 60; server._CACHE.clear()
_orig = server.ask
async def ask_slow_plan(messages, schema, model=None, max_tokens=8192):
    if schema is server.SearchPlan: await asyncio.sleep(9)
    return await ask_thin(messages, schema, model, max_tokens)
server.ask = ask_slow_plan
out = asyncio.run(server.search_opportunities(cv_file_path="x", interests="quant", eligibility_info={"graduation_year": 2028, "location": "London"}, query="quant", types=["spring week"]))
assert not any(o.get("error") for o in out) and len([o for o in out if not o.get("watch")]) >= 4, out
print("slow plan ok")
server.ask = ask_thin

# ---- even when the time budget is nearly gone, the minimum still holds (unchecked ones are added and marked)
server.SEARCH_BUDGET = 5; server._CACHE.clear()
out = asyncio.run(server.search_opportunities(cv_file_path="x", interests="quant", eligibility_info={"graduation_year": 2028, "location": "London"}, query="quant", types=["spring week"]))
names = [o["company"] for o in out if not o.get("watch")]
print("no time left ->", names)
assert len(names) >= 4, names
assert len(set(n for n in names)) == len(names), "no company twice"
os.environ.pop("KNOWN_OPPS")
print("MINIMUM CHECKS PASSED")
