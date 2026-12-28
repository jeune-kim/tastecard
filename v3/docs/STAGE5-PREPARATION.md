# TasteCard v3 — Stage 5 준비 문서 (Stage 4B.3 짚희 P0·P1 + 2차 검토 R-01~R-03 개정 반영)

- 작성: 2026-12-23 (픽희) · 브랜치 `feat/v3.0` · 기준 커밋 `7ad4c3b` 이후 개정 커밋
- 범위: 짚희 독립 리뷰 **P0-01 · P0-02 · P1-1..9** 및 2차 독립 검토 **R-01 · R-02 · R-03** 수정 결과와 Stage 5 실환경 검증 계획
- **이번 단계에서 실제 Supabase DB(`tastecard-seoul`, `tastecard-seoul-v3` 등)·`main`·`tastecard-preview`·`.github/workflows/ci.yml` 은 일절 변경하지 않았습니다.**

---

## 0. 한눈에

| 구분 | 내용 |
|---|---|
| SQL 초안(개정 3) | `migrations/v3.0/stage4b3_theme_color_draft.sql` — 참석자별 모임 명함 색(`cards.card_color`) · Archive `card.cardColor` 단일 출처 · CHECK 5 · RPC 2 · 함수 패치 14(v3 12 + v2.4 kick/leave) · 뷰 패치 · 권한 · **R-01 CHECK NULL 처리 · R-02 `p_expected_version` 필수 · R-03 잠금 순서 통일** |
| 롤백 | `migrations/v3.0/stage4b3_theme_color_rollback_draft.sql` |
| 영향 분석 | `migrations/v3.0/stage4b3-impact-analysis.md` (개정 3) |
| CI 제안 | `v3/docs/V3-CI-PLAN.md` (워크플로 미수정) |
| 로컬 검증(개정 3) | PGlite 마이그레이션 **116/116** · 로컬 PostgreSQL 동시성 **40/40**(4회 반복) · UI **214/214** · 어댑터 **58/58** · host bridge 25/25 · storage OTP 20/20 · v3 SQL **200/200** · stage3 SQL **328/328** · 기존 동시성 **55/55** · v2.4 e2e **370/370** · v2.4 SQL **296/296** |
| 기존 기대값 변경 | SQL **1건**+픽스처 1건(§A) |
| 신규 테스트 | 어댑터 13 · UI 26+ · 마이그레이션 116 · 동시성 40 · SQL 초안 적용 확인 2 (§B) |

### 개정 3 (§R) — R-01 · R-02 · R-03 요약
| 항목 | 수정 | 검증 |
|---|---|---|
| **R-01** Archive CHECK SQL NULL 처리 | `card->>'cardColor' IS NOT NULL` 명시 + `jsonb_typeof(card)='object'` + `jsonb_typeof(card->'cardColor')='string'` + `(card->'cardColor') is not null`. 비객체 card 의 preserved 레거시 행은 백필에서 `not_consented` + payload NULL. | PGlite M2-13..15(백필 호환 · CHECK 정의) · M9-1..9(직접 INSERT/UPDATE 15종 23514 거부 · 유효값 통과 · 3상태 NULL 강제 유지) |
| **R-02** `p_expected_version` 필수화 | 두 RPC 모두 NULL/생략 → `22023 version_required`, 음수 → `22023 invalid_input`. 시그니처 `(text,integer)`·`(uuid,text,integer)`·`default null` 유지(PostgREST named-arg 호환), 기본값 NULL 을 “검사 생략”으로 쓰지 않음. 어댑터·목업·UI 계약 모두 숫자 expectedVersion 필수. | PGlite M10-1..13 · PostgreSQL R5-1..3 · 어댑터 R-02 1건 · UI J26 · R3/R4 동시 편집 회귀 |
| **R-03** 모임 상태 경쟁 · 잠금 순서 | `set_my_gathering_card_color` 를 `gatherings(FOR UPDATE) → gathering_members(FOR UPDATE) → cards(FOR UPDATE)` 순서로 바꿔 검사를 모두 잠금 뒤에 수행. `tastecard_kick_member` · `tastecard_leave_gathering` 도 멤버십 행을 카드보다 먼저 잠그도록 패치. | PostgreSQL R6-C/D/K/L/E 1~4(무작위 3회+blocker 직렬화 1회 × 5모드) · R6-Z1(교착 0) · Z2(권한 우회 0) · Z3(정적 잠금 순서) — 4회 반복 통과 |

---

## A. 기존 SQL 테스트 기대값 변경 (genuine diff · 최소)

| # | 스위트 · 테스트 이름 | 이전 | 새 | 왜 (승인된 Stage 4B.3 개정 스펙) |
|---|---|---|---|---|
| A-1 | `tests/sql/run_v3_stage3_tests.py` — **"17 모임 목록 DTO 에 카드·연락처·알레르기·차단 표시 키가 없다(차단 사실 미노출)"** | `tastecard_v3_list_gatherings` 항목의 정확한 키 집합 9개 | 같은 키 + **`myCardColor`, `myCardColorVersion`** (11개) | **P0-01**: 모임 명함 색은 호출자 자신의 카드 행(`cards.card_color` / `card_color_version`)에서만 읽어 `myCardColor`·`myCardColorVersion` 으로 실어 보냅니다(이전 초안의 `roomCardColor` 는 폐기). 차단 상대 정보·카드 내용·연락처·알레르기는 여전히 없음. |
| A-2 | `tests/sql/run_v3_stage3_tests.py` — **"9. Block 강화" 픽스처**(직접 `insert into archive_entries … 'preserved'` 2행) | `card = '{"nameKo":"가상테스터B"}'` (cardColor 없음) | `card = '{"nameKo":"가상테스터B","cardColor":"Rose"}'` · `'{"nameKo":"가상테스터A","cardColor":"Navy"}'` | **R-01**: 강화된 `archive_entries_card_color_valid_check` 는 preserved 행의 `card->>'cardColor'` 가 유효한 문자열이어야 합니다. 기존 픽스처의 preserved 카드에는 cardColor 가 없어 새 CHECK 에 걸렸므로(2 FAIL) 카드 스냅샷에 유효한 색을 넣었습니다. 기대값(테스트 이름·단언)은 그대로입니다. |

