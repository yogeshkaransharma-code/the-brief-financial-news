"""Decide and record targeted publication recovery from GitHub and public evidence."""
from __future__ import annotations

import datetime as dt
import json
import os
from pathlib import Path
import time
import urllib.error
from urllib.parse import urlsplit

from release_state import ROOT, SITE, github, now, operations, read, store_operations
from same_day_policy import clock
from verify_live import read as public_read

NEWSROOM = 'ai-newsroom.yml'
PUBLICATION = 'publish-site.yml'
HEALTH = 'public-site-health.yml'
ACTIVE = {'queued', 'in_progress', 'waiting', 'pending', 'requested'}
FAILED = {'failure', 'cancelled', 'timed_out', 'action_required', 'startup_failure'}
MAX_ATTEMPTS = 3


def minutes(timestamp, current):
    if not timestamp:
        return float('inf')
    return max(0, (current - dt.datetime.fromisoformat(timestamp)).total_seconds() / 60)


def active(runs):
    return any(run['status'] in ACTIVE for run in runs)


def known_failure(run):
    return run.get('conclusion') in FAILED


def matches_saved_edition(desired, served):
    key = desired.get('archive_key')
    if not key or key == served.get('archive_key'):
        return True
    # A source-verified manual correction can change the public checksum
    # while carrying the same saved newsroom checkpoint.
    return bool(not served.get('rollback') and desired.get('newsroom_run_id') and
                served.get('newsroom_run_id') == desired['newsroom_run_id'] and
                served.get('newsroom_archive_key') == key)


def same_release_attempt(public, record):
    return bool(public.get('run_id') and str(public['run_id']) == str(record.get('run_id')) and
                str(public.get('run_attempt', '1')) == str(record.get('attempt', '1')))


