# TasteCard v3 — Menu Guide v2.1 구현 문서 (2026-12-24)

- 브랜치: `feat/menu-guide-v2.1` (기준 `feat/v3.0` `e96d942`) → QA round 1 보완: `fix/menu-guide-qa-round1` (`53b237b` 분기, §6) → QA round 3 보완: `fix/menu-guide-qa-round3` (`e003439f`, §8) → QA round 3 추가 안전성 보완 R3-I01~03: `fix/menu-guide-qa-round3-r3i` (`e003439f` 분기, §9) → R3-I01~03 후속 보완: 같은 `fix/menu-guide-qa-round3-r3i` (`4814ca0` 뒤, §10)
- 기준 설계: `tastecard-menu-guide-design-v2-2026-12-24.md` + `tastecard-menu-guide-v2.1-errata-2026-12-24.md` (v2.1 우선) + 추가 수용 기준 R01~R08 (PO 승인 `[#43059]`)
- 비용 ₩0 · 외부 AI 0 · 외부 서비스 0 · 신규 DB/RPC 0 · 참석자 개인정보 외부 전송 0
- 단일 출처: 기존 RLS 필터 `cards_view` 결과(`adapter.demoRoom.cards(slug)`)만 사용. 새 조회 경로 없음.
- 화면 위치: 모임방 → `모임 취향` 탭 내부 세그먼트 `취향 통계` | `Menu Guide` (최상위 탭 2개 유지 · 기본값 `취향 통계` → 기존 통계 회귀 0)

## 1. 파일

| 파일 | 역할 |
|---|---|
| `v3/ui/menu-guide-lexicon.json` | 분류 사전 `schemaVersion:3` — 알레르기 그룹·subtype·subgroup, 확장 그룹, 식이 제한·식이 선호, 모호어, 카테고리, 동의어 term(가공·파생·복합·미상 포함) |
| `v3/ui/menu-catalog.ko.json` | 정적 카탈로그(가상 데이터) — styles 6 · cookingRisk 6 · menus 28 · drinks 11 (모두 `contains`·`mayContain`·`possibleIngredients`·`confirmedAbsent`·`dataCompleteness` 보유) |
| `v3/ui/menu-guide-model.js` | 순수 함수: 정규화·분류·판정(`judge`)·식이 판정·4층 레이어 게이트(`evaluate`)·후보 정렬(`compareCandidates`)·Drink Guide·ViewModel/ShareDTO 변환·canonicalJSON·금지 표현 검사·LEX-01~20 검증 |
| `v3/ui/menu-guide-view.js` | 화면: sticky 경고 배너 · 상단 요약 · 아코디언(③~⑩) · 미리보기 모달 · 복사/공유 직전 재조회·signature 재검증·무효화 |
| `v3/ui/room-view.js` | `모임 취향` 내부 세그먼트 전환(`tasteView: 'stats' | 'menu-guide'`, 메모리 상태만) + 무효화 시 `MenuGuideView.destroy()` |
| `v3/styles/v3-network.css` | Menu Guide 스타일 추가 — 테마 CSS 변수만 사용(하드코딩 색 0), 기존 `.panel.warn` 재사용, safe-area, 44px 터치 타겟, 태블릿 2열 |
| `v3/index.html` | `menu-guide-model.js` · `menu-guide-view.js` 스크립트 추가 |
| `tests/v3/menu_guide_v21_cases.js` | 순수 케이스 (LEX-01~20, MG-01~04, MG-05-05~08, R01~R08) |
| `tests/v3/menu_guide_v21_browser.py` | Chromium 실행기 (단위 + UI/DOM + 미리보기 흐름 + 스크린샷 + 문서 확인) |

## 2. R01 — 한국·EU 법정 알레르기 목록 최신 공식 원문 대조 (기준일 2026-12-24)

### 2-1. 한국 (시행 중 19종 + 2028-01-01 예정 4종)

- 출처: 「식품 등의 표시·광고에 관한 법률 시행규칙」 [별표 2] Ⅰ. 공통사항 1.가. (2026-12-24 시행본) · 「식품등의 표시기준」(식약처 고시 제2025-27호, 2025.4.21. 일부개정, 시행 2026.1.1.) 별표 2
- **시행 중(2026-12-24 기준) 19종**: 알류(가금류만 해당한다) · 우유 · 메밀 · 땅콩 · 대두 · 밀 · 고등어 · 게 · 새우 · 돼지고기 · 복숭아 · 토마토 · 아황산류(이산화황 1kg당 10mg 이상) · 호두 · 닭고기 · 쇠고기 · 오징어 · 조개류(굴, 전복, 홍합을 포함한다) · 잣 → `statutoryKR.items` 19종 (LEX-04)
- **2028-01-01 시행 예정 4종 추가**: 총리령 제2173호(2026.11.26. 일부개정) 별표 2 Ⅰ. 공통사항 제1호가목 개정 — 부칙 제1조제1호 시행일 2028.1.1. / 식품등의 표시기준 고시 제2026-37호(2026.5.12., 시행 2028.1.1.)
  - 참깨(씨앗만 해당한다) · 들깨(씨앗만 해당한다) · 아몬드 · 캐슈너트 → `statutoryKR.pending.items` 4종, 해당 그룹/subtype 에 `statutoryKRFrom: "2028-01-01"` (현재 `statutoryKR:false`)
  - 들깨는 `nonStatutoryAllergenGroups.perilla_seed`(참깨와 다른 종). 아몬드·캐슈는 `treenut` subtype.
- 「식품등의 표시기준」 최신 고시: 제2026-37호(2026.5.12. 발령, 시행 2028.1.1.) · 현행 고시 제2025-27호(시행 2026.1.1.) — 두 고시의 알레르기 항목은 위 시행규칙 개정과 동일한 시점에 23종으로 확대된다.

### 2-2. EU (Regulation (EU) No 1169/2011 Annex II, 통합본 02011R1169 — EN — 01.04.2025 — 004.001, Commission Delegated Regulation (EU) 2024/2512 반영)

- Annex II 14항목: 글루텐 함유 곡물 · 갑각류 · 알류 · 어류 · 땅콩 · 대두 · 우유(유당 포함) · **견과류 8종 한정** · 셀러리 · 겨자 · 참깨 · 아황산류 · 루핀 · 연체류
- **잣(pine nut) EU 표기 정정 (R01)**: EU 제8항 'Nuts' 는 아몬드·헤이즐넛·호두·캐슈·**피칸**·브라질넛·피스타치오·마카다미아 8종만 열거(exhaustive, Commission Notice 2017/C 428 확인) — **잣은 EU 법정 표시 대상이 아니다**. → `treenut.subtypes.pine_nut.statutoryEU: false`(한국은 `statutoryKR: true`), 누락돼 있던 EU 항목 `pecan` subtype 추가(subtypes 26개). `statutoryEU.pineNutIncluded: false`.
- EU 는 갑각류(`Crustaceans`)와 연체류(`Molluscs`)를 별개 항목으로 둔다 → 영문 `shellfish` 를 모호어로 분리(R02).

## 3. R02 ~ R08 반영 요약

### R02 — `shellfish` 모호어 분리
- `ambiguousTerms.amb_shellfish` = synonyms `[shellfish]`, candidates `[crustacean, mollusk]`, avoidGroups `[crustacean, mollusk]`. 어떤 term 동의어에도 `shellfish` 없음(LEX-13).
- 알레르기 칸 `shellfish` → `확인 필요`(`ambiguous_term`) · G1 보류 · 시드 0 · 선택 안내(갑각류 / 연체류).
- 회피 칸 `shellfish` → 갑각류·연체류 soft 확장(어류 아님).

### R03 — 면 종류별 원재료 구분 (불명확 시 밀 확정 금지)
| term | kind | containsAllergens | confirmedAbsent | dataCompleteness |
|---|---|---|---|---|
| `noodle_wheat` (라면·우동·소면·파스타…) | processed_food | wheat | — | partial (mayContain egg) |
| `noodle_rice` (쌀국수) | processed_food | `[]` | `[wheat]` | verified |
| `noodle_starch` (당면·분모자) | processed_food | `[]` | `[wheat]` | verified |
| `noodle_buckwheat` (소바·메밀국수) | processed_food | buckwheat + wheat | — | verified |
| `noodle_unknown` (면·noodle) | unknown_composite | 단정 없음 | — | insufficient |

- 알레르기 `면` → `확인 필요`(G1), 밀 확정 0. 회피 `면` → `exact_only`(미상 면 요리만).
- 밀 알레르기 × 메뉴 판정: 밀면 `contains` · 쌀면(verified+confirmedAbsent wheat) `not_found_in_catalog` · 미상 면 `insufficient_ingredient_data`.
- 설계 정오표 `MG-01-14`(면→밀 contains)는 R03 로 기대를 개정함.

### R04 — 가공·파생·복합 식품 `containsAllergens: []` 허용 + 미확인/확인된 없음 구분
- LEX-14(R04 개정): processed_food·derived_food·composite 는 `containsAllergens`(배열) · `confirmedAbsent`(배열) · `dataCompleteness` 필수. `containsAllergens: []` 허용하되 `confirmedAbsent: []` + `verified` 조합은 실패(미확인을 확인된 없음으로 위장 금지). `unknown_composite` 는 단정 0.
- 판정: 메뉴에 포함된 식품 term 이 `[] + confirmedAbsent(해당 그룹)` 이면 그 그룹은 `not_found_in_catalog`; `[] + confirmedAbsent 없음 + partial` 이면 `possible(partial_ingredient_data)` — 확인된 없음과 미확인을 구분한다.

### R05 — 동의어 부분 문자열 금지 규칙 수정 (복합 명칭 허용 · 오매칭 방지)
- 분류는 NFC·전각→반각·소문자·공백 정리 후 **정확 일치(전체 문자열)** 만 — 부분 문자열 매칭 없음(`게`/`게임`·`게이트`, `면`/`라면`·`면역`, `새우`/`새우튀김` 0).
- `매운 음식`·`땅콩버터`·`새우깡`·`쌀국수`·`부침가루`·`글루텐 프리`·`tree nuts` 같은 복합 명칭은 각자 독립 term 으로 등록해 허용(LEX-09 는 정규화 후 **동의어 동일성**만 검사 — 부분 문자열 금지 규칙 아님).
- `pine tree nuts` 처럼 더 긴 문자열 안에 동의어가 들어 있어도 미일치(경계/토큰 테스트 R05-04). 조사 제거는 3글자 이상만(2글자 이하 단어 제거 금지).

### R06 — 판정 상태 우선순위 통일
`contains` → `possible`(사유 우선순위: mayContain/cookingRisk > `subtype_unknown_group` > `cross_reactivity_sibling_subtype` > `partial_ingredient_data`) → `insufficient_ingredient_data` → `not_found_in_catalog`.
- 동시 해당 테스트: contains+mayContain+insufficient → 각각 contains / possible / insufficient. possible 사유가 여러 개면 `reasons[]` 에 모두 기록(정렬)하고 상태는 가장 강한 것.

