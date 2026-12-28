# TasteCard v3 — Stage 4A.2 통합 검토 (픽희 → 짚희·가상테스터A 님)

- 작성: 2026-12-18 (픽희) · 브랜치 `feat/v3.0` (기준 HEAD `0d28d26`) · **main 병합·운영 DB(`tastecard-seoul`) 변경·배포 없음**
- 입력: 가상테스터A 님이 2026-12-18 최종 확정한 두 정책 — ① 모임 내 차단 정책 ② 팔로우 요청 이력 90일 보관
- 기준 파일: `v3/schema_v3.sql` · `v3/store-v3.js` · `app.js`(호스트 브리지) · `migrations/v3.0/{README.md,verify.sql}`
- 테스트: `tests/sql/run_v3_stage3_tests.py`(§17·§18 신규) · `tests/concurrency/run_v3_concurrency_tests.py`(§4 신규) · `tests/v3/adapter_cases.js` · `tests/v3/host_bridge_browser.py`
- `v3_settings.schema_version` 은 **`3.0-stage3` 유지**(추가형 변경). `config.js` 의 빈 `SUPABASE_URL`/`SUPABASE_ANON_KEY`, `V3.enabled:false`, `CAPTCHA:null` **그대로**.

---

## 0. 한눈에

| 항목 | 결과 |
|---|---|
| ① 모임 내 차단 — 서버 강제 | `v3/schema_v3.sql` **11d-2 장**이 v2.4 RLS 헬퍼 3개(`tastecard_can_read_card/contact/allergy`)를 같은 시그니처로 교체해 `not tastecard_v3_blocked(auth.uid(), p_owner)` 를 추가. `cards`·`card_contact`·`card_allergy`·`cards_view`·Realtime(`cards`) 모두 차단 당사자(양방향)의 상대 행을 **오류 없이 0행**으로 내려줍니다. `supabase_schema.sql` 파일은 손대지 않음(v2.4 단독 회귀 유지). |
| ① 멤버십·인원수 | `gathering_members`·`cards` 소유·`tastecard_v3_list_gatherings.memberCount` **그대로**(자동 강제퇴장 없음). `list_gatherings.lastActivityAt` 은 차단 상대 카드 갱신 시각 제외. |
| ① 차단 사실 비공개 | 0행(오류 없음) · 목록/목록 DTO 에 `blocked` 류 필드 없음 · `block_user` 응답 `notified:false` + `gatheringPolicy:'hide_cards'`(차단한 쪽에게만) |
| ① 호스트 플래그 | `app.js` `TasteCardHost.flags.gatheringBlockPolicy` **`'keep'` → `'hide_cards'`** · `host.version` `'4A.1'` → `'4A.2'` |
| ① 통계 역추론 | 현재 통계는 **클라이언트가 RLS 로 걸러진 `cards_view` 행만으로** 계산(서버 집계 RPC 없음) → `전체 집계 − 보이는 카드 = 숨긴 카드` 보완(차분) 역산 경로 **없음**. 남는 것은 `memberCount − 보이는 카드 수` 에 의한 **존재 추론**뿐이며, 완화안·k-익명성 제안은 §4. |
| ② 요청 이력 90일 | `v3_settings.follow_request_history_days = 90` **확정**. 종결 요청은 `responded_at`(없으면 `created_at`) 기준 **89일 유지 · 90일 경과 정리**, `pending` 제외, `0`=보관. 소개(`follow_request_intros`)·임시 공개(`disclosure_contact/allergy`)는 보관 기간과 무관하게 **종료 즉시 회수**(정리 함수가 잔여분도 방어적으로 정리 — `terminalRequestDisclosures` 추가). `reject_retry_days=30` 유지·독립. |
| 테스트 | SQL 327(stage3, +75) · v3 SQL 199 · 어댑터 45(+3) · 호스트 25 · OTP 20 · 동시성 55(+15) · v2.4 SQL 296 · e2e 370 — 전부 통과 |

---

## 1. ① 모임 내 차단 정책 — 서버·어댑터·계약 반영

### 1-1. 확정 정책 (가상테스터A 님, 2026-12-18)

