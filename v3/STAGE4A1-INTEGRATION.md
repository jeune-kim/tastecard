# TasteCard v3 — Stage 4A.1 통합 검토 (픽희 → 짚희·가상테스터A 님)

- 작성: 2026-12-18 (픽희) · 브랜치 `feat/v3.0` (기준 HEAD `d7b0ef7`) · main 병합·운영 DB 변경·배포 없음
- 입력: 짚희 Stage 4A 검토 회신(2026-12-18) + 가상테스터A 님 사용자 검수 결과 + 12-18 추가 확정 정책
- 기준 파일: `v3/schema_v3.sql` · `v3/store-v3.js` · `app.js`(호스트 브리지) · `v3/HOST` 계약은 §5
- 테스트: `tests/sql/run_v3_sql_tests.py` · `tests/sql/run_v3_stage3_tests.py`(§16 신규) · `tests/v3/adapter_cases.js` · `tests/v3/host_bridge_browser.py`(신규)
- `v3_settings.schema_version` 은 `3.0-stage3` 유지(추가형 변경). `config.js` 의 빈 키·`V3.enabled:false`·`CAPTCHA:null` 그대로.

---

## 1. 정책 정정 — 이름 검색 `opt-out` (기본 허용 · 본인이 끄기)

| 항목 | 변경 후 확정 |
|---|---|
| 정책 | **이름 검색 기본 허용(opt-out).** 본인이 `set_searchable(false)` 로 끌 수 있음. 핸들 검색은 항상 |
| `v3_settings.search_name_policy` | `opt_out` (예전 `opt_in` 은 운영자가 `opt_in` 으로 바꿀 때만) |
| `searchPolicy` DTO | `{ nameExposure:'opt_out', defaultSearchable:true, minQueryLength:2, version }` |
| 새 명함 | `profile_cards.searchable` **기본값 true**. 저장 시 따로 보내는 값 없음(관리자·이전 행만 명시) |
| 본인 선택 추적 | `profile_cards.searchable_explicit boolean default false` 새 컬럼 — `set_searchable` 호출 시 true |
| 기존 사용자 (명시적 비공개) | **유지.** 예전 opt-in 시기에 직접 끈 사람(`network_events.action='searchable_off'`)이나 현재 `searchable=false` 로 기록된 선택은 그대로 false |
| 기존 사용자 (미선택 기본값) | 한 번도 선택하지 않아 예전 기본값 `false` 였던 행만 새 기본값 `true`(허용)로 전환 |
| 마이그레이션 | `v3/schema_v3.sql` 2-14b — `v3_settings.search_opt_out_migrated` 마커로 **1회만** 실행. 재실행·운영 중 변경을 되돌리지 않음 |
| **Archive 보존 동의** | **이름 검색과 별개 — `archive_consents.allow_archive` 기본 비허용(false) 유지·변경 없음** |
| `get_my_profile` | `searchable`(현재값) · `searchableExplicit` · `searchPolicy` 추가. 명함 없으면 `searchable=true`(기본 허용) |
| `account_state` | `searchPolicy`(opt_out) · `searchable`(명함 없으면 기본 허용) |

- 서버 테스트: `run_v3_sql_tests.py` §2·§3·§7 (기본 허용 · 본인 끄기 · 핸들 유지 · 마이그레이션 3케이스 · 재실행 유지), `run_v3_stage3_tests.py` §11 (opt-out 기본 · 끄기/켜기 · policy_version_mismatch).
- migration README §3-1 · `verify.sql` §17 (`searchable_default`, `has_explicit_column`, `migrated_at`, `explicit_opt_out`, `default_allowed`).
- 짚희 mock: 이미 `searchable ?? true` 기본 허용이므로 그대로 맞습니다. 설정 화면의 `p.searchable` 초기값도 그대로 동작합니다. **Archive 동의 기본값은 false 유지** — mock seed 에서만 true 예시.

## 2. 추가 서버 검토 7건 — 반영 결과

