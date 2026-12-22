/* ============================================================
   TasteCard v3 — 내 카드 · 명함 컬러 · 공유 미리보기 · 상대 명함
   (v3/ui/navigation-shell.js)
   ------------------------------------------------------------
   mode: 'card' | 'theme' | 'share' | 'view'
   · 명함 컬러 화면: 9개 프리셋 + 자유 HEX(#RRGGBB, 클라이언트 검증 ^#[0-9A-Fa-f]{6}$).
     자유 색을 고르면 라벨이 "Custom (#RRGGBB)"(대문자)로 바뀌고 프리셋 ✓ 가 해제됩니다.
   · 공유 미리보기: 알레르기·연락처 제외. PNG 저장은 캔버스에 실제 명함 색으로 그리고 민감 정보를 뺍니다.
   · 상대 명함 상세(view): 상대 저장 색 카드 + 관계 바 + 개인 메모/그룹 + 더보기(팔로우 종료·차단).
     팔로우 종료 뒤 Archive 로 이동해도 토스트가 유지됩니다(Stage 4B.3 UX 1).
   ============================================================ */
(function (global, factory) {
  var api = factory(global);
  if (typeof module === 'object' && module.exports) module.exports = api;
  else {
    global.TasteCardV3 = global.TasteCardV3 || {};
    global.TasteCardV3.NavigationShell = api;
  }
})(typeof window !== 'undefined' ? window : globalThis, function (global) {
  'use strict';

  function mount(root, o) {
    var doc = global.document;
    var V = global.TasteCardV3;
    var dead = false, epoch = 0;
    var a = o.adapter, h = o.host;
    var add = function (p, t, s) { var n = doc.createElement(t); if (s != null) n.textContent = s; p.appendChild(n); return n; };
    var btn = function (p, s, f, variant) { return V.RequestFlow.button(p, s, f, variant); };
    root.classList.add('tc3-network');

    async function refresh() {
      var e = ++epoch;
      root.replaceChildren();
      var live = function () { return !dead && e === epoch; };

      try {
        if (o.mode === 'card') {
          var p = await a.profile.get();
          if (!live()) return;
          add(root, 'div', 'MY CARD').className = 'subhead';
          V.CardView.render(root, p);
          var row = add(root, 'div', null);
          row.className = 'row';
          btn(row, '명함 컬러', function () { h.navigate('theme'); }, 'primary');
          btn(row, '공유 미리보기', function () { h.navigate('share'); });
          btn(row, '명함 수정', function () { h.editCard && h.editCard(); });
          btn(row, '개인정보 설정', function () { h.navigate('settings'); });
          btn(row, '계정 설정', function () { h.accountSettings && h.accountSettings(); });
          return;
        }

        if (o.mode === 'theme') {
          var prof = await a.profile.get();
          if (!live()) return;
          var userId = (o.viewer && o.viewer.userId) || prof.userId;
          var current = V.CardView.colorOf(prof);
          add(root, 'h1', '내 명함의 색');
          V.CardView.render(root, prof);

          var sw = add(root, 'div', null);
          sw.className = 'swatches';
          sw.setAttribute('role', 'group');
          sw.setAttribute('aria-label', '명함 컬러');
          V.Theme.CARD_COLORS.forEach(function (t) {
            var b = add(sw, 'button', t.name === current.value ? '✓' : '');
            b.type = 'button';
            b.className = 'swatch' + (t.name === current.value ? ' is-active' : '');
            b.setAttribute('data-action', 'card-color');
            b.setAttribute('data-value', t.name);
            b.setAttribute('aria-label', t.name);
            b.title = t.name;
            b.setAttribute('aria-pressed', String(t.name === current.value));
            b.style.background = t.bg;
            b.style.color = t.ink;
            b.onclick = function () { setColor(t.name); };
          });

          var label = add(root, 'p', current.custom ? ('Custom (' + current.value + ')') : current.name);
          label.className = 'color-current';
          label.setAttribute('data-current-card-color', current.value);
          label.setAttribute('aria-live', 'polite');

          var customRow = add(root, 'div', null);
          customRow.className = 'hex-row';
          var pickerLabel = add(customRow, 'label', '직접 고르기');
          pickerLabel.className = 'inline';
          var picker = add(pickerLabel, 'input', null);
          picker.type = 'color';
          picker.id = 'customColor';
          picker.setAttribute('aria-label', '직접 색상 선택');
          picker.value = (current.bg || '#FFFDF8').toLowerCase();
          picker.onchange = function () { setColor(picker.value); };

          var hexInput = add(customRow, 'input', null);
          hexInput.type = 'text';
          hexInput.setAttribute('aria-label', 'HEX 코드');
          hexInput.setAttribute('placeholder', '#RRGGBB');
          hexInput.id = 'customHex';
          var applyBtn = btn(customRow, 'HEX 적용', function () {
            var v = String(hexInput.value || '').trim();
            if (!/^#[0-9A-Fa-f]{6}$/.test(v)) { showError('올바른 6자리 HEX 색상(#RRGGBB)을 입력해 주세요.'); return; }
            setColor(v);
          });
          applyBtn.id = 'customHexApply';

          var errText = add(root, 'p', '');
          errText.className = 'error-text';
          errText.setAttribute('role', 'alert');
          errText.id = 'customHexError';
          function showError(msg) { if (live()) errText.textContent = msg || ''; }

          btn(root, '내 카드로', function () { h.navigate('card'); }, 'primary');

          async function setColor(value) {
            if (!V.Theme.isValidCardColor(value)) {
              showError('올바른 6자리 HEX 색상(#RRGGBB)을 입력해 주세요.');
              return;
            }
            var norm = V.Theme.normalizeCardColor(value);
            try {
              if (typeof a.profile.setCardColor === 'function') {
                await a.profile.setCardColor(norm, { expectedVersion: prof.version });
              } else if (typeof a.profile.save === 'function') {
                await a.profile.save(Object.assign({}, prof.card, { cardColor: norm }), { expectedVersion: prof.version || 1 });
              }
              // P1-4: localStorage 캐시는 데모/목업에서만 씁니다(실제 서버에서는 서버 DTO 가 단일 출처).
              if (o.host && o.host.flags && o.host.flags.cardColorSource === 'mock-local-cache') {
                V.Theme.setCachedCardColor(userId, norm);
              }
              if (live()) {
                await refresh();
                h.toast('명함 컬러를 ' + norm + '로 저장했습니다.', 'ok');
              }
            } catch (err) {
              if (err && err.code === 'version_conflict') {
                showError('다른 곳에서 먼저 바뀌었습니다. 새 정보로 다시 불러왔습니다.');
                if (live()) await refresh();
              } else {
                showError('명함 컬러를 저장하지 못했습니다. 다시 시도해 주세요.');
              }
            }
          }
          return;
        }

        if (o.mode === 'share') {
          var sp = await a.profile.get();
          if (!live()) return;
          var sc = V.CardView.colorOf(sp);
          add(root, 'h1', '공유 이미지 미리보기');
          var holder = add(root, 'div', null);
          holder.setAttribute('data-share-preview', 'true');
          holder.setAttribute('data-sensitive-excluded', 'true');
          V.CardView.render(holder, sp, { share: true });
          add(root, 'p', '민감 정보 제외 · 실제 외부 전송 없음').className = 'muted';
          var notice = add(root, 'p', 'Dining Note · Likes · Avoid 같은 자유 입력란에 연락처·알레르기 등 민감한 내용을 직접 적었다면 이미지에 그대로 보일 수 있습니다. 저장 전에 미리보기를 꼭 확인해 주세요.');
          notice.className = 'muted';
          notice.setAttribute('data-share-free-text-notice', 'true');
          var srow = add(root, 'div', null);
          srow.className = 'row';
          btn(srow, 'PNG 저장', function () {
            try {
              V.SharePng.download(sp, sc, 'tastecard.png');
              h.toast('PNG 이미지를 저장했습니다.', 'ok');
            } catch (err) { h.toast('PNG를 만들지 못했습니다.', 'error'); }
          }, 'primary');
          btn(srow, '내 카드로', function () { h.navigate('card'); });
          return;
        }

        if (o.mode === 'view') {
          btn(root, '명함첩으로 돌아가기', function () { h.navigate('following'); });
          var person = await a.people.get(o.target.userId);
          if (!live()) return;
          if (!person.card || person.view !== 'following') { add(root, 'p', '열람할 수 없습니다.'); return; }
          var card = V.CardView.render(root, person);
          V.Relationship.mount(card, person, h, { detail: true });

          // 나만의 기록 — 개인 메모 + 그룹 배정
          var memoData = { note: null, updatedAt: null }, groups = [];
          try {
            var loaded = await Promise.all([a.notes.get(o.target.userId), a.groups.list()]);
            memoData = loaded[0] || memoData;
            groups = loaded[1] || [];
          } catch (err) { /* 기록 조회 불가 시에도 카드는 표시 */ }
          if (!live()) return;
          var rec = add(root, 'section', null);
          rec.className = 'tc3-panel';
          rec.setAttribute('data-section', 'personal-record');
          add(rec, 'h3', '🔒 나만의 기록');
          var ml = add(rec, 'label', '개인 메모');
          var memo = add(ml, 'textarea');
          memo.value = memoData.note || '';
          memo.maxLength = 500;
          memo.setAttribute('aria-label', '개인 메모');
          var checks = [];
          groups.forEach(function (g) {
            var l = add(rec, 'label', null);
            l.className = 'inline';
            var c = add(l, 'input');
            c.type = 'checkbox';
            c.setAttribute('data-group', g.name);
            c.setAttribute('aria-label', g.name + ' 그룹');
            c.checked = !!(g.userIds && g.userIds.indexOf(o.target.userId) >= 0);
            l.appendChild(doc.createTextNode(' ' + g.name));
            checks.push([g.id, c]);
          });
          var memoStatus = add(rec, 'p', '');
          memoStatus.setAttribute('role', 'status');
          btn(rec, '메모 저장', async function (ev) {
            var b = ev.currentTarget;
            b.disabled = true;
            memoStatus.textContent = '저장 중…';
            try {
              await a.saveNoteWithGroups(o.target.userId, memo.value, checks.filter(function (y) { return y[1].checked; }).map(function (y) { return y[0]; }));
              if (live()) { memoStatus.textContent = '개인 메모·그룹 저장 완료'; h.toast('개인 메모·그룹 저장 완료', 'ok'); }
            } catch (err) {
              if (live()) memoStatus.textContent = '저장 실패. 다시 시도해 주세요.';
            } finally { b.disabled = false; }
          }, 'primary');

          var d = add(root, 'details', null);
          add(d, 'summary', '더보기 ···');
          btn(d, '팔로우 종료', async function () {
            if (await h.confirm({ title: '팔로우 종료', text: '동의된 기본 명함은 Archive에 남습니다.' }) && !dead) {
              try {
                await a.following.remove(o.target.userId);
                h.toast('팔로우 종료 완료', 'ok');
                h.navigate('archive');
              } catch (err) { h.toast('처리 실패', 'error'); }
            }
          });
          btn(d, '차단', async function () {
            if (await h.confirm({ title: '차단', text: '양쪽 명함과 Archive를 삭제합니다.' }) && !dead) {
              try {
                await a.blocks.add(o.target.userId);
                h.toast('차단 완료', 'ok');
                h.navigate('following');
              } catch (err) { h.toast('처리 실패', 'error'); }
            }
          });
          return;
        }
      } catch (err) {
        if (!dead && e === epoch) add(root, 'p', '열람할 수 없습니다.');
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
