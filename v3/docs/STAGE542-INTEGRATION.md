# TasteCard v3.0 — Stage 5.4.2 계정 삭제 보안 보완(P0) · 모임 날짜·설명 DTO · 5.4.1 추가 검토 실측 (2026-12-24)

> 기준선: `feat/v3.0` `d96fb07` (Stage 5.4.1) · 테스트 프로젝트 `tastecard-seoul-v3` (`tjwdcjzwpvchwzrpniug`) · Free plan · ₩0
> 운영 `main`(`f7b7902`) · 운영 DB(`tastecard-seoul`) · 검수 사이트(`tastecard-preview`) · `.github/workflows/ci.yml` **무변경**.
> **Stage 5.4·5.4.1 최종 통과 처리는 보류 상태 유지.** `Menu Guide` 코드 0건.
> 증거: `work-tmp/tastecard-stage542-backup/evidence.json` · 스크립트 `work-tmp/stage542/` · 스크린샷 `downloads/tastecard-stage542-2026-12-24/`.

## 0. 한 줄 요약

| 영역 | 결과 |
|---|---|
| P0 계정 삭제 보완 | `tastecard_v3_delete_my_profile` 한 트랜잭션에서 **호스트 모임 종료·초대 토큰 무효화·참석자 민감정보 삭제(호스트 승계 없음)** + **참석 모임 전부 탈퇴(모임 카드·연락처·알레르기·멤버십)** + **Auth 세션·Refresh Token 폐기** + **Auth 계정 행 삭제** + **멱등 재시도(alreadyDeleted)**. 계정 행 FOR UPDATE ↔ 쓰기 RPC FOR SHARE 직렬화, 읽기(STABLE) RPC 는 읽기 전용 트랜잭션 호환. 실서버 기존 JWT 20개 호출 전부 차단·REST 8개 테이블 0행·GoTrue 403 `user_not_found`·refresh 400. 로컬 PostgreSQL 동시성 19/19(교착 0·권한 우회 0). |
| 5.4.1 추가 검토(인증) | 로그아웃 후 기존 JWT 는 exp(900초)+~30초까지 PostgREST 200(문서화). RT **부모 토큰 예외는 간격 무관 지속**(RT0 재사용 3회 모두 200·활성 토큰 반환), **검출 후 10초 안에 한 번 갱신하면 family 폐기가 무력화되어 세션이 계속 유지**(실측) · 10초 침묵 시에만 400 로 종결. 민감 쓰기 4개 vs 전체 경로 **비교표 제출**(세션 확인 비용 실측 0.033µs/회). 멀티기기 정책 유지 확인. |
| 5.4.1 추가 검토(Realtime) | **로그아웃·계정 삭제 뒤 이미 열린 private 채널은 계속 신호를 받는다**(내용 없는 `{id, kind}` 뿐 · 실측) · 새 채널 join 은 기존 토큰으로도 Unauthorized. v2.4 `cards` publication: INSERT/UPDATE 는 RLS 통과 멤버에게만 전체 카드 행, **DELETE 는 비멤버·비구독자에게도 `{id}` 만 전달**(개인정보 0, 잔여 식별자 노출 낮음). `tastecard_v3_session_alive()` 는 authenticated 만 실행 가능, 직접 호출해도 본인 세션 boolean 만 반환(live=true·로그아웃=false·anon 401). |
| 5.4.1 추가 검토(차단 UI) | 양측 이름·라벨 정책 유지(실서버 A/B/Y 실측: 차단자 `내가 차단한 사용자`·피차단자 `명함 열람 불가`·제3자 전원 visible·인원수 유지). 인원수−공개 카드 수 차이는 '비공개 참석자'와 구별되지 않아 차단 추론에 추가 노출 없음(검토 결론). 모임방 로드 콘솔 400 원인 = **개인 명함이 없는(익명) 참석자 카드의 @handle 조회 `get_shared_profile` not_found** — 무해(어댑터가 catch), 수정은 API 변경 필요해 보류(문서화). |
| 모임 날짜·설명 DTO | `gatherings.date/date_tbd/description` + CHECK 2개 + 정규화 BEFORE 트리거 · `tastecard_create_gathering` 7인자(4인자 호환·구 시그니처 drop) · `tastecard_v3_list_gatherings` 에 `date·dateTbd·description`(myCardColor 유지) · `tastecard_v3_update_gathering_details`(호스트만) · 어댑터·목업·UI(생성/상세 표시/호스트 수정/날짜 미정) · XSS 안전(서버 태그 제거 + textContent). 실서버 UI 생성·수정·미정 전 구간 PASS. |
| 품질 | 로컬 **1,775 / 0** + PostgreSQL 동시성 **141 / 0**(신규 19) · 실서버 verify §20 기대값 충족 · DB 정리(`auth.users` 0 · 임시 데이터 0 · realtime `user:` 행 0) · 임시 토큰 삭제 **401** · **₩0**. |

