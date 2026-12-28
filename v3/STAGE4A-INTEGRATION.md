# TasteCard v3 — Stage 4A 통합 전 협의 답변 (픽희 → 짚희·가상테스터A 님)

> **2026-12-18 갱신:** 이 문서 작성 뒤 이름 검색 정책이 **2026-12-18 추가 확정(기본 허용 opt-out)** 으로 바뀌었고,
> 서버 검토 7건·호스트 브리지가 뒤따랐습니다. 현행 기준은 **[`STAGE4A1-INTEGRATION.md`](./STAGE4A1-INTEGRATION.md)** 입니다.
> (이 문서의 §6 "확인 필요 1: 이름 검색 기본값 opt-in" 은 위 정정으로 해소되었습니다 — 서버가 opt-out 으로 수정되었습니다.)

- 작성: 2026-12-18 · 브랜치 `feat/v3.0` (main 병합·배포 없음)
- 검토 대상: `/workspace/downloads/tastecard-jj-stage4a/` (Stage 1~4A 누적 패키지, mock 전용 — 짚희 코드는 브랜치에 복사하지 않았습니다)
- 기준 서버: `v3/schema_v3.sql` · `v3/store-v3.js` · `tests/sql/run_v3_stage3_tests.py` · `tests/concurrency/run_v3_concurrency_tests.py` · `tests/v3/adapter_cases.js`
- 이번 반영으로 서버 RPC **4개 추가**(`list_private_records`, `remove_private_record` + 내부 헬퍼 `lock_archive_subject`, `reject_retry_days`), 공개 RPC 2개 추가, 설정 1개 추가(`reject_retry_days`). `schema_version` 은 `3.0-stage3` 유지(하위 호환 추가).

---

## 1. `privateRecords.list/remove` — 서버 RPC·어댑터 반영 완료

Stage 4A 제안을 그대로 받아 서버와 어댑터에 넣었습니다. 차단 중 개인 메모의 실제 코드 동작(조회·삭제는 내 것이라 허용, 저장은 `not_followed`)과 맞물립니다.

| 구분 | 확정 내용 |
|---|---|
| RPC 목록 | `tastecard_v3_list_private_records()` → `{items:[{userId, note, updatedAt}], total}` |
| RPC 삭제 | `tastecard_v3_remove_private_record(p_user uuid)` → `{ok, removed, notesRemoved, groupMembershipsRemoved}` |
| 어댑터 | `adapter.privateRecords.list()` → **배열** `[{userId, note, updatedAt}]` (Stage 4A UI 기대 형태), `adapter.privateRecords.remove(userId)` → 위 결과 |
| 누가 보나 | `owner_id = 나` 이고 `note` 가 비어 있지 않으며, **지금 차단 관계인 상대**(내가 차단했든 상대가 나를 차단했든)에 대해 내가 쓴 메모만 |
| 삭제 범위 | 차단 상대에 대한 **내 메모 + 내 그룹 소속**(`contact_group_members`)만. 상대가 나에 대해 쓴 메모는 건드리지 못함 |
| 차단 관계가 아니면 | `remove` 는 `not_blocked` (hover: `not_blocked` 코드는 어댑터 `KNOWN_CODES` 에 추가, retryable=false). `list` 는 그 사람을 빼고 돌려줌 |
| 오류 코드 | 서버 hint `not_blocked` → Tc3Error `not_blocked` |
| 권한 | `authenticated` 만(내부 잠금 헬퍼는 비공개). 함수 권한 감사 대상 포함 |

- mock 과 차이: mock 은 `list` 에 `{userId,note}` 만, `remove` 는 차단 여부와 무관하게 지웁니다. 서버는 **차단 관계 전용**(`not_blocked`)이라 화면이 `privateRecords.list` 결과에서만 삭제 버튼을 보여 주는 현재 Stage 4A 흐름과 일치합니다. `updatedAt` 은 서버 추가 필드(UI 무해).
- 서버 테스트: `run_v3_stage3_tests.py` §9 — 차단 직후 `list`(양쪽 방향 각자 자기 메모만, 비차단 상대 메모 제외), 비차단 `remove` → `not_blocked`, `remove` 뒤 내 메모·내 그룹 소속 0행·상대 메모 유지.
- 어댑터 테스트: `adapter_cases.js` `privateRecords.list/remove — 차단 상대 개인 기록 목록(배열)과 삭제` + 오류 정규화 `not_blocked`.

