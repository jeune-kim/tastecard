# TasteCard v3.0 — Stage 5.4.3 최종 보안 보완 (세션 생존 검증 전면 적용 · 메모 보존 · roster handle) (2026-12-24)

> 기준선: `feat/v3.0` `dfb5a3a` (Stage 5.4.2) · 테스트 프로젝트 `tastecard-seoul-v3` (`tjwdcjzwpvchwzrpniug`) · Free plan · ₩0
> PO 승인: 2026-12-24 `[#42888]`(5.4.3 착수) · `[#42918]`(추가: 계정 삭제 시 타인 작성 비공개 메모 보존 원칙 회복)
> 운영 `main`(`f7b7902`) · 운영 DB(`tastecard-seoul`) · 검수 사이트(`tastecard-preview`) · `.github/workflows/ci.yml` **무변경**.
> `Menu Guide` 코드 0건 · `jwt_exp=900`·멀티기기 정책 유지 · 추가 비용 ₩0.
> 증거: `work-tmp/tastecard-stage543-backup/evidence.json` · 스크립트 `work-tmp/stage543/` · 스크린샷 `downloads/tastecard-stage543-2026-12-24/01_A_room_with_anon_attendee_390x844.png` · 상세 보고 `working/tastecard-stage543-report-2026-12-24.md`

## 0. 한 줄 요약

| 영역 | 결과 |
|---|---|
| ① 세션 생존 검증 전면 적용 | `tastecard_v3_session_alive()`(auth.sessions 행 존재)를 **v3·v2.4 RPC 관문 전부** + **v3 SELECT 정책 12개** + **v2.4 정책 2개**(gatherings·gathering_members) + **v2.4 RLS 헬퍼 3개**(can_read_card/contact/allergy)·`is_host` 에 적용. 읽기 전용 트랜잭션(STABLE RPC) 호환 · 익명 세션은 auth.sessions 행이 있어 정상 참여 유지. |
| ② 로그아웃 후 기존 JWT 차단 (실서버) | A 기기1 `logout scope=local`(204) 직후 — 보호 RPC **35개 전부 403 `session_expired`**(v3 읽기 15 + v3 쓰기 11 + v2.4 모임 RPC 9) · `is_host`는 200 false · 직접 REST/RLS **19개 테이블·뷰 전부 0행**(v3 11 + v2.4 7 + cards_view) · `session_alive` false · GoTrue 403 `session_not_found` · refresh 400. **다른 기기(세션)는 200 유지**(멀티기기). 익명 세션·로그아웃 모두 정상/차단. |
| ③ RT 탈취·family 폐기 위험 완화책 | 검토 정리(§3). 세션 존재(auth.sessions)만으로는 탈취 RT 로 만든 세션을 구별할 수 없음 → Free 플랜에서 가능: `jwt_exp=900`(적용됨)·GoTrue reuse interval 10/rotation(유지)·**세션 생존 검증(이번 적용)**·민감 작업 재인증(앱 선택) / **불가(Pro 전용 402 `entitlement_required auth.user_sessions`)**: `sessions_timebox`·`sessions_inactivity_timeout`·`sessions_single_per_user`. |
| ④ `sessions_timebox` 30일 | **Free 플랜 적용 불가** — PATCH 402 `User sessions can only be configured on Pro Plans and up.` (`entitlement_required`, feature `auth.user_sessions`). `sessions_inactivity_timeout` 도 같은 402. Auth 설정 **변화 0**(`auth_config_before.json` 대비 diff 0키 · 백업 보관). |
| ⑤ JWT 900초·멀티기기 | 변경 전후 Auth config diff **0키** — `jwt_exp=900`·`sessions_single_per_user=false`. 실서버에서 기기2 세션 200 유지 실측. |
| ⑥ private 채널 수신 차단 | 대안 비교(§6): ① 세션별 topic `session:<sid>`(트리거가 살아있는 세션에만 send) ② 신호 수신 시 `session_alive` 확인 후 해지(클라이언트 1회 호출) ③ 로그아웃 시 removeChannel(기존). **권고: ② + ③(최소 비용·위험, 서버 스키마 변경 0)**, 여유 시 ①. 이번 커밋은 권고안만 제시(코드 변경 없음). |
| ⑦ v2.4 `cards` publication 제거 | v3 테스트 프로젝트 `supabase_realtime` **publication 0개**(cards 제거). v3 는 Private Broadcast 라 영향 0 — publication 0 상태에서 `realtime.send` 신호(`private=true`·`event=signal`) 생성 실측. v2.4 기능(RPC·cards 테이블) 영향 0 · v2.4 모임방 실시간 갱신만 멈춤(같은 DB 를 v2.4 앱으로 쓸 경우) → 복원 기준·SQL 은 `migrations/v3.0/stage543_rollback_draft.sql`. |
| ⑧ 익명 참석자 콘솔 400 제거 | `tastecard_v3_get_gathering_roster` visible 항목에 `handle` 추가(기존 RPC 확장, 명함 없으면 null) → `ServerAdapter.roomCards` 가 카드마다 `get_shared_profile` 을 부르지 않고 roster handle 사용(구 스키마 `missing_rpc` 때만 폴백). 실서버 UI 모임방 로드 **400 응답 0 · 콘솔 오류 0 · get_shared_profile 호출 0**. |
| ⑨ 메모 보존 (PO 추가 승인) | 계정 삭제 시 **내가 쓴 메모(owner_id=나)만 삭제** · **타인이 나에게 쓴 비공개 메모(owner=타인, followee=나) 보존**(`personal_notes.followee_id` auth.users FK CASCADE 제거 · owner FK 유지). 실서버 4케이스 실측 · 5.4.2 보고서 §1-1/§1-2 불일치 규명. |
| ⑩ 삭제 UID 보존·가명처리 검토 | 검토안 제출(§10) — `owner_id`(종료 모임)·`tastecard_consent_events.user_id`·`network_events.actor/target` 보존 필요성과 HMAC/해시 치환 대안 장단점. 스키마 변경 없음. |
| ⑪ 회귀·CI | 로컬 **1,832/0** + PostgreSQL 동시성 **150/0**(신규 9) + CI **success** · verify §21 전부 기대값. |

