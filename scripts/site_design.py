"""Public presentation only: two industry desks, a shared masthead and sourced term explanations.

Original editorial category and provenance are preserved in data/articles.json.
"""
from __future__ import annotations
import html
import re

# Shared, attributed London imagery. Editorial decoration, never an event photo.
WESTMINSTER_PHOTO="https://upload.wikimedia.org/wikipedia/commons/f/fc/Big_Ben_after_sunset.jpg"
WESTMINSTER_CREDIT="hozinja / Wikimedia Commons · CC BY 2.0"
WESTMINSTER_CREDIT_URL="https://commons.wikimedia.org/wiki/File:Big_Ben_after_sunset.jpg"
ST_PAULS_PHOTO="https://upload.wikimedia.org/wikipedia/commons/thumb/7/70/St_Paul%27s_Cathedral_from_Tate_Modern_2018-01-31.jpg/960px-St_Paul%27s_Cathedral_from_Tate_Modern_2018-01-31.jpg"
ST_PAULS_CREDIT="Colin / Wikimedia Commons · CC BY-SA"
ST_PAULS_CREDIT_URL="https://commons.wikimedia.org/wiki/File:St_Paul%27s_Cathedral_from_Tate_Modern_2018-01-31.jpg"
CITY_PHOTO="https://upload.wikimedia.org/wikipedia/commons/thumb/6/6e/Skyline_of_London_in_September_2024.jpg/960px-Skyline_of_London_in_September_2024.jpg"
CITY_CREDIT="Choinowski / Wikimedia Commons · CC BY-SA 4.0"
CITY_CREDIT_URL="https://commons.wikimedia.org/wiki/File:Skyline_of_London_in_September_2024.jpg"

INSURANCE_PHOTO=ST_PAULS_PHOTO
BANK_PHOTO="https://upload.wikimedia.org/wikipedia/commons/thumb/f/f5/Banco_de_Inglaterra%2C_Londres%2C_Inglaterra%2C_2014-08-11%2C_DD_141_%28cropped%29.JPG/960px-Banco_de_Inglaterra%2C_Londres%2C_Inglaterra%2C_2014-08-11%2C_DD_141_%28cropped%29.JPG"
BANK_CREDIT="Diego Delso, delso.photo · CC BY-SA"
BANK_CREDIT_URL="https://commons.wikimedia.org/wiki/File:Banco_de_Inglaterra,_Londres,_Inglaterra,_2014-08-11,_DD_141_(cropped).JPG"
LLOYDS_CREDIT_URL="https://www.lloyds.com/insights/media-centre/photo-gallery"

# Verified reusable context photographs. Never claim that a historical building
# photograph shows the current news event; always credit the photographer.
LLOYDS_BUILDING_PHOTO="https://upload.wikimedia.org/wikipedia/commons/d/d3/LloydsOfLondon.JPG"
LLOYDS_BUILDING_CREDIT="Atak Kara / Wikimedia Commons · CC BY 3.0"
LLOYDS_BUILDING_CREDIT_URL="https://commons.wikimedia.org/wiki/File:LloydsOfLondon.JPG"

def home_photo_for(article):
    """A source-credited illustrative setting, not a purported event photograph.

    For imagery tied to an actual development, the newsroom would need an
    independently licensed/verified photo. Do not borrow publisher images.
    """
    title=str(article.get("title","")).lower()
    # Clearly labelled historical setting photography, not an image of this
    # publication date's reported event.
    if desk_for(article)=="Insurance" and re.search(r"\b(?:flood|storm|weather|climate[- ]related)\w*\b",title):
        image=("https://commons.wikimedia.org/wiki/Special:FilePath/Flooded_houses,_Chertsey_(geograph_3812479).jpg?width=1280",
               "Flooded houses in Chertsey in 2014",
               "Alan Hunt / Geograph · CC BY-SA 2.0",
               "https://commons.wikimedia.org/wiki/File:Flooded_houses,_Chertsey_(geograph_3812479).jpg")
    elif re.search(r"\b(?:fca|bank of england|interest rate|lending|bank|savings plan|mortgage)\b",title):
        image=(BANK_PHOTO,"The Bank of England in London",BANK_CREDIT,BANK_CREDIT_URL)
    elif re.search(r"\b(?:chancellor|budget|parliament|treasury|government|tax)\b",title):
        image=(WESTMINSTER_PHOTO,"The Palace of Westminster in London",WESTMINSTER_CREDIT,WESTMINSTER_CREDIT_URL)
    elif re.search(r"\b(?:reinsur|underwriting|lloyd|broker)\w*\b",title):
        image=(LLOYDS_BUILDING_PHOTO,"The Lloyd's building in London",LLOYDS_BUILDING_CREDIT,LLOYDS_BUILDING_CREDIT_URL)
    elif re.search(r"\b(?:insurance|insurer|pension|claims?|annuit|protection)\w*\b",title):
        image=(ST_PAULS_PHOTO,"St Paul's Cathedral and London's financial district",ST_PAULS_CREDIT,ST_PAULS_CREDIT_URL)
    else:
        image=(CITY_PHOTO,"The City of London skyline",CITY_CREDIT,CITY_CREDIT_URL)
    src,alt,credit,url=image
    return {"src":src,"alt":alt+" — illustrative, not the reported event",
            "credit":credit,"credit_url":url}

