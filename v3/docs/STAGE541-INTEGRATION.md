# TasteCard v3.0 — Stage 5.4.1 보안 보완 · Private Broadcast · 모임 내 차단 양측 표시 (2026-12-24)

> 기준선: `feat/v3.0` `d886058` (Stage 5.4) · 테스트 프로젝트 `tastecard-seoul-v3` (`tjwdcjzwpvchwzrpniug`) · Free plan · ₩0
> 이 문서는 **Stage 5.4.1 에서 바뀐 것과 실서버 재검증 결과**를 기록합니다.
> 운영 `main`(`f7b7902`) · 운영 DB(`tastecard-seoul`) · 검수 사이트(`tastecard-preview`) · `.github/workflows/ci.yml` 은 변경하지 않았습니다.
> **Stage 5.4 는 미통과 상태로 두고, 보완·재검증 결과를 Stage 5.4.1 로 보고합니다.**

## 1. 인증·보안 (Stage 5.4 항목 ③④ 보완)

### 1-1. `jwt_exp` 3,600초 → 900초 적용 (v3 프로젝트 전용)

| 항목 | 변경 전 | 변경 후 |
|---|---|---|
| `jwt_exp` (`tastecard-seoul-v3`) | 3600 | **900** |
| 그 밖의 auth 설정 243개 키 | — | **차이 0** (백업 `work-tmp/stage541/auth_config_before.json` / `after.json`) |

- 관리 API `PATCH /v1/projects/{ref}/config/auth {jwt_exp:900}` → 200, GET 재확인 900. (`jwt_exp` API 스키마 범위 0~604800 · GoTrue 는 양수)
- 검증 중 **일시적으로 20초**로 낮춰 만료 거동만 확인한 뒤 **900 으로 복원**(GET 확인). 최종 `jwt_exp = 900` · 변경 전 대비 diff 는 `jwt_exp` 하나뿐.
- 재검증(실측, 900초 토큰):
  - 발급 클레임 `exp − iat = 900`, `expires_in = 900` (이메일 계정·익명 모두).
  - 세션 유지: 새 900초 토큰으로 `get_my_profile`(exists true·v1) · `list_gatherings`(5건) 정상.
  - 자동 갱신: 만료 전 refresh 200(436ms) → 새 access `exp−iat=900` · RT 회전 · 연속 3회 갱신 모두 200 · 같은 uid.
  - 익명 참여: 익명 가입 → 모임 참여(`join_gathering`) → 카드 저장 → `list_gatherings` 1건 정상.
  - 로그아웃: local 204 → GoTrue `/user` 403 `session_not_found` · RT 400 `refresh_token_not_found` · 다른 세션 영향 없음. global 204 → 전 세션 종료. 재로그인 정상.
  - **만료된 access JWT**(일시 `jwt_exp=20` 실험): 만료 직후 GoTrue `/user` 403 `bad_jwt`(expired). PostgREST 는 **만료 +5초까지 200**(약 30초 스큐), **+35초·+90초 401 `PGRST303 JWT expired`**. 만료 후에도 refresh 는 200(세션 살아 있음).

### 1-2. Refresh Token 재사용 원인 규명 (GoTrue v2.200.0 · v1 refresh token)

- **버전**: `/auth/v1/health` → `GoTrue v2.200.0`. 이 프로젝트의 refresh token 은 **v1**(`auth.refresh_tokens` 12자 토큰 · `auth.sessions.refresh_token_counter`/`refresh_token_hmac_key` NULL → v2 카운터 방식 미사용).
- **원인**(GoTrue `internal/tokens/service.go` `RefreshTokenGrant` · v1 분기):
  1. **부모 토큰 예외** — 이미 회전된 토큰이 *현재 활성 토큰의 직전(parent)* 이면 재사용 간격과 무관하게 200 으로 **활성 토큰을 그대로 반환**합니다("클라이언트가 응답을 저장하지 못한 경우" 예외).
  2. **재사용 간격(10초)** — `security_refresh_token_reuse_interval = 10`. 다른(더 오래된) 토큰은 회전 시각 +10초 안이면 허용, **지나면 `refresh_token_already_used`(400) + `RevokeTokenFamily`(그 세션의 refresh token 전부 revoked)**.
