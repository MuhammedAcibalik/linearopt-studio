/* Chromium measurements on the authenticated Vite editor and isolated real API. */
const assert = require('node:assert/strict');
const { expect } = require('@playwright/test');

const thresholds = {
  parse_ms: 50,
  apply_to_two_frames_ms: 300,
  edit_to_two_frames_ms: 200,
  page_to_two_frames_ms: 250,
  scroll_to_two_frames_ms: 200,
  renderer_heap_delta_bytes: 30 * 1024 * 1024,
};

function fixture(rows, pieces) {
  return Array.from({ length: rows }, (_, i) => ({
    code: `P${String(i + 1).padStart(4, '0')}`,
    length_mm: String(200 + (i % 301)),
    quantity: Math.floor(pieces / rows) + Number(i < pieces % rows),
    material: 'DEFAULT',
  }));
}

async function measureInteraction(page, selector, event, action) {
  await page.evaluate(({ selector, event }) => {
    window.__linearoptInteractionMs = null;
    const target = document.querySelector(selector);
    if (!target) throw new Error('measurement_target_missing');
    target.addEventListener(event, () => {
      const started = performance.now();
      requestAnimationFrame(() => requestAnimationFrame(() => {
        window.__linearoptInteractionMs = performance.now() - started;
      }));
    }, { once: true, capture: true });
  }, { selector, event });
  await action();
  await page.waitForFunction(() => window.__linearoptInteractionMs !== null);
  return page.evaluate(() => Math.round(window.__linearoptInteractionMs * 10) / 10);
}

