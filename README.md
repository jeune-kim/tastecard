# TasteCard — PRIVATE PALATE

취향을 한 장의 명함으로 만들고, 모임방 링크 하나로 참석자들의 취향을 실시간 통계로 모으는 독립 웹앱입니다.
회원가입도, 앱 설치도, 로그인 화면도 없습니다.

- **① 15초 명함** — 체크 몇 번으로 취향 명함을 만들고 고해상도 PNG로 저장 (카톡 전송용)
- **② 모임방 & 초대 링크** — 모임방을 열면 고유 링크와 QR이 생성. 받은 사람은 링크만으로 참여
- **③ 실시간 취향 대시보드** — 좋아하는 음식 TOP, 피해야 할 요소, **알레르기(동의자만 별도 집계)**, **주류 취향**, 선호 지역, 공통 관심사, 참석자 카드 갤러리

디자인은 모노크롬·럭셔리 인쇄 명함 무드입니다. `퓨어 화이트(#FFFFFF / #111111)`와 `매트 블랙(#181817 / #F4F1EA)` 두 가지 카드 테마, 사이트 전체의 라이트/다크 전환을 지원합니다.

---

## v2.4 3단계에서 달라진 것 — 동의 분리 · 19세 자기확인 · 삭제 코드 · 자동 정리

| 항목 | v2.4 2단계 | v2.4 3단계 |
|---|---|---|
| **알레르기 동의** | '알레르기 공유' 한 가지(동의하지 않아도 값은 저장되고 숨김) | **수집·이용 동의 + 모임 내 공유 동의 2단계.** 수집 동의가 없으면 서버에 저장하지 않고('없음' 표시 포함), 공유 동의가 없으면 나만 봄. 공유만 켜는 조합은 RPC·DB 트리거가 거부 |
| **알레르기 철회** | 공유만 끔 | **공유 철회 = 즉시 숨김**, **수집 철회 = 서버 데이터 삭제 + 공유 동의 해제**(감사 기록) |
| **성인 확인** | 없음 | **만 19세 이상 자기확인 체크(기본 꺼짐).** 모임 개설·신규 참여 RPC 가 `adult_required` 로 강제. 신분증·생년월일은 받지 않고 확인 사실·문구 버전만 기록 |
| **개인정보 삭제** | 카드 삭제·모임 나가기·동의 철회(익명 세션 유지 시) | **삭제 코드** — 카드 첫 저장 시 96비트 코드를 **한 번만** 발급. 서버는 salt+SHA-256 해시만 저장. **익명 세션을 잃어도 모임 주소 + 코드로 삭제**. 조회·수정·참여 권한 없음, 사용 즉시 무효화, 모임 주소 단위 시간당 10회 제한 |
| **익명 계정 정리** | 함수만 존재(수동) | **주 1회 pg_cron 자동 실행**(모임 소유·참여·카드 없음 + 최근 24시간 활동 없음 + 90일). 개설·입장 RPC 가 `auth.users` 행에 FOR SHARE 를 잡아 동시 실행에서도 살아 있는 사용자를 지우지 않음 |
| **운영 로그** | 없음 | **`tastecard_cron_runs`** — 작업·시각·상태·삭제 건수·오류 문구만(개인정보 0). 민감정보 삭제 잡을 매일 → **매시**로 조여 최대 노출 1시간 |

- pg_cron (서울 프로젝트 실제 등록): `tastecard-purge-sensitive` `7 * * * *`(매시 :07 KST) · `tastecard-cleanup` `17 19 * * *`(KST 04:17) · `tastecard-anon-cleanup` `27 19 * * 0`(KST 월 04:27)
- 화면: 홈의 **삭제 코드로 내 명함 지우기**, 참여 완료 패널의 **삭제 코드 보관/재발급/삭제**, 참여·방장 폼의 19세 확인과 알레르기 2단계 동의
- 정책·안내 문구 버전 `2026-12-v2.4` (`tastecard_consent_version()`, `config.js PRIVACY.version`, `docs/privacy-policy.md` 동일)

---

## v2.4 2단계에서 달라진 것 — 자체 호스팅 · 개인 원본/모임 사본 분리

| 항목 | v2.3 | v2.4 2단계 |
|---|---|---|
| **폰트** | Google Fonts · Pretendard CDN 에서 로드 | **전부 `vendor/fonts/` 자체 호스팅**(WOFF2 198개, `fonts.css` 1장). 런타임 외부 요청 0건 |
| **Supabase SDK** | `cdn.jsdelivr.net` UMD + SRI | **`vendor/supabase-js/supabase-js-2.48.1.min.js`** (버전 고정 · MIT · SHA-384 무결성 기록 + 로드 시 SRI 검사) |
| **CSP** | `script-src 'self' https://cdn.jsdelivr.net`, `font-src` 에 gstatic·jsDelivr | **`default-src 'self'` · `script-src 'self'` · `font-src 'self'`** — 외부 도메인 제거, 필요한 `connect-src`(Supabase API)만 유지 |
| **preconnect** | fonts.googleapis · fonts.gstatic · jsdelivr 3개 | 모두 제거 |
| **원본/사본** | 모임 안 수정은 사본에만 저장되지만 선택 UI 가 없었음 | **모임 안 저장 시 `이번 모임에만 적용`(기본) / `내 TasteCard에도 반영` 선택.** 고르지 않으면 개인 원본은 절대 바뀌지 않고, 이미 공유한 다른 모임 사본에도 자동 반영되지 않음 |

