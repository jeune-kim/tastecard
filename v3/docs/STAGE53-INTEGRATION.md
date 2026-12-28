# TasteCard v3 — Stage 5.3 통합 리포트 (기능·모임 취향 실서버 검증 + 로그아웃 정책)

- 기준선: `feat/v3.0` `97de3df` (이 문서를 포함한 커밋 위)
- 검증 환경: 서울 v3 전용 테스트 프로젝트 **`tastecard-seoul-v3` (`tjwdcjzwpvchwzrpniug`)** 전용 · Free plan · ₩0
- 실행: 로컬 정적 서버 `127.0.0.1:4173` + Playwright(390×844) + `TasteCardV3.ServerAdapter`(실제 Supabase) · config/CSP는 메모리 주입만(저장소 `config.js` 무수정)
- 계정: 가상 이메일 4개(`qa53-*@example.invalid`, `admin/generate_link` email_otp → `verifyEmailCode`, **메일 발송 0통**) + 앱이 만든 익명 세션 1명
- 운영 `main`(`f7b7902`) · 운영 DB(`tastecard-seoul`) · `tastecard-preview`(`5a4ee66`) · `.github/workflows/ci.yml` **무변경**

---

## 1. 이번 단계 코드 변경 (feat/v3.0)

### 1-1. 로그아웃 정책 (PO 확정 2026-12-23)

| 파일 | 변경 |
|---|---|
| `storage.js` | `auth.signOut()` 기본 `scope: 'local'` — `sb.auth.signOut({ scope: 'local' })`. **`auth.signOutAll()`** 신설(`scope: 'global'`). `{scope:'global'}` 명시 호출도 허용 |
| `v3/ui/integration-settings.js` | **`account` 화면(계정 설정)** 추가 — ① `이 기기에서 로그아웃`(확인창 없음 · local) ② `모든 기기에서 로그아웃`(**확인 모달** 경유 · global). `host.auth` 가 없으면(목업) 두 버튼 비활성 + 안내 |
| `v3/ui/menu-config.js` | 내 카드 하위 메뉴·라우트에 `account`(계정 설정) 추가 — **총 21 라우트** |
| `v3/app.js` | `host.accountSettings` → `show('account')` (기존 Stage 5 안내 토스트 제거) |
| `tests/v3/storage_otp_browser.py` | 로그아웃 3 checks 추가(20 → **23**): 기본 local · signOutAll global · 명시 scope |
| `tests/v3/stage4b3_ui_browser.py` | A4/A6(라우트 21) 갱신 + **O 섹션 9 checks**(계정 설정 화면 · 두 버튼 분리 · 목업 비활성 · local 확인창 없음 · global 확인 모달 취소/확인 · storage 기본값) → 214 → **223** |

### 1-2. 실서버 UI 연동 (Stage 5.3)

| 파일 | 변경 |
|---|---|
| `v3/server-adapter.js` (신규) | UI 가 쓰는 `MemoryAdapter` 모양의 **실서버 어댑터**. v3 계약 메서드는 `StoreV3`(store-v3.js)에 위임하고, 모임방(v2.4 RPC + `cards_view` select)과 DTO 보정만 담당 — `gatherings.list`(+`inviteCode`·`date`·`description`), `gatherings.myCard/setMyCardColor`(slug→uuid), `demoRoom.{cards,roster,create,join,saveCard,leave,close,kick,inviteToken}`, `groups.list`(UI 가 쓰는 `userIds` 보강), `requests.list`(익명은 빈 목록), `profile.*` 정책 버전 보정 |
| `v3/app.js` | `__TASTECARD_V3_SERVER__` 주입 시 서버 모드로 부트(세션·프로필 → seed 1명, 목업 시드/캐시 복원 비활성, `host.auth` 연결). 주입이 없으면 기존 목업 그대로 |
| `v3/index.html` | `server-adapter.js` 로드 *(이 파일은 테스트 서버가 메모리에서만 CSP·config·glue 스크립트를 주입)* |
| `v3/store-v3.js` | `KNOWN_CODES` 에 v2.4 모임 도메인 코드 추가(`gathering_closed`·`gathering_expired`·`invalid_token`·`not_host`·`member_banned`·`retry_later` 等) — 실서버에서 코드 보존 |
| `storage.js` | `selectRaw(table, build)` 읽기 전용 통로 추가(어댑터가 `cards_view` 조회) · `mapError` 가 표에 없는 **hint 도메인 코드를 보존**(`version_required`·`retry_later`·`identity_required` 등) |
| `v3/ui/integration-settings.js` | 검색 노출 동의는 `profile.policy.version`(계정 공통 문구), Archive 보존은 `archive.policyVersion` — 서버가 각각 대조(기존엔 둘 다 Archive 버전을 보내 실패) |
| `v3/ui/room-view.js` | 초대 코드 표시·복사에 `room.inviteCode`(호스트 전용 `slug.invite_token`) 우선 — 실제 서버 참여는 v2.4 `invite_token` 이 필수. 목업은 기존처럼 slug |