## 2. `subscribe` 최종 인터페이스 — `subscribe(handler)` 함수 하나로 확정

| 구분 | 확정 |
|---|---|
| 최종 시그니처 | `adapter.subscribe(handler: (event) => void) → unsubscribe()` |
| 호환 | `subscribe({ onChange })` 객체 호출도 받아 줍니다(Stage 4A mock 과 같은 관용, 서버 어댑터 `store-v3.js` 에 반영) |
| 서버 어댑터 이벤트 | `{ type, at, payload: { userId, changed, action } }` — 민감정보 없음. `payload.changed` 는 테이블 이름(예: `follow_permissions`), `userId` 는 상대 id |
| Stage 4A mock 이벤트 | `{ table: 'network', event: 'invalidate' }` (포괄 무효화) |
| UI 계약 | **이벤트 내용에 기대지 말고 "무엇이든 오면 열려 있는 화면을 재조회"**(Stage 4A preview 가 이미 이 방식). 서버 이벤트도 그대로 무효화 신호로 쓰면 됩니다 |
| 호스트 주입 | `StoreV3.create({ rpc, session, auth, realtime: ({tables, onChange}) => unsubscribe })` — `tables` 는 `follows`·`follow_permissions`·`follow_requests`·`profile_cards`·`blocks`·`archive_entries` |
| 주의 | 서버 payload 의 `userId` 는 "조회할 상대 id" 힌트일 뿐, 화면이 그 id 로 상세를 다시 조회하더라도 권한 회수 결과가 비면 즉시 DOM 을 비워야 합니다(어댑터·UI 캐시 없음). 실환경 Realtime 지연·권한 회수는 v3 프로젝트 생성 후 검증 항목 |

- 어댑터 테스트: 기존 `subscribe` 2건 + `{ onChange }` 객체 호환 1건.

## 3. Archive DTO · 페이지 이동 · 정렬 규칙 대조

서버가 권위입니다. Stage 4A mock 과 다른 점(README 에서 "pending" 으로 적은 부분)을 아래에 확정합니다.

### 3-1. DTO (서버 `tastecard_v3_list_archive` / `get_archive`)

| 필드 | 서버 값 | 비고 |
|---|---|---|
| `userId` | 대상 uuid | |
| `handle` | text \| null | `cardStatus != 'preserved'` 이면 null |
| `displayName` | `{ko, en}` \| null | `preserved` 일 때만, 아니면 null |
| `card` | 기본 명함 10필드 jsonb \| null | 연락처·알레르기 없음 |
| `cardStatus` | `preserved` \| `not_consented` \| `revoked` \| `purged` | **서버는 미동의·철회·파기 행을 지우지 않고 남깁니다(tombstone)** |
| `archivedAt` | timestamptz | 관계 종료 시각 |
| `lastUpdatedAt` | timestamptz \| null | 스냅샷의 마지막 명함 업데이트 시각(Stage 4A 계약 문구의 `updatedAt` 과 같은 값) |
| `updatedAt` | timestamptz \| null | **`lastUpdatedAt` 별칭(이번에 추가)** — 계약 문구와 이름 맞춤 |
| `frozen` | `true` | 업데이트 중단 표시 |
| `reason` | `unfollowed` \| `follower_removed` | |
| `consentVersion` | text | 스냅샷 시점 동의 문구 버전 |
| `note` | text \| null | 내 메모(차단 상대는 목록·상세 자체가 제외) |
| `groups` | `[{id, name}]` | 내 그룹 |
| `liveRelationship` | `none` \| `following` \| `pending_out` \| `pending_in` \| `mutual` | **`get_archive` 상세에만** |

