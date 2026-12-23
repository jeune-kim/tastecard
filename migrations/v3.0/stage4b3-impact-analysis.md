# Stage 4B.3 — 명함 컬러 · 모임 명함 컬러 마이그레이션 초안 영향 분석 (개정 3)

- 작성: 2026-12-23 (픽희) · 개정 2: 2026-12-23 (짚희 독립 리뷰 **P0-01 · P0-02 · P1-1..9** 반영) · **개정 3: 2026-12-23 (짚희 2차 독립 검토 R-01 · R-02 · R-03 반영)** · 브랜치 `feat/v3.0`
- 초안 SQL: [`stage4b3_theme_color_draft.sql`](stage4b3_theme_color_draft.sql) · 롤백: [`stage4b3_theme_color_rollback_draft.sql`](stage4b3_theme_color_rollback_draft.sql)
- **초안입니다. 실제 Supabase DB(`tastecard-seoul`, `tastecard-seoul-v3` 등) 어디에도 실행하지 않았습니다.** 로컬 PGlite · 로컬 PostgreSQL(pgserver) 검증만 했습니다.
- 대상: v3 전용 프로젝트. `main`·`tastecard-preview`·v2.4 운영 `tastecard-seoul`·`supabase_schema.sql`·`v3/schema_v3.sql` 무변경.
- 관련 앱 코드: `v3/theme.js`, `v3/store-v3.js`, `v3/mock/memory-adapter.js`, `v3/app.js`, `v3/ui/*`.
- 검증(개정 3): `tests/sql/run_v3_stage4b3_migration_tests.py`(**116/116** · PGlite) · `tests/concurrency/run_v3_stage4b3_concurrency_tests.py`(**40/40** · 실제 PostgreSQL · 4회 반복) · 어댑터 **58/58** · UI **214/214** · 기존 스위트 전부 통과.

## 0-0. 개정 3 — 2차 독립 검토 R-01 · R-02 · R-03 반영

| 항목 | 결함(2차 검토 지적) | 개정 3 수정 |
|---|---|---|
| **R-01** Archive CHECK 의 SQL NULL 처리 | `archive_entries_card_color_valid_check` 가 `card->>'cardColor' = any(...) or ~ regex` 로만 쓰여, `card->>'cardColor'` 가 **SQL NULL**(키 누락·JSON null·card 가 비객체)이면 비교식이 NULL 이 되고 CHECK 는 NULL 을 통과시켰다. preserved 행이 cardColor 없이도 저장 가능. | CHECK 에 **`(card ->> 'cardColor') is not null`** · **`jsonb_typeof(card) = 'object'`** · **`jsonb_typeof(card -> 'cardColor') = 'string'`** · `(card -> 'cardColor') is not null` 를 명시해 NULL 이 FALSE 로 떨어지게 수정. 백필도 비객체 card 의 preserved 레거시 행을 `not_consented` + payload NULL 로 정리(객체가 아니면 `jsonb_set` 불가). 직접 INSERT/UPDATE 로 15종(키 누락·JSON null·숫자/불리언/배열/객체 타입·잘못된 HEX 4종·card 배열/문자열/숫자/불리언/JSON null)이 모두 23514 로 거부되는지, `not_consented`/`revoked`/`purged` NULL 강제가 유지되는지, 백필·멱등 재실행·롤백 라운드트립까지 PGlite 116 체크로 검증. |
| **R-02** 버전 충돌 검증 `p_expected_version` 필수화 | 두 RPC 가 `p_expected_version` 기본값 NULL 을 “버전 검사 생략”으로 해석해, 생략 시 오래된 클라이언트가 검사 없이 성공(List)할 수 있었다. 어댑터·목업도 expectedVersion 이 없으면 null 을 보냈다. | **적용 방식 최종 결정: `default null` 시그니처는 유지하고, 함수 안에서 `NULL(생략 포함) → 22023 / version_required`, `음수 → 22023 / invalid_input` 로 명시적 오류.** 이유: ① PostgREST named-arg 해석과 Postgres 함수 정체성 시그니처 `(text,integer)`·`(uuid,text,integer)`·기존 GRANT 를 그대로 보존(생략 시 42883 “function does not exist” 대신 명확한 도메인 오류), ② “검사 생략” 경로 완전 차단. `tastecard_v3_set_card_color` · `tastecard_v3_set_my_gathering_card_color` 둘 다 적용. 프런트: `v3/store-v3.js` 가 expectedVersion 이 숫자가 아니면 RPC 전 `version_required`·음수 `invalid_input` 로 거부하고 `p_expected_version` 을 항상 숫자로 전송, `v3/mock/memory-adapter.js` 도 동일, `v3/app.js`·`v3/ui/room-view.js` 모든 호출부가 숫자 expectedVersion 만 전달. |
| **R-03** 모임 상태 경쟁 조건 · 잠금 순서 통일 | `tastecard_v3_set_my_gathering_card_color` 가 gatherings·gathering_members 를 잠그지 않고 읽은 뒤 cards 만 FOR UPDATE 했다. 종료(tastecard_close_gathering)·만료 등 권한 상실 트랜잭션이 먼저 커밋돼도, 그 전에 읽은 상태로 색 변경이 뒤늦게 성공(역순 커밋)할 수 있었다. 강제퇴장·탈퇴는 카드를 먼저 지워 문서화된 잠금 순서(gatherings → gathering_members → cards/민감정보)와 달랐다. | **잠금 순서를 v2.4 모임 관리 RPC 와 동일하게 통일: `gatherings(FOR UPDATE) → gathering_members(FOR UPDATE) → cards(FOR UPDATE)`** — 상태·만료·멤버십·카드 검사는 모두 잠금 뒤. `tastecard_kick_member`·`tastecard_leave_gathering` 도 멤버십 행을 카드보다 먼저 FOR UPDATE 로 잠그도록 패치(동작·반환 불변, 롤백은 원래 정의 복원). 종료·삭제·강제퇴장·탈퇴·만료 5종 × (무작위 3회 + 카드 행 잠금 blocker 직렬화 1회) 실제 로컬 PostgreSQL 경쟁 검증: **교착 0 · 잠금 타임아웃 0 · 권한 우회 0**(권한 상실 커밋 뒤 색 변경 성공 0), 권한 상실 확정 뒤 재시도는 모두 거부 · 카드 불변, 4회 반복 통과. |

