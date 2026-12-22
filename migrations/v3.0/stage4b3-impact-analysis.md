# Stage 4B.3 — 명함 컬러 · 모임 명함 컬러 마이그레이션 초안 영향 분석

- 작성: 2026-12-23 (픽희) · 브랜치 `feat/v3.0`
- 초안 SQL: [`stage4b3_theme_color_draft.sql`](stage4b3_theme_color_draft.sql) — **초안입니다. 어떤 Supabase DB에도 실행하지 않았습니다.**
- 대상: v3 전용 프로젝트(`tastecard-seoul-v3`). v2.4 운영 프로젝트(`tastecard-seoul`)·`main` 브랜치 무변경.
- 관련 앱 코드: `v3/theme.js`(해석·대비·localStorage), `v3/store-v3.js`(어댑터 검증·RPC), `v3/mock/memory-adapter.js`(검수용 동일 규칙), `v3/ui/*`(화면).

## 1. 왜 필요한가

Stage 4B.3 디자인은 사용자별 **개인 명함 컬러**(프리셋 9종 + 자유 `#RRGGBB`)와 **모임 명함 컬러**를 도입합니다. 현재 `v3/schema_v3.sql`에는 `profile_cards.theme`(레거시 `'ivory'|'obsidian'`)만 있고, 컬러·모임 컬러·Archive 색 스냅샷을 담을 컬럼·RPC·CHECK 는 없습니다. 이번 단계에서는 **초안만** 만들고, 실환경 적용·검증은 Stage 5(별도 테스트 환경)로 남깁니다.

**서버에 저장하지 않는 것**: 앱 테마(`appTheme`, 8종)는 사용자 자기 화면 전용이며 `localStorage`(`tastecard.v3.appTheme.v1`)에만 둡니다. 어댑터 DTO·RPC 어디에도 싣지 않습니다(다른 사용자에게 전달 금지).

## 2. 변경 목록

| # | 객체 | 종류 | 내용 |
|---|---|---|---|
| 1 | `public.profile_cards.card_color` | 컬럼 + CHECK | `text not null default 'Ivory'`. CHECK: 프리셋 9종 또는 `^#[0-9A-Fa-f]{6}$`. 백필: `theme='obsidian'` → `'Obsidian'`, 그 외 `'Ivory'` |
| 2 | `public.archive_entries.card_color` | 컬럼 + CHECK | 보존 스냅샷 색. `null` 허용(미동의/철회). 보존(`preserved`)이면 값 필수(`archive_entries_color_presence_check`) |
| 3 | `public.gatherings.room_card_color` | 컬럼 + CHECK (v2.4 공용 테이블) | `text not null`(기본값 없음 → BEFORE INSERT 트리거가 채움). 프리셋 9종 또는 `^#[0-9A-Fa-f]{6}$` |
| 4 | `public.tastecard_v3_card_color_ok(text)` | 내부 헬퍼 | 값 검증. PUBLIC/anon/authenticated 실행 회수 |
| 5 | `public.tastecard_v3_gatherings_room_color()` + 트리거 `tastecard_v3_gatherings_room_color_trg` | 트리거 | 모임 INSERT 시 `room_card_color` 가 비어 있으면 `owner_id` 의 현재 `profile_cards.card_color` 를 복사(상속). v2.4 모임 생성 RPC 수정 없이 동작 |
| 6 | `public.tastecard_v3_set_card_color(p_card_color text)` | RPC (신규) | 정식 계정만. 검증·HEX 대문자 정규화 → `profile_cards.card_color` 갱신 → `{ok, cardColor}`. 카드 없으면 `profile_required`, 잘못된 값 `invalid_input`(22023) |
| 7 | `public.tastecard_v3_set_room_card_color(p_gathering uuid, p_room_card_color text)` | RPC (신규) | 정식 계정 + **모임 생성자만**. 검증 → `gatherings.room_card_color` 갱신 → `{ok, gatheringId, roomCardColor}`. 주최자 아님 42501 / `permission_denied` |
| 8 | `public.tastecard_v3_card_json(uuid, boolean)` | 함수 패치 | `cardColor` 를 top-level 과 `card.cardColor` 에 추가(전체·최소 보기 모두) → 내 프로필·상대(팔로워) 조회 응답에 개인 명함 색이 실림 |
| 9 | `public.tastecard_v3_archive_from_relationship(uuid, uuid, text)` | 함수 패치 | 보존 스냅샷 `card jsonb` 에 `cardColor` + `archive_entries.card_color` 컬럼 기록(동의 없음이면 null). 이후 개인 컬러 변경과 무관하게 고정 |
| 10 | `public.tastecard_v3_list_gatherings(int, int)` | 함수 패치 | 항목에 `roomCardColor` 추가 |
| 11 | `tastecard_v3_set_archive_consent` / `tastecard_v3_delete_my_profile` | **문서 메모(수정 필요)** | 동의 철회·명함 삭제 시 `card_color` 도 `null` 로 함께 파기(초안 SQL 하단 `DRAFT NOTE`). 적용 전 실제 함수 본문 확인 필요 |
| 12 | `tastecard_v3_list_archive` / `get_archive` | 변경 불필요(선택) | `card` jsonb 안에 `cardColor` 가 들어가므로 UI(`v3/ui/card-view.js` `colorOf`)가 그대로 읽음. 별도 키가 필요하면 한 줄 추가(초안 메모) |