### 1-3. 실서버에서 발견해 고친 서버 결함 — `tastecard_v3_list_gatherings` 익명 차단

- 증상: 익명 게스트가 모임에 참여(`begin_join_attempt` → `join_gathering`)하고 카드 저장까지 가능한데, v3 앱의 `gatherings.list` 가 **42501 `identity_required`**(`require_permanent()`)로 403 → 익명 게스트는 v3 모임방을 열 수 없었다.
- 원칙 위반: v3 원칙 #4 — “모임 개설·참여·모임 카드 저장은 계정 없이 v2.4 와 똑같이 동작, v3 기능(프로필·팔로우·메모·그룹)만 정식 계정 필요”.
  `get_my_gathering_card`·`set_my_gathering_card_color` 는 이미 `require_uid()`(익명 허용)인데 `list_gatherings` 만 `require_permanent()` 였다.
- 수정: `tastecard_v3_list_gatherings` → `require_uid()`.
  - `v3/schema_v3.sql` · `migrations/v3.0/stage4b3_theme_color_draft.sql` · `stage4b3_theme_color_rollback_draft.sql` 의 같은 함수 1줄 갱신
  - `migrations/v3.0/stage53_anonymous_list_gatherings_patch.sql` (신규) — 이미 Stage 4B.3 초안이 적용된 프로젝트용 패치(멱등). `tastecard-seoul-v3` 에 적용 완료
- 검증: PGlite `run_v3_sql_tests.py` **200/200** · `run_v3_stage3_tests.py` **328/328** · `run_v3_stage4b3_migration_tests.py` **116/116**(롤백 지문 포함)

---

## 2. 검증 결과 요약 (실서버 `tastecard-seoul-v3`)

### 2-1. 7대 핵심 기능

