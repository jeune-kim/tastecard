/* ============================================================
   TasteCard v3 — 실제 어댑터 (store-v3.js)
   ------------------------------------------------------------
   짚희가 만든 UI·mock(memory-adapter)과 **같은 메서드 이름·DTO**를 쓰는 실제 구현입니다.
   이 파일은 픽희 소유(v3/README.md 1장)이며, UI 는 이 파일을 직접 import 하지 않고
   `TasteCardV3.StoreV3.create({...})` 결과를 `adapter` 로 주입받습니다.

   쓰는 법(앱 부트에서):
     const adapter = TasteCardV3.StoreV3.create({
       rpc: Store.rpcRaw,                       // storage.js 가 노출하는 RPC 통로
       session: () => ({ userId, isPermanent, handle }),
       auth: Store.auth                          // 선택: 이메일 OTP 연결 (storage.js)
     });

   원칙
   · 서버(SECURITY DEFINER RPC)가 권한의 단일 출처입니다. 이 파일은 **표현만** 바꿉니다.
   · 오류는 Tc3Error(code)로 정규화하고, 화면 문구는 UI 가 code 로 고릅니다.
   · 민감정보는 RPC 가 잘라서 준 것만 흘려보냅니다(어댑터가 임의로 합치지 않음).
   · 캐시하지 않습니다(계정 전환·철회 시 즉시 사라져야 함).
   ============================================================ */
