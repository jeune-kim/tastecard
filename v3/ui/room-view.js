/* ============================================================
   TasteCard v3 — 모임방 · 모임 만들기/참여 (v3/ui/room-view.js)
   ------------------------------------------------------------
   · room: 초대 코드(읽기 전용)·복사, 참석자 명함 | 모임 취향 탭,
     내 모임용 명함 — 참석자 각자의 모임 명함 기록(g.cards[userId])의 색.
     호스트·참석자 모두 '자기' 모임 명함 색만 바꿀 수 있고(9종 + 자유 HEX),
     다른 참석자(호스트 포함)의 색은 바꿀 수 없습니다. 참석자/차단 표시, 공개 명함.
   · 모임 취향: 공개 카드(차단 상대 제외)만으로 집계. 알레르기 패널은 의미 색상 고정
     (경고 왼쪽 테두리 #B64A35 · 알레르기 배지 #8C2B1D), '공개 예시 정보 기준' 표기.
   · roomForm: create(제목 ≤80 · 날짜 YYYY-MM-DD 또는 날짜 미정 · 설명 ≤300) / join(초대 코드).
   ============================================================ */
(function (global, factory) {
  var api = factory(global);
  if (typeof module === 'object' && module.exports) module.exports = api;
  else {
    global.TasteCardV3 = global.TasteCardV3 || {};
    global.TasteCardV3.RoomView = api;
  }
})(typeof window !== 'undefined' ? window : globalThis, function (global) {
  'use strict';

  function mountRoom(root, o) {
    var doc = global.document;
    var V = global.TasteCardV3;
    var a = o.adapter, h = o.host;
    var dead = false, epoch = 0, tab = 'attendees', tasteView = 'stats', activeGuide = null;
    var slug = (o.target && o.target.slug) || o.slug;
    root.classList.add('tc3-network');
    var add = function (p, t, s) { var n = doc.createElement(t); if (s != null) n.textContent = s; p.appendChild(n); return n; };
    var btn = function (p, s, f, variant) { return V.RequestFlow.button(p, s, f, variant); };

    function countMap(list) {
      var m = new Map();
      list.forEach(function (v) { if (v) m.set(v, (m.get(v) || 0) + 1); });
      return Array.from(m.entries()).sort(function (x, y) { return y[1] - x[1] || String(x[0]).localeCompare(String(y[0])); });
    }

    async function refresh() {
      var e = ++epoch;
      if (activeGuide) { try { activeGuide.destroy(); } catch (err0) { /* ignore */ } activeGuide = null; }
      root.replaceChildren();
      var live = function () { return !dead && e === epoch; };
      try {
        var loaded = await Promise.all([
          a.gatherings.list({ limit: 50 }),
          a.demoRoom.cards(slug),
          a.demoRoom.roster(slug)
        ]);
        if (!live()) return;
        var room = loaded[0].items.find(function (x) { return x.slug === slug; });
        if (!room) { add(root, 'p', '찾을 수 없어요.'); return; }
        var cards = loaded[1], roster = loaded[2];
        var viewerId = o.viewer && o.viewer.userId;

        // ---- 머리 ----
        add(root, 'h1', room.title);
        add(root, 'p', room.memberCount + '명 참여');
        // Stage 5.4.2 — 날짜·설명 DTO: 날짜 미정(dateTbd/date 없음)과 지정 날짜를 구분해 표시합니다.
        var dateText = (room.dateTbd || !room.date) ? '미정' : String(room.date);
        var dateLine = add(root, 'p', '날짜: ' + dateText);
        dateLine.setAttribute('data-room-date', (room.dateTbd || !room.date) ? 'tbd' : String(room.date));
        if (room.description) {
          var descLine = add(root, 'p', room.description);
          descLine.setAttribute('data-room-description', 'true');
        }
        // 호스트만 모임 날짜·설명 수정(서버 RPC 가 호스트 여부를 강제)
        var canEdit = room.role === 'host' && room.status !== 'closed';
        var editWrap = null;
        function openEditForm() {
          if (editWrap) { editWrap.remove(); editWrap = null; return; }
          editWrap = add(root, 'form', null);
          editWrap.className = 'tc3-panel';
          editWrap.noValidate = true;
          editWrap.setAttribute('data-gathering-form', 'edit');
          var eh = add(editWrap, 'h2', '모임 정보 수정');
          var dl = add(editWrap, 'label', '모임 날짜');
          var dateInput = add(dl, 'input', null);
          dateInput.type = 'date';
          dateInput.setAttribute('aria-label', '모임 날짜');
          dateInput.value = room.date || '';
          var ul = add(editWrap, 'label', null);
          ul.className = 'inline';
          var tbdInput = add(ul, 'input', null);
          tbdInput.type = 'checkbox';
          tbdInput.setAttribute('aria-label', '날짜 미정');
          tbdInput.checked = !!(room.dateTbd || !room.date);
          ul.appendChild(doc.createTextNode(' 날짜 미정'));
          dateInput.disabled = tbdInput.checked;
          if (tbdInput.checked) dateInput.value = '';
          tbdInput.onchange = function () {
            dateInput.disabled = tbdInput.checked;
            if (tbdInput.checked) dateInput.value = '';
          };
          var ds = add(editWrap, 'label', '간단한 설명 (선택)');
          var descInput = add(ds, 'textarea', null);
          descInput.maxLength = 300;
          descInput.setAttribute('aria-label', '간단한 설명 (선택)');
          descInput.value = room.description || '';
          var emsg = add(editWrap, 'p', '');
          emsg.setAttribute('role', 'alert');
          var save = add(editWrap, 'button', '모임 정보 저장');
          save.type = 'submit';
          save.className = 'primary';
          var cancel = add(editWrap, 'button', '취소');
          cancel.type = 'button';
          cancel.onclick = function () { if (editWrap) { editWrap.remove(); editWrap = null; } };
          editWrap.onsubmit = async function (ev) {
            ev.preventDefault();
            var tbd = tbdInput.checked;
            var dv = tbd ? null : String(dateInput.value || '').trim();
            if (!tbd && !/^\d{4}-\d{2}-\d{2}$/.test(dv)) { emsg.textContent = '날짜를 선택하거나 날짜 미정을 체크해 주세요.'; return; }
            save.disabled = true;
            emsg.textContent = '저장 중…';
            try {
              await a.demoRoom.update(slug, { date: dv, dateTbd: tbd, description: String(descInput.value || '') });
              if (live()) { await refresh(); h.toast('모임 정보를 저장했습니다.', 'ok'); }
            } catch (err) {
              emsg.textContent = (err && err.code === 'not_host') ? '방장만 모임 정보를 수정할 수 있습니다.' : '처리하지 못했습니다.';
              save.disabled = false;
            }
          };
        }
        if (canEdit) {
          var editBtn = btn(root, '모임 정보 수정', function () { openEditForm(); });
          editBtn.setAttribute('data-action', 'edit-gathering');
        }
        // Stage 5.3 — 실제 서버 모드에서는 방장에게만 초대 코드(모임 코드 + 초대 토큰)가 내려옵니다.
        //   목업에서는 inviteCode 가 없으므로 기존처럼 slug 를 그대로 씀니다.
        var inviteCode = room.inviteCode || room.slug;
        add(root, 'p', '초대 코드: ' + inviteCode);
        var code = add(root, 'input', null);
        code.value = inviteCode;
        code.readOnly = true;
        code.setAttribute('aria-label', '초대 코드');
        btn(root, '초대 코드 복사', async function () {
          try {
            await global.navigator.clipboard.writeText(inviteCode);
            h.toast('초대 코드 복사 완료', 'ok');
          } catch (err) {
            code.select();
            h.toast('코드를 선택했습니다. 직접 복사해 주세요.', 'ok');
          }
        });
        btn(root, '내 모임으로 돌아가기', function () { h.navigate('gatherings'); });

        // ---- 탭 ----
        var tabs = add(root, 'div', null);
        tabs.className = 'tabs';
        [['attendees', '참석자 명함'], ['taste', '모임 취향']].forEach(function (pair) {
          var b = btn(tabs, pair[1], function () { tab = pair[0]; refresh(); });
          b.setAttribute('aria-pressed', String(tab === pair[0]));
          b.setAttribute('data-room-tab', pair[0]);
        });

        if (tab === 'attendees') {
          // 내 모임용 명함 — 이 모임에서의 '내' 모임 명함 색(참석자별 기록)
          add(root, 'div', '내 모임용 명함').className = 'subhead';
          var own = cards.find(function (c) { return c.userId === viewerId; });
          if (own) {
            var ownColor = V.CardView.colorOf(own);
            var ownCard = V.CardView.render(root, own);
            ownCard.setAttribute('data-room-card', 'true');
            ownCard.setAttribute('data-room-color', ownColor.value);
            add(root, 'p', '모임을 만들거나 참여할 때 그 시점의 내 명함 색을 상속합니다. 이후에는 이 모임의 색으로 따로 저장됩니다.').className = 'muted';
            add(root, 'p', '모임 명함 색은 각자 자신의 모임 명함에서만 바꿀 수 있습니다.').className = 'muted';
            renderMyColorEditor(root, {
              card: own,
              onSet: async function (norm) {
                // R-02: expectedVersion 은 항상 숫자여야 합니다.
                if (typeof own.cardColorVersion !== 'number') { h.toast('명함 정보를 다시 불러와 주세요.', 'error'); return; }
                await a.demoRoom.setMyCardColor(slug, norm, { expectedVersion: own.cardColorVersion });
                if (o.host && o.host.flags && o.host.flags.cardColorSource === 'mock-local-cache') {
                  V.Theme.setCachedRoomCardColor(viewerId, room.id || slug, norm);
                }
                if (live()) { await refresh(); h.toast('내 모임 명함 색을 ' + norm + '로 저장했습니다.', 'ok'); }
              },
              onVersionConflict: async function () {
                if (live()) { await refresh(); h.toast('다른 곳에서 먼저 바뀌었습니다. 새 정보로 다시 불러왔습니다.', 'error'); }
              },
              onError: function () { h.toast('처리하지 못했습니다.', 'error'); }
            });
          } else {
            add(root, 'p', '내 모임 카드가 없습니다.');
          }

          add(root, 'h2', '참석자');
          roster.forEach(function (person) {
            var el = add(root, 'p', person.displayName + (person.access === 'blocked_by_me' ? ' · 내가 차단한 사용자' : person.access === 'unavailable' ? ' · 명함 열람 불가' : ''));
            el.className = 'room-attendee';
            el.setAttribute('data-access', person.access);
          });

          add(root, 'h2', '공개 명함');
          cards.forEach(function (c) {
            var panel = V.CardView.render(root, c);
            panel.setAttribute('data-user-id', c.userId);
            panel.setAttribute('data-room-card', c.userId === viewerId ? 'true' : 'false');
            if (c.userId !== viewerId) {
              btn(panel, '명함 보기', function () { h.navigate('roomPerson', { slug: slug, userId: c.userId }); });
              panel.style.cursor = 'pointer';
              panel.onclick = function (ev) {
                if (!ev.target.closest('button')) h.navigate('roomPerson', { slug: slug, userId: c.userId });
              };
            }
          });
          if (!cards.length) add(root, 'p', '아직 공개된 카드가 없어요.');
          return;
        }

        // ---- 모임 취향 탭 ----
        var taste = add(root, 'section', null);
        taste.setAttribute('data-section', 'taste');
        // v2.1 — 최상위 탭 추가 없이 '모임 취향' 내부 세그먼트 전환 (기본: 취향 통계 = 회귀 0)
        var seg = add(taste, 'div', null);
        seg.className = 'tabs';
        seg.setAttribute('data-taste-switch', 'true');
        [['stats', '취향 통계'], ['menu-guide', 'Menu Guide']].forEach(function (pair) {
          var sb = btn(seg, pair[1], function () { tasteView = pair[0]; refresh(); });
          sb.setAttribute('aria-pressed', String(tasteView === pair[0]));
          sb.setAttribute('data-taste-view', pair[0]);
        });
        if (tasteView === 'menu-guide') {
          var mgHost = add(taste, 'div', null);
          mgHost.setAttribute('data-menu-guide-host', 'true');
          if (V.MenuGuideView && typeof V.MenuGuideView.mount === 'function') {
            // R3-I01 후속(2026-12-27): 검수용 메모리 어댑터(목업)일 때만 demoMode 를 명시한다 — 실서버 어댑터는 strict 실인증 모드.
            // SEC-I03(2026-12-27): 인증·보안 정책과 색상 캐시 정책을 분리한다. 데모 판정은 엄격한 불리언 어댑터 표시
            //   (isMock === true)만 사용한다 — 문자열 플래그 cardColorSource('mock-local-cache' 등)는 여기서 읽지 않는다.
            //   (cardColorSource 는 명함 색 localStorage 캐시 정책 전용이며 아래 색상 캐시 분기에서만 쓰인다.)
            var mgDemoMode = !!(a && a.isMock === true);
            activeGuide = V.MenuGuideView.mount(mgHost, { adapter: a, host: h, viewer: o.viewer, slug: slug, room: room, demoMode: mgDemoMode });
          } else {
            add(mgHost, 'p', '메뉴 가이드를 불러오지 못했습니다.', 'muted');
          }
          return;
        }
        var total = cards.length;

        function barPanel(title, items, note, warn) {
          var p = add(taste, 'div', null);
          p.className = 'panel' + (warn ? ' warn' : '');
          add(p, 'h3', title);
          items.forEach(function (it) {
            var line = add(p, 'div', it.label + (it.count != null ? ' ' + it.count + '명' : ''));
            if (it.count != null) {
              var bar = add(p, 'div', null);
              bar.className = 'bar';
              var fill = add(bar, 'i', null);
              fill.style.width = (total ? Math.round(it.count / total * 100) : 0) + '%';
            }
          });
          if (!items.length) add(p, 'p', '—').className = 'muted';
          if (note) add(p, 'div', note).className = 'muted';
          return p;
        }

        // 알레르기
        var disclosed = new Map(), noneCount = 0, hiddenCount = 0;
        cards.forEach(function (c) {
          var av = V.CardView.allergyView(c);
          if (!av) { hiddenCount++; return; }
          if (av.kind === 'disclosed') av.items.forEach(function (x) { disclosed.set(x, (disclosed.get(x) || 0) + 1); });
          else if (av.kind === 'none') noneCount++;
          else hiddenCount++;
        });

        var allergyPanel = add(taste, 'div', null);
        allergyPanel.className = 'panel warn';
        add(allergyPanel, 'h3', '알레르기');
        Array.from(disclosed.entries()).sort(function (x, y) { return y[1] - x[1]; }).forEach(function (kv) {
          var line = add(allergyPanel, 'div', null);
          var badge = add(line, 'span', kv[0]);
          badge.className = 'badge-allergy';
          line.appendChild(doc.createTextNode(' ' + kv[1] + '명'));
          var bar = add(allergyPanel, 'div', null);
          bar.className = 'bar';
          var fill = add(bar, 'i', null);
          fill.style.width = (total ? Math.round(kv[1] / total * 100) : 0) + '%';
        });
        if (!disclosed.size) add(allergyPanel, 'p', '공개된 알레르기 항목 없음').className = 'muted';
        if (noneCount) add(allergyPanel, 'div', '없음 (본인 확인) ' + noneCount + '명').className = 'muted';
        add(allergyPanel, 'div', '미공개 ' + hiddenCount + '명 · 안전 여부는 별도 확인').className = 'muted';

        barPanel('피해야 할 음식', countMap([].concat.apply([], cards.map(function (c) { return (c.card && c.card.avoids) || []; }))).map(function (kv) { return { label: kv[0], count: kv[1] }; }), '한 명이라도 피하면 표시', false);
        barPanel('선호 음식', countMap([].concat.apply([], cards.map(function (c) { return (c.card && c.card.likes) || []; }))).map(function (kv) { return { label: kv[0], count: kv[1] }; }), '', false);
        barPanel('선호 음료', countMap([].concat.apply([], cards.map(function (c) {
          var card = c.card || {};
          return card.noAlcohol ? ['술을 마시지 않음'] : (card.drinkPrefs || []);
        }))).map(function (kv) { return { label: kv[0], count: kv[1] }; }), '', false);
        barPanel('Dining Note', countMap([].concat.apply([], cards.map(function (c) { return (c.card && c.card.notes) || []; }))).map(function (kv) { return { label: kv[0], count: null }; }), '', false);

        add(taste, 'p', '공개 카드 ' + total + '명 기준 · 가상 예시 정보').className = 'muted';
      } catch (err) {
        if (live()) add(root, 'p', '찾을 수 없어요.');
      }
    }

    refresh();
    return {
      refresh: refresh,
      destroy: function () {
        dead = true; epoch++;
        if (activeGuide) { try { activeGuide.destroy(); } catch (err1) { /* ignore */ } activeGuide = null; }
        root.replaceChildren();
      }
    };
  }

  /**
   * 내 모임 명함 색 편집기(공용) — 프리셋 9종 + 자유 HEX(#RRGGBB) + Custom 라벨 + 프리셋 ✓ 해제.
   * opts: { card, onSet(norm), onVersionConflict(err), onError(err) }
   */
  function renderMyColorEditor(parent, opts) {
    opts = opts || {};
    var doc = global.document;
    var V = global.TasteCardV3;
    var add = function (p, t, s) { var n = doc.createElement(t); if (s != null) n.textContent = s; p.appendChild(n); return n; };
    var current = V.CardView.colorOf(opts.card || {});
    var label = add(parent, 'p', current.custom ? ('내 모임 명함 색: Custom (' + current.value + ')') : ('내 모임 명함 색: ' + current.value));
    label.className = 'color-current';
    label.setAttribute('data-current-room-color', current.value);
    label.setAttribute('aria-live', 'polite');

    var errText = add(parent, 'p', '');
    errText.className = 'error-text';
    errText.setAttribute('role', 'alert');
    errText.id = 'roomCustomHexError';
    function showError(msg) { errText.textContent = msg || ''; }

    function apply(value) {
      if (!V.Theme.isValidCardColor(value)) {
        showError('올바른 6자리 HEX 색상(#RRGGBB)을 입력해 주세요.');
        return;
      }
      showError('');
      var norm = V.Theme.normalizeCardColor(value);
      Promise.resolve().then(function () { return opts.onSet && opts.onSet(norm); }).catch(function (err) {
        if (err && err.code === 'version_conflict') { if (opts.onVersionConflict) opts.onVersionConflict(err); }
        else if (opts.onError) opts.onError(err);
      });
    }

    var sw = add(parent, 'div', null);
    sw.className = 'swatches';
    sw.setAttribute('role', 'group');
    sw.setAttribute('aria-label', '내 모임 명함 색');
    V.Theme.CARD_COLORS.forEach(function (t) {
      var b = add(sw, 'button', t.name === current.value ? '✓' : '');
      b.type = 'button';
      b.className = 'swatch' + (t.name === current.value ? ' is-active' : '');
      b.setAttribute('data-action', 'my-room-color');
      b.setAttribute('data-value', t.name);
      b.setAttribute('aria-label', '내 모임 ' + t.name);
      b.setAttribute('aria-pressed', String(t.name === current.value));
      b.style.background = t.bg;
      b.style.color = t.ink;
      b.onclick = function () { apply(t.name); };
    });

    var customRow = add(parent, 'div', null);
    customRow.className = 'hex-row';
    var pickerLabel = add(customRow, 'label', '직접 고르기');
    pickerLabel.className = 'inline';
    var picker = add(pickerLabel, 'input', null);
    picker.type = 'color';
    picker.id = 'roomCustomColor';
    picker.setAttribute('aria-label', '내 모임 명함 자유 색상');
    picker.value = (current.bg || '#FFFDF8').toLowerCase();
    picker.onchange = function () { apply(picker.value); };

    var hexInput = add(customRow, 'input', null);
    hexInput.type = 'text';
    hexInput.id = 'roomCustomHex';
    hexInput.setAttribute('aria-label', '모임 명함 HEX 코드');
    hexInput.setAttribute('placeholder', '#RRGGBB');
    var applyBtn = V.RequestFlow.button(customRow, 'HEX 적용', function () {
      apply(String(hexInput.value || '').trim());
    });
    applyBtn.id = 'roomCustomHexApply';

    return { label: label, showError: showError };
  }

  function mountForm(root, o) {
    var doc = global.document;
    var V = global.TasteCardV3;
    var a = o.adapter, h = o.host;
    var kind = o.kind || 'create';
    root.classList.add('tc3-network');
    root.replaceChildren();
    var form = doc.createElement('form');
    form.className = 'tc3-panel';
    form.noValidate = true;
    form.setAttribute('data-room-form', kind);
    var heading = doc.createElement('h1');
    heading.textContent = kind === 'create' ? '새 모임 생성' : '초대 코드로 참여';
    form.appendChild(heading);
    var label = doc.createElement('label');
    label.textContent = kind === 'create' ? '모임 이름' : '모임 코드';
    var input = doc.createElement('input');
    input.required = true;
    input.maxLength = 80;
    input.setAttribute('aria-label', kind === 'create' ? '모임 이름' : '모임 코드');
    label.appendChild(input);
    form.appendChild(label);
    var date, unknown, description;
    if (kind === 'create') {
      var dl = doc.createElement('label');
      dl.textContent = '모임 날짜';
      date = doc.createElement('input');
      date.type = 'date';
      date.required = true;
      date.setAttribute('aria-label', '모임 날짜');
      dl.appendChild(date);
      form.appendChild(dl);
      var ul = doc.createElement('label');
      ul.className = 'inline';
      unknown = doc.createElement('input');
      unknown.type = 'checkbox';
      unknown.setAttribute('aria-label', '날짜 미정');
      ul.appendChild(unknown);
      ul.appendChild(doc.createTextNode(' 날짜 미정'));
      form.appendChild(ul);
      unknown.onchange = function () {
        date.disabled = unknown.checked;
        date.required = !unknown.checked;
        if (unknown.checked) date.value = '';
      };
      var ds = doc.createElement('label');
      ds.textContent = '간단한 설명 (선택)';
      description = doc.createElement('textarea');
      description.maxLength = 300;
      description.setAttribute('aria-label', '간단한 설명 (선택)');
      ds.appendChild(description);
      form.appendChild(ds);
    } else {
      var hint = doc.createElement('p');
      hint.textContent = (h && h.flags && h.flags.cardColorSource === 'server')
        ? '모임 상세 화면의 초대 코드를 붙여넣어 주세요.'
        : '가상 테스트 코드: demo-room-1 (또는 모임 상세의 초대 코드)';
      hint.className = 'muted';
      form.appendChild(hint);
    }
    var msg = doc.createElement('p');
    msg.setAttribute('role', 'alert');
    form.appendChild(msg);
    var submit = doc.createElement('button');
    submit.type = 'submit';
    submit.className = 'primary';
    submit.textContent = kind === 'create' ? '모임 생성' : '참여하기';
    form.appendChild(submit);
    var cancel = doc.createElement('button');
    cancel.type = 'button';
    cancel.textContent = '취소';
    cancel.onclick = function () { h.navigate('gatherings'); };
    form.appendChild(cancel);
    root.appendChild(form);
    input.focus();
    form.onsubmit = async function (ev) {
      ev.preventDefault();
      var value = input.value.trim();
      if (!value) { msg.textContent = '내용을 입력해 주세요.'; return; }
      submit.disabled = true;
      msg.textContent = '처리 중…';
      try {
        var api = a.demoRoom;
        var r = await (kind === 'create'
          ? api.create({ title: value, date: unknown.checked ? null : date.value, description: description.value })
          : api.join(value));
        await h.navigate('room', { slug: r.slug });
        h.toast(kind === 'create' ? '모임이 생성되었습니다.' : '모임에 참여했습니다.', 'ok');
      } catch (err) {
        msg.textContent = kind === 'create' ? '생성 실패. 다시 시도해 주세요.' : '모임 코드를 확인해 주세요.';
        submit.disabled = false;
      }
    };
    return { refresh: function () {}, destroy: function () { root.replaceChildren(); } };
  }

  return { mountRoom: mountRoom, mountForm: mountForm, renderMyColorEditor: renderMyColorEditor };
});
