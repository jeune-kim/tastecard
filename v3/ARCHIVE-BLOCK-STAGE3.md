# TasteCard v3 — Archive · Block 강화 설계 및 RPC 계약 초안 (Stage 3)

- 작성: 2026-12-18 (픽희) · 브랜치 `feat/v3.0` · 배포·main 병합 없음
- 구현: `v3/schema_v3.sql` · `v3/store-v3.js` · 검증 `tests/sql/run_v3_stage3_tests.py` · `tests/v3/adapter_cases.js`
- 기준 계약: 짚희 `v3-api-contract.md`(Stage 1 + Stage 2 delta + Stage 3 delta)와 Phase 0 §7.4 DTO
- 이 문서는 **Archive 스키마/RPC 계약 초안**과 **Block 서버 강제 규칙**, 그리고 **정책 확정 전 기본값**을 함께 적습니다.

---

## 1. 확정 정책 요약

| # | 정책 | 서버가 강제하는 방식 |
|---|---|---|
| A1 | Following · Followers · Archive 세 영역 | `list_following` / `list_followers` / `list_archive` (서로 다른 RPC·다른 DTO) |
| A2 | Unfollow·Remove follower 시 마지막 **기본 명함**을 Archive 에 보존 | `tastecard_v3_unfollow` / `_remove_follower` 안에서 **같은 트랜잭션**으로 `archive_entries` UPSERT |
| A3 | 연락처·알레르기는 Archive 에 저장하지 않음 | `archive_entries` 에 해당 컬럼 자체가 없음. `card` JSONB 도 기본 명함 10개 필드만 |
| A4 | 개인 메모·그룹은 유지 | `personal_notes`·`contact_group_members` 는 `follows` 와 독립(관계 종료가 지우지 않음). Archive 목록/상세가 join 해서 보여 줌 |
| A5 | **사전 안내·동의 필수** | `archive_consents` 행이 없거나 `allow_archive=false` 이면 **명함 값을 저장하지 않음**(`card_status='not_consented'`). 동의는 문구 버전 확인 필수 |
| A6 | 명함 소유자의 삭제 요청·동의 철회 | 동의 철회 → 보관된 내 스냅샷 전부 `card=null, card_status='revoked'`. 명함 삭제 → `card_status='purged'` + 동의 행 삭제 |
| A7 | 관계 종료와 Archive 생성은 원자적 | 한 RPC = 한 트랜잭션. 실패하면 팔로우도 되돌아감 |
| A8 | Archive 는 소유자만 열람(RLS) | `archive_entries_select`: `owner_id = auth.uid()` / `archive_consents_select`: `user_id = auth.uid()`. 쓰기 정책 0개(RPC 전용) |
| B1 | 차단은 단일 트랜잭션 | `tastecard_v3_block_user` 하나가 ①~⑤ 전부 처리 |
| B2 | 양쪽 Archive 의 상대 명함 삭제 | `delete ... where (owner=me and subject=other) or (owner=other and subject=me)` |
| B3 | 대기 요청 취소 + 임시 공개/소개 제거 | `tastecard_v3_close_request(..., 'cancelled')` 재사용 |
| B4 | 상호 검색·열람·요청 차단, 차단 알림 미발송 | 모든 조회·요청 RPC 가 `tastecard_v3_blocked()` 로 닫힘. 알림 테이블·행을 만들지 않음(`notified:false` 반환) |
| B5 | `blocks.list` · 해제(`blocks.remove`/`unblock`) | `list_blocks`, `unblock_user` (어댑터는 `blocks.remove`/`blocks.unblock` 둘 다 제공) |
| B6 | 해제 시 팔로우·Archive 자동 복구 금지 | 해제는 `blocks` 행 삭제만. `restored:false` 반환 |
| B7 | 차단 중 Archive 재생성 경쟁 조건 방지 | ① 당사자 쌍 advisory lock ② `archive_entries` BEFORE INSERT/UPDATE 트리거가 차단 관계면 조용히 버림 — 트리거는 INSERT 시 쌍 잠금을 먼저 잡아 "차단 진행 중(미커밋) INSERT" 까지 기다렸다가 버림 |
| B8 | Archive 생성 ↔ 보존 동의 철회·명함 삭제 직렬화 (Stage 3.1) | `tastecard_v3_lock_archive_subject(subject)` — Archive 생성(동의 읽기·스냅샷 쓰기)과 `set_archive_consent(false)`·`delete_my_profile` 이 같은 잠금을 잡음. 쌍 잠금 → 명함 주인 잠금 순서 |
| B9 | 거절 뒤 재요청 대기 30일 (Stage 4A 확정) | `v3_settings.reject_retry_days`(기본 30, 0=끔). `send_follow_request` 가 같은 방향의 최근 `rejected` 요청(`responded_at`)을 보고 `retry_later` 로 거부 |
| C1 | 이름·ID 검색 모두, 결과는 최소 식별정보 | 기존 `search_profiles` 유지. 이름 모드는 `searchable=true` 만 |
| C2 | 이름 노출 기본값 `searchable=false`, 사용자 선택은 별도 정책 | `tastecard_v3_set_searchable`(신규) + `v3_settings.search_name_policy='opt_in'`. 이름 검색 결과는 여전히 최소 필드만 |

