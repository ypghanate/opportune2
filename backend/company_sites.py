"""Where each employer's own website is, so a search can be limited to it. Unknown employers are looked up once and remembered
(server._domains_for). These are starting points: if a listed address finds nothing, the lookup runs instead."""
import re
from urllib.parse import urlparse

# display name -> the employer's own domain(s). Sub-domains (careers., jobs.) are covered by the main domain.
_SITES = [
    ("G-Research", ["gresearch.com"]), ("Jane Street", ["janestreet.com"]), ("Citadel", ["citadel.com"]), ("Citadel Securities", ["citadelsecurities.com"]),
    ("Optiver", ["optiver.com"]), ("IMC Trading", ["imc.com"]), ("Hudson River Trading", ["hudsonrivertrading.com"]), ("Jump Trading", ["jumptrading.com"]),
    ("Susquehanna", ["sig.com"]), ("Two Sigma", ["twosigma.com"]), ("Man Group", ["man.com"]), ("XTX Markets", ["xtxmarkets.com"]),
    ("Squarepoint Capital", ["squarepoint-capital.com"]), ("Flow Traders", ["flowtraders.com"]), ("DRW", ["drw.com"]), ("Virtu Financial", ["virtu.com"]),
    ("Millennium", ["mlp.com"]), ("Point72", ["point72.com"]), ("Balyasny", ["bamfunds.com"]), ("Bridgewater", ["bridgewater.com"]),
    ("Marshall Wace", ["mwam.com"]), ("Brevan Howard", ["brevanhoward.com"]), ("Winton", ["winton.com"]), ("Akuna Capital", ["akunacapital.com"]),
    ("Goldman Sachs", ["goldmansachs.com"]), ("J.P. Morgan", ["jpmorgan.com", "jpmorganchase.com"]), ("Morgan Stanley", ["morganstanley.com"]),
    ("Barclays", ["barclays.com"]), ("HSBC", ["hsbc.com"]), ("Citi", ["citigroup.com", "citi.com"]), ("Deutsche Bank", ["db.com"]), ("UBS", ["ubs.com"]),
    ("Lloyds Banking Group", ["lloydsbankinggroup.com"]), ("NatWest Group", ["natwestgroup.com"]), ("Santander", ["santander.co.uk"]),
    ("BlackRock", ["blackrock.com"]), ("Rothschild & Co", ["rothschildandco.com"]), ("Lazard", ["lazard.com"]), ("Evercore", ["evercore.com"]),
    ("Jefferies", ["jefferies.com"]), ("Nomura", ["nomuranow.com", "nomura.com"]), ("Macquarie", ["macquarie.com"]), ("Standard Chartered", ["sc.com"]),
    ("BNP Paribas", ["bnpparibas.com"]), ("Schroders", ["schroders.com"]), ("Aviva", ["aviva.com"]), ("Legal & General", ["legalandgeneral.com"]),
    ("PwC", ["pwc.co.uk", "pwc.com"]), ("Deloitte", ["deloitte.com"]), ("EY", ["ey.com"]), ("KPMG", ["kpmg.com"]),
    ("McKinsey & Company", ["mckinsey.com"]), ("BCG", ["bcg.com"]), ("Bain & Company", ["bain.com"]), ("Oliver Wyman", ["oliverwyman.com"]),
    ("Google", ["google.com"]), ("Microsoft", ["microsoft.com"]), ("Amazon", ["amazon.jobs"]), ("Meta", ["metacareers.com"]), ("Apple", ["apple.com"]),
    ("Palantir", ["palantir.com"]), ("Bloomberg", ["bloomberg.com"]), ("Arm", ["arm.com"]), ("Revolut", ["revolut.com"]), ("Monzo", ["monzo.com"]),
    ("Wise", ["wise.jobs", "wise.com"]), ("Cloudflare", ["cloudflare.com"]), ("Stripe", ["stripe.com"]), ("Datadog", ["datadoghq.com"]),
    ("Clifford Chance", ["cliffordchance.com"]), ("Linklaters", ["linklaters.com"]), ("Freshfields", ["freshfields.com"]),
    ("A&O Shearman", ["aoshearman.com"]), ("Slaughter and May", ["slaughterandmay.com"]),
    ("BAE Systems", ["baesystems.com"]), ("Rolls-Royce", ["rolls-royce.com"]), ("Jaguar Land Rover", ["jaguarlandrover.com"]),
    ("Unilever", ["unilever.com"]), ("GSK", ["gsk.com"]), ("AstraZeneca", ["astrazeneca.com"]), ("Shell", ["shell.com"]), ("BP", ["bp.com"]),
    ("Bank of England", ["bankofengland.co.uk"]), ("Financial Conduct Authority", ["fca.org.uk"]),
]


def key(name: str) -> str:
    text = re.sub(r"\b(plc|ltd|limited|llp|inc|group|the|uk|international|and)\b|&", " ", (name or "").lower())
    return re.sub(r"[^a-z0-9]+", "", text)


CURATED: dict[str, list[str]] = {key(n): d for n, d in _SITES}
# used only if planning fails: well-known employers that run early-careers programmes
DEFAULTS = ["Goldman Sachs", "J.P. Morgan", "Morgan Stanley", "Barclays", "HSBC", "Citi", "Deutsche Bank", "UBS", "BlackRock", "PwC", "Deloitte", "EY", "KPMG",
            "Google", "Microsoft", "Jane Street", "Citadel", "G-Research"]


def registrable(host: str) -> str:
    parts = (host or "").lower().split(".")
    if len(parts) >= 3 and parts[-2] in ("co", "org", "gov", "ac") and len(parts[-1]) == 2:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:]) if len(parts) >= 2 else (host or "")


def pick_domain(company: str, results: list[dict], not_wanted) -> str | None:
    """The employer's own site among search results: not a job board, news or social site, and its name appears in the address."""
    words = [w for w in re.findall(r"[a-z0-9]+", company.lower()) if len(w) > 2][:2]
    joined = key(company)
    for r in results:
        url = r.get("url") or ""
        host = (urlparse(url).hostname or "").lower().removeprefix("www.")
        if not host or not_wanted.search(url) or re.search(r"(wikipedia|crunchbase|bloomberg\.com/profile|trustpilot|companieshouse|google\.|bing\.)", host):
            continue
        dom = registrable(host)
        flat = re.sub(r"[^a-z0-9]", "", dom)
        if (joined and joined[:6] in flat) or any(w in flat for w in words):
            return dom
    return None
