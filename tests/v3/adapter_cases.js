/* ============================================================
   TasteCard v3 — 실제 어댑터(store-v3.js) 계약 테스트 케이스
   ------------------------------------------------------------
   같은 케이스를 ① Node(node --test) ② Chromium(Playwright) 양쪽에서 실행합니다.
   케이스는 `A`(작은 assert 도구)만 받아 쓰므로 러너에 의존하지 않습니다.

     import cases from './adapter_cases.js'   // node
     TasteCardV3.AdapterCases.cases           // browser
   ============================================================ */
(function (global, factory) {
  var api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else {
    global.TasteCardV3 = global.TasteCardV3 || {};
    global.TasteCardV3.AdapterCases = api;
  }
})(typeof window !== 'undefined' ? window : globalThis, function () {
  'use strict';

  function makeRpc(box) {
    var calls = [];
    var rpc = function (name, args) {
      calls.push([name, args]);
      var h = box[name];
      if (typeof h === 'function') return Promise.resolve(h(args));
      if (h && h.error) return Promise.reject(h.error);
      return Promise.resolve(h === undefined ? {} : h);
    };
    return { calls: calls, rpc: rpc };
  }

  function mk(S, box, session) {
    var h = makeRpc(box || {});
    var a = S.create({
      rpc: h.rpc,
      session: function () { return session || { userId: 'u1', isPermanent: true, handle: 'me' }; }
    });
    return { a: a, calls: h.calls };
  }

  var CASES = [];
  function t(name, fn) { CASES.push({ name: name, run: fn }); }

  t('rpc 통로가 없으면 만들 수 없다', function (A, S) {
    A.throws(function () { S.create({}); }, /rpc/);
  });

  t('session 값이 그대로 전달된다', function (A, S) {
    var x = mk(S, {}, { userId: 'u9', isPermanent: false });
    A.deep(x.a.session(), { userId: 'u9', isPermanent: false, handle: null });
  });

  t('profile.get: 프로필이 없으면 exists=false 기본값', async function (A, S) {
    var x = mk(S, { tastecard_v3_get_my_profile: { ok: true, exists: false, userId: 'u1' } });
    var p = await x.a.profile.get();
    A.eq(x.calls[0][0], 'tastecard_v3_get_my_profile');
    A.eq(p.exists, false);
    A.deep(p.card, { nameKo: '', nameEn: '', likes: [], avoids: [], notes: [], into: [], regions: [], drinkPrefs: [], noAlcohol: false, role: '', theme: 'ivory' });
    A.eq(p.sensitive.allergyStatus, 'unknown');
  });

  t('profile.get: 본인 민감정보·recovery 가 그대로 온다', async function (A, S) {
    var x = mk(S, {
      tastecard_v3_get_my_profile: {
        ok: true, exists: true, userId: 'u1', handle: 'me', version: 3, updatedAt: '2026-12-18T00:00:00Z',
        card: { nameKo: '김지현', likes: ['프렌치'] },
        sensitive: { contact: '010-1', allergies: ['갑각류'], allergyStatus: 'listed', allergyCollectConsent: true },
        recovery: { enabled: false, hasCode: false }
      }
    });
    var p = await x.a.profile.get();
    A.eq(p.exists, true);
    A.eq(p.version, 3);
    A.eq(p.sensitive.allergyStatus, 'listed');
    A.eq(p.recovery.enabled, false);
  });

  t('profile.save: 카드·버전·성인확인·핸들을 RPC 인자로 보낸다', async function (A, S) {
    var x = mk(S, { tastecard_v3_save_profile_card: { ok: true, version: 2 } });
    await x.a.profile.save({ nameKo: '김지현' }, { expectedVersion: 1, adultConfirmed: true, handle: 'me' });
    A.eq(x.calls[0][0], 'tastecard_v3_save_profile_card');
    A.deep(x.calls[0][1], { p_card: { nameKo: '김지현' }, p_expected_version: 1, p_adult_confirmed: true, p_handle: 'me' });
  });

  t('profile.save: 버전 충돌은 version_conflict + 서버 카드', async function (A, S) {
    var x = mk(S, {
      tastecard_v3_save_profile_card: { ok: false, hint: 'version_conflict', serverVersion: 5, serverCard: { version: 5 } }
    });
    var e = await A.rejects(x.a.profile.save({ nameKo: 'x' }, { expectedVersion: 4 }));
    A.eq(e.name, 'Tc3Error');
    A.eq(e.code, 'version_conflict');
    A.eq(e.retryable, true);
    A.deep(e.details.serverCard, { version: 5 });
  });

  t('profile.setSensitive: 동의 없이 보내도 서버가 판단하도록 그대로 전달', async function (A, S) {
    var x = mk(S, { tastecard_v3_set_profile_sensitive: { ok: true, allergyStatus: 'unknown' } });
    await x.a.profile.setSensitive({ contact: '010-1', allergies: ['갑각류'], allergyStatus: 'listed' });
    A.deep(x.calls[0][1], {
      p_contact: '010-1', p_allergies: ['갑각류'], p_allergy_status: 'listed', p_allergy_collect_consent: false
    });
  });

  t('profile.setHandle / suggestHandle / handleAvailable', async function (A, S) {
    var x = mk(S, {
      tastecard_v3_set_handle: { ok: true, handle: 'me2' },
      tastecard_v3_suggest_handle: { suggestions: ['a1', 'a2', 'a3'] },
      tastecard_v3_handle_available: { available: false, hint: 'handle_taken' }
    });
    A.eq((await x.a.profile.setHandle('ME2')).handle, 'me2');
    A.eq((await x.a.profile.suggestHandle('김지현')).suggestions.length, 3);
    A.eq((await x.a.profile.handleAvailable('me')).available, false);
    A.deep(x.calls.map(function (c) { return c[0]; }),
      ['tastecard_v3_set_handle', 'tastecard_v3_suggest_handle', 'tastecard_v3_handle_available']);
  });

  t('profile.deleteAll: 확인 없이는 서버를 부르지 않는다', async function (A, S) {
    var x = mk(S, {});
    var e = await A.rejects(x.a.profile.deleteAll(false));
    A.eq(e.code, 'confirm_required');
    A.eq(x.calls.length, 0);
  });

  t('people.get: 정식 계정이 아니면 identity_required (호출 전 차단)', async function (A, S) {
    var x = mk(S, {}, { userId: 'u1', isPermanent: false });
    var e = await A.rejects(x.a.people.get('u2'));
    A.eq(e.code, 'identity_required');
    A.eq(x.calls.length, 0);
  });

  t('people.get: RPC 이름·인자·뷰 필드', async function (A, S) {
    var x = mk(S, { tastecard_v3_get_shared_profile: { view: 'request_stage', userId: 'u2' } });
    var p = await x.a.people.get('u2');
    A.eq(x.calls[0][0], 'tastecard_v3_get_shared_profile');
    A.deep(x.calls[0][1], { p_user: 'u2' });
    A.eq(p.view, 'request_stage');
  });

  t('requests.send: 임시 공개는 요청 단계 플래그로만 전달(기본 false)', async function (A, S) {
    var x = mk(S, { tastecard_v3_send_follow_request: { ok: true, id: 'r1', status: 'pending' } });
    await x.a.requests.send({ targetUserId: 'u2', intro: { company: '삼성SDI' }, sourceGatheringId: null });
    A.deep(x.calls[0][1], {
      p_target: 'u2', p_intro: { company: '삼성SDI' }, p_source_gathering: null,
      p_disclosure_contact: false, p_disclosure_allergy: false
    });
    await x.a.requests.send({ targetUserId: 'u2', requestDisclosure: { contact: true, allergy: 'yes' } });
    A.eq(x.calls[1][1].p_disclosure_contact, true);
    A.eq(x.calls[1][1].p_disclosure_allergy, false);
  });

  t('requests.list: 기본은 받은 요청, 페이지 형태 유지', async function (A, S) {
    var x = mk(S, { tastecard_v3_list_follow_requests: { items: [{ id: 'r1' }], nextCursor: 20, total: 21, direction: 'in' } });
    var out = await x.a.requests.list({});
    A.deep(x.calls[0][1], { p_direction: 'in', p_cursor: 0, p_limit: 20 });
    A.eq(out.items.length, 1);
    A.eq(out.nextCursor, 20);
    A.eq(out.total, 21);
  });

  t('requests.respond: accept/reject 만 허용하고 권한을 함께 보낸다', async function (A, S) {
    var x = mk(S, {
      tastecard_v3_approve_follow_request: { ok: true, status: 'accepted' },
      tastecard_v3_reject_follow_request: { ok: true, status: 'rejected' }
    });
    await x.a.requests.respond('r1', 'accept', { permissions: { contact: true, allergy: false } });
    A.deep(x.calls[0][1], { p_request: 'r1', p_contact: true, p_allergy: false });
    await x.a.requests.respond('r1', 'reject', { permissions: { contact: true } });
    A.deep(x.calls[1][1], { p_request: 'r1' });
    var e = await A.rejects(x.a.requests.respond('r1', 'maybe'));
    A.eq(e.code, 'invalid_input');
  });

  t('requests.setDisclosure / cancel', async function (A, S) {
    var x = mk(S, {
      tastecard_v3_set_request_disclosure: { ok: true, status: 'pending' },
      tastecard_v3_cancel_follow_request: { ok: true, status: 'cancelled' }
    });
    await x.a.requests.setDisclosure('r1', { contact: false, allergy: true });
    A.deep(x.calls[0][1], { p_request: 'r1', p_contact: false, p_allergy: true });
    await x.a.requests.cancel('r1');
    A.eq(x.calls[1][0], 'tastecard_v3_cancel_follow_request');
  });

  t('following / followers 목록과 제거', async function (A, S) {
    var x = mk(S, {
      tastecard_v3_list_following: { items: [{ userId: 'u2' }], total: 1 },
      tastecard_v3_list_followers: { items: [], total: 0 },
      tastecard_v3_unfollow: { ok: true, removed: true },
      tastecard_v3_remove_follower: { ok: true, removed: true }
    });
    var f = await x.a.following.list({ query: '김', groupIds: ['g1'], sort: 'recent', cursor: 0, limit: 20 });
    A.deep(x.calls[0][1], { p_query: '김', p_group_ids: ['g1'], p_sort: 'recent', p_cursor: 0, p_limit: 20 });
    A.eq(f.total, 1);
    await x.a.following.remove('u2');
    A.deep(x.calls[1][1], { p_target: 'u2' });
    await x.a.followers.remove('u3');
    A.deep(x.calls[2][1], { p_follower: 'u3' });
  });

  t('permissions get/set 은 팔로워 기준으로 전달한다', async function (A, S) {
    var x = mk(S, {
      tastecard_v3_get_follow_permission: { userId: 'u2', contact: false, allergy: true },
      tastecard_v3_set_follow_permission: { ok: true, userId: 'u2', contact: true, allergy: false }
    });
    A.eq((await x.a.permissions.get('u2')).allergy, true);
    await x.a.permissions.set('u2', { contact: true });
    A.deep(x.calls[1][1], { p_follower: 'u2', p_contact: true, p_allergy: false });
  });

  t('blocks add/remove', async function (A, S) {
    var x = mk(S, {
      tastecard_v3_block_user: { ok: true, blocked: true },
      tastecard_v3_unblock_user: { ok: true, blocked: false }
    });
    await x.a.blocks.add('u2');
    await x.a.blocks.remove('u2');
    A.deep(x.calls.map(function (c) { return c[0]; }), ['tastecard_v3_block_user', 'tastecard_v3_unblock_user']);
  });

  t('search: 기본 모드는 handle, 잘린 결과 표시', async function (A, S) {
    var x = mk(S, {
      tastecard_v3_search_profiles: { items: [{ handle: 'abc' }], nextCursor: 20, total: 40, truncated: true, mode: 'handle', minQueryLength: 2 }
    });
    var out = await x.a.search.profiles({ query: 'ab' });
    A.deep(x.calls[0][1], { p_query: 'ab', p_mode: 'handle', p_cursor: 0, p_limit: 20 });
    A.eq(out.truncated, true);
    A.eq(out.minQueryLength, 2);
  });

  t('gatherings.list 는 아직 구현되지 않았음을 분명히 알린다', async function (A, S) {
    var x = mk(S, {});
    var e = await A.rejects(x.a.gatherings.list());
    A.eq(e.code, 'not_implemented');
  });

  t('오류 정규화: 서버 hint → Tc3Error 코드·재시도 여부', async function (A, S) {
    var x = mk(S, { tastecard_v3_search_profiles: { error: { message: '잠시 후', hint: 'rate_limited', code: 'P0001' } } });
    var e = await A.rejects(x.a.search.profiles({ query: 'ab' }));
    A.eq(e.code, 'rate_limited');
    A.eq(e.retryable, true);
    A.eq(e.retryAfterMs, 60000);
  });

  t('오류 정규화: 익명 계정·권한·네트워크', async function (A, S) {
    var x = mk(S, { tastecard_v3_get_shared_profile: { error: { message: '계정 연결', hint: 'identity_required', code: '42501' } } });
    A.eq((await A.rejects(x.a.people.get('u2'))).code, 'identity_required');

    var y = mk(S, { tastecard_v3_list_following: { error: { message: '권한이 없습니다', code: '42501' } } });
    A.eq((await A.rejects(y.a.following.list({}))).code, 'permission_denied');

    var z = mk(S, { tastecard_v3_list_followers: { error: { message: 'Failed to fetch', code: '' } } });
    var e = await A.rejects(z.a.followers.list({}));
    A.eq(e.code, 'network');
    A.eq(e.retryable, true);
  });

  t('캐시하지 않는다 — 같은 조회를 두 번 하면 RPC 도 두 번', async function (A, S) {
    var x = mk(S, { tastecard_v3_get_shared_profile: { view: 'minimal' } });
    await x.a.people.get('u2');
    await x.a.people.get('u2');
    A.eq(x.calls.length, 2);
  });

  t('auth.startLink 는 인증 모듈이 없으면 명확히 실패한다', async function (A, S) {
    var x = mk(S, {});
    var e = await A.rejects(x.a.auth.startLink({ email: 'a@b.c' }));
    A.eq(e.code, 'server_error');
  });

  return { cases: CASES, makeRpc: makeRpc };
});