| # | 기능 | 판정 | 실측 근거(요약) |
|---|---|---|---|
| 1 | 개인 명함 생성·수정·공유(PNG·민감정보) | **PASS** | `profile.save` 생성 v1 → handle `qa53host` · 개인 색 변경 후 `profile.save`(into 추가) v7 · 서버 DTO 그대로 공유 미리보기(`data-share-preview`), `previewHasAllergyLabel=false`·`previewHasContactLabel=false`·`previewHasEmail=false` · `PNG 저장` → `tastecard.png` 50,967 bytes PNG 매직 ✓ (`SharePng.PUBLIC_FIELDS` = LIKES/DRINK/AVOID/DINING NOTE/INTO/REGIONS) |
| 2 | 개인·모임 명함 컬러 독립 저장(9+HEX·버전 충돌) | **PASS** | UI `theme` 화면 Sage → `#aabbcc`→`#AABBCC`(v4) · 개인 색 변경 후 모임 색(Burgundy) 불변 · 모임 g2: H `Lavender`(v2) · A `#1B2430`(v2) · 서로/개인 색 불변 · stale → `version_conflict`(serverVersion·serverCardColor) · expectedVersion 누락 → `version_required` · 음수 → `invalid_input` · **R-02** REST 원문: missing `22023 version_required` · negative `22023 invalid_input` · wrong `version_conflict` · `cards` 직접 UPDATE 403(권한 회수) |
| 3 | 모임 생성·초대·참여·탈퇴·종료 | **PASS** | UI 생성(제목·날짜 미정) → 초대 코드 `slug.token`(호스트만) · A 정식 게스트 UI 참여 ✓ · B/D 정식 게스트 ✓ · C 익명 게스트 참여·카드·컬러 ✓ · slug만 입력 → `invalid_token` 거부 ✓ · D `leave` → 카드 1장 삭제·멤버십 제거 ✓ · H `close` → 이후 `saveCard`/`setMyCardColor` → `gathering_closed` ✓ · 목록 status `closed` ✓ |
| 4 | 팔로우 요청 및 승인(권한 경계) | **PASS** | A→H 요청(소개) → H 인박스 pending → H 승인(allergy true·contact false) → A `people.get(H)` view `following`·`allergy explicit_none`·`contact not_shared` · 비팔로워 D→H `minimal` 5키(카드 없음) · 요청 전 pending_out/request_stage 최소 필드 · 요청 단계 임시 공개: A→D(allergy true) → D 인박스 requester.allergy `disclosed [갑각류, 땅콩]` · D 거절 → A 재요청 `retry_later` ✓ · 취소 `cancelled` ✓ · 단방향(D→B 승인 → D following·B minimal) ✓ · 무권한 승인(D→B) → D `people.get(B)` `allergy not_disclosed`·`contact not_shared` ✓ |
| 5 | 명함첩·개인 메모·그룹(타인 메모 비노출) | **PASS** | A 그룹 `와인`·`회사` 생성 · `saveNoteWithGroups(H)` → A following item note+groups · UI 상대 상세 `🔒 나만의 기록` 메모 값 표시 · `groups.list` userIds 보강 ✓ · H/D 의 `notes.get(A)` → 자기 메모만(null) · DB `personal_notes` 행은 A 1행뿐 |
| 6 | Archive·차단·동의 철회(R-01/R-02) | **PASS** | H 보존 동의 ON(설정 UI 저장 성공) → A 언팔로우 → A Archive `preserved` 색 `Navy`(시점 색) → H 색 `Rose` 변경 후에도 스냅샷 Navy 고정 → H 동의 철회 → A Archive `revoked`·`card null`·`displayName null` · B 동의 ON → D 언팔로우 → preserved → B `deleteAll` → `purged`·card null · 차단 H→B: H blocks 1건·B `people.get(H)` `not_found`(차단 사실 은닉)·모임 카드 양방향 숨김(아래 2-2) · **R-01 DB CHECK**: crafted preserved 행에 `cardColor red`·키 누락·숫자·JSON null·card 배열·card null·비보존+payload 7종 모두 **23514**, 소문자 HEX 통과 |
| 7 | 다중 사용자·교차 기기 동기화 + local/global 로그아웃 | **PASS** | H 컨텍스트 2개(H1/H2): H1 `Forest Green`(v8) → H2 읽기 v8 · H2 stale write → `version_conflict` · H2 `Sand`(v9) → H1 읽기 v9 · **local**: H1 계정 설정 `이 기기에서 로그아웃` → 요청 `logout?scope=local` · H1 storage 비움 · H1 이전 토큰 `/user` 403 `session_not_found` · **H2 토큰 200·읽기/쓰기(v10) 정상** · H1 OTP 재로그인 같은 uid ✓ → **global**: H2 `모든 기기에서 로그아웃` → 확인 모달 → 확인 → `logout?scope=global` → H1·H2 토큰 모두 `/user` 403 `session_not_found` ✓ |

### 2-2. 모임 취향 6종 (실서버 · 390×844 스크린샷)

참석자 5명: **H** 호스트(없음 확인) · **A** 알레르기 정식(갑각류·땅콩) · **B** 비알레르기·논알코올 정식 · **D** 미확인 정식(알레르기 미동의) · **C** 익명(미확인)

