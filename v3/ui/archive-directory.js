/* ============================================================
   TasteCard v3 — Archive · 차단 목록 (v3/ui/archive-directory.js)
   ------------------------------------------------------------
   · Archive 카드는 보존 시점의 명함 컬러 스냅샷(x.cardColor / x.card.cardColor)으로 그립니다.
     원래 주인이 나중에 개인 명함 컬러를 바꿔도 Archive 색은 변하지 않습니다.
   · 보존 동의 없음(not_consented) · 동의 철회(revoked) 항목은 이름·카드 값이 없습니다.
   ============================================================ */
(function (global, factory) {
  var api = factory(global);
  if (typeof module === 'object' && module.exports) module.exports = api;
  else {
    global.TasteCardV3 = global.TasteCardV3 || {};
    global.TasteCardV3.ArchiveDirectory = api;
  }
})(typeof window !== 'undefined' ? window : globalThis, function (global) {
  'use strict';

  function mount(root, o) {
    var doc = global.document;
    var dead = false, epoch = 0;
    var a = o.adapter;
    root.classList.add('tc3-network');
    var add = function (p, t, s) { var n = doc.createElement(t); if (s != null) n.textContent = s; p.appendChild(n); return n; };

    async function refresh() {
      var e = ++epoch;
      root.replaceChildren();
      var live = function () { return !dead && e === epoch; };
      try {
        var blocked = o.mode === 'blocks';
        var api = blocked ? a.blocks : a.archive;
        add(root, 'h1', blocked ? '차단한 사용자' : 'Archive');
        var cursor = null, items = [];
        do {
          var r = await api.list({ cursor: cursor, limit: 20 });
          items.push.apply(items, r.items);
          cursor = r.nextCursor;
        } while (cursor);
        if (!live()) return;
        if (!items.length) add(root, 'p', '목록이 비어 있습니다.');
        items.forEach(function (x) {
          var p = add(root, 'article', null);
          p.className = 'tc3-panel';
          p.setAttribute('data-archive-user', x.userId);
          if (blocked) {
            add(p, 'h2', (x.displayName && (x.displayName.ko || x.displayName.en)) || x.handle || '알 수 없음');
            if (x.handle) add(p, 'p', '@' + x.handle);
          } else {
            var status = x.cardStatus || (x.card ? 'preserved' : 'not_consented');
            var heading = status === 'preserved'
              ? ((x.displayName && (x.displayName.ko || x.displayName.en)) || x.handle || '보존된 명함')
              : status === 'revoked' ? '동의 철회로 삭제된 명함'
              : status === 'purged' ? '삭제된 보존 명함'
              : '보존되지 않은 명함';
            add(p, 'h2', heading);
            if (status === 'preserved') {
              add(p, 'p', '업데이트 중단 · 마지막 업데이트: ' + (x.lastUpdatedAt || '기록 없음'));
              if (x.card) {
                var card = global.TasteCardV3.CardView.render(p, x);
                card.setAttribute('data-archive-card', 'true');
              }
            } else if (status === 'revoked') {
              add(p, 'p', '동의 철회 · 보존 명함이 삭제되었습니다.');
            } else if (status === 'purged') {
              add(p, 'p', '보존 명함이 삭제되었습니다.');
            } else {
              add(p, 'p', '보존 동의 없음 · 명함 값은 저장되지 않았습니다.');
            }
            add(p, 'p', '개인 메모: ' + (x.note || '—'));
            add(p, 'p', (x.groups || []).map(function (g) { return g.name; }).join(' · '));
          }

          var action = function (label, fn, variant) {
            var b = global.TasteCardV3.RequestFlow.button(p, label, async function (ev) {
              ev.currentTarget.disabled = true;
              try {
                if (await o.host.confirm({ title: label, text: '계속하시겠습니까?', danger: true }) && live()) {
                  await fn();
                  if (live()) { o.host.toast(label + ' 완료', 'ok'); refresh(); }
                }
              } catch (err) {
                if (live()) o.host.toast('처리하지 못했습니다.', 'error');
              } finally { ev.currentTarget.disabled = false; }
            }, variant);
            return b;
          };
          if (blocked) {
            action('차단 해제', function () { return api.unblock(x.userId); }, 'primary');
          } else {
            action('보관 명함 삭제', function () { return api.remove(x.userId, true); });
            action('차단', function () { return a.blocks.add(x.userId); });
          }
        });
      } catch (err) {
        if (live()) add(root, 'p', '목록을 불러오지 못했습니다.');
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
