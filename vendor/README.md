# vendor/ — 자체 호스팅 자원

TasteCard 는 폰트와 Supabase JS SDK 를 외부 CDN 이 아니라 이 저장소에서 직접 제공합니다.
페이지를 열 때 외부 폰트·CDN 요청이 하나도 발생하지 않습니다(2026-12-17 v2.4 2단계).

## 폰트 (WOFF2 · unicode-range 서브셋 그대로 사용)

| 폰트 | 파일 | 용량 | 라이선스 | 원본 |
| --- | --- | --- | --- | --- |
| Bodoni Moda (variable, 400–900 · italic) | `fonts/bodoni-moda/` 8개 | 290 KB | SIL Open Font License 1.1 (`fonts/bodoni-moda/OFL.txt`) | Google Fonts · https://github.com/google/fonts/tree/main/ofl/bodonimoda |
| Hahmlet (variable, 200–800) | `fonts/hahmlet/` 92개 | 1.8 MB | SIL Open Font License 1.1 (`fonts/hahmlet/OFL.txt`) | Google Fonts · https://github.com/google/fonts/tree/main/ofl/hahmlet |
| JetBrains Mono (variable, 300–600) | `fonts/jetbrains-mono/` 6개 | 84 KB | SIL Open Font License 1.1 (`fonts/jetbrains-mono/OFL.txt`) | Google Fonts · https://github.com/google/fonts/tree/main/ofl/jetbrainsmono |
| Pretendard Variable (dynamic subset, 45–920) | `fonts/pretendard/` 92개 | 2.8 MB | SIL Open Font License 1.1 (`fonts/pretendard/OFL.txt`) | orioncactus/pretendard v1.3.9 · https://github.com/orioncactus/pretendard |

- `fonts/fonts.css` 가 `@font-face` 를 모두 담고 있고, `index.html` 은 이 파일 하나만 불러옵니다.
- Google Fonts · Pretendard CDN 이 제공하던 `unicode-range` 서브셋을 **그대로** 옮겼기 때문에,
  브라우저는 화면에 실제로 쓰인 글자가 든 조각만 내려받습니다. (예: 랜딩 1회 방문 시 Pretendard 12~30 KB)
- 한국어 전체를 한 파일로 합치면 2 MB가 넘지만, 서브셋을 유지해 초기 로딩을 가볍게 두었습니다.
- 폰트 파일은 빌드 시점에 내려받은 것을 그대로 두었고, 런타임에는 어떤 외부 요청도 하지 않습니다.

## Supabase JS SDK

| 항목 | 값 |
| --- | --- |
| 패키지 | `@supabase/supabase-js@2.48.1` (UMD `dist/umd/supabase.js`) |
| 파일 | `supabase-js/supabase-js-2.48.1.min.js` (110 KB) |
| 라이선스 | MIT (`supabase-js/LICENSE`) · 의존 패키지 목록은 `supabase-js/PACKAGE.json` |
| 무결성 | `supabase-js/supabase-js-2.48.1.integrity.txt` (SHA-256 · SHA-384 · SRI) |
| 로딩 | `storage.js` 가 Supabase 모드에서만 `vendor/supabase-js/...` 를 지연 로드하고 `integrity`(SRI) 를 검사합니다 |

SDK 를 다른 버전으로 올리면 **세 곳**을 함께 고쳐야 합니다.

1. `vendor/supabase-js/` 의 파일과 `*.integrity.txt`
2. `storage.js` 의 `SDK_URL` · `SDK_INTEGRITY`
3. `config.js` 의 `SUPABASE_SDK_INTEGRITY`

`tests/e2e.py` 가 세 값과 실제 파일 해시가 일치하는지 매번 검사합니다.

## QR 코드

| 항목 | 값 |
| --- | --- |
| 파일 | `qrcode.js` (초대 링크 QR 생성, `vendor/qrcode.js`) |
| 라이선스 | MIT, Copyright (c) 2009 Kazuhiko Arase — `qrcode/LICENSE` |

## 외부로 나가는 요청 (v2.4 2단계 기준)

| 대상 | 허용 여부 | 비고 |
| --- | --- | --- |
| Supabase API (`https://*.supabase.co`, `wss://*.supabase.co`) | 허용 | 모임·카드 저장, Realtime. `config.js` 에 URL 이 있을 때만 |
| Cloudflare Turnstile (`challenges.cloudflare.com`) | 예정 | 4단계에서 `CAPTCHA.getToken` 과 함께 CSP 에 추가 |
| Google Fonts · jsDelivr · 기타 CDN | **없음** | 이 폴더의 자체 호스팅으로 대체 |
| 광고·분석·추적 SDK | 없음 | 사용하지 않습니다 |
