/* ============================================================
   TasteCard v3 — 설정 · 내 모임 · 개인 기록 (v3/ui/integration-settings.js)
   ------------------------------------------------------------
   Stage 4B.3: 앱 테마 8종 선택기를 "앱 안 설정 화면(settings)" 안에 배치합니다.
   (앱 안 설정 화면 안에 배치 — 헤더가 아님. 화면 테마는 내 화면 전용 · 상대에게 전달되지 않음)
   화면 테마는 Theme 모듈이 localStorage(tastecard.v3.appTheme.v1)에 사용자별로 저장하고
   html 의 CSS 변수로 즉시 적용합니다. 개인정보 설정은 어댑터(서버)에 저장합니다.
   ============================================================ */
(function (global, factory) {
  var api = factory(global);
  if (typeof module === 'object' && module.exports) module.exports = api;
  else {
    global.TasteCardV3 = global.TasteCardV3 || {};
    global.TasteCardV3.IntegrationSettings = api;
  }
})(typeof window !== 'undefined' ? window : globalThis, function (global) {
  'use strict';

  function mount(root, o) {
    var doc = global.document;
    var epoch = 0, dead = false;
    var a = o.adapter;
    var V = global.TasteCardV3;
    root.classList.add('tc3-network');
    var add = function (p, t, s) { var n = doc.createElement(t); if (s != null) n.textContent = s; p.appendChild(n); return n; };
    var button = function (p, s, f, variant) { return V.RequestFlow.button(p, s, f, variant); };

    async function refresh() {
      var e = ++epoch;
      root.replaceChildren();
      var live = function () { return !dead && e === epoch; };

      try {
        if (o.mode === 'gatherings') {
          var r = await a.gatherings.list({ limit: 20, cursor: o.cursor || null });
          if (!live()) return;
          add(root, 'h1', '내 모임');
          var row = add(root, 'div', null);
          row.className = 'row';
          button(row, '새 모임 생성', function () { o.host.openGatheringCreate(); }, 'primary');
          button(row, '초대 코드로 참여', function () { o.host.openJoinGathering(); });
          r.items.forEach(function (x) {
            var p = add(root, 'article', null);
            p.className = 'tc3-panel';
            p.setAttribute('data-gathering', x.slug);
            add(p, 'h2', x.title);
            var statusText = ({ active: '진행 중', closed: '종료', expired: '만료' })[x.status] || '기타';
            var roleText = x.role === 'host' ? '주최자' : '참여자';
            add(p, 'p', statusText + ' · ' + roleText + ' · ' + x.memberCount + '명');
            add(p, 'p', '날짜: ' + (x.date || '미정'));
            if (x.description) add(p, 'p', x.description);
            if (x.myCardColor) {
              var color = V.Theme.resolveCardColor(x.myCardColor);
              var chip = add(p, 'span', '내 모임 명함 색 · ' + color.value);
              chip.className = 'mini-card';
              chip.setAttribute('data-room-color', color.value);
              chip.style.setProperty('--cb', color.bg);
              chip.style.setProperty('--ci', color.ink);
            }
            if (o.host.openGathering) button(p, '모임 열기', function () { o.host.openGathering(x.slug); });
          });
          if (!r.items.length) add(root, 'p', '모임이 없습니다.');
          if (r.nextCursor) button(root, '다음 페이지', function () { o.cursor = r.nextCursor; refresh(); });
          return;
        }

        if (o.mode === 'records') {
          add(root, 'h1', '비공개 개인 기록');
          if (!a.privateRecords) { add(root, 'p', '서버 계약 협의 중'); return; }
          var rows = await a.privateRecords.list();
          if (!live()) return;
          if (!rows.length) add(root, 'p', '개인 기록이 없습니다.');
          rows.forEach(function (x) {
            var p = add(root, 'article', null);
            p.className = 'tc3-panel';
            add(p, 'p', x.note || '메모 없음');
            (x.groups || []).forEach(function (g) {
              add(p, 'p', g.name);
              button(p, '그룹 해제: ' + g.name, async function () {
                try {
                  await a.privateRecords.removeFromGroup(x.userId, g.id);
                  o.host.toast('그룹 해제 완료', 'ok');
                  refresh();
                } catch (err) { o.host.toast('처리 실패', 'error'); }
              });
            });
            button(p, '기록 삭제', async function () {
              if (await o.host.confirm({ title: '기록 삭제', text: '개인 기록을 삭제합니다.' }) && live()) {
                try {
                  await a.privateRecords.remove(x.userId);
                  o.host.toast('기록 삭제 완료', 'ok');
                  refresh();
                } catch (err) { o.host.toast('처리 실패', 'error'); }
              }
            });
          });
          return;
        }

        // ---- account (Stage 5.3: 로그아웃 정책 — 기본 local · 모든 기기 global 별도 + 확인 절차) ----
        if (o.mode === 'account') {
          add(root, 'h1', '계정 설정');
          var profA = null, acct = null;
          try { profA = await a.profile.get(); } catch (eA) { profA = null; }
          try { if (typeof a.account === 'function') acct = await a.account(); } catch (eB) { acct = null; }
          if (!live()) return;
          var hasAuth = !!(o.host && o.host.auth && typeof o.host.auth.signOut === 'function');
          var accSec = add(root, 'section', null);
          accSec.className = 'tc3-panel';
          accSec.setAttribute('data-section', 'account');
          var accName = profA && profA.card && (profA.card.nameKo || profA.card.nameEn);
          add(accSec, 'p', (accName || '내 계정') + (profA && profA.handle ? ' · @' + profA.handle : '')).className = 'subhead';
          if (acct) add(accSec, 'p', acct.isPermanent ? '정식 계정 (이메일 로그인 연결됨)' : '익명 세션 (정식 계정 연결 전)');
          else if (o.viewer) add(accSec, 'p', o.viewer.isPermanent ? '정식 계정' : '익명 세션');

          var localSec = add(accSec, 'div', null);
          localSec.setAttribute('data-logout-section', 'local');
          add(localSec, 'h2', '이 기기에서 로그아웃');
          add(localSec, 'p', '이 기기의 로그인만 해제합니다. 다른 기기의 로그인은 유지됩니다.').className = 'muted';
          var localStatus = add(localSec, 'p', '');
          localStatus.setAttribute('role', 'status');
          var bLocal = button(localSec, '이 기기에서 로그아웃', async function () {
            if (!hasAuth) return;
            try {
              await o.host.auth.signOut('local');
              localStatus.textContent = '이 기기에서 로그아웃되었습니다.';
              o.host.toast('이 기기에서 로그아웃되었습니다.', 'ok');
            } catch (errL) { localStatus.textContent = '로그아웃하지 못했습니다.'; }
          });
          bLocal.setAttribute('data-action', 'logout-local');
          bLocal.disabled = !hasAuth;

          var globalSec = add(accSec, 'div', null);
          globalSec.setAttribute('data-logout-section', 'global');
          add(globalSec, 'h2', '모든 기기에서 로그아웃');
          add(globalSec, 'p', '이 계정으로 로그인된 모든 기기(폰·태블릿·PC)의 세션을 종료합니다.').className = 'muted';
          var globalStatus = add(globalSec, 'p', '');
          globalStatus.setAttribute('role', 'status');
          var bGlobal = button(globalSec, '모든 기기에서 로그아웃', async function () {
            if (!hasAuth) return;
            var okAll = await o.host.confirm({
              title: '모든 기기에서 로그아웃',
              text: '이 계정으로 로그인된 모든 기기의 세션을 종료합니다. 다른 기기에서도 다시 로그인해야 합니다. 계속할까요?',
              danger: true
            });
            if (!okAll || !live()) return;
            try {
              await o.host.auth.signOut('global');
              globalStatus.textContent = '모든 기기에서 로그아웃되었습니다.';
              o.host.toast('모든 기기에서 로그아웃되었습니다.', 'ok');
            } catch (errG) { globalStatus.textContent = '로그아웃하지 못했습니다.'; }
          }, 'danger');
          bGlobal.setAttribute('data-action', 'logout-global');
          bGlobal.disabled = !hasAuth;
          if (!hasAuth) add(accSec, 'p', '서버 로그인 연결 후 사용할 수 있습니다.').className = 'muted';
          return;
        }

        // ---- settings ----
        var pair = await Promise.all([a.profile.get(), a.archive.consent()]);
        if (!live()) return;
        var p2 = pair[0], c = pair[1];
        var userId = (o.viewer && o.viewer.userId) || p2.userId || 'default';

        add(root, 'h1', '설정');

        // 1) 화면 테마 8종 (앱 안 설정 화면)
        var themeSection = add(root, 'section', null);
        themeSection.className = 'tc3-panel';
        themeSection.setAttribute('data-section', 'app-theme');
        add(themeSection, 'h2', '화면 테마');
        add(themeSection, 'p', '화면 테마는 내 화면에만 적용됩니다. 다른 사람에게는 보이지 않습니다.');
        var currentName = V.Theme.getAppTheme(userId);
        var grid = add(themeSection, 'div', null);
        grid.className = 'theme-grid';
        var themeButtons = {};
        V.Theme.APP_THEMES.forEach(function (t) {
          var b = add(grid, 'button', null);
          b.type = 'button';
          b.className = 'theme-swatch';
          b.setAttribute('data-action', 'app-theme');
          b.setAttribute('data-value', t.name);
          b.setAttribute('aria-label', t.name);
          b.title = t.name;
          b.style.background = t.bg;
          b.style.color = t.ink;
          var dot = add(b, 'span', null);
          dot.className = 'theme-swatch-inner';
          dot.style.background = t.accent;
          var tick = add(b, 'span', '');
          tick.className = 'theme-tick';
          tick.setAttribute('aria-hidden', 'true');
          themeButtons[t.name] = b;
          b.onclick = function () {
            V.Theme.setAppTheme(userId, t.name);
            V.Theme.applyAppTheme(t.name);
            updateThemeUI(t.name);
            o.host.toast('화면 테마: ' + t.name, 'ok');
          };
        });
        var currentLabel = add(themeSection, 'p', '화면 테마: ' + currentName);
        currentLabel.className = 'theme-current';
        currentLabel.setAttribute('data-current-app-theme', currentName);
        currentLabel.setAttribute('aria-live', 'polite');

        function updateThemeUI(name) {
          V.Theme.APP_THEMES.forEach(function (t) {
            var b = themeButtons[t.name];
            var on = t.name === name;
            b.setAttribute('aria-pressed', String(on));
            var tick = b.querySelector('.theme-tick');
            if (tick) tick.textContent = on ? '✓' : '';
            b.classList.toggle('is-active', on);
          });
          currentLabel.textContent = '화면 테마: ' + name;
          currentLabel.setAttribute('data-current-app-theme', name);
        }
        updateThemeUI(currentName);

        // 2) 개인정보 설정
        var privacy = add(root, 'section', null);
        privacy.className = 'tc3-panel';
        privacy.setAttribute('data-section', 'privacy');
        add(privacy, 'h2', '개인정보 설정');
        var toggle = function (label, value) {
          var l = add(privacy, 'label', null);
          l.className = 'inline';
          var i = add(l, 'input');
          i.type = 'checkbox';
          i.checked = value;
          i.setAttribute('aria-label', label);
          l.appendChild(doc.createTextNode(' ' + label));
          return i;
        };
        var search = toggle('이름 검색 허용 (ID 검색은 유지)', p2.searchable == null ? true : p2.searchable);
        var archive = toggle('Archive 보존 허용', c.allowArchive && !c.reconsentRequired);
        add(privacy, 'p', '동의하면 관계 종료 후 이름·취향·관심사·Dining Note 등 기본 명함이 보존됩니다. 연락처·알레르기 전용 필드는 제외됩니다. 자유 입력란에 민감정보를 적지 마세요. 철회하면 다른 사람의 보존 명함 정보가 삭제됩니다.');
        add(privacy, 'p', '동의 문구 버전: ' + c.policyVersion);
        add(privacy, 'p', '연락처와 알레르기는 상대별 공개 권한을 적용합니다.');
        var feedback = add(privacy, 'p', '');
        feedback.setAttribute('role', 'status');
        button(privacy, '개인정보 설정 저장', async function (ev) {
          var b = ev.currentTarget;
          b.disabled = true;
          feedback.textContent = '저장 중…';
          try {
            // 검색 노출 동의는 계정 공통 문구 버전(p2.policy.version), Archive 보존은 Archive 문구 버전(c.policyVersion)을 씁니다(서버가 각각 대조).
            var searchPolicyVersion = (p2.policy && p2.policy.version) || null;
            await a.profile.setSearchable(search.checked, searchPolicyVersion);
            await a.archive.setConsent(archive.checked, c.policyVersion);
            if (live()) feedback.textContent = '개인정보 설정 저장 완료';
          } catch (err) {
            if (live()) feedback.textContent = '일부 설정 저장 실패. 다시 확인해 주세요.';
          } finally { b.disabled = false; }
        }, 'primary');
      } catch (err) {
        if (live()) add(root, 'p', '불러오지 못했습니다.');
      }
    }

    refresh();
    return {
      refresh: refresh,
      destroy: function () { dead = true; epoch++; root.replaceChildren(); }
    };
  }

  return { mount: mount };
});
