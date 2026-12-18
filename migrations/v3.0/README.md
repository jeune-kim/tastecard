# TasteCard v3.0 — 마이그레이션 (Stage 3)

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
   - (선택) Attack Protection → CAPTCHA + Turnstile 키 (v2.4 4단계와 같은 설정)
2. SQL Editor → `supabase_schema.sql` (v2.4) 실행 — 이미 적용되어 있으면 생략(멱등)
3. SQL Editor → `v3/schema_v3.sql` 실행
4. Project Settings → API → **Reload schema cache**
5. `migrations/v3.0/verify.sql` 실행 → 아래 값 확인

| 확인 | 기대값 |
|---|---|
| `v3_settings.schema_version` | `3.0-stage3` |
| `v3_settings.recovery_enabled` | `off` (검토 전 기본) |
| `v3_settings.archive_policy_version` | `2026-12-v3.0` |
| `v3_settings.search_name_policy` | `opt_in` |
| `v3_settings.follow_request_ttl_days` | `30` |
| `v3_settings.reject_retry_days` | `30` (거절 뒤 재요청 대기 — Stage 4A 확정) |
| 테이블 수 · RLS | `16` · `16` |
| 함수 권한 감사 `ok` | `true` |
| anon 실행 가능 v3 함수 | `tastecard_v3_begin_recovery`, `tastecard_v3_redeem_recovery_ticket` 2개 |
| RLS 쓰기 정책 수 | `0` (모든 쓰기는 RPC) |
| `archive_entries_block_guard` 트리거 | 존재 |
| `expire_requests`·`prune_private_data` | authenticated 실행 불가 / service_role 실행 가능 |
| `cleanup_orphan_anon_users` | authenticated 실행 불가 / service_role 실행 가능 · Archive 포함 v3 보호 조건 10개 |
| `pg_cron` 3잡 (`cron.job`) | `tc3-expire-requests` · `tc3-prune-private` · `tc3-cleanup-anon` 등록됨 |

## 2. 되돌리기(롤백)

`v3/schema_v3.sql` 12장의 DROP 순서(자식 → 부모)를 그대로 실행합니다.
Stage 3 추가분은 `archive_entries`·`archive_consents`·`archive_entries_block_guard`·`prune_private_data` 입니다.
v3 테이블만 지우면 되고 **v2.4 데이터에는 영향이 없습니다.**

## 3. 운영 스위치

| 키 | 기본 | 켜는 방법 |
|---|---|---|
| `recovery_enabled` | `off` | 검토·테스트 완료 후 `update public.v3_settings set value='on' where key='recovery_enabled';` |
| `search_name_policy` | `opt_in` | 사용자별 `profile_cards.searchable` 이 실제 노출을 결정합니다(기본 false) |
| `follow_request_ttl_days` | `30` | `0` 이면 자동 만료를 끕니다(권장하지 않음) |
| `reject_retry_days` | `30` | 거절된 요청의 재요청 대기 일수(Stage 4A 확정). `0` 이면 제한 없음 |
| `consent_version` | `2026-12-v2.4` | 동의·처리방침 문구를 바꾸면 올립니다 → 기존 사용자는 **재동의** 필요 |
| `archive_policy_version` | `2026-12-v3.0` | Archive 안내 문구를 바꾸면 올립니다 → 기존 동의자는 재동의 필요 |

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

- `tastecard_cleanup_orphan_anon_users()` 본문에 v3 보호 조건 **10개**(`NOT EXISTS`) 추가
  (`archive_entries`·`archive_consents` 포함). v3 프로젝트에서는 같은 조건을 가진
  `tastecard_v3_cleanup_orphan_anon_users()` 가 대신합니다.
- `tastecard_schema_versions` 에 `3.0` 기록.

## 6. 테스트

```bash
python3 -m http.server 8811 &
python3 tests/sql/run_v3_sql_tests.py          # 169 checks (Phase 1 + Stage 3/4A 정책 반영)
python3 tests/sql/run_v3_stage3_tests.py       # 165 checks (Archive·Block·메모/그룹·검색·모임·만료·차단 중 메모·재요청 대기)
python3 tests/v3/adapter_browser.py            #  39 checks (store-v3.js 계약, Chromium)
node --test tests/v3/adapter.test.mjs          #  같은 39 케이스를 Node 에서
LD_PRELOAD=... NSS_WRAPPER_... python3 tests/concurrency/run_v3_concurrency_tests.py   # 40 checks (실제 PostgreSQL 다중 세션)
```

v2.4 회귀: `tests/sql/run_sql_tests.py`(296) · `tests/e2e.py`(370) · `tests/concurrency/run_concurrency_tests.py`(27).

> `run_v3_concurrency_tests.py` 는 번들 PostgreSQL(pgserver)을 띄웁니다. 이 작업 환경처럼 `/etc/passwd` 에 현재 uid 항목이 없는 컨테이너에서는 `libnss_wrapper`(`NSS_WRAPPER_PASSWD`/`GROUP` + `LD_PRELOAD`)로 uid 조회를 통과시켜 실행합니다(CI 표준 우분투에서는 그대로 실행).
