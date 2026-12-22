# TasteCard v3 CI 자동화 제안 (Stage 4B.3 개정 · 짚희 P1-9)

- 작성: 2026-12-23 (픽희) · 브랜치 `feat/v3.0`
- **이번 작업에서는 `.github/workflows/ci.yml` 을 수정하지 않았습니다.** 이 문서는 제안서입니다.
- 현재 `ci.yml` 은 v2.4 스위트 3개(`run_sql_tests.py`, `e2e.py`, `run_concurrency_tests.py`)만 실행합니다. 아래는 v3 스위트(어댑터 · UI 브라우저 · PGlite SQL · 실제 PostgreSQL 동시성)를 추가하기 위한 구체안입니다.

## 1. 현재 CI 기준선

`.github/workflows/ci.yml` (무변경):

| 항목 | 값 |
|---|---|
| 트리거 | `push` (`main`, `feat/v3.0`) · `pull_request` |
| runner | `ubuntu-latest` · `timeout-minutes: 30` |
| python | 3.12 (`actions/setup-python@v5`, pip cache) |
| 의존성 | `tests/requirements.txt` = `playwright==1.66.0` · `psycopg2-binary==2.9.13` · `pgserver==0.1.4` |
| 브라우저 | `python -m playwright install --with-deps chromium` |
| 정적 서버 | `python -m http.server 8811 --bind 127.0.0.1 &` + curl 대기 루프 |
| 아티팩트 | 실패 시 `tests/shots/` |

v3 스위트가 추가로 쓰는 환경변수·산출물:

| 스위트 | 필요한 환경변수 | 산출물 |
|---|---|---|
| `tests/v3/adapter_browser.py` · `host_bridge_browser.py` · `storage_otp_browser.py` | `TC_BASE=http://127.0.0.1:8811` (localhost 라우트 가로채기 회피) | — |
| `tests/v3/stage4b3_ui_browser.py` | `TC3_BASE=http://127.0.0.1:8811/v3/index.html` · 선택 `TC3_SHOTS=<dir>` | `tests/v3/stage4b3_results.json` · 스크린샷 |
| `tests/sql/run_v3_sql_tests.py` · `run_v3_stage3_tests.py` · `run_v3_stage4b3_migration_tests.py` | 없음 (정적 서버 8811 · PGlite 는 jsDelivr CDN 에서 내려받음 → 네트워크 필요) | — |
| `tests/concurrency/run_v3_concurrency_tests.py` · `run_v3_stage4b3_concurrency_tests.py` | 없음 (`pgserver` 번들 PostgreSQL 자동 기동 · Ubuntu runner 에서는 NSS wrapper 불필요) | — |
| `node --test tests/v3/adapter.test.mjs` (선택) | `actions/setup-node@v4` (node 22) | — |

## 2. 제안: 새 워크플로 `v3-ci.yml` (기존 `ci.yml` 무변경)

기존 v2.4 job 은 그대로 두고, v3 전용 워크플로를 **별도 파일**로 추가하는 안이 가장 안전합니다(실패 영향 분리 · path 필터로 v2.4-only PR 비용 절감). v2.4 job 과 같은 파일에 job 을 붙이는 변형도 가능합니다(§4).