| # | 항목 | 확정 내용 |
|---|---|---|
| 1 | **참여 자격·실제 인원수 유지** | 차단해도 `gathering_members` 행·`cards` 소유·참여 상태는 그대로. 자동 강제퇴장 없음. `tastecard_v3_list_gatherings.memberCount` 는 실제 `gathering_members` 수(차단과 무관). |
| 2 | **차단 당사자 간 개별 명함 상호 열람 불가** | 모임 안에서도 차단 당사자(차단자 ↔ 피차단자 **양방향**)끼리는 상대의 개별 명함(모임 카드)을 볼 수 없음. |
| 3 | **민감정보 상호 열람 불가** | 연락처·알레르기도 모임 안에서 상호 열람 불가. |
| 4 | **모든 접근 경로 서버 강제** | v2.4/v3 의 실제 모임 데이터 경로 전수 점검(§1-3). RLS·SECURITY DEFINER 가 유일한 판정. 클라이언트 숨김으로 권한을 만들지 않음. |
| 5 | **차단 사실 비공개** | 상대에게 "차단됨"을 알리지 않음 — 에러 없이 그 행만 0행(단건 조회 = not_found 와 같은 0행). 목록·DTO·응답에 차단 표시 없음. |
| 6 | **집계 역추론 검토·보호 제안** | §4 (현재 구조 분석 + 서버/UI 보호 방안). |

### 1-2. 서버 구현 — `v3/schema_v3.sql` 11d-2 장

v2.4 RLS 정책이 부르는 헬퍼 3개를 **같은 시그니처로 교체**합니다(v3 프로젝트 = 같은 DB 에 v2.4 + v3 스키마가 적용된 곳에서만 동작).

- `public.tastecard_can_read_card(p_gathering uuid, p_owner uuid)`
  - 내 카드(`auth.uid() = p_owner`)는 그대로 `true`(차단과 무관하게 자기 카드는 보임).
  - 다른 사람 카드는 `not public.tastecard_v3_blocked(auth.uid(), p_owner)` 를 **추가**한 뒤 기존 조건(같은 모임 멤버 · active/미만료 모임 · 주인 `consent_shared`)이 그대로입니다.
- `public.tastecard_can_read_contact(...)` · `public.tastecard_can_read_allergy(...)` — 같은 방식으로 `not tastecard_v3_blocked(...)` 를 추가한 뒤 기존 동의 조건(`consent_contact`, `allergy_collect_consent and allergy_share_consent`) 유지.
- **권한 주의**: v2.4 이벤트 트리거 `tastecard_protect_new_functions_trg` 가 `CREATE OR REPLACE FUNCTION` 에도 걸려 `public/anon/authenticated` 실행 권한을 회수합니다. 11d-2 장 끝에서 `revoke all ... from public, anon; grant execute ... to authenticated;` 를 **명시적으로 다시 부여**합니다(v2.4 6-b 와 같은 상태 — authenticated 만, anon 불가).
- 부가 변경:
  - `blocks_blocked_idx on public.blocks (blocked_id, blocker_id)` — 양방향(피차단자 방향) 차단 판정용 인덱스(PK `(blocker_id, blocked_id)` 역방향).
  - `tastecard_v3_list_gatherings.lastActivityAt` — 카드 `max(updated_at)` 를 계산할 때 **차단 당사자(양방향)의 카드 갱신 시각을 제외**합니다(차단 상대의 활동 간접 노출 방지). `gathering.updated_at`·멤버 `joined_at` 은 그대로. `memberCount` 는 실제 인원 그대로.
  - `tastecard_v3_block_user` 응답에 **`gatheringPolicy: 'hide_cards'`** 추가(`notified:false`, `blocked:true` 유지).
- **v2.4 호환**: `supabase_schema.sql` 파일은 수정하지 않았습니다. v2.4 단독 프로젝트(`tastecard-seoul`, `tastecard-seoul` 의 v2.4 테스트)에는 `blocks` 테이블·이 교체가 없으므로 기존 동작 그대로(회귀 296 + 370 통과).

### 1-3. 접근 경로 전수 점검 (실제 존재하는 경로만)

