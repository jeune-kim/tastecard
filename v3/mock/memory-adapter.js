/* ============================================================
   TasteCard v3 — 검수용 메모리 어댑터 (v3/mock/memory-adapter.js)
   ------------------------------------------------------------
   Stage 4A.7 프리뷰의 MemoryAdapter 를 그대로 옮기고 Stage 4B.3 의
   명함 컬러(cardColor) · 참석자별 모임 명함 컬러(모임 카드 행의 card_color) · Archive 색 스냅샷을
   같은 규칙으로 확장한 가상 데이터 전용 어댑터입니다(서버 없음 · 외부 요청 0).
   실제 서버 어댑터는 v3/store-v3.js 이며 메서드 이름·DTO 는 같습니다.

   Stage 4B.3 규칙 (짚희 리뷰 P0-01 · P0-02 · P1 반영 개정)
     · cardColor: 9개 프리셋 이름 또는 대문자 #RRGGBB 만 허용. 그 밖은 invalid_input.
     · 값이 없는 프로필은 레거시 card.theme('ivory'|'obsidian')로, 그것도 없으면 Ivory.
     · 모임 명함 컬러는 참석자 각자의 모임 명함 기록(g.cards[memberId])에 저장합니다.
       호스트/일반 참석자 모두 자기 모임 카드를 처음 만들 때 자기 개인 컬러를 상속하고,
       이후 개인 컬러·다른 모임의 모임 컬러와 서로 100% 독립입니다.
       누구도(호스트 포함) 다른 참석자의 모임 명함 색을 바꿀 수 없습니다 — demoRoom.setMyCardColor 는
       호출자(id) 자신의 기록만 바꿉니다(서버 RPC tastecard_v3_set_my_gathering_card_color 와 같은 규칙).
     · 낙관적 동시성: 개인/모임 명함 컬러 편집은 version 을 확인하고 +1 합니다(오래된 버전 → version_conflict).
     · Archive: 보존 시점의 명함(card.cardColor)을 단일 출처로 보존. 보존(preserved)만 값·색을 가지며
       동의 철회/명함 삭제/차단이면 card 와 cardColor 가 함께 NULL(또는 행 삭제)됩니다.
     · 앱 테마(appTheme)는 여기 저장하지 않음 — 내 화면 전용(localStorage · Theme 모듈).
   ============================================================ */
