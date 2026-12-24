# TasteCard v3.0 — 마이그레이션 (Phase 1 + Stage 3 + Stage 4A.1 + Stage 4A.2)

- 대상: **v3 전용 Supabase 프로젝트**(예: `tastecard-seoul-v3`, `ap-northeast-2`)
- 파일: `v3/schema_v3.sql` (Phase 1 + Stage 3 가 한 파일에 누적, 재실행 멱등)
- 전제: 같은 프로젝트에 **v2.4 베이스라인(`supabase_schema.sql`)이 먼저 적용**되어 있어야 합니다.
  (모임 멤버 검증을 `public.gathering_members`·`public.gatherings` 읽기 전용으로 참조하고,
  v2.4 의 `tastecard_v3_` 접두 함수 권한 자동 차단 트리거를 그대로 씁니다.)
- ⚠️ v2.4 운영 프로젝트(`tastecard-seoul`, `yaanoljlvxsynfgqvvjk`)에는 **절대 실행하지 않습니다.**

## 1. 적용 순서

1. Supabase → Authentication
   - Anonymous sign-ins = **ON**
   - Email = **ON** (6자리 OTP)
   - Manual Linking = **ON** (익명 → 정식 identity 연결)
   - **메일 템플릿**: Authentication → Email Templates → **Email Change** 템플릿에
     `{{ .Token }}` 이 들어가야 6자리 코드가 메일 본문에 표시됩니다. 기본 템플릿에는
     링크(`{{ .ConfirmationURL }}`)만 있어 6자리 코드가 보이지 않습니다.
     - 익명 → 정식 계정 연결(`updateUser({email})`)은 **Email Change** 템플릿의 `{{ .Token }}` 을 씁니다.
     - 일반 이메일 로그인(`signInWithOtp`, `storage.js auth.sendEmailCode`)은
       Magic Link / Confirm signup 템플릿에도 `{{ .Token }}` 을 둡니다.
     - `storage.js` 는 `verifyOtp({ email, token, type })` 로 검증합니다 — 연결은 `type: 'email_change'`,
       일반 로그인은 `type: 'email'` 이며 `email` 은 필수입니다(없으면 GoTrue 가 400 `validation_failed`).
   - (선택) Attack Protection → CAPTCHA + Turnstile 키 (v2.4 4단계와 같은 설정)
2. SQL Editor → `supabase_schema.sql` (v2.4) 실행 — 이미 적용되어 있으면 생략(멱등)
3. SQL Editor → `v3/schema_v3.sql` 실행 (테이블 · RPC · RLS · 권한 · Realtime publication · `tastecard_schema_versions` 3.0 행 포함)
4. Project Settings → API → **Reload schema cache**
5. `migrations/v3.0/verify.sql` 실행 → 아래 값 확인