def signals(current, news, releases, desired, public, receipt, prior):
    latest_news, latest_release = (rows[0] if rows else {} for rows in (news, releases))
    age = minutes(latest_news.get('created_at'), current)
    newsroom_active, deployment_active = active(news), active(releases)
    condition = desired.get('pipeline_condition')
    findings = {}
    if age >= 45 and not newsroom_active:
        findings['schedule'] = ('schedule', f'Last newsroom start was {round(age)} minutes ago' if latest_news else
                                'GitHub returned no newsroom runs', NEWSROOM if age >= 65 else None, {})
    if known_failure(latest_news) and not newsroom_active and age < 65:
        findings['newsroom'] = ('workflow', f"Newsroom run {latest_news['id']} ended with {latest_news['conclusion']}",
                                NEWSROOM if age >= 12 else None, {})
    elif condition in {'PIPELINE_FAILURE', 'SOURCE_UNAVAILABLE', 'MODEL_CONFIGURATION', 'MODEL_UNAVAILABLE'}:
        retry_due = minutes(desired.get('model_retry_after'), current) > 0 or not desired.get('model_retry_after')
        retry_age = 12 if condition == 'MODEL_UNAVAILABLE' and desired.get('model_retry_after') else 25
        findings['newsroom'] = (condition, f"Newsroom reports {condition} in run {desired.get('newsroom_run_id')}",
                                NEWSROOM if age >= retry_age and retry_due and not newsroom_active
                                and condition != 'MODEL_CONFIGURATION' else None, {})
    key = desired.get('archive_key')
    last_attempt = receipt.get('latest_attempt', {})
    latest_live_failed = (same_release_attempt(public, last_attempt) and
                          last_attempt.get('deployed_at') and not last_attempt.get('public_http_at'))
    failed_release = known_failure(latest_release)
    overdue_active = [row for row in news if row['status'] in ACTIVE and minutes(row.get('created_at'), current) >= 65]
    if overdue_active:
        findings['schedule'] = ('schedule', f"Newsroom run {overdue_active[0]['id']} remains queued or in progress after 65 minutes",
                                None, {})
    elif newsroom_active and 'schedule' in prior.get('open', {}):
        findings['schedule'] = ('schedule', 'Waiting for the resumed newsroom to complete', None, {})
    if newsroom_active and 'newsroom' in prior.get('open', {}):
        incident = prior['open']['newsroom']
        findings['newsroom'] = (incident['key'], 'Waiting for the newsroom recovery assessment', None, {})
    edition_day = clock(current).date().isoformat()
    handover_due = clock(current).hour > 0 or clock(current).minute >= 25
    expected = not matches_saved_edition(desired, public)
    is_verified = public.get('healthy') and same_release_attempt(public, receipt.get('last_known_good', {}))
    if deployment_active and 'publication' in prior.get('open', {}):
        incident = prior['open']['publication']
        findings['publication'] = (key or incident['key'], 'Waiting for deployment and public verification', None, {})
    elif 'publication' in prior.get('open', {}) and not is_verified:
        findings['publication'] = (key or prior['open']['publication']['key'],
                                   'Waiting for a matching full public verification receipt', None, {})
    quarantined = max(desired.get('quarantined_records', 0), len(last_attempt.get('quarantine') or []))
    if quarantined:
        findings['content'] = ('quarantine', f'{quarantined} invalid saved article record(s) isolated', None, {})
    if public.get('healthy') is False or expected or failed_release or (
            public.get('edition_date') and public['edition_date'] != edition_day and handover_due):
        key = key or str(public.get('source_sha') or 'publication')
        old = prior.get('open', {}).get('publication', {})
        grace = minutes(latest_release.get('created_at'), current) < 8
        repeat = old.get('key') == key and old.get('checks', 0) >= 1
        dispatchable = not deployment_active and not grace and (public.get('healthy') or repeat)
        if latest_live_failed and not is_verified:
            known_good = receipt.get('last_known_good', {}).get('source_sha')
            if known_good and known_good != last_attempt.get('source_sha') and not last_attempt.get('rollback'):
                findings['publication'] = (key, 'The new Pages build was served but failed full public verification',
                    PUBLICATION if dispatchable and repeat else None, {'reason': 'recovery', 'rollback_sha': known_good})
                return findings
        if public.get('rollback') and old.get('key') == key and old.get('attempts'):
            findings['publication'] = (key, 'A verified rollback is serving while the forward edition is held',
                                       None, {})
        else:
            reason = ('Public homepage, build manifest or newest full article failed its probe' if not public.get('healthy') else
                      'Saved and public edition checksums differ' if expected else
                      'Latest deploy or reader verification failed' if failed_release else 'UK edition date handover is overdue')
            findings['publication'] = (key, reason, PUBLICATION if dispatchable else None, {'reason': 'recovery'})
    return findings


def public_status():
    token = f'?health={time.time_ns()}'
    build = {}
    try:
        build = json.loads(public_read(SITE + 'data/build.json' + token))
        homepage = public_read(SITE + token)
        if 'The Financial Edition' not in homepage or 'archive.html' not in homepage:
            raise ValueError('Unexpected homepage')
        href = build.get('lead_article')
        if href and not (href.startswith('story/') and '/' not in href[6:] and href.endswith('.html')):
            raise ValueError('Invalid lead article path')
        if href and 'class="article-body"' not in public_read(SITE + href + token):
            raise ValueError('Lead article has no report body')
        return dict(build, healthy=True, checked_at=now().isoformat())
    except (OSError, ValueError) as error:
        return dict(build, healthy=False, error=type(error).__name__)


def external_heartbeat():
    endpoint = os.getenv('BRIEF_EXTERNAL_HEALTH_URL')
    if not endpoint:
        return None
    url = urlsplit(endpoint)
    if url.scheme != 'https' or not (url.hostname or '').endswith('.workers.dev') or url.path != '/health':
        return 'The configured external heartbeat URL is invalid'
    try:
        body = json.loads(public_read(endpoint))
        if minutes(body.get('at'), now()) <= 25:
            return None
    except (OSError, ValueError):
        pass
    return 'The external monitoring heartbeat is older than 25 minutes or unavailable'


