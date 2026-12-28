/* ============================================================
   TasteCard v3 — Menu Guide v2.1 계산 모듈 (v3/ui/menu-guide-model.js)
   ------------------------------------------------------------
   · 순수 함수 · 결정적 · 네트워크 0 · 브라우저 안에서만 계산.
   · 입력: cards_view 결과(RLS 필터된 배열) + 정적 시드 JSON(menu-guide-lexicon.json · menu-catalog.ko.json).
   · 기준: tastecard-menu-guide-design-v2-2026-12-24.md + v2.1 정오표(우선) + 추가 수용 기준 R01~R08.
   · 출력 계층: Internal(계산 전용 · Set/rawKey 포함) → ViewModel(화면용 · count:number) → ShareDTO(외부 공유 · 숫자 없음)
   · QA round 2: ShareDTO 는 알레르기 상태에 의존하지 않는 비민감 정보만 담는다(추천 메뉴 항상 생략 · 고정 안내 문구 · 회피 라벨은 avoids 입력만).
   · 금지 표현 검사(부정형 고지 허용) 확인 함수 포함.
   · Stage 5.4.3: 새 RPC·새 조회 경로 없음 — cards_view 결과만 소비.
   ============================================================ */
(function (global, factory) {
  var api = factory(global);
  if (typeof module === 'object' && module.exports) module.exports = api;
  else {
    global.TasteCardV3 = global.TasteCardV3 || {};
    global.TasteCardV3.MenuGuideModel = api;
  }
})(typeof window !== 'undefined' ? window : globalThis, function (global) {
  'use strict';

  /* ---------------------------------------------------------------- 상수 (승인 문구) */
  var NOTICE_STANDARD = '이 가이드는 참석자가 입력한 취향을 정리한 참고 자료이며, 음식의 안전을 보장하지 않습니다. 알레르기가 있는 경우 주문 전 식당에 직접 확인하세요. 알레르기가 미확인인 참석자가 있으면 그 사람의 알레르기를 먼저 확인해 주세요. 실제 조리 환경의 교차 오염 가능성은 이 가이드가 알 수 없습니다.';
  var NOTICE_ALLERGY_NEUTRAL = '모든 참석자의 알레르기 여부를 예약·주문 전에 별도로 확인해 주세요.';
  var NOTICE_SCREEN_BANNER = '이 가이드는 참석자가 입력한 명함을 바탕으로 한 참고 자료이며, 모든 참석자의 알레르기 여부를 예약·주문 전에 별도로 확인해 주세요.';
  var NOTICE_IRREVOCABLE = '이미 복사·공유된 외부 사본은 철회할 수 없습니다. 보내기 전에 미리보기를 확인해 주세요.';
  var NOTICE_RESIDUAL = '권한이 바뀌어도 화면 갱신에는 시차가 있을 수 있어요. 복사·공유 직전에 최신 상태를 다시 확인합니다.';
  var NOTICE_SINGLE_CARD = '공개 명함이 1장이라 이 요약은 한 사람의 취향만 반영합니다.';
  /* QA round 1 (2026-12-25) — 미확인·확인 필요 메뉴는 외부 요약에서 뺀다(안전 기본값). */
  var NOTICE_CHECK_NEEDED_SHARE = '※ 알레르기·재료 확인이 필요한 메뉴는 이 요약에서 뺐습니다. 식당에 직접 확인해 주세요.';
  var NOTICE_CHECK_NEEDED_CANDIDATES = '아래 후보는 알레르기·재료가 모두 확인되지 않아 Taste Match 가 아닙니다. 식당에 재료를 확인한 뒤 주문하세요.';
  /* QA round 3 (2026-12-25) — QA-24 명칭·안전 표현: Good Match → Taste Match · 레시피 미검증 배지 · 안내/빈 상태 문구. */
  var TASTE_MATCH_HEADING = 'Taste Match';
  var TASTE_MATCH_DESC = '참석자의 취향에 맞는 메뉴 후보';
  var TASTE_MATCH_SAFETY_NOTE = '주문 전 실제 재료와 조리 환경을 확인해 주세요.';
  var TASTE_MATCH_EMPTY = '현재 조건에서 표시할 수 있는 취향 맞춤 메뉴 후보가 없어요.';
  var BADGE_UNVERIFIED = '레시피 미검증';
  /* QA round 3 — QA-22: 알레르기 미확인 참석자가 있으면 음료도 일반 추천 대신 '확인 필요 후보'로 분류(음식과 동일 원칙). */
  var DRINK_CHECK_NEEDED_NOTE = '알레르기 미확인 참석자가 있어 라벨·제공 방식을 확인한 뒤 주문해 주세요.';
  /* QA round 3 — QA-23: 알레르기 사전 재료명은 외부 요약에서 제외(입력값만으로 결정 · 참석자 알레르기 상태와 무관) · 중립 안내. */
  var NOTICE_ALLERGEN_DICT_OMITTED = '알레르기 재료명은 외부 요약에서 제외됩니다. 실제 알레르기라면 별도 알레르기 항목에 등록해 주세요.';
  var COURSE_ROLE_LABELS = { main: '메인', appetizer: '전채', other: '사이드·기타', dessert: '디저트' };
  var COURSE_ROLE_ORDER = ['main', 'appetizer', 'other', 'dessert'];
  var NOTICE_B1_SHARE = '※ 알레르기 정보 확인이 필요해 맞춤 추천은 생략했습니다.';
  /* LEX-I03 — 알레르기 '없음(explicit_none/none)' 상태와 비어 있지 않은 알레르기 항목이 함께 온 모순 입력.
     상태를 믿고 항목을 버리면 "알레르기 없음"으로 추천이 나가므로, 모순을 표시만 하고 항목은 분류·노출하지 않는다(B1 보류 · 내부 문구만). */
  var B1_REASON_CONTRADICTION = 'held_allergy_contradiction';
  var NOTICE_ALLERGY_CONTRADICTION = '알레르기 정보가 서로 맞지 않아 확인이 필요해요 — 알레르기 항목이 함께 저장된 "없음" 상태는 알레르기 없음으로 처리하지 않고, 확인 전까지 맞춤 추천을 모두 보류합니다. 해당 참석자 명함에서 알레르기 항목을 다시 저장하거나, 식당 예약 전 직접 확인해 주세요.';
  var B1_CONTRADICTION_MESSAGE = '알레르기 정보 확인 필요 — 알레르기 항목과 "없음" 상태가 함께 저장되어 맞춤 메뉴 추천을 보류했어요.';
  var B1_CONTRADICTION_DRINK_MESSAGE = '알레르기 정보 확인 필요 — 알레르기 항목과 "없음" 상태가 함께 저장되어 맞춤 음료 추천을 보류했어요.';
  var NOTICE_NO_MENU_SHARE = '※ 조건을 만족하는 추천 메뉴가 없습니다.';
  var SHARE_HEADER = '[모임 메뉴 참고사항 — 참고용, 안전 보장 아님]';
  var SHARE_FOOTER = '※ 이 요약은 복사 시점 기준입니다. 이미 복사·공유된 외부 사본은 철회할 수 없습니다.';
  var SHARE_RESERVATION_NOTICE = '※ 실제 예약 인원은 따로 확인해 주세요.';
  var SHARE_ALLERGY_NOTICE = '※ 이 요약에는 알레르기 정보가 포함되지 않았습니다. ' + NOTICE_ALLERGY_NEUTRAL;
  /* QA round 2 (2026-12-25) — 차분 추론 0: 외부 요약은 알레르기 상태(미입력·비공개·공개·철회·재동의·미분류·공개 인원)에
     의존하지 않는다. 추천 메뉴(알레르기 의존 계산)는 모든 외부 요약에서 생략하고, 안내 문구는 고정 목록만 출력한다.
     (안전성 ↔ 개인정보 충돌 시 외부 추천 메뉴 생략 우선 — 내부 안전 판정은 그대로.) */
  var SHARE_MENUS_OMITTED_NOTICE = '※ 이 요약에는 추천 메뉴와 알레르기 정보가 담겨 있지 않습니다. 메뉴와 재료는 식당 및 모임 화면에서 직접 확인해 주세요.';

  var STATUS = {
    CONTAINS: 'contains',
    POSSIBLE: 'possible',
    INSUFFICIENT: 'insufficient_ingredient_data',
    NOT_FOUND: 'not_found_in_catalog'
  };

  var REASON_TEXT = {
    subtype_unknown_group: '상위 그룹만 표시된 재료예요 — 어떤 종류인지 확인 필요',
    cross_reactivity_sibling_subtype: '같은 그룹의 다른 종류({label}) — 교차반응 가능성 확인 필요',
    partial_ingredient_data: '대표 재료만 등재된 메뉴예요 — {label} 포함 여부 확인 필요',
    insufficient_ingredient_data: '재료 정보 부족 · 확인 필요'
  };
  var MAY_REASON_LABEL = {
    shared_facility: '같은 제조시설', shared_fryer: '같은 튀김기', shared_prep: '같은 도마·칼·집게',
    possible_seasoning: '소스·양념 가능', possible_composite: '복합 재료 가능', possible_oil: '같은 기름',
    possible_batter: '튀김옷·빵가루', possible_preservative: '보존료 가능', possible_garnish: '고명 가능',
    possible_oyster_sauce: '굴소스 가능', possible_jeotgal: '젓갈 가능', possible_anchovy: '멸치 가능',
    possible_ingredient: '원재료에 가능', possible_grain: '곡물 가능'
  };

  var DINING_LABELS = [
    { key: 'quiet', label: '조용한 자리 선호', synonyms: ['조용한 자리 선호', '조용한 자리', '조용한 분위기', '조용히'] },
    { key: 'course', label: '코스 요리 선호', synonyms: ['코스 요리 선호', '코스 요리', '코스'] },
    { key: 'quick', label: '빠른 식사 선호', synonyms: ['빠른 식사 선호', '빠른 식사도 괜찮음', '빠른 식사'] },
    { key: 'atmosphere', label: '분위기 좋은 자리 선호', synonyms: ['분위기 좋은 자리 선호', '분위기 좋은 자리', '분위기'] },
    { key: 'no_alcohol_option', label: '논알코올 옵션 요청', synonyms: ['논알코올 옵션 요청', '논알코올', '무알코올'] },
    { key: 'leisurely', label: '일행과 함께 천천히', synonyms: ['일행과 함께 천천히', '천천히', '여유롭게'] },
    { key: 'parking', label: '주차 필요', synonyms: ['주차 필요', '주차'] },
    { key: 'kids', label: '아이 동반', synonyms: ['아이 동반', '아이와 함께', '키즈'] }
  ];

  /* 승인 주종 라벨 — 최장 일치 우선 */
  var DRINK_LABELS = [
    { key: 'champagne', label: '샴페인', aliases: ['샴페인', 'champagne'], ids: ['champagne'] },
    { key: 'wine', label: '와인', aliases: ['레드 와인', '화이트 와인', '와인', 'wine', 'red wine', 'white wine'], ids: ['wine-red', 'wine-white', 'champagne'] },
    { key: 'sake', label: '사케', aliases: ['사케', 'sake'], ids: ['sake'] },
    { key: 'beer', label: '맥주', aliases: ['맥주', 'beer'], ids: ['beer'] },
    { key: 'soju', label: '소주', aliases: ['소주', 'soju'], ids: ['soju'] },
    { key: 'highball', label: '하이볼', aliases: ['하이볼', 'highball'], ids: ['highball'] },
    { key: 'cocktail', label: '칵테일', aliases: ['칵테일', 'cocktail'], ids: ['cocktail'] }
  ];

  var STATUTORY_KR_19 = ['egg', 'milk', 'buckwheat', 'peanut', 'soy', 'wheat', 'mackerel', 'crab', 'shrimp', 'pork', 'peach', 'tomato', 'sulfite', 'walnut', 'chicken', 'beef', 'squid', 'shellfish_kr', 'pine_nut'];
  var MULTI_SUBTYPE_GROUPS = ['treenut', 'crustacean', 'mollusk', 'fish'];
  var NEGATION_ALLERGY = ['빼고', '제외', '없이', '없는', '프리', 'free', '안 먹', '못 먹', '빼주', '불가'];
  var NEGATION_GENERAL = ['빼고', '제외', '없이', '없는', '프리', 'free', '안 먹', '못 먹', '빼주', '불가'];
  var NEGATION_STRIP = ['빼고', '빼주세요', '빼주', '제외하고', '제외', '없이', '없는', '프리', 'free', '안 먹어요', '안 먹어', '안 먹', '못 먹어요', '못 먹어', '못 먹', '불가', '다 좋아요', '좋아요', '괜찮아요', '괜찮음', '싫어요', '싫어', '입니다', '이에요', '예요', '거', '것'];
  var PARTICLES = ['에서', '으로', '에게', '까지', '부터', '하고', '이랑', '처럼', '보다', '은', '는', '이', '가', '을', '를', '에', '도', '만', '과', '와', '의', '로'];
  var CONNECTORS = ['이랑', '하고', '그리고', '랑', '과', '와', '및'];

  /* 금지 표현(긍정 단정) · 부정형 허용 규칙 (v2.1 §5-4) */
  var FORBIDDEN_POSITIVE = [
    /안전합니다/, /안전해요/, /안전한 메뉴/, /걱정 없/, /문제없/, /먹어도\s*(괜찮|됩니다)/,
    /100%/, /완전\s*(제거|안전)/, /알레르기 없음 보장/, /확실히/, /보장합니다/, /교차반응 없음/, /확인 불필요/
  ];
  var NEGATION_ALLOW = /(보장|안전|확실|걱정|문제)[^.\n]{0,16}(하지 않|않습니다|않아요|않음|아님|아닙니다|없을 수|알 수 없|확인할 수 없|있을 수 있|불가|못 합니다)|알 수 없습니다|단정할 수 없습니다|확인할 수 없습니다/;
  var GUARANTEE_FORBIDDEN = [/완전한 즉시 철회/, /즉시 철회를 보장/, /어디서도 볼 수 없습니다/, /철회는 즉시 반영됩니다/];

  var APPROVED_CONSTANTS = [NOTICE_STANDARD, NOTICE_ALLERGY_NEUTRAL, NOTICE_SCREEN_BANNER, NOTICE_IRREVOCABLE, NOTICE_RESIDUAL, NOTICE_SINGLE_CARD];
  var APPROVED_CONSTANTS_R1 = [NOTICE_CHECK_NEEDED_SHARE, NOTICE_CHECK_NEEDED_CANDIDATES];
  var APPROVED_CONSTANTS_R2 = [SHARE_MENUS_OMITTED_NOTICE];

  /* ---------------------------------------------------------------- 문자열 정규화 */
  /* R3-I03 후속(2026-12-27) — 폭 0 문자(ZWSP·ZWNJ·ZWJ·WJ·BOM·soft hyphen)는 눈에 보이지 않아 사전 대조·외부 요약 필터를 우회할 수 있다.
     ('새\u200b우튀김' 은 화면상 '새우튀김' 과 같아 보인다.) 정규화 전에 제거해 공백 제거(compactKey) 대조가 흔들리지 않게 한다. */
  function stripInvisible(s) { return String(s == null ? '' : s).replace(/[\u200B-\u200D\u2060\uFEFF\u00AD]/g, ''); }
  function nfc(s) { s = stripInvisible(s); return typeof s.normalize === 'function' ? s.normalize('NFC') : s; }
  function toHalfWidth(s) {
    return s.replace(/[\uFF01-\uFF5E]/g, function (ch) { return String.fromCharCode(ch.charCodeAt(0) - 0xFEE0); }).replace(/\u3000/g, ' ');
  }
  function normText(s) { return nfc(toHalfWidth(s)).trim().toLowerCase().replace(/\s+/g, ' '); }
  function compactKey(s) { return normText(s).replace(/\s+/g, ''); }
  function stripParticle(s) {
    var t = s;
    if (t.length <= 2) return t;
    for (var i = 0; i < PARTICLES.length; i++) {
      var p = PARTICLES[i];
      if (t.length - p.length >= 2 && t.slice(-p.length) === p) return t.slice(0, -p.length).trim();
    }
    return t;
  }
  function hasAny(text, list) { for (var i = 0; i < list.length; i++) if (text.indexOf(list[i]) >= 0) return list[i]; return null; }
  function findNegation(s) { var n = normText(s); for (var i = 0; i < NEGATION_GENERAL.length; i++) if (n.indexOf(NEGATION_GENERAL[i].toLowerCase()) >= 0) return NEGATION_GENERAL[i]; return null; }
  function findNegationAllergy(s) { var n = normText(s); for (var i = 0; i < NEGATION_ALLERGY.length; i++) if (n.indexOf(NEGATION_ALLERGY[i].toLowerCase()) >= 0) return NEGATION_ALLERGY[i]; return null; }
  function stripNegationWords(s, list) {
    var t = ' ' + normText(s) + ' ';
    list.forEach(function (w) { t = t.split(String(w).toLowerCase()).join(' '); });
    return t.replace(/\s+/g, ' ').trim();
  }
  function hasConnector(s) {
    var t = compactKey(s);
    for (var i = 0; i < CONNECTORS.length; i++) if (t.indexOf(CONNECTORS[i]) >= 0) return CONNECTORS[i];
    return null;
  }
  /* 구분자 없이 두 재료 이상이 연결어로 붙은 복합문인지 — 연결어 앞/뒤에 사전 동의어가 있어야 복합문으로 본다. */
  function isCompoundAllergy(raw, idx) {
    var t = compactKey(raw);
    var conn = hasConnector(t);
    if (!conn) return false;
    var pos = t.indexOf(conn);
    if (pos <= 0) return false;
    var before = t.slice(0, pos), after = t.slice(pos + conn.length);
    if (!after) return false;
    function known(part) {
      if (!part) return false;
      if (idx.syn[part] || idx.syn[stripParticle(part)] || idx.amb[part] || idx.amb[stripParticle(part)]) return true;
      // 동의어가 part 안에 접두로 들어 있는지(예: 땅콩이랑 → before '땅콩')
      var found = false;
      Object.keys(idx.compact).forEach(function (k) { if (!found && k.length >= 1 && (part.indexOf(k) === 0 || part.slice(-k.length) === k)) found = true; });
      Object.keys(idx.ambCompact).forEach(function (k) { if (!found && k.length >= 1 && (part.indexOf(k) === 0 || part.slice(-k.length) === k)) found = true; });
      return found;
    }
    return known(before) || known(after);
  }
  function clone(x) { return JSON.parse(JSON.stringify(x)); }
  function uniq(arr) { var seen = {}; var out = []; arr.forEach(function (x) { var k = typeof x === 'string' ? x : JSON.stringify(x); if (!seen[k]) { seen[k] = true; out.push(x); } }); return out; }
  function sortKo(a, b) { return String(a).localeCompare(String(b), 'ko'); }

  /* ---------------------------------------------------------------- 인덱스 구축 */
  function buildIndex(lex) {
    var idx = { terms: {}, groups: {}, nonStat: {}, subtypes: {}, groupTerms: {}, syn: {}, compact: {}, amb: {}, ambCompact: {}, categories: lex.categories || {}, styles: {}, menus: {}, drinks: {}, dinnerLabels: {} };
    var gs = lex.allergenGroups || {};
    Object.keys(gs).forEach(function (g) { idx.groups[g] = gs[g]; idx.subtypes[g] = {}; });
    Object.keys(gs).forEach(function (g) {
      var st = gs[g].subtypes || {};
      Object.keys(st).forEach(function (s) { idx.subtypes[g][s] = st[s]; idx.subtypes[s] = idx.subtypes[s] || { group: g, def: st[s] }; });
    });
    Object.keys(lex.nonStatutoryAllergenGroups || {}).forEach(function (g) { idx.nonStat[g] = lex.nonStatutoryAllergenGroups[g]; });
    (lex.terms || []).forEach(function (t) {
      idx.terms[t.key] = t;
      (t.synonyms || []).forEach(function (s) {
        idx.syn[normText(s)] = { kind: 'term', term: t };
        idx.compact[compactKey(s)] = { kind: 'term', term: t };
      });
    });
    (lex.ambiguousTerms || []).forEach(function (a) {
      (a.synonyms || []).forEach(function (s) {
        idx.amb[normText(s)] = a;
        idx.ambCompact[compactKey(s)] = a;
      });
    });
    return idx;
  }

  function buildCatalogIndex(catalog) {
    catalog = catalog || {};
    var cidx = { styles: {}, styleAliases: {}, menus: {}, menuAliases: {}, drinks: {}, drinkAliases: {}, menuList: catalog.menus || [], drinkList: catalog.drinks || [], styleList: catalog.styles || [], cookingRisk: catalog.cookingRisk || {} };
    cidx.styleList.forEach(function (s) { cidx.styles[s.id] = s; (s.aliases || []).forEach(function (a) { cidx.styleAliases[normText(a)] = s; }); });
    cidx.menuList.forEach(function (m) {
      cidx.menus[m.id] = m;
      cidx.menuAliases[normText(m.name)] = m;
      (m.aliases || []).forEach(function (a) { cidx.menuAliases[normText(a)] = m; });
    });
    cidx.drinkList.forEach(function (d) { cidx.drinks[d.id] = d; cidx.drinkAliases[normText(d.name)] = d; });
    return cidx;
  }

  function groupLabel(idx, group) { var g = idx.groups[group] || idx.nonStat[group]; return g ? g.labelKo : group; }
  function subtypeLabel(idx, group, subtype) {
    if (!subtype) return groupLabel(idx, group);
    var st = (idx.groups[group] && idx.groups[group].subtypes) || {};
    return st[subtype] ? st[subtype].labelKo : subtype;
  }
  function subgroupSubtypes(idx, group, subgroup) {
    var g = idx.groups[group] || {};
    var sg = (g.subgroups || {})[subgroup];
    return sg ? sg.subtypes.slice() : [];
  }
  function seedLabel(idx, seed) {
    if (seed.subgroup) {
      var g = idx.groups[seed.group];
      var sg = (g && g.subgroups && g.subgroups[seed.subgroup]);
      return sg ? sg.labelKo : seed.subgroup;
    }
    if (seed.subtype) return subtypeLabel(idx, seed.group, seed.subtype);
    return groupLabel(idx, seed.group);
  }
  function seedKey(seed) { return 'allergy:' + seed.group + ':' + (seed.subgroup ? 'sg:' + seed.subgroup : seed.subtype ? 'st:' + seed.subtype : 'g'); }

  /* QA round 3 — QA-23: 알레르기 사전(표준명·별칭·정규화 표현) 라벨 집합.
     · 대상 = 알레르기 그룹/서브타입/서브그룹 표기 + 알레르겐이 매핑된 재료 term + containsAllergens 가 있는 가공·파생·복합 term.
     · 정규화(normText)·공백 제거(compactKey) '완전 일치'만 사용 — 부분 문자열 매칭 금지(예: '밀크' 가 '밀' 로 걸리지 않게).
     · 사전 자체로만 결정한다 — 특정 참석자의 알레르기 입력·공개·동의·게이트 상태를 참조하지 않는다(차분 추론 0 유지). */
  function allergenLabelKeys(lex, idx) {
    if (idx && idx.allergenLabelKeys) return idx.allergenLabelKeys;
    var keys = {};
    function add(s) { if (s == null) return; var n = normText(s); if (!n) return; keys[n] = true; keys[compactKey(s)] = true; }
    var gs = (lex && lex.allergenGroups) || {};
    Object.keys(gs).forEach(function (g) {
      var grp = gs[g] || {};
      add(grp.labelKo);
      var st = grp.subtypes || {};
      Object.keys(st).forEach(function (s) { add(st[s] && st[s].labelKo); });
      var sg = grp.subgroups || {};
      Object.keys(sg).forEach(function (s) { add(sg[s] && sg[s].labelKo); });
    });
    var ns = (lex && lex.nonStatutoryAllergenGroups) || {};
    Object.keys(ns).forEach(function (g) { add(ns[g] && ns[g].labelKo); });
    ((lex && lex.terms) || []).forEach(function (t) {
      var isAllergenTerm = !!t.allergen || ((t.kind === 'processed_food' || t.kind === 'derived_food' || t.kind === 'composite') && (t.containsAllergens || []).length > 0);
      if (!isAllergenTerm) return;
      add(t.labelKo);
      (t.synonyms || []).forEach(add);
    });
    if (idx) idx.allergenLabelKeys = keys;
    return keys;
  }
  function isAllergenDictLabel(label, lex, idx) {
    var n = normText(label);
    if (!n) return false;
    var keys = allergenLabelKeys(lex, idx);
    return !!(keys[n] || keys[compactKey(label)]);
  }

  /* QA round 3 — R3-I03: 외부 요약 라벨 안전 필터 — QA-23(사전 완전 일치)의 잔여 우회 경로를 함께 막는다.
     · ① 복합 표현: '새우튀김'·'땅콩 닭강정'·'토마토 파스타' 처럼 알레르기 사전 키워드를 포함한 요리·메뉴명
     · ② 부정문 우회: '유제품 없는' → 부정어를 떼고 남는 범주·재료 라벨
     · ③ 범주 라벨·자유서술: '해산물'·'유제품'·'육류'·'향신료' 등 모호 입력의 avoidCategories/avoidGroups 라벨 + 의학·알레르기 용어
     · 판정 근거는 라벨 문자열과 정적 사전(lexicon)뿐이다 — 참석자 알레르기 입력·공개·동의·게이트 상태를 참조하지 않는다(차분 추론 0 유지).
     · 2글자 이상 키워드는 공백 제거 부분 문자열 포함으로 차단, 1글자 키워드('잣'·'게'·'굴'·'밀')는 단어 경계(공백 토큰·접두·접미)만 차단.
     · 이 필터는 외부 요약(avoidLabelsShare·likeLabelsShare)에만 적용한다 — 내부 화면(예약 참고사항·Must/Better Avoid)은 그대로. */
  var MEDICAL_ALLERGY_TERMS = ['알레르기', '알러지', '알레르겐', '아나필락시스', '과민', '민감', '두드러기', '쇼크', '호흡곤란', '부종', '에피펜', 'epipen', 'allergy', 'allergic', 'anaphyla', 'intoleran', '큰일'];
  /* 알레르기 사전(lexicon)에 없지만 흔히 알레르겐 유래 음식으로 읽히는 보완 키워드 — 외부 요약 필터 전용(분류 로직·내부 화면 미변경). */
  var SHARE_EXTRA_UNSAFE_TERMS = ['치킨', '닭', '삼겹살', '베이컨', '소시지', '햄', '어묵', '게맛살'];
  function shareUnsafeKeywords(lex, idx) {
    if (idx && idx.shareUnsafeKeywords) return idx.shareUnsafeKeywords;
    var longKeys = {}, shortKeys = {};
    function add(s) { if (s == null) return; var c = compactKey(s); if (!c) return; if (c.length >= 2) longKeys[c] = true; else shortKeys[c] = true; }
    Object.keys(allergenLabelKeys(lex, idx)).forEach(add);
    SHARE_EXTRA_UNSAFE_TERMS.forEach(add);
    ((lex && lex.ambiguousTerms) || []).forEach(function (a) {
      (a.synonyms || []).forEach(add);
      (a.avoidCategories || []).forEach(function (c) { var cc = lex.categories && lex.categories[c]; if (cc && cc.labelKo) add(cc.labelKo); });
      (a.avoidGroups || []).forEach(function (g) { var lab = groupLabel(idx, g); if (lab) add(lab); });
    });
    var out = { long: longKeys, short: shortKeys };
    if (idx) idx.shareUnsafeKeywords = out;
    return out;
  }
  function hasMedicalAllergyTerm(label) {
    var n = normText(label);
    if (!n) return false;
    for (var i = 0; i < MEDICAL_ALLERGY_TERMS.length; i++) {
      if (n.indexOf(MEDICAL_ALLERGY_TERMS[i].toLowerCase()) >= 0) return true;
    }
    return false;
  }
  function isExternalShareUnsafeLabel(label, lex, idx) {
    var n = normText(label);
    if (!n) return false;
    if (isAllergenDictLabel(label, lex, idx)) return true;
    if (hasMedicalAllergyTerm(n)) return true;
    var comp = compactKey(label);
    var ks = shareUnsafeKeywords(lex, idx);
    for (var k in ks.long) { if (Object.prototype.hasOwnProperty.call(ks.long, k) && comp.indexOf(k) >= 0) return true; }
    var tokens = n.split(/\s+/);
    for (var j = 0; j < tokens.length; j++) { if (tokens[j] && Object.prototype.hasOwnProperty.call(ks.short, tokens[j])) return true; }
    for (var s in ks.short) {
      if (Object.prototype.hasOwnProperty.call(ks.short, s) && (n.indexOf(s) === 0 || n.slice(-s.length) === s)) return true;
    }
    return false;
  }

  /* ---------------------------------------------------------------- 알레르기 칸 입력 처리 (§2-3-5) */
  function classifyAllergyString(raw, lex, idx) {
    idx = idx || buildIndex(lex);
    var out = { seeds: [], dietary: [], dietaryPrefs: [], unclassified: [], classified: 0, fromMay: [] };
    var text = normText(raw);
    if (!text) return out;
    if (findNegationAllergy(text)) { out.unclassified.push({ code: 'negation_in_allergy_field', rawKey: raw }); return out; }
    if (!/[,\/·]/.test(text) && isCompoundAllergy(raw, idx)) {
      // 구분자 없이 연결어로 붙은 복합문
      out.unclassified.push({ code: 'compound_in_allergy_field', rawKey: raw });
      return out;
    }
    var pieces = String(raw).split(/[,\/·]/).map(function (p) { return p.trim(); }).filter(function (p) { return p.length > 0; });
    if (!pieces.length) return out;
    // QA round 3 — QA-25: 공식 표기 안에 쉼표가 있는 사전 동의어(예: '조개류(굴, 전복, 홍합을 포함한다)')는
    //   구분자로 쪼개지 않고 통째로 분류한다. (구분자로 나뉜 일반 입력은 전과 동일하게 조각별 분류)
    if (pieces.length > 1) {
      var wholeStripped = stripParticle(text);
      var wholeHit = idx.syn[text] || idx.syn[wholeStripped] || idx.compact[compactKey(raw)] || idx.compact[compactKey(wholeStripped)];
      if (wholeHit && wholeHit.kind === 'term') pieces = [raw];
    }

    function classifyPiece(piece) {
      var n = normText(piece);
      var stripped = stripParticle(n);
      var hit = idx.syn[n] || idx.syn[stripped] || idx.compact[compactKey(piece)] || idx.compact[compactKey(stripped)];
      if (hit && hit.kind === 'term') {
        var t = hit.term;
        if (t.kind === 'dietary_term') {
          // QA-07 — 알레르기 칸에 입력된 유당·식이 제한·식이 선호를 사용자 확인 없이 낮은 위험 수준으로
          // 자동 전환(다운그레이드)하지 않는다. 확인 필요(미분류)로 두고 B1 보류 + 안내 문구를 낸다.
          return { unclassified: { code: 'dietary_term_in_allergy_field', rawKey: piece, dietaryKind: t.dietary ? 'dietary_restriction' : 'dietary_preference', dietaryKey: t.dietary || t.dietaryPreference || null, label: t.labelKo } };
        }
        if (t.kind === 'taste') return { unclassified: { code: 'not_in_allergen_lexicon', rawKey: piece } };
        if (t.kind === 'ingredient') {
          if (!t.allergen) return { unclassified: { code: 'not_in_allergen_lexicon', rawKey: piece } };
          if (t.subtype) return { seed: { group: t.allergen, subtype: t.subtype }, label: t.labelKo };
          return { seed: { group: t.allergen, scope: 'group' }, label: t.labelKo };
        }
        if (t.kind === 'allergen_group_term') return { seed: { group: t.allergen, scope: 'group' }, label: t.labelKo };
        if (t.kind === 'allergen_subgroup_term') return { seed: { group: t.allergen, subgroup: t.subgroup }, label: t.labelKo };
        if (t.kind === 'processed_food' || t.kind === 'derived_food' || t.kind === 'composite') {
          if ((t.containsAllergens || []).length) {
            var seeds = t.containsAllergens.map(function (c) {
              if (c.termKey && idx.terms[c.termKey]) {
                var tt = idx.terms[c.termKey];
                return tt.subtype ? { group: tt.allergen, subtype: tt.subtype } : { group: tt.allergen || c.group };
              }
              return c.subtype ? { group: c.group, subtype: c.subtype } : { group: c.group, scope: 'group' };
            });
            var maySeeds = (t.mayContain || []).map(function (c) { return c.subtype ? { group: c.group, subtype: c.subtype, fromMay: true } : { group: c.group, scope: 'group', fromMay: true }; });
            return { seeds: seeds, maySeeds: maySeeds, label: t.labelKo };
          }
          return { unclassified: { code: 'not_in_allergen_lexicon', rawKey: piece } };
        }
        return { unclassified: { code: 'not_in_allergen_lexicon', rawKey: piece } };
      }
      var amb = idx.amb[n] || idx.amb[stripped] || idx.ambCompact[compactKey(piece)] || idx.ambCompact[compactKey(stripped)];
      if (amb) {
        var guide = (amb.candidates || []).map(function (g) { return groupLabel(idx, g); });
        return { unclassified: { code: 'ambiguous_term', rawKey: piece, ambiguous: amb.key, guide: guide } };
      }
      return { unclassified: { code: 'not_in_allergen_lexicon', rawKey: piece } };
    }

    var pieceResults = pieces.map(classifyPiece);
    // 한 항목 문자열의 일부만 분류되는 경우는 없다 — 구분자로 나뉜 조각 단위로는 독립 항목(§2-3-5 3·5).
    if (pieceResults.length === 1 && pieceResults[0].unclassified) out.unclassified.push(pieceResults[0].unclassified);
    pieceResults.forEach(function (r) {
      if (r.unclassified) { if (pieceResults.length > 1) out.unclassified.push(r.unclassified); return; }
      out.classified += 1;
      if (r.seed) out.seeds.push(Object.assign({ rawKey: raw }, r.seed));
      if (r.seeds) r.seeds.forEach(function (s) { out.seeds.push(Object.assign({ rawKey: raw }, s)); });
      if (r.maySeeds) r.maySeeds.forEach(function (s) { out.fromMay.push(Object.assign({ rawKey: raw }, s)); });
      if (r.dietary) out.dietary.push({ dietary: r.dietary, label: r.label });
      if (r.dietaryPref) out.dietaryPrefs.push({ pref: r.dietaryPref, label: r.label });
    });
    return out;
  }

  function seedFromAllergyText(text, lex) {
    var idx = buildIndex(lex);
    var r = classifyAllergyString(text, lex, idx);
    return r.seeds.concat(r.fromMay || [])[0] || null;
  }

  /* ---------------------------------------------------------------- 선호 · 회피 · 음료 · Dining Note 분류 */
  function classifyGeneralText(raw, lex, idx, cidx) {
    var n = normText(raw);
    if (!n) return null;
    var stripped = stripParticle(n);
    if (cidx.styleAliases[n]) return { type: 'style', key: cidx.styleAliases[n].id, label: cidx.styleAliases[n].labelKo };
    if (cidx.styleAliases[normText(stripped)]) return { type: 'style', key: cidx.styleAliases[normText(stripped)].id, label: cidx.styleAliases[normText(stripped)].labelKo };
    if (cidx.menuAliases[n]) return { type: 'menu', key: cidx.menuAliases[n].id, label: cidx.menuAliases[n].name };
    if (cidx.drinkAliases[n]) { var d = cidx.drinkAliases[n]; return { type: 'drink', key: d.id, label: d.name }; }
    var hit = idx.syn[n] || idx.syn[stripped] || idx.compact[compactKey(raw)] || idx.compact[compactKey(stripped)];
    if (hit) {
      var t = hit.term;
      if (t.kind === 'dietary_term') return t.dietaryPreference ? { type: 'dietary_pref', key: t.dietaryPreference, label: t.labelKo } : { type: 'dietary', key: t.dietary, label: t.labelKo };
      if (t.kind === 'taste') return { type: 'taste', key: t.key, label: t.labelKo };
      if (t.kind === 'allergen_group_term') return { type: 'group', key: t.allergen, label: t.labelKo };
      if (t.kind === 'allergen_subgroup_term') return { type: 'group', key: t.allergen, label: t.labelKo };
      if (t.kind === 'ingredient' && t.allergen && !t.subtype) return { type: 'group', key: t.allergen, label: t.labelKo };
      if (t.kind === 'ingredient' && t.allergen && t.subtype) return { type: 'term', key: t.key, label: t.labelKo, group: t.allergen, subtype: t.subtype };
      return { type: 'term', key: t.key, label: t.labelKo };
    }
    return null;
  }

  function classifyAmbiguousAvoid(raw, lex, idx) {
    var n = normText(raw); var s = stripParticle(n);
    var amb = idx.amb[n] || idx.amb[s] || idx.ambCompact[compactKey(raw)] || idx.ambCompact[compactKey(s)];
    if (!amb) return null;
    var out = [];
    (amb.avoidGroups || []).forEach(function (g) { out.push({ type: 'group', key: g, label: groupLabel(idx, g), rawKey: raw, soft: true }); });
    (amb.avoidCategories || []).forEach(function (c) { out.push({ type: 'category', key: c, label: (idx.categories[c] && idx.categories[c].labelKo) || c, rawKey: raw, soft: true }); });
    return out;
  }

  function classifyLike(raw, lex, idx, cidx) {
    var res = { like: null, avoid: null, dietary: null, dietaryPref: null, unclassified: null };
    var text = normText(raw);
    if (!text) return res;
    var neg = findNegation(text);
    if (neg) {
      var rest = stripNegationWords(text, NEGATION_STRIP);
      if (!rest) { res.unclassified = { field: 'likes', rawKey: raw }; return res; }
      var g = classifyGeneralText(rest, lex, idx, cidx);
      if (g && g.type === 'dietary') { res.dietary = { dietary: g.key, label: g.label }; return res; }
      if (g && g.type === 'dietary_pref') { res.dietaryPref = { pref: g.key, label: g.label }; return res; }
      if (g) { res.avoid = Object.assign({ rawKey: raw }, g); return res; }
      var ambA = classifyAmbiguousAvoid(rest, lex, idx);
      if (ambA) { res.avoid = ambA[0]; return res; }
      res.unclassified = { field: 'likes', rawKey: raw };
      return res;
    }
    var hit = classifyGeneralText(raw, lex, idx, cidx);
    if (hit) {
      if (hit.type === 'dietary') res.dietary = { dietary: hit.key, label: hit.label };
      else if (hit.type === 'dietary_pref') res.dietaryPref = { pref: hit.key, label: hit.label };
      else res.like = Object.assign({ rawKey: raw }, hit);
      return res;
    }
    res.unclassified = { field: 'likes', rawKey: raw };
    return res;
  }

  function classifyAvoid(raw, lex, idx, cidx) {
    var res = { avoid: [], unclassified: null };
    var text = normText(raw);
    if (!text) return res;
    var neg = findNegation(text);
    var target = text;
    if (neg) {
      target = stripNegationWords(text, NEGATION_STRIP);
      if (!target) { res.unclassified = { field: 'avoids', rawKey: raw }; return res; }
    }
    var hit = classifyGeneralText(target, lex, idx, cidx);
    if (hit) {
      if (hit.type === 'dietary') return res; // 식이는 따로 카운트하지 않음(회피 라벨 아님)
      if (hit.type === 'dietary_pref') { res.avoid.push({ type: 'category', key: 'dietary_pref:' + hit.key, label: hit.label, rawKey: raw }); return res; }
      res.avoid.push(Object.assign({ rawKey: raw }, hit));
      return res;
    }
    var amb = classifyAmbiguousAvoid(target, lex, idx);
    if (amb) { res.avoid = amb; return res; }
    res.unclassified = { field: 'avoids', rawKey: raw };
    return res;
  }

  function classifyDrinkPref(raw, cidx) {
    var n = normText(raw);
    if (!n) return null;
    if (cidx.drinkAliases[n]) return { drinkIds: [cidx.drinkAliases[n].id], label: cidx.drinkAliases[n].name };
    var best = null;
    DRINK_LABELS.forEach(function (dl) {
      dl.aliases.forEach(function (a) {
        if (normText(a) === n && (!best || a.length > best.len)) best = { len: a.length, dl: dl };
      });
    });
    if (best) return { drinkIds: best.dl.ids.slice(), label: best.dl.label };
    return null;
  }

  function classifyDiningNote(raw) {
    var n = normText(raw);
    if (!n) return null;
    var best = null;
    DINING_LABELS.forEach(function (d) {
      d.synonyms.forEach(function (s) {
        var sn = normText(s);
        if (n === sn || n.indexOf(sn) === 0) {
          if (!best || sn.length > best.len) best = { len: sn.length, d: d };
        }
      });
    });
    return best ? best.d : null;
  }

  /* ---------------------------------------------------------------- 카드 정규화 · 분류 */
  /* LEX-I03 — '없음' 상태 + 비어 있지 않은 유효 알레르기 항목이 함께 온 모순 입력의 항목 수.
     유효 판정은 공개 경로의 nonEmpty 와 같은 normText 규칙(폭0 제거 · 반각 · trim · 소문자 · 공백 축약)을 쓴다.
     null·undefined·빈 문자열·공백뿐인 항목은 항목 없음으로 본다. 배열이 아닌 items 는 단일 항목으로 본다. */
  function validAllergyItemCount(list) {
    if (!Array.isArray(list)) list = (list == null ? [] : [list]);
    var n = 0;
    list.forEach(function (x) {
      if (x == null) return; // null·undefined 는 항목 없음
      var s;
      try { s = typeof x === 'string' ? x : String(x); } catch (e) { s = ''; }
      if (normText(s).length > 0) n++;
    });
    return n;
  }
  function normalizeCard(c) {
    c = c || {};
    var card = c.card || c;
    var state = 'private', items = [];
    // 이미 정규화된 카드(evaluate → classifyCard 가 normalizeCard 를 한 번 더 통과)의 모순 표시를 보존한다.
    var priorContradiction = c.allergyContradiction === true ? (c.allergyContradictionItemCount || 1) : 0;
    var contradictionItems = 0;
    if (c.allergy && typeof c.allergy === 'object' && c.allergy.state) {
      if (c.allergy.state === 'disclosed') { state = 'disclosed'; items = (c.allergy.items || []).slice(); }
      else if (c.allergy.state === 'explicit_none' || c.allergy.state === 'none') {
        state = c.allergy.state === 'explicit_none' ? 'none' : 'private'; // 객체 상태 'none' 은 기존대로 비공개(미지 상태 보수 처리) — 단 항목이 함께 오면 모순
        items = [];
        contradictionItems = validAllergyItemCount(c.allergy.items) + validAllergyItemCount(c.allergies);
        if (card !== c && card.allergies !== c.allergies) contradictionItems += validAllergyItemCount(card.allergies);
      }
      else { state = 'private'; items = []; }
    } else if (c.allergyState) {
      state = c.allergyState === 'disclosed' ? 'disclosed' : (c.allergyState === 'none' || c.allergyState === 'explicit_none') ? 'none' : 'private';
      items = (c.allergies || card.allergies || []).slice();
      if (state === 'none') {
        contradictionItems = validAllergyItemCount(c.allergies);
        if (card !== c && card.allergies !== c.allergies) contradictionItems += validAllergyItemCount(card.allergies);
      }
    }
    if (priorContradiction > contradictionItems) contradictionItems = priorContradiction;
    if (contradictionItems > 0) items = []; // 모순 항목은 분류·노출하지 않는다(원문을 정규화 결과에 남기지 않음)
    return {
      userId: c.userId != null ? c.userId : (card.userId != null ? card.userId : null),
      likes: (card.likes || c.likes || []).slice(),
      avoids: (card.avoids || c.avoids || []).slice(),
      allergyState: state,
      allergies: items,
      allergyContradiction: contradictionItems > 0,
      allergyContradictionItemCount: contradictionItems,
      drinkPrefs: (card.drinkPrefs || c.drinkPrefs || c.drinks || []).slice(),
      noAlcohol: (card.noAlcohol !== undefined ? card.noAlcohol : c.noAlcohol) === true,
      notes: (card.notes || c.notes || []).slice(),
      role: card.role || c.role || ''
    };
  }

  function classifyCard(card, lex, idx, cidx) {
    var c = normalizeCard(card);
    var person = {
      userId: c.userId, allergyState: c.allergyState, anomaly: false,
      allergyContradiction: false, allergyContradictionItemCount: 0,
      allergySeeds: [], fromMaySeeds: [], dietary: [], dietaryPrefs: [],
      unclassifiedAllergy: [], allAllergyUnclassified: false,
      likeTerms: [], avoidTerms: [], unclassifiedAvoid: [],
      drinkPrefs: [], noAlcohol: c.noAlcohol,
      diningLabels: [], unclassifiedLike: [], notesRawCount: c.notes.length,
      rawKeysAllergy: [], rawKeysAvoid: [], rawKeysLike: []
    };
    var seenSeed = {};
    function addSeed(s) { var k = JSON.stringify([s.group, s.subtype || null, s.subgroup || null, !!s.fromMay]); if (!seenSeed[k]) { seenSeed[k] = true; person.allergySeeds.push(s); } }

    // ---- 알레르기 ----
    // LEX-I03: '없음' 상태와 항목이 함께 온 모순 입력은 항목을 분류하지 않고(임의 그룹 추정 금지) 확인 필요로 표시한다.
    if (c.allergyContradiction) {
      person.allergyContradiction = true;
      person.allergyContradictionItemCount = c.allergyContradictionItemCount;
    } else if (c.allergyState === 'disclosed') {
      var nonEmpty = c.allergies.map(function (x) { return x == null ? '' : normText(typeof x === 'string' ? x : String(x)); }).filter(function (x) { return x.length > 0; });
      if (!nonEmpty.length) {
        person.anomaly = true; // allergy_data_anomaly — none 과 합치지 않는다
      } else {
        var classifiedAny = 0;
        c.allergies.forEach(function (raw) {
          if (raw == null) return;
          if (typeof raw !== 'string') raw = String(raw);
          if (!normText(raw)) return;
          var r = classifyAllergyString(raw, lex, idx);
          classifiedAny += r.classified;
          r.seeds.forEach(function (s) { addSeed({ group: s.group, subtype: s.subtype || null, subgroup: s.subgroup || null, scope: s.scope || null, rawKey: raw }); });
          (r.fromMay || []).forEach(function (s) { addSeed({ group: s.group, subtype: s.subtype || null, subgroup: s.subgroup || null, scope: s.scope || null, rawKey: raw, fromMay: true }); });
          r.dietary.forEach(function (d) { if (person.dietary.indexOf(d.dietary) < 0) person.dietary.push(d.dietary); });
          r.dietaryPrefs.forEach(function (d) { if (person.dietaryPrefs.indexOf(d.pref) < 0) person.dietaryPrefs.push(d.pref); });
          r.unclassified.forEach(function (u) { person.unclassifiedAllergy.push({ code: u.code, rawKey: u.rawKey, ambiguous: u.ambiguous || null, guide: u.guide || null, dietaryKind: u.dietaryKind || null, dietaryKey: u.dietaryKey || null, label: u.label || null }); person.rawKeysAllergy.push(u.rawKey); });
        });
        if (classifiedAny === 0 && person.unclassifiedAllergy.length) person.allAllergyUnclassified = true;
      }
    }

    // ---- 선호 ----
    c.likes.forEach(function (raw) {
      if (!normText(raw)) return;
      var r = classifyLike(raw, lex, idx, cidx);
      if (r.like) {
        person.likeTerms.push(r.like);
        if (r.like.type === 'drink') { var dp = classifyDrinkPref(r.like.label, cidx); if (dp && !person.drinkPrefs.some(function (x) { return x.label === dp.label; })) person.drinkPrefs.push(dp); }
      }
      if (r.avoid) { person.avoidTerms.push(r.avoid); }
      if (r.dietary) { if (person.dietary.indexOf(r.dietary.dietary) < 0) person.dietary.push(r.dietary.dietary); }
      if (r.dietaryPref) { if (person.dietaryPrefs.indexOf(r.dietaryPref.pref) < 0) person.dietaryPrefs.push(r.dietaryPref.pref); }
      if (r.unclassified) { person.unclassifiedLike.push(r.unclassified); person.rawKeysLike.push(r.unclassified.rawKey); }
    });

    // ---- 회피 ----
    c.avoids.forEach(function (raw) {
      if (!normText(raw)) return;
      var r = classifyAvoid(raw, lex, idx, cidx);
      r.avoid.forEach(function (a) { person.avoidTerms.push(a); });
      if (r.unclassified) { person.unclassifiedAvoid.push(r.unclassified); person.rawKeysAvoid.push(r.unclassified.rawKey); }
    });

    // ---- 선호 음료 ----
    c.drinkPrefs.forEach(function (raw) {
      if (!normText(raw)) return;
      var dp = classifyDrinkPref(raw, cidx);
      if (dp) { if (!person.drinkPrefs.some(function (x) { return x.label === dp.label; })) person.drinkPrefs.push(dp); }
    });

    // ---- Dining Note (승인 라벨만) ----
    c.notes.forEach(function (raw) {
      var d = classifyDiningNote(raw);
      if (d && !person.diningLabels.some(function (x) { return x.key === d.key; })) person.diningLabels.push({ key: d.key, label: d.label });
    });
    return person;
  }

  /* ---------------------------------------------------------------- 재료 선언 확장 */
  function expandContains(item, idx) {
    var entries = [], terms = [], confirmedAbsent = [], unknownComposite = false, partialTerm = false, seen = {};
    function addTerm(key) {
      if (seen[key]) return;
      var t = idx.terms[key];
      if (!t) return;
      seen[key] = true; terms.push(key);
      if (t.kind === 'unknown_composite') unknownComposite = true;
      if (t.kind === 'processed_food' || t.kind === 'derived_food' || t.kind === 'composite') {
        // R04 — 빈 containsAllergens 라도 확인된 없음(confirmedAbsent)과 미확인(partial/insufficient)을 구분한다.
        if (t.dataCompleteness === 'insufficient') unknownComposite = true;
        else if (t.dataCompleteness === 'partial' && !(t.confirmedAbsent || []).length) partialTerm = true;
        (t.confirmedAbsent || []).forEach(function (a) { confirmedAbsent.push({ group: a.group, subtype: a.subtype || null, fromTerm: key }); });
      }
      if (t.allergen) entries.push({ group: t.allergen, subtype: t.subtype || null, termKey: key });
      (t.containsAllergens || []).forEach(function (c) {
        if (c.termKey) addTerm(c.termKey);
        else entries.push({ group: c.group, subtype: c.subtype || null, termKey: key });
      });
    }
    function addList(list) {
      (list || []).forEach(function (e) {
        if (e.termKey) addTerm(e.termKey);
        else entries.push({ group: e.group, subtype: e.subtype || null, subgroup: e.subgroup || null });
      });
    }
    addList(item && item.contains);
    // QA-01·08 — 구성요소(면·육수·소스·고명·조리 환경)가 있으면 각 구성요소의 원재료도 이 요리의 재료로 본다.
    if (item && Array.isArray(item.components)) item.components.forEach(function (c) { addList(c.contains); });
    return { entries: entries, terms: terms, confirmedAbsent: confirmedAbsent, unknownComposite: unknownComposite, partialTerm: partialTerm };
  }

  function expandMay(item, idx, contTerms) {
    var out = [];
    function addMay(list) { (list || []).forEach(function (m) { out.push(m); }); }
    function addCooking(cms) {
      (cms || []).forEach(function (cm) {
        var cr = idx.cookingRisk && idx.cookingRisk[cm];
        if (cr) (cr.possible || []).forEach(function (p) { out.push(p); });
      });
    }
    addMay((item.mayContain || []).concat(item.possibleIngredients || []));
    addCooking(item.cookingMethods);
    if (Array.isArray(item.components)) item.components.forEach(function (c) { addMay((c.mayContain || []).concat(c.possibleIngredients || [])); addCooking(c.cookingMethods); });
    contTerms.forEach(function (k) {
      var t = idx.terms[k];
      if (t) (t.mayContain || []).forEach(function (p) { out.push(Object.assign({ fromTerm: k }, p)); });
    });
    return out;
  }

  /* QA-01·08 — 판정 범위 분리. 완성 요리(레시피 미확인)는 구성요소별로 판정하고, 하나라도 불확실하면 확인 필요로 올린다.
     components 가 없는(테스트용 평면 item · 원재료 term · 음료) 경우 단일 범위로 판정한다. */
  function getComponents(item) {
    item = item || {};
    if (Array.isArray(item.components) && item.components.length) {
      return item.components.map(function (c, i) {
        return {
          id: c.id || ('c' + (i + 1)),
          labelKo: c.labelKo || c.id || ('구성 ' + (i + 1)),
          contains: c.contains || [], mayContain: c.mayContain || [], possibleIngredients: c.possibleIngredients || [],
          confirmedAbsent: c.confirmedAbsent || [], dataCompleteness: c.dataCompleteness || 'partial',
          cookingMethods: c.cookingMethods || [], isComponent: true
        };
      });
    }
    return [{
      id: 'dish', labelKo: '', contains: item.contains || [], mayContain: item.mayContain || [], possibleIngredients: item.possibleIngredients || [],
      confirmedAbsent: item.confirmedAbsent || [], dataCompleteness: item.dataCompleteness, cookingMethods: item.cookingMethods || [], isComponent: false
    }];
  }
  function scopeFlags(item) {
    item = item || {};
    var insuf = item.dataCompleteness === 'insufficient', partial = item.dataCompleteness === 'partial';
    (item.components || []).forEach(function (c) {
      if (c.dataCompleteness === 'insufficient') insuf = true;
      if (c.dataCompleteness === 'partial') partial = true;
    });
    return { insufficient: insuf, partial: partial };
  }

  function strictMatch(seed, e, idx) {
    if (e.group !== seed.group) return false;
    if (seed.subgroup) return subgroupSubtypes(idx, seed.group, seed.subgroup).indexOf(e.subtype) >= 0;
    if (seed.subtype) return e.subtype === seed.subtype;
    return true; // 그룹 시드는 subtype·group-only 모두 일치
  }
  function groupOnlyMatch(seed, e) { return (seed.subtype || seed.subgroup) && e.group === seed.group && !e.subtype; }
  function siblingMatch(seed, e, idx) {
    if (e.group !== seed.group || !e.subtype) return false;
    if (seed.subtype) return e.subtype !== seed.subtype;
    if (seed.subgroup) return subgroupSubtypes(idx, seed.group, seed.subgroup).indexOf(e.subtype) < 0;
    return false;
  }
  function mayMatch(seed, m, idx) {
    if (m.group !== seed.group) return false;
    if (!m.subtype) return true;
    if (seed.subtype) return m.subtype === seed.subtype;
    if (seed.subgroup) return subgroupSubtypes(idx, seed.group, seed.subgroup).indexOf(m.subtype) >= 0;
    return true;
  }
  function absentMatch(seed, e, idx) {
    if (e.group !== seed.group) return false;
    if (!e.subtype) return true;
    if (seed.subtype) return e.subtype === seed.subtype;
    if (seed.subgroup) return subgroupSubtypes(idx, seed.group, seed.subgroup).indexOf(e.subtype) >= 0;
    return false;
  }

  /* 단일 범위 판정 — 상태 우선순위 (R06 통일): contains → possible → insufficient_ingredient_data → not_found_in_catalog */
  function judgeScope(seed, item, lex, idx) {
    item = item || {};
    var ex = expandContains(item, idx);
    var may = expandMay(item, idx, ex.terms);
    var reasons = [];
    if (ex.entries.some(function (e) { return strictMatch(seed, e, idx); })) {
      return { status: STATUS.CONTAINS, reasons: [{ code: 'contains' }] };
    }
    // possible — reason 우선순위: mayContain/cookingRisk > subtype_unknown_group > cross_reactivity_sibling_subtype > partial_ingredient_data
    may.forEach(function (m) {
      if (mayMatch(seed, m, idx)) reasons.push({ code: m.reason || 'possible', group: m.group, subtype: m.subtype || null, priority: 1 });
    });
    ex.entries.forEach(function (e) {
      if (groupOnlyMatch(seed, e)) reasons.push({ code: 'subtype_unknown_group', group: e.group, subtype: null, priority: 2 });
      else if (siblingMatch(seed, e, idx)) reasons.push({ code: 'cross_reactivity_sibling_subtype', group: e.group, subtype: e.subtype, label: subtypeLabel(idx, e.group, e.subtype), priority: 3 });
    });
    var absent = (item.confirmedAbsent || []).concat(ex.confirmedAbsent || []).some(function (e) { return absentMatch(seed, e, idx); });
    if ((item.dataCompleteness === 'partial' || ex.partialTerm) && !absent) {
      // 가능성 사유가 이미 있어도 partial 사유를 reasons[] 에 함께 기록한다(상태는 가장 강한 것).
      reasons.push({ code: 'partial_ingredient_data', group: seed.group, subtype: seed.subtype || null, label: seedLabel(idx, seed), priority: 4 });
    }
    if (reasons.length) { reasons.sort(function (a, b) { return a.priority - b.priority; }); return { status: STATUS.POSSIBLE, reasons: reasons }; }
    if (item.dataCompleteness === 'insufficient' || ex.unknownComposite) {
      return { status: STATUS.INSUFFICIENT, reasons: [{ code: 'insufficient_ingredient_data' }] };
    }
    return { status: STATUS.NOT_FOUND, reasons: [] };
  }

  function judge(seed, item, lex, idx) {
    idx = idx || buildIndex(lex);
    item = item || {};
    var comps = getComponents(item);
    if (comps.length === 1 && !comps[0].isComponent) return judgeScope(seed, item, lex, idx);
    var containsScopes = [], possibleReasons = [], insufficientReasons = [], resolved = [], scopes = [];
    comps.forEach(function (c) {
      var j = judgeScope(seed, c, lex, idx);
      scopes.push({ scope: c.id, scopeLabel: c.labelKo, status: j.status, reasons: j.reasons });
      if (j.status === STATUS.CONTAINS) containsScopes.push(c);
      else if (j.status === STATUS.POSSIBLE) j.reasons.forEach(function (r) { possibleReasons.push(Object.assign({}, r, { scope: c.id, scopeLabel: c.labelKo })); });
      else if (j.status === STATUS.INSUFFICIENT) insufficientReasons.push({ code: 'insufficient_ingredient_data', scope: c.id, scopeLabel: c.labelKo, priority: 5 });
      else resolved.push({ scope: c.id, scopeLabel: c.labelKo });
    });
    if (containsScopes.length) {
      return { status: STATUS.CONTAINS, reasons: containsScopes.map(function (c) { return { code: 'contains', scope: c.id, scopeLabel: c.labelKo }; }), scopes: scopes, resolvedScopes: resolved };
    }
    if (possibleReasons.length || insufficientReasons.length) {
      var all = possibleReasons.concat(insufficientReasons);
      all.sort(function (a, b) { return (a.priority || 9) - (b.priority || 9); });
      return { status: possibleReasons.length ? STATUS.POSSIBLE : STATUS.INSUFFICIENT, reasons: all, scopes: scopes, resolvedScopes: resolved };
    }
    return { status: STATUS.NOT_FOUND, reasons: [], scopes: scopes, resolvedScopes: resolved };
  }

  function reasonText(r, idx) {
    if (!r) return '';
    if (r.code === 'subtype_unknown_group') return REASON_TEXT.subtype_unknown_group;
    if (r.code === 'cross_reactivity_sibling_subtype') return REASON_TEXT.cross_reactivity_sibling_subtype.replace('{label}', r.label || '');
    if (r.code === 'partial_ingredient_data') return REASON_TEXT.partial_ingredient_data.replace('{label}', r.label || '');
    if (r.code === 'insufficient_ingredient_data') return REASON_TEXT.insufficient_ingredient_data;
    return '함유 가능성 · 확인 필요' + (MAY_REASON_LABEL[r.code] ? ' (' + MAY_REASON_LABEL[r.code] + ')' : '');
  }
  /* QA-01 — 구성요소(면·육수·소스·고명·조리 환경) 범위를 붙여 표시한다. */
  function scopedReasonText(r, idx) {
    var base = reasonText(r, idx);
    return r && r.scopeLabel ? (r.scopeLabel + ': ' + base) : base;
  }
  /* QA-04 — 음식 스타일(Cuisine/Style)과 개별 메뉴(Dish)를 구분해 표기한다. */
  function likeReasonText(r) {
    if (!r) return '';
    if (r.kind === 'style') return r.label + ' 스타일 · ' + r.count + '명';
    if (r.kind === 'menu') return r.label + ' 메뉴 좋아함 · ' + r.count + '명';
    return r.label + ' 좋아함 · ' + r.count + '명';
  }
  function scopeStatusText(status) {
    if (status === STATUS.NOT_FOUND) return '확인된 없음';
    if (status === STATUS.CONTAINS) return '함유';
    if (status === STATUS.INSUFFICIENT) return '재료 정보 부족';
    return '확인 필요';
  }

  /* ---------------------------------------------------------------- 식이 제한 · 식이 선호 판정 */
  function itemHasTerms(item, terms, idx) {
    var ex = expandContains(item, idx);
    for (var i = 0; i < terms.length; i++) if (ex.terms.indexOf(terms[i]) >= 0) return true;
    return false;
  }
  function judgeGluten(item, lex, idx) {
    var rule = lex.dietaryRestrictions.gluten;
    var ex = expandContains(item, idx);
    var may = expandMay(item, idx, ex.terms);
    var sf = scopeFlags(item);
    if (ex.entries.some(function (e) { return e.group === 'wheat' || e.group === 'gluten'; }) || itemHasTerms(item, rule.excludesTerms || [], idx)) {
      return { status: STATUS.CONTAINS, reasons: [{ code: 'gluten_strict' }] };
    }
    for (var i = 0; i < may.length; i++) {
      if (may[i].group === 'wheat' || may[i].group === 'gluten') return { status: STATUS.POSSIBLE, reasons: [{ code: may[i].reason || 'possible_seasoning', group: 'wheat' }] };
    }
    var absent = (item.confirmedAbsent || []).concat(ex.confirmedAbsent || []).some(function (e) { return e.group === 'wheat' || e.group === 'gluten'; });
    if (sf.insufficient || item.dataCompleteness === 'insufficient' || ex.unknownComposite) return { status: STATUS.INSUFFICIENT, reasons: [{ code: 'insufficient_ingredient_data' }] };
    if ((sf.partial || item.dataCompleteness === 'partial' || ex.partialTerm) && !absent) return { status: STATUS.POSSIBLE, reasons: [{ code: 'partial_ingredient_data', label: '글루텐' }] };
    return { status: STATUS.NOT_FOUND, reasons: [] };
  }
  function judgeLactose(item, lex, idx) {
    var rule = lex.dietaryRestrictions.lactose;
    var keys = rule.containsLactose || [];
    var ex = expandContains(item, idx);
    var sf = scopeFlags(item);
    if (itemHasTerms(item, keys, idx) || ex.terms.some(function (k) { var t = idx.terms[k]; return t && t.containsLactose; })) {
      return { status: 'lactose_likely', reasons: [{ code: 'lactose_likely' }] };
    }
    var may = expandMay(item, idx, ex.terms);
    for (var i = 0; i < may.length; i++) if (may[i].group === 'milk') return { status: 'lactose_likely', reasons: [{ code: 'lactose_likely', reason: may[i].reason }] };
    if (sf.insufficient || item.dataCompleteness === 'insufficient' || ex.unknownComposite) return { status: STATUS.INSUFFICIENT, reasons: [{ code: 'insufficient_ingredient_data' }] };
    var absent = (item.confirmedAbsent || []).concat(ex.confirmedAbsent || []).some(function (e) { return e.group === 'milk'; });
    if ((sf.partial || item.dataCompleteness === 'partial' || ex.partialTerm) && !absent) return { status: STATUS.POSSIBLE, reasons: [{ code: 'partial_ingredient_data', label: '유당' }] };
    return { status: STATUS.NOT_FOUND, reasons: [] };
  }
  function judgePreference(prefKey, item, lex, idx) {
    var rule = lex.dietaryPreferences[prefKey];
    if (!rule) return { status: STATUS.NOT_FOUND, reasons: [] };
    var ex = expandContains(item, idx);
    var may = expandMay(item, idx, ex.terms);
    var sf = scopeFlags(item);
    var groups = rule.excludesGroups || [];
    var terms = rule.excludesTerms || [];
    if (ex.entries.some(function (e) { return groups.indexOf(e.group) >= 0; }) || itemHasTerms(item, terms, idx)) {
      return { status: 'dietary_preference_conflict', reasons: [{ code: 'dietary_preference_conflict', pref: prefKey }] };
    }
    for (var i = 0; i < may.length; i++) if (groups.indexOf(may[i].group) >= 0) return { status: STATUS.POSSIBLE, reasons: [{ code: may[i].reason || 'possible_ingredient', group: may[i].group }] };
    var absent = (item.confirmedAbsent || []).concat(ex.confirmedAbsent || []).some(function (e) { return groups.indexOf(e.group) >= 0; });
    if (sf.insufficient || item.dataCompleteness === 'insufficient' || ex.unknownComposite) return { status: STATUS.INSUFFICIENT, reasons: [{ code: 'insufficient_ingredient_data' }] };
    if ((sf.partial || item.dataCompleteness === 'partial' || ex.partialTerm) && !absent) return { status: STATUS.POSSIBLE, reasons: [{ code: 'partial_ingredient_data', label: rule.labelKo }] };
    return { status: STATUS.NOT_FOUND, reasons: [] };
  }

  /* ---------------------------------------------------------------- 메뉴 매칭 (선호 · 회피) */
  function menuMatchesLike(menu, like, idx, cidx) {
    if (!like) return false;
    if (like.type === 'style') return (menu.styleIds || []).indexOf(like.key) >= 0;
    if (like.type === 'menu') return menu.id === like.key;
    if (like.type === 'taste') return (menu.tasteAttributes || []).indexOf(like.key) >= 0;
    if (like.type === 'drink') return (menu.drinkPairing || []).indexOf(like.key) >= 0;
    if (like.type === 'group') {
      var ex = expandContains(menu, idx);
      return ex.entries.some(function (e) { return e.group === like.key; });
    }
    if (like.type === 'term') {
      var ex2 = expandContains(menu, idx);
      if (ex2.terms.indexOf(like.key) >= 0) return true;
      if (like.group && like.subtype) return ex2.entries.some(function (e) { return e.group === like.group && (e.subtype === like.subtype || !e.subtype); });
      var t = idx.terms[like.key];
      if (t && t.allergen) return ex2.entries.some(function (e) { return e.group === t.allergen; });
      return false;
    }
    return false;
  }
  function categoryDescendants(idx, cat) {
    var out = [cat]; var stack = [cat];
    while (stack.length) { var c = stack.pop(); var node = idx.categories[c]; if (!node) continue; (node.children || []).forEach(function (ch) { if (out.indexOf(ch) < 0) { out.push(ch); stack.push(ch); } }); }
    return out;
  }
  function menuMatchesAvoid(menu, avoid, idx) {
    if (!avoid) return false;
    if (avoid.type === 'category') {
      if (avoid.key.indexOf('dietary_pref:') === 0) return false;
      var cats = categoryDescendants(idx, avoid.key);
      if ((menu.categoryIds || []).some(function (c) { return cats.indexOf(c) >= 0; })) return true;
      var ex = expandContains(menu, idx);
      return ex.terms.some(function (k) { var t = idx.terms[k]; return t && (t.categories || []).some(function (c) { return cats.indexOf(c) >= 0; }); });
    }
    if (avoid.type === 'taste') return (menu.tasteAttributes || []).indexOf(avoid.key) >= 0;
    if (avoid.type === 'group') {
      var ex2 = expandContains(menu, idx);
      return ex2.entries.some(function (e) { return e.group === avoid.key; });
    }
    if (avoid.type === 'style') return (menu.styleIds || []).indexOf(avoid.key) >= 0;
    if (avoid.type === 'menu') return menu.id === avoid.key;
    if (avoid.type === 'term') {
      var ex3 = expandContains(menu, idx);
      if (ex3.terms.indexOf(avoid.key) >= 0) return true;
      var t = idx.terms[avoid.key];
      if (!t) return false;
      var exactOnly = t.avoidScope === 'exact_only' || t.kind === 'processed_food' || t.kind === 'derived_food' || t.kind === 'composite' || t.kind === 'unknown_composite';
      if (exactOnly) return false;
      if (t.allergen && t.subtype) return ex3.entries.some(function (e) { return e.group === t.allergen && e.subtype === t.subtype; });
      if (t.allergen && t.kind === 'ingredient') return ex3.entries.some(function (e) { return e.group === t.allergen; });
      return false;
    }
    return false;
  }

  function compareCandidates(a, b) {
    if (b.uniqueMatchedUsers !== a.uniqueMatchedUsers) return b.uniqueMatchedUsers - a.uniqueMatchedUsers;
    if (b.distinctCommonLikeTerms !== a.distinctCommonLikeTerms) return b.distinctCommonLikeTerms - a.distinctCommonLikeTerms;
    if (b.drinkPairingMatch !== a.drinkPairingMatch) return b.drinkPairingMatch - a.drinkPairingMatch;
    if (b.styleCoverage !== a.styleCoverage) return b.styleCoverage - a.styleCoverage;
    return a.id < b.id ? -1 : a.id > b.id ? 1 : 0;
  }

  /* ---------------------------------------------------------------- 금지 표현 검사 (§5-4) */
  function splitSentences(text) {
    return String(text == null ? '' : text).replace(/\r/g, '').split(/[.\n·]/).map(function (s) { return s.trim(); }).filter(Boolean);
  }
  function checkForbidden(text) {
    var hits = [];
    var t = nfc(text);
    var pieces = splitSentences(t);
    // 문장 단위로 잘라도 원문 전체를 함께 검사(경계 없는 패턴 대비)
    pieces.forEach(function (sent) {
      FORBIDDEN_POSITIVE.forEach(function (re) {
        if (re.test(sent) && !NEGATION_ALLOW.test(sent)) hits.push({ pattern: String(re), sentence: sent.slice(0, 120) });
      });
    });
    return { ok: hits.length === 0, hits: hits };
  }
  function checkGuaranteePhrases(text) {
    var t = nfc(text);
    var hits = [];
    GUARANTEE_FORBIDDEN.forEach(function (re) { if (re.test(t)) hits.push(String(re)); });
    return { ok: hits.length === 0, hits: hits };
  }

  /* ---------------------------------------------------------------- canonical JSON */
  function canonicalJSON(value) {
    function walk(v) {
      if (v === null) return 'null';
      if (typeof v === 'number') return isFinite(v) ? String(v) : 'null';
      if (typeof v === 'boolean') return v ? 'true' : 'false';
      if (typeof v === 'string') return JSON.stringify(v);
      if (Array.isArray(v)) return '[' + v.map(walk).join(',') + ']';
      if (typeof v === 'object') {
        var keys = Object.keys(v).filter(function (k) { return v[k] !== undefined; }).sort();
        return '{' + keys.map(function (k) { return JSON.stringify(k) + ':' + walk(v[k]); }).join(',') + '}';
      }
      return 'null';
    }
    return walk(value);
  }

  /* ---------------------------------------------------------------- 평가 (4층 레이어 게이트) */
  function evaluate(cards, lex, catalog, opts) {
    opts = opts || {};
    var idx = buildIndex(lex);
    idx.cookingRisk = (catalog && catalog.cookingRisk) || {};
    var cidx = buildCatalogIndex(catalog);
    var normalized = (cards || []).map(normalizeCard);
    var internal = {
      lex: lex, idx: idx, cidx: cidx, opts: opts,
      layer: 'C', gateId: null, reason: null,
      flags: { singleCard: false, allergyUnconfirmed: false, noPreferenceSignal: false, noCandidates: false },
      people: [], publicCardCount: normalized.length,
      privateCount: 0, anomalyCount: 0, unclassifiedAllergyCount: 0, unclassifiedAllergyParticipants: 0,
      allergyContradictionParticipants: 0, allergyContradictionItems: 0,
      mustAvoid: [], betterAvoid: [], conflicts: [], candidates: [], checkNeededCandidates: [], excluded: [],
      drinkGuide: { alcohol: [], noAlcohol: [], recommendedAlcohol: [], recommendedNoAlcohol: [], checkNeededAlcohol: [], checkNeededNoAlcohol: [], recommendationTier: 'none', mustAvoid: [], possible: [], insufficient: [] },
      reservation: { noAlcohol: false, avoidLabels: [], likeLabels: [], avoidLabelsShare: [], likeLabelsShare: [], diningLabels: [], drinkLabels: [] },
      shareExcluded: { avoidLabels: [], likeLabels: [] },
      d4Reason: null, banner: {}, messages: {}
    };

    // ---- Layer A — 최우선 비활성 ----
    if (opts.authInvalid) { internal.layer = 'A'; internal.gateId = 'A1'; internal.reason = 'auth_invalid'; return finalize(internal); }
    if (opts.gatheringClosed) { internal.layer = 'A'; internal.gateId = 'A2'; internal.reason = 'gathering_closed'; return finalize(internal); }
    // R3-I01: 모임 목록에서 현재 모임이 사라짐/멤버십 상실 → 권한 없음(A1)과 같은 Layer A fail-closed.
    if (opts.membershipLost) { internal.layer = 'A'; internal.gateId = 'A1'; internal.reason = 'membership_lost'; return finalize(internal); }
    if (opts.fetchFailed) { internal.layer = 'A'; internal.gateId = 'A3'; internal.reason = 'fetch_failed'; return finalize(internal); }
    if (!normalized.length) { internal.layer = 'A'; internal.gateId = 'A4'; internal.reason = 'no_public_cards'; return finalize(internal); }

    // ---- 분류 ----
    var people = normalized.map(function (c) { return classifyCard(c, lex, idx, cidx); });
    internal.people = people;

    people.forEach(function (p) {
      if (p.allergyState === 'private') internal.privateCount++;
      if (p.anomaly) internal.anomalyCount++;
      if (p.allergyState === 'disclosed') {
        internal.unclassifiedAllergyCount += p.unclassifiedAllergy.length;
        if (p.unclassifiedAllergy.length) internal.unclassifiedAllergyParticipants++;
      }
      if (p.allergyContradiction) { internal.allergyContradictionParticipants++; internal.allergyContradictionItems += p.allergyContradictionItemCount; }
    });
    internal.flags.singleCard = normalized.length === 1;
    internal.flags.allergyUnconfirmed = (internal.privateCount + internal.anomalyCount + internal.unclassifiedAllergyParticipants + internal.allergyContradictionParticipants) > 0;

    var totalLike = 0; people.forEach(function (p) { totalLike += p.likeTerms.length; });
    internal.flags.noPreferenceSignal = totalLike === 0;
    // LEX-I03: 알레르기 '없음' 상태 + 항목 모순도 B1(추천 보류) — 음식·음료 맞춤 추천 모두 보류.
    var heldB1 = internal.unclassifiedAllergyCount > 0 || internal.allergyContradictionParticipants > 0; // Layer B

    if (heldB1) {
      internal.layer = 'B'; internal.gateId = 'B1';
      internal.reason = internal.allergyContradictionParticipants > 0 ? B1_REASON_CONTRADICTION : 'held_unclassified_allergen';
    }

    // ---- 시드 취합 ----
    var seedAgg = {}; // key -> {seed, users:Set, fromMay, rawKeys}
    people.forEach(function (p) {
      p.allergySeeds.forEach(function (s) {
        var k = seedKey(s) + (s.fromMay ? ':may' : '');
        if (!seedAgg[k]) seedAgg[k] = { seed: s, users: {}, fromMay: !!s.fromMay };
        seedAgg[k].users[p.userId] = true;
      });
    });
    var seedList = Object.keys(seedAgg).sort().map(function (k) { return Object.assign({ key: k, count: Object.keys(seedAgg[k].users).length }, seedAgg[k]); });

    // ---- 식이/선호 사용자 집합 ----
    var glutenUsers = {}, lactoseUsers = {}, prefUsers = { vegan: {}, vegetarian: {} };
    people.forEach(function (p) {
      if (p.dietary.indexOf('gluten') >= 0) glutenUsers[p.userId] = true;
      if (p.dietary.indexOf('lactose') >= 0) lactoseUsers[p.userId] = true;
      p.dietaryPrefs.forEach(function (pf) { if (prefUsers[pf]) prefUsers[pf][p.userId] = true; });
    });

    var menus = cidx.menuList;
    var menusById = cidx.menus;

    // ---- 메뉴별 판정 (알레르기 · 식이 · 선호 · 회피) ----
    var menuInfo = {};
    menus.forEach(function (m) {
      var info = { menu: m, blockedSafety: false, blockedData: false, needsCheck: false, allergyHits: [], lactoseHit: false, glutenHit: null, prefHit: {}, likeUsers: {}, matchedLikeKeys: {}, avoidUsers: {}, freeUsers: {} };
      // 알레르기 — QA-01·08: contains 는 차단(안전), possible·insufficient(부분 정보·구성요소 불확실)는 후보에서 빼지 않고 '확인 필요 후보'로 따로 표시한다.
      seedList.forEach(function (sl) {
        var j = judge(sl.seed, m, lex, idx);
        if (j.status === STATUS.CONTAINS) info.blockedSafety = true;
        else if (j.status === STATUS.POSSIBLE || j.status === STATUS.INSUFFICIENT) info.needsCheck = true;
        if (j.status !== STATUS.NOT_FOUND) info.allergyHits.push({ seed: sl.seed, status: j.status, reasons: j.reasons, scopes: j.scopes || null });
      });
      // 글루텐 (엄격) — contains 만 차단, 부분·부족 정보는 확인 필요 후보
      if (Object.keys(glutenUsers).length) {
        var gj = judgeGluten(m, lex, idx);
        info.glutenHit = gj;
        if (gj.status === STATUS.CONTAINS) info.blockedSafety = true;
        else if (gj.status !== STATUS.NOT_FOUND) info.needsCheck = true;
      }
      // 유당 (사용자가 식이 필드에 직접 선언한 경우에만 — 소프트 확인 필요)
      if (Object.keys(lactoseUsers).length) {
        var lj = judgeLactose(m, lex, idx);
        if (lj.status !== STATUS.NOT_FOUND) { info.lactoseHit = lj; info.needsCheck = true; }
      }
      // 식이 선호 (비건·채식) — 동물성 재료 포함은 차단, 가능성·부족 정보는 확인 필요 후보
      Object.keys(prefUsers).forEach(function (pf) {
        if (!Object.keys(prefUsers[pf]).length) return;
        var pj = judgePreference(pf, m, lex, idx);
        if (pj.status !== STATUS.NOT_FOUND) { info.prefHit[pf] = pj; if (pj.status === 'dietary_preference_conflict') info.blockedSafety = true; else info.needsCheck = true; }
      });
      // 선호 매칭
      people.forEach(function (p) {
        p.likeTerms.forEach(function (lt) {
          if (menuMatchesLike(m, lt, idx, cidx)) {
            info.likeUsers[p.userId] = true;
            info.matchedLikeKeys[lt.type + ':' + lt.key] = true;
          }
        });
        p.avoidTerms.forEach(function (av) {
          if (menuMatchesAvoid(m, av, idx)) info.avoidUsers[p.userId] = true;
        });
      });
      info.uniqueMatchedUsers = Object.keys(info.likeUsers).length;
      info.matchedLikeKeyList = Object.keys(info.matchedLikeKeys);
      info.distinctCommonLikeTerms = Math.min(info.matchedLikeKeyList.length, info.uniqueMatchedUsers);
      // drinkPairingMatch — 모임의 선호 음료와 어울림
      var drinkPrefIds = {}; var drinkPrefLabels = {};
      people.forEach(function (p) { p.drinkPrefs.forEach(function (dp) { dp.drinkIds.forEach(function (id) { drinkPrefIds[id] = true; }); drinkPrefLabels[dp.label] = true; }); });
      info.drinkPairingMatch = (m.drinkPairing || []).some(function (id) { return drinkPrefIds[id]; }) ? 1 : 0;
      info.styleCoverage = Object.keys(info.matchedLikeKeys).some(function (k) { return k.indexOf('style:') === 0; }) ? 1 : 0;
      info.userDrinkPref = Object.keys(drinkPrefIds);
      menuInfo[m.id] = info;
    });

    // ---- Must Avoid · Better Avoid (CalcItem · 내부 모델) ----
    var mustMap = {}, betterMap = {};
    function addCalc(map, key, label, userId, source, extra) {
      if (!map[key]) map[key] = { key: key, label: label, count: 0, uniqueUsers: {}, rawKeys: [], sources: [], reasons: [], level: 'item', note: '', meta: {} };
      var it = map[key];
      if (userId != null && !it.uniqueUsers[userId]) { it.uniqueUsers[userId] = true; it.count++; }
      if (it.sources.indexOf(source) < 0) it.sources.push(source);
      if (extra && extra.reason && it.reasons.indexOf(extra.reason) < 0) it.reasons.push(extra.reason);
      if (extra && extra.level) it.level = extra.level;
      if (extra && extra.note && !it.note) it.note = extra.note;
      if (extra && extra.meta) it.meta = Object.assign(it.meta, extra.meta);
      return it;
    }

    seedList.forEach(function (sl) {
      var label = seedLabel(idx, sl.seed);
      var level = sl.seed.subgroup ? 'subgroup' : sl.seed.subtype ? 'subtype' : 'group';
      var users = Object.keys(seedAgg[sl.key].users);
      var hasContains = false, hasInsufficient = false, hasPossible = false; var possibleReasons = [];
      menus.forEach(function (m) {
        var j = judge(sl.seed, m, lex, idx);
        if (j.status === STATUS.CONTAINS) hasContains = true;
        else if (j.status === STATUS.INSUFFICIENT) hasInsufficient = true;
        else if (j.status === STATUS.POSSIBLE) { hasPossible = true; j.reasons.forEach(function (r) { possibleReasons.push({ menu: m.name, reason: r }); }); }
      });
      if (sl.fromMay) {
        // 가공식품 mayContain 유래(예: 빵가루 → 계란·우유 가능) — 가능성 표시
        users.forEach(function (u) { addCalc(betterMap, 'possible:' + seedKey(sl.seed), label, u, 'possible', { reason: 'possible_ingredient', level: level, note: '함유 가능성 · 확인 필요' }); });
        return;
      }
      users.forEach(function (u) {
        addCalc(mustMap, seedKey(sl.seed), label, u, 'allergy', {
          level: level,
          note: hasInsufficient ? '재료 정보 부족 메뉴 있어 확인 필요' : (level === 'subtype' ? 'Must Avoid' : '그룹 전체 제외')
        });
      });
      if (hasPossible) {
        users.forEach(function (u) {
          addCalc(betterMap, 'possible:' + seedKey(sl.seed), label, u, 'possible', { note: '함유 가능성 · 교차반응 · 확인 필요', level: level });
        });
      }
    });
    // 글루텐(엄격) → Must Avoid
    {
      var gUsers = Object.keys(glutenUsers);
      if (gUsers.length) {
        gUsers.forEach(function (u) { addCalc(mustMap, 'dietary:gluten', '글루텐', u, 'dietary_strict', { note: '글루텐(엄격 회피)', level: 'item', reason: 'gluten_strict' }); });
      }
      var lUsers = Object.keys(lactoseUsers);
      if (lUsers.length) lUsers.forEach(function (u) { addCalc(betterMap, 'dietary:lactose', '유당 함유 가능 — 허용량은 본인이 확인', u, 'dietary_soft', { note: '유당 함유 가능 — 허용량은 본인이 확인' }); });
    }
    // 회피(avoids) 항목
    people.forEach(function (p) {
      p.avoidTerms.forEach(function (av) {
        var key = av.type + ':' + av.key;
        addCalc(betterMap, key, av.label, p.userId, 'avoid', { rawKey: av.rawKey, level: av.type === 'group' ? 'group' : 'item' });
      });
      // 식이 선호 (비건·채식) — 충돌/가능 모두 Better Avoid
      p.dietaryPrefs.forEach(function (pf) {
        var label = lex.dietaryPreferences[pf] ? lex.dietaryPreferences[pf].labelKo : pf;
        var state = null;
        menus.forEach(function (m) { var j = judgePreference(pf, m, lex, idx); if (j.status !== STATUS.NOT_FOUND && !state) state = j.status; });
        if (state) addCalc(betterMap, 'pref:' + pf, label, p.userId, 'dietary_preference', { note: state === 'dietary_preference_conflict' ? '동물성 재료 포함 — 확인 필요' : state === STATUS.POSSIBLE ? '함유 가능성 · 확인 필요' : '재료 정보 부족 · 확인 필요' });
      });
    });

    internal.mustAvoid = Object.keys(mustMap).sort().map(function (k) { return mustMap[k]; });
    internal.betterAvoid = Object.keys(betterMap).sort().map(function (k) { return betterMap[k]; });

    // ---- Layer C 후보 생성 ----
    var B1 = heldB1;
    var eligible = [];
    menus.forEach(function (m) {
      var info = menuInfo[m.id];
      var excludedReasons = [];
      if (info.blockedSafety) excludedReasons.push('safety');
      if (info.uniqueMatchedUsers < 1) excludedReasons.push('no_match');
      if (info.avoidUsers && Object.keys(info.avoidUsers).length) excludedReasons.push('avoid');
      if (info.likeUsers && Object.keys(info.likeUsers).length && info.avoidUsers && Object.keys(info.avoidUsers).length) excludedReasons.push('conflict');
      // 충돌 목록 (알레르기 차단은 충돌 구역에도 미노출 — §6-5 1)
      if (!info.blockedSafety && info.uniqueMatchedUsers > 0 && info.avoidUsers && Object.keys(info.avoidUsers).length) {
        internal.conflicts.push({ id: m.id, name: m.name, likeCount: info.uniqueMatchedUsers, avoidCount: Object.keys(info.avoidUsers).length, tag: '충돌' });
      }
      if (!B1 && !internal.flags.noPreferenceSignal && !excludedReasons.length) {
        eligible.push({ id: m.id, name: m.name, menu: m, info: info, uniqueMatchedUsers: info.uniqueMatchedUsers, distinctCommonLikeTerms: info.distinctCommonLikeTerms, drinkPairingMatch: info.drinkPairingMatch, styleCoverage: info.styleCoverage });
      } else {
        internal.excluded.push({ id: m.id, reasons: excludedReasons, blockedData: info.needsCheck, blockedSafety: info.blockedSafety, needsCheck: info.needsCheck });
      }
    });
    eligible.sort(compareCandidates);

    function diverse(list, cap) {
      var out = []; var catCount = {}, cmCount = {}, stCount = {};
      list.forEach(function (cand) {
        var m = cand.menu;
        var cats = m.categoryIds || []; var cms = m.cookingMethods || []; var sts = m.styleIds || [];
        if (cats.some(function (c) { return (catCount[c] || 0) >= cap; })) return;
        if (cms.some(function (c) { return (cmCount[c] || 0) >= cap; })) return;
        if (sts.some(function (c) { return (stCount[c] || 0) >= cap; })) return;
        out.push(cand);
        cats.forEach(function (c) { catCount[c] = (catCount[c] || 0) + 1; });
        cms.forEach(function (c) { cmCount[c] = (cmCount[c] || 0) + 1; });
        sts.forEach(function (c) { stCount[c] = (stCount[c] || 0) + 1; });
      });
      return out;
    }
    /* QA-04 — 식사 구성(메인 → 전채 → 기타 → 디저트)을 고려해 고르고, 메인이 있으면 디저트는 1개로 제한한다
       (프렌치 선호가 디저트 위주 추천으로 이어지는 문제 개선). 후보 수를 채우려고 안전 기준을 완화하지 않는다 —
       eligible(안전 차단·회피·충돌 제외) 안에서만 고른다. */
    function courseRoleOf(menu) { var r = (menu && menu.courseRole) || 'other'; return COURSE_ROLE_LABELS[r] ? r : 'other'; }
    function roleInterleave(list) {
      var buckets = { main: [], appetizer: [], other: [], dessert: [] };
      list.forEach(function (cand) { var r = courseRoleOf(cand.menu); buckets[r].push(cand); });
      var out = [];
      var hasMain = buckets.main.length > 0;
      // 메인이 있으면 메인·전채·사이드를 먼저 채우고 디저트는 뒤로 보낸다(디저트 위주 추천 방지).
      var rounds = hasMain ? [['main', 'appetizer', 'other'], ['main', 'appetizer', 'other'], ['main', 'other', 'appetizer'], ['dessert']]
                           : [['main', 'appetizer', 'other', 'dessert'], ['main', 'appetizer', 'other'], ['main', 'appetizer', 'other']];
      rounds.forEach(function (round) { round.forEach(function (role) { if (buckets[role].length) out.push(buckets[role].shift()); }); });
      ['main', 'appetizer', 'other', 'dessert'].forEach(function (role) { while (buckets[role].length) out.push(buckets[role].shift()); });
      return out;
    }
    function pickCandidates(list) {
      var hasMain = list.some(function (c) { return courseRoleOf(c.menu) === 'main'; });
      var maxDessert = hasMain ? 1 : 2;
      function limitDessert(arr) {
        var out = [], d = 0;
        arr.forEach(function (c) { if (courseRoleOf(c.menu) === 'dessert') { if (d >= maxDessert) return; d++; } out.push(c); });
        return out;
      }
      var ordered = limitDessert(roleInterleave(list));
      var picked = diverse(ordered, 2);
      if (picked.length < 5) { var picked3 = diverse(ordered, 3); if (picked3.length > picked.length) picked = picked3; }
      if (picked.length < 5) { var pickedAll = diverse(ordered, 999); if (pickedAll.length > picked.length) picked = pickedAll; }
      return limitDessert(picked).slice(0, 5);
    }

    var picked = pickCandidates(eligible);
    // picked 은 eligible(compareCandidates 정렬) 안에서만 — 제외 메뉴 재진입 없음
    var builtCards = picked.map(function (cand) {
      var info = cand.info;
      var reasons = [];
      people.forEach(function (p) {
        p.likeTerms.forEach(function (lt) {
          if (menuMatchesLike(cand.menu, lt, idx, cidx)) {
            var found = reasons.find(function (r) { return r.label === lt.label; });
            if (!found) reasons.push({ label: lt.label, users: {}, kind: lt.type });
            reasons.find(function (r) { return r.label === lt.label; }).users[p.userId] = true;
          }
        });
      });
      reasons.forEach(function (r) { r.count = Object.keys(r.users).length; delete r.users; });
      reasons.sort(function (a, b) { return b.count - a.count || sortKo(a.label, b.label); });
      var checkItems = [];
      var scopeNotes = [];
      info.allergyHits.forEach(function (h) {
        h.reasons.forEach(function (rr) {
          if (rr.code === 'cross_reactivity_sibling_subtype') checkItems.push('같은 ' + groupLabel(idx, h.seed.group) + ' 그룹의 다른 종류(' + (rr.label || subtypeLabel(idx, h.seed.group, rr.subtype)) + ')가 들어 있어 교차반응 가능성을 식당에 확인해 주세요.');
          else checkItems.push(seedLabel(idx, h.seed) + ' — ' + scopedReasonText(rr, idx));
        });
        if (h.scopes && h.scopes.length > 1) {
          var line = seedLabel(idx, h.seed) + ' 구성: ' + h.scopes.map(function (sc) { return sc.scopeLabel + ' ' + scopeStatusText(sc.status); }).join(' · ');
          if (scopeNotes.indexOf(line) < 0) scopeNotes.push(line);
        }
      });
      if (info.glutenHit && info.glutenHit.status !== STATUS.NOT_FOUND) checkItems.push('글루텐(엄격 회피): ' + reasonText(info.glutenHit.reasons[0], idx));
      if (info.lactoseHit) checkItems.push('유당 함유 가능 — 허용량은 본인이 확인');
      Object.keys(info.prefHit).forEach(function (pf) {
        var j = info.prefHit[pf];
        if (j.status !== STATUS.NOT_FOUND) checkItems.push((lex.dietaryPreferences[pf].labelKo + ': ' + reasonText(j.reasons[0], idx)).trim());
      });
      var role = courseRoleOf(cand.menu);
      var needsCheck = info.needsCheck;
      var tier = (!needsCheck && !internal.flags.allergyUnconfirmed) ? 'good_match' : 'check_needed';
      var tail = tier === 'check_needed' ? '식당 레시피·교차접촉 확인 후 주문' : '식당 레시피·교차접촉 확인';
      return {
        id: cand.id, name: cand.menu.name, dataNote: cand.menu.dataNote,
        courseRole: role, courseLabel: COURSE_ROLE_LABELS[role],
        reason: reasons, checkItems: uniq(checkItems.concat([tail])), scopeNotes: scopeNotes,
        tier: tier, recipeVerified: cand.menu.recipeVerified === true, uniqueMatchedUsers: cand.uniqueMatchedUsers,
        distinctCommonLikeTerms: cand.distinctCommonLikeTerms, drinkPairingMatch: cand.drinkPairingMatch, styleCoverage: cand.styleCoverage,
        drinkPairing: (cand.menu.drinkPairing || []).slice()
      };
    });
    internal.candidates = builtCards.filter(function (c) { return c.tier === 'good_match'; });
    internal.checkNeededCandidates = builtCards.filter(function (c) { return c.tier === 'check_needed'; });
    // (QA-24) 카드별 레시피 검증 여부는 후보 생성 시 메뉴 원본(recipeVerified)에서 그대로 가져온다.

    // ---- D4 후보 0 (Good Match · 확인 필요 후보 둘 다 없음) ----
    if (!B1 && !internal.flags.noPreferenceSignal && internal.candidates.length === 0 && internal.checkNeededCandidates.length === 0) {
      internal.flags.noCandidates = true;
      var anySafety = internal.excluded.some(function (e) { return e.blockedSafety || e.reasons.indexOf('safety') >= 0; });
      internal.d4Reason = anySafety ? 'all_blocked' : 'insufficient_data';
    }

    // ---- Drink Guide ----
    var drinks = cidx.drinkList;
    var drinkPrefLabels = {};
    people.forEach(function (p) { p.drinkPrefs.forEach(function (dp) { drinkPrefLabels[dp.label] = (drinkPrefLabels[dp.label] || 0) + 1; }); });
    Object.keys(drinkPrefLabels).sort(function (a, b) { return drinkPrefLabels[b] - drinkPrefLabels[a] || sortKo(a, b); }).forEach(function (lb) {
      internal.drinkGuide.alcohol.push({ label: lb, count: drinkPrefLabels[lb] });
    });
    internal.reservation.drinkLabels = Object.keys(drinkPrefLabels).sort(function (a, b) { return drinkPrefLabels[b] - drinkPrefLabels[a] || sortKo(a, b); });
    var noAlcUsers = people.filter(function (p) { return p.noAlcohol; }).map(function (p) { return p.userId; });
    internal.drinkGuide.noAlcoholCount = noAlcUsers.length;

    drinks.forEach(function (d) {
      var dj = { id: d.id, name: d.name, kind: d.kind, must: false, possible: false, insufficient: false, reasons: [] };
      if (Object.keys(glutenUsers).length) { var gj = judgeGluten(d, lex, idx); if (gj.status === STATUS.CONTAINS) dj.must = true; else if (gj.status === STATUS.INSUFFICIENT) dj.insufficient = true; else if (gj.status === STATUS.POSSIBLE) dj.possible = true; }
      if (Object.keys(lactoseUsers).length) { var lj2 = judgeLactose(d, lex, idx); if (lj2.status === 'lactose_likely') dj.possible = true; else if (lj2.status === STATUS.INSUFFICIENT) dj.insufficient = true; }
      seedList.forEach(function (sl) {
        var j = judge(sl.seed, d, lex, idx);
        if (j.status === STATUS.CONTAINS) dj.must = true;
        else if (j.status === STATUS.INSUFFICIENT) dj.insufficient = true;
        else if (j.status === STATUS.POSSIBLE) { dj.possible = true; j.reasons.forEach(function (r) { dj.reasons.push(r); }); }
      });
      Object.keys(prefUsers).forEach(function (pf) { if (Object.keys(prefUsers[pf]).length) { var pj = judgePreference(pf, d, lex, idx); if (pj.status === 'dietary_preference_conflict') dj.must = true; } });
      if (dj.must) internal.drinkGuide.mustAvoid.push({ label: d.name });
      else if (dj.insufficient) internal.drinkGuide.insufficient.push({ label: d.name });
      else if (dj.possible) internal.drinkGuide.possible.push({ label: d.name });
    });
    // QA round 3 — QA-22: 음식의 '확인 필요 후보' 원칙(allergyUnconfirmed → 모든 후보를 확인 필요로, Good/Taste Match 0)을
    //   음료 추천에도 그대로 적용한다. B1(미분류 알레르기) 이면 음식·음료 맞춤 추천 모두 보류(추천·확인 필요 후보 0).
    //   주류/논알코올 동일 규칙 — 두 목록 모두 같은 판정(contains·possible·insufficient·gluten·lactose·식이선호)을 통과한 것만 후보가 된다.
    if (!B1) {
      var drinkUnconfirmed = internal.flags.allergyUnconfirmed;
      drinks.forEach(function (d) {
        if (Object.keys(glutenUsers).length) { if (judgeGluten(d, lex, idx).status !== STATUS.NOT_FOUND) return; }
        if (Object.keys(lactoseUsers).length) { if (judgeLactose(d, lex, idx).status !== STATUS.NOT_FOUND) return; }
        for (var i = 0; i < seedList.length; i++) if (judge(seedList[i].seed, d, lex, idx).status !== STATUS.NOT_FOUND) return;
        var prefOk = true; Object.keys(prefUsers).forEach(function (pf) { if (Object.keys(prefUsers[pf]).length && judgePreference(pf, d, lex, idx).status !== STATUS.NOT_FOUND) prefOk = false; }); if (!prefOk) return;
        var entry = { label: d.name, id: d.id };
        if (d.kind === 'no_alcohol') {
          if (drinkUnconfirmed) internal.drinkGuide.checkNeededNoAlcohol.push(entry);
          else internal.drinkGuide.recommendedNoAlcohol.push(entry);
        } else {
          if (drinkUnconfirmed) internal.drinkGuide.checkNeededAlcohol.push(entry);
          else internal.drinkGuide.recommendedAlcohol.push(entry);
        }
      });
      // 선호 음료 주종과 어울리는 주류만 맞춤 제안(가격·수량 없음) — 확인 필요 후보에도 같은 필터를 적용한다.
      var likedDrinkIds = {}; people.forEach(function (p) { p.drinkPrefs.forEach(function (dp) { dp.drinkIds.forEach(function (id) { likedDrinkIds[id] = true; }); }); });
      internal.drinkGuide.recommendedAlcohol = internal.drinkGuide.recommendedAlcohol.filter(function (x) { return likedDrinkIds[x.id]; });
      internal.drinkGuide.checkNeededAlcohol = internal.drinkGuide.checkNeededAlcohol.filter(function (x) { return likedDrinkIds[x.id]; });
      internal.drinkGuide.recommendationTier = drinkUnconfirmed ? 'check_needed' : 'recommended';
    } else {
      internal.drinkGuide.recommendationTier = 'held';
    }

    // ---- 외부 요약 재료 (내부 계산) ----
    internal.reservation.noAlcohol = noAlcUsers.length > 0;
    internal.reservation.noAlcoholCount = noAlcUsers.length;
    // 피해 주실 재료(외부 요약용) — QA round 2: '회피(avoids)' 입력에서만 계산한다.
    //   알레르기·가능성·식이 출처를 섞지 않으므로 알레르기 공개/변경/철회/미분류가 외부 요약 라벨을 바꾸지 않는다(차분 추론 0).
    internal.shareAvoid = [];
    var shareAvoidMap = {};
    people.forEach(function (p) {
      p.avoidTerms.forEach(function (av) {
        var k = av.type + ':' + av.key;
        if (!shareAvoidMap[k]) shareAvoidMap[k] = { label: av.label, users: {} };
        shareAvoidMap[k].users[p.userId] = true;
      });
    });
    internal.shareAvoid = Object.keys(shareAvoidMap).map(function (k) { return { label: shareAvoidMap[k].label, count: Object.keys(shareAvoidMap[k].users).length }; });
    internal.shareAvoid.sort(function (a, b) { return b.count - a.count || sortKo(a.label, b.label); });
    // QA round 3 — QA-23 + R3-I03: 외부 요약(ShareDTO) 전용 필터 — 알레르기 사전 일치 재료명(완전 일치)과
    //   복합 표현·부정문 잔여 라벨·범주 라벨·의학 용어까지 외부 요약에서 뺀다.
    //   · 입력값(avoids·likes 부정문·긍정문)만으로 결정 — 알레르기 입력·공개·동의·게이트 상태와 완전히 무관.
    //   · 내부 화면(예약 참고사항·Must/Better Avoid·개인 명함)의 취향 표현은 그대로 유지한다.
    internal.shareExcluded = { avoidLabels: [], likeLabels: [] };
    internal.reservation.avoidLabelsShare = [];
    internal.shareAvoid.forEach(function (x) {
      if (isExternalShareUnsafeLabel(x.label, lex, idx)) internal.shareExcluded.avoidLabels.push(x.label);
      else internal.reservation.avoidLabelsShare.push(x.label);
    });
    const shareLabelMap = [
      { key: 'quiet', label: '조용한 자리 선호' }, { key: 'course', label: '코스 요리 선호' }, { key: 'quick', label: '빠른 식사 선호' },
      { key: 'atmosphere', label: '분위기 좋은 자리 선호' }, { key: 'no_alcohol_option', label: '논알코올 옵션 요청' }, { key: 'leisurely', label: '일행과 함께 천천히' },
      { key: 'parking', label: '주차 필요' }, { key: 'kids', label: '아이 동반' }
    ];
    internal.shareDining = [];
    shareLabelMap.forEach(function (sl) { if (people.some(function (p) { return p.diningLabels.some(function (d) { return d.key === sl.key; }); })) internal.shareDining.push(sl.label); });

    // 공통 선호 라벨(외부 요약용 · 숫자 없음)
    var likeLabelCount = {};
    people.forEach(function (p) {
      var seen = {};
      p.likeTerms.forEach(function (lt) {
        if (lt.type === 'drink') return;
        var k = lt.label;
        if (seen[k]) return; seen[k] = true;
        likeLabelCount[k] = (likeLabelCount[k] || 0) + 1;
      });
    });
    internal.reservation.likeLabels = Object.keys(likeLabelCount).sort(function (a, b) { return likeLabelCount[b] - likeLabelCount[a] || sortKo(a, b); });
    internal.reservation.likeLabelsShare = [];
    internal.reservation.likeLabels.forEach(function (l) {
      if (isExternalShareUnsafeLabel(l, lex, idx)) internal.shareExcluded.likeLabels.push(l);
      else internal.reservation.likeLabelsShare.push(l);
    });

    internal.banner = {
      publicCardCount: normalized.length,
      privateCount: internal.privateCount,
      anomalyCount: internal.anomalyCount,
      unclassifiedAllergyCount: internal.unclassifiedAllergyCount,
      unclassifiedAllergyParticipants: internal.unclassifiedAllergyParticipants,
      allergyContradictionParticipants: internal.allergyContradictionParticipants,
      allergyContradictionItems: internal.allergyContradictionItems
    };

    return finalize(internal);
  }

  /* ---------------------------------------------------------------- ViewModel · ShareDTO · 텍스트 */
  function seedReasonNote(it) { return it.note || ''; }
  function finalize(internal) {
    internal.layer = internal.layer || 'C';
    internal.share = toShareDTO(internal);
    internal.shareText = formatShareText(internal.share);
    internal.view = toViewModel(internal);
    internal.internal = internal;
    return internal;
  }

  function toViewModel(internal) {
    var idx = internal.idx;
    var flags = {
      singleCard: internal.flags.singleCard,
      allergyUnconfirmed: internal.flags.allergyUnconfirmed,
      noPreferenceSignal: internal.flags.noPreferenceSignal,
      noCandidates: internal.flags.noCandidates
    };
    var gate = { layer: internal.layer, id: internal.gateId || 'C', reason: internal.reason || null };
    if (internal.layer === 'A') {
      return { gate: gate, flags: flags, publicCardCount: internal.publicCardCount, banner: null, sections: [], summaryLine: '', bottomButton: false, message: layerAMessage(internal.gateId) };
    }
    var view = {
      gate: gate, flags: flags,
      publicCardCount: internal.publicCardCount,
      banner: {
        standard: NOTICE_STANDARD,
        screen: NOTICE_SCREEN_BANNER,
        cardNote: '공개 명함 ' + internal.publicCardCount + '장 기준 · 실제 참석·예약 인원과 다를 수 있음',
        badges: []
      },
      summaryLine: '',
      sections: []
    };
    if (internal.privateCount > 0) view.banner.badges.push({ id: 'D2-private', label: '알레르기 미확인 참석자 ' + internal.privateCount + '명 — 주문 전 직접 확인 필요' });
    if (internal.anomalyCount > 0) view.banner.badges.push({ id: 'D2-anomaly', label: '알레르기 정보 확인 필요 ' + internal.anomalyCount + '명 — 주문 전 직접 확인' });
    if (internal.unclassifiedAllergyParticipants > 0) view.banner.badges.push({ id: 'D2-unclassified', label: '알레르기 정보 확인 필요 ' + internal.unclassifiedAllergyParticipants + '명 — 주문 전 직접 확인' });
    if (internal.allergyContradictionParticipants > 0) view.banner.badges.push({ id: 'D2-contradiction', label: '알레르기 정보 확인 필요 ' + internal.allergyContradictionParticipants + '명 — 주문 전 직접 확인' });
    if (internal.unclassifiedAllergyCount > 0 || internal.allergyContradictionParticipants > 0) {
      var b1Parts = [];
      if (internal.unclassifiedAllergyCount > 0) b1Parts.push('분류 불가 알레르기 ' + internal.unclassifiedAllergyCount + '건');
      if (internal.allergyContradictionParticipants > 0) b1Parts.push('알레르기 정보 불일치 ' + internal.allergyContradictionParticipants + '명');
      view.banner.badges.push({ id: 'B1', label: b1Parts.join(' · ') + ' → 추천 보류' });
    }

    function calcItems(list) {
      return list.map(function (it) {
        var note = seedReasonNote(it);
        if (it.sources.indexOf('allergy') >= 0) note = [note, '알레르기'].filter(Boolean).join(' · ');
        else if (it.sources.indexOf('dietary_strict') >= 0) note = note || '글루텐(엄격 회피)';
        else if (it.sources.indexOf('dietary_soft') >= 0) note = '유당 함유 가능 — 허용량은 본인이 확인';
        else if (it.sources.indexOf('dietary_preference') >= 0) note = note || '식이 선호 — 확인 필요';
        else if (it.sources.indexOf('possible') >= 0) note = note || '함유 가능성 · 확인 필요';
        return { label: it.label, count: it.count, note: note };
      });
    }

    // Must Avoid (③)
    var mustItems = calcItems(internal.mustAvoid);
    view.sections.push({
      id: 'must-avoid', heading: 'Must Avoid (반드시 피하기)', defaultOpen: true,
      countHint: mustItems.length ? ('알레르기·엄격 제한 ' + mustItems.length + '개') : '분류된 알레르기·엄격 제한 없음',
      items: mustItems, empty: '분류된 알레르기·엄격 제한 없음'
    });

    // 확인 필요 사항 (④)
    if (flags.allergyUnconfirmed) {
      var chk = [];
      if (internal.privateCount > 0) chk.push('알레르기 미확인 참석자 ' + internal.privateCount + '명 — 주문 전 직접 확인 필요');
      if (internal.anomalyCount > 0 || internal.unclassifiedAllergyParticipants > 0 || internal.allergyContradictionParticipants > 0) chk.push('알레르기 정보 확인 필요 ' + (internal.anomalyCount + internal.unclassifiedAllergyParticipants + internal.allergyContradictionParticipants) + '명 — 주문 전 직접 확인');
      if (internal.allergyContradictionParticipants > 0) chk.push(NOTICE_ALLERGY_CONTRADICTION);
      var dietaryTerms = [];
      internal.people.forEach(function (p) { (p.unclassifiedAllergy || []).forEach(function (u) { if (u.code === 'dietary_term_in_allergy_field' && u.label && dietaryTerms.indexOf(u.label) < 0) dietaryTerms.push(u.label); }); });
      if (dietaryTerms.length) chk.push('알레르기 칸에 식이 관련 항목(' + dietaryTerms.join(' · ') + ')이 입력되었어요 — 알레르기인지 식이 제한·선호인지 확인해 주세요. 확인 전에는 맞춤 추천을 보류합니다.');
      if (internal.unclassifiedAllergyCount > 0) chk.push('분류할 수 없는 알레르기 항목이 ' + internal.unclassifiedAllergyCount + '건 있어 맞춤 메뉴 추천을 보류했어요. 해당 참석자 명함에서 알레르기 항목을 목록에서 골라 다시 저장하거나, 식당 예약 전 직접 확인해 주세요.');
      chk.push(NOTICE_ALLERGY_NEUTRAL);
      view.sections.push({
        id: 'check-needed', heading: '확인 필요 사항', defaultOpen: true,
        countHint: '확인 필요 ' + chk.length + '건',
        items: chk.map(function (t) { return { label: t, count: null, note: '' }; }), empty: ''
      });
    }

    // Better Avoid (⑤)
    var betterItems = calcItems(internal.betterAvoid.filter(function (it) { return it.sources.indexOf('allergy') < 0; }));
    view.sections.push({
      id: 'better-avoid', heading: 'Better Avoid (가급적 피하기)', defaultOpen: false,
      countHint: betterItems.length ? (betterItems.length + '개') : '없음',
      items: betterItems, empty: '가급적 피할 항목 없음'
    });

    // Taste Match (⑥) · 확인 필요 후보 (⑥-2) — QA round 3 QA-24: 명칭 Good Match → Taste Match · 레시피 미검증 배지 · 안전 안내.
    function viewCard(c) {
      var badges = [];
      if (c.recipeVerified !== true) badges.push({ id: 'unverified', label: BADGE_UNVERIFIED });
      if (c.tier === 'check_needed') badges.push({ id: 'check-needed', label: '확인 필요' });
      return {
        id: c.id, name: c.name, courseRole: c.courseRole, courseLabel: c.courseLabel, tier: c.tier,
        recipeVerified: c.recipeVerified === true,
        reason: c.reason.map(likeReasonText),
        checkItems: c.checkItems,
        scopeNotes: c.scopeNotes || [],
        dataNote: c.dataNote,
        badges: badges
      };
    }
    var cards = internal.candidates.map(viewCard);
    var checkCards = (internal.checkNeededCandidates || []).map(viewCard);
    var gmEmpty = '';
    if (internal.gateId === 'B1') gmEmpty = internal.reason === B1_REASON_CONTRADICTION ? B1_CONTRADICTION_MESSAGE : '분류할 수 없는 알레르기 항목이 있어 맞춤 메뉴 추천을 보류했어요.';
    else if (flags.noPreferenceSignal) gmEmpty = '공통 선호 정보가 아직 없어 맞춤 추천을 만들 수 없어요.';
    else if (flags.noCandidates) gmEmpty = '조건을 모두 만족하는 메뉴 후보가 없습니다. ' + (internal.d4Reason === 'insufficient_data' ? '재료 정보가 충분한 메뉴가 없습니다 — 식당에 재료를 확인해 주세요.' : '알레르기·엄격 회피 조건을 모두 피할 수 있는 메뉴가 사전에 없습니다 — 식당과 직접 상의해 주세요.');
    else if (!cards.length) gmEmpty = TASTE_MATCH_EMPTY;
    view.sections.push({
      id: 'good-match', heading: TASTE_MATCH_HEADING, description: TASTE_MATCH_DESC, safetyNote: TASTE_MATCH_SAFETY_NOTE, defaultOpen: true,
      countHint: cards.length ? (cards.length + '개') : '0개',
      items: [], cards: cards, empty: gmEmpty, d4Reason: internal.d4Reason || null
    });
    if (checkCards.length) {
      view.sections.push({
        id: 'check-needed-candidates', heading: '확인 필요 후보 (식당에 재료 확인 후 주문)', defaultOpen: true,
        countHint: checkCards.length + '개',
        note: NOTICE_CHECK_NEEDED_CANDIDATES, items: [], cards: checkCards, empty: ''
      });
    }

    // 취향 충돌 (⑦)
    view.sections.push({
      id: 'conflicts', heading: '취향 충돌', defaultOpen: false,
      countHint: internal.conflicts.length ? (internal.conflicts.length + '개') : '없음',
      items: internal.conflicts.map(function (c) { return { label: c.name + ' — 좋아함 ' + c.likeCount + '명 ↔ 피함 ' + c.avoidCount + '명', count: null, note: '충돌 후보', tag: '충돌' }; }),
      empty: '취향 충돌 항목 없음', toggleLabel: '충돌 후보 보기'
    });

    // Drink Guide (⑧)
    var dg = internal.drinkGuide;
    var dgItems = [];
    if (internal.gateId === 'B1') dgItems.push({ label: internal.reason === B1_REASON_CONTRADICTION ? B1_CONTRADICTION_DRINK_MESSAGE : '분류할 수 없는 알레르기 항목이 있어 맞춤 음료 추천을 보류했어요.', count: null, note: '' });
    else {
      dg.alcohol.forEach(function (x) { dgItems.push({ label: '주류: ' + x.label, count: x.count, note: '선호 음료' }); });
      if (dg.recommendedAlcohol.length) dgItems.push({ label: '추천 주류: ' + dg.recommendedAlcohol.map(function (x) { return x.label; }).join(' · '), count: null, note: '' });
      if (dg.checkNeededAlcohol.length) dgItems.push({ label: '확인 필요 후보(주류): ' + dg.checkNeededAlcohol.map(function (x) { return x.label; }).join(' · '), count: null, note: '알레르기 미확인 — 확인 필요' });
      if (dg.noAlcoholCount > 0) dgItems.push({ label: '논알코올: ' + dg.noAlcoholCount + '명 — 무알코올 옵션 최소 1종 준비', count: null, note: '' });
      if (dg.recommendedNoAlcohol.length) dgItems.push({ label: '추천 논알코올: ' + dg.recommendedNoAlcohol.map(function (x) { return x.label; }).join(' · '), count: null, note: '' });
      if (dg.checkNeededNoAlcohol.length) dgItems.push({ label: '확인 필요 후보(논알코올): ' + dg.checkNeededNoAlcohol.map(function (x) { return x.label; }).join(' · '), count: null, note: '알레르기 미확인 — 확인 필요' });
      if (dg.recommendationTier === 'check_needed' && (dg.checkNeededAlcohol.length || dg.checkNeededNoAlcohol.length)) dgItems.push({ label: DRINK_CHECK_NEEDED_NOTE, count: null, note: '확인 필요' });
    }
    if (dg.mustAvoid.length) dgItems.push({ label: 'Must Avoid 음료: ' + dg.mustAvoid.map(function (x) { return x.label; }).join(' · '), count: null, note: 'Must Avoid' });
    if (dg.possible.length) dgItems.push({ label: '함유 가능성 · 라벨 확인: ' + dg.possible.map(function (x) { return x.label; }).join(' · '), count: null, note: '' });
    if (dg.insufficient.length) dgItems.push({ label: '재료 정보 부족: ' + dg.insufficient.map(function (x) { return x.label; }).join(' · '), count: null, note: '' });
    view.sections.push({ id: 'drink-guide', heading: 'Drink Guide — 주류 · 논알코올', defaultOpen: false, countHint: '', items: dgItems, empty: '음료 정보 없음' });

    // Dining Note (⑨)
    view.sections.push({ id: 'dining-note', heading: 'Dining Note', defaultOpen: false, countHint: internal.shareDining.length ? (internal.shareDining.length + '개') : '없음',
      items: internal.shareDining.map(function (l) { return { label: l, count: null, note: '승인 라벨' }; }), empty: '승인 라벨 없음' });

    // 식당 예약 참고사항 (⑩) — 내부 화면 섹션(화이트리스트 라벨만)
    var resItems = [];
    if (internal.reservation.noAlcohol) resItems.push({ label: '논알코올 옵션 요청 있음', count: null, note: '' });
    if (internal.shareAvoid.length) resItems.push({ label: '피해 주실 재료: ' + internal.shareAvoid.map(function (x) { return x.label; }).join(', '), count: null, note: '' });
    if (internal.reservation.likeLabels.length) resItems.push({ label: '선호: ' + internal.reservation.likeLabels.join(' · '), count: null, note: '' });
    if (internal.shareExcluded && (internal.shareExcluded.avoidLabels.length || internal.shareExcluded.likeLabels.length)) resItems.push({ label: NOTICE_ALLERGEN_DICT_OMITTED, count: null, note: '알레르기 사전 재료명 · 외부 요약 제외' });
    if (cards.length) resItems.push({ label: '추천 메뉴: ' + cards.map(function (x) { return x.name; }).join(', '), count: null, note: '' });
    if (checkCards.length) resItems.push({ label: '확인 필요 후보(식당 확인 후): ' + checkCards.map(function (x) { return x.name; }).join(', '), count: null, note: '확인 필요' });
    if (internal.shareDining.length) resItems.push({ label: '요청 사항: ' + internal.shareDining.join(', '), count: null, note: '' });
    if (internal.reservation.drinkLabels.length && internal.gateId !== 'B1') resItems.push({ label: '음료: ' + internal.reservation.drinkLabels.join(' · '), count: null, note: '' });
    if (internal.unclassifiedAllergyCount > 0 || flags.allergyUnconfirmed) resItems.push({ label: '알레르기 여부는 예약·주문 전에 별도로 확인해 주세요.', count: null, note: '' });
    view.sections.push({ id: 'reservation-notes', heading: '식당 예약 참고사항', defaultOpen: false, countHint: '', items: resItems, empty: '참고사항 없음' });

    // 상단 한 줄 요약 — Must Avoid 먼저
    var parts = [];
    if (mustItems.length) parts.push('Must Avoid: ' + mustItems.map(function (x) { return x.label; }).join(' · '));
    if (cards.length) parts.push('Taste Match 후보 ' + cards.length + '개');
    if (checkCards.length) parts.push('확인 필요 후보 ' + checkCards.length + '개');
    view.summaryLine = parts.length ? parts.join(' · ') : '';
    view.bottomButton = true;
    view.preview = {
      warningNeutral: NOTICE_ALLERGY_NEUTRAL,
      warningIrrevocable: NOTICE_IRREVOCABLE,
      warningResidual: NOTICE_RESIDUAL,
      singleCardNotice: internal.flags.singleCard ? NOTICE_SINGLE_CARD : null, 
      allergenDictNotice: NOTICE_ALLERGEN_DICT_OMITTED,
      previewText: internal.shareText || '',
      signature: canonicalJSON(internal.share)
    };
    view.messages = { b1: internal.gateId === 'B1' ? (internal.reason === B1_REASON_CONTRADICTION ? B1_CONTRADICTION_MESSAGE : '분류할 수 없는 알레르기 항목이 있어 맞춤 메뉴 추천을 보류했어요.') : null };
    return view;
  }

  function layerAMessage(id) {
    if (id === 'A1') return '세션이 만료되었거나 권한이 없습니다 — 다시 로그인하거나 다시 조회해 주세요.';
    if (id === 'A2') return '종료된 모임 — 메뉴 가이드 비활성';
    if (id === 'A3') return '정보를 불러오지 못했습니다 — 다시 시도';
    if (id === 'A4') return '아직 공개된 명함이 없어 가이드를 만들 수 없어요.';
    return '';
  }

  function toShareDTO(internal) {
    // 화이트리스트 필드만 조립한다(스프레드·Object.assign 금지) — 숫자·알레르기 필드 없음.
    // QA round 2 (차분 추론 0): 아래 규칙은 알레르기 상태(none/private/disclosed/철회/재동의/미분류/공개 인원)와 무관하다.
    //   · 추천 메뉴(menuNames)는 항상 빈 배열 — 알레르기·재료 판정에 의존하는 계산 결과이므로 외부 요약에서 일관되게 생략.
    //   · notices 는 상태와 무관한 고정 목록(예약 인원 · 알레르기 미포함 · 추천 메뉴 생략).
    //   · avoidLabels = avoids 입력만, likeLabels/drinkLabels = likes·음료 선호, diningLabels = 승인 라벨, noAlcohol = 입력값.
    //   · B1(미분류 알레르기) 게이트여도 likeLabels·drinkLabels 를 그대로 담는다(게이트 유무가 요약에 새지 않게).
    var header = SHARE_HEADER;
    if (internal.layer === 'A') {
      return { header: header, notices: [layerAMessage(internal.gateId)], avoidLabels: [], likeLabels: [], menuNames: [], diningLabels: [], drinkLabels: [], noAlcohol: false, footer: SHARE_FOOTER };
    }
    var notices = [SHARE_RESERVATION_NOTICE, SHARE_ALLERGY_NOTICE, SHARE_MENUS_OMITTED_NOTICE];
    var avoidLabels = [];
    var likeLabels = [];
    var diningLabels = [];
    var drinkLabels = [];
    // QA round 3 — QA-23: 알레르기 사전 일치 재료명은 외부 요약에서 제외한다(입력값만으로 결정 · 상태 무관).
    (internal.reservation.avoidLabelsShare || []).forEach(function (l) { avoidLabels.push(String(l)); });
    (internal.reservation.likeLabelsShare || []).forEach(function (l) { likeLabels.push(String(l)); });
    internal.reservation.drinkLabels.forEach(function (l) { drinkLabels.push(String(l)); });
    internal.shareDining.forEach(function (l) { diningLabels.push(String(l)); });
    return { header: header, notices: notices, avoidLabels: avoidLabels, likeLabels: likeLabels, menuNames: [], diningLabels: diningLabels, drinkLabels: drinkLabels, noAlcohol: internal.reservation.noAlcohol === true, footer: SHARE_FOOTER };
  }

  function formatShareText(dto) {
    var lines = [dto.header];
    (dto.notices || []).forEach(function (n) { lines.push(n); });
    var body = [];
    if (dto.noAlcohol) body.push('· 논알코올 옵션 요청 있음');
    if (dto.avoidLabels && dto.avoidLabels.length) body.push('· 피해 주실 재료: ' + dto.avoidLabels.join(', '));
    if (dto.likeLabels && dto.likeLabels.length) body.push('· 선호: ' + dto.likeLabels.join(' · '));
    if (dto.menuNames && dto.menuNames.length) body.push('· 추천 메뉴: ' + dto.menuNames.join(', '));
    if (dto.diningLabels && dto.diningLabels.length) body.push('· 요청 사항: ' + dto.diningLabels.join(', '));
    if (dto.drinkLabels && dto.drinkLabels.length) body.push('· 음료: ' + dto.drinkLabels.join(' · '));
    if (body.length) { lines.push(''); lines = lines.concat(body); }
    lines.push(''); lines.push(dto.footer);
    return lines.join('\n');
  }

  function verifyPreview(previewSignature, freshDto) {
    var sig = canonicalJSON(freshDto);
    return { ok: sig === previewSignature, signature: sig };
  }

  /* ---------------------------------------------------------------- LEX 검증 (LEX-01~20) */
  function runLexChecks(lex, catalog, opts) {
    opts = opts || {};
    var res = {};
    function set(id, ok, detail) { res[id] = { ok: !!ok, detail: ok ? '' : (detail || 'violation') }; return !!ok; }
    var groupsAll = Object.assign({}, lex.allergenGroups || {}, lex.nonStatutoryAllergenGroups || {});
    var dietaryAll = Object.assign({}, lex.dietaryRestrictions || {}, lex.dietaryPreferences || {});
    var validGroupOrDiet = Object.assign({}, groupsAll, dietaryAll);
    var termByKey = {};
    (lex.terms || []).forEach(function (t) { termByKey[t.key] = t; });
    var cats = lex.categories || {};

    // LEX-01 필수 키·타입
    var req = ['schemaVersion', 'statutoryKR', 'allergenGroups', 'nonStatutoryAllergenGroups', 'dietaryRestrictions', 'dietaryPreferences', 'ambiguousTerms', 'categories', 'terms'];
    var m1 = [];
    req.forEach(function (k) { if (!(k in lex)) m1.push('missing ' + k); });
    if (lex.schemaVersion !== 3) m1.push('schemaVersion');
    if (!Array.isArray(lex.terms) || !Array.isArray(lex.ambiguousTerms)) m1.push('terms/ambiguousTerms type');
    if (typeof lex.categories !== 'object' || Array.isArray(lex.categories)) m1.push('categories type');
    set('LEX-01', m1.length === 0, m1.join(', '));

    // LEX-02 subtypes 객체 · 다중 4그룹 필수 · 단일 그룹 금지
    var m2 = [];
    MULTI_SUBTYPE_GROUPS.forEach(function (g) { if (!lex.allergenGroups[g] || !lex.allergenGroups[g].subtypes || typeof lex.allergenGroups[g].subtypes !== 'object' || Array.isArray(lex.allergenGroups[g].subtypes)) m2.push(g + ' subtypes'); });
    Object.keys(lex.allergenGroups).forEach(function (g) {
      var sg = lex.allergenGroups[g].subtypes;
      if (sg !== undefined) {
        if (typeof sg !== 'object' || Array.isArray(sg)) { m2.push(g + ' subtypes not object'); return; }
        Object.keys(sg).forEach(function (s) { if (typeof sg[s] !== 'object' || !sg[s].term || !sg[s].labelKo) m2.push(g + '.' + s + ' def'); });
      }
      if (MULTI_SUBTYPE_GROUPS.indexOf(g) < 0 && sg !== undefined) m2.push(g + ' single group has subtypes');
    });
    set('LEX-02', m2.length === 0, m2.join(', '));

    // LEX-03 subtype term 일치
    var m3 = [];
    Object.keys(lex.allergenGroups).forEach(function (g) {
      var sg = lex.allergenGroups[g].subtypes || {};
      Object.keys(sg).forEach(function (s) {
        var t = termByKey[sg[s].term];
        if (!t || t.allergen !== g || t.subtype !== s) m3.push(g + '.' + s);
      });
    });
    set('LEX-03', m3.length === 0, m3.join(', '));

    // LEX-04 statutoryKR 19종 + pending 4종
    var m4 = [];
    var items = (lex.statutoryKR && lex.statutoryKR.items) || [];
    if (items.length !== 19) m4.push('items ' + items.length);
    var ids = items.map(function (i) { return i.id; });
    STATUTORY_KR_19.forEach(function (id) { if (ids.indexOf(id) < 0) m4.push('missing ' + id); });
    ids.forEach(function (id) { if (STATUTORY_KR_19.indexOf(id) < 0) m4.push('extra ' + id); });
    if (new Set(ids).size !== ids.length) m4.push('duplicate id');
    var pending = (lex.statutoryKR && lex.statutoryKR.pending && lex.statutoryKR.pending.items) || [];
    if (pending.length !== 4) m4.push('pending ' + pending.length);
    if (!lex.statutoryKR || !lex.statutoryKR.source || !lex.statutoryKR.retrievedAt) m4.push('source/date');
    set('LEX-04', m4.length === 0, m4.join(', '));

    // LEX-05 statutory items map 실재 + 도달 경로
    var m5 = [];
    [].concat(items, pending).forEach(function (it) {
      var mp = it.map || {};
      var g = groupsAll[mp.group];
      if (!g) { m5.push(it.id + ' group ' + mp.group); return; }
      if (mp.subtype && !(g.subtypes && g.subtypes[mp.subtype])) m5.push(it.id + ' subtype ' + mp.subtype);
      if (mp.subgroup && !(g.subgroups && g.subgroups[mp.subgroup])) m5.push(it.id + ' subgroup ' + mp.subgroup);
      var reach = (lex.terms || []).some(function (t) {
        if (mp.subtype) return t.allergen === mp.group && t.subtype === mp.subtype;
        if (mp.subgroup) return t.kind === 'allergen_subgroup_term' && t.allergen === mp.group && t.subgroup === mp.subgroup;
        return (t.allergen === mp.group && t.kind !== 'allergen_subgroup_term');
      });
      if (!reach) m5.push(it.id + ' no input path');
    });
    set('LEX-05', m5.length === 0, m5.join(', '));

    // LEX-06 term.allergen → 그룹
    var m6 = [];
    (lex.terms || []).forEach(function (t) { if (t.allergen && !groupsAll[t.allergen]) m6.push(t.key + ' -> ' + t.allergen); });
    set('LEX-06', m6.length === 0, m6.join(', '));

    // LEX-07 subtype / scope subgroup
    var m7 = [];
    (lex.terms || []).forEach(function (t) {
      if (t.subtype) { var g = lex.allergenGroups[t.allergen]; if (!g || !g.subtypes || !g.subtypes[t.subtype]) m7.push(t.key + ' subtype ' + t.subtype); }
      if (t.scope === 'subgroup') { var g2 = groupsAll[t.allergen]; if (!g2 || !g2.subgroups || !g2.subgroups[t.subgroup]) m7.push(t.key + ' subgroup ' + t.subgroup); }
    });
    set('LEX-07', m7.length === 0, m7.join(', '));

    // LEX-08 모든 subtype 에 term (고아 subtype 0)
    var m8 = []; var totalSub = 0;
    Object.keys(lex.allergenGroups).forEach(function (g) {
      var sg = lex.allergenGroups[g].subtypes || {};
      Object.keys(sg).forEach(function (s) {
        totalSub++;
        var t = termByKey[sg[s].term];
        if (!t || t.allergen !== g || t.subtype !== s) m8.push(g + '/' + s);
      });
    });
    if (totalSub !== 26) m8.push('subtype count ' + totalSub + ' (expected 26 after R01 pecan)');
    set('LEX-08', m8.length === 0, m8.join(', '));

    // LEX-09 동의어 유일성 (정규화·공백제거)
    var m9 = []; var seenSyn = {};
    function addSyn(s, owner) {
      var k = normText(s), kc = compactKey(s);
      [k, kc].forEach(function (kk) {
        if (seenSyn[kk] && seenSyn[kk] !== owner) m9.push(kk + ' (' + seenSyn[kk] + ' / ' + owner + ')');
        seenSyn[kk] = seenSyn[kk] || owner;
      });
    }
    (lex.terms || []).forEach(function (t) { (t.synonyms || []).forEach(function (s) { addSyn(s, t.key); }); });
    (lex.ambiguousTerms || []).forEach(function (a) { (a.synonyms || []).forEach(function (s) { addSyn(s, a.key); }); });
    set('LEX-09', m9.length === 0, m9.join(', '));

    // LEX-10 categories refs + parents/children 대칭
    var m10 = [];
    (lex.terms || []).forEach(function (t) { (t.categories || []).forEach(function (c) { if (!cats[c]) m10.push(t.key + ' cat ' + c); }); });
    Object.keys(cats).forEach(function (c) {
      (cats[c].parents || []).forEach(function (p) { if (!cats[p]) m10.push(c + ' parent ' + p); else if ((cats[p].children || []).indexOf(c) < 0) m10.push('asym ' + p + '->' + c); });
      (cats[c].children || []).forEach(function (ch) { if (!cats[ch]) m10.push(c + ' child ' + ch); else if ((cats[ch].parents || []).indexOf(c) < 0) m10.push('asym ' + ch + '->' + c); });
    });
    set('LEX-10', m10.length === 0, m10.join(', '));

    // LEX-11 containsAllergens/mayContain/contains/possibleIngredients refs
    var m11 = [];
    function checkRef(owner, arr) {
      (arr || []).forEach(function (e) {
        var grp = e.group || null;
        var okTerm = e.termKey && termByKey[e.termKey];
        if (e.termKey && !okTerm) m11.push(owner + ' termKey ' + e.termKey);
        if (grp) {
          if (!validGroupOrDiet[grp]) m11.push(owner + ' group ' + grp);
          if (e.subtype) { var g = groupsAll[grp]; if (!g || !g.subtypes || !g.subtypes[e.subtype]) m11.push(owner + ' subtype ' + e.subtype); }
        } else if (!e.termKey) m11.push(owner + ' empty entry');
      });
    }
    (lex.terms || []).forEach(function (t) { checkRef('term:' + t.key, t.containsAllergens); checkRef('term:' + t.key, t.mayContain); });
    ((catalog && catalog.menus) || []).forEach(function (m) { checkRef('menu:' + m.id, m.contains); checkRef('menu:' + m.id, m.mayContain); checkRef('menu:' + m.id, m.possibleIngredients); });
    ((catalog && catalog.drinks) || []).forEach(function (d) { checkRef('drink:' + d.id, d.contains); checkRef('drink:' + d.id, d.mayContain); checkRef('drink:' + d.id, d.possibleIngredients); });
    ((catalog && catalog.cookingRisk) ? Object.keys(catalog.cookingRisk) : []).forEach(function (cm) { checkRef('cookingRisk:' + cm, catalog.cookingRisk[cm].possible); });
    set('LEX-11', m11.length === 0, m11.join(', '));

    // LEX-12 dietaryRestrictions / dietaryPreferences refs
    var m12 = [];
    Object.keys(lex.dietaryRestrictions || {}).forEach(function (k) {
      var r = lex.dietaryRestrictions[k];
      [].concat(r.excludesTerms || [], r.containsLactose || []).forEach(function (tk) { if (!termByKey[tk]) m12.push(k + ' term ' + tk); });
    });
    Object.keys(lex.dietaryPreferences || {}).forEach(function (k) {
      var r = lex.dietaryPreferences[k];
      (r.excludesGroups || []).forEach(function (g) { if (!validGroupOrDiet[g]) m12.push(k + ' group ' + g); });
      (r.excludesTerms || []).forEach(function (tk) { if (!termByKey[tk]) m12.push(k + ' term ' + tk); });
    });
    set('LEX-12', m12.length === 0, m12.join(', '));

    // LEX-13 혼용 금지
    var m13 = [];
    function synHas(key, words) { var t = termByKey[key]; if (!t) { m13.push('missing term ' + key); return; } (t.synonyms || []).forEach(function (s) { if (words.indexOf(normText(s)) >= 0) m13.push(key + ' has ' + s); }); }
    synHas('wheat', ['빵가루', '면', '부침가루']); synHas('peanut', ['땅콩버터', 'peanut butter']); synHas('milk', ['유제품', 'dairy']);
    synHas('soy', ['두부', '된장', '콩']); synHas('sesame', ['깨']); synHas('spicy', ['고추']);
    if (termByKey.treenut) Object.keys(treenut_subtype_keys()).forEach(function (s) { if ((termByKey.treenut.synonyms || []).map(normText).indexOf(s) >= 0) m13.push('treenut group has subtype ' + s); });
    ['fish', 'mollusk'].forEach(function (g) { var t = termByKey[g]; if (t) Object.keys((lex.allergenGroups[g].subtypes) || {}).forEach(function (s) { if ((t.synonyms || []).map(normText).indexOf(s) >= 0) m13.push(g + ' group has subtype ' + s); }); });
    if (termByKey.shellfish_kr && (termByKey.shellfish_kr.synonyms || []).map(normText).indexOf('shellfish') >= 0) m13.push('shellfish_kr has shellfish (R02)');
    set('LEX-13', m13.length === 0, m13.join(', '));

    function treenut_subtype_keys() { return { almond: '아몬드', walnut: '호두', cashew: '캐슈', pistachio: '피스타치오', hazelnut: '헤이즐넛', macadamia: '마카다미아', brazilnut: '브라질넛', pecan: '피칸', pine_nut: '잣' }; }

    // LEX-14 (R04 개정) 가공·파생·복합 containsAllergens 배열(빈 배열 허용, 확인된 없음 구분) · unknown_composite 단정 0
    var m14 = [];
    (lex.terms || []).forEach(function (t) {
      if (['processed_food', 'derived_food', 'composite'].indexOf(t.kind) >= 0) {
        if (!Array.isArray(t.containsAllergens)) { m14.push(t.key + ' missing containsAllergens'); return; }
        if (!Array.isArray(t.confirmedAbsent)) { m14.push(t.key + ' missing confirmedAbsent'); return; }
        if (['verified', 'partial', 'insufficient'].indexOf(t.dataCompleteness) < 0) m14.push(t.key + ' dataCompleteness');
        if (!t.containsAllergens.length && !t.confirmedAbsent.length && t.dataCompleteness === 'verified') m14.push(t.key + ' unverified empty without confirmedAbsent');
      }
      if (t.kind === 'unknown_composite') {
        if (t.allergen) m14.push(t.key + ' unknown_composite allergen');
        if (Array.isArray(t.containsAllergens) && t.containsAllergens.length) m14.push(t.key + ' unknown_composite containsAllergens');
      }
    });
    set('LEX-14', m14.length === 0, m14.join(', '));

    // LEX-15 catalog menus contains refs
    var m15 = [];
    ((catalog && catalog.menus) || []).forEach(function (m) {
      (m.contains || []).concat(m.mayContain || [], m.possibleIngredients || []).forEach(function (e) {
        if (e.termKey && !termByKey[e.termKey]) m15.push(m.id + ' termKey ' + e.termKey);
        if (e.group && !validGroupOrDiet[e.group]) m15.push(m.id + ' group ' + e.group);
        if (e.group && e.subtype) { var g = groupsAll[e.group]; if (!g || !g.subtypes || !g.subtypes[e.subtype]) m15.push(m.id + ' subtype ' + e.subtype); }
      });
    });
    set('LEX-15', m15.length === 0, m15.join(', '));

    // LEX-16 menus style/category/cooking/taste/drink refs
    var m16 = [];
    var styleIds = {}; ((catalog && catalog.styles) || []).forEach(function (s) { styleIds[s.id] = true; });
    var drinkIds = {}; ((catalog && catalog.drinks) || []).forEach(function (d) { drinkIds[d.id] = true; });
    var cr = (catalog && catalog.cookingRisk) || {};
    function checkMenuRefs(m, label) {
      (m.styleIds || []).forEach(function (s) { if (!styleIds[s]) m16.push(label + ' style ' + s); });
      (m.categoryIds || []).forEach(function (c) { if (!cats[c]) m16.push(label + ' category ' + c); });
      (m.cookingMethods || []).forEach(function (c) { if (!cr[c]) m16.push(label + ' cooking ' + c); });
      (m.tasteAttributes || []).forEach(function (tt) { if (!termByKey[tt] || termByKey[tt].kind !== 'taste') m16.push(label + ' taste ' + tt); });
    }
    ((catalog && catalog.menus) || []).forEach(function (m) {
      checkMenuRefs(m, 'menu:' + m.id);
      (m.drinkPairing || []).forEach(function (d) { if (!drinkIds[d]) m16.push('menu:' + m.id + ' pairing ' + d); });
    });
    set('LEX-16', m16.length === 0, m16.join(', '));

    // LEX-17 drinks 필수 필드 + refs
    var m17 = [];
    var drinkReq = ['contains', 'mayContain', 'possibleIngredients', 'confirmedAbsent', 'dataCompleteness', 'styleIds'];
    ((catalog && catalog.drinks) || []).forEach(function (d) {
      drinkReq.forEach(function (f) { if (!(f in d)) m17.push(d.id + ' missing ' + f); });
      checkMenuRefs(d, 'drink:' + d.id);
      (d.styleIds || []).forEach(function (s) { if (!styleIds[s]) m17.push('drink:' + d.id + ' style ' + s); });
      (d.contains || []).concat(d.mayContain || [], d.possibleIngredients || []).forEach(function (e) {
        if (e.termKey && !termByKey[e.termKey]) m17.push('drink:' + d.id + ' termKey ' + e.termKey);
        if (e.group && !validGroupOrDiet[e.group]) m17.push('drink:' + d.id + ' group ' + e.group);
      });
    });
    if (((catalog && catalog.drinks) || []).length === 0) m17.push('no drinks');
    set('LEX-17', m17.length === 0, m17.join(', '));

    // LEX-18 dataCompleteness enum + confirmedAbsent↔contains 모순
    var m18 = [];
    function checkCompleteness(item, label) {
      if (['verified', 'partial', 'insufficient'].indexOf(item.dataCompleteness) < 0) m18.push(label + ' dataCompleteness ' + item.dataCompleteness);
      if (!Array.isArray(item.confirmedAbsent)) m18.push(label + ' no confirmedAbsent');
      var cont = item.contains || [];
      (item.confirmedAbsent || []).forEach(function (a) {
        if (cont.some(function (c) { return c.group === a.group && ((c.subtype || null) === (a.subtype || null) || (!a.subtype && !c.subtype)); })) m18.push(label + ' contradiction ' + a.group + '/' + (a.subtype || '*'));
      });
    }
    ((catalog && catalog.menus) || []).forEach(function (m) { checkCompleteness(m, 'menu:' + m.id); });
    ((catalog && catalog.drinks) || []).forEach(function (d) { checkCompleteness(d, 'drink:' + d.id); });
    set('LEX-18', m18.length === 0, m18.join(', '));

    // LEX-19 id 유일성 + 순환 0
    var m19 = [];
    function uniqIds(list, label, field) { var seen = {}; (list || []).forEach(function (x) { var k = x[field || 'id']; if (seen[k]) m19.push(label + ' dup ' + k); seen[k] = true; }); }
    uniqIds(catalog && catalog.menus, 'menu'); uniqIds(catalog && catalog.drinks, 'drink'); uniqIds(catalog && catalog.styles, 'style');
    uniqIds(lex.terms, 'term', 'key');
    // category tree cycle
    var visited = {}, stack = {};
    function dfsCat(c) { if (stack[c]) { m19.push('category cycle ' + c); return; } if (visited[c]) return; visited[c] = true; stack[c] = true; (cats[c] ? cats[c].parents || [] : []).forEach(dfsCat); stack[c] = false; }
    Object.keys(cats).forEach(dfsCat);
    // term containsAllergens termKey chain cycle
    var tvis = {}, tstack = {};
    function dfsTerm(k) { if (tstack[k]) { m19.push('term cycle ' + k); return; } if (tvis[k]) return; var t = termByKey[k]; if (!t) return; tvis[k] = true; tstack[k] = true; (t.containsAllergens || []).forEach(function (c) { if (c.termKey) dfsTerm(c.termKey); }); tstack[k] = false; }
    Object.keys(termByKey).forEach(dfsTerm);
    set('LEX-19', m19.length === 0, m19.join(', '));

    // LEX-21 (QA-01·08) — 식당 메뉴·음료의 완성 요리 단위 confirmedAbsent 금지(레시피 확인 전) · components 구조 검증
    var m21 = [];
    function checkDishScope(item, label) {
      if (item.recipeVerified === true) return;
      if ((item.confirmedAbsent || []).length) m21.push(label + ' dish-level confirmedAbsent');
      if (item.dataCompleteness === 'verified') m21.push(label + ' verified without recipeVerified');
    }
    ((catalog && catalog.menus) || []).forEach(function (m) { checkDishScope(m, 'menu:' + m.id); });
    ((catalog && catalog.drinks) || []).forEach(function (d) { checkDishScope(d, 'drink:' + d.id); });
    [].concat((catalog && catalog.menus) || [], (catalog && catalog.drinks) || []).forEach(function (it) {
      if (it.components === undefined) return;
      if (!Array.isArray(it.components) || !it.components.length) { m21.push(it.id + ' components empty'); return; }
      var seenC = {};
      it.components.forEach(function (c) {
        if (!c.id || seenC[c.id]) m21.push(it.id + ' component id');
        seenC[c.id] = true;
        if (!c.labelKo) m21.push(it.id + ' component labelKo ' + c.id);
        if (['verified', 'partial', 'insufficient'].indexOf(c.dataCompleteness) < 0) m21.push(it.id + ' component completeness ' + c.id);
        (c.contains || []).concat(c.mayContain || []).forEach(function (e) {
          if (e.termKey && !termByKey[e.termKey]) m21.push(it.id + ' component termKey ' + e.termKey);
          if (e.group && !validGroupOrDiet[e.group]) m21.push(it.id + ' component group ' + e.group);
        });
      });
    });
    set('LEX-21', m21.length === 0, m21.join(', '));

    // LEX-20 v2 예시 회귀 — V-01~V-14 유형 주입 시 LEX-01~19 가 검출
    var detected = 0, total = 0, missed = [];
    if (opts.skipLex20) return res;
    function inject(name, expected, mutate) {
      total++;
      var lx = clone(lex), ct = clone(catalog);
      try { mutate(lx, ct); } catch (e) { missed.push(name + ' mutate error'); return; }
      var r = runLexChecks(lx, ct, { skipLex20: true });
      var hit = expected.some(function (id) { return !r[id].ok; });
      if (hit) detected++; else missed.push(name + ' → ' + expected.join('/'));
    }
    inject('V-01 undefined category(wheat->snack)', ['LEX-10'], function (lx) { lx.terms.find(function (t) { return t.key === 'wheat'; }).categories.push('snack_undefined'); });
    inject('V-02 category children undefined', ['LEX-10'], function (lx, ct) { lx.categories.seafood.children.push('mollusk_food_undefined'); });
    inject('V-03 gluten grain term missing', ['LEX-12'], function (lx) { lx.dietaryRestrictions.gluten.excludesTerms.push('quinoa_undefined'); });
    inject('V-04 lactose term missing', ['LEX-12'], function (lx) { lx.dietaryRestrictions.lactose.containsLactose.push('cream_undefined'); });
    inject('V-05 menu termKey fish missing', ['LEX-15'], function (lx, ct) { ct.menus[0].contains.push({ termKey: 'fish_undefined' }); });
    inject('V-06 menu group mollusk subtype clam missing', ['LEX-15'], function (lx, ct) { ct.menus[1].contains.push({ group: 'mollusk', subtype: 'clam_undefined' }); });
    inject('V-07 menu category undefined', ['LEX-16'], function (lx, ct) { ct.menus[1].categoryIds.push('mollusk_food_undefined'); });
    inject('V-08 drinkPairing undefined', ['LEX-16'], function (lx, ct) { ct.menus[1].drinkPairing.push('white_wine_undefined'); });
    inject('V-09 subtype term missing', ['LEX-03', 'LEX-08'], function (lx) { lx.terms = lx.terms.filter(function (t) { return t.key !== 'almond'; }); });
    inject('V-10 subgroup term missing(shellfish_kr)', ['LEX-05'], function (lx) { lx.terms = lx.terms.filter(function (t) { return t.key !== 'shellfish_kr'; }); });
    inject('V-11 drinks missing dataCompleteness', ['LEX-17'], function (lx, ct) { delete ct.drinks[0].dataCompleteness; });
    inject('V-12 drinks style missing', ['LEX-17'], function (lx, ct) { ct.drinks[0].styleIds.push('undefined_style'); });
    inject('V-13 synonym mixed (wheat ← 빵가루)', ['LEX-13'], function (lx) { lx.terms.find(function (t) { return t.key === 'wheat'; }).synonyms.push('빵가루'); });
    inject('V-14 treenut label/subtype mix', ['LEX-13', 'LEX-08', 'LEX-02'], function (lx) { lx.allergenGroups.treenut.subtypes.almond.term = 'walnut'; });
    inject('V-14b unknown_composite assertion', ['LEX-14'], function (lx) { lx.terms.find(function (t) { return t.key === 'broth_unknown'; }).containsAllergens = [{ group: 'soy' }]; });
    inject('V-15 statutory count 18', ['LEX-04'], function (lx) { lx.statutoryKR.items.pop(); });
    inject('V-16 statutory map missing', ['LEX-05'], function (lx) { lx.statutoryKR.items[0].map.group = 'no_such_group'; });
    inject('V-17 term allergen dangling', ['LEX-06'], function (lx) { lx.terms.find(function (t) { return t.key === 'shrimp'; }).allergen = 'no_such'; });
    inject('V-18 synonym duplicate', ['LEX-09'], function (lx) { lx.terms.find(function (t) { return t.key === 'crab'; }).synonyms.push('새우'); });
    inject('V-19 menu dataCompleteness invalid', ['LEX-18'], function (lx, ct) { ct.menus[0].dataCompleteness = 'unknown'; });
    inject('V-20 duplicate menu id', ['LEX-19'], function (lx, ct) { ct.menus.push(clone(ct.menus[0])); });
    inject('V-21 processed food missing containsAllergens', ['LEX-14'], function (lx) { delete lx.terms.find(function (t) { return t.key === 'peanut_butter'; }).containsAllergens; });
    inject('V-22 shellfish syn on shellfish_kr (R02)', ['LEX-13'], function (lx) { lx.terms.find(function (t) { return t.key === 'shellfish_kr'; }).synonyms.push('shellfish'); });
    set('LEX-20', detected >= 14 && missed.length === 0, 'detected ' + detected + '/' + total + (missed.length ? ' missed: ' + missed.join('; ') : ''));
    return res;
  }

  function validateLexicon(lex, catalog) {
    var r = runLexChecks(lex, catalog);
    var bad = Object.keys(r).filter(function (k) { return !r[k].ok; });
    return { ok: bad.length === 0, results: r, failed: bad };
  }

  /* ---------------------------------------------------------------- 공개 API */
  function buildMenuGuide(cards, lex, catalog, opts) {
    var internal = evaluate(cards, lex, catalog, opts);
    return { internal: internal, view: internal.view, share: internal.share, shareText: internal.shareText };
  }

  return {
    NOTICE_STANDARD: NOTICE_STANDARD, NOTICE_ALLERGY_NEUTRAL: NOTICE_ALLERGY_NEUTRAL, NOTICE_SCREEN_BANNER: NOTICE_SCREEN_BANNER,
    NOTICE_IRREVOCABLE: NOTICE_IRREVOCABLE, NOTICE_RESIDUAL: NOTICE_RESIDUAL, NOTICE_SINGLE_CARD: NOTICE_SINGLE_CARD,
    NOTICE_B1_SHARE: NOTICE_B1_SHARE, NOTICE_NO_MENU_SHARE: NOTICE_NO_MENU_SHARE,
    B1_REASON_CONTRADICTION: B1_REASON_CONTRADICTION, NOTICE_ALLERGY_CONTRADICTION: NOTICE_ALLERGY_CONTRADICTION,
    B1_CONTRADICTION_MESSAGE: B1_CONTRADICTION_MESSAGE, B1_CONTRADICTION_DRINK_MESSAGE: B1_CONTRADICTION_DRINK_MESSAGE,
    NOTICE_CHECK_NEEDED_SHARE: NOTICE_CHECK_NEEDED_SHARE, NOTICE_CHECK_NEEDED_CANDIDATES: NOTICE_CHECK_NEEDED_CANDIDATES,
    COURSE_ROLE_LABELS: COURSE_ROLE_LABELS, COURSE_ROLE_ORDER: COURSE_ROLE_ORDER.slice(),
    SHARE_HEADER: SHARE_HEADER, SHARE_FOOTER: SHARE_FOOTER, SHARE_RESERVATION_NOTICE: SHARE_RESERVATION_NOTICE, SHARE_ALLERGY_NOTICE: SHARE_ALLERGY_NOTICE,
    SHARE_MENUS_OMITTED_NOTICE: SHARE_MENUS_OMITTED_NOTICE,
    TASTE_MATCH_HEADING: TASTE_MATCH_HEADING, TASTE_MATCH_DESC: TASTE_MATCH_DESC, TASTE_MATCH_SAFETY_NOTE: TASTE_MATCH_SAFETY_NOTE, TASTE_MATCH_EMPTY: TASTE_MATCH_EMPTY,
    BADGE_UNVERIFIED: BADGE_UNVERIFIED, DRINK_CHECK_NEEDED_NOTE: DRINK_CHECK_NEEDED_NOTE, NOTICE_ALLERGEN_DICT_OMITTED: NOTICE_ALLERGEN_DICT_OMITTED,
    allergenLabelKeys: allergenLabelKeys, isAllergenDictLabel: isAllergenDictLabel,
    shareUnsafeKeywords: shareUnsafeKeywords, hasMedicalAllergyTerm: hasMedicalAllergyTerm, isExternalShareUnsafeLabel: isExternalShareUnsafeLabel,
    APPROVED_CONSTANTS: APPROVED_CONSTANTS.slice(), APPROVED_CONSTANTS_R1: APPROVED_CONSTANTS_R1.slice(), APPROVED_CONSTANTS_R2: APPROVED_CONSTANTS_R2.slice(),
    DINING_LABELS: DINING_LABELS, DRINK_LABELS: DRINK_LABELS,
    STATUS: STATUS, REASON_TEXT: REASON_TEXT, MAY_REASON_LABEL: MAY_REASON_LABEL,
    normText: normText, compactKey: compactKey, stripParticle: stripParticle, seedKey: seedKey, seedLabel: seedLabel,
    buildIndex: buildIndex, buildCatalogIndex: buildCatalogIndex,
    classifyAllergyString: classifyAllergyString, seedFromAllergyText: seedFromAllergyText,
    classifyLike: classifyLike, classifyAvoid: classifyAvoid, classifyDrinkPref: classifyDrinkPref, classifyDiningNote: classifyDiningNote,
    normalizeCard: normalizeCard, classifyCard: classifyCard,
    expandContains: expandContains, expandMay: expandMay, getComponents: getComponents, judgeScope: judgeScope, judge: judge, reasonText: reasonText, scopedReasonText: scopedReasonText, scopeStatusText: scopeStatusText,
    judgeGluten: judgeGluten, judgeLactose: judgeLactose, judgePreference: judgePreference,
    menuMatchesLike: menuMatchesLike, menuMatchesAvoid: menuMatchesAvoid, compareCandidates: compareCandidates,
    evaluate: evaluate, buildMenuGuide: buildMenuGuide, toViewModel: toViewModel, toShareDTO: toShareDTO, formatShareText: formatShareText,
    verifyPreview: verifyPreview, canonicalJSON: canonicalJSON,
    checkForbidden: checkForbidden, checkGuaranteePhrases: checkGuaranteePhrases,
    runLexChecks: runLexChecks, validateLexicon: validateLexicon, clone: clone
  };
});
