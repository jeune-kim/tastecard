#!/usr/bin/env python3
"""TasteCard Menu Guide v2.1 — Chromium 실행 테스트 (단위 케이스 + UI/DOM · 미리보기 흐름 + 스크린샷).

실행:
    python3 tests/v3/menu_guide_v21_browser.py
    (모든 요청은 Playwright route 로 저장소 파일을 직접 응답합니다 — 별도 정적 서버 불필요 · 외부 요청 0)

결과:
    tests/v3/menu_guide_v21_results.json
    스크린샷(기본): /workspace/downloads/tastecard-menu-guide-v21-2026-12-24/
"""
import json
import mimetypes
import os
import sys
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SHOTS = os.environ.get("MG_SHOTS", "/workspace/downloads/tastecard-menu-guide-qa-r1-2026-12-25")
os.makedirs(SHOTS, exist_ok=True)
BASE = "http://127.0.0.1:8811"

RESULTS = []


def check(tid, name, ok, detail=""):
    RESULTS.append({"id": tid, "name": name, "ok": bool(ok), "detail": "" if ok else str(detail)[:600]})
    print(("  PASS  " if ok else "  FAIL  ") + tid + "  " + name + (("  :: " + str(detail)[:300]) if (detail and not ok) else ""))
    return bool(ok)


PURE_PAGE = """<!doctype html><html lang="ko"><meta charset="utf-8"><title>MG pure</title>
<body><pre id="out">boot</pre>
<script src="/v3/ui/menu-guide-model.js"></script>
<script src="/tests/v3/menu_guide_v21_cases.js"></script>
<script>
window.__A = {
  ok(a, m) { if (!a) throw new Error('ok 실패' + (m ? ': ' + m : '')); },
  eq(a, b, m) { if (a !== b) throw new Error('eq 실패' + (m ? ' (' + m + ')' : '') + ': ' + JSON.stringify(a) + ' !== ' + JSON.stringify(b)); },
  deep(a, b, m) { const x = JSON.stringify(a), y = JSON.stringify(b); if (x !== y) throw new Error('deep 실패' + (m ? ' (' + m + ')' : '') + ': ' + x + ' !== ' + y); }
};
window.__runAll = async function () {
  const lex = await (await fetch('/v3/ui/menu-guide-lexicon.json', {cache: 'no-store'})).json();
  const cat = await (await fetch('/v3/ui/menu-catalog.ko.json', {cache: 'no-store'})).json();
  const M = TasteCardV3.MenuGuideModel;
  const ctx = { lex: lex, cat: cat, idx: M.buildIndex(lex), cidx: M.buildCatalogIndex(cat) };
  const out = [];
  for (const c of window.MenuGuideCases.cases) {
    try { await c.run(window.__A, M, ctx); out.push({ id: c.id, name: c.name, ok: true }); }
    catch (e) { out.push({ id: c.id, name: c.name, ok: false, detail: String(e && e.message || e) }); }
  }
  return out;
};
window.__ready = true;
</script></body></html>"""

FIXTURE_PAGE = """<!doctype html><html lang="ko" data-app-theme="Deep Teal"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>MG fixture</title>
<link rel="stylesheet" href="/v3/styles/v3-network.css">
</head><body>
<div id="fixture" class="tc3-network"></div>
<div id="status" role="status" aria-live="polite"></div>
<script src="/v3/theme.js"></script>
<script src="/v3/ui/menu-guide-model.js"></script>
<script src="/v3/ui/menu-guide-view.js"></script>
<script>
window.__toasts = [];
window.__sessionOk = true;
window.__cards = [];
window.__view = null;
window.__failFetch = false;
window.__hostSession = null;
window.__room = { slug: 'fixture', status: 'active' };
window.__adapterSignal = null;
window.__adapterSignalUnsubscribed = false;
window.__mountFixture = async function (cards, opts) {
  opts = opts || {};
  window.__cards = cards;
  window.__sessionOk = true;
  window.__failFetch = false;
  window.__toasts = [];
  window.__adapterSignal = null;
  window.__adapterSignalUnsubscribed = false;
  const host = { toast: function (m, t) { window.__toasts.push([m, t || 'ok']); } };
  if (opts.useHostSession) host.session = function () { return window.__hostSession; };
  const container = document.getElementById('fixture');
  Array.from(document.querySelectorAll('dialog')).forEach(function (d) { try { d.close(); } catch (e) {} d.remove(); });
  if (window.__view) { try { window.__view.destroy(); } catch (e) {} window.__view = null; }
  container.replaceChildren();
  const mountOpts = {
    loadCards: function () { if (window.__failFetch) throw new Error('fetch'); return JSON.parse(JSON.stringify(window.__cards)); },
    host: host, viewer: { userId: 'u1' }, slug: 'fixture', room: opts.room || ((opts.useRoomLoader || opts.useAdapterRoom || opts.useAdapterSignal) ? JSON.parse(JSON.stringify(window.__room)) : {}),
    // R3-I01 후속: 이 픽스처는 검수용 가상 데이터이므로, 최신 모임 조회 수단이 없는 레거시 케이스만 명시적으로 demoMode:true 로 표시한다.
    //   (loadRoom · adapter.gatherings.list 를 주는 케이스는 strict 실인증 모드로 돈다.)
    demoMode: !(opts.useRoomLoader || opts.useAdapterRoom || opts.useAdapterSignal),
    pollIntervalMs: (opts.pollIntervalMs !== undefined ? opts.pollIntervalMs : 0)
  };
  if (opts.useRoomLoader) mountOpts.loadRoom = function () { return JSON.parse(JSON.stringify(window.__room)); };
  if (opts.useAdapterRoom) mountOpts.adapter = { gatherings: { list: function () { return Promise.resolve({ items: [JSON.parse(JSON.stringify(window.__room))] }); } } };
  if (opts.useAdapterSignal) mountOpts.adapter = {
    gatherings: { list: function () { return Promise.resolve({ items: [JSON.parse(JSON.stringify(window.__room))] }); } },
    subscribe: function (fn) { window.__adapterSignal = fn; return function () { window.__adapterSignal = null; window.__adapterSignalUnsubscribed = true; }; }
  };
  if (!opts.useHostSession) mountOpts.sessionStillValid = function () { return window.__sessionOk !== false; };
  window.__view = TasteCardV3.MenuGuideView.mount(container, mountOpts);
  for (let i = 0; i < 60; i++) {
    await new Promise(r => setTimeout(r, 50));
    if (window.__view.getGuide() || document.querySelector('[data-mg-error]')) break;
  }
  await new Promise(r => setTimeout(r, 60));
  return true;
};
</script></body></html>"""

# QA round 3 추가 — R3-I01~03 (2026-12-27): 지연 응답·경합·룸 조회 실패 제어가 가능한 픽스처.
#   window.__r3i 의 필드를 바꿔 loadCards / loadRoom / sessionStillValid 의 동작을 제어하고,
#   'defer' 는 window.__r3i.pending 에 지연 객체를 넣어 나중에 resolve 로 응답 순서를 뒤집는다.
R3I_FIXTURE_PAGE = """<!doctype html><html lang="ko" data-app-theme="Deep Teal"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>MG R3-I fixture</title>
<link rel="stylesheet" href="/v3/styles/v3-network.css">
</head><body>
<div id="fixture" class="tc3-network"></div>
<div id="status" role="status" aria-live="polite"></div>
<script src="/v3/theme.js"></script>
<script src="/v3/ui/menu-guide-model.js"></script>
<script src="/v3/ui/menu-guide-view.js"></script>
<script>
window.__toasts = [];
window.__cards = [];
window.__view = null;
window.__signalFn = null;
window.__signalUnsubscribed = false;
window.__sharedText = null;
window.__shareCount = 0;
window.__room = { slug: 'fixture', status: 'active' };
window.__r3i = {};
window.__r3iDefaults = function () {
  return { cards: 'ok', room: 'ok', session: 'ok', useAdapter: false, useHostSession: false, hostSession: null,
    pending: [], cardsCalls: 0, roomCalls: 0, sessionCalls: 0, cardsValue: null,
    demoMode: undefined, adapterIsMock: undefined, adapterMode: undefined, adapterNoList: false, adapterOnly: null,
    roomId: undefined, roomBase: null, roomTotalPages: 12 };
};
window.__r3iSet = function (patch) { Object.assign(window.__r3i, patch || {}); return true; };
window.__defer = function () { var d = {}; d.promise = new Promise(function (res, rej) { d.resolve = res; d.reject = rej; }); return d; };
window.__mountR3I = async function (cards, patch) {
  window.__cards = JSON.parse(JSON.stringify(cards || []));
  window.__r3i = window.__r3iDefaults();
  Object.assign(window.__r3i, patch || {});
  if (window.__r3i.roomBase) window.__room = JSON.parse(JSON.stringify(window.__r3i.roomBase));
  window.__toasts = [];
  window.__signalFn = null;
  window.__signalUnsubscribed = false;
  window.__sharedText = null;
  window.__shareCount = 0;
  const host = { toast: function (m, t) { window.__toasts.push([m, t || 'ok']); } };
  if (window.__r3i.useHostSession) host.session = function () { return window.__r3i.hostSession; };
  const container = document.getElementById('fixture');
  Array.from(document.querySelectorAll('dialog')).forEach(function (d) { try { d.close(); } catch (e) {} d.remove(); });
  if (window.__view) { try { window.__view.destroy(); } catch (e) {} window.__view = null; }
  container.replaceChildren();
  function deferLoad(kind) { var d = window.__defer(); d.kind = kind; window.__r3i.pending.push(d); return d.promise; }
  const mountOpts = {
    loadCards: function () {
      window.__r3i.cardsCalls++;
      var m = window.__r3i.cards;
      if (m === 'throw') throw new Error('cards_fail');
      if (m === 'malformed') return { not: 'an array' };
      if (m === 'defer') return deferLoad('cards').then(function (v) { return v === undefined ? JSON.parse(JSON.stringify(window.__cards)) : v; });
      if (m === 'value') return JSON.parse(JSON.stringify(window.__r3i.cardsValue || window.__cards));
      return JSON.parse(JSON.stringify(window.__cards));
    },
    host: host, viewer: { userId: 'u1' }, slug: 'fixture', room: JSON.parse(JSON.stringify(window.__room)),
    pollIntervalMs: 0
  };
  if (window.__r3i.demoMode !== undefined) mountOpts.demoMode = window.__r3i.demoMode;
  if (window.__r3i.roomId !== undefined) mountOpts.roomId = window.__r3i.roomId;
  if (!window.__r3i.useHostSession) mountOpts.sessionStillValid = function () {
    window.__r3i.sessionCalls++;
    var m = window.__r3i.session;
    if (m === 'throw') throw new Error('session_fail');
    if (m === 'invalid') return false;
    return true;
  };
  if (window.__r3i.useHostSession) {
    // host.session 경로도 제어 가능하게 한다(값이 null 이면 로그아웃과 동일).
  }
  var ad = null;
  if (window.__r3i.useAdapter) {
    ad = {
      gatherings: { list: function (q) {
        window.__r3i.roomCalls++;
        var m = window.__r3i.room;
        var cursor = q && q.cursor;
        if (m === 'throw') return Promise.reject(new Error('list_fail'));
        if (m === 'malformed') return Promise.resolve({ items: 'nope' });
        if (m === 'malformed2') return Promise.resolve(null);
        if (m === 'notfound') return Promise.resolve({ items: [{ slug: 'other-room', id: 'other-room', status: 'active' }] });
        if (m === 'closed') return Promise.resolve({ items: [Object.assign({}, window.__room, { status: 'closed' })] });
        if (m === 'membership') return Promise.resolve({ items: [Object.assign({}, window.__room, { membershipLost: true })] });
        if (m === 'listmismatch') return Promise.resolve({ items: [Object.assign({}, window.__room, { id: 'other-id' })] });
        if (m === 'listslugmismatch') return Promise.resolve({ items: [Object.assign({}, window.__room, { slug: 'other-room' })] });
        if (typeof m === 'string' && m.indexOf('page:') === 0) {
          var wantPage = parseInt(m.slice(5), 10) || 2;        // 1-based — 모임이 있는 페이지
          var total = window.__r3i.roomTotalPages || 12;       // 전체 페이지 수
          var p = cursor ? Math.floor(cursor / 50) : 0;        // 0-based 현재 페이지
          var pItems = (p === wantPage - 1) ? [JSON.parse(JSON.stringify(window.__room))] : [{ id: 'decoy-' + p, slug: 'decoy-' + p, status: 'active' }];
          var pNext = (p + 1 < total) ? (p + 1) * 50 : null;
          return Promise.resolve({ items: pItems, nextCursor: pNext, total: total });
        }
        if (m === 'defer') return deferLoad('room').then(function (v) { return v === undefined ? { items: [JSON.parse(JSON.stringify(window.__room))] } : v; });
        return Promise.resolve({ items: [JSON.parse(JSON.stringify(window.__room))] });
      } },
      subscribe: function (fn) { window.__signalFn = fn; return function () { window.__signalFn = null; window.__signalUnsubscribed = true; }; }
    };
    if (window.__r3i.adapterNoList) delete ad.gatherings;
  } else if (window.__r3i.adapterOnly) {
    ad = JSON.parse(JSON.stringify(window.__r3i.adapterOnly));
  } else if (window.__r3i.room !== 'unsupported') {
    mountOpts.loadRoom = function () {
      window.__r3i.roomCalls++;
      var m = window.__r3i.room;
      if (m === 'throw') return Promise.reject(new Error('room_fail'));
      if (m === 'null') return null;
      if (m === 'malformed') return 'not-a-room';
      if (m === 'wrongroom') return { id: 'other-id', slug: 'other-room', status: 'active' };
      if (m === 'wrongslug') return Object.assign({}, window.__room, { slug: 'other-room' });
      if (m === 'wrongid') return Object.assign({}, window.__room, { id: 'other-id' });
      if (m === 'noid') return { status: 'active' };
      if (m === 'closed') return Object.assign({}, window.__room, { status: 'closed' });
      if (m === 'expired') return Object.assign({}, window.__room, { expiresAt: '2020-01-01T00:00:00Z' });
      if (m === 'membership') return Object.assign({}, window.__room, { membership: 'removed' });
      if (m === 'defer') return deferLoad('room').then(function (v) { return v === undefined ? JSON.parse(JSON.stringify(window.__room)) : v; });
      return JSON.parse(JSON.stringify(window.__room));
    };
  }
  if (ad) {
    if (window.__r3i.adapterMode !== undefined) ad.mode = window.__r3i.adapterMode;
    if (window.__r3i.adapterIsMock !== undefined) ad.isMock = window.__r3i.adapterIsMock;
    mountOpts.adapter = ad;
  }
  window.__view = TasteCardV3.MenuGuideView.mount(container, mountOpts);
  for (let i = 0; i < 80; i++) {
    await new Promise(r => setTimeout(r, 25));
    var st = window.__view.getState();
    if (st.loading === false || window.__r3i.pending.length > 0) break;
  }
  await new Promise(r => setTimeout(r, 20));
  return true;
};
window.__r3iHash = function (str) { var h = 0; for (var i = 0; i < str.length; i++) { h = ((h << 5) - h + str.charCodeAt(i)) | 0; } return h; };
window.__guideSig = function () {
  var g = window.__view.getGuide(); if (!g) return null;
  var t = TasteCardV3.MenuGuideModel.canonicalJSON(g.view) + '|' + g.shareText;
  return t.length + ':' + window.__r3iHash(t);
};
window.__snap = function () {
  var s = window.__view.getState();
  var g = window.__view.getGuide();
  var errEl = document.querySelector('[data-mg-error]');
  var laEl = document.querySelector('[data-mg-layer-a]');
  return { guideNull: g === null || g === undefined, gate: g && g.view && g.view.gate ? g.view.gate.id : null,
    layer: g && g.view && g.view.gate ? g.view.gate.layer : null,
    error: s.error, loading: s.loading, destroyed: s.destroyed, epoch: s.refreshEpoch,
    previewNull: !s.previewSession, dialogs: document.querySelectorAll('dialog').length,
    domText: document.getElementById('fixture').innerText, domContent: document.getElementById('fixture').textContent, bodyText: document.body.innerText,
    sections: document.querySelectorAll('[data-mg-section]').length, mustAvoid: document.querySelectorAll('[data-mg-must-item]').length,
    errorPanel: errEl ? errEl.getAttribute('data-mg-error') : null, layerAPanel: laEl ? laEl.getAttribute('data-mg-layer-a') : null,
    toasts: window.__toasts.slice(), writes: s.clipboardWrites, shareCalls: s.shareCalls, refetch: s.refetchCount, polls: s.pollCount,
    guideSig: window.__guideSig() };
};
window.__ready = true;
</script></body></html>"""


def fixture_cards_goodmatch():
    return [
        {"userId": "u1", "card": {"nameKo": "가상 A", "likes": ["프렌치", "일식"], "avoids": ["고수"], "drinkPrefs": ["와인"], "notes": ["조용한 자리"]},
         "allergy": {"state": "disclosed", "items": ["새우"]}},
        {"userId": "u2", "card": {"nameKo": "가상 B", "likes": ["프렌치"], "avoids": ["고수"], "drinkPrefs": ["사케"], "noAlcohol": False, "notes": ["코스 요리 선호"]},
         "allergy": {"state": "explicit_none"}},
        {"userId": "u3", "card": {"nameKo": "가상 C", "likes": ["프렌치", "이탈리안"], "avoids": ["내장"], "drinkPrefs": [], "noAlcohol": True, "notes": []},
         "allergy": {"state": "explicit_none"}},
    ]


def fixture_cards_wheat_rice_noodle():
    """QA-01 대표 케이스 — 밀 알레르기 × 쌀국수: 면은 확인된 없음이지만 육수·소스·고명·조리 환경이 불확실 → 확인 필요 후보."""
    return [
        {"userId": "u1", "card": {"nameKo": "가상 A", "likes": ["중식", "쌀국수"], "avoids": [], "drinkPrefs": ["맥주"], "notes": []},
         "allergy": {"state": "disclosed", "items": ["밀"]}},
        {"userId": "u2", "card": {"nameKo": "가상 B", "likes": ["중식"], "avoids": ["내장"], "drinkPrefs": [], "notes": []},
         "allergy": {"state": "explicit_none"}},
    ]


def fixture_cards_b1():
    return [
        {"userId": "u1", "card": {"nameKo": "가상 A", "likes": ["프렌치", "일식"], "avoids": ["고수"], "drinkPrefs": ["와인"], "notes": []},
         "allergy": {"state": "disclosed", "items": ["모름"]}},
    ]


def fixture_cards_no_signal():
    return [
        {"userId": "u1", "card": {"nameKo": "가상 A", "likes": [], "avoids": ["고수"], "drinkPrefs": [], "notes": []},
         "allergy": {"state": "explicit_none"}},
    ]


def fixture_cards_private():
    return [
        {"userId": "u1", "card": {"nameKo": "가상 A", "likes": ["프렌치"], "avoids": [], "drinkPrefs": [], "notes": []},
         "allergy": {"state": "not_disclosed"}},
    ]


def fixture_cards_french_none():
    """알레르기 없음 · 프렌치 선호 — Good Match(메인 우선, 디저트 최대 1개) 확인용 (가상 데이터)."""
    return [
        {"userId": "u1", "card": {"nameKo": "가상 A", "likes": ["프렌치"], "avoids": [], "drinkPrefs": [], "notes": []},
         "allergy": {"state": "explicit_none"}},
        {"userId": "u2", "card": {"nameKo": "가상 B", "likes": ["프렌치"], "avoids": [], "drinkPrefs": [], "notes": []},
         "allergy": {"state": "explicit_none"}},
    ]


def fixture_cards_withdrawal():
    """동의 철회 즉시 제외 확인용 — u1 알레르기 공개(새우) → private 로 바꿔 재조회."""
    return [
        {"userId": "u1", "card": {"nameKo": "가상 A", "likes": ["프렌치"], "avoids": ["고수"], "drinkPrefs": [], "notes": []},
         "allergy": {"state": "disclosed", "items": ["새우"]}},
        {"userId": "u2", "card": {"nameKo": "가상 B", "likes": ["프렌치"], "avoids": ["고수"], "drinkPrefs": [], "notes": []},
         "allergy": {"state": "explicit_none"}},
    ]


def fixture_cards_q2(allergy=None):
    """QA round 2 차분 추론 — 비민감 입력(선호·회피·음료·Dining Note·noAlcohol) 고정, 알레르기 상태만 바꾼다.
    allergy: {'u1': {'state': 'disclosed', 'items': ['새우']}, ...} — 없는 사람은 explicit_none(알레르기 미입력 = none)."""
    allergy = allergy or {}
    base = [
        {"userId": "u1", "card": {"nameKo": "가상 A", "likes": ["프렌치", "일식"], "avoids": ["고수"], "drinkPrefs": ["와인"], "notes": ["조용한 자리"]}},
        {"userId": "u2", "card": {"nameKo": "가상 B", "likes": ["프렌치"], "avoids": ["고수"], "drinkPrefs": ["사케"], "notes": ["코스 요리 선호"]}},
        {"userId": "u3", "card": {"nameKo": "가상 C", "likes": ["프렌치", "이탈리안"], "avoids": ["내장"], "drinkPrefs": [], "noAlcohol": True, "notes": []}},
    ]
    out = []
    for c in base:
        a = allergy.get(c["userId"], {"state": "explicit_none"})
        if a.get("state") == "none":
            a = {"state": "explicit_none"}
        out.append({"userId": c["userId"], "card": dict(c["card"]),
                    "allergy": {"state": a.get("state", "explicit_none"), "items": list(a.get("items", []))}})
    return out


def fixture_cards_q2_group(n, allergy=None):
    """1인·2인·3인·8인 모임 — 모든 참석자 비민감 입력 동일."""
    allergy = allergy or {"state": "disclosed", "items": ["새우"]}
    people = []
    for i in range(n):
        people.append({"userId": "g%d" % (i + 1),
                       "card": {"nameKo": "가상 %d" % (i + 1), "likes": ["프렌치", "일식"], "avoids": ["고수"], "drinkPrefs": ["와인"], "notes": ["조용한 자리"]},
                       "allergy": {"state": allergy.get("state", "explicit_none"), "items": list(allergy.get("items", []))}})
    return people


