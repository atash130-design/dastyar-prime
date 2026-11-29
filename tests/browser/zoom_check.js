// بررسی رفتار واقعی نمایشگر زوم در مرورگر (Chromium). خروجی: یک JSON روی خروجی استاندارد.
// ورودی از متغیرهای محیطی: BASE، USERNAME_, PASSWORD_, CASE_URL
let chromium;
try { ({ chromium } = require('playwright')); } catch (e) { console.log('NO_PLAYWRIGHT'); process.exit(3); }

(async () => {
  // اگر محیط مرورگر را در مسیر دیگری نصب کرده، با CHROMIUM_PATH معرفی می‌شود؛ وگرنه مسیر پیش‌فرض playwright
  const fs = require('fs');
  const candidates = [process.env.CHROMIUM_PATH, '/opt/pw-browsers/chromium'].filter(Boolean);
  const executablePath = candidates.find((p) => { try { return fs.existsSync(p); } catch (e) { return false; } });
  let browser;
  try {
    browser = await chromium.launch(executablePath ? { executablePath } : {});
  } catch (e) {
    console.log('NO_BROWSER');
    process.exit(3);
  }
  const page = await browser.newPage({ viewport: { width: 1366, height: 900 } });
  const out = {};
  const measure = () => page.evaluate(() => {
    const root = document.querySelector('[data-zoom-viewer]');
    const img = root.querySelector('.zoom-img');
    const stage = root.querySelector('.zoom-stage');
    const t = new DOMMatrix(getComputedStyle(img).transform);
    return {
      scale: t.a, tx: t.e, ty: t.f, W: stage.clientWidth, H: stage.clientHeight,
      nw: img.naturalWidth, nh: img.naturalHeight,
      cursor: getComputedStyle(stage).cursor, zoomed: stage.classList.contains('is-zoomed'),
      grabbingClass: stage.classList.contains('is-grabbing'),
      handVisible: getComputedStyle(root.querySelector('.zoom-hand')).display !== 'none',
      level: root.querySelector('[data-zoom-level]').textContent,
      outDisabled: root.querySelector('[data-zoom="out"]').disabled,
      fitDisabled: root.querySelector('[data-zoom="fit"]').disabled,
      inDisabled: root.querySelector('[data-zoom="in"]').disabled,
    };
  });
  const click = (what) => page.click(`[data-zoom-viewer] [data-zoom="${what}"]`);

  await page.goto(process.env.BASE + '/login/');
  await page.fill('input[name=username]', process.env.USERNAME_);
  await page.fill('input[name=password]', process.env.PASSWORD_);
  await Promise.all([page.waitForNavigation(), page.click('button[type=submit]')]);
  await page.goto(process.env.BASE + process.env.CASE_URL);
  await page.waitForFunction(() => {
    const i = document.querySelector('[data-zoom-viewer] .zoom-img');
    return i && i.complete && i.naturalWidth > 0 && i.style.width;
  });
  const stage = page.locator('[data-zoom-viewer] .zoom-stage');

  out.fit = await measure();                       // نمای کامل
  for (let i = 0; i < 3; i++) await click('in');
  out.zoomed = await measure();                    // زوم این
  const box = await stage.boundingBox();
  const cx = box.x + box.width / 2, cy = box.y + box.height / 2;

  await page.mouse.move(cx, cy);
  await page.mouse.down();
  out.duringDrag = await measure();                // دست بسته
  await page.mouse.move(cx - 90, cy - 40, { steps: 6 });
  await page.mouse.up();
  out.afterDrag = await measure();
  out.dragDelta = { dx: out.afterDrag.tx - out.zoomed.tx, dy: out.afterDrag.ty - out.zoomed.ty };

  // کشیدن بسیار زیاد به هر چهار طرف: تصویر از قاب بیرون نمی‌رود
  const far = async (dx, dy) => {
    await page.mouse.move(cx, cy); await page.mouse.down();
    await page.mouse.move(cx + dx, cy + dy, { steps: 4 }); await page.mouse.up();
    return measure();
  };
  out.farRightDown = await far(9000, 9000);
  out.farLeftUp = await far(-18000, -18000);

  // زوم اوت تا نمای کامل
  let guard = 0, m;
  do { await click('out'); m = await measure(); guard++; } while (!m.outDisabled && guard < 40);
  out.backToFull = m;

  // در نمای کامل کشیدن چیزی را جابه‌جا نمی‌کند و دست نیست
  await page.mouse.move(cx, cy); await page.mouse.down();
  await page.mouse.move(cx - 80, cy - 80, { steps: 4 }); await page.mouse.up();
  out.dragAtFull = await measure();

  // در نمای کامل، زوم اوت با صفحه‌کلید و Ctrl + چرخ هم تصویر را کوچک‌تر از نمای کامل نمی‌کند
  await stage.focus();
  await page.keyboard.press('-');
  out.minusAtFull = await measure();
  await page.evaluate(() => {
    const s = document.querySelector('[data-zoom-viewer] .zoom-stage');
    const r = s.getBoundingClientRect();
    s.dispatchEvent(new WheelEvent('wheel', { deltaY: 120, ctrlKey: true, clientX: r.left + r.width / 2, clientY: r.top + r.height / 2, bubbles: true, cancelable: true }));
  });
  out.wheelOutAtFull = await measure();

  // Ctrl + چرخ
  await page.evaluate(() => {
    const s = document.querySelector('[data-zoom-viewer] .zoom-stage');
    const r = s.getBoundingClientRect();
    s.dispatchEvent(new WheelEvent('wheel', { deltaY: -120, ctrlKey: true, clientX: r.left + r.width / 2, clientY: r.top + r.height / 2, bubbles: true, cancelable: true }));
  });
  out.ctrlWheelIn = await measure();
  // صفحه‌کلید: + و ۰
  await stage.focus();
  await page.keyboard.press('+');
  out.keyPlus = await measure();
  await page.keyboard.press('0');
  out.keyZero = await measure();
  // دکمه «اندازه اولیه» بعد از زوم
  await click('in'); await click('in');
  await click('fit');
  out.fitButton = await measure();

  await browser.close();
  console.log(JSON.stringify(out));
})().catch((e) => { console.error(String(e && e.stack || e)); process.exit(1); });
