-- ============================================================================
-- Stage 5.4.3 rollback DRAFT (실행 전 검토 필수 · tastecard-seoul-v3 전용)
-- ----------------------------------------------------------------------------
-- 되돌릴 수 있는 것 / 없는 것을 구분합니다.
--
-- 1) supabase_realtime publication — v2.4 cards 복원 (되돌리기 쉬움 · 데이터 영향 0)
--    v3 앱은 postgres_changes 를 쓰지 않으므로(Private Broadcast) 복원해도 v3 기능 영향은 없고,
--    같은 DB 를 v2.4 앱으로 쓸 때 모임방 카드 실시간 갱신이 다시 동작합니다.
--    복원 기준: v2.4 앱을 같은 DB 에 붙여 모임방 실시간 갱신이 필요해질 때.
--    ⚠️ 복원하면 postgres_changes DELETE 가 인증된 모든 구독자에게 카드 {id} 를 다시 보냅니다
--       (Stage 5.4.1 실측 · 개인정보 0 · 남는 위험은 카드 UUID 노출).
--
-- 2) 세션 생존 검증(관문·RLS 정책) — 되돌리지 않습니다(보안 후퇴).
--    부득이 되돌릴 경우: stage542_account_deletion_security.sql 재적용으로 관문 3개
--    (require_uid·require_permanent·v2.4 require_uid)가 5.4.2 상태로 돌아가지만
--    v3 SELECT 정책 12개 + v2.4 정책 2개 + can_read_*·is_host 의 session_alive 는 남습니다.
--    → 완전한 원복이 아니라 부분 원복이므로 세션 검증 정책을 끄는 용도로 쓰지 않습니다.
--
-- 3) personal_notes.followee_id FK 복원 — **자동으로 되돌리지 마세요.**
--    Stage 5.4.3 부터 타인이 삭제자에게 쓴 비공개 메모(owner=타인, followee=삭제 uid)가 보존됩니다.
--    이 상태에서 FK(auth.users CASCADE)를 다시 걸면 그 행 때문에 ALTER TABLE 이 실패하거나
--    (ON DELETE CASCADE 로 다시 만들면) 다음 계정 삭제 때 타인의 메모가 함께 삭제됩니다(PO 승인 위반).
--    복원이 필요하면 먼저 보존 대상 행을 정리/이관한 뒤에만 하고, PoC 승인을 받습니다.
-- ============================================================================

-- 1) publication 복원 (supabase_realtime 이 있을 때만)
do $$
begin
  if exists (select 1 from pg_publication where pubname = 'supabase_realtime') then
    if not exists (select 1 from pg_publication_tables
                    where pubname = 'supabase_realtime' and schemaname = 'public' and tablename = 'cards') then
      execute 'alter publication supabase_realtime add table public.cards';
    end if;
    execute 'alter table public.cards replica identity default';
  end if;
end $$;

notify pgrst, 'reload schema';