- 실측(같은 세션 토큰 사슬 RT0→RT1→RT2):
  | 시도 | 결과 |
  |---|---|
  | RT0(직전 부모) 즉시(=12초 뒤도) 재사용 | 200 · 활성 토큰 그대로 반환 (`returned_same_as_active=true`) |
  | RT0(조부모) 재사용, 12초 경과 | **400 `refresh_token_already_used`** → 그 세션 refresh token **전부 revoked** |
  | 검출 직후 10초 내 현재 RT2 | 200(정상 회전 — RevokeTokenFamily 의 `updated_at` 갱신으로 10초 유예) |
  | 검출 후 10초 지나도록 아무도 갱신 안 함 → RT2 | **400 `refresh_token_already_used`** (세션 refresh 불가) |
  | 10초 안(빠른 사슬) 조부모 재사용 | 200(회전) — 재사용 간격 허용 |
- **실제 세션 무효화**: v1 은 `auth.refresh_tokens` 만 폐기하고 `auth.sessions` 행은 남깁니다 → 기존 access JWT 는 GoTrue `/user` 200 · PostgREST 200 으로 **exp(≤900초)까지 유효**. refresh 는 위 규칙대로 차단.
- **권장 설정**: `refresh_token_rotation_enabled=true` 유지 · `security_refresh_token_reuse_interval=10` 유지(낮추면 동시 갱신 오탐↑, 부모 예외는 설정으로 못 없앰) · `jwt_exp=900`(적용 완료) · `sessions_single_per_user` 는 UX 결정 사항(자동 로그아웃 부작용). v2 토큰 알고리즘은 관리 API 로 설정 불가(플랫폼 영역).
- **잔여 위험**: 탈취된 최신 RT 는 회전 전 1회 사용되면 부모 예외로 계속 이어질 수 있음(회전 사슬을 공격자가 먼저 가져가면 피해자는 다음 갱신에서 400 → 그때 검출·폐기). 최대 노출 = `jwt_exp`(900초).

### 1-3. 차단·동의 철회·계정 삭제 직후 **기존 JWT**(만료 전)로 무엇이 막히는가 (실측 행렬)

| 시나리오 | 호출 | 결과 |
|---|---|---|
| H→B 차단 직후 **피차단자 B**(기존 JWT) | `get_shared_profile(H)` · `send_follow_request(H)` | 400 `not_found`(없는 대상과 동일) |
| | `cards_view`·`cards`·`card_contact` G1 | H 행 0 (4행: 본인·A·D·C) |
| | `profile_cards` H · `search_profiles` · `list_following/followers/requests` | 0행 · 검색 제외 · H 제외 |
| | `get_archive(H)` | 400 `not_found` |
| | `get_my_profile`·`account_state`·`list_gatherings`·`get_my_gathering_card`·본인 카드 저장 | **200 정상**(본인 데이터·모임 참여 유지) |
| | `block_user(H)` | 200(피차단자도 차단 가능) |
| **차단자 H**(기존 JWT) | `get_shared_profile(B)`·`send_follow_request(B)` | 400 `not_found` |
| | `cards_view` G1 | B 행 0 (4행) · `list_blocks` 1건 |
| | 본인 프로필 저장 | 200 |
| 제3자 D | `cards_view` G1 5행 · `get_shared_profile(H)` following | 영향 없음 |
| A가 G1 동의 철회(`tastecard_revoke_consent`) | D 시점 `cards_view` G1 | A 카드 행 **0**(4행) · `get_shared_profile(A)` minimal |
| | A 본인 시점 | `get_my_profile` 200 · `cards_view` 5행(본인 카드 유지) · `tastecard_set_consent` 재동의 200 |
| A 민감정보 동의 철회(`set_profile_sensitive` consent false) | D 시점 `cards_view` A allergy · `get_shared_profile(A)` | 노출 0 · minimal |
| E 계정 데이터 삭제(`tastecard_v3_delete_my_profile`) 직후 **기존 JWT** | `get_my_profile` | `exists:false` · `account_state.hasProfile:false` |
| | `profile_cards`(본인) 0행 · `issue_recovery_code` 400 `recovery_disabled` · 타인 `get_shared_profile(E)` not_found | 차단 |
| | **`list_gatherings` 1건 · `cards_view` 3행(G2) · `cards` 본인 모임 카드 1행 · `tastecard_save_card(G2)` 200** | **남아 있음 — 삭제가 v2.4 모임 카드(cards·card_contact·card_allergy)와 멤버십을 지우지 않음** |
| | `block_user(A)` → 200 · `save_profile_card`(같은 핸들 새로) 200 | 기존 JWT로 새 빈 명함·차단 행 생성 가능(이전 데이터 복구 불가) |