### 2-1. 차단 해제 후에도 기존 개인 메모 조회·삭제 가능 ✅ 수정

- 원인: `list_private_records` 가 `blocked()` 인 상대만 보고, `remove_private_record` 도 차단 관계만 허용 → 차단 해제 뒤(비팔로우)에는 내가 쓴 메모가 목록에서 사라지고 삭제도 `not_blocked` 로 막혔습니다.
- 수정: **개인 기록 범위 = `not can_note(나, 상대)`** (`tastecard_v3_private_record_scope`). 지금 Following·Followers·Archive 로 관리할 수 없는 상대 — **차단 관계 + 차단 해제 직후(비팔로우) + 관계 종료 후** — 의 내 메모·내 그룹 소속을 `privateRecords` 로 계속 조회·삭제할 수 있습니다.
- `privateRecords.remove(userId)` 는 위 범위의 상대에 대해 내 메모 + 내 그룹 소속 전부를 지웁니다. 지금 `can_note=true`(팔로우·Archive 로 관리 중)인 상대는 일반 경로로 정리하도록 **`not_blocked`** 로 거절(기존 코드 유지 — 의미가 "차단 관계 전용"에서 "개인 기록 경로 대상 아님"으로 넓어졌습니다).
- `notes.get`·`notes.remove` 는 원래도 소유자 조건만 봐서 차단·해제·비팔로우 모두 동작(변경 없음). `notes.save`·`saveNoteWithGroups`·`groups.setForPerson`·`groups.setMembers` 는 여전히 `not_followed`.
- 테스트: `run_v3_stage3_tests.py` §16-4 (차단 중 → 해제 후 list 유지 · notes.get · remove_private_group · remove_private_record).

### 2-2. 그룹만 있고 메모가 없는 개인 기록 ✅ 지원 추가

- `list_private_records` 를 **메모 ∪ 그룹 소속** 기준으로 재작성. 항목 DTO:

  ```
  { userId, note: string|null, updatedAt: ISO|null, groups: [{ id, name }] }
  ```

  (`note` 는 메모가 없으면 null, `groups` 는 내가 그 사람을 넣어 둔 내 그룹 이름 목록)
- 그룹 하나만 빼는 RPC 추가: **`tastecard_v3_remove_private_group(p_user, p_group)` → `{ ok, removed, groupMembershipsRemoved }`**
  어댑터 **`adapter.privateRecords.removeFromGroup(userId, groupId)`**. 개인 기록 범위(`not can_note`)에서만 허용, 내 그룹·내 소속 한 행만 삭제.
- 그룹만 있는 기록: 예) 팔로우 → 노트 없이 그룹에만 넣음 → 언팔로우 → Archive 행 삭제 → `not can_note` → privateRecords 에 `note:null, groups:[...]` 로 보임 → `removeFromGroup` 또는 `remove` 로 정리.
- 테스트: §16-4 (그룹만 있는 기록 노출·삭제).

### 2-3. 검색 결과의 현재 팔로우 관계·요청 상태 정확성 ✅ 서버 확인 + 어댑터 2건 수정

- **서버 `search_profiles`·`get_shared_profile` 은 호출할 때마다 DB 에서 계산** — 승인·거절·취소·언팔로우·차단 직후에도 정확합니다(신규 §16-1 이 모든 전환을 고정).
  - 관계 값: `none` · `pending_out` · `pending_in` · `following` · `follower`(상대만 나를 팔로우) · `mutual` · (사람 조회 시) `self`.
  - `search.profiles` 결과 필드는 그대로 `{userId, handle, displayName, matchKind, relationship}` 5개뿐(취향·연락처 없음).
  - `people.get` 뷰: 승인 후 `following`, 요청 중 요청자 `request_stage(requestDirection:'out')`, 수신자 `request_stage(intro)`, 거절·취소·언팔 후 `minimal`.
