# TasteCard v3.0 — 브랜치 안내

> 이 문서는 `feat/v3.0`(v3 통합 브랜치)의 **작업 규칙과 확정 사항**만 담습니다.
> 아키텍처 분석·설계 근거는 Phase 0 제안서(2026-12-17, 픽희 → 짚희·가상테스터A 님)에 있고,
> API 계약의 살아있는 문서는 짚희가 쓰는 `v3/docs/v3-api-contract.md` 입니다.

- 만든 날: 2026-12-17 · Phase 1 반영: 2026-12-18 · **Stage 3 반영: 2026-12-18** · **Stage 4A.1 반영: 2026-12-18** · **Stage 4A.2 반영: 2026-12-18** · **Stage 4B.3 통합 반영: 2026-12-23** · **Stage 5.4 보안 검증 반영: 2026-12-23** · **Stage 5.4.2 반영: 2026-12-24**
- 분기 기준: `main` = v2.4 3단계 + 정리 커밋 (`8efbef6`) → 2026-12-18 `main`(Turnstile 준비) 병합
- 이 브랜치의 목적: **v2.4는 그대로 두고**, v3 파일은 전부 `v3/` 아래에 **추가만** 한다.
- 스키마 파일은 **한쪽만** 바뀝니다: v2.4는 `supabase_schema.sql`, v3는 `v3/schema_v3.sql`.
  같은 파일을 두 브랜치가 동시에 고치지 않습니다.

---

## 1. 브랜치 구조 · 파일 소유 경계

```
main                     ← v2.4 안정. 배포 = https://jeune-kim.github.io/tastecard/
 └─ feat/v3.0            ← v3 통합(픽희 커밋). v3 미리보기 배포
     └─ feat/v3.0-jj     ← 짚희 작업. 신규 파일만. PR로 feat/v3.0에 제출
```

| 규칙 | 내용 |
|---|---|
| `main` | v2.4 코드만. v3 파일(`v3/**`) 금지 |
| `feat/v3.0` | 픽희 통합. 기존 파일(`index.html`·`app.js`·`storage.js`·`config.js`·`styles.css`·`tests/e2e.py`·`.github/workflows/ci.yml`) 수정은 여기서만 |
| `feat/v3.0-jj/(주제)` | 짚희. **신규 파일만**. `main`·`feat/v3.0` 직접 커밋 금지 |
| 따라잡기 | v2.4 수정은 `main` 먼저 → 주 1회 `git merge --no-ff main` → `feat/v3.0` |
| 머지 | `feat/v3.0` → `main` 은 v3.0 GA 결정 시점에 한 번에 |
| PR 반려 조건 | 아래 "짚희 소유" 목록 밖의 기존 파일이 PR에 포함되면 반려 |

### 픽희 소유 (기존 파일 수정 + 통합)

`index.html` · `styles.css` · `app.js` · `storage.js` · `config.js` · `supabase_schema.sql` ·
`_headers` · `tests/e2e.py` · `tests/sql/*` · `tests/concurrency/*` · `.github/workflows/ci.yml` ·
`.gitignore` · `README.md` · `migrations/**`

v3 신규(픽희): `v3/schema_v3.sql`, `v3/store-v3.js`(어댑터), `v3/README.md`, `migrations/v3.0/**`

### Phase 1 구현 파일 (픽희, 2026-12-18)

| 파일 | 내용 |
|---|---|
| `v3/schema_v3.sql` | Phase 1 + **Stage 3 + Stage 4A.1 + Stage 4A.2** 구현 — 테이블 16 · RPC 50+ · RLS · 권한 · 감사 · Archive · 만료/정리 · 이름 검색 opt-out · 모임 내 차단 RLS 헬퍼 교체 |
| `v3/store-v3.js` | 실제 어댑터(계약 메서드 ↔ `tastecard_v3_*` RPC, Tc3Error 정규화). Stage 4A.1: `privateRecords.removeFromGroup`, `requests.list` 상태 필터·counts, 검색 기본 mode `both` |
| `v3/PHASE1-INTEGRATION.md` | 계약↔서버↔어댑터 매핑, 서버 강제 규칙, 짚희 전달 검토 사항 |
| `v3/ARCHIVE-BLOCK-STAGE3.md` | **Archive DB 스키마·RPC 계약 초안**, Block 단일 트랜잭션 규칙, 확정 전 기본값 |
| `v3/STAGE3-INTEGRATION.md` | Stage 3 계약 매핑·테스트 결과·짚희 확인 사항·실환경 상태 |
| `v3/STAGE4A-INTEGRATION.md` | Stage 4A 통합 전 협의 6건에 대한 서버·어댑터 반영·답변 |
| `v3/STAGE4A1-INTEGRATION.md` | **Stage 4A.1 통합 검토** — 정책 정정(검색 opt-out)·서버 검토 7건·호스트 브리지 계약·검수 결과 |
| `v3/STAGE4A2-INTEGRATION.md` | **Stage 4A.2 통합 검토** — 모임 내 차단 정책(서버 강제·경로 전수점검·호스트 플래그 `hide_cards`) · 통계 역추론 분석·보호 방안 제안 · 요청 이력 90일 확정·검증 · 짚희 체크리스트 |
| `migrations/v3.0/{README.md,verify.sql}` | 적용·롤백·확인 쿼리·`pg_cron` 3잡(UTC) |
| `tests/sql/run_v3_sql_tests.py` | v3 SQL 199 checks (Phase 1 + Stage 3/4A/4A.1 정책 · Realtime publication · 스키마 버전 3.0 · §15 보호 조건 · opt-out 마이그레이션) |
| `tests/sql/run_v3_stage3_tests.py` | v3 Stage 3 SQL 327 checks (§16 Stage 4A.1 · §17 Stage 4A.2 모임 내 차단 · §18 요청 이력 90일 경계 포함) |
| `tests/concurrency/run_v3_concurrency_tests.py` | v3 다중 세션 경쟁 55 checks (실제 PostgreSQL · §4 모임 조회↔차단 동시 실행 포함) |
| `tests/v3/adapter_cases.js` + `adapter.test.mjs` + `adapter_browser.py` | 어댑터 계약 45 cases (Node·Chromium 공용 · Stage 4A.2 3건 포함) |
| `tests/v3/storage_otp_browser.py` | storage.js 이메일 OTP 20 checks (verifyOtp email 필수 · email_change/email · 오류 매핑) |
| `tests/v3/host_bridge_browser.py` | `TasteCardHost` 호스트 브리지 25 checks (모임 생성·참여·열기, Chromium) |

