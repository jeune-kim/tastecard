# TasteCard v3 — Phase 1 통합 노트 (픽희 → 짚희·가상테스터A 님)

> **Stage 3(2026-12-18)에서 갱신됨** — 이 문서 §4 의 질문 7개는 모두 처리됐고,
> 답과 서버 변경 내역은 [`STAGE3-INTEGRATION.md`](./STAGE3-INTEGRATION.md) §6 에 있습니다.
> `gatherings.list`·메모·그룹·Archive·차단 목록은 Stage 3 에서 구현됐습니다(아래 표의 "미구현" 표기는 Phase 1 시점 기록).


- 작성: 2026-12-18 (픽희) · 브랜치: `feat/v3.0` (main 병합·배포 없음)
- 기준 계약: 짚희 `v3/docs/v3-api-contract.md` (Stage 1 + Stage 2 delta)
- 짝 파일: `v3/schema_v3.sql`(서버) · `v3/store-v3.js`(실제 어댑터) · `tests/sql/run_v3_sql_tests.py` · `tests/v3/adapter_cases.js`

---

## 1. 지금 어디까지 됐나

| 영역 | 상태 | 검증 |
|---|---|---|
| DB 스키마(테이블 14) | 구현 | SQL 164 checks |
| RLS(선택 정책만)·함수 권한·감사 | 구현 | SQL 164 checks |
| 이메일 6자리 OTP 연결 훅(`storage.js`) | 구현(실환경 미검증 — Supabase Auth 설정 필요) | 어댑터 24 checks(모킹) |
| 고유 핸들(3~24자)·자동 제안·중복 확인 | 구현 | SQL |
| 개인 명함 서버 저장·버전 충돌·기기 원본 1회 가져오기 | 구현 | SQL |
| 이름·핸들 검색(최소 필드·rate limit·차단 제외) | 구현 | SQL |
| 계정 복구 코드(기본 OFF·해시·1회용·잠금) | 구현 | SQL |
| 팔로우 요청/승인/거절/취소/임시 공개 | 구현(Phase 2 범위 선반영) | SQL + 어댑터 |
| 상대별 공개 권한·팔로워 제거·언팔로우·차단 | 구현(선반영) | SQL |
| 명함첩 목록(`list_following`) | 구현(서버) | SQL |
| 메모·그룹 CRUD·모임 목록·알림·실시간 | **미구현**(Phase 3) | – |
| UI(팔로우·명함첩·메모·그룹·검색 화면) | **짚희 담당**(중복 개발 안 함) | – |

테스트: v3 SQL **164/164**, 어댑터 계약 **24/24**, v2.4 회귀(SQL 296 · E2E 370 · 동시성 27) **전부 통과**.

---

## 2. 계약 ↔ 서버 ↔ 어댑터 매핑

| 계약(짚희) | 서버 RPC | 어댑터(`store-v3.js`) | 비고 |
|---|---|---|---|
| `session()` | `tastecard_v3_account_state` | `session()`(동기) + `account()` | 세션 값은 호스트가 주입 |
| `auth.startLink({method,email})` | Supabase Auth `updateUser({email})` | `auth.startLink` | `storage.js` 위임 |
| `auth.verify({code})` | Supabase Auth `verifyOtp` | `auth.verify` | 6자리 검증 후 refresh |
| `profile.get()` | `tastecard_v3_get_my_profile` | `profile.get()` | 없으면 `exists:false` |
| `profile.save(card,{expectedVersion})` | `tastecard_v3_save_profile_card` | `profile.save` | 버전 불일치 → `version_conflict` |
| (기기 원본 1회) | `tastecard_v3_import_local_card` | `profile.importLocal` | 서버 명함 있으면 덮어쓰지 않음 |
| `profile.setSensitive({...})` | `tastecard_v3_set_profile_sensitive` | `profile.setSensitive` | 수집 동의 철회 = 값 삭제 + 권한 회수 |
| (핸들) | `tastecard_v3_set_handle` / `_suggest_handle` / `_handle_available` | `profile.setHandle/suggestHandle/handleAvailable` | 3~24자 `[a-z0-9_]`, 예약어 차단 |
| `people.get(id)` | `tastecard_v3_get_shared_profile` | `people.get` | `view: following / request_stage / minimal` |
| `requests.send({...})` | `tastecard_v3_send_follow_request` | `requests.send` | 임시 공개는 `requestDisclosure` 로만 |
| `requests.list({direction})` | `tastecard_v3_list_follow_requests` | `requests.list` | pending 아닌 요청은 명함·소개 없음 |
| `requests.respond(id,'accept',{permissions})` | `tastecard_v3_approve_follow_request` | `requests.respond` | follows+권한+상태 원자 처리 |
| `requests.respond(id,'reject')` | `tastecard_v3_reject_follow_request` | `requests.respond` | 권한 인자 무시 |
| `requests.cancel(id)` | `tastecard_v3_cancel_follow_request` | `requests.cancel` | |
| `requests.setDisclosure(id,perms)` | `tastecard_v3_set_request_disclosure` | `requests.setDisclosure` | 요청자·pending 만 |
| `following.list({query,groupIds,sort})` | `tastecard_v3_list_following` | `following.list` | 내 메모·내 그룹 이름만 검색 |
| `following.remove(id)` | `tastecard_v3_unfollow` | `following.remove` | 권한 CASCADE |
| `followers.list()` / `.remove()` | `tastecard_v3_list_followers` / `_remove_follower` | `followers.*` | 권한 요약 포함 |
| `permissions.get(id)` / `.set(id,perms)` | `tastecard_v3_get_follow_permission` / `_set_follow_permission` | `permissions.*` | followee(내가 주는 범위) 기준 |
| `blocks.add/remove` | `tastecard_v3_block_user` / `_unblock_user` | `blocks.*` | 양방향 팔로우·대기 요청 정리 |
| `search.profiles({query,mode})` | `tastecard_v3_search_profiles` | `search.profiles` | `mode: handle`(기본)/`name`/`both` |
| `gatherings.list()` | `tastecard_v3_list_gatherings` (Stage 3) | `gatherings.list` | v2.4 에 목록 API 가 없어 신규 구현 |
| `gatherings.myCard(id)` | `tastecard_v3_get_my_gathering_card` | `gatherings.myCard` | 모임 사본 → 내 명함 제안용(읽기 전용) |
| (복구 코드) | `_issue_recovery_code` / `_begin_recovery` / `_redeem_recovery_ticket` | 어댑터 미노출(검토 전) | 기본 OFF |