**기대값을 바꾸지 않은 것(확인)**:
- `run_v3_sql_tests.py` 199개 체크 — 전부 기대값 그대로 통과(초안 적용 후에도). 추가된 1개는 새 초안 적용 확인 체크(§B 참조).
- `run_v3_stage3_tests.py` 나머지 326개 체크 — 그대로 통과. minimal 뷰 5필드 정확 비교, 요청 단계 키, 이름 검색 5필드, 프로필 전체 키 비교 등 **모두 통과** — P1-1 로 최소 뷰에 `cardColor` 가 생기지 않았으며 `get_my_profile`/`following` 만 추가 키가 생깁니다.
- `run_sql_tests.py` (v2.4) 296개 — 무변경 통과(초안은 v2.4 스위트에 적용되지 않음).
- 테스트 기대값을 약하게 하거나 skip 한 곳은 없습니다.

---

## B. Stage 4B.3 P0/P1 을 위해 새로 추가한 테스트

### B-1. `tests/v3/adapter_cases.js` — Stage 4B.3 계약 13건 (전체 58 = 45 + 13)

| # | 테스트 이름 | 확인 내용 |
|---|---|---|
| 1 | Stage 4B.3: normalizeCardColor — 프리셋 9종과 #RRGGBB 만 허용(대문자 정규화) | 프리셋/HEX 정규화·거부 |
| 2 | Stage 4B.3: profile.setCardColor — 프리셋/HEX 를 RPC 인자로 보낸다(기대 버전 포함) | `p_expected_version: <숫자>` 전송(개정 3: R-02 로 expectedVersion 필수화, 기존 null 전송 기대값 갱신) |
| 3 | Stage 4B.3 (P1-3): profile.setCardColor — 오래된 버전은 version_conflict + serverVersion·serverCard | 충돌 details |
| 4 | Stage 4B.3: profile.setCardColor — 잘못된 값은 RPC 없이 invalid_input | `''`·공백·숫자·객체·배열 포함 |
| 5 | Stage 4B.3: profile.save — card.cardColor 도 같은 규칙으로 검증·정규화 | HEX 정규화 · `''` invalid · null/undefined 변경 없음 |
| 6 | Stage 4B.3 (P1-2): profile.save ↔ profile.setCardColor 검증 규칙이 동일하다 | 7개 잘못된 값 대조 + 정규화 대조 |
| 7 | Stage 4B.3: profile.get — 서버 명함 컬러를 cardColor 로 넘긴다(없으면 null) | DTO |
| 8 | Stage 4B.3 (P0-01): gatherings.setMyCardColor — 내 모임 명함 색만 RPC 로 보낸다(대상 인자 없음) | 인자 3개 · `setRoomCardColor` 부재 |
| 9 | Stage 4B.3 (P0-01 · P1-3): gatherings.setMyCardColor — 오래된 버전은 version_conflict + serverCardColor | 충돌 details |
| 10 | Stage 4B.3 (P0-01): gatherings.list — 호출자 기준 myCardColor·myCardColorVersion 을 그대로 넘긴다 | 누락 시 null · roomCardColor 없음 |
| 11 | Stage 4B.3 (P0-01): gatherings.myCard — cardColor·version(card_color_version) 을 정규화해 넘긴다 | cardColor·version 정규화 |
| 12 | Stage 4B.3 (P1-1): adapter 는 최소 공개 프로필 응답에 cardColor 를 끼워 넣지 않는다 | `people.get` minimal |
| 13 | **Stage 4B.3 (R-02): profile.setCardColor · gatherings.setMyCardColor — expectedVersion 은 필수(없으면 RPC 없이 version_required)** | 누락·null·문자열 → `version_required`(retryable false) · 음수 → `invalid_input` · RPC 호출 0 · 0 은 유효 숫자로 서버에 전달 |

기존 어댑터 테스트 중 "gatherings.list — 모임 목록 항목의 정확한 키 집합" 1건은 어댑터가 `myCardColor`·`myCardColorVersion` 을 보장하므로 키 목록을 갱신했습니다(§A-1 과 같은 이유 — 이것은 SQL 이 아닌 어댑터 테스트).

### B-2. `tests/v3/stage4b3_ui_browser.py` — UI 회귀 214 checks (초판 188 → 213 → 개정 3 214)