- 개인 원본은 `localStorage`(`tastecard.mycard.v1`)에 남고 **모임 종료·탈퇴·강제 퇴장·익명 세션 초기화와 무관하게 유지**됩니다(테스트로 고정).
- 모임별 동의(기본·연락처·알레르기)는 사본에만 적용되고 개인 원본으로 복사되지 않습니다.
- 폰트·SDK 라이선스 고지와 파일 목록은 [`vendor/README.md`](vendor/README.md) 에 있습니다.

---

## v2.3 에서 달라진 것 — 보안 · 개인정보 · 운영 안정성

| P0 | v2.2 | v2.3 |
|---|---|---|
| **함수 권한** | 파일 끝에서 `public` 전체 함수 권한을 일괄 회수 | **함수별 명시 관리.** 내부 헬퍼(`rate_check`, `require_uid`, `clean_text`, `clean_array` …)는 PUBLIC/anon/authenticated 실행 불가. 공개 RPC 만 authenticated, 처리방침만 anon. **새 함수는 이벤트 트리거로 기본 차단**(GRANT 필수), 감사 RPC 제공 |
| **동의 단일 출처** | `cards` 와 `gathering_members` 에 `consent_shared` 중복 | **`gathering_members` 만 신뢰.** `cards.consent_*` 제거. RLS·`cards_view`·앱이 같은 상태를 봄. 불일치는 감사 테이블에 남기고 더 제한적인 false 유지 |
| **공개 범위** | 기본/연락처/알레르기를 한 덩어리로 동의 | **기본 명함 · 연락처 · 알레르기를 각각 동의.** 연락처·알레르기는 기본 비공개. 거부해도 일반 명함으로 참여 가능. 민감정보는 `card_contact` / `card_allergy` **분리 테이블 + 필드별 RLS** |
| **외부 재공유** | 타인 카드도 PNG·링크·텍스트 내보내기, 민감정보 선택 포함 | **모임방의 타인 카드는 내보내기 버튼 자체가 없고, 공유 카드 링크로 받은 카드도 민감정보 없이만 재공유됩니다.** 내 카드만 명시적 선택 시 민감정보 포함. 모임 요약에서 **이름+알레르기 조합·초대 링크 기본 제외.** 알레르기 외부 공유는 별도 확인 + 이름 없이 |
| **동시성·무결성** | 카드와 멤버십이 별도 | `cards(gathering_id, owner_id) → gathering_members` **복합 FK CASCADE**, 민감정보 FK CASCADE. 모든 RPC **잠금 순서 통일**(모임방 → 멤버십 → 카드). 강제 퇴장 중 입장 경쟁 재검증(유령 멤버 방지) |
| **익명 인증·스팸** | 앱 진입 시 익명 로그인 | **지연 인증** — 모임 생성·참여·저장 때만 로그인. 입장은 `begin_join_attempt` 로 **별도 트랜잭션 기록**(실패한 시도도 제한에 포함). 잘못된 토큰은 모임 행 잠금 전에 거부 |
| **초대 토큰** | `gatherings.invite_token` (멤버 SELECT 가능) | **`gathering_invites` 분리, RLS 방장만.** 방장만 링크·QR 생성/재발급. **강제 퇴장 시 토큰도 재발급**되어 기존 링크 무효 |
| **보존·삭제** | 만료 7일 뒤 정리 | **종료 시 민감정보 즉시 삭제**, 만료 시 민감정보 삭제, 만료 7일 뒤 모임 삭제. 요청 기록 30일·입장 시도 2일·동의 감사 1년. 오래된 익명 계정은 **모임 소유·참여 중이면 건드리지 않음** |

| P1 | v2.3 |
|---|---|
| **화면 동기화** | 카드 변경 Realtime + **탭 복귀·온라인·20초 주기 재조회**, 채널 오류 시 재조회. 민감정보 테이블은 Realtime 발행 안 함 |
| **프런트 보안** | CSP·Referrer-Policy(no-referrer), SDK/폰트 버전 고정 + **SRI**, 공유 링크 길이·자료형 검증, **초대 토큰 주소창·히스토리 제거**(`replaceState` + sessionStorage), 내부 DB 오류 문구 비노출, 정원 2~200 |
| **테스트/유지보수** | 데모↔Supabase 계약 테스트, **실제 PostgreSQL 다중 세션 경쟁 테스트**, GitHub Actions CI, `migrations/` 버전 구조 |

### 이전 버전 요약

- **v2** — 익명 Supabase 세션, 초대 토큰 RLS, 7개 입력·5개 구획, RPC 전용 쓰기
- **v2.1** — 민감정보 `card_private` 분리, 동의 강제, Rate Limit 원자화, 토큰 재발급·내보내기
- **v2.2** — 강제 퇴장은 `gathering_bans` 영구 차단, 차단 해제 RPC

### 입력 7항목 → 명함 5구획

| 입력 | 명함 표기 |
|---|---|
| Likes | `LIKES` — 값 아래에 **와인잔 아이콘 + 주류 취향** (없으면 생략) |
| Avoid | `AVOID` — 값 아래에 **`ALLERGY` 라벨 + 알레르기** (공유 동의 시) |
| Drink Preference | LIKES 아래 줄. `술을 마시지 않아요` 면 **무알코올** 로 표기 |
| Allergy | AVOID 아래 줄. `알레르기 없음` 은 **`allergy (none)`**, 미입력은 **줄 자체를 생략** |
| Dining Note | `DINING NOTE` (미입력이면 생략) |
| Into | `LATELY, I'M INTO…` (미입력이면 생략) |
| Regions | `REGIONS` (미입력이면 생략) |

