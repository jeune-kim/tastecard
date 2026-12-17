/* ============================================================
   TasteCard — configuration
   ------------------------------------------------------------
   1) Supabase를 쓰지 않으면 아래 두 값을 비워 두세요.
      → 로컬(데모) 모드로 100% 동작합니다. 데이터는 이 브라우저의
        localStorage 에만 저장되고, 같은 브라우저의 여러 탭끼리
        실시간으로 동기화됩니다. (탭마다 다른 참석자로 동작)

   2) 실제 다중 사용자 모드로 전환하려면
      · Supabase 프로젝트를 만들고 supabase_schema.sql (v2.3) 을 실행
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
    version: "2026-12-v2.3",
    contact: "",              // 예: "privacy@example.com"
    retentionDays: 30,
    graceDays: 7,
    legalReviewPending: true
  },

  // CAPTCHA(Turnstile 등) 연동 지점.
  // 예: CAPTCHA: { getToken: function () { return turnstile.getResponse(); } }
  // Supabase Auth 에서 CAPTCHA 를 켜면 익명 로그인에도 토큰이 필요합니다.
  CAPTCHA: null,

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