---

## 2. Archive DB 스키마

### 2-1. `archive_consents` — 명함 소유자의 사전 보존 동의

| 컬럼 | 타입 | 의미 |
|---|---|---|
| `user_id` | uuid PK → `auth.users` | 명함 주인 |
| `allow_archive` | boolean (기본 false) | 보존 허용 여부. **행이 없으면 미동의** |
| `policy_version` | text | 동의한 안내 문구 버전(서버 `archive_policy_version`) |
| `consented_at` / `revoked_at` | timestamptz | 동의/철회 시각 |
| `updated_at` | timestamptz | |

- RLS: 본인 행만 SELECT. 쓰기는 RPC(`set_archive_consent`)만.
- 문구 버전이 올라가면 `archive_consent_state()` 가 `reconsentRequired=true` 를 돌려줍니다(재동의 전까지 새 보존은 일어나지 않음).

### 2-2. `archive_entries` — 보관된 마지막 기본 명함

| 컬럼 | 타입 | 의미 |
|---|---|---|
| `id` | uuid PK | |
| `owner_id` | uuid → `auth.users` | 보관하는 사람(명함첩 주인) |
| `subject_id` | uuid → `auth.users` | 명함 주인 |
| `reason` | text | `unfollowed` · `follower_removed` · `profile_deleted` |
| `card` | jsonb NULL | 기본 명함 스냅샷 10필드(nameKo·nameEn·likes·avoids·notes·into·regions·drinkPrefs·noAlcohol·role·theme) |
| `handle` / `name_ko` / `name_en` | text NULL | 목록 표시용(동의 없으면 NULL) |
| `card_updated_at` | timestamptz | 스냅샷의 **마지막 업데이트 날짜** |
| `card_status` | text | `preserved` · `not_consented` · `revoked` · `purged` |
| `status` | text | `archived` · `restored` |
| `consent_version` / `consent_confirmed_at` | text / timestamptz | 스냅샷 시점의 동의 근거 |
| `archived_at` / `updated_at` | timestamptz | |
| 제약 | | `unique(owner_id, subject_id)` · `owner_id <> subject_id` |

- **연락처·알레르기 컬럼 없음**(정책 A3). 알레르기 3상태·권한 테이블도 참조하지 않습니다.
- RLS: `owner_id = auth.uid()` 만 SELECT. INSERT/UPDATE/DELETE 정책 없음(RPC 전용).
- `unique(owner_id, subject_id)` 는 UPSERT 기준이자 경쟁 조건의 한 축입니다.
- 트리거 `archive_entries_block_guard`: 차단 관계면 INSERT/UPDATE 를 **조용히 버립니다**(오류로도 알리지 않음).

### 2-3. 상태 전이

```
(없음) --unfollow/remove_follower(동의 O)--> archived(preserved)
(없음) --unfollow/remove_follower(동의 X)--> archived(not_consented)
archived(preserved) --명함 주인 동의 철회--> archived(revoked)      (card=null)
archived(*)        --명함 주인 명함 삭제--> archived(purged)        (card=null)
archived(*)        --다시 팔로우(승인)--> 삭제(행 제거)              (최소 보관)
archived(*)        --내가 차단 또는 상대가 차단--> 삭제(양쪽)        (정책 B2)
archived(*)        --내가 보관 삭제--> 삭제
```

`restored` 상태는 남겨 두지 않고 행을 지웁니다(라이브 명함이 다시 있으므로 중복 보관 불필요). 과거 데이터 호환을 위해 CHECK 에만 남겨 두었고, `prune_private_data` 가 `restored` 잔여 스냅샷을 파기합니다.

---

## 3. Archive RPC 계약 (초안 → 구현됨)

