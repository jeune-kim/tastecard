/* ============================================================
   TasteCard — storage adapter  ·  v2
   ------------------------------------------------------------
   하나의 API 로 두 가지 모드를 제공합니다.

     demo     : localStorage 기반. 서버 없이 즉시 동작.
                같은 브라우저의 탭끼리 실시간 동기화.
     supabase : Supabase Postgres + Realtime + 익명 인증(auth).

   v2 에서 달라진 점
     · 로그인 화면은 없지만 "익명 세션"이 있습니다.
       supabase 모드에서는 앱이 켜질 때 signInAnonymously() 를 백그라운드로
       호출하고, 소유권은 서버 JWT 의 auth.uid() 로만 검증합니다.
     · 모든 쓰기는 RPC 로만 나갑니다(직접 INSERT/UPDATE 없음, fallback 없음).
     · 모임방/카드는 초대 토큰으로 입장한 "멤버"에게만 보입니다.
     · 익명 세션이 유실되면(브라우저 데이터 삭제 등) 기존 카드는 수정할 수
       없으므로 sessionLost 로 알리고, 앱이 안내 문구를 띄웁니다.

   v2.2 에서 달라진 점
     · 강제 퇴장(참석자 내보내기)은 영구 차단입니다. 서버는 gathering_bans 에
       기록하고, 차단된 사람은 초대 토큰이 재발급되어도 다시 들어올 수 없습니다
       (member_banned). 데모 모드도 같은 규칙을 흉내 냅니다.
     · 방장 전용 차단 해제(unbanMember)와 차단 목록(listBans)이 추가됐습니다.
   ============================================================ */