- **J 섹션 재작성 (36 checks · J1~J25 + 세부)**: 참석자별 모임 명함 색 소유권
  - J1~J11: 내 모임 목록 `내 모임 명함 색` 칩 · 모임 생성 → 현재 개인 컬러(Burgundy) 상속(myCardColor·myCardColorVersion·roomCardColor 없음) · 초대 코드 읽기 전용/복사 · 개인 컬러 변경(Forest Green) 후에도 모임 명함 색 불변
  - J11b·J12·J13: 모든 참석자 9종 스와치(`[data-action="my-room-color"]`) · Sage 변경 · `내 모임 명함 색: Sage` 라벨 · 토스트 · 캐시 키 `a::<slug>`
  - J13a~J13c: 시드 모임 참석자별 색(a Ivory · b Navy · c Sage) · a 변경 후 b/c 불변
  - J14~J15: 새로고침 후 모임 색·개인 색 유지(목업 캐시 복원)
  - J16~J16c: 자유 색 picker `#1B2430` · HEX 텍스트 `#aabbcc`→`#AABBCC` · `Custom (#RRGGBB)` 라벨 · 프리셋 ✓ 해제 · 잘못된 `#12345` 오류·색 유지
  - J17~J20b: 초대 코드 참여 오류/성공 · 참여자 a 가 참여 시점 개인 컬러(Forest Green) 상속 · **guest 도 편집 가능**(`주최자만` 없음) · a Navy 변경 후에도 호스트 c Sage 불변
  - J21: 같은 사용자 a 가 모임1 `#AABBCC` · 모임2 Navy — 같은 사용자의 다른 모임 간 독립
  - J22~J22c: 호스트 c 시점 자기 Sage · a Navy · 호스트가 자기 색만 Rose 로 변경 → guest a Navy 불변
  - J23~J24b: `roomPerson` 다른 참석자(b)는 편집기 없음·안내문 / 자기 카드(a)는 편집기·Sand 변경
  - J25: 목업 낙관적 동시성 — 오래된 기대 버전 `version_conflict`·색 불변·올바른 버전 +1
  - **J26 (R-02 목업)**: `demoRoom.setMyCardColor`·`profile.setCardColor` expectedVersion 누락/null → `version_required`, 음수 → `invalid_input`, 색·버전 불변 (UI 가 항상 숫자 expectedVersion 을 보내야 기존 J11~J24b 클릭이 통과하는 것도 함께 확인됨)
- **H2b (1 check)**: 공유 미리보기 자유 입력란 민감정보 주의 문구(`data-share-free-text-notice`, "자유 입력"·"민감"·"Dining Note") — P1-8
- **M 섹션 (5 checks · M1~M5)**: `db.__mock` 없는 서버 어댑터 주입 시
  - hydrate 에서 localStorage 캐시로 `setCardColor`/`setMyCardColor` 를 부르지 않음 · `flags.cardColorSource==='server'`
  - 개인 명함 색은 캐시 Burgundy 가 아니라 서버 DTO Forest Green · 모임 색도 캐시 Rose 가 아니라 서버 DTO Sage
  - `appTheme` 은 서버 모드에서도 로컬 Obsidian 적용 · 서버 DTO/호출에 `appTheme` 없음 — P1-4 · P1-5
- **N 섹션 (4 checks · N1~N4)**: 목업 Archive 파기 정합성 — P0-02
  - N1 preserved 스냅샷은 `card.cardColor` 하나만(최상위 `cardColor` 중복 없음)
  - N2 동의 철회 → `revoked` · `card=null` · `cardColor` 없음 · `displayName=null`
  - N3 명함 삭제(`profile.deleteAll`) → `purged` · `card=null` · 색 없음
  - N4 차단 → Archive 행 삭제

### B-3. `tests/sql/run_v3_stage4b3_migration_tests.py` — 마이그레이션 초안 검증 116 checks (PGlite · 신규 · 개정 3 116)

