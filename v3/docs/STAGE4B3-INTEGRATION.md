# TasteCard v3 — Stage 4B.3 통합 리포트 (feat/v3.0)

- 작성: 2026-12-23 (픽희) · 브랜치 `feat/v3.0` (기준 `314014f`)
- 입력: 가상테스터A 님 승인 범위(18 라우트·19 화면 유지 + 4B.3 디자인 통합), `design-final/` 프로토타입(Stage 4B.3 `5a4ee66`), Stage 4A.7 프리뷰(`7e50046`), 통합 체크리스트(`handoffs/🎨-tastecard-stage-4b-3-배포-검증/stage4a7-to-4b3-integration-checklist.md`)
- 금지 사항 준수: `main` 병합·배포 없음 · 실제 Supabase DB(`tastecard-seoul`, `tastecard-seoul-v3`) 무변경 · 실명/실제 개인정보 없음(가상 이름만) · 실제 OTP·멀티유저 동기화·Realtime·실서버 권한은 Stage 5 · `jeune-kim/tastecard-preview` 무변경(읽기만)

---

> **개정 2 (2026-12-23 · 짚희 독립 리뷰 P0-01 · P0-02 · P1-1..9 반영)** — 이 문서의 초판 내용 중 아래는 개정으로 대체되었습니다. 전체 요약은 이 절과 [`migrations/v3.0/stage4b3-impact-analysis.md`](../../migrations/v3.0/stage4b3-impact-analysis.md) · [`STAGE5-PREPARATION.md`](STAGE5-PREPARATION.md) 를 우선하세요.
>
> - **모임 명함 컬러 소유권(P0-01)**: `gatherings.room_card_color`(모임 공용)·주최자 전용 변경은 폐기. 이제 **참석자 각자의 모임 명함 행(`cards.card_color`)이 자기 색을 소유**합니다. 호스트·게스트 모두 자기 모임 카드를 처음 만들 때 자기 개인 컬러를 상속하고, 이후 개인 컬러·다른 모임과 100% 독립. **호스트도 다른 참석자의 색을 바꿀 수 없습니다.** 익명 게스트도 `require_uid` 로 자기 모임 명함 색만 바꿀 수 있음. UI: `room`/`roomPerson` 의 호스트 전용 컨트롤 제거 → 모든 참석자가 각자 자기 모임 명함 색을 편집(`data-action="my-room-color"`). `gatherings.list` 항목은 `myCardColor`/`myCardColorVersion`(호출자 기준), `gatherings.setMyCardColor`.
> - **Archive 파기 정합성(P0-02)**: `archive_entries.card_color` 컬럼 폐기 → **`card` jsonb 안의 `cardColor` 단일 출처**. `preserved` 만 card·color 를 가지며(DB CHECK), `not_consented`·`revoked`·`purged` 는 card·이름·핸들 모두 NULL 강제. 동의 철회·명함 삭제·차단 3경로 모두 실제 함수 패치로 보장. `unfollow`/`remove_follower` 잠금 순서(쌍 잠금 → 명함 주인 잠금 → follows 삭제) 패치로 명함 삭제와의 교착 제거(로컬 PostgreSQL 경쟁 검증).
> - **P1-1**: 최소 공개 프로필(minimal·request_stage·검색·차단)에는 `cardColor` 키 없음(`card_json(p_full=false)` 포함). 승인된 팔로워(following)에만.
> - **P1-2/P1-3**: `profile.save` ↔ `set_card_color` 동일 검증·동일 반환 DTO(`card_json` + `ok`·`created`) · `p_expected_version` 낙관적 동시성(개인 `profile_cards.version`, 모임 `cards.card_color_version`), 오래된 버전은 `version_conflict` + `serverVersion`/`serverCard|serverCardColor`.
> - **P1-4/P1-5**: localStorage 카드 컬러 캐시 복원은 **목업(`__mock:true`)에서만**. 실제 서버 어댑터에서는 서버 DTO 가 단일 출처(`host.flags.cardColorSource = 'server'`). `appTheme` 은 늘 사용자 로컬 전용.
> - **P1-6**: 신규·패치 함수 전부 `SECURITY DEFINER` + `set search_path = public, pg_temp` + PUBLIC/anon 회수 + authenticated 명시 GRANT, 테이블 직접 쓰기 차단.
> - **P1-7**: 초안 SQL 을 로컬 PGlite 에서 검증(**91/91** — 구문·트랜잭션·백필·멱등·롤백) · 로컬 PostgreSQL 동시성(**14/14**). 롤백 스크립트 `stage4b3_theme_color_rollback_draft.sql` 추가.
> - **P1-8**: 공유 미리보기에 자유 입력란 민감정보 주의 문구 추가(`data-share-free-text-notice`). 알레르기·연락처는 계속 기본 제외.
> - **P1-9**: v3 CI 자동화 제안 [`V3-CI-PLAN.md`](V3-CI-PLAN.md) (`.github/workflows/ci.yml` 무변경).
> - **갱신된 스위트 수**: Stage 4B.3 UI **213/213** · 어댑터 **57/57** · v3 SQL 200/200 · stage3 SQL 328/328(기대값 1건 갱신) · 마이그레이션 PGlite 91/91 · 동시성(초안) 14/14 · 기존 동시성 55/55 · v2.4 e2e 370/370 · v2.4 SQL 296/296.
>
> 아래 본문의 표·수치는 초판 기록으로 남겨 두되, 위 개정과 충돌하는 문구는 위 개정이 우선합니다.