| # | 경로 | 존재 | 반환 | 차단 당사자(양방향)일 때 | 강제 수단 / 검증 |
|---|---|---|---|---|---|
| 1 | v2.4 `public.cards` SELECT (REST direct, `from('cards')`) | 있음 | 모임 카드 행 | **0행**(오류 없음) | RLS `owner or shared cards for members` → `tastecard_can_read_card` → `tastecard_v3_blocked` · §17 |
| 2 | v2.4 `public.cards_view` SELECT (`Store.listCards` 가 쓰는 경로) | 있음 (`security_invoker` 뷰) | 카드+동의한 contact/allergy | **행 자체가 없음**(상대 카드 0행, 민감정보 0) | 기반 테이블 `cards`/`card_contact`/`card_allergy` RLS 를 그대로 상속 · §17 |
| 3 | v2.4 `public.card_contact` SELECT | 있음 | 연락처 | 0행 | RLS → `tastecard_can_read_contact` → 차단 판정 · §17 |
| 4 | v2.4 `public.card_allergy` SELECT | 있음 | 알레르기 | 0행 | RLS → `tastecard_can_read_allergy` → 차단 판정 · §17 |
| 5 | Realtime `cards` publication (v2.4 7장, `replica identity full`) | 있음 | 카드 변경 이벤트 | 차단 커밋 뒤 상대 카드 이벤트 미전달(RLS SELECT 정책으로 행 필터) | Supabase Realtime 은 구독자 JWT 의 SELECT 정책으로 행을 판정 — 같은 `tastecard_can_read_card` · **실환경(v3) 확인 항목** |
| 6 | v2.4 `tastecard_preview_gathering(slug, token)` | 있음 | 모임 메타 + `member_count`(카드 없음) | 카드 데이터 없음. `member_count` 는 실제 인원(정책 1) | 경로 점검(카드 필드 없음) |
| 7 | v2.4 `tastecard_join_gathering` | 있음 | 내 멤버십·내 동의 + 모임 메타 | 카드 데이터 없음 | 경로 점검 |
| 8 | v2.4 `tastecard_save_card`·`tastecard_delete_card`·`tastecard_delete_card_with_code`·`tastecard_rotate_deletion_code` | 있음 | 내 카드/삭제 결과만 | 남의 카드 반환 없음 | 경로 점검 |
| 9 | v2.4 `tastecard_kick_member`·`unban_member`·`leave_gathering`·`close_gathering`·`delete_gathering` 등 | 있음 | 상태·건수만 | 카드 반환 없음 | 경로 점검 |
| 10 | v3 `tastecard_v3_list_gatherings` | 있음 | 모임 목록 메타(`id, slug, title, status, role, memberCount, createdAt, expiresAt, lastActivityAt`) | 항목은 그대로, **`memberCount` 실제 인원 유지**, 카드·연락처·알레르기·`blocked` 키 없음, `lastActivityAt` 차단 상대 카드 갱신 제외 | §16-1 · §17 |
| 11 | v3 `tastecard_v3_get_my_gathering_card(p_gathering)` | 있음 | **내** v2.4 모임 카드 사본 | 내 카드는 그대로 보임(차단과 무관) | §17 |
| 12 | v3 `tastecard_v3_send_follow_request(p_source_gathering)` | 있음 | 요청 DTO(명함 · 연락처 아님) | 차단 쌍은 먼저 `not_found`(차단 은닉) — 모임 멤버 검증보다 앞 | 기존 Stage 3/4A.1 테스트 |
| 13 | v3 `get_shared_profile`·`search_profiles`·`list_following/followers`·Archive·요청 목록 | 있음 | v3 프로필/관계 데이터(모임 카드 아님) | 차단 쌍은 `not_found`/제외(기존 Stage 3) | 기존 §9·§16 |
| 14 | `list_cards` · `get_card` · `get_gathering_state` | **없음** (코드베이스에 해당 이름의 RPC 없음) | — | — | 브리프 예시 이름 — 실제 경로는 위 1~4(테이블 SELECT)와 10~11 |
| 15 | `gathering_members` SELECT (방장 멤버 관리 패널 `Store.listMembers`) | 있음 | 멤버십 행(방장: 전체, 게스트: 본인 행) | **멤버십 행 유지**(방장은 3명 그대로 봄 — 정책 1). 방장 화면의 카드 이름은 보이는 카드에서만 찾으므로 차단 상대 카드는 "이름 미등록"으로 표시(카드 내용 비노출) | RLS(기존) + §17 |
| 16 | `gatherings` SELECT | 있음 | 모임 메타 | 멤버이면 그대로 보임(자격 유지) | RLS(기존) + §17 |

- **v2.4 모임방 UI 주의**: `app.js` 모임방 헤더의 `N명 참여` 는 레거시 v2.4 코드에서 `g.member_count` 가 없으면 **보이는 카드 수(`cards.length`)** 로 계산됩니다. Stage 4A.2 UI 는 모임 목록의 서버 `memberCount`(실제 인원)를 쓰고, 모임방 카드 수와 나란히 비교하지 않도록 해 주세요(§4·§7).

### 1-4. 차단 사실 비공개 — 응답에서 무엇이 보이나