### R07 — 비건·채식 분류 보완
- `dietaryPreferences.vegan`: excludesGroups `pork·beef·chicken·fish·crustacean·mollusk·egg·milk` + excludesTerms `honey·gelatin·lard·tallow` (파생 재료 butter·cheese·cream·yogurt 등은 `containsAllergens` 확장으로 차단).
- `vegetarian`: 고기·생선·해산물 + `gelatin·lard·tallow` 차단, 유제품·계란·꿀은 허용.
- 불명확 재료: unknown_composite(육수·미상 면) / dataCompleteness insufficient → `insufficient_ingredient_data`; partial + confirmedAbsent 없음 → `possible` → 모두 `Good Match` 불가 · `Better Avoid`(soft).

### R08 — 외부 공유 추천 결과를 통한 민감정보 간접 추론 위험 검토

**위험 유형**

| # | 위험(추론 경로) | 시나리오 | 완화(구현됨) | 남는 위험 |
|---|---|---|---|---|
| R08-A | **추천 메뉴 목록의 부재로 알레르기 추정** | 2~3명 소규모 모임에서 추천 메뉴 후보가 특정 메뉴(예: 봉골레·새우튀김)를 비워, 받은 사람이 "누군가 조개류·갑각류 알레르기가 있구나"를 추정 | 외부 요약에 알레르기 항목·인원수·이유·`Must Avoid`·`Better Avoid` **미포함**(화이트리스트) · **QA round 2: 추천 메뉴(`menuNames`)를 모든 외부 요약에서 항상 생략**(상태 무관 고정 안내) — 메뉴 유무 차이가 사라져 추론 채널 제거 | 없음(제거됨 · 안전·개인정보 충돌 시 외부 추천 메뉴 생략 우선 — 내부 화면 추천은 유지) |
| R08-B | **회피 라벨을 통한 우회** | 알레르기로 제외된 재료가 다른 사람의 `avoids` 라벨과 합산돼 "피해 주실 재료"로 나감 | **QA round 2 개정**: "피해 주실 재료"는 **`avoids` 입력만으로 계산**하고 알레르기·possible·식이 출처를 아예 섞지 않는다 → 알레르기 공개·변경·철회가 라벨 집합을 바꾸지 않음 · 테스트 MG-04-06 · Q2-13 | 없음(차단됨) |
| R08-C | **인원수·공개 카드 수로 참석자 구조 추론** | "공개 명함 5장", "미확인 1명", "고수 3명" → 비공개·차단 참석자 수 추정 | 기본값 **숫자 0**: 공개 카드 수·인원수·미확인 인원수·항목별 인원수 모두 미포함 · 인원수 켜는 토글 UI 없음 | 없음(차단됨) |
| R08-D | **1인 모임(D1)에서 개인 취향 특정** | 공개 명함 1장이면 요약 전체가 한 사람의 선호·비선호 | 미리보기 모달에 내부 경고 `공개 명함이 1장이라 이 요약은 한 사람의 취향만 반영합니다.`(외부 요약에는 미포함, R08-02) · 알레르기 정보는 원래 미포함 | 1인 모임의 **선호·회피 라벨**은 여전히 그 사람의 취향을 나타냄 — 호스트가 보낼지 선택 · 단일 카드 경고는 내부 미리보기(공개 카드 수 안내, 알레르기 무관)에만 남음(Q2-07·Q2-B3) |
| R08-E | **차단·동의 철회·신규 공개 전후 비교(differential)** | 알레르기 미입력→공개·비공개→공개·A→B·철회·재동의·미분류→분류·복수 참석자 변화를 전후 비교해 민감정보 존재·변경 추정 | **QA round 2 보강**: 외부 요약(`ShareDTO`·`shareText`·미리보기 렌더 DOM·클립보드 출력)을 알레르기 상태에 의존하지 않게 재구성 — ① 추천 메뉴(`menuNames`)는 **모든 외부 요약에서 항상 생략** ② 안내 문구는 상태 무관 **고정 3종**(예약 인원 · 알레르기 미포함 · 추천 메뉴 생략) ③ `avoidLabels`=avoids 입력만 ④ `likeLabels`·`drinkLabels`·`diningLabels`·`noAlcohol`은 B1 게이트·알레르기 상태와 무관하게 항상 동일 ⑤ 공유 직전 재조회·서명 일치 시에만 복사/공유(내용이 바뀌면 기존대로 무효화). 테스트 Q2-01~Q2-14 · Q2-B0~Q2-B7 | 없음(외부 요약에 남는 채널 0 — 테스트 10종 전부 동일) · 내부 화면·미리보기 **배경**은 알레르기를 정상 반영(의도된 차이) · single-card 내부 경고는 공개 카드 수에만 의존 |
| R08-F | **시점 차이(복사 시점 이후 변경)** | 요약을 받은 뒤 참석자가 카드를 바꿔도 외부 사본은 그대로 | 복사 직전 `cards_view` 재조회 → 재생성 → canonicalJSON signature 일치 시에만 복사 · 꼬리 고정 문구 "복사 시점 기준" | 이미 나간 사본은 철회 불가(RR-4) |

**결론(QA round 2 갱신)**: 외부 요약은 ① 알레르기 항목·인원수·미확인 인원수 0 ② 모든 숫자 0 ③ 추천 메뉴 항상 0(생략) ④ 고정 안내 3종 ⑤ `avoidLabels`=avoids 입력만 ⑥ `likeLabels`·`drinkLabels`·`diningLabels`·`noAlcohol`=상태 무관 의 화이트리스트로 제한된다. **알레르기 상태(미입력·비공개·공개·A→B·철회·재동의·미분류·복수 참석자)가 바뀌어도 외부 요약의 canonicalJSON·텍스트·렌더 DOM·클립보드 출력이 완전 동일**하다(Q2-01~Q2-14 · Q2-B0~Q2-B7). 안전성과 개인정보 보호가 충돌하는 지점은 **외부 추천 메뉴 생략 우선** 원칙으로 해결했고, 내부 안전 판정(Must Avoid · 확인 필요 후보 · Good Match)은 일절 완화하지 않았다. 남는 추론 채널은 외부 요약에 없다.

## 4. 잔여 위험 (v2.1 §4-3-6 · Stage 5.4.3 병행)

- RR-1 원격 권한 변경 감지 지연 — Menu Guide 는 Realtime 미구독, `visibilitychange`·`pageshow`·재조회 시 `refresh()`. 최대 다음 재조회 시점까지 이전 화면 가능.
- RR-2 로그아웃 후 기존 access JWT 창 — Stage 5.4.3 세션 생존 검증(서버) 결과를 소비. Menu Guide 는 새 RPC 없음.
- RR-3 복사 직전 TOCTOU — 재조회 응답 후 클립보드 쓰기 전 `sessionStillValid()`·`gen` 확인.
- RR-4 이미 나간 사본 — 철회 불가(미리보기 필수 · 고정 문구).
- RR-5 계정 삭제 후 v2.4 모임 카드 잔존 — `cards_view` 결과를 따름(5.4.3 보완과 함께 확인).
- RR-6 RT 탈취·family 폐기 — 해당 없음(RT 구독 0).
- 표현 금지: "완전한 즉시 철회를 보장합니다" 등 보장 문구 0 (`checkGuaranteePhrases` 테스트).

## 5. 화면 규칙 (v2.1 §5-3)

- DOM·시각·아코디언·heading 순서: ① sticky 경고 배너(role=note) → ② 한 줄 요약(Must Avoid 먼저) → ③ Must Avoid(기본 펼침 · Good Match보다 위) → ④ 확인 필요 사항(D2) → ⑤ Better Avoid → ⑥ Good Match → ⑦ 취향 충돌(토글 `aria-pressed`) → ⑧ Drink Guide → ⑨ Dining Note → ⑩ 식당 예약 참고사항 → 하단 고정 [요약 미리보기].
- Must Avoid 헤더: 항목 수(또는 `분류된 알레르기·엄격 제한 없음`) · 기본 펼침 `aria-expanded="true"`.
- 금지 표현 검사(v2.1 §5-4): 문장 분리([. \n ·]) 후 긍정 단정 패턴 검사, 부정형 문장(`보장하지 않습니다` 등) 허용, 승인 상수 5종 오탐 0.
- 음식과 모든 음료(주류·논알코올)에 같은 `judge()`·같은 상태 enum·같은 우선순위. B1(미분류 알레르기)이면 음식·음료 맞춤 추천 0.
- 유당은 허용량 비판단(문구 `유당 함유 가능 — 허용량은 본인이 확인` 하나). 아황산류 농도 판단 없음.

## 6. QA round 1 반영 (2026-12-25 · 브랜치 `fix/menu-guide-qa-round1` · 기준 `53b237b`)

짚희 독립 QA 1차 보완 요청(알레르기 안전성·미공개/동의 철회·개인정보 보호·추천 품질/UX·Stage 5.5 대조) 반영. 모든 데이터는 가상 데이터(`MemoryAdapter`)만 사용한다.

### 6-1. QA-01 · QA-08 — 알레르기 판정 범위 분리(완성 요리 ↔ 구성요소) · 음식/음료 동일 원칙
- 원재료(term)의 `confirmedAbsent` 를 완성 요리 전체에 적용하지 않는다. 일반 식당 메뉴·음료에는 실제 레시피 확인 전 완성 요리 단위 `confirmedAbsent` 를 두지 않는다 — 카탈로그 메뉴 28종·음료 11종의 완성 요리 `confirmedAbsent` 를 비우고 `dataCompleteness: 'partial'`(chef special·cocktail 은 `insufficient`), `recipeVerified: false` 로 표시. **LEX-21** 이 이 규칙(완성 요리 `confirmedAbsent` 0 · `recipeVerified` 전 `verified` 금지 · components 구조)을 검증한다.
- `judge()` 는 `components` 가 있는 항목을 **구성요소별로 판정**(`judgeScope`)하고, 하나라도 불확실(possible·insufficient)하면 확인 필요로 올린다. 결과에는 `scopes: [{scope, scopeLabel, status}]` 가 붙는다. `components` 가 없는 원재료·테스트 평면 item·일반 음료는 단일 범위로 판정한다.
- **쌀국수 대표 케이스** — `menu-rice-noodle.components`: `noodle`(면 · 쌀면 `noodle_rice`: 밀 확인된 없음) / `broth`(육수 · `broth_unknown` + 쇠고기: 정보 부족) / `sauce`(소스 · `soy_sauce`: 밀 함유 가능성) / `garnish`(고명 · 양파·고수: 대표 재료만 등재) / `cooking`(조리 환경 · steam 조리 위험 + 부분 정보). 밀 알레르기 시 → `possible`(확인 필요). 면 scope 는 `not_found_in_catalog`(확인된 없음), 육수는 `insufficient_ingredient_data`, 소스·고명·조리 환경은 확인 필요로 **구성요소별 내역이 화면(카드 범위 안내·구성 줄)에 그대로 표시된다**.
- 음료도 같은 원칙: 탄산수·차는 `base`(제품 원료 정보 — verified + confirmedAbsent) 와 `serving`(잔·고명·제공 방식 — partial) 구성요소로 나눠, 밀 알레르기 시 "제품 원료는 확인된 없음이나 제공 방식이 불확실 → 확인 필요" 로 판정한다. 맥주·칵테일 등은 음식과 같은 `judge`·같은 상태 enum·같은 우선순위를 쓴다.
- 미분류 알레르기(B1) 추천 보류는 그대로 유지.

