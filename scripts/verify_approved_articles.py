#!/usr/bin/env python3
"""Check each published article against its immutable source and approval record."""
from __future__ import annotations
import datetime as dt
import hashlib
import json
from pathlib import Path
import re


def fingerprint(article):
    return hashlib.sha256(json.dumps(article, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def validate_article(article, base):
    from urllib.parse import urlsplit
    from same_day_policy import date_in_uk, original_date
    if not isinstance(article, dict) or not re.fullmatch(r"ai-[a-f0-9]{20}", str(article.get("id", ""))):
        raise ValueError("Malformed article ID or record")
    ident = article["id"]
    source = urlsplit(article.get("url", ""))
    if source.scheme != "https" or not source.hostname or not isinstance(article.get("title"), str) or not article["title"].strip():
        raise ValueError("Missing article headline or valid original source")
    blocks = article.get("blocks")
    if not isinstance(blocks, list) or len(blocks) < (1 if article.get("independent_review") is False else 2):
        raise ValueError("Article has no complete body")
    if not all(isinstance(block, list) and len(block) == 2 and all(isinstance(text, str) and text.strip() for text in block) for block in blocks):
        raise ValueError("Article has a malformed heading or paragraph")
    original_date(article)
    date_in_uk(article["published_at"])
    if not article.get("ai_assisted"):
        raise ValueError("The original article feed contains an unlabelled, unreviewed item")
    if not str(article.get("editorial_status", "")).startswith("PUBLISHED:"):
        raise ValueError("An unpublished draft entered the public article feed")
    audit_file = base / "editorial-audits" / (ident + ".json")
    if not audit_file.is_file():
        raise ValueError("Missing signed approval record for " + ident)
    audit = json.loads(audit_file.read_text(encoding="utf-8"))
    if audit.get("article_id") != ident or audit.get("source_url") != article.get("url"):
        raise ValueError("Approval record is associated with another source/article")
    if audit.get("published_article_sha256") != fingerprint(article):
        raise ValueError("Published article changed after editorial approval")
    method=article.get("publication_method","human")
    if method=='autonomous' and audit.get('review_mode')=='single_pass_source_based':
        from single_pass import POLICY
        from same_day_policy import source_recent
        if audit.get('automation_policy_version')!=POLICY or article.get('independent_review') is not False or audit.get('independent_review') is not False:
            raise ValueError('Single-pass writing provenance missing')
        if article.get('reviewed_by') or audit.get('independent_claim_checks') or audit.get('claim_challenge_sentences'):
            raise ValueError('Single-pass article falsely claims independent review')
        if not source_recent(article,dt.datetime.fromisoformat(article['published_at'].replace('Z','+00:00')), max_age_days=4) or not article.get('date_evidence') or audit.get('date_evidence')!=article['date_evidence']:
            raise ValueError('Single-pass article has invalid original source date')
        if article.get('category') not in {'Insurance','Banking'}:
            raise ValueError('Single-pass article outside the publication sectors')
    elif method=="autonomous":
        if audit.get("review_mode")!="autonomous_low_risk":
            raise ValueError("Automated article lacks source-limited approval record")
        if audit.get("automation_policy_version") not in {"limited-autonomy-2026-10-23.1","first-party-newsroom-2026-10-23-v1","daily-24-hour-news-2026-10-23-v2","dated-catchup-newsroom-2026-10-24-v3","strict-uk-same-day-original-news-2026-10-24-v4","verified-original-date-2026-10-25-v5","retrospective-launch-2026-10-24-v1","newsroom-original-reporting-2026-10-25-v6"}:
            raise ValueError("Unknown machine publication policy")
        if audit.get("automation_policy_version") in {"verified-original-date-2026-10-25-v5","newsroom-original-reporting-2026-10-25-v6"}:
            from same_day_policy import original_date, date_in_uk
            if original_date(article)!=date_in_uk(article["published_at"]) or not article.get("date_evidence"):
                raise ValueError("New-policy article has invalid original source date")
            if audit.get("date_evidence")!=article["date_evidence"] or not audit.get("review_headings"):
                raise ValueError("Date or heading evidence missing")
        if audit.get('automation_policy_version')=='retrospective-launch-2026-10-24-v1':
            from same_day_policy import original_date
            issued=dt.datetime.fromisoformat(article['source_published_at'].replace('Z','+00:00'))
            if (original_date(article).isoformat()!='2026-10-24' or article.get('edition_date')!='2026-10-24'
                or not article.get('retrospective_launch') or not audit.get('retrospective_launch')
                or audit.get('edition_date')!='2026-10-24' or article.get('source_time_precision')!='timestamp'
                or not dt.datetime.fromisoformat('2026-10-24T06:00:00+01:00')<=issued<=dt.datetime.fromisoformat('2026-10-24T23:59:59+01:00')
                or dt.datetime.fromisoformat(article['published_at'])<issued
                or not article.get('date_evidence') or audit.get('date_evidence')!=article['date_evidence']
                or not audit.get('review_headings')):
                raise ValueError('Invalid or backdated retrospective launch article')
        if article.get("reviewed_by")!="autonomous-evidence-screening" or audit.get("approved_by_github_actor")!="AUTONOMOUS_PIPELINE_NO_HUMAN":
            raise ValueError("Automated article falsely claims a human reviewer")
        if "no human review" not in article["editorial_status"].lower():
            raise ValueError("Autonomous article must disclose no human review")
    elif method=="ai_source_checked":
        # Explicit assistant-led one-off source check; not a human sign-off
        # or a completed unattended publisher run.
        if audit.get("review_mode")!="assistant_source_checked_v1":
            raise ValueError("AI-authored feature lacks the correct source-review record")
        if audit.get("approved_by_github_actor")!="ASSISTANT_NO_HUMAN_EDITOR" or article.get("reviewed_by")!="assistant-ai-source-review":
            raise ValueError("AI-reviewed article misattributes editorial responsibility")
        if audit.get("human_editor_approval") is not False:
            raise ValueError("AI-written feature cannot claim human editorial approval")
        if not article.get("url","").startswith("https://www.fca.org.uk/data/complaints-data-2026-h1"):
            raise ValueError("Initial AI source-review allowance is limited to the checked FCA article")
        if len(audit.get("claims_checked",[]))<8 or not all(
            claim.get("status","").startswith("SUPPORTED") and claim.get("section")
            for claim in audit["claims_checked"]
        ):
            raise ValueError("Claim register is incomplete or has unresolved entries")
        if not audit.get("source_evidence_sha256"):
            raise ValueError("AI source-review evidence fingerprint missing")
    elif method=="human":
        if not audit.get("approved_by_github_actor") or not article.get("reviewed_by"):
            raise ValueError("Accountable human reviewer is not recorded")
        if article["reviewed_by"] != audit["approved_by_github_actor"]:
            raise ValueError("Article reviewer differs from recorded approval")
    else:
        raise ValueError("Unknown approval mode")
    source_hash_key = "source_evidence_sha256" if method=="ai_source_checked" else "source_snapshot_sha256"
    if not (audit.get("reviewed_draft_sha256") or audit.get('generated_draft_sha256')) or not audit.get(source_hash_key):
        raise ValueError("Article/source evidence version hashes are absent")
    if len(str(audit.get("editor_notes", ""))) < 35:
        raise ValueError("Meaningful editorial approval notes are absent")

def scan(root):
    """Keep the original ledger intact and isolate unverifiable records by identity."""
    base = Path(root) / "data"
    articles = json.loads((base / "articles.json").read_text(encoding="utf-8"))
    if not isinstance(articles, list):
        raise ValueError("The original article feed must be a list")
    accepted, held, seen = [], [], set()
    for index, article in enumerate(articles):
        ident = article.get("id") if isinstance(article, dict) else None
        try:
            validate_article(article, base)
            if ident in seen:
                raise ValueError("Repeated published article ID")
        except (ValueError, TypeError, KeyError, AttributeError, FileNotFoundError) as error:
            held.append({"id": ident if isinstance(ident, str) else None, "row": index, "reason": str(error)[:200]})
        else:
            seen.add(ident)
            accepted.append(article)
    if articles and not accepted:
        raise ValueError("No verifiable articles remain in the saved archive")
    return accepted, held


def validate(root: Path) -> int:
    accepted, held = scan(root)
    if held:
        first = held[0]
        raise ValueError(f"Invalid approved article {first['id']} at row {first['row']}: {first['reason']}")
    print(f"PASS: {len(accepted)} approved, version-locked AI article(s)")
    return len(accepted)


if __name__ == "__main__":
    validate(Path(__file__).resolve().parents[1])