주류와 알레르기는 **입력 단계에서 모순이 생기지 않게** 서로 잠급니다.
`술을 마시지 않아요` 를 켜면 주류 선택이 자동 해제·비활성되고, 주류를 고르면 토글이 꺼집니다.
알레르기도 같은 방식이며, **`알레르기 없음` 과 미입력은 서버에도 다른 값으로 저장**됩니다.

---

## 파일 구조

```
tastecard-web/
├── index.html            # 화면 마크업 (홈 · 카드 만들기 · 내 카드 · 모임방 · 공유 카드)
├── styles.css            # 디자인 시스템 (반응형, 모바일 퍼스트)
├── app.js                # 라우팅 · 카드 렌더링 · 통계 · PNG · 공유/개인정보 UI
├── storage.js            # 저장소 추상화 (localStorage 데모 ↔ Supabase 익명 인증 + RPC)
├── config.js             # Supabase 키 · 도시명 · 예시 카드 · 개인정보 문의처 · CAPTCHA
├── supabase_schema.sql   # 테이블 · RLS · RPC · 권한 · 정리 (v2.4)
├── vendor/
│   ├── fonts/            # Bodoni Moda · Hahmlet · JetBrains Mono · Pretendard (WOFF2 + OFL)
│   ├── supabase-js/      # @supabase/supabase-js 2.48.1 (MIT · 무결성 기록)
│   ├── qrcode.js         # QR 코드 생성 (qrcode-generator, MIT · 라이선스는 qrcode/LICENSE)
│   └── README.md         # 자체 호스팅 자원·라이선스·외부 요청 목록
├── _headers              # Netlify/Cloudflare Pages 용 보안 헤더
├── docs/
│   └── privacy-policy.md # 개인정보 처리방침 초안(법률 검토 전)
├── migrations/
│   ├── README.md         # 버전별 스키마 변경 구조
│   ├── template/         # 새 버전 템플릿
│   ├── v2.3/             # v2.3 변경 목록 · 확인 SQL
│   └── v2.4/             # v2.4 변경 목록 · 확인 SQL
├── preview/              # 디자인 미리보기 스크린샷 (배포와 무관)
├── tests/
│   ├── e2e.py            # 브라우저 E2E (Playwright · Chromium, 355 checks)
│   ├── previews.py       # preview/*.png 재생성
│   ├── requirements.txt
│   ├── smoke.py
│   ├── sql/
│   │   ├── harness.html  # PGlite(실제 PostgreSQL WASM) 하네스
│   │   └── run_sql_tests.py  # 296 checks
│   └── concurrency/
│       └── run_concurrency_tests.py  # 실제 PostgreSQL 다중 세션 27 checks
├── .github/workflows/ci.yml
└── README.md
```

빌드 도구가 없습니다. 정적 파일 그대로 어디에나 올릴 수 있습니다.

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
| **SUPABASE LIVE** | URL과 anon key를 채움 | `auth.signInAnonymously()` 로 만든 익명 JWT | Supabase Postgres (RLS) | Supabase Realtime + 주기 재조회 |

**지연 인증**: 랜딩·내 카드·공유 카드 열람만으로는 익명 계정을 만들지 않습니다.
모임을 만들거나 초대 링크로 참여하거나 카드를 저장하는 순간에만 로그인합니다.

데모 모드도 **v2.3 규칙을 그대로 흉내 냅니다** — 초대 토큰이 있어야 입장하고, 기본/연락처/알레르기 동의를 따로 받고, 연락처·알레르기는 동의 없이는 다른 탭에 보이지 않으며, 내보낸 사람은 토큰이 재발급되어도 다시 들어올 수 없습니다. 브라우저 탭 두 개를 열면 “두 사람”처럼 참여·권한·동의 철회를 그대로 시험할 수 있습니다.

데모 모드에서도 카드 공유 링크(`#card=…`)는 카드 내용 자체를 URL에 담기 때문에 상대방에게 그대로 보입니다. 모임방만 브라우저에 갇힙니다.

### 초대 링크

```
https://<사이트>/#g/{slug}?t={invite_token}
```

- `slug` 8자, `invite_token` 32자(hex). 토큰을 모르면 모임방을 **조회할 수 없습니다**(RLS).
- 링크를 열면 토큰을 확인한 뒤 **제목·정원·참여 인원만 미리 보여주고**, 참여 버튼을 눌러야 멤버가 됩니다. 이 미리보기는 익명 계정도 만들지 않습니다.
- **초대 링크·QR은 방장만** 만들고 볼 수 있습니다. 일반 참석자 화면에는 초대 패널이 없습니다.
- 앱은 토큰을 읽은 즉시 `history.replaceState` 로 주소창·히스토리에서 지우고,
  같은 탭의 새로고침을 위해 sessionStorage 에만 보관합니다.
- 이미 멤버인 사람은 토큰 없이 `#g/{slug}` 로 들어와도 됩니다.
- 방장은 모임방에서 **초대 링크 재발급**(기존 링크 즉시 무효) · **참석자 내보내기**(카드 삭제 + 영구 차단 + **토큰 재발급**) · **모임 종료**(신규 참여·수정 차단, **민감정보 즉시 삭제**) · **모임 삭제**를 할 수 있습니다.
- 내보낸 사람은 새 링크로도 재입장할 수 없습니다. 방장은 **차단된 참석자** 목록에서 해제할 수 있습니다.
- 참석자는 **모임 나가기**와 **공유 동의 철회**(기본/연락처/알레르기 각각)를 직접 할 수 있습니다.
- 익명 계정이라 브라우저 데이터를 지우면 새 사람이 됩니다. 같은 사람의 재입장을 완전히 막는 장치는 아닙니다(아래 한계 참고).

