#!/usr/bin/env python3
"""TasteCard — SEC-I01~04 보안 보완 회귀 검증 (2026-12-27 · 로컬 격리 · 가상 데이터 전용).

세션 fail-closed(Menu Guide) · 서버 커넥터 세션 계약(app.js) · 데모 판정 분리(room-view) ·
비동기 세션 재검증(조회 완료 후·렌더 직전·복사/공유 직전·미리보기 닫기·destroy) 을 브리프의 12경계로 확인한다.

  ① 실인증 모드에서 세션 검증 수단 모두 부재                 → S01-01 · S01-02 · S01-03
  ② conn.session 없는 서버 커넥터                           → S02-01
  ③ null · 예외 · 잘못된 형식 · Promise/thenable · 오래된 세션 객체 → S01-04~S01-11 / S02-02~S02-10
  ④ 현재 사용자와 세션 사용자 불일치                         → S01-12 · S01-13 / S02-11
  ⑤ 로그아웃 이벤트(SIGNED_OUT) 누락                         → S02-12 · S02-13 · S02-14
  ⑥ 비동기 조회 중 세션 만료 · 사용자 변경 · 모임 종료         → S04-01~S04-06 · S04-09~S04-12
  ⑦ 보호 DOM · 미리보기 · 공유 상태 잔존/재생성               → S01-14 / S04-07~S04-13
  ⑧ 실제 room-view 마운트 경유 서버 모드                     → S03-01 · S03-04
  ⑨ 서버 모드에서 mock-local-cache 플래그 오설정              → S03-01 · S03-03
  ⑩ 정상 가상 어댑터 양성 대조군                             → S01-03 / S03-02
  ⑪ 정상 인증 커넥터 양성 대조군                             → S01-15 · S01-16 / S02-15
  ⑫ 기존 R3-I01~03 · Stage 5.5 · v3 회귀 등은 별도 스위트에서 실행(로그 참조).

실행:
    LD_LIBRARY_PATH=/workspace/tmp/chromelibs/usr/lib/x86_64-linux-gnu python3 tests/v3/sec_i01_04_browser.py
    (모든 요청은 Playwright route 로 저장소 파일을 직접 응답 — 별도 정적 서버 불필요 · 외부 요청 0)

결과: tests/v3/sec_i01_04_results.json
"""
import json
import mimetypes
import os
import sys
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
BASE = "http://127.0.0.1:8811"
OUT = os.path.join(HERE, "sec_i01_04_results.json")
RESULTS = []


def check(tid, name, ok, detail=""):
    RESULTS.append({"id": tid, "name": name, "ok": bool(ok), "detail": "" if ok else str(detail)[:900]})
    print(("  PASS  " if ok else "  FAIL  ") + tid + "  " + name + (("  :: " + str(detail)[:400]) if (detail and not ok) else ""))
    return bool(ok)


# ============================================================
# 뷰 단위 픽스처 — MenuGuideView.mount (세션 검증 계약·비동기 재검증)
# ============================================================
SEC_VIEW_PAGE = r"""<!doctype html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>SEC I01/I04 view fixture</title>
<link rel="stylesheet" href="/v3/styles/v3-network.css">
</head><body>
<div id="fixture" class="tc3-network"></div>
<div id="status" role="status" aria-live="polite"></div>
<script src="/v3/theme.js"></script>
<script src="/v3/ui/menu-guide-model.js"></script>
<script src="/v3/ui/menu-guide-view.js"></script>
<script>
window.__toasts = [];
window.__sharedText = null; window.__shareCount = 0;
window.__clipWrites = 0; window.__clipText = null;
window.__view = null; window.__cfg = {}; window.__pending = [];
(function () {
  try {
    Object.defineProperty(navigator, 'clipboard', { configurable: true, value: {
      writeText: function (t) { window.__clipWrites++; window.__clipText = t; return Promise.resolve(); },
      readText: function () { return Promise.resolve(window.__clipText); }
    } });
  } catch (e) {}
  navigator.share = function (d) { window.__shareCount++; window.__sharedText = d && d.text; return Promise.resolve(); };
})();
window.__defCfg = function () {
  return {
    cards: 'ok', cardsValue: null, room: 'ok', session: 'ok', sessionMode: 'validator',
    hostSession: { userId: 'u1' }, hostSessionKind: 'value',
    viewer: { userId: 'u1' }, viewerMode: 'normal',
    adapterIsMock: undefined, demoMode: undefined, useAdapter: false, adapterList: true,
    pending: [], cardsCalls: 0, roomCalls: 0, sessionCalls: 0
  };
};
window.__deferLoad = function (kind) {
  var d = { kind: kind };
  d.promise = new Promise(function (res, rej) { d.resolve = res; d.reject = rej; });
  window.__pending.push(d);
  return d.promise;
};
window.__snap = function () {
  var st = window.__view ? window.__view.getState() : null;
  var g = window.__view ? window.__view.getGuide() : null;
  var txt = document.getElementById('fixture').innerText || '';
  var bodyTxt = document.body.innerText || '';
  return {
    guideNull: g === null, error: st ? st.error : null, loading: st ? st.loading : null,
    previewNull: st ? st.previewSession === null : null, destroyed: st ? st.destroyed : null,
    epoch: st ? st.refreshEpoch : null,
    sections: document.querySelectorAll('[data-mg-section]').length,
    mustAvoid: document.querySelectorAll('[data-mg-must-item]').length,
    dialogs: document.querySelectorAll('dialog').length,
    errPanel: !!document.querySelector('#fixture [data-mg-error]'),
    errKind: (document.querySelector('#fixture [data-mg-error]') || { getAttribute: function () { return null; } }).getAttribute('data-mg-error'),
    layerA: (document.querySelector('[data-mg-layer-a]') || { getAttribute: function () { return null; } }).getAttribute('data-mg-layer-a'),
    domText: txt, hasShrimp: (txt + ' ' + bodyTxt).indexOf('새우') >= 0,
    hasCard: document.querySelectorAll('[data-mg-candidate]').length,
    clipWrites: window.__clipWrites, clipText: window.__clipText,
    shareCount: window.__shareCount, sharedText: window.__sharedText,
    toasts: window.__toasts.slice(), children: document.getElementById('fixture').children.length
  };
};
window.__mount = async function (cards, patch) {
  window.__cards = JSON.parse(JSON.stringify(cards || []));
  window.__cfg = window.__defCfg();
  window.__pending = [];
  Object.assign(window.__cfg, patch || {});
  window.__toasts = []; window.__shareCount = 0; window.__sharedText = null;
  window.__clipWrites = 0; window.__clipText = null;
  if (window.__view) { try { window.__view.destroy(); } catch (e) {} window.__view = null; }
  Array.from(document.querySelectorAll('dialog')).forEach(function (d) { try { d.close(); } catch (e) {} d.remove(); });
  var container = document.getElementById('fixture');
  container.replaceChildren();
  var cfg = window.__cfg;
  var host = { toast: function (m, t) { window.__toasts.push([m, t || 'ok']); } };
  if (cfg.sessionMode === 'host' || cfg.sessionMode === 'validator+host') {
    host.session = function () {
      var k = window.__cfg.hostSessionKind;
      if (k === 'throw') throw new Error('host_session_fail');
      if (k === 'promise') return Promise.resolve({ userId: 'u1' });
      if (k === 'null') return null;
      if (k === 'undefined') return undefined;
      if (k === 'primitive') return 'u1';
      if (k === 'fn') return function () {};
      if (k === 'array') return ['u1'];
      if (k === 'emptyobj') return {};
      if (k === 'nouser') return { isPermanent: true, handle: 'h' };
      if (k === 'emptyuser') return { userId: '   ' };
      if (k === 'numberuser') return { userId: 123 };
      if (k === 'expired') return { userId: 'u1', expired: true };
      if (k === 'validfalse') return { userId: 'u1', valid: false };
      if (k === 'revoked') return { userId: 'u1', revoked: true };
      if (k === 'expiredAtPast') return { userId: 'u1', expiresAt: '2020-01-01T00:00:00Z' };
      if (k === 'expiredAtBad') return { userId: 'u1', expiresAt: 'not-a-date' };
      if (k === 'expiredAtFuture') return { userId: 'u1', expiresAt: '2099-01-01T00:00:00Z' };
      if (k === 'mismatch') return { userId: 'u2', isPermanent: true };
      if (k === 'userIdNull') return { userId: null, isPermanent: false, handle: null };
      return JSON.parse(JSON.stringify(window.__cfg.hostSession));
    };
  }
  var mountOpts = {
    loadCards: function () {
      window.__cfg.cardsCalls++;
      var m = window.__cfg.cards;
      if (m === 'throw') throw new Error('cards_fail');
      if (m === 'malformed') return { not: 'an array' };
      if (m === 'defer') return window.__deferLoad('cards').then(function (v) { return v === undefined ? JSON.parse(JSON.stringify(window.__cards)) : v; });
      if (m === 'value') return JSON.parse(JSON.stringify(window.__cfg.cardsValue || window.__cards));
      return JSON.parse(JSON.stringify(window.__cards));
    },
    host: host, slug: 'fixture', room: { slug: 'fixture', status: 'active' }, pollIntervalMs: 0
  };
  if (cfg.viewerMode === 'normal') mountOpts.viewer = JSON.parse(JSON.stringify(window.__cfg.viewer));
  else if (cfg.viewerMode === 'noUserId') mountOpts.viewer = { handle: 'x' };
  if (cfg.sessionMode === 'validator' || cfg.sessionMode === 'validator+host') {
    mountOpts.sessionStillValid = function () {
      window.__cfg.sessionCalls++;
      var r = window.__cfg.session;
      if (r === 'throw') throw new Error('session_fail');
      if (r === 'invalid') return false;
      if (r === 'true_str') return 'true';
      if (r === 'one') return 1;
      if (r === 'undefined') return undefined;
      if (r === 'null') return null;
      if (r === 'promise') return Promise.resolve(true);
      if (r === 'obj') return { userId: 'u1' };
      return true;
    };
  }
  var ad = null;
  if (cfg.useAdapter) {
    ad = {};
    if (cfg.adapterList !== false) {
      ad.gatherings = { list: function () {
        window.__cfg.roomCalls++;
        var m = window.__cfg.room;
        if (m === 'throw') return Promise.reject(new Error('list_fail'));
        if (m === 'defer') return window.__deferLoad('room').then(function (v) { return v === undefined ? { items: [JSON.parse(JSON.stringify(window.__room))] } : v; });
        var room = JSON.parse(JSON.stringify(window.__room));
        if (m === 'closed') room.status = 'closed';
        if (m === 'membershipLost') room.membershipLost = true;
        return Promise.resolve({ items: [room] });
      } };
    }
    if (cfg.adapterIsMock !== undefined) ad.isMock = window.__cfg.adapterIsMock;
  } else {
    mountOpts.loadRoom = function () {
      window.__cfg.roomCalls++;
      var m = window.__cfg.room;
      if (m === 'throw') return Promise.reject(new Error('room_fail'));
      if (m === 'null') return null;
      if (m === 'defer') return window.__deferLoad('room').then(function (v) { return v === undefined ? JSON.parse(JSON.stringify(window.__room)) : v; });
      var room = JSON.parse(JSON.stringify(window.__room));
      if (m === 'closed') room.status = 'closed';
      if (m === 'membershipLost') room.membershipLost = true;
      return Promise.resolve(room);
    };
  }
  if (cfg.demoMode !== undefined) mountOpts.demoMode = window.__cfg.demoMode;
  if (ad) mountOpts.adapter = ad;
  window.__room = { slug: 'fixture', status: 'active' };
  window.__view = TasteCardV3.MenuGuideView.mount(container, mountOpts);
  for (var i = 0; i < 80; i++) {
    await new Promise(function (r) { setTimeout(r, 25); });
    var st = window.__view.getState();
    if (st.loading === false || window.__pending.length > 0) break;
  }
  await new Promise(function (r) { setTimeout(r, 20); });
  return true;
};
</script></body></html>"""


