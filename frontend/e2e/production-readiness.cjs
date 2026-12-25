/* Real React/FastAPI/Clerk Development journeys. No route fulfillment, mocked
 * sessions, storageState, screenshots, traces, videos or authentication logging.
 * Identities must be synthetic Development users created for this rehearsal.
 * Input manifest and evidence paths belong OUTSIDE the repository (0600).
 */
process.env.PLAYWRIGHT_DISABLE_FORCED_CHROMIUM_PROXIED_LOOPBACK = '1';
const { chromium, expect } = require('@playwright/test');
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');

const base = process.env.E2E_FRONTEND_URL || 'http://127.0.0.1:3005';
const backend = process.env.E2E_BACKEND_URL || 'http://127.0.0.1:8005';
const output = process.env.E2E_REPORT;
const manifest = process.env.E2E_IDENTITIES;
for (const url of [base, backend]) assert.equal(new URL(url).hostname, '127.0.0.1');
assert(manifest && output && !path.resolve(manifest).startsWith(path.resolve(__dirname, '..') + '/'));
assert(!path.resolve(output).startsWith(path.resolve(__dirname, '..') + '/'));
assert.equal(fs.statSync(manifest).mode & 0o077, 0);
const identities = JSON.parse(fs.readFileSync(manifest, 'utf8'));
const report = { browser: 'Chromium', sandbox: true, authentication: 'real Clerk Development password + email verification', scenarios: [] };
const pages = {};
let browser, org, project, duplicate, material, provenJob, unprovenJob;
const save = () => fs.writeFileSync(output, JSON.stringify(report, null, 2), { mode: 0o600 });
async function scenario(name, fn) {
  const started = Date.now();
  try { await fn(); report.scenarios.push({ name, status: 'PASS', duration_ms: Date.now() - started }); }
  catch { report.scenarios.push({ name, status: 'FAIL', code: 'journey_assertion_or_external_dependency', duration_ms: Date.now() - started }); save(); throw new Error('scenario_failed'); }
  save();
}
async function api(page, method, route, body, tenant = org) {
  return page.evaluate(async ({ backend, method, route, body, tenant }) => {
    const token = await window.Clerk.session.getToken();
    const r = await fetch(backend + '/api' + route, { method,
      headers: { Authorization: 'Bearer ' + token, 'X-Org-Id': tenant || localStorage.getItem('lo.org') || '', 'Content-Type': 'application/json' },
      ...(body === undefined ? {} : { body: JSON.stringify(body) }) });
    return { status: r.status, data: r.headers.get('content-type')?.includes('json') ? await r.json() : null };
  }, { backend, method, route, body, tenant });
}
async function verifyEmailAndLoadWorkspace(page) {
  const otp = page.locator('input[autocomplete=one-time-code]');
  const workspace = page.getByTestId('workspace-switcher');
  await otp.or(workspace).first().waitFor({ timeout: 25000 });
  if (await otp.isVisible()) {
    await page.waitForTimeout(1000);
    await otp.fill('424242');
    const button = page.getByRole('button', { name: /^(Continue|Verify)$/ });
    // Some Clerk configurations submit immediately after all digits are entered.
    if (await otp.isVisible() && await button.count() && await button.first().isEnabled()) await button.first().click();
  }
  report.login_phase = 'awaiting_workspace';
  await workspace.waitFor({ timeout: 40000 });
}