| 확인 | 기대값 |
|---|---|
| `v3_settings.schema_version` | `3.0-stage3` |
| `v3_settings.recovery_enabled` | `off` (검토 전 기본) |
| `v3_settings.archive_policy_version` | `2026-12-v3.0` |
| `v3_settings.search_name_policy` | `opt_out` (2026-12-18 확정 — 이름 검색 기본 허용) |
| `v3_settings.follow_request_ttl_days` | `30` |
| `v3_settings.reject_retry_days` | `30` (거절 뒤 재요청 대기 — Stage 4A 확정) |
| `v3_settings.follow_request_history_days` | `90` (종결된 요청 이력 보관 일수 — Stage 4A.2 **확정**. `0` = 삭제 안 함) |
| `profile_cards.searchable` 기본값 | `true` · `searchable_explicit` 컬럼 · `search_opt_out_migrated` 마커 (verify §17) |
| 모임 내 차단 RLS (verify §18) | v2.4 RLS 헬퍼 3개(`tastecard_can_read_card/contact/allergy`)가 `tastecard_v3_blocked` 를 강제 · authenticated 실행 가능 · `blocks_blocked_idx` 존재 |
| 요청 이력 90일 (verify §19) | `follow_request_history_days=90` · `prune_private_data` 가 `tastecard_v3_request_history_days` 를 읽어 종결 요청 정리 · 잔여 소개/임시 공개 정리 |
| 테이블 수 · RLS | `16` · `16` |
| 함수 권한 감사 `ok` | `true` |
| anon 실행 가능 v3 함수 | `tastecard_v3_begin_recovery`, `tastecard_v3_redeem_recovery_ticket` 2개 |
| RLS 쓰기 정책 수 | `0` (모든 쓰기는 RPC) |
| `archive_entries_block_guard` 트리거 | 존재 |
| `expire_requests`·`prune_private_data` | authenticated 실행 불가 / service_role 실행 가능 |
| `cleanup_orphan_anon_users` | authenticated 실행 불가 / service_role 실행 가능 · `tastecard_v3_has_network_data` 헬퍼 경유 · Archive 포함 v3 보호 조건 10개 |
| `pg_cron` 3잡 (`cron.job`) | `tc3-expire-requests` · `tc3-prune-private` · `tc3-cleanup-anon` 등록됨 |
| Realtime publication (verify §16) | **Stage 5.4.1** — v3 테이블 **0개**(`cards` v2.4 만) · Private Broadcast 최소 신호(트리거 `realtime.send` + `realtime.messages` RLS) · `profile_sensitive`·`archive_consents` 미포함 |

## 1-1. Realtime publication (`supabase_realtime`) — Stage 5.4.1 Private Broadcast 최소 신호

> **Stage 5.4.1(2026-12-24)**: `follow_requests` 도 publication 에서 제거(v3 테이블 0개)하고, 트리거가
> `realtime.send('{"kind":"follow_request_changed"}', 'signal', 'user:<uid>', true)` 로 신호만 보냅니다.
> 수신은 `realtime.messages` RLS select 정책(`topic = 'user:' || auth.uid()` + `tastecard_v3_session_alive()`)으로 본인 세션만.
> 패치: `stage541_private_broadcast_signal.sql` · 상세 `v3/docs/STAGE541-INTEGRATION.md` §2.
> (아래 Stage 5.4 표는 이력 설명 — 현재 `follow_requests` 행은 "제외" 입니다.)

> **Stage 5.4 보안 검증 결과(2026-12-23, `tastecard-seoul-v3` 실측)**: Supabase Realtime 의 `postgres_changes` 는
> **INSERT/UPDATE 만 RLS 로 행을 거르고, DELETE 이벤트는 RLS 필터 없이 모든 구독자(익명 세션·anon key 포함)에게**
> `old_record` 와 함께 전달됩니다.
> · `follows`·`follow_permissions`·`blocks` 는 PK 가 두 사용자 id 라서 DELETE 가 **"누가 누구와 팔로우/차단"** 을 전 구독자에게 노출함(차단 사실 비노출 원칙 위반).
> · `profile_cards`·`archive_entries` 는 명함·보관 데이터라 역시 제외함.
> · `follow_requests` 는 DELETE `old_record` 가 요청 id(PK) 하나뿐(관계·식별자 없음)이고 INSERT/UPDATE 는 RLS 대로 당사자에게만 감 → **유지**.
> · `cards` 는 **v2.4 기존 발행**(v2.4 모임방 Realtime)이라 v3 스키마가 바꾸지 않음. DELETE `old_record` 는 `id`(PK) 하나뿐이고 INSERT/UPDATE 는 RLS 대로 모임 멤버·비차단 상대에게만 감.

`v3/schema_v3.sql` 11d 장은 `supabase_realtime` publication 에서 v3 테이블 중 **`follow_requests` 1개만** 발행하고
나머지 5개(`follows`·`follow_permissions`·`profile_cards`·`blocks`·`archive_entries`)는 **제거**하며(`replica identity default` 로 복귀),
기존 프로젝트에도 같은 변화를 적용합니다(재실행 멱등). 별도 패치: `stage54_realtime_publication_narrow.sql` (롤백 초안 동봉).

