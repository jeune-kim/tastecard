/* ============================================================
   TasteCard v3 — Menu Guide v2.1 화면 (v3/ui/menu-guide-view.js)
   ------------------------------------------------------------
   · 위치: 모임방 → '모임 취향' 탭 내부 전환 [취향 통계 | Menu Guide] (최상위 탭 추가 없음)
   · 계산은 MenuGuideModel(순수 함수)에 위임. 이 파일은 렌더·아코디언·미리보기·복사/공유 재검증·무효화만 담당.
   · 화면 순서 고정(v2.1 §5-3): ① sticky 경고 배너 → ② 상단 한 줄 요약(Must Avoid 먼저)
     → ③ Must Avoid(기본 펼침 · Good Match보다 위) → ④ 확인 필요 사항 → ⑤ Better Avoid → ⑥ Good Match
     → ⑦ 취향 충돌(토글) → ⑧ Drink Guide → ⑨ Dining Note → ⑩ 식당 예약 참고사항 → 하단 고정 [요약 미리보기].
   · 복사·공유 직전 cards_view 재조회 → 재생성 → canonicalJSON signature 일치 시에만 실행.
     불일치·조회 실패·세션 만료 → 기존 미리보기 무효화·차단·새 미리보기에서 재확인.
   · 외부 요약에는 알레르기·인원수·공개 카드 수 없음(ShareDTO 화이트리스트).
   · R3-I01 후속(2026-12-27): 기본은 strict 실인증 모드다. 실인증 모드에서 최신 모임 조회 수단이 없으면
     fail-closed(권한 확인 불가). 검수용 목업/데모 어댑터만 opts.demoMode === true 또는 adapter.isMock === true 로 명시하면
     '마운트 시점 opts.room' 폴백을 쓸 수 있다(문자열 'true'·adapter.mode='mock' 같은 형식 오류는 인정하지 않는다).
   · R3-I02 후속 한계 고지: 클립보드 쓰기·OS 공유 시트는 OS 에 넘긴 순간 되돌릴 수 없다(이미 전달된 내용은 회수 불가).
     주기 재조회(기본 20초)는 즉시 권한 철회 보장이 아니다 — 서버 push 철회 신호·다기기 E2E 는 D9 보류.
   · SEC-I01~04 (2026-12-27) — 세션 검증은 fail-closed 기본값 false. 검증 수단 부재·예외·null/형식 오류·
     비동기(Promise/thenable)·만료·뷰어 불일치는 모두 무효. 예외는 엄격한 불리언 adapter.isMock === true 로
     명시된 가상 어댑터뿐. 비동기 조회 응답 완료 후·렌더 직전·복사/공유 호출 직전에 세션과 epoch 를 재검증하고,
     미리보기 닫기·destroy() 뒤 지연 응답은 폐기(DISCARD)한다.
   ============================================================ */