async function signup() {
  const identity = identities.signup;
  assert(identity.email.includes('-signup+clerk_test@'));
  const context = await browser.newContext();
  try {
    const page = await context.newPage();
    page.setDefaultTimeout(20000);
    pages.signup = page;
    // Clerk-issued Development token for registration and its verification requests. The
    // upstream executes sign-up, email verification and session issuance.
    const signupUrl = identity.testing_origin + '/v1/client/sign_ups';
    await page.route(url => {
      const endpoint = url.origin + url.pathname;
      return endpoint === signupUrl || endpoint.startsWith(signupUrl + '/');
    }, async route => {
      if (route.request().method() !== 'POST') return route.continue();
      const url = new URL(route.request().url());
      url.searchParams.set('__clerk_testing_token', identity.testing_token);
      await route.continue({ url: url.toString() });
    });
    page.on('response', async response => {
      const url = new URL(response.url());
      const endpoint = url.origin + url.pathname;
      if (!endpoint.startsWith(signupUrl) || response.request().method() !== 'POST') return;
      const phase = endpoint === signupUrl ? 'create' : url.pathname.split('/').at(-1);
      if (!['create', 'prepare_verification', 'attempt_verification'].includes(phase)) return;
      const result = { status: response.status() };
      report.signup.provider[phase] = result;
      try {
        const data = await response.json();
        const safe = values => (Array.isArray(values) ? values : [])
          .filter(code => typeof code === 'string' && /^[a-z_0-9]{1,64}$/.test(code));
        result.codes = safe((data.errors ?? []).map(error => error.code));
        result.state = safe([data.response?.status])[0];
        result.missing = safe(data.response?.missing_fields);
        result.unverified = safe(data.response?.unverified_fields);
      } catch {
        // HTTP status remains available if there is no JSON body.
      }
    });
    report.journey_step = 'signup_open_form';
    await page.goto(base + '/sign-up');
    await page.locator('input[name=emailAddress]').fill(identity.email);
    await page.locator('input[name=password]').fill(identity.password);
    for (const [name, value] of Object.entries({ firstName: 'Synthetic', lastName: 'Qualification' })) {
      const input = page.locator(`input[name=${name}]`);
      if (await input.isVisible()) await input.fill(value);
    }
    const legal = page.locator('input[name=legalAccepted]');
    if (await legal.isVisible()) await legal.check();
    report.journey_step = 'signup_submit_form';
    const [prepared] = await Promise.all([
      page.waitForResponse(response => {
        const url = new URL(response.url());
        return (url.origin + url.pathname).startsWith(signupUrl + '/') &&
          url.pathname.endsWith('/prepare_verification') &&
          response.request().method() === 'POST' && response.ok();
      }, { timeout: 25000 }),
      page.getByRole('button', { name: 'Continue', exact: true }).click(),
    ]);
    await prepared.finished();
    const otp = page.getByRole('textbox', { name: /verification code/i })
      .or(page.locator('input[autocomplete=one-time-code]')).first();
    const workspace = page.getByTestId('workspace-switcher');
    report.journey_step = 'signup_email_verification';
    await otp.or(workspace).first().waitFor({ timeout: 25000 });
    if (await otp.isVisible()) await otp.pressSequentially('424242');
    report.journey_step = 'signup_authenticated_workspace';
    await workspace.waitFor({ timeout: 40000 });
    const me = await api(page, 'GET', '/me', undefined, '');
    assert.equal(me.status, 200);
    assert(me.data.user.email === identity.email);
    assert(me.data.workspaces.some(w => w.kind === 'personal' && w.org_id === me.data.user.personal_org_id));
    assert(await page.evaluate(() => Boolean(window.Clerk?.session)));
  } catch {
    const page = pages.signup;
    if (page) report.signup.view = await page.evaluate(() => ({
      session: Boolean(window.Clerk?.session),
      verification_screen: /verify your|verification code|check your email/i.test(document.body.innerText),
      workspace_error: Boolean(document.querySelector('[data-testid=workspace-error]')),
      input_names: [...document.querySelectorAll('input')].map(input => input.name)
        .filter(name => /^[a-zA-Z_]{1,30}$/.test(name)),
    })).catch(() => ({}));
    throw new Error('signup_journey_failed');
  } finally {
    await context.close();
  }
}