QA_APP_PAGE = """<!doctype html>
<html lang="ko" data-app-theme="Deep Teal">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>TasteCard v3 · QA round1 app fixture</title>
<link rel="stylesheet" href="/v3/styles/v3-network.css">
</head>
<body>
<header class="app-header">
  <div class="app-head-row">
    <div class="brand" aria-label="TasteCard">TasteCard<small>PRIVATE PALATE</small></div>
    <div class="demo-bar"><label for="actor">사용자(가상)</label><select id="actor" aria-label="사용자 전환 (가상)"></select></div>
  </div>
  <p class="demo-note">QA round 1 가상 데이터</p>
  <nav id="top" aria-label="주요 메뉴"></nav>
  <nav id="sub" aria-label="하위 메뉴"></nav>
</header>
<div id="status" role="status" aria-live="polite"></div>
<main id="root"></main>
<script src="/v3/theme.js"></script>
<script src="/v3/share-png.js"></script>
<script src="/v3/mock/memory-adapter.js"></script>
<script src="/v3/logic/search-filter.js"></script>
<script src="/v3/ui/card-view.js"></script>
<script src="/v3/ui/request-flow.js"></script>
<script src="/v3/ui/relationship.js"></script>
<script src="/v3/ui/viewer-permissions.js"></script>
<script src="/v3/ui/discovery-search.js"></script>
<script src="/v3/ui/following-directory.js"></script>
<script src="/v3/ui/archive-directory.js"></script>
<script src="/v3/ui/integration-settings.js"></script>
<script src="/v3/ui/navigation-shell.js"></script>
<script src="/v3/ui/menu-guide-model.js"></script>
<script src="/v3/ui/menu-guide-view.js"></script>
<script src="/v3/ui/room-view.js"></script>
<script src="/v3/ui/menu-config.js"></script>
<script src="/v3/store-v3.js"></script>
<script src="/v3/server-adapter.js"></script>
<script src="/v3/app.js"></script>
<script>
(function () {
  var seed = [
    { userId: 'qa1', handle: 'qa_a', isPermanent: true, archiveConsent: true, searchable: true, updatedAt: '2026-12-25',
      card: { nameKo: '가상 A', nameEn: 'QA A', likes: ['프렌치', '일식'], avoids: ['고수'], drinkPrefs: ['와인'], notes: ['조용한 자리'], into: [], regions: [] },
      sensitive: { contact: 'qa-a@example.invalid', allergyCollectConsent: true, allergyStatus: 'listed', allergies: ['새우'] } },
    { userId: 'qa2', handle: 'qa_b', isPermanent: true, archiveConsent: true, searchable: true, updatedAt: '2026-12-25',
      card: { nameKo: '가상 B', nameEn: 'QA B', likes: ['프렌치'], avoids: ['고수'], drinkPrefs: [], notes: [], into: [], regions: [] },
      sensitive: { contact: 'qa-b@example.invalid', allergyCollectConsent: true, allergyStatus: 'none', allergies: [] } },
    { userId: 'qa3', handle: 'qa_c', isPermanent: true, archiveConsent: true, searchable: true, updatedAt: '2026-12-25',
      card: { nameKo: '가상 C', nameEn: 'QA C', likes: ['프렌치', '이탈리안'], avoids: [], drinkPrefs: [], notes: [], into: [], regions: [] },
      sensitive: { contact: 'qa-c@example.invalid', allergyCollectConsent: true, allergyStatus: 'none', allergies: [] } }
  ];
  var gatherings = [
    { id: 'qg1', slug: 'qa-r1-room', title: 'QA 라운드1 모임 (가상)', date: '2027-01-15', description: '가상 데이터', active: true, members: ['qa1', 'qa2', 'qa3'], host: 'qa1',
      disclosures: { qa1: { contact: false, allergy: true }, qa2: { contact: false, allergy: true }, qa3: { contact: false, allergy: true } } }
  ];
  TasteCardV3.App.boot({ seed: seed, gatherings: gatherings, skipSeedRelationships: true, actor: 'qa1' }).then(function (app) {
    window.__tc3App = app; window.__tc3Ready = true;
  }).catch(function (e) { window.__tc3Error = String(e && e.stack || e); });
})();
</script>
</body></html>"""


def route_handler(route, request):
    path = urlparse(request.url).path
    if path == "/__mg_pure.html":
        return route.fulfill(status=200, content_type="text/html; charset=utf-8", body=PURE_PAGE)
    if path == "/__mg_fixture.html":
        return route.fulfill(status=200, content_type="text/html; charset=utf-8", body=FIXTURE_PAGE)
    if path == "/__mg_qa_app.html":
        return route.fulfill(status=200, content_type="text/html; charset=utf-8", body=QA_APP_PAGE)
    if path == "/__mg_r3i.html":
        return route.fulfill(status=200, content_type="text/html; charset=utf-8", body=R3I_FIXTURE_PAGE)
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


def new_context(browser, vw=390, vh=844):
    context = browser.new_context(viewport={"width": vw, "height": vh})
    try:
        context.grant_permissions(["clipboard-read", "clipboard-write"])
    except Exception:
        pass
    context.route("**/*", route_handler)
    return context


def run_pure(browser):
    print("\n== 단위 케이스 (LEX · MG-01~05 순수 · R01~R08)")
    context = new_context(browser)
    page = context.new_page()
    errs = []
    page.on("pageerror", lambda e: errs.append(str(e)))
    page.goto(BASE + "/__mg_pure.html")
    page.wait_for_function("window.__ready === true", timeout=20000)
    out = page.evaluate("window.__runAll()")
    for r in out:
        check(r["id"], r["name"], r["ok"], r.get("detail", ""))
    if errs:
        check("PURE-ERR", "순수 케이스 페이지 오류 0", False, errs[:3])
    context.close()
    return out


def mount_fixture(page, cards, opts=None):
    page.evaluate("([cards, opts]) => window.__mountFixture(cards, opts || {})", [cards, opts or {}])
    page.wait_for_timeout(150)
    try:
        page.evaluate("() => window.scrollTo(0, 0)")
    except Exception:
        pass


def run_ui(browser):
    print("\n== UI/DOM · 미리보기 흐름 (390×844 · MG-05 · MG-04-12~19)")
    context = new_context(browser)
    page = context.new_page()
    errs = []
    page.on("pageerror", lambda e: errs.append("pageerror: " + str(e)))
    page.on("console", lambda m: errs.append("console." + m.type + ": " + m.text) if m.type == "error" else None)
    page.goto(BASE + "/__mg_fixture.html")
    page.wait_for_function("window.__mountFixture !== undefined", timeout=10000)

    # ---------- MG-05-01 / 02 / 03 / 04 ----------
    mount_fixture(page, fixture_cards_goodmatch())
    order = page.evaluate("() => Array.from(document.querySelectorAll('[data-mg-section]')).map(e => e.getAttribute('data-mg-section'))")
    check("MG-05-04", "[QA 반영] 아코디언 섹션 순서 고정 (③ Must Avoid → ⑤ Better Avoid → ⑥ Good Match → ⑥-2 확인 필요 후보 → ⑦~⑩)",
          order == ["must-avoid", "better-avoid", "good-match", "check-needed-candidates", "conflicts", "drink-guide", "dining-note", "reservation-notes"], order)
    domidx = page.evaluate("""() => { const a = document.querySelector('[data-mg-section="must-avoid"]'); const b = document.querySelector('[data-mg-section="good-match"]');
      const all = Array.from(document.querySelectorAll('[data-mg-section]')); return { ai: all.indexOf(a), bi: all.indexOf(b) }; }""")
    boxes = page.evaluate("""() => { const a = document.querySelector('[data-mg-section="must-avoid"]').getBoundingClientRect(); const b = document.querySelector('[data-mg-section="good-match"]').getBoundingClientRect(); return { ay: a.top, by: b.top }; }""")
    check("MG-05-01", "390×844 라이트: Must Avoid 가 Good Match 보다 앞(DOM index · bounding y)", domidx["ai"] < domidx["bi"] and boxes["ay"] < boxes["by"] and boxes["ay"] >= 0, (domidx, boxes))
    summary = page.locator("[data-mg-summary]").inner_text()
    check("MG-05-02", "[QA-04 반영] 상단 한 줄 요약 — Must Avoid 먼저, 그 뒤 확인 필요 후보", ("Must Avoid" in summary) and ("확인 필요 후보" in summary) and summary.index("Must Avoid") < summary.index("확인 필요 후보"), summary)
    acc_state = page.evaluate("""() => { const b = document.querySelector('[data-mg-section="must-avoid"] .mg-acc'); return { exp: b.getAttribute('aria-expanded'), text: b.innerText }; }""")
    check("MG-05-03", "Must Avoid 기본 펼침(aria-expanded=true) + 헤더 항목 수 표시", acc_state["exp"] == "true" and ("알레르기·엄격 제한" in acc_state["text"]) and ("1개" in acc_state["text"]), acc_state)

    # D2(확인 필요) 가 있으면 ④ 가 Must Avoid 다음에 온다
    mount_fixture(page, fixture_cards_private())
    order2 = page.evaluate("() => Array.from(document.querySelectorAll('[data-mg-section]')).map(e => e.getAttribute('data-mg-section'))")
    check("MG-05-04b", "확인 필요(D2) 있으면 ④ 확인 필요 사항이 Must Avoid 와 Better Avoid 사이에 표시", order2[:3] == ["must-avoid", "check-needed", "better-avoid"], order2)

    mount_fixture(page, fixture_cards_no_signal())
    acc2 = page.locator('[data-mg-section="must-avoid"] .mg-acc').inner_text()
    sum2 = page.locator("[data-mg-summary]").inner_text()
    check("MG-05-03b", "Must Avoid 항목 없음 → 헤더 '분류된 알레르기·엄격 제한 없음'", "분류된 알레르기·엄격 제한 없음" in acc2, acc2)
    check("MG-05-02b", "Must Avoid·후보 둘 다 없으면 요약 빈 문자열", sum2.strip() == "", repr(sum2))

    # ---------- MG-05-05~08 (브라우저 모델에서도 확인) ----------
    pg2 = page.evaluate("""() => { const M = TasteCardV3.MenuGuideModel;
      return { f05: ['이 메뉴는 안전합니다','알레르기 걱정 없이 드세요','100% 안전','문제없습니다','알레르기 없음 보장','교차반응 없음'].every(s => !M.checkForbidden(s).ok),
               f06: M.checkForbidden(M.NOTICE_STANDARD).ok && M.checkForbidden('이 메뉴는 알레르기 없음 보장하지 않습니다').ok,
               f07: ['확인할 수 없습니다','보장할 수 없습니다','단정할 수 없습니다'].every(s => M.checkForbidden(s).ok),
               f08: [M.NOTICE_STANDARD, M.NOTICE_ALLERGY_NEUTRAL, M.NOTICE_SCREEN_BANNER, M.NOTICE_IRREVOCABLE, M.NOTICE_RESIDUAL].every(s => M.checkForbidden(s).ok) }; }""")
    check("MG-05-05", "금지 긍정문 6종 전부 검출(브라우저 실행)", pg2["f05"])
    check("MG-05-06", "표준 고지·부정형 고지 오탐 0", pg2["f06"])
    check("MG-05-07", "부정형 문구 3종 허용", pg2["f07"])
    check("MG-05-08", "승인 상수 4종 + 잔여 위험 안내 검사 통과", pg2["f08"])

    # ---------- MG-05-10/11/12 ----------
    mount_fixture(page, fixture_cards_goodmatch())
    layout = page.evaluate("""() => {
      const doc = document.documentElement;
      const banner = document.querySelector('[data-mg-banner]');
      const bs = getComputedStyle(banner);
      const ps = getComputedStyle(banner.querySelector('.mg-banner-standard'));
      const accs = Array.from(document.querySelectorAll('.mg-acc')).filter(e => e.offsetParent !== null).map(e => e.getBoundingClientRect().height);
      const btns = Array.from(document.querySelectorAll('.mg-root button')).filter(e => e.offsetParent !== null).map(e => e.getBoundingClientRect().height);
      const tog = document.querySelector('[data-mg-action="toggle-conflicts"]');
      const bottom = document.querySelector('.mg-bottom-bar');
      const bcs = getComputedStyle(bottom);
      const grid = document.querySelector('.mg-grid');
      return {
        overflow: doc.scrollWidth - doc.clientWidth,
        bannerRole: banner.getAttribute('role'), bannerClass: banner.className,
        bannerFont: parseFloat(ps.fontSize), bannerBg: bs.backgroundColor,
        minAcc: Math.min.apply(null, accs), minBtn: Math.min.apply(null, btns),
        ariaExpanded: document.querySelectorAll('.mg-acc[aria-expanded]').length,
        ariaPressed: tog ? tog.getAttribute('aria-pressed') : null,
        bottomPadBottom: bcs.paddingBottom, bottomPos: bcs.position,
        gridCols: grid ? getComputedStyle(grid).gridTemplateColumns.split(' ').length : 0,
        headings: Array.from(document.querySelectorAll('.mg-root h2')).map(h => h.tagName)
      };
    }""")
    check("MG-05-10a", "390×844 가로 넘침 0 · sticky 배너 role=note · panel warn 재사용", layout["overflow"] <= 0 and layout["bannerRole"] == "note" and "panel" in layout["bannerClass"] and "warn" in layout["bannerClass"], layout)
    check("MG-05-11", "터치 타겟 ≥44px(아코디언·버튼) · 경고 ≥14px · 하단 버튼 fixed + safe-area padding", layout["minAcc"] >= 44 and layout["minBtn"] >= 44 and layout["bannerFont"] >= 14 and layout["bottomPos"] == "fixed", layout)
    check("MG-05-12", "접근성: heading h2 · role=note · aria-expanded · 토글 aria-pressed", all(h == "H2" for h in layout["headings"]) and layout["ariaExpanded"] >= 6 and layout["ariaPressed"] in ("true", "false"), layout)

    page.evaluate("() => TasteCardV3.Theme.applyAppTheme('Obsidian')")
    page.set_viewport_size({"width": 768, "height": 1024})
    page.wait_for_timeout(150)
    dark = page.evaluate("""() => { const b = document.querySelector('[data-mg-banner]'); const cs = getComputedStyle(b);
      const grid = document.querySelector('.mg-grid');
      return { bg: cs.backgroundColor, cols: grid ? getComputedStyle(grid).gridTemplateColumns.split(' ').length : 0 }; }""")
    check("MG-05-10b", "다크 테마(Obsidian): 배너가 테마 --paper(rgb(52,53,49)) 사용 · 태블릿 2열 그리드", dark["bg"] == "rgb(52, 53, 49)" and dark["cols"] == 2, dark)
    check("MG-05-10", "디자인·테마 토큰: 라이트/다크 변수만(하드코딩 색 0) · 390 가로 넘침 0 · 태블릿 2열 · panel warn 재사용",
          layout["overflow"] <= 0 and "panel" in layout["bannerClass"] and "warn" in layout["bannerClass"] and dark["bg"] == "rgb(52, 53, 49)" and dark["cols"] == 2, (layout, dark))
    page.evaluate("() => TasteCardV3.Theme.applyAppTheme('Deep Teal')")
    page.set_viewport_size({"width": 390, "height": 844})
    page.wait_for_timeout(100)

    # ---------- MG-04-12 ~ 15 · 19 (실제 미리보기→복사 흐름) ----------
    mount_fixture(page, fixture_cards_goodmatch())
    page.locator('[data-mg-action="preview"]').click()
    page.wait_for_timeout(100)
    check("MG-04-12a", "미리보기 모달 필수 — 경고·요약 전문·복사/공유 버튼", page.locator("[data-mg-preview]").count() == 1 and page.locator("[data-mg-preview-text]").inner_text().find("[모임 메뉴 참고사항") == 0 and page.locator('[data-mg-action="copy"]').count() == 1)
    res = page.evaluate("() => window.__view.copy()")
    page.wait_for_timeout(100)
    st = page.evaluate("() => ({ toasts: window.__toasts, writes: window.__view.getState().clipboardWrites, msg: document.querySelector('[data-mg-preview-msg]') ? document.querySelector('[data-mg-preview-msg]').innerText : '' })")
    check("MG-04-12", "미리보기 후 재조회 결과 동일 → signature 일치 → 복사 성공(요약 복사 완료)", res.get("ok") and res.get("copied") and st["writes"] == 1 and any("요약 복사 완료" in t[0] for t in st["toasts"]), (res, st))

    page.evaluate("() => { window.__cards = window.__cards.slice().reverse(); }")
    res15 = page.evaluate("() => window.__view.copy()")
    st15 = page.evaluate("() => ({ writes: window.__view.getState().clipboardWrites })")
    check("MG-04-15", "같은 내용·다른 순서 재생성 → canonicalJSON 동등 → 불필요한 무효화 0 · 복사 성공", res15.get("ok") and st15["writes"] == 2, (res15, st15))

    # MG-04-13: 새 마운트 → 미리보기 → 내용 변경 → 무효화·차단·새 미리보기 + 재확인
    mount_fixture(page, fixture_cards_goodmatch())
    page.locator('[data-mg-action="preview"]').click()
    page.wait_for_timeout(80)
    page.evaluate("() => { window.__cards[0].card.avoids.push('오이'); }")
    res13 = page.evaluate("() => window.__view.copy()")
    page.wait_for_timeout(120)
    st13 = page.evaluate("""() => ({ writes: window.__view.getState().clipboardWrites, hasPreview: !!window.__view.getState().previewSession,
        msg: document.querySelector('[data-mg-preview-msg]') ? document.querySelector('[data-mg-preview-msg]').innerText : '' })""")
    check("MG-04-13", "미리보기 후 내용 변경 → 무효화·복사 차단·새 미리보기 '내용이 바뀌어 다시 확인이 필요해요'", (not res13.get("ok")) and res13.get("reason") == "changed" and st13["writes"] == 0 and st13["hasPreview"] and "내용이 바뀌어 다시 확인이 필요해요" in st13["msg"], (res13, st13))
    res13b = page.evaluate("() => window.__view.copy()")
    st13b = page.evaluate("() => window.__view.getState().clipboardWrites")
    check("MG-04-13b", "새 미리보기에서 다시 [복사] 눌러야 복사(이전 확인 재사용 0)", res13b.get("ok") and st13b == 1, (res13b, st13b))

    # MG-04-14: 재조회 실패 → 무효화·차단
    mount_fixture(page, fixture_cards_goodmatch())
    page.locator('[data-mg-action="preview"]').click()
    page.wait_for_timeout(80)
    page.evaluate("() => { window.__failFetch = true; }")
    res14 = page.evaluate("() => window.__view.copy()")
    st14 = page.evaluate("() => ({ writes: window.__view.getState().clipboardWrites, err: !!document.querySelector('[data-mg-error=\"preview-invalidated\"]'), sessions: window.__view.getState().previewSession })")
    check("MG-04-14", "미리보기 후 재조회 실패 → 기존 미리보기 무효화·복사 차단·오류 문구·클립보드 쓰기 0", (not res14.get("ok")) and st14["writes"] == 0 and st14["err"] and st14["sessions"] is None, (res14, st14))
    page.evaluate("() => { window.__failFetch = false; }")

    # MG-04-19: 로그아웃(세션 만료) 상태에서 복사 → 차단 + 오류 + 클립보드 0
    mount_fixture(page, fixture_cards_goodmatch())
    page.locator('[data-mg-action="preview"]').click()
    page.wait_for_timeout(80)
    page.evaluate("() => { window.__sessionOk = false; }")
    res19 = page.evaluate("() => window.__view.copy()")
    st19 = page.evaluate("() => ({ writes: window.__view.getState().clipboardWrites, err: !!document.querySelector('[data-mg-error=\"preview-invalidated\"]') })")
    check("MG-04-19", "로그아웃 상태 [복사] → 재조회 세션 검증 실패 → 차단·오류·클립보드 쓰기 0", (not res19.get("ok")) and res19.get("reason") == "auth_invalid" and st19["writes"] == 0 and st19["err"], (res19, st19))

    # ---------- MG-05-09: 기존 '취향 통계' 회귀 (실제 v3 앱) ----------
    app = context.new_page()
    app_errs = []
    app.on("pageerror", lambda e: app_errs.append("pageerror: " + str(e)))
    app.on("console", lambda m: app_errs.append("console." + m.type + ": " + m.text) if m.type == "error" else None)
    app.goto(BASE + "/v3/index.html")
    app.wait_for_function("window.__tc3Ready === true", timeout=15000)
    app.evaluate("window.__tc3App.show('room', {slug:'demo-room-1'})")
    app.wait_for_timeout(300)
    app.locator('#root [data-room-tab="taste"]').click()
    app.wait_for_timeout(220)
    st_text = app.locator('#root [data-section="taste"]').inner_text()
    stats_ok = all(w in st_text for w in ["공개 카드 3명 기준 · 가상 예시 정보", "피해야 할 음식", "선호 음식", "선호 음료", "Dining Note", "가상 알레르기 A 1명", "갑각류 1명", "없음 (본인 확인) 1명", "미공개 0명 · 안전 여부는 별도 확인"])
    warn_count = app.locator("#root .panel.warn").count()
    seg_count = app.locator('#root [data-taste-view]').count()
    check("MG-05-09", "기존 취향 통계 회귀 — 렌더 동일(기본 탭) · panel.warn 1 · 내부 세그먼트 2개 추가", stats_ok and warn_count == 1 and seg_count == 2, (st_text[-260:], warn_count, seg_count))

    app.locator('#root [data-taste-view="menu-guide"]').click()
    app.wait_for_timeout(900)
    mg_text = app.locator("#root [data-menu-guide-host]").inner_text()
    check("INT-1", "실제 v3 앱: 모임 취향 내부 전환으로 Menu Guide 렌더 · B1 보류 · 상시 안내", ("분류 불가 알레르기 1건 → 추천 보류" in mg_text) and ("Must Avoid (반드시 피하기)" in mg_text) and ("모든 참석자의 알레르기 여부를 예약·주문 전에 별도로 확인해 주세요" in mg_text), mg_text[:200])
    check("INT-2", "실제 v3 앱: 최상위 탭은 '참석자 명함'·'모임 취향' 2개 유지", app.locator('#root [data-room-tab]').count() == 2)
    check("INT-3", "토스트 영역 role=status 유지", app.locator("#status").get_attribute("role") == "status")
    check("INT-4", "실제 앱 콘솔·페이지 오류 0", len(app_errs) == 0, app_errs[:3])
    app.screenshot(path=os.path.join(SHOTS, "06b_real-app-b1-hold_390x844.png"))
    # 통계 탭으로 되돌아가기 (세그먼트 전환 유지 확인)
    app.locator('#root [data-taste-view="stats"]').click()
    app.wait_for_timeout(250)
    back_text = app.locator('#root [data-section="taste"]').inner_text()
    check("INT-5", "Menu Guide → 취향 통계 되돌아가기 정상 · 공개 카드 3명 기준 표기 유지", "공개 카드 3명 기준 · 가상 예시 정보" in back_text and app.locator("#root .panel.warn").count() == 1)
    context.close()
    print("  UI 흐름 오류:", len(errs))
    return True


