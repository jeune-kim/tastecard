/* ============================================================
   TasteCard Menu Guide v2.1 — 단위 테스트 케이스 (Chromium 실행)
   ------------------------------------------------------------
   ID 체계: LEX-01~20 · MG-01-01~24 · MG-02-01~24 · MG-03-01~16 · MG-04-01~20 · MG-05-05~08(순수) = 116 중 순수 영역
            + R01~R08 추가 수용 기준 (R01-01~05 · R02-01~03 · R03-01~05 · R04-01~04 ·
              R05-01~04 · R06-01~03 · R07-01~05 · R08-01~04)
   UI/DOM 영역(MG-05-01~04, 09~12 · MG-04-12~14/19)은 tests/v3/menu_guide_v21_browser.py 에서 같은 ID 로 실행한다.
   ※ MG-01-14 는 R03 로 기대가 개정됨(면 종류별 원재료 구분 — 불명확 '면' 은 밀 확정 금지).
   ※ MG-01-22 는 R01 로 들깨가 2028-01-01 예정 법정 항목(perilla_seed)으로 분류됨.
   ※ LEX-14 는 R04 로 containsAllergens [] 허용 + confirmedAbsent 구분으로 개정됨.
   ※ LEX-08 은 R01 로 treenut 에 pecan 이 추가되어 26개 subtype 기준.
   ============================================================ */