| 테이블 | 발행 | 용도 / 사유 |
|---|---|---|
| `follow_requests` | **유지** | 요청 도착·수락·거절 → 요청 배지 재조회 신호. DELETE `old_record` = id 뿐 |
| `follows` | 제외 | DELETE `old_record` 에 follower_id+followee_id 노출(관계 유출) |
| `follow_permissions` | 제외 | DELETE `old_record` 에 follower_id+followee_id 노출(관계 유출) |
| `blocks` | 제외 | DELETE `old_record` 에 blocker_id+blocked_id 노출(차단 사실 유출) |
| `profile_cards` | 제외 | 명함 프로필 데이터 DELETE 노출 차단 |
| `archive_entries` | 제외 | 보관 명함 데이터 DELETE 노출 차단 |
| `cards` | (v2.4 기존) | v2.4 모임방 Realtime — DELETE `old_record` id 뿐 · INSERT/UPDATE RLS |

- `profile_sensitive`(연락처·알레르기) · `archive_consents` · `v3_settings` 등은 **발행하지 않습니다.**
- Supabase 프로젝트에는 `supabase_realtime` publication 이 기본으로 있으므로 `v3/schema_v3.sql` 을 실행하면
  자동으로 적용됩니다. publication 이 없는 로컬 PostgreSQL/PGlite 에서는 아무 일도 하지 않고 통과합니다.
- 이미 스키마를 적용한 프로젝트는 **`v3/schema_v3.sql` 을 한 번 더 실행**하거나 `stage541_private_broadcast_signal.sql`(+ roster 는 `stage541_gathering_roster_policy.sql`)을 실행합니다(멱등).
- **Stage 5.4.2(2026-12-24)**: 계정 삭제 보완 = `stage542_account_deletion_security.sql`, 모임 날짜·설명 DTO = `stage542_gathering_datetime_dto.sql` (둘 다 멱등 · 적용 순서 계정 삭제 → DTO). 확인: `verify.sql` §20. 상세 `v3/docs/STAGE542-INTEGRATION.md`.
- 확인: `migrations/v3.0/verify.sql` §16 (`v3_tables = 0`, `excluded_risk_tables = 0`, `includes_sensitive = false`, `includes_archive_consents = false`) · §16-b(`signal_trigger = 1` · `messages_policy = 1` · `messages_policy_session_checked = true` · `roster_authenticated_can = true`).
  또는 Supabase Dashboard → Database → Publications → `supabase_realtime` (v3 테이블 없음 · `cards` 만).
- RLS 는 그대로 적용됩니다. 구독은 로그인한 사용자 토큰으로 하고, payload 는 id·동작만 받아 재조회합니다
  (`v3/STAGE3-INTEGRATION.md` §7).

## 1-2. 모임 내 차단 정책 (Stage 4A.2, 2026-12-18 확정)

- **정책**: 차단해도 모임 참여 자격(`gathering_members`)·카드 소유(`cards`)·실제 인원수(`memberCount`)는 유지(자동 강제퇴장 없음).
  다만 모임 안에서도 차단 당사자(양방향)끼리는 상대의 개별 명함과 민감정보(연락처·알레르기)를 볼 수 없습니다(차단 사실은 알리지 않음 — 오류 없이 0행).
