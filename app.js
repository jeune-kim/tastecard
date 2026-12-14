/* ============================================================
   TasteCard — app
   Vanilla JS · no build step · no framework
   ============================================================ */
(function (global) {
  'use strict';

  var Store = global.TasteCardStore;
  var CONFIG = Object.assign({
    SUPABASE_URL: '', SUPABASE_ANON_KEY: '', PUBLIC_BASE_URL: '',
    CITY: 'SEOUL', SAMPLE_CARD: null
  }, global.TASTECARD_CONFIG || {});

  var CITY = CONFIG.CITY || 'SEOL';
  var CARD_W = 1080;
  var CARD_H = 760;

  var MAX = { likes: 8, avoids: 8, notes: 5, into: 5, regions: 3 };

  var PRESETS = {
    likes: ['담백한 한식', '이탈리안', '프렌치', '사시미·일식', '해산물', '스테이크', '파스타·리조또',
      '브런치', '태국 음식', '베트남 음식', '중식', '멕시칸', '오마카세',
      '와인 페어링', '내추럴 와인', '커피·디저트', '채식', '매운 음식', '곱창', '술안주'],
    avoids: ['고수', '유제품', '글루텐', '생굴',
      '내장', '과하게 매운 음식', '기름진 튀김', '과하게 단 음식', '양고기', '파', '오이', '돼지고기'],
    notes: ['소식 선호', '조용한 자리 선호', '늦게까지 괜찮아요', '2차도 좋아요',
      '디저트는 필수', '술은 약해요', '논알콜 환영', '대화 위주로'],
    into: ['여행', '전시·미술', '독서', '골프', '와인 공부', '마작', '가죽공예',
      '재즈바', '러닝', '필라테스', '요가', '사진', '영화·드라마', '테니스', '등산', '베이킹'],
    regions: ['강남·서초', '한남·이태원', '청담·압구정', '성수·서울숲', '광화문·여의도',
      '홍대·합정', '종로·을지로', '판교·분당', '기흥·수지', '잠실·송파']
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
    shareCard: null
  };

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

  function normCard(raw) {
    raw = raw || {};
    var theme = raw.theme || raw.t;
    if (theme === 'o') theme = 'obsidian';
    if (theme === 'i') theme = 'ivory';
    return {
      id: raw.id || '',
      nameKo: str(raw.nameKo || raw.name_ko || raw.ko),
      nameEn: str(raw.nameEn || raw.name_en || raw.en),
      likes: arr(raw.likes || raw.l),
      avoids: arr(raw.avoids || raw.x),
      notes: arr(raw.notes || raw.n),
      into: arr(raw.into || raw.i),
      regions: arr(raw.regions || raw.r),
      role: str(raw.role || raw.o),
      contact: str(raw.contact || raw.c),
      theme: theme === 'obsidian' ? 'obsidian' : 'ivory'
    };
  }

  function emptyCard() {
    return { nameKo: '', nameEn: '', likes: [], avoids: [], notes: [], into: [], regions: [], role: '', contact: '', theme: state.cardTheme };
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

  function encodeCard(card) {
    var c = normCard(card);
    var payload = {
      v: 1, ko: c.nameKo, en: c.nameEn,
      l: c.likes, x: c.avoids, n: c.notes, i: c.into, r: c.regions,
      o: c.role, c: c.contact, t: c.theme === 'obsidian' ? 'o' : 'i'
    };
    Object.keys(payload).forEach(function (k) {
      var v = payload[k];
      if (v === '' || (Array.isArray(v) && !v.length)) delete payload[k];
    });
    return b64urlEncode(JSON.stringify(payload));
  }

  function decodeCard(payload) {
    try {
      var raw = JSON.parse(b64urlDecode(payload));
      if (!raw || typeof raw !== 'object') return null;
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

  function cardUrl(card) {
    return baseUrl() + '/#card=' + encodeCard(card);
  }

  function gatheringUrl(slug) {
    return baseUrl() + '/#g/' + slug;
  }

  function safeName(name) {
    return String(name || 'TasteCard').replace(/[\\/:*?"<>|\s]+/g, '_').slice(0, 40);
  }

  function fmtDate(iso) {
    if (!iso) return '';
    var d = new Date(iso);
    if (isNaN(d.getTime())) return '';
    var p = function (n) { return n < 10 ? '0' + n : String(n); };
    return d.getFullYear() + '. ' + (d.getMonth() + 1) + '. ' + d.getDate() + '.';
  }

  function toast(message) {
    var el = $('#toast');
    if (!el) return;
    el.textContent = message;
    el.classList.add('is-on');
    clearTimeout(state.toastTimer);
    state.toastTimer = setTimeout(function () { el.classList.remove('is-on'); }, 2600);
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

  function specBlock(label, list, kind) {
    return '<div class="spec"><div class="spec-label">' + label + '</div>' + specValue(list, kind) + '</div>';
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
            specBlock('Likes · 좋아하는 음식', c.likes, 'like') +
            specBlock('Avoid · 못 먹는 음식', c.avoids, 'avoid') +
            specBlock('Dining Note · 식사 메모', c.notes, 'plain') +
            specBlock('Lately, I\'m into…', c.into, 'plain') +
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
    if (el) {
      el.classList.toggle('is-flipped', side === 'back');
      el.style.transform = ''; // let CSS drive the flip
    }
  }

  function hasBack(card) {
    var c = normCard(card);
    return !!(c.role || c.contact);
  }

  /* ------------------------------------------------------------
     Chips
     ------------------------------------------------------------ */
  function mountChips(host, opts) {
    if (!host) return { value: (opts.selected || []).slice(), set: function () {} };
    var selected = (opts.selected || []).filter(Boolean).slice();
    var max = opts.max || 99;
    var addOpen = false;

    function emit() {
      if (opts.onChange) opts.onChange(selected.slice());
    }

    function render() {
      var html = '';
      opts.options.forEach(function (opt) {
        var on = selected.indexOf(opt) >= 0;
        html += '<button type="button" class="chip' + (on ? ' is-on' : '') + '" data-value="' + escAttr(opt) + '" aria-pressed="' + on + '">' + esc(opt) + '</button>';
      });
      selected.forEach(function (v) {
        if (opts.options.indexOf(v) < 0) {
          html += '<button type="button" class="chip is-on" data-value="' + escAttr(v) + '" aria-pressed="true">' + esc(v) + '</button>';
        }
      });
      if (addOpen) {
        html += '<input class="chip-input" type="text" maxlength="20" data-chip-input placeholder="직접 입력 후 Enter" aria-label="직접 입력">';
      } else {
        html += '<button type="button" class="chip chip-add" data-add>+ 직접 입력</button>';
      }
      host.innerHTML = html;
      if (addOpen) {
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
        if (e.key === 'Enter') {
          e.preventDefault();
          commit();
        } else if (e.key === 'Escape') {
          done = true;
          addOpen = false;
          render();
        }
      });
      inp.addEventListener('blur', function () { commit(); });
    }

    host.addEventListener('click', function (e) {
      var target = e.target;
      if (!target || !target.closest) return;
      var addBtn = target.closest('[data-add]');
      if (addBtn) { addOpen = true; render(); return; }
      var chip = target.closest('.chip[data-value]');
      if (!chip) return;
      var value = chip.getAttribute('data-value');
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
      set: function (list) { selected = (list || []).slice(); render(); },
      count: function () { return selected.length; }
    };
  }

  /* ------------------------------------------------------------
     Taste form
     ------------------------------------------------------------ */
  function chipsSection(key, title, en, hint) {
    return '' +
      '<div class="form-section">' +
        '<div class="form-section-head">' +
          '<div class="form-section-title">' + title + '<span class="en">' + en + '</span></div>' +
          '<span class="form-section-note" data-count-for="' + key + '">0 / ' + MAX[key] + '</span>' +
        '</div>' +
        (hint ? '<p class="form-section-hint">' + hint + '</p>' : '') +
        '<div class="chips" data-chips="' + key + '"></div>' +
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
          '<input class="input" data-field="nameKo" type="text" maxlength="16" placeholder="예: 류선재" autocomplete="name" aria-label="한글 이름">' +
        '</div>' +
        '<div class="field">' +
          '<label class="field-label">영문 이름 <span class="opt">선택</span></label>' +
          '<input class="input" data-field="nameEn" type="text" maxlength="32" placeholder="예: Sun-jae Ryu" autocomplete="off" aria-label="영문 이름">' +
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
              '<p class="field-help">명함 뒷면에만 표시됩니다. 공유 링크를 아무나 열 수 있으니 공개되어도 괜찮은 정보만 적어 주세요.</p>' +
            '</div>' +
          '</div>' +
        '</details>' +
      '</div>';
  }

  function formHTML(compact) {
    var core = [
      nameSection(),
      chipsSection('likes', '좋아하는 음식', 'Likes'),
      chipsSection('avoids', '못 먹는 음식 · 기피', 'Avoid', '*알러지는 직접 입력으로 (알러지) 로 적어주세요.'),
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

    return '<form class="taste-form" novalidate>' + body +
      '<div class="form-actions">' +
        '<button class="btn btn-solid btn-block" type="submit">' + submitLabel + '</button>' +
      '</div>' +
      (compact ? '' : '<p class="form-note">입력한 내용은 이 브라우저에 자동 저장됩니다. 완성한 카드는 PNG로 저장하거나 링크로 공유하세요.</p>') +
      '</form>';
  }

  function mountTasteForm(host, opts) {
    opts = opts || {};
    var initial = normCard(opts.initial);
    if (opts.initial && opts.initial.theme) state.cardTheme = opts.initial.theme;
    var compact = !!opts.compact;

    host.innerHTML = formHTML(compact);

    var nameInput = $('[data-field="nameKo"]', host);
    var nameEnInput = $('[data-field="nameEn"]', host);
    var roleInput = $('[data-field="role"]', host);
    var contactInput = $('[data-field="contact"]', host);
    var chips = {};
    var api;

    function updateCounts() {
      Object.keys(MAX).forEach(function (key) {
        var el = $('[data-count-for="' + key + '"]', host);
        if (el) el.textContent = (chips[key] ? chips[key].value.length : 0) + ' / ' + MAX[key];
      });
    }

    function emit() {
      updateCounts();
      if (opts.onChange) opts.onChange(api.getValues());
    }

    if (nameInput) nameInput.value = initial.nameKo;
    if (nameEnInput) nameEnInput.value = initial.nameEn;
    if (roleInput) roleInput.value = initial.role;
    if (contactInput) contactInput.value = initial.contact;

    ['likes', 'avoids', 'notes', 'into', 'regions'].forEach(function (key) {
      chips[key] = mountChips($('[data-chips="' + key + '"]', host), {
        options: PRESETS[key],
        selected: initial[key],
        max: MAX[key],
        onChange: emit
      });
    });

    [nameInput, nameEnInput, roleInput, contactInput].forEach(function (input) {
      if (!input) return;
      input.addEventListener('input', function () {
        input.classList.remove('is-invalid');
        emit();
      });
    });

    var form = $('form', host);
    if (form) {
      form.addEventListener('submit', function (e) {
        e.preventDefault();
        var values = api.getValues();
        if (!values.nameKo) {
          if (nameInput) { nameInput.classList.add('is-invalid'); nameInput.focus(); }
          toast('이름을 입력해 주세요.');
          return;
        }
        if (opts.onSubmit) opts.onSubmit(values);
      });
    }

    api = {
      getValues: function () {
        return normCard({
          nameKo: nameInput ? nameInput.value : '',
          nameEn: nameEnInput ? nameEnInput.value : '',
          likes: chips.likes ? chips.likes.value : [],
          avoids: chips.avoids ? chips.avoids.value : [],
          notes: chips.notes ? chips.notes.value : [],
          into: chips.into ? chips.into.value : [],
          regions: chips.regions ? chips.regions.value : [],
          role: roleInput ? roleInput.value : '',
          contact: contactInput ? contactInput.value : '',
          theme: state.cardTheme
        });
      },
      focusName: function () { if (nameInput) nameInput.focus(); },
      values: function (card) {
        var c = normCard(card);
        if (nameInput) nameInput.value = c.nameKo;
        if (nameEnInput) nameEnInput.value = c.nameEn;
        if (roleInput) roleInput.value = c.role;
        if (contactInput) contactInput.value = c.contact;
        Object.keys(chips).forEach(function (k) { chips[k].set(c[k]); });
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

  function saveDraft(card) {
    try { localStorage.setItem(LS.draft, JSON.stringify(normCard(card))); } catch (e) { /* ignore */ }
  }

  /* ------------------------------------------------------------
     Routing
     ------------------------------------------------------------ */
  function parseRoute() {
    var hash = global.location.hash || '';
    var search = global.location.search || '';
    var q = null;
    try { q = new URLSearchParams(search); } catch (e) { q = null; }
    if (q && q.get('g')) return { name: 'gathering', slug: q.get('g') };
    if (!hash || hash === '#' || hash === '#/') return { name: 'home' };
    if (hash.indexOf('#card=') === 0) return { name: 'card', payload: hash.slice(6) };
    if (hash.indexOf('#/c/') === 0) return { name: 'card', payload: hash.slice(4) };
    if (hash.indexOf('#/new') === 0) return { name: 'build' };
    if (hash.indexOf('#/me') === 0) return { name: 'me' };
    if (hash.indexOf('#/host') === 0) return { name: 'host' };
    var m = hash.match(/^#\/?g[=\/]([A-Za-z0-9_-]+)/);
    if (m) return { name: 'gathering', slug: m[1] };
    return { name: 'missing' };
  }

  function showView(name) {
    $$('.view').forEach(function (view) {
      view.hidden = view.getAttribute('data-view') !== name;
    });
    document.body.setAttribute('data-view', name);
  }

  function navigate(hash) {
    if (global.location.hash === hash) {
      route();
    } else {
      global.location.hash = hash;
    }
  }

  function cleanup() {
    if (state.unsubscribe) {
      try { state.unsubscribe(); } catch (e) { /* ignore */ }
      state.unsubscribe = null;
    }
    state.editingJoin = false;
    if (state.route.name !== 'gathering') state.suggestedName = '';
  }

  function route() {
    var r = parseRoute();
    state.route = r;
    state.shareCard = null;
    cleanup();
    showView(r.name === 'missing' ? 'missing' : r.name);

    if (r.name === 'home') renderHome();
    else if (r.name === 'build') renderBuild();
    else if (r.name === 'me') renderMe();
    else if (r.name === 'host') renderHost();
    else if (r.name === 'gathering') renderGathering(r.slug);
    else if (r.name === 'card') renderSharedCard(r.payload);
    else showMissing('링크를 확인해 주세요.', '페이지를 찾을 수 없습니다. 주소를 다시 확인해 주세요.');

    if (r.name !== 'home') global.scrollTo(0, 0);
    else global.scrollTo(0, 0);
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
        notes: ['조용한 자리 선호'],
        into: ['여행', '전시·미술'],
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
        ? '마음에 들면 입력 완료를 눌러 카드를 확정하세요.'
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
    if (name && !name.value && state.myCard) name.value = state.myCard.nameKo;
    if (region && !region.value && state.myCard && state.myCard.regions.length) region.value = state.myCard.regions[0];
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
    var btn = $('#hostForm button[type="submit"]');
    if (btn) { btn.disabled = true; btn.textContent = '모임방을 여는 중…'; }

    Store.createGathering({ title: title, defaultRegion: regionInput ? regionInput.value.trim() : '' })
      .then(function (g) {
        var hostCard = state.myCard;
        if (!hostCard && nameInput && nameInput.value.trim()) {
          // 카드 없이 이름만 적은 경우: 빈 카드를 만들지 않고 참여 폼에 이름만 미리 채워 줍니다.
          state.suggestedName = nameInput.value.trim();
        }
        var chain = Promise.resolve();
        if (hostCard && (hostCard.nameKo || hostCard.likes.length)) {
          chain = Store.saveCard(g.id, hostCard, Store.clientId()).then(function (saved) {
            if (saved && saved.id) Store.setJoinedCardId(g.slug, saved.id);
          }).catch(function (err) {
            toast('모임은 만들어졌지만 방장 카드는 저장하지 못했어요. 모임방에서 다시 입력할 수 있습니다.');
            if (global.console) console.warn(err);
          });
        }
        return chain.then(function () {
          toast('모임방이 열렸어요. 초대 링크를 복사해 공유하세요.');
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
  function renderGathering(slug) {
    var root = $('#gatheringRoot');
    if (!root) return;
    if (!slug) { showMissing('모임방을 찾을 수 없어요.', '초대 링크가 올바르지 않습니다.'); return; }
    root.innerHTML = '<div class="g-head"><div class="eyebrow"><span class="eyebrow-line"></span>GATHERING ROOM</div><h1 class="g-title">모임방을 불러오는 중…</h1></div>';

    Store.getGathering(slug).then(function (g) {
      if (!g) {
        showMissing('모임방을 찾을 수 없어요.', '초대 링크가 만료되었거나 주소가 잘못되었습니다. 링크를 다시 확인해 주세요.');
        return;
      }
      state.gathering = g;
      return Store.listCards(g.id).then(function (cards) {
        state.gatheringCards = cards;
        paintGathering(g, cards);
        subscribeGathering(g);
      });
    }).catch(function (err) {
      showMissing('모임방을 불러오지 못했어요.', err && err.message ? err.message : '잠시 후 다시 시도해 주세요.');
    });
  }

  function paintGathering(g, cards) {
    var root = $('#gatheringRoot');
    if (!root) return;
    var inviteUrl = gatheringUrl(g.slug);
    var region = g.default_region || '지역 미정';
    var liveLabel = Store.isDemo ? 'LOCAL' : 'LIVE';
    var liveClass = Store.isDemo ? ' is-local' : '';

    root.innerHTML = '' +
      '<div class="g-head">' +
        '<a class="back-link" href="#/">← 처음으로</a>' +
        '<div class="eyebrow"><span class="eyebrow-line" aria-hidden="true"></span>GATHERING ROOM</div>' +
        '<h1 class="g-title">' + esc(g.title) + '</h1>' +
        '<div class="g-meta">' +
          '<span>' + esc(region) + '</span>' +
          '<span id="gCount">' + cards.length + '명 참여</span>' +
          '<span>' + esc(fmtDate(g.created_at)) + '</span>' +
          '<span class="live' + liveClass + '" id="gLive"><i class="live-dot"></i>' + liveLabel + '</span>' +
        '</div>' +
      '</div>' +
      '<div class="g-body">' +
        '<section class="invite-panel">' +
          '<div>' +
            '<div class="invite-label">Invite Link · 초대 링크</div>' +
            '<div class="invite-url" id="gInviteUrl">' + esc(inviteUrl) + '</div>' +
            (Store.isDemo ? '<p class="invite-warn">데모 모드 — 이 링크는 이 브라우저에서만 열립니다. 실제 공유는 Supabase 연결 후 가능합니다.</p>' : '') +
          '</div>' +
          '<div class="invite-actions">' +
            '<button class="btn btn-sm btn-solid" type="button" id="gCopy">링크 복사</button>' +
            '<button class="btn btn-sm btn-line" type="button" id="gQr">QR 보기</button>' +
            '<button class="btn btn-sm btn-line" type="button" id="gShare">공유</button>' +
          '</div>' +
          '<div class="qr-panel" id="gQrPanel" hidden>' +
            '<div class="qr-box" id="gQrBox"></div>' +
            '<div class="qr-copy"><b>모임 자리에서 이 QR을 보여주세요.</b><br>지인은 앱 설치나 로그인 없이 스캔만으로 자기 취향을 남길 수 있습니다.' +
              (Store.isDemo ? '<br><span style="color:var(--ink-3)">※ 지금은 데모 모드라 이 브라우저에서만 열립니다. 실제 공유는 Supabase 연결 후 가능합니다.</span>' : '') +
            '</div>' +
          '</div>' +
        '</section>' +
        '<section class="join-panel" id="gJoin"></section>' +
        '<section class="dashboard" id="gDash"></section>' +
      '</div>';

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

    var qrBtn = $('#gQr') ;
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

    paintJoinPanel(g, cards);
    paintDashboard(g, cards);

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
          copyAndToast(summaryText(state.gathering, state.gatheringCards), '모임 요약을 복사했어요.');
        } else if (action === 'refresh') {
          refreshCards(state.gathering, true);
        } else if (action === 'seed') {
          act.disabled = true;
          var has = state.gatheringCards.some(function (c) { return c.is_sample; });
          var job = has ? Store.clearDemoCards(state.gathering.id) : Store.seedDemo(state.gathering.id);
          job.then(function () {
            toast(has ? '샘플 카드를 비웠어요.' : '샘플 참석자 6명을 추가했어요.');
            return refreshCards(state.gathering, true);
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
    var joinedId = Store.getJoinedCardId(g.slug);
    var myCard = null;
    if (joinedId) {
      for (var i = 0; i < cards.length; i++) {
        if (cards[i].id === joinedId) { myCard = cards[i]; break; }
      }
    }
    if (joinedId && !myCard) {
      Store.clearJoinedCardId(g.slug);
      joinedId = null;
    }

    if (myCard && !state.editingJoin) {
      panel.innerHTML = '' +
        '<div class="join-joined">' +
          '<div class="card-stage" id="joinedStage" data-side="front"></div>' +
          '<div class="join-joined-copy">' +
            '<div class="mono muted">YOU\'RE IN</div>' +
            '<h2 class="joined-title">참여 완료 — ' + esc(myCard.nameKo) + '</h2>' +
            '<p class="joined-sub">카드가 모임방에 저장되었습니다. 초대 링크를 받은 다른 사람도 자기 취향을 남길 수 있어요.</p>' +
            '<div class="joined-actions">' +
              '<button class="btn btn-sm btn-solid" type="button" data-act="png">내 카드 PNG</button>' +
              '<button class="btn btn-sm btn-line" type="button" data-act="edit">수정</button>' +
              '<button class="btn btn-sm btn-line" type="button" data-act="delete">삭제</button>' +
            '</div>' +
          '</div>' +
        '</div>';

      renderCardInto($('#joinedStage'), myCard, 'front');

      panel.querySelectorAll('[data-act]').forEach(function (btn) {
        btn.addEventListener('click', function () {
          var action = btn.getAttribute('data-act');
          if (action === 'png') {
            downloadCardPNG(myCard);
          } else if (action === 'edit') {
            state.editingJoin = true;
            paintJoinPanel(g, cards);
          } else if (action === 'delete') {
            openConfirm('카드 삭제', '모임방에 저장된 내 카드를 삭제할까요? 통계에서도 빠집니다.', '삭제', function () {
              Store.deleteCard(g.id, myCard.id, Store.clientId()).then(function (removed) {
                if (!removed) { toast('카드를 삭제하지 못했습니다. 잠시 후 다시 시도해 주세요.'); return; }
                Store.clearJoinedCardId(g.slug);
                state.editingJoin = false;
                toast('카드를 삭제했어요.');
                return refreshCards(g, true).then(function () {
                  paintJoinPanel(g, state.gatheringCards);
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
        '<span class="form-section-note">' + cards.length + '명 참여 중</span>' +
      '</div>' +
      '<div class="join-form" id="joinFormHost"></div>';

    var initial = myCard ? myCard : (state.myCard ? state.myCard : (state.suggestedName ? normCard({ nameKo: state.suggestedName, theme: state.cardTheme }) : null));
    mountTasteForm($('#joinFormHost'), {
      initial: initial,
      compact: true,
      onChange: function () {},
      onSubmit: function (values) {
        if (myCard) values.id = myCard.id;
        Store.saveCard(g.id, values, Store.clientId()).then(function (saved) {
          if (saved && saved.id) Store.setJoinedCardId(g.slug, saved.id);
          state.editingJoin = false;
          toast('모임에 참여했어요. 취향이 통계에 반영됐습니다.');
          return refreshCards(g, true).then(function () {
            paintJoinPanel(g, state.gatheringCards);
          });
        }).catch(function (err) {
          toast(err.message || '참여하지 못했습니다.');
        });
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

  function refreshCards(g, scroll) {
    if (!g) return Promise.resolve();
    return Store.listCards(g.id).then(function (cards) {
      state.gatheringCards = cards;
      var countEl = $('#gCount');
      if (countEl) countEl.textContent = cards.length + '명 참여';
      paintDashboard(g, cards);
      if (scroll) {
        var panel = $('#gJoin');
        if (panel) panel.scrollIntoView({ behavior: 'smooth', block: 'center' });
      }
    }).catch(function (err) {
      toast(err.message || '모임 정보를 새로 고치지 못했습니다.');
    });
  }

  function subscribeGathering(g) {
    if (state.unsubscribe) { try { state.unsubscribe(); } catch (e) { /* ignore */ } }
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
  function computeStats(cards) {
    cards = cards || [];
    var total = cards.length;
    var regionBase = 0;

    function tally(key) {
      var map = {};
      cards.forEach(function (card) {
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

    cards.forEach(function (c) { if ((c.regions || []).length) regionBase += 1; });

    return {
      total: total,
      regionBase: regionBase,
      likes: tally('likes'),
      avoids: tally('avoids'),
      regions: tally('regions'),
      into: tally('into')
    };
  }

  function insightText(st) {
    if (!st.total) {
      return '아직 취향이 모이지 않았습니다. 초대 링크를 공유하면 통계가 바로 채워집니다.';
    }
    var bits = [];
    if (st.likes.length) {
      bits.push('가장 많이 나온 음식은 ‘' + st.likes[0].name + '’ (' + st.likes[0].count + '명).');
    }
    if (st.avoids.length) {
      bits.push('피해야 할 요소 1위는 ‘' + st.avoids[0].name + '’ (' + st.avoids[0].count + '명)입니다.');
    }
    if (st.regions.length) {
      bits.push('선호 지역은 ‘' + st.regions[0].name + '’이 가장 많습니다 (' + st.regions[0].count + '명).');
    }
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

  function talkHTML(rows) {
    if (!rows.length) return '<p class="empty-note">아직 관심사가 없습니다.</p>';
    return '<div class="talk-chips">' + rows.slice(0, 12).map(function (row) {
      return '<span class="talk-chip">' + esc(row.name) + '<b>' + row.count + '</b></span>';
    }).join('') + '</div>';
  }

  function miniCardHTML(card, idx) {
    var c = normCard(card);
    var likeText = c.likes.length ? c.likes.slice(0, 2).join(' · ') : (c.nameEn ? '' : '취향 미입력');
    var avoidText = c.avoids.length ? '✕ ' + c.avoids.slice(0, 1).join(' · ') + (c.avoids.length > 1 ? ' 외 ' + (c.avoids.length - 1) : '') : '기피 없음';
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
          '<div class="stat-head"><div><div class="stat-label">Avoid</div><div class="stat-name">피해야 할 요소</div></div><span class="stat-sub">' + st.avoids.length + '종</span></div>' +
          avoidListHTML(st.avoids) +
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

  function summaryText(g, cards) {
    var st = computeStats(cards);
    var lines = [];
    lines.push('[TasteCard] ' + (g ? g.title : '모임') + ' · ' + cards.length + '명 참여');
    if (g && g.default_region) lines.push('지역: ' + g.default_region);
    if (st.likes.length) lines.push('좋아하는 음식: ' + st.likes.slice(0, 6).map(function (r) { return r.name + '(' + r.count + ')'; }).join(', '));
    if (st.avoids.length) {
      lines.push('피해야 할 요소: ' + st.avoids.map(function (r) { return r.name + '(' + r.count + '명 - ' + r.people.join(', ') + ')'; }).join(' / '));
    }
    if (st.regions.length) lines.push('선호 지역: ' + st.regions.slice(0, 5).map(function (r) { return r.name + '(' + r.count + ')'; }).join(', '));
    if (st.into.length) lines.push('요즘 관심사: ' + st.into.slice(0, 8).map(function (r) { return r.name; }).join(', '));
    if (g) lines.push(gatheringUrl(g.slug));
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
    if (png) png.addEventListener('click', function () { downloadCardPNG(card); });
    var cl = $('#sharedCopyLink');
    if (cl) cl.addEventListener('click', function () { copyAndToast(url, '카드 링크를 복사했어요.'); });
    var ct = $('#sharedCopyText');
    if (ct) ct.addEventListener('click', function () { copyAndToast(cardText(card), '카드 내용을 복사했어요.'); });
  }

  function cardText(card) {
    var c = normCard(card);
    var lines = ['[TasteCard] ' + (c.nameKo || c.nameEn) + (c.nameEn ? ' (' + c.nameEn + ')' : '')];
    if (c.likes.length) lines.push('Likes · 좋아하는 음식: ' + c.likes.join(', '));
    if (c.avoids.length) lines.push('Avoid · 못 먹는 음식: ' + c.avoids.map(function (v) { return '✕ ' + v; }).join(', '));
    if (c.notes.length) lines.push('Dining Note · 식사 메모: ' + c.notes.join(', '));
    if (c.into.length) lines.push('Lately, I\'m into: ' + c.into.join(', '));
    if (c.regions.length) lines.push('선호 지역: ' + c.regions.join(', '));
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
     PNG export
     ------------------------------------------------------------ */
  function palette(theme) {
    return theme === 'obsidian'
      ? { bg: '#181817', ink: '#F4F1EA', muted: '#9A958B', line: '#302F2C' }
      : { bg: '#FFFFFF', ink: '#111111', muted: '#8C8880', line: '#E4E1D8' };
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

  function drawSpec(ctx, x, y, width, label, value, pal, mono) {
    drawMono(ctx, label, x, y, 16, pal.muted, 2.2);
    var labelGap = 48;
    if (!value) {
      ctx.fillStyle = pal.muted;
      ctx.font = '400 26px "Pretendard Variable", Pretendard, sans-serif';
      ctx.fillText('—', x, y + labelGap);
      return 1;
    }
    ctx.fillStyle = pal.ink;
    ctx.font = mono
      ? '400 24px "JetBrains Mono", monospace'
      : '500 30px "Pretendard Variable", Pretendard, sans-serif';
    var lines = wrapLines(ctx, value, width, mono ? 3 : 3);
    for (var i = 0; i < lines.length; i++) {
      ctx.fillText(lines[i], x, y + labelGap + i * (mono ? 36 : 42));
    }
    return lines.length;
  }

  function drawCard(ctx, card, side) {
    var c = normCard(card);
    var pal = palette(c.theme);
    var W = CARD_W;
    var H = CARD_H;
    var PAD = 76;

    ctx.save();
    ctx.fillStyle = pal.bg;
    ctx.fillRect(0, 0, W, H);
    ctx.strokeStyle = pal.line;
    ctx.lineWidth = 2;
    ctx.strokeRect(1, 1, W - 2, H - 2);

    drawMono(ctx, side === 'front' ? 'TASTECARD · PRIVATE PALATE' : 'BUSINESS PROFILE · OPTIONAL', PAD, 76, 18, pal.muted, 3.2);
    drawMono(ctx, side === 'front' ? 'PRIVATE' : 'BACK', W - PAD, 76, 14, pal.muted, 2.4, 'right');

    ctx.textAlign = 'left';
    ctx.fillStyle = pal.ink;
    ctx.font = '600 58px Hahmlet, "Nanum Myeongjo", serif';
    ctx.fillText(c.nameKo || '이름 없음', PAD, 186);

    if (c.nameEn) {
      ctx.save();
      ctx.globalAlpha = 0.88;
      ctx.font = 'italic 400 32px "Bodoni Moda", Georgia, serif';
      ctx.fillText(c.nameEn, PAD, 238);
      ctx.restore();
    }

    ctx.strokeStyle = pal.line;
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.moveTo(PAD, 266);
    ctx.lineTo(W - PAD, 266);
    ctx.stroke();

    if (side === 'front') {
      var colW = (W - PAD * 2 - 64) / 2;
      var x1 = PAD;
      var x2 = PAD + colW + 64;
      var y1 = 308;
      var l1 = drawSpec(ctx, x1, y1, colW, 'LIKES · 좋아하는 음식', c.likes.join(' · '), pal);
      var r1 = drawSpec(ctx, x2, y1, colW, 'AVOID · 못 먹는 음식', c.avoids.map(function (v) { return '✕ ' + v; }).join(' · '), pal);
      var y2 = y1 + 34 + Math.max(l1, r1) * 42 + 22;
      drawSpec(ctx, x1, y2, colW, 'DINING NOTE · 식사 메모', c.notes.join(' · '), pal);
      drawSpec(ctx, x2, y2, colW, 'LATELY, I\'M INTO…', c.into.join(' · '), pal);
    } else {
      var fullW = W - PAD * 2;
      var backLines = drawSpec(ctx, PAD, 308, fullW, 'AFFILIATION · 소속 / 직함', c.role, pal);
      var yContact = 308 + 34 + Math.max(backLines, 1) * 42 + 34;
      drawSpec(ctx, PAD, yContact, fullW, 'CONTACT · 연락처 / SNS', c.contact, pal, true);
    }

    ctx.strokeStyle = pal.line;
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.moveTo(PAD, H - 92);
    ctx.lineTo(W - PAD, H - 92);
    ctx.stroke();

    drawMono(ctx, 'NO. ' + serialFor(c) + ' · ' + CITY, PAD, H - 50, 15, pal.muted, 2.4);
    drawMono(ctx, side === 'front' ? 'TASTECARD' : 'TASTECARD · BACK', W - PAD, H - 50, 12, pal.muted, 2.2, 'right');

    ctx.restore();
  }

  function makeCardImage(card, onlyFront) {
    var c = normCard(card);
    var sides = (!onlyFront && hasBack(c)) ? ['front', 'back'] : ['front'];
    var scale = 2;
    var gap = 28;
    var canvas = document.createElement('canvas');
    canvas.width = CARD_W * scale;
    canvas.height = (CARD_H * sides.length + gap * (sides.length - 1)) * scale;
    var ctx = canvas.getContext('2d');
    if (!ctx) throw new Error('이 브라우저에서는 이미지를 만들 수 없습니다.');
    var pal = palette(c.theme);
    ctx.fillStyle = pal.bg;
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.scale(scale, scale);
    sides.forEach(function (side, i) {
      ctx.save();
      ctx.translate(0, i * (CARD_H + gap));
      drawCard(ctx, c, side);
      ctx.restore();
    });
    return { canvas: canvas, count: sides.length };
  }

  function downloadCardPNG(card, onlyFront) {
    var c = normCard(card);
    if (!c.nameKo && !c.nameEn) { toast('이름을 먼저 입력해 주세요.'); return; }

    // 뒷면 정보가 있는데 다운로드 모드가 지정되지 않은 경우, 선택 모달을 띄워 물어봅니다.
    if (onlyFront === undefined && hasBack(c)) {
      openDownloadChoiceModal(c);
      return;
    }

    ensureFonts().then(function () {
      var out = makeCardImage(c, !!onlyFront);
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

  function openDownloadChoiceModal(card) {
    var html = '<div class="download-choice-body">' +
      '<p class="field-help" style="margin-bottom:18px">저장할 방식을 선택해 주세요.</p>' +
      '<div style="display:flex; flex-direction:column; gap:10px;">' +
        '<button class="btn btn-solid btn-block" type="button" id="btnSaveFrontOnly">앞면만 저장 (취향 명함)</button>' +
        '<button class="btn btn-line btn-block" type="button" id="btnSaveFrontBack">앞면 + 뒷면 함께 저장 (소속/연락처 포함)</button>' +
      '</div>' +
      '<div class="modal-actions" style="margin-top:16px"><button class="btn btn-sm btn-line" type="button" data-close>취소</button></div>' +
      '</div>';
    openModal('PNG 저장 선택', html);
    var frontBtn = $('#btnSaveFrontOnly');
    var bothBtn = $('#btnSaveFrontBack');
    if (frontBtn) frontBtn.addEventListener('click', function () { closeModal(); downloadCardPNG(card, true); });
    if (bothBtn) bothBtn.addEventListener('click', function () { closeModal(); downloadCardPNG(card, false); });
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
    modal.hidden = true;
    document.body.classList.remove('is-locked');
    var content = $('#modalContent');
    if (content) content.innerHTML = '';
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

  function openJoinModal() {
    var html = '' +
      '<form class="modal-form" id="joinCodeForm" novalidate>' +
        '<div class="field">' +
          '<label class="field-label">초대 링크 또는 코드</label>' +
          '<input class="input" id="joinCodeInput" type="text" autocomplete="off" placeholder="예: …/#g/ab3k9xz 또는 ab3k9xz">' +
          '<p class="field-help">카톡으로 받은 링크를 그대로 붙여넣어도 됩니다.</p>' +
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
        var slug = extractSlug(input ? input.value : '');
        if (!slug) { toast('초대 코드를 찾지 못했어요. 링크를 다시 확인해 주세요.'); return; }
        closeModal();
        navigate('#g/' + slug);
      });
    }
  }

  function extractSlug(text) {
    var value = str(text);
    if (!value) return '';
    var m = value.match(/[#?&]g[=\/]([A-Za-z0-9_-]{4,32})/);
    if (m) return m[1];
    m = value.match(/^([A-Za-z0-9_-]{4,32})$/);
    if (m) return m[1];
    return '';
  }

  function openCardModal(card) {
    var c = normCard(card);
    var html = '' +
      '<div class="card-stage" id="modalStage" data-side="front"></div>' +
      '<div class="modal-card-name">' + esc(c.nameKo || c.nameEn) + '</div>' +
      '<div class="modal-card-sub">' + esc(c.nameEn || '') + ' · NO. ' + serialFor(c) + ' · ' + esc(CITY) + '</div>' +
      '<div class="modal-actions">' +
        '<button class="btn btn-sm btn-solid" type="button" data-act="png">PNG 저장</button>' +
        '<button class="btn btn-sm btn-line" type="button" data-act="flip">앞 / 뒤</button>' +
        '<button class="btn btn-sm btn-line" type="button" data-act="link">카드 링크 복사</button>' +
      '</div>';
    openModal('GUEST CARD', html);
    renderCardInto($('#modalStage'), c, 'front');
    var content = $('#modalContent');
    if (!content) return;
    content.querySelectorAll('[data-act]').forEach(function (btn) {
      btn.addEventListener('click', function () {
        var action = btn.getAttribute('data-act');
        if (action === 'png') downloadCardPNG(c);
        else if (action === 'flip') flipStage($('#modalStage'));
        else if (action === 'link') copyAndToast(cardUrl(c), '카드 링크를 복사했어요.');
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
      copyAndToast(cardUrl(state.myCard), '내 카드 링크를 복사했어요.');
    });
    var meCopyText = $('#meCopyText');
    if (meCopyText) meCopyText.addEventListener('click', function () {
      if (!state.myCard) return;
      copyAndToast(cardText(state.myCard), '카드 내용을 복사했어요.');
    });
    var meNew = $('#meNewCard');
    if (meNew) meNew.addEventListener('click', function () {
      state.myCard = null;
      state.freshBuild = true;
      state.cardTheme = 'ivory';
      syncHeaderCardLink();
      navigate('#/new');
    });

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
        : 'SUPABASE LIVE MODE · 실시간 동기화';
    }
  }

  function normalizeQueryRoute() {
    var q = null;
    try { q = new URLSearchParams(global.location.search || ''); } catch (e) { return; }
    if (!q) return;
    var slug = q.get('g');
    if (!slug || !/^[A-Za-z0-9_-]{3,40}$/.test(slug)) return;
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
    normalizeQueryRoute();

    Store.init().then(function (res) {
      if (!res.ok) toast(res.error || '데이터베이스에 연결하지 못했습니다.');
      route();
    }).catch(function () {
      route();
    });

    // 다른 탭에서 내 카드가 바뀐 경우 (데모)
    global.addEventListener('storage', function (e) {
      if (!e || e.key !== LS.myCard) return;
      state.myCard = loadMyCard();
      syncHeaderCardLink();
      if (state.route.name === 'me') renderMe();
    });
  }

  /* Expose pure helpers for tests / console */
  global.TasteCardCore = {
    normCard: normCard,
    encodeCard: encodeCard,
    decodeCard: decodeCard,
    serialFor: serialFor,
    computeStats: computeStats,
    cardUrl: cardUrl,
    gatheringUrl: gatheringUrl,
    extractSlug: extractSlug,
    summaryText: summaryText,
    insightText: insightText,
    /* internal — used by the verification harness */
    _drawCard: drawCard,
    _makeCardImage: makeCardImage,
    _wrapLines: wrapLines,
    _palette: palette,
    _cardMarkup: cardMarkup
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})(typeof window !== 'undefined' ? window : globalThis);
