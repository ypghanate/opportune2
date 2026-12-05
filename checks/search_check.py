import asyncio, os, re, sys
os.environ.update(TAVILY_API_KEY="x", ANTHROPIC_API_KEY="x")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend"))
from datetime import datetime, timedelta, timezone
import server
_real_official = server._official_site
server._official_site = lambda c, u: True  # the older checks use made-up URLs; the official-site rule has its own checks below
server.TRACKR_LISTS = []  # no real internet in these checks
server.ALWAYS_EMPLOYERS = []; server.SEED_SAMPLE = 0  # these checks plan their own employers
server.SITES_ONLY = False  # the older checks below are about searching the whole web
fut = lambda d: (datetime.now(timezone.utc) + timedelta(days=d)).isoformat()
async def cv(p): return {"text": "cv"}
server.cv_to_text = cv
async def ok(u): return True
server.verify_url = ok
async def fp(u): return True, ""
server._fetch_page = fp
async def fpf(u): return True, "Spring week programme page", ""  # these checks never touch the real internet: a real company site could answer differently
server._fetch_page_full = fpf
async def alive(u, *a, **k): return True
server._link_alive = alive
calls = []
async def tav(q, max_results=10, domains=None):
    calls.append(q)
    if "apply" in q and "Barclays" in q: return [{"url": "https://search.barclays.com/early-careers/spring", "title": "Barclays spring", "content": "Barclays spring week"}]
    return [{"url": f"https://list.com/spring/{len(calls)}", "title": "Top spring weeks", "content": "Goldman Sachs, Barclays and JP Morgan"}]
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
assert out[1]["url"] == "https://search.barclays.com/early-careers/spring"
print("SEARCH CHECKS PASSED")

# ---- caches: the same web search and the same page are not paid for twice
import asyncio as _a
_n = {"t": 0}
async def _fake_tavily(q, m=10, d=None): _n["t"] += 1; return [{"url": "https://x.com/a", "title": "t", "content": "c"}]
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
server.SEARCH_BUDGET = 5; server._CACHE.clear(); server.ALLOW_UNCHECKED = True  # this tests the optional last-resort fill, which is off in production
out = asyncio.run(server.search_opportunities(cv_file_path="x", interests="quant", eligibility_info={"graduation_year": 2028, "location": "London"}, query="quant", types=["spring week"]))
names = [o["company"] for o in out if not o.get("watch")]
print("no time left ->", names)
assert len(names) >= 4, names
assert len(set(n for n in names)) == len(names), "no company twice"
server.ALLOW_UNCHECKED = False
os.environ.pop("KNOWN_OPPS")
print("MINIMUM CHECKS PASSED")


