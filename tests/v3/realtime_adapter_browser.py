#!/usr/bin/env python3
"""TasteCard v3 — Stage 5.4.1 ServerAdapter Realtime(Private Broadcast 최소 신호) · roster 테스트 (Chromium 실행).

- v3/server-adapter.js 의 ServerAdapter.createRealtime / ServerAdapter.create({ realtimeClient }) 검증.
- Stage 5.4.1 불변식: 원본 테이블(postgres_changes) 구독 없음 · 채널 topic 'user:<본인 uid>' · private: true ·
  이벤트는 broadcast 'signal' 하나 · 수신 payload 는 쓰지 않고 "바뀜" 신호만 전달 · 해지 시 removeChannel.
- demoRoom.roster 는 서버 RPC(tastecard_v3_get_gathering_roster)를 쓰고, RPC 가 없을 때만(missing_rpc) 폴백.

실행:
    TC_BASE=http://127.0.0.1:8811 python3 tests/v3/realtime_adapter_browser.py
"""
import json
import os
import sys

from playwright.sync_api import sync_playwright

PAGE = """<!doctype html><html lang="ko"><meta charset="utf-8"><title>realtime adapter</title>
<body><pre id="out">boot</pre>
<script src="v3/store-v3.js"></script>
<script src="v3/server-adapter.js"></script>
<script>
function fakeClient(withAuth) {
  var log = { channels: [], removed: [], bindings: [], subscribed: 0, setAuth: [], order: [] };
  function channel(topic, cfg) {
    log.order.push('channel');
    var ch = {
      topic: topic, cfg: cfg,
      handlers: [],
      on: function (kind, filter, cb) { log.bindings.push({ channel: topic, kind: kind, filter: filter }); ch.handlers.push(cb); return ch; },
      subscribe: function (cb) { log.subscribed += 1; if (cb) cb('SUBSCRIBED'); return ch; },
      unsubscribe: function () {}
    };
    log.channels.push(ch);
    return ch;
  }
  function removeChannel(ch) { log.removed.push(ch.topic); }
  var c = { channel: channel, removeChannel: removeChannel, __log: log };
  if (withAuth) {
    c.auth = { getSession: function () { return Promise.resolve({ data: { session: { access_token: 'tok-abc' } } }); } };
    c.realtime = { setAuth: function (t) { log.order.push('setAuth'); log.setAuth.push(t); return Promise.resolve(); } };
  }
  return c;
}
function ok(cond, msg) { if (!cond) throw new Error(msg || 'ok 실패'); }
function eq(a, b, msg) { if (a !== b) throw new Error((msg || 'eq 실패') + ': ' + JSON.stringify(a) + ' !== ' + JSON.stringify(b)); }
function tick() { return new Promise(function (r) { setTimeout(r, 0); }); }

var cases = [
  ['createRealtime: client.channel 이 없으면 오류', function () {
    var threw = false;
    try { TasteCardV3.ServerAdapter.createRealtime({}); } catch (e) { threw = true; }
    ok(threw, 'throw 되어야 함');
  }],
  ['createRealtime: topic user:<uid> · private:true · broadcast signal 하나만(postgres_changes 없음)', function () {
    var c = fakeClient();
    var rt = TasteCardV3.ServerAdapter.createRealtime({ client: c, userId: 'uid-1' });
    eq(typeof rt, 'function');
    var off = rt({ tables: ['follows', 'follow_permissions', 'follow_requests', 'profile_cards', 'blocks', 'archive_entries'], onChange: function () {} });
    eq(c.__log.channels.length, 1, 'channel 수');
    var ch = c.__log.channels[0];
    eq(ch.topic, 'user:uid-1', 'topic');
    ok(ch.cfg && ch.cfg.config && ch.cfg.config.private === true, 'private:true 필수');
    eq(c.__log.bindings.length, 1, 'binding 수');
    eq(c.__log.bindings[0].kind, 'broadcast', 'kind');
    eq(c.__log.bindings[0].filter.event, 'signal', 'event');
    ok(c.__log.bindings.every(function (x) { return x.kind !== 'postgres_changes'; }), 'postgres_changes 금지');
    eq(c.__log.subscribed, 1, 'subscribe 호출');
    off();
    eq(c.__log.removed.length, 1, 'removeChannel');
    eq(c.__log.removed[0], 'user:uid-1', '해지 topic');
  }],
  ['createRealtime: 세션(uid)이 없으면 구독하지 않는다', function () {
    var c = fakeClient();
    var rt = TasteCardV3.ServerAdapter.createRealtime({ client: c, userId: function () { return null; } });
    var called = 0;
    var off = rt({ onChange: function () { called += 1; } });
    eq(c.__log.channels.length, 0, '채널 없음');
    eq(typeof off, 'function');
    off();
    eq(called, 0);
  }],
  ['createRealtime: onChange 는 신호만 받는다(수신 payload·관계 데이터 없음)', function () {
    var c = fakeClient();
    var rt = TasteCardV3.ServerAdapter.createRealtime({ client: c, userId: 'uid-2' });
    var got = [];
    rt({ onChange: function (e) { got.push(e); } });
    var ch = c.__log.channels[0];
    ch.handlers[0]({ event: 'signal', payload: { kind: 'follow_request_changed', requester_id: 'u1', target_id: 'u2', status: 'pending' }, new: {}, old: {} });
    eq(got.length, 1);
    eq(got[0].type, 'request:changed');
    eq(got[0].table, 'follow_requests');
    eq(got[0].action, 'SIGNAL');
    ok(!('new' in got[0]) && !('old' in got[0]) && !('payload' in got[0]), '수신 데이터 전달 금지');
    JSON.stringify(got[0], function (k, v) {
      if (['requester_id', 'target_id', 'new', 'old', 'status'].indexOf(k) >= 0) throw new Error('민감 필드 금지: ' + k);
      return v;
    });
  }],
  ['createRealtime: private 채널 join 전에 세션 토큰을 realtime.setAuth 로 심는다', async function () {
    var c = fakeClient(true);
    var rt = TasteCardV3.ServerAdapter.createRealtime({ client: c, userId: 'uid-3' });
    rt({ onChange: function () {} });
    await tick(); await tick();
    eq(c.__log.setAuth.length, 1, 'setAuth 호출');
    eq(c.__log.setAuth[0], 'tok-abc', '토큰');
    ok(c.__log.order.indexOf('setAuth') < c.__log.order.indexOf('channel'), 'setAuth → channel 순서');
    eq(c.__log.channels[0].topic, 'user:uid-3');
  }],
  ['ServerAdapter.create: realtimeClient 를 주면 private 신호 채널을 구독하고 handler 를 부른다', function () {
    var c = fakeClient();
    var rpc = function () { return Promise.resolve({ ok: true, items: [], total: 0 }); };
    var sel = function () { return Promise.resolve([]); };
    var adapter = TasteCardV3.ServerAdapter.create({
      rpc: rpc, select: sel, session: function () { return { userId: 'u1', isPermanent: true }; }, realtimeClient: c
    });
    var got = [];
    var off = adapter.subscribe(function (ev) { got.push(ev); });
    ok(typeof off === 'function');
    eq(c.__log.channels.length, 1, '채널 1개');
    eq(c.__log.channels[0].topic, 'user:u1', 'topic 은 본인 uid');
    eq(c.__log.bindings[0].kind, 'broadcast', 'broadcast 만');
    ok(c.__log.channels[0].cfg.config.private === true, 'private 채널');
    c.__log.channels[0].handlers[0]({ payload: { kind: 'follow_request_changed' } });
    eq(got.length, 1);
    eq(got[0].payload.changed, 'follow_requests');
    eq(got[0].payload.action, 'SIGNAL');
    eq(got[0].payload.userId, null);
    ok(!('contact' in got[0].payload) && !('allergy' in got[0].payload) && !('requester_id' in got[0].payload), '민감정보 없음');
    off();
    eq(c.__log.removed.length, 1);
  }],
  ['ServerAdapter.create: realtime 이 없으면 subscribe 는 no-op 해지 함수', function () {
    var adapter = TasteCardV3.ServerAdapter.create({
      rpc: function () { return Promise.resolve({}); }, select: function () { return Promise.resolve([]); },
      session: function () { return { userId: 'u1', isPermanent: true }; }
    });
    var off = adapter.subscribe(function () { throw new Error('불리면 안 됨'); });
    eq(typeof off, 'function');
    off();
  }],
  ['ServerAdapter.create: 기존 realtime 함수 옵션도 그대로 동작한다', function () {
    var captured = null;
    var adapter = TasteCardV3.ServerAdapter.create({
      rpc: function () { return Promise.resolve({}); }, select: function () { return Promise.resolve([]); },
      session: function () { return { userId: 'u1', isPermanent: true }; },
      realtime: function (o) { captured = o; return function () {}; }
    });
    var got = [];
    adapter.subscribe(function (ev) { got.push(ev); });
    ok(captured && captured.tables.indexOf('follow_requests') >= 0, 'realtime 함수 전달');
    captured.onChange({ table: 'follow_requests', action: 'UPDATE' });
    eq(got.length, 1);
    eq(got[0].payload.changed, 'follow_requests');
  }],
  ['demoRoom.roster: 서버 RPC(tastecard_v3_get_gathering_roster) 결과를 그대로 쓴다', async function () {
    var calls = [];
    var rpc = function (name, args) {
      calls.push([name, args]);
      if (name === 'tastecard_v3_list_gatherings') return Promise.resolve({ items: [{ id: 'g-1', slug: 'room-1', title: '모임', role: 'guest', memberCount: 4 }], nextCursor: null });
      if (name === 'tastecard_v3_get_gathering_roster') return Promise.resolve({ ok: true, memberCount: 4, items: [
        { displayName: '가상윤서', access: 'visible', userId: 'u-a' },
        { displayName: '가상한결', access: 'blocked_by_me' },
        { displayName: '가상호스트', access: 'unavailable' },
        { displayName: '이름 미등록', access: 'unavailable' }
      ] });
      return Promise.resolve({});
    };
    var adapter = TasteCardV3.ServerAdapter.create({ rpc: rpc, select: function () { return Promise.resolve([]); },
      session: function () { return { userId: 'u1', isPermanent: true }; } });
    var r = await adapter.demoRoom.roster('room-1');
    var rc = calls.filter(function (c) { return c[0] === 'tastecard_v3_get_gathering_roster'; });
    eq(rc.length, 1, 'roster RPC 호출');
    eq(rc[0][1].p_gathering, 'g-1', 'p_gathering');
    eq(r.length, 4);
    eq(r[0].access, 'visible'); eq(r[0].userId, 'u-a');
    eq(r[1].access, 'blocked_by_me'); ok(!('userId' in r[1]), '차단 항목 userId 없음');
    eq(r[2].access, 'unavailable'); ok(!('userId' in r[2]), '비공개 항목 userId 없음');
    ok(JSON.stringify(r).indexOf('blocked_me') < 0, '역방향 차단 값 없음');
  }],
  ['demoRoom.roster: RPC 가 없는 구 스키마(missing_rpc)일 때만 이전 조립으로 폴백한다', async function () {
    var rpc = function (name) {
      if (name === 'tastecard_v3_list_gatherings') return Promise.resolve({ items: [{ id: 'g-1', slug: 'room-1', title: '모임', role: 'host', memberCount: 4 }], nextCursor: null });
      if (name === 'tastecard_v3_get_gathering_roster') { var e = new Error('서버 함수가 없습니다.'); e.code = 'missing_rpc'; return Promise.reject(e); }
      if (name === 'tastecard_v3_list_blocks') return Promise.resolve({ items: [] });
      return Promise.resolve({});
    };
    var sel = function (table, build) {
      if (table === 'cards_view') return Promise.resolve([{ owner_id: 'u-host', name_ko: '가상호스트', card_color: null, created_at: '2026-12-24' }]);
      if (table === 'gathering_members') return Promise.resolve([{ user_id: 'u-host' }, { user_id: 'u-nocard' }]);
      return Promise.resolve([]);
    };
    var adapter = TasteCardV3.ServerAdapter.create({ rpc: rpc, select: sel, session: function () { return { userId: 'u-host', isPermanent: true }; } });
    var r = await adapter.demoRoom.roster('room-1');
    eq(r.length, 2, '호스트+카드없는 멤버');
    eq(r[0].access, 'visible');
    eq(r[1].access, 'unavailable');
  }],
  ['demoRoom.cards: roster handle 로 채우고 get_shared_profile 을 부르지 않는다(익명 참석자 400 제거 · Stage 5.4.3)', async function () {
    var calls = [];
    var rpc = function (name, args) {
      calls.push([name, args]);
      if (name === 'tastecard_v3_list_gatherings') return Promise.resolve({ items: [{ id: 'g-1', slug: 'room-1', title: '모임', role: 'guest', memberCount: 3 }], nextCursor: null });
      if (name === 'tastecard_v3_get_gathering_roster') return Promise.resolve({ ok: true, memberCount: 3, items: [
        { displayName: '나', access: 'visible', userId: 'u-me', handle: 'me_h' },
        { displayName: '가상알파', access: 'visible', userId: 'u-a', handle: 'alpha_h' },
        { displayName: '익명게스트', access: 'visible', userId: 'u-anon', handle: null },
        { displayName: '가상한결', access: 'blocked_by_me' }
      ] });
      return Promise.resolve({});
    };
    var sel = function (table, build) {
      if (table === 'cards_view') return Promise.resolve([
        { owner_id: 'u-me', name_ko: '나', created_at: '1' },
        { owner_id: 'u-a', name_ko: '가상알파', created_at: '2' },
        { owner_id: 'u-anon', name_ko: '익명게스트', created_at: '3' }
      ]);
      return Promise.resolve([]);
    };
    var adapter = TasteCardV3.ServerAdapter.create({ rpc: rpc, select: sel, session: function () { return { userId: 'u-me', isPermanent: true, handle: 'me_h' }; } });
    var cards = await adapter.demoRoom.cards('room-1');
    eq(cards.length, 3, '카드 수');
    var byId = {}; cards.forEach(function (c) { byId[c.userId] = c; });
    eq(byId['u-a'].handle, 'alpha_h', 'visible handle');
    eq(byId['u-anon'].handle, null, '프로필 없는 익명 참석자 handle null');
    eq(byId['u-me'].handle, 'me_h', '내 handle');
    eq(calls.filter(function (c) { return c[0] === 'tastecard_v3_get_shared_profile'; }).length, 0, 'get_shared_profile 호출 0');
    eq(calls.filter(function (c) { return c[0] === 'tastecard_v3_get_gathering_roster'; }).length, 1, 'roster RPC 1회');
  }]
];

window.__runAll = async function () {
  var out = [];
  for (var i = 0; i < cases.length; i++) {
    try { await cases[i][1](); out.push({ name: cases[i][0], ok: true }); }
    catch (e) { out.push({ name: cases[i][0], ok: false, detail: String(e && e.message || e) }); }
  }
  return out;
};
window.__ready = true;
</script></body></html>"""


def main():
    base = os.environ.get("TC_BASE", "http://127.0.0.1:8811")
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        errs = []
        page.on("pageerror", lambda e: errs.append(str(e)[:200]))
        page.route(base + "/__realtime_adapter.html", lambda route: route.fulfill(
            status=200, content_type="text/html; charset=utf-8", body=PAGE))
        page.goto(base + "/__realtime_adapter.html")
        page.wait_for_function("window.__ready === true", timeout=30000)
        results = page.evaluate("window.__runAll()")
        browser.close()

    passed = [r for r in results if r.get("ok")]
    failed = [r for r in results if not r.get("ok")]
    for r in passed:
        print(f"  PASS  {r['name']}")
    for r in failed:
        print(f"  FAIL  {r['name']}  :: {r.get('detail')}")
    if errs:
        print("  page errors:", errs[:3])
    print("\n" + "=" * 64)
    print(f"통과 {len(passed)} · 실패 {len(failed)}")
    print("=" * 64)
    return 0 if not failed and not errs else 1


if __name__ == "__main__":
    sys.exit(main())