# ============================================================
# room-view 마운트 픽스처 — SEC-I03 (데모 판정 분리) · 경계 ⑧⑨⑩
# ============================================================
SEC_ROOMVIEW_PAGE = r"""<!doctype html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>SEC I03 room-view fixture</title>
<link rel="stylesheet" href="/v3/styles/v3-network.css">
</head><body>
<div id="room" class="tc3-network"></div>
<div id="status" role="status" aria-live="polite"></div>
<script src="/v3/theme.js"></script>
<script src="/v3/ui/card-view.js"></script>
<script src="/v3/ui/request-flow.js"></script>
<script src="/v3/ui/menu-guide-model.js"></script>
<script src="/v3/ui/menu-guide-view.js"></script>
<script src="/v3/ui/room-view.js"></script>
<script>
window.__toasts = []; window.__mgMounts = []; window.__lastGuide = null; window.__roomView = null;
(function () {
  var orig = TasteCardV3.MenuGuideView.mount;
  TasteCardV3.MenuGuideView.mount = function (container, opts) {
    window.__mgMounts.push({
      demoMode: opts.demoMode === undefined ? null : opts.demoMode,
      demoModeType: typeof opts.demoMode,
      adapterIsMock: opts.adapter ? opts.adapter.isMock : null,
      hasHostSession: !!(opts.host && typeof opts.host.session === 'function'),
      viewer: opts.viewer && opts.viewer.userId ? opts.viewer.userId : null
    });
    var v = orig(container, opts);
    window.__lastGuide = v;
    window.__lastGuideOpts = opts;
    return v;
  };
})();
window.__roomDefCfg = function () {
  return { flag: 'mock-local-cache', adapterIsMock: undefined, hardcodedMock: false,
           viewerId: 'u-me', session: { userId: 'u-me', isPermanent: true, handle: 'me_h' }, hasList: true };
};
window.__mountRoomView = async function (patch) {
  window.__roomCfg = window.__roomDefCfg();
  Object.assign(window.__roomCfg, patch || {});
  window.__toasts = []; window.__mgMounts = []; window.__lastGuide = null;
  if (window.__roomView) { try { window.__roomView.destroy(); } catch (e) {} window.__roomView = null; }
  var root = document.getElementById('room');
  root.replaceChildren();
  var cfg = window.__roomCfg;
  var room = { id: 'g1', slug: 'fixture', title: '가상 모임', memberCount: 2, date: '2027-01-10', status: 'active', role: 'member', description: '' };
  var cards = [
    { userId: 'u-me', card: { nameKo: '가상 나', likes: ['프렌치'], avoids: ['고수'], drinkPrefs: ['와인'], notes: [] }, allergy: { state: 'explicit_none' } },
    { userId: 'u-f', card: { nameKo: '가상 친구', likes: ['프렌치'], avoids: ['고수'], drinkPrefs: [], notes: [] }, allergy: { state: 'disclosed', items: ['새우'] } }
  ];
  var adapter = {
    demoRoom: {
      cards: function () { return Promise.resolve(JSON.parse(JSON.stringify(cards))); },
      roster: function () { return Promise.resolve([{ userId: 'u-me', displayName: '가상 나', access: 'available' }, { userId: 'u-f', displayName: '가상 친구', access: 'available' }]); },
      setMyCardColor: function () { return Promise.resolve({ ok: true }); },
      update: function () { return Promise.resolve({ ok: true }); }
    }
  };
  if (cfg.hasList) adapter.gatherings = { list: function () { return Promise.resolve({ items: [JSON.parse(JSON.stringify(room))], nextCursor: null }); } };
  if (cfg.hardcodedMock) adapter.isMock = true;
  else if (cfg.adapterIsMock !== undefined) adapter.isMock = cfg.adapterIsMock;
  var host = {
    toast: function (m, t) { window.__toasts.push([m, t || 'ok']); },
    navigate: function () { return true; },
    flags: { cardColorSource: cfg.flag, v3Enabled: true },
    session: function () { return JSON.parse(JSON.stringify(cfg.session)); }
  };
  window.__roomView = TasteCardV3.RoomView.mountRoom(root, { adapter: adapter, host: host, viewer: { userId: cfg.viewerId }, target: { slug: 'fixture' } });
  await new Promise(function (r) { setTimeout(r, 120); });
  return true;
};
</script></body></html>"""


