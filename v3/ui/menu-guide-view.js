/* ============================================================
   TasteCard v3 — Menu Guide v2.1 화면 (v3/ui/menu-guide-view.js)
   ------------------------------------------------------------
   · 위치: 모임방 → '모임 취향' 탭 내부 전환 [취향 통계 | Menu Guide] (최상위 탭 추가 없음)
   · 계산은 MenuGuideModel(순수 함수)에 위임. 이 파일은 렌더·아코디언·미리보기·복사/공유 재검증·무효화만 담당.
   · 화면 순서 고정(v2.1 §5-3): ① sticky 경고 배너 → ② 상단 한 줄 요약(Must Avoid 먼저)
     → ③ Must Avoid(기본 펼침 · Good Match보다 위) → ④ 확인 필요 사항 → ⑤ Better Avoid → ⑥ Good Match
     → ⑦ 취향 충돌(토글) → ⑧ Drink Guide → ⑨ Dining Note → ⑩ 식당 예약 참고사항 → 하단 고정 [요약 미리보기].
   · 복사·공유 직전 cards_view 재조회 → 재생성 → canonicalJSON signature 일치 시에만 실행.
     불일치·조회 실패·세션 만료 → 기존 미리보기 무효화·차단·새 미리보기에서 재확인.
   · 외부 요약에는 알레르기·인원수·공개 카드 수 없음(ShareDTO 화이트리스트).
   ============================================================ */