## 1. P0 — 계정 삭제 보안 보완

### 1-1. 구현 (`v3/schema_v3.sql` §11f · `migrations/v3.0/stage542_account_deletion_security.sql`)

`tastecard_v3_delete_my_profile(p_confirm)` — 한 트랜잭션(원자적). 실패하면 전부 롤백되어 부분 삭제(개인정보 잔존) 상태가 생기지 않습니다.

1. `auth.users` 계정 행 **`FOR UPDATE`** 잠금.
   - 다른 쓰기 RPC 의 `require_uid`/`require_permanent`(v3·v2.4)는 같은 행에 **`FOR SHARE`** → 삭제 전에 시작된 쓰기는 커밋까지 기다렸다가 삭제가 그 결과까지 이어서 정리하고, 삭제 뒤에 들어온 RPC 는 잠금 해제 후 "행 없음"으로 거부됩니다.
   - **읽기(STABLE) RPC 호환**: PostgREST 는 STABLE 함수를 읽기 전용 트랜잭션에서 실행하므로, `transaction_read_only = on` 이면 잠금 없이 존재만 확인합니다(실서버에서 FOR SHARE 가 `25006` 오류 → 405 로 드러난 문제를 수정, 회귀 체크 B16 추가).
2. **호스트인 모임**(`gatherings.owner_id = v_uid`, id 순 잠금): `status='closed'` · `gathering_invites` 삭제(**초대 링크·토큰 무효화**) · `card_contact`·`card_allergy` 전 참석자 행 삭제 · `gathering_members` 민감 동의 해제(기존 종료 정책과 동일) · `tastecard_consent_events` 에 `close/sensitive_purge` 기록 · 호스트의 모임 카드·멤버십 삭제. **자동 호스트 승계 없음**(다른 멤버를 host 로 올리지 않음, owner_id 유지 · `tastecard_is_host()` 가 계정 행 존재를 확인해 삭제 뒤에는 방장 RLS 권한도 0).
3. **참석자인 모든 모임에서 탈퇴**(gathering id 순, 모임방 → 멤버십 잠금 순서): `cards` 삭제(`card_contact`·`card_allergy`·`card_deletion_codes` CASCADE, 명시 삭제도 수행) · `gathering_members` 삭제. **차단과 달리 멤버십을 유지하지 않습니다.**
4. 잔여 모임 카드·민감정보·`gathering_bans`(본인이 차단된 행·본인이 차단한 행) 정리.
5. v3 데이터: `contact_group_members`(owner/followee 양방향) · `contact_groups` · `personal_notes`(owner/followee 양방향 — 기존 정책) · `blocks` · `follow_requests` · `follows` · `account_recovery_codes` · `recovery_tickets` 삭제. Archive: 내가 보관한 사본 삭제, **상대 Archive 의 내 스냅샷은 `purged`(card·핸들·이름·색 null) 로 보존**.
   - ⚠️ `archive_entries.subject_id` 의 `auth.users` FK(CASCADE)를 제거했습니다(`stage542…sql` 첫 문장). 계정 행 삭제가 상대 Archive 의 purged 흔적까지 지워 버리는 것을 막기 위함입니다(기존 Archive 보존 정책 유지). `owner_id` FK(CASCADE)는 유지.
6. **Auth 세션·Refresh Token 폐기**: `auth.sessions` 삭제(Refresh Token 은 `session_id` FK CASCADE, `auth.refresh_tokens` 도 명시 삭제) → 응답 `sessionsRevoked`.
7. **Auth 계정 행 삭제**: `auth.users` 행 삭제 → 기존 access JWT 는 PostgREST 서명·exp 검증까지만 유효하고, 모든 RPC 관문(`require_uid`·`require_permanent`·`touch_user`·v2.4 `require_uid`)이 "계정 없음"으로 거부. 같은 이메일로 다시 OTP 가입하면 새 uid 의 빈 계정이 됩니다.
8. 감사 이벤트 `account_data_deleted` (`network_events`, 건수만).
9. **멱등**: 이미 삭제가 커밋된 계정의 재시도는 `{ok:true, deleted:true, alreadyDeleted:true}`. 같은 시각 두 요청은 account 행 FOR UPDATE 로 직렬화되어 뒤의 요청이 멱등 성공을 반환.