## 0. 개정 요약 (이전 초안 → 개정 2)

| 이전 초안(폐기) | 개정 2 (채택) | 이유 |
|---|---|---|
| `gatherings.room_card_color` + 모임 생성 상속 트리거 + 주최자 전용 `tastecard_v3_set_room_card_color` | **`public.cards.card_color` (참석자 개별 모임 명함 행)** + 카드 INSERT 시 주인 개인 컬러 상속 트리거 + 누구나 자기 카드만 `tastecard_v3_set_my_gathering_card_color` | 승인 정책은 "참석자 각자의 모임 명함이 자기 색을 갖고, 호스트도 남의 색을 못 바꾼다". 모임 단위 공용 색은 호스트만 바꾸는 구조라 정책 위반. 익명 게스트도 자기 색을 바꿀 수 있어야 함(`require_uid`). |
| `archive_entries.card_color` 컬럼(이중 저장) | **`archive_entries.card` jsonb 안의 `cardColor` 하나만(단일 출처)** + CHECK 2개 | 색은 조회·인덱스에 쓰지 않는 표현 값. 파기 시 `card = null` 한 번으로 payload 와 색이 원자적으로 함께 사라져 동기화 버그 없음. |
| `card_json(p_full)` 이 최소 보기·전체 보기 모두에 `cardColor` | **`p_full=true` 에만 `cardColor`** | P1-1: 최소 공개 프로필(minimal·request_stage·이름 검색·차단)에는 색을 싣지 않음. 승인된 팔로워(following)에게만. |
| `set_card_color` 단건 인자 · 버전 없음 · 반환 DTO 불일치 | **`p_expected_version` 낙관적 동시성 · `profile_cards.version`/`cards.card_color_version` +1 · `save_profile_card` 와 같은 DTO(`card_json` + `ok`,`created`)** | P1-2/P1-3. |
| `set_archive_consent`/`delete_my_profile` 은 `DRAFT NOTE` 만 | **실제 함수 본문을 초안에서 패치** + 파기 CHECK 강제 | P0-02: 동의 철회·명함 삭제·차단 3경로 모두 `card`·`cardColor` NULL/행 삭제 보장. |
| (경쟁 없음) | **`unfollow`·`remove_follower` 잠금 순서 패치**: 쌍 잠금 → **명함 주인 잠금** → follows 행 삭제 | P0-02 동시성 검증에서 `delete_my_profile`(주인 잠금 → follows 삭제)와 진짜 동시 실행 시 교착(advisory lock ↔ follows 행 잠금)이 나고, 교착으로 삭제가 롤백되면 preserved 스냅샷이 남는 것을 발견 → 잠금 순서를 Stage 3.1 규칙에 맞춰 고정. 회귀 0회(로컬 PostgreSQL 12+6회). |