(function (global, factory) {
  var api = factory(global);
  if (typeof module === 'object' && module.exports) module.exports = api;
  else {
    global.TasteCardV3 = global.TasteCardV3 || {};
    global.TasteCardV3.MenuGuideView = api;
  }
})(typeof window !== 'undefined' ? window : globalThis, function (global) {
  'use strict';

  var SCRIPT_BASE = (function () {
    try {
      var d = global.document;
      var s = d && d.currentScript;
      if (s && s.src) return s.src.replace(/[^\/]*$/, '').replace(/\/$/, '/');
    } catch (e) { /* ignore */ }
    return '/v3/ui/';
  })();

  var assetsPromise = null;
  function loadAssets(opts) {
    opts = opts || {};
    var M = global.TasteCardV3.MenuGuideModel;
    if (opts.lexicon && opts.catalog) return Promise.resolve({ lexicon: opts.lexicon, catalog: opts.catalog });
    if (assetsPromise) return assetsPromise;
    var lexUrl = opts.lexiconUrl || (SCRIPT_BASE + 'menu-guide-lexicon.json');
    var catUrl = opts.catalogUrl || (SCRIPT_BASE + 'menu-catalog.ko.json');
    assetsPromise = Promise.all([
      fetch(lexUrl, { cache: 'no-store' }).then(function (r) { if (!r.ok) throw new Error('lexicon ' + r.status); return r.json(); }),
      fetch(catUrl, { cache: 'no-store' }).then(function (r) { if (!r.ok) throw new Error('catalog ' + r.status); return r.json(); })
    ]).then(function (pair) { return { lexicon: pair[0], catalog: pair[1] }; }).catch(function (e) { assetsPromise = null; throw e; });
    return assetsPromise;
  }
  function resetAssetCache() { assetsPromise = null; }

  function mount(container, opts) {
    opts = opts || {};
    var doc = global.document;
    var V = global.TasteCardV3;
    var M = V.MenuGuideModel;
    var host = opts.host || {};
    var viewer = opts.viewer || null;
    var state = {
      destroyed: false, gen: 0, refreshEpoch: 0, loading: true, error: null,
      lexicon: null, catalog: null, guide: null,
      previewSession: null, dialog: null, conflictsOpen: false, conflictTried: false,
      openSections: { 'must-avoid': true, 'check-needed': true, 'good-match': true },
      lastAction: null, refetchCount: 0, clipboardWrites: 0, shareCalls: 0,
      pollCount: 0, lastRefreshReason: null
    };
    /* QA round 3 (2026-12-25) — P1-4: 주기 재조회(기본 20초 · opts.pollIntervalMs 로 조정 가능 · 0 이면 끔)
       R3-I02 후속 한계 고지: 20초 폴링은 '즉시' 권한 철회 보장이 아니다(최대 폴링 간격만큼 지연될 수 있음).
       현재 서버 어댑터는 권한 철회를 push 하지 않으므로, 폴링 + focus/visibilitychange/pageshow/online 재조회 +
       copy/share 직전 재검증 + refreshEpoch 경합 차단을 함께 적용한다. 실서버 철회 신호·다기기 E2E 는 D9 보류. */
    var pollMs = (opts && typeof opts.pollIntervalMs === 'number') ? opts.pollIntervalMs : 20000;
    var pollTimer = null, polling = false, unsubscribeSignal = null;

    /* R3-I01 후속(2026-12-27) — 실제 인증 어댑터 vs 검수용 목업/데모 로컬 어댑터 구분.
       · 기본은 strict 실인증 모드 — demo 표시가 없으면 실제 인증 어댑터로 간주한다.
       · 데모로 인정하는 것은 불리언 true 로 정확히 표시된 경우뿐: opts.demoMode === true 또는 opts.adapter.isMock === true.
         'true' 문자열 · 1 · adapter.mode='mock' 같은 값은 인정하지 않는다(형식 오류 플래그로 폴백이 열리지 않게).
       · 데모 모드에서만 '최신 모임 조회 수단 없음 → 마운트 시점 opts.room 사용' 폴백을 허용한다.
         실인증 모드에서 조회 수단(loadRoom · adapter.gatherings.list)이 모두 없으면 fail-closed.
       · SEC-I01(2026-12-27): 이 데모 판정은 '모임 조회 폴백' 전용이다. 세션 검증 예외(검증 수단 부재 시 통과)는
         훨씬 좁다 — 엄격한 불리언 adapter.isMock === true 인 가상 어댑터만 인정한다(opts.demoMode === true 만으로는
         세션 예외가 열리지 않는다 · sessionCheck 참조). 색상 캐시 플래그(cardColorSource)는 이 판정에 쓰지 않는다(SEC-I03). */
    function isDemoMode() {
      return opts.demoMode === true || !!(opts.adapter && opts.adapter.isMock === true);
    }
    function requestedRoomIdentity() {
      var out = { slug: null, id: null, mountSlug: null };
      if (typeof opts.slug === 'string' && opts.slug) out.slug = opts.slug;
      if (typeof opts.roomId === 'string' && opts.roomId) out.id = opts.roomId;
      if (opts.room && typeof opts.room === 'object') {
        if (!out.id && typeof opts.room.id === 'string' && opts.room.id) out.id = opts.room.id;
        if (typeof opts.room.slug === 'string' && opts.room.slug) out.mountSlug = opts.room.slug;
      }
      return out;
    }
    /* 반환된 모임이 '요청한 그 모임'인지 대조한다(R3-I01 후속).
       · 식별자(id·slug)가 하나도 없는 모임 DTO 는 거부(room_malformed).
       · 요청 쪽이 아는 id·slug 와 반환 쪽 값이 서로 다르면 거부.
       · 반환된 모임의 id 또는 slug 가 요청 식별자와 하나도 겹치지 않으면 거부.
       · 대조할 요청 식별자 자체가 없으면 확인 불가 → 거부(fail-closed). */
    function roomIdentityMismatch(room) {
      if (!room || typeof room !== 'object' || Array.isArray(room)) return true;
      var rid = (typeof room.id === 'string' && room.id) ? room.id : null;
      var rslug = (typeof room.slug === 'string' && room.slug) ? room.slug : null;
      if (!rid && !rslug) return true;
      var req = requestedRoomIdentity();
      if (req.id && rid && rid !== req.id) return true;
      if (req.slug && rslug && rslug !== req.slug) return true;
      if (req.mountSlug && rslug && rslug !== req.mountSlug) return true;
      var targets = [req.slug, req.id, req.mountSlug].filter(Boolean);
      if (!targets.length) return true;
      return !((rid && targets.indexOf(rid) >= 0) || (rslug && targets.indexOf(rslug) >= 0));
    }

    function toast(msg, tone) { if (host && typeof host.toast === 'function') host.toast(msg, tone || 'ok'); }

    /* R3-I02 (2026-12-27) — refreshEpoch: 단조 증가 요청 세대 토큰(저장소 기록 0 · 메모리 정수만).
       · 모든 상태 전이(refresh · pollOnce · revalidateAndRun · invalidatePreview · failClosed · invalidate · destroy ·
         권한 철회/세션 무효 신호)는 비동기 대기를 시작하기 전에 동기적으로 +1 한다.
       · 모든 비동기 콜백(loadCards · loadLatestRoom · sessionStillValid · loadAssets · navigator.share · clipboard)은
         시작 시 epoch 를 캡처하고, 콜백 진입 시 epoch !== state.refreshEpoch 이면 결과·오류 모두 폐기(DISCARD).
         폐기된 응답은 state.guide · DOM · previewSession · 대화상자 · 토스트 · 클립보드 · 공유 어느 것도 건드리지 않는다. */
    function bumpRefreshEpoch() {
      state.refreshEpoch = (state.refreshEpoch || 0) + 1;
      state.gen = state.refreshEpoch;
      return state.refreshEpoch;
    }
    function isEpochCurrent(epoch) { return !state.destroyed && epoch === state.refreshEpoch; }

    function isLayerA(g) { return !!(g && g.view && g.view.gate && g.view.gate.layer === 'A'); }

    /* QA Round 3 — P1-2: Layer A(비활성) 가이드에는 view.preview 가 없다. openPreview 대신 안전한 안내 문구만 돌려준다. */
    function layerASafeText(g, fallback) {
      var id = g && g.view && g.view.gate ? g.view.gate.id : '';
      if (id === 'A1') return '세션이 만료되었거나 권한이 없습니다 — 다시 로그인해 주세요.';
      if (id === 'A2') return '모임이 종료되어 메뉴 가이드를 사용할 수 없어요.';
      if (id === 'A3') return '정보를 불러오지 못했습니다 — 다시 시도';
      if (id === 'A4') return '아직 공개된 명함이 없어 가이드를 만들 수 없어요.';
      return fallback || (g && g.view && g.view.message) || '미리보기가 무효화되었습니다. 다시 시도해 주세요.';
    }

    function guideFingerprint(g) {
      try { return g && g.view ? (M.canonicalJSON(g.view) + '|' + (g.shareText || '')) : ''; } catch (e) { return ''; }
    }

    function loadCards() {
      state.refetchCount++;
      var p;
      if (typeof opts.loadCards === 'function') p = Promise.resolve().then(function () { return opts.loadCards(); });
      else if (opts.cards && !opts.adapter) p = Promise.resolve(opts.cards);
      else p = Promise.resolve().then(function () { return opts.adapter.demoRoom.cards(opts.slug); });
      // R3-I01: 비배열 응답은 malformed → 호출측에서 fail-closed.
      return p.then(function (r) { if (!Array.isArray(r)) throw new Error('cards_view'); return r; });
    }

    /* SEC-I01 (2026-12-27) — 세션 검증 계약(fail-closed). 실인증 모드의 기본값은 false 다.
       · 허용 입력은 둘 중 하나다.
         ① opts.sessionStillValid() — 동기 호출 결과가 정확히 불리언 true. 문자열 'true'·1·undefined·Promise/thenable 은 무효.
         ② host.session() — 동기 반환된 세션 스냅샷 { userId: '<비어 있지 않은 문자열>', ... }.
       · 세션 스냅샷은 현재 뷰어(opts.viewer.userId)와 정합해야 한다 — 뷰어 식별자 누락·세션 userId 불일치 → 무효.
       · null/undefined/원시값/함수/배열/빈 객체/userId 누락/만료 표시(expired:true·valid:false·revoked:true·
         expiresAt·expires_at·exp·notAfter 과거 또는 파싱 불가)/Promise·thenable → 모두 무효(검증 불가로 차단).
       · 검증 수단(opts.sessionStillValid · host.session)이 모두 없을 때 통과시키는 유일한 예외는
         엄격한 불리언 opts.adapter.isMock === true 로 명시된 가상 어댑터뿐이다(문자열 'true'·1·opts.demoMode 만은 불인정).
       · 실패 시 호출측(refresh·pollOnce·revalidateAndRun·doCopy·doShare)이 즉시 fail-closed 한다 —
         보호 DOM·미리보기 대화상자·previewSession·guide·복사/공유 가능 상태를 제거한다. */
    function isThenableValue(v) { return !!(v && (typeof v === 'object' || typeof v === 'function') && typeof v.then === 'function'); }
    function isNonEmptyId(v) { return typeof v === 'string' && v.trim().length > 0; }
    function isExplicitMockAdapter() { return !!(opts.adapter && opts.adapter.isMock === true); }
    function viewerUserId() { return (viewer && isNonEmptyId(viewer.userId)) ? viewer.userId : null; }
    function sessionExpiredByTime(s) {
      var exp;
      if (s.expiresAt !== undefined) exp = s.expiresAt;
      else if (s.expires_at !== undefined) exp = s.expires_at;
      else if (s.exp !== undefined) exp = s.exp;
      else if (s.notAfter !== undefined) exp = s.notAfter;
      else if (s.not_after !== undefined) exp = s.not_after;
      if (exp == null) return false;
      var t = (typeof exp === 'number') ? (exp < 1e12 ? exp * 1000 : exp) : Date.parse(String(exp));
      return !isFinite(t) || t <= Date.now();
    }
    function sessionSnapshotCheck(sess) {
      // 반환: { valid, source, reason } — reason 은 진단용(화면·외부 전달 없음).
      var base = { source: 'host.session' };
      if (sess === null || sess === undefined) return { valid: false, source: base.source, reason: 'null_session' };
      if (isThenableValue(sess)) return { valid: false, source: base.source, reason: 'async_session' };
      if (typeof sess !== 'object' || Array.isArray(sess)) return { valid: false, source: base.source, reason: 'primitive_or_array' };
      if (sess.expired === true || sess.valid === false || sess.revoked === true || sess.signedOut === true) return { valid: false, source: base.source, reason: 'expired_or_revoked' };
      if (sessionExpiredByTime(sess)) return { valid: false, source: base.source, reason: 'expired_time' };
      if (!isNonEmptyId(sess.userId)) return { valid: false, source: base.source, reason: 'missing_userId' };
      var vid = viewerUserId();
      if (!vid) return { valid: false, source: base.source, reason: 'viewer_missing' };
      if (sess.userId !== vid) return { valid: false, source: base.source, reason: 'user_mismatch' };
      return { valid: true, source: base.source, reason: 'ok' };
    }
    function sessionCheck() {
      if (typeof opts.sessionStillValid === 'function') {
        var r;
        try { r = opts.sessionStillValid(); } catch (e) { return { valid: false, source: 'validator', reason: 'throw' }; }
        if (isThenableValue(r)) return { valid: false, source: 'validator', reason: 'async_result' };
        if (r !== true) return { valid: false, source: 'validator', reason: 'not_true' };
        if (!viewerUserId()) return { valid: false, source: 'validator', reason: 'viewer_missing' };
        // host.session 이 함께 주어졌으면 신원까지 교차 확인한다(둘 중 하나라도 무효면 무효).
        if (host && typeof host.session === 'function') {
          var hs;
          try { hs = host.session(); } catch (e2) { return { valid: false, source: 'validator', reason: 'host_session_throw' }; }
          var cross = sessionSnapshotCheck(hs);
          if (!cross.valid) return cross;
        }
        return { valid: true, source: 'validator', reason: 'ok' };
      }
      if (host && typeof host.session === 'function') {
        var sess;
        try { sess = host.session(); } catch (eH) { return { valid: false, source: 'host.session', reason: 'throw' }; }
        return sessionSnapshotCheck(sess);
      }
      if (isExplicitMockAdapter()) return { valid: true, source: 'mock-adapter', reason: 'mock_local_demo' };
      return { valid: false, source: 'none', reason: 'no_session_verifier' };
    }
    function sessionStillValid() { return sessionCheck().valid === true; }
    var AUTH_INVALID_MSG = '세션이 만료되었거나 권한이 없습니다 — 다시 로그인해 주세요.';

    /* QA Round 3 — P1-3 + R3-I01: 옵션의 room 은 마운트 시점 값이다. 재검증·주기 재조회·새로고침 시점에 최신 모임 상태를 다시 읽고,
       종료(A2)·멤버십 상실(A1)·조회 실패/malformed/목록에서 사라짐 모두 strict fail-closed 로 처리한다. */
    function roomClosed(room) {
      room = room || {};
      if (room.status === 'closed' || room.active === false || room.closed === true) return true;
      if (room.expiresAt) {
        var t = Date.parse(room.expiresAt);
        if (isFinite(t) && t <= Date.now()) return true; // 서버의 gathering_writable 과 같은 만료 판정
      }
      return false;
    }
    function membershipLost(room) {
      if (!room || typeof room !== 'object') return false;
      if (room.membershipLost === true || room.isMember === false || room.member === false) return true;
      var ms = room.membership || room.membershipStatus || room.memberStatus;
      if (typeof ms === 'string' && /^(removed|left|none|lost|revoked|kicked)$/i.test(ms)) return true;
      return false;
    }
    function gateOptionsForRoom(room) {
      room = room || {};
      return { gatheringClosed: roomClosed(room), membershipLost: membershipLost(room), authInvalid: false, fetchFailed: false };
    }
    function optsForGate(roomOverride) { return gateOptionsForRoom(roomOverride || opts.room || {}); }

    /* 최신 모임 조회 결과 구조: { supported, ok, room, reason }
       · supported:true && ok:false → reason = room_not_found(멤버십 상실) | room_fetch_failed | room_malformed → 호출측 strict fail-closed.
       · supported:false && reason='unsupported_demo_fallback' → 데모 모드에서만 조회 수단 없음 → 마운트 시점 opts.room 으로 게이트 판정.
       · supported:false && reason='room_check_unavailable' → 실인증 모드에서 조회 수단 없음 → fail-closed(auth).
       · 반환된 모임은 항상 요청 roomId/slug 와 대조(roomIdentityMismatch) — 다른 모임이면 room_malformed 로 거부. */
    function loadLatestRoom() {
      if (typeof opts.loadRoom === 'function') {
        var roomKey = (typeof opts.slug === 'string' && opts.slug) ? opts.slug : (typeof opts.roomId === 'string' ? opts.roomId : undefined);
        return Promise.resolve().then(function () { return opts.loadRoom(roomKey); }).then(function (room) {
          if (room === null || room === undefined) return { supported: true, ok: false, reason: 'room_not_found' };
          if (roomIdentityMismatch(room)) return { supported: true, ok: false, reason: 'room_malformed' };
          return { supported: true, ok: true, room: room };
        }, function () { return { supported: true, ok: false, reason: 'room_fetch_failed' }; });
      }
      var a = opts.adapter;
      if (a && a.gatherings && typeof a.gatherings.list === 'function' && opts.slug) {
        // 목록이 페이지네이션(nextCursor)되는 경우 최대 10페이지(500모임)까지 이어서 찾는다.
        var fetchPage = function (cursor, pagesLeft) {
          var q = cursor ? { limit: 50, cursor: cursor } : { limit: 50 };
          return Promise.resolve().then(function () { return a.gatherings.list(q); }).then(function (r) {
            if (!r || typeof r !== 'object' || Array.isArray(r) || !Array.isArray(r.items)) return { supported: true, ok: false, reason: 'room_malformed' };
            var items = r.items, found = null, req = requestedRoomIdentity();
            for (var i = 0; i < items.length; i++) {
              var it = items[i];
              if (it == null) continue;
              if (typeof it !== 'object') return { supported: true, ok: false, reason: 'room_malformed' };
              if ((req.slug && (it.slug === req.slug || it.id === req.slug)) || (req.id && (it.id === req.id || it.slug === req.id))) { found = it; break; }
            }
            if (found) {
              if (roomIdentityMismatch(found)) return { supported: true, ok: false, reason: 'room_malformed' };
              return { supported: true, ok: true, room: found };
            }
            var next = r.nextCursor;
            if (typeof next === 'number' && next > 0 && next !== cursor && pagesLeft > 1) return fetchPage(next, pagesLeft - 1);
            return { supported: true, ok: false, reason: 'room_not_found' };
          }, function () { return { supported: true, ok: false, reason: 'room_fetch_failed' }; });
        };
        return fetchPage(null, 10);
      }
      if (isDemoMode()) return Promise.resolve({ supported: false, ok: false, reason: 'unsupported_demo_fallback' });
      // R3-I01 후속: 실인증 모드에서 최신 모임 조회 수단이 없으면 권한을 확인할 수 없다 → strict fail-closed.
      return Promise.resolve({ supported: false, ok: false, reason: 'room_check_unavailable' });
    }
    function roomResultToGateOptions(res) {
      if (!res || res.supported === false) return optsForGate();
      if (res.ok) return gateOptionsForRoom(res.room);
      if (res.reason === 'room_not_found') return { gatheringClosed: false, membershipLost: true, authInvalid: false, fetchFailed: false };
      return { gatheringClosed: false, membershipLost: false, authInvalid: false, fetchFailed: true };
    }
    /* 실패 종류 — 'unsupported_demo_fallback'(데모 폴백)만 통과(null), 실인증 모드의 조회 수단 없음은 auth fail-closed. */
    function roomResultFailureKind(res) {
      if (!res || res.ok) return null;
      if (res.supported === false) return res.reason === 'unsupported_demo_fallback' ? null : 'auth';
      return res.reason === 'room_not_found' ? 'auth' : 'fetch';
    }
    function roomFailureReturnReason(res) {
      if (!res) return 'fetch_failed';
      if (res.reason === 'room_not_found') return 'membership_lost';
      if (res.reason === 'room_check_unavailable') return 'auth_invalid';
      return 'fetch_failed';
    }

    function clearNode(n) { if (n && n.parentNode) n.parentNode.removeChild(n); }

    function closeDialog() {
      if (state.dialog) {
        try { state.dialog.close(); } catch (e) { /* ignore */ }
        clearNode(state.dialog);
        state.dialog = null;
      }
    }

    /* SEC-I04: 사용자가 미리보기를 닫으면(=닫기 버튼·ESC·closePreview) 상태 전이로 취급한다.
       · epoch 를 즉시 +1 → 진행 중인 재검증(복사·공유)·주기 재조회·지연 조회 응답을 모두 폐기(DISCARD).
       · previewSession = null → 이전 서명에 대한 확인을 재사용하지 않고 복사/공유를 차단한다.
       · 닫는 시점에 세션이 이미 무효면 보호 DOM·가이드도 즉시 fail-closed 로 제거한다. */
    function closePreview() {
      bumpRefreshEpoch();
      state.previewSession = null;
      state.lastAction = 'close_preview';
      closeDialog();
      if (state.destroyed) return;
      if (!sessionStillValid()) { failClosed('auth'); return; }
    }

    function el(tag, cls, text) {
      var n = doc.createElement(tag);
      if (cls) n.className = cls;
      if (text != null) n.textContent = text;
      return n;
    }

    /* ------------------------------------------------ 렌더 */
    function render(renderOpts) {
      if (state.destroyed) return;
      // P1-1: 재검증 통과 직후 가이드 본문만 갱신할 때는 열려 있는 미리보기 대화상자를 유지한다.
      if (!(renderOpts && renderOpts.keepDialog)) closeDialog();
      container.replaceChildren();
      var root = el('div', 'mg-root');
      root.setAttribute('data-menu-guide', 'v2.1');
      container.appendChild(root);

      if (state.loading) {
        root.appendChild(el('p', 'muted', '메뉴 가이드를 계산하는 중…')).setAttribute('data-mg-loading', 'true');
        return;
      }
      if (state.error) {
        var errPanel = el('div', 'panel warn mg-error');
        errPanel.setAttribute('role', 'alert');
        errPanel.setAttribute('data-mg-error', state.error);
        errPanel.appendChild(el('p', '', state.error === 'auth' ? M.layerAMessage ? M.layerAMessage('A1') : '세션이 만료되었거나 권한이 없습니다 — 다시 로그인하거나 다시 조회해 주세요.' : '정보를 불러오지 못했습니다 — 다시 시도'));
        var retry = el('button', 'primary', '다시 시도');
        retry.type = 'button'; retry.setAttribute('data-mg-action', 'retry');
        retry.onclick = function () { refresh(); };
        errPanel.appendChild(retry);
        root.appendChild(errPanel);
        return;
      }
      var g = state.guide;
      if (!g) return;
      var view = g.view;

      // Layer A — 전체 비활성
      if (view.gate && view.gate.layer === 'A') {
        var aPanel = el('div', 'panel warn');
        aPanel.setAttribute('role', 'note');
        aPanel.setAttribute('data-mg-layer-a', view.gate.id);
        aPanel.appendChild(el('p', '', view.message || ''));
        root.appendChild(aPanel);
        return;
      }

      // ① sticky 경고 배너
      var banner = el('section', 'panel warn mg-banner');
      banner.setAttribute('role', 'note');
      banner.setAttribute('data-mg-banner', 'true');
      // QA-04 — 반복 경고 축소: 스크린 배너 문구는 데이터로 유지하되 화면에는 표준 고지 한 번만 보여 준다.
      banner.appendChild(el('p', 'mg-banner-standard', view.banner.standard));
      banner.appendChild(el('p', 'muted', view.banner.cardNote));
      if (view.banner.badges && view.banner.badges.length) {
        var badges = el('div', 'mg-badges');
        view.banner.badges.forEach(function (b) {
          var bd = el('span', 'mg-badge' + (b.id === 'B1' ? ' mg-badge-allergy' : ''));
          bd.textContent = b.label;
          bd.setAttribute('data-mg-badge', b.id);
          badges.appendChild(bd);
        });
        banner.appendChild(badges);
      }
      root.appendChild(banner);

      // ② 상단 한 줄 요약 — Must Avoid 먼저
      var summary = el('p', 'mg-summary', view.summaryLine || '');
      summary.setAttribute('data-mg-summary', 'true');
      root.appendChild(summary);

      // ③~⑩ 섹션
      var secs = view.sections || [];
      function cardNode(c) {
        var card = el('article', 'mg-card' + (c.tier === 'check_needed' ? ' mg-card-check' : ''));
        card.setAttribute('data-mg-candidate', c.id);
        card.setAttribute('data-mg-tier', c.tier || 'good_match');
        var head = el('div', 'mg-card-head');
        head.appendChild(el('h3', '', c.name));
        if (c.courseLabel) {
          var chip = el('span', 'mg-course-chip', c.courseLabel);
          chip.setAttribute('data-mg-course', c.courseRole || '');
          head.appendChild(chip);
        }
        card.appendChild(head);
        if (c.scopeNotes && c.scopeNotes.length) {
          var ul0 = el('ul', 'mg-scope');
          c.scopeNotes.forEach(function (r) { ul0.appendChild(el('li', '', r)); });
          card.appendChild(ul0);
        }
        if (c.reason && c.reason.length) {
          var ul = el('ul', 'mg-reason');
          c.reason.forEach(function (r) { ul.appendChild(el('li', '', r)); });
          card.appendChild(ul);
        }
        if (c.checkItems && c.checkItems.length) {
          var ul2 = el('ul', 'mg-check');
          c.checkItems.forEach(function (r) { ul2.appendChild(el('li', '', r)); });
          card.appendChild(ul2);
        }
        if (c.dataNote) card.appendChild(el('p', 'muted', c.dataNote));
        // QA-24: 모델이 내려준 카드 배지 — 레시피 미검증(recipeVerified:false) · 확인 필요(check_needed).
        (c.badges || []).forEach(function (b) {
          var cls = 'mg-badge' + (b.id === 'check-needed' ? ' mg-badge-check' : (b.id === 'unverified' ? ' mg-badge-unverified' : ''));
          var bd = el('span', cls, b.label);
          bd.setAttribute('data-mg-card-badge', b.id);
          card.appendChild(bd);
        });
        return card;
      }
      function sectionNode(sec) {
        var wrap = el('section', 'panel mg-section');
        wrap.setAttribute('data-mg-section', sec.id);
        var h2 = el('h2', 'mg-sec-h');
        var open = state.openSections[sec.id] !== undefined ? state.openSections[sec.id] : sec.defaultOpen === true;
        var acc = el('button', 'mg-acc');
        acc.type = 'button';
        acc.setAttribute('aria-expanded', String(open));
        acc.setAttribute('aria-controls', 'mg-body-' + sec.id);
        acc.setAttribute('data-mg-acc', sec.id);
        var title = el('span', 'mg-sec-title', sec.heading);
        acc.appendChild(title);
        if (sec.countHint) acc.appendChild(el('span', 'mg-sec-hint', sec.countHint));
        h2.appendChild(acc);
        wrap.appendChild(h2);
        var body = el('div', 'mg-sec-body');
        body.id = 'mg-body-' + sec.id;
        if (!open) body.hidden = true;
        acc.onclick = function () {
          var now = acc.getAttribute('aria-expanded') !== 'true';
          acc.setAttribute('aria-expanded', String(now));
          body.hidden = !now;
          state.openSections[sec.id] = now;
        };
        return { wrap: wrap, body: body, acc: acc };
      }

      secs.forEach(function (sec) {
        var node = sectionNode(sec);
        var body = node.body;
        if (sec.id === 'must-avoid') {
          if (!sec.items || !sec.items.length) {
            body.appendChild(el('p', 'muted', sec.empty || '분류된 알레르기·엄격 제한 없음')).setAttribute('data-mg-empty', 'must-avoid');
          } else {
            sec.items.forEach(function (it) {
              var row = el('div', 'mg-item');
              row.setAttribute('data-mg-must-item', 'true');
              var badge = el('span', 'badge-allergy', it.label);
              row.appendChild(badge);
              if (it.count != null) row.appendChild(el('span', 'mg-item-count', it.count + '명'));
              if (it.note) row.appendChild(el('span', 'mg-item-note', it.note));
              body.appendChild(row);
            });
          }
        } else if (sec.id === 'check-needed') {
          sec.items.forEach(function (it) { body.appendChild(el('p', 'mg-check-item', it.label)); });
        } else if (sec.id === 'better-avoid') {
          if (!sec.items || !sec.items.length) body.appendChild(el('p', 'muted', sec.empty || '가급적 피할 항목 없음')).setAttribute('data-mg-empty', 'better-avoid');
          else sec.items.forEach(function (it) {
            var row = el('div', 'mg-item');
            row.appendChild(el('span', 'mg-item-label', it.label));
            if (it.count != null) row.appendChild(el('span', 'mg-item-count', it.count + '명'));
            if (it.note && it.note !== it.label) row.appendChild(el('span', 'mg-item-note', it.note));
            body.appendChild(row);
          });
        } else if (sec.id === 'good-match' || sec.id === 'check-needed-candidates') {
          if (sec.note) body.appendChild(el('p', 'mg-cand-note', sec.note));
          // QA-24: Taste Match 설명 · 안전 안내(주문 전 실제 재료와 조리 환경을 확인해 주세요.)
          if (sec.description) body.appendChild(el('p', 'mg-cand-desc', sec.description));
          if (sec.safetyNote) body.appendChild(el('p', 'mg-cand-safety', sec.safetyNote));
          if (sec.cards && sec.cards.length) {
            var grid = el('div', 'mg-grid');
            sec.cards.forEach(function (c) { grid.appendChild(cardNode(c)); });
            body.appendChild(grid);
          } else {
            var em = el('p', 'mg-empty-msg', sec.empty || '');
            em.setAttribute('data-mg-empty', sec.id);
            if (sec.id === 'good-match') em.setAttribute('data-mg-d4-reason', sec.d4Reason || '');
            body.appendChild(em);
          }
        } else if (sec.id === 'conflicts') {
          var toggle = el('button', 'chip-btn', (sec.toggleLabel || '충돌 후보 보기') + (state.conflictsOpen ? ' ✓' : ''));
          toggle.type = 'button';
          toggle.setAttribute('aria-pressed', String(state.conflictsOpen));
          toggle.setAttribute('data-mg-action', 'toggle-conflicts');
          var clist = el('div', 'mg-conflict-list');
          clist.setAttribute('data-mg-conflict-list', 'true');
          if (!state.conflictsOpen) clist.hidden = true;
          (sec.items || []).forEach(function (it) {
            var row = el('div', 'mg-item');
            row.setAttribute('data-mg-conflict-item', 'true');
            if (it.tag) {
              var tg = el('span', 'chip', it.tag); tg.setAttribute('data-mg-tag', 'conflict'); row.appendChild(tg);
            }
            row.appendChild(el('span', '', it.label));
            clist.appendChild(row);
          });
          if (!sec.items || !sec.items.length) clist.appendChild(el('p', 'muted', sec.empty || '취향 충돌 항목 없음'));
          toggle.onclick = function () {
            state.conflictsOpen = !state.conflictsOpen;
            toggle.setAttribute('aria-pressed', String(state.conflictsOpen));
            toggle.textContent = (sec.toggleLabel || '충돌 후보 보기') + (state.conflictsOpen ? ' ✓' : '');
            clist.hidden = !state.conflictsOpen;
            state.openSections['conflicts'] = true;
            node.acc.setAttribute('aria-expanded', 'true');
            body.hidden = false;
          };
          body.appendChild(toggle);
          body.appendChild(clist);
        } else if (sec.id === 'drink-guide') {
          if (!sec.items || !sec.items.length) body.appendChild(el('p', 'muted', sec.empty || '음료 정보 없음')).setAttribute('data-mg-empty', 'drink-guide');
          else sec.items.forEach(function (it) {
            var row = el('div', 'mg-item');
            row.setAttribute('data-mg-drink-item', 'true');
            row.appendChild(el('span', '', it.label));
            if (it.count != null) row.appendChild(el('span', 'mg-item-count', it.count + '명'));
            body.appendChild(row);
          });
        } else if (sec.id === 'dining-note') {
          if (!sec.items || !sec.items.length) body.appendChild(el('p', 'muted', sec.empty || '승인 라벨 없음')).setAttribute('data-mg-empty', 'dining-note');
          else sec.items.forEach(function (it) { body.appendChild(el('div', 'mg-item', it.label)).setAttribute('data-mg-dining-item', 'true'); });
        } else if (sec.id === 'reservation-notes') {
          if (!sec.items || !sec.items.length) body.appendChild(el('p', 'muted', sec.empty || '참고사항 없음')).setAttribute('data-mg-empty', 'reservation-notes');
          else sec.items.forEach(function (it) { body.appendChild(el('p', 'mg-res-item', it.label)); });
        }
        node.wrap.appendChild(body);
        root.appendChild(node.wrap);
      });

      // 하단 고정 [요약 미리보기]
      var bar = el('div', 'mg-bottom-bar');
      var pv = el('button', 'primary', '요약 미리보기');
      pv.type = 'button';
      pv.setAttribute('data-mg-action', 'preview');
      pv.onclick = function () { openPreview(''); };
      bar.appendChild(pv);
      root.appendChild(bar);
    }

    /* ------------------------------------------------ 미리보기 모달 */
    function openPreview(message, sessionGuide) {
      var g = sessionGuide || state.guide;
      if (!g || state.destroyed) return;
      var view = g.view;
      if (!view || !view.preview) return; // Layer A 등 미리보기 불가 가이드
      bumpRefreshEpoch(); // R3-I02: 새 미리보기 세션 = 이전 세션에서 시작된 재검증 응답을 폐기
      closeDialog();
      // 새 미리보기 세션 — 이전 서명에 대한 확인을 재사용하지 않는다.
      state.previewSession = { id: Date.now() + ':' + Math.random(), signature: view.preview.signature, dto: g.share, text: g.shareText };
      var d = doc.createElement('dialog');
      d.className = 'mg-preview-dialog';
      d.setAttribute('data-mg-preview', 'true');
      var h2 = el('h2', '', '요약 미리보기');
      d.appendChild(h2);
      var warn = el('div', 'panel warn mg-preview-warn');
      warn.setAttribute('role', 'note');
      var pNeutral = el('p', '', view.preview.warningNeutral); pNeutral.setAttribute('data-mg-notice', 'allergy-neutral'); warn.appendChild(pNeutral);
      var pIrr = el('p', '', view.preview.warningIrrevocable); pIrr.setAttribute('data-mg-notice', 'irrevocable'); warn.appendChild(pIrr);
      var pRes = el('p', '', view.preview.warningResidual); pRes.setAttribute('data-mg-notice', 'residual'); warn.appendChild(pRes);
      if (view.preview.singleCardNotice) {
        var pSingle = el('p', 'mg-single-notice', view.preview.singleCardNotice); pSingle.setAttribute('data-mg-notice', 'single-card'); warn.appendChild(pSingle);
      }
      d.appendChild(warn);
      // QA-23: 알레르기 사전 재료명은 외부 요약에서 제외된다는 중립 안내(특정 참석자·알레르기 상태와 무관한 고정 문구).
      if (view.preview.allergenDictNotice) {
        var pDict = el('p', 'mg-dict-notice', view.preview.allergenDictNotice);
        pDict.setAttribute('data-mg-guidance', 'allergen-dictionary');
        d.appendChild(pDict);
      }
      var pre = el('pre', 'mg-preview-text', view.preview.previewText || g.shareText || '');
      pre.setAttribute('data-mg-preview-text', 'true');
      d.appendChild(pre);
      var msg = el('p', 'mg-msg', message || '');
      msg.setAttribute('role', 'alert');
      msg.setAttribute('data-mg-preview-msg', 'true');
      d.appendChild(msg);
      var row = el('div', 'row');
      var copyBtn = el('button', 'primary', '요약 복사');
      copyBtn.type = 'button';
      copyBtn.setAttribute('data-mg-action', 'copy');
      copyBtn.onclick = function () { doCopy(); };
      var shareBtn = el('button', '', '공유');
      shareBtn.type = 'button';
      shareBtn.setAttribute('data-mg-action', 'share');
      shareBtn.onclick = function () { doShare(); };
      var closeBtn = el('button', '', '닫기');
      closeBtn.type = 'button';
      closeBtn.setAttribute('data-mg-action', 'close-preview');
      closeBtn.onclick = function () { closePreview(); };
      // ESC/기본 닫기(cancel) 도 같은 미리보기 닫기 상태 전이로 처리한다.
      d.addEventListener('cancel', function (ev) { if (ev && ev.preventDefault) ev.preventDefault(); closePreview(); });
      row.appendChild(copyBtn); row.appendChild(shareBtn); row.appendChild(closeBtn);
      d.appendChild(row);
      (doc.body || container).appendChild(d);
      state.dialog = d;
      try { d.showModal(); } catch (e) { d.setAttribute('open', 'open'); }
      return d;
    }

    function setDialogMsg(text) {
      if (!state.dialog) return;
      var m = state.dialog.querySelector('[data-mg-preview-msg]');
      if (m) m.textContent = text || '';
    }
    function setDialogBusy(busy) {
      if (!state.dialog) return;
      var bs = state.dialog.querySelectorAll('[data-mg-action="copy"],[data-mg-action="share"]');
      for (var i = 0; i < bs.length; i++) bs[i].disabled = !!busy || !state.previewSession;
    }

    /* 기존 미리보기 무효화 — 복사·공유 차단·이전 데이터 폐기 */
    function invalidatePreview(reasonText, freshGuide) {
      // R3-I02: 미리보기 무효화도 상태 전이 — 진행 중인 재검증·조회 응답을 epoch 로 폐기한다.
      bumpRefreshEpoch();
      state.previewSession = null;
      state.guide = freshGuide || null;
      state.lastAction = reasonText || 'invalidated';
      closeDialog();
      // P1-2: fresh 가 Layer A(비활성)면 view.preview 가 없다 → openPreview(대화상자) 대신 Layer A 패널 + 오류 안내·토스트만 표시.
      var layerA = isLayerA(freshGuide);
      var canReopen = !!(freshGuide && !layerA && freshGuide.view && freshGuide.view.preview);
      var toastText = layerA ? layerASafeText(freshGuide, reasonText) : (reasonText || '내용이 바뀌어 다시 확인이 필요해요');
      if (canReopen) {
        // 새 내용으로 새 미리보기 세션을 열고 다시 확인을 요구
        render();
        openPreview(reasonText || '내용이 바뀌어 다시 확인이 필요해요');
      } else {
        render(); // state.guide 가 null 이면 아무 것도 그리지 않는다(이전 데이터 0) · Layer A 면 Layer A 패널만
        var root = container.querySelector('.mg-root');
        if (root) {
          var panel = el('div', 'panel warn mg-error');
          panel.setAttribute('role', 'alert');
          panel.setAttribute('data-mg-error', 'preview-invalidated');
          if (layerA) panel.setAttribute('data-mg-invalidated-layer-a', (freshGuide.view.gate && freshGuide.view.gate.id) || 'A');
          panel.appendChild(el('p', '', layerA ? toastText : (reasonText || '미리보기가 무효화되었습니다. 다시 시도해 주세요.')));
          var again = el('button', 'primary', '다시 불러오기');
          again.type = 'button';
          again.setAttribute('data-mg-action', 'retry');
          again.onclick = function () { refresh(); };
          panel.appendChild(again);
          root.insertBefore(panel, root.firstChild);
        }
      }
      toast(toastText, 'error');
    }

    async function revalidateAndRun(mode) {
      if (state.destroyed) return { ok: false, reason: 'destroyed' };
      if (!state.previewSession) return { ok: false, reason: 'no_preview' };
      var sig0 = state.previewSession.signature;
      var epoch = bumpRefreshEpoch();
      setDialogBusy(true);
      setDialogMsg('최신 정보를 다시 확인하는 중…');
      // SEC-I04: 비동기 조회를 시작하기 전에도 세션을 검증한다(이미 무효면 조회·복사·공유 진행 안 함).
      if (!sessionStillValid()) { invalidatePreview(AUTH_INVALID_MSG); return { ok: false, reason: 'auth_invalid' }; }
      var cards;
      try {
        cards = await loadCards();
      } catch (e) {
        if (!isEpochCurrent(epoch)) return { ok: false, reason: 'stale' };
        invalidatePreview('정보를 불러오지 못했습니다 — 다시 시도');
        return { ok: false, reason: 'fetch_failed' };
      }
      if (!isEpochCurrent(epoch)) return { ok: false, reason: 'stale' };
      if (!sessionStillValid()) {
        invalidatePreview(AUTH_INVALID_MSG);
        return { ok: false, reason: 'auth_invalid' };
      }
      // P1-3 + R3-I01: 재검증 시점의 최신 모임 상태를 게이트에 반영한다.
      //   종료(A2)·멤버십 상실(A1)·조회 실패/malformed(A3) 모두 차단(fail-closed) — 반환값 {ok:false, reason}.
      var latestRoom = null;
      try {
        latestRoom = await loadLatestRoom();
      } catch (eRoom) {
        if (!isEpochCurrent(epoch)) return { ok: false, reason: 'stale' };
        invalidatePreview('정보를 불러오지 못했습니다 — 다시 시도');
        return { ok: false, reason: 'fetch_failed' };
      }
      if (!isEpochCurrent(epoch)) return { ok: false, reason: 'stale' };
      // SEC-I04: 비동기 응답 완료 후·렌더링 직전에 세션을 다시 검증한다(조회 중 로그아웃·만료·사용자 변경 → 폐기·차단).
      if (!sessionStillValid()) {
        invalidatePreview(AUTH_INVALID_MSG);
        return { ok: false, reason: 'auth_invalid' };
      }
      if (latestRoom && !latestRoom.ok && latestRoom.reason !== 'unsupported_demo_fallback') {
        if (latestRoom.reason === 'room_not_found' || latestRoom.reason === 'room_check_unavailable') {
          invalidatePreview('세션이 만료되었거나 권한이 없습니다 — 다시 로그인해 주세요.');
          return { ok: false, reason: latestRoom.reason === 'room_not_found' ? 'membership_lost' : 'auth_invalid' };
        }
        invalidatePreview('정보를 불러오지 못했습니다 — 다시 시도');
        return { ok: false, reason: 'fetch_failed' };
      }
      var assets = { lexicon: state.lexicon, catalog: state.catalog };
      var fresh = M.buildMenuGuide(cards, assets.lexicon, assets.catalog, roomResultToGateOptions(latestRoom));
      // P1-2: fresh 가 Layer A(세션 무효·모임 종료·멤버십 상실·조회 실패·공개 명함 0)면 대화상자를 열지 않고 안전하게 무효화한다.
      if (isLayerA(fresh)) {
        state.guide = fresh;
        var gateId = fresh.view.gate ? fresh.view.gate.id : 'A';
        var reason = gateId === 'A1' ? 'auth_invalid' : gateId === 'A2' ? 'gathering_closed' : gateId === 'A3' ? 'fetch_failed' : 'changed';
        invalidatePreview(layerASafeText(fresh, '내용이 바뀌어 다시 확인이 필요해요'), fresh);
        return { ok: false, reason: reason, layerA: gateId };
      }
      var check = M.verifyPreview(sig0, fresh.share);
      if (!check.ok) {
        state.guide = fresh;
        invalidatePreview('내용이 바뀌어 다시 확인이 필요해요', fresh);
        return { ok: false, reason: 'changed' };
      }
      // P1-1: 서명 일치로 복사·공유를 계속하더라도 최신 가이드로 즉시 교체하고 화면을 다시 그린다
      //   (철회된 알레르기가 Must Avoid·요약 줄·internal.mustAvoid 에 남기지 않게). 미리보기 대화상자는 유지한다.
      var changed = !state.guide || guideFingerprint(state.guide) !== guideFingerprint(fresh);
      // SEC-I04: 보호 데이터를 렌더링하기 직전에 세션을 다시 검증한다.
      if (!sessionStillValid()) {
        invalidatePreview(AUTH_INVALID_MSG);
        return { ok: false, reason: 'auth_invalid' };
      }
      state.guide = fresh;
      if (changed) render({ keepDialog: true });
      setDialogBusy(false);
      setDialogMsg('');
      return { ok: true, fresh: fresh, text: fresh.shareText, epoch: epoch };
    }

    async function doCopy() {
      state.lastAction = 'copy';
      var r = await revalidateAndRun('copy');
      if (!r.ok) return r;
      // R3-I02: 재검증 뒤 클립보드에 쓰기 직전에도 epoch 확인 — 그 사이 로그아웃·권한 상실·재조회가 있으면 쓰지 않는다.
      if (!isEpochCurrent(r.epoch)) return { ok: false, reason: 'stale' };
      // SEC-I04: 외부(클립보드) 호출 직전에도 세션을 다시 검증한다 — 재검증 응답 뒤·writeText 앞 사이의 만료·로그아웃·사용자 변경을 막는다.
      if (!sessionStillValid()) { invalidatePreview(AUTH_INVALID_MSG); return { ok: false, reason: 'auth_invalid' }; }
      // R3-I02 후속 한계: writeText 호출 순간 클립보드는 OS 로 넘어가 되돌릴 수 없다.
      //   호출 '전'까지의 epoch·세션 검사로 늦게 도착한 재검증·로그아웃을 막지만, 이미 전달된 클립보드 내용은 회수할 수 없다.
      try {
        await global.navigator.clipboard.writeText(r.text);
        if (!isEpochCurrent(r.epoch)) return { ok: false, reason: 'stale' };
        state.clipboardWrites++;
        toast('요약 복사 완료', 'ok');
        setDialogMsg('요약 복사 완료');
        return { ok: true, copied: true };
      } catch (e) {
        if (!isEpochCurrent(r.epoch)) return { ok: false, reason: 'stale' };
        // 클립보드 권한 실패 → 텍스트 선택 fallback
        var pre = state.dialog && state.dialog.querySelector('[data-mg-preview-text]');
        if (pre && global.getSelection) {
          var range = doc.createRange(); range.selectNodeContents(pre);
          var sel = global.getSelection(); sel.removeAllRanges(); sel.addRange(range);
        }
        toast('요약을 선택했습니다. 직접 복사해 주세요.', 'ok');
        setDialogMsg('요약을 선택했습니다. 직접 복사해 주세요.');
        return { ok: true, copied: false, fallback: true };
      }
    }

    async function doShare() {
      state.lastAction = 'share';
      var r = await revalidateAndRun('share');
      if (!r.ok) return r;
      if (!isEpochCurrent(r.epoch)) return { ok: false, reason: 'stale' };
      // SEC-I04: 외부(OS 공유 시트) 호출 직전에도 세션을 다시 검증한다.
      if (!sessionStillValid()) { invalidatePreview(AUTH_INVALID_MSG); return { ok: false, reason: 'auth_invalid' }; }
      if (global.navigator && typeof global.navigator.share === 'function') {
        try {
          state.shareCalls++;
          await global.navigator.share({ text: r.text });
          if (!isEpochCurrent(r.epoch)) return { ok: false, reason: 'stale' };
          return { ok: true, shared: true };
        } catch (e) {
          if (!isEpochCurrent(r.epoch)) return { ok: false, reason: 'stale' };
          if (e && e.name === 'AbortError') return { ok: true, aborted: true };
          toast('공유하지 못했습니다. 복사로 다시 시도해 주세요.', 'error');
          return { ok: false, reason: 'share_failed' };
        }
      }
      toast('이 브라우저에서는 공유를 지원하지 않아요. 요약을 복사해 주세요.', 'ok');
      setDialogMsg('이 브라우저에서는 공유를 지원하지 않아요. 요약을 복사해 주세요.');
      return { ok: false, reason: 'share_unsupported' };
    }

    /* ------------------------------------------------ 데이터 갱신 · 무효화 */
    function failClosed(kind) {
      // P1-4: 최신 조회 실패·세션 무효 → 기존 민감정보를 계속 표시하지 않는다.
      bumpRefreshEpoch();
      state.previewSession = null;
      state.guide = null;
      state.loading = false;
      state.error = kind;
      closeDialog();
      render();
    }

    /* P1-4: 경량 주기 재조회 — 화면 지문이 달라진 경우에만 다시 그리고, 실패·세션 무효·모임 상실은 fail-closed. */
    async function pollOnce() {
      if (state.destroyed || polling) return { skipped: true };
      if (doc && doc.hidden) return { skipped: true };
      if (state.loading || state.error || !state.guide || !state.lexicon || !state.catalog) return { skipped: true };
      polling = true;
      var epoch = bumpRefreshEpoch(); // R3-I02: 폴 시작도 상태 전이 — 이전 in-flight 응답을 폐기한다.
      state.pollCount++;
      try {
        // SEC-I04: 비동기 조회를 시작하기 전에도 세션을 검증한다(이미 무효면 조회 결과로 화면을 갱신하지 않는다).
        if (!sessionStillValid()) { failClosed('auth'); return { changed: true, error: 'auth' }; }
        var cards;
        try {
          cards = await loadCards();
        } catch (eFetch) {
          if (!isEpochCurrent(epoch)) return { skipped: true, reason: 'stale' };
          failClosed('fetch');
          return { changed: true, error: 'fetch' };
        }
        if (!isEpochCurrent(epoch)) return { skipped: true, reason: 'stale' };
        if (!sessionStillValid()) { failClosed('auth'); return { changed: true, error: 'auth' }; }
        var latestRoom = null;
        try {
          latestRoom = await loadLatestRoom();
        } catch (eRoom) {
          if (!isEpochCurrent(epoch)) return { skipped: true, reason: 'stale' };
          failClosed('fetch');
          return { changed: true, error: 'fetch' };
        }
        if (!isEpochCurrent(epoch)) return { skipped: true, reason: 'stale' };
        // SEC-I04: 모임 조회 응답 완료 후·렌더링 직전에 세션을 다시 검증한다(조회 중 로그아웃·만료·사용자 변경 → 폐기·차단).
        if (!sessionStillValid()) { failClosed('auth'); return { changed: true, error: 'auth' }; }
        var roomFail = roomResultFailureKind(latestRoom);
        if (roomFail) { failClosed(roomFail); return { changed: true, error: roomFail, membership_lost: roomFail === 'auth' }; }
        var fresh = M.buildMenuGuide(cards, state.lexicon, state.catalog, roomResultToGateOptions(latestRoom));
        if (!isEpochCurrent(epoch)) return { skipped: true, reason: 'stale' };
        if (!sessionStillValid()) { failClosed('auth'); return { changed: true, error: 'auth' }; }
        if (guideFingerprint(fresh) === guideFingerprint(state.guide)) {
          // 최신 전이(폴) 기준으로 대화상자 버튼 상태만 정리 — 이전 in-flight 재검증은 이미 폐기됐다.
          if (state.dialog) setDialogBusy(false);
          return { changed: false };
        }
        state.guide = fresh;
        state.previewSession = null;
        state.loading = false; state.error = null;
        closeDialog();
        render();
        return { changed: true };
      } finally {
        polling = false;
      }
    }

    async function refresh() {
      if (state.destroyed) return { ok: false, reason: 'destroyed' };
      var epoch = bumpRefreshEpoch();
      state.loading = true; state.error = null; state.previewSession = null; state.guide = null;
      closeDialog();
      render();
      // SEC-I04: 비동기 조회를 시작하기 전에도 세션을 검증한다(이미 무효면 보호 조회 자체를 하지 않는다).
      if (!sessionStillValid()) { failClosed('auth'); return { ok: false, reason: 'auth_invalid' }; }
      try {
        var assets = await loadAssets(opts);
        if (!isEpochCurrent(epoch)) return { ok: false, reason: 'stale' };
        state.lexicon = assets.lexicon; state.catalog = assets.catalog;
        var cards = await loadCards();
        if (!isEpochCurrent(epoch)) return { ok: false, reason: 'stale' };
        if (!sessionStillValid()) { failClosed('auth'); return { ok: false, reason: 'auth_invalid' }; }
        // R3-I01: 새로고침에서도 최신 모임 상태를 다시 읽는다 — 조회 실패·목록에서 사라짐도 strict fail-closed.
        var latestRoom = await loadLatestRoom();
        if (!isEpochCurrent(epoch)) return { ok: false, reason: 'stale' };
        // SEC-I04: 비동기 응답 완료 후·렌더링 직전에 세션을 다시 검증한다(조회 중 로그아웃·만료·사용자 변경 → 폐기·차단).
        if (!sessionStillValid()) { failClosed('auth'); return { ok: false, reason: 'auth_invalid' }; }
        var roomFail = roomResultFailureKind(latestRoom);
        if (roomFail) {
          state.loading = false; state.error = roomFail; state.guide = null; closeDialog(); render();
          return { ok: false, reason: roomFailureReturnReason(latestRoom) };
        }
        var guide = M.buildMenuGuide(cards, assets.lexicon, assets.catalog, roomResultToGateOptions(latestRoom));
        if (!isEpochCurrent(epoch)) return { ok: false, reason: 'stale' };
        if (!sessionStillValid()) { failClosed('auth'); return { ok: false, reason: 'auth_invalid' }; }
        state.guide = guide; state.loading = false; state.error = null;
        render();
        if (isLayerA(guide)) {
          var gateId = guide.view.gate ? guide.view.gate.id : 'A';
          return { ok: false, reason: gateId === 'A1' ? 'auth_invalid' : gateId === 'A2' ? 'gathering_closed' : gateId === 'A3' ? 'fetch_failed' : 'no_public_cards', layerA: gateId };
        }
        return { ok: true };
      } catch (e) {
        if (!isEpochCurrent(epoch)) return { ok: false, reason: 'stale' };
        state.loading = false; state.error = 'fetch'; state.guide = null;
        render();
        return { ok: false, reason: 'fetch_failed' };
      }
    }

    function invalidate() {
      bumpRefreshEpoch();
      state.previewSession = null;
      state.guide = null;
      state.loading = false;
      state.error = null;
      closeDialog();
      container.replaceChildren();
      state.lastAction = 'invalidate';
    }

    var onVis = function () { if (!doc.hidden && !state.destroyed) refresh(); };
    var onPageShow = function () { if (!state.destroyed) refresh(); };
    // P1-4: 다른 탭·기기에서 권한이 바뀐 뒤 창으로 돌아올 때(focus)도 즉시 최신 상태를 다시 읽는다.
    var onFocus = function () { if (!state.destroyed) { state.lastRefreshReason = 'focus'; refresh(); } };
    // R3-I02 후속: 구독 신호 누락·네트워크 단절 후 재접속 — online 이벤트에서 최신 상태를 다시 검증한다(fail-closed 동일).
    var onOnline = function () { if (!state.destroyed) { state.lastRefreshReason = 'online'; refresh(); } };
    if (doc && doc.addEventListener) doc.addEventListener('visibilitychange', onVis);
    if (global.addEventListener) { global.addEventListener('pageshow', onPageShow); global.addEventListener('focus', onFocus); global.addEventListener('online', onOnline); }
    // R3-I02: 구독 신호 — 권한 철회·세션 무효가 명시된 신호면 즉시 epoch 증가 + 민감 상태 비움(fail-closed) 후 재조회,
    //   그 밖의 신호는 같은 경량 재조회(pollOnce)를 실행한다(둘 다 epoch 를 동기 증가).
    function isInvalidationSignal(ev) {
      if (!ev || typeof ev !== 'object') return false;
      if (ev.permissionRevoked === true || ev.sessionInvalid === true) return true;
      if (ev.payload && (ev.payload.permissionRevoked === true || ev.payload.sessionInvalid === true)) return true;
      var t = String(ev.type || '').toLowerCase();
      return t === 'permission:revoked' || t === 'permission-revoked' || t === 'auth:invalid' || t === 'auth:logout' || t === 'session:invalid';
    }
    function onAdapterSignal(ev) {
      if (state.destroyed) return;
      if (isInvalidationSignal(ev)) {
        // R3-I02 후속: 연속 신호(철회 → 복구 → 철회)에서도 매번 동기 +1 → 이전 신호의 재조회도 폐기된다.
        bumpRefreshEpoch(); // 동기 증가 — 진행 중인 조회·재검증 응답 전부 폐기
        state.previewSession = null; state.guide = null; state.loading = false; state.error = 'auth';
        closeDialog(); render();
        refresh(); // 최신 상태로 재확인(그래도 권한 없음이면 auth 오류 유지 · 복구되면 복원)
        return;
      }
      // R3-I02 후속: 보호 데이터가 이미 비었거나 오류 상태(직전 철회로 fail-closed)면 경량 폴링은 skipped 되므로
      //   복구·재차단을 확인하도록 전체 재조회를 실행한다(둘 다 epoch 를 동기 증가).
      if (!state.guide || state.error || state.loading) { refresh(); return; }
      pollOnce();
    }
    // P1-4: 경량 주기 재조회(탭이 보이는 동안 · 기본 20초)
    if (pollMs > 0 && global.setInterval) pollTimer = global.setInterval(function () { pollOnce(); }, pollMs);
    if (opts.adapter && typeof opts.adapter.subscribe === 'function') {
      try { unsubscribeSignal = opts.adapter.subscribe(onAdapterSignal); } catch (eSub) { unsubscribeSignal = null; }
    }

    function destroy() {
      state.destroyed = true;
      bumpRefreshEpoch();
      state.previewSession = null; state.guide = null; state.loading = false; state.error = null;
      closeDialog();
      if (pollTimer && global.clearInterval) { try { global.clearInterval(pollTimer); } catch (eT) { /* ignore */ } pollTimer = null; }
      if (typeof unsubscribeSignal === 'function') { try { unsubscribeSignal(); } catch (eU) { /* ignore */ } unsubscribeSignal = null; }
      if (doc && doc.removeEventListener) doc.removeEventListener('visibilitychange', onVis);
      if (global.removeEventListener) { global.removeEventListener('pageshow', onPageShow); global.removeEventListener('focus', onFocus); global.removeEventListener('online', onOnline); }
      container.replaceChildren();
    }

    refresh();

    return {
      refresh: refresh, invalidate: invalidate, destroy: destroy,
      openPreview: openPreview, copy: doCopy, share: doShare,
      invalidatePreview: invalidatePreview, closeDialog: closeDialog, closePreview: closePreview,
      pollOnce: pollOnce,
      getState: function () { return state; },
      getGuide: function () { return state.guide; }
    };
  }

  return { mount: mount, loadAssets: loadAssets, resetAssetCache: resetAssetCache, SCRIPT_BASE: SCRIPT_BASE };
});