- **구현 위치**: `v3/schema_v3.sql` **11d-2 장**이 v2.4 RLS 정책이 부르는 헬퍼 3개를 **같은 시그니처로 교체**합니다(같은 파일을 다시 실행하는 것만으로 적용, 멱등).
  - 대상: `tastecard_can_read_card(uuid,uuid)` · `tastecard_can_read_contact(uuid,uuid)` · `tastecard_can_read_allergy(uuid,uuid)`
  - 영향 경로: `cards` · `card_contact` · `card_allergy` · `cards_view`(security_invoker) · Realtime `cards` publication(RLS 로 행 필터). SECURITY INVOKER 읽기는 모두 이 헬퍼를 거칩니다.
  - 부가: `blocks_blocked_idx`(양방향 차단 판정용) · `tastecard_v3_list_gatherings.lastActivityAt` 에서 차단 상대 카드 갱신 시각 제외 · `tastecard_v3_block_user` 응답에 `gatheringPolicy:'hide_cards'` 추가.
  - **v2.4 단독 프로젝트(`tastecard-seoul`)는 이 교체와 무관합니다** — `supabase_schema.sql` 파일은 수정하지 않았고, v3 프로젝트(같은 DB 에 v2.4 + v3 스키마)에서만 강제됩니다.
  - 권한 주의: v2.4 의 이벤트 트리거(`tastecard_protect_new_functions_trg`)가 `CREATE OR REPLACE` 에도 걸려 authenticated 실행 권한을 회수하므로, 11d-2 장 끝에서 다시 `GRANT EXECUTE ... TO authenticated` 합니다(안 하면 RLS 평가가 permission denied). 적용 후 `verify.sql` §18 로 확인합니다.
- **요청 이력·임시 공개**: `follow_request_history_days=90` 확정. 종결 요청은 `responded_at`(없으면 `created_at`) 기준 90일 경과 시 `prune_private_data` 가 삭제하고 89일은 유지합니다. 소개(`follow_request_intros`)·임시 공개(`disclosure_contact/allergy`)는 보관 기간과 무관하게 종료 즉시 회수되며, 정리 함수가 잔여분(종결 요청의 소개 행·임시 공개 플래그)도 다시 씩어냅니다(`terminalRequestDisclosures` 추가). `reject_retry_days=30` 은 그대로입니다(90일 이력 보관과 독립).
- 자세한 계약·통계 역추론 분석·짚희 Stage 4A.2 체크리스트는 [`v3/STAGE4A2-INTEGRATION.md`](../../v3/STAGE4A2-INTEGRATION.md).

## 2. 되돌리기(롤백)

`v3/schema_v3.sql` 12장의 DROP 순서(자식 → 부모)를 그대로 실행합니다.
Stage 3 추가분은 `archive_entries`·`archive_consents`·`archive_entries_block_guard`·`prune_private_data` 입니다.
v3 테이블만 지우면 되고 **v2.4 데이터에는 영향이 없습니다.**

## 3. 운영 스위치

| 키 | 기본 | 켜는 방법 |
|---|---|---|
| `recovery_enabled` | `off` | 검토·테스트 완료 후 `update public.v3_settings set value='on' where key='recovery_enabled';` |
| `search_name_policy` | `opt_out` | **2026-12-18 확정: 이름 검색 기본 허용(opt-out).** 사용자는 `set_searchable(false)` 로 본인만 끌 수 있습니다. 예전처럼 기본 비허용으로 되돌리려면 `value='opt_in'` 으로 바꿉니다(개별 선택은 `profile_cards.searchable`). |
| `follow_request_ttl_days` | `30` | `0` 이면 자동 만료를 끕니다(권장하지 않음) |
| `reject_retry_days` | `30` | 거절된 요청의 재요청 대기 일수(Stage 4A 확정). `0` 이면 제한 없음 |
| `follow_request_history_days` | `90` | 종결된(accepted/rejected/cancelled/expired) 요청 이력 보관 일수 — **Stage 4A.2 확정: 90일**. `prune_private_data` 가 이 값을 읽어 `responded_at`(없으면 `created_at`) 기준으로 지웁니다. `0` 이면 자동 삭제 안 함(보관). `prune_private_data` 의 `p_audit_days` 와 달리 SQL 재실행으로 함수를 고치지 않고 이 값만 바꾸면 됩니다. |
| `consent_version` | `2026-12-v2.4` | 동의·처리방침 문구를 바꾸면 올립니다 → 기존 사용자는 **재동의** 필요 |
| `archive_policy_version` | `2026-12-v3.0` | Archive 안내 문구를 바꾸면 올립니다 → 기존 동의자는 재동의 필요 |

