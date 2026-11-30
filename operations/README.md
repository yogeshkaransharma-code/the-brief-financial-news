# Production operations

## Release flow

The newsroom collects source announcements, restores validated checkpoints, and records Gemini reservations before requesting generation. The existing evidence, dates, scope and duplicate checks protect the saved article ledger. Receipt fields in `data/edition-head.json` show the last newsroom assessment, the last successful newsroom cycle, the last model generation, the last article save and the expected public archive checksum.

The newsroom requests `publish-site.yml` after saving an edition that differs from the public site. Publication uses no Gemini. The publisher renders the latest saved revision, verifies the archive and article pages, checks every public article ID against the previous release, and creates a Pages artifact named for the run and attempt. The deploy job downloads that exact artifact and sends its numeric ID to Pages after checking availability. It makes one deployment POST and reconciles uncertain responses before recovery tries another build. Deployments serialize through one concurrency group.

The live verification compares the served attempt and complete archive against the artifact, checks new article bodies and timestamps, and runs reader journeys at 390 px and 1440 px. The state branch stores deployment receipts and incident history independently of the Pages cache.

- [Newsroom receipt](../data/edition-head.json)
- [Publication workflow](https://github.com/yogeshkaransharma-code/the-brief-financial-news/actions/workflows/publish-site.yml)
- [Watchdog workflow](https://github.com/yogeshkaransharma-code/the-brief-financial-news/actions/workflows/public-site-health.yml)
- [Public build marker](https://thefinancialedition.com/data/build.json)
- [Release receipts](https://github.com/yogeshkaransharma-code/the-brief-financial-news/blob/operations/production/releases.json)
- [Health and incident history](https://github.com/yogeshkaransharma-code/the-brief-financial-news/blob/operations/production/health.json)

## Recovery and rollback

The GitHub watchdog checks every 10 minutes and after a publication run. It investigates at 45 minutes and restarts a missed newsroom at 65 minutes if no newsroom job is active. A stale saved edition starts publication only. Two observations are required to act on a public outage. Failed interventions have a bounded three-attempt budget and 10, 20 and 40-minute spacing. An unresolved material incident gets one GitHub issue. Resolution is posted after a public check. The independent hourly ChatGPT watch can wake the GitHub watchdog using its existing repository access.

If the site serves the failed release and full public verification fails, the controller can deploy the previously verified source revision. For operator rollback, open **Publish saved Financial Edition** in Actions and select **Run workflow** on `main`. Supply a verified `source_sha` from the release receipts in `rollback_sha`. The workflow rebuilds that historical revision and verifies the public result. To restore the forward edition after correction, use the same workflow with `rollback_sha` empty. All articles remain in the Git ledger. The [pre-repair branch](https://github.com/yogeshkaransharma-code/the-brief-financial-news/tree/backup/before-publishing-repair-2026-11-30) is a repository rollback point. Revert the engineering commits with a new commit if code itself must be reverted, preserving subsequent newsroom commits.

## Cloudflare external watchdog

The Worker, D1 schema and local tests are under `operations/cloudflare`. It checks the public homepage, build and lead article, the repository's saved checksum, and the GitHub watchdog heartbeat every 10 minutes. A stale or failing pipeline can wake only the GitHub watchdog through this program. D1 records the observation and uses a lease and cooldown to avoid overlapping wake-ups. The GitHub controller still selects and bounds the actual recovery. Its own heartbeat is available at the Worker's `/health` route.

Activation needs access to a Cloudflare Workers Free account and a repository-specific GitHub fine-grained token with **Actions: Read and write**. Store that token as the Worker secret `GITHUB_ACTIONS_TOKEN`. It does not need Contents, Pages, Issues or organisation access.

1. In the Workers Free account, create a D1 database named `financial-edition-operations`.
2. In `operations/cloudflare`, copy `wrangler.example.toml` to `wrangler.toml` and put the database ID in the binding. Run `npx wrangler d1 execute financial-edition-operations --remote --file schema.sql`, then `npx wrangler deploy` and `npx wrangler secret put GITHUB_ACTIONS_TOKEN`.
3. Verify two consecutive scheduled observations through `/health`. Set the GitHub repository variable `BRIEF_EXTERNAL_HEALTH_URL` to the verified Worker URL ending in `/health` so the GitHub watchdog can detect a stale external heartbeat.
4. Optional outage email can come from a free Healthchecks.io check at a 10-minute interval with a 20-minute grace period. Store its private ping URL in `HEALTHCHECKS_PING` as a Worker secret. The Worker withholds the success ping when the GitHub API is unavailable or the independent probe itself fails.

At 10-minute intervals this is 144 scheduled observations per day. The Workers Free account offers five cron triggers, 100,000 requests per day and 10 ms CPU per invocation. D1 Free offers 5 GB storage, five million rows read per day and 100,000 rows written per day. The small status documents and indexed state fit within these quotas. [Workers limits](https://developers.cloudflare.com/workers/platform/limits/) · [D1 limits](https://developers.cloudflare.com/d1/platform/pricing/) · [Healthchecks plans](https://healthchecks.io/pricing/)

The GitHub scheduler is best effort. GitHub and Gemini outages can delay new work while the last valid Pages edition stays in place. A technical pass does not replace editorial judgement on potential defamation, competing interpretations or substantive factual claims. The weekly checks and Dependabot raise dependency changes for review. Repository variable `GEMINI_FREE_DAILY_LIMIT` is optional and should reflect the real limit visible in Google AI Studio. When supplied, the newsroom saves a 10% reserve. Without it, the existing per-run cap and cooldowns apply.

## Test commands

```sh
python -m pip install -r scripts/requirements-newsroom.txt
python scripts/run_checks.py
python scripts/build_public.py
python scripts/verify_public.py
node --test operations/cloudflare/worker.test.mjs
```
