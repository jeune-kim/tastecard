# TasteCard — PRIVATE PALATE

취향을 한 장의 명함으로 만들고, 모임방 링크 하나로 참석자들의 취향을 실시간 통계로 모으는 독립 웹앱입니다.
회원가입도, 앱 설치도, 로그인 화면도 없습니다.

- **① 15초 명함** — 체크 몇 번으로 취향 명함을 만들고 고해상도 PNG로 저장 (카톡 전송용)
- **② 모임방 & 초대 링크** — 모임방을 열면 고유 링크와 QR이 생성. 받은 사람은 링크만으로 참여
- **③ 실시간 취향 대시보드** — 좋아하는 음식 TOP, 피해야 할 요소, **알레르기(별도 집계)**, **주류 취향**, 선호 지역, 공통 관심사, 참석자 카드 갤러리

디자인은 모노크롬·럭셔리 인쇄 명함 무드입니다. `퓨어 화이트(#FFFFFF / #111111)`와 `매트 블랙(#181817 / #F4F1EA)` 두 가지 카드 테마, 사이트 전체의 라이트/다크 전환을 지원합니다.

---

## v2 에서 달라진 것

| | v1 | v2 |
|---|---|---|
| 사용자 식별 | 브라우저가 만든 `client_id` (공개 SELECT로 노출) | **익명 Supabase 세션** — 서버가 `auth.uid()` 로 검증 |
| 모임방 열람 | 링크를 아는 누구나 (`SELECT` 전체 공개) | **초대 토큰으로 입장한 멤버만** (`gathering_members` + RLS) |
| 쓰기 | 테이블 직접 `INSERT` · RPC 혼용(fallback) | **SECURITY DEFINER RPC 전용** (`authenticated` 에게만 EXECUTE) |
| 입력 항목 | 5개 | **7개** — Likes · Avoid · **Drink Preference** · **Allergy** · Dining Note · Into · Regions |
| 명함 구획 | 4개 | **5개** — `LIKES` `AVOID` `DINING NOTE` `INTO` `REGIONS` |
| 스팸 방지 | 없음 | 개설 5개/24h · 카드 저장 10회/분 · 정원 30명 · 길이/용량 제한 |
| 모임 관리 | 없음 | 방장 **종료(closed)** · **삭제**, 30일 만료 + 7일 뒤 자동 정리 |

### v2.1 — 보안 · 운영 안정성 (v2 → v2.1)

| 항목 | v2 | v2.1 |
|---|---|---|
| v1 잔재 | 함수는 남아 있을 수 있음 | **v1 `SECURITY DEFINER` RPC · `client_id` 컬럼 명시적 제거** (v1 서명 호출은 `42883`) |
| 민감정보 저장 | `cards.contact` · `cards.allergies` | **`card_private` 분리 저장** + RLS(주인/동의한 멤버만). Realtime 으로도 새지 않음 |
| 카드 저장 동의 | 클라이언트 체크만 | **서버가 `p_consent=true` 강제** — 방장도 자동 동의 없음, 첫 저장 때 동의 |
| 동의 철회 | 없음 | **`tastecard_revoke_consent`** — 데이터는 남기고 상대에게만 빈 값 |
| 알레르기 모순 | 조용히 항목 삭제 | **확인 후에만 삭제**, 서버는 `22023` 으로 거부(유실 방지) |
| '술 안 마심' + 논알코올 | 논알코올도 잠김 | **논알코올 계열은 그대로 선택 가능** |
| 정원 경쟁 | count 후 insert | **`gatherings … FOR UPDATE`** 로 직렬화, `closed` 는 즉시 거부 |
| Rate Limit | count 후 insert | **`pg_advisory_xact_lock(hashtextextended(user:action))`** 로 원자화 |
| 멀티 탭 익명 로그인 | 중복 로그인 가능 | **localStorage 뮤텍스 + 기존 세션 우선 확인** |
| SDK | `@2`(최신) | **`@2.48.1` 고정** |
| 초대/멤버 | 없음 | **토큰 재발급 · 참석자 내보내기 · 본인 탈퇴** |
| 만료 정리 | authenticated 도 실행 | **`service_role` 전용** |
| 공유 링크·텍스트·PNG | 연락처·알레르기 포함 | **기본 제외**, 공유 모달에서 선택 포함. “Base64 는 암호화가 아님” 안내 |

### v2.2 — 강제 퇴장은 영구 차단 (v2.1 → v2.2)