# --- the specific application link ---------------------------------------------------------------------------
def _apply_link_checks():
    hub = ('<a href="/privacy">Privacy</a><a href="https://www.linkedin.com/x">in</a>'
           '<a href="https://jobs.acme.com/apply/quant-spring-week-2027?jobid=123">Apply now</a><a href="/about">About</a>')
    assert server._apply_link(hub, "https://acme.com/careers/students", "Acme Quant Spring Week", "Acme") == "https://jobs.acme.com/apply/quant-spring-week-2027?jobid=123"
    several = ('<a href="https://boards.greenhouse.io/acme/jobs/1">Apply for Software Internship</a>'
               '<a href="https://boards.greenhouse.io/acme/jobs/2">Apply for Quant Spring Week</a>'
               '<a href="https://boards.greenhouse.io/acme/jobs/3">Apply for Audit Graduate</a>')
    assert server._apply_link(several, "https://acme.com/careers", "Acme Quant Spring Week", "Acme").endswith("/jobs/2"), "picks the button that names this programme"
    guess = '<a href="https://boards.greenhouse.io/acme/jobs/1">Apply now</a><a href="https://boards.greenhouse.io/acme/jobs/2">Apply now</a>'
    assert server._apply_link(guess, "https://acme.com/careers", "Acme Spring Week", "Acme") is None, "two equal buttons and none names it: no guess"
    assert server._apply_link('<a href="/about">Read more</a>', "https://acme.com/x/y", "t", "Acme") is None
    hub = '<a href="/early-careers/quant-spring-week">Quant Spring Week 2027</a><a href="/early-careers/audit">Audit Spring Week</a><a href="/about">About</a>'
    assert server._programme_page(hub, "https://acme.com/early-careers", "Acme Quant Spring Week", "Acme") == "https://acme.com/early-careers/quant-spring-week"
    assert server._programme_page('<a href="/early-careers/audit">Audit</a>', "https://acme.com/early-careers", "Acme Quant Spring Week", "Acme") is None
    assert server._programme_page('<a href="https://other.com/quant-spring-week">Quant Spring Week</a>', "https://acme.com/early-careers", "Acme Quant Spring Week", "Acme") is None, "other sites are not followed"
    assert server._has_specific_link({"url": "https://acme.com/early-careers/quant-spring-week"}) and not server._has_specific_link({"url": "https://acme.com/careers"})
    assert server._has_specific_link({"url": "https://acme.com/careers", "apply_url": "https://jobs.acme.com/apply/1"})
    for bad in ("https://acme.com", "https://acme.com/careers", "https://acme.com/careers/search?q=spring", "https://acme.com/jobs/search",
                "https://www.indeed.com/viewjob?jk=1", "https://uk.linkedin.com/jobs/view/123", "https://acme.com/students/vacancies", "https://acme.com/early-careers/", "https://www.nomura.com/careers/early-careers/insight-programs", "https://www.macquarie.com/uk/en/careers/graduates-and-interns/our-programmes.html", "https://jobs.citi.com/early-career-programs-pre-internships", "https://www.morganstanley.com/people-opportunities/emea-early-insight-faq", ""):
        assert not server._specific_url(bad), bad
    for good in ("https://acme.com/early-careers/quant-spring-week", "https://boards.greenhouse.io/acme/jobs/123", "https://jobs.lever.co/acme/abc-123", "https://morganstanley.tal.net/vx/candidate/so/pm/1/pl/2/opp/22453-2027-Technology-Spring-Insight-Glasgow/en-GB",
                 "https://jobs.smartrecruiters.com/ni/Wiser/7c0d0fd6-spring-insight-2027-evercore",
                 "https://acme.wd3.myworkdayjobs.com/en-US/External/job/London/Spring-Week_R1"):
        assert server._specific_url(good), good
    assert not server._specific_url("https://app.the-trackr.com/programme/4vf3kxd8tk/2027-spring-insight"), "Trackr is a signpost, never the final link"
    trackr = '<a href="https://app.the-trackr.com/programme/x/other">Other</a><a href="https://morganstanley.tal.net/vx/candidate/opp/22453-2027-Technology-Spring-Insight-Glasgow/en-GB">Apply now</a>'
    assert server._apply_link(trackr, "https://app.the-trackr.com/programme/4vf3kxd8tk/2027-spring-insight", "Technology Spring Insight Glasgow", "Morgan Stanley") == "https://morganstanley.tal.net/vx/candidate/opp/22453-2027-Technology-Spring-Insight-Glasgow/en-GB"
    assert _real_official("Acme", "https://boards.greenhouse.io/acme/jobs/1")
    assert not server._link_ok({"url": "https://acme.com/careers", "company": "Acme"})
    for bad in ("https://careers.db.com/students-graduates/your-application/", "https://recruitment.macquarie.com/en_US/careers/Error", "https://acme.com/careers/apply"):
        assert not server._specific_url(bad), bad
    assert server._error_page("https://recruitment.macquarie.com/en_US/careers/Error", "<html>")
    assert server._error_page("https://x.com/a/b", "<html><head><title>Error</title></head>")
    assert server._error_page("https://x.com/a/b", "<title>Page not found | Acme</title>")
    assert server._error_page("https://x.com/a/b", "<title>This job is no longer available</title>")
    assert not server._error_page("https://x.com/a/b", "<title>Spring Insight 2027 | Acme Careers</title>")
    assert not server._specific_url("https://join.smartrecruiters.com/SocieteGenerale4/a859fcd0-graduates-trainee-talent-community-careers-site"), "a talent community is a sign-up list"
    assert server._unverified({"open_status": "unknown", "page_read": False}) and not server._unverified({"open_status": "unknown", "page_read": True})
    assert not server._unverified({"open_status": "unknown", "page_read": False, "apply_url": "https://boards.greenhouse.io/a/jobs/1"})
    now = server.datetime(2026, 12, 5, tzinfo=server.timezone.utc)
    assert server._closed_by_text("Closing date: 14 November 2026. Apply now", now, 2027)
    assert server._closed_by_text("Sorry, this job is no longer available", now, 2027)
    assert server._closed_by_text("Applications are now closed", now, 2027)
    assert not server._closed_by_text("Applications are now closed for 2026. Applications for 2027 open in January", now, 2027)
    assert not server._closed_by_text("Closing date: 14 January 2027", now, 2027)
    assert not server._specific_url("https://www.pipersandler.com/careers/students/early-careers-london")
    assert len(server.SEED_COMPANIES) > 300 and "Block" in server.SEED_COMPANIES and "Google" in server.SEED_COMPANIES and "Company" not in server.SEED_COMPANIES
    assert not any("(" in n for n in server.SEED_COMPANIES)
    off = _real_official
    assert off("Morgan Stanley", "https://morganstanley.tal.net/vx/candidate/opp/22453-2027-Technology-Spring-Insight-Glasgow/en-GB")
    assert off("Evercore", "https://jobs.smartrecruiters.com/ni/Wiser/7c0d0fd6-spring-insight-2027-evercore")
    assert off("Deutsche Bank", "https://careers.db.com/students-graduates/insight-programmes/uk-and-ireland/spring-into-banking")
    assert off("Bank of America", "https://careers.bankofamerica.com/en-us/students/job-detail/15294/2027-spring-insight")
    assert off("J.P. Morgan", "https://careers.jpmorgan.com/gb/en/students/programs/spring-insight")
    assert not off("Morgan Stanley", "https://app.the-trackr.com/programme/4vf3kxd8tk/2027-spring-insight")
    assert not off("Goldman Sachs", "https://www.brightnetwork.co.uk/graduate-jobs/goldman-sachs/spring-week")
    assert not off("Goldman Sachs", "https://list.com/spring/5")
    assert not off("Acme", "https://www.fyntraq.io/internships/london/spring-weeks")
    assert server._specific_url("https://www.hsbc.com/careers/students-and-graduates/insight-programmes", allow_landing=True)
    assert not server._specific_url("https://www.hsbc.com/careers/students-and-graduates/insight-programmes")
    assert not server._specific_url("https://recruitment.macquarie.com/en_US/careers/Error", allow_landing=True)
    html = '<a href="/programme/4vf3kxd8tk/2027-spring-insight-finance-risk-business-services-glasgow">MS</a><a href="https://app.the-trackr.com/programme/abc123/x">x</a><a href="/about">about</a><a href="/programme/4vf3kxd8tk/2027-spring-insight-finance-risk-business-services-glasgow">again</a>'
    got = server._trackr_links(html, "https://app.the-trackr.com/uk-finance/spring-weeks")
    assert got == ["https://app.the-trackr.com/programme/4vf3kxd8tk/2027-spring-insight-finance-risk-business-services-glasgow", "https://app.the-trackr.com/programme/abc123/x"], got
    print("trackr link reading ok")
    print("official-site checks ok")
    print("apply-link checks ok")


