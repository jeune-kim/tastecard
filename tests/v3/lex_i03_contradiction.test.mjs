/* ============================================================
   TasteCard — LEX-I03 알레르기 모순 입력 심층 방어 (Node 단위 테스트)
   ------------------------------------------------------------
   대상: v3/ui/menu-guide-model.js — allergy state 가 explicit_none/none 인데
         비어 있지 않은 유효 알레르기 항목이 함께 온 모순 입력.
   기대: 정상 explicit_none 처리 금지 · B1(추천 보류 · held_allergy_contradiction) ·
         음식·음료 맞춤 추천 모두 보류 · 알레르기 정보 확인 필요 안내 ·
         항목 자동 분류 0 · 원본 입력 불변 · 외부 ShareDTO/shareText 비노출 · 5상태 차분 0.
   실행:
       node --test tests/v3/lex_i03_contradiction.test.mjs
   (Node 22 · 외부 의존성 0 · 네트워크 0 · 실제 사전/카탈로그 JSON 사용)
   ============================================================ */
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, '..', '..');
const M = require(path.join(ROOT, 'v3', 'ui', 'menu-guide-model.js'));
const lex = JSON.parse(fs.readFileSync(path.join(ROOT, 'v3', 'ui', 'menu-guide-lexicon.json'), 'utf8'));
const cat = JSON.parse(fs.readFileSync(path.join(ROOT, 'v3', 'ui', 'menu-catalog.ko.json'), 'utf8'));

let passed = 0, failed = 0;
function ck(id, cond, msg) {
  if (cond) { passed++; console.log('  PASS  ' + id + '  ' + msg); return true; }
  failed++; console.log('  FAIL  ' + id + '  ' + msg); assert.fail(id + ' :: ' + msg);
}
function eqv(id, actual, expected, msg) {
  return ck(id, actual === expected, msg + ' [실측=' + JSON.stringify(actual) + (actual === expected ? '' : ' 기대=' + JSON.stringify(expected)) + ']');
}

/* ---------------------------------------------------------------- 픽스처 (가상 데이터만) */
const U1_CARD = { nameKo: '가상 A', likes: ['프렌치'], avoids: ['고수'], drinkPrefs: ['와인'], notes: [] };
const U2_CARD = { nameKo: '가상 B', likes: ['프렌치'], avoids: ['고수'], drinkPrefs: ['사케'], notes: [] };
function objCard(id, allergy, card) {
  return { userId: id, card: Object.assign({}, id === 'u1' ? U1_CARD : U2_CARD, card || {}), allergy: allergy };
}
function flatCard(id, st, al, extra) {
  return Object.assign({ userId: id, card: Object.assign({}, id === 'u1' ? U1_CARD : U2_CARD) }, { allergyState: st, allergies: al }, extra || {});
}
const u2 = () => objCard('u2', { state: 'explicit_none', items: [] });
function build(u1Cards) { return M.buildMenuGuide(u1Cards, lex, cat, {}); }
function buildU1(u1) { return M.buildMenuGuide([u1, u2()], lex, cat, {}); }

const FIXED_NOTICES = [M.SHARE_RESERVATION_NOTICE, M.SHARE_ALLERGY_NOTICE, M.SHARE_MENUS_OMITTED_NOTICE];
const EXPECTED_SHARE_KEYS = ['header', 'notices', 'avoidLabels', 'likeLabels', 'menuNames', 'diningLabels', 'drinkLabels', 'noAlcohol', 'footer'].sort();

const baseline = buildU1(objCard('u1', { state: 'explicit_none', items: [] }));
const baselineCanon = M.canonicalJSON(baseline.share);

function blobOf(g) { return JSON.stringify(g.view) + '\n' + g.shareText + '\n' + JSON.stringify(g.share) + '\n' + JSON.stringify(g.internal.shareExcluded || {}); }

function assertShareClean(g, tag, rawItems) {
  ck(tag + '-share-keys', Object.keys(g.share).sort().join(',') === EXPECTED_SHARE_KEYS.join(','), tag + ': ShareDTO 9키 화이트리스트 유지');
  ck(tag + '-share-notices', M.canonicalJSON(g.share.notices) === M.canonicalJSON(FIXED_NOTICES), tag + ': notices 고정 3종');
  ck(tag + '-share-menus', Array.isArray(g.share.menuNames) && g.share.menuNames.length === 0, tag + ': menuNames []');
  ck(tag + '-share-same', M.canonicalJSON(g.share) === baselineCanon, tag + ': ShareDTO 가 정상 explicit_none 기준과 바이트 동일');
  ck(tag + '-sharetext-same', g.shareText === baseline.shareText, tag + ': shareText 가 기준과 바이트 동일');
  ck(tag + '-preview-sig', g.view.preview.signature === baseline.view.preview.signature, tag + ': 미리보기 signature 동일');
  ck(tag + '-preview-text', g.view.preview.previewText === baseline.shareText, tag + ': 미리보기 previewText 동일');
  const blob = blobOf(g);
  (rawItems || []).forEach(function (raw) {
    if (typeof raw !== 'string' || !raw.trim()) return;
    ck(tag + '-raw-share-' + raw, JSON.stringify(g.share).indexOf(raw) < 0 && g.shareText.indexOf(raw) < 0 && blob.indexOf(raw) < 0, tag + ': 외부 요약·화면에 원문 "' + raw + '" 0건');
  });
  ck(tag + '-forbidden', M.checkForbidden(JSON.stringify(g.view) + '\n' + g.shareText).ok, tag + ': 금지 표현(긍정 단정) 0');
  ck(tag + '-guarantee', M.checkGuaranteePhrases(JSON.stringify(g.view) + '\n' + g.shareText).ok, tag + ': 보장 표현 0');
}

