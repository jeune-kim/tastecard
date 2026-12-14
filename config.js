/* ============================================================
   TasteCard — configuration
   ------------------------------------------------------------
   1) Supabase를 쓰지 않으면 아래 두 값을 비워 두세요.
      → 로컬(데모) 모드로 100% 동작합니다. 데이터는 이 브라우저의
        localStorage 에만 저장되고, 같은 브라우저의 여러 탭끼리
        실시간으로 동기화됩니다.

   2) 실제 다중 사용자 모드로 전환하려면 Supabase 프로젝트를 만들고
      supabase_schema.sql 을 실행한 뒤, 아래 두 값을 채우세요.
      → 새로고침 즉시 실제 DB + Realtime 모드로 전환됩니다.
   ============================================================ */
window.TASTECARD_CONFIG = {
  // 예: "https://abcdefghijklm.supabase.co"
  SUPABASE_URL: "",

  // Supabase → Project Settings → API → anon public key
  // (anon key는 공개되어도 되는 키입니다. RLS 정책이 쓰기를 제한합니다.)
  SUPABASE_ANON_KEY: "",

  // 배포 주소를 고정하고 싶을 때만 입력하세요. 비우면 현재 주소를 사용합니다.
  // 예: "https://tastecard.vercel.app"
  PUBLIC_BASE_URL: "",

  // 명함 하단에 찍히는 도시 (NO. 012 · SEOUL)
  CITY: "SEOUL",

  // 홈 화면에 보이는 예시 카드. 자유롭게 바꾸세요.
  SAMPLE_CARD: {
    nameKo: "이서윤",
    nameEn: "Seo-yun Lee",
    likes: ["이탈리안", "사시미·일식", "와인 페어링", "담백한 한식", "해산물"],
    avoids: ["고수", "과하게 매운 음식"],
    notes: ["소식 선호", "조용한 자리 선호"],
    into: ["전시·미술", "와인 공부", "일본 여행", "재즈바"],
    regions: ["강남·서초", "한남·이태원"],
    role: "",
    contact: "",
    theme: "ivory"
  }
};
