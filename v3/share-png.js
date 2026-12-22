/* ============================================================
   TasteCard v3 — Stage 4B.3 공유 PNG 내보내기 (share-png.js)
   ------------------------------------------------------------
   · 명함의 실제 색(--cb 배경 · --ci 글자 · --cl 구분선)으로 캔버스에 그립니다.
   · 민감 정보(알레르기 · 연락처)는 기본으로 제외합니다(그리지 않음 · 텍스트 수집에도 없음).
   · 외부 요청·외부 라이브러리 없이 브라우저 Canvas 2D 만 씁니다.
   ============================================================ */
(function (global, factory) {
  var api = factory(global);
  if (typeof module === 'object' && module.exports) module.exports = api;
  else {
    global.TasteCardV3 = global.TasteCardV3 || {};
    global.TasteCardV3.SharePng = api;
  }
})(typeof window !== 'undefined' ? window : globalThis, function (global) {
  'use strict';

  var W = 1080;
  var H = 760;
  var PAD = 56;

  /* 공유 PNG 에 들어가는 필드 — 알레르기(ALLERGY)·연락처(CONTACT)는 없습니다. */
  var PUBLIC_FIELDS = [
    ['LIKES', 'likes'],
    ['DRINK PREFERENCE', 'drink'],
    ['AVOID', 'avoid'],
    ['DINING NOTE', 'note'],
    ['INTO', 'into'],
    ['REGIONS', 'regions']
  ];

  function rgba(hex, alpha) {
    var h = String(hex || '#000000').replace('#', '');
    var r = parseInt(h.slice(0, 2), 16) || 0;
    var g = parseInt(h.slice(2, 4), 16) || 0;
    var b = parseInt(h.slice(4, 6), 16) || 0;
    var a = h.length >= 8 ? parseInt(h.slice(6, 8), 16) / 255 : (alpha == null ? 1 : alpha);
    return 'rgba(' + r + ',' + g + ',' + b + ',' + a + ')';
  }

  function profileName(p) {
    var c = (p && p.card) || {};
    return c.nameKo || c.nameEn || (p && p.displayName && (p.displayName.ko || p.displayName.en)) || (p && p.handle) || '';
  }

  /** 프로필 DTO → 공유용 텍스트 값(민감 정보 제외). */
  function publicValues(p) {
    var c = (p && p.card) || {};
    return {
      likes: (c.likes || []).join(' · '),
      drink: c.noAlcohol ? '술을 마시지 않음' : (c.drinkPrefs || []).join(' · '),
      avoid: (c.avoids || []).join(' · '),
      note: (c.notes || []).join(' · '),
      into: (c.into || []).join(' · '),
      regions: (c.regions || []).join(' · ')
    };
  }

  function wrapLines(ctx, text, maxWidth) {
    if (!text) return [''];
    var out = [], line = '';
    var chars = String(text).split('');
    for (var i = 0; i < chars.length; i++) {
      var test = line + chars[i];
      if (ctx.measureText(test).width > maxWidth && line) {
        out.push(line);
        line = chars[i];
        if (out.length === 2) break;
      } else {
        line = test;
      }
    }
    if (out.length < 2) out.push(line + (line.length < String(text).length && out.length === 0 ? '' : ''));
    if (out.length > 2) out.length = 2;
    return out;
  }

  /**
   * 캔버스에 명함을 그립니다.
   * @param {HTMLCanvasElement} canvas
   * @param {object} profile  프로필/공유 DTO (card 포함)
   * @param {object} color    Theme.resolveCardColor() 결과 {bg, ink, line, name, custom}
   * @param {object} [opts]   {width, height}
   * @returns {{W:number,H:number,bg:string,ink:string,line:string,dividers:Array,fields:Array,text:string[]}}
   */
  function draw(canvas, profile, color, opts) {
    var o = opts || {};
    var w = o.width || W, h = o.height || H;
    canvas.width = w;
    canvas.height = h;
    var ctx = canvas.getContext('2d');
    var bg = color.bg, ink = color.ink, line = color.line;
    var texts = [];

    // 배경
    ctx.save();
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, w, h);

    // 상단 아이브로우
    ctx.fillStyle = ink;
    ctx.globalAlpha = 0.86;
    ctx.font = '600 15px system-ui, sans-serif';
    ctx.textBaseline = 'alphabetic';
    ctx.fillText('TASTECARD · PRIVATE PALATE', PAD, 78);
    texts.push('TASTECARD · PRIVATE PALATE');

    // 이름
    ctx.globalAlpha = 1;
    var name = profileName(profile);
    ctx.font = '600 62px Georgia, "Times New Roman", serif';
    ctx.fillText(name, PAD, 168);
    texts.push(name);

    // 로마자 이름 · 핸들
    var card = (profile && profile.card) || {};
    var sub = [card.nameEn || '', profile && profile.handle ? '@' + profile.handle : ''].filter(Boolean).join(' · ');
    if (sub) {
      ctx.globalAlpha = 0.85;
      ctx.font = '400 20px system-ui, sans-serif';
      ctx.fillText(sub, PAD, 206);
      texts.push(sub);
    }

    // 구분선 1 (내부 구분선 — --cl)
    var dividers = [];
    function rule(y) {
      ctx.globalAlpha = 1;
      ctx.fillStyle = rgba(line);
      ctx.fillRect(PAD, y, w - PAD * 2, 2);
      dividers.push({ x: PAD, y: y, w: w - PAD * 2, h: 2 });
    }
    rule(236);

    // 공개 필드 (2열)
    var vals = publicValues(profile);
    var colW = (w - PAD * 2 - 40) / 2;
    var startY = 286;
    var cols = [PAD, PAD + colW + 40];
    ctx.textBaseline = 'alphabetic';
    for (var i = 0; i < PUBLIC_FIELDS.length; i++) {
      var label = PUBLIC_FIELDS[i][0], key = PUBLIC_FIELDS[i][1];
      var col = i % 2, row = Math.floor(i / 2);
      var x = cols[col], y = startY + row * 118;
      ctx.globalAlpha = 0.72;
      ctx.fillStyle = ink;
      ctx.font = '600 13px system-ui, sans-serif';
      ctx.fillText(label, x, y);
      texts.push(label);
      ctx.globalAlpha = 1;
      ctx.fillStyle = ink;
      ctx.font = '400 22px system-ui, sans-serif';
      var lines = wrapLines(ctx, vals[key] || '—', colW);
      for (var k = 0; k < lines.length; k++) {
        ctx.fillText(lines[k], x, y + 30 + k * 28);
        texts.push(lines[k]);
      }
      ctx.fillStyle = rgba(line);
      ctx.fillRect(x, y + 78, colW, 1);
    }

    // 구분선 2 + 풋터
    rule(h - 96);
    ctx.globalAlpha = 1;
    ctx.fillStyle = ink;
    ctx.font = 'italic 24px Georgia, "Times New Roman", serif';
    ctx.fillText('A little taste of you.', PAD, h - 50);
    texts.push('A little taste of you.');
    ctx.restore();

    var layout = { W: w, H: h, bg: bg, ink: ink, line: line, dividers: dividers, fields: PUBLIC_FIELDS.map(function (f) { return f[0]; }), text: texts };
    draw.lastLayout = layout;
    return layout;
  }

  function toDataURL(profile, color, opts) {
    var canvas = global.document.createElement('canvas');
    draw(canvas, profile, color, opts);
    return canvas.toDataURL('image/png');
  }

  function download(profile, color, filename) {
    var doc = global.document;
    var url = toDataURL(profile, color);
    var a = doc.createElement('a');
    a.href = url;
    a.download = filename || 'tastecard.png';
    a.rel = 'noopener';
    doc.body.appendChild(a);
    a.click();
    a.remove();
    return { ok: true, filename: a.download, dataUrlLength: url.length };
  }

  return {
    W: W, H: H, PAD: PAD,
    PUBLIC_FIELDS: PUBLIC_FIELDS,
    sensitiveKeys: ['allergy', 'contact'],
    publicValues: publicValues,
    draw: draw,
    toDataURL: toDataURL,
    download: download,
    lastLayout: null
  };
});
