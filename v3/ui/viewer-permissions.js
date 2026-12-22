/* ============================================================
   TasteCard v3 — 상대별 공개 관리 (v3/ui/viewer-permissions.js)
   Stage 4A.7 ViewerPermissions 를 Stage 4B.3 토큰으로 옮긴 것.
   ============================================================ */
(function (global, factory) {
  var api = factory(global);
  if (typeof module === 'object' && module.exports) module.exports = api;
  else {
    global.TasteCardV3 = global.TasteCardV3 || {};
    global.TasteCardV3.ViewerPermissions = api;
  }
})(typeof window !== 'undefined' ? window : globalThis, function (global) {
  'use strict';

  function mount(root, o) {
    var doc = global.document;
    var dead = false, epoch = 0;
    root.classList.add('tc3-network');

    async function refresh() {
      var e = ++epoch;
      root.replaceChildren();
      var live = function () { return !dead && e === epoch; };
      try {
        if (!o.viewer || !o.viewer.isPermanent) throw new Error('identity_required');
        var p = await o.adapter.permissions.get(o.target.userId);
        if (!live()) return;
        var h = doc.createElement('h1');
        h.textContent = '상대별 공개 관리';
        root.appendChild(h);
        var who = doc.createElement('p');
        who.textContent = (o.target.displayName && (o.target.displayName.ko || o.target.displayName.en) || '상대 사용자') + (o.target.handle ? ' · @' + o.target.handle : '');
        root.appendChild(who);
        var ui = global.TasteCardV3.RequestFlow;
        var get = ui.toggles(root, p);
        var status = doc.createElement('p');
        status.setAttribute('role', 'status');
        root.appendChild(status);
        ui.button(root, '팔로워 목록으로 돌아가기', function () { o.host.navigate('followers'); });
        var act = function (label, fn) {
          return ui.button(root, label, async function (ev) {
            var b = ev.currentTarget;
            if (!live() || b.disabled) return;
            b.disabled = true;
            try {
              await fn();
              if (live()) {
                await refresh();
                o.host.toast(label === '저장' ? '공개 설정 저장 완료' : label + ' 완료', 'ok');
              }
            } catch (err) {
              if (live()) { o.host.toast('처리하지 못했습니다.', 'error'); b.disabled = false; }
            }
          });
        };
        act('저장', function () { return o.adapter.permissions.set(o.target.userId, get()); }).className = 'primary';
        act('선택 공개 모두 철회', function () { return o.adapter.permissions.set(o.target.userId, { contact: false, allergy: false }); });
        act('팔로워 제거', async function () {
          if (await o.host.confirm({ title: '팔로워 제거', text: '명함 접근 권한을 회수합니다.', danger: true }) && live()) {
            await o.adapter.followers.remove(o.target.userId);
            o.host.navigate('followers');
            o.host.toast('팔로워 제거 완료', 'ok');
          }
        });
        act('차단', async function () {
          if (await o.host.confirm({ title: '차단', text: '양방향 팔로우를 제거합니다.', danger: true }) && live()) {
            await o.adapter.blocks.add(o.target.userId);
            o.host.navigate('followers');
            o.host.toast('차단 완료', 'ok');
          }
        });
      } catch (err) {
        if (live()) {
          var msg = doc.createElement('p');
          msg.textContent = '공개 권한을 조회할 수 없습니다.';
          root.replaceChildren(msg);
        }
      }
    }

    refresh();
    return {
      refresh: refresh,
      destroy: function () { dead = true; epoch++; root.replaceChildren(); },
      setViewer: function () { dead = true; epoch++; root.replaceChildren(); }
    };
  }

  return { mount: mount };
});