**Auth Admin/Edge 등 무료 범위 구분**
- RPC(서버 SQL) 범위로 **가능·구현**: 세션/Refresh Token 폐기, `auth.users` 행 삭제, (같은 트랜잭션) 데이터 정리. `postgres` 롤의 `auth.users` 삭제는 제공되는 관리 API(서비스 롤) 없이도 가능함을 실서버에서 확인.
- **불가능/미적용**: 이미 발급된 access JWT 를 exp 전에 *서버가 폐기*하는 것은 stateless JWT 특성상 불가(PostgREST 에는 세션 개념이 없음). 우리 RPC 는 계정 행·데이터 권한으로 차단하지만 **직접 REST SELECT 는 RLS 로만 결정**되며, 삭제 시 멤버십·프로필·카드가 모두 0행이 되어 실측상 0행입니다. Edge Function(Auth Admin `DELETE /admin/users`)은 무료 티어로 가능하나 같은 cascade·같은 한계로 추가 이득 없음 → 도입하지 않음.

### 1-2. 실서버 검증 (`tastecard-seoul-v3`, 가상 데이터)

**호스트 H 삭제** 응답: `{ok:true, deleted:true, gatheringsClosed:2, gatheringsLeft:4, cardsDeleted:4, sessionsRevoked:2, authAccountDeleted:true}` (H 는 G1·G2 호스트 겸 G3·G4 참석자).

| 확인 | 결과 |
|---|---|
| auth.users / auth.sessions / auth.refresh_tokens (H) | **0 / 0 / 0** (A 의 세션 1 유지) |
| H 호스트 G1·G2 | `closed` · `gathering_invites` 0 · card_contact 0 · card_allergy 0 · 민감 동의 잔존 0 · host role 0(승계 없음) · 다른 참석자 멤버십·기본 명함 유지(G1 3명/카드 3장) |
| H 참석 G3·G4 | H 멤버십 0 · H 카드 0 · G3(`active`)·G4(`active`) 유지 · 초대 토큰 유지 · 남은 참석자 카드·연락처 유지 |
| H 카드·민감정보 | cards/card_contact/card_allergy owner=H **0** |
| v3 데이터 | 프로필·민감 0 · follows 양방향 0(A→B 유지) · 요청 0 · 메모 H관련 0(제3자 A→B·D→A 2건 유지) · 그룹 H 0 · 그룹 소속 H 0 · 복구코드 0 · Archive 보관 동의 0 |
| Archive | A 가 보관하던 H 스냅샷 **`purged|card null|handle/name null`** 보존 · H 보관 사본 0 · D→A 유지 |
| 보존 정책 | `tastecard_consent_events` H 19건 유지 · 감사 `account_data_deleted` 1 |
| **게스트 F 삭제**(G4 참석) | 응답 `gatheringsClosed 0 · gatheringsLeft 1 · cardsDeleted 1 · sessionsRevoked 2` · G4 active·초대 유지·남은 참석자 카드/연락처 유지 · F 데이터 전부 0 |
| 익명 계정 삭제 시도 | 403 `identity_required` (42501) · 행 유지 |
| 멱등 재시도(기존 JWT) | 200 `{ok:true, deleted:true, alreadyDeleted:true}` |

**기존 JWT 차단 행렬(삭제 직후, H 의 삭제 전 access token)**

| 호출 | 결과 |
|---|---|
| `tastecard_v3_save_profile_card`(명함 재생성)·`handle_available`·`send_follow_request`·`block_user`·`save_note`·`set_profile_sensitive`·`set_archive_consent`·`update_gathering_details` | **403 `auth_required`** (28000) |
| `get_my_profile`·`account_state`·`list_gatherings`·`get_gathering_roster` | **403 `session_expired`** |
| `tastecard_create_gathering`·`save_card`·`join_gathering`·`begin_join_attempt`·`get_invite_token`·`rotate_invite_token`·`close_gathering` | **403 `session_expired`** |
| `tastecard_v3_session_alive`(직접 호출) | 200 `false` |
| REST 직접 SELECT (`cards_view`·`gathering_members`·`gathering_invites`·`profile_cards`·`personal_notes`·`follows`·`archive_entries`·`gatherings`) | 전부 200 · **0행** |
| `tastecard_is_host(G1)` RPC | 200 `false` |
| GoTrue `/user`(기존 access) | **403 `user_not_found`** ("User from sub claim in JWT does not exist") |
| `POST /auth/v1/token?grant_type=refresh_token`(기존 RT) | **400 `refresh_token_not_found`** |
| 다른 사용자 A | `list_gatherings` 200(G1 closed·G4 active·date/dateTbd/description 정상) · G4 초대 토큰 유지 · G1 초대 조회 403 `not_host`(방장 부재) · save_note 200 · G4 roster 200 |

