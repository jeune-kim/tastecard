/* ============================================================
   TasteCard v3 — 팔로우 요청 화면 모듈 (v3/ui/request-flow.js)
   ------------------------------------------------------------
   Stage 4A.7 request-flow 를 Stage 4B.3 디자인 토큰·명함 렌더러(CardView)로 옮긴 것.
   mode: 'send' (요청 작성) · 'sent' (보낸 요청) · 'inbox' (받은 요청)
   ============================================================ */
(function (global, factory) {
  var api = factory(global);
  if (typeof module === 'object' && module.exports) module.exports = api;
  else {
    global.TasteCardV3 = global.TasteCardV3 || {};
    global.TasteCardV3.RequestFlow = api;
  }
})(typeof window !== 'undefined' ? window : globalThis, function (global) {
  'use strict';

  var VERSION = '0.3.0-stage4b3';

  function el(tag, text) {
    var n = global.document.createElement(tag);
    if (text != null) n.textContent = text;
    return n;
  }
  function add(p, tag, text) {
    var n = el(tag, text);
    p.appendChild(n);
    return n;
  }
  function name(u) {
    return (u && u.displayName && (u.displayName.ko || u.displayName.en)) || (u && u.handle) || '';
  }
  function card(p, u, opts) {
    return global.TasteCardV3.CardView.render(p, u, opts);
  }
  function button(p, label, fn, variant) {
    var b = add(p, 'button', label);
    b.type = 'button';
    if (variant === 'primary') b.className = 'primary';
    if (variant === 'danger') b.className = 'danger';
    b.onclick = fn;
    return b;
  }
  function toggles(p, initial) {
    initial = initial || {};
    var box = add(p, 'fieldset');
    add(box, 'legend', '선택 공개');
    var inputs = {};
    [['contact', '연락처'], ['allergy', '알레르기']].forEach(function (pair) {
      var l = add(box, 'label', null);
      l.className = 'inline';
      var i = add(l, 'input');
      i.type = 'checkbox';
      i.checked = initial[pair[0]] === true;
      i.setAttribute('aria-label', pair[1] + ' 공개');
      l.appendChild(global.document.createTextNode(' ' + pair[1]));
      inputs[pair[0]] = i;
    });
    return function () { return { contact: inputs.contact.checked, allergy: inputs.allergy.checked }; };
  }

  function mount(root, o) {
    var viewer = o.viewer, dead = false, epoch = 0, cursor = null, status = null;
    var a = o.adapter;
    var clear = function () { root.replaceChildren(); };
    root.classList.add('tc3-network');

    async function refresh() {
      var e = ++epoch;
      clear();
      add(root, 'p', '불러오는 중…');
      var live = function () { return !dead && e === epoch; };
      try {
        if (!viewer || !viewer.isPermanent) { clear(); add(root, 'p', '계정 연결이 필요합니다.'); return; }
        var data = o.mode === 'send'
          ? await a.profile.get()
          : await a.requests.list({ direction: o.mode === 'sent' ? 'out' : 'in', limit: 20, cursor: cursor, status: status });
        if (!live()) return;
        clear();

        var action = async function (b, fn) {
          if (b.disabled || !live()) return;
          b.disabled = true;
          try {
            var result = await fn();
            if (result === false) { b.disabled = false; return; }
            if (live()) { await refresh(); o.host.toast('요청 처리 완료', 'ok'); }
          } catch (x) {
            if (live()) { o.host.toast('처리하지 못했습니다. 다시 확인해 주세요.', 'error'); b.disabled = false; }
          }
        };

        if (o.mode === 'send') {
          add(root, 'h1', name(o.target) + '님에게 팔로우 요청');
          card(root, data);
          add(root, 'p', '기본 취향은 모두 표시됩니다. 선택 정보는 요청 대기 중에만 상대에게 공개됩니다.');
          var get = toggles(root);
          var fields = {};
          [['company', '소속'], ['title', '직함'], ['greeting', '인사말']].forEach(function (pair) {
            var label = add(root, 'label', pair[1]);
            var i = add(label, 'input');
            i.maxLength = 300;
            i.setAttribute('aria-label', pair[1]);
            fields[pair[0]] = i;
          });
          button(root, '팔로우 요청 보내기', function (ev) {
            action(ev.currentTarget, async function () {
              await a.requests.send({
                targetUserId: o.target.userId,
                intro: Object.fromEntries(Object.entries(fields).map(function (kv) { return [kv[0], kv[1].value]; })),
                sourceGatheringId: (o.source && o.source.gatheringId) || null,
                requestDisclosure: get()
              });
              if (live()) { await o.host.navigate('sent', {}); o.host.toast('요청을 보냈습니다.', 'ok'); }
            });
          }, 'primary');
          return;
        }

        add(root, 'h1', o.mode === 'sent' ? '보낸 요청' : '받은 요청');
        if (o.mode === 'sent') {
          add(root, 'p', '종료 이력 90일 보관 · 미승인 후 30일 재요청 제한');
          var sel = add(root, 'select');
          sel.setAttribute('aria-label', '요청 상태');
          [['', '전체'], ['pending', '대기 중'], ['accepted', '승인됨'], ['rejected', '미승인'], ['cancelled', '취소됨'], ['expired', '만료됨']].forEach(function (pair) {
            var opt = add(sel, 'option', pair[1] + (pair[0] && data.counts ? ' (' + data.counts[pair[0]] + ')' : ''));
            opt.value = pair[0];
            opt.selected = (status || '') === pair[0];
          });
          sel.onchange = function () { status = sel.value || null; cursor = null; refresh(); };
        }
        if (!data.items.length) add(root, 'p', '요청이 없습니다.');
        var labels = { pending: '대기 중', accepted: '승인됨', rejected: '미승인', cancelled: '취소됨', expired: '만료됨' };
        for (var idx = 0; idx < data.items.length; idx++) {
          var r = data.items[idx];
          var s = add(root, 'section');
          s.className = 'tc3-panel';
          add(s, 'h2', name(o.mode === 'sent' ? r.target : r.requester));
          add(s, 'p', labels[r.status] || '');
          if (r.status !== 'pending') {
            if (r.status === 'accepted' && o.mode === 'inbox') {
              var followers = await a.followers.list({ limit: 50 });
              if (!live()) return;
              if (followers.items.some(function (x) { return x.userId === r.requester.userId; })) {
                button(s, '승인 후 공개 설정 수정', function () { o.host.navigate('permissions', { target: r.requester }); });
              }
            }
            continue;
          }
          if (o.mode === 'sent') {
            var getDisclosure = toggles(s, r.requestDisclosure || {});
            var feedback = add(s, 'p', '');
            feedback.setAttribute('role', 'status');
            button(s, '공개 변경', async function (ev) {
              var b = ev.currentTarget;
              b.disabled = true;
              feedback.textContent = '저장 중…';
              try {
                await a.requests.setDisclosure(r.id, getDisclosure());
                if (live()) feedback.textContent = '공개 설정 저장 완료';
              } catch (err) {
                if (live()) feedback.textContent = '저장 실패. 다시 시도해 주세요.';
              } finally { b.disabled = false; }
            });
            button(s, '요청 취소', function (ev) { action(ev.currentTarget, function () { return a.requests.cancel(r.id); }); });
          } else {
            card(s, r.requester);
            [['company', '소속'], ['title', '직함'], ['school', '학교'], ['metContext', '만난 곳'], ['intro', '소개'], ['greeting', '인사말']].forEach(function (pair) {
              if (r.intro && r.intro[pair[0]]) add(s, 'p', pair[1] + ': ' + r.intro[pair[0]]);
            });
            add(s, 'p', '승인하면 상대가 내 기본 취향과 최신 업데이트를 볼 수 있습니다. 맞팔로우는 별도 요청입니다.');
            var getPerms = toggles(s);
            button(s, '승인', function (ev) {
              action(ev.currentTarget, async function () {
                if (!await o.host.confirm({ title: '팔로우 승인', text: '선택한 공개 범위로 승인할까요? 승인 후에도 변경할 수 있습니다.' })) return false;
                await a.requests.respond(r.id, 'accept', { permissions: getPerms() });
                if (live()) {
                  o.host.navigate('permissions', { target: r.requester });
                  o.host.toast('승인 완료 · 공개 범위를 수정할 수 있습니다.', 'ok');
                }
              });
            }, 'primary');
            button(s, '차단', function (ev) {
              action(ev.currentTarget, async function () {
                if (await o.host.confirm({ title: '차단', text: '상대와의 연결 및 Archive를 삭제합니다.' }) && live()) await a.blocks.add(r.requester.userId);
              });
            });
            button(s, '거절', function (ev) { action(ev.currentTarget, function () { return a.requests.respond(r.id, 'reject'); }); });
          }
        }
        if (cursor) button(root, '첫 페이지', function () { cursor = null; refresh(); });
        if (data.nextCursor) button(root, '다음 페이지', function () { cursor = data.nextCursor; refresh(); });
      } catch (x) {
        if (live()) { clear(); add(root, 'p', '불러오지 못했습니다.'); button(root, '다시 시도', refresh); }
      }
    }

    refresh();
    return {
      refresh: refresh,
      destroy: function () { dead = true; epoch++; clear(); },
      setViewer: function (v) { viewer = v; epoch++; clear(); add(root, 'p', '계정 변경: 새 어댑터로 다시 연결해 주세요.'); dead = true; }
    };
  }

  return { mount: mount, card: card, toggles: toggles, button: button, name: name, add: add, el: el, VERSION: VERSION };
});
