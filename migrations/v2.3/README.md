# v2.3 — 보안·개인정보·운영 안정성

적용 파일: `../../supabase_schema.sql` (전체 실행, idempotent)
적용 일: 2026-12-15
스키마 버전: `2.3` (`public.tastecard_schema_versions`)

## 무엇이 바뀌나

| P0 | 변경 | 새 구조 |
|---|---|---|
| 1 | 함수 권한을 함수별로 명시 | 내부 헬퍼(`rate_check`, `require_uid`, `clean_text` …)는 PUBLIC/anon/authenticated 실행 불가. 공개 RPC 만 authenticated, 처리방침만 anon. 새 함수는 이벤트 트리거로 기본 차단 |
| 2 | 동의 단일 출처 | `gathering_members` 의 `consent_shared`·`consent_contact`·`consent_allergy`·`consent_version`·`policy_version`·`consented_at`·`contact_consented_at`·`allergy_consented_at`·`revoked_at`. `cards.consent_*` 제거 |
| 3 | 공개 범위 분리 | `card_contact`(연락처) / `card_allergy`(알레르기) 분리 + 각각 RLS. 기본 명함 공유 거부 시 카드 자체가 다른 사람에게 안 보임. `allergy_state`(listed/none/unset/private) |
| 4 | 외부 재공유 방지 | 앱에서 타인 카드 내보내기 제거, 내 카드만 선택적 포함, 요약에서 이름+알레르기·초대 링크 제외 |
| 5 | 무결성·동시성 | `cards(gathering_id,owner_id) → gathering_members` 복합 FK CASCADE, 민감정보 FK CASCADE, 모든 RPC 잠금 순서 `gatherings → gathering_members → cards` 통일, 강제 퇴장/입장 경쟁 재검증 |
| 6 | 익명 인증·스팸 | 지연 인증(앱), `tastecard_begin_join_attempt`(별도 트랜잭션 시도 기록), 사용자 10분 10회·모임 10분 40회, 실패 시도 포함 |
| 7 | 초대 토큰 | `gathering_invites` 분리, RLS 방장만, 강제 퇴장 시 토큰 재발급 |
| 8 | 보존·정리 | 종료 시 민감정보 즉시 삭제, 만료 시 민감정보 삭제, 만료 7일 뒤 모임 삭제, rate event 30일·시도 2일·동의 감사 1년, 오래된 익명 계정 정리(소유 모임 보호) |

## 마이그레이션 순서 (파일 안에서 자동)

1. v1 잔재 함수·`client_id` 제거
2. 테이블 보강 및 `gathering_invites` 로 토큰 이동
3. `card_private` → `card_contact` / `card_allergy` 이동 후 제거
4. `cards.consent_*` → `gathering_members` 로 정리(불일치 감사 기록, 충돌 시 false)
5. 고아 카드 소유자를 멤버로 보강
6. 복합 FK·제약·인덱스
7. RLS·뷰·RPC·권한·Realtime

## 적용 후 확인

`migrations/v2.3/verify.sql` 실행. 기대 결과:

- `card_private`, `gatherings.invite_token`, `cards.consent_*` 가 없음
- `card_contact`, `card_allergy`, `gathering_invites` 가 있음
- `tastecard_schema_versions` 에 `2.3`
- `tastecard_audit_function_privileges()` 에서 내부 함수의 anon/authenticated 실행이 false

## 되돌리기

v2.3 은 개인정보 저장 위치를 바꾸므로 자동 롤백 SQL 을 제공하지 않습니다.
문제가 있으면 백업에서 복원한 뒤 앱·스키마를 같은 버전으로 다시 배포하세요.
`card_contact`/`card_allergy` 는 원본 `card_private` 값에서 파생되었으므로,
백업 없이 되돌리면 v2.3 이후 저장된 민감정보가 사라집니다.

## 운영 시 확인

- Supabase **Authentication → CAPTCHA** 를 켜면 `config.js` 의 `CAPTCHA.getToken` 을 연결해야 합니다.
- `pg_cron` 은 `supabase_schema.sql` 하단의 주석을 참고해 등록하세요.
  (`tastecard_purge_expired_sensitive` 04:07, `tastecard_cleanup_expired` 04:17)
- `tastecard_cleanup_orphan_anon_users(true)` 는 먼저 dry-run 으로 확인하세요.