### 1-3. 로컬 PostgreSQL 동시성 (`tests/concurrency/run_v3_stage542_concurrency_tests.py`, 신규 19/19)

실제 PostgreSQL 16 · 다중 세션 · `lock_timeout 8s`.
S1 delete(호스트)↔save_card · S2 delete(게스트)↔save_card · S3 delete↔join_gathering(본인) · S4 delete(호스트)↔join_gathering(타인) · S5 delete↔rotate_invite_token · S6 delete↔create_gathering · S7 delete↔unfollow(Archive 스냅샷) · S8 delete↔save_card 6라운드.
→ **교착 0** · 늦게 들어온 쓰기는 모두 거부(session_expired/not_member/gathering_closed 등) · 먼저 커밋된 쓰기는 삭제가 이어서 정리 · 최종 상태 불변식(삭제 대상 카드·멤버십·초대·세션·auth 행 0) 전부 충족.

## 2. Stage 5.4.1 원문 추가 검토사항 — 분석 + 실측

### 2-1. 인증

**(a) 로그아웃 후 기존 JWT 접근 창 — 900초 + ~30초 스큐 (문서화, 재실측)**
- `jwt_exp - iat = 900`, JWT 에 `session_id` claim 존재. 로그아웃(local 204) 직후: GoTrue `/user` **403 `session_not_found`**, refresh **400 `refresh_token_not_found`**, 그러나 PostgREST `get_my_profile`(기존 access) **200** (당시 만료까지 898.3초). 만료+5초까지 200, +35초 401 `PGRST303`(5.4.1 실측).
- `tastecard_v3_session_alive()` RPC(기존 토큰) → **false**. 즉 로그아웃 사실을 즉시 알 수 있는 값은 있으나 현재 v3/v2.4 RPC 관문은 이 값을 강제하지 않는다(아래 비교표).

**(b) Refresh Token family 폐기 직후 10초 창의 보안 영향**
- 실측 사슬: RT0→RT1 회전 200 · **RT0(부모) 즉시/재차/11초 뒤 모두 200 · 활성 토큰(RT1) 그대로 반환**(rotated=false 아님, same_as_active=true).
- RT1→RT2 후 12초 뒤 RT0(조부모) 재사용 → **400 `refresh_token_already_used`** (family 폐기).
- 이어진 실측 두 갈래:
  - 검출 직후 **10초 안에 현재 RT2 로 갱신하면 200**(새 RT3 발급) → 이후 RT2 는 RT3 의 부모가 되어 **부모 토큰 예외로 계속 200**, RT3 도 200 → **세션 유지가 영구화**(10초 창 안에 단 한 번의 갱신이 있으면 폐기가 무력화).
  - 검출 후 **10초 동안 아무도 갱신하지 않으면** 현재 RT2 → **400 `refresh_token_already_used`** (세션 refresh 종결). 이때도 기존 access JWT 는 exp 까지 GoTrue `/user` 200.
- **영향**: RT 탈취가 '폐기가 걸린 뒤 10초 안에 한 번이라도 성공'하거나, 공격자가 최신 RT 를 먼저 회전시키면(피해자가 다음 갱신에서 검출) **세션 탈취가 900초를 넘어 지속**될 수 있다. 단, access JWT 수명은 여전히 900초이고, 서버 데이터 접근은 RLS/RPC 로 강제된다. `sessions_single_per_user=true` 는 새 로그인 시 기존 기기를 끊는 UX 부작용(멀티기기 정책 위반)으로 채택하지 않음. `security_refresh_token_reuse_interval` 을 낮추면 동시 갱신 오탐이 늘고 부모 예외는 설정으로 끌 수 없음 → **유지**. `sessions_timebox`(최대 세션 수명, 현재 0=무제한)로 탈취 지속 상한을 두는 선택지는 비용 0 으로 가능하나 로그인 빈도가 늘어나는 UX 결정 → **PO 결정 사항**으로 남김(권장: 7~30일).