## 1. 변경 목록 (최종)

| # | 객체 | 종류 | 내용 |
|---|---|---|---|
| 0 | 이전 초안 잔재 정리 | 멱등 DROP | `gatherings.room_card_color` 컬럼, 트리거 `tastecard_v3_gatherings_room_color_trg`, 함수 `tastecard_v3_gatherings_room_color()`, `tastecard_v3_set_room_card_color(uuid,text)`, `tastecard_v3_card_color_ok(text)`, `archive_entries.card_color`(롤백에서 정리) — 이전 초안은 어떤 DB에도 적용된 적 없음 |
| 1 | `public.tastecard_v3_normalize_card_color(text)` | 내부 헬퍼(SQL · IMMUTABLE · SECURITY DEFINER · search_path) | 프리셋 9종(대소문자·공백·`_`·`-` 무시 → 정규 이름) 또는 `^#[0-9A-Fa-f]{6}$` → 대문자 `#RRGGBB`, 그 외 `null`. PUBLIC/anon/authenticated 실행 회수 |
| 2 | `public.profile_cards.card_color` | 컬럼 + CHECK | 백필(`theme='obsidian'`→`Obsidian`, 그 외 `Ivory`, 소문자 HEX 대문자화) → `default 'Ivory'` · `not null` · `profile_cards_card_color_check` |
| 3 | `public.cards.card_color` · `cards.card_color_version` | 컬럼 + CHECK (v2.4 공용 `cards` 테이블 · 행 단위 소유) | `card_color` 는 기본값 **없이** 추가 후 백필(주인 `profile_cards.card_color`, 프로필 없으면 `Ivory`) → `not null` · `cards_card_color_check`. `card_color_version int not null default 1` + `>= 1` CHECK. 참석자별 1행(`gathering_id`,`owner_id`)이므로 모임 명함 색 소유권의 단일 위치 |
| 4 | `public.tastecard_v3_cards_card_color_default()` + 트리거 `tastecard_v3_cards_card_color_trg` (BEFORE INSERT ON `cards`) | 트리거 | 새 카드 INSERT 시 `card_color` 가 NULL 이면 그 주인(`owner_id`)의 현재 `profile_cards.card_color`, 프로필이 없으면 `Ivory`. UPDATE 는 건드리지 않음(개인 컬러·다른 모임과 100% 독립). v2.4 `tastecard_save_card` 의 `ON CONFLICT DO UPDATE` 는 컬러를 덮지 않음 |
| 5 | `public.tastecard_v3_set_card_color(p_card_color text, p_expected_version int default null)` | RPC (신규 · authenticated) | 정식 계정(`require_permanent`). **R-02: `p_expected_version` 필수 — NULL/생략 → `22023 version_required`, 음수 → `22023 invalid_input`**(시그니처 `default null` 은 유지하되 검사 생략 경로 없음). 잘못된 값 `22023 invalid_input`. 프로필 없으면 `P0001 profile_required`. 기대 버전 불일치 → `{ok:false, hint:'version_conflict', serverVersion, serverCard}`. 성공 시 색 갱신 · `version+1` → **`card_json(uid,true) || {ok:true, created:false}`** (save 와 동일 DTO) |
| 6 | `public.tastecard_v3_set_my_gathering_card_color(p_gathering uuid, p_card_color text, p_expected_version int default null)` | RPC (신규 · authenticated) | **`require_uid()` — 익명 게스트 포함**(정식 v3 계정 요구 없음). **R-02: `p_expected_version` 필수(NULL/생략 → `22023 version_required`, 음수 → `invalid_input`). R-03: 잠금 순서 `gatherings(FOR UPDATE) → gathering_members(FOR UPDATE) → cards(FOR UPDATE)` —모든 검사는 잠금 뒤.** 모임 존재 → 멤버십(42501 `not_member`) → `status='active'`/`expires_at>now()` → **`cards.owner_id = auth.uid()` 인 자기 행만 `FOR UPDATE`** → 버전 확인·+1. 대상 사용자/카드 인자가 아예 없음. 반환 `{ok:true, gatheringId, cardColor, version}` / 충돌 `{ok:false, hint:'version_conflict', serverVersion, serverCardColor}` |
| 6b | `public.tastecard_kick_member(uuid, uuid)` · `public.tastecard_leave_gathering(uuid)` | 함수 패치(R-03 · v2.4 공용) | 잠금 순서 통일: 강제퇴장·자발적 탈퇴에서 **멤버십 행을 카드/민감정보보다 먼저 FOR UPDATE** 로 잠급니다(대상 존재 검사를 `select … for update` 로). 동작·반환 값·오류 코드·문구는 기존과 동일. 롤백 스크립트가 `supabase_schema.sql` 원래 정의로 복원. |
| 7 | `public.tastecard_v3_card_json(uuid, boolean)` | 함수 패치 | `p_full=true` 에만 최상위 `cardColor`·`card.cardColor` 추가. `p_full=false`(최소)에는 키 없음 |
| 8 | `public.tastecard_v3_save_profile_card(...)` | 함수 패치 | `p_card->'cardColor'` 검증·정규화(없음/null=변경 없음, `''`·숫자·잘못된 값=`invalid_input`), `card_color = coalesce(v_color, 기존)` · 성공 시 `version+1` · 반환 DTO 동일 |
| 9 | `public.tastecard_v3_get_my_profile()` | 함수 패치 | 최상위·`card.cardColor`·`version` 포함 |
| 10 | `public.tastecard_v3_get_shared_profile(uuid)` | 함수 패치 | following 뷰에만 `cardColor`·`card.cardColor`. minimal·request_stage(pending_out/in) 뷰는 키 자체 없음(P1-1) |
| 11 | `public.tastecard_v3_list_following(...)` | 함수 패치 | 승인된 팔로워 항목 `card.cardColor` |
| 12 | `public.tastecard_v3_get_my_gathering_card(uuid)` | 함수 패치 | `require_uid()` 로 완화(익명 게스트 자기 카드 열람), `cardColor`·`version`(=card_color_version) 반환 |
| 13 | `public.tastecard_v3_list_gatherings(integer, integer)` | 함수 패치 | 항목에 호출자 자신의 `myCardColor`·`myCardColorVersion` 추가. `roomCardColor` 없음 |
| 14 | `public.tastecard_v3_archive_from_relationship(uuid, uuid, text)` | 함수 패치 | 보존 스냅샷 `card jsonb` 에 `cardColor` 고정(단일 출처). 비동의·카드 없음은 `card=null`·`not_consented`. `lock_archive_subject` 유지 |
| 15 | `public.tastecard_v3_set_archive_consent(boolean, text)` | 함수 패치 | 철회 시 `card=null` · `handle/name/card_updated_at=null` · `card_status='revoked'` (`lock_archive_subject` 유지) |
| 16 | `public.tastecard_v3_delete_my_profile(boolean)` | 함수 패치 | 내 명함 스냅샷 `card=null` · `card_status='purged'` (`lock_archive_subject` 유지) |
| 17 | `public.tastecard_v3_unfollow(uuid)` · `public.tastecard_v3_remove_follower(uuid)` | 함수 패치 | 잠금 순서: 쌍 잠금 → **명함 주인 잠금(`lock_archive_subject`)** → follows 행 삭제. (명함 삭제와의 교착 방지 · P0-02) |
| 18 | `public.cards_view` | 뷰 패치 | `security_invoker=true` 유지, 끝에 `c.card_color` 추가. `grant select` authenticated |
| 19 | `archive_entries_card_color_valid_check` | CHECK | **(R-01 개정)** `card_status='preserved'` 이면 `card is not null` · `jsonb_typeof(card)='object'` · `(card->'cardColor') is not null` · `jsonb_typeof(card->'cardColor')='string'` · `(card->>'cardColor') is not null` · 그리고 그 값이 프리셋 9종 또는 `^#[0-9A-Fa-f]{6}$` — SQL NULL 이 CHECK 를 통과하는 구멍을 명시적으로 막음 |
| 20 | `archive_entries_purged_payload_check` | CHECK | `card_status <> 'preserved'` 이면 `card`·`handle`·`name_ko`·`name_en`·`card_updated_at` 모두 NULL |
| 21 | 직접 테이블 쓰기 차단 | 권한 | `cards`·`profile_cards`·`archive_entries` · `cards_view`: `revoke all from anon, authenticated; grant select to authenticated` (컬러 변경은 RPC 로만) |

