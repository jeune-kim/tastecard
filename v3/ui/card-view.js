/* ============================================================
   TasteCard v3 — Stage 4B.3 명함 렌더러 (v3/ui/card-view.js)
   ------------------------------------------------------------
   · A+D 통합 디자인(Ivory Atelier + The Edit): 장식 테두리·그림자·씰 없음.
     내부 구분선만 --cl. 배경 --cb · 글자 --ci.
   · 명함 컬러는 프로필 DTO 의 card.cardColor(또는 top-level cardColor) → 레거시 theme → Ivory 순으로 해석.
     상대 카드에는 그 사람의 저장 색, 내 카드에만 내 색.
   · 알레르기 배지(#8C2B1D 배경/흰 글자)는 의미 색상으로 테마·명함 컬러와 독립(고정).
   · opts.share === true 이면 민감 정보(알레르기·연락처)를 아예 그리지 않음(공유 PNG 미리보기).
   ============================================================ */
(function (global, factory) {
  var api = factory(global);
  if (typeof module === 'object' && module.exports) module.exports = api;
  else {
    global.TasteCardV3 = global.TasteCardV3 || {};
    global.TasteCardV3.CardView = api;
  }
})(typeof window !== 'undefined' ? window : globalThis, function (global) {
  'use strict';

  function Theme() { return global.TasteCardV3.Theme; }

  function nameOf(u) {
    if (!u) return '';
    var c = u.card || {};
    return c.nameKo || c.nameEn || (u.displayName && (u.displayName.ko || u.displayName.en)) || u.handle || '';
  }

  function colorOf(u) {
    u = u || {};
    var c = u.card || {};
    var raw = u.cardColor != null ? u.cardColor : c.cardColor;
    return Theme().resolveCardColor(raw, c.theme);
  }

  function allergyView(u) {
    if (u.allergy && typeof u.allergy === 'object') {
      if (u.allergy.state === 'disclosed') return { kind: 'disclosed', items: u.allergy.items || [] };
      if (u.allergy.state === 'explicit_none') return { kind: 'none' };
      return { kind: 'not_disclosed' };
    }
    return null;
  }

  function contactView(u) {
    if (u.contact && typeof u.contact === 'object') {
      return u.contact.state === 'shared' ? { kind: 'shared', value: u.contact.value } : { kind: 'not_shared' };
    }
    return null;
  }

  function joinList(arr) {
    return (arr && arr.length) ? arr.join(' · ') : '—';
  }

  /**
   * @param {HTMLElement} parent
   * @param {object} u  프로필/공유/Archive DTO
   * @param {object} [opts] { share:boolean }
   * @returns {HTMLElement} card element
   */
  function render(parent, u, opts) {
    opts = opts || {};
    var doc = global.document;
    var c = (u && u.card) || {};
    var color = colorOf(u);
    var share = opts.share === true;

    var card = doc.createElement('article');
    card.className = 'card';
    card.setAttribute('data-card-color', color.value);
    card.style.setProperty('--cb', color.bg);
    card.style.setProperty('--ci', color.ink);
    card.style.setProperty('--cl', color.line);

    var eyebrow = doc.createElement('div');
    eyebrow.className = 'eyebrow';
    eyebrow.textContent = 'TASTECARD · PRIVATE PALATE';
    card.appendChild(eyebrow);

    var h = doc.createElement('h2');
    h.className = 'card-name';
    h.textContent = nameOf(u);
    card.appendChild(h);

    var roman = c.nameEn || '';
    var handle = u && u.handle ? '@' + u.handle : '';
    var idLine = [roman, handle].filter(Boolean).join(' · ');
    if (idLine) {
      var id = doc.createElement('div');
      id.className = 'card-id';
      id.textContent = idLine;
      card.appendChild(id);
    }

    var fields = doc.createElement('div');
    fields.className = 'fields';

    function field(label, valueNode) {
      var f = doc.createElement('div');
      f.className = 'field';
      var b = doc.createElement('b');
      b.textContent = label;
      f.appendChild(b);
      if (typeof valueNode === 'string') {
        f.appendChild(doc.createTextNode(valueNode));
      } else if (valueNode) {
        f.appendChild(valueNode);
      }
      fields.appendChild(f);
      return f;
    }

    field('LIKES', joinList(c.likes));
    field('DRINK PREFERENCE', c.noAlcohol ? '술을 마시지 않음' : joinList(c.drinkPrefs));
    field('AVOID', joinList(c.avoids));

    if (!share) {
      var av = allergyView(u);
      if (av) {
        var wrap = doc.createElement('div');
        if (av.kind === 'disclosed' && av.items.length) {
          av.items.forEach(function (item) {
            var badge = doc.createElement('span');
            badge.className = 'badge-allergy';
            badge.textContent = item;
            wrap.appendChild(badge);
          });
        } else if (av.kind === 'none') {
          wrap.textContent = '없음 (본인 확인)';
        } else {
          wrap.textContent = '미공개';
        }
        field('ALLERGY', wrap);
      }
      var cv = contactView(u);
      if (cv) {
        field('CONTACT', cv.kind === 'shared' ? (cv.value || '') : '미공개');
      }
    }

    field('DINING NOTE', joinList(c.notes));
    field('INTO', joinList(c.into));
    field('REGIONS', joinList(c.regions));

    card.appendChild(fields);

    var foot = doc.createElement('div');
    foot.className = 'foot';
    foot.textContent = 'A little taste of you.';
    card.appendChild(foot);

    if (parent) parent.appendChild(card);
    return card;
  }

  return { render: render, colorOf: colorOf, nameOf: nameOf, allergyView: allergyView, contactView: contactView };
});