_apply_link_checks()


# --- searching only each employer's own website ------------------------------------------------------------------
import json as _j
server.SITES_ONLY = True
server.SEARCH_BUDGET = 60; server._CACHE.clear(); server._DOMAINS.clear()
seen = {"site": [], "open": []}
async def tav_site(q, max_results=10, domains=None):
    seen["site" if domains else "open"].append((q, tuple(domains or ())))
    if domains and "gresearch.com" in domains:
        return [{"url": "https://www.gresearch.com/early-careers/spring-week", "title": "G-Research Spring Week 2027", "content": "Applications open"}]
    return []
server.tavily_search_opportunities = tav_site
async def raw_tavily(q, m=10, d=None):  # used to find an unknown company's website
    seen["open"].append((q, ()))
    return [{"url": "https://www.indeed.com/cmp/Zeta", "title": "Zeta jobs", "content": ""}, {"url": "https://careers.zetatrading.com/uk", "title": "Zeta", "content": ""}]
server._tavily_search = raw_tavily
async def ask_site(messages, schema, model=None, max_tokens=8192):
    if schema is server.SearchPlan: return server.SearchPlan(queries=["spring week 2027 UK"], employers=["G-Research", "Zeta Trading"])
    if schema is server.Candidates:
        return server.Candidates(opportunities=[C(index=0, company="G-Research", title="Spring Week 2027", type="spring week", page_is_this_company_only=True, location="London", deadline=fut(20), field="quant")])
    if schema is server.Scores:
        items = _j.loads(messages[1]["content"]); return server.Scores(scores=[server.Score(index=i["index"], match="strong", score=9, reason="fit") for i in items])