- **사용자 검수 "승인 후에도 검색 결과에 팔로우 요청 버튼" 의 원인**은 서버가 아니라 UI 쪽입니다:
  1. Stage 4A `discovery-search.js` 는 검색 결과의 `relationship` 을 보지 않고 **항상 '팔로우 요청' 버튼**을 그립니다(클릭하면 send 화면으로 이동).
  2. Stage 4A mock 의 `search.profiles` 는 항목에 `relationship` 을 아예 넣지 않습니다(`identity(t)`).
  → **짚희 Stage 4A.1 에서**: 검색 항목의 `relationship` 으로 버튼을 고르세요(`following`/`mutual` → '팔로잉' 또는 숨김, `pending_out` → '요청함', `pending_in` → '받은 요청 보기', `none`/`follower` → '팔로우 요청'). 승인·거절 등 뒤에는 `subscribe` 이벤트로 열려 있는 검색 결과를 재조회하세요(서버는 캐시 없음).
- **어댑터 결함 1 수정**: `adapter.search.profiles` 의 기본 `mode` 가 `'handle'` 이라 Stage 4A mock(기본 = 이름+핸들)과 달랐습니다 → 기본값을 **`'both'`** 로 변경(서버 raw RPC 기본은 `'handle'` 유지). 앞의 `@` 도 떼고 보냅니다(`'@handle'` → `'handle'`).
- **서버 결함 2 수정(지연 만료)**: 만료된 대기 요청이 남아 있으면 관계 표시는 `none` 인데 `send_follow_request` 가 `request_exists` 로 막혔습니다 → `send_follow_request` 가 **이 쌍의 만료된 대기 요청을 먼저 `expired` 로 종결**(임시 공개 회수·소개 삭제)한 뒤 새 요청을 받도록 수정. 승인·거절·취소·공개 변경도 만료된 대기 요청은 `invalid_input`("만료된 요청입니다.")으로 거절.
- 어댑터 테스트: `search` 기본 both·@ 제거·relationship passthrough.
- 테스트: §16-1 (전환 9가지 + 만료 지연 + 검색/조회 일치).

### 2-4. 양방향 Archive 삭제 · 계정별 권한 회수 ✅ 검증 보강

- 서버 `tastecard_v3_block_user` 는 한 트랜잭션에서 `(owner=나, subject=상대)` 와 `(owner=상대, subject=나)` Archive 행을 **모두 삭제**(`removedArchives` 에 합산)하고, 양방향 `follows` 삭제 → `follow_permissions` FK `ON DELETE CASCADE` 로 즉시 권한 행도 사라집니다.
- 신규 테스트 **§16-5**:
  - 양쪽 Archive 에 서로의 명함이 보존된 상태(각자 unfollow 로 실제 생성)에서 차단 → `removedArchives=2`, **상대방(S14)의 Archive 목록·상세에서 사라짐**(목록 0·`get_archive` `not_found`)·DB 0행.
  - 양방향 `follow_permissions` 가 `contact/allergy` 공개로 켜져 있어도 차단 직후 **0행** · `permissions.get` `not_followed`(양쪽) · `people.get` `not_found` · 상대 `profile_cards` RLS 0건 · `follow_permissions` RLS 0건 · following/followers 0.
- **"상대방 Archive 에서 명함이 사라지지 않는 것으로 보임"** — DB/RPC 는 위처럼 정상 삭제합니다. 화면에서 이렇게 보였을 수 있는 원인:
  1. **Realtime DELETE 전달 조건**: `archive_entries`·`follow_permissions`·`follows` 는 `supabase_realtime` publication 에 있으나, DELETE 이벤트에 `old_record`(owner_id 등)가 실려 RLS 평가를 통과하려면 **`replica identity full`** 이 필요합니다(2026-12-18 `d7b0ef7` 에서 스키마 11d 가 설정, **v3 프로젝트에는 아직 미적용** — 스키마를 한 번 더 실행해야 합니다). 그 전에는 상대 클라이언트에 삭제 이벤트가 오지 않아 화면이 갱신되지 않습니다.
  2. Stage 4A preview 는 열려 있는 카드만 재조회합니다 — Stage 4A.1 UI 는 `subscribe` 이벤트(어느 테이블이든) 때 **열려 있는 목록·상세를 무조건 재조회**하고, 포커스 복귀 시에도 재조회해 주세요(계약 §7 그대로).
  3. `block_user` 는 `archive_consents` 를 건드리지 않습니다(보관 동의는 명함 주인의 설정). Archive 는 `archive_entries` 만 봅니다.