| 항목 | v2.1 | v2.2 |
|---|---|---|
| 참석자 내보내기 | 카드 삭제 + 멤버 제거 | **영구 차단** — `gathering_bans` 에 (모임방, 사용자) 등록 |
| 재입장 | 새 초대 링크를 받으면 다시 들어올 수 있었음 | **차단된 사람은 토큰이 재발급되어도 입장 불가** (`42501` / `member_banned`) |
| 차단 확인 시점 | — | **토큰·정원 검사보다 먼저** 서버가 확인 (입장 RPC) |
| 강제 퇴장의 원자성 | 카드 삭제 + 멤버 제거 | 한 트랜잭션에 **차단 등록 + 카드·`card_private` 삭제 + 멤버 제거** (일부만 반영되는 상태 없음) |
| 동시 요청 | — | 강제 퇴장도 모임방 행을 **`FOR UPDATE`** 로 잠가 입장과 직렬화 (차단 우회 불가) |
| 자발적 탈퇴 | 카드 삭제 + 멤버 제거 | 그대로 — **차단을 만들지 않으므로** 초대 링크로 다시 들어올 수 있음 |
| 차단 해제 | 없음 | **`tastecard_unban_member`** (방장 전용) — 해제하면 다시 입장 가능 |
| 차단 목록 | 없음 | **방장 화면의 “차단된 참석자” 섹션** — ID 축약·차단 시각·[차단 해제]. 일반 참석자 UI 는 그대로 |
| 차단 목록 권한 | 없음 | `RLS` — `tastecard_is_host` 만 SELECT/DELETE (일반 멤버·비멤버는 0행) |
| 모임 삭제 | 카드·멤버·민감정보 삭제 | **차단 기록도 cascade 로 함께 삭제** |

### 입력 7항목 → 명함 5구획

| 입력 | 명함 표기 |
|---|---|
| Likes | `LIKES` — 값 아래에 **와인잔 아이콘 + 주류 취향** (없으면 생략) |
| Avoid | `AVOID` — 값 아래에 **`ALLERGY` 라벨 + 알레르기** (없으면 생략) |
| Drink Preference | LIKES 아래 줄. `술을 마시지 않아요` 면 **무알코올** 로 표기 |
| Allergy | AVOID 아래 줄. `알레르기 없음` 은 **`allergy (none)`**, 미입력은 **줄 자체를 생략** |
| Dining Note | `DINING NOTE` (미입력이면 생략) |
| Into | `LATELY, I'M INTO…` (미입력이면 생략) |
| Regions | `REGIONS` (미입력이면 생략) |

주류와 알레르기는 **입력 단계에서 모순이 생기지 않게** 서로 잠급니다.
`술을 마시지 않아요` 를 켜면 주류 선택이 자동 해제·비활성되고, 주류를 고르면 토글이 꺼집니다. 알레르기도 같은 방식이며, **`알레르기 없음` 과 미입력은 서버에도 다른 값으로 저장**됩니다.

---

## 파일 구조

```
tastecard-web/
├── index.html            # 화면 마크업 (홈 · 카드 만들기 · 내 카드 · 모임방 · 공유 카드)
├── styles.css            # 디자인 시스템 (반응형, 모바일 퍼스트)
├── app.js                # 라우팅 · 카드 렌더링 · 통계 · PNG 내보내기
├── storage.js            # 저장소 추상화 (localStorage 데모 ↔ Supabase 익명 인증 + RPC)
├── config.js             # Supabase 키 · 도시명 · 예시 카드 설정
├── supabase_schema.sql   # 테이블 · RLS · RPC · Rate Limit · Realtime (v2.2)
├── vendor/qrcode.js      # QR 코드 생성 (qrcode-generator 1.4.4, MIT)
├── preview/              # 디자인 미리보기 스크린샷 (배포와 무관)
├── tests/
│   ├── e2e.py            # 브라우저 E2E (Playwright · Chromium)
│   ├── previews.py       # preview/*.png 재생성
│   ├── smoke.py
│   └── sql/
│       ├── harness.html  # PGlite(실제 PostgreSQL WASM) 하네스
│       └── run_sql_tests.py
└── README.md
```

빌드 도구가 없습니다. 정적 파일 그대로 어디에나 올릴 수 있습니다.

### 미리보기

