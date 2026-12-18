# TasteCard v3 — Stage 3 통합 노트 (픽희 → 짚희·김지현 님)

- 작성: 2026-12-18 (픽희) · 브랜치 `feat/v3.0` (main 병합·배포 없음)
- 기준 계약: 짚희 Stage 3 API 계약 문서(Stage 1 + Stage 2 delta + Stage 3 delta) + 지현 님 확정 정책(Archive · Block 강화 · 이름 검색 분리)
- 설계·스키마 초안: [`ARCHIVE-BLOCK-STAGE3.md`](./ARCHIVE-BLOCK-STAGE3.md)
- 파일: `v3/schema_v3.sql` · `v3/store-v3.js` · `tests/sql/run_v3_stage3_tests.py` · `tests/v3/adapter_cases.js` · `migrations/v3.0/*`

---

## 1. 이번 단계에서 한 일

| 영역 | 내용 | 검증 |
|---|---|---|
| Phase 1 회신 반영 (4건) | `people.get` view 유지 + 요청 단계 소개는 **수신자만** · 차단 상대 `not_found` 은닉(코드/문구 동일) · `profile.setSensitive` 정책 버전 검증/재동의 · `requests.list` 종결 요청 키 생략 통일 | Stage 3 SQL 13 · Phase 1 SQL 168 |
| Archive | 테이블 2(`archive_consents`, `archive_entries`) · RPC 5 · RLS(소유자만) · 트리거(차단 가드) · 동의 없으면 값 미저장 · 철회/삭제 시 파기 | Stage 3 SQL §4~§7, §14 |
| Block 강화 | 단일 RPC 트랜잭션: 양방향 팔로우 종료 · **양쪽 Archive 삭제** · 대기 요청 취소/임시 공개 회수 · 알림 미발송 · `blocks.list`/해제 · 해제 시 복구 없음 · 쌍 잠금 + 트리거로 경쟁 조건 차단 | Stage 3 SQL §9~§10 |
| 메모·그룹 RPC | `get_note`/`save_note`/`remove_note` · `list_groups`/`create`/`rename`/`remove`/`set_group_members`/`set_groups_for_person` · `save_note_and_groups`(원자) | Stage 3 SQL §8 |
| 모임 목록 | `tastecard_v3_list_gatherings` (v2.4 에 없던 목록 API) — 역할·인원·상태·마지막 활동 | Stage 3 SQL §12 |
| 이름 검색 정책 | `set_searchable`(신규) · `search_name_policy='opt_in'` · 기본 false · 결과 최소 필드 유지 | Stage 3 SQL §11 |
| 요청 만료·개인정보 정리 | `expire_requests`(지연 만료 + cron) · `prune_private_data`(service_role) · TTL 30일 설정 | Stage 3 SQL §13 |
| 정책 버전 | `policy_version()`(서버 권위) · `profile_sensitive.policy_version/policy_consented_at` · `profile.get().policy` · `account_state.policy` | Stage 3 SQL §2 |
| 어댑터 | `archive.*` · `notes.*` · `groups.*` · `saveNoteWithGroups` · `blocks.list/unblock` · `profile.setSearchable` · `gatherings.list` 실제 RPC · `subscribe`(민감정보 없는 이벤트) | 어댑터 36 cases |

스키마 버전: `v3_settings.schema_version = '3.0-stage3'` (config.js `V3.schemaExpect` 동일).

---

## 2. 계약 ↔ 서버 RPC ↔ 어댑터 (Stage 3 추가분)

| 계약 | 서버 RPC | 어댑터 | DTO |
|---|---|---|---|
| `notes.get(userId)` | `tastecard_v3_get_note` | `notes.get` | `{userId, note, updatedAt}` |
| `notes.save(userId, note)` | `tastecard_v3_save_note` | `notes.save` | 위와 같음(빈 문자열 = 삭제) |
| `notes.remove(userId)` | `tastecard_v3_remove_note` | `notes.remove` | `{ok, removed}` |
| `groups.list()` | `tastecard_v3_list_groups` | `groups.list` | `GroupDTO[]` = `{id,name,sort,createdAt,memberCount}` |
| `groups.create(name)` | `tastecard_v3_create_group` | `groups.create` | `GroupDTO` |
| `groups.rename(id,name)` | `tastecard_v3_rename_group` | `groups.rename` | `GroupDTO` |
| `groups.remove(id)` | `tastecard_v3_remove_group` | `groups.remove` | `{ok, removed}` |
| `groups.setMembers(id,userIds)` | `tastecard_v3_set_group_members` | `groups.setMembers` | `GroupDTO` (전체 교체, 원자) |
| `groups.setForPerson(userId,groupIds)` | `tastecard_v3_set_groups_for_person` | `groups.setForPerson` | `{userId, groups}` (그 사람 소속만 delta) |
| (원자 결합) | `tastecard_v3_save_note_and_groups` | `saveNoteWithGroups(userId, note, groupIds)` | `{note, groups}` |
| `blocks.add` | `tastecard_v3_block_user` | `blocks.add` | `{ok, blocked, endedFollows, cancelledRequests, removedArchives, notified:false}` |
| `blocks.remove` / `unblock` | `tastecard_v3_unblock_user` | `blocks.remove` / `blocks.unblock` | `{ok, blocked:false, removed, restored:false}` |
| (목록) | `tastecard_v3_list_blocks` | `blocks.list` | `{items:[{userId,handle,displayName,blockedAt}], nextCursor,total}` |
| `gatherings.list({cursor,limit})` | `tastecard_v3_list_gatherings` | `gatherings.list` | `{items:[{id,slug,title,status,role,memberCount,createdAt,expiresAt,lastActivityAt}], nextCursor,total}` |
| (Archive) | `archive_consent_state`/`set_archive_consent`/`list_archive`/`get_archive`/`delete_archive` | `archive.consent/setConsent/list/get/remove` | `ARCHIVE-BLOCK-STAGE3.md` §3 |
| (이름 노출) | `tastecard_v3_set_searchable` | `profile.setSearchable` | `{ok, searchable, policy}` |
| (정책) | `tastecard_v3_get_my_profile().policy` · `account_state.policy` | `profile.get().policy` · `account().policy` | `{version, sensitiveVersion, consentedAt, reconsentRequired}` |