> **개정 3 (2026-12-23 · 짚희 2차 독립 검토 R-01 · R-02 · R-03 반영)** — 아래가 개정 2 정보를 갱신합니다. 전체 요약은 [`migrations/v3.0/stage4b3-impact-analysis.md`](../../migrations/v3.0/stage4b3-impact-analysis.md) · [`STAGE5-PREPARATION.md`](STAGE5-PREPARATION.md).
>
> - **R-01 Archive CHECK SQL NULL 처리**: `archive_entries_card_color_valid_check` 에 `card->>'cardColor' IS NOT NULL` 명시 + `jsonb_typeof(card)='object'` + `jsonb_typeof(card->'cardColor')='string'` 검증 추가. 비객체 card 의 preserved 레거시 행은 백필에서 `not_consented` + payload NULL. 직접 INSERT/UPDATE 15종 거부(PGlite M9-1..9).
> - **R-02 `p_expected_version` 필수화**: 두 RPC 모두 NULL(생략 포함) → `22023 version_required`, 음수 → `22023 invalid_input`. 시그니처 `(text,integer)` / `(uuid,text,integer)` 와 `default null` 유지(PostgREST named-arg 호환)하되 NULL 을 “생략”으로 쓰지 않음. `v3/store-v3.js` · `v3/mock/memory-adapter.js` · `v3/app.js` · `v3/ui/room-view.js` 모두 숫자 expectedVersion 필수 · 누락 시 RPC 전에 `version_required`.
> - **R-03 모임 상태 경쟁 · 잠금 순서 통일**: `tastecard_v3_set_my_gathering_card_color` 를 `gatherings(FOR UPDATE) → gathering_members(FOR UPDATE) → cards(FOR UPDATE)` 로 바꿔 종료·삭제·강제퇴장·탈퇴·만료와 직렬화. `tastecard_kick_member` · `tastecard_leave_gathering` 도 멤버십 행을 카드보다 먼저 잠금(동작·반환 불변 · 롤백 원복). 로컬 PostgreSQL 경쟁 5모드 × 4회(무작위 3 + blocker 직렬화 1) — 교착 0 · 권한 우회 0 · 4회 반복 통과.
> - **갱신된 스위트 수(개정 3)**: Stage 4B.3 UI **214/214** · 어댑터 **58/58** · 마이그레이션 PGlite **116/116** · 동시성(초안) **40/40** · v3 SQL 200/200 · stage3 SQL 328/328(기대값 1건 + R-01 픽스처 1건) · 기존 동시성 55/55 · v2.4 e2e 370/370 · v2.4 SQL 296/296 · host bridge 25/25 · storage OTP 20/20.

## 1. 결과 요약

