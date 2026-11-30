"""Live HTTP evidence: same-day edition AND historical routes. Never equate empty with published."""
import datetime as dt
import html
import json
import os
import re
from pathlib import Path
import sys
import time
import urllib.request
from same_day_policy import published_same_day,clock
from home_reporting import homepage_articles
ROOT=Path(__file__).resolve().parents[1]
SITE=os.getenv('BRIEF_SITE_URL','https://thefinancialedition.com/').rstrip('/')+'/'

def read(url):
    req=urllib.request.Request(url,headers={'User-Agent':'TheBrief-LiveHealth/2.0','Cache-Control':'no-cache'})
    with urllib.request.urlopen(req,timeout=20) as r:return r.read(64000000).decode('utf-8')

def probe():
    from build_public import article_body, story_href, valid_articles
    artifact = ROOT / 'public'
    build_file = artifact / 'data/build.json'
    built = json.loads(build_file.read_text()) if build_file.exists() and (os.getenv('GITHUB_ACTIONS') == 'true' or '--artifact' in sys.argv) and '--monitor' not in sys.argv else None
    artifact_clock = dt.datetime.fromisoformat(built['built_at']) if built else None
    canonical = valid_articles() if not built else json.loads((artifact / 'data/archive.json').read_text())
    expected, earlier = homepage_articles(canonical, artifact_clock)
    want = {a['id'] for a in expected}
    required_ids = set(os.getenv('BRIEF_VERIFY_ARTICLE_IDS', '').split())
    failure='No response'
    for attempt in range(6):
        try:
            token='?check='+str(time.time_ns())
            home=read(SITE+token)
            current_home=re.sub(r'<section id="launch-edition".*?</section>','',home,flags=re.S)
            if 'id="launch-edition"' in home:assert 'Prepared retrospectively; actual publication times' in home
            today=json.loads(read(SITE+'data/articles.json'+token))
            archive=json.loads(read(SITE+'data/archive.json'+token))
            if '--monitor' in sys.argv:
                # Check the deployed edition against its own build clock.
                # A 00:03 monitor may see the prior day's valid artifact
                # before the first scheduled newsroom refresh. That is
                # NOT evidence of a false-dated article. The existing
                # three-hour staleness check still catches a stuck handover.
                canonical=archive
                build_info=json.loads(read(SITE+'data/build.json'+token))
                artifact_clock=dt.datetime.fromisoformat(build_info['built_at'])
                assert artifact_clock.tzinfo is not None,'Undated deployed build'
                expected, earlier = homepage_articles(canonical, artifact_clock)
                want={a['id'] for a in expected}
            assert {a['id'] for a in today}==want,'Live homepage differs from selected current or dated recent reporting'
            assert len({a['id'] for a in archive}) == len(archive), 'Repeated article ID in the live archive'
            assert archive == canonical, 'Live archive differs from the saved edition'
            if earlier: assert 'EARLIER REPORT' in home, 'Earlier reporting presented as today’s news'
            assert 'archive.html' in home,'Archive navigation missing'
            if built:
                assert home == (artifact / 'index.html').read_text(), 'Live homepage HTML differs from the verified build'
            for a in canonical:
                if a['id'] not in want:assert html.escape(a['title'],quote=True) not in current_home,'Unselected headline appeared on homepage'
            archive_page=read(SITE+'archive.html'+token)
            search_page=read(SITE+'search.html'+token)
            assert 'id="archive-search"' in search_page and "params.get('q')" in search_page, 'Live publication-wide search is absent'
            assert 'data-search="' in search_page, 'Live search index is missing'
            for a in archive:assert html.escape(a['title'],quote=True) in archive_page,'Archived headline missing'
            tested=[]
            selection = [a for a in archive if a['id'] in (want | required_ids)] or archive[:1]
            assert required_ids <= {a['id'] for a in selection}, 'Requested article absent from live archive'
            for a in selection:
                story=read(SITE+story_href(a)+token)
                assert html.escape(a['title'],quote=True) in story,'Article heading absent'
                assert html.escape(a['url'],quote=True) in story,'Original source link absent'
                assert article_body(a) in story, 'Full article paragraphs missing: ' + a['id']
                assert f'<time datetime="{a["published_at"]}">' in story, 'Publication timestamp differs: ' + a['id']
                tested.append(a['id'])
            if not today:
                assert 'Today’s lead report is still being prepared' in home and 'Explore earlier reporting' in home, 'Empty recent edition must offer earlier reports'
            assert 'insurance.html' in home and 'banking.html' in home,'Section navigation missing'
            assert 'href="status.html"' not in home and 'href="hourly.html"' not in home,'Internal/duplicate pages still linked'
            assert '.tb-sector-visual' in read(SITE+'assets/site.css'+token),'Shared visual identity missing'
            for section in ['Insurance','Banking']:
                sector_page=read(SITE+section.lower()+'.html'+token)
                assert '<h1>'+section+'.</h1>' in sector_page,'Sector page missing'
                assert 'class="tb-header"' in sector_page,'Sector page branding missing'
                if built:
                    assert sector_page == (artifact / (section.lower() + '.html')).read_text(), 'Live sector page differs from the verified build'
            about=read(SITE+'about.html'+token)
            assert 'class="tb-header"' in about and 'status.html' not in about,'About page has wrong navigation'
            state=json.loads(read(SITE+'data/status.json'+token))
            if built or (os.getenv('GITHUB_RUN_ID') and '--monitor' not in sys.argv):
                build=json.loads(read(SITE+'data/build.json'+token))
                if built:
                    assert build == built, 'Live site is still serving an earlier build attempt'
                else:
                    assert build['run_id'] == os.environ['GITHUB_RUN_ID'], 'Live site is still serving an earlier deployment'
            assert 'id="publisher-desk"' not in home,'External publisher headline panel is still live'
            assert state.get('outcome') in {'PUBLISHED','NO_QUALIFYING_NEWS','BLOCKED','DEGRADED'},'Unknown newsroom outcome'
            if '--monitor' in sys.argv:
                if state['outcome'] in {'BLOCKED','DEGRADED'}:
                    # Genuine editorial issues remain visible in status, history
                    # and Action summaries. Do not mark a healthy LIVE site as
                    # broken merely because a source-backed draft was held.
                    warning='Editorial hold recorded; live website remains independently checked: '+state['outcome']
                    print('LIVE_EDITORIAL_WARNING: '+warning)
                    if os.getenv('GITHUB_STEP_SUMMARY'):
                        with open(os.environ['GITHUB_STEP_SUMMARY'],'a') as report:
                            report.write('\nEditorial notice (not a technical outage): '+warning+'\n')
            try:publication=json.loads((ROOT/'generated-drafts/publication-report.json').read_text())
            except (OSError,ValueError):publication={}
            expected_new = required_ids | {a['id'] for a in publication.get('published', [])}
            visible=expected_new & set(tested)
            assert expected_new<=set(tested),'A newly published full article was not verified live'
            evidence={'checked_at':dt.datetime.now(dt.timezone.utc).isoformat(),'uk_date':clock().date().isoformat(),
                      'today':sum(published_same_day(a,artifact_clock) for a in today),'recent_featured':len(today) if earlier else 0,'archive':len(archive),'full_articles_tested':tested,
                      'new_articles_visible':sorted(visible),'newsroom_outcome':state['outcome'],
                      'publication_success':bool(visible)}
            from newsroom_state import atomic_json
            atomic_json(ROOT/'generated-drafts/live-verification.json',evidence)
            print('LIVE_READER_HTTP_OK: '+json.dumps(evidence))
            return
        except Exception as e:
            failure=str(e);print('Live check attempt',attempt+1,type(e).__name__,failure,flush=True)
            if attempt < 5: time.sleep(min(32, 2 ** (attempt + 2)))
    raise RuntimeError('Live website verification failed: '+failure)
if __name__=='__main__':probe()