### 권한
- 신규 RPC 2종: `revoke all ... from public, anon; grant execute ... to authenticated;`
- 패치한 기존 함수(`card_json`, `archive_from_relationship`, `list_gatherings`): v2.4 이벤트 트리거가 `CREATE OR REPLACE` 에서도 authenticated 실행 권한을 회수하므로 초안에서 `GRANT EXECUTE ... TO authenticated` 를 다시 부여합니다(`card_json`·`archive_from_relationship` 은 내부 헬퍼라 회수 유지).
- 내부 헬퍼·트리거 함수는 PUBLIC/anon/authenticated 모두 회수.

## 3. 영향 범위

### 3-1. v2.4 (`main` · 운영 `tastecard-seoul`)
- **DB 변경 없음**: 이 초안은 v3 프로젝트에만 해당합니다. `supabase_schema.sql`·`main` 코드 무변경.
- `public.gatherings` 는 v2.4 와 공유하는 테이블입니다. 추가형 컬럼(`room_card_color`, 기본값 없음 + 트리거가 채움)이라:
  - v2.4 RPC 의 `select * into g from public.gatherings` 는 행 타입에 컬럼이 하나 늘어나는 것이라 그대로 동작합니다(변수 참조만 사용).
  - v2.4 클라이언트(`storage.js` 의 `from('gatherings').select(...)`)는 명시 컬럼을 고르거나 `*` 여도 추가 필드를 무시합니다. UI 변화 없음.
  - v2.4 모임 생성 RPC 는 `room_card_color` 를 넘기지 않지만 BEFORE INSERT 트리거가 채우므로 NOT NULL 위반이 없습니다.
- v3 프로젝트에 적용하더라도 v2.4 코드가 v3 프로젝트를 호출하지 않으므로 v2.4 동작 변화는 없습니다.

### 3-2. v3 스키마·기존 v3 RPC
- `profile_cards` 에 NOT NULL 기본값 컬럼 추가 → 기존 INSERT(없다면 `card_color` 자동 `'Ivory'`).
- `tastecard_v3_card_json` 반환에 `cardColor` 키가 늘어남 → 추가 키이므로 기존 소비자(UI·테스트)는 무시 가능. **기존 SQL 테스트 중 반환 JSON 을 정확 비교하는 케이스가 있으면 기대값 갱신 필요**(Stage 5 적용 시 확인).
- Archive: `card_status='preserved'` 스냅샷에 색이 추가되며, 동의 철회(`revoked`)·명함 삭제(`purged`) 경로에서 `card_color=null` 처리(항목 11)를 빠뜨리면 `archive_entries_color_presence_check` 는 통과하지만 "철회 시 색 파기" 요구가 어긋납니다 → Stage 5 필수 확인 항목.