| 화면 | 파일 |
|---|---|
| 홈 (라이트) | `preview/home-desktop.png` |
| 홈 (매트 블랙) | `preview/home-dark.png` |
| 카드 만들기 (7항목 폼) | `preview/build-desktop.png` |
| 완성된 내 카드 | `preview/my-card-desktop.png` |
| 모임방 (초대 링크 · 방장 관리) | `preview/gathering-desktop.png` |
| 방장 참석자 관리 · 차단된 참석자 (v2.2) | `preview/gathering-bans.png` |
| 취향 대시보드 (주류 · 알레르기 분리) | `preview/dashboard-desktop.png` |
| 초대 QR | `preview/gathering-qr.png` |
| 공유 카드 | `preview/shared-card.png` |
| 모바일 홈 | `preview/mobile-home.png` |
| 모바일 모임방 | `preview/mobile-gathering.png` |
| 모바일 참여 폼 | `preview/mobile-join.png` |
| 내보낸 명함 PNG (앞+뒤) | `preview/card-png-ivory-export.png` |

---

## 로컬에서 실행

```bash
cd tastecard-web
python3 -m http.server 8000
# 브라우저에서 http://localhost:8000
```

`file://` 로도 동작하지만 클립보드·다운로드가 제한되므로 로컬 서버를 권장합니다.

### 두 가지 모드

| 모드 | 조건 | 사용자 식별 | 데이터 저장 | 실시간 |
|---|---|---|---|---|
| **LOCAL DEMO** | `config.js` 의 Supabase 값이 비어 있음 | 탭마다 발급되는 `client_id` (sessionStorage) | 이 브라우저의 `localStorage` | 같은 브라우저의 탭끼리 |
| **SUPABASE LIVE** | URL과 anon key를 채움 | `auth.signInAnonymously()` 로 만든 익명 JWT | Supabase Postgres (RLS) | Supabase Realtime |

데모 모드도 **v2.2 규칙을 그대로 흉내 냅니다** — 초대 토큰이 있어야 입장하고, 남의 카드는 수정·삭제할 수 없고, 개설 5개/24h · 저장 10회/분 제한이 걸리며, 내보낸 사람은 링크가 재발급되어도 다시 들어올 수 없습니다. 그래서 브라우저 탭 두 개를 열면 “두 사람”처럼 참여·권한·실시간 동기화를 그대로 시험할 수 있습니다.

데모 모드에서도 카드 공유 링크(`#card=…`)는 카드 내용 자체를 URL에 담기 때문에 상대방에게 그대로 보입니다. 모임방만 브라우저에 갇힙니다.

데모 모드도 **v2.1 의 개인정보 규칙을 그대로 흉내 냅니다** — 모임방 공유 동의 없이는 카드를 저장할 수 없고(방장 포함), 동의를 철회하면 다른 탭의 참석자에게 내 연락처·알레르기가 빈 값으로 보입니다. 공유 링크·텍스트·PNG 도 **연락처·알레르기가 기본 제외**됩니다.

### 초대 링크

```
https://<사이트>/#g/{slug}?t={invite_token}
```

- `slug` 8자, `invite_token` 32자(hex). 토큰을 모르면 모임방을 **조회할 수 없습니다**(RLS).
- 홈의 **초대 코드로 입장** 은 `URL 전체`, `slug?t=토큰`, `slug:토큰`, `slug` 를 모두 받습니다.
- 이미 멤버인 사람은 토큰 없이 `#g/{slug}` 로 들어와도 됩니다.
- 방장은 모임방에서 **초대 링크 재발급**(기존 링크 즉시 무효) · **참석자 내보내기**(그 카드도 삭제하고 **영구 차단**) · **모임 종료**(신규 참여·수정 차단, 조회 유지) · **모임 삭제**(카드까지 삭제)를 할 수 있습니다.
- 내보낸 사람은 **초대 링크가 재발급되어도 다시 들어올 수 없습니다**(v2.2). 방장은 참석자 관리의 **차단된 참석자** 목록에서 **[차단 해제]** 로 풀어 줄 수 있고, 그러면 다시 입장할 수 있습니다.
- 참석자는 **모임 나가기**(내 카드 삭제)와 **공유 동의 철회**를 직접 할 수 있습니다. 스스로 나간 사람은 차단되지 않으므로 초대 링크로 다시 들어올 수 있습니다. 방장은 나갈 수 없고 종료·삭제로 정리합니다.

---

## 5분 배포 가이드

### 1) Supabase (무료)