- 어댑터: `subscribe` 가 넘기는 테이블 6개(`follows, follow_permissions, follow_requests, profile_cards, blocks, archive_entries`)를 테스트로 고정.

### 2-5. 보낸 요청(outgoing) 다섯 상태 조회·구분 ✅ 보완

- `tastecard_v3_list_follow_requests(p_direction, p_cursor, p_limit, p_status)` — **`p_status` 선택 필터 추가**(`pending|accepted|rejected|cancelled|expired`, null=전체), 반환에 **`status`**(적용된 필터)와 **`counts`**(방향별 상태별 건수, 필터 전) 추가. 기존 3인자 호출과 하위 호환(구 시그니처는 DROP 후 4인자로 재생성).
- 상태 문자열은 계약·mock 과 같이 **`cancelled`**(영국식, 두 개 l)입니다. 가상테스터A 님 회신의 `canceled` 표기는 이 값과 같은 의미 — mock/UI 매핑도 `cancelled` 로 맞춰 주세요(`request-flow.js` 는 이미 `cancelled` 매핑).
- 다섯 상태 모두 종결 요청도 목록에 그대로 남습니다(차단 관계만 제외). 각 항목 DTO 에 `status`, `respondedAt` 포함. 종결 요청에는 `intro`·`sourceGathering` 키와 `requester.card`/`contact`/`allergy` 가 없습니다(기존 규칙 유지).
- 어댑터: `requests.list({direction, cursor, limit, status})` → `p_status` 전달, 반환에 `status`·`counts` 유지.
- 테스트: §16-2 (보낸 요청에 다섯 상태 모두 · counts · status 필터 · 잘못된 status `invalid_input` · 종결 DTO 키 없음), adapter `requests.list` 테스트.

### 2-6. 요청 종료 후 자기소개(`intro_note`)·임시 공개 삭제 재검증 ✅ 검증 보강 + 지연 만료 강화

- 서버는 종결 시 `disclosure_contact=false, disclosure_allergy=false` + `follow_request_intros` 행 삭제를 **한 함수 `close_request`** 로 처리합니다. 승인·거절·취소·차단 모두 `close_request` 경유, 만료는 `expire_requests` 가 같은 정리를 합니다. (요청 DTO 도 pending 일 때만 intro·요청자 카드·임시 공개를 싣습니다.)
- 신규 테스트 **§16-3** — 각각 소개 1행 + 임시 공개 2개를 가진 요청을 만들어 종료 후 DB(`disclosure_* = false`, 소개 행 0)와 응답 DTO(`intro` 없음·요청자 `card`/`contact` 없음)를 확인:
  - (a) 승인 · (b) 거절 · (c) 취소 · (d) 만료(목록 지연 만료) · (e) 만료된 대기 요청은 승인/공개 변경 `invalid_input` · (f) 차단(`cancelledRequests=1` → `cancelled`).
- **추가 수정(지연 만료)**: 만료 시각이 지났지만 아직 종결되지 않은 대기 요청은 승인·거절·취소·공개 변경이 실행되지 않습니다(§2-3). 지연 만료가 실행되는 경로(`${list_follow_requests}`·`expire_requests`·cron·재요청)에서 소개·임시 공개가 지워집니다.
- 참고: 승인·거절·취소 안에서 만료를 확인할 때 함수가 예외를 던지면 그 트랜잭션(같은 호출)의 변경은 롤백되므로, "만료된 요청 거절" 자체는 상태 변경 없이 오류만 돌려주고 실제 `expired` 종결은 다음 목록 조회/지연 만료·cron 이 합니다(테스트 §16-3(e) 가 이 순서를 확인).

