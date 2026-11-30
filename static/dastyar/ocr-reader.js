/*
 * خواندن محلی MRZ گذرنامه (docs/cto-answers-13.md).
 *
 *  - خواندن روی همین دستگاه و داخل مرورگر انجام می‌شود (Tesseract.js، WebAssembly). تصویر از مرورگر بیرون نمی‌رود.
 *  - فقط دو ردیف متن MRZ به سرور خود اپ فرستاده می‌شود؛ سرور خودش اعتبارسنجی می‌کند و نتیجه فقط پیشنهاد است.
 *  - هیچ فایلی از CDN یا سرویس بیرونی بارگذاری نمی‌شود: worker، هسته و داده زبان از همین اپ (data-static).
 *    (پیش‌فرض Tesseract.js هر سه را از CDN می‌گیرد؛ این‌جا همه صریحاً عوض می‌شوند.)
 *  - موتور فقط با کلیک بارگذاری می‌شود؛ بار اول چند مگابایت دانلود و بعد در مرورگر نگه داشته می‌شود.
 *  - پیشرفت، زمان واقعی گذشته، امکان لغو و علت واقعی خطا نمایش داده می‌شود (بندهای ۹۸ و ۹۹ چک‌لیست).
 */
(function () {
  'use strict';

  var root = document.querySelector('[data-passport-reader]');
  if (!root) return;

  var startBtn = root.querySelector('[data-reader-start]');
  var cancelBtn = root.querySelector('[data-reader-cancel]');
  var statusEl = root.querySelector('[data-reader-status]');
  var progressEl = root.querySelector('[data-reader-progress]');
  var imageUrl = root.getAttribute('data-image-url');
  var postUrl = root.getAttribute('data-post-url');
  var staticBase = root.getAttribute('data-static'); // مثل /static/dastyar/ocr/
  var csrf = root.getAttribute('data-csrf');
  var isPdf = root.getAttribute('data-is-pdf') === '1';

  var PERSIAN = '۰۱۲۳۴۵۶۷۸۹';
  function fa(n) { return String(n).replace(/[0-9]/g, function (d) { return PERSIAN[d]; }); }
  function sec(ms) { return fa((ms / 1000).toFixed(1)); }

  var worker = null, cancelled = false, running = false, tStart = 0, ticker = null, loadMs = null;

  // ---------- نمایش وضعیت ----------
  function say(text, kind) {
    statusEl.textContent = text;
    statusEl.className = 'reader-status' + (kind ? ' is-' + kind : '');
  }
  function progress(p) {
    if (typeof p === 'number') { progressEl.hidden = false; progressEl.max = 1; progressEl.value = p; }
    else { progressEl.hidden = true; }
  }
  function setRunning(on) {
    running = on;
    startBtn.hidden = on;
    cancelBtn.hidden = !on;
    if (!on) { clearInterval(ticker); progress(null); }
  }
  function stage(text) {
    say(text + ' — زمان گذشته: ' + sec(performance.now() - tStart) + ' ثانیه');
  }

  // ---------- ابزار ----------
  function loadScript(src) {
    return new Promise(function (resolve, reject) {
      var s = document.createElement('script');
      s.src = src; s.async = true;
      s.onload = resolve;
      s.onerror = function () { reject(new Error('فایل موتور خواندن از خود اپ بارگذاری نشد: ' + src)); };
      document.head.appendChild(s);
    });
  }
  function checkCancel() { if (cancelled) throw new Error('CANCELLED'); }

  function cleanLine(t) {
    return (t || '').toUpperCase().replace(/[«‹＜]/g, '<').replace(/\s+/g, '').replace(/[^A-Z0-9<]/g, '');
  }
  function pickLines(text) {
    var lines = (text || '').split(/\r?\n/).map(cleanLine).filter(function (l) { return l.length >= 30; });
    for (var i = 0; i + 1 < lines.length; i++) {
      if (lines[i].charAt(0) === 'P') return [lines[i], lines[i + 1]];
    }
    if (lines.length >= 2) return [lines[lines.length - 2], lines[lines.length - 1]];
    return null;
  }

  // ---------- تصویر ----------
  function canvasOf(w, h) { var c = document.createElement('canvas'); c.width = w; c.height = h; return c; }

  function loadImageCanvas() {
    return fetch(imageUrl, { credentials: 'same-origin' }).then(function (r) {
      if (!r.ok) throw new Error('تصویر مدرک بارگذاری نشد (خطای ' + r.status + ').');
      return r.blob();
    }).then(function (blob) {
      return createImageBitmap(blob, { imageOrientation: 'from-image' });
    }).then(function (bmp) {
      var c = canvasOf(bmp.width, bmp.height);
      c.getContext('2d').drawImage(bmp, 0, 0);
      return c;
    });
  }

  // ردیف‌های MRZ پایین صفحه‌اند؛ چند برش امتحان می‌شود تا یکی رقم‌های کنترل را درست دربیاورد
  function bottomCrop(src, frac, scaleTo) {
    var h = Math.round(src.height * frac), y = src.height - h;
    var scale = Math.min(Math.max(scaleTo / src.width, 1), 3);
    var c = canvasOf(Math.round(src.width * scale), Math.round(h * scale));
    var ctx = c.getContext('2d');
    ctx.imageSmoothingEnabled = true; ctx.imageSmoothingQuality = 'high';
    ctx.drawImage(src, 0, y, src.width, h, 0, 0, c.width, c.height);
    return c;
  }
  function enhance(c, binary) {
    var ctx = c.getContext('2d'), img = ctx.getImageData(0, 0, c.width, c.height), d = img.data;
    var n = c.width * c.height, g = new Uint8Array(n), hist = new Uint32Array(256), i;
    for (i = 0; i < n; i++) { g[i] = (d[4 * i] * 0.299 + d[4 * i + 1] * 0.587 + d[4 * i + 2] * 0.114) | 0; hist[g[i]]++; }
    var lo = 0, hi = 255, acc = 0;
    for (i = 0; i < 256; i++) { acc += hist[i]; if (acc > n * 0.01) { lo = i; break; } }
    acc = 0;
    for (i = 255; i >= 0; i--) { acc += hist[i]; if (acc > n * 0.01) { hi = i; break; } }
    var span = Math.max(1, hi - lo), t = 128;
    if (binary) { // آستانه Otsu
      var sum = 0, sumB = 0, wB = 0, best = 0;
      for (i = 0; i < 256; i++) sum += i * hist[i];
      for (i = 0; i < 256; i++) {
        wB += hist[i]; if (!wB) continue;
        var wF = n - wB; if (!wF) break;
        sumB += i * hist[i];
        var mB = sumB / wB, mF = (sum - sumB) / wF, between = wB * wF * (mB - mF) * (mB - mF);
        if (between > best) { best = between; t = i; }
      }
    }
    for (i = 0; i < n; i++) {
      var v = Math.max(0, Math.min(255, ((g[i] - lo) * 255 / span) | 0));
      if (binary) v = g[i] > t ? 255 : 0;
      d[4 * i] = d[4 * i + 1] = d[4 * i + 2] = v; d[4 * i + 3] = 255;
    }
    ctx.putImageData(img, 0, 0);
    return c;
  }

  // ---------- PDF: اول متن داخل PDF، بعد تصویر ----------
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
      tc.items.forEach(function (it) {
        var y = Math.round(it.transform[5] / 3);
        (rows[y] = rows[y] || []).push(it);
      });
      return Object.keys(rows).map(Number).sort(function (a, b) { return b - a; }).map(function (y) {
        return rows[y].sort(function (a, b) { return a.transform[4] - b.transform[4]; })
          .map(function (it) { return it.str; }).join('');
      }).join('\n');
    });
  }
  function pdfCanvas(page) {
    var vp = page.getViewport({ scale: 3 });
    var c = canvasOf(Math.round(vp.width), Math.round(vp.height));
    return page.render({ canvasContext: c.getContext('2d'), viewport: vp }).promise.then(function () { return c; });
  }

  // ---------- سرور ----------
  function send(lines, extra) {
    var body = Object.assign({ line1: lines[0], line2: lines[1] }, extra || {});
    return fetch(postUrl, {
      method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf },
      body: JSON.stringify(body),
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
    if (navigator.deviceMemory) parts.push('mem=' + navigator.deviceMemory + 'GB');
    return parts.join('; ').slice(0, 200);
  }

  // ---------- موتور ----------
  function ensureWorker() {
    if (worker) return Promise.resolve(worker);
    var t0 = performance.now();
    var first = !window.Tesseract;
    return (first ? loadScript(staticBase + 'tesseract.min.js') : Promise.resolve()).then(function () {
      stage('بارگذاری موتور خواندن از خود اپ (بار اول حدود ۷ مگابایت؛ بعد در این مرورگر نگه داشته می‌شود)');
      return window.Tesseract.createWorker('eng', 1, {
        // هر سه مسیر صریحاً به خود اپ؛ پیش‌فرض Tesseract.js CDN است و نباید استفاده شود
        workerPath: staticBase + 'worker.min.js',
        corePath: staticBase + 'core',
        langPath: staticBase + 'lang',
        gzip: true,
        logger: function (m) {
          if (typeof m.progress === 'number') progress(m.progress);
          if (m.status) stage(m.status === 'recognizing text' ? 'خواندن متن' : 'آماده‌سازی موتور');
        },
      });
    }).then(function (w) {
      worker = w;
      return worker.setParameters({
        tessedit_char_whitelist: 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789<',
        tessedit_pageseg_mode: '6',
        preserve_interword_spaces: '0',
      });
    }).then(function () {
      loadMs = Math.round(performance.now() - t0);
      return worker;
    }).catch(function (e) {
      worker = null;
      throw new Error('موتور خواندن آماده نشد: ' + (e && e.message ? e.message : e));
    });
  }

  // ---------- جریان اصلی ----------
  function finishOk(j, meta) {
    say('✓ خوانده شد؛ رقم‌های کنترل MRZ درست است. مقدارها به‌عنوان پیشنهاد در فرم می‌آیند (زمان کل ' +
        sec(meta.total_ms) + ' ثانیه). در حال بارگذاری صفحه…', 'ok');
    setRunning(false);
    setTimeout(function () { window.location.reload(); }, 900);
  }

  function run() {
    cancelled = false; loadMs = null;
    tStart = performance.now();
    setRunning(true);
    ticker = setInterval(function () { if (running && !statusEl.classList.contains('is-ok')) {
      var t = statusEl.textContent.replace(/ — زمان گذشته: .*$/, '');
      statusEl.textContent = t + ' — زمان گذشته: ' + sec(performance.now() - tStart) + ' ثانیه';
    } }, 500);
    var attempts = 0, recognizeMs = 0, lastLines = null, lastConf = null, method = 'ocr';
    var meta = function (extra) {
      return Object.assign({
        method: method, confidence: lastConf, attempts: attempts, load_ms: loadMs, recognize_ms: recognizeMs,
        total_ms: Math.round(performance.now() - tStart), client_info: clientInfo(),
      }, extra || {});
    };

    var source = null;
    var prepare = isPdf
      ? pdfPage().then(function (page) {
          stage('خواندن متن داخل PDF با pdf.js');
          return pdfText(page).then(function (text) {
            var lines = pickLines(text);
            if (!lines) return pdfCanvas(page).then(function (c) { source = c; });
            attempts++;
            return send(lines, { dry_run: true }).then(function (j) {
              if (j.valid) { method = 'pdf_text'; lastLines = lines; return 'DONE_TEXT'; }
              return pdfCanvas(page).then(function (c) { source = c; });
            });
          });
        })
      : loadImageCanvas().then(function (c) { source = c; });

    return prepare.then(function (done) {
      checkCancel();
      if (done === 'DONE_TEXT') {
        return send(lastLines, meta({ method: 'pdf_text', confidence: null })).then(function (j) { finishOk(j, meta()); return 'OK'; });
      }
      return ensureWorker().then(function (w) {
        var plan = [[0.30, false], [0.22, false], [0.40, false], [0.30, true], [0.22, true], [0.40, true]];
        var i = 0;
        function next() {
          checkCancel();
          if (i >= plan.length) return 'FAIL';
          var step = plan[i++], t1 = performance.now();
          stage('خواندن ردیف‌های MRZ (تلاش ' + fa(i) + ' از ' + fa(plan.length) + ')');
          var canvas = enhance(bottomCrop(source, step[0], 2000), step[1]);
          return w.recognize(canvas).then(function (res) {
            recognizeMs += Math.round(performance.now() - t1);
            attempts++;
            lastConf = res.data && typeof res.data.confidence === 'number' ? res.data.confidence : null;
            var lines = pickLines(res.data && res.data.text);
            if (!lines) return next();
            lastLines = lines;
            return send(lines, { dry_run: true }).then(function (j) {
              if (!j.valid) return next();
              return send(lines, meta()).then(function (saved) { finishOk(saved, meta()); return 'OK'; });
            });
          });
        }
        return next();
      });
    }).then(function (outcome) {
      if (outcome === 'FAIL') {
        // ثبت نتیجه ناموفق (برای اندازه‌گیری)، بدون پیام و بدون پیشنهاد؛ فایل و تصویر دست‌نخورده می‌ماند
        var finish = function () {
          say('گذرنامه با اطمینان کافی خوانده نشد: رقم‌های کنترل MRZ درست درنیامد. فیلدها خالی ماندند. دوباره تلاش کنید (تصویر واضح‌تر یا کامل‌تر) یا اطلاعات را دستی وارد کنید.', 'bad');
          setRunning(false);
        };
        if (lastLines) { return send(lastLines, meta({ quiet: true })).then(finish, finish); }
        say('در تصویر دو ردیف MRZ پیدا نشد. مطمئن شوید کل صفحه مشخصات گذرنامه با ردیف‌های پایین دیده می‌شود. فیلدها خالی ماندند؛ دستی وارد کنید.', 'bad');
        setRunning(false);
      }
    }).catch(function (e) {
      if (worker && cancelled) { try { worker.terminate(); } catch (x) { /* بسته شد */ } worker = null; }
      if (cancelled || (e && e.message === 'CANCELLED')) { say('خواندن لغو شد. چیزی ذخیره نشد.', ''); }
      else { say('خواندن انجام نشد: ' + (e && e.message ? e.message : e) + ' — فایل و اطلاعات دست‌نخورده ماند؛ دوباره تلاش کنید یا دستی وارد کنید.', 'bad'); }
      setRunning(false);
    });
  }

  startBtn.addEventListener('click', function () { if (!running) run(); });
  cancelBtn.addEventListener('click', function () {
    cancelled = true;
    say('در حال لغو…');
    if (worker) { try { worker.terminate(); } catch (x) { /* ignore */ } worker = null; }
  });
})();