## 1. 세션 생존 검증 (항목 1·2)

### 1-1. 구현 (`v3/schema_v3.sql` §1-1b/§8/§11d-2/§11f · `migrations/v3.0/stage543_final_security.sql`)

- `tastecard_v3_session_alive()` — `auth.uid()` 본인의 `session_id` claim 이 `auth.sessions` 에 존재하는지(STABLE·security definer·authenticated 전용). `auth.uid()` null 이면 false.
  - 익명 세션도 `auth.sessions` 행이 있어 **true**(정식 참여 흐름 유지).
  - 계정 삭제 RPC 는 `auth.sessions` 를 지운 뒤 `auth.users` 를 지움 → false.
  - 남의 세션 존재는 알려주지 않음(본인 것만).
- **RPC 관문**: `tastecard_v3_require_uid` · `tastecard_v3_require_permanent` · v2.4 `tastecard_require_uid` · `tastecard_v3_delete_my_profile`(계정 존재·익명 거부 뒤 · 멱등 alreadyDeleted 분기보다 뒤).
  - 순서(기존 결과 유지): 계정 없음 → `session_expired`/`auth_required` → 익명 → `identity_required` → 세션 없음 → `session_expired`.
- **RLS SELECT 정책**: v3 12개(`profile_cards`·`profile_sensitive`·`follows`·`follow_permissions`·`follow_requests`·`follow_request_intros`·`personal_notes`·`contact_groups`·`contact_group_members`·`blocks`·`archive_consents`·`archive_entries`)에 `(select public.tastecard_v3_session_alive()) and …`. 문장당 1회 평가.
- **v2.4 테이블**: `gatherings`·`gathering_members` 정책을 `ALTER POLICY` 로 세션 확인 추가. `cards`·`card_contact`·`card_allergy` 는 헬퍼 `tastecard_can_read_card/contact/allergy`, `gathering_bans`·`gathering_invites` 는 `tastecard_is_host`, `cards_view` 는 security_invoker 라 cards 정책을 타므로 함께 차단. 헬퍼 3개와 `is_host` 에 `(select public.tastecard_v3_session_alive())` 추가.
- **읽기 전용 트랜잭션 호환**: 세션 확인은 SELECT 뿐(STABLE) → PostgREST 가 STABLE RPC 를 읽기 전용 트랜잭션에서 실행해도 안전. FOR SHARE 잠금은 기존처럼 `transaction_read_only=on` 이면 생략.
- schema 의 `tastecard_v3_session_alive()` 정의를 §1-1b 로 옮겨 정책 생성 전에 존재하도록 함(§11d-1 의 중복 정의 제거 — 같은 함수).
- v2.4 운영 프로젝트(`tastecard-seoul`, `supabase_schema.sql` 단독)에는 이 패치를 적용하지 않습니다(파일 무변경).