| 항목 | 상태 |
|---|---|
| 통합 앱 진입점 | `v3/index.html` (정적 · 외부 요청 0 · CSP `script-src 'self'`) |
| 라우트/화면 | **20 라우트** = 4A.7 18 라우트 전부 + Stage 4B.3 `theme`·`share` · **21 화면** = 4A.7 19 화면 + 명함 컬러 + 공유 미리보기 |
| 최상위 3탭 | 내 카드 / 내 모임 / 명함첩 (QA round 2 PO 확정 2026-12-25 — 기존 `네트워크` 라벨만 변경 · 라우트 키 `card/gatherings/following` 유지) |
| 디자인 | A+D 통합(Ivory Atelier + The Edit) · 기본 **Deep Teal `#23696B` + Ivory `#F7F3EB`** · 카드 장식 테두리/아웃라인/그림자/씰 제거 · 내부 구분선만 `--cl` |
| 앱 테마 8종 | 설정(`settings`) 화면 안에 배치 · 사용자별 `localStorage` · 어댑터로 전송 안 함(다른 사람에게 미노출) |
| 명함 컬러 | 프리셋 9종 + 자유 HEX(`^#[0-9A-Fa-f]{6}$`) · 대문자 정규화 · `Custom (#RRGGBB)` 라벨 · 프리셋 ✓ 해제 |
| 저장 구조 분리 | `tastecard.v3.appTheme.v1` / `tastecard.v3.cardColor.v1` / `tastecard.v3.roomCardColor.v1` (서로 다른 키) |
| 하위 호환 | `card.cardColor` 없으면 레거시 `card.theme`(`ivory`→Ivory, `obsidian`→Obsidian) → 그 외/누락/잘못된 값은 기본 Ivory · 앱 테마 누락/모르는 값은 Deep Teal |
| WCAG 대비 | 프리셋 9종 배경↔글자 9.37~16.50:1 · 앱 테마 8종 bg/paper/accent 위 글자 모두 ≥4.5 · 자유 색은 상대휘도 0.179 임계값으로 최소 약 4.58:1 |
| 의미 색상 | 알레르기 배지 `#8C2B1D`/흰 글자 · 경고 패널 왼쪽 테두리 `#B64A35` — 테마·명함 컬러와 독립(고정) |
| 서버(DB) | **마이그레이션 초안만**: `migrations/v3.0/stage4b3_theme_color_draft.sql` + `stage4b3-impact-analysis.md` (실행 안 함) |
| 어댑터 | `v3/store-v3.js`: `normalizeCardColor`·`profile.setCardColor`(기대 버전)·`profile.save` cardColor 검증·`profile.get().cardColor`·`gatherings.setMyCardColor`(개정; 구 `setRoomCardColor` 제거) |
| 회귀 테스트 | 초판 Stage 4B.3 UI 188/188 → **개정 후 213/213** + 기존 스위트 전부 통과(§7·§0) |
| 스크린샷 | 핸드오프 폴더 `screenshots/` (21장 · 모바일 390×844 / iPad 820×1180 / 데스크톱 1440×900) |

---

## 2. 화면 · 라우트 (전수 보존 확인)

`v3/ui/menu-config.js` 의 `routes`·`STAGE4A7_ROUTES` 로 고정했습니다.

| # | 라우트 | 화면(4A.7 기준) | 4B.3 적용 내용 |
|---|---|---|---|
| 1 | `card` | 내 명함 | MY CARD · 내 카드(내 색) · 명함 컬러/공유 미리보기/명함 수정/개인정보 설정/계정 설정 |
| 2 | `settings` | 개인정보 설정 | **화면 테마 8종(앱 안 설정)** + 이름 검색 허용 + Archive 보존 허용 + 저장 피드백 |
| 3 | `blocks` | 차단 목록 | 차단 해제 버튼·토스트 |
| 4 | `gatherings` | 내 모임 | 상태·역할 한글(`진행 중 · 주최자 · 3명`) · **내 모임 명함 색 칩(`myCardColor`)** · 새 모임/초대 코드 |
| 5 | `room` | 모임방 | 초대 코드 읽기 전용·복사 · **참석자 명함 / 모임 취향 탭** · 내 모임용 명함(참석자별 자기 모임 명함 색 상속·**각자 자기 것만** 변경) · 참석자/공개 명함 |
| 6-7 | `roomForm` (create / join) | 새 모임 생성 · 초대 코드로 참여 | 제목(≤80)·날짜(`YYYY-MM-DD`) 또는 날짜 미정·설명(≤300) · 잘못된 코드 거부 |
| 8 | `roomPerson` | 참석자 명함 상세 | 상대 명함(그 사람의 모임 명함 색) + 관계 바(모임 출처) · 내 카드면 자기 모임 명함 색 편집기 · 차단 상대 `열람할 수 없습니다.` |
| 9 | `following` | 명함첩 | 목록 색 견본 · 그룹·검색·정렬 · 개인 메모·그룹 · 차단/언팔로우 |
| 10 | `archive` | Archive | **보존 시점 색 스냅샷** · 보존 동의 철회/미동의 상태 표시 · 삭제/차단 |
| 11 | `records` | 개인 기록 | 비공개 개인 기록 목록 · 그룹 해제 · 기록 삭제 |
| 12 | `view` | 상대 명함 | 상대 저장 색 카드 · 관계 바 · 나만의 기록(개인 메모·그룹) · 더보기(팔로우 종료·차단) |
| 13 | `search` | 검색 | 관계 문구 통일(`맞팔로우 요청`) · 이름 검색 opt-out(이름 0건, ID는 신원·관계만) |
| 14 | `person` | 상대 프로필 | 승인 전: 이름·@handle·안내문만(카드 없음) · 상태별 관계 바 |
| 15 | `send` | 요청 작성 | 선택 공개 기본 꺼짐 · sourceGathering |
| 16 | `followers` | 팔로워 | 프로필 보기/공개 관리/팔로워 제거 |
| 17 | `permissions` | 상대별 공개 관리 | 대상자 이름·ID · 저장/모두 철회/팔로워 제거/차단 |
| 18 | `inbox` | 받은 요청 | 요청자 카드(미공개 표시)·소개글 · 승인/거절/차단 |
| 19 | `sent` | 보낸 요청 | 상태 필터 6종·counts · 공개 변경·요청 취소 |
| **20** | **`theme`** *(4B.3)* | **명함 컬러** | 프리셋 9종 + 직접 고르기(`input type=color`) + HEX 입력/적용/오류 + `Custom (#RRGGBB)` 라벨 |
| **21** | **`share`** *(4B.3)* | **공유 미리보기** | 민감 정보 제외 카드 · `PNG 저장`(실제 색 캔버스 · 민감정보 제외) |

