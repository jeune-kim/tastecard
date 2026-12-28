# PGlite vendored (test-only) — `@electric-sql/pglite@0.6.4`

TasteCard v3 SQL 보안 스위트(`tests/sql/run_v3_*.py`, PGlite 6스위트)가 **동적 CDN 다운로드 없이**
고정 버전으로 동작하도록 npm 공식 레지스트리 tarball 에서 그대로 복사해 둔 **테스트 전용** 사본입니다.
(`CI-B05` · PO 승인 `D6` · 2026-12-27)

> **운영 앱 번들(`v3/`, `index.html`, `app.js`, `storage.js`, `config.js`, `styles.css`, `preview/`)은
> 이 디렉터리를 참조하지 않습니다.** `tests/sql/harness.html` 만 `dist/index.js` 를 상대 경로로 import 합니다.

## 1. 출처 (2026-12-27 KST 조회 · npm registry 메타데이터)

| 항목 | 값 |
|---|---|
| 패키지 | `@electric-sql/pglite` |
| 정확한 버전 | **`0.6.4`** (레지스트리 `dist-tags.latest`, 2026-12-27 조회) |
| 라이선스 | **Apache-2.0** (`package.json` → `"license": "Apache-2.0"`, `LICENSE` 동봉) |
| 레지스트리 메타데이터 | `https://registry.npmjs.org/@electric-sql/pglite/0.6.4` |
| 공식 tarball URL | `https://registry.npmjs.org/@electric-sql/pglite/-/pglite-0.6.4.tgz` |
| tarball 무결성 (npm `dist.integrity`, SHA-512) | `sha512-iRuBmkwJ0/vjJ9YQDJC1kk5s1eZI+hiNE9bvLXF7FaO0nvLyYc31l4sek+oDmBkBYz8rJp/XK6gg3SnTdNs0vQ==` |
| tarball SHA-256 (다운로드 파일 실측) | `d148a7fdf80d9268334514679fb33dda91e3c7e6693bbedc4475e26b4e5da855` |
| tarball SHA-1 (`dist.shasum`) | `b2a190ff075bdd5c0c581d0747eb105be0d3646a` |
| provenance / attestation | `https://registry.npmjs.org/-/npm/v1/attestations/@electric-sql%2fpglite@0.6.4` (SLSA provenance v1) |
| 홈페이지 / 저장소 | `https://pglite.dev` · `https://github.com/electric-sql/pglite` |
| tarball 크기 / 파일 수 | 9,635,141 bytes · 333 files (`dist.unpackedSize` 27,382,214) |

- 다운로드한 tarball 의 SHA-512(base64)를 계산해 레지스트리 `dist.integrity` 와 **일치 확인** 후 압축을 풀었습니다.
- 벤더링한 모든 JS/WASM/data 파일은 **같은 tarball 한 개**에서 추출했습니다(버전 혼재 0).
  `0.6.4/package.json` 의 `version` 필드도 `0.6.4` 입니다.
- 원본 파일은 **수정하지 않았습니다**(바이트 동일 · Apache-2.0 §4(b) 변경 표시 의무 미해당).

## 2. LICENSE · NOTICE (Apache-2.0 재배포 조건)

- `0.6.4/LICENSE` — npm tarball 에 포함된 Apache License 2.0 원문을 그대로 보존했습니다(§4(a) 라이선스 사본 제공).
- **NOTICE 파일: 업체 tarball 에 NOTICE 파일이 없습니다** (`tar -tzf` 333개 전체 확인 — `LICENSE` 만 존재).
  Apache-2.0 §4(d) 는 배포물에 NOTICE 가 있는 경우에만 그 내용을 보존하도록 하므로, 보존할 NOTICE 는 없습니다.
  (그래도 원 출처를 이 README 에 기록합니다 — 패키지명·버전·tarball URL·무결성 값.)