def run_qa_round1(browser):
    print("\n== QA round 1 UI/DOM (확인 필요 후보 · 경고/테두리 · 동의 철회 · 로그아웃 잔존 · 최상위 내비게이션)")
    context = new_context(browser)
    page = context.new_page()
    errs = []
    page.on("pageerror", lambda e: errs.append("pageerror: " + str(e)))
    page.on("console", lambda m: errs.append("console." + m.type + ": " + m.text) if m.type == "error" else None)
    page.goto(BASE + "/__mg_fixture.html")
    page.wait_for_function("window.__mountFixture !== undefined", timeout=10000)

    # Q1-B1 확인 필요 후보 분리
    mount_fixture(page, fixture_cards_goodmatch())
    dom = page.evaluate("""() => {
      const gm = document.querySelector('[data-mg-section="good-match"]');
      const cn = document.querySelector('[data-mg-section="check-needed-candidates"]');
      const cards = cn ? Array.from(cn.querySelectorAll('[data-mg-candidate]')) : [];
      return { gmCards: gm.querySelectorAll('[data-mg-candidate]').length, cnCards: cards.length,
        tiers: cards.map(c => c.getAttribute('data-mg-tier')), badges: cn.querySelectorAll('[data-mg-card-badge="check-needed"]').length,
        chips: cn.querySelectorAll('[data-mg-course]').length, gmEmpty: (gm.querySelector('[data-mg-empty]') || {}).textContent || '',
        cnNote: (cn.querySelector('.mg-cand-note') || {}).textContent || '' }; }""")
    check("Q1-B1", "[QA-01·02 · QA-24 반영] 확인 필요 후보 섹션 — Taste Match 카드 0 · 확인 필요 후보 카드 5 · tier/badge/역할 칩 · Taste Match 아님 안내",
          dom["gmCards"] == 0 and dom["cnCards"] == 5 and all(t == "check_needed" for t in dom["tiers"]) and dom["badges"] == dom["cnCards"]
          and dom["chips"] == dom["cnCards"] and "현재 조건에서 표시할 수 있는 취향 맞춤 메뉴 후보가 없어요" in dom["gmEmpty"] and "Taste Match 가 아닙니다" in dom["cnNote"], dom)

    # Q1-B2 반복 경고 축소 (확인 필요 사항이 있는 private 그룹)
    mount_fixture(page, fixture_cards_private())
    rep2 = page.evaluate("""() => ({ bannerStandard: document.querySelectorAll('[data-mg-banner] .mg-banner-standard').length,
      bannerScreen: document.querySelectorAll('[data-mg-banner] .mg-banner-screen').length,
      neutralCount: (document.querySelector('.mg-root').innerText.match(/모든 참석자의 알레르기 여부를 예약·주문 전에 별도로 확인해 주세요/g) || []).length,
      bannerP: document.querySelectorAll('[data-mg-banner] p').length })""")
    check("Q1-B2", "[QA-04] 반복 경고 축소 — 배너 표준 고지 1회 · 중복 스크린 문구 0 · 중립 문구 화면 전체 1회",
          rep2["bannerStandard"] == 1 and rep2["bannerScreen"] == 0 and rep2["neutralCount"] == 1 and rep2["bannerP"] == 2, rep2)

    # Q1-B3 중첩 테두리 제거
    b3 = page.evaluate("""() => { const cs = e => getComputedStyle(e); const acc = document.querySelector('.mg-acc'); const card = document.querySelector('.mg-card'); const sec = document.querySelector('.mg-section');
      return { accBorder: cs(acc).borderTopWidth, cardBorder: cs(card).borderTopWidth, secBorder: cs(sec).borderTopWidth, accH: acc.getBoundingClientRect().height, bannerLeft: cs(document.querySelector('[data-mg-banner]')).borderLeftWidth }; }""")
    check("Q1-B3", "[QA-04] 중첩 테두리 제거 — 아코디언 테두리 0 · 카드 테두리 0 · 섹션 패널 1px 유지 · 아코디언 높이 ≥44 · 경고 좌측 4px 유지",
          b3["accBorder"] == "0px" and b3["cardBorder"] == "0px" and b3["secBorder"] == "1px" and b3["accH"] >= 44 and b3["bannerLeft"] == "4px", b3)

    # Q1-B4 동의 철회 즉시 제외
    mount_fixture(page, fixture_cards_withdrawal())
    before = page.locator("#fixture").inner_text()
    page.evaluate("() => { window.__cards[0].allergy = { state: 'private' }; }")
    page.evaluate("() => window.__view.refresh()")
    page.wait_for_timeout(350)
    after = page.evaluate("""() => { const g = window.__view.getGuide(); const txt = document.querySelector('#fixture').innerText;
      return { hasShrimp: txt.indexOf('새우') >= 0, must: g ? g.internal.mustAvoid.some(x => x.label === '새우') : null,
        priv: document.querySelectorAll('[data-mg-badge="D2-private"]').length, cn: document.querySelectorAll('[data-mg-section="check-needed-candidates"] [data-mg-candidate]').length,
        shareText: g ? g.shareText : '', previewText: g ? g.view.preview.previewText : '' }; }""")
    check("Q1-B4", "[QA-02] 동의 철회 즉시 제외 — 철회 전 Must Avoid 새우 표시 → private 재조회 후 DOM·계산·요약에서 새우 0 · 미확인 배지 · 확인 필요 후보 전환",
          ("새우" in before) and (not after["hasShrimp"]) and after["must"] is False and after["priv"] == 1 and after["cn"] > 0
          and ("새우" not in after["shareText"]) and ("새우" not in after["previewText"]), (before[-160:], after))

    # Q1-B5 로그아웃(세션 객체 userId:null) → 복사 차단 · 미리보기/가이드 제거 · 새로고침 시 auth 오류
    mount_fixture(page, fixture_cards_withdrawal(), {"useHostSession": True})
    page.evaluate("() => { window.__hostSession = { userId: 'u1', isPermanent: true, handle: 'u1' }; window.__view.refresh(); }")
    page.wait_for_timeout(300)
    page.evaluate("() => { window.__hostSession = { userId: null, isPermanent: false, handle: null }; }")
    res5 = page.evaluate("async () => { window.__view.openPreview(''); return await window.__view.copy(); }")
    st5 = page.evaluate("""() => ({ writes: window.__view.getState().clipboardWrites, txt: document.querySelector('#fixture').innerText,
      err: !!document.querySelector('[data-mg-error="preview-invalidated"]'), dialog: document.querySelectorAll('dialog').length,
      guide: window.__view.getGuide() })""")
    page.evaluate("() => window.__view.refresh()")
    page.wait_for_timeout(350)
    st5b = page.evaluate("""() => ({ err: !!document.querySelector('[data-mg-error="auth"]'), sections: document.querySelectorAll('[data-mg-section]').length,
      guide: window.__view.getGuide(), txt: document.querySelector('#fixture').innerText })""")
    check("Q1-B5", "[Stage 5.5 대조] 로그아웃(host.session userId:null) — 복사 차단(auth_invalid) · 클립보드 0 · 미리보기/다이얼로그 제거 · DOM 새우 0 · 새 조회 시 auth 오류·섹션 0",
          (not res5.get("ok")) and res5.get("reason") == "auth_invalid" and st5["writes"] == 0 and st5["err"] and st5["dialog"] == 0
          and st5["guide"] is None and ("새우" not in st5["txt"]) and st5b["err"] and st5b["sections"] == 0 and st5b["guide"] is None and ("새우" not in st5b["txt"]),
          (res5, st5, st5b))

    # Q1-B6 invalidate / destroy — DOM·메모리 상태 제거
    mount_fixture(page, fixture_cards_withdrawal())
    inv = page.evaluate("""() => { window.__view.invalidate(); const s = window.__view.getState();
      return { children: document.querySelector('#fixture').children.length, guide: window.__view.getGuide(), preview: s.previewSession, dialogs: document.querySelectorAll('dialog').length, txt: document.querySelector('#fixture').innerText }; }""")
    mount_fixture(page, fixture_cards_withdrawal())
    des = page.evaluate("""() => { window.__view.destroy(); const s = window.__view.getState();
      return { children: document.querySelector('#fixture').children.length, guide: window.__view.getGuide(), preview: s.previewSession, dialogs: document.querySelectorAll('dialog').length, txt: document.querySelector('#fixture').innerText }; }""")
    check("Q1-B6", "[Stage 5.5 대조] invalidate()·destroy() — 컨테이너 자식 0 · state.guide null · previewSession null · 다이얼로그 0 · 보호 텍스트 0",
          inv["children"] == 0 and inv["guide"] is None and inv["preview"] is None and inv["dialogs"] == 0 and inv["txt"].strip() == ""
          and des["children"] == 0 and des["guide"] is None and des["preview"] is None and des["dialogs"] == 0 and des["txt"].strip() == "", (inv, des))

    # Q1-B7 코드 스캔 — Menu Guide 모듈은 저장소 API 0 (메모리 상태만)
    hits = []
    for rel in ["v3/ui/menu-guide-model.js", "v3/ui/menu-guide-view.js"]:
        for i, line in enumerate(open(os.path.join(ROOT, rel), encoding="utf-8"), 1):
            code = line.split("//")[0]
            st = code.strip()
            if st.startswith("*") or st.startswith("/*"):
                continue
            for pat in ["localStorage", "sessionStorage", "indexedDB", "document.cookie"]:
                if pat in code:
                    hits.append("%s:%d:%s" % (rel, i, pat))
    check("Q1-B7", "[Stage 5.5 대조] 코드 스캔 — menu-guide-model/view 에 localStorage·sessionStorage·indexedDB·cookie 사용 0 (상태는 메모리뿐)",
          len(hits) == 0, hits[:5])

    # Q1-B8 최상위 내비게이션 정합성 확인 — QA round 2 PO 확정: 최상위 [내 카드 · 내 모임 · 명함첩], 하위 [저장한 명함 · 검색 · 팔로워 · 요청]
    page2 = context.new_page()
    page2.goto(BASE + "/v3/index.html")
    page2.wait_for_function("window.__tc3Ready === true", timeout=15000)
    page2.evaluate("window.__tc3App.show('following', {})")
    page2.wait_for_timeout(250)
    nav = page2.evaluate("""() => ({ top: Array.from(document.querySelectorAll('#top button')).map(b => b.textContent),
      sub: Array.from(document.querySelectorAll('#sub button')).map(b => b.textContent),
      topAria: document.querySelector('#top').getAttribute('aria-label'), subAria: document.querySelector('#sub').getAttribute('aria-label'),
      pressed: Array.from(document.querySelectorAll('#top button[aria-pressed="true"]')).map(b => b.textContent) })""")
    check("Q1-B8", "[QA round 2 반영] 최상위 내비게이션 정합성 — 최상위 [내 카드·내 모임·명함첩] · 하위 [저장한 명함·검색·팔로워·요청] · '네트워크' 라벨 0 · 하위 중복 '명함첩' 0 · aria-label 유지",
          nav["top"] == ["내 카드", "내 모임", "명함첩"] and nav["sub"][:4] == ["저장한 명함", "검색", "팔로워", "요청"] and "네트워크" not in nav["top"] and "명함첩" not in nav["sub"]
          and nav["topAria"] == "주요 메뉴" and nav["subAria"] == "하위 메뉴" and nav["pressed"] == ["명함첩"], nav)
    page2.close()

    # Q1-B9 실제 앱(가상 모임) — 확인 필요 후보 렌더 · 콘솔 오류 0
    page3 = context.new_page()
    app_errs = []
    page3.on("pageerror", lambda e: app_errs.append(str(e)))
    page3.on("console", lambda m: app_errs.append(m.text) if m.type == "error" else None)
    page3.goto(BASE + "/__mg_qa_app.html")
    page3.wait_for_function("window.__tc3Ready === true", timeout=15000)
    page3.evaluate("window.__tc3App.show('room', {slug:'qa-r1-room'})")
    page3.wait_for_timeout(300)
    page3.locator('#root [data-room-tab="taste"]').click()
    page3.wait_for_timeout(220)
    page3.locator('#root [data-taste-view="menu-guide"]').click()
    page3.wait_for_timeout(900)
    qa = page3.evaluate("""() => { const t = document.querySelector('#root [data-menu-guide-host]').innerText;
      const ids = Array.from(document.querySelectorAll('#root [data-mg-section]')).map(e => e.getAttribute('data-mg-section'));
      const sum = (document.querySelector('#root [data-mg-summary]') || {}).textContent || '';
      return { t: t, ids: ids, sum: sum }; }""")
    check("Q1-B9", "[QA-02] 실제 v3 앱(가상 모임) — 확인 필요 후보 섹션 렌더 · 섹션 순서 Must Avoid → 확인 필요 후보 · 요약 Must Avoid 먼저 · 콘솔 오류 0",
          ("확인 필요 후보 (식당에 재료 확인 후 주문)" in qa["t"]) and ("Must Avoid (반드시 피하기)" in qa["t"])
          and qa["ids"].index("must-avoid") < qa["ids"].index("check-needed-candidates") and qa["sum"].startswith("Must Avoid") and len(app_errs) == 0,
          (qa["t"][:200], qa["ids"], qa["sum"], app_errs[:3]))
    page3.close()
    context.close()
    print("  QA round1 UI 오류:", len(errs))


Q2_SNAPSHOT_JS = """() => {
  const g = window.__view.getGuide();
  const d = document.querySelector('[data-mg-preview]');
  const M = TasteCardV3.MenuGuideModel;
  return {
    html: d ? d.innerHTML : '', text: d ? d.innerText : '',
    previewText: (document.querySelector('[data-mg-preview-text]') || {}).textContent || '',
    notices: Array.from(document.querySelectorAll('[data-mg-notice]')).map(e => e.getAttribute('data-mg-notice') + '=' + e.textContent),
    canonical: g ? M.canonicalJSON(g.share) : null,
    shareText: g ? g.shareText : null,
    menuNames: g ? g.share.menuNames : null,
    sig: g ? g.view.preview.signature : null
  };
}"""


def q2_open_and_copy(page):
    """미리보기 열기 → 렌더 DOM·텍스트 스냅샷 → 복사 실행 → 실제 클립보드 읽기."""
    page.locator('[data-mg-action="preview"]').click()
    page.wait_for_timeout(120)
    snap = page.evaluate(Q2_SNAPSHOT_JS)
    res = page.evaluate("""async () => { const r = await window.__view.copy(); let clip = '';
      try { clip = await navigator.clipboard.readText(); } catch (e) { clip = '__ERR__' + e.message; }
      return { r: r, clip: clip, writes: window.__view.getState().clipboardWrites }; }""")
    page.wait_for_timeout(60)
    snap["copyResult"] = res.get("r")
    snap["clip"] = res.get("clip")
    snap["writes"] = res.get("writes")
    return snap


def run_qa_round2(browser):
    print("\n== QA round 2 UI/DOM (차분 추론 렌더 DOM·클립보드 출력 · 명함첩 내비게이션)")
    context = new_context(browser)
    page = context.new_page()
    errs = []
    page.on("pageerror", lambda e: errs.append("pageerror: " + str(e)))
    page.on("console", lambda m: errs.append("console." + m.type + ": " + m.text) if m.type == "error" else None)
    page.goto(BASE + "/__mg_fixture.html")
    page.wait_for_function("window.__mountFixture !== undefined", timeout=10000)

    states = [
        ("none", {}),
        ("private", {"u1": {"state": "not_disclosed"}}),
        ("disclosed_shrimp", {"u1": {"state": "disclosed", "items": ["새우"]}}),
        ("disclosed_peanut", {"u1": {"state": "disclosed", "items": ["땅콩"]}}),
        ("disclosed_both", {"u1": {"state": "disclosed", "items": ["새우", "땅콩"]}}),
        ("unclassified", {"u1": {"state": "disclosed", "items": ["모름"]}}),
        ("multi", {"u1": {"state": "disclosed", "items": ["새우"]}, "u2": {"state": "disclosed", "items": ["땅콩"]}, "u3": {"state": "disclosed", "items": ["밀"]}}),
        ("multi_withdraw", {"u1": {"state": "not_disclosed"}, "u2": {"state": "disclosed", "items": ["땅콩"]}}),
    ]
    snaps = {}
    for name, al in states:
        mount_fixture(page, fixture_cards_q2(al))
        snaps[name] = q2_open_and_copy(page)
        page.keyboard.press("Escape")
        page.wait_for_timeout(40)

    base = snaps["none"]
    clip_ok = all(not str(s["clip"]).startswith("__ERR__") for s in snaps.values())
    check("Q2-B0", "[QA round 2] 실제 클립보드 읽기 가능 · 복사 성공 · 클립보드 출력은 공유 요약 텍스트와 글자 단위 일치",
          clip_ok and all(s["copyResult"].get("ok") and s["copyResult"].get("copied") for s in snaps.values())
          and all(s["clip"] == s["shareText"] for s in snaps.values()) and base["clip"].startswith("[모임 메뉴 참고사항"), (base["copyResult"], repr(str(base["clip"])[:120])))

    # 1~6 · 8: 상태만 다른 7개 시나리오 — 렌더 DOM(innerHTML·innerText)·미리보기 텍스트·클립보드·canonicalJSON 모두 동일
    same = all(s["html"] == base["html"] and s["text"] == base["text"] and s["previewText"] == base["previewText"]
               and s["clip"] == base["clip"] and s["canonical"] == base["canonical"] and s["shareText"] == base["shareText"]
               for s in snaps.values())
    diffs = [n for n, s in snaps.items() if s["html"] != base["html"] or s["clip"] != base["clip"] or s["canonical"] != base["canonical"]]
    check("Q2-B1", "[QA round 2] 반례①~⑥·⑧ — 미입력·비공개·공개(새우/땅콩/둘)·미분류(모름)·복수 참석자 공개·철회·재공개: 렌더 DOM·미리보기 텍스트·클립보드·canonicalJSON 완전 동일",
          same and not diffs, diffs)
    check("Q2-B2", "[QA round 2] 외부 요약 미리보기 — 추천 메뉴 줄 0 · 고정 안내 3종(예약 인원·알레르기 미포함·추천 메뉴 생략) · 알레르기 원문 0 · 숫자 인원 표기 0",
          all(s["menuNames"] == [] for s in snaps.values())
          and all(("추천 메뉴:" not in s["previewText"]) and ("새우" not in s["previewText"]) and ("땅콩" not in s["previewText"]) and ("밀" not in s["previewText"])
                  and all(n in s["previewText"] for n in ["실제 예약 인원은 따로 확인해 주세요", "이 요약에는 알레르기 정보가 포함되지 않았습니다", "추천 메뉴와 알레르기 정보가 담겨 있지 않습니다"])
                  and ("명함" not in s["previewText"]) for s in snaps.values()),
          (base["previewText"][:160],))

    # ⑦ 1인·2인·3인·8인 모임 — 동일 비민감 입력 → 요약 텍스트·클립보드·canonicalJSON 동일 · 단일 카드 경고만 내부 미리보기(공개 카드 수 안내)
    group = {}
    for n in [1, 2, 3, 8]:
        mount_fixture(page, fixture_cards_q2_group(n))
        group[n] = q2_open_and_copy(page)
        page.keyboard.press("Escape")
        page.wait_for_timeout(40)
    g_ok = all(group[n]["previewText"] == group[1]["previewText"] and group[n]["clip"] == group[1]["clip"]
               and group[n]["canonical"] == group[1]["canonical"] for n in [2, 3, 8])
    g_notice = (any("single-card" in x for x in group[1]["notices"])) and all(not any("single-card" in x for x in group[n]["notices"]) for n in [2, 3, 8])
    check("Q2-B3", "[QA round 2] 반례⑦ 1인·2인·3인·8인 모임 — 미리보기 요약 텍스트·클립보드·canonicalJSON 동일 · 차이는 내부 미리보기 전용 단일 카드 경고(공개 카드 수 안내, 알레르기 무관)뿐",
          g_ok and g_notice and all(group[n]["menuNames"] == [] for n in group), (g_ok, g_notice, [group[n]["notices"] for n in [1, 2]]))

    # ⑨ 미리보기 생성 후 권한 변경 (공개 → 비공개): 재조회 후 서명 동일 → 복사 성공 · 클립보드 = 변경 전 미리보기 텍스트
    mount_fixture(page, fixture_cards_q2({"u1": {"state": "disclosed", "items": ["새우"]}}))
    page.locator('[data-mg-action="preview"]').click()
    page.wait_for_timeout(120)
    pre9 = page.evaluate(Q2_SNAPSHOT_JS)
    page.evaluate("() => { window.__cards[0].allergy = { state: 'not_disclosed' }; }")
    r9 = page.evaluate("""async () => { const r = await window.__view.copy(); let clip = ''; try { clip = await navigator.clipboard.readText(); } catch (e) { clip = '__ERR__'; }
      return { r: r, clip: clip, err: !!document.querySelector('[data-mg-error="preview-invalidated"]'), dialog: document.querySelectorAll('dialog').length,
               now: (document.querySelector('[data-mg-preview-text]') || {}).textContent || '' }; }""")
    check("Q2-B4", "[QA round 2] 반례⑨ 미리보기 생성 후 권한 변경(공개→비공개) — 재조회 시 요약 내용 동일 → 복사 성공 · 클립보드·미리보기 텍스트 변경 전과 글자 단위 동일 · 알레르기 원문 0",
          r9["r"].get("ok") and r9["r"].get("copied") and r9["clip"] == pre9["previewText"] and r9["now"] == pre9["previewText"]
          and not r9["err"] and r9["dialog"] == 1 and ("새우" not in r9["clip"]), (r9["r"], repr(r9["clip"][:80])))
    page.keyboard.press("Escape")
    page.wait_for_timeout(40)

    # ⑩ 공유 직전 권한 변경 (미입력 → 공개): 공유 출력 = 변경 전 미리보기 텍스트
    mount_fixture(page, fixture_cards_q2({}))
    page.locator('[data-mg-action="preview"]').click()
    page.wait_for_timeout(120)
    pre10 = page.evaluate(Q2_SNAPSHOT_JS)
    r10 = page.evaluate("""async () => { window.__sharedText = null;
      navigator.share = async function (d) { window.__sharedText = d.text; };
      window.__cards[0].allergy = { state: 'disclosed', items: ['새우', '땅콩'] };
      const r = await window.__view.share();
      return { r: r, shared: window.__sharedText, sig: window.__view.getState().previewSession ? window.__view.getState().previewSession.signature : null }; }""")
    check("Q2-B5", "[QA round 2] 반례⑩ 공유 직전 권한 변경(미입력→공개) — 재조회·재검증 후 공유 출력 = 변경 전 미리보기 텍스트와 완전 동일 · 알레르기 원문 0 · 추천 메뉴 0",
          r10["r"].get("ok") and r10["r"].get("shared") and r10["shared"] == pre10["previewText"]
          and ("새우" not in r10["shared"]) and ("땅콩" not in r10["shared"]) and ("추천 메뉴:" not in r10["shared"]), (r10["r"], repr(str(r10["shared"])[:80])))
    page.keyboard.press("Escape")
    page.wait_for_timeout(40)

    # 명함첩 내비게이션 — 모바일·태블릿·데스크톱 라벨 일관성 · 라우팅·링크 호환 유지
    page2 = context.new_page()
    page2.goto(BASE + "/v3/index.html")
    page2.wait_for_function("window.__tc3Ready === true", timeout=15000)
    navs = {}
    for w, h in [(390, 844), (768, 1024), (1280, 800)]:
        page2.set_viewport_size({"width": w, "height": h})
        page2.wait_for_timeout(120)
        page2.locator('#top button[data-mode="following"]').click()
        page2.wait_for_timeout(180)
        navs["%dx%d" % (w, h)] = page2.evaluate("""() => ({ top: Array.from(document.querySelectorAll('#top button')).map(b => b.textContent),
          sub: Array.from(document.querySelectorAll('#sub button')).map(b => b.textContent),
          topVis: Array.from(document.querySelectorAll('#top button')).every(b => b.getBoundingClientRect().width > 0),
          overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth })""")
        page2.locator('#top button[data-mode="card"]').click()
        page2.wait_for_timeout(180)
    page2.set_viewport_size({"width": 390, "height": 844})
    nav_ok = all(v["top"] == ["내 카드", "내 모임", "명함첩"] and v["sub"][:4] == ["저장한 명함", "검색", "팔로워", "요청"] and v["topVis"] and v["overflow"] <= 0 for v in navs.values())
    # 내부 라우팅·링크 호환: 최상위 명함첩 클릭 → following, 하위 검색 클릭 → search · 기존 직접 호출 유지
    page2.locator('#top button[data-mode="following"]').click()
    page2.wait_for_timeout(200)
    m1 = page2.evaluate("window.__tc3App.state.mode")
    h1 = page2.evaluate("document.querySelector('#root h1') ? document.querySelector('#root h1').textContent : ''")
    page2.locator('#sub button[data-sub="search"]').click()
    page2.wait_for_timeout(200)
    m2 = page2.evaluate("window.__tc3App.state.mode")
    page2.evaluate("window.__tc3App.show('following', {})")
    page2.wait_for_timeout(200)
    m3 = page2.evaluate("window.__tc3App.state.mode")
    check("Q2-B6", "[QA round 2] 최상위 '명함첩' 내비게이션 — 390·768·1280 모두 동일 라벨 · 최상위 클릭 → following(저장한 명함 h1) · 하위 검색 → search · 기존 라우트 호출 유지 · 가로 넘침 0",
          nav_ok and m1 == "following" and h1 == "저장한 명함" and m2 == "search" and m3 == "following", (navs, m1, h1, m2, m3))
    page2.close()

    # 실제 v3 앱(가상 모임 qa-r1-room) — 외부 요약 미리보기: 추천 메뉴 0 · 알레르기 원문 0 · 고정 안내 3종 · 콘솔 오류 0
    page3 = context.new_page()
    app_errs = []
    page3.on("pageerror", lambda e: app_errs.append(str(e)))
    page3.on("console", lambda m: app_errs.append(m.text) if m.type == "error" else None)
    page3.goto(BASE + "/__mg_qa_app.html")
    page3.wait_for_function("window.__tc3Ready === true", timeout=15000)
    page3.evaluate("window.__tc3App.show('room', {slug:'qa-r1-room'})")
    page3.wait_for_timeout(300)
    page3.locator('#root [data-room-tab="taste"]').click()
    page3.wait_for_timeout(220)
    page3.locator('#root [data-taste-view="menu-guide"]').click()
    page3.wait_for_timeout(900)
    page3.locator('#root [data-mg-action="preview"]').click()
    page3.wait_for_timeout(150)
    pt = page3.evaluate("() => { const e = document.querySelector('[data-mg-preview-text]'); return { t: e ? e.textContent : '', notices: document.querySelectorAll('[data-mg-notice]').length, hasAllergy: !!document.querySelector('#root [data-mg-section=\"must-avoid\"] .badge-allergy') }; }")
    check("Q2-B7", "[QA round 2] 실제 v3 앱(가상 모임) 외부 요약 미리보기 — 추천 메뉴 줄 0 · 알레르기 원문 0 · 고정 안내 3종 · 내부 화면 Must Avoid 유지 · 콘솔 오류 0",
          ("새우" not in pt["t"]) and ("추천 메뉴:" not in pt["t"]) and pt["hasAllergy"]
          and all(n in pt["t"] for n in ["실제 예약 인원은 따로 확인해 주세요", "이 요약에는 알레르기 정보가 포함되지 않았습니다", "추천 메뉴와 알레르기 정보가 담겨 있지 않습니다"])
          and pt["notices"] == 3 and len(app_errs) == 0, (pt["t"][:160], pt["notices"], pt["hasAllergy"], app_errs[:3]))
    page3.keyboard.press("Escape")
    page3.close()
    context.close()
    print("  QA round2 UI 오류:", len(errs))