| RPC | 인자 | 반환 | 비고 |
|---|---|---|---|
| `tastecard_v3_archive_consent_state` | – | `{allowArchive, policyVersion, storedVersion, consentedAt, revokedAt, reconsentRequired}` | 화면 안내 초기값 |
| `tastecard_v3_set_archive_consent` | `p_allow boolean`, `p_policy_version text` | `{ok, allowArchive, policyVersion, purgedSnapshots}` | 켜기: 버전 필수(`policy_version_required`), 불일치 `policy_version_mismatch`. 끄기: 내 스냅샷 파기 |
| `tastecard_v3_list_archive` | `p_query`, `p_group_ids uuid[]`, `p_sort`(`recent`/`name`/`archived`), `p_cursor`, `p_limit` | `{items: ArchiveEntryDTO[], nextCursor, total}` | 그룹 필터 AND. 검색은 보존 필드 + **내 메모·내 그룹 이름**만 |
| `tastecard_v3_get_archive` | `p_subject uuid` | `ArchiveDetailDTO` | 없거나 차단이면 `not_found` |
| `tastecard_v3_delete_archive` | `p_subject`, `p_confirm boolean` | `{ok, removed}` | 확인 없으면 `confirm_required`. 내 사본만 삭제 |

### ArchiveEntryDTO (목록 항목)

```json
{
  "userId": "…", "handle": "tester_b_s3", "displayName": {"ko": "가상테스터B", "en": "…"},
  "card": { "nameKo": "…", "likes": ["…"], "…": "기본 10필드" },
  "cardStatus": "preserved | not_consented | revoked | purged",
  "archivedAt": "…", "lastUpdatedAt": "…", "frozen": true,
  "reason": "unfollowed | follower_removed",
  "consentVersion": "2026-12-v3.0",
  "note": "내 메모 | null",
  "groups": [{"id": "…", "name": "모임친구"}]
}
```

- `frozen:true` 는 "관계 중단으로 업데이트가 멈춘 명함"이라는 표시입니다(계약에 없던 필드 — UI 표시용).
- `cardStatus != 'preserved'` 이면 `card`·`displayName` 이 null 입니다(개인정보 미보관).
- 상세(`ArchiveDetailDTO`)는 같은 필드 + `liveRelationship`(`none`/`following`/`pending_*`)입니다.

### 어댑터(`v3/store-v3.js`)

```js
adapter.archive.consent()                       -> ArchiveConsentDTO
adapter.archive.setConsent(allow, policyVersion) -> { ok, allowArchive, policyVersion, purgedSnapshots }
adapter.archive.list({ query, groupIds, sort, cursor, limit }) -> { items, nextCursor, total }
adapter.archive.get(userId)                     -> ArchiveDetailDTO
adapter.archive.remove(userId, true)            -> { ok, removed }     // 확인 필수
```

---

## 4. Block — 서버 단일 트랜잭션 처리 순서

`tastecard_v3_block_user(p_target)`:

1. `require_permanent()` → `touch_user()` → 자기 자신/없는 사용자 검사.
2. `tastecard_v3_lock_pair(me, target)` — **advisory xact lock**(두 사람 사이 모든 관계 변경이 같은 줄에 섬).
3. `insert into blocks ... on conflict do nothing` (반복 차단 허용, 멱등).
4. 양방향 `follows` 삭제 → `follow_permissions` CASCADE.
5. 양쪽 `archive_entries` 삭제(내 것·상대 것 모두).
6. 대기 요청 전부 `close_request(id,'cancelled')` → 임시 공개 false + 소개 행 DELETE.
7. 내부 감사 로그 1건(`network_events`, 사용자 SELECT 불가) — **상대에게 알림 없음**(`notified:false`).
8. 반환: `{ok, blocked:true, endedFollows, cancelledRequests, removedArchives, notified:false}`

차단 후 다른 RPC 의 동작:

| RPC | 차단 관계일 때 |
|---|---|
| `get_shared_profile` | `not_found` (없는 상대와 코드·문구 동일) |
| `send_follow_request` | `not_found` (없는 상대와 동일) |
| `approve_follow_request` | `permission_denied` (blocked 코드 미노출) |
| `search_profiles` | 양방향 결과 제외 |
| `list_following` / `list_followers` / `list_follow_requests` / `list_archive` | 제외 |
| `save_note` / `set_groups_for_person` / `save_note_and_groups` / `set_group_members` | `not_followed` (`can_note` 가 차단을 보고 false) |
| `get_note` | **동작함** — 내가 쓴 메모를 그대로 돌려줍니다(차단은 내 메모 조회를 막지 않음) |
| `remove_note` | **동작함** — 내 메모를 삭제합니다(소유자 데이터) |
| `list_private_records` / `remove_private_record` | 차단된 상대에 대해 **내가 쓴** 메모 목록/삭제(메모 + 내 그룹 소속). 차단 관계가 아니면 `remove_private_record` 는 `not_blocked` |
| `set_follow_permission` | `not_followed` |
| `block_user` | 멱등(중복 행 없음) |