### 6-2. QA-07 — 유당 · 식이 제한 · 식이 선호 자동 다운그레이드 금지
- **알레르기 칸**에 `유당·글루텐·비건·채식` 이 입력되면 더 이상 `dietary(lactose·gluten)` / `dietaryPrefs` 로 자동 전환하지 않는다. `unclassified.code = 'dietary_term_in_allergy_field'` 로 두고 **B1 보류 + 확인 필요 사항 안내**(`알레르기 칸에 식이 관련 항목(유당)이 입력되었어요 — 알레르기인지 식이 제한·선호인지 확인해 주세요. 확인 전에는 맞춤 추천을 보류합니다.`).
- 식이 제한·선호는 사용자가 **식이 의미로 직접 입력**한 경우(예: `likes: '유당 빼고' · '글루텐 프리' · '비건'`)에만 종전대로 적용한다.

### 6-3. QA-02 — 미공개·미확인·동의 철회
- 미공개(private)·이상(anomaly)·확인 필요 후보 상태를 알레르기 없음으로 간주하지 않는다. 후보는 두 단계로 나뉜다.
  - **Good Match**: 모든 알레르기 씨드가 모든 구성요소에서 확인된 없음이고, 미확인 참석자·확인 필요 사유가 없을 때만.
  - **확인 필요 후보 (식당에 재료 확인 후 주문)**: 가능성·부분 정보·미확인 참석자 때문에 안전이 확인되지 않은 후보. Good Match 와 다른 섹션·다른 tier(`check_needed`)·`확인 필요` 배지로 표시하고, 카드마다 범위별 확인 사항(`새우 — 소스: 함유 가능성 · 확인 필요`)과 구성 내역을 보여 준다.
- 동의 철회(또는 미공개 전환)는 다음 조회·`refresh()` 즉시 계산에서 빠지고(Must Avoid·후보·요약에서 0), 화면도 다시 그린다.
- **외부 요약 제한(안전 기본값)**: 외부 공유 요약의 `추천 메뉴` 에는 **확인된 Good Match 만** 넣고, 확인 필요 후보가 있거나 미확인 참석자가 있으면 추천 메뉴를 빼고 안내 상수 `※ 알레르기·재료 확인이 필요한 메뉴는 이 요약에서 뺐습니다. 식당에 직접 확인해 주세요.` 를 붙인다.

### 6-4. QA-04 · QA-06 — 차분 추론(differential inference) · 소규모 모임 간접 식별
- 알레르기 **변경** A→B, **철회**(disclosed→private) 전후 외부 요약 `ShareDTO` 는 canonicalJSON 기준 **완전 동일**하다(추천 메뉴 0·같은 안내 상수·숫자 0).
- 1인·2인·3인 모임에서 인원수만 다른 경우 외부 요약이 동일하고(`canonicalJSON`), 숫자(명·장·건) 0, 단일 카드 경고(`NOTICE_SINGLE_CARD`)는 미리보기 내부에만 있다.
- 남는 위험(문서화): 알레르기가 **새로 공개**(none→disclosed)되면 추천 메뉴가 요약에서 빠지므로 "추천 메뉴 유무" 차이는 관찰 가능하다. 이는 "미확인 상태의 맞춤 메뉴 노출 제한" 안전 기본값의 대가이며 알레르기 **내용**은 드러나지 않는다(R08-A/E 갱신).
- 화이트리스트(9키)·숫자 0·알레르기 원문 0·Dining Note 원문 제외(승인 라벨만)·공유 직전 재조회·미리보기 signature 불일치 시 무효화·재확인 절차 유지.

### 6-5. QA-04 — 추천 품질·UX
- **스타일(Cuisine/Style)과 개별 메뉴(Dish) 분리**: 후보 이유를 `프렌치 스타일 · 2명` / `프렌치 코스 메뉴 좋아함 · 1명` 처럼 구분해 표기한다(`likeReasonText`).
- **식사 구성·다양성**: 카탈로그 메뉴에 `courseRole`(main·appetizer·other·dessert)을 부여하고, 후보 선택은 메인 → 전채 → 기타 → 디저트 순으로 고르며 **메인이 있으면 디저트는 최대 1개**(메인이 없으면 2개). 카드에 역할 칩(`메인`·`전채`·`사이드·기타`·`디저트`)을 표시한다. 프렌치 선호가 디저트 위주로 흐르던 문제를 막는다.
- **추천 수를 채우기 위해 안전 기준을 완화하지 않는다**: 후보는 안전 차단(`contains`)·회피·충돌을 제외한 eligible 안에서만 고르고, 5개가 안 되면 있는 만큼만 표시한다. 확인 필요 후보는 Good Match 로 승격하지 않는다.
- **Must Avoid 먼저**: 섹션 순서 ③ Must Avoid → ⑤ Better Avoid → ⑥ Good Match → ⑥-2 확인 필요 후보 → ⑦~⑩, 한 줄 요약도 `Must Avoid: … · 추천 후보 N개 · 확인 필요 후보 M개` 순.
- **중첩 테두리·반복 경고 축소**: 섹션 패널과 아코디언 버튼의 이중 테두리 제거(`.mg-root .mg-acc` border 0), 카드 테두리 제거(배경으로 구분), 스크린 배너의 중복 경고 문단 제거(표준 고지 1회 · 중립 문구는 확인 필요 사항에 1회).
- **모바일 최상위 내비게이션(QA round 2 PO 확정 반영)**: 최상위 탭을 `내 카드 · 내 모임 · 명함첩` 으로 통일했다(기존 `네트워크` → `명함첩`). 최상위와 중복되는 하위 탭·목록 제목은 `저장한 명함` 으로 조정했다. 라우트 키(`card`/`gatherings`/`following`)·데이터 경로·기존 링크·하위 메뉴(`검색`·`팔로워`·`요청`·`Archive`·`개인 기록`)는 그대로다. Stage 4B.3 회귀 테스트 4건(A2·D10·E1, 그리고 Q1-B8)만 PO 승인에 근거해 기대 라벨을 개정했다(조건 완화 0).

### 6-6. Stage 5.5 대조 (QA-02·03·09~13·15~17)
- 개별 QA 번호 문구는 전달문에 정의가 없어, Stage 5.5 미결 위험 10건(`working/tastecard-stage55-report-2026-12-24.md` §5-5)과 단일 매트릭스로 정리한다 — `working/tastecard-menu-guide-qa-round1-report-2026-12-25.md` §5.
- 이번 라운드에서 재현·보강한 항목: **로그아웃 후 보호 데이터 잔존** — Menu Guide 모듈은 localStorage/sessionStorage/IndexedDB/cookie 사용 0(메모리 상태만), `invalidate()`/`destroy()` 가 DOM·guide·previewSession·dialog 제거, `MenuGuideView.sessionStillValid` 가 **세션 객체의 userId 빈 값**을 로그아웃으로 인식, 서버 모드 `app.js host.session` 이 `conn.session` 을 따르도록 보강. 브라우저 테스트 Q1-B5·B6·B7 로 실측.
- 그대로 유지(미결): 실제 OTP 메일 본문(SMTP), 민감 작업 재인증, 초대 QR, CAPTCHA/Turnstile, v3 CI 편입, 실기기 검수.

---

## 7. QA round 2 반영 (2026-12-25 · 브랜치 `fix/menu-guide-qa-round2` · 기준 `c89730e`)

가상테스터A PO · 짚희 독립 QA 발행 「TasteCard — Menu Guide v2.1 QA Round 2 작업 지시서」(2026-12-25) 반영. 가상 데이터(`MemoryAdapter`)만 사용 · 외부 요청 0 · 외부 AI 0 · 추가 비용 ₩0 · DB/마이그레이션 변경 0.

### 7-1. P0 — 개인정보 차분 추론 추가 보완 (외부 공유 요약 정책 재구성)

Round 1 의 잔여 위험(알레르기 신규 공개 none→disclosed 시 외부 요약에서 추천 메뉴가 사라지는 차이로 민감정보 존재 추정 가능)을 없애기 위해 `toShareDTO`·`shareAvoid` 계산을 재구성했다. **안전성 ↔ 개인정보 보호가 충돌하는 지점은 "외부 추천 메뉴 생략 우선" 원칙**으로 해결했고, 내부 판정(Must Avoid · 확인 필요 후보 · Good Match · B1 보류)은 일절 완화하지 않았다.

| 항목 | Round 1 (`c89730e`) | Round 2 (본 브랜치) |
|---|---|---|
| `share.menuNames` | Good Match 후보를 상태에 따라 포함/제외(신규 공개·비공개·B1·확인 필요 후보 존재 시 0) | **항상 빈 배열 `[]`** — 외부 요약에서 추천 메뉴를 일관되게 생략 |
| `share.notices` | 상태별 분기 (`NOTICE_B1_SHARE` / `NOTICE_NO_MENU_SHARE` / `NOTICE_CHECK_NEEDED_SHARE`) | **상태 무관 고정 3종**: `SHARE_RESERVATION_NOTICE` · `SHARE_ALLERGY_NOTICE` · `SHARE_MENUS_OMITTED_NOTICE` (신규 상수) |
| `share.avoidLabels` | `mustAvoid`+`betterAvoid` 의 `sources` 가 `avoid` 뿐인 라벨(알레르기 출처가 합쳐지면 라벨 전체 제외 → 공개 여부에 따라 달라짐) | **`people.avoidTerms`(avoids 입력)만으로 계산** — 알레르기·possible·식이 출처를 섞지 않음(라벨 집합이 알레르기 상태와 무관) |
| `share.likeLabels`·`drinkLabels` | B1(미분류 알레르기) 게이트면 생략 | 게이트·알레르기 상태와 무관하게 **항상 포함** |
| `share.diningLabels`·`noAlcohol` | 항상 포함 | 항상 포함(변경 없음) |
| 내부 화면 판정 | Must Avoid · 확인 필요 후보 · Good Match · B1 | **변경 0** (외부 요약만 생략 — 안전 완화 금지) |
| 유지 | 화이트리스트 9키 · Dining Note 원문 제외 · 개별 알레르기/참석자 식별 제외 · 복사 직전 `cards_view` 재조회 · 내용 변경 시 미리보기 무효화 · 재확인 · 외부 사본 회수 불가 고지 | **모두 유지** |

- 새 상수 `SHARE_MENUS_OMITTED_NOTICE` = `※ 이 요약에는 추천 메뉴와 알레르기 정보가 담겨 있지 않습니다. 메뉴와 재료는 식당 및 모임 화면에서 직접 확인해 주세요.`
- `toShareDTO` 는 layer A(비활성·오류)에서만 기존처럼 `[layerAMessage]` 단일 안내를 돌려준다(알레르기 상태와 무관).
- 미리보기 대화상자(렌더 DOM)는 상태 무관 경고(`warningNeutral`·`warningIrrevocable`·`warningResidual`)와 `previewText`(=`shareText`)·`signature`(=`canonicalJSON(share)`)만 출력한다. 단일 카드 경고(`NOTICE_SINGLE_CARD`)는 **공개 카드 수**에만 의존하는 내부 경고이며 외부 요약·클립보드에는 포함되지 않는다(R08-D · Q2-07 · Q2-B3).

### 7-2. 필수 반례 테스트 10종 (canonicalJSON + 실제 렌더 DOM + 클립보드 출력 비교)