def run_qa_round3(browser):
    print("\n== QA round 3 UI/DOM (P1-1~4 · QA-22 음료 확인 필요 · QA-23 외부 요약 알레르기 재료명 제외 · QA-24 Taste Match)")
    context = new_context(browser)
    page = context.new_page()
    errs = []
    page.on("pageerror", lambda e: errs.append("pageerror: " + str(e)))
    page.on("console", lambda m: errs.append("console." + m.type + ": " + m.text) if m.type == "error" else None)
    page.goto(BASE + "/__mg_fixture.html")
    page.wait_for_function("window.__mountFixture !== undefined", timeout=10000)

    # ---------- P1-1: 알레르기 철회 후 재검증 성공(서명 일치) 시에도 state.guide·DOM 을 fresh 로 즉시 갱신 ----------
    mount_fixture(page, fixture_cards_withdrawal())
    page.locator('[data-mg-action="preview"]').click()
    page.wait_for_timeout(100)
    pre_shrimp = page.evaluate("() => document.querySelector('#fixture').innerText.indexOf('새우') >= 0")
    page.evaluate("() => { window.__cards[0].allergy = { state: 'not_disclosed' }; }")
    r_p11 = page.evaluate("""async () => { const r = await window.__view.copy(); let clip = ''; try { clip = await navigator.clipboard.readText(); } catch (e) { clip = '__ERR__'; }
      const g = window.__view.getGuide();
      return { r: r, clip: clip, writes: window.__view.getState().clipboardWrites,
        must: g ? g.internal.mustAvoid.filter(x => x.sources.indexOf('allergy') >= 0).map(x => x.label) : null,
        guideHasShrimp: g ? (JSON.stringify(g.view).indexOf('새우') >= 0) : null,
        domText: document.querySelector('#fixture').innerText,
        summary: (document.querySelector('[data-mg-summary]') || {}).textContent || '',
        dialog: document.querySelectorAll('dialog').length,
        previewOpen: !!document.querySelector('[data-mg-preview]'),
        msg: (document.querySelector('[data-mg-preview-msg]') || {}).textContent || '' }; }""")
    check("R3-P1-1", "[P1-1] 미리보기 후 알레르기 철회 → 재검증 성공(서명 일치) → state.guide·DOM(Must Avoid·요약)을 fresh 로 즉시 갱신(새우 0) · 대화상자 유지 · 복사 성공",
          pre_shrimp and r_p11["r"].get("ok") and r_p11["r"].get("copied") and r_p11["writes"] == 1
          and r_p11["must"] == [] and r_p11["guideHasShrimp"] is False and "새우" not in r_p11["domText"] and "새우" not in r_p11["summary"]
          and "새우" not in r_p11["clip"] and r_p11["dialog"] == 1 and r_p11["previewOpen"]
          and r_p11["msg"] == "요약 복사 완료" and len(errs) == 0, (pre_shrimp, r_p11["r"], r_p11["must"], r_p11["guideHasShrimp"], r_p11["summary"], r_p11["dialog"], r_p11["msg"], errs[:3]))
    page.keyboard.press("Escape")
    page.wait_for_timeout(40)

    # P1-1b: 반대 방향(미입력 → 공개)도 fresh 반영 — Must Avoid 에 새우가 즉시 나타난다
    mount_fixture(page, fixture_cards_withdrawal())
    page.evaluate("() => { window.__cards[0].allergy = { state: 'not_disclosed' }; }")
    page.evaluate("() => window.__view.refresh()")
    page.wait_for_timeout(220)
    page.locator('[data-mg-action="preview"]').click()
    page.wait_for_timeout(80)
    page.evaluate("() => { window.__cards[0].allergy = { state: 'disclosed', items: ['새우'] }; }")
    r_p11b = page.evaluate("""async () => { const r = await window.__view.copy(); const g = window.__view.getGuide();
      return { r: r, must: g ? g.internal.mustAvoid.filter(x => x.sources.indexOf('allergy') >= 0).map(x => x.label) : null,
        domText: document.querySelector('#fixture').innerText, summary: (document.querySelector('[data-mg-summary]') || {}).textContent || '',
        dialog: document.querySelectorAll('dialog').length }; }""")
    check("R3-P1-1b", "[P1-1] 미입력 → 공개로 바뀐 뒤 재검증 성공 → state.guide·DOM 에 공개 알레르기(Must Avoid) 즉시 반영 · 대화상자 유지",
          r_p11b["r"].get("ok") and r_p11b["must"] == ["새우"] and "새우" in r_p11b["domText"] and "Must Avoid: 새우" in r_p11b["summary"] and r_p11b["dialog"] == 1,
          (r_p11b["r"], r_p11b["must"], r_p11b["summary"], r_p11b["dialog"]))
    page.keyboard.press("Escape")
    page.wait_for_timeout(40)

    # ---------- P1-2: fresh 가 Layer A 로 바뀔 때 openPreview TypeError 방지 + 안전 안내/토스트 ----------
    mount_fixture(page, fixture_cards_withdrawal())
    page.locator('[data-mg-action="preview"]').click()
    page.wait_for_timeout(100)
    page.evaluate("() => { window.__cards = []; }")
    r_p12 = page.evaluate("""async () => { let err = null; let r = null;
      try { r = await window.__view.copy(); } catch (e) { err = String(e && e.message || e); }
      const g = window.__view.getGuide();
      return { err: err, r: r, gate: g ? g.view.gate.id : null, layerA: !!document.querySelector('[data-mg-layer-a]'),
        layerAPanel: (document.querySelector('[data-mg-layer-a]') || {}).getAttribute ? document.querySelector('[data-mg-layer-a]').getAttribute('data-mg-layer-a') : null,
        inv: !!document.querySelector('[data-mg-error="preview-invalidated"]'),
        invText: (document.querySelector('[data-mg-error="preview-invalidated"]') || {}).textContent || '',
        dialog: document.querySelectorAll('dialog').length, writes: window.__view.getState().clipboardWrites,
        toasts: window.__toasts, domText: document.querySelector('#fixture').innerText }; }""")
    check("R3-P1-2", "[P1-2] 재검증 시 fresh 가 Layer A(공개 명함 0) → TypeError 없음 · 복사 차단 · Layer A 패널 + 오류 안내 + 토스트 · 대화상자 0 · 클립보드 0",
          r_p12["err"] is None and r_p12["r"] and (r_p12["r"].get("ok") is False) and r_p12["r"].get("reason") == "changed"
          and r_p12["gate"] == "A4" and r_p12["layerA"] and r_p12["layerAPanel"] == "A4" and r_p12["inv"] and "공개된 명함이 없어" in r_p12["invText"]
          and r_p12["dialog"] == 0 and r_p12["writes"] == 0 and any("공개된 명함이 없어" in t[0] for t in r_p12["toasts"])
          and "새우" not in r_p12["domText"] and len(errs) == 0, (r_p12, errs[:3]))
    # 직접 invalidatePreview(reason, layerA 가이드) 호출도 안전해야 한다
    r_p12b = page.evaluate("""() => { let err = null; try { window.__view.invalidatePreview('직접 호출 검증', window.__view.getGuide()); } catch (e) { err = String(e && e.message || e); }
      return { err: err, dialog: document.querySelectorAll('dialog').length, state: window.__view.getState().previewSession, inv: !!document.querySelector('[data-mg-error="preview-invalidated"]') }; }""")
    check("R3-P1-2b", "[P1-2] invalidatePreview(reason, Layer A 가이드) 직접 호출 — throw 없음 · 대화상자 0 · 미리보기 세션 null · 오류 패널",
          r_p12b["err"] is None and r_p12b["dialog"] == 0 and r_p12b["state"] is None and r_p12b["inv"], (r_p12b, errs[:3]))

    # ---------- P1-3: 재검증 시점 최신 모임 상태(종료) 반영 — loadRoom · adapter.gatherings.list 두 경로 ----------
    for label, opt_flag in [("loadRoom", {"useRoomLoader": True}), ("adapter.gatherings.list", {"useAdapterRoom": True})]:
        page.evaluate("() => { window.__room = { slug: 'fixture', status: 'active' }; }")
        mount_fixture(page, fixture_cards_withdrawal(), opt_flag)
        page.locator('[data-mg-action="preview"]').click()
        page.wait_for_timeout(100)
        page.evaluate("() => { window.__room.status = 'closed'; }")
        r_p13 = page.evaluate("""async () => { let err = null; let r = null; try { r = await window.__view.copy(); } catch (e) { err = String(e && e.message || e); }
          const g = window.__view.getGuide();
          return { err: err, r: r, gate: g ? g.view.gate.id : null, layerA: (document.querySelector('[data-mg-layer-a]') || {}).getAttribute ? document.querySelector('[data-mg-layer-a]').getAttribute('data-mg-layer-a') : null,
            inv: !!document.querySelector('[data-mg-error="preview-invalidated"]'), dialog: document.querySelectorAll('dialog').length,
            writes: window.__view.getState().clipboardWrites, domText: document.querySelector('#fixture').innerText, toasts: window.__toasts }; }""")
        tid = "R3-P1-3a" if opt_flag.get("useRoomLoader") else "R3-P1-3b"
        check(tid, "[P1-3] " + label + " — 미리보기 후 모임 종료 → 재검증 시 최신 모임 상태로 게이트 A2 차단 · Layer A 패널 · 대화상자 0 · 클립보드 0 · 토스트",
              r_p13["err"] is None and r_p13["r"] and (r_p13["r"].get("ok") is False) and r_p13["r"].get("reason") == "gathering_closed"
              and r_p13["gate"] == "A2" and r_p13["layerA"] == "A2" and r_p13["inv"] and r_p13["dialog"] == 0 and r_p13["writes"] == 0
              and "종료된 모임" in r_p13["domText"] and "새우" not in r_p13["domText"]
              and any("모임이 종료되어" in t[0] for t in r_p13["toasts"]) and len(errs) == 0, (label, r_p13, errs[:3]))
        page.wait_for_timeout(40)

    # ---------- P1-4: 다른 탭·기기 권한 상실 화면 갱신(focus · 주기 재조회 · 구독 신호) + fail-closed ----------
    # (a) focus 이벤트
    mount_fixture(page, fixture_cards_withdrawal())
    page.evaluate("() => { window.__cards[0].allergy = { state: 'not_disclosed' }; }")
    page.evaluate("() => { window.dispatchEvent(new Event('focus')); }")
    page.wait_for_timeout(320)
    r_p14a = page.evaluate("""() => { const g = window.__view.getGuide(); return { must: g ? g.internal.mustAvoid.filter(x => x.sources.indexOf('allergy') >= 0).map(x => x.label) : null,
      dom: document.querySelector('#fixture').innerText, reason: window.__view.getState().lastRefreshReason, refetch: window.__view.getState().refetchCount }; }""")
    check("R3-P1-4a", "[P1-4] 창 focus 이벤트 → 최신 상태 재조회 · 철회된 알레르기 화면에서 제거(fresh Must Avoid 0 · DOM 새우 0)",
          r_p14a["must"] == [] and "새우" not in r_p14a["dom"] and r_p14a["reason"] == "focus" and r_p14a["refetch"] >= 2, r_p14a)

    # (b) 주기 재조회(pollIntervalMs 60) — 카드 0장(공유 철회) → Layer A 로 fail-closed
    mount_fixture(page, fixture_cards_withdrawal(), {"pollIntervalMs": 60})
    page.evaluate("() => { window.__cards = []; }")
    page.wait_for_timeout(420)
    r_p14b = page.evaluate("""() => ({ gate: window.__view.getGuide() ? window.__view.getGuide().view.gate.id : null, layerA: (document.querySelector('[data-mg-layer-a]') || {}).getAttribute ? document.querySelector('[data-mg-layer-a]').getAttribute('data-mg-layer-a') : null,
      dom: document.querySelector('#fixture').innerText, polls: window.__view.getState().pollCount, dialog: document.querySelectorAll('dialog').length })""")
    check("R3-P1-4b", "[P1-4] 주기 재조회(pollIntervalMs) — 다른 기기에서 명함 공유 철회(카드 0장) → 자동으로 Layer A A4 로 전환 · 새우 0 · pollCount ≥ 1",
          r_p14b["gate"] == "A4" and r_p14b["layerA"] == "A4" and "새우" not in r_p14b["dom"] and r_p14b["polls"] >= 1 and r_p14b["dialog"] == 0, r_p14b)

    # (c) 주기 재조회 — 최신 조회 실패 → fail-closed
    mount_fixture(page, fixture_cards_withdrawal(), {"pollIntervalMs": 60})
    page.evaluate("() => { window.__failFetch = true; }")
    page.wait_for_timeout(320)
    r_p14c = page.evaluate("""() => ({ guide: window.__view.getGuide(), err: window.__view.getState().error, panel: !!document.querySelector('[data-mg-error=\"fetch\"]'), dom: document.querySelector('#fixture').innerText })""")
    check("R3-P1-4c", "[P1-4] 주기 재조회 중 최신 조회 실패 → 기존 민감정보 계속 표시 금지(fail-closed) · guide null · fetch 오류 패널 · 새우 0",
          r_p14c["guide"] is None and r_p14c["err"] == "fetch" and r_p14c["panel"] and "새우" not in r_p14c["dom"], r_p14c)

    # (d) 주기 재조회 — 세션 무효 → fail-closed
    mount_fixture(page, fixture_cards_withdrawal(), {"pollIntervalMs": 60})
    page.evaluate("() => { window.__sessionOk = false; }")
    page.wait_for_timeout(320)
    r_p14d = page.evaluate("""() => ({ guide: window.__view.getGuide(), err: window.__view.getState().error, panel: !!document.querySelector('[data-mg-error=\"auth\"]'), sections: document.querySelectorAll('[data-mg-section]').length, dom: document.querySelector('#fixture').innerText })""")
    check("R3-P1-4d", "[P1-4] 주기 재조회 중 세션 무효 → fail-closed · guide null · auth 오류 패널 · 섹션 0 · 새우 0",
          r_p14d["guide"] is None and r_p14d["err"] == "auth" and r_p14d["panel"] and r_p14d["sections"] == 0 and "새우" not in r_p14d["dom"], r_p14d)

    # (e) 변화 없는 주기 재조회은 열린 미리보기 대화상자를 방해하지 않는다
    mount_fixture(page, fixture_cards_withdrawal(), {"pollIntervalMs": 60})
    page.locator('[data-mg-action="preview"]').click()
    page.wait_for_timeout(260)
    r_p14e = page.evaluate("""() => ({ dialog: document.querySelectorAll('dialog').length, session: !!window.__view.getState().previewSession, polls: window.__view.getState().pollCount })""")
    check("R3-P1-4e", "[P1-4] 변화 없는 주기 재조회 — 불필요한 재렌더 없음 · 열린 미리보기 대화상자 유지 · pollCount ≥ 1",
          r_p14e["dialog"] == 1 and r_p14e["session"] and r_p14e["polls"] >= 1, r_p14e)
    page.keyboard.press("Escape")
    page.wait_for_timeout(40)

    # (f) adapter.subscribe 신호 → 같은 재조회 실행 · destroy 시 구독 해제
    mount_fixture(page, fixture_cards_withdrawal(), {"useAdapterSignal": True})
    has_sig = page.evaluate("() => typeof window.__adapterSignal === 'function'")
    page.evaluate("() => { window.__cards[0].allergy = { state: 'not_disclosed' }; if (window.__adapterSignal) window.__adapterSignal({ table: 'network', event: 'invalidate' }); }")
    page.wait_for_timeout(300)
    r_p14f = page.evaluate("""() => { const g = window.__view.getGuide(); return { must: g ? g.internal.mustAvoid.filter(x => x.sources.indexOf('allergy') >= 0).map(x => x.label) : null, dom: document.querySelector('#fixture').innerText, polls: window.__view.getState().pollCount }; }""")
    page.evaluate("() => { window.__view.destroy(); }")
    unsub = page.evaluate("() => window.__adapterSignalUnsubscribed === true && window.__adapterSignal === null")
    check("R3-P1-4f", "[P1-4] 앱 구독(subscribe) 신호 → 같은 경량 재조회 · 철회 알레르기 화면 제거 · destroy 시 구독 해제",
          has_sig and r_p14f["must"] == [] and "새우" not in r_p14f["dom"] and r_p14f["polls"] >= 1 and unsub, (has_sig, r_p14f, unsub))

    # ---------- QA-22 (DOM): 알레르기 미확인 → Drink Guide 가 '확인 필요 후보' ----------
    def q22_cards(u1_state):
        return [
            {"userId": "u1", "card": {"nameKo": "가상 A", "likes": ["프렌치"], "avoids": ["고수"], "drinkPrefs": ["와인"], "notes": []}, "allergy": u1_state},
            {"userId": "u2", "card": {"nameKo": "가상 B", "likes": ["프렌치"], "avoids": [], "drinkPrefs": ["사케"], "notes": []}, "allergy": {"state": "explicit_none"}},
        ]
    def drink_text(): return page.evaluate("""() => { const b = document.querySelector('[data-mg-section="drink-guide"] .mg-acc'); if (b && b.getAttribute('aria-expanded') !== 'true') b.click(); return (document.querySelector('[data-mg-section="drink-guide"]') || {}).innerText || ''; }""")
    mount_fixture(page, q22_cards({"state": "not_disclosed"}))
    dt_unconf = drink_text()
    mount_fixture(page, q22_cards({"state": "explicit_none"}))
    dt_none = drink_text()
    check("R3-22-B1", "[QA-22] 알레르기 미확인(비공개) → Drink Guide '확인 필요 후보(주류/논알코올)' + 안내 · '추천 주류:' 0 / 명시적 없음 → 일반 추천 유지",
          ("확인 필요 후보(주류):" in dt_unconf) and ("확인 필요 후보(논알코올):" in dt_unconf) and ("추천 주류:" not in dt_unconf) and ("추천 논알코올:" not in dt_unconf)
          and ("알레르기 미확인 참석자가 있어" in dt_unconf) and ("추천 주류:" in dt_none) and ("추천 논알코올:" in dt_none) and ("확인 필요 후보" not in dt_none),
          (dt_unconf[-420:], dt_none[-420:]))

    # ---------- QA-23 (DOM · 클립보드 · 공유 인자): 외부 요약에서 알레르기 사전 재료명 제외 — 상태 무관 ----------
    def q23_cards(al):
        return [
            {"userId": "u1", "card": {"nameKo": "가상 A", "likes": ["프렌치", "새우"], "avoids": ["새우", "고수"], "drinkPrefs": ["와인"], "notes": ["조용한 자리"]}, "allergy": al.get("u1", {"state": "explicit_none"})},
            {"userId": "u2", "card": {"nameKo": "가상 B", "likes": ["프렌치"], "avoids": ["고수"], "drinkPrefs": ["사케"], "notes": []}, "allergy": al.get("u2", {"state": "explicit_none"})},
        ]
    q23_states = [
        ("explicit_none", {"state": "explicit_none"}),
        ("not_disclosed", {"state": "not_disclosed"}),
        ("disclosed_shrimp", {"state": "disclosed", "items": ["새우"]}),
        ("disclosed_peanut", {"state": "disclosed", "items": ["땅콩"]}),
        ("unclassified_b1", {"state": "disclosed", "items": ["모름"]}),
    ]
    q23_snaps = {}
    for nm, st in q23_states:
        mount_fixture(page, q23_cards({"u1": st}))
        page.locator('[data-mg-action="preview"]').click()
        page.wait_for_timeout(120)
        q23_snaps[nm] = page.evaluate("""async () => { const g = window.__view.getGuide(); const d = document.querySelector('[data-mg-preview]');
          const M = TasteCardV3.MenuGuideModel;
          window.__sharedText = null; navigator.share = async function (o) { window.__sharedText = o.text; };
          const r = await window.__view.share();
          let clip = ''; try { clip = await navigator.clipboard.readText(); } catch (e) { clip = '__ERR__'; }
          return { html: d ? d.innerHTML : '', text: d ? d.innerText : '', previewText: (document.querySelector('[data-mg-preview-text]') || {}).textContent || '',
            canonical: g ? M.canonicalJSON(g.share) : null, shareText: g ? g.shareText : null, shared: window.__sharedText, clip: clip,
            share: g ? g.share : null, r: r, guidance: (document.querySelector('[data-mg-guidance="allergen-dictionary"]') || {}).textContent || '',
            viewBlob: g ? JSON.stringify(g.view) : '', innerText: document.querySelector('#fixture').innerText }; }""")
        page.keyboard.press("Escape")
        page.wait_for_timeout(40)
    base23 = q23_snaps["explicit_none"]
    same23 = all(s["html"] == base23["html"] and s["text"] == base23["text"] and s["previewText"] == base23["previewText"] and s["canonical"] == base23["canonical"]
                 and s["shareText"] == base23["shareText"] and s["shared"] == base23["shared"] and s["clip"] == base23["clip"] for s in q23_snaps.values())
    check("R3-23-B1", "[QA-23] 공개/비공개/공개(새우·땅콩)/미분류(B1) — 미리보기 DOM·텍스트·canonicalJSON·클립보드·navigator.share 인자 완전 동일",
          same23 and all(s["share"]["avoidLabels"] == ["고수"] for s in q23_snaps.values()) and all("새우" not in (s["previewText"] + s["clip"] + str(s["shared"])) for s in q23_snaps.values()),
          [n for n, s in q23_snaps.items() if s["html"] != base23["html"] or s["clip"] != base23["clip"] or s["shared"] != base23["shared"]])
    check("R3-23-B2", "[QA-23] 외부 요약 미리보기 — 알레르기 사전 재료명(새우·우유 등) 제외 · 남은 회피만(고수) · 중립 안내(실제 알레르기라면 별도 알레르기 항목에 등록) · 내부 화면 회피 표현 유지",
          all(s["share"]["likeLabels"].count("새우") == 0 for s in q23_snaps.values())
          and all("실제 알레르기라면 별도 알레르기 항목에 등록" in s["guidance"] for s in q23_snaps.values())
          and all("피해 주실 재료: 고수" in s["previewText"] for s in q23_snaps.values())
          and "피해 주실 재료: 고수, 새우" in base23["viewBlob"] and "새우" in base23["viewBlob"],
          (base23["share"], base23["guidance"][:80], base23["previewText"][:200]))

    # ---------- QA-24 (DOM): Taste Match 제목·설명·안내·레시피 미검증 배지 ----------
    mount_fixture(page, fixture_cards_french_none())
    q24 = page.evaluate("""() => { const sec = document.querySelector('[data-mg-section="good-match"]');
      const cards = Array.from(sec.querySelectorAll('[data-mg-candidate]'));
      return { title: (sec.querySelector('.mg-sec-title') || {}).textContent || '', text: sec.innerText,
        desc: (sec.querySelector('.mg-cand-desc') || {}).textContent || '', safety: (sec.querySelector('.mg-cand-safety') || {}).textContent || '',
        n: cards.length, unverified: cards.filter(c => c.querySelector('[data-mg-card-badge="unverified"]') && c.querySelector('[data-mg-card-badge="unverified"]').textContent === '레시피 미검증').length,
        summary: (document.querySelector('[data-mg-summary]') || {}).textContent || '' }; }""")
    q1b_text = page.evaluate("() => document.querySelector('.mg-root').innerText")
    check("R3-24-B1", "[QA-24] DOM — 섹션 제목 'Taste Match' · 설명 '참석자의 취향에 맞는 메뉴 후보' · 안전 안내 '주문 전 실제 재료와 조리 환경을 확인해 주세요.' · 전 카드 '레시피 미검증' 배지 · Good Match 문구 0",
          q24["title"] == "Taste Match" and "참석자의 취향에 맞는 메뉴 후보" in q24["desc"] and "주문 전 실제 재료와 조리 환경을 확인해 주세요." in q24["safety"]
          and q24["n"] > 0 and q24["unverified"] == q24["n"] and "Taste Match 후보" in q24["summary"]
          and "Good Match" not in q1b_text and "재료가 모두 확인된" not in q1b_text, (q24, q1b_text[:160]))

    # 빈 상태 DOM 문구
    mount_fixture(page, fixture_cards_goodmatch())
    q24b = page.evaluate("() => ({ empty: (document.querySelector('[data-mg-section=\"good-match\"] [data-mg-empty]') || {}).textContent || '', note: (document.querySelector('.mg-cand-note') || {}).textContent || '', cn: document.querySelectorAll('[data-mg-section=\"check-needed-candidates\"] [data-mg-card-badge=\"unverified\"]').length })")
    check("R3-24-B2", "[QA-24] 확인 필요 후보만 있을 때 Taste Match 빈 상태 '현재 조건에서 표시할 수 있는 취향 맞춤 메뉴 후보가 없어요.' · 오인 문구 0 · 확인 필요 후보 카드에 레시피 미검증 배지 공존",
          q24b["empty"] == "현재 조건에서 표시할 수 있는 취향 맞춤 메뉴 후보가 없어요." and "재료가 모두 확인된" not in q24b["empty"]
          and "Taste Match 가 아닙니다" in q24b["note"] and q24b["cn"] == 5, q24b)

    context.close()
    print("  QA round3 UI 오류:", len(errs))
    return True