---

## 5분 배포 가이드

### 1) Supabase (무료)

1. <https://supabase.com> → **New project** (리전 `Northeast Asia (Seoul)` 권장)
2. **SQL Editor** → `supabase_schema.sql` 전체를 붙여넣고 **Run**
3. **Authentication → Sign In / Providers → Anonymous sign-ins → Enable**
   - 이 앱은 로그인 화면 없이 익명 세션을 씁니다. 꺼져 있으면 카드 저장이 실패합니다.
4. (권장) **Authentication → Attack Protection → CAPTCHA** 를 켜고 Turnstile 키를 연결
   - `config.js` 의 `CAPTCHA` 블록에 **Site Key** 만 넣으면 됩니다. 위젯 로드·토큰 요청·1회용 토큰 전달은 `storage.js` 가 처리합니다.
   - Secret Key 는 Supabase(대시보드)에만 넣습니다. 저장소·`config.js` 에는 들어가지 않습니다.
   - CSP(`index.html` meta · `_headers`)에 `challenges.cloudflare.com` 이 이미 예외로 열려 있습니다.
5. **Project Settings → API** 에서 두 값을 복사해 `config.js` 에 채웁니다.

```js
window.TASTECARD_CONFIG = {
  SUPABASE_URL: "https://xxxx.supabase.co",
  SUPABASE_ANON_KEY: "eyJhbGciOi...",
  SUPABASE_SDK_INTEGRITY: "sha384-...",   // vendor/supabase-js 파일 해시(SRI). SDK 버전을 바꾸면 함께 갱신
  PRIVACY: {
    version: "2026-12-v2.4",
    contact: "privacy@example.com",       // 운영 전 실제 문의처
    retentionDays: 30,
    graceDays: 7
  }
};
```

> `anon` key는 브라우저에 노출되는 공개 키입니다. 쓰기 권한은 SQL에 포함된 **RLS + RPC** 가 통제합니다. `service_role` 키는 절대 넣지 마세요.

### 2) 호스팅

- **GitHub Pages**: 저장소에 올리고 Settings → Pages → Branch `main` / `/ (root)`
  - GitHub Pages 는 `_headers` 를 무시하므로 `index.html` 의 meta CSP·Referrer-Policy 가 적용됩니다.
- **Netlify / Cloudflare Pages**: `_headers` 가 자동 적용됩니다.
- **Vercel**: Framework Preset **Other**, Build/Output 비움. 보안 헤더는 `vercel.json` 으로 옮기세요.
- **셀프호스팅 Supabase** 라면 CSP 의 `connect-src` 에 해당 도메인을 추가하세요.

### 3) 배포 후 확인

- [ ] 홈 → **15초 만에 내 카드 만들기** → 이름 입력 → 카드가 실시간으로 그려지는가
- [ ] 주류 칩을 고르고 `술을 마시지 않아요` 를 켜면 칩이 꺼지고 카드가 **무알코올** 로 바뀌는가
- [ ] `알레르기 없음` 을 켜면 **allergy (none)**, 아무것도 안 넣으면 **줄이 없는가**
- [ ] **PNG 저장** → 연락처·알레르기가 **기본 제외**인가 (내 카드에서만 선택 가능)
- [ ] **모임방 열기** → 기본 공유 동의를 체크해야 열리고, 방장 화면에만 초대 링크가 보이는가
- [ ] 초대 링크를 연 주소창에서 `?t=` 가 사라지는가 (새로고침해도 입장 가능)
- [ ] 시크릿 창에서 **토큰 없는** `#g/{slug}` 를 열면 “초대 코드가 필요합니다” 가 뜨는가
- [ ] 토큰이 있는 링크로 참여 → 기본 동의만 체크 → 연락처·알레르기는 **비공개**인가
- [ ] 참석자 화면에서 **연락처 공유**를 켜면 방장 화면에 연락처만 보이고 알레르기는 ‘비공개’인가
- [ ] **알레르기 공유**를 켜면 통계에 포함되고, 끄면 ‘비공개’로 빠지는가
- [ ] 방장으로 **초대 링크 재발급** → 이전 링크가 열리지 않는가
- [ ] 방장으로 **참석자 내보내기** → 그 사람은 같은 링크·새 링크 모두 재입장 불가, **기존 초대 링크도 무효**인가
- [ ] **[차단 해제]** → 그 사람이 새 초대 링크로 다시 들어올 수 있는가
- [ ] 방장으로 **모임 종료** → 참석자 화면에서 카드 수정이 막히고, 연락처·알레르기가 사라지는가
- [ ] 다른 참석자의 카드를 눌러도 **PNG·링크 내보내기 버튼이 없는가**
- [ ] **요약 복사**에 참석자 이름·알레르기 조합과 초대 링크가 없는가
- [ ] 두 탭을 동시에 열어도 익명 세션이 하나로 유지되는가

문제가 생기면: Realtime은 **Database → Replication** 에서 `cards` 가 `supabase_realtime` 에 포함됐는지, 새 RPC는 **Project Settings → API → Reload schema cache** 를 한 번 실행하세요.
Supabase JS SDK 는 `vendor/supabase-js/` 에서 자체 호스팅하며 로드할 때 SRI 무결성을 검사합니다.
SDK 버전을 올릴 때는 `vendor/` 파일·`storage.js` 의 `SDK_URL`/`SDK_INTEGRITY`·`config.js` 의 `SUPABASE_SDK_INTEGRITY` 를 함께 갱신하세요 (`tests/e2e.py` 가 일치 여부를 검사합니다).

