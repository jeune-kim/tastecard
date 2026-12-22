/* ============================================================
   TasteCard v3 — 명함첩 검색/정렬 필터 (v3/logic/search-filter.js)
   Stage 4A.7 SearchFilter 그대로(공백 제거 normalize · 그룹/이름/ID 필터 · 정렬).
   ============================================================ */
(function (global, factory) {
  var api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else {
    global.TasteCardV3 = global.TasteCardV3 || {};
    global.TasteCardV3.SearchFilter = api;
  }
})(typeof window !== 'undefined' ? window : globalThis, function () {
  'use strict';

  var normalize = function (x) { return String(x == null ? '' : x).normalize('NFKC').toLowerCase().replace(/\s+/gu, ''); };

  function validHandle(x) { return typeof x === 'string' && /^[a-z0-9_]{3,24}$/.test(x); }

  function filter(entries, opts) {
    opts = opts || {};
    var query = opts.query || '', groupIds = opts.groupIds || [], sort = opts.sort || 'name';
    var q = normalize(query).replace(/^@/, '');
    var out = entries.filter(function (e) {
      var d = e.displayName || {};
      var c = e.card || {};
      var fields = [typeof d === 'string' ? d : d.ko, d.en, e.handle, e.note]
        .concat((e.groups || []).map(function (g) { return g.name; }))
        .concat(c.likes || [], c.avoids || [], c.into || []);
      return (!q || fields.some(function (x) { return normalize(x).indexOf(q) >= 0; }))
        && groupIds.every(function (id) { return (e.groups || []).some(function (g) { return g.id === id; }); });
    });
    var name = function (e) { return typeof e.displayName === 'string' ? e.displayName : ((e.displayName && (e.displayName.ko || e.displayName.en)) || e.handle || ''); };
    var date = function (x) { return Date.parse(x) || 0; };
    return out.sort(function (a, b) {
      return (sort === 'recent' ? date(b.updatedAt) - date(a.updatedAt)
        : sort === 'added' ? date(b.since) - date(a.since)
        : name(a).localeCompare(name(b), 'ko')) || String(a.userId).localeCompare(String(b.userId));
    });
  }

  return { normalize: normalize, validHandle: validHandle, filter: filter };
});