async function login(role) {
  report.login_phase = 'open_form';
  const identity = identities.users.find(u => u.role === role);
  assert(identity && identity.email.includes('+clerk_test@'));
  const context = await browser.newContext({ acceptDownloads: true });
  const page = await context.newPage(); page.setDefaultTimeout(20000);
  pages[role] = page;
  await page.goto(base + '/sign-in', { waitUntil: 'domcontentloaded' });
  await page.locator('input[name=identifier]').fill(identity.email);
  await page.locator('input[name=password]').fill(identity.password);
  await page.getByRole('button', { name: 'Continue', exact: true }).click();
  report.login_phase = 'password_submitted';
  // Clerk's documented Development test-email verification still executes the
  // actual upstream password/code/signature flow. No response rewriting occurs.
  await verifyEmailAndLoadWorkspace(page);
  report.login_phase = 'workspace_ready';
  await page.getByTestId('lang-en').click();
  pages[role] = page;
  return page;
}
async function switchOrg(page, id) {
  await page.getByTestId('workspace-switcher').click();
  await page.getByTestId('workspace-option-' + id).click();
  await expect.poll(async () => (await api(page, 'GET', '/orgs/current', undefined, id)).data.org?.id).toBe(id);
  await page.getByTestId('page-title').waitFor();
}
async function optimize(page, options = {}) {
  await page.goto(base + '/app/optimize' + (project ? '?project=' + project : ''));
  report.journey_step='optimization_stock_form';
  await page.getByTestId('stock-0-length_mm').fill(options.stock || '1000');
  await page.getByTestId('stock-0-code').fill('=SYNTHETIC');
  await page.getByTestId('stock-0-quantity').fill('');
  await page.getByTestId('stock-0-unit_cost').fill('23.50');
  report.journey_step='optimization_parts_form';
  await page.getByTestId('paste-parts-btn').click();
  await page.getByTestId('paste-textarea').fill((options.parts || '+FORMULA,400,2,DEFAULT').replaceAll(',', ';'));
  await page.getByTestId('paste-apply').click();
  await page.getByTestId('job-name-input').fill('Synthetic release rehearsal');
  report.journey_step='optimization_rules_form';
  await page.getByTestId('editor-step-2').click();
  for (const key of ['kerf_mm', 'head_trim_mm', 'tail_trim_mm', 'min_remnant_mm']) await page.getByTestId('rule-' + key).fill('0');
  const objectives = options.objectives || ['stock_count'];
  // Keep at least one objective at every intermediate UI state.
  for (const key of objectives) if (!['stock_count', 'scrap_length'].includes(key)) await page.getByTestId('objective-add').selectOption(key);
  for (const key of ['stock_count', 'scrap_length']) if (!objectives.includes(key)) await page.getByTestId('objective-remove-' + key).click();
  await page.getByTestId('time-limit-input').fill(options.time || '5');
  if (options.invalid) {
    await page.getByTestId('execution-panel').locator('summary').click();
    await page.getByTestId('inject-highs').selectOption('invalid_output');
    await page.getByTestId('rule-min_remnant_mm').fill('100');
  }
  await page.getByTestId("editor-step-3").click();
  await page.getByTestId('run-optimization-btn').click();
  report.journey_step='optimization_submission';
  await page.waitForURL(/\/app\/jobs\/[a-f0-9-]+$/);
  return new URL(page.url()).pathname.split('/').pop();
}
async function terminal(page, id) {
  await expect.poll(async () => (await api(page, 'GET', '/jobs/' + id)).data.state, { timeout: 70000, intervals: [500, 1000] }).toMatch(/COMPLETED|FAILED|CANCELLED/);
  return (await api(page, 'GET', '/jobs/' + id)).data;
}