`GroupDTO` 에 `userIds` 는 넣지 않았습니다(계약: "production may omit them"). 인원 수만 제공하고 구성원 편집은 `setMembers`/`setForPerson` 응답의 `groups` 로 확인합니다.

---

## 3. 서버가 강제하는 것 (요약)

1. **Archive 는 동의 없이 값을 저장하지 않습니다** — `archive_consents.allow_archive` 가 false 면 `card_status='not_consented'`, `card`/`handle`/`name` 모두 NULL. 문구 버전 확인 없이는 동의 자체가 거부됩니다(`policy_version_required`).
2. **연락처·알레르기는 Archive 컬럼에 존재하지 않습니다** — `archive_entries.card` 는 기본 명함 10필드만.
3. **관계 종료 + Archive 생성은 한 트랜잭션** — `unfollow`/`remove_follower` 안에서 UPSERT. 팔로우 삭제가 실패하면 Archive 도 남지 않습니다.
4. **차단은 한 트랜잭션** — 팔로우(양방향)·Archive(양쪽)·대기 요청·임시 공개를 한 번에 정리하고, 상대가 읽을 수 있는 행을 만들지 않습니다.
5. **차단 사실 은닉** — `blocked` 코드를 없애고 `not_found`/`not_followed`/`permission_denied` 로 통일. 응답 차이로 차단 여부를 추론할 수 없습니다.
6. **경쟁 조건** — `lock_pair`(advisory xact lock) + `archive_entries_block_guard` 트리거. 차단 커밋 뒤에 들어오는 Archive UPSERT 는 조용히 버려집니다.
7. **정책 버전은 서버가 권위** — 클라이언트가 보낸 `policyVersion` 이 현재 문구와 다르면 거부, 구버전 동의로는 새 문구 동의를 대신할 수 없습니다(`reconsent_required`).
8. **정리 함수는 service_role 전용** — `expire_requests`, `prune_private_data` 는 authenticated 실행 불가(테스트 고정).

---

## 4. 짚희에게 확인이 필요한 것

1. **`blocked` 코드 제거** — Stage 2 mock 은 차단 시 `blocked` 를 던집니다. 서버는 `not_found` 로 통일했습니다(지현 님 확정: "차단 여부 추론 불가"). mock·UI 도 `blocked` 를 `not_found` 와 같은 문구로 처리해 주세요. `KNOWN_CODES` 에는 호환을 위해 남겨 두었습니다.
2. **`request_stage` 의 요청자 시점** — 요청자는 `intro` 키 없이 `requestId`·`requestDirection:'out'`·`requestExpiresAt` 만 받습니다. UI 가 "보낸 요청" 화면을 `people.get` 으로 그린다면 이 필드로 그려 주세요(내 소개 내용은 `requests.list({direction:'out'})` 에 있습니다).
3. **`ArchiveEntryDTO` 의 `frozen`** — 계약에 없던 필드입니다("업데이트 중단" 표시). UI 가 `cardStatus` 로만 판단해도 되고, `frozen:true` 를 쓰면 됩니다.
4. **동의 없는 Archive 의 표시** — `cardStatus='not_consented'` 이면 `displayName`·`card` 가 null 입니다. 화면에서 "상대가 보존에 동의하지 않아 명함을 보관하지 않았습니다 + 내 메모/그룹만 표시"로 안내해 주세요.
5. **`groups.setMembers` / `setForPerson` 의 대상 검증** — "지금 팔로우 중 · 내 팔로워 · 내 Archive 에 있는 사람"만 허용합니다(계약의 "active following membership"보다 한 단계 넓음 — Archive 그룹 유지 정책 때문). 이 범위로 확정해 주세요.
6. **차단 시 개인 메모·그룹** — 지우지 않고 보존하며 목록·상세에서만 숨깁니다. UI 가 차단 목록/Archive 화면에서 노출하지 않도록 해 주세요(정책 확정 전 기본값).
7. **실시간** — `adapter.subscribe({tables, onChange})` 로 주입하는 구조입니다. Supabase Realtime 을 붙일 때 `follows`·`follow_permissions`·`follow_requests`·`profile_cards`·`blocks`·`archive_entries` 의 **id/동작만** payload 로 받고, 값은 재조회로 가져오게 해 주세요(민감정보 payload 금지).
8. **요청 만료** — 30일 기본값(`follow_request_ttl_days`). 목록 조회가 지연 만료를 수행하므로 mock 도 `expiresAt` 을 만들고 만료 시 `status:'expired'` 로 보여 주세요.