| # | 항목 | 판정 | 확인 내용 |
|---|---|---|---|
| 1 | **Allergy** 별도 집계·공개 권한 | **PASS** | S0: `갑각류 1명`·`땅콩 1명`(1인 알레르기도 명확) · `없음 (본인 확인) 1명`(H) · `미공개 2명`(D·C) — **미확인 ≠ 없음** · 경고 패널 `.panel.warn` 분리 · B 알레르기 없음 확인 추가 → `없음 2명` · A 동의 철회 → `공개된 알레르기 항목 없음`·`없음 1명`·`미공개 2명` |
| 2 | **Avoid** 합집합·인원수 | **PASS** | S0 `고수 3명`(H·A·C)·`내장 2명`(D·C)·`생굴 1명`(A) → B 참여 `+매운 음식 1명` → A 수정 `생굴` 제거·`고수 3명` 유지 → D 탈퇴 `내장 1명` → H가 B 차단 `고수 3·내장 1`(B의 매운 음식 제외) |
| 3 | **Likes** 인원수·순위 | **PASS** | S0 `일식 2`·`프렌치 2`·`한식 2`·`스페인 1`·`이탈리안 1` → B 참여 `일식 3`·`한식 3`·`프렌치 2` → A 수정 `프렌치 3` → D 탈퇴 `일식 3`·`프렌치 3`·`한식 2`(스페인 제거) → 차단 후 `프렌치 3`·`일식 2`(동률 정렬 포함) |
| 4 | **Drink Preference**·논알코올 | **PASS** | S0 `사케 2`·`와인 2`·`맥주 1` → B 참여 `술을 마시지 않음 1` 추가(noAlcohol) → D 탈퇴 `와인 1`·`사케 1`·`맥주 1`·`술을 마시지 않음 1` → H가 B 차단 `술을 마시지 않음` 제외 |
| 5 | **Dining Note** 통합 | **PASS** | S0 `빠른 식사도 괜찮음`(D·C)·`조용한 자리 선호`(H·A) → B 참여 `코스 요리 선호` 추가 → D 탈퇴 → 차단 후 2개 유지(참고사항 전체를 한 패널에 집계순 표시) |
| 6 | **Dynamic Update** | **PASS** | 전 단계마다 UI 재조회 = DB `cards_view` 일치 · footer `공개 카드 N명 기준 · 가상 예시 정보` (4→5→5→4→3→3) — **참여·명함 수정·탈퇴·차단·동의 철회** 5종 모두 정확 갱신. 차단 시 `memberCount` 는 4명 유지(실제 인원), 공개 카드만 3명(차단 당사자 B 화면도 3명: H 카드 숨김) |

**스크린샷 (390×844, `/workspace/downloads/tastecard-stage53-2026-12-23/`)**

| 화면 | 파일 |
|---|---|
| 변경 전(S0, 4명) | `01_taste_before_join_S0_full_390x844.png` · `01_taste_before_join_S0_taste_section_390.png` |
| B 참여 후(S1, 5명) | `02_taste_after_join_S1_full_390x844.png` · `02_taste_after_join_S1_taste_section_390.png` |
| A 명함 수정 후(S2) | `03_taste_after_card_edit_S2_full_390x844.png` · `03_taste_after_card_edit_S2_taste_section_390.png` |
| D 탈퇴 후(S3) | `04_taste_after_leave_S3_full_390x844.png` · `04_taste_after_leave_S3_taste_section_390.png` |
| H가 B 차단 후(S4, H 시점) | `05_taste_after_block_S4_full_390x844.png` · `05_taste_after_block_S4_taste_section_390.png` |
| 차단 당사자 B 시점 | `06_taste_after_block_blocked_party_B_full_390x844.png` · `06_taste_after_block_blocked_party_B_taste_section_390.png` |
| A 알레르기 동의 철회 후(S5) | `07_taste_after_consent_withdraw_S5_full_390x844.png` · `07_taste_after_consent_withdraw_S5_taste_section_390.png` |
| 공유 미리보기(민감정보 제외) | `08_share_preview_390x844.png` · `tastecard_share_H.png` |
| **계정 설정 — 두 로그아웃 버튼** | `09_account_settings_390x844.png` · `09_account_settings_section_390.png` |
| **모든 기기 로그아웃 확인 모달** | `10_account_global_logout_confirm_modal_390x844.png` |

---

## 3. 발견·미결 사항 (Stage 5.4 보안/후속)