### 1-2. 실서버 실측 (`tastecard-seoul-v3`, 가상 계정)

| 구분 | 결과 |
|---|---|
| 로그아웃 전 | A 기기1·기기2 둘 다 `get_my_profile` 200 · `session_alive` true |
| `POST /auth/v1/logout?scope=local`(기기1) | **204** |
| 기기1 기존 JWT — RPC | 보호 RPC **35개 전부 403 `session_expired`(28000)**: v3 읽기 15(`get_my_profile`·`account_state`·`list_gatherings`·`get_gathering_roster`·`get_shared_profile`·`get_note`·`list_archive`·`list_following`·`list_followers`·`list_private_records`·`list_groups`·`search_profiles`·`get_archive`·`archive_consent_state`·`get_my_gathering_card`) · v3 쓰기 11(`save_profile_card`·`save_note`·`remove_note`·`set_profile_sensitive`·`block_user`·`set_archive_consent`·`send_follow_request`·`set_handle`·`create_group`·`set_searchable`·`update_gathering_details`) · v2.4 9(`create_gathering`·`save_card`·`begin_join_attempt`·`join_gathering`·`get_invite_token`·`rotate_invite_token`·`close_gathering`·`leave_gathering`·`kick_member`) → **35건 403** · `tastecard_is_host` 200 **false** · `tastecard_v3_session_alive` 200 **false** |
| 기기1 기존 JWT — 직접 REST/RLS | 19개 테이블/뷰 **전부 0행**: v3 11(`profile_cards`·`profile_sensitive`·`follows`·`follow_permissions`·`follow_requests`·`personal_notes`·`contact_groups`·`contact_group_members`·`blocks`·`archive_consents`·`archive_entries`) · v2.4 7(`gatherings`·`gathering_members`·`cards`·`card_contact`·`card_allergy`·`gathering_invites`·`gathering_bans`) · `cards_view` (PGlite 51체크에서는 `follow_request_intros` 포함 v3 12개도 확인) |
| 기기1 GoTrue | `/user` **403 `session_not_found`** · refresh **400 `refresh_token_not_found`** |
| **기기2(같은 A, 다른 세션)** | `get_my_profile`·`list_gatherings`·`roster`·`get_note`·`list_archive`·`save_note` **200** · `session_alive` true · REST `profile_cards` 2 · `personal_notes` 2 · `gatherings` 2 · `cards_view` 6 · `follows` 2 · `archive_entries` 1 · `gathering_members` 3 → **멀티기기 유지** |
| 익명 게스트(정식 참여) | `session_alive` true · `list_gatherings` 200 · `get_my_gathering_card` 200 · `roster` 200 · v2.4 `save_card` 200 · `get_my_profile` 200 → 정상 |
| 로그아웃 토큰으로 계정 삭제 시도(임시 T) | **403 `session_expired`** · 계정 유지 |
| 삭제된 계정의 기존 JWT(임시 X) | `get_my_profile`/`list_gatherings`/`create_gathering` 403 `session_expired` · `save_note` 403 `auth_required` · `session_alive` false · 삭제 재시도 200 `alreadyDeleted:true` · REST 0행 |

