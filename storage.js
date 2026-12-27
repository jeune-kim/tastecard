/* ============================================================
   TasteCard — storage adapter  ·  v2.4
   ------------------------------------------------------------
   하나의 API 로 두 가지 모드를 제공합니다.

     demo     : localStorage 기반. 서버 없이 즉시 동작.
                같은 브라우저의 탭끼리 동기화.
     supabase : Supabase Postgres + Realtime + 익명 인증(auth).

   v2.3 에서 달라진 점
     · 지연 인증 — 랜딩/내 카드/공유 카드 열람만으로는 익명 계정을 만들지
       않습니다. 모임 생성·참여·카드 저장처럼 인증이 필요한 순간에만
       signInAnonymously() 를 호출합니다.
     · 동의의 단일 출처는 gathering_members 입니다. 기본 명함 공유 /
       연락처 공유 / 알레르기 공유를 따로 켜고 끕니다(민감정보는 기본 비공개).
     · 초대 토큰은 모임방 테이블이 아니라 gathering_invites 에 있고,
       방장만 읽습니다. 앱은 필요할 때 getInviteToken() 으로 받습니다.
     · 입장은 beginJoinAttempt() → joinGathering() 두 단계입니다.
       실패한 시도도 서버에 먼저 남아 제한 횟수에 포함됩니다(데모 동일).
     · 동의 철회·강제 퇴장·모임 종료 뒤에는 화면이 서버 데이터를 다시 읽습니다.
     · 내부 DB 오류 문구는 사용자에게 그대로 보여주지 않습니다.
   ============================================================ */
