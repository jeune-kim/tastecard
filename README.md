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
├── supabase_schema.sql   # 테이블 · RLS · RPC · Rate Limit · Realtime (v2)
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

데모 모드도 **v2 규칙을 그대로 흉내 냅니다** — 초대 토큰이 있어야 입장하고, 남의 카드는 수정·삭제할 수 없고, 개설 5개/24h · 저장 10회/분 제한이 걸립니다. 그래서 브라우저 탭 두 개를 열면 “두 사람”처럼 참여·권한·실시간 동기화를 그대로 시험할 수 있습니다.

데모 모드에서도 카드 공유 링크(`#card=…`)는 카드 내용 자체를 URL에 담기 때문에 상대방에게 그대로 보입니다. 모임방만 브라우저에 갇힙니다.

### 초대 링크

```
https://<사이트>/#g/{slug}?t={invite_token}
```

- `slug` 8자, `invite_token` 32자(hex). 토큰을 모르면 모임방을 **조회할 수 없습니다**(RLS).
- 홈의 **초대 코드로 입장** 은 `URL 전체`, `slug?t=토큰`, `slug:토큰`, `slug` 를 모두 받습니다.
- 이미 멤버인 사람은 토큰 없이 `#g/{slug}` 로 들어와도 됩니다.
- 방장은 모임방에서 **모임 종료**(신규 참여·수정 차단, 조회 유지) · **모임 삭제**(카드까지 삭제)를 할 수 있습니다.

---

## 5분 배포 가이드

### 1) Supabase (무료)

1. <https://supabase.com> → **New project** (리전 `Northeast Asia (Seoul)` 권장)
2. **SQL Editor** → `supabase_schema.sql` 전체를 붙여넣고 **Run**
3. **Authentication → Sign In / Providers → Anonymous sign-ins → Enable**
   - 이 앱은 로그인 화면 없이 익명 세션을 씁니다. 꺼져 있으면 카드 저장이 실패합니다.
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
- [ ] **PNG 저장** → 앞면만 / 앞+뒷면(소속·연락처·알레르기) 두 가지로 저장되는가
- [ ] **모임방 열기** → 초대 링크에 `?t=` 토큰이 붙는가
- [ ] 시크릿 창에서 **토큰 없는** `#g/{slug}` 를 열면 “초대 코드가 필요합니다” 가 뜨는가
- [ ] 토큰이 있는 링크로 참여 → 공개 범위 동의 → 호스트 화면 인원·통계가 새로고침 없이 바뀌는가
- [ ] 방장으로 **모임 종료** → 참석자 화면에서 카드 수정이 막히는가

문제가 생기면: Realtime은 **Database → Replication** 에서 `cards` 가 `supabase_realtime` 에 포함됐는지, 새 RPC는 **Project Settings → API → Reload schema cache** 를 한 번 실행하세요.
Supabase JS SDK는 `cdn.jsdelivr.net` 에서 불러옵니다(사내망에서 막히면 `storage.js` 의 `SDK_URL` 을 미러로 교체).

---

## 데이터 모델 (v2)

```sql
gatherings (
  id uuid pk, slug text unique, title text, default_region text,
  owner_id uuid, invite_token text, status text ('active'|'closed'),
  max_members int default 30, expires_at timestamptz default now() + 30 days,
  created_at, updated_at
)

cards (
  id uuid pk, gathering_id uuid fk, owner_id uuid,
  schema_version int default 2,
  name_ko, name_en,
  likes[], avoids[], notes[], "into"[], regions[],
  drink_preferences[], no_alcohol boolean,
  allergies[], allergy_none boolean,
  role, contact, theme,
  created_at, updated_at,
  unique (gathering_id, owner_id)
)

gathering_members (
  gathering_id uuid, user_id uuid, role ('host'|'guest'),
  consent_shared boolean, joined_at,
  primary key (gathering_id, user_id)
)

tastecard_events (id bigserial, user_id uuid, action text, at timestamptz)  -- rate limit 근거
```

- `"into"` — PostgreSQL 예약어라 스키마에서 큰따옴표로 감쌉니다.
- `schema_version` — v1 카드(1)와 v2 카드(2)를 구분합니다. v1 `#card=…` 공유 링크는 그대로 열립니다.
- `allergy_none` / `no_alcohol` — “없음”과 “미입력”을 구분하는 값입니다.

### RPC (모든 쓰기)

| 함수 | 권한 | 하는 일 |
|---|---|---|
| `tastecard_create_gathering(p_title, p_default_region, p_max_members)` | authenticated | 모임 생성 + 방장 등록 + 토큰 발급 (24h 5개 제한) |
| `tastecard_join_gathering(p_slug, p_invite_token, p_consent)` | authenticated | 토큰 검증 후 멤버 등록 (정원·상태·만료 확인) |
| `tastecard_save_card(p_gathering, p_payload)` | authenticated | 멤버 확인 + 검증 + UPSERT (분당 10회) |
| `tastecard_delete_card(p_id)` | authenticated | 본인 카드만 삭제 |
| `tastecard_close_gathering(p_gathering)` | authenticated | 방장만, `status='closed'` |
| `tastecard_delete_gathering(p_gathering)` | authenticated | 방장만, 카드까지 삭제 |
| `tastecard_cleanup_expired()` | authenticated | 만료 7일 지난 모임 정리 |