- 원본 파일 내 저작권 고지가 별도로 들어 있지 않음(무수정 복사본이므로 고지 제거 없음).

## 3. 벤더링 범위 (브라우저 ESM 코어만 · 테스트 하네스가 실제로 쓰는 파일)

`tests/sql/harness.html` 은 `import { PGlite } from '../vendor/pglite/0.6.4/dist/index.js'` 로 로드합니다.
`dist/index.js` 에서 정적 import 를 따라가면 아래 파일에 닿고, 그중 `chunk-CN4FP43F.js` 가
`pglite.wasm` · `pglite.data` · `initdb.wasm` 을 `import.meta.url` 상대 경로로 요청합니다.

```
0.6.4/LICENSE
0.6.4/package.json
0.6.4/dist/index.js
0.6.4/dist/chunk-*.js (9개: 3LNCYGQA · 7UUTIDJI · BVTJVUF5 · CN4FP43F · I3XONW5N · M6BQQ6KB · QYLHZBC4 · TOAXALXS · YUK7XDDU)
0.6.4/dist/pglite.wasm
0.6.4/dist/pglite.data
0.6.4/dist/initdb.wasm
0.6.4/dist/fs/*.js (5개: base · memfs-frontend · memfs2opfs · nodefs · opfs-ahp)
0.6.4/dist/worker/index.js
```

**포함하지 않은 것(의도적)**: `*.map`, `*.d.ts`/`*.d.cts`, `*.cjs`(Node 전용), `node-postgres/`, `live/`,
`contrib/*.js` + 확장 `*.tar.gz`(미사용 확장), `pglite.js`(미사용 대체 엔트리), `initdb.js`(Node 초기화용).
테스트 하네스는 기본 `new PGlite()`(MemoryFS · 확장 없음)만 사용하므로 위 코어만으로 충분합니다.
(LICENSE / NOTICE 요건과 무결성은 쓰지 않는 확장 팩에 대해 대상이 아닙니다.)

## 4. 무결성 검증 (CI 필수 스텝 · F07)

```bash
python3 tests/sql/verify_pglite_integrity.py      # 기본: 이 디렉터리 (tests/vendor/pglite)
python3 tests/sql/verify_pglite_integrity.py --root /path/to/copy   # 변조 시뮬레이션용
```

- `SHA256SUMS.txt` — 벤더링한 **모든 파일**(JS · WASM · data · LICENSE · package.json · README)의 SHA-256 목록.
  파일 경로는 이 디렉터리(`tests/vendor/pglite/`) 기준 상대 경로입니다.
- 검증 스크립트는 ① 각 파일 SHA-256 일치 ② 누락 파일 0 ③ 목록 밖 파일(예: 몰래 넣은 파일) 0
  ④ `package.json` 의 `name`/`version`(`@electric-sql/pglite` · `0.6.4`) 일치 ⑤ 핵심 런타임 파일 존재
  ⑥ `tests/sql/harness.html` 이 외부 PGlite URL(`cdn.jsdelivr.net` 등)을 참조하지 않고 로컬 사본만 import
  를 확인하고, **하나라도 어긋나면 exit 1**(GitHub `::error::` 주석 출력)로 CI 를 실패시킵니다.

## 5. 갱신 방법 (버전 올릴 때)

1. 위 레지스트리 메타데이터에서 새 버전의 `dist.integrity`(SHA-512)를 확인합니다.
2. tarball 을 받아 SHA-512 를 대조합니다(같은 값이어야만 진행).
3. 새 버전 디렉터리(`tests/vendor/pglite/<new>/`)에 같은 범위로 복사하고, `tests/sql/harness.html` 의 import 경로와
   `tests/sql/verify_pglite_integrity.py` 의 `EXPECTED_VERSION` 을 함께 바꿉니다.
4. `SHA256SUMS.txt` 를 다시 만들고 6개 SQL 스위트를 다시 돌립니다.
5. 이 README 의 표(출처·해시)를 갱신합니다.