server.ask = ask_site
out = asyncio.run(server.search_opportunities(cv_file_path="x", interests="quant", eligibility_info={"graduation_year": 2028, "location": "London"}, query="g research spring week", types=["spring week"]))
assert [o["company"] for o in out if not o.get("watch")] == ["G-Research"], out
assert all(u.startswith("https://www.gresearch.com") for u in [o["url"] for o in out if o.get("url") and not o.get("watch")]), out
assert seen["site"] and all(dom in (("gresearch.com",), ("zetatrading.com",)) for _, dom in seen["site"]), seen
assert not any("spring week 2027 UK" in q for q, _ in seen["open"]), "no search of the open web for programmes"
assert server._DOMAINS[server.company_sites.key("Zeta Trading")] == ["zetatrading.com"], "an unknown company's own site is found, job boards skipped"
assert server.company_sites.registrable("jobs.bbc.co.uk") == "bbc.co.uk" and server.company_sites.registrable("careers.acme.com") == "acme.com"
print("COMPANY-SITE CHECKS PASSED")

cs = server.company_sites
assert len(cs.CURATED) >= 500, len(cs.CURATED)
assert all(re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", d) for ds in cs.CURATED.values() for d in ds), "every address is a plain domain"
assert cs.CURATED[cs.key("JP Morgan")] == ["jpmorgan.com", "jpmorganchase.com"], "aliases keep every address"
assert cs.CURATED[cs.key("G Research")] == cs.CURATED[cs.key("G-Research")] == ["gresearch.com"]
assert all(cs.key(n) in cs.CURATED for n in cs.DEFAULTS), "the fallback employers all have addresses"
print("COMPANY LIST CHECKS PASSED")

# ---- degree apprenticeships: asked for -> planned for and kept even though they are for school leavers; not asked for -> dropped
async def _da_ask(messages, schema, model=None, max_tokens=8192):
    r = await ask(messages, schema, model, max_tokens)
    if schema is server.SearchPlan:
        _da_prompts.append(" ".join(str(m.get("content", "")) for m in messages))
    if schema is server.Candidates:
        for c in r.opportunities: c.open_to = ["school_leaver"]
    return r
_da_prompts = []
server.ask = _da_ask; server.SITES_ONLY = False; server._CACHE.clear()
_info = {"graduation_year": 2028, "location": "London"}
_kept = asyncio.run(server.search_opportunities(cv_file_path="x", interests="finance, tech", eligibility_info=_info, query="", types=["degree apprenticeship"]))
assert _kept, "school-leaver programmes are kept when degree apprenticeships were asked for"
assert any("DEGREE APPRENTICESHIPS were requested" in p for p in _da_prompts), "the planner is told to write degree-apprenticeship queries"
server._CACHE.clear(); _da_prompts.clear()
_dropped = asyncio.run(server.search_opportunities(cv_file_path="x", interests="finance, tech", eligibility_info=_info, query="", types=["spring week"]))
assert not [o for o in _dropped if o.get("company")], "school-leaver programmes are not shown to a student who asked for spring weeks"
assert not any("DEGREE APPRENTICESHIPS were requested" in p for p in _da_prompts)
print("DEGREE APPRENTICESHIP CHECKS PASSED")

# ---- Trackr programme page: the "Apply now" button is the employer's application
_page = '<a href="/uk-finance/spring-weeks">Spring Weeks</a><a href="https://apply.deshaw.com/ProgramApplicationPage.html?entity=DESCO&jobs=6428">Apply now</a><a href="/uk-finance">View on the UK Finance tracker</a>'
assert server._apply_link(_page, "https://app.the-trackr.com/programme/bs46tqc01y/insight-programme-2027", "Insight Programme 2027", "D.E. Shaw") == "https://apply.deshaw.com/ProgramApplicationPage.html?entity=DESCO&jobs=6428"
_h = '<a href="/programme/bs46tqc01y/insight-programme-2027">a</a><a href="/company/d-e-shaw">b</a>'
assert server._trackr_links(_h, "https://app.the-trackr.com/uk-finance/spring-weeks") == ["https://app.the-trackr.com/programme/bs46tqc01y/insight-programme-2027"]
assert server._trackr_links(_h, "https://app.the-trackr.com/uk-finance/spring-weeks", "company") == ["https://app.the-trackr.com/company/d-e-shaw"]
print("trackr apply-now ok")
assert server._specific_url("https://apply.deshaw.com/ProgramApplicationPage.html?entity=DESCO&jobs=6428")
assert not server._specific_url("https://careers.example.com/jobs.html?q=analyst")
print("job-id link ok")
import asyncio as _a
_r = _a.run(server._follow_trackr_apply('<a href="https://apply.deshaw.com/x?jobs=1">Apply now</a>', "https://app.the-trackr.com/programme/a/b"))
assert _r == "https://apply.deshaw.com/x?jobs=1", _r
print("follow apply ok")
assert server._trackr_closed("Morgan Stanley Closed Opens 01 Oct 2026") and not server._trackr_closed("Open Applications close in 106 days") and not server._trackr_closed("Soon")
print("trackr closed ok")

# ---- Trackr-only search: lists chosen by sector and kind, lenient query match, eligibility, apply address returned
assert server._trackr_lists_for("quant", "", ["spring week"]) == [], "no lists configured, nothing chosen"
server.TRACKR_ONLY = True
server.TRACKR_LISTS = [f"https://app.the-trackr.com/uk-{s}/{k}" for s in ("finance", "tech") for k in ("spring-weeks", "summer-internships")]
assert server._trackr_lists_for("software engineering", "", ["spring week"]) == ["https://app.the-trackr.com/uk-tech/spring-weeks"]
assert server._trackr_lists_for("investment banking", "", ["internship"]) == ["https://app.the-trackr.com/uk-finance/summer-internships"]
assert len(server._trackr_lists_for("", "", ["spring week", "internship"])) == 4
assert server._query_terms("spring week tech", "") == [] and "developer" in server._query_terms("quant", "") and "software" in server._query_terms("software engineering", "")
assert server._trackr_status("UK Finance Open Applications close in 106 days") == "open" and server._trackr_status("Closed Opens 01 Oct 2026") == "closed"
assert server._trackr_date("Opened 22 Oct 2026 Closes 21 Mar 2027", "Closes").startswith("2027-03-21") and server._trackr_date("Opened 22 Oct 2026 Closes 21 Mar 2027", "Opens|Opened").startswith("2026-10-22")
_pages = [{"url": f"https://app.the-trackr.com/programme/{i}/x", "kind": "spring week", "status": "open", "title": t, "content": c, "apply_url": a, "opens": None, "closes": server._trackr_date("Closes 21 Mar 2099", "Closes")}
          for i, (t, c, a) in enumerate([("Lazard 2027 Spring Insight", "software engineering insight", "https://lazard.tal.net/vx/jobs/1"), ("Citi 2027 Spring Insight", "software engineering for penultimate year", "https://jobs.citi.com/job/2"),
                                         ("Nomura Spring Insight", "software engineering", None), ("Bakery spring week", "bread", "https://bakery.example/apply/9")])]
async def fake_pages(lists, seconds): return list(_pages)
server._trackr_pages = fake_pages
async def ask2(messages, schema, model=None, max_tokens=8192):
    import json as _j
    payload = _j.loads(messages[1]["content"])
    names = {"Lazard": ("Lazard", ["first_year"]), "Citi": ("Citi", ["penultimate_year"]), "Nomura": ("Nomura", []), "Bakery": ("Bakery", [])}
    out = []
    for p in payload:
        for k, (co, ot) in names.items():
            if k in p["title"]:
                out.append(C(index=p["index"], company=co, title=p["title"], type="spring week", page_is_this_company_only=True, location="London", open_to=ot))
    return server.Candidates(opportunities=out)
server.ask = ask2
_t = asyncio.run(server.search_opportunities(cv_file_path="x", interests="tech", eligibility_info={"graduation_year": 2029, "location": "London", "year_of_study": "first year"}, query="software engineering", types=["spring week"]))
_cos = [e["company"] for e in _t]
assert _cos == ["Lazard", "Bakery"], _cos  # Citi is penultimate-year only, Nomura has no apply link; with fewer than 5 matches the rest are kept (lenient) but listed after the matches
assert _t[0]["url"] == "https://lazard.tal.net/vx/jobs/1" and _t[0]["page_url"] is None and "trackr" not in _t[0]["url"], _t[0]
print("trackr-only search ok")
assert server._JOB_BOARDS.search("www.the-inroad.com") and server._JOB_BOARDS.search("simplytk.com") and not server._JOB_BOARDS.search("apply.deshaw.com")
print("aggregators ok")
_w = "https://gresearch.wd103.myworkdayjobs.com/en-US/G-Research/job/Quant-Research-Internship_R3691?utm_source=Trackr&utm_medium=tracker&utm_campaign=UK_Finance_2027&source=Trackr"
assert server._clean_tracking(_w) == "https://gresearch.wd103.myworkdayjobs.com/en-US/G-Research/job/Quant-Research-Internship_R3691", server._clean_tracking(_w)
assert server._clean_tracking("https://x.com/job?id=5&utm_source=Trackr") == "https://x.com/job?id=5" and server._clean_tracking("https://x.com/job?id=5") == "https://x.com/job?id=5"
assert server._specific_url(server._clean_tracking(_w)) and server._official_site("G-Research", server._clean_tracking(_w))
print("tracking tags stripped ok")