**(c) 민감 쓰기 4개에만 세션 생존 검증 vs 전체 보호 데이터 접근 경로 — 비교**

| 방식 | 내용 | 보안 효과 | 성능·비용 | 구현 범위 | 판단 |
|---|---|---|---|---|---|
| A. 현행(없음) | 관문은 계정 행 존재·데이터 권한(RLS/RPC)만 | 로그아웃 후 exp(~930초) 동안 '본인 데이터의 본인 조작' 가능(타인 데이터는 차단·동의철회·삭제로 즉시 차단) | 0 | 0 | 유지 기본 |
| B. 민감 쓰기 4개만 | `delete_my_profile`·`block_user`·`set_profile_sensitive`·`set_archive_consent`(현재 `delete_my_profile` 는 계정 삭제 시 세션 폐기, 추가로 `set_handle`/`save_profile_card` 후보)에 `tastecard_v3_session_alive()` 선행 | 로그아웃 즉시 위험 작업 차단 | RPC 당 PK 1행 조회 **0.033µs**(실서버 EXPLAIN 5,000회 0.167ms) + 함수 호출 오버헤드 | RPC 4~6개 본문 1줄 + 테스트 | 부분 방어 · 비용 무시 가능 |
| C. 전체 보호 경로 | `tastecard_v3_require_permanent`/`require_uid` 안에 세션 생존 확인 일괄 삽입(모든 v3 읽기·쓰기) + v2.4 `require_uid` | 로그아웃 토큰의 모든 v3 RPC 즉시 차단(RLS 직접 SELECT 는 별도 정책 필요) | 같은 µs 수준(인덱스 PK) · 단 PGlite 테스트 하네스에 `session_id` claim·`auth.sessions` 시드가 필요하고, 익명·복구 등 비세션 경로 예외 정리 필요 | 관문 2개 + v2.4 1개 + 테스트 하네스 | 전면 적용은 아직 비권장 — 이득이 '본인 조작 차단'뿐이고, PostgREST stateless 한계 때문에 직접 REST 는 여전히 exp 까지 가능 |

- 결론(제출): **B(선택) → 여유 시 C**, 현행은 `jwt_exp=900`·삭제/차단/동의철회 즉시 차단으로 위험을 낮춘 상태. 비용은 어느 쪽도 사실상 0(µs). 구현 범위·부작용(하네스·익명 경로)이 결정 요인. 이번 커밋에서는 **정책 변경을 적용하지 않았습니다**(PO 결정 대기).

**(d) 멀티기기 로그인 정책 유지** — `sessions_single_per_user=false`, 같은 이메일 2회 로그인 → `auth.sessions` 2행 · 두 기기 토큰 모두 `get_my_profile` 200 · 같은 uid. 변경 없음.

### 2-2. Realtime

| 확인 | 실측 |
|---|---|
| 로그아웃 후 **이미 열린** 본인 private 채널 | `SUBSCRIBED` 유지 · 로그아웃 뒤 도착한 신호 **수신됨** (payload `{id(임의 UUID), kind:'follow_request_changed'}` 뿐) |
| 로그아웃 후 **새** 채널 join(기존 토큰) | `CHANNEL_ERROR Unauthorized` (realtime.messages RLS + session_alive) |
| 계정 삭제 후 **이미 열린** private 채널 | `SUBSCRIBED` 유지 · 삭제 뒤 `realtime.send` 신호 **수신됨** (같은 무내용 payload) |
| 계정 삭제 후 새 채널 join(기존 토큰) / anon key only | `CHANNEL_ERROR Unauthorized` / `Unauthorized` |
| 차단 방안 | ① 서버가 이미 열린 WebSocket 을 강제 종료하는 기능은 Free 범위 밖(확인). ② 신호 자체에 데이터 0(관계·id·카드 없음) → 열린 채널로 남는 것은 '회원 신호 빈도' 수준의 메타데이터. ③ 클라이언트는 로그아웃·화면 이탈 시 `removeChannel`. ④ 계정 삭제 시 그 사람 앞으로 오는 신호는 계정 행 삭제로 더 이상 생성되지 않음(팔로우 요청 FK 불가). **추가 차단(예: 삭제 시 채널 무효화 토픽 브로드캐스트)은 클라이언트가 받아도 강제 해지 기능이 없어 실효 없음** → 현재 구성(무내용 신호 + 재join 차단)을 유지하고 잔여 위험으로 기록. |
| v2.4 `cards` publication 재검증 | 멤버 A: INSERT·UPDATE **전체 카드 행**(name_ko·likes 등 — cards 에는 연락처·알레르기 없음, card_color 포함) · DELETE old=`{id}`. **비멤버 X: INSERT·UPDATE 0건(RLS 필터), DELETE `{id}` 1건 수신**. → 개인정보 노출 0. 잔여: 카드 UUID 1개가 인증된 구독자 전체에 DELETE 이벤트로 전달(추론 활용도 낮음 · v2.4 모임방 실시간 호환 때문에 publication 유지). |
| `tastecard_v3_session_alive()` | `authenticated` 만 EXECUTE(anon·public 불가). 직접 RPC 호출: 본인 live 세션 → 200 `true`, 로그아웃 토큰 → 200 `false`, 토큰 없음 → 401 `permission denied for function`. 남의 세션 정보 없음(auth.uid() 본인 것만). |