1. <https://supabase.com> → **New project** (리전 `Northeast Asia (Seoul)` 권장)
2. **SQL Editor** → `supabase_schema.sql` 전체를 붙여넣고 **Run**
3. **Authentication → Sign In / Providers → Anonymous sign-ins → Enable**
   - 이 앱은 로그인 화면 없이 익명 세션을 씁니다. 꺼져 있으면 카드 저장이 실패합니다. (v2.1 은 익명 세션 하나를 여러 탭이 함께 씁니다)
4. **Project Settings → API** 에서 두 값을 복사해 `config.js` 에 채웁니다.

```js
window.TASTECARD_CONFIG = {
  SUPABASE_URL: "https://xxxx.supabase.co",
  SUPABASE_ANON_KEY: "eyJhbGciOi...",
  ...
};
```

> `anon` key는 브라우저에 노출되는 공개 키입니다. 쓰기 권한은 SQL에 포함된 **RLS + RPC** 가 통제합니다. `service_role` 키는 절대 넣지 마세요.

### 2) 호스팅

- **GitHub Pages**: 저장소에 올리고 Settings → Pages → Branch `main` / `/ (root)`
- **Vercel**: Add New → Project → Framework Preset **Other**, Build/Output 비움

### 3) 배포 후 확인

- [ ] 홈 → **15초 만에 내 카드 만들기** → 이름 입력 → 카드가 실시간으로 그려지는가
- [ ] 주류 칩을 고르고 `술을 마시지 않아요` 를 켜면 칩이 꺼지고 카드가 **무알코올** 로 바뀌는가
- [ ] `알레르기 없음` 을 켜면 카드에 **allergy (none)**, 아무것도 안 넣으면 **줄이 없는가**
- [ ] **PNG 저장** → 공유 옵션 모달이 뜨고, **연락처·알레르기가 기본 제외**인가 (체크하면 포함)
- [ ] **모임방 열기** → 공유 동의를 체크해야 열리고, 초대 링크에 `?t=` 토큰이 붙는가
- [ ] 시크릿 창에서 **토큰 없는** `#g/{slug}` 를 열면 “초대 코드가 필요합니다” 가 뜨는가
- [ ] 토큰이 있는 링크로 참여 → 공개 범위 동의 → 호스트 화면 인원·통계가 새로고침 없이 바뀌는가
- [ ] 참석자 화면에서 **공유 동의 철회** → 방장 화면에서 그 사람의 연락처·알레르기가 빈 값인가
- [ ] 방장으로 **초대 링크 재발급** → 이전 링크가 열리지 않는가
- [ ] 방장으로 **참석자 내보내기** → 그 사람은 같은 링크·새 링크 모두 **재입장할 수 없는가**, 참석자 관리에 **차단된 참석자** 섹션이 뜨는가
- [ ] **[차단 해제]** → 그 사람이 초대 링크로 다시 들어올 수 있는가
- [ ] 방장으로 **모임 종료** → 참석자 화면에서 카드 수정이 막히는가
- [ ] 두 탭을 동시에 열어도 익명 세션이 하나로 유지되는가

문제가 생기면: Realtime은 **Database → Replication** 에서 `cards` 가 `supabase_realtime` 에 포함됐는지, 새 RPC는 **Project Settings → API → Reload schema cache** 를 한 번 실행하세요.
Supabase JS SDK는 `cdn.jsdelivr.net` 에서 불러옵니다(사내망에서 막히면 `storage.js` 의 `SDK_URL` 을 미러로 교체).

---

## 데이터 모델 (v2.2)

```sql
gatherings (
  id uuid pk, slug text unique, title text, default_region text,
  owner_id uuid, invite_token text, status text ('active'|'closed'),
  max_members int default 30, expires_at timestamptz default now() + 30 days,
  created_at, updated_at
)

cards (                       -- 공개 가능한 취향 정보만
  id uuid pk, gathering_id uuid fk, owner_id uuid,
  schema_version int default 2,
  name_ko, name_en,
  likes[], avoids[], notes[], "into"[], regions[],
  drink_preferences[], no_alcohol boolean,
  role, theme,
  consent_shared boolean, consent_version text, consented_at timestamptz,
  created_at, updated_at,
  unique (gathering_id, owner_id)
)

card_private (                -- 민감정보 전용 (RLS)
  card_id uuid pk fk→cards on delete cascade,
  gathering_id uuid fk, owner_id uuid,
  contact text, allergies[], allergy_none boolean, updated_at
)

gathering_members (
  gathering_id uuid, user_id uuid, role ('host'|'guest'),
  consent_shared boolean, consent_version text, consented_at timestamptz,
  joined_at, primary key (gathering_id, user_id)
)

gathering_bans (              -- v2.2: 강제 퇴장된 사용자 (재입장 영구 차단)
  gathering_id uuid fk→gatherings on delete cascade,
  user_id uuid, banned_at timestamptz default now(), banned_by uuid,
  primary key (gathering_id, user_id)
)

cards_view (                  -- security_invoker 뷰: cards + 동의 범위의 민감정보
  cards 의 모든 컬럼 + contact / allergies / allergy_none
)

tastecard_events (id bigserial, user_id uuid, action text, at timestamptz)  -- rate limit 근거
```