---

## 데이터 모델 (v2.4)

```sql
gatherings (
  id uuid pk, slug text unique, title text, default_region text,
  owner_id uuid, status text ('active'|'closed'),
  max_members int default 30, expires_at timestamptz default now() + 30 days,
  created_at, updated_at
)                                  -- invite_token 없음(분리)

gathering_invites (                -- 초대 토큰 (방장만 SELECT)
  gathering_id uuid pk fk→gatherings on delete cascade,
  invite_token text unique, created_at, rotated_at
)

cards (                            -- 공개 가능한 취향 정보만
  id uuid pk, gathering_id uuid fk, owner_id uuid,
  schema_version int default 2,
  name_ko, name_en,
  likes[], avoids[], notes[], "into"[], regions[],
  drink_preferences[], no_alcohol boolean,
  role, theme,
  created_at, updated_at,
  unique (gathering_id, owner_id),
  foreign key (gathering_id, owner_id)
    references gathering_members(gathering_id, user_id) on delete cascade
)

card_contact (                     -- 연락처 (필드별 RLS)
  card_id uuid pk fk→cards on delete cascade,
  gathering_id, owner_id, contact text, updated_at
)

card_allergy (                     -- 알레르기 (필드별 RLS)
  card_id uuid pk fk→cards on delete cascade,
  gathering_id, owner_id, allergies[], allergy_none boolean, updated_at
)

gathering_members (                -- 동의의 단일 출처
  gathering_id uuid, user_id uuid, role ('host'|'guest'),
  consent_shared boolean,          -- 기본 명함 공유(참여·저장에 필요)
  consent_contact boolean,         -- 연락처 (선택, 기본 false)
  consent_allergy boolean,         -- 알레르기 (선택, 기본 false)
  consent_version text, policy_version text,
  consented_at, contact_consented_at, allergy_consented_at, revoked_at,
  joined_at,
  primary key (gathering_id, user_id)
)

gathering_bans (                   -- 강제 퇴장된 사용자
  gathering_id fk→gatherings on delete cascade, user_id,
  banned_at, banned_by, primary key (gathering_id, user_id)
)

tastecard_events (                 -- Rate Limit (user/slug 단위)
  id bigserial, user_id, subject_key text, action text, at
)

tastecard_join_attempts (          -- 입장 시도(별도 트랜잭션 기록)
  id uuid pk, user_id, slug, at, used_at, result
)

tastecard_consent_events (         -- 동의 변경 감사(1년)
  id bigserial, gathering_id, user_id, action, field,
  from_value, to_value, policy_version, at
)

card_deletion_codes (              -- v2.4: 삭제 코드(원문 미저장 · SHA-256 + salt)
  card_id uuid pk fk→cards on delete cascade,
  gathering_id uuid fk→gatherings on delete cascade,
  owner_id uuid, code_hash text unique, salt text,
  created_at, rotated_at
)

tastecard_delete_attempts (        -- v2.4: 삭제 시도(slug 단위 시간당 10회)
  id uuid pk, user_id, slug text, at, used_at, result
)

tastecard_cron_runs (              -- v2.4: cron 실행 기록(개인정보 0건)
  id bigserial pk, job text, run_at, status, dry_run bool,
  deleted_count int, error_message text
)

tastecard_schema_versions (        -- v2.4: 적용된 스키마 버전(2.3 · 2.4)
  version text pk, applied_at, notes text
)

cards_view (                       -- security_invoker 뷰
  cards + contact/allergies(동의 범위) + contact_shared/allergy_shared +
  allergy_state('listed'|'none'|'unset'|'private') + owner_consent_*
)
```

- `"into"` — PostgreSQL 예약어라 큰따옴표로 감쌉니다.
- `schema_version` — v1 카드(1)와 v2 카드(2)를 구분합니다. v1 `#card=…` 공유 링크는 그대로 열립니다.
- **연락처·알레르기는 `cards` 에 없습니다.** `card_contact`·`card_allergy` 에만 있고, 앱은 `cards_view` 로 읽습니다.
  앱은 Realtime 으로 `cards` 의 변경 신호만 받고 값을 다시 읽으므로, 구독 payload 로 민감정보가 새지 않습니다.
- `allergy_state` 덕분에 **미입력(unset) / 비공개(private) / 명시적 없음(none) / 항목 있음(listed)** 이 구분됩니다.

### RPC (모든 쓰기)

