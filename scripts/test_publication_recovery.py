"""Offline failure drills. No production request, credentials or model calls."""
import datetime as dt
import json
from pathlib import Path
import shutil
import tempfile
import unittest
import urllib.error

from ai_cost_guard import CallBudget
from ai_newsroom import same_development
from deploy_pages import deploy, verified_artifact
from operational_report import join_verified_releases
from recover_schedule import NEWSROOM, PUBLICATION, next_model_check, signals, stage_incidents
from sector_relevance import in_sector_scope
from site_design import desk_for
from uk_market_scope import uk_market_reason
from verify_approved_articles import scan

ROOT = Path(__file__).resolve().parents[1]
CLOCK = dt.datetime(2026, 11, 30, 18, tzinfo=dt.timezone.utc)


def stamp(minutes=0):
    return (CLOCK - dt.timedelta(minutes=minutes)).isoformat()


def workflow(age=30, *, run_id=5, status='completed', conclusion='success'):
    return dict(id=run_id, created_at=stamp(age), status=status, conclusion=conclusion)


class RecoveryTest(unittest.TestCase):
    def setUp(self):
        self.public = {'healthy': True, 'archive_key': 'new', 'run_id': '15',
                       'checked_at': stamp(), 'edition_date': '2026-11-30'}
        self.desired = {'archive_key': 'new', 'pipeline_condition': 'OK'}
        self.verified = {'source_sha': 'a' * 40, 'run_id': '15', 'verified_at': stamp(20)}

    def test_missed_newsroom_investigate_then_dispatch(self):
        warning = signals(CLOCK, [workflow(45)], [], self.desired, self.public, {}, {})
        recover = signals(CLOCK, [workflow(65)], [], self.desired, self.public, {}, {})
        self.assertIsNone(warning['schedule'][2])
        self.assertEqual(recover['schedule'][2], NEWSROOM)

    def test_separate_missed_starts_get_separate_bounded_recoveries(self):
        gap = {'schedule': ('schedule', 'Missing newsroom start', NEWSROOM, {})}
        state = {}
        stage_incidents(state, gap, self.public, CLOCK - dt.timedelta(days=1))
        old = state['open']['schedule']
        old.update(issue=46, escalated_at=stamp(300))
        actions, _, _ = stage_incidents(state, gap, self.public, CLOCK - dt.timedelta(hours=2))
        self.assertEqual(len(actions), 1)
        actions, _, _ = stage_incidents(state, gap, self.public, CLOCK - dt.timedelta(hours=1))
        self.assertEqual(len(actions), 1)
        self.assertEqual(len(old['attempts']), 3)
        for checkpoint in (None, stamp(1500), old['started_at']):
            actions, _, closed = stage_incidents(state, gap, self.public, CLOCK, checkpoint)
            self.assertFalse(actions or closed)
        actions, _, closed = stage_incidents(state, gap, self.public, CLOCK, stamp(120))
        self.assertEqual(closed[0]['issue'], 46)
        self.assertEqual(actions, [('schedule', NEWSROOM, {'reason': 'recovery'})])
        self.assertEqual(len(state['open']['schedule']['attempts']), 1)
        actions, _, closed = stage_incidents(state, gap, self.public, CLOCK, stamp(120))
        self.assertFalse(actions or closed)

    def test_overlapping_newsroom_and_deploy_are_left_active(self):
        found = signals(CLOCK, [workflow(75, status='queued')], [workflow(12, status='in_progress')],
                        self.desired, dict(self.public, archive_key='old'), {}, {})
        self.assertIsNone(found['schedule'][2])
        self.assertIsNone(found['publication'][2])

    def test_saved_but_invisible_build_only(self):
        found = signals(CLOCK, [workflow()], [workflow(20)], self.desired,
                        dict(self.public, archive_key='old'), {}, {})
        self.assertEqual(set(found), {'publication'})
        self.assertEqual(found['publication'][2:], (PUBLICATION, {'reason': 'recovery'}))

    def test_verified_correction_matches_the_same_newsroom_checkpoint(self):
        desired = dict(self.desired, newsroom_run_id='21')
        served = dict(self.public, archive_key='corrected', newsroom_run_id='21', newsroom_archive_key='new')
        self.assertFalse(signals(CLOCK, [workflow()], [], desired, served, {}, {}))
        self.assertIn('publication', signals(CLOCK, [workflow()], [], desired, dict(served, rollback=True), {}, {}))

    def test_run_failure_uses_saved_edition_even_without_deployment_receipt(self):
        found = signals(CLOCK, [workflow()], [workflow(20, conclusion='failure')], self.desired, self.public, {}, {})
        self.assertEqual(found['publication'][2], PUBLICATION)
        self.assertNotIn('rollback_sha', found['publication'][3])

    def test_historical_report_counts_only_verified_articles(self):
        row = {'run_id': '5', 'published_this_run': 1, 'saved_article_ids': ['article']}
        verify = {'run_id': '15', 'newsroom_run_id': '5', 'new_article_ids': ['article'], 'verified_at': stamp()}
        forecasts = [dict(verify, rollback=True), dict(verify, verified_at=None), dict(verify, new_article_ids=[])]
        self.assertNotIn('technical_status', join_verified_releases([row], forecasts)[0])
        self.assertEqual(join_verified_releases([row], [verify])[0]['articles_visible_this_run'], 1)

    def test_confirmed_bad_deploy_uses_known_good_sha_after_two_checks(self):
        public = dict(self.public, healthy=False, run_id='16')
        receipt = {'last_known_good': self.verified,
                   'latest_attempt': dict(run_id='16', source_sha='b' * 40, deployed_at=stamp(20))}
        runs = [workflow(20, run_id=16, conclusion='failure')]
        first = signals(CLOCK, [workflow()], runs, self.desired, public, receipt, {})
        second = signals(CLOCK, [workflow()], runs, self.desired, public, receipt,
                         {'open': {'publication': {'key': 'new', 'checks': 1}}})
        self.assertIsNone(first['publication'][2])
        self.assertEqual(second['publication'][3]['rollback_sha'], self.verified['source_sha'])

    def test_backoff_bounded_and_public_confirmation_required(self):
        state = {}
        mismatch = {'publication': ('new', 'Saved and public edition checksums differ', PUBLICATION, {})}
        for delta in (0, 2, 10, 30, 70):
            moment = CLOCK + dt.timedelta(minutes=delta)
            stage_incidents(state, mismatch, self.public, moment)
        entry = state['open']['publication']
        self.assertEqual(len(entry['attempts']), 3)
        self.assertIsNotNone(entry['escalated_at'])
        _, alerts, resolved = stage_incidents(state, mismatch, self.public, CLOCK + dt.timedelta(hours=2))
        self.assertFalse(alerts)
        self.assertFalse(resolved)
        _, _, resolved = stage_incidents(state, {}, dict(self.public, healthy=False), CLOCK)
        self.assertFalse(resolved)
        _, _, resolved = stage_incidents(state, {}, self.public, CLOCK + dt.timedelta(hours=2))
        self.assertEqual(resolved[0]['evidence']['public_run'], '15')

    def test_remote_reservation_failure_prevents_unmetered_model_call(self):
        ledger = {}
        def fail_reservation(day, requests):
            raise TimeoutError("Reservation unavailable")
        def model(prompt):
            self.fail("The model must not be called without recording its reservation")
        budget = CallBudget(ledger, CLOCK, reserve=fail_reservation)
        with self.assertRaises(TimeoutError):
            budget.call(model, "fixture")
        self.assertEqual(ledger['api_budget']['requests'], 1)

    def test_model_cooldown_does_not_restart_generation(self):
        for reason in ('MODEL_UNAVAILABLE', 'MODEL_CONFIGURATION', 'MODEL_QUOTA_PAUSE'):
            desired = dict(self.desired, pipeline_condition=reason,
                           model_retry_after=(CLOCK + dt.timedelta(minutes=15)).isoformat())
            result = signals(CLOCK, [workflow(30)], [], desired, self.public, {}, {})
            self.assertIsNone(result.get('newsroom', ('', '', None))[2])
        hold = dict(self.desired, pipeline_condition='EDITORIAL_HOLD')
        self.assertFalse(signals(CLOCK, [workflow()], [], hold, self.public, {}, {}))

    def test_transient_provider_check_obeys_deadline_state_and_attempt_budget(self):
        resume = CLOCK + dt.timedelta(minutes=14)
        desired = dict(self.desired, pipeline_condition='MODEL_UNAVAILABLE',
                       model_retry_after=resume.isoformat(), newsroom_run_id='5')
        runs = [workflow(1)]
        incident = {'attempts': []}
        self.assertEqual(next_model_check(desired, runs, incident, CLOCK), int(resume.timestamp()) + 1)
        for condition in ('MODEL_CONFIGURATION', 'MODEL_QUOTA_PAUSE', 'OK'):
            self.assertIsNone(next_model_check(dict(desired, pipeline_condition=condition), runs, incident, CLOCK))
        self.assertIsNone(next_model_check(desired, [workflow(1, run_id=6)], incident, CLOCK))
        self.assertIsNone(next_model_check(desired, runs, {'attempts': [1, 2, 3]}, CLOCK))
        self.assertIsNone(next_model_check(desired, runs, dict(incident, escalated_at=stamp()), CLOCK))
        backoff = {'attempts': [{'at': stamp(15)}, {'at': stamp()}]}
        self.assertEqual(next_model_check(desired, runs, backoff, CLOCK), int(CLOCK.timestamp()) + 1201)
        result = signals(resume + dt.timedelta(seconds=1), runs, [], desired, self.public, {}, {})
        self.assertEqual(result['newsroom'][2], NEWSROOM)

    def test_unavailable_artifact_waits_then_bounded_rebuild_signal(self):
        calls, delays = [], []
        def missing(path):
            calls.append(path)
            raise urllib.error.HTTPError(path, 404, 'Unavailable', {}, None)
        with self.assertRaisesRegex(RuntimeError, 'retry window'):
            verified_artifact(missing, 8, 5, 'github-pages-5-1', sleep=delays.append)
        self.assertEqual(calls, ['/actions/artifacts/8'] * 6)
        self.assertEqual(delays, [1, 2, 4, 8, 16])

    def test_duplicate_artifact_name_cannot_select_other_id(self):
        def metadata(path):
            self.assertEqual(path, '/actions/artifacts/8')
            return dict(id=8, name='github-pages-5-2', size_in_bytes=250, expired=False, workflow_run={'id': 5})
        self.assertEqual(verified_artifact(metadata, 8, 5, 'github-pages-5-2', sleep=lambda _: None)['id'], 8)
        with self.assertRaisesRegex(RuntimeError, 'identity'):
            verified_artifact(metadata, 8, 5, 'github-pages-5-1', sleep=lambda _: None)

    def test_lost_deployment_response_reconciles_without_second_post(self):
        calls = []
        def api(path, body=None):
            calls.append((path, bool(body)))
            if body:
                raise TimeoutError
            return {'status': 'succeed'}
        self.assertEqual(deploy(api, 8, 'a' * 40, 'oidc', sleep=lambda _: None), 'succeed')
        self.assertEqual(sum(post for _, post in calls), 1)

    def test_invalid_and_duplicate_articles_are_isolated(self):
        source = json.loads((ROOT / 'data/articles.json').read_text())[0]
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            audits = root / 'data/editorial-audits'
            audits.mkdir(parents=True)
            shutil.copy(ROOT / 'data/editorial-audits' / f'{source["id"]}.json', audits)
            ledger = root / 'data/articles.json'
            rows = [dict(source, blocks=[]), source, source, None]
            raw = json.dumps(rows)
            ledger.write_text(raw)
            good, held = scan(root)
            self.assertEqual(good, [source])
            self.assertEqual([row['row'] for row in held], [0, 2, 3])
            self.assertEqual(ledger.read_text(), raw)

    def test_related_dwp_headlines_and_actuarial_desk(self):
        self.assertTrue(same_development(
            {'title': 'Burnham points to AI after DWP cyber incident'},
            {'title': 'DWP confirms offline systems resulted from deliberate cyberattack'}))
        self.assertEqual(desk_for({'title': 'Government drops plans for statutory actuarial regulation reform',
                                  'category': 'Banking'}), 'Insurance')

    def test_different_publishers_cover_the_same_quarterly_aon_report(self):
        article = {'title': 'UK commercial insurance market softens as D&O claims rise', 'dateISO': '2026-11-30',
                   'blocks': [['Pricing', "Aon's Q3 2026 Global Insurance Market Insights report shows price reductions."]]}
        duplicate = {'title': 'UK insurance buyers secure major rate reductions in Q3, Aon reports',
                     'dateISO': '2026-11-30',
                     'blocks': [['Pricing', "Aon's Global Insurance Markets Insights Report covers the third quarter."]]}
        next_quarter = dict(duplicate, title='Aon reports on Q4 pricing', blocks=[['Pricing',
                            "Aon's Global Insurance Market Insights Report covers the fourth quarter."]])
        self.assertTrue(same_development(article, duplicate))
        self.assertFalse(same_development(article, next_quarter))

    def test_failed_bank_resolution_cross_source_and_scope(self):
        self.assertTrue(same_development(
            {'title': 'HM Treasury and Bank of England set out administration steps for Bank Sepah International'},
            {'title': 'FCA notes Bank Sepah International intention to enter administration'}))
        self.assertFalse(in_sector_scope({'title': 'Scotland expands winter energy payment to more low-income homes'}))
        self.assertFalse(uk_market_reason(
            {'title': 'NYSIF Anti-Fraud Efforts Saved $32 Million in 2025',
             'url': 'https://www.insurancejournal.com/news/east/2026/11/30/example.htm'},
            'The New York State Insurance Fund has reported the results of its domestic fraud controls. '
            'Previously, the director worked in London.'))


if __name__ == '__main__':
    unittest.main()