### 3-3. v3 어댑터 (`v3/store-v3.js`) — 이번 단계에서 반영 완료
- `normalizeCardColor` / `CARD_COLOR_PRESETS` 노출, `profile.setCardColor(color)`, `profile.save` 의 `card.cardColor` 검증(대문자 정규화, 잘못된 값 `invalid_input`), `profile.get().cardColor`, `gatherings.setRoomCardColor(gatheringId, color)`.
- 호출하는 RPC 이름: `tastecard_v3_set_card_color`, `tastecard_v3_set_room_card_color` (초안 SQL과 일치).
- 실제 서버 연결(OTP·멀티유저·Realtime·RLS)은 Stage 5 에서 검증합니다. 이번 단계의 어댑터 테스트는 RPC 인자·검증만 고정합니다.

### 3-4. v3 UI (`v3/ui/*`, `v3/theme.js`)
- DTO 필드: `profile.get().cardColor`(또는 `card.cardColor`), `people.get()`·`following.list` 항목의 `card.cardColor`, `gatherings.list` 항목의 `roomCardColor`, Archive 항목 `card.cardColor`.
- 서버가 아직 컬럼을 주지 않는 경우(현재 미적용 상태)에도 `v3/theme.js` 가 `card.cardColor` → 레거시 `card.theme` → `'Ivory'` 순으로 안전하게 해석합니다.
- 모임 생성 시 `roomCardColor` 가 서버 응답에 없으면 UI 는 기본 `'Ivory'` 로 표시합니다(초안 적용 전까지의 안전 동작).

## 4. 보안·개인정보 검토
- 명함 컬러는 민감정보가 아닌 표현 값(짧은 문자열·CHECK 로 형태 제한). 연락처·알레르기와 분리되어 있고 Archive 에도 색만 보존됩니다.
- HEX 는 정규식 `^#[0-9A-Fa-f]{6}$` 로만 허용 — 임의 문자열·스크립트 주입 불가(CSS 변수에 넣기 전에도 클라이언트가 같은 정규식으로 검증).
- `tastecard_v3_set_room_card_color` 는 모임 생성자만 허용(42501). 다른 모임원이 색을 바꾸지 못합니다.
- 앱 테마는 서버로 보내지 않습니다(내 화면 전용). 따라서 "앱 테마가 팔로워·다른 사용자에게 새는" 경로가 없습니다.
- 새 함수는 모두 `tastecard_v3_` 접두 + `SECURITY DEFINER` + `set search_path = public, pg_temp` — 기존 정책(정책 8)과 같은 패턴입니다.

## 5. 성능·운영
- 단건 UPDATE + 단건 SELECT 수준. 새 인덱스 불필요.
- Realtime: `profile_cards` 는 이미 publication 에 있음. `tastecard_v3_set_card_color` 가 `updated_at` 을 갱신하므로 구독 중인 팔로워 화면이 다시 조회하면 새 색이 보입니다(실환경 동기화는 Stage 5 검증 항목).
- `gatherings.room_card_color` 는 `tastecard_v3_list_gatherings` 응답에만 추가 — 목록 API 호환(추가 키).

## 6. Stage 5 적용 체크리스트 (초안 → 적용 전)
1. 별도 테스트 프로젝트에서 초안 SQL 드라이런(트랜잭션 롤백 포함) — CHECK·백필·트리거·RPC 권한 확인(`stage4b3_theme_color_draft.sql` §5 검증 SQL).
2. `tastecard_v3_set_archive_consent`·`tastecard_v3_delete_my_profile` 에 `card_color = null` 반영 — 초안의 `DRAFT NOTE` 항목.
3. 기존 SQL 테스트(`tests/sql/run_v3_sql_tests.py`·`run_v3_stage3_tests.py`)의 JSON 정확 비교 기대값 갱신.
4. RPC 경유 실환경 테스트: 개인 컬러 변경 → 팔로워 `get_shared_profile` 반영 / 모임 생성 상속·독립 / Archive 스냅샷 불변 / 동의 철회 시 색 파기 / 권한(anon·참여자 차단).
5. Realtime 이벤트 확인(팔로워 화면 갱신).
6. 스키마 멱등 재실행 확인(초안은 `if not exists`/`drop constraint if exists` 기반).