| 함수 | 권한 | 하는 일 |
|---|---|---|
| `tastecard_create_gathering(p_title, p_default_region, p_max_members)` | authenticated | 모임 생성 + 방장 등록 + 토큰 발급 (24h 5개 제한). **방장 자동 동의 없음** |
| `tastecard_preview_gathering(p_slug, p_invite_token)` | **anon + authenticated** | 입장 전에 제목·정원·참여 인원만. **멤버가 되지 않고 계정도 만들지 않음.** 토큰이 맞은 뒤에만 제한 |
| `tastecard_begin_join_attempt(p_slug)` | authenticated | 입장 시도 기록(사용자 10분 10회·모임 10분 40회). 실패해도 기록이 남음 |
| `tastecard_join_gathering(p_slug, p_invite_token, p_consent, p_contact_consent, p_allergy_consent, p_attempt_id)` | authenticated | 토큰·차단·정원 검증 후 멤버 등록. 이미 멤버면 재동의/범위 변경. **잠금 뒤 재검증** |
| `tastecard_save_card(p_gathering, p_payload, p_consent, p_contact_consent, p_allergy_consent)` | authenticated | **기본 동의 강제** + 모순 거부 + UPSERT (분당 10회) + 필드별 동의 갱신 |
| `tastecard_set_consent(p_gathering, p_card, p_contact, p_allergy)` | authenticated(멤버) | 공유 범위를 각각 켜고 끔. 종료/만료 뒤에는 축소만 가능 |
| `tastecard_revoke_consent(p_gathering)` | authenticated(멤버) | 모든 범위 철회(호환 API) |
| `tastecard_delete_card(p_id)` | authenticated | 본인 카드만 삭제 (종료·만료 뒤에도 가능) |
| `tastecard_get_invite_token(p_gathering)` | authenticated(방장) | 방장이 자기 모임 토큰을 조회 |
| `tastecard_rotate_invite_token(p_gathering)` | authenticated(방장) | 초대 토큰 재발급, 기존 링크 무효 |
| `tastecard_kick_member(p_gathering, p_target_user)` | authenticated(방장) | **영구 차단 + 카드·민감정보 삭제 + 멤버 제거 + 토큰 재발급** (한 트랜잭션) |
| `tastecard_unban_member(p_gathering, p_target_user)` | authenticated(방장) | 차단 해제 |
| `tastecard_leave_gathering(p_gathering)` | authenticated(멤버) | 본인 탈퇴 + 내 카드 삭제. 방장 불가, 차단 없음 |
| `tastecard_close_gathering(p_gathering)` | authenticated(방장) | 종료 + **연락처·알레르기 즉시 삭제** |
| `tastecard_delete_gathering(p_gathering)` | authenticated(방장) | 카드까지 삭제 |
| `tastecard_policy()` | **anon + authenticated** | 처리방침 버전·보존기간·문의처(개인정보 없음) |
| `tastecard_purge_expired_sensitive()` | **service_role** | 만료 모임의 민감정보 삭제 |
| `tastecard_cleanup_expired()` | **service_role** | 만료 7일 뒤 모임 삭제 + 기록 정리 |
| `tastecard_cleanup_orphan_anon_users(p_dry_run)` | **service_role** | 90일 지난 익명 계정 중 모임 소유·참여가 없는 계정 정리 |
| `tastecard_audit_function_privileges()` | **service_role** | 함수별 PUBLIC/anon/authenticated/service_role 실행 권한 감사 |

모두 `SECURITY DEFINER` + `SET search_path = public, pg_temp` 입니다.
**내부 전용 함수**(`tastecard_rate_check`, `tastecard_require_uid`, `tastecard_clean_text`, `tastecard_clean_array`, `tastecard_only_non_alcohol`, `tastecard_log_consent`, `tastecard_consent_version`, `tastecard_gathering_writable`)는
`PUBLIC`·`anon`·`authenticated` 모두 실행할 수 없습니다.
RLS 정책이 부르는 `tastecard_is_host`·`tastecard_is_member`·`tastecard_can_read_card`·`tastecard_can_read_contact`·`tastecard_can_read_allergy` 만 authenticated 에게 열려 있습니다.

### RLS

