// Shared by the real Development journey and the isolated browser preflight.
// Inspect the actual responses that the page used. Never replay a submission.
const assert = require("node:assert/strict");

async function checkPublishedPlan(page, id, status) {
  const jobPath = "/api/jobs/" + id;
  const isPath = (response, suffix) => response.request().method() === "GET" &&
    new URL(response.url()).pathname === jobPath + suffix && response.status() === 200;
  let submitted = false;
  const watch = request => {
    if (request.method() === "POST" && new URL(request.url()).pathname === "/api/jobs") submitted = true;
  };
  page.on("request", watch);
  try {
    const [summary, patterns] = await Promise.all([
      page.waitForResponse(r => isPath(r, "/status"), { timeout: 20000 }),
      page.waitForResponse(r => isPath(r, "/patterns"), { timeout: 20000 }),
      page.reload(),
    ]);
    const job = await summary.json();
    const result = await patterns.json();
    assert.equal(job.state, "COMPLETED");
    assert.equal(job.id, id);
    assert.equal(job.result_status, status);
    assert.equal(job.result.status, status);
    assert.equal(job.result.verification.valid, true);
    assert.match(job.result_revision, /^[a-f0-9]{24}$/);
    assert.equal(new URL(patterns.url()).searchParams.get("revision"), job.result_revision);
    assert.equal(result.result_revision, job.result_revision);
    assert.equal(result.total, job.pattern_count);
    assert(result.total > 0 && result.items.length > 0 && result.offset === 0);
    await page.getByTestId("pattern-" + result.items[0].id).waitFor({ state: "visible" });
    await page.getByTestId("export-csv-btn").waitFor({ state: "visible" });
    assert.equal(await page.getByTestId("job-status-badge").getAttribute("data-status"), status);
    assert.equal(await page.getByTestId("unpublished-result").count(), 0);
    assert.equal(await page.getByTestId("incompatible-result").count(), 0);
    assert(!submitted);
  } finally {
    page.off("request", watch);
  }
}

module.exports = { checkPublishedPlan };
