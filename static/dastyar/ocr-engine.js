/*
 * بارگذاری مطمئن موتور خواندن (Tesseract.js از خود اپ) برای خواندن گذرنامه و گواهینامه.
 *
 * علت وجود (گزارش آزمون دفتر، ۱ دسامبر ۲۰۲۶): روی هاست، شمارنده ثانیه می‌شمرد و هیچ نتیجه یا خطایی برنمی‌گشت.
 * این فایل سه کار می‌کند:
 *  ۱) پیش‌بررسی: همه فایل‌های لازم موتور (worker، هسته، داده زبان) قبل از شروع با درخواست HEAD سنجیده می‌شوند؛
 *     اگر فایلی نیست، نام همان فایل و کد خطا نشان داده می‌شود.
 *  ۲) داده زبان همیشه با نام .gz خواسته می‌شود (gzip=true). سرور با یا بدون Content-Encoding: gzip هر دو جواب می‌دهد؛
 *     تغییر این گزینه نام فایل را عوض می‌کند و ۴۰۴ می‌دهد (آزموده شد).
 *  ۳) مهلت زمانی برای بارگذاری موتور و هر بار خواندن؛ بعد از مهلت، موتور بسته می‌شود و خطای روشن می‌آید.
 */
(function () {
  'use strict';

  var ENGINE_FILES = ['worker.min.js', 'core/tesseract-core-lstm.wasm.js', 'core/tesseract-core-simd-lstm.wasm.js',
                      'core/tesseract-core-relaxedsimd-lstm.wasm.js', 'lang/eng.traineddata.gz'];
  var LOAD_TIMEOUT_MS = 120000;
  var RECOGNIZE_TIMEOUT_MS = 90000;
  // فقط برای آزمون خودکار: مهلت کوتاه‌تر قبل از بارگذاری صفحه تنظیم می‌شود
  function loadTimeout() { return window.__dastyarOcrLoadTimeoutMs || LOAD_TIMEOUT_MS; }

  function TimeoutError(label, ms) {
    var e = new Error('TIMEOUT');
    e.label = label; e.ms = ms; e.isTimeout = true;
    return e;
  }

  function withTimeout(promise, ms, label) {
    return new Promise(function (resolve, reject) {
      var t = setTimeout(function () { reject(TimeoutError(label, ms)); }, ms);
      promise.then(function (v) { clearTimeout(t); resolve(v); }, function (e) { clearTimeout(t); reject(e); });
    });
  }

  // پیش‌بررسی فایل‌ها؛ خروجی: { gzip: true|false } یا خطای فارسی با نام فایل
  function preflight(staticBase) {
    var gzip = true;
    return ENGINE_FILES.reduce(function (chain, file) {
      return chain.then(function () {
        return withTimeout(fetch(staticBase + file, { method: 'HEAD', credentials: 'same-origin', cache: 'no-store' }), 20000, 'check:' + file)
          .then(function (r) {
            if (!r.ok) throw new Error('فایل موتور خواندن روی سرور پیدا نشد یا خطا داد: ' + file + ' (کد ' + r.status + '). ' +
              'مدیر سامانه باید فایل‌های static را جمع‌آوری و سرو کند (collectstatic و نگاشت static).');
          }, function (e) {
            if (e && e.isTimeout) throw new Error('پاسخ سرور برای فایل موتور خواندن نیامد: ' + file);
            throw new Error('اتصال به فایل موتور خواندن برقرار نشد: ' + file);
          });
      });
    }, Promise.resolve()).then(function () { return { gzip: gzip }; });
  }

  function loadScript(src) {
    return new Promise(function (resolve, reject) {
      var s = document.createElement('script');
      s.src = src; s.async = true; s.onload = resolve;
      s.onerror = function () { reject(new Error('فایل موتور خواندن از خود اپ بارگذاری نشد: ' + src)); };
      document.head.appendChild(s);
    });
  }

  /*
   * ساخت worker با مهلت و پیش‌بررسی. opts: { lang, params, onStage(text), onProgress(p) }.
   * خطاها پیام فارسی روشن دارند؛ در مهلت، worker بسته می‌شود.
   */
  function createWorker(staticBase, opts) {
    var stage = opts.onStage || function () {};
    var workerError = null;
    stage('بررسی فایل‌های موتور خواندن');
    return preflight(staticBase).then(function (pre) {
      return (window.Tesseract ? Promise.resolve() : loadScript(staticBase + 'tesseract.min.js')).then(function () {
        stage('بارگذاری موتور خواندن از خود اپ');
        var created = window.Tesseract.createWorker(opts.lang || 'eng', 1, {
          // هر سه مسیر صریحاً به خود اپ؛ پیش‌فرض Tesseract.js CDN است و نباید استفاده شود
          workerPath: staticBase + 'worker.min.js',
          corePath: staticBase + 'core',
          langPath: staticBase + 'lang',
          gzip: true,
          errorHandler: function (e) { workerError = e; },
          logger: function (m) {
            if (typeof m.progress === 'number' && opts.onProgress) opts.onProgress(m.progress);
            if (m.status) stage(m.status === 'recognizing text' ? 'خواندن متن' :
              (/lang|traineddata/i.test(m.status) ? 'بارگذاری داده زبان' : 'آماده‌سازی موتور'));
          },
        });
        return withTimeout(created, loadTimeout(), 'load').catch(function (e) {
          created.then(function (w) { try { w.terminate(); } catch (x) { /* بسته شد */ } }, function () {});
          throw e;
        });
      });
    }).then(function (w) {
      return (opts.params ? w.setParameters(opts.params) : Promise.resolve()).then(function () { return w; });
    }).catch(function (e) {
      if (e && e.isTimeout) {
        throw new Error('بارگذاری موتور خواندن بیش از ' + Math.round(loadTimeout() / 1000) + ' ثانیه طول کشید و متوقف شد' +
          (workerError ? ' (' + String(workerError && workerError.message || workerError).slice(0, 120) + ')' : '') +
          '. اتصال اینترنت و سرور را بررسی کنید یا دوباره تلاش کنید.');
      }
      throw new Error('موتور خواندن آماده نشد: ' + (e && e.message ? e.message : e));
    });
  }

  // یک بار خواندن با مهلت؛ در مهلت worker بسته می‌شود تا کار معلق نماند
  function recognize(worker, image, label) {
    return withTimeout(worker.recognize(image), RECOGNIZE_TIMEOUT_MS, label || 'recognize').catch(function (e) {
      if (e && e.isTimeout) {
        try { worker.terminate(); } catch (x) { /* بسته شد */ }
        throw new Error('خواندن تصویر بیش از ' + Math.round(RECOGNIZE_TIMEOUT_MS / 1000) +
          ' ثانیه طول کشید و متوقف شد. تصویر کوچک‌تر یا واضح‌تر امتحان کنید یا اطلاعات را دستی وارد کنید.');
      }
      throw e;
    });
  }

  window.DastyarOcr = { preflight: preflight, createWorker: createWorker, recognize: recognize, withTimeout: withTimeout,
                        ENGINE_FILES: ENGINE_FILES, LOAD_TIMEOUT_MS: LOAD_TIMEOUT_MS, RECOGNIZE_TIMEOUT_MS: RECOGNIZE_TIMEOUT_MS };
})();
