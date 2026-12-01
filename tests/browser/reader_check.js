// خواندن واقعی MRZ با Tesseract.js در Chromium واقعی. سناریوها: ok، cancel، blank. خروجی: JSON.
let chromium;
try { ({ chromium } = require('playwright')); } catch (e) { console.log('NO_PLAYWRIGHT'); process.exit(3); }
const fs = require('fs');

(async () => {
  const candidates = [process.env.CHROMIUM_PATH, '/opt/pw-browsers/chromium'].filter(Boolean);
  const executablePath = candidates.find((p) => { try { return fs.existsSync(p); } catch (e) { return false; } });
  let browser;
  try { browser = await chromium.launch(executablePath ? { executablePath } : {}); }
  catch (e) { console.log('NO_BROWSER'); process.exit(3); }
  const page = await browser.newPage({ viewport: { width: 1366, height: 1000 } });
  const scenario = process.env.SCENARIO || 'ok';
  const out = { scenario, requests: [], consoleErrors: [] };
  page.on('request', (r) => out.requests.push({
    url: r.url(), method: r.method(), type: r.resourceType(),
    postLen: (r.postData() || '').length, contentType: r.headers()['content-type'] || '',
  }));
  page.on('console', (m) => { if (m.type() === 'error') out.consoleErrors.push(m.text().slice(0, 200)); });
  page.on('pageerror', (e) => out.consoleErrors.push('pageerror: ' + String(e).slice(0, 200)));

  if (scenario === 'missing') {
    await page.route('**/ocr/lang/eng.traineddata.gz', (r) => r.fulfill({ status: 404, body: 'not found' }));
  }
  if (scenario === 'stall') {
    await page.addInitScript(() => { window.__dastyarOcrLoadTimeoutMs = 3000; });
    // HEAD (پیش‌بررسی) می‌گذرد ولی دریافت داده زبان هرگز جواب نمی‌دهد
    await page.route('**/ocr/lang/eng.traineddata.gz', (r) => (r.request().method() === 'HEAD' ? r.continue() : new Promise(() => {})));
  }
  await page.goto(process.env.BASE + '/login/');
  await page.fill('input[name=username]', process.env.USERNAME_);
  await page.fill('input[name=password]', process.env.PASSWORD_);
  await Promise.all([page.waitForNavigation(), page.click('button[type=submit]')]);
  await page.goto(process.env.BASE + process.env.CASE_URL);
  await page.waitForSelector('[data-reader-start]');
  out.requestsBeforeClick = out.requests.length;
  out.engineLoadedBeforeClick = out.requests.some((r) => /tesseract|traineddata|worker\.min|wasm/.test(r.url));

  const status = () => page.evaluate(() => document.querySelector('[data-reader-status]').textContent);
  const t0 = Date.now();
  await page.click('[data-reader-start]');

  if (scenario === 'cancel') {
    await page.waitForFunction(() => document.querySelector('[data-reader-status]').textContent.length > 0, null, { timeout: 30000 });
    await page.click('[data-reader-cancel]');
    await page.waitForFunction(() => /لغو شد/.test(document.querySelector('[data-reader-status]').textContent), null, { timeout: 30000 });
    out.status = await status();
    out.startVisibleAfterCancel = await page.evaluate(() => !document.querySelector('[data-reader-start]').hidden);
  } else {
    await page.waitForFunction(
      () => /✓ خوانده شد|خوانده نشد|پیدا نشد|انجام نشد|آماده نشد/.test(document.querySelector('[data-reader-status]').textContent),
      null, { timeout: 240000 });
    out.status = await status();
    out.elapsedMs = Date.now() - t0;
    if (/✓ خوانده شد/.test(out.status)) {
      await page.waitForNavigation({ timeout: 30000 }).catch(() => {});
      await page.waitForLoadState('load');
      out.after = await page.evaluate(() => {
        const get = (n) => { const all = document.querySelectorAll('#f1-main [name="' + n + '"]'); const el = all[all.length - 1]; return el ? { value: el.value, cls: el.className } : null; };
        return { first_en: get('first_en'), last_en: get('last_en'), father_en: get('father_en'), birth_date: get('birth_date'),
                 text: document.body.innerText.slice(0, 20000) };
      });
    }
  }
  await browser.close();
  console.log(JSON.stringify(out));
})().catch((e) => { console.error(String(e && e.stack || e)); process.exit(1); });