- 하위 메뉴: 내 카드 = `내 명함 · 명함 컬러 · 공유 미리보기 · 개인정보 설정 · 계정 설정 · 차단 목록` / 명함첩 = `저장한 명함 · 검색 · 팔로워 · 요청` + `Archive · 개인 기록`(명함첩 계열) + `보낸 요청`(요청 계열) — 4A.7 규칙 그대로(최상위 `명함첩` 과의 중복을 피하기 위해 하위 탭·목록 제목 라벨만 `저장한 명함` 으로 조정).
- 쇼룸 잔재 제거: 헤더의 앱 테마 select·`Ivory / Obsidian` 토글·시안 버튼·`화면과 테마는 모든 시안에 동시에 적용됩니다` 문구 없음. 앱 테마 선택은 설정 화면 안에만 있음.

---

## 3. 디자인 통합 (Stage 4B.3 `design-final`)

### 3-1. 토큰
- 기본: `--bg #F7F3EB` · `--paper #FFFDF8` · `--ink #29251F` · `--sub #625B50` · `--line #DED8CB` · `--accent #23696B` · `--on #FFFFFF` · radius 12px.
- 앱 테마 8종(`v3/theme.js` `APP_THEMES`): Deep Teal, Meadow Ivory, Sand Ivory, Classic Ivory, Aqua Ivory, Luminous Ivory, Clay Ivory, Obsidian(`bg #222321` · `paper #343531` · `ink #F5EFE4` · `sub #C4B69C` · `line #66665D` · `accent #C4B69C` · `on #000000`).
- 명함 컬러 9종(`CARD_COLORS`): Ivory, Obsidian, Burgundy, Sage, Navy, Rose, Sand, Lavender, Forest Green — 프로토타입 값 그대로.
- 자유 색: `inkFor(bg)` = 상대휘도 > 0.179 → `#000000`, 아니면 `#FFFFFF`; `lineFor(bg)` = 글자색 + `55` 알파.
- 의미 색상: 알레르기 `#8C2B1D`/흰 글자, 경고 `#B64A35` — CSS 변수와 무관한 고정값(테마·명함 컬러 X).
- 타이포: 브랜드 = Georgia serif + accent 색(Obsidian 은 밝은 accent), 카드 이름 Georgia 600 29px, 본문 system-ui, 컨텐츠 제목 system-ui.

### 3-2. 카드
- `.card` — border 0 / outline 0 / box-shadow none / radius 4px / 씰 없음.
- 배경·글자·구분선은 카드 엘리먼트 인라인 변수 `--cb`·`--ci`·`--cl` 로만 지정.
- 내부 구분선: `.fields` top border 1px `--cl`, `.foot` top border 1px `--cl`.
- 필드: LIKES · DRINK PREFERENCE · AVOID · (ALLERGY · CONTACT — 공유 DTO 에 있을 때만) · DINING NOTE · INTO · REGIONS · foot `A little taste of you.`
- 알레르기 값은 `.badge-allergy`(고정 의미 색) · `없음 (본인 확인)` · `미공개` 3상태 그대로.

---

## 4. 테마 · 컬러 동작 (구현 요약)