1. **[수정 완료] `list_gatherings` 익명 차단** — 위 1-3. 패치 파일 `stage53_anonymous_list_gatherings_patch.sql`.
2. **[수정 완료] v3 예외 hint 유실** — `storage.js mapError` 가 v2.4 표 밖 hint 를 버려 `retry_later`·`version_required` 가 각각 `permission_denied`·`invalid_input` 으로 바뀌던 문제. hint 보존 fallback 추가 + `store-v3.js` KNOWN_CODES 에 v2.4 모임 코드 추가.
3. **[수정 완료] 설정 화면의 검색 동의 문구 버전 혼용** — `set_searchable` 에 Archive 버전(`2026-12-v3.0`)을 보내 실패하던 것 → `profile.policy.version`(`2026-12-v2.4`) 사용.
4. **[수정 완료] v3 초대 코드** — slug 만 보여 실제 참여 불가 → 호스트에게 `slug.invite_token` 표시·복사(`room.inviteCode`), 참여 입력은 `slug.token`/초대 URL 허용. 토큰 없는 slug 만 입력은 `invalid_token` 거부.
5. **[미결] 모임 날짜·설명 미저장** — v2.4 `gatherings` 에 `date`/`description` 컬럼이 없어 v3 목록 DTO 도 없다(화면 `날짜: 미정`). 서버 DTO 매핑(Stage 5.4/GA) 필요.
6. **[미결] Realtime 미연결** — `ServerAdapter` 는 `realtimeImpl` 없이 `subscribe` 가 no-op. 교차 기기는 재조회/새로고침으로만 확인했다. Realtime DELETE 노출(`follows`/`blocks`/`follow_permissions`)은 기존 12-18 미결 그대로 → Stage 5.4.
7. **[미결·Stage 5.4] 로그아웃/만료 JWT** — GoTrue `/user` 는 local·global 로그아웃 후 403 `session_not_found` 였지만, Stage 5.2 에서 관측한 대로 PostgREST RPC 는 access JWT exp 까지 stateless 로 수락할 수 있다(이번엔 GoTrue 범위만 재확인). 다른 기기에서 global 로그아웃된 컨텍스트(H1)의 localStorage 는 지워지지 않는다(다음 요청에서 403 → 앱이 세션 정리). Refresh token 재사용·차단/동의 철회 후 기존 JWT 차단 → Stage 5.4.
8. **[미결] 익명 세션의 `requests.list`** — v3 요청 API 는 정식 계정 전용이라 익명은 403. 어댑터가 익명에게 빈 목록을 반환해 콘솔 오류를 막았다.
9. **[미결·소] 보낸 대기 요청의 `requestDisclosure` 미반환** — `request_json` 이 요청자가 고른 임시 공개 값을 싣지 않아 UI 가 항상 미체크로 표시(동작은 `setDisclosure` 로 가능).
10. **[미결] 서버 목록 `date`/`description` 외** — `profile.save` 의 `card.cardColor` 는 정상 저장, `gatherings.list` 의 `myCardColor` 는 카드 저장 전 null(카드 저장 시 BEFORE INSERT 트리거가 개인 색 상속, 익명은 Ivory).
11. Stage 5.2 인계: 이메일 템플릿 `{{ .Token }}`(Free 플랜 차단) · OTP 본문 미검증(조건부 통과) — 이번에 메일 0통 발송(generate_link email_otp 경로만 사용).

---

## 4. 테스트 실행 결과 (로컬)

| 스위트 | 결과 |
|---|---|
| `tests/v3/stage4b3_ui_browser.py` | **223/223** (214 + O 섹션 9; A4/A6 21 라우트) |
| `tests/v3/storage_otp_browser.py` | **23/23** (20 + 로그아웃 scope 3) |
| `tests/v3/adapter_browser.py` | 58/58 |
| `tests/v3/host_bridge_browser.py` | 25/25 |
| `tests/e2e.py` (v2.4 회귀) | 370/370 |
| `tests/sql/run_v3_sql_tests.py` (PGlite) | 200/200 |
| `tests/sql/run_v3_stage3_tests.py` (PGlite) | 328/328 |
| `tests/sql/run_v3_stage4b3_migration_tests.py` (PGlite) | 116/116 (롤백 지문 포함) |
| Stage 5.3 실서버 E2E (`/workspace/work-tmp/stage53/stage53_e2e.py`, 저장소 밖 · 실 토큰 필요) | 완료(오류 0 · 95s) — 원시 근거 `/workspace/work-tmp/tastecard-stage53-backup/evidence.json` |