```sql
-- 내가 멤버인 모임방만
using (exists (select 1 from gathering_members m
               where m.gathering_id = gatherings.id and m.user_id = auth.uid()))
-- 카드: 주인이 기본 명함 공유에 동의한 경우에만 다른 멤버에게
using (public.tastecard_can_read_card(cards.gathering_id, cards.owner_id))
-- 연락처: 주인이 연락처 공유에 동의한 경우에만
using (public.tastecard_can_read_contact(card_contact.gathering_id, card_contact.owner_id))
-- 알레르기: 주인이 알레르기 공유에 동의한 경우에만
using (public.tastecard_can_read_allergy(card_allergy.gathering_id, card_allergy.owner_id))
-- 멤버 목록은 본인 또는 방장
using (user_id = auth.uid() or public.tastecard_is_host(gathering_members.gathering_id))
-- 차단 목록·초대 토큰은 방장만
using (public.tastecard_is_host(gathering_bans.gathering_id))
using (public.tastecard_is_host(gathering_invites.gathering_id))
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
| 입장 시도 | 사용자 10분 10회 · 모임 10분 40회 (실패 포함) |

서버는 제어문자와 HTML 태그를 제거하고, 클라이언트는 `esc()` 로 다시 이스케이프합니다(이중 방어).

### 권한 관리 원칙

- `public` 스키마 **전체 함수 권한을 일괄 회수하지 않습니다.** Supabase 내부 함수·확장 함수에 영향을 주지 않기 위해서입니다.
- 대신 함수마다 `REVOKE`/`GRANT` 를 명시합니다.
- `CREATE FUNCTION`/`ALTER FUNCTION` 이벤트 트리거(`tastecard_protect_new_functions_trg`)가
  새로 만든 함수의 PUBLIC/anon/authenticated 실행 권한을 자동으로 회수합니다.
  **새 RPC 는 반드시 `GRANT EXECUTE` 를 명시**하세요.
- 점검: `select * from public.tastecard_audit_function_privileges();` (service_role)

---

## 개인정보 처리

| 범위 | 기본값 | 누가 보나 | 통계 |
|---|---|---|---|
| 기본 명함(이름·취향) | 참여·저장 시 동의 필요 | 같은 모임방 멤버 | 포함 |
| 연락처 | **비공개** | 주인 + 연락처 동의한 같은 모임방 멤버 | 미포함 |
| 알레르기 | **비공개** | 주인 + 알레르기 동의한 같은 모임방 멤버 | 동의자만 포함, 비공개는 ‘비공개’로 집계 |

- 동의·철회는 **모임방 단위**이며, 각 항목의 시각과 정책 버전을 `gathering_members` 에 남깁니다.
- 철회하면 서버 API 응답·다른 참석자 화면에서 즉시 사라집니다. 이미 복사·저장·전달된 이미지·링크는 회수할 수 없습니다.
- 모임 종료 시 연락처·알레르기를 서버에서 즉시 삭제합니다.
- 보관: 모임 30일 → 만료 시 민감정보 삭제 → 만료 7일 뒤 전체 삭제.
- 브라우저 자동 저장 초안에는 연락처·알레르기를 남기지 않으며, **내 카드** 화면에서 카드·초안을 지울 수 있습니다.
- 처리방침 안내는 앱 하단 **개인정보 안내**에서 볼 수 있고, 문안은 `docs/privacy-policy.md` 에 있습니다(법률 검토 전).

---

## 마이그레이션

`supabase_schema.sql` 은 v1·v2.2 테이블이 이미 있어도 그대로 실행됩니다(여러 번 실행 안전).

1. **v1 잔재 제거** — `tastecard_save_card(uuid,text,jsonb)`, `tastecard_delete_card(uuid,text)`,
   `tastecard_save_card(uuid,jsonb)`, 구 3인자 `tastecard_join_gathering` 을 지우고 `cards.client_id` 를 제거합니다.
2. **토큰 분리** — `gatherings.invite_token` 값을 `gathering_invites` 로 옮긴 뒤 컬럼을 제거합니다.
3. **민감정보 분리** — `card_private`(또는 v1 `cards.contact/allergies/allergy_none`)를
   `card_contact`·`card_allergy` 로 옮기고 원본을 제거합니다.
4. **동의 단일 출처** — `cards.consent_shared/version/consented_at` 을 `gathering_members` 로 정리합니다.
   - 멤버에 동의 기록이 없고 카드에만 있으면 카드 값을 옮깁니다.
   - 양쪽 기록이 충돌하면 **더 제한적인 false** 를 유지하고 `tastecard_consent_migrations` 에 감사 기록을 남깁니다.
   - 이후 `cards` 에서 동의 컬럼을 제거합니다.
5. **무결성** — 카드 소유자가 멤버가 아니면 멤버로 보강한 뒤 복합 FK(CASCADE)를 추가합니다.
6. **권한** — 파일 끝에서 함수별 권한을 다시 부여하고, 새 함수 기본 차단 트리거를 겁니다.

> v1 시절 서버에 저장된 모임/카드는 소유자(auth uid)를 알 수 없어 접근할 수 없습니다(임의 owner 부여).
> 남겨야 하는 카드는 v1 의 `#card=…` 공유 링크로 열어 백업하세요.
> 앱의 `localStorage` 데모 데이터는 최초 실행 시 v4 구조로 옮겨집니다.

### 만료 정리 자동화 (pg_cron)

`tastecard_purge_expired_sensitive()`·`tastecard_cleanup_expired()` 는 `service_role` 전용입니다.
SQL Editor(또는 DB 관리자)에서:

```sql
create extension if not exists pg_cron;
select cron.schedule('tastecard-purge-sensitive', '7 4 * * *',
  $$ select public.tastecard_purge_expired_sensitive() $$);
select cron.schedule('tastecard-cleanup', '17 4 * * *',
  $$ select public.tastecard_cleanup_expired() $$);
```

익명 계정 정리는 먼저 dry-run 으로 확인하세요.

```sql
select public.tastecard_cleanup_orphan_anon_users(true);
```

---

## 검증 기록

실제 Chromium(Playwright)과 실제 PostgreSQL 엔진으로 자동 검증했습니다.

```bash
python3 -m http.server 8811 &            # 저장소 루트에서
pip install -r tests/requirements.txt
python3 tests/sql/run_sql_tests.py       # 296 checks (PGlite)
python3 tests/e2e.py                     # 370 checks (Chromium)
python3 tests/concurrency/run_concurrency_tests.py  # 27 checks (real PostgreSQL, multi-session)
```

**로컬 693 checks** (296 + 370 + 27) + **서울 실환경 273 checks** (REST 144 · 모바일 E2E 129) = **966 checks, 실패 0**
(2026-12-18 — Turnstile 연동 준비 15 checks 추가 · v2.4 기능 회귀 재확인)