- 커버리지 메모: 토큰 기반 공개 흐름(`tastecard_preview_gathering`·`tastecard_begin_delete_attempt`·`tastecard_delete_card_with_code`)과 복구 RPC 2개(`begin_recovery`·`redeem_recovery_ticket`, anon 허용)는 세션 전제가 아닌 흐름이라 관문을 그대로 두었습니다(익명·v2.4 호환).

## 2. 개인 메모 보존 원칙 회복 — PO 추가 승인 [#42918] (항목 9)

### 2-1. 5.4.2 보고서 불일치 규명

- 5.4.2 §1-1 "메모 H 0(**제3자 메모 2건 유지**)" 는 **H 와 무관한 제3자 메모**(A→B · D→A)만 가리켰고, 같은 보고서 §1-2 "타인 비공개 개인 메모(양방향 삭제 — 기존 정책)" 처럼 **A→H(타인이 삭제자 H 에게 쓴 메모)도 함께 삭제**되는 구현이었습니다(`delete from personal_notes where owner_id = v_uid or followee_id = v_uid` + `followee_id` FK CASCADE). §1-1 문구가 오해를 불러일으킨 불일치이며, §1-2 가 실제 동작이었습니다.

### 2-2. 구현 (Stage 5.4.3)

- `tastecard_v3_delete_my_profile` — `delete from public.personal_notes where owner_id = v_uid;` 로 변경(**내가 쓴 메모만 파기**).
- `personal_notes.followee_id` 의 `auth.users` FK CASCADE **제거**(`alter table public.personal_notes drop constraint if exists personal_notes_followee_id_fkey;`). `owner_id` FK(CASCADE) 유지. schema 의 테이블 정의도 FK 없이 갱신.
- `follows`·`blocks`·`follow_requests`·`contact_group_members`·`contact_groups` 등 나머지 삭제 정책은 5.4.2 와 동일(변화 없음).

### 2-3. 실서버 4케이스 (H 호스트·A 참석자, 가상 데이터)

| 케이스 | 삭제 전 | 삭제 후 | 판정 |
|---|---|---|---|
| H→A (H 가 A 에게 쓴 메모, owner=H) | 1 | **0** (owner_id=H 0행) | 파기 ✓ |
| A→H (A 가 H 에게 쓴 비공개 메모, owner=A, followee=H) | 1 | **1** (내용 그대로 · followee_id=H 인 행 1) | **보존 ✓** |
| A→B (제3자) | 1 | **1** | 보존 ✓ |
| B→A (제3자) | 1 | **1** | 보존 ✓ |
| D→A (무관 제3자, PGlite 51체크) | 1 | **1** | 보존 ✓ |

- **A 의 접근 경로**(삭제 뒤 실서버): `get_note(H)` 200 → "A가 H에게 남긴 비공개 메모…" 그대로 · `list_archive` 200 · `get_archive(H)` 200 — `cardStatus='purged'` · `card`·`handle`·`displayName` **null** · `note`(A→H) 보존 · `get_shared_profile(H)` 400 `not_found`(식별 정보 0) · A 모임(G2) roster `memberCount 1`.
- **H 불변식**: `auth.users 0` · `auth.sessions 0` · profile/sensitive/follows/blocks/cards/card_contact/card_allergy/membership 0 · G1 closed·초대 0 · G2 active·초대 1·A 카드 1 · Archive A→H purged(카드·핸들·이름 null) · H 보관 동의 0 · 동의 이벤트 9·감사 `account_data_deleted` 1 유지.
- **삭제된 H 기존 JWT**: `get_my_profile` 403 · `save_note` 403 · 삭제 멱등 재시도 `alreadyDeleted:true` · RLS 0행.

### 2-4. 잔존 개인정보·재식별 검토 (PO 보고 항목)

