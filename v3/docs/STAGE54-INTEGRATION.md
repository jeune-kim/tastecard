# TasteCard v3.0 — Stage 5.4 보안 검증 · Realtime 축소 · 재조회 갱신 (2026-12-23)

> 기준선: `feat/v3.0` `c1e4ba3` (Stage 5.3) · 테스트 프로젝트 `tastecard-seoul-v3` (`tjwdcjzwpvchwzrpniug`)
> 이 문서는 **Stage 5.4 검증 결과와 이 커밋에서 바뀐 것**을 기록합니다. 운영 `main`·운영 DB·`tastecard-preview`·`.github/workflows/ci.yml` 은 변경하지 않았습니다.

## 1. 핵심 결론 (실서버 실측)

**Supabase Realtime `postgres_changes` 는 INSERT/UPDATE 만 RLS 로 행을 거르고, DELETE 이벤트는 RLS 필터 없이 모든 구독자(익명 세션·anon key 포함)에게 `old_record` 와 함께 전달한다.**

| 테이블 | DELETE `old_record` (실측) | 판정 | 조치 |
|---|---|---|---|
| `follows` | `{follower_id, followee_id}` — 전 구독자 | 관계(누가 누구를 팔로우) 노출 | **publication 제외** |
| `follow_permissions` | `{follower_id, followee_id}` | 관계 노출 | **제외** |
| `blocks` | `{blocker_id, blocked_id}` | 차단 사실 노출(차단 사실 비노출 원칙 위반) | **제외** |
| `profile_cards` | (프로필 행) | 명함 데이터 노출 | **제외** |
| `archive_entries` | (보관 데이터) | 보관 명함 노출 | **제외** |
| `follow_requests` | **`{id}` 뿐** (요청 UUID · 관계·사용자 식별자 없음) | 잔여 위험 낮음 | **유지** |
| `cards` (v2.4 기존) | **`{id}` 뿐** — 익명 세션 포함 전 구독자, anon key 는 payload `{}` | 잔여 위험 낮음 · v2.4 모임방 Realtime 이 사용 | **유지(변경 없음)** |

- INSERT/UPDATE 는 RLS 로 정확히 거릅니다: 예) H 가 G1 모임 카드를 저장하면 G1 멤버(비차단)에게만 가고, **H 가 차단한 B 에게는 카드 UPDATE 가 가지 않음**(구독 매트릭스 실측).
- 부가 발견: **발행되지 않은 테이블을 같은 채널에 섞으면 채널은 `SUBSCRIBED` 로 보이지만 이벤트가 하나도 오지 않습니다**(조용한 실패). 발행 테이블만 채널에 넣습니다.

## 2. 이 커밋에서 바뀐 것

| 파일 | 변경 |
|---|---|
| `v3/schema_v3.sql` §11d | publication 을 `follow_requests` 1개만 남기고 5개 테이블 제거(`alter publication … drop table`) · 제거 테이블 `replica identity default` 복귀 · `follow_requests` 만 `replica identity full`. 기존 프로젝트도 스키마 재실행 한 번으로 축소됨(멱등). |
| `migrations/v3.0/stage54_realtime_publication_narrow.sql` | 같은 축소 패치 단독 적용용 (+ `…_rollback_draft.sql` 초안). |
| `migrations/v3.0/verify.sql` §16 | `v3_tables = 1` · `excluded_risk_tables = 0` · `includes_sensitive=false` · `includes_archive_consents=false`. |
| `migrations/v3.0/README.md` | §1-1 Realtime 표·설명 Stage 5.4 축소 반영. |
| `v3/server-adapter.js` | **`ServerAdapter.createRealtime({ client, table?, events? })`** 추가 · `create({ realtimeClient })` 지원 · DELETE 이벤트는 옵션으로도 걸러냄 · 이벤트 payload 는 화면에 쓰지 않고 `{type:'request:changed', table:'follow_requests', action}` 신호만 전달. |
| `storage.js` | `TasteCardStore.realtimeClient()` — 이미 있는 Supabase 세션 클라이언트를 그대로 노출(추가 로그인 없음). |
| `v3/app.js` | `visibilitychange`(탭 복귀) 시 **재조회**: 배지(`invalidate`) + 현재 화면 `mounted.refresh()`. (실시간 없이도 돌아오면 최신으로) |
| `tests/sql/run_v3_sql_tests.py` | Realtime 기대값을 follow_requests 1개로 갱신(+ 제외 5개·replica identity default 체크 2개 추가). |
| `tests/v3/realtime_adapter_browser.py` | **신규** — `createRealtime`·`realtimeClient` 안전 불변식 7 체크(구독 테이블 1개·INSERT/UPDATE만·DELETE 필터·payload 없음·해지). |

