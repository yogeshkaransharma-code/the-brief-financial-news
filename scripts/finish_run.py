"""Append the editorial stage result; public verification has its own receipt."""
import datetime as dt
import json
import os
from pathlib import Path
root=Path(__file__).resolve().parents[1]
state_path=root/'data/status.json'
state=json.loads(state_path.read_text()) if state_path.exists() else {}
record={k:state.get(k) for k in ['run_id','event','run_url','editorial_outcome','published_this_run','publisher_links','discovery_headlines','source_coverage_status','fresh_source_candidates','verified_by_sector','ai_budget','pipeline_metrics','candidate_outcomes','source_fallbacks','publication_policy','independent_review','articles_ready_to_publish','technical_status','pipeline_condition']}
record['commissioned_stories']=state.get('editorial_selection',{}).get('selected',[])
record['checked_at'] = state['checked_at']
from release_state import operations, read
publication = read(root / 'generated-drafts/publication-report.json', {})
record['saved_article_ids'] = [article['id'] for article in publication.get('published', [])]
path=root/'data/run-history.json'
try:history=json.loads(path.read_text())
except (OSError,ValueError):history=[]
history=[x for x in history if x.get('run_id')!=record.get('run_id')]
history.append(record)
from operational_report import join_verified_releases
if os.getenv('GH_TOKEN'):
 try:
  releases, _ = operations('releases')
  join_verified_releases(history, releases.get('recent_attempts', []))
 except (OSError, ValueError) as error:
  print('Release receipts temporarily unavailable for historical reporting:', type(error).__name__)
from launch_acceptance import evaluate
acceptance=evaluate(history)
(root/'data/launch-acceptance.json').write_text(json.dumps(acceptance,ensure_ascii=False,indent=2)+'\n')
# Retain 14 days at the twice-hourly schedule. Per-candidate detail stays in
# each evidence artifact and current status, avoiding a huge rolling ledger.
record['candidate_outcome_counts']={}
for row in record.pop('candidate_outcomes',[]) or []:
 key=row.get('stage','unknown')+':'+row.get('result','unknown')
 record['candidate_outcome_counts'][key]=record['candidate_outcome_counts'].get(key,0)+1
history=[r for r in history if dt.datetime.fromisoformat(r['checked_at'])>=dt.datetime.now(dt.timezone.utc)-dt.timedelta(days=14)]
path.write_text(json.dumps(history[-1000:],ensure_ascii=False,indent=2)+'\n')
from operational_report import evaluate as reliability
(root/'data/reliability.json').write_text(json.dumps(reliability(history),ensure_ascii=False,indent=2)+'\n')
if os.getenv('GITHUB_STEP_SUMMARY'):
 with open(os.environ['GITHUB_STEP_SUMMARY'],'a') as f:
  f.write('\n## Saved newsroom assessment\n\n'+json.dumps(record,ensure_ascii=False,indent=2)+'\n')
print('EDITORIAL_RECEIPT:',json.dumps(record))