- **스키마 296** — 문법·재실행 · v1/구 시그니처 제거 · 테이블/컬럼/제약 · **함수별 권한(내부 함수 authenticated/anon 불가, 공개 RPC 만 authenticated)** · 새 함수 기본 차단 트리거 · 감사 RPC · default-deny 재현 · 처리방침 RPC · 모임 개설 5/24h · 정원 2~200 · **입장 시도 기록·실패 포함·10회 제한** · 잘못된 토큰/차단/종료/만료/정원 · **동의 단일 출처** · **연락처/알레르기 분리 RLS·직접 조회 차단** · 필드별 철회·재동의 · 기본 공유 철회 시 카드 자체 비노출 · 알레르기 모순 22023 · 논알코올 · **복합 FK CASCADE(유령 카드 방지)** · 잠금 순서 정적 검증 · 종료 시 민감정보 삭제 · 만료/7일 정리 · 익명 계정 정리(소유 모임 보호) · **v1→v2.3·v2.2→v2.3 마이그레이션** · Realtime 발행 범위
- **브라우저 370** — 7항목 폼·5구획·모순 확인·논알코올·XSS · 내 카드 PNG/링크/텍스트 민감정보 기본 제외·선택 포함 · **모임방 타인 카드 내보내기 제거·공유 카드 재공유 시 민감정보 강제 제외** · **기본/연락처/알레르기 분리 동의** · **비공개 알레르기 통계 제외/‘비공개’ 집계** · 철회 즉시 반영 · **모임 요약 이름+알레르기·초대 링크 기본 제외** · **알레르기 외부 공유 확인 모달** · 개인정보 안내 · 초안 민감정보 미저장/로컬 삭제 · **초대 토큰 주소창 제거** · **입장 전 미리보기(멤버가 되지 않음)** · 방장만 초대 패널 · 재발급/내보내기 시 토큰 회전·영구 차단·해제 · 종료 시 민감정보 삭제 · CSP/Referrer/SRI · **지연 인증(init 은 로그인 안 함)** · 세션 유실/멀티 탭 1회 로그인 · Realtime cards 구독·탭 복귀/온라인/20초 재조회 · 내부 오류 문구 숨김 · 공유 링크 자료형/길이 검증 · **v2.4: 외부 폰트·CDN 참조 0건(파일·CSP·실제 요청) · 네 폰트 로컬 로드 · SDK 무결성 해시 일치 · 원본/사본 저장 범위 기본값·선택 동작 · 다른 모임 교차 누수 0건 · 종료·나가기·강제 퇴장·익명 세션 초기화 뒤에도 개인 원본 유지** · **Turnstile 준비 15건: 미설정 시 기존 동작 그대로(토큰 옵션 없음) · getToken 훅 · siteKey 자동 로더(위젯 옵션·화면 밖 컨테이너) · 오류/지연 시 fail-soft·timeout · 토큰 없으면 서버 호출 없이 captcha_failed · 실패 뒤 위젯 초기화 · CSP 예외 범위**
- **동시성 27** — 저장↔철회, 철회↔저장, **강제 퇴장↔입장(유령 멤버 없음)**, 정원 마지막 자리 경쟁, 토큰 재발급↔입장, 저장/철회 반복(교착 없음)
- 콘솔/페이지 오류 0건

> PGlite 는 단일 연결이라 행 잠금 경쟁을 재현할 수 없습니다. 그래서 `tests/concurrency/` 가
> 실제 PostgreSQL 서버를 띄워 **여러 연결**로 경쟁을 검증합니다. CI 에서도 같은 스크립트를 실행합니다.

---

## 알려진 한계 / 다음 단계

- 익명 세션은 브라우저에 묶입니다. 브라우저 데이터를 지우면 **내 카드를 수정·삭제할 수 없습니다**
  (앱이 안내 배너로 알리고 링크 복사 백업을 권합니다). 계정 연결(이메일 매직링크)로 이어받는 기능은 다음 단계입니다.
- 익명 인증 특성상 브라우저를 바꾸거나 데이터를 지운 같은 사람의 재입장을 **완전히** 막을 수 없습니다.
  강제 퇴장은 익명 UID 기준의 영구 차단 + 초대 토큰 재발급이며, 입장 승인제·정식 회원가입은 이번 버전에 없습니다.
- 모임방 삭제는 방장만 가능하며 되돌릴 수 없습니다.
- 이미지 저장은 iOS에서 길게 눌러 ‘사진에 저장’하는 방식(모달 안내)입니다.
- 공유 링크(`#card=…`)는 카드 내용을 Base64 로 담은 것으로 **암호화가 아닙니다**. 링크를 가진 사람은 내용을 볼 수 있고 다시 전달할 수 있습니다. 그래서 연락처·알레르기는 기본으로 빼고, 넣을 때만 선택합니다.
- 동의를 철회해도 **내 카드 데이터 자체는 남습니다**(상대에게만 가려집니다). 완전 삭제는 ‘카드 삭제’ 또는 ‘모임 나가기’입니다.
- 데모 모드는 탭마다 다른 사람으로 동작하므로, 같은 탭을 새로고침하면 같은 사람입니다.
- CAPTCHA(Turnstile)는 **연동 코드·CSP·테스트까지 준비됐고**, 실제 키(Site Key·Secret Key)만 넣으면 동작합니다.
  키가 없으므로 **실환경 통과는 아직 검증하지 못했습니다**(미결). Supabase 에서 CAPTCHA 를 켠 뒤에는 익명 로그인도 토큰이 필요하므로, `config.js` 의 `CAPTCHA.siteKey` 를 **반드시 함께** 채워야 합니다.
- pg_cron·실제 Supabase 프로젝트 연결은 운영 환경에서 한 번 더 확인해야 합니다(테스트는 구조·권한까지 검증).
- 법적 고지 문안(`docs/privacy-policy.md`)은 **법률 검토 전 초안**입니다. 운영 전 문의처·사업자 정보·국외 이전을 확정하세요.

다음 단계로는 ① 계정 연결로 카드 이어받기, ② 입장 승인제, ③ 메뉴 추천(좋아요 교집합 + 알레르기 제외), ④ 카드 OG 이미지, ⑤ 모임 만료 임박 알림이 자연스럽습니다.

---

## 라이선스

- QR: [qrcode-generator](https://github.com/kazuhikoarase/qrcode-generator) — MIT (Kazuhiko Arase)
- 폰트: 각 폰트의 라이선스(Google Fonts / Pretendard — SIL Open Font License)