def stage_incidents(state, findings, public, current, last_successful_newsroom=None):
    opened = state.setdefault('open', {})
    history = state.setdefault('history', [])
    stamp = current.isoformat()
    resolved, actions, escalate = [], [], []
    recovered = opened.keys() - findings.keys()
    # A delayed watchdog may miss the whole healthy interval between two gaps.
    # A completed newsroom checkpoint retires the previous gap's retry budget.
    schedule = opened.get('schedule')
    if (schedule and last_successful_newsroom and
            dt.datetime.fromisoformat(last_successful_newsroom) > dt.datetime.fromisoformat(schedule['started_at'])):
        recovered.add('schedule')
    for component in sorted(recovered) if public.get('healthy') else []:
        row = opened.pop(component)
        row.update(component=component, resolved_at=stamp, result='verified_closed',
                   evidence={'public_run': public.get('run_id'), 'checked_at': public.get('checked_at')})
        history.append(row)
        resolved.append(row)
    ordered = sorted(findings.items(), key=lambda item: item[0] != 'publication')
    for component, (key, reason, workflow, inputs) in ordered:
        row = opened.get(component)
        if not row or (row['key'] != key and component != 'publication'):
            if row:
                history.append(dict(row, component=component, ended_at=stamp, result='superseded'))
            row = opened[component] = {'key': key, 'started_at': stamp, 'checks': 0, 'attempts': []}
        last_key = row['key']
        row.update(key=key, reason=reason, checks=row['checks'] + 1, checked_at=stamp)
        tries = row['attempts']
        rollback = 'rollback_sha' in inputs
        limit = len(tries) >= MAX_ATTEMPTS and not (rollback and len(tries) == MAX_ATTEMPTS)
        cooldown = min(40, 10 * 2 ** max(0, len(tries) - 1))
        if workflow and not actions and not limit and (not tries or minutes(tries[-1]['at'], current) >= cooldown):
            # Alerting about a missed schedule must not discard its remaining retries.
            if component != 'schedule' and row.get('escalated_at') and key == last_key and not rollback:
                continue
            tries.append({'at': stamp, 'workflow': workflow, 'result': 'reserved', 'reason': reason})
            actions.append((component, workflow, inputs or {'reason': 'recovery'}))
        age = minutes(row['started_at'], current)
        if not row.get('escalated_at') and (
                (component == 'newsroom' and key == 'MODEL_CONFIGURATION') or
                (component == 'content') or
                age >= 85 or (limit and tries and minutes(tries[-1]['at'], current) >= 15)):
            row['escalated_at'] = stamp
            escalate.append(component)
    state['history'] = history[-100:]
    state['last_check'] = stamp
    if public.get('healthy'):
        state['last_successful_public_check'] = public['checked_at']
        state['public_run'] = public.get('run_id')
    return actions, escalate, resolved


def next_model_check(desired, news, incident, current):
    """Wake the controller once a short provider cooldown and incident backoff have elapsed."""
    retry = desired.get('model_retry_after')
    if (desired.get('pipeline_condition') != 'MODEL_UNAVAILABLE' or not retry or not news or
            active(news) or str(news[0]['id']) != str(desired.get('newsroom_run_id')) or
            not incident or incident.get('escalated_at')):
        return None
    attempts = incident['attempts']
    if len(attempts) >= MAX_ATTEMPTS:
        return None
    wake = max(dt.datetime.fromisoformat(retry),
               dt.datetime.fromisoformat(news[0]['created_at']) + dt.timedelta(minutes=12))
    if attempts:
        spacing = dt.timedelta(minutes=min(40, 10 * 2 ** (len(attempts) - 1)))
        wake = max(wake, dt.datetime.fromisoformat(attempts[-1]['at']) + spacing)
    if current < wake <= current + dt.timedelta(minutes=40):
        return int(wake.timestamp()) + 1
    return None