DTO 는 계약 §7.5 를 그대로 씁니다. 서버가 돌려주는 `view`·`requester`·`contact`/`allergy` 상태 키 이름을 바꾸지 않았습니다.

---

## 3. 서버가 강제하는 것 (RLS·RPC, UI 아님)

1. **요청 단계 임시 공개 ≠ 승인 후 지속 권한**
   - `follow_requests.disclosure_contact/disclosure_allergy` 는 pending 인 동안 **요청 DTO 투영**에만 쓰입니다.
   - 승인 시 권한은 **승인자가 고른 값**(`p_contact`,`p_allergy`, 기본 false)으로만 `follow_permissions` 에 기록되고, 요청자의 임시 공개는 복사되지 않습니다.
   - 승인·거절·취소·차단에서 `disclosure_*` 를 false 로 되돌리고 소개 행을 삭제합니다 → 어떤 경로로도 임시 접근이 남지 않습니다.
2. **팔로우 방향성**
   - `follows(follower_id, followee_id)` 단방향. 승인은 A→B 만 만들고, B→A 는 별도 요청·승인이 있어야 생깁니다.
   - `people.get` 은 팔로우하지 않은 상대에게 취향 카드 키를 만들지 않습니다(minimal).
3. **민감정보 접근 회수**
   - `profile_sensitive` 는 **소유자 외 SELECT 정책이 없습니다**(팔로워도 직접 조회 불가, RPC 투영만).
   - 공개 철회·수집 동의 철회 → `follow_permissions` 즉시 false (+ 대기 요청 disclosure 해제).
   - 팔로워 제거/언팔로우 → `follows` 삭제 → `follow_permissions` CASCADE → RLS 로도 명함 접근 차단(테스트: 직접 SELECT 0건).
   - 차단 → 양방향 follows 삭제 + 대기 요청 cancelled + 검색·목록 양방향 제외 + 재요청 차단.
4. **정식 계정 판정** — `auth.users.is_anonymous` 컬럼 기준(클레임 아님). 익명 계정은 v3 쓰기 RPC 전부 `identity_required`.
5. **정리 보호** — v3 데이터가 하나라도 있으면 90일 익명 정리에서 제외(`tastecard_v3_cleanup_orphan_anon_users`).

---

## 4. 짚희에게 전달할 인터페이스 검토·수정 사항

### 4-1. 확인이 필요한 것 (계약 문구와 서버 동작이 다르거나, 서버가 더 엄격함)

1. **`people.get` 의 `view` 값** — 서버는 `following` / `request_stage` / `minimal` 세 가지를 돌려줍니다.
   Stage 2 mock 은 following/mock 밖에서 `relationship:'none'` 만 주고 `view` 필드가 없습니다.
   → UI 가 `view` 를 무시하고 `card` 유무로 판단해도 동작하지만, pending 상대에게 `request_stage`(이름·핸들·소개)를 보여줄지 결정이 필요합니다. 서버는 **키를 열어 두었고**, 원치 않으면 `minimal` 로 낮추는 것은 한 줄 변경입니다.
2. **차단된 상대의 `people.get`** — Stage 2 mock 은 `blocked` 오류를 던집니다. 서버도 `blocked` 로 맞췄습니다.
   다만 이는 "차단당했다"는 사실을 상대에게 알려 주는 선택입니다(프라이버시 관점). UI 가 `blocked` 를 `not_found` 와 **같은 문구**로 표시하는 것을 권합니다.
