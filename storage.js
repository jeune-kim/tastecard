/* ============================================================
   TasteCard — storage adapter
   ------------------------------------------------------------
   하나의 API 로 두 가지 모드를 제공합니다.

     demo     : localStorage 기반. 서버 없이 즉시 동작.
                같은 브라우저의 탭끼리 실시간 동기화.
     supabase : Supabase Postgres + Realtime. 여러 사람이
                서로 다른 기기에서 같은 모임방을 본다.

   config.js 에 SUPABASE_URL / SUPABASE_ANON_KEY 를 채우면
   자동으로 supabase 모드가 됩니다. 앱 코드는 모드를 모릅니다.
   ============================================================ */
(function (global) {
  'use strict';

  var cfg = global.TASTECARD_CONFIG || {};
  var SUPABASE_URL = String(cfg.SUPABASE_URL || '').trim();
  var SUPABASE_ANON_KEY = String(cfg.SUPABASE_ANON_KEY || '').trim();
  var MODE = (SUPABASE_URL && SUPABASE_ANON_KEY) ? 'supabase' : 'demo';

  var STORAGE_KEY = 'tastecard.demo.v2';
  var SDK_URL = 'https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2/dist/umd/supabase.js';
  var ALPHABET = 'abcdefghijkmnpqrstuvwxyz23456789';

  var client = null;
  var sdkPromise = null;
  var memoryDB = null;
  var useMemory = false;
  var bc = null;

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
    var n = len || 7;
    var out = '';
    for (var i = 0; i < n; i++) {
      out += ALPHABET.charAt(Math.floor(Math.random() * ALPHABET.length));
    }
    return out;
  }

  function asArray(v) {
    if (!v) return [];
    if (Array.isArray(v)) return v.map(function (x) { return String(x).trim(); }).filter(Boolean);
    return String(v).split(',').map(function (x) { return x.trim(); }).filter(Boolean);
  }

  function normalizeCard(card) {
    card = card || {};
    return {
      name_ko: String(card.nameKo || card.name_ko || '').trim(),
      name_en: String(card.nameEn || card.name_en || '').trim(),
      likes: asArray(card.likes),
      avoids: asArray(card.avoids),
      notes: asArray(card.notes),
      into: asArray(card.into),
      regions: asArray(card.regions),
      role: String(card.role || '').trim(),
      contact: String(card.contact || '').trim(),
      theme: (card.theme === 'obsidian') ? 'obsidian' : 'ivory'
    };
  }

  function toCard(row) {
    if (!row) return null;
    return {
      id: row.id,
      gathering_id: row.gathering_id,
      client_id: row.client_id,
      nameKo: row.name_ko || '',
      nameEn: row.name_en || '',
      likes: row.likes || [],
      avoids: row.avoids || [],
      notes: row.notes || [],
      into: row.into || [],
      regions: row.regions || [],
      role: row.role || '',
      contact: row.contact || '',
      theme: row.theme === 'obsidian' ? 'obsidian' : 'ivory',
      created_at: row.created_at,
      updated_at: row.updated_at || row.created_at,
      is_sample: !!row.is_sample
    };
  }

  /* ---------- demo store ---------- */
  function blankDB() { return { v: 2, gatherings: {}, cards: {} }; }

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
      if (!raw) return blankDB();
      var db = JSON.parse(raw);
      if (!db || typeof db !== 'object') return blankDB();
      db.gatherings = db.gatherings && typeof db.gatherings === 'object' ? db.gatherings : {};
      db.cards = db.cards && typeof db.cards === 'object' ? db.cards : {};
      return db;
    } catch (e) {
      useMemory = true;
      return memoryDB || (memoryDB = blankDB());
    }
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
          auth: { persistSession: false, autoRefreshToken: false, detectSessionInUrl: false }
        });
        return client;
      }).catch(function (err) {
        sdkPromise = null;
        throw err;
      });
    }
    return sdkPromise;
  }

  function isMissingFunction(err) {
    if (!err) return false;
    var code = String(err.code || '');
    var msg = String(err.message || '');
    return code === 'PGRST202' || code === '42883' || err.status === 404 ||
      /does not exist|Could not find the function|schema cache/i.test(msg);
  }

  /* ---------- public API ---------- */
  var api = {
    mode: MODE,
    isDemo: MODE === 'demo',
    uid: uid,

    /** 로그인 없이 쓰는 앱이므로 세션은 만들지 않습니다. */
    init: function () {
      if (MODE === 'supabase') {
        return ensureSupabase().then(function () { return { mode: MODE, ok: true }; })
          .catch(function (err) { return { mode: MODE, ok: false, error: err.message }; });
      }
      readDB();
      return Promise.resolve({ mode: MODE, ok: true });
    },

    createGathering: function (input) {
      var title = String((input && input.title) || '').trim() || '새 모임';
      var region = String((input && input.defaultRegion) || '').trim();

      if (MODE === 'demo') {
        var db = readDB();
        var slug = randomSlug(7);
        var guard = 0;
        while (db.gatherings[slug] && guard++ < 50) slug = randomSlug(7);
        var g = {
          id: 'g_' + uid().slice(0, 8),
          slug: slug,
          title: title,
          default_region: region,
          created_at: nowIso()
        };
        db.gatherings[slug] = g;
        writeDB(db);
        return Promise.resolve(g);
      }

      return ensureSupabase().then(function (sb) {
        var attempt = 0;
        function tryInsert() {
          var slug = randomSlug(7);
          return sb.from('gatherings')
            .insert({ slug: slug, title: title, default_region: region })
            .select()
            .single()
            .then(function (res) {
              if (!res.error) return res.data;
              if (res.error.code === '23505' && attempt++ < 4) return tryInsert();
              throw new Error(friendly(res.error));
            });
        }
        return tryInsert();
      });
    },

    getGathering: function (slug) {
      if (!slug) return Promise.resolve(null);
      if (MODE === 'demo') {
        var db = readDB();
        return Promise.resolve(db.gatherings[slug] || null);
      }
      return ensureSupabase().then(function (sb) {
        return sb.from('gatherings').select('*').eq('slug', slug).limit(1).then(function (res) {
          if (res.error) throw new Error(friendly(res.error));
          return (res.data && res.data[0]) || null;
        });
      });
    },

    listCards: function (gatheringId) {
      if (!gatheringId) return Promise.resolve([]);
      if (MODE === 'demo') {
        var db = readDB();
        var rows = (db.cards[gatheringId] || []).slice();
        rows.sort(function (a, b) { return String(a.created_at).localeCompare(String(b.created_at)); });
        return Promise.resolve(rows.map(toCard));
      }
      return ensureSupabase().then(function (sb) {
        return sb.from('cards').select('*').eq('gathering_id', gatheringId)
          .order('created_at', { ascending: true })
          .then(function (res) {
            if (res.error) throw new Error(friendly(res.error));
            return (res.data || []).map(toCard);
          });
      });
    },

    /** 같은 client_id 의 카드는 새로 만들지 않고 갱신합니다. */
    saveCard: function (gatheringId, card, clientId) {
      var norm = normalizeCard(card);
      var cid = clientId || api.clientId();

      if (!norm.name_ko) return Promise.reject(new Error('이름을 입력해 주세요.'));

      if (MODE === 'demo') {
        var db = readDB();
        var list = db.cards[gatheringId] || [];
        var existing = null;
        for (var i = 0; i < list.length; i++) {
          if (list[i].client_id === cid) { existing = list[i]; break; }
        }
        var row;
        if (existing) {
          row = Object.assign({}, existing, norm, { updated_at: nowIso() });
          var idx = list.indexOf(existing);
          list[idx] = row;
        } else {
          row = Object.assign({ id: 'c_' + uid().slice(0, 8) }, norm, {
            gathering_id: gatheringId,
            client_id: cid,
            created_at: nowIso(),
            updated_at: nowIso()
          });
          list.push(row);
        }
        db.cards[gatheringId] = list;
        writeDB(db);
        return Promise.resolve(toCard(row));
      }

      return ensureSupabase().then(function (sb) {
        var payload = {
          name_ko: norm.name_ko,
          name_en: norm.name_en,
          likes: norm.likes,
          avoids: norm.avoids,
          notes: norm.notes,
          into: norm.into,
          regions: norm.regions,
          role: norm.role,
          contact: norm.contact,
          theme: norm.theme
        };
        return sb.rpc('tastecard_save_card', {
          p_gathering: gatheringId,
          p_client: cid,
          p_payload: payload
        }).then(function (res) {
          if (!res.error && res.data) {
            var data = Array.isArray(res.data) ? res.data[0] : res.data;
            return toCard(data);
          }
          if (res.error && !isMissingFunction(res.error)) {
            throw new Error(friendly(res.error));
          }
          // 스키마에 RPC가 없는 경우(구버전 SQL) → 단순 insert 로 폴백
          return sb.from('cards')
            .insert(Object.assign({ gathering_id: gatheringId, client_id: cid }, payload))
            .select()
            .single()
            .then(function (r2) {
              if (r2.error) throw new Error(friendly(r2.error));
              return toCard(r2.data);
            });
        });
      });
    },

    deleteCard: function (gatheringId, cardId, clientId) {
      var cid = clientId || api.clientId();
      if (MODE === 'demo') {
        var db = readDB();
        var removed = false;
        var list = (db.cards[gatheringId] || []).filter(function (c) {
          if (c.id === cardId && c.client_id === cid) { removed = true; return false; }
          return true;
        });
        db.cards[gatheringId] = list;
        writeDB(db);
        return Promise.resolve(removed);
      }
      return ensureSupabase().then(function (sb) {
        return sb.rpc('tastecard_delete_card', { p_id: cardId, p_client: cid }).then(function (res) {
          if (res.error) {
            if (isMissingFunction(res.error)) {
              throw new Error('카드 삭제는 Supabase 스키마를 최신 버전으로 실행한 뒤 사용할 수 있습니다.');
            }
            throw new Error(friendly(res.error));
          }
          return true;
        });
      });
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
      var list = (db.cards[gatheringId] || []).slice();
      var seeds = demoPeople();
      var base = Date.now() - seeds.length * 60000;
      seeds.forEach(function (p, i) {
        list.push(Object.assign({}, normalizeCard(p), {
          id: 'c_seed_' + i + '_' + uid().slice(0, 4),
          gathering_id: gatheringId,
          client_id: 'seed_' + i,
          created_at: new Date(base + i * 60000).toISOString(),
          is_sample: true
        }));
      });
      db.cards[gatheringId] = list;
      writeDB(db);
      return Promise.resolve(list.map(toCard));
    },

    clearDemoCards: function (gatheringId) {
      if (MODE !== 'demo') return Promise.resolve();
      var db = readDB();
      db.cards[gatheringId] = (db.cards[gatheringId] || []).filter(function (c) { return !c.is_sample; });
      writeDB(db);
      return Promise.resolve();
    },

    clientId: function () {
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
    },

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

  function friendly(err) {
    if (!err) return '알 수 없는 오류가 발생했습니다.';
    var msg = err.message || String(err);
    if (/relation .* does not exist/i.test(msg)) {
      return 'Supabase 테이블이 없습니다. supabase_schema.sql 을 먼저 실행해 주세요.';
    }
    if (/permission denied|row-level security/i.test(msg)) {
      return 'Supabase 쓰기 권한이 없습니다. RLS 정책을 확인해 주세요.';
    }
    if (/Failed to fetch|NetworkError/i.test(msg)) {
      return '네트워크 오류입니다. 연결을 확인한 뒤 다시 시도해 주세요.';
    }
    return msg;
  }

  function demoPeople() {
    return [
      {
        nameKo: '김소영', nameEn: 'So-young Kim',
        likes: ['이탈리안', '사시미·일식', '브런치', '와인 페어링'],
        avoids: ['과하게 매운 음식'],
        notes: ['디저트는 필수'],
        into: ['전시·미술', '필라테스'],
        regions: ['강남·서초', '한남·이태원'],
        theme: 'ivory'
      },
      {
        nameKo: '이준호', nameEn: 'Jun-ho Lee',
        likes: ['담백한 한식', '스테이크', '와인 페어링', '오마카세'],
        avoids: ['고수', '생굴'],
        notes: ['2차도 좋아요'],
        into: ['골프', '재즈바'],
        regions: ['강남·서초', '청담·압구정'],
        theme: 'obsidian'
      },
      {
        nameKo: '박서연', nameEn: 'Seo-yeon Park',
        likes: ['사시미·일식', '해산물', '태국 음식', '이탈리안'],
        avoids: ['갑각류 알레르기', '기름진 튀김'],
        notes: ['조용한 자리 선호'],
        into: ['일본 여행', '독서'],
        regions: ['강남·서초', '성수·서울숲'],
        theme: 'ivory'
      },
      {
        nameKo: '정하늘', nameEn: 'Ha-neul Jung',
        likes: ['채식', '브런치', '커피·디저트', '파스타·리조또'],
        avoids: ['유제품', '글루텐'],
        notes: ['소식 선호'],
        into: ['요가', '사진'],
        regions: ['한남·이태원', '홍대·합정'],
        theme: 'obsidian'
      },
      {
        nameKo: '최민서', nameEn: 'Min-seo Choi',
        likes: ['매운 음식', '중식', '곱창·술안주', '담백한 한식'],
        avoids: ['내장', '오이'],
        notes: ['늦게까지 괜찮아요'],
        into: ['러닝', '영화·드라마'],
        regions: ['종로·을지로', '광화문·여의도'],
        theme: 'ivory'
      },
      {
        nameKo: '한지우', nameEn: 'Ji-woo Han',
        likes: ['오마카세', '해산물', '스테이크', '내추럴 와인'],
        avoids: ['견과류 알레르기', '고수'],
        notes: ['대화 위주로'],
        into: ['마작', '가죽공예'],
        regions: ['청담·압구정', '성수·서울숲'],
        theme: 'obsidian'
      }
    ];
  }

  global.TasteCardStore = api;
})(typeof window !== 'undefined' ? window : globalThis);