### 2-7. 요청 이력 보관 기간 설정 분리 ✅

- 새 운영 설정: **`v3_settings.follow_request_history_days`** (기본 `90`, 0 이하 = 자동 삭제 안 함/보관). 헬퍼 `tastecard_v3_request_history_days()`(내부).
- `tastecard_v3_prune_private_data` 가 이 값을 읽어 **종결된(accepted/rejected/cancelled/expired) `follow_requests`** 중 `responded_at`(없으면 `created_at`)이 보관 일수를 넘긴 행을 삭제합니다(소개는 FK CASCADE). 반환에 `oldTerminalRequests`·`requestHistoryDays` 추가.
- 정책 확정 전까지는 **설정값만 바꾸면 됩니다**(SQL 재실행 불필요). `pg_cron` 잡 `tc3-prune-private` 은 기존 `prune_private_data(false, 180)` 그대로.
- 문서: `migrations/v3.0/README.md` §3 운영 스위치 · `verify.sql` §1·§12 기대값.
- 테스트: §16-6 (기본 90 · 100일 지난 종결 요청 정리·40일 요청 유지 · 0 이면 보관).

---

## 3. API · 어댑터 변경 요약 (Stage 4A.1)

| 구분 | 내용 | 어댑터 |
|---|---|---|
| RPC 추가 | `tastecard_v3_remove_private_group(p_user, p_group)` | `privateRecords.removeFromGroup(userId, groupId)` |
| RPC 시그니처 확장 | `tastecard_v3_list_follow_requests(..., p_status text default null)` → `status`, `counts` | `requests.list({..., status})` → `status`, `counts` |
| DTO 확장 | `list_private_records` 항목 `note`(nullable)·`updatedAt`·`groups:[{id,name}]` | `privateRecords.list()` 그대로 |
| DTO 확장 | `get_my_profile`: `searchableExplicit`, `searchPolicy` / `account_state.searchable` 기본 허용 | `profile.get()` 에 `searchableExplicit`, `searchPolicy` 추가 |
| 정책 변경 | `searchPolicy.nameExposure='opt_out'`, `defaultSearchable=true`, `profile_cards.searchable` default true | `profile.get().searchable`, `emptyProfile.searchable=true` |
| 어댑터 기본값 변경 | `search.profiles` 기본 `mode='both'`, `query` 앞 `@` 제거 | — |
| 내부 헬퍼 | `tastecard_v3_default_searchable`, `tastecard_v3_request_history_days`, `tastecard_v3_expire_request_if_due`, `tastecard_v3_private_record_scope` (전부 anon/authenticated 차단 — 권한 감사 대상) | — |
| 설정 | `search_name_policy='opt_out'`, `follow_request_history_days='90'`, `search_opt_out_migrated` 마커 | — |
| 오류 코드 | 새 코드 없음. 만료된 요청 조작은 `invalid_input`, 개인 기록 경로가 아닌 상대는 `not_blocked`(기존) | `KNOWN_CODES` 변경 없음 |

- `schema_version` 은 `3.0-stage3` 유지. `v3/schema_v3.sql` 재실행 멱등(신규 테스트 199·252 가 재실행 확인).

---

## 4. 사용자 검수 결과 4건 — 확인 사항