### 3-1. 이름 검색 opt-out 전환 마이그레이션 (Stage 4A.1, 1회)

`v3/schema_v3.sql` 2-14b 장이 `v3_settings.search_opt_out_migrated` 마커가 없을 때 한 번 돕니다.
- 예전 opt-in 시기에 **명시적으로 선택한 기록**(`network_events` 의 `searchable_on`/`searchable_off`)이 있거나 현재 `searchable=true` 인 프로필은 `searchable_explicit=true` 로 표시하고 **현재 값을 그대로 둘니다**. (명시적으로 `searchable=false` 를 고른 기존 사용자는 비공개 유지)
- 한 번도 선택하지 않아 예전 기본값 `false` 였던 프로필만 새 기본값 `true`(허용)로 옮깁니다.
- 마커가 있으면 재실행해도 다시 돌지 않으므로 운영 중 사용자가 바꾼 선택을 되돌리지 않습니다.
- `archive_consents.allow_archive` 의 기본값은 **여전히 false(비허용)** — 이름 검색과 별개입니다.
- 이미 v3 스키마를 적용한 프로젝트는 `v3/schema_v3.sql` 을 한 번 더 실행하면 이 마이그레이션·Realtime replica identity·새 RPC 가 모두 반영됩니다(멱등). 확인은 `verify.sql` §17.

## 4. `pg_cron` 잡 (v3 프로젝트에만)

> **pg_cron 은 DB 시각(UTC) 기준입니다.** 아래 스케줄 문자열은 **UTC 로 적은 값**입니다.
> KST 기준으로는 매시 07분 · 매일 KST 04:27(UTC 19:27 전날) · 매일 KST 04:17(UTC 19:17 전날)입니다.
> (v3.0 Stage 3.1 점검에서 KST 시각을 그대로 UTC 자리에 적어 KST 13시에 돌던 문제를 고쳤습니다.)

```sql
-- pg_cron 확장(서울 리전에서 사용 가능)
create extension if not exists pg_cron with schema extensions;

-- ① 요청 만료 — 매시 07분 (UTC = KST 매시 07분)
select cron.schedule('tc3-expire-requests', '7 * * * *',
  $$select public.tastecard_v3_expire_requests(500)$$);

-- ② 개인정보 정리 — 매일 KST 04:27 = UTC 19:27 (전날). 감사 로그 180일 보관.
select cron.schedule('tc3-prune-private', '27 19 * * *',
  $$select public.tastecard_v3_prune_private_data(false, 180)$$);

-- ③ 90일 익명 계정 정리 — 매일 KST 04:17 = UTC 19:17 (전날). Archive 포함 v3 보호 조건 포함.
select cron.schedule('tc3-cleanup-anon', '17 19 * * *',
  $$select public.tastecard_v3_cleanup_orphan_anon_users(false)$$);
```

> 등록 확인: `select jobname, schedule, active from cron.job where jobname like 'tc3-%' order by jobname;`
> (`migrations/v3.0/verify.sql` 14번이 같은 확인을 합니다.)
> 스케줄 이름·시각은 배포 시점에 맞춰 조정하고, `cron.job` 표로 확인합니다.

## 5. GA 시점에 v2.4 쪽에서 할 일 (v3 프로젝트에서는 이미 반영)

- **모임 내 차단 헬퍼 교체(Stage 4A.2)** — `tastecard_can_read_card/contact/allergy` 3개는 v3 이 프로젝트에서 동작 중에만
  
  `schema_v3.sql` 11d-2 장으로 덮어씁니다. `supabase_schema.sql` 파일 자체는 손대지 않았습니다.
  v2.4 단독 프로젝트에는 차단(v3 `blocks`) 개념이 없으므로 GA 에서 v2.4 파일로 합칠 때는
  `blocks` 테이블 존재를 전제하는 이 교체를 **v3 스키마 쪽에 두는 것이 안전합니다**(또는 v3 통합 후 `main` 병합 시 함께 판단).