- `"into"` — PostgreSQL 예약어라 스키마에서 큰따옴표로 감쌉니다.
- `schema_version` — v1 카드(1)와 v2 카드(2)를 구분합니다. v1 `#card=…` 공유 링크는 그대로 열립니다.
- `allergy_none` / `no_alcohol` — “없음”과 “미입력”을 구분하는 값입니다.
- **연락처·알레르기는 `cards` 에 없습니다.** `card_private` 에만 있고, 앱은 `cards_view` 로 읽습니다.
  앱은 Realtime 으로 `cards` 의 변경 신호만 받고 값을 다시 읽으므로, 구독 payload 로 민감정보가 새지 않습니다.

### RPC (모든 쓰기)

| 함수 | 권한 | 하는 일 |
|---|---|---|
| `tastecard_create_gathering(p_title, p_default_region, p_max_members)` | authenticated | 모임 생성 + 방장 등록 + 토큰 발급 (24h 5개 제한). **방장 자동 동의 없음** |
| `tastecard_join_gathering(p_slug, p_invite_token, p_consent)` | authenticated | 토큰 검증 후 멤버 등록. `FOR UPDATE` 로 정원 경쟁 방지, `closed` 는 즉시 거부. **차단된 사용자는 토큰·정원 검사 전에 `member_banned`** |
| `tastecard_save_card(p_gathering, p_payload, p_consent)` | authenticated | **동의 강제** + 모순 거부 + UPSERT (분당 10회) |
| `tastecard_delete_card(p_id)` | authenticated | 본인 카드만 삭제 |
| `tastecard_revoke_consent(p_gathering)` | authenticated | 공유 동의 철회(데이터는 유지, 상대에게만 가림) |
| `tastecard_rotate_invite_token(p_gathering)` | authenticated(방장) | 초대 토큰 재발급, 기존 링크 무효 |
| `tastecard_kick_member(p_gathering, p_target_user)` | authenticated(방장) | **영구 차단** + 그 카드·`card_private` 삭제 + 멤버 제거 (한 트랜잭션, `FOR UPDATE` 로 입장과 직렬화) |
| `tastecard_unban_member(p_gathering, p_target_user)` | authenticated(방장) | **차단 해제** — 해제하면 초대 링크로 다시 입장 가능 |
| `tastecard_leave_gathering(p_gathering)` | authenticated(멤버) | 본인 탈퇴 + 내 카드 삭제. 방장은 불가 |
| `tastecard_close_gathering(p_gathering)` | authenticated(방장) | `status='closed'` |
| `tastecard_delete_gathering(p_gathering)` | authenticated(방장) | 카드까지 삭제 |
| `tastecard_cleanup_expired()` | **service_role 전용** | 만료 7일 지난 모임 정리 (브라우저에서 호출 불가) |

모두 `SECURITY DEFINER` + `SET search_path = public, pg_temp` 이고, `REVOKE ALL FROM PUBLIC` 후 `authenticated` 에게만 `GRANT EXECUTE` 합니다. 테이블에는 `SELECT` 권한만 있고 INSERT/UPDATE/DELETE 정책은 만들지 않습니다.
스키마 마지막에서 `REVOKE ALL ON ALL FUNCTIONS IN SCHEMA public FROM PUBLIC, anon` 으로 한 번 더 닫고, 확장(pgcrypto 등) 소속 함수만 기본값으로 되돌립니다(Supabase Auth 가 `crypt()` 를 쓰므로).

### RLS