# ============================================================
# 앱 서버 커넥터 스텁 — SEC-I02 (v3/index.html 에 boot.js 앞에 주입)
# ============================================================
SEC_APP_GLUE = r"""
(function () {
  var q = new URLSearchParams(location.search || '');
  var variant = q.get('variant') || 'valid';
  window.__sec = {
    variant: variant, sessionState: { userId: 'u-me', isPermanent: true, handle: 'me_h' },
    sessionMode: 'function', callbacks: [], connectCalls: 0, profileCalls: 0,
    subscribeCalls: 0, unsubscribed: 0, signedOutEvents: 0
  };
  if (variant === 'static_obj') { window.__sec.sessionMode = 'static'; }
  if (variant === 'static_expired') { window.__sec.sessionMode = 'static'; window.__sec.sessionState = { userId: 'u-me', expiresAt: '2020-01-01T00:00:00Z' }; }
  if (variant === 'static_future') { window.__sec.sessionMode = 'static'; window.__sec.sessionState = { userId: 'u-me', expiresAt: '2099-01-01T00:00:00Z' }; }
  if (variant === 'session_null') window.__sec.sessionState = null;
  function rawFn() {
    var v = window.__sec.variant;
    if (v === 'session_undefined') return undefined;
    if (v === 'session_promise') return Promise.resolve({ userId: 'u-me' });
    if (v === 'session_throw') throw new Error('session_fail');
    if (v === 'session_primitive') return 'u-me';
    if (v === 'session_empty_obj') return {};
    if (v === 'session_no_userId') return { isPermanent: true };
    if (v === 'session_empty_userId') return { userId: '   ' };
    if (v === 'session_userId_null') return { userId: null };
    if (v === 'session_expired_time') return { userId: 'u-me', expiresAt: '2020-01-01T00:00:00Z' };
    if (v === 'session_revoked') return { userId: 'u-me', revoked: true };
    if (v === 'session_viewer_mismatch') return { userId: 'u-other' };
    return window.__sec.sessionState;
  }
  function cardBody() {
    return { nameKo: '가상나', nameEn: 'Me', likes: ['프렌치', '와인'], avoids: ['고수'], drinkPrefs: ['와인'],
             notes: ['나만의 비밀 메모 777'], into: ['골프'], regions: ['서울'] };
  }
  function profileBody() {
    window.__sec.profileCalls++;
    return {
      exists: true, userId: 'u-me', handle: 'me_h', version: 1, updatedAt: '2026-12-27',
      searchable: true, searchableExplicit: true, searchPolicy: null, adultConfirmed: true,
      card: cardBody(), cardColor: 'Deep Teal',
      sensitive: { contact: 'me@example.invalid', allergyCollectConsent: true, allergyStatus: 'listed',
                   allergies: ['가상 알레르기'], contactVisible: true, allergyVisible: true },
      recovery: null, policy: { version: 'p1' }
    };
  }
  function makeAdapter() {
    return {
      subscribe: function () { window.__sec.subscribeCalls++; return function () { window.__sec.unsubscribed++; }; },
      profile: {
        get: function () { return Promise.resolve(profileBody()); },
        save: function () { return Promise.resolve({ ok: true }); },
        setCardColor: function () { return Promise.resolve({}); },
        setSensitive: function () { return Promise.resolve({}); },
        setSearchable: function () { return Promise.resolve({}); },
        deleteAll: function () { return Promise.resolve({ ok: true }); }
      },
      archive: { consent: function () { return Promise.resolve({ allowArchive: true, policyVersion: 'arch-v1' }); },
                 setConsent: function () { return Promise.resolve({}); } },
      gatherings: { list: function () { return Promise.resolve({ items: [], nextCursor: null }); } },
      requests: { list: function () { return Promise.resolve({ items: [], counts: { pending: 0 } }); } },
      people: { get: function (uid) { return Promise.resolve({ userId: uid, handle: 'friend_h', view: 'following', displayName: { ko: '친구명', en: 'Friend' }, card: { nameKo: '친구명', nameEn: 'Friend', likes: ['일식'], avoids: [], notes: [] } }); } },
      notes: { get: function () { return Promise.resolve({ note: '', updatedAt: '2026-12-27' }); },
               save: function () { return Promise.resolve({}); }, remove: function () { return Promise.resolve({}); } },
      groups: { list: function () { return Promise.resolve([]); } },
      saveNoteWithGroups: function () { return Promise.resolve({}); },
      privateRecords: { list: function () { return Promise.resolve([]); }, remove: function () { return Promise.resolve({}); }, removeFromGroup: function () { return Promise.resolve({}); } },
      following: { remove: function () { return Promise.resolve({}); } },
      blocks: { add: function () { return Promise.resolve({}); }, list: function () { return Promise.resolve({ items: [] }); } },
      account: function () { return Promise.resolve({ isPermanent: true }); },
      demoRoom: { cards: function () { return Promise.resolve([]); }, roster: function () { return Promise.resolve([]); } },
      permissions: { get: function () { return Promise.resolve({ contact: false, allergy: false }); }, set: function () { return Promise.resolve({}); } },
      followers: { remove: function () { return Promise.resolve({}); } },
      search: { profiles: function () { return Promise.resolve({ items: [] }); } }
    };
  }
  window.__TASTECARD_V3_SERVER__ = {
    connect: async function () {
      window.__sec.connectCalls++;
      if (window.__sec.variant === 'connect_throws') throw new Error('connect_fail');
      var viewer = (window.__sec.variant === 'no_viewer') ? null : {
        userId: 'u-me', handle: 'me_h', isPermanent: true,
        displayName: { ko: '가상나', en: 'Me' }, card: cardBody()
      };
      var conn = {
        adapter: makeAdapter(), viewer: viewer,
        auth: {
          signOut: function () { return Promise.resolve({ ok: true }); },
          signOutAll: function () { return Promise.resolve({ ok: true }); },
          onChange: function (cb) {
            window.__sec.callbacks.push(cb);
            return function () { window.__sec.callbacks = window.__sec.callbacks.filter(function (x) { return x !== cb; }); };
          }
        }
      };
      if (window.__sec.variant === 'no_session') { /* conn.session 미제공 */ }
      else if (window.__sec.sessionMode === 'static') conn.session = window.__sec.sessionState;
      else conn.session = function () { return rawFn(); };
      return conn;
    }
  };
})();
"""


def route_handler(route, request):
    path = urlparse(request.url).path
    if path == "/__sec_view.html":
        return route.fulfill(status=200, content_type="text/html; charset=utf-8", body=SEC_VIEW_PAGE)
    if path == "/__sec_roomview.html":
        return route.fulfill(status=200, content_type="text/html; charset=utf-8", body=SEC_ROOMVIEW_PAGE)
    if path == "/__sec_app_glue.js":
        return route.fulfill(status=200, content_type="application/javascript; charset=utf-8", body=SEC_APP_GLUE)
    if path == "/v3/index.html":
        with open(os.path.join(ROOT, "v3", "index.html"), encoding="utf-8") as fh:
            html = fh.read()
        html = html.replace('<script src="boot.js"></script>',
                            '<script src="/__sec_app_glue.js"></script>\n<script src="boot.js"></script>')
        return route.fulfill(status=200, content_type="text/html; charset=utf-8", body=html)
    full = os.path.normpath(os.path.join(ROOT, path.lstrip("/")))
    if not full.startswith(ROOT) or not os.path.isfile(full):
        return route.fulfill(status=404, content_type="text/plain", body="not found")
    ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
    if full.endswith(".js"):
        ctype = "application/javascript; charset=utf-8"
    elif full.endswith(".json"):
        ctype = "application/json; charset=utf-8"
    elif full.endswith(".html"):
        ctype = "text/html; charset=utf-8"
    elif full.endswith(".css"):
        ctype = "text/css; charset=utf-8"
    with open(full, "rb") as fh:
        return route.fulfill(status=200, content_type=ctype, body=fh.read())


def new_context(browser):
    ctx = browser.new_context(viewport={"width": 390, "height": 844})
    ctx.route("**/*", route_handler)
    return ctx


def cards_old():
    """u1 공개 알레르기 '새우' · avoids 고수 — 보호 데이터 표식."""
    return [
        {"userId": "u1", "card": {"nameKo": "가상 A", "likes": ["프렌치"], "avoids": ["고수"], "drinkPrefs": [], "notes": []},
         "allergy": {"state": "disclosed", "items": ["새우"]}},
        {"userId": "u2", "card": {"nameKo": "가상 B", "likes": ["프렌치"], "avoids": ["고수"], "drinkPrefs": [], "notes": []},
         "allergy": {"state": "explicit_none"}},
    ]


def cards_new():
    """세션 무효 뒤 도착하는 개인정보 없는 최신 카드(u1 avoids 오이)."""
    return [
        {"userId": "u1", "card": {"nameKo": "가상 A", "likes": ["프렌치"], "avoids": ["오이"], "drinkPrefs": [], "notes": []},
         "allergy": {"state": "explicit_none"}},
        {"userId": "u2", "card": {"nameKo": "가상 B", "likes": ["프렌치"], "avoids": ["고수"], "drinkPrefs": [], "notes": []},
         "allergy": {"state": "explicit_none"}},
    ]


def open_view_page(ctx, errs):
    p = ctx.new_page()
    p.on("pageerror", lambda e: errs.append(str(e)[:200]))
    p.goto(BASE + "/__sec_view.html")
    p.wait_for_function("window.__mount !== undefined", timeout=10000)
    return p


def mount(p, cards, patch=None):
    p.evaluate("([c, q]) => window.__mount(c, q || {})", [cards, patch or {}])


def snap(p):
    return p.evaluate("() => window.__snap()")


# ============================================================
# A. SEC-I01 — Menu Guide 세션 fail-closed 계약 (뷰 단위)
# ============================================================
def _check_blocked(s, reason):
    """세션 무효 → fail-closed 상태 확인 (보호 DOM·미리보기·복사/공유 상태 제거)."""
    return (s["error"] == "auth" and s["guideNull"] and not s["loading"] and s["previewNull"]
            and s["sections"] == 0 and s["mustAvoid"] == 0 and not s["hasShrimp"]
            and s["dialogs"] == 0 and s["children"] > 0)