### Archive 단일 출처 결정 (P0-02)
- **결정: `archive_entries.card` jsonb 안의 `cardColor` 하나만 둔다. 별도 `card_color` 컬럼 없음.**
- 근거:
  1. 색은 필터·정렬·인덱스에 쓰지 않는 표현 값 → 컬럼·인덱스 이점 없음.
  2. `card` jsonb 와 별도 컬럼 이중 저장은 파기·갱신 시 어긋날 수 있음.
  3. 파기 = `card = null` 한 번으로 payload 와 색이 원자적으로 함께 사라짐.
  4. UI(`v3/ui/card-view.js` `colorOf`)는 이미 `card.cardColor` 를 읽음 — 변경 없음.
- CHECK 2개로 "보존(preserved)만 payload·유효한 색을 가질 수 있고, not_consented/revoked/purged 는 이름·핸들까지 모두 NULL" 을 DB 가 강제.

### 권한 · 보안 (P1-6)
- 신규·패치 모든 함수: `SECURITY DEFINER` + `SET search_path = public, pg_temp` (v2.4 이벤트 트리거 `tastecard_protect_new_functions_trg` 가 CREATE/ALTER FUNCTION 후 기본 실행 권한을 회수하므로 초안에서 **명시적으로** 재부여).
- 공개 RPC(authenticated 만, **anon 불가**): `set_card_color`, `set_my_gathering_card_color`, `save_profile_card`, `get_my_profile`, `get_shared_profile`, `get_my_gathering_card`, `list_following`, `list_gatherings`, `set_archive_consent`, `delete_my_profile`, `unfollow`, `remove_follower`.
- 내부 전용(전부 회수): `card_json`, `archive_from_relationship`, `normalize_card_color`, `cards_card_color_default`.
- 익명 게스트 정책: 익명 세션도 `authenticated` 역할 → `set_my_gathering_card_color`/`get_my_gathering_card` 는 `auth.uid()` 와 `gathering_members`·`cards.owner_id` 로 소유·멤버십을 확인하므로 **정식 v3 계정 없이도 자기 모임 명함 색만** 바꿀 수 있음. 다른 사람 행은 인자·권한 어디로도 닿지 않음.