### 2-3. 차단 UI · 정보 추론 · 콘솔 400

- **양측 이름·라벨 정책 유지**(실서버 G4: A 가 B 차단): A roster `가상한결 · 내가 차단한 사용자`(access `blocked_by_me`, userId 없음) · B roster `가상윤서 · 명함 열람 불가`(access `unavailable`, userId 없음) · 제3자 Y: A·Y·익명C visible. 3명 시점 모두 memberCount 동일(4명). UI 표시 확인(스크린샷 06·07).
- **인원수 vs 공개 카드 수 차이 추론**: 차단 시 차단자·피차단자 모두 `cards_view` 행 수가 줄지만(= denom 감소), '명함을 공개하지 않은 참석자'도 똑같이 줄어든다(roster access `unavailable` 동일). 실측 A·B·Y 각각 memberCount 4, 공개 카드 3/2/3(카드 미보유 참석자·차단 상대 혼재) → 차이만으로는 '차단'과 '미공개'를 구별할 수 없다. 인원수는 PO 확정 정책대로 실제값 유지. 추가 최소화(분모만 표시 등)는 현행 `공개 카드 N명 기준` 문구로 이미 충분하다고 판단.
- **모임방 로드 콘솔 400 원인(재현 성공)**: 익명 게스트(개인 명함 없음)가 모임 카드를 저장한 방을 열면, `ServerAdapter.roomCards` 가 카드마다 `tastecard_v3_get_shared_profile(owner)` 로 @handle 을 조회 → 프로필 없는 익명 참석자에서 **400 `not_found`** 1건 → 브라우저 콘솔 `Failed to load resource … 400`. 기능 영향 없음(어댑터 catch → handle null). 수정하려면 ① 방 카드의 @handle 표시를 포기하거나 ② 핸들 일괄 조회 RPC 신설이 필요해 "무해한 범위 내 수정"을 넘음 → **현행 유지·문서화**(PO 결정 시 ② 권장: 로드 RPC 1회로 감소).
- 일반(프로필 있는) 참석자 방에서는 400·콘솔 오류 0건(실측).

## 3. 모임 날짜·설명 DTO (구현 완료)

### 3-1. 스키마 (`v3/schema_v3.sql` §11g · `migrations/v3.0/stage542_gathering_datetime_dto.sql`)

- 컬럼: `gatherings.date date null`, `gatherings.date_tbd boolean not null default false`, `gatherings.description text not null default ''`.
- **CHECK**: `gatherings_date_tbd_consistency` = `((date_tbd AND date IS NULL) OR (NOT date_tbd))` — 보고서 §3-2 의 `CHECK (date IS NULL OR date_tbd)` 버그(정상 날짜 입력 거부)를 수정한 형태. `gatherings_description_len` = `char_length(description) <= 300`.
- **정규화 BEFORE 트리거** `tastecard_v3_gatherings_normalize_trg`(date/date_tbd): `date` 가 NULL 이면 `date_tbd := true`, 있으면 `false` — 구 앱·직접 INSERT 호환 + 항상 일관 상태(기존 행은 `date_tbd=true` 로 백필).
- 날짜와 `expires_at` 은 별개: 과거 날짜(2020-01-01) 모임도 `active`·expires_at 미래·카드 저장 200 (날짜 경과만으로 종료하지 않음, 실측).

### 3-2. RPC

