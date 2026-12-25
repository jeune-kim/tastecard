# TasteCard v3 — Menu Guide v2.1 구현 문서 (2026-12-24)

- 브랜치: `feat/menu-guide-v2.1` (기준 `feat/v3.0` `e96d942`)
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
| R08-A | **추천 메뉴 목록의 부재로 알레르기 추정** | 2~3명 소규모 모임에서 추천 메뉴 후보가 특정 메뉴(예: 봉골레·새우튀김)를 비워, 받은 사람이 "누군가 조개류·갑각류 알레르기가 있구나"를 추정 | 외부 요약에 알레르기 항목·인원수·이유·`Must Avoid`·`Better Avoid` **미포함**(화이트리스트) · 추천 메뉴 이름만 · 선정 근거 인원수 없음 | 요약을 받은 식당·지인이 **추천 메뉴 집합 자체**에서 알레르기 존재 가능성을 추정할 수 있음(설계상 허용되는 최소 정보) |
| R08-B | **회피 라벨을 통한 우회** | 알레르기로 제외된 재료가 다른 사람의 `avoids` 라벨과 합산돼 "피해 주실 재료"로 나감 | `sourceTags ⊆ {'avoid'}` 인 라벨만 포함 — 알레르기·possible·식이 파생 라벨은 **라벨 전체 제외**(부분 합산 금지) · 테스트 MG-04-06 | 없음(차단됨) |
| R08-C | **인원수·공개 카드 수로 참석자 구조 추론** | "공개 명함 5장", "미확인 1명", "고수 3명" → 비공개·차단 참석자 수 추정 | 기본값 **숫자 0**: 공개 카드 수·인원수·미확인 인원수·항목별 인원수 모두 미포함 · 인원수 켜는 토글 UI 없음 | 없음(차단됨) |
| R08-D | **1인 모임(D1)에서 개인 취향 특정** | 공개 명함 1장이면 요약 전체가 한 사람의 선호·비선호 | 미리보기 모달에 내부 경고 `공개 명함이 1장이라 이 요약은 한 사람의 취향만 반영합니다.`(외부 요약에는 미포함, R08-02) · 알레르기 정보는 원래 미포함 | 1인 모임의 **선호·회피 라벨**은 여전히 그 사람의 취향을 나타냄 — 호스트가 보낼지 선택 |
| R08-E | **차단·동의 철회 전후 비교(differential)** | 알레르기 동의 철회나 차단 전후로 요약을 비교해 변화를 추론 | 알레르기 동의 철회 시 외부 요약 불변(MG-04-18) · 차단 시 해당 참석자 기여 0(MG-04-17) · 차단 관련 문구 0 | **추천 메뉴 집합**은 알레르기 보유 여부에 따라 달라질 수 있음(동의 철회 시 후보가 늘어남) — 소규모 모임에서 전후 요약을 모두 가진 사람은 추정 가능 |
| R08-F | **시점 차이(복사 시점 이후 변경)** | 요약을 받은 뒤 참석자가 카드를 바꿔도 외부 사본은 그대로 | 복사 직전 `cards_view` 재조회 → 재생성 → canonicalJSON signature 일치 시에만 복사 · 꼬리 고정 문구 "복사 시점 기준" | 이미 나간 사본은 철회 불가(RR-4) |

**결론**: 외부 요약은 ① 알레르기 항목·인원수·미확인 인원수 0 ② 모든 숫자 0 ③ 알레르기 파생 라벨 제외 ④ 추천 근거 인원수 0 의 화이트리스트로 제한된다. 남는 추론 채널은 **추천 메뉴 이름의 부재(R08-A)** 와 **알레르기 동의 상태 변화에 따른 추천 집합 변화(R08-E)** 이며, 이는 알레르기 안전(1인 알레르기 > 다수 선호)과 외부 전달 유용성 사이의 설계상 잔여 위험으로 문서화한다. 차기 개선 후보: (a) 공개 카드가 1~2장일 때 `추천 메뉴` 줄 기본 생략 옵션(별도 PO 승인), (b) 외부 공유용 동의 체계(별도 승인).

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