| 검수 결과 | 서버·브리지 확인 | 짚희 Stage 4A.1 에서 할 일 |
|---|---|---|
| 설정·변경 후 완료 피드백 부족 | 서버 변경 없음(설정 RPC 응답에 최신값 포함: `set_searchable` → `searchable`·`policy`, `archive.setConsent` → `allowArchive`·`purgedSnapshots`) | 저장·변경 성공 뒤 토스트/인라인 "저장됨" 표시(예: `host.toast('저장됐어요.','ok')`), 저장 중 버튼 비활성, 실패 시 오류 코드별 문구 |
| 팔로우 승인 후 검색 결과에 여전히 '팔로우 요청' 버튼 | **서버 `relationship` 은 정확**(§2-3, §16-1). 원인은 UI 가 `relationship` 을 안 보는 것 + mock 검색 항목에 `relationship` 없음 | 검색 결과 `relationship` 으로 버튼 분기 + 이벤트/포커스 시 재조회. mock `search.profiles` 항목에 `relationship` 추가 |
| 차단 후 상대방 Archive 에서 명함이 사라지지 않는 것으로 보임 | **서버는 양방향 삭제 확인**(§2-4, §16-5). Realtime DELETE 는 `replica identity full` 적용(스키마 재실행) 후 전달 | 모든 `subscribe` 이벤트에서 열려 있는 화면 재조회, `relationship`·권한 회수 결과가 비면 DOM 즉시 비우기(캐시 없음) |
| 차단 후 모임 인원수 유지 확인 | **기존 동작 유지 확인**(§16-1: 차단해도 `list_gatherings.memberCount`·`gathering_members` 2행 그대로, 차단당한 쪽 목록에도 남음). 모임 내 차단 정책은 추가 결정 전까지 변경 없음 | 모임 목록 `memberCount` 를 그대로 표시(서버 값). 모임 내 차단 정책 생기면 별도 반영 |

---

## 5. 호스트 브리지 계약 — v2.4 모임 ↔ v3 3메뉴 UI (`app.js` · `TasteCardHost`)

`app.js` 가 `window.TasteCardHost`(= `window.TasteCardCore.host`) 를 노출합니다. v3 셸/UI(짚희 Stage 4A.1)는
`TasteCardV3.StoreV3.create({ rpc: Store.rpcRaw, session: host.session, ... })` 로 만든 `adapter` 와 함께 이 `host` 를 그대로 받아
Stage 4A UI 가 쓰던 `mount(root, { adapter, host, viewer, target, mode })` 형태로 연결하면 됩니다.

```js
// 예 — 3메뉴 셸(app/짚희 통합부)에서
const host = window.TasteCardHost;                  // == TasteCardCore.host
const adapter = TasteCardV3.StoreV3.create({
  rpc: window.TasteCardStore.rpcRaw,                // v3 프로젝트 연결 시
  session: () => host.session(),
  realtime: myRealtimeImpl                          // 선택
});
host.setNavigator(({ mode, params }) => showV3(mode, params));   // host.navigate('send', {...}) 를 받을 함수
```

### 5-1. 메서드 (모두 Promise 반환 — 실패는 `Error.code` 로 구분)

| 메서드 | 하는 일 | 반환 / 오류 |
|---|---|---|
| `host.openGathering(slug, opts?)` | 기존 v2.4 모임방 `#g/{slug}` 열기(초대 토큰이 있으면 `?t=` 와 `Store.rememberInvite` 유지) | `{ok:true, slug}` · 잘못된 slug `invalid_input` |
| `host.openGatheringCreate(opts?)` | 기존 v2.4 모임 만들기 화면 `#/host` (방장 카드 공유·성인 확인은 기존 폼) · `{title, defaultRegion}` 프리필 | `{ok:true, route:'#/host'}` |
| `host.createGathering({title, adultConfirmed:true, defaultRegion?, maxMembers?})` | v2.4 `Store.createGathering` 으로 **바로 생성 → 모임방 이동**, 초대 토큰을 이 탭에 보관 | `{ok:true, id, slug, title, inviteToken}` · 제목 없음 `invalid_input` · 성인확인 없음 `adult_required` |
| `host.joinGathering(input)` | 초대 링크/`slug:token`/`slug` 문자열 또는 `{slug, token}` → 모임방(참여 폼)으로 이동 | `{ok:true, slug, token}` · 형식 오류 `invalid_input` |
| `host.openJoinGathering()` | 기존 v2.4 초대 코드 입력 모달 | `{ok:true, mode:'modal'}` |
| `host.navigate(mode, params)` | `'#'` 로 시작하면 앱 라우트 이동. `'gathering'`·`'host'` 특수 처리. 그 밖의 mode 는 `setNavigator` 로 등록한 v3 셸 함수 호출 + `'navigate'` 이벤트 | `{ok:true, mode}` |
| `host.setNavigator(fn)` | v3 셸 내부 화면 전환 함수 등록(`fn({mode, params})`) · 해지 함수 반환 | `() => void` |
| `host.toast(message, tone?)` | 앱 토스트 | — |
| `host.confirm({title, text, confirmLabel?, cancelLabel?})` | 앱 모달 확인 → **Promise\<boolean\>** (확인 true, 취소·배경·Esc 닫기 false) | `Promise<boolean>` |
| `host.session()` | `{userId, isPermanent, handle}` — v3 어댑터 `session` 으로 그대로 | — |
| `host.currentRoute()` | `{name, slug, token}` | — |
| `host.flags` | `{v3Enabled, schemaExpect, searchPolicy, gatheringBlockPolicy:'keep', auth, notify}` — `config.js` `V3` 값 그대로(현재 `v3Enabled:false`) | — |