```sql
-- 내가 멤버인 모임방만
using (exists (select 1 from gathering_members m
               where m.gathering_id = gatherings.id and m.user_id = auth.uid()))
-- 그 모임방의 카드만
using (exists (select 1 from gathering_members m
               where m.gathering_id = cards.gathering_id and m.user_id = auth.uid()))
-- 민감정보는 주인 또는 '주인이 동의한' 모임방 멤버만
using (public.tastecard_can_read_private(card_private.gathering_id, card_private.owner_id))
-- 방장은 자기 모임의 멤버 목록을 본다(참석자 관리)
using (user_id = auth.uid() or public.tastecard_is_host(gathering_members.gathering_id))
-- 차단 목록은 방장만 (일반 참석자·비멤버 0행). 쓰기는 RPC 전용
using (public.tastecard_is_host(gathering_bans.gathering_id))
```

`tastecard_is_host` · `tastecard_can_read_private` 는 `SECURITY DEFINER` 헬퍼입니다. 정책 안에서 다른 RLS 테이블을
다시 조회하면 정책이 재귀하므로, 멤버십·동의 확인만 definer 함수로 분리했습니다.

### 입력 검증 (서버)

| 항목 | 제한 |
|---|---|
| 이름 | 30자 |
| 항목 하나 | 50자 |
| 배열 | 20개 |
| payload | 8KB (`octet_length(p_payload::text) <= 8192`) |
| 정원 | 기본 30명 (2~200) |
| 모임 개설 | 사용자당 24시간 5개 |
| 카드 저장 | 분당 10회 |

서버는 제어문자와 HTML 태그를 제거하고, 클라이언트는 `esc()` 로 다시 이스케이프합니다(이중 방어).

---

## v1 → v2.1 마이그레이션

`supabase_schema.sql` 은 v1 테이블이 이미 있어도 그대로 실행됩니다(여러 번 실행해도 안전).

1. **v1 RPC · `client_id` 제거** — `tastecard_save_card(uuid,text,jsonb)`, `tastecard_delete_card(uuid,text)` 와
   v2 초기 시그니처 `tastecard_save_card(uuid,jsonb)` 를 `DROP FUNCTION IF EXISTS` 로 지우고,
   `cards.client_id` 컬럼을 제거합니다. 이후 v1 서명 호출은 `42883 undefined function` 으로 실패합니다.
2. **민감정보 분리** — `cards` 의 `contact` · `allergies` · `allergy_none` 값을 `card_private` 로 옮긴 뒤
   세 컬럼을 `cards` 에서 제거합니다. (v1 에는 해당 컬럼이 없으므로 `to_jsonb` 로 존재 여부와 무관하게 처리)
3. **재동의** — v2 의 “자동 동의” 값은 신뢰하지 않습니다. `consent_version` 이 없는 멤버/카드는
   `consent_shared = false` 로 내려가고, 각자 카드를 다시 저장할 때 동의를 다시 받습니다.
4. **권한 마감** — 파일 끝에서 `REVOKE ALL ON ALL FUNCTIONS IN SCHEMA public FROM PUBLIC, anon` 을 실행합니다.
   `tastecard_cleanup_expired()` 는 `service_role` 에게만 남습니다.

> v1 시절 서버에 저장된 모임/카드는 소유자(auth uid)를 알 수 없어 접근할 수 없습니다(임의 owner 부여).
> 남겨야 하는 카드는 v1 의 `#card=…` 공유 링크로 열어 백업하세요.
> 앱의 `localStorage` 데모 데이터는 최초 실행 시 v2 구조로 옮겨집니다.

### v2.1 → v2.2 (차단 정책)

기존 데이터는 바꾸지 않고 `gathering_bans` 테이블과 두 RPC(`tastecard_kick_member` 개정 · `tastecard_unban_member` 신설)만 추가됩니다.
`supabase_schema.sql` 을 다시 실행하고 **Project Settings → API → Reload schema cache** 를 한 번 누르면 끝입니다.
RPC 이름·시그니처는 그대로라 앱과 스키마의 버전이 잠시 엇갈려도 동작합니다(앱이 구버전이면 차단 목록 섹션만 보이지 않음).
다만 **강제 퇴장이 “영구 차단”이 되는 것은 v2.2 스키마를 실행한 뒤부터**입니다.

### 만료 정리 자동화

`tastecard_cleanup_expired()` 는 `service_role` 전용이라 브라우저(익명 사용자)는 호출할 수 없습니다.
매일 돌리려면 SQL Editor(또는 DB 관리자 권한)에서:

```sql
create extension if not exists pg_cron;
select cron.schedule('tastecard-cleanup', '17 4 * * *', $$ select public.tastecard_cleanup_expired() $$);
```

## 커스터마이징

| 무엇 | 어디 |
|---|---|
| 도시 표기 (`NO. 012 · SEOUL`) | `config.js` → `CITY` |
| 홈 예시 카드 | `config.js` → `SAMPLE_CARD` |
| 배포 도메인 고정 | `config.js` → `PUBLIC_BASE_URL` |
| 색·타이포·간격 | `styles.css` 상단 `:root` 토큰 |
| 카드 구획/순서 | `app.js` → `frontRows()` / `cardMarkup()` |
| 선택지(칩) 목록 | `app.js` → `PRESETS` |
| 최대 선택 개수 | `app.js` → `MAX` |
| 입력 길이 제한 | `storage.js` → `LIMITS` · `supabase_schema.sql` (RPC) |
| 폰트 | `index.html` 의 Google Fonts + Pretendard CDN |

폰트는 `Bodoni Moda`(영문 세리프), `Hahmlet`(한글 세리프), `JetBrains Mono`(라벨), `Pretendard`(본문)를 사용합니다.

---

## 검증 기록

실제 Chromium(Playwright)과 실제 PostgreSQL 엔진(PGlite 19 WASM, Supabase `auth`/`anon`/`authenticated`/`service_role` 흉내)으로 자동 검증했습니다.

```bash
python3 -m http.server 8811 &          # 저장소 루트에서
python3 tests/sql/run_sql_tests.py     # 202 checks
python3 tests/e2e.py                   # 205 checks
```

- **스키마 202**: 문법 실행·재실행 · v1 시그니처/`client_id` 제거(호출 시 `42883`) · 테이블/뷰/컬럼 · 정책 개수 · 테이블/RPC 권한(`anon` 0건, 모든 함수 anon 실행 불가) · `cleanup_expired` service_role 전용/authenticated 거부 · 익명 세션 없이 RPC 차단 · 모임 개설 5/24h · 동의 없는 저장 거부(consent_required) · 동의 기록(버전·시각) · 방장 첫 저장 동의 · 동의 철회 후 조회 필터링(상대에게 빈 값, 본인은 유지) · 알레르기 모순 `22023` + 데이터 유지 · 논알코올 유지 · `FOR UPDATE`·advisory 잠금 코드 · 정원 초과 방어 · 토큰 재발급/내보내기/탈퇴/방장 예외 · **v2.2 차단: `gathering_bans` 구조·RLS(방장만 SELECT/DELETE)·권한 · 일반 사용자의 직접 INSERT/DELETE 차단(RLS·권한 기능 검증) · 내보내기→차단 등록(대상·방장·시각)·같은 트랜잭션에서 카드·`card_private`·멤버십 삭제 · 같은 토큰 재입장 거부(`42501`/`member_banned`) · 토큰 재발급 후에도 거부 · 토큰 검사보다 먼저 차단 확인 · 자발적 탈퇴는 차단 미등록(재입장 허용) · 방장 해제 후 재입장·카드 저장 · 중복 차단 `ON CONFLICT DO NOTHING`(최초 차단 시각 유지) · 차단 직후 멤버십이 끼어든 동시 요청도 거부 · 실패한 내보내기는 차단 미등록 · 모임 삭제 cascade · 잠금·검사 순서 정적 검증** · 종료 상태 즉시 거부 · 만료 30일+7일 정리 · v1→v2.1 마이그레이션(민감정보 이동 포함) · 정제 헬퍼
- **브라우저 205**: 7항목 폼 · 5구획 렌더 · 알레르기 모순 확인 모달(취소 시 유지/확인 시 삭제) · 주류 모순 + **논알코올 예외** · `allergy (none)` vs 미입력 · 빈 구획 생략 · XSS 이스케이프 · **공유 링크/텍스트/PNG 민감정보 기본 제외·선택 포함** · 공유 안내 문구(Base64≠암호화, 재전달 가능) · PNG 앞면/앞+뒤/동적 높이/테마 배경 · v1·v2 공유 링크 · 방장 동의 없이 개설 불가 · 초대 토큰 접근 제어(토큰 없음/틀림/정상) · 동의 없이 참여·저장 차단 · 동의 철회/재동의 UI · 초대 링크 재발급(이전 링크 무효) · 참석자 내보내기(카드 삭제) · **내보낸 사람 재입장 차단(같은 링크·새 링크 모두) · 차단 확인 모달 문구 · 방장 화면 “차단된 참석자” 목록(ID 축약·차단 시각·[차단 해제]) · 해제 후 재입장 성공 · 자발적 탈퇴는 차단되지 않음 · 일반 참석자 화면에 차단 UI 없음** · 본인 탈퇴 · 타인 카드 수정·삭제 차단 · 길이·Rate Limit · 방장 종료/삭제와 게스트 권한 · 초대 코드 3가지 입력 형식 · 390/1440px · Ivory/Obsidian 가로 스크롤·클리핑 없음 · Supabase 경로(`p_consent` 전달, `cards_view` 조회, `gathering_bans` 조회, `tastecard_unban_member` RPC·인자, `member_banned` 오류 매핑, 관리 RPC 이름, 만료 정리 차단, SDK 버전 고정, **멀티 탭 익명 로그인 1회**, 세션 유실 배너)
- 콘솔/페이지 오류 0건