async function testLargeInput({ page, base, backend, terminal, report, save }) {
  report.large_input = { status: 'FAIL', thresholds, samples: [], backend_limits: {} };
  const evidence = report.large_input;
  const openEditor = async () => {
    await page.goto(base + '/app/optimize');
    await page.getByTestId('paste-parts-btn').waitFor();
  };
  await openEditor();
  await page.getByTestId('paste-parts-btn').click();
  await page.getByTestId('paste-textarea').fill('VALID;250;42\n\nBAD;125;7x\nTRUNCATED;50\nBAD-PRECISION;1.001;2\nAMBIGUOUS;250;100,000');
  await page.getByTestId('paste-apply').click();
  const issues = page.getByTestId('paste-issues');
  await expect(issues.locator('li')).toHaveCount(4);
  for (const row of [3, 4, 5, 6]) await expect(issues).toContainText(`Row ${row}`);
  await page.keyboard.press('Escape');
  await expect(page.getByTestId('part-row-range')).toHaveText('1–3 / 3 rows');
  const quantityInput = page.getByTestId('part-0-quantity');
  await quantityInput.fill('1.5');
  let invalidPosts = 0;
  const countInvalid = (request) => {
    if (request.method() === 'POST' && new URL(request.url()).pathname === '/api/jobs') invalidPosts++;
  };
  page.on('request', countInvalid);
  try {
    await page.getByTestId("editor-step-3").click();
    await page.getByTestId('run-optimization-btn').click();
    await expect(page.getByText(/Row 1 · Enter a whole quantity/)).toBeVisible();
    assert.equal(invalidPosts, 0);
  } finally {
    page.off('request', countInvalid);
  }
  evidence.invalid_rows = 'PASS';

  for (const [rows, pieces] of [[300, 50_000], [300, 100_000], [600, 50_000], [600, 100_000]]) {
    const expected = fixture(rows, pieces);
    const input = expected.map(row => [row.code, row.length_mm, row.quantity, row.material].join('\t')).join('\n');
    await openEditor();
    const cdp = await page.context().newCDPSession(page);
    const sample = { rows, pieces, solver_budget_s: 5 };
    report.journey_step = 'industrial_ui_measurement';
    evidence.samples.push(sample);
    save();
    try {
      const before = await cdp.send('Runtime.getHeapUsage');
      const timings = await page.evaluate(async input => {
        const { parsePastedParts } = await import('/src/lib/part-input.ts');
        // Warm the module before measurement, then retain the slowest of five runs.
        parsePastedParts(input);
        return Array.from({ length: 5 }, () => {
          const start = performance.now();
          parsePastedParts(input);
          return performance.now() - start;
        });
      }, input);
      sample.parse_ms = Math.round(Math.max(...timings) * 10) / 10;
      await page.getByTestId('paste-parts-btn').click();
      await page.getByTestId('paste-textarea').fill(input);
      sample.apply_to_two_frames_ms = await measureInteraction(page, '[data-testid=paste-apply]', 'click',
        () => page.getByTestId('paste-apply').click());
      await expect(page.getByTestId('part-row-range')).toHaveText(`1–50 / ${rows} rows`);
      await expect(page.getByTestId('part-table').locator('tbody tr')).toHaveCount(50);

      const target = page.getByTestId('part-0-quantity');
      sample.edit_to_two_frames_ms = await measureInteraction(page, '[data-testid=part-0-quantity]', 'input',
        () => target.fill(String(expected[0].quantity + 1)));
      await page.getByTestId('part-1-quantity').fill(String(expected[1].quantity - 1));
      expected[0].quantity++;
      expected[1].quantity--;

      sample.page_to_two_frames_ms = await measureInteraction(page, '[data-testid=part-next-page]', 'click',
        () => page.getByTestId('part-next-page').click());
      await expect(page.getByTestId('part-row-range')).toHaveText(`51–100 / ${rows} rows`);
      await expect(page.getByTestId('part-50-code')).toHaveValue(expected[50].code);
      for (let pageNumber = 2; pageNumber < rows / 50; pageNumber++) {
        await page.getByTestId('part-next-page').click();
      }
      await expect(page.getByTestId('part-row-range')).toHaveText(`${rows - 49}–${rows} / ${rows} rows`);
      await expect(page.getByTestId(`part-${rows - 1}-code`)).toHaveValue(expected[rows - 1].code);
      sample.scroll_to_two_frames_ms = await page.getByTestId('part-table').evaluate(async table => {
        table.scrollIntoView({ block: 'start' });
        const before = window.scrollY;
        const start = performance.now();
        window.scrollBy({ top: 400, behavior: 'instant' });
        await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
        if (window.scrollY <= before) throw new Error('table_scroll_did_not_move');
        const box = table.getBoundingClientRect();
        if (box.bottom <= 0 || box.top >= window.innerHeight) throw new Error('table_not_visible_after_scroll');
        return Math.round((performance.now() - start) * 10) / 10;
      });
      const after = await cdp.send('Runtime.getHeapUsage');
      const dom = await cdp.send('Memory.getDOMCounters');
      sample.renderer_heap_before_bytes = before.usedSize;
      sample.renderer_heap_after_bytes = after.usedSize;
      sample.renderer_heap_delta_bytes = after.usedSize - before.usedSize;
      sample.renderer_nodes = dom.nodes;
      sample.rendered_part_rows = await page.getByTestId('part-table').locator('tbody tr').count();

      await page.getByTestId('stock-0-length_mm').fill('1000');
      await page.getByTestId("editor-step-2").click();
      for (const key of ['kerf_mm', 'head_trim_mm', 'tail_trim_mm', 'min_remnant_mm']) {
        await page.getByTestId('rule-' + key).fill('0');
      }
      await page.getByTestId('time-limit-input').fill(String(sample.solver_budget_s));
      report.journey_step = 'industrial_submission';
      const responsePromise = page.waitForResponse(r => r.url() === backend + '/api/jobs' && r.request().method() === 'POST');
      const started = Date.now();
      await page.getByTestId("editor-step-3").click();
      await page.getByTestId('run-optimization-btn').click();
      const response = await responsePromise;
      sample.submission_status = response.status();
      assert.equal(sample.submission_status, 201);
      sample.payload_bytes = Buffer.byteLength(response.request().postData());
      const body = response.request().postDataJSON();
      assert.deepEqual(body.problem.parts, expected);
      const admitted = await response.json();
      assert.deepEqual(admitted.input.parts, expected);
      assert.equal(new Set(admitted.input.parts.map(part => part.code)).size, rows);
      assert.equal(admitted.input.parts.reduce((total, part) => total + part.quantity, 0), pieces);
      sample.payload_exact = true;

      if (rows === 600 && pieces === 100_000) {
        await page.getByTestId('cancel-job-btn').click();
        await page.waitForURL(/\/app\/jobs\/[a-f0-9-]+$/);
      }
      report.journey_step = 'industrial_wait_for_terminal';
      const job = await terminal(page, admitted.id);
      sample.terminal_ms = Date.now() - started;
      sample.state = job.state;
      sample.proof_status = job.result_status ?? null;
      sample.verifier_valid = job.result?.verification?.valid ?? null;
      sample.attempts = (job.result?.attempts ?? []).map(attempt => ({
        solver: attempt.solver, outcome: attempt.outcome,
        duration_s: attempt.duration_s ?? null, peak_rss_mb: attempt.peak_rss_mb ?? null,
      }));
      sample.verified_pieces = job.result?.kpis?.pieces ?? null;
      sample.gap = job.result?.bounds?.gap ?? null;
      sample.first_feasible_s = job.result?.timings?.first_feasible_s ?? null;
      sample.proven_levels = job.result?.certification?.levels_proven ?? null;
      sample.optimum_time_s = job.result?.certification?.level_records?.at(-1)?.proven_by_s ?? null;
      if (rows === 600 && pieces === 100_000) {
        assert.equal(job.state, 'CANCELLED');
      } else {
        assert.equal(job.state, 'COMPLETED');
        assert(['FEASIBLE_NOT_PROVEN', 'GLOBAL_OPTIMAL'].includes(job.result_status));
        assert.equal(sample.verified_pieces, pieces);
        assert.equal(sample.verifier_valid, true);
        if (job.result_status === 'GLOBAL_OPTIMAL') {
          assert.equal(job.result.certification.guarantee, 'independent_global');
          assert.equal(sample.proven_levels, body.problem.objectives.length);
        }
      }
    } finally {
      save();
      await cdp.detach();
    }
  }
  report.journey_step = 'industrial_backend_limits';
  const credentials = await page.evaluate(async () => ({
    authorization: 'Bearer ' + await window.Clerk.session.getToken(),
    'x-org-id': localStorage.getItem('lo.org'),
  }));
  const post = (data, headers = credentials) => page.request.post(backend + '/api/jobs', { data, headers, timeout: 15_000 });
  const stocks = [{ code: 'S', length_mm: '1000' }];
  const count = await post({ problem: { stocks, parts: fixture(2001, 2001) } });
  evidence.backend_limits.rows = count.status();
  assert.equal(count.status(), 422);
  assert((await count.json()).error.details.some(detail => detail.loc.at(-1) === 'parts'));
  const qty = await post({ problem: { stocks, parts: [{ ...fixture(1, 1)[0], quantity: 1_000_000_000_001 }] } });
  evidence.backend_limits.per_row_quantity = qty.status();
  assert.equal(qty.status(), 422);
  assert((await qty.json()).error.details.some(detail => detail.loc.at(-1) === 'quantity'));
  // The payload-size gate runs before authentication and body parsing.
  const oversized = await post({ padding: 'x'.repeat(2 * 1024 * 1024) }, {});
  evidence.backend_limits.body_bytes = oversized.status();
  assert.equal(oversized.status(), 413);

  report.journey_step = 'industrial_worker_timeout';
  const timeoutProblem = fixture(600, 100_000);
  const submittedAt = Date.now();
  const stalled = await post({
    name: 'Synthetic native solver timeout',
    problem: { stocks, parts: timeoutProblem },
    solvers: ['exact'],
    time_limit_s: 1,
    inject_failures: { exact: 'timeout' },
  });
  assert.equal(stalled.status(), 201);
  const timed = await terminal(page, (await stalled.json()).id);
  const attempt = timed.result?.attempts?.find(candidate => candidate.solver === 'exact');
  evidence.worker_timeout = {
    simulated_stall: true, rows: timeoutProblem.length, pieces: 100_000, solver_budget_s: 1,
    terminal_ms: Date.now() - submittedAt, state: timed.state,
    proof_status: timed.result_status, solver_outcome: attempt?.outcome ?? null,
    verifier_valid: timed.result?.verification?.valid ?? null,
  };
  assert.equal(attempt?.outcome, 'timeout');
  assert.equal(timed.result_status, 'FEASIBLE_NOT_PROVEN');
  assert.equal(timed.result?.verification?.valid, true);

  for (const sample of evidence.samples) {
    for (const [metric, limit] of Object.entries(thresholds)) {
      assert(sample[metric] <= limit, `${metric} exceeded threshold for ${sample.rows}/${sample.pieces}`);
    }
  }
  evidence.status = 'PASS';
}
module.exports = testLargeInput;
