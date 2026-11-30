const WATCHDOG = "public-site-health.yml";
const ACTIVE = new Set(["queued", "pending", "requested", "waiting", "in_progress"]);
const TIMEOUT = 8_000;

function age(timestamp, current) {
  const started = Date.parse(timestamp);
  return Number.isFinite(started) ? Math.max(0, current - started) / 60_000 : Infinity;
}

export function assess({ manifest, homepage, head, primary, runs, current }) {
  const latest = runs[0];
  const busy = runs.some(run => ACTIVE.has(run.status));
  const publicHealthy = Boolean(manifest?.run_id && homepage?.includes("The Financial Edition") &&
    homepage.includes("archive.html"));
  const reasons = [];
  if (!publicHealthy) reasons.push("public_probe_failed");
  const sameCheckpoint = !manifest?.rollback && head?.newsroom_run_id &&
    head.newsroom_run_id === manifest?.newsroom_run_id && head.archive_key === manifest?.newsroom_archive_key;
  if (head?.archive_key && head.archive_key !== manifest?.archive_key && !sameCheckpoint) reasons.push("saved_public_mismatch");
  if (age(primary?.last_check, current) > 25) reasons.push("github_watchdog_heartbeat_stale");
  if (age(head?.last_editorial_assessment, current) >= 65) reasons.push("newsroom_assessment_overdue");
  const failed = latest && ["failure", "timed_out", "startup_failure"].includes(latest.conclusion);
  if (failed) reasons.push("github_watchdog_failed");
  return { publicHealthy, reasons, wake: Boolean(reasons.length && !busy) };
}

async function fetchBounded(url, options = {}) {
  const result = await fetch(url, { ...options, redirect: "error", signal: AbortSignal.timeout(TIMEOUT) });
  if (!result.ok) throw new Error(`HTTP ${result.status}`);
  return result;
}

async function tick(env) {
  const current = Date.now();
  const lease = await env.STATE.prepare(
    "UPDATE watchdog SET lease_until=? WHERE id=1 AND lease_until<? RETURNING last_dispatch"
  ).bind(current + 90_000, current).first();
  if (!lease) return;
  let report = { at: new Date(current).toISOString(), reasons: [], publicHealthy: false };
  let wake = false;
  const repo = "yogeshkaransharma-code/the-brief-financial-news";
  const github = `https://api.github.com/repos/${repo}`;
  const site = "https://thefinancialedition.com/";
  const noCache = { headers: { "Cache-Control": "no-cache" } };
  const githubJSON = async path => (await fetchBounded(github + path, {
    headers: { Authorization: `Bearer ${env.GITHUB_ACTIONS_TOKEN}`, Accept: "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "Financial-Edition-Watchdog" }
  })).json();
  const rawJSON = async path => (await fetchBounded(`https://raw.githubusercontent.com/${repo}/${path}?external=${current}`, noCache)).json();
  const publicRead = async path => fetchBounded(site + path + `?external=${current}`, noCache);
  try {
    const [manifest, homepage, head, primary, runs] = await Promise.allSettled([
      publicRead("data/build.json").then(result => result.json()),
      publicRead("").then(result => result.text()),
      rawJSON("main/data/edition-head.json"),
      rawJSON("operations/production/health.json"),
      githubJSON(`/actions/workflows/${WATCHDOG}/runs?branch=main&per_page=6`)
    ]);
    const lead = manifest.value?.lead_article;
    let publicHome = homepage.value;
    if (lead) {
      try {
        if (!/^story\/[a-z\d-]+\.html$/.test(lead)) throw new Error("Invalid story path");
        const story = await (await publicRead(lead)).text();
        if (!story.includes('class="article-body"')) throw new Error("Missing report body");
      } catch {
        publicHome = undefined;
      }
    }
    const result = assess({ manifest: manifest.value, homepage: publicHome, head: head.value,
      primary: primary.value, runs: runs.value?.workflow_runs ?? [], current });
    report = { ...report, ...result };
    if (runs.status === "rejected") {
      report.reasons.push("github_actions_unavailable");
    } else if (result.wake && current - (lease.last_dispatch || 0) >= 25 * 60_000) {
      // Reserve before the POST. An inconclusive first request must not be repeated immediately.
      await env.STATE.prepare("UPDATE watchdog SET last_dispatch=? WHERE id=1").bind(current).run();
      const response = await fetchBounded(github + `/actions/workflows/${WATCHDOG}/dispatches`, {
        method: "POST",
        headers: { Authorization: `Bearer ${env.GITHUB_ACTIONS_TOKEN}`, Accept: "application/vnd.github+json",
          "Content-Type": "application/json", "User-Agent": "Financial-Edition-Watchdog" },
        body: JSON.stringify({ ref: "main" })
      });
      wake = response.ok;
    }
  } catch {
    report.reasons.push("external_probe_failed");
  } finally {
    report.dispatched = wake;
    await env.STATE.batch([
      env.STATE.prepare("UPDATE watchdog SET lease_until=0, last_report=? WHERE id=1").bind(JSON.stringify(report)),
      env.STATE.prepare("INSERT INTO checks (at, healthy, reasons, dispatched) VALUES (?, ?, ?, ?)")
        .bind(current, report.publicHealthy && !report.reasons.length ? 1 : 0, JSON.stringify(report.reasons), wake ? 1 : 0),
      env.STATE.prepare("DELETE FROM checks WHERE at < ?").bind(current - 14 * 24 * 60 * 60_000)
    ]);
  }
  if (env.HEALTHCHECKS_PING && !report.reasons.includes("github_actions_unavailable") &&
      !report.reasons.includes("external_probe_failed")) {
    await fetchBounded(env.HEALTHCHECKS_PING, { method: "POST", body: "Independent publication check completed" });
  }
}

export default {
  scheduled(_trigger, env, ctx) {
    ctx.waitUntil(tick(env));
  },
  async fetch(request, env) {
    if (request.method !== "GET" || new URL(request.url).pathname !== "/health") {
      return new Response("Not found", { status: 404 });
    }
    const row = await env.STATE.prepare("SELECT last_report FROM watchdog WHERE id=1").first();
    const report = row?.last_report && JSON.parse(row.last_report);
    return Response.json(report || { at: null, reasons: ["no_check_recorded"] },
      { status: report && age(report.at, Date.now()) <= 25 ? 200 : 503,
        headers: { "Cache-Control": "no-store" } });
  }
};