동일한 비민감 입력(선호·회피·음료·Dining Note·noAlcohol)을 고정하고 알레르기 상태만 바꾼다. 비교 범위: `canonicalJSON(share)` · `JSON.stringify(share)` · `shareText` · `previewText` · `preview.signature` · 미리보기 `<dialog data-mg-preview>` `innerHTML`·`innerText` · `navigator.clipboard.readText()` 실제 출력.

| # | 시나리오 | 순수 테스트 | 브라우저(렌더 DOM·클립보드) | 결과 | 차이 |
|---|---|---|---|---|---|
| 1 | 알레르기 미입력 → 신규 공개 | `Q2-01` | `Q2-B1` | PASS | 없음 |
| 2 | 비공개 → 공개 | `Q2-02` | `Q2-B1` | PASS | 없음 |
| 3 | 공개 A → 공개 B (새우→땅콩) | `Q2-03` | `Q2-B1` | PASS | 없음 |
| 4 | 공개 → 동의 철회 | `Q2-04` | `Q2-B1` | PASS | 없음 |
| 5 | 동의 철회 → 재동의 | `Q2-05` | `Q2-B1` | PASS | 없음 |
| 6 | 미분류 알레르기(B1) → 분류된 알레르기 | `Q2-06` | `Q2-B1` | PASS | 없음 |
| 7 | 1인·2인·3인 및 일반 규모(8인) 모임 | `Q2-07` | `Q2-B3` | PASS | 외부 요약·클립보드·canonicalJSON 동일. **내부 미리보기 전용 `single-card` 경고만 1인에서 표시** — 공개 카드 수 안내로 알레르기 정보와 무관(외부 요약 미포함) |
| 8 | 복수 참석자의 알레르기 공개·변경·철회 | `Q2-08` | `Q2-B1` | PASS | 없음 |
| 9 | 미리보기 생성 후 권한 변경(공개→비공개) | `Q2-09` | `Q2-B4` | PASS | 요약 내용이 동일하므로 서명 일치 → 복사 성공·출력 동일. 비민감 내용이 바뀌면 기존대로 서명 불일치 → 무효화·재확인(MG-04-13) |
| 10 | 공유/복사 직전 권한 변경(미입력→공개) | `Q2-10` | `Q2-B5` | PASS | 공유 직전 재조회·재검증 후 공유 출력 = 변경 전 미리보기 텍스트와 완전 동일 |

- 보조 테스트: `Q2-11`(화이트리스트 9키·고정 notices 3종·숫자 0·금지 키 0·금지 표현 0), `Q2-12`(외부 메뉴 생략은 안전 완화가 아님 — 내부 Must Avoid · 확인 필요 후보 · 쌀국수×밀 구성요소 판정 유지), `Q2-13`(avoidLabels 는 avoids 입력만), `Q2-14`(likeLabels·drinkLabels·diningLabels·noAlcohol 의 상태 무관성), `Q2-B0`(실제 클립보드 읽기·복사 성공·클립보드=shareText), `Q2-B2`(미리보기 외 추천 메뉴 줄 0·고정 안내 3종·알레르기 원문 0), `Q2-B7`(실제 v3 앱 가상 모임 미리보기 — 내부 화면 Must Avoid 유지·콘솔 오류 0).

### 7-3. P1 — 최상위 내비게이션 `명함첩` 확정

- `v3/ui/menu-config.js`: 최상위 `내 카드 · 내 모임 · 명함첩` (`following` 키 유지). 최상위와 중복되는 하위 탭 라벨 `명함첩` → **`저장한 명함`**.
- `v3/ui/following-directory.js`: 목록 화면 h1 `명함첩` → **`저장한 명함`**.
- `v3/app.js`: 요청 배지 라벨 `네트워크 (N)` → **`명함첩 (N)`**.
- 라우트 키(`card`/`gatherings`/`following` 등 21 라우트)·데이터 접근 경로·기존 링크·DB/마이그레이션·하위 메뉴(`검색`·`팔로워`·`요청`·`Archive`·`개인 기록`)·`aria-label`(`주요 메뉴`/`하위 메뉴`) 유지. 390·768·1280 라벨 동일(Q2-B6).
- Stage 4B.3 회귀 테스트 중 `네트워크` 명칭을 고정한 4건의 기대 라벨만 PO 승인에 근거해 개정(조건 완화 0): `A2`(탭 라벨), `A6`(하위 라벨 확인 추가), `D10`(배지 문구), `E1`(목록 h1) + Round 1 자체 기록 테스트 `Q1-B8`(불일치 기록 → 일치 확인으로 갱신).

### 7-4. Round 2 로 기대값이 바뀐 기존 테스트 (ID 유지 · 조건 완화 0)

| 테스트 ID | 이전 기대 | 신규 기대 | 사유 |
|---|---|---|---|
| `MG-03-05` | B1 이면 `likeLabels` 0 · `NOTICE_B1_SHARE` 포함 | `likeLabels=['프렌치']` · 고정 `SHARE_MENUS_OMITTED_NOTICE` · `NOTICE_B1_SHARE` 없음 | P0: 게이트 유무가 요약에 새지 않게 |
| `MG-04-06` | avoids+알레르기 합산 라벨(새우) 제외 | avoids 입력만 반영 → 새우 포함 · 알레르기 유래 possible(굴) 제외 · 공개 여부 무관 canonicalJSON 동일 | P0: 회피 라벨이 알레르기 상태에 의존하지 않게 |
| `MG-04-18` | `NOTICE_CHECK_NEEDED_SHARE` 포함 | 고정 `SHARE_MENUS_OMITTED_NOTICE` 포함 · `NOTICE_CHECK_NEEDED_SHARE` 없음 | P0 |
| `R08-03` | `share.menuNames.length > 0` | `share.menuNames.length === 0` · '추천 메뉴:' 줄 0 · 내부 후보는 유지 | P0: 외부 추천 메뉴 항상 생략 |
| `Q1-16` | `NOTICE_B1_SHARE` 포함 | 고정 `SHARE_MENUS_OMITTED_NOTICE` · `NOTICE_B1_SHARE` 없음 | P0 |
| `Q1-19` | none 만 추천 메뉴 노출 · 나머지 `NOTICE_CHECK_NEEDED_SHARE` | 네 상태 모두 `menuNames` 0 · 고정 notices 3종 · canonicalJSON 동일 | P0 |
| `Q1-22` | none→disclosed 시 메뉴 제거 · 서명 불일치 | 외부 요약 canonicalJSON·shareText 완전 동일 · 서명 동일(내부 화면만 달라짐) | P0 |
| `Q1-B8` | 현황 불일치 기록([네트워크]) | 최상위 [내 카드·내 모임·명함첩] · 하위 [저장한 명함…] 일치 확인 | P1 PO 확정 |

### 7-5. 잔여 위험 (Round 2 시점)

- **외부 요약의 유용성 감소**: 외부 요약에서 추천 메뉴를 항상 생략하므로 식당·지인에게 보내는 요약에 메뉴 추천이 없다. 알레르기 안전·개인정보 보호를 우선한 의도된 결과이며, 실용성 개선안(식당 문의 문구 등)은 별도 제안서(신규 기능 구현은 PO 별도 승인)로 다룬다.
- **내부 화면·미리보기 배경**: 화면(그리고 미리보기 모달 뒤 배경)은 알레르기를 정상 반영해 상태마다 다르다 — 모임 참석자에게 보이는 내부 화면이며 의도된 차이다. 외부로 나가는 텍스트·DOM(미리보기 대화상자)·클립보드에는 차이가 없다.
- **단일 카드 내부 경고**: 공개 카드 1장일 때 미리보기 모달의 `NOTICE_SINGLE_CARD` 는 공개 카드 수에만 의존(알레르기 무관 · 외부 요약 미포함).
- **기존 잔여 위험 유지**: RR-1(원격 권한 변경 감지 지연), RR-3(복사 직전 TOCTOU), RR-4(이미 나간 사본 철회 불가), Stage 5.5 미결 항목 12건(§6-6 · Stage 5.5 단일 매트릭스).

## 8. QA round 3 반영 (2026-12-25 · 브랜치 `fix/menu-guide-qa-round3` · 기준 `e850ee2`)

> Track A — 안전성 보완(P1-1~P1-4 · QA-22~25). 모든 검증은 가상 데이터 · 로컬 Chromium · 외부 요청 0.

### 8-1. P1-1 ~ P1-4 (접근 권한 상실 보완 · `v3/ui/menu-guide-view.js`)

| ID | 내용 | 구현 |
|---|---|---|
| P1-1 | 알레르기 철회 후 재검증 성공(서명 일치) 시에도 `state.guide`·DOM 을 fresh 로 즉시 갱신 | `revalidateAndRun` 통과 경로에서 `state.guide = fresh` + 화면 지문이 다르면 `render({ keepDialog: true })` (미리보기 대화상자 유지) |
| P1-2 | 재검증 시 fresh 가 Layer A 면 `view.preview` 없음 → `openPreview` TypeError | Layer A 판정 시 `openPreview` 대신 Layer A 패널 + `data-mg-error="preview-invalidated"`(data-mg-invalidated-layer-a) + 토스트 · `invalidatePreview` 도 Layer A·preview 부재 가이드면 대화상자를 열지 않음 |
| P1-3 | `optsForGate()` 가 마운트 시점 `opts.room` 만 참조 | 재검증·주기 재조회 시 `loadLatestRoom()` — `opts.loadRoom` 또는 `opts.adapter.gatherings.list` 로 최신 모임 상태 조회(GitHub `status`) 후 `gatheringClosed` 판정 · 조회 실패는 차단(fail-closed) |
| P1-4 | 다른 탭·기기 권한 상실 시 화면 갱신 지연 | `window focus` 리스너 + 경량 주기 재조회(기본 20초 · `opts.pollIntervalMs` 로 조정 · 0 이면 끔 · 화면 지문이 다를 때만 재렌더) + `adapter.subscribe` 신호 시 같은 재조회 · 조회 실패·세션 무효는 `failClosed`(guide null·오류 패널) |

- **실서버 E2E·실인증·Realtime 신호(서버 트리거) 검증은 범위 밖 — 미검증으로 명시한다.** 본 라운드의 검증은 fixture(가상 데이터)로 `loadCards`/`loadRoom`/`sessionStillValid`/`subscribe` 를 주입한 수준이다.

### 8-2. QA-22 — 음료 추천 안전성 통일 (P1)

- 음식의 `확인 필요 후보` 원칙(`flags.allergyUnconfirmed`)을 음료 추천에도 적용.
- `drinkGuide.recommendationTier`: `recommended`(확인됨) · `check_needed`(미확인) · `held`(B1).
- 미확인 참석자가 있으면 `recommendedAlcohol/recommendedNoAlcohol` 0, `checkNeededAlcohol/checkNeededNoAlcohol` 로 분류, Drink Guide 항목: `확인 필요 후보(주류):` · `확인 필요 후보(논알코올):` · `알레르기 미확인 참석자가 있어 라벨·제공 방식을 확인한 뒤 주문해 주세요.` (note `알레르기 미확인 — 확인 필요`).
- 주류/논알코올 동일 판정(contains · possible · insufficient · gluten · lactose · 식이선호). B1 이면 음식·음료 맞춤 추천 모두 보류.

