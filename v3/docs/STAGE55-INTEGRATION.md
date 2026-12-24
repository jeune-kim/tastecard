# TasteCard v3.0 — Stage 5.5 Realtime 세션별 private topic (`session:<sid>`) + 전역 로그아웃 탭 동기화 (2026-12-24)

> 기준선: `feat/v3.0` `e96d942` (Stage 5.4.3) · 테스트 프로젝트 `tastecard-seoul-v3` (`tjwdcjzwpvchwzrpniug`) · Free plan · ₩0
> PO 승인: 2026-12-24 12:57 `[#43059]` (Stage 5.5 확정 정책 5건 + Menu Guide 는 별도 브랜치 `feat/menu-guide-v2.1` 로 분리)
> 운영 `main`(`f7b7902`) · 운영 DB(`tastecard-seoul`) · 검수 사이트(`tastecard-preview` `5a4ee66`) · `.github/workflows/ci.yml` **무변경**.
> `Menu Guide` 코드 0건(본 브랜치 범위 밖) · `jwt_exp=900`·멀티기기 정책 유지 · 추가 비용 ₩0.
> 증거: `work-tmp/tastecard-stage55-backup/evidence.json` · 스크립트 `work-tmp/stage55/` · 스크린샷 `downloads/tastecard-stage55-2026-12-24/` · 상세 보고 `working/tastecard-stage55-report-2026-12-24.md`

## 0. 한 줄 요약

| 영역 | 결과 |
|---|---|
| ① Realtime 세션별 private topic | 신호 트리거가 대상 사용자의 **살아 있는 `auth.sessions` 행마다** `realtime.send(payload, 'signal', 'session:<sid>', true)`. 수신 정책은 `topic = 'session:' || JWT.session_id AND tastecard_v3_session_alive()`. 기존 `user:<uid>` 정책 삭제 · publication 0개 유지. |
| ② 실서버 검증 | A 두 세션 모두 수신(멀티기기) · 타인 세션 topic·익명 타인 topic·anon key·기존 `user:` topic 모두 `CHANNEL_ERROR Unauthorized` · public(비 private) 채널 무수신 · **채널을 유지한 변조 클라이언트에 로그아웃 뒤 신규 신호 0** · 차단된 요청 0 · 재연결 수신 · 익명 자기 세션 topic `SUBSCRIBED`. `realtime.messages` `user:` topic **0건** · payload 는 `{kind}`(+ `id`)만. |
| ③ 동시성·지연 전달 | 실제 PostgreSQL 동시성 8체크 — 로그아웃 먼저 → 0건 · 신호 먼저 → 보내진 1건만 · 동시(배리어 4회) 교착 0 · 그 세션 topic 신호 최대 1건(지연 창) · 둘 다 커밋 뒤 새 신호 0. |
| ④ 클라이언트 | `ServerAdapter.createRealtime` 이 access JWT 의 `session_id` claim 으로 topic 결정 · 수신 시 `tastecard_v3_session_alive` 확인 후 false 면 onChange 없이 `removeChannel`(보조 방어) · 로그아웃/해지 시 `removeChannel` 유지. |
| ⑤ 전역 로그아웃 탭 동기화 | `storage.js auth.onChange` 가 `SIGNED_OUT` 에 캐시된 세션을 비움 → 다른 탭에서 전체 로그아웃하면 이 탭도 즉시 로그아웃(저장소 삭제 · 다음 요청 거부). 브라우저 실측. |
| ⑥ 회귀·CI | 로컬 **1,869/0**(신규 34 + realtime 14) · PostgreSQL 동시성 **158/0**(신규 8) · verify §22 전부 기대값 · CI success. |

## 1. SQL 변경 — `v3/schema_v3.sql` §11d-1 · `migrations/v3.0/stage55_session_topic_realtime.sql` (신규 · 멱등)

### 1-1. 신호 트리거 `public.tastecard_v3_follow_request_signal()`

- `INSERT` → 대상(target) · `UPDATE`/`DELETE` → 대상 + 요청자(OLD/NEW) — 기존과 같은 대상 집합.
- 바뀐 점: 사용자당 1건(`'user:<uid>'`) 대신 **그 사용자의 `auth.sessions` 행마다 1건** `'session:<sid>'`.
  - `auth.sessions s where s.user_id = v_uid and coalesce((to_jsonb(s) ->> 'not_after')::timestamptz, 'infinity') > now()`
  - `not_after` 는 실제 GoTrue 스키마에만 있는 컬럼이라(테스트 하네스 호환) `to_jsonb(s)` 로 읽습니다.
  - 로그아웃(세션 행 삭제)·만료(`not_after` 과거) 세션에는 보내지 않습니다. 세션이 0인 사용자에게는 신호가 생기지 않습니다.
- security definer · `revoke all ... from public, anon, authenticated`(트리거 전용) 유지.

### 1-2. `realtime.messages` SELECT 정책

```sql
drop policy if exists tastecard_v3_realtime_user_topic_select on realtime.messages;
drop policy if exists tastecard_v3_realtime_session_topic_select on realtime.messages;
create policy tastecard_v3_realtime_session_topic_select on realtime.messages
  for select to authenticated
  using ( (select realtime.topic()) = 'session:' || coalesce((select auth.jwt() ->> 'session_id'), '')
          and (select public.tastecard_v3_session_alive()) );
```