## 2. 영향 범위

### 2-1. v2.4 (`main` · 운영 `tastecard-seoul`) — 무변경
- `supabase_schema.sql`·v2.4 클라이언트 미수정. 이 초안은 v3 프로젝트에만 해당.
- `public.cards` 는 v2.4 공용 테이블. 추가형 컬럼(`card_color`·`card_color_version`) + BEFORE INSERT 트리거뿐:
  - v2.4 `tastecard_save_card` INSERT 는 `card_color` 를 넘기지 않아도 트리거가 주인 컬러로 채움 → NOT NULL 위반 없음.
  - `ON CONFLICT DO UPDATE` 는 `card_color` 를 건드리지 않아 사용자가 바꾼 모임 색이 저장 시 초기화되지 않음.
  - v2.4 조회(`select c.*` / 명시 컬럼)는 추가 필드를 무시. v2.4 클라이언트 화면 변화 없음. v3 프로젝트를 v2.4 앱이 호출하지도 않음.

### 2-2. v3 스키마·기존 v3 RPC
- `profile_cards.card_color not null default 'Ivory'` → 기존 INSERT 경로 안전.
- `cards.card_color` 는 백필 후 not null · 트리거가 신규 INSERT 채움.
- `tastecard_v3_list_gatherings` 항목에 `myCardColor`·`myCardColorVersion` 키 추가 → **기존 SQL 테스트 1건의 정확 키 집합 기대값이 genuinely 바뀜**(`run_v3_stage3_tests.py` "17 모임 목록 DTO…" — 9키 → 11키). 그 외 v3 SQL 스위트는 기대값 변경 없음(§6-1 참고).
- `get_my_profile`·`get_shared_profile(following)` 에 `cardColor` 추가 — 추가 키라 기존 소비자 무시 가능. 최소 뷰(minimal/request_stage/검색/차단)는 변화 없음.
- `tastecard_v3_get_my_gathering_card` 가 `require_permanent` → `require_uid` 로 완화(익명 자기 카드 허용). v3 정식 사용자 동작 동일 + `cardColor`·`version` 추가.