### 8-3. QA-23 — 외부 요약 개인정보 보호 강화 (P1)

- 외부 요약(`toShareDTO` → 미리보기 · 클립보드 · 공유 인자)에서 **알레르기 사전(표준명·별칭·정규화 표현)과 일치하는 재료명 제외** — `allergenLabelKeys()` / `isAllergenDictLabel()` (`v3/ui/menu-guide-model.js`).
  - 대상: 알레르기 그룹·서브타입·서브그룹 표기 + `allergen` 매핑 term + `containsAllergens` 가 있는 가공·파생·복합 term. 정규화(`normText`)·공백 제거(`compactKey`) **완전 일치만** — 부분 문자열 매칭 금지(메뉴명·일반 취향 과잉 필터 0).
  - 제외 여부는 **입력값(avoids · likes 긍정문/부정문)만으로 결정** — 참석자 알레르기 입력·공개·동의·게이트 상태와 완전 무관(차분 추론 0 유지).
  - 내부 화면(`예약 참고사항`의 `피해 주실 재료` · Must/Better Avoid)의 취향 표현은 유지. 자동 알레르기 전환 0.
  - 중립 안내: `NOTICE_ALLERGEN_DICT_OMITTED` = `알레르기 재료명은 외부 요약에서 제외됩니다. 실제 알레르기라면 별도 알레르기 항목에 등록해 주세요.` — 미리보기 대화상자(`data-mg-guidance="allergen-dictionary"`)와 제외가 있을 때 내부 `식당 예약 참고사항`.
  - 9키 화이트리스트 · 고정 `notices` 3종 유지.
- 모호 입력의 **범주 라벨**(`해산물` · `유제품` · `고기`→`육류`)은 알레르기 그룹 표기가 아닌 범주 라벨이므로 제외하지 않는다. 반면 `향신료` 는 ambiguous `avoidGroups` 로 분류되어 그룹 라벨(`고추`·`겨자`·`셀러리` — 알레르기 그룹 표기)로 제외된다.

### 8-4. QA-24 — `Good Match` → `Taste Match` 명칭·안전 표현 (P2)

| 항목 | 값 |
|---|---|
| 섹션 제목 | `Taste Match` |
| 설명 | `참석자의 취향에 맞는 메뉴 후보` |
| 안전 안내 | `주문 전 실제 재료와 조리 환경을 확인해 주세요.` |
| 카드 배지(recipeVerified:false) | `레시피 미검증` (`data-mg-card-badge="unverified"`, 확인 필요 후보에는 `확인 필요` 배지와 공존) |
| 빈 상태(확인 필요 후보만 있을 때) | `현재 조건에서 표시할 수 있는 취향 맞춤 메뉴 후보가 없어요.` |
| 확인 필요 후보 안내 | `아래 후보는 알레르기·재료가 모두 확인되지 않아 Taste Match 가 아닙니다. 식당에 재료를 확인한 뒤 주문하세요.` |
| 요약 줄 | `Taste Match 후보 N개` |

- 내부 식별자 `good_match` · 섹션 id `good-match` 유지. 라이트/다크 스크린샷 캡처(`/workspace/downloads/tastecard-qa-r3-2026-12-25/R3_*.png`).

### 8-5. QA-25 — 알레르기 사전 별칭 보완 (P2 · `v3/ui/menu-guide-lexicon.json`)

- `egg` 동의어: `알류(가금류만 해당한다)` · `알류(가금류만 해당)` · `가금류의 알` · `가금류 알` · `계란흰자`/`계란 노른자`/`달걀흰자`/`달걀 노른자` · `노른자` · `흰자` · `메추리알` · `오리알` · `에그` · `egg white` · `egg yolk` 추가.
- `shellfish_kr`(mollusk 서브그룹) 동의어: `조개류(굴, 전복, 홍합을 포함한다)` · `조개류(굴·전복·홍합을 포함한다)` · `조개류(굴, 전복, 홍합 포함)` · `조개류(굴,전복,홍합)` · `조개살` · `조갯살` 추가.
- 공식 표기 안의 쉼표로 조각 분류가 깨지지 않도록 `classifyAllergyString` 에서 **전체 문자열이 사전 동의어와 완전 일치하면 통째로 분류**하도록 보완.
- 법정 분류(statutoryKR 19종·EU) 변경 0 · 갑각류/연체류 통합 0 · 모호 입력(`알`·`가금류`·`패류`) 임의 매핑 0(미분류 → B1 유지).

### 8-6. Round 3 로 기대값이 바뀐 기존 테스트 (ID 유지 · 조건 완화·삭제·skip 0)

| 테스트 ID | 이전 기대 | 신규 기대 | 사유 |
|---|---|---|---|
| `MG-03-16` | 빈 상태에 `재료가 모두 확인된 추천 메뉴는 없어요` | `현재 조건에서 표시할 수 있는 취향 맞춤 메뉴 후보가 없어요.` | QA-24 오인 문구 제거 |
| `MG-04-06` | avoids+사전 일치 라벨 `새우` 가 `avoidLabels` 에 포함 | `새우` 는 외부 요약에서 제외(내부 betterAvoid 유지) · `고수` 만 포함 | QA-23 |
| `Q2-13` | `avoids=['새우']` → `share.avoidLabels` 에 새우 포함 | 새우 제외(알레르기 상태 무관 동일) · 내부 회피 목록 유지 | QA-23 |
| `Q1-28` | 확인 필요 후보 note 에 `Good Match 가 아닙니다` | `Taste Match 가 아닙니다` | QA-24 |
| `Q1-B1` (브라우저) | 빈 상태 `재료가 모두 확인된…` · note `Good Match 가 아닙니다` | QA-24 문구 | QA-24 |
| `MG-04-13` (브라우저) | 내용 변경 입력 `avoids.push('고추')` | `avoids.push('오이')` (조건·기대 동일 — 고추는 알레르기 사전라벨이라 QA-23 으로 외부 요약에서 제외됨) | QA-23 |

### 8-7. Round 3 추가 테스트

- 순수(`tests/v3/menu_guide_v21_cases.js`): `R3-22-01~05`, `R3-23-01~05`, `R3-24-01~03`, `R3-25-01~03` = **16**.
- 브라우저(`tests/v3/menu_guide_v21_browser.py`): `R3-P1-1`, `R3-P1-1b`, `R3-P1-2`, `R3-P1-2b`, `R3-P1-3a`, `R3-P1-3b`, `R3-P1-4a~4f`, `R3-22-B1`, `R3-23-B1`, `R3-23-B2`, `R3-24-B1`, `R3-24-B2` = **17**.
- Menu Guide 총 **231 → 264 checks** (전부 PASS) · v3 회귀 351/351 · Stage 4B.3 234/234 PASS.

### 8-8. 잔여 위험 (Round 3 시점)

- **실인증·실서버 E2E 미검증**: P1-1~P1-4 는 fixture 수준 검증. 실제 Supabase RLS·RPC·실세션 만료·다중 탭 로그아웃·모임 강퇴의 서버 동작과 Menu Guide 화면 연결은 실서버 E2E 가 필요하다(Stage 5.5 미결 유지).
- **Realtime 신호 종류**: 실서버 실시간 신호는 `follow_requests` 변경 전용 — 권한 변경 push 는 없다. P1-4 의 주기 재조회(20초)·focus 갱신이 화면 갱신 지연의 실제 상한이 된다(즉시성은 아님).
- **OS 공유 시트**: `navigator.share` 호출 인자 비교까지만 검증 — 실제 OS 공유 시트 표시는 실기기에서 확인 필요.
- **QA-23 제외 범위**: 사전에 없는 자유 서술은 원래 외부 요약에 포함되지 않았고(`unclassified`), 모호 카테고리 라벨은 제외하지 않는다. 이는 의도한 범위다.
- **QA-24**: 카탈로그 28개 메뉴 전부 `recipeVerified:false` 이므로 Taste Match 카드 전체에 `레시피 미검증` 배지가 붙는다(카탈로그 검증 전까지 정상).

## 9. QA round 3 추가 안전성 보완 R3-I01~03 (2026-12-27 · 브랜치 `fix/menu-guide-qa-round3-r3i` · 기준 `e003439f`)

> 짚희 Round 3 독립 재검수 지적 3건 — ① 최신 모임 조회 실패·권한 상실 fail-closed(R3-I01) ② 비동기 응답 경합·권한 철회·로그아웃 후 지연 응답 차단(R3-I02) ③ 외부 요약의 복합 표현·자유서술·범주 라벨 누출 가능성(R3-I03). 가상 데이터 · 로컬 Chromium · 외부 요청 0 · 비용 ₩0.

### 9-1. R3-I01 — 최신 모임 조회 실패·권한 상실 시 strict fail-closed (`v3/ui/menu-guide-view.js` · `v3/ui/menu-guide-model.js`)

| 경로 | 이전 | 보완 후 |
|---|---|---|
| `loadLatestRoom()` | 성공 시 room, 실패 시 `null` → `optsForGate(latestRoom \|\| undefined)` 로 마운트 시점 `opts.room` 으로 대체(fail-open) | 구조화 결과 `{supported, ok, room, reason}` 반환. `supported:false`(조회 수단 없음 · `loadRoom` 없음 · `adapter.gatherings.list` 없음) 일 때만 마운트 시점 `opts.room` 사용(**§10-1 로 개정: 데모 모드로 명시한 경우만** — 실인증 모드에서는 fail-closed). `adapter.gatherings.list` 는 `nextCursor` 를 따라 최대 10페이지(500모임)까지 찾는다 |
| `loadRoom` throw/reject | 재검증만 차단 · `refresh()` 는 미호출 | `ok:false, reason:'room_fetch_failed'` → `refresh()`·`pollOnce()`·`revalidateAndRun()` 모두 strict fail-closed · `copy()`/`share()` 는 `{ok:false, reason:'fetch_failed'}` |
| `loadRoom` 이 `null`/문자열 등 malformed | `null` → 마운트 시점 room 대체(fail-open) · 문자열 → throw 후 대체 | `null`/`undefined` → `reason:'room_not_found'`(멤버십 상실) · 객체 아님·배열 → `reason:'room_malformed'` → 모두 fail-closed |
| `adapter.gatherings.list` 에서 현재 모임 누락 | `null` → 마운트 시점 room 대체(fail-open) | `reason:'room_not_found'` → 멤버십 상실로 간주 → Layer A A1 또는 auth 오류 패널 · `guide=null` |
| `gatherings.list` 응답 malformed(`items` 비배열 · null · 비객체 항목) | `(r && r.items) \|\| []` 로 삼킴 | `reason:'room_malformed'` → fail-closed(fetch) |
| 모임 종료(`status:'closed'` · `active:false` · `closed:true`) | 해제 전까지 `refresh()`는 마운트 시점 room 사용 | `roomClosed` 에 **`expiresAt` 과거(만료)** 추가(서버 `tastecard_gathering_writable` 과 같은 판정) · `refresh()`·`pollOnce()`·`revalidateAndRun()` 모두 Layer A A2 |
| 멤버십 상실 플래그(`membershipLost:true` · `isMember:false` · `member:false` · `membership/membershipStatus/memberStatus` = removed/left/none/lost/revoked/kicked) | 없음 | `membershipLost(room)` → `buildMenuGuide` 게이트 옵션 `membershipLost:true` → **Layer A A1**(`reason:'membership_lost'` · 메시지는 A1 과 동일) |
| `sessionStillValid()` throw | false 처리(기존 유지) | false 로 간주 → auth fail-closed · `copy()`/`share()` `{ok:false, reason:'auth_invalid'}` |
| `loadCards` 비배열 응답 | `opts.loadCards` 경로 미검증 | 모든 경로에서 `Array.isArray` 검사 → 위반 시 `cards_view` 오류 → fail-closed |