def run_sec_i01_view(browser):
    print("\n== A. SEC-I01 — Menu Guide 세션 검증 fail-closed (실인증 기본 false · 형식·만료·뷰어 정합성)")
    ctx = new_context(browser)
    errs = []
    p = open_view_page(ctx, errs)
    old = cards_old()

    # ① 검증 수단 모두 부재 — 실인증 기본값 false
    mount(p, old, {"sessionMode": "none"})
    s = snap(p)
    res = p.evaluate("async () => ({ c: await window.__view.copy(), s: await window.__view.share() })")
    check("S01-01", "[SEC-I01·경계①] 실인증 모드 기본 — sessionStillValid·host.session 모두 부재(+isMock 없음) → fail-closed(auth·guide null·섹션 0·Must Avoid 0·새우 0·대화상자 0) · copy/share 차단 · 클립보드 0",
          _check_blocked(s, "none") and res["c"].get("ok") is False and res["s"].get("ok") is False
          and s["clipWrites"] == 0 and s["shareCount"] == 0 and s["errPanel"], (s, res))
    rr = p.evaluate("async () => await window.__view.refresh()")
    check("S01-02", "[SEC-I01·경계①] 같은 상태에서 refresh() → {ok:false, reason:'auth_invalid'} · auth 오류 패널 · 보호 DOM 0 재확인",
          rr.get("ok") is False and rr.get("reason") == "auth_invalid" and _check_blocked(snap(p), "none"), rr)

    # demoMode:true 만으로는 세션 예외가 열리지 않는다(엄격 불리언 isMock===true 만)
    mount(p, old, {"sessionMode": "none", "demoMode": True})
    s = snap(p)
    check("S01-03", "[SEC-I01·경계①] 검증 수단 부재 + opts.demoMode===true 만(어댑터 없음) → 세션 예외 불인정 → fail-closed",
          _check_blocked(s, "demoMode_only"), s)

    # ⑩ 양성 대조 — 엄격 불리언 adapter.isMock === true 인 가상 어댑터(조회 수단 없음 → 데모 폴백)
    mount(p, old, {"sessionMode": "none", "useAdapter": True, "adapterList": False, "adapterIsMock": True, "demoMode": True})
    s = snap(p)
    check("S01-04", "[SEC-I01·경계⑩ 양성] 검증 수단 부재 + adapter.isMock===true(불리언) 명시 가상 어댑터 + 데모 폴백 → 정상 가이드(섹션>0 · Must Avoid 새우 표시)",
          s["error"] is None and not s["guideNull"] and s["sections"] > 0 and s["hasShrimp"] and s["dialogs"] == 0, s)

    # 형식 오류 isMock('true' 문자열 · 1) → 예외 불인정
    bad = []
    for name, val in [("str", "true"), ("one", 1), ("truthy", {})]:
        mount(p, old, {"sessionMode": "none", "useAdapter": True, "adapterList": False, "adapterIsMock": val, "demoMode": True})
        bad.append((name, snap(p)))
    check("S01-05", "[SEC-I01·경계①] 형식 오류 adapter.isMock('true' 문자열·1·{}) 은 세션 예외가 아니다 → fail-closed(auth) — 3형태",
          all(_check_blocked(s, "bad_mock") for _, s in bad), [(n, s["error"], s["guideNull"]) for n, s in bad])

    # ③ host.session 형식 오류 일괄 — null/undefined/원시값/함수/배열/빈 객체/userId 누락/빈 문자열/숫자
    kinds = [("null", "null"), ("undefined", "undefined"), ("primitive", "primitive"), ("fn", "fn"), ("array", "array"),
             ("emptyobj", "emptyobj"), ("nouser", "nouser"), ("emptyuser", "emptyuser"), ("numberuser", "numberuser"),
             ("userIdNull", "userIdNull")]
    bad = []
    for name, k in kinds:
        mount(p, old, {"sessionMode": "host", "hostSessionKind": k})
        bad.append((name, snap(p)))
    check("S01-06", "[SEC-I01·경계③] host.session 형식 오류 10형태(null·undefined·원시값·함수·배열·빈 객체·userId 누락·빈 문자열·숫자 userId·userId null) → 모두 fail-closed(auth·보호 DOM 0)",
          all(_check_blocked(s, "badshape") for _, s in bad), [(n, s["error"], s["guideNull"]) for n, s in bad])

    # Promise/thenable session (host.session · sessionStillValid)
    mount(p, old, {"sessionMode": "host", "hostSessionKind": "promise"})
    s1 = snap(p)
    mount(p, old, {"sessionMode": "validator", "session": "promise"})
    s2 = snap(p)
    check("S01-07", "[SEC-I01·경계③] 비동기 객체(Promise/thenable) 반환 — host.session Promise · sessionStillValid Promise → 검증 불가로 fail-closed 2형태",
          _check_blocked(s1, "promise_host") and _check_blocked(s2, "promise_val"), (s1["error"], s1["guideNull"], s2["error"], s2["guideNull"]))

    # throws
    mount(p, old, {"sessionMode": "host", "hostSessionKind": "throw"})
    s1 = snap(p)
    mount(p, old, {"sessionMode": "validator", "session": "throw"})
    s2 = snap(p)
    check("S01-08", "[SEC-I01·경계③] 검증 함수 예외 — host.session throw · sessionStillValid throw → fail-closed 2형태",
          _check_blocked(s1, "throw_host") and _check_blocked(s2, "throw_val"), (s1["error"], s2["error"]))

    # 만료·폐기 표시
    ekinds = [("expired", "expired"), ("validfalse", "validfalse"), ("revoked", "revoked"),
              ("expiredAtPast", "expiredAtPast"), ("expiredAtBad", "expiredAtBad")]
    bad = []
    for name, k in ekinds:
        mount(p, old, {"sessionMode": "host", "hostSessionKind": k})
        bad.append((name, snap(p)))
    check("S01-09", "[SEC-I01·경계③] 오래된/만료 세션 — expired:true · valid:false · revoked:true · expiresAt 과거 · expiresAt 파싱 불가 → 모두 fail-closed 5형태",
          all(_check_blocked(s, "expired") for _, s in bad), [(n, s["error"], s["guideNull"]) for n, s in bad])

    # sessionStillValid 형식 오류 (문자열 'true' · 1 · undefined · null · 객체)
    vkinds = [("true_str", "true_str"), ("one", "one"), ("undefined", "undefined"), ("null", "null"), ("obj", "obj")]
    bad = []
    for name, v in vkinds:
        mount(p, old, {"sessionMode": "validator", "session": v})
        bad.append((name, snap(p)))
    check("S01-10", "[SEC-I01·경계③] sessionStillValid() 반환 형식 오류 5형태('true' 문자열·1·undefined·null·객체) → 정확히 불리언 true 만 유효 → 모두 fail-closed",
          all(_check_blocked(s, "badval") for _, s in bad), [(n, s["error"], s["guideNull"]) for n, s in bad])

    # ④ 현재 사용자 ↔ 세션 사용자 불일치
    mount(p, old, {"sessionMode": "host", "hostSessionKind": "mismatch"})
    s1 = snap(p)
    mount(p, old, {"sessionMode": "validator+host", "session": "ok", "hostSessionKind": "mismatch"})
    s2 = snap(p)
    check("S01-11", "[SEC-I01·경계④] 세션 사용자 불일치 — host.session userId(u2) ≠ viewer(u1) → fail-closed / validator true 라도 host.session 불일치를 교차 확인해 fail-closed",
          _check_blocked(s1, "mismatch") and _check_blocked(s2, "cross_mismatch"), (s1["error"], s2["error"]))

    # viewer 식별자 누락
    mount(p, old, {"sessionMode": "host", "viewerMode": "none"})
    s1 = snap(p)
    mount(p, old, {"sessionMode": "host", "viewerMode": "noUserId"})
    s2 = snap(p)
    mount(p, old, {"sessionMode": "validator", "viewerMode": "none"})
    s3 = snap(p)
    check("S01-12", "[SEC-I01·경계④] 뷰어 식별자 누락 — viewer 없음 · viewer.userId 없음(host.session 경로) · viewer 없음(validator 경로) → 정합성 확인 불가로 fail-closed",
          _check_blocked(s1, "no_viewer") and _check_blocked(s2, "no_viewer_id") and _check_blocked(s3, "no_viewer_val"),
          (s1["error"], s2["error"], s3["error"]))

    # ⑪ 양성 대조 — 유효한 host.session · 유효한 sessionStillValid
    mount(p, old, {"sessionMode": "host", "hostSession": {"userId": "u1", "isPermanent": True, "handle": "u1"}})
    s1 = snap(p)
    p.locator('[data-mg-action="preview"]').click()
    p.wait_for_timeout(60)
    cp1 = p.evaluate("async () => await window.__view.copy()")
    after1 = snap(p)
    check("S01-13", "[SEC-I01·경계⑪ 양성] 유효한 host.session {userId:'u1'}(=viewer) → 정상 가이드(섹션>0·새우 Must Avoid) · 미리보기 → copy() 성공 · 클립보드 1회 쓰기",
          s1["error"] is None and not s1["guideNull"] and s1["sections"] > 0 and s1["hasShrimp"]
          and cp1.get("ok") is True and cp1.get("copied") is True and after1["clipWrites"] == 1 and after1["dialogs"] == 1,
          (s1["error"], s1["sections"], cp1, after1["clipWrites"]))

    mount(p, old, {"sessionMode": "validator", "session": "ok"})
    s2 = snap(p)
    p.locator('[data-mg-action="preview"]').click()
    p.wait_for_timeout(60)
    cp2 = p.evaluate("async () => await window.__view.copy()")
    after2 = snap(p)
    check("S01-14", "[SEC-I01·경계⑪ 양성] 유효한 sessionStillValid()===true + viewer.userId → 정상 가이드 · copy() {ok:true, copied:true} · 클립보드 1회",
          s2["error"] is None and not s2["guideNull"] and s2["sections"] > 0 and s2["hasShrimp"]
          and cp2.get("ok") is True and cp2.get("copied") is True and after2["clipWrites"] == 1,
          (s2["error"], s2["sections"], cp2, after2["clipWrites"]))

    # 유효하지만 expiresAt 미래가 있는 세션 스냅샷은 유효(만료 시각 확인)
    mount(p, old, {"sessionMode": "host", "hostSessionKind": "expiredAtFuture"})
    s = snap(p)
    check("S01-15", "[SEC-I01·경계⑪ 양성] host.session {userId:'u1', expiresAt: 미래} → 만료 시각 유효 → 정상 가이드(섹션>0)",
          s["error"] is None and not s["guideNull"] and s["sections"] > 0, s)

    # ⑦ 실패 시 보호 DOM·미리보기·복사·공유 상태 즉시 제거 (유효 가이드 → 미리보기 → 세션 무효 → copy/share)
    mount(p, old, {"sessionMode": "host"})
    p.locator('[data-mg-action="preview"]').click()
    p.wait_for_timeout(60)
    before = snap(p)
    p.evaluate("() => { window.__cfg.hostSessionKind = 'userIdNull'; }")
    cp = p.evaluate("async () => await window.__view.copy()")
    after_copy = snap(p)
    sh = p.evaluate("async () => await window.__view.share()")
    after_share = snap(p)
    check("S01-16", "[SEC-I01·경계⑦] 유효 가이드·미리보기 표시 중 세션 무효(host.session userId null) → copy() auth_invalid · share() 차단 · 대화상자 0 · guide null · 섹션 0 · 새우 0 · 클립보드 sentinel 유지·writes 0 · share 0",
          before["dialogs"] == 1 and before["sections"] > 0 and before["hasShrimp"]
          and cp.get("ok") is False and cp.get("reason") == "auth_invalid"
          and after_copy["dialogs"] == 0 and after_copy["guideNull"] and after_copy["sections"] == 0
          and not after_copy["hasShrimp"] and after_copy["clipWrites"] == 0 and after_copy["shareCount"] == 0
          and after_copy["previewNull"] and sh.get("ok") is False and after_share["shareCount"] == 0,
          (cp, sh, after_copy["dialogs"], after_copy["guideNull"], after_copy["sections"], after_copy["hasShrimp"]))

    if errs:
        print("  page errors(SEC-I01):", errs[:3])
    ctx.close()
    return len(errs)