(function (global, factory) {
  var api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else {
    global.TasteCardV3 = global.TasteCardV3 || {};
    global.TasteCardV3.StoreV3 = api;
  }
})(typeof window !== 'undefined' ? window : globalThis, function () {
  'use strict';

  var VERSION = '0.1.0';

  /* Phase 0 §7.6 오류 코드 — UI 가 이 코드로 문구를 고릅니다. */
  var KNOWN_CODES = {
    auth_required: { retryable: false },
    identity_required: { retryable: false },
    permission_denied: { retryable: false },
    not_followed: { retryable: false },
    already_following: { retryable: false },
    request_exists: { retryable: false },
    self_follow: { retryable: false },
    blocked: { retryable: false },
    not_found: { retryable: false },
    version_conflict: { retryable: true },
    invalid_input: { retryable: false },
    rate_limited: { retryable: true, retryAfterMs: 60000 },
    network: { retryable: true },
    server_error: { retryable: true },
    // 프로필·핸들·동의 등 세부 코드(서버 hint 그대로)
    handle_taken: { retryable: false },
    handle_reserved: { retryable: false },
    invalid_handle: { retryable: false },
    profile_required: { retryable: false },
    adult_required: { retryable: false },
    name_required: { retryable: false },
    confirm_required: { retryable: false },
    allergy_status_invalid: { retryable: false },
    allergy_consent_invalid: { retryable: false },
    invalid_source_gathering: { retryable: false },
    query_too_short: { retryable: false },
    cursor_too_far: { retryable: false },
    payload_too_large: { retryable: false },
    recovery_failed: { retryable: false },
    recovery_disabled: { retryable: false },
    not_implemented: { retryable: false }
  };

  function tc3Error(code, message, extra) {
    var meta = KNOWN_CODES[code] || KNOWN_CODES.server_error;
    var err = new Error(message || code);
    err.name = 'Tc3Error';
    err.code = KNOWN_CODES[code] ? code : 'server_error';
    err.retryable = meta.retryable === true;
    if (meta.retryAfterMs) err.retryAfterMs = meta.retryAfterMs;
    if (extra) {
      if (extra.details) err.details = extra.details;
      if (extra.raw) err.raw = extra.raw;
    }
    return err;
  }

  /** PostgREST/Supabase 오류·서버 예외를 Tc3Error 로 정규화합니다. */
  function normalizeError(err) {
    if (!err) return tc3Error('server_error', '요청을 처리하지 못했습니다.');
    if (err.name === 'Tc3Error') return err;
    // storage.js mapError 가 만든 객체는 .code/.raw 를 갖습니다.
    var hint = String(err.hint || '');
    if (KNOWN_CODES[hint]) {
      return tc3Error(hint, err.message, { raw: err.raw || err.message });
    }
    var code = String(err.code || '');
    if (code === '42501') return tc3Error('permission_denied', err.message, { raw: err.message });
    if (code === '28000') return tc3Error('auth_required', err.message, { raw: err.message });
    if (code === '23505') return tc3Error('invalid_input', err.message, { raw: err.message });
    if (code === '22023' || code === '22P02') return tc3Error('invalid_input', err.message, { raw: err.message });
    if (code === 'P0001') return tc3Error('server_error', err.message, { raw: err.message });
    var msg = String(err.message || err);
    if (/Failed to fetch|NetworkError|timeout/i.test(msg)) {
      return tc3Error('network', '네트워크 오류입니다. 연결을 확인한 뒤 다시 시도해 주세요.', { raw: msg });
    }
    if (/identity_required/.test(msg)) return tc3Error('identity_required', msg, { raw: msg });
    if (/rate/i.test(msg) && /limit|잦/i.test(msg)) return tc3Error('rate_limited', msg, { raw: msg });
    return tc3Error('server_error', msg, { raw: msg });
  }

  function bool(x) { return x === true; }

  function emptyProfile(userId) {
    return {
      exists: false,
      userId: userId || null,
      handle: null,
      version: 0,
      card: {
        nameKo: '', nameEn: '', likes: [], avoids: [], notes: [], into: [],
        regions: [], drinkPrefs: [], noAlcohol: false, role: '', theme: 'ivory'
      },
      sensitive: { contact: '', allergies: [], allergyStatus: 'unknown', allergyCollectConsent: false }
    };
  }

  function create(options) {
    var opts = options || {};
    if (typeof opts.rpc !== 'function') {
      throw tc3Error('server_error', 'rpc 통로가 필요합니다.');
    }
    var rpcFn = opts.rpc;
    var sessionFn = typeof opts.session === 'function' ? opts.session : function () {
      return { userId: null, isPermanent: false, handle: null };
    };
    var authImpl = opts.auth || null;

    function call(name, args) {
      return Promise.resolve()
        .then(function () { return rpcFn(name, args || {}); })
        .catch(function (err) { throw normalizeError(err); })
        .then(function (data) {
          if (data && data.__tc3error) throw data.__tc3error;
          return data;
        });
    }

    /** 서버가 ok:false 로 돌려주는 "정상 반환 실패"(버전 충돌·복구 실패 등)를 오류로 바꿉니다. */
    function unwrap(data, name) {
      if (data && data.ok === false && data.hint) {
        var extra = { details: data, raw: name + ':' + data.hint };
        if (data.hint === 'version_conflict') extra.details = { serverCard: data.serverCard, serverVersion: data.serverVersion };
        throw tc3Error(data.hint, data.hint, extra);
      }
      return data;
    }

    function session() {
      var s = sessionFn() || {};
      return {
        userId: s.userId || null,
        isPermanent: s.isPermanent === true,
        handle: s.handle || null
      };
    }

    function requirePermanent() {
      if (!session().isPermanent) throw tc3Error('identity_required', '계정 연결이 필요합니다.');
    }

    function page(data) {
      var out = data || {};
      return {
        items: out.items || [],
        nextCursor: out.nextCursor == null ? null : out.nextCursor,
        total: typeof out.total === 'number' ? out.total : (out.items || []).length
      };
    }

    /* ---------- 인증 연결(이메일 6자리 OTP) — storage.js 위임 ---------- */
    var auth = {
      startLink: function (input) {
        if (!authImpl || typeof authImpl.startEmailLink !== 'function') {
          return Promise.reject(tc3Error('server_error', '인증 모듈이 연결되지 않았습니다.'));
        }
        var method = (input && input.method) || 'email_otp';
        if (method !== 'email_otp') {
          return Promise.reject(tc3Error('invalid_input', '이 단계에서는 이메일 인증만 지원합니다.'));
        }
        return Promise.resolve(authImpl.startEmailLink(input.email)).catch(function (e) { throw normalizeError(e); });
      },
      verify: function (input) {
        if (!authImpl || typeof authImpl.verifyEmailCode !== 'function') {
          return Promise.reject(tc3Error('server_error', '인증 모듈이 연결되지 않았습니다.'));
        }
        return Promise.resolve(authImpl.verifyEmailCode(input && input.code))
          .catch(function (e) { throw normalizeError(e); })
          .then(function (out) {
            // 연결 직후에는 JWT 클레임이 늦게 갱신되므로 refreshSession 을 한 번 더 요청합니다.
            if (authImpl.refresh) {
              return Promise.resolve(authImpl.refresh()).then(function () { return out || { isPermanent: true }; });
            }
            return out || { isPermanent: true };
          });
      },
      refresh: function () {
        if (!authImpl || typeof authImpl.refresh !== 'function') {
          return Promise.resolve(session());
        }
        return Promise.resolve(authImpl.refresh()).catch(function (e) { throw normalizeError(e); });
      }
    };

    /* ---------- 내 프로필 ---------- */
    var profile = {
      get: function () {
        return call('tastecard_v3_get_my_profile').then(function (d) {
          var out = d || {};
          var base = emptyProfile(out.userId);
          if (out.exists === false) return base;
          return {
            exists: true,
            userId: out.userId,
            handle: out.handle || null,
            version: out.version || 1,
            updatedAt: out.updatedAt || null,
            searchable: out.searchable === true,
            adultConfirmed: out.adultConfirmed === true,
            card: out.card || base.card,
            sensitive: out.sensitive || base.sensitive,
            recovery: out.recovery || null
          };
        });
      },
      save: function (card, opt) {
        var o = opt || {};
        return call('tastecard_v3_save_profile_card', {
          p_card: card || {},
          p_expected_version: typeof o.expectedVersion === 'number' ? o.expectedVersion : 0,
          p_adult_confirmed: bool(o.adultConfirmed),
          p_handle: o.handle || null
        }).then(function (d) { return unwrap(d, 'save_profile_card'); });
      },
      importLocal: function (card, opt) {
        var o = opt || {};
        return call('tastecard_v3_import_local_card', {
          p_card: card || {},
          p_adult_confirmed: bool(o.adultConfirmed),
          p_handle: o.handle || null
        }).then(function (d) { return unwrap(d, 'import_local_card'); });
      },
      setSensitive: function (input) {
        var i = input || {};
        return call('tastecard_v3_set_profile_sensitive', {
          p_contact: i.contact || '',
          p_allergies: Array.isArray(i.allergies) ? i.allergies : [],
          p_allergy_status: i.allergyStatus || 'unknown',
          p_allergy_collect_consent: bool(i.allergyCollectConsent)
        }).then(function (d) { return unwrap(d, 'set_profile_sensitive'); });
      },
      setHandle: function (handle) {
        return call('tastecard_v3_set_handle', { p_handle: handle }).then(function (d) { return unwrap(d, 'set_handle'); });
      },
      handleAvailable: function (handle) {
        return call('tastecard_v3_handle_available', { p_handle: handle }).then(function (d) { return d || {}; });
      },
      suggestHandle: function (seed) {
        return call('tastecard_v3_suggest_handle', { p_seed: seed || '' }).then(function (d) {
          return { suggestions: (d && d.suggestions) || [] };
        });
      },
      deleteAll: function (confirm) {
        if (confirm !== true) return Promise.reject(tc3Error('confirm_required', '삭제 확인이 필요합니다.'));
        return call('tastecard_v3_delete_my_profile', { p_confirm: true }).then(function (d) { return unwrap(d, 'delete_my_profile'); });
      }
    };

    /* ---------- 상대 프로필 ---------- */
    var people = {
      get: function (userId) {
        // 동기 예외 대신 Promise 거절로 통일합니다(UI 의 catch 가 한 곳에서 처리).
        try { requirePermanent(); } catch (e) { return Promise.reject(e); }
        return call('tastecard_v3_get_shared_profile', { p_user: userId }).then(function (d) { return d || {}; });
      }
    };

    /* ---------- 팔로우 요청 ---------- */
    var requests = {
      send: function (input) {
        var i = input || {};
        return call('tastecard_v3_send_follow_request', {
          p_target: i.targetUserId,
          p_intro: i.intro || {},
          p_source_gathering: i.sourceGatheringId || null,
          p_disclosure_contact: bool(i.requestDisclosure && i.requestDisclosure.contact),
          p_disclosure_allergy: bool(i.requestDisclosure && i.requestDisclosure.allergy)
        }).then(function (d) { return unwrap(d, 'send_follow_request'); });
      },
      list: function (q) {
        var o = q || {};
        return call('tastecard_v3_list_follow_requests', {
          p_direction: o.direction === 'out' ? 'out' : 'in',
          p_cursor: o.cursor || 0,
          p_limit: o.limit || 20
        }).then(function (d) {
          var out = page(d);
          out.direction = (d && d.direction) || o.direction;
          return out;
        });
      },
      cancel: function (requestId) {
        return call('tastecard_v3_cancel_follow_request', { p_request: requestId }).then(function (d) { return unwrap(d, 'cancel'); });
      },
      respond: function (requestId, decision, o) {
        var opt = o || {};
        var perms = opt.permissions || {};
        if (decision === 'accept') {
          return call('tastecard_v3_approve_follow_request', {
            p_request: requestId,
            p_contact: bool(perms.contact),
            p_allergy: bool(perms.allergy)
          }).then(function (d) { return unwrap(d, 'approve'); });
        }
        if (decision === 'reject') {
          return call('tastecard_v3_reject_follow_request', { p_request: requestId })
            .then(function (d) { return unwrap(d, 'reject'); });
        }
        return Promise.reject(tc3Error('invalid_input', 'decision 은 accept 또는 reject 입니다.'));
      },
      setDisclosure: function (requestId, p) {
        var perms = p || {};
        return call('tastecard_v3_set_request_disclosure', {
          p_request: requestId,
          p_contact: bool(perms.contact),
          p_allergy: bool(perms.allergy)
        }).then(function (d) { return unwrap(d, 'set_disclosure'); });
      }
    };

    /* ---------- 관계 ---------- */
    var following = {
      list: function (q) {
        var o = q || {};
        return call('tastecard_v3_list_following', {
          p_query: o.query || null,
          p_group_ids: Array.isArray(o.groupIds) ? o.groupIds : null,
          p_sort: o.sort || 'name',
          p_cursor: o.cursor || 0,
          p_limit: o.limit || 20
        }).then(function (d) { return page(d); });
      },
      remove: function (userId) {
        return call('tastecard_v3_unfollow', { p_target: userId }).then(function (d) { return unwrap(d, 'unfollow'); });
      }
    };

    var followers = {
      list: function (q) {
        var o = q || {};
        return call('tastecard_v3_list_followers', {
          p_cursor: o.cursor || 0,
          p_limit: o.limit || 20
        }).then(function (d) { return page(d); });
      },
      remove: function (userId) {
        return call('tastecard_v3_remove_follower', { p_follower: userId }).then(function (d) { return unwrap(d, 'remove_follower'); });
      }
    };

    var permissions = {
      get: function (userId) {
        return call('tastecard_v3_get_follow_permission', { p_follower: userId }).then(function (d) { return d || {}; });
      },
      set: function (userId, p) {
        var perms = p || {};
        return call('tastecard_v3_set_follow_permission', {
          p_follower: userId,
          p_contact: bool(perms.contact),
          p_allergy: bool(perms.allergy)
        }).then(function (d) { return unwrap(d, 'set_permission'); });
      }
    };

    var blocks = {
      add: function (userId) {
        return call('tastecard_v3_block_user', { p_target: userId }).then(function (d) { return unwrap(d, 'block'); });
      },
      remove: function (userId) {
        return call('tastecard_v3_unblock_user', { p_target: userId }).then(function (d) { return unwrap(d, 'unblock'); });
      }
    };

    var search = {
      profiles: function (q) {
        var o = q || {};
        return call('tastecard_v3_search_profiles', {
          p_query: o.query || '',
          p_mode: o.mode || 'handle',
          p_cursor: o.cursor || 0,
          p_limit: o.limit || 20
        }).then(function (d) {
          var out = page(d);
          out.mode = (d && d.mode) || o.mode || 'handle';
          out.truncated = !!(d && d.truncated);
          out.minQueryLength = (d && d.minQueryLength) || 2;
          return out;
        });
      }
    };

    return {
      // 세션·인증
      session: session,
      auth: auth,

      // 내 프로필·명함
      profile: profile,

      // 상대
      people: people,
      requests: requests,
      following: following,
      followers: followers,
      permissions: permissions,
      blocks: blocks,
      search: search,

      // 모임 카드(내 사본) 읽기 — "모임 카드 → 내 명함" 제안용
      gatherings: {
        myCard: function (gatheringId) {
          return call('tastecard_v3_get_my_gathering_card', { p_gathering: gatheringId }).then(function (d) { return d || {}; });
        },
        list: function () {
          return Promise.reject(tc3Error('not_implemented', '모임 목록 API 는 다음 단계입니다.'));
        }
      },

      // 실시간 구독은 Phase 3 (민감정보 payload 금지 방침)
      subscribe: function () { return function () {}; },

      account: function () {
        return call('tastecard_v3_account_state').then(function (d) { return d || {}; });
      },

      VERSION: VERSION,
      errorCodes: Object.keys(KNOWN_CODES)
    };
  }

  return { create: create, normalizeError: normalizeError, tc3Error: tc3Error, VERSION: VERSION };
});