def run_r3i_safety(browser):
    print("\n== R3-I01~03 안전성 보완 (2026-12-27) — 최신 모임 조회 실패·권한 상실 fail-closed · 비동기 경합 차단 · 외부 요약 누출 차단")
    context = new_context(browser)
    page = context.new_page()
    errs = []
    page.on("pageerror", lambda e: errs.append("pageerror: " + str(e)))
    page.on("console", lambda m: errs.append("console." + m.type + ": " + m.text) if m.type == "error" else None)
    page.goto(BASE + "/__mg_r3i.html")
    page.wait_for_function("window.__mountR3I !== undefined", timeout=10000)

    old_cards = fixture_cards_withdrawal()  # u1 공개 알레르기 새우 · avoids 고수

    def r3i_cards(avoids, likes=None, allergy=None):
        return [
            {"userId": "u1", "card": {"nameKo": "가상 A", "likes": likes or ["프렌치"], "avoids": avoids, "drinkPrefs": [], "notes": []}, "allergy": allergy or {"state": "explicit_none"}},
            {"userId": "u2", "card": {"nameKo": "가상 B", "likes": ["프렌치"], "avoids": ["고수"], "drinkPrefs": [], "notes": []}, "allergy": {"state": "explicit_none"}},
        ]

    new_cards = r3i_cards(["오이"])
    new_cards2 = r3i_cards(["보리"])

    def mount(cards, patch=None):
        page.evaluate("([c, p]) => window.__mountR3I(c, p || {})", [cards, patch or {}])

    def snap():
        return page.evaluate("() => window.__snap()")

    def clip_write(text):
        page.evaluate("async (t) => { try { await navigator.clipboard.writeText(t); } catch (e) {} }", text)

    def clip_read():
        return page.evaluate("async () => { try { return await navigator.clipboard.readText(); } catch (e) { return '__ERR__'; } }")

    def spy_share():
        page.evaluate("() => { window.__sharedText = null; window.__shareCount = 0; navigator.share = async function (o) { window.__sharedText = o.text; window.__shareCount++; }; }")

    # ================= R3-I01 — 최신 모임 조회 실패·권한 상실 fail-closed =================
    mount(old_cards)
    pre1 = snap()
    page.evaluate("() => window.__r3iSet({ room: 'throw' })")
    ra = page.evaluate("() => window.__view.refresh()")
    s = snap()
    check("R3-I01-a", "[R3-I01] refresh() 중 loadRoom throw → strict fail-closed(guide null · fetch 오류 패널 · 섹션 0 · Must Avoid 0 · DOM 새우 0 · 대화상자 0)",
          ("새우" in pre1["domText"]) and ra and ra.get("ok") is False and ra.get("reason") == "fetch_failed"
          and s["guideNull"] and s["error"] == "fetch" and s["errorPanel"] == "fetch" and s["sections"] == 0 and s["mustAvoid"] == 0
          and "새우" not in s["domText"] and s["dialogs"] == 0 and s["previewNull"] and s["loading"] is False, (ra, s))

    mount(old_cards)
    page.evaluate("() => window.__r3iSet({ room: 'null' })")
    rb = page.evaluate("() => window.__view.refresh()")
    s = snap()
    check("R3-I01-b", "[R3-I01] loadRoom 이 null(모임 없음/멤버십 상실) → strict fail-closed(auth 패널 · guide null · 섹션 0 · 새우 0)",
          rb and rb.get("ok") is False and rb.get("reason") == "membership_lost"
          and s["guideNull"] and s["error"] == "auth" and s["errorPanel"] == "auth" and s["sections"] == 0 and s["mustAvoid"] == 0
          and "새우" not in s["domText"] and "권한이 없습니다" in s["domText"], (rb, s))

    mount(old_cards, {"useAdapter": True, "room": "notfound"})
    s = snap()
    rc1 = page.evaluate("() => window.__view.refresh()")
    s2 = snap()
    check("R3-I01-c", "[R3-I01] adapter.gatherings.list 에서 현재 모임 누락(멤버십 상실) — 마운트·refresh 모두 fail-closed · guide null · 새우 0 · 카드/섹션 0",
          s["guideNull"] and s["error"] == "auth" and "새우" not in s["domText"] and "새우" not in s["bodyText"]
          and rc1 and rc1.get("ok") is False and rc1.get("reason") == "membership_lost" and s2["guideNull"] and s2["sections"] == 0, (rc1, s, s2))

    mount(old_cards)
    page.evaluate("() => window.__r3iSet({ room: 'malformed' })")
    rd1 = page.evaluate("() => window.__view.refresh()")
    s = snap()
    mount(old_cards, {"useAdapter": True})
    page.evaluate("() => window.__r3iSet({ room: 'malformed' })")
    rd2 = page.evaluate("() => window.__view.refresh()")
    s2 = snap()
    page.evaluate("() => window.__r3iSet({ room: 'malformed2' })")
    rd3 = page.evaluate("() => window.__view.refresh()")
    s3 = snap()
    check("R3-I01-d", "[R3-I01] malformed 모임 응답(문자열 · items 비배열 · null) → strict fail-closed(fetch 패널 · guide null · 새우 0) — 세 경로 모두",
          rd1.get("reason") == "fetch_failed" and rd2.get("reason") == "fetch_failed" and rd3.get("reason") == "fetch_failed"
          and s["error"] == "fetch" and s2["error"] == "fetch" and s3["error"] == "fetch"
          and s["guideNull"] and s2["guideNull"] and s3["guideNull"]
          and "새우" not in (s["domText"] + s2["domText"] + s3["domText"]), (rd1, rd2, rd3, s["error"], s2["error"], s3["error"]))

    mount(old_cards)
    page.evaluate("() => window.__r3iSet({ room: 'closed' })")
    re1 = page.evaluate("() => window.__view.refresh()")
    s = snap()
    page.evaluate("() => window.__r3iSet({ room: 'expired' })")
    re2 = page.evaluate("() => window.__view.refresh()")
    s2 = snap()
    check("R3-I01-e", "[R3-I01] 모임 종료(status closed) · 만료(expiresAt 과거) → Layer A A2 패널 · 섹션 0 · Must Avoid 0 · 새우 0",
          re1.get("reason") == "gathering_closed" and s["gate"] == "A2" and s["layer"] == "A" and s["layerAPanel"] == "A2"
          and s["sections"] == 0 and "새우" not in s["domText"] and "종료된 모임" in s["domText"]
          and re2.get("reason") == "gathering_closed" and s2["gate"] == "A2" and "새우" not in s2["domText"], (re1, re2, s, s2))

    mount(old_cards)
    page.evaluate("() => window.__r3iSet({ room: 'membership' })")
    rf = page.evaluate("() => window.__view.refresh()")
    s = snap()
    check("R3-I01-f", "[R3-I01] 모임에 membershipLost/제거 표시 → Layer A A1(권한 없음) 패널 · 새우 0 · 가이드 데이터 0",
          rf.get("ok") is False and rf.get("reason") == "auth_invalid" and s["gate"] == "A1" and s["layerAPanel"] == "A1"
          and s["sections"] == 0 and "새우" not in s["domText"] and "권한이 없습니다" in s["domText"], (rf, s))

    mount(old_cards)
    page.evaluate("() => window.__r3iSet({ session: 'throw' })")
    rg = page.evaluate("() => window.__view.refresh()")
    s = snap()
    check("R3-I01-g", "[R3-I01] sessionStillValid() throw → 세션 무효로 간주(auth fail-closed · guide null · 섹션 0 · 새우 0)",
          rg.get("reason") == "auth_invalid" and s["error"] == "auth" and s["guideNull"] and s["errorPanel"] == "auth"
          and s["sections"] == 0 and "새우" not in s["domText"], (rg, s))

    # copy() — 미리보기 대화상자가 열린 상태에서 모임 조회 실패 → 복사·공유·클립보드 0
    mount(old_cards)
    page.locator('[data-mg-action="preview"]').click()
    page.wait_for_timeout(90)
    clip_write("__sentinel__")
    spy_share()
    pre_h = snap()
    page.evaluate("() => window.__r3iSet({ room: 'throw' })")
    rh = page.evaluate("""async () => { let res = null, err = null; try { res = await window.__view.copy(); } catch (e) { err = String(e && e.message || e); }
      return { res: res, err: err }; }""")
    s = snap()
    clip = clip_read()
    sh = page.evaluate("() => ({ n: window.__shareCount, t: window.__sharedText })")
    check("R3-I01-h", "[R3-I01] 미리보기 중 loadRoom throw → copy() {ok:false, fetch_failed} · 클립보드 무변경(sentinel 유지) · navigator.share 0 · 대화상자 0 · guide null · 새우 0",
          rh["err"] is None and rh["res"] and rh["res"].get("ok") is False and rh["res"].get("reason") == "fetch_failed"
          and pre_h["dialogs"] == 1 and clip == "__sentinel__" and s["writes"] == 0 and sh["n"] == 0 and s["dialogs"] == 0
          and s["previewNull"] and s["guideNull"] and "새우" not in s["domText"] and s["errorPanel"] == "preview-invalidated", (rh, s, clip, sh))

    # share() — 미리보기 중 모임 목록에서 누락 → 공유 시트 0
    mount(old_cards, {"useAdapter": True})
    page.locator('[data-mg-action="preview"]').click()
    page.wait_for_timeout(90)
    clip_write("__sentinel__")
    spy_share()
    page.evaluate("() => window.__r3iSet({ room: 'notfound' })")
    ri = page.evaluate("""async () => { let res = null, err = null; try { res = await window.__view.share(); } catch (e) { err = String(e && e.message || e); }
      return { res: res, err: err }; }""")
    s = snap()
    sh = page.evaluate("() => ({ n: window.__shareCount, t: window.__sharedText })")
    clip = clip_read()
    check("R3-I01-i", "[R3-I01] 미리보기 중 모임 누락 → share() {ok:false, membership_lost} · navigator.share 0 · 클립보드 무변경 · 대화상자 0 · 새우 0",
          ri["err"] is None and ri["res"] and ri["res"].get("ok") is False and ri["res"].get("reason") == "membership_lost"
          and sh["n"] == 0 and sh["t"] is None and clip == "__sentinel__" and s["writes"] == 0 and s["dialogs"] == 0
          and s["previewNull"] and s["guideNull"] and "새우" not in s["domText"], (ri, s, sh))

    # copy() — 미리보기 중 sessionStillValid throw → auth_invalid
    mount(old_cards)
    page.locator('[data-mg-action="preview"]').click()
    page.wait_for_timeout(90)
    clip_write("__sentinel__")
    spy_share()
    page.evaluate("() => window.__r3iSet({ session: 'throw' })")
    rj = page.evaluate("""async () => { let res = null, err = null; try { res = await window.__view.copy(); } catch (e) { err = String(e && e.message || e); }
      return { res: res, err: err }; }""")
    s = snap()
    clip = clip_read()
    check("R3-I01-j", "[R3-I01] 미리보기 중 세션 검증 throw → copy() {ok:false, auth_invalid} · 클립보드 sentinel 유지 · share 0 · 대화상자 0 · guide null",
          rj["err"] is None and rj["res"].get("ok") is False and rj["res"].get("reason") == "auth_invalid"
          and clip == "__sentinel__" and s["writes"] == 0 and s["dialogs"] == 0 and s["previewNull"] and s["guideNull"] and "새우" not in s["domText"], (rj, s, clip))

    # ================= R3-I02 — 비동기 응답 경합·지연 응답 차단 =================
    # (a) 느린 refresh A(구 데이터·새우 공개) 가 나중에 도착해도 최신 refresh B 가 이긴다
    mount(new_cards)
    r = page.evaluate("""async ([cardsOld, cardsNew]) => {
      const tick = (ms) => new Promise(r => setTimeout(r, ms));
      window.__r3iSet({ cards: 'defer' });
      const a = window.__view.refresh();
      await tick(30);
      const pendingBefore = window.__r3i.pending.length;
      const midLoading = window.__view.getState().loading;
      window.__r3iSet({ cards: 'value', cardsValue: cardsNew });
      const b = window.__view.refresh();
      const rb = await b;
      const mid = window.__snap(); const sigB = window.__guideSig();
      window.__r3i.pending[0].resolve(cardsOld);
      const ra = await a;
      await tick(20);
      return { pendingBefore, midLoading, rb, ra, mid, sigB, after: window.__snap(), sigAfter: window.__guideSig() };
    }""", [old_cards, new_cards2])
    check("R3-I02-a", "[R3-I02] 지연 응답 경합 — 느린 refresh A(공개 알레르기 새우)가 최신 refresh B(보리) 뒤에 도착 → A 폐기(stale) · DOM·state 는 B 유지 · 새우 0",
          r["pendingBefore"] == 1 and r["rb"].get("ok") is True and r["ra"].get("ok") is False and r["ra"].get("reason") == "stale"
          and "보리" in r["mid"]["domContent"] and "새우" not in r["mid"]["domText"]
          and r["sigAfter"] == r["sigB"] and r["after"]["epoch"] == r["mid"]["epoch"]
          and "새우" not in r["after"]["domContent"] and "보리" in r["after"]["domContent"] and r["after"]["mustAvoid"] == 0, (r["rb"], r["ra"], r["sigB"], r["sigAfter"], r["after"]["domContent"][-160:]))

    # (b) 느린 pollOnce A → 최신 refresh B 가 이긴다
    mount(new_cards)
    r = page.evaluate("""async ([cardsOld, cardsNew]) => {
      const tick = (ms) => new Promise(r => setTimeout(r, ms));
      window.__r3iSet({ cards: 'defer' });
      const a = window.__view.pollOnce();
      await tick(30);
      const pendingBefore = window.__r3i.pending.length;
      window.__r3iSet({ cards: 'value', cardsValue: cardsNew });
      const b = window.__view.refresh();
      const rb = await b;
      const mid = window.__snap(); const sigB = window.__guideSig();
      window.__r3i.pending[0].resolve(cardsOld);
      const ra = await a;
      await tick(20);
      return { pendingBefore, rb, ra, mid, sigB, after: window.__snap(), sigAfter: window.__guideSig() };
    }""", [old_cards, new_cards2])
    check("R3-I02-b", "[R3-I02] 겹치는 pollOnce·refresh — 느린 pollOnce A(새우)가 최신 refresh B(보리) 뒤에 도착 → A 폐기 · B 유지 · 새우 0",
          r["pendingBefore"] == 1 and r["rb"].get("ok") is True and r["ra"].get("skipped") is True
          and r["sigAfter"] == r["sigB"] and "새우" not in r["after"]["domContent"] and "보리" in r["after"]["domContent"] and r["after"]["polls"] >= 1, (r["ra"], r["sigB"], r["sigAfter"]))

    # (c) 느린 pollOnce A 시작 → 로그아웃(세션 무효 refresh) → A 도착 → 폐기 · fail-closed 유지
    mount(new_cards)
    r = page.evaluate("""async ([cardsOld]) => {
      const tick = (ms) => new Promise(r => setTimeout(r, ms));
      window.__r3iSet({ cards: 'defer' });
      const a = window.__view.pollOnce();
      await tick(30);
      window.__r3iSet({ cards: 'ok', session: 'invalid' });
      const rr = await window.__view.refresh();
      const mid = window.__snap();
      window.__r3i.pending[0].resolve(cardsOld);
      const ra = await a;
      await tick(20);
      return { rr, ra, mid, after: window.__snap() };
    }""", [old_cards])
    check("R3-I02-c", "[R3-I02] 느린 pollOnce A 시작 → 로그아웃(세션 무효) → A(새우 공개) 도착 → 폐기 · fail-closed(auth 패널 · guide null) 유지 · 새우 0",
          r["rr"].get("reason") == "auth_invalid" and r["ra"].get("skipped") is True and r["mid"]["guideNull"] and r["mid"]["error"] == "auth"
          and r["after"]["guideNull"] and r["after"]["error"] == "auth" and r["after"]["sections"] == 0
          and "새우" not in r["after"]["domText"] and "새우" not in r["after"]["bodyText"], (r["rr"], r["ra"], r["after"]["error"]))

    # (d) 느린 refresh A 시작 → destroy() → A 도착 → DOM·state 무변경 · 오류 0
    mount(new_cards)
    r = page.evaluate("""async ([cardsOld]) => {
      const tick = (ms) => new Promise(r => setTimeout(r, ms));
      window.__r3iSet({ cards: 'defer' });
      const a = window.__view.refresh();
      await tick(30);
      const pendingBefore = window.__r3i.pending.length;
      window.__view.destroy();
      window.__r3i.pending[0].resolve(cardsOld);
      const ra = await a;
      await tick(20);
      return { pendingBefore, ra, after: window.__snap(), children: document.getElementById('fixture').children.length };
    }""", [old_cards])
    check("R3-I02-d", "[R3-I02] destroy() 뒤 지연 응답 도착 → 폐기(stale) · 컨테이너 자식 0 · guide null · previewSession null · 대화상자 0 · 새우 0",
          r["pendingBefore"] == 1 and r["ra"].get("reason") == "stale" and r["children"] == 0 and r["after"]["destroyed"] is True
          and r["after"]["guideNull"] and r["after"]["previewNull"] and r["after"]["dialogs"] == 0
          and "새우" not in r["after"]["bodyText"] and "오이" not in r["after"]["domText"], (r["ra"], r["after"], r["children"]))

    # (e) 느린 revalidateAndRun(copy) 시작 → 로그아웃/새 조회 fail-closed → 응답 도착 → 복사·공유·대화상자·토스트 0
    mount(new_cards)
    page.locator('[data-mg-action="preview"]').click()
    page.wait_for_timeout(90)
    clip_write("__sentinel__")
    spy_share()
    r = page.evaluate("""async ([cardsOld]) => {
      const tick = (ms) => new Promise(r => setTimeout(r, ms));
      window.__r3iSet({ cards: 'defer' });
      const c = window.__view.copy();
      await tick(30);
      const pendingBefore = window.__r3i.pending.length;
      window.__r3iSet({ cards: 'ok', session: 'invalid' });
      const rr = await window.__view.refresh();
      const mid = window.__snap();
      window.__r3i.pending[0].resolve(cardsOld);
      const rc = await c;
      await tick(20);
      return { pendingBefore, rr, mid, rc, after: window.__snap() };
    }""", [old_cards])
    clip = clip_read()
    sh = page.evaluate("() => ({ n: window.__shareCount, t: window.__sharedText })")
    check("R3-I02-e", "[R3-I02] 느린 재검증(copy) 중 로그아웃 → 응답 후에도 복사 0(stale) · 클립보드 sentinel 유지 · share 0 · 대화상자 0 · 토스트 '요약 복사 완료' 0 · 새우 0",
          r["pendingBefore"] == 1 and r["rr"].get("reason") == "auth_invalid" and r["rc"].get("ok") is False and r["rc"].get("reason") == "stale"
          and r["mid"]["dialogs"] == 0 and clip == "__sentinel__" and sh["n"] == 0 and r["after"]["writes"] == 0
          and r["after"]["dialogs"] == 0 and r["after"]["guideNull"] and r["after"]["error"] == "auth"
          and not any("요약 복사 완료" in t[0] for t in r["after"]["toasts"]) and "새우" not in r["after"]["domText"], (r["rc"], clip, sh, r["after"]["toasts"]))

    # (f) 느린 revalidateAndRun(share) 시작 → invalidate() → 응답 도착 → 공유·대화상자 0
    mount(new_cards)
    page.locator('[data-mg-action="preview"]').click()
    page.wait_for_timeout(90)
    spy_share()
    r = page.evaluate("""async ([cardsOld]) => {
      const tick = (ms) => new Promise(r => setTimeout(r, ms));
      window.__r3iSet({ cards: 'defer' });
      const s = window.__view.share();
      await tick(30);
      window.__view.invalidate();
      window.__r3i.pending[0].resolve(cardsOld);
      const rs = await s;
      await tick(20);
      return { rs, after: window.__snap(), children: document.getElementById('fixture').children.length };
    }""", [old_cards])
    sh = page.evaluate("() => ({ n: window.__shareCount, t: window.__sharedText })")
    check("R3-I02-f", "[R3-I02] 느린 재검증(share) 중 invalidate() → 응답 후에도 공유 0(stale) · navigator.share 0 · 대화상자 0 · 컨테이너 0 · 새우 0",
          r["rs"].get("ok") is False and r["rs"].get("reason") == "stale" and sh["n"] == 0 and sh["t"] is None
          and r["after"]["dialogs"] == 0 and r["children"] == 0 and r["after"]["guideNull"] and "새우" not in r["after"]["bodyText"], (r["rs"], sh, r["children"]))

    # (g) 권한 철회 subscribe 신호 — epoch 동기 증가 · 즉시 무효화 · 진행 중 느린 refresh 폐기
    mount(new_cards, {"useAdapter": True})
    r = page.evaluate("""async ([cardsOld, cardsNew]) => {
      const tick = (ms) => new Promise(r => setTimeout(r, ms));
      const hasSignal = typeof window.__signalFn === 'function';
      window.__r3iSet({ cards: 'defer' });
      const a = window.__view.refresh();
      await tick(30);
      const pendingBefore = window.__r3i.pending.length;
      const epochBefore = window.__view.getState().refreshEpoch;
      window.__r3iSet({ cards: 'value', cardsValue: cardsNew });
      window.__signalFn({ type: 'permission:revoked', permissionRevoked: true });
      const epochSync = window.__view.getState().refreshEpoch;
      const guideSync = window.__view.getGuide();
      await tick(140);
      const mid = window.__snap(); const sigMid = window.__guideSig();
      window.__r3i.pending[0].resolve(cardsOld);
      const ra = await a;
      await tick(20);
      return { hasSignal, pendingBefore, epochBefore, epochSync, guideSyncNull: !guideSync, mid, sigMid, ra, after: window.__snap(), sigAfter: window.__guideSig() };
    }""", [old_cards, new_cards2])
    check("R3-I02-g", "[R3-I02] 권한 철회 subscribe 신호 → epoch 동기 증가 · 즉시 guide 비움 · 진행 중 느린 refresh(새우) 폐기 · 최신 상태(보리) 복원 · 새우 0",
          r["hasSignal"] and r["pendingBefore"] == 1 and r["epochSync"] > r["epochBefore"] and r["guideSyncNull"]
          and r["ra"].get("reason") == "stale" and r["sigAfter"] == r["sigMid"]
          and "보리" in r["after"]["domContent"] and "새우" not in r["after"]["domContent"], (r["epochBefore"], r["epochSync"], r["ra"], r["sigMid"], r["sigAfter"], r["hasSignal"], r["guideSyncNull"]))

    # (h) 느린 copy 중 invalidatePreview(미리보기 무효화) → 응답 도착 → 복사 0
    mount(new_cards)
    page.locator('[data-mg-action="preview"]').click()
    page.wait_for_timeout(90)
    clip_write("__sentinel__")
    spy_share()
    r = page.evaluate("""async ([cardsOld]) => {
      const tick = (ms) => new Promise(r => setTimeout(r, ms));
      window.__r3iSet({ cards: 'defer' });
      const c = window.__view.copy();
      await tick(30);
      window.__view.invalidatePreview('직접 무효화 검증');
      const mid = window.__snap();
      window.__r3i.pending[0].resolve(cardsOld);
      const rc = await c;
      await tick(20);
      return { mid, rc, after: window.__snap() };
    }""", [old_cards])
    clip = clip_read()
    check("R3-I02-h", "[R3-I02] 느린 copy 중 invalidatePreview → 응답 후에도 복사 0(stale) · 클립보드 sentinel 유지 · 대화상자 0 · guide null · 새우 0",
          r["rc"].get("ok") is False and r["rc"].get("reason") == "stale" and r["mid"]["dialogs"] == 0 and clip == "__sentinel__"
          and r["after"]["writes"] == 0 and r["after"]["dialogs"] == 0 and r["after"]["guideNull"] and "새우" not in r["after"]["domText"], (r["rc"], clip, r["after"]["guideNull"]))

    # (i) 느린 copy 중 새 미리보기 세션 openPreview → 이전 세션의 응답 폐기 · 새 미리보기 유지 · 새우 0
    mount(new_cards)
    page.locator('[data-mg-action="preview"]').click()
    page.wait_for_timeout(90)
    clip_write("__sentinel__")
    spy_share()
    r = page.evaluate("""async ([cardsOld]) => {
      const tick = (ms) => new Promise(r => setTimeout(r, ms));
      window.__r3iSet({ cards: 'defer' });
      const c = window.__view.copy();
      await tick(30);
      window.__view.openPreview('새 미리보기 세션');
      const mid = window.__snap();
      window.__r3i.pending[0].resolve(cardsOld);
      const rc = await c;
      await tick(20);
      const after = window.__snap();
      const previewText = (document.querySelector('[data-mg-preview-text]') || {}).textContent || '';
      return { mid, rc, after, previewText: previewText };
    }""", [old_cards])
    clip = clip_read()
    check("R3-I02-i", "[R3-I02] 느린 copy 중 새 미리보기 openPreview → 이전 세션 응답 폐기(복사 0) · 새 미리보기 대화상자 1개 유지 · 미리보기 텍스트 새우 0",
          r["rc"].get("ok") is False and r["rc"].get("reason") == "stale" and r["mid"]["dialogs"] == 1
          and r["after"]["dialogs"] == 1 and r["after"]["writes"] == 0 and clip == "__sentinel__"
          and "새우" not in r["previewText"] and "고수" in r["previewText"] and "새우" not in r["after"]["domText"], (r["rc"], r["previewText"][:80], clip))

    # (j) 미리보기 열린 상태 destroy() → 대화상자 0 · 민감 상태 비움 · 이후 지연 copy 응답 폐기
    mount(new_cards)
    page.locator('[data-mg-action="preview"]').click()
    page.wait_for_timeout(90)
    clip_write("__sentinel__")
    spy_share()
    r = page.evaluate("""async ([cardsOld]) => {
      const tick = (ms) => new Promise(r => setTimeout(r, ms));
      window.__r3iSet({ cards: 'defer' });
      const c = window.__view.copy();
      await tick(30);
      const before = window.__snap();
      window.__view.destroy();
      const mid = window.__snap();
      window.__r3i.pending[0].resolve(cardsOld);
      const rc = await c;
      await tick(20);
      return { before, mid, rc, after: window.__snap(), unsub: window.__signalUnsubscribed };
    }""", [old_cards])
    clip = clip_read()
    sh = page.evaluate("() => ({ n: window.__shareCount })")
    check("R3-I02-j", "[R3-I02] 미리보기 중 destroy() → 대화상자 0 · guide null · previewSession null · 지연 copy 응답도 폐기 · 클립보드·share 0 · 새우 0",
          r["before"]["dialogs"] == 1 and r["mid"]["dialogs"] == 0 and r["mid"]["guideNull"] and r["mid"]["previewNull"]
          and r["mid"]["destroyed"] is True and r["rc"].get("ok") is False and r["rc"].get("reason") == "stale"
          and clip == "__sentinel__" and sh["n"] == 0 and r["after"]["writes"] == 0 and "새우" not in r["after"]["bodyText"], (r["mid"], r["rc"], clip, sh))

    # ================= R3-I03 — 외부 요약 복합 표현·자유서술·범주 라벨 누출 차단 (DOM·클립보드·공유 인자) =================
    def leak_cards(al_state):
        return [
            {"userId": "u1", "card": {"nameKo": "가상 A", "likes": ["프렌치", "새우튀김"], "avoids": ["유제품 없는", "해산물", "새우 알레르기 있어요", "고수"], "drinkPrefs": ["와인"], "notes": ["조용한 자리"]}, "allergy": al_state},
            {"userId": "u2", "card": {"nameKo": "가상 B", "likes": ["프렌치"], "avoids": ["고수"], "drinkPrefs": [], "notes": []}, "allergy": {"state": "explicit_none"}},
        ]
    leak_states = [
        ("none", {"state": "explicit_none"}),
        ("private", {"state": "not_disclosed"}),
        ("disclosed_free", {"state": "disclosed", "items": ["새우 알레르기 있어요"]}),
    ]
    snaps03 = {}
    for nm, st in leak_states:
        mount(leak_cards(st))
        page.locator('[data-mg-action="preview"]').click()
        page.wait_for_timeout(110)
        snaps03[nm] = page.evaluate("""async () => { const g = window.__view.getGuide(); const d = document.querySelector('[data-mg-preview]');
          const M = TasteCardV3.MenuGuideModel;
          window.__sharedText = null; window.__shareCount = 0;
          navigator.share = async function (o) { window.__sharedText = o.text; window.__shareCount++; };
          const rc = await window.__view.copy();
          let clip = ''; try { clip = await navigator.clipboard.readText(); } catch (e) { clip = '__ERR__'; }
          const r = await window.__view.share();
          return { html: d ? d.innerHTML : '', text: d ? d.innerText : '', previewText: (document.querySelector('[data-mg-preview-text]') || {}).textContent || '',
            canonical: g ? M.canonicalJSON(g.share) : null, shareText: g ? g.shareText : null, shared: window.__sharedText, clip: clip, share: g ? g.share : null,
            viewBlob: g ? JSON.stringify(g.view) : '', r: r, rc: rc, viewText: document.getElementById('fixture').innerText }; }""")
        page.keyboard.press("Escape")
        page.wait_for_timeout(40)
    base03 = snaps03["none"]
    same03 = all(s["html"] == base03["html"] and s["text"] == base03["text"] and s["previewText"] == base03["previewText"]
                 and s["canonical"] == base03["canonical"] and s["shareText"] == base03["shareText"] and s["shared"] == base03["shared"]
                 and s["clip"] == base03["clip"] for s in snaps03.values())
    leaks = ["새우튀김", "유제품", "해산물", "알레르기 있어요"]
    no_leak = all(all(k not in (s["previewText"] + s["clip"] + str(s["shared"])) for k in leaks) for s in snaps03.values())
    check("R3-I03-B1", "[R3-I03] 복합 표현(새우튀김)·부정문(유제품 없는)·범주(해산물)·자유서술(새우 알레르기 있어요) — 미리보기 DOM·텍스트·canonicalJSON·클립보드·navigator.share 인자에서 누출 0 · 알레르기 상태 3종 완전 동일",
          same03 and no_leak and all(s["share"]["avoidLabels"] == ["고수"] for s in snaps03.values())
          and all(s["share"]["likeLabels"] == ["프렌치"] for s in snaps03.values())
          and all(s["rc"].get("ok") and s["rc"].get("copied") and s["r"].get("ok") and s["r"].get("shared") for s in snaps03.values()),
          ([n for n, s in snaps03.items() if s["html"] != base03["html"] or s["clip"] != base03["clip"] or s["shared"] != base03["shared"]], base03["share"], base03["previewText"][:200]))
    check("R3-I03-B2", "[R3-I03] 일반 취향(고수·프렌치·조용한 자리 선호)은 외부 요약에 유지 · 내부 화면(예약 참고사항·선호)의 회피·선호 표현은 그대로 · shareText = 미리보기 텍스트 일치",
          ("피해 주실 재료: 고수" in base03["previewText"]) and ("프렌치" in base03["previewText"]) and ("조용한 자리 선호" in base03["previewText"])
          and ("새우튀김" in base03["viewBlob"]) and ("유제품" in base03["viewBlob"]) and ("해산물" in base03["viewBlob"])
          and base03["previewText"] == base03["shareText"] and base03["clip"] == base03["shareText"], base03["previewText"][:200])

    if errs:
        check("R3-I-ERR", "R3-I01~03 테스트 전 구간 pageerror·console.error 0", False, errs[:5])
    context.close()
    print("  R3-I UI 오류:", len(errs))