## 5. 정리 (실서버)

- `auth.users` 0 · `auth.sessions/identities/refresh_tokens/one_time_tokens` 0 · public 테스트 테이블 전부 0 — 남은 행: **`tastecard_schema_versions` 3행 · `v3_settings` 9행** 뿐.
- 임시 프로젝트 스코프 액세스 토큰(`tastecard-stage53-v3-temp-1223`, `tastecard-seoul-v3` only · 7일) → 대시보드에서 **삭제**(`Successfully deleted access token`) → API 재호출 **401 `Invalid access token`** → `vault delete-secret SUPABASE_V3_ACCESS_TOKEN` → 브라우저 닫기.
- `tastecard-seoul-v3` 에 남은 DB 변경: `tastecard_v3_list_gatherings`(require_uid) 1개 함수 + 테스트 데이터 정리. Auth 설정은 Stage 5.2 상태(`site_url=http://127.0.0.1:4173` 등) 그대로.
- 작업 산출물에서 액세스 토큰/JWT 패턴 0건.

## 6. 서버 커넥터 세션 계약 — SEC-I02 (2026-12-27 · fail-closed)

`window.__TASTECARD_V3_SERVER__ = { connect: async () => conn }` 을 주입하는 호스트(서버 커넥터)는 아래 계약을 지켜야 합니다. **실제 GoTrue·실서버 커넥터로의 검증은 D9 보류(로컬 스텁 커넥터만 검증)**.

| 필드 | 계약 | 위반 시 |
|---|---|---|
| `conn.session` | **필수**. `() => SessionSnapshot` (권장 — 매 호출 현재 세션을 읽는다) 또는 `SessionSnapshot` 객체 | 없으면 `host.session()` 이 `{userId:null}` → 로그아웃 화면(fail-closed). `seed[0]`/`conn.viewer` 폴백 금지 |
| `SessionSnapshot` | `{ userId: '<비어 있지 않은 문자열>', isPermanent?, handle? }` = 유효 · `{ userId: null }` = 로그아웃 · 동기 값만 허용 | `null`/`undefined`/원시값/배열/빈 객체/userId 누락/Promise·thenable 반환 → 검증 불가 → 무효 |
| 만료·폐기 | `expired:true` · `valid:false` · `revoked:true` · `signedOut:true` · `expiresAt`/`expires_at`/`exp`/`notAfter`/`not_after`(과거·파싱 불가) → 무효 | 로그아웃 화면 |
| 정적(캐시) 세션 객체 | `conn.session` 이 함수가 아닌 객체일 때는 **만료 시각이 미래로 명시된 경우만** 허용 | 만료 시각 없는 정적 객체 = 신선도 확인 불가 → 무효 |
| `conn.viewer` | 부트 시 표시용 스냅샷(이름·카드) — 세션 유효성 판단에 쓰지 않는다. `userId` 필수 | 뷰어 없음 → 보호 화면 없이 로그아웃 화면 |
| 사용자 정합성 | `session.userId === conn.viewer.userId` 여야 한다(재로그인·사용자 변경은 `connect()` 재호출로 새 `conn` 을 준다) | 불일치 → 무효 → 로그아웃 화면 |
| `conn.auth.onChange(cb)` | 선택. `'SIGNED_OUT'` → 보호 DOM 즉시 제거. `'SIGNED_IN'`·`'USER_UPDATED'`(로그아웃 상태 + 세션 유효) → `resumeAfterLogout()` 으로 재연결 | 이벤트 누락돼도 `sessionValid()` 실패 시 라우팅(`show`) · `visibilitychange` · `pageshow(persisted)` · `online` · Menu Guide 재조회·복사·공유 직전에서 보호 화면 차단·제거 |

- 구현: `v3/app.js` `connectorSessionSnapshot()` · `sessionValid()` · `applyServerConn()` · `host.session`. 회귀: `tests/v3/sec_i01_04_browser.py` S02 섹션 · 기존 `tests/v3/stage55_session_logout_browser.py` 23.