| RPC | 변경 |
|---|---|
| `tastecard_create_gathering(p_title, p_default_region='', p_max_members=30, p_adult_confirmed=false, p_date=null, p_date_tbd=false, p_description='')` | 구 4인자 시그니처 **drop 후 재생성**(오버로드 0 · PostgREST 모호성 방지) · 4인자 호출 호환(생략 시 날짜 미정·설명 '') · `p_date_tbd=true` 우선 · 설명 정제(≤300, 초과 `too_long`) · 응답에 date/date_tbd/description 추가 · authenticated GRANT 재부여 |
| `tastecard_v3_list_gatherings` | 키 `date`('YYYY-MM-DD'|null) · `dateTbd` · `description` 추가 (Stage 4B.3 `myCardColor`·`myCardColorVersion` 유지) |
| `tastecard_v3_update_gathering_details(p_gathering, p_date=null, p_date_tbd=null, p_description=null)` **신규** | **호스트만**(`not_host` 42501) · 종료 `gathering_closed`·만료 `gathering_expired` 거부 · 날짜 미정/지정 · 설명만 수정(날짜 인자 생략 시 날짜 유지) · `''` 로 비움 · authenticated 만 |
| `tastecard_v3_clean_description` | 내부 헬퍼(실행 권한 0) — CRLF 정리·제어문자 제거(줄바꿈 유지)·**HTML 태그 `<...>` 제거**·공백 정리·300자 초과 거부 |

- XSS: 서버에서 태그를 제거해 저장하고, UI 는 모든 텍스트를 `textContent` 로만 그립니다(목업 UI 테스트 P2: `<img onerror>` → 요소 생성 0·실행 0·글자 그대로 표시).
- 기능 중복·권한 검증: 함수 시그니처 1개(오버로드 0), `create_gathering`·`update_gathering_details` authenticate 만/anon 불가, `clean_description`·`require_uid` 실행 불가, `tastecard_v3_audit_function_privileges() ok=true` (테스트 A11~A15 · verify §20).

### 3-3. 어댑터·목업·UI

- `v3/server-adapter.js`: `create` 가 `p_date/p_date_tbd/p_description` 전달(날짜 형식 검증), `enrichGathering` 이 `dateTbd`·`description` 매핑, `demoRoom.update(slugOrId, details)` 신규.
- `v3/mock/memory-adapter.js`: 목록 `dateTbd`, `demoRoom.update`(호스트만·종료 거부·형식 검증).
- `v3/ui/room-view.js`: 모임방 머리 `날짜: 미정 | YYYY-MM-DD` (`data-room-date`) · 설명(`data-room-description`) · **호스트에게만** `모임 정보 수정` 버튼 → 인라인 수정 폼(날짜·날짜 미정·설명 ≤300) → 저장 시 토스트 + 재조회. 비호스트는 버튼 없음(서버도 `not_host`).

### 3-4. 실서버 UI 검증 (`tastecard-seoul-v3`, 서버 모드 Playwright 390×844)

- 생성: `Stage542 UI 날짜 모임` + 2027-05-05 + 설명 → 모임방 `날짜: 2027-05-05`·설명·수정 버튼(스크린샷 `02_A_room_created_date_390x844.png`).
- 수정: 2027-05-07·'UI 에서 수정한 설명' → 토스트 `모임 정보를 저장했습니다.`(`03_…edited`), 날짜 미정 저장 → `날짜: 미정`(`04_…tbd`).
- 비호스트 B: 수정 버튼 0(`05_B_guest_room`) · 서버 `update_gathering_details` 403 `not_host`(호스트 A 는 200·복원 확인).
- 생성/수정 중 400 응답 0 · 콘솔 오류 0.

## 4. 변경 파일