- **발견된 추가 위험(Stage 5.4.1 신규)**: `tastecard_v3_delete_my_profile` 은 v3 테이블(profile·follows·blocks·notes·archive 등)만 지우고 **v2.4 모임 카드(`cards`/`card_contact`/`card_allergy`)·`gathering_members` 행을 남깁니다.** 그 결과 "계정 삭제" 후에도 같은 모임 참석자에게 삭제자의 모임 카드(이름·연락처·알레르기 동의분)가 계속 보이고, 기존 JWT 로 모임 카드 저장·재참여가 가능합니다. → 보완안(승인 대상): `delete_my_profile` 에서 ① `card_contact`/`card_allergy` 삭제(또는 동의 철회) ② `cards` 행 삭제 또는 이름·내용 비움(정책 결정 필요 — 참석 인원수와 타임라인 유지 위해 멤버십·memberCount 는 그대로) ③ `gathering_members.consent_*` false. Stage 5.4.1 범위에서는 **코드 미적용(승인 대기)**.
- 동의 철회·차단은 RLS·SECURITY DEFINER RPC 로 **즉시** 반영됩니다(위 표). 남는 것은 stateless access JWT 의 exp(≤900초)뿐이며, 그 창에서도 위 접근 제한은 JWT 만료와 별개로 서버에서 강제됩니다.

## 2. Realtime — Private Broadcast 최소 신호 (원본 테이블 구독 제거)

### 2-1. 구조

| 이전(Stage 5.4) | Stage 5.4.1 |
|---|---|
| `follow_requests` 를 `supabase_realtime` publication 에 두고 `postgres_changes` INSERT/UPDATE 구독(RLS) · DELETE 는 id 전 구독자 | **v3 테이블 publication 0개**(`follow_requests` 제거 · replica identity default). `follow_requests` AFTER INSERT/UPDATE/DELETE 트리거가 `realtime.send('{"kind":"follow_request_changed"}'::jsonb, 'signal', 'user:<uid>', true)` 로 **신호만** 발행 |
| 수신자 필터 = postgres_changes RLS | **`realtime.messages` RLS select 정책**: `topic = 'user:' \|\| auth.uid()` **and** `tastecard_v3_session_alive()`(JWT `session_id` 가 `auth.sessions` 에 살아 있을 때만) |
| 클라이언트: `postgres_changes` 구독 | 클라이언트: channel topic `user:<본인 uid>` · `config: { private: true }` · `broadcast` event `signal` — payload 는 쓰지 않고 `invalidate()` → 재조회 |
| `cards`(v2.4) | **변경 없음**(v2.4 모임방 Realtime 유지) |

- 신호 내용: `{"id": "<임의 UUID>", "kind": "follow_request_changed"}` — 관계·사용자 id·카드 데이터 0. 알림 대상: INSERT → 수신자(target), UPDATE/DELETE → 수신자 + 요청자(requester).
- 구현: `v3/schema_v3.sql` §11d·§11d-1 · `migrations/v3.0/stage541_private_broadcast_signal.sql`(+ rollback 초안) · `verify.sql` §16·§16-b · `v3/server-adapter.js` `createRealtime`(private broadcast 구독) · 기존 `create({ realtimeClient })` 그대로(내부에서 topic 을 session userId 로 결정).

### 2-2. 실서버 검증 (`tastecard-seoul-v3`, Playwright + supabase-js 2.48.1)

| 확인 | 결과 |
|---|---|
| `supabase_realtime` publication | `cards` 만 (v3 테이블 0개) |
| 본인 topic private 구독(H·A·D·F·B) | 전부 `SUBSCRIBED` |
| D(타인 인증) → `user:<H>` private | **`CHANNEL_ERROR` Unauthorized** |
| 익명 세션 → `user:<H>` private | **`CHANNEL_ERROR` Unauthorized** |
| 토큰 없는 anon key → `user:<H>` private | **`CHANNEL_ERROR` Unauthorized** |
| D → `user:<H>` **public(비 private)** 채널 | `SUBSCRIBED` 지만 **H 대상 private 메시지 수신 0** |
| D→A 요청 INSERT | **A 만** 수신 (F·B·H·D 0) |
| A 거절 UPDATE | **A·D 만** 수신 |
| SQL UPDATE(H 대상) | **H 만** 수신 (+ 그 요청의 요청자 A) |
| `follow_requests` postgres_changes(H·D) | 이벤트 **0** (발행 제외 확인) |
| `cards` postgres_changes (단독 채널, H) | D 의 카드 저장 → **수신** (v2.4 호환 유지) |
| 로그아웃(세션 삭제) 후 **새 채널** join(기존 토큰) | **Unauthorized**(session_alive 정책) |
| 로그아웃 전 이미 열린 채널 | 유지됨(서버가 강제 종료하지 않음) — 신호 payload 무내용 + 클라이언트가 로그아웃·화면 이탈 시 `removeChannel` |
| 앱(서버 모드) 배지 자동 갱신 | A→D 요청 INSERT → D 화면 `네트워크 (1)` **521ms** |
| `realtime.messages` 행 | 전부 topic `user:<uid>` · event `signal` · private true · payload 키 `id`,`kind` 뿐 |