### 5-2. 이벤트 (`host.on(name, cb)` → 해지 함수, `host.off(name, cb)`)

| 이벤트 | 언제 | payload |
|---|---|---|
| `gathering-created` | 방장 폼 저장 성공 · `host.createGathering` 성공 | `{id, slug, via}` |
| `gathering-opened` | 모임방 라우트(`#g/{slug}`) 진입 — `openGathering`·`joinGathering`·직접 해시 모두 | `{slug, hasToken}` |
| `gathering-joined` | v2.4 참여 폼 제출 성공(멤버가 됨) | `{id, slug}` |
| `gathering-joining` / `gathering-create-requested` | `joinGathering` / `openGatheringCreate` 호출 시 | `{slug, hasToken}` / `{}` |
| `navigate` | `host.navigate(mode)`(비-해시) | `{mode, params}` |
| `route` | 앱 라우트 변경 | `{name, slug}` |

- 같은 이벤트가 전역 `CustomEvent('tastecard:host:<name>')` 로도 나갑니다.
- **모임 내 차단 정책**: `gatheringBlockPolicy:'keep'` — 차단해도 모임 카드·멤버십·인원 수는 기존 동작 유지(추가 결정 전까지 변경 없음).

---

## 6. 짚희 Stage 4A.1 체크리스트

1. **검색 결과**: `relationship` 분기(§2-3) + mock `search.profiles` 항목에 `relationship` 추가. `adapter.search.profiles` 는 이제 기본 `mode:'both'` 이므로 mock 도 같은 기본값 유지.
2. **privateRecords 화면**: 항목의 `groups` 를 표시하고 그룹별 "그룹 해제"(`adapter.privateRecords.removeFromGroup(userId, groupId)`) · "기록 삭제"(`remove`)를 제공. `note:null`(그룹만 있음) 처리.
3. **보낸 요청 목록**: `adapter.requests.list({direction:'out', status?})` 의 `counts` 로 상태 탭/배지, `status` 로 필터. 상태 문자열 `cancelled` 유지.
4. **종료 후 정리 UI**: 승인·거절·취소·만료·차단 뒤 열려 있는 요청/명함 뷰에서 `intro`·임시 공개 값 즉시 제거(서버가 이미 안 보냄).
5. **이벤트 갱신**: `adapter.subscribe`(또는 host 이벤트) 수신 시 열려 있는 목록·상세 재조회. `relationship`·`membership` 이 비면 DOM 즉시 비우기.
6. **호스트 연결**: 모임 목록 "모임 열기" → `host.openGathering(x.slug)`, "새 모임" → `host.openGatheringCreate()`, "초대 코드로 참여" → `host.openJoinGathering()` / `host.joinGathering(input)`, 확인 모달 → `host.confirm(...)`.
7. **피드백**: 저장·변경 성공/실패 토스트(검수 1번).
8. **mock 정렬**: `privateRecords` DTO(`groups`·nullable `note`)·`requests.list` `status`/`counts`·검색 `relationship` 을 서버와 맞추기.

---

