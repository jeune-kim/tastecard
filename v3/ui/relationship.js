/* ============================================================
   TasteCard v3 — 팔로우 관계 바 (v3/ui/relationship.js)
   ------------------------------------------------------------
   6가지 관계 상태 문구·버튼을 모든 경로(roomPerson / 검색 → 상대 / 상세)에서 같게 씁니다.
   follower(나를 팔로우하는 사람)에는 '맞팔로우 요청' 문구로 통일(Stage 4B.3 UX 2).
   ============================================================ */
(function (global, factory) {
  var api = factory(global);
  if (typeof module === 'object' && module.exports) module.exports = api;
  else {
    global.TasteCardV3 = global.TasteCardV3 || {};
    global.TasteCardV3.Relationship = api;
  }
})(typeof window !== 'undefined' ? window : globalThis, function (global) {
  'use strict';

  var states = {
    none: ['아직 팔로우하지 않은 사람', '팔로우 요청', 'send'],
    follower: ['나를 팔로우하는 사람', '맞팔로우 요청', 'send'],
    pending_out: ['승인 대기 중', '요청 보냄', 'sent'],
    pending_in: ['받은 팔로우 요청', '받은 요청 보기', 'inbox'],
    following: ['내가 팔로우하는 사람', '팔로잉 ✓', 'view'],
    mutual: ['서로 팔로우하는 사람', '서로 팔로잉 ✓', 'view']
  };

  function describe(rel) {
    var s = states[rel];
    return s ? { status: s[0], label: s[1], route: s[2] } : { status: '관계 확인 불가', label: null, route: null };
  }

  function mount(card, person, host, opts) {
    opts = opts || {};
    var doc = global.document;
    var d = describe(person.relationship);
    var box = doc.createElement('section');
    box.className = 'relationship-bar';
    box.setAttribute('aria-label', '팔로우 관계');
    var status = doc.createElement('p');
    status.className = 'relationship-status';
    status.textContent = d.status;
    box.appendChild(status);
    if (d.label) {
      if (opts.detail && d.route === 'view') {
        var label = doc.createElement('strong');
        label.textContent = d.label;
        box.appendChild(label);
      } else {
        global.TasteCardV3.RequestFlow.button(box, d.label, function () {
          host.navigate(d.route, { target: Object.assign({}, person, { sourceGatheringId: opts.sourceGatheringId || null }) });
        });
      }
    }
    var heading = card.querySelector('h2');
    if (heading) heading.after(box); else card.appendChild(box);
    return box;
  }

  return { describe: describe, mount: mount, states: states };
});
