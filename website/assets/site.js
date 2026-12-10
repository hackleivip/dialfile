/* 官网脚本：主题切换、移动端菜单、复制按钮。无第三方依赖。 */
(function () {
  'use strict';

  // ---------- 主题 ----------
  var root = document.documentElement;
  var toggle = document.getElementById('themeToggle');
  if (toggle) {
    toggle.addEventListener('click', function () {
      var next = root.getAttribute('data-theme') === 'light' ? 'dark' : 'light';
      root.setAttribute('data-theme', next);
      try { localStorage.setItem('dialfile-site-theme', next); } catch (e) {}
    });
  }

  // ---------- 移动端菜单 ----------
  var navBtn = document.getElementById('navToggle');
  var nav = document.getElementById('siteNav');
  if (navBtn && nav) {
    navBtn.addEventListener('click', function () {
      var open = nav.classList.toggle('open');
      navBtn.setAttribute('aria-expanded', open ? 'true' : 'false');
      navBtn.setAttribute('aria-label', open ? '关闭菜单' : '打开菜单');
    });
  }

  // ---------- 复制 ----------
  document.querySelectorAll('[data-copy]').forEach(function (el) {
    el.addEventListener('click', function () {
      var text = el.getAttribute('data-copy') || '';
      var done = function () {
        var old = el.textContent;
        el.textContent = '已复制';
        setTimeout(function () { el.textContent = old; }, 1600);
      };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(done, function () {});
      } else {
        var ta = document.createElement('textarea');
        ta.value = text; document.body.appendChild(ta); ta.select();
        try { document.execCommand('copy'); done(); } catch (e) {}
        document.body.removeChild(ta);
      }
    });
  });
})();
