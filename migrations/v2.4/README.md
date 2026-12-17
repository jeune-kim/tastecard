# v2.4 — 3단계: 알레르기 동의 분리 · 19세 자기확인 · 삭제 코드 · 익명 계정 자동 정리

적용 파일: `../../supabase_schema.sql` (전체 실행, idempotent)
적용 일: 2026-12-17
스키마 버전: `2.4` (`public.tastecard_schema_versions`)
적용 대상: `tastecard-seoul` (`yaanoljlvxsynfgqvvjk`, `ap-northeast-2`)

## 무엇이 바뀌나

| # | 변경 | 새 구조 |
|---|---|---|
| 1 | 알레르기 동의를 수집·이용 / 모임 내 공유로 분리 | `gathering_members.allergy_collect_consent`, `allergy_share_consent`, `allergy_collect_consented_at`, `allergy_share_consented_at`. `consent_allergy` 는 호환용 미러(수집 AND 공유)이고 BEFORE 트리거가 강제 |
| 2 | 서버가 4조합을 강제 | 수집X/공유X → 저장 안 함(‘없음’ 플래그 포함), 수집O/공유X → 나만, 수집O/공유O → 모임 공개, 수집X/공유O → RPC 22023 `allergy_consent_invalid` |
| 3 | 수집 철회 = 데이터 삭제 | `set_consent`/`save_card` 가 `card_allergy` 행을 삭제하고 공유 동의를 함께 끔(감사 기록 `allergy_collect`/`allergy_share`) |
| 4 | 19세 이상 자기확인 | `adult_confirmed`, `adult_confirmed_at`, `adult_policy_version`. `create_gathering`·`join_gathering` 이 `p_adult_confirmed` 필수(`adult_required`). 신분증·생년월일 컬럼 없음 |
| 5 | 삭제 코드 | `card_deletion_codes`(card_id PK, code_hash, salt, rotated_at) — 원문 미저장, SHA-256(salt + 정규화 코드). `tastecard_save_card` 첫 저장 시 1회 반환, `tastecard_rotate_deletion_code` 재발급 |
| 6 | 코드로 삭제 | `tastecard_begin_delete_attempt(slug)`(익명 가능, 모임 주소 단위 시간당 10회) → `tastecard_delete_card_with_code(slug, code, attempt_id)`. 코드는 조회·수정·참여 권한 없음, 성공 즉시 무효화, FK CASCADE |
| 7 | 익명 계정 자동 정리 | `tastecard_cleanup_orphan_anon_users` 가 후보를 `FOR UPDATE SKIP LOCKED` 로 잠그고, 모임 소유·참여·카드·최근 24시간 활동을 제외. 개설·참여 RPC 는 `auth.users` 행에 `FOR SHARE` |
| 8 | 운영 로그 | `tastecard_cron_runs`(job, run_at, status, dry_run, deleted_count, error_message) — 개인정보 0. `tastecard_cron_purge_sensitive`·`tastecard_cron_cleanup_expired` 래퍼가 성공/실패를 기록 |
| 9 | 정리 주기 | 민감정보 삭제를 매일 → **매시**(`7 * * * *`, 최대 노출 1시간). 만료 정리 `17 19 * * *`, 익명 정리 `27 19 * * 0` |

## 마이그레이션 순서 (파일 안에서 자동)

1. v2.3 의 `tastecard_save_card`·`join_gathering`·`create_gathering`·`set_consent` 구 시그니처 제거
2. `gathering_members` 컬럼 추가 → v2.3 `consent_allergy=true` 를 수집+공유로 승계, 수집 없는 공유는 false 로 내림
3. 알레르기 동의 동기화 트리거(`tastecard_sync_allergy_consent_trg`) 생성
4. 새 테이블·함수 생성, 함수별 권한 재부여(`anon` 은 처리방침·초대 미리보기·삭제 코드 계열 4개)
5. `tastecard_schema_versions` 에 `2.4` 기록

## 적용 후 확인

```sql
-- migrations/v2.4/verify.sql 참고
select * from public.tastecard_schema_versions order by applied_at desc;
select jobid, jobname, schedule, active from cron.job order by jobid;
select job, status, dry_run, deleted_count, run_at from public.tastecard_cron_runs order by id desc limit 10;
```

## 되돌리기 메모

- 새 테이블 3개(`card_deletion_codes`, `tastecard_delete_attempts`, `tastecard_cron_runs`)는 삭제해도 다른 데이터에 영향이 없습니다.
- 알레르기 동의 분리는 v2.3 으로 되돌릴 때 `allergy_share_consent` 를 `consent_allergy` 로 접으면 됩니다(수집 동의는 손실).
- 19세 자기확인·삭제 코드는 **되돌린 뒤에도 이미 발급된 삭제 코드의 해시가 남지 않도록** 테이블을 함께 정리하세요.
