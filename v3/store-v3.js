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
    version_required: { retryable: false },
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
    not_implemented: { retryable: false },
    // Stage 3 — 정책 동의·Archive·그룹
    policy_version_mismatch: { retryable: false },
    policy_version_required: { retryable: false },
    reconsent_required: { retryable: false },
    group_exists: { retryable: false },
    group_limit: { retryable: false },
    not_member: { retryable: false },
    // Stage 4A — 거절 뒤 재요청 대기·차단 상대 전용 개인 기록
    retry_later: { retryable: true },
    not_blocked: { retryable: false },
    // Stage 5.3 — v2.4 모임(v3 앱 모임방 연동) 도메인 코드
    gathering_closed: { retryable: false },
    gathering_expired: { retryable: false },
    gathering_full: { retryable: false },
    invalid_token: { retryable: false },
    invalid_link: { retryable: false },
    not_host: { retryable: false },
    member_banned: { retryable: false },
    consent_required: { retryable: false },
    host_cannot_leave: { retryable: false },
    cannot_kick_host: { retryable: false },
    target_not_member: { retryable: false },
    join_attempt_required: { retryable: false },
    invalid_attempt: { retryable: false },
    card_not_found: { retryable: false },
    session_expired: { retryable: false },
    adult_required: { retryable: false },
    // 이메일 OTP 인증(storage.js auth — GoTrue 오류 코드)
    otp_expired: { retryable: false },
    email_address_invalid: { retryable: false },
    over_email_send_rate_limit: { retryable: true, retryAfterMs: 60000 },
    over_request_rate_limit: { retryable: true, retryAfterMs: 60000 },
    email_change_not_allowed: { retryable: false }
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

  /* ---------- Stage 4B.3 — 명함 컬러 검증(어댑터 경계) ----------
     · 프리셋 9종 이름 또는 대문자 #RRGGBB 만 허용합니다.
     · 서버 마이그레이션 초안(Stage 4B.3)의 CHECK 와 같은 규칙: ^#[0-9A-Fa-f]{6}$ 또는 프리셋.
     · 앱 테마(appTheme)는 여기서 다루지 않습니다 — 내 화면 전용(localStorage)이며 서버로 보내지 않습니다. */
  var CARD_COLOR_PRESETS = ['Ivory', 'Obsidian', 'Burgundy', 'Sage', 'Navy', 'Rose', 'Sand', 'Lavender', 'Forest Green'];
  var CARD_COLOR_HEX_RE = /^#[0-9A-Fa-f]{6}$/;

  function normalizeCardColor(value) {
    if (typeof value !== 'string') return null;
    var v = value.trim();
    if (CARD_COLOR_HEX_RE.test(v)) return v.toUpperCase();
    var k = v.toLowerCase().replace(/[\s_-]+/g, '');
    for (var i = 0; i < CARD_COLOR_PRESETS.length; i++) {
      if (CARD_COLOR_PRESETS[i].toLowerCase().replace(/[\s_-]+/g, '') === k) return CARD_COLOR_PRESETS[i];
    }
    return null;
  }

  function invalidCardColor() {
    return tc3Error('invalid_input', '명함 컬러는 프리셋 9종 또는 6자리 HEX(#RRGGBB)만 허용합니다.');
  }

  /** [R-02] 기대 버전(expectedVersion)은 필수 — 없으면 RPC 를 호출하지 않고 거절합니다. */
  function versionRequired() {
    return tc3Error('version_required', '기대 버전(expectedVersion)이 필요합니다.');
  }
  function invalidExpectedVersion() {
    return tc3Error('invalid_input', '기대 버전이 올바르지 않습니다.');
  }

  function emptyProfile(userId) {
    return {
      exists: false,
      userId: userId || null,
      handle: null,
      version: 0,
      // 2026-12-18 확정: 이름 검색은 기본 허용(opt-out). 명함이 없으면 아직 끄지 않은 상태다.
      searchable: true,
      searchableExplicit: false,
      searchPolicy: null,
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
    var realtimeImpl = opts.realtime || null;
    /* 서버 정책 문구 버전 — `policy.get` 으로 받아 두고, 동의 RPC 에 그대로 실어 보냅니다.
       (클라이언트가 임의로 만들지 않음: 화면에 보여 준 값을 그대로 돌려주는 용도) */
    var policyCache = opts.policyVersion ? { consentVersion: opts.policyVersion } : null;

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
        if (data.hint === 'version_conflict') extra.details = {
          serverCard: data.serverCard, serverVersion: data.serverVersion, serverCardColor: data.serverCardColor
        };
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
            searchableExplicit: out.searchableExplicit === true,
            searchPolicy: out.searchPolicy || null,
            adultConfirmed: out.adultConfirmed === true,
            card: out.card || base.card,
            // Stage 4B.3 — 서버가 주는 명함 컬러(없으면 null → UI 가 레거시 theme → Ivory 로 해석)
            cardColor: out.cardColor || (out.card && out.card.cardColor) || null,
            sensitive: out.sensitive || base.sensitive,
            recovery: out.recovery || null,
            // 서버 권위 정책 버전 — 화면 안내·재동의 판단은 이 값으로만 합니다.
            policy: out.policy || null
          };
        });
      },
      save: function (card, opt) {
        var o = opt || {};
        var c = card || {};
        // Stage 4B.3 (P1-2) — card.cardColor 가 있으면(빈 문자열 포함) 어댑터에서도 6자리 HEX/프리셋만 통과.
        //   · undefined / null → "변경 없음"(SQL 과 같은 규칙)
        //   · '' · 숫자 · 잘못된 문자열 → invalid_input (setCardColor 와 같은 검증)
        if (c.cardColor !== undefined && c.cardColor !== null) {
          var norm = normalizeCardColor(c.cardColor);
          if (!norm) return Promise.reject(invalidCardColor());
          c = Object.assign({}, c, { cardColor: norm });
        }
        return call('tastecard_v3_save_profile_card', {
          p_card: c,
          p_expected_version: typeof o.expectedVersion === 'number' ? o.expectedVersion : 0,
          p_adult_confirmed: bool(o.adultConfirmed),
          p_handle: o.handle || null
        }).then(function (d) {
          var out = unwrap(d, 'save_profile_card');
          if (out && out.ok !== false) {
            var cc = out.cardColor != null ? out.cardColor : (out.card && out.card.cardColor);
            if (cc != null) out.cardColor = cc;
          }
          return out;
        });
      },
      /** Stage 4B.3 — 개인 명함 컬러. 서버 RPC 는 마이그레이션 초안의 tastecard_v3_set_card_color.
       *  · opt.expectedVersion 은 **필수**(R-02) — 숫자(0 이상)가 아니면 RPC 를 호출하지 않고
       *    version_required / invalid_input 으로 거절합니다. 서버 RPC 도 NULL/생략/음수를 거절합니다.
       *  · 검증 규칙은 profile.save 의 cardColor 와 같습니다(normalizeCardColor · invalid_input). */
      setCardColor: function (color, opt) {
        var o = opt || {};
        var norm = normalizeCardColor(color);
        if (!norm) return Promise.reject(invalidCardColor());
        if (typeof o.expectedVersion !== 'number' || !isFinite(o.expectedVersion)) return Promise.reject(versionRequired());
        if (o.expectedVersion < 0) return Promise.reject(invalidExpectedVersion());
        return call('tastecard_v3_set_card_color', {
          p_card_color: norm,
          p_expected_version: o.expectedVersion
        }).then(function (d) { return unwrap(d, 'set_card_color'); });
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
          p_allergy_collect_consent: bool(i.allergyCollectConsent),
          p_policy_version: i.policyVersion || (policyCache && policyCache.consentVersion) || null
        }).then(function (d) { return unwrap(d, 'set_profile_sensitive'); });
      },
      /** 이름 검색 노출 — 2026-12-18 확정: 기본 허용(opt-out). 본인이 끌 때 enabled=false. */
      setSearchable: function (enabled, policyVersion) {
        return call('tastecard_v3_set_searchable', {
          p_enabled: enabled === true,
          p_policy_version: policyVersion || (policyCache && policyCache.consentVersion) || null
        }).then(function (d) { return unwrap(d, 'set_searchable'); });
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
          p_limit: o.limit || 20,
          p_status: o.status || null
        }).then(function (d) {
          var out = page(d);
          out.direction = (d && d.direction) || o.direction;
          out.status = (d && d.status) || o.status || null;
          // 상태별 건수(pending/accepted/rejected/cancelled/expired) — 서버가 주면 그대로 전달
          out.counts = (d && d.counts && typeof d.counts === 'object') ? d.counts : {};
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
      },
      /** 계약의 별칭 — blocks.remove 와 같은 동작(차단 해제). */
      unblock: function (userId) {
        return call('tastecard_v3_unblock_user', { p_target: userId }).then(function (d) { return unwrap(d, 'unblock'); });
      },
      list: function (q) {
        var o = q || {};
        return call('tastecard_v3_list_blocks', {
          p_cursor: o.cursor || 0,
          p_limit: o.limit || 20
        }).then(function (d) { return page(d); });
      }
    };

    /* ---------- 개인 메모 · 그룹 ---------- */
    var notes = {
      get: function (userId) {
        return call('tastecard_v3_get_note', { p_user: userId }).then(function (d) {
          var o = d || {};
          return { userId: o.userId || userId, note: o.note == null ? null : o.note, updatedAt: o.updatedAt || null };
        });
      },
      save: function (userId, note) {
        return call('tastecard_v3_save_note', { p_user: userId, p_note: note == null ? '' : note })
          .then(function (d) {
            var o = d || {};
            return { userId: o.userId || userId, note: o.note == null ? null : o.note, updatedAt: o.updatedAt || null };
          });
      },
      remove: function (userId) {
        return call('tastecard_v3_remove_note', { p_user: userId }).then(function (d) { return unwrap(d, 'remove_note'); });
      }
    };

    var groups = {
      list: function () {
        return call('tastecard_v3_list_groups').then(function (d) { return (d && d.items) || []; });
      },
      create: function (name) {
        return call('tastecard_v3_create_group', { p_name: name })
          .then(function (d) { return unwrap(d, 'create_group').group; });
      },
      rename: function (id, name) {
        return call('tastecard_v3_rename_group', { p_group: id, p_name: name })
          .then(function (d) { return unwrap(d, 'rename_group').group; });
      },
      remove: function (id) {
        return call('tastecard_v3_remove_group', { p_group: id }).then(function (d) { return unwrap(d, 'remove_group'); });
      },
      setMembers: function (id, userIds) {
        return call('tastecard_v3_set_group_members', {
          p_group: id,
          p_user_ids: Array.isArray(userIds) ? userIds : []
        }).then(function (d) { return unwrap(d, 'set_group_members').group; });
      },
      /** 한 사람의 그룹 소속만 교체(여러 그룹 동시 편집의 lost update 방지). */
      setForPerson: function (userId, groupIds) {
        return call('tastecard_v3_set_groups_for_person', {
          p_user: userId,
          p_group_ids: Array.isArray(groupIds) ? groupIds : []
        }).then(function (d) {
          var o = unwrap(d, 'set_groups_for_person');
          return { userId: o.userId || userId, groups: o.groups || [] };
        });
      }
    };

    /* ---------- 비공개 개인 기록(차단·관계 종료 후 상대에 대해 내가 쓴 메모·그룹) — Stage 4A/4A.1 ---------- */
    var privateRecords = {
      /** Stage 4A UI(IntegrationSettings records)는 배열을 기대합니다.
       *  항목: { userId, note(text|null), updatedAt(ISO|null), groups:[{id,name}] } */
      list: function () {
        return call('tastecard_v3_list_private_records').then(function (d) {
          return (d && d.items) || [];
        });
      },
      /** 그 상대에 대한 내 메모 + 내 그룹 소속 전부를 삭제합니다(내 것만). */
      remove: function (userId) {
        return call('tastecard_v3_remove_private_record', { p_user: userId })
          .then(function (d) { return unwrap(d, 'remove_private_record'); });
      },
      /** 내 그룹 하나에서만 그 사람을 뺍니다(그룹 해제). */
      removeFromGroup: function (userId, groupId) {
        return call('tastecard_v3_remove_private_group', { p_user: userId, p_group: groupId })
          .then(function (d) { return unwrap(d, 'remove_private_group'); });
      }
    };

    /* ---------- Archive (보존 동의 · 목록 · 상세 · 삭제) ---------- */
    var archive = {
      consent: function () {
        return call('tastecard_v3_archive_consent_state').then(function (d) { return d || {}; });
      },
      setConsent: function (allow, policyVersion) {
        return call('tastecard_v3_set_archive_consent', {
          p_allow: allow === true,
          p_policy_version: policyVersion || null
        }).then(function (d) { return unwrap(d, 'set_archive_consent'); });
      },
      list: function (q) {
        var o = q || {};
        return call('tastecard_v3_list_archive', {
          p_query: o.query || null,
          p_group_ids: Array.isArray(o.groupIds) ? o.groupIds : null,
          p_sort: o.sort || 'recent',
          p_cursor: o.cursor || 0,
          p_limit: o.limit || 20
        }).then(function (d) { return page(d); });
      },
      get: function (userId) {
        return call('tastecard_v3_get_archive', { p_subject: userId }).then(function (d) { return d || {}; });
      },
      remove: function (userId, confirm) {
        if (confirm !== true) return Promise.reject(tc3Error('confirm_required', '삭제 확인이 필요합니다.'));
        return call('tastecard_v3_delete_archive', { p_subject: userId, p_confirm: true })
          .then(function (d) { return unwrap(d, 'delete_archive'); });
      }
    };

    /* ---------- 메모 + 그룹 원자 저장(선택) ---------- */
    function saveNoteWithGroups(userId, note, groupIds) {
      return call('tastecard_v3_save_note_and_groups', {
        p_user: userId,
        p_note: note == null ? null : note,
        p_group_ids: Array.isArray(groupIds) ? groupIds : null
      }).then(function (d) { return unwrap(d, 'save_note_and_groups'); });
    }

    var search = {
      profiles: function (q) {
        var o = q || {};
        // Stage 4A UI·mock 과 같은 기본값: 이름+핸들 함께 검색(both). 앞의 '@' 는 떼고 보냅니다.
        var query = String(o.query == null ? '' : o.query).trim().replace(/^@/, '');
        return call('tastecard_v3_search_profiles', {
          p_query: query,
          p_mode: o.mode || 'both',
          p_cursor: o.cursor || 0,
          p_limit: o.limit || 20
        }).then(function (d) {
          var out = page(d);
          out.mode = (d && d.mode) || o.mode || 'both';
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

      // 개인 메모 · 그룹 (Phase 3)
      notes: notes,
      groups: groups,
      saveNoteWithGroups: saveNoteWithGroups,
      // 비공개 개인 기록(차단 상대 — Stage 4A)
      privateRecords: privateRecords,

      // Archive — 팔로우가 끝난 사람의 마지막 기본 명함(보존 동의가 있을 때만)
      archive: archive,

      // 모임 카드(내 사본) 읽기 — "모임 카드 → 내 명함" 제안용 · 참석자별 모임 명함 컬러(개정)
      gatherings: {
        myCard: function (gatheringId) {
          return call('tastecard_v3_get_my_gathering_card', { p_gathering: gatheringId }).then(function (d) {
            var o = d || {};
            if (o.exists !== false) {
              var cc = o.cardColor != null ? o.cardColor : (o.card && o.card.cardColor);
              o.cardColor = cc != null ? cc : null;
              o.version = typeof o.version === 'number' ? o.version : (typeof o.cardColorVersion === 'number' ? o.cardColorVersion : null);
              if (o.card && o.card.cardColor == null && o.cardColor != null) {
                o.card = Object.assign({}, o.card, { cardColor: o.cardColor });
              }
            }
            return o;
          });
        },
        list: function (q) {
          var o = q || {};
          return call('tastecard_v3_list_gatherings', {
            p_cursor: o.cursor || 0,
            p_limit: o.limit || 20
          }).then(function (d) {
            var out = page(d);
            out.items = (out.items || []).map(function (it) {
              return Object.assign({}, it, {
                myCardColor: it.myCardColor !== undefined ? it.myCardColor : null,
                myCardColorVersion: typeof it.myCardColorVersion === 'number' ? it.myCardColorVersion : null
              });
            });
            return out;
          });
        },
        /** Stage 4B.3 (개정, P0-01) — 내 모임 명함 컬러(이 모임의 '내 카드'만).
         *  · 호스트·참석자 모두 자기 것만 바꿉니다. 다른 참석자의 색을 바꾸는 인자는 없습니다.
         *  · RPC tastecard_v3_set_my_gathering_card_color(p_gathering, p_card_color, p_expected_version).
         *  · opt.expectedVersion 은 **필수**(R-02) — 숫자(0 이상)가 아니면 RPC 를 호출하지 않고
         *    version_required / invalid_input 으로 거절합니다.
         *  · 익명 게스트도 자기 카드면 호출할 수 있습니다(서버는 authenticated + require_uid). */
        setMyCardColor: function (gatheringId, color, opt) {
          var o = opt || {};
          var norm = normalizeCardColor(color);
          if (!norm) return Promise.reject(invalidCardColor());
          if (typeof o.expectedVersion !== 'number' || !isFinite(o.expectedVersion)) return Promise.reject(versionRequired());
          if (o.expectedVersion < 0) return Promise.reject(invalidExpectedVersion());
          return call('tastecard_v3_set_my_gathering_card_color', {
            p_gathering: gatheringId,
            p_card_color: norm,
            p_expected_version: o.expectedVersion
          }).then(function (d) { return unwrap(d, 'set_my_gathering_card_color'); });
        }
      },

      /**
       * 서버 이벤트 구독 — 민감정보는 payload 에 싣지 않습니다(테이블·작업·id 만).
       *   최종 인터페이스: subscribe(handler) — handler 는 함수 하나를 받습니다.
       *   (Stage 4A mock 처럼 subscribe({ onChange }) 객체 형태로 부르는 호출도 받아 줍니다)
       *   realtimeImpl({ tables, onChange }) -> unsubscribe 함수를 주입받습니다.
       *   수신 시 UI 는 해당 id 만으로 다시 조회합니다(어댑터는 캐시하지 않음).
       *   이벤트 모양은 { type, at, payload:{ userId, changed, action } } 이고,
       *   UI 는 형태에 기대지 않고 "무엇이든 바뀜 → 해당 화면 재조회"로 처리하는 것을 권장합니다.
       */
      subscribe: function (handler) {
        var fn = typeof handler === 'function' ? handler : (handler && handler.onChange);
        if (typeof realtimeImpl !== 'function' || typeof fn !== 'function') {
          return function () {};
        }
        var tables = ['follows', 'follow_permissions', 'follow_requests', 'profile_cards', 'blocks', 'archive_entries'];
        return realtimeImpl({
          tables: tables,
          onChange: function (ev) {
            var e = ev || {};
            fn({
              type: e.type || (e.table === 'follows' ? 'follow:changed' : 'profile:updated'),
              at: e.at || new Date().toISOString(),
              payload: { userId: e.userId || null, changed: e.table || null, action: e.action || null }
            });
          }
        }) || function () {};
      },

      account: function () {
        return call('tastecard_v3_account_state').then(function (d) { return d || {}; });
      },

      VERSION: VERSION,
      CARD_COLOR_PRESETS: CARD_COLOR_PRESETS.slice(),
      normalizeCardColor: normalizeCardColor,
      errorCodes: Object.keys(KNOWN_CODES)
    };
  }

  return {
    create: create, normalizeError: normalizeError, tc3Error: tc3Error, VERSION: VERSION,
    normalizeCardColor: normalizeCardColor, CARD_COLOR_PRESETS: CARD_COLOR_PRESETS
  };
});