1. **메모 자유 텍스트**: A 가 쓴 메모 본문에 H 의 이름·연락처 등이 남을 수 있음(실측 메모에 "가상호스트 / 연락처 qa543-host@example.invalid" 포함). 이는 **A 의 소유 기록**으로 RLS 상 A 본인만 조회(제3자·H 는 접근 불가)이며 서버가 내용을 검토·삭제하지 않습니다. 삭제자에 의한 삭제 요청 권한·자동 마스킹은 정책 결정 필요(PO).
2. **followee_id 잔존 UID**: H 의 uid 는 무작위 UUID 1개로, 같은 이메일 재가입 시 새 uid 가 발급되어 **기존 행과 연결되지 않음**(재식별 낮음). 다만 uid 자체는 가명 식별자로 남습니다(§10 검토와 같은 주제).
3. **Archive·그룹**: A 의 Archive 스냅샷은 purged(값 null), 그룹 소속(`contact_group_members`)은 기존 정책대로 양방향 삭제 유지(변화 없음 — 메모만 보존 원칙).
4. **접근 권한**: 보존된 A→H 메모는 A 본인만 `get_note`·`list_archive`·`get_archive` 로 열람. `private_records` 범위에는 H 가 Archive 에 있어(B 의 archive 없음 등) 포함되지 않을 수 있음 — 실서버에서 A 는 Archive 경로로 확인.

## 3. RT 탈취·family 폐기 완화책 (항목 3)

전제(5.4.1·5.4.2 실측): GoTrue `v2.200.0` — ① 부모 RT 예외(직전 토큰은 간격 무관 200) ② 재사용 검출 10초 창. 검출 뒤 10초 안 갱신이 한 번이라도 성공하면 family 폐기가 무력화되어 세션이 지속 → 탈취가 900초를 넘을 수 있음.

**한계**: 탈취된 RT 로 공격자가 갱신하면 정상 세션과 같은 `auth.sessions` 행을 쓰므로, **세션 존재 여부(session_alive)만으로는 탈취 세션을 구별할 수 없습니다.**

| 완화책 | Free 가능? | 효과 | 한계·부작용 |
|---|---|---|---|
| `jwt_exp=900` (이미 적용) | ✔ 적용됨 | access JWT 창 15분 | RT 탈취 지속은 못 막음 |
| 세션 생존 검증 (5.4.3 적용) | ✔ 적용됨 | 로그아웃·삭제 즉시 차단 | 탈취 세션이 살아있는 동안은 통과 |
| `rotation=true`·`reuse_interval=10` (유지) | ✔ | 재사용 탐지·family 폐기 | 부모 예외는 끌 수 없음 |
| `sessions_timebox`(30일)·`sessions_inactivity_timeout` | ✘ **402 entitlement_required(auth.user_sessions · Pro 전용)** | 세션 수명 상한 | Free 불가 · 유료 전환 금지 |
| `sessions_single_per_user` | ✘ (Pro 전용으로 판단 · 정책상 멀티기기 위반) | 새 로그인 시 기존 기기 종료 | 멀티기기 정책 위반 |
| 민감 작업 재인증(OTP 재확인 등 앱 레벨) | ✔ 가능(추가 개발) | 탈취 세션으로 삭제·동의철회 같은 위험 작업을 막음 | UX 추가 단계 · RT 탈취 자체는 지속 |
| 이상 세션 모니터링(IP·UA 기록) | ✔ 가능(앱 레벨) | 탐지 | 오탐 · 저장 개인정보 증가(신규 수집) |

**결론**: Free 플랜에서 남는 실질 완화는 ① `jwt_exp=900` ② 세션 생존 검증(이번 적용) ③ family 회전 유지, 그리고 선택적으로 민감 작업 재인증(앱 결정). 세션 수명 상한(timebox)은 Pro 전용이라 적용 불가 → **잔여 위험: RT 탈취 시 탈취자가 갱신을 유지하는 동안 세션이 지속될 수 있음**(GOTrue 부모 토큰 예외 — 설정으로 제거 불가). PO 보고 항목.

## 4. `sessions_timebox` 30일 (항목 4) · JWT 900초/멀티기기 (항목 5)

