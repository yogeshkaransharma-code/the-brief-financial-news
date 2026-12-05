"""Validate the artifact's edition isolation, full archive and readable story pages."""
import html
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from same_day_policy import published_same_day,source_issued_today
from home_reporting import homepage_articles, DESK_DAYS
from build_public import story_href, legacy_story_href
ROOT=Path(__file__).resolve().parents[1]

def verify_story_sections(article, story):
    """Check the complete rendered reporting, not its incidental paragraph tags.

    Source blocks may contain blank lines. The renderer correctly turns those
    into multiple <p> elements; a whole-block HTML substring comparison would
    reject intact reporting and prevent every subsequent deployment.
    """
    identifier=article['id']
    marker='<div class="article-body">'
    assert marker in story, f'{identifier}: article body missing'
    body=story.split(marker,1)[1].split('</div>',1)[0]
    assert body.lstrip().startswith('<h2 id="report-section-1">'), f'{identifier}: first report section missing'
    sections=re.findall(
        r'<h2 id="report-section-(\d+)">(.*?)</h2>(.*?)(?=<h2 id="report-section-\d+">|\Z)',
        body, flags=re.S
    )
    assert len(sections)==len(article['blocks']), f'{identifier}: report section count differs from source'
    for index, ((heading, source_text), (number, rendered_heading, rendered_text)) in enumerate(
        zip(article['blocks'], sections), start=1
    ):
        assert int(number)==index, f'{identifier}: report section numbering changed at {index}'
        assert rendered_heading==html.escape(str(heading),quote=True), f'{identifier}: heading changed at section {index}'
        paragraphs=re.findall(r'<p>(.*?)</p>', rendered_text, flags=re.S)
        remaining=re.sub(r'<p>.*?</p>', '', rendered_text, flags=re.S)
        assert not remaining.strip(), f'{identifier}: unexpected content outside paragraphs at section {index}'
        assert all('<' not in part and '>' not in part for part in paragraphs), (
            f'{identifier}: unescaped markup inside paragraph at section {index}'
        )
        expected=' '.join(str(source_text).split())
        actual=' '.join(' '.join(html.unescape(part).split()) for part in paragraphs).strip()
        assert actual==expected, f'{identifier}: report text differs from source at section {index}'



def verify_desk_story_links(page, selected, section):
    """Validate article identities rather than ambiguous headline substrings.

    Two articles may share a headline, and an old short headline can occur as
    part of a newer one. Only article URLs prove which records a desk displays.
    """
    displayed=re.findall(r'<h2><a href="(story/[^"]+\.html)">', page)
    expected=[story_href(article) for article in selected]
    assert displayed==expected, f'{section}: desk article links differ from selected records'

