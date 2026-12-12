/*
 * نمایشگر تصویر مدرک با زوم این/اوت و ابزار تنظیم ناحیه.
 * بدون وابستگی؛ اگر جاوااسکریپت کار نکند، تصویر همچنان نمایش داده می‌شود (همان <img>).
 *
 *  [data-zoom-viewer]   : دکمه‌های data-zoom="in|out|fit"، صحنه .zoom-stage، نشانگر data-zoom-level
 *  [data-region-editor] : کشیدن مستطیل روی تصویر کامل؛ مختصات نسبی در ورودی‌های x و y و w و h فرم
 */
(function () {
  'use strict';

  var PERSIAN = '۰۱۲۳۴۵۶۷۸۹';
  function fa(n) { return String(n).replace(/[0-9]/g, function (d) { return PERSIAN[d]; }); }
  function clamp(v, lo, hi) { return Math.min(hi, Math.max(lo, v)); }

  // ---------- زوم ----------
  function initViewer(root) {
    var stage = root.querySelector('.zoom-stage');
    var img = stage && stage.querySelector('img');
    var level = root.querySelector('[data-zoom-level]');
    if (!stage || !img) return;

    // زوم اوت حداکثر تا «نمای کامل» (۱۰۰٪) می‌رود؛ زوم این تا ۸ برابر (docs/cto-answers-12.md)
    var MIN = 1, MAX = 8, STEP = 1.25, ZOOMED = 1.001;
    // «کل صفحه»: تصویر هم‌عرض قاب می‌نشیند و بدون زوم هم با کشیدن یا چرخ ماوس بالا و پایین می‌رود
    var FIT_WIDTH = root.getAttribute('data-fit') === 'width';
    var nw = 0, nh = 0, base = 1, s = 1, tx = 0, ty = 0;
    var pointers = {}, lastDist = 0, dragging = null;

    var btnIn = root.querySelector('[data-zoom="in"]');
    var btnOut = root.querySelector('[data-zoom="out"]');
    var btnFit = root.querySelector('[data-zoom="fit"]');

    // تصویر بزرگ‌شده هرگز از قاب بیرون نمی‌رود؛ وقتی کامل در قاب جا شود وسط می‌نشیند (نمای کامل)
    function clampPan() {
      var W = stage.clientWidth, H = stage.clientHeight;
      var iw = nw * base * s, ih = nh * base * s;
      tx = iw <= W ? (W - iw) / 2 : clamp(tx, W - iw, 0);
      ty = ih <= H ? (H - ih) / 2 : clamp(ty, H - ih, 0);
    }
    // آیا تصویر از قاب بزرگ‌تر است (چیزی برای کشیدن هست)؟
    function canPan() {
      return s > ZOOMED || nw * base * s > stage.clientWidth + 1 || nh * base * s > stage.clientHeight + 1;
    }
    function apply() {
      clampPan();
      img.style.transform = 'translate(' + tx + 'px,' + ty + 'px) scale(' + (base * s) + ')';
      var zoomed = s > ZOOMED;
      stage.classList.toggle('can-pan', canPan());
      // آیکون دست فقط وقتی تصویر زوم این است (چیزی برای کشیدن هست)
      stage.classList.toggle('is-zoomed', zoomed);
      if (!zoomed) stage.classList.remove('is-grabbing');
      if (level) level.textContent = fa(Math.round(s * 100)) + '٪';
      if (btnOut) btnOut.disabled = !zoomed;   // در نمای کامل، زوم اوت معنا ندارد
      if (btnFit) btnFit.disabled = !zoomed;
      if (btnIn) btnIn.disabled = s >= MAX;
    }
    function fit() {
      var W = stage.clientWidth, H = stage.clientHeight;
      base = FIT_WIDTH ? W / nw : Math.min(W / nw, H / nh);
      s = 1;
      tx = (W - nw * base) / 2;
      ty = FIT_WIDTH ? 0 : (H - nh * base) / 2;
      apply();
    }
    function zoomAt(factor, cx, cy) {
      var ns = clamp(s * factor, MIN, MAX);
      if (ns < ZOOMED) ns = 1;  // زوم اوت تصویر را دقیقاً به نمای کامل برمی‌گرداند
      factor = ns / s;
      tx = cx - (cx - tx) * factor;
      ty = cy - (cy - ty) * factor;
      s = ns;
      apply();
    }
    function center() { return [stage.clientWidth / 2, stage.clientHeight / 2]; }

    function ready() {
      nw = img.naturalWidth; nh = img.naturalHeight;
      if (!nw || !nh) return;
      img.style.width = nw + 'px';
      img.style.height = nh + 'px';
      fit();
    }
    if (img.complete && img.naturalWidth) ready(); else img.addEventListener('load', ready);
    window.addEventListener('resize', function () { if (nw) fit(); });

    root.querySelectorAll('[data-zoom]').forEach(function (btn) {
      btn.addEventListener('click', function () {
        var c = center(), a = btn.getAttribute('data-zoom');
        if (a === 'in') zoomAt(STEP, c[0], c[1]);
        else if (a === 'out') zoomAt(1 / STEP, c[0], c[1]);
        else fit();
      });
    });

    // چرخ ماوس فقط با Ctrl یا ⌘ زوم می‌کند تا اسکرول عادی صفحه خراب نشود
    stage.addEventListener('wheel', function (e) {
      if (!(e.ctrlKey || e.metaKey)) {
        // بدون Ctrl: اگر تصویر از قاب بلندتر است، خود تصویر بالا و پایین می‌رود؛ در لبه، صفحه اسکرول می‌شود
        if (!canPan()) return;
        var before = ty;
        ty -= e.deltaY;
        apply();
        if (ty !== before) e.preventDefault();
        return;
      }
      e.preventDefault();
      var r = stage.getBoundingClientRect();
      zoomAt(e.deltaY < 0 ? STEP : 1 / STEP, e.clientX - r.left, e.clientY - r.top);
    }, { passive: false });

    stage.addEventListener('keydown', function (e) {
      var c = center(), handled = true;
      if (e.key === '+' || e.key === '=') zoomAt(STEP, c[0], c[1]);
      else if (e.key === '-' || e.key === '_') zoomAt(1 / STEP, c[0], c[1]);
      else if (e.key === '0') fit();
      else if (e.key === 'ArrowLeft') { tx += 40; apply(); }
      else if (e.key === 'ArrowRight') { tx -= 40; apply(); }
      else if (e.key === 'ArrowUp') { ty += 40; apply(); }
      else if (e.key === 'ArrowDown') { ty -= 40; apply(); }
      else handled = false;
      if (handled) e.preventDefault();
    });

    // جابه‌جایی با کشیدن و زوم با دو انگشت
    stage.addEventListener('pointerdown', function (e) {
      stage.setPointerCapture(e.pointerId);
      pointers[e.pointerId] = { x: e.clientX, y: e.clientY };
      var ids = Object.keys(pointers);
      if (ids.length === 1) dragging = { x: e.clientX, y: e.clientY, tx: tx, ty: ty };
      if (ids.length === 2) { dragging = null; lastDist = dist(); }
      if (canPan()) stage.classList.add('is-grabbing');  // دست بسته هنگام کشیدن
    });
    stage.addEventListener('pointermove', function (e) {
      if (!pointers[e.pointerId]) return;
      pointers[e.pointerId] = { x: e.clientX, y: e.clientY };
      var ids = Object.keys(pointers);
      if (ids.length >= 2) {
        var d = dist();
        if (lastDist) {
          var r = stage.getBoundingClientRect(), m = mid();
          zoomAt(d / lastDist, m[0] - r.left, m[1] - r.top);
        }
        lastDist = d;
      } else if (dragging && canPan()) {
        tx = dragging.tx + (e.clientX - dragging.x);
        ty = dragging.ty + (e.clientY - dragging.y);
        stage.classList.add('has-panned');  // راهنمای دست دیگر لازم نیست
        apply();
      }
    });
    function endPointer(e) {
      delete pointers[e.pointerId];
      lastDist = 0;
      var ids = Object.keys(pointers);
      if (ids.length === 1) {
        var p = pointers[ids[0]];
        dragging = { x: p.x, y: p.y, tx: tx, ty: ty };
      } else { dragging = null; stage.classList.remove('is-grabbing'); }
    }
    stage.addEventListener('pointerup', endPointer);
    stage.addEventListener('pointercancel', endPointer);
    function pts() { return Object.keys(pointers).map(function (k) { return pointers[k]; }); }
    function dist() { var p = pts(); return Math.hypot(p[0].x - p[1].x, p[0].y - p[1].y); }
    function mid() { var p = pts(); return [(p[0].x + p[1].x) / 2, (p[0].y + p[1].y) / 2]; }
  }

  // ---------- تنظیم ناحیه ----------
  function initEditor(root) {
    var stage = root.querySelector('[data-region-stage]');
    var img = stage && stage.querySelector('img');
    var box = stage && stage.querySelector('.region-box');
    var form = root.querySelector('form');
    if (!stage || !img || !box || !form) return;
    var fields = {};
    ['x', 'y', 'w', 'h'].forEach(function (k) { fields[k] = form.querySelector('input[name="' + k + '"]'); });
    var save = form.querySelector('[data-region-save]');
    var start = null;

    function show(r) {
      box.hidden = false;
      box.style.left = (r.x * 100) + '%';
      box.style.top = (r.y * 100) + '%';
      box.style.width = (r.w * 100) + '%';
      box.style.height = (r.h * 100) + '%';
    }
    function point(e) {
      var b = img.getBoundingClientRect();
      return { x: clamp((e.clientX - b.left) / b.width, 0, 1), y: clamp((e.clientY - b.top) / b.height, 0, 1) };
    }
    function rect(a, b) {
      return { x: Math.min(a.x, b.x), y: Math.min(a.y, b.y), w: Math.abs(a.x - b.x), h: Math.abs(a.y - b.y) };
    }
    try {
      var initial = JSON.parse(stage.getAttribute('data-initial') || 'null');
      if (initial) show(initial);
    } catch (err) { /* بدون ناحیه اولیه */ }

    stage.addEventListener('pointerdown', function (e) {
      e.preventDefault();
      stage.setPointerCapture(e.pointerId);
      start = point(e);
    });
    stage.addEventListener('pointermove', function (e) {
      if (!start) return;
      show(rect(start, point(e)));
    });
    stage.addEventListener('pointerup', function (e) {
      if (!start) return;
      var r = rect(start, point(e));
      start = null;
      if (r.w < 0.05 || r.h < 0.05) return; // کوچک‌تر از حد مجاز؛ نادیده
      show(r);
      ['x', 'y', 'w', 'h'].forEach(function (k) { if (fields[k]) fields[k].value = r[k].toFixed(4); });
      if (save) save.disabled = false;
    });
  }

  document.querySelectorAll('[data-zoom-viewer]').forEach(initViewer);
  document.querySelectorAll('[data-region-editor]').forEach(initEditor);
})();
