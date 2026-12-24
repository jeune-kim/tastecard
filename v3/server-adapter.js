/* ============================================================
   TasteCard v3 — 서버 어댑터 UI 브리지 (v3/server-adapter.js) · Stage 5.3
   ------------------------------------------------------------
   UI 모듈(v3/ui/*)은 MemoryAdapter 와 같은 모양의 어댑터를 받습니다.
   이 파일은 실제 Supabase 프로젝트(v3 스키마 + v2.4 모임 RPC)에 맞춘 어댑터를 만듭니다.

     TasteCardV3.ServerAdapter.create({
       rpc:    TasteCardStore.rpcRaw,        // v3 RPC 통로 (storage.js)
       select: TasteCardStore.selectRaw,     // 읽기 전용 뷰 조회 (cards_view 등)
       session: () => ({ userId, isPermanent, handle }),
       auth:   TasteCardStore.auth           // 선택
     })

   · v3 계약 메서드(profile·people·requests·following·followers·permissions·blocks·
     notes·groups·privateRecords·archive·search·gatherings.list)는 StoreV3(v3/store-v3.js)를 그대로 씁니다.
   · 모임방(v2.4 RPC + cards_view)과 몇 가지 DTO 보정만 이 파일이 맡습니다.
   · 권한은 서버(RLS·SECURITY DEFINER RPC)가 단일 출처입니다. 여기서는 표현만 바꿉니다.
   ============================================================ */