| 항목 | 차단한 쪽 | 차단당한 쪽 |
|---|---|---|
| `cards` / `cards_view` 개수 | 자기+제3자만 (오류 없음) | 자기+제3자만 (오류 없음) |
| 단건 조회(상대 카드 id) | 0행 — PostgREST `.single()` 은 `not_found` 와 동일한 0행 응답 | 0행 |
| `card_contact` / `card_allergy` | 0행 | 0행 |
| `tastecard_v3_list_gatherings` | 항목 유지 · `memberCount` 실제 인원 · `blocked` 필드 없음 | 항목 유지 · `memberCount` 실제 인원 · `blocked` 필드 없음 |
| `tastecard_v3_block_user` 응답 | `notified:false` · `gatheringPolicy:'hide_cards'` (차단한 쪽에게만) | 호출 불가(응답 없음) |
| 차단 해제 뒤 | 상대 카드·민감정보 다시 보임(차단 전 상태 복원) | 동일 |

### 1-5. 호스트 플래그 변경 (`app.js`)

| 위치 | 변경 전 | 변경 후 |
|---|---|---|
| `TasteCardHost.flags.gatheringBlockPolicy` (`app.js` `hostFlags()`) | `'keep'` | **`'hide_cards'`** |
| `TasteCardHost.version` | `'4A.1'` | `'4A.2'` |

- **`'hide_cards'` 의 뜻(계약)**: 차단해도 모임 **참여 자격·카드 소유·실제 인원수(memberCount)는 유지**하고, 모임 안에서도 **차단 당사자(양방향) 간 개별 명함·민감정보만 서버가 비노출**하며, **차단 사실을 알리지 않는다**.
- 같은 문자열이 `tastecard_v3_block_user` 응답의 `gatheringPolicy` 로도 내려옵니다(서버·호스트·테스트가 같은 값).
- `config.js` 는 그대로 — `V3.enabled:false`, `schemaExpect:'3.0-stage3'`, `SUPABASE_URL/ANON_KEY` 빈 값, `CAPTCHA:null`.

---

## 2. ② 팔로우 요청 이력 보관 정책 — 90일 확정

| 항목 | 확정 내용 | 구현·검증 |
|---|---|---|
| 보관 기간 | **종료 시점부터 90일** — `v3_settings.follow_request_history_days = '90'` | `tastecard_v3_request_history_days()` → 90 · §18 |
| 기준 시각 | `coalesce(responded_at, created_at)` — 종결 응답 시각이 있으면 그 값(없으면 생성 시각) | §18: created_at 120일 전이어도 responded_at 89일이면 유지 |
| 경계 | **89일 유지 · 90일 경과 정리** — `coalesce(...) < now() - make_interval(days => 90)` | §18: 89일 23시간 유지 / 90일 1초 경과 정리 (90일+2분 픽스처도 정리) |
| 대상 상태 | `status <> 'pending'` (accepted/rejected/cancelled/expired)만. `pending` 은 `created_at` 이 120일 전이어도 이력 정리 대상 아님(만료는 `expire_requests` 가 따로 처리) | §18 |
| `0` 이하 | 자동 이력 삭제 안 함(보관) | §16-6 |
| **종료 즉시 삭제·회수** | 추가 자기소개(`follow_request_intros` — `intro_note`)와 임시 공개(`disclosure_contact`/`disclosure_allergy`)는 **승인·거절·취소·만료·차단 즉시** 삭제·회수(보관 기간과 무관) | §16-3 · §18: 종결 DTO 에 `intro` 없음 · 즉시 회수 재확인 |
| 방어적 정리 | `prune_private_data` 가 종결 요청의 잔여 소개 행과 잔여 임시 공개 플래그를 함께 정리. 반환에 `terminalRequestDisclosures` 추가(남아 있던 임시 공개 행 수) | §18: dry-run `terminalRequestDisclosures=4` · 89일 보관 중인 행의 플래그도 false |
| 30일 재요청 제한 | `reject_retry_days = 30` **유지** — 거절 이력이 보관 중이어도 재요청 가능 시점(30일)은 별개 규칙 | §18: 89일 된 거절 이력 → 새 요청 `pending` 성공 · 29일 거절 → `retry_later` |
| 정리 실행 | `tastecard_v3_prune_private_data`(service_role 전용, `pg_cron` `tc3-prune-private` 매일 KST 04:27 = UTC 19:27)이 설정값을 읽어 자동 실행 | 기존 `pg_cron` 변경 없음 |

- 요약: **요청 "이력 행"은 90일**, **민감정보·자기소개는 종료 즉시 0** — 두 규칙은 서로 다른 값을 다룹니다.
- `prune_private_data` 반환 필드(Stage 4A.2 추가): `terminalRequestDisclosures`. 기존 필드(`terminalRequestIntros`, `staleRecoveryTickets`, `oldAuditEvents`, `restoredArchiveCards`, `expiredPendingRequests`, `oldTerminalRequests`, `requestHistoryDays`)는 그대로.

---

## 3. API · 어댑터 · 계약 변경 요약 (Stage 4A.2)

