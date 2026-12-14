# TasteCard — PRIVATE PALATE

취향을 한 장의 명함으로 만들고, 모임방 링크 하나로 참석자들의 취향을 실시간 통계로 모으는 독립 웹앱입니다.
로그인도, 앱 설치도 필요 없습니다.

- **① 15초 명함** — 체크 몇 번으로 취향 명함을 만들고 고해상도 PNG로 저장 (카톡 전송용)
- **② 모임방 & 초대 링크** — 모임방을 열면 고유 링크와 QR이 생성. 받은 사람은 바로 참여
- **③ 실시간 취향 대시보드** — 좋아하는 음식 TOP, 피해야 할 요소(이름 포함), 선호 지역, 공통 관심사, 참석자 카드 갤러리

디자인은 모노크롬·럭셔리 인쇄 명함 무드입니다. `퓨어 화이트(#FFFFFF / #111111)`와 `매트 블랙(#181817 / #F4F1EA)` 두 가지 카드 테마, 사이트 전체의 라이트/다크 전환을 지원합니다.

---

## 파일 구조

```
tastecard-web/
├── index.html          # 화면 마크업 (홈 · 카드 만들기 · 내 카드 · 모임방 · 공유 카드)
├── styles.css          # 디자인 시스템 (반응형, 모바일 퍼스트)
├── app.js              # 라우팅 · 카드 렌더링 · 통계 · PNG 내보내기
├── storage.js          # 저장소 추상화 (localStorage 데모 ↔ Supabase 실시간)
├── config.js           # Supabase 키 · 도시명 · 예시 카드 설정
├── supabase_schema.sql # 테이블 · RLS 정책 · RPC · Realtime 설정
├── vendor/qrcode.js    # QR 코드 생성 (qrcode-generator 1.4.4, MIT)
├── preview/            # 디자인 미리보기 스크린샷 (배포와 무관)
└── README.md
```

빌드 도구가 없습니다. 정적 파일 그대로 어디에나 올릴 수 있습니다.

### 미리보기

| 화면 | 파일 |
|---|---|
| 홈 (라이트) | `preview/home-desktop.png` |
| 홈 (매트 블랙) | `preview/home-dark.png` |
| 카드 만들기 | `preview/build-desktop.png` |
| 완성된 내 카드 | `preview/my-card-desktop.png` |
| 모임방 | `preview/gathering-desktop.png` |
| 취향 대시보드 | `preview/dashboard-desktop.png` |
| 초대 QR | `preview/gathering-qr.png` |
| 공유 카드 | `preview/shared-card.png` |
| 모바일 홈 | `preview/mobile-home.png` |
| 모바일 모임방 | `preview/mobile-gathering.png` |
| 모바일 참여 폼 | `preview/mobile-join.png` |
| 내보낸 명함 PNG | `preview/card-png-ivory-export.png` |

---

## 로컬에서 실행

```bash
cd tastecard-web
python3 -m http.server 8000
# 브라우저에서 http://localhost:8000
```

`file://`로 열어도 동작하지만, 클립보드 복사와 일부 브라우저 기능이 제한되므로 로컬 서버를 권장합니다.

### 두 가지 모드

| 모드 | 조건 | 데이터 저장 | 실시간 |
|---|---|---|---|
| **LOCAL DEMO** | `config.js`의 Supabase 값이 비어 있음 | 이 브라우저의 `localStorage` | 같은 브라우저의 탭끼리 |
| **SUPABASE LIVE** | URL과 anon key를 채움 | Supabase Postgres | Supabase Realtime (다른 기기·다른 사람) |

데모 모드는 발표·디자인 확인용입니다. **다른 사람과 실제로 링크를 주고받으려면 Supabase 연결이 필요합니다.**
데모 모드에서도 카드 공유 링크(`#card=…`)는 카드 내용 자체를 URL에 담기 때문에 상대방에게 그대로 보입니다. (모임방만 브라우저에 갇힙니다.)

데모 모드의 참석자 신원은 **탭마다** 따로 발급됩니다(`sessionStorage`). 그래서 브라우저 탭 두 개를 열면 “두 사람”처럼 참여 흐름과 실시간 동기화를 시험해 볼 수 있습니다. Supabase 모드에서는 브라우저에 남는 `localStorage` 신원을 씁니다.

---

## 5분 배포 가이드

