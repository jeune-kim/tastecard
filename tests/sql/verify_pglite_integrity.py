#!/usr/bin/env python3
"""TasteCard v3 — PGlite vendoring 무결성 검증 (D6 · CI-B05 · F07).

`tests/vendor/pglite/` 에 보관한 `@electric-sql/pglite` 고정 버전 사본이
`SHA256SUMS.txt` 와 한 바이트도 다르지 않은지, 빠지거나 목록 밖 파일이 없는지,
버전 메타데이터(package.json)가 기대한 버전과 같은지, 그리고 테스트 하네스
(`tests/sql/harness.html`)가 외부 CDN 대신 로컬 사본만 import 하는지 확인합니다.

하나라도 어긋나면 GitHub Actions 주석(`::error::`)을 출력하고 **exit 1** 로 CI 를 실패시킵니다.
(실패 스킬 시나리오 **F07 — PGlite 무결성 불일치 → 보안 검사 실패** 의 근거 스텝.)

실행:
    python3 tests/sql/verify_pglite_integrity.py
    python3 tests/sql/verify_pglite_integrity.py --root /tmp/copy-of-pglite-vendor   # 변조 시뮬레이션

종료 코드:
    0  모든 검증 통과
    1  불일치/누락/목록 밖 파일/버전 불일치/하네스 외부 참조 중 하나 이상
    2  검증 자체를 실행할 수 없음(경로 없음 등)
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

EXPECTED_NAME = "@electric-sql/pglite"
EXPECTED_VERSION = "0.6.4"

# 테스트 하네스가 실제로 필요로 하는 최소 런타임 코어(누락되면 스위트가 못 돈다).
REQUIRED_FILES = [
    f"{EXPECTED_VERSION}/LICENSE",
    f"{EXPECTED_VERSION}/package.json",
    f"{EXPECTED_VERSION}/dist/index.js",
    f"{EXPECTED_VERSION}/dist/chunk-CN4FP43F.js",
    f"{EXPECTED_VERSION}/dist/pglite.wasm",
    f"{EXPECTED_VERSION}/dist/pglite.data",
    f"{EXPECTED_VERSION}/dist/initdb.wasm",
    f"{EXPECTED_VERSION}/dist/fs/memfs2opfs.js",
]

LINE_RE = re.compile(r"^([0-9a-f]{64})  (.+)$")


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def fail(msg: str) -> None:
    print(f"::error title=PGlite integrity::{msg}")


def main() -> int:
    here = Path(__file__).resolve()
    repo_root = here.parents[2]                      # <repo>/tests/sql/verify_pglite_integrity.py
    default_root = repo_root / "tests" / "vendor" / "pglite"

    ap = argparse.ArgumentParser(description="PGlite vendored files integrity check")
    ap.add_argument("--root", default=str(default_root), help="tests/vendor/pglite 디렉터리")
    ap.add_argument("--harness", default=str(repo_root / "tests" / "sql" / "harness.html"),
                    help="tests/sql/harness.html 경로")
    args = ap.parse_args()

    root = Path(args.root)
    if not root.is_dir():
        fail(f"vendor 디렉터리가 없습니다: {root}")
        return 2

    sums_path = root / "SHA256SUMS.txt"
    if not sums_path.is_file():
        fail(f"SHA256SUMS.txt 가 없습니다: {sums_path}")
        return 2

    errors = []

    # 1) SHA256SUMS.txt 파싱
    listed = {}
    for lineno, raw in enumerate(sums_path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.rstrip("\n")
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        m = LINE_RE.match(line)
        if not m:
            errors.append(f"SHA256SUMS.txt:{lineno} 형식 오류: {line[:120]!r}")
            continue
        digest, rel = m.group(1), m.group(2)
        if rel.startswith("/") or ".." in Path(rel).parts:
            errors.append(f"SHA256SUMS.txt:{lineno} 허용되지 않는 경로: {rel!r}")
            continue
        if rel in listed:
            errors.append(f"SHA256SUMS.txt:{lineno} 중복 항목: {rel}")
            continue
        listed[rel] = digest

    if not listed:
        errors.append("SHA256SUMS.txt 에 항목이 없습니다")

    # 2) 모든 목록 항목: 존재 + SHA-256 일치
    checked = 0
    for rel, expected in sorted(listed.items()):
        p = root / rel
        if not p.is_file():
            errors.append(f"누락 파일: {rel}")
            continue
        actual = sha256_of(p)
        checked += 1
        if actual != expected:
            errors.append(f"SHA-256 불일치: {rel} (expected {expected[:16]}… got {actual[:16]}…)")

    # 3) 목록 밖 파일(몰래 추가된 파일) — SHA256SUMS.txt 자신만 제외
    actual_files = set()
    for p in root.rglob("*"):
        if p.is_file():
            rel = p.relative_to(root).as_posix()
            if rel == "SHA256SUMS.txt":
                continue
            actual_files.add(rel)
    unlisted = sorted(actual_files - set(listed.keys()))
    for rel in unlisted:
        errors.append(f"목록 밖 파일(허용되지 않음): {rel}")

    # 4) 필수 코어 파일
    for rel in REQUIRED_FILES:
        if rel not in listed:
            errors.append(f"필수 파일이 SHA256SUMS.txt 에 없음: {rel}")
        elif not (root / rel).is_file():
            errors.append(f"필수 파일이 디스크에 없음: {rel}")

    # 5) 버전 일치 — package.json + 모든 벤더 파일의 버전 디렉터리
    pkg_rel = f"{EXPECTED_VERSION}/package.json"
    if (root / pkg_rel).is_file():
        try:
            pkg = json.loads((root / pkg_rel).read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001
            errors.append(f"package.json 파싱 실패: {e}")
            pkg = {}
        if pkg.get("name") != EXPECTED_NAME:
            errors.append(f"package.json name 불일치: {pkg.get('name')!r} != {EXPECTED_NAME!r}")
        if pkg.get("version") != EXPECTED_VERSION:
            errors.append(f"package.json version 불일치: {pkg.get('version')!r} != {EXPECTED_VERSION!r}")
        if str(pkg.get("license", "")).upper() != "APACHE-2.0":
            errors.append(f"package.json license 가 Apache-2.0 이 아님: {pkg.get('license')!r}")
    for rel in listed:
        if rel == "README.md":
            continue
        if not rel.startswith(EXPECTED_VERSION + "/"):
            errors.append(f"다른 버전 디렉터리 파일이 섞여 있음: {rel}")

    # 6) 테스트 하네스가 외부 CDN 이 아니라 로컬 사본만 import 하는지
    harness = Path(args.harness)
    if not harness.is_file():
        errors.append(f"harness.html 이 없습니다: {harness}")
    else:
        html = harness.read_text(encoding="utf-8")
        # ESM import 문 안에서 외부 URL 을 쓰지 않는지 (주석 문구는 허용하지 않기 위해 import 줄만 검사)
        for m in re.finditer(r"^\s*import\s+[^;\n]*?from\s+['\"]([^'\"]+)['\"]", html, re.M):
            spec = m.group(1)
            if re.match(r"^(?:https?:)?//", spec):
                errors.append(f"harness.html 이 외부 URL 에서 import 합니다: {spec}")
        local_spec = f"vendor/pglite/{EXPECTED_VERSION}/dist/index.js"
        if local_spec not in html:
            errors.append(f"harness.html 이 로컬 벤더 경로를 import 하지 않습니다: {local_spec}")
        for bad in ("cdn.jsdelivr.net/@electric-sql/pglite", "unpkg.com/@electric-sql/pglite",
                    f"npm/@electric-sql/pglite@", "esm.sh/@electric-sql/pglite"):
            if bad in html:
                errors.append(f"harness.html 에 외부 CDN 참조가 남아 있습니다: {bad}")

    # 7) 운영 번들에 테스트 벤더 참조가 없는지 (tests/vendor 경로 문자열 검색)
    prod_hits = []
    prod_targets = [repo_root / "index.html", repo_root / "app.js", repo_root / "storage.js",
                    repo_root / "config.js", repo_root / "styles.css"]
    for d in (repo_root / "v3", repo_root / "preview"):
        if d.is_dir():
            prod_targets += [p for p in d.rglob("*") if p.is_file() and p.suffix in (".html", ".js", ".css")]
    for p in prod_targets:
        if not p.is_file():
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if "vendor/pglite" in text:
            prod_hits.append(str(p.relative_to(repo_root)))
    for rel in prod_hits:
        errors.append(f"운영 번들이 테스트용 PGlite 벤더 경로를 참조합니다: {rel}")

    if errors:
        for e in errors:
            fail(e)
        print(f"PGlite integrity: FAIL ({len(errors)} errors · listed={len(listed)} verified={checked} unlisted={len(unlisted)})")
        return 1

    print(f"PGlite integrity: PASS — {checked} files SHA-256 일치 · 목록 밖 0 · "
          f"@electric-sql/pglite@{EXPECTED_VERSION} (Apache-2.0) · harness=local vendor")
    return 0


if __name__ == "__main__":
    sys.exit(main())