INSURANCE_TERMS=r"\b(?:insur\w*|underwrit\w*|reinsur\w*|broker\w*|mga|claims?|premium\w*|protection|annuit\w*|solvency|pension provider|standard life|gwp)\b"
BANK_TERMS=r"\b(?:bank\w*|lending|mortgage\w*|deposits?|interest rates?|building societ\w*|payments?|liquidit\w*|capital|asset management|wealth|market\w*|credit|borrow\w*)\b"

def desk_for(a):
    raw=str(a.get("category","")).lower()
    title = str(a.get("title", ""))
    if re.search(r"(?i)\b(?:actuarial regulation|regulation of actuaries|regulation of the actuarial profession)\b", title):
        return "Insurance"
    if raw in {"insurance","brokers"}:return "Insurance"
    # Correct source-labelled cyber insurance in public presentation only.
    if (raw=="banking" and "insurancebusinessmag.com/uk/news/" in str(a.get("url","")).lower()
            and re.search(r"(?i)\b(?:insur\w*|cyber polic\w*|broker\w*|underwrit\w*)\b",str(a.get("title","")))
            and not re.search(r"(?i)\b(?:bank\w*|mortgage\w*|lender\w*)\b",str(a.get("title","")))):
        return "Insurance"
    # Presentation-only correction for a cyber insurance broker/underwriting
    # report that the writing model labelled Banking. The signed record is
    # unchanged; a general business continuity report is not a banking story.
    source_url=str(a.get("url","")).lower()
    headings=" ".join(str(row[0]) for row in a.get("blocks",[]) if isinstance(row,(list,tuple)) and row)
    if (raw=="banking" and "insurancebusinessmag.com/uk/news/cyber/" in source_url
            and re.search(r"implications for insurers and brokers",headings,re.I)
            and not re.search(r"\b(?:bank|lender|mortgage|deposits|interest rates?)\b",str(a.get("title","")),re.I)):
        return "Insurance"
    if raw in {"banking","wealth"}:return "Banking"
    t_ins=bool(re.search(INSURANCE_TERMS,title,re.I))
    t_bank=bool(re.search(BANK_TERMS,title,re.I))
    if t_ins and not t_bank:return "Insurance"
    if t_bank and not t_ins:return "Banking"
    if raw=="pensions":
        return "Insurance" if re.search(r"(?i)annuity|life insurer|pension provider|workplace pension|protection",title) else "Banking"
    if t_ins and t_bank:
        return "Insurance" if re.search(r"(?i)insur\w*|broker\w*|underwrit\w*|mga",title[:95]) else "Banking"
    details=str(a.get("short",""))[:500]
    return "Insurance" if re.search(INSURANCE_TERMS,details,re.I) and not re.search(BANK_TERMS,details,re.I) else "Banking"

def source_desk(item):
    """Route new stories from the source headline's subject instead of feed branding."""
    title = item.get('title', '')
    insurance = re.search(r'(?i)\b(?:insurance|insurers?|reinsur\w*|underwrit\w*|policyholders?|syndicates?|annuit\w*|actuarial regulation)\b', title)
    banking = re.search(r'(?i)\b(?:banking|banks?|mortgages?|lenders?|loans?|deposits?|building society|investment trusts?|asset managers?)\b', title)
    if insurance and not banking:
        return 'Insurance'
    if banking and not insurance:
        return 'Banking'
    return desk_for(item)