### 호스트 glue 연결 방법 (실서버 앱)

```js
// 호스트(앱) 쪽 연결 glue — 기존 adapter 생성에 realtimeClient 하나만 추가
var sb = await TasteCardStore.realtimeClient();
var adapter = TasteCardV3.ServerAdapter.create({
  rpc: TasteCardStore.rpcRaw, select: TasteCardStore.selectRaw,
  session: function () { … }, auth: TasteCardStore.auth,
  realtimeClient: sb            // 없으면 subscribe 는 no-op (재조회만)
});
// 반환: { adapter, viewer, auth } — 기존과 동일
```
- `adapter.subscribe(onChange)` → `follow_requests` INSERT/UPDATE 만 구독(채널명 `tc3-rt-<n>`) · 이벤트가 오면 `app.js` 의 `invalidate` → `updateBadge()` → `requests.list` 재조회.
- 실시간이 없어도: 탭(화면) 이동 시 `show()` → `updateBadge()`, 탭 복귀(`visibilitychange`) → `invalidate()` + `mounted.refresh()`.

## 3. 재조회 vs 실시간 — 실측 (서버 모드 · 390×844 · Playwright)

| 경로 | 실측 (ms) | 비고 |
|---|---|---|
| 실시간 배지 자동 갱신(새 요청 INSERT) | **2513** | 채널 조인 직후 첫 이벤트(조인 지연 포함) · 50ms 폴링 왕복 포함 |
| 실시간 배지 자동 갱신(요청 거절 UPDATE) | **1354** | 〃 |
| 재조회 — 화면 이동(`show`) | **743** | show 진입 시 updateBadge + 렌더 |
| 재조회 — 전체 리로드 | **594** | 로컬 정적 서버·실서버 RPC 왕복 |
| 재조회 — 탭 복귀(`visibilitychange`) | **266** | Stage 5.4 추가 동작 |
| 차단 후 모임방 재조회(`show room`) | **1065** | 차단 상대 카드가 DOM 에서 사라짐 |

- 실시간 없음 모드: 새 요청 후 2.5초 지나도 배지 그대로(**stale**) → 화면 이동·리로드·가시성 전환에서만 갱신 확인.
- 결론: **실시간은 `follow_requests` 배지 신호만**(관계·차단·명함 테이블은 발행 제외) · 나머지 갱신은 **재조회**(화면 이동/리로드/가시성 복귀)로 처리. 개인정보 보호가 편의성보다 우선(잔여 위험 있으면 5.4 통과 처리하지 않는다 — PO 지시).

## 4. 클라이언트 캐시·권한 철회 (실측)

- `localStorage`: 로그인 중 `tastecard.auth`(세션) · `tastecard.auth.uid` 뿐. **카드·연락처·알레르기 저장 없음**(검색 0건) · `sessionStorage` 비어 있음.
- 차단 직후: **이전 렌더 DOM 은 남아 있음(stale)** → 재조회(1,065ms) 시 차단 상대 카드 사라짐. 차단 당사자(B)의 방 화면에는 상대 이름·카드·차단 표시 **자체가 없음**(roster 는 카드 기반 · 이름 미등록 조차 없음). 차단자(H) 화면에는 `이름 미등록 · 내가 차단한 사용자`.
- 로그아웃(local): `tastecard.auth` 삭제 · `uid` 빈 값 · `sessionStorage` 비움. 단 **그 화면의 DOM·메모리 seed(본인 명함)는 리로드 전까지 남음**(본인 데이터만). 리로드하면 새 익명 세션으로 빈 카드(이전 데이터 없음).
- 어댑터·UI 모듈은 조회 결과를 전역 캐시에 저장하지 않음(`store-v3.js`·`server-adapter.js` 캐시 없음).

## 5. Stage 5.4 11개 항목 요약 (상세 근거는 보고서)