- PATCH `/config/auth {sessions_timebox: 2592000}` → **402** `User sessions can only be configured on Pro Plans and up.` (`entitlement_required`, `feature: auth.user_sessions`). `sessions_inactivity_timeout`(604800) 도 동일 402. → **미적용**(유료 전환 금지).
- 백업: `work-tmp/stage543/auth_config_before.json`(전체 244키) · 변경 후 `auth_config_after.json` — **diff 0키**. `jwt_exp=900` · `sessions_single_per_user=false` · `sessions_timebox=0` · `security_refresh_token_reuse_interval=10` · `refresh_token_rotation_enabled=true`.

## 5. v2.4 `cards` publication 제거 (항목 7)

- `v3/schema_v3.sql` §11d 의 제거 목록에 `cards` 추가(재실행 멱등) · 실서버 `supabase_realtime` publication **0개**.
- 영향: v3 앱은 postgres_changes 미사용(Private Broadcast) → 영향 0. publication 0 상태에서 A→T 팔로우 요청 → `realtime.messages` 에 `topic='user:<T>'` · `extension='broadcast'` · `private=true` · `event='signal'` 행 생성 확인. v2.4 모임 RPC·테이블 동작 296/370 회귀 이상 없음. 같은 DB 를 v2.4 앱으로 쓸 때 모임방 카드 실시간 갱신만 멈춤.
- 복원 기준: v2.4 앱을 같은 DB 에 붙일 때 `stage543_rollback_draft.sql`(cards 재등록 + replica identity default, 멱등) — 복원 시 postgres_changes DELETE `{id}` 노출이 다시 생김(개인정보 0).

## 6. 이미 열린 private 채널 차단 비교 (항목 6)

| 대안 | 방식 | 비용 | 위험·한계 |
|---|---|---|---|
| ① 세션별 topic `session:<sid>` | 트리거가 대상 사용자의 **살아 있는 `auth.sessions` 행**마다 `realtime.send(..., 'session:<sid>', true)` 로 보내고, `realtime.messages` RLS 를 `topic = 'session:' || jwt.session_id AND session_alive()` 로. 클라이언트는 access JWT 에서 `session_id` 를 읽어 topic 결정 | 신호당 세션 조회 1회 + 세션 수만큼 send(보통 1~2) · 클라이언트 JWT payload 파싱 | logout 즉시 그 세션 topic 으로 더 이상 send 하지 않음 → **이미 열린 채널로도 미수신**. 변경 범위: trigger 2개(팔로우 요청·향후 확장)·RLS 정책 1개·어댑터 topic·테스트 |
| ② 신호 수신 시 `session_alive` 확인 후 해지 | 현행 `user:<uid>` topic 유지. 클라이언트가 broadcast 를 받으면 `tastecard_v3_session_alive()` 를 1회 호출 → false 면 `removeChannel` 하고 onChange 를 부르지 않음 | 신호당 RPC 1회(로그아웃 직후 신호 1건까지만) · 클라이언트 소량 변경 | 로그아웃 후 **최초 신호 1건은 받음**(내용 없는 `{id,kind}`). 삭제 계정은 신호 자체가 더 이상 생성되지 않음(5.4.1 실측) |
| ③ 로그아웃 시 클라이언트 removeChannel (현행) | storage.js signOut → removeChannel | 0 | 이미 열린 탭/강제 종료 시 누락 |
| 서버 강제 종료 | Free 범위 밖 | - | 불가 |

**권고**: **② + ③**(최소 비용·위험 · 스키마 변경 0 · 신호 내용 0 이라 최초 1건 수신의 잔여 위험은 '회원 신호 빈도' 수준). 여유가 생기면 **①**(세션별 topic)로 보강. 이번 커밋에서는 코드 변경 없이 권고안으로 남깁니다.

## 7. 익명 참석자 @handle 조회 제거 (항목 8)