---

## 5. 테스트 결과 (2026-12-18, 로컬 PGlite · Chromium)

| 스위트 | 결과 |
|---|---|
| v3 Stage 3 SQL (`tests/sql/run_v3_stage3_tests.py`) | **136 / 136** |
| v3 Phase 1 SQL (`tests/sql/run_v3_sql_tests.py`) | **168 / 168** (Stage 3 정책 반영으로 4건 갱신 + 4건 추가) |
| 어댑터 계약 (`tests/v3/adapter_browser.py`, Chromium) | **36 / 36** |
| v2.4 회귀 SQL (`tests/sql/run_sql_tests.py`) | **296 / 296** |
| v2.4 회귀 E2E (`tests/e2e.py`) | **370 / 370** |
| v2.4 동시성 (`tests/concurrency/run_concurrency_tests.py`) | **27 / 27** |

> Node 실행기(`node --test tests/v3/adapter.test.mjs`)는 이 작업 환경에 node 가 없어 실행하지 못했습니다. 같은 케이스 파일을 Chromium 으로 돌려 동일 결과를 확인했습니다.

---

## 6. 실환경(Supabase) 검증 상태

| 항목 | 상태 |
|---|---|
| v3 스키마 로컬 검증(PGlite = 실제 PostgreSQL 엔진) | 완료 |
| 서울 v3 프로젝트(`tastecard-seoul-v3`) 생성·적용 | **미완** — Supabase 액세스 토큰이 vault 에 없습니다(Phase 1 부터 동일) |
| Supabase Auth(이메일 6자리 OTP·익명 연결) 실환경 | **미검증** — 프로젝트 없이는 확인 불가. `storage.js` 훅만 모킹 테스트 |
| 복구 코드 실환경 | **미검증 · 기능 기본 비활성**(`recovery_enabled='off'`) |
| Realtime 권한 회수 구독 | 설계·어댑터 훅만. 실환경 미검증 |
| `pg_cron` 잡 등록 | **미등록** — `migrations/v3.0/README.md` 절차대로 v3 프로젝트에서 등록 필요 |
| v2.4 운영 프로젝트(`tastecard-seoul`, `yaanoljlvxsynfgqvvjk`) | **변경 없음**(v3 파일은 실행되지 않음) |

---

## 7. 남은 일

1. **Stage 3 패키지(`tastecard-jj-stage3.zip`) 도착 시 DTO 정렬** — mock/UI 의 `notes/groups/following/followers/blocks/archive` DTO 를 이 문서 §2 와 대조하고 차이만 서버에 맞춥니다.
2. `tastecard-seoul-v3` 생성 → `supabase_schema.sql` → `v3/schema_v3.sql` → `migrations/v3.0/verify.sql` → cron 3잡 등록 → REST 로 교차 계정·차단·Archive 실환경 테스트.
3. Cloudflare Turnstile 키 발급(비활성 유지) — v2.4 4단계부터 이월.
4. 정책 결정: 차단 시 메모/그룹 보존 여부, 반복 요청 제한 기간, Archive 보관 기간, 소개 보존 기간.
5. v2.4 `main` 의 `tastecard_cleanup_orphan_anon_users` 에 Archive 보호 조건 추가(GA 시점).

---

## 8. v3.0 GA 전에 남는 위험

- Archive 는 "명함 주인이 동의한 경우"에만 값을 보관하지만, **동의 화면 문구**가 아직 확정되지 않았습니다(`archive_policy_version='2026-12-v3.0'` 는 자리표시). 문구가 바뀌면 버전을 올리면 재동의가 강제됩니다.
- 동의 없는 상대의 Archive 행은 남으므로, 상대가 "내가 보관되고 있다"고 오해할 수 있습니다 → UI 문구로 해소 필요.
- 차단 중에도 내 메모 API 는 값을 돌려줍니다(UI 숨김). 정책 확정 전 기본값이며, 엄격 모드가 필요하면 `can_note` 에서 차단 시 `not_followed` 를 유지하는 현재 동작이 이미 저장·조회를 막고 있습니다(메모 저장은 막고, 기존 값은 남김).