> `blocked` 오류 코드는 더 이상 서버에서 나오지 않습니다(Stage 2 mock 계약과 다름 — 아래 §6 참고).

---

## 5. 이름 검색 정책 분리

| 항목 | 값 |
|---|---|
| 기본 노출 | `profile_cards.searchable = false` |
| 전역 정책 | `v3_settings.search_name_policy = 'opt_in'` |
| 켜는 방법 | `tastecard_v3_set_searchable(p_enabled, p_policy_version)` — 문구 버전 확인 필수 |
| 결과 필드 | `userId` · `handle` · `displayName` · `matchKind` · `relationship` **뿐** |
| 이름 검색 대상 | `searchable = true` 인 프로필만. 미공개는 핸들로만 찾힘 |
| 정책 조회 | `account_state.searchPolicy = {nameExposure, defaultSearchable:false, minQueryLength:2, version}` |

이름 노출을 끄면 즉시 이름 검색에서 빠지고, 이미 받아 둔 화면은 다음 조회부터 반영됩니다(캐시 없음).

---

## 6. Stage 3 에서 바뀐 인터페이스 (짚희 회신 반영)

Phase 1 통합 노트 §4-1 의 7개 항목에 대한 처리 결과입니다.

| # | 항목 | 결정·구현 |
|---|---|---|
| 1 | `people.get` 의 `view` | `following` / `request_stage` / `minimal` 유지. **`request_stage` 의 소개·임시 명함은 요청의 수신자에게만** 실립니다. 요청자(보낸 쪽)는 같은 view 로 `requestId`·`requestDirection:'out'`·`requestExpiresAt` 만 받고 취향·연락처·알레르기·소개 키가 없습니다. 역방향 접근 불가 |
| 2 | 차단된 상대 `people.get` | `blocked` → **`not_found`**. 없는 상대와 코드(`P0001`)·메시지·응답 모양이 같습니다. `send_follow_request` 도 동일. UI 문구도 `not_found` 하나로 통일 |
| 3 | `requests.send` 의 `sourceGatheringId` | 유지: 요청자·대상자 모두 그 모임의 활성 멤버일 때만 허용(`invalid_source_gathering`). mock 도 같은 규칙 필요 |
| 4 | `requests.list` 종결 요청 | pending 이 아닌 요청은 `intro`·`sourceGathering`·`requester.card` **키를 만들지 않음**(null 조차 아님). 계약 문구는 "종결 시 키 없음"으로 확정 요청 |
| 5 | `profile.setSensitive` 의 `policyVersion` | **서버 권위 + 검증**으로 확정. `p_policy_version` 추가: 서버 현재 버전과 다르면 `policy_version_mismatch`(detail 에 `currentVersion`), 구버전 동의 상태에서 버전 없이 호출하면 `reconsent_required`. 저장 시 `profile_sensitive.policy_version`·`policy_consented_at` 기록. `profile.get().policy` 로 `{version, sensitiveVersion, reconsentRequired}` 노출 |
| 6 | `requests.respond` grant 검증 | 유지(값 없으면 `contact:true` 거부, 수집 동의 없으면 `allergy:true` 거부). UI 토글 비활성 권고 그대로 |
| 7 | `following.list` 정렬·필터 | 유지(`sort: name|recent|added`, `groupIds` AND, 검색은 공개 필드 + 내 메모/그룹). mock 도 동일 규칙 필요 |

추가로 계약에 없던 메서드:

| 추가 | 이유 |
|---|---|
| `profile.setSearchable(enabled, policyVersion)` | 이름 검색 선택 동의(정책 C2) — Phase 1 에는 켜는 RPC 가 없었음 |
| `archive.*` 5개 | Archive 정책 |
| `blocks.list` / `blocks.unblock` | 차단 목록·해제 |
| `notes.*` · `groups.*` · `saveNoteWithGroups` | Phase 3 메모/그룹. `groups.setForPerson` 은 계약 제안 그대로 |
| `gatherings.list` | v2.4 에 목록 API 가 없어 신규 구현 |
| `subscribe(handler)` | 실시간은 **id·테이블·동작만** 전달. payload 에 연락처·알레르기 금지 |

---

## 7. 확정 전 기본값 (정책 결정이 필요한 것)