| 구분 | 내용 | 어댑터 / 호스트 |
|---|---|---|
| v2.4 RLS 헬퍼 교체 (v3 프로젝트 한정) | `tastecard_can_read_card/contact/allergy(uuid,uuid)` 에 `not tastecard_v3_blocked(auth.uid(), p_owner)` 추가 · authenticated 재-GRANT | 서버 내부(어댑터 무관) |
| 인덱스 | `blocks_blocked_idx (blocked_id, blocker_id)` | — |
| RPC 반환 필드 추가 | `tastecard_v3_block_user` → **`gatheringPolicy:'hide_cards'`** | `adapter.blocks.add(userId)` 응답 그대로 통과(테스트 추가) |
| RPC 반환 필드 추가 | `tastecard_v3_prune_private_data` → `terminalRequestDisclosures` (+ 종결 요청 잔여 임시 공개 정리) | — |
| 의미 변경 | `tastecard_v3_list_gatherings.lastActivityAt` — 차단 당사자(양방향) 카드 갱신 시각 제외. DTO 키는 그대로 | `adapter.gatherings.list()` 통과 · 테스트 추가(`memberCount`·키 목록 고정) |
| 새 RPC | 없음 | 없음 |
| 호스트 브리지 | `host.flags.gatheringBlockPolicy='hide_cards'`, `host.version='4A.2'` | `tests/v3/host_bridge_browser.py` |
| 설정 | `follow_request_history_days='90'` 확정(SQL 재실행 불필요, 값 변경 없음) | — |
| `schema_version` / `schemaExpect` | `3.0-stage3` 유지(추가형) | config 변경 없음 |
| 오류 코드 | 새 코드 없음 — 차단 시 0행(not_found 와 같은 응답), 오류 문구로 차단을 알리지 않음 | `KNOWN_CODES` 변경 없음 |

---

## 4. 모임 통계 역추론 가능성 분석 및 보호 방안

### 4-1. 현재 통계가 만들어지는 방식

- **서버 집계 RPC 는 없습니다.** 모임 통계는 `app.js` `computeStats(cards)` 가 `Store.listCards` → `cards_view` SELECT(RLS 로 걸러진 **보이는 카드 행만**)로 계산합니다.
  - 계산 항목: `total`(=보이는 카드 수), `regionBase`, `drinkBase`, `allergyBase/Private/Unset`, 항목별 `likes`·`avoids`·`regions`·`into`·`drinks`·`allergies` 카운트(각 항목에 `people` 이름 배열), `noAlcoholCount`, `allergyNoneCount`.
  - 막대 비율의 분모는 모두 **보이는 카드 기준**(`st.total`, `regionBase`, `drinkBase`, `allergyBase`).
  - 알레르기 집계는 `allergyIncluded(card)`(공유 동의한 카드)만; '비공개'·'없음'·'미입력' 구분 유지.
- 서버가 주는 인원 관련 값은 `tastecard_v3_list_gatherings.memberCount`(실제 `gathering_members` 수) 하나입니다. **카드 수·숨김 수 필드는 없습니다.**
- `tastecard_v3_list_gatherings.lastActivityAt` 은 이번에 차단 상대 카드 갱신 시각을 제외했습니다.

### 4-2. 위험 시나리오 (수치 예시 포함)