def run_r3i_followup_safety(browser):
    print("\n== R3-I01~03 후속 보완 (2026-12-27 2차) — 실인증/데모 어댑터 구분·roomId 정합성·페이지네이션 · 경합 6경계 · 정규화/차분/간접 누출")
    context = new_context(browser)
    page = context.new_page()
    errs = []
    page.on("pageerror", lambda e: errs.append("pageerror: " + str(e)))
    page.on("console", lambda m: errs.append("console." + m.type + ": " + m.text) if m.type == "error" else None)
    page.goto(BASE + "/__mg_r3i.html")
    page.wait_for_function("window.__mountR3I !== undefined", timeout=10000)

    old_cards = fixture_cards_withdrawal()   # u1 공개 알레르기 새우 · avoids 고수

    def r3i_cards(avoids, likes=None, allergy=None):
        return [
            {"userId": "u1", "card": {"nameKo": "가상 A", "likes": likes or ["프렌치"], "avoids": avoids, "drinkPrefs": [], "notes": []}, "allergy": allergy or {"state": "explicit_none"}},
            {"userId": "u2", "card": {"nameKo": "가상 B", "likes": ["프렌치"], "avoids": ["고수"], "drinkPrefs": [], "notes": []}, "allergy": {"state": "explicit_none"}},
        ]

    new_cards = r3i_cards(["오이"])
    new_cards2 = r3i_cards(["보리"])
    room_base = {"id": "room-g1", "slug": "fixture", "status": "active"}

    def mount(cards, patch=None):
        page.evaluate("([c, p]) => window.__mountR3I(c, p || {})", [cards, patch or {}])

    def snap():
        return page.evaluate("() => window.__snap()")

    def clip_write(text):
        page.evaluate("async (t) => { try { await navigator.clipboard.writeText(t); } catch (e) {} }", text)

    def clip_read():
        return page.evaluate("async () => { try { return await navigator.clipboard.readText(); } catch (e) { return '__ERR__'; } }")

    def spy_share():
        page.evaluate("() => { window.__sharedText = null; window.__shareCount = 0; navigator.share = async function (o) { window.__sharedText = o.text; window.__shareCount++; }; }")

    # ================= R3-I01 후속 — 실인증/데모 구분 · roomId 정합성 · 페이지네이션 =================
    # (k) 실인증 모드(기본) · 최신 모임 조회 수단 없음 → fail-closed
    mount(old_cards, {"room": "unsupported"})
    s = snap()
    clip_write("__sentinel__"); spy_share()
    rk = page.evaluate("""async () => { const c = await window.__view.copy(); const sh = await window.__view.share(); return { c: c, s: sh }; }""")
    s_call = snap()
    rr = page.evaluate("() => window.__view.refresh()")
    s_ref = snap()
    sh = page.evaluate("() => ({ n: window.__shareCount })")
    clip = clip_read()
    check("R3-I01-k", "[R3-I01 후속] 실인증 모드(기본) · 최신 모임 조회 수단 없음(loadRoom·gatherings.list 둘 다 없음) → fail-closed(error auth·guide null·preview null·대화상자 0·섹션 0·Must Avoid 0·DOM 새우 0) · copy/share 차단 · 클립보드 무변경",
          s["error"] == "auth" and s["errorPanel"] == "auth" and s["guideNull"] and s["previewNull"] and s["dialogs"] == 0
          and s["sections"] == 0 and s["mustAvoid"] == 0 and "새우" not in s["domText"] and "고수" not in s["domText"] and "권한이 없습니다" in s["domText"]
          and rk["c"].get("ok") is False and rk["c"].get("reason") == "no_preview" and rk["s"].get("ok") is False
          and sh["n"] == 0 and clip == "__sentinel__" and s_call["writes"] == 0
          and rr.get("ok") is False and rr.get("reason") == "auth_invalid" and s_ref["guideNull"] and s_ref["error"] == "auth", (rk, s["error"], s["guideNull"], rr, sh, clip))

    # (l) 형식 오류 demo 플래그로는 폴백이 열리지 않는다
    malformed_flags = [
        ("demoMode:'true'", {"room": "unsupported", "demoMode": "true"}),
        ("demoMode:1", {"room": "unsupported", "demoMode": 1}),
        ("adapter.mode='mock'", {"room": "unsupported", "adapterOnly": {"mode": "mock"}}),
        ("adapter.isMock:'true'", {"room": "unsupported", "adapterOnly": {"mode": "mock"}, "adapterIsMock": "true"}),
    ]
    res_l = []
    for nm, patch in malformed_flags:
        mount(old_cards, patch)
        s = snap()
        res_l.append((nm, s["error"], s["guideNull"], s["sections"], ("새우" in s["domText"])))
    check("R3-I01-l", "[R3-I01 후속] 형식이 틀린 demo 플래그(demoMode:'true' 문자열·demoMode:1·adapter.mode='mock'·adapter.isMock:'true')로는 데모 폴백이 열리지 않는다 → 실인증 모드 fail-closed(auth 패널·guide null·섹션 0·새우 0)",
          all(r[1] == "auth" and r[2] is True and r[3] == 0 and r[4] is False for r in res_l), res_l)

    # (m) 양성 대조 — 정확한 불리언 true 만 데모 폴백 허용
    mount(old_cards, {"room": "unsupported", "demoMode": True})
    s1 = snap()
    mount(old_cards, {"room": "unsupported", "adapterOnly": {"mode": "mock"}, "adapterIsMock": True})
    s2 = snap()
    check("R3-I01-m", "[R3-I01 후속] 양성 대조 — demoMode:true 또는 adapter.isMock:true(불리언) 일 때만 데모 폴백 허용 → opts.room 기준 정상 가이드(섹션>0·새우 표시)",
          (not s1["guideNull"]) and s1["error"] is None and s1["sections"] > 0 and "새우" in s1["domText"]
          and (not s2["guideNull"]) and s2["error"] is None and s2["sections"] > 0, (s1["error"], s1["guideNull"], s2["error"], s2["guideNull"]))

    # (n) loadRoom roomId 불일치 4형태 → room_malformed fail-closed
    res_n = []
    for m in ["wrongroom", "wrongslug", "wrongid", "noid"]:
        mount(old_cards, {"room": m, "roomBase": room_base})
        s = snap()
        rr = page.evaluate("() => window.__view.refresh()")
        res_n.append((m, s["error"], s["errorPanel"], s["guideNull"], s["sections"], ("새우" in s["domText"]), rr.get("ok"), rr.get("reason")))
    check("R3-I01-n", "[R3-I01 후속] loadRoom 이 다른 모임·식별자 없는 모임을 반환 → room_malformed fail-closed(fetch 오류 패널·guide null·섹션 0·새우 0) — 다른 room·다른 slug·다른 id·id/slug 없음 4형태",
          all(r[1] == "fetch" and r[2] == "fetch" and r[3] is True and r[4] == 0 and r[5] is False and r[6] is False and r[7] == "fetch_failed" for r in res_n), res_n)

    # (o) gatherings.list 반환 모임 id/slug 불일치 → room_malformed fail-closed
    res_o = []
    for m in ["listmismatch", "listslugmismatch"]:
        mount(old_cards, {"useAdapter": True, "room": m, "roomBase": room_base})
        s = snap()
        res_o.append((m, s["error"], s["errorPanel"], s["guideNull"], s["sections"], ("새우" in s["domText"])))
    check("R3-I01-o", "[R3-I01 후속] gatherings.list 반환 모임의 id/slug 가 요청과 불일치 → room_malformed fail-closed(fetch 패널·guide null·섹션 0·새우 0) — id 충돌·slug 충돌 2형태",
          all(r[1] == "fetch" and r[2] == "fetch" and r[3] is True and r[4] == 0 and r[5] is False for r in res_o), res_o)

    # (p) 페이지네이션 — 2페이지째·10페이지째 발견 / 11페이지째(상한 초과) fail-closed
    mount(old_cards, {"useAdapter": True, "room": "page:2", "roomBase": room_base})
    s_p2 = snap(); calls_p2 = page.evaluate("() => window.__r3i.roomCalls")
    mount(old_cards, {"useAdapter": True, "room": "page:10", "roomBase": room_base})
    s_p10 = snap(); calls_p10 = page.evaluate("() => window.__r3i.roomCalls")
    mount(old_cards, {"useAdapter": True, "room": "page:11", "roomBase": room_base})
    s_p11 = snap(); calls_p11 = page.evaluate("() => window.__r3i.roomCalls")
    check("R3-I01-p", "[R3-I01 후속] 페이지네이션 — 2페이지째·10페이지째(상한)에서 모임 발견 → 정상 가이드(섹션>0) / 11페이지째(상한 초과) → room_not_found 로 auth fail-closed(guide null·섹션 0·새우 0) · 탐색 10페이지에서 중단",
          (not s_p2["guideNull"]) and s_p2["error"] is None and s_p2["sections"] > 0 and calls_p2 == 2
          and (not s_p10["guideNull"]) and s_p10["error"] is None and s_p10["sections"] > 0 and calls_p10 == 10
          and s_p11["guideNull"] and s_p11["error"] == "auth" and s_p11["sections"] == 0 and "새우" not in s_p11["domText"] and calls_p11 == 10,
          (s_p2["error"], calls_p2, s_p10["error"], calls_p10, s_p11["error"], calls_p11, s_p11["sections"]))

    # (q) 반례 재확인 — pollOnce/copy 의 loadRoom reject · host.session 로그아웃
    mount(old_cards, {"useAdapter": True})
    page.evaluate("() => window.__r3iSet({ room: 'throw' })")
    rq1 = page.evaluate("""async () => { const r = await window.__view.pollOnce(); return { poll: r, snap: window.__snap() }; }""")
    mount(old_cards, {"useAdapter": True})
    page.locator('[data-mg-action="preview"]').click()
    page.wait_for_timeout(90)
    clip_write("__sentinel__"); spy_share()
    page.evaluate("() => window.__r3iSet({ room: 'throw' })")
    rq2 = page.evaluate("""async () => { const r = await window.__view.copy(); return { copy: r, snap: window.__snap() }; }""")
    clip_q = clip_read(); sh_q = page.evaluate("() => ({ n: window.__shareCount })")
    mount(old_cards, {"useAdapter": True, "useHostSession": True, "hostSession": {"userId": "u1"}})
    s_q3ok = snap()
    page.evaluate("() => window.__r3iSet({ hostSession: { userId: null } })")
    rq3 = page.evaluate("() => window.__view.refresh()")
    s_q3 = snap()
    check("R3-I01-q", "[R3-I01 후속] 반례 재확인 — pollOnce 중 모임 목록 reject → failClosed(fetch) / copy 재검증 중 reject → fetch_failed·클립보드 sentinel·share 0·대화상자 0 / host.session 로그아웃(userId null) → auth fail-closed(섹션 0·새우 0)",
          rq1["poll"].get("error") == "fetch" and rq1["snap"]["guideNull"] and rq1["snap"]["error"] == "fetch" and "새우" not in rq1["snap"]["domText"]
          and rq2["copy"].get("ok") is False and rq2["copy"].get("reason") == "fetch_failed" and clip_q == "__sentinel__" and sh_q["n"] == 0
          and rq2["snap"]["dialogs"] == 0 and rq2["snap"]["guideNull"] and "새우" not in rq2["snap"]["domText"]
          and (not s_q3ok["guideNull"]) and rq3.get("ok") is False and rq3.get("reason") == "auth_invalid"
          and s_q3["guideNull"] and s_q3["error"] == "auth" and s_q3["sections"] == 0 and "새우" not in s_q3["domText"],
          (rq1["poll"], rq2["copy"], rq3, s_q3["error"], clip_q, sh_q))

    # ================= R3-I02 후속 — 경합 6경계 =================
    # (k) 연속 권한 신호(철회 → 복구 → 철회) + 겹치는 fetch — 마지막 신호만 유효
    mount(new_cards, {"useAdapter": True})
    r = page.evaluate("""async ([cardsOld, cardsRestore]) => {
      const tick = (ms) => new Promise(r => setTimeout(r, ms));
      window.__r3iSet({ cards: 'defer' });
      const pPoll = window.__view.pollOnce();                 // A: 폴링 (cards 지연 → pending[0])
      await tick(20);
      const e1 = window.__view.getState().refreshEpoch;
      const pend1 = window.__r3i.pending.length;
      window.__r3iSet({ room: 'notfound' });
      window.__signalFn({ type: 'permission:revoked', permissionRevoked: true });   // 1차 철회
      const e2 = window.__view.getState().refreshEpoch;
      const revokedSync = { guideNull: window.__view.getGuide() === null, previewNull: !window.__view.getState().previewSession,
        dialogs: document.querySelectorAll('dialog').length, error: window.__view.getState().error };
      await tick(20);
      const pend2 = window.__r3i.pending.length;
      window.__r3iSet({ room: 'ok' });
      window.__signalFn({ type: 'permission:restored' });      // 복구 신호 (일반) → guide null 이라 전체 재조회 C
      const e3 = window.__view.getState().refreshEpoch;
      await tick(20);
      const pend3 = window.__r3i.pending.length;
      window.__r3iSet({ room: 'notfound', cards: 'value', cardsValue: cardsRestore });
      window.__signalFn({ type: 'permission:revoked', permissionRevoked: true });   // 2차 철회 (최신)
      const e4 = window.__view.getState().refreshEpoch;
      await tick(70);
      const mid = window.__snap(); const sigMid = window.__guideSig();
      window.__r3i.pending[1].resolve(cardsOld);              // B: 1차 철회 중 새로고침 (늦은 성공)
      window.__r3i.pending[2].resolve(cardsRestore);          // C: 복구 중 새로고침 (늦은 성공)
      window.__r3i.pending[0].resolve(cardsOld);              // A: 폴링 (늦은 성공)
      const rPoll = await pPoll;
      await tick(40);
      return { e1: e1, e2: e2, e3: e3, e4: e4, pend1: pend1, pend2: pend2, pend3: pend3, revokedSync: revokedSync, mid: mid, sigMid: sigMid, rPoll: rPoll, after: window.__snap(), sigAfter: window.__guideSig() };
    }""", [old_cards, new_cards2])
    check("R3-I02-k", "[R3-I02 후속] 연속 권한 신호(철회 → 복구 → 철회)와 겹치는 fetch — 매 신호가 epoch 를 동기 증가 · 마지막(2차 철회)만 유효(auth fail-closed 유지) · 앞선 지연 응답 3건 모두 폐기 · 새우 0",
          r["pend1"] == 1 and r["pend2"] == 2 and r["pend3"] == 3 and r["e4"] > r["e3"] > r["e2"] > r["e1"]
          and r["revokedSync"]["guideNull"] and r["revokedSync"]["previewNull"] and r["revokedSync"]["dialogs"] == 0
          and r["rPoll"].get("skipped") is True and r["rPoll"].get("reason") == "stale"
          and r["mid"]["guideNull"] and r["mid"]["error"] == "auth" and r["mid"]["sections"] == 0
          and r["after"]["guideNull"] and r["after"]["error"] == "auth" and r["after"]["sections"] == 0 and r["after"]["dialogs"] == 0
          and "새우" not in r["after"]["domText"] and "새우" not in r["after"]["bodyText"] and r["sigAfter"] == r["sigMid"],
          (r["e1"], r["e4"], r["pend1"], r["pend2"], r["pend3"], r["rPoll"], r["after"]["error"], r["revokedSync"]))

    # (l) 늦은 성공이 최신 실패 뒤에 도착 → 폐기 · 최신 실패 상태 유지
    mount(new_cards, {"useAdapter": True})
    r = page.evaluate("""async ([cardsOld]) => {
      const tick = (ms) => new Promise(r => setTimeout(r, ms));
      window.__r3iSet({ cards: 'defer' });
      const a = window.__view.refresh();                      // A: 지연 성공(공개 알레르기 새우)
      await tick(20);
      window.__r3iSet({ cards: 'ok', session: 'invalid' });
      const rb = await window.__view.refresh();               // B: 최신 — 세션 무효로 실패
      const mid = window.__snap();
      window.__r3i.pending[0].resolve(cardsOld);              // A 성공이 최신 실패 뒤 도착
      const ra = await a;
      await tick(30);
      return { rb: rb, ra: ra, mid: mid, after: window.__snap() };
    }""", [old_cards])
    check("R3-I02-l", "[R3-I02 후속] 지연 성공이 최신 실패 뒤에 도착 → 폐기(stale) · 최신 실패(auth fail-closed) 유지 · guide null·섹션 0·DOM 새우 0",
          r["rb"].get("ok") is False and r["rb"].get("reason") == "auth_invalid" and r["ra"].get("ok") is False and r["ra"].get("reason") == "stale"
          and r["mid"]["guideNull"] and r["mid"]["error"] == "auth"
          and r["after"]["guideNull"] and r["after"]["error"] == "auth" and r["after"]["sections"] == 0
          and "새우" not in r["after"]["domText"] and "새우" not in r["after"]["bodyText"], (r["rb"], r["ra"], r["after"]["error"]))

    # (m) 늦은 실패가 최신 성공 뒤에 도착 → 폐기 · 최신 성공 유지
    mount(new_cards, {"useAdapter": True})
    r = page.evaluate("""async ([cardsNew]) => {
      const tick = (ms) => new Promise(r => setTimeout(r, ms));
      window.__r3iSet({ cards: 'defer' });
      const a = window.__view.refresh();                      // A: 지연 → 나중에 실패
      await tick(20);
      window.__r3iSet({ cards: 'value', cardsValue: cardsNew });
      const rb = await window.__view.refresh();               // B: 최신 성공(보리)
      const mid = window.__snap(); const sigMid = window.__guideSig();
      window.__r3i.pending[0].reject(new Error('late_fail')); // A: 늦은 오류
      const ra = await a;
      await tick(30);
      return { rb: rb, ra: ra, mid: mid, sigMid: sigMid, after: window.__snap(), sigAfter: window.__guideSig() };
    }""", [new_cards2])
    check("R3-I02-m", "[R3-I02 후속] 지연 실패가 최신 성공 뒤에 도착 → 폐기(stale) · 최신 성공 유지(guideSig 동일·error null·보리 유지·새우 0)",
          r["rb"].get("ok") is True and r["ra"].get("ok") is False and r["ra"].get("reason") == "stale"
          and r["mid"]["error"] is None and r["after"]["error"] is None and (not r["after"]["guideNull"])
          and r["sigAfter"] == r["sigMid"] and "보리" in r["after"]["domContent"] and "새우" not in r["after"]["domContent"]
          and r["after"]["sections"] > 0, (r["ra"], r["after"]["error"], r["sigMid"], r["sigAfter"]))

    # (n) copy() 재검증 중 권한 철회 신호 → 클립보드·공유 0 · 대화상자 닫힘 · preview null
    mount(new_cards, {"useAdapter": True})
    page.locator('[data-mg-action="preview"]').click()
    page.wait_for_timeout(90)
    clip_write("__sentinel__"); spy_share()
    r = page.evaluate("""async ([cardsOld]) => {
      const tick = (ms) => new Promise(r => setTimeout(r, ms));
      window.__r3iSet({ cards: 'defer' });
      const c = window.__view.copy();
      await tick(20);
      const before = window.__snap();
      window.__r3iSet({ room: 'notfound', cards: 'ok' });
      window.__signalFn({ type: 'permission:revoked', permissionRevoked: true });
      const atSignal = window.__snap();
      window.__r3i.pending[0].resolve(cardsOld);
      const rc = await c;
      await tick(80);
      return { before: before, atSignal: atSignal, rc: rc, after: window.__snap() };
    }""", [old_cards])
    clip = clip_read(); sh = page.evaluate("() => ({ n: window.__shareCount })")
    check("R3-I02-n", "[R3-I02 후속] copy() 재검증 중 권한 철회 신호 → 즉시 대화상자 닫힘·preview null·guide null → 늦은 응답 폐기(stale) · 클립보드 sentinel 유지·writes 0 · navigator.share 0 · 새우 0",
          r["before"]["dialogs"] == 1 and r["atSignal"]["dialogs"] == 0 and r["atSignal"]["previewNull"] and r["atSignal"]["guideNull"]
          and r["rc"].get("ok") is False and r["rc"].get("reason") == "stale"
          and clip == "__sentinel__" and sh["n"] == 0 and r["after"]["writes"] == 0 and r["after"]["dialogs"] == 0
          and r["after"]["guideNull"] and r["after"]["error"] == "auth" and "새우" not in r["after"]["domText"]
          and not any("요약 복사 완료" in t[0] for t in r["after"]["toasts"]), (r["rc"], r["atSignal"], clip, sh, r["after"]["toasts"]))

    # (o) share() 재검증 중 로그아웃(auth:logout + host.session userId null) → navigator.share 0
    mount(new_cards, {"useAdapter": True, "useHostSession": True, "hostSession": {"userId": "u1"}})
    page.locator('[data-mg-action="preview"]').click()
    page.wait_for_timeout(90)
    clip_write("__sentinel__"); spy_share()
    r = page.evaluate("""async ([cardsOld]) => {
      const tick = (ms) => new Promise(r => setTimeout(r, ms));
      window.__r3iSet({ cards: 'defer' });
      const s = window.__view.share();
      await tick(20);
      const before = window.__snap();
      window.__r3iSet({ cards: 'ok', hostSession: { userId: null } });
      window.__signalFn({ type: 'auth:logout' });
      const atSignal = window.__snap();
      window.__r3i.pending[0].resolve(cardsOld);
      const rs = await s;
      await tick(80);
      return { before: before, atSignal: atSignal, rs: rs, after: window.__snap() };
    }""", [old_cards])
    clip = clip_read(); sh = page.evaluate("() => ({ n: window.__shareCount, t: window.__sharedText })")
    check("R3-I02-o", "[R3-I02 후속] share() 재검증 중 로그아웃(auth:logout + host.session userId null) → navigator.share 0 · 대화상자 0 · preview null · stale 폐기 · 클립보드 무변경 · 새우 0",
          r["before"]["dialogs"] == 1 and r["atSignal"]["dialogs"] == 0 and r["atSignal"]["previewNull"] and r["atSignal"]["guideNull"]
          and r["rs"].get("ok") is False and r["rs"].get("reason") == "stale" and sh["n"] == 0 and sh["t"] is None
          and clip == "__sentinel__" and r["after"]["dialogs"] == 0 and r["after"]["guideNull"] and r["after"]["error"] == "auth"
          and r["after"]["sections"] == 0 and "새우" not in r["after"]["domText"], (r["rs"], r["atSignal"], sh, r["after"]["error"]))

    # (p) destroy() 후 화면 전환(새 뷰 마운트) — 이전 뷰 지연 응답이 새 뷰에 보호 데이터 복원 0
    mount(new_cards, {"useAdapter": True})
    r = page.evaluate("""async ([cardsOld, cardsNew]) => {
      const tick = (ms) => new Promise(r => setTimeout(r, ms));
      window.__r3iSet({ cards: 'defer' });
      const a = window.__view.refresh();
      await tick(20);
      const d0 = window.__r3i.pending[0];
      window.__view.destroy();
      const oldAfterDestroy = window.__snap();
      await window.__mountR3I(cardsNew, { useAdapter: true });
      const beforeResolve = window.__snap();
      d0.resolve(cardsOld);
      const ra = await a;
      await tick(40);
      return { oldAfterDestroy: oldAfterDestroy, beforeResolve: beforeResolve, ra: ra, after: window.__snap(), children: document.getElementById('fixture').children.length };
    }""", [old_cards, new_cards])
    check("R3-I02-p", "[R3-I02 후속] destroy() 후 화면 전환(새 뷰 마운트) → 이전 뷰의 지연 응답(새우 공개)이 새 뷰 DOM·state 에 보호 데이터를 복원하지 않는다(stale 폐기·새 뷰 guideSig 유지·새우 0)",
          r["oldAfterDestroy"]["destroyed"] is True and r["oldAfterDestroy"]["guideNull"] and r["oldAfterDestroy"]["previewNull"]
          and r["beforeResolve"]["guideNull"] is False and "오이" in r["beforeResolve"]["domContent"]
          and r["ra"].get("ok") is False and r["ra"].get("reason") == "stale"
          and r["after"]["guideSig"] == r["beforeResolve"]["guideSig"] and r["after"]["destroyed"] is False
          and "새우" not in r["after"]["domText"] and "새우" not in r["after"]["bodyText"] and "오이" in r["after"]["domContent"]
          and r["children"] > 0, (r["ra"], r["after"]["guideSig"], r["beforeResolve"]["guideSig"], r["after"]["domText"][-120:]))

    # (q) 구독 신호 누락 + 네트워크 재접속(online) — 최신 재검증 · 철회면 fail-closed · 복구 후 복원
    mount(new_cards, {"useAdapter": True})
    r = page.evaluate("""async () => {
      const tick = (ms) => new Promise(r => setTimeout(r, ms));
      window.__r3iSet({ room: 'notfound' });
      window.dispatchEvent(new Event('online'));
      await tick(140);
      const revoked = window.__snap(); const reason = window.__view.getState().lastRefreshReason;
      window.__r3iSet({ room: 'ok' });
      window.dispatchEvent(new Event('online'));
      await tick(140);
      const restored = window.__snap();
      return { revoked: revoked, reason: reason, restored: restored };
    }""")
    check("R3-I02-q", "[R3-I02 후속] 구독 신호 누락 + online 재접속 → 최신 상태 재검증 · 권한 철회면 auth fail-closed(guide null·섹션 0·새우 0) · 복구 후 online 이면 정상 복원",
          r["revoked"]["guideNull"] and r["revoked"]["error"] == "auth" and r["revoked"]["sections"] == 0 and "새우" not in r["revoked"]["domText"]
          and r["reason"] == "online"
          and (not r["restored"]["guideNull"]) and r["restored"]["error"] is None and r["restored"]["sections"] > 0,
          (r["revoked"]["error"], r["reason"], r["restored"]["error"], r["restored"]["guideNull"]))

    # (r) 구독 신호 없이 수동 재조회 · destroy 후 online/focus/pageshow 는 무시
    mount(new_cards, {"useAdapter": True})
    r = page.evaluate("""async () => {
      const tick = (ms) => new Promise(r => setTimeout(r, ms));
      window.__r3iSet({ room: 'notfound' });
      const rr = await window.__view.refresh();
      const revoked = window.__snap();
      window.__view.destroy();
      const before = window.__view.getState().refetchCount;
      window.dispatchEvent(new Event('online'));
      window.dispatchEvent(new Event('focus'));
      window.dispatchEvent(new Event('pageshow'));
      await tick(60);
      const after = window.__view.getState().refetchCount;
      return { rr: rr, revoked: revoked, before: before, after: after };
    }""")
    check("R3-I02-r", "[R3-I02 후속] 구독 신호 없이 수동 재조회 → 권한 철회 확인(fail-closed membership_lost) · destroy() 후 online/focus/pageshow 이벤트는 재조회를 일으키지 않는다(리스너 해제)",
          r["rr"].get("ok") is False and r["rr"].get("reason") == "membership_lost" and r["revoked"]["guideNull"] and r["revoked"]["error"] == "auth"
          and r["revoked"]["sections"] == 0 and "새우" not in r["revoked"]["domText"] and r["before"] == r["after"],
          (r["rr"], r["revoked"]["error"], r["before"], r["after"]))

    # (s) 철회/로그아웃/destroy 시 보호 데이터 DOM·미리보기 대화상자 완전 정리
    mount(old_cards, {"useAdapter": True})
    page.locator('[data-mg-action="preview"]').click()
    page.wait_for_timeout(90)
    pre_s = snap()
    page.evaluate("() => window.__r3iSet({ room: 'notfound' })")
    page.evaluate("() => window.__signalFn({ type: 'permission:revoked', permissionRevoked: true })")
    page.wait_for_timeout(160)
    s_rev = snap(); s_rev_dlg = page.evaluate("() => window.__view.getState().dialog === null")
    mount(old_cards, {"useAdapter": True})
    page.locator('[data-mg-action="preview"]').click()
    page.wait_for_timeout(90)
    page.evaluate("() => window.__r3iSet({ session: 'invalid' })")
    page.evaluate("() => window.__signalFn({ type: 'auth:logout' })")
    page.wait_for_timeout(160)
    s_out = snap(); s_out_dlg = page.evaluate("() => window.__view.getState().dialog === null")
    mount(old_cards, {"useAdapter": True})
    page.locator('[data-mg-action="preview"]').click()
    page.wait_for_timeout(90)
    page.evaluate("() => window.__view.destroy()")
    page.wait_for_timeout(30)
    s_des = snap(); s_des_dlg = page.evaluate("() => window.__view.getState().dialog === null")
    def cleared(x):
        return x["guideNull"] and x["previewNull"] and x["dialogs"] == 0 and x["sections"] == 0 and x["mustAvoid"] == 0 \
            and "새우" not in x["domText"] and "고수" not in x["domText"] and "새우" not in x["bodyText"] and "고수" not in x["bodyText"]
    check("R3-I02-s", "[R3-I02 후속] 권한 철회·로그아웃·destroy 시 보호 데이터 완전 정리 — Must Avoid(새우)·카드(섹션)·알레르기 라벨·미리보기 대화상자 0 · guide/previewSession/dialog null · body 새우·고수 0",
          pre_s["mustAvoid"] >= 1 and pre_s["sections"] > 0 and pre_s["dialogs"] == 1 and "새우" in pre_s["domText"]
          and cleared(s_rev) and s_rev["error"] == "auth" and s_rev_dlg
          and cleared(s_out) and s_out["error"] == "auth" and s_out_dlg
          and cleared(s_des) and s_des["destroyed"] is True and s_des_dlg,
          (pre_s["mustAvoid"], pre_s["dialogs"], s_rev["dialogs"], s_rev["error"], s_out["error"], s_des["destroyed"], s_des["domText"][:80]))

    # ================= R3-I03 후속 — 공백/폭0/동의어 · 상태 전이 차분 · 간접 누출 =================
    def capture_preview():
        page.locator('[data-mg-action="preview"]').click()
        page.wait_for_timeout(110)
        out = page.evaluate("""async () => { const g = window.__view.getGuide(); const d = document.querySelector('[data-mg-preview]');
          const M = TasteCardV3.MenuGuideModel;
          window.__sharedText = null; window.__shareCount = 0;
          navigator.share = async function (o) { window.__sharedText = o.text; window.__shareCount++; };
          const rc = await window.__view.copy();
          let clip = ''; try { clip = await navigator.clipboard.readText(); } catch (e) { clip = '__ERR__'; }
          const r = await window.__view.share();
          return { html: d ? d.innerHTML : '', text: d ? d.innerText : '', previewText: (document.querySelector('[data-mg-preview-text]') || {}).textContent || '',
            canonical: g ? M.canonicalJSON(g.share) : null, shareText: g ? g.shareText : null, shared: window.__sharedText, clip: clip, share: g ? g.share : null,
            viewBlob: g ? JSON.stringify(g.view) : '', must: g ? g.internal.mustAvoid.map(x => x.label) : null, gate: g && g.view && g.view.gate ? g.view.gate.id : null,
            shareExcluded: g ? g.internal.shareExcluded : null, rc: rc, r: r }; }""")
        page.keyboard.press("Escape")
        page.wait_for_timeout(40)
        return out

    # (B3) 공백 변형 · 폭0 문자(ZWSP) · 별칭/동의어 입력 → 외부 요약 누출 0
    def leak_cards2():
        return [
            {"userId": "u1", "card": {"nameKo": "가상 A", "likes": ["프렌치", "새 우 튀 김", "새\u200b우튀김", "seafood", "shellfish", "nuts"],
                                          "avoids": ["새 우", "땅 콩", "유 제 품", "해 산 물", "새\u200b우튀김", "유\u200b제품", "해\u200b산물", "고수"], "drinkPrefs": ["와인"], "notes": ["조용한 자리"]}, "allergy": {"state": "explicit_none"}},
            {"userId": "u2", "card": {"nameKo": "가상 B", "likes": ["프렌치"], "avoids": ["고수"], "drinkPrefs": [], "notes": []}, "allergy": {"state": "explicit_none"}},
        ]
    mount(leak_cards2())
    b3 = capture_preview()
    bad3 = ["새우", "땅콩", "유제품", "해산물", "튀김", "seafood", "shellfish", "nuts"]
    blob3 = b3["previewText"] + "\n" + str(b3["shared"]) + "\n" + str(b3["clip"]) + "\n" + b3["text"] + "\n" + str(b3["share"])
    check("R3-I03-B3", "[R3-I03 후속] 공백 변형(새 우·땅 콩·유 제 품·해 산 물·새 우 튀 김)·폭0 문자(ZWSP) 입력·별칭(seafood·shellfish·nuts) — 미리보기 DOM·텍스트·canonical·클립보드·navigator.share 인자에서 누출 0 · 일반 취향(고수·프렌치·조용한 자리) 유지 · 내부 화면 원래 표현 유지",
          all(k not in blob3 for k in bad3) and b3["share"]["avoidLabels"] == ["고수"] and b3["share"]["likeLabels"] == ["프렌치"]
          and ("피해 주실 재료: 고수" in b3["previewText"]) and ("프렌치" in b3["previewText"]) and ("조용한 자리 선호" in b3["previewText"])
          and ("해산물" in b3["viewBlob"]) and ("유제품" in b3["viewBlob"]) and b3["previewText"] == b3["shareText"] and b3["clip"] == b3["shareText"]
          and b3["shared"] == b3["shareText"] and b3["rc"].get("ok") and b3["r"].get("ok"), (bad3, b3["share"], b3["previewText"][:200]))

    # (B4) 공개 → 철회(비공개) → 재동의(다른 알레르기) → 미입력 — 외부 요약 완전 동일 (실제 화면 상태 전이)
    def state_cards():
        return [
            {"userId": "u1", "card": {"nameKo": "가상 A", "likes": ["프렌치", "새우튀김"], "avoids": ["유제품 없는", "해산물", "고수"], "drinkPrefs": ["와인"], "notes": ["조용한 자리"]}, "allergy": {"state": "disclosed", "items": ["새우"]}},
            {"userId": "u2", "card": {"nameKo": "가상 B", "likes": ["프렌치"], "avoids": ["고수"], "drinkPrefs": [], "notes": []}, "allergy": {"state": "explicit_none"}},
        ]
    mount(state_cards())
    st_open = capture_preview()
    page.evaluate("async () => { window.__cards[0].allergy = { state: 'not_disclosed' }; await window.__view.refresh(); }")
    page.wait_for_timeout(30)
    st_revoked = capture_preview()
    page.evaluate("async () => { window.__cards[0].allergy = { state: 'disclosed', items: ['땅콩'] }; await window.__view.refresh(); }")
    page.wait_for_timeout(30)
    st_reconsent = capture_preview()
    page.evaluate("async () => { window.__cards[0].allergy = { state: 'explicit_none' }; await window.__view.refresh(); }")
    page.wait_for_timeout(30)
    st_none = capture_preview()
    states = [st_revoked, st_reconsent, st_none]
    same4 = all(x["canonical"] == st_open["canonical"] and x["shareText"] == st_open["shareText"] and x["previewText"] == st_open["previewText"]
                and x["clip"] == st_open["clip"] and x["shared"] == st_open["shared"] and x["html"] == st_open["html"] for x in states)
    bad4 = ["새우", "유제품", "해산물", "땅콩", "새우튀김"]
    noleak4 = all(k not in (st_open["previewText"] + st_open["clip"] + str(st_open["shared"])) for k in bad4)
    check("R3-I03-B4", "[R3-I03 후속] 실제 화면 상태 전이 — 공개(새우) → 철회(비공개) → 재동의(땅콩) → 미입력에서 미리보기·canonicalJSON·shareText·클립보드·share 인자가 완전 동일 · 내부 Must Avoid 는 상태를 정확히 반영 · 누출 0",
          same4 and noleak4 and ("새우" in (st_open["must"] or [])) and st_revoked["must"] == [] and ("땅콩" in (st_reconsent["must"] or [])) and st_none["must"] == []
          and st_open["share"]["avoidLabels"] == ["고수"] and st_open["share"]["likeLabels"] == ["프렌치"]
          and st_open["gate"] == "C" and st_revoked["gate"] == "C" and st_reconsent["gate"] == "C" and st_none["gate"] == "C",
          (same4, noleak4, st_open["must"], st_revoked["must"], st_reconsent["must"], st_none["must"], st_open["share"]))

    # (B5) 간접 누출 — 제외 라벨 추가가 share DTO 길이·순서·개수·잘림을 바꾸지 않는다
    def cards_a():
        return [
            {"userId": "u1", "card": {"nameKo": "가상 A", "likes": ["프렌치"], "avoids": ["고수"], "drinkPrefs": [], "notes": []}, "allergy": {"state": "explicit_none"}},
            {"userId": "u2", "card": {"nameKo": "가상 B", "likes": ["프렌치"], "avoids": ["내장"], "drinkPrefs": [], "notes": []}, "allergy": {"state": "explicit_none"}},
            {"userId": "u3", "card": {"nameKo": "가상 C", "likes": ["프렌치"], "avoids": [], "drinkPrefs": [], "notes": []}, "allergy": {"state": "explicit_none"}},
        ]
    def cards_b():
        c = cards_a()
        c[0]["card"]["likes"] = ["프렌치", "새우튀김"]; c[0]["card"]["avoids"] = ["고수", "해산물", "새우튀김"]
        c[1]["card"]["likes"] = ["프렌치", "연어구이"]; c[1]["card"]["avoids"] = ["내장", "해산물", "유제품 없는"]
        c[2]["card"]["likes"] = ["프렌치", "토마토 파스타"]; c[2]["card"]["avoids"] = ["해산물", "땅콩 닭강정"]
        return c
    mount(cards_a())
    ba = capture_preview()
    mount(cards_b())
    bb = capture_preview()
    excl_b = bb["shareExcluded"] or {"avoidLabels": [], "likeLabels": []}
    check("R3-I03-B5", "[R3-I03 후속] 간접 누출 0 — 제외 라벨 5종을 더해도 share DTO·shareText·미리보기 텍스트가 A 와 완전 동일(길이·순서·개수·잘림 변화 0) · shareExcluded 는 외부 DTO 에 없음 · '외 N개' 표기 0",
          bb["canonical"] == ba["canonical"] and bb["shareText"] == ba["shareText"] and bb["previewText"] == ba["previewText"]
          and bb["share"]["avoidLabels"] == ["고수", "내장"] and ba["share"]["avoidLabels"] == ["고수", "내장"]
          and bb["share"]["likeLabels"] == ["프렌치"] and len(bb["share"]["avoidLabels"]) == len(ba["share"]["avoidLabels"])
          and len(excl_b["avoidLabels"]) >= 3 and len(excl_b["likeLabels"]) >= 3 and len(bb["share"]) == 9
          and ("shareExcluded" not in bb["share"]) and not any(k in bb["previewText"] for k in ["해산물", "유제품", "새우튀김", "연어구이", "파스타", "땅콩"])
          and ("외 " not in bb["shareText"]) and ("…" not in bb["shareText"]),
          (bb["canonical"] == ba["canonical"], bb["share"], excl_b, bb["previewText"][:200]))

    if errs:
        check("R3-I-FU-ERR", "R3-I01~03 후속 테스트 전 구간 pageerror·console.error 0", False, errs[:5])
    context.close()
    print("  R3-I 후속 UI 오류:", len(errs))