def verify():
    public=ROOT/'public'
    all_articles=json.loads((ROOT/'data/articles.json').read_text())
    from build_public import valid_articles
    canonical = valid_articles()
    assert len(all_articles)>=len(canonical), 'Signed archive ledger was modified'
    edition=json.loads((public/'data/articles.json').read_text())
    archive=json.loads((public/'data/archive.json').read_text())
    expected, showing_earlier = homepage_articles(canonical)
    assert {x['id'] for x in edition}=={x['id'] for x in expected}, 'Homepage reporting differs from dated source selection'
    assert {x['id'] for x in archive}=={x['id'] for x in canonical},'Historical articles lost'
    home=(public/'index.html').read_text();archive_html=(public/'archive.html').read_text()
    search_html=(public/'search.html').read_text()
    from reader_experience import lead_article, other_briefs
    from reader_analytics import token_from_env, BEACON_URL
    assert (public/'privacy.html').is_file(), 'Privacy page missing'
    privacy=(public/'privacy.html').read_text(encoding='utf-8')
    assert 'Cloudflare Web Analytics' in privacy and 'About and corrections page' in privacy
    assert 'href="privacy.html"' in home, 'Footer has no readable privacy link'
    assert 'rankHighlights(originals)[0]' in home, 'Client-side homepage ignores UK-focused lead'
    # Single-pass original reports can legitimately have one substantive body section.
    # A stricter browser-only requirement silently hides published articles.
    assert 'Array.isArray(x.blocks)&&x.blocks.length>=1&&(currentDayArticle(x)||recentArticle(x))' in home, 'Homepage drops recent single-section reporting'
    assert 'return sortItems(accepted.filter(recentArticle));' in home, 'Hydrated homepage hides older reports whenever today has news'
    assert "age<7&&source<=published" in home, 'Browser does not use seven publication dates'
    assert 'Banking and insurance developments from the last 7 days' in home, 'Homepage display window not disclosed'
    assert 'eligibleBriefs.slice(0,4)' in home, 'Client-side 60-second digest must support four useful developments'
    assert '60-second Briefing' in home and 'Latest reporting' in home, 'Approved reader-facing headings missing'
    assert 'tb-section-nav' in home and home.count('<nav class="tb-nav tb-section-nav"')==1, 'Homepage must have one primary section ribbon'
    assert 'tb-sector-visuals' not in home and 'tb-intro-band' not in home, 'Duplicate desk panels remain on homepage'
    assert 'id="briefing-tabs"' not in home and 'id="chips"' not in home, 'Duplicate Insurance and Banking filters remain'
    assert 'class="news-photo"' not in home, 'Repeated generic photography still dominates the article feed'
    assert 'tb-lead-art' in home and 'tb-report-art' in home, 'Curated homepage photography is missing'
    # The homepage embeds JavaScript templates as well as pre-rendered HTML.
    # Count only the actual server-rendered DOM, not strings in the script.
    rendered=home.split('<script type="application/json" id="curated-data"',1)[0]
    if edition:
        assert rendered.count('class="tb-lead-art"')==1, 'Exactly one lead illustration must be present'
        assert rendered.count('class="tb-report-art"')==min(4,len(edition)-1), 'First four supporting reports need selective credited photography'
        assert 'not the news event' in rendered and 'commons.wikimedia.org' in rendered, 'Illustration disclosure or credits missing'
    else:
        assert 'Today’s lead report is still being prepared' in rendered, 'Empty edition must disclose no verified news'
        assert 'class="tb-lead-art"' in rendered and 'not today’s news event' in rendered, 'Quiet editions need credited non-event cover photography'
    assert 'href="insurance.html"' in home and 'href="banking.html"' in home, 'Primary desk navigation missing'
    assert '<select id="order"' in home, 'Reader cannot sort Latest Reporting'
    assert 'id="site-search-form" action="search.html" method="get"' in home, 'Homepage search is not linked to entire archive'
    assert 'name="q"' in home and 'type="submit" class="search-submit"' in home, 'Search form cannot be submitted'
    assert 'data-search="' in archive_html and 'params.get(\'q\')' in archive_html, 'Archive does not index article text or accept search queries'
    assert 'id="archive-empty"' in archive_html and 'id="archive-empty"' in search_html, 'Search has no empty-state message'
    assert 'data-search="' in search_html and 'Search reports.' in search_html and 'params.get(\'q\')' in search_html, 'Search results page missing searchable articles or query handling'
    assert home.index('<nav class="tb-nav tb-section-nav"') < home.index('<section class="top-layout"') < home.index('<section id="latest"') < home.index('<section id="context"'), 'Reader journey is out of order'
    assert 'if(resetDesk)resetDesk.addEventListener' in (ROOT/'scripts/build_public.py').read_text(), 'Quiet desks bind a missing reset button'

    # HTML builds can pass while the inline homepage script has a parse error.
    # GitHub-hosted CI has Node; locally the check is skipped if unavailable.
    node=shutil.which('node')
    if node:
        scripts=re.findall(r'<script([^>]*)>(.*?)</script>', home, flags=re.S|re.I)
        with tempfile.TemporaryDirectory() as tmp:
            for i,(attrs,source) in enumerate(scripts):
                if re.search(r'type\s*=\s*["\'][^"\']*json',attrs,re.I) or not source.strip():continue
                path=Path(tmp)/(f'home-{i}.js')
                path.write_text(source,encoding='utf-8')
                result=subprocess.run([node,'--check',str(path)],capture_output=True,text=True)
                assert result.returncode==0, 'Invalid homepage JavaScript: '+result.stderr[:1800]

    # One navigation system leads into the cover, reporting and learning.
    markers=['<nav class="tb-nav tb-section-nav"', '<section class="top-layout"',
             '<section id="latest" class="news-section"', '<section id="context" class="understand"']
    positions=[home.index(marker) for marker in markers]
    assert positions==sorted(positions), 'Approved homepage reading order changed'
    today_list=expected
    front_lead=lead_article(today_list)
    if showing_earlier: assert 'EARLIER REPORT' in rendered, 'Earlier report promoted without a source-date label'
    manifest = json.loads((public / 'data/build.json').read_text())
    assert manifest['lead_article'] == (story_href(front_lead) if front_lead else None), 'Watchdog lead differs from cover'
    if front_lead:
        from html import escape
        hero=home.split('<article id="lead-story"',1)[1].split('</article>',1)[0]
        assert escape(front_lead['title'],quote=True) in hero, 'Lead has not followed UK relevance ranking'
        if len(today_list)>1:
            briefing=home.split('<div id="briefing-stories" class="briefing-stories">',1)[1].split('<a href="#latest"',1)[0]
            assert escape(front_lead['title'],quote=True) not in briefing, 'Lead repeated in 60-second brief'
    assert 'data-desk="' in home, 'Sector cues missing from news rows'
    # Today's date belongs to the edition header; avoid repeating identical
    # source/publication calendar dates on every card or lead.
    assert 'Original news:' not in home and 'The Financial Edition published:' not in home, 'Repeated date metadata on homepage'
    assert 'class="date-separator"' not in home, 'Daily edition contains duplicate day header'
    assert "$('edition-date').textContent=d.toLocaleDateString" not in home, 'Masthead reintroduces daily date'
    assert 'id="issue-date"' in home, 'Edition must retain one readable date'
    for a in canonical:
        story=(public/'story'/(story_href(a).split('/',1)[1])).read_text(encoding='utf-8')
        from same_day_policy import original_date, date_in_uk
        byline=story.split('<div class="meta">',1)[1].split('</div>',1)[0]
        if original_date(a)==date_in_uk(a['published_at']):
            assert byline.count(original_date(a).strftime('%-d %B %Y'))==1, 'Story repeats identical day'
            assert 'Source:' not in byline and 'The Financial Edition:' not in byline, 'Same-day publication doubles byline'
        else:
            assert 'Source:' in byline and 'The Financial Edition:' in byline, 'Different source/publication dates hidden'

    # If the publication promises a concrete, separately drafted practical
    # takeaway, the reader must actually see it on the public article page.
    for item in archive:
        context=(item.get('reader_takeaway') or '').strip()
        if not context:
            continue
        rendered_story=(public / story_href(item)).read_text(encoding='utf-8')
        assert '<h2 id="article-why">Why it matters</h2>' in rendered_story, 'Grounded practical explanation not displayed'
        assert html.escape(context, quote=True) in rendered_story, 'Reader takeaway differs from approved context'

    # News must read as one continuous piece: substantive reporting,
    # evidence-grounded practical context, selective jargon, then attribution.
    from site_design import terms_for
    for item in archive:
        story=(public / story_href(item)).read_text(encoding='utf-8')
        main=story.split('<div class="tb-story-main">',1)[1].split('</div><aside class="tb-story-aside"',1)[0]
        aside=story.split('<aside class="tb-story-aside"',1)[1]
        body_pos=main.index('<div class="article-body">')
        source_pos=main.index('class="source tb-source-evidence"')
        assert body_pos<source_pos, 'Original source interrupts the reporting'
        assert 'class="tb-uk-context"' not in aside, 'Why it matters has drifted back into the sidebar'
        context_pos=main.find('class="tb-uk-context"')
        glossary_pos=main.find('class="tb-glossary"')
        if (item.get('reader_takeaway') or '').strip():
            assert body_pos<context_pos<source_pos, 'Practical meaning is outside the article reading order'
        elif context_pos>=0:
            raise AssertionError('Unsupported practical context shown without a grounded takeaway')
        if glossary_pos>=0:
            assert body_pos<glossary_pos<source_pos, 'Jargon glossary must precede the original source'
            if context_pos>=0:
                assert context_pos<glossary_pos, 'Glossary interrupts the article before its meaning'
        assert item.get('display_glossary',[])==terms_for(item), 'Unrelated or stale glossary terms displayed'
    assert 'aria-labelledby="reader-why"' in home, 'Homepage reading view lacks inline practical explanation'
    assert 'aria-labelledby="reader-jargon"' in home, 'Homepage reading view lacks a selective glossary'

    token=token_from_env()
    pages=list(public.rglob('*.html'))
    if token:
        assert pages and all(page.read_text().count(BEACON_URL)==1 for page in pages), 'Analytics beacon missing from a page'
    else:
        assert all(BEACON_URL not in page.read_text() for page in pages), 'Unexpected analytics beacon before owner setup'
    from xml.etree import ElementTree as ET
    from seo_metadata import BASE
    sitemap = public / 'sitemap.xml'
    assert sitemap.is_file(), 'Missing public sitemap'
    assert (public/'robots.txt').is_file() and BASE+'sitemap.xml' in (public/'robots.txt').read_text(), 'Missing sitemap discovery hint'
    root = ET.parse(sitemap).getroot()
    urls = [node.text for node in root.findall('.//{http://www.sitemaps.org/schemas/sitemap/0.9}loc')]
    expected = {BASE, BASE+'about.html', BASE+'insurance.html', BASE+'banking.html',
                BASE+'archive.html', BASE+'search.html', BASE+'sources.html',BASE+'privacy.html'}
    expected.update(BASE+story_href(a) for a in canonical)
    expected.update(BASE+'edition/'+day+'.html' for day in {a['dateISO'] for a in canonical})
    assert set(urls)==expected and len(urls)==len(set(urls)), 'Sitemap routes do not match real pages'
    for uri in urls:
        assert uri.startswith(BASE), 'Wrong sitemap host'
        relative=uri.removeprefix(BASE) or 'index.html'
        document=(public/relative).read_text(encoding='utf-8')
        assert '<link rel="canonical" href="'+uri+'">' in document, 'Canonical mismatch: '+relative
        assert '<meta property="og:title"' in document, 'Missing readable share title: '+relative
    for a in canonical:
        document=(public/'story'/(story_href(a).split('/',1)[1])).read_text(encoding='utf-8')
        assert '"@type":"NewsArticle"' in document and '"citation":' in document, 'NewsArticle source metadata missing'
        legacy=(public/legacy_story_href(a)).read_text(encoding='utf-8')
        assert 'name="robots" content="noindex"' in legacy and story_href(a).split('/',1)[1] in legacy, 'Old link broken'
    current_home=re.sub(r'<section id="launch-edition".*?</section>','',home,flags=re.S)
    if 'id="launch-edition"' in home:
        assert 'Prepared retrospectively; actual publication times' in home
    assert 'insurance.html' in home and 'banking.html' in home
    assert 'status.html' not in home and 'hourly.html' not in home
    assert '<section id="context" class="understand" aria-label=' in home, 'New here section is absent/hidden'
    assert 'Explore 28 more explanations' in home, 'Explainer archive link missing'
    assert 'EXPLAINER_GROUPS.flatMap((group,groupIndex)' in home, 'Wider-industry explainers must be reachable'
    for a in canonical:
        escaped=html.escape(a['title'],quote=True)
        assert escaped in archive_html,'Archive headline absent'
        if a['id'] not in {x['id'] for x in edition}:assert escaped not in current_home,'Unselected headline leaked onto homepage'
        story=(public/'story'/(story_href(a).split('/',1)[1])).read_text()
        assert escaped in story and html.escape(a['url'],quote=True) in story
        assert '<main class="reader"><article>' in story
        if 'tb-article-visual' in story:
            assert 'sector illustration, not event evidence' in story, 'Illustrative image not clearly distinguished from reporting'
            assert '<figcaption>' in story and 'commons.wikimedia.org' in story, 'Illustrative image lacks licensing/attribution'
        verify_story_sections(a, story)
    if not edition:assert 'Today’s lead report is still being prepared' in home and 'Explore earlier reporting' in home, 'Empty edition must be truthful with a useful next action'
    assert not (public/'data/live.json').exists() and 'data/live.json' not in home
    assert not (public/'status.html').exists(), 'Internal newsroom dashboard accidentally published'
    assert not (public/'hourly.html').exists(), 'Duplicate hourly reading page was published'
    assert (public/'assets/site.css').is_file(), 'Shared burgundy stylesheet absent'
    assert (public/'about.html').is_file() and (public/'sources.html').is_file()
    assert 'tb-section-nav' in (public/'about.html').read_text(), 'About masthead differs from the publication'
    about=(public/'about.html').read_text(encoding='utf-8')
    assert 'THE FINANCIAL EDITION' in home and 'THE FINANCIAL EDITION' in about, 'New publication masthead missing'
    assert '<meta property="og:site_name" content="The Financial Edition">' in home, 'Social metadata still uses old name'
    assert 'THE BRIEF' not in home and 'THE BRIEF' not in about, 'Old masthead survived renaming'
    assert 'How we approach the news' in about and 'Working in insurance taught me' in about, 'Founder-led editorial purpose missing'
    assert 'Every article links to its original source' in about, 'Source attribution promise missing'
    assert 'automated writing system' not in about and 'AI-assisted' not in about, 'Technical workflow jargon returned to About page'
    assert 'sources.html#publication-method' in about, 'Publishing-method link missing'
    sources=(public/'sources.html').read_text(encoding='utf-8')
    assert 'id="publication-method"' in sources and 'without a separate human review' in sources, 'Accurate publication note missing'
    # A secure page must not pull scripts, stylesheets or images over plain HTTP.
    insecure_asset = re.compile(r"""<(?:img|script|link|iframe|source)\b[^>]*\b(?:src|href)\s*=\s*["']http://""", re.I)
    for page_path in public.rglob('*.html'):
        assert not insecure_asset.search(page_path.read_text(encoding='utf-8')), 'Insecure asset URL: ' + str(page_path)
    assert 'url(http://' not in (public/'assets/site.css').read_text(encoding='utf-8'), 'Insecure CSS resource'
    for section in ['Insurance','Banking']:
        path=public/(section.lower()+'.html')
        page=path.read_text(encoding='utf-8')
        assert '<h1>'+section+'.</h1>' in page
        assert 'class="tb-header"' in page and 'status.html' not in page
        assert 'tb-section-nav' in page and page.count('<nav class="tb-nav tb-section-nav"')==1, 'Desk does not share new masthead ribbon'
        matches, desk_earlier = homepage_articles(
            [a for a in archive if a['desk_section']==section],
            days=DESK_DAYS, limit=80
        )
        matched_ids={a['id'] for a in matches}
        older=[a for a in archive if a['desk_section']==section and a['id'] not in matched_ids]
        assert 'Reports published in the last 14 days' in page, 'Desk display window is missing'
        if desk_earlier:assert 'No new '+section.lower()+' reports today.' in page, 'Desk must be clear when quiet'
        verify_desk_story_links(page, matches, section)
        assert page.count('<article data-category=')==len(matches)
        assert 'tb-desk-edition-note' in page and 'Earlier editions' in page, 'Desk does not explain date separation'
        if not matches:
            assert ('No '+section.lower()+' reports from the last 14 days.') in page, 'Quiet desk has no honest empty state'
            assert 'id="tb-reset-desk"' not in page, 'No-news desk unexpectedly has a reset control'
        assert 'if(resetDesk)resetDesk.addEventListener' in page, 'Desk script might attach events to a missing reset button'

    for a in archive:
        assert a['desk_section'] in {'Insurance','Banking'}, 'Third public category leaked'
    cyber=next((a for a in archive if 'Specialist cyber policies extend cover' in a['title']),None)
    if cyber:assert cyber['desk_section']=='Insurance', 'Cyber story categorised as Banking'
    for a in edition:
        if a.get('display_glossary'):
            story=(public/'story'/(story_href(a).split('/',1)[1])).read_text()
            assert 'Jargon, explained</h2>' in story, 'Story glossary missing'
    assert 'id="publisher-desk"' not in home
    assert not (public/'data/headlines.json').exists(),'Internal research headlines leaked into public output'
    print('PUBLIC_ARTIFACT_VALIDATED:',json.dumps({'today':sum(published_same_day(a) and source_issued_today(a) for a in edition),'recent_featured':len(edition) if showing_earlier else 0,'archive':len(archive),'complete_stories':len(canonical)}))
if __name__=='__main__':verify()

