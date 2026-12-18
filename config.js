/* ============================================================
   TasteCard — configuration
   ------------------------------------------------------------
   1) Supabase를 쓰지 않으면 아래 두 값을 비워 두세요.
      → 로컬(데모) 모드로 100% 동작합니다. 데이터는 이 브라우저의
        localStorage 에만 저장되고, 같은 브라우저의 여러 탭끼리
        실시간으로 동기화됩니다. (탭마다 다른 참석자로 동작)

   2) 실제 다중 사용자 모드로 전환하려면
      · Supabase 프로젝트를 만들고 supabase_schema.sql (v2.4) 을 실행
      · Authentication → Anonymous sign-ins 를 켜기
      · 아래 두 값을 채우기
      → 로그인 화면 없이 익명 세션이 자동으로 만들어지고,
        모임방/카드는 초대 토큰을 받은 사람에게만 보입니다.
   ============================================================ */
window.TASTECARD_CONFIG = {
  // 예: "https://abcdefghijklm.supabase.co"
  SUPABASE_URL: "",

  // Supabase → Project Settings → API → anon public key
  // (anon key는 공개되어도 되는 키입니다. RLS 정책이 쓰기를 제한합니다.)
  SUPABASE_ANON_KEY: "",

  // 자체 호스팅하는 Supabase SDK(vendor/supabase-js)의 무결성 값(SRI).
  // SDK 파일을 바꾸면 vendor/supabase-js/*.integrity.txt 와 이 값을 함께 갱신하세요.
  // (빈 문자열로 두면 무결성 검사를 끕니다 — 테스트용 스텁에서만 사용)
  SUPABASE_SDK_INTEGRITY: "sha384-Tgoms7a53eyQOCcKXlBrA1X967mm3BHK43f3979dACl74tZlLW+O85pmfCuhfUtx",

  // 개인정보 처리방침 안내에 표시할 값. 운영 전에 실제 문의처로 채우세요.
  // (법적 고지 문안은 오픈 전 별도 검토가 필요합니다.)
  PRIVACY: {
    version: "2026-12-v2.4",
    contact: "",              // 예: "privacy@example.com"
    retentionDays: 30,
    graceDays: 7,
    legalReviewPending: true
  },

  // CAPTCHA(Cloudflare Turnstile) 연동 지점.
  // ------------------------------------------------------------
  // 기본: 꺼짐(null) → 로그인 요청에 토큰을 붙이지 않습니다(지금 동작과 완전히 동일).
  // 켜는 순서:
  //   1) Cloudflare 대시보드 → Turnstile → 사이트 추가 → Site Key / Secret Key 발급
  //   2) 아래 siteKey 에 Site Key 를 넣습니다(Secret Key 는 서버·Supabase 쪽에만).
  //   3) Supabase → Authentication → Attack Protection → CAPTCHA 를 켜고
  //      Secret Key 를 입력합니다(익명 로그인에도 토큰이 필요해집니다).
  // → storage.js 가 위젯을 자동으로 붙이고, auth 요청마다 1회용 토큰을 새로 받습니다.
  // 테스트·직접 구현 사이트는 getToken 훅으로 위젯을 직접 제어할 수 있습니다.
  CAPTCHA: null,
  // CAPTCHA: {
  //   provider: "turnstile",
  //   siteKey: "",            // Turnstile Site Key (공개 값)
  //   action: "tastecard_auth",
  //   timeoutMs: 15000        // 토큰을 못 받으면 이 시간 뒤 ''로 끝나고 화면이 안내합니다
  // },

  // v3(네트워크) 블록 — 결정 전에는 전부 닫힌 값입니다(fail-closed).
  // · enabled=false 면 v3 화면·라우팅이 뜨지 않습니다(v2.4 동작 그대로).
  // · search.policy=null 이면 이름(성명) 검색은 꺼지고 핸들 검색만 허용됩니다.
  // · 정책 결정은 v3/README.md 4장의 미확정 항목과 함께 갱신하세요.
  V3: {
    enabled: false,
    schemaExpect: "3.0-stage3",
    auth: { methods: null },          // 예: ["email_otp"] — 결정 후 채웁니다
    search: { minQueryLength: 2, policy: null },
    notify: null,
    // 팔로우 요청 소개 보존: null = 서버 기본(종결 즉시 삭제). Archive 는 보존 동의(기본 false)로만 동작.
    retention: { followRequestIntroDays: null, archiveConsentDefault: false, requestTtlDays: 30 }
  },

  // 배포 주소를 고정하고 싶을 때만 입력하세요. 비우면 현재 주소를 사용합니다.
  // 예: "https://tastecard.vercel.app"
  PUBLIC_BASE_URL: "",

  // 명함 하단에 찍히는 도시 (NO. 012 · SEOUL)
  CITY: "SEOUL",

  // 홈 화면에 보이는 예시 카드. 자유롭게 바꾸세요.
  SAMPLE_CARD: {
    nameKo: "류선재",
    nameEn: "Sun-jae Ryu",
    likes: ["프렌치", "이탈리안", "사시미·일식", "와인 페어링", "스테이크"],
    avoids: ["고수", "과하게 매운 음식"],
    drinkPrefs: ["와인", "사케"],
    noAlcohol: false,
    allergies: ["갑각류"],
    allergyNone: false,
    notes: ["조용한 자리 선호"],
    into: ["여행", "전시·미술", "음악·재즈바"],
    regions: ["성수·서울숲", "한남·이태원"],
    role: "",
    contact: "",
    theme: "ivory"
  }
};