### 짚희 소유 (신규 파일 17개 — PR로 제출)

| # | 파일 | Phase |
|---|---|---|
| 1 | `v3/ui/request-flow.js` | 2 |
| 2 | `v3/ui/following-directory.js` | 3 |
| 3 | `v3/ui/notes-groups.js` | 3 |
| 4 | `v3/ui/viewer-permissions.js` | 2 |
| 5 | `v3/ui/discovery-search.js` | 2 |
| 6 | `v3/logic/search-filter.js` | 3 |
| 7 | `v3/logic/allergy-state.js` | 2 |
| 8 | `v3/logic/follow-state.js` | 2 |
| 9 | `v3/styles/v3-network.css` | 2~3 |
| 10 | `v3/mock/memory-adapter.js` | 1 |
| 11 | `v3/docs/v3-api-contract.md` | 1 |
| 12 | `v3/docs/v3-privacy-policy-draft.md` | 2 |
| 13 | `v3/docs/v3-user-guide.md` | 3 |
| 14 | `tests/v3/fixture.html` | 1 |
| 15 | `tests/v3/logic.test.mjs` | 2 |
| 16 | `tests/v3/contract.test.mjs` | 1 |
| 17 | `tests/v3/ui.spec.py` | 2 |

- 모듈 골격은 **UMD-lite**(`module.exports` 있으면 node, 없으면 `window.TasteCardV3.*`) — 브라우저·`node --test`·Playwright 픽스처에서 같은 파일을 씁니다.
- 짚희 모듈은 `adapter`·`host`·`viewer` 만 받아 그립니다. `supabase`·`fetch` 직접 호출, `localStorage` 접근, `location.hash` 직접 조작 금지.
- `styles.css` 수정 금지. `v3/styles/v3-network.css` 에 `tc3-` 접두 클래스만, 기존 토큰(`var(--ink)`)만 사용.

---

## 2. 확정된 정책 (2026-12-17)

| # | 항목 | 확정 내용 |
|---|---|---|
| 1 | **회원 인증** | **이메일 6자리 OTP(코드) 우선.** Google 로그인은 이후 단계에서 추가. 매직링크는 쓰지 않음 — 카카오톡 인앱 브라우저에서 링크가 외부 브라우저로 열리면 익명 세션이 끊깁니다 |
| 2 | **계정 복구** | 연결한 이메일로 **코드 재전송** + **1회용 복구 코드**(발급은 선택, 해시로만 저장, 사용 시 무효). 복구 코드에는 사용 횟수 제한 |
| 3 | **고유 ID(핸들)** | **3~24자 `[a-z0-9_]`**, 중복 불가, 사용자 지정 + **자동 제안**. 이메일을 ID로 쓰지 않음(검색으로 이메일 노출 방지) |
| 4 | **익명 흐름 유지** | 모임 개설·참여·모임 카드 저장은 **계정 없이 v2.4와 똑같이** 동작. v3 기능(프로필·팔로우·메모·그룹)만 정식 계정이 필요 |
| 5 | **연결 방식** | 익명 세션에 이메일 identity 를 연결 → **`user_id` 유지**(기존 모임 카드·멤버십 그대로). 연결 후 `refreshSession()` 필수 |
| 6 | **서버 판정** | v3 쓰기 RPC 는 **JWT 클레임이 아니라 `auth.users.is_anonymous` 컬럼**을 검사. 모든 v3 쓰기 첫 줄에서 `tastecard_v3_require_permanent()` |
| 7 | **알레르기** | 저장은 3상태(`listed`/`none`/`unknown`), 상대에게 보이는 값은 `disclosed`/`explicit_none`/`not_disclosed`. **미공개를 "없음"으로 승격 금지**(집계에서도 다른 칸) |
| 8 | **함수 이름** | 모든 v3 함수는 **`tastecard_v3_` 접두** — v2.4의 자동 권한 차단 트리거·권한 감사가 `public.tastecard\_%` 에만 걸리기 때문. `tc3_` 같은 새 접두어 금지 |
| 9 | **민감정보 위치** | 연락처·알레르기는 `profile_sensitive`(소유자만 SELECT). 상대에게는 RPC(`tastecard_v3_get_shared_profile`)가 권한 확인 후 **필드 단위로 잘라서** 반환. UI 숨김으로 권한을 만들지 않음 |
| 10 | **로컬 저장 금지** | 팔로우·메모·그룹은 localStorage 에 저장하지 않음. 로컬은 "내 명함 초안"까지만 |
| 11 | **90일 익명 정리** | v3 데이터(프로필·팔로우·요청·메모·그룹·차단)가 하나라도 있으면 **삭제하지 않음**(v2.4 정리 함수에 `NOT EXISTS` 조건 추가, GA 시점 반영) |
| 12 | **v3 프로젝트 분리** | v3 스키마는 **별도 Supabase 프로젝트**(`ap-northeast-2`)에만 실행. v2.4 운영 프로젝트·cron 에 영향 없음 |
| 13 | **키** | `config.js` 의 Supabase 키는 **빈 값 유지**(공개 배포 = 데모 모드). 테스트·미리보기용 키는 저장소에 커밋하지 않고 `config.local.js`(gitignore)로 주입 |

