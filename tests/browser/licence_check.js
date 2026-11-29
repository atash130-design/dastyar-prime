// خواندن نشانی گواهینامه با Tesseract.js در Chromium واقعی. خروجی: JSON.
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
  const out = { requests: [], consoleErrors: [] };
  page.on('request', (r) => out.requests.push({ url: r.url(), method: r.method(), postLen: (r.postData() || '').length,
    contentType: r.headers()['content-type'] || '' }));
  page.on('console', (m) => { if (m.type() === 'error') out.consoleErrors.push(m.text().slice(0, 200)); });
  page.on('pageerror', (e) => out.consoleErrors.push('pageerror: ' + String(e).slice(0, 200)));

  await page.goto(process.env.BASE + '/login/');
  await page.fill('input[name=username]', process.env.USERNAME_);
  await page.fill('input[name=password]', process.env.PASSWORD_);
  await Promise.all([page.waitForNavigation(), page.click('button[type=submit]')]);
  await page.goto(process.env.BASE + process.env.CASE_URL);
  const sel = '[data-licence-reader]';
  await page.waitForSelector(sel + ' [data-reader-start]');
  out.engineLoadedBeforeClick = out.requests.some((r) => /tesseract|traineddata|worker\.min|wasm/.test(r.url));
  await page.click(sel + ' [data-reader-start]');
  await page.waitForFunction(
    () => /✓ نشانی خوانده شد|خوانده نشد|خوانده نشد|متنی خوانده نشد|انجام نشد|آماده نشد/.test(document.querySelector('[data-licence-reader] [data-reader-status]').textContent),
    null, { timeout: 240000 });
  out.status = await page.evaluate(() => document.querySelector('[data-licence-reader] [data-reader-status]').textContent);
  if (/✓/.test(out.status)) {
    await page.waitForNavigation({ timeout: 30000 }).catch(() => {});
    await page.waitForLoadState('load');
    out.after = await page.evaluate(() => {
      const get = (n) => { const all = document.querySelectorAll('#f1-main [name="' + n + '"]'); const el = all[all.length - 1]; return el ? { value: el.value, cls: el.className } : null; };
      return { address: get('address'), unit: get('unit'), city: get('city'), province: get('province'), postal: get('postal') };
    });
  }
  await browser.close();
  console.log(JSON.stringify(out));
})().catch((e) => { console.error(String(e && e.stack || e)); process.exit(1); });
