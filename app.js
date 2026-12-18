/* ============================================================
   TasteCard — app  ·  v2.4
   Vanilla JS · no build step · no framework
   ------------------------------------------------------------
   입력 7항목 : Likes · Avoid · Drink Preference · Allergy ·
                Dining Note · Into · Regions
   명함 5구획 : LIKES · AVOID · DINING NOTE · INTO · REGIONS
                (주류는 LIKES 아래, 알레르기는 AVOID 아래에 구분 표기)

   v2.4 개인정보 규칙
     · 기본 명함 공유 / 연락처 공유 / 알레르기 수집·이용 / 알레르기 모임 내 공유를
       각각 따로 받습니다. 모두 기본값은 꺼짐입니다.
     · 알레르기는 수집 동의 없이는 서버에 저장되지 않고, 공유 동의 없이는 남에게 보이지 않습니다.
     · 만 19세 이상 자기확인(신분증·생년월일 수집 없음) 후 Beta 모임에 참여할 수 있습니다.
     · 카드를 처음 저장하면 '삭제 코드'가 한 번 발급됩니다. 익명 세션을 잃어도
       모임 주소 + 코드로 내 카드 사본을 지울 수 있습니다.
     · 타인이 만든 명함은 모임방에서 PNG·링크·텍스트로 내보내지 않습니다.
       내 명함의 민감정보도 명시적으로 고를 때만 공유물에 들어갑니다.
     · 모임 요약 복사는 이름+알레르기 조합과 초대 링크를 기본으로 뺍니다.
     · 초대 토큰은 주소창·히스토리에 남기지 않습니다(history.replaceState).
   ============================================================ */