### 1) Supabase (무료)

1. <https://supabase.com> → **New project** (이름·비밀번호·리전 `Northeast Asia (Seoul)` 권장)
2. 프로젝트가 준비되면 **SQL Editor** → `supabase_schema.sql` 전체를 붙여넣고 **Run**
3. **Project Settings → API** 에서 두 값을 복사
   - `Project URL` → `https://xxxx.supabase.co`
   - `anon public` key
4. `config.js` 를 열어 채웁니다.

```js
window.TASTECARD_CONFIG = {
  SUPABASE_URL: "https://xxxx.supabase.co",
  SUPABASE_ANON_KEY: "eyJhbGciOi...",
  ...
};
```

> `anon` key는 브라우저에 노출되는 공개 키입니다. 쓰기 권한은 SQL에 포함된 **RLS 정책과 RPC 함수**가 통제합니다. `service_role` 키는 절대 넣지 마세요.

### 2) 호스팅 — Vercel

1. 이 폴더를 GitHub 저장소에 올립니다.
2. <https://vercel.com> → **Add New → Project** → 저장소 선택
3. Framework Preset: **Other**, Build Command: 비움, Output Directory: 비움(루트)
4. **Deploy** → `https://<프로젝트>.vercel.app` 생성

### 2-대안) 호스팅 — GitHub Pages

1. 저장소에 파일을 올립니다.
2. **Settings → Pages** → Source: *Deploy from a branch* → Branch: `main` / `/ (root)` → Save
3. `https://<아이디>.github.io/<저장소>/` 로 접속

### 3) 배포 후 확인

- [ ] 홈에서 **15초 만에 내 카드 만들기** → 이름 입력 → 카드가 실시간으로 그려지는가
- [ ] **명함 이미지 저장(PNG)** → 앞·뒷면이 한 장으로 저장되는가
- [ ] **내 카드 링크 복사** → 시크릿 창에서 열어 같은 카드가 보이는가
- [ ] **모임방 열기** → 초대 링크·QR이 생성되는가
- [ ] 다른 기기(휴대폰)로 초대 링크를 열어 참여 → 호스트 화면의 인원수와 통계가 **새로고침 없이** 바뀌는가
- [ ] **요약 복사** → 카톡에 붙여넣었을 때 통계가 읽히는가

Realtime이 동작하지 않으면 Supabase **Database → Replication** 에서 `cards` 테이블이 `supabase_realtime` publication에 포함되어 있는지 확인하세요. (`supabase_schema.sql`이 자동으로 추가합니다.)

새로 만든 RPC가 인식되지 않으면 **Project Settings → API → Reload schema cache** 를 한 번 실행하세요.
Supabase JS SDK는 `cdn.jsdelivr.net`에서 불러옵니다. 사내망 등에서 CDN이 막혀 있다면 `storage.js`의 `SDK_URL`을 사내 미러나 로컬 파일로 바꾸면 됩니다.

---

## 데이터 모델

```sql
gatherings (id, slug, title, default_region, created_at)

cards (
  id, gathering_id, client_id,
  name_ko, name_en,
  likes[], avoids[], notes[], "into"[], regions[],
  role, contact, theme,
  created_at, updated_at
)
```

- `slug` — 초대 링크의 짧은 코드 (예: `#g/ab3k9xm`)
- `client_id` — 브라우저마다 생성되는 익명 식별자. 같은 브라우저에서 다시 참여하면 새 카드를 만들지 않고 **갱신**합니다.
- `"into"` — `INTO`는 PostgreSQL 예약어라 스키마에서 큰따옴표로 감쌉니다. 앱/PostgREST에서는 그대로 `into` 키로 다룹니다.
- 서버에는 로그인 계정이 없습니다. 카드 수정·삭제는 `tastecard_save_card` / `tastecard_delete_card` RPC가 `client_id` 일치를 확인해 처리합니다.
- 모임방의 카드는 링크를 가진 사람이면 누구나 읽을 수 있습니다(통계 표시를 위해). 이름·연락처 등은 공개되어도 괜찮은 정보만 적도록 안내 문구를 넣어 두었습니다.

### 카드 공유 링크

`https://<사이트>/#card=<base64url(JSON)>`

카드 내용이 URL 자체에 인코딩됩니다. 서버 저장 없이도 명함이 전달되며, 카톡·문자 어디에 붙여도 열립니다. 링크를 아는 사람은 내용을 볼 수 있습니다.