# ============================================================
# B. SEC-I04 — 비동기 세션 재검증 · epoch 폐기 · 미리보기 닫기 · destroy
# ============================================================
def run_sec_i04_async(browser):
    print("\n== B. SEC-I04 — 비동기 조회 완료 후·렌더 직전·복사/공유 직전 세션 재검증 · 미리보기 닫기 · destroy")
    ctx = new_context(browser)
    errs = []
    p = open_view_page(ctx, errs)
    old = cards_old()
    new = cards_new()

    # S04-01 — deferred loadCards 중 세션 만료 → 응답 후 재검증 → fail-closed
    mount(p, old, {"sessionMode": "host"})
    r = p.evaluate("""async ([cardsOld]) => {
      const tick = (ms) => new Promise(r => setTimeout(r, ms));
      window.__cfg.cards = 'defer';
      const a = window.__view.refresh();
      await tick(30);
      window.__cfg.hostSessionKind = 'userIdNull';
      window.__pending[0].resolve(cardsOld);
      const ra = await a; await tick(20);
      return { ra, after: window.__snap() };
    }""", [old])
    check("S04-01", "[SEC-I04·경계⑥] deferred loadCards 중 로그아웃(userId null) → 응답 도착 후 세션 재검증 → refresh {ok:false, auth_invalid} · guide null · error auth · 새우 0 · 대화상자 0",
          r["ra"].get("ok") is False and r["ra"].get("reason") == "auth_invalid" and _check_blocked(r["after"], "d1"), r)

    # S04-02 — deferred loadCards 중 사용자 변경(u2) → 뷰어 정합성 실패 → fail-closed
    mount(p, old, {"sessionMode": "host"})
    r = p.evaluate("""async ([cardsOld]) => {
      const tick = (ms) => new Promise(r => setTimeout(r, ms));
      window.__cfg.cards = 'defer';
      const a = window.__view.refresh();
      await tick(30);
      window.__cfg.hostSessionKind = 'mismatch';
      window.__pending[0].resolve(cardsOld);
      const ra = await a; await tick(20);
      return { ra, after: window.__snap() };
    }""", [old])
    check("S04-02", "[SEC-I04·경계⑥] deferred loadCards 중 사용자 변경(session userId u2 ≠ viewer u1) → 응답 후 재검증 실패 → auth fail-closed · 새우 0",
          r["ra"].get("ok") is False and r["ra"].get("reason") == "auth_invalid" and _check_blocked(r["after"], "d2"), r)

    # S04-03 — deferred loadRoom 중 세션 만료 → 모임 응답 완료 후 재검증 → fail-closed
    mount(p, old, {"sessionMode": "host"})
    r = p.evaluate("""async () => {
      const tick = (ms) => new Promise(r => setTimeout(r, ms));
      window.__cfg.room = 'defer';
      const a = window.__view.refresh();
      await tick(30);
      const pending = window.__pending.length;
      window.__cfg.hostSessionKind = 'expiredAtPast';
      window.__pending[0].resolve();
      const ra = await a; await tick(20);
      return { pending, ra, after: window.__snap() };
    }""")
    check("S04-03", "[SEC-I04·경계⑥] deferred loadRoom 중 세션 만료(expiresAt 과거) → 모임 응답 완료 후·렌더 직전 재검증 → auth fail-closed · 새우 0",
          r["pending"] == 1 and r["ra"].get("ok") is False and r["ra"].get("reason") == "auth_invalid" and _check_blocked(r["after"], "d3"), r)

    # S04-04 — deferred loadCards 중 모임 종료 → Layer A A2(종료) · 보호 데이터 0
    mount(p, old, {"sessionMode": "host"})
    r = p.evaluate("""async ([cardsOld]) => {
      const tick = (ms) => new Promise(r => setTimeout(r, ms));
      window.__cfg.cards = 'defer';
      const a = window.__view.refresh();
      await tick(30);
      window.__cfg.room = 'closed';
      window.__pending[0].resolve(cardsOld);
      const ra = await a; await tick(20);
      return { ra, after: window.__snap() };
    }""", [old])
    check("S04-04", "[SEC-I04·경계⑥] deferred loadCards 중 모임 종료(status closed) → 응답 후 최신 모임 상태 반영 → Layer A A2 · gathering_closed · 섹션 0 · 새우 0",
          r["ra"].get("ok") is False and r["ra"].get("reason") == "gathering_closed"
          and r["after"]["layerA"] == "A2" and r["after"]["sections"] == 0 and not r["after"]["hasShrimp"], r)

    # S04-05 — 세션 무효 fail-closed 이후 stale 응답이 보호 DOM 복원 못 함
    mount(p, old, {"sessionMode": "host"})
    r = p.evaluate("""async ([cardsOld]) => {
      const tick = (ms) => new Promise(r => setTimeout(r, ms));
      window.__cfg.cards = 'defer';
      const a = window.__view.refresh();
      await tick(30);
      window.__cfg.cards = 'ok';
      window.__cfg.hostSessionKind = 'userIdNull';
      const b = await window.__view.refresh();
      const mid = window.__snap();
      window.__pending[0].resolve(cardsOld);
      const ra = await a; await tick(30);
      return { b, mid, ra, after: window.__snap() };
    }""", [old])
    check("S04-05", "[SEC-I04·경계⑥⑦] 세션 무효로 fail-closed 된 뒤 앞선 지연 응답(새우 공개)이 도착 → stale 폐기 · 보호 DOM 복원 0 · error auth 유지 · 새우 0",
          r["b"].get("reason") == "auth_invalid" and r["mid"]["error"] == "auth"
          and r["ra"].get("ok") is False and r["ra"].get("reason") == "stale"
          and r["after"]["error"] == "auth" and r["after"]["guideNull"] and r["after"]["sections"] == 0 and not r["after"]["hasShrimp"], r)

    # S04-06 — pollOnce: deferred loadCards 중 세션 만료 → failClosed(auth)
    mount(p, old, {"sessionMode": "host"})
    r = p.evaluate("""async ([cardsOld]) => {
      const tick = (ms) => new Promise(r => setTimeout(r, ms));
      window.__cfg.cards = 'defer';
      const a = window.__view.pollOnce();
      await tick(30);
      window.__cfg.hostSessionKind = 'userIdNull';
      window.__pending[0].resolve(cardsOld);
      const ra = await a; await tick(20);
      return { ra, after: window.__snap() };
    }""", [old])
    check("S04-06", "[SEC-I04·경계⑥] pollOnce deferred loadCards 중 세션 만료 → 응답 후 재검증 → failClosed(auth) · guide null · 섹션 0 · 새우 0",
          r["ra"].get("error") == "auth" and _check_blocked(r["after"], "poll"), r)

    # S04-07 — pollOnce: deferred loadRoom 중 세션 만료 → 응답 완료 후 재검증 → failClosed(auth)
    mount(p, old, {"sessionMode": "host"})
    r = p.evaluate("""async () => {
      const tick = (ms) => new Promise(r => setTimeout(r, ms));
      window.__cfg.room = 'defer';
      const a = window.__view.pollOnce();
      await tick(30);
      window.__cfg.hostSessionKind = 'userIdNull';
      window.__pending[0].resolve();
      const ra = await a; await tick(20);
      return { ra, after: window.__snap() };
    }""")
    check("S04-07", "[SEC-I04·경계⑥] pollOnce deferred loadRoom 중 세션 만료 → 모임 응답 완료 후 재검증 → failClosed(auth) · guide null · 새우 0",
          r["ra"].get("error") == "auth" and _check_blocked(r["after"], "pollroom"), r)

    # S04-08 — copy 재검증 중(loadCards deferred) 세션 만료 → auth_invalid · 클립보드 0 · share 0
    mount(p, old, {"sessionMode": "host"})
    p.locator('[data-mg-action="preview"]').click()
    p.wait_for_timeout(60)
    r = p.evaluate("""async ([cardsOld]) => {
      const tick = (ms) => new Promise(r => setTimeout(r, ms));
      window.__cfg.cards = 'defer';
      const c = window.__view.copy();
      await tick(30);
      window.__cfg.hostSessionKind = 'userIdNull';
      window.__pending[0].resolve(cardsOld);
      const rc = await c; await tick(20);
      return { rc, after: window.__snap() };
    }""", [old])
    a = r["after"]
    check("S04-08", "[SEC-I04·경계⑥⑦] copy() 재검증 중 세션 만료 → copy {ok:false, auth_invalid} · 클립보드 쓰기 0 · share 0 · 대화상자 0 · guide null · 새우 0",
          r["rc"].get("ok") is False and r["rc"].get("reason") == "auth_invalid" and a["clipWrites"] == 0
          and a["shareCount"] == 0 and a["dialogs"] == 0 and a["guideNull"] and a["sections"] == 0 and not a["hasShrimp"], r)

    # S04-09 — share 재검증 중(loadRoom deferred) 세션 만료 → auth_invalid · navigator.share 0
    mount(p, old, {"sessionMode": "host"})
    p.locator('[data-mg-action="preview"]').click()
    p.wait_for_timeout(60)
    r = p.evaluate("""async () => {
      const tick = (ms) => new Promise(r => setTimeout(r, ms));
      window.__cfg.room = 'defer';
      const sh = window.__view.share();
      await tick(30);
      window.__cfg.hostSessionKind = 'mismatch';
      window.__pending[0].resolve();
      const rs = await sh; await tick(20);
      return { rs, after: window.__snap() };
    }""")
    a = r["after"]
    check("S04-09", "[SEC-I04·경계⑥⑦] share() 재검증 중 사용자 변경(u2) → share {ok:false, auth_invalid} · navigator.share 0 · 대화상자 0 · guide null · 새우 0",
          r["rs"].get("ok") is False and r["rs"].get("reason") == "auth_invalid" and a["shareCount"] == 0
          and a["dialogs"] == 0 and a["guideNull"] and not a["hasShrimp"], r)

    # S04-10 — 재검증 응답 후·클립보드 호출 직전에 세션 만료 (loadRoom resolve 직후 microtask 로 flip)
    mount(p, old, {"sessionMode": "host"})
    p.locator('[data-mg-action="preview"]').click()
    p.wait_for_timeout(60)
    r = p.evaluate("""async () => {
      const tick = (ms) => new Promise(r => setTimeout(r, ms));
      var origList = window.__view; // noop
      window.__cfg.room = 'defer';
      const c = window.__view.copy();
      await tick(30);
      // loadRoom 응답을 resolve 한 직후(=재검증의 마지막 세션 검사 이후) 세션을 무효로 바꾼다.
      var p0 = window.__pending[0];
      var oldResolve = p0.resolve;
      p0.resolve = function (v) { oldResolve(v); Promise.resolve().then(function () { window.__cfg.hostSessionKind = 'userIdNull'; }); };
      p0.resolve();
      const rc = await c; await tick(20);
      return { rc, after: window.__snap() };
    }""")
    a = r["after"]
    check("S04-10", "[SEC-I04·경계⑥⑦] 재검증 응답 완료 후·클립보드 writeText 직전 세션 만료 → copy {ok:false, auth_invalid} · 클립보드 쓰기 0 · 대화상자 0 · guide null · 새우 0",
          r["rc"].get("ok") is False and r["rc"].get("reason") == "auth_invalid" and a["clipWrites"] == 0
          and a["dialogs"] == 0 and a["guideNull"] and a["sections"] == 0 and not a["hasShrimp"], r)

    # S04-11 — 재검증 응답 후·navigator.share 호출 직전 세션 만료
    mount(p, old, {"sessionMode": "host"})
    p.locator('[data-mg-action="preview"]').click()
    p.wait_for_timeout(60)
    r = p.evaluate("""async () => {
      const tick = (ms) => new Promise(r => setTimeout(r, ms));
      window.__cfg.room = 'defer';
      const sh = window.__view.share();
      await tick(30);
      var p0 = window.__pending[0];
      var oldResolve = p0.resolve;
      p0.resolve = function (v) { oldResolve(v); Promise.resolve().then(function () { window.__cfg.hostSessionKind = 'revoked'; }); };
      p0.resolve();
      const rs = await sh; await tick(20);
      return { rs, after: window.__snap() };
    }""")
    a = r["after"]
    check("S04-11", "[SEC-I04·경계⑥⑦] 재검증 응답 완료 후·navigator.share 호출 직전 세션 폐기(revoked) → share {ok:false, auth_invalid} · navigator.share 0 · 대화상자 0 · guide null",
          r["rs"].get("ok") is False and r["rs"].get("reason") == "auth_invalid" and a["shareCount"] == 0
          and a["dialogs"] == 0 and a["guideNull"], r)

    # S04-12 — 일반적인 미리보기 닫기(닫기 버튼) 중 지연 copy 응답 → stale · 클립보드 0 · 대화상자 0 · DOM 새우 0
    mount(p, old, {"sessionMode": "host"})
    p.locator('[data-mg-action="preview"]').click()
    p.wait_for_timeout(60)
    r = p.evaluate("""async ([cardsOld]) => {
      const tick = (ms) => new Promise(r => setTimeout(r, ms));
      window.__cfg.cards = 'defer';
      const c = window.__view.copy();
      await tick(30);
      document.querySelector('[data-mg-action="close-preview"]').click();
      const mid = window.__snap();
      window.__pending[0].resolve(cardsOld);
      const rc = await c; await tick(20);
      return { mid, rc, after: window.__snap() };
    }""", [old])
    a = r["after"]
    check("S04-12", "[SEC-I04·경계⑦] 미리보기 '닫기' 버튼 클릭(진행 중 copy 있음) → epoch 증가·previewSession null → 지연 copy 응답 stale 폐기 · 클립보드 0 · share 0 · 대화상자 0 · 대화상자 재생성 0",
          r["mid"]["dialogs"] == 0 and r["mid"]["previewNull"] is True
          and r["rc"].get("ok") is False and r["rc"].get("reason") == "stale"
          and a["clipWrites"] == 0 and a["shareCount"] == 0 and a["dialogs"] == 0 and a["previewNull"] is True, r)

    # S04-13 — 미리보기 닫기 시 세션 이미 무효 → 즉시 fail-closed (보호 DOM 제거)
    mount(p, old, {"sessionMode": "host"})
    p.locator('[data-mg-action="preview"]').click()
    p.wait_for_timeout(60)
    r = p.evaluate("""() => {
      window.__cfg.hostSessionKind = 'userIdNull';
      document.querySelector('[data-mg-action="close-preview"]').click();
      return { after: window.__snap() };
    }""")
    a = r["after"]
    check("S04-13", "[SEC-I04·경계⑦] 미리보기 닫기 시점에 세션이 이미 무효 → 닫기 즉시 fail-closed(auth) · guide null · 섹션 0 · 새우 0 · 대화상자 0",
          _check_blocked(a, "close_invalid"), a)

    # S04-14 — destroy() 이후 지연 응답(세션 만료 상태 포함) → 폐기 · 화면 복원 0
    mount(p, old, {"sessionMode": "host"})
    r = p.evaluate("""async ([cardsOld]) => {
      const tick = (ms) => new Promise(r => setTimeout(r, ms));
      window.__cfg.cards = 'defer';
      const a = window.__view.refresh();
      await tick(30);
      window.__cfg.hostSessionKind = 'userIdNull';
      window.__view.destroy();
      const mid = window.__snap();
      window.__pending[0].resolve(cardsOld);
      const ra = await a; await tick(30);
      return { mid, ra, after: window.__snap() };
    }""", [old])
    check("S04-14", "[SEC-I04·경계⑦] destroy() 뒤 세션 만료 + 지연 응답 도착 → stale 폐기 · 컨테이너 자식 0 · guide null · previewSession null · 새우 0 (화면 복원 0)",
          r["mid"]["destroyed"] is True and r["mid"]["guideNull"] and r["mid"]["previewNull"]
          and r["ra"].get("ok") is False and r["ra"].get("reason") == "stale"
          and r["after"]["children"] == 0 and r["after"]["guideNull"] and not r["after"]["hasShrimp"], r)

    # S04-15 — pollOnce deferred loadCards 중 사용자 변경 → failClosed(auth)
    mount(p, old, {"sessionMode": "host"})
    r = p.evaluate("""async ([cardsOld]) => {
      const tick = (ms) => new Promise(r => setTimeout(r, ms));
      window.__cfg.cards = 'defer';
      const a = window.__view.pollOnce();
      await tick(30);
      window.__cfg.hostSessionKind = 'mismatch';
      window.__pending[0].resolve(cardsOld);
      const ra = await a; await tick(20);
      return { ra, after: window.__snap() };
    }""", [old])
    check("S04-15", "[SEC-I04·경계⑥] pollOnce 중 사용자 변경(session u2 ≠ viewer u1) → 응답 후 재검증 실패 → failClosed(auth) · 새우 0",
          r["ra"].get("error") == "auth" and _check_blocked(r["after"], "pollmm"), r)

    # S04-16 — 조회 시작 전에 이미 무효면 보호 조회(loadCards) 자체를 시작하지 않는다
    mount(p, old, {"sessionMode": "host"})
    r = p.evaluate("""async () => {
      const before = window.__cfg.cardsCalls;
      window.__cfg.hostSessionKind = 'userIdNull';
      window.__cfg.cards = 'throw';
      const rr = await window.__view.refresh();
      return { before, afterCalls: window.__cfg.cardsCalls, rr, after: window.__snap() };
    }""")
    check("S04-16", "[SEC-I04·경계⑥] refresh() 시작 시점에 세션 무효 → 비동기 조회(loadCards) 자체 시작 안 함(cardsCalls 증가 0) · auth_invalid · 새우 0",
          r["rr"].get("ok") is False and r["rr"].get("reason") == "auth_invalid" and r["afterCalls"] == r["before"]
          and _check_blocked(r["after"], "pre_start"), r)

    # S04-17 — copy 시작 전에 이미 세션 무효 → 재검증 조회 자체를 시작하지 않는다
    mount(p, old, {"sessionMode": "host"})
    p.locator('[data-mg-action="preview"]').click()
    p.wait_for_timeout(60)
    r = p.evaluate("""async () => {
      const before = window.__cfg.cardsCalls;
      window.__cfg.hostSessionKind = 'userIdNull';
      window.__cfg.cards = 'throw';
      const cp = await window.__view.copy();
      return { before, afterCalls: window.__cfg.cardsCalls, cp, after: window.__snap() };
    }""")
    a = r["after"]
    check("S04-17", "[SEC-I04·경계⑥⑦] copy() 시작 시점에 세션 무효 → 재검증 조회(loadCards) 시작 안 함 · auth_invalid · 클립보드 0 · 대화상자 0 · guide null · 새우 0",
          r["cp"].get("ok") is False and r["cp"].get("reason") == "auth_invalid" and r["afterCalls"] == r["before"]
          and a["clipWrites"] == 0 and a["dialogs"] == 0 and a["guideNull"] and a["sections"] == 0 and not a["hasShrimp"], r)

    if errs:
        print("  page errors(SEC-I04):", errs[:3])
    ctx.close()
    return len(errs)