| 요구 | 구현 |
|---|---|
| 앱 테마는 내 화면에만 | `Theme.setAppTheme(userId, name)` → `localStorage` + `Theme.applyAppTheme` 으로 `html` CSS 변수. 어댑터·RPC·DTO 어디에도 싣지 않음(테스트 B7: `profile.get`·`people.get` 문자열에 `appTheme`/테마명 없음). 사용자 전환 시 그 사용자의 테마 적용(테스트 B5/B6) |
| 저장 구조 분리 | `tastecard.v3.appTheme.v1` / `tastecard.v3.cardColor.v1` / `tastecard.v3.roomCardColor.v1`(모임×사용자 키) 3개 키(테스트 B18·J13). DTO: 개인 `cardColor`(profile) · 참석자별 `myCardColor`/`myCardColorVersion` · Archive `card.cardColor`. 캐시 복원은 목업 전용(서버 DTO 우선) |
| 클라이언트 HEX 검증 | `Theme.isValidHex` = `^#[0-9A-Fa-f]{6}$` · `normalizeHex` 대문자 · 잘못된 값은 오류 문구 + 상태 유지(테스트 B16/B17) |
| 서버 검증 초안(개정) | `migrations/v3.0/stage4b3_theme_color_draft.sql` — CHECK 5개(`profile_cards`·`cards`·`cards.card_color_version`·Archive 색 유효·Archive 파기 payload) + `normalize_card_color` + RPC 내부 검증 + 12개 함수 패치 + 롤백 스크립트 |
| 어댑터 검증 | `store-v3.js` `normalizeCardColor` · `profile.setCardColor` · `profile.save` 의 `cardColor` · `gatherings.setMyCardColor` — 잘못된 값은 RPC 호출 없이 `invalid_input`, `profile.save`↔`setCardColor` 규칙 동일, 버전 충돌 details (Stage 4B.3 테스트 12건) |
| 하위 호환 | `Theme.resolveCardColor(value, legacyTheme)`: HEX → Custom / 프리셋 / 레거시 `theme` → 기본 Ivory. `resolveAppTheme` 실패 → Deep Teal. 무효 값·누락 모두 안전 폴백(테스트 B24/B25) |
| 대비 검증 | `Theme.relativeLuminance`·`contrastRatio`·`inkFor` — 상대휘도 0.179 임계값. 프리셋 9종·앱 테마 8종·자유 색 16종 샘플·의미 색상 확인(테스트 C1~C4) |
| 개인 명함 색 → 승인된 팔로워 화면 | mock/서버 계약: `people.get`(following)·`following.list`·`get_shared_profile` 이 `card.cardColor` 를 반환. b 가 색을 바꾸면 a 의 상대 명함 상세에 새 색 표시(테스트 F3). 실환경 멀티유저 동기화는 Stage 5 |
| 모임 명함 색 상속·독립(개정) | 호스트·참석자 모두 자기 모임 카드 생성 시 자기 개인 컬러 상속 → 이후 개인 컬러·다른 모임·다른 참석자와 100% 독립 → 각자 자기 모임 명함 색만 변경(프리셋 9 + 자유 HEX). 호스트도 남의 색 불가(테스트 J6·J10~J12·J16·J19b·J20b·J21·J22b·J25) |
| Archive 색 스냅샷 | 언팔로우 시점의 카드(색 포함)를 스냅샷으로 보존 → 원 주인이 나중에 색을 바꿔도 Archive 카드 색 불변(테스트 F1·F2·F4). 보존 동의 철회 시 즉시 파기(이름·카드 없음, 테스트 F5) · 미동의는 '보존되지 않은 명함'(테스트 F6) |
| 공유 PNG | `v3/share-png.js` Canvas 2D: 배경 `--cb` · 글자 `--ci` · 구분선 `--cl` · 공개 필드 6종만(LIKES·DRINK PREFERENCE·AVOID·DINING NOTE·INTO·REGIONS) — 알레르기·연락처는 그리지 않고 텍스트 목록에도 없음. `PNG 저장` → `tastecard.png` 다운로드(테스트 I1~I7) |
| 지속성(개정) | 화면 이동·새로고침·사용자 전환(재연결) 뒤 유지 — **목업에서만** `localStorage` 캐시를 부팅/전환 시 어댑터(`profile.setCardColor`·`demoRoom.setMyCardColor`, 모임×사용자 키)에 복원(테스트 B19~B20, J13~J15). 실제 서버(비목업)에서는 서버 DTO 가 단일 출처로 캐시를 덮어쓰지 않음(테스트 M1~M5). 메모리 목업의 프라이버시 설정은 세션 내 저장 — 실서버(Stage 5)에서 영속 |