- **기존 연결 철회 방안**: (1) 클라이언트 — `adapter.subscribe()` 해지 시 `removeChannel`, 로그아웃(`storage.js auth.signOut`) 시 supabase-js 가 realtime 토큰을 비움(SIGNED_OUT 처리). (2) 서버 — 재접속·신규 join 은 `session_alive` 로 차단(로그아웃된 세션 토큰은 exp 전에도 거부). (3) 이미 열린 WebSocket 은 내용 없는 신호만 받으므로 유출 없음. (4) 장기: 비밀번호 변경·차단 시 강제 종료가 필요하면 유료/운영 도구 검토(현재 Free 범위 밖).
- **비용**: ₩0 — Broadcast 는 Free 플랜 포함(월 200만 메시지·동시연결 200 한도 내, 요청 신호는 하루 수십 건 규모). DB 트리거 1개 + 정책 1개 + 함수 2개.
- **UUID 상관관계 추론**: 이제 DELETE 이벤트 자체가 없고, 수신자는 자기 topic 의 신호(`kind` + 임의 UUID)만 받습니다. 구독 가능한 대상도 본인으로 제한(RLS)되어 제3자는 신호 빈도조차 관찰 불가. → 추론 위험 해소.

## 3. 모임 내 차단 양측 표시 정책 (2026-12-24 PO 확정) — 서버 RPC `tastecard_v3_get_gathering_roster`

| 항목 | 이전(Stage 5.4) | Stage 5.4.1 |
|---|---|---|
| 명단 출처 | 클라이언트 조립(cards_view + 호스트만 gathering_members·blocks) | **서버 RPC `tastecard_v3_get_gathering_roster(p_gathering)`** (navigator: `ServerAdapter.demoRoom.roster`) |
| 차단자 화면 | 호스트만 `이름 미등록 · 내가 차단한 사용자` | **모든 참석자** — 상대 이름 + `내가 차단한 사용자`(access `blocked_by_me`) · userId 없음 |
| 피차단자 화면 | 상대(H)가 명단에 없음 | 상대 이름 + `명함 열람 불가`(access `unavailable` — 명함 미공개 참석자와 **같은 값**) · 방향을 알 수 있는 필드 없음 |
| 명함·연락처·알레르기 | 양측 0행(RLS) | 그대로(RLS 변경 없음) |
| 팔로우·people.get·검색 | not_found(양방향) | 그대로(모임 밖 정책 유지) |
| 취향 통계 | cards_view 기준 → 차단 상대 제외 | 그대로(통계 분모 `공개 카드 N명 기준`) |
| 인원수 | memberCount 전체 | 그대로(5명 참여) |

- 실서버(G1: H·A·B·D·C, H가 B 차단) 실측: H roster → `가상한결 · 내가 차단한 사용자`, B roster → `가상호스트 · 명함 열람 불가`, D roster → 5명 모두 visible, 세 사람 모두 헤더 `5명 참여`, H·B 취향 탭 `공개 카드 4명 기준`. 스크린샷 `downloads/tastecard-stage541-2026-12-24/01~03`.
- 변경 파일: `v3/schema_v3.sql` §11d-3 · §9-b/§10-c 목록 · `migrations/v3.0/stage541_gathering_roster_policy.sql` · `v3/server-adapter.js`(roster RPC 우선, 구 스키마 `missing_rpc` 만 폴백) · 테스트(아래).

## 4. 모임 날짜·설명 DTO — 범위 확정 (구현은 승인 대기)

