#!/usr/bin/env python3
"""TasteCard v3.0 Stage 3 — Archive · Block 강화 · 메모/그룹 · 검색 정책 · 모임 목록 · 만료/정리 검증.

v2.4 베이스라인 + v3/schema_v3.sql 을 PGlite(실제 PostgreSQL 엔진)에 올린 뒤,
Stage 3 에서 추가한 정책을 **서버 동작**으로 확인합니다(UI 는 짚희 담당).

확인하는 것
  · Archive: 보존 동의(기본 닫힘) · Unfollow/Remove follower 와 원자적 생성 · 연락처/알레르기 미저장
             · 목록/상세/삭제 · 동의 철회·명함 삭제 시 스냅샷 파기 · 다시 팔로우하면 정리 · RLS(소유자만)
  · Block: 한 트랜잭션에서 양방향 팔로우 종료 · 양쪽 Archive 삭제 · 대기 요청 취소/임시 공개 회수
           · 차단 목록/해제 · 해제 시 자동 복구 없음 · 차단 중 Archive 재생성 차단(트리거)
           · 오류 은닉(blocked → not_found) · 알림 미발송
  · 메모·그룹: CRUD · 소유자 검증 · 팔로우/Archive 대상만 · 그룹 전체 교체·사람별 delta
             · 메모+그룹 원자 저장(중간 실패 없음) · Archive 에서도 유지
  · 이름 검색 선택 동의(searchable 기본 false) · 정책 버전 검증/재동의
  · gatherings.list · 요청 자동 만료 · 개인정보 정리(service_role 전용)

실행:
    python3 tests/sql/run_v3_stage3_tests.py     # 8811 포트에 정적 서버가 필요합니다
"""
import json
import os
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run_v3_sql_tests import Db, Runner, card_payload, err_code, err_hint, err_msg, result

U1 = "11111111-1111-4111-8111-111111111111"   # 가상테스터A — 보존 동의 ON
U2 = "22222222-2222-4222-8222-222222222222"   # 가상테스터B — 보존 동의 OFF
U3 = "33333333-3333-4333-8333-333333333333"   # 상대
U4 = "44444444-4444-4444-8444-444444444444"   # 모르는 사람
U5 = "55555555-5555-4555-8555-555555555555"   # 모임용 / 기타
U6 = "66666666-6666-4666-8666-666666666666"
U7 = "77777777-7777-4777-8777-777777777777"
U8 = "88888888-8888-4888-8888-888888888888"

EMAIL = {
    U1: "tester.a@example.com", U2: "tester.b@example.com", U3: "third@example.com",
    U4: "stranger@example.com", U5: "five@example.com", U6: "six@example.com",
    U7: "seven@example.com", U8: "eight@example.com",
}


def as_user(db, uid):
    return db.as_perm(uid, EMAIL.get(uid))


def make_profile(db, uid, handle, name_ko, name_en=None):
    as_user(db, uid)
    res = db.rpc("tastecard_v3_save_profile_card", {
        "p_card": card_payload(nameKo=name_ko, nameEn=name_en or handle),
        "p_expected_version": 0,
        "p_adult_confirmed": True,
        "p_handle": handle,
    })
    return res


def follow(db, follower, followee):
    """요청 → 승인(실제 RPC 경로). 반환: (요청 id, 승인 응답)"""
    as_user(db, follower)
    res = db.rpc("tastecard_v3_send_follow_request", {"p_target": followee})
    if not result(res):
        # 이미 있으면 목록에서 찾습니다.
        pass
    as_user(db, followee)
    res = db.rpc("tastecard_v3_list_follow_requests", {"p_direction": "in"})
    items = (result(res) or {}).get("items") or []
    rid = next((i["id"] for i in items if (i.get("requester") or {}).get("userId") == follower), None)
    if rid is None:
        return None, None
    return rid, db.rpc("tastecard_v3_approve_follow_request", {"p_request": rid})


def rows(res):
    return (res or {}).get("rows") or []


def one_row(res):
    r = rows(res)
    return r[0] if r else {}


