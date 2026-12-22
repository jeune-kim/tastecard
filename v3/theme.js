/* ============================================================
   TasteCard v3 — Stage 4B.3 화면 테마 · 명함 컬러 (theme.js)
   ------------------------------------------------------------
   · 앱 테마 8종 (Deep Teal 기본) — 사용자 "자기 화면"에만 적용. 상대에게 전달하지 않음.
   · 개인 명함 컬러 9종 + 자유 HEX(#RRGGBB) — 글자색은 상대휘도 임계값(0.179)으로 자동 결정.
   · 모임 명함 컬러 — 참석자 각자의 모임 명함 기록(모임×사용자)마다 별도 저장(개인·다른 모임과 독립).
   · 저장 키를 appTheme / cardColor / roomCardColor 로 나눠 보관합니다(캐시는 데모/목업 전용 — 실제 서버 DTO 가 우선).
   · 기존 카드 테마(theme:'ivory'|'obsidian')와 하위 호환: 없거나 레거시면 Ivory 로.
   · 의미 색상(알레르기 #8C2B1D, 경고 #B64A35)은 테마·명함 컬러와 무관하게 고정입니다.
   ============================================================ */
(function (global, factory) {
  var api = factory(global);
  if (typeof module === 'object' && module.exports) module.exports = api;
  else {
    global.TasteCardV3 = global.TasteCardV3 || {};
    global.TasteCardV3.Theme = api;
  }
})(typeof window !== 'undefined' ? window : globalThis, function (global) {
  'use strict';

  var DEFAULT_APP_THEME = 'Deep Teal';
  var DEFAULT_CARD_COLOR = 'Ivory';
  var DEFAULT_BG = '#F7F3EB';
  var DEFAULT_ACCENT = '#23696B';
  var ALLERGY_BG = '#8C2B1D';
  var ALLERGY_INK = '#FFFFFF';
  var WARN_BORDER = '#B64A35';

  /* 앱 테마 8종 — [이름, bg, accent] + 토큰(종이/먹/보조/선/강조 위 글자). */
  var APP_THEMES = [
    { name: 'Deep Teal',      bg: '#F7F3EB', accent: '#23696B', paper: '#FFFDF8', ink: '#29251F', sub: '#625B50', line: '#DED8CB', on: '#FFFFFF' },
    { name: 'Meadow Ivory',   bg: '#F3F3E8', accent: '#59683F', paper: '#FFFDF8', ink: '#29251F', sub: '#625B50', line: '#DED8CB', on: '#FFFFFF' },
    { name: 'Sand Ivory',     bg: '#F4ECDF', accent: '#806344', paper: '#FFFDF8', ink: '#29251F', sub: '#625B50', line: '#DED8CB', on: '#FFFFFF' },
    { name: 'Classic Ivory',  bg: '#F7F3EB', accent: '#29251F', paper: '#FFFDF8', ink: '#29251F', sub: '#625B50', line: '#DED8CB', on: '#FFFFFF' },
    { name: 'Aqua Ivory',     bg: '#EFF8F6', accent: '#286C70', paper: '#FFFDF8', ink: '#29251F', sub: '#625B50', line: '#DED8CB', on: '#FFFFFF' },
    { name: 'Luminous Ivory', bg: '#F5F3ED', accent: '#343EAA', paper: '#FFFDF8', ink: '#29251F', sub: '#625B50', line: '#DED8CB', on: '#FFFFFF' },
    { name: 'Clay Ivory',     bg: '#F8EFE8', accent: '#92563D', paper: '#FFFDF8', ink: '#29251F', sub: '#625B50', line: '#DED8CB', on: '#FFFFFF' },
    { name: 'Obsidian',       bg: '#222321', accent: '#C4B69C', paper: '#343531', ink: '#F5EFE4', sub: '#C4B69C', line: '#66665D', on: '#000000' }
  ];

  /* 개인·모임 명함 컬러 9종 — [이름, bg, ink, line]. */
  var CARD_COLORS = [
    { name: 'Ivory',        bg: '#FFFDF8', ink: '#211D16', line: '#D6C8B2' },
    { name: 'Obsidian',     bg: '#171512', ink: '#F2ECDF', line: '#8C7852' },
    { name: 'Burgundy',     bg: '#4A1622', ink: '#F7E9E4', line: '#B6808A' },
    { name: 'Sage',         bg: '#E6EADD', ink: '#26312A', line: '#A9B8A5' },
    { name: 'Navy',         bg: '#16233D', ink: '#EEF1F8', line: '#7787A3' },
    { name: 'Rose',         bg: '#F7E7E4', ink: '#452A30', line: '#C7A0A5' },
    { name: 'Sand',         bg: '#EADFC8', ink: '#3D3322', line: '#B5A17E' },
    { name: 'Lavender',     bg: '#E9E5F4', ink: '#342D4D', line: '#B2A8CC' },
    { name: 'Forest Green', bg: '#264B3E', ink: '#FFFFFF', line: '#9EAFA5' }
  ];

  var HEX_RE = /^#[0-9A-Fa-f]{6}$/;

  function isValidHex(v) {
    return typeof v === 'string' && HEX_RE.test(v);
  }

  function normalizeHex(v) {
    return String(v || '').trim().toUpperCase();
  }

  function hexToRgb(hex) {
    var h = String(hex || '').replace('#', '');
    if (h.length !== 6) return [0, 0, 0];
    return [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16)];
  }

  function relativeLuminance(hex) {
    var rgb = hexToRgb(hex);
    var v = rgb.map(function (c) {
      var x = c / 255;
      return x <= 0.04045 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4);
    });
    return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2];
  }

  function contrastRatio(a, b) {
    var la = relativeLuminance(a), lb = relativeLuminance(b);
    var hi = Math.max(la, lb), lo = Math.min(la, lb);
    return (hi + 0.05) / (lo + 0.05);
  }

  /* 상대휘도 임계값 0.179 — L > 0.179 이면 검정, 아니면 흰색. 어떤 색이든 최소 약 4.58:1. */
  function inkFor(bg) {
    return relativeLuminance(bg) > 0.179 ? '#000000' : '#FFFFFF';
  }

  /* 자유 색상의 구분선 — 글자색 + 55 alpha (프로토타입 규칙). */
  function lineFor(bg) {
    return inkFor(bg) + '55';
  }

  function keyName(name) {
    return String(name == null ? '' : name).trim().toLowerCase().replace(/[\s_-]+/g, '');
  }

  function findAppTheme(name) {
    var k = keyName(name);
    for (var i = 0; i < APP_THEMES.length; i++) if (keyName(APP_THEMES[i].name) === k) return APP_THEMES[i];
    return null;
  }

  function findCardPreset(value) {
    var k = keyName(value);
    for (var i = 0; i < CARD_COLORS.length; i++) if (keyName(CARD_COLORS[i].name) === k) return CARD_COLORS[i];
    return null;
  }

  /** 앱 테마 이름을 토큰으로. 없거나 알 수 없는 값이면 Deep Teal 로 안전하게 되돌립니다. */
  function resolveAppTheme(name) {
    var t = findAppTheme(name);
    return t ? cloneTheme(t) : cloneTheme(findAppTheme(DEFAULT_APP_THEME));
  }

  function cloneTheme(t) {
    return { name: t.name, bg: t.bg, accent: t.accent, paper: t.paper, ink: t.ink, sub: t.sub, line: t.line, on: t.on };
  }

  /**
   * 명함 컬러 값(프리셋 이름 또는 #RRGGBB)을 실제 색으로.
   * · 값이 유효한 HEX → Custom (대문자 #RRGGBB, 글자색 자동 대비, 선 = 글자색+55)
   * · 프리셋 이름 → 그 프리셋
   * · 값이 없거나 레거시 카드 테마('obsidian' 등) → 레거시 매핑, 그 밖에는 기본 Ivory.
   */
  function resolveCardColor(value, legacyTheme) {
    if (typeof value === 'string' && isValidHex(value.trim())) {
      var hex = normalizeHex(value);
      var ink = inkFor(hex);
      return { name: 'Custom', custom: true, value: hex, bg: hex, ink: ink, line: ink + '55' };
    }
    var preset = value != null && value !== '' ? findCardPreset(value) : null;
    if (preset) return { name: preset.name, custom: false, value: preset.name, bg: preset.bg, ink: preset.ink, line: preset.line };
    if (legacyTheme != null && legacyTheme !== '') {
      var legacy = keyName(legacyTheme) === 'obsidian' ? 'Obsidian' : 'Ivory';
      var lp = findCardPreset(legacy);
      return { name: lp.name, custom: false, value: lp.name, bg: lp.bg, ink: lp.ink, line: lp.line };
    }
    var d = findCardPreset(DEFAULT_CARD_COLOR);
    return { name: d.name, custom: false, value: d.name, bg: d.bg, ink: d.ink, line: d.line };
  }

  /** 저장·전송에 쓰는 정규 값으로. 유효하지 않으면 null. */
  function normalizeCardColor(value) {
    if (typeof value === 'string' && isValidHex(value.trim())) return normalizeHex(value);
    var p = findCardPreset(value);
    return p ? p.name : null;
  }

  function isValidCardColor(value) {
    return normalizeCardColor(value) !== null;
  }

  /* ---------- 저장 (localStorage — 키 세 가지를 분리) ---------- */
  var KEYS = {
    appTheme: 'tastecard.v3.appTheme.v1',
    cardColor: 'tastecard.v3.cardColor.v1',
    roomCardColor: 'tastecard.v3.roomCardColor.v1'
  };
  var memStore = {};

  function readMap(key) {
    try {
      if (global.localStorage) {
        var raw = global.localStorage.getItem(key);
        if (raw) {
          var o = JSON.parse(raw);
          if (o && typeof o === 'object' && !Array.isArray(o)) return o;
        }
      }
    } catch (e) { /* 저장소를 쓸 수 없으면 메모리로 */ }
    return memStore[key] ? Object.assign({}, memStore[key]) : {};
  }

  function writeMap(key, map) {
    memStore[key] = Object.assign({}, map);
    try {
      if (global.localStorage) global.localStorage.setItem(key, JSON.stringify(map));
    } catch (e) { /* ignore quota/private mode */ }
  }

  function getAppTheme(userId) {
    var m = readMap(KEYS.appTheme), t = findAppTheme(m[userId || 'default']);
    return t ? t.name : DEFAULT_APP_THEME;
  }
  function setAppTheme(userId, name) {
    var t = findAppTheme(name) || findAppTheme(DEFAULT_APP_THEME);
    var m = readMap(KEYS.appTheme);
    m[userId || 'default'] = t.name;
    writeMap(KEYS.appTheme, m);
    return t.name;
  }
  function getCachedCardColor(userId) {
    var v = readMap(KEYS.cardColor)[userId || 'default'];
    return v == null ? null : normalizeCardColor(v);
  }
  function setCachedCardColor(userId, value) {
    var norm = normalizeCardColor(value);
    if (!norm) return null;
    var m = readMap(KEYS.cardColor);
    m[userId || 'default'] = norm;
    writeMap(KEYS.cardColor, m);
    return norm;
  }
  /* 모임 명함 컬러 캐시 — 모임×사용자 단위(같은 브라우저에서 사용자를 바꿔도 섞이지 않게). */
  function roomCacheKey(userId, gatheringId) {
    return (userId || 'default') + '::' + gatheringId;
  }
  function getCachedRoomCardColor(userId, gatheringId) {
    var v = readMap(KEYS.roomCardColor)[roomCacheKey(userId, gatheringId)];
    return v == null ? null : normalizeCardColor(v);
  }
  function setCachedRoomCardColor(userId, gatheringId, value) {
    var norm = normalizeCardColor(value);
    if (!norm) return null;
    var m = readMap(KEYS.roomCardColor);
    m[roomCacheKey(userId, gatheringId)] = norm;
    writeMap(KEYS.roomCardColor, m);
    return norm;
  }

  /** 앱 테마를 문서(또는 지정 엘리먼트)의 CSS 변수로 적용합니다. */
  function applyAppTheme(name, el) {
    var t = resolveAppTheme(name);
    var target = el || (global.document && global.document.documentElement);
    if (target && target.style) {
      target.style.setProperty('--bg', t.bg);
      target.style.setProperty('--paper', t.paper);
      target.style.setProperty('--ink', t.ink);
      target.style.setProperty('--sub', t.sub);
      target.style.setProperty('--line', t.line);
      target.style.setProperty('--accent', t.accent);
      target.style.setProperty('--on', t.on);
      target.style.setProperty('--focus', t.accent);
      if (target.dataset) target.dataset.appTheme = t.name;
    }
    return t;
  }

  return {
    DEFAULT_APP_THEME: DEFAULT_APP_THEME,
    DEFAULT_CARD_COLOR: DEFAULT_CARD_COLOR,
    DEFAULT_BG: DEFAULT_BG,
    DEFAULT_ACCENT: DEFAULT_ACCENT,
    ALLERGY_BG: ALLERGY_BG,
    ALLERGY_INK: ALLERGY_INK,
    WARN_BORDER: WARN_BORDER,
    KEYS: KEYS,
    APP_THEMES: APP_THEMES,
    CARD_COLORS: CARD_COLORS,
    isValidHex: isValidHex,
    normalizeHex: normalizeHex,
    hexToRgb: hexToRgb,
    relativeLuminance: relativeLuminance,
    contrastRatio: contrastRatio,
    inkFor: inkFor,
    lineFor: lineFor,
    resolveAppTheme: resolveAppTheme,
    resolveCardColor: resolveCardColor,
    normalizeCardColor: normalizeCardColor,
    isValidCardColor: isValidCardColor,
    getAppTheme: getAppTheme,
    setAppTheme: setAppTheme,
    getCachedCardColor: getCachedCardColor,
    setCachedCardColor: setCachedCardColor,
    getCachedRoomCardColor: getCachedRoomCardColor,
    setCachedRoomCardColor: setCachedRoomCardColor,
    applyAppTheme: applyAppTheme
  };
});