# ============================================================
# C. SEC-I02 — 서버 커넥터 세션 계약 (실제 v3 앱 부트 · 스텁 커넥터)
# ============================================================
def boot_app_page(ctx, errs, variant):
    p = ctx.new_page()
    p.on("pageerror", lambda e: errs.append(str(e)[:200]))
    p.goto(BASE + "/v3/index.html?variant=" + variant)
    p.wait_for_function("window.__tc3Ready === true || window.__tc3Error", timeout=15000)
    p.wait_for_timeout(150)
    return p


def app_state(p):
    return p.evaluate("""() => ({
      mode: window.__tc3App ? window.__tc3App.state.mode : null,
      loggedOutBox: document.querySelectorAll('#root [data-logged-out="true"]').length,
      rootText: (document.getElementById('root').innerText || '').slice(0, 400),
      hostSession: window.__tc3App ? window.__tc3App.host.session() : null,
      sessionValid: window.__tc3App ? window.__tc3App.sessionValid() : null,
      signals: window.__tc3App ? window.__tc3App.host.flags.cardColorSource : null,
      protectedName: (document.getElementById('root').innerText || '').indexOf('가상나') >= 0,
      protectedMemo: (document.getElementById('root').innerText || '').indexOf('나만의 비밀 메모 777') >= 0
    })""")