# A deliberately small editorial dictionary. Only unfamiliar financial-service
# terms which actually occur in the story merit a glossary entry. Ordinary words
# (premium, customer, profit, policy, VAT) are not jargon by default.
READER_JARGON=(
 ("ceding commission","The share of premium a reinsurer allows the insurer to retain towards selling and running the original business."),
 ("cedent","An insurer that transfers part of a risk to another insurer through reinsurance."),
 ("adverse development cover","Reinsurance protecting against claims on earlier underwriting years becoming more expensive than expected, subject to its terms."),
 ("unfunded credit protection","A promise by a protection provider to compensate a lender for certain credit losses without putting the full amount into a funded account upfront."),
 ("IFRS 17","International accounting rules governing how insurers report insurance contracts in their financial statements."),
 ("Basel 3.1","Changes to banking capital rules that affect how banks measure risks and the capital they must hold."),
 ("combined ratio","An insurer's claims and relevant expenses as a percentage of earned premiums. Below 100% generally means an underwriting profit."),
 ("loss ratio","Claims costs compared with earned insurance premiums for a stated period."),
 ("syndicate","At Lloyd's, a group of members whose capital backs insurance risks, operated by a managing agent."),
 ("managing agent","A firm responsible for managing and underwriting business for a Lloyd's syndicate."),
 ("proportional reinsurance","Reinsurance in which the insurer and reinsurer share premiums and losses in agreed proportions."),
 ("reinsurance","Insurance that insurers buy to transfer part of their own claims exposure."),
 ("underwriting","Assessing a risk and deciding whether to provide insurance, at what price and on which terms."),
 ("business interruption","Loss of income or extra operating costs arising from disruption; insurance responds only when the policy's specific conditions are met."),
 ("political risk insurance","Cover for certain losses linked to political events or government actions, depending on the policy."),
 ("trade credit insurance","Cover that can protect a business if an eligible customer fails to pay an insured trade debt."),
 ("professional indemnity","Insurance for certain claims arising from mistakes or negligence in professional services, subject to policy terms."),
 ("delegated authority","Permission given by an insurer to another firm to make specified insurance decisions on its behalf."),
 ("capital buffer","Additional capital held to help absorb unexpected losses."),
 ("ring-fencing","Rules that separate certain large UK banks' core retail banking operations from some other activities."),
 ("fiscal headroom","The forecast margin a government has against its own borrowing or debt rules."),
 ("basis points","A way of measuring interest-rate movements: 100 basis points equal one percentage point."),
 ("persistency","The share of insurance policies that remain in force over a defined period."),
 ("annuity","A product that provides regular income, often during retirement."),
 ("FUMA","Funds under management and administration: the value of client assets a business manages or administers."),
 ("APE","Annual premium equivalent: an insurance sales measure combining recurring premiums with part of single premiums."),
 ("GWP","Gross written premium: the value of insurance premiums written before reinsurance deductions."),
 ("MGA","Managing general agent: an intermediary with authority from an insurer to perform specified underwriting tasks."),
 ("PRA","Prudential Regulation Authority: the Bank of England body supervising the financial resilience of major banks and insurers."),
 ("FCA","Financial Conduct Authority: the UK regulator responsible for how regulated financial firms and markets operate."),
)

# If the text has already supplied a correct long-form explanation of an
# acronym, a second definition is unnecessary. Company initials are not jargon.
EXPANDED_ACRONYMS={
 "FCA":"Financial Conduct Authority",
 "PRA":"Prudential Regulation Authority",
 "MGA":"managing general agent",
 "GWP":"gross written premium",
 "APE":"annual premium equivalent",
 "FUMA":"funds under management and administration",
}