---

## 커스터마이징

| 무엇 | 어디 |
|---|---|
| 도시 표기 (`NO. 012 · SEOUL`) | `config.js` → `CITY` |
| 홈 예시 카드 | `config.js` → `SAMPLE_CARD` |
| 배포 도메인 고정 | `config.js` → `PUBLIC_BASE_URL` |
| 색·타이포·간격 | `styles.css` 상단 `:root` 토큰 |
| 카드 앞면 항목/순서 | `app.js` → `cardMarkup()` |
| 선택지(칩) 목록 | `app.js` → `PRESETS` |
| 최대 선택 개수 | `app.js` → `MAX` |
| 폰트 | `index.html`의 Google Fonts + Pretendard CDN |

폰트는 `Bodoni Moda`(영문 세리프), `Hahmlet`(한글 세리프), `JetBrains Mono`(라벨), `Pretendard`(본문)를 사용합니다.

---

## 보안·개인정보 메모

- 로그인 없는 공개 앱입니다. **초대 링크를 아는 사람은 누구나** 모임방과 카드 내용을 볼 수 있습니다.
- 카드의 연락처·소속은 뒷면(선택)에만 들어가며, 공유 링크에도 포함됩니다. 민감한 정보는 넣지 않도록 안내합니다.
- `service_role` 키를 `config.js`에 넣지 마세요. 노출되면 DB 전체를 조작할 수 있습니다.
- 스팸(익명 insert)을 막는 장치는 없습니다. 공개 모임이 커지면 Supabase Rate Limit·Captcha·Edge Function 검증을 추가하세요.
- 카드 삭제는 작성한 브라우저에서만 가능합니다. 브라우저 데이터를 지우면 삭제 권한도 사라집니다. (서버에는 남아 있음)

## 알려진 한계 / 다음 단계

- 모임방 삭제·이름 변경 UI 없음 (Supabase에서 직접 삭제 가능)
- 참석자 카드 수정은 같은 브라우저에서만 (client_id 기반)
- 이미지 저장은 iOS에서 길게 눌러 ‘사진에 저장’하는 방식 (모달 안내)
- QR 코드는 초대 링크와 카드 링크를 담습니다. 카드 정보가 길면 QR 밀도가 높아지므로, 스캔이 어려우면 링크 복사를 사용하세요.

다음 단계로는 ① 모임방 관리자(방장) 토큰, ② 참석자별 메뉴 추천(좋아요 교집합 기반), ③ 카드 OG 이미지 생성(카톡 미리보기), ④ 이메일/카톡 초대 문구 자동 생성이 자연스럽습니다.

---

## 검증 기록

실제 브라우저(Chrome for Testing 159, Playwright)로 로컬 서버에 띄워 자동 검증했습니다.

- JS 문법·순수 로직 26개 (카드 인코딩/디코딩, 통계 집계, 슬러그 파싱, 공유 URL) — QuickJS
- 데모 저장소 15개 (모임 생성, 카드 upsert, 샘플 시드, 삭제 권한, 조인 상태)
- Supabase 경로 21개 (가짜 클라이언트로 API 형태·RPC 폴백·Realtime 구독 검증)
- 브라우저 E2E 41개 + 추가 13개: 홈 → 카드 제작 → PNG 다운로드(앞면 2160×1520, 앞+뒤 2160×3096) → 모임 생성 → 데모 시드 → QR → 갤러리 모달 → 다른 탭 참여 → 실시간 인원 갱신 → 공유 카드 → 모바일 390px → `?g=` 라우팅
- 320 / 360 / 390 / 768 / 1440px 에서 가로 스크롤 없음
- HTML 태그 균형, JS가 참조하는 ID 52개 전부 존재, 로컬 자산 5개 전부 200 응답
- `supabase_schema.sql` 33개 문을 PostgreSQL 파서로 구문 검증
- 캔버스 PNG 렌더링 시뮬레이션: 카드 경계를 벗어나는 텍스트 없음
- 콘솔 에러 0건

---

## 라이선스

- QR: [qrcode-generator](https://github.com/kazuhikoarase/qrcode-generator) — MIT (Kazuhiko Arase)
- 폰트: 각 폰트의 라이선스(Google Fonts / Pretendard — SIL Open Font License)
