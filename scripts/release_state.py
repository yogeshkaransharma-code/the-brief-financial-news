"""Compact newsroom and deployment receipts, independent of the Pages cache."""
import argparse
import base64
import datetime as dt
import json
import os
import time
from pathlib import Path
import urllib.error

from build_public import valid_articles
from deploy_pages import request
from newsroom_state import atomic_json
from same_day_policy import clock
from verify_approved_articles import fingerprint

ROOT = Path(__file__).resolve().parents[1]
OPS_BRANCH = 'operations/production'
SITE = 'https://thefinancialedition.com/'


def now():
    return dt.datetime.now(dt.timezone.utc)


def read(path, default=None):
    try:
        return json.loads(Path(path).read_text())
    except FileNotFoundError:
        return default


def github(path, payload=None, method=None):
    url = 'https://api.github.com/repos/' + os.environ['GITHUB_REPOSITORY'] + path
    return request(url, os.environ['GH_TOKEN'], payload, method=method)


def operations(name):
    try:
        result = github(f'/contents/{name}.json?ref={OPS_BRANCH}')
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            raise
        return {}, None
    return json.loads(base64.b64decode(result['content'])), result['sha']


def store_operations(name, update):
    for attempt in range(3):
        state, sha = operations(name)
        payload = {'branch': OPS_BRANCH, 'message': f'Record {name} evidence',
                   'content': base64.b64encode((json.dumps(update(state), ensure_ascii=False, indent=2) + '\n').encode()).decode()}
        if sha:
            payload['sha'] = sha
        try:
            github(f'/contents/{name}.json', payload, method='PUT')
            return
        except urllib.error.HTTPError as exc:
            if exc.code != 409 or attempt == 2:
                raise
            time.sleep(2 ** attempt)


def reserve_model_request(day, used):
    def update(state):
        if state.get('date', '') > day:
            raise RuntimeError('Model quota day changed while reserving a request')
        previous = state.get('requests', 0) if state.get('date') == day else 0
        return {'date': day, 'requests': max(used, previous), 'reserved_at': now().isoformat()}
    store_operations('model-usage', update)


def newsroom():
    status = read(ROOT / 'data/status.json', {})
    prior = read(ROOT / 'data/edition-head.json', {})
    held = read(ROOT / 'generated-drafts/quarantined-articles.json', [])
    current = status.get('run_id') == os.getenv('GITHUB_RUN_ID')
    assessment = status['checked_at'] if current else prior.get('last_editorial_assessment')
    category = status.get('pipeline_condition') if current else 'RUN_INTERRUPTED'
    budget = status.get('ai_budget', {})
    previous_good = prior.get('last_successful_newsroom')
    if not previous_good:
        history = read(ROOT / 'data/run-history.json', [])
        previous_good = next((row['checked_at'] for row in reversed(history)
                              if row.get('technical_status') == 'LIVE_VERIFIED'
                              and row.get('editorial_outcome') in {'PUBLISHED', 'NO_QUALIFYING_NEWS'}), None)
    atomic_json(ROOT / 'data/edition-head.json', {
        'archive_key': fingerprint(valid_articles()),
        'last_editorial_assessment': assessment,
        'last_successful_newsroom': assessment if current and category not in
            {'RUN_INTERRUPTED', 'PIPELINE_FAILURE', 'MODEL_CONFIGURATION', 'MODEL_UNAVAILABLE', 'SOURCE_UNAVAILABLE'} else previous_good,
        'last_article_generation': status.get('last_generated_at') or prior.get('last_article_generation'),
        'last_article_save': status.get('last_article_at'),
        'newsroom_run_id': status.get('run_id'),
        'editorial_outcome': status.get('editorial_outcome'),
        'pipeline_condition': category,
        'model_retry_after': status.get('quota_pause_until'),
        'quarantined_records': len(held),
        'requests_today': budget.get('requests_today_including_this_run'),
        'daily_limit': budget.get('daily_limit'),
    })


def release():
    build = read(ROOT / 'public/data/build.json', {})
    deployment = read(ROOT / 'generated-drafts/deployment.json', {})
    evidence = read(ROOT / 'generated-drafts/live-verification.json', {})
    browser = os.getenv('BRIEF_BROWSER_RESULT')
    verified = now().isoformat() if browser == 'success' and evidence.get('checked_at') else None
    try:
        ids = os.environ.get('BRIEF_VERIFY_ARTICLE_IDS', '').split()
        quarantined = json.loads(os.getenv('BRIEF_QUARANTINE', '[]') or '[]')
    except ValueError:
        ids, quarantined = [], []
    record = {
        'run_id': os.environ['GITHUB_RUN_ID'], 'attempt': build.get('run_attempt', os.environ['GITHUB_RUN_ATTEMPT']),
        'job_attempt': os.environ['GITHUB_RUN_ATTEMPT'],
        'source_sha': build.get('source_sha'), 'archive_key': build.get('archive_key'),
        'newsroom_run_id': build.get('newsroom_run_id'),
        'rollback': build.get('rollback', False), 'at': now().isoformat(),
        'deployed_at': deployment.get('deployed_at'), 'verified_at': verified,
        'public_http_at': evidence.get('checked_at'), 'browser': browser,
        'new_article_ids': ids if verified else [], 'quarantine': quarantined,
    }

    def update(state):
        if record['deployed_at']:
            state['last_successful_deployment'] = record['deployed_at']
        if verified:
            state['last_verified_public_publication'] = verified
            state['last_known_good'] = record
            state['last_public_ids'] = [row['id'] for row in read(ROOT / 'public/data/archive.json', [])]
            if ids:
                state['last_verified_new_articles'] = verified
        state['latest_attempt'] = record
        state['recent_attempts'] = (state.get('recent_attempts', []) + [record])[-30:]
        return state

    store_operations('releases', update)


def release_needed(key):
    from verify_live import read as public_read
    try:
        build = json.loads(public_read(SITE + 'data/build.json?plan=' + str(now().timestamp())))
    except (OSError, ValueError):
        build = {}
    if build.get('archive_key') == key and build.get('edition_date') == clock().date().isoformat():
        print('Saved edition matches the current public build')
        return False
    health, _ = operations('health')
    incident = health.get('open', {}).get('publication', {})
    if incident.get('escalated_at') and incident.get('key') == key:
        print('Automatic release is paused for this unresolved edition')
        return False
    return True


def enqueue():
    saved = read(ROOT / 'data/edition-head.json', {})
    if not saved.get('archive_key') or not release_needed(saved['archive_key']):
        return
    github('/actions/workflows/publish-site.yml/dispatches', {'ref': 'main', 'inputs': {'reason': 'newsroom'}})
    print('Deployment-only workflow requested for the saved edition')


def plan():
    key = fingerprint(valid_articles())
    if os.getenv('BRIEF_EVENT_REASON') == 'newsroom' and not release_needed(key):
        return
    print(f'Building edition {key[:12]}')
    with open(os.environ['GITHUB_OUTPUT'], 'a') as output:
        output.write('needed=true\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('stage', choices=['newsroom', 'release', 'plan', 'enqueue'])
    globals()[parser.parse_args().stage]()
