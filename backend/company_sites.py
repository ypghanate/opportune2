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


# more employers, one per line as "name|domain,domain"
_MORE = """
# trading, quant and hedge funds
Tower Research Capital|tower-research.com
Maven Securities|mavensecurities.com
Old Mission Capital|oldmissioncapital.com
Belvedere Trading|belvederetrading.com
Wolverine Trading|wolve.com
Hudson Bay Capital|hudsonbaycapital.com
Schonfeld|schonfeld.com
ExodusPoint|exoduspoint.com
D. E. Shaw|deshaw.com
DE Shaw|deshaw.com
Renaissance Technologies|rentec.com
AQR|aqr.com
Voleon|voleon.com
Qube Research & Technologies|qube-rt.com
Capital Fund Management|cfm.com
CFM|cfm.com
Graham Capital|grahamcapital.com
Aspect Capital|aspectcapital.com
Lansdowne Partners|lansdownepartners.com
Capula|capula.com
Davidson Kempner|dkpartners.com
Elliott Management|elliottmgmt.com
Arrowstreet Capital|arrowstreetcapital.com
Cheyne Capital|cheynecapital.com
Pictet|pictet.com
Headlands Technologies|headlandstech.com
PEAK6|peak6.com
Chicago Trading Company|chicagotrading.com
Wintermute|wintermute.com
Flowdesk|flowdesk.co
GSR|gsr.io
B2C2|b2c2.com
Mako Group|makogroup.com
Da Vinci Trading|davincitrading.com
Five Rings|fiverings.com
Tibra|tibra.com
Eagle Seven|eagleseven.com
Jane St|janestreet.com
G Research|gresearch.com
Gresearch|gresearch.com
# banks and financial institutions
Bank of America|bankofamerica.com
Wells Fargo|wellsfargo.com
RBC Capital Markets|rbc.com
BMO|bmo.com
TD Securities|td.com
Scotiabank|scotiabank.com
Mizuho|mizuhogroup.com
SMBC|smbcgroup.com
MUFG|mufgemea.com
Societe Generale|societegenerale.com
Credit Agricole CIB|ca-cib.com
Natixis|natixis.com
ING|ing.com
Rabobank|rabobank.com
Commerzbank|commerzbank.com
Danske Bank|danskebank.com
Nordea|nordea.com
SEB|sebgroup.com
Handelsbanken|handelsbanken.com
Virgin Money|virginmoney.com
Nationwide|nationwide.co.uk
Metro Bank|metrobankonline.co.uk
Starling Bank|starlingbank.com
TSB|tsb.co.uk
Investec|investec.com
Close Brothers|closebrothers.com
Lloyd's of London|lloyds.com
JPMorgan Chase|jpmorgan.com
JPMorgan|jpmorgan.com
JP Morgan|jpmorgan.com
Goldman|goldmansachs.com
BNY|bny.com
BNY Mellon|bny.com
# advisory, brokers and investment banks
PJT Partners|pjtpartners.com
Moelis|moelis.com
Centerview Partners|centerview.com
Perella Weinberg Partners|pwpartners.com
Houlihan Lokey|hl.com
Guggenheim Partners|guggenheimpartners.com
Piper Sandler|pipersandler.com
Stifel|stifel.com
Berenberg|berenberg.com
Peel Hunt|peelhunt.com
Cenkos|cenkos.com
Liberum|liberum.com
Panmure Liberum|panmureliberum.com
# asset managers, private equity and venture
Fidelity International|fidelityinternational.com
Vanguard|vanguard.com
State Street|statestreet.com
Northern Trust|northerntrust.com
Invesco|invesco.com
Franklin Templeton|franklintempleton.com
T. Rowe Price|troweprice.com
PIMCO|pimco.com
Capital Group|capitalgroup.com
Amundi|amundi.com
Jupiter Asset Management|jupiteram.com
M&G|mandg.com
Phoenix Group|thephoenixgroup.com
Aberdeen|aberdeenplc.com
Baillie Gifford|bailliegifford.com
Janus Henderson|janushenderson.com
Insight Investment|insightinvestment.com
Wellington Management|wellington.com
Federated Hermes|federatedhermes.com
Artemis|artemisfunds.com
Liontrust|liontrust.com
Ninety One|ninetyone.com
Columbia Threadneedle|columbiathreadneedle.com
CVC|cvc.com
EQT|eqtgroup.com
KKR|kkr.com
Blackstone|blackstone.com
Carlyle|carlyle.com
Apollo|apollo.com
TPG|tpg.com
Bain Capital|baincapital.com
Permira|permira.com
Cinven|cinven.com
Apax Partners|apax.com
Advent International|adventinternational.com
Hg|hgcapital.com
Ardian|ardian.com
Partners Group|partnersgroup.com
Hamilton Lane|hamiltonlane.com
Pantheon|pantheon.com
HarbourVest|harbourvest.com
Oaktree|oaktreecapital.com
Ares Management|aresmgmt.com
Brookfield|brookfield.com
Index Ventures|indexventures.com
Balderton Capital|balderton.com
Atomico|atomico.com
Accel|accel.com
Sequoia Capital|sequoiacap.com
Lightspeed|lsvp.com
General Catalyst|generalcatalyst.com
Octopus Group|octopusgroup.com
Entrepreneur First|joinef.com
Seedcamp|seedcamp.com
Y Combinator|ycombinator.com
# insurance and brokers
Aon|aon.com
Marsh McLennan|marshmclennan.com
Marsh|marsh.com
Gallagher|ajg.com
Howden|howdengroup.com
Lockton|lockton.com
Beazley|beazley.com
Hiscox|hiscoxgroup.com
Munich Re|munichre.com
Swiss Re|swissre.com
Chubb|chubb.com
Markel|markel.com
AXA|axa.com
Direct Line Group|directlinegroup.co.uk
Zurich|zurich.com
Allianz|allianz.com
Royal London|royallondon.com
Standard Life|standardlife.co.uk
Hargreaves Lansdown|hl.co.uk
St. James's Place|sjp.co.uk
Quilter|quilter.com
Rathbones|rathbones.com
# exchanges, data and payments
LSEG|lseg.com
London Stock Exchange Group|lseg.com
ICE|ice.com
Intercontinental Exchange|ice.com
CME Group|cmegroup.com
Cboe|cboe.com
Nasdaq|nasdaq.com
Euronext|euronext.com
Deutsche Boerse|deutsche-boerse.com
S&P Global|spglobal.com
Moody's|moodys.com
Fitch Ratings|fitchratings.com
MSCI|msci.com
Morningstar|morningstar.com
FactSet|factset.com
Experian|experianplc.com
Equifax|equifax.co.uk
TransUnion|transunion.co.uk
Visa|visa.com
Mastercard|mastercard.com
American Express|americanexpress.com
PayPal|paypal.com
Checkout.com|checkout.com
Klarna|klarna.com
Fiserv|fiserv.com
FIS|fisglobal.com
Worldline|worldline.com
# technology
Nvidia|nvidia.com
AMD|amd.com
Intel|intel.com
Qualcomm|qualcomm.com
Broadcom|broadcom.com
Texas Instruments|ti.com
Samsung|samsung.com
IBM|ibm.com
Oracle|oracle.com
SAP|sap.com
Salesforce|salesforce.com
ServiceNow|servicenow.com
Workday|workday.com
Snowflake|snowflake.com
Databricks|databricks.com
Atlassian|atlassian.com
Zoom|zoom.com
Shopify|shopify.com
Intuit|intuit.com
Adobe|adobe.com
Autodesk|autodesk.com
Cisco|cisco.com
Dell|dell.com
HP|hp.com
Siemens|siemens.com
Bosch|bosch.com
Philips|philips.com
Ericsson|ericsson.com
Nokia|nokia.com
Vodafone|vodafone.com
BT Group|bt.com
Netflix|netflix.com
Spotify|lifeatspotify.com
Uber|uber.com
Airbnb|airbnb.com
OpenAI|openai.com
Anthropic|anthropic.com
Google DeepMind|deepmind.google
DeepMind|deepmind.google
Cohere|cohere.com
Mistral AI|mistral.ai
Hugging Face|huggingface.co
Faculty|faculty.ai
Graphcore|graphcore.ai
Darktrace|darktrace.com
Sophos|sophos.com
Sage|sage.com
Raspberry Pi|raspberrypi.com
Imagination Technologies|imaginationtech.com
Improbable|improbable.io
Electronic Arts|ea.com
Rockstar Games|rockstargames.com
Jagex|jagex.com
Ubisoft|ubisoft.com
Frontier Developments|frontier.co.uk
Capgemini|capgemini.com
Cognizant|cognizant.com
Infosys|infosys.com
Tata Consultancy Services|tcs.com
Wipro|wipro.com
HCLTech|hcltech.com
Kainos|kainos.com
Softcat|softcat.com
Computacenter|computacenter.com
NCC Group|nccgroup.com
CGI|cgi.com
Fujitsu|fujitsu.com
NTT Data|nttdata.com
Thoughtworks|thoughtworks.com
Endava|endava.com
Sopra Steria|soprasteria.com
Atos|atos.net
GitHub|github.com
GitLab|gitlab.com
Elastic|elastic.co
MongoDB|mongodb.com
Twilio|twilio.com
Okta|okta.com
CrowdStrike|crowdstrike.com
Palo Alto Networks|paloaltonetworks.com
# consulting, accountancy, economics, marketing
Accenture|accenture.com
LEK Consulting|lek.com
Kearney|kearney.com
Roland Berger|rolandberger.com
FTI Consulting|fticonsulting.com
Alvarez & Marsal|alvarezandmarsal.com
Teneo|teneo.com
Kroll|kroll.com
Grant Thornton|grantthornton.co.uk
BDO|bdo.co.uk
RSM|rsmuk.com
Forvis Mazars|forvismazars.com
Baker Tilly|bakertilly.co.uk
Frontier Economics|frontier-economics.com
Oxera|oxera.com
Cornerstone Research|cornerstone.com
Charles River Associates|crai.com
Analysis Group|analysisgroup.com
NERA|nera.com
Brattle|brattle.com
Compass Lexecon|compasslexecon.com
Simon-Kucher|simon-kucher.com
Ipsos|ipsos.com
Kantar|kantar.com
YouGov|yougov.com
WPP|wpp.com
Ogilvy|ogilvy.com
Publicis|publicisgroupe.com
Omnicom|omc.com
Dentsu|dentsu.com
Havas|havas.com
# law
Hogan Lovells|hoganlovells.com
Norton Rose Fulbright|nortonrosefulbright.com
Pinsent Masons|pinsentmasons.com
Eversheds Sutherland|eversheds-sutherland.com
DLA Piper|dlapiper.com
CMS|cms.law
Ashurst|ashurst.com
Latham & Watkins|lw.com
Kirkland & Ellis|kirkland.com
Skadden|skadden.com
Sidley Austin|sidley.com
Simpson Thacher|stblaw.com
Weil|weil.com
Cooley|cooley.com
Travers Smith|traverssmith.com
Macfarlanes|macfarlanes.com
Stephenson Harwood|shlegal.com
Simmons & Simmons|simmons-simmons.com
Taylor Wessing|taylorwessing.com
Osborne Clarke|osborneclarke.com
Shoosmiths|shoosmiths.com
Irwin Mitchell|irwinmitchell.com
Bird & Bird|twobirds.com
Mishcon de Reya|mishcon.com
# defence, aerospace, engineering and energy
Babcock|babcockinternational.com
QinetiQ|qinetiq.com
Leonardo|leonardo.com
Thales|thalesgroup.com
MBDA|mbda-systems.com
Lockheed Martin|lockheedmartin.com
Northrop Grumman|northropgrumman.com
RTX|rtx.com
Boeing|boeing.com
GKN Aerospace|gknaerospace.com
Airbus|airbus.com
Safran|safran-group.com
GCHQ|gchq-careers.co.uk
National Grid|nationalgrid.com
Octopus Energy|octopus.energy
EDF|edfenergy.com
Centrica|centrica.com
SSE|sse.com
ScottishPower|scottishpower.com
Orsted|orsted.com
TotalEnergies|totalenergies.com
Equinor|equinor.com
ExxonMobil|exxonmobil.com
BHP|bhp.com
Anglo American|angloamerican.com
Glencore|glencore.com
Johnson Matthey|matthey.com
Croda|croda.com
INEOS|ineos.com
BASF|basf.com
Arup|arup.com
AtkinsRealis|atkinsrealis.com
Jacobs|jacobs.com
Mott MacDonald|mottmac.com
Buro Happold|burohappold.com
Foster + Partners|fosterandpartners.com
Zaha Hadid Architects|zaha-hadid.com
Kier|kier.co.uk
Balfour Beatty|balfourbeatty.com
Laing O'Rourke|laingorourke.com
Skanska|skanska.co.uk
Mace|macegroup.com
Costain|costain.com
Morgan Sindall|morgansindall.com
Taylor Wimpey|taylorwimpey.co.uk
Barratt|barrattdevelopments.co.uk
Persimmon|persimmonhomes.com
Berkeley Group|berkeleygroup.co.uk
Savills|savills.co.uk
Knight Frank|knightfrank.com
JLL|jll.com
CBRE|cbre.com
Cushman & Wakefield|cushmanwakefield.com
Colliers|colliers.com
Landsec|landsec.com
British Land|britishland.com
Grosvenor|grosvenor.com
# consumer, retail, travel, automotive
Procter & Gamble|pg.com
Nestle|nestle.com
Mondelez|mondelezinternational.com
Mars|mars.com
PepsiCo|pepsico.com
Coca-Cola|coca-colacompany.com
Diageo|diageo.com
Heineken|theheinekencompany.com
Reckitt|reckitt.com
Haleon|haleon.com
L'Oreal|loreal.com
Burberry|burberryplc.com
Primark|primark.com
ASOS|asos.com
Next|nextplc.co.uk
Marks & Spencer|marksandspencer.com
Tesco|tescoplc.com
Sainsbury's|sainsburys.co.uk
John Lewis Partnership|jlpjobs.com
Ocado|ocadogroup.com
Aldi|aldirecruitment.co.uk
Lidl|lidl.co.uk
JD Sports|jdplc.com
Kingfisher|kingfisher.com
Dyson|dyson.com
Rightmove|rightmove.co.uk
Auto Trader|autotrader.co.uk
Deliveroo|deliveroo.co.uk
Just Eat Takeaway|justeattakeaway.com
easyJet|easyjet.com
British Airways|britishairways.com
Virgin Atlantic|virginatlantic.com
Ryanair|ryanair.com
TUI|tuigroup.com
Heathrow|heathrow.com
Network Rail|networkrail.co.uk
Transport for London|tfl.gov.uk
Ford|ford.com
BMW|bmwgroup.com
Mercedes-Benz|mercedes-benz.com
Volkswagen|volkswagen-group.com
McLaren|mclaren.com
Aston Martin|astonmartin.com
Bentley|bentleymotors.com
# health, pharma and life sciences
Pfizer|pfizer.com
Novartis|novartis.com
Roche|roche.com
Sanofi|sanofi.com
Novo Nordisk|novonordisk.com
Bayer|bayer.com
MSD|msd.com
Johnson & Johnson|jnj.com
AbbVie|abbvie.com
Takeda|takeda.com
Eli Lilly|lilly.com
Bristol Myers Squibb|bms.com
Moderna|modernatx.com
Oxford Nanopore|nanoporetech.com
Smith+Nephew|smith-nephew.com
Medtronic|medtronic.com
# media, publishing and charities
BBC|bbc.co.uk
ITV|itvplc.com
Channel 4|channel4.com
Disney|disney.com
Universal Music|universalmusic.com
Sony|sony.com
Financial Times|ft.com
The Economist|economist.com
Pearson|pearson.com
RELX|relx.com
Wiley|wiley.com
Springer Nature|springernature.com
Informa|informa.com
Penguin Random House|penguinrandomhouse.com
HarperCollins|harpercollins.com
Hachette|hachette.co.uk
Wellcome|wellcome.org
Cancer Research UK|cancerresearchuk.org
Oxfam|oxfam.org.uk
Save the Children|savethechildren.org.uk
British Red Cross|redcross.org.uk
UNICEF UK|unicef.org.uk
WWF|wwf.org.uk
Teach First|teachfirst.org.uk
NHS|nhs.uk
Metropolitan Police|met.police.uk
"""
_SITES += [(n.strip(), [d.strip() for d in ds.split(",")]) for n, ds in (ln.split("|", 1) for ln in _MORE.splitlines() if ln.strip() and not ln.startswith("#"))]


def key(name: str) -> str:
    text = re.sub(r"\b(plc|ltd|limited|llp|inc|group|the|uk|international|and)\b|&", " ", (name or "").lower())
    return re.sub(r"[^a-z0-9]+", "", text)


CURATED: dict[str, list[str]] = {}
for _n, _d in _SITES:  # a name listed twice (aliases) keeps every address
    CURATED.setdefault(key(_n), [])
    CURATED[key(_n)] += [x for x in _d if x not in CURATED[key(_n)]]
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