### 2-3. v3 어댑터 (`v3/store-v3.js`) — 반영 완료
- `profile.setCardColor(color, opt)` → RPC `tastecard_v3_set_card_color` `{p_card_color, p_expected_version}` · `profile.save` 의 `card.cardColor` 와 같은 검증(프리셋/HEX만, `''`·비문자열도 `invalid_input`; null/absent 는 변경 없음) · 같은 정규화(`normalizeCardColor`).
- **R-02**: `opt.expectedVersion` 은 **필수 숫자(0 이상)** — 없거나 null·숫자가 아니면 RPC 를 호출하지 않고 `version_required`, 음수는 `invalid_input` 으로 거절합니다(어댑터 `KNOWN_CODES.version_required` 추가). 호출 시 `p_expected_version` 을 항상 숫자로 전송합니다.
- `gatherings.setMyCardColor(gatheringId, color, opt)` → RPC `tastecard_v3_set_my_gathering_card_color` `{p_gathering, p_card_color, p_expected_version}` · `expectedVersion` 필수 규칙 동일. **`setRoomCardColor` 제거**.
- `gatherings.list` 각 항목 `myCardColor`·`myCardColorVersion` 보장(없으면 null). `gatherings.myCard` `cardColor`·`version` 정규화. `unwrap` 의 `version_conflict` details 에 `serverCard`·`serverVersion`·`serverCardColor`.

### 2-4. v3 UI (`v3/ui/*`, `v3/theme.js`, `v3/app.js`) — 반영 완료
- `room`/`roomPerson`: 호스트 전용 "모임 명함 색" 컨트롤 제거. **모든 참석자(호스트·게스트)가 각자 자기 모임 명함 색**을 9종 프리셋 + `input[type=color]` + HEX 입력(`#roomCustomHex`·`#roomCustomHexApply`)으로 편집 (`data-action="my-room-color"`). `내 모임 명함 색: X` / `Custom (#RRGGBB)` · 프리셋 ✓ 해제 · 잘못된 HEX 오류 문구. `roomPerson` 자기 카드에서도 같은 편집기, 다른 사람 카드에는 안내문만.
- **R-02**: `v3/ui/room-view.js` · `v3/app.js` 의 모든 모임 색 저장 호출은 `cardColorVersion`/`myCardColorVersion` 이 숫자일 때만 호출하고 숫자를 그대로 `expectedVersion` 으로 넘깁니다(캐시 복원 hydrate 포함). `navigation-shell` 은 `prof.version`, `roomPerson` 은 `selfVisible.cardColorVersion` 을 숫자로 전달.
- `integration-settings`: 내 모임 목록 칩이 `myCardColor` 사용(`내 모임 명함 색 · X`).
- `theme.js`: `roomCardColor` 캐시 키를 **모임×사용자**(`userId::gatheringId`)로 변경.
- `app.js`: `isMock` 판별(`db.__mock === true`). **로컬 캐시 복원(hydrate)은 목업에서만** — 실제 서버 어댑터에서는 서버 DTO 가 단일 출처(P1-4). `host.flags.cardColorSource = 'mock-local-cache' | 'server'`. 앱 테마(`appTheme`)는 서버 모드에서도 항상 로컬(`localStorage`)만(P1-5).
- `navigation-shell`: 테마 컬러 저장 시 `expectedVersion: prof.version` 전달 · `version_conflict` 는 새로고침 + 안내. 공유 미리보기에 **자유 입력란 민감정보 주의 문구**(`data-share-free-text-notice`): Dining Note·Likes·Avoid 등 자유 입력에 연락처·알레르기를 직접 적으면 PNG 에 그대로 보일 수 있음(P1-8). 알레르기·연락처 필드는 계속 기본 제외.
- `mock/memory-adapter.js`: 참석자별 모임 카드 기록(`g.cards[memberId]`) · 개인/모임 컬러 `version` · `demoRoom.setMyCardColor` · `profile.deleteAll` · Archive 스냅샷 `card.cardColor` 단일 출처 · `__mock: true`. **R-02: `setCardColor`·`setMyCardColor` 모두 `expectedVersion` 필수 — 없으면/null → `version_required`, 음수 → `invalid_input`, 불일치 → `version_conflict` · DB 불변.**

