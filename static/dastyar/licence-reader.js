/*
 * خواندن نشانی گواهینامه انتاریو (چک‌لیست ۲۵، ۲۶ و ۷۰؛ docs/cto-answers-13.md و ۱۴).
 *
 *  - خواندن روی همین دستگاه و داخل مرورگر انجام می‌شود؛ تصویر از مرورگر بیرون نمی‌رود.
 *  - فقط متن خام خوانده‌شده به سرور خود اپ فرستاده می‌شود؛ سرور خودش نشانی را تحلیل و اعتبارسنجی می‌کند.
 *    نتیجه فقط پیشنهاد است و بدون تأیید ذخیره نمی‌شود. اگر نشانی مطمئن نبود، هیچ چیزی پیشنهاد نمی‌شود.
 *  - worker، هسته و داده زبان فقط از خود اپ بارگذاری می‌شوند (نه CDN)، مثل خواندن گذرنامه.
 */
(function () {
  'use strict';

  var root = document.querySelector('[data-licence-reader]');
  if (!root) return;

  var startBtn = root.querySelector('[data-reader-start]');
  var cancelBtn = root.querySelector('[data-reader-cancel]');
  var statusEl = root.querySelector('[data-reader-status]');
  var progressEl = root.querySelector('[data-reader-progress]');
  var imageUrl = root.getAttribute('data-image-url');
  var postUrl = root.getAttribute('data-post-url');
  var staticBase = root.getAttribute('data-static');
  var csrf = root.getAttribute('data-csrf');
  var isPdf = root.getAttribute('data-is-pdf') === '1';

  var PERSIAN = '۰۱۲۳۴۵۶۷۸۹';
  function fa(n) { return String(n).replace(/[0-9]/g, function (d) { return PERSIAN[d]; }); }
  function sec(ms) { return fa((ms / 1000).toFixed(1)); }

  var worker = null, cancelled = false, running = false, tStart = 0, ticker = null, loadMs = null;

  function say(text, kind) { statusEl.textContent = text; statusEl.className = 'reader-status' + (kind ? ' is-' + kind : ''); }
  function progress(p) {
    if (typeof p === 'number') { progressEl.hidden = false; progressEl.max = 1; progressEl.value = p; } else { progressEl.hidden = true; }
  }
  function setRunning(on) {
    running = on; startBtn.hidden = on; cancelBtn.hidden = !on;
    if (!on) { clearInterval(ticker); progress(null); }
  }
  function stage(text) { say(text + ' — زمان گذشته: ' + sec(performance.now() - tStart) + ' ثانیه'); }
  function checkCancel() { if (cancelled) throw new Error('CANCELLED'); }

  function loadScript(src) {
    return new Promise(function (resolve, reject) {
      var s = document.createElement('script');
      s.src = src; s.async = true; s.onload = resolve;
      s.onerror = function () { reject(new Error('فایل موتور خواندن از خود اپ بارگذاری نشد: ' + src)); };
      document.head.appendChild(s);
    });
  }
  function canvasOf(w, h) { var c = document.createElement('canvas'); c.width = w; c.height = h; return c; }

  function loadImageCanvas() {
    return fetch(imageUrl, { credentials: 'same-origin' }).then(function (r) {
      if (!r.ok) throw new Error('تصویر مدرک بارگذاری نشد (خطای ' + r.status + ').');
      return r.blob();
    }).then(function (blob) { return createImageBitmap(blob, { imageOrientation: 'from-image' }); })
      .then(function (bmp) { var c = canvasOf(bmp.width, bmp.height); c.getContext('2d').drawImage(bmp, 0, 0); return c; });
  }
  // اندازه حدود ۲۴۰۰ پیکسل عرض (بزرگ‌نمایی حداکثر ۳ برابر) و تبدیل به خاکستری با کشیدن کنتراست.
  // عکس گوشی (۱۲ مگاپیکسل، ۴۰۰۰ پیکسل عرض) هم به همین اندازه کوچک می‌شود: متن کارت خوانا می‌ماند و هر بار
  // خواندن حدود سه برابر سریع‌تر است (روی کامپیوتر کند دفتر، چهار بار خواندن تصویر کامل بیش از حد طول می‌کشید).
  function prepare(src, binary) {
    var scale = Math.min(2400 / src.width, 3);
    var c = canvasOf(Math.round(src.width * scale), Math.round(src.height * scale));
    var ctx = c.getContext('2d');
    ctx.imageSmoothingEnabled = true; ctx.imageSmoothingQuality = 'high';
    ctx.drawImage(src, 0, 0, c.width, c.height);
    var img = ctx.getImageData(0, 0, c.width, c.height), d = img.data;
    var n = c.width * c.height, g = new Uint8Array(n), hist = new Uint32Array(256), i;
    for (i = 0; i < n; i++) { g[i] = (d[4 * i] * 0.299 + d[4 * i + 1] * 0.587 + d[4 * i + 2] * 0.114) | 0; hist[g[i]]++; }
    var lo = 0, hi = 255, acc = 0;
    for (i = 0; i < 256; i++) { acc += hist[i]; if (acc > n * 0.01) { lo = i; break; } }
    acc = 0;
    for (i = 255; i >= 0; i--) { acc += hist[i]; if (acc > n * 0.01) { hi = i; break; } }
    var span = Math.max(1, hi - lo), t = (lo + hi) / 2;
    for (i = 0; i < n; i++) {
      var v = Math.max(0, Math.min(255, ((g[i] - lo) * 255 / span) | 0));
      if (binary) v = g[i] > t ? 255 : 0;
      d[4 * i] = d[4 * i + 1] = d[4 * i + 2] = v; d[4 * i + 3] = 255;
    }
    ctx.putImageData(img, 0, 0);
    return c;
  }

  function pdfPage() {
    return import(staticBase + 'pdfjs/pdf.min.mjs').then(function (pdfjs) {
      pdfjs.GlobalWorkerOptions.workerSrc = staticBase + 'pdfjs/pdf.worker.min.mjs';
      return fetch(imageUrl, { credentials: 'same-origin' }).then(function (r) {
        if (!r.ok) throw new Error('فایل PDF بارگذاری نشد (خطای ' + r.status + ').');
        return r.arrayBuffer();
      }).then(function (buf) { return pdfjs.getDocument({ data: buf }).promise; })
        .then(function (doc) { return doc.getPage(1); });
    });
  }
  function pdfText(page) {
    return page.getTextContent().then(function (tc) {
      var rows = {};
      tc.items.forEach(function (it) { var y = Math.round(it.transform[5] / 3); (rows[y] = rows[y] || []).push(it); });
      return Object.keys(rows).map(Number).sort(function (a, b) { return b - a; }).map(function (y) {
        return rows[y].sort(function (a, b) { return a.transform[4] - b.transform[4]; })
          .map(function (it) { return it.str; }).join(' ');
      }).join('\n');
    });
  }
  function pdfCanvas(page) {
    var vp = page.getViewport({ scale: 3 });
    var c = canvasOf(Math.round(vp.width), Math.round(vp.height));
    return page.render({ canvasContext: c.getContext('2d'), viewport: vp }).promise.then(function () { return c; });
  }

  function send(text, extra) {
    return fetch(postUrl, {
      method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf },
      body: JSON.stringify(Object.assign({ text: text }, extra || {})),
    }).then(function (r) {
      return r.json().catch(function () { return { ok: false, error: 'پاسخ سرور خوانده نشد.' }; }).then(function (j) {
        if (!r.ok || !j.ok) throw new Error(j.error || ('خطای سرور ' + r.status));
        return j;
      });
    });
  }
  function clientInfo() {
    var parts = [navigator.userAgent];
    if (navigator.hardwareConcurrency) parts.push('cores=' + navigator.hardwareConcurrency);
    return parts.join('; ').slice(0, 200);
  }

  function ensureWorker() {
    if (worker) return Promise.resolve(worker);
    var t0 = performance.now();
    return window.DastyarOcr.createWorker(staticBase, {
      lang: 'eng',
      onStage: function (t) { stage(t); },
      onProgress: progress,
      params: {
        tessedit_char_whitelist: 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789 #.,\'-/',
        preserve_interword_spaces: '1',
      },
    }).then(function (w) { worker = w; loadMs = Math.round(performance.now() - t0); return worker; });
  }

  function finishOk() {
    say('✓ نشانی خوانده شد. مقدارها فقط به‌عنوان پیشنهاد در فرم می‌آیند؛ فقط اگر نشانی هنوز معتبر و به‌روز است تأیید کنید. در حال بارگذاری صفحه…', 'ok');
    setRunning(false);
    setTimeout(function () { window.location.reload(); }, 900);
  }

  function run() {
    cancelled = false; loadMs = null; tStart = performance.now();
    setRunning(true);
    ticker = setInterval(function () {
      if (running && !statusEl.classList.contains('is-ok')) {
        statusEl.textContent = statusEl.textContent.replace(/ — زمان گذشته: .*$/, '') + ' — زمان گذشته: ' + sec(performance.now() - tStart) + ' ثانیه';
      }
    }, 500);
    var attempts = 0, recognizeMs = 0, lastText = '', method = 'ocr', source = null;
    function meta(extra) {
      return Object.assign({ method: method, attempts: attempts, load_ms: loadMs, recognize_ms: recognizeMs,
        total_ms: Math.round(performance.now() - tStart), client_info: clientInfo() }, extra || {});
    }

    var start = isPdf
      ? window.DastyarOcr.withTimeout(pdfPage(), 60000, 'pdf').then(function (page) {
          stage('خواندن متن داخل PDF با pdf.js');
          return pdfText(page).then(function (text) {
            if (!text.trim()) return pdfCanvas(page).then(function (c) { source = c; });
            attempts++;
            return send(text, { dry_run: true }).then(function (j) {
              if (j.valid) { method = 'pdf_text'; lastText = text; return 'DONE_TEXT'; }
              return pdfCanvas(page).then(function (c) { source = c; });
            });
          });
        })
      : window.DastyarOcr.withTimeout(loadImageCanvas(), 60000, 'image').then(function (c) { source = c; });

    return start.then(function (done) {
      checkCancel();
      if (done === 'DONE_TEXT') return send(lastText, meta({ method: 'pdf_text' })).then(function () { finishOk(); return 'OK'; });
      return ensureWorker().then(function (w) {
        var plan = [['6', false], ['4', false], ['6', true], ['11', false]];
        var i = 0;
        function next() {
          checkCancel();
          if (i >= plan.length) return 'FAIL';
          var step = plan[i++], t1 = performance.now();
          stage('خواندن نشانی (تلاش ' + fa(i) + ' از ' + fa(plan.length) + ')');
          return w.setParameters({ tessedit_pageseg_mode: step[0] }).then(function () {
            return window.DastyarOcr.recognize(w, prepare(source, step[1]), 'recognize');
          }).then(function (res) {
            recognizeMs += Math.round(performance.now() - t1);
            attempts++;
            var text = (res.data && res.data.text) || '';
            if (!text.trim()) return next();
            lastText = text;
            return send(text, { dry_run: true }).then(function (j) {
              if (!j.valid) return next();
              return send(text, meta()).then(function () { finishOk(); return 'OK'; });
            });
          });
        }
        return next();
      });
    }).then(function (outcome) {
      if (outcome === 'FAIL') {
        var finish = function () {
          say('نشانی با اطمینان کافی خوانده نشد (کد پستی انتاریو، شهر و استان کنار هم پیدا نشد). فیلدها خالی ماندند. دوباره با تصویر واضح‌تر امتحان کنید یا نشانی را دستی وارد کنید.', 'bad');
          setRunning(false);
        };
        if (lastText) return send(lastText, meta({ quiet: true })).then(function (j) {
          // خواندن‌های سرور گاهی نشانی را پیدا می‌کنند حتی وقتی خواندن مرورگر نتوانست
          if (j && j.valid) finishOk(); else finish();
        }, finish);
        say('در تصویر متنی خوانده نشد. فیلدها خالی ماندند؛ نشانی را دستی وارد کنید.', 'bad');
        setRunning(false);
      }
    }).catch(function (e) {
      if (worker && cancelled) { try { worker.terminate(); } catch (x) { /* بسته شد */ } worker = null; }
      if (cancelled || (e && e.message === 'CANCELLED')) say('خواندن لغو شد. چیزی ذخیره نشد.', '');
      else say('خواندن انجام نشد: ' + (e && e.isTimeout ? 'مهلت زمانی تمام شد (' + e.label + ')؛ بارگذاری تصویر یا فایل بیش از حد طول کشید' : (e && e.message ? e.message : e)) + ' — فایل و اطلاعات دست‌نخورده ماند؛ دوباره تلاش کنید یا دستی وارد کنید.', 'bad');
      setRunning(false);
    });
  }

  startBtn.addEventListener('click', function () { if (!running) run(); });
  cancelBtn.addEventListener('click', function () {
    cancelled = true; say('در حال لغو…');
    if (worker) { try { worker.terminate(); } catch (x) { /* ignore */ } worker = null; }
  });
})();
