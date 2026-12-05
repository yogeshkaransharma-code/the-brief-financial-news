"""Read the actual production site at 390px and 1440px. Evidence is never fixture content."""
import json
import os
from pathlib import Path
from playwright.sync_api import sync_playwright
from same_day_policy import published_same_day
from home_reporting import homepage_articles, DESK_DAYS
from site_design import desk_for
from build_public import valid_articles
from reader_experience import lead_article
ROOT=Path(__file__).resolve().parents[1]
SITE=os.getenv('BRIEF_SITE_URL','https://thefinancialedition.com/').rstrip('/')+'/'
OUT=ROOT/'browser-evidence'

def main():
    artifact_archive = ROOT / 'public/data/archive.json'
    articles = json.loads(artifact_archive.read_text()) if artifact_archive.exists() else valid_articles()
    today, showing_earlier = homepage_articles(articles)
    actual_today=[a for a in articles if published_same_day(a)]
    OUT.mkdir(exist_ok=True);results=[]
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.getenv('BRIEF_CHROMIUM_PATH'))
        for width in [390,1440]:
            context=browser.new_context(viewport={'width':width,'height':844},is_mobile=width==390,has_touch=width==390)
            page=context.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            # GitHub Pages can briefly serve a cached previous edition after deploy.
            # Bypass that cache so this test checks the newly deployed artifact.
            live_home=SITE+('?edition='+os.getenv('GITHUB_RUN_ID','latest'))
            page.goto(live_home,wait_until='networkidle',timeout=60000)
            assert page.locator('#lead-story').is_visible()
            if width==390:
                # Reproduce the exact long FCA warning that caused Android to
                # scale the entire page and show a blank strip at the right.
                width_safe=page.evaluate('''() => {
                    const a=document.querySelector('#lead-story h1 button, #lead-story h1 a') || document.querySelector('#lead-story h1');
                    if(!a)return false;
                    const original=a.textContent;
                    a.textContent='FCA warns consumers over unauthorised firm www.hedgemarksecuritiesllc.com';
                    const safe=document.documentElement.scrollWidth<=window.innerWidth+1
                      && a.getBoundingClientRect().right<=window.innerWidth+1;
                    a.textContent=original;
                    return safe;
                }''')
                assert width_safe, 'Long unbroken website address forces horizontal overflow on mobile'
            assert '60-second Briefing' in page.locator('#briefing-title').inner_text(), 'The agreed quick-catch-up label is not visible'
            assert 'Latest reporting' in page.locator('#latest h2').text_content(), 'The agreed reporting list is not visible'
            assert page.locator('.tb-sector-visual').count()==0, 'Duplicate sector banners still clutter the homepage'
            assert page.locator('#briefing-tabs,#chips').count()==0, 'Duplicate sector-choice controls remain'
            assert page.locator('#feed .news-photo').count()==0, 'Generic stock image thumbnails still compete with news'
            if not today:
                assert page.locator('#lead-story .tb-lead-art img').count()==1, 'Quiet edition has lost its credited magazine cover'
                assert 'still being prepared' in page.locator('#lead-story').inner_text(), 'Quiet edition implies unverified current news'
            if today:
                assert page.locator('#lead-story h1').inner_text().strip() == lead_article(today)['title'], 'Live cover differs from the selected lead'
                if showing_earlier:
                    assert 'EARLIER REPORT' in page.locator('#lead-story').inner_text(), 'Earlier news is missing its date label'
                assert page.locator('#lead-story .tb-lead-art img').count()==1, 'Lead story has lost editorial photography'
                image_count=page.locator('#feed .tb-report-art img').count()
                expected_images=min(4,max(0,len(today)-1))
                assert image_count==expected_images, (
                    f'Supporting picture count: expected {expected_images}, got {image_count}; '
                    f'URL {page.url}; news cards {page.locator("#feed .news-item").count()}'
                )
                assert page.locator('#feed .tb-report-art figcaption a').count()==min(4,max(0,len(today)-1)), 'Picture credits missing'
            assert page.locator('.tb-sector-visual').count()==0, 'Duplicate navigation banners returned'
            assert page.locator('.tb-nav a').all_inner_texts()==['Home','Insurance','Banking','About'], 'Unified navigation is missing'
            assert page.locator('.tb-nav a[aria-current="page"]').inner_text()=='Home', 'Home navigation state is missing'
            # The primary search must cover historical reports, not only the
            # current homepage's ten newest cards. Verify real navigation.
            search_page=context.new_page()
            search_errors=[]
            search_page.on('pageerror',lambda e:search_errors.append(str(e)))
            search_page.goto(SITE,wait_until='domcontentloaded',timeout=60000)
            search_page.locator('#search-toggle').click()
            assert search_page.locator('#search-panel').is_visible(), 'Search button does not open the search form'
            assert search_page.locator('#site-search-form').get_attribute('action')=='search.html'
            if articles:
                historic=articles[-1]
                search_page.locator('#search').fill(historic['title'])
                search_page.locator('#site-search-form button[type=submit]').click()
                assert 'search.html' in search_page.url, 'Search form never opens the publication-wide results page'
                try:
                    search_page.wait_for_function('''() => {
                        const q=new URLSearchParams(location.search).get('q');
                        return document.querySelector('#archive-search')?.value===q;
                    }''',timeout=5000)
                except Exception:
                    print('SEARCH_DEBUG:',json.dumps({'url':search_page.url,
                        'field':search_page.locator('#archive-search').input_value(),
                        'query':search_page.evaluate('location.search'),
                        'errors':search_errors,
                        'state':search_page.evaluate('document.readyState'),
                        'scripts':search_page.locator('script').count()}))
                    raise
                assert not search_errors, 'Search page JavaScript error: '+repr(search_errors)
                assert search_page.get_by_role('link',name=historic['title'],exact=True).is_visible(), 'Historical article missing from search results'
                assert search_page.locator('#archive-count').inner_text()!='0 reports', 'Historical search returned no results'
                search_page.locator('#archive-search').fill('zzzz-unmatched-thebrief-123456789')
                assert search_page.locator('#archive-count').inner_text()=='0 reports', 'No-match search wrongly shows results'
                assert search_page.locator('#archive-empty').is_visible(), 'No-results message missing'
            search_page.goto(SITE+'insurance.html',wait_until='domcontentloaded',timeout=60000)
            search_page.locator('.tb-nav-search').click()
            assert 'search.html?search=1' in search_page.url, 'Search unavailable from Insurance desk'
            assert search_page.locator('#archive-search').is_visible(), 'Archive search form not visible'
            search_page.close()
            # Capture the shared visual masthead, not just its link count.
            baseline=page.evaluate("""() => {
              const head=document.querySelector('.tb-header');
              const logo=document.querySelector('.tb-header .tb-logo');
              const nav=document.querySelector('.tb-header .tb-nav');
              const style=getComputedStyle(head);
              return {background:style.backgroundColor,logo:getComputedStyle(logo).color,
                      navigation:getComputedStyle(nav).backgroundColor,
                      logoSize:Math.round(parseFloat(getComputedStyle(logo).fontSize))};
            }""")
            assert baseline['background']!='rgb(48, 33, 42)', 'Legacy maroon masthead survived on homepage'
            assert page.locator('#explainer-list .tb-guide-credit').count()==2, 'Both featured explainers need visible image attribution'
            if width==390:
                for card in page.locator('#explainer-list .tb-explainer-featured').all():
                    credit=card.locator('.tb-guide-credit')
                    assert credit.count()==1, 'Explainer attribution is absent'
                    assert credit.evaluate('(e)=>getComputedStyle(e).overflowWrap')=='anywhere', 'Image credits can overflow on mobile'
            assert page.evaluate("getComputedStyle(document.querySelector('.tb-nav')).display")=='flex', 'Navigation ribbon is not laid out as a single unit'
            assert page.locator('#feed .news-item').count()==len(today[:10]), 'Live browser hides selected seven-day reports'
            assert 'last 7 days' in page.locator('#latest').inner_text(), 'Seven-day homepage reporting label missing'
            if today:
                # A legacy absolute-position rule once dropped the save star
                # outside the news row, visibly overlapping New here.
                row_box=page.locator('#feed .news-item').first.bounding_box()
                save_box=page.locator('#feed .news-item .news-bookmark').first.bounding_box()
                assert row_box and save_box and row_box['y'] <= save_box['y'] <= row_box['y']+row_box['height']-save_box['height']+2, 'Save control escaped its article row'

            visible='\n'.join(page.locator('#lead-story,#briefing-stories,#feed').all_inner_texts())
            for a in articles:
                if a not in today:assert a['title'] not in visible,'Old story in today edition'
            for a in articles:
                if a.get('retrospective_launch') and page.locator('#launch-edition').count():
                    assert page.locator('#launch-edition').is_visible()
                    assert a['title'] in page.locator('#launch-edition').inner_text()
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1'),'Homepage overflows viewport'
            assert page.evaluate("""() => {const r=document.querySelector('.tb-header .tb-logo').getBoundingClientRect();return r.left>=-1&&r.right<=innerWidth+1;}"""), 'The Financial Edition masthead overflows the viewport'
            assert 'THE FINANCIAL EDITION' in page.locator('.tb-header .tb-logo').inner_text(), 'Publication masthead uses the old name'
            assert page.locator('#publisher-desk').count()==0,'External publisher headlines leaked into the publication'
            assert page.locator('.tb-nav a').count()==4,'Navigation must include Home, Insurance, Banking and About'
            assert page.locator('.tb-sector-visual').count()==0,'Repeated desk panels still exist'
            assert page.locator('#context').is_visible(), 'New here explainers are hidden'
            assert page.locator('#explainer-list .explainer').count()==2, 'One explainer per desk is required'
            assert '30 guides in total' in page.locator('#explainer-date').inner_text().lower(), 'Explainer library total is wrong'
            page.locator('#explainer-list details').first.locator('summary').click()
            assert page.locator('#explainer-list details').first.get_attribute('open') is not None, 'First explainer cannot be opened'
            page.locator('#explainer-archive-toggle').click()
            assert page.locator('#explainer-archive .explainer:visible').count()==28, 'More explainers fail to expand'
            assert page.locator('#explainer-archive .explainer[data-desk="The wider industry"]:visible').count()==10, 'Regulatory explainers are hidden from readers'

            assert page.locator('a[href="status.html"]').count()==0,'Technical dashboard link leaked'
            page.screenshot(path=str(OUT/f'home-{width}.png'),full_page=True)
            if today and width==390:
                assert page.evaluate("getComputedStyle(document.querySelector('#feed')).gridTemplateColumns.split(' ').length")==1, 'Mobile Latest Reporting is not one readable column'
                assert page.evaluate("parseFloat(getComputedStyle(document.querySelector('#feed .news-item h3')).fontSize)")>=18, 'Mobile editorial-list headlines are too small'
            if today:
                # Follow the exact public route used by actual news headlines:
                # a standalone source-linked story, not the old hidden in-page reader.
                page.locator('#feed .news-item h3 button').first.click()
                page.locator('main.reader .article-body').wait_for(state='visible',timeout=20000)  # Allow the legacy article URL to redirect
                assert page.evaluate("""() => {
                    const root=document.querySelector('.tb-story-main');
                    const blocks=[root.querySelector('.article-body'),
                                  root.querySelector('.tb-uk-context'),
                                  root.querySelector('.tb-glossary'),
                                  root.querySelector('.tb-source-evidence')].filter(Boolean);
                    return blocks.length>=2 && blocks[0].classList.contains('article-body')
                        && blocks[blocks.length-1].classList.contains('tb-source-evidence')
                        && blocks.every((node,i)=>i===0||Boolean(blocks[i-1].compareDocumentPosition(node)&4));
                }"""), 'Full report reading order must end with the original source'
                assert page.locator('.tb-story-aside .tb-uk-context').count()==0, 'Practical explanation escaped into sidebar'
                page.goto(live_home,wait_until='networkidle',timeout=60000)
            page.locator('.tb-nav a[href="banking.html"]').click()
            assert page.locator('h1').inner_text()=='Banking.','Banking page missing'
            assert page.evaluate('getComputedStyle(document.querySelector(".tb-header")).backgroundColor')==baseline['background'], 'Banking masthead differs from homepage'
            assert page.evaluate('getComputedStyle(document.querySelector(".tb-header .tb-logo")).color')==baseline['logo'], 'Banking logo colour differs'
            assert abs(page.evaluate('parseFloat(getComputedStyle(document.querySelector(".tb-header .tb-logo")).fontSize)')-baseline['logoSize'])<=1, 'Banking logo size differs'
            assert page.locator('article[data-category="Banking"]').count()==len(homepage_articles([a for a in articles if desk_for(a)=='Banking'], days=DESK_DAYS, limit=80)[0]),'Banking page has missing or misplaced reports'
            assert page.locator('article[data-category="Insurance"]').count()==0,'Insurance articles wrongly shown under banking'
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1'),'Banking page overflows'
            assert not errors, 'Banking desk JavaScript error: '+repr(errors)
            page.screenshot(path=str(OUT/f'banking-{width}.png'),full_page=True)
            page.goto(SITE+'insurance.html',wait_until='domcontentloaded',timeout=60000)
            assert page.locator('h1').inner_text()=='Insurance.'
            assert page.evaluate('getComputedStyle(document.querySelector(".tb-header")).backgroundColor')==baseline['background'], 'Insurance masthead differs'
            assert page.locator('article[data-category="Insurance"]').count()==len(homepage_articles([a for a in articles if desk_for(a)=='Insurance'], days=DESK_DAYS, limit=80)[0])
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1'),'Insurance page overflows'
            assert not errors, 'Insurance desk JavaScript error: '+repr(errors)
            page.screenshot(path=str(OUT/f'insurance-{width}.png'),full_page=True)
            page.goto(SITE+'archive.html',wait_until='domcontentloaded',timeout=60000)
            assert 'The archive.' in page.locator('h1').inner_text()
            assert page.locator('article[data-category]').count()==len(articles),'Archive headline count differs'
            if articles:
                target=articles[0]
                page.locator('#archive-search').fill(target['title'])
                assert page.locator('article[data-category]:visible').count()==1,'Archive search failed'
                page.locator('#archive-category').select_option(desk_for(target))
                assert page.locator('article[data-category]:visible').count()==1,'Archive subject filter failed'
                page.get_by_role('link',name=target['title'],exact=True).click()
                assert target['title']==page.locator('h1').inner_text()
                assert page.evaluate('getComputedStyle(document.querySelector(".tb-header")).backgroundColor')==baseline['background'], 'Article masthead differs'
                body=page.locator('main article').inner_text()
                for heading,text in target['blocks']:
                    assert heading in body and text in body,'Full reading content missing'
                original=page.locator('main article .source a[href]').first
                assert original.count()==1,'Article is missing a visible link to its original evidence'
                assert original.get_attribute('href')==target['url'],'Source URL differs'
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1'),'Article overflows viewport'
                # A rendered mobile screenshot must not silently expand to 428px
                # just because window.innerWidth has expanded with the layout.
                if width==390:
                    assert page.evaluate('document.querySelector("meta[name=viewport]").content.includes("width=device-width")'),'Mobile viewport tag missing'
                    assert page.evaluate('Math.round(document.querySelector(".reader").getBoundingClientRect().width)')<=390,'Article content area wider than device'
                    assert page.evaluate('document.body.getBoundingClientRect().width')<=390.5,'Article body exceeds 390px device'
                page.screenshot(path=str(OUT/f'article-{width}.png'),full_page=True)
                # Read original source in the actual browser as well as verifying the href.
                source=context.new_page()
                try:
                    response=source.goto(target['url'],wait_until='domcontentloaded',timeout=30000)
                    results.append({'width':width,'article':target['id'],'source_url':target['url'],'source_http':response.status if response else None,'source_heading':source.locator('h1').first.inner_text() if source.locator('h1').count() else None})
                    source.screenshot(path=str(OUT/f'original-source-{width}.png'),full_page=True)
                    if not response or not response.ok:print('COVERAGE_WARNING: original source currently inaccessible; on-site article and source link verified')
                except Exception as exc:
                    results.append({'width':width,'article':target['id'],'source_url':target['url'],'coverage_warning':type(exc).__name__})
                    print('COVERAGE_WARNING: source browser access failed; complete on-site article verified')
                finally:source.close()
            page.goto(SITE+'sources.html',wait_until='domcontentloaded',timeout=60000)
            page.locator('#source-search').fill('RSS/Atom')
            assert page.locator('[data-source-row]:visible').count()>0,'Source registry search failed'
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1'),'Source registry overflows viewport'
            page.goto(SITE+'about.html',wait_until='domcontentloaded',timeout=60000)
            assert page.locator('.tb-nav a').count()==4
            assert page.locator('.tb-nav a[aria-current="page"]').inner_text()=='About'
            assert page.evaluate('getComputedStyle(document.querySelector(".tb-header")).backgroundColor')==baseline['background'], 'About masthead differs'
            assert page.locator('a[href="status.html"]').count()==0
            assert page.locator('.tb-about-images img').count()==2
            about_sources=page.locator('section[aria-labelledby="report-heading"]').inner_text()
            assert 'Every article links to its original source' in about_sources, 'About source explanation is missing'
            assert page.locator('a[href="sources.html#publication-method"]').count()==1, 'Source and publication note not linked'
            assert 'do not routinely receive a separate editorial review' not in about_sources, 'About still carries redundant review disclaimer'
            # About-page quote must never escape the dark panel, especially at
            # intermediate laptop widths where the two-column layout narrows.
            for about_width in ([width,800,1024] if width==1440 else [width]):
                page.set_viewport_size({'width':about_width,'height':844})
                quote_fits=page.evaluate("""() => {
                    const side=document.querySelector('.founder-side');
                    const quote=document.querySelector('.side-quote');
                    if(!side || !quote)return false;
                    const sideBox=side.getBoundingClientRect();
                    const style=getComputedStyle(side);
                    const left=sideBox.left+parseFloat(style.paddingLeft);
                    const right=sideBox.right-parseFloat(style.paddingRight);
                    const range=document.createRange();
                    range.selectNodeContents(quote);
                    const pieces=[...range.getClientRects()];
                    return pieces.length>0 && pieces.every(rect=>
                        rect.left>=left-1 && rect.right<=right+1
                    );
                }""")
                assert quote_fits, f'About quote overflows maroon panel at {about_width}px'
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1'),'About page overflows viewport'
            page.screenshot(path=str(OUT/f'about-{width}.png'),full_page=True)
            assert not errors,errors
            context.close()
        browser.close()
    (OUT/'result.json').write_text(json.dumps({'today':len(actual_today),'recent_featured':len(today) if showing_earlier else 0,'archive':len(articles),'checks':results},indent=2)+'\n')
    print('ACTUAL_LIVE_BROWSER_OK:',json.dumps({'today':len(actual_today),'recent_featured':len(today) if showing_earlier else 0,'archive':len(articles),'checks':results}))
if __name__=='__main__':main()