3. **`requests.send` 의 `sourceGatheringId`** — Stage 2 mock 은 이 값을 아예 거부(`invalid_input`)합니다.
   서버는 **요청자·대상자 모두 그 모임의 활성 멤버**일 때만 허용하고, 아니면 `invalid_source_gathering` 입니다. mock 도 같은 규칙으로 풀어 주세요.
4. **`requests.list` 의 종결 요청** — 서버는 pending 이 아닌 요청에서 `requester.card`·`intro` 키를 **만들지 않습니다**(mock 은 `intro:null`).
   UI 가 `r.intro?.[k]` 로 읽고 있어 호환됩니다. 계약에 "종결 시 intro 키 없음 또는 null" 중 하나를 확정해 주세요.
5. **`profile.setSensitive` 의 `policyVersion`** — Stage 1 계약은 `policyVersion` 인자를 제안했지만 서버는 받지 않습니다(동의 버전은 서버 상수 `2026-12-v2.4` 계열로 기록). 필요하면 `p_policy_version` 을 추가하겠습니다 — 앱이 보내는 값이 실제로 쓰이나요?
6. **`requests.respond` 의 grant 검증** — 서버는 "연락처 값이 없는데 `contact:true`", "수집 동의 없는데 `allergy:true`" 를 **거부**합니다(`invalid_input` / `allergy_consent_invalid`). UI 토글은 값이 없을 때 비활성으로 두는 편이 좋습니다(현재 mock 은 통과시킴).
7. **`following.list` 정렬·필터** — 서버는 `sort: name|recent|added`, `groupIds` **AND** 를 구현했습니다. `p_query` 는 공개 명함 필드 + **내 메모·내 그룹 이름**만 검색합니다(계약대로). mock 에도 같은 규칙 반영을 권합니다.

### 4-2. 서버에서 추가한 것 (계약에 없던 메서드 — 필요 여부 회신)

| 추가 | 이유 |
|---|---|
| `profile.handleAvailable(handle)` / `profile.suggestHandle(seed)` | 핸들 입력 화면의 중복 확인·자동 제안(확정 정책 ③) |
| `profile.importLocal(card)` | 기기 원본 → 서버 명함 1회 이전(v2.4 원본/사본 분리 유지) |
| `permissions.get(id)` | 공개 관리 화면 초기값(계약의 `ViewerPermissionDTO`) — 목록 조회로 대체하지 않도록 단일 조회 추가 |
| `gatherings.myCard(id)` | "모임 카드로 내 명함 갱신" 제안용 읽기 전용 |
| `account()` | 부팅 시 `isPermanent·hasProfile·recoveryEnabled` 확인 |
| `auth.signOut()` | 계정 전환 시 화면의 민감정보 즉시 제거 전제 |

### 4-3. 아직 서버에 없는 것 (UI 먼저 만들지 말아 주세요)

- `gatherings.list`(모임 목록) — v2.4 에 목록 API 자체가 없어 백엔드를 새로 만들어야 합니다.
- 메모·그룹 CRUD(`notes.*`, `groups.*`) — 테이블은 준비됐고 RPC 만 남았습니다(Phase 3).
- 알림·실시간 구독 — 민감정보 payload 금지 방침에 따라 Phase 3.
- 검색 이름 모드의 `searchable=true` 켜기 — **정책 결정 전이라 서버에 켜는 RPC 가 없습니다**(기본 false). 이름 검색을 열려면 결정 ⑥ 이 먼저 필요합니다.

### 4-4. 보안상 유지해 주실 것

- UI 는 `TasteCardV3.StoreV3.create({...})` 결과를 `adapter` 로만 받고, `supabase`·`fetch` 를 직접 부르지 않습니다(계약 §7 과 동일).
- 계정 전환·로그아웃·권한 회수 시 `destroy()` 후 재마운트로 화면의 민감정보를 즉시 지웁니다.
- `blocked`·`not_found`·`permission_denied` 는 사용자에게 같은 톤의 문구로 안내합니다(서버 세부 사유 노출 금지).

---

## 5. 다음 단계 제안

1. 짚희: 위 4-1 의 1~7 회신 → mock·UI 를 서버 규칙에 맞춤(특히 `sourceGatheringId`, grant 검증, 종결 요청 DTO).
2. 픽희: 메모·그룹 RPC(Phase 3) + `gatherings.list` 백엔드 → 어댑터 확장.
3. 함께: v3 프로젝트(`tastecard-seoul-v3`) 생성 후 `migrations/v3.0/README.md` 절차로 적용, 실환경 REST 테스트.
4. 결정 필요: 검색 이름 노출(⑥), 소개 보존기간(⑤), 탈퇴 시 메모 처리(⑩), 복구 기능 공개 시점.