def get_runs(workflow):
    return github(f'/actions/workflows/{workflow}/runs?branch=main&per_page=8')['workflow_runs']


def dispatch(workflow, inputs):
    github(f'/actions/workflows/{workflow}/dispatches', {'ref': 'main', 'inputs': inputs})


def notify(state, escalated, resolved):
    owner = os.environ['GITHUB_REPOSITORY'].split('/')[0]
    for component in escalated:
        row = state['open'][component]
        if row.get('issue'):
            continue
        try:
            result = github('/issues', {
                'title': f'Publication incident · {component}',
                'body': f'@{owner} {row["reason"]}\n\nStarted {row["started_at"]}. '
                        f'Recovery attempts: {len(row["attempts"])}. '
                        f'[Operational evidence](../../blob/operations/production/health.json).',
            })
            row['issue'] = result['number']
        except urllib.error.HTTPError as error:
            print(f'Incident notification unavailable (GitHub HTTP {error.code})')
    for row in resolved:
        if not row.get('issue'):
            continue
        try:
            github(f'/issues/{row["issue"]}/comments', {
                'body': f'@{owner} Recovery confirmed at {row["resolved_at"]}. '
                        f'Public build {row["evidence"]["public_run"]} was checked at {row["evidence"]["checked_at"]}.',
            })
            github(f'/issues/{row["issue"]}', {'state': 'closed'}, method='PATCH')
        except urllib.error.HTTPError as error:
            print(f'Resolution notification unavailable (GitHub HTTP {error.code})')


def main():
    current = now()
    prior, _ = operations('health')
    receipt, _ = operations('releases')
    desired = read(ROOT / 'data/edition-head.json', {})
    news, releases = get_runs(NEWSROOM), get_runs(PUBLICATION)
    public = public_status()
    findings = signals(current, news, releases, desired, public, receipt, prior)
    stale_monitor = external_heartbeat()
    if stale_monitor:
        findings['external_monitor'] = ('external_monitor', stale_monitor, None, {})
    actions, escalated, resolved = stage_incidents(
        prior, findings, public, current, desired.get('last_successful_newsroom'))
    store_operations('health', lambda _: prior)
    # Prioritise publishing work already saved. A second intervention can wait one check.
    for component, workflow, inputs in actions[:1]:
        attempt = prior['open'][component]['attempts'][-1]
        try:
            if not active(get_runs(workflow)):
                dispatch(workflow, inputs)
                attempt['result'] = 'dispatched'
            else:
                attempt['result'] = 'active_run_preempted_dispatch'
        except (OSError, ValueError) as error:
            attempt['result'] = f'dispatch_failed_{getattr(error, "code", type(error).__name__)}'
    notify(prior, escalated, resolved)
    store_operations('health', lambda _: prior)
    wake = next_model_check(desired, news, prior.get('open', {}).get('newsroom'), current)
    if wake and os.getenv('GITHUB_OUTPUT'):
        with Path(os.environ['GITHUB_OUTPUT']).open('a') as output:
            output.write(f'model_check_at={wake}\n')
    summary = {'at': current.isoformat(), 'public_run': prior.get('public_run'),
               'conditions': {component: finding[1] for component, finding in findings.items()},
               'intervention': actions[:1], 'last_check': prior['last_check']}
    print('PUBLICATION_WATCH:', json.dumps(summary))
    if os.getenv('GITHUB_STEP_SUMMARY'):
        with Path(os.environ['GITHUB_STEP_SUMMARY']).open('a') as report:
            report.write('## Pipeline health\n\n' + '\n'.join(f'- {key} — {value}' for key, value in summary.items()) + '\n')


if __name__ == '__main__':
    main()