(function (global) {
  'use strict';
  var LIST = [];
  function C(id, name, fn) { LIST.push({ id: id, name: name, run: fn }); }

  function item(o) {
    return Object.assign({
      id: 'menu-test', name: '테스트 메뉴', aliases: [], styleIds: [], categoryIds: [], cookingMethods: [], tasteAttributes: [],
      contains: [], mayContain: [], possibleIngredients: [], confirmedAbsent: [], dataCompleteness: 'verified', dataNote: '', drinkPairing: []
    }, o || {});
  }
  function card(userId, o) {
    return Object.assign({ userId: userId, likes: [], avoids: [], allergyState: 'none', allergies: [], drinkPrefs: [], noAlcohol: false, notes: [] }, o || {});
  }
  function miniCat(ctx, menus, drinks) {
    return { schemaVersion: 3, docVersion: 'v2.1-test', styles: ctx.cat.styles, cookingRisk: ctx.cat.cookingRisk, menus: menus, drinks: drinks || ctx.cat.drinks };
  }
  function guide(M, ctx, cards, opts, catalog) {
    return M.buildMenuGuide(cards, ctx.lex, catalog || ctx.cat, opts || {});
  }
  function seedOf(M, ctx, text) { return M.seedFromAllergyText(text, ctx.lex); }
  function judgeText(M, ctx, text, it) { var s = seedOf(M, ctx, text); if (!s) throw new Error('seed 없음: ' + text); return M.judge(s, it, ctx.lex, ctx.idx); }
  function scanKeys(obj, forbidden, hits, path) {
    path = path || '';
    if (obj && typeof obj === 'object') {
      Object.keys(obj).forEach(function (k) {
        if (forbidden.indexOf(k) >= 0) hits.push(path + '.' + k);
        scanKeys(obj[k], forbidden, hits, path + '.' + k);
      });
    }
    return hits;
  }
  function scanNumbers(obj, hits, path) {
    path = path || '';
    if (typeof obj === 'number') { hits.push(path + '=' + obj); return hits; }
    if (Array.isArray(obj)) { obj.forEach(function (v, i) { scanNumbers(v, hits, path + '[' + i + ']'); }); return hits; }
    if (obj && typeof obj === 'object') { Object.keys(obj).forEach(function (k) { scanNumbers(obj[k], hits, path + '.' + k); }); }
    return hits;
  }

  /* ================================================================ LEX-01 ~ LEX-20 */
  for (var li = 1; li <= 19; li++) {
    (function (n) {
      var id = 'LEX-' + (n < 10 ? '0' + n : n);
      C(id, id + ' 사전 자체 무결성 검증', function (A, M, ctx) {
        var r = M.runLexChecks(ctx.lex, ctx.cat);
        A.ok(r[id] && r[id].ok, id + ' :: ' + (r[id] && r[id].detail));
      });
    })(li);
  }
  C('LEX-20', 'LEX-20 v2 예시 JSON 회귀(V-01~V-14 유형 주입 → LEX-01~19 검출)', function (A, M, ctx) {
    var r = M.runLexChecks(ctx.lex, ctx.cat);
    A.ok(r['LEX-20'].ok, r['LEX-20'].detail);
  });

  /* ================================================================ MG-01-01 ~ 24 (분류 사전 정합성) */
  C('MG-01-01', '아몬드 subtype 알레르기 + 아몬드/호두 verified·partial', function (A, M, ctx) {
    var s = seedOf(M, ctx, '아몬드'); A.deep(s.group, 'treenut'); A.deep(s.subtype, 'almond');
    var A1 = item({ contains: [{ group: 'treenut', subtype: 'almond' }], dataCompleteness: 'verified' });
    var B1 = item({ contains: [{ group: 'treenut', subtype: 'walnut' }], dataCompleteness: 'verified' });
    var C1 = item({ contains: [{ group: 'treenut', subtype: 'walnut' }], dataCompleteness: 'partial' });
    A.eq(M.judge(s, A1, ctx.lex, ctx.idx).status, 'contains');
    var jb = M.judge(s, B1, ctx.lex, ctx.idx); A.eq(jb.status, 'possible'); A.eq(jb.reasons[0].code, 'cross_reactivity_sibling_subtype');
    var jc = M.judge(s, C1, ctx.lex, ctx.idx); A.eq(jc.status, 'possible'); A.ok(jc.status !== 'not_found_in_catalog');
  });
  C('MG-01-02', '아몬드 + 상위 그룹 treenut 만(subtype 미상)', function (A, M, ctx) {
    var s = seedOf(M, ctx, '아몬드');
    var j = M.judge(s, item({ contains: [{ group: 'treenut' }], dataCompleteness: 'verified' }), ctx.lex, ctx.idx);
    A.eq(j.status, 'possible'); A.eq(j.reasons[0].code, 'subtype_unknown_group');
  });
  C('MG-01-03', '견과류 그룹 알레르기 + 호두 subtype', function (A, M, ctx) {
    var s = seedOf(M, ctx, '견과류'); A.eq(s.group, 'treenut'); A.ok(!s.subtype);
    A.eq(M.judge(s, item({ contains: [{ group: 'treenut', subtype: 'walnut' }], dataCompleteness: 'verified' }), ctx.lex, ctx.idx).status, 'contains');
  });
  C('MG-01-04', '새우 + 게 → contains 아님·possible(형제), "교차반응 없음" 0', function (A, M, ctx) {
    var s = seedOf(M, ctx, '새우');
    var j = M.judge(s, item({ contains: [{ group: 'crustacean', subtype: 'crab' }], dataCompleteness: 'verified' }), ctx.lex, ctx.idx);
    A.eq(j.status, 'possible'); A.eq(j.reasons[0].code, 'cross_reactivity_sibling_subtype'); A.eq(j.reasons[0].label, '게');
    var txt = '같은 갑각류 그룹의 다른 종류(게) — 교차반응 가능성 확인 필요';
    A.ok(M.checkForbidden(txt).ok); A.ok(M.checkForbidden('교차반응 없음').hits.length > 0);
  });
  C('MG-01-05', '고등어 알레르기 + 연어/고등어/fish 그룹만', function (A, M, ctx) {
    var s = seedOf(M, ctx, '고등어'); A.eq(s.group, 'fish'); A.eq(s.subtype, 'mackerel');
    A.eq(M.judge(s, item({ contains: [{ group: 'fish', subtype: 'salmon' }], dataCompleteness: 'verified' }), ctx.lex, ctx.idx).status, 'possible');
    A.eq(M.judge(s, item({ contains: [{ group: 'fish', subtype: 'mackerel' }], dataCompleteness: 'verified' }), ctx.lex, ctx.idx).status, 'contains');
    var jg = M.judge(s, item({ contains: [{ group: 'fish' }], dataCompleteness: 'verified' }), ctx.lex, ctx.idx);
    A.eq(jg.status, 'possible'); A.eq(jg.reasons[0].code, 'subtype_unknown_group');
    var sl = seedOf(M, ctx, '연어'); A.eq(sl.subtype, 'salmon');
  });
  C('MG-01-06', '조개류 subgroup + oyster/squid/octopus/mollusk만', function (A, M, ctx) {
    var s = seedOf(M, ctx, '조개류'); A.eq(s.group, 'mollusk'); A.eq(s.subgroup, 'shellfish_kr');
    A.eq(M.judge(s, item({ contains: [{ group: 'mollusk', subtype: 'oyster' }], dataCompleteness: 'verified' }), ctx.lex, ctx.idx).status, 'contains');
    A.eq(M.judge(s, item({ contains: [{ group: 'mollusk', subtype: 'squid' }], dataCompleteness: 'verified' }), ctx.lex, ctx.idx).status, 'possible');
    A.eq(M.judge(s, item({ contains: [{ group: 'mollusk', subtype: 'octopus' }], dataCompleteness: 'verified' }), ctx.lex, ctx.idx).status, 'possible');
    var jg = M.judge(s, item({ contains: [{ group: 'mollusk' }], dataCompleteness: 'verified' }), ctx.lex, ctx.idx);
    A.eq(jg.status, 'possible'); A.eq(jg.reasons[0].code, 'subtype_unknown_group');
    A.eq(M.judge(seedOf(M, ctx, '오징어'), item({ contains: [{ group: 'mollusk', subtype: 'clam' }], dataCompleteness: 'verified' }), ctx.lex, ctx.idx).status, 'possible');
  });
  C('MG-01-07', '알레르기 칸/회피 칸 "유제품" — 확인 필요 vs 카테고리 soft', function (A, M, ctx) {
    var r = M.classifyAllergyString('유제품', ctx.lex, ctx.idx);
    A.eq(r.seeds.length, 0); A.eq(r.unclassified[0].code, 'ambiguous_term');
    var g1 = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['유제품'], likes: ['프렌치'] })]);
    A.eq(g1.view.gate.id, 'B1');
    var av = M.classifyAvoid('유제품', ctx.lex, ctx.idx, ctx.cidx);
    A.eq(av.avoid[0].type, 'category'); A.eq(av.avoid[0].key, 'dairy_food');
    var g2 = guide(M, ctx, [card('u1', { avoids: ['유제품'], likes: ['프렌치'] })]);
    A.deep(g2.internal.mustAvoid, []);
    A.eq(g2.internal.betterAvoid.some(function (x) { return x.label === '유제품'; }), true);
  });
  C('MG-01-08', '우유 + 버터(containsAllergens milk) / 유당 → 식이 lactose', function (A, M, ctx) {
    A.eq(judgeText(M, ctx, '우유', item({ contains: [{ termKey: 'butter' }] })).status, 'contains');
    var r = M.classifyAllergyString('유당', ctx.lex, ctx.idx);
    A.eq(r.seeds.length, 0); A.eq(r.dietary[0].dietary, 'lactose');
    var g = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['유당'], likes: ['프렌치'] })]);
    A.ok(g.view.gate.id !== 'B1');
    A.eq(g.view.sections.find(function (s) { return s.id === 'must-avoid'; }).items.length, 0);
    var b = g.internal.betterAvoid.find(function (x) { return x.label === '유당 함유 가능 — 허용량은 본인이 확인'; });
    A.ok(b && b.sources.indexOf('dietary_soft') >= 0);
  });
  C('MG-01-09', '회피 "고추" vs "매운 음식" — chili 재료 / spicy 맛 특성 분리', function (A, M, ctx) {
    var a1 = M.classifyAvoid('고추', ctx.lex, ctx.idx, ctx.cidx); var a2 = M.classifyAvoid('매운 음식', ctx.lex, ctx.idx, ctx.cidx);
    A.eq(a1.avoid[0].key, 'chili'); A.ok(a1.avoid[0].type === 'term' || a1.avoid[0].type === 'group');
    A.eq(a2.avoid[0].type, 'taste'); A.eq(a2.avoid[0].key, 'spicy'); A.ok(a1.avoid[0].key !== a2.avoid[0].key);
    var X = item({ id: 'x', contains: [{ termKey: 'chili' }], tasteAttributes: [] });
    var Y = item({ id: 'y', contains: [], tasteAttributes: ['spicy'], confirmedAbsent: [] });
    A.eq(M.menuMatchesAvoid(X, a1.avoid[0], ctx.idx), true); A.eq(M.menuMatchesAvoid(Y, a1.avoid[0], ctx.idx), false);
    A.eq(M.menuMatchesAvoid(Y, a2.avoid[0], ctx.idx), true); A.eq(M.menuMatchesAvoid(X, a2.avoid[0], ctx.idx), false);
  });
  C('MG-01-10', '알레르기 "고추" → 비법정 그룹 chili 시드 · G1 미발생', function (A, M, ctx) {
    var r = M.classifyAllergyString('고추', ctx.lex, ctx.idx);
    A.eq(r.unclassified.length, 0); A.eq(r.seeds[0].group, 'chili');
    A.eq(judgeText(M, ctx, '고추', item({ contains: [{ termKey: 'chili' }] })).status, 'contains');
    A.eq(judgeText(M, ctx, '고추', item({ confirmedAbsent: [{ group: 'chili' }] })).status, 'not_found_in_catalog');
    var g = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['고추'], likes: ['프렌치'] })]);
    A.ok(g.view.gate.id !== 'B1');
  });
  C('MG-01-11', '선호 비건/채식 → dietaryPreferences (스타일·알레르기 아님)', function (A, M, ctx) {
    var v = M.classifyLike('비건', ctx.lex, ctx.idx, ctx.cidx); var vg = M.classifyLike('채식', ctx.lex, ctx.idx, ctx.cidx);
    A.eq(v.dietaryPref.pref, 'vegan'); A.eq(vg.dietaryPref.pref, 'vegetarian');
    A.eq(ctx.lex.dietaryPreferences.vegan.kind, 'dietary_preference'); A.ok(ctx.lex.dietaryPreferences.vegan.notAnAllergen);
    var hasAlias = ctx.cat.styles.some(function (s) { return (s.aliases || []).some(function (a) { return ['비건', 'vegan'].indexOf(String(a).toLowerCase()) >= 0; }); });
    A.ok(!hasAlias);
    A.ok(!ctx.lex.allergenGroups.vegan && !ctx.lex.allergenGroups.vegetarian);
  });
  C('MG-01-12', '땅콩버터 알레르기·회피 / 땅콩 알레르기 + 땅콩버터 메뉴', function (A, M, ctx) {
    var r = M.classifyAllergyString('땅콩버터', ctx.lex, ctx.idx); A.eq(r.seeds[0].group, 'peanut');
    var av = M.classifyAvoid('땅콩버터', ctx.lex, ctx.idx, ctx.cidx); A.eq(av.avoid[0].key, 'peanut_butter');
    var pb = item({ id: 'pb', contains: [{ termKey: 'peanut_butter' }] });
    var peanutOnly = item({ id: 'p', contains: [{ termKey: 'peanut' }] });
    A.eq(M.menuMatchesAvoid(pb, av.avoid[0], ctx.idx), true);
    A.eq(M.menuMatchesAvoid(peanutOnly, av.avoid[0], ctx.idx), false);
    A.eq(judgeText(M, ctx, '땅콩', pb).status, 'contains');
  });
  C('MG-01-13', '빵가루 알레르기 / 밀 알레르기 + 빵가루 메뉴', function (A, M, ctx) {
    var r = M.classifyAllergyString('빵가루', ctx.lex, ctx.idx);
    A.eq(r.seeds.some(function (s) { return s.group === 'wheat'; }), true);
    A.eq(r.fromMay.some(function (s) { return s.group === 'egg'; }), true);
    A.eq(r.fromMay.some(function (s) { return s.group === 'milk'; }), true);
    var bread = item({ contains: [{ termKey: 'breadcrumbs' }], dataCompleteness: 'verified' });
    A.eq(judgeText(M, ctx, '밀', bread).status, 'contains');
    A.eq(judgeText(M, ctx, '계란', bread).status, 'possible');
    A.eq(judgeText(M, ctx, '우유', bread).status, 'possible');
    A.eq(ctx.idx.terms.wheat.synonyms.indexOf('빵가루'), -1);
  });
  C('MG-01-14', '[R03 개정] 면 종류별 구분 — 라면=밀면 wheat, 불명확 "면" 은 밀 확정 금지', function (A, M, ctx) {
    A.eq(ctx.idx.terms.wheat.synonyms.indexOf('면'), -1);
    var r = M.classifyAllergyString('라면', ctx.lex, ctx.idx);
    A.eq(r.seeds.some(function (s) { return s.group === 'wheat'; }), true);
    A.eq(r.fromMay.some(function (s) { return s.group === 'egg'; }), true);
    A.eq(judgeText(M, ctx, '밀', item({ contains: [{ termKey: 'noodle_wheat' }] })).status, 'contains');
    var r2 = M.classifyAllergyString('면', ctx.lex, ctx.idx);
    A.eq(r2.seeds.length, 0); A.eq(r2.unclassified[0].code, 'not_in_allergen_lexicon');
    var av = M.classifyAvoid('면', ctx.lex, ctx.idx, ctx.cidx); A.eq(av.avoid[0].key, 'noodle_unknown');
  });
  C('MG-01-15', '알레르기 칸 nuts → 확인 필요(ambiguous) · G1 · 시드 0 · avoid 0', function (A, M, ctx) {
    var r = M.classifyAllergyString('nuts', ctx.lex, ctx.idx);
    A.eq(r.seeds.length, 0); A.eq(r.unclassified[0].code, 'ambiguous_term');
    A.ok(r.unclassified[0].guide.indexOf('땅콩') >= 0 && r.unclassified[0].guide.indexOf('견과류') >= 0);
    var g = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['nuts'], likes: ['프렌치'] })]);
    A.eq(g.view.gate.id, 'B1'); A.eq(g.internal.mustAvoid.length, 0);
  });
  C('MG-01-16', '알레르기 칸 콩 / 깨 / 해산물 → 각각 확인 필요 + 선택 안내', function (A, M, ctx) {
    var c = M.classifyAllergyString('콩', ctx.lex, ctx.idx);
    var k = M.classifyAllergyString('깨', ctx.lex, ctx.idx);
    var s = M.classifyAllergyString('해산물', ctx.lex, ctx.idx);
    [c, k, s].forEach(function (r) { A.eq(r.seeds.length, 0); A.eq(r.unclassified[0].code, 'ambiguous_term'); });
    A.ok(k.unclassified[0].guide.indexOf('참깨') >= 0 && k.unclassified[0].guide.indexOf('들깨') >= 0);
    A.ok(s.unclassified[0].guide.indexOf('어류') >= 0 && s.unclassified[0].guide.indexOf('갑각류') >= 0 && s.unclassified[0].guide.indexOf('연체류') >= 0);
    var g = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['콩'] })]);
    A.eq(g.view.gate.id, 'B1');
  });
  C('MG-01-17', '알레르기 칸 견과류 — 그룹 시드(모호어 아님) · subtype 모두 contains', function (A, M, ctx) {
    var r = M.classifyAllergyString('견과류', ctx.lex, ctx.idx);
    A.eq(r.unclassified.length, 0); A.eq(r.seeds[0].group, 'treenut'); A.eq(r.seeds[0].scope, 'group');
    var s = r.seeds[0];
    A.eq(M.judge(s, item({ contains: [{ group: 'treenut', subtype: 'almond' }] }), ctx.lex, ctx.idx).status, 'contains');
    A.eq(M.judge(s, item({ contains: [{ group: 'treenut', subtype: 'walnut' }] }), ctx.lex, ctx.idx).status, 'contains');
    var g = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['견과류'], likes: ['프렌치'] })]);
    A.ok(g.view.gate.id !== 'B1');
  });
  C('MG-01-18', '알레르기 칸 부침가루 → composite 경유 wheat contains + egg·milk possible', function (A, M, ctx) {
    var r = M.classifyAllergyString('부침가루', ctx.lex, ctx.idx);
    A.eq(r.seeds[0].group, 'wheat');
    A.eq(r.fromMay.some(function (s) { return s.group === 'egg'; }), true);
    A.eq(r.fromMay.some(function (s) { return s.group === 'milk'; }), true);
    A.eq(ctx.idx.terms.wheat.synonyms.indexOf('부침가루'), -1);
    var m = item({ contains: [{ termKey: 'pancake_mix' }] });
    A.eq(judgeText(M, ctx, '밀', m).status, 'contains');
    A.eq(judgeText(M, ctx, '계란', m).status, 'possible');
    A.eq(judgeText(M, ctx, '우유', m).status, 'possible');
  });
  C('MG-01-19', '법정 19종 입력 경로 — 19종 모두 각 시드로 분류(누락 0)', function (A, M, ctx) {
    var pairs = [['알류', 'egg', null, null], ['달걀', 'egg', null, null], ['우유', 'milk', null, null], ['메밀', 'buckwheat', null, null], ['땅콩', 'peanut', null, null], ['대두', 'soy', null, null], ['밀', 'wheat', null, null], ['고등어', 'fish', 'mackerel', null], ['게', 'crustacean', 'crab', null], ['새우', 'crustacean', 'shrimp', null], ['돼지고기', 'pork', null, null], ['복숭아', 'peach', null, null], ['토마토', 'tomato', null, null], ['아황산류', 'sulfite', null, null], ['호두', 'treenut', 'walnut', null], ['닭고기', 'chicken', null, null], ['쇠고기', 'beef', null, null], ['오징어', 'mollusk', 'squid', null], ['조개류', 'mollusk', null, 'shellfish_kr'], ['잣', 'treenut', 'pine_nut', null]];
    pairs.forEach(function (p) {
      var r = M.classifyAllergyString(p[0], ctx.lex, ctx.idx);
      A.eq(r.unclassified.length, 0, p[0] + ' unclassified');
      A.eq(r.seeds.length, 1, p[0] + ' seeds');
      A.eq(r.seeds[0].group, p[1], p[0] + ' group');
      A.eq(r.seeds[0].subtype || null, p[2], p[0] + ' subtype');
      A.eq(r.seeds[0].subgroup || null, p[3], p[0] + ' subgroup');
    });
    var ids = {}; pairs.forEach(function (p) { ids[p[0]] = 1; });
    A.eq(ctx.lex.statutoryKR.items.length, 19);
  });
  C('MG-01-20', '알레르기 칸 키위 → 확장 그룹 kiwi 시드 · G1 미발생 · 키위 메뉴 contains', function (A, M, ctx) {
    var r = M.classifyAllergyString('키위', ctx.lex, ctx.idx);
    A.eq(r.unclassified.length, 0); A.eq(r.seeds[0].group, 'kiwi');
    A.eq(M.judge(r.seeds[0], item({ contains: [{ termKey: 'kiwi' }] }), ctx.lex, ctx.idx).status, 'contains');
    var g = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['키위'], likes: ['프렌치'] })]);
    A.ok(g.view.gate.id !== 'B1');
  });
  C('MG-01-21', '알레르기 칸 오이(일반 식재료) → 확인 필요(not_in_allergen_lexicon) · G1 · avoid 0', function (A, M, ctx) {
    var r = M.classifyAllergyString('오이', ctx.lex, ctx.idx);
    A.eq(r.seeds.length, 0); A.eq(r.unclassified[0].code, 'not_in_allergen_lexicon');
    var g = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['오이'], likes: ['프렌치'] })]);
    A.eq(g.view.gate.id, 'B1'); A.eq(g.internal.mustAvoid.length, 0);
  });
  C('MG-01-22', '[R01 반영] 코코넛 → 확인 필요(견과류 아님) / 들깨 → perilla_seed 시드(참깨·견과류 아님)', function (A, M, ctx) {
    var c = M.classifyAllergyString('코코넛', ctx.lex, ctx.idx);
    A.eq(c.seeds.length, 0); A.eq(c.unclassified[0].code, 'not_in_allergen_lexicon');
    var k = M.classifyAllergyString('들깨', ctx.lex, ctx.idx);
    A.eq(k.seeds.length, 1); A.eq(k.seeds[0].group, 'perilla_seed');
    A.eq(k.seeds[0].group === 'treenut' || k.seeds[0].group === 'sesame', false);
    A.eq(M.judge(k.seeds[0], item({ contains: [{ group: 'treenut', subtype: 'almond' }] }), ctx.lex, ctx.idx).status, 'not_found_in_catalog');
    A.eq(M.judge(k.seeds[0], item({ contains: [{ termKey: 'sesame' }] }), ctx.lex, ctx.idx).status, 'not_found_in_catalog');
  });
  C('MG-01-23', '부분 문자열·동의어 충돌: 게/게임·게이트, 면/라면·면역 — 부분 매칭 0', function (A, M, ctx) {
    ['게임', '게이트', '면역'].forEach(function (w) {
      var r = M.classifyAllergyString(w, ctx.lex, ctx.idx); A.eq(r.seeds.length, 0, w); A.eq(r.unclassified[0].code, 'not_in_allergen_lexicon', w);
    });
    var r = M.classifyAllergyString('라면', ctx.lex, ctx.idx); A.eq(r.seeds[0].group, 'wheat');
    A.eq(M.classifyAvoid('게임', ctx.lex, ctx.idx, ctx.cidx).avoid.length, 0);
    A.eq(M.classifyAllergyString('새우튀김', ctx.lex, ctx.idx).seeds.length, 0);
    A.ok(M.runLexChecks(ctx.lex, ctx.cat)['LEX-09'].ok);
  });
  C('MG-01-24', '참조 무결성 런타임: termKey fish · group mollusk/clam · wine-white 모두 실재', function (A, M, ctx) {
    var s = seedOf(M, ctx, '고등어');
    var jf = M.judge(s, item({ contains: [{ termKey: 'fish' }] }), ctx.lex, ctx.idx);
    A.eq(jf.status, 'possible'); A.eq(jf.reasons[0].code, 'subtype_unknown_group'); // fish 그룹 term 이 실재 키로 해석됨
    A.eq(M.judge(seedOf(M, ctx, '어류'), item({ contains: [{ termKey: 'fish' }] }), ctx.lex, ctx.idx).status, 'contains');
    A.eq(M.judge(seedOf(M, ctx, '조개류'), item({ contains: [{ group: 'mollusk', subtype: 'clam' }] }), ctx.lex, ctx.idx).status, 'contains');
    A.ok(ctx.idx.terms.fish && ctx.idx.terms.mollusk && ctx.idx.terms.clam);
    A.ok(ctx.cidx.drinks['wine-white']);
    A.ok(M.validateLexicon(ctx.lex, ctx.cat).ok);
  });

  /* ================================================================ MG-02-01 ~ 24 (알레르기 판정) */
  C('MG-02-01', '새우 + group-only crustacean(verified) → possible(subtype_unknown_group)', function (A, M, ctx) {
    var j = judgeText(M, ctx, '새우', item({ contains: [{ group: 'crustacean' }], dataCompleteness: 'verified' }));
    A.eq(j.status, 'possible'); A.eq(j.reasons[0].code, 'subtype_unknown_group'); A.ok(j.status !== 'contains' && j.status !== 'not_found_in_catalog');
  });
  C('MG-02-02', '우유(그룹 시드) + 버터 → contains · subtype 미상 선언은 possible(대비)', function (A, M, ctx) {
    A.eq(judgeText(M, ctx, '우유', item({ contains: [{ termKey: 'butter' }] })).status, 'contains');
    A.eq(judgeText(M, ctx, '새우', item({ contains: [{ group: 'crustacean' }] })).status, 'possible');
  });
  C('MG-02-03', '견과류(그룹) + almond / group-only → 둘 다 contains', function (A, M, ctx) {
    var s = seedOf(M, ctx, '견과류');
    A.eq(M.judge(s, item({ contains: [{ group: 'treenut', subtype: 'almond' }] }), ctx.lex, ctx.idx).status, 'contains');
    A.eq(M.judge(s, item({ contains: [{ group: 'treenut' }] }), ctx.lex, ctx.idx).status, 'contains');
  });
  C('MG-02-04', '새우 + 게 → possible(형제) · 교차반응 확인 문구', function (A, M, ctx) {
    var j = judgeText(M, ctx, '새우', item({ contains: [{ group: 'crustacean', subtype: 'crab' }] }));
    A.eq(j.status, 'possible'); A.eq(j.reasons[0].code, 'cross_reactivity_sibling_subtype');
    var t = M.reasonText(j.reasons[0], ctx.idx);
    A.ok(t.indexOf('같은 그룹의 다른 종류(게)') >= 0 && t.indexOf('교차반응 가능성 확인 필요') >= 0);
  });
  C('MG-02-05', '출력 문자열 전체 검사 — "교차반응 없음" 등 금지 표현 0건', function (A, M, ctx) {
    var g = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['새우'], likes: ['일식', '프렌치'], avoids: ['고수'] }), card('u2', { likes: ['일식'], allergyState: 'none' })]);
    var blob = JSON.stringify(g.view) + '\n' + g.shareText + '\n' + JSON.stringify(g.share);
    var f = M.checkForbidden(blob); A.ok(f.ok, JSON.stringify(f.hits));
    A.ok(M.checkForbidden('교차반응 없음').hits.length > 0);
    A.ok(M.checkForbidden('다른 종류라 걱정 없').hits.length > 0);
    A.ok(M.checkForbidden('확인 불필요').hits.length > 0);
  });
  C('MG-02-06', '새우 + partial(없음·confirmedAbsent 없음) → possible(partial_ingredient_data)', function (A, M, ctx) {
    var j = judgeText(M, ctx, '새우', item({ dataCompleteness: 'partial', contains: [], mayContain: [], confirmedAbsent: [] }));
    A.eq(j.status, 'possible'); A.eq(j.reasons[0].code, 'partial_ingredient_data'); A.ok(j.status !== 'not_found_in_catalog');
  });
  C('MG-02-07', '새우 + partial + confirmedAbsent crustacean → not_found', function (A, M, ctx) {
    var j = judgeText(M, ctx, '새우', item({ dataCompleteness: 'partial', confirmedAbsent: [{ group: 'crustacean' }] }));
    A.eq(j.status, 'not_found_in_catalog');
  });
  C('MG-02-08', 'verified + 해당 재료 없음 → not_found(Good Match 가능)', function (A, M, ctx) {
    A.eq(judgeText(M, ctx, '새우', item({ dataCompleteness: 'verified' })).status, 'not_found_in_catalog');
  });
  C('MG-02-09', 'insufficient 메뉴 → insufficient_ingredient_data (possible과 다른 배지)', function (A, M, ctx) {
    var j = judgeText(M, ctx, '새우', item({ dataCompleteness: 'insufficient' }));
    A.eq(j.status, 'insufficient_ingredient_data');
    A.ok(M.reasonText({ code: 'insufficient_ingredient_data' }, ctx.idx) !== M.reasonText({ code: 'partial_ingredient_data', label: '새우' }, ctx.idx));
  });
  C('MG-02-10', 'partial + mayContain crustacean → possible (may 사유가 partial보다 우선)', function (A, M, ctx) {
    var j = judgeText(M, ctx, '새우', item({ dataCompleteness: 'partial', mayContain: [{ group: 'crustacean', reason: 'shared_prep' }] }));
    A.eq(j.status, 'possible'); A.eq(j.reasons[0].code, 'shared_prep');
  });
  C('MG-02-11', '알레르기 칸 "땅콩 빼고" → 확인 필요(negation) · G1 · avoids 강등 0', function (A, M, ctx) {
    var r = M.classifyAllergyString('땅콩 빼고', ctx.lex, ctx.idx);
    A.eq(r.seeds.length, 0); A.eq(r.unclassified[0].code, 'negation_in_allergy_field');
    var g = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['땅콩 빼고'], likes: ['프렌치'] })]);
    A.eq(g.view.gate.id, 'B1'); A.eq(g.internal.mustAvoid.length, 0);
    A.eq(g.internal.betterAvoid.filter(function (x) { return x.label === '땅콩'; }).length, 0);
  });
  C('MG-02-12', '알레르기 칸 "땅콩이랑 새우" (구분자 없음) → 확인 필요(compound) · 부분 분해 0', function (A, M, ctx) {
    var r = M.classifyAllergyString('땅콩이랑 새우', ctx.lex, ctx.idx);
    A.eq(r.seeds.length, 0); A.eq(r.unclassified[0].code, 'compound_in_allergy_field');
  });
  C('MG-02-13', '알레르기 칸 "땅콩, 새우" → 두 시드 정상 분류 · G1 미발생', function (A, M, ctx) {
    var r = M.classifyAllergyString('땅콩, 새우', ctx.lex, ctx.idx);
    A.eq(r.unclassified.length, 0); A.eq(r.seeds.length, 2);
    A.eq(r.seeds.some(function (s) { return s.group === 'peanut'; }), true);
    A.eq(r.seeds.some(function (s) { return s.group === 'crustacean' && s.subtype === 'shrimp'; }), true);
    var g = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['땅콩, 새우'], likes: ['프렌치'] })]);
    A.ok(g.view.gate.id !== 'B1');
  });
  C('MG-02-14', '한 문자열 "땅콩하고 모름" 은 전체 확인 필요 / 배열 ["땅콩","모름"] 은 모름만 확인 필요 → G1', function (A, M, ctx) {
    var r = M.classifyAllergyString('땅콩하고 모름', ctx.lex, ctx.idx);
    A.eq(r.seeds.length, 0); A.eq(r.unclassified.length, 1);
    var g = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['땅콩', '모름'], likes: ['프렌치'] })]);
    A.eq(g.view.gate.id, 'B1');
    var p = g.internal.people[0];
    A.eq(p.allergySeeds.some(function (s) { return s.group === 'peanut'; }), true);
    A.eq(p.unclassifiedAllergy.length, 1);
  });
  C('MG-02-15', '알레르기 칸 nuts → 확인 필요(ambiguous) · G1 · avoid 0', function (A, M, ctx) {
    var g = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['nuts'], likes: ['프렌치'] })]);
    A.eq(g.view.gate.id, 'B1'); A.eq(g.internal.betterAvoid.filter(function (x) { return x.label === '땅콩' || x.label === '견과류'; }).length, 0);
  });
  C('MG-02-16', 'disclosed + allergies:[] → allergy_data_anomaly · 확인 필요 배지 · none 집계 0', function (A, M, ctx) {
    var g = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: [], likes: ['프렌치'] }), card('u2', { allergyState: 'none', likes: ['일식'] })]);
    A.eq(g.internal.anomalyCount, 1);
    A.eq(g.view.flags.allergyUnconfirmed, true);
    A.ok(g.view.banner.badges.some(function (b) { return b.label.indexOf('알레르기 정보 확인 필요 1명') >= 0; }));
    A.eq(g.view.banner.badges.some(function (b) { return b.label.indexOf('알레르기 미확인 참석자') >= 0; }), false);
    A.eq(g.view.gate.id !== 'B1', true);
    A.ok(g.view.sections.find(function (s) { return s.id === 'good-match'; }).cards.every(function (c) { return c.checkItems.indexOf('직접 확인 필요') >= 0; }));
  });
  C('MG-02-17', 'disclosed + 공백 항목만 → MG-02-16과 동일', function (A, M, ctx) {
    var g = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['', '   '], likes: ['프렌치'] })]);
    A.eq(g.internal.anomalyCount, 1); A.eq(g.view.flags.allergyUnconfirmed, true);
    A.eq(g.view.banner.badges.some(function (b) { return b.label.indexOf('알레르기 정보 확인 필요 1명') >= 0; }), true);
  });
  C('MG-02-18', 'disclosed + 전부 미분류("모름") → G1 보류 + 확인 필요 참석자 둘 다', function (A, M, ctx) {
    var g = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['모름'], likes: ['프렌치'] })]);
    A.eq(g.view.gate.id, 'B1'); A.eq(g.view.flags.allergyUnconfirmed, true);
    A.ok(g.view.banner.badges.some(function (b) { return b.id === 'D2-unclassified'; }));
    A.ok(g.view.banner.badges.some(function (b) { return b.id === 'B1'; }));
  });
  C('MG-02-19', '밀 알레르기 + 맥주(contains gluten, mayContain wheat, partial) → possible · 추천 음료 0', function (A, M, ctx) {
    var beer = ctx.cidx.drinks.beer;
    var j = judgeText(M, ctx, '밀', beer); A.eq(j.status, 'possible'); A.eq(j.reasons[0].code, 'possible_grain');
    var g = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['밀'], likes: ['맥주'], drinkPrefs: ['맥주'] })]);
    A.eq(g.internal.drinkGuide.recommendedAlcohol.some(function (x) { return x.id === 'beer'; }), false);
    A.eq(g.internal.drinkGuide.possible.some(function (x) { return x.label === '맥주'; }), true);
  });
  C('MG-02-20', '글루텐 엄격 회피 + 맥주·무알코올 맥주 → 둘 다 contains(Must Avoid) · 추천 음료 0', function (A, M, ctx) {
    A.eq(M.judgeGluten(ctx.cidx.drinks.beer, ctx.lex, ctx.idx).status, 'contains');
    A.eq(M.judgeGluten(ctx.cidx.drinks['zero-beer'], ctx.lex, ctx.idx).status, 'contains');
    var g = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['글루텐'], likes: ['맥주'], drinkPrefs: ['맥주'] })]);
    A.eq(g.internal.drinkGuide.recommendedAlcohol.length, 0);
    A.eq(g.internal.drinkGuide.mustAvoid.some(function (x) { return x.label === '맥주'; }), true);
    A.eq(g.internal.drinkGuide.mustAvoid.some(function (x) { return x.label === '무알코올 맥주'; }), true);
  });
  C('MG-02-21', '미분류 알레르기 + 선호 음료 → G1 보류 · Drink Guide 추천 0 · Must Avoid(분류분)만', function (A, M, ctx) {
    var g = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['모름', '새우'], likes: ['프렌치'], drinkPrefs: ['와인'] })]);
    A.eq(g.view.gate.id, 'B1');
    A.eq(g.internal.drinkGuide.recommendedAlcohol.length, 0); A.eq(g.internal.drinkGuide.recommendedNoAlcohol.length, 0);
    var dsec = g.view.sections.find(function (s) { return s.id === 'drink-guide'; });
    A.eq(dsec.items.some(function (i) { return i.label.indexOf('추천 주류') >= 0; }), false);
    A.ok(dsec.items.some(function (i) { return i.label.indexOf('보류') >= 0; }));
    A.ok(g.view.sections.find(function (s) { return s.id === 'must-avoid'; }).items.some(function (i) { return i.label === '새우'; }));
  });
  C('MG-02-22', '음료 cocktail(dataCompleteness insufficient) → insufficient_ingredient_data', function (A, M, ctx) {
    var j = judgeText(M, ctx, '새우', ctx.cidx.drinks.cocktail);
    A.eq(j.status, 'insufficient_ingredient_data');
    var g = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['새우'], likes: ['프렌치'], drinkPrefs: ['칵테일'] })]);
    A.ok(g.internal.drinkGuide.insufficient.some(function (x) { return x.label === '칵테일'; }));
  });
  C('MG-02-23', '유당 제한 + 버터·생크림 → 둘 다 lactose_likely · "허용량은 본인이 확인" · 소량 허용 문구 0', function (A, M, ctx) {
    A.eq(M.judgeLactose({ contains: [{ termKey: 'butter' }] }, ctx.lex, ctx.idx).status, 'lactose_likely');
    A.eq(M.judgeLactose({ contains: [{ termKey: 'cream' }] }, ctx.lex, ctx.idx).status, 'lactose_likely');
    var g = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['유당'], likes: ['프렌치'] })]);
    var blob = JSON.stringify(g.view) + '\n' + g.shareText + '\n' + JSON.stringify(g.internal.betterAvoid);
    A.ok(blob.indexOf('유당 함유 가능 — 허용량은 본인이 확인') >= 0);
    ['소량 허용', '소량이면 괜찮', '허용량 100', 'lactoseLevel'].forEach(function (w) { A.eq(blob.indexOf(w), -1, w); });
    A.eq(g.view.sections.find(function (s) { return s.id === 'good-match'; }).cards.some(function (c) { return c.id === 'menu-french-course'; }), false);
  });
  C('MG-02-24', '알레르기 칸 유당 → lactose 식이 · 알레르기 아님 · 알레르기 contains 0 · G1 미발생', function (A, M, ctx) {
    var r = M.classifyAllergyString('유당', ctx.lex, ctx.idx);
    A.eq(r.seeds.length, 0); A.eq(r.dietary[0].dietary, 'lactose');
    var g = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['유당'], likes: ['프렌치'] })]);
    A.ok(g.view.gate.id !== 'B1'); A.eq(g.internal.mustAvoid.filter(function (x) { return x.sources.indexOf('allergy') >= 0; }).length, 0);
    A.ok(ctx.lex.dietaryRestrictions.lactose.notAnAllergen === true);
  });

  /* ================================================================ MG-03-01 ~ 16 (4층 레이어 게이트 · 정렬) */
  function frenchMenus(extra) {
    var base = [
      item({ id: 'm1', name: '메뉴1', styleIds: ['french'], categoryIds: ['meat'], cookingMethods: ['grill'], dataCompleteness: 'verified', confirmedAbsent: [{ group: 'milk' }, { group: 'peanut' }, { group: 'treenut' }, { group: 'crustacean' }, { group: 'mollusk' }, { group: 'fish' }, { group: 'egg' }, { group: 'wheat' }, { group: 'soy' }, { group: 'buckwheat' }, { group: 'sesame' }] }),
      item({ id: 'm2', name: '메뉴2', styleIds: ['french'], categoryIds: ['meat'], cookingMethods: ['grill'], dataCompleteness: 'verified', confirmedAbsent: [{ group: 'milk' }, { group: 'peanut' }, { group: 'treenut' }, { group: 'crustacean' }, { group: 'mollusk' }, { group: 'fish' }, { group: 'egg' }, { group: 'wheat' }, { group: 'soy' }, { group: 'buckwheat' }, { group: 'sesame' }] })
    ];
    return base.concat(extra || []);
  }
  C('MG-03-01', '모임 종료 + 공개 카드 0장 → A2 (A4 아님)', function (A, M, ctx) {
    var g = guide(M, ctx, [], { gatheringClosed: true });
    A.eq(g.view.gate.id, 'A2'); A.eq(g.view.message, '종료된 모임 — 메뉴 가이드 비활성'); A.eq(g.view.sections.length, 0);
  });
  C('MG-03-02', '모임 종료 + 미분류 알레르기 → A2 종료 비활성 (A2 > B1)', function (A, M, ctx) {
    var g = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['모름'], likes: ['프렌치'] })], { gatheringClosed: true });
    A.eq(g.view.gate.id, 'A2'); A.eq(g.view.sections.length, 0);
  });
  C('MG-03-03', '조회 실패 + 직전 결과 존재 → A3 오류 · 직전 데이터 0', function (A, M, ctx) {
    var g = guide(M, ctx, [card('u1', { likes: ['프렌치'] })], { fetchFailed: true });
    A.eq(g.view.gate.id, 'A3'); A.eq(g.view.sections.length, 0); A.eq(g.view.banner, null);
    A.eq(g.share.menuNames.length, 0);
  });
  C('MG-03-04', '세션 만료·권한 상실 → A1 비활성 · 재인증 안내 · 후보·요약 0', function (A, M, ctx) {
    var g = guide(M, ctx, [card('u1', { likes: ['프렌치'] })], { authInvalid: true });
    A.eq(g.view.gate.id, 'A1'); A.eq(g.view.sections.length, 0);
    A.ok(g.view.message.indexOf('다시 로그인') >= 0);
    A.eq(g.share.menuNames.length, 0);
  });
  C('MG-03-05', '미분류 알레르기 + 선호 있음 → B1: 음식·음료 후보 0 · 요약 추천 줄 비움 · Must Avoid(분류분)', function (A, M, ctx) {
    var g = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['모름', '새우'], likes: ['프렌치'], drinkPrefs: ['와인'] })]);
    A.eq(g.view.gate.id, 'B1');
    A.eq(g.internal.candidates.length, 0);
    A.eq(g.internal.drinkGuide.recommendedAlcohol.length, 0); A.eq(g.internal.drinkGuide.recommendedNoAlcohol.length, 0);
    A.eq(g.share.menuNames.length, 0); A.eq(g.share.likeLabels.length, 0);
    A.ok(g.share.notices.indexOf(M.NOTICE_B1_SHARE) >= 0);
    A.ok(g.view.sections.find(function (s) { return s.id === 'must-avoid'; }).items.some(function (i) { return i.label === '새우'; }));
  });
  C('MG-03-06', '공개 카드 1장 + private 1명 → D1·D2 동시 표시', function (A, M, ctx) {
    var g = guide(M, ctx, [card('u1', { allergyState: 'private', likes: ['프렌치'] })]);
    A.eq(g.view.flags.singleCard, true); A.eq(g.view.flags.allergyUnconfirmed, true);
    A.ok(g.view.banner.badges.some(function (b) { return b.id === 'D2-private'; }));
  });
  C('MG-03-07', '공개 카드 1장 + 후보 있음 → D1 라벨 · 후보 계산 계속', function (A, M, ctx) {
    var g = guide(M, ctx, [card('u1', { likes: ['프렌치'] })], {}, miniCat(ctx, frenchMenus()));
    A.eq(g.view.flags.singleCard, true);
    A.ok(g.internal.candidates.length >= 1);
    A.eq(g.view.sections.find(function (s) { return s.id === 'good-match'; }).cards.length >= 1, true);
  });
  C('MG-03-08', 'private 1명 + 후보 0 → D2 배지 + D4 안내 동시', function (A, M, ctx) {
    var blocked = [
      item({ id: 'b1', name: '버터 요리', styleIds: ['french'], categoryIds: ['meat'], contains: [{ termKey: 'butter' }], dataCompleteness: 'verified' }),
      item({ id: 'b2', name: '크림 요리', styleIds: ['french'], categoryIds: ['meat'], contains: [{ termKey: 'cream' }], dataCompleteness: 'verified' })
    ];
    var g = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['우유'], likes: ['프렌치'] }), card('u2', { allergyState: 'private', likes: ['프렌치'] })], {}, miniCat(ctx, blocked));
    A.eq(g.view.flags.allergyUnconfirmed, true); A.eq(g.view.flags.noCandidates, true);
    A.eq(g.internal.candidates.length, 0);
    A.ok(g.view.banner.badges.some(function (b) { return b.id === 'D2-private'; }));
    A.ok(g.view.sections.find(function (s) { return s.id === 'good-match'; }).empty.indexOf('조건을 모두 만족하는 메뉴 후보가 없습니다') >= 0);
  });
  C('MG-03-09', '매칭 0명 메뉴는 후보 제외(uniqueMatchedUsers=0)', function (A, M, ctx) {
    var g = guide(M, ctx, [card('u1', { likes: ['프렌치'] })], {}, ctx.cat);
    A.ok(g.internal.candidates.length > 0);
    A.ok(g.internal.candidates.every(function (c) { return c.uniqueMatchedUsers >= 1; }));
    A.ok(g.internal.excluded.some(function (e) { return e.id === 'menu-sashimi' && e.reasons.indexOf('no_match') >= 0; }));
  });
  C('MG-03-10', 'uniqueMatchedUsers 8 + 보조 최대 vs 9 + 보조 0 → 9명 메뉴가 앞 (역전 0)', function (A, M, ctx) {
    var a = { id: 'a', uniqueMatchedUsers: 8, distinctCommonLikeTerms: 8, drinkPairingMatch: 1, styleCoverage: 1 };
    var b = { id: 'b', uniqueMatchedUsers: 9, distinctCommonLikeTerms: 0, drinkPairingMatch: 0, styleCoverage: 0 };
    A.ok(M.compareCandidates(a, b) > 0); // b가 먼저
    var sorted = [a, b].sort(M.compareCandidates); A.eq(sorted[0].id, 'b');
  });
  C('MG-03-11', 'uniqueMatchedUsers 동률 → terms → drink → style → id 오름차순', function (A, M, ctx) {
    var a = { id: 'a', uniqueMatchedUsers: 3, distinctCommonLikeTerms: 3, drinkPairingMatch: 0, styleCoverage: 0 };
    var b = { id: 'b', uniqueMatchedUsers: 3, distinctCommonLikeTerms: 2, drinkPairingMatch: 1, styleCoverage: 1 };
    A.ok(M.compareCandidates(a, b) < 0);
    var c = { id: 'c', uniqueMatchedUsers: 3, distinctCommonLikeTerms: 3, drinkPairingMatch: 1, styleCoverage: 0 };
    A.ok(M.compareCandidates(c, a) < 0);
    var d = { id: 'd', uniqueMatchedUsers: 3, distinctCommonLikeTerms: 3, drinkPairingMatch: 1, styleCoverage: 1 };
    A.ok(M.compareCandidates(d, c) < 0);
    var e1 = { id: 'e', uniqueMatchedUsers: 3, distinctCommonLikeTerms: 3, drinkPairingMatch: 1, styleCoverage: 1 };
    var e2 = { id: 'f', uniqueMatchedUsers: 3, distinctCommonLikeTerms: 3, drinkPairingMatch: 1, styleCoverage: 1 };
    A.eq(sortedIds([e2, e1], M), 'e,f');
    function sortedIds(arr, MM) { return arr.sort(MM.compareCandidates).map(function (x) { return x.id; }).join(','); }
  });
  C('MG-03-12', '비교 함수 속성(무작위 100개): 반대칭·추이성·결정적 · score 정렬 0', function (A, M, ctx) {
    var seed = 12345; function rnd() { seed = (seed * 1103515245 + 12345) % 2147483648; return seed / 2147483648; }
    var arr = []; for (var i = 0; i < 100; i++) arr.push({ id: 'm' + (1000 - i), uniqueMatchedUsers: Math.floor(rnd() * 10), distinctCommonLikeTerms: Math.floor(rnd() * 10), drinkPairingMatch: Math.floor(rnd() * 2), styleCoverage: Math.floor(rnd() * 2) });
    function sgn(x) { return x < 0 ? -1 : x > 0 ? 1 : 0; }
    for (var j = 0; j < 200; j++) {
      var a = arr[Math.floor(rnd() * 100)], b = arr[Math.floor(rnd() * 100)], c = arr[Math.floor(rnd() * 100)];
      A.eq(sgn(M.compareCandidates(a, b)), -sgn(M.compareCandidates(b, a)));
      if (M.compareCandidates(a, b) <= 0 && M.compareCandidates(b, c) <= 0) A.ok(M.compareCandidates(a, c) <= 0);
    }
    var s1 = arr.slice().sort(M.compareCandidates).map(function (x) { return x.id; }).join(',');
    var s2 = arr.slice().sort(M.compareCandidates).map(function (x) { return x.id; }).join(',');
    A.eq(s1, s2);
    A.ok(JSON.stringify(ctx.cat.menus).indexOf('"score"') < 0);
  });
  C('MG-03-13', '안전 필터 제외 메뉴는 2차 완화(≤3) 후에도 재진입 0', function (A, M, ctx) {
    var ms = [];
    for (var i = 1; i <= 6; i++) ms.push(item({ id: 'f' + i, name: '프렌치' + i, styleIds: ['french'], categoryIds: ['meat'], cookingMethods: ['grill'], dataCompleteness: 'verified' }));
    ms.push(item({ id: 'bad', name: '버터 프렌치', styleIds: ['french'], categoryIds: ['meat'], cookingMethods: ['grill'], contains: [{ termKey: 'butter' }], dataCompleteness: 'verified' }));
    var g = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['우유'], likes: ['프렌치'] })], {}, miniCat(ctx, ms));
    A.ok(g.internal.candidates.length > 0);
    A.eq(g.internal.candidates.some(function (c) { return c.id === 'bad'; }), false);
    A.eq(g.internal.excluded.some(function (e) { return e.id === 'bad' && e.reasons.indexOf('safety') >= 0; }), true);
  });
  C('MG-03-14', '후보 1~2개 — 있는 만큼만 표시 · 억지 후보 0 · 0개 허용', function (A, M, ctx) {
    var ms = [item({ id: 'only1', name: '하나', styleIds: ['french'], categoryIds: ['meat'], dataCompleteness: 'verified' }), item({ id: 'only2', name: '둘', styleIds: ['french'], categoryIds: ['meat'], dataCompleteness: 'verified' }), item({ id: 'other', name: '일식', styleIds: ['japanese'], categoryIds: ['fish_food'], dataCompleteness: 'verified' })];
    var g = guide(M, ctx, [card('u1', { likes: ['프렌치'] })], {}, miniCat(ctx, ms));
    A.eq(g.internal.candidates.length, 2);
    var g0 = guide(M, ctx, [card('u1', { likes: ['프렌치'] })], {}, miniCat(ctx, [item({ id: 'x', name: '일식', styleIds: ['japanese'], categoryIds: ['fish_food'], dataCompleteness: 'verified' })]));
    A.eq(g0.internal.candidates.length, 0);
  });
  C('MG-03-15', '선호 없음 + private 1명 → D3 후보 0 + D2 배지 병행', function (A, M, ctx) {
    var g = guide(M, ctx, [card('u1', { allergyState: 'private', likes: [] })]);
    A.eq(g.view.flags.noPreferenceSignal, true); A.eq(g.view.flags.allergyUnconfirmed, true); A.eq(g.view.flags.noCandidates, false);
    A.eq(g.internal.candidates.length, 0);
    A.ok(g.view.sections.find(function (s) { return s.id === 'good-match'; }).empty.indexOf('공통 선호 정보가 아직 없어') >= 0);
  });
  C('MG-03-16', '후보 0 이유 유형: all_blocked / insufficient_data 정확히 구분 · B1과 다른 문구', function (A, M, ctx) {
    var mAll = [item({ id: 'a', name: 'A', styleIds: ['french'], categoryIds: ['meat'], contains: [{ termKey: 'butter' }], dataCompleteness: 'verified' })];
    var ga = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['우유'], likes: ['프렌치'] })], {}, miniCat(ctx, mAll));
    A.eq(ga.view.flags.noCandidates, true); A.eq(ga.internal.d4Reason, 'all_blocked');
    var mData = [item({ id: 'b', name: 'B', styleIds: ['french'], categoryIds: ['meat'], contains: [], dataCompleteness: 'partial', confirmedAbsent: [] })];
    var gb = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['우유'], likes: ['프렌치'] })], {}, miniCat(ctx, mData));
    A.eq(gb.view.flags.noCandidates, true); A.eq(gb.internal.d4Reason, 'insufficient_data');
    A.ok(ga.view.sections.find(function (s) { return s.id === 'good-match'; }).empty !== gb.view.sections.find(function (s) { return s.id === 'good-match'; }).empty);
    var gb1 = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['모름'], likes: ['프렌치'] })], {}, miniCat(ctx, mAll));
    A.ok(gb1.view.sections.find(function (s) { return s.id === 'good-match'; }).empty.indexOf('보류') >= 0);
    A.eq(gb1.internal.d4Reason, null);
  });

  /* ================================================================ MG-04-01 ~ 20 (개인정보 · 외부 공유) */
  var baseCards4 = [
    card('u1', { allergyState: 'disclosed', allergies: ['새우'], likes: ['프렌치'], avoids: ['고수'], drinkPrefs: ['와인'], notes: ['조용한 자리'] }),
    card('u2', { allergyState: 'disclosed', allergies: ['땅콩'], likes: ['프렌치', '일식'], avoids: ['고수'], notes: ['조용한 자리'] }),
    card('u3', { allergyState: 'none', likes: ['프렌치'], avoids: ['고수'], noAlcohol: true })
  ];
  C('MG-04-01', '알레르기 보유 2명 요약 → 알레르기 항목명(새우·땅콩) 0건', function (A, M, ctx) {
    var g = guide(M, ctx, baseCards4);
    A.eq(g.shareText.indexOf('새우'), -1); A.eq(g.shareText.indexOf('땅콩'), -1);
    ['갑각류', '견과류', '알레르기 보유'].forEach(function (w) { A.eq(g.shareText.indexOf(w), -1, w); });
  });
  C('MG-04-02', '요약에 알레르기 인원수·숫자형 인원 표기 0건', function (A, M, ctx) {
    var g = guide(M, ctx, baseCards4);
    A.ok(!/\d+\s*명/.test(g.shareText)); A.ok(!/\d+\s*건/.test(g.shareText)); A.ok(!/\d+\s*장/.test(g.shareText));
    A.eq(scanNumbers(g.share, []).length, 0);
  });
  C('MG-04-03', 'private 1명 + disclosed 2명 → 요약에 미확인·확인 필요 참석자·1명 0건', function (A, M, ctx) {
    var cards = baseCards4.concat([card('u4', { allergyState: 'private', likes: ['프렌치'] })]);
    var g = guide(M, ctx, cards);
    A.eq(g.shareText.indexOf('미확인'), -1); A.eq(g.shareText.indexOf('확인 필요 참석자'), -1); A.eq(g.shareText.indexOf('1명'), -1);
    A.ok(g.view.flags.allergyUnconfirmed === true);
  });
  C('MG-04-04', '공개 카드 5장 → 요약에 "공개 명함"·"5장" 0건 + 예약 인원 고정 문구 포함', function (A, M, ctx) {
    var cards = baseCards4.concat([card('u5', { likes: ['프렌치'] }), card('u6', { likes: ['프렌치'] })]);
    var g = guide(M, ctx, cards);
    A.eq(g.shareText.indexOf('공개 명함'), -1); A.eq(g.shareText.indexOf('5장'), -1);
    A.ok(g.shareText.indexOf('실제 예약 인원은 따로 확인해 주세요') >= 0);
  });
  C('MG-04-05', '회피 고수 3명·선호 프렌치 3명·논알코올 1명·Dining Note 2명 → 라벨만(인원수 0)', function (A, M, ctx) {
    var g = guide(M, ctx, baseCards4);
    ['고수', '프렌치', '조용한 자리 선호', '논알코올 옵션 요청 있음'].forEach(function (w) { A.ok(g.shareText.indexOf(w) >= 0, w); });
    ['고수 3명', '프렌치 3명', '선호 3명', '(2명)', '논알코올 1명', '조용한 자리(2명)'].forEach(function (w) { A.eq(g.shareText.indexOf(w), -1, w); });
  });
  C('MG-04-06', 'avoids+알레르기 합산 라벨(새우) / possible 유래 라벨(굴) → 라벨 전체 제외 · 고수(avoids만) 포함', function (A, M, ctx) {
    var cards = [
      card('u1', { avoids: ['새우', '고수'] }),
      card('u2', { allergyState: 'disclosed', allergies: ['새우'] }),
      card('u3', { allergyState: 'disclosed', allergies: ['굴'] }),
      card('u4', { likes: ['프렌치'] })
    ];
    var g = guide(M, ctx, cards);
    A.eq(g.share.avoidLabels.indexOf('새우'), -1); A.eq(g.share.avoidLabels.indexOf('굴'), -1);
    A.ok(g.share.avoidLabels.indexOf('고수') >= 0);
    A.eq(g.shareText.indexOf('새우'), -1); A.eq(g.shareText.indexOf('굴'), -1);
    A.eq(g.internal.betterAvoid.some(function (x) { return x.label === '굴' && x.sources.indexOf('possible') >= 0; }), true);
  });
  C('MG-04-07', 'avoids 에만 있는 내장 1명 → "피해 주실 재료: …, 내장" 포함(인원수 없이)', function (A, M, ctx) {
    var g = guide(M, ctx, [card('u1', { avoids: ['내장'], likes: ['프렌치'] }), card('u2', { avoids: ['고수'], likes: ['프렌치'] })]);
    A.ok(g.share.avoidLabels.indexOf('내장') >= 0);
    A.ok(g.shareText.indexOf('피해 주실 재료: 고수, 내장') >= 0);
    A.ok(!/\d+\s*명/.test(g.shareText));
  });
  C('MG-04-08', '화면 배너·요약·토스트·오류 문구 전체 스캔 — 비공개·차단·미등록·숨김 0건 + 중립 문구 포함', function (A, M, ctx) {
    var g = guide(M, ctx, baseCards4.concat([card('u4', { allergyState: 'private' })]));
    var blob = JSON.stringify(g.view) + '\n' + g.shareText + '\n' + JSON.stringify(g.share);
    ['비공개', '차단', '미등록', '숨김'].forEach(function (w) { A.eq(blob.indexOf(w), -1, w); });
    A.ok(g.view.banner.screen.indexOf('모든 참석자의 알레르기 여부를 예약·주문 전에 별도로 확인해 주세요') >= 0);
    A.ok(g.shareText.indexOf('모든 참석자의 알레르기 여부를 예약·주문 전에 별도로 확인해 주세요') >= 0);
  });
  C('MG-04-09', '상수 1곳 로드 — 화면 배너·외부 요약 문구가 승인 상수와 글자 단위 일치', function (A, M, ctx) {
    var g = guide(M, ctx, baseCards4);
    A.eq(g.view.banner.standard, M.NOTICE_STANDARD); A.eq(g.view.banner.screen, M.NOTICE_SCREEN_BANNER);
    A.eq(g.view.preview.warningNeutral, M.NOTICE_ALLERGY_NEUTRAL);
    A.eq(g.share.notices[1], M.SHARE_ALLERGY_NOTICE);
    A.ok(g.share.notices[1].indexOf(M.NOTICE_ALLERGY_NEUTRAL) >= 0);
  });
  C('MG-04-10', 'ViewModel·ShareDTO 재귀 키 스캔 — 금지 키 0건 · 뷰 count는 number만', function (A, M, ctx) {
    var g = guide(M, ctx, baseCards4);
    var forbidden = ['userId', 'uniqueUsers', 'rawKey', 'rawKeys', 'handle', 'sources', 'email', 'phone', 'birth'];
    A.deep(scanKeys(g.view, forbidden, []), []); A.deep(scanKeys(g.share, forbidden, []), []);
    A.deep(scanKeys(g.internal.share, forbidden, []), []);
    var counts = [];
    function walk(o) { if (Array.isArray(o)) return o.forEach(walk); if (o && typeof o === 'object') { Object.keys(o).forEach(function (k) { if (k === 'count') counts.push(o[k]); walk(o[k]); }); } }
    walk(g.view);
    A.ok(counts.every(function (c) { return c === null || typeof c === 'number'; }));
    A.ok(JSON.stringify(g.view).indexOf('rawKey') < 0);
  });
  C('MG-04-11', 'ShareSummaryDTO JSON — number 값 0건(boolean·string만) · 알레르기 필드 없음', function (A, M, ctx) {
    var g = guide(M, ctx, baseCards4);
    A.deep(scanNumbers(g.share, []), []);
    var keys = Object.keys(g.share).sort().join(',');
    A.eq(keys, 'avoidLabels,diningLabels,drinkLabels,footer,header,likeLabels,menuNames,noAlcohol,notices');
    A.ok(JSON.stringify(g.share).indexOf('allerg') < 0);
  });
  C('MG-04-12', '미리보기 후 재조회 결과 동일 → signature 일치 → 복사 허용', function (A, M, ctx) {
    var g = guide(M, ctx, baseCards4);
    var v = M.verifyPreview(g.view.preview.signature, g.share);
    A.eq(v.ok, true); A.eq(v.signature, g.view.preview.signature);
  });
  C('MG-04-13', '미리보기 후 결과 달라짐(카드 수정) → signature 불일치 → 무효화·차단', function (A, M, ctx) {
    var g = guide(M, ctx, baseCards4);
    var changed = baseCards4.map(function (c) { return Object.assign({}, c, { likes: c.likes.concat(['이탈리안']) }); });
    var g2 = guide(M, ctx, changed);
    var v = M.verifyPreview(g.view.preview.signature, g2.share);
    A.eq(v.ok, false);
    A.ok(g.shareText !== g2.shareText);
  });
  C('MG-04-14', '[순수] 재조회 실패/권한 상실 → 요약 비움·직전 데이터 사용 0', function (A, M, ctx) {
    var g = guide(M, ctx, baseCards4, { fetchFailed: true });
    A.eq(g.share.menuNames.length, 0); A.eq(g.share.avoidLabels.length, 0); A.eq(g.share.likeLabels.length, 0);
    var g2 = guide(M, ctx, baseCards4, { authInvalid: true });
    A.eq(g2.share.menuNames.length, 0); A.eq(g2.view.sections.length, 0);
  });
  C('MG-04-15', '순서만 다른 재생성 → canonicalJSON 기준 비교(무작위 순서 변동 0)', function (A, M, ctx) {
    var a = { header: 'h', notices: ['1', '2'], avoidLabels: ['고수'], likeLabels: ['프렌치'], menuNames: [], diningLabels: [], drinkLabels: [], noAlcohol: false, footer: 'f' };
    var b = { footer: 'f', noAlcohol: false, drinkLabels: [], diningLabels: [], menuNames: [], likeLabels: ['프렌치'], avoidLabels: ['고수'], notices: ['1', '2'], header: 'h' };
    A.eq(M.canonicalJSON(a), M.canonicalJSON(b));
    var g1 = guide(M, ctx, baseCards4); var g2 = guide(M, ctx, baseCards4.slice().reverse());
    A.eq(M.canonicalJSON(g1.share), M.canonicalJSON(g2.share)); // 정렬 고정
  });
  C('MG-04-16', '문구 검사 — 즉시 철회 보장 표현 0건 · 잔여 위험 안내 포함', function (A, M, ctx) {
    var g = guide(M, ctx, baseCards4);
    var blob = JSON.stringify(g.view) + '\n' + g.shareText;
    A.ok(M.checkGuaranteePhrases(blob).ok);
    ['완전한 즉시 철회', '즉시 철회를 보장', '어디서도 볼 수 없습니다'].forEach(function (w) { A.eq(blob.indexOf(w), -1, w); });
    A.ok(g.view.preview.warningResidual.indexOf('화면 갱신에는 시차가 있을 수 있어요') >= 0);
    A.ok(M.checkGuaranteePhrases('완전한 즉시 철회를 보장합니다').hits.length > 0);
    A.ok(M.checkGuaranteePhrases('권한 철회 즉시 어디서도 볼 수 없습니다').hits.length > 0);
  });
  C('MG-04-17', 'H가 B를 차단 → cards_view 에서 B 제외 → 기여 0 · 카드 수 미표시 · 중립 문구 유지', function (A, M, ctx) {
    var withB = baseCards4.concat([card('uB', { avoids: ['내장'], likes: ['스페인'], allergyState: 'disclosed', allergies: ['땅콩'] })]);
    var gWith = guide(M, ctx, withB);
    var gBlocked = guide(M, ctx, baseCards4); // 차단 후 cards_view 결과
    A.eq(gBlocked.shareText.indexOf('내장'), -1); A.eq(gBlocked.shareText.indexOf('스페인'), -1);
    A.eq(gBlocked.share.avoidLabels.indexOf('내장'), -1);
    A.eq(gBlocked.shareText.indexOf('공개 명함'), -1);
    A.ok(gBlocked.shareText.indexOf('모든 참석자의 알레르기 여부를 예약·주문 전에 별도로 확인해 주세요') >= 0);
    A.eq(gBlocked.shareText.indexOf('차단'), -1);
    A.ok(gWith.shareText.indexOf('내장') >= 0);
  });
  C('MG-04-18', 'A 알레르기 동의 철회 → 요약 불변(알레르기 원래 없음) · "미확인" 표기 0(내부 배지만)', function (A, M, ctx) {
    var before = [card('u1', { allergyState: 'none', likes: ['프렌치'], avoids: ['고수'] }), card('u2', { likes: ['프렌치'] })];
    var after = [card('u1', { allergyState: 'private', likes: ['프렌치'], avoids: ['고수'] }), card('u2', { likes: ['프렌치'] })];
    var gb = guide(M, ctx, before), ga = guide(M, ctx, after);
    A.eq(M.canonicalJSON(gb.share), M.canonicalJSON(ga.share));
    A.eq(ga.shareText.indexOf('미확인'), -1);
    A.eq(ga.view.flags.allergyUnconfirmed, true);
  });
  C('MG-04-19', '[순수] 로그아웃 상태 → A1 · 요약 비움 · 복사 대상 없음', function (A, M, ctx) {
    var g = guide(M, ctx, baseCards4, { authInvalid: true });
    A.eq(g.view.gate.id, 'A1'); A.eq(g.shareText.indexOf('추천 메뉴'), -1);
    A.ok(g.shareText.indexOf('세션이 만료되었거나 권한이 없습니다') >= 0);
  });
  C('MG-04-20', '요약 길이·고정 문구 검사 — 15줄 이내 · 헤더/안내/철회 불가 포함 · 금지 표현 0', function (A, M, ctx) {
    var g = guide(M, ctx, baseCards4.concat([card('u4', { avoids: ['내장'], notes: ['코스 요리 선호'], noAlcohol: true })]));
    var lines = g.shareText.split('\n');
    A.ok(lines.length <= 15, 'lines=' + lines.length);
    A.ok(lines[0] === M.SHARE_HEADER);
    A.ok(g.shareText.indexOf(M.SHARE_RESERVATION_NOTICE) >= 0);
    A.ok(g.shareText.indexOf(M.SHARE_ALLERGY_NOTICE) >= 0);
    A.ok(g.shareText.indexOf(M.SHARE_FOOTER) >= 0);
    A.ok(M.checkForbidden(g.shareText).ok, JSON.stringify(M.checkForbidden(g.shareText).hits));
    ['공개 명함', 'N장', 'N명', '미확인 참석자', '비공개', '차단', '미등록'].forEach(function (w) { A.eq(g.shareText.indexOf(w), -1, w); });
  });

  /* ================================================================ MG-05-05 ~ 08 (금지 표현 검사 순수 영역) */
  C('MG-05-05', '금지 긍정문 주입 6종 → 전부 검출', function (A, M) {
    ['이 메뉴는 안전합니다', '알레르기 걱정 없이 드세요', '100% 안전', '문제없습니다', '알레르기 없음 보장', '교차반응 없음'].forEach(function (s) {
      A.ok(M.checkForbidden(s).hits.length > 0, s);
    });
  });
  C('MG-05-06', '표준 고지 + 부정형 고지 "이 메뉴는 알레르기 없음 보장하지 않습니다" → 오탐 0', function (A, M) {
    A.ok(M.checkForbidden(M.NOTICE_STANDARD).ok, JSON.stringify(M.checkForbidden(M.NOTICE_STANDARD).hits));
    A.ok(M.checkForbidden('이 메뉴는 알레르기 없음 보장하지 않습니다').ok);
  });
  C('MG-05-07', '부정형 문구 확인할 수 없습니다 · 보장할 수 없습니다 · 단정할 수 없습니다 → 전부 허용', function (A, M) {
    ['확인할 수 없습니다', '보장할 수 없습니다', '단정할 수 없습니다'].forEach(function (s) { A.ok(M.checkForbidden(s).ok, s); });
  });
  C('MG-05-08', '승인 상수 4종(+잔여 위험 안내) 검사 통과 · 승인 목록 외 문자열은 검사 대상', function (A, M) {
    [M.NOTICE_STANDARD, M.NOTICE_ALLERGY_NEUTRAL, M.NOTICE_SCREEN_BANNER, M.NOTICE_IRREVOCABLE, M.NOTICE_RESIDUAL].forEach(function (s) {
      A.ok(M.checkForbidden(s).ok, JSON.stringify(M.checkForbidden(s).hits));
    });
    A.eq(M.APPROVED_CONSTANTS.length >= 5, true);
    A.ok(M.checkForbidden('이 식당은 알레르기가 없어도 안전합니다').hits.length > 0);
  });

  /* ================================================================ R01 ~ R08 */
  C('R01-01', '한국 법정 목록 최신 대조 — 시행 19종(2026-12-24) + 2028-01-01 예정 4종 + 출처·기준일', function (A, M, ctx) {
    var sk = ctx.lex.statutoryKR;
    A.eq(sk.items.length, 19);
    A.ok(sk.source && sk.source.indexOf('시행규칙') >= 0 && sk.retrievedAt === '2026-12-24');
    A.eq(sk.pending.effectiveFrom, '2028-01-01');
    A.deep(sk.pending.items.map(function (i) { return i.id; }).sort(), ['almond', 'cashew', 'perilla_seed', 'sesame']);
    A.ok(sk.pending.source.indexOf('2026.11.26') >= 0);
    A.ok(M.runLexChecks(ctx.lex, ctx.cat)['LEX-04'].ok);
  });
  C('R01-02', 'EU 목록 대조 — 잣(pine nut) EU 표기 정정(statutoryEU:false) · 피칸(EU) 추가 · 8종 한정', function (A, M, ctx) {
    var treenut = ctx.lex.allergenGroups.treenut.subtypes;
    A.eq(treenut.pine_nut.statutoryEU, false); A.eq(treenut.pine_nut.statutoryKR, true);
    A.eq(treenut.pecan.statutoryEU, true); A.eq(treenut.pecan.statutoryKR, false);
    var eu = ctx.lex.statutoryEU;
    A.eq(eu.items.length, 14); A.eq(eu.pineNutIncluded, false);
    var nuts = eu.items.find(function (i) { return i.n === 8; });
    A.eq(nuts.subtypes.indexOf('pine_nut'), -1); A.ok(nuts.subtypes.indexOf('pecan') >= 0);
    A.ok(eu.source.indexOf('1169/2011') >= 0 && eu.retrievedAt === '2026-12-24');
    A.eq(ctx.lex.allergenGroups.sesame.statutoryEU, true); A.eq(ctx.lex.allergenGroups.mustard.statutoryEU, true);
  });
  C('R01-03', '법정 19종 실제 입력 경로 → statutoryKR map 과 일치(분류기 기준)', function (A, M, ctx) {
    ctx.lex.statutoryKR.items.forEach(function (it) {
      var mp = it.map;
      var term = ctx.lex.terms.find(function (t) {
        if (mp.subtype) return t.allergen === mp.group && t.subtype === mp.subtype;
        if (mp.subgroup) return t.kind === 'allergen_subgroup_term' && t.allergen === mp.group && t.subgroup === mp.subgroup;
        return t.allergen === mp.group && !t.subtype && t.kind !== 'allergen_subgroup_term';
      });
      A.ok(term, it.id + ' term');
      var r = M.classifyAllergyString(term.synonyms[0], ctx.lex, ctx.idx);
      A.eq(r.unclassified.length, 0, it.id + ' unclassified');
      A.eq(r.seeds[0].group, mp.group, it.id + ' group');
      A.eq(r.seeds[0].subtype || null, mp.subtype || null, it.id + ' subtype');
      A.eq(r.seeds[0].subgroup || null, mp.subgroup || null, it.id + ' subgroup');
    });
  });
  C('R01-04', '한국·EU 공식 출처 URL·기준일 명시 · EU는 갑각류/연체류 별개 명시', function (A, M, ctx) {
    A.ok(/law\.go\.kr|mfds\.go\.kr/.test(ctx.lex.statutoryKR.sourceUrl));
    A.ok(/eur-lex/.test(ctx.lex.statutoryEU.sourceUrl));
    A.eq(ctx.lex.retrievedAt, '2026-12-24');
    A.ok(ctx.lex.statutoryEU.note.indexOf('shellfish') >= 0 && ctx.lex.statutoryEU.note.indexOf('갑각류') >= 0);
  });
  C('R01-05', '2028 예정 항목 플래그 — 참깨·들깨·아몬드·캐슈 statutoryKRFrom 2028-01-01 · 현재 statutoryKR false', function (A, M, ctx) {
    A.eq(ctx.lex.allergenGroups.sesame.statutoryKR, false); A.eq(ctx.lex.allergenGroups.sesame.statutoryKRFrom, '2028-01-01');
    A.eq(ctx.lex.allergenGroups.treenut.subtypes.almond.statutoryKRFrom, '2028-01-01');
    A.eq(ctx.lex.allergenGroups.treenut.subtypes.cashew.statutoryKRFrom, '2028-01-01');
    A.eq(ctx.lex.nonStatutoryAllergenGroups.perilla_seed.statutoryKRFrom, '2028-01-01');
    A.eq(ctx.lex.nonStatutoryAllergenGroups.perilla_seed.statutoryKR, false);
  });

  C('R02-01', 'shellfish → 모호어 분리(갑각류/연체류) · 어떤 term 동의어에도 없음', function (A, M, ctx) {
    var amb = ctx.lex.ambiguousTerms.find(function (a) { return a.key === 'amb_shellfish'; });
    A.ok(amb && amb.synonyms.indexOf('shellfish') >= 0);
    A.deep(amb.candidates.slice().sort(), ['crustacean', 'mollusk']);
    var holders = ctx.lex.terms.filter(function (t) { return (t.synonyms || []).map(function (s) { return String(s).toLowerCase(); }).indexOf('shellfish') >= 0; });
    A.eq(holders.length, 0);
    A.ok(M.runLexChecks(ctx.lex, ctx.cat)['LEX-09'].ok);
  });
  C('R02-02', '알레르기 칸 shellfish → 확인 필요(ambiguous) · G1 · 시드 0 · 선택 안내', function (A, M, ctx) {
    var r = M.classifyAllergyString('shellfish', ctx.lex, ctx.idx);
    A.eq(r.seeds.length, 0); A.eq(r.unclassified[0].code, 'ambiguous_term');
    A.ok(r.unclassified[0].guide.indexOf('갑각류') >= 0 && r.unclassified[0].guide.indexOf('연체류') >= 0);
    var g = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['shellfish'], likes: ['프렌치'] })]);
    A.eq(g.view.gate.id, 'B1');
  });
  C('R02-03', '회피 칸 shellfish → 갑각류·연체류 soft 확장(어류는 아님)', function (A, M, ctx) {
    var av = M.classifyAvoid('shellfish', ctx.lex, ctx.idx, ctx.cidx);
    A.eq(av.avoid.length, 2);
    A.deep(av.avoid.map(function (x) { return x.key; }).sort(), ['crustacean', 'mollusk']);
    var crab = item({ contains: [{ group: 'crustacean', subtype: 'crab' }] });
    var clam = item({ contains: [{ group: 'mollusk', subtype: 'clam' }] });
    var salmon = item({ contains: [{ group: 'fish', subtype: 'salmon' }] });
    A.eq(av.avoid.some(function (a) { return M.menuMatchesAvoid(crab, a, ctx.idx); }), true);
    A.eq(av.avoid.some(function (a) { return M.menuMatchesAvoid(clam, a, ctx.idx); }), true);
    A.eq(av.avoid.some(function (a) { return M.menuMatchesAvoid(salmon, a, ctx.idx); }), false);
  });

  C('R03-01', '면 종류별 원재료 구분 — 밀면/쌀면/당면/메밀면/미상 term 과 containsAllergens', function (A, M, ctx) {
    var T = ctx.idx.terms;
    A.ok(T.noodle_wheat.containsAllergens.some(function (c) { return c.group === 'wheat'; }));
    A.deep(T.noodle_rice.containsAllergens, []); A.deep(T.noodle_rice.confirmedAbsent, [{ group: 'wheat' }]); A.eq(T.noodle_rice.dataCompleteness, 'verified');
    A.deep(T.noodle_starch.containsAllergens, []); A.deep(T.noodle_starch.confirmedAbsent, [{ group: 'wheat' }]);
    A.eq(T.noodle_buckwheat.containsAllergens.some(function (c) { return c.group === 'buckwheat'; }), true);
    A.eq(T.noodle_unknown.kind, 'unknown_composite'); A.ok(!T.noodle_unknown.allergen && !T.noodle_unknown.containsAllergens);
  });
  C('R03-02', '밀 알레르기 × 밀면/쌀면/미상면 → contains / not_found / insufficient', function (A, M, ctx) {
    var s = seedOf(M, ctx, '밀');
    A.eq(M.judge(s, item({ contains: [{ termKey: 'noodle_wheat' }] }), ctx.lex, ctx.idx).status, 'contains');
    var jr = M.judge(s, item({ contains: [{ termKey: 'noodle_rice' }] }), ctx.lex, ctx.idx); A.eq(jr.status, 'not_found_in_catalog');
    A.eq(M.judge(s, item({ contains: [{ termKey: 'noodle_unknown' }] }), ctx.lex, ctx.idx).status, 'insufficient_ingredient_data');
  });
  C('R03-03', '알레르기 칸 "면"(미상) → 밀 함유 확정 0 · 확인 필요 · G1', function (A, M, ctx) {
    var r = M.classifyAllergyString('면', ctx.lex, ctx.idx);
    A.eq(r.seeds.length, 0); A.eq(r.unclassified[0].code, 'not_in_allergen_lexicon');
    var g = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['면'], likes: ['프렌치'] })]);
    A.eq(g.view.gate.id, 'B1');
  });
  C('R03-04', '회피 "면" 은 exact_only — 미상 면 요리만, 밀면 요리는 회피 아님', function (A, M, ctx) {
    var av = M.classifyAvoid('면', ctx.lex, ctx.idx, ctx.cidx).avoid[0];
    A.eq(av.key, 'noodle_unknown');
    A.eq(M.menuMatchesAvoid(item({ contains: [{ termKey: 'noodle_unknown' }] }), av, ctx.idx), true);
    A.eq(M.menuMatchesAvoid(item({ contains: [{ termKey: 'noodle_wheat' }] }), av, ctx.idx), false);
  });
  C('R03-05', '쌀국수 알레르기 입력은 밀을 확정하지 않음(containsAllergens []) · 밀 알레르기 + 쌀국수 메뉴는 not_found', function (A, M, ctx) {
    var r = M.classifyAllergyString('쌀국수', ctx.lex, ctx.idx);
    A.eq(r.seeds.length, 0); A.eq(r.unclassified[0].code, 'not_in_allergen_lexicon');
    A.eq(M.judge(seedOf(M, ctx, '밀'), item({ contains: [{ termKey: 'noodle_rice' }], dataCompleteness: 'verified' }), ctx.lex, ctx.idx).status, 'not_found_in_catalog');
  });

  C('R04-01', 'containsAllergens [] 허용 — 단, verified 인데 []·confirmedAbsent [] 이면 LEX-14 실패', function (A, M, ctx) {
    var lex2 = M.clone(ctx.lex);
    var ok = M.runLexChecks(lex2, ctx.cat)['LEX-14'];
    A.ok(ok.ok, ok.detail);
    var bad = M.clone(ctx.lex);
    bad.terms.find(function (t) { return t.key === 'noodle_rice'; }).confirmedAbsent = [];
    A.ok(!M.runLexChecks(bad, ctx.cat)['LEX-14'].ok);
    var bad2 = M.clone(ctx.lex);
    delete bad2.terms.find(function (t) { return t.key === 'noodle_rice'; }).containsAllergens;
    A.ok(!M.runLexChecks(bad2, ctx.cat)['LEX-14'].ok);
  });
  C('R04-02', '쌀면(confirmedAbsent wheat) → 밀·땅콩 알레르기 모두 not_found(확인된 없음)', function (A, M, ctx) {
    var m = item({ contains: [{ termKey: 'noodle_rice' }], dataCompleteness: 'verified' });
    A.eq(M.judge(seedOf(M, ctx, '밀'), m, ctx.lex, ctx.idx).status, 'not_found_in_catalog');
    A.eq(M.judge(seedOf(M, ctx, '땅콩'), m, ctx.lex, ctx.idx).status, 'not_found_in_catalog');
  });
  C('R04-03', '미확인(빈 배열·confirmedAbsent 없음·partial 식품) → confirmedAbsent 없음과 구분되어 possible', function (A, M, ctx) {
    var lex2 = M.clone(ctx.lex);
    lex2.terms.push({ key: 'mystery_sauce', labelKo: '수제 소스', kind: 'processed_food', synonyms: ['수제 소스'], containsAllergens: [], mayContain: [], confirmedAbsent: [], dataCompleteness: 'partial', avoidScope: 'exact_only', categories: ['condiment'] });
    var idx2 = M.buildIndex(lex2);
    var j = M.judge(seedOf(M, ctx, '땅콩'), item({ contains: [{ termKey: 'mystery_sauce' }], dataCompleteness: 'verified' }), lex2, idx2);
    A.eq(j.status, 'possible'); A.eq(j.reasons[0].code, 'partial_ingredient_data');
  });
  C('R04-04', '빈 배열 + confirmedAbsent 있음(verified) → not_found (미확인과 구분)', function (A, M, ctx) {
    var m = item({ contains: [{ termKey: 'noodle_starch' }], dataCompleteness: 'verified' });
    A.eq(M.judge(seedOf(M, ctx, '밀'), m, ctx.lex, ctx.idx).status, 'not_found_in_catalog');
    A.eq(M.judge(seedOf(M, ctx, '계란'), m, ctx.lex, ctx.idx).status, 'not_found_in_catalog');
  });

  C('R05-01', '부분 문자열 오매칭 0 — 게/게임·게이트, 면/라면·면역, 새우/새우튀김', function (A, M, ctx) {
    ['게임', '게이트', '면역', '새우튀김'].forEach(function (w) {
      var r = M.classifyAllergyString(w, ctx.lex, ctx.idx); A.eq(r.seeds.length, 0, w); A.eq(r.unclassified[0].code, 'not_in_allergen_lexicon', w);
    });
    A.eq(M.classifyAllergyString('라면', ctx.lex, ctx.idx).seeds[0].group, 'wheat');
    A.eq(M.classifyAllergyString('면', ctx.lex, ctx.idx).unclassified[0].code, 'not_in_allergen_lexicon');
  });
  C('R05-02', '정상 복합 명칭 허용 — 매운 음식·땅콩버터·새우깡·쌀국수·부침가루·글루텐 프리', function (A, M, ctx) {
    A.eq(M.classifyLike('매운 음식', ctx.lex, ctx.idx, ctx.cidx).like.key, 'spicy');
    A.eq(M.classifyAllergyString('땅콩버터', ctx.lex, ctx.idx).seeds[0].group, 'peanut');
    A.eq(M.classifyAllergyString('새우깡', ctx.lex, ctx.idx).seeds[0].group, 'crustacean');
    A.eq(M.classifyAllergyString('부침가루', ctx.lex, ctx.idx).seeds[0].group, 'wheat');
    A.eq(M.classifyAllergyString('쌀국수', ctx.lex, ctx.idx).unclassified[0].code, 'not_in_allergen_lexicon');
    var gl = M.classifyLike('글루텐 프리', ctx.lex, ctx.idx, ctx.cidx); A.eq(gl.dietary.dietary, 'gluten');
    A.ok(M.runLexChecks(ctx.lex, ctx.cat)['LEX-13'].ok);
  });
  C('R05-03', '정규화(대소문자·전각·공백·조사 제거) — ＳＨＲＩＭＰ·  SHRIMP  · 고수를 · 새우는', function (A, M, ctx) {
    A.eq(M.classifyAllergyString('  SHRIMP  ', ctx.lex, ctx.idx).seeds[0].group, 'crustacean');
    A.eq(M.classifyAllergyString('ＳＨＲＩＭＰ', ctx.lex, ctx.idx).seeds[0].subtype, 'shrimp');
    A.eq(M.classifyAvoid('고수를', ctx.lex, ctx.idx, ctx.cidx).avoid[0].key, 'coriander');
    A.eq(M.classifyAllergyString('새우는', ctx.lex, ctx.idx).seeds[0].subtype, 'shrimp');
  });
  C('R05-04', '경계/토큰 매칭 — "Tree Nuts" 는 일치, "pine tree nuts" 는 부분 문자열이어도 미일치', function (A, M, ctx) {
    A.eq(M.classifyAllergyString('Tree Nuts', ctx.lex, ctx.idx).seeds[0].group, 'treenut');
    var r = M.classifyAllergyString('pine tree nuts', ctx.lex, ctx.idx);
    A.eq(r.seeds.length, 0); A.eq(r.unclassified[0].code, 'not_in_allergen_lexicon');
  });

  C('R06-01', 'contains · possible · insufficient 동시 해당 — 우선순위 contains > possible > insufficient', function (A, M, ctx) {
    var m = item({ contains: [{ termKey: 'peanut' }], mayContain: [{ group: 'crustacean', reason: 'shared_prep' }], dataCompleteness: 'insufficient' });
    A.eq(M.judge(seedOf(M, ctx, '땅콩'), m, ctx.lex, ctx.idx).status, 'contains');
    var j = M.judge(seedOf(M, ctx, '새우'), m, ctx.lex, ctx.idx); A.eq(j.status, 'possible'); A.eq(j.reasons[0].code, 'shared_prep');
    A.eq(M.judge(seedOf(M, ctx, '우유'), m, ctx.lex, ctx.idx).status, 'insufficient_ingredient_data');
  });
  C('R06-02', 'contains 와 mayContain 동시 일치 → contains 채택', function (A, M, ctx) {
    var m = item({ contains: [{ group: 'wheat' }], mayContain: [{ group: 'wheat', reason: 'possible_seasoning' }], dataCompleteness: 'partial' });
    A.eq(M.judge(seedOf(M, ctx, '밀'), m, ctx.lex, ctx.idx).status, 'contains');
  });
  C('R06-03', 'partial + 형제 subtype 동시 → reasons[] 에 모두 기록, 상태는 possible', function (A, M, ctx) {
    var m = item({ contains: [{ group: 'treenut', subtype: 'walnut' }], dataCompleteness: 'partial' });
    var j = M.judge(seedOf(M, ctx, '아몬드'), m, ctx.lex, ctx.idx);
    A.eq(j.status, 'possible');
    var codes = j.reasons.map(function (r) { return r.code; });
    A.ok(codes.indexOf('cross_reactivity_sibling_subtype') >= 0); A.ok(codes.indexOf('partial_ingredient_data') >= 0);
    A.eq(codes[0], 'cross_reactivity_sibling_subtype');
  });

  C('R07-01', '비건 — 버터·치즈·젤라틴·꿀 모두 dietary_preference_conflict', function (A, M, ctx) {
    ['butter', 'cheese', 'gelatin', 'honey', 'yogurt'].forEach(function (tk) {
      var j = M.judgePreference('vegan', item({ contains: [{ termKey: tk }] }), ctx.lex, ctx.idx);
      A.eq(j.status, 'dietary_preference_conflict', tk);
    });
  });
  C('R07-02', '비건 + 불명확 재료(육수·partial) → insufficient/possible — Good Match 불가', function (A, M, ctx) {
    A.eq(M.judgePreference('vegan', item({ contains: [{ termKey: 'broth_unknown' }], dataCompleteness: 'verified' }), ctx.lex, ctx.idx).status, 'insufficient_ingredient_data');
    A.eq(M.judgePreference('vegan', item({ contains: [], dataCompleteness: 'partial', confirmedAbsent: [] }), ctx.lex, ctx.idx).status, 'possible');
    A.eq(M.judgePreference('vegan', item({ contains: [], dataCompleteness: 'partial', confirmedAbsent: [{ group: 'milk' }, { group: 'egg' }, { group: 'pork' }, { group: 'beef' }, { group: 'chicken' }, { group: 'fish' }, { group: 'crustacean' }, { group: 'mollusk' }] }), ctx.lex, ctx.idx).status, 'not_found_in_catalog');
  });
  C('R07-03', '채식 — 유제품·계란은 허용, 생선·고기·젤라틴·불명확 재료는 차단', function (A, M, ctx) {
    A.eq(M.judgePreference('vegetarian', item({ contains: [{ termKey: 'butter' }] }), ctx.lex, ctx.idx).status, 'not_found_in_catalog');
    A.eq(M.judgePreference('vegetarian', item({ contains: [{ termKey: 'egg' }] }), ctx.lex, ctx.idx).status, 'not_found_in_catalog');
    A.eq(M.judgePreference('vegetarian', item({ contains: [{ termKey: 'mackerel' }] }), ctx.lex, ctx.idx).status, 'dietary_preference_conflict');
    A.eq(M.judgePreference('vegetarian', item({ contains: [{ termKey: 'pork' }] }), ctx.lex, ctx.idx).status, 'dietary_preference_conflict');
    A.eq(M.judgePreference('vegetarian', item({ contains: [{ termKey: 'gelatin' }] }), ctx.lex, ctx.idx).status, 'dietary_preference_conflict');
    A.eq(M.judgePreference('vegetarian', item({ contains: [{ termKey: 'broth_unknown' }], dataCompleteness: 'verified' }), ctx.lex, ctx.idx).status, 'insufficient_ingredient_data');
  });
  C('R07-04', '평가: 비건 선호 → Better Avoid(식이 선호) · 동물성 메뉴 후보 제외 · verified 클린 메뉴만 후보', function (A, M, ctx) {
    var g = guide(M, ctx, [card('u1', { likes: ['프렌치', '비건'] }), card('u2', { likes: ['프렌치'] })]);
    A.ok(g.internal.betterAvoid.some(function (x) { return x.label === '비건' && x.sources.indexOf('dietary_preference') >= 0; }));
    A.eq(g.internal.candidates.some(function (c) { return c.id === 'menu-french-course'; }), false);
    A.ok(g.internal.candidates.every(function (c) { return c.id !== 'menu-gelatin-dessert' && c.id !== 'menu-honey-yogurt'; }));
  });
  C('R07-05', 'dietaryPreferences 정의 — 동물성 그룹/term 누락 없음(비건 milk·egg·honey·gelatin, 채식 gelatin) · LEX-12 통과', function (A, M, ctx) {
    var vegan = ctx.lex.dietaryPreferences.vegan, veg = ctx.lex.dietaryPreferences.vegetarian;
    ['pork', 'beef', 'chicken', 'fish', 'crustacean', 'mollusk', 'egg', 'milk'].forEach(function (g) { A.ok(vegan.excludesGroups.indexOf(g) >= 0, g); });
    ['honey', 'gelatin', 'lard', 'tallow'].forEach(function (t) { A.ok(vegan.excludesTerms.indexOf(t) >= 0, t); });
    A.ok(veg.excludesTerms.indexOf('gelatin') >= 0);
    A.eq(veg.excludesGroups.indexOf('milk') >= 0, false); A.eq(veg.excludesGroups.indexOf('egg') >= 0, false);
    A.ok(M.runLexChecks(ctx.lex, ctx.cat)['LEX-12'].ok);
  });

  C('R08-01', 'R08 외부 요약 화이트리스트 — 고정 키만 · 알레르기·숫자·추천 근거 인원수 0', function (A, M, ctx) {
    var g = guide(M, ctx, baseCards4);
    A.equal = A.equal || A.eq;
    A.eq(Object.keys(g.share).sort().join(','), 'avoidLabels,diningLabels,drinkLabels,footer,header,likeLabels,menuNames,noAlcohol,notices');
    A.eq(scanNumbers(g.share, []).length, 0);
    A.ok(!/\d/.test(g.share.menuNames.join(',')));
    A.ok(!/\d/.test(g.share.likeLabels.join(',')));
    A.ok(!/좋아함/.test(g.shareText));
  });
  C('R08-02', 'R08 1인 공개 카드(D1) → 미리보기 내부 경고 상수 표시 · 외부 요약에는 미포함', function (A, M, ctx) {
    var g = guide(M, ctx, [card('u1', { likes: ['프렌치'], avoids: ['고수'] })], {}, miniCat(ctx, frenchMenus()));
    A.eq(g.view.preview.singleCardNotice, M.NOTICE_SINGLE_CARD);
    A.eq(g.shareText.indexOf('한 사람의 취향'), -1);
    A.eq(JSON.stringify(g.share).indexOf(M.NOTICE_SINGLE_CARD), -1);
    A.eq(guide(M, ctx, baseCards4).view.preview.singleCardNotice, null);
  });
  C('R08-03', 'R08 추천 메뉴 이름만 노출 — 선정 근거 인원수·좋아함 표기 0건', function (A, M, ctx) {
    var g = guide(M, ctx, [card('u1', { likes: ['프렌치', '일식'] }), card('u2', { likes: ['프렌치'] })]);
    A.ok(g.share.menuNames.length > 0);
    A.ok(g.share.menuNames.every(function (n) { return typeof n === 'string' && !/\d/.test(n) && n.indexOf('명') < 0; }));
    var menuLine = g.shareText.split('\n').find(function (l) { return l.indexOf('추천 메뉴:') === 0; }) || '';
    A.ok(menuLine.indexOf('명') < 0 && menuLine.indexOf('좋아함') < 0);
  });
  C('R08-04', 'R08 간접 추론 완화 — summary 에 알레르기 유무 변화가 라벨에 새지 않음(요약 라벨 집합 불변)', function (A, M, ctx) {
    var noAllergy = [card('u1', { likes: ['프렌치'], avoids: ['고수'] }), card('u2', { likes: ['프렌치'], avoids: ['고수'] }), card('u3', { likes: ['일식'] })];
    var withAllergy = [card('u1', { likes: ['프렌치'], avoids: ['고수'], allergyState: 'disclosed', allergies: ['새우', '땅콩'] }), card('u2', { likes: ['프렌치'], avoids: ['고수'] }), card('u3', { likes: ['일식'] })];
    var g1 = guide(M, ctx, noAllergy), g2 = guide(M, ctx, withAllergy);
    A.deep(g1.share.avoidLabels, g2.share.avoidLabels);
    A.deep(g1.share.likeLabels, g2.share.likeLabels);
    A.deep(g1.share.diningLabels, g2.share.diningLabels);
    A.eq(g2.share.avoidLabels.indexOf('새우'), -1); A.eq(g2.share.avoidLabels.indexOf('땅콩'), -1);
  });

  global.MenuGuideCases = { cases: LIST };
})(typeof window !== 'undefined' ? window : globalThis);