### Phase 1 에서 구현하며 확정한 세부 규칙 (서버가 강제, 테스트로 고정)

| # | 규칙 |
|---|---|
| 14 | **요청 단계 임시 공개와 지속 권한 분리** — `follow_requests.disclosure_*` 는 pending 요청 화면 투영에만 쓰이고, 승인 시 권한은 승인자가 고른 값으로만 `follow_permissions` 에 기록(임시 공개 승계 없음) |
| 15 | **종결 즉시 회수** — 승인·거절·취소·차단에서 임시 공개 해제 + 요청 소개 행 삭제(보존 정책 확정 전 닫힌 기본값) |
| 16 | **팔로우 방향성** — `follows` 단방향, 승인은 요청 방향만 생성. `people.get` 은 비팔로워에게 취향 키를 만들지 않음 |
| 17 | **권한 회수** — 공개/수집 동의 철회 → 권한 즉시 false + 대기 요청 임시 공개 해제, 팔로워 제거·언팔로우 → CASCADE + RLS 차단, 차단 → 양방향 관계·대기 요청 정리 + 재요청 차단 |
| 18 | **완료 응답 규약** — 예외를 던지면 시도 기록이 롤백되어야 하는 복구 확인(`begin_recovery`)은 `ok:false` 로 정상 반환(카운터·rate 기록 커밋) |
| 19 | **복구 기능 기본 OFF** — `v3_settings.recovery_enabled='off'`. 복구 티켓은 세션을 만들지 않음(인증 우회 없음) |
| 20 | **RLS 헬퍼 최소 공개** — `tastecard_v3_blocked()` 만 authenticated 실행 허용(정책 평가용)하되, 호출자가 당사자일 때만 답을 줌 |

### Stage 3 에서 확정한 정책 (2026-12-18, 가상테스터A 님)