## 7. 검증 결과 (2026-12-18, 로컬 PGlite · Chromium · 실제 PostgreSQL)

| 스위트 | 결과 |
|---|---|
| `tests/sql/run_v3_sql_tests.py` (Phase 1 + Stage 3/4A/4A.1) | **199 / 199** (187 → +12: opt-out 정책·마이그레이션·회원가입 기본값) |
| `tests/sql/run_v3_stage3_tests.py` | **252 / 252** (165 → +87: §16 Stage 4A.1 — 검색 관계 전환·보낸 요청 5상태·종료 정리·개인 기록·양방향 차단·보존 기간) |
| `tests/v3/adapter_browser.py` (Chromium) | **42 / 42** (검색 기본 both·@ 제거, requests.list status/counts, privateRecords.removeFromGroup, subscribe 테이블 6개) |
| `tests/v3/host_bridge_browser.py` (Chromium, 신규) | **25 / 25** (TasteCardHost — openGathering·생성·참여 콜백·confirm·navigate·이벤트) |
| `tests/v3/storage_otp_browser.py` (Chromium) | **20 / 20** |
| `tests/concurrency/run_v3_concurrency_tests.py` (실제 PostgreSQL) | **40 / 40** |
| `tests/sql/run_sql_tests.py` (v2.4 회귀) | **296 / 296** |
| `tests/e2e.py` (v2.4 회귀, app.js 호스트 브리지 추가 뒤) | **370 / 370** |

> Node 실행기(`node --test tests/v3/adapter.test.mjs`)는 이 작업 환경에 node 가 없어 실행하지 못했습니다(같은 케이스를 Chromium 으로 확인).
> e2e 실행이 `tests/shots/*.png`를 재생성하므로 커밋 전 되돌렸습니다.
> 로그: `/workspace/tmp/s41_v3sqlb.log`, `s41_stage3b.log`, `s41_adapter.log`, `s41_host.log`, `s41_otp.log`, `s41_conc.log`, `s41_v24sql.log`, `s41_e2e.log`.

## 8. 실환경(v3 프로젝트) 반영 상태

| 항목 | 상태 |
|---|---|
| `main`·v2.4 운영(`tastecard-seoul`) | **변경 없음** |
| `config.js` (`SUPABASE_URL`/`ANON_KEY` 빈 값 · `V3.enabled:false` · `CAPTCHA:null`) | **그대로** |
| `tastecard-seoul-v3` 스키마 재적용 | **미실행** — 이번 작업 범위 밖(운영 DB 변경 없음). 반영하려면 `v3/schema_v3.sql` 을 한 번 더 실행(멱등) → opt-out 마이그레이션 · 새 RPC · **replica identity full** 적용 → `verify.sql` §17 확인 |
| Realtime DELETE(차단 시 양방향 Archive 삭제) 실환경 | replica identity full 적용 뒤 실환경 확인 필요(이번 작업은 로컬 검증만) |
| `pg_cron` | 변경 없음(`tc3-prune-private` 이 새 설정 `follow_request_history_days` 를 자동으로 읽음) |

## 9. 남은 것 / 미결

- **모임 내 차단 정책** — 추가 결정 전까지 기존 동작 유지(`memberCount`·멤버십 보존). 결정되면 `block_user`/`list_gatherings` 정책 추가.
- **요청 이력 보관 기간** — `follow_request_history_days` 기본 90일(잠정). 정책 확정 시 `v3_settings` 값만 변경.
- **`v3/schema_v3.sql` 의 `schema_version='3.0-stage3'` 문자열** — 추가형 변경이라 유지. GA 시점에 정리.
- **`.github/workflows/ci.yml`** — 여전히 v2.4 3개 스위트만 실행(v3 스위트는 로컬 검증). v3 테스트·`host_bridge_browser.py` 를 CI 에 넣을지는 별도 결정.
- **Realtime publication 실환경** — `v3/schema_v3.sql` 재실행으로 `replica identity full` 이 v3 프로젝트에 적용되는지 확인 필요.