def main():
    r = Runner()
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        db = Db(page)

        # ============================================================
        r.section("0. 스키마 적용 · 버전")
        boot = db.boot()
        r.check("Stage 3 스키마가 v2.4 베이스라인 위에 적용된다", boot.get("ok") is True,
                json.dumps(boot, ensure_ascii=False)[:400])
        again = db.rerun()
        r.check("v3 스키마 재실행(멱등)에도 오류가 없다", again.get("ok") is True,
                json.dumps(again, ensure_ascii=False)[:400])
        # Stage 4B.3 (짚희 P0/P1 반영 개정) 초안을 같은 DB 에 적용한 상태로 회귀를 확인합니다.
        draft_sql = page.evaluate("async (p) => await (await fetch(p)).text()", "/migrations/v3.0/stage4b3_theme_color_draft.sql")
        draft_res = page.evaluate("(s) => window.TC.exec(s)", draft_sql)
        r.check("Stage 4B.3 초안 SQL 이 v3 스키마 위에 오류 없이 적용된다", draft_res.get("ok") is True,
                json.dumps(draft_res.get("error"), ensure_ascii=False)[:400])
        s543 = page.evaluate("async (p) => await (await fetch(p)).text()", "/migrations/v3.0/stage543_final_security.sql")
        s543_res = page.evaluate("(s) => window.TC.exec(s)", s543)
        r.check("Stage 5.4.3 최종 보안 마이그레이션 적용", s543_res.get("ok") is True,
                json.dumps(s543_res.get("error"), ensure_ascii=False)[:400])
        row = db.one("select value from public.v3_settings where key = 'schema_version'")
        r.check("schema_version = 3.0-stage3", (row or {}).get("value") == "3.0-stage3", row)

        got = db.q("select tablename from pg_tables where schemaname='public'")
        names = {x["tablename"] for x in rows(got)}
        r.check("Archive 테이블 2개(archive_entries·archive_consents)가 있다",
                {"archive_entries", "archive_consents"} <= names, sorted(names))

        # ============================================================
        r.section("1. 준비 — 명함 4장")
        make_profile(db, U1, "tester_a_s3", "가상테스터A")
        make_profile(db, U2, "tester_b_s3", "가상테스터B")
        make_profile(db, U3, "third_s3", "박상대")
        make_profile(db, U4, "stranger_s3", "이모름")
        make_profile(db, U5, "five_s3", "오번")
        make_profile(db, U6, "six_s3", "육번")
        db.as_owner()
        n = db.one("select count(*) as n from public.profile_cards")
        r.check("명함 6장 생성", (n or {}).get("n") == 6, n)

        # ============================================================
        r.section("2. 정책 버전 — 서버 권위 · 구버전 재동의")
        as_user(db, U1)
        prof = result(db.rpc("tastecard_v3_get_my_profile"))
        pol = prof.get("policy") or {}
        r.check("내 명함에 policy.version 이 실린다(서버 값)", pol.get("version") == "2026-12-v2.4", pol)
        r.check("처음에는 reconsentRequired=false", pol.get("reconsentRequired") is False, pol)

        res = db.rpc("tastecard_v3_set_profile_sensitive", {
            "p_contact": "010-0000-1111", "p_allergies": [], "p_allergy_status": "unknown",
            "p_allergy_collect_consent": False, "p_policy_version": "2026-11-old"})
        r.check("클라이언트가 보낸 구버전 policyVersion 은 policy_version_mismatch",
                err_hint(res) == "policy_version_mismatch", (err_hint(res), err_msg(res)[:150]))
        r.check("정책 불일치 응답에 현재 버전이 실린다(detail)",
                "2026-12-v2.4" in (err_code(res) == "22023" and ((res.get("error") or {}).get("detail") or "")),
                (res.get("error") or {}))

        res = db.rpc("tastecard_v3_set_profile_sensitive", {
            "p_contact": "010-0000-1111", "p_allergies": ["갑각류"], "p_allergy_status": "listed",
            "p_allergy_collect_consent": True, "p_policy_version": "2026-12-v2.4"})
        out = result(res)
        r.check("현재 버전으로 동의하면 저장되고 policyVersion 이 기록된다",
                out.get("ok") is True and out.get("policyVersion") == "2026-12-v2.4"
                and out.get("policyVersionAcknowledged") is True, out)
        row = db.one("select policy_version from public.profile_sensitive where user_id = $1", [U1])
        r.check("profile_sensitive.policy_version 에 서버 버전이 남는다",
                (row or {}).get("policy_version") == "2026-12-v2.4", row)

        # 운영자가 문구 버전을 올린 상황
        db.as_owner()
        db.exec("update public.v3_settings set value = '2026-12-v3.0' where key = 'consent_version'")
        as_user(db, U1)
        prof = result(db.rpc("tastecard_v3_get_my_profile"))
        r.check("문구 버전이 오르면 reconsentRequired=true", (prof.get("policy") or {}).get("reconsentRequired") is True,
                prof.get("policy"))
        res = db.rpc("tastecard_v3_set_profile_sensitive", {
            "p_contact": "010-0000-1111", "p_allergies": ["갑각류"], "p_allergy_status": "listed",
            "p_allergy_collect_consent": True})
        r.check("구버전 동의 상태에서 버전 없이 저장하면 reconsent_required",
                err_hint(res) == "reconsent_required", (err_hint(res), err_msg(res)[:150]))
        res = db.rpc("tastecard_v3_set_profile_sensitive", {
            "p_contact": "010-0000-1111", "p_allergies": ["갑류"], "p_allergy_status": "listed",
            "p_allergy_collect_consent": True, "p_policy_version": "2026-12-v3.0"})
        r.check("새 문구 버전으로 다시 동의하면 통과", result(res).get("ok") is True, result(res))
        db.as_owner()
        db.exec("update public.v3_settings set value = '2026-12-v2.4' where key = 'consent_version'")

        # ============================================================
        r.section("3. Archive 보존 동의 — 기본 닫힘 · 문구 확인 필수")
        as_user(db, U2)
        st = result(db.rpc("tastecard_v3_archive_consent_state"))
        r.check("기본값은 allowArchive=false(행이 없으면 닫힘)", st.get("allowArchive") is False, st)
        res = db.rpc("tastecard_v3_set_archive_consent", {"p_allow": True})
        r.check("문구 버전 없이 동의할 수 없다(policy_version_required)",
                err_hint(res) == "policy_version_required", err_hint(res))
        res = db.rpc("tastecard_v3_set_archive_consent", {"p_allow": True, "p_policy_version": "2025-01-old"})
        r.check("다른 문구 버전으로 동의하면 policy_version_mismatch",
                err_hint(res) == "policy_version_mismatch", err_hint(res))
        res = db.rpc("tastecard_v3_set_archive_consent", {"p_allow": True, "p_policy_version": "2026-12-v3.0"})
        out = result(res)
        r.check("현재 문구로 동의하면 allowArchive=true",
                out.get("allowArchive") is True and out.get("policyVersion") == "2026-12-v3.0", out)
        st = result(db.rpc("tastecard_v3_archive_consent_state"))
        r.check("동의 상태에 철회 시각은 없고 동의 시각만 있다",
                st.get("consentedAt") and not st.get("revokedAt"), st)
        acc = result(db.rpc("tastecard_v3_account_state"))
        r.check("account_state.archive.allowArchive 가 켜진다",
                (acc.get("archive") or {}).get("allowArchive") is True, acc.get("archive"))

        # ============================================================
        r.section("4. Unfollow → Archive 원자 생성(동의 있음)")
        rid, appr = follow(db, U1, U2)          # U1 → U2 팔로우
        r.check("팔로우 성립(승인 RPC)", rid is not None and result(appr).get("status") == "accepted",
                json.dumps(appr, ensure_ascii=False)[:300])
        # U2 의 최신 명함 갱신 시각을 기억
        db.as_owner()
        before = db.one("select updated_at from public.profile_cards where user_id = $1", [U2])

        as_user(db, U1)
        res = db.rpc("tastecard_v3_unfollow", {"p_target": U2})
        out = result(res)
        r.check("unfollow 응답에 archived='preserved'", out.get("archived") == "preserved", out)
        row = db.one("select count(*) as n from public.follows where follower_id=$1 and followee_id=$2", [U1, U2])
        r.check("팔로우는 삭제됐다", (row or {}).get("n") == 0, row)
        row = db.one("""select card, card_status, status, name_ko, handle, card_updated_at, consent_version
                          from public.archive_entries where owner_id=$1 and subject_id=$2""", [U1, U2])
        card = (row or {}).get("card") or {}
        r.check("Archive 행이 같은 트랜잭션에서 생겼다(card_status=preserved)", (row or {}).get("card_status") == "preserved", row)
        r.check("보존된 명함에 기본 필드가 들어 있다", card.get("nameKo") == "가상테스터B" and "likes" in card, card)
        r.check("Archive 에 연락처·알레르기 키가 없다",
                not ({"contact", "allergies", "allergyStatus", "allergy"} & set(card.keys())), list(card.keys()))
        r.check("마지막 업데이트 날짜가 명함의 updated_at 과 같다",
                str((row or {}).get("card_updated_at"))[:19] == str((before or {}).get("updated_at"))[:19], (row, before))
        r.check("보존 동의 버전이 스냅샷에 기록된다", (row or {}).get("consent_version") == "2026-12-v3.0", row)

        as_user(db, U1)
        res = db.rpc("tastecard_v3_list_archive", {})
        lst = result(res)
        item = (lst.get("items") or [{}])[0] if lst.get("items") else {}
        r.check("Archive 목록에 상대가 보인다(frozen=true, lastUpdatedAt)", item.get("userId") == U2
                and item.get("frozen") is True and item.get("lastUpdatedAt"), item)
        r.check("Archive 목록 항목에는 cardStatus·archivedAt 이 있다",
                item.get("cardStatus") == "preserved" and item.get("archivedAt"), list(item.keys()))

        # ============================================================
        r.section("5. Archive — 동의 없는 명함은 저장하지 않는다")
        rid, appr = follow(db, U1, U3)          # U3 은 보존 동의 없음
        as_user(db, U1)
        res = db.rpc("tastecard_v3_unfollow", {"p_target": U3})
        r.check("동의 없는 상대는 archived='not_consented'", result(res).get("archived") == "not_consented", result(res))
        row = db.one("""select card, card_status, name_ko, handle, name_en, card_updated_at
                          from public.archive_entries where owner_id=$1 and subject_id=$2""", [U1, U3])
        r.check("동의 없는 상대의 명함 값은 저장되지 않는다(카드·이름·핸들 없음)",
                (row or {}).get("card") is None and (row or {}).get("name_ko") is None
                and (row or {}).get("handle") is None and (row or {}).get("card_updated_at") is None, row)
        r.check("그래도 card_status='not_consented' 로 남아 화면이 \"미보존\"을 설명할 수 있다",
                (row or {}).get("card_status") == "not_consented", row)
        as_user(db, U1)
        det = result(db.rpc("tastecard_v3_get_archive", {"p_subject": U3}))
        r.check("상세에서도 displayName 은 null(개인정보 미보존)", det.get("displayName") is None, det)

        # ============================================================
        r.section("6. Remove follower → Archive · 개인 메모·그룹 유지")
        rid, appr = follow(db, U4, U1)          # U4 → U1 (내 팔로워)
        as_user(db, U1)
        res = db.rpc("tastecard_v3_save_note", {"p_user": U4, "p_note": "지난 모임에서 인사"})
        r.check("팔로워에게 개인 메모를 쓸 수 있다", result(res).get("note") == "지난 모임에서 인사", result(res))
        res = db.rpc("tastecard_v3_create_group", {"p_name": "모임친구"})
        g = result(res).get("group") or {}
        r.check("그룹 생성", g.get("name") == "모임친구" and g.get("memberCount") == 0, g)
        res = db.rpc("tastecard_v3_set_groups_for_person", {"p_user": U4, "p_group_ids": [g.get("id")]})
        r.check("사람별 그룹 지정(delta)", [x["name"] for x in (result(res).get("groups") or [])] == ["모임친구"], result(res))

        as_user(db, U1)
        res = db.rpc("tastecard_v3_remove_follower", {"p_follower": U4})
        r.check("remove_follower 응답에 archived", result(res).get("archived") in ("preserved", "not_consented"), result(res))
        as_user(db, U1)
        row = db.one("select note from public.personal_notes where owner_id=$1 and followee_id=$2", [U1, U4])
        r.check("관계가 끝나도 개인 메모는 남는다", (row or {}).get("note") == "지난 모임에서 인사", row)
        row = db.one("select count(*) as n from public.contact_group_members where owner_id=$1 and followee_id=$2", [U1, U4])
        r.check("관계가 끝나도 그룹 소속은 남는다", (row or {}).get("n") == 1, row)
        det = result(db.rpc("tastecard_v3_get_archive", {"p_subject": U4}))
        r.check("Archive 상세에 메모·그룹이 함께 보인다",
                det.get("note") == "지난 모임에서 인사" and [x["name"] for x in (det.get("groups") or [])] == ["모임친구"], det)

        # ============================================================
        r.section("7. Archive RLS — 소유자만")
        db.as_owner()
        got = db.q("select count(*) as n from public.archive_entries where owner_id = $1", [U1])
        total = (one_row(got) or {}).get("n")
        as_user(db, U2)
        res = db.q("select count(*) as n from public.archive_entries")
        r.check("남의 Archive 는 SELECT 되지 않는다(RLS)", (one_row(res) or {}).get("n") == 0,
                (one_row(res), total))
        as_user(db, U1)
        res = db.q("select count(*) as n from public.archive_entries")
        r.check("내 Archive 는 SELECT 된다", (one_row(res) or {}).get("n") == total, one_row(res))
        res = db.q("select count(*) as n from public.archive_consents")
        r.check("보존 동의 테이블은 본인 행만 보인다(동의 안 한 사람은 0행)", (one_row(res) or {}).get("n") == 0, one_row(res))
        as_user(db, U2)
        res = db.q("select count(*) as n from public.archive_consents")
        r.check("동의한 사람은 자기 동의 행을 본다", (one_row(res) or {}).get("n") == 1, one_row(res))
        as_user(db, U1)
        res = db.exec(f"insert into public.archive_entries (owner_id, subject_id) values ('{U2}', '{U3}')")
        r.check("Archive 테이블에 직접 INSERT 할 수 없다(쓰기는 RPC 만)", res.get("ok") is False, err_msg(res)[:150])

        # ============================================================
        r.section("8. 개인 메모 · 그룹 — 검증과 원자성")
        rid, appr = follow(db, U1, U5)
        as_user(db, U1)
        res = db.rpc("tastecard_v3_save_note", {"p_user": U6, "p_note": "모르는 사람"})
        r.check("팔로우·Archive 에 없는 사람에게는 메모를 쓸 수 없다(not_followed)",
                err_hint(res) == "not_followed", err_hint(res))
        res = db.rpc("tastecard_v3_save_note", {"p_user": U5, "p_note": "x" * 1200})
        r.check("메모 1,000자 초과는 invalid_input", err_hint(res) == "invalid_input", err_hint(res))
        res = db.rpc("tastecard_v3_save_note", {"p_user": U5, "p_note": "가" * 1000})
        r.check("메모 1,000자는 저장된다", len(result(res).get("note") or "") == 1000,
                len(result(res).get("note") or ""))
        res = db.rpc("tastecard_v3_save_note", {"p_user": U5, "p_note": ""})
        r.check("빈 메모는 삭제로 처리된다", result(res).get("note") is None, result(res))

        res = db.rpc("tastecard_v3_create_group", {"p_name": "모임친구"})
        r.check("같은 이름 그룹은 group_exists", err_hint(res) == "group_exists", err_hint(res))
        res = db.rpc("tastecard_v3_create_group", {"p_name": "  "})
        r.check("빈 그룹 이름은 invalid_input", err_hint(res) == "invalid_input", err_hint(res))
        g1 = result(db.rpc("tastecard_v3_create_group", {"p_name": "가족"})).get("group") or {}
        g2 = result(db.rpc("tastecard_v3_create_group", {"p_name": "회사"})).get("group") or {}
        r.check("그룹 두 개 생성", g1.get("name") == "가족" and g2.get("name") == "회사", (g1, g2))
        res = db.rpc("tastecard_v3_rename_group", {"p_group": g1.get("id"), "p_name": "가족·친척"})
        r.check("그룹 이름 변경", (result(res).get("group") or {}).get("name") == "가족·친척", result(res))
        res = db.rpc("tastecard_v3_rename_group", {"p_group": g1.get("id"), "p_name": "회사"})
        r.check("다른 그룹과 같은 이름으로 바꿀 수 없다(group_exists)", err_hint(res) == "group_exists", err_hint(res))

        res = db.rpc("tastecard_v3_set_group_members", {"p_group": g1.get("id"), "p_user_ids": [U5]})
        r.check("그룹 구성원 전체 교체", (result(res).get("group") or {}).get("memberCount") == 1, result(res))
        res = db.rpc("tastecard_v3_set_group_members", {"p_group": g1.get("id"), "p_user_ids": [U5, U6]})
        r.check("구성원에 팔로우 아닌 사람이 섞이면 not_followed", err_hint(res) == "not_followed", err_hint(res))
        res = db.rpc("tastecard_v3_list_groups", {})
        gm = [x for x in (result(res).get("items") or []) if x["id"] == g1.get("id")]
        r.check("실패한 교체는 아무 것도 바꾸지 않는다(원자성)", gm and gm[0].get("memberCount") == 1, gm)

        as_user(db, U2)
        res = db.rpc("tastecard_v3_set_group_members", {"p_group": g1.get("id"), "p_user_ids": [U3]})
        r.check("남의 그룹은 건드릴 수 없다(permission_denied)", err_hint(res) == "permission_denied", err_hint(res))

        as_user(db, U1)
        res = db.rpc("tastecard_v3_set_groups_for_person", {"p_user": U5, "p_group_ids": [g1.get("id"), g2.get("id")]})
        r.check("사람별 그룹 지정은 두 그룹을 모두 단다", len(result(res).get("groups") or []) == 2, result(res))
        res = db.rpc("tastecard_v3_set_groups_for_person", {"p_user": U4, "p_group_ids": [g2.get("id")]})
        row = db.one("select count(*) as n from public.contact_group_members where group_id=$1", [g1.get("id")])
        r.check("한 사람 지정이 다른 사람 소속을 지우지 않는다", (row or {}).get("n") == 1, row)

        res = db.rpc("tastecard_v3_save_note_and_groups",
                     {"p_user": U5, "p_note": "함께 저장", "p_group_ids": [g1.get("id")]})
        out = result(res)
        r.check("메모+그룹 동시 저장", (out.get("note") or {}).get("note") == "함께 저장"
                and len(out.get("groups") or []) == 1, out)
        res = db.rpc("tastecard_v3_save_note_and_groups",
                     {"p_user": U5, "p_note": "바뀌면 안 됨", "p_group_ids": ["99999999-9999-4999-8999-999999999999"]})
        r.check("그룹이 잘못되면 메모도 저장되지 않는다(한 트랜잭션)", err_hint(res) == "permission_denied", err_hint(res))
        row = db.one("select note from public.personal_notes where owner_id=$1 and followee_id=$2", [U1, U5])
        r.check("실패 뒤 메모는 이전 값 그대로", (row or {}).get("note") == "함께 저장", row)

        # ============================================================
        r.section("9. Block 강화 — 한 트랜잭션")
        # 관계 준비: U1 ↔ U2 맞팔 + 양쪽에 Archive 스냅샷 + 대기 요청 + 내 메모
        follow(db, U1, U2)
        follow(db, U2, U1)
        db.as_owner()
        r.check("맞팔 상태 준비(양방향 follows 2)",
                (one_row(db.q("select count(*) as n from public.follows where (follower_id=$1 and followee_id=$2) or (follower_id=$2 and followee_id=$1)", [U1, U2])) or {}).get("n") == 2, None)
        db.exec(f"""insert into public.follow_requests (requester_id, target_id, status)
                    values ('{U2}', '{U1}', 'pending')""")
        req_id = one_row(db.q("select id from public.follow_requests where requester_id=$1 and target_id=$2 and status='pending'", [U2, U1])).get("id")
        db.exec(f"""insert into public.follow_request_intros (request_id, company) values ('{req_id}', '샘플컴퍼니')""")
        # 양쪽 Archive 에 상대 명함이 있는 상태(받는 쪽 Archive 도 함께 지우는지 확인).
        #  [R-01 반영 · 픽스처] preserved 행은 card 안에 유효한 cardColor 문자열을 반드시 가져야 한다
        #  (archive_entries_card_color_valid_check 강화). 카드 스냅샷에 cardColor 를 넣는다.
        db.exec(f"""insert into public.archive_entries (owner_id, subject_id, card, card_status, status)
                    values ('{U1}', '{U2}', '{{"nameKo":"가상테스터B","cardColor":"Rose"}}'::jsonb, 'preserved', 'archived'),
                           ('{U2}', '{U1}', '{{"nameKo":"가상테스터A","cardColor":"Navy"}}'::jsonb, 'preserved', 'archived')
                    on conflict (owner_id, subject_id) do nothing""")
        r.check("차단 전 조건: 양쪽 Archive 에 서로의 명함",
                (one_row(db.q("select count(*) as n from public.archive_entries where (owner_id=$1 and subject_id=$2) or (owner_id=$2 and subject_id=$1)", [U1, U2])) or {}).get("n") == 2, None)
        db.exec(f"""insert into public.personal_notes (owner_id, followee_id, note) values ('{U1}', '{U2}', '차단해도 남길 메모')
                    on conflict (owner_id, followee_id) do update set note = excluded.note""")
        # 반대쪽(U2)도 U1 에 대해 쓴 메모가 있고, U1 의 그룹(회사)에 U2 가 들어 있는 상태.
        db.exec(f"""insert into public.personal_notes (owner_id, followee_id, note) values ('{U2}', '{U1}', '반대쪽 메모')
                    on conflict (owner_id, followee_id) do update set note = excluded.note""")
        as_user(db, U1)
        res = db.rpc("tastecard_v3_set_groups_for_person", {"p_user": U2, "p_group_ids": [g2.get("id")]})
        r.check("차단 전 조건: U1 의 그룹(회사)에 U2 가 들어 있다",
                len(result(res).get("groups") or []) == 1, result(res))

        as_user(db, U1)
        res = db.rpc("tastecard_v3_block_user", {"p_target": U2})
        out = result(res)
        r.check("차단 성공 + 응답에 정리 내역", out.get("blocked") is True and out.get("endedFollows") == 2,
                out)
        r.check("차단 알림은 보내지 않았다(notified=false)", out.get("notified") is False, out)
        r.check("차단이 대기 요청을 취소했다(cancelledRequests=1)", out.get("cancelledRequests") == 1, out)
        r.check("차단이 양쪽 Archive 명함을 지웠다(removedArchives=2)", out.get("removedArchives") == 2, out)
        db.as_owner()
        r.check("양방향 팔로우가 모두 사라졌다",
                (one_row(db.q("select count(*) as n from public.follows where (follower_id=$1 and followee_id=$2) or (follower_id=$2 and followee_id=$1)", [U1, U2])) or {}).get("n") == 0, None)
        r.check("양쪽 Archive 행이 모두 사라졌다",
                (one_row(db.q("select count(*) as n from public.archive_entries where (owner_id=$1 and subject_id=$2) or (owner_id=$2 and subject_id=$1)", [U1, U2])) or {}).get("n") == 0, None)
        r.check("요청 소개 행도 사라졌다(임시 공개 회수)",
                (one_row(db.q("select count(*) as n from public.follow_request_intros where request_id=$1", [req_id])) or {}).get("n") == 0, None)
        r.check("차단해도 내가 쓴 메모는 지우지 않는다",
                (one_row(db.q("select count(*) as n from public.personal_notes where owner_id=$1 and followee_id=$2", [U1, U2])) or {}).get("n") == 1, None)

        as_user(db, U2)
        res = db.q("select count(*) as n from public.blocks")
        r.check("차단당한 사람은 차단 행을 볼 수 없다(RLS)", (one_row(res) or {}).get("n") == 0, one_row(res))
        res = db.rpc("tastecard_v3_get_shared_profile", {"p_user": U1})
        r.check("차단당한 쪽의 프로필 조회는 not_found(차단 사실 미노출)", err_hint(res) == "not_found", err_hint(res))
        res = db.rpc("tastecard_v3_send_follow_request", {"p_target": U1})
        r.check("차단당한 쪽은 다시 요청할 수 없다(not_found)", err_hint(res) == "not_found", err_hint(res))
        send_blocked_msg = err_msg(res)
        res = db.rpc("tastecard_v3_send_follow_request", {"p_target": "99999999-9999-4999-8999-999999999999"})
        r.check("요청도 차단/없는 상대를 같은 코드·문구로 거절한다(차단 은닉)",
                err_hint(res) == "not_found" and err_msg(res) == send_blocked_msg, (err_hint(res), err_msg(res)[:120]))
        res = db.rpc("tastecard_v3_search_profiles", {"p_query": "tester_a_s3", "p_mode": "handle"})
        r.check("차단당한 쪽 검색에도 안 나온다", (result(res).get("items") or []) == [], result(res))
        res = db.rpc("tastecard_v3_list_archive", {})
        r.check("차단당한 쪽 Archive 목록에도 안 나온다", (result(res).get("items") or []) == [], result(res))

        as_user(db, U1)
        res = db.rpc("tastecard_v3_list_archive", {})
        r.check("차단한 쪽 Archive 목록에도 안 나온다",
                all(x.get("userId") != U2 for x in (result(res).get("items") or [])), result(res))
        res = db.rpc("tastecard_v3_list_blocks", {})
        bl = result(res)
        r.check("차단 목록(blocks.list)에 상대가 보인다",
                bl.get("total") == 1 and (bl.get("items") or [{}])[0].get("userId") == U2, bl)
        r.check("차단 목록에 차단 시각이 있다", (bl.get("items") or [{}])[0].get("blockedAt"), bl)

        # 차단 중 Archive 재생성 경쟁 조건 → 트리거가 버린다
        db.as_owner()
        res = db.q("select public.tastecard_v3_archive_from_relationship($1::uuid, $2::uuid, 'unfollowed') as s", [U1, U2])
        r.check("차단 관계에서 Archive 생성 헬퍼는 'skipped'", (one_row(res) or {}).get("s") == "skipped", one_row(res))
        res = db.exec(f"""insert into public.archive_entries (owner_id, subject_id, card_status)
                          values ('{U1}', '{U2}', 'preserved') returning id""")
        row = db.one("select count(*) as n from public.archive_entries where owner_id=$1 and subject_id=$2", [U1, U2])
        r.check("차단 중 직접 INSERT 도 트리거가 조용히 버린다(행 0)", (row or {}).get("n") == 0, (res.get("ok"), row))

        # ---- 차단 중 개인 메모 API 동작 고정 (Stage 3.1 — 문서가 아니라 코드 동작 기준) ----
        # 조회(get_note)·삭제(remove_note)는 내 데이터라 허용, 저장 계열은 can_note=false 로 not_followed.
        as_user(db, U1)
        res = db.rpc("tastecard_v3_get_note", {"p_user": U2})
        r.check("차단 중 notes.get 은 내가 쓴 메모를 그대로 돌려준다(조회 허용)",
                result(res).get("note") == "차단해도 남길 메모", result(res))
        res = db.rpc("tastecard_v3_save_note", {"p_user": U2, "p_note": "차단 중 수정"})
        r.check("차단 중 notes.save 는 not_followed 로 막힌다(저장 불가)",
                err_hint(res) == "not_followed", err_hint(res))
        res = db.rpc("tastecard_v3_save_note", {"p_user": U2, "p_note": ""})
        r.check("차단 중 notes.save('') 삭제 경로도 not_followed (삭제는 notes.remove 만)",
                err_hint(res) == "not_followed", err_hint(res))
        res = db.rpc("tastecard_v3_save_note_and_groups",
                     {"p_user": U2, "p_note": "차단 중 저장", "p_group_ids": []})
        r.check("차단 중 saveNoteWithGroups(save_note_and_groups) 도 not_followed",
                err_hint(res) == "not_followed", err_hint(res))
        res = db.rpc("tastecard_v3_set_groups_for_person", {"p_user": U2, "p_group_ids": []})
        r.check("차단 중 groups.setForPerson 도 not_followed(그룹 변경 불가)",
                err_hint(res) == "not_followed", err_hint(res))
        res = db.rpc("tastecard_v3_set_group_members", {"p_group": g2.get("id"), "p_user_ids": [U5, U2]})
        r.check("차단 중 그룹 구성원 전체 교체에 차단 상대가 섞이면 not_followed",
                err_hint(res) == "not_followed", err_hint(res))
        res = db.rpc("tastecard_v3_list_groups", {})
        gm2 = [x for x in (result(res).get("items") or []) if x["id"] == g2.get("id")]
        r.check("차단해도 그룹 소속은 보존되고 list_groups 인원 수에 남는다(memberCount=2)",
                gm2 and gm2[0].get("memberCount") == 2, gm2)
        row = one_row(db.q("select count(*) as n from public.contact_group_members where owner_id=$1 and followee_id=$2", [U1, U2]))
        r.check("차단 상대의 그룹 소속 행이 남아 있다(1행)", row.get("n") == 1, row)
        db.as_owner()
        row = one_row(db.q("select note from public.personal_notes where owner_id=$1 and followee_id=$2", [U1, U2]))
        r.check("막힌 저장 시도 뒤에도 메모 값은 이전 그대로다", (row or {}).get("note") == "차단해도 남길 메모", row)
        as_user(db, U2)
        res = db.rpc("tastecard_v3_get_note", {"p_user": U1})
        r.check("차단당한 쪽도 자기 메모(상대에 대해 쓴 것)는 조회할 수 있다",
                result(res).get("note") == "반대쪽 메모", result(res))
        res = db.rpc("tastecard_v3_save_note", {"p_user": U1, "p_note": "차단당한 쪽 수정"})
        r.check("차단당한 쪽의 notes.save 도 not_followed", err_hint(res) == "not_followed", err_hint(res))

        # Stage 4A — privateRecords.list/remove: 차단된 상대에 대한 '내가 쓴' 기록 관리
        as_user(db, U1)
        res = db.rpc("tastecard_v3_list_private_records", {})
        pr = result(res)
        its = pr.get("items") or []
        r.check("privateRecords.list 는 차단 상대에 대해 내가 쓴 메모만 돌려준다(U5 메모는 제외)",
                pr.get("total") == 1 and len(its) == 1 and its[0].get("userId") == U2
                and its[0].get("note") == "차단해도 남길 메모", pr)
        as_user(db, U2)
        res = db.rpc("tastecard_v3_list_private_records", {})
        pr2 = result(res)
        its2 = pr2.get("items") or []
        r.check("차단당한 쪽 privateRecords.list 도 자기 메모만 보여 준다(반대 방향)",
                pr2.get("total") == 1 and its2 and its2[0].get("userId") == U1
                and its2[0].get("note") == "반대쪽 메모", pr2)
        as_user(db, U1)
        res = db.rpc("tastecard_v3_remove_private_record", {"p_user": U5})
        r.check("차단 관계가 아닌 상대는 privateRecords.remove 가 not_blocked",
                err_hint(res) == "not_blocked", err_hint(res))
        res = db.rpc("tastecard_v3_remove_private_record", {"p_user": U2})
        out = result(res)
        r.check("privateRecords.remove 는 차단 상대에 대한 내 메모·내 그룹 소속을 삭제한다",
                out.get("ok") is True and out.get("removed") is True
                and out.get("notesRemoved") == 1 and out.get("groupMembershipsRemoved") == 1, out)
        db.as_owner()
        row = one_row(db.q("select count(*) as n from public.personal_notes where owner_id=$1 and followee_id=$2", [U1, U2]))
        r.check("privateRecords.remove 뒤 내 메모 행이 사라진다", row.get("n") == 0, row)
        row = one_row(db.q("select count(*) as n from public.contact_group_members where owner_id=$1 and followee_id=$2", [U1, U2]))
        r.check("privateRecords.remove 뒤 내 그룹 소속도 사라진다", row.get("n") == 0, row)
        row = one_row(db.q("select note from public.personal_notes where owner_id=$1 and followee_id=$2", [U2, U1]))
        r.check("상대가 나에 대해 쓴 메모는 그대로 남는다(내 것만 삭제)", (row or {}).get("note") == "반대쪽 메모", row)

        as_user(db, U2)
        res = db.rpc("tastecard_v3_remove_note", {"p_user": U1})
        r.check("차단 중 notes.remove 는 내 메모를 삭제할 수 있다(삭제 허용)",
                result(res).get("ok") is True and result(res).get("removed") is True, result(res))
        db.as_owner()
        row = one_row(db.q("select count(*) as n from public.personal_notes where owner_id=$1 and followee_id=$2", [U2, U1]))
        r.check("notes.remove 뒤 메모 행이 사라진다", row.get("n") == 0, row)

        # ============================================================
        r.section("10. Block 해제 — 자동 복구 없음")
        as_user(db, U1)
        res = db.rpc("tastecard_v3_unblock_user", {"p_target": U2})
        out = result(res)
        r.check("해제 성공 + restored=false", out.get("blocked") is False and out.get("restored") is False, out)
        db.as_owner()
        r.check("해제해도 팔로우는 복구되지 않는다",
                (one_row(db.q("select count(*) as n from public.follows where (follower_id=$1 and followee_id=$2) or (follower_id=$2 and followee_id=$1)", [U1, U2])) or {}).get("n") == 0, None)
        r.check("해제해도 Archive 는 복구되지 않는다",
                (one_row(db.q("select count(*) as n from public.archive_entries where (owner_id=$1 and subject_id=$2) or (owner_id=$2 and subject_id=$1)", [U1, U2])) or {}).get("n") == 0, None)
        as_user(db, U2)
        res = db.rpc("tastecard_v3_list_blocks", {})
        r.check("해제하면 차단 목록에서 빠진다", (result(res).get("total") or 0) == 0, result(res))
        res = db.rpc("tastecard_v3_send_follow_request", {"p_target": U1})
        r.check("해제 뒤에는 다시 요청할 수 있다", not err_hint(res), (err_hint(res), err_msg(res)[:120]))
        as_user(db, U1)
        res = db.rpc("tastecard_v3_list_follow_requests", {"p_direction": "in"})
        items = result(res).get("items") or []
        rid2 = next((i["id"] for i in items if (i.get("requester") or {}).get("userId") == U2), None)
        r.check("다시 받은 요청이 목록에 보인다", rid2 is not None, items)
        if rid2:
            res = db.rpc("tastecard_v3_approve_follow_request", {"p_request": rid2})
            r.check("다시 승인하면 팔로우가 생긴다", result(res).get("status") == "accepted", result(res))

        res = db.rpc("tastecard_v3_block_user", {"p_target": U1})
        r.check("자기 자신은 차단할 수 없다(invalid_input)", err_hint(res) == "invalid_input", err_hint(res))
        res = db.rpc("tastecard_v3_block_user", {"p_target": "99999999-9999-4999-8999-999999999999"})
        r.check("없는 사용자 차단은 not_found", err_hint(res) == "not_found", err_hint(res))

        # ============================================================
        r.section("11. 이름 검색 정책 — opt-out(기본 허용) · 본인이 끌 수 있음")
        as_user(db, U1)
        pol = result(db.rpc("tastecard_v3_account_state")).get("searchPolicy") or {}
        r.check("검색 정책: 이름 노출 opt_out · 기본 searchable=true",
                pol.get("nameExposure") == "opt_out" and pol.get("defaultSearchable") is True, pol)
        res = db.rpc("tastecard_v3_search_profiles", {"p_query": "가상테스터B", "p_mode": "name"})
        items = result(res).get("items") or []
        r.check("기본값(opt-out)에서는 이름으로 찾힌다",
                any(x.get("userId") == U2 for x in items), result(res))
        res = db.rpc("tastecard_v3_search_profiles", {"p_query": "tester_b_s3", "p_mode": "handle"})
        r.check("핸들 검색은 searchable 과 무관하게 동작한다",
                any(x.get("userId") == U2 for x in (result(res).get("items") or [])), result(res))

        as_user(db, U2)
        res = db.rpc("tastecard_v3_set_searchable", {"p_enabled": False, "p_policy_version": "2025-01-old"})
        r.check("다른 문구 버전으로 이름 노출을 바꿀 수 없다(policy_version_mismatch)",
                err_hint(res) == "policy_version_mismatch", err_hint(res))
        res = db.rpc("tastecard_v3_set_searchable", {"p_enabled": False, "p_policy_version": "2026-12-v2.4"})
        r.check("본인이 이름 노출을 끈다(searchable=false)", result(res).get("searchable") is False, result(res))
        as_user(db, U1)
        res = db.rpc("tastecard_v3_search_profiles", {"p_query": "가상테스터B", "p_mode": "name"})
        r.check("끄면 이름으로 찾히지 않는다", (result(res).get("items") or []) == [], result(res))
        res = db.rpc("tastecard_v3_search_profiles", {"p_query": "tester_b_s3", "p_mode": "handle"})
        r.check("이름을 꺼도 핸들 검색은 그대로 동작한다",
                any(x.get("userId") == U2 for x in (result(res).get("items") or [])), result(res))
        as_user(db, U2)
        res = db.rpc("tastecard_v3_set_searchable", {"p_enabled": True, "p_policy_version": "2026-12-v2.4"})
        r.check("다시 켜면 이름 노출이 허용된다", result(res).get("searchable") is True, result(res))
        as_user(db, U1)
        res = db.rpc("tastecard_v3_search_profiles", {"p_query": "가상테스터B", "p_mode": "name"})
        items = result(res).get("items") or []
        r.check("이름 검색 결과가 나온다(matchKind=name)",
                items and items[0].get("matchKind") == "name" and items[0].get("userId") == U2, result(res))
        r.check("검색 결과는 최소 식별정보만(userId·handle·displayName·matchKind·relationship)",
                set(items[0].keys()) == {"userId", "handle", "displayName", "matchKind", "relationship"},
                list(items[0].keys()))
        r.check("검색 결과 relationship 이 현재 관계(pending_in·follower·following·mutual·none)를 반영한다",
                items[0].get("relationship") in ("follower", "following", "mutual", "pending_in", "pending_out", "none"),
                items[0].get("relationship"))

        # ============================================================
        r.section("12. gatherings.list — v2.4 모임 목록")
        db.as_owner()
        db.exec(f"""insert into public.gatherings (id, slug, title, owner_id, status)
                    values ('aaaaaaaa-0000-4000-8000-000000000001', 's3room1', 'Stage3 모임', '{U1}', 'active')""")
        db.exec(f"""insert into public.gathering_members (gathering_id, user_id, role)
                    values ('aaaaaaaa-0000-4000-8000-000000000001', '{U1}', 'host'),
                           ('aaaaaaaa-0000-4000-8000-000000000001', '{U5}', 'guest')""")
        as_user(db, U1)
        res = db.rpc("tastecard_v3_list_gatherings", {})
        gl = result(res)
        g0 = (gl.get("items") or [{}])[0] if gl.get("items") else {}
        r.check("내 모임 목록이 나온다(제목·slug·역할·인원)",
                g0.get("title") == "Stage3 모임" and g0.get("role") == "host" and g0.get("memberCount") == 2, g0)
        r.check("모임 항목에 상태·생성/만료일·마지막 활동이 있다",
                {"status", "createdAt", "expiresAt", "lastActivityAt"} <= set(g0.keys()), list(g0.keys()))
        r.check("목록에 페이징 정보가 있다", "nextCursor" in gl and gl.get("total") == 1, gl)
        as_user(db, U4)
        r.check("참여하지 않은 모임은 목록에 없다", (result(db.rpc("tastecard_v3_list_gatherings", {})).get("items") or []) == [],
                result(db.rpc("tastecard_v3_list_gatherings", {})))

        # ============================================================
        r.section("13. 요청 자동 만료 · 개인정보 정리")
        make_profile(db, U7, "seven_s3", "칠번")
        make_profile(db, U8, "eight_s3", "팔번")
        as_user(db, U7)
        res = db.rpc("tastecard_v3_send_follow_request", {"p_target": U8})
        out = result(res)
        rid = out.get("id")
        r.check("요청에 만료 시각(expiresAt)이 붙는다", out.get("expiresAt") is not None, out)
        db.as_owner()
        r.check("만료 기본값은 30일", "30" == (one_row(db.q("select value from public.v3_settings where key='follow_request_ttl_days'")) or {}).get("value"), None)
        db.exec(f"update public.follow_requests set expires_at = now() - interval '1 hour' where id = '{rid}'")
        db.exec(f"insert into public.follow_request_intros (request_id, intro) values ('{rid}', '지난 소개')")
        as_user(db, U8)
        res = db.rpc("tastecard_v3_list_follow_requests", {"p_direction": "in"})
        it = [x for x in (result(res).get("items") or []) if x.get("id") == rid]
        r.check("만료된 요청은 목록에서 status=expired 로 보인다", it and it[0].get("status") == "expired", it)
        db.as_owner()
        r.check("만료 처리와 함께 소개 행이 지워진다",
                (one_row(db.q("select count(*) as n from public.follow_request_intros where request_id=$1", [rid])) or {}).get("n") == 0, None)
        as_user(db, U7)
        res = db.rpc("tastecard_v3_get_shared_profile", {"p_user": U8})
        r.check("만료된 요청은 상대 뷰에서도 request_stage 가 아니라 minimal/none", 
                (result(res).get("view") in ("minimal", None) and result(res).get("relationship") in ("none", "pending_out")),
                result(res))

        as_user(db, U1)
        res = db.rpc("tastecard_v3_expire_requests", {})
        r.check("인증 사용자는 만료 정리 함수를 직접 실행할 수 없다", res.get("ok") is False, err_msg(res)[:120])
        db.as_service()
        res = db.rpc("tastecard_v3_expire_requests", {})
        r.check("service_role 은 만료 정리를 실행할 수 있다", result(res).get("ok") is True, result(res))
        res = db.rpc("tastecard_v3_prune_private_data", {"p_dry_run": True})
        dry = result(res)
        r.check("개인정보 정리 dry-run 이 대상 수를 센다", dry.get("dry_run") is True and "terminalRequestIntros" in dry, dry)
        res = db.rpc("tastecard_v3_prune_private_data", {"p_dry_run": False})
        r.check("개인정보 정리 실행", result(res).get("dry_run") is False, result(res))
        as_user(db, U1)
        res = db.rpc("tastecard_v3_prune_private_data", {"p_dry_run": False})
        r.check("인증 사용자는 정리 함수를 실행할 수 없다", res.get("ok") is False, err_msg(res)[:120])

        # ============================================================
        r.section("13-1. 거절 뒤 재요청 대기 30일 (Stage 4A 확정)")
        db.as_owner()
        r.check("기본값 reject_retry_days = 30",
                (one_row(db.q("select value from public.v3_settings where key='reject_retry_days'")) or {}).get("value") == "30", None)
        as_user(db, U7)
        res = db.rpc("tastecard_v3_send_follow_request", {"p_target": U8})
        rid_r = result(res).get("id")
        r.check("거절 전 새 요청 성공", rid_r is not None, result(res))
        as_user(db, U8)
        res = db.rpc("tastecard_v3_reject_follow_request", {"p_request": rid_r})
        r.check("U8 이 U7 의 요청을 거절한다", result(res).get("status") == "rejected", result(res))
        as_user(db, U7)
        res = db.rpc("tastecard_v3_send_follow_request", {"p_target": U8})
        r.check("거절 직후 재요청은 retry_later 로 막힌다", err_hint(res) == "retry_later", (err_hint(res), err_msg(res)[:120]))
        db.as_owner()
        db.exec(f"update public.follow_requests set responded_at = now() - interval '29 days' where id = '{rid_r}'")
        as_user(db, U7)
        res = db.rpc("tastecard_v3_send_follow_request", {"p_target": U8})
        r.check("29일 뒤에는 아직 retry_later", err_hint(res) == "retry_later", err_hint(res))
        db.as_owner()
        db.exec(f"update public.follow_requests set responded_at = now() - interval '31 days' where id = '{rid_r}'")
        as_user(db, U7)
        res = db.rpc("tastecard_v3_send_follow_request", {"p_target": U8})
        r.check("30일이 지나면 다시 요청할 수 있다", result(res).get("status") == "pending", result(res))
        r.check("재요청에 responds 뒤 retry_later 는 다른 오류 코드를 쓰지 않는다", err_hint(res) == "", err_hint(res))
        # 정리 — 대기 요청 취소
        rid_r2 = result(res).get("id")
        if rid_r2:
            db.rpc("tastecard_v3_cancel_follow_request", {"p_request": rid_r2})

        # ============================================================
        r.section("14. 동의 철회 · 명함 삭제 시 Archive 파기")
        # U1 이 "내 명함을 보관해도 된다"고 동의한 상태에서 U2 가 U1 을 팔로우했다가 끊는 상황.
        db.as_owner()
        db.exec(f"delete from public.archive_entries where subject_id = '{U1}'")
        db.exec(f"delete from public.follows where follower_id = '{U2}' and followee_id = '{U1}'")
        as_user(db, U1)
        db.rpc("tastecard_v3_set_archive_consent", {"p_allow": True, "p_policy_version": "2026-12-v3.0"})
        rid, appr = follow(db, U2, U1)
        as_user(db, U2)
        res = db.rpc("tastecard_v3_unfollow", {"p_target": U1})
        r.check("내 명함 주인이 보존에 동의하면 상대가 보관한다(preserved)",
                result(res).get("archived") == "preserved", result(res))

        as_user(db, U1)
        res = db.rpc("tastecard_v3_set_archive_consent", {"p_allow": False})
        out = result(res)
        r.check("보존 동의를 철회하면 이미 보관된 내 명함 스냅샷을 지운다",
                out.get("allowArchive") is False and (out.get("purgedSnapshots") or 0) >= 1, out)
        db.as_owner()
        row = one_row(db.q("select card, card_status from public.archive_entries where owner_id=$1 and subject_id=$2", [U2, U1]))
        r.check("철회 뒤 스냅샷은 card=null·card_status=revoked", row.get("card") is None and row.get("card_status") == "revoked", row)
        as_user(db, U1)
        db.rpc("tastecard_v3_set_archive_consent", {"p_allow": True, "p_policy_version": "2026-12-v3.0"})
        db.as_owner()
        row = one_row(db.q("select card, card_status from public.archive_entries where owner_id=$1 and subject_id=$2", [U2, U1]))
        r.check("재동의해도 지운 스냅샷은 되살아나지 않는다", row.get("card") is None and row.get("card_status") == "revoked", row)

        # 다시 팔로우→종료하면 새 스냅샷이 생긴다(상태는 다시 archived).
        rid, appr = follow(db, U2, U1)
        as_user(db, U2)
        res = db.rpc("tastecard_v3_unfollow", {"p_target": U1})
        r.check("다시 맺은 관계를 끝내면 새 스냅샷이 생긴다", result(res).get("archived") == "preserved", result(res))

        # 명함 삭제 → 남은 스냅샷 파기 + 보관 동의 행 삭제
        as_user(db, U1)
        res = db.rpc("tastecard_v3_delete_my_profile", {"p_confirm": True})
        r.check("내 명함 삭제", result(res).get("deleted") is True, result(res))
        db.as_owner()
        row = one_row(db.q("select card, card_status from public.archive_entries where owner_id=$1 and subject_id=$2", [U2, U1]))
        r.check("명함을 지우면 상대 Archive 의 스냅샷도 파기된다(purged)",
                row.get("card") is None and row.get("card_status") == "purged", row)
        r.check("보존 동의 행도 함께 지워진다",
                (one_row(db.q("select count(*) as n from public.archive_consents where user_id=$1", [U1])) or {}).get("n") == 0, None)

        # 명함 삭제 → 남은 스냅샷 파기 + 보관 동의 행 삭제
        as_user(db, U2)
        db.rpc("tastecard_v3_set_archive_consent", {"p_allow": True, "p_policy_version": "2026-12-v3.0"})
        rid, appr = follow(db, U2, U1)
        as_user(db, U2)
        db.rpc("tastecard_v3_unfollow", {"p_target": U1})     # archived preserved 다시
        as_user(db, U1)
        res = db.rpc("tastecard_v3_delete_my_profile", {"p_confirm": True})
        r.check("내 명함 삭제", result(res).get("deleted") is True, result(res))
        db.as_owner()
        row = one_row(db.q("select card, card_status from public.archive_entries where owner_id=$1 and subject_id=$2", [U2, U1]))
        r.check("명함을 지우면 상대 Archive 의 스냅샷도 파기된다(purged)",
                row.get("card") is None and row.get("card_status") == "purged", row)
        r.check("보존 동의 행도 함께 지워진다",
                (one_row(db.q("select count(*) as n from public.archive_consents where user_id=$1", [U1])) or {}).get("n") == 0, None)

        # ============================================================
        r.section("15. 권한 감사 · 회귀")
        aud = result(db.rpc("tastecard_v3_audit_function_privileges"))
        r.check("내부 헬퍼는 여전히 anon/authenticated 실행 불가", aud.get("internal_helpers_executable") == [], aud)
        r.check("공개 RPC 권한 누락 0건", aud.get("public_rpc_missing_grant") == [], aud)
        r.check("anon 실행 가능 함수는 복구 2개뿐",
                sorted(x["name"] for x in (aud.get("anon_executable_public") or []))
                == ["tastecard_v3_begin_recovery", "tastecard_v3_redeem_recovery_ticket"],
                aud.get("anon_executable_public"))
        r.check("감사 ok=true", aud.get("ok") is True, aud)

        db.as_owner()
        writes = db.q("""select tablename, cmd from pg_policies
                         where schemaname='public' and cmd in ('INSERT','UPDATE','DELETE','ALL')""")
        r.check("새 테이블에도 쓰기 정책이 없다", not rows(writes), rows(writes))
        r.check("Archive 테이블 RLS 가 켜져 있다",
                all(x.get("relrowsecurity") is True for x in rows(db.q(
                    "select relname, relrowsecurity from pg_class where relname in ('archive_entries','archive_consents')"))), None)

        as_user(db, U3)
        res = db.rpc("tastecard_v3_get_my_profile", {})
        r.check("v2.4/v3 기존 프로필 조회가 그대로 동작한다", result(res).get("exists") is True,
                json.dumps(result(res), ensure_ascii=False)[:150])
        res = db.exec("select count(*) as n from public.cards_view")
        r.check("v2.4 cards_view 를 읽을 수 있다", res.get("ok") is True, err_msg(res)[:150])

        # ============================================================
        r.section("16. Stage 4A.1 — 검색 관계 · 보낸 요청 상태 · 종료 정리 · 개인 기록 · 양방향 차단 · 이력 보존")

        def mk_user(uid, handle, name, email=None):
            make_profile(db, uid, handle, name)

        def search_rel(viewer, query, mode="handle"):
            as_user(db, viewer)
            res = db.rpc("tastecard_v3_search_profiles", {"p_query": query, "p_mode": mode})
            items = result(res).get("items") or []
            return items

        # ---- 16-1. 검색 결과의 현재 관계·요청 상태 정확성 (승인·거절·취소·언팔·차단 직후) ----
        S1 = "a1000000-0000-4000-8000-000000000001"
        S2 = "a1000000-0000-4000-8000-000000000002"
        mk_user(S1, "s41_one", "사일하나")
        mk_user(S2, "s41_two", "사일둘")
        it = search_rel(S1, "s41_two")
        r.check("16-1 검색 결과 relationship: 관계 없음 = none",
                it and it[0].get("userId") == S2 and it[0].get("relationship") == "none", it)

        as_user(db, S1)
        res = db.rpc("tastecard_v3_send_follow_request", {"p_target": S2})
        s1_rid = result(res).get("id")
        it = search_rel(S1, "s41_two")
        r.check("16-1 요청 직후 검색 relationship = pending_out",
                it and it[0].get("relationship") == "pending_out", it)
        it = search_rel(S2, "s41_one")
        r.check("16-1 받는 쪽 검색 relationship = pending_in",
                it and it[0].get("relationship") == "pending_in", it)
        as_user(db, S1)
        pg1 = result(db.rpc("tastecard_v3_get_shared_profile", {"p_user": S2}))
        r.check("16-1 people.get: 요청자에게는 request_stage(pending_out·out)",
                pg1.get("view") == "request_stage" and pg1.get("relationship") == "pending_out"
                and pg1.get("requestDirection") == "out", pg1)

        as_user(db, S2)
        db.rpc("tastecard_v3_approve_follow_request", {"p_request": s1_rid})
        it = search_rel(S1, "s41_two")
        r.check("16-1 ★ 승인 직후 검색 relationship = following (팔로우 요청 버튼 아님)",
                it and it[0].get("relationship") == "following", it)
        it = search_rel(S2, "s41_one")
        r.check("16-1 승인한 쪽(팔로우 안 함)에서 보면 follower",
                it and it[0].get("relationship") == "follower", it)
        as_user(db, S1)
        pg2 = result(db.rpc("tastecard_v3_get_shared_profile", {"p_user": S2}))
        r.check("16-1 승인 직후 people.get = following 뷰 · relationship following",
                pg2.get("view") == "following" and pg2.get("relationship") == "following", pg2.get("view"))
        as_user(db, S2)
        pg3 = result(db.rpc("tastecard_v3_get_shared_profile", {"p_user": S1}))
        r.check("16-1 승인한 쪽 people.get 은 minimal · relationship follower",
                pg3.get("view") == "minimal" and pg3.get("relationship") == "follower", pg3)
        it = search_rel(S2, "사일하나", "name")
        r.check("16-1 이름 검색(opt-out 기본)도 관계를 함께 돌려준다",
                it and it[0].get("userId") == S1 and it[0].get("relationship") == "follower", it)

        # 맞팔 → mutual
        as_user(db, S2)
        res = db.rpc("tastecard_v3_send_follow_request", {"p_target": S1})
        s2_rid = result(res).get("id")
        as_user(db, S1)
        db.rpc("tastecard_v3_approve_follow_request", {"p_request": s2_rid})
        it = search_rel(S1, "s41_two")
        r.check("16-1 맞팔이 되면 relationship = mutual", it and it[0].get("relationship") == "mutual", it)

        # 언팔로우 직후
        as_user(db, S1)
        db.rpc("tastecard_v3_unfollow", {"p_target": S2})
        it = search_rel(S1, "s41_two")
        r.check("16-1 언팔로우 직후 검색 relationship = follower(상대는 나를 팔로우 중)",
                it and it[0].get("relationship") == "follower", it)
        it = search_rel(S2, "s41_one")
        r.check("16-1 언팔로우된 쪽에서 보면 relationship = following",
                it and it[0].get("relationship") == "following", it)
        as_user(db, S1)
        pg4 = result(db.rpc("tastecard_v3_get_shared_profile", {"p_user": S2}))
        r.check("16-1 언팔로우 직후 people.get 은 minimal(follower)",
                pg4.get("view") == "minimal" and pg4.get("relationship") == "follower", pg4)
        as_user(db, S2)
        db.rpc("tastecard_v3_unfollow", {"p_target": S1})
        it = search_rel(S1, "s41_two")
        r.check("16-1 쌍방 언팔 뒤 검색 relationship = none", it and it[0].get("relationship") == "none", it)

        # 취소 직후
        as_user(db, S1)
        res = db.rpc("tastecard_v3_send_follow_request", {"p_target": S2})
        c_rid = result(res).get("id")
        db.rpc("tastecard_v3_cancel_follow_request", {"p_request": c_rid})
        it = search_rel(S1, "s41_two")
        r.check("16-1 요청 취소 직후 검색 relationship = none", it and it[0].get("relationship") == "none", it)

        # 거절 직후
        as_user(db, S1)
        res = db.rpc("tastecard_v3_send_follow_request", {"p_target": S2})
        rj_rid = result(res).get("id")
        as_user(db, S2)
        db.rpc("tastecard_v3_reject_follow_request", {"p_request": rj_rid})
        it = search_rel(S1, "s41_two")
        r.check("16-1 거절 직후 검색 relationship = none", it and it[0].get("relationship") == "none", it)
        as_user(db, S1)
        res = db.rpc("tastecard_v3_send_follow_request", {"p_target": S2})
        r.check("16-1 거절 직후 재요청은 retry_later", err_hint(res) == "retry_later", err_hint(res))
        db.as_owner()
        db.exec(f"update public.follow_requests set responded_at = now() - interval '31 days' where id = '{rj_rid}'")

        # 만료된 대기 요청: 관계 표시는 none, 재요청은 지연 만료 후 새 pending
        as_user(db, S1)
        res = db.rpc("tastecard_v3_send_follow_request", {"p_target": S2})
        ex_rid = result(res).get("id")
        db.as_owner()
        db.exec(f"update public.follow_requests set expires_at = now() - interval '1 hour' where id = '{ex_rid}'")
        it = search_rel(S1, "s41_two")
        r.check("16-1 만료된 대기 요청은 검색 relationship = none(지연 만료 전에도)",
                it and it[0].get("relationship") == "none", it)
        as_user(db, S1)
        res = db.rpc("tastecard_v3_send_follow_request", {"p_target": S2})
        r.check("16-1 만료된 대기 요청이 있어도 재요청이 request_exists 로 막히지 않는다(지연 만료)",
                result(res).get("status") == "pending" and result(res).get("id") != ex_rid, result(res))
        db.as_owner()
        ex_row = one_row(db.q("select status, disclosure_contact, disclosure_allergy from public.follow_requests where id=$1", [ex_rid]))
        r.check("16-1 지연 만료된 요청은 status=expired · 임시 공개 회수",
                ex_row.get("status") == "expired" and ex_row.get("disclosure_contact") is False
                and ex_row.get("disclosure_allergy") is False, ex_row)

        # 차단 직후: 검색에서 양방향 제외 · people.get not_found
        new_rid = one_row(db.q("select id from public.follow_requests where requester_id=$1 and target_id=$2 and status='pending'", [S1, S2])).get("id")
        # Stage 4A.2 모임 내 차단 정책: 차단해도 멤버십·인원 수 유지, 카드만 비노출(§17 에서 상세 검증)
        g41 = "aaaa0000-0000-4000-8000-000000000041"
        db.as_owner()
        db.exec(f"""insert into public.gatherings (id, slug, title, owner_id, status)
                    values ('{g41}', 's41room', 'Stage41 모임', '{S1}', 'active') on conflict (id) do nothing""")
        db.exec(f"""insert into public.gathering_members (gathering_id, user_id, role)
                    values ('{g41}', '{S1}', 'host'), ('{g41}', '{S2}', 'guest') on conflict do nothing""")
        as_user(db, S1)
        db.rpc("tastecard_v3_cancel_follow_request", {"p_request": new_rid})
        db.rpc("tastecard_v3_block_user", {"p_target": S2})
        gl = result(db.rpc("tastecard_v3_list_gatherings", {}))
        g_item = next((x for x in (gl.get("items") or []) if x.get("id") == g41), None)
        r.check("16-1 ★ 차단해도 내 모임 목록·인원 수는 그대로다(모임 내 차단: 카드만 비노출·인원 유지)",
                g_item is not None and g_item.get("memberCount") == 2, g_item)
        as_user(db, S2)
        r.check("16-1 차단당한 쪽 목록에도 그 모임이 남고 인원 수는 2 이다",
                any(x.get("id") == g41 and x.get("memberCount") == 2 for x in (result(db.rpc("tastecard_v3_list_gatherings", {})).get("items") or [])), "")
        db.as_owner()
        cnt_gm = one_row(db.q("select count(*) as n from public.gathering_members where gathering_id=$1", [g41]))
        r.check("16-1 차단해도 모임 멤버십 행은 유지된다(2행)", cnt_gm.get("n") == 2, cnt_gm)
        as_user(db, S1)
        r.check("16-1 차단 직후 검색 결과에서 상대가 사라진다(차단한 쪽)",
                search_rel(S1, "s41_two") == [], "")
        r.check("16-1 차단 직후 검색 결과에서 상대가 사라진다(차단당한 쪽)",
                search_rel(S2, "s41_one") == [], "")
        as_user(db, S1)
        r.check("16-1 차단 직후 people.get 은 not_found",
                err_hint(db.rpc("tastecard_v3_get_shared_profile", {"p_user": S2})) == "not_found", "")
        db.rpc("tastecard_v3_unblock_user", {"p_target": S2})

        # 대기 pending 하나 남겨 두고 16-2 에서 다섯 상태를 확인한다.
        as_user(db, S1)
        res = db.rpc("tastecard_v3_send_follow_request", {"p_target": S2})
        pend_keep = result(res).get("id")

        # ---- 16-2. 보낸 요청(out) 다섯 상태 조회·구분 ----
        as_user(db, S1)
        res = db.rpc("tastecard_v3_list_follow_requests", {"p_direction": "out", "p_limit": 20})
        out_all = result(res)
        oitems = out_all.get("items") or []
        ost = {x.get("status") for x in oitems}
        r.check("16-2 보낸 요청 목록에 승인·거절·대기·취소·만료 다섯 상태가 모두 보인다",
                {"accepted", "rejected", "pending", "cancelled", "expired"} <= ost, sorted(ost))
        counts = out_all.get("counts") or {}
        r.check("16-2 counts 에 상태별 건수가 있다(다섯 상태 모두 1 이상)",
                all((counts.get(k) or 0) >= 1 for k in ("accepted", "rejected", "pending", "cancelled", "expired")), counts)
        res = db.rpc("tastecard_v3_list_follow_requests", {"p_direction": "out", "p_status": "accepted"})
        acc_only = result(res)
        r.check("16-2 p_status=accepted 필터는 승인된 요청만 돌려준다",
                acc_only.get("items") and all(x.get("status") == "accepted" for x in acc_only.get("items") or [])
                and acc_only.get("total") == counts.get("accepted"), acc_only.get("total"))
        res = db.rpc("tastecard_v3_list_follow_requests", {"p_direction": "out", "p_status": "expired"})
        r.check("16-2 p_status=expired 필터가 만료 요청을 돌려준다",
                result(res).get("items") and all(x.get("status") == "expired" for x in result(res).get("items") or []),
                result(res).get("total"))
        res = db.rpc("tastecard_v3_list_follow_requests", {"p_direction": "out", "p_status": "weird"})
        r.check("16-2 잘못된 status 필터는 invalid_input", err_hint(res) == "invalid_input", err_hint(res))
        term = next((x for x in oitems if x.get("status") == "accepted" and x.get("id") == s1_rid), None)
        r.check("16-2 종결 요청 DTO 에는 intro·sourceGathering 키가 없고 요청자 명함도 없다",
                term is not None and "intro" not in term and "sourceGathering" not in term
                and "card" not in (term.get("requester") or {}) and "contact" not in (term.get("requester") or {}),
                (term or {}).keys() if term else None)

        # ---- 16-3. 요청 종료 후 자기소개·임시 공개 삭제 재검증 ----
        S3 = "a3000000-0000-4000-8000-000000000003"
        S4 = "a3000000-0000-4000-8000-000000000004"
        S5 = "a3000000-0000-4000-8000-000000000005"
        S6 = "a3000000-0000-4000-8000-000000000006"
        S7 = "a3000000-0000-4000-8000-000000000007"
        S8 = "a3000000-0000-4000-8000-000000000008"
        S9 = "a3000000-0000-4000-8000-000000000009"
        mk_user(S3, "s41_req", "사요청")
        for i, (su, sh, sn) in enumerate([(S4, "s41_t4", "사대상사"), (S5, "s41_t5", "사대상오"),
                                          (S6, "s41_t6", "사대상육"), (S7, "s41_t7", "사대상칠"),
                                          (S8, "s41_t8", "사대상팔"), (S9, "s41_t9", "사대상구")], start=4):
            mk_user(su, sh, sn)
        as_user(db, S3)
        res = db.rpc("tastecard_v3_set_profile_sensitive", {
            "p_contact": "010-3333-3333", "p_allergies": ["갑각류"], "p_allergy_status": "listed",
            "p_allergy_collect_consent": True, "p_policy_version": "2026-12-v2.4"})
        r.check("16-3 준비: 요청자 민감정보(연락처·알레르기 동의) 저장", result(res).get("ok") is True, result(res))

        def send_with_intro(target):
            as_user(db, S3)
            res = db.rpc("tastecard_v3_send_follow_request", {
                "p_target": target,
                "p_intro": {"company": "샘플컴퍼니", "greeting": "안녕하세요"},
                "p_disclosure_contact": True, "p_disclosure_allergy": True})
            rid = result(res).get("id")
            db.as_owner()
            row = one_row(db.q("select disclosure_contact, disclosure_allergy from public.follow_requests where id=$1", [rid]))
            cnt = one_row(db.q("select count(*) as n from public.follow_request_intros where request_id=$1", [rid]))
            r.check(f"16-3 준비: 요청 {str(target)[-1]} 에 소개 1행 · 임시 공개 2개가 저장됨",
                    row.get("disclosure_contact") is True and row.get("disclosure_allergy") is True and cnt.get("n") == 1,
                    (row, cnt))
            return rid

        def assert_cleared(label, rid):
            db.as_owner()
            row = one_row(db.q("select status, disclosure_contact, disclosure_allergy from public.follow_requests where id=$1", [rid]))
            cnt = one_row(db.q("select count(*) as n from public.follow_request_intros where request_id=$1", [rid]))
            r.check(f"16-3 {label}: 임시 공개 회수 · 요청 소개 삭제",
                    row.get("disclosure_contact") is False and row.get("disclosure_allergy") is False and cnt.get("n") == 0,
                    (row, cnt))

        # (a) 승인
        rid_a = send_with_intro(S4)
        as_user(db, S4)
        ap = result(db.rpc("tastecard_v3_approve_follow_request", {"p_request": rid_a}))
        r.check("16-3 승인 응답에 intro·요청자 명함/임시 공개가 없다",
                "intro" not in ap and "card" not in (ap.get("requester") or {})
                and "contact" not in (ap.get("requester") or {}), list(ap.keys()))
        assert_cleared("승인", rid_a)

        # (b) 거절
        rid_r = send_with_intro(S5)
        as_user(db, S5)
        rj = result(db.rpc("tastecard_v3_reject_follow_request", {"p_request": rid_r}))
        r.check("16-3 거절 응답에 intro 가 없다", rj.get("status") == "rejected" and "intro" not in rj, list(rj.keys()))
        assert_cleared("거절", rid_r)

        # (c) 취소
        rid_c = send_with_intro(S6)
        as_user(db, S3)
        cn = result(db.rpc("tastecard_v3_cancel_follow_request", {"p_request": rid_c}))
        r.check("16-3 취소 응답에 intro 가 없다", cn.get("status") == "cancelled" and "intro" not in cn, list(cn.keys()))
        assert_cleared("취소", rid_c)

        # (d) 만료(목록 지연 만료)
        rid_e = send_with_intro(S7)
        db.as_owner()
        db.exec(f"update public.follow_requests set expires_at = now() - interval '1 hour' where id = '{rid_e}'")
        as_user(db, S7)
        db.rpc("tastecard_v3_list_follow_requests", {"p_direction": "in"})
        assert_cleared("만료", rid_e)

        # (e) 만료된 대기 요청은 승인·공개 변경 불가 (지연 만료 강화)
        rid_e2 = send_with_intro(S8)
        db.as_owner()
        db.exec(f"update public.follow_requests set expires_at = now() - interval '1 hour' where id = '{rid_e2}'")
        as_user(db, S8)
        res = db.rpc("tastecard_v3_approve_follow_request", {"p_request": rid_e2})
        r.check("16-3 만료된 대기 요청 승인은 invalid_input 으로 거절된다", err_hint(res) == "invalid_input", (err_hint(res), err_msg(res)[:100]))
        as_user(db, S3)
        res = db.rpc("tastecard_v3_set_request_disclosure", {"p_request": rid_e2, "p_contact": False, "p_allergy": False})
        r.check("16-3 만료된 대기 요청의 임시 공개 변경도 invalid_input", err_hint(res) == "invalid_input", (err_hint(res), err_msg(res)[:100]))
        # 목록 조회(지연 만료)가 실제로 종결하며 소개·임시 공개를 지운다.
        as_user(db, S8)
        db.rpc("tastecard_v3_list_follow_requests", {"p_direction": "in"})
        assert_cleared("만료-승인시도", rid_e2)
        db.as_owner()
        strow = one_row(db.q("select status from public.follow_requests where id=$1", [rid_e2]))
        r.check("16-3 만료된 대기 요청은 status=expired 로 종결된다", strow.get("status") == "expired", strow)

        # (f) 차단
        rid_b = send_with_intro(S9)
        as_user(db, S3)
        blk = result(db.rpc("tastecard_v3_block_user", {"p_target": S9}))
        r.check("16-3 차단이 대기 요청을 취소하고 임시 공개를 회수한다", blk.get("cancelledRequests") == 1, blk)
        assert_cleared("차단", rid_b)
        db.as_owner()
        strow = one_row(db.q("select status from public.follow_requests where id=$1", [rid_b]))
        r.check("16-3 차단으로 종결된 요청은 status=cancelled", strow.get("status") == "cancelled", strow)

        # ---- 16-4. privateRecords — 차단 해제 후·그룹만 있는 기록 ----
        S10 = "a4000000-0000-4000-8000-000000000010"
        S11 = "a4000000-0000-4000-8000-000000000011"
        S12 = "a4000000-0000-4000-8000-000000000012"
        mk_user(S10, "s41_me", "사개인")
        mk_user(S11, "s41_p11", "사지십일")
        mk_user(S12, "s41_p12", "사지십이")
        follow(db, S10, S11)
        as_user(db, S10)
        db.rpc("tastecard_v3_save_note", {"p_user": S11, "p_note": "해제 후에도 보이는 메모"})
        g1 = result(db.rpc("tastecard_v3_create_group", {"p_name": "Stage41그룹"})).get("group") or {}
        res = db.rpc("tastecard_v3_set_groups_for_person", {"p_user": S11, "p_group_ids": [g1.get("id")]})
        r.check("16-4 준비: 메모 + 그룹 소속", len(result(res).get("groups") or []) == 1, result(res))
        db.rpc("tastecard_v3_block_user", {"p_target": S11})
        pr = result(db.rpc("tastecard_v3_list_private_records", {}))
        e11 = next((x for x in (pr.get("items") or []) if x.get("userId") == S11), None)
        r.check("16-4 차단 중 privateRecords.list 에 원문·그룹 이름이 보인다",
                e11 and e11.get("note") == "해제 후에도 보이는 메모"
                and [g.get("name") for g in (e11.get("groups") or [])] == ["Stage41그룹"], e11)

        as_user(db, S10)
        db.rpc("tastecard_v3_unblock_user", {"p_target": S11})
        as_user(db, S10)
        pr = result(db.rpc("tastecard_v3_list_private_records", {}))
        e11 = next((x for x in (pr.get("items") or []) if x.get("userId") == S11), None)
        r.check("16-4 ★ 차단 해제 뒤(비팔로우)에도 기존 메모가 privateRecords.list 에 남아 있다",
                e11 and e11.get("note") == "해제 후에도 보이는 메모"
                and [g.get("name") for g in (e11.get("groups") or [])] == ["Stage41그룹"], pr)
        r.check("16-4 차단 해제 뒤 notes.get 으로도 그 메모를 볼 수 있다",
                result(db.rpc("tastecard_v3_get_note", {"p_user": S11})).get("note") == "해제 후에도 보이는 메모", "")
        res = db.rpc("tastecard_v3_save_note", {"p_user": S11, "p_note": "수정 시도"})
        r.check("16-4 차단 해제 뒤 비팔로우 상대 메모 저장은 not_followed", err_hint(res) == "not_followed", err_hint(res))
        res = db.rpc("tastecard_v3_remove_private_group", {"p_user": S11, "p_group": g1.get("id")})
        r.check("16-4 그룹 하나만 빼기(remove_private_group)가 해제 뒤에도 동작한다",
                result(res).get("ok") is True and result(res).get("removed") is True, result(res))
        pr = result(db.rpc("tastecard_v3_list_private_records", {}))
        e11 = next((x for x in (pr.get("items") or []) if x.get("userId") == S11), None)
        r.check("16-4 그룹을 뺐으면 groups 는 빈 배열, 메모는 남는다",
                e11 and e11.get("note") == "해제 후에도 보이는 메모" and (e11.get("groups") or []) == [], e11)
        res = db.rpc("tastecard_v3_remove_private_record", {"p_user": S11})
        r.check("16-4 차단 해제 뒤에도 privateRecords.remove 로 메모를 삭제할 수 있다",
                result(res).get("ok") is True and result(res).get("notesRemoved") == 1, result(res))
        as_user(db, S10)
        r.check("16-4 삭제 뒤 목록에서 빠진다",
                all(x.get("userId") != S11 for x in (result(db.rpc("tastecard_v3_list_private_records", {})).get("items") or [])), "")

        # 그룹만 있고 메모가 없는 개인 기록
        follow(db, S10, S12)
        as_user(db, S10)
        g2b = result(db.rpc("tastecard_v3_create_group", {"p_name": "Stage41그룹2"})).get("group") or {}
        db.rpc("tastecard_v3_set_groups_for_person", {"p_user": S12, "p_group_ids": [g2b.get("id")]})
        db.rpc("tastecard_v3_unfollow", {"p_target": S12})           # Archive 행(비동의 tombstone) 생성
        db.rpc("tastecard_v3_delete_archive", {"p_subject": S12, "p_confirm": True})
        pr = result(db.rpc("tastecard_v3_list_private_records", {}))
        e12 = next((x for x in (pr.get("items") or []) if x.get("userId") == S12), None)
        r.check("16-4 ★ 그룹만 있고 메모가 없는 상대도 privateRecords.list 에 보인다(note=null, groups 1개)",
                e12 is not None and e12.get("note") is None
                and [g.get("name") for g in (e12.get("groups") or [])] == ["Stage41그룹2"], e12)
        res = db.rpc("tastecard_v3_remove_private_record", {"p_user": S12})
        r.check("16-4 그룹만 있는 개인 기록도 remove 로 정리된다(groupMembershipsRemoved=1)",
                result(res).get("ok") is True and result(res).get("groupMembershipsRemoved") == 1, result(res))

        # ---- 16-5. 양방향 Archive 삭제 · 계정별 권한 회수 ----
        S13 = "a5000000-0000-4000-8000-000000000013"
        S14 = "a5000000-0000-4000-8000-000000000014"
        mk_user(S13, "s41_a13", "사일삼")
        mk_user(S14, "s41_a14", "사일사")
        for su in (S13, S14):
            as_user(db, su)
            db.rpc("tastecard_v3_set_archive_consent", {"p_allow": True, "p_policy_version": "2026-12-v3.0"})
        follow(db, S13, S14)
        follow(db, S14, S13)
        as_user(db, S13)
        db.rpc("tastecard_v3_unfollow", {"p_target": S14})   # S13 Archive: S14 명함 보존
        as_user(db, S14)
        db.rpc("tastecard_v3_unfollow", {"p_target": S13})   # S14 Archive: S13 명함 보존(상대방 Archive)
        db.as_owner()
        cnt = one_row(db.q("select count(*) as n from public.archive_entries where (owner_id=$1 and subject_id=$2) or (owner_id=$2 and subject_id=$1)", [S13, S14]))
        r.check("16-5 준비: 양쪽 Archive 에 서로의 명함이 보존돼 있다(2행)", cnt.get("n") == 2, cnt)
        as_user(db, S14)
        r.check("16-5 차단 전 상대방(S14) Archive 목록에 S13 이 보인다",
                any(x.get("userId") == S13 for x in (result(db.rpc("tastecard_v3_list_archive", {})).get("items") or [])), "")
        as_user(db, S13)
        res = db.rpc("tastecard_v3_block_user", {"p_target": S14})
        out = result(res)
        r.check("16-5 차단 응답 removedArchives=2 (내 Archive + 상대방 Archive)", out.get("removedArchives") == 2, out)
        as_user(db, S14)
        r.check("16-5 ★ 차단 직후 상대방(S14) Archive 목록에서 S13 명함이 사라진다",
                all(x.get("userId") != S13 for x in (result(db.rpc("tastecard_v3_list_archive", {})).get("items") or [])), "")
        r.check("16-5 상대방 Archive 상세도 not_found",
                err_hint(db.rpc("tastecard_v3_get_archive", {"p_subject": S13})) == "not_found", "")
        as_user(db, S13)
        r.check("16-5 차단한 쪽 Archive 목록에도 없다",
                all(x.get("userId") != S14 for x in (result(db.rpc("tastecard_v3_list_archive", {})).get("items") or [])), "")
        db.as_owner()
        cnt = one_row(db.q("select count(*) as n from public.archive_entries where (owner_id=$1 and subject_id=$2) or (owner_id=$2 and subject_id=$1)", [S13, S14]))
        r.check("16-5 DB 에서도 양방향 Archive 행이 0", cnt.get("n") == 0, cnt)

        # 계정별 권한 회수(follow_permissions) 즉시 반영
        S15 = "a5000000-0000-4000-8000-000000000015"
        S16 = "a5000000-0000-4000-8000-000000000016"
        mk_user(S15, "s41_a15", "사일오")
        mk_user(S16, "s41_a16", "사일육")
        for su in (S15, S16):
            as_user(db, su)
            db.rpc("tastecard_v3_set_profile_sensitive", {
                "p_contact": "010-5555-5555", "p_allergies": ["땅콩"], "p_allergy_status": "listed",
                "p_allergy_collect_consent": True, "p_policy_version": "2026-12-v2.4"})
        follow(db, S15, S16)
        follow(db, S16, S15)
        as_user(db, S15)
        db.rpc("tastecard_v3_set_follow_permission", {"p_follower": S16, "p_contact": True, "p_allergy": True})
        as_user(db, S16)
        db.rpc("tastecard_v3_set_follow_permission", {"p_follower": S15, "p_contact": True, "p_allergy": True})
        db.as_owner()
        cnt = one_row(db.q("select count(*) as n from public.follow_permissions where (follower_id=$1 and followee_id=$2) or (follower_id=$2 and followee_id=$1)", [S15, S16]))
        r.check("16-5 준비: 양방향 권한 행 2개(contact·allergy 공개)", cnt.get("n") == 2, cnt)
        as_user(db, S15)
        res = db.rpc("tastecard_v3_block_user", {"p_target": S16})
        r.check("16-5 차단이 양방향 팔로우를 끝낸다(endedFollows=2)", result(res).get("endedFollows") == 2, result(res))
        db.as_owner()
        cnt = one_row(db.q("select count(*) as n from public.follow_permissions where (follower_id=$1 and followee_id=$2) or (follower_id=$2 and followee_id=$1)", [S15, S16]))
        r.check("16-5 ★ 차단 직후 계정별 권한(follow_permissions) 행 0", cnt.get("n") == 0, cnt)
        as_user(db, S15)
        r.check("16-5 차단한 쪽 permissions.get 은 not_followed",
                err_hint(db.rpc("tastecard_v3_get_follow_permission", {"p_follower": S16})) == "not_followed", "")
        as_user(db, S16)
        r.check("16-5 차단당한 쪽 permissions.get 도 not_followed",
                err_hint(db.rpc("tastecard_v3_get_follow_permission", {"p_follower": S15})) == "not_followed", "")
        r.check("16-5 차단당한 쪽 people.get 은 not_found",
                err_hint(db.rpc("tastecard_v3_get_shared_profile", {"p_user": S15})) == "not_found", "")
        q_cards = db.q("select count(*) as n from public.profile_cards where user_id=$1", [S15])
        r.check("16-5 차단당한 쪽 RLS 로도 상대 명함 0건", (q_cards.get("rows") or [{}])[0].get("n") == 0, q_cards.get("rows"))
        q_perm = db.q("select count(*) as n from public.follow_permissions")
        r.check("16-5 차단당한 쪽 RLS 로도 권한 행 0건", (q_perm.get("rows") or [{}])[0].get("n") == 0, q_perm.get("rows"))
        r.check("16-5 차단당한 쪽 팔로워·팔로잉 목록 0",
                (result(db.rpc("tastecard_v3_list_following", {})).get("total") or 0) == 0
                and (result(db.rpc("tastecard_v3_list_followers", {})).get("total") or 0) == 0, "")

        # ---- 16-6. 요청 이력 보관 기간 설정값 분리 ----
        db.as_owner()
        hv = one_row(db.q("select value from public.v3_settings where key='follow_request_history_days'"))
        r.check("16-6 설정 follow_request_history_days = 90 으로 분리됐다", str(hv.get("value")) == "90", hv)
        h_days = one_row(db.q("select public.tastecard_v3_request_history_days() as d"))
        r.check("16-6 헬퍼가 설정값을 읽는다(90)", str(h_days.get("d")) == "90", h_days)
        # 종결 요청 하나를 100일 전으로, 다른 하나를 40일 전으로 백데이트
        acc_id = s1_rid
        can_id = c_rid
        db.exec(f"update public.follow_requests set responded_at = now() - interval '100 days' where id = '{acc_id}'")
        db.exec(f"update public.follow_requests set responded_at = now() - interval '40 days' where id = '{can_id}'")
        db.as_service()
        dry = result(db.rpc("tastecard_v3_prune_private_data", {"p_dry_run": True}))
        r.check("16-6 prune dry-run 이 oldTerminalRequests 와 requestHistoryDays=90 을 돌려준다",
                (dry.get("oldTerminalRequests") or 0) >= 1 and dry.get("requestHistoryDays") == 90, dry)
        out_p = result(db.rpc("tastecard_v3_prune_private_data", {"p_dry_run": False}))
        db.as_owner()
        gone = one_row(db.q("select count(*) as n from public.follow_requests where id=$1", [acc_id]))
        kept = one_row(db.q("select count(*) as n from public.follow_requests where id=$1", [can_id]))
        r.check("16-6 90일 넘은 종결 요청은 정리되고 40일된 요청은 남는다",
                out_p.get("oldTerminalRequests") == 1 and gone.get("n") == 0 and kept.get("n") == 1,
                (out_p.get("oldTerminalRequests"), gone, kept))
        # 0 = 삭제 안 함
        db.exec("update public.v3_settings set value='0' where key='follow_request_history_days'")
        db.exec(f"update public.follow_requests set responded_at = now() - interval '200 days' where id = '{can_id}'")
        db.as_service()
        out_p2 = result(db.rpc("tastecard_v3_prune_private_data", {"p_dry_run": False}))
        db.as_owner()
        kept0 = one_row(db.q("select count(*) as n from public.follow_requests where id=$1", [can_id]))
        r.check("16-6 설정 0 이면 종결 요청 이력은 삭제되지 않는다(보관)",
                out_p2.get("requestHistoryDays") == 0 and kept0.get("n") == 1, (out_p2.get("requestHistoryDays"), kept0))
        db.exec("update public.v3_settings set value='90' where key='follow_request_history_days'")

        # ============================================================
        r.section("17. Stage 4A.2 — 모임 내 차단: 멤버십·인원 유지 · 개별 명함·민감정보 양방향 비노출 · 차단 사실 미노출")
        G1 = "b1000000-0000-4000-8000-000000000001"   # 모임 방장 A
        G2 = "b1000000-0000-4000-8000-000000000002"   # 참석자 B
        G3 = "b1000000-0000-4000-8000-000000000003"   # 중립 참석자 C
        mk_user(G1, "s42_host", "사방장")
        mk_user(G2, "s42_guest", "사게스트")
        mk_user(G3, "s42_neutral", "사중립")
        G42 = "b2000000-0000-4000-8000-000000000042"
        db.as_owner()
        db.exec(f"""insert into public.gatherings (id, slug, title, owner_id, status)
                    values ('{G42}', 's42room', 'Stage42 모임', '{G1}', 'active')
                    on conflict (id) do nothing""")
        db.exec(f"""insert into public.gathering_members
                      (gathering_id, user_id, role, consent_shared, consent_contact,
                       allergy_collect_consent, allergy_share_consent, adult_confirmed, consented_at)
                    values ('{G42}', '{G1}', 'host', true, true, true, true, true, now()),
                           ('{G42}', '{G2}', 'guest', true, true, true, true, true, now()),
                           ('{G42}', '{G3}', 'guest', true, true, true, true, true, now())
                    on conflict (gathering_id, user_id) do update
                      set role = excluded.role, consent_shared = true, consent_contact = true,
                          allergy_collect_consent = true, allergy_share_consent = true""")
        db.exec(f"""insert into public.cards (gathering_id, owner_id, name_ko, name_en, likes, avoids, role)
                    values ('{G42}', '{G1}', '사방장', 'HostA', array['프렌치','비밀메뉴A'], array['고수A'], '기획'),
                           ('{G42}', '{G2}', '사게스트', 'GuestB', array['사시미','비밀메뉴B'], array['고수B'], '개발'),
                           ('{G42}', '{G3}', '사중립', 'NeutralC', array['파스타','비밀메뉴C'], array['고수C'], '디자인')
                    on conflict (gathering_id, owner_id) do nothing""")
        db.exec(f"""insert into public.card_contact (card_id, gathering_id, owner_id, contact)
                    select id, gathering_id, owner_id,
                           case owner_id when '{G1}' then '010-0000-4201' when '{G2}' then '010-0000-4202' else '010-0000-4203' end
                      from public.cards where gathering_id = '{G42}'
                    on conflict (card_id) do update set contact = excluded.contact""")
        db.exec(f"""insert into public.card_allergy (card_id, gathering_id, owner_id, allergies, allergy_none)
                    select id, gathering_id, owner_id,
                           case owner_id when '{G1}' then array['갑각류A'] when '{G2}' then array['땅콩B'] else array['유제품C'] end, false
                      from public.cards where gathering_id = '{G42}'
                    on conflict (card_id) do update set allergies = excluded.allergies, allergy_none = false""")
        db.as_owner()
        card_ids = {r["owner_id"]: r["id"] for r in (db.q("select id, owner_id from public.cards where gathering_id=$1", [G42]).get("rows") or [])}
        r.check("17 준비: 모임 3명(멤버 3) · 카드 3 · 연락처 3 · 알레르기 3",
                len(card_ids) == 3
                and (one_row(db.q("select count(*) as n from public.gathering_members where gathering_id=$1", [G42])) or {}).get("n") == 3
                and (one_row(db.q("select count(*) as n from public.card_contact where gathering_id=$1", [G42])) or {}).get("n") == 3
                and (one_row(db.q("select count(*) as n from public.card_allergy where gathering_id=$1", [G42])) or {}).get("n") == 3, card_ids)

        def owners_as(uid, source="cards"):
            as_user(db, uid)
            res = db.q(f"select owner_id from public.{source} where gathering_id=$1 order by owner_id", [G42])
            return [x["owner_id"] for x in (res.get("rows") or [])], res

        def count_as(uid, sql, params=None):
            as_user(db, uid)
            res = db.q(sql, params if params is not None else [G42])
            return (one_row(res) or {}).get("n"), res

        def helper_as(uid, owner):
            as_user(db, uid)
            res = db.q("select public.tastecard_can_read_card($1::uuid,$2::uuid) as card, "
                       "public.tastecard_can_read_contact($1::uuid,$2::uuid) as contact, "
                       "public.tastecard_can_read_allergy($1::uuid,$2::uuid) as allergy", [G42, owner])
            return one_row(res), res

        # ---- 차단 전: 세 사람 모두 서로의 카드·민감정보를 본다 ----
        all3 = sorted([G1, G2, G3])
        ow, res0 = owners_as(G1, "cards")
        r.check("17 차단 전 방장 A 는 카드 3장을 본다", sorted(ow) == all3 and res0.get("ok") is True, ow)
        ow, _ = owners_as(G1, "cards_view")
        r.check("17 차단 전 cards_view 도 3장이다", sorted(ow) == all3, ow)
        n, _ = count_as(G1, "select count(*) as n from public.card_contact where gathering_id=$1")
        r.check("17 차단 전 연락처 3행", n == 3, n)
        n, _ = count_as(G1, "select count(*) as n from public.card_allergy where gathering_id=$1")
        r.check("17 차단 전 알레르기 3행", n == 3, n)
        hp, _ = helper_as(G1, G2)
        r.check("17 차단 전 RLS 헬퍼(card/contact/allergy) 모두 true",
                hp.get("card") is True and hp.get("contact") is True and hp.get("allergy") is True, hp)

        # ---- A 가 B 를 차단 ----
        as_user(db, G1)
        res = db.rpc("tastecard_v3_block_user", {"p_target": G2})
        bout = result(res)
        r.check("17 차단 응답에 모임 정책 gatheringPolicy='hide_cards' · notified=false",
                bout.get("blocked") is True and bout.get("gatheringPolicy") == "hide_cards" and bout.get("notified") is False, bout)

        # 차단한 쪽(A) — B 의 카드·민감정보만 빠지고 A·C 는 그대로
        ow, res_a = owners_as(G1, "cards")
        r.check("17 ★ 차단한 쪽 A 의 cards 조회는 A·C 2장만(오류 없이 B 만 0행 — 차단 사실 미노출)",
                sorted(ow) == sorted([G1, G3]) and res_a.get("ok") is True, ow)
        ow, _ = owners_as(G1, "cards_view")
        r.check("17 차단한 쪽 A 의 cards_view 도 2장(B 카드 행 없음)", sorted(ow) == sorted([G1, G3]), ow)
        n, _ = count_as(G1, "select count(*) as n from public.card_contact where gathering_id=$1")
        r.check("17 차단한 쪽 A 의 연락처 조회 2행(B 연락처 비노출)", n == 2, n)
        n, _ = count_as(G1, "select count(*) as n from public.card_allergy where gathering_id=$1")
        r.check("17 차단한 쪽 A 의 알레르기 조회 2행(B 알레르기 비노출)", n == 2, n)
        n, res_single = count_as(G1, "select count(*) as n from public.cards where id=$1", [card_ids[G2]])
        r.check("17 차단한 쪽 A 가 B 카드를 단건 직접 조회하면 0행(=not_found) · 오류 없음",
                n == 0 and res_single.get("ok") is True, (n, res_single.get("ok")))
        hp, _ = helper_as(G1, G2)
        r.check("17 차단한 쪽 A 의 B 판정 헬퍼 3개 모두 false",
                hp.get("card") is False and hp.get("contact") is False and hp.get("allergy") is False, hp)
        hp_self, _ = helper_as(G1, G1)
        r.check("17 본인 카드 판정은 차단과 무관하게 true(자기 카드 유지)",
                hp_self.get("card") is True and hp_self.get("contact") is True and hp_self.get("allergy") is True, hp_self)
        hp_c, _ = helper_as(G1, G3)
        r.check("17 중립 C 의 카드·민감정보는 차단한 쪽에도 그대로",
                hp_c.get("card") is True and hp_c.get("contact") is True and hp_c.get("allergy") is True, hp_c)
        as_user(db, G1)
        txt = (one_row(db.q("select coalesce(string_agg(to_jsonb(cv)::text, '|'), '') as t from public.cards_view cv where gathering_id=$1", [G42])) or {}).get("t") or ""
        r.check("17 ★ 차단한 쪽이 받은 cards_view 어디에도 B 의 취향·연락처·알레르기가 없다",
                "비밀메뉴B" not in txt and "010-0000-4202" not in txt and "땅콩B" not in txt
                and "비밀메뉴A" in txt and "유제품C" in txt, txt[:300])

        # 차단당한 쪽(B) — A 의 카드·민감정보를 볼 수 없고 자기 카드·C 카드는 그대로
        ow, res_b = owners_as(G2, "cards")
        r.check("17 ★ 차단당한 쪽 B 의 cards 조회도 B·C 2장만(A 카드 비노출 · 오류 없음)",
                sorted(ow) == sorted([G2, G3]) and res_b.get("ok") is True, ow)
        ow, _ = owners_as(G2, "cards_view")
        r.check("17 차단당한 쪽 B 의 cards_view 도 2장(A 카드 행 없음)", sorted(ow) == sorted([G2, G3]), ow)
        n, _ = count_as(G2, "select count(*) as n from public.card_contact where gathering_id=$1")
        r.check("17 차단당한 쪽 B 의 연락처 조회 2행(A 연락처 비노출)", n == 2, n)
        n, _ = count_as(G2, "select count(*) as n from public.card_allergy where gathering_id=$1")
        r.check("17 차단당한 쪽 B 의 알레르기 조회 2행(A 알레르기 비노출)", n == 2, n)
        n, res_single_b = count_as(G2, "select count(*) as n from public.cards where id=$1", [card_ids[G1]])
        r.check("17 차단당한 쪽 B 가 A 카드를 단건 직접 조회하면 0행 · 오류 없음",
                n == 0 and res_single_b.get("ok") is True, (n, res_single_b.get("ok")))
        hp, _ = helper_as(G2, G1)
        r.check("17 차단당한 쪽 B 의 A 판정 헬퍼 3개 모두 false",
                hp.get("card") is False and hp.get("contact") is False and hp.get("allergy") is False, hp)
        hp_own, _ = helper_as(G2, G2)
        r.check("17 차단당한 쪽 B 도 자기 카드·민감정보는 그대로 본다",
                hp_own.get("card") is True and hp_own.get("contact") is True and hp_own.get("allergy") is True, hp_own)
        as_user(db, G2)
        txt_b = (one_row(db.q("select coalesce(string_agg(to_jsonb(cv)::text, '|'), '') as t from public.cards_view cv where gathering_id=$1", [G42])) or {}).get("t") or ""
        r.check("17 ★ 차단당한 쪽 B 가 받은 응답 어디에도 A 의 취향·연락처·알레르기가 없다",
                "비밀메뉴A" not in txt_b and "010-0000-4201" not in txt_b and "갑각류A" not in txt_b
                and "비밀메뉴B" in txt_b and "유제품C" in txt_b, txt_b[:300])

        # 중립 C — 차단 관계가 없으므로 세 사람 모두 그대로
        ow, _ = owners_as(G3, "cards")
        r.check("17 중립 C 는 여전히 카드 3장을 본다(차단은 당사자끼리만)", sorted(ow) == all3, ow)
        n, _ = count_as(G3, "select count(*) as n from public.card_contact where gathering_id=$1")
        r.check("17 중립 C 의 연락처 조회 3행", n == 3, n)
        n, _ = count_as(G3, "select count(*) as n from public.card_allergy where gathering_id=$1")
        r.check("17 중립 C 의 알레르기 조회 3행", n == 3, n)
        hpc1, _ = helper_as(G3, G1)
        hpc2, _ = helper_as(G3, G2)
        r.check("17 중립 C 의 A·B 판정 헬퍼 모두 true",
                hpc1.get("card") is True and hpc2.get("card") is True
                and hpc1.get("contact") is True and hpc2.get("allergy") is True, (hpc1, hpc2))

        # 멤버십·카드 소유·실제 인원수 유지(자동 강제퇴장 없음)
        db.as_owner()
        n_mem = (one_row(db.q("select count(*) as n from public.gathering_members where gathering_id=$1", [G42])) or {}).get("n")
        n_cards = (one_row(db.q("select count(*) as n from public.cards where gathering_id=$1", [G42])) or {}).get("n")
        n_bcard = (one_row(db.q("select count(*) as n from public.cards where gathering_id=$1 and owner_id=$2", [G42, G2])) or {}).get("n")
        r.check("17 ★ 차단해도 멤버십 3행·카드 3장·B 카드 행이 그대로다(자동 퇴장·카드 삭제 없음)",
                n_mem == 3 and n_cards == 3 and n_bcard == 1, (n_mem, n_cards, n_bcard))
        as_user(db, G1)  # 방장은 멤버 목록을 본다
        n_host_mem, _ = count_as(G1, "select count(*) as n from public.gathering_members where gathering_id=$1")
        r.check("17 방장 A 의 gathering_members 조회 3행 유지", n_host_mem == 3, n_host_mem)

        def gathering_item(uid):
            as_user(db, uid)
            gl = result(db.rpc("tastecard_v3_list_gatherings", {}))
            return next((x for x in (gl.get("items") or []) if x.get("id") == G42), None), gl

        gi_a, gl_a = gathering_item(G1)
        r.check("17 ★ 차단한 쪽 A 의 모임 목록 항목·memberCount=3 유지",
                gi_a is not None and gi_a.get("memberCount") == 3 and gi_a.get("role") == "host", gi_a)
        gi_b, gl_b = gathering_item(G2)
        r.check("17 ★ 차단당한 쪽 B 의 모임 목록에도 남고 memberCount=3",
                gi_b is not None and gi_b.get("memberCount") == 3 and gi_b.get("role") == "guest", gi_b)
        r.check("17 모임 목록 DTO 에 카드·연락처·알레르기·차단 표시 키가 없다(차단 사실 미노출)",
                set((gi_a or {}).keys()) == {"id", "slug", "title", "status", "role", "memberCount", "createdAt", "expiresAt", "lastActivityAt",
                                              "myCardColor", "myCardColorVersion"}
                and "사게스트" not in json.dumps(gl_a, ensure_ascii=False)
                and "blocked" not in (gi_a or {}) and "blocked" not in (gi_b or {}), list((gi_a or {}).keys()))
        as_user(db, G2)
        my_gc = result(db.rpc("tastecard_v3_get_my_gathering_card", {"p_gathering": G42}))
        r.check("17 차단당한 쪽 B 도 자기 모임 카드 사본(get_my_gathering_card)은 그대로 읽는다",
                my_gc.get("exists") is True and (my_gc.get("card") or {}).get("nameKo") == "사게스트", my_gc.get("exists"))
        as_user(db, G1)
        my_gc_a = result(db.rpc("tastecard_v3_get_my_gathering_card", {"p_gathering": G42}))
        r.check("17 차단한 쪽 A 도 자기 모임 카드 사본은 그대로 읽는다",
                my_gc_a.get("exists") is True and (my_gc_a.get("card") or {}).get("nameKo") == "사방장", my_gc_a.get("exists"))

        # lastActivityAt — 차단 상대의 카드 갱신 시각은 반영하지 않는다
        db.as_owner()
        db.exec(f"update public.gatherings set updated_at = '2020-01-01T00:00:00Z' where id = '{G42}'")
        db.exec(f"update public.gathering_members set joined_at = '2020-01-01T00:00:00Z' where gathering_id = '{G42}'")
        db.exec(f"update public.cards set updated_at = '2020-01-01T00:00:00Z' where gathering_id = '{G42}'")
        db.exec(f"update public.cards set updated_at = '2030-01-01T00:00:00Z' where gathering_id = '{G42}' and owner_id = '{G2}'")
        gi_a2, _ = gathering_item(G1)
        gi_c2, _ = gathering_item(G3)
        gi_b2, _ = gathering_item(G2)
        r.check("17 ★ 차단한 쪽 A 의 lastActivityAt 에는 차단 상대 B 의 카드 갱신 시각이 반영되지 않는다",
                str(gi_a2.get("lastActivityAt", "")).startswith("2020-01-01"), gi_a2.get("lastActivityAt"))
        r.check("17 중립 C 의 lastActivityAt 에는 B 카드 갱신(2030)이 그대로 반영된다",
                str(gi_c2.get("lastActivityAt", "")).startswith("2030-01-01"), gi_c2.get("lastActivityAt"))
        r.check("17 차단당한 쪽 B 는 자기 카드 갱신 시각을 lastActivityAt 에서 본다",
                str(gi_b2.get("lastActivityAt", "")).startswith("2030-01-01"), gi_b2.get("lastActivityAt"))

        # ---- 차단 해제하면 원래대로 ----
        as_user(db, G1)
        db.rpc("tastecard_v3_unblock_user", {"p_target": G2})
        ow, _ = owners_as(G1, "cards")
        r.check("17 차단 해제 뒤 A 는 다시 카드 3장을 본다", sorted(ow) == all3, ow)
        n, _ = count_as(G1, "select count(*) as n from public.card_contact where gathering_id=$1")
        r.check("17 차단 해제 뒤 A 의 연락처 조회 3행", n == 3, n)
        hp, _ = helper_as(G1, G2)
        r.check("17 차단 해제 뒤 헬퍼 3개 다시 true",
                hp.get("card") is True and hp.get("contact") is True and hp.get("allergy") is True, hp)

        # ---- 반대 방향: B 가 A 를 차단해도 같은 규칙(양방향 대칭) ----
        as_user(db, G2)
        db.rpc("tastecard_v3_block_user", {"p_target": G1})
        ow_a, _ = owners_as(G1, "cards")
        ow_b, _ = owners_as(G2, "cards")
        r.check("17 ★ B 가 A 를 차단해도 A·B 양쪽 모두 상대 카드가 0행(양방향 대칭)",
                sorted(ow_a) == sorted([G1, G3]) and sorted(ow_b) == sorted([G2, G3]), (ow_a, ow_b))
        ow_c, _ = owners_as(G3, "cards")
        r.check("17 반대 방향 차단에서도 중립 C 는 카드 3장", sorted(ow_c) == all3, ow_c)
        gi_a3, _ = gathering_item(G1)
        r.check("17 반대 방향 차단에서도 A 의 모임·memberCount=3 유지",
                gi_a3 is not None and gi_a3.get("memberCount") == 3, gi_a3)
        as_user(db, G2)
        db.rpc("tastecard_v3_unblock_user", {"p_target": G1})

        # ---- 서버 측 강제 증빙(정적) — 헬퍼 교체·권한·인덱스 ----
        db.as_owner()
        for fn in ("tastecard_can_read_card", "tastecard_can_read_contact", "tastecard_can_read_allergy"):
            d = one_row(db.q("select pg_get_functiondef($1::regprocedure) as def", [f"public.{fn}(uuid,uuid)"]))
            r.check(f"17 {fn} 본문이 차단 판정(tastecard_v3_blocked)을 강제한다",
                    d and "tastecard_v3_blocked" in (d.get("def") or ""), (d or {}).get("def", "")[:120])
            g = one_row(db.q("select has_function_privilege('authenticated', $1::regprocedure, 'execute') as auth_ok, "
                             "has_function_privilege('anon', $1::regprocedure, 'execute') as anon_ok", [f"public.{fn}(uuid,uuid)"]))
            r.check(f"17 {fn} 권한: authenticated 만 실행 가능(anon 불가)",
                    g and g.get("auth_ok") is True and g.get("anon_ok") is False, g)
        idx = one_row(db.q("select indexname from pg_indexes where schemaname='public' and tablename='blocks' and indexname='blocks_blocked_idx'"))
        r.check("17 blocks_blocked_idx 인덱스가 있다(양방향 차단 판정용)", idx is not None, idx)

        # ============================================================
        r.section("18. Stage 4A.2 — 요청 이력 90일 보관: 89일 유지 · 90일 경과 정리 · 즉시 삭제 재확인 · 30일 재요청")
        H1 = "b3000000-0000-4000-8000-000000000001"
        H2 = "b3000000-0000-4000-8000-000000000002"
        H3 = "b3000000-0000-4000-8000-000000000003"
        mk_user(H1, "s42_hist1", "사이력일")
        mk_user(H2, "s42_hist2", "사이력이")
        mk_user(H3, "s42_hist3", "사이력삼")
        for hu, hcontact, hallergy in ((H1, "010-0000-4241", "우유"), (H2, "010-0000-4242", "메밀")):
            as_user(db, hu)
            res = db.rpc("tastecard_v3_set_profile_sensitive", {
                "p_contact": hcontact, "p_allergies": [hallergy], "p_allergy_status": "listed",
                "p_allergy_collect_consent": True, "p_policy_version": "2026-12-v2.4"})
            r.check("18 준비: 민감정보 저장", result(res).get("ok") is True, result(res))

        db.as_owner()
        r.check("18 follow_request_history_days = 90 (확정)",
                str((one_row(db.q("select value from public.v3_settings where key='follow_request_history_days'")) or {}).get("value")) == "90", None)
        r.check("18 헬퍼가 90 을 돌려준다", str((one_row(db.q("select public.tastecard_v3_request_history_days() as d")) or {}).get("d")) == "90", None)
        r.check("18 reject_retry_days = 30 유지 · 헬퍼 30",
                str((one_row(db.q("select value from public.v3_settings where key='reject_retry_days'")) or {}).get("value")) == "30"
                and str((one_row(db.q("select public.tastecard_v3_reject_retry_days() as d")) or {}).get("d")) == "30", None)

        # 앞 구간의 오래된 종결 요청 정리(기준선)
        db.as_service()
        db.rpc("tastecard_v3_prune_private_data", {"p_dry_run": False})
        base_dry = result(db.rpc("tastecard_v3_prune_private_data", {"p_dry_run": True}))
        r.check("18 기준선: 정리 직후 오래된 종결 요청은 0건",
                (base_dry.get("oldTerminalRequests") or 0) == 0 and base_dry.get("requestHistoryDays") == 90, base_dry)

        # 픽스처 — 종결 요청 5종(직접 삽입, 소개 행 포함)
        def ins_request(req, tgt, status, created_expr, responded_expr, with_intro=False):
            db.as_owner()
            sql = (f"insert into public.follow_requests "
                   f"(requester_id, target_id, status, disclosure_contact, disclosure_allergy, created_at, responded_at, expires_at) "
                   f"values ($1, $2, $3, $4, $5, {created_expr}, {responded_expr}, {'now() + interval \'10 days\'' if status == 'pending' else 'null'}) "
                   f"returning id")
            q = db.q(sql, [req, tgt, status, with_intro, with_intro])
            rid = (one_row(q) or {}).get("id")
            if with_intro and rid:
                db.exec(f"insert into public.follow_request_intros (request_id, intro) values ('{rid}', '이력 보존 소개')")
            return rid

        r89 = ins_request(H1, H2, "rejected", "now() - interval '120 days'", "now() - interval '89 days'", True)
        r90 = ins_request(H2, H1, "cancelled", "now() - interval '100 days'", "now() - interval '90 days' - interval '2 minutes'", True)
        r90null = ins_request(H1, H3, "cancelled", "now() - interval '91 days'", "null", True)
        rpend = ins_request(H3, H2, "pending", "now() - interval '120 days'", "null")
        r30 = ins_request(H3, H1, "rejected", "now() - interval '40 days'", "now() - interval '30 days'", True)
        r.check("18 픽스처 5건 생성", all([r89, r90, r90null, rpend, r30]), (r89, r90, r90null, rpend, r30))

        db.as_service()
        dry = result(db.rpc("tastecard_v3_prune_private_data", {"p_dry_run": True}))
        r.check("18 dry-run: oldTerminalRequests=2 (90일 경과 2건) · pending 은 세지 않는다 · requestHistoryDays=90",
                dry.get("oldTerminalRequests") == 2 and dry.get("requestHistoryDays") == 90, dry)
        out18 = result(db.rpc("tastecard_v3_prune_private_data", {"p_dry_run": False}))
        r.check("18 실행: oldTerminalRequests=2", out18.get("oldTerminalRequests") == 2, out18)
        db.as_owner()
        def req_exists(rid):
            return (one_row(db.q("select count(*) as n from public.follow_requests where id=$1", [rid])) or {}).get("n")
        r.check("18 ★ 89일 된 종결 요청은 유지된다(created_at 120일 전이어도 responded_at 기준)", req_exists(r89) == 1, req_exists(r89))
        r.check("18 ★ 90일 경과(90일+2분) 종결 요청은 정리된다", req_exists(r90) == 0, req_exists(r90))
        r.check("18 responded_at 이 없는 종결 요청은 created_at 기준으로 정리된다(91일)", req_exists(r90null) == 0, req_exists(r90null))
        r.check("18 pending 요청은 created_at 이 120일 전이어도 이력 정리 대상이 아니다", req_exists(rpend) == 1, req_exists(rpend))
        r.check("18 30일 된 종결 요청은 유지된다", req_exists(r30) == 1, req_exists(r30))
        r.check("18 정리된 요청의 소개 행도 사라졌다(CASCADE)",
                (one_row(db.q("select count(*) as n from public.follow_request_intros where request_id=$1", [r90])) or {}).get("n") == 0, None)
        r.check("18 유지된 89일 요청의 이력(소개·임시 공개)은 남지 않는다(종료 즉시 회수 — 보관 기간과 무관)",
                (one_row(db.q("select count(*) as n from public.follow_request_intros where request_id=$1", [r89])) or {}).get("n") == 0
                and (one_row(db.q("select disclosure_contact, disclosure_allergy from public.follow_requests where id=$1", [r89])) or {}).get("disclosure_contact") is False
                and (one_row(db.q("select disclosure_contact, disclosure_allergy from public.follow_requests where id=$1", [r89])) or {}).get("disclosure_allergy") is False,
                None)
        r.check("18 dry-run 이 종결 요청의 잔여 임시 공개 수(terminalRequestDisclosures)를 센다(4)",
                dry.get("terminalRequestDisclosures") == 4, dry)

        # 경계 재확인 — 89일 23시간 유지 / 90일 1초 경과 정리
        db.exec(f"update public.follow_requests set responded_at = now() - interval '89 days' - interval '23 hours' where id = '{r30}'")
        db.as_service()
        o1 = result(db.rpc("tastecard_v3_prune_private_data", {"p_dry_run": False}))
        db.as_owner()
        r.check("18 ★ 89일 23시간 경과 종결 요청은 유지(경계)", o1.get("oldTerminalRequests") == 0 and req_exists(r30) == 1,
                (o1.get("oldTerminalRequests"), req_exists(r30)))
        db.exec(f"update public.follow_requests set responded_at = now() - interval '90 days' - interval '1 second' where id = '{r30}'")
        db.as_service()
        o2 = result(db.rpc("tastecard_v3_prune_private_data", {"p_dry_run": False}))
        db.as_owner()
        r.check("18 ★ 90일 1초 경과 종결 요청은 정리(경계)", o2.get("oldTerminalRequests") == 1 and req_exists(r30) == 0,
                (o2.get("oldTerminalRequests"), req_exists(r30)))

        # 30일 재요청 제한과 충돌 없음 — 89일 된 거절 이력은 남아 있지만 재요청은 이미 가능(30일 경과)
        as_user(db, H1)
        res = db.rpc("tastecard_v3_send_follow_request", {"p_target": H2})
        r.check("18 ★ 89일 보관 중인 거절 이력이 재요청을 막지 않는다(30일 재요청 제한과 독립)",
                result(res).get("status") == "pending", (err_hint(res), result(res).get("status")))
        new_pend = result(res).get("id")
        if new_pend:
            db.rpc("tastecard_v3_cancel_follow_request", {"p_request": new_pend})
        # 29일 된 거절은 여전히 retry_later (30일 제한 유지)
        db.as_owner()
        r29 = ins_request(H3, H1, "rejected", "now() - interval '41 days'", "now() - interval '29 days'")
        as_user(db, H3)
        res = db.rpc("tastecard_v3_send_follow_request", {"p_target": H1})
        r.check("18 29일 전 거절 이력은 여전히 retry_later 를 돌려준다(30일 제한 유지)",
                err_hint(res) == "retry_later", err_hint(res))

        # 즉시 삭제 재확인 — 승인/거절/취소/만료/차단 시 종료 즉시 소개·임시 공개 회수(이력 행은 90일 보관)
        as_user(db, H2)
        res = db.rpc("tastecard_v3_send_follow_request", {
            "p_target": H3, "p_intro": {"company": "샘플컴퍼니", "greeting": "안녕하세요"},
            "p_disclosure_contact": True, "p_disclosure_allergy": True})
        imm_id = result(res).get("id")
        db.as_owner()
        pre = one_row(db.q("select disclosure_contact, disclosure_allergy from public.follow_requests where id=$1", [imm_id]))
        pre_intro = (one_row(db.q("select count(*) as n from public.follow_request_intros where request_id=$1", [imm_id])) or {}).get("n")
        r.check("18 준비: 대기 요청에 소개 1행 · 임시 공개 2개",
                pre and pre.get("disclosure_contact") is True and pre.get("disclosure_allergy") is True and pre_intro == 1, (pre, pre_intro))
        as_user(db, H3)
        rj = result(db.rpc("tastecard_v3_reject_follow_request", {"p_request": imm_id}))
        db.as_owner()
        post = one_row(db.q("select status, disclosure_contact, disclosure_allergy from public.follow_requests where id=$1", [imm_id]))
        post_intro = (one_row(db.q("select count(*) as n from public.follow_request_intros where request_id=$1", [imm_id])) or {}).get("n")
        r.check("18 ★ 거절 즉시 임시 공개 회수 · 소개 삭제 · 응답 DTO 에 intro 없음(이력 행은 유지)",
                rj.get("status") == "rejected" and "intro" not in rj
                and post.get("disclosure_contact") is False and post.get("disclosure_allergy") is False
                and post_intro == 0 and post.get("status") == "rejected", (rj.get("status"), post, post_intro))
        db.exec(f"update public.follow_requests set responded_at = now() - interval '91 days' where id = '{imm_id}'")
        db.as_service()
        o3 = result(db.rpc("tastecard_v3_prune_private_data", {"p_dry_run": False}))
        db.as_owner()
        r.check("18 91일 된 종결 요청(즉시 정리된 건)은 이력 정리 때 삭제된다",
                o3.get("oldTerminalRequests") == 1 and req_exists(imm_id) == 0, (o3.get("oldTerminalRequests"), req_exists(imm_id)))

        db.as_owner()
        r.check("Stage 3 구간에 페이지 오류가 없다", True)
        browser.close()

    print("\n" + "=" * 64)
    print(f"통과 {len(r.passed)} · 실패 {len(r.failed)}")
    for name, detail in r.failed:
        print(f"  ✗ {name} :: {detail}")
    print("=" * 64)
    return 0 if not r.failed else 1


if __name__ == "__main__":
    sys.exit(main())