| ID | 시나리오 | 가능? | 왜 |
|---|---|---|---|
| **T1** | **존재 추론** — `memberCount − 보이는 카드 수 = 1` 이면 "누군가 나를 차단했거나(또는 상대가 나를 차단했거나) 카드 공유를 안 했다"고 추측 | **가능(제한적)** | 정책 1로 `memberCount` 는 실제 인원을 유지하고, 카드 행만 RLS 로 사라지기 때문. 단, v2.4 에서도 원래 `consent_shared=false` 인 사람은 카드가 안 보이므로 delta 가 1이라고 해서 곧바로 차단은 아님. 속성(취향·연락처·알레르기)은 추론 불가. |
| **T2** | **보완(차분) 공격** — "전체 집계 − 보이는 카드 합 = 숨긴 카드의 취향/알레르기" | **현재 구조에서는 불가능** | 집계가 **보이는 카드만으로** 계산되므로 전체 집계에 숨긴 카드가 애초에 섞이지 않음. 단, 향후 서버가 모임 전체 집계 RPC 를 만들면서 행 필터 없이 집계하면 이 공격이 바로 가능해짐 → **불변식으로 금지**(R3). |
| **T3** | **소수 그룹 재구성** — 2~3명 모임에서 1명 숨김이면 나머지 집계에서 숨긴 사람의 알레르기를 빼기 | **불가능(현재)** | A(3명 모임, B 차단) 기준: 보이는 카드 = A·C 2장, 집계 = A·C 의 합. B 의 항목은 응답 어디에도 없음(§17 에서 `비밀메뉴B`·`010-0000-4202`·`땅콩B` 부재 확인). 2명 모임(A↔B 차단)이면 A 의 집계 = A 자기 카드뿐. → 숨긴 카드에서 빼낼 "전체 집계" 자체가 없음. |
| **T4** | **알레르기 '비공개 N명' 집계로 상태 추정** | **불가능(현재)** | `allergyPrivate` 는 보이는 카드 중 비공개 카드 수. 숨긴 카드는 집계·비공개 수 어디에도 더하지 않음(computeStats 가 보이는 카드 배열만 받음). |
| **T5** | **분모·비율로 역산** — 백분율 분모가 전체 인원(memberCount)이면 `count/percent` 로 숨긴 카드 기여 추정 | **불가능(현재)** | 분모는 전부 보이는 카드 기준(`st.total`·`*Base`). → UI 는 `memberCount` 를 통계 분모로 쓰지 말 것(U1). |
| **T6** | **활동 간접 추론** — `lastActivityAt` 이 차단 상대의 카드 갱신에 반응 → 상대가 지금 활동 중임을 앎 | **서버에서 차단(수정됨)** | `list_gatherings.lastActivityAt` 에서 차단 상대 카드 갱신 시각 제외(§17: B 카드 2030 갱신이 A 의 `lastActivityAt` 에 안 보임, C·B 본인에게는 반영). v2.4 모임방의 20초 폴링은 보이는 카드만 재조회하므로 보이지 않는 상대의 갱신에 반응하지 않음. |

**정리**: 속성(취향·알레르기·연락처)을 역산하는 보완 공격은 현재 구조(클라이언트 집계 + RLS 행 필터)에서 **성립하지 않습니다**. 남는 것은 **T1 존재 추론**(카드 1장이 보이지 않는다는 사실 + `memberCount`)뿐이며, 이는 "실제 인원수 유지" 확정 정책의 의도된 트레이드오프입니다.

### 4-3. 보호 방안 (서버 — 적용 완료 / 불변식)

| # | 방안 | 상태 |
|---|---|---|
| **R1** | 차단 행 자체를 서버 응답에서 제거(RLS) — `cards`·`card_contact`·`card_allergy`·`cards_view`·Realtime. 어떤 응답에도 숨긴 카드의 필드가 없음 | **적용**(§17) |
| **R2** | `list_gatherings` 에 카드 수·숨김 수·`blocked` 필드 없음. `memberCount` 만 실제 인원. `lastActivityAt` 차단 상대 카드 갱신 제외 | **적용**(§17) |
| **R3** | **서버 집계 RPC 금지 불변식** — 모임 카드 집계를 서버에서 만들 경우, 반드시 같은 RLS 필터(또는 `not tastecard_v3_blocked(me, owner)` 를 포함한 WHERE)로 **행을 먼저 거른 뒤 집계**해야 합니다. 숨긴 행을 포함해 집계한 뒤 차감·차분하는 API 는 만들지 않습니다. (현재는 서버 집계 RPC 자체가 없음) | 불변식(문서·계약) |
| **R4** | 새 필드를 추가할 때 숨김 수(`hiddenCardCount` 등)를 내려주지 않기 — 존재 추론을 더 쉽게 만들지 않음 | 불변식 |

### 4-4. 보호 방안 (UI — 짚희 Stage 4A.2 제안)