- 서버: `tastecard_v3_get_gathering_roster` — `access='visible'` 항목에만 `handle`(profile_cards 없으면 null) 추가. **신규 RPC 없음**.
- 클라이언트: `ServerAdapter.roomCards` 가 카드마다 `get_shared_profile` 을 부르지 않고 `rosterFromServer` 결과의 handle 로 채움. roster RPC 가 없는 구 스키마(`missing_rpc`)에서만 예전 카드별 조회로 폴백. `demoRoom.roster` 가 visible 항목의 handle 을 그대로 전달. 목업(`memory-adapter`) roster 도 같은 모양(userId·handle)으로 맞춤.
- 실서버 UI(390×844 · A 로그인 · G1 에 익명 게스트 참석): 모임방 로드 **4xx/5xx 응답 0 · 콘솔 오류 0 · `get_shared_profile` 호출 0** · `@qa543alpha`·`@qa543bravo`·`@qa543host` 표시 · 익명 게스트 카드 handle 없이 정상 표시 · roster 호출 2회(roomCards 1 + room-view 1). 스크린샷 `01_A_room_with_anon_attendee_390x844.png`.

## 8. 변경 파일

| 파일 | 변경 |
|---|---|
| `v3/schema_v3.sql` | session_alive §1-1b 이동·null 가드 · require 3개·delete_my_profile 세션 확인 · v3 정책 12 + v2.4 정책 2 · can_read_*·is_host · personal_notes FK 제거·owner-only 삭제 · roster handle · publication `cards` 제거 |
| `migrations/v3.0/stage543_final_security.sql` **신규** | 위와 동일 내용의 단독 패치(재실행 멱등 · 실서버 적용) |
| `migrations/v3.0/stage543_rollback_draft.sql` **신규** | publication 카드 복원 + 되돌림 금지 항목 설명 |
| `migrations/v3.0/stage4b3_theme_color_rollback_draft.sql` | delete_my_profile '원래 정의'를 5.4.3 기준선으로 동기화 |
| `migrations/v3.0/verify.sql` | §21 Stage 5.4.3 확인 쿼리 4개 추가 |
| `v3/server-adapter.js` | roomCards — roster handle 사용(카드별 get_shared_profile 제거 · missing_rpc 폴백) · rosterFromServer handle 전달 |
| `v3/mock/memory-adapter.js` | roster visible 항목 userId·handle |
| `tests/sql/harness.html` | auth.jwt() 최소 거울(session_id=uid 결정적) · auth.users INSERT 트리거로 세션 행 생성 |
| `tests/sql/run_v3_sql_tests.py` · `run_v3_stage3_tests.py` · `run_v3_stage542_tests.py` | 543 마이그레이션 적용 추가 · C4/C16 기대값 갱신 |
| `tests/sql/run_v3_stage543_tests.py` **신규** | 51 체크 |
| `tests/concurrency/run_v3_concurrency_tests.py` · `run_v3_stage4b3_concurrency_tests.py` · `run_v3_stage542_concurrency_tests.py` | auth.jwt·sessions·트리거 미러 + 543 적용 |
| `tests/concurrency/run_v3_stage543_concurrency_tests.py` **신규** | 9 체크(교착 0 · 메모 보존 · 로그아웃 경합) |
| `tests/v3/realtime_adapter_browser.py` | roomCards roster handle · get_shared_profile 0 체크 추가(11번째) |
| `v3/README.md` · `migrations/v3.0/README.md` · 이 문서 | 문서 |

## 9. 테스트 결과

| 스위트 | 결과 |
|---|---|
| v2.4 SQL · e2e | 296/0 · 370/0 |
| v3 SQL · Stage 3 SQL · 4B.3 마이그레이션 | **227/0** · **329/0** · 116/0 |
| Stage 5.4.2 SQL | **92/0** |
| **Stage 5.4.3 SQL (신규)** | **51/0** |
| 4B.3 UI 회귀 | 234/0 |
| adapter · storage OTP · host bridge · realtime adapter | 58 · 23 · 25 · **11** (모두 0) |
| **소계** | **1,832/0** |
| PostgreSQL 동시성 v2.4 27 · v3 55 · 4B.3 40 · 5.4.2 19 · **5.4.3 9(신규)** | **150/0** |
| GitHub Actions CI | **success** — run `51488907056` (`feat/v3.0` `6a77201`) |
| 실서버 verify §0~§21 | 전부 기대값 (§21: session_live 전부 true · v3_policies_with_session 12 · v24_member_policies_with_session 2 · notes_owner_only_delete true · notes_followee_fk_count 0 · roster_has_handle true · realtime_publication_tables 0) |