- **fail-closed 공통 결과**: `state.guide=null`(또는 Layer A 가이드) · `state.previewSession=null` · 열린 미리보기 대화상자 닫힘 · 오류 패널(`data-mg-error="fetch"|"auth"|"preview-invalidated"`) 또는 Layer A 패널(`data-mg-layer-a="A1"|"A2"`) · 이전 `Must Avoid`/카드 DOM 잔존 0 · `copy()`/`share()` 는 `{ok:false, ...}` 이고 클립보드·`navigator.share` 를 건드리지 않는다.
- **`copy()`/`share()` 반환 reason 전체**: `no_preview` · `stale` · `fetch_failed`(카드 조회 실패 · 모임 조회 실패/malformed) · `auth_invalid`(세션 무효 · Layer A A1) · `membership_lost`(모임 목록 누락 · loadRoom null) · `gathering_closed`(A2) · `changed`(서명 불일치 · 공개 명함 0 등) · `share_failed` · `share_unsupported` · `aborted`.
- `refresh()` 도 이제 결과 객체(`{ok, reason?, layerA?}`)를 반환한다(기존 `undefined` → 테스트·후속 동작에 영향 없음).

### 9-2. R3-I02 — `refreshEpoch` 로 비동기 응답 경합·지연 응답 차단 (`v3/ui/menu-guide-view.js`)

- **`state.refreshEpoch`** 신설(메모리 정수 · 초기 0 · 저장소 기록 0 · `state.gen` 도 같은 값으로 동기화). `bumpRefreshEpoch()` 로만 증가.
- **동기 +1 하는 상태 전이**: `refresh()` · `pollOnce()`(실제 조회 시작 시) · `revalidateAndRun()` · `invalidatePreview()` · `openPreview()`(새 미리보기 세션) · `failClosed()` · `invalidate()` · `destroy()` · `onAdapterSignal()` 의 권한 철회·세션 무효 신호.
- **폐기 규칙**: 모든 비동기 단계(`loadAssets` · `loadCards` · `loadLatestRoom` · `sessionStillValid` · `navigator.clipboard.writeText` · `navigator.share`)는 시작 전 `epoch` 를 캡처하고, `isEpochCurrent(epoch)`(= `!destroyed && epoch === state.refreshEpoch`) 가 아니면 결과·오류 모두 **DISCARD** — `state.guide` · DOM · `previewSession` · 대화상자 · 토스트 · 클립보드 · 공유 어느 것도 건드리지 않는다.
- **권한 철회·세션 무효 신호**: `adapter.subscribe` 콜백이 `{type:'permission:revoked'|'permission-revoked'|'auth:invalid'|'auth:logout'|'session:invalid'}` 또는 `permissionRevoked:true`/`sessionInvalid:true`(최상위·payload) 를 받으면 epoch 동기 증가 → `guide=null`·`previewSession=null`·`error='auth'`·대화상자 닫기·재렌더 를 즉시 수행하고 이어서 `refresh()` 로 최신 상태를 재확인한다. 그 밖의 신호는 기존대로 `pollOnce()`.
- **정리**: `pollOnce()` 가 변화 없음으로 끝나도 직전 in-flight 재검증의 버튼 비활성(busy)이 남지 않게 대화상자 버튼 상태를 최신 전이(폴) 기준으로 정리한다.
- **민감 참조 해제**: `destroy()` 가 `destroyed=true`·epoch 증가·`guide=null`·`previewSession=null`·`loading=false`·`error=null`·대화상자 제거·타이머 `clearInterval`·구독 해제·리스너 제거를 한다. 로그아웃·권한 상실은 `failClosed()` 또는 `refresh()`/`pollOnce()`/`revalidateAndRun()` 실패 경로가 `guide`·`previewSession`·대화상자를 비운다.
- **알려진 한계**: epoch 토큰은 화면 메모리 안에서만 유효 — 서버 RLS·실시간 신호의 실제 도착 시점은 실서버 E2E 검증이 필요하다(§9-6).

### 9-3. R3-I03 — 외부 요약 복합 표현·자유서술·범주 라벨 누출 차단 (`v3/ui/menu-guide-model.js`)

- **재현(수정 전 · `e003439f`)** — `avoidLabelsShare`/`likeLabelsShare` 는 QA-23 완전 일치 필터만 거쳐 아래가 외부 요약(`share.avoidLabels`/`likeLabels`/`shareText` → 미리보기·클립보드·공유 인자)에 그대로 나갔다.
  - 복합 표현: `새우튀김`·`연어구이`·`생굴`·`땅콩 닭강정`·`고등어 구이`·`토마토 파스타`·`버터 파스타`·`콘 치즈`·`꿀 요거트`·`전복 버터구이`·`두부 샐러드`·`치킨 샐러드`(카탈로그 28개 메뉴 중 알레르기 키워드를 포함한 12개 식당 메뉴명) → avoids·likes 모두 `avoidLabels`/`likeLabels`·`shareText` 에 포함.
  - 부정문 잔여 라벨: `유제품 없는` → `유제품` 이 `avoidLabels` 에 포함.
  - 범주 라벨: `해산물`·`유제품`·`육류` → 그대로 포함(QA-23 은 완전 일치 방향으로 적용되지 않았음) · `향신료`·`갑각류` 는 그룹 라벨로 제외됨.
  - 자유서술: `새우 알레르기 있어요`·`땅콩 먹으면 큰일남`·`견과류 민감`, 및 `새우볶음밥`·`땅콩소스`·`계란말이`·`밀가루 음식`·`해산물 알러지` → 미분류(`unclassified`)로 외부 요약에 새지 않았음(수정 전에도 누출 0). 알레르기 칸 자유서술도 외부 요약 무관.
  - 정확한 before/after JSON 증적: `/workspace/working/tastecard-r3i-beforeafter-i03-2026-12-27.json`.
- **보완** — `isExternalShareUnsafeLabel(label, lex, idx)` 신설(외부 요약 전용 · `avoidLabelsShare`/`likeLabelsShare` 필터에만 사용). 다음 중 하나면 외부 요약에서 제외하고 `internal.shareExcluded` 에 기록한다.
  1. QA-23: 알레르기 사전 라벨 완전 일치(`isAllergenDictLabel`) — 기존 유지.
  2. **복합 표현**: 알레르기 사전 키워드(그룹·subtype·subgroup 라벨, `allergen` 매핑 term, `containsAllergens` 보유 가공·파생·복합 term 의 `labelKo`+동의어)를 공백 제거 기준 **부분 문자열로 포함**하면 차단. 2글자 이상 키워드만 부분 매칭하고, 1글자 키워드(`잣`·`게`·`굴`·`밀`·`콩`·`깨`·`닭`·`햄`)는 공백 토큰·접두·접미 경계만 차단(과잉 필터 방지).
  3. **부정문 잔여·범주 라벨**: `ambiguousTerms` 동의어(`해산물`·`유제품`·`육류`/`고기`·`향신료`·`shellfish`·`nuts`·`콩`·`깨` 등)와 그 `avoidCategories` 라벨(`해산물`·`유제품`·`육류`)·`avoidGroups` 라벨을 차단.
  4. **의학·알레르기 용어**: `알레르기`·`알러지`·`알레르겐`·`아나필락시스`·`과민`·`민감`·`두드러기`·`쇼크`·`호흡곤란`·`부종`·`에피펜`/`epipen`·`allergy`·`allergic`·`anaphyla`·`intoleran`·`큰일` 포함 시 차단(자유서술 방어).
  5. **사전 보완 키워드**(외부 요약 전용 · 분류 로직 미변경): `치킨`·`닭`·`삼겹살`·`베이컨`·`소시지`·`햄`·`어묵`·`게맛살`.
- **차분 추론 0 유지**: 판정은 라벨 문자열과 정적 사전(lexicon)만으로 한다 — 참석자 알레르기 입력·공개·동의·철회·게이트(B1) 상태를 참조하지 않는다. `R3-23-04`, `Q2-01~10`, `R3-I03-05`, `R3-I03-B1` 로 확인(공개/비공개/없음/미분류 B1 외부 요약 canonicalJSON·shareText 완전 동일).
- **내부 화면 유지**: `예약 참고사항`(`피해 주실 재료`) · `Must Avoid` · `Better Avoid` · 개인 선호는 필터 이전 값을 그대로 표시한다 — 내부 `view` 는 바뀌지 않았고 `shareExcluded` 에만 기록된다.
- **의도된 제외·트레이드오프(외부 요약)** — 알레르기 키워드를 하나라도 품은 메뉴·요리명은 외부 요약에서 빠진다. 예: `토마토 파스타`(토마토·파스타=밀가루 면) · `버터 파스타` · `콘 치즈` · `꿀 요거트` · `두부 샐러드` · `연어구이` · `고등어 구이` · `전복 버터구이` · `땅콩 닭강정` · `새우튀김` · `생굴` · `치킨 샐러드` · `닭곰탕` · `삼겹살`. 스타일(`프렌치`·`일식`·`이탈리안`·`한식`·`스페인`·`중식`)과 비민감 메뉴명(`사시미`·`볶음밥`·`채소 볶음`·`버섯 리조또`·`스테이크`·`쌀국수`)·일반 회피(`고수`·`내장`·`오이`·`보리`)는 유지된다. `봉골레`·`사시미`·`튀김`·`부침개` 처럼 사전 키워드를 포함하지 않는 메뉴명은 여전히 외부 요약에 나갈 수 있다(의도한 범위 · 추가 확대는 정책 지시 시).
- **문서 정정**: §8-8 의 "모호 카테고리 라벨은 제외하지 않는다" 는 R3-I03 으로 대체되었다(`해산물`·`유제품`·`육류` 는 이제 외부 요약에서 제외).

### 9-4. R3-I03 로 기대값이 바뀐 기존 테스트 (ID 유지 · 조건 완화·삭제·skip 0)

| 테스트 ID | 이전 기대 | 신규 기대 | 사유 |
|---|---|---|---|
| `R3-23-03` | `likeLabels` 에 `새우튀김`·`생굴`·`연어구이`·`땅콩 닭강정`·`고등어 구이`·`토마토 파스타` 포함(오탐 0) | 같은 6개는 R3-I03 으로 제외 · 비민감 메뉴명·스타일(`일식`·`이탈리안`·`한식`·`사시미`·`볶음밥`·`버섯 리조또`)만 유지 | R3-I03 복합 표현 누출 차단 |

### 9-5. R3-I01~03 추가 테스트 (총 27 checks)