def terms_for(a,limit=3):
    """Explain real technical vocabulary encountered in this article, not filler.

    This deterministic registry is shared by the standalone article and the
    homepage reading view via the published display_glossary field.
    """
    if limit<1:return []
    combined=" ".join([str(a.get("title",""))]+[
        str(block[0])+" "+str(block[1])
        for block in a.get("blocks",[]) if isinstance(block,(list,tuple)) and len(block)==2
    ])
    found=[]
    for term,definition in READER_JARGON:
        pattern=r"(?<!\w)"+re.escape(term)+(r"(?:s|es)?" if not term[-1].isdigit() and term not in EXPANDED_ACRONYMS else "")+r"(?!\w)"
        flags=0 if term in EXPANDED_ACRONYMS else re.I
        match=re.search(pattern,combined,flags)
        if not match:continue
        if term in EXPANDED_ACRONYMS and re.search(re.escape(EXPANDED_ACRONYMS[term]),combined,re.I):
            continue
        found.append((match.start(),len(term),term,definition))
    # A harder term or phrase takes precedence on ties; display in reading
    # order, not dictionary order. No jargon present means no glossary.
    found.sort(key=lambda item:(item[0],-item[1]))
    selected=[]
    for start, length, term, meaning in found:
        if any(a<=start<a+b for a,b,_,__ in selected):
            continue  # e.g. reinsurance inside proportional reinsurance
        selected.append((start,length,term,meaning))
        if len(selected)>=limit:
            break
    return [[term,meaning] for _,__,term,meaning in selected]

def credit(section):
    if section=="Insurance":
        return 'Photograph: <a href="'+ST_PAULS_CREDIT_URL+'" target="_blank" rel="noopener noreferrer">'+ST_PAULS_CREDIT+'</a> · sector illustration, not event evidence'
    return 'Photograph: <a href="'+BANK_CREDIT_URL+'" target="_blank" rel="noopener noreferrer">'+BANK_CREDIT+'</a> · sector illustration, not event evidence'

def visual(section,*,css_class="tb-article-visual"):
    src=INSURANCE_PHOTO if section=="Insurance" else BANK_PHOTO
    alt="St Paul's Cathedral and the City of London" if section=="Insurance" else "The Bank of England building in London"
    return '<figure class="'+css_class+'"><img src="'+html.escape(src,quote=True)+'" alt="'+alt+'" loading="lazy" decoding="async"><figcaption>'+credit(section)+'</figcaption></figure>'

def header(prefix="",active="",with_controls=False):
    nav="".join('<a href="'+prefix+target+'"'+(' aria-current="page"' if active==name else '')+'>'+name+'</a>' for name,target in (("Home","index.html"),("Insurance","insurance.html"),("Banking","banking.html"),("About","about.html")))
    controls=('<button id="search-toggle" aria-label="Search articles" title="Search articles" type="button"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m16 16 5 5"/></svg></button><button hidden id="saved-toggle" type="button">Saved <span id="saved-number">0</span></button>' if with_controls else '<button type="button" class="tb-nav-search" title="Search all reports" aria-label="Search all reports" onclick="location.href=&quot;'+prefix+'search.html?search=1&quot;"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m16 16 5 5"/></svg></button>')
    return ('<header class="tb-header"><div class="tb-utility"><div class="tb-utility-inner"><span><i class="tb-utility-marker"></i> THE UK INSURANCE &amp; BANKING DESK</span><span id="edition-date">INDEPENDENT UK NEWS</span></div></div>'
    '<div class="tb-mast"><div class="tb-brand"><a class="tb-logo" href="'+prefix+'index.html"'+(' id="logo"' if with_controls else '')+'>THE FINANCIAL EDITION<span>.</span></a><p class="tb-tag">INSURANCE AND BANKING, CLEARLY EXPLAINED.</p></div></div>'
    '<nav class="tb-nav tb-section-nav" aria-label="Primary navigation">'+nav+controls+'</nav><div class="tb-divider"></div><span id="freshness" hidden></span></header>')

def footer(prefix="",with_controls=False):
    items=('<button id="footer-about" hidden type="button">About</button><a id="footer-top" href="#home">Back to top ↑</a>' if with_controls else '<a href="'+prefix+'index.html">Back to the latest ↑</a>')
    return '<footer class="tb-footer"><div class="tb-footer-inner"><div><a class="tb-footer-logo" href="'+prefix+'index.html">THE FINANCIAL EDITION<span>.</span></a><p>Insurance and banking, clearly explained. Not financial advice.</p></div><div class="tb-footer-links"><a href="'+prefix+'archive.html">Earlier reports</a><a href="'+prefix+'about.html">About &amp; corrections</a><a href="'+prefix+'privacy.html">Privacy</a>'+items+'</div></div></footer>'