- Supabase Realtime 은 private 채널 join 시 `realtime.authorize` 가 이 SELECT 정책으로 topic 별 권한을 판정합니다(요청 topic 을 `realtime.topic` GUC 로 두고 probe 행 가시성 확인).
- `session_id` claim 이 없으면 `'session:'` 이 되어 어떤 실제 topic 과도 일치하지 않습니다.
- 기존 `'user:<uid>'` 정책은 없어졌습니다(옛 topic 구독 → `CHANNEL_ERROR Unauthorized`).
- `supabase_realtime` publication 은 **0개 유지**(v2.4 `cards` 도 제거 상태 유지 — PO 확정 ⑤).

### 1-3. 롤백 초안

`migrations/v3.0/stage55_session_topic_realtime_rollback_draft.sql` — Stage 5.4.1 의 `'user:<uid>'` 방식으로 되돌립니다(멱등). ⚠️ 되돌리면 "이미 열린 채널이 로그아웃 뒤 신호를 수신" 잔여 위험이 다시 생깁니다(PO 별도 승인 없이 실행 금지).

## 2. 클라이언트 변경 — `v3/server-adapter.js` · `storage.js`

- `ServerAdapter.createRealtime({ client, checkAlive?, sessionId?, event?, kind? })`
  - 구독 시 `client.auth.getSession()` 의 access token 을 `client.realtime.setAuth(token)` 로 심고, **같은 JWT payload 의 `session_id` claim** 으로 `'session:<sid>'` topic 을 정합니다(base64url 디코드만 · 서버 요청 0 — `jwtSessionId()`).
  - access token 이 없거나 `session_id` claim 이 없으면 구독하지 않습니다(재조회만).
  - `checkAlive` 가 주어지면 신호 수신 시 호출해 `true` 일 때만 `onChange` 를 부릅니다. `false`/오류면 `onChange` 없이 `removeChannel`(보조 방어 — 세션 삭제와 같은 순간 보내진 1건의 지연 전달 대비).
  - `ServerAdapter.create({ realtimeClient })` 는 `checkAlive = rpc('tastecard_v3_session_alive') === true` 로 연결합니다.
  - 해지 시 `removeChannel`(기존 유지).
- `storage.js auth.onChange` — `SIGNED_OUT` 이벤트에서 `session.userId/anonymous` 를 비우고 `storeUid('')` → 다른 탭·다른 기기의 전체 로그아웃(supabase-js storage 동기화) 때 이 탭도 즉시 로그아웃 상태로 표시.

## 3. 테스트

- `tests/sql/run_v3_stage55_tests.py` (신규 34체크 · PGlite) — realtime 스텁(send · messages · topic) 위에서 정책·함수·트리거·세션별 발송(멀티기기·만료 제외·로그아웃 0)·수신 RLS(authorize 동치: `realtime.topic` = 요청 topic 일 때 그 topic 행이 보이는가)·메모 FK 제거 보강(임의 UID 차단·무단 조회 0·rate limit)을 확인.
- `tests/v3/realtime_adapter_browser.py` (14체크) — topic `session:<sid>` · `session_id` 없는 토큰 미구독 · 신호 수신 시 `checkAlive` 확인 후 false 면 `removeChannel`(onChange 없음) · setAuth 순서 · 기존 roster/cards 체크 유지.
- `tests/concurrency/run_v3_stage55_concurrency_tests.py` (신규 8체크 · 실제 PostgreSQL) — 로그아웃 ↔ 신호 발송 경쟁(로그아웃 먼저 0 · 신호 먼저 1 · 배리어 4회 교착 0 · 지연 창 최대 1 · 커밋 뒤 새 신호 0).
- `tests/sql/harness.html` — `auth.sessions.not_after` 컬럼 미러 추가.
- `migrations/v3.0/verify.sql` §22 추가 — 신호 함수(`auth.sessions`·`'session:'`·`'user:'` 없음·실행 권한)·`session_topic` 정책 1개/옛 정책 0개·publication 0. (§16-b · §21 의 realtime 정책 이름도 새 이름으로 갱신)

## 4. 실서버 적용 (`tastecard-seoul-v3`, 2026-12-24)

- `stage55_session_topic_realtime.sql` 적용 + 재적용 멱등 → `notify pgrst, 'reload schema'`.
- 사전 상태: `realtime.messages` 정책 `tastecard_v3_realtime_user_topic_select` 1개 · publication 0 · 함수 152 · auth.users 0 · realtime.messages 0.
- 사후 상태: `tastecard_v3_realtime_session_topic_select` 1개(qual 에 `'session:'`·`session_id`·`tastecard_v3_session_alive`) · 옛 정책 0 · 트리거 1 · publication 0.
- `verify.sql` §0~§22: 28문 오류 0 · §22 전부 기대값.
- 정리: public 데이터 truncate · `auth.users` 0 · `realtime.messages` 0 → verify §22 재확인 PASS.

## 5. 알려진 잔여 사항 (Stage 5.5 보고서 §2-5 참조)

- 로그아웃(세션 삭제)과 신호 발송이 같은 순간 겹치면 **이미 보내진 무내용 신호 1건**이 지연 도착할 수 있음 — 내용 0 · 클라이언트 `checkAlive` 보조 방어가 onChange 없이 해지(실측 최대 1건 · 동시성 S3).
- 계정 삭제 트랜잭션 안에서 `follow_requests` 삭제 트리거가 (아직 삭제 전인) 본인 세션 topic 에 무내용 신호를 1회 만들 수 있음 — 같은 트랜잭션이 세션을 삭제하므로 커밋 후 세션 0 · 내용 0 · 상대방(요청자)에게는 요청 소멸을 알리는 신호가 정상 발송. 위험 낮음. (개선안: `delete_my_profile` 에서 `auth.sessions` 삭제를 `follow_requests` 삭제보다 앞으로 — 이번에는 미적용 · 기록만.)