모두 `SECURITY DEFINER` + `SET search_path = public, pg_temp` 이고, `REVOKE ALL FROM PUBLIC` 후 `authenticated` 에게만 `GRANT EXECUTE` 합니다. 테이블에는 `SELECT` 권한만 있고 INSERT/UPDATE/DELETE 정책은 만들지 않습니다.

### RLS

```sql
-- 내가 멤버인 모임방만
using (exists (select 1 from gathering_members m
               where m.gathering_id = gatherings.id and m.user_id = auth.uid()))
-- 그 모임방의 카드만
using (exists (select 1 from gathering_members m
               where m.gathering_id = cards.gathering_id and m.user_id = auth.uid()))
```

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

## v1 → v2 마이그레이션

`supabase_schema.sql` 은 v1 테이블이 이미 있어도 그대로 실행됩니다.

- 새 컬럼(`owner_id` · `invite_token` · `status` · `max_members` · `expires_at` · `drink_preferences` · `no_alcohol` · `allergies` · `allergy_none` · `schema_version`)이 추가되고 NOT NULL 로 채워집니다.
- v1 의 `client_id` 공개 SELECT · 공개 INSERT 정책과 `cards_gathering_client_key` 제약은 제거됩니다.
- **v1 시절 서버에 저장된 모임/카드는 소유자(auth uid)를 알 수 없어 접근할 수 없게 됩니다.** (임의 owner 부여) 남겨야 하는 카드는 v1의 `#card=…` 공유 링크로 열어 백업하세요.
- 앱의 `localStorage` 데모 데이터는 최초 실행 시 v2 구조로 옮겨집니다.

---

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

실제 Chromium(Chrome for Testing 160, Playwright)과 실제 PostgreSQL 엔진(PGlite 17 WASM, Supabase `auth` 스키마 흉내)으로 자동 검증했습니다.

```bash
python3 -m http.server 8811 &          # 저장소 루트에서
python3 tests/sql/run_sql_tests.py     # 77 checks
python3 tests/e2e.py                   # 112 checks
```

- **스키마 77**: 문법 실행 · 테이블/컬럼 · RLS 정책 개수 · 테이블/RPC 권한(`anon` 차단) · 익명 세션 없이 RPC 차단 · 모임 개설 5/24h · 토큰 검증(틀림/없음/멱등) · 비멤버 0행 · 정원 초과 · 카드 UPSERT 1건 · 남의 카드 삭제 거부 · 저장 10/분 · 종료/삭제 권한 · 종료 후 수정 차단 · 만료 30일+7일 정리 · v1→v2 마이그레이션 · 정제 헬퍼
- **브라우저 112**: 7항목 폼 · 5구획 렌더 · 주류/알레르기 모순 방지(양방향) · `allergy (none)` vs 미입력 · 빈 구획 생략 · XSS 이스케이프 · PNG 앞면/앞+뒤/동적 높이/테마 배경 · v1·v2 공유 링크 · 초대 토큰 접근 제어(토큰 없음/틀림/정상) · 동의 없이 제출 차단 · 타인 카드 수정·삭제 차단 · 비멤버 조회 차단 · 길이·Rate Limit · 방장 종료/삭제와 게스트 권한 · 초대 코드 3가지 입력 형식 · 390/1440px · Ivory/Obsidian 가로 스크롤·클리핑 없음 · Supabase 경로(익명 로그인 1회, RPC 전용, 오류 문구 매핑, 세션 유실 배너)
- 콘솔/페이지 오류 0건

---

## 알려진 한계 / 다음 단계

- 익명 세션은 브라우저에 묶입니다. 브라우저 데이터를 지우면 **내 카드를 수정·삭제할 수 없습니다** (앱이 안내 배너로 알리고 링크 복사 백업을 권합니다). 계정 연결(이메일 매직링크)로 이어받는 기능은 다음 단계입니다.
- 모임방 삭제는 방장만 가능하며 되돌릴 수 없습니다.
- 이미지 저장은 iOS에서 길게 눌러 ‘사진에 저장’하는 방식(모달 안내)입니다.
- `tastecard_cleanup_expired()` 는 수동/크론 실행입니다. 자동화하려면 `pg_cron` 주석을 풀어 쓰세요(스키마 하단).
- 데모 모드는 탭마다 다른 사람으로 동작하므로, 같은 탭을 새로고침하면 같은 사람입니다.

다음 단계로는 ① 계정 연결로 카드 이어받기, ② 메뉴 추천(좋아요 교집합 + 알레르기 제외), ③ 카드 OG 이미지, ④ 모임 만료 임박 알림이 자연스럽습니다.

---

## 라이선스

- QR: [qrcode-generator](https://github.com/kazuhikoarase/qrcode-generator) — MIT (Kazuhiko Arase)
- 폰트: 각 폰트의 라이선스(Google Fonts / Pretendard — SIL Open Font License)