(function (global) {
  'use strict';

  var cfg = global.TASTECARD_CONFIG || {};
  var SUPABASE_URL = String(cfg.SUPABASE_URL || '').trim();
  var SUPABASE_ANON_KEY = String(cfg.SUPABASE_ANON_KEY || '').trim();
  var MODE = (SUPABASE_URL && SUPABASE_ANON_KEY) ? 'supabase' : 'demo';

  var STORAGE_KEY = 'tastecard.demo.v4';
  var LEGACY_KEYS = ['tastecard.demo.v3', 'tastecard.demo.v2', 'tastecard.demo.v1'];
  var AUTH_UID_KEY = 'tastecard.auth.uid';
  // 이메일 6자리 OTP 대기 상태(이메일·흐름). 새로고침 뒤에도 코드를 입력할 수 있게 1시간만 보관합니다.
  var EMAIL_OTP_KEY = 'tastecard.auth.email_otp';
  var EMAIL_OTP_TTL = 60 * 60 * 1000;
  var EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

  // SDK 버전 고정(@supabase/supabase-js@2.48.1) + 자체 호스팅 + 무결성(SRI).
  // 외부 CDN 을 부르지 않습니다. 파일이 바뀌면 무결성 검사에서 실행이 막힙니다.
  // 해시는 vendor/supabase-js/supabase-js-2.48.1.integrity.txt 와 같아야 합니다.
  var SDK_URL = 'vendor/supabase-js/supabase-js-2.48.1.min.js';
  var SDK_INTEGRITY = (cfg.SUPABASE_SDK_INTEGRITY !== undefined
    ? String(cfg.SUPABASE_SDK_INTEGRITY)
    : 'sha384-Tgoms7a53eyQOCcKXlBrA1X967mm3BHK43f3979dACl74tZlLW+O85pmfCuhfUtx');
  // 개인정보 공유 동의 문구 버전. 서버(supabase_schema.sql)의 값과 같아야 합니다.
  var CONSENT_VERSION = '2026-12-v2.4';
  var POLICY_VERSION = '2026-12-v2.4';
  var ADULT_POLICY_VERSION = '2026-12-v2.4';

  var AUTH_LOCK_KEY = 'tastecard.auth.lock';
  var AUTH_LOCK_TTL = 15000;
  var TAB_ID = 'tab_' + Math.random().toString(36).slice(2) + Date.now().toString(36);
  var ALPHABET = 'abcdefghijkmnpqrstuvwxyz23456789';
  var INVITE_KEY_PREFIX = 'tastecard.invite.';

  var LIMITS = {
    name: 30,
    nameEn: 40,
    role: 60,
    contact: 80,
    item: 50,
    items: 20,
    payloadBytes: 8192,
    cardLinkBytes: 12288,
    gatheringTitle: 80,
    region: 40,
    cardsPerMinute: 10,
    gatheringsPerDay: 5,
    joinAttemptsPer10Min: 10,
    membersMax: 200
  };

  var client = null;
  var sdkPromise = null;
  var sessionPromise = null;
  var memoryDB = null;
  var useMemory = false;
  var bc = null;

  var session = {
    ready: false,
    userId: null,
    anonymous: true,
    lost: false,
    error: null,
    startedAt: null
  };

  try {
    if (typeof global.BroadcastChannel === 'function') {
      bc = new global.BroadcastChannel('tastecard.sync');
    }
  } catch (e) { bc = null; }

  /* ---------- small utils ---------- */
  function nowIso() { return new Date().toISOString(); }

  function uid() {
    if (global.crypto && typeof global.crypto.randomUUID === 'function') {
      return global.crypto.randomUUID();
    }
    var s = '';
    for (var i = 0; i < 32; i++) s += Math.floor(Math.random() * 16).toString(16);
    return s.slice(0, 8) + '-' + s.slice(8, 12) + '-' + s.slice(12, 16) + '-' + s.slice(16, 20) + '-' + s.slice(20, 32);
  }

  function randomSlug(len) {
    var n = len || 8;
    var out = '';
    for (var i = 0; i < n; i++) {
      out += ALPHABET.charAt(Math.floor(Math.random() * ALPHABET.length));
    }
    return out;
  }

  function token() {
    var out = '';
    for (var i = 0; i < 32; i++) out += Math.floor(Math.random() * 16).toString(16);
    return out;
  }

  function asArray(v) {
    if (!v) return [];
    if (Array.isArray(v)) return v.map(function (x) { return String(x).trim(); }).filter(Boolean);
    return String(v).split(',').map(function (x) { return x.trim(); }).filter(Boolean);
  }

  /** 제어문자/HTML 태그 제거 — 서버(RPC)와 같은 규칙 */
  function sanitizeText(value, max) {
    var v = String(value == null ? '' : value)
      .replace(/[\u0000-\u001F\u007F]/g, '')
      .replace(/<[^>]*>/g, '')
      .replace(/\s+/g, ' ')
      .trim();
    if (max && v.length > max) v = v.slice(0, max);
    return v;
  }

  function dedupe(list, max, maxLen) {
    var out = [];
    (list || []).forEach(function (raw) {
      var v = sanitizeText(raw, maxLen || 0);
      if (!v) return;
      if (out.indexOf(v) >= 0) return;
      out.push(v);
    });
    return out;
  }

  function nonAlcoholOnly(list) {
    return (list || []).filter(function (v) {
      var s = String(v || '').trim();
      var lower = s.toLowerCase();
      return s === '논알코올' || s.indexOf('무알코올') === 0 || lower.indexOf('non-alcohol') === 0 || lower.indexOf('nonalcohol') === 0;
    });
  }

  function normalizeCard(card) {
    card = card || {};
    var noAlcohol = !!(card.noAlcohol || card.no_alcohol || card.na);
    var allergyNone = !!(card.allergyNone || card.allergy_none || card.an);
    var drinks = dedupe(asArray(card.drinkPrefs || card.drinkPreferences || card.drink_preferences || card.dp), LIMITS.items);
    var allergies = dedupe(asArray(card.allergies || card.al), LIMITS.items);

    if (noAlcohol) drinks = nonAlcoholOnly(drinks);

    return {
      name_ko: sanitizeText(card.nameKo || card.name_ko || ''),
      name_en: sanitizeText(card.nameEn || card.name_en || ''),
      likes: dedupe(asArray(card.likes)),
      avoids: dedupe(asArray(card.avoids)),
      notes: dedupe(asArray(card.notes)),
      into: dedupe(asArray(card.into)),
      regions: dedupe(asArray(card.regions)),
      drink_preferences: drinks,
      no_alcohol: noAlcohol,
      allergies: allergies,
      allergy_none: allergyNone,
      role: sanitizeText(card.role || ''),
      contact: sanitizeText(card.contact || ''),
      theme: (card.theme === 'obsidian') ? 'obsidian' : 'ivory',
      schema_version: 2
    };
  }

  function allergyState(row) {
    if (row && row.allergy_state) return row.allergy_state;
    if (!row) return 'unset';
    if (row.allergy_none) return 'none';
    if ((row.allergies || []).length) return 'listed';
    return 'unset';
  }

  function toCard(row) {
    if (!row) return null;
    return {
      id: row.id,
      gathering_id: row.gathering_id,
      owner_id: row.owner_id || row.client_id || '',
      client_id: row.owner_id || row.client_id || '',
      schema_version: row.schema_version || 2,
      nameKo: row.name_ko || '',
      nameEn: row.name_en || '',
      likes: row.likes || [],
      avoids: row.avoids || [],
      notes: row.notes || [],
      into: row.into || [],
      regions: row.regions || [],
      drinkPrefs: row.drink_preferences || [],
      noAlcohol: !!row.no_alcohol,
      allergies: row.allergies || [],
      allergyNone: !!row.allergy_none,
      allergyState: allergyState(row),
      contactShared: !!row.contact_shared,
      allergyShared: !!row.allergy_shared,
      role: row.role || '',
      contact: row.contact || '',
      theme: row.theme === 'obsidian' ? 'obsidian' : 'ivory',
      created_at: row.created_at,
      updated_at: row.updated_at || row.created_at,
      ownerConsentShared: row.owner_consent_shared !== undefined ? !!row.owner_consent_shared : null,
      ownerConsentContact: row.owner_consent_contact !== undefined ? !!row.owner_consent_contact : null,
      ownerConsentAllergy: row.owner_consent_allergy !== undefined ? !!row.owner_consent_allergy : null,
      ownerConsentAllergyCollect: row.owner_consent_allergy_collect !== undefined ? !!row.owner_consent_allergy_collect : null,
      ownerConsentAllergyShare: row.owner_consent_allergy_share !== undefined ? !!row.owner_consent_allergy_share : null,
      redacted: !!row.redacted,
      is_sample: !!row.is_sample
    };
  }

  function toGathering(row, opts) {
    if (!row) return null;
    opts = opts || {};
    return {
      id: row.id,
      slug: row.slug,
      title: row.title || '모임',
      default_region: row.default_region || '',
      owner_id: row.owner_id || '',
      // v2.3: 토큰은 방장에게만, 필요한 순간에만 노출합니다.
      invite_token: opts.withToken ? (row.invite_token || '') : '',
      status: row.status === 'closed' ? 'closed' : 'active',
      max_members: row.max_members || 30,
      expires_at: row.expires_at || null,
      created_at: row.created_at,
      updated_at: row.updated_at || row.created_at,
      role: row.role || '',
      consent_shared: row.consent_shared !== undefined ? !!row.consent_shared : false,
      consent_contact: row.consent_contact !== undefined ? !!row.consent_contact : false,
      consent_allergy: row.consent_allergy !== undefined ? !!row.consent_allergy : false,
      allergy_collect_consent: row.allergy_collect_consent !== undefined ? !!row.allergy_collect_consent : false,
      allergy_share_consent: row.allergy_share_consent !== undefined ? !!row.allergy_share_consent : false,
      adult_confirmed: row.adult_confirmed !== undefined ? !!row.adult_confirmed : false,
      policy_version: row.policy_version || POLICY_VERSION
    };
  }

  function validateCard(payload) {
    if (!payload || !payload.name_ko) return '이름을 입력해 주세요.';
    if (payload.allergy_none && payload.allergies && payload.allergies.length) {
      return '알레르기 항목과 알레르기 없음이 동시에 지정될 수 없습니다.';
    }
    if (payload.name_ko.length > LIMITS.name) return '이름은 ' + LIMITS.name + '자까지 입력할 수 있습니다.';
    if (payload.name_en.length > LIMITS.nameEn) return '영문 이름이 너무 깁니다.';
    if (payload.role.length > LIMITS.role) return '소속·직함이 너무 깁니다.';
    if (payload.contact.length > LIMITS.contact) return '연락처가 너무 깁니다.';
    var keys = ['likes', 'avoids', 'notes', 'into', 'regions', 'drink_preferences', 'allergies'];
    for (var i = 0; i < keys.length; i++) {
      var list = payload[keys[i]] || [];
      if (list.length > LIMITS.items) return '항목이 너무 많습니다. (최대 ' + LIMITS.items + '개)';
      for (var j = 0; j < list.length; j++) {
        if (String(list[j]).length > LIMITS.item) return '항목은 ' + LIMITS.item + '자까지 입력할 수 있습니다.';
      }
    }
    var bytes = (typeof TextEncoder !== 'undefined')
      ? new TextEncoder().encode(JSON.stringify(payload)).length
      : JSON.stringify(payload).length;
    if (bytes > LIMITS.payloadBytes) return '입력한 내용이 너무 큽니다. 항목을 조금 줄여 주세요.';
    return null;
  }

  function makeError(message, code, extra) {
    var err = new Error(message);
    err.code = code || 'error';
    if (extra) {
      if (extra.hint) err.hint = extra.hint;
      if (extra.status) err.status = extra.status;
    }
    return err;
  }

  /* ---------- demo store ---------- */
  function blankDB() {
    // v2.4: deletionCodes — 카드별 삭제 코드 '해시'만 보관합니다(원문은 응답으로 한 번만).
    return { v: 4, gatherings: {}, cards: {}, events: [], attempts: [], deleteAttempts: [], deletionCodes: {} };
  }

  /* ---------- v2.4 삭제 코드 (데모도 서버와 같은 규칙) ---------- */
  function toHex(buf) {
    var out = '';
    var bytes = new Uint8Array(buf);
    for (var i = 0; i < bytes.length; i++) out += ('0' + bytes[i].toString(16)).slice(-2);
    return out;
  }

  function demoNewCode() {
    var hex = '';
    var arr = new Uint32Array(6);
    if (global.crypto && global.crypto.getRandomValues) global.crypto.getRandomValues(arr);
    else for (var k = 0; k < arr.length; k++) arr[k] = Math.floor(Math.random() * 4294967296);
    for (var i = 0; i < arr.length; i++) hex += ('00000000' + arr[i].toString(16)).slice(-8);
    hex = hex.slice(0, 24);
    return [hex.slice(0, 4), hex.slice(4, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20, 24)].join('-');
  }

  function demoHashCode(code, salt) {
    var text = String(salt || '') + ':' + String(code || '').toLowerCase().replace(/-/g, '');
    if (global.crypto && global.crypto.subtle && global.TextEncoder) {
      return global.crypto.subtle.digest('SHA-256', new global.TextEncoder().encode(text)).then(toHex);
    }
    return Promise.resolve(text);  // crypto.subtle 없는 환경(구형 브라우저)
  }

  function idStore() {
    try {
      if (MODE === 'demo' && global.sessionStorage) return global.sessionStorage;
      return global.localStorage;
    } catch (e) {
      return null;
    }
  }

  function readDB() {
    if (useMemory) return memoryDB || (memoryDB = blankDB());
    try {
      var raw = global.localStorage.getItem(STORAGE_KEY);
      if (!raw) return migrateLegacy();
      var db = JSON.parse(raw);
      if (!db || typeof db !== 'object') return blankDB();
      db.v = 4;
      db.gatherings = db.gatherings && typeof db.gatherings === 'object' ? db.gatherings : {};
      db.cards = db.cards && typeof db.cards === 'object' ? db.cards : {};
      db.events = Array.isArray(db.events) ? db.events : [];
      db.attempts = Array.isArray(db.attempts) ? db.attempts : [];
      return db;
    } catch (e) {
      useMemory = true;
      return memoryDB || (memoryDB = blankDB());
    }
  }

  /** v2/v3 데모 데이터가 있으면 v4 구조로 옮깁니다. */
  function migrateLegacy() {
    var db = blankDB();
    for (var i = 0; i < LEGACY_KEYS.length; i++) {
      try {
        var raw = global.localStorage.getItem(LEGACY_KEYS[i]);
        if (!raw) continue;
        var old = JSON.parse(raw);
        if (!old || typeof old !== 'object') continue;
        var myId = clientIdImpl();
        Object.keys(old.gatherings || {}).forEach(function (slug) {
          var g = old.gatherings[slug];
          if (!g) return;
          var members = (g.members || []).slice();
          (old.cards[g.id] || []).forEach(function (c) {
            var oid = c && (c.owner_id || c.client_id);
            if (oid && members.indexOf(oid) < 0) members.push(oid);
          });
          if (!members.length) members.push(myId);
          var consent = {};
          members.forEach(function (id) {
            var was = !!(g.consent && g.consent[id]);
            consent[id] = {
              shared: was,
              // v2.2 는 연락처·알레르기를 한 덩어리로 공유했습니다.
              // v2.3 은 항목별 동의가 필요하므로 자동 승계하지 않고 비공개로 시작합니다(재동의).
              contact: false,
              allergy: false,
              at: (g.consentAt || {})[id] || null,
              contactAt: null,
              allergyAt: null,
              version: (g.consentVersion || {})[id] || null
            };
          });
          db.gatherings[slug] = {
            id: g.id, slug: slug, title: g.title || '모임',
            default_region: g.default_region || '',
            owner_id: g.owner_id || members[0],
            status: g.status === 'closed' ? 'closed' : 'active',
            max_members: g.max_members || 30,
            expires_at: g.expires_at || null,
            created_at: g.created_at || nowIso(),
            members: members.slice(),
            roles: g.roles || {},
            consent: consent,
            bans: g.bans || {},
            invite: { token: g.invite_token || token(), rotated_at: null }
          };
          db.cards[g.id] = (old.cards[g.id] || []).map(function (c) {
            return Object.assign({}, c, { owner_id: c.owner_id || c.client_id || members[0] });
          });
        });
        break;
      } catch (e) { /* ignore */ }
    }
    return db;
  }

  function writeDB(db) {
    if (useMemory) {
      memoryDB = db;
    } else {
      try {
        global.localStorage.setItem(STORAGE_KEY, JSON.stringify(db));
      } catch (e) {
        useMemory = true;
        memoryDB = db;
      }
    }
    if (bc) {
      try { bc.postMessage({ type: 'changed', at: Date.now() }); } catch (e) { /* ignore */ }
    }
  }

  function clientIdImpl() {
    var key = 'tastecard.client';
    var store = idStore();
    try {
      var v = store ? store.getItem(key) : null;
      if (v) return v;
      v = 'cl_' + uid();
      if (store) store.setItem(key, v);
      return v;
    } catch (e) {
      if (!memoryDB) memoryDB = blankDB();
      if (!memoryDB.__clientId) memoryDB.__clientId = 'cl_' + uid();
      return memoryDB.__clientId;
    }
  }

  function demoIdentity() { return clientIdImpl(); }

  function demoMember(g, id) {
    return !!(g && Array.isArray(g.members) && g.members.indexOf(id) >= 0);
  }

  function demoBanned(g, id) {
    return !!(g && g.bans && g.bans[id]);
  }

  function demoConsent(g, id) {
    var c = (g && g.consent && g.consent[id]) || null;
    if (!c) {
      return {
        shared: false, contact: false, allergy: false,
        adult: false,
        allergyCollect: false, allergyShare: false,
        at: null, contactAt: null, allergyAt: null,
        allergyCollectAt: null, allergyShareAt: null, adultAt: null,
        version: null
      };
    }
    var collect = !!(c.shared && c.allergyCollect);
    var share = !!(collect && c.allergyShare);
    return {
      shared: !!c.shared,
      contact: !!(c.shared && c.contact),
      allergy: share,
      allergyCollect: collect,
      allergyShare: share,
      adult: !!c.adult,
      at: c.at || null,
      contactAt: c.contactAt || null,
      allergyAt: c.allergyAt || null,
      allergyCollectAt: c.allergyCollectAt || null,
      allergyShareAt: c.allergyShareAt || null,
      adultAt: c.adultAt || null,
      version: c.version || null
    };
  }

  /** 동의 원본 값(카드 공유 여부와 무관) — 데이터 보존·삭제 판단에 씁니다. */
  function demoRawConsent(g, id) {
    var c = (g && g.consent && g.consent[id]) || {};
    return {
      shared: !!c.shared,
      contact: !!c.contact,
      allergyCollect: !!c.allergyCollect,
      allergyShare: !!c.allergyShare,
      adult: !!c.adult
    };
  }

  function demoSetConsent(g, id, patch) {
    g.consent = g.consent || {};
    var cur = demoConsent(g, id);
    var share = patch.allergyShare !== undefined ? !!patch.allergyShare
      : (patch.allergy !== undefined ? !!patch.allergy : cur.allergyShare);
    var collect = patch.allergyCollect !== undefined ? !!patch.allergyCollect : cur.allergyCollect;
    if (share && !collect) {
      throw makeError('알레르기 동의 규칙을 지켜 주세요.', 'allergy_consent_invalid', { hint: 'allergy_consent_invalid' });
    }
    var next = {
      shared: patch.shared !== undefined ? !!patch.shared : cur.shared,
      contact: patch.contact !== undefined ? !!patch.contact : cur.contact,
      adult: patch.adult !== undefined ? !!patch.adult : cur.adult,
      allergyCollect: collect,
      allergyShare: share
    };
    // 카드 공유만 끄면 알레르기 수집 동의는 유지합니다(데이터 보존).
    if (!next.shared) { next.contact = false; next.allergyShare = false; }
    if (!next.allergyCollect) next.allergyShare = false;
    var at = cur.at, contactAt = cur.contactAt, allergyAt = cur.allergyAt;
    var collectAt = cur.allergyCollectAt, shareAt = cur.allergyShareAt, adultAt = cur.adultAt;
    if (next.shared && !cur.shared) at = nowIso();
    if (!next.shared) at = null;
    if (next.contact && !cur.contact) contactAt = nowIso();
    if (!next.contact) contactAt = null;
    if (next.allergyCollect && !cur.allergyCollect) collectAt = nowIso();
    if (!next.allergyCollect) collectAt = null;
    if (next.allergyShare && !cur.allergyShare) shareAt = nowIso();
    if (!next.allergyShare) shareAt = null;
    if (next.adult && !cur.adult) adultAt = nowIso();
    allergyAt = next.allergyShare ? (shareAt || allergyAt) : null;
    g.consent[id] = {
      shared: next.shared, contact: next.contact, adult: next.adult,
      allergyCollect: next.allergyCollect, allergyShare: next.allergyShare,
      at: at, contactAt: contactAt, allergyAt: allergyAt,
      allergyCollectAt: collectAt, allergyShareAt: shareAt, adultAt: adultAt,
      version: next.shared ? (cur.version || CONSENT_VERSION) : cur.version,
      revokedAt: !next.shared && cur.shared ? nowIso() : null
    };
  }

  function demoFindById(db, gatheringId) {
    var found = null;
    Object.keys(db.gatherings).some(function (slug) {
      if (db.gatherings[slug].id === gatheringId) { found = db.gatherings[slug]; return true; }
      return false;
    });
    return found;
  }

  function demoRateCheck(db, subject, action, limit, windowMs) {
    var now = Date.now();
    db.events = (db.events || []).filter(function (e) { return now - e.at < 30 * 864e5; });
    var recent = db.events.filter(function (e) {
      return e.subject === subject && e.action === action && now - e.at < windowMs;
    });
    if (recent.length >= limit) {
      throw makeError('요청이 너무 잦습니다. 잠시 후 다시 시도해 주세요.', 'rate_limited', { hint: 'rate_limited' });
    }
    db.events.push({ subject: subject, action: action, at: now });
  }

  function demoExpired(g) {
    return !!(g && g.expires_at && new Date(g.expires_at).getTime() <= Date.now());
  }

  function demoWritable(g) {
    return !!(g && g.status === 'active' && !demoExpired(g));
  }

  /** 데모에서도 만료된 모임의 민감정보를 지웁니다(서버 정리 작업과 같은 규칙). */
  function demoPurgeExpired(db) {
    var changed = false;
    Object.keys(db.gatherings).forEach(function (slug) {
      var g = db.gatherings[slug];
      if (!g || !demoExpired(g)) return;
      (db.cards[g.id] || []).forEach(function (c) {
        if (c.contact || (c.allergies && c.allergies.length) || c.allergy_none) {
          c.contact = '';
          c.allergies = [];
          c.allergy_none = false;
          changed = true;
        }
      });
      Object.keys(g.consent || {}).forEach(function (id) {
        if (g.consent[id].contact || g.consent[id].allergyCollect || g.consent[id].allergyShare) {
          g.consent[id].contact = false;
          g.consent[id].allergyCollect = false;
          g.consent[id].allergyShare = false;
          g.consent[id].allergy = false;
          changed = true;
        }
      });
      Object.keys(db.cards[g.id] || {}).forEach(function () {});
    });
    return changed;
  }

  /* ---------- supabase bootstrap ---------- */
  function loadScript(src, integrity) {
    return new Promise(function (resolve, reject) {
      if (typeof document === 'undefined') { reject(new Error('no-document')); return; }
      var s = document.createElement('script');
      s.src = src;
      s.async = true;
      if (integrity) {
        s.integrity = integrity;
        s.crossOrigin = 'anonymous';
      }
      s.onload = function () { resolve(true); };
      s.onerror = function () {
        reject(new Error('Supabase SDK를 불러오지 못했습니다. 네트워크 연결을 확인해 주세요.'));
      };
      document.head.appendChild(s);
    });
  }

  function ensureSupabase() {
    if (MODE !== 'supabase') return Promise.resolve(null);
    if (client) return Promise.resolve(client);
    if (!sdkPromise) {
      sdkPromise = loadScript(SDK_URL, SDK_INTEGRITY).then(function () {
        var sdk = global.supabase;
        if (!sdk || typeof sdk.createClient !== 'function') {
          throw new Error('Supabase SDK 초기화에 실패했습니다.');
        }
        client = sdk.createClient(SUPABASE_URL, SUPABASE_ANON_KEY, {
          auth: {
            persistSession: true,
            autoRefreshToken: true,
            detectSessionInUrl: false,
            storageKey: 'tastecard.auth'
          }
        });
        return client;
      }).catch(function (err) {
        sdkPromise = null;
        throw err;
      });
    }
    return sdkPromise;
  }

  function readStoredUid() {
    try { return global.localStorage.getItem(AUTH_UID_KEY) || ''; } catch (e) { return ''; }
  }

  function storeUid(id) {
    try { global.localStorage.setItem(AUTH_UID_KEY, id || ''); } catch (e) { /* ignore */ }
  }

  /* ---------- 이메일 OTP(6자리 코드) 대기 상태 ----------
     GoTrue 의 verifyOtp 는 email 이 필수입니다(없으면 400 validation_failed).
     · 익명 → 정식 계정 연결 : updateUser({ email }) → verifyOtp({ email, token, type: 'email_change' })
     · 일반 이메일 로그인      : signInWithOtp({ email }) → verifyOtp({ email, token, type: 'email' })
     어느 흐름으로 코드를 보냈는지(이메일·type) 저장했다가 verifyOtp 에 함께 보냅니다. */
  function readEmailOtp() {
    try {
      var raw = global.localStorage.getItem(EMAIL_OTP_KEY);
      if (!raw) return null;
      var v = JSON.parse(raw);
      if (!v || !v.email || typeof v.at !== 'number') return null;
      if (Date.now() - v.at > EMAIL_OTP_TTL) {
        global.localStorage.removeItem(EMAIL_OTP_KEY);
        return null;
      }
      return {
        email: String(v.email),
        type: v.type === 'email' ? 'email' : 'email_change'
      };
    } catch (e) { return null; }
  }

  function writeEmailOtp(email, type) {
    try {
      global.localStorage.setItem(EMAIL_OTP_KEY,
        JSON.stringify({ email: email, type: type, at: Date.now() }));
    } catch (e) { /* ignore */ }
  }

  function clearEmailOtp() {
    try { global.localStorage.removeItem(EMAIL_OTP_KEY); } catch (e) { /* ignore */ }
  }

  /* ---------- Stage 5.5 보안 보완 — 로그아웃 잔존 정리 (2026-12-27) ----------
     · 대기 중인 이메일 OTP 상태(이메일 주소 = 개인정보)와 이 탭 세션 보관 초대 토큰을 지웁니다.
     · 앱 테마·명함 색 캐시는 민감정보가 아니므로 남깁니다(내 화면 설정). */
  function clearAuthResidue() {
    clearEmailOtp();
    try {
      if (global.sessionStorage) {
        var keys = [];
        for (var i = 0; i < global.sessionStorage.length; i++) {
          var k = global.sessionStorage.key(i);
          if (k && k.indexOf(INVITE_KEY_PREFIX) === 0) keys.push(k);
        }
        for (var j = 0; j < keys.length; j++) global.sessionStorage.removeItem(keys[j]);
      }
    } catch (e) { /* ignore */ }
  }

  function applySession(ns, created) {
    var id = ns.user.id;
    var prev = readStoredUid();
    session.userId = id;
    session.anonymous = !!(ns.user.is_anonymous || !ns.user.email);
    session.ready = true;
    session.error = null;
    session.lost = !!(prev && prev !== id);
    storeUid(id);
    return session;
  }

  /* ---------- 익명 세션 잠금(멀티 탭) ---------- */
  function readAuthLock() {
    try {
      var raw = global.localStorage.getItem(AUTH_LOCK_KEY);
      if (!raw) return null;
      var v = JSON.parse(raw);
      return (v && typeof v.until === 'number') ? v : null;
    } catch (e) { return null; }
  }

  function acquireAuthLock() {
    try {
      var now = Date.now();
      var cur = readAuthLock();
      if (cur && cur.until > now && cur.owner !== TAB_ID) return false;
      global.localStorage.setItem(AUTH_LOCK_KEY, JSON.stringify({ owner: TAB_ID, until: now + AUTH_LOCK_TTL }));
      return true;
    } catch (e) {
      return true;
    }
  }

  function releaseAuthLock() {
    try {
      var cur = readAuthLock();
      if (!cur || cur.owner === TAB_ID) global.localStorage.removeItem(AUTH_LOCK_KEY);
    } catch (e) { /* ignore */ }
  }

  /* ---------- CAPTCHA (Cloudflare Turnstile) ----------
     두 가지 방식 모두 지원합니다.
       1) config.CAPTCHA.getToken  — 위젯을 직접 띄우는 사이트(직접 구현/스텁·테스트)
       2) config.CAPTCHA.siteKey   — 아래 로더가 Turnstile 위젯을 자동으로 붙입니다.
     키가 비어 있으면(=기본값) 아무 요청도 만들지 않고 ''을 돌려줍니다.
     토큰은 1회용이므로 요청 때마다 새로 받고, 실패는 예외가 아니라 ''로 떨어뜨려
     로그인 흐름이 멈추지 않게 합니다(키 미설정 상태에서도 v2.4 동작 100% 동일). */
  var TURNSTILE_SRC = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit';
  var TURNSTILE_TIMEOUT_MS = 15000;
  var turnstileLoad = null;
  var turnstileWidget = null;
  var turnstileHostEl = null;

  /** CAPTCHA 설정. provider 가 turnstile(또는 미지정)이고 키/훅이 있을 때만 활성. */
  function captchaConfig() {
    var c = cfg.CAPTCHA;
    if (!c || typeof c !== 'object') return null;
    if (c.enabled === false) return null;
    if (c.provider && c.provider !== 'turnstile') return null;
    if (typeof c.getToken === 'function') return c;
    if (typeof c.siteKey === 'string' && c.siteKey) return c;
    return null;
  }

  function captchaEnabled() { return !!captchaConfig(); }

  function cleanToken(tok) {
    if (typeof tok !== 'string') return '';
    var t = tok.trim();
    if (!t || t.length > 4096) return '';
    return t;
  }

  function turnstileContainer() {
    if (turnstileHostEl && turnstileHostEl.isConnected) return turnstileHostEl;
    if (typeof document === 'undefined' || !document.body) return null;
    var el = document.getElementById('tcCaptchaHost');
    if (!el) {
      el = document.createElement('div');
      el.id = 'tcCaptchaHost';
      el.setAttribute('aria-hidden', 'true');
      el.style.cssText = 'position:fixed;left:-9999px;top:0;width:1px;height:1px;overflow:hidden';
      document.body.appendChild(el);
    }
    turnstileHostEl = el;
    return el;
  }

  function loadTurnstile() {
    if (global.turnstile && typeof global.turnstile.render === 'function') {
      return Promise.resolve(global.turnstile);
    }
    if (turnstileLoad) return turnstileLoad;
    turnstileLoad = loadScript(TURNSTILE_SRC, '').then(function () {
      if (!global.turnstile || typeof global.turnstile.render !== 'function') {
        throw new Error('turnstile-unavailable');
      }
      return global.turnstile;
    }).catch(function (err) {
      turnstileLoad = null;
      throw err;
    });
    return turnstileLoad;
  }

  /** 다음 요청을 위해 위젯을 비웁니다(1회용 토큰). */
  function resetCaptcha() {
    try {
      if (turnstileWidget !== null && global.turnstile && typeof global.turnstile.reset === 'function') {
        global.turnstile.reset(turnstileWidget);
      }
    } catch (e) { /* ignore */ }
  }

  function turnstileToken(c) {
    var timeoutMs = (typeof c.timeoutMs === 'number' && c.timeoutMs > 0) ? c.timeoutMs : TURNSTILE_TIMEOUT_MS;
    return new Promise(function (resolve) {
      var done = false;
      var timer = null;
      function finish(tok) {
        if (done) return;
        done = true;
        if (timer) global.clearTimeout(timer);
        resolve(cleanToken(tok));
      }
      timer = global.setTimeout(function () { finish(''); }, timeoutMs);
      loadTurnstile().then(function (ts) {
        var host = turnstileContainer();
        if (!host) { finish(''); return; }
        try {
          if (turnstileWidget !== null) {
            try { ts.remove(turnstileWidget); } catch (e) { /* ignore */ }
            turnstileWidget = null;
          }
          turnstileWidget = ts.render(host, {
            sitekey: c.siteKey,
            action: c.action || 'tastecard_auth',
            size: 'invisible',
            appearance: 'interaction-only',
            retry: 'never',
            callback: function (tok) { finish(tok); },
            'error-callback': function () { finish(''); },
            'timeout-callback': function () { finish(''); },
            'expired-callback': function () { /* 다음 요청에서 새로 받습니다 */ }
          });
          var p = ts.execute(turnstileWidget);
          if (p && typeof p.catch === 'function') p.catch(function () { finish(''); });
        } catch (e) {
          finish('');
        }
      }).catch(function () { finish(''); });
    });
  }

  /**
   * CAPTCHA 토큰 1회 획득. 설정이 없으면 ''(요청에 토큰을 붙이지 않음).
   * 실패·시간 초과도 예외 없이 ''로 끝나고, 필요한 화면이 직접 안내합니다.
   */
  function captchaToken() {
    var c = null;
    try { c = captchaConfig(); } catch (e) { c = null; }
    if (!c) return Promise.resolve('');
    if (typeof c.getToken === 'function') {
      try {
        return Promise.resolve(c.getToken()).then(cleanToken).catch(function () { return ''; });
      } catch (e) {
        return Promise.resolve('');
      }
    }
    return turnstileToken(c);
  }

  function signInNew(sb) {
    return captchaToken().then(function (tok) {
      // CAPTCHA 를 켠 프로젝트에서는 토큰 없는 익명 로그인이 서버에서 거부됩니다.
      // 원인을 알 수 없는 400 대신 화면에 설명할 수 있는 오류로 끝냅니다.
      if (!tok && captchaEnabled()) {
        throw makeError('보안 확인(CAPTCHA)을 완료하지 못했습니다. 잠시 후 다시 시도해 주세요.', 'captcha_failed');
      }
      var opts = tok ? { options: { captchaToken: tok } } : undefined;
      return sb.auth.signInAnonymously(opts);
    }).then(function (r) {
      if (r.error) {
        // 토큰은 1회용 — 실패한 요청 뒤에는 위젯을 새로 받을 수 있게 비웁니다.
        if (captchaEnabled()) resetCaptcha();
        throw r.error;
      }
      var ns = r.data && r.data.session;
      if (!ns || !ns.user) throw new Error('익명 세션을 만들지 못했습니다.');
      return { session: ns, created: true };
    });
  }

  function waitForOtherTabSession(sb, tries) {
    return new Promise(function (resolve) { setTimeout(resolve, 250); }).then(function () {
      return sb.auth.getSession();
    }).then(function (res) {
      var s = res && res.data && res.data.session;
      if (s && s.user && s.user.id) return { session: s, created: false };
      if (tries < 24) return waitForOtherTabSession(sb, tries + 1);
      return signInNew(sb);
    });
  }

  /** 인증이 필요한 순간에만 익명 로그인합니다. */
  function ensureSession() {
    if (MODE === 'demo') {
      session.ready = true;
      session.userId = demoIdentity();
      return Promise.resolve(session);
    }
    if (session.userId) return Promise.resolve(session);
    if (sessionPromise) return sessionPromise;

    sessionPromise = ensureSupabase().then(function (sb) {
      return sb.auth.getSession().then(function (res) {
        var s = res && res.data && res.data.session;
        if (s && s.user && s.user.id) return { session: s, created: false };
        if (!acquireAuthLock()) return waitForOtherTabSession(sb, 0);
        return sb.auth.getSession().then(function (again) {
          var s2 = again && again.data && again.data.session;
          if (s2 && s2.user && s2.user.id) return { session: s2, created: false };
          return signInNew(sb);
        }).then(function (out) {
          releaseAuthLock();
          return out;
        }, function (err) {
          releaseAuthLock();
          throw err;
        });
      }).then(function (out) {
        return applySession(out.session, out.created);
      });
    }).catch(function (err) {
      sessionPromise = null;
      session.ready = true;
      session.error = err && err.message ? err.message : String(err);
      session.userId = null;
      return session;
    });

    return sessionPromise;
  }

  /** 세션을 새로 만들지 않고, 이미 있는 세션만 읽습니다(지연 인증). */
  function existingSession() {
    if (MODE === 'demo') {
      session.ready = true;
      session.userId = demoIdentity();
      return Promise.resolve(session);
    }
    if (session.userId) return Promise.resolve(session);
    return ensureSupabase().then(function (sb) {
      return sb.auth.getSession();
    }).then(function (res) {
      var s = res && res.data && res.data.session;
      session.ready = true;
      if (s && s.user && s.user.id) return applySession(s, false);
      // 이 브라우저에 이전 익명 사용자가 있었는데 세션이 없다 = 초기화/만료.
      // (아직 새 계정을 만들지 않습니다 — 지연 인증)
      var prev = readStoredUid();
      session.lost = !!prev;
      return session;
    }).catch(function (err) {
      session.ready = true;
      session.error = err && err.message ? err.message : String(err);
      return session;
    });
  }

  function mapError(err) {
    if (!err) return makeError('알 수 없는 오류가 발생했습니다.', 'unknown');
    var hint = String(err.hint || '');
    var msg = String(err.message || err);
    var map = {
      rate_limited: '요청이 너무 잦습니다. 잠시 후 다시 시도해 주세요.',
      payload_too_large: '입력한 내용이 너무 큽니다. 항목을 조금 줄여 주세요.',
      too_many_items: '항목이 너무 많습니다. (최대 20개)',
      too_long: '항목은 50자까지 입력할 수 있습니다.',
      not_member: '모임방에 참여한 사람만 할 수 있는 작업입니다.',
      invalid_token: '초대 코드가 올바르지 않습니다. 링크를 다시 확인해 주세요.',
      gathering_closed: '종료되었거나 만료된 모임방에서는 할 수 없는 작업입니다.',
      gathering_expired: '만료된 모임방입니다.',
      gathering_full: '모임방 정원이 가득 찼습니다.',
      not_host: '방장만 할 수 있는 작업입니다.',
      not_found: '모임방을 찾을 수 없습니다.',
      no_session: '익명 세션이 필요합니다. 페이지를 새로고침해 주세요.',
      title_required: '모임 이름을 입력해 주세요.',
      name_required: '이름을 입력해 주세요.',
      consent_required: '기본 명함 공유 동의가 필요합니다. 안내를 확인하고 동의해 주세요.',
      allergy_conflict: '알레르기 항목과 알레르기 없음이 동시에 지정될 수 없습니다.',
      cannot_kick_host: '방장은 내보낼 수 없습니다. 모임을 종료하거나 삭제해 주세요.',
      host_cannot_leave: '방장은 모임을 나갈 수 없습니다. 모임을 종료하거나 삭제해 주세요.',
      target_not_member: '모임방에 없는 참석자입니다.',
      member_banned: '해당 모임방에서 내보내진 사용자는 재입장할 수 없습니다.',
      join_attempt_required: '앱을 새로고침한 뒤 다시 입장해 주세요.',
      invalid_attempt: '입장 요청이 만료되었습니다. 다시 시도해 주세요.',
      invalid_link: '초대 링크가 올바르지 않습니다.',
      // v2.4
      adult_required: '만 19세 이상 자기확인에 동의해야 참여할 수 있습니다.',
      allergy_consent_invalid: '알레르기 수집·이용에 먼저 동의해 주세요.',
      session_expired: '익명 세션이 만료되었습니다. 페이지를 새로고침해 주세요.',
      code_invalid: '삭제 코드가 올바르지 않습니다. 코드를 다시 확인해 주세요.',
      delete_attempt_required: '삭제 요청을 먼저 등록해야 합니다. 페이지를 새로고침해 주세요.',
      card_not_found: '모임방에 저장된 내 카드가 없습니다.',
      // CAPTCHA(Turnstile) — Supabase Auth 에서 CAPTCHA 를 켠 경우
      captcha_failed: '보안 확인(CAPTCHA)을 완료하지 못했습니다. 잠시 후 다시 시도해 주세요.'
    };
    if (hint && map[hint]) {
      var e = makeError(map[hint], hint, { hint: hint });
      e.raw = msg;
      return e;
    }
    // v3 도메인 힌트(raise exception ... using hint = '...')는 v2.4 문구 표에 없어도 코드를 잃지 않게 보존합니다.
    //   (예: retry_later · version_required · identity_required — StoreV3.normalizeError 가 KNOWN_CODES 로 매핑)
    if (hint) {
      var he = makeError('요청을 처리하지 못했습니다. 잠시 후 다시 시도해 주세요.', hint, { hint: hint });
      he.raw = msg;
      return he;
    }
    // Supabase Auth(GoTrue) 이메일 OTP 오류 코드
    var authCode = String(err.code || '');
    var authMap = {
      otp_expired: '인증 코드가 만료되었거나 올바르지 않습니다. 코드를 다시 요청해 주세요.',
      email_address_invalid: '이 이메일 주소는 사용할 수 없습니다. 다른 주소를 입력해 주세요.',
      over_email_send_rate_limit: '메일 발송 요청이 너무 잦습니다. 잠시 후 다시 시도해 주세요.',
      over_request_rate_limit: '요청이 너무 잦습니다. 잠시 후 다시 시도해 주세요.',
      email_change_not_allowed: '이 계정에서는 이메일을 바꿀 수 없습니다.'
    };
    if (authCode && authMap[authCode]) {
      var ae = makeError(authMap[authCode], authCode, { hint: authCode });
      ae.raw = msg;
      return ae;
    }
    if (/relation .* does not exist/i.test(msg)) {
      return makeError('Supabase 테이블이 없습니다. supabase_schema.sql 을 먼저 실행해 주세요.', 'schema');
    }
    if (/permission denied for function/i.test(msg)) {
      return makeError('이 작업은 서버 관리자만 실행할 수 있습니다.', 'denied');
    }
    if (/permission denied|row-level security/i.test(msg)) {
      return makeError('권한이 없습니다. 스키마(v2.4)를 최신 버전으로 실행했는지 확인해 주세요.', 'denied');
    }
    if (/does not exist|Could not find the function|schema cache/i.test(msg)) {
      return makeError('서버 함수가 없습니다. supabase_schema.sql(v2.4)을 실행한 뒤 Reload schema cache 를 해 주세요.', 'missing_rpc');
    }
    if (/Failed to fetch|NetworkError/i.test(msg)) {
      return makeError('네트워크 오류입니다. 연결을 확인한 뒤 다시 시도해 주세요.', 'network');
    }
    if (/captcha/i.test(msg)) {
      return makeError('보안 확인(CAPTCHA)을 완료하지 못했습니다. 잠시 후 다시 시도해 주세요.', 'captcha_failed');
    }
    if (/JWT|anonymous/i.test(msg)) {
      return makeError('익명 세션이 만료되었습니다. 페이지를 새로고침해 주세요.', 'session');
    }
    // 내부 DB 오류 문구는 화면에 노출하지 않습니다.
    var generic = makeError('요청을 처리하지 못했습니다. 잠시 후 다시 시도해 주세요.', String(err.code || 'error'));
    generic.raw = msg;
    return generic;
  }

  function rpc(sb, name, args) {
    return sb.rpc(name, args).then(function (res) {
      if (res && res.error) throw mapError(res.error);
      return res ? res.data : null;
    });
  }

  function requireUid(s) {
    if (!s.userId) throw makeError(s.error || '익명 세션이 필요합니다. 페이지를 새로고침해 주세요.', 'session');
    return s.userId;
  }

  /**
   * 동의 patch — v2.4 부터 알레르기는 '수집·이용(allergyCollect)'과
   * '모임 내 공유(allergyShare)'로 나뉩니다. allergy 는 공유의 옛 이름입니다.
   */
  function consentPatch(v) {
    if (v === true) return { shared: true, contact: false, allergyCollect: false, allergyShare: false };
    if (v === false || v == null) return { shared: false, contact: false, allergyCollect: false, allergyShare: false };
    var share = v.allergyShare !== undefined ? v.allergyShare : v.allergy;
    var collect = v.allergyCollect !== undefined ? v.allergyCollect : undefined;
    return {
      shared: v.shared === undefined ? undefined : !!v.shared,
      contact: v.contact === undefined ? undefined : !!v.contact,
      allergyCollect: collect === undefined ? undefined : !!collect,
      allergyShare: share === undefined ? undefined : !!share,
      adult: v.adult === undefined ? undefined : !!v.adult
    };
  }

  /* ---------- public API ---------- */
  var api = {
    mode: MODE,
    isDemo: MODE === 'demo',
    uid: uid,
    limits: LIMITS,
    consentVersion: CONSENT_VERSION,
    policyVersion: POLICY_VERSION,
    sdkUrl: SDK_URL,
    normalizeCard: normalizeCard,
    validateCard: validateCard,
    sanitizeText: sanitizeText,
    mapError: mapError,

    // CAPTCHA 연동 지점 — v3 계정 연결(이메일 OTP 등)도 같은 토큰을 씁니다.
    captcha: {
      enabled: captchaEnabled,
      token: captchaToken,
      reset: resetCaptcha
    },

    // 테스트 전용 훅 — 앱 코드는 쓰지 않습니다(기존 TasteCardCore 순수함수 노출과 같은 취지).
    __test: {
      captchaToken: captchaToken,
      signInNew: signInNew
    },

    session: function () {
      return {
        ready: session.ready,
        userId: session.userId,
        anonymous: session.anonymous,
        lost: session.lost,
        error: session.error
      };
    },

    /**
     * v3 어댑터(v3/store-v3.js)가 세션을 그대로 이어 쓰기 위한 최소 노출.
     * v2.4 동작은 바꾸지 않습니다(읽기 전용 통로 + 인증 상태 조회).
     */
    rpcRaw: function (name, args) {
      return ensureSupabase().then(function (sb) {
        return rpc(sb, name, args || {});
      }).catch(function (err) { throw mapError(err); });
    },

    /**
     * v3 어댑터(v3/server-adapter.js)가 읽기 전용 뷰(cards_view 등)를 조회하기 위한 통로.
     * build(q) 는 sb.from(table) 에 select/eq 등 읽기 질의만 붙여 돌려줍니다(쓰기 질의는 쓰지 않음).
     */
    selectRaw: function (table, build) {
      return ensureSupabase().then(function (sb) {
        return Promise.resolve(build(sb.from(table)));
      }).then(function (res) {
        if (res && res.error) throw mapError(res.error);
        return (res && res.data) || [];
      }).catch(function (err) { throw mapError(err); });
    },

    /**
     * Stage 5.4 — v3 실시간 구독 통로.
     * 같은 세션(토큰 저장소·갱신)을 쓰는 Supabase 클라이언트를 그대로 돌려줍니다(추가 로그인 없음).
     * v3/server-adapter.js 의 ServerAdapter.createRealtime({ client }) 에 넘겨 follow_requests 만 구독합니다.
     * (INSERT/UPDATE 이벤트는 RLS 로 거르고, DELETE 는 RLS 미적용이라 구독하지 않음 — Stage 5.4)
     */
    realtimeClient: function () {
      return ensureSupabase();
    },

    ensureSessionInfo: function () {
      return ensureSession().then(function (s) {
        return { userId: s.userId, anonymous: s.anonymous, error: s.error };
      });
    },

    /**
     * 이메일 6자리 OTP 인증.
     * · 익명 → 정식 계정 연결(startEmailLink): updateUser({email}) → verifyOtp type 'email_change'.
     *   **현재 세션의 user_id 를 유지**하므로 기존 모임 카드가 그대로 남습니다.
     * · 일반 이메일 로그인(sendEmailCode): signInWithOtp({email}) → verifyOtp type 'email'.
     * · verifyOtp 에 email 이 없으면 GoTrue 가 400 validation_failed 를 돌려주므로 반드시 함께 보냅니다.
     * · 연결 직후에는 액세스 토큰의 is_anonymous 클레임이 늦게 갱신되므로 refreshSession() 을 부릅니다.
     * · v3 서버는 클레임이 아니라 auth.users.is_anonymous 컬럼을 봅니다.
     */
    auth: {
      current: function () {
        return ensureSupabase().then(function (sb) { return sb.auth.getUser(); }).then(function (r) {
          if (r && r.error) throw mapError(r.error);
          var u = (r && r.data && r.data.user) || null;
          return u ? {
            userId: u.id,
            isAnonymous: !!(u.is_anonymous || !u.email),
            email: u.email || null,
            identities: Array.isArray(u.identities) ? u.identities.length : 0
          } : null;
        }).catch(function (err) { throw mapError(err); });
      },
      /**
       * 일반 이메일 로그인 — 6자리 코드를 메일로 받습니다(signInWithOtp).
       * 검증은 verifyEmailCode() 가 type 'email' 로 합니다.
       */
      sendEmailCode: function (email) {
        var addr = String(email || '').trim();
        if (!EMAIL_RE.test(addr)) {
          return Promise.reject(makeError('이메일 주소를 확인해 주세요.', 'invalid_input'));
        }
        return ensureSupabase().then(function (sb) {
          return captchaToken().then(function (tok) {
            if (!tok && captchaEnabled()) {
              throw makeError('보안 확인(CAPTCHA)을 완료하지 못했습니다. 잠시 후 다시 시도해 주세요.', 'captcha_failed');
            }
            var args = { email: addr };
            if (tok) args.options = { captchaToken: tok };
            return sb.auth.signInWithOtp(args);
          });
        }).then(function (r) {
          if (r && r.error) throw r.error;
          writeEmailOtp(addr, 'email');
          return { pending: true, method: 'email_otp', email: addr, type: 'email' };
        }).catch(function (err) { throw mapError(err); });
      },
      /**
       * 익명 → 정식 계정 연결 — 현재 세션을 유지한 채 이메일을 붙입니다(updateUser).
       * 검증은 verifyEmailCode() 가 type 'email_change' 로 합니다.
       */
      startEmailLink: function (email) {
        var addr = String(email || '').trim();
        if (!EMAIL_RE.test(addr)) {
          return Promise.reject(makeError('이메일 주소를 확인해 주세요.', 'invalid_input'));
        }
        return ensureSupabase().then(function (sb) {
          return sb.auth.updateUser({ email: addr });
        }).then(function (r) {
          if (r && r.error) throw r.error;
          writeEmailOtp(addr, 'email_change');
          return { pending: true, method: 'email_otp', email: addr, type: 'email_change' };
        }).catch(function (err) { throw mapError(err); });
      },
      /**
       * 이메일로 받은 6자리 코드를 검증합니다.
       * · verifyOtp 에 email 을 반드시 함께 보냅니다(빠지면 GoTrue 400 validation_failed).
       * · 흐름별 type: 익명→계정 연결 'email_change', 일반 이메일 로그인 'email'.
       * · options(email·type)를 주면 대기 상태보다 그 값을 우선합니다.
       */
      verifyEmailCode: function (code, options) {
        var token = String(code || '').replace(/\s+/g, '');
        if (!/^\d{6}$/.test(token)) {
          return Promise.reject(makeError('6자리 인증 코드를 입력해 주세요.', 'invalid_input'));
        }
        var o = (options && typeof options === 'object') ? options : {};
        var pending = readEmailOtp() || {};
        var email = String(o.email || (typeof options === 'string' ? options : '') || pending.email || '').trim();
        var type = (o.type === 'email' || o.type === 'email_change') ? o.type
          : (pending.type === 'email' ? 'email' : 'email_change');
        if (!email) {
          return Promise.reject(makeError('인증 코드를 다시 요청해 주세요.', 'invalid_input'));
        }
        return ensureSupabase().then(function (sb) {
          return sb.auth.verifyOtp({ email: email, token: token, type: type }).then(function (r) {
            if (r && r.error) throw r.error;
            clearEmailOtp();
            var ns = r && r.data && r.data.session;
            if (ns && ns.user) applySession(ns, false);
            // 연결 직후 클레임 갱신(서버는 컬럼을 보지만, 화면 상태도 맞춥니다).
            return sb.auth.refreshSession().then(function (rr) {
              var s2 = rr && rr.data && rr.data.session;
              if (s2 && s2.user) applySession(s2, false);
              return {
                userId: session.userId,
                isPermanent: session.userId ? session.anonymous === false : false
              };
            });
          });
        }).catch(function (err) { throw mapError(err); });
      },
      refresh: function () {
        return ensureSupabase().then(function (sb) {
          return sb.auth.refreshSession();
        }).then(function (r) {
          if (r && r.error) throw r.error;
          var ns = r && r.data && r.data.session;
          if (ns && ns.user) applySession(ns, false);
          return {
            userId: session.userId,
            isPermanent: session.userId ? !session.anonymous : false
          };
        }).catch(function (err) { throw mapError(err); });
      },
      /**
       * 로그아웃 — 기본은 이 기기만(scope 'local').
       * 2026-12-23 PO 확정: 한 기기 로그아웃이 다른 기기의 세션을 끊지 않습니다.
       * 모든 기기에서 로그아웃은 signOutAll() 또는 signOut({ scope: 'global' }) 로만 실행합니다.
       */
      signOut: function (options) {
        var scope = (options && options.scope === 'global') ? 'global' : 'local';
        return ensureSupabase().then(function (sb) { return sb.auth.signOut({ scope: scope }); }).then(function () {
          session.userId = null;
          session.anonymous = null;
          session.ready = true;
          storeUid('');
          clearAuthResidue();
          return { ok: true, scope: scope };
        }).catch(function (err) { throw mapError(err); });
      },
      /** 모든 기기에서 로그아웃 — 계정 설정에서 확인 절차를 거쳐서만 호출합니다. */
      signOutAll: function () {
        return api.auth.signOut({ scope: 'global' });
      },
      onChange: function (cb) {
        if (typeof cb !== 'function') return function () {};
        ensureSupabase().then(function (sb) {
          sb.auth.onAuthStateChange(function (evt, ns) {
            if (ns && ns.user) applySession(ns, false);
            else if (evt === 'SIGNED_OUT') {
              // Stage 5.5: 다른 탭·다른 기기에서의 전체 로그아웃으로 SIGNED_OUT 이 오면
              //   이 탭의 캐시된 세션도 비웁니다(서버는 이미 세션을 지워 모든 호출을 거부).
              session.userId = null;
              session.anonymous = null;
              session.ready = true;
              storeUid('');
              clearAuthResidue();
            }
            cb(evt, { userId: session.userId, anonymous: session.anonymous });
          });
        }).catch(function () { /* 무시 */ });
        return function () {};
      }
    },

    /**
     * 앱 진입 시 1회. 데모는 저장소만 읽고, Supabase 는 "이미 있는 세션"만 확인합니다.
     * 계정 생성은 create/join/save 때 일어납니다(지연 인증).
     */
    init: function () {
      if (MODE === 'demo') {
        var db = readDB();
        if (demoPurgeExpired(db)) writeDB(db);
        session.ready = true;
        session.userId = demoIdentity();
        return Promise.resolve({ mode: MODE, ok: true, userId: session.userId, lost: false, lazy: true });
      }
      return existingSession().then(function (s) {
        return { mode: MODE, ok: !s.error, userId: s.userId, lost: s.lost, error: s.error, lazy: true };
      });
    },

    /** 초대 토큰을 주소창·히스토리에 오래 남기지 않기 위한 세션 보관. */
    rememberInvite: function (slug, token) {
      if (!slug || !token) return;
      try {
        global.sessionStorage.setItem(INVITE_KEY_PREFIX + slug, token);
      } catch (e) { /* ignore */ }
    },
    rememberedInvite: function (slug) {
      if (!slug) return '';
      try { return global.sessionStorage.getItem(INVITE_KEY_PREFIX + slug) || ''; } catch (e) { return ''; }
    },
    forgetInvite: function (slug) {
      if (!slug) return;
      try { global.sessionStorage.removeItem(INVITE_KEY_PREFIX + slug); } catch (e) { /* ignore */ }
    },

    createGathering: function (input) {
      input = input || {};
      var title = sanitizeText(input.title, LIMITS.gatheringTitle) || '새 모임';
      var region = sanitizeText(input.defaultRegion || '', LIMITS.region);
      var maxMembers = Math.min(Math.max(Number(input.maxMembers) || 30, 2), LIMITS.membersMax);

      if (MODE === 'demo') {
        var me = demoIdentity();
        var db = readDB();
        if (!input.adultConfirmed) {
          return Promise.reject(makeError('만 19세 이상 자기확인이 필요합니다.', 'adult_required', { hint: 'adult_required' }));
        }
        try { demoRateCheck(db, 'user:' + me, 'create_gathering', LIMITS.gatheringsPerDay, 24 * 3600e3); }
        catch (err) { return Promise.reject(err); }
        var slug = randomSlug(8);
        var guard = 0;
        while (db.gatherings[slug] && guard++ < 50) slug = randomSlug(8);
        var tok = token();
        var g = {
          id: 'g_' + uid().slice(0, 8),
          slug: slug,
          title: title,
          default_region: region,
          owner_id: me,
          status: 'active',
          max_members: maxMembers,
          expires_at: new Date(Date.now() + 30 * 864e5).toISOString(),
          created_at: nowIso(),
          updated_at: nowIso(),
          members: [me],
          roles: {},
          consent: {},          // 방장도 첫 카드 저장 때 명시적으로 동의합니다.
          bans: {},
          invite: { token: tok, rotated_at: null }
        };
        g.roles[me] = 'host';
        demoSetConsent(g, me, { shared: false, adult: true });
        db.gatherings[slug] = g;
        writeDB(db);
        var gc = demoConsent(g, me);
        return Promise.resolve(toGathering(Object.assign({
          role: 'host', invite_token: tok,
          adult_confirmed: gc.adult, adult_policy_version: ADULT_POLICY_VERSION
        }, g), { withToken: true }));
      }

      return ensureSupabase().then(function (sb) {
        return ensureSession().then(function (s) {
          requireUid(s);
          return rpc(sb, 'tastecard_create_gathering', {
            p_title: title,
            p_default_region: region,
            p_max_members: maxMembers,
            p_adult_confirmed: !!input.adultConfirmed
          });
        }).then(function (data) { return toGathering(data, { withToken: true }); });
      });
    },

    /** 멤버만 조회됩니다(RLS). 토큰은 돌려주지 않습니다. */
    getGathering: function (slug, opts) {
      var strict = !!(opts && opts.strict);
      if (!slug) return Promise.resolve(null);
      if (MODE === 'demo') {
        var db = readDB();
        if (demoPurgeExpired(db)) writeDB(db);
        var g = db.gatherings[slug];
        if (!g) return Promise.resolve(null);
        var me = demoIdentity();
        if (!demoMember(g, me)) return Promise.resolve(null);
        return Promise.resolve(toGathering(Object.assign({ role: (g.roles || {})[me] || (g.owner_id === me ? 'host' : 'guest') }, g)));
      }
      // 지연 인증: 이미 있는 세션만 사용합니다(새 익명 계정을 만들지 않음).
      return existingSession().then(function (s) {
        if (!s.userId) return null;
        return ensureSupabase().then(function (sb) {
          return sb.from('gatherings')
            .select('id,slug,title,default_region,owner_id,status,max_members,expires_at,created_at,updated_at')
            .eq('slug', slug).limit(1)
            .then(function (res) {
              if (res.error) throw mapError(res.error);
              return (res.data && res.data[0]) ? toGathering(res.data[0]) : null;
            });
        });
      }).catch(function (err) {
        if (strict) throw err;
        if (global.console) console.warn('[TasteCard] getGathering', err);
        return null;
      });
    },

    /**
     * 초대받은 사람이 입장 전에 보는 모임 정보 — 멤버가 되지 않고, 계정도 만들지 않습니다.
     * 토큰이 맞아야만 제목·정원·참여 인원을 돌려줍니다.
     */
    previewGathering: function (slug, inviteToken) {
      var s = sanitizeText(slug, 40).toLowerCase();
      var t = sanitizeText(inviteToken || '', 80);
      if (!s) return Promise.reject(makeError('초대 링크가 올바르지 않습니다.', 'invalid_link', { hint: 'invalid_link' }));
      if (MODE === 'demo') {
        var db = readDB();
        if (demoPurgeExpired(db)) writeDB(db);
        var g = db.gatherings[s];
        if (!g) return Promise.reject(makeError('모임방을 찾을 수 없습니다.', 'not_found', { hint: 'not_found' }));
        if (demoBanned(g, demoIdentity())) {
          return Promise.reject(makeError('해당 모임방에서 내보내진 사용자는 재입장할 수 없습니다.', 'member_banned', { hint: 'member_banned' }));
        }
        if (!t || t !== (g.invite && g.invite.token)) {
          return Promise.reject(makeError('초대 코드가 올바르지 않습니다. 링크를 다시 확인해 주세요.', 'invalid_token', { hint: 'invalid_token' }));
        }
        var out = toGathering(g);
        out.member_count = (g.members || []).length;
        out.needs_join = true;
        return Promise.resolve(out);
      }
      return ensureSupabase().then(function (sb) {
        return rpc(sb, 'tastecard_preview_gathering', { p_slug: s, p_invite_token: t });
      }).then(function (row) {
        if (!row) throw makeError('모임방을 찾을 수 없습니다.', 'not_found', { hint: 'not_found' });
        var g = toGathering(row);
        g.member_count = row.member_count || 0;
        g.needs_join = true;
        return g;
      });
    },

    /** 입장 시도 1단계 — 별도 트랜잭션으로 기록됩니다. */
    beginJoinAttempt: function (slug) {
      var s = sanitizeText(slug, 40).toLowerCase();
      if (!s) return Promise.reject(makeError('초대 링크가 올바르지 않습니다.', 'invalid_link', { hint: 'invalid_link' }));
      if (MODE === 'demo') {
        var me = demoIdentity();
        var db = readDB();
        try {
          demoRateCheck(db, 'user:' + me, 'join_attempt', LIMITS.joinAttemptsPer10Min, 10 * 60e3);
          demoRateCheck(db, 'slug:' + s, 'join_attempt', 40, 10 * 60e3);
        } catch (err) { return Promise.reject(err); }
        db.attempts = (db.attempts || []).filter(function (a) { return Date.now() - a.at < 2 * 864e5; });
        var attempt = { id: 'a_' + uid(), user: me, slug: s, at: Date.now(), used_at: null, result: 'pending' };
        db.attempts.push(attempt);
        writeDB(db);
        return Promise.resolve({ attempt_id: attempt.id, expires_at: new Date(attempt.at + 5 * 60e3).toISOString() });
      }
      return ensureSupabase().then(function (sb) {
        return ensureSession().then(function (sess) {
          requireUid(sess);
          return rpc(sb, 'tastecard_begin_join_attempt', { p_slug: s });
        });
      });
    },

    /**
     * 초대 토큰으로 입장. opts = { shared, contact, allergy } 또는 boolean.
     * 신규 입장은 beginJoinAttempt 를 먼저 호출해 시도 기록을 남깁니다.
     */
    joinGathering: function (slug, inviteToken, opts) {
      var s = sanitizeText(slug, 40).toLowerCase();
      var t = sanitizeText(inviteToken || '', 80);
      var want = consentPatch(opts);
      if (!s) return Promise.reject(makeError('초대 링크가 올바르지 않습니다.', 'invalid_link', { hint: 'invalid_link' }));

      if (MODE === 'demo') {
        var me = demoIdentity();
        var db = readDB();
        if (demoPurgeExpired(db)) writeDB(db);
        var g = db.gatherings[s];
        if (!g) return Promise.reject(makeError('모임방을 찾을 수 없습니다.', 'not_found', { hint: 'not_found' }));

        if (!demoMember(g, me)) {
          if (g.status !== 'active') {
            return Promise.reject(makeError('종료된 모임방입니다.', 'gathering_closed', { hint: 'gathering_closed' }));
          }
          if (demoExpired(g)) {
            return Promise.reject(makeError('만료된 모임방입니다.', 'gathering_expired', { hint: 'gathering_expired' }));
          }
          if (demoBanned(g, me)) {
            return Promise.reject(makeError('해당 모임방에서 내보내진 사용자는 재입장할 수 없습니다.', 'member_banned', { hint: 'member_banned' }));
          }
          if (!t || t !== (g.invite && g.invite.token)) {
            return Promise.reject(makeError('초대 코드가 올바르지 않습니다. 링크를 다시 확인해 주세요.', 'invalid_token', { hint: 'invalid_token' }));
          }
          if ((g.members || []).length >= (g.max_members || 30)) {
            return Promise.reject(makeError('모임방 정원이 가득 찼습니다.', 'gathering_full', { hint: 'gathering_full' }));
          }
          // 서버와 같이 시도 기록을 먼저 남깁니다.
          try {
            demoRateCheck(db, 'user:' + me, 'join_attempt', LIMITS.joinAttemptsPer10Min, 10 * 60e3);
            demoRateCheck(db, 'slug:' + s, 'join_attempt', 40, 10 * 60e3);
            demoRateCheck(db, 'user:' + me, 'join_gathering', 20, 3600e3);
          } catch (err) { return Promise.reject(err); }
          if (want.adult !== true) {
            return Promise.reject(makeError('만 19세 이상 자기확인이 필요합니다.', 'adult_required', { hint: 'adult_required' }));
          }
          var attempt = { id: 'a_' + uid(), user: me, slug: s, at: Date.now(), used_at: Date.now(), result: 'demo' };
          db.attempts = (db.attempts || []).filter(function (a) { return Date.now() - a.at < 2 * 864e5; });
          db.attempts.push(attempt);

          if (want.shared !== true) {
            writeDB(db);
            return Promise.reject(makeError('개인정보 모임방 내 공유 동의가 필요합니다.', 'consent_required', { hint: 'consent_required' }));
          }

          g.members = (g.members || []).concat([me]);
          g.roles = g.roles || {};
          g.roles[me] = 'guest';
          try {
            demoSetConsent(g, me, {
              shared: !!want.shared, contact: !!want.contact,
              allergyCollect: !!want.allergyCollect, allergyShare: !!want.allergyShare,
              adult: true
            });
          } catch (err) { return Promise.reject(err); }
          db.gatherings[s] = g;
          writeDB(db);
        } else {
          // 재동의 / 공유 범위 변경
          var cur = demoConsent(g, me);
          var nextShared = want.shared === undefined ? cur.shared : want.shared;
          var nextContact = want.contact === undefined ? cur.contact : want.contact;
          var nextCollect = want.allergyCollect === undefined ? cur.allergyCollect : want.allergyCollect;
          var nextAllergy = want.allergyShare === undefined ? cur.allergyShare : want.allergyShare;
          if ((nextShared && !cur.shared) || (nextContact && !cur.contact) || (nextCollect && !cur.allergyCollect) || (nextAllergy && !cur.allergyShare)) {
            if (!demoWritable(g)) {
              return Promise.reject(makeError('종료되었거나 만료된 모임방에서는 공유 범위를 넓힐 수 없습니다.', 'gathering_closed', { hint: 'gathering_closed' }));
            }
          }
          try {
            demoSetConsent(g, me, {
              shared: nextShared, contact: nextContact,
              allergyCollect: nextCollect, allergyShare: nextAllergy,
              adult: want.adult
            });
          } catch (err) { return Promise.reject(err); }
          if (!demoRawConsent(g, me).allergyCollect) {
            (db.cards[g.id] || []).forEach(function (c2) {
              if ((c2.owner_id || c2.client_id) === me) { c2.allergies = []; c2.allergy_none = false; }
            });
          }
          writeDB(db);
        }
        var c = demoConsent(g, me);
        var role = (g.roles && g.roles[me]) || (g.owner_id === me ? 'host' : 'guest');
        return Promise.resolve(toGathering(Object.assign({
          role: role, consent_shared: c.shared, consent_contact: c.contact,
          consent_allergy: c.allergy, allergy_collect_consent: c.allergyCollect,
          allergy_share_consent: c.allergyShare, adult_confirmed: c.adult
        }, g)));
      }

      return ensureSupabase().then(function (sb) {
        return ensureSession().then(function (sess) {
          requireUid(sess);
          return rpc(sb, 'tastecard_begin_join_attempt', { p_slug: s });
        }).then(function (attempt) {
          return rpc(sb, 'tastecard_join_gathering', {
            p_slug: s,
            p_invite_token: t,
            p_consent: !!want.shared,
            p_contact_consent: want.contact === undefined ? null : !!want.contact,
            p_allergy_consent: want.allergyShare === undefined ? null : !!want.allergyShare,
            p_allergy_collect: want.allergyCollect === undefined ? null : !!want.allergyCollect,
            p_attempt_id: attempt ? attempt.attempt_id : null,
            p_adult_confirmed: want.adult === true
          });
        }).then(function (data) {
          // 주소창에서는 토큰을 지우지만, 이 탭의 새로고침을 위해 sessionStorage 에는 남겨 둡니다.
          return toGathering(data);
        });
      });
    },

    listCards: function (gatheringId) {
      if (!gatheringId) return Promise.resolve([]);
      if (MODE === 'demo') {
        var db = readDB();
        if (demoPurgeExpired(db)) writeDB(db);
        var g = demoFindById(db, gatheringId);
        var me = demoIdentity();
        if (!g || !demoMember(g, me)) return Promise.resolve([]);
        var rows = (db.cards[gatheringId] || []).slice();
        rows.sort(function (a, b) { return String(a.created_at).localeCompare(String(b.created_at)); });
        return Promise.resolve(rows.filter(function (row) {
          var owner = row.owner_id || row.client_id;
          return owner === me || demoConsent(g, owner).shared;
        }).map(function (row) {
          var owner = row.owner_id || row.client_id;
          var own = owner === me;
          var c = demoConsent(g, owner);
          var copy = Object.assign({}, row);
          copy.owner_consent_shared = c.shared;
          copy.owner_consent_contact = c.contact;
          copy.owner_consent_allergy = c.allergy;
          copy.owner_consent_allergy_collect = c.allergyCollect;
          copy.owner_consent_allergy_share = c.allergyShare;
          copy.contact_shared = own || c.contact;
          copy.allergy_shared = own || c.allergy;
          if (!copy.contact_shared) copy.contact = '';
          if (!copy.allergy_shared) {
            copy.allergies = [];
            copy.allergy_none = false;
            copy.allergy_state = own ? (copy.allergy_state || 'unset') : 'private';
            if (!own) copy.allergy_state = 'private';
          }
          else copy.allergy_state = row.allergy_none ? 'none' : ((row.allergies || []).length ? 'listed' : 'unset');
          copy.redacted = !own;
          return toCard(copy);
        }));
      }
      return ensureSupabase().then(function (sb) {
        return sb.from('cards_view').select('*').eq('gathering_id', gatheringId)
          .order('created_at', { ascending: true })
          .then(function (res) {
            if (res.error) throw mapError(res.error);
            return (res.data || []).map(toCard);
          });
      });
    },

    /**
     * 내 카드 저장.
     * opts.consent = 기본 명함 공유 / opts.contactConsent / opts.allergyConsent.
     * 연락처·알레르기 동의를 주지 않으면 서버는 기존 값을 유지합니다.
     */
    saveCard: function (gatheringId, card, opts) {
      opts = opts || {};
      var consent = !!(opts.consent);
      var contactConsent = opts.contactConsent === undefined ? undefined : !!opts.contactConsent;
      // v2.4: allergyConsent 는 '모임 내 공유'의 옛 이름입니다.
      var allergyShareOpt = opts.allergyShareConsent !== undefined ? !!opts.allergyShareConsent
        : (opts.allergyConsent === undefined ? undefined : !!opts.allergyConsent);
      var allergyCollectOpt = opts.allergyCollectConsent === undefined ? undefined : !!opts.allergyCollectConsent;
      var norm = normalizeCard(card);
      var invalid = validateCard(norm);
      if (invalid) return Promise.reject(makeError(invalid, 'invalid'));

      if (MODE === 'demo') {
        var me = demoIdentity();
        var db = readDB();
        if (demoPurgeExpired(db)) writeDB(db);
        var g = demoFindById(db, gatheringId);
        if (!g) return Promise.reject(makeError('모임방을 찾을 수 없습니다.', 'not_found', { hint: 'not_found' }));
        if (!demoMember(g, me)) {
          return Promise.reject(makeError('모임방에 참여한 사람만 카드를 남길 수 있습니다.', 'not_member', { hint: 'not_member' }));
        }
        if (g.status !== 'active') {
          return Promise.reject(makeError('종료된 모임방입니다. 카드를 수정할 수 없습니다.', 'gathering_closed', { hint: 'gathering_closed' }));
        }
        if (demoExpired(g)) {
          return Promise.reject(makeError('만료된 모임방입니다.', 'gathering_expired', { hint: 'gathering_expired' }));
        }
        var cur = demoConsent(g, me);
        if (!cur.shared) {
          if (!consent) {
            return Promise.reject(makeError('기본 명함 공유 동의가 필요합니다', 'consent_required', { hint: 'consent_required' }));
          }
          cur.shared = true;
        }
        var nextCollect = allergyCollectOpt === undefined
          ? (allergyShareOpt === undefined ? cur.allergyCollect : (allergyShareOpt ? true : cur.allergyCollect))
          : allergyCollectOpt;
        var nextShare = allergyShareOpt === undefined ? cur.allergyShare : allergyShareOpt;
        if (nextShare && !nextCollect) {
          return Promise.reject(makeError('알레르기 수집·이용 동의 없이 모임 내 공유 동의만 켤 수 없습니다', 'allergy_consent_invalid', { hint: 'allergy_consent_invalid' }));
        }
        if (!nextCollect) nextShare = false;
        try { demoRateCheck(db, 'user:' + me, 'save_card', LIMITS.cardsPerMinute, 60e3); }
        catch (err) { return Promise.reject(err); }

        try {
          demoSetConsent(g, me, {
            shared: true,
            contact: contactConsent === undefined ? cur.contact : contactConsent,
            allergyCollect: nextCollect,
            allergyShare: nextShare
          });
        } catch (err) { return Promise.reject(err); }

        var list = db.cards[gatheringId] || [];
        var existing = null;
        for (var i = 0; i < list.length; i++) {
          if ((list[i].owner_id || list[i].client_id) === me) { existing = list[i]; break; }
        }
        var row;
        if (existing) {
          row = Object.assign({}, existing, norm, { owner_id: me, updated_at: nowIso() });
          list[list.indexOf(existing)] = row;
        } else {
          row = Object.assign({}, norm, {
            id: 'c_' + uid().slice(0, 8),
            gathering_id: gatheringId,
            owner_id: me,
            schema_version: 2,
            created_at: nowIso(),
            updated_at: nowIso()
          });
          list.push(row);
        }
        // v2.4: 수집 동의가 없으면 알레르기(와 '없음' 플래그)를 저장하지 않습니다.
        if (!nextCollect) {
          row.allergies = [];
          row.allergy_none = false;
        }
        db.cards[gatheringId] = list;

        // v2.4: 카드가 처음 만들어질 때 삭제 코드를 만들어 '한 번만' 돌려줍니다.
        //   데모도 원문을 저장하지 않고 salt + SHA-256 해시만 보관합니다.
        var newCode = null;
        db.deletionCodes = db.deletionCodes || {};
        if (!existing && !db.deletionCodes[row.id]) {
          var salt = uid().replace(/-/g, '');
          var code = demoNewCode();
          db.deletionCodes[row.id] = { gatheringId: gatheringId, salt: salt, at: nowIso(), hash: null };
          newCode = code;
          var capturedRowId = row.id;
          var capturedSalt = salt;
          writeDB(db);
          return demoHashCode(code, salt).then(function (hash) {
            var again = readDB();
            again.deletionCodes = again.deletionCodes || {};
            again.deletionCodes[capturedRowId] = { gatheringId: gatheringId, salt: capturedSalt, at: nowIso(), hash: hash };
            writeDB(again);
            var cc2 = demoConsent(g, me);
            var made = toCard(Object.assign({}, row, {
              owner_consent_shared: cc2.shared,
              owner_consent_contact: cc2.contact,
              owner_consent_allergy: cc2.allergy,
              owner_consent_allergy_collect: cc2.allergyCollect,
              owner_consent_allergy_share: cc2.allergyShare,
              contact_shared: true,
              allergy_shared: cc2.allergyShare,
              allergy_state: row.allergy_none ? 'none' : ((row.allergies || []).length ? 'listed' : 'unset')
            }));
            made.deletionCode = newCode;
            return made;
          });
        }
        writeDB(db);
        var cc = demoConsent(g, me);
        var plain = toCard(Object.assign({}, row, {
          owner_consent_shared: cc.shared,
          owner_consent_contact: cc.contact,
          owner_consent_allergy: cc.allergy,
          owner_consent_allergy_collect: cc.allergyCollect,
          owner_consent_allergy_share: cc.allergyShare,
          contact_shared: true,
          allergy_shared: cc.allergyShare,
          allergy_state: row.allergy_none ? 'none' : ((row.allergies || []).length ? 'listed' : 'unset')
        }));
        plain.deletionCode = null;
        return Promise.resolve(plain);
      }

      return ensureSupabase().then(function (sb) {
        return ensureSession().then(function (sess) {
          requireUid(sess);
          var payload = {
            name_ko: norm.name_ko,
            name_en: norm.name_en,
            likes: norm.likes,
            avoids: norm.avoids,
            notes: norm.notes,
            into: norm.into,
            regions: norm.regions,
            drink_preferences: norm.drink_preferences,
            no_alcohol: norm.no_alcohol,
            allergies: norm.allergies,
            allergy_none: norm.allergy_none,
            role: norm.role,
            contact: norm.contact,
            theme: norm.theme
          };
          return rpc(sb, 'tastecard_save_card', {
            p_gathering: gatheringId,
            p_payload: payload,
            p_consent: consent,
            p_contact_consent: contactConsent === undefined ? null : contactConsent,
            p_allergy_consent: allergyShareOpt === undefined ? null : allergyShareOpt,
            p_allergy_collect: allergyCollectOpt === undefined ? null : allergyCollectOpt
          });
        }).then(function (data) {
          var out = toCard(data);
          // v2.4: 서버가 코드를 새로 만들었을 때만 한 번 내려옵니다.
          out.deletionCode = (data && data.deletion_code) || null;
          return out;
        });
      });
    },

    deleteCard: function (gatheringId, cardId) {
      if (MODE === 'demo') {
        var me = demoIdentity();
        var db = readDB();
        var list = db.cards[gatheringId] || [];
        var target = null;
        for (var i = 0; i < list.length; i++) if (list[i].id === cardId) target = list[i];
        if (!target) return Promise.resolve(false);
        if ((target.owner_id || target.client_id) !== me) {
          return Promise.reject(makeError('다른 사람의 카드는 삭제할 수 없습니다.', 'not_owner'));
        }
        db.cards[gatheringId] = list.filter(function (c) { return c.id !== cardId; });
        if (db.deletionCodes) delete db.deletionCodes[cardId];
        writeDB(db);
        return Promise.resolve(true);
      }
      return ensureSupabase().then(function (sb) {
        return ensureSession().then(function (sess) {
          requireUid(sess);
          return rpc(sb, 'tastecard_delete_card', { p_id: cardId });
        }).then(function (ok) { return !!ok; });
      });
    },

    /* ------------------------------------------------------------------
       v2.4 삭제 코드 — 익명 세션을 잃어도 (모임 주소 + 코드)로 내 카드를 지웁니다.
       코드 원문은 이 브라우저에만(사용자가 저장한 경우) 남고, 서버에는 해시만 있습니다.
       ------------------------------------------------------------------ */
    beginDeleteAttempt: function (slug) {
      var s = sanitizeText(slug, 40).toLowerCase();
      if (!s) return Promise.reject(makeError('모임 주소를 입력해 주세요.', 'invalid_link', { hint: 'invalid_link' }));
      if (MODE === 'demo') {
        var db = readDB();
        try { demoRateCheck(db, 'slug:' + s, 'delete_code', 10, 3600e3); }
        catch (err) { return Promise.reject(err); }
        db.deleteAttempts = (db.deleteAttempts || []).filter(function (a) { return Date.now() - a.at < 2 * 864e5; });
        var attempt = { id: 'd_' + uid(), slug: s, at: Date.now(), used_at: null };
        db.deleteAttempts.push(attempt);
        writeDB(db);
        return Promise.resolve({ attempt_id: attempt.id, expires_at: new Date(attempt.at + 5 * 60e3).toISOString() });
      }
      // 익명 세션이 없어도 됩니다 — 새 익명 계정을 만들지 않고 anon 키로 호출합니다.
      return ensureSupabase().then(function (sb) {
        return rpc(sb, 'tastecard_begin_delete_attempt', { p_slug: s });
      });
    },

    deleteCardByCode: function (slug, code) {
      var s = sanitizeText(slug, 40).toLowerCase();
      var c = sanitizeText(code || '', 40).toLowerCase();
      if (!s) return Promise.reject(makeError('모임 주소를 입력해 주세요.', 'invalid_link', { hint: 'invalid_link' }));
      if (!c) return Promise.reject(makeError('삭제 코드를 입력해 주세요.', 'code_invalid', { hint: 'code_invalid' }));

      if (MODE === 'demo') {
        var db0 = readDB();
        var g0 = db0.gatherings[s];
        if (!g0) return Promise.reject(makeError('모임방을 찾을 수 없습니다.', 'not_found', { hint: 'not_found' }));
        // 서버와 같은 2단계: 시도 등록(제한 기록) → 코드 확인·삭제
        return api.beginDeleteAttempt(s).then(function () {
        var db = readDB();
        var g = db.gatherings[s];
        var attempt = null;
        (db.deleteAttempts || []).forEach(function (a) {
          if (!attempt && a.slug === s && !a.used_at && Date.now() - a.at < 5 * 60e3) attempt = a;
        });
        if (!attempt) return Promise.reject(makeError('삭제 요청을 먼저 등록해야 합니다.', 'delete_attempt_required', { hint: 'delete_attempt_required' }));
        attempt.used_at = Date.now();
        var entries = Object.keys(db.deletionCodes || {}).filter(function (cardId) {
          return db.deletionCodes[cardId].gatheringId === g.id;
        });
        var settled = Promise.resolve(null);
        entries.forEach(function (cardId) {
          settled = settled.then(function (hit) {
            if (hit) return hit;
            var rec = db.deletionCodes[cardId];
            return demoHashCode(c, rec.salt).then(function (h) {
              return h === rec.hash ? cardId : null;
            });
          });
        });
        return settled.then(function (cardId) {
          writeDB(db);
          if (!cardId) throw makeError('삭제 코드가 올바르지 않습니다.', 'code_invalid', { hint: 'code_invalid' });
          var cards = db.cards[g.id] || [];
          var owned = cards.filter(function (x) { return x.id === cardId; })[0];
          var owner = owned ? (owned.owner_id || owned.client_id) : null;
          db.cards[g.id] = cards.filter(function (x) { return x.id !== cardId; });
          delete db.deletionCodes[cardId];
          if (owner && g.consent && g.consent[owner]) {
            g.consent[owner].shared = false;
            g.consent[owner].contact = false;
            g.consent[owner].allergyCollect = false;
            g.consent[owner].allergyShare = false;
            g.consent[owner].allergy = false;
          }
          writeDB(db);
          return { deleted: true, gathering_id: g.id, slug: g.slug, cards_deleted: 1, sensitive_deleted: 1, code_invalidated: true };
        });
        });
      }

      return ensureSupabase().then(function (sb) {
        return rpc(sb, 'tastecard_begin_delete_attempt', { p_slug: s }).then(function (att) {
          if (!att || !att.attempt_id) throw makeError('삭제 요청을 등록하지 못했습니다.', 'invalid_attempt', { hint: 'invalid_attempt' });
          return rpc(sb, 'tastecard_delete_card_with_code', {
            p_slug: s,
            p_code: c,
            p_attempt_id: att.attempt_id
          });
        });
      });
    },

    rotateDeletionCode: function (gatheringId) {
      if (MODE === 'demo') {
        var db = readDB();
        var g = demoFindById(db, gatheringId);
        var me = demoIdentity();
        if (!g) return Promise.reject(makeError('모임방을 찾을 수 없습니다.', 'not_found', { hint: 'not_found' }));
        var mine = (db.cards[gatheringId] || []).filter(function (x) { return (x.owner_id || x.client_id) === me; })[0];
        if (!mine) return Promise.reject(makeError('모임방에 저장된 내 카드가 없습니다.', 'card_not_found', { hint: 'card_not_found' }));
        var code = demoNewCode();
        var salt = uid().replace(/-/g, '');
        db.deletionCodes = db.deletionCodes || {};
        db.deletionCodes[mine.id] = { gatheringId: gatheringId, salt: salt, at: nowIso(), hash: null };
        writeDB(db);
        return demoHashCode(code, salt).then(function (h) {
          var again = readDB();
          again.deletionCodes[mine.id].hash = h;
          writeDB(again);
          return { gathering_id: gatheringId, deletion_code: code };
        });
      }
      return ensureSupabase().then(function (sb) {
        return ensureSession().then(function (sess) {
          requireUid(sess);
          return rpc(sb, 'tastecard_rotate_deletion_code', { p_gathering: gatheringId });
        });
      });
    },

    /** 이 브라우저에 저장해 둔 삭제 코드(사용자가 직접 보관한 경우에만 존재). */
    storedDeletionCodes: function () {
      try {
        return JSON.parse(global.localStorage.getItem('tastecard.deletionCodes.v1') || '{}') || {};
      } catch (e) { return {}; }
    },

    saveDeletionCode: function (gatheringId, slug, code) {
      if (!gatheringId || !code) return null;
      try {
        var all = api.storedDeletionCodes();
        all[gatheringId] = { slug: slug || '', code: code, at: nowIso() };
        global.localStorage.setItem('tastecard.deletionCodes.v1', JSON.stringify(all));
      } catch (e) { /* ignore */ }
      return code;
    },

    forgetDeletionCode: function (gatheringId) {
      try {
        var all = api.storedDeletionCodes();
        delete all[gatheringId];
        global.localStorage.setItem('tastecard.deletionCodes.v1', JSON.stringify(all));
      } catch (e) { /* ignore */ }
    },

    /**
     * 공유 범위 변경. patch = { card, contact, allergy } (각 boolean, 생략 가능).
     * 카드 공유를 끄면 연락처·알레르기도 함께 꺼집니다.
     */
    setConsent: function (gatheringId, patch) {
      patch = patch || {};
      if (MODE === 'demo') {
        var me = demoIdentity();
        var db = readDB();
        var g = demoFindById(db, gatheringId);
        if (!g) return Promise.reject(makeError('모임방을 찾을 수 없습니다.', 'not_found', { hint: 'not_found' }));
        if (!demoMember(g, me)) {
          return Promise.reject(makeError('모임방에 참여한 사람만 동의를 관리할 수 있습니다.', 'not_member', { hint: 'not_member' }));
        }
        var cur = demoConsent(g, me);
        var nextShare = patch.allergyShare !== undefined ? !!patch.allergyShare
          : (patch.allergy === undefined ? cur.allergyShare : !!patch.allergy);
        var nextCollect = patch.allergyCollect === undefined ? cur.allergyCollect : !!patch.allergyCollect;
        var next = {
          shared: patch.card === undefined ? cur.shared : !!patch.card,
          contact: patch.contact === undefined ? cur.contact : !!patch.contact,
          allergyCollect: nextCollect,
          allergyShare: nextShare
        };
        if ((next.shared && !cur.shared) || (next.contact && !cur.contact) || (nextCollect && !cur.allergyCollect) || (nextShare && !cur.allergyShare)) {
          if (!demoWritable(g)) {
            return Promise.reject(makeError('종료되었거나 만료된 모임방에서는 공유 범위를 넓힐 수 없습니다.', 'gathering_closed', { hint: 'gathering_closed' }));
          }
        }
        try { demoSetConsent(g, me, next); }
        catch (err) { return Promise.reject(err); }
        var removed = 0;
        if (!demoRawConsent(g, me).allergyCollect) {
          (db.cards[gatheringId] || []).forEach(function (c2) {
            if ((c2.owner_id || c2.client_id) === me && ((c2.allergies || []).length || c2.allergy_none)) {
              c2.allergies = [];
              c2.allergy_none = false;
              removed += 1;
            }
          });
        }
        writeDB(db);
        var c = demoConsent(g, me);
        return Promise.resolve({
          gathering_id: gatheringId,
          consent_shared: c.shared,
          consent_contact: c.contact,
          consent_allergy: c.allergy,
          allergy_collect_consent: c.allergyCollect,
          allergy_share_consent: c.allergyShare,
          allergy_deleted: removed,
          policy_version: CONSENT_VERSION
        });
      }
      return ensureSupabase().then(function (sb) {
        return ensureSession().then(function (sess) {
          requireUid(sess);
          var sharePatch = patch.allergyShare !== undefined ? patch.allergyShare : patch.allergy;
          return rpc(sb, 'tastecard_set_consent', {
            p_gathering: gatheringId,
            p_card: patch.card === undefined ? null : !!patch.card,
            p_contact: patch.contact === undefined ? null : !!patch.contact,
            p_allergy: sharePatch === undefined ? null : !!sharePatch,
            p_allergy_collect: patch.allergyCollect === undefined ? null : !!patch.allergyCollect
          });
        });
      });
    },

    /** 모든 공유 범위 철회(호환 API). */
    revokeConsent: function (gatheringId) {
      if (MODE === 'demo') {
        return api.setConsent(gatheringId, { card: false, contact: false, allergyCollect: false, allergyShare: false }).then(function (out) {
          return Object.assign({}, out, { consent_shared: false, revoked_at: nowIso() });
        });
      }
      return ensureSupabase().then(function (sb) {
        return ensureSession().then(function (sess) {
          requireUid(sess);
          return rpc(sb, 'tastecard_revoke_consent', { p_gathering: gatheringId });
        });
      });
    },

    /** 방장: 초대 토큰 조회 (일반 참석자에게는 서버가 거부). */
    getInviteToken: function (gatheringId) {
      if (!gatheringId) return Promise.reject(makeError('모임방을 찾을 수 없습니다.', 'not_found', { hint: 'not_found' }));
      if (MODE === 'demo') {
        var me = demoIdentity();
        var db = readDB();
        var g = demoFindById(db, gatheringId);
        if (!g) return Promise.reject(makeError('모임방을 찾을 수 없습니다.', 'not_found', { hint: 'not_found' }));
        if (g.owner_id !== me) return Promise.reject(makeError('방장만 초대 링크를 볼 수 있습니다.', 'not_host', { hint: 'not_host' }));
        return Promise.resolve({ id: g.id, slug: g.slug, invite_token: (g.invite && g.invite.token) || '' });
      }
      return ensureSupabase().then(function (sb) {
        return ensureSession().then(function (sess) {
          requireUid(sess);
          return rpc(sb, 'tastecard_get_invite_token', { p_gathering: gatheringId });
        });
      });
    },

    /** 방장: 초대 토큰 재발급 (기존 링크 무효화) */
    rotateInviteToken: function (gatheringId) {
      if (MODE === 'demo') {
        var me = demoIdentity();
        var db = readDB();
        var g = demoFindById(db, gatheringId);
        if (!g) return Promise.reject(makeError('모임방을 찾을 수 없습니다.', 'not_found', { hint: 'not_found' }));
        if (g.owner_id !== me) {
          return Promise.reject(makeError('방장만 초대 링크를 재발급할 수 있습니다.', 'not_host', { hint: 'not_host' }));
        }
        if (!demoWritable(g)) {
          return Promise.reject(makeError('종료되었거나 만료된 모임방은 초대 링크를 재발급할 수 없습니다.', 'gathering_closed', { hint: 'gathering_closed' }));
        }
        g.invite = { token: token(), rotated_at: nowIso() };
        g.updated_at = nowIso();
        writeDB(db);
        return Promise.resolve(toGathering(Object.assign({ role: 'host', invite_token: g.invite.token }, g), { withToken: true }));
      }
      return ensureSupabase().then(function (sb) {
        return ensureSession().then(function (sess) {
          requireUid(sess);
          return rpc(sb, 'tastecard_rotate_invite_token', { p_gathering: gatheringId });
        }).then(function (data) {
          // 서버는 새 토큰 정보만 담은 부분 결과를 돌려줍니다. 모임 전체(toGathering)로 감싸면
          // 없던 필드(title, owner_id …)가 기본값으로 채워져 화면 상태를 덮어쓰게 됩니다.
          var row = data || {};
          return {
            id: row.id || gatheringId,
            slug: row.slug || '',
            invite_token: row.invite_token || '',
            updated_at: row.updated_at || null
          };
        });
      });
    },

    /** 방장: 참석자 내보내기 (영구 차단 + 초대 토큰 재발급) */
    kickMember: function (gatheringId, targetUserId) {
      if (!targetUserId) return Promise.reject(makeError('내보낼 참석자를 찾지 못했습니다.', 'invalid'));
      if (MODE === 'demo') {
        var me = demoIdentity();
        var db = readDB();
        var g = demoFindById(db, gatheringId);
        if (!g) return Promise.reject(makeError('모임방을 찾을 수 없습니다.', 'not_found', { hint: 'not_found' }));
        if (g.owner_id !== me) {
          return Promise.reject(makeError('방장만 참석자를 내보낼 수 있습니다.', 'not_host', { hint: 'not_host' }));
        }
        if (targetUserId === me) {
          return Promise.reject(makeError('방장은 내보낼 수 없습니다. 모임을 종료하거나 삭제해 주세요.', 'cannot_kick_host', { hint: 'cannot_kick_host' }));
        }
        if ((g.members || []).indexOf(targetUserId) < 0) {
          return Promise.reject(makeError('모임방에 없는 참석자입니다.', 'target_not_member', { hint: 'target_not_member' }));
        }
        g.members = (g.members || []).filter(function (id) { return id !== targetUserId; });
        if (g.consent) delete g.consent[targetUserId];
        if (g.roles) delete g.roles[targetUserId];
        g.bans = g.bans || {};
        if (!g.bans[targetUserId]) g.bans[targetUserId] = { banned_at: nowIso(), banned_by: me };
        var removed = 0;
        db.cards[gatheringId] = (db.cards[gatheringId] || []).filter(function (c) {
          if ((c.owner_id || c.client_id) === targetUserId) { removed += 1; return false; }
          return true;
        });
        // v2.3: 기존 초대 링크 무효화
        g.invite = { token: token(), rotated_at: nowIso() };
        g.updated_at = nowIso();
        writeDB(db);
        return Promise.resolve({
          gathering_id: gatheringId, removed_user: targetUserId,
          cards_deleted: removed, banned: true,
          invite_token: g.invite.token, token_rotated: true
        });
      }
      return ensureSupabase().then(function (sb) {
        return ensureSession().then(function (sess) {
          requireUid(sess);
          return rpc(sb, 'tastecard_kick_member', { p_gathering: gatheringId, p_target_user: targetUserId });
        });
      });
    },

    listBans: function (gatheringId) {
      if (!gatheringId) return Promise.resolve([]);
      if (MODE === 'demo') {
        var me = demoIdentity();
        var db = readDB();
        var g = demoFindById(db, gatheringId);
        if (!g || g.owner_id !== me) return Promise.resolve([]);
        return Promise.resolve(Object.keys(g.bans || {}).map(function (id) {
          var row = (g.bans || {})[id] || {};
          return {
            user_id: id,
            banned_at: row.banned_at || null,
            banned_by: row.banned_by || g.owner_id
          };
        }).sort(function (a, b) {
          return String(b.banned_at || '').localeCompare(String(a.banned_at || ''));
        }));
      }
      return ensureSupabase().then(function (sb) {
        return sb.from('gathering_bans').select('user_id,banned_at,banned_by').eq('gathering_id', gatheringId)
          .then(function (res) {
            if (res.error) throw mapError(res.error);
            return (res.data || []).map(function (row) {
              return {
                user_id: row.user_id,
                banned_at: row.banned_at || null,
                banned_by: row.banned_by || null
              };
            });
          });
      });
    },

    unbanMember: function (gatheringId, targetUserId) {
      if (!targetUserId) return Promise.reject(makeError('해제할 참석자를 찾지 못했습니다.', 'invalid'));
      if (MODE === 'demo') {
        var me = demoIdentity();
        var db = readDB();
        var g = demoFindById(db, gatheringId);
        if (!g) return Promise.reject(makeError('모임방을 찾을 수 없습니다.', 'not_found', { hint: 'not_found' }));
        if (g.owner_id !== me) {
          return Promise.reject(makeError('방장만 차단을 해제할 수 있습니다.', 'not_host', { hint: 'not_host' }));
        }
        var was = !!(g.bans && g.bans[targetUserId]);
        if (g.bans) delete g.bans[targetUserId];
        g.updated_at = nowIso();
        writeDB(db);
        return Promise.resolve({ gathering_id: gatheringId, unbanned_user: targetUserId, unbanned: was, unbanned_at: nowIso() });
      }
      return ensureSupabase().then(function (sb) {
        return ensureSession().then(function (sess) {
          requireUid(sess);
          return rpc(sb, 'tastecard_unban_member', { p_gathering: gatheringId, p_target_user: targetUserId });
        });
      });
    },

    leaveGathering: function (gatheringId) {
      if (MODE === 'demo') {
        var me = demoIdentity();
        var db = readDB();
        var g = demoFindById(db, gatheringId);
        if (!g) return Promise.reject(makeError('모임방을 찾을 수 없습니다.', 'not_found', { hint: 'not_found' }));
        if (g.owner_id === me) {
          return Promise.reject(makeError('방장은 모임을 나갈 수 없습니다. 모임을 종료하거나 삭제해 주세요.', 'host_cannot_leave', { hint: 'host_cannot_leave' }));
        }
        if (!demoMember(g, me)) {
          return Promise.reject(makeError('모임방에 참여한 사람만 나갈 수 있습니다.', 'not_member', { hint: 'not_member' }));
        }
        g.members = (g.members || []).filter(function (id) { return id !== me; });
        if (g.consent) delete g.consent[me];
        if (g.roles) delete g.roles[me];
        var removed = 0;
        db.cards[gatheringId] = (db.cards[gatheringId] || []).filter(function (c) {
          if ((c.owner_id || c.client_id) === me) { removed += 1; return false; }
          return true;
        });
        writeDB(db);
        return Promise.resolve({ gathering_id: gatheringId, left: true, cards_deleted: removed });
      }
      return ensureSupabase().then(function (sb) {
        return ensureSession().then(function (sess) {
          requireUid(sess);
          return rpc(sb, 'tastecard_leave_gathering', { p_gathering: gatheringId });
        });
      });
    },

    /** 내 동의 상태 — 단일 출처(gathering_members)에서 읽습니다. */
    getMyConsent: function (gatheringId) {
      if (!gatheringId) return Promise.resolve(null);
      if (MODE === 'demo') {
        var db = readDB();
        var g = demoFindById(db, gatheringId);
        if (!g) return Promise.resolve(null);
        var c = demoConsent(g, demoIdentity());
        return Promise.resolve({
          consent_shared: c.shared, consent_contact: c.contact, consent_allergy: c.allergy,
          allergy_collect_consent: c.allergyCollect, allergy_share_consent: c.allergyShare,
          adult_confirmed: c.adult,
          consented_at: c.at, contact_consented_at: c.contactAt, allergy_consented_at: c.allergyAt,
          allergy_collect_consented_at: c.allergyCollectAt, allergy_share_consented_at: c.allergyShareAt,
          adult_confirmed_at: c.adultAt,
          policy_version: CONSENT_VERSION
        });
      }
      return existingSession().then(function (s) {
        if (!s.userId) return null;
        return ensureSupabase().then(function (sb) {
          return sb.from('gathering_members')
            .select('consent_shared,consent_contact,consent_allergy,allergy_collect_consent,allergy_share_consent,adult_confirmed,consented_at,contact_consented_at,allergy_consented_at,allergy_collect_consented_at,allergy_share_consented_at,adult_confirmed_at,policy_version')
            .eq('gathering_id', gatheringId)
            .eq('user_id', s.userId)
            .limit(1)
            .then(function (res) {
              if (res.error) throw mapError(res.error);
              return (res.data && res.data[0]) || null;
            });
        });
      }).catch(function () { return null; });
    },

    listMembers: function (gatheringId) {
      if (!gatheringId) return Promise.resolve([]);
      if (MODE === 'demo') {
        var me = demoIdentity();
        var db = readDB();
        var g = demoFindById(db, gatheringId);
        if (!g || !demoMember(g, me)) return Promise.resolve([]);
        var host = g.owner_id === me;
        var ids = host ? (g.members || []).slice() : [me];
        return Promise.resolve(ids.map(function (id) {
          var role = (g.roles && g.roles[id]) || (g.owner_id === id ? 'host' : 'guest');
          var c = demoConsent(g, id);
          return {
            user_id: id,
            role: role,
            consent_shared: c.shared,
            consent_contact: c.contact,
            consent_allergy: c.allergy,
            allergy_collect_consent: c.allergyCollect,
            allergy_share_consent: c.allergyShare,
            adult_confirmed: c.adult,
            consented_at: c.at || null,
            joined_at: null,
            is_me: id === me
          };
        }));
      }
      return ensureSupabase().then(function (sb) {
        return sb.from('gathering_members')
          .select('user_id,role,consent_shared,consent_contact,consent_allergy,allergy_collect_consent,allergy_share_consent,adult_confirmed,consented_at,joined_at')
          .eq('gathering_id', gatheringId)
          .then(function (res) {
            if (res.error) throw mapError(res.error);
            return (res.data || []).map(function (row) {
              return {
                user_id: row.user_id,
                role: row.role,
                consent_shared: !!row.consent_shared,
                consent_contact: !!row.consent_contact,
                consent_allergy: !!row.consent_allergy,
                consented_at: row.consented_at || null,
                joined_at: row.joined_at || null,
                is_me: row.user_id === (session.userId || '')
              };
            });
          });
      });
    },

    closeGathering: function (gatheringId) {
      if (MODE === 'demo') {
        var me = demoIdentity();
        var db = readDB();
        var g = demoFindById(db, gatheringId);
        if (!g) return Promise.reject(makeError('모임방을 찾을 수 없습니다.', 'not_found', { hint: 'not_found' }));
        if (g.owner_id !== me) {
          return Promise.reject(makeError('방장만 모임방을 종료할 수 있습니다.', 'not_host', { hint: 'not_host' }));
        }
        g.status = 'closed';
        g.updated_at = nowIso();
        // 종료 시 민감정보 삭제 (서버와 같은 규칙)
        (db.cards[g.id] || []).forEach(function (c) {
          c.contact = '';
          c.allergies = [];
          c.allergy_none = false;
        });
        Object.keys(g.consent || {}).forEach(function (id) {
          g.consent[id].contact = false;
          g.consent[id].allergy = false;
          g.consent[id].contactAt = null;
          g.consent[id].allergyAt = null;
        });
        writeDB(db);
        return Promise.resolve(toGathering(Object.assign({ role: 'host' }, g)));
      }
      return ensureSupabase().then(function (sb) {
        return ensureSession().then(function (sess) {
          requireUid(sess);
          return rpc(sb, 'tastecard_close_gathering', { p_gathering: gatheringId });
        }).then(function (data) {
          // 서버는 상태 변화만 담은 부분 결과를 돌려줍니다. 모임 전체(toGathering)로 감싸지 않습니다.
          var row = data || {};
          return {
            id: row.id || gatheringId,
            slug: row.slug || '',
            status: 'closed',
            updated_at: row.updated_at || null,
            sensitive_deleted: row.sensitive_deleted || 0
          };
        });
      });
    },

    deleteGathering: function (gatheringId) {
      if (MODE === 'demo') {
        var me = demoIdentity();
        var db = readDB();
        var slug = null;
        Object.keys(db.gatherings).some(function (s) {
          if (db.gatherings[s].id === gatheringId) { slug = s; return true; }
          return false;
        });
        if (!slug) return Promise.resolve(false);
        if (db.gatherings[slug].owner_id !== me) {
          return Promise.reject(makeError('방장만 모임방을 삭제할 수 있습니다.', 'not_host', { hint: 'not_host' }));
        }
        delete db.gatherings[slug];
        delete db.cards[gatheringId];
        writeDB(db);
        return Promise.resolve(true);
      }
      return ensureSupabase().then(function (sb) {
        return ensureSession().then(function (sess) {
          requireUid(sess);
          return rpc(sb, 'tastecard_delete_gathering', { p_gathering: gatheringId });
        }).then(function (ok) { return !!ok; });
      });
    },

    cleanupExpired: function () {
      if (MODE === 'demo') {
        var db = readDB();
        demoPurgeExpired(db);
        var cut = Date.now() - 7 * 864e5;
        var removed = 0;
        Object.keys(db.gatherings).forEach(function (slug) {
          var g = db.gatherings[slug];
          if (g.expires_at && new Date(g.expires_at).getTime() < cut) {
            delete db.cards[g.id];
            delete db.gatherings[slug];
            removed += 1;
          }
        });
        if (removed) writeDB(db);
        return Promise.resolve(removed);
      }
      return Promise.reject(makeError('만료 정리는 서버 관리자(service_role 또는 pg_cron)만 실행할 수 있습니다.', 'server_only'));
    },

    /**
     * 변경 알림.
     *   demo     : storage/BroadcastChannel + 7초 폴링
     *   supabase : cards Realtime + 재연결 감지 + 탭 복귀/온라인/20초 폴링
     */
    subscribe: function (gatheringId, onChange, onStatus) {
      var handle = onChange || function () {};
      if (MODE === 'demo') {
        var onStorage = function (e) {
          if (e && e.key && e.key !== STORAGE_KEY) return;
          handle();
        };
        var onMessage = function () { handle(); };
        var timer = null;
        if (typeof global.addEventListener === 'function') global.addEventListener('storage', onStorage);
        if (bc && typeof bc.addEventListener === 'function') bc.addEventListener('message', onMessage);
        if (typeof setInterval === 'function') {
          timer = setInterval(function () {
            if (typeof document !== 'undefined' && document.hidden) return;
            handle();
          }, 7000);
        }
        if (onStatus) onStatus('demo');
        return function () {
          if (typeof global.removeEventListener === 'function') global.removeEventListener('storage', onStorage);
          if (bc && typeof bc.removeEventListener === 'function') bc.removeEventListener('message', onMessage);
          if (timer) clearInterval(timer);
        };
      }

      var remove = function () {};
      var cancelled = false;
      var poll = null;
      var visible = function () { return typeof document === 'undefined' || !document.hidden; };
      var tick = function () { if (visible()) handle(); };

      var onVisible = function () { if (visible()) handle(); };
      var onOnline = function () { handle(); };
      if (typeof global.addEventListener === 'function') {
        global.addEventListener('visibilitychange', onVisible);
        global.addEventListener('focus', onVisible);
        global.addEventListener('online', onOnline);
      }
      poll = setInterval(tick, 20000);

      ensureSupabase().then(function (sb) {
        if (cancelled) return;
        var channelName = 'tastecard-cards-' + gatheringId + '-' + Math.random().toString(36).slice(2, 8);
        var timer = null;
        var trigger = function () {
          if (timer) clearTimeout(timer);
          timer = setTimeout(function () { handle(); }, 250);
        };
        var channel = sb.channel(channelName)
          .on('postgres_changes', {
            event: '*',
            schema: 'public',
            table: 'cards',
            filter: 'gathering_id=eq.' + gatheringId
          }, trigger)
          .subscribe(function (status) {
            if (onStatus) onStatus(status);
            if (status === 'CHANNEL_ERROR' || status === 'TIMED_OUT') {
              // 재연결 시 서버 기준으로 한 번 다시 읽습니다.
              setTimeout(tick, 1200);
            }
            if (status === 'SUBSCRIBED') handle();
          });
        remove = function () {
          if (timer) clearTimeout(timer);
          try { sb.removeChannel(channel); } catch (e) { /* ignore */ }
        };
      }).catch(function (err) {
        if (onStatus) onStatus('error', err);
      });

      return function () {
        cancelled = true;
        if (poll) clearInterval(poll);
        if (typeof global.removeEventListener === 'function') {
          global.removeEventListener('visibilitychange', onVisible);
          global.removeEventListener('focus', onVisible);
          global.removeEventListener('online', onOnline);
        }
        remove();
      };
    },

    /* ---------- demo helpers ---------- */
    seedDemo: function (gatheringId) {
      if (MODE !== 'demo') return Promise.resolve([]);
      var db = readDB();
      var g = demoFindById(db, gatheringId);
      var list = (db.cards[gatheringId] || []).slice();
      var seeds = demoPeople();
      var base = Date.now() - seeds.length * 60000;
      seeds.forEach(function (p, i) {
        list.push(Object.assign({}, normalizeCard(p), {
          id: 'c_seed_' + i + '_' + uid().slice(0, 4),
          gathering_id: gatheringId,
          owner_id: 'seed_' + i,
          schema_version: 2,
          created_at: new Date(base + i * 60000).toISOString(),
          is_sample: true
        }));
      });
      db.cards[gatheringId] = list;
      if (g) {
        g.members = g.members || [];
        seeds.forEach(function (p, i) {
          var id = 'seed_' + i;
          if (g.members.indexOf(id) < 0) g.members.push(id);
          g.roles = g.roles || {};
          g.roles[id] = 'guest';
          demoSetConsent(g, id, { shared: true, contact: false, allergyCollect: true, allergyShare: true });
        });
      }
      writeDB(db);
      return Promise.resolve(list.map(toCard));
    },

    clearDemoCards: function (gatheringId) {
      if (MODE !== 'demo') return Promise.resolve();
      var db = readDB();
      var g = demoFindById(db, gatheringId);
      db.cards[gatheringId] = (db.cards[gatheringId] || []).filter(function (c) { return !c.is_sample; });
      if (g) {
        g.members = (g.members || []).filter(function (id) { return String(id).indexOf('seed_') !== 0; });
        if (g.consent) Object.keys(g.consent).forEach(function (id) { if (String(id).indexOf('seed_') === 0) delete g.consent[id]; });
        if (g.roles) Object.keys(g.roles).forEach(function (id) { if (String(id).indexOf('seed_') === 0) delete g.roles[id]; });
      }
      writeDB(db);
      return Promise.resolve();
    },

    /**
     * 이 브라우저에 남은 카드/초안 데이터를 지웁니다.
     * (익명 세션 자체는 지우지 않습니다 — 지우면 기존 모임의 소유권을 잃습니다.)
     */
    clearLocalCardData: function () {
      var keys = ['tastecard.mycard.v1', 'tastecard.draft.v1'];
      keys.forEach(function (k) {
        try { global.localStorage.removeItem(k); } catch (e) { /* ignore */ }
        try { global.sessionStorage.removeItem(k); } catch (e) { /* ignore */ }
      });
      return true;
    },

    clientId: function () { return clientIdImpl(); },

    /* v1 호환 */
    joinKey: function (slug) { return 'tastecard.joined.' + slug; },
    getJoinedCardId: function (slug) {
      var store = idStore();
      try { return store ? store.getItem(api.joinKey(slug)) : null; } catch (e) { return null; }
    },
    setJoinedCardId: function (slug, cardId) {
      var store = idStore();
      try { if (store) store.setItem(api.joinKey(slug), cardId); } catch (e) { /* ignore */ }
    },
    clearJoinedCardId: function (slug) {
      var store = idStore();
      try { if (store) store.removeItem(api.joinKey(slug)); } catch (e) { /* ignore */ }
    },

    statusLabel: function () {
      return MODE === 'demo' ? 'LOCAL DEMO MODE' : 'SUPABASE LIVE MODE';
    }
  };

  function demoPeople() {
    return [
      {
        nameKo: '김소영', nameEn: 'So-young Kim',
        likes: ['이탈리안', '사시미·일식', '브런치', '와인 페어링'],
        avoids: ['과하게 매운 음식'],
        drinkPrefs: ['와인', '사케'],
        allergies: ['갑각류'],
        notes: ['디저트는 필수'],
        into: ['전시·미술', '필라테스'],
        regions: ['강남·서초', '한남·이태원'],
        theme: 'ivory'
      },
      {
        nameKo: '이준호', nameEn: 'Jun-ho Lee',
        likes: ['담백한 한식', '스테이크', '와인 페어링', '오마카세'],
        avoids: ['고수', '생굴'],
        drinkPrefs: ['위스키', '하이볼'],
        allergyNone: true,
        notes: ['2차도 좋아요'],
        into: ['골프', '재즈바'],
        regions: ['강남·서초', '청담·압구정'],
        theme: 'obsidian'
      },
      {
        nameKo: '박서연', nameEn: 'Seo-yeon Park',
        likes: ['사시미·일식', '해산물', '태국 음식', '프렌치'],
        avoids: ['기름진 튀김'],
        drinkPrefs: ['칵테일', '하이볼'],
        allergies: ['땅콩'],
        notes: ['조용한 자리 선호'],
        into: ['여행', '독서'],
        regions: ['강남·서초', '성수·서울숲'],
        theme: 'ivory'
      },
      {
        nameKo: '정하늘', nameEn: 'Ha-neul Jung',
        likes: ['채식', '브런치', '커피·디저트', '파스타·리조또'],
        avoids: ['유제품', '글루텐'],
        noAlcohol: true,
        allergies: ['유제품', '글루텐'],
        notes: ['소식 선호'],
        into: ['요가', '사진'],
        regions: ['한남·이태원', '홍대·합정'],
        theme: 'obsidian'
      },
      {
        nameKo: '최민서', nameEn: 'Min-seo Choi',
        likes: ['매운 음식', '중식', '곱창', '술안주', '담백한 한식'],
        avoids: ['내장', '오이'],
        drinkPrefs: ['소주', '맥주'],
        allergyNone: true,
        notes: ['늦게까지 괜찮아요'],
        into: ['러닝', '영화·드라마'],
        regions: ['종로·을지로', '광화문·여의도'],
        theme: 'ivory'
      },
      {
        nameKo: '한지우', nameEn: 'Ji-woo Han',
        likes: ['오마카세', '해산물', '스테이크', '내추럴 와인'],
        avoids: ['고수'],
        drinkPrefs: ['와인', '전통주'],
        notes: ['대화 위주로'],
        into: ['마작', '가죽공예'],
        regions: ['청담·압구정', '성수·서울숲'],
        theme: 'obsidian'
      }
    ];
  }

  global.TasteCardStore = api;
})(typeof window !== 'undefined' ? window : globalThis);