- **tombstone 처리**: `cardStatus` 가 `not_consented`·`revoked`·`purged` 이면 `card`·`displayName`·`handle`·`lastUpdatedAt` 이 null 입니다. `ArchiveDirectory` UI 는 `displayName` 이 없으면 제목을 "보존되지 않은 명함"으로, `cardStatus==='preserved' && card` 일 때만 취향 카드를 그리므로 그대로 호환됩니다. mock 은 이 행들을 아예 목록에서 뺐지만(README 의 parity gap), **서버는 행을 유지**합니다 — 화면이 "상대가 동의하지 않아 보관하지 않았음"을 설명할 수 있게 하기 위함(정책 A5·기존 Stage 3 결정). mock 도 tombstone 을 돌려주도록 맞추길 권합니다(UI 수정은 불필요).
- `archive.consent()` 서버 DTO: `{allowArchive, policyVersion, storedVersion, consentedAt, revokedAt, reconsentRequired}` (mock 은 앞 3개만 — UI 사용 필드는 모두 있음).
- `archive.setConsent(allow, policyVersion)`: 서버는 **켜기**는 버전 필수(`policy_version_required`)/불일치 `policy_version_mismatch`, **끄기**는 버전 없이도 허용(버전을 보내면 현재와 달라야 불일치). UI 는 항상 `c.policyVersion` 을 보내므로 문제없음. 끄면 그 사람 명함의 모든 스냅샷을 `revoked`(card=null)로 파기합니다.
- `archive.remove(userId, true)`: 확인 `true` 필수(`confirm_required`). 어댑터가 확인 없으면 서버 호출 전에 거절.

### 3-2. 페이지 이동 · 정렬

| 항목 | 서버 확정 |
|---|---|
| 목록 | `tastecard_v3_list_archive(p_query text null, p_group_ids uuid[] null, p_sort text default 'recent', p_cursor int default 0, p_limit int default 20)` → `{items, nextCursor, total}` |
| 커서 | **정수 오프셋**(0부터). `nextCursor = cursor + limit` (더 없으면 null). mock `page()` 와 같은 방식 · `p_limit` 최대 50(기본 20), `p_cursor > 500` 이면 `cursor_too_far` |
| 정렬 `recent`(기본) | `card_updated_at DESC NULLS LAST`, 다음 `archived_at DESC` |
| 정렬 `name` | `name_ko ASC NULLS LAST` (동의 없는 행은 이름이 null → 뒤로) |
| 정렬 `archived` | `archived_at DESC` |
| 검색 `p_query` | 소문자·공백제거 정규화 후 보존 명함(`name_ko`·`name_en`·`handle`) + **내 메모** + **내 그룹 이름**만 부분일치 |
| 그룹 필터 | `p_group_ids` 모두 포함(AND). 빈 배열 = 필터 없음 |
| 차단 | 양방향 차단 상대는 목록 제외, `get_archive` 는 `not_found` |
| 상세 | `get_archive(p_subject)` 단건(페이지 없음) |

- mock 은 `sort` 파라미터를 받지 않고 목록 정렬이 없으므로, UI 에 정렬 노출을 추가할 때는 `archive.list({sort:'recent'|'name'|'archived'})` 를 그대로 넘기면 서버는 동작합니다.
- 어댑터 테스트: 기존 `archive.list` 가 `query·groupIds·sort·cursor·limit` 을 그대로 전달함을 고정(변경 없음).

## 4. `My Gatherings` → `openGathering` 호스트 콜백 — 서버 변경 없음, 호스트 배선 필요

- 서버 `tastecard_v3_list_gatherings` 항목에 `slug` 가 이미 들어 있습니다: `{id, slug, title, status, role, memberCount, createdAt, expiresAt, lastActivityAt}` → `nextCursor`·`total` 페이지(정수 오프셋, limit 최대 50).
- Stage 4A `IntegrationSettings`(gatherings 모드)는 `o.host.openGathering` 이 있으면 "모임 열기" 버튼을 그리고 `o.host.openGathering(x.slug)` 를 호출합니다. **호스트(픽희 통합부)가 `openGathering(slug)` 를 v2.4 모임방 열기(기존 해시 라우트·세션)로 연결하면 됩니다.** 서버 추가 변경 없음.
- 대조 차이 1건: 서버 `role` 은 v2.4 `gathering_members.role` 그대로 **`host` | `guest`** 인데 mock/문서는 `host` | `member` 입니다. UI 는 `x.role` 을 그대로 출력하므로 표기 통일(권장: 서버 값 유지 + UI 가 `guest` 를 '멤버'로 표시, 또는 계약을 `guest` 로 확정)이 필요합니다. 계약 확정 전까지는 `role` 값에 분기하지 말아 주세요.
- 모임 내 차단 정책: 기존 확정(Phase 0 §5.10) 그대로 — 차단해도 모임 카드·멤버십 유지, `list_gatherings` 도 차단 상대가 방장이어도 내 모임을 그대로 보여 줍니다. 변경 없음.

