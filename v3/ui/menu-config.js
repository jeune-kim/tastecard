/* ============================================================
   TasteCard v3 — 메뉴·라우트 표 (v3/ui/menu-config.js)
   ------------------------------------------------------------
   Stage 4A.7 의 18 라우트 · 19 화면을 모두 유지하고,
   Stage 4B.3 디자인 프로토타입의 '명함 컬러(theme)' · '공유 미리보기(share)' 라우트를 더합니다.
   최상위 3탭: 내 카드 / 내 모임 / 명함첩 (QA round 2 PO 확정 — 기존 '네트워크' 라벨만 변경 · 라우트 키·데이터 경로 유지).
   하위 탭: 최상위 '명함첩' 과 중복을 피하기 위해 기존 하위 '명함첩' 라벨을 '저장한 명함' 으로 조정.
   ============================================================ */
(function (global, factory) {
  var api = factory(global);
  if (typeof module === 'object' && module.exports) module.exports = api;
  else {
    global.TasteCardV3 = global.TasteCardV3 || {};
    global.TasteCardV3.MenuConfig = api;
  }
})(typeof window !== 'undefined' ? window : globalThis, function (global) {
  'use strict';

  var top = [['card', '내 카드'], ['gatherings', '내 모임'], ['following', '명함첩']];

  var branches = {
    card: [['card', '내 명함'], ['theme', '명함 컬러'], ['share', '공유 미리보기'], ['settings', '개인정보 설정'], ['account', '계정 설정'], ['blocks', '차단 목록']],
    gatherings: [],
    following: [['following', '저장한 명함'], ['search', '검색'], ['followers', '팔로워'], ['inbox', '요청']]
  };

  /* 4A.7 18 라우트: card settings blocks gatherings room roomForm roomPerson following archive records view search person send followers permissions inbox sent
     + Stage 4B.3: theme share  → 20 라우트
     + Stage 5.3: account(계정 설정 — 로그아웃 정책) → 21 라우트 */
  var routes = {
    card: ['card', 'card'],
    theme: ['card', 'theme'],
    share: ['card', 'share'],
    settings: ['card', 'settings'],
    account: ['card', 'account'],
    blocks: ['card', 'blocks'],
    gatherings: ['gatherings', null],
    room: ['gatherings', null],
    roomForm: ['gatherings', null],
    roomPerson: ['gatherings', null],
    following: ['following', 'following'],
    archive: ['following', 'archive'],
    records: ['following', 'records'],
    view: ['following', 'following'],
    search: ['following', 'search'],
    person: ['following', 'search'],
    send: ['following', 'search'],
    followers: ['following', 'followers'],
    permissions: ['following', 'followers'],
    inbox: ['following', 'inbox'],
    sent: ['following', 'sent']
  };

  var STAGE4A7_ROUTES = ['card', 'settings', 'blocks', 'gatherings', 'room', 'roomForm', 'roomPerson', 'following', 'archive', 'records', 'view', 'search', 'person', 'send', 'followers', 'permissions', 'inbox', 'sent'];

  function config(mode) {
    var r = routes[mode] || routes.following;
    var parent = r[0], selected = r[1];
    var menus = branches[parent].slice();
    if (['following', 'archive', 'records', 'view'].indexOf(mode) >= 0) menus = menus.concat([['archive', 'Archive'], ['records', '개인 기록']]);
    if (['inbox', 'sent'].indexOf(mode) >= 0) menus = menus.concat([['sent', '보낸 요청']]);
    return { parent: parent, selected: selected, menus: menus };
  }

  function render(mode, topEl, sub, navigate) {
    var doc = global.document;
    var c = config(mode);
    topEl.replaceChildren();
    sub.replaceChildren();
    top.forEach(function (pair) {
      var b = doc.createElement('button');
      b.dataset.mode = pair[0];
      b.textContent = pair[1];
      b.setAttribute('aria-pressed', String(pair[0] === c.parent));
      b.onclick = function () { navigate(pair[0]); };
      topEl.appendChild(b);
    });
    c.menus.forEach(function (pair) {
      var b = doc.createElement('button');
      b.dataset.sub = pair[0];
      b.textContent = pair[1];
      b.setAttribute('aria-pressed', String(pair[0] === c.selected));
      b.onclick = function () { navigate(pair[0]); };
      sub.appendChild(b);
    });
  }

  return { config: config, render: render, top: top, branches: branches, routes: routes, STAGE4A7_ROUTES: STAGE4A7_ROUTES };
});