- 현재: `gatherings` 컬럼 = `id, slug, title, default_region, owner_id, status, max_members, expires_at, created_at, updated_at` — **`date`·`date_tbd`·`description` 없음**. `tastecard_create_gathering(p_title, p_default_region, p_max_members, p_adult_confirmed)`. `tastecard_v3_list_gatherings` 응답에도 없음 → `server-adapter.js enrichesGathering` 이 `date:null`/`description:''` 로 채워 화면은 `날짜: 미정` 고정. UI(`room-view.js roomForm`)는 이미 `create({title, date, description})` 을 보냄(서버 어댑터가 버림).
- 최소 변경 범위(제안):
  1) **컬럼**(v2.4 스키마 추가 · nullable/default): `date date null`, `date_tbd boolean not null default false`, `description text not null default ''` (CHECK char_length ≤ 300, `date is null or date_tbd` 제약).
  2) **RPC**: `tastecard_create_gathering` 에 기본값 있는 파라미터 `p_date date default null, p_date_tbd boolean default false, p_description text default ''` 추가(4인자 호출 그대로 호환). `tastecard_v3_list_gatherings` SELECT 에 `'date', g.date, 'dateTbd', g.date_tbd, 'description', g.description` 추가. (선택) 호스트 수정 RPC `tastecard_v3_update_gathering_details(p_gathering, p_date, p_date_tbd, p_description)`.
  3) **프런트**: `server-adapter.js create` 가 date/date_tbd/description 을 RPC 인자로 전달 · `enrichesGathering` 그대로 매핑.
  4) **테스트**: PGlite(신규 컬럼·CHECK·기본값 · 4인자 호환 · list 응답 키) · 어댑터 · UI(생성 폼 → 모임방 표시) · v2.4 e2e 회귀.
- 공수 추정: SQL+테스트 1일 · 어댑터/UI 0.5일 · 실서버 적용·재검증 0.5일(합 2일 내외, ₩0).
- 호환성: 기존 행은 null/''/false 로 자동 채워짐 · v2.4 앱/구 클라이언트 영향 없음(새 인자 기본값) · `expires_at`(모임 만료)와 `date`(모임 날짜)는 별개.

## 5. 이 커밋에서 바뀐 것 (feat/v3.0)

| 파일 | 변경 |
|---|---|
| `v3/schema_v3.sql` | §11d publication v3 0개 · §11d-1 신호 트리거·정책·`tastecard_v3_session_alive` · §11d-3 roster RPC · §9/§10 권한 목록 |
| `migrations/v3.0/stage541_private_broadcast_signal.sql` (+ `_rollback_draft.sql`) · `stage541_gathering_roster_policy.sql` | 단독 적용 패치 |
| `migrations/v3.0/verify.sql` | §16 기대값(v3_tables=0) · §16-b 신호·정책·roster 확인 |
| `v3/server-adapter.js` | `createRealtime` → Private Broadcast 신호 구독(비동기 setAuth → join · 해지 removeChannel) · `demoRoom.roster` → 서버 RPC |
| `tests/sql/run_v3_sql_tests.py` | §10b roster 정책 16체크 · §11 Private Broadcast 체크 7개 갱신 |
| `tests/v3/realtime_adapter_browser.py` | Private Broadcast 불변식 10체크(재작성) |

## 6. 테스트 결과 (로컬)

| 스위트 | 결과 |
|---|---|
| v2.4 SQL (`run_sql_tests.py`) | 296 / 0 |
| v2.4 e2e (`e2e.py`) | 370 / 0 |
| v3 SQL (`run_v3_sql_tests.py`) | **225 / 0** (+23: roster §10b · Private Broadcast §11) |
| v3 Stage 3 (`run_v3_stage3_tests.py`) | 328 / 0 |
| 4B.3 마이그레이션 PGlite | 116 / 0 |
| 4B.3 UI 회귀 | 223 / 0 |
| adapter | 58 / 0 |
| storage OTP | 23 / 0 |
| host bridge | 25 / 0 |
| realtime adapter | **10 / 0** (재작성) |
| 합계 | **1,674 / 0** |

## 7. 남은 결정 (PO)

1. `delete_my_profile` 의 v2.4 모임 카드 정리(§1-3 추가 위험) 적용 여부·범위.
2. 모임 날짜·설명 DTO 스키마 변경 승인(§4) — Stage 5.5 종료 전.
3. Private Broadcast 전환 후 Stage 5.4 통과 처리 여부(③④ 잔여 위험: 부모 토큰 예외 · 로그아웃 후 exp까지 access JWT 유효).
4. `Menu Guide` 확정 5건은 `working/tastecard-menu-guide-design-2026-12-23.md` 에 확정 표시만(코드 작성 보류 유지).