```yaml
name: TasteCard v3 CI

on:
  push:
    branches: ['feat/v3.0']
    paths:
      - 'v3/**'
      - 'tests/v3/**'
      - 'tests/sql/**'
      - 'tests/concurrency/**'
      - 'migrations/v3.0/**'
      - 'supabase_schema.sql'
      - 'tests/requirements.txt'
      - '.github/workflows/v3-ci.yml'
  pull_request:
    paths:
      - 'v3/**'
      - 'tests/v3/**'
      - 'tests/sql/**'
      - 'tests/concurrency/**'
      - 'migrations/v3.0/**'
      - 'supabase_schema.sql'
      - 'tests/requirements.txt'
      - '.github/workflows/v3-ci.yml'

jobs:
  v3-browser:
    name: v3 — adapter · host bridge · OTP · UI (Chromium)
    runs-on: ubuntu-latest
    timeout-minutes: 25
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: '3.12'
          cache: pip
      - name: Install test dependencies
        run: |
          python -m pip install --upgrade pip
          pip install -r tests/requirements.txt
          python -m playwright install --with-deps chromium
      - name: Start static server
        run: |
          python -m http.server 8811 --bind 127.0.0.1 > /tmp/tastecard-http.log 2>&1 &
          for i in $(seq 1 30); do
            curl -fsS http://127.0.0.1:8811/index.html > /dev/null && break
            sleep 1
          done
      - name: v3 adapter contract (browser runner — adapter_cases.js)
        env:
          TC_BASE: http://127.0.0.1:8811
        run: python tests/v3/adapter_browser.py
      - name: v3 host bridge
        env:
          TC_BASE: http://127.0.0.1:8811
        run: python tests/v3/host_bridge_browser.py
      - name: v3 storage OTP (mock)
        env:
          TC_BASE: http://127.0.0.1:8811
        run: python tests/v3/storage_otp_browser.py
      - name: v3 Stage 4B.3 UI regression (Chromium)
        env:
          TC3_BASE: http://127.0.0.1:8811/v3/index.html
          TC3_SHOTS: tests/v3/shots_stage4b3
        run: python tests/v3/stage4b3_ui_browser.py
      - name: Upload v3 failure artifacts
        if: failure()
        uses: actions/upload-artifact@v4
        with:
          name: tastecard-v3-browser-artifacts
          path: |
            tests/v3/stage4b3_results.json
            tests/v3/shots_stage4b3/
            /tmp/tastecard-http.log
          if-no-files-found: ignore

  v3-sql-pglite:
    name: v3 — PGlite SQL suites (v3 · stage3 · 4B.3 draft migration)
    runs-on: ubuntu-latest
    timeout-minutes: 20
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: '3.12'
          cache: pip
      - name: Install test dependencies
        run: |
          python -m pip install --upgrade pip
          pip install -r tests/requirements.txt
          python -m playwright install --with-deps chromium
      - name: Start static server
        run: |
          python -m http.server 8811 --bind 127.0.0.1 > /tmp/tastecard-http.log 2>&1 &
          for i in $(seq 1 30); do
            curl -fsS http://127.0.0.1:8811/tests/sql/harness.html > /dev/null && break
            sleep 1
          done
      - name: v3 SQL suite (applies Stage 4B.3 draft after boot)
        run: python tests/sql/run_v3_sql_tests.py
      - name: v3 Stage 3 SQL suite (applies Stage 4B.3 draft after boot)
        run: python tests/sql/run_v3_stage3_tests.py
      - name: Stage 4B.3 draft migration — syntax · transaction · backfill · idempotency · rollback
        run: python tests/sql/run_v3_stage4b3_migration_tests.py

  v3-postgres-concurrency:
    name: v3 — real PostgreSQL multi-session concurrency
    runs-on: ubuntu-latest
    timeout-minutes: 20
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: '3.12'
          cache: pip
      - name: Install test dependencies
        run: |
          python -m pip install --upgrade pip
          pip install -r tests/requirements.txt
      - name: v3 Stage 3.1 concurrency regression
        run: python tests/concurrency/run_v3_concurrency_tests.py
      - name: Stage 4B.3 draft concurrency (consent withdrawal/delete ↔ snapshot · version conflicts)
        run: python tests/concurrency/run_v3_stage4b3_concurrency_tests.py

  v3-adapter-node:
    name: v3 — adapter unit (node:test · optional duplicate of browser runner)
    runs-on: ubuntu-latest
    timeout-minutes: 8
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-node@v4
        with:
          node-version: '22'
      - run: node --test tests/v3/adapter.test.mjs
```