- `tastecard_cleanup_orphan_anon_users()` 본문에 v3 보호 조건 **10개**(`NOT EXISTS`) 추가
  (`archive_entries`·`archive_consents` 포함). v3 프로젝트에서는 같은 조건을 가진
  `tastecard_v3_cleanup_orphan_anon_users()` 가 대신합니다.
  v3 정리 함수는 조건을 직접 나열하지 않고 `tastecard_v3_has_network_data(uuid)` 헬퍼를 호출합니다
  (`verify.sql` §15 는 정리 함수의 헬퍼 호출과 헬퍼의 10개 테이블 참조를 함께 확인합니다).
- `tastecard_schema_versions` 에 `3.0` 기록 — `v3/schema_v3.sql` 11e 장이
  `insert ... on conflict (version) do nothing` 으로 기록합니다(재실행해도 중복 없음).

## 6. 테스트

```bash
python3 -m http.server 8811 &
python3 tests/sql/run_v3_sql_tests.py          # 199 checks (Phase 1 + Stage 3/4A/4A.1 정책 · Realtime publication · 스키마 버전 · §15 보호 조건 · opt-out 마이그레이션)
python3 tests/sql/run_v3_stage3_tests.py       # 327 checks (Archive·Block·메모/그룹·검색·모임·만료 + Stage 4A.1 §16 + Stage 4A.2 §17 모임 내 차단·§18 요청 이력 90일)
python3 tests/v3/adapter_browser.py            #  45 checks (store-v3.js 계약 + Stage 4A.2 어댑터 3건, Chromium)
python3 tests/v3/host_bridge_browser.py        #  25 checks (TasteCardHost · flags.gatheringBlockPolicy='hide_cards', Chromium)
node --test tests/v3/adapter.test.mjs          #  같은 45 케이스를 Node 에서
python3 tests/v3/storage_otp_browser.py        #  20 checks (storage.js 이메일 OTP — email 필수 · email_change/email · 오류 매핑)
LD_PRELOAD=... NSS_WRAPPER_... python3 tests/concurrency/run_v3_concurrency_tests.py   # 55 checks (실제 PostgreSQL 다중 세션 · Stage 4A.2 §4 모임 조회↔차단 15건 포함)
```

v2.4 회귀: `tests/sql/run_sql_tests.py`(296) · `tests/e2e.py`(370) · `tests/concurrency/run_concurrency_tests.py`(27).

> `run_v3_concurrency_tests.py` 는 번들 PostgreSQL(pgserver)을 띄웁니다. 이 작업 환경처럼 `/etc/passwd` 에 현재 uid 항목이 없는 컨테이너에서는 `libnss_wrapper`(`NSS_WRAPPER_PASSWD`/`GROUP` + `LD_PRELOAD`)로 uid 조회를 통과시켜 실행합니다(CI 표준 우분투에서는 그대로 실행).

## 7. Stage 5.3 패치 — `tastecard_v3_list_gatherings` 익명(게스트) 허용

- 파일: `migrations/v3.0/stage53_anonymous_list_gatherings_patch.sql` (멱등 · 함수 1개 교체)
- 배경: 실서버 연동에서 익명 게스트가 v3 모임방(`gatherings.list`)에 들어가지 못함(42501 `identity_required`). v3 원칙 #4(익명 모임 흐름 유지)에 맞춰 `require_permanent()` → `require_uid()`.
- 적용 순서: `supabase_schema.sql` → `v3/schema_v3.sql` → `migrations/v3.0/stage4b3_theme_color_draft.sql` → **이 패치**. (`v3/schema_v3.sql`·Stage 4B.3 초안/롤백 파일의 같은 함수도 함께 갱신되어 있어 새로 부트스트랩하면 이 파일 없이도 반영됨.)
- 적용 완료: `tastecard-seoul-v3` (Stage 5.3 · 2026-12-23). `v3/schema_v3.sql` 단독 적용 프로젝트(PGlite 테스트 포함)에도 포함.

