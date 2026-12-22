/* TasteCard v3 — 부트 (CSP script-src 'self' 라 인라인 스크립트 없이 호출) */
(function () {
  'use strict';
  function start() {
    try {
      window.TasteCardV3.App.boot().then(function (app) {
        window.__tc3App = app;
        window.__tc3Ready = true;
      }).catch(function (e) {
        window.__tc3Error = String(e && e.stack || e);
        var root = document.getElementById('root');
        if (root) root.textContent = '불러오지 못했습니다. 페이지를 새로고침해 주세요.';
      });
    } catch (e) {
      window.__tc3Error = String(e && e.stack || e);
    }
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();
})();