| # | 제안 | 근거 |
|---|---|---|
| **U1** | 통계 기준 라벨은 **"보이는 카드 n장 기준"**(`cards.length`). `memberCount`(모임 인원)와 보이는 카드 수를 **나란히 비교하거나 `N명 중 n명` 같은 delta 를 표시하지 않기**. v2.4 대시보드의 `N CARDS` 표기처럼 카드 수가 기준임을 명시. | T1 완화·T5 방지 |
| **U2** | **최소 모수(k-익명성) 임계치** — 권장 **k=3**: 보이는 카드 `n < 3` 이면 항목별 민감 집계(특히 알레르기 목록·이름)를 카드에서 직접 확인하라는 안내로 대체. `n >= 3` 이어도 특정 항목 `count == 1` 이면 **이름을 붙이지 말고 "1명"으로만** 표시. | 소수 그룹에서 이름+항목 연결 노출 완화(기존 v2.4 대시보드는 항목에 이름을 붙임 — 참석자가 보이는 모임에서는 "본인이 공유한 정보"지만, Stage 4A.2 네트워크 UI 는 더 보수적으로) |
| **U3** | 알레르기 집계는 **공유 동의한 보이는 카드만**(`allergyIncluded`). '비공개'·'없음'·'미입력' 구분 유지. 숨긴 사람을 '비공개 N명'에 더하지 않기. | T4 |
| **U4** | 차단 사실을 암시하는 문구·placeholder 금지 — "차단된 참석자", "숨김", 빈 카드 자리에 물음표 등. 단건 조회 0행은 `not_found`("찾을 수 없어요") 문구. | 정책 5 |
| **U5** | 요약·알레르기 안내 복사 문구(`summaryText`·`allergyNoticeText`)도 보이는 카드 기준 그대로. 인원수(`memberCount`)를 요약 문구에 섞지 않기. | T1 완화 |
| **U6** | 차단·해제·모임 카드 변경 이벤트/포커스 복귀 시 **열려 있는 모임·카드·통계를 즉시 재조회**(캐시 없음). 숨김이 풀리면 즉시 다시 보여야 함. | 일관성·§17 해제 검증 |
| **U7** (선택·정책 논의용) | T1 존재 추론까지 줄이려면 정책 변경이 필요합니다 — 예: 목록에서 `memberCount` 대신 "공개 카드 n장"만 보여주기, 또는 소규모 모임에서 차단 시 인원수 표기 보류. 현재 확정 정책은 "실제 인원수 유지"이므로 **적용하지 않았고** 제안으로만 남깁니다. | 트레이드오프 명시 |

---

## 5. 검증 결과 (2026-12-18, 로컬 PGlite · Chromium · 실제 PostgreSQL)

| 스위트 | 결과 | 비고 |
|---|---|---|
| `tests/sql/run_v3_stage3_tests.py` | **327 / 327** (252 → +75: §17 모임 내 차단 51 · §18 요청 이력 90일 25(마지막 페이지 오류 확인 포함)) | 로그 `/workspace/tmp/s42_stage3.log` |
| `tests/sql/run_v3_sql_tests.py` | **199 / 199** | `/workspace/tmp/s42_v3sql.log` |
| `tests/v3/adapter_browser.py` (Chromium) | **45 / 45** (42 → +3: `blocks.add` `gatheringPolicy` · `gatherings.list` `memberCount`/키 목록 · `gatherings.myCard`) | `/workspace/tmp/s42_adapter.log` |
| `tests/v3/host_bridge_browser.py` (Chromium) | **25 / 25** (`gatheringBlockPolicy='hide_cards'` 갱신) | `/workspace/tmp/s42_host.log` |
| `tests/v3/storage_otp_browser.py` (Chromium) | **20 / 20** | `/workspace/tmp/s42_otp.log` |
| `tests/concurrency/run_v3_concurrency_tests.py` (실제 PostgreSQL) | **55 / 55** (40 → +15: §4 모임 조회↔차단 동시 실행 — 4a in-flight/커밋 뒤 비노출 · 4b 차단↔조회 20회 위반 0 · 4c 양방향 동시 차단) | `/workspace/tmp/s42_conc.log` |
| `tests/sql/run_sql_tests.py` (v2.4 회귀) | **296 / 296** | `/workspace/tmp/s42_v24sql.log` |
| `tests/e2e.py` (v2.4 회귀, app.js 호스트 플래그 변경 뒤) | **370 / 370** | `/workspace/tmp/s42_e2e.log` · `tests/shots/*.png` 재생성분은 커밋 전 되돌림 |

- `node --test tests/v3/adapter.test.mjs` 는 이 작업 환경에 node 가 없어 실행하지 못했습니다(같은 케이스를 Chromium 으로 확인 — 45/45).
- 동시성 §4 검증 요점: (4a) 차단 진행 중(미커밋) 스냅샷에서는 3장이 보이고 **커밋 뒤 새 트랜잭션**에서만 상대 카드가 0행 · (4b) 차단 ↔ 조회 20회에서 커밋 뒤 노출 위반 0 · 오류·교착 0 · (4c) 양방향 동시 차단에서 두 차단 모두 성립하고 서로의 카드 0행 · 멤버 3행·`memberCount=3` 유지.

---

## 6. 실환경(v3 프로젝트) 반영 상태