## 3. 단계별 적용 순서 (제안)

1. **1단계(가장 작게)**: `v3-sql-pglite` job 만 추가 — Chromium 설치 불필요(단, PGlite harness 는 브라우저 페이지에서 CDN 으로 PGlite 를 받으므로 Playwright Chromium 은 여전히 필요 · `python -m playwright install --with-deps chromium`).
2. **2단계**: `v3-postgres-concurrency` 추가 — `pgserver` 번들이 실행 파일을 포함하므로 브라우저 불필요, 가장 빠르고 결정적.
3. **3단계**: `v3-browser` 추가 — UI 213 checks 가 약 1~2분, 나머지 브라우저 스위트 합계 수십 초. 전체 job 25분 timeout 여유.
4. **4단계(선택)**: `v3-adapter-node` — 어댑터 케이스는 이미 브라우저 러너에서 같은 `adapter_cases.js` 를 실행하므로 중복. `node` 미설치 환경(로컬 샌드박스)에서는 브라우저 러너만으로 충분. 빠른 피드백이 필요하면 추가.

## 4. 같은 파일(`ci.yml`)에 job 만 추가하는 변형

- 기존 `test` job(이름 유지)과 별개로 `v3-sql-pglite`·`v3-postgres-concurrency`·`v3-browser` job 을 `ci.yml` 에 나란히 두고, `if: github.ref_name == 'feat/v3.0' || github.event_name == 'pull_request'` 같은 조건 또는 path filter 를 job 에 걸 수 있습니다.
- 이 경우 기존 `test` job 의 `timeout-minutes: 30`·`tests/shots` 아티팩트 규칙은 그대로 유지하고, v3 브라우저 아티팩트는 별도 이름으로 올립니다.

## 5. 예상 실행 시간 · 비용

| job | 예상 | 비고 |
|---|---|---|
| `v3-sql-pglite` | 3~5분 | Playwright Chromium 설치(캐시 없으면 ~1분) + PGlite CDN 다운로드 + 3개 스위트 |
| `v3-postgres-concurrency` | 1~2분 | pgserver 기동 + 55 + 14 checks (동시 세션 sleep 포함) |
| `v3-browser` | 3~5분 | Chromium 기동 + 4개 브라우저 스위트 |
| `v3-adapter-node` | <1분 | 선택 |

## 6. 주의 · 리스크

- **PGlite CDN 의존**: `tests/sql/harness.html` 은 jsDelivr 에서 PGlite 를 내려받습니다. GitHub Actions 는 외부 네트워크가 있으니 동작하지만, CDN 일시 장애 시 실패할 수 있습니다. 후속으로 PGlite 번들을 테스트 벡터로 고정(로컬 vendor 파일 + SRI)하는 것을 권장합니다.
- **정적 서버 포트 충돌**: 각 job 은 별도 runner 이므로 8811 충돌 없음. 한 job 안에서 서버는 한 번만 띄우고 `TC_BASE`/`TC3_BASE` 로 라우팅합니다.
- **동시성 테스트 시간 민감도**: `lock_timeout 8s`·`statement_timeout 15s` 로 짧게끔 설계되어 있어 CI 부하에서도 15~25초 내 끝납니다. 실패 시 job 로그에 회차별 상태가 찍힙니다.
- **실제 Supabase 크리덴셜 없음**: 모든 스위트는 로컬 PGlite·로컬 pgserver·목업 어댑터만 사용합니다. CI 에 Supabase 시크릿을 넣지 않습니다.
- **v2.4 CI 영향 없음**: 새 워크플로는 path filter 로 v3 관련 파일 변경에만 돕니다(`ci.yml` 은 수정하지 않음).
- **브랜치 보호**: `feat/v3.0` → `main` 병합 전에 `v3-*` job 을 required checks 로 걸지 여부는 팀 결정.