| # | 규칙 |
|---|---|
| 21 | **Archive 는 세 번째 영역** — Following·Followers 와 별도 RPC(`list_archive`). Unfollow·Remove follower 로 관계가 끝나면 마지막 기본 명함을 **같은 트랜잭션**에서 보존 |
| 22 | **보존은 사전 동의가 있을 때만** — `archive_consents.allow_archive` 기본 false. 동의 없으면 행은 두되 명함 값(카드·이름·핸들)은 **저장하지 않음**(`card_status='not_consented'`) |
| 23 | **Archive 에 연락처·알레르기 컬럼 없음** — 기본 명함 10필드만. 개인 메모·그룹은 별도 테이블이라 그대로 유지되고 Archive 화면이 join 해 보여 줌 |
| 24 | **동의 철회·명함 삭제는 즉시 파기** — 철회 시 `revoked`, 명함 삭제 시 `purged`(card/name/handle null). 재동의해도 지운 스냅샷은 되살아나지 않음 |
| 25 | **차단은 한 RPC = 한 트랜잭션** — 양방향 팔로우 종료 · 양쪽 Archive 삭제 · 대기 요청 취소/임시 공개 회수 · 알림 미발송 · `blocks.list`/해제 · 해제 시 자동 복구 없음 |
| 26 | **차단 사실 은닉** — `blocked` 코드 제거. `people.get`·`send` 는 `not_found`(없는 상대와 코드·문구 동일), 관계 작업은 `not_followed`/`permission_denied` |
| 27 | **차단 경쟁 조건 차단** — 당사자 쌍 advisory xact lock + `archive_entries` 트리거(차단 관계면 조용히 버림) |
| 28 | **정책 버전은 서버 권위** — `policy_version()`(=`v3_settings.consent_version`). 클라이언트가 보낸 값이 다르면 `policy_version_mismatch`, 구버전 동의로는 새 문구 동의 불가(`reconsent_required`) |
| 29 | **이름 검색은 기본 허용(opt-out) — 2026-12-18 정정** — `profile_cards.searchable` 기본 true. 본인이 `set_searchable(false)` 로 끌 수 있고, 그 선택은 `searchable_explicit` 로 기록(명시적 비공개는 정책 전환 마이그레이션에서도 유지). 결과는 최소 5필드 |
| 30 | **요청 만료 30일** — `follow_request_ttl_days` (0=끔). 목록 조회가 지연 만료 + cron 이 정리. 종결 요청은 `intro`·`sourceGathering` 키를 만들지 않음 |
| 31 | **정리 함수는 service_role 전용** — `expire_requests`·`prune_private_data` 는 authenticated 실행 불가 |
| 32 | **차단 중 개인 메모 (Stage 3.1 코드 고정·Stage 4A.1 확장)** — 조회(`notes.get`)·삭제(`notes.remove`) 허용, 저장 계열(`notes.save`·`saveNoteWithGroups`·`groups.setForPerson`·`groups.setMembers`)은 `not_followed`. `privateRecords.list/remove` 는 **차단된 상대 또는 관계 종료 후 비팔로우(차단 해제 직후 포함)** 상대의 내 메모·내 그룹 소속 관리. 그룹 하나만 빼기는 `privateRecords.removeFromGroup`. 현재 Following·Archive 로 관리 중인 상대(`can_note=true`)는 `not_blocked` |
| 33 | **동의 철회·명함 삭제 ↔ Archive 생성 직렬화 (Stage 3.1)** — `lock_archive_subject` 로 같은 줄에 섭니다. 차단 가드 트리거는 INSERT 시 쌍 잠금을 먼저 잡습니다 |
| 34 | **거절 뒤 재요청 대기 30일 (Stage 4A 확정)** — `v3_settings.reject_retry_days`(0=끔), `send_follow_request` 가 `retry_later` 반환 |
| 35 | **`subscribe(handler)` 최종** — handler 함수 하나. `{onChange}` 객체 호출도 허용. 이벤트는 `{type, at, payload:{userId,changed,action}}` 이며 UI 는 내용에 의존하지 않고 재조회 |
| 36 | **이름 검색 opt-out 전환 마이그레이션 (Stage 4A.1)** — `v3_settings.search_opt_out_migrated` 마커로 1회 실행. 명시적 선택 유지, 미설정 기본값만 허용으로. **Archive 보존 동의(`archive_consents`)는 별개·기본 비허용(false) 유지** |
| 37 | **privateRecords 범위 확장 (Stage 4A.1)** — 목록 항목 `{userId, note|null, updatedAt|null, groups:[{id,name}]}`. 차단 해제 뒤 비팔로우·그룹만 있는 기록도 조회/삭제/그룹 해제 가능. 대상 판정은 `not can_note` |
| 38 | **요청 상태 조회·지연 만료 (Stage 4A.1)** — `list_follow_requests` 에 `p_status` 필터·`counts` 추가. 상태는 `pending·accepted·rejected·cancelled·expired`(취소는 `cancelled` 표기). 만료된 대기 요청은 승인·거절·취소·공개 변경 불가(`invalid_input`), 재요청 시 지연 만료 후 새 요청 |
| 39 | **요청 이력 보관 기간 설정 (Stage 4A.1·4A.2 확정)** — `v3_settings.follow_request_history_days=90`(**확정**, 0=삭제 안 함). `prune_private_data` 가 읽어 종결 요청을 `responded_at`(없으면 `created_at`) 기준 90일 경과 시 삭제(89일 유지). 종결 즉시 회수되는 소개·임시 공개는 보관 기간과 무관하게 남지 않고, 정리 함수가 잔여분도 다시 씻어냅니다(`terminalRequestDisclosures`) |
| 40 | **호스트 브리지 (Stage 4A.1·4A.2)** — `app.js` 의 `TasteCardHost`(= `TasteCardCore.host`): `openGathering(slug)` · `openGatheringCreate()` · `createGathering()` · `joinGathering()` · `openJoinGathering()` · `navigate(mode,params)` · `toast` · `confirm` · `on/off`. **`host.flags.gatheringBlockPolicy = 'hide_cards'`**(Stage 4A.2 — 차단해도 멤버십·인원 수 보존, 차단 당사자간 카드·민감정보만 서버 비노출). `host.version = '4A.2'` |
| 41 | **모임 내 차단 정책 (Stage 4A.2 최종 확정)** — 차단해도 `gathering_members`·`cards` 소유·실제 인원수(`list_gatherings.memberCount`)는 유지(자동 강제퇴장 없음). 모임 안에서도 차단 당사자(양방향)끼리는 상대의 개별 명함·연락처·알레르기를 볼 수 없음(오류 없이 0행 — 차단 사실 미노출). `v3/schema_v3.sql` 11d-2 장이 v2.4 RLS 헬퍼 `tastecard_can_read_card/contact/allergy` 를 같은 시그니처로 교체(blocks 판정 추가) — `cards`·`card_contact`·`card_allergy`·`cards_view`·Realtime(`cards`) 모두 적용. v2.4 단독 프로젝트·`supabase_schema.sql` 파일은 변경 없음 |
| 42 | **모임 목록 차단 메타데이터** — `tastecard_v3_list_gatherings.lastActivityAt` 은 차단 당사자(양방향)의 카드 갱신 시각을 제외해 계산. `memberCount` 는 실제 인원 그대로. `tastecard_v3_block_user` 응답에 `gatheringPolicy:'hide_cards'` 추가(`notified:false` 유지) |
| 43 | **모임 통계 역추론** — 서버 집계 RPC 는 없고 통계는 클라이언트가 RLS 로 걸러진 `cards_view` 행으로만 계산(숨긴 카드가 집계에 섞여 `전체 집계 − 보이는 카드` 로 역산되는 경로 없음). UI 보호 방안(k-익명성 임계치·분모=보이는 카드·민감 집계 분리·인원수와 카드 수를 나란히 표기하지 않기)은 `STAGE4A2-INTEGRATION.md` §4 |
| 44 | **v2.4 RLS 헬퍼 교체와 권한** — `CREATE OR REPLACE` 에도 v2.4 이벤트 트리거(`tastecard_protect_new_functions_trg`)가 걸려 authenticated 실행 권한을 회수하므로 11d-2 장에서 `GRANT EXECUTE ... TO authenticated` 재부여(anon 불가). `blocks_blocked_idx (blocked_id, blocker_id)` 추가 |