- 순수(`tests/v3/menu_guide_v21_cases.js`): `R3-I03-01~05` = **5** (복합 표현·부정문/범주 라벨·자유서술/의학 용어·과잉 필터링 0·차분 추론 0).
- 브라우저(`tests/v3/menu_guide_v21_browser.py` · 전용 픽스처 `/__mg_r3i.html`): `R3-I01-a~j` = **10**, `R3-I02-a~j` = **10**, `R3-I03-B1~B2` = **2** → **22**.
  - R3-I01: loadRoom throw · loadRoom null · 목록 누락 · malformed 3종 · 종료/만료(A2) · membershipLost(A1) · sessionStillValid throw · 미리보기 중 copy(loadRoom throw) · share(목록 누락) · copy(세션 throw).
  - R3-I02: 느린 refresh A→최신 refresh B · 느린 pollOnce→최신 refresh B · 느린 pollOnce→로그아웃 · destroy 뒤 지연 응답 · 느린 copy→로그아웃 · 느린 share→invalidate · 권한 철회 subscribe 신호 · 느린 copy→invalidatePreview · 느린 copy→새 openPreview · 미리보기 중 destroy.
  - R3-I03: 미리보기 DOM·텍스트·canonicalJSON·클립보드·navigator.share 인자 완전 동일(상태 3종) · 일반 취향/내부 화면 유지.
- Menu Guide 총 **264 → 291 checks** (전부 PASS) · v3 회귀 351/351 (adapter 58 · host_bridge 25 · storage_otp 23 · realtime_adapter 11 · Stage 4B.3 234) PASS.

### 9-6. 잔여 위험·미검증 (R3-I01~03 시점)

- **실서버 E2E 미검증**: 본 보완은 fixture 주입(`loadCards`·`loadRoom`·`sessionStillValid`·`subscribe`) 수준 검증이다. 실제 Supabase RLS 로 cards_view 가 비거나, 멤버 탈퇴 후 `tastecard_v3_list_gatherings` 목록에서 사라지는 흐름, 서버 세션 만료·로그아웃 신호와 화면 연결은 실서버 E2E 가 필요하다(Stage 5.5 미결 유지).
- **권한 변경 push 부재**: 실서버 Realtime 은 `follow_requests` 전용 — 권한 철회·강퇴 신호를 서버가 push 하지 않으므로 실제 보호는 20초 폴링·focus 재조회·복사/공유 직전 재검증(now epoch 로 경합 차단)에 의존한다.
- **페이지네이션 상한**: 모임 목록은 최대 10페이지(500모임)까지만 탐색 — 그 이상 보유한 사용자는 현재 모임을 못 찾을 수 있어 fail-closed(보수적)된다.
- **1글자 키워드 경계 매칭**: `게`·`굴`·`밀`·`잣` 등은 접두·접미·공백 토큰 경계만 차단하므로 단어 중간에 들어간 변형(예: `생선굴국` 아님 — `생굴`은 접미로 차단)은 부분 매칭되지 않는다. 2글자 이상 키워드(새우·땅콩·계란·우유·토마토·연어·고등어 등)는 부분 문자열로 차단한다.
- **과잉 필터링 트레이드오프**: 외부 요약에서 알레르기 키워드 포함 메뉴명이 빠지면서 외부 요약의 선호·회피 목록이 줄어든다(안전·개인정보 우선 의도). 사전에 없는 일반 단어(`봉골레`·`사시미`·`튀김`·`부침개` 등)는 차단하지 않는다.
- **OS 공유 시트·실기기**: `navigator.share` 호출 인자까지 검증 — 실제 OS 공유 시트 표시·클립보드 실기기는 실기기 검수 필요.

## 10. R3-I01~03 후속 보완 (2026-12-27 2차 · 브랜치 `fix/menu-guide-qa-round3-r3i` · 기준 `4814ca0`)

> 짚희 1차 재검수 후속 지적 3건 — ① 실인증/데모 어댑터 구분 · roomId 정합성 · 페이지네이션(R3-I01) ② 경합 6경계(연속 신호·지연 오류/성공·mid-flight 철회·화면 전환·신호 누락/재접속·DOM/대화상자 정리)(R3-I02) ③ 공백/폭0 문자·동의어·과잉 필터·간접 누출·상태 차분(R3-I03). 가상 데이터 · 로컬 Chromium · 외부 요청 0 · 비용 ₩0.

### 10-1. R3-I01 후속 — 실인증 모드 기본 · demo 모드 명시 분리 · roomId 정합성 (`v3/ui/menu-guide-view.js` · `v3/ui/room-view.js` · `v3/mock/memory-adapter.js`)

- **어댑터 모드 구분**: 기본은 **strict 실인증 모드**. 검수용 목업/데모로 인정하는 것은 불리언 `true` 로 정확히 표시된 경우뿐 — `opts.demoMode === true` 또는 `opts.adapter.isMock === true`. 문자열 `'true'` · 숫자 `1` · `adapter.mode='mock'` · `adapter.isMock:'true'` 는 인정하지 않는다(형식 오류 플래그로 폴백이 열리지 않게).
- **실인증 모드에서 조회 수단 없음**: `loadRoom` 과 `adapter.gatherings.list` 가 모두 없으면 `loadLatestRoom()` 이 `{supported:false, ok:false, reason:'room_check_unavailable'}` → `refresh()` `{ok:false, reason:'auth_invalid'}` · `pollOnce()` `failClosed('auth')` · `revalidateAndRun()` `{ok:false, reason:'auth_invalid'}` → `error='auth'` · `guide=null` · `previewSession=null` · 대화상자 닫힘 · copy/share 차단(`no_preview`).
- **데모 폴백은 데모 모드 전용**: `supported:false, reason:'unsupported_demo_fallback'` 일 때만 `opts.room`(마운트 시점 room)으로 게이트를 판정한다.
- **roomId 정합성 검증(`roomIdentityMismatch`)**: `loadRoom(roomId)` · `gatherings.list` 가 반환한 모임이 요청한 `opts.slug`/`opts.roomId`/`opts.room.id`/`opts.room.slug` 와 대조한다. ① id·slug 가 하나도 없는 모임 DTO → 거부 ② 요청이 아는 id·slug 와 반환값이 서로 다르면 거부 ③ 반환된 id 또는 slug 가 요청 식별자와 하나도 겹치지 않으면 거부 ④ 대조할 요청 식별자가 없으면 거부 → 모두 `room_malformed` → `fetch` 오류로 fail-closed. `loadRoom` 은 이제 식별자(`opts.slug` 우선)를 인자로 넘겨 호출한다.
- **페이지네이션**: `nextCursor` 를 따라 최대 10페이지(500모임) — 2페이지째·10페이지째 발견은 정상 가이드, 11페이지째(상한 초과)는 `room_not_found` → auth fail-closed(fetch 호출 정확히 10회에서 중단).
- **호출부 정리**: `v3/ui/room-view.js` 는 검수용 메모리 어댑터일 때만 `demoMode: true` 를 명시(`a.isMock === true` — 문자열 플래그 `host.flags.cardColorSource` 는 읽지 않게 §11 SEC-I03 에서 분리), 실서버 어댑터는 기본값(strict 실인증 모드). `v3/mock/memory-adapter.js` 의 어댑터 객체에 `isMock: true` 를 추가했다.

### 10-2. R3-I02 후속 — 경합 6경계 (`v3/ui/menu-guide-view.js`)

1. **연속 권한 신호**(철회 → 복구 → 철회, fetch 겹침): 매 신호가 epoch 를 동기 +1 · 마지막 신호만 유효 · 앞선 지연 응답 전부 폐기. 일반 신호가 왔을 때 보호 데이터가 비어 있거나 오류 상태(직전 철회로 fail-closed)면 `pollOnce()` 대신 `refresh()` 로 전체 재조회(복구·재차단 확인).
2. **지연 응답 도착 순서**: ① 늦은 성공이 최신 실패 뒤 도착 → `stale` 폐기, 최신 실패(auth fail-closed) 유지 ② 늦은 실패가 최신 성공 뒤 도착 → `stale` 폐기, 최신 성공 유지(오류가 성공을 덮지 않는다) ③ 느린 pollOnce/refresh 들이 뒤섞여 도착해도 epoch 불일치분은 result·error 모두 폐기.
3. **copy()/share() 재검증 중 로그아웃·권한 철회**: 재검증 중 권한 철회 신호(`permission:revoked`)·로그아웃 신호(`auth:logout`, `host.session()` userId null)가 오면 즉시 epoch 증가·대화상자 닫힘·`previewSession=null`·`guide=null` → 늦은 응답은 `stale` · 클립보드 쓰기 0 · `navigator.share` 호출 0 · 완료 토스트 0.
4. **destroy() · 화면 전환(탭/view 언마운트)**: `destroy()` 가 epoch 증가·타이머·구독·리스너(`visibilitychange`·`pageshow`·`focus`·`online`) 해제·대화상자 제거·컨테이너 비움. `room-view.js` 는 탭 전환 때 `activeGuide.destroy()` 를 호출한다. destroy 뒤 새 뷰를 마운트해도 이전 뷰의 지연 응답은 새 뷰 DOM·state 를 건드리지 못한다.
5. **구독 신호 누락 + 재접속**: `window` `online` 이벤트에서 `refresh()` 로 최신 상태를 재검증(철회면 fail-closed, 복구면 정상 복원). 신호 없이 수동 `refresh()` 도 동일하게 fail-closed. 폴링(`pollOnce`)은 기존대로 경량 재조회.
6. **보호 데이터 완전 정리**: 철회 신호·로그아웃 신호·destroy 후 `[data-mg-section]`·`[data-mg-must-item]`·미리보기 `<dialog>`·`state.guide`·`previewSession`·`dialog` 모두 0 및 body 텍스트에 알레르기 라벨·회피 라벨 잔존 0.
- **한계 고지(코드 주석·문서 명시)**: ① 클립보드 쓰기(`navigator.clipboard.writeText`)·OS 공유 시트(`navigator.share`)는 **OS 에 넘긴 순간 되돌릴 수 없다** — 호출 전까지의 epoch 검사로 늦은 재검증·로그아웃을 막을 뿐, 이미 전달된 사본은 회수 불가(미리보기 고지와 같은 원칙). ② **20초 폴링은 즉시 권한 철회 보장이 아니다** — 현재 실서버 어댑터는 권한 철회 push 를 보내지 않는다. ③ 실서버 철회 신호·다기기 E2E 는 **D9 보류**(자동화 테스트 계획만 준비).

### 10-3. R3-I03 후속 — 정규화 보강·동의어 스윕·과잉 필터·간접 누출·상태 차분 (`v3/ui/menu-guide-model.js`)