| # | 항목 | 판정 | 핵심 |
|---|---|---|---|
| 1 | RLS/RPC 경계·직접 API | PASS | anon 0권한(401/42501) · authenticated SELECT만 · 쓰기 RPC 경유 · 익명/타인 29/29 차단 |
| 2 | 익명 권한·요청 제한 | PASS(관찰 2건) | require_permanent 12개 RPC 403 · 타인 모임 0행 · invite token 오타 거부 · rate 동작. 관찰: preview rate 키가 토큰 검증 전(slug) · 모르는 slug → HTTP 500 P0002 |
| 3 | JWT 만료 전 접근 범위 | PARTIAL | 로그아웃 후에도 access JWT exp(60분)까지 PostgREST 200(GoTrue /user 403). stateless 한계 — `jwt_exp` 단축 등 완화안 |
| 4 | Refresh 회전·재사용·세션 종료 | PARTIAL | 회전 확인 · 이전 RT 재사용이 **창(10s) 뒤에도 200**(패밀리 폐기 없음) · logout 후 RT 400 · 재로그인 정상 |
| 5 | Realtime DELETE·민감정보 노출 | **해소(조치 후 PASS)** | 5개 테이블 publication 제외 후 이벤트 0 · follow_requests DELETE id 뿐 · cards id 뿐(v2.4) · 권한 철회·차단 시 RLS 정상 |
| 6 | 삭제·차단·동의 철회 즉시 차단 | PASS | 양방향 not_found(없는 상대와 동일) · cards_view 숨김 · archive revoked/purged · 재생성 시 빈 새 명함 |
| 7 | 종료·강제퇴장·탈퇴·만료 | PASS | close/kick/leave/실제 만료 경과 모두 차단 (`gathering_closed`·`not_member`·`member_banned`·`gathering_expired`) |
| 8 | 동시 수정·버전 충돌 | PASS(관찰 1건) | set_card_color·set_my_gathering_card_color: 누락 `version_required`·음수 `invalid_input`·충돌 `version_conflict`·동시 1개만 성공. 관찰: save_profile_card 는 누락/음수도 `version_conflict` 로 응답(동작 안전·힌트만 다름) |
| 9 | Archive 삭제·보존 정책 | PASS | preserved 만 카드·색 유지 · 비보존 NULL 강제(23514 13종) · 계정 삭제 시 purged · 복구 OFF |
| 10 | v2.4 호환·회귀 | PASS | 로컬 스위트 1648/0 (v2.4 SQL 296 · e2e 370 · v3 SQL 202 · stage3 328 · 4B.3 116 · UI 223 · OTP 23 · adapter 58 · host bridge 25 · realtime adapter 7) |
| 11 | CAPTCHA·남용 방어 | 문서화(계획) | Turnstile Free(이미 코드 있음) · `jwt_exp`·RT 재사용·preview 키 보강안 |

## 6. 미완료 등록 (공식)

- **모임 날짜·설명 DTO 미매핑**: `tastecard_v3_list_gatherings` 응답(및 `gatherings` 테이블)에 `date`/`date_tbd`/`description` 컬럼·필드가 없어 `server-adapter.js enrichesGathering` 의 `it.date = it.date || null; it.description = it.description || ''` 는 항상 빈 값 → 모임방 화면 "날짜: 미정" 고정. **Stage 5.5 종료 전 해결 대상**(이번 Stage 5.4 범위 밖 · 스키마 변경 동반이라 별도 승인).
- `save_profile_card` 의 `version_required`/`invalid_input` 힌트 부재(현재 `version_conflict`) — 기능 안전.
- `preview_gathering` rate 키를 토큰 검증 후로 옮기는 보강 — 미적용(경미).
- `jwt_exp` 단축·RT 재사용 차단 강화 — Supabase Auth 설정 영역(무료) · 별도 결정.
  → **Stage 5.4.1 에서 처리**: `jwt_exp` 3600→900 적용 · RT 재사용 원인 규명(`v3/docs/STAGE541-INTEGRATION.md` §1) · `follow_requests` publication 도 제거하고 Private Broadcast 최소 신호로 전환(§8 실행) · 모임 내 차단 양측 표시 roster RPC(§5 참고). `모임 날짜·설명 DTO` 는 Stage 5.4.1 에서 범위 확정만(구현 승인 대기).

## 7. 검증 방법 (재현)

```bash
# 로컬
python3 -m http.server 8811 --bind 127.0.0.1 &
python3 tests/sql/run_v3_sql_tests.py            # 202/0
python3 tests/v3/realtime_adapter_browser.py     # 7/0
python3 tests/v3/stage4b3_ui_browser.py          # 223/0
python3 tests/v3/adapter_browser.py              # 58/0
python3 tests/v3/storage_otp_browser.py          # 23/0
python3 tests/v3/host_bridge_browser.py          # 25/0
python3 tests/e2e.py                             # 370/0

# 서버(테스트 프로젝트) — v3/schema_v3.sql 재실행 또는
#   migrations/v3.0/stage54_realtime_publication_narrow.sql
# → migrations/v3.0/verify.sql §16: v3_tables=1 · excluded_risk_tables=0
# → Dashboard → Database → Publications → supabase_realtime == [cards, follow_requests]
```

