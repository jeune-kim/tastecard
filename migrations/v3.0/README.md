# TasteCard v3.0 — 마이그레이션 (Phase 1)

- 대상: **v3 전용 Supabase 프로젝트**(예: `tastecard-seoul-v3`, `ap-northeast-2`)
- 파일: `v3/schema_v3.sql`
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
| `v3_settings.schema_version` | `3.0-phase1` |
| `v3_settings.recovery_enabled` | `off` (검토 전 기본) |
| 함수 권한 감사 `ok` | `true` |
| anon 실행 가능 v3 함수 | `tastecard_v3_begin_recovery`, `tastecard_v3_redeem_recovery_ticket` 2개 |
| RLS 쓰기 정책 수 | `0` (모든 쓰기는 RPC) |

## 2. 되돌리기(롤백)

`v3/schema_v3.sql` 12장의 DROP 순서(자식 → 부모)를 그대로 실행합니다.
v3 테이블만 지우면 되고 **v2.4 데이터에는 영향이 없습니다.**

## 3. 운영 스위치

| 키 | 기본 | 켜는 방법 |
|---|---|---|
| `recovery_enabled` | `off` | 검토·테스트 완료 후 SQL Editor 에서 `update public.v3_settings set value='on' where key='recovery_enabled';` |

## 4. GA 시점에 v2.4 쪽에서 할 일 (v3 프로젝트에서는 이미 반영)

- `tastecard_cleanup_orphan_anon_users()` 본문에 v3 보호 조건 8개(`NOT EXISTS`) 추가.
  v3 프로젝트에서는 같은 조건을 가진 `tastecard_v3_cleanup_orphan_anon_users()` 가 대신합니다.
- `tastecard_schema_versions` 에 `3.0` 기록.

## 5. 테스트

```bash
python3 -m http.server 8811 &
python3 tests/sql/run_v3_sql_tests.py        # 164 checks (v2.4 베이스라인 + v3, PGlite)
python3 tests/v3/adapter_browser.py          #  24 checks (store-v3.js 계약, Chromium)
node --test tests/v3/adapter.test.mjs        #  같은 24 케이스를 Node 에서
```