| 파일 | 변경 |
|---|---|
| `v3/schema_v3.sql` | require_uid/require_permanent(계정 행 확인·FOR SHARE·읽기 전용 호환) · delete_my_profile 재작성 · archive_entries subject FK 제거 · §11f(계정 삭제) · §11g(날짜·설명 DTO) · §9/§10 권한 목록 |
| `migrations/v3.0/stage542_account_deletion_security.sql` **신규** | 위 계정 삭제분(v3/v2.4 관문 재정의 + delete_my_profile + FK 제거) 단독 적용 패치 |
| `migrations/v3.0/stage542_gathering_datetime_dto.sql` **신규** | 날짜·설명 DTO(컬럼·CHECK·트리거·create_gathering·list_gatherings(카드색 유지)·update_gathering_details) |
| `migrations/v3.0/stage4b3_theme_color_rollback_draft.sql` | 롤백 '원래 정의' 2개를 새 기준선(delete_my_profile·list_gatherings)과 동일하게 동기화 |
| `migrations/v3.0/verify.sql` | §20 Stage 5.4.2 확인 쿼리 2개 추가 |
| `v3/server-adapter.js` · `v3/mock/memory-adapter.js` · `v3/ui/room-view.js` | DTO 배선·수정 UI |
| `tests/sql/run_v3_stage542_tests.py` **신규** | PGlite 90체크(A 스키마·B DTO·C/D/E/P0 삭제·읽기전용 트랜잭션 회귀) |
| `tests/concurrency/run_v3_stage542_concurrency_tests.py` **신규** | PostgreSQL 다중 세션 19체크 |
| `tests/sql/harness.html` | auth.sessions·auth.refresh_tokens 미러 추가 |
| `tests/v3/stage4b3_ui_browser.py` | P 섹션 11체크(생성·표시·수정·미정·비호스트·XSS) |
| `v3/README.md` · `migrations/v3.0/README.md` · `v3/docs/STAGE542-INTEGRATION.md` | 문서 |

## 5. 테스트 결과

| 스위트 | 결과 |
|---|---|
| v2.4 SQL (`run_sql_tests.py`) | 296 / 0 |
| v2.4 e2e (`e2e.py`) | 370 / 0 |
| v3 SQL (`run_v3_sql_tests.py`) | 225 / 0 |
| v3 Stage 3 (`run_v3_stage3_tests.py`) | 328 / 0 |
| 4B.3 마이그레이션 PGlite | 116 / 0 |
| **Stage 5.4.2 SQL (신규)** | **90 / 0** |
| 4B.3 UI 회귀 (+P 11) | **234 / 0** |
| adapter · storage OTP · host bridge · realtime adapter | 58 · 23 · 25 · 10 (모두 0) |
| 소계(단위·브라우저) | **1,775 / 0** |
| PostgreSQL 동시성: v2.4 27 · v3 55 · 4B.3 40 · **5.4.2 19(신규)** | **141 / 0** |
| 실서버 (`tastecard-seoul-v3`) | verify §0~§20 전부 기대값 · 삭제·DTO·UI·차단·Realtime 실측(§1~3) |

## 6. 환경 변경 (테스트 프로젝트만) · 정리

- **마이그레이션 2건 적용 + 재적용(멱등) 확인** 후 `notify pgrst, 'reload schema'`. DB 백업 상태 `work-tmp/stage542/pre_state.json`(함수 149개 지문 · gatherings 컬럼·제약 · auth config).
- auth 설정 변화 **0** (jwt_exp 900 · rotation true · reuse interval 10 · sessions_single_per_user false 유지, `auth_config_before.json` 기록).
- 정리(작업 종료 시): `cleanup_all` 로 public 데이터 truncate·`auth.users` 0 · `realtime.messages` `user:` 행 0 · 임시 토큰 `tastecard-stage542-v3-temp-1224` 대시보드 삭제 → API 401 확인 → `vault delete-secret SUPABASE_V3_ACCESS_TOKEN` → `browser_close`. (상세 "5" 보고 참조)

## 7. 잔여 위험 · 남은 결정 (PO)

1. 로그아웃 후 access JWT exp(900초)+~30초 유효·GoTrue v1 RT 부모 토큰 예외 지속 → **세션 탈취가 900초를 넘어 지속 가능**(§2-1b). 선택지: `sessions_timebox` 설정(비용 0) · 민감 쓰기 세션 생존 검증(B) · 전체 경로(C).
2. 이미 열린 private 채널은 로그아웃·삭제 후에도 무내용 신호 수신(§2-2). Free 범위 내 서버 강제 종료 없음.
3. v2.4 `cards` publication DELETE 이벤트가 인증된 전체 구독자에게 카드 `{id}` 전달(개인정보 0 · v2.4 호환 유지 비용).
4. 모임방 로드 콘솔 400 = 익명 참석자 카드 @handle 조회 not_found(무해, 수정 보류 — 일괄 핸들 RPC 선택).
5. 호스트 계정 삭제로 종료된 모임은 `owner_id` 가 삭제 계정 uid 로 남음(방장 RLS 는 계정 행 확인으로 무력 · 아무도 방장 아님). 완전 익명화(임의 UUID 치환)는 보존/감사 추적과 충돌해 보류.
6. Stage 5.4·5.4.1 통과 처리 · `Menu Guide` 구현 승인 · CAPTCHA/Turnstile·소개 보존기간 등 기존 대기 항목 유지.