| 항목 | 현재 기본값 | 이유 |
|---|---|---|
| Archive 보존 동의 기본 | **미동의(false)** | 사전 동의 없는 보존 금지 |
| 동의 없는 상대의 Archive | 행은 만들고 명함 값은 저장 안 함(`not_consented`) | 메모·그룹 유지 + 화면이 "미보존"을 설명할 수 있게 |
| 차단 시 개인 메모 | **지우지 않고 보존**, Archive 목록·상세에서는 제외, 저장은 막음 | 소유자 데이터 삭제는 별도 결정 필요. 차단 중 API 동작(코드 고정): **조회(`notes.get`)·삭제(`notes.remove`)는 허용**(내 것), **저장 계열(`notes.save`·`saveNoteWithGroups`·`groups.setForPerson`·`groups.setMembers` 의 차단 대상)은 `not_followed`**. 그룹 소속은 보존되고 `list_groups.memberCount` 에 남습니다. 차단 상대에 대한 내 메모 관리는 Stage 4A 제안 `privateRecords.list/remove` 로 분리했습니다. 화면에서 숨기는 것은 UI 판단 |
| 차단 시 그룹 소속 | 보존(같은 이유) | |
| 반복 요청 제한 기간 | 요청 rate limit 20건/일(기존). "차단 해제 후 재요청 금지 기간"은 **없음** | 정책 확정 필요 |
| 요청 만료 | `follow_request_ttl_days=30` (0 이면 끔) | 미결 정책의 닫힌 기본값 |
| 소개 보존 | 종결 즉시 삭제(기존) | |
| Archive 스냅샷 보관 기간 | 무기한(동의 철회·명함 삭제 전까지) | 보관 기간 정책 확정 필요 |
| 차단 시 모임 카드·멤버십 | 그대로 유지 | 확정 정책(Phase 0 §5.10) 유지 |

---

## 8. 운영(cron) 설계

`migrations/v3.0/README.md` 참고. 요약:

| 잡 | 주기(KST) | 함수 | 내용 |
|---|---|---|---|
| 요청 만료 | 매시 07분 | `tastecard_v3_expire_requests(500)` | 만료 대기 요청 종결 + 소개 삭제 + 임시 공개 회수 |
| 개인정보 정리 | 매일 04:27 | `tastecard_v3_prune_private_data(false, 180)` | 끝난 요청 소개 잔여·오래된 복구 티켓·감사 로그 180일·restored 스냅샷 파기 |
| 익명 계정 정리 | 매일 04:17(기존) | `tastecard_v3_cleanup_orphan_anon_users(false)` | v3 데이터 보호 조건 유지 |

두 신규 함수는 **service_role 전용**입니다(authenticated 실행 불가 — 테스트로 고정). 목록 조회는 지연 만료를 한 번 수행하므로 cron 이 밀려도 화면에는 만료가 보입니다.

---

## 9. 실시간 권한 회수 · 명함 업데이트 동기화 설계

민감정보를 payload 로 보내지 않는다는 원칙(Phase 0 §5.9, 계약 §7)을 그대로 지킵니다.

| 구독 대상 | payload | 화면 동작 |
|---|---|---|
| `follow_permissions` | `{userId(상대), action}` | 그 상대의 `people.get` 만 다시 조회(연락처·알레르기 값은 payload 에 없음) |
| `follows` | `{userId, action}` | Following/Followers 목록 재조회 |
| `follow_requests` | `{requestId, action}` | 요청 목록 재조회 |
| `profile_cards` | `{userId, action}` | 열려 있는 상대 상세만 재조회(카드 본문은 payload 아님) |
| `blocks` / `archive_entries` | `{userId, action}` | 목록 재조회 + 차단/보관 화면 갱신 |

- 어댑터는 `subscribe(handler)` 하나만 노출하고, 실제 전송은 호스트가 주입합니다:
  `StoreV3.create({ rpc, session, auth, realtime: ({tables, onChange}) => unsubscribe })`.
- 회수(철회·언팔로우·차단)가 발생하면 UI 는 **재조회 결과가 비면 즉시 DOM 을 비웁니다**(캐시 없음 — 어댑터 원칙).
- 로그아웃·계정 전환·라우트 해제 시 `subscribe` 해지 + 화면 초기화. 늦게 도착한 응답은 `session().userId` 비교로 버립니다(호스트 책임, 계약 §Stage 1).
- 실환경 Supabase Realtime 은 v3 프로젝트에서 `follows`·`follow_permissions`·`follow_requests`·`profile_cards`·`blocks`·`archive_entries` 의 RLS 를 그대로 따르므로, 남의 행 이벤트는 수신되지 않습니다.
- **아직 미검증**: 실제 Realtime 채널·권한 회수 지연(초 단위)은 v3 프로젝트 생성 후 확인해야 합니다.