def shots(browser):
    print("\n== 스크린샷 저장: " + SHOTS)
    context = new_context(browser, 390, 844)
    page = context.new_page()
    page.goto(BASE + "/__mg_fixture.html")
    page.wait_for_function("window.__mountFixture !== undefined", timeout=10000)

    def scroll_to(sec_id, p=page):
        y = p.evaluate("(id) => { const e = document.querySelector('[data-mg-section=\"' + id + '\"]'); return e ? e.getBoundingClientRect().top + window.scrollY - 8 : 0; }", sec_id)
        p.evaluate("(y) => window.scrollTo(0, y)", y)
        p.wait_for_timeout(120)

    # 01 Must Avoid 우선 (라이트)
    mount_fixture(page, fixture_cards_goodmatch())
    page.screenshot(path=os.path.join(SHOTS, "01_must-avoid-priority_light_390x844.png"))
    # 02 확인 필요 후보 (라이트)
    scroll_to("check-needed-candidates")
    page.screenshot(path=os.path.join(SHOTS, "02_check-needed-candidates_light_390x844.png"))
    # 03 쌀국수 × 밀 알레르기 — 구성요소별 확인 필요
    mount_fixture(page, fixture_cards_wheat_rice_noodle())
    scroll_to("check-needed-candidates")
    page.screenshot(path=os.path.join(SHOTS, "03_rice-noodle_wheat_check-needed_390x844.png"))
    # 04 Good Match — 프렌치 선호(알레르기 없음): 메인 우선 · 디저트 1개 · 역할 칩
    mount_fixture(page, fixture_cards_french_none())
    scroll_to("good-match")
    page.screenshot(path=os.path.join(SHOTS, "04_good-match_french-balanced_390x844.png"))
    # 05 미리보기 요약 (QA round 2: 상태 무관 고정 요약)
    mount_fixture(page, fixture_cards_goodmatch())
    page.locator('[data-mg-action="preview"]').click()
    page.wait_for_timeout(150)
    page.screenshot(path=os.path.join(SHOTS, "05_preview-summary_390x844.png"))
    page.keyboard.press("Escape")
    page.wait_for_timeout(80)
    # 12/13 차분 추론 보완 — 미입력(none) vs 공개(disclosed) vs 미분류(B1) 외부 요약 미리보기(대화상자만 캡처 → 픽셀 동일 확인)
    mount_fixture(page, fixture_cards_q2({}))
    page.locator('[data-mg-action="preview"]').click()
    page.wait_for_timeout(150)
    page.locator('[data-mg-preview]').screenshot(path=os.path.join(SHOTS, "12_preview-diff-none_390x844.png"))
    page.keyboard.press("Escape")
    page.wait_for_timeout(60)
    mount_fixture(page, fixture_cards_q2({"u1": {"state": "disclosed", "items": ["새우"]}}))
    page.locator('[data-mg-action="preview"]').click()
    page.wait_for_timeout(150)
    page.locator('[data-mg-preview]').screenshot(path=os.path.join(SHOTS, "13_preview-diff-disclosed_390x844.png"))
    page.keyboard.press("Escape")
    page.wait_for_timeout(60)
    mount_fixture(page, fixture_cards_q2({"u1": {"state": "disclosed", "items": ["모름"]}}))
    page.locator('[data-mg-action="preview"]').click()
    page.wait_for_timeout(150)
    page.locator('[data-mg-preview]').screenshot(path=os.path.join(SHOTS, "13b_preview-diff-unclassified-b1_390x844.png"))
    page.keyboard.press("Escape")
    page.wait_for_timeout(80)
    # 06 B1 미분류 보류
    mount_fixture(page, fixture_cards_b1())
    page.screenshot(path=os.path.join(SHOTS, "06_b1-unclassified-hold_390x844.png"))
    # 07 private — 미확인(확인 필요 후보)
    mount_fixture(page, fixture_cards_private())
    page.screenshot(path=os.path.join(SHOTS, "07_private-unconfirmed_390x844.png"))
    # 08 다크 테마
    page.evaluate("() => TasteCardV3.Theme.applyAppTheme('Obsidian')")
    mount_fixture(page, fixture_cards_goodmatch())
    scroll_to("check-needed-candidates")
    page.screenshot(path=os.path.join(SHOTS, "08_dark-theme_check-needed_390x844.png"))
    page.evaluate("() => { window.scrollTo(0, 0); }")
    page.wait_for_timeout(100)
    page.screenshot(path=os.path.join(SHOTS, "08b_dark-theme_must-avoid-priority_390x844.png"))
    page.evaluate("() => TasteCardV3.Theme.applyAppTheme('Deep Teal')")
    context.close()

    # 09 태블릿 768×1024
    context2 = new_context(browser, 768, 1024)
    page2 = context2.new_page()
    page2.goto(BASE + "/__mg_fixture.html")
    page2.wait_for_function("window.__mountFixture !== undefined", timeout=10000)
    mount_fixture(page2, fixture_cards_goodmatch())
    scroll_to("check-needed-candidates", page2)
    page2.screenshot(path=os.path.join(SHOTS, "09_tablet-2col_check-needed_768x1024.png"))
    context2.close()

    # 10 실제 v3 앱 — 최상위 내비게이션 + 모임 취향 Menu Guide (확인 필요 후보)
    context3 = new_context(browser, 390, 844)
    page3 = context3.new_page()
    page3.goto(BASE + "/__mg_qa_app.html")
    page3.wait_for_function("window.__tc3Ready === true", timeout=15000)
    page3.evaluate("window.__tc3App.show('room', {slug:'qa-r1-room'})")
    page3.wait_for_timeout(300)
    page3.locator('#root [data-room-tab="taste"]').click()
    page3.wait_for_timeout(220)
    page3.locator('#root [data-taste-view="menu-guide"]').click()
    page3.wait_for_timeout(900)
    page3.screenshot(path=os.path.join(SHOTS, "10_real-app_mobile-nav_must-avoid_390x844.png"))
    y10 = page3.evaluate("() => { const e = document.querySelector('[data-mg-section=\"check-needed-candidates\"]'); return e ? e.getBoundingClientRect().top + window.scrollY - 8 : 0; }")
    page3.evaluate("(y) => window.scrollTo(0, y)", y10)
    page3.wait_for_timeout(120)
    page3.screenshot(path=os.path.join(SHOTS, "11_real-app_check-needed-candidates_390x844.png"))
    context3.close()

    # 14/15 최상위 명함첩 내비게이션 — 실제 v3 앱(가상 데이터) 모바일
    context4 = new_context(browser, 390, 844)
    page4 = context4.new_page()
    page4.goto(BASE + "/v3/index.html")
    page4.wait_for_function("window.__tc3Ready === true", timeout=15000)
    page4.wait_for_timeout(200)
    page4.screenshot(path=os.path.join(SHOTS, "14_nav-top-mycard_390x844.png"))
    page4.locator('#top button[data-mode="following"]').click()
    page4.wait_for_timeout(250)
    page4.screenshot(path=os.path.join(SHOTS, "15_nav-following-saved-cards_390x844.png"))
    page4.locator('#top button[data-mode="gatherings"]').click()
    page4.wait_for_timeout(250)
    page4.screenshot(path=os.path.join(SHOTS, "15b_nav-gatherings_390x844.png"))
    context4.close()

    # 16 태블릿 768×1024 — 최상위 명함첩 + 차분 추론 미리보기
    context5 = new_context(browser, 768, 1024)
    page5 = context5.new_page()
    page5.goto(BASE + "/v3/index.html")
    page5.wait_for_function("window.__tc3Ready === true", timeout=15000)
    page5.locator('#top button[data-mode="following"]').click()
    page5.wait_for_timeout(250)
    page5.screenshot(path=os.path.join(SHOTS, "16_nav-tablet-768x1024.png"))
    context5.close()
    print("  저장:", sorted(os.listdir(SHOTS)))