## 8. Stage 5.4.3 최종 보안 보완 패치 (2026-12-24 PO 승인 `[#42888]` · 추가 승인 `[#42918]`)

- 파일: `migrations/v3.0/stage543_final_security.sql` (멱등 · 실서버 `tastecard-seoul-v3` 적용 완료) · 롤백 초안 `stage543_rollback_draft.sql`
- 내용
  1. **세션 생존 검증 전면 적용** — `tastecard_v3_session_alive()`(auth.sessions 행 존재)를 v3·v2.4 RPC 관문 3개(`tastecard_v3_require_uid`·`tastecard_v3_require_permanent`·`tastecard_require_uid`) + `delete_my_profile` · v3 SELECT 정책 12개 · v2.4 정책 2개(`gatherings`·`gathering_members`) · `can_read_card/contact/allergy`·`is_host` 에 적용. 읽기 전용 트랜잭션 호환(STABLE·SELECT 만) · 익명 세션은 auth.sessions 행이 있어 정상.
  2. **개인 메모 보존 원칙 회복** — 계정 삭제 시 `personal_notes` 는 `owner_id = v_uid`(내가 쓴 메모)만 삭제. 타인이 삭제자에게 쓴 비공개 메모(owner=타인, followee=삭제 uid)는 보존. `personal_notes.followee_id` 의 auth.users FK CASCADE 제거(owner_id FK 유지).
  3. **roster RPC 확장** — `tastecard_v3_get_gathering_roster` visible 항목에 `handle` 추가(개인 명함 없으면 null). 프런트엔드(ServerAdapter.roomCards)가 카드별 `get_shared_profile` 을 부르지 않아 익명 참석자의 404/400 콘솔 오류 제거.
  4. **publication 0개** — `supabase_realtime` 에서 v2.4 `cards` 제거(v3 는 Private Broadcast `realtime.send`). 복원은 rollback draft 참조.
- `verify.sql` §21 이 위 4가지를 확인합니다(기대값은 주석).
- 적용 순서: `supabase_schema.sql` → `v3/schema_v3.sql` → `stage4b3_theme_color_draft.sql` → `stage542_account_deletion_security.sql` → `stage542_gathering_datetime_dto.sql` → **`stage543_final_security.sql`**.

## 9. Stage 5.5 Realtime 세션별 private topic 패치 (2026-12-24 PO 확정 `[#43059]` ②)

- 파일: `migrations/v3.0/stage55_session_topic_realtime.sql` (멱등 · 실서버 `tastecard-seoul-v3` 적용 완료) · 롤백 초안 `stage55_session_topic_realtime_rollback_draft.sql`(⚠️ 되돌리면 지연 수신 위험 재발 — 승인 없이 실행 금지)
- 내용
  1. **신호 트리거**(`tastecard_v3_follow_request_signal`) — `'user:<uid>'` 대신 대상 사용자의 **살아 있는 `auth.sessions` 행마다** `'session:<sid>'` 로 `realtime.send`. `not_after` 지난 세션·로그아웃 세션 제외.
  2. **수신 정책** — `realtime.messages` SELECT: `topic = 'session:' || JWT.session_id AND tastecard_v3_session_alive()`. 기존 `tastecard_v3_realtime_user_topic_select` 정책 삭제.
  3. 스키마 변경(테이블·컬럼) 0 · publication 0개 유지 · 신규 비용 ₩0.
- `verify.sql` §22 가 위 2가지를 확인합니다(§16-b·§21 의 realtime 정책 이름도 새 이름으로 갱신).
- 적용 순서: `supabase_schema.sql` → `v3/schema_v3.sql` → `stage4b3_theme_color_draft.sql` → `stage542_account_deletion_security.sql` → `stage542_gathering_datetime_dto.sql` → `stage543_final_security.sql` → **`stage55_session_topic_realtime.sql`**.