---

## 3. API 계약 추가분 (짚희 협의, 2026-12-17)

Phase 0 제안(§7)에 더해 아래가 확정·추가되었습니다. 최종 시그니처·DTO 는
`v3/docs/v3-api-contract.md`(짚희)에서 확정하고, 변경 시 이 표도 함께 갱신합니다.

| # | 추가/변경 | 계약 |
|---|---|---|
| 1 | **`listGatherings`** | 내 모임 목록 API. v2.4에는 단건 조회(`getGathering`)만 있고 목록이 **없음** → `adapter.gatherings.list({ cursor, limit })` → `{ items: GatheringSummaryDTO[], nextCursor }` (제목·slug·상태·역할(방장/멤버)·인원·생성/만료일·마지막 활동) |
| 2 | **이중 검색** | `adapter.search.profiles({ query, mode, cursor, limit })` — **이름 부분일치 + 핸들 일치/부분일치**를 함께 조회하고 `matchKind: 'handle' \| 'name'` 으로 구분해 반환. 반환 필드는 `userId`·`handle`·`displayName`·`matchKind`·`relationship` **뿐**(취향·연락처·알레르기·이메일 불포함) |
| 3 | **요청 단계 임시 조회 뷰** | 팔로우 **승인 전**에는 `adapter.people.get(userId)` 가 `RequestStageViewDTO` 를 돌려줍니다 — 요청자/대상자 모두 **이름·핸들·요청 소개(intro)·출처 모임**까지만. 취향 카드 전문·연락처·알레르기·메모는 **키 자체가 없음** |
| 4 | **승인 후 팔로우 뷰** | 승인 뒤에는 같은 호출이 `SharedProfileDTO`(취향 카드 + `contact`/`allergy` 상태 + `myNote`/`myGroups`)를 돌려줍니다. 두 DTO 를 구분하는 필드는 `view: 'request_stage' \| 'following'` |
| 5 | **`approveFollowRequest` 원자 처리** | 승인은 **한 RPC 로 원자적**으로: ① `follows` 생성 ② `follow_permissions` 를 **같은 트랜잭션에서** 함께 확정(연락처·알레르기 공개 여부를 승인 시점 인자로 받음, 기본 둘 다 `false`) ③ 요청 상태 `accepted` ④ 감사 이벤트 기록. 중간 상태(팔로우는 있는데 권한 행 없음)가 생기지 않음 |
| 6 | **`tastecard_v3_` 접두 필수** | 신규 함수·RPC·트리거 함수 전부 `tastecard_v3_` 로 시작(정책 8). 새 함수가 PUBLIC 에 열린 채 태어나지 않게 하는 유일한 방법 |

매핑(Phase 0 §7.4 ↔ 확정 이름):
`requests.send` → `tastecard_v3_send_follow_request` ·
`requests.respond('accept')` → `tastecard_v3_approve_follow_request`(공개 범위 인자 포함) ·
`requests.respond('reject')` → `tastecard_v3_reject_follow_request` ·
`following.list` → `tastecard_v3_list_following` · `gatherings.list` → `tastecard_v3_list_gatherings`

---

## 4. 아직 정해지지 않은 것 (코드는 닫힌 쪽으로 동작)

Phase 0 제안서 8.1·8.2 의 나머지 항목입니다. **정해지기 전에는 기능을 숨기거나 비공개 기본값**으로 둡니다.

