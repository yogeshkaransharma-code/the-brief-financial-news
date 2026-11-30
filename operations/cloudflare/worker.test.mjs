import assert from "node:assert/strict";
import { test } from "node:test";
import { assess } from "./worker.mjs";

const current = Date.parse("2026-11-30T18:00:00Z");
const timestamp = minutes => new Date(current - minutes * 60_000).toISOString();
const healthy = {
  current, manifest: { run_id: "123", archive_key: "abc" },
  homepage: "The Financial Edition archive.html",
  head: { archive_key: "abc", last_editorial_assessment: timestamp(36) },
  primary: { last_check: timestamp(10) }, runs: [{ status: "completed", conclusion: "success" }]
};

test("a healthy assessment does not wake GitHub", () => {
  assert.deepEqual(assess(healthy), { publicHealthy: true, reasons: [], wake: false });
});
test("an independent check detects GitHub scheduler failure and missed newsroom", () => {
  const result = assess({ ...healthy, primary: {}, head: { ...healthy.head, last_editorial_assessment: timestamp(67) } });
  assert.deepEqual(result.reasons, ["github_watchdog_heartbeat_stale", "newsroom_assessment_overdue"]);
  assert.equal(result.wake, true);
});
test("watchdog overlap suppresses a second dispatch", () => {
  const result = assess({ ...healthy, primary: {}, runs: [{ status: "queued" }] });
  assert.equal(result.wake, false);
});
test("a saved edition mismatch is detected when the site is up", () => {
  const result = assess({ ...healthy, head: { ...healthy.head, archive_key: "next" } });
  assert.equal(result.wake, true);
  assert.deepEqual(result.reasons, ["saved_public_mismatch"]);
});
test("independent public outage confirmation does not equate a response with reading the edition", () => {
  const result = assess({ ...healthy, homepage: "Server failure" });
  assert.equal(result.publicHealthy, false);
  assert.equal(result.wake, true);
});
test("a dead external scheduler exposes a stale health response", async () => {
  const { default: worker } = await import("./worker.mjs");
  const STATE = {
    prepare: () => ({
      first: async () => ({ last_report: JSON.stringify({ at: new Date(Date.now() - 26 * 60_000) }) })
    })
  };
  const response = await worker.fetch(new Request("https://watchdog.example.workers.dev/health"), { STATE });
  assert.equal(response.status, 503);
});

test("an editorial correction does not repeatedly redeploy the same saved checkpoint", () => {
  const manifest = { ...healthy.manifest, archive_key: "corrected", newsroom_run_id: "55", newsroom_archive_key: "abc" };
  const result = assess({ ...healthy, manifest, head: { ...healthy.head, newsroom_run_id: "55" } });
  assert.deepEqual(result, { publicHealthy: true, reasons: [], wake: false });
});