def run_sec_i02_app(browser):
    print("\n== C. SEC-I02 — 서버 커넥터 세션 계약 (conn.session 필수 · 형식·만료·오래된 객체 · SIGNED_OUT 누락 · 뷰어 불일치)")
    errs = []
    ctx = new_context(browser)

    # ② conn.session 미제공 → fail-closed (seed[0] 폴백 금지)
    p = boot_app_page(ctx, errs, "no_session")
    s = app_state(p)
    check("S02-01", "[SEC-I02·경계②] conn.session 없는 서버 커넥터 → boot 로그아웃 화면 · 보호 DOM 0(가상나·메모 0) · host.session() userId null · sessionValid false",
          s["mode"] == "loggedOut" and s["loggedOutBox"] == 1 and not s["protectedName"] and not s["protectedMemo"]
          and (s["hostSession"] or {}).get("userId") is None and s["sessionValid"] is False, s)
    # 로그아웃 상태에서 라우팅도 차단
    if p.evaluate("window.__tc3App ? 1 : 0") == 1:
        rr = p.evaluate("async () => { await window.__tc3App.show('card', {}); return window.__tc3App.state.mode; }")
    else:
        rr = s["mode"]
    check("S02-02", "[SEC-I02·경계②] conn.session 없는 커넥터에서 로그아웃 화면 유지 — show('card') 호출도 loggedOut 유지(보호 화면 진입 0)",
          rr == "loggedOut", rr)
    p.close()

    # ③ 잘못된 형식·예외·Promise·만료·정적 객체 등 — 모두 fail-closed
    variants = [
        ("session_null", "conn.session() → null"),
        ("session_undefined", "conn.session() → undefined"),
        ("session_promise", "conn.session() → Promise(thenable)"),
        ("session_throw", "conn.session() throw"),
        ("session_primitive", "conn.session() → 'u-me' 원시값"),
        ("session_empty_obj", "conn.session() → {} 빈 객체"),
        ("session_no_userId", "conn.session() → {isPermanent:true} userId 누락"),
        ("session_empty_userId", "conn.session() → {userId:'   '} 빈 문자열"),
        ("session_userId_null", "conn.session() → {userId:null} 로그아웃 스냅샷"),
        ("session_expired_time", "conn.session() → expiresAt 과거(만료)"),
        ("session_revoked", "conn.session() → revoked:true"),
        ("static_obj", "conn.session = 정적 객체 {userId} (만료 시각 없음 — 캐시된 세션)"),
        ("static_expired", "conn.session = 정적 객체 + expiresAt 과거"),
        ("session_viewer_mismatch", "conn.session userId 'u-other' ≠ viewer 'u-me'"),
        ("no_viewer", "conn.viewer 없음"),
        ("connect_throws", "serverFactory.connect() throw"),
    ]
    for i, (v, desc) in enumerate(variants, start=1):
        p = boot_app_page(ctx, errs, v)
        s = app_state(p)
        ok = (s["mode"] == "loggedOut" and s["loggedOutBox"] == 1 and not s["protectedName"]
              and not s["protectedMemo"] and (s["hostSession"] or {}).get("userId") is None
              and s["sessionValid"] is False)
        check("S02-%02d" % (2 + i), "[SEC-I02·경계③④] %s → fail-closed(로그아웃 화면 · 보호 DOM 0 · host.session userId null · sessionValid false)" % desc, ok, s)
        p.close()

    # ⑪ 양성 대조 — 정상 커넥터(함수 반환 {userId:'u-me'}) → 정상 카드 화면
    p = boot_app_page(ctx, errs, "valid")
    s = app_state(p)
    check("S02-19", "[SEC-I02·경계⑪ 양성] 정상 커넥터(conn.session() → {userId:'u-me'} = viewer) → 내 명함 화면 · 보호 데이터 표시 · host.session userId 'u-me' · sessionValid true · cardColorSource 'server'",
          s["mode"] == "card" and s["protectedName"] and s["protectedMemo"] and s["loggedOutBox"] == 0
          and (s["hostSession"] or {}).get("userId") == "u-me" and s["sessionValid"] is True and s["signals"] == "server", s)

    # 정적 객체 + expiresAt 미래 → 신선도 확인 가능 → 유효
    p2 = boot_app_page(ctx, errs, "static_future")
    s2 = app_state(p2)
    check("S02-20", "[SEC-I02·경계③ 예외] 정적 세션 객체라도 expiresAt 가 미래로 명시 → 신선도 확인 가능 → 유효(정상 카드 화면)",
          s2["mode"] == "card" and s2["protectedName"] and s2["sessionValid"] is True, s2)
    p2.close()

    # ⑤ SIGNED_OUT 이벤트 누락 — 세션이 무효가 됐는데 onChange 이벤트를 안 보냄
    p.evaluate("() => { window.__sec.sessionState = { userId: null, isPermanent: false, handle: null }; }")
    p.evaluate("() => { document.dispatchEvent(new Event('visibilitychange')); }")
    p.wait_for_timeout(200)
    s = app_state(p)
    check("S02-21", "[SEC-I02·경계⑤] SIGNED_OUT 이벤트 누락 + 탭 복귀(visibilitychange) → sessionValid 실패 → 보호 DOM 제거 · 로그아웃 화면 · 메모 0",
          s["mode"] == "loggedOut" and s["loggedOutBox"] == 1 and not s["protectedName"] and not s["protectedMemo"], s)

    # 로그아웃 화면에서 다시 유효 세션으로 → resumeAfterLogout 으로 복귀 (정상 커넥터 기능 유지)
    p.evaluate("() => { window.__sec.sessionState = { userId: 'u-me', isPermanent: true, handle: 'me_h' }; }")
    p.wait_for_timeout(80)
    p.evaluate("() => window.__tc3App.resumeAfterLogout()")
    p.wait_for_timeout(400)
    s = app_state(p)
    check("S02-22", "[SEC-I02·경계⑪ 양성] 다시 시작(resumeAfterLogout) → 재연결 후 내 명함 화면 복귀(보호 데이터 표시 · mode card)",
          s["mode"] == "card" and s["protectedName"] and s["protectedMemo"] and s["loggedOutBox"] == 0 and s["sessionValid"] is True, s)

    # SIGNED_OUT 누락 2 — 이벤트 없이 세션 null 후 라우팅(show) 시도 → 차단
    p.evaluate("() => { window.__sec.sessionState = { userId: null }; }")
    p.evaluate("async () => { await window.__tc3App.show('card', {}); }")
    p.wait_for_timeout(150)
    s = app_state(p)
    check("S02-23", "[SEC-I02·경계⑤] SIGNED_OUT 이벤트 누락 + 보호 라우트 진입 시도(show('card')) → sessionValid 실패로 차단 · 로그아웃 화면 · 보호 DOM 0",
          s["mode"] == "loggedOut" and not s["protectedName"] and not s["protectedMemo"] and s["loggedOutBox"] == 1, s)

    # SIGNED_OUT 누락 3 — 세션 null 후 online / BFCache(pageshow persisted) → 즉시 제거
    p.evaluate("() => { window.__sec.sessionState = { userId: 'u-me', isPermanent: true, handle: 'me_h' }; }")
    p.evaluate("() => window.__tc3App.resumeAfterLogout()")
    p.wait_for_timeout(350)
    before = app_state(p)
    p.evaluate("() => { window.__sec.sessionState = { userId: null }; window.dispatchEvent(new Event('online')); }")
    p.wait_for_timeout(200)
    after1 = app_state(p)
    p.evaluate("() => { window.__sec.sessionState = { userId: 'u-me', isPermanent: true, handle: 'me_h' }; }")
    p.evaluate("() => window.__tc3App.resumeAfterLogout()")
    p.wait_for_timeout(350)
    p.evaluate("() => { window.__sec.sessionState = { userId: null }; window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted: true })); }")
    p.wait_for_timeout(200)
    after2 = app_state(p)
    check("S02-24", "[SEC-I02·경계⑤] SIGNED_OUT 이벤트 누락 + online 재연결 · BFCache(pageshow persisted) → sessionValid 실패로 보호 DOM 제거 · 로그아웃 화면",
          before["protectedName"] and after1["mode"] == "loggedOut" and not after1["protectedName"]
          and after2["mode"] == "loggedOut" and not after2["protectedName"], (before["mode"], after1["mode"], after2["mode"]))

    # ⑤ SIGNED_OUT 이벤트가 정상 도착하는 경우 — 기존 기능 유지(보호 DOM 즉시 제거)
    p.evaluate("() => { window.__sec.sessionState = { userId: 'u-me', isPermanent: true, handle: 'me_h' }; }")
    p.evaluate("() => window.__tc3App.resumeAfterLogout()")
    p.wait_for_timeout(350)
    before = app_state(p)
    p.evaluate("""() => { window.__sec.sessionState = { userId: null }; (window.__sec.callbacks || []).slice().forEach(function (cb) { try { cb('SIGNED_OUT', {}); } catch (e) {} }); }""")
    p.wait_for_timeout(200)
    after = app_state(p)
    check("S02-25", "[SEC-I02·경계⑤] SIGNED_OUT 이벤트 정상 도착 → 보호 DOM 즉시 제거 · 로그아웃 화면 (기존 Stage 5.5 기능 유지)",
          before["mode"] == "card" and after["mode"] == "loggedOut" and not after["protectedName"] and after["loggedOutBox"] == 1, (before["mode"], after["mode"]))
    p.close()

    # ④ 앱 수준: 세션 사용자가 뷰어와 다르게 바뀜(이벤트 없음) → 다음 확인에서 차단
    p = boot_app_page(ctx, errs, "valid")
    p.evaluate("() => { window.__sec.sessionState = { userId: 'u-other', isPermanent: true, handle: 'x' }; window.dispatchEvent(new Event('online')); }")
    p.wait_for_timeout(200)
    s = app_state(p)
    check("S02-26", "[SEC-I02·경계④] 앱 수준 사용자 변경(세션 userId 'u-other' ≠ 뷰어 'u-me', 이벤트 없음) + online → sessionValid 불일치 실패 → 보호 DOM 제거 · 로그아웃",
          s["mode"] == "loggedOut" and not s["protectedName"] and s["loggedOutBox"] == 1, s)
    p.close()

    if errs:
        print("  page errors(SEC-I02):", errs[:5])
    ctx.close()
    return len(errs)