| 항목 | 결정 전 기본값 |
|---|---|
| 알림 방식 | 배지·이메일 없음(목록에서만 확인) |
| 맞팔로우 정책 | 단방향(요청→승인)만, "서로 팔로우" 표시는 Phase 2 |
| 요청 소개 보존기간 | 거절·취소·만료 즉시 삭제(승인 시 `met_context` 1줄만 관계 메모로 복사) |
| 검색 노출 범위 | **2026-12-18 확정: 이름 검색은 기본 허용(opt-out), 본인이 끄면 `searchable=false`**(`set_searchable`). 핸들 검색은 항상. 예전 기본 비허용으로 되돌리려면 `v3_settings.search_name_policy='opt_in'` |
| Archive 보존 동의 기본 | **미동의(false)** — 이름 검색 정책과 별개(Stage 4A.1에서도 기본 비허용 유지) |
| 종결 요청 이력 보관 | **`follow_request_history_days=90` 확정 (Stage 4A.2)** — 종료(`responded_at`, 없으면 `created_at`)부터 90일, 89일 유지, 0=삭제 안 함. `reject_retry_days=30` 유지·독립 |
| 차단 정책 | **Stage 4A.2 최종 확정**: 모임 멤버십·카드 소유·인원 수는 유지하고, 차단 당사자(양방향)끼리는 모임 안에서도 상대 카드·민감정보 비노출(서버 RLS 강제, 차단 사실 미노출) + 양방향 팔로우 즉시 삭제 + 양쪽 Archive 삭제 + 재요청 차단 + 차단 알림 없음 |
| 차단 시 개인 메모·그룹 | 지우지 않고 보존. Archive 목록·상세에서 제외. 차단 중 조회·삭제는 허용, 저장은 `not_followed`(Stage 3.1 테스트 고정) |
| v3 프로필 알레르기 동의 | v2.4와 같은 2단계 유지 |
| 탈퇴 시 인맥 데이터 | 내 명함·권한 즉시 삭제, 팔로워 메모는 이름만 남기고 삭제 · **Stage 5.4.2: 호스트 모임 종료·초대 무효(승계 없음) · 참석 모임 전부 탈퇴(모임 카드·연락처·알레르기·멤버십) · 상대 Archive 내 스냅샷은 `purged` 보존 · Auth 세션/Refresh Token 폐기 · Auth 계정 행 삭제(기존 JWT 즉시 차단)** |
| 19세 자기확인 | v3 프로필 생성 시 1회 요구 |
| 운영 플랜 | 무료 플랜(Closed Beta 규모) |

`config.js` 의 `V3` 블록은 결정 전까지 `null`/`false` 이고, UI 는 `host.flags` 로 숨깁니다.
Stage 3 에서 `V3: { enabled:false, schemaExpect:'3.0-stage3', auth:{methods:null}, search:{minQueryLength:2, policy:null}, notify:null, retention:{followRequestIntroDays:null, archiveConsentDefault:false, requestTtlDays:30} }` 로 갱신했습니다(기능은 여전히 닫힘).

---

## 5. 다음 단계 (2026-12-18 기준)

1. ~~픽희: `v3/schema_v3.sql` Phase 1~~ → **완료**(테이블 14 · RPC 30 · 테스트 164)
2. ~~픽희: 어댑터 `v3/store-v3.js` + `storage.js` 노출(`rpcRaw`·`ensureSessionInfo`·`auth`)~~ → **완료**(어댑터 24)
3. 짚희: `v3/PHASE1-INTEGRATION.md` 4-1 의 7개 항목 회신 → mock·UI 를 서버 규칙에 맞춤 (서버 쪽 처리는 Stage 3 에서 완료 — `v3/STAGE3-INTEGRATION.md` §6)
4. ~~픽희: 메모·그룹 RPC · `gatherings.list` 백엔드 · Archive · Block 강화 · 이름 검색 동의~~ → **완료**(Stage 3, SQL 136 · 어댑터 36)
5. 짚희: Stage 3 패키지(`tastecard-jj-stage3.zip`) 도착 → `v3/STAGE3-INTEGRATION.md` §4 의 8개 확인 항목 회신
6. 픽희: v3 프로젝트(`tastecard-seoul-v3`) 생성 후 `migrations/v3.0` 적용·`pg_cron` 3잡 등록·실환경 REST 테스트
7. `.github/workflows/ci.yml` 은 2026-12-18 `main` 에 커밋되어 원격에 있습니다(Actions 활성). **현재 ci.yml 은 v2.4 3개 스위트만 실행하며 v3 스위트 단계는 아직 없습니다**(Stage 3.1 확인 — 문구 정정). 추가는 별도 결정·커밋 필요.
8. Stage 4A(짚희, mock) 통합 전 협의 6건 → `v3/STAGE4A-INTEGRATION.md` 에 보안·반영 결과 정리
9. ~~픽희: Stage 4A.1 — 이름 검색 `opt-out` 전환 · 서버 검토 7건 · 호스트 브리지~~ → **완료**(2026-12-18 · `v3/STAGE4A1-INTEGRATION.md`, 호스트 25 checks 포함)
10. 짚희: Stage 4A.1 프론트엔드(3메뉴 개편) → `v3/STAGE4A1-INTEGRATION.md` §1~§6 계약·호스트 브리지로 연결
11. ~~픽희: Stage 4A.2 — 모임 내 차단 정책(RLS 헬퍼 3개 차단 강제·`gatheringBlockPolicy='hide_cards'`) · 요청 이력 90일 확정·경계 검증 · 통계 역추론 분석~~ → **완료**(2026-12-18 · `v3/STAGE4A2-INTEGRATION.md`, SQL 327 · 동시성 55 · 어댑터 45)
12. 짚희: Stage 4A.2 — 모임 내 차단 문구·통계 보호(k-익명성·분모 표기)·`gatheringBlockPolicy='hide_cards'` 반영 → `v3/STAGE4A2-INTEGRATION.md` §7 체크리스트
13. ~~픽희: **Stage 4B.3 — 4A.7 기능 전수 보존 + 4B.3 디자인(A+D · Deep Teal) 통합**~~ → **완료**(2026-12-23 · `v3/docs/STAGE4B3-INTEGRATION.md` · UI 회귀 188 checks)
13b. ~~픽희: **Stage 4B.3 짚희 P0·P1 수정**~~ → **완료**(2026-12-23 · 참석자별 모임 명함 색 소유권 · Archive 파기 정합성 · P1-1..9 · `v3/docs/STAGE5-PREPARATION.md` · `v3/docs/V3-CI-PLAN.md` · UI 213 · 어댑터 57 · 마이그레이션 PGlite 91 · 동시성 14)
13c. ~~픽희: **Stage 4B.3 2차 검토 R-01~R-03 수정**~~ → **완료**(2026-12-23 · R-01 Archive CHECK NULL/타입 강제 · R-02 `p_expected_version` 필수(어댑터·목업·UI 포함) · R-03 잠금 순서 `gatherings→gathering_members→cards` 통일·동시성 5모드 · UI 214 · 어댑터 58 · 마이그레이션 PGlite 116 · 동시성 40×4회)
13d. ~~픽희: **Stage 5.4 보안 검증 · Realtime publication 축소 · 재조회 갱신**~~ → **완료**(2026-12-23 · `v3/docs/STAGE54-INTEGRATION.md` · 11항목 실서버 검증 · 5개 테이블 publication 제외 · `ServerAdapter.createRealtime` · `visibilitychange` 재조회 · v3 SQL 202 · realtime adapter 7 · 로컬 스위트 1648/0)
13e. ~~픽희: **Stage 5.4.1 보안 보완 · Private Broadcast · 모임 내 차단 양측 표시(roster)**~~ → **완료**(2026-12-24 · `v3/docs/STAGE541-INTEGRATION.md` · `jwt_exp` 3600→900 적용·재검증 · RT 재사용 원인 규명(GoTrue v2.200.0 부모 토큰 예외·10초 간격) · 기존 JWT 접근 행렬 · v3 publication 0개 + `realtime.send` 신호 + `realtime.messages` RLS(세션 생존 확인) · roster RPC · v3 SQL 225 · realtime adapter 10 · 로컬 스위트 1674/0)
13f. ~~픽희: **Stage 5.4.2 계정 삭제 보안 보완(P0) · 모임 날짜·설명 DTO · 5.4.1 추가 검토 실측**~~ → **완료**(2026-12-24 · `v3/docs/STAGE542-INTEGRATION.md` · `migrations/v3.0/stage542_account_deletion_security.sql` · `stage542_gathering_datetime_dto.sql` · 호스트 종료·초대 무효·참석 전 모임 탈퇴·세션/RT/계정 폐기·멱등 · 기존 JWT 20개 호출 차단 · v3 90체크·동시성 19 · UI 234 · 로컬 1775/0·동시성 141/0)