| 섹션 | 체크 수 | 내용 |
|---|---|---|
| 0 적용 전 지문 | 4 | 부트 · 초안/롤백 파일 · card_color 컬럼·신규 함수 부재 확인 |
| 1 트랜잭션 실행 | 6 | `BEGIN → draft → 컬럼 확인 → ROLLBACK` 시 원자적으로 사라짐 · 지문 동일 |
| 2 백필 | 15 | 레거시 프로필 4행(obsidian/ivory/이상 theme/obsidian) · 카드 5행(주인 상속·익명 Ivory) · Archive 14행(theme 유도·잘못된 값 대체·소문자 HEX 대문자화·revoked/not_consented 잔여 payload NULL 정리·card 없는 preserved→not_consented · **[R-01] cardColor JSON null/숫자/객체 → theme 유도 · preserved 인데 card 가 배열/문자열/숫자 → not_consented + payload NULL · CHECK 정의에 IS NOT NULL·jsonb_typeof 포함**) · Archive 에 별도 card_color 컬럼 없음 · gatherings.room_card_color/트리거 없음 · 새 INSERT 트리거 상속 |
| 3 정규화·계약 | 15 | 기본 Ivory · version · burgundy→Burgundy · HEX 대문자 · save↔set_card_color DTO 키 완전 일치·version 필드 · 프리셋 정규화(navy·forest_green) · 잘못된 값 8종 `22023 invalid_input`(save·set 동일) · `''` invalid · 낙관적 버전 충돌(`version_conflict`·`serverVersion`·`serverCard`)·색 불변 · save 에서 cardColor 생략/null 유지 · get_my_profile cardColor·version |
| 4 P1-1 최소 뷰 | 8 | minimal 5필드·`cardColor` 없음 · pending_out/in request_stage `cardColor`·card 없음 · 이름 검색 5필드·`cardColor` 없음 · following 만 `cardColor`(Rose)/`card.cardColor` · list_following · 차단 not_found · `card_json(false)` 에 cardColor 없음 / `(true)` 에 있음 |
| 5 P0-01 소유권 | 24 | H(Burgundy)·G(Sage)·익명 A(Ivory) 상속 · 개인 색 변경 후 모임 색 불변 · 같은 사람의 모임1/모임2 독립 · 익명 A 가 자기 모임 색 변경(rose→Rose · version 2) · 남의 카드 불변 · G HEX·버전 충돌·성공 · **호스트가 불러도 자기 카드만 변경** · authenticated 직접 UPDATE 권한 거부 · 비멤버 42501 not_member · 카드 없는 멤버 not_found · 잘못된 값 invalid_input · 닫힘 gathering_closed · 익명 get_my_gathering_card · list_gatherings 호출자별 myCardColor · 신규 함수 4개 SECURITY DEFINER + `search_path=public, pg_temp` · 권한(authenticated 만 / 내부 회수) · RPC 인자에 대상 없음 |
| 6 P0-02 Archive | 11 | 언팔로우 preserved·cardColor Rose 고정 · 원 주인 색 변경 후 불변 · (a) 철회 revoked·card null·이름/핸들 null·get_archive cardStatus/card null · CHECK 3종 위반 23514 · (b) 명함 삭제 purged·card null · (c) 차단 양방향 행 삭제 |
| 7 멱등성 | 3 | 두 번째 적용 오류 없음 · 스키마 지문 동일 · 데이터(컬러·버전) 불변 |
| 8 롤백 | 8 | 롤백 실행 오류 없음 · 컬럼/제약/트리거/뷰 지문 완전 일치 · public 전 함수 정의 해시 일치(패치 14개 원복 · 신규 4개 제거) · 함수 실행 권한 지문 일치 · 테이블 권한 일치 · 신규 함수 잔존 0 · 재적용 라운드트립 성공 |
| **9 [R-01] Archive CHECK NULL·타입 강제** | **9** | 유효 프리셋/소문자 HEX INSERT·UPDATE 통과 · preserved 상태에서 직접 UPDATE 15종 전부 23514(카드Color 키 누락·JSON null·숫자/불리언/배열/객체·잘못된 HEX #12345/#GGGGGG/red/''·card 배열/문자열/숫자/불리언/JSON null) · 직접 INSERT 도 같은 15종 23514 · 거부 뒤 원래 행 불변 · 거부된 INSERT 행 0 · not_consented/revoked/purged 3상태에서 card·handle·name_ko·name_en·card_updated_at 하나라도 남기면 23514 (NULL 강제 유지) |
| **10 [R-02] p_expected_version 필수** | **13** | 개인: NULL·생략 → 22023 version_required · 음수 → invalid_input · 불일치 → version_conflict · 모두 DB 불변 · 모임: NULL·생략·음수·불일치 → 거절·DB 불변 · 익명 게스트 생략도 version_required · 올바른 버전 성공 · 시그니처(정체성 인자) 불변·default null 유지 |

### B-4. `tests/concurrency/run_v3_stage4b3_concurrency_tests.py` — 실제 PostgreSQL 동시성 40 checks (신규 · 개정 3 40)

| # | 체크 | 내용 |
|---|---|---|
| R1-1 | 12회 동시 실행 오류 없음 | `unfollow(U1→U2)` ↔ `set_archive_consent(false)` (U2) |
| R1-2 | 철회 ↔ 스냅샷 경쟁 후 preserved(색 포함) 누출 0 | 12회 모두 최종 `revoked`/`not_consented` + card null |
| R1-3 | 마지막 회차 Archive 행 card·color 없음 | — |
| R2-1 | 6회 동시 실행 오류(교착) 없음 | `unfollow` ↔ `delete_my_profile` — **교착 발견 → `unfollow`/`remove_follower` 잠금 순서 패치 후 0건** |
| R2-2 | 명함 삭제 ↔ 스냅샷 경쟁 후 card·cardColor 잔존 0 | 6회 모두 purged/not_consented + card null |
| R3-1 | 개인 명함 컬러 동시 편집 5회 — 하나만 성공·하나는 version_conflict | 같은 expected_version 으로 Navy/Sage |
| R3-2 | 성공 5회가 version 을 정확히 5만큼 증가 | — |
| R4-1 | 카드 저장 시 각자 개인 컬러 상속 | U3=현재 개인 색 · U4=Sage |
| R4-2 | get_my_gathering_card cardColor·version | — |
| R4-3 | 같은 사용자의 모임 컬러 동시 편집 — 하나만 성공·하나는 version_conflict | — |
| R4-4 | 최종 색·버전이 성공한 쪽과 일치(version +1) | — |
| R4-5 | 호스트·게스트가 각자 자기 모임 명함 색 동시 변경 — 둘 다 성공 | U3 Lavender · U4 `#1B2430` |
| R4-6 | 호스트도 게스트의 `cards` 행 직접 UPDATE 불가 | permission denied |
| R4-7 | 직접 UPDATE 시도 뒤 게스트 색 유지 | — |
| **R5-1** | **[R-02]** set_card_color 생략/NULL → 22023 version_required · 음수 → invalid_input · DB 불변 | 실제 PG 세션 |
| **R5-2** | **[R-02]** set_my_gathering_card_color 생략/NULL → version_required · 음수 → invalid_input · DB 불변 | — |
| **R5-3** | **[R-02]** 올바른 p_expected_version 이면 성공 · version +1 · 색 반영 | — |
| **R6-C/D/K/L/E-1** | **[R-03]** close·delete·kick·leave·expire ↔ set_my 무작위 경쟁 3회 — 예상 밖 오류·교착 없음 (모드별 1 check × 5) | 권한 상실이 먼저면 색 변경은 각각 gathering_closed / not_found / not_member / not_member / gathering_expired 로 거부 |
| **R6-C/D/K/L/E-2** | **[R-03]** 권한 상실이 먼저 커밋된 뒤 색 변경 성공 0 — `_tc_race_log` 마커 순서로 관찰 (× 5) | 관찰 순서 예: `['p','p','p']`, kick 1회 `'cp'`(색 먼저 → 권한 상실 나중) |
| **R6-C/D/K/L/E-3** | **[R-03]** 권한 상실 확정 뒤 새 세션 set_my 재시도는 모두 거부 · 카드 불변 (× 5) | — |
| **R6-C/D/K/L/E-4** | **[R-03]** blocker 직렬화: 카드 행 잠금을 잡아 색 트랜잭션을 cards 단계에서 멈춰 두면, 권한 상실 트랜잭션은 gatherings 행 잠금에 막혀 커밋하지 못하고(pg_stat_activity Lock wait 2), 풀면 `['color','perm']` 순서로 커밋 · 이후 재시도 거부 (× 5) | 기존 코드였다면 권한 상실이 먼저 커밋되어 색 변경이 뒤늦게 성공하는 인터리빙 |
| **R6-Z1** | 전체 경쟁(무작위 15 + 직렬화 5) 교착(40P01)·잠금 타임아웃(55P03) 0 | 4회 반복 실행 모두 통과 |
| **R6-Z2** | 전체 경쟁 권한 우회(권한 상실 커밋 뒤 색 변경 성공) 0 | — |
| **R6-Z3** | 정적 잠금 순서: set_my(gatherings→members→cards FOR UPDATE) · kick · leave(멤버십 먼저) 모두 통일 | pg_get_functiondef 검사 |

### B-5. 기존 v3 SQL 스위트에 추가한 초안 적용 확인 (2 checks)

| 스위트 | 체크 이름 | 내용 |
|---|---|---|
| `tests/sql/run_v3_sql_tests.py` | Stage 4B.3 초안 SQL 이 v3 스키마 위에 오류 없이 적용된다 | 부트·멱등 재실행 뒤 개정 초안 적용(이후 199 체크 그대로) |
| `tests/sql/run_v3_stage3_tests.py` | Stage 4B.3 초안 SQL 이 v3 스키마 위에 오류 없이 적용된다 | 같은 방식(이후 327 체크 중 §A-1 만 기대값 갱신) |

### B-6. 어댑터 테스트 1건 갱신 (SQL 아님)

- `tests/v3/adapter_cases.js` — `gatherings.list` 정확한 키 집합 단언: 9키 → **11키**(`myCardColor`,`myCardColorVersion` 추가). §A-1 과 같은 개정 사유.

---

## C. 개정 SQL 초안 요약 (검토용)

- **P0-01**: `cards.card_color` (+ `card_color_version`) · BEFORE INSERT `tastecard_v3_cards_card_color_default`(주인 `profile_cards.card_color` 상속, 없으면 Ivory) · `tastecard_v3_set_my_gathering_card_color(p_gathering, p_card_color, p_expected_version)` — `require_uid`(익명 허용) · active 멤버십 · `owner_id=auth.uid()` 행만 FOR UPDATE. **이전 초안의 `gatherings.room_card_color`·`tastecard_v3_set_room_card_color`·모임 상속 트리거는 DROP IF EXISTS 로 잔재 정리.**
- **P0-02**: `archive_entries.card->>'cardColor'` 단일 출처(별도 컬럼 없음) · CHECK `archive_entries_card_color_valid_check` · `archive_entries_purged_payload_check` · `archive_from_relationship`/`set_archive_consent`/`delete_my_profile` 본문 패치 · `unfollow`/`remove_follower` 잠금 순서 패치 · 차단은 기존 `block_user` 가 양방향 Archive 행 삭제(변경 없음, 검증은 M6-11·N4).
- **P1-1**: `card_json(uuid, false)` 에 `cardColor` 없음 · `get_shared_profile` minimal/request_stage 키 없음 · 검색·차단 없음.
- **P1-2/P1-3**: `normalize_card_color` 공용 · `save_profile_card`↔`set_card_color` 동일 DTO·version · `p_expected_version` → `version_conflict` + `serverVersion` + `serverCard|serverCardColor`.
- **P1-4**: `app.js` `isMock = db.__mock === true` 일 때만 hydrate 캐시 복원 · `flags.cardColorSource` · 기본 어댑터 `MemoryAdapter.create()` 가 `{adapter, __mock:true}` 반환.
- **P1-5**: `appTheme` 은 localStorage 만(변경 없음, M4·M5 + B7 로 확인).
- **P1-6**: 모든 패치·신규 함수 SECURITY DEFINER + `set search_path = public, pg_temp` · PUBLIC/anon 회수 · authenticated 명시 GRANT · `cards`/`profile_cards`/`archive_entries`/`cards_view` SELECT 외 권한 회수.
- **P1-7**: PGlite 116 · PostgreSQL 동시성 40 · 롤백 지문 일치.
- **P1-8**: `navigation-shell.js` 공유 미리보기 `data-share-free-text-notice` 문구. `share-png.js` `PUBLIC_FIELDS` 는 알레르기·연락처 계속 제외(변경 없음).
- **P1-9**: `v3/docs/V3-CI-PLAN.md`.
- **R-01**: `archive_entries_card_color_valid_check` — `card is not null` · `jsonb_typeof(card)='object'` · `(card->'cardColor') is not null` · `jsonb_typeof(card->'cardColor')='string'` · `(card->>'cardColor') is not null` · 프리셋 9종 또는 6자리 HEX. 비객체 card 의 preserved 레거시 행은 백필에서 `not_consented` + payload NULL.
- **R-02**: `tastecard_v3_set_card_color` · `tastecard_v3_set_my_gathering_card_color` — `p_expected_version` NULL(생략 포함) → `22023 version_required`, 음수 → `22023 invalid_input`. **시그니처 `(text,integer)`/`(uuid,text,integer)` 와 `default null` 은 유지**(PostgREST named-arg 호환·기존 GRANT 유지)하되 NULL 을 “검사 생략”으로 쓰지 않음. `v3/store-v3.js`(숫자 expectedVersion 필수 · `version_required` 코드) · `v3/mock/memory-adapter.js` · `v3/app.js` · `v3/ui/room-view.js` 동일 계약.
- **R-03**: `set_my_gathering_card_color` 잠금 순서 `gatherings(FOR UPDATE) → gathering_members(FOR UPDATE) → cards(FOR UPDATE)` — 상태·만료·멤버십·카드 검사를 모두 잠금 뒤 수행. `tastecard_kick_member` · `tastecard_leave_gathering` 도 멤버십 행을 카드보다 먼저 `FOR UPDATE` 잠금(동작·반환 불변) — 롤백이 원래 정의 복원(패치 함수 14개). 동시성 40 checks · 4회 반복 통과.

---

## D. Stage 5 실환경 검증 계획 (초안 → 테스트 프로젝트 적용 · 실제 트래픽 없음)

### D-0. 환경·안전
- **절대 금지**: 운영 `tastecard-seoul`(v2.4) · `tastecard-seoul-v3` 에서 바로 실행하거나 실사용자 데이터를 넣지 않습니다.
- **v3 전용 테스트 환경**: 전용 **테스트** Supabase 프로젝트(별도 ref — 예: `tastecard-v3-stage5-qa`, `ap-northeast-2`) + 합성 테스트 계정만 사용(예: `qa-*@example.invalid` 수신 가능한 테스트 메일함 · 가상 이름). 같은 테스트 프로젝트에 v2.4 베이스라인 + v3 스키마를 부트스트랩해 둡니다.
- **백업**: 적용 전 스키마 덤프(`pg_dump --schema-only`) + 데이터 스냅샷(테스트 프로젝트는 빈 DB 권장)을 보관하고, 스키마 지문(함수 정의 해시·컬럼·제약·트리거·뷰·권한)을 기록해 둔 뒤 롤백 뒤 지문과 대조합니다.
- **드라이런**: `stage4b3_theme_color_draft.sql` 을 **트랜잭션으로 드라이런**(BEGIN → 실행 → 검증 SQL → ROLLBACK) 후 실제 적용 → 검증 SQL(초안 §10) 결과 기록 → 멱등 재실행(두 번째 적용 성공 · 스키마 지문 동일) → **롤백 라운드트립**(`stage4b3_theme_color_rollback_draft.sql` 실행 → 적용 전 지문과 완전 일치 → 재적용 성공).
- v2.4 스키마(`supabase_schema.sql`) + v3(`schema_v3.sql`) 순서로 부트스트랩된 프로젝트에만 적용.

### D-1. 실제 이메일 6자리 OTP 가입·로그인
1. 테스트 메일함으로 `signInWithOtp` 요청 → 6자리 코드 도착 시간·형식(6 digits)·만료 확인.
2. 잘못된 코드 / 만료 코드 / 재전송 쿨다운 / 시도 횟수 제한 오류 매핑 확인.
3. 로그인 후 `profile.save` 최초 생성(`p_adult_confirmed:true`) → version 1 · cardColor Ivory.
4. 새로고침·새 탭·다른 기기에서 세션 유지, 로그아웃 후 재로그인.
5. **익명 게스트 경로**: 익명 세션(정식 계정 없음)으로 모임 초대 링크 참여 → 카드 저장 → `set_my_gathering_card_color` 성공 → `get_my_gathering_card` 로 자기 색/버전 확인 → **정식 계정 가입 없이** 가능한지 · 다른 사용자 카드에는 접근 불가(not_member) 확인.

### D-2. 멀티유저 RLS / 소유권 / 익명 모임 매트릭스
| 시나리오 | 기대 |
|---|---|
| H(호스트) · G(정식 참석자) · A(익명 참석자) 각자 카드 저장 | 각자 **그 시점 개인 컬러** 상속, 값 다름 |
| A(익명) `set_my_gathering_card_color` 자기 카드 | 성공 · version+1 · 카드 색만 변경 |
| H 가 자신의 RPC 호출 | H 카드만 변경, G/A 불변 |
| H(또는 누구든)가 G 카드 색을 바꾸려 시도 | API 인자 없음 · `cards` 직접 UPDATE 는 permission denied · `cards_view` 도 read-only |
| 비멤버 N 이 RPC 호출 | 42501 `not_member` |
| 활성 멤버지만 그 모임 카드 미저장 | `P0001 not_found` |
| 종료/만료 모임 | `gathering_closed` / `gathering_expired` |
| 개인 컬러 변경 후 모임 카드 | 불변 |
| 같은 사용자가 모임 1·2 에서 다른 색 | 각각 독립 유지 |
| `tastecard_v3_get_shared_profile` minimal/pending/검색/차단 | 응답 JSON 문자열에 `cardColor` 없음 · 승인된 following 만 `cardColor`/`card.cardColor` |
| `tastecard_v3_list_following` · `get_my_profile` | cardColor 표시 · version 일치 |
| `tastecard_v3_list_gatherings` | 항목 `myCardColor`·`myCardColorVersion` 이 호출자별로 다름 · union/roomCardColor 없음 |
| 버전 충돌(개인·모임) | 오래된 expected_version → `version_conflict` + serverVersion (+serverCard/serverCardColor) · DB 불변 |
| **R-02** 버전 누락/NULL/음수 | 두 RPC 모두 `22023 version_required` / `invalid_input` · DB 불변 · PostgREST 가 함수를 찾지 못하는 오류가 아니라 명확한 도메인 오류인지 확인 |
| **R-03** 권한 상실(종료·삭제·강제퇴장·탈퇴·만료) 뒤 set_my | 언제나 거부(gathering_closed / not_found / not_member / not_member / gathering_expired) · 카드 불변 |
| 잘못된 컬러(`red`, `#123`, `''`, 스크립트) | `22023 invalid_input` |
| anon role 로 공개 RPC 직접 호출 | 권한 거부(회수 확인) · 내부 헬퍼는 authenticated 도 거부 |

### D-3. Archive 파기 3경로 (실환경)
1. consent ON → 팔로우/언팔로우 → `archive_entries.card->>'cardColor'` = 시점 색 · `archive_entries.card_color` 컬럼 부재 확인 · 보존 Snapshot 이후 원 주인 색 변경에도 불변.
2. **(a) 동의 철회**: `set_archive_consent(false)` → 모든 내 스냅샷 `card_status='revoked'` · `card IS NULL` · `card->>'cardColor'` 없음 · 이름/핸들 NULL.
3. **(b) 명함 삭제**: `delete_my_profile(true)` → 내 스냅샷 `card_status='purged'` · `card IS NULL`.
4. **(c) 차단**: `block_user` → 양방향 Archive 행 삭제.
5. CHECK 강제(**R-01 개정**): SQL 로 보존 아닌 행에 card/cardColor 넣기 → 23514 · preserved 에 잘못된 cardColor → 23514 · **preserved 에 cardColor 키 누락·JSON null·숫자/불리언/배열/객체·비객체 card(배열/문자열/숫자/불리언/JSON null)를 직접 INSERT/UPDATE → 모두 23514**. 유효한 프리셋·6자리 HEX 는 통과.
6. 동시성(선택): 테스트 프로젝트에서 두 세션으로 `unfollow ↔ set_archive_consent(false)` · `unfollow ↔ delete_my_profile` 반복 → preserved 누출 0 · 교착 0. **R-03**: 모임 종료·삭제·강제퇴장·탈퇴·만료 ↔ `set_my_gathering_card_color` 반복 → 교착 0 · 권한 우회 0.
7. 롤백 스크립트 실행 → 적용 전 스키마 지문과 일치 확인(테스트 프로젝트에서만) · 재적용 라운드트립.

### D-4. Realtime 동기화 + DELETE 노출 주의
- 구독: `profile_cards`(팔로워 화면 색 갱신), `cards`(같은 모임 참석자 화면 색 갱신), `archive_entries`(Archive 목록).
- **교차 확인**: 기기 A 에서 개인 색 변경 → 기기 B(같은 사용자 다른 기기) 와 승인된 팔로워 화면이 재조회/Realtime 으로 새 색 표시. 모임 카드 색 변경 → 같은 모임의 다른 참석자 화면 갱신, 다른 모임·개인 색은 불변.
- **DELETE 노출 주의**: Realtime `DELETE` 이벤트는 기본적으로 **이전 레코드 전체가 아니라 primary key(및 REPLICA IDENTITY 에 정의된 컬럼)만** 실립니다. `archive_entries` 를 차단·명함 삭제로 지울 때 이벤트 페이로드에 `owner_id`/`subject_id` 같은 식별자가 실릴 수 있다는 점을 문서화하고, 클라이언트는 DELETE 이벤트의 내용에 의존하지 말고 **재조회(refetch)** 로만 목록을 갱신하도록 확인합니다. RLS 로 구독 권한이 제한되는지(비소유자에게 DELETE 이벤트가 가지 않는지) 테스트 프로젝트에서 확인. `archive_entries.card`(색·payload)가 DELETE 페이로드에 실리지 않는지도 확인.
- Realtime 연결 끊김 후 재연결 시 재조회로 최신 DTO 를 덮어쓰는지, **localStorage 캐시가 서버 DTO 를 다시 덮어쓰지 않는지** 확인(P1-4).
- **권한 철회와 Realtime**: 강제퇴장·탈퇴·차단·모임 종료/만료·명함 색인 재설정 직후 구독자 화면이 **이전 민감정보·색을 재조회 없이 캐시로 계속 보여 주지 않는지** 확인합니다. 특히 `cards` 색 변경 이벤트는 같은 모임 참석자에게만 가야 하고, 권한 상실 후의 이벤트는 재조회(refetch)에서 거부(not_member/not_found/gathering_closed/gathering_expired)돼야 합니다. Realtime payload 에 연락처·알레르기·card 내용이 싣지 않는지(테이블·작업·id 만) 확인.

### D-5. 교차 기기 카드 컬러 동기화
- iPhone Safari + iPad Safari(또는 데스크톱) 같은 계정 로그인.
- 기기 1: 명함 컬러 변경 → 서버 `profile_cards.card_color` · `version` 증가 → 기기 2 화면(새로고침·Realtime·포커스 복귀) 반영.
- 기기 1: 모임방에서 내 모임 명함 색 변경 → 기기 2 같은 모임방 반영 · 다른 모임 색 불변 · 개인 색 불변.
- `appTheme` 은 기기별로 독립(기기 1 Obsidian, 기기 2 Deep Teal 유지) · 서버 응답에 `appTheme` 없음.
- localStorage 에 예전 색이 남아 있어도 서버 어댑터 모드에서는 서버 DTO 가 우선(캐시 복원 안 함).
- **R-02 교차기기**: 기기 2 에서 오래된 version 으로 색을 바꾸려 하면 `version_conflict`(serverVersion·serverCard/ serverCardColor) 로 거부되고 DB 불변 · 화면에 새 정보가 반영되는지 확인. expectedVersion 없는 호출은 어댑터/서버가 `version_required` 로 거부(오래된 캐시가 검사 없이 성공하지 않는지).

### D-6. iOS / iPadOS Safari 실기기 체크리스트 (Stage 4B.3 개정 항목 추가)
기존 [`STAGE4B3-IOS-SAFARI-CHECKLIST.md`](STAGE4B3-IOS-SAFARI-CHECKLIST.md) 에 더해 이번 개정에서 확인:
1. 모임방(`room`) — **모든 참석자**에게 9종 스와치 표시 · 호스트 전용 문구 없음 · `[data-action="my-room-color"]` 터치 후 라벨 `내 모임 명함 색: X` 갱신·토스트 (손가락으로 9개 각각).
2. 자유 색 — `<input type="color">` `#roomCustomColor` 가 iOS Safari 에서 색 선택기를 여는지 · HEX 텍스트 `#roomCustomHex` 입력 시 키보드·자동 대문자 변환 간섭 없는지 · `HEX 적용` 후 `Custom (#RRGGBB)` 라벨·프리셋 ✓ 해제·잘못된 `#12345` 오류 문구 표시.
3. `roomPerson` — 참석자 카드 탭 → 다른 사람 카드는 편집기 없음·안내문 표시 / 내 카드는 편집기·변경 동작.
4. 참석자별 색 — 같은 모임에서 a·b·c 카드 색이 각자 다르게 렌더링(카드 배경·글자 대비·구분선).
5. 공유 미리보기(`share`) — 자유 입력란 민감정보 주의 문구가 화면에서 잘리지 않고 보임 · PNG 저장(`a[download]` → 새 탭/공유 시트 동작 여전히 확인 필요).
6. 새로고침·탭 전환 뒤 색 유지(목업 캐시) · Safari 개인정보 보호 모드에서 localStorage 동작 확인.
7. 가로/세로 회전 · Dynamic Type(글자 크기 확대)에서 스와치·HEX 입력·오류 문구 겹침 없음.
8. **R-02**: 모임방 색 변경 후 다른 기기/탭에서 이미 바꿔 색이면 `version_conflict` 안내 토스트·새로고침 확인. 앱 전환·탭 전환(background→foreground) 중 예전 version 을 들고 있는 상태에서 저장 시도 → 거부·재조회.
9. 결과 회신 형식: 기기/OS/Safari 버전 · 항목별 OK/이상 있음 · 이상 있으면 스크린샷.

### D-7. v2.4 호환 확인 (v3 프로젝트만 · 운영 v2.4 미접촉)
- 이번 초안은 v3 전용 프로젝트에만 적용됩니다. `supabase_schema.sql`·`v3/schema_v3.sql`·v2.4 앱은 수정하지 않습니다.
- v3 테스트 프로젝트에서 v2.4 기능 회귀(초안 적용 후): `tastecard_save_card` INSERT 시 `card_color` BEFORE INSERT 트리거 상속 · `ON CONFLICT DO UPDATE` 가 기존 모임 명함 색을 덮지 않음 · `tastecard_kick_member`·`tastecard_leave_gathering` 응답 형태와 오류 코드가 기존과 같은지(멤버십 잠금만 보강) · v2.4 `cards_view` 조회에 추가 컬럼 무시.
- 로컬 회귀 결과: v2.4 SQL 296/296 · v2.4 e2e 370/370 그대로 통과.

### D-8. v3 CI 자동화
- 제안: `v3/docs/V3-CI-PLAN.md` (`v3-browser` · `v3-sql-pglite` · `v3-postgres-concurrency` · 선택 node job).
- 이번 범위에서 `.github/workflows/ci.yml` 은 수정하지 않았습니다. Stage 5 에서 v3 전용 테스트 환경 시크릿(테스트 프로젝트 ref/키)을 쓰는 job 을 별도 워크플로로 편성할지 결정합니다.

---

## E. 남은 위험 · 미확인

1. **실환경 미검증**: 실제 Supabase 테스트 프로젝트에서의 OTP·멀티유저·RLS·Realtime·교차기기·iOS Safari 는 아직 하지 않았습니다(Stage 5 §D).
2. **마이그레이션 미적용**: 초안은 로컬 PGlite(116) · 로컬 PostgreSQL 동시성(40 · 4회 반복) 으로만 검증. 실 적용 전 백업·드라이런 필요.
3. **PGlite CDN 의존**: SQL 테스트가 jsDelivr 에서 PGlite 를 내려받습니다(CI 제안에 명시).
4. **Node 러너 미실행**: 이 환경에 `node` 가 없어 `tests/v3/adapter.test.mjs` 미실행 — 같은 `adapter_cases.js` 58건을 Chromium 러너로 실행해 대체했습니다.
5. **CI 미수정**: `.github/workflows/ci.yml` 그대로 — `V3-CI-PLAN.md` 제안 반영은 별도 결정.
6. **실기기 Safari**: `STAGE4B3-IOS-SAFARI-CHECKLIST.md` + §D-6 은 가상테스터A 님·짚희 몫.
7. **목업 한계**: 메모리 목업은 새로고침 시 시드로 돌아가며 색·테마만 캐시로 복원. 프라이버시 설정·관계·모임 상태는 세션 내 저장 — 실서버에서 영속 확인(Stage 5).
8. **확장 후 기존 호출자**: `p_expected_version` 을 빼고 부르던 구형 호출자는 이제 `22023 version_required` 로 거절됩니다(의도된 동작 — R-02). v3 어댑터·목업·UI 는 전부 수정 완료 — 외부/구버전 클라이언트가 있으면 버전을 보내도록 배포 전 확인.
9. **R-03 테스트의 만료(expire)**: 운영에는 모임 만료를 전담하는 RPC 가 없고 `expires_at` 시각과 정리 RPC 로 구현됩니다. 동시성 테스트는 `gatherings.expires_at` 을 과거로 바꾸는 관리자 업데이트를 “만료 커밋”으로 모사하고, 같은 `gatherings` 행 잠금으로 직렬화됨을 확인했습니다(실환경은 Stage 5 에서 재확인).