# ============================================================
# D. SEC-I03 — room-view 마운트 경유 데모 판정 분리 · 서버 모드 플래그 오설정
# ============================================================
def run_sec_i03_roomview(browser):
    print("\n== D. SEC-I03 — 데모 판정 분리(room-view 마운트 경유) · 서버 모드 mock-local-cache 플래그 오설정")
    ctx = new_context(browser)
    errs = []
    p = ctx.new_page()
    p.on("pageerror", lambda e: errs.append(str(e)[:200]))
    p.goto(BASE + "/__sec_roomview.html")
    p.wait_for_function("window.__mountRoomView !== undefined", timeout=10000)

    def go_menu_guide():
        p.locator('[data-room-tab="taste"]').click()
        p.wait_for_timeout(160)
        p.locator('[data-taste-view="menu-guide"]').click()
        p.wait_for_timeout(260)

    def guide_snap():
        return p.evaluate("""() => {
          const g = window.__lastGuide; const st = g ? g.getState() : null;
          const txt = document.getElementById('room').innerText || '';
          return { mounts: window.__mgMounts.slice(), guideNull: g ? g.getGuide() === null : null,
                   error: st ? st.error : null, sections: document.querySelectorAll('[data-mg-section]').length,
                   hasShrimp: (txt + ' ' + (document.body.innerText || '')).indexOf('새우') >= 0,
                   errPanel: !!document.querySelector('[data-mg-error]'),
                   errKind: (document.querySelector('[data-mg-error]') || { getAttribute: function () { return null; } }).getAttribute('data-mg-error') };
        }""")

    # ⑨⑧ 서버 모드(비목업 어댑터) + host.flags.cardColorSource='mock-local-cache' 오설정
    p.evaluate("() => window.__mountRoomView({ flag: 'mock-local-cache', adapterIsMock: undefined })")
    go_menu_guide()
    s = guide_snap()
    first = s["mounts"][0] if s["mounts"] else {}
    check("S03-01", "[SEC-I03·경계⑧⑨] 실제 room-view 마운트 경유 서버 모드(비목업 어댑터) — host.flags.cardColorSource='mock-local-cache' 오설정이어도 demoMode===false(엄격 불리언 isMock 미표시) · 세션·모임 조회가 정상 → 정상 가이드(섹션>0·새우)",
          len(s["mounts"]) == 1 and first.get("demoMode") is False and first.get("adapterIsMock") is None
          and first.get("hasHostSession") is True and first.get("viewer") == "u-me"
          and s["error"] is None and s["sections"] > 0 and s["hasShrimp"], (first, s))

    # 같은 오설정 상태에서 서버 어댑터의 모임 조회 수단이 사라지면 → 데모 폴백이 열리지 않고 실인증 fail-closed
    r = p.evaluate("""async () => {
      var ad = window.__lastGuideOpts.adapter;
      try { delete ad.gatherings; } catch (e) { ad.gatherings = undefined; }
      return await window.__lastGuide.refresh();
    }""")
    s = guide_snap()
    check("S03-02", "[SEC-I03·경계⑨] 같은 mock-local-cache 오설정 서버 모드에서 최신 모임 조회 수단 제거 후 재조회 → 데모 폴백 미개방 · 실인증 fail-closed(refresh auth_invalid · error auth · guide null · 섹션 0 · 새우 0)",
          r.get("ok") is False and r.get("reason") == "auth_invalid" and s["error"] == "auth"
          and s["guideNull"] is True and s["sections"] == 0 and not s["hasShrimp"], (r, s))

    # ⑩ 양성 대조 — 목업 어댑터(isMock === true) → demoMode true
    p.evaluate("() => window.__mountRoomView({ flag: 'server', hardcodedMock: true })")
    go_menu_guide()
    s = guide_snap()
    first = s["mounts"][0] if s["mounts"] else {}
    check("S03-03", "[SEC-I03·경계⑩ 양성] 실제 room-view 마운트 경유 — 검수용 목업 어댑터(isMock===true) → demoMode===true 로 마운트 · 정상 가이드",
          len(s["mounts"]) == 1 and first.get("demoMode") is True and first.get("adapterIsMock") is True
          and s["error"] is None and s["sections"] > 0, (first, s))

    # 형식 오류 isMock('true' 문자열) + 'mock-local-cache' 오설정 → demoMode false
    p.evaluate("() => window.__mountRoomView({ flag: 'mock-local-cache', adapterIsMock: 'true' })")
    go_menu_guide()
    s = guide_snap()
    first = s["mounts"][0] if s["mounts"] else {}
    check("S03-04", "[SEC-I03·경계⑨] 어댑터 isMock 이 문자열 'true'(형식 오류) + host.flags.cardColorSource='mock-local-cache' → demoMode===false · 서버 모드 strict",
          len(s["mounts"]) == 1 and first.get("demoMode") is False and first.get("adapterIsMock") == "true"
          and s["error"] is None and s["sections"] > 0, (first, s))

    # 서버 모드 + 세션 무효(host.session userId null) → room-view 경유 가이드도 auth fail-closed
    p.evaluate("() => window.__mountRoomView({ flag: 'mock-local-cache', session: { userId: null, isPermanent: false, handle: null } })")
    go_menu_guide()
    s = guide_snap()
    check("S03-05", "[SEC-I03·경계⑧] room-view 경유 서버 모드(플래그 오설정 유지) + host.session userId null → 가이드 auth fail-closed(error auth·guide null·섹션 0·새우 0)",
          s["error"] == "auth" and s["guideNull"] is True and s["sections"] == 0 and not s["hasShrimp"], s)

    # 목업 어댑터라도 host.session 이 무효면 fail-closed (데모 표시가 세션 검증을 대체하지 않는다)
    p.evaluate("() => window.__mountRoomView({ flag: 'server', hardcodedMock: true, session: { userId: null, isPermanent: false, handle: null } })")
    go_menu_guide()
    s = guide_snap()
    check("S03-06", "[SEC-I03] 목업 어댑터(isMock true)라도 host.session 이 무효면 가이드 auth fail-closed — 데모 표시가 세션 검증을 대체하지 않는다",
          s["error"] == "auth" and s["guideNull"] is True and s["sections"] == 0 and not s["hasShrimp"], s)

    if errs:
        print("  page errors(SEC-I03):", errs[:3])
    ctx.close()
    return len(errs)


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        e1 = run_sec_i01_view(browser)
        e2 = run_sec_i04_async(browser)
        e3 = run_sec_i02_app(browser)
        e4 = run_sec_i03_roomview(browser)
        browser.close()
    if e1 or e2 or e3 or e4:
        print("  page error totals:", e1, e2, e3, e4)
    passed = sum(1 for r in RESULTS if r["ok"])
    failed = len(RESULTS) - passed
    print("\n" + "=" * 64)
    print("SEC-I01~04 브라우저 테스트: 통과 %d · 실패 %d" % (passed, failed))
    print("=" * 64)
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump({"passed": passed, "failed": failed, "results": RESULTS}, fh, ensure_ascii=False, indent=2)
    return 1 if failed or e1 or e2 or e3 or e4 else 0


if __name__ == "__main__":
    sys.exit(main())