/* 모순 → B1 보류 공통 계약 검증 */
function assertContradictionHold(g, tag, rawItems) {
  const v = g.view, i = g.internal;
  eqv(tag + '-gate-layer', v.gate.layer, 'B', tag + ': Layer B');
  eqv(tag + '-gate-id', v.gate.id, 'B1', tag + ': 게이트 B1');
  eqv(tag + '-gate-reason', v.gate.reason, M.B1_REASON_CONTRADICTION, tag + ': reason held_allergy_contradiction');
  eqv(tag + '-unconfirmed', v.flags.allergyUnconfirmed, true, tag + ': allergyUnconfirmed=true');
  ck(tag + '-no-food', i.candidates.length === 0 && i.checkNeededCandidates.length === 0, tag + ': 음식 후보 0 (good_match 0 + 확인 필요 후보 0)');
  const gm = v.sections.find(function (s) { return s.id === 'good-match'; });
  ck(tag + '-gm-empty', gm && gm.cards.length === 0 && gm.empty === M.B1_CONTRADICTION_MESSAGE, tag + ': Taste Match 카드 0 + 보류 문구');
  ck(tag + '-no-chk-cand', !v.sections.some(function (s) { return s.id === 'check-needed-candidates'; }), tag + ': 확인 필요 후보 섹션 없음');
  eqv(tag + '-drink-tier', i.drinkGuide.recommendationTier, 'held', tag + ': Drink Guide tier held');
  ck(tag + '-drink-zero', ['recommendedAlcohol', 'recommendedNoAlcohol', 'checkNeededAlcohol', 'checkNeededNoAlcohol'].every(function (k) { return i.drinkGuide[k].length === 0; }), tag + ': 음료 추천·확인 필요 후보 4목록 모두 0');
  const dsec = v.sections.find(function (s) { return s.id === 'drink-guide'; });
  ck(tag + '-drink-msg', dsec && dsec.items.length === 1 && dsec.items[0].label === M.B1_CONTRADICTION_DRINK_MESSAGE, tag + ': Drink Guide 보류 안내 문구');
  ck(tag + '-drink-no-rec-label', dsec && !dsec.items.some(function (x) { return /^(추천 주류|추천 논알코올|확인 필요 후보\()/.test(x.label); }), tag + ': 추천 주류·논알코올 라벨 0');
  // 확인 필요 안내
  const badges = v.banner.badges.map(function (b) { return b.id; });
  ck(tag + '-badge-d2', v.banner.badges.some(function (b) { return b.id === 'D2-contradiction' && b.label.indexOf('알레르기 정보 확인 필요') === 0; }), tag + ': 배지 D2-contradiction (알레르기 정보 확인 필요)');
  ck(tag + '-badge-b1', v.banner.badges.some(function (b) { return b.id === 'B1' && b.label.indexOf('추천 보류') >= 0 && b.label.indexOf('알레르기 정보 불일치') >= 0; }), tag + ': 배지 B1 (알레르기 정보 불일치 → 추천 보류)');
  const chkSec = v.sections.find(function (s) { return s.id === 'check-needed'; });
  ck(tag + '-chk-sec', !!chkSec && chkSec.items.some(function (it) { return it.label === M.NOTICE_ALLERGY_CONTRADICTION; }), tag + ': 확인 필요 사항에 모순 안내 문구');
  ck(tag + '-chk-sec-2', !!chkSec && chkSec.items.some(function (it) { return it.label.indexOf('알레르기 정보 확인 필요') === 0; }), tag + ': 확인 필요 사항에 확인 필요 N명 문구');
  eqv(tag + '-messages-b1', v.messages.b1, M.B1_CONTRADICTION_MESSAGE, tag + ': messages.b1 모순 보류 문구');
  // 자동 분류·임의 그룹 추정 금지
  ck(tag + '-no-seeds', i.people.every(function (p) { return p.allergySeeds.length === 0 && p.fromMaySeeds.length === 0; }), tag + ': 모순 항목 알레르기 시드 자동 분류 0');
  ck(tag + '-no-unclassified', i.unclassifiedAllergyCount === 0 && i.people.every(function (p) { return p.unclassifiedAllergy.length === 0 && p.rawKeysAllergy.length === 0; }), tag + ': 모순 항목을 미분류(B1-held_unclassified)로 옮기지 않음');
  ck(tag + '-no-allergy-must', i.mustAvoid.every(function (x) { return x.sources.indexOf('allergy') < 0; }) && i.betterAvoid.every(function (x) { return x.sources.indexOf('allergy') < 0; }), tag + ': Must/Better Avoid 에 모순 항목 유래 0');
  ck(tag + '-contra-count', i.allergyContradictionParticipants === 1 && i.allergyContradictionItems >= 1, tag + ': 모순 참석자 1명 · 항목 수 ' + i.allergyContradictionItems);
  assertShareClean(g, tag, rawItems);
}

/* ================================================================ 13개 조합 */
test('LEX-I03-01 explicit_none + 빈 항목 → 기존 정상 처리', function () {
  const g = buildU1(objCard('u1', { state: 'explicit_none', items: [] }));
  eqv('I03-01-gate', g.view.gate.layer + '/' + g.view.gate.id, 'C/C', '게이트 C 유지');
  eqv('I03-01-unconf', g.view.flags.allergyUnconfirmed, false, 'allergyUnconfirmed=false');
  ck('I03-01-cand', g.internal.candidates.length > 0 && g.internal.checkNeededCandidates.length === 0, '음식 추천 후보 ' + g.internal.candidates.length + '개 유지');
  eqv('I03-01-tier', g.internal.drinkGuide.recommendationTier, 'recommended', 'Drink Guide recommended 유지');
  ck('I03-01-badges', g.view.banner.badges.length === 0, '배지 0');
  ck('I03-01-contra', g.internal.allergyContradictionParticipants === 0 && g.internal.allergyContradictionItems === 0, '모순 카운터 0');
  ck('I03-01-share', M.canonicalJSON(g.share) === baselineCanon && g.share.menuNames.length === 0, '외부 요약 기준 동일 · menuNames []');
  const gNoKey = buildU1(objCard('u1', { state: 'explicit_none' }));
  eqv('I03-01-nokey-gate', gNoKey.view.gate.id, 'C', 'items 키 없음도 정상 explicit_none');
  ck('I03-01-nokey-cand', gNoKey.internal.candidates.length > 0, 'items 키 없음도 추천 유지');
});

test('LEX-I03-02 none + 빈 항목 → 기존 계약 정상 처리', function () {
  const g = buildU1(flatCard('u1', 'none', []));
  eqv('I03-02-gate', g.view.gate.layer + '/' + g.view.gate.id, 'C/C', '게이트 C 유지');
  eqv('I03-02-unconf', g.view.flags.allergyUnconfirmed, false, 'allergyUnconfirmed=false');
  ck('I03-02-cand', g.internal.candidates.length > 0 && g.internal.checkNeededCandidates.length === 0, '음식 추천 후보 유지');
  eqv('I03-02-tier', g.internal.drinkGuide.recommendationTier, 'recommended', 'Drink Guide recommended 유지');
  ck('I03-02-same', M.canonicalJSON(g.share) === baselineCanon && g.shareText === baseline.shareText, 'explicit_none 기준과 외부 요약 동일');
  const gUndef = buildU1(flatCard('u1', 'none', undefined));
  eqv('I03-02-undef-gate', gUndef.view.gate.id, 'C', 'allergies 미제공도 정상 none');
  ck('I03-02-undef-cand', gUndef.internal.candidates.length > 0 && gUndef.internal.allergyContradictionParticipants === 0, 'allergies 미제공 · 모순 0 · 추천 유지');
});

test('LEX-I03-03 explicit_none + 등록 알레르기 → 추천 보류', function () {
  const g = buildU1(objCard('u1', { state: 'explicit_none', items: ['새우'] }));
  assertContradictionHold(g, 'I03-03', ['새우']);
  eqv('I03-03-items', g.internal.allergyContradictionItems, 1, '모순 항목 1건 집계');
  eqv('I03-03-norm', JSON.stringify(M.normalizeCard(objCard('u1', { state: 'explicit_none', items: ['새우'] })).allergies), '[]', '정규화 결과에 원문 항목 미보존');
  eqv('I03-03-norm-flag', M.normalizeCard(objCard('u1', { state: 'explicit_none', items: ['새우'] })).allergyContradiction, true, 'normalizeCard 모순 표시');
});

test('LEX-I03-04 explicit_none + 미등록 알레르기 → 추천 보류', function () {
  const g = buildU1(objCard('u1', { state: 'explicit_none', items: ['두유'] }));
  assertContradictionHold(g, 'I03-04', ['두유']);
});

test('LEX-I03-05 none + 등록 알레르기 → 추천 보류', function () {
  const g = buildU1(flatCard('u1', 'none', ['땅콩']));
  assertContradictionHold(g, 'I03-05', ['땅콩']);
});

test('LEX-I03-06 none + 미등록 알레르기 → 추천 보류', function () {
  const g = buildU1(flatCard('u1', 'none', ['아보카도']));
  assertContradictionHold(g, 'I03-06', ['아보카도']);
});

test('LEX-I03-07 등록·미등록 항목 혼합 → 추천 보류', function () {
  const g1 = buildU1(objCard('u1', { state: 'explicit_none', items: ['새우', '두유'] }));
  assertContradictionHold(g1, 'I03-07a', ['새우', '두유']);
  eqv('I03-07a-count', g1.internal.allergyContradictionItems, 2, '혼합 2건 모두 모순 항목으로 집계');
  const g2 = buildU1(flatCard('u1', 'none', ['땅콩', '아보카도', '', null, '  ']));
  assertContradictionHold(g2, 'I03-07b', ['땅콩', '아보카도']);
  eqv('I03-07b-count', g2.internal.allergyContradictionItems, 2, '공백·null 제외하고 유효 2건 집계');
});

test('LEX-I03-08 공백·null·형식 오류 항목 → 기존 안전 정책', function () {
  // 공백·null 뿐이면 유효 항목 없음 → 정상 explicit_none (기존 계약)
  const gBlank = buildU1(objCard('u1', { state: 'explicit_none', items: ['', '   ', null, undefined, '\u200B\u200B'] }));
  eqv('I03-08-blank-gate', gBlank.view.gate.id, 'C', '공백·null·폭0문자뿐이면 정상 explicit_none');
  eqv('I03-08-blank-unconf', gBlank.view.flags.allergyUnconfirmed, false, 'allergyUnconfirmed=false');
  ck('I03-08-blank-cand', gBlank.internal.candidates.length > 0 && gBlank.internal.allergyContradictionParticipants === 0, '추천 유지 · 모순 0');
  const gNullItems = buildU1(objCard('u1', { state: 'explicit_none', items: null }));
  eqv('I03-08-nullitems-gate', gNullItems.view.gate.id, 'C', 'items:null 도 항목 없음으로 정상 explicit_none');
  const gEmptyArrItem = buildU1(objCard('u1', { state: 'explicit_none', items: [[]] }));
  eqv('I03-08-emptyarr-gate', gEmptyArrItem.view.gate.id, 'C', '빈 배열 항목은 빈 항목으로 정상 explicit_none');

  // 형식 오류(비배열 items · 객체/숫자 항목)라도 비어 있지 않으면 항목 존재로 보수 처리 → B1 보류
  const gStr = buildU1(objCard('u1', { state: 'explicit_none', items: '두유' }));
  assertContradictionHold(gStr, 'I03-08-str', ['두유']);
  const gObjItem = buildU1(objCard('u1', { state: 'explicit_none', items: [{}] }));
  eqv('I03-08-objitem-gate', gObjItem.view.gate.id + '/' + gObjItem.view.gate.reason, 'B1/' + M.B1_REASON_CONTRADICTION, '객체 항목도 비어 있지 않으면 모순 보류');
  const gNumItem = buildU1(objCard('u1', { state: 'explicit_none', items: [0] }));
  eqv('I03-08-numitem-gate', gNumItem.view.gate.id + '/' + gNumItem.view.gate.reason, 'B1/' + M.B1_REASON_CONTRADICTION, '숫자 0 항목도 비어 있지 않으면 모순 보류');
  ck('I03-08-objitem-zero', gObjItem.internal.candidates.length === 0 && gObjItem.internal.drinkGuide.recommendationTier === 'held', '형식 오류 항목도 음식·음료 보류');

  // 공개 상태의 공백·null 항목은 기존대로 anomaly(확인 필요) — 예외 없이 처리
  const gDisBlank = buildU1(objCard('u1', { state: 'disclosed', items: ['', '   ', null] }));
  eqv('I03-08-disblank-gate', gDisBlank.view.gate.id, 'C', 'disclosed + 공백·null → B1 아님');
  eqv('I03-08-disblank-anomaly', gDisBlank.internal.anomalyCount, 1, 'disclosed + 공백·null → anomaly 1');
  eqv('I03-08-disblank-unconf', gDisBlank.view.flags.allergyUnconfirmed, true, 'allergyUnconfirmed=true');
  ck('I03-08-disblank-badge', gDisBlank.view.banner.badges.some(function (b) { return b.id === 'D2-anomaly'; }), 'D2-anomaly 배지');
  ck('I03-08-disblank-contra', gDisBlank.internal.allergyContradictionParticipants === 0, '모순 아님');
  // 공개 상태에서 null·공백 섞여도 유효 항목만 정상 분류(크래시 0)
  const gDisMix = buildU1(objCard('u1', { state: 'disclosed', items: ['새우', null, '   '] }));
  ck('I03-08-dismix-must', gDisMix.internal.mustAvoid.some(function (x) { return x.label === '새우' && x.sources.indexOf('allergy') >= 0; }), 'disclosed + null/공백 혼합 → 유효 항목 새우 정상 분류');
  eqv('I03-08-dismix-unconf', gDisMix.view.flags.allergyUnconfirmed, false, 'disclosed + null/공백 혼합 → allergyUnconfirmed=false');
});

test('LEX-I03-09 정상 공개 알레르기 → 기존 정상 분류 유지', function () {
  const g = buildU1(objCard('u1', { state: 'disclosed', items: ['새우'] }));
  eqv('I03-09-gate', g.view.gate.layer + '/' + g.view.gate.id, 'C/C', '게이트 C');
  eqv('I03-09-unconf', g.view.flags.allergyUnconfirmed, false, 'allergyUnconfirmed=false');
  ck('I03-09-must', g.internal.mustAvoid.some(function (x) { return x.label === '새우' && x.sources.indexOf('allergy') >= 0; }), 'Must Avoid 에 새우(알레르기 출처)');
  const p = g.internal.people[0];
  ck('I03-09-seeds', p.allergySeeds.some(function (s) { return s.group === 'crustacean' && s.subtype === 'shrimp'; }), '알레르기 시드 crustacean/shrimp 정상 분류');
  ck('I03-09-contra', p.allergyContradiction === false && p.allergyContradictionItemCount === 0 && g.internal.allergyContradictionParticipants === 0, '모순 표시 0');
  ck('I03-09-tier', g.internal.drinkGuide.recommendationTier === 'recommended', 'Drink Guide recommended (미확인 참석자 없음)');
  ck('I03-09-chk', g.internal.checkNeededCandidates.length > 0 && g.internal.candidates.length === 0, '기존 정책대로 확인 필요 후보(레시피 미검증) ' + g.internal.checkNeededCandidates.length + '개');
  const gSesame = buildU1(flatCard('u1', 'disclosed', ['참깨']));
  ck('I03-09-sesame', gSesame.internal.mustAvoid.some(function (x) { return x.label === '참깨'; }) && gSesame.view.gate.id === 'C', '참깨(구형 flat 공개) 정상 분류 유지');
});

test('LEX-I03-10 비공개·철회 → 기존 개인정보 보호 유지', function () {
  const variants = [
    ['obj-not_disclosed', objCard('u1', { state: 'not_disclosed' }), ['새우']],
    ['obj-not_disclosed+allergies', objCard('u1', { state: 'not_disclosed' }, { allergies: ['새우'] }), ['새우']],
    ['flat-private+allergies', flatCard('u1', 'private', ['새우']), ['새우']],
    ['allergy-null+state', { userId: 'u1', card: Object.assign({}, U1_CARD), allergy: null, allergyState: 'not_disclosed', allergies: ['새우'] }, ['새우']],
    ['unknown-state', objCard('u1', { state: 'some_future_state', items: ['새우'] }), ['새우']]
  ];
  variants.forEach(function (v) {
    const g = buildU1(v[1]);
    const id = 'I03-10-' + v[0];
    eqv(id + '-gate', g.view.gate.id, 'C', v[0] + ': 게이트 C (B1 아님)');
    eqv(id + '-unconf', g.view.flags.allergyUnconfirmed, true, v[0] + ': allergyUnconfirmed=true');
    ck(id + '-cand', g.internal.candidates.length === 0 && g.internal.checkNeededCandidates.length > 0, v[0] + ': Good Match 0 · 확인 필요 후보만');
    eqv(id + '-tier', g.internal.drinkGuide.recommendationTier, 'check_needed', v[0] + ': Drink Guide check_needed');
    ck(id + '-noseeds', g.internal.people[0].allergySeeds.length === 0 && g.internal.mustAvoid.every(function (x) { return x.sources.indexOf('allergy') < 0; }), v[0] + ': 알레르기 시드·Must Avoid 0 (철회 항목 재사용 0)');
    ck(id + '-badge', g.view.banner.badges.some(function (b) { return b.id === 'D2-private'; }), v[0] + ': D2-private 배지 유지');
    ck(id + '-contra', g.internal.allergyContradictionParticipants === 0, v[0] + ': 모순 아님(비공개는 모순 상태 아님)');
    assertShareClean(g, id, v[2]);
  });
});

test('LEX-I03-11 재동의 → 최신 유효 데이터로 정상 재평가', function () {
  const withdrawn = buildU1(objCard('u1', { state: 'not_disclosed' }));
  ck('I03-11-before', withdrawn.view.flags.allergyUnconfirmed === true && withdrawn.internal.mustAvoid.length === 0, '철회 상태: 미확인 · Must Avoid 0');
  const reconsent = buildU1(objCard('u1', { state: 'disclosed', items: ['새우'] }));
  eqv('I03-11-gate', reconsent.view.gate.id, 'C', '재동의(새우): 게이트 C');
  eqv('I03-11-unconf', reconsent.view.flags.allergyUnconfirmed, false, '재동의: allergyUnconfirmed=false');
  ck('I03-11-must', reconsent.internal.mustAvoid.some(function (x) { return x.label === '새우'; }), '재동의: 최신 데이터(새우) 정상 분류');
  ck('I03-11-share', M.canonicalJSON(reconsent.share) === M.canonicalJSON(withdrawn.share), '재동의 전후 외부 요약 동일(차분 0)');
  const reconsentUnreg = buildU1(objCard('u1', { state: 'disclosed', items: ['두유'] }));
  ck('I03-11-unreg', reconsentUnreg.view.gate.id === 'B1' && reconsentUnreg.view.gate.reason === 'held_unclassified_allergen' && reconsentUnreg.internal.candidates.length === 0, '재동의(미등록 두유): 기존 B1 held_unclassified_allergen 유지');
  const reconsentBlank = buildU1(objCard('u1', { state: 'disclosed', items: [] }));
  eqv('I03-11-blank', reconsentBlank.internal.anomalyCount, 1, '재동의(빈 항목): anomaly 1 (확인 필요)');
});

test('LEX-I03-12 모순 상태 해소 후 재조회 → 정상 복귀', function () {
  const card = objCard('u1', { state: 'explicit_none', items: ['새우'] });
  const g1 = buildU1(card);
  eqv('I03-12-before', g1.view.gate.id + '/' + g1.view.gate.reason, 'B1/' + M.B1_REASON_CONTRADICTION, '모순 상태: B1 보류');
  // 해소 ① none + 빈 항목으로 수정 → 정상 explicit_none 복귀
  card.allergy = { state: 'explicit_none', items: [] };
  const g2 = buildU1(card);
  eqv('I03-12-after-none', g2.view.gate.id, 'C', '해소(explicit_none + 빈 항목): 게이트 C 복귀');
  ck('I03-12-after-none-cand', g2.internal.candidates.length > 0 && g2.internal.drinkGuide.recommendationTier === 'recommended' && g2.internal.allergyContradictionParticipants === 0, '해소: 추천·음료 정상 복귀 · 모순 0');
  // 다시 모순으로 → 보류
  card.allergy = { state: 'explicit_none', items: ['땅콩'] };
  const g3 = buildU1(card);
  eqv('I03-12-again', g3.view.gate.reason, M.B1_REASON_CONTRADICTION, '다시 모순: B1 보류');
  // 해소 ② 공개로 수정 → 정상 분류 복귀
  card.allergy = { state: 'disclosed', items: ['땅콩'] };
  const g4 = buildU1(card);
  ck('I03-12-after-disclosed', g4.view.gate.id === 'C' && g4.internal.mustAvoid.some(function (x) { return x.label === '땅콩'; }) && g4.internal.allergyContradictionParticipants === 0, '해소(disclosed 땅콩): 정상 분류 복귀');
  // flat 형태도 해소 후 복귀
  const f = flatCard('u1', 'none', ['새우']);
  eqv('I03-12-flat-before', buildU1(f).view.gate.reason, M.B1_REASON_CONTRADICTION, 'flat none + 새우: B1 보류');
  f.allergies = [];
  const g5 = buildU1(f);
  ck('I03-12-flat-after', g5.view.gate.id === 'C' && g5.internal.candidates.length > 0 && g5.internal.allergyContradictionParticipants === 0, 'flat 해소(빈 항목): 정상 explicit_none 복귀');
});

test('LEX-I03-13 기존 미등록 3종·모호어 → B1 보류 유지', function () {
  [['두유', 1], ['아보카도', 1], ['임의미등록식재료', 1], ['깨', 1]].forEach(function (pair) {
    const x = pair[0];
    const g = buildU1(objCard('u1', { state: 'disclosed', items: [x] }));
    const id = 'I03-13-' + x;
    eqv(id + '-gate', g.view.gate.layer + '/' + g.view.gate.id + '/' + g.view.gate.reason, 'B/B1/held_unclassified_allergen', x + ': B1 held_unclassified_allergen 유지');
    ck(id + '-hold', g.internal.candidates.length === 0 && g.internal.checkNeededCandidates.length === 0 && g.internal.drinkGuide.recommendationTier === 'held', x + ': 음식·음료 맞춤 추천 0 유지');
    ck(id + '-unclassified', g.internal.unclassifiedAllergyCount === 1 && g.internal.unclassifiedAllergyParticipants === 1 && g.internal.allergyContradictionParticipants === 0, x + ': 미분류 1건 집계 · 모순 아님');
    ck(id + '-badges', g.view.banner.badges.some(function (b) { return b.id === 'D2-unclassified'; }) && g.view.banner.badges.some(function (b) { return b.id === 'B1' && b.label === '분류 불가 알레르기 1건 → 추천 보류'; }), x + ': D2-unclassified + B1 배지 문구 기존과 동일');
    const gm = g.view.sections.find(function (s) { return s.id === 'good-match'; });
    eqv(id + '-gm-empty', gm.empty, '분류할 수 없는 알레르기 항목이 있어 맞춤 메뉴 추천을 보류했어요.', x + ': 기존 B1 빈 문구 유지');
    ck(id + '-no-contra-msg', JSON.stringify(g.view).indexOf(M.NOTICE_ALLERGY_CONTRADICTION) < 0, x + ': 모순 안내 문구는 나오지 않음');
    ck(id + '-share-raw', JSON.stringify(g.share).indexOf(x) < 0 && g.shareText.indexOf(x) < 0 && JSON.stringify(g.view).indexOf(x) < 0, x + ': 외부 요약·화면 원문 0');
  });
  const gAmb = buildU1(objCard('u1', { state: 'disclosed', items: ['깨'] }));
  ck('I03-13-amb-guide', gAmb.internal.people[0].unclassifiedAllergy[0].code === 'ambiguous_term' && gAmb.internal.people[0].unclassifiedAllergy[0].guide.join(',') === '참깨,들깨', '모호어 깨: ambiguous_term · guide 참깨/들깨 유지');
});

/* ================================================================ ShareDTO · 5상태 차분 */
test('LEX-I03-EX ShareDTO/shareText 비노출 · 5상태(+모순 상태) 차분 0', function () {
  const mk = function (fields) {
    return { userId: 'u1', card: Object.assign({}, U1_CARD), allergy: fields.allergy, allergyState: fields.allergyState, allergies: fields.allergies };
  };
  const states = [
    ['explicit_none', mk({ allergy: { state: 'explicit_none', items: [] } })],
    ['not_disclosed', mk({ allergy: { state: 'not_disclosed' } })],
    ['withdrawn', mk({ allergy: null, allergyState: 'not_disclosed', allergies: ['새우'] })],
    ['disclosed', mk({ allergy: { state: 'disclosed', items: ['새우'] } })],
    ['reconsent', mk({ allergy: { state: 'disclosed', items: ['땅콩'] } })],
    ['contra-explicit_none', mk({ allergy: { state: 'explicit_none', items: ['새우'] } })],
    ['contra-none-flat', mk({ allergyState: 'none', allergies: ['두유'] })],
    ['contra-mixed', mk({ allergy: { state: 'explicit_none', items: ['땅콩', '아보카도'] } })],
    ['contra-blank-mix', mk({ allergy: { state: 'explicit_none', items: ['', null, '임의미등록식재료'] } })]
  ];
  const objs = states.map(function (s) { return { name: s[0], g: buildU1(s[1]) }; });
  const canonSet = new Set(objs.map(function (o) { return M.canonicalJSON(o.g.share); }));
  const textSet = new Set(objs.map(function (o) { return o.g.shareText; }));
  const sigSet = new Set(objs.map(function (o) { return o.g.view.preview.signature; }));
  const notSet = new Set(objs.map(function (o) { return JSON.stringify(o.g.share.notices); }));
  eqv('I03-EX-distinct-share', canonSet.size, 1, '9상태 ShareDTO canonicalJSON 1종 (차분 추론 0)');
  eqv('I03-EX-distinct-text', textSet.size, 1, '9상태 shareText 1종');
  eqv('I03-EX-distinct-sig', sigSet.size, 1, '9상태 미리보기 signature 1종');
  eqv('I03-EX-distinct-notices', notSet.size, 1, '9상태 notices 1종');
  ck('I03-EX-clean', objs.every(function (o, i) {
    const ext = JSON.stringify(o.g.share) + '\n' + o.g.shareText;
    const extOk = Object.keys(o.g.share).sort().join(',') === EXPECTED_SHARE_KEYS.join(',') && o.g.share.menuNames.length === 0 &&
      ['새우', '땅콩', '두유', '아보카도', '임의미등록식재료'].every(function (w) { return ext.indexOf(w) < 0; });
    // 공개 상태(disclosed·reconsent)만 내부 화면에 알레르기 원문이 보일 수 있다 — 나머지 상태 ViewModel 원문 0
    const viewOk = (i === 3 || i === 4) ? true : ['새우', '땅콩', '두유', '아보카도', '임의미등록식재료'].every(function (w) { return JSON.stringify(o.g.view).indexOf(w) < 0; });
    return extOk && viewOk;
  }), '9상태 모두 외부 요약 9키 화이트리스트 · menuNames [] · 외부 원문 0건 · 비공개/모순 상태 화면 원문 0건');
  ck('I03-EX-none-in-share', Object.keys(objs[0].g.share).every(function (k) { return ['header', 'notices', 'avoidLabels', 'likeLabels', 'menuNames', 'diningLabels', 'drinkLabels', 'noAlcohol', 'footer'].indexOf(k) >= 0; }), 'ShareDTO 에 모순·상태·건수 등 새 신호 0');
  ck('I03-EX-avoidLike', JSON.stringify(objs[0].g.share.avoidLabels) === JSON.stringify(['고수']) && JSON.stringify(objs[0].g.share.likeLabels) === JSON.stringify(['프렌치']) && JSON.stringify(objs[0].g.share.drinkLabels) === JSON.stringify(['사케', '와인']), 'avoide/like/drink 라벨은 취향 입력만 반영');
  // 내부 ViewModel 은 상태별로 의도대로 다름(모순 상태만 B1 보류)
  eqv('I03-EX-internal-contra', objs.filter(function (o) { return o.g.view.gate.reason === M.B1_REASON_CONTRADICTION; }).length, 4, '모순 상태 4종만 B1(모순) 보류');
  eqv('I03-EX-internal-C', objs.filter(function (o) { return o.g.view.gate.layer === 'C'; }).length, 5, '나머지 5상태는 게이트 C');
});

/* ================================================================ 기타 심층 방어 */
test('LEX-I03-EX2 원본 입력 불변 · 다인 모임 · classifyCard 직접 호출', function () {
  const card = objCard('u1', { state: 'explicit_none', items: ['새우'] });
  const before = JSON.stringify(card);
  buildU1(card);
  ck('I03-EX2-immutable', JSON.stringify(card) === before, '모순 카드 원본·동의 상태 객체 무변경');
  const flat = flatCard('u1', 'none', ['새우']);
  const flatBefore = JSON.stringify(flat);
  buildU1(flat);
  ck('I03-EX2-immutable-flat', JSON.stringify(flat) === flatBefore, 'flat 카드 원본 무변경');

  // 다인 모임: u1 정상 공개(참깨) + u2 모순 + u3 정상 explicit_none → 그래도 전체 음식·음료 보류
  const u3 = objCard('u3', { state: 'explicit_none', items: [] }, { likes: ['프렌치'], avoids: [], drinkPrefs: ['맥주'] });
  const g = M.buildMenuGuide([objCard('u1', { state: 'disclosed', items: ['참깨'] }), objCard('u2', { state: 'explicit_none', items: ['두유'] }), u3], lex, cat, {});
  ck('I03-EX2-multi', g.view.gate.id === 'B1' && g.view.gate.reason === M.B1_REASON_CONTRADICTION && g.internal.candidates.length === 0 && g.internal.checkNeededCandidates.length === 0 && g.internal.drinkGuide.recommendationTier === 'held', '다인: 모순 1명 → 전체 음식·음료 보류');
  ck('I03-EX2-multi-keep', g.internal.mustAvoid.some(function (x) { return x.label === '참깨' && x.sources.indexOf('allergy') >= 0; }), '다인: 다른 참석자의 정상 공개 알레르기(참깨)는 Must Avoid 유지');
  ck('I03-EX2-multi-count', g.internal.allergyContradictionParticipants === 1 && g.internal.allergyContradictionItems === 1, '다인: 모순 참석자 1명 · 항목 1건');

  // classifyCard 직접 호출도 모순 표시(정규화 우회 경로 0)
  const idx = M.buildIndex(lex), cidx = M.buildCatalogIndex(cat);
  const p = M.classifyCard(objCard('u1', { state: 'explicit_none', items: ['새우'] }), lex, idx, cidx);
  ck('I03-EX2-classify', p.allergyContradiction === true && p.allergyContradictionItemCount === 1 && p.allergySeeds.length === 0, 'classifyCard 직접 호출도 모순 표시 · 시드 0');
  const p2 = M.classifyCard(objCard('u1', { state: 'explicit_none', items: [] }), lex, idx, cidx);
  ck('I03-EX2-classify-normal', p2.allergyContradiction === false && p2.anomaly === false, '정상 explicit_none 은 모순·anomaly 아님');
});

test('LEX-I03 summary', function () {
  console.log('LEX_I03_SUMMARY checks=' + (passed + failed) + ' pass=' + passed + ' fail=' + failed);
  ck('I03-SUMMARY', failed === 0 && passed > 0, 'LEX-I03 전체 체크 ' + passed + ' PASS / ' + failed + ' FAIL');
});
