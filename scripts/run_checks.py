"""One authoritative offline validation entry point; no model or source requests."""
import subprocess
import sys
from pathlib import Path
root=Path(__file__).resolve().parents[1]
checks=[['ai_newsroom.py','--self-test'],['ai_cost_guard.py'],['source_retrieval.py'],['first_party_sources.py'],['source_trace.py'],['same_day_policy.py'],['fresh_sources.py'],['newsroom_v2.py','--self-test'],['financial_consistency.py'],['editorial_gate.py','--self-test'],['test_publishing.py'],['test_editorial_benchmark.py'],['test_autonomous.py'],['test_rebuild.py'],['test_launch_canary.py'],['verify_approved_articles.py']]
checks.insert(-1,['test_launch_edition.py'])
checks.insert(-1,['numeric_evidence.py'])
checks.insert(-1,['market_coverage.py'])

checks.insert(-1,['test_editorial_selection.py'])
checks.insert(-1,['test_editorial_omission.py'])
checks.insert(-1,['test_launch_mandate.py'])
checks.insert(-1,['publication_scope.py'])
checks.insert(-1,['test_regulatory_sources.py'])
checks.insert(-1,['test_feed_relevance.py'])
checks.insert(-1,['test_publisher_feeds.py'])
checks.insert(-1,['test_hourly_desk.py'])
checks.insert(-1,['test_newsroom_recovery.py'])
checks.insert(-1,['test_batch_transport.py'])
checks.insert(-1,['editorial_sentences.py'])
checks.insert(-1,['test_single_pass.py'])
checks.insert(-1,['test_reader_experience.py'])
checks.insert(-1,['test_story_sections.py'])
checks.insert(-1,['test_uk_market_scope.py'])
checks.insert(-1,['home_reporting.py'])
checks.insert(-1,['sector_relevance.py'])
checks.insert(-1,['newsroom_health.py','--self-test'])
checks.insert(-1,['test_publication_recovery.py'])
for c in checks:
    subprocess.run([sys.executable,str(root/'scripts'/c[0])]+c[1:],check=True,cwd=root)
print('OFFLINE_CHECKS_PASSED:',len(checks))