14. Stage 5: `migrations/v3.0/stage4b3_theme_color_draft.sql` 검토·적용(별도 테스트 환경) · 실 OTP·멀티유저 동기화·Realtime·실 RLS/서버 권한 검증
15. iOS/iPadOS Safari 실기기 확인 → `v3/docs/STAGE4B3-IOS-SAFARI-CHECKLIST.md`

---

## 6. Stage 4B.3 통합 (2026-12-23) — `feat/v3.0`

- 앱 진입점: **`v3/index.html`** (기본 가상 데이터 전용 · 외부 요청 0 · CSP `script-src 'self'`). Stage 5.3: 호스트가 `window.__TASTECARD_V3_SERVER__` 를 주입하면 실제 서버 어댑터(`v3/server-adapter.js`)로 연결
- 문서: [`v3/docs/STAGE4B3-INTEGRATION.md`](docs/STAGE4B3-INTEGRATION.md) · [`STAGE4B3-IOS-SAFARI-CHECKLIST.md`](docs/STAGE4B3-IOS-SAFARI-CHECKLIST.md)
- DB 초안(실행 금지 · 개정 2): [`migrations/v3.0/stage4b3_theme_color_draft.sql`](../migrations/v3.0/stage4b3_theme_color_draft.sql) · 롤백 [`stage4b3_theme_color_rollback_draft.sql`](../migrations/v3.0/stage4b3_theme_color_rollback_draft.sql) · [`stage4b3-impact-analysis.md`](../migrations/v3.0/stage4b3-impact-analysis.md) · [`STAGE5-PREPARATION.md`](docs/STAGE5-PREPARATION.md) · [`V3-CI-PLAN.md`](docs/V3-CI-PLAN.md)
- 파일: `v3/app.js` · `v3/boot.js` · `v3/theme.js` · `v3/share-png.js` · `v3/styles/v3-network.css` · `v3/logic/search-filter.js` · `v3/mock/memory-adapter.js` · `v3/ui/{card-view,request-flow,relationship,viewer-permissions,discovery-search,following-directory,archive-directory,integration-settings,navigation-shell,room-view,menu-config}.js`
- 라우트: 4A.7 **18 라우트·19 화면 전부 보존** + Stage 4B.3 `theme`(명함 컬러) · `share`(공유 미리보기) = **20 라우트·21 화면**. 최상위 3탭(내 카드/내 모임/명함첩 — QA round 2 PO 확정) 유지
- 테마·컬러:
  - **앱 테마 8종**(Deep Teal 기본, Obsidian 포함)은 **설정(`settings`) 화면 안**에 배치. 사용자 자기 화면 전용(`localStorage` `tastecard.v3.appTheme.v1`) · 서버 전송 없음
  - **개인 명함 컬러 9종 + 자유 HEX**(`^#[0-9A-Fa-f]{6}$`, 대문자 정규화) · 라벨 `Custom (#RRGGBB)` · 프리셋 ✓ 해제. 저장: 프로필 `cardColor` + `localStorage` `tastecard.v3.cardColor.v1`
  - **모임 명함 컬러(개정)**: 참석자 각자의 모임 명함 행(`cards.card_color`)이 자기 색을 소유 — 호스트·참석자 모두 자기 카드 생성 시 개인 컬러 상속 → 이후 개인·다른 모임과 100% 독립 → **각자 자기 것만** 변경(호스트도 남의 색 불가 · 익명 게스트 가능). `myCardColor`/`myCardColorVersion` · `localStorage` `tastecard.v3.roomCardColor.v1` 은 모임×사용자 캐시(목업 전용)
  - **Archive 색 스냅샷(개정)**: `card` jsonb 안 `cardColor` 단일 출처 · preserved 만 보유 · 동의 철회·명함 삭제·차단 시 card 와 색 함께 NULL/행 삭제(DB CHECK 강제)
  - 글자색 자동 대비(상대휘도 0.179 임계값) · 의미 색상 알레르기 `#8C2B1D` / 경고 `#B64A35` 고정