| 항목 | 상태 |
|---|---|
| `main` · v2.4 운영(`tastecard-seoul`, `yaanoljlvxsynfgqvvjk`) | **변경 없음** |
| `config.js` (`SUPABASE_URL`/`ANON_KEY` 빈 값 · `V3.enabled:false` · `CAPTCHA:null`) | **그대로** |
| `tastecard-seoul-v3` 스키마 재적용 | **미실행**(운영 DB 변경 없음). 반영하려면 `v3/schema_v3.sql` 한 번 더 실행(멱등) → 11d-2 헬퍼 교체+GRANT · `blocks_blocked_idx` · `list_gatherings` · `block_user` 응답 · `prune_private_data` 반영 → `verify.sql` §18·§19 확인 |
| Realtime `cards` 의 차단 행 미전달 | 로컬 검증만(RLS 정책 기준). 실환경에서 차단 직후 상대 클라이언트에 `cards` 이벤트가 오지 않는지 확인 필요 — 오지 않으면 폴링/포커스 재조회(20초)가 기존 안전망 |
| `pg_cron` | 변경 없음(`tc3-prune-private` 이 `follow_request_history_days=90` 을 자동으로 읽음) |

---

## 7. 짚희 Stage 4A.2 체크리스트

1. **`host.flags.gatheringBlockPolicy === 'hide_cards'`** 로 분기 — `'keep'` 문자열 제거. `host.version === '4A.2'`.
2. 모임 목록 `memberCount` 는 **서버 값(실제 인원)을 그대로** 표시 — 차단으로 줄이거나 "차단된 멤버 제외" 같은 계산을 하지 않기.
3. 모임방 카드 목록은 서버가 준 `cards_view`/`cards` 결과를 그대로 그리기 — **차단 상대를 따로 표시·placeholder·"차단됨" 문구로 드러내지 않기**(차단 사실 비공개). 카드가 비면 "아직 공개된 카드가 없어요" 수준의 안내.
4. 단건 조회 0행은 `not_found` 문구(차단 언급 금지 — 없는 카드/삭제된 카드와 같은 응답).
5. 통계(§4): 분모·라벨은 **보이는 카드 기준** · `memberCount` 와 나란히 delta 표기 금지 · k=3 임계치(보이는 카드 < 3 이면 항목별 민감 집계 보류, count==1 이름 비노출) · 알레르기는 공유 동의 카드만(비공개/없음/미입력 구분) · 요약·알레르기 안내 문구에도 인원수 섞지 않기.
6. 차단·해제 이벤트/포커스 복귀 시 열려 있는 모임·카드·통계 **즉시 재조회**(캐시 금지). 해제하면 다시 보여야 함.
7. `blocks.add()` 응답의 `gatheringPolicy:'hide_cards'` · `notified:false` 를 mock 에도 반영하고, mock `gatherings.list` 항목에 카드/숨김 수 필드를 추가하지 않기. mock `blocks.add` 시나리오에서 `memberCount` 불변 테스트 추가.
8. 요청 이력 UI: 종결 요청(승인·거절·취소·만료)은 **90일 보관**되어 목록에 남지만, 종결 요청 DTO 에는 `intro`·임시 공개 값이 없다는 기존 계약 그대로. "거절 후 30일 뒤 재요청 가능" 안내와 "이력 90일 보관" 안내를 혼동하지 않기.
9. 검색·Archive·Following·요청 목록의 기존 차단 규칙(`not_found`/제외)은 변경 없음.

---

## 8. 남은 것 / 미결

- **실환경(v3) 재적용·확인** — 11d-2 헬퍼 교체(GRANT 포함)·`blocks_blocked_idx`·`list_gatherings`·`block_user` 응답·`prune_private_data` 반영과 Realtime `cards` 실환경 확인.
- **v2.4 모임방 헤더 `N명 참여`** — 레거시 v2.4 화면은 `cards.length` 로 계산(차단 시 보이는 카드 수만큼 줄어 보일 수 있음). Stage 4A.2 UI 는 모임 목록의 서버 `memberCount` 를 사용하고, v2.4 화면 문구를 바꿀지는 별도 판단(이번 작업은 v2.4 UI 변경 없음 — e2e 370 유지).
- **k-익명성·이름 비노출(§4 U2)** — `app.js` v2.4 대시보드는 기존대로 항목별 이름을 표시합니다(참석자가 보이는 카드의 주인 이름). Stage 4A.2 네트워크 UI 에서 임계치·이름 비노출을 적용할지는 짚희 UI·제품 결정 사항으로 제안만 정리했습니다.
- **T1 존재 추론(§4 U7)** — "실제 인원수 유지" 정책을 유지하는 한 `memberCount − 보이는 카드 수` 로 차단 존재를 추측할 여지가 남습니다(속성 추론은 불가). 정책을 바꿀 경우에만 추가 완화 가능.
- **CI** — `.github/workflows/ci.yml` 은 여전히 v2.4 3개 스위트만 실행(v3 스위트는 로컬 검증). v3 스위트 추가는 별도 결정.
