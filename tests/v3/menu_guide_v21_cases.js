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
  C('MG-01-08', '[QA-07 반영] 우유+버터 contains / 알레르기 칸 유당 → 자동 다운그레이드 금지(확인 필요·B1)', function (A, M, ctx) {
    A.eq(judgeText(M, ctx, '우유', item({ contains: [{ termKey: 'butter' }] })).status, 'contains');
    var r = M.classifyAllergyString('유당', ctx.lex, ctx.idx);
    A.eq(r.seeds.length, 0); A.eq(r.dietary.length, 0); A.eq(r.unclassified[0].code, 'dietary_term_in_allergy_field');
    var g = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['유당'], likes: ['프렌치'] })]);
    A.eq(g.view.gate.id, 'B1');
    A.eq(g.internal.betterAvoid.some(function (x) { return x.sources.indexOf('dietary_soft') >= 0; }), false);
    A.ok(g.view.sections.find(function (s) { return s.id === 'check-needed'; }).items.some(function (i) { return i.label.indexOf('유당') >= 0; }));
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
    // QA-02 반영 — 미확인(anomaly) 참석자가 있으면 Good Match 0, 후보는 모두 '확인 필요 후보'로만 표시한다.
    A.eq(g.view.sections.find(function (s) { return s.id === 'good-match'; }).cards.length, 0);
    var cn16 = g.view.sections.find(function (s) { return s.id === 'check-needed-candidates'; });
    A.ok(cn16 && cn16.cards.length > 0 && cn16.cards.every(function (c) { return c.tier === 'check_needed'; }));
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
  C('MG-02-20', '[QA-07 반영] 글루텐은 식이 필드에 직접 선언(likes 글루텐 프리) + 맥주·무알코올 맥주 → contains · 추천 음료 0', function (A, M, ctx) {
    A.eq(M.judgeGluten(ctx.cidx.drinks.beer, ctx.lex, ctx.idx).status, 'contains');
    A.eq(M.judgeGluten(ctx.cidx.drinks['zero-beer'], ctx.lex, ctx.idx).status, 'contains');
    var g = guide(M, ctx, [card('u1', { likes: ['글루텐 프리', '맥주'], drinkPrefs: ['맥주'] })]);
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
    // QA-07 — 유당은 식이 필드에 직접 선언한 경우(likes '유당 빼고')에만 소프트 식이로 적용한다.
    var g = guide(M, ctx, [card('u1', { likes: ['유당 빼고', '프렌치'] })]);
    var blob = JSON.stringify(g.view) + '\n' + g.shareText + '\n' + JSON.stringify(g.internal.betterAvoid);
    A.ok(blob.indexOf('유당 함유 가능 — 허용량은 본인이 확인') >= 0);
    ['소량 허용', '소량이면 괜찮', '허용량 100', 'lactoseLevel'].forEach(function (w) { A.eq(blob.indexOf(w), -1, w); });
    A.eq(g.view.sections.find(function (s) { return s.id === 'good-match'; }).cards.some(function (c) { return c.id === 'menu-french-course'; }), false);
    A.ok(g.internal.checkNeededCandidates.some(function (c) { return c.id === 'menu-french-course'; }));
  });
  C('MG-02-24', '[QA-07 반영] 알레르기 칸 유당 → 확인 필요(dietary_term_in_allergy_field) · 자동 다운그레이드 0 · B1 보류', function (A, M, ctx) {
    var r = M.classifyAllergyString('유당', ctx.lex, ctx.idx);
    A.eq(r.seeds.length, 0); A.eq(r.dietary.length, 0); A.eq(r.dietaryPrefs.length, 0);
    A.eq(r.unclassified[0].code, 'dietary_term_in_allergy_field');
    var g = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['유당'], likes: ['프렌치'] })]);
    A.eq(g.view.gate.id, 'B1');
    A.eq(g.internal.mustAvoid.filter(function (x) { return x.sources.indexOf('allergy') >= 0; }).length, 0);
    A.eq(g.internal.betterAvoid.some(function (x) { return x.sources.indexOf('dietary_soft') >= 0; }), false);
    A.eq((JSON.stringify(g.view) + g.shareText).indexOf('허용량은 본인이 확인'), -1);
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
    A.eq(g.share.menuNames.length, 0);
    // QA round 2: B1 게이트여도 비민감 선호 라벨은 그대로 · 외부 요약 안내는 상태 무관 고정 목록
    A.deep(g.share.likeLabels, ['프렌치']);
    A.ok(g.share.notices.indexOf(M.SHARE_MENUS_OMITTED_NOTICE) >= 0);
    A.eq(g.share.notices.indexOf(M.NOTICE_B1_SHARE), -1);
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
  C('MG-03-16', '[QA-01·02 반영] Good Match 0 — all_blocked 와 부분 정보(확인 필요 후보) 분리 · D4 아님', function (A, M, ctx) {
    var mAll = [item({ id: 'a', name: 'A', styleIds: ['french'], categoryIds: ['meat'], contains: [{ termKey: 'butter' }], dataCompleteness: 'verified' })];
    var ga = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['우유'], likes: ['프렌치'] })], {}, miniCat(ctx, mAll));
    A.eq(ga.view.flags.noCandidates, true); A.eq(ga.internal.d4Reason, 'all_blocked');
    A.eq(ga.internal.checkNeededCandidates.length, 0);
    var mData = [item({ id: 'b', name: 'B', styleIds: ['french'], categoryIds: ['meat'], contains: [], dataCompleteness: 'partial', confirmedAbsent: [] })];
    var gb = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['우유'], likes: ['프렌치'] })], {}, miniCat(ctx, mData));
    A.eq(gb.internal.candidates.length, 0); A.eq(gb.internal.checkNeededCandidates.length, 1);
    A.eq(gb.view.flags.noCandidates, false); A.eq(gb.internal.d4Reason, null);
    A.eq(gb.view.sections.find(function (s) { return s.id === 'check-needed-candidates'; }).cards.length, 1);
    A.ok(gb.view.sections.find(function (s) { return s.id === 'good-match'; }).empty.indexOf('현재 조건에서 표시할 수 있는 취향 맞춤 메뉴 후보가 없어요') >= 0);
    A.ok(ga.view.sections.find(function (s) { return s.id === 'good-match'; }).empty.indexOf('조건을 모두 만족하는 메뉴 후보가 없습니다') >= 0);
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
  C('MG-04-06', '[QA round 3 개정] avoids 입력만으로 외부 피해 재료 라벨 계산 — 알레르기 사전 일치 라벨(새우)은 외부 요약에서 제외 · 알레르기 유래 possible(굴)은 제외 · 일반 회피(고수)는 포함', function (A, M, ctx) {
    var cards = [
      card('u1', { avoids: ['새우', '고수'] }),
      card('u2', { allergyState: 'disclosed', allergies: ['새우'] }),
      card('u3', { allergyState: 'disclosed', allergies: ['굴'] }),
      card('u4', { likes: ['프렌치'] })
    ];
    var g = guide(M, ctx, cards);
    // QA round 3 (QA-23): 외부 요약은 알레르기 사전 일치 재료명을 제외한다(입력값만으로 결정 · 참석자 알레르기 상태 무관).
    A.eq(g.share.avoidLabels.indexOf('새우'), -1); A.eq(g.share.avoidLabels.indexOf('굴'), -1);
    A.ok(g.share.avoidLabels.indexOf('고수') >= 0);
    A.eq(g.shareText.indexOf('굴'), -1); A.eq(g.shareText.indexOf('새우'), -1);
    A.ok(g.shareText.indexOf('피해 주실 재료:') >= 0); A.ok(g.shareText.indexOf('고수') >= 0);
    // 내부 화면(권한 있는 모임 내부)의 회피 표현은 그대로 유지한다.
    A.ok(g.internal.betterAvoid.some(function (x) { return x.label === '새우' && x.sources.indexOf('avoid') >= 0; }));
    A.eq(g.internal.betterAvoid.some(function (x) { return x.label === '굴' && x.sources.indexOf('possible') >= 0; }), true);
    A.ok(JSON.stringify(g.view).indexOf('피해 주실 재료: 고수, 새우') >= 0);
    // 같은 avoids 입력에서 u2·u3 의 알레르기 공개를 없애도 외부 요약은 동일
    var g2 = guide(M, ctx, cards.map(function (c) { return c.userId === 'u2' ? card('u2', {}) : (c.userId === 'u3' ? card('u3', {}) : c); }));
    A.eq(M.canonicalJSON(g.share), M.canonicalJSON(g2.share));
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
  C('MG-04-18', '[QA-02·04 반영] 알레르기 동의 철회 → 즉시 계산·화면에서 제외 · 철회 전후 외부 요약 동일 · 추천 메뉴 미노출', function (A, M, ctx) {
    var before = [card('u1', { allergyState: 'disclosed', allergies: ['새우'], likes: ['프렌치', '일식'], avoids: ['고수'] }), card('u2', { likes: ['프렌치'] })];
    var after = [card('u1', { allergyState: 'private', likes: ['프렌치', '일식'], avoids: ['고수'] }), card('u2', { likes: ['프렌치'] })];
    var gb = guide(M, ctx, before), ga = guide(M, ctx, after);
    A.eq(gb.internal.mustAvoid.some(function (x) { return x.label === '새우'; }), true);
    A.eq(ga.internal.mustAvoid.some(function (x) { return x.label === '새우'; }), false); // 철회 즉시 계산 제외
    A.eq(M.canonicalJSON(gb.share), M.canonicalJSON(ga.share)); // 전후 외부 요약 동일
    A.eq(ga.shareText.indexOf('새우'), -1); A.eq(ga.shareText.indexOf('미확인'), -1);
    A.eq(ga.share.menuNames.length, 0); A.ok(ga.share.notices.indexOf(M.SHARE_MENUS_OMITTED_NOTICE) >= 0); A.eq(ga.share.notices.indexOf(M.NOTICE_CHECK_NEEDED_SHARE), -1);
    A.eq(ga.view.flags.allergyUnconfirmed, true);
    A.eq(ga.internal.candidates.length, 0); A.ok(ga.internal.checkNeededCandidates.length > 0);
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
  C('R08-03', '[QA round 2 개정] 외부 요약은 추천 메뉴를 항상 생략(menuNames 0) — 추천 이름·근거 인원수·좋아함 표기 0건', function (A, M, ctx) {
    var g = guide(M, ctx, [card('u1', { likes: ['프렌치', '일식'] }), card('u2', { likes: ['프렌치'] })]);
    A.eq(g.share.menuNames.length, 0);
    A.eq(g.shareText.indexOf('추천 메뉴:'), -1);
    A.ok(g.shareText.indexOf(M.SHARE_MENUS_OMITTED_NOTICE) >= 0);
    A.ok(g.shareText.indexOf('좋아함') < 0);
    // 내부 화면의 추천은 그대로 유지(생략은 외부 요약에만)
    A.ok(g.internal.candidates.length > 0);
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

  /* ================================================================ QA round 1 (2026-12-25) — Q1-01 ~ (짚희 1차 보완) */

  // ---------- QA-01 · QA-08: 판정 범위 분리(완성 요리 ↔ 구성요소) · 음식/음료 동일 안전 원칙 ----------
  C('Q1-01', '[QA-01·08] 카탈로그 메뉴·음료 완성 요리 단위 confirmedAbsent 0 · recipeVerified 전 verified 0 · LEX-21 PASS', function (A, M, ctx) {
    ctx.cat.menus.forEach(function (m) {
      A.deep(m.confirmedAbsent, [], m.id + ' dish-level confirmedAbsent');
      A.ok(m.dataCompleteness !== 'verified' || m.recipeVerified === true, m.id + ' verified without recipe');
    });
    ctx.cat.drinks.forEach(function (d) {
      A.deep(d.confirmedAbsent, [], d.id + ' dish-level confirmedAbsent');
      A.ok(d.dataCompleteness !== 'verified' || d.recipeVerified === true, d.id + ' verified without recipe');
    });
    var r = M.runLexChecks(ctx.lex, ctx.cat);
    A.ok(r['LEX-21'] && r['LEX-21'].ok, r['LEX-21'] && r['LEX-21'].detail);
  });
  C('Q1-02', '[QA-01] 쌀국수 구성요소 분리 — 면 · 육수 · 소스 · 고명 · 조리 환경', function (A, M, ctx) {
    var rn = ctx.cidx.menus['menu-rice-noodle'];
    A.ok(Array.isArray(rn.components));
    A.deep(rn.components.map(function (c) { return c.labelKo; }), ['면', '육수', '소스', '고명', '조리 환경']);
    A.deep(rn.components.map(function (c) { return c.id; }), ['noodle', 'broth', 'sauce', 'garnish', 'cooking']);
  });
  C('Q1-03', '[QA-01] 밀 알레르기 × 쌀국수 — contains 아님 · 확인 필요(소스·고명·조리 환경·육수 scope) · 면은 확인된 없음', function (A, M, ctx) {
    var rn = ctx.cidx.menus['menu-rice-noodle'];
    var j = M.judge(seedOf(M, ctx, '밀'), rn, ctx.lex, ctx.idx);
    A.eq(j.status, 'possible'); A.ok(j.status !== 'contains' && j.status !== 'not_found_in_catalog');
    var scopes = j.reasons.map(function (r) { return r.scope; });
    ['sauce', 'garnish', 'cooking', 'broth'].forEach(function (sc) { A.ok(scopes.indexOf(sc) >= 0, sc); });
    var noodle = j.scopes.filter(function (sc) { return sc.scope === 'noodle'; })[0];
    A.eq(noodle.status, 'not_found_in_catalog');
    var broth = j.scopes.filter(function (sc) { return sc.scope === 'broth'; })[0];
    A.eq(broth.status, 'insufficient_ingredient_data');
  });
  C('Q1-04', '[QA-01·02] 밀 알레르기 × 쌀국수 — Good Match 아님(확인 필요 후보) · 검사 항목에 구성요소 범위 표시 · 밀은 Must Avoid 아님', function (A, M, ctx) {
    var g = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['밀'], likes: ['중식', '프렌치'] })]);
    // 쌀국수는 밀 함유로 차단(Must Avoid)되지 않지만, 구성요소가 불확실해 Good Match 도 아니다.
    A.eq(g.internal.excluded.some(function (e) { return e.id === 'menu-rice-noodle' && e.blockedSafety; }), false);
    A.eq(g.internal.candidates.some(function (c) { return c.id === 'menu-rice-noodle'; }), false);
    var cn = g.internal.checkNeededCandidates.filter(function (c) { return c.id === 'menu-rice-noodle'; })[0];
    A.ok(cn && cn.tier === 'check_needed');
    A.ok(cn.checkItems.some(function (t) { return t.indexOf('소스:') >= 0; }));
    A.ok(cn.scopeNotes.some(function (t) { return t.indexOf('면 확인된 없음') >= 0; }));
    var vc = g.view.sections.filter(function (s) { return s.id === 'check-needed-candidates'; })[0].cards.filter(function (c) { return c.id === 'menu-rice-noodle'; })[0];
    A.eq(vc.tier, 'check_needed');
    A.ok(vc.scopeNotes.length > 0);
  });
  C('Q1-05', '[QA-01] 반례 — 모든 구성요소가 확인된 없음(verified + confirmedAbsent)이면 Good Match', function (A, M, ctx) {
    var okMenu = item({ id: 'ok', name: '확인된 쌀국수', styleIds: ['french'], categoryIds: ['grain'], dataCompleteness: 'partial', components: [
      { id: 'noodle', labelKo: '면', contains: [{ termKey: 'noodle_rice' }], dataCompleteness: 'verified' },
      { id: 'sauce', labelKo: '소스', confirmedAbsent: [{ group: 'wheat' }], dataCompleteness: 'verified' },
      { id: 'garnish', labelKo: '고명', confirmedAbsent: [{ group: 'wheat' }], dataCompleteness: 'verified' },
      { id: 'cooking', labelKo: '조리 환경', confirmedAbsent: [{ group: 'wheat' }], dataCompleteness: 'verified' }
    ] });
    var j = M.judge(seedOf(M, ctx, '밀'), okMenu, ctx.lex, ctx.idx);
    A.eq(j.status, 'not_found_in_catalog');
    var g = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['밀'], likes: ['프렌치'] })], {}, miniCat(ctx, [okMenu]));
    A.ok(g.internal.candidates.some(function (c) { return c.id === 'ok'; }));
    A.eq(g.internal.checkNeededCandidates.length, 0);
  });
  C('Q1-06', '[QA-01] 반례 — 육수 하나만 불확실해도 확인 필요(insufficient) · Good Match 불가', function (A, M, ctx) {
    var m = item({ id: 'm', name: '육수 미상', styleIds: ['french'], categoryIds: ['grain'], components: [
      { id: 'noodle', labelKo: '면', contains: [{ termKey: 'noodle_rice' }], dataCompleteness: 'verified' },
      { id: 'broth', labelKo: '육수', contains: [{ termKey: 'broth_unknown' }], dataCompleteness: 'insufficient' },
      { id: 'sauce', labelKo: '소스', confirmedAbsent: [{ group: 'wheat' }], dataCompleteness: 'verified' },
      { id: 'garnish', labelKo: '고명', confirmedAbsent: [{ group: 'wheat' }], dataCompleteness: 'verified' },
      { id: 'cooking', labelKo: '조리 환경', confirmedAbsent: [{ group: 'wheat' }], dataCompleteness: 'verified' }
    ] });
    var j = M.judge(seedOf(M, ctx, '밀'), m, ctx.lex, ctx.idx);
    A.eq(j.status, 'insufficient_ingredient_data');
    A.eq(j.reasons[0].scope, 'broth');
    var g = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['밀'], likes: ['프렌치'] })], {}, miniCat(ctx, [m]));
    A.eq(g.internal.candidates.length, 0);
    A.eq(g.internal.checkNeededCandidates.length, 1);
  });
  C('Q1-07', '[QA-01] 반례 — 구성요소 하나에 함유(면=밀면)면 contains → Must Avoid', function (A, M, ctx) {
    var m = item({ id: 'm', name: '밀면 국수', styleIds: ['french'], categoryIds: ['grain'], components: [
      { id: 'noodle', labelKo: '면', contains: [{ termKey: 'noodle_wheat' }], dataCompleteness: 'partial' },
      { id: 'broth', labelKo: '육수', contains: [{ termKey: 'broth_unknown' }], dataCompleteness: 'insufficient' }
    ] });
    var j = M.judge(seedOf(M, ctx, '밀'), m, ctx.lex, ctx.idx);
    A.eq(j.status, 'contains'); A.eq(j.reasons[0].scope, 'noodle');
    var g = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['밀'], likes: ['프렌치'] })], {}, miniCat(ctx, [m]));
    A.ok(g.internal.mustAvoid.some(function (x) { return x.label === '밀'; }));
    A.eq(g.internal.candidates.length, 0); A.eq(g.internal.checkNeededCandidates.length, 0);
  });
  C('Q1-08', '[QA-01·04] 반례 — 조리 환경(교차접촉)만 불확실해도 확인 필요', function (A, M, ctx) {
    var m = item({ id: 'm', name: '조리 환경 미확인', styleIds: ['french'], categoryIds: ['grain'], components: [
      { id: 'noodle', labelKo: '면', contains: [{ termKey: 'noodle_rice' }], dataCompleteness: 'verified' },
      { id: 'sauce', labelKo: '소스', confirmedAbsent: [{ group: 'wheat' }], dataCompleteness: 'verified' },
      { id: 'cooking', labelKo: '조리 환경', dataCompleteness: 'partial', cookingMethods: ['grill'] }
    ] });
    var j = M.judge(seedOf(M, ctx, '밀'), m, ctx.lex, ctx.idx);
    A.eq(j.status, 'possible');
    A.ok(j.reasons.some(function (r) { return r.scope === 'cooking' && r.code === 'partial_ingredient_data'; }));
  });
  C('Q1-09', '[QA-08] 음료 동일 원칙 — 탄산수: 제품 원료는 확인된 없음이어도 제공 방식(잔·고명) 불확실 → 확인 필요 · 추천 음료 0', function (A, M, ctx) {
    var j = M.judge(seedOf(M, ctx, '밀'), ctx.cidx.drinks['sparkling-water'], ctx.lex, ctx.idx);
    A.eq(j.status, 'possible');
    A.eq(j.scopes.filter(function (s) { return s.scope === 'base'; })[0].status, 'not_found_in_catalog');
    A.ok(j.reasons.some(function (r) { return r.scope === 'serving'; }));
    var g = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['밀'], likes: ['프렌치'], drinkPrefs: ['탄산수'] })]);
    A.eq(g.internal.drinkGuide.recommendedNoAlcohol.some(function (x) { return x.label === '탄산수'; }), false);
    A.eq(g.internal.drinkGuide.possible.some(function (x) { return x.label === '탄산수'; }), true);
  });
  C('Q1-10', '[QA-08] 음료도 같은 judge·상태 enum — 맥주 possible · 칵테일 insufficient · 음식과 같은 우선순위', function (A, M, ctx) {
    var jb = M.judge(seedOf(M, ctx, '밀'), ctx.cidx.drinks.beer, ctx.lex, ctx.idx);
    var jc = M.judge(seedOf(M, ctx, '새우'), ctx.cidx.drinks.cocktail, ctx.lex, ctx.idx);
    A.eq(jb.status, M.STATUS.POSSIBLE); A.eq(jc.status, M.STATUS.INSUFFICIENT);
    A.eq(M.judgeGluten(ctx.cidx.drinks.beer, ctx.lex, ctx.idx).status, 'contains');
    A.eq(ctx.cidx.drinks['zero-beer'].recipeVerified, false);
  });
  C('Q1-11', '[QA-01] LEX-21 반례 — 카탈로그 메뉴에 완성 요리 confirmedAbsent 를 붙이거나 recipeVerified 없이 verified 면 실패', function (A, M, ctx) {
    var bad = M.clone(ctx.cat); bad.menus[0].confirmedAbsent = [{ group: 'wheat' }];
    A.ok(!M.runLexChecks(ctx.lex, bad)['LEX-21'].ok);
    var bad2 = M.clone(ctx.cat); bad2.menus[0].dataCompleteness = 'verified';
    A.ok(!M.runLexChecks(ctx.lex, bad2)['LEX-21'].ok);
    var bad3 = M.clone(ctx.cat); bad3.drinks[0].confirmedAbsent = [{ group: 'milk' }];
    A.ok(!M.runLexChecks(ctx.lex, bad3)['LEX-21'].ok);
  });

  // ---------- QA-07: 유당 · 식이 제한 · 식이 선호 자동 다운그레이드 금지 ----------
  C('Q1-12', '[QA-07] 알레르기 칸 유당 → 시드 0 · dietary 0(자동 전환 금지) · 확인 필요 · B1 보류', function (A, M, ctx) {
    var r = M.classifyAllergyString('유당', ctx.lex, ctx.idx);
    A.eq(r.seeds.length, 0); A.eq(r.dietary.length, 0); A.eq(r.dietaryPrefs.length, 0);
    A.eq(r.unclassified[0].code, 'dietary_term_in_allergy_field');
    var g = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['유당'], likes: ['프렌치'] })]);
    A.eq(g.view.gate.id, 'B1'); A.eq(g.internal.candidates.length, 0);
  });
  C('Q1-13', '[QA-07] 알레르기 칸 글루텐 → strict 식이로 자동 전환 0 · 확인 필요 · B1', function (A, M, ctx) {
    var r = M.classifyAllergyString('글루텐', ctx.lex, ctx.idx);
    A.eq(r.dietary.length, 0); A.eq(r.unclassified[0].code, 'dietary_term_in_allergy_field');
    var g = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['글루텐'], likes: ['프렌치'] })]);
    A.eq(g.view.gate.id, 'B1');
    A.eq(g.internal.mustAvoid.some(function (x) { return x.label === '글루텐'; }), false);
  });
  C('Q1-14', '[QA-07] 알레르기 칸 비건·채식 → dietaryPrefs 자동 전환 0 · 확인 필요 · B1', function (A, M, ctx) {
    ['비건', '채식'].forEach(function (w) {
      var r = M.classifyAllergyString(w, ctx.lex, ctx.idx);
      A.eq(r.dietaryPrefs.length, 0, w); A.eq(r.unclassified[0].code, 'dietary_term_in_allergy_field', w);
      var g = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: [w], likes: ['프렌치'] })]);
      A.eq(g.view.gate.id, 'B1', w);
      A.eq(g.internal.betterAvoid.some(function (x) { return x.sources.indexOf('dietary_preference') >= 0; }), false, w);
    });
  });
  C('Q1-15', '[QA-07] 구분 — 식이 제한·선호를 사용자가 식이 의미로 직접 입력(likes 유당 빼고 · 글루텐 프리 · 비건)하면 종전처럼 동작', function (A, M, ctx) {
    A.eq(M.classifyLike('유당 빼고', ctx.lex, ctx.idx, ctx.cidx).dietary.dietary, 'lactose');
    A.eq(M.classifyLike('글루텐 프리', ctx.lex, ctx.idx, ctx.cidx).dietary.dietary, 'gluten');
    A.eq(M.classifyLike('비건', ctx.lex, ctx.idx, ctx.cidx).dietaryPref.pref, 'vegan');
    var g = guide(M, ctx, [card('u1', { likes: ['글루텐 프리', '프렌치'] })]);
    A.ok(g.view.gate.id !== 'B1');
    A.ok(g.internal.mustAvoid.some(function (x) { return x.label === '글루텐'; }));
  });
  C('Q1-16', '[QA-07] B1 확인 필요 사항에 식이 항목 안내(유당) · 추천 보류 문구 · 외부 요약에 낮은 위험 문구 0', function (A, M, ctx) {
    var g = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['유당'], likes: ['프렌치'] })]);
    var chk = g.view.sections.filter(function (s) { return s.id === 'check-needed'; })[0];
    A.ok(chk.items.some(function (i) { return i.label.indexOf('식이 관련 항목(유당)') >= 0 && i.label.indexOf('확인') >= 0; }));
    A.eq((JSON.stringify(g.view) + g.shareText).indexOf('허용량은 본인이 확인'), -1);
    A.ok(g.share.notices.indexOf(M.SHARE_MENUS_OMITTED_NOTICE) >= 0);
    A.eq(g.share.notices.indexOf(M.NOTICE_B1_SHARE), -1);
  });

  // ---------- QA-02: 미공개 · 미확인 · 동의 철회 ----------
  C('Q1-17', '[QA-02] 미공개 참석자 1명 → 추천 후보는 Good Match 0 · 모두 확인 필요 후보', function (A, M, ctx) {
    var g1 = guide(M, ctx, [card('u1', { likes: ['프렌치'] }), card('u2', { likes: ['프렌치'] })]);
    var g2 = guide(M, ctx, [card('u1', { likes: ['프렌치'] }), card('u2', { likes: ['프렌치'], allergyState: 'private' })]);
    A.ok(g1.internal.candidates.length > 0); A.eq(g1.internal.checkNeededCandidates.length, 0);
    A.eq(g2.internal.candidates.length, 0); A.ok(g2.internal.checkNeededCandidates.length > 0);
    A.eq(g2.view.sections.filter(function (s) { return s.id === 'good-match'; })[0].cards.length, 0);
    A.eq(g2.view.flags.allergyUnconfirmed, true);
  });
  C('Q1-18', '[QA-02] 미확인 상태에서 후보가 늘어난 경우 — 공개 알레르기보다 후보가 많아도 Good Match 0 · 확인 필요 후보로만', function (A, M, ctx) {
    var disclosed = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['새우'], likes: ['프렌치', '일식', '이탈리안'] })]);
    var hidden = guide(M, ctx, [card('u1', { allergyState: 'private', likes: ['프렌치', '일식', '이탈리안'] })]);
    A.ok(hidden.internal.checkNeededCandidates.length >= disclosed.internal.checkNeededCandidates.length);
    A.eq(disclosed.internal.candidates.length, 0); A.eq(hidden.internal.candidates.length, 0);
    A.ok(hidden.internal.checkNeededCandidates.every(function (c) { return c.tier === 'check_needed'; }));
  });
  C('Q1-19', '[QA-02 · QA round 2 개정] 외부 요약은 알레르기 상태와 무관 — none·private·anomaly·공개 모두 추천 메뉴 0 · 고정 안내 문구 · canonicalJSON 동일', function (A, M, ctx) {
    var gNone = guide(M, ctx, [card('u1', { likes: ['프렌치'] }), card('u2', { likes: ['프렌치'] })]);
    var gPriv = guide(M, ctx, [card('u1', { likes: ['프렌치'] }), card('u2', { likes: ['프렌치'], allergyState: 'private' })]);
    var gAnom = guide(M, ctx, [card('u1', { likes: ['프렌치'] }), card('u2', { likes: ['프렌치'], allergyState: 'disclosed', allergies: [] })]);
    var gAll = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['새우'], likes: ['프렌치'] }), card('u2', { likes: ['프렌치'] })]);
    [gNone, gPriv, gAnom, gAll].forEach(function (g) {
      A.eq(g.share.menuNames.length, 0);
      A.deep(g.share.notices, [M.SHARE_RESERVATION_NOTICE, M.SHARE_ALLERGY_NOTICE, M.SHARE_MENUS_OMITTED_NOTICE]);
      A.ok(M.checkForbidden(g.shareText).ok);
    });
    A.eq(M.canonicalJSON(gNone.share), M.canonicalJSON(gPriv.share));
    A.eq(M.canonicalJSON(gPriv.share), M.canonicalJSON(gAnom.share));
    A.eq(M.canonicalJSON(gAnom.share), M.canonicalJSON(gAll.share));
    A.eq(gNone.shareText, gAll.shareText);
  });

  // ---------- QA-04 · QA-06: 차분 추론(differential inference) · 소규모 모임 간접 식별 ----------
  C('Q1-20', '[QA-04] 차분 추론 — 알레르기 A(새우)→B(땅콩) 변경 전후 외부 요약 완전 동일(canonicalJSON)', function (A, M, ctx) {
    function cardsWith(a) { return [card('u1', { allergyState: 'disclosed', allergies: [a], likes: ['프렌치', '일식'], avoids: ['고수'] }), card('u2', { likes: ['프렌치'], avoids: ['고수'] })]; }
    var ga = guide(M, ctx, cardsWith('새우')), gb = guide(M, ctx, cardsWith('땅콩'));
    A.eq(M.canonicalJSON(ga.share), M.canonicalJSON(gb.share));
    A.eq(ga.share.menuNames.length, 0);
    A.eq((ga.shareText + gb.shareText).indexOf('새우'), -1); A.eq((ga.shareText + gb.shareText).indexOf('땅콩'), -1);
  });
  C('Q1-21', '[QA-04·06] 1인·2인·3인 소규모 모임 간접 식별 — 인원수만 다른 모임의 외부 요약 동일 · 숫자 0 · 단일 카드 경고는 내부만', function (A, M, ctx) {
    function grp(n) { var arr = [card('u1', { allergyState: 'disclosed', allergies: ['새우'], likes: ['프렌치'], avoids: ['고수'] })]; for (var i = 2; i <= n; i++) arr.push(card('u' + i, { likes: ['프렌치'], avoids: ['고수'] })); return arr; }
    var g1 = guide(M, ctx, grp(1)), g2 = guide(M, ctx, grp(2)), g3 = guide(M, ctx, grp(3));
    A.eq(M.canonicalJSON(g1.share), M.canonicalJSON(g2.share));
    A.eq(M.canonicalJSON(g2.share), M.canonicalJSON(g3.share));
    A.deep(scanNumbers(g1.share, []), []);
    [g1, g2, g3].forEach(function (g) { A.ok(!/\d+\s*(명|장|건)/.test(g.shareText)); A.eq(g.shareText.indexOf('명함'), -1); });
    A.eq(g1.shareText.indexOf('한 사람의 취향'), -1);
    A.eq(g1.view.preview.singleCardNotice, M.NOTICE_SINGLE_CARD); A.eq(g2.view.preview.singleCardNotice, null);
  });
  C('Q1-22', '[QA round 2 개정] 알레르기 신규 공개(none→disclosed) → 외부 요약 canonicalJSON·shareText 완전 동일 · 추천 메뉴 0 · 알레르기 원문 0 · 미리보기 서명 동일', function (A, M, ctx) {
    var none = guide(M, ctx, [card('u1', { likes: ['프렌치'] }), card('u2', { likes: ['프렌치'] })]);
    var added = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['새우', '땅콩'], likes: ['프렌치'] }), card('u2', { likes: ['프렌치'] })]);
    A.eq(none.share.menuNames.length, 0); A.eq(added.share.menuNames.length, 0);
    A.eq(M.canonicalJSON(none.share), M.canonicalJSON(added.share));
    A.eq(none.shareText, added.shareText);
    A.eq(added.shareText.indexOf('새우'), -1); A.eq(added.shareText.indexOf('땅콩'), -1);
    A.deep(scanNumbers(added.share, []), []);
    A.ok(added.share.notices.indexOf(M.SHARE_MENUS_OMITTED_NOTICE) >= 0);
    // 요약 내용이 바뀌지 않으므로 서명 동일 — 내부 화면(DOM)은 새 알레르기를 반영해 달라진다(의도된 차이).
    A.eq(M.verifyPreview(none.view.preview.signature, added.share).ok, true);
    A.ok(added.view.sections.filter(function (s) { return s.id === 'must-avoid'; })[0].items.some(function (i) { return i.label === '새우'; }));
  });
  C('Q1-23', '[QA-06] 외부 공유 화이트리스트 유지 — 금지 키 0 · 숫자 0 · Dining Note 원문 제외(승인 라벨만)', function (A, M, ctx) {
    var cards = [card('u1', { allergyState: 'disclosed', allergies: ['새우'], likes: ['프렌치'], avoids: ['고수'], notes: ['조용한 자리', '제 비밀 메모 원문입니다 010-0000-0000'] }), card('u2', { likes: ['프렌치'], avoids: ['고수'], notes: ['조용한 자리'] })];
    var g = guide(M, ctx, cards);
    var forbidden = ['userId', 'uniqueUsers', 'rawKey', 'rawKeys', 'handle', 'sources', 'email', 'phone', 'birth', 'allergies', 'allergyItems'];
    A.deep(scanKeys(g.share, forbidden, []), []);
    A.deep(scanNumbers(g.share, []), []);
    ['새우', '갑각류', '비밀', '010'].forEach(function (w) { A.eq(g.shareText.indexOf(w), -1, w); });
    A.deep(g.share.diningLabels, ['조용한 자리 선호']);
    A.eq(Object.keys(g.share).sort().join(','), 'avoidLabels,diningLabels,drinkLabels,footer,header,likeLabels,menuNames,noAlcohol,notices');
  });

  // ---------- QA-04: 추천 품질 — 스타일·메뉴 분리 · 식사 구성 · 안전 완화 금지 ----------
  C('Q1-24', '[QA-04] 음식 스타일과 개별 메뉴 분리 — 스타일 선호와 메뉴 지정 좋아함을 다른 문구·kind 로 표기', function (A, M, ctx) {
    var g = guide(M, ctx, [card('u1', { likes: ['프렌치', '프렌치 코스'] })]);
    var c = g.internal.candidates.filter(function (c) { return c.id === 'menu-french-course'; })[0];
    A.ok(c && c.reason.some(function (r) { return r.kind === 'style'; }) && c.reason.some(function (r) { return r.kind === 'menu'; }));
    var vc = g.view.sections.filter(function (s) { return s.id === 'good-match'; })[0].cards.filter(function (c) { return c.id === 'menu-french-course'; })[0];
    A.ok(vc.reason.indexOf('프렌치 스타일 · 1명') >= 0);
    A.ok(vc.reason.indexOf('프렌치 코스 메뉴 좋아함 · 1명') >= 0);
  });
  C('Q1-25', '[QA-04] 프렌치 선호 → 디저트는 최대 1개 · 첫 후보는 메인 · 디저트 위주 추천 0', function (A, M, ctx) {
    var g = guide(M, ctx, [card('u1', { likes: ['프렌치'] })]);
    var cs = g.internal.candidates;
    A.ok(cs.length >= 2);
    A.eq(cs[0].courseRole, 'main');
    A.ok(cs.filter(function (c) { return c.courseRole === 'dessert'; }).length <= 1);
    A.ok(cs.filter(function (c) { return c.courseRole === 'main'; }).length >= 2);
    A.eq(cs.every(function (c) { return c.courseLabel && c.courseLabel.length > 0; }), true);
  });
  C('Q1-26', '[QA-04] 메인·전채·사이드 구성 고려 — 한식 선호 후보에 여러 역할이 섞이고 courseLabel 이 붙는다', function (A, M, ctx) {
    var g = guide(M, ctx, [card('u1', { likes: ['한식'] })]);
    var roles = {}; g.internal.candidates.forEach(function (c) { roles[c.courseRole] = (roles[c.courseRole] || 0) + 1; });
    A.ok(Object.keys(roles).length >= 2, JSON.stringify(roles));
    A.ok(roles.main >= 1);
    var vc = g.view.sections.filter(function (s) { return s.id === 'good-match'; })[0].cards;
    A.ok(vc.every(function (c) { return c.courseLabel && c.courseDescription === undefined && ['메인', '전채', '사이드·기타', '디저트'].indexOf(c.courseLabel) >= 0; }));
  });
  C('Q1-27', '[QA-04] 추천 수를 채우기 위한 안전 완화 금지 — 안전 차단 메뉴는 후보 5개 미만이어도 재진입 0', function (A, M, ctx) {
    var ms = [
      item({ id: 'bad1', name: '버터 요리', styleIds: ['french'], categoryIds: ['meat'], contains: [{ termKey: 'butter' }], dataCompleteness: 'verified' }),
      item({ id: 'bad2', name: '크림 요리', styleIds: ['french'], categoryIds: ['meat'], contains: [{ termKey: 'cream' }], dataCompleteness: 'verified' }),
      item({ id: 'ok1', name: '좋은 요리1', styleIds: ['french'], categoryIds: ['meat'], dataCompleteness: 'verified' }),
      item({ id: 'ok2', name: '좋은 요리2', styleIds: ['french'], categoryIds: ['dessert'], dataCompleteness: 'verified' })
    ];
    var g = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['우유'], likes: ['프렌치'] })], {}, miniCat(ctx, ms));
    A.ok(g.internal.candidates.length < 5);
    A.eq(g.internal.candidates.some(function (c) { return c.id === 'bad1' || c.id === 'bad2'; }), false);
    A.eq(g.internal.checkNeededCandidates.some(function (c) { return c.id === 'bad1' || c.id === 'bad2'; }), false);
  });
  C('Q1-28', '[QA-04] Must Avoid → Good Match → 확인 필요 후보 순서 · 한 줄 요약도 Must Avoid 먼저', function (A, M, ctx) {
    var g = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['새우'], likes: ['프렌치'] })]);
    var ids = g.view.sections.map(function (s) { return s.id; });
    A.ok(ids.indexOf('must-avoid') < ids.indexOf('good-match'));
    A.ok(ids.indexOf('good-match') < ids.indexOf('check-needed-candidates'));
    A.eq(g.view.summaryLine.indexOf('Must Avoid'), 0);
    A.ok(g.view.summaryLine.indexOf('Must Avoid') < g.view.summaryLine.indexOf('확인 필요 후보'));
    A.ok(g.view.sections.filter(function (s) { return s.id === 'check-needed-candidates'; })[0].note.indexOf('Taste Match 가 아닙니다') >= 0);
  });
  C('Q1-29', '[QA-04] 확인 필요 후보 카드에는 범위별 확인 사항을 담고, Good Match 카드에는 Good Match 표시가 없다', function (A, M, ctx) {
    var g = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['새우'], likes: ['프렌치', '일식'] })]);
    var cn = g.view.sections.filter(function (s) { return s.id === 'check-needed-candidates'; })[0].cards;
    A.ok(cn.length > 0);
    A.ok(cn.every(function (c) { return c.tier === 'check_needed' && c.checkItems.length > 0; }));
    A.ok(g.view.sections.filter(function (s) { return s.id === 'good-match'; })[0].cards.every(function (c) { return c.tier === 'good_match'; }));
  });

  /* ================================================================ QA round 2 (2026-12-25) — 차분 추론 2차 보강 Q2 */
  function q2Base() {
    return [
      card('u1', { likes: ['프렌치', '일식'], avoids: ['고수'], drinkPrefs: ['와인'], notes: ['조용한 자리'] }),
      card('u2', { likes: ['프렌치'], avoids: ['고수'], drinkPrefs: ['사케'], notes: ['코스 요리 선호'] }),
      card('u3', { likes: ['프렌치', '이탈리안'], avoids: ['내장'], noAlcohol: true })
    ];
  }
  function q2With(base, idx, allergy) {
    return base.map(function (c, i) {
      if (i !== idx) return c;
      return card(c.userId, { likes: c.likes, avoids: c.avoids, drinkPrefs: c.drinkPrefs, notes: c.notes, noAlcohol: c.noAlcohol, allergyState: allergy.state || 'none', allergies: allergy.allergies || [] });
    });
  }
  function q2Diff(A, M, ga, gb, label) {
    A.eq(M.canonicalJSON(ga.share), M.canonicalJSON(gb.share), label + ' canonicalJSON');
    A.eq(JSON.stringify(ga.share), JSON.stringify(gb.share), label + ' JSON');
    A.eq(ga.shareText, gb.shareText, label + ' shareText');
    A.eq(ga.view.preview.previewText, gb.view.preview.previewText, label + ' previewText');
    A.eq(ga.view.preview.signature, gb.view.preview.signature, label + ' signature');
    A.eq(ga.share.menuNames.length, 0); A.eq(gb.share.menuNames.length, 0);
    A.deep(ga.share.notices, gb.share.notices);
    A.ok(M.checkForbidden(ga.shareText).ok);
  }

  C('Q2-01', '[QA round 2] 반례① 알레르기 미입력 → 신규 공개 — 외부 요약 canonicalJSON·shareText 완전 동일(메뉴 0 · 고정 고지) · 내부 화면은 달라짐(안전 유지)', function (A, M, ctx) {
    var base = q2Base();
    var gNone = guide(M, ctx, base);
    var gDis = guide(M, ctx, q2With(base, 0, { state: 'disclosed', allergies: ['새우', '땅콩'] }));
    q2Diff(A, M, gNone, gDis, 'none→disclosed');
    A.eq(gDis.shareText.indexOf('새우'), -1); A.eq(gDis.shareText.indexOf('땅콩'), -1);
    A.ok(gDis.internal.mustAvoid.some(function (x) { return x.label === '새우'; }));
    A.ok(gNone.internal.mustAvoid.every(function (x) { return x.sources.indexOf('allergy') < 0; }));
    A.ok(gNone.internal.candidates.length > 0);
  });
  C('Q2-02', '[QA round 2] 반례② 비공개 → 공개 — 외부 요약 완전 동일 · 알레르기 원문 0 · 미리보기 서명 동일', function (A, M, ctx) {
    var base = q2Base();
    var gPriv = guide(M, ctx, q2With(base, 1, { state: 'private' }));
    var gDis = guide(M, ctx, q2With(base, 1, { state: 'disclosed', allergies: ['새우'] }));
    A.eq(gPriv.view.flags.allergyUnconfirmed, true); A.eq(gDis.view.flags.allergyUnconfirmed, false);
    q2Diff(A, M, gPriv, gDis, 'private→disclosed');
    A.eq(gDis.shareText.indexOf('새우'), -1);
  });
  C('Q2-03', '[QA round 2] 반례③ 공개 A → 공개 B(새우→땅콩) — 외부 요약 완전 동일', function (A, M, ctx) {
    var base = q2Base();
    var ga = guide(M, ctx, q2With(base, 0, { state: 'disclosed', allergies: ['새우'] }));
    var gb = guide(M, ctx, q2With(base, 0, { state: 'disclosed', allergies: ['땅콩'] }));
    q2Diff(A, M, ga, gb, 'A→B');
    A.eq((ga.shareText + gb.shareText).indexOf('새우'), -1); A.eq((ga.shareText + gb.shareText).indexOf('땅콩'), -1);
  });
  C('Q2-04', '[QA round 2] 반례④ 공개 → 동의 철회 — 외부 요약 완전 동일 · 철회 즉시 내부 계산에서는 Must Avoid 제거', function (A, M, ctx) {
    var base = q2Base();
    var gDis = guide(M, ctx, q2With(base, 0, { state: 'disclosed', allergies: ['새우'] }));
    var gPriv = guide(M, ctx, q2With(base, 0, { state: 'private' }));
    q2Diff(A, M, gDis, gPriv, 'disclosed→private');
    A.eq(gDis.internal.mustAvoid.some(function (x) { return x.label === '새우'; }), true);
    A.eq(gPriv.internal.mustAvoid.some(function (x) { return x.label === '새우'; }), false);
  });
  C('Q2-05', '[QA round 2] 반례⑤ 동의 철회 → 재동의 — 직전 공개·미입력·재동의 모두 외부 요약 동일', function (A, M, ctx) {
    var base = q2Base();
    var gNone = guide(M, ctx, base);
    var gPriv = guide(M, ctx, q2With(base, 1, { state: 'private' }));
    var gAgain = guide(M, ctx, q2With(base, 1, { state: 'disclosed', allergies: ['새우'] }));
    q2Diff(A, M, gPriv, gAgain, 'withdraw→reconsent');
    q2Diff(A, M, gNone, gAgain, 'none→reconsent');
  });
  C('Q2-06', '[QA round 2] 반례⑥ 미분류 알레르기(B1) → 분류된 알레르기 — 게이트·상태와 무관하게 외부 요약 완전 동일 · likeLabels 유지', function (A, M, ctx) {
    var base = q2Base();
    var gNone = guide(M, ctx, base);
    var gUnc = guide(M, ctx, q2With(base, 0, { state: 'disclosed', allergies: ['모름'] }));
    var gCls = guide(M, ctx, q2With(base, 0, { state: 'disclosed', allergies: ['새우'] }));
    A.eq(gUnc.view.gate.id, 'B1'); A.eq(gCls.view.gate.id !== 'B1', true);
    q2Diff(A, M, gNone, gUnc, 'none→unclassified');
    q2Diff(A, M, gUnc, gCls, 'unclassified→classified');
    A.ok(gUnc.share.likeLabels.length > 0); A.deep(gUnc.share.likeLabels, gNone.share.likeLabels);
    A.deep(gUnc.share.drinkLabels, gNone.share.drinkLabels);
  });
  C('Q2-07', '[QA round 2] 반례⑦ 1인·2인·3인 및 일반 규모(8인) 모임 — 동일 비민감 입력이면 외부 요약 동일 · 숫자 0 · 단일 카드 경고는 내부 미리보기 전용', function (A, M, ctx) {
    function grp(n) {
      var arr = [];
      for (var i = 1; i <= n; i++) arr.push(card('u' + i, { likes: ['프렌치', '일식'], avoids: ['고수'], drinkPrefs: ['와인'], notes: ['조용한 자리'], allergyState: 'disclosed', allergies: ['새우'] }));
      return arr;
    }
    var gs = [1, 2, 3, 8].map(function (n) { return guide(M, ctx, grp(n)); });
    gs.forEach(function (g) {
      A.eq(M.canonicalJSON(g.share), M.canonicalJSON(gs[0].share));
      A.eq(g.shareText, gs[0].shareText);
      A.deep(scanNumbers(g.share, []), []);
      A.ok(!/\d+\s*(명|장|건)/.test(g.shareText));
      A.eq(g.shareText.indexOf('명함'), -1);
    });
    A.eq(gs[0].view.preview.singleCardNotice, M.NOTICE_SINGLE_CARD);
    A.eq(gs[1].view.preview.singleCardNotice, null);
    A.eq(gs[3].view.preview.singleCardNotice, null);
  });
  C('Q2-08', '[QA round 2] 반례⑧ 복수 참석자의 알레르기 공개·변경·철회 — 세 상태의 외부 요약 완전 동일', function (A, M, ctx) {
    var base = q2Base();
    var sA = q2With(q2With(base, 0, { state: 'disclosed', allergies: ['새우'] }), 1, { state: 'disclosed', allergies: ['땅콩'] });
    var sB = q2With(q2With(base, 0, { state: 'private' }), 1, { state: 'disclosed', allergies: ['밀'] });
    sB = q2With(sB, 2, { state: 'disclosed', allergies: ['우유'] });
    var sC = base;
    var ga = guide(M, ctx, sA), gb = guide(M, ctx, sB), gc = guide(M, ctx, sC);
    q2Diff(A, M, ga, gb, 'multi-A→B');
    q2Diff(A, M, gb, gc, 'multi-B→C');
    ['새우', '땅콩', '우유'].forEach(function (w) { A.eq((ga.shareText + gb.shareText + gc.shareText).indexOf(w), -1, w); });
  });
  C('Q2-09', '[QA round 2] 반례⑨ 미리보기 생성 후 권한 변경(공개→비공개·미입력→공개) — 미리보기 서명·텍스트·교체 요약 동일(재현 가능한 변경 없음)', function (A, M, ctx) {
    var base = q2Base();
    var gDis = guide(M, ctx, q2With(base, 0, { state: 'disclosed', allergies: ['새우'] }));
    var gPriv = guide(M, ctx, q2With(base, 0, { state: 'private' }));
    var gNone = guide(M, ctx, base);
    var gDis2 = guide(M, ctx, q2With(base, 0, { state: 'disclosed', allergies: ['새우', '땅콩'] }));
    A.eq(M.verifyPreview(gDis.view.preview.signature, gPriv.share).ok, true);
    A.eq(M.verifyPreview(gNone.view.preview.signature, gDis2.share).ok, true);
    A.eq(gDis.view.preview.previewText, gPriv.shareText);
    A.eq(gDis.view.preview.previewText, gDis2.shareText);
    // 비교 기준: 비민감 내용이 바뀌면(선호 추가) 서명 불일치 → 무효화·재확인 경로가 살아 있음
    var gLikes = guide(M, ctx, q2With(base, 0, { state: 'disclosed', allergies: ['새우'] }).map(function (c) { return c.userId === 'u1' ? card('u1', { likes: ['프렌치', '일식', '스페인'], avoids: ['고수'], drinkPrefs: ['와인'], notes: ['조용한 자리'], allergyState: 'disclosed', allergies: ['새우'] }) : c; }));
    A.eq(M.verifyPreview(gDis.view.preview.signature, gLikes.share).ok, false);
    A.ok(gLikes.shareText !== gDis.shareText);
  });
  C('Q2-10', '[QA round 2] 반례⑩ 공유/복사 직전 권한 변경 — 복사 대상 텍스트가 변경 전 미리보기와 같은 민감정보 0 텍스트', function (A, M, ctx) {
    var base = q2Base();
    var gPreview = guide(M, ctx, q2With(base, 0, { state: 'private' }));
    var fresh = guide(M, ctx, q2With(base, 0, { state: 'disclosed', allergies: ['새우'] }));
    var v = M.verifyPreview(gPreview.view.preview.signature, fresh.share);
    A.eq(v.ok, true);
    A.eq(fresh.shareText, gPreview.view.preview.previewText);
    ['새우', '알레르기 보유', '미확인'].forEach(function (w) { A.eq(fresh.shareText.indexOf(w), -1, w); });
    A.eq(fresh.share.menuNames.length, 0);
  });
  C('Q2-11', '[QA round 2] 외부 요약 화이트리스트·고정 문구 — 키 9종 · notices 고정 3종 · 숫자 0 · 금지 키 0 · 금지 표현 0', function (A, M, ctx) {
    var g = guide(M, ctx, q2With(q2Base(), 0, { state: 'disclosed', allergies: ['새우'] }));
    A.eq(Object.keys(g.share).sort().join(','), 'avoidLabels,diningLabels,drinkLabels,footer,header,likeLabels,menuNames,noAlcohol,notices');
    A.deep(g.share.notices, [M.SHARE_RESERVATION_NOTICE, M.SHARE_ALLERGY_NOTICE, M.SHARE_MENUS_OMITTED_NOTICE]);
    A.deep(scanNumbers(g.share, []), []);
    A.deep(scanKeys(g.share, ['userId', 'uniqueUsers', 'rawKey', 'rawKeys', 'handle', 'sources', 'allergies', 'allergyItems'], []), []);
    A.eq(JSON.stringify(g.share).indexOf('allerg'), -1);
    A.ok(M.checkForbidden(g.shareText).ok); A.ok(M.checkGuaranteePhrases(g.shareText).ok);
    A.ok(g.shareText.indexOf(M.NOTICE_IRREVOCABLE) >= 0 || g.shareText.indexOf('철회할 수 없습니다') >= 0);
    A.ok(g.shareText.split('\n').length <= 15);
  });
  C('Q2-12', '[QA round 2] 외부 메뉴 생략은 안전 완화가 아님 — 내부 Must Avoid·확인 필요 후보 판정은 그대로 유지', function (A, M, ctx) {
    var g = guide(M, ctx, q2With(q2Base(), 0, { state: 'disclosed', allergies: ['새우'] }));
    A.eq(g.view.sections[0].id, 'must-avoid');
    A.ok(g.view.sections[0].items.some(function (i) { return i.label === '새우'; }));
    A.eq(g.internal.candidates.length, 0);
    A.ok(g.internal.checkNeededCandidates.length > 0);
    A.ok(g.internal.checkNeededCandidates.every(function (c) { return c.tier === 'check_needed'; }));
    A.eq(g.share.menuNames.length, 0);
    // 쌀국수×밀 — 구성요소별 확인 필요 후보 유지(QA-01)
    var gRice = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['밀'], likes: ['중식'] })]);
    A.eq(gRice.internal.candidates.some(function (c) { return c.name === '쌀국수'; }), false);
    A.ok(gRice.internal.checkNeededCandidates.some(function (c) { return c.name === '쌀국수' && c.scopeNotes && c.scopeNotes.length > 0; }));
  });
  C('Q2-13', '[QA round 3 개정] avoidLabels 는 avoids 입력만 반영 — 알레르기 공개가 회피 라벨을 추가·삭제하지 않음 · 알레르기 사전 일치 라벨은 외부 요약에서 제외(내부 회피 목록 유지)', function (A, M, ctx) {
    var base = q2Base();
    var g1 = guide(M, ctx, q2With(base, 1, { state: 'none' }));
    var g2 = guide(M, ctx, q2With(base, 1, { state: 'disclosed', allergies: ['새우', '땅콩'] }));
    A.deep(g1.share.avoidLabels, g2.share.avoidLabels);
    A.ok(g2.share.avoidLabels.indexOf('고수') >= 0); A.ok(g2.share.avoidLabels.indexOf('내장') >= 0);
    A.eq(g2.share.avoidLabels.indexOf('새우'), -1); A.eq(g2.share.avoidLabels.indexOf('땅콩'), -1);
    // QA-23: 회피 입력에 알레르기 사전 재료명(새우)이 있어도 외부 요약에서는 제외하고, 알레르기 공개 여부와 무관하게 동일하다.
    var c1 = [card('u1', { likes: ['프렌치'], avoids: ['새우'] }), card('u2', { likes: ['프렌치'] })];
    var c2 = [card('u1', { likes: ['프렌치'], avoids: ['새우'] }), card('u2', { likes: ['프렌치'], allergyState: 'disclosed', allergies: ['새우'] })];
    var ga = guide(M, ctx, c1), gb = guide(M, ctx, c2);
    A.eq(ga.share.avoidLabels.indexOf('새우'), -1); A.deep(ga.share.avoidLabels, gb.share.avoidLabels);
    A.eq(M.canonicalJSON(ga.share), M.canonicalJSON(gb.share));
    A.ok(ga.internal.betterAvoid.some(function (x) { return x.label === '새우' && x.sources.indexOf('avoid') >= 0; }));
  });
  C('Q2-14', '[QA round 2] likeLabels·drinkLabels·diningLabels·noAlcohol 는 게이트(B1)·알레르기 상태와 무관하게 동일', function (A, M, ctx) {
    var base = q2Base();
    var gNone = guide(M, ctx, base);
    var gB1 = guide(M, ctx, q2With(base, 0, { state: 'disclosed', allergies: ['모름'] }));
    var gPriv = guide(M, ctx, q2With(base, 0, { state: 'private' }));
    [gB1, gPriv].forEach(function (g) {
      A.deep(g.share.likeLabels, gNone.share.likeLabels);
      A.deep(g.share.drinkLabels, gNone.share.drinkLabels);
      A.deep(g.share.diningLabels, gNone.share.diningLabels);
      A.eq(g.share.noAlcohol, gNone.share.noAlcohol);
    });
    A.ok(gNone.share.likeLabels.length > 0); A.ok(gNone.share.drinkLabels.length > 0); A.ok(gNone.share.diningLabels.length > 0);
    A.eq(gNone.share.noAlcohol, true);
  });

  /* ================================================================ QA round 3 (2026-12-25) — P1-1~4 · QA-22~25 */

  // ---------- QA-22: 음료 추천 안전성 통일 (음식과 동일 — 알레르기 미확인 → 확인 필요 후보 / B1 보류) ----------
  C('R3-22-01', '[QA round 3 QA-22] 알레르기 미확인(비공개) 참석자 → 음료 일반 추천 0 · 확인 필요 후보(주류·논알코올) · 음식도 Taste Match 0 · 확인 필요 후보', function (A, M, ctx) {
    var cards = [
      card('u1', { allergyState: 'not_disclosed', likes: ['프렌치'], drinkPrefs: ['와인'] }),
      card('u2', { allergyState: 'none', likes: ['프렌치'], drinkPrefs: ['사케'] })
    ];
    var g = guide(M, ctx, cards);
    A.eq(g.view.flags.allergyUnconfirmed, true);
    A.eq(g.internal.drinkGuide.recommendationTier, 'check_needed');
    A.eq(g.internal.drinkGuide.recommendedAlcohol.length, 0);
    A.eq(g.internal.drinkGuide.recommendedNoAlcohol.length, 0);
    A.ok(g.internal.drinkGuide.checkNeededAlcohol.some(function (x) { return x.id === 'wine-red'; }));
    A.ok(g.internal.drinkGuide.checkNeededAlcohol.some(function (x) { return x.id === 'sake'; }));
    A.ok(g.internal.drinkGuide.checkNeededNoAlcohol.some(function (x) { return x.id === 'sparkling-water'; }));
    A.ok(g.internal.drinkGuide.checkNeededNoAlcohol.some(function (x) { return x.id === 'tea'; }));
    var dsec = g.view.sections.find(function (s) { return s.id === 'drink-guide'; });
    var labels = dsec.items.map(function (i) { return i.label; }).join('\n');
    A.ok(labels.indexOf('확인 필요 후보(주류):') >= 0);
    A.ok(labels.indexOf('확인 필요 후보(논알코올):') >= 0);
    A.eq(labels.indexOf('추천 주류:'), -1); A.eq(labels.indexOf('추천 논알코올:'), -1);
    A.ok(labels.indexOf(M.DRINK_CHECK_NEEDED_NOTE) >= 0);
    A.ok(dsec.items.some(function (i) { return i.note === '알레르기 미확인 — 확인 필요'; }));
    // 음식도 같은 원칙 — 일반 추천(Taste Match) 0 · 모두 확인 필요 후보
    A.eq(g.view.sections.find(function (s) { return s.id === 'good-match'; }).cards.length, 0);
    A.ok(g.internal.checkNeededCandidates.length > 0 && g.internal.checkNeededCandidates.every(function (c) { return c.tier === 'check_needed'; }));
  });
  C('R3-22-02', '[QA round 3 QA-22] 대조군 — 전원 명시적 없음(explicit none) → 일반 추천 유지 · 확인 필요 후보 0', function (A, M, ctx) {
    var cards = [
      card('u1', { allergyState: 'none', likes: ['프렌치'], drinkPrefs: ['와인'] }),
      card('u2', { allergyState: 'none', likes: ['프렌치'], drinkPrefs: ['사케'] })
    ];
    var g = guide(M, ctx, cards);
    A.eq(g.view.flags.allergyUnconfirmed, false);
    A.eq(g.internal.drinkGuide.recommendationTier, 'recommended');
    A.ok(g.internal.drinkGuide.recommendedAlcohol.some(function (x) { return x.id === 'wine-red'; }));
    A.ok(g.internal.drinkGuide.recommendedNoAlcohol.some(function (x) { return x.id === 'sparkling-water'; }));
    A.eq(g.internal.drinkGuide.checkNeededAlcohol.length, 0); A.eq(g.internal.drinkGuide.checkNeededNoAlcohol.length, 0);
    var labels = g.view.sections.find(function (s) { return s.id === 'drink-guide'; }).items.map(function (i) { return i.label; }).join('\n');
    A.ok(labels.indexOf('추천 주류:') >= 0); A.ok(labels.indexOf('추천 논알코올:') >= 0);
    A.eq(labels.indexOf('확인 필요 후보'), -1);
  });
  C('R3-22-03', '[QA round 3 QA-22] 상태별 — 미입력/비공개/이상(disclosed 공백)/철회 → 확인 필요 후보 · 재동의(공개) → 일반 추천 · B1 → 보류', function (A, M, ctx) {
    function gWith(a, b) {
      return guide(M, ctx, [
        card('u1', Object.assign({ likes: ['프렌치'], drinkPrefs: ['와인'] }, a)),
        card('u2', Object.assign({ likes: ['프렌치'], drinkPrefs: ['사케'] }, b || { allergyState: 'none' }))
      ]);
    }
    var gPriv = gWith({ allergyState: 'not_disclosed' });
    var gAnom = gWith({ allergyState: 'disclosed', allergies: [''] });
    var gWithdraw = gWith({ allergyState: 'not_disclosed' });
    var gReconsent = gWith({ allergyState: 'disclosed', allergies: ['새우'] });
    var gB1 = gWith({ allergyState: 'disclosed', allergies: ['모름'] });
    [gPriv, gAnom, gWithdraw].forEach(function (g) {
      A.eq(g.view.flags.allergyUnconfirmed, true);
      A.eq(g.internal.drinkGuide.recommendationTier, 'check_needed');
      A.eq(g.internal.drinkGuide.recommendedAlcohol.length + g.internal.drinkGuide.recommendedNoAlcohol.length, 0);
      A.ok(g.internal.drinkGuide.checkNeededAlcohol.length > 0 && g.internal.drinkGuide.checkNeededNoAlcohol.length > 0);
      A.eq(g.view.sections.find(function (s) { return s.id === 'good-match'; }).cards.length, 0);
    });
    A.eq(gReconsent.view.flags.allergyUnconfirmed, false);
    A.eq(gReconsent.internal.drinkGuide.recommendationTier, 'recommended');
    A.eq(gReconsent.internal.drinkGuide.checkNeededAlcohol.length + gReconsent.internal.drinkGuide.checkNeededNoAlcohol.length, 0);
    // 재동의(공개 알레르기 있음) → 음료는 상태 기반 판정(함유 가능성·재료 부족은 추천에서 제외) · 확인 필요 후보로 강제 분류되지 않는다
    A.ok(gReconsent.internal.drinkGuide.possible.length > 0);
    A.eq(gB1.view.gate.id, 'B1'); A.eq(gB1.internal.drinkGuide.recommendationTier, 'held');
    A.eq(gB1.internal.drinkGuide.recommendedAlcohol.length + gB1.internal.drinkGuide.recommendedNoAlcohol.length + gB1.internal.drinkGuide.checkNeededAlcohol.length + gB1.internal.drinkGuide.checkNeededNoAlcohol.length, 0);
    A.eq(gB1.internal.candidates.length + gB1.internal.checkNeededCandidates.length, 0);
    // 음식 tier 과 음료 tier 는 같은 allergyUnconfirmed 원칙을 따른다 (미확인 → 확인 필요 / 확인됨 → 일반 추천)
    A.eq(gPriv.view.flags.allergyUnconfirmed, gPriv.internal.drinkGuide.recommendationTier === 'check_needed');
    A.eq(gReconsent.view.flags.allergyUnconfirmed, gReconsent.internal.drinkGuide.recommendationTier === 'check_needed');
  });
  C('R3-22-04', '[QA round 3 QA-22] B1 미분류 알레르기 → 음식·음료 맞춤 추천 모두 보류(추천·확인 필요 후보 0)', function (A, M, ctx) {
    var g = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['모름'], likes: ['프렌치'], drinkPrefs: ['와인'] })]);
    A.eq(g.view.gate.id, 'B1');
    A.eq(g.internal.drinkGuide.recommendationTier, 'held');
    A.eq(g.internal.drinkGuide.recommendedAlcohol.length + g.internal.drinkGuide.recommendedNoAlcohol.length + g.internal.drinkGuide.checkNeededAlcohol.length + g.internal.drinkGuide.checkNeededNoAlcohol.length, 0);
    var dsec = g.view.sections.find(function (s) { return s.id === 'drink-guide'; });
    A.ok(dsec.items.some(function (i) { return i.label.indexOf('맞춤 음료 추천을 보류') >= 0; }));
    A.eq(dsec.items.some(function (i) { return i.label.indexOf('추천 주류') >= 0 || i.label.indexOf('확인 필요 후보') >= 0; }), false);
    A.eq(g.internal.candidates.length + g.internal.checkNeededCandidates.length, 0);
  });
  C('R3-22-05', '[QA round 3 QA-22] 주류/논알코올 동일 판정 — 우유 칵테일 contains · 밀 맥주/무알코올 맥주 possible · 견과류 음료 contains · 탄산수·차 제공 방식 불확실 → 추천 0', function (A, M, ctx) {
    var milkCocktail = item({ id: 'milk-cocktail', name: '밀크 칵테일', kind: 'alcohol', styleIds: [], contains: [{ termKey: 'milk' }], dataCompleteness: 'partial' });
    var nutLatte = item({ id: 'almond-latte', name: '아몬드 라테', kind: 'no_alcohol', styleIds: [], contains: [{ termKey: 'almond' }], dataCompleteness: 'partial' });
    var cat = miniCat(ctx, ctx.cat.menus, ctx.cat.drinks.concat([milkCocktail, nutLatte]));
    var gMilk = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['우유'], likes: ['프렌치'], drinkPrefs: ['와인', '칵테일'] })], {}, cat);
    A.ok(gMilk.internal.drinkGuide.mustAvoid.some(function (x) { return x.label === '밀크 칵테일'; }));
    A.ok(gMilk.internal.drinkGuide.insufficient.some(function (x) { return x.label === '칵테일'; }));
    A.eq(gMilk.internal.drinkGuide.recommendedAlcohol.some(function (x) { return x.id === 'milk-cocktail' || x.id === 'cocktail'; }), false);
    var gWheat = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['밀'], likes: ['프렌치'], drinkPrefs: ['맥주'] })]);
    A.eq(gWheat.internal.drinkGuide.recommendedAlcohol.some(function (x) { return x.id === 'beer'; }), false);
    A.eq(gWheat.internal.drinkGuide.recommendedNoAlcohol.some(function (x) { return x.id === 'zero-beer' || x.id === 'sparkling-water' || x.id === 'tea'; }), false);
    A.ok(gWheat.internal.drinkGuide.possible.some(function (x) { return x.label === '맥주'; }));
    A.ok(gWheat.internal.drinkGuide.possible.some(function (x) { return x.label === '탄산수'; }));
    A.ok(gWheat.internal.drinkGuide.possible.some(function (x) { return x.label === '차'; }));
    var gNut = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['견과류'], likes: ['프렌치'], drinkPrefs: ['논알코올'] })], {}, cat);
    A.ok(gNut.internal.drinkGuide.mustAvoid.some(function (x) { return x.label === '아몬드 라테'; }));
    A.eq(gNut.internal.drinkGuide.recommendedNoAlcohol.some(function (x) { return x.id === 'almond-latte'; }), false);
  });

  // ---------- QA-23: 외부 요약 알레르기 사전 재료명 제외 (상태 무관 · 내부 유지) ----------
  C('R3-23-01', '[QA round 3 QA-23] avoids=[새우] → 외부 요약 avoidLabels·shareText에서 제외 · 내부 화면 회피 표현 유지 · 중립 안내', function (A, M, ctx) {
    var g = guide(M, ctx, [card('u1', { likes: ['프렌치'], avoids: ['새우', '고수'] }), card('u2', { likes: ['프렌치'], avoids: ['고수'] })]);
    A.eq(g.share.avoidLabels.indexOf('새우'), -1);
    A.ok(g.share.avoidLabels.indexOf('고수') >= 0);
    A.eq(g.shareText.indexOf('새우'), -1); A.ok(g.shareText.indexOf('고수') >= 0);
    A.ok(g.internal.betterAvoid.some(function (x) { return x.label === '새우' && x.sources.indexOf('avoid') >= 0; }));
    A.ok(JSON.stringify(g.view).indexOf('피해 주실 재료: 고수, 새우') >= 0);
    A.deep(g.internal.shareExcluded.avoidLabels, ['새우']);
    // 알레르기 상태와 무관 — 공개/비공개/철회/재동의 모두 같은 외부 요약
    var sA = guide(M, ctx, [card('u1', { likes: ['프렌치'], avoids: ['새우', '고수'], allergyState: 'disclosed', allergies: ['새우'] }), card('u2', { likes: ['프렌치'], avoids: ['고수'] })]);
    var sB = guide(M, ctx, [card('u1', { likes: ['프렌치'], avoids: ['새우', '고수'], allergyState: 'not_disclosed' }), card('u2', { likes: ['프렌치'], avoids: ['고수'] })]);
    A.eq(M.canonicalJSON(g.share), M.canonicalJSON(sA.share));
    A.eq(M.canonicalJSON(g.share), M.canonicalJSON(sB.share));
    // 중립 안내(특정 참석자·상태 연결 없음)
    A.ok(g.view.preview.allergenDictNotice.indexOf('실제 알레르기라면 별도 알레르기 항목에 등록') >= 0);
    A.ok(JSON.stringify(g.view).indexOf(M.NOTICE_ALLERGEN_DICT_OMITTED) >= 0);
    A.eq(g.view.preview.allergenDictNotice.indexOf('비공개'), -1);
    A.eq(g.view.preview.allergenDictNotice.indexOf('미확인'), -1);
  });
  C('R3-23-02', '[QA round 3 QA-23] likes=[새우] · likes=[새우 빼고] → likeLabels·avoidLabels에서 제외 · 내부 선호/회피 유지', function (A, M, ctx) {
    var g1 = guide(M, ctx, [card('u1', { likes: ['프렌치', '새우'] }), card('u2', { likes: ['프렌치'] })]);
    A.eq(g1.share.likeLabels.indexOf('새우'), -1); A.ok(g1.share.likeLabels.indexOf('프렌치') >= 0);
    A.eq(g1.shareText.indexOf('새우'), -1);
    A.ok(g1.internal.people.some(function (p) { return p.likeTerms.some(function (t) { return t.label === '새우'; }); }));
    var g2 = guide(M, ctx, [card('u1', { likes: ['프렌치', '새우 빼고'] }), card('u2', { likes: ['프렌치'] })]);
    A.eq(g2.share.avoidLabels.indexOf('새우'), -1); A.eq(g2.shareText.indexOf('새우'), -1);
    A.ok(g2.internal.betterAvoid.some(function (x) { return x.label === '새우' && x.sources.indexOf('avoid') >= 0; }));
    // 같은 재료 중복 입력(avoids + likes 부정문) — 한 번만 제외, 남는 항목만 출력
    var g3 = guide(M, ctx, [card('u1', { likes: ['새우 빼고', '우유 빼고', '프렌치'], avoids: ['새우', '고수'] })]);
    A.eq(g3.share.avoidLabels.indexOf('새우'), -1); A.eq(g3.share.avoidLabels.indexOf('우유'), -1);
    A.deep(g3.share.avoidLabels, ['고수']);
    A.eq(g3.shareText.indexOf('새우'), -1); A.eq(g3.shareText.indexOf('우유'), -1);
  });
  C('R3-23-03', '[QA round 3 QA-23 + R3-I03 개정] 별칭·그룹·복합 재료명 제외 / 복합 표현·키워드 포함 메뉴명도 외부 요약 제외(R3-I03) / 일반 취향·비민감 메뉴명·스타일은 유지', function (A, M, ctx) {
    function avoidLabelsOf(v) { return guide(M, ctx, [card('u1', { likes: ['프렌치'], avoids: [v] })]).share.avoidLabels; }
    ['쉬림프', 'shrimp', '대하', '갑각류', '조개류(굴, 전복, 홍합을 포함한다)', '알류(가금류만 해당한다)', '계란', '우유', '밀크', '땅콩버터', '새우젓', '두부', '간장'].forEach(function (w) {
      A.deep(avoidLabelsOf(w), [], w + ' 제외');
    });
    ['고수', '내장', '오이', '보리'].forEach(function (w) { A.ok(avoidLabelsOf(w).indexOf(w) >= 0, w + ' 유지'); });
    function likeLabelsOf(v) { return guide(M, ctx, [card('u1', { likes: ['프렌치', v] })]).share.likeLabels; }
    ['새우', '아몬드', '연어', '밀'].forEach(function (w) { A.eq(likeLabelsOf(w).indexOf(w), -1, w + ' 제외'); });
    // R3-I03 개정: 알레르기 사전 키워드를 포함한 복합 메뉴명(새우튀김·생굴·토마토 파스타 등)은 외부 요약에서 제외한다.
    ['새우튀김', '생굴', '연어구이', '땅콩 닭강정', '고등어 구이', '토마토 파스타'].forEach(function (w) { A.eq(likeLabelsOf(w).indexOf(w), -1, w + ' R3-I03 제외'); });
    // 비민감 메뉴명·스타일은 과잉 필터링하지 않는다.
    ['일식', '이탈리안', '한식', '사시미', '볶음밥', '버섯 리조또'].forEach(function (w) { A.ok(likeLabelsOf(w).indexOf(w) >= 0, w + ' 유지(오탐 0)'); });
  });
  C('R3-23-04', '[QA round 3 QA-23] 공개/비공개/철회/재동의 · 중복 입력 — 외부 요약 완전 동일(차분 추론 0 유지) · 9키 화이트리스트·고정 안내 유지', function (A, M, ctx) {
    function mk(st, al) { return [card('u1', { likes: ['프렌치', '새우'], avoids: ['새우', '고수'], drinkPrefs: ['와인'], allergyState: st, allergies: al || [] }), card('u2', { likes: ['프렌치'], avoids: ['고수'] })]; }
    var gOpen = guide(M, ctx, mk('disclosed', ['새우']));
    var gPriv = guide(M, ctx, mk('not_disclosed'));
    var gNone = guide(M, ctx, mk('none'));
    [gPriv, gNone].forEach(function (g) { A.eq(M.canonicalJSON(g.share), M.canonicalJSON(gOpen.share)); A.eq(g.shareText, gOpen.shareText); });
    A.eq(Object.keys(gOpen.share).sort().join(','), 'avoidLabels,diningLabels,drinkLabels,footer,header,likeLabels,menuNames,noAlcohol,notices');
    A.deep(gOpen.share.notices, [M.SHARE_RESERVATION_NOTICE, M.SHARE_ALLERGY_NOTICE, M.SHARE_MENUS_OMITTED_NOTICE]);
    A.deep(gOpen.share.avoidLabels, ['고수']);
    A.eq(gOpen.share.likeLabels.indexOf('새우'), -1);
    A.eq(gOpen.shareText.indexOf('새우'), -1);
  });
  C('R3-23-05', '[QA round 3 QA-23] 1인·소규모 모임 — 제외 결과·shareText 동일 · 공개 수/인원수 누설 0', function (A, M, ctx) {
    function grp(n) {
      var arr = [];
      for (var i = 1; i <= n; i++) arr.push(card('g' + i, { likes: ['프렌치'], avoids: ['새우', '고수'], allergyState: 'disclosed', allergies: ['새우'] }));
      return arr;
    }
    var gs = [1, 2, 3, 8].map(function (n) { return guide(M, ctx, grp(n)); });
    gs.forEach(function (g) {
      A.eq(M.canonicalJSON(g.share), M.canonicalJSON(gs[0].share));
      A.eq(g.shareText, gs[0].shareText);
      A.eq(g.share.avoidLabels.indexOf('새우'), -1);
      A.ok(!/\d+\s*(명|장|건)/.test(g.shareText));
    });
  });

  // ---------- QA-24: Good Match → Taste Match 명칭·안전 표현 ----------
  C('R3-24-01', '[QA round 3 QA-24] Taste Match 제목·설명·안내·레시피 미검증 배지 · Good Match/오인 문구 0', function (A, M, ctx) {
    var g = guide(M, ctx, [card('u1', { allergyState: 'none', likes: ['프렌치'] }), card('u2', { allergyState: 'none', likes: ['프렌치'] })]);
    var sec = g.view.sections.find(function (s) { return s.id === 'good-match'; });
    A.eq(sec.heading, 'Taste Match');
    A.eq(sec.description, '참석자의 취향에 맞는 메뉴 후보');
    A.eq(sec.safetyNote, '주문 전 실제 재료와 조리 환경을 확인해 주세요.');
    A.ok(sec.cards.length > 0);
    A.ok(sec.cards.every(function (c) { return c.recipeVerified === false && c.badges.some(function (b) { return b.id === 'unverified' && b.label === '레시피 미검증'; }); }));
    A.ok(g.view.summaryLine.indexOf('Taste Match 후보') >= 0);
    var blob = JSON.stringify(g.view) + '\n' + g.shareText;
    A.eq(blob.indexOf('Good Match'), -1);
    A.eq(blob.indexOf('재료가 모두 확인된'), -1);
  });
  C('R3-24-02', '[QA round 3 QA-24] 빈 상태 — 확인 필요 후보만 있을 때 Taste Match 빈 문구(오인 문구 0)', function (A, M, ctx) {
    var g = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['새우'], likes: ['프렌치', '일식'] })]);
    var sec = g.view.sections.find(function (s) { return s.id === 'good-match'; });
    A.eq(sec.cards.length, 0);
    A.eq(sec.empty, '현재 조건에서 표시할 수 있는 취향 맞춤 메뉴 후보가 없어요.');
    A.eq(sec.empty.indexOf('재료가 모두 확인된'), -1);
    var cn = g.view.sections.find(function (s) { return s.id === 'check-needed-candidates'; });
    A.ok(cn.note.indexOf('Taste Match 가 아닙니다') >= 0);
    A.eq(cn.note.indexOf('Good Match'), -1);
    A.ok(cn.cards.every(function (c) { return c.badges.some(function (b) { return b.id === 'check-needed'; }) && c.badges.some(function (b) { return b.id === 'unverified'; }); }));
  });
  C('R3-24-03', '[QA round 3 QA-24] 카탈로그 전체 메뉴 recipeVerified:false → Taste Match 카드 전부 레시피 미검증 배지 · 내부 id good_match 유지', function (A, M, ctx) {
    A.ok(ctx.cat.menus.every(function (m) { return m.recipeVerified === false; }));
    var g = guide(M, ctx, [card('u1', { allergyState: 'none', likes: ['한식', '프렌치', '일식'] }), card('u2', { allergyState: 'none', likes: ['한식', '프렌치'] })]);
    var sec = g.view.sections.find(function (s) { return s.id === 'good-match'; });
    A.ok(sec.cards.length > 0);
    A.ok(sec.cards.every(function (c) { return c.tier === 'good_match' && c.badges.some(function (b) { return b.id === 'unverified'; }); }));
  });

  // ---------- QA-25: 알레르기 사전 별칭 보완 (알류·조개류 공식 표기·일상 별칭 · 법정/확장 구분 유지) ----------
  C('R3-25-01', '[QA round 3 QA-25] 알류 공식 표기·일상 별칭 → egg 시드 (그룹) · 법정 19종 구성 유지', function (A, M, ctx) {
    ['알류(가금류만 해당한다)', '알류(가금류만 해당)', '가금류의 알', '가금류 알', '계란', '달걀', '알류', '계란흰자', '계란 노른자', '달걀흰자', '노른자', '메추리알', '오리알', '에그', 'egg white', 'egg yolk', 'egg'].forEach(function (w) {
      var s = seedOf(M, ctx, w);
      A.ok(s && s.group === 'egg', w + ' → egg');
    });
    A.eq(ctx.lex.statutoryKR.items.map(function (i) { return i.id; }).join(','), 'egg,milk,buckwheat,peanut,soy,wheat,mackerel,crab,shrimp,pork,peach,tomato,sulfite,walnut,chicken,beef,squid,shellfish_kr,pine_nut');
  });
  C('R3-25-02', '[QA round 3 QA-25] 조개류 공식 표기 → mollusk/shellfish_kr subgroup · 갑각류/연체류 무분별 통합 금지', function (A, M, ctx) {
    ['조개류(굴, 전복, 홍합을 포함한다)', '조개류(굴·전복·홍합을 포함한다)', '조개류(굴, 전복, 홍합 포함)', '조개류', '조개', '조갯살'].forEach(function (w) {
      var s = seedOf(M, ctx, w);
      A.ok(s && s.group === 'mollusk' && s.subgroup === 'shellfish_kr', w + ' → shellfish_kr');
    });
    ['바지락', '굴', '전복', '홍합', '가리비'].forEach(function (w) { var s = seedOf(M, ctx, w); A.ok(s && s.group === 'mollusk', w); });
    ['오징어', '문어'].forEach(function (w) { var s = seedOf(M, ctx, w); A.ok(s && s.group === 'mollusk' && !s.subgroup, w + ' → subgroup 아님'); });
    ['새우', '게', '랍스터', '가재'].forEach(function (w) { var s = seedOf(M, ctx, w); A.ok(s && s.group === 'crustacean', w + ' → crustacean'); });
    var sh = seedOf(M, ctx, '갈릭 쉬림프');
    A.ok(!sh || sh.group !== 'egg');
  });
  C('R3-25-03', '[QA round 3 QA-25] 모호 입력 임의 매핑 금지 · B1 미분류 안전장치 유지 · LEX 검증 통과', function (A, M, ctx) {
    ['알', '가금류', '패류'].forEach(function (w) {
      var r = M.classifyAllergyString(w, ctx.lex, ctx.idx);
      A.eq(r.seeds.length, 0, w + ' 시드 0');
      A.ok(r.unclassified.length > 0, w + ' 미분류');
    });
    var g = guide(M, ctx, [card('u1', { allergyState: 'disclosed', allergies: ['알'], likes: ['프렌치'] })]);
    A.eq(g.view.gate.id, 'B1');
    A.eq(g.internal.candidates.length + g.internal.checkNeededCandidates.length, 0);
    A.ok(M.validateLexicon(ctx.lex, ctx.cat).ok);
  });

  // ---------- R3-I03: 외부 요약의 복합 표현·자유서술·범주 라벨 누출 차단 (2026-12-27) ----------
  C('R3-I03-01', '[R3-I03] 복합 표현(알레르기 키워드 포함 메뉴·요리명) — avoids/likes 모두 외부 요약에서 제외 · 내부 화면 유지', function (A, M, ctx) {
    var words = ['새우튀김', '연어구이', '생굴', '땅콩 닭강정', '고등어 구이', '토마토 파스타', '버터 파스타', '콘 치즈', '꿀 요거트', '전복 버터구이', '두부 샐러드', '치킨 샐러드', '닭곰탕', '삼겹살'];
    words.forEach(function (w) {
      var ga = guide(M, ctx, [card('u1', { likes: ['프렌치'], avoids: [w] })]);
      A.eq(ga.share.avoidLabels.indexOf(w), -1, w + ' avoidLabels 제외');
      A.eq(ga.shareText.indexOf(w), -1, w + ' shareText 제외');
      A.ok(ga.internal.shareExcluded.avoidLabels.indexOf(w) >= 0, w + ' shareExcluded 기록');
      A.ok(ga.internal.betterAvoid.some(function (x) { return x.label === w && x.sources.indexOf('avoid') >= 0; }), w + ' 내부 betterAvoid 유지');
      A.ok(JSON.stringify(ga.view).indexOf(w) >= 0, w + ' 내부 화면 유지');
      var gl = guide(M, ctx, [card('u1', { likes: ['프렌치', w] })]);
      A.eq(gl.share.likeLabels.indexOf(w), -1, w + ' likeLabels 제외');
      A.eq(gl.shareText.indexOf(w), -1, w + ' shareText(likes) 제외');
      A.ok(gl.internal.shareExcluded.likeLabels.indexOf(w) >= 0, w + ' like shareExcluded 기록');
    });
    // 복합 메뉴명이 내부 선호로 분류되는 경우(사전 메뉴 별칭)에도 외부 요약에는 나가지 않는다
    A.ok(guide(M, ctx, [card('u1', { likes: ['새우튀김'] })]).internal.people[0].likeTerms.length > 0);
  });
  C('R3-I03-02', '[R3-I03] 부정문 잔여 라벨·범주 라벨 — 유제품 없는·해산물·유제품·육류·향신료·갑각류 외부 요약 0 · 내부 유지', function (A, M, ctx) {
    ['유제품 없는', '해산물', '유제품', '육류', '향신료', '갑각류'].forEach(function (w) {
      var g = guide(M, ctx, [card('u1', { likes: ['프렌치'], avoids: [w] })]);
      A.deep(g.share.avoidLabels, [], w + ' avoidLabels 0');
      ['유제품', '해산물', '육류', '향신료', '갑각류'].forEach(function (k) { A.eq(g.shareText.indexOf(k), -1, w + ' shareText ' + k); });
      A.ok(g.internal.betterAvoid.length > 0, w + ' 내부 betterAvoid 유지');
      A.ok(JSON.stringify(g.view).indexOf('피해 주실 재료:') >= 0, w + ' 내부 예약 참고사항 유지');
    });
    var gl = guide(M, ctx, [card('u1', { likes: ['프렌치', '유제품 없는'] })]);
    A.deep(gl.share.avoidLabels, []);
    A.deep(gl.share.likeLabels, ['프렌치']);
  });
  C('R3-I03-03', '[R3-I03] 자유서술·의학 용어 — 새우 알레르기 있어요·땅콩 먹으면 큰일남·견과류 민감 등 외부 요약 0 · 알레르기 칸 자유서술과 상태 무관', function (A, M, ctx) {
    var phrases = ['새우 알레르기 있어요', '땅콩 먹으면 큰일남', '견과류 민감', '새우볶음밥', '땅콩소스', '계란말이', '밀가루 음식', '해산물 알러지', '갑각류 빼고'];
    phrases.forEach(function (w) {
      var ga = guide(M, ctx, [card('u1', { likes: ['프렌치'], avoids: [w] })]);
      A.deep(ga.share.avoidLabels, [], w + ' avoids 외부 0');
      A.eq(ga.shareText.indexOf(w), -1, w + ' avoids shareText 0');
      var gl = guide(M, ctx, [card('u1', { likes: ['프렌치', w] })]);
      A.deep(gl.share.likeLabels, ['프렌치'], w + ' likes 외부 0');
      A.eq(gl.shareText.indexOf(w), -1, w + ' likes shareText 0');
    });
    var gNone = guide(M, ctx, [card('u1', { likes: ['프렌치'], avoids: ['고수'], allergyState: 'none' })]);
    ['새우 알레르기 있어요', '땅콩 먹으면 큰일남', '견과류 민감'].forEach(function (w) {
      var gOpen = guide(M, ctx, [card('u1', { likes: ['프렌치'], avoids: ['고수'], allergyState: 'disclosed', allergies: [w] })]);
      A.eq(M.canonicalJSON(gOpen.share), M.canonicalJSON(gNone.share), w + ' canonical 동일');
      A.eq(gOpen.shareText, gNone.shareText, w + ' shareText 동일');
      A.eq(gOpen.shareText.indexOf(w), -1, w + ' 자유서술 원문 0');
    });
    ['새우튀김', '유제품', '해산물', '향신료', '새우 알레르기 있어요', '견과류 민감', '생굴', '잣가루'].forEach(function (w) { A.eq(M.isExternalShareUnsafeLabel(w, ctx.lex, ctx.idx), true, w + ' unsafe'); });
    ['고수', '내장', '오이', '보리', '프렌치', '일식', '한식', '볶음밥', '사시미'].forEach(function (w) { A.eq(M.isExternalShareUnsafeLabel(w, ctx.lex, ctx.idx), false, w + ' safe'); });
  });
  C('R3-I03-04', '[R3-I03] 과잉 필터링 0 — 일반 취향·비민감 메뉴명·스타일은 외부 요약에 유지', function (A, M, ctx) {
    function avoidLabelsOf(v) { return guide(M, ctx, [card('u1', { likes: ['프렌치'], avoids: [v] })]).share.avoidLabels; }
    function likeLabelsOf(v) { return guide(M, ctx, [card('u1', { likes: ['프렌치', v] })]).share.likeLabels; }
    ['고수', '내장', '오이', '보리'].forEach(function (w) { A.ok(avoidLabelsOf(w).indexOf(w) >= 0, w + ' 회피 유지'); });
    ['일식', '이탈리안', '한식', '스페인', '중식', '사시미', '볶음밥', '채소 볶음', '버섯 리조또', '스테이크', '쌀국수'].forEach(function (w) { A.ok(likeLabelsOf(w).indexOf(w) >= 0, w + ' 선호 유지'); });
  });
  C('R3-I03-05', '[R3-I03] 차분 추론 0 — 누출 입력(복합·부정문·범주·자유서술)이 알레르기 공개/비공개/미분류(B1)와 무관하게 외부 요약 완전 동일 · 9키 화이트리스트 유지', function (A, M, ctx) {
    function mk(st, al) { return [card('u1', { likes: ['프렌치', '새우튀김'], avoids: ['유제품 없는', '해산물', '새우 알레르기 있어요', '고수'], drinkPrefs: ['와인'], allergyState: st, allergies: al || [] }), card('u2', { likes: ['프렌치'], avoids: ['고수'] })]; }
    var gOpen = guide(M, ctx, mk('disclosed', ['새우']));
    var gPriv = guide(M, ctx, mk('not_disclosed'));
    var gNone = guide(M, ctx, mk('none'));
    var gB1 = guide(M, ctx, mk('disclosed', ['모름']));
    [gPriv, gNone, gB1].forEach(function (g) { A.eq(M.canonicalJSON(g.share), M.canonicalJSON(gOpen.share)); A.eq(g.shareText, gOpen.shareText); });
    A.deep(gOpen.share.avoidLabels, ['고수']);
    A.deep(gOpen.share.likeLabels, ['프렌치']);
    A.eq(Object.keys(gOpen.share).sort().join(','), 'avoidLabels,diningLabels,drinkLabels,footer,header,likeLabels,menuNames,noAlcohol,notices');
    ['새우', '유제품', '해산물', '알레르기 있어요'].forEach(function (k) { A.eq(gOpen.shareText.indexOf(k), -1, k); });
  });

  // ---------- R3-I03 후속(2026-12-27): 공백 변형·폭0 문자·동의어 스윅 · 간접 누출 · 상태 차분 ----------
  C('R3-I03-06', '[R3-I03 후속] 공백 변형(새 우·땅 콩·유 제 품·해 산 물)과 폭0 문자(ZWSP) — 정규화 후 필터·사전 대조 유지 · 외부 요약 누출 0', function (A, M, ctx) {
    var spaced = ['새 우', '땅 콩', '유 제 품', '해 산 물', '새 우 튀 김', '고 등 어 구 이', '토 마 토 파 스 타'];
    spaced.forEach(function (w) {
      A.eq(M.isExternalShareUnsafeLabel(w, ctx.lex, ctx.idx), true, w + ' unsafe(공백 변형)');
      var g = guide(M, ctx, [card('u1', { likes: ['프렌치'], avoids: [w] })]);
      A.deep(g.share.avoidLabels, [], w + ' avoidLabels 0');
      A.eq(g.shareText.indexOf(w), -1, w + ' shareText 원문 0');
    });
    var zw = ['새\u200b우튀김', '유\u200b제품', '해\u200b산물', '땅\u200b콩'];
    zw.forEach(function (w) {
      A.eq(M.isExternalShareUnsafeLabel(w, ctx.lex, ctx.idx), true, JSON.stringify(w) + ' unsafe(ZWSP)');
      var ga = guide(M, ctx, [card('u1', { likes: ['프렌치'], avoids: [w] })]);
      A.deep(ga.share.avoidLabels, [], JSON.stringify(w) + ' avoidLabels 0');
      A.eq(ga.shareText.indexOf(w), -1, 'shareText ZWSP 원문 0');
      var gl = guide(M, ctx, [card('u1', { likes: ['프렌치', w] })]);
      A.deep(gl.share.likeLabels, ['프렌치'], JSON.stringify(w) + ' likeLabels 0');
    });
    // 폭0 문자를 넣은 입력도 정규화 후 사전과 일치한다(분류 우회 불가) · 공백 변형도 재료로 분류된다
    A.ok(M.seedFromAllergyText('새\u200b우', ctx.lex) !== null, 'ZWSP 알레르기 입력 분류');
    A.eq(M.normText('새\u200b우').indexOf('\u200b'), -1, 'normText 폭0 문자 제거');
    A.ok(M.seedFromAllergyText('땅 콩', ctx.lex) !== null, '공백 변형 알레르기 입력 분류');
  });
  C('R3-I03-07', '[R3-I03 후속] 사전 동의어·별칭 전수 스윅 — 알레르기 용어 동의어·모호어 동의어·범주·그룹 라벨을 avoids/likes 에 넣어도 외부 요약 누출 0', function (A, M, ctx) {
    var inputs = {};
    function add(w) { if (w && typeof w === 'string') inputs[w] = true; }
    (ctx.lex.terms || []).forEach(function (t) {
      var isAllergenTerm = !!t.allergen || ((t.kind === 'processed_food' || t.kind === 'derived_food' || t.kind === 'composite') && (t.containsAllergens || []).length > 0);
      if (!isAllergenTerm) return;
      add(t.labelKo);
      (t.synonyms || []).forEach(add);
    });
    (ctx.lex.ambiguousTerms || []).forEach(function (a) {
      (a.synonyms || []).forEach(add);
      (a.avoidGroups || []).forEach(function (g) { var grp = (ctx.lex.allergenGroups || {})[g] || (ctx.lex.nonStatutoryAllergenGroups || {})[g]; if (grp) add(grp.labelKo); });
      (a.avoidCategories || []).forEach(function (c) { var cc = (ctx.lex.categories || {})[c]; if (cc) add(cc.labelKo); });
    });
    Object.keys(ctx.lex.allergenGroups || {}).forEach(function (g) {
      var grp = ctx.lex.allergenGroups[g]; add(grp.labelKo);
      Object.keys(grp.subtypes || {}).forEach(function (s) { if (grp.subtypes[s]) add(grp.subtypes[s].labelKo); });
      Object.keys(grp.subgroups || {}).forEach(function (s) { if (grp.subgroups[s]) add(grp.subgroups[s].labelKo); });
    });
    Object.keys(ctx.lex.nonStatutoryAllergenGroups || {}).forEach(function (g) { add(ctx.lex.nonStatutoryAllergenGroups[g].labelKo); });
    var words = Object.keys(inputs);
    A.ok(words.length > 100, '스윅 입력 수 ' + words.length);
    var leaks = [];
    words.forEach(function (w) {
      var ga = guide(M, ctx, [card('u1', { likes: ['프렌치'], avoids: [w] })]);
      if (ga.share.avoidLabels.length) leaks.push('avoid:' + w + '→' + ga.share.avoidLabels.join(','));
      var gl = guide(M, ctx, [card('u1', { likes: ['프렌치', w] })]);
      var extraLikes = gl.share.likeLabels.filter(function (x) { return x !== '프렌치'; });
      if (extraLikes.length) leaks.push('like:' + w + '→' + extraLikes.join(','));
    });
    A.deep(leaks.slice(0, 20), [], '동의어·별칭 스윅 누출 ' + leaks.length + '건');
    var notUnsafe = words.filter(function (w) { return !M.isExternalShareUnsafeLabel(w, ctx.lex, ctx.idx); });
    A.deep(notUnsafe.slice(0, 20), [], '사전 동의어 중 필터 미적용 ' + notUnsafe.length + '건');
  });
  C('R3-I03-08', '[R3-I03 후속] 간접 누출 0 — 제외 라벨 유무가 share DTO 길이·순서·개수·잘림을 바꾸지 않는다 · shareExcluded 는 외부 DTO 에 없음', function (A, M, ctx) {
    function cardsWith(extra) {
      var u1 = card('u1', { likes: ['프렌치'].concat(extra ? ['새우튀김'] : []), avoids: ['고수'].concat(extra ? ['해산물'] : []), drinkPrefs: ['와인'], notes: ['조용한 자리'] });
      var u2 = card('u2', { likes: ['프렌치'].concat(extra ? ['연어구이'] : []), avoids: ['내장'].concat(extra ? ['유제품 없는'] : []) });
      var u3 = card('u3', { likes: ['프렌치'].concat(extra ? ['토마토 파스타'] : []), avoids: [].concat(extra ? ['해산물', '땅콩 닭강정'] : []) });
      return [u1, u2, u3];
    }
    var a = guide(M, ctx, cardsWith(false));
    var b = guide(M, ctx, cardsWith(true));
    A.ok(b.internal.shareExcluded.avoidLabels.length >= 3 && b.internal.shareExcluded.likeLabels.length >= 3, '제외 라벨 기록');
    A.eq(M.canonicalJSON(b.share), M.canonicalJSON(a.share), '제외 라벨 추가 후에도 외부 DTO 완전 동일');
    A.eq(b.shareText, a.shareText, 'shareText 완전 동일');
    A.deep(b.share.avoidLabels, ['고수', '내장'], '유지 라벨·순서');
    A.deep(b.share.likeLabels, ['프렌치'], 'like 라벨');
    A.eq(b.share.avoidLabels.length, a.share.avoidLabels.length, '길이 동일');
    A.eq(Object.keys(b.share).length, 9, 'DTO 9키 화이트리스트');
    ['shareExcluded', 'count', 'total', 'excluded'].forEach(function (k) { A.eq(Object.keys(b.share).indexOf(k), -1, k + ' 없음'); });
    A.eq(/외\s*\d+\s*개|…|\.\.\./.test(b.shareText), false, '잘림 표기 없음');
    A.eq(/[0-9]/.test(b.shareText), false, '숫자 없음');
  });
  C('R3-I03-09', '[R3-I03 후속] 공개·비공개·철회·재동의 차분 — 제외 대상 라벨이 섞인 입력에서도 외부 요약·미리보기 서명 완전 동일 · 0 누출', function (A, M, ctx) {
    function mk(st, al) { return [card('u1', { likes: ['프렌치', '새우튀김', '연어구이'], avoids: ['유제품 없는', '해산물', '고수', '땅콩 닭강정'], drinkPrefs: ['와인'], notes: ['조용한 자리'], allergyState: st, allergies: al || [] }), card('u2', { likes: ['프렌치'], avoids: ['고수'] })]; }
    var gOpen = guide(M, ctx, mk('disclosed', ['새우']));
    var gRevoked = guide(M, ctx, mk('not_disclosed'));
    var gReconsent = guide(M, ctx, mk('disclosed', ['땅콩']));
    var gNone = guide(M, ctx, mk('none'));
    var gB1 = guide(M, ctx, mk('disclosed', ['모름']));
    [gRevoked, gReconsent, gNone, gB1].forEach(function (g) {
      A.eq(M.canonicalJSON(g.share), M.canonicalJSON(gOpen.share), 'canonical 동일');
      A.eq(g.shareText, gOpen.shareText, 'shareText 동일');
      A.eq(g.view.preview.signature, gOpen.view.preview.signature, 'preview signature 동일');
    });
    A.deep(gOpen.share.avoidLabels, ['고수']);
    A.deep(gOpen.share.likeLabels, ['프렌치']);
    ['새우', '유제품', '해산물', '연어', '땅콩', '튀김', '파스타'].forEach(function (k) { A.eq(gOpen.shareText.indexOf(k), -1, k + ' 누출 0'); });
  });

  global.MenuGuideCases = { cases: LIST };
})(typeof window !== 'undefined' ? window : globalThis);