(function (global) {
  'use strict';

  var cfg = global.TASTECARD_CONFIG || {};
  var SUPABASE_URL = String(cfg.SUPABASE_URL || '').trim();
  var SUPABASE_ANON_KEY = String(cfg.SUPABASE_ANON_KEY || '').trim();
  var MODE = (SUPABASE_URL && SUPABASE_ANON_KEY) ? 'supabase' : 'demo';

  var STORAGE_KEY = 'tastecard.demo.v3';
  var LEGACY_KEYS = ['tastecard.demo.v2', 'tastecard.demo.v1'];
  var AUTH_UID_KEY = 'tastecard.auth.uid';
  // SDK 버전을 고정합니다 — 최신 배포가 예고 없이 바뀌어 인증이 깨지는 것을 막습니다.
  var SDK_URL = 'https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2.48.1/dist/umd/supabase.js';
  // 개인정보 공유 동의 문구 버전. 서버(supabase_schema.sql)의 값과 같아야 합니다.
  var CONSENT_VERSION = '2026-12-v2.1';
  // 여러 탭이 동시에 익명 로그인을 시도하지 않도록 localStorage 잠금을 씁니다.
  var AUTH_LOCK_KEY = 'tastecard.auth.lock';
  var AUTH_LOCK_TTL = 15000;
  var TAB_ID = 'tab_' + Math.random().toString(36).slice(2) + Date.now().toString(36);
  var ALPHABET = 'abcdefghijkmnpqrstuvwxyz23456789';

  var LIMITS = {
    name: 30,
    nameEn: 40,
    role: 60,
    contact: 80,
    item: 50,
    items: 20,
    payloadBytes: 8192,
    gatheringTitle: 80,
    region: 40,
    cardsPerMinute: 10,
    gatheringsPerDay: 5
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

  /**
   * 정제만 하고 길이는 자르지 않습니다.
   * 길이·개수 초과는 validateCard() 가 사용자 문구로 거부합니다(서버 RPC 와 동일).
   */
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

  /** '논알코올' 계열만 남깁니다 — 서버 RPC(tastecard_only_non_alcohol)와 같은 규칙. */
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

    // 술을 마시지 않아도 '논알코올' 계열 취향은 남깁니다(주류만 제거).
    if (noAlcohol) drinks = nonAlcoholOnly(drinks);
    // 알레르기는 조용히 지우지 않습니다 — '없음' 과 항목이 동시에 오면
    // validateCard 가 사용자 문구로 거부합니다(데이터 유실 방지).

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
      role: row.role || '',
      contact: row.contact || '',
      theme: row.theme === 'obsidian' ? 'obsidian' : 'ivory',
      created_at: row.created_at,
      updated_at: row.updated_at || row.created_at,
      consent_shared: row.consent_shared !== undefined ? !!row.consent_shared : true,
      redacted: !!row.redacted,
      is_sample: !!row.is_sample
    };
  }

  function toGathering(row) {
    if (!row) return null;
    return {
      id: row.id,
      slug: row.slug,
      title: row.title || '모임',
      default_region: row.default_region || '',
      owner_id: row.owner_id || '',
      invite_token: row.invite_token || '',
      status: row.status === 'closed' ? 'closed' : 'active',
      max_members: row.max_members || 30,
      expires_at: row.expires_at || null,
      created_at: row.created_at,
      updated_at: row.updated_at || row.created_at,
      role: row.role || ''
    };
  }

  /** 검증 — 서버와 같은 규칙을 미리 확인해 조용히 실패하지 않게 합니다. */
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
  function blankDB() { return { v: 3, gatherings: {}, cards: {}, events: [] }; }

  /**
   * 데모 모드에서는 탭마다 다른 참석자로 동작하도록 sessionStorage 를 사용합니다.
   * (같은 브라우저에서 탭 두 개를 열어 "두 사람"처럼 시험해 볼 수 있음)
   * Supabase 모드에서는 브라우저에 남는 localStorage 를 씁니다.
   */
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
      if (!raw) {
        // v2 저장소는 구조가 달라 그대로 쓰지 않습니다(모임방/카드만 옮겨 옵니다).
        return migrateLegacy();
      }
      var db = JSON.parse(raw);
      if (!db || typeof db !== 'object') return blankDB();
      db.gatherings = db.gatherings && typeof db.gatherings === 'object' ? db.gatherings : {};
      db.cards = db.cards && typeof db.cards === 'object' ? db.cards : {};
      db.events = Array.isArray(db.events) ? db.events : [];
      return db;
    } catch (e) {
      useMemory = true;
      return memoryDB || (memoryDB = blankDB());
    }
  }

  /** v2 데모 데이터가 있으면 멤버/토큰을 채워 옮깁니다(같은 브라우저의 모임 계속 사용). */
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
          var members = [];
          (old.cards[g.id] || []).forEach(function (c) {
            if (c && c.client_id) members.push(c.client_id);
          });
          if (!members.length) members.push(myId);
          db.gatherings[slug] = {
            id: g.id, slug: slug, title: g.title || '모임',
            default_region: g.default_region || '',
            owner_id: members[0], invite_token: token(),
            status: 'active', max_members: 30,
            expires_at: g.created_at ? new Date(new Date(g.created_at).getTime() + 30 * 864e5).toISOString() : null,
            created_at: g.created_at || nowIso(),
            members: members.slice(),
            consent: {}
          };
          db.cards[g.id] = (old.cards[g.id] || []).map(function (c) {
            return Object.assign({}, c, { owner_id: c.client_id || members[0] });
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

  /** v2.2: 이 모임방에서 강제 퇴장(차단)된 사람인가? */
  function demoBanned(g, id) {
    return !!(g && g.bans && g.bans[id]);
  }

  function demoConsented(g, id) {
    return !!(g && g.consent && g.consent[id] === true);
  }

  function markConsent(g, id, on) {
    g.consent = g.consent || {};
    g.consentAt = g.consentAt || {};
    g.consentVersion = g.consentVersion || {};
    g.consent[id] = !!on;
    if (on) {
      g.consentAt[id] = nowIso();
      g.consentVersion[id] = CONSENT_VERSION;
    } else {
      delete g.consentAt[id];
      delete g.consentVersion[id];
    }
  }

  /** 모임방을 id 로 찾습니다(데모). */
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
    db.events = (db.events || []).filter(function (e) { return now - e.at < 2 * 864e5; });
    var recent = db.events.filter(function (e) {
      return e.subject === subject && e.action === action && now - e.at < windowMs;
    });
    if (recent.length >= limit) {
      throw makeError('요청이 너무 잦습니다. 잠시 후 다시 시도해 주세요.', 'rate_limited', { hint: 'rate_limited' });
    }
    db.events.push({ subject: subject, action: action, at: now });
  }

  /* ---------- supabase bootstrap ---------- */
  function loadScript(src) {
    return new Promise(function (resolve, reject) {
      if (typeof document === 'undefined') { reject(new Error('no-document')); return; }
      var s = document.createElement('script');
      s.src = src;
      s.async = true;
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
      sdkPromise = loadScript(SDK_URL).then(function () {
        var sdk = global.supabase;
        if (!sdk || typeof sdk.createClient !== 'function') {
          throw new Error('Supabase SDK 초기화에 실패했습니다.');
        }
        client = sdk.createClient(SUPABASE_URL, SUPABASE_ANON_KEY, {
          auth: {
            persistSession: true,        // 새로고침해도 같은 익명 사용자로 이어집니다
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

  /* ---------- 익명 세션 잠금(멀티 탭) ----------
     두 탭이 동시에 열리면 signInAnonymously() 가 두 번 불려
     서로 다른 익명 사용자가 생길 수 있습니다(한쪽 카드가 고아가 됨).
     → localStorage 잠금으로 한 탭만 로그인하고, 다른 탭은 그 세션을 기다립니다. */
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
      return true; /* localStorage 를 못 쓰면 잠금 없이 진행 */
    }
  }

  function releaseAuthLock() {
    try {
      var cur = readAuthLock();
      if (!cur || cur.owner === TAB_ID) global.localStorage.removeItem(AUTH_LOCK_KEY);
    } catch (e) { /* ignore */ }
  }

  function signInNew(sb) {
    return sb.auth.signInAnonymously().then(function (r) {
      if (r.error) throw r.error;
      var ns = r.data && r.data.session;
      if (!ns || !ns.user) throw new Error('익명 세션을 만들지 못했습니다.');
      return { session: ns, created: true };
    });
  }

  /** 다른 탭이 로그인하는 동안 세션이 생기기를 기다립니다. */
  function waitForOtherTabSession(sb, tries) {
    return new Promise(function (resolve) { setTimeout(resolve, 250); }).then(function () {
      return sb.auth.getSession();
    }).then(function (res) {
      var s = res && res.data && res.data.session;
      if (s && s.user && s.user.id) return { session: s, created: false };
      if (tries < 24) return waitForOtherTabSession(sb, tries + 1);
      // 오래 걸리면 화면이 멈추지 않도록 마지막에는 그냥 시도합니다.
      return signInNew(sb);
    });
  }

  /** 익명 로그인 — 화면 없이 백그라운드에서 한 번만. */
  function ensureSession() {
    if (MODE === 'demo') {
      session.ready = true;
      session.userId = demoIdentity();
      return Promise.resolve(session);
    }
    if (sessionPromise) return sessionPromise;

    sessionPromise = ensureSupabase().then(function (sb) {
      // 1) 이미 저장된(유효한) 세션이 있으면 그것을 그대로 씁니다.
      return sb.auth.getSession().then(function (res) {
        var s = res && res.data && res.data.session;
        if (s && s.user && s.user.id) return { session: s, created: false };
        // 2) 잠금을 잡은 탭만 새로 로그인합니다.
        if (!acquireAuthLock()) return waitForOtherTabSession(sb, 0);
        // 3) 잠금을 잡은 뒤 한 번 더 확인합니다(그 사이 다른 탭이 만들었을 수 있음).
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
        var id = out.session.user.id;
        var prev = readStoredUid();
        session.userId = id;
        session.anonymous = !!(out.session.user.is_anonymous || !out.session.user.email);
        session.ready = true;
        session.error = null;
        // 이 브라우저에 이전 익명 사용자가 있었는데 지금 세션이 다르면 = 세션 유실
        session.lost = !!(prev && prev !== id);
        storeUid(id);
        return session;
      });
    }).catch(function (err) {
      sessionPromise = null;   // 다음 시도에서 다시 로그인할 수 있게
      session.ready = true;
      session.error = err && err.message ? err.message : String(err);
      session.userId = null;
      return session;
    });

    return sessionPromise;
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
      not_member: '모임방에 참여한 사람만 카드를 남길 수 있습니다.',
      invalid_token: '초대 코드가 올바르지 않습니다. 링크를 다시 확인해 주세요.',
      gathering_closed: '종료된 모임방입니다.',
      gathering_expired: '만료된 모임방입니다.',
      gathering_full: '모임방 정원이 가득 찼습니다.',
      not_host: '방장만 할 수 있는 작업입니다.',
      not_found: '모임방을 찾을 수 없습니다.',
      no_session: '익명 세션이 필요합니다. 페이지를 새로고침해 주세요.',
      title_required: '모임 이름을 입력해 주세요.',
      name_required: '이름을 입력해 주세요.',
      consent_required: '개인정보 모임방 내 공유 동의가 필요합니다. 안내를 확인하고 동의해 주세요.',
      allergy_conflict: '알레르기 항목과 알레르기 없음이 동시에 지정될 수 없습니다.',
      cannot_kick_host: '방장은 내보낼 수 없습니다. 모임을 종료하거나 삭제해 주세요.',
      host_cannot_leave: '방장은 모임을 나갈 수 없습니다. 모임을 종료하거나 삭제해 주세요.',
      target_not_member: '모임방에 없는 참석자입니다.',
      member_banned: '해당 모임방에서 내보내진 사용자는 재입장할 수 없습니다.'
    };
    if (hint && map[hint]) return makeError(map[hint], hint, { hint: hint });
    if (/relation .* does not exist/i.test(msg)) {
      return makeError('Supabase 테이블이 없습니다. supabase_schema.sql 을 먼저 실행해 주세요.', 'schema');
    }
    if (/permission denied for function/i.test(msg)) {
      return makeError('이 작업은 서버 관리자만 실행할 수 있습니다.', 'denied');
    }
    if (/permission denied|row-level security/i.test(msg)) {
      return makeError('권한이 없습니다. 스키마(v2)를 최신 버전으로 실행했는지 확인해 주세요.', 'denied');
    }
    if (/does not exist|Could not find the function|schema cache/i.test(msg)) {
      return makeError('서버 함수가 없습니다. supabase_schema.sql(v2)을 실행한 뒤 Reload schema cache 를 해 주세요.', 'missing_rpc');
    }
    if (/Failed to fetch|NetworkError/i.test(msg)) {
      return makeError('네트워크 오류입니다. 연결을 확인한 뒤 다시 시도해 주세요.', 'network');
    }
    if (/JWT|anonymous/i.test(msg)) {
      return makeError('익명 세션이 만료되었습니다. 페이지를 새로고침해 주세요.', 'session');
    }
    return makeError(msg, String(err.code || 'error'));
  }

  function rpc(sb, name, args) {
    return sb.rpc(name, args).then(function (res) {
      if (res && res.error) throw mapError(res.error);
      return res ? res.data : null;
    });
  }

  /* ---------- public API ---------- */
  var api = {
    mode: MODE,
    isDemo: MODE === 'demo',
    uid: uid,
    limits: LIMITS,
    consentVersion: CONSENT_VERSION,
    sdkUrl: SDK_URL,
    normalizeCard: normalizeCard,
    validateCard: validateCard,
    sanitizeText: sanitizeText,

    session: function () {
      return {
        ready: session.ready,
        userId: session.userId,
        anonymous: session.anonymous,
        lost: session.lost,
        error: session.error
      };
    },

    /** 앱 진입 시 1회. 화면 없이 익명 세션을 준비합니다. */
    init: function () {
      if (MODE === 'demo') {
        readDB();
        session.ready = true;
        session.userId = demoIdentity();
        return Promise.resolve({ mode: MODE, ok: true, userId: session.userId, lost: false });
      }
      return ensureSession().then(function (s) {
        return { mode: MODE, ok: !s.error, userId: s.userId, lost: s.lost, error: s.error };
      });
    },

    createGathering: function (input) {
      input = input || {};
      var title = sanitizeText(input.title, LIMITS.gatheringTitle) || '새 모임';
      var region = sanitizeText(input.defaultRegion || '', LIMITS.region);
      var maxMembers = Math.min(Math.max(Number(input.maxMembers) || 30, 2), 200);

      if (MODE === 'demo') {
        var me = demoIdentity();
        var db = readDB();
        try { demoRateCheck(db, me, 'create_gathering', LIMITS.gatheringsPerDay, 24 * 3600e3); }
        catch (err) { return Promise.reject(err); }
        var slug = randomSlug(8);
        var guard = 0;
        while (db.gatherings[slug] && guard++ < 50) slug = randomSlug(8);
        var g = {
          id: 'g_' + uid().slice(0, 8),
          slug: slug,
          title: title,
          default_region: region,
          owner_id: me,
          invite_token: token(),
          status: 'active',
          max_members: maxMembers,
          expires_at: new Date(Date.now() + 30 * 864e5).toISOString(),
          created_at: nowIso(),
          members: [me],
          consent: {},          // v2.1: 방장도 첫 카드 저장 때 명시적으로 동의합니다.
          consentAt: {},
          consentVersion: {},
          roles: {},
          bans: {}              // v2.2: 내보낸 참석자 — 재입장 차단
        };
        db.gatherings[slug] = g;
        writeDB(db);
        return Promise.resolve(toGathering(Object.assign({ role: 'host' }, g)));
      }

      return ensureSupabase().then(function (sb) {
        return ensureSession().then(function (s) {
          if (!s.userId) throw makeError(s.error || '익명 세션을 만들지 못했습니다.', 'session');
          return rpc(sb, 'tastecard_create_gathering', {
            p_title: title,
            p_default_region: region,
            p_max_members: maxMembers
          });
        }).then(function (data) { return toGathering(data); });
      });
    },

    /** 멤버만 조회됩니다(RLS). 멤버가 아니면 null → 초대 토큰이 필요합니다. */
    getGathering: function (slug) {
      if (!slug) return Promise.resolve(null);
      if (MODE === 'demo') {
        var db = readDB();
        var g = db.gatherings[slug];
        if (!g) return Promise.resolve(null);
        if (!demoMember(g, demoIdentity())) return Promise.resolve(null);
        return Promise.resolve(toGathering(g));
      }
      return ensureSupabase().then(function (sb) {
        return sb.from('gatherings').select('*').eq('slug', slug).limit(1).then(function (res) {
          if (res.error) throw mapError(res.error);
          return (res.data && res.data[0]) ? toGathering(res.data[0]) : null;
        });
      });
    },

    /** 초대 토큰으로 입장(멤버 등록). 이미 멤버면 토큰 없이도 통과합니다. */
    joinGathering: function (slug, inviteToken, consent) {
      var s = sanitizeText(slug, 40).toLowerCase();
      var t = sanitizeText(inviteToken || '', 80);
      if (!s) return Promise.reject(makeError('초대 링크가 올바르지 않습니다.', 'invalid_link', { hint: 'invalid_link' }));

      if (MODE === 'demo') {
        var me = demoIdentity();
        var db = readDB();
        var g = db.gatherings[s];
        if (!g) return Promise.reject(makeError('모임방을 찾을 수 없습니다.', 'not_found', { hint: 'not_found' }));

        if (!demoMember(g, me)) {
          // v2.1: 닫힌 모임은 토큰보다 먼저 안내합니다.
          if (g.status !== 'active') {
            return Promise.reject(makeError('종료된 모임방입니다.', 'gathering_closed', { hint: 'gathering_closed' }));
          }
          if (g.expires_at && new Date(g.expires_at).getTime() <= Date.now()) {
            return Promise.reject(makeError('만료된 모임방입니다.', 'gathering_expired', { hint: 'gathering_expired' }));
          }
          // v2.2: 내보낸(차단된) 사람은 토큰이 재발급되어도 재입장할 수 없습니다.
          if (demoBanned(g, me)) {
            return Promise.reject(makeError('해당 모임방에서 내보내진 사용자는 재입장할 수 없습니다.', 'member_banned', { hint: 'member_banned' }));
          }
          if (!t || t !== g.invite_token) {
            return Promise.reject(makeError('초대 코드가 올바르지 않습니다. 링크를 다시 확인해 주세요.', 'invalid_token', { hint: 'invalid_token' }));
          }
          if ((g.members || []).length >= (g.max_members || 30)) {
            return Promise.reject(makeError('모임방 정원이 가득 찼습니다.', 'gathering_full', { hint: 'gathering_full' }));
          }
          try { demoRateCheck(db, me, 'join_gathering', 20, 3600e3); }
          catch (err) { return Promise.reject(err); }
          g.members = (g.members || []).concat([me]);
          g.roles = g.roles || {};
          g.roles[me] = 'guest';
          markConsent(g, me, !!consent);
          db.gatherings[s] = g;
          writeDB(db);
        } else if (consent && !demoConsented(g, me)) {
          // 이미 멤버인 사람이 이 화면에서 동의를 다시 주는 경우.
          markConsent(g, me, true);
          (db.cards[g.id] || []).forEach(function (c) {
            if ((c.owner_id || c.client_id) === me) {
              c.consent_shared = true;
              c.consent_version = CONSENT_VERSION;
              c.updated_at = nowIso();
            }
          });
          db.gatherings[s] = g;
          writeDB(db);
        }
        var role = (g.roles && g.roles[me]) || (g.owner_id === me ? 'host' : 'guest');
        var out = Object.assign({ role: role }, g, { consent_shared: demoConsented(g, me) });
        return Promise.resolve(toGathering(out));
      }

      return ensureSupabase().then(function (sb) {
        return ensureSession().then(function (sess) {
          if (!sess.userId) throw makeError(sess.error || '익명 세션을 만들지 못했습니다.', 'session');
          return rpc(sb, 'tastecard_join_gathering', {
            p_slug: s, p_invite_token: t, p_consent: !!consent
          });
        }).then(function (data) { return toGathering(data); });
      });
    },

    listCards: function (gatheringId) {
      if (!gatheringId) return Promise.resolve([]);
      if (MODE === 'demo') {
        var db = readDB();
        var gid = null;
        Object.keys(db.gatherings).some(function (slug) {
          if (db.gatherings[slug].id === gatheringId) { gid = db.gatherings[slug]; return true; }
          return false;
        });
        if (!gid || !demoMember(gid, demoIdentity())) return Promise.resolve([]);
        var rows = (db.cards[gatheringId] || []).slice();
        rows.sort(function (a, b) { return String(a.created_at).localeCompare(String(b.created_at)); });
        var viewer = demoIdentity();
        return Promise.resolve(rows.map(function (row) {
          // 상대방이 동의를 철회했거나 아직 동의하지 않았다면 연락처·알레르기는 빈 값.
          var owner = row.owner_id || row.client_id;
          var visible = owner === viewer || demoConsented(gid, owner);
          var copy = Object.assign({}, row);
          if (!visible) {
            copy.contact = '';
            copy.allergies = [];
            copy.allergy_none = false;
            copy.redacted = true;
          }
          return toCard(copy);
        }));
      }
      return ensureSupabase().then(function (sb) {
        // cards_view = cards + (동의한 범위의) 민감정보. RLS 가 그대로 적용됩니다.
        return sb.from('cards_view').select('*').eq('gathering_id', gatheringId)
          .order('created_at', { ascending: true })
          .then(function (res) {
            if (res.error) throw mapError(res.error);
            return (res.data || []).map(toCard);
          });
      });
    },

    /**
     * 내 카드 저장 — 같은 사용자의 카드는 새로 만들지 않고 갱신(UPSERT)합니다.
     * opts.consent = true 일 때만 개인정보(연락처·알레르기) 공유 동의로 기록됩니다.
     */
    saveCard: function (gatheringId, card, opts) {
      var consent = !!(opts && opts.consent);
      var norm = normalizeCard(card);
      var invalid = validateCard(norm);
      if (invalid) return Promise.reject(makeError(invalid, 'invalid'));

      if (MODE === 'demo') {
        var me = demoIdentity();
        var db = readDB();
        var g = null;
        Object.keys(db.gatherings).some(function (slug) {
          if (db.gatherings[slug].id === gatheringId) { g = db.gatherings[slug]; return true; }
          return false;
        });
        if (!g) return Promise.reject(makeError('모임방을 찾을 수 없습니다.', 'not_found', { hint: 'not_found' }));
        if (!demoMember(g, me)) {
          return Promise.reject(makeError('모임방에 참여한 사람만 카드를 남길 수 있습니다.', 'not_member', { hint: 'not_member' }));
        }
        if (g.status !== 'active') {
          return Promise.reject(makeError('종료된 모임방입니다. 카드를 수정할 수 없습니다.', 'gathering_closed', { hint: 'gathering_closed' }));
        }
        if (g.expires_at && new Date(g.expires_at).getTime() <= Date.now()) {
          return Promise.reject(makeError('만료된 모임방입니다.', 'gathering_expired', { hint: 'gathering_expired' }));
        }
        // 개인정보 공유 동의 — 서버 RPC 와 같은 규칙(동의 없이는 저장 불가)
        if (!demoConsented(g, me)) {
          if (!consent) {
            return Promise.reject(makeError('개인정보 모임방 내 공유 동의가 필요합니다', 'consent_required', { hint: 'consent_required' }));
          }
          markConsent(g, me, true);
        }
        try { demoRateCheck(db, me, 'save_card', LIMITS.cardsPerMinute, 60e3); }
        catch (err) { return Promise.reject(err); }

        var list = db.cards[gatheringId] || [];
        var existing = null;
        for (var i = 0; i < list.length; i++) {
          if ((list[i].owner_id || list[i].client_id) === me) { existing = list[i]; break; }
        }
        var row;
        if (existing) {
          if ((existing.owner_id || existing.client_id) !== me) {
            return Promise.reject(makeError('다른 사람의 카드는 수정할 수 없습니다.', 'not_owner'));
          }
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
        row.consent_shared = true;
        row.consent_version = CONSENT_VERSION;
        db.cards[gatheringId] = list;
        writeDB(db);
        return Promise.resolve(toCard(row));
      }

      return ensureSupabase().then(function (sb) {
        return ensureSession().then(function (sess) {
          if (!sess.userId) throw makeError(sess.error || '익명 세션이 필요합니다.', 'session');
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
            p_consent: consent
          });
        }).then(function (data) { return toCard(data); });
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
        writeDB(db);
        return Promise.resolve(true);
      }
      return ensureSupabase().then(function (sb) {
        return ensureSession().then(function (sess) {
          if (!sess.userId) throw makeError(sess.error || '익명 세션이 필요합니다.', 'session');
          return rpc(sb, 'tastecard_delete_card', { p_id: cardId });
        }).then(function (ok) { return !!ok; });
      });
    },

    /** 개인정보 공유 동의 철회 — 데이터는 지우지 않고 상대방에게만 가립니다. */
    revokeConsent: function (gatheringId) {
      if (MODE === 'demo') {
        var me = demoIdentity();
        var db = readDB();
        var g = demoFindById(db, gatheringId);
        if (!g) return Promise.reject(makeError('모임방을 찾을 수 없습니다.', 'not_found', { hint: 'not_found' }));
        if (!demoMember(g, me)) {
          return Promise.reject(makeError('모임방에 참여한 사람만 동의를 관리할 수 있습니다.', 'not_member', { hint: 'not_member' }));
        }
        markConsent(g, me, false);
        (db.cards[gatheringId] || []).forEach(function (c) {
          if ((c.owner_id || c.client_id) === me) {
            c.consent_shared = false;
            c.updated_at = nowIso();
          }
        });
        writeDB(db);
        return Promise.resolve({ gathering_id: gatheringId, consent_shared: false, revoked_at: nowIso() });
      }
      return ensureSupabase().then(function (sb) {
        return ensureSession().then(function (sess) {
          if (!sess.userId) throw makeError(sess.error || '익명 세션이 필요합니다.', 'session');
          return rpc(sb, 'tastecard_revoke_consent', { p_gathering: gatheringId });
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
        g.invite_token = token();
        g.updated_at = nowIso();
        writeDB(db);
        return Promise.resolve(toGathering(Object.assign({ role: 'host' }, g)));
      }
      return ensureSupabase().then(function (sb) {
        return ensureSession().then(function (sess) {
          if (!sess.userId) throw makeError(sess.error || '익명 세션이 필요합니다.', 'session');
          return rpc(sb, 'tastecard_rotate_invite_token', { p_gathering: gatheringId });
        }).then(function (data) { return toGathering(data); });
      });
    },

    /** 방장: 참석자 내보내기 (그 사람의 카드도 함께 삭제) */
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
        if (g.consentAt) delete g.consentAt[targetUserId];
        if (g.consentVersion) delete g.consentVersion[targetUserId];
        if (g.roles) delete g.roles[targetUserId];
        // v2.2: 내보낸 사람은 차단 목록에 남아 다시 들어올 수 없습니다.
        g.bans = g.bans || {};
        if (!g.bans[targetUserId]) g.bans[targetUserId] = { banned_at: nowIso(), banned_by: me };
        var removed = 0;
        db.cards[gatheringId] = (db.cards[gatheringId] || []).filter(function (c) {
          if ((c.owner_id || c.client_id) === targetUserId) { removed += 1; return false; }
          return true;
        });
        g.updated_at = nowIso();
        writeDB(db);
        return Promise.resolve({ gathering_id: gatheringId, removed_user: targetUserId, cards_deleted: removed, banned: true });
      }
      return ensureSupabase().then(function (sb) {
        return ensureSession().then(function (sess) {
          if (!sess.userId) throw makeError(sess.error || '익명 세션이 필요합니다.', 'session');
          return rpc(sb, 'tastecard_kick_member', { p_gathering: gatheringId, p_target_user: targetUserId });
        });
      });
    },

    /** 방장: 차단된 참석자 목록 (v2.2). 방장이 아니면 빈 배열. */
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
        return sb.from('gathering_bans').select('*').eq('gathering_id', gatheringId)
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

    /** 방장: 차단 해제 (v2.2) — 해제하면 초대 링크로 다시 입장할 수 있습니다. */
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
          if (!sess.userId) throw makeError(sess.error || '익명 세션이 필요합니다.', 'session');
          return rpc(sb, 'tastecard_unban_member', { p_gathering: gatheringId, p_target_user: targetUserId });
        });
      });
    },

    /** 본인: 모임 탈퇴 (내 카드도 삭제) */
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
        if (g.consentAt) delete g.consentAt[me];
        if (g.consentVersion) delete g.consentVersion[me];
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
          if (!sess.userId) throw makeError(sess.error || '익명 세션이 필요합니다.', 'session');
          return rpc(sb, 'tastecard_leave_gathering', { p_gathering: gatheringId });
        });
      });
    },

    /** 멤버 목록 — 방장은 전원, 게스트는 본인 행만 서버가 돌려줍니다. */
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
          return {
            user_id: id,
            role: role,
            consent_shared: demoConsented(g, id),
            consented_at: (g.consentAt || {})[id] || null,
            joined_at: null,
            is_me: id === me
          };
        }));
      }
      return ensureSupabase().then(function (sb) {
        return sb.from('gathering_members').select('*').eq('gathering_id', gatheringId)
          .then(function (res) {
            if (res.error) throw mapError(res.error);
            return (res.data || []).map(function (row) {
              return {
                user_id: row.user_id,
                role: row.role,
                consent_shared: !!row.consent_shared,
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
        var g = null;
        Object.keys(db.gatherings).some(function (slug) {
          if (db.gatherings[slug].id === gatheringId) { g = db.gatherings[slug]; return true; }
          return false;
        });
        if (!g) return Promise.reject(makeError('모임방을 찾을 수 없습니다.', 'not_found', { hint: 'not_found' }));
        if (g.owner_id !== me) {
          return Promise.reject(makeError('방장만 모임방을 종료할 수 있습니다.', 'not_host', { hint: 'not_host' }));
        }
        g.status = 'closed';
        g.updated_at = nowIso();
        writeDB(db);
        return Promise.resolve(toGathering(Object.assign({ role: 'host' }, g)));
      }
      return ensureSupabase().then(function (sb) {
        return ensureSession().then(function (sess) {
          if (!sess.userId) throw makeError('익명 세션이 필요합니다.', 'session');
          return rpc(sb, 'tastecard_close_gathering', { p_gathering: gatheringId });
        }).then(function (data) { return toGathering(data); });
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
          if (!sess.userId) throw makeError('익명 세션이 필요합니다.', 'session');
          return rpc(sb, 'tastecard_delete_gathering', { p_gathering: gatheringId });
        }).then(function (ok) { return !!ok; });
      });
    },

    cleanupExpired: function () {
      if (MODE === 'demo') {
        var db = readDB();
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
      // 서버(v2.1)에서는 service_role 만 실행할 수 있습니다. 브라우저에서 부르지 않습니다.
      return Promise.reject(makeError('만료 정리는 서버 관리자(service_role 또는 pg_cron)만 실행할 수 있습니다.', 'server_only'));
    },

    /** 변경 알림. 데모는 storage/BroadcastChannel/폴링, Supabase는 Realtime. */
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
          });
        remove = function () {
          if (timer) clearTimeout(timer);
          try { sb.removeChannel(channel); } catch (e) { /* ignore */ }
        };
      }).catch(function (err) {
        if (onStatus) onStatus('error', err);
      });

      return function () { cancelled = true; remove(); };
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
      // 샘플 참석자도 멤버 목록에 넣어 데모 화면이 실제 모임처럼 보이게 합니다.
      if (g) {
        g.members = g.members || [];
        seeds.forEach(function (p, i) {
          var id = 'seed_' + i;
          if (g.members.indexOf(id) < 0) g.members.push(id);
          g.roles = g.roles || {};
          g.roles[id] = 'guest';
          markConsent(g, id, true);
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

    clientId: function () { return clientIdImpl(); },

    /* v1 호환 — 예전 코드/테스트가 부르던 이름 */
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
