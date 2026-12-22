/* ============================================================
   TasteCard v3 — 사람 검색 (v3/ui/discovery-search.js)
   ------------------------------------------------------------
   · 결과 필드는 신원·관계만(취향·연락처 없음 — 서버 계약).
   · 검색 목록에서도 상대별 관계 문구를 Relationship.describe 로 통일:
     follower → '나를 팔로우하는 사람' / '맞팔로우 요청' (Stage 4B.3 UX 2).
   · 이름 검색 허용을 끈 사용자는 이름으로는 안 나오고, ID(핸들)로만 신원·관계가 보입니다.
   ============================================================ */
(function (global, factory) {
  var api = factory(global);
  if (typeof module === 'object' && module.exports) module.exports = api;
  else {
    global.TasteCardV3 = global.TasteCardV3 || {};
    global.TasteCardV3.DiscoverySearch = api;
  }
})(typeof window !== 'undefined' ? window : globalThis, function (global) {
  'use strict';

  function mount(root, o) {
    var doc = global.document;
    var dead = false, epoch = 0;
    root.classList.add('tc3-network');
    var add = function (p, t, s) { var n = doc.createElement(t); if (s != null) n.textContent = s; p.appendChild(n); return n; };

    add(root, 'h1', '사람 검색');
    var form = add(root, 'form');
    var l = add(form, 'label', '이름 또는 ID');
    var i = add(l, 'input');
    i.setAttribute('aria-label', '이름 또는 ID');
    i.setAttribute('placeholder', '이름 또는 @ID');
    i.autocomplete = 'off';
    var b = add(form, 'button', '검색');
    b.type = 'submit';
    b.className = 'primary';
    var results = add(root, 'section');

    async function search(cursor) {
      cursor = cursor || null;
      var e = ++epoch;
      var hint = i.value.trim();
      results.replaceChildren();
      add(results, 'p', '검색 중…');
      try {
        var r = await o.adapter.search.profiles({ query: hint, mode: 'both', cursor: cursor, limit: 20 });
        if (dead || e !== epoch) return;
        results.replaceChildren();
        for (var k = 0; k < r.items.length; k++) {
          var x = r.items[k];
          var p = add(results, 'article');
          p.className = 'tc3-panel';
          p.setAttribute('data-user-id', x.userId);
          add(p, 'h2', x.displayName.ko || x.displayName.en);
          add(p, 'p', '@' + x.handle);
          var rel = x.relationship;
          var d = global.TasteCardV3.Relationship.describe(rel);
          var relLine = add(p, 'p', d.status);
          relLine.className = 'relationship-status';
          var detail = add(p, 'button', '프로필 보기');
          detail.onclick = function (t) { return function () { o.host.navigate('person', { target: t }); }; }(x);
          var actionLabel = d.label || '팔로우 요청';
          var route = d.route || 'send';
          var act = add(p, 'button', actionLabel);
          act.className = 'primary';
          act.onclick = function (t, rt) { return function () { o.host.navigate(rt, { target: t }); }; }(x, route);
          results.appendChild(p);
        }
        if (!r.items.length) add(results, 'p', '검색 결과 없음');
        if (r.nextCursor) {
          var next = add(results, 'button', '다음 페이지');
          next.onclick = function () { search(r.nextCursor); };
        }
      } catch (err) {
        if (!dead && e === epoch) { results.replaceChildren(); add(results, 'p', '검색 실패. 다시 시도해 주세요.'); }
      }
    }

    form.onsubmit = function (ev) { ev.preventDefault(); search(); };
    i.oninput = function () { epoch++; results.replaceChildren(); };
    return {
      refresh: search,
      destroy: function () { dead = true; epoch++; root.replaceChildren(); },
      setViewer: function () { dead = true; epoch++; root.replaceChildren(); }
    };
  }

  return { mount: mount };
});