## 10. 삭제 계정 UID 보존·가명처리 검토안 (항목 10, 스키마 변경 없음)

실측 잔존(H 삭제 직후): `gatherings.owner_id` 1 · `tastecard_consent_events.user_id` 9 · `network_events` actor/target 7 · `personal_notes.followee_id` 1(신규 보존 정책) · `archive_entries.subject_id` 1(purged) · `tastecard_events.user_id` 6 · `tastecard_join_attempts.user_id` 1.

| 위치 | 보존 필요성 | 가명처리 대안 | 장점 | 부작용·위험 |
|---|---|---|---|---|
| `gatherings.owner_id` (종료 모임) | 감사·분쟁 대응(누가 종료했나) · `tastecard_is_host` 가 auth.users 존재 확인이라 이미 권한 0 | 종료 시 `owner_id = NULL` 또는 `HMAC(uid)` 치환 + `owner_deleted boolean` | 식별자 제거 · 종료 모임의 소유권 추적은 감사 로그로 대체 | NOT NULL 제약·FK·기존 인덱스 변경 · `is_host`·v2.4 RPC 가 owner_id 비교를 하므로 NULL 처리 분기 필요 · 재식별 키 관리 |
| `tastecard_consent_events.user_id` | 동의 이력 보존(법적 입증) · 개인정보 최소(이벤트·버전만) | HMAC(uid, 서버키) 치환 또는 `user_deleted=true` 마스크 | 삭제 후에도 이력·통계 유지 · 원 uid 복원 불가 | 서버 비밀키 보관·로테이션 필요 · 동일인 재가입 시 연결 불가(추적 목적에도 불가) |
| `network_events.actor/target` (감사·rate) | 보안 감사·이상행위 추적 · rate 용은 90일 후 정리 | 일정 기간 뒤 HMAC/익명화 배치 · 또는 target 행만 삭제 | 최소 보존·감사 유지 | 배치 작업·신규 컬럼 필요 |
| `personal_notes.followee_id` (보존 메모) | 타인 재산(소유 기록) 보존(PO 승인) — uid 외 개인정보 없음 | 변경 불필요 · 메모 본문 자유 텍스트가 실질 개인정보(§2-4) | - | 메모 내용의 삭제 요청 처리 정책 필요(PO) |
| `tastecard_events`·`join_attempts` | 이상행위·rate 흔적 | 정리 함수 기간 경과 시 삭제(현행 유지) | - | - |

**권고**: 즉시 스키마 파괴 없이 ① 유지(현행) ② `tastecard_consent_events`·`network_events` 는 기간 경과 후 HMAC 치환 ③ `gatherings.owner_id` 는 `owner_deleted` 플래그 + 익명화(향후). **가명처리 키 관리(비밀키 보관·로테이션)와 법적 보존 의무 확인이 선행 조건**이라 이번에는 검토안만 제출합니다(PO 결정).

## 11. 잔여 위험 · PO 결정

1. RT 탈취 지속(GoTrue 부모 토큰 예외 · Free 는 timebox 불가) — 잔여 위험 유지. 앱 레벨 민감 작업 재인증 여부 결정.
2. private 채널 최초 신호 1건 수신 — 권고 ②(signal 시 session_alive 확인 후 해지) 적용 여부.
3. 보존 메모 자유 텍스트의 삭제자 개인정보 — 삭제 요청·마스킹 정책 결정.
4. 삭제 UID 가명처리(HMAC) 도입 여부(§10).
5. v2.4 `cards` publication 을 v2.4 앱을 같은 DB 에 붙일 때 복원할지(복원 시 DELETE `{id}` 노출 재발).
6. 5.4.1 의 기존 잔여 항목(오픈: OTP 템플릿·SMTP·Turnstile·소개 보존기간 등) 유지.