- **정규화 보강**: `stripInvisible()` 을 정규화(`nfc`) 앞에 추가해 폭0 문자(ZWSP·ZWNJ·ZWJ·WJ·BOM·soft hyphen)를 제거한다 — `새\u200b우튀김` 처럼 눈에 보이지 않는 문자가 필터 부분 문자열 대조를 우회하지 못한다. 공백 변형(`새 우`·`땅 콩`·`유 제 품`·`해 산 물`)은 `compactKey` 공백 제거 대조로 차단되고, 입력 단계에서도 재료·범주로 분류된다(공백으로 쪼갠 메뉴명 일부는 미분류 → 외부 라벨에 실리지 않음).
- **전수 스윕**: 알레르기 용어 동의어·모호어 동의어·범주·그룹/subtype/subgroup 라벨 322개를 avoids/likes 에 넣어 외부 요약 누출 0 · 필터 미적용 0. 카탈로그 메뉴 28종 × avoids/likes 누출 0. 범주 표현 18개 · 자유서술 16개 · 공백 9개 · 폭0 문자 6개 모두 누출 0.
- **과잉 필터링(정확한 목록)**: 카탈로그 메뉴 28종 중 **14종 제외**(연어구이·치킨 샐러드·땅콩 닭강정·새우튀김·두부 샐러드·버터 파스타·고등어 구이·생굴·전복 버터구이·콘 치즈·꿀 요거트·닭곰탕·삼겹살·토마토 파스타) / 14종 유지(프렌치 코스·사시미·봉골레·스테이크·쌀국수·튀김·면 요리·셰프 특선·부침개·버섯 리조또·채소 볶음·젤리 디저트·구운 채소·볶음밥). 스타일 6·음료 11 제외 0. 일반 취향 어휘 35개 중 15개 제외(토마토·우유·계란·치킨·삼겹살·햄·소시지·베이컨·어묵·게맛살·해산물·유제품·육류·고기·향신료 — 모두 알레르기 사전 키워드·범주 라벨과 겹치는 일반 회피/선호). 알레르기와 무관한 사전 term 중에는 `호밀` 1건이 1글자 키워드 `밀` 접미 경계로 차단됨(글루텐 곡물 — 수용 가능한 보수적 오탐). 트레이드오프: 외부 요약의 선호·회피 목록이 짧아지는 대신 개인정보·안전 우선.
- **간접 누출(필터 순서·개수·순서·잘림) 0**: 외부 DTO 는 9키 화이트리스트(`header, notices, avoidLabels, likeLabels, menuNames, diningLabels, drinkLabels, noAlcohol, footer`) · `shareExcluded`·개수·잘림 표기 없음 · 제외 라벨 5종을 더해도 DTO·shareText·미리보기 텍스트가 A 와 완전 동일(길이 delta 0 · 순서 유지). `shareText` 에 숫자·`…`·`외 N개` 0.
- **상태 차분**: 공개/비공개/철회/재동의(다른 알레르기)/미입력/B1 6상태에서 외부 DTO·shareText·미리보기 서명 완전 동일 · 그룹 규모 1·3·8인에서도 상태 간 동일.
- **명시적 한계**: "시험한 반례로 0 누출" 은 **가능한 모든 PII 노출 경로가 제거되었다는 뜻이 아니다**. 사전 키워드를 포함하지 않는 메뉴명(`봉골레`·`사시미`·`튀김`·`부침개`)·새 카탈로그 메뉴·새 언어/표기·향후 입력 경로 변화는 새 검토가 필요하다.

### 10-4. 후속 추가 테스트 (총 23 checks)

- 순수(`tests/v3/menu_guide_v21_cases.js`): `R3-I03-06~09` = **4** (공백·폭0 문자 정규화 · 동의어 전수 스윕 · 간접 누출 · 상태 차분).
- 브라우저(`tests/v3/menu_guide_v21_browser.py` · `/__mg_r3i.html`): `R3-I01-k~q` = **7** · `R3-I02-k~s` = **9** · `R3-I03-B3~B5` = **3** → **19**.
- Menu Guide 총 **291 → 314 checks** (전부 PASS) · v3 회귀 351/351 (adapter 58 · host_bridge 25 · storage_otp 23 · realtime_adapter 11 · Stage 4B.3 234) PASS · Node adapter 58/58 pass.
- 후속 기대값 개정·조건 완화·삭제·skip **0** (기존 케이스는 레거시 가상 픽스처에 `demoMode:true` 명시만 추가).

### 10-5. 잔여 위험·미검증 (후속 시점)

- 실서버 RLS·실인증 E2E · 권한 철회 실시간 push · 다기기 E2E · 실기기 OS 공유 시트 — 기존 §9-6 그대로 **D9 보류**.
- `online` 이벤트는 브라우저·네트워크 환경에 따라 누락될 수 있다 — 폴링·focus·visibilitychange·수동 재시도가 함께 작동한다.
- ~~`host.session()` 이 없는 호출 환경에서는 `sessionStillValid()` 가 true 로 남는다 — 실인증 모드에서는 최신 모임 조회(`loadRoom`/`gatherings.list`)가 반드시 있어야 하므로 조회 수단이 없으면 fail-closed 된다.~~ → **§11 SEC-I01 로 개정**: 검증 수단이 모두 없으면 실인증 모드 기본값은 **false(fail-closed)** 다.
- `isMock` 은 메모리 어댑터에서만 `true` 로 명시된다 — 새 목업 어댑터를 추가하면 같은 표시(또는 `opts.demoMode:true`, 단 세션 검증 예외는 `isMock === true` 만)가 필요하다.

## 11. SEC-I01~04 보완 (2026-12-27 · 브랜치 `fix/sec-i01-04-session-failclosed` · 기준 `66234ab`)

> 보안 검토 지적 4건 — ① Menu Guide 세션 fail-closed(SEC-I01) ② 서버 커넥터 세션 계약(SEC-I02) ③ 데모 판정 분리(SEC-I03) ④ 비동기 세션 재검증(SEC-I04). 가상 데이터 · 로컬 Chromium · 외부 요청 0 · 비용 ₩0. 실제 GoTrue·실서버 커넥터 검증은 D9 보류.

### 11-1. SEC-I01 — `sessionStillValid()` 는 실인증 모드 기본값 false (fail-closed)

| 입력 | 이전 | 보완 후(`sessionCheck()`) |
|---|---|---|
| `opts.sessionStillValid` · `host.session` 모두 부재 | **`return true` (fail-open)** | **무효(false)** — `error='auth'` fail-closed. 예외는 엄격한 불리언 `opts.adapter.isMock === true` 인 가상 어댑터뿐(`opts.demoMode === true` 만으로는 불인정) |
| `opts.sessionStillValid()` 결과 | `=== true` 만 통과 | 정확히 불리언 `true` 만 유효. `'true'` 문자열·`1`·`null`·`undefined`·객체·Promise/thenable·throw → 무효. 뷰어(`opts.viewer.userId`) 식별자 필수. `host.session` 이 함께 주어지면 신원까지 교차 확인 |
| `host.session()` 결과 | 객체면 `userId \|\| id`, 원시값은 truthy 판정 | 동기 세션 스냅샷 `{ userId: '<비어 있지 않은 문자열>' }` 만 유효. null·undefined·원시값·함수·배열·빈 객체·userId 누락·Promise/thenable·throw → 무효 |
| 만료·폐기 | 없음 | `expired:true` · `valid:false` · `revoked:true` · `signedOut:true` · `expiresAt`/`expires_at`/`exp`/`notAfter`/`not_after` 과거·파싱 불가 → 무효 |
| 뷰어 정합성 | 없음 | `viewer.userId` 없음 또는 `session.userId !== viewer.userId` → 무효 |
| 실패 시 정리 | 일부 경로만 | `refresh()`·`pollOnce()`·`revalidateAndRun()`·`doCopy()`·`doShare()` 모두 즉시 fail-closed — `guide=null` · `previewSession=null` · 대화상자 닫힘 · 보호 DOM 제거 · 클립보드/공유 0 |

### 11-2. SEC-I02 — 서버 커넥터 세션 계약 (`v3/app.js`) · 계약 상세는 `v3/docs/STAGE53-INTEGRATION.md` §6

- `conn.session` **필수**. 미제공 시 `host.session()` 은 `{userId:null}` → 보호 화면 전부 차단(로그아웃 화면). **`seed[0]`·`conn.viewer` 기반 폴백 금지**(이전: `conn.session` 이 없으면 기본 `host.session` 이 `seed[0]` 를 반환해 fail-open).
- 반환 형식 엄격 검증(동기만 · `userId` 비어 있지 않은 문자열 · 만료·폐기 표시 무효 · 만료 시각 없는 정적 객체 무효).
- 앱 수준 사용자 정합성: `session.userId === conn.viewer.userId` (불일치 → 무효).
- `SIGNED_OUT` 이벤트가 누락돼도 `sessionValid()` 실패 시 라우팅(`show`) · `visibilitychange` · `pageshow(persisted)` · `online` · Menu Guide 재조회·재검증에서 보호 화면 차단·제거.
- 정상 커넥터·목업 모드 기존 기능 유지(회귀: Stage 5.5 23/23 · SEC S02 섹션).

### 11-3. SEC-I03 — 데모 판정 분리 (`v3/ui/room-view.js`)

- `mgDemoMode = !!(a && a.isMock === true)` — 문자열 플래그 `host.flags.cardColorSource === 'mock-local-cache'` OR 조건을 제거했다. 색상 캐시 정책(`cardColorSource`)과 인증·보안 정책(`demoMode`)을 완전히 분리.
- 서버 어댑터에서 색상 플래그가 `'mock-local-cache'` 로 오설정돼도 데모 폴백이 열리지 않고 실인증 fail-closed(`room_check_unavailable` → auth).
- 기존 명함 색상 기능·캐시 정책(`cardColorSource` 분기·`Theme` 캐시) 무변경.

### 11-4. SEC-I04 — 비동기 세션 재검증 (`v3/ui/menu-guide-view.js`)

- **조회 시작 전**: `refresh()` · `pollOnce()` · `revalidateAndRun()` 이 비동기 조회를 시작하기 전에 `sessionStillValid()` 확인(이미 무효면 조회 자체를 하지 않는다).
- **응답 완료 후·렌더 직전**: `loadCards` · `loadLatestRoom` await 뒤·`buildMenuGuide` 직전·`state.guide` 대입 직전에 epoch 와 세션을 다시 확인. 조회 중 로그아웃 · 만료 · 사용자 변경 · 모임 종료가 생기면 응답 폐기(DISCARD) · fail-closed.
- **외부 호출 직전**: `doCopy()` 의 `navigator.clipboard.writeText` 직전 · `doShare()` 의 `navigator.share` 직전에 epoch + 세션을 재검증(재검증 응답 뒤·호출 앞 사이의 만료·로그아웃·사용자 변경 차단).
- **미리보기 닫기**: `closePreview()` 신설 — 닫기 버튼·ESC(`cancel`) 시 epoch +1 · `previewSession=null` → 진행 중 재검증·지연 응답은 모두 `stale` 폐기, 닫는 시점에 세션이 무효면 즉시 fail-closed.
- **destroy()**: 기존 epoch 증가·`destroyed` 로 지연 응답 폐기(세션 무효 상태여도 화면 복원 0).
- **한계 유지**: `writeText`·`navigator.share` 는 OS 에 넘긴 순간 회수/취소 불가 — 호출 전까지의 재검증으로 막는다. 20초 폴링은 즉시 철회 보장이 아니며 실서버 철회 신호는 D9 보류.

### 11-5. 회귀 테스트

- 신규 `tests/v3/sec_i01_04_browser.py` — **65 checks**(A SEC-I01 16 · B SEC-I04 17 · C SEC-I02 26 · D SEC-I03 6) · 전부 PASS.
- 기존 회귀: Menu Guide 314/314 · Stage 5.5 session/logout 23/23 · v3 UI/adapter/host_bridge/storage_otp/realtime/Node adapter — 실행 로그 참조.
