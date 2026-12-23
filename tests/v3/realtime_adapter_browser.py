#!/usr/bin/env python3
"""TasteCard v3 — Stage 5.4 ServerAdapter Realtime 안전 구독 테스트 (Chromium 실행).

- v3/server-adapter.js 의 ServerAdapter.createRealtime / ServerAdapter.create({ realtimeClient }) 검증.
- 안전 불변식: 구독 테이블은 follow_requests 하나, 이벤트는 INSERT/UPDATE 만(DELETE 미구독).
- 수신 payload 는 화면·handler 에 전달하지 않고 "바뀜" 신호만 전달합니다.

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
function fakeClient() {
  var log = { channels: [], removed: [], bindings: [], subscribed: 0 };
  function channel(name) {
    var ch = {
      name: name,
      handlers: [],
      on: function (kind, filter, cb) { log.bindings.push({ channel: name, kind: kind, filter: filter }); ch.handlers.push(cb); return ch; },
      subscribe: function (cb) { log.subscribed += 1; if (cb) cb('SUBSCRIBED'); return ch; },
      unsubscribe: function () {}
    };
    log.channels.push(ch);
    return ch;
  }
  function removeChannel(ch) { log.removed.push(ch.name); }
  return { channel: channel, removeChannel: removeChannel, __log: log };
}
function ok(cond, msg) { if (!cond) throw new Error(msg || 'ok 실패'); }
function eq(a, b, msg) { if (a !== b) throw new Error((msg || 'eq 실패') + ': ' + JSON.stringify(a) + ' !== ' + JSON.stringify(b)); }

var cases = [
  ['createRealtime: client.channel 이 없으면 오류', function () {
    var threw = false;
    try { TasteCardV3.ServerAdapter.createRealtime({}); } catch (e) { threw = true; }
    ok(threw, 'throw 되어야 함');
  }],
  ['createRealtime: follow_requests 만 INSERT·UPDATE 로 구독한다(DELETE·타 테이블 없음)', function () {
    var c = fakeClient();
    var rt = TasteCardV3.ServerAdapter.createRealtime({ client: c });
    eq(typeof rt, 'function');
    var off = rt({ tables: ['follows', 'follow_permissions', 'follow_requests', 'profile_cards', 'blocks', 'archive_entries'],
                   onChange: function () {} });
    var b = c.__log.bindings;
    eq(b.length, 2, 'binding 수');
    ok(b.every(function (x) { return x.kind === 'postgres_changes'; }), 'kind');
    ok(b.every(function (x) { return x.filter.table === 'follow_requests'; }), 'table');
    eq(b.map(function (x) { return x.filter.event; }).sort().join(','), 'INSERT,UPDATE', 'events');
    ok(b.every(function (x) { return x.filter.schema === 'public'; }), 'schema');
    eq(c.__log.subscribed, 1, 'subscribe 호출');
    eq(typeof off, 'function');
    off();
    eq(c.__log.removed.length, 1, 'removeChannel');
  }],
  ['createRealtime: events 옵션에 DELETE 를 넣어도 걸러진다', function () {
    var c = fakeClient();
    var rt = TasteCardV3.ServerAdapter.createRealtime({ client: c, events: ['INSERT', 'UPDATE', 'DELETE', 'delete'] });
    rt({ onChange: function () {} });
    var evs = c.__log.bindings.map(function (x) { return x.filter.event; });
    ok(evs.indexOf('DELETE') < 0 && evs.indexOf('delete') < 0, 'DELETE 구독 금지');
    eq(evs.sort().join(','), 'INSERT,UPDATE');
  }],
  ['createRealtime: onChange 는 신호만 받는다(행 payload 없음)', function () {
    var c = fakeClient();
    var rt = TasteCardV3.ServerAdapter.createRealtime({ client: c });
    var got = [];
    rt({ onChange: function (e) { got.push(e); } });
    var ch = c.__log.channels[0];
    ch.handlers[0]({ eventType: 'INSERT', new: { requester_id: 'u1', target_id: 'u2', status: 'pending' }, old: {} });
    eq(got.length, 1);
    eq(got[0].type, 'request:changed');
    eq(got[0].table, 'follow_requests');
    eq(got[0].action, 'INSERT');
    ok(!('new' in got[0]) && !('old' in got[0]), '행 데이터 전달 금지');
    JSON.stringify(got[0], function (k, v) {
      if (['requester_id', 'target_id', 'new', 'old'].indexOf(k) >= 0) throw new Error('민감 필드 금지: ' + k);
      return v;
    });
  }],
  ['ServerAdapter.create: realtimeClient 를 주면 subscribe 가 follow_requests 만 구독하고 handler 를 부른다', function () {
    var c = fakeClient();
    var rpc = function () { return Promise.resolve({ ok: true, items: [], total: 0 }); };
    var sel = function () { return Promise.resolve([]); };
    var adapter = TasteCardV3.ServerAdapter.create({
      rpc: rpc, select: sel, session: function () { return { userId: 'u1', isPermanent: true }; }, realtimeClient: c
    });
    var got = [];
    var off = adapter.subscribe(function (ev) { got.push(ev); });
    ok(typeof off === 'function');
    var b = c.__log.bindings;
    eq(b.length, 2);
    ok(b.every(function (x) { return x.filter.table === 'follow_requests' && x.filter.event !== 'DELETE'; }), 'table/event');
    c.__log.channels[0].handlers[0]({ eventType: 'INSERT', new: { id: 'r1' } });
    eq(got.length, 1);
    eq(got[0].payload.changed, 'follow_requests');
    eq(got[0].payload.action, 'INSERT');
    eq(got[0].payload.userId, null);
    ok(!('contact' in got[0].payload) && !('allergy' in got[0].payload), '민감정보 없음');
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
