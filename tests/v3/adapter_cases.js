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
    // 2026-12-18 확정: 이름 검색은 기본 허용(opt-out)
    A.eq(p.searchable, true);
    A.eq(p.searchableExplicit, false);
  });

  t('profile.get: 본인 민감정보·recovery 가 그대로 온다', async function (A, S) {
    var x = mk(S, {
      tastecard_v3_get_my_profile: {
        ok: true, exists: true, userId: 'u1', handle: 'me', version: 3, updatedAt: '2026-12-18T00:00:00Z',
        card: { nameKo: '가상테스터A', likes: ['프렌치'] },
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
    await x.a.profile.save({ nameKo: '가상테스터A' }, { expectedVersion: 1, adultConfirmed: true, handle: 'me' });
    A.eq(x.calls[0][0], 'tastecard_v3_save_profile_card');
    A.deep(x.calls[0][1], { p_card: { nameKo: '가상테스터A' }, p_expected_version: 1, p_adult_confirmed: true, p_handle: 'me' });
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
      p_contact: '010-1', p_allergies: ['갑각류'], p_allergy_status: 'listed', p_allergy_collect_consent: false,
      p_policy_version: null
    });
  });

  t('profile.setSensitive: 화면이 보여 준 정책 버전을 그대로 실어 보낸다', async function (A, S) {
    var h = makeRpc({
      tastecard_v3_set_profile_sensitive: { ok: true, policyVersion: '2026-12-v2.4', policyVersionAcknowledged: true }
    });
    var a = S.create({ rpc: h.rpc, session: function () { return { userId: 'u1', isPermanent: true }; },
                       policyVersion: '2026-12-v2.4' });
    var out = await a.profile.setSensitive({ contact: '', allergyCollectConsent: false });
    A.eq(h.calls[0][1].p_policy_version, '2026-12-v2.4');
    A.eq(out.policyVersion, '2026-12-v2.4');
  });

  t('profile.get: policy 블록(서버 버전·재동의 필요)을 그대로 넘긴다', async function (A, S) {
    var x = mk(S, { tastecard_v3_get_my_profile: {
      ok: true, exists: true, userId: 'u1', version: 2,
      policy: { version: '2026-12-v3.0', sensitiveVersion: '2026-12-v2.4', reconsentRequired: true }
    } });
    var p = await x.a.profile.get();
    A.eq(p.policy.reconsentRequired, true);
    A.eq(p.policy.version, '2026-12-v3.0');
  });

  t('profile.setSearchable: 이름 노출(opt-out)을 명시적으로 켜거나 끈다', async function (A, S) {
    var x = mk(S, { tastecard_v3_set_searchable: { ok: true, searchable: false } });
    var out = await x.a.profile.setSearchable(false, '2026-12-v2.4');
    A.deep(x.calls[0][1], { p_enabled: false, p_policy_version: '2026-12-v2.4' });
    A.eq(out.searchable, false);
    await x.a.profile.setSearchable();
    A.eq(x.calls[1][1].p_enabled, false);
    await x.a.profile.setSearchable(true);
    A.eq(x.calls[2][1].p_enabled, true);
  });

  t('profile.setHandle / suggestHandle / handleAvailable', async function (A, S) {
    var x = mk(S, {
      tastecard_v3_set_handle: { ok: true, handle: 'me2' },
      tastecard_v3_suggest_handle: { suggestions: ['a1', 'a2', 'a3'] },
      tastecard_v3_handle_available: { available: false, hint: 'handle_taken' }
    });
    A.eq((await x.a.profile.setHandle('ME2')).handle, 'me2');
    A.eq((await x.a.profile.suggestHandle('가상테스터A')).suggestions.length, 3);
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
    await x.a.requests.send({ targetUserId: 'u2', intro: { company: '샘플컴퍼니' }, sourceGatheringId: null });
    A.deep(x.calls[0][1], {
      p_target: 'u2', p_intro: { company: '샘플컴퍼니' }, p_source_gathering: null,
      p_disclosure_contact: false, p_disclosure_allergy: false
    });
    await x.a.requests.send({ targetUserId: 'u2', requestDisclosure: { contact: true, allergy: 'yes' } });
    A.eq(x.calls[1][1].p_disclosure_contact, true);
    A.eq(x.calls[1][1].p_disclosure_allergy, false);
  });

  t('requests.list: 기본은 받은 요청, 페이지 형태 유지 · 상태 필터와 counts 를 그대로 전달', async function (A, S) {
    var x = mk(S, { tastecard_v3_list_follow_requests: { items: [{ id: 'r1', status: 'accepted' }], nextCursor: 20, total: 21, direction: 'out',
      counts: { pending: 1, accepted: 2, rejected: 1, cancelled: 1, expired: 1 } } });
    var out = await x.a.requests.list({});
    A.deep(x.calls[0][1], { p_direction: 'in', p_cursor: 0, p_limit: 20, p_status: null });
    A.eq(out.items.length, 1);
    A.eq(out.nextCursor, 20);
    A.eq(out.total, 21);
    A.eq(out.status, null);
    A.deep(out.counts, { pending: 1, accepted: 2, rejected: 1, cancelled: 1, expired: 1 });
    var y = await x.a.requests.list({ direction: 'out', status: 'accepted', cursor: 20, limit: 10 });
    A.deep(x.calls[1][1], { p_direction: 'out', p_cursor: 20, p_limit: 10, p_status: 'accepted' });
    A.eq(y.direction, 'out');
    A.eq(y.status, 'accepted');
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

  t('blocks add/remove/unblock/list', async function (A, S) {
    var x = mk(S, {
      tastecard_v3_block_user: { ok: true, blocked: true, endedFollows: 2, removedArchives: 2, cancelledRequests: 1 },
      tastecard_v3_unblock_user: { ok: true, blocked: false, restored: false },
      tastecard_v3_list_blocks: { items: [{ userId: 'u2', blockedAt: '2026-12-18T00:00:00Z' }], total: 1 }
    });
    var b = await x.a.blocks.add('u2');
    A.eq(b.removedArchives, 2);
    await x.a.blocks.remove('u2');
    await x.a.blocks.unblock('u2');
    A.deep(x.calls.map(function (c) { return c[0]; }),
      ['tastecard_v3_block_user', 'tastecard_v3_unblock_user', 'tastecard_v3_unblock_user']);
    var list = await x.a.blocks.list({});
    A.eq(list.total, 1);
    A.eq(list.items[0].userId, 'u2');
    A.deep(x.calls[3][1], { p_cursor: 0, p_limit: 20 });
  });

  t('blocks.add: 모임 내 차단 정책(gatheringPolicy=hide_cards) 응답을 그대로 전달한다 (Stage 4A.2)', async function (A, S) {
    var x = mk(S, {
      tastecard_v3_block_user: {
        ok: true, blocked: true, endedFollows: 2, removedArchives: 2, cancelledRequests: 1,
        notified: false, gatheringPolicy: 'hide_cards'
      }
    });
    var b = await x.a.blocks.add('u2');
    A.deep(x.calls[0][1], { p_target: 'u2' });
    A.eq(b.blocked, true);
    A.eq(b.notified, false);
    A.eq(b.gatheringPolicy, 'hide_cards');
  });

  t('archive.consent / setConsent 는 문구 버전을 받아 그대로 보낸다', async function (A, S) {
    var x = mk(S, {
      tastecard_v3_archive_consent_state: { allowArchive: false, policyVersion: '2026-12-v3.0' },
      tastecard_v3_set_archive_consent: { ok: true, allowArchive: true, policyVersion: '2026-12-v3.0', purgedSnapshots: 0 }
    });
    var st = await x.a.archive.consent();
    A.eq(st.allowArchive, false);
    var out = await x.a.archive.setConsent(true, '2026-12-v3.0');
    A.deep(x.calls[1][1], { p_allow: true, p_policy_version: '2026-12-v3.0' });
    A.eq(out.allowArchive, true);
    await x.a.archive.setConsent(false);
    A.eq(x.calls[2][1].p_allow, false);
  });

  t('archive.list 는 필터·정렬·페이지를 그대로 전달하고 페이지 형태를 돌려준다', async function (A, S) {
    var x = mk(S, { tastecard_v3_list_archive: { items: [{ userId: 'u2', cardStatus: 'preserved' }], nextCursor: null, total: 1 } });
    var out = await x.a.archive.list({ query: '김', groupIds: ['g1'], sort: 'name', cursor: 20, limit: 10 });
    A.deep(x.calls[0][1], { p_query: '김', p_group_ids: ['g1'], p_sort: 'name', p_cursor: 20, p_limit: 10 });
    A.eq(out.total, 1);
    A.eq(out.items[0].cardStatus, 'preserved');
  });

  t('archive.get / remove: 삭제는 확인 없이는 서버를 부르지 않는다', async function (A, S) {
    var x = mk(S, { tastecard_v3_get_archive: { userId: 'u2', cardStatus: 'not_consented', note: null, groups: [] },
                    tastecard_v3_delete_archive: { ok: true, removed: true } });
    var d = await x.a.archive.get('u2');
    A.eq(d.cardStatus, 'not_consented');
    var e = await A.rejects(x.a.archive.remove('u2'));
    A.eq(e.code, 'confirm_required');
    A.eq(x.calls.length, 1);
    await x.a.archive.remove('u2', true);
    A.deep(x.calls[1][1], { p_subject: 'u2', p_confirm: true });
  });

  t('notes get/save/remove 와 DTO', async function (A, S) {
    var x = mk(S, {
      tastecard_v3_get_note: { userId: 'u2', note: '샘플 기획', updatedAt: '2026-12-18T00:00:00Z' },
      tastecard_v3_save_note: { userId: 'u2', note: '새 메모', updatedAt: '2026-12-18T01:00:00Z' },
      tastecard_v3_remove_note: { ok: true, removed: true }
    });
    var g = await x.a.notes.get('u2');
    A.eq(g.note, '샘플 기획');
    var s = await x.a.notes.save('u2', '새 메모');
    A.deep(x.calls[1][1], { p_user: 'u2', p_note: '새 메모' });
    A.eq(s.note, '새 메모');
    await x.a.notes.remove('u2');
    A.deep(x.calls[2][1], { p_user: 'u2' });
  });

  t('groups: list/create/rename/remove/setMembers/setForPerson — 계약 DTO 반환', async function (A, S) {
    var x = mk(S, {
      tastecard_v3_list_groups: { items: [{ id: 'g1', name: '모임', memberCount: 2 }], total: 1 },
      tastecard_v3_create_group: { ok: true, group: { id: 'g2', name: '가족', memberCount: 0 } },
      tastecard_v3_rename_group: { ok: true, group: { id: 'g2', name: '가족·친척' } },
      tastecard_v3_remove_group: { ok: true, removed: true },
      tastecard_v3_set_group_members: { ok: true, group: { id: 'g2', name: '가족·친척', memberCount: 1 } },
      tastecard_v3_set_groups_for_person: { ok: true, userId: 'u2', groups: [{ id: 'g2', name: '가족·친척' }] }
    });
    A.eq((await x.a.groups.list()).length, 1);
    A.eq((await x.a.groups.create('가족')).id, 'g2');
    A.deep(x.calls[1][1], { p_name: '가족' });
    A.eq((await x.a.groups.rename('g2', '가족·친척')).name, '가족·친척');
    A.eq((await x.a.groups.setMembers('g2', ['u2'])).memberCount, 1);
    A.deep(x.calls[3][1], { p_group: 'g2', p_user_ids: ['u2'] });
    var per = await x.a.groups.setForPerson('u2', ['g2']);
    A.deep(x.calls[4][1], { p_user: 'u2', p_group_ids: ['g2'] });
    A.eq(per.groups[0].id, 'g2');
    await x.a.groups.remove('g1');
    A.deep(x.calls[5][1], { p_group: 'g1' });
  });

  t('saveNoteWithGroups: null 은 "건드리지 않음"으로 전달(부분 저장 없음)', async function (A, S) {
    var x = mk(S, { tastecard_v3_save_note_and_groups: { ok: true, note: { note: 'n' }, groups: [] } });
    await x.a.saveNoteWithGroups('u2', 'n', ['g1']);
    A.deep(x.calls[0][1], { p_user: 'u2', p_note: 'n', p_group_ids: ['g1'] });
    await x.a.saveNoteWithGroups('u2', null, null);
    A.deep(x.calls[1][1], { p_user: 'u2', p_note: null, p_group_ids: null });
  });

  t('search: 기본 모드는 both(이름+핸들), 앞의 @ 를 떼고 보낸다 · 잘린 결과 표시 · relationship 그대로', async function (A, S) {
    var x = mk(S, {
      tastecard_v3_search_profiles: { items: [{ userId: 'u2', handle: 'abc', displayName: { ko: '김', en: 'Kim' }, matchKind: 'name', relationship: 'following' }],
        nextCursor: 20, total: 40, truncated: true, mode: 'both', minQueryLength: 2 }
    });
    var out = await x.a.search.profiles({ query: ' @ab ' });
    A.deep(x.calls[0][1], { p_query: 'ab', p_mode: 'both', p_cursor: 0, p_limit: 20 });
    A.eq(out.truncated, true);
    A.eq(out.minQueryLength, 2);
    A.eq(out.items[0].relationship, 'following');
    await x.a.search.profiles({ query: 'ab', mode: 'name' });
    A.eq(x.calls[1][1].p_mode, 'name');
  });

  t('gatherings.list 는 서버 목록 RPC 를 부른다', async function (A, S) {
    var x = mk(S, { tastecard_v3_list_gatherings: { items: [{ id: 'g1', title: '모임', role: 'host', memberCount: 3 }], total: 1 } });
    var out = await x.a.gatherings.list({ cursor: 0, limit: 10 });
    A.deep(x.calls[0][1], { p_cursor: 0, p_limit: 10 });
    A.eq(out.items[0].role, 'host');
    A.eq(out.total, 1);
  });

  t('gatherings.list: memberCount 는 실제 인원수 그대로 · 카드·민감정보 키 없음 (Stage 4A.2)', async function (A, S) {
    var x = mk(S, {
      tastecard_v3_list_gatherings: {
        items: [{
          id: 'g1', slug: 'room1', title: '모임', status: 'active', role: 'guest',
          memberCount: 3, createdAt: '2026-12-18T00:00:00Z', expiresAt: '2027-01-17T00:00:00Z',
          lastActivityAt: '2026-12-18T00:00:00Z'
        }],
        nextCursor: null, total: 1
      }
    });
    var out = await x.a.gatherings.list({});
    var it = out.items[0];
    // 차단해도 실제 인원수(memberCount)는 유지된다 — 어댑터가 값을 깎거나 바꾸지 않는다.
    A.eq(it.memberCount, 3);
    A.deep(Object.keys(it).sort(), ['createdAt', 'expiresAt', 'id', 'lastActivityAt', 'memberCount', 'myCardColor', 'myCardColorVersion', 'role', 'slug', 'status', 'title']);
    ['card', 'cards', 'contact', 'allergy', 'likes', 'avoids', 'blocked', 'hiddenCount'].forEach(function (k) {
      A.ok(!(k in it));
    });
  });

  t('gatherings.myCard: 내 모임 카드 사본은 RPC 그대로 넘긴다', async function (A, S) {
    var x = mk(S, { tastecard_v3_get_my_gathering_card: { ok: true, exists: true, gatheringId: 'g1', card: { nameKo: '가상테스터A' } } });
    var out = await x.a.gatherings.myCard('g1');
    A.deep(x.calls[0][1], { p_gathering: 'g1' });
    A.eq(out.exists, true);
    A.eq(out.card.nameKo, '가상테스터A');
  });

  t('subscribe: 실시간 통로가 없으면 아무 일도 하지 않는 해지 함수', function (A, S) {
    var x = mk(S, {});
    var off = x.a.subscribe(function () {});
    A.eq(typeof off, 'function');
    off();
  });

  t('subscribe: 이벤트는 민감정보 없이 id·테이블만 전달한다', function (A, S) {
    var captured = null;
    var h = makeRpc({});
    var a = S.create({
      rpc: h.rpc,
      session: function () { return { userId: 'u1', isPermanent: true }; },
      realtime: function (opts) { captured = opts; return function () {}; }
    });
    var got = [];
    a.subscribe(function (ev) { got.push(ev); });
    A.ok(captured && captured.tables.indexOf('follow_permissions') >= 0);
    A.deep(captured.tables.slice().sort(), ['archive_entries', 'blocks', 'follow_permissions', 'follow_requests', 'follows', 'profile_cards']);
    captured.onChange({ table: 'follow_permissions', action: 'UPDATE', userId: 'u2' });
    A.eq(got[0].payload.userId, 'u2');
    A.eq(got[0].payload.changed, 'follow_permissions');
    A.ok(!('contact' in got[0].payload) && !('allergy' in got[0].payload));
  });

  t('privateRecords.list/remove — 개인 기록 목록(배열)·전체 삭제·그룹 하나 빼기 (Stage 4A/4A.1)', async function (A, S) {
    var x = mk(S, {
      tastecard_v3_list_private_records: { items: [{ userId: 'u2', note: '차단 전 메모', updatedAt: '2026-12-18T00:00:00Z', groups: [{ id: 'g1', name: '모임' }] },
        { userId: 'u3', note: null, updatedAt: null, groups: [{ id: 'g1', name: '모임' }] }], total: 2 },
      tastecard_v3_remove_private_record: { ok: true, removed: true, notesRemoved: 1, groupMembershipsRemoved: 1 },
      tastecard_v3_remove_private_group: { ok: true, removed: true, groupMembershipsRemoved: 1 }
    });
    var rows = await x.a.privateRecords.list();
    A.eq(x.calls[0][0], 'tastecard_v3_list_private_records');
    A.ok(Array.isArray(rows));
    A.eq(rows.length, 2);
    A.eq(rows[0].note, '차단 전 메모');
    A.eq(rows[0].groups[0].name, '모임');
    A.eq(rows[1].note, null);
    var out = await x.a.privateRecords.remove('u2');
    A.deep(x.calls[1][1], { p_user: 'u2' });
    A.eq(out.removed, true);
    var g = await x.a.privateRecords.removeFromGroup('u3', 'g1');
    A.deep(x.calls[2][1], { p_user: 'u3', p_group: 'g1' });
    A.eq(g.groupMembershipsRemoved, 1);
  });

  t('subscribe: { onChange } 객체 호출도 받아 준다(Stage 4A mock 호환)', function (A, S) {
    var captured = null;
    var h = makeRpc({});
    var a = S.create({
      rpc: h.rpc,
      session: function () { return { userId: 'u1', isPermanent: true }; },
      realtime: function (opts) { captured = opts; return function () {}; }
    });
    var got = [];
    a.subscribe({ onChange: function (ev) { got.push(ev); } });
    captured.onChange({ table: 'blocks', action: 'INSERT', userId: 'u2' });
    A.eq(got.length, 1);
    A.eq(got[0].payload.userId, 'u2');
    A.eq(got[0].payload.changed, 'blocks');
  });

  t('오류 정규화: retry_later(거절 뒤 재요청 대기)·not_blocked', async function (A, S) {
    var x = mk(S, { tastecard_v3_send_follow_request: { error: { message: '거절된 요청입니다.', hint: 'retry_later', code: '42501' } } });
    var e = await A.rejects(x.a.requests.send({ targetUserId: 'u2' }));
    A.eq(e.code, 'retry_later');
    A.eq(e.retryable, true);
    var y = mk(S, { tastecard_v3_remove_private_record: { error: { message: '차단 관계가 아닙니다.', hint: 'not_blocked', code: '22023' } } });
    A.eq((await A.rejects(y.a.privateRecords.remove('u5'))).code, 'not_blocked');
  });

  t('오류 정규화: 정책 동의 코드도 Tc3Error 로 온다', async function (A, S) {
    var x = mk(S, { tastecard_v3_set_archive_consent: { error: { message: '문구 변경', hint: 'policy_version_mismatch', code: '22023' } } });
    A.eq((await A.rejects(x.a.archive.setConsent(true, 'old'))).code, 'policy_version_mismatch');
    var y = mk(S, { tastecard_v3_set_profile_sensitive: { error: { message: '재동의', hint: 'reconsent_required', code: '22023' } } });
    var e = await A.rejects(y.a.profile.setSensitive({}));
    A.eq(e.code, 'reconsent_required');
    A.eq(e.retryable, false);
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

  t('auth.startLink: 인증 모듈의 startEmailLink 에 이메일을 넘기고 잘못된 방식은 거절한다', async function (A, S) {
    var seen = [];
    var authImpl = {
      startEmailLink: function (email) {
        seen.push(email);
        return Promise.resolve({ pending: true, method: 'email_otp', email: email, type: 'email_change' });
      }
    };
    var a = S.create({ rpc: makeRpc({}).rpc, session: function () { return { userId: 'u1', isPermanent: false }; }, auth: authImpl });
    var out = await a.auth.startLink({ method: 'email_otp', email: 'new@example.com' });
    A.deep(seen, ['new@example.com']);
    A.eq(out.type, 'email_change');
    var e = await A.rejects(a.auth.startLink({ method: 'sms', email: 'new@example.com' }));
    A.eq(e.code, 'invalid_input');
    A.eq(seen.length, 1);
  });

  t('auth.verify: 코드를 verifyEmailCode 에 넘기고 연결 뒤 refresh 를 부른다', async function (A, S) {
    var seen = [];
    var authImpl = {
      verifyEmailCode: function (code) { seen.push(['verify', code]); return Promise.resolve({ userId: 'u1', isPermanent: true }); },
      refresh: function () { seen.push(['refresh']); return Promise.resolve({ userId: 'u1', isPermanent: true }); }
    };
    var a = S.create({ rpc: makeRpc({}).rpc, session: function () { return { userId: 'u1', isPermanent: true }; }, auth: authImpl });
    var out = await a.auth.verify({ code: '123456' });
    A.deep(seen, [['verify', '123456'], ['refresh']]);
    A.eq(out.isPermanent, true);
  });

  t('auth: 이메일 OTP 오류 코드(otp_expired·rate limit)를 Tc3Error 로 보존한다', async function (A, S) {
    var a1 = S.create({ rpc: makeRpc({}).rpc, auth: { verifyEmailCode: function () {
      return Promise.reject({ message: '인증 코드가 만료되었거나 올바르지 않습니다.', code: 'otp_expired', hint: 'otp_expired' });
    } } });
    var e1 = await A.rejects(a1.auth.verify({ code: '123456' }));
    A.eq(e1.code, 'otp_expired');
    A.eq(e1.retryable, false);
    var a2 = S.create({ rpc: makeRpc({}).rpc, auth: { startEmailLink: function () {
      return Promise.reject({ message: '메일 발송 요청이 너무 잦습니다.', code: 'over_email_send_rate_limit', hint: 'over_email_send_rate_limit' });
    } } });
    var e2 = await A.rejects(a2.auth.startLink({ email: 'a@b.c' }));
    A.eq(e2.code, 'over_email_send_rate_limit');
    A.eq(e2.retryable, true);
  });

  /* ---------- Stage 4B.3 — 명함 컬러 · 모임 명함 컬러 검증 ---------- */

  t('Stage 4B.3: normalizeCardColor — 프리셋 9종과 #RRGGBB 만 허용(대문자 정규화)', function (A, S) {
    A.eq(S.normalizeCardColor('burgundy'), 'Burgundy');
    A.eq(S.normalizeCardColor('Forest Green'), 'Forest Green');
    A.eq(S.normalizeCardColor('#1b2430'), '#1B2430');
    A.eq(S.normalizeCardColor('#ABC123'), '#ABC123');
    A.eq(S.normalizeCardColor('#12345'), null);
    A.eq(S.normalizeCardColor('#1234567'), null);
    A.eq(S.normalizeCardColor('123456'), null);
    A.eq(S.normalizeCardColor('red'), null);
    A.eq(S.normalizeCardColor(''), null);
    A.eq(S.normalizeCardColor(null), null);
    A.eq(S.CARD_COLOR_PRESETS.length, 9);
  });

  t('Stage 4B.3: profile.setCardColor — 프리셋/HEX 를 RPC 인자로 보낸다(기대 버전 포함)', async function (A, S) {
    var x = mk(S, { tastecard_v3_set_card_color: { ok: true, cardColor: 'Burgundy', version: 2, created: false } });
    var out = await x.a.profile.setCardColor('burgundy', { expectedVersion: 1 });
    A.eq(x.calls[0][0], 'tastecard_v3_set_card_color');
    A.deep(x.calls[0][1], { p_card_color: 'Burgundy', p_expected_version: 1 });
    A.eq(out.cardColor, 'Burgundy');
    A.eq(out.version, 2);
    var y = mk(S, { tastecard_v3_set_card_color: { ok: true, cardColor: '#1B2430' } });
    await y.a.profile.setCardColor('#1b2430', { expectedVersion: 4 });
    A.deep(y.calls[0][1], { p_card_color: '#1B2430', p_expected_version: 4 });
  });

  t('Stage 4B.3 (R-02): profile.setCardColor · gatherings.setMyCardColor — expectedVersion 은 필수(없으면 RPC 없이 version_required)', async function (A, S) {
    var x = mk(S, { tastecard_v3_set_card_color: { ok: true }, tastecard_v3_set_my_gathering_card_color: { ok: true } });
    var e1 = await A.rejects(x.a.profile.setCardColor('Sage'));
    A.eq(e1.name, 'Tc3Error');
    A.eq(e1.code, 'version_required');
    A.eq(e1.retryable, false);
    var e2 = await A.rejects(x.a.profile.setCardColor('Sage', {}));
    A.eq(e2.code, 'version_required');
    var e3 = await A.rejects(x.a.profile.setCardColor('Sage', { expectedVersion: null }));
    A.eq(e3.code, 'version_required');
    var e3b = await A.rejects(x.a.profile.setCardColor('Sage', { expectedVersion: '3' }));
    A.eq(e3b.code, 'version_required');
    var e4 = await A.rejects(x.a.profile.setCardColor('Sage', { expectedVersion: -1 }));
    A.eq(e4.code, 'invalid_input');
    var e5 = await A.rejects(x.a.gatherings.setMyCardColor('g1', 'Sage'));
    A.eq(e5.code, 'version_required');
    var e6 = await A.rejects(x.a.gatherings.setMyCardColor('g1', 'Sage', { expectedVersion: null }));
    A.eq(e6.code, 'version_required');
    var e7 = await A.rejects(x.a.gatherings.setMyCardColor('g1', 'Sage', { expectedVersion: -2 }));
    A.eq(e7.code, 'invalid_input');
    A.eq(x.calls.length, 0);
    // 0 은 숫자 기대 버전 — 클라이언트는 막지 않고 서버가 version_conflict 로 판단한다
    await x.a.profile.setCardColor('Sage', { expectedVersion: 0 });
    A.deep(x.calls[0][1], { p_card_color: 'Sage', p_expected_version: 0 });
  });

  t('Stage 4B.3 (P1-3): profile.setCardColor — 오래된 버전은 version_conflict + serverVersion·serverCard', async function (A, S) {
    var x = mk(S, { tastecard_v3_set_card_color: { ok: false, hint: 'version_conflict', serverVersion: 5, serverCard: { version: 5 } } });
    var e = await A.rejects(x.a.profile.setCardColor('Sage', { expectedVersion: 4 }));
    A.eq(e.name, 'Tc3Error');
    A.eq(e.code, 'version_conflict');
    A.eq(e.retryable, true);
    A.eq(e.details.serverVersion, 5);
    A.deep(e.details.serverCard, { version: 5 });
  });

  t('Stage 4B.3: profile.setCardColor — 잘못된 값은 RPC 없이 invalid_input', async function (A, S) {
    var x = mk(S, { tastecard_v3_set_card_color: { ok: true } });
    var bad = ['#12345', '#1234567', 'red', 'rgb(0,0,0)', '', '   ', null, undefined, 123, {}, [], 'javascript:alert(1)'];
    for (var i = 0; i < bad.length; i++) {
      var e = await A.rejects(x.a.profile.setCardColor(bad[i]));
      A.eq(e.name, 'Tc3Error');
      A.eq(e.code, 'invalid_input');
    }
    A.eq(x.calls.length, 0);
  });

  t('Stage 4B.3: profile.save — card.cardColor 도 같은 규칙으로 검증·정규화', async function (A, S) {
    var x = mk(S, { tastecard_v3_save_profile_card: { ok: true, version: 2, cardColor: '#1B2430', card: { cardColor: '#1B2430' } } });
    var out = await x.a.profile.save({ nameKo: '가상', cardColor: '#1b2430' }, { expectedVersion: 1 });
    A.eq(x.calls[0][1].p_card.cardColor, '#1B2430');
    A.eq(out.cardColor, '#1B2430');
    var y = mk(S, { tastecard_v3_save_profile_card: { ok: true, version: 2 } });
    var e = await A.rejects(y.a.profile.save({ nameKo: '가상', cardColor: '#12' }, { expectedVersion: 1 }));
    A.eq(e.code, 'invalid_input');
    A.eq(y.calls.length, 0);
    var e2 = await A.rejects(y.a.profile.save({ nameKo: '가상', cardColor: '' }, { expectedVersion: 1 }));
    A.eq(e2.code, 'invalid_input');
    A.eq(y.calls.length, 0);
    // undefined / null 은 "변경 없음" — RPC 로 그대로 전달
    await y.a.profile.save({ nameKo: '가상', cardColor: null }, { expectedVersion: 1 });
    A.eq(y.calls.length, 1);
    await y.a.profile.save({ nameKo: '가상', cardColor: undefined }, { expectedVersion: 1 });
    A.eq(y.calls.length, 2);
  });

  t('Stage 4B.3 (P1-2): profile.save ↔ profile.setCardColor 검증 규칙이 동일하다', async function (A, S) {
    var bads = ['#12345', '#1234567', 'red', 'rgb(0,0,0)', '', '   ', 'javascript:alert(1)'];
    for (var i = 0; i < bads.length; i++) {
      var x = mk(S, { tastecard_v3_save_profile_card: { ok: true, version: 2 }, tastecard_v3_set_card_color: { ok: true } });
      var e1 = await A.rejects(x.a.profile.save({ nameKo: '가상', cardColor: bads[i] }, { expectedVersion: 1 }));
      var e2 = await A.rejects(x.a.profile.setCardColor(bads[i]));
      A.eq(e1.code, 'invalid_input');
      A.eq(e2.code, 'invalid_input');
      A.eq(x.calls.length, 0);
    }
    var v = mk(S, { tastecard_v3_save_profile_card: { ok: true, version: 2 }, tastecard_v3_set_card_color: { ok: true } });
    await v.a.profile.save({ nameKo: '가상', cardColor: ' forest_green ' }, { expectedVersion: 1 });
    await v.a.profile.setCardColor(' forest_green ', { expectedVersion: 1 });
    A.eq(v.calls[0][1].p_card.cardColor, 'Forest Green');
    A.eq(v.calls[1][1].p_card_color, 'Forest Green');
  });

  t('Stage 4B.3: profile.get — 서버 명함 컬러를 cardColor 로 넘긴다(없으면 null)', async function (A, S) {
    var x = mk(S, { tastecard_v3_get_my_profile: { ok: true, exists: true, userId: 'u1', card: { nameKo: '가상', cardColor: '#264B3E' } } });
    var p = await x.a.profile.get();
    A.eq(p.cardColor, '#264B3E');
    var y = mk(S, { tastecard_v3_get_my_profile: { ok: true, exists: true, userId: 'u1', card: { nameKo: '가상', theme: 'ivory' } } });
    var q = await y.a.profile.get();
    A.eq(q.cardColor, null);
  });

  t('Stage 4B.3 (P0-01): gatherings.setMyCardColor — 내 모임 명함 색만 RPC 로 보낸다(대상 인자 없음)', async function (A, S) {
    var x = mk(S, { tastecard_v3_set_my_gathering_card_color: { ok: true, cardColor: 'Sage', version: 3 } });
    var out = await x.a.gatherings.setMyCardColor('g1', 'sage', { expectedVersion: 2 });
    A.eq(x.calls[0][0], 'tastecard_v3_set_my_gathering_card_color');
    A.deep(x.calls[0][1], { p_gathering: 'g1', p_card_color: 'Sage', p_expected_version: 2 });
    A.eq(out.cardColor, 'Sage');
    A.eq(out.version, 3);
    await x.a.gatherings.setMyCardColor('g1', '#1b2430', { expectedVersion: 7 });
    A.deep(x.calls[1][1], { p_gathering: 'g1', p_card_color: '#1B2430', p_expected_version: 7 });
    var e = await A.rejects(x.a.gatherings.setMyCardColor('g1', '#12345'));
    A.eq(e.code, 'invalid_input');
    A.eq(x.calls.length, 2);
    A.ok(typeof x.a.gatherings.setRoomCardColor === 'undefined');
  });

  t('Stage 4B.3 (P0-01 · P1-3): gatherings.setMyCardColor — 오래된 버전은 version_conflict + serverCardColor', async function (A, S) {
    var x = mk(S, { tastecard_v3_set_my_gathering_card_color: { ok: false, hint: 'version_conflict', serverVersion: 4, serverCardColor: 'Burgundy' } });
    var e = await A.rejects(x.a.gatherings.setMyCardColor('g1', 'Sage', { expectedVersion: 3 }));
    A.eq(e.code, 'version_conflict');
    A.eq(e.details.serverVersion, 4);
    A.eq(e.details.serverCardColor, 'Burgundy');
  });

  t('Stage 4B.3 (P0-01): gatherings.list — 호출자 기준 myCardColor·myCardColorVersion 을 그대로 넘긴다', async function (A, S) {
    var x = mk(S, { tastecard_v3_list_gatherings: { items: [{ id: 'g1', slug: 'room-1', title: '가상 모임', memberCount: 2, myCardColor: 'Burgundy', myCardColorVersion: 2 }], nextCursor: null, total: 1 } });
    var r = await x.a.gatherings.list({ limit: 20 });
    A.eq(r.items[0].myCardColor, 'Burgundy');
    A.eq(r.items[0].myCardColorVersion, 2);
    A.ok(!('roomCardColor' in r.items[0]));
    var y = mk(S, { tastecard_v3_list_gatherings: { items: [{ id: 'g2', slug: 'room-2', title: '가상 모임', memberCount: 1 }], nextCursor: null, total: 1 } });
    var r2 = await y.a.gatherings.list({});
    A.eq(r2.items[0].myCardColor, null);
    A.eq(r2.items[0].myCardColorVersion, null);
  });

  t('Stage 4B.3 (P0-01): gatherings.myCard — cardColor·version(card_color_version) 을 정규화해 넘긴다', async function (A, S) {
    var x = mk(S, { tastecard_v3_get_my_gathering_card: { ok: true, exists: true, gatheringId: 'g1', card: { nameKo: '가상', cardColor: 'Navy' } } });
    var out = await x.a.gatherings.myCard('g1');
    A.eq(out.cardColor, 'Navy');
    A.eq(out.version, null);
    var y = mk(S, { tastecard_v3_get_my_gathering_card: { ok: true, exists: true, gatheringId: 'g1', cardColor: '#112233', version: 4, card: { nameKo: '가상' } } });
    var out2 = await y.a.gatherings.myCard('g1');
    A.eq(out2.cardColor, '#112233');
    A.eq(out2.version, 4);
    A.eq(out2.card.cardColor, '#112233');
  });

  t('Stage 4B.3 (P1-1): adapter 는 최소 공개 프로필 응답에 cardColor 를 끼워 넣지 않는다', async function (A, S) {
    var x = mk(S, { tastecard_v3_get_shared_profile: { view: 'minimal', userId: 'u2', handle: 'h', displayName: { ko: '김', en: 'Kim' }, relationship: 'none' } });
    var p = await x.a.people.get('u2');
    A.eq('cardColor' in p, false);
    A.eq(JSON.stringify(p).indexOf('cardColor'), -1);
  });

  return { cases: CASES, makeRpc: makeRpc };
});