(function (global, factory) {
  var api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else {
    global.TasteCardV3 = global.TasteCardV3 || {};
    global.TasteCardV3.MemoryAdapter = api;
  }
})(typeof window !== 'undefined' ? window : globalThis, function () {
  'use strict';

  var DEFAULT_CARD_COLOR = 'Ivory';
  var PRESETS = ['Ivory', 'Obsidian', 'Burgundy', 'Sage', 'Navy', 'Rose', 'Sand', 'Lavender', 'Forest Green'];
  var HEX_RE = /^#[0-9A-Fa-f]{6}$/;

  function clone(x) { return JSON.parse(JSON.stringify(x)); }

  function err(code, details) {
    var e = Object.assign(new Error(code), { name: 'Tc3Error', code: code, retryable: false });
    if (details) e.details = details;
    return e;
  }

  function presetName(value) {
    var k = String(value == null ? '' : value).trim().toLowerCase().replace(/[\s_-]+/g, '');
    for (var i = 0; i < PRESETS.length; i++) {
      if (PRESETS[i].toLowerCase().replace(/[\s_-]+/g, '') === k) return PRESETS[i];
    }
    return null;
  }

  /** 명함 컬러 값을 정규화 — 프리셋 이름 또는 대문자 #RRGGBB. 아니면 null. */
  function normalizeColor(value) {
    if (typeof value === 'string' && HEX_RE.test(value.trim())) return value.trim().toUpperCase();
    return presetName(value);
  }

  /** 프로필 카드의 현재 컬러 값(저장값 → 레거시 theme → 기본 Ivory). */
  function currentColorValue(card) {
    var c = card || {};
    var norm = normalizeColor(c.cardColor);
    if (norm) return norm;
    if (String(c.theme || '').toLowerCase() === 'obsidian') return 'Obsidian';
    return DEFAULT_CARD_COLOR;
  }

  function page(items, opts) {
    var o = opts || {};
    var start = Math.max(0, Number(o.cursor) || 0);
    var n = Math.max(1, Math.min(50, Number(o.limit) || 20));
    return {
      items: items.slice(start, start + n),
      nextCursor: start + n < items.length ? start + n : null,
      total: items.length
    };
  }

  function create(seed, opts) {
    opts = opts || {};
    var delay = opts.delay || 0;
    var gatherings = opts.gatherings || [];
    var nameSearch = opts.nameSearch !== false;
    var now = typeof opts.now === 'function' ? opts.now : function () { return Date.now(); };
    var policyVersion = opts.policyVersion || '2026-12-v3.0';
    var retryDays = opts.retryDays == null ? 30 : opts.retryDays;
    var requestDays = opts.requestDays == null ? 30 : opts.requestDays;
    var historyDays = opts.historyDays == null ? 90 : opts.historyDays;

    var users = new Map((seed || []).map(function (x) {
      var u = clone(x);
      if (typeof u.version !== 'number') u.version = 1;
      return [x.userId, u];
    }));
    var requests = new Map();
    var follows = new Map();    // key(from,to) -> {contact, allergy, since}
    var blocks = new Set();
    var archives = new Map();   // key(owner,subject) -> snapshot
    var tombstones = new Map(); // key(owner,subject) -> {cardStatus: not_consented|revoked}
    var notes = new Map();
    var groups = new Map();
    var rejected = new Map();
    var listeners = new Set();
    var seq = 0;

    // 참석자별 모임 명함 기록 — 모임을 만들/참여할 때 각자 개인 컬러를 상속해 초기화(시드 모임도 같게).
    //   g.cards[memberId] = { cardColor, version, updatedAt }  ·  모임 공용 roomCardColor 는 없습니다.
    gatherings.forEach(function (g) {
      var recs = {};
      (g.members || []).forEach(function (m) {
        var u = users.get(m);
        var inherited = u ? currentColorValue(u.card) : DEFAULT_CARD_COLOR;
        recs[m] = { cardColor: inherited, version: 1, updatedAt: null };
      });
      g.cards = recs;
      delete g.roomCardColor;
    });

    function stamp() { return new Date(now()).toISOString(); }
    function key(a, b) { return JSON.stringify([a, b]); }
    function denied(a, b) { return blocks.has(key(a, b)) || blocks.has(key(b, a)); }

    function expire() {
      for (var r of requests.values()) {
        if (r.status === 'pending' && Date.parse(r.expiresAt) <= now()) {
          r.status = 'expired';
          r.intro = null;
          r.disclosure = {};
          r.respondedAt = stamp();
        }
      }
    }
    function prune() {
      for (var pair of requests) {
        var k = pair[0], r = pair[1];
        if (r.status !== 'pending' && historyDays > 0 && Date.parse(r.respondedAt || r.createdAt) < now() - historyDays * 86400000) requests.delete(k);
      }
    }

    function identity(id) {
      var u = users.get(id);
      if (!u) throw err('not_found');
      return { userId: id, handle: u.handle, displayName: { ko: u.card.nameKo, en: u.card.nameEn } };
    }

    var BASIC_CARD_KEYS = ['nameKo', 'nameEn', 'likes', 'avoids', 'drinkPrefs', 'notes', 'into', 'regions', 'noAlcohol', 'role', 'theme', 'cardColor'];
    function basic(id) {
      var card = clone(users.get(id).card);
      var out = {};
      BASIC_CARD_KEYS.forEach(function (k) { if (Object.prototype.hasOwnProperty.call(card, k) && card[k] !== undefined) out[k] = card[k]; });
      return Object.assign(identity(id), { card: out });
    }

    function project(id, p) {
      var s = users.get(id).sensitive || {};
      return {
        contact: p && p.contact === true && s.contact ? { state: 'shared', value: s.contact } : { state: 'not_shared' },
        allergy: p && p.allergy === true && s.allergyCollectConsent === true
          ? (s.allergyStatus === 'none' && !(s.allergies && s.allergies.length)
              ? { state: 'explicit_none' }
              : (s.allergyStatus === 'listed' && s.allergies && s.allergies.length
                  ? { state: 'disclosed', items: clone(s.allergies) }
                  : { state: 'not_disclosed' }))
          : { state: 'not_disclosed' }
      };
    }

    function perms(p) { return { contact: !!(p && p.contact === true), allergy: !!(p && p.allergy === true) }; }

    function validate(id, p) {
      var s = users.get(id).sensitive || {};
      if (p && p.contact && !s.contact) throw err('invalid_input');
      if (p && p.allergy && !s.allergyCollectConsent) throw err('allergy_consent_invalid');
      return perms(p);
    }

    function notify() {
      listeners.forEach(function (f) { try { f(); } catch (e) { /* ignore */ } });
    }

    function adapter(id) {
      var run = function (fn) {
        return function () {
          var args = Array.prototype.slice.call(arguments);
          var go = function () {
            if (!users.has(id)) throw err('auth_required');
            expire(); prune();
            return fn.apply(null, args);
          };
          if (!delay) return Promise.resolve().then(go);
          return new Promise(function (res) { setTimeout(res, delay); }).then(go);
        };
      };
      var guard = function () { if (users.get(id).isPermanent !== true) throw err('identity_required'); };
      var pair = function (t) {
        guard(); identity(t);
        if (t === id) throw err('self_follow');
        if (denied(id, t)) throw err('not_found');
      };

      var dto = function (r) {
        var pending = r.status === 'pending';
        var out = {
          id: r.id,
          direction: r.from === id ? 'out' : 'in',
          status: r.status,
          requester: pending && r.to === id ? Object.assign(basic(r.from), project(r.from, r.disclosure)) : identity(r.from),
          target: identity(r.to),
          createdAt: r.createdAt,
          expiresAt: r.expiresAt,
          respondedAt: r.respondedAt || null
        };
        if (pending && r.to === id) out.intro = clone(r.intro);
        if (pending) {
          out.sourceGathering = r.sourceGatheringId || null;
          if (r.from === id) out.requestDisclosure = clone(r.disclosure);
        }
        return out;
      };

      var getReq = function (r) {
        var x = requests.get(r);
        if (!x || [x.from, x.to].indexOf(id) < 0) throw err('not_found');
        pair(x.from === id ? x.to : x.from);
        if (x.status !== 'pending') throw err('invalid_input');
        return x;
      };
      var terminal = function (r, status) {
        r.status = status; r.intro = null; r.disclosure = {}; r.respondedAt = stamp();
        return dto(r);
      };

      var ownGroups = function () { return Array.from(groups.values()).filter(function (g) { return g.owner === id; }); };
      var group = function (g) {
        var x = groups.get(g);
        if (!x || x.owner !== id) throw err('not_found');
        return x;
      };
      var gd = function (g) { return { id: g.id, name: g.name, userIds: Array.from(g.members) }; };
      var active = function (t) {
        pair(t);
        if (!follows.has(key(id, t)) && !archives.has(key(id, t)) && !follows.has(key(t, id))) throw err('not_followed');
      };

      /**
       * 팔로우/팔로워 관계를 끊습니다. archive=true 이면 상대가 보존 동의한 경우
       * 그 시점의 기본 명함(컬러 포함)을 Archive 에 스냅샷으로 남깁니다.
       */
      var drop = function (a, b, archive) {
        if (archive !== false) archive = true;
        var k = key(a, b);
        var target = users.get(b);
        if (archive && follows.has(k) && target.archiveConsent === true && !denied(a, b)) {
          var snapCard = basic(b).card;
          var snapValue = currentColorValue(target.card);
          snapCard.cardColor = snapValue; // 색 스냅샷 고정 — card jsonb 안 cardColor 하나만(단일 출처)
          archives.set(k, Object.assign(basic(b), {
            card: snapCard,
            updatedAt: target.updatedAt || null,
            archivedAt: stamp(),
            view: 'archived'
          }));
        }
        if (archive && follows.has(k) && !archives.has(k) && !denied(a, b)) {
          tombstones.set(k, { userId: b, handle: null, displayName: null, card: null, cardStatus: 'not_consented', archivedAt: stamp(), lastUpdatedAt: null });
        }
        if (!archive) tombstones.delete(k);
        follows.delete(k);
        if (!archive || !archives.has(k)) archives.delete(k);
      };

      var api = {
        session: run(function () {
          return { userId: id, isPermanent: users.get(id).isPermanent, handle: users.get(id).handle };
        }),

        profile: {
          get: run(function () { guard(); return clone(users.get(id)); }),

          setSearchable: run(function (v) {
            guard(); users.get(id).searchable = v === true;
            return { ok: true, searchable: v === true, policy: 'opt_out' };
          }),

          setArchiveConsent: run(function (v) {
            guard();
            var u = users.get(id);
            u.archiveConsent = v === true;
            if (v !== true) {
              Array.from(archives.keys()).forEach(function (k) {
                var pr = JSON.parse(k);
                if (pr[1] === id) {
                  var old = archives.get(k);
                  drop(pr[0], pr[1], false);
                  tombstones.set(k, { userId: pr[1], handle: null, displayName: null, card: null, cardStatus: 'revoked', archivedAt: old.archivedAt, lastUpdatedAt: null });
                }
              });
            }
          }),

          /** Stage 4B.3 — 개인 명함 컬러. 프리셋 이름 또는 #RRGGBB 만 허용 · 낙관적 동시성(version).
           *  R-02: expectedVersion 은 필수 — 없으면 version_required, 음수는 invalid_input.
           *  서버 RPC(tastecard_v3_set_card_color)와 같은 규칙: 성공 시 version +1, 같은 DTO. */
          setCardColor: run(function (color, opts) {
            guard();
            var norm = normalizeColor(color);
            if (!norm) throw err('invalid_input');
            var u = users.get(id);
            var expected = (opts && typeof opts.expectedVersion === 'number' && isFinite(opts.expectedVersion))
              ? opts.expectedVersion : null;
            if (expected === null) throw err('version_required');
            if (expected < 0) throw err('invalid_input');
            if (expected !== u.version) {
              throw err('version_conflict', { serverVersion: u.version, serverCardColor: currentColorValue(u.card) });
            }
            u.card = u.card || {};
            u.card.cardColor = norm;
            u.version = u.version + 1;
            u.updatedAt = stamp();
            return {
              ok: true, created: false, userId: id, handle: u.handle || null, version: u.version,
              updatedAt: u.updatedAt, cardColor: norm, card: clone(u.card),
              displayName: { ko: u.card.nameKo || '', en: u.card.nameEn || '' }
            };
          }),

          /** 로컬 검수용 — 서버 tastecard_v3_delete_my_profile 과 같은 파기 규칙.
           *  · 내 스냅샷을 보관한 Archive → card=null · cardStatus='purged' (색 포함 파기)
           *  · 내가 보관한 Archive·개인 기록·관계 정리 */
          deleteAll: run(function (confirm) {
            guard();
            if (confirm !== true) throw err('confirm_required');
            var uid = id;
            Array.from(archives.keys()).forEach(function (k) {
              var pr = JSON.parse(k);
              if (pr[1] === uid) {
                var old = archives.get(k);
                archives.delete(k);
                tombstones.set(k, { userId: uid, handle: null, displayName: null, card: null,
                  cardStatus: 'purged', archivedAt: old.archivedAt, lastUpdatedAt: null });
              }
            });
            Array.from(archives.keys()).forEach(function (k) { if (JSON.parse(k)[0] === uid) archives.delete(k); });
            // 내가 보관한 사본(owner=uid)만 정리하고, 위에서 만든 '내 명함이 파기됐다'는 tombstone(subject=uid)은 남깁니다.
            Array.from(tombstones.keys()).forEach(function (k) {
              var pr = JSON.parse(k);
              if (pr[0] === uid) tombstones.delete(k);
            });
            Array.from(follows.keys()).forEach(function (k) {
              var pr = JSON.parse(k); if (pr[0] === uid || pr[1] === uid) follows.delete(k);
            });
            Array.from(requests.values()).forEach(function (r) {
              if (r.from === uid || r.to === uid) requests.delete(r.id);
            });
            Array.from(blocks).forEach(function (k) {
              var pr = JSON.parse(k); if (pr[0] === uid || pr[1] === uid) blocks.delete(k);
            });
            Array.from(notes.keys()).forEach(function (k) {
              var pr = JSON.parse(k); if (pr[0] === uid || pr[1] === uid) notes.delete(k);
            });
            Array.from(groups.values()).forEach(function (g) {
              if (g.owner === uid) groups.delete(g.id); else g.members.delete(uid);
            });
            var u = users.get(uid);
            u.card = { nameKo: '', nameEn: '', likes: [], avoids: [], notes: [], into: [], regions: [],
              drinkPrefs: [], noAlcohol: false, role: '', theme: 'ivory' };
            u.sensitive = {};
            u.archiveConsent = false;
            u.deleted = true;
            u.version = u.version + 1;
            u.updatedAt = stamp();
            return { ok: true, deleted: true };
          }),

          setSensitive: run(function (p) {
            guard();
            var u = users.get(id);
            u.sensitive = Object.assign({}, u.sensitive, p);
            if (p && p.allergyCollectConsent === false) {
              delete u.sensitive.allergies; delete u.sensitive.allergyStatus;
              follows.forEach(function (f, k) { if (JSON.parse(k)[1] === id) f.allergy = false; });
              requests.forEach(function (r) { if (r.from === id) r.disclosure.allergy = false; });
            }
          })
        },

        people: {
          get: run(function (t) {
            pair(t);
            var f = follows.get(key(id, t));
            var incoming = Array.from(requests.values()).find(function (r) { return r.from === t && r.to === id && r.status === 'pending'; });
            var outgoing = Array.from(requests.values()).find(function (r) { return r.from === id && r.to === t && r.status === 'pending'; });
            if (f) return Object.assign(basic(t), project(t, f), { view: 'following', relationship: follows.has(key(t, id)) ? 'mutual' : 'following' });
            if (incoming) return Object.assign(basic(t), project(t, incoming.disclosure), { view: 'request_stage', relationship: 'pending_in', intro: clone(incoming.intro) });
            if (outgoing) return Object.assign(identity(t), { view: 'request_stage', relationship: 'pending_out', requestId: outgoing.id, requestDirection: 'out', requestExpiresAt: outgoing.expiresAt });
            return Object.assign(identity(t), { view: 'minimal', relationship: follows.has(key(t, id)) ? 'follower' : 'none' });
          })
        },

        requests: {
          send: run(function (input) {
            var t = input.targetUserId, intro = input.intro, sourceGatheringId = input.sourceGatheringId, requestDisclosure = input.requestDisclosure;
            pair(t);
            if (sourceGatheringId && !gatherings.some(function (g) { return g.id === sourceGatheringId && g.active === true && g.members.indexOf(id) >= 0 && g.members.indexOf(t) >= 0; })) throw err('invalid_source_gathering');
            if ((rejected.get(key(id, t)) || 0) > now()) throw err('retry_later');
            if (follows.has(key(id, t))) throw err('already_following');
            if (Array.from(requests.values()).some(function (r) { return r.from === id && r.to === t && r.status === 'pending'; })) throw err('request_exists');
            var clean = {};
            ['company', 'title', 'school', 'metContext', 'intro', 'greeting'].forEach(function (k) {
              var v = (intro && intro[k] != null) ? intro[k] : '';
              if (typeof v !== 'string' || v.length > 300) throw err('invalid_input');
              if (v.trim()) clean[k] = v.trim();
            });
            var r = { id: String(++seq), from: id, to: t, status: 'pending', intro: clean, disclosure: validate(id, requestDisclosure), sourceGatheringId: sourceGatheringId || null, createdAt: stamp(), expiresAt: new Date(now() + requestDays * 86400000).toISOString() };
            requests.set(r.id, r);
            return dto(r);
          }),
          list: run(function (q) {
            q = q || {};
            guard();
            var rows = Array.from(requests.values())
              .filter(function (r) { return (q.direction === 'in' ? r.to === id : r.from === id) && !denied(r.from, r.to); })
              .map(dto);
            var counts = {};
            ['pending', 'accepted', 'rejected', 'cancelled', 'expired'].forEach(function (s) { counts[s] = rows.filter(function (r) { return r.status === s; }).length; });
            var out = page(rows.filter(function (r) { return !q.status || r.status === q.status; }), q);
            out.counts = counts; out.status = q.status || null;
            return out;
          }),
          cancel: run(function (r) { var x = getReq(r); if (x.from !== id) throw err('permission_denied'); return terminal(x, 'cancelled'); }),
          setDisclosure: run(function (r, p) { var x = getReq(r); if (x.from !== id) throw err('permission_denied'); x.disclosure = validate(id, p); return dto(x); }),
          respond: run(function (r, d, o) {
            var x = getReq(r);
            if (x.to !== id) throw err('permission_denied');
            if (['accept', 'reject'].indexOf(d) < 0) throw err('invalid_input');
            if (d === 'accept') follows.set(key(x.from, id), Object.assign(validate(id, (o || {}).permissions), { since: stamp() }));
            if (d === 'accept') { archives.delete(key(x.from, id)); tombstones.delete(key(x.from, id)); }
            if (d === 'reject') rejected.set(key(x.from, id), now() + retryDays * 86400000);
            return terminal(x, d === 'accept' ? 'accepted' : 'rejected');
          })
        },

        permissions: {
          get: run(function (t) {
            pair(t);
            var p = follows.get(key(t, id));
            if (!p) throw err('not_followed');
            return Object.assign({ userId: t }, p);
          }),
          set: run(function (t, p) {
            pair(t);
            if (!follows.has(key(t, id))) throw err('not_followed');
            follows.set(key(t, id), Object.assign({}, follows.get(key(t, id)), validate(id, p)));
            return Object.assign({ userId: t }, perms(p));
          })
        },

        followers: {
          list: run(function (q) {
            guard();
            var rows = Array.from(users.keys()).filter(function (t) { return follows.has(key(t, id)); })
              .map(function (t) { return Object.assign(identity(t), { permissions: clone(follows.get(key(t, id))) }); });
            return page(rows, q);
          }),
          remove: run(function (t) { pair(t); drop(t, id); })
        },

        following: {
          list: run(function (q) {
            guard();
            var rows = Array.from(users.keys()).filter(function (t) { return follows.has(key(id, t)); })
              .map(function (t) {
                return Object.assign(basic(t), {
                  permissions: clone(follows.get(key(id, t))),
                  note: notes.get(key(id, t)) || null,
                  groups: ownGroups().filter(function (g) { return g.members.has(t); }).map(function (g) { return { id: g.id, name: g.name }; }),
                  since: follows.get(key(id, t)).since,
                  updatedAt: users.get(t).updatedAt
                });
              });
            var out = page(rows, q); out.total = rows.length; return out;
          }),
          remove: run(function (t) { pair(t); drop(id, t); })
        },

        search: {
          profiles: run(function (q) {
            q = q || {};
            guard();
            var n = String(q.query || '').normalize('NFKC').toLowerCase().trim().replace(/^@/, '');
            var rows = n ? Array.from(users.keys()).filter(function (t) {
              if (t === id || !users.get(t).isPermanent || denied(id, t)) return false;
              var u = users.get(t);
              var hay = [];
              if (q.mode !== 'name') hay.push(u.handle);
              if (q.mode !== 'handle' && (u.searchable == null ? nameSearch : u.searchable)) hay.push(u.card.nameKo, u.card.nameEn);
              return hay.some(function (v) { return String(v || '').normalize('NFKC').toLowerCase().indexOf(n) >= 0; });
            }).map(function (t) {
              var rel = follows.has(key(id, t))
                ? (follows.has(key(t, id)) ? 'mutual' : 'following')
                : Array.from(requests.values()).some(function (r) { return r.from === id && r.to === t && r.status === 'pending'; }) ? 'pending_out'
                : Array.from(requests.values()).some(function (r) { return r.from === t && r.to === id && r.status === 'pending'; }) ? 'pending_in'
                : follows.has(key(t, id)) ? 'follower' : 'none';
              return Object.assign(identity(t), { relationship: rel });
            }) : [];
            return page(rows, q);
          })
        },

        notes: {
          get: run(function (t) { active(t); return { note: notes.get(key(id, t)) || null, updatedAt: null }; }),
          save: run(function (t, v) {
            active(t);
            if (typeof v !== 'string' || v.length > 500) throw err('invalid_input');
            notes.set(key(id, t), v.trim());
            return { note: v.trim(), updatedAt: stamp() };
          }),
          remove: run(function (t) { active(t); notes.delete(key(id, t)); })
        },

        groups: {
          list: run(function () { guard(); return ownGroups().map(gd); }),
          create: run(function (name) {
            guard(); name = String(name).trim();
            if (!name || name.length > 40 || ownGroups().some(function (g) { return g.name === name; })) throw err('invalid_input');
            var g = { id: 'g' + (++seq), owner: id, name: name, members: new Set() };
            groups.set(g.id, g);
            return gd(g);
          }),
          rename: run(function (i, name) {
            guard(); var g = group(i); name = String(name).trim();
            if (!name || name.length > 40 || ownGroups().some(function (x) { return x.id !== i && x.name === name; })) throw err('invalid_input');
            g.name = name; return gd(g);
          }),
          remove: run(function (i) { guard(); group(i); groups.delete(i); }),
          setMembers: run(function (i, ids) { guard(); var g = group(i); ids.forEach(active); g.members = new Set(ids); return gd(g); }),
          setForPerson: run(function (t, ids) {
            active(t); ids.forEach(group);
            ownGroups().forEach(function (g) { if (ids.indexOf(g.id) >= 0) g.members.add(t); else g.members.delete(t); });
          })
        },

        archives: {
          list: run(function (q) {
            guard();
            var rows = Array.from(archives.entries())
              .filter(function (e) { return JSON.parse(e[0])[0] === id; })
              .map(function (e) {
                var k = e[0], x = e[1];
                return Object.assign(clone(x), {
                  note: notes.get(k) || null,
                  groups: ownGroups().filter(function (g) { return g.members.has(x.userId); }).map(function (g) { return { id: g.id, name: g.name }; })
                });
              });
            return page(rows, q);
          }),
          remove: run(function (t) { guard(); if (!archives.has(key(id, t))) throw err('not_found'); drop(id, t, false); })
        },

        blocks: {
          list: run(function (q) {
            guard();
            var rows = Array.from(blocks).map(JSON.parse).filter(function (p) { return p[0] === id; }).map(function (p) { return identity(p[1]); });
            return page(rows, q);
          }),
          add: run(function (t) {
            pair(t);
            blocks.add(key(id, t));
            drop(id, t, false); drop(t, id, false);
            Array.from(requests.values()).forEach(function (r) {
              if (r.status === 'pending' && ((r.from === id && r.to === t) || (r.from === t && r.to === id))) terminal(r, 'cancelled');
            });
            return { ok: true, notified: false, gatheringPolicy: 'hide_cards' };
          }),
          remove: run(function (t) { guard(); blocks.delete(key(id, t)); return { ok: true, blocked: false, restored: false }; })
        }
      };

      var archiveRow = function (x) {
        return Object.assign({}, x, { cardStatus: 'preserved', frozen: true, lastUpdatedAt: x.updatedAt, consentVersion: policyVersion });
      };

      api.archive = {
        consent: run(function () { return { allowArchive: users.get(id).archiveConsent === true, policyVersion: policyVersion, reconsentRequired: false }; }),
        setConsent: run(async function (v, version) {
          if (v && version !== policyVersion) throw err('policy_version_mismatch');
          await api.profile.setArchiveConsent(v);
          return { ok: true, allowArchive: v, policyVersion: policyVersion };
        }),
        list: run(async function (q) {
          q = q || {};
          var all = [], cursor = null;
          do {
            var r = await api.archives.list({ limit: 20, cursor: cursor });
            all.push.apply(all, r.items);
            cursor = r.nextCursor;
          } while (cursor);
          var items = all.map(archiveRow).concat(Array.from(tombstones).filter(function (e) { return JSON.parse(e[0])[0] === id; }).map(function (e) {
            var k = e[0], x = e[1];
            return Object.assign({}, x, { frozen: true, note: notes.get(k) || null, groups: ownGroups().filter(function (g) { return g.members.has(x.userId); }).map(function (g) { return { id: g.id, name: g.name }; }) });
          })).filter(function (x) { return (q.groupIds || []).every(function (g) { return x.groups.some(function (y) { return y.id === g; }); }); });
          if (q.query) items = items.filter(function (x) { return [x.displayName && x.displayName.ko, x.handle, x.note].concat(x.groups.map(function (g) { return g.name; })).some(function (v) { return String(v || '').toLowerCase().indexOf(q.query.toLowerCase()) >= 0; }); });
          items.sort(function (a, b) {
            if (q.sort === 'name') return (a.displayName && a.displayName.ko || '\uffff').localeCompare(b.displayName && b.displayName.ko || '\uffff');
            if (q.sort === 'archived') return String(b.archivedAt).localeCompare(String(a.archivedAt));
            return String(b.lastUpdatedAt || '').localeCompare(String(a.lastUpdatedAt || '')) || String(b.archivedAt).localeCompare(String(a.archivedAt));
          });
          var out = page(items, q); out.total = items.length; return out;
        }),
        get: run(async function (t) {
          pair(t);
          var cursor = 0;
          do {
            var r = await api.archive.list({ limit: 50, cursor: cursor });
            var x = r.items.find(function (y) { return y.userId === t; });
            if (x) return x;
            cursor = r.nextCursor;
          } while (cursor !== null);
          throw err('not_found');
        }),
        remove: run(function (t, confirm) {
          if (confirm !== true) throw err('confirm_required');
          if (tombstones.delete(key(id, t))) return { ok: true, removed: true };
          return api.archives.remove(t);
        })
      };

      api.saveNoteWithGroups = run(function (t, v, ids) {
        active(t);
        if (typeof v !== 'string' || v.length > 500 || !Array.isArray(ids)) throw err('invalid_input');
        ids.forEach(group);
        notes.set(key(id, t), v.trim());
        ownGroups().forEach(function (g) { if (ids.indexOf(g.id) >= 0) g.members.add(t); else g.members.delete(t); });
        return { note: { userId: t, note: v.trim() }, groups: ownGroups().filter(function (g) { return g.members.has(t); }).map(gd) };
      });

      api.blocks.unblock = api.blocks.remove;

      var privateScope = function (t) {
        return denied(id, t) || (!follows.has(key(id, t)) && !follows.has(key(t, id)) && !archives.has(key(id, t)) && !tombstones.has(key(id, t)));
      };
      api.privateRecords = {
        list: run(function () {
          return Array.from(users.keys()).filter(function (t) { return t !== id && privateScope(t); })
            .map(function (t) {
              return { userId: t, note: notes.get(key(id, t)) || null, updatedAt: null, groups: ownGroups().filter(function (g) { return g.members.has(t); }).map(function (g) { return { id: g.id, name: g.name }; }) };
            }).filter(function (x) { return x.note || x.groups.length; });
        }),
        remove: run(function (t) {
          if (!privateScope(t)) throw err('not_blocked');
          notes.delete(key(id, t));
          ownGroups().forEach(function (g) { g.members.delete(t); });
          return { ok: true, removed: true };
        }),
        removeFromGroup: run(function (t, g) {
          if (!privateScope(t)) throw err('not_blocked');
          group(g).members.delete(t);
          return { ok: true };
        })
      };

      api.gatherings = {
        list: run(function (q) {
          guard();
          var items = gatherings.filter(function (g) { return g.members.indexOf(id) >= 0; }).map(function (g) {
            return {
              id: g.id, slug: g.slug || g.id, title: g.title || '가상 모임', date: g.date || null,
              dateTbd: (g.dateTbd === true) || !g.date, description: g.description || '',
              status: g.active ? 'active' : 'closed', role: g.host === id ? 'host' : 'guest', memberCount: g.members.length,
              myCardColor: (g.cards && g.cards[id]) ? g.cards[id].cardColor : null,
              myCardColorVersion: (g.cards && g.cards[id]) ? g.cards[id].version : null,
              createdAt: g.createdAt || null, expiresAt: g.expiresAt || null, lastActivityAt: g.lastActivityAt || null
            };
          });
          var out = page(items, q); out.total = items.length; return out;
        })
      };

      api.demoRoom = {
        roster: run(function (slug) {
          var g = gatherings.find(function (x) { return (x.slug || x.id) === slug && x.members.indexOf(id) >= 0; });
          if (!g) throw err('not_found');
          return g.members.map(function (t) {
            var access = blocks.has(key(id, t)) ? 'blocked_by_me' : denied(id, t) ? 'unavailable' : 'visible';
            var out = {
              displayName: String(users.get(t).card.nameKo || users.get(t).card.nameEn || '이름 미등록'),
              access: access
            };
            // Stage 5.4.3 — 서버 roster 와 같은 모양: visible 항목만 userId · handle(명함 없으면 null).
            if (access === 'visible') {
              out.userId = t;
              out.handle = users.get(t).handle || null;
            }
            return out;
          });
        }),
        cards: run(function (slug) {
          var g = gatherings.find(function (x) { return (x.slug || x.id) === slug && x.members.indexOf(id) >= 0; });
          if (!g) throw err('not_found');
          return g.members.filter(function (t) { return !denied(id, t); })
            .map(function (t) {
              var base = basic(t);
              var rec = g.cards && g.cards[t];
              if (rec) {
                base.card = Object.assign({}, base.card, { cardColor: rec.cardColor });
                base.cardColor = rec.cardColor;
                base.cardColorVersion = rec.version;
              }
              return Object.assign(base, project(t, (g.disclosures && g.disclosures[t]) || {}));
            });
        }),
        /** 모임 생성 — 만든 사람의 '그 시점' 현재 개인 명함 컬러를 자기 모임 명함에 상속합니다. */
        create: run(function (input) {
          var src = typeof input === 'string' ? { title: input } : (input || {});
          var title = src.title, date = src.date == null ? null : src.date, description = src.description == null ? '' : src.description;
          if (typeof title !== 'string' || !title.trim() || title.length > 80 || typeof description !== 'string' || description.length > 300) throw err('invalid_input');
          if (date !== null && (!/^\d{4}-\d{2}-\d{2}$/.test(date) || !Number.isFinite(Date.parse(date)) || new Date(date).toISOString().slice(0, 10) !== date)) throw err('invalid_input');
          var myColor = currentColorValue(users.get(id).card);
          var slug;
          do { slug = 'demo-room-' + (++seq); } while (gatherings.some(function (g) { return (g.slug || g.id) === slug; }));
          var myCard = { cardColor: myColor, version: 1, updatedAt: stamp() };
          var cardsMap = {}; cardsMap[id] = myCard;
          gatherings.push({ id: slug, slug: slug, title: title.trim(), date: date, dateTbd: date === null, description: description.trim(), active: true,
            members: [id], host: id, cards: cardsMap });
          return { slug: slug, myCardColor: myColor, version: 1, date: date, dateTbd: date === null, description: description.trim() };
        }),
        /** Stage 5.4.2 — 모임 날짜·설명 수정(호스트만). 종료된 모임은 수정 불가. */
        update: run(function (slug, details) {
          var g = gatherings.find(function (x) { return (x.slug || x.id) === slug; });
          if (!g) throw err('not_found');
          if (g.host !== id) throw err('not_host');
          if (g.active === false) throw err('gathering_closed');
          var src = details || {};
          var date = src.date == null || src.date === '' ? null : src.date;
          if (src.dateTbd === true) date = null;
          if (date !== null && (!/^\d{4}-\d{2}-\d{2}$/.test(date) || !Number.isFinite(Date.parse(date)) || new Date(date).toISOString().slice(0, 10) !== date)) throw err('invalid_input');
          var description = src.description == null ? (g.description || '') : src.description;
          if (typeof description !== 'string' || description.length > 300) throw err('invalid_input');
          g.date = date; g.dateTbd = date === null; g.description = description.trim();
          return { ok: true, gatheringId: g.id, slug: g.slug || g.id, date: g.date, dateTbd: g.dateTbd, description: g.description };
        }),
        join: run(function (slug) {
          var g = gatherings.find(function (x) { return (x.slug || x.id) === slug && x.active; });
          if (!g) throw err('not_found');
          if (g.members.indexOf(id) < 0) g.members.push(id);
          if (!g.cards) g.cards = {};
          if (!g.cards[id]) {
            // 참여자도 자기 개인 컬러를 자기 모임 명함에 상속(그 시점 값)
            g.cards[id] = { cardColor: currentColorValue(users.get(id).card), version: 1, updatedAt: stamp() };
          }
          return { slug: slug, myCardColor: g.cards[id].cardColor, version: g.cards[id].version };
        }),
        /** Stage 4B.3 (개정) — '내 모임 명함' 컬러만 변경(호스트·참석자 모두 자기 것만).
         *  · 다른 참석자(호스트 포함)의 기록은 건드리지 않습니다.
         *  · R-02: expectedVersion 은 필수 — 없으면 version_required, 음수는 invalid_input. */
        setMyCardColor: run(function (slug, color, opts) {
          var norm = normalizeColor(color);
          if (!norm) throw err('invalid_input');
          var g = gatherings.find(function (x) { return (x.slug || x.id) === slug; });
          if (!g) throw err('not_found');
          if (g.members.indexOf(id) < 0) throw err('not_member');
          if (g.active === false) throw err('gathering_closed');
          var rec = g.cards && g.cards[id];
          if (!rec) throw err('not_found');
          var expected = (opts && typeof opts.expectedVersion === 'number' && isFinite(opts.expectedVersion))
            ? opts.expectedVersion : null;
          if (expected === null) throw err('version_required');
          if (expected < 0) throw err('invalid_input');
          if (expected !== rec.version) {
            throw err('version_conflict', { serverVersion: rec.version, serverCardColor: rec.cardColor });
          }
          rec.cardColor = norm;
          rec.version = rec.version + 1;
          rec.updatedAt = stamp();
          g.lastActivityAt = stamp();
          return { ok: true, gatheringId: g.id, slug: g.slug || g.id, cardColor: norm, version: rec.version };
        })
      };

      api.subscribe = function (handler) {
        var onChange = typeof handler === 'function' ? handler : handler.onChange;
        var f = function () { onChange({ table: 'network', event: 'invalidate' }); };
        listeners.add(f);
        return function () { listeners.delete(f); };
      };

      var wrapped = {
        profile: ['setSearchable', 'setSensitive', 'setArchiveConsent', 'setCardColor', 'deleteAll'],
        archive: ['setConsent', 'remove'],
        requests: ['send', 'respond', 'cancel', 'setDisclosure'],
        following: ['remove'], followers: ['remove'], permissions: ['set'],
        blocks: ['add', 'remove', 'unblock'],
        privateRecords: ['remove', 'removeFromGroup'],
        demoRoom: ['create', 'join', 'setMyCardColor', 'update']
      };
      Object.keys(wrapped).forEach(function (ns) {
        wrapped[ns].forEach(function (m) {
          var fn = api[ns][m];
          api[ns][m] = function () {
            var args = arguments;
            return Promise.resolve(fn.apply(null, args)).then(function (r) { notify(); return r; });
          };
        });
      });

      // R3-I01 후속(2026-12-27): 검수용 목업 어댑터임을 명시한다 — Menu Guide 가 이 값(true)을 볼 때만 demo 폴백을 허용한다.
      api.isMock = true;

      return api;
    }

    return { adapter: adapter, __mock: true };
  }

  return { create: create, normalizeColor: normalizeColor, DEFAULT_CARD_COLOR: DEFAULT_CARD_COLOR, PRESETS: PRESETS };
});