(function (global, factory) {
  var api = factory(global);
  if (typeof module === 'object' && module.exports) module.exports = api;
  else {
    global.TasteCardV3 = global.TasteCardV3 || {};
    global.TasteCardV3.MenuGuideView = api;
  }
})(typeof window !== 'undefined' ? window : globalThis, function (global) {
  'use strict';

  var SCRIPT_BASE = (function () {
    try {
      var d = global.document;
      var s = d && d.currentScript;
      if (s && s.src) return s.src.replace(/[^\/]*$/, '').replace(/\/$/, '/');
    } catch (e) { /* ignore */ }
    return '/v3/ui/';
  })();

  var assetsPromise = null;
  function loadAssets(opts) {
    opts = opts || {};
    var M = global.TasteCardV3.MenuGuideModel;
    if (opts.lexicon && opts.catalog) return Promise.resolve({ lexicon: opts.lexicon, catalog: opts.catalog });
    if (assetsPromise) return assetsPromise;
    var lexUrl = opts.lexiconUrl || (SCRIPT_BASE + 'menu-guide-lexicon.json');
    var catUrl = opts.catalogUrl || (SCRIPT_BASE + 'menu-catalog.ko.json');
    assetsPromise = Promise.all([
      fetch(lexUrl, { cache: 'no-store' }).then(function (r) { if (!r.ok) throw new Error('lexicon ' + r.status); return r.json(); }),
      fetch(catUrl, { cache: 'no-store' }).then(function (r) { if (!r.ok) throw new Error('catalog ' + r.status); return r.json(); })
    ]).then(function (pair) { return { lexicon: pair[0], catalog: pair[1] }; }).catch(function (e) { assetsPromise = null; throw e; });
    return assetsPromise;
  }
  function resetAssetCache() { assetsPromise = null; }

  function mount(container, opts) {
    opts = opts || {};
    var doc = global.document;
    var V = global.TasteCardV3;
    var M = V.MenuGuideModel;
    var host = opts.host || {};
    var viewer = opts.viewer || null;
    var state = {
      destroyed: false, gen: 0, loading: true, error: null,
      lexicon: null, catalog: null, guide: null,
      previewSession: null, dialog: null, conflictsOpen: false, conflictTried: false,
      openSections: { 'must-avoid': true, 'check-needed': true, 'good-match': true },
      lastAction: null, refetchCount: 0, clipboardWrites: 0, shareCalls: 0
    };

    function toast(msg, tone) { if (host && typeof host.toast === 'function') host.toast(msg, tone || 'ok'); }

    function loadCards() {
      state.refetchCount++;
      if (typeof opts.loadCards === 'function') return Promise.resolve(opts.loadCards());
      var a = opts.adapter;
      if (opts.cards && !a) return Promise.resolve(opts.cards);
      return Promise.resolve(a.demoRoom.cards(opts.slug)).then(function (r) { if (!Array.isArray(r)) throw new Error('cards_view'); return r; });
    }

    function sessionStillValid() {
      if (typeof opts.sessionStillValid === 'function') {
        try { return opts.sessionStillValid() === true; } catch (e) { return false; }
      }
      if (host && typeof host.session === 'function') {
        try {
          var sess = host.session();
          if (sess && typeof sess === 'object') return !!(sess.userId || sess.id); // 로그아웃 후 userId 가 비면 세션 없음
          return !!sess;
        } catch (e) { return false; }
      }
      return true;
    }

    function optsForGate() {
      var room = opts.room || {};
      return {
        gatheringClosed: !!(room.status === 'closed' || room.active === false || room.closed === true),
        authInvalid: false, fetchFailed: false
      };
    }

    function clearNode(n) { if (n && n.parentNode) n.parentNode.removeChild(n); }

    function closeDialog() {
      if (state.dialog) {
        try { state.dialog.close(); } catch (e) { /* ignore */ }
        clearNode(state.dialog);
        state.dialog = null;
      }
    }

    function el(tag, cls, text) {
      var n = doc.createElement(tag);
      if (cls) n.className = cls;
      if (text != null) n.textContent = text;
      return n;
    }

    /* ------------------------------------------------ 렌더 */
    function render() {
      if (state.destroyed) return;
      closeDialog();
      container.replaceChildren();
      var root = el('div', 'mg-root');
      root.setAttribute('data-menu-guide', 'v2.1');
      container.appendChild(root);

      if (state.loading) {
        root.appendChild(el('p', 'muted', '메뉴 가이드를 계산하는 중…')).setAttribute('data-mg-loading', 'true');
        return;
      }
      if (state.error) {
        var errPanel = el('div', 'panel warn mg-error');
        errPanel.setAttribute('role', 'alert');
        errPanel.setAttribute('data-mg-error', state.error);
        errPanel.appendChild(el('p', '', state.error === 'auth' ? M.layerAMessage ? M.layerAMessage('A1') : '세션이 만료되었거나 권한이 없습니다 — 다시 로그인하거나 다시 조회해 주세요.' : '정보를 불러오지 못했습니다 — 다시 시도'));
        var retry = el('button', 'primary', '다시 시도');
        retry.type = 'button'; retry.setAttribute('data-mg-action', 'retry');
        retry.onclick = function () { refresh(); };
        errPanel.appendChild(retry);
        root.appendChild(errPanel);
        return;
      }
      var g = state.guide;
      if (!g) return;
      var view = g.view;

      // Layer A — 전체 비활성
      if (view.gate && view.gate.layer === 'A') {
        var aPanel = el('div', 'panel warn');
        aPanel.setAttribute('role', 'note');
        aPanel.setAttribute('data-mg-layer-a', view.gate.id);
        aPanel.appendChild(el('p', '', view.message || ''));
        root.appendChild(aPanel);
        return;
      }

      // ① sticky 경고 배너
      var banner = el('section', 'panel warn mg-banner');
      banner.setAttribute('role', 'note');
      banner.setAttribute('data-mg-banner', 'true');
      // QA-04 — 반복 경고 축소: 스크린 배너 문구는 데이터로 유지하되 화면에는 표준 고지 한 번만 보여 준다.
      banner.appendChild(el('p', 'mg-banner-standard', view.banner.standard));
      banner.appendChild(el('p', 'muted', view.banner.cardNote));
      if (view.banner.badges && view.banner.badges.length) {
        var badges = el('div', 'mg-badges');
        view.banner.badges.forEach(function (b) {
          var bd = el('span', 'mg-badge' + (b.id === 'B1' ? ' mg-badge-allergy' : ''));
          bd.textContent = b.label;
          bd.setAttribute('data-mg-badge', b.id);
          badges.appendChild(bd);
        });
        banner.appendChild(badges);
      }
      root.appendChild(banner);

      // ② 상단 한 줄 요약 — Must Avoid 먼저
      var summary = el('p', 'mg-summary', view.summaryLine || '');
      summary.setAttribute('data-mg-summary', 'true');
      root.appendChild(summary);

      // ③~⑩ 섹션
      var secs = view.sections || [];
      function cardNode(c) {
        var card = el('article', 'mg-card' + (c.tier === 'check_needed' ? ' mg-card-check' : ''));
        card.setAttribute('data-mg-candidate', c.id);
        card.setAttribute('data-mg-tier', c.tier || 'good_match');
        var head = el('div', 'mg-card-head');
        head.appendChild(el('h3', '', c.name));
        if (c.courseLabel) {
          var chip = el('span', 'mg-course-chip', c.courseLabel);
          chip.setAttribute('data-mg-course', c.courseRole || '');
          head.appendChild(chip);
        }
        card.appendChild(head);
        if (c.scopeNotes && c.scopeNotes.length) {
          var ul0 = el('ul', 'mg-scope');
          c.scopeNotes.forEach(function (r) { ul0.appendChild(el('li', '', r)); });
          card.appendChild(ul0);
        }
        if (c.reason && c.reason.length) {
          var ul = el('ul', 'mg-reason');
          c.reason.forEach(function (r) { ul.appendChild(el('li', '', r)); });
          card.appendChild(ul);
        }
        if (c.checkItems && c.checkItems.length) {
          var ul2 = el('ul', 'mg-check');
          c.checkItems.forEach(function (r) { ul2.appendChild(el('li', '', r)); });
          card.appendChild(ul2);
        }
        if (c.dataNote) card.appendChild(el('p', 'muted', c.dataNote));
        if (c.tier === 'check_needed') {
          var b = el('span', 'mg-badge mg-badge-check', '확인 필요');
          b.setAttribute('data-mg-card-badge', 'check-needed');
          card.appendChild(b);
        }
        return card;
      }
      function sectionNode(sec) {
        var wrap = el('section', 'panel mg-section');
        wrap.setAttribute('data-mg-section', sec.id);
        var h2 = el('h2', 'mg-sec-h');
        var open = state.openSections[sec.id] !== undefined ? state.openSections[sec.id] : sec.defaultOpen === true;
        var acc = el('button', 'mg-acc');
        acc.type = 'button';
        acc.setAttribute('aria-expanded', String(open));
        acc.setAttribute('aria-controls', 'mg-body-' + sec.id);
        acc.setAttribute('data-mg-acc', sec.id);
        var title = el('span', 'mg-sec-title', sec.heading);
        acc.appendChild(title);
        if (sec.countHint) acc.appendChild(el('span', 'mg-sec-hint', sec.countHint));
        h2.appendChild(acc);
        wrap.appendChild(h2);
        var body = el('div', 'mg-sec-body');
        body.id = 'mg-body-' + sec.id;
        if (!open) body.hidden = true;
        acc.onclick = function () {
          var now = acc.getAttribute('aria-expanded') !== 'true';
          acc.setAttribute('aria-expanded', String(now));
          body.hidden = !now;
          state.openSections[sec.id] = now;
        };
        return { wrap: wrap, body: body, acc: acc };
      }

      secs.forEach(function (sec) {
        var node = sectionNode(sec);
        var body = node.body;
        if (sec.id === 'must-avoid') {
          if (!sec.items || !sec.items.length) {
            body.appendChild(el('p', 'muted', sec.empty || '분류된 알레르기·엄격 제한 없음')).setAttribute('data-mg-empty', 'must-avoid');
          } else {
            sec.items.forEach(function (it) {
              var row = el('div', 'mg-item');
              row.setAttribute('data-mg-must-item', 'true');
              var badge = el('span', 'badge-allergy', it.label);
              row.appendChild(badge);
              if (it.count != null) row.appendChild(el('span', 'mg-item-count', it.count + '명'));
              if (it.note) row.appendChild(el('span', 'mg-item-note', it.note));
              body.appendChild(row);
            });
          }
        } else if (sec.id === 'check-needed') {
          sec.items.forEach(function (it) { body.appendChild(el('p', 'mg-check-item', it.label)); });
        } else if (sec.id === 'better-avoid') {
          if (!sec.items || !sec.items.length) body.appendChild(el('p', 'muted', sec.empty || '가급적 피할 항목 없음')).setAttribute('data-mg-empty', 'better-avoid');
          else sec.items.forEach(function (it) {
            var row = el('div', 'mg-item');
            row.appendChild(el('span', 'mg-item-label', it.label));
            if (it.count != null) row.appendChild(el('span', 'mg-item-count', it.count + '명'));
            if (it.note && it.note !== it.label) row.appendChild(el('span', 'mg-item-note', it.note));
            body.appendChild(row);
          });
        } else if (sec.id === 'good-match' || sec.id === 'check-needed-candidates') {
          if (sec.note) body.appendChild(el('p', 'mg-cand-note', sec.note));
          if (sec.cards && sec.cards.length) {
            var grid = el('div', 'mg-grid');
            sec.cards.forEach(function (c) { grid.appendChild(cardNode(c)); });
            body.appendChild(grid);
          } else {
            var em = el('p', 'mg-empty-msg', sec.empty || '');
            em.setAttribute('data-mg-empty', sec.id);
            if (sec.id === 'good-match') em.setAttribute('data-mg-d4-reason', sec.d4Reason || '');
            body.appendChild(em);
          }
        } else if (sec.id === 'conflicts') {
          var toggle = el('button', 'chip-btn', (sec.toggleLabel || '충돌 후보 보기') + (state.conflictsOpen ? ' ✓' : ''));
          toggle.type = 'button';
          toggle.setAttribute('aria-pressed', String(state.conflictsOpen));
          toggle.setAttribute('data-mg-action', 'toggle-conflicts');
          var clist = el('div', 'mg-conflict-list');
          clist.setAttribute('data-mg-conflict-list', 'true');
          if (!state.conflictsOpen) clist.hidden = true;
          (sec.items || []).forEach(function (it) {
            var row = el('div', 'mg-item');
            row.setAttribute('data-mg-conflict-item', 'true');
            if (it.tag) {
              var tg = el('span', 'chip', it.tag); tg.setAttribute('data-mg-tag', 'conflict'); row.appendChild(tg);
            }
            row.appendChild(el('span', '', it.label));
            clist.appendChild(row);
          });
          if (!sec.items || !sec.items.length) clist.appendChild(el('p', 'muted', sec.empty || '취향 충돌 항목 없음'));
          toggle.onclick = function () {
            state.conflictsOpen = !state.conflictsOpen;
            toggle.setAttribute('aria-pressed', String(state.conflictsOpen));
            toggle.textContent = (sec.toggleLabel || '충돌 후보 보기') + (state.conflictsOpen ? ' ✓' : '');
            clist.hidden = !state.conflictsOpen;
            state.openSections['conflicts'] = true;
            node.acc.setAttribute('aria-expanded', 'true');
            body.hidden = false;
          };
          body.appendChild(toggle);
          body.appendChild(clist);
        } else if (sec.id === 'drink-guide') {
          if (!sec.items || !sec.items.length) body.appendChild(el('p', 'muted', sec.empty || '음료 정보 없음')).setAttribute('data-mg-empty', 'drink-guide');
          else sec.items.forEach(function (it) {
            var row = el('div', 'mg-item');
            row.setAttribute('data-mg-drink-item', 'true');
            row.appendChild(el('span', '', it.label));
            if (it.count != null) row.appendChild(el('span', 'mg-item-count', it.count + '명'));
            body.appendChild(row);
          });
        } else if (sec.id === 'dining-note') {
          if (!sec.items || !sec.items.length) body.appendChild(el('p', 'muted', sec.empty || '승인 라벨 없음')).setAttribute('data-mg-empty', 'dining-note');
          else sec.items.forEach(function (it) { body.appendChild(el('div', 'mg-item', it.label)).setAttribute('data-mg-dining-item', 'true'); });
        } else if (sec.id === 'reservation-notes') {
          if (!sec.items || !sec.items.length) body.appendChild(el('p', 'muted', sec.empty || '참고사항 없음')).setAttribute('data-mg-empty', 'reservation-notes');
          else sec.items.forEach(function (it) { body.appendChild(el('p', 'mg-res-item', it.label)); });
        }
        node.wrap.appendChild(body);
        root.appendChild(node.wrap);
      });

      // 하단 고정 [요약 미리보기]
      var bar = el('div', 'mg-bottom-bar');
      var pv = el('button', 'primary', '요약 미리보기');
      pv.type = 'button';
      pv.setAttribute('data-mg-action', 'preview');
      pv.onclick = function () { openPreview(''); };
      bar.appendChild(pv);
      root.appendChild(bar);
    }

    /* ------------------------------------------------ 미리보기 모달 */
    function openPreview(message, sessionGuide) {
      var g = sessionGuide || state.guide;
      if (!g) return;
      var view = g.view;
      closeDialog();
      // 새 미리보기 세션 — 이전 서명에 대한 확인을 재사용하지 않는다.
      state.previewSession = { id: Date.now() + ':' + Math.random(), signature: view.preview.signature, dto: g.share, text: g.shareText };
      var d = doc.createElement('dialog');
      d.className = 'mg-preview-dialog';
      d.setAttribute('data-mg-preview', 'true');
      var h2 = el('h2', '', '요약 미리보기');
      d.appendChild(h2);
      var warn = el('div', 'panel warn mg-preview-warn');
      warn.setAttribute('role', 'note');
      var pNeutral = el('p', '', view.preview.warningNeutral); pNeutral.setAttribute('data-mg-notice', 'allergy-neutral'); warn.appendChild(pNeutral);
      var pIrr = el('p', '', view.preview.warningIrrevocable); pIrr.setAttribute('data-mg-notice', 'irrevocable'); warn.appendChild(pIrr);
      var pRes = el('p', '', view.preview.warningResidual); pRes.setAttribute('data-mg-notice', 'residual'); warn.appendChild(pRes);
      if (view.preview.singleCardNotice) {
        var pSingle = el('p', 'mg-single-notice', view.preview.singleCardNotice); pSingle.setAttribute('data-mg-notice', 'single-card'); warn.appendChild(pSingle);
      }
      d.appendChild(warn);
      var pre = el('pre', 'mg-preview-text', view.preview.previewText || g.shareText || '');
      pre.setAttribute('data-mg-preview-text', 'true');
      d.appendChild(pre);
      var msg = el('p', 'mg-msg', message || '');
      msg.setAttribute('role', 'alert');
      msg.setAttribute('data-mg-preview-msg', 'true');
      d.appendChild(msg);
      var row = el('div', 'row');
      var copyBtn = el('button', 'primary', '요약 복사');
      copyBtn.type = 'button';
      copyBtn.setAttribute('data-mg-action', 'copy');
      copyBtn.onclick = function () { doCopy(); };
      var shareBtn = el('button', '', '공유');
      shareBtn.type = 'button';
      shareBtn.setAttribute('data-mg-action', 'share');
      shareBtn.onclick = function () { doShare(); };
      var closeBtn = el('button', '', '닫기');
      closeBtn.type = 'button';
      closeBtn.setAttribute('data-mg-action', 'close-preview');
      closeBtn.onclick = function () { closeDialog(); };
      row.appendChild(copyBtn); row.appendChild(shareBtn); row.appendChild(closeBtn);
      d.appendChild(row);
      (doc.body || container).appendChild(d);
      state.dialog = d;
      try { d.showModal(); } catch (e) { d.setAttribute('open', 'open'); }
      return d;
    }

    function setDialogMsg(text) {
      if (!state.dialog) return;
      var m = state.dialog.querySelector('[data-mg-preview-msg]');
      if (m) m.textContent = text || '';
    }
    function setDialogBusy(busy) {
      if (!state.dialog) return;
      var bs = state.dialog.querySelectorAll('[data-mg-action="copy"],[data-mg-action="share"]');
      for (var i = 0; i < bs.length; i++) bs[i].disabled = !!busy || !state.previewSession;
    }

    /* 기존 미리보기 무효화 — 복사·공유 차단·이전 데이터 폐기 */
    function invalidatePreview(reasonText, freshGuide) {
      state.previewSession = null;
      state.guide = freshGuide || null;
      state.lastAction = reasonText || 'invalidated';
      closeDialog();
      if (freshGuide) {
        // 새 내용으로 새 미리보기 세션을 열고 다시 확인을 요구
        render();
        openPreview(reasonText || '내용이 바뀌어 다시 확인이 필요해요');
      } else {
        render(); // state.guide 가 null 이면 아무 것도 그리지 않는다(이전 데이터 0)
        var root = container.querySelector('.mg-root');
        if (root) {
          var panel = el('div', 'panel warn mg-error');
          panel.setAttribute('role', 'alert');
          panel.setAttribute('data-mg-error', 'preview-invalidated');
          panel.appendChild(el('p', '', reasonText || '미리보기가 무효화되었습니다. 다시 시도해 주세요.'));
          var again = el('button', 'primary', '다시 불러오기');
          again.type = 'button';
          again.setAttribute('data-mg-action', 'retry');
          again.onclick = function () { refresh(); };
          panel.appendChild(again);
          root.insertBefore(panel, root.firstChild);
        }
      }
      toast(reasonText || '내용이 바뀌어 다시 확인이 필요해요', 'error');
    }

    async function revalidateAndRun(mode) {
      if (!state.previewSession) return { ok: false, reason: 'no_preview' };
      var sig0 = state.previewSession.signature;
      var gen = ++state.gen;
      setDialogBusy(true);
      setDialogMsg('최신 정보를 다시 확인하는 중…');
      var cards;
      try {
        cards = await loadCards();
      } catch (e) {
        if (gen !== state.gen) return { ok: false, reason: 'stale' };
        invalidatePreview('정보를 불러오지 못했습니다 — 다시 시도');
        return { ok: false, reason: 'fetch_failed' };
      }
      if (gen !== state.gen || state.destroyed) return { ok: false, reason: 'stale' };
      if (!sessionStillValid()) {
        invalidatePreview('세션이 만료되었거나 권한이 없습니다 — 다시 로그인해 주세요.');
        return { ok: false, reason: 'auth_invalid' };
      }
      var assets = { lexicon: state.lexicon, catalog: state.catalog };
      var fresh = M.buildMenuGuide(cards, assets.lexicon, assets.catalog, optsForGate());
      var check = M.verifyPreview(sig0, fresh.share);
      if (!check.ok) {
        state.guide = fresh;
        invalidatePreview('내용이 바뀌어 다시 확인이 필요해요', fresh);
        return { ok: false, reason: 'changed' };
      }
      setDialogBusy(false);
      setDialogMsg('');
      return { ok: true, fresh: fresh, text: fresh.shareText };
    }

    async function doCopy() {
      state.lastAction = 'copy';
      var r = await revalidateAndRun('copy');
      if (!r.ok) return r;
      try {
        await global.navigator.clipboard.writeText(r.text);
        state.clipboardWrites++;
        toast('요약 복사 완료', 'ok');
        setDialogMsg('요약 복사 완료');
        return { ok: true, copied: true };
      } catch (e) {
        // 클립보드 권한 실패 → 텍스트 선택 fallback
        var pre = state.dialog && state.dialog.querySelector('[data-mg-preview-text]');
        if (pre && global.getSelection) {
          var range = doc.createRange(); range.selectNodeContents(pre);
          var sel = global.getSelection(); sel.removeAllRanges(); sel.addRange(range);
        }
        toast('요약을 선택했습니다. 직접 복사해 주세요.', 'ok');
        setDialogMsg('요약을 선택했습니다. 직접 복사해 주세요.');
        return { ok: true, copied: false, fallback: true };
      }
    }

    async function doShare() {
      state.lastAction = 'share';
      var r = await revalidateAndRun('share');
      if (!r.ok) return r;
      if (global.navigator && typeof global.navigator.share === 'function') {
        try {
          state.shareCalls++;
          await global.navigator.share({ text: r.text });
          return { ok: true, shared: true };
        } catch (e) {
          if (e && e.name === 'AbortError') return { ok: true, aborted: true };
          toast('공유하지 못했습니다. 복사로 다시 시도해 주세요.', 'error');
          return { ok: false, reason: 'share_failed' };
        }
      }
      toast('이 브라우저에서는 공유를 지원하지 않아요. 요약을 복사해 주세요.', 'ok');
      setDialogMsg('이 브라우저에서는 공유를 지원하지 않아요. 요약을 복사해 주세요.');
      return { ok: false, reason: 'share_unsupported' };
    }

    /* ------------------------------------------------ 데이터 갱신 · 무효화 */
    async function refresh() {
      if (state.destroyed) return;
      var gen = ++state.gen;
      state.loading = true; state.error = null; state.previewSession = null; state.guide = null;
      closeDialog();
      render();
      try {
        var assets = await loadAssets(opts);
        if (gen !== state.gen || state.destroyed) return;
        state.lexicon = assets.lexicon; state.catalog = assets.catalog;
        var cards = await loadCards();
        if (gen !== state.gen || state.destroyed) return;
        if (!sessionStillValid()) { state.loading = false; state.error = 'auth'; state.guide = null; render(); return; }
        var guide = M.buildMenuGuide(cards, assets.lexicon, assets.catalog, optsForGate());
        if (gen !== state.gen || state.destroyed) return;
        state.guide = guide; state.loading = false; state.error = null;
        render();
      } catch (e) {
        if (gen !== state.gen || state.destroyed) return;
        state.loading = false; state.error = 'fetch'; state.guide = null;
        render();
      }
    }

    function invalidate() {
      state.gen++;
      state.previewSession = null;
      state.guide = null;
      state.loading = false;
      state.error = null;
      closeDialog();
      container.replaceChildren();
      state.lastAction = 'invalidate';
    }

    var onVis = function () { if (!doc.hidden && !state.destroyed) refresh(); };
    var onPageShow = function () { if (!state.destroyed) refresh(); };
    if (doc && doc.addEventListener) doc.addEventListener('visibilitychange', onVis);
    if (global.addEventListener) global.addEventListener('pageshow', onPageShow);

    function destroy() {
      state.destroyed = true; state.gen++; state.previewSession = null; state.guide = null;
      closeDialog();
      if (doc && doc.removeEventListener) doc.removeEventListener('visibilitychange', onVis);
      if (global.removeEventListener) global.removeEventListener('pageshow', onPageShow);
      container.replaceChildren();
    }

    refresh();

    return {
      refresh: refresh, invalidate: invalidate, destroy: destroy,
      openPreview: openPreview, copy: doCopy, share: doShare,
      invalidatePreview: invalidatePreview, closeDialog: closeDialog,
      getState: function () { return state; },
      getGuide: function () { return state.guide; }
    };
  }

  return { mount: mount, loadAssets: loadAssets, resetAssetCache: resetAssetCache, SCRIPT_BASE: SCRIPT_BASE };
});