### 4B.3 프로토타입에서 발견된 문제 3건 수정
1. **앱 테마 위치**: 헤더가 아니라 설정(`settings`) 화면 안 '화면 테마' 섹션에 8종 배치(테스트 B1).
2. **자유 색 라벨·✓**: `Custom (#1B2430)`(대문자 #HEX) 표시 · 프리셋 9개 모두 `aria-pressed=false`·✓ 없음(테스트 B12/B13).
3. **쇼룸 잔재**: 헤더 안내문·시안 컨트롤·리뷰용 텍스트 제거(테스트 A7/A8, 정적 스캔 L2).

### Stage 4B.3 UX 2건
- **UX1 토스트 유지**: 화면 이동(`show`)이 토스트를 지우지 않음 — 팔로우 종료 → Archive 이동 직후 `팔로우 종료 완료` 유지(테스트 D17).
- **UX2 `맞팔로우 요청` 통일**: `Relationship.describe('follower')` 를 검색 목록 버튼·프로필 상세·모임 참석자 명함이 모두 사용(테스트 D2~D4).

---

## 5. 개인정보 · 접근제어 정책 (변경 없음)

- 3중 동의(기본·연락처·알레르기) · 요청 단계 임시 공개 · 승인 시 공개 범위 확정 · 종결 즉시 회수 · 30일 재요청 제한 · 90일 요청 이력 · Archive 보존 동의 기본 false · 동의 철회 시 즉시 파기 · 차단 양방향/한 트랜잭션/사실 은닉/모임 내 hide_cards — 모두 4A.7 mock 규칙을 그대로 유지(테스트 D·F·G·H).
- 알레르기 3상태(`disclosed`/`explicit_none`/`not_disclosed`) 표시 그대로 — '미공개'를 '없음'으로 승격하지 않음.
- 공유 미리보기·공유 PNG 는 민감 정보 제외(테스트 H1/H2, I4/I5). 공유 미리보기는 실제 외부 요청 없음(테스트 H8: 모든 요청 동일 출처).
- 가상 데이터만: 가상테스터A(가상) `@demo_a`, 홍길동(가상) `@demo_b`, 박서연(가상) `@demo_c`, 이도윤(가상) `@demo_d` · 이메일 `demo-*@example.invalid` · 가상 모임 `demo-room-1/2`. 정적 스캔으로 실제 개인정보 문자열 0 확인(테스트 L1).

---

## 6. 변경 파일 목록

### 추가
| 파일 | 내용 |
|---|---|
| `v3/index.html` | v3 통합 앱 셸 (헤더·상위/하위 탭·토스트·`#root` · CSP · 스크립트 로드) |
| `v3/boot.js` | 부트(CSP 인라인 금지 대응) → `TasteCardV3.App.boot()` |
| `v3/app.js` | 앱 셸: 가상 시드·라우터(`show`)·host(toast/confirm/navigate/모임 열기)·사용자 전환·localStorage 복원·관계 시드 |
| `v3/theme.js` | 앱 테마 8종 · 명함 컬러 9종 · HEX 검증 · 대비 계산(0.179) · 저장소(분리 키) · `applyAppTheme` |
| `v3/share-png.js` | 공유 PNG 캔버스 렌더(실제 색 · 민감 정보 제외) · 다운로드 |
| `v3/styles/v3-network.css` | Stage 4B.3 디자인 토큰·명함(장식 제거)·버튼·스와치·관계 바·모임 취향·다이얼로그·반응형 |
| `v3/ui/card-view.js` | 명함 렌더러(색 해석 · 알레르기 배지 · `share` 모드 민감 정보 제외) |
| `v3/ui/request-flow.js` | 요청 작성·보낸 요청·받은 요청 (4A.7 이식) |
| `v3/ui/relationship.js` | 관계 바 6상태 문구 |
| `v3/ui/viewer-permissions.js` | 상대별 공개 관리 |
| `v3/ui/discovery-search.js` | 사람 검색(관계 문구 통일) |
| `v3/ui/following-directory.js` | 명함첩/팔로워(그룹·검색·정렬·개인 메모·차단·언팔로우) |
| `v3/ui/archive-directory.js` | Archive(색 스냅샷)·차단 목록 |
| `v3/ui/integration-settings.js` | 설정(앱 테마 8종 + 개인정보) · 내 모임 · 개인 기록 |
| `v3/ui/navigation-shell.js` | 내 카드 · 명함 컬러 · 공유 미리보기 · 상대 명함 |
| `v3/ui/room-view.js` | 모임방(참석자 명함/모임 취향·모임 명함 색)·모임 생성/참여 |
| `v3/ui/menu-config.js` | 20 라우트·상위 3탭·하위 메뉴 표 |
| `v3/logic/search-filter.js` | 명함첩 검색/정렬 필터 |
| `v3/mock/memory-adapter.js` | 검수용 메모리 어댑터(4A.7 규칙 + 참석자별 모임 명함 색 `g.cards[memberId]` · 개인/모임 버전 · `demoRoom.setMyCardColor` · `profile.deleteAll` · Archive `card.cardColor` 단일 출처 · `__mock:true`) |
| `migrations/v3.0/stage4b3_theme_color_draft.sql` | **DB 마이그레이션 초안(개정 2)**(실행 금지 · 컬럼 3 + CHECK 5 + 트리거 + RPC 2 + 함수 패치 12 + 뷰 패치 + 검증 SQL) |
| `migrations/v3.0/stage4b3_theme_color_rollback_draft.sql` | 초안 롤백(신규 객체 제거 · 패치 12개·`cards_view` 원복 · 권한 복원) |
| `tests/sql/run_v3_stage4b3_migration_tests.py` | 초안 마이그레이션 PGlite 검증 **91 checks** |
| `tests/concurrency/run_v3_stage4b3_concurrency_tests.py` | 초안 적용 PostgreSQL 동시성 **14 checks** |
| `v3/docs/V3-CI-PLAN.md` | v3 CI 자동화 제안(워크플로 미수정) |
| `v3/docs/STAGE5-PREPARATION.md` | Stage 5 준비(기대값 변경 A / 신규 테스트 B 분리 · 실환경 검증 계획) |
| `migrations/v3.0/stage4b3-impact-analysis.md` | 초안 영향 분석(v2.4/v3/어댑터/UI/보안/롤백/Stage 5 체크리스트) |
| `tests/v3/stage4b3_ui_browser.py` | Stage 4B.3 UI 회귀 **213 checks**(개정 후 · Chromium) |
| `v3/docs/STAGE4B3-INTEGRATION.md` | 이 문서 |
| `v3/docs/STAGE4B3-IOS-SAFARI-CHECKLIST.md` | iOS/iPadOS Safari 실기기 확인 체크리스트 |

### 수정
| 파일 | 내용 |
|---|---|
| `v3/store-v3.js` | `CARD_COLOR_PRESETS`·`normalizeCardColor`, `profile.setCardColor(color,{expectedVersion})`, `profile.save` cardColor 검증, `profile.get().cardColor`, `gatherings.setMyCardColor`, `gatherings.list` `myCardColor`·`myCardColorVersion`, 반환 객체에 헬퍼 노출 |
| `tests/v3/adapter_cases.js` | Stage 4B.3 어댑터 계약 12건(45 → 57) |
| `v3/README.md` | Stage 4B.3 파일·정책·테스트 항목 추가 |

### 무변경 (확인)
- `main` 브랜치·`supabase_schema.sql`·`v3/schema_v3.sql`·`index.html`/`app.js`/`storage.js`/`styles.css`(v2.4) · `config.js`(V3.enabled:false 유지) · `jeune-kim/tastecard-preview` · 실제 Supabase 프로젝트
- `tests/shots/*.png`(e2e 실행으로 재생성된 것 되돌림)

---

## 7. 테스트 결과

실행 환경: Python 3.12 · Playwright(Chromium headless) · 로컬 정적 서버(127.0.0.1:8811) · `node` 미설치(같은 어댑터 케이스는 Chromium 러너로 실행).

| 스위트 | 결과 | 비고 |
|---|---|---|
| **`tests/v3/stage4b3_ui_browser.py`** | **213 / 213** | 초판 188 → 개정: J 섹션 참석자별 모임 명함 색 재작성 + M(서버 단일 출처) · N(목업 Archive 파기 3경로) 추가 · H2b 공유 자유입력 주의 문구 |
| `tests/v3/adapter_browser.py` | 57 / 57 | 45 기존 + 12 Stage 4B.3 |
| `tests/v3/host_bridge_browser.py` | 25 / 25 | 호스트 브리지 회귀 |
| `tests/v3/storage_otp_browser.py` | 20 / 20 | 이메일 OTP 회귀 |
| `tests/e2e.py` (v2.4) | 370 / 370 | v2.4 앱 회귀 |
| `tests/sql/run_v3_sql_tests.py` (PGlite · 초안 적용) | 200 / 200 | 199 + 초안 적용 확인 1 |
| `tests/sql/run_v3_stage3_tests.py` (PGlite · 초안 적용) | 328 / 328 | 327 + 초안 적용 확인 1 · 기대값 1건 갱신(§STAGE5-PREPARATION A) |
| **`tests/sql/run_v3_stage4b3_migration_tests.py`** (PGlite · 신규) | **91 / 91** | 구문·트랜잭션·백필·계약·P0-01·P0-02·멱등·롤백 |
| `tests/sql/run_sql_tests.py` (PGlite · v2.4) | 296 / 296 | v2.4 스키마 회귀 |
| `tests/concurrency/run_v3_concurrency_tests.py` (실제 PostgreSQL) | 55 / 55 | Stage 3.1 경쟁 회귀 |
| **`tests/concurrency/run_v3_stage4b3_concurrency_tests.py`** (실제 PostgreSQL · 신규) | **14 / 14** | 철회↔스냅샷 · 삭제↔스냅샷 · 개인/모임 버전 충돌 · 참석자 독립 |
| `node --test tests/v3/adapter.test.mjs` | **미실행** | 이 환경에 `node` 없음(같은 케이스를 `adapter_browser.py` 로 실행) |

- Stage 4B.3 UI 테스트 상세 결과 JSON: 핸드오프 폴더 `stage4b3_results.json` (`188 passed / 0 failed`).
- 뷰포트: 1440×900 / 820×1180 / 768×1024 / 390×844 / 375×667 × 21 화면 — 가로 넘침·겹침·잘림 0 · 터치 대상 높이 ≥44px · 확인 다이얼로그 폭/버튼 높이 확인.
- 콘솔 오류·페이지 오류 0 · 실패 요청 0 · 외부 URL 요청 0.

---

## 8. 스크린샷 (`handoffs/🎨-tastecard-stage-4b-3-feat-v3-0-통합/screenshots/`)

| 파일 | 내용 |
|---|---|
| `mobile-390-01-card-deep-teal.png` | 390×844 · Deep Teal 기본 · 내 카드(기본 Ivory) |
| `mobile-390-02-search-match.png` | 검색 결과 · follower '나를 팔로우하는 사람' + '맞팔로우 요청' |
| `mobile-390-03-settings-8-themes.png` | 설정 화면 안 앱 테마 8종 (Deep Teal 활성) |
| `mobile-390-04-obsidian-settings.png` | Obsidian 다크 · 설정 |
| `mobile-390-05-obsidian-card.png` | Obsidian 다크 · 내 카드 |
| `mobile-390-06-card-color-burgundy.png` | 명함 컬러 Burgundy |
| `mobile-390-07-custom-hex.png` | Custom HEX `#1B2430` · 라벨 `Custom (#1B2430)` · 프리셋 ✓ 해제 |
| `mobile-390-08-share-preview.png` | 공유 미리보기 (민감 정보 제외) |
| `mobile-390-09-following.png` | 명함첩 (색 견본·개인 메모·그룹) |
| `mobile-390-10-room-card.png` | 모임방 · 내 모임용 명함 · 모임 명함 색 9종+자유 |
| `mobile-390-11-room-taste.png` | 모임 취향 (알레르기 경고 패널 · 의미 색상) |
| `mobile-390-12-archive-snapshot.png` | 언팔로우 직후 Archive (색 스냅샷 + 토스트 유지) |
| `mobile-390-13-archive-after-color-change.png` | 원 주인이 색을 바꾼 뒤에도 Archive 는 Navy 스냅샷 유지 |
| `ipad-820-01-card-deep-teal.png` | 820×1180 · 기본 |
| `ipad-820-02-custom-hex.png` | iPad · Custom HEX |
| `ipad-820-03-room-card.png` | iPad · 모임방 카드 |
| `ipad-820-04-room-taste.png` | iPad · 모임 취향 |
| `desktop-1440-01-card-deep-teal.png` | 1440×900 · 기본 |
| `desktop-1440-02-settings-8-themes.png` | 데스크톱 · 설정 8종 |
| `desktop-1440-03-room-taste.png` | 데스크톱 · 모임 취향 |
| `desktop-1440-04-obsidian-card.png` | 데스크톱 · Obsidian |

---

## 9. 검증하지 못한 것 / 남은 위험

- **실서버 미연결**: 실 OTP 가입·로그인, 실 멀티유저 동기화(팔로워 화면에 개인 명함 색 반영), Realtime, 실 RLS/서버 권한 검증 — Stage 5(별도 테스트 환경). 이번 확인은 mock 어댑터 + 어댑터 계약 테스트까지.
- **DB 초안 미적용(여전히)**: `stage4b3_theme_color_draft.sql` 은 **로컬 PGlite(91/91) · 로컬 PostgreSQL 동시성(14/14)** 으로만 검증했고 실제 Supabase DB 어디에도 적용하지 않았습니다. 실환경 적용은 Stage 5 — [`STAGE5-PREPARATION.md`](STAGE5-PREPARATION.md) 참고.
- **Node 러너**: `node` 미설치로 `tests/v3/adapter.test.mjs` 미실행(동일 케이스 Chromium 실행으로 대체).
- **실기기 Safari**: iOS/iPadOS Safari 실기기 확인은 Tester A/짚희 몫 — `STAGE4B3-IOS-SAFARI-CHECKLIST.md` 참고. 특히 iOS Safari 에서 `a[download]`(PNG 저장)는 새 탭/공유 시트로 열릴 수 있어 동작 확인이 필요합니다.
- **CI**: `.github/workflows/ci.yml` 은 v2.4 3개 스위트만 실행합니다(이번 범위에서 수정하지 않음). v3 스위트 추가 제안은 [`V3-CI-PLAN.md`](V3-CI-PLAN.md).
- **메모리 목업 특성**: 새로고침 시 시드로 돌아가므로 색·테마만 localStorage 캐시로 복원합니다(목업 전용 — 서버 어댑터에서는 서버 DTO 우선). 프라이버시 설정·관계·모임 등은 세션 내 어댑터 상태이며 실서버(Stage 5)에서 영속됩니다.
- **레거시 카드 컬러 백필**: 서버 `theme='obsidian'` 사용자만 `Obsidian` 으로 백필하고 나머지는 `Ivory` 로 통일합니다(디자인 확정). v2.4 카드 PNG 테마와의 시각 차이는 의도된 디자인 변경입니다.