## 5. 거절 뒤 30일 재요청 제한 — 서버 반영 완료 (Stage 4A 확정)

| 항목 | 확정 내용 |
|---|---|
| 설정 | `v3_settings.reject_retry_days = '30'` (0 이면 끔). `tastecard_v3_reject_retry_days()` 헬퍼(내부 전용) |
| 적용 위치 | `tastecard_v3_send_follow_request` — 같은 방향(`requester→target`)의 `status='rejected'` 이고 `responded_at > now() - 30일` 인 요청이 있으면 거부 |
| 오류 | errcode `42501`, hint **`retry_later`**, detail `{retryDays:30}` → 어댑터 Tc3Error `retry_later`(retryable=true, `KNOWN_CODES` 추가) |
| 경계 | 29일 뒤에는 아직 `retry_later`, 30일 지나면 다시 `pending` 가능. 취소(`cancelled`)·만료(`expired`)는 대기 기간을 만들지 않음. 방향별(내가 거절당한 상대에게만). 차단 중에는 기존처럼 `not_found` 가 먼저 |
| 서버 테스트 | `run_v3_stage3_tests.py` §13-1 (기본값 30 · 거절 직후 `retry_later` · 29일 `retry_later` · 31일 통과), `run_v3_sql_tests.py` (거절 뒤 `retry_later`, 기존 흐름은 responded_at 31일 전으로 조정해 계속 검증) |
| 어댑터 테스트 | 오류 정규화 `retry_later` (retryable=true) |

- mock 의 `retry_later` 와 코드·의미가 같습니다. UI 는 `retry_later` 일 때 "거절된 요청입니다. 30일 뒤 다시 요청할 수 있습니다." 안내를 보여 주면 됩니다.

## 6. 유지 원칙 확인

- `main` 브랜치·v2.4 운영 프로젝트(`tastecard-seoul`, `yaanoljlvxsynfgqvvjk`) **변경 없음**. 모든 변경은 `feat/v3.0` 의 v3 문서·`v3/schema_v3.sql`·`v3/store-v3.js`·v3 테스트·`migrations/v3.0` 에만 있습니다.
- 실제 배포·실제 개인정보 없음. 테스트는 합성 사용자(uuid 고정)와 합성 명함만 사용.
- 복구 기능 비활성 유지(`v3_settings.recovery_enabled='off'`).
- 모임 내 차단 정책·Archive 보존 동의 기본 닫힘·민감정보 payload 금지·서버 권위(RLS·SECURITY DEFINER) 그대로.
- 확인이 필요한 **불일치 2건**(이번 범위에서 서버를 바꾸지 않음):
  1. **이름 검색 기본값**: Stage 4A README/계약은 "name search opt-out(기본 노출)"로 적었지만 서버·가상테스터A 님 Stage 3 확정 정책은 **`search_name_policy='opt_in'`, `searchable` 기본 false**(이름은 선택 동의)입니다. mock 테스트(`name opt out preserves handle search`)는 `nameSearch=true` 기본을 전제하므로, 서버에 맞추려면 mock 기본값을 `false` 로 바꾸고 테스트를 "opt-in" 으로 고쳐야 합니다. 정책 자체를 바꿀지 가상테스터A 님 확인이 필요합니다.
  2. **오류 코드 이름**: 서버는 `not_followed`(어댑터 `KNOWN_CODES`), Stage 4A mock 은 `not_following` 입니다. UI 가 코드로 분기한다면 `not_followed` 로 통일하거나 어댑터에서 별칭으로 받아 주세요.
- 그 밖의 mock↔서버 차이(정보): mock `groups` DTO 의 `userIds`(서버는 생략), mock `blocks.add` 는 Archive 를 동의와 무관하게 삭제하고 메모도 보존하지 않음(서버는 차단 시 Archive 만 삭제, 내 메모·그룹은 보존 + `privateRecords`), mock `archive.list` 는 tombstone 생략·`sort` 미지원, mock `gatherings.role` 은 `member`(서버 `guest`), mock 은 `nameSearch` 기본 true(서버 false).