(function (global, factory) {
  var api = factory(global);
  if (typeof module === 'object' && module.exports) module.exports = api;
  else {
    global.TasteCardV3 = global.TasteCardV3 || {};
    global.TasteCardV3.ServerAdapter = api;
  }
})(typeof window !== 'undefined' ? window : globalThis, function (global) {
  'use strict';

  /**
   * Stage 5.4.1 — Realtime Private Broadcast 최소 신호 구독 팩토리.
   *   · 원본 테이블(postgres_changes) 구독을 완전히 없앴습니다 — Stage 5.4 실측상
   *     postgres_changes 의 DELETE 이벤트는 RLS 필터 없이 모든 구독자에게 갑니다.
   *   · DB 트리거가 realtime.send(payload {"kind":"follow_request_changed"}, 'signal',
   *     'user:<uid>', true) 로 보낸 "바뀜" 신호만 받습니다. 신호에는 관계·id·카드 데이터가 없습니다.
   *   · 채널: topic 'user:<본인 uid>' · config { private: true } — 수신 권한은 realtime.messages
   *     RLS(select, topic = 'user:' || auth.uid())가 서버에서 강제합니다.
   *   · 수신 payload 는 화면에 쓰지 않고 "바뀜" 신호로만 씁니다(UI 는 다시 조회 · 어댑터는 캐시 없음).
   *   · 사용: ServerAdapter.create({ ..., realtimeClient: sb }) (session 의 userId 로 토픽 결정)
   *          또는 realtime: ServerAdapter.createRealtime({ client: sb, userId: '...' })
   *   · 반환: realtimeImpl({ onChange }) → unsubscribe 함수. client.channel 이 없으면 오류.
   *   · 로그아웃·화면 이탈 시 unsubscribe(removeChannel) → 열린 채널을 닫습니다.
   */
  function createRealtime(opts) {
    var o = opts || {};
    var client = o.client;
    var eventName = o.event || 'signal';
    var kind = o.kind || 'follow_request_changed';
    var userIdFn = typeof o.userId === 'function' ? o.userId : function () { return o.userId || null; };
    if (!client || typeof client.channel !== 'function') {
      throw new Error('Realtime client(channel)가 필요합니다.');
    }
    var seq = 0;
    return function realtimeImpl(params) {
      var p = params || {};
      var onChange = p.onChange;
      if (typeof onChange !== 'function') return function () {};
      var uid = userIdFn();
      if (!uid) return function () {};   // 세션이 없으면 구독하지 않음(재조회만)
      var topic = 'user:' + uid;
      var cancelled = false;
      var channel = null;
      function start() {
        if (cancelled) return;
        channel = client.channel(topic, { config: { private: true, broadcast: { self: false } } });
        channel = channel.on('broadcast', { event: eventName }, function () {
          // 최소 신호 — payload 를 쓰지 않고 "바뀜"만 전달합니다.
          onChange({
            type: 'request:changed',
            table: 'follow_requests',
            action: 'SIGNAL',
            kind: kind,
            at: new Date().toISOString()
          });
        });
        if (typeof channel.subscribe === 'function') channel.subscribe();
      }
      // private 채널은 join 시 access_token 이 필요합니다 — 현재 세션 토큰을 realtime 에 먼저 심습니다.
      var authClient = client.auth && typeof client.auth.getSession === 'function' ? client.auth : null;
      if (authClient && client.realtime && typeof client.realtime.setAuth === 'function') {
        Promise.resolve().then(function () { return authClient.getSession(); }).then(function (r) {
          var tok = r && r.data && r.data.session && r.data.session.access_token;
          if (tok) return client.realtime.setAuth(tok);
        }).catch(function () { /* 토큰 조회 실패 — 기존 토큰으로 시도 */ }).then(start);
      } else {
        start();
      }
      return function () {
        cancelled = true;
        try {
          if (channel && client && typeof client.removeChannel === 'function') client.removeChannel(channel);
          else if (channel && typeof channel.unsubscribe === 'function') channel.unsubscribe();
        } catch (e) { /* ignore */ }
        channel = null;
      };
    };
  }

  function create(opts) {
    var o = opts || {};
    if (typeof o.rpc !== 'function') throw new Error('rpc 통로가 필요합니다.');
    if (typeof o.select !== 'function') throw new Error('select 통로가 필요합니다.');
    var SV = global.TasteCardV3 && global.TasteCardV3.StoreV3;
    if (!SV) throw new Error('StoreV3 가 필요합니다.');

    var rpc = o.rpc, select = o.select;
    var sessionFn = typeof o.session === 'function' ? o.session : function () {
      return { userId: null, isPermanent: false, handle: null };
    };
    // Stage 5.4.1 — 실시간은 Private Broadcast 최소 신호만: topic 'user:<본인 uid>' · private 채널.
    //   o.realtime(함수)을 그대로 쓰거나, o.realtimeClient(Supabase client)를 주면 createRealtime 로 만듭니다.
    var realtimeImpl = typeof o.realtime === 'function' ? o.realtime
      : (o.realtimeClient ? createRealtime({ client: o.realtimeClient, userId: function () { return (sessionFn() || {}).userId || null; } }) : null);
    var base = SV.create({ rpc: rpc, session: sessionFn, auth: o.auth || null, realtime: realtimeImpl });
    var state = { policyVersion: null };

    function call(name, args) {
      return Promise.resolve()
        .then(function () { return rpc(name, args || {}); })
        .catch(function (err) { throw SV.normalizeError(err); })
        .then(function (data) {
          if (data && data.ok === false && data.hint) {
            var extra = { raw: name + ':' + data.hint };
            if (data.hint === 'version_conflict') extra.details = {
              serverCard: data.serverCard, serverVersion: data.serverVersion, serverCardColor: data.serverCardColor
            };
            throw SV.tc3Error(data.hint, data.hint, extra);
          }
          return data;
        });
    }

    /* ---------- 프로필 (정책 버전 보정 + cardColor 위치 통일) ---------- */
    var profile = {
      get: function () {
        return base.profile.get().then(function (p) {
          p = p || {};
          p.card = p.card || {};
          if (p.cardColor && !p.card.cardColor) p.card.cardColor = p.cardColor;
          if (p.policy && p.policy.version) state.policyVersion = p.policy.version;
          if (typeof p.isPermanent !== 'boolean') p.isPermanent = sessionFn().isPermanent === true;
          return p;
        });
      },
      save: function (card, opt) {
        return base.profile.save(card, opt).then(function (r) {
          if (r && r.card && r.cardColor && !r.card.cardColor) r.card.cardColor = r.cardColor;
          return r;
        });
      },
      setCardColor: base.profile.setCardColor,
      setSensitive: function (input) {
        var i = Object.assign({}, input || {});
        if (!i.policyVersion) i.policyVersion = state.policyVersion || null;
        return base.profile.setSensitive(i);
      },
      setSearchable: function (enabled, policyVersion) {
        return base.profile.setSearchable(enabled, policyVersion || state.policyVersion || null);
      },
      setHandle: base.profile.setHandle,
      handleAvailable: base.profile.handleAvailable,
      suggestHandle: base.profile.suggestHandle,
      deleteAll: base.profile.deleteAll,
      importLocal: base.profile.importLocal
    };

    /* ---------- 그룹 목록 — UI 가 쓰는 userIds 를 그룹별 팔로잉 조회로 채웁니다 ---------- */
    var groups = {
      list: function () {
        return call('tastecard_v3_list_groups').then(function (d) {
          var items = (d && d.items) || [];
          return Promise.all(items.map(function (g) {
            return base.following.list({ groupIds: [g.id], limit: 20 }).then(function (r) {
              return Object.assign({}, g, { userIds: (r.items || []).map(function (x) { return x.userId; }) });
            }).catch(function () { return Object.assign({}, g, { userIds: [] }); });
          }));
        });
      },
      create: base.groups.create,
      rename: base.groups.rename,
      remove: base.groups.remove,
      setMembers: base.groups.setMembers,
      setForPerson: base.groups.setForPerson
    };

    /* ---------- 모임 목록 ---------- */
    function enrichGathering(it) {
      it.date = it.date || null;
      // Stage 5.4.2 — 날짜·설명 DTO: dateTbd(날짜 미정) · description 매핑
      it.dateTbd = (it.dateTbd === true) || (it.date_tbd === true) || !it.date;
      if (it.dateTbd) it.date = null;
      it.description = typeof it.description === 'string' ? it.description : '';
      if (it.role === 'host' && it.inviteCode === undefined) {
        return call('tastecard_get_invite_token', { p_gathering: it.id }).then(function (t) {
          if (t && t.invite_token) it.inviteCode = t.slug + '.' + t.invite_token;
          return it;
        }).catch(function () { return it; });
      }
      return Promise.resolve(it);
    }

    function listAllGatherings() {
      var out = [];
      return (function next(cursor) {
        return base.gatherings.list({ cursor: cursor, limit: 50 }).then(function (r) {
          out = out.concat(r.items || []);
          if (r.nextCursor == null) return out;
          return next(r.nextCursor);
        });
      })(0);
    }

    function findGathering(slugOrId) {
      var key = String(slugOrId == null ? '' : slugOrId);
      return listAllGatherings().then(function (items) {
        var g = null;
        for (var i = 0; i < items.length; i++) {
          if (items[i].slug === key || items[i].id === key) { g = items[i]; break; }
        }
        if (!g) throw SV.tc3Error('not_found', '모임을 찾을 수 없습니다.');
        return g;
      });
    }

    var UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
    function isValidDateOnly(s) {
      if (!/^\d{4}-\d{2}-\d{2}$/.test(String(s || ''))) return false;
      var d = new Date(String(s) + 'T00:00:00Z');
      return !isNaN(d.getTime()) && d.toISOString().slice(0, 10) === String(s);
    }
    function resolveGatheringId(slugOrId) {
      var key = String(slugOrId == null ? '' : slugOrId);
      if (UUID_RE.test(key)) return Promise.resolve(key);
      return findGathering(key).then(function (g) { return g.id; });
    }

    /* ---------- 모임 카드 (cards_view → UI DTO) ---------- */
    function mapRoomCard(r, handle, mine) {
      var color = r.card_color || null;
      var card = {
        nameKo: r.name_ko || '', nameEn: r.name_en || '',
        likes: r.likes || [], avoids: r.avoids || [], notes: r.notes || [],
        into: r.into || [], regions: r.regions || [],
        drinkPrefs: r.drink_preferences || [], noAlcohol: r.no_alcohol === true,
        role: r.role || '', theme: r.theme || 'ivory', cardColor: color
      };
      var allergy;
      if (r.allergy_state === 'listed' && (r.allergies || []).length) allergy = { state: 'disclosed', items: r.allergies.slice() };
      else if (r.allergy_state === 'none') allergy = { state: 'explicit_none' };
      else allergy = { state: 'not_disclosed' };
      var contact = (r.contact_shared && r.contact) ? { state: 'shared', value: r.contact } : { state: 'not_shared' };
      var out = {
        userId: r.owner_id, handle: handle || null,
        displayName: { ko: card.nameKo, en: card.nameEn },
        card: card, cardColor: color,
        contact: contact, allergy: allergy
      };
      if (mine && mine.exists) {
        out.cardColor = mine.cardColor || color;
        out.card.cardColor = out.cardColor;
        out.cardColorVersion = typeof mine.version === 'number' ? mine.version : null;
      }
      return out;
    }

    function roomCards(g) {
      return select('cards_view', function (q) {
        return q.select('*').eq('gathering_id', g.id).order('created_at', { ascending: true });
      }).then(function (rows) {
        var me = sessionFn() || {};
        var wantMine = false;
        for (var i = 0; i < rows.length; i++) if (rows[i].owner_id === me.userId) wantMine = true;
        var mineP = wantMine
          ? call('tastecard_v3_get_my_gathering_card', { p_gathering: g.id }).catch(function () { return null; })
          : Promise.resolve(null);
        // Stage 5.4.3: 카드마다 get_shared_profile 을 부르지 않고, room-view 가 이미 불러오는 roster RPC 응답의
        //   visible 항목 handle 을 씁니다. 개인 명함이 없는(익명) 참석자는 handle=null 뿐 오류 조회가 없습니다
        //   (프로필 없는 참석자에서 나던 400 not_found 콘솔 오류 제거).
        //   roster RPC 가 없는 구 스키마(missing_rpc)에서만 예전처럼 카드별 조회로 폴백합니다.
        var handlesP = rosterFromServer(g.id).then(function (list) {
          var byUser = {};
          list.forEach(function (it) { if (it.userId) byUser[it.userId] = it.handle || null; });
          return rows.map(function (r) {
            if (r.owner_id === me.userId) return me.handle || byUser[r.owner_id] || null;
            return byUser[r.owner_id] || null;
          });
        }).catch(function () {
          return Promise.all(rows.map(function (r) {
            if (r.owner_id === me.userId) return Promise.resolve(me.handle || null);
            return call('tastecard_v3_get_shared_profile', { p_user: r.owner_id })
              .then(function (p) { return (p && p.handle) || null; })
              .catch(function () { return null; });
          }));
        });
        return Promise.all([mineP, handlesP]).then(function (pair) {
          return rows.map(function (r, idx) {
            return mapRoomCard(r, pair[1][idx], r.owner_id === me.userId ? pair[0] : null);
          });
        });
      });
    }

    /* ---------- 모임 카드 저장 payload (camelCase 카드 → v2.4 p_payload) ---------- */
    function toGatheringPayload(card) {
      var c = card || {};
      return {
        name_ko: c.nameKo || c.name_ko || '',
        name_en: c.nameEn || c.name_en || '',
        role: c.role || '',
        likes: c.likes || [], avoids: c.avoids || [], notes: c.notes || [],
        into: c.into || [], regions: c.regions || [],
        drink_preferences: c.drinkPrefs || c.drink_preferences || [],
        no_alcohol: (c.noAlcohol !== undefined ? c.noAlcohol : c.no_alcohol) === true,
        contact: c.contact || '',
        allergies: c.allergies || [],
        allergy_none: (c.allergyNone !== undefined ? c.allergyNone : c.allergy_none) === true,
        theme: (c.theme === 'obsidian') ? 'obsidian' : 'ivory'
      };
    }

    var gatherings = {
      list: function (q) {
        return base.gatherings.list(q || {}).then(function (r) {
          return Promise.all((r.items || []).map(enrichGathering)).then(function (items) {
            r.items = items;
            return r;
          });
        });
      },
      myCard: function (slugOrId) {
        return resolveGatheringId(slugOrId).then(function (gid) { return base.gatherings.myCard(gid); });
      },
      setMyCardColor: function (slugOrId, color, opt) {
        return resolveGatheringId(slugOrId).then(function (gid) {
          return base.gatherings.setMyCardColor(gid, color, opt);
        });
      }
    };

    /* ---------- Stage 5.4.1 — 모임 참석자 명단 ----------
     * 서버 RPC tastecard_v3_get_gathering_roster 가 단일 출처입니다(같은 모임 내 차단 양측 이름 표시 정책).
     *   · visible       : 명함 열람 가능(이름 표시 · userId 포함)
     *   · blocked_by_me : 내가 차단한 사용자(이름 표시 · 라벨 '내가 차단한 사용자')
     *   · unavailable   : 명함 열람 불가(피차단자에게도 같은 값 — 역방향 차단 여부를 전달하지 않음)
     * 구 스키마(roster RPC 없음 → missing_rpc)일 때만 이전 클라이언트 조립으로 폴백합니다. */
    function legacyRoster(g) {
      return Promise.all([
        roomCards(g),
        g.role === 'host' ? select('gathering_members', function (q) { return q.select('user_id').eq('gathering_id', g.id); }) : Promise.resolve(null),
        g.role === 'host' ? base.blocks.list({ limit: 50 }).catch(function () { return { items: [] }; }) : Promise.resolve(null)
      ]).then(function (t) {
        var cards = t[0], memRows = t[1], blocksPage = t[2];
        var blockIds = {};
        ((blocksPage && blocksPage.items) || []).forEach(function (b) { blockIds[b.userId] = true; });
        var seen = {}, out = [];
        cards.forEach(function (c) {
          seen[c.userId] = true;
          out.push({ userId: c.userId, displayName: c.card.nameKo || c.card.nameEn || '이름 미등록',
            access: blockIds[c.userId] ? 'blocked_by_me' : 'visible' });
        });
        if (memRows) memRows.forEach(function (m) {
          if (!seen[m.user_id]) out.push({ userId: m.user_id, displayName: '이름 미등록',
            access: blockIds[m.user_id] ? 'blocked_by_me' : 'unavailable' });
        });
        return out;
      });
    }

    function rosterFromServer(gid) {
      return Promise.resolve().then(function () {
        return rpc('tastecard_v3_get_gathering_roster', { p_gathering: gid });
      }).then(function (d) {
        if (d && d.ok === false && d.hint) {
          throw SV.tc3Error(d.hint, d.hint, { raw: 'tastecard_v3_get_gathering_roster:' + d.hint });
        }
        return ((d && d.items) || []).map(function (it) {
          var out = { displayName: it.displayName || '이름 미등록', access: it.access || 'unavailable' };
          if (it.userId) out.userId = it.userId;
          if (it.access === 'visible' && it.handle) out.handle = it.handle;
          return out;
        });
      });
    }

    var demoRoom = {
      cards: function (slug) {
        return findGathering(slug).then(roomCards);
      },
      roster: function (slug) {
        return findGathering(slug).then(function (g) {
          return rosterFromServer(g.id).catch(function (err) {
            if (err && err.code === 'missing_rpc') return legacyRoster(g);
            throw SV.normalizeError(err);
          });
        });
      },
      /** 모임 생성 — v2.4 tastecard_create_gathering(date·date_tbd·description 파라미터 포함, 4인자 호환). */
      create: function (input) {
        var src = typeof input === 'string' ? { title: input } : (input || {});
        var title = String(src.title == null ? '' : src.title).trim();
        if (!title) return Promise.reject(SV.tc3Error('invalid_input', '모임 이름을 입력해 주세요.'));
        var rawDate = src.date == null ? '' : String(src.date).trim();
        var dateOk = isValidDateOnly(rawDate);
        var tbd = src.dateTbd === true || src.date_tbd === true || !dateOk;
        var desc = typeof src.description === 'string' ? src.description : '';
        return call('tastecard_create_gathering', {
          p_title: title, p_default_region: typeof src.region === 'string' ? src.region : '', p_max_members: 30, p_adult_confirmed: true,
          p_date: tbd ? null : rawDate, p_date_tbd: tbd, p_description: desc
        }).then(function (r) {
          return { id: r.id, slug: r.slug, inviteCode: r.slug + '.' + r.invite_token, myCardColor: null, version: null,
                   date: r.date || null, dateTbd: r.date_tbd !== false, description: r.description || '' };
        });
      },
      /** Stage 5.4.2 — 모임 날짜·설명 수정(호스트만 · 서버 RPC 가 권한을 강제). */
      update: function (slugOrId, details) {
        var src = details || {};
        var rawDate = src.date == null ? '' : String(src.date).trim();
        var dateOk = isValidDateOnly(rawDate);
        var tbd = src.dateTbd === true || src.date_tbd === true || !dateOk;
        var desc = typeof src.description === 'string' ? src.description : null;
        return resolveGatheringId(slugOrId).then(function (gid) {
          return call('tastecard_v3_update_gathering_details', {
            p_gathering: gid, p_date: tbd ? null : rawDate, p_date_tbd: tbd, p_description: desc
          });
        }).then(function (r) {
          return { ok: true, gatheringId: r.gatheringId, slug: r.slug, date: r.date || null,
                   dateTbd: r.dateTbd !== false, description: r.description || '' };
        });
      },
      /** 초대 코드('slug.token' · 'slug' · 초대 링크 URL)로 참여 — begin_join_attempt → join_gathering. */
      join: function (code) {
        var raw = String(code == null ? '' : code).trim();
        var slug = raw, token = '';
        var m = raw.match(/([A-Za-z0-9_-]{4,})\s*[.|:]\s*([A-Za-z0-9_-]{8,})/);
        if (m) { slug = m[1]; token = m[2]; }
        else {
          try {
            var url = new URL(raw);
            token = url.searchParams.get('t') || url.searchParams.get('token') || '';
            var seg = url.pathname.split('/').filter(Boolean);
            if (seg.length) slug = seg[seg.length - 1];
          } catch (e) { /* 코드 문자열 */ }
        }
        slug = slug.replace(/^@/, '').replace(/^\/+/, '').toLowerCase();
        return call('tastecard_begin_join_attempt', { p_slug: slug }).then(function (att) {
          return call('tastecard_join_gathering', {
            p_slug: slug, p_invite_token: token || '', p_consent: true,
            p_contact_consent: false, p_allergy_consent: false,
            p_attempt_id: att && att.attempt_id, p_allergy_collect: false, p_adult_confirmed: true
          });
        }).then(function (r) {
          return { id: r.id, slug: r.slug, title: r.title, role: r.role, myCardColor: null, version: null };
        });
      },
      saveCard: function (slugOrId, card, opt) {
        var c = opt || {};
        return resolveGatheringId(slugOrId).then(function (gid) {
          return call('tastecard_save_card', {
            p_gathering: gid,
            p_payload: toGatheringPayload(card),
            p_consent: c.consent !== false,
            p_contact_consent: c.contactConsent === undefined ? null : !!c.contactConsent,
            p_allergy_consent: c.allergyConsent === undefined ? null : !!c.allergyConsent,
            p_allergy_collect: c.allergyCollect === undefined ? null : !!c.allergyCollect
          });
        });
      },
      leave: function (slugOrId) {
        return resolveGatheringId(slugOrId).then(function (gid) { return call('tastecard_leave_gathering', { p_gathering: gid }); });
      },
      close: function (slugOrId) {
        return resolveGatheringId(slugOrId).then(function (gid) { return call('tastecard_close_gathering', { p_gathering: gid }); });
      },
      kick: function (slugOrId, targetUserId) {
        return resolveGatheringId(slugOrId).then(function (gid) {
          return call('tastecard_kick_member', { p_gathering: gid, p_target_user: targetUserId });
        });
      },
      inviteToken: function (slugOrId) {
        return resolveGatheringId(slugOrId).then(function (gid) { return call('tastecard_get_invite_token', { p_gathering: gid }); });
      }
    };

    /* requests.list — 익명(게스트) 세션은 정식 계정 전용 v3 요청 API 가 403 이므로 빈 목록으로 답합니다(배지 갱신용). */
    var requests = Object.assign({}, base.requests, {
      list: function (q) {
        var o2 = q || {};
        if (sessionFn().isPermanent !== true) {
          return Promise.resolve({ items: [], nextCursor: null, total: 0, counts: { pending: 0, accepted: 0, rejected: 0, cancelled: 0, expired: 0 },
            direction: o2.direction === 'out' ? 'out' : 'in', status: o2.status || null });
        }
        return base.requests.list(q);
      }
    });

    return {
      session: base.session,
      auth: base.auth,
      profile: profile,
      people: base.people,
      requests: requests,
      following: base.following,
      followers: base.followers,
      permissions: base.permissions,
      blocks: base.blocks,
      search: base.search,
      notes: base.notes,
      groups: groups,
      saveNoteWithGroups: base.saveNoteWithGroups,
      privateRecords: base.privateRecords,
      archive: base.archive,
      gatherings: gatherings,
      demoRoom: demoRoom,
      account: base.account,
      subscribe: base.subscribe,
      VERSION: SV.VERSION,
      CARD_COLOR_PRESETS: SV.CARD_COLOR_PRESETS,
      normalizeCardColor: SV.normalizeCardColor
    };
  }

  return { create: create, createRealtime: createRealtime, toGatheringPayload: function (card) {
    var c = card || {};
    return {
      name_ko: c.nameKo || '', name_en: c.nameEn || '', role: c.role || '',
      likes: c.likes || [], avoids: c.avoids || [], notes: c.notes || [],
      into: c.into || [], regions: c.regions || [],
      drink_preferences: c.drinkPrefs || [], no_alcohol: c.noAlcohol === true,
      contact: c.contact || '', allergies: c.allergies || [], allergy_none: c.allergyNone === true,
      theme: c.theme === 'obsidian' ? 'obsidian' : 'ivory'
    };
  } };
});