- 어댑터 추가: `normalizeCardColor`·`CARD_COLOR_PRESETS`, `profile.setCardColor(color,{expectedVersion})`, `profile.save` cardColor 검증, `profile.get().cardColor`, `gatherings.setMyCardColor`·`myCardColor`/`myCardColorVersion` (서버 RPC 는 초안의 `tastecard_v3_set_card_color`·`tastecard_v3_set_my_gathering_card_color`). **R-02: expectedVersion 은 필수 숫자 — 없으면 `version_required` · 음수 `invalid_input`(어댑터·목업·UI 계약).** localStorage 캐시 복원은 목업 전용, 서버 DTO 우선
- 테스트(개정 3): `tests/v3/stage4b3_ui_browser.py` **214** · `tests/v3/adapter_browser.py` **58**(45+13) · `tests/sql/run_v3_stage4b3_migration_tests.py` **116**(PGlite 초안 검증) · `tests/concurrency/run_v3_stage4b3_concurrency_tests.py` **40**(초안 동시성 · 4회 반복) · 기존 스위트 전부 통과 — 결과는 통합 리포트 §7 · [`STAGE5-PREPARATION.md`](docs/STAGE5-PREPARATION.md)
- 정책: 기존 개인정보·접근제어 규칙 변경 없음. `v3/schema_v3.sql`·`supabase_schema.sql`·v2.4 파일·`config.js` 무변경.

## 7. Stage 5.3 통합 (2026-12-23) — `feat/v3.0`

- 문서: [`docs/STAGE53-INTEGRATION.md`](docs/STAGE53-INTEGRATION.md) — 7대 기능·모임 취향 6종 실서버 실측 결과·발견/미결·스크린샷 경로
- 로그아웃 정책(PO 확정): `storage.js auth.signOut()` 기본 `scope:'local'` · `auth.signOutAll()` = `scope:'global'` · 계정 설정 화면(`account` 라우트·21 라우트)에 `이 기기에서 로그아웃`(확인 없음) / `모든 기기에서 로그아웃`(**확인 모달**) 별도 버튼
- 실서버 UI 연동: `v3/server-adapter.js`(신규 · `StoreV3` + v2.4 모임 RPC + `cards_view`) · `v3/app.js` 서버 모드 부트(`__TASTECARD_V3_SERVER__`) · `storage.js selectRaw` · `store-v3.js` KNOWN_CODES(v2.4 모임 코드) · `mapError` hint 보존
- 서버 패치: `migrations/v3.0/stage53_anonymous_list_gatherings_patch.sql` — `tastecard_v3_list_gatherings` 를 `require_uid()` 로(익명 게스트 모임방 허용 · v3 원칙 #4). `v3/schema_v3.sql`·Stage 4B.3 초안/롤백에도 반영
- 테스트: UI 회귀 **223/223** · storage OTP **23/23** · 어댑터 58 · host 25 · v2.4 e2e 370 · PGlite v3 200 · stage3 328 · 4B.3 마이그레이션 116
- 정책·권한 변경 없음(위 익명 모임 목록 허용 제외). 운영 `main`·운영 DB·`tastecard-preview`·ci.yml 무변경
13g. ~~픽희: **Stage 5.4.3 최종 보안 보완**~~ → **완료**(2026-12-24 · `v3/docs/STAGE543-INTEGRATION.md` · `migrations/v3.0/stage543_final_security.sql` · 세션 생존 검증 전면(RPC 관문 3개·v3 정책 12·v2.4 정책 2·헬퍼 4) · 로그아웃 후 기존 JWT 35 RPC 403·REST 19테이블 0행·멀티기기 유지 · 메모 보존(PO 추가 승인: 내가 쓴 메모만 삭제 · 타인→나 보존 · followee FK 제거) · roster handle 로 콘솔 400 0 · publication 0개 · sessions_timebox Free 402 불가(설정 diff 0) · v3 SQL 227·stage3 329·5.4.2 92·5.4.3 51·UI 234·어댑터 58·OTP 23·bridge 25·realtime 11·v2.4 296·e2e 370 = 1,832/0 · 동시성 150/0 · CI success)