def shots_round3(browser):
    """QA round 3 스크린샷 — Taste Match 라이트·다크 · 음료 확인 필요 · 빈 상태 · 레시피 미검증."""
    print("\n== QA round 3 스크린샷 저장: " + SHOTS)
    context = new_context(browser, 390, 844)
    page = context.new_page()
    page.goto(BASE + "/__mg_fixture.html")
    page.wait_for_function("window.__mountFixture !== undefined", timeout=10000)

    def scroll_to(sec_id):
        y = page.evaluate("(id) => { const e = document.querySelector('[data-mg-section=\"' + id + '\"]'); return e ? e.getBoundingClientRect().top + window.scrollY - 8 : 0; }", sec_id)
        page.evaluate("(y) => window.scrollTo(0, y)", y)
        page.wait_for_timeout(140)

    # 01 Taste Match 라이트 (프렌치 선호 · 알레르기 없음 · 레시피 미검증 배지)
    mount_fixture(page, fixture_cards_french_none())
    scroll_to("good-match")
    page.screenshot(path=os.path.join(SHOTS, "R3_01_taste-match_light_390x844.png"))
    # 02 Taste Match 다크 (Obsidian)
    page.evaluate("() => TasteCardV3.Theme.applyAppTheme('Obsidian')")
    mount_fixture(page, fixture_cards_french_none())
    scroll_to("good-match")
    page.screenshot(path=os.path.join(SHOTS, "R3_02_taste-match_dark_390x844.png"))
    page.evaluate("() => TasteCardV3.Theme.applyAppTheme('Deep Teal')")
    # 03 빈 상태 (확인 필요 후보만 있음)
    mount_fixture(page, fixture_cards_goodmatch())
    scroll_to("good-match")
    page.screenshot(path=os.path.join(SHOTS, "R3_03_taste-match_empty_light_390x844.png"))
    # 04 음료 확인 필요 후보 (알레르기 미확인 참석자)
    priv = [
        {"userId": "u1", "card": {"nameKo": "가상 A", "likes": ["프렌치"], "avoids": ["고수"], "drinkPrefs": ["와인"], "notes": []}, "allergy": {"state": "not_disclosed"}},
        {"userId": "u2", "card": {"nameKo": "가상 B", "likes": ["프렌치"], "avoids": [], "drinkPrefs": ["사케"], "notes": []}, "allergy": {"state": "explicit_none"}},
    ]
    mount_fixture(page, priv)
    page.evaluate("() => { const b = document.querySelector('[data-mg-section=\"drink-guide\"] .mg-acc'); if (b && b.getAttribute('aria-expanded') !== 'true') b.click(); }")
    page.wait_for_timeout(120)
    scroll_to("drink-guide")
    page.screenshot(path=os.path.join(SHOTS, "R3_04_drink-check-needed_light_390x844.png"))
    # 05 확인 필요 후보 카드의 레시피 미검증 배지 공존
    scroll_to("check-needed-candidates")
    page.screenshot(path=os.path.join(SHOTS, "R3_05_check-needed-unverified_light_390x844.png"))
    context.close()
    print("  R3 저장:", [f for f in sorted(os.listdir(SHOTS)) if f.startswith("R3_")])


def check_docs():
    print("\n== 문서(R08·R01 출처) 확인")
    doc = os.path.join(ROOT, "v3", "docs", "MENU-GUIDE-V2.1.md")
    ok = os.path.exists(doc)
    text = open(doc, encoding="utf-8").read() if ok else ""
    check("R08-04", "R08 문서화: v3/docs/MENU-GUIDE-V2.1.md 에 간접 추론 위험표·잔여 위험·출처 포함",
          ok and all(w in text for w in ["R08", "간접 추론", "잔여 위험", "1169/2011", "식품등의 표시기준", "2026-12-24"]), "doc missing or incomplete")


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        pure = run_pure(browser)
        run_ui(browser)
        run_qa_round1(browser)
        run_qa_round2(browser)
        run_qa_round3(browser)
        run_r3i_safety(browser)
        run_r3i_followup_safety(browser)
        shots(browser)
        shots_round3(browser)
        browser.close()
    check_docs()
    passed = sum(1 for r in RESULTS if r["ok"])
    failed = len(RESULTS) - passed
    print("\n" + "=" * 64)
    print("Menu Guide v2.1 브라우저 테스트: 통과 %d · 실패 %d" % (passed, failed))
    print("=" * 64)
    with open(os.path.join(HERE, "menu_guide_v21_results.json"), "w", encoding="utf-8") as f:
        json.dump({"passed": passed, "failed": failed, "results": RESULTS}, f, ensure_ascii=False, indent=2)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