(async () => {
  try {
    const inheritedProxy = process.env.HTTPS_PROXY || process.env.HTTP_PROXY;
    let proxy;
    if (inheritedProxy) {
      const u = new URL(inheritedProxy);
      proxy = { server: u.protocol + '//' + u.hostname + ':' + u.port, bypass: '127.0.0.1,localhost' };
      if (u.username) proxy.username = decodeURIComponent(u.username);
      if (u.password) proxy.password = decodeURIComponent(u.password);
    }
    const browserEnv = { ...process.env };
    for (const name of Object.keys(browserEnv)) if (/CLERK|TOKEN|PASSWORD|MONGO|IDENTITIES/i.test(name)) delete browserEnv[name];
    browser = await chromium.launch({ env: browserEnv, executablePath: process.env.E2E_CHROMIUM || '/usr/bin/chromium', headless: true, chromiumSandbox: true, proxy });
    await scenario('owner password login and Development email verification', () => login('owner'));
    const owner = pages.owner;
    if(process.env.E2E_RESTORE_CONTEXT){
      const contextFile=process.env.E2E_RESTORE_CONTEXT;
      assert(!path.resolve(contextFile).startsWith(path.resolve(__dirname,'..')+'/'));
      assert.equal(fs.statSync(contextFile).mode & 0o077,0);
      const restored=JSON.parse(fs.readFileSync(contextFile,'utf8'));
      org=restored.org;project=restored.project;provenJob=restored.proven_job;
      await scenario('restored application real login project and certified job history',async()=>{
        await switchOrg(owner,org);
        await owner.goto(base+'/app/projects/'+project);
        await owner.getByTestId('project-history').getByTestId('job-link-'+provenJob).waitFor();
        const job=(await api(owner,'GET','/jobs/'+provenJob)).data;
        assert.equal(job.result_status,'GLOBAL_OPTIMAL');assert.equal(job.result.verification.valid,true);
        const m=(await api(owner,'GET','/materials')).data.items.find(m=>m.code==='SYNTHETIC');
        assert.equal(Number(m.stock_lengths[0].unit_cost),23.5);assert.equal(m.stock_lengths[0].quantity,9);
      });
      await scenario('restored nonfinancial permissions and CSV access use real Clerk session',async()=>{
        const planner=await login('planner');await switchOrg(planner,org);
        await planner.goto(base+'/app/jobs/'+provenJob);await planner.getByTestId('verification-result').waitFor();
        await expect(planner.getByTestId('kpi-cost')).toHaveCount(0);
        assert(!JSON.stringify((await api(planner,'GET','/jobs/'+provenJob)).data).includes('unit_cost'));
        assert.equal((await api(planner,'GET','/jobs/'+provenJob+'/cutting-list.csv')).status,200);
      });
      await scenario('restored role revocation and foreign tenant isolation persist',async()=>{
        const inventory=await login('inventory_manager');await switchOrg(inventory,org);
        assert.equal((await api(inventory,'GET','/orgs/current')).data.role,'viewer');
        await inventory.getByTestId('nav-materials').click();await expect(inventory.getByTestId('new-material-btn')).toHaveCount(0);
        const personal=(await api(owner,'GET','/me')).data.user.personal_org_id;
        await switchOrg(owner,personal);
        assert.equal((await api(owner,'GET','/jobs/'+provenJob,undefined,personal)).status,404);
        assert.equal((await api(owner,'GET','/projects/'+project,undefined,personal)).status,404);
      });
      report.status='PASS';return;
    }
    await scenario('organization creation in React', async () => {
      await owner.getByTestId('nav-settings').click();
      await owner.getByTestId('new-org-input').fill('Synthetic rehearsal ' + identities.nonce);
      const response = owner.waitForResponse(r => r.url() === backend + '/api/orgs' && r.request().method() === 'POST');
      await owner.getByTestId('new-org-btn').click();
      const r = await response; assert.equal(r.status(), 201); org = (await r.json()).id;
      await expect(owner.getByTestId('workspace-switcher')).toContainText('Synthetic rehearsal');
    });
    await scenario('organization invitations through React', async () => {
      await owner.getByTestId('nav-team').click();
      for (const role of ['planner', 'inventory_manager', 'viewer']) {
        const user = identities.users.find(u => u.role === role);
        await owner.getByTestId('invite-email-input').fill(user.email);
        await owner.getByTestId('invite-role-select').selectOption(role);
        await owner.getByTestId('invite-submit').click();
        await owner.getByTestId('invite-' + user.email).waitFor();
      }
    });
    for (const role of ['planner', 'inventory_manager', 'viewer']) await scenario(role + ' real login and verified invitation acceptance', async () => {
      const page = await login(role); await switchOrg(page, org);
      assert.equal((await api(page, 'GET', '/orgs/current')).data.role, role);
    });
    await scenario('project create edit duplicate and stale-version rejection', async () => {
      await owner.getByTestId('nav-projects').click(); await owner.getByTestId('new-project-btn').click();
      await owner.getByTestId('project-name-input').fill('Synthetic project');
      const response = owner.waitForResponse(r => r.url() === backend + '/api/projects' && r.request().method() === 'POST');
      await owner.getByTestId('project-create-submit').click();
      const r = await response; assert.equal(r.status(), 201); project = (await r.json()).id;
      await owner.getByTestId('project-link-' + project).click();
      await owner.getByTestId('project-detail-desc').fill('Actual browser autosave');
      await expect(owner.getByTestId('autosave-status')).toContainText('Saved');
      await expect.poll(async () => (await api(owner, 'GET', '/projects/' + project)).data.description).toBe('Actual browser autosave');
      assert.equal((await api(owner, 'PATCH', '/projects/' + project, { version:1, notes:'Stale overwrite' })).status, 409);
      await owner.getByTestId('duplicate-project-btn').click();
      await owner.waitForURL(url => url.pathname.startsWith('/app/projects/') && !url.pathname.endsWith(project));
      duplicate = new URL(owner.url()).pathname.split('/').pop(); assert.notEqual(project, duplicate);
    });
    await scenario('material creation and real inventory price preservation', async () => {
      await owner.getByTestId('nav-materials').click(); await owner.getByTestId('new-material-btn').click();
      await owner.getByTestId('material-code-input').fill('SYNTHETIC');
      await owner.getByTestId('sl-0-length').fill('1000'); await owner.getByTestId('sl-0-qty').fill('10'); await owner.getByTestId('sl-0-cost').fill('23.50');
      await owner.getByTestId('material-save-btn').click(); await owner.getByTestId('material-row-SYNTHETIC').waitFor();
      material = (await api(owner, 'GET', '/materials')).data.items.find(m => m.code === 'SYNTHETIC');
      const inventory = pages.inventory_manager;
      await inventory.getByTestId('nav-materials').click(); await inventory.getByTestId('material-edit-SYNTHETIC').click();
      await expect(inventory.getByTestId('sl-0-cost')).toHaveCount(0);
      await expect(inventory.getByTestId('sl-0-length')).toBeDisabled();
      await inventory.getByTestId('sl-0-qty').fill('9'); await inventory.getByTestId('material-save-btn').click();
      await expect(inventory.getByTestId('material-save-btn')).toHaveCount(0);
      const updated = (await api(owner, 'GET', '/materials')).data.items.find(m => m.id === material.id);
      assert.equal(updated.stock_lengths[0].quantity, 9); assert.equal(Number(updated.stock_lengths[0].unit_cost), 23.5);
      const forbidden = { code:updated.code, version:updated.version, stock_lengths:updated.stock_lengths.map(s => ({ ...s, unit_cost:'0' })) };
      assert.equal((await api(inventory, 'PUT', '/materials/' + material.id, forbidden)).status, 403);
      assert(!JSON.stringify((await api(inventory, 'GET', '/materials')).data).includes('unit_cost'));
    });
    await scenario('real optimization and independently certified GLOBAL_OPTIMAL presentation', async () => {
      provenJob = await optimize(owner);
      const job = await terminal(owner, provenJob); assert.equal(job.result_status, 'GLOBAL_OPTIMAL');
      await owner.getByTestId('verification-result').waitFor();
      await expect(owner.getByTestId('job-status-badge')).toContainText(/Global/i);
      assert.equal(job.result.verification.valid, true);
    });
    await scenario('actual CSV download and formula safety', async () => {
      const downloaded = owner.waitForEvent('download'); await owner.getByTestId('export-csv-btn').click();
      const download = await downloaded; const stream = await download.createReadStream();
      const chunks = []; for await (const chunk of stream) chunks.push(chunk);
      const csv = Buffer.concat(chunks).toString('utf8');
      assert(csv.includes("'=SYNTHETIC") && csv.includes("'+FORMULA"));
      await download.delete();
    });
    await scenario('FEASIBLE_NOT_PROVEN stays distinct from global proof', async () => {
      unprovenJob = await optimize(owner, { stock:'10', parts:'A,6,7,DEFAULT\nB,5,7,DEFAULT', objectives:['distinct_patterns','stock_count'] });
      const job = await terminal(owner, unprovenJob); assert.equal(job.result_status, 'FEASIBLE_NOT_PROVEN');
      await require('./verified-result.cjs').checkPublishedPlan(owner, unprovenJob, job.result_status);
      await owner.getByTestId('verification-result').waitFor();
      await expect(owner.getByTestId('job-status-badge')).not.toContainText(/Global/i);
      assert.equal(job.result.verification.valid, true);
    });
    await scenario('invalid native result rejected while verified fallback remains feasible', async () => {
      const id = await optimize(owner, { objectives:['reusable_remnant'], invalid:true });
      const job = await terminal(owner,id); assert.equal(job.result_status,'FEASIBLE_NOT_PROVEN');
      assert(job.result.attempts.some(a => a.solver === 'highs' && !a.verified));
      assert.equal(job.result.verification.valid,true);
    });
    await scenario('reload during optimization progress cancellation and history', async () => {
      const id = await optimize(owner, { stock:'6000', parts:'A,1250,800,DEFAULT\nB,830,1200,DEFAULT\nC,455,2000,DEFAULT', time:'30', objectives:['distinct_patterns','stock_count'] });
      await owner.getByTestId('cancel-job-btn').waitFor(); await owner.reload(); await owner.getByTestId('cancel-job-btn').waitFor();
      await owner.getByTestId('cancel-job-btn').click(); assert.equal((await terminal(owner,id)).state,'CANCELLED');
      await owner.getByTestId('nav-jobs').click(); await owner.getByTestId('job-link-' + id).waitFor();
      await owner.goto(base + '/app/projects/' + project); await owner.getByTestId('project-history').getByTestId('job-link-' + provenJob).waitFor();
    });
    await scenario('nonfinancial job JSON CSV UI and foreign-tenant denial', async () => {
      report.journey_step='nonfinancial_detail';
      const planner = pages.planner; await planner.goto(base + '/app/jobs/' + provenJob);
      await planner.getByTestId('verification-result').waitFor(); await expect(planner.getByTestId('kpi-cost')).toHaveCount(0);
      const job = (await api(planner,'GET','/jobs/' + provenJob)).data;
      assert(!JSON.stringify(job).includes('unit_cost')); assert(!JSON.stringify(job).includes('material_cost'));
      report.journey_step='foreign_switch';
      const personal = (await api(owner,'GET','/me')).data.user.personal_org_id;
      await switchOrg(owner,personal);
      assert.equal((await api(owner,'GET','/jobs/' + provenJob,undefined,personal)).status,404);
      assert.equal((await api(owner,'GET','/projects/' + project,undefined,personal)).status,404);
      assert.equal((await api(owner,'GET','/jobs/' + provenJob + '/cutting-list.csv',undefined,personal)).status,404);
      await switchOrg(owner,org);
      report.journey_step='viewer_denial';
      const viewer = pages.viewer; await viewer.getByTestId('nav-projects').click(); await expect(viewer.getByTestId('new-project-btn')).toHaveCount(0);
      assert.equal((await api(viewer,'POST','/jobs',{ problem:{ stocks:[],parts:[] } })).status,403);
    });
    await scenario('existing authenticated session loses revoked role and clears editor', async () => {
      const inventory = pages.inventory_manager;
      await inventory.getByTestId('nav-materials').click(); await inventory.getByTestId('material-edit-SYNTHETIC').click();
      await inventory.evaluate(async () => { window.__rehearsalOldToken = await window.Clerk.session.getToken(); });
      await owner.getByTestId('nav-team').click();
      const email = identities.users.find(u => u.role === 'inventory_manager').email;
      await owner.getByTestId('member-role-' + email).selectOption('viewer');
      await expect.poll(async () => (await api(inventory,'GET','/orgs/current')).data.role).toBe('viewer');
      await inventory.evaluate(() => window.dispatchEvent(new Event('focus')));
      await expect(inventory.getByTestId('material-save-btn')).toHaveCount(0);
      const denied = await inventory.evaluate(async ({backend,org,id}) => {
        const r = await fetch(backend+'/api/materials/'+id,{ method:'PUT',headers:{ Authorization:'Bearer '+window.__rehearsalOldToken,'X-Org-Id':org,'Content-Type':'application/json' },body:JSON.stringify({version:2,description:'Revoked writer'}) });
        delete window.__rehearsalOldToken; return r.status;
      },{backend,org,id:material.id}); assert.equal(denied,403);
    });
    await scenario('real JWT expiry missing and invalid sessions return 401', async () => {
      const statuses = await owner.evaluate(async ({backend}) => {
        const token = await window.Clerk.session.getToken();
        const exp = JSON.parse(atob(token.split('.')[1].replace(/-/g,'+').replace(/_/g,'/'))).exp;
        const wait = Math.max(0,exp*1000-Date.now()+6500); if(wait>75000)throw new Error('unexpected_development_session_lifetime');
        await new Promise(resolve=>setTimeout(resolve,wait));
        const expired=await fetch(backend+'/api/me',{headers:{Authorization:'Bearer '+token}});
        const missing=await fetch(backend+'/api/me');const invalid=await fetch(backend+'/api/me',{headers:{Authorization:'Bearer invalid-session'}});
        return [expired.status,missing.status,invalid.status];
      },{backend}); assert.deepEqual(statuses,[401,401,401]);
    });
    await scenario('logout removes access and protected reload redirects to login', async () => {
      await owner.evaluate(() => window.Clerk.signOut()); await owner.goto(base + '/app/projects');
      await owner.waitForURL(/\/sign-in/); assert.equal(await owner.evaluate(() => Boolean(window.Clerk.session)),false);
    });
    let extraGateFailed = false;
    if (identities.signup) {
      const start = Date.now();
      report.signup = { status: 'FAIL', provider: {} };
      try {
        await signup();
        report.signup.status = 'PASS';
      } catch {
        report.signup.step = report.journey_step;
        extraGateFailed = true;
      }
      report.signup.duration_ms = Date.now() - start;
      save();
    }
    if (process.env.E2E_LARGE_INPUT === 'true') {
      const performancePage = await login('owner');
      await switchOrg(performancePage, org);
      await require('./large-input.cjs')({ page: performancePage, base, backend, terminal, report, save });
    }
    report.status = extraGateFailed ? 'FAIL' : 'PASS';
  } catch {
    report.status = 'FAIL';
    const page = pages.owner;
    if(page) try { report.diagnostic = await page.evaluate(() => ({session:Boolean(window.Clerk?.session),
      input_names:[...document.querySelectorAll('input')].map(e=>e.name),
      workspace_error:Boolean(document.querySelector('[data-testid=workspace-error]')),
      verification_screen:/verify your|verification code|check your email/i.test(document.body.innerText)})); } catch {}
    report.page_states={};
    for(const [role,p] of Object.entries(pages))try{report.page_states[role]=await p.evaluate(()=>({
      session:Boolean(window.Clerk?.session),workspace_error:Boolean(document.querySelector('[data-testid=workspace-error]')),
      job_error:Boolean(document.querySelector('[data-testid=job-error]')),verification_present:Boolean(document.querySelector('[data-testid=verification-result]'))}));}catch{}
  }
  finally { save(); if(browser)await browser.close(); console.log(JSON.stringify({status:report.status,scenarios:report.scenarios})); }
  process.exitCode = report.status === 'PASS' ? 0 : 1;
})();