(function (global) {
  'use strict';

  var Store = global.TasteCardStore;
  var CONFIG = Object.assign({
    SUPABASE_URL: '', SUPABASE_ANON_KEY: '', PUBLIC_BASE_URL: '',
    CITY: 'SEOUL', SAMPLE_CARD: null,
    PRIVACY: { version: '2026-12-v2.4', contact: '', retentionDays: 30, graceDays: 7 }
  }, global.TASTECARD_CONFIG || {});
  var PRIVACY = Object.assign({
    version: '2026-12-v2.4', contact: '', retentionDays: 30, graceDays: 7,
    legalReviewPending: true, anonCleanupDays: 90
  }, CONFIG.PRIVACY || {});

  var CITY = CONFIG.CITY || 'SEOUL';
  var CARD_W = 1080;
  var CARD_H = 760;
  var CARD_RATIO = CARD_H / CARD_W;

  var MAX = { likes: 8, avoids: 8, notes: 5, into: 5, regions: 3, drinks: 4, allergies: 6 };
  var CONSENT_VERSION = (Store && Store.consentVersion) || '2026-12-v2.4';
  var ADULT_POLICY_VERSION = '2026-12-v2.4';
  var NON_ALCOHOL_LABEL = '논알코올';

  var PRESETS = {
    likes: ['담백한 한식', '이탈리안', '프렌치', '사시미·일식', '해산물', '스테이크', '파스타·리조또',
      '브런치', '태국 음식', '베트남 음식', '중식', '멕시칸', '오마카세',
      '와인 페어링', '내추럴 와인', '커피·디저트', '채식', '매운 음식', '곱창', '술안주'],
    avoids: ['고수', '유제품', '글루텐', '생굴',
      '내장', '과하게 매운 음식', '기름진 튀김', '과하게 단 음식', '양고기', '파', '오이', '돼지고기'],
    notes: ['소식 선호', '조용한 자리 선호', '늦게까지 괜찮아요', '2차도 좋아요',
      '디저트는 필수', '대화 위주로', '빨리 먹는 편'],
    into: ['여행', '전시·미술', '독서', '골프', '와인 공부', '마작', '가죽공예',
      '재즈바', '러닝', '필라테스', '요가', '사진', '영화·드라마', '테니스', '등산', '베이킹'],
    regions: ['강남·서초', '한남·이태원', '청담·압구정', '성수·서울숲', '광화문·여의도',
      '홍대·합정', '종로·을지로', '판교·분당', '기흥·수지', '잠실·송파'],
    drinks: ['와인', '맥주', '위스키', '하이볼', '사케', '소주', '칵테일', '전통주', '논알코올']
  };

  var LS = {
    myCard: 'tastecard.mycard.v1',
    draft: 'tastecard.draft.v1',
    cardTheme: 'tastecard.cardTheme',
    siteTheme: 'tastecard.siteTheme'
  };

  var state = {
    siteTheme: 'paper',
    cardTheme: 'ivory',
    myCard: null,
    sampleCard: null,
    buildDraft: null,
    form: null,
    sides: { sample: 'front', build: 'front', me: 'front', shared: 'front' },
    gathering: null,
    gatheringCards: [],
    editingJoin: false,
    suggestedName: '',
    unsubscribe: null,
    route: { name: 'home' },
    freshBuild: false,
    toastTimer: null,
    shareCard: null,
    joined: false,
    consent: false,
    inviteToken: null,
    myConsent: null,
    session: { userId: null, lost: false },
    // v3 호스트 브리지(Stage 4A.1) — 모임 생성 폼 프리필 · 모달 확인 Promise 취소 처리
    hostPrefill: null,
    modalCancel: null
  };

  /* ------------------------------------------------------------
     Host events — v3 UI(짚희 Stage 4A.1)가 모임 생성·참여·열기 결과를 받는 콜백 창구
     ------------------------------------------------------------ */
  var hostListeners = {};
  function hostOn(name, cb) {
    if (typeof cb !== 'function') return function () {};
    var key = String(name || '');
    (hostListeners[key] = hostListeners[key] || []).push(cb);
    return function () { hostOff(key, cb); };
  }
  function hostOff(name, cb) {
    var arr = hostListeners[String(name || '')];
    if (!arr) return;
    var i = arr.indexOf(cb);
    if (i >= 0) arr.splice(i, 1);
  }
  function hostEmit(name, payload) {
    var arr = (hostListeners[String(name || '')] || []).slice();
    arr.forEach(function (cb) {
      try { cb(payload || {}); } catch (e) { if (global.console) console.warn('[TasteCard host] ' + name, e); }
    });
    try {
      if (typeof global.CustomEvent === 'function' && global.dispatchEvent) {
        global.dispatchEvent(new global.CustomEvent('tastecard:host:' + name, { detail: payload || {} }));
      }
    } catch (e) { /* ignore */ }
  }

  /* ------------------------------------------------------------
     Utils
     ------------------------------------------------------------ */
  function $(sel, root) { return (root || document).querySelector(sel); }
  function $$(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }

  function esc(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }
  function escAttr(s) { return esc(s); }

  function str(v) { return String(v == null ? '' : v).trim(); }
  function arr(v) {
    if (!v) return [];
    if (Array.isArray(v)) return v.map(str).filter(Boolean);
    return String(v).split(',').map(str).filter(Boolean);
  }

  function isNonAlcohol(value) {
    var v = str(value);
    var lower = v.toLowerCase();
    return v === NON_ALCOHOL_LABEL || v.indexOf('무알코올') === 0 ||
      lower.indexOf('non-alcohol') === 0 || lower.indexOf('nonalcohol') === 0;
  }

  function normCard(raw) {
    raw = raw || {};
    var theme = raw.theme || raw.t;
    if (theme === 'o') theme = 'obsidian';
    if (theme === 'i') theme = 'ivory';

    var drinks = arr(raw.drinkPrefs || raw.drinkPreferences || raw.drink_preferences || raw.dp);
    var noAlcohol = !!(raw.noAlcohol || raw.no_alcohol || raw.na);
    var allergies = arr(raw.allergies || raw.al);
    var allergyNone = !!(raw.allergyNone || raw.allergy_none || raw.an);

    // 술을 마시지 않아도 '논알코올' 취향은 남깁니다(주류만 제외).
    if (noAlcohol) drinks = drinks.filter(isNonAlcohol);
    // 알레르기는 조용히 지우지 않습니다 — '없음'과 항목이 동시에 오면
    // 저장 단계에서 server/validateCard 가 거부합니다(데이터 유실 방지).

    return {
      id: raw.id || '',
      owner_id: raw.owner_id || raw.ownerId || raw.client_id || '',
      schemaVersion: Number(raw.schema_version || raw.schemaVersion || 2),
      nameKo: str(raw.nameKo || raw.name_ko || raw.ko),
      nameEn: str(raw.nameEn || raw.name_en || raw.en),
      likes: arr(raw.likes || raw.l),
      avoids: arr(raw.avoids || raw.x),
      notes: arr(raw.notes || raw.n),
      into: arr(raw.into || raw.i),
      regions: arr(raw.regions || raw.r),
      drinkPrefs: drinks,
      noAlcohol: noAlcohol,
      allergies: allergies,
      allergyNone: allergyNone,
      role: str(raw.role || raw.o),
      contact: str(raw.contact || raw.c),
      theme: theme === 'obsidian' ? 'obsidian' : 'ivory'
    };
  }

  function emptyCard() {
    return {
      nameKo: '', nameEn: '', likes: [], avoids: [], notes: [], into: [], regions: [],
      drinkPrefs: [], noAlcohol: false, allergies: [], allergyNone: false,
      role: '', contact: '', theme: state.cardTheme
    };
  }

  function hash32(text) {
    var h = 2166136261;
    for (var i = 0; i < text.length; i++) {
      h ^= text.charCodeAt(i);
      h = Math.imul(h, 16777619);
    }
    return h >>> 0;
  }

  function serialFor(card) {
    var c = normCard(card);
    var key = c.id || [c.nameKo, c.nameEn, c.likes.join(','), c.avoids.join(',')].join('|');
    var n = (hash32(key) % 999) + 1;
    return String(n).padStart(3, '0');
  }

  function b64urlEncode(text) {
    var bytes = new TextEncoder().encode(text);
    var bin = '';
    for (var i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
    return btoa(bin).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  }

  function b64urlDecode(input) {
    var s = String(input).replace(/-/g, '+').replace(/_/g, '/');
    while (s.length % 4) s += '=';
    var bin = atob(s);
    var bytes = new Uint8Array(bin.length);
    for (var i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    return new TextDecoder().decode(bytes);
  }

  /**
   * 공유용 옵션 — 연락처·알레르기는 기본으로 빠집니다.
   * opts.includeContact / opts.includeAllergies 를 true 로 줘야 들어갑니다.
   * 타인 카드(foreign)는 어떤 옵션으로도 민감정보를 넣지 않습니다.
   */
  function shareOptions(opts) {
    opts = opts || {};
    if (opts.foreign) return { includeContact: false, includeAllergies: false, foreign: true };
    return { includeContact: !!opts.includeContact, includeAllergies: !!opts.includeAllergies, foreign: false };
  }

  /** 민감정보를 옵션에 따라 비운 사본을 만듭니다(원본은 그대로). */
  function stripSensitive(card, opts) {
    var o = shareOptions(opts);
    var c = Object.assign({}, normCard(card));
    if (!o.includeContact) c.contact = '';
    if (!o.includeAllergies) { c.allergies = []; c.allergyNone = false; }
    return c;
  }

  /** v2 링크. v1 디코더는 아래 decodeCard 가 그대로 받아들입니다. */
  function encodeCard(card, opts) {
    var c = stripSensitive(card, opts);
    var payload = {
      v: 2, ko: c.nameKo, en: c.nameEn,
      l: c.likes, x: c.avoids, n: c.notes, i: c.into, r: c.regions,
      dp: c.drinkPrefs, na: c.noAlcohol ? 1 : 0,
      al: c.allergies, an: c.allergyNone ? 1 : 0,
      o: c.role, c: c.contact, t: c.theme === 'obsidian' ? 'o' : 'i'
    };
    Object.keys(payload).forEach(function (k) {
      var v = payload[k];
      if (v === '' || v === 0 || (Array.isArray(v) && !v.length)) delete payload[k];
    });
    return b64urlEncode(JSON.stringify(payload));
  }

  function decodeCard(payload) {
    try {
      // 길이 제한 — 비정상적으로 큰 공유 링크는 읽지 않습니다.
      if (typeof payload !== 'string' || payload.length < 2 || payload.length > 16384) return null;
      var decoded = b64urlDecode(payload);
      if (decoded.length > 12288) return null;
      var raw = JSON.parse(decoded);
      if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return null;

      // 자료형 검증 — 문자열/문자열 배열만 받습니다.
      var stringKeys = ['ko', 'en', 'o', 'c', 'name_ko', 'name_en', 'role', 'contact'];
      var arrayKeys = ['l', 'x', 'n', 'i', 'r', 'dp', 'al', 'likes', 'avoids', 'notes', 'into', 'regions', 'drinkPrefs', 'allergies'];
      var flagKeys = ['na', 'an', 'noAlcohol', 'allergyNone'];
      var k;
      for (k = 0; k < stringKeys.length; k++) {
        if (raw[stringKeys[k]] !== undefined && typeof raw[stringKeys[k]] !== 'string') return null;
      }
      for (k = 0; k < arrayKeys.length; k++) {
        var v = raw[arrayKeys[k]];
        if (v === undefined) continue;
        if (!Array.isArray(v) || v.length > 20) return null;
        for (var j = 0; j < v.length; j++) {
          if (typeof v[j] !== 'string' || v[j].length > 200) return null;
        }
      }
      for (k = 0; k < flagKeys.length; k++) {
        var f = raw[flagKeys[k]];
        if (f !== undefined && f !== true && f !== false && f !== 0 && f !== 1) return null;
      }
      if (raw.t !== undefined && raw.t !== 'o' && raw.t !== 'i') return null;

      var card = normCard(raw);
      if (!card.nameKo && !card.nameEn) return null;
      return card;
    } catch (e) {
      return null;
    }
  }

  function baseUrl() {
    if (CONFIG.PUBLIC_BASE_URL) return String(CONFIG.PUBLIC_BASE_URL).replace(/\/+$/, '');
    var loc = global.location;
    if (loc.protocol === 'file:') return loc.href.split('#')[0].replace('index.html', '');
    var path = loc.pathname.replace(/index\.html?$/, '').replace(/\/+$/, '');
    return loc.origin + path;
  }

  function cardUrl(card, opts) {
    return baseUrl() + '/#card=' + encodeCard(card, opts);
  }

  function gatheringUrl(g, token) {
    var slug = typeof g === 'string' ? g : (g && g.slug);
    var tk = (token !== undefined && token !== null)
      ? token
      : ((g && typeof g === 'object') ? (g.invite_token || '') : '');
    return baseUrl() + '/#g/' + slug + (tk ? ('?t=' + tk) : '');
  }

  /** 초대 코드 입력 — URL 전체 / slug?t=토큰 / slug:토큰 / slug 만 */
  function parseInviteInput(text) {
    var value = str(text);
    if (!value) return null;
    var token = '';

    // URL 안의 토큰
    var tm = value.match(/[?&]t=([A-Za-z0-9_-]{6,80})/);
    if (tm) token = tm[1];

    var m = value.match(/[#?&]\/?g[=/]([A-Za-z0-9_-]{4,40})/);
    if (m) return { slug: m[1].toLowerCase(), token: token };

    // slug?t=token / slug:token / slug/token
    m = value.match(/^([A-Za-z0-9_-]{4,40})\s*[?:]\s*([A-Za-z0-9_-]{6,80})$/);
    if (m) return { slug: m[1].toLowerCase(), token: m[2] };

    m = value.replace(/\/+$/, '').match(/^([A-Za-z0-9_-]{4,40})$/);
    if (m) return { slug: m[1].toLowerCase(), token: token };

    if (token) {
      var any = value.match(/([A-Za-z0-9_-]{4,40})/);
      if (any) return { slug: any[1].toLowerCase(), token: token };
    }
    return null;
  }

  function extractSlug(text) {
    var p = parseInviteInput(text);
    return p ? p.slug : '';
  }

  function safeName(name) {
    return String(name || 'TasteCard').replace(/[\\/:*?"<>|\s]+/g, '_').slice(0, 40);
  }

  function fmtDate(iso) {
    if (!iso) return '';
    var d = new Date(iso);
    if (isNaN(d.getTime())) return '';
    return d.getFullYear() + '. ' + (d.getMonth() + 1) + '. ' + d.getDate() + '.';
  }

  function fmtLeft(iso) {
    if (!iso) return '';
    var ms = new Date(iso).getTime() - Date.now();
    if (isNaN(ms)) return '';
    if (ms <= 0) return '만료됨';
    var days = Math.ceil(ms / 864e5);
    return days + '일 남음';
  }

  /** 차단 시각처럼 날짜+시각이 필요한 곳에 씁니다. */
  function fmtStamp(iso) {
    if (!iso) return '';
    var d = new Date(iso);
    if (isNaN(d.getTime())) return '';
    return fmtDate(iso) + ' ' + ('0' + d.getHours()).slice(-2) + ':' + ('0' + d.getMinutes()).slice(-2);
  }

  /** 익명 사용자 id 를 사람이 읽을 수 있는 짧은 형태로. */
  function shortId(id) {
    var s = String(id || '');
    return s ? s.slice(0, 8) : '--------';
  }

  function toast(message) {
    var el = $('#toast');
    if (!el) return;
    el.textContent = message;
    el.classList.add('is-on');
    clearTimeout(state.toastTimer);
    state.toastTimer = setTimeout(function () { el.classList.remove('is-on'); }, 3200);
  }

  function copyText(text) {
    if (global.navigator && navigator.clipboard && global.isSecureContext) {
      return navigator.clipboard.writeText(text).then(function () { return true; }).catch(function () { return legacyCopy(text); });
    }
    return Promise.resolve(legacyCopy(text));
  }

  function legacyCopy(text) {
    try {
      var ta = document.createElement('textarea');
      ta.value = text;
      ta.setAttribute('readonly', '');
      ta.style.position = 'fixed';
      ta.style.top = '-1200px';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.select();
      ta.setSelectionRange(0, text.length);
      var ok = document.execCommand('copy');
      document.body.removeChild(ta);
      return ok;
    } catch (e) { return false; }
  }

  function isMine(card) {
    var c = normCard(card);
    if (!state.session.userId || !c.owner_id) return false;
    return c.owner_id === state.session.userId;
  }

  /* ------------------------------------------------------------
     Theme
     ------------------------------------------------------------ */
  function readTheme() {
    try {
      var saved = localStorage.getItem(LS.siteTheme);
      if (saved === 'obsidian' || saved === 'paper') return saved;
    } catch (e) { /* ignore */ }
    if (global.matchMedia && global.matchMedia('(prefers-color-scheme: dark)').matches) return 'obsidian';
    return 'paper';
  }

  function setSiteTheme(theme, persist) {
    state.siteTheme = theme === 'obsidian' ? 'obsidian' : 'paper';
    document.documentElement.setAttribute('data-theme', state.siteTheme);
    var meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute('content', state.siteTheme === 'obsidian' ? '#141413' : '#ffffff');
    if (persist) {
      try { localStorage.setItem(LS.siteTheme, state.siteTheme); } catch (e) { /* ignore */ }
    }
  }

  function readCardTheme() {
    try {
      var v = localStorage.getItem(LS.cardTheme);
      if (v === 'obsidian' || v === 'ivory') return v;
    } catch (e) { /* ignore */ }
    return 'ivory';
  }

  function persistCardTheme(theme) {
    try { localStorage.setItem(LS.cardTheme, theme); } catch (e) { /* ignore */ }
  }

  /* ------------------------------------------------------------
     Card rendering (DOM)
     ------------------------------------------------------------ */
  var GLASS_SVG = '<svg class="spec-icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false">' +
    '<path d="M6.6 3h10.8c0 5.6-2.5 9.2-5.4 9.5-2.9-.3-5.4-3.9-5.4-9.5Z" fill="none" stroke="currentColor" stroke-width="1.2" stroke-linejoin="round"/>' +
    '<path d="M12 12.5v6.2M8.4 20.6h7.2" fill="none" stroke="currentColor" stroke-width="1.2" stroke-linecap="round"/></svg>';

  function specValue(list, kind) {
    if (!list || !list.length) {
      return '<div class="spec-value is-empty">—</div>';
    }
    var parts = list.map(function (v) {
      if (kind === 'avoid') {
        return '<span class="value-item value-avoid"><span class="x">✕</span>' + esc(v) + '</span>';
      }
      return '<span class="value-item">' + esc(v) + '</span>';
    });
    return '<div class="spec-value">' + parts.join('<span class="value-sep">·</span>') + '</div>';
  }

  /** LIKES 아래 주류 취향 — 둘 다 없으면 생략 */
  function drinkLine(c) {
    if (c.noAlcohol) {
      // '술을 마시지 않아요' + 무알코올 취향(선택) 을 함께 표기합니다.
      var extras = c.drinkPrefs.filter(function (v) { return v !== NON_ALCOHOL_LABEL; });
      var text = ['무알코올'].concat(extras).join(' · ');
      return '<div class="spec-extra"><span class="spec-icon-wrap">' + GLASS_SVG + '</span>' +
        '<span class="extra-value is-quiet">' + esc(text) + '</span></div>';
    }
    if (!c.drinkPrefs.length) return '';
    return '<div class="spec-extra"><span class="spec-icon-wrap">' + GLASS_SVG + '</span>' +
      '<span class="extra-value">' + esc(c.drinkPrefs.join(' · ')) + '</span></div>';
  }

  /** AVOID 아래 알레르기 — '알레르기 없음'과 미입력을 구분 */
  function allergyLine(c) {
    // 'allergy (none)' 은 '없음'을 고르고 항목이 비어 있을 때만 표시합니다.
    if (c.allergies.length) {
      return '<div class="spec-extra is-alert"><span class="extra-tag">ALLERGY</span>' +
        '<span class="extra-value">' + esc(c.allergies.join(' · ')) + '</span></div>';
    }
    if (c.allergyNone) {
      // '알레르기 없음'은 라벨 없이 그대로 읽히게 — 미입력과 확실히 구분됩니다.
      return '<div class="spec-extra is-alert"><span class="extra-value is-none">allergy (none)</span></div>';
    }
    return '';
  }

  function specBlock(label, list, kind, extra, wide) {
    return '<div class="spec' + (wide ? ' spec-wide' : '') + '">' +
      '<div class="spec-label">' + label + '</div>' +
      specValue(list, kind) +
      (extra || '') +
      '</div>';
  }

  /** 5구획을 행으로 배치합니다. 비어 있는 선택 구획(DINING NOTE / INTO / REGIONS)은 생략합니다. */
  function frontRows(c) {
    var rows = [];
    rows.push({
      cells: [
        specBlock('Likes · 좋아하는 음식', c.likes, 'like', drinkLine(c)),
        specBlock('Avoid · 못 먹는 음식', c.avoids, 'avoid', allergyLine(c))
      ]
    });
    var middle = [];
    if (c.notes.length) middle.push(specBlock('Dining Note · 식사 메모', c.notes, 'plain'));
    if (c.into.length) middle.push(specBlock('Lately, I\'m into…', c.into, 'plain'));
    if (middle.length) rows.push({ cells: middle });
    if (c.regions.length) rows.push({ cells: [specBlock('Regions · 선호 지역', c.regions, 'plain', '', true)], single: true });
    return rows;
  }

  function cardMarkup(card, side) {
    var c = normCard(card);
    var theme = 'theme-' + (c.theme || 'ivory');
    var serial = serialFor(c);
    var flip = side === 'back' ? ' is-flipped' : '';
    var name = c.nameKo || '이름 없음';

    return '' +
      '<div class="biz-card ' + theme + flip + '">' +
        '<div class="card-face card-front">' +
          '<div class="card-topline">' +
            '<span class="card-kicker">TASTECARD · PRIVATE PALATE</span>' +
            '<span class="card-flag">PRIVATE</span>' +
          '</div>' +
          '<div class="card-identity">' +
            '<div class="card-name">' + esc(name) + '</div>' +
            (c.nameEn ? '<div class="card-name-en">' + esc(c.nameEn) + '</div>' : '') +
          '</div>' +
          '<hr class="card-rule">' +
          '<div class="spec-grid">' +
            frontRows(c).map(function (row) {
              return '<div class="spec-row' + (row.single ? ' is-single' : '') + '">' + row.cells.join('') + '</div>';
            }).join('') +
          '</div>' +
          '<div class="card-footline">' +
            '<span class="card-foot">NO. ' + serial + ' · ' + esc(CITY) + '</span>' +
            '<span class="card-foot right">TASTECARD</span>' +
          '</div>' +
        '</div>' +
        '<div class="card-face card-back">' +
          '<div class="card-topline">' +
            '<span class="card-kicker">BUSINESS PROFILE · OPTIONAL</span>' +
            '<span class="card-flag">BACK</span>' +
          '</div>' +
          '<div class="card-identity">' +
            '<div class="card-name">' + esc(name) + '</div>' +
            (c.nameEn ? '<div class="card-name-en">' + esc(c.nameEn) + '</div>' : '') +
          '</div>' +
          '<hr class="card-rule">' +
          '<div class="back-blocks">' +
            '<div class="back-block">' +
              '<div class="spec-label">Affiliation · 소속 / 직함</div>' +
              '<div class="back-value' + (c.role ? '' : ' back-placeholder') + '">' + esc(c.role || '미등록') + '</div>' +
            '</div>' +
            '<div class="back-block">' +
              '<div class="spec-label">Contact · 연락처 / SNS</div>' +
              '<div class="back-value mono-value' + (c.contact ? '' : ' back-placeholder') + '">' + esc(c.contact || '미등록') + '</div>' +
            '</div>' +
            '<div class="back-block">' +
              '<div class="spec-label">Allergy · 알레르기</div>' +
              '<div class="back-value' + ((c.allergies.length || c.allergyNone) ? '' : ' back-placeholder') + '">' +
                esc(c.allergies.length ? c.allergies.join(' · ') : (c.allergyNone ? 'allergy (none)' : '미등록')) +
              '</div>' +
            '</div>' +
          '</div>' +
          '<div class="card-footline">' +
            '<span class="card-foot">NO. ' + serial + ' · ' + esc(CITY) + '</span>' +
            '<span class="card-foot right">TASTECARD · BACK</span>' +
          '</div>' +
        '</div>' +
      '</div>';
  }

  function renderCardInto(stage, card, side) {
    if (!stage) return;
    var current = side || stage.dataset.side || 'front';
    stage.dataset.side = current;
    stage.innerHTML = cardMarkup(card, current);
  }

  function flipStage(stage) {
    if (!stage) return;
    var side = stage.dataset.side === 'back' ? 'front' : 'back';
    stage.dataset.side = side;
    var el = stage.querySelector('.biz-card');
    if (el) el.classList.toggle('is-flipped', side === 'back');
  }

  function hasBack(card) {
    var c = normCard(card);
    return !!(c.role || c.contact || c.allergies.length || c.allergyNone);
  }

  /* ------------------------------------------------------------
     Chips
     ------------------------------------------------------------ */
  function mountChips(host, opts) {
    if (!host) return { value: (opts.selected || []).slice(), set: function () {}, count: function () { return 0; }, setDisabled: function () {} };
    var selected = (opts.selected || []).filter(Boolean).slice();
    var max = opts.max || 99;
    var addOpen = false;
    var disabled = !!opts.disabled;

    /** 이 값들은 지금 고를 수 없습니다(예: '술을 마시지 않아요' 상태의 주류). */
    function lockedNow() {
      if (typeof opts.lockedValues !== 'function') return [];
      return opts.lockedValues() || [];
    }

    function emit() {
      if (opts.onChange) opts.onChange(selected.slice());
    }

    function render() {
      var html = '';
      var locked = lockedNow();
      opts.options.forEach(function (opt) {
        var on = selected.indexOf(opt) >= 0;
        var lock = locked.indexOf(opt) >= 0;
        html += '<button type="button" class="chip' + (on ? ' is-on' : '') + (lock ? ' is-locked' : '') +
          '" data-value="' + escAttr(opt) + '" aria-pressed="' + on + '"' + (lock ? ' aria-disabled="true"' : '') + '>' +
          esc(opt) + '</button>';
      });
      selected.forEach(function (v) {
        if (opts.options.indexOf(v) < 0) {
          html += '<button type="button" class="chip is-on" data-value="' + escAttr(v) + '" aria-pressed="true">' + esc(v) + '</button>';
        }
      });
      if (!disabled) {
        if (addOpen) {
          html += '<input class="chip-input" type="text" maxlength="50" data-chip-input placeholder="직접 입력 후 Enter" aria-label="직접 입력">';
        } else {
          html += '<button type="button" class="chip chip-add" data-add>+ 직접 입력</button>';
        }
      }
      host.innerHTML = html;
      host.classList.toggle('is-disabled', disabled);
      if (addOpen && !disabled) {
        var inp = host.querySelector('[data-chip-input]');
        if (inp) { inp.focus(); bindInput(inp); }
      }
    }

    function addValue(value) {
      var v = str(value);
      if (!v) return;
      if (selected.indexOf(v) < 0) {
        if (selected.length >= max) { toast('최대 ' + max + '개까지 고를 수 있어요.'); return; }
        selected.push(v);
      }
    }

    function bindInput(inp) {
      var done = false;
      function commit() {
        if (done) return;
        done = true;
        var value = inp.value.trim();
        addOpen = false;
        if (value) addValue(value);
        render();
        emit();
      }
      inp.addEventListener('keydown', function (e) {
        if (e.key === 'Enter') { e.preventDefault(); commit(); }
        else if (e.key === 'Escape') { done = true; addOpen = false; render(); }
      });
      inp.addEventListener('blur', function () { setTimeout(commit, 0); });
    }

    host.addEventListener('click', function (e) {
      if (disabled) return;
      var target = e.target;
      if (!target || !target.closest) return;
      var addBtn = target.closest('[data-add]');
      if (addBtn) { addOpen = true; render(); return; }
      var chip = target.closest('.chip[data-value]');
      if (!chip) return;
      var value = chip.getAttribute('data-value');
      if (lockedNow().indexOf(value) >= 0) {
        toast(opts.lockedHint || '지금은 고를 수 없는 항목이에요.');
        return;
      }
      var idx = selected.indexOf(value);
      if (idx >= 0) {
        selected.splice(idx, 1);
      } else {
        if (selected.length >= max) { toast('최대 ' + max + '개까지 고를 수 있어요.'); return; }
        selected.push(value);
      }
      render();
      emit();
    });

    render();

    return {
      get value() { return selected.slice(); },
      set: function (list) { selected = (list || []).slice(); render(); emit(); },
      count: function () { return selected.length; },
      refresh: function () { render(); },
      setDisabled: function (flag, clear) {
        disabled = !!flag;
        if (disabled && clear) selected = [];
        render();
      },
      isDisabled: function () { return disabled; }
    };
  }

  /** 자유 입력 태그 (알레르기) — 쉼표/Enter 로 추가, × 로 삭제 */
  function mountTagInput(host, opts) {
    if (!host) return { value: [], set: function () {}, setDisabled: function () {} };
    opts = opts || {};
    var tags = (opts.selected || []).filter(Boolean).slice();
    var max = opts.max || 6;
    var disabled = !!opts.disabled;

    function emit() { if (opts.onChange) opts.onChange(tags.slice()); }

    function render(focusInput) {
      var html = '';
      tags.forEach(function (t, i) {
        html += '<button type="button" class="chip chip-tag is-on" data-tag-idx="' + i + '" aria-label="' + escAttr(t) + ' 삭제">' +
          esc(t) + '<span class="tag-x" aria-hidden="true">×</span></button>';
      });
      if (!disabled) {
        html += '<input class="chip-input chip-tag-input" type="text" maxlength="50" data-tag-input ' +
          'placeholder="' + escAttr(opts.placeholder || '예: 땅콩, 새우 (Enter)') + '" aria-label="알레르기 직접 입력">';
      }
      host.innerHTML = html;
      host.classList.toggle('is-disabled', disabled);
      var inp = host.querySelector('[data-tag-input]');
      if (inp) {
        bindInput(inp);
        if (focusInput) inp.focus();
      }
    }

    function add(raw) {
      var parts = String(raw || '').split(/[,、\n]/);
      parts.forEach(function (p) {
        var v = str(p).replace(/^[·\s]+|[·\s]+$/g, '');
        if (!v) return;
        if (tags.indexOf(v) >= 0) return;
        if (tags.length >= max) { toast('알레르기는 최대 ' + max + '개까지 적을 수 있어요.'); return; }
        tags.push(v.slice(0, 50));
      });
      render();
      emit();
    }

    function bindInput(inp) {
      inp.addEventListener('keydown', function (e) {
        if (e.key === 'Enter') {
          e.preventDefault();
          add(inp.value);
        } else if (e.key === 'Backspace' && !inp.value && tags.length) {
          tags.pop();
          render(true);
          emit();
        }
      });
      // 쉼표는 "입력 중"에 처리합니다 — input 을 다시 그려도 포커스가 유지되도록.
      inp.addEventListener('input', function () {
        var value = inp.value;
        if (value.indexOf(',') < 0 && value.indexOf('、') < 0) return;
        inp.dataset.skipCommit = '1';           // 이 입력은 여기서 확정 — blur 중복 커밋 방지
        var parts = value.split(/[,、]/);
        var rest = parts.pop();
        if (parts.join('').trim()) add(parts.join(','));
        var el = host.querySelector('[data-tag-input]');
        if (el) { el.value = rest; el.focus(); el.setSelectionRange(rest.length, rest.length); }
      });
      inp.addEventListener('blur', function () {
        var value = inp.value;
        if (!value.trim()) return;
        if (inp.dataset.skipCommit === '1' || !inp.isConnected) return;
        setTimeout(function () {
          if (!inp.isConnected) return;
          add(value);
        }, 0);
      });
      inp.addEventListener('paste', function (e) {
        var text = (e.clipboardData || global.clipboardData || {}).getData
          ? (e.clipboardData || global.clipboardData).getData('text') : '';
        if (text && /[,、\n]/.test(text)) {
          e.preventDefault();
          add(text);
          inp.value = '';
        }
      });
    }

    host.addEventListener('click', function (e) {
      var t = e.target;
      if (!t || !t.closest) return;
      var chip = t.closest('[data-tag-idx]');
      if (!chip || disabled) return;
      tags.splice(Number(chip.getAttribute('data-tag-idx')), 1);
      render();
      emit();
    });

    render();

    return {
      get value() { return tags.slice(); },
      set: function (list) { tags = (list || []).slice(); render(); emit(); },
      setDisabled: function (flag, clear) {
        disabled = !!flag;
        if (disabled && clear) tags = [];
        render();
      },
      isDisabled: function () { return disabled; }
    };
  }

  /* ------------------------------------------------------------
     Taste form (7 항목)
     ------------------------------------------------------------ */
  function chipsSection(key, title, en, hint) {
    return '' +
      '<div class="form-section" data-section="' + key + '">' +
        '<div class="form-section-head">' +
          '<div class="form-section-title">' + title + '<span class="en">' + en + '</span></div>' +
          '<span class="form-section-note" data-count-for="' + key + '">0 / ' + MAX[key] + '</span>' +
        '</div>' +
        (hint ? '<p class="form-section-hint">' + hint + '</p>' : '') +
        '<div class="chips" data-chips="' + key + '"></div>' +
      '</div>';
  }

  function toggleRow(key, label, help) {
    return '' +
      '<label class="toggle-row" for="toggle-' + key + '">' +
        '<span class="toggle-copy"><span class="toggle-label">' + label + '</span>' +
        (help ? '<span class="toggle-help">' + help + '</span>' : '') + '</span>' +
        '<span class="toggle">' +
          '<input type="checkbox" id="toggle-' + key + '" data-toggle="' + key + '">' +
          '<span class="toggle-track" aria-hidden="true"><span class="toggle-thumb"></span></span>' +
        '</span>' +
      '</label>';
  }

  function drinkSection() {
    return '' +
      '<div class="form-section" data-section="drinks">' +
        '<div class="form-section-head">' +
          '<div class="form-section-title">주류 취향<span class="en">Drink Preference</span></div>' +
          '<span class="form-section-note" data-note="drinks">선택</span>' +
        '</div>' +
        '<p class="form-section-hint">좋아하는 술을 골라 주세요. 명함에는 LIKES 아래에 작게 표시됩니다.</p>' +
        '<div class="chips" data-chips="drinks"></div>' +
        toggleRow('no_alcohol', '술을 마시지 않아요', '선택하면 주류는 해제되고, 논알코올 취향만 남길 수 있습니다.') +
      '</div>';
  }

  function allergySection() {
    return '' +
      '<div class="form-section" data-section="allergies">' +
        '<div class="form-section-head">' +
          '<div class="form-section-title">알레르기<span class="en">Allergy</span></div>' +
          '<span class="form-section-note" data-note="allergies">선택</span>' +
        '</div>' +
        '<p class="form-section-hint">직접 입력해 주세요(쉼표 또는 Enter). 기피 음식(Avoid)과 따로 표시됩니다.</p>' +
        '<div class="chips chips-tags" data-tags="allergies"></div>' +
        toggleRow('allergy_none', '알레르기 없음', '입력한 항목이 있으면 확인 후 지웁니다. 미입력과 구분해 allergy (none) 으로 표시됩니다.') +
      '</div>';
  }

  function nameSection() {
    return '' +
      '<div class="form-section">' +
        '<div class="form-section-head">' +
          '<div class="form-section-title">이름<span class="en">Name</span></div>' +
          '<span class="form-section-note">필수</span>' +
        '</div>' +
        '<div class="field">' +
          '<label class="field-label">한글 이름 <span class="req">*</span></label>' +
          '<input class="input" data-field="nameKo" type="text" maxlength="30" placeholder="예: 류선재" autocomplete="name" aria-label="한글 이름">' +
        '</div>' +
        '<div class="field">' +
          '<label class="field-label">영문 이름 <span class="opt">선택</span></label>' +
          '<input class="input" data-field="nameEn" type="text" maxlength="40" placeholder="예: Sun-jae Ryu" autocomplete="off" aria-label="영문 이름">' +
        '</div>' +
      '</div>';
  }

  function backFieldsSection() {
    return '' +
      '<div class="form-section">' +
        '<details class="back-details">' +
          '<summary>뒷면 정보 추가 — 소속 · 연락처 (선택)</summary>' +
          '<div class="details-body">' +
            '<div class="field">' +
              '<label class="field-label">소속 · 직함 <span class="opt">선택</span></label>' +
              '<input class="input" data-field="role" type="text" maxlength="60" placeholder="예: 디자이너 / 크리에이티브 디렉터" aria-label="소속 · 직함">' +
            '</div>' +
            '<div class="field">' +
              '<label class="field-label">연락처 · SNS <span class="opt">선택</span></label>' +
              '<input class="input" data-field="contact" type="text" maxlength="80" placeholder="예: hello@tastecard.me 또는 @instagram" aria-label="연락처 · SNS">' +
              '<p class="field-help">뒷면에만 표시됩니다. 모임방 참가자와 공유 링크를 연 사람이 볼 수 있으니 공개되어도 괜찮은 정보만 적어 주세요.</p>' +
            '</div>' +
          '</div>' +
        '</details>' +
      '</div>';
  }

  /** v2.3 공개 범위 — 기본 명함은 필수, 연락처·알레르기는 각각 선택(기본 비공개). */
  function consentBoxesHTML(compact) {
    return '<div class="consent-box" data-consent-group>' +
        '<label class="consent-check">' +
          '<input type="checkbox" id="consentShare" data-consent="shared" data-consent-required>' +
          '<span class="consent-track" aria-hidden="true"></span>' +
          '<span class="consent-copy"><b>기본 명함 공유에 동의합니다 <span class="req">*</span></b>' +
            '<span>이 모임방에 참여한 사람은 내 이름과 취향(좋아하는 음식 · 못 먹는 음식 · 주류 · 식사 메모 · 관심사 · 지역)을 볼 수 있습니다. 참여와 카드 저장에 필요합니다.</span>' +
          '</span>' +
        '</label>' +
        '<label class="consent-check consent-check-optional">' +
          '<input type="checkbox" id="consentContact" data-consent="contact">' +
          '<span class="consent-track" aria-hidden="true"></span>' +
          '<span class="consent-copy"><b>연락처 공유 <span class="opt">선택 · 기본 비공개</span></b>' +
            '<span>동의해야만 참석자가 내 연락처(뒷면)를 볼 수 있습니다. 동의하지 않아도 모임에 참여하고 명함을 만들 수 있습니다.</span>' +
          '</span>' +
        '</label>' +
        '<label class="consent-check consent-check-optional">' +
          '<input type="checkbox" id="consentAllergyCollect" data-consent="allergy_collect">' +
          '<span class="consent-track" aria-hidden="true"></span>' +
          '<span class="consent-copy"><b>알레르기 수집·이용 동의 <span class="opt">선택 · 기본 꺼짐</span></b>' +
            '<span>동의해야만 내가 적은 알레르기가 서버에 저장됩니다. 동의하지 않으면 알레르기 항목과 ‘없음’ 표시 모두 저장하지 않습니다.</span>' +
          '</span>' +
        '</label>' +
        '<label class="consent-check consent-check-optional" data-needs-collect>' +
          '<input type="checkbox" id="consentAllergy" data-consent="allergy" data-requires="allergy_collect">' +
          '<span class="consent-track" aria-hidden="true"></span>' +
          '<span class="consent-copy"><b>모임 안에서 알레르기 공유 <span class="opt">선택 · 기본 비공개</span></b>' +
            '<span>수집·이용에 동의한 뒤에만 켤 수 있습니다. 켜면 같은 모임 참석자가 내 알레르기를 보고 모임 알레르기 통계에 포함됩니다. 끄면 즉시 다른 사람에게서 사라집니다.</span>' +
          '</span>' +
        '</label>' +
        '<label class="consent-check consent-check-required-adult">' +
          '<input type="checkbox" id="consentAdult" data-consent="adult" data-consent-required>' +
          '<span class="consent-track" aria-hidden="true"></span>' +
          '<span class="consent-copy"><b>만 19세 이상입니다 <span class="req">*</span> <span class="adult-badge mono">19+</span></b>' +
            '<span>주류 취향을 함께 다루는 Beta 모임이라 스스로 확인합니다. 신분증이나 생년월일은 받지 않고, 확인했다는 사실만 기록합니다.</span>' +
          '</span>' +
        '</label>' +
        '<p class="privacy-mini">동의는 언제든 철회할 수 있고, 철회하면 참석자 화면에서 즉시 사라집니다. 알레르기 수집을 철회하면 서버에 저장된 알레르기도 삭제됩니다. 이미 복사·저장되어 외부로 전달될 수 있는 이미지나 링크까지 회수할 수는 없습니다. ' +
          '<button class="link-btn" type="button" data-privacy>개인정보 안내</button></p>' +
      '</div>';
  }

  function privacyNoticeText() {
    var contact = PRIVACY.contact
      ? PRIVACY.contact
      : '운영자 문의처가 아직 설정되지 않았습니다(config.js PRIVACY.contact).';
    return '' +
      '<h3>무엇을 모으나요</h3>' +
      '<p>이름·취향·(선택) 연락처·(선택) 알레르기만 모임방 단위로 저장합니다. 회원가입이나 이메일 수집은 없습니다.</p>' +
      '<h3>누가 볼 수 있나요</h3>' +
      '<p>같은 모임방에 초대 링크로 들어온 사람만 기본 명함을 볼 수 있습니다. 연락처는 내가 동의한 경우에만 보입니다.</p>' +
      '<p>알레르기는 두 단계로 나뉩니다. <b>수집·이용 동의</b>가 없으면 서버에 아예 저장하지 않고(‘없음’ 표시도 저장하지 않습니다), <b>모임 안 공유 동의</b>가 없으면 나만 볼 수 있습니다. 수집을 철회하면 서버의 알레르기 데이터가 즉시 삭제되고 공유도 함께 꺼집니다.</p>' +
      '<p>만 19세 이상인지는 스스로 확인합니다. 신분증이나 생년월일을 받지 않고, 확인했다는 사실과 문구 버전만 기록합니다.</p>' +
      '<p>익명 세션이라 브라우저를 바꾸거나 브라우저 데이터를 지우면 같은 사람으로 인식되지 않습니다. 이 경우 이전 카드는 수정할 수 없고, 새 익명 사용자로 다시 초대받아야 합니다.</p>' +
      '<h3>얼마나 보관하나요</h3>' +
      '<p>모임은 ' + PRIVACY.retentionDays + '일 뒤 만료되고, 만료 시 연락처·알레르기가 삭제됩니다. 만료 ' + PRIVACY.graceDays + '일 뒤에는 모임 데이터 전체가 삭제됩니다. 모임을 종료하면 민감정보는 즉시 삭제됩니다.</p>' +
      '<h3>어떻게 지우나요</h3>' +
      '<p>모임방에서 <b>카드 삭제</b> · <b>모임 나가기</b> · <b>공유 동의 철회</b>를 직접 할 수 있습니다. 방장은 모임을 종료하거나 삭제할 수 있습니다. 내 브라우저에 남은 카드·초안은 ‘내 카드’ 화면에서 지울 수 있습니다.</p>' +
      '<p>카드를 처음 저장하면 <b>삭제 코드</b>가 한 번 발급됩니다. 익명 세션을 잃어도(브라우저 데이터 삭제·기기 변경) <b>모임 주소 + 삭제 코드</b>로 그 모임의 내 카드 사본을 지울 수 있습니다. 코드는 서버에 해시로만 저장되고, 조회·수정·참여 권한은 없습니다. 코드를 입력한 기록은 대입 공격을 막기 위해 모임 주소 단위로 시간당 10회로 제한됩니다.</p>' +
      '<p>모임을 소유하지도, 참여하지도 않고 카드도 없는 <b>' + (PRIVACY.anonCleanupDays || 90) + '일 지난 익명 계정</b>은 주 1회 자동으로 정리됩니다. 정리 작업은 개인정보 없이 실행 시각·건수만 기록합니다.</p>' +
      '<h3>외부로 나갈 때</h3>' +
      '<p>공유 링크·텍스트·PNG 는 암호화가 아니며, 받은 사람이 다시 전달할 수 있습니다. 그래서 연락처·알레르기는 기본으로 빼고, 내보낼 때 직접 고른 경우에만 포함합니다. 모임 요약에는 이름+알레르기 조합과 초대 링크를 넣지 않습니다.</p>' +
      '<h3>문의</h3>' +
      '<p>' + esc(contact) + '</p>' +
      '<p class="privacy-mini">정책 버전 ' + esc(PRIVACY.version) + (PRIVACY.legalReviewPending ? ' · 법적 고지 문안은 운영 전 법률 검토가 필요합니다.' : '') + '</p>';
  }

  function openPrivacyNotice() {
    openModal('PRIVACY NOTICE', '<div class="privacy-doc">' + privacyNoticeText() + '</div>' +
      '<div class="modal-actions"><button class="btn btn-sm btn-line" type="button" data-close>닫기</button></div>');
  }

  function formHTML(compact, withConsent, opts) {
    opts = opts || {};
    var core = [
      nameSection(),
      chipsSection('likes', '좋아하는 음식', 'Likes'),
      chipsSection('avoids', '못 먹는 음식 · 기피', 'Avoid', '술·알레르기는 아래에서 따로 적습니다.'),
      drinkSection(),
      allergySection()
    ].join('');
    var extra = [
      chipsSection('notes', '식사 메모', 'Dining Note'),
      chipsSection('into', '요즘 빠진 것', 'Lately Into', '최근 재밌게 본 드라마나 영화를 넣어주셔도 좋아요!'),
      chipsSection('regions', '선호 모임 지역', 'Regions'),
      backFieldsSection()
    ].join('');
    var submitLabel = compact ? '참여하고 내 카드 완성' : '입력 완료 · 카드 완성';

    var body;
    if (compact) {
      body = core +
        '<details class="back-details" style="margin-bottom:26px">' +
          '<summary>더 채우기 — 식사 메모 · 관심사 · 지역 · 뒷면 정보 (선택)</summary>' +
          '<div class="details-body">' + extra + '</div>' +
        '</details>';
    } else {
      body = core + extra;
    }

    var consent = withConsent ? consentBoxesHTML(compact) : '';
    var scope = opts.scopeChoice ? scopeChoiceHTML(!!opts.hasPersonalCard) : '';

    return '<form class="taste-form" novalidate>' + body + consent +
      (opts.scopeChoice ? scope : '') +
      '<div class="form-actions">' +
        '<button class="btn btn-solid btn-block" type="submit">' + submitLabel + '</button>' +
      '</div>' +
      (compact ? '' : '<p class="form-note">입력한 내용은 이 브라우저에 자동 저장됩니다. 여기서 고친 내 카드는 이 브라우저의 원본에만 저장되고, 이미 참여한 모임의 카드에는 자동으로 반영되지 않습니다. 완성한 카드는 PNG로 저장하거나 링크로 공유하세요.</p>') +
      '</form>';
  }

  /**
   * 개인 TasteCard 원본과 모임용 사본 분리(v2.4) — 모임 안에서 저장할 때만 보입니다.
   * 기본값은 '이번 모임에만 적용'이고, 원본 반영은 이용자가 직접 고를 때만 일어납니다.
   */
  function scopeChoiceHTML(hasPersonalCard) {
    var personalTitle = hasPersonalCard ? '내 TasteCard에도 반영' : '내 TasteCard로 저장';
    var personalNote = hasPersonalCard
      ? '이 브라우저에 저장된 내 원본 카드를 이 내용으로 바꿉니다. 다른 모임의 카드는 그대로입니다.'
      : '이 브라우저에 내 원본 카드로도 저장합니다. 다음 모임에서 다시 쓸 수 있습니다.';
    return '<div class="scope-choice" data-scope-choice role="radiogroup" aria-label="저장 범위">' +
        '<div class="scope-head"><span class="stat-label">저장 범위</span><span class="form-section-note">SAVE TO</span></div>' +
        '<label class="scope-opt">' +
          '<input type="radio" name="cardScope" value="gathering" data-scope="gathering" checked>' +
          '<span class="scope-mark" aria-hidden="true"></span>' +
          '<span class="scope-copy"><b>이번 모임에만 적용</b><span>이 모임에 공유된 사본만 바뀝니다. 내 원본 카드와 다른 모임은 그대로입니다.</span></span>' +
        '</label>' +
        '<label class="scope-opt">' +
          '<input type="radio" name="cardScope" value="personal" data-scope="personal">' +
          '<span class="scope-mark" aria-hidden="true"></span>' +
          '<span class="scope-copy"><b>' + personalTitle + '</b><span>' + personalNote + '</span></span>' +
        '</label>' +
      '</div>';
  }

  function mountTasteForm(host, opts) {
    opts = opts || {};
    var initial = normCard(opts.initial);
    if (opts.initial && opts.initial.theme) state.cardTheme = opts.initial.theme;
    var compact = !!opts.compact;

    host.innerHTML = formHTML(compact, !!opts.withConsent, opts);

    var nameInput = $('[data-field="nameKo"]', host);
    var nameEnInput = $('[data-field="nameEn"]', host);
    var roleInput = $('[data-field="role"]', host);
    var contactInput = $('[data-field="contact"]', host);
    var noAlcoholToggle = $('[data-toggle="no_alcohol"]', host);
    var allergyNoneToggle = $('[data-toggle="allergy_none"]', host);
    var chips = {};
    var api;

    function updateCounts() {
      Object.keys(MAX).forEach(function (key) {
        var el = $('[data-count-for="' + key + '"]', host);
        if (!el) return;
        var current = chips[key] ? chips[key].count() : 0;
        el.textContent = current + ' / ' + MAX[key];
      });
      var drinkNote = $('[data-note="drinks"]', host);
      if (drinkNote) drinkNote.textContent = (noAlcoholToggle && noAlcoholToggle.checked) ? '마시지 않음' : '선택';
      var allergyNote = $('[data-note="allergies"]', host);
      if (allergyNote) allergyNote.textContent = (allergyNoneToggle && allergyNoneToggle.checked) ? '없음' : '선택';
    }

    function emit() {
      updateCounts();
      if (opts.onChange) opts.onChange(api.getValues());
    }

    if (nameInput) nameInput.value = initial.nameKo;
    if (nameEnInput) nameEnInput.value = initial.nameEn;
    if (roleInput) roleInput.value = initial.role;
    if (contactInput) contactInput.value = initial.contact;

    ['likes', 'avoids', 'notes', 'into', 'regions', 'drinks'].forEach(function (key) {
      chips[key] = mountChips($('[data-chips="' + key + '"]', host), {
        options: PRESETS[key],
        selected: key === 'drinks' ? initial.drinkPrefs : initial[key],
        max: MAX[key],
        // '술을 마시지 않아요' 상태에서도 '논알코올' 은 고를 수 있습니다.
        lockedValues: key === 'drinks'
          ? function () {
              if (!noAlcoholToggle || !noAlcoholToggle.checked) return [];
              return PRESETS.drinks.filter(function (v) { return !isNonAlcohol(v); });
            }
          : null,
        lockedHint: '‘술을 마시지 않아요’를 켜면 주류는 고를 수 없어요. 논알코올은 고를 수 있습니다.',
        onChange: emit
      });
    });
    chips.allergies = mountTagInput($('[data-tags="allergies"]', host), {
      selected: initial.allergies,
      max: MAX.allergies,
      disabled: initial.allergyNone,
      onChange: emit
    });

    if (noAlcoholToggle) noAlcoholToggle.checked = !!initial.noAlcohol;
    if (allergyNoneToggle) allergyNoneToggle.checked = !!initial.allergyNone;

    // 모순 방지 토글
    if (noAlcoholToggle) {
      noAlcoholToggle.addEventListener('change', function () {
        var on = noAlcoholToggle.checked;
        if (on && chips.drinks) {
          var kept = chips.drinks.value.filter(isNonAlcohol);
          var dropped = chips.drinks.value.length - kept.length;
          if (dropped > 0) {
            chips.drinks.set(kept);
            toast('술을 마시지 않아요로 바꿔 주류 선택을 해제했어요. 논알코올은 그대로 고를 수 있습니다.');
          }
        }
        if (chips.drinks) chips.drinks.refresh();
        updateCounts();
        emit();
      });
    }

    function applyAllergyNone(on, clear) {
      if (!allergyNoneToggle) return;
      allergyNoneToggle.checked = !!on;
      if (chips.allergies) chips.allergies.setDisabled(!!on, !!clear);
      updateCounts();
      emit();
    }

    if (allergyNoneToggle) {
      allergyNoneToggle.addEventListener('change', function () {
        var on = allergyNoneToggle.checked;
        var items = (chips.allergies && chips.allergies.value) || [];
        if (on && items.length) {
          // 항목을 지우기 전에 반드시 확인을 받습니다(조용한 데이터 유실 방지).
          allergyNoneToggle.checked = false;
          openConfirm(
            '알레르기 없음으로 바꿀까요?',
            '입력한 알레르기 항목(' + items.join(', ') + ')이 사라집니다. 저장한 뒤에는 되돌릴 수 없어요.',
            '항목 지우고 없음으로',
            function () { applyAllergyNone(true, true); }
          );
          return;
        }
        applyAllergyNone(on, on);
      });
    }

    [nameInput, nameEnInput, roleInput, contactInput].forEach(function (input) {
      if (!input) return;
      input.addEventListener('input', function () {
        input.classList.remove('is-invalid');
        emit();
      });
    });

    var shareAllergyEl = $('[data-consent="allergy"]', host);
    var collectAllergyEl = $('[data-consent="allergy_collect"]', host);
    var adultEl = $('[data-consent="adult"]', host);

    /** 수집 동의가 꺼져 있으면 공유 토글을 잠급니다(서버 규칙과 같은 상태). */
    function syncAllergyConsent(showToast) {
      if (!shareAllergyEl || !collectAllergyEl) return;
      var wrap = shareAllergyEl.closest('[data-needs-collect]');
      var blocked = !collectAllergyEl.checked;
      if (blocked && shareAllergyEl.checked) {
        shareAllergyEl.checked = false;
        if (showToast) toast('알레르기 수집·이용에 동의해야 모임 안 공유를 켤 수 있어요.');
      }
      shareAllergyEl.setAttribute('aria-disabled', blocked ? 'true' : 'false');
      if (wrap) wrap.classList.toggle('is-blocked', blocked);
    }

    var consentEls = $$('[data-consent]', host);
    consentEls.forEach(function (el) {
      el.addEventListener('change', function () {
        if (el === shareAllergyEl && shareAllergyEl.checked && collectAllergyEl && !collectAllergyEl.checked) {
          shareAllergyEl.checked = false;
          toast('알레르기 수집·이용에 먼저 동의해 주세요.');
        }
        syncAllergyConsent(false);
        emit();
      });
    });
    if (collectAllergyEl) collectAllergyEl.addEventListener('change', function () { syncAllergyConsent(true); });
    syncAllergyConsent(false);
    $$('[data-privacy]', host).forEach(function (el) {
      el.addEventListener('click', function (e) { e.preventDefault(); openPrivacyNotice(); });
    });

    var form = $('form', host);
    if (form) {
      form.addEventListener('submit', function (e) {
        e.preventDefault();
        var values = api.getValues();
        // 프론트에서도 모순을 막습니다(서버 RPC 22023 과 같은 규칙).
        if (values.allergy_none && values.allergies.length) {
          toast('알레르기 항목과 알레르기 없음이 동시에 지정될 수 없습니다.');
          return;
        }
        if (opts.onSubmit) opts.onSubmit(values);
      });
    }

    api = {
      getValues: function () {
        var noAlcohol = !!(noAlcoholToggle && noAlcoholToggle.checked);
        var allergyNone = !!(allergyNoneToggle && allergyNoneToggle.checked);
        var drinks = chips.drinks ? chips.drinks.value : [];
        var allergies = (chips.allergies && !allergyNone) ? chips.allergies.value : [];
        return normCard({
          nameKo: nameInput ? nameInput.value : '',
          nameEn: nameEnInput ? nameEnInput.value : '',
          likes: chips.likes ? chips.likes.value : [],
          avoids: chips.avoids ? chips.avoids.value : [],
          notes: chips.notes ? chips.notes.value : [],
          into: chips.into ? chips.into.value : [],
          regions: chips.regions ? chips.regions.value : [],
          drinkPrefs: drinks,
          noAlcohol: noAlcohol,
          allergies: allergies,
          allergyNone: allergyNone,
          role: roleInput ? roleInput.value : '',
          contact: contactInput ? contactInput.value : '',
          theme: state.cardTheme
        });
      },
      consentGiven: function () {
        var share = $('[data-consent="shared"]', host);
        return !!(share && share.checked);
      },
      consentValues: function () {
        var share = $('[data-consent="shared"]', host);
        var contact = $('[data-consent="contact"]', host);
        var shared = !!(share && share.checked);
        var collect = shared && !!(collectAllergyEl && collectAllergyEl.checked);
        var allergyShare = collect && !!(shareAllergyEl && shareAllergyEl.checked);
        return {
          shared: shared,
          contact: shared && !!(contact && contact.checked),
          allergyCollect: collect,
          allergyShare: allergyShare,
          allergy: allergyShare,
          adult: !!(adultEl && adultEl.checked)
        };
      },
      setConsent: function (v) {
        var share = $('[data-consent="shared"]', host);
        var contact = $('[data-consent="contact"]', host);
        var obj = (v && typeof v === 'object') ? v : { shared: !!v };
        var shareVal = obj.allergyShare !== undefined ? obj.allergyShare : obj.allergy;
        var collectVal = obj.allergyCollect;
        if (share && !obj.shared && collectVal === undefined) collectVal = false;
        if (share) share.checked = !!obj.shared;
        if (contact) contact.checked = !!(obj.shared && obj.contact);
        if (collectAllergyEl) collectAllergyEl.checked = !!(obj.shared && collectVal);
        if (shareAllergyEl) shareAllergyEl.checked = !!(obj.shared && collectVal && shareVal);
        if (adultEl && obj.adult !== undefined) adultEl.checked = !!obj.adult;
        syncAllergyConsent(false);
        updateCounts();
      },
      /** v2.4 — 개인 원본을 모임에 불러올 때 동의 상태를 '꺼짐'으로 되돌립니다. */
      resetConsent: function () {
        this.setConsent({ shared: false, contact: false, allergyCollect: false, allergyShare: false, adult: false });
      },
      refreshConsentUI: function () { syncAllergyConsent(false); },
      /** 'gathering'(기본) 또는 'personal'. 선택 UI가 없으면 언제나 'gathering'. */
      getScope: function () {
        var picked = $('[data-scope-choice] input[name="cardScope"]:checked', host);
        return picked && picked.value === 'personal' ? 'personal' : 'gathering';
      },
      setScope: function (v) {
        var value = (v === 'personal') ? 'personal' : 'gathering';
        $$('[data-scope-choice] input[name="cardScope"]', host).forEach(function (el) {
          el.checked = (el.value === value);
        });
      },
      focusName: function () { if (nameInput) nameInput.focus(); },
      values: function (card) {
        var c = normCard(card);
        if (nameInput) nameInput.value = c.nameKo;
        if (nameEnInput) nameEnInput.value = c.nameEn;
        if (roleInput) roleInput.value = c.role;
        if (contactInput) contactInput.value = c.contact;
        if (noAlcoholToggle) noAlcoholToggle.checked = c.noAlcohol;
        if (allergyNoneToggle) allergyNoneToggle.checked = c.allergyNone;
        Object.keys(chips).forEach(function (k) {
          if (k === 'drinks') chips[k].set(c.drinkPrefs);
          else if (k === 'allergies') chips[k].set(c.allergies);
          else chips[k].set(c[k]);
        });
        if (chips.drinks) chips.drinks.refresh();
        if (chips.allergies) chips.allergies.setDisabled(c.allergyNone, false);
        updateCounts();
      }
    };

    updateCounts();
    return api;
  }

  function syncHeaderCardLink() {
    var link = document.querySelector('.site-nav a[href="#/new"], .site-nav a[href="#/me"]');
    if (!link) return;
    if (state.myCard) {
      link.textContent = '내 카드';
      link.setAttribute('href', '#/me');
    } else {
      link.textContent = '카드 만들기';
      link.setAttribute('href', '#/new');
    }
  }

  /* ------------------------------------------------------------
     My card persistence
     ------------------------------------------------------------ */
  function loadMyCard() {
    try {
      var raw = localStorage.getItem(LS.myCard);
      if (!raw) return null;
      var card = normCard(JSON.parse(raw));
      return card.nameKo ? card : null;
    } catch (e) { return null; }
  }

  function persistMyCard(card) {
    try { localStorage.setItem(LS.myCard, JSON.stringify(normCard(card))); } catch (e) { /* ignore */ }
  }

  function loadDraft() {
    try {
      var raw = localStorage.getItem(LS.draft);
      if (!raw) return null;
      var card = normCard(JSON.parse(raw));
      return (card.nameKo || card.likes.length || card.avoids.length) ? card : null;
    } catch (e) { return null; }
  }

  /**
   * 자동 저장 초안에는 연락처·알레르기를 남기지 않습니다.
   * (입력 중인 민감정보가 localStorage 에 계속 쌓이지 않게)
   */
  function saveDraft(card) {
    try {
      var c = normCard(card);
      c.contact = '';
      c.allergies = [];
      c.allergy_none = false;
      localStorage.setItem(LS.draft, JSON.stringify(c));
    } catch (e) { /* ignore */ }
  }

  function clearDraft() {
    try { localStorage.removeItem(LS.draft); } catch (e) { /* ignore */ }
  }

  /* ------------------------------------------------------------
     Routing
     ------------------------------------------------------------ */
  function parseRoute() {
    var hash = global.location.hash || '';
    var search = global.location.search || '';

    // #/g/{slug}?t={token}
    var gm = hash.match(/^#\/?g[=/]([A-Za-z0-9_-]{2,40})(?:\?(.*))?/);
    if (gm) {
      var params = new URLSearchParams(gm[2] || '');
      // 주소창에서 토큰을 지운 뒤에도 같은 세션에서는 이어서 입장할 수 있게 합니다.
      var token = params.get('t') || (Store.rememberedInvite ? Store.rememberedInvite(gm[1]) : '');
      return { name: 'gathering', slug: gm[1], token: token };
    }

    var q = null;
    try { q = new URLSearchParams(search); } catch (e) { q = null; }
    if (q && q.get('g')) return {
      name: 'gathering',
      slug: q.get('g'),
      token: q.get('t') || (Store.rememberedInvite ? Store.rememberedInvite(q.get('g')) : '')
    };

    if (!hash || hash === '#' || hash === '#/') return { name: 'home' };
    if (hash.indexOf('#card=') === 0) return { name: 'card', payload: hash.slice(6) };
    if (hash.indexOf('#/c/') === 0) return { name: 'card', payload: hash.slice(4) };
    if (hash.indexOf('#/new') === 0) return { name: 'build' };
    if (hash.indexOf('#/me') === 0) return { name: 'me' };
    if (hash.indexOf('#/host') === 0) return { name: 'host' };
    return { name: 'missing' };
  }

  function showView(name) {
    $$('.view').forEach(function (view) {
      view.hidden = view.getAttribute('data-view') !== name;
    });
    document.body.setAttribute('data-view', name);
  }

  function navigate(hash) {
    if (global.location.hash === hash) route();
    else global.location.hash = hash;
  }

  function cleanup() {
    if (state.unsubscribe) {
      try { state.unsubscribe(); } catch (e) { /* ignore */ }
      state.unsubscribe = null;
    }
    state.subscribedGid = null;
    state.editingJoin = false;
    if (state.route.name !== 'gathering') {
      state.suggestedName = '';
      // 모임방을 떠나면 다른 참석자의 카드(연락처·알레르기 포함)를 메모리에 남기지 않습니다.
      state.gathering = null;
      state.gatheringCards = [];
      state.myConsent = null;
      state.joined = false;
    }
  }

  function route() {
    captureInviteToken();
    var r = parseRoute();
    state.route = r;
    state.shareCard = null;
    if (r.name !== 'host') state.hostPrefill = null;
    cleanup();
    showView(r.name === 'missing' ? 'missing' : r.name);
    hostEmit('route', { name: r.name, slug: r.slug || null });
    if (r.name === 'gathering') hostEmit('gathering-opened', { slug: r.slug, hasToken: !!r.token });

    if (r.name === 'home') renderHome();
    else if (r.name === 'build') renderBuild();
    else if (r.name === 'me') renderMe();
    else if (r.name === 'host') renderHost();
    else if (r.name === 'gathering') renderGathering(r.slug, r.token);
    else if (r.name === 'card') renderSharedCard(r.payload);
    else showMissing('링크를 확인해 주세요.', '페이지를 찾을 수 없습니다. 주소를 다시 확인해 주세요.');

    global.scrollTo(0, 0);
  }

  /* ------------------------------------------------------------
     Home
     ------------------------------------------------------------ */
  function renderHome() {
    if (!state.sampleCard) {
      state.sampleCard = normCard(CONFIG.SAMPLE_CARD || {
        nameKo: '류선재', nameEn: 'Sun-jae Ryu',
        likes: ['프렌치', '이탈리안', '사시미·일식', '와인 페어링'],
        avoids: ['고수'],
        drinkPrefs: ['와인', '사케'],
        allergyNone: true,
        notes: ['조용한 자리 선호'],
        into: ['여행', '전시·미술'],
        regions: ['성수·서울숲', '한남·이태원'],
        theme: 'ivory'
      });
    }
    var stage = $('#sampleStage');
    renderCardInto(stage, state.sampleCard, state.sides.sample);
    $$('#sampleThemeDots .dot').forEach(function (dot) {
      dot.classList.toggle('is-active', dot.getAttribute('data-card-theme') === state.sampleCard.theme);
    });
  }

  /* ------------------------------------------------------------
     Build
     ------------------------------------------------------------ */
  function renderBuild() {
    var host = $('#buildFormHost');
    if (!host) return;

    var initial;
    if (state.freshBuild) {
      initial = emptyCard();
      state.freshBuild = false;
    } else if (state.myCard) {
      initial = state.myCard;
    } else {
      initial = loadDraft() || emptyCard();
    }
    state.cardTheme = initial.theme || state.cardTheme;
    state.buildDraft = initial;

    state.form = mountTasteForm(host, {
      initial: initial,
      compact: false,
      onChange: function (card) {
        state.buildDraft = card;
        state.buildDraft.theme = state.cardTheme;
        renderBuildPreview();
        saveDraft(state.buildDraft);
      },
      onSubmit: function (card) {
        if (!card.nameKo) {
          var nameInput = $('[data-field="nameKo"]', host);
          if (nameInput) { nameInput.classList.add('is-invalid'); nameInput.focus(); }
          toast('이름을 입력해 주세요.');
          return;
        }
        card.theme = state.cardTheme;
        state.myCard = normCard(card);
        persistMyCard(state.myCard);
        syncHeaderCardLink();
        toast('카드가 완성됐어요.');
        navigate('#/me');
      }
    });

    renderBuildPreview();
    syncThemeDots('#buildThemeDots', state.cardTheme);

    if (!initial.nameKo) {
      setTimeout(function () { if (state.form) state.form.focusName(); }, 240);
    }
  }

  function renderBuildPreview() {
    var stage = $('#buildStage');
    if (!stage) return;
    var card = state.buildDraft || emptyCard();
    card.theme = state.cardTheme;
    if (stage.dataset.side !== 'back') stage.dataset.side = 'front';
    renderCardInto(stage, card, stage.dataset.side || 'front');
    var hint = $('#buildHint');
    if (hint) {
      hint.textContent = card.nameKo
        ? '마음에 들면 입력 완료를 눌러 카드를 확정하세요. 비어 있는 선택 항목은 카드에서 생략됩니다.'
        : '이름을 입력하면 카드가 완성됩니다.';
    }
  }

  function syncThemeDots(selector, theme) {
    $$(selector + ' .dot').forEach(function (dot) {
      dot.classList.toggle('is-active', dot.getAttribute('data-card-theme') === theme);
    });
  }

  /* ------------------------------------------------------------
     Me
     ------------------------------------------------------------ */
  function renderMe() {
    if (!state.myCard) { navigate('#/new'); return; }
    var stage = $('#meStage');
    var side = (stage && stage.dataset.side) || 'front';
    renderCardInto(stage, state.myCard, side);
    syncThemeDots('#meThemeDots', state.myCard.theme);
    var urlEl = $('#meShareUrl');
    if (urlEl) urlEl.textContent = cardUrl(state.myCard);
    var edit = $('#meEdit');
    if (edit) edit.setAttribute('href', '#/new');
  }

  /* ------------------------------------------------------------
     Host
     ------------------------------------------------------------ */
  function renderHost() {
    var title = $('#hostTitle');
    var region = $('#hostRegion');
    var name = $('#hostName');
    if (title && !title.value && state.hostPrefill && state.hostPrefill.title) title.value = state.hostPrefill.title;
    if (region && !region.value && state.hostPrefill && state.hostPrefill.region) region.value = state.hostPrefill.region;
    if (name && !name.value && state.myCard) name.value = state.myCard.nameKo;
    if (region && !region.value && state.myCard && state.myCard.regions.length) region.value = state.myCard.regions[0];
    // v2.4: 방장 폼에서도 수집 동의 없이는 알레르기 공유를 켤 수 없습니다.
    var hostCollect = $('#hostAllergyCollect');
    var hostShare = $('#hostAllergyConsent');
    if (hostCollect && hostShare && !hostShare.dataset.bound) {
      hostShare.dataset.bound = '1';
      var syncHostAllergy = function (announce) {
        var blocked = !hostCollect.checked;
        if (blocked && hostShare.checked) {
          hostShare.checked = false;
          if (announce) toast('알레르기 수집·이용에 먼저 동의해 주세요.');
        }
        hostShare.setAttribute('aria-disabled', blocked ? 'true' : 'false');
        var wrap = hostShare.closest('[data-needs-collect]');
        if (wrap) wrap.classList.toggle('is-blocked', blocked);
      };
      hostCollect.addEventListener('change', function () { syncHostAllergy(true); });
      hostShare.addEventListener('change', function () {
        if (hostShare.checked && !hostCollect.checked) {
          hostShare.checked = false;
          toast('알레르기 수집·이용에 먼저 동의해 주세요.');
        }
        syncHostAllergy(false);
      });
      syncHostAllergy(false);
    }

    var note = $('#hostModeNote');
    if (note) {
      note.textContent = Store.isDemo
        ? 'LOCAL DEMO MODE · 초대 링크는 이 브라우저에서 열립니다. 실제로 공유하려면 Supabase를 연결하세요.'
        : 'SUPABASE LIVE MODE · 링크를 받은 사람은 어디서든 같은 모임방에 참여합니다.';
    }
    setTimeout(function () { if (title && !title.value) title.focus(); }, 200);
  }

  function submitHost(e) {
    e.preventDefault();
    var titleInput = $('#hostTitle');
    var regionInput = $('#hostRegion');
    var nameInput = $('#hostName');
    var title = titleInput ? titleInput.value.trim() : '';
    if (!title) {
      if (titleInput) { titleInput.classList.add('is-invalid'); titleInput.focus(); }
      toast('모임 이름을 입력해 주세요.');
      return;
    }
    // 방장 카드가 모임에 저장되면 기본 명함 공유 동의가 필요합니다(자동 동의 없음).
    var hostPreview = state.myCard;
    var needsConsent = !!(hostPreview && (hostPreview.nameKo || hostPreview.likes.length));
    var consentBox = $('#hostConsent');
    var contactBox = $('#hostContactConsent');
    var allergyCollectBox = $('#hostAllergyCollect');
    var allergyBox = $('#hostAllergyConsent');
    var adultBox = $('#hostAdult');
    if (needsConsent && (!consentBox || !consentBox.checked)) {
      toast('내 카드를 모임방에 공유하는 데 동의해 주세요.');
      if (consentBox) {
        consentBox.focus();
        var wrap = consentBox.closest('.consent-box');
        if (wrap) wrap.classList.add('is-invalid');
      }
      return;
    }
    if (!adultBox || !adultBox.checked) {
      toast('만 19세 이상 자기확인에 체크해 주세요.');
      if (adultBox) adultBox.focus();
      return;
    }
    if (consentBox) {
      var wrapEl = consentBox.closest('.consent-box');
      if (wrapEl) wrapEl.classList.remove('is-invalid');
    }
    var hostConsent = {
      shared: !!(consentBox && consentBox.checked),
      contact: !!(consentBox && consentBox.checked && contactBox && contactBox.checked),
      allergyCollect: !!(consentBox && consentBox.checked && allergyCollectBox && allergyCollectBox.checked),
      allergyShare: false
    };
    hostConsent.allergyShare = !!(hostConsent.allergyCollect && allergyBox && allergyBox.checked);

    var btn = $('#hostForm button[type="submit"]');
    if (btn) { btn.disabled = true; btn.textContent = '모임방을 여는 중…'; }

    Store.createGathering({ title: title, defaultRegion: regionInput ? regionInput.value.trim() : '', adultConfirmed: true })
      .then(function (g) {
        var hostCard = state.myCard;
        if (!hostCard && nameInput && nameInput.value.trim()) {
          state.suggestedName = nameInput.value.trim();
        }
        var chain = Promise.resolve();
        if (hostCard && (hostCard.nameKo || hostCard.likes.length)) {
          chain = Store.saveCard(g.id, hostCard, {
            consent: true,
            contactConsent: hostConsent.contact,
            allergyCollectConsent: hostConsent.allergyCollect,
            allergyShareConsent: hostConsent.allergyShare
          }).then(function (saved) {
            if (saved && saved.deletionCode) {
              Store.saveDeletionCode(g.id, g.slug, saved.deletionCode);
              state.lastDeletionCode = saved.deletionCode;
            }
            return saved;
          }).catch(function (err) {
            toast('모임은 만들어졌지만 방장 카드는 저장하지 못했어요. 모임방에서 다시 입력할 수 있습니다.');
            if (global.console) console.warn(err);
          });
        }
        return chain.then(function () {
          toast('모임방이 열렸어요.' + (state.lastDeletionCode ? ' 삭제 코드가 발급됐어요 — 아래에서 꼭 보관해 두세요.' : ' 초대 링크를 복사해 공유하세요.'));
          state.lastDeletionCode = null;
          state.inviteToken = g.invite_token || '';
          // 방금 발급된 토큰을 같은 탭의 sessionStorage 에도 보관합니다.
          // (모임방으로 이동하면 주소에 토큰이 없을 때 renderGathering 이 상태를 비우므로, 초대 링크가 사라지지 않게 합니다.)
          if (g.invite_token && Store.rememberInvite) Store.rememberInvite(g.slug, g.invite_token);
          hostEmit('gathering-created', { id: g.id, slug: g.slug, via: 'host-form' });
          navigate('#g/' + g.slug);
        });
      })
      .catch(function (err) {
        toast(err.message || '모임방을 만들지 못했습니다.');
      })
      .then(function () {
        if (btn) { btn.disabled = false; btn.textContent = '모임방 만들고 초대 링크 받기'; }
      });
  }

  /* ------------------------------------------------------------
     Gathering
     ------------------------------------------------------------ */
  function renderGathering(slug, token) {
    var root = $('#gatheringRoot');
    if (!root) return;
    if (!slug) { showMissing('모임방을 찾을 수 없어요.', '초대 링크가 올바르지 않습니다.'); return; }
    state.inviteToken = token || (Store.rememberedInvite ? Store.rememberedInvite(slug) : '') || '';

    root.innerHTML = '<div class="g-head"><div class="eyebrow"><span class="eyebrow-line"></span>GATHERING ROOM</div><h1 class="g-title">모임방을 불러오는 중…</h1></div>';

    // 1) 이미 멤버면 바로 열립니다(토큰 불필요).
    Store.getGathering(slug).then(function (g) {
      if (g) return g;
      // 2) 멤버가 아니면 초대 토큰으로 모임 정보만 미리 봅니다.
      //    이 단계에서는 멤버가 되지 않고 익명 계정도 만들지 않습니다.
      if (!token) return { needsToken: true, slug: slug };
      return Store.previewGathering(slug, token).then(function (preview) {
        preview.needs_join = true;
        return preview;
      });
    }).then(function (g) {
      if (!g) {
        showMissing('모임방을 찾을 수 없어요.', '초대 링크가 만료되었거나 주소가 잘못되었습니다. 링크를 다시 확인해 주세요.');
        return;
      }
      if (g.needsToken) {
        paintTokenGate(g.slug);
        return;
      }
      if (g.needs_join && g.expires_at && Date.parse(g.expires_at) <= Date.now()) {
        paintTokenGate(g.slug, '만료된 모임방입니다. 방장에게 새 모임을 요청해 주세요.');
        return;
      }
      state.gathering = g;
      state.joined = !g.needs_join;
      // 모임 개설·참여 직후처럼 방금 만들어진 익명 세션을 반영합니다. (isHost 가 state.session.userId 를 봅니다.)
      if (Store.session) state.session = Store.session();
      // 아직 참여하지 않은 초대 미리보기: 익명 세션이 없으므로 멤버 전용 조회(refreshConsent·listCards→cards_view)를
      // 건너뛰고 모임 정보와 참여·동의 폼만 그립니다. (anon 역할은 cards_view 권한이 없어 401 이 납니다.)
      if (g.needs_join) {
        state.gatheringCards = [];
        state.myConsent = null;
        paintGathering(g, []);
        return;
      }
      // 종료된 모임의 초대 토큰은 더 이상 열리지 않으므로 이 탭에 보관하지 않습니다.
      if (g.status === 'closed' && Store.forgetInvite) Store.forgetInvite(g.slug);
      // 방장이면 초대 토큰을 서버에서 받아옵니다(일반 참석자에게는 내려오지 않음).
      // 재발급·내보내기 뒤에는 이 탭의 sessionStorage 값이 옛 토큰일 수 있으므로,
      // 방장일 때는 보관된 값이 있어도 서버 값을 우선하고 sessionStorage 도 함께 맞춥니다.
      var tokenReady = Promise.resolve();
      if (isHost(g)) {
        tokenReady = Store.getInviteToken(g.id).then(function (out) {
          var fresh = (out && out.invite_token) || '';
          if (!fresh) return;
          state.inviteToken = fresh;
          if (Store.rememberInvite) Store.rememberInvite(g.slug, fresh);
        }).catch(function (err) {
          if (global.console) console.warn('[TasteCard] invite token', err);
        });
      }
      return tokenReady.then(function () {
        return refreshConsent(g).then(function () {
          return Store.listCards(g.id).then(function (cards) {
            state.gatheringCards = cards;
            paintGathering(g, cards);
          });
        });
      });
    }).catch(function (err) {
      var hint = err && err.hint;
      if (hint === 'not_found') {
        showMissing('모임방을 찾을 수 없어요.', '초대 링크가 만료되었거나 주소가 잘못되었습니다. 링크를 다시 확인해 주세요.');
        return;
      }
      if (hint === 'invalid_token' || hint === 'gathering_closed' || hint === 'gathering_expired' || hint === 'gathering_full') {
        paintTokenGate(slug, err.message);
        return;
      }
      if (hint === 'member_banned') {
        paintTokenGate(slug, err.message, 'banned');
        return;
      }
      showMissing('모임방을 불러오지 못했어요.', err && err.message ? err.message : '잠시 후 다시 시도해 주세요.');
    });
  }

  function paintTokenGate(slug, message, reason) {
    var root = $('#gatheringRoot');
    if (!root) return;
    var banned = reason === 'banned';
    // 내보내진(차단된) 사람의 브라우저에 초대 토큰을 남겨 두지 않습니다.
    if (banned && Store.forgetInvite) Store.forgetInvite(slug);
    root.innerHTML = '' +
      '<div class="g-head">' +
        '<a class="back-link" href="#/">← 처음으로</a>' +
        '<div class="eyebrow"><span class="eyebrow-line" aria-hidden="true"></span>' + (banned ? 'ACCESS BLOCKED' : 'INVITE ONLY') + '</div>' +
        '<h1 class="g-title">' + (banned ? '재입장할 수 없습니다.' : '초대 코드가 필요합니다.') + '</h1>' +
        '<p class="page-sub">' + (banned
          ? '이 모임방에서 내보내진 사용자는 다시 입장할 수 없습니다. 방장에게 차단 해제를 요청해 주세요.'
          : '이 모임방은 초대받은 사람만 볼 수 있습니다. 카톡으로 받은 링크 전체를 붙여넣어 주세요.') + '</p>' +
      '</div>' +
      '<div class="g-body">' +
        '<section class="join-panel">' +
          '<form class="modal-form" id="gateForm" novalidate>' +
            (message ? '<p class="field-error" id="gateError">' + esc(message) + '</p>' : '') +
            (banned ? '' : '<div class="field">' +
              '<label class="field-label" for="gateInput">초대 링크 또는 코드</label>' +
              '<input class="input" id="gateInput" type="text" autocomplete="off" placeholder="예: …/#g/' + escAttr(slug) + '?t=abc123">' +
              '<p class="field-help">링크가 없으면 모임을 연 사람에게 다시 받아 주세요.</p>' +
            '</div>' +
            '<button class="btn btn-solid btn-block" type="submit">입장하기</button>') +
          '</form>' +
        '</section>' +
      '</div>';
    var form = banned ? null : $('#gateForm');
    if (form) {
      form.addEventListener('submit', function (e) {
        e.preventDefault();
        var input = $('#gateInput');
        var parsed = parseInviteInput(input ? input.value : '');
        if (!parsed || !parsed.token) {
          var err = $('#gateError');
          if (!err) {
            err = document.createElement('p');
            err.id = 'gateError';
            err.className = 'field-error';
            form.insertBefore(err, form.firstChild);
          }
          err.textContent = '초대 코드를 찾지 못했어요. 링크 전체를 붙여넣어 주세요.';
          return;
        }
        navigate('#g/' + parsed.slug + '?t=' + parsed.token);
        route();
      });
    }
  }

  function isHost(g) {
    if (!g) return false;
    if (g.role === 'host') return true;
    return !!(state.session.userId && g.owner_id === state.session.userId);
  }

  function paintGathering(g, cards) {
    var root = $('#gatheringRoot');
    if (!root) return;
    if (Store.session) state.session = Store.session();
    var region = g.default_region || '지역 미정';
    var liveLabel = Store.isDemo ? 'LOCAL' : 'LIVE';
    var liveClass = Store.isDemo ? ' is-local' : '';
    var closed = g.status === 'closed';
    var mine = isHost(g);
    var memberCount = (g.member_count !== undefined && g.member_count !== null) ? g.member_count : cards.length;
    var inviteUrl = (mine && state.inviteToken) ? gatheringUrl(g, state.inviteToken) : '';
    var invitePanel = mine
      ? '<section class="invite-panel">' +
          '<div>' +
            '<div class="invite-label">Invite Link · 초대 링크 <span class="invite-tag">방장만</span></div>' +
            '<div class="invite-url" id="gInviteUrl">' + esc(inviteUrl || '초대 링크를 불러오는 중…') + '</div>' +
            (Store.isDemo ? '<p class="invite-warn">데모 모드 — 이 링크는 이 브라우저에서만 열립니다. 실제 공유는 Supabase 연결 후 가능합니다.</p>' : '') +
            '<p class="invite-warn">방장만 초대 링크·QR을 만들 수 있습니다. 이 링크를 아는 사람은 이 모임방의 기본 명함을 볼 수 있습니다.</p>' +
          '</div>' +
          '<div class="invite-actions">' +
            '<button class="btn btn-sm btn-solid" type="button" id="gCopy"' + (inviteUrl ? '' : ' disabled') + '>링크 복사</button>' +
            '<button class="btn btn-sm btn-line" type="button" id="gQr"' + (inviteUrl ? '' : ' disabled') + '>QR 보기</button>' +
            '<button class="btn btn-sm btn-line" type="button" id="gShare"' + (inviteUrl ? '' : ' disabled') + '>공유</button>' +
          '</div>' +
          '<div class="host-actions">' +
            '<span class="host-label mono">HOST</span>' +
            (closed
              ? ''
              : '<button class="btn btn-sm btn-line" type="button" id="gRotate">초대 링크 재발급</button>' +
                '<button class="btn btn-sm btn-line" type="button" id="gClose">모임 종료</button>') +
            '<button class="btn btn-sm btn-line btn-danger" type="button" id="gDelete">모임 삭제</button>' +
          '</div>' +
          '<div class="qr-panel" id="gQrPanel" hidden>' +
            '<div class="qr-box" id="gQrBox"></div>' +
            '<div class="qr-copy"><b>모임 자리에서 이 QR을 보여주세요.</b><br>지인은 앱 설치나 로그인 없이 스캔만으로 자기 취향을 남길 수 있습니다.' +
              (Store.isDemo ? '<br><span style="color:var(--ink-3)">※ 지금은 데모 모드라 이 브라우저에서만 열립니다. 실제 공유는 Supabase 연결 후 가능합니다.</span>' : '') +
            '</div>' +
          '</div>' +
        '</section>'
      : '<div class="notice-banner is-quiet">초대 링크와 QR은 방장만 만들 수 있습니다. 새로 초대하려면 방장에게 요청해 주세요.</div>';

    root.innerHTML = '' +
      '<div class="g-head">' +
        '<a class="back-link" href="#/">← 처음으로</a>' +
        '<div class="eyebrow"><span class="eyebrow-line" aria-hidden="true"></span>GATHERING ROOM</div>' +
        '<h1 class="g-title">' + esc(g.title) + '</h1>' +
        '<div class="g-meta">' +
          '<span>' + esc(region) + '</span>' +
          '<span id="gCount">' + memberCount + '명 참여</span>' +
          '<span>' + esc(fmtDate(g.created_at)) + '</span>' +
          (g.expires_at ? '<span>' + esc(fmtLeft(g.expires_at)) + '</span>' : '') +
          (closed ? '<span class="badge-closed">CLOSED</span>' : '') +
          '<span class="live' + liveClass + '" id="gLive"><i class="live-dot"></i>' + liveLabel + '</span>' +
        '</div>' +
      '</div>' +
      (closed
        ? '<div class="notice-banner"><b>종료된 모임입니다.</b> 기록은 계속 볼 수 있지만 새 참여와 카드 수정은 할 수 없습니다.</div>'
        : '') +
      '<div class="g-body">' +
        invitePanel +
        '<section class="join-panel" id="gJoin"></section>' +
        (mine ? '<section class="members-panel" id="gMembers" hidden></section>' : '') +
        '<section class="dashboard" id="gDash"></section>' +
      '</div>';

    // 아직 참여하지 않은 초대 미리보기에서는 대시보드·멤버 목록을 보여주지 않습니다.
    if (g.needs_join && !state.joined) {
      var dashEl = $('#gDash');
      if (dashEl) dashEl.hidden = true;
      var membersEl = $('#gMembers');
      if (membersEl) membersEl.hidden = true;
    }

    var copyBtn = $('#gCopy');
    if (copyBtn) copyBtn.addEventListener('click', function () { copyAndToast(inviteUrl, '초대 링크를 복사했어요.'); });

    var shareBtn = $('#gShare');
    if (shareBtn) {
      if (navigator.share) {
        shareBtn.addEventListener('click', function () {
          navigator.share({ title: g.title, text: 'TasteCard 모임에 초대합니다.', url: inviteUrl }).catch(function () { /* cancelled */ });
        });
      } else {
        shareBtn.hidden = true;
      }
    }

    var qrBtn = $('#gQr');
    var qrPanel = $('#gQrPanel');
    if (qrBtn && qrPanel) {
      qrBtn.addEventListener('click', function () {
        var open = !qrPanel.hidden;
        qrPanel.hidden = open;
        if (!open && !qrPanel.dataset.ready) {
          renderQr($('#gQrBox'), inviteUrl);
          qrPanel.dataset.ready = '1';
        }
      });
    }

    var closeBtn = $('#gClose');
    if (closeBtn) {
      closeBtn.addEventListener('click', function () {
        openConfirm('모임 종료', '종료하면 새로 참여하거나 카드를 수정할 수 없습니다. 참석자의 연락처·알레르기는 즉시 삭제되고, 이름·취향 기록만 남아 계속 볼 수 있습니다.', '종료하기', function () {
          Store.closeGathering(g.id).then(function (updated) {
            // 응답은 상태 변화만 담은 부분 결과입니다. 모임 전체(g)를 덮어쓰지 않고 바뀐 값만 반영합니다.
            state.gathering = Object.assign({}, state.gathering || g, {
              status: 'closed',
              updated_at: (updated && updated.updated_at) || (state.gathering || g).updated_at
            });
            // 종료가 성공한 순간, 서버의 삭제 응답·재조회 결과를 기다리지 않고
            // 메모리(state)와 화면에 남은 연락처·알레르기를 즉시 지웁니다.
            // (재조회가 늦거나 실패해도 민감정보가 남지 않게 하기 위함입니다.)
            scrubGatheringSecrets();
            if (Store.forgetInvite) Store.forgetInvite(g.slug);
            toast('모임을 종료했어요.');
            paintGathering(state.gathering, state.gatheringCards);
            // 서버 기준으로 한 번 더 맞춥니다. 실패·지연되어도 위에서 지운 상태가 유지됩니다.
            refreshCards(state.gathering, false);
          }).catch(function (err) { toast(err.message || '모임을 종료하지 못했습니다.'); });
        });
      });
    }

    var deleteBtn = $('#gDelete');
    if (deleteBtn) {
      deleteBtn.addEventListener('click', function () {
        openConfirm('모임 삭제', '모임방과 참석자 카드가 모두 삭제됩니다. 되돌릴 수 없어요.', '삭제하기', function () {
          Store.deleteGathering(g.id).then(function (ok) {
            if (!ok) { toast('모임을 삭제하지 못했습니다.'); return; }
            state.gathering = null;
            state.gatheringCards = [];
            state.myConsent = null;
            if (Store.forgetInvite) Store.forgetInvite(g.slug);
            toast('모임을 삭제했어요.');
            navigate('#/');
          }).catch(function (err) { toast(err.message || '모임을 삭제하지 못했습니다.'); });
        });
      });
    }

    var rotateBtn = $('#gRotate');
    if (rotateBtn) {
      rotateBtn.addEventListener('click', function () {
        openConfirm('초대 링크 재발급', '지금 링크는 즉시 무효가 됩니다. 이미 참여한 사람은 그대로 남고, 새로 들어오려면 새 링크가 필요합니다.', '재발급', function () {
          Store.rotateInviteToken(g.id).then(function (updated) {
            // 응답은 새 토큰 정보만 담은 부분 결과입니다. 모임 전체(g)를 덮어쓰지 않고 바뀐 값만 반영합니다.
            state.inviteToken = (updated && updated.invite_token) || '';
            // 새로고침해도 옛 토큰이 되살아나지 않도록 이 탭의 보관값도 즉시 바꿉니다.
            if (state.inviteToken && Store.rememberInvite) Store.rememberInvite(g.slug, state.inviteToken);
            state.gathering = Object.assign({}, state.gathering || g, {
              updated_at: (updated && updated.updated_at) || (state.gathering || g).updated_at
            });
            toast('새 초대 링크를 만들었어요. 이전 링크는 더 이상 열리지 않습니다.');
            paintGathering(state.gathering, state.gatheringCards);
          }).catch(function (err) { toast(err.message || '초대 링크를 재발급하지 못했습니다.'); });
        });
      });
    }

    paintJoinPanel(g, cards);
    paintMembers(g);
    paintDashboard(g, cards);
    if (!g.needs_join && state.joined) subscribeGathering(g);

    var dash = $('#gDash');
    if (dash && !dash.dataset.bound) {
      dash.dataset.bound = '1';
      dash.addEventListener('click', function (e) {
        var t = e.target;
        if (!t || !t.closest) return;
        var act = t.closest('[data-act]');
        if (!act) {
          var tile = t.closest('[data-idx]');
          if (tile) {
            var idx = Number(tile.getAttribute('data-idx'));
            var card = state.gatheringCards[idx];
            if (card) openCardModal(card);
          }
          return;
        }
        var action = act.getAttribute('data-act');
        if (action === 'summary') {
          copyAndToast(summaryText(state.gathering, state.gatheringCards), '모임 요약을 복사했어요. 이름·알레르기 조합과 초대 링크는 빠졌습니다.');
        } else if (action === 'allergySummary') {
          openConfirm('알레르기 안내 외부 공유', '이름 없이 알레르기 항목별 인원만 복사합니다. 카톡 단톡방 등 외부에 붙여넣을 수 있으니 확인해 주세요. 비공개 참석자는 ‘확인 필요’로만 표시됩니다.', '복사하기', function () {
            copyAndToast(allergyNoticeText(state.gathering, state.gatheringCards), '알레르기 안내를 복사했어요. 개인 이름은 포함되지 않았습니다.');
          });
        } else if (action === 'refresh') {
          refreshCards(state.gathering, false);
        } else if (action === 'seed') {
          act.disabled = true;
          var has = state.gatheringCards.some(function (c) { return c.is_sample; });
          var job = has ? Store.clearDemoCards(state.gathering.id) : Store.seedDemo(state.gathering.id);
          job.then(function () {
            toast(has ? '샘플 카드를 비웠어요.' : '샘플 참석자 6명을 추가했어요.');
            return refreshCards(state.gathering, false).then(function () {
              paintMembers(state.gathering);
            });
          }).catch(function (err) {
            toast(err.message || '샘플 데이터를 처리하지 못했습니다.');
          }).then(function () { act.disabled = false; });
        }
      });
    }
  }

  function paintJoinPanel(g, cards) {
    var panel = $('#gJoin');
    if (!panel) return;
    if (Store.session) state.session = Store.session();
    var closed = g.status === 'closed';
    var myCard = null;
    for (var i = 0; i < cards.length; i++) {
      if (isMine(cards[i])) { myCard = cards[i]; break; }
    }

    if (closed) {
      panel.innerHTML = '' +
        '<div class="join-head">' +
          '<div>' +
            '<div class="mono muted">CLOSED</div>' +
            '<h2 class="join-title">모임이 종료되었습니다</h2>' +
            '<p class="join-sub">새 참여와 카드 수정은 할 수 없지만, 취향 기록과 대시보드는 계속 볼 수 있습니다.</p>' +
          '</div>' +
        '</div>';
      return;
    }

    if (myCard && !state.editingJoin) {
      var c = state.myConsent || {
        consent_shared: myCard.ownerConsentShared !== null ? myCard.ownerConsentShared : true,
        consent_contact: !!myCard.contactShared,
        consent_allergy: !!myCard.allergyShared,
        allergy_collect_consent: myCard.ownerConsentAllergyCollect === null ? !!myCard.allergyShared : !!myCard.ownerConsentAllergyCollect,
        allergy_share_consent: !!myCard.allergyShared,
        adult_confirmed: true
      };
      var shared = !!c.consent_shared;
      var contactOn = shared && !!c.consent_contact;
      var collectOn = shared && !!c.allergy_collect_consent;
      var allergyOn = collectOn && !!c.allergy_share_consent;
      var storedCodes = Store.storedDeletionCodes ? Store.storedDeletionCodes() : {};
      var myCode = storedCodes[g.id] ? storedCodes[g.id].code : '';
      var host = isHost(g);
      var toggleBtn = function (act, on, onLabel, offLabel) {
        return '<button class="btn btn-sm btn-line" type="button" data-act="' + act + '">' + (on ? offLabel : onLabel) + '</button>';
      };
      panel.innerHTML = '' +
        '<div class="join-joined">' +
          '<div class="card-stage" id="joinedStage" data-side="front"></div>' +
          '<div class="join-joined-copy">' +
            '<div class="mono muted">YOU\'RE IN</div>' +
            '<h2 class="joined-title">참여 완료 — ' + esc(myCard.nameKo) + '</h2>' +
            '<p class="joined-sub">카드가 모임방에 저장되었습니다. 익명 세션이 바뀌면(브라우저 데이터 삭제 등) 이 카드는 수정할 수 없으니, 필요하면 링크를 복사해 두세요.</p>' +
            '<div class="consent-status" data-consent-state="' + (shared ? 'on' : 'off') + '">' +
              '<div class="consent-row"><span><b>기본 명함</b> — ' + (shared ? '참석자에게 공유 중' : '공유 철회됨 (참석자 화면에서 사라짐)') + '</span>' +
                (shared
                  ? '<button class="btn btn-sm btn-line" type="button" data-act="card-off">공유 철회</button>'
                  : '<button class="btn btn-sm btn-line" type="button" data-act="card-on">다시 공유</button>') + '</div>' +
              '<div class="consent-row"><span><b>연락처</b> — ' + (contactOn ? '공유 중' : '비공개 (기본값)') + '</span>' +
                (shared ? toggleBtn(contactOn ? 'contact-off' : 'contact-on', contactOn, '연락처 공유', '비공개로') : '') + '</div>' +
              '<div class="consent-row"><span><b>알레르기 수집·이용</b> — ' + (collectOn ? '동의함 · 서버에 저장 중' : '동의 안 함 (저장하지 않음)') + '</span>' +
                (shared
                  ? (collectOn
                    ? '<button class="btn btn-sm btn-line btn-danger" type="button" data-act="allergy-collect-off">수집 철회 · 삭제</button>'
                    : '<button class="btn btn-sm btn-line" type="button" data-act="allergy-collect-on">수집 동의</button>')
                  : '') + '</div>' +
              '<div class="consent-row"><span><b>모임 안 알레르기 공유</b> — ' + (allergyOn ? '공유 중 · 통계에 포함' : (collectOn ? '비공개 (통계 제외)' : '수집 동의 필요')) + '</span>' +
                (shared && collectOn ? toggleBtn(allergyOn ? 'allergy-off' : 'allergy-on', allergyOn, '알레르기 공유', '비공개로') : '') + '</div>' +
              '<div class="consent-row"><span><b>만 19세 자기확인</b> — 완료 <span class="mono muted">19+</span></span></div>' +
            '</div>' +
            '<div class="delete-code-box" data-deletion-code>' +
              '<div class="delete-code-head"><span class="stat-label">삭제 코드</span><span class="mono muted">DELETE CODE</span></div>' +
              (myCode
                ? '<p class="delete-code-value" id="myDeletionCode">' + esc(myCode) + '</p>' +
                  '<p class="delete-code-note">이 브라우저에만 보관된 코드입니다. 익명 세션을 잃어도 <b>모임 주소 + 이 코드</b>로 내 카드를 지울 수 있습니다.</p>' +
                  '<div class="delete-code-actions">' +
                    '<button class="btn btn-sm btn-line" type="button" data-act="code-copy">코드 복사</button>' +
                    '<button class="btn btn-sm btn-line" type="button" data-act="code-rotate">코드 재발급</button>' +
                    '<button class="btn btn-sm btn-line btn-danger" type="button" data-act="code-delete">이 코드로 카드 삭제</button>' +
                  '</div>'
                : '<p class="delete-code-note">이 브라우저에는 저장된 삭제 코드가 없습니다. 코드를 분실했다면 <b>익명 세션이 유지되는 동안</b> 위 ‘코드 재발급’으로 새 코드를 받을 수 있습니다.</p>' +
                  '<div class="delete-code-actions">' +
                    '<button class="btn btn-sm btn-line" type="button" data-act="code-rotate">코드 재발급</button>' +
                  '</div>') +
            '</div>' +
            '<p class="joined-sub">동의를 철회하면 참석자 화면에서 즉시 사라지지만, 이미 복사·저장되어 외부로 전달될 수 있는 이미지나 링크까지 회수할 수는 없습니다.</p>' +
            '<div class="joined-actions">' +
              '<button class="btn btn-sm btn-solid" type="button" data-act="png">내 카드 PNG</button>' +
              '<button class="btn btn-sm btn-line" type="button" data-act="edit">수정</button>' +
              '<button class="btn btn-sm btn-line" type="button" data-act="backup">링크 복사</button>' +
              (host ? '' : '<button class="btn btn-sm btn-line" type="button" data-act="leave">모임 나가기</button>') +
              '<button class="btn btn-sm btn-line btn-danger" type="button" data-act="delete">삭제</button>' +
            '</div>' +
          '</div>' +
        '</div>';

      renderCardInto($('#joinedStage'), myCard, 'front');

      var applyConsent = function (patch, message) {
        Store.setConsent(g.id, patch).then(function () {
          toast(message);
          return refreshConsent(g).then(function () {
            return refreshCards(g, false).then(function () {
              paintJoinPanel(g, state.gatheringCards);
              paintMembers(g);
            });
          });
        }).catch(function (err) { toast(err.message || '공유 범위를 바꾸지 못했습니다.'); });
      };

      panel.querySelectorAll('[data-act]').forEach(function (btn) {
        btn.addEventListener('click', function () {
          var action = btn.getAttribute('data-act');
          if (action === 'png') {
            downloadCardPNG(myCard, undefined, undefined, { own: true });
          } else if (action === 'backup') {
            openShareModal(myCard, 'link', { own: true });
          } else if (action === 'edit') {
            state.editingJoin = true;
            paintJoinPanel(g, cards);
          } else if (action === 'card-off') {
            openConfirm('기본 명함 공유 철회', '철회하면 참석자 화면에서 내 카드가 사라지고 통계에서도 빠집니다. 연락처·알레르기 공유도 함께 꺼집니다. 카드 내용은 지워지지 않고, 다시 공유하면 그대로 보입니다.', '공유 철회', function () {
              applyConsent({ card: false }, '기본 명함 공유를 철회했어요. 참석자 화면에서 카드가 사라집니다.');
            });
          } else if (action === 'card-on') {
            applyConsent({ card: true }, '기본 명함을 다시 공유했어요.');
          } else if (action === 'contact-on') {
            applyConsent({ contact: true }, '연락처를 공유했어요. 참석자가 내 연락처를 볼 수 있습니다.');
          } else if (action === 'contact-off') {
            applyConsent({ contact: false }, '연락처 공유를 껐어요.');
          } else if (action === 'allergy-collect-on') {
            applyConsent({ allergyCollect: true }, '알레르기 수집·이용에 동의했어요. 이제 모임 안 공유를 켤 수 있습니다.');
          } else if (action === 'allergy-collect-off') {
            openConfirm('알레르기 수집 철회', '수집·이용 동의를 철회하면 서버에 저장된 알레르기와 ‘없음’ 표시가 삭제되고, 모임 안 공유도 함께 꺼집니다. 카드의 다른 내용은 그대로 남습니다.', '삭제하고 철회', function () {
              applyConsent({ allergyCollect: false }, '알레르기 수집을 철회했어요. 서버의 알레르기 데이터가 삭제되었습니다.');
            });
          } else if (action === 'allergy-on') {
            applyConsent({ allergyShare: true }, '알레르기를 공유했어요. 모임 통계에 포함됩니다.');
          } else if (action === 'allergy-off') {
            applyConsent({ allergyShare: false }, '알레르기 공유를 껐어요. 통계에서 빠집니다.');
          } else if (action === 'code-copy') {
            copyAndToast(myCode, '삭제 코드를 복사했어요. 익명 세션을 잃을 때를 대비해 안전한 곳에 보관해 주세요.');
          } else if (action === 'code-rotate') {
            openConfirm('삭제 코드 재발급', '지금 코드는 즉시 무효가 되고 새 코드가 한 번만 표시됩니다. 새 코드도 안전한 곳에 보관해 주세요.', '재발급', function () {
              Store.rotateDeletionCode(g.id).then(function (out) {
                var code = out && (out.deletion_code || out.deletionCode);
                if (!code) { toast('코드를 재발급하지 못했습니다.'); return; }
                Store.saveDeletionCode(g.id, g.slug, code);
                showDeletionCodeModal(g, code, true);
                paintJoinPanel(state.gathering || g, state.gatheringCards);
              }).catch(function (err) { toast(err.message || '코드를 재발급하지 못했습니다.'); });
            });
          } else if (action === 'code-delete') {
            openDeleteByCodeModal(g.slug, myCode);
          } else if (action === 'leave') {
            openConfirm('모임 나가기', '이 모임방에서 나가면 내 카드도 함께 삭제됩니다. 다시 참여하려면 초대 링크가 필요합니다.', '나가기', function () {
              Store.leaveGathering(g.id).then(function () {
                // 다른 참석자의 카드(연락처·알레르기)와 초대 토큰을 이 브라우저에 남기지 않습니다.
                state.gathering = null;
                state.gatheringCards = [];
                state.myConsent = null;
                state.joined = false;
                if (state.unsubscribe) { try { state.unsubscribe(); } catch (e) { /* ignore */ } }
                state.unsubscribe = null;
                state.subscribedGid = null;
                if (Store.forgetInvite) Store.forgetInvite(g.slug);
                toast('모임에서 나갔어요.');
                navigate('#/');
              }).catch(function (err) { toast(err.message || '모임에서 나가지 못했습니다.'); });
            });
          } else if (action === 'delete') {
            openConfirm('카드 삭제', '모임방에 저장된 내 카드를 삭제할까요? 통계에서도 빠집니다.', '삭제', function () {
              Store.deleteCard(g.id, myCard.id).then(function (removed) {
                if (!removed) { toast('카드를 삭제하지 못했습니다. 잠시 후 다시 시도해 주세요.'); return; }
                state.editingJoin = false;
                toast('카드를 삭제했어요.');
                return refreshCards(g, false).then(function () {
                  paintJoinPanel(g, state.gatheringCards);
                  paintGatheringMeta();
                });
              }).catch(function (err) {
                toast(err.message || '카드를 삭제하지 못했습니다.');
              });
            });
          }
        });
      });
      return;
    }

    panel.innerHTML = '' +
      '<div class="join-head">' +
        '<div>' +
          '<div class="mono muted">JOIN THE TABLE</div>' +
          '<h2 class="join-title">내 취향 입력하고 참여하기</h2>' +
          '<p class="join-sub">이름과 몇 가지 체크만 하면 끝. 15초면 충분합니다.</p>' +
        '</div>' +
        '<span class="form-section-note">' + ((g.member_count !== undefined && g.member_count !== null) ? g.member_count : cards.length) + '명 참여 중 · 정원 ' + (g.max_members || 30) + '명</span>' +
      '</div>' +
      '<div class="join-form" id="joinFormHost"></div>';

    var initial = myCard ? myCard : (state.myCard ? state.myCard : (state.suggestedName ? normCard({ nameKo: state.suggestedName, theme: state.cardTheme }) : null));
    // v2.4: 내 원본 카드의 내용은 채우되, 동의는 언제나 꺼진 상태에서 시작합니다(모임마다 독립).
    var alreadyConsented = !!(state.myConsent ? state.myConsent.consent_shared : (myCard && myCard.ownerConsentShared));
    var form = mountTasteForm($('#joinFormHost'), {
      initial: initial,
      compact: true,
      withConsent: !alreadyConsented,
      // 저장할 때 "이번 모임에만 적용(기본)" / "내 TasteCard에도 반영" 을 고르게 합니다.
      scopeChoice: true,
      hasPersonalCard: !!state.myCard,
      onChange: function () {},
      onSubmit: function (values) {
        if (!values.nameKo) {
          var nameInput = $('#joinFormHost [data-field="nameKo"]');
          if (nameInput) { nameInput.classList.add('is-invalid'); nameInput.focus(); }
          toast('이름을 입력해 주세요.');
          return;
        }
        var consents = alreadyConsented
          ? {
              shared: true,
              contact: !!(state.myConsent && state.myConsent.consent_contact),
              allergyCollect: !!(state.myConsent && state.myConsent.allergy_collect_consent),
              allergyShare: !!(state.myConsent && state.myConsent.allergy_share_consent),
              adult: !!(state.myConsent && state.myConsent.adult_confirmed)
            }
          : form.consentValues();
        if (!consents.shared) {
          toast('기본 명함 공유 안내에 동의해 주세요.');
          var box = $('[data-consent="shared"]', $('#joinFormHost'));
          if (box) { box.focus(); box.closest('.consent-box').classList.add('is-invalid'); }
          return;
        }
        if (!consents.adult) {
          toast('만 19세 이상 자기확인에 체크해 주세요.');
          var adultInput = $('[data-consent="adult"]', $('#joinFormHost'));
          if (adultInput) { adultInput.focus(); adultInput.closest('.consent-box').classList.add('is-invalid'); }
          return;
        }
        if ((values.allergies.length || values.allergy_none) && !consents.allergyCollect) {
          openConfirm('알레르기는 저장되지 않습니다',
            '알레르기 수집·이용에 동의하지 않아 입력한 알레르기는 서버에 저장되지 않습니다. 저장하려면 취소를 누르고 ‘알레르기 수집·이용 동의’를 켜 주세요.',
            '동의 없이 저장', function () { runJoin(values, consents); });
          return;
        }
        runJoin(values, consents);

        function runJoin(vals, cns) {
        var btn = $('#joinFormHost button[type="submit"]');
        if (btn) { btn.disabled = true; btn.textContent = '저장 중…'; }

        // 기본값은 모임 사본만. 'personal' 을 고른 경우에만 이 브라우저의 원본을 바꿉니다.
        var scope = form.getScope ? form.getScope() : 'gathering';
        var job = Store.joinGathering(g.slug, state.inviteToken || Store.rememberedInvite(g.slug), cns);
        var values = vals;
        job.then(function () {
          return Store.saveCard(g.id, vals, {
            consent: true,
            contactConsent: cns.contact,
            allergyCollectConsent: cns.allergyCollect,
            allergyShareConsent: cns.allergyShare
          });
        }).then(function (saved) {
          if (saved && saved.deletionCode) {
            // v2.4: 코드는 저장 직후 화면(참여 완료 패널)에 한 번 보여 주고, 이 브라우저에도 보관합니다.
            Store.saveDeletionCode(g.id, g.slug, saved.deletionCode);
            state.lastDeletionCode = saved.deletionCode;
          }
          state.editingJoin = false;
          clearDraft();
          var scopeNote = '';
          if (scope === 'personal') {
            // 명시적으로 선택한 경우에만 개인 원본(localStorage)에 반영합니다.
            // 모임별 동의값은 원본에 함께 옮기지 않습니다(동의는 모임마다 독립).
            state.myCard = normCard(values);
            persistMyCard(state.myCard);
            syncHeaderCardLink();
            scopeNote = ' 내 TasteCard 원본도 이 내용으로 바꿨어요.';
          }
          toast('모임에 참여했어요. 취향이 통계에 반영됐습니다.' + scopeNote +
            (state.lastDeletionCode ? ' 삭제 코드가 발급됐어요 — 아래에서 꼭 보관해 두세요.' : ''));
          state.lastDeletionCode = null;
          return refreshConsent(g).then(function () {
            return refreshCards(g, false).then(function () {
              state.joined = true;
              state.gathering = Object.assign({}, state.gathering || g, { needs_join: false, member_count: state.gatheringCards.length });
              hostEmit('gathering-joined', { id: g.id, slug: g.slug });
              paintGathering(state.gathering, state.gatheringCards);
            });
          });
        }).catch(function (err) {
          toast(err.message || '참여하지 못했습니다.');
        }).then(function () {
          if (btn) { btn.disabled = false; btn.textContent = '참여하고 내 카드 완성'; }
        });
        }
      }
    });

    if (myCard) {
      var cancel = document.createElement('button');
      cancel.type = 'button';
      cancel.className = 'action-btn action-btn-quiet';
      cancel.textContent = '수정 취소';
      cancel.addEventListener('click', function () {
        state.editingJoin = false;
        paintJoinPanel(g, state.gatheringCards);
      });
      var actions = panel.querySelector('.form-actions');
      if (actions) actions.appendChild(cancel);
    }
  }

  /** 방장용 멤버 관리 — 참석자 목록·내보내기, 그리고 차단된 참석자 목록(v2.2). */
  function paintMembers(g) {
    var host = $('#gMembers');
    if (!host) return;
    if (!isHost(g)) { host.hidden = true; host.innerHTML = ''; return; }
    host.innerHTML = '<div class="members-head"><div><div class="stat-label">MEMBERS</div>' +
      '<h2 class="members-title">참석자 관리</h2></div>' +
      '<span class="form-section-note" id="gMemberCount"></span></div>' +
      '<div class="members-list" id="gMemberList"><p class="empty-note">불러오는 중…</p></div>' +
      '<div class="bans-block" id="gBans" hidden></div>';
    host.hidden = false;

    Store.listMembers(g.id).then(function (members) {
      var listEl = $('#gMemberList');
      var countEl = $('#gMemberCount');
      if (countEl) countEl.textContent = members.length + '명';
      if (!listEl) return;
      if (!members.length) { listEl.innerHTML = '<p class="empty-note">참석자가 없습니다.</p>'; return; }
      var byOwner = {};
      (state.gatheringCards || []).forEach(function (c) {
        if (c.owner_id) byOwner[c.owner_id] = c;
      });
      listEl.innerHTML = members.map(function (m) {
        var card = byOwner[m.user_id];
        var name = (card && (card.nameKo || card.nameEn)) || (m.role === 'host' ? '방장' : '이름 미등록');
        var isHostRow = m.role === 'host';
        return '<div class="member-row" data-user="' + escAttr(m.user_id) + '">' +
          '<span class="member-name">' + esc(name) + (isHostRow ? ' <span class="member-role mono">HOST</span>' : '') + '</span>' +
          '<span class="member-meta mono">' +
            (m.consent_shared ? '동의함' : '미동의') +
            ' · 연락처 ' + (m.consent_contact ? '공유' : '비공개') +
            ' · 알레르기 ' + (m.consent_allergy ? '공유' : '비공개') +
          '</span>' +
          (isHostRow || g.status === 'closed'
            ? ''
            : '<button class="btn btn-sm btn-line btn-danger" type="button" data-kick="' + escAttr(m.user_id) + '">내보내기</button>') +
        '</div>';
      }).join('');

      listEl.querySelectorAll('[data-kick]').forEach(function (btn) {
        btn.addEventListener('click', function () {
          var uid = btn.getAttribute('data-kick');
          var row = btn.closest('.member-row');
          var label = row ? (row.querySelector('.member-name') || {}).textContent : '이 참석자';
          openConfirm('참석자 내보내기', (label || '이 참석자') + '를 모임에서 내보냅니다. 그 사람의 카드도 함께 삭제되고, 초대 링크가 다시 발급되어도 재입장할 수 없습니다.', '내보내기', function () {
            Store.kickMember(g.id, uid).then(function (out) {
              if (out && out.invite_token) {
                state.inviteToken = out.invite_token;
                // 내보내기와 함께 토큰이 재발급됩니다. 이 탭의 보관값도 새 토큰으로 맞춥니다.
                if (Store.rememberInvite) Store.rememberInvite(g.slug, out.invite_token);
              }
              toast('참석자를 내보냈어요. 초대 링크도 새로 발급되어 기존 링크로는 들어올 수 없습니다.');
              return refreshCards(g, false).then(function () {
                // 내보내기로 초대 토큰도 바뀌므로 화면의 초대 링크·참석자 관리·차단 목록을 함께 다시 그립니다.
                paintGathering(state.gathering || g, state.gatheringCards);
              });
            }).catch(function (err) { toast(err.message || '참석자를 내보내지 못했습니다.'); });
          });
        });
      });

      paintBans(g);
    }).catch(function (err) {
      var listEl2 = $('#gMemberList');
      if (listEl2) listEl2.innerHTML = '<p class="empty-note">' + esc(err.message || '참석자 목록을 불러오지 못했습니다.') + '</p>';
    });
  }

  /** 차단된 참석자 목록(v2.2) — 방장만. 차단된 사람이 없으면 섹션을 감춥니다. */
  function paintBans(g) {
    var wrap = $('#gBans');
    if (!wrap) return;
    if (!isHost(g)) { wrap.hidden = true; wrap.innerHTML = ''; return; }
    Store.listBans(g.id).then(function (bans) {
      var el = $('#gBans');
      if (!el) return;
      if (!bans || !bans.length) { el.hidden = true; el.innerHTML = ''; return; }
      var byOwner = {};
      (state.gatheringCards || []).forEach(function (c) {
        if (c.owner_id) byOwner[c.owner_id] = c;
      });
      el.hidden = false;
      el.innerHTML = '<div class="members-head"><div><div class="stat-label">BLOCKED</div>' +
          '<h2 class="members-title bans-title">차단된 참석자</h2></div>' +
          '<span class="form-section-note" id="gBanCount">' + bans.length + '명</span></div>' +
        '<p class="bans-note">내보낸 사람은 초대 링크가 재발급되어도 다시 들어올 수 없습니다. 해제하면 다시 입장할 수 있습니다.</p>' +
        '<div class="members-list" id="gBanList">' + bans.map(function (b) {
          var card = byOwner[b.user_id];
          var name = (card && (card.nameKo || card.nameEn)) || ('참석자 #' + shortId(b.user_id));
          return '<div class="member-row ban-row" data-ban-user="' + escAttr(b.user_id) + '">' +
            '<span class="member-name">' + esc(name) + ' <span class="member-role mono">차단</span></span>' +
            '<span class="member-meta mono" data-banned-at="' + escAttr(b.banned_at || '') + '">' +
              (b.banned_at ? esc(fmtStamp(b.banned_at)) + ' 차단' : '차단 시각 미상') +
            '</span>' +
            (g.status === 'closed'
              ? ''
              : '<button class="btn btn-sm btn-line" type="button" data-unban="' + escAttr(b.user_id) + '">차단 해제</button>') +
          '</div>';
        }).join('') + '</div>';

      el.querySelectorAll('[data-unban]').forEach(function (btn) {
        btn.addEventListener('click', function () {
          var uid = btn.getAttribute('data-unban');
          var row = btn.closest('.member-row');
          var label = row ? (row.querySelector('.member-name') || {}).textContent : '이 참석자';
          openConfirm('차단 해제', (label || '이 참석자') + '의 차단을 해제합니다. 초대 링크가 있으면 다시 입장할 수 있게 됩니다.', '차단 해제', function () {
            Store.unbanMember(g.id, uid).then(function () {
              toast('차단을 해제했어요. 초대 링크로 다시 입장할 수 있습니다.');
              paintMembers(g);
            }).catch(function (err) { toast(err.message || '차단을 해제하지 못했습니다.'); });
          });
        });
      });
    }).catch(function () {
      var el2 = $('#gBans');
      if (el2) { el2.hidden = true; el2.innerHTML = ''; }
    });
  }

  function paintGatheringMeta() {
    var countEl = $('#gCount');
    if (countEl) countEl.textContent = state.gatheringCards.length + '명 참여';
  }

  /** 카드 한 건에서 민감정보(연락처·알레르기)만 지운 사본을 만듭니다. */
  function withoutCardSecrets(card) {
    if (!card) return card;
    return Object.assign({}, card, {
      contact: '',
      contactShared: false,
      allergies: [],
      allergyNone: false,
      allergyState: 'private',
      allergyShared: false,
      ownerConsentContact: false,
      ownerConsentAllergy: false
    });
  }

  /**
   * 모임 종료 직후 — 서버 재조회(refreshCards)의 성공·실패·지연과 무관하게
   * 메모리(state)·DOM·열린 모달에 남은 연락처·알레르기를 즉시 지웁니다.
   */
  function scrubGatheringSecrets() {
    if (state.gatheringCards && state.gatheringCards.length) {
      state.gatheringCards = state.gatheringCards.map(withoutCardSecrets);
    }
    if (state.myConsent) {
      state.myConsent = Object.assign({}, state.myConsent, {
        consent_contact: false,
        consent_allergy: false,
        contact_consented_at: null,
        allergy_consented_at: null
      });
    }
    var modal = $('#modal');
    if (modal && !modal.hidden) closeModal();
  }

  function refreshConsent(g) {
    if (!g) return Promise.resolve(null);
    return Store.getMyConsent(g.id).then(function (c) {
      state.myConsent = c;
      return c;
    }).catch(function () { return null; });
  }

  function refreshCards(g, scroll) {
    if (!g) return Promise.resolve();
    return Store.listCards(g.id).then(function (cards) {
      // 카드 목록만으로는 '카드가 없음'과 '내가 내보내짐'을 구분할 수 없습니다.
      // 모임방을 다시 읽어 멤버십·상태를 함께 확인합니다.
      return Store.getGathering(g.slug, { strict: true }).then(function (fresh) {
        if (!fresh) {
          state.gathering = null;
          state.gatheringCards = [];
          paintAccessLost(g.slug);
          return;
        }
        // 다른 탭에서 종료한 경우처럼 재조회로 종료를 알게 되면 보관된 초대 토큰도 함께 지웁니다.
        if (fresh.status === 'closed' && Store.forgetInvite) Store.forgetInvite(fresh.slug);
        if (fresh.status !== g.status) {
          state.gathering = fresh;
          state.gatheringCards = cards;
          paintGathering(fresh, cards);
          return;
        }
        // 미리보기 상태에서 정식 멤버가 되었으면 최신 모임 정보로 바꿉니다.
        if (state.gathering && state.gathering.slug === fresh.slug) {
          state.gathering = Object.assign({}, state.gathering, fresh, { needs_join: false });
        }
        state.gatheringCards = cards;
        paintGatheringMeta();
        paintDashboard(g, cards);
        if (scroll) {
          var panel = $('#gJoin');
          if (panel) panel.scrollIntoView({ behavior: 'smooth', block: 'center' });
        }
      });
    }).catch(function (err) {
      toast(err.message || '모임 정보를 새로 고치지 못했습니다.');
    });
  }

  /** 내보내짐·모임 삭제 등으로 더 이상 볼 수 없을 때. */
  function paintAccessLost(slug) {
    var root = $('#gatheringRoot');
    if (!root) return;
    // 다시 들어올 수 없는 모임의 초대 토큰을 브라우저에 남기지 않습니다.
    if (slug && Store.forgetInvite) Store.forgetInvite(slug);
    root.innerHTML = '' +
      '<div class="g-head">' +
        '<a class="back-link" href="#/">← 처음으로</a>' +
        '<div class="eyebrow"><span class="eyebrow-line" aria-hidden="true"></span>ACCESS ENDED</div>' +
        '<h1 class="g-title">모임방을 볼 수 없습니다.</h1>' +
        '<p class="page-sub">방장이 참석자를 내보냈거나 모임이 삭제되었을 수 있습니다. 다시 들어가려면 방장에게 새 초대 링크를 받아 주세요.</p>' +
      '</div>' +
      '<div class="g-body"><a class="btn btn-solid" href="#/">처음으로</a></div>';
    if (state.unsubscribe) {
      try { state.unsubscribe(); } catch (e) { /* ignore */ }
      state.unsubscribe = null;
    }
  }

  function subscribeGathering(g) {
    if (state.subscribedGid === g.id && state.unsubscribe) return;
    if (state.unsubscribe) { try { state.unsubscribe(); } catch (e) { /* ignore */ } }
    state.subscribedGid = g.id;
    var timer = null;
    state.unsubscribe = Store.subscribe(g.id, function () {
      clearTimeout(timer);
      timer = setTimeout(function () { refreshCards(g, false); }, 260);
    }, function (status, err) {
      var live = $('#gLive');
      if (!live) return;
      if (status === 'SUBSCRIBED') {
        live.innerHTML = '<i class="live-dot"></i>LIVE';
        live.classList.remove('is-local');
      } else if (status === 'CHANNEL_ERROR' || status === 'TIMED_OUT' || status === 'error') {
        live.innerHTML = '<i class="live-dot"></i>RECONNECTING';
        live.classList.add('is-local');
      } else if (status === 'demo') {
        live.innerHTML = '<i class="live-dot"></i>LOCAL';
        live.classList.add('is-local');
      }
    });
  }

  /* ------------------------------------------------------------
     Dashboard
     ------------------------------------------------------------ */
  /** 이 카드의 알레르기가 통계에 포함되어도 되는가? (동의한 경우만) */
  function allergyIncluded(card) {
    if (!card) return false;
    if (card.ownerConsentAllergy !== null && card.ownerConsentAllergy !== undefined) return !!card.ownerConsentAllergy;
    return !!card.allergyShared;
  }

  function computeStats(cards) {
    cards = cards || [];
    var total = cards.length;
    var regionBase = 0;
    var drinkBase = 0;
    var allergyBase = 0;
    var allergyPrivate = 0;
    var noAlcoholPeople = [];
    var allergyNonePeople = [];
    var allergyUnset = 0;

    function tally(key, filter) {
      var map = {};
      cards.forEach(function (card) {
        if (filter && !filter(card)) return;
        var seen = {};
        (card[key] || []).forEach(function (raw) {
          var v = str(raw);
          if (!v || seen[v]) return;
          seen[v] = true;
          if (!map[v]) map[v] = { name: v, count: 0, people: [] };
          map[v].count += 1;
          map[v].people.push(card.nameKo || card.nameEn || '이름 없음');
        });
      });
      return Object.keys(map).map(function (k) { return map[k]; }).sort(function (a, b) {
        if (b.count !== a.count) return b.count - a.count;
        return a.name.localeCompare(b.name, 'ko');
      });
    }

    cards.forEach(function (c) {
      var card = normCard(c);
      if ((card.regions || []).length) regionBase += 1;
      if (card.drinkPrefs.length || card.noAlcohol) {
        drinkBase += 1;
        if (card.noAlcohol) noAlcoholPeople.push(card.nameKo || card.nameEn || '이름 없음');
      }
      if (!allergyIncluded(c)) {
        allergyPrivate += 1;
        return;
      }
      if (card.allergies.length || card.allergyNone) {
        allergyBase += 1;
        if (!card.allergies.length && card.allergyNone) allergyNonePeople.push(card.nameKo || card.nameEn || '이름 없음');
      } else {
        allergyUnset += 1;
      }
    });

    return {
      total: total,
      regionBase: regionBase,
      drinkBase: drinkBase,
      allergyBase: allergyBase,
      allergyPrivate: allergyPrivate,
      likes: tally('likes'),
      avoids: tally('avoids'),
      regions: tally('regions'),
      into: tally('into'),
      drinks: tally('drinkPrefs'),
      allergies: tally('allergies', allergyIncluded),
      noAlcoholCount: noAlcoholPeople.length,
      noAlcoholPeople: noAlcoholPeople,
      allergyNoneCount: allergyNonePeople.length,
      allergyNonePeople: allergyNonePeople,
      allergyUnset: allergyUnset
    };
  }

  function insightText(st) {
    if (!st.total) {
      return '아직 취향이 모이지 않았습니다. 초대 링크를 공유하면 통계가 바로 채워집니다.';
    }
    var bits = [];
    if (st.likes.length) bits.push('가장 많이 나온 음식은 ‘' + st.likes[0].name + '’ (' + st.likes[0].count + '명).');
    if (st.avoids.length) bits.push('피해야 할 요소 1위는 ‘' + st.avoids[0].name + '’ (' + st.avoids[0].count + '명)입니다.');
    var allergyBig = st.allergies[0];
    if (allergyBig) bits.push('알레르기는 ‘' + allergyBig.name + '’ (' + allergyBig.count + '명)을 꼭 확인하세요.');
    else if (st.allergyNoneCount && !st.allergyUnset) bits.push('알레르기를 공유한 참석자 중 확인할 항목은 없습니다.');
    if (st.allergyPrivate) bits.push('알레르기를 비공개한 참석자가 ' + st.allergyPrivate + '명입니다.');
    if (st.noAlcoholCount) bits.push('술을 마시지 않는 참석자가 ' + st.noAlcoholCount + '명입니다.');
    if (st.regions.length) bits.push('선호 지역은 ‘' + st.regions[0].name + '’이 가장 많습니다 (' + st.regions[0].count + '명).');
    if (!bits.length) return '이름만 남긴 참석자가 많습니다. 취향을 조금 더 채우면 통계가 풍성해집니다.';
    return bits.join(' ');
  }

  function barsHTML(rows, base, limit) {
    if (!rows.length) return '<p class="empty-note">아직 데이터가 없습니다.</p>';
    return '<div class="bars">' + rows.slice(0, limit || 6).map(function (row, i) {
      var pct = base ? Math.round((row.count / base) * 100) : 0;
      if (pct > 0 && pct < 2) pct = 2;
      return '<div class="bar-row' + (i === 0 ? ' is-top' : '') + '">' +
        '<span class="bar-name">' + esc(row.name) + '</span>' +
        '<span class="bar-track"><i class="bar-fill" style="width:' + pct + '%"></i></span>' +
        '<span class="bar-val">' + row.count + ' · ' + pct + '%</span>' +
      '</div>';
    }).join('') + '</div>';
  }

  function avoidListHTML(rows) {
    if (!rows.length) return '<p class="empty-note">피해야 할 요소가 없습니다.</p>';
    return '<div class="avoid-list">' + rows.slice(0, 8).map(function (row) {
      return '<div class="avoid-row">' +
        '<span class="avoid-item"><span class="x">✕</span>' + esc(row.name) + '</span>' +
        '<span class="avoid-names"><span class="avoid-count">' + row.count + '명</span>' + esc(row.people.join(', ')) + '</span>' +
      '</div>';
    }).join('') + '</div>';
  }

  function allergyListHTML(st) {
    var rows = st.allergies;
    var privateNote = st.allergyPrivate
      ? '<div class="avoid-row is-quiet"><span class="avoid-item"><span class="alert-dot">–</span>비공개</span>' +
        '<span class="avoid-names"><span class="avoid-count">' + st.allergyPrivate + '명</span> 동의하지 않아 표시하지 않습니다</span></div>'
      : '';
    if (!rows.length && !st.allergyNoneCount) {
      return '<p class="empty-note">알레르기를 공유한 참석자가 없습니다.</p>' +
        (privateNote ? '<div class="avoid-list">' + privateNote + '</div>' : '') +
        '<p class="stat-foot">동의한 참석자의 알레르기만 집계합니다.</p>';
    }
    var html = '<div class="avoid-list">';
    rows.slice(0, 8).forEach(function (row) {
      html += '<div class="avoid-row">' +
        '<span class="avoid-item"><span class="alert-dot">!</span>' + esc(row.name) + '</span>' +
        '<span class="avoid-names"><span class="avoid-count">' + row.count + '명</span>' + esc(row.people.join(', ')) + '</span>' +
      '</div>';
    });
    if (st.allergyNoneCount) {
      html += '<div class="avoid-row is-quiet">' +
        '<span class="avoid-item"><span class="alert-dot">–</span>알레르기 없음</span>' +
        '<span class="avoid-names"><span class="avoid-count">' + st.allergyNoneCount + '명</span>' + esc(st.allergyNonePeople.join(', ')) + '</span>' +
      '</div>';
    }
    html += privateNote;
    html += '</div>';
    html += '<p class="stat-foot">공유 ' + st.allergyBase + '명 · 비공개 ' + st.allergyPrivate + '명 · 미입력 ' + st.allergyUnset + '명. ‘없음’과 ‘미입력’, ‘비공개’는 다릅니다.</p>';
    return html;
  }

  function drinkHTML(st) {
    var base = st.drinkBase;
    var html = st.drinks.length ? barsHTML(st.drinks, base, 9) : '<p class="empty-note">주류 취향을 고른 참석자가 없습니다.</p>';
    if (st.noAlcoholCount) {
      html += '<div class="mini-row"><span>술을 마시지 않아요</span><b>' + st.noAlcoholCount + '명</b></div>';
    }
    if (!st.drinkBase) html += '<p class="stat-foot">주류는 선택 항목입니다 · 미입력 ' + st.total + '명</p>';
    return html;
  }

  function talkHTML(rows) {
    if (!rows.length) return '<p class="empty-note">아직 관심사가 없습니다.</p>';
    return '<div class="talk-chips">' + rows.slice(0, 12).map(function (row) {
      return '<span class="talk-chip">' + esc(row.name) + '<b>' + row.count + '</b></span>';
    }).join('') + '</div>';
  }

  function miniCardHTML(card, idx) {
    var c = normCard(card);
    var likeText = c.likes.length ? c.likes.slice(0, 2).join(' · ') : (c.nameEn ? '' : '취향 미입력');
    var bits = [];
    if (c.avoids.length) bits.push('✕ ' + c.avoids.slice(0, 1).join(' · ') + (c.avoids.length > 1 ? ' 외 ' + (c.avoids.length - 1) : ''));
    var showAllergy = allergyIncluded(card) || c.ownerConsentAllergy === true || c.allergyShared;
    if (showAllergy && c.allergies.length) bits.push('! 알레르기 ' + c.allergies.slice(0, 1).join('') + (c.allergies.length > 1 ? ' 외' : ''));
    else if (showAllergy && c.allergyNone) bits.push('알레르기 없음');
    var avoidText = bits.length ? bits.join(' / ') : '기피 없음';
    return '<button type="button" class="mini-card theme-' + c.theme + '" data-idx="' + idx + '" aria-label="' + escAttr(c.nameKo || c.nameEn) + ' 카드 보기">' +
      '<span class="mini-top"><span class="mono">NO. ' + serialFor(c) + '</span><span class="mono">' + esc(CITY) + '</span></span>' +
      '<span class="mini-name">' + esc(c.nameKo || '이름 없음') + '</span>' +
      (c.nameEn ? '<span class="mini-en">' + esc(c.nameEn) + '</span>' : '') +
      '<span class="mini-tags">' + esc(likeText) + (likeText ? '<br>' : '') + esc(avoidText) + '</span>' +
      '<span class="mini-foot"><span>취향 보기</span><span>→</span></span>' +
    '</button>';
  }

  function paintDashboard(g, cards) {
    var dash = $('#gDash');
    if (!dash) return;
    var st = computeStats(cards);
    var hasSample = cards.some(function (c) { return c.is_sample; });
    var demoActions = Store.isDemo
      ? '<button class="btn btn-sm btn-line" type="button" data-act="seed">' + (hasSample ? '샘플 비우기' : '샘플 6명 추가') + '</button>'
      : '';

    dash.innerHTML = '' +
      '<div class="dash-head">' +
        '<div>' +
          '<div class="stat-label">TASTE DASHBOARD</div>' +
          '<h2 class="dash-title">취향 대시보드</h2>' +
          '<span class="dash-count">' + st.total + ' CARDS · ' + (Store.isDemo ? 'LOCAL' : 'REALTIME') + '</span>' +
        '</div>' +
        '<div class="dash-actions">' +
          demoActions +
          '<button class="btn btn-sm btn-line" type="button" data-act="summary">요약 복사</button>' +
          '<button class="btn btn-sm btn-line" type="button" data-act="allergySummary">알레르기 안내</button>' +
          '<button class="btn btn-sm btn-line" type="button" data-act="refresh">새로고침</button>' +
        '</div>' +
      '</div>' +
      '<p class="insight">' + esc(insightText(st)) + '</p>' +
      '<div class="stats-grid">' +
        '<div class="stat-card">' +
          '<div class="stat-head"><div><div class="stat-label">Likes Top</div><div class="stat-name">좋아하는 음식</div></div><span class="stat-sub">' + st.total + '명 기준</span></div>' +
          barsHTML(st.likes, st.total, 8) +
        '</div>' +
        '<div class="stat-card">' +
          '<div class="stat-head"><div><div class="stat-label">Drink</div><div class="stat-name">주류 취향</div></div><span class="stat-sub">' + st.drinkBase + '명 응답</span></div>' +
          drinkHTML(st) +
        '</div>' +
        '<div class="stat-card">' +
          '<div class="stat-head"><div><div class="stat-label">Avoid</div><div class="stat-name">피해야 할 요소</div></div><span class="stat-sub">' + st.avoids.length + '종</span></div>' +
          avoidListHTML(st.avoids) +
          '<p class="stat-foot">기피 음식입니다. 알레르기는 별도 카드에서 따로 집계합니다.</p>' +
        '</div>' +
        '<div class="stat-card stat-card-alert">' +
          '<div class="stat-head"><div><div class="stat-label">Allergy</div><div class="stat-name">알레르기</div></div><span class="stat-sub">' + st.allergyBase + '명 응답</span></div>' +
          allergyListHTML(st) +
        '</div>' +
        '<div class="stat-card">' +
          '<div class="stat-head"><div><div class="stat-label">Regions</div><div class="stat-name">선호 모임 지역</div></div><span class="stat-sub">' + st.regionBase + '명 응답</span></div>' +
          barsHTML(st.regions, st.regionBase, 5) +
        '</div>' +
        '<div class="stat-card">' +
          '<div class="stat-head"><div><div class="stat-label">Small Talk</div><div class="stat-name">공통 관심사</div></div><span class="stat-sub">' + st.into.length + '종</span></div>' +
          talkHTML(st.into) +
        '</div>' +
      '</div>' +
      '<div class="gallery-head"><h3 class="gallery-title">참석자 카드</h3><span class="gallery-count">' + cards.length + ' CARDS</span></div>' +
      (cards.length
        ? '<div class="gallery">' + cards.map(miniCardHTML).join('') + '</div>'
        : '<p class="empty-note">아직 참석자 카드가 없습니다. 첫 번째로 취향을 남겨 보세요.</p>');
  }

  /**
   * 모임 요약 — 외부로 복사될 수 있으므로 기본값은 안전한 형태입니다.
   *   · 참석자 이름 + 알레르기 결합 정보를 넣지 않습니다.
   *   · 초대 링크를 넣지 않습니다(방장이 별도로 복사).
   *   · 알레르기는 항목별 인원 수만 넣습니다.
   */
  function summaryText(g, cards, opts) {
    opts = opts || {};
    var st = computeStats(cards);
    var lines = [];
    lines.push('[TasteCard] ' + (g ? g.title : '모임') + ' · ' + cards.length + '명 참여');
    if (g && g.default_region) lines.push('지역: ' + g.default_region);
    if (st.likes.length) lines.push('좋아하는 음식: ' + st.likes.slice(0, 6).map(function (r) { return r.name + '(' + r.count + ')'; }).join(', '));
    if (st.avoids.length) lines.push('피해야 할 요소: ' + st.avoids.map(function (r) { return r.name + '(' + r.count + ')'; }).join(', '));
    if (st.allergies.length) {
      lines.push('알레르기(공유 동의자): ' + st.allergies.map(function (r) { return r.name + '(' + r.count + '명)'; }).join(', '));
    } else if (st.allergyNoneCount) {
      lines.push('알레르기: 공유 동의자 중 확인된 항목 없음');
    }
    if (st.allergyPrivate) lines.push('알레르기 비공개: ' + st.allergyPrivate + '명 (집계 제외)');
    if (st.drinks.length) lines.push('주류 취향: ' + st.drinks.map(function (r) { return r.name + '(' + r.count + ')'; }).join(', '));
    if (st.noAlcoholCount) lines.push('술을 마시지 않음: ' + st.noAlcoholCount + '명');
    if (st.regions.length) lines.push('선호 지역: ' + st.regions.slice(0, 5).map(function (r) { return r.name + '(' + r.count + ')'; }).join(', '));
    if (st.into.length) lines.push('요즘 관심사: ' + st.into.slice(0, 8).map(function (r) { return r.name; }).join(', '));
    if (opts.includeInvite && g && state.inviteToken) lines.push(gatheringUrl(g, state.inviteToken));
    lines.push('※ 참석자 이름과 알레르기를 연결한 정보, 초대 링크는 요약에 넣지 않았습니다.');
    return lines.join('\n');
  }

  /** 알레르기 안내 문구 — 외부 공유용. 이름 없이 항목별 인원만. */
  function allergyNoticeText(g, cards) {
    var st = computeStats(cards);
    var lines = ['[TasteCard] ' + (g ? g.title : '모임') + ' · 알레르기 안내'];
    if (st.allergies.length) {
      st.allergies.forEach(function (r) { lines.push('· ' + r.name + ' — ' + r.count + '명'); });
    } else {
      lines.push('· 공유된 알레르기 항목이 없습니다.');
    }
    if (st.allergyNoneCount) lines.push('· 알레르기 없음 — ' + st.allergyNoneCount + '명');
    if (st.allergyPrivate) lines.push('· 비공개 — ' + st.allergyPrivate + '명 (확인 필요)');
    lines.push('※ 개인 이름은 포함하지 않았습니다. 자리에서 본인 확인을 해 주세요.');
    return lines.join('\n');
  }

  /* ------------------------------------------------------------
     Shared card view
     ------------------------------------------------------------ */
  function renderSharedCard(payload) {
    var root = $('#sharedCardRoot');
    if (!root) return;
    var card = decodeCard(payload);
    if (!card) {
      showMissing('카드를 읽을 수 없어요.', '링크가 손상되었거나 지원하지 않는 형식입니다. 새로 만들어 주세요.');
      return;
    }
    state.shareCard = card;
    var url = cardUrl(card);

    root.innerHTML = '' +
      '<div class="page-head">' +
        '<a class="back-link" href="#/">← 처음으로</a>' +
        '<div class="eyebrow"><span class="eyebrow-line" aria-hidden="true"></span>TASTECARD · SHARED</div>' +
        '<h1 class="page-title">' + esc(card.nameKo) + '의 TasteCard</h1>' +
        '<p class="page-sub">' + esc(card.nameEn || '') + ' · NO. ' + serialFor(card) + ' · ' + esc(CITY) + '</p>' +
      '</div>' +
      '<div class="shared-grid">' +
        '<div class="shared-card-col">' +
          '<div class="card-stage" id="sharedStage" data-side="front"></div>' +
          '<div class="preview-tools">' +
            '<div class="theme-dots" aria-hidden="true"><span class="mono muted">' + (card.theme === 'obsidian' ? 'MATTE BLACK' : 'PURE WHITE') + '</span></div>' +
            '<div class="preview-tools-right"><button class="tool-btn" type="button" id="sharedFlip">앞 / 뒤</button></div>' +
          '</div>' +
          '<dl class="shared-meta">' +
            (card.drinkPrefs.length || card.noAlcohol ? '<div class="shared-meta-row"><dt>Drink</dt><dd>' + esc(card.noAlcohol ? '마시지 않음' : card.drinkPrefs.join(' · ')) + '</dd></div>' : '') +
            (card.allergies.length || card.allergyNone ? '<div class="shared-meta-row"><dt>Allergy</dt><dd>' + esc(card.allergyNone ? 'allergy (none)' : card.allergies.join(' · ')) + '</dd></div>' : '') +
            (card.regions.length ? '<div class="shared-meta-row"><dt>Regions</dt><dd>' + esc(card.regions.join(' · ')) + '</dd></div>' : '') +
            (card.role ? '<div class="shared-meta-row"><dt>Affiliation</dt><dd>' + esc(card.role) + '</dd></div>' : '') +
            (card.contact ? '<div class="shared-meta-row"><dt>Contact</dt><dd>' + esc(card.contact) + '</dd></div>' : '') +
            '<div class="shared-meta-row"><dt>Card No.</dt><dd>NO. ' + serialFor(card) + ' · ' + esc(CITY) + '</dd></div>' +
          '</dl>' +
        '</div>' +
        '<aside class="shared-actions">' +
          '<div class="action-card">' +
            '<div class="action-card-label mono">SHARE</div>' +
            '<button class="action-btn action-btn-primary" type="button" id="sharedPng"><span>명함 이미지 저장 <span class="mono">PNG</span></span><span class="action-arrow">↓</span></button>' +
            '<button class="action-btn" type="button" id="sharedCopyLink"><span>카드 링크 복사</span><span class="action-arrow">→</span></button>' +
            '<button class="action-btn" type="button" id="sharedCopyText"><span>텍스트로 복사</span><span class="action-arrow">→</span></button>' +
          '</div>' +
          '<div class="action-card">' +
            '<div class="action-card-label mono">YOUR TURN</div>' +
            '<p class="action-copy">나도 15초면 내 취향 명함을 만들 수 있습니다. 모임방을 열면 참석자들의 취향이 자동으로 정리됩니다.</p>' +
            '<a class="btn btn-solid btn-block" href="#/new">내 TasteCard 만들기</a>' +
          '</div>' +
          '<div class="qr-inline">' +
            '<div class="qr-box" id="sharedQr"></div>' +
            '<p><b class="mono">CARD QR</b><br>이 QR을 스캔하면 이 카드가 그대로 열립니다.</p>' +
          '</div>' +
        '</aside>' +
      '</div>';

    renderCardInto($('#sharedStage'), card, 'front');
    renderQr($('#sharedQr'), url);

    var flip = $('#sharedFlip');
    if (flip) flip.addEventListener('click', function () { flipStage($('#sharedStage')); });
    var png = $('#sharedPng');
    if (png) png.addEventListener('click', function () { downloadCardPNG(card, undefined, undefined, { foreign: true }); });
    var cl = $('#sharedCopyLink');
    if (cl) cl.addEventListener('click', function () { openShareModal(card, 'link', { foreign: true }); });
    var ct = $('#sharedCopyText');
    if (ct) ct.addEventListener('click', function () { openShareModal(card, 'text', { foreign: true }); });
  }

  function cardText(card, opts) {
    var c = stripSensitive(card, opts);
    var lines = ['[TasteCard] ' + (c.nameKo || c.nameEn) + (c.nameEn ? ' (' + c.nameEn + ')' : '')];
    if (c.likes.length) lines.push('Likes · 좋아하는 음식: ' + c.likes.join(', '));
    if (c.avoids.length) lines.push('Avoid · 못 먹는 음식: ' + c.avoids.map(function (v) { return '✕ ' + v; }).join(', '));
    if (c.drinkPrefs.length) lines.push('Drink · 주류 취향: ' + c.drinkPrefs.join(', '));
    if (c.noAlcohol) lines.push('Drink · 주류 취향: 마시지 않음 (무알코올)');
    if (c.allergies.length) lines.push('Allergy · 알레르기: ' + c.allergies.join(', '));
    if (c.allergyNone) lines.push('Allergy · 알레르기: allergy (none)');
    if (c.notes.length) lines.push('Dining Note · 식사 메모: ' + c.notes.join(', '));
    if (c.into.length) lines.push('Lately, I\'m into: ' + c.into.join(', '));
    if (c.regions.length) lines.push('Regions · 선호 지역: ' + c.regions.join(', '));
    if (c.role) lines.push('소속: ' + c.role);
    if (c.contact) lines.push('연락처: ' + c.contact);
    return lines.join('\n');
  }

  /* ------------------------------------------------------------
     QR
     ------------------------------------------------------------ */
  function renderQr(host, text) {
    if (!host) return;
    try {
      if (typeof global.qrcode !== 'function') { host.hidden = true; return; }
      var qr = global.qrcode(0, 'M');
      qr.addData(text);
      qr.make();
      var url = qr.createDataURL(8, 2);
      host.innerHTML = '<img src="' + url + '" alt="QR 코드">';
    } catch (e) {
      host.hidden = true;
    }
  }

  /* ------------------------------------------------------------
     PNG export — 내용에 따라 높이가 달라집니다
     ------------------------------------------------------------ */
  function palette(theme) {
    return theme === 'obsidian'
      ? { bg: '#181817', ink: '#F4F1EA', muted: '#9A958B', line: '#302F2C', alert: '#C8A98A' }
      : { bg: '#FFFFFF', ink: '#111111', muted: '#8C8880', line: '#E4E1D8', alert: '#8C5A3C' };
  }

  function ensureFonts() {
    if (!document.fonts || !document.fonts.load) return Promise.resolve();
    var jobs = [];
    try {
      jobs.push(document.fonts.load('600 58px Hahmlet'));
      jobs.push(document.fonts.load('italic 400 32px "Bodoni Moda"'));
      jobs.push(document.fonts.load('400 18px "JetBrains Mono"'));
      jobs.push(document.fonts.load('500 30px "Pretendard Variable"'));
      jobs.push(document.fonts.load('500 30px Pretendard'));
    } catch (e) { /* ignore */ }
    return Promise.all(jobs).catch(function () { return null; }).then(function () {
      if (document.fonts.ready) return document.fonts.ready.catch(function () { return null; });
    });
  }

  function drawMono(ctx, text, x, y, size, color, tracking, align) {
    ctx.save();
    ctx.fillStyle = color;
    ctx.font = '400 ' + size + 'px "JetBrains Mono", monospace';
    ctx.textAlign = 'left';
    var i, chars = Array.from(String(text));
    var width = 0;
    for (i = 0; i < chars.length; i++) width += ctx.measureText(chars[i]).width + tracking;
    width = Math.max(0, width - tracking);
    var startX = x;
    if (align === 'right') startX = x - width;
    else if (align === 'center') startX = x - width / 2;
    for (i = 0; i < chars.length; i++) {
      ctx.fillText(chars[i], startX, y);
      startX += ctx.measureText(chars[i]).width + tracking;
    }
    ctx.restore();
    return width;
  }

  function wrapLines(ctx, text, maxWidth, maxLines) {
    var chars = Array.from(String(text));
    var lines = [];
    var line = '';
    var i = 0;
    while (i < chars.length) {
      var ch = chars[i];
      if (line && ctx.measureText(line + ch).width > maxWidth) {
        lines.push(line.replace(/\s+$/, ''));
        if (lines.length >= maxLines) break;
        line = ch === ' ' ? '' : ch;
      } else {
        line += ch;
      }
      i += 1;
    }
    if (lines.length < maxLines && line) lines.push(line.replace(/\s+$/, ''));
    var truncated = i < chars.length;
    if (truncated && lines.length) {
      var last = lines[lines.length - 1];
      while (last.length && ctx.measureText(last + '…').width > maxWidth) last = last.slice(0, -1);
      lines[lines.length - 1] = last + '…';
    }
    return lines;
  }

  /* --- 레이아웃 계산 (측정용 ctx 하나로 높이를 먼저 구합니다) --- */
  var LAYOUT = {
    pad: 76,
    gap: 64,
    labelGap: 48,
    valueLine: 42,
    valueSize: 30,
    extraLine: 40,
    rowGap: 34,
    headerTop: 76,
    nameY: 186,
    nameEnY: 238,
    ruleY: 266,
    blocksTop: 308,
    footRuleFromBottom: 92,
    footTextFromBottom: 50
  };

  function frontCells(c) {
    var colW = (CARD_W - LAYOUT.pad * 2 - LAYOUT.gap) / 2;
    var drinkText = c.noAlcohol ? '무알코올' : c.drinkPrefs.join(' · ');
    var allergyText = c.allergyNone ? 'allergy (none)' : c.allergies.join(' · ');
    var rows = [[
      { label: 'LIKES · 좋아하는 음식', value: c.likes.join(' · '), extra: drinkText, extraKind: 'drink' },
      { label: 'AVOID · 못 먹는 음식', value: c.avoids.map(function (v) { return '✕ ' + v; }).join(' · '), extra: allergyText, extraKind: 'allergy' }
    ]];
    var middle = [];
    if (c.notes.length) middle.push({ label: 'DINING NOTE · 식사 메모', value: c.notes.join(' · ') });
    if (c.into.length) middle.push({ label: 'LATELY, I\'M INTO…', value: c.into.join(' · ') });
    if (middle.length) rows.push(middle);
    if (c.regions.length) rows.push([{ label: 'REGIONS · 선호 지역', value: c.regions.join(' · '), full: true }]);
    return { colW: colW, rows: rows };
  }

  function measureCell(ctx, cell, width) {
    ctx.save();
    ctx.font = '500 ' + LAYOUT.valueSize + 'px "Pretendard Variable", Pretendard, sans-serif';
    var lines = cell.value ? wrapLines(ctx, cell.value, width, 3) : ['—'];
    ctx.restore();
    var h = LAYOUT.labelGap + lines.length * LAYOUT.valueLine;
    if (cell.extra) h += LAYOUT.extraLine;
    return { lines: lines, height: h, cell: cell, width: width };
  }

  function frontGeometry(ctx, c) {
    var geo = frontCells(c);
    var total = LAYOUT.blocksTop;
    var rows = geo.rows.map(function (row) {
      var cells = row.map(function (cell) {
        return measureCell(ctx, cell, cell.full ? (CARD_W - LAYOUT.pad * 2) : geo.colW);
      });
      var h = Math.max.apply(null, cells.map(function (m) { return m.height; }));
      total += h + LAYOUT.rowGap;
      return { cells: cells, height: h };
    });
    total -= LAYOUT.rowGap;
    total += LAYOUT.footRuleFromBottom + 20;
    return { rows: rows, colW: geo.colW, height: Math.max(CARD_H, Math.ceil(total)) };
  }

  function backGeometry(ctx, c) {
    var fullW = CARD_W - LAYOUT.pad * 2;
    var cells = [
      { label: 'AFFILIATION · 소속 / 직함', value: c.role, mono: false, placeholder: '미등록' },
      { label: 'CONTACT · 연락처 / SNS', value: c.contact, mono: true, placeholder: '미등록' },
      { label: 'ALLERGY · 알레르기', value: c.allergyNone ? 'allergy (none)' : c.allergies.join(' · '), mono: false, placeholder: '미등록' }
    ].map(function (cell) {
      ctx.save();
      ctx.font = cell.mono
        ? '400 24px "JetBrains Mono", monospace'
        : '500 ' + LAYOUT.valueSize + 'px "Pretendard Variable", Pretendard, sans-serif';
      var lines = wrapLines(ctx, cell.value || cell.placeholder, fullW, cell.mono ? 3 : 2);
      ctx.restore();
      var h = LAYOUT.labelGap + lines.length * (cell.mono ? 36 : LAYOUT.valueLine);
      return { cell: cell, lines: lines, height: h };
    });
    var total = LAYOUT.blocksTop;
    cells.forEach(function (m) { total += m.height + 34; });
    total += LAYOUT.footRuleFromBottom;
    return { cells: cells, fullW: fullW, height: Math.max(CARD_H, Math.ceil(total)) };
  }

  function drawSpecCell(ctx, m, x, y, pal) {
    var cell = m.cell;
    drawMono(ctx, cell.label, x, y, 16, pal.muted, 2.2);
    var mono = !!cell.mono;
    ctx.fillStyle = cell.value ? pal.ink : pal.muted;
    ctx.font = mono
      ? '400 24px "JetBrains Mono", monospace'
      : '500 ' + LAYOUT.valueSize + 'px "Pretendard Variable", Pretendard, sans-serif';
    for (var i = 0; i < m.lines.length; i++) {
      ctx.fillText(m.lines[i], x, y + LAYOUT.labelGap + i * (mono ? 36 : LAYOUT.valueLine));
    }
    return m;
  }

  function drawExtra(ctx, cell, x, y, width, pal) {
    if (!cell.extra) return;
    var yy = y + LAYOUT.extraLine - 4;
    ctx.save();
    if (cell.extraKind === 'drink') {
      // 작은 와인잔 아이콘
      ctx.strokeStyle = pal.muted;
      ctx.lineWidth = 1.5;
      ctx.lineCap = 'round';
      var cx = x + 7.5, top = yy - 14.5;
      // 와인잔: 볼
      ctx.beginPath();
      ctx.moveTo(cx - 6.2, top);
      ctx.lineTo(cx + 6.2, top);
      ctx.bezierCurveTo(cx + 6.2, top + 7.6, cx + 2.8, top + 11.4, cx, top + 11.6);
      ctx.bezierCurveTo(cx - 2.8, top + 11.4, cx - 6.2, top + 7.6, cx - 6.2, top);
      ctx.stroke();
      // 스템 · 받침
      ctx.beginPath();
      ctx.moveTo(cx, top + 11.4);
      ctx.lineTo(cx, top + 17);
      ctx.moveTo(cx - 4.6, top + 17);
      ctx.lineTo(cx + 4.6, top + 17);
      ctx.stroke();
      ctx.lineCap = 'butt';
      ctx.fillStyle = pal.muted;
      ctx.font = '400 19px "Pretendard Variable", Pretendard, sans-serif';
      ctx.fillText(cell.extra, x + 26, yy);
    } else if (cell.extra === 'allergy (none)') {
      ctx.fillStyle = pal.muted;
      ctx.font = 'italic 400 20px "Bodoni Moda", Georgia, serif';
      var only = wrapLines(ctx, cell.extra, width, 1);
      ctx.fillText(only[0] || '', x, yy);
    } else {
      drawMono(ctx, 'ALLERGY', x, yy, 12, pal.alert, 1.8);
      ctx.fillStyle = pal.ink;
      ctx.font = '400 19px "Pretendard Variable", Pretendard, sans-serif';
      var lines = wrapLines(ctx, cell.extra, width - 66, 1);
      ctx.fillText(lines[0] || '', x + 66, yy);
    }
    ctx.restore();
  }

  function drawCard(ctx, card, side) {
    var c = normCard(card);
    var pal = palette(c.theme);
    var W = CARD_W;
    var geo = side === 'front' ? frontGeometry(ctx, c) : backGeometry(ctx, c);
    var H = geo.height;

    ctx.save();
    ctx.fillStyle = pal.bg;
    ctx.fillRect(0, 0, W, H);
    ctx.strokeStyle = pal.line;
    ctx.lineWidth = 2;
    ctx.strokeRect(1, 1, W - 2, H - 2);

    drawMono(ctx, side === 'front' ? 'TASTECARD · PRIVATE PALATE' : 'BUSINESS PROFILE · OPTIONAL', LAYOUT.pad, LAYOUT.headerTop, 18, pal.muted, 3.2);
    drawMono(ctx, side === 'front' ? 'PRIVATE' : 'BACK', W - LAYOUT.pad, LAYOUT.headerTop, 14, pal.muted, 2.4, 'right');

    ctx.textAlign = 'left';
    ctx.fillStyle = pal.ink;
    ctx.font = '600 58px Hahmlet, "Nanum Myeongjo", serif';
    ctx.fillText(c.nameKo || '이름 없음', LAYOUT.pad, LAYOUT.nameY);

    if (c.nameEn) {
      ctx.save();
      ctx.globalAlpha = 0.88;
      ctx.font = 'italic 400 32px "Bodoni Moda", Georgia, serif';
      ctx.fillText(c.nameEn, LAYOUT.pad, LAYOUT.nameEnY);
      ctx.restore();
    }

    ctx.strokeStyle = pal.line;
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.moveTo(LAYOUT.pad, LAYOUT.ruleY);
    ctx.lineTo(W - LAYOUT.pad, LAYOUT.ruleY);
    ctx.stroke();

    if (side === 'front') {
      var y = LAYOUT.blocksTop;
      geo.rows.forEach(function (row) {
        var isFull = row.cells.length === 1;
        row.cells.forEach(function (m, idx) {
          var x = isFull ? LAYOUT.pad : (idx === 0 ? LAYOUT.pad : LAYOUT.pad + geo.colW + LAYOUT.gap);
          drawSpecCell(ctx, m, x, y, pal);
          if (m.cell.extra) drawExtra(ctx, m.cell, x, y + LAYOUT.labelGap + m.lines.length * LAYOUT.valueLine, m.width, pal);
        });
        y += row.height + LAYOUT.rowGap;
      });
    } else {
      var by = LAYOUT.blocksTop;
      geo.cells.forEach(function (m) {
        drawSpecCell(ctx, m, LAYOUT.pad, by, pal);
        by += m.height + 34;
      });
    }

    ctx.strokeStyle = pal.line;
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.moveTo(LAYOUT.pad, H - LAYOUT.footRuleFromBottom);
    ctx.lineTo(W - LAYOUT.pad, H - LAYOUT.footRuleFromBottom);
    ctx.stroke();

    drawMono(ctx, 'NO. ' + serialFor(c) + ' · ' + CITY, LAYOUT.pad, H - LAYOUT.footTextFromBottom, 15, pal.muted, 2.4);
    drawMono(ctx, side === 'front' ? 'TASTECARD' : 'TASTECARD · BACK', W - LAYOUT.pad, H - LAYOUT.footTextFromBottom, 12, pal.muted, 2.2, 'right');

    ctx.restore();
    return H;
  }

  /** 카드 높이를 먼저 재고 캔버스를 그 크기로 만듭니다(동적 높이). */
  function measureSides(card, sides) {
    var measure = document.createElement('canvas').getContext('2d');
    var heights = sides.map(function (side) {
      var c = normCard(card);
      return side === 'front' ? frontGeometry(measure, c).height : backGeometry(measure, c).height;
    });
    return heights;
  }

  function makeCardImage(card, onlyFront, opts) {
    var c = stripSensitive(card, opts);
    var sides = (!onlyFront && hasBack(c)) ? ['front', 'back'] : ['front'];
    var scale = 2;
    var gap = 28;
    var heights = measureSides(c, sides);
    var totalH = heights.reduce(function (a, b) { return a + b; }, 0) + gap * (sides.length - 1);

    var canvas = document.createElement('canvas');
    canvas.width = CARD_W * scale;
    canvas.height = totalH * scale;
    var ctx = canvas.getContext('2d');
    if (!ctx) throw new Error('이 브라우저에서는 이미지를 만들 수 없습니다.');
    var pal = palette(c.theme);
    ctx.fillStyle = pal.bg;
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.scale(scale, scale);

    var y = 0;
    sides.forEach(function (side, i) {
      ctx.save();
      ctx.translate(0, y);
      y += drawCard(ctx, c, side) + (i < sides.length - 1 ? gap : 0);
      ctx.restore();
    });
    return { canvas: canvas, count: sides.length, heights: heights };
  }

  function downloadCardPNG(card, onlyFront, opts, ctx) {
    var c = normCard(card);
    ctx = ctx || {};
    if (!c.nameKo && !c.nameEn) { toast('이름을 먼저 입력해 주세요.'); return; }
    if (ctx.foreign) opts = { includeContact: false, includeAllergies: false, foreign: true };

    if (onlyFront === undefined) {
      openDownloadChoiceModal(c, ctx);
      return;
    }

    ensureFonts().then(function () {
      var out = makeCardImage(c, !!onlyFront, opts);
      var canvas = out.canvas;
      var suffix = onlyFront ? '_front' : (out.count > 1 ? '_front-back' : '');
      var filename = 'TasteCard_' + safeName(c.nameEn || c.nameKo) + suffix + '.png';
      var isIOS = /iPad|iPhone|iPod/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);

      if (isIOS || !canvas.toBlob) {
        var dataUrl = canvas.toDataURL('image/png');
        openImageModal(dataUrl, filename);
        return;
      }
      canvas.toBlob(function (blob) {
        if (!blob) { openImageModal(canvas.toDataURL('image/png'), filename); return; }
        var url = URL.createObjectURL(blob);
        var a = document.createElement('a');
        a.href = url;
        a.download = filename;
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(function () { URL.revokeObjectURL(url); }, 6000);
        toast(onlyFront ? '앞면 명함 이미지를 저장했어요.' : '명함 이미지를 저장했어요.');
      }, 'image/png');
    }).catch(function (err) {
      toast((err && err.message) || '이미지를 저장하지 못했습니다.');
    });
  }

  function privacyOptionsHTML(card, ctx) {
    var c = normCard(card);
    if (ctx && ctx.foreign) {
      return '<div class="privacy-options">' +
        '<div class="privacy-options-head">민감 정보 <span class="mono">포함 안 함</span></div>' +
        '<p class="field-help">타인이 만든 명함의 연락처·알레르기는 내보내기에 포함할 수 없습니다.</p>' +
      '</div>';
    }
    var bits = [];
    if (c.contact) bits.push('연락처');
    if (c.allergies.length || c.allergyNone) bits.push('알레르기');
    return '' +
      '<div class="privacy-options">' +
        '<div class="privacy-options-head">공유에 포함할 민감 정보 <span class="mono">기본 제외</span></div>' +
        '<label class="privacy-check"><input type="checkbox" id="shareIncludeContact">' +
          '<span>연락처 포함' + (c.contact ? '' : ' <i>(입력 없음)</i>') + '</span></label>' +
        '<label class="privacy-check"><input type="checkbox" id="shareIncludeAllergies">' +
          '<span>알레르기 포함' + ((c.allergies.length || c.allergyNone) ? '' : ' <i>(입력 없음)</i>') + '</span></label>' +
        (bits.length ? '' : '<p class="field-help" style="margin-top:4px">지금 카드에는 연락처·알레르기가 입력되어 있지 않습니다.</p>') +
      '</div>';
  }

  function readPrivacyCheckboxes(ctx) {
    if (ctx && ctx.foreign) return { includeContact: false, includeAllergies: false, foreign: true };
    var contact = $('#shareIncludeContact');
    var allergies = $('#shareIncludeAllergies');
    return {
      includeContact: !!(contact && contact.checked),
      includeAllergies: !!(allergies && allergies.checked)
    };
  }

  function openDownloadChoiceModal(card, ctx) {
    ctx = ctx || {};
    var html = '<div class="download-choice-body">' +
      '<p class="field-help" style="margin-bottom:14px">저장할 방식을 선택해 주세요. 연락처와 알레르기는 기본으로 빠집니다 — 명함 이미지는 카톡으로 전달될 수 있습니다.</p>' +
      privacyOptionsHTML(card, ctx) +
      '<div style="display:flex; flex-direction:column; gap:10px; margin-top:16px;">' +
        '<button class="btn btn-solid btn-block" type="button" id="btnSaveFrontOnly">앞면만 저장 (취향 명함)</button>' +
        '<button class="btn btn-line btn-block" type="button" id="btnSaveFrontBack">앞면 + 뒷면 함께 저장 (소속 정보)</button>' +
      '</div>' +
      '<p class="privacy-warn">‘공유받은 상대방에게 전달될 수 있으니’ 민감한 정보는 꼭 필요한 경우에만 포함하세요. 이미 저장·전달된 이미지는 회수할 수 없습니다.</p>' +
      '<div class="modal-actions" style="margin-top:12px"><button class="btn btn-sm btn-line" type="button" data-close>취소</button></div>' +
      '</div>';
    openModal('PNG 저장 선택', html);
    var frontBtn = $('#btnSaveFrontOnly');
    var bothBtn = $('#btnSaveFrontBack');
    if (frontBtn) frontBtn.addEventListener('click', function () { var o = readPrivacyCheckboxes(ctx); closeModal(); downloadCardPNG(card, true, o, ctx); });
    if (bothBtn) bothBtn.addEventListener('click', function () { var o = readPrivacyCheckboxes(ctx); closeModal(); downloadCardPNG(card, false, o, ctx); });
  }

  /** 링크/텍스트 공유 — 민감정보 포함 여부를 먼저 고르게 합니다. */
  function openShareModal(card, kind, ctx) {
    ctx = ctx || {};
    var isLink = kind === 'link';
    var title = isLink ? 'SHARE LINK' : 'SHARE TEXT';
    var intro = isLink
      ? '공유 링크를 만듭니다. 링크 주소에 카드 내용이 담기며, 암호화가 아닙니다(Base64 인코딩).'
      : '카드 내용을 텍스트로 복사합니다. 붙여넣은 곳에 그대로 남습니다.';
    var label = isLink ? '링크 복사' : '텍스트 복사';
    var html = '<p class="privacy-note">' + esc(intro) + '</p>' +
      privacyOptionsHTML(card, ctx) +
      '<p class="privacy-warn">공유 링크는 암호화가 아닙니다(Base64 인코딩). 링크를 받은 사람이나 그 링크를 다시 전달받은 사람은 내용을 볼 수 있으니 민감한 정보는 주의하세요. 이미 복사된 내용은 회수할 수 없습니다.</p>' +
      '<div class="modal-actions">' +
        '<button class="btn btn-sm btn-solid" type="button" id="shareGo">' + esc(label) + '</button>' +
        '<button class="btn btn-sm btn-line" type="button" data-close>취소</button>' +
      '</div>';
    openModal(title, html);
    var go = $('#shareGo');
    if (go) {
      go.addEventListener('click', function () {
        var o = readPrivacyCheckboxes(ctx);
        closeModal();
        if (isLink) copyAndToast(cardUrl(card, o), '카드 링크를 복사했어요.');
        else copyAndToast(cardText(card, o), '카드 내용을 복사했어요.');
      });
    }
  }

  function openImageModal(dataUrl, filename) {
    var html = '<div class="image-preview"><img src="' + dataUrl + '" alt="TasteCard 명함 이미지"></div>' +
      '<p class="field-help" style="margin-top:14px">이미지를 길게 눌러 <b>‘사진에 저장’</b>을 선택하세요. (데스크톱은 아래 버튼으로 저장)</p>' +
      '<div class="modal-actions"><a class="btn btn-sm btn-solid" href="' + dataUrl + '" download="' + escAttr(filename) + '">이미지 저장</a>' +
      '<button class="btn btn-sm btn-line" type="button" data-close>닫기</button></div>';
    openModal('CARD IMAGE', html);
  }

  /* ------------------------------------------------------------
     Modal
     ------------------------------------------------------------ */
  function openModal(title, html) {
    var modal = $('#modal');
    if (!modal) return;
    var titleEl = $('#modalTitle');
    if (titleEl) titleEl.textContent = title;
    var content = $('#modalContent');
    if (content) content.innerHTML = html;
    modal.hidden = false;
    document.body.classList.add('is-locked');
    var close = modal.querySelector('.modal-close');
    if (close) setTimeout(function () { close.focus(); }, 30);
  }

  function closeModal() {
    var modal = $('#modal');
    if (!modal) return;
    var cancel = state.modalCancel;
    state.modalCancel = null;
    modal.hidden = true;
    document.body.classList.remove('is-locked');
    var content = $('#modalContent');
    if (content) content.innerHTML = '';
    if (typeof cancel === 'function') {
      try { cancel(); } catch (e) { /* ignore */ }
    }
  }

  function openConfirm(title, text, confirmLabel, onConfirm) {
    openModal(title.toUpperCase(), '' +
      '<p style="font-size:14px;line-height:1.75;color:var(--ink-2)">' + esc(text) + '</p>' +
      '<div class="modal-actions">' +
        '<button class="btn btn-sm btn-solid" type="button" id="confirmYes">' + esc(confirmLabel) + '</button>' +
        '<button class="btn btn-sm btn-line" type="button" data-close>취소</button>' +
      '</div>');
    var yes = $('#confirmYes');
    if (yes) {
      yes.addEventListener('click', function () {
        closeModal();
        onConfirm();
      });
    }
  }

  /** 카드 저장 직후 — 삭제 코드를 한 번만 보여 줍니다(복사·보관 안내). */
  function showDeletionCodeModal(g, code, rotated) {
    if (!code) return;
    openModal(rotated ? 'NEW DELETE CODE' : 'DELETE CODE · 삭제 코드', '' +
      '<p class="delete-code-lead">' + (rotated ? '새 삭제 코드를 만들었어요. 이전 코드는 즉시 무효가 됐습니다.' : '모임에 내 카드가 저장됐어요. 이 코드는 <b>지금 한 번만</b> 보여 줍니다.') + '</p>' +
      '<div class="delete-code-value" id="modalDeletionCode">' + esc(code) + '</div>' +
      '<p class="delete-code-note">익명 세션이 바뀌어도(브라우저 데이터 삭제·기기 변경) <b>모임 주소(' + esc((g && g.slug) || '') + ') + 이 코드</b>로 내 카드 사본을 지울 수 있습니다. 카톡 ‘나에게 보내기’나 메모에 저장해 두세요.</p>' +
      '<p class="delete-code-note">코드는 조회·수정·참여 권한이 없고, 서버에는 해시만 저장됩니다.</p>' +
      '<div class="modal-actions">' +
        '<button class="btn btn-sm btn-solid" type="button" id="copyDeletionCode">코드 복사</button>' +
        '<button class="btn btn-sm btn-line" type="button" data-close>저장했어요</button>' +
      '</div>');
    var copyBtn = $('#copyDeletionCode');
    if (copyBtn) copyBtn.addEventListener('click', function () {
      copyAndToast(code, '삭제 코드를 복사했어요. 안전한 곳에 보관해 주세요.');
    });
  }

  /** 모임 주소 + 삭제 코드로 내 명함 지우기 — 익명 세션이 없는 새 창에서도 동작합니다. */
  function openDeleteByCodeModal(prefillSlug, prefillCode) {
    openModal('DELETE MY CARD · 삭제 코드', '' +
      '<form class="modal-form" id="deleteCodeForm" novalidate>' +
        '<div class="field">' +
          '<label class="field-label" for="deleteSlug">모임 주소 <span class="req">*</span></label>' +
          '<input class="input" id="deleteSlug" type="text" autocomplete="off" placeholder="예: ab3k9xm2 또는 초대 링크">' +
          '<p class="field-help">카드를 저장했던 모임의 주소(슬러그)나 초대 링크를 붙여넣어도 됩니다.</p>' +
        '</div>' +
        '<div class="field">' +
          '<label class="field-label" for="deleteCodeInput">삭제 코드 <span class="req">*</span></label>' +
          '<input class="input" id="deleteCodeInput" type="text" autocomplete="off" placeholder="예: 3f9a-1c2b-77de-40aa-8b51-90cc">' +
          '<p class="field-help">카드를 처음 저장할 때 한 번 보여 준 코드입니다. 로그인이나 초대 링크는 필요 없습니다.</p>' +
        '</div>' +
        '<button class="btn btn-solid btn-block" type="submit">내 카드 삭제</button>' +
        '<p class="delete-code-note">이 모임의 내 카드 사본과 연락처·알레르기만 삭제됩니다. 다른 모임의 카드와 내 브라우저의 원본 카드는 그대로입니다.</p>' +
      '</form>');
    var slugInput = $('#deleteSlug');
    var codeInput = $('#deleteCodeInput');
    if (slugInput) slugInput.value = prefillSlug || '';
    if (codeInput) codeInput.value = prefillCode || '';
    setTimeout(function () { (prefillCode ? slugInput : codeInput) && (prefillCode ? slugInput : codeInput).focus(); }, 60);

    var form = $('#deleteCodeForm');
    if (!form) return;
    form.addEventListener('submit', function (e) {
      e.preventDefault();
      var raw = slugInput ? slugInput.value.trim() : '';
      var parsed = parseInviteInput(raw);
      var slug = parsed && parsed.slug ? parsed.slug : raw.toLowerCase();
      var code = codeInput ? codeInput.value.trim() : '';
      if (!slug) { toast('모임 주소를 입력해 주세요.'); if (slugInput) slugInput.focus(); return; }
      if (!code) { toast('삭제 코드를 입력해 주세요.'); if (codeInput) codeInput.focus(); return; }
      openConfirm('내 카드 삭제', '이 모임의 내 카드 사본과 연락처·알레르기를 삭제합니다. 삭제 코드는 즉시 무효가 되고 되돌릴 수 없습니다.', '삭제', function () {
        Store.deleteCardByCode(slug, code).then(function (out) {
          toast('내 카드를 삭제했어요. 삭제 코드도 무효가 됐습니다.');
          try {
            var all = Store.storedDeletionCodes ? Store.storedDeletionCodes() : {};
            Object.keys(all).forEach(function (gid) {
              if (all[gid] && all[gid].code === code) Store.forgetDeletionCode(gid);
            });
          } catch (err) { /* ignore */ }
          if (state.gathering && state.gathering.slug === slug) {
            state.myConsent = null;
            state.editingJoin = false;
            refreshCards(state.gathering, false);
            paintJoinPanel(state.gathering, state.gatheringCards);
          }
          return out;
        }).catch(function (err) {
          var hint = err && err.hint;
          if (hint === 'code_invalid') toast('삭제 코드가 올바르지 않습니다. 코드를 다시 확인해 주세요.');
          else if (hint === 'rate_limited') toast('시도가 너무 많습니다. 1시간 뒤에 다시 시도해 주세요.');
          else if (hint === 'not_found') toast('그 주소의 모임을 찾을 수 없습니다.');
          else toast(err.message || '카드를 삭제하지 못했습니다.');
        });
      });
    });
  }

  function openJoinModal() {
    var html = '' +
      '<form class="modal-form" id="joinCodeForm" novalidate>' +
        '<div class="field">' +
          '<label class="field-label">초대 링크 또는 코드</label>' +
          '<input class="input" id="joinCodeInput" type="text" autocomplete="off" placeholder="예: …/#g/ab3k9xm2?t=7f3a… 또는 ab3k9xm2:7f3a…">' +
          '<p class="field-help">카톡으로 받은 링크를 그대로 붙여넣어도 됩니다. 초대받은 사람만 입장할 수 있습니다.</p>' +
        '</div>' +
        '<button class="btn btn-solid btn-block" type="submit">모임방 들어가기</button>' +
      '</form>';
    openModal('ENTER GATHERING', html);
    setTimeout(function () {
      var input = $('#joinCodeInput');
      if (input) input.focus();
    }, 60);
    var form = $('#joinCodeForm');
    if (form) {
      form.addEventListener('submit', function (e) {
        e.preventDefault();
        var input = $('#joinCodeInput');
        var parsed = parseInviteInput(input ? input.value : '');
        if (!parsed) { toast('초대 코드를 찾지 못했어요. 링크를 다시 확인해 주세요.'); return; }
        closeModal();
        navigate('#g/' + parsed.slug + (parsed.token ? '?t=' + parsed.token : ''));
      });
    }
  }

  function openCardModal(card) {
    var c = normCard(card);
    var mine = isMine(c);
    var actions = mine
      ? '<button class="btn btn-sm btn-solid" type="button" data-act="png">PNG 저장</button>' +
        '<button class="btn btn-sm btn-line" type="button" data-act="flip">앞 / 뒤</button>' +
        '<button class="btn btn-sm btn-line" type="button" data-act="link">카드 링크 복사</button>'
      : '<button class="btn btn-sm btn-line" type="button" data-act="flip">앞 / 뒤</button>';
    var html = '' +
      '<div class="card-stage" id="modalStage" data-side="front"></div>' +
      '<div class="modal-card-name">' + esc(c.nameKo || c.nameEn) + '</div>' +
      '<div class="modal-card-sub">' + esc(c.nameEn || '') + ' · NO. ' + serialFor(c) + ' · ' + esc(CITY) + '</div>' +
      (mine ? '' : '<p class="field-help" style="margin-top:12px">다른 참석자의 카드는 보기만 할 수 있습니다. PNG·링크·텍스트로 내보낼 수 없습니다.</p>') +
      '<div class="modal-actions">' + actions + '</div>';
    openModal(mine ? 'MY CARD' : 'GUEST CARD', html);
    renderCardInto($('#modalStage'), c, 'front');
    var content = $('#modalContent');
    if (!content) return;
    content.querySelectorAll('[data-act]').forEach(function (btn) {
      btn.addEventListener('click', function () {
        var action = btn.getAttribute('data-act');
        if (action === 'png') downloadCardPNG(c, undefined, undefined, { own: true });
        else if (action === 'flip') flipStage($('#modalStage'));
        else if (action === 'link') openShareModal(c, 'link', { own: true });
      });
    });
  }

  /* ------------------------------------------------------------
     Small actions
     ------------------------------------------------------------ */
  function copyAndToast(text, message) {
    copyText(text).then(function (ok) {
      if (ok) { toast(message); return; }
      openModal('COPY', '<p class="field-help">자동 복사가 차단되었습니다. 아래 내용을 직접 선택해 복사해 주세요.</p>' +
        '<pre style="white-space:pre-wrap;word-break:break-all;font-size:12px;background:var(--surface);padding:14px;border:1px solid var(--line);margin-top:12px;user-select:text">' + esc(text) + '</pre>' +
        '<div class="modal-actions"><button class="btn btn-sm btn-line" type="button" data-close>닫기</button></div>');
    });
  }

  function showMissing(title, text) {
    var t = $('#missingTitle');
    var p = $('#missingText');
    if (t) t.textContent = title;
    if (p) p.textContent = text;
    showView('missing');
    global.scrollTo(0, 0);
  }

  function renderSessionNotice() {
    var host = $('#sessionNotice');
    if (!host) return;
    if (state.session.lost) {
      var pending = !state.session.userId;
      host.innerHTML = '<div class="notice-banner is-warn">' +
        '<b>' + (pending ? '익명 세션이 초기화되었습니다.' : '익명 세션이 새로 시작되었습니다.') + '</b> 브라우저 데이터가 지워졌거나 다른 기기에서 접속한 경우입니다. ' +
        '이전에 모임방에 남긴 카드는 수정·삭제할 수 없습니다. 내 카드 화면에서 <b>카드 링크 복사</b>로 백업해 두세요.' +
        '<button class="notice-close" type="button" aria-label="안내 닫기">✕</button>' +
        '</div>';
      host.hidden = false;
      var close = host.querySelector('.notice-close');
      if (close) {
        close.addEventListener('click', function () { host.hidden = true; });
      }
    } else {
      host.hidden = true;
      host.innerHTML = '';
    }
  }

  /* ------------------------------------------------------------
     Boot
     ------------------------------------------------------------ */
  function bindGlobal() {
    var toggle = $('#themeToggle');
    if (toggle) {
      toggle.addEventListener('click', function () {
        setSiteTheme(state.siteTheme === 'obsidian' ? 'paper' : 'obsidian', true);
      });
    }

    var joinBtn = $('#joinByCode');
    if (joinBtn) joinBtn.addEventListener('click', openJoinModal);

    var deleteBtn = $('#deleteByCode');
    if (deleteBtn) deleteBtn.addEventListener('click', function () { openDeleteByCodeModal('', ''); });

    var sampleDots = $('#sampleThemeDots');
    if (sampleDots) {
      sampleDots.addEventListener('click', function (e) {
        var dot = e.target.closest('[data-card-theme]');
        if (!dot || !state.sampleCard) return;
        state.sampleCard.theme = dot.getAttribute('data-card-theme');
        renderHome();
      });
    }

    ['#buildThemeDots', '#meThemeDots'].forEach(function (sel) {
      var host = $(sel);
      if (!host) return;
      host.addEventListener('click', function (e) {
        var dot = e.target.closest('[data-card-theme]');
        if (!dot) return;
        var theme = dot.getAttribute('data-card-theme');
        state.cardTheme = theme;
        persistCardTheme(theme);
        if (state.route.name === 'me' && state.myCard) {
          state.myCard.theme = theme;
          persistMyCard(state.myCard);
          renderMe();
        } else if (state.route.name === 'build') {
          if (state.form) state.buildDraft = state.form.getValues();
          if (state.buildDraft) {
            state.buildDraft.theme = theme;
            saveDraft(state.buildDraft);
          }
          renderBuildPreview();
          syncThemeDots('#buildThemeDots', theme);
        }
      });
    });

    var buildFlip = $('#buildFlip');
    if (buildFlip) buildFlip.addEventListener('click', function () { flipStage($('#buildStage')); });
    var meFlip = $('#meFlip');
    if (meFlip) meFlip.addEventListener('click', function () { flipStage($('#meStage')); });

    var buildSave = $('#buildSave');
    if (buildSave) buildSave.addEventListener('click', function () {
      var card = state.form ? state.form.getValues() : state.buildDraft;
      if (!card || !card.nameKo) {
        toast('이름을 먼저 입력해 주세요.');
        if (state.form) state.form.focusName();
        return;
      }
      card.theme = state.cardTheme;
      downloadCardPNG(card);
    });

    var meSave = $('#meSavePng');
    if (meSave) meSave.addEventListener('click', function () { if (state.myCard) downloadCardPNG(state.myCard); });
    var meCopyLink = $('#meCopyLink');
    if (meCopyLink) meCopyLink.addEventListener('click', function () {
      if (!state.myCard) return;
      openShareModal(state.myCard, 'link');
    });
    var meCopyText = $('#meCopyText');
    if (meCopyText) meCopyText.addEventListener('click', function () {
      if (!state.myCard) return;
      openShareModal(state.myCard, 'text');
    });
    var meNew = $('#meNewCard');
    if (meNew) meNew.addEventListener('click', function () {
      state.myCard = null;
      state.freshBuild = true;
      state.cardTheme = 'ivory';
      syncHeaderCardLink();
      navigate('#/new');
    });
    var meClearLocal = $('#meClearLocal');
    if (meClearLocal) {
      meClearLocal.addEventListener('click', function () {
        openConfirm('브라우저에 저장된 정보 삭제', '이 브라우저에 남은 내 카드와 자동 저장 초안을 지웁니다. 모임방에 이미 저장된 카드와 익명 세션은 그대로 남습니다.', '삭제', function () {
          clearDraft();
          if (Store.clearLocalCardData) Store.clearLocalCardData();
          state.myCard = null;
          syncHeaderCardLink();
          toast('이 브라우저에 저장된 카드·초안을 지웠어요.');
          navigate('#/');
        });
      });
    }

    var privacyLink = $('#privacyLink');
    if (privacyLink) privacyLink.addEventListener('click', openPrivacyNotice);
    var hostPrivacy = $('#hostPrivacy');
    if (hostPrivacy) hostPrivacy.addEventListener('click', openPrivacyNotice);

    var hostForm = $('#hostForm');
    if (hostForm) hostForm.addEventListener('submit', submitHost);

    var modal = $('#modal');
    if (modal) {
      modal.addEventListener('click', function (e) {
        var target = e.target;
        if (!target || !target.closest) return;
        if (target.closest('[data-close]')) { closeModal(); return; }
        if (target === modal) closeModal();
      });
    }
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape') {
        var m = $('#modal');
        if (m && !m.hidden) closeModal();
      }
    });

    global.addEventListener('hashchange', route);

    var modeNote = $('#modeNote');
    if (modeNote) {
      modeNote.textContent = Store.isDemo
        ? 'LOCAL DEMO MODE · 데이터는 이 브라우저에만 저장됩니다'
        : 'SUPABASE LIVE MODE · 익명 세션 + 실시간 동기화';
    }
  }

  /**
   * 초대 토큰을 주소창·히스토리에서 지웁니다.
   * 같은 탭에서 새로고침해도 입장할 수 있도록 sessionStorage 에만 보관합니다.
   */
  function captureInviteToken() {
    var hash = global.location.hash || '';
    var m = hash.match(/^#\/?g[=/]([A-Za-z0-9_-]{2,40})(?:\?t=([A-Za-z0-9_-]{6,80}))?/);
    if (m && m[1]) {
      if (m[2] && Store.rememberInvite) Store.rememberInvite(m[1].toLowerCase(), m[2]);
      try {
        if (global.history && global.history.replaceState) {
          global.history.replaceState(null, '', baseUrl() + '/#g/' + m[1]);
        }
      } catch (e) { /* ignore */ }
    }
  }

  function normalizeQueryRoute() {
    var q = null;
    try { q = new URLSearchParams(global.location.search || ''); } catch (e) { return; }
    if (!q) return;
    var slug = q.get('g');
    if (!slug || !/^[A-Za-z0-9_-]{3,40}$/.test(slug)) return;
    var token = q.get('t') || '';
    if (token && Store.rememberInvite) Store.rememberInvite(slug.toLowerCase(), token);
    var hash = '#g/' + slug;
    try {
      if (global.history && global.history.replaceState) {
        global.history.replaceState(null, '', baseUrl() + '/' + hash);
      } else {
        global.location.hash = hash;
      }
    } catch (e) {
      global.location.hash = hash;
    }
  }

  function boot() {
    setSiteTheme(readTheme(), false);
    state.cardTheme = readCardTheme();
    state.myCard = loadMyCard();
    bindGlobal();
    syncHeaderCardLink();
    captureInviteToken();
    normalizeQueryRoute();

    Store.init().then(function (res) {
      state.session = { userId: res.userId || null, lost: !!res.lost };
      renderSessionNotice();
      if (!res.ok) toast(res.error || '데이터베이스에 연결하지 못했습니다.');
      route();
    }).catch(function (err) {
      state.session = Store.session ? Store.session() : state.session;
      renderSessionNotice();
      if (global.console) console.warn(err);
      route();
    });

    global.addEventListener('storage', function (e) {
      if (!e || e.key !== LS.myCard) return;
      state.myCard = loadMyCard();
      syncHeaderCardLink();
      if (state.route.name === 'me') renderMe();
    });
  }

  /* Expose pure helpers for tests / console */
  /* ------------------------------------------------------------
     v3 호스트 브리지 (Stage 4A.1) — 짚희 3메뉴 UI 가 받는 `host` 객체
     · host.toast / host.confirm({title,text}) → Promise<boolean>
     · host.openGathering(slug, {token}) → 기존 v2.4 모임방(#g/{slug}) 열기
     · host.openGatheringCreate({title, defaultRegion}) → 기존 v2.4 모임 만들기(#/host)
     · host.createGathering({title, adultConfirmed:true, defaultRegion}) → 모임 생성 후 모임방 열기
     · host.joinGathering(초대 링크·코드·{slug, token}) / host.openJoinGathering() → 참여
     · host.navigate(mode, params) — '#' 로 시작하면 앱 경로, 아니면 v3 내부 화면 전환(이벤트/등록 함수)
     · host.on(name, cb) — 'gathering-opened' · 'gathering-created' · 'gathering-joined' · 'route' · 'navigate'
     · host.flags — v3 기능 플래그(V3.enabled 등). 모임 내 차단 정책은 Stage 4A.2 확정:
       'hide_cards' — 차단해도 멤버십·카드 소유·모임 인원수(memberCount)는 유지하고,
       차단 당사자(양방향)끼리만 모임 카드·연락처·알레르기를 서버에서 비노출(차단 사실 미노출).
     ------------------------------------------------------------ */
  var v3Navigator = null;
  function hostError(code, message) {
    var e = new Error(message || code);
    e.name = 'TasteCardHostError';
    e.code = code;
    return e;
  }

  function hostConfirm(opts) {
    var o = opts || {};
    var title = o.title || '확인';
    var text = o.text || '';
    var yesLabel = o.confirmLabel || o.confirm || '확인';
    var noLabel = o.cancelLabel || '취소';
    return new Promise(function (resolve) {
      var done = false;
      function finish(value) {
        if (done) return;
        done = true;
        state.modalCancel = null;
        closeModal();
        resolve(value);
      }
      state.modalCancel = function () { if (!done) { done = true; resolve(false); } };
      openModal(String(title).toUpperCase(), '' +
        '<p style="font-size:14px;line-height:1.75;color:var(--ink-2)">' + esc(text) + '</p>' +
        '<div class="modal-actions">' +
          '<button class="btn btn-sm btn-solid" type="button" id="hostConfirmYes">' + esc(yesLabel) + '</button>' +
          '<button class="btn btn-sm btn-line" type="button" id="hostConfirmNo">' + esc(noLabel) + '</button>' +
        '</div>');
      var yes = $('#hostConfirmYes');
      var no = $('#hostConfirmNo');
      if (yes) yes.addEventListener('click', function () { finish(true); });
      if (no) no.addEventListener('click', function () { finish(false); });
    });
  }

  function hostFlags() {
    var v3 = CONFIG.V3 || {};
    return {
      v3Enabled: v3.enabled === true,
      schemaExpect: v3.schemaExpect || null,
      searchPolicy: (v3.search && v3.search.policy) || null,
      // Stage 4A.2 확정 모임 내 차단 정책: 차단해도 참여 자격·실제 인원수는 유지,
      // 차단 당사자(양방향) 간에는 모임 카드·민감정보를 서버가 비노출한다(RLS).
      // 값은 서버 tastecard_v3_block_user 응답의 gatheringPolicy 와 같다.
      gatheringBlockPolicy: 'hide_cards',
      // v3.0 기능 플래그(결정 전까지 전부 닫힘)
      auth: (v3.auth && v3.auth.methods) || null,
      notify: v3.notify || null
    };
  }

  var hostBridge = {
    version: '4A.2',
    get flags() { return hostFlags(); },

    /** 현재 앱 세션(익명/정식) — v3 UI 의 viewer 로 그대로 씁니다. */
    session: function () {
      var s = (Store && typeof Store.session === 'function' ? Store.session() : null) || state.session || {};
      return {
        userId: s.userId || null,
        isPermanent: s.isPermanent === true,
        handle: (state.myCard && state.myCard.handle) || null
      };
    },

    currentRoute: function () {
      var r = state.route || {};
      return { name: r.name || null, slug: r.slug || null, token: r.token || null };
    },

    toast: function (message, tone) {
      var text = String(message == null ? '' : message);
      if (tone === 'error' && global.console) console.warn('[TasteCard host]', text);
      toast(text);
    },

    confirm: hostConfirm,

    /** 기존 v2.4 모임방 열기 — #g/{slug}(+ 기존 초대 토큰이 있으면 함께). */
    openGathering: function (slug, opts) {
      var s = str(slug).toLowerCase();
      if (!/^[a-z0-9_-]{2,40}$/.test(s)) {
        return Promise.reject(hostError('invalid_input', '모임 주소를 확인해 주세요.'));
      }
      var o = opts || {};
      var token = o.token || (Store && Store.rememberedInvite ? Store.rememberedInvite(s) : '');
      if (token && Store && Store.rememberInvite) Store.rememberInvite(s, token);
      if (token) navigate('#g/' + s + '?t=' + encodeURIComponent(token));
      else navigate('#g/' + s);
      return Promise.resolve({ ok: true, slug: s });
    },

    /** 기존 v2.4 모임 만들기 화면(#/host) — 방장 카드 공유·성인 확인은 기존 폼이 그대로 받습니다. */
    openGatheringCreate: function (opts) {
      var o = opts || {};
      state.hostPrefill = {
        title: str(o.title).slice(0, 60),
        region: str(o.defaultRegion || '').slice(0, 40)
      };
      hostEmit('gathering-create-requested', {});
      navigate('#/host');
      return Promise.resolve({ ok: true, route: '#/host' });
    },

    /** 모임 생성 콜백 — 이름·성인 확인을 받아 바로 만들고 모임방으로 이동합니다. (v2.4 Store.createGathering 그대로) */
    createGathering: function (input) {
      var i = input || {};
      var title = str(i.title).slice(0, 60);
      if (!title) return Promise.reject(hostError('invalid_input', '모임 이름을 입력해 주세요.'));
      if (i.adultConfirmed !== true) return Promise.reject(hostError('adult_required', '만 19세 이상 자기확인이 필요합니다.'));
      if (!Store || typeof Store.createGathering !== 'function') {
        return Promise.reject(hostError('server_error', '모임을 만들 수 없습니다.'));
      }
      return Store.createGathering({
        title: title,
        defaultRegion: str(i.defaultRegion || '').slice(0, 40),
        maxMembers: i.maxMembers,
        adultConfirmed: true
      }).then(function (g) {
        if (g && g.invite_token && Store.rememberInvite) Store.rememberInvite(g.slug, g.invite_token);
        state.inviteToken = (g && g.invite_token) || '';
        hostEmit('gathering-created', { id: g.id, slug: g.slug, via: 'host.createGathering' });
        navigate('#g/' + g.slug);
        return { ok: true, id: g.id, slug: g.slug, title: g.title, inviteToken: g.invite_token || null };
      });
    },

    /** 기존 v2.4 초대 코드 입력 모달 열기. */
    openJoinGathering: function () {
      openJoinModal();
      return Promise.resolve({ ok: true, mode: 'modal' });
    },

    /** 모임 참여 콜백 — 초대 링크·코드 문자열 또는 {slug, token} 을 받아 모임방으로 이동합니다. */
    joinGathering: function (input) {
      var parsed = null;
      if (input && typeof input === 'object') {
        var slug = str(input.slug).toLowerCase();
        if (!/^[a-z0-9_-]{2,40}$/.test(slug)) {
          return Promise.reject(hostError('invalid_input', '모임 주소를 확인해 주세요.'));
        }
        parsed = { slug: slug, token: str(input.token || '') };
      } else {
        parsed = parseInviteInput(input == null ? '' : String(input));
      }
      if (!parsed || !parsed.slug) {
        return Promise.reject(hostError('invalid_input', '초대 링크나 모임 주소를 확인해 주세요.'));
      }
      if (parsed.token && Store && Store.rememberInvite) Store.rememberInvite(parsed.slug.toLowerCase(), parsed.token);
      hostEmit('gathering-joining', { slug: parsed.slug, hasToken: !!parsed.token });
      navigate('#g/' + parsed.slug + (parsed.token ? '?t=' + encodeURIComponent(parsed.token) : ''));
      return Promise.resolve({ ok: true, slug: parsed.slug, token: parsed.token || null });
    },

    /** '#' 경로는 앱 라우트, 그 밖의 mode 는 v3 UI 내부 화면 전환(등록된 navigator 또는 'navigate' 이벤트). */
    navigate: function (mode, params) {
      var m = String(mode == null ? '' : mode);
      var p = params || null;
      if (m.charAt(0) === '#') {
        navigate(m);
        return Promise.resolve({ ok: true, route: m });
      }
      if (m === 'gathering' && p && p.slug) return hostBridge.openGathering(p.slug, p);
      if (m === 'host' || m === 'create-gathering') return hostBridge.openGatheringCreate(p);
      var detail = { mode: m, params: p };
      if (typeof v3Navigator === 'function') {
        try { v3Navigator(detail); } catch (e) { if (global.console) console.warn('[TasteCard host] navigate', e); }
      }
      hostEmit('navigate', detail);
      return Promise.resolve({ ok: true, mode: m });
    },

    /** v3 셸(3메뉴 UI)이 내부 화면 전환 함수를 등록하면 host.navigate 가 그 함수를 부릅니다. */
    setNavigator: function (fn) {
      v3Navigator = typeof fn === 'function' ? fn : null;
      return function () { if (v3Navigator === fn) v3Navigator = null; };
    },

    on: hostOn,
    off: hostOff
  };
  global.TasteCardHost = hostBridge;

    global.TasteCardCore = {
    host: hostBridge,
    hostEvents: { on: hostOn, off: hostOff },
    // 테스트/콘솔용 읽기 전용 스냅샷 (내 브라우저 메모리에 있는 현재 상태)
    _state: function () { return state; },
    normCard: normCard,
    stripSensitive: stripSensitive,
    isNonAlcohol: isNonAlcohol,
    consentVersion: CONSENT_VERSION,
    encodeCard: encodeCard,
    decodeCard: decodeCard,
    serialFor: serialFor,
    computeStats: computeStats,
    allergyIncluded: allergyIncluded,
    cardUrl: cardUrl,
    gatheringUrl: gatheringUrl,
    extractSlug: extractSlug,
    parseInviteInput: parseInviteInput,
    summaryText: summaryText,
    allergyNoticeText: allergyNoticeText,
    privacyNoticeText: privacyNoticeText,
    insightText: insightText,
    cardText: cardText,
    drinkLine: drinkLine,
    allergyLine: allergyLine,
    _drawCard: drawCard,
    _makeCardImage: makeCardImage,
    _wrapLines: wrapLines,
    _palette: palette,
    _cardMarkup: cardMarkup,
    _frontGeometry: frontGeometry,
    _backGeometry: backGeometry
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})(typeof window !== 'undefined' ? window : globalThis);