> 정원·Rate Limit·차단의 **실제 병렬 경쟁**은 PGlite 가 단일 연결이라 여기서 재현할 수 없습니다.
> 잠금 적용은 함수 본문(`FOR UPDATE` · `pg_advisory_xact_lock`)과 **차단 검사/잠금 순서**로 확인했고,
> 차단 우회 시나리오(차단 커밋 뒤 멤버십이 끼어든 상태)는 데이터로 재현해 재입장이 거부되는 것을 확인했습니다.
> 실서비스 연결 전 Supabase SQL Editor 에서 두 세션으로 한 번 더 확인하는 것을 권합니다.

## 알려진 한계 / 다음 단계

- 익명 세션은 브라우저에 묶입니다. 브라우저 데이터를 지우면 **내 카드를 수정·삭제할 수 없습니다** (앱이 안내 배너로 알리고 링크 복사 백업을 권합니다). 계정 연결(이메일 매직링크)로 이어받는 기능은 다음 단계입니다.
- 모임방 삭제는 방장만 가능하며 되돌릴 수 없습니다.
- 이미지 저장은 iOS에서 길게 눌러 ‘사진에 저장’하는 방식(모달 안내)입니다.
- `tastecard_cleanup_expired()` 는 `service_role` 전용입니다. 브라우저에서는 실행되지 않으며, 자동화는 `pg_cron`(스키마 하단 예시)으로 돌립니다.
- 익명 세션이 바뀌면(브라우저 데이터 삭제) 이전 카드는 **수정할 수 없습니다**. 모임방 멤버십도 새 사람으로 바뀌므로 초대 링크로 다시 들어와야 합니다.
- 공유 링크(`#card=…`)는 카드 내용을 Base64 로 담은 것으로 **암호화가 아닙니다**. 링크를 가진 사람은 내용을 볼 수 있고, 다시 전달할 수 있습니다. 그래서 연락처·알레르기는 기본으로 빼고, 넣을 때만 선택합니다.
- 동의를 철회해도 **내 카드 데이터 자체는 남습니다**(상대에게만 가려집니다). 완전 삭제는 ‘카드 삭제’ 또는 ‘모임 나가기’입니다.
- 데모 모드는 탭마다 다른 사람으로 동작하므로, 같은 탭을 새로고침하면 같은 사람입니다.
- **차단은 익명 사용자 id 기준입니다**(v2.2). 그래서 브라우저 데이터를 지워 새 익명 세션이 되면 같은 사람이라도 차단이 적용되지 않습니다. 상습적인 재입장을 막는 장치이지 신원 확인 수단은 아닙니다 — 계정 연결(이메일 매직링크)이 붙으면 그때는 계정 기준으로 바뀔 수 있습니다.
- 차단 해제는 방장만 할 수 있고, 모임이 삭제되면 차단 기록도 함께 사라집니다.

다음 단계로는 ① 계정 연결로 카드 이어받기, ② 메뉴 추천(좋아요 교집합 + 알레르기 제외), ③ 카드 OG 이미지, ④ 모임 만료 임박 알림이 자연스럽습니다.

---

## 라이선스

- QR: [qrcode-generator](https://github.com/kazuhikoarase/qrcode-generator) — MIT (Kazuhiko Arase)
- 폰트: 각 폰트의 라이선스(Google Fonts / Pretendard — SIL Open Font License)