## 3. 보안·개인정보 검토
- 컬러 값은 CHECK + RPC 정규화로 형태 고정 — 임의 문자열·스크립트 주입 불가.
- **누구도 다른 참석자의 모임 명함 색을 바꿀 수 없음**: RPC 인자에 대상이 없고 `cards.owner_id = auth.uid()` 행만 UPDATE. 호스트도 예외 없음. `cards` 직접 UPDATE 는 authenticated 권한 자체가 없음(테스트 M5-12..14, R4-6).
- **최소 공개 프로필(P1-1)**: `card_json(false)`·minimal·request_stage·이름 검색·차단 응답에 `cardColor` 문자열 자체가 없음(테스트 M4-1..8).
- **Archive CHECK NULL 차단(R-01)**: 보존(preserved)만 payload·색을 가질 수 있고, 그 cardColor 는 **반드시 존재하는 문자열 타입**이며 프리셋/6자리 HEX 여야 함 — 키 누락·JSON null·숫자/불리언/배열/객체·비객체 card 모두 직접 INSERT/UPDATE 에서 23514 로 거부(테스트 M9-1..9) · 3경로 파기 시 `card`·`cardColor` 함께 NULL/행 삭제(테스트 M6-1..11, N1..N4, R1/R2).
- **버전 필수(R-02)**: 버전 없는 낙관적 동시성 호출은 서버·어댑터·목업 모두 거절 — 오래된 클라이언트가 검사 없이 명함 색을 덮어쓸 수 없음(테스트 M10-1..13, R5-1..3, adapter R-02, J26).
- **모임 상태 경쟁(R-03)**: 잠금 순서 `gatherings → gathering_members → cards` 로 종료·삭제·강제퇴장·탈퇴·만료와 직렬화 — 권한 상실이 먼저 커밋되면 명함 컬러 변경은 절대 성공하지 않음 · 교착 0 · 권한 우회 0(테스트 R6-*).
- 앱 테마는 서버로 전송하지 않음(P1-5).
- 실명·실제 개인정보 없음(가상 사용자·`example.invalid`·가상 UUID만).

## 4. 성능·운영
- 단건 UPDATE/SELECT + 행 잠금(FOR UPDATE). 새 인덱스 불필요(기존 `cards` PK/unique `(gathering_id, owner_id)` 사용).
- **잠금 순서(R-03)**: 모임 명함 컬러 변경 · 강제퇴장 · 탈퇴 · 저장 · 동의는 모두 `gatherings(FOR UPDATE) → gathering_members(FOR UPDATE) → cards/민감정보` 순서 — 모임 단위로 직렬화되어 교착이 없습니다. 한 모임의 행 잠금 범위는 같은 사용자들 동시 편집 하나만 줄 세우고 다른 모임은 막지 않습니다.
- Realtime: `profile_cards`·`cards` 는 기존 publication. `updated_at` 갱신으로 구독측 재조회 시 새 색 반영 가능 — 실환경 확인은 Stage 5(멀티유저·cross-device, DELETE 이벤트 노출 주의 포함).
- 마이그레이션은 단일 트랜잭션 실행 가능(BEGIN→draft→ROLLBACK 검증) · 멱등 재실행 성공 · 롤백 스크립트로 적용 전 스키마 지문(컬럼·제약·트리거·뷰·전 함수 정의 해시·권한) 완전 일치 확인(패치 함수 14개 = v3 12 + v2.4 2 원복).

## 5. Stage 5 적용 체크리스트
1. 별도 **테스트** 프로젝트에서 `stage4b3_theme_color_draft.sql` 적용 전 스냅샷 → 트랜잭션 드라이런 → 적용 → 검증 SQL(초안 §10) → 멱등 재실행 → 롤백 라운드트립.
2. **실제 실환경 멀티유저 검증**(OTP 6자리 실메일 · 익명 게스트 모임 참여 · 참석자별 모임 명함 색 · RLS/ownership · Realtime · cross-device · iOS/iPadOS Safari) — 상세: [`v3/docs/STAGE5-PREPARATION.md`](../../v3/docs/STAGE5-PREPARATION.md).
3. v3 CI 자동화 제안: [`v3/docs/V3-CI-PLAN.md`](../../v3/docs/V3-CI-PLAN.md) (`.github/workflows/ci.yml` 은 이번 범위에서 수정하지 않음).
4. 구 v2.4 프로젝트·`main`·`tastecard-preview` 무변경 확인.