## 8. 장기 대안 비교 — 원본 테이블 구독 대신 '최소 갱신 신호'(Private Broadcast)

현재(조치 후)는 `follow_requests` 하나만 `postgres_changes` 로 구독하고(INSERT/UPDATE RLS 통과 · DELETE 는 id 뿐),
나머지는 재조회(화면 이동·리로드·가시성 복귀)로 갱신합니다. 장기적으로 **원본 테이블 직접 구독을 없애고
권한이 검증된 신호만 받는 구조**와 비교하면:

| 구조 | 무엇을 구독하나 | 신호에 실리는 것 | 비용 | 장점 | 단점 / 남는 위험 |
|---|---|---|---|---|---|
| **A. 현재(Stage 5.4 조치)** — `follow_requests` postgres_changes + 재조회 | 테이블 변경 이벤트(INSERT/UPDATE) | `follow_requests` row(RLS: 당사자만) · DELETE 는 `id` 뿐 전 구독자 | ₩0 | 추가 DB 객체 0 · 변경 최소 · INSERT/UPDATE RLS 검증됨 | 테이블이 publication 에 남음 · DELETE 는 RLS 미적용(현재 id 뿐이라 경미) · 발행 안 된 테이블을 채널에 섞으면 무음 실패 |
| **B. Private Broadcast 신호(권장 장기안)** — DB 트리거가 `realtime.send(...)` 로 **"바뀜" 신호만** 발행 · 채널 `user:<uid>` 비공개(RLS on `realtime.messages` 로 본인만 수신) | 테이블 이벤트가 아닌 **신호 메시지** | `{kind:'follow_request_changed'}` 만 — id·관계·카드 데이터 **0** (topic 의 수신자 id 는 본인 것) | ₩0 (Realtime Broadcast 무료 한도 내 · 메시지 적음) | DELETE 개념 없음 · **테이블을 publication 에 넣지 않음** · 수신자별 채널로 당사자만 수신 · 신호에 개인정보 없음 | 트리거 함수 + `realtime.messages` RLS 정책 → 스키마 마이그레이션·테스트 추가 · Supabase 기능·한도 실측 필요 · 그래도 수신 후 재조회는 필요 |
| **C. Realtime 없이 재조회만**(polling 포함) | 없음 | — | ₩0 | 노출 0 · 가장 단순 | 폴링은 DB 부하·배터리(모바일) · 최대 stale(30~60초) · 탭 복귀(visibilitychange) 266ms · 화면 이동 743ms 로 이미 보완됨 |
| **D. `follow_requests` 도 publication 제외**(A 의 변형) | 없음(v3 테이블 0) | — | ₩0 | v3 는 publication 완전 제거 | 요청 배지가 실시간으로 안 바뀜(재조회만) — 현재 위험 대비 이득 작음 |

- **단기 선택: A** — `follow_requests` DELETE `old_record` 가 `id`(관계·식별자 없음)라 잔여 위험 낮고, INSERT/UPDATE 는 RLS 로 당사자만 받습니다.
- **장기 선택: B** — 원본 테이블 구독을 완전히 없애고 "누가 언제 바뀌었다" 조차 싣지 않는 **신호 전용** 채널로 이전.
  - 설계: `after insert or update on follow_requests` 트리거 → `realtime.send('{"kind":"follow_request_changed"}'::jsonb, 'signal', 'user:'||target_id, true)` (private=true)
  - 권한: `realtime.messages` RLS `select` 정책 — `topic = 'user:'||auth.uid()` 인 세션만 수신(서버 강제). 익명·타인은 신호 자체를 못 받음.
  - 앱: 채널 `user:<uid>` 구독 → 신호 수신 시 `invalidate()` → `requests.list` 재조회 (현재 `ServerAdapter.createRealtime` 와 같은 소비 경로 — 교체만 하면 됨).
  - 규모: 마이그레이션 1개(트리거+함수+RLS 정책) + PGlite 테스트 + 실서버 구독 테스트 1회 · 비용 ₩0.
- **하지 않는 것**: 개인정보가 실린 브로드캐스트(어떤 구조에서도 신호에 id·관계·민감필드 없음) · 유료 Realtime 플랜 전제 기능.
