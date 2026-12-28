/* ============================================================
   TasteCard v3 — 앱 셸 (v3/app.js) · Stage 4B.3 통합
   ------------------------------------------------------------
   · 20 라우트(4A.7 18 + theme/share) 와 19+ 화면을 한 셸에서 구동합니다.
   · 어댑터: 기본은 검수용 MemoryAdapter(가상 데이터 · 외부 요청 0).
     실제 서버 어댑터(v3/store-v3.js)는 Stage 5 에서 window.__TASTECARD_V3_ADAPTER__ 로 주입합니다.
   · 헤더: 브랜드 · 사용자 전환(검수용, 가상 이름) · 상위 3탭(내 카드/내 모임/명함첩 — QA round 2 PO 확정) · 하위 탭 · 토스트.
   · 화면 이동은 toast 를 지우지 않습니다(Stage 4B.3 UX 1: 팔로우 종료 → Archive 이동 뒤 토스트 유지).
   · 앱 테마는 사용자 자기 화면 전용(Theme · localStorage). 어댑터로 보내지 않습니다.
   ============================================================ */
(function (global, factory) {
  var api = factory(global);
  global.TasteCardV3 = global.TasteCardV3 || {};
  global.TasteCardV3.App = api;
})(typeof window !== 'undefined' ? window : globalThis, function (global) {
  'use strict';

  /* 가상 데이터 전용 — 실명·실제 개인정보 없음. */
  var SEED = [
    {
      userId: 'a', handle: 'demo_a', isPermanent: true, archiveConsent: true, searchable: true, updatedAt: '2026-12-18',
      card: { nameKo: '가상테스터A', nameEn: 'Demo A', likes: ['프렌치', '일식'], avoids: ['고수'], drinkPrefs: ['와인'], notes: ['조용한 자리'], into: ['골프', '와인'], regions: ['서울'] },
      sensitive: { contact: 'demo-a@example.invalid', allergyCollectConsent: true, allergyStatus: 'listed', allergies: ['가상 알레르기 A'] }
    },
    {
      userId: 'b', handle: 'demo_b', isPermanent: true, archiveConsent: true, searchable: true, updatedAt: '2026-12-18',
      card: { nameKo: '홍길동', nameEn: 'Demo B', likes: ['한식', '이탈리안'], avoids: ['매운 음식'], drinkPrefs: ['사케', '하이볼'], notes: ['코스 요리 선호'], into: ['미술', '러닝'], regions: ['한남', '청담'], cardColor: 'Navy' },
      sensitive: { contact: 'demo-b@example.invalid', allergyCollectConsent: true, allergyStatus: 'none', allergies: [] }
    },
    {
      userId: 'c', handle: 'demo_c', isPermanent: true, archiveConsent: true, searchable: true, updatedAt: '2026-12-18',
      card: { nameKo: '박서연', nameEn: 'Demo C', likes: ['일식', '사시미'], avoids: ['고수'], drinkPrefs: ['사케'], notes: ['빠른 식사도 괜찮음'], into: ['골프', '사진'], regions: ['여의도', '마포'], cardColor: 'Sage' },
      sensitive: { contact: 'demo-c@example.invalid', allergyCollectConsent: true, allergyStatus: 'listed', allergies: ['갑각류'] }
    },
    {
      userId: 'd', handle: 'demo_d', isPermanent: true, archiveConsent: false, searchable: false, updatedAt: '2026-12-18',
      card: { nameKo: '이도윤', nameEn: 'Demo D', likes: ['스페인', '타파스'], avoids: ['내장 요리'], drinkPrefs: ['와인'], notes: ['탄산수 선호'], into: ['서핑', '영화'], regions: ['부산', '제주'], cardColor: 'Sand' },
      sensitive: { contact: 'demo-d@example.invalid', allergyCollectConsent: false, allergyStatus: 'unknown', allergies: [] }
    }
  ];

  var GATHERINGS = [
    { id: 'g1', slug: 'demo-room-1', title: '와인 모임 (가상)', date: '2027-01-10', description: '가상 데이터 모임', active: true, members: ['a', 'b', 'c'], host: 'a',
      disclosures: { a: { contact: false, allergy: true }, b: { contact: false, allergy: true }, c: { contact: false, allergy: true } } },
    { id: 'g2', slug: 'demo-room-2', title: '연말 팀 디너 (가상)', date: null, description: '', active: true, members: ['c'], host: 'c' }
  ];

  var ACTOR_KEY = 'tastecard.v3.actor.v1';

  function boot(options) {
    options = options || {};
    var doc = global.document;
    var V = global.TasteCardV3;
    var Theme = V.Theme;
    var MemoryAdapter = V.MemoryAdapter;
    // Stage 5.3 — 실제 서버 연결: 호스트가 __TASTECARD_V3_SERVER__ 를 주입하면(서버 어댑터 + 세션)
    //   목업 시드 대신 그 어댑터를 씁니다. 주입이 없으면 기존 가상 데이터 모드 그대로입니다.
    var serverFactory = options.server || global.__TASTECARD_V3_SERVER__ || null;
    var seed = options.seed || SEED;
    var gatherings = options.gatherings || GATHERINGS;
    var db = options.db || (serverFactory ? null : MemoryAdapter.create(seed, { gatherings: JSON.parse(JSON.stringify(gatherings)) }));
    // P1-4: localStorage 카드 컬러 캐시 복원은 검수용 목업(__mock === true)에서만 합니다.
    //       실제 서버 어댑터가 주입되면 카드 컬러는 서버 DTO 에서만 읽습니다.
    var isMock = !!(db && db.__mock === true);

    var $actor = doc.getElementById('actor');
    var $top = doc.getElementById('top');
    var $sub = doc.getElementById('sub');
    var $root = doc.getElementById('root');
    var $status = doc.getElementById('status');

    var state = { mode: 'card', params: {}, generation: 0 };
    var mounted = null, unsubscribe = null, toastTimer = null;
    var currentInvalidate = null;
    var adapterCache = {};

    function getAdapter(userId) {
      if (!adapterCache[userId]) adapterCache[userId] = db.adapter(userId);
      return adapterCache[userId];
    }
    function currentUser() {
      return seed.find(function (s) { return s.userId === $actor.value; }) || seed[0];
    }
    function viewerInfo() {
      var u = currentUser();
      return { userId: u.userId, handle: u.handle, displayName: { ko: u.card.nameKo, en: u.card.nameEn }, isPermanent: u.isPermanent, card: u.card };
    }

    /* ---------- 토스트 (화면 이동으로 지워지지 않음) ---------- */
    function toast(message, tone) {
      clearTimeout(toastTimer);
      $status.textContent = message || '';
      $status.className = tone === 'error' ? 'tone-error' : (tone === 'ok' ? 'tone-ok' : '');
      if (message) toastTimer = setTimeout(function () { $status.textContent = ''; $status.className = ''; }, 4500);
    }

    function confirmDialog(o) {
      o = o || {};
      return new Promise(function (resolve) {
        var d = doc.createElement('dialog');
        var h = doc.createElement('h2');
        h.textContent = o.title || '확인';
        d.appendChild(h);
        var p = doc.createElement('p');
        p.textContent = o.text || '';
        d.appendChild(p);
        var finished = false;
        var finish = function (v) { if (finished) return; finished = true; try { d.close(); } catch (e) {} d.remove(); resolve(v); };
        V.RequestFlow.button(d, '확인', function () { finish(true); }, o.danger ? 'danger' : 'primary');
        V.RequestFlow.button(d, '취소', function () { finish(false); });
        d.oncancel = function (ev) { ev.preventDefault(); finish(false); };
        doc.body.appendChild(d);
        d.showModal();
      });
    }

    var host = {
      toast: toast,
      confirm: confirmDialog,
      navigate: function (mode, params) { return show(mode, params || {}); },
      openGathering: function (slug) { return show('room', { slug: slug }); },
      openGatheringCreate: function () { return show('roomForm', { kind: 'create' }); },
      openJoinGathering: function () { return show('roomForm', { kind: 'join' }); },
      editCard: function () { toast('명함 내용 수정은 기존 편집 화면 연결 단계에서 제공됩니다.'); },
      shareCard: function () { return show('share', {}); },
      accountSettings: function () { return show('account', {}); },
      flags: { v3Enabled: true, schemaExpect: '3.0-stage4b3-draft', gatheringBlockPolicy: 'hide_cards',
               cardColorSource: isMock ? 'mock-local-cache' : 'server', auth: null, notify: null },
      version: '4B.3',
      session: function () { var u = currentUser(); return { userId: u.userId, isPermanent: u.isPermanent, handle: u.handle }; },
      currentRoute: function () { return { name: state.mode, params: state.params }; }
    };

    /* ---------- Stage 5.5 보안 보완 — 로그아웃·세션 만료 시 보호 데이터 잔존 차단 (2026-12-27) ----------
       · 서버 모드(__TASTECARD_V3_SERVER__ 주입)에서만 동작합니다. 가상 데이터 목업 모드는 종전 그대로.
       · SIGNED_OUT(이 탭 · 다른 탭 · 전체 로그아웃) · pageshow(BFCache 복원 포함) · visibilitychange ·
         online 시점에 세션을 다시 확인해, 세션이 없으면 열린 화면을 destroy 하고 #root 보호 DOM 을
         전부 지운 뒤 로그아웃 안내만 남깁니다. 지연 응답은 destroy 의 epoch/dead 가 막습니다. */
    var serverMode = !!serverFactory;
    var authUnsubscribe = null;
    var loggedOutReason = null;

    function sessionValid() {
      if (!serverMode) return true;
      try {
        var s = host.session();
        return !!(s && s.userId);
      } catch (e) { return false; }
    }

    function clearProtectedState() {
      // 1) 이전 세대 async 결과 무효화 — 늦게 온 응답이 DOM 을 되살리지 못하게 한다.
      state.generation++;
      // 2) 구독 해지 · 열린 화면 destroy
      if (unsubscribe) { try { unsubscribe(); } catch (eU) { /* ignore */ } unsubscribe = null; }
      if (mounted && typeof mounted.destroy === 'function') { try { mounted.destroy(); } catch (eD) { /* ignore */ } }
      mounted = null;
      currentInvalidate = null;
      // 3) 어댑터 캐시 비움 — 이전 세션의 어댑터/데이터 재사용 방지
      adapterCache = {};
      // 4) 보호 데이터 DOM 제거(명함 · 명함첩 · 비공개 메모 · 개인 기록 · Menu Guide · 외부 요약 미리보기 포함)
      $root.replaceChildren();
      if ($top) $top.replaceChildren();
      if ($sub) $sub.replaceChildren();
      // 5) 남아 있는 다이얼로그·토스트 정리
      try {
        var dlgs = doc.querySelectorAll('dialog');
        for (var k = 0; k < dlgs.length; k++) {
          try { dlgs[k].close(); } catch (eC) { /* ignore */ }
          try { dlgs[k].remove(); } catch (eR2) { /* ignore */ }
        }
      } catch (eQ) { /* ignore */ }
      clearTimeout(toastTimer);
      if ($status) { $status.textContent = ''; $status.className = ''; }
    }

    function showLoggedOut(reason) {
      clearProtectedState();
      loggedOutReason = reason || 'signed_out';
      state.mode = 'loggedOut'; state.params = {};
      $root.classList.add('tc3-network');
      var box = doc.createElement('section');
      box.className = 'tc3-panel';
      box.setAttribute('data-logged-out', 'true');
      var h = doc.createElement('h1'); h.textContent = '로그아웃되었습니다';
      box.appendChild(h);
      var p = doc.createElement('p');
      p.textContent = loggedOutReason === 'session_expired'
        ? '세션이 만료되어 보호된 명함 정보를 화면에서 지웠습니다. 다시 로그인해 주세요.'
        : '보호된 명함 정보를 화면에서 지웠습니다. 다시 사용하려면 다시 로그인해 주세요.';
      box.appendChild(p);
      var b = V.RequestFlow.button(box, '다시 시작', function () { resumeAfterLogout(); }, 'primary');
      b.setAttribute('data-action', 'resume-session');
      $root.appendChild(box);
    }

    async function resumeAfterLogout() {
      if (!serverMode) { return show('card', {}); }
      try {
        var conn2 = await serverFactory.connect();
        if (!conn2 || !conn2.viewer || !conn2.viewer.userId) { showLoggedOut('signed_out'); return; }
        applyServerConn(conn2);
        loggedOutReason = null;
        await hydrate(seed[0].userId);
        await show('card', {});
      } catch (eR) {
        showLoggedOut('signed_out');
        toast('세션을 다시 연결하지 못했습니다.', 'error');
      }
    }

    function onServerResumeCheck() {
      // 세션 만료가 확인되면 로그아웃 화면으로 — 호출자는 더 이상 refresh 하지 않는다.
      if (!serverMode) return false;
      if (state.mode === 'loggedOut') return true;
      if (!sessionValid()) { showLoggedOut('signed_out'); return true; }
      return false;
    }

    function refreshCurrent() {
      try { if (currentInvalidate) currentInvalidate(); } catch (e1) { /* ignore */ }
      try { if (mounted && typeof mounted.refresh === 'function') mounted.refresh(); } catch (e2) { /* ignore */ }
    }

    /* ---------- localStorage 설정 복원(목업 전용 · 새로고침·재접속 데모) ----------
       P1-4: 실제 서버 어댑터(비목업)에서는 카드 컬러를 localStorage 에서 덮어쓰지 않습니다.
              서버 DTO 가 단일 출처입니다. 앱 테마(appTheme)만 항상 로컬(localStorage)입니다. */
    async function hydrate(userId) {
      var adapter = getAdapter(userId);
      if (isMock) {
        try {
          var cached = Theme.getCachedCardColor(userId);
          if (cached) {
            var prof = await adapter.profile.get();
            var cur = V.CardView.colorOf(prof).value;
            // R-02: expectedVersion 은 필수 숫자 — 없으면 호출하지 않습니다(어댑터도 거절).
            if (cur !== cached && typeof prof.version === 'number')
              await adapter.profile.setCardColor(cached, { expectedVersion: prof.version });
          }
        } catch (e) { /* ignore */ }
        try {
          var list = await adapter.gatherings.list({ limit: 50 });
          for (var i = 0; i < list.items.length; i++) {
            var g = list.items[i];
            var cachedRoom = Theme.getCachedRoomCardColor(userId, g.id || g.slug);
            if (cachedRoom && g.myCardColor !== cachedRoom && typeof g.myCardColorVersion === 'number'
                && adapter.demoRoom && typeof adapter.demoRoom.setMyCardColor === 'function') {
              try {
                await adapter.demoRoom.setMyCardColor(g.slug, cachedRoom,
                  { expectedVersion: g.myCardColorVersion });
              } catch (e2) { /* ignore */ }
            }
          }
        } catch (e3) { /* ignore */ }
      }
      Theme.applyAppTheme(Theme.getAppTheme(userId));
    }

    /* ---------- 라우터 ---------- */
    async function show(mode, params) {
      mode = mode || 'card';
      params = params || {};
      // Stage 5.5: 서버 모드에서 세션이 없으면 보호 화면을 열지 않는다(로그아웃 화면만).
      if (serverMode && mode !== 'loggedOut' && !sessionValid()) { showLoggedOut('signed_out'); return; }
      var e = ++state.generation;
      if (unsubscribe) { try { unsubscribe(); } catch (err) { /* ignore */ } unsubscribe = null; }
      if (mounted && mounted.destroy) mounted.destroy();
      mounted = null;
      state.mode = mode; state.params = params;

      var viewer = viewerInfo();
      var adapter = getAdapter(viewer.userId);
      var target = params.target || { userId: (seed.find(function (s) { return s.userId !== viewer.userId; }) || {}).userId };

      $root.replaceChildren();
      $root.classList.add('tc3-network');
      V.MenuConfig.render(mode, $top, $sub, function (m) { show(m, {}); });

      var updateBadge = async function () {
        try {
          var r = await adapter.requests.list({ direction: 'in', limit: 1 });
          if (e !== state.generation) return;
          var count = (r.counts && r.counts.pending) || 0;
          var topBtn = $top.querySelector('[data-mode="following"]');
          if (topBtn) topBtn.textContent = '명함첩' + (count ? ' (' + count + ')' : '');
          var inboxBtn = $sub.querySelector('[data-sub="inbox"]');
          if (inboxBtn) inboxBtn.textContent = '요청' + (count ? ' (' + count + ')' : '');
        } catch (err) { /* ignore */ }
      };
      var invalidate = function () { updateBadge(); };
      unsubscribe = adapter.subscribe(invalidate);
      currentInvalidate = invalidate;
      updateBadge();

      if (mode === 'roomForm') {
        mounted = V.RoomView.mountForm($root, { adapter: adapter, host: host, viewer: viewer, kind: params.kind || 'create' });
        return;
      }
      if (mode === 'room') {
        var slug = params.slug || (params.target && params.target.slug) || (params.target && params.target.slugOrId);
        mounted = V.RoomView.mountRoom($root, { adapter: adapter, host: host, viewer: viewer, target: { slug: slug } });
        return;
      }
      if (mode === 'person' || mode === 'roomPerson') {
        var isRoom = mode === 'roomPerson';
        var t = params.target || { userId: params.userId, slug: params.slug };
        var ui = V.RequestFlow;
        ui.button($root, isRoom ? '모임으로 돌아가기' : '검색으로 돌아가기', function () {
          if (isRoom) show('room', { slug: t.slug }); else show('search', {});
        });
        try {
          if (isRoom && t.userId === viewer.userId) {
            // 모임 참석자 명함 상세 — 자기 카드면 자기 모임 명함 색을 여기서도 바꿀 수 있습니다.
            var selfCards = await adapter.demoRoom.cards(t.slug);
            if (e !== state.generation) return;
            var selfVisible = selfCards.find(function (c) { return c.userId === t.userId; });
            if (!selfVisible) throw new Error('not_found');
            var selfEl = V.CardView.render($root, selfVisible);
            selfEl.setAttribute('data-person-card', 'true');
            selfEl.setAttribute('data-room-card', 'true');
            selfEl.setAttribute('data-room-color', V.CardView.colorOf(selfVisible).value);
            var selfNote = doc.createElement('p');
            selfNote.className = 'muted';
            selfNote.textContent = '내 모임 명함 색은 이 모임에서의 내 카드에만 적용됩니다. 개인 명함 색과는 별도입니다.';
            $root.appendChild(selfNote);
            V.RoomView.renderMyColorEditor($root, {
              card: selfVisible,
              onSet: async function (norm) {
                // R-02: expectedVersion 은 항상 숫자여야 합니다(없으면 서버/목업이 version_required 로 거절).
                if (typeof selfVisible.cardColorVersion !== 'number') { toast('명함 정보를 다시 불러와 주세요.', 'error'); return; }
                await adapter.demoRoom.setMyCardColor(t.slug, norm, { expectedVersion: selfVisible.cardColorVersion });
                if (isMock) {
                  var gl = await adapter.gatherings.list({ limit: 50 });
                  var gi = gl.items.find(function (x) { return x.slug === t.slug; });
                  Theme.setCachedRoomCardColor(viewer.userId, gi ? (gi.id || gi.slug) : t.slug, norm);
                }
                if (e === state.generation) {
                  toast('내 모임 명함 색을 ' + norm + '로 저장했습니다.', 'ok');
                  await show('roomPerson', { slug: t.slug, userId: t.userId });
                }
              },
              onVersionConflict: async function () {
                if (e === state.generation) { toast('다른 곳에서 먼저 바뀌었습니다. 새 정보로 다시 불러왔습니다.', 'error'); await show('roomPerson', { slug: t.slug, userId: t.userId }); }
              },
              onError: function () { if (e === state.generation) toast('처리하지 못했습니다.', 'error'); }
            });
            return;
          }
          var person = await adapter.people.get(t.userId);
          if (e !== state.generation) return;
          var visible = person, sourceId = null;
          if (isRoom) {
            var cards = await adapter.demoRoom.cards(t.slug);
            if (e !== state.generation) return;
            visible = cards.find(function (c) { return c.userId === t.userId; });
            var glist = await adapter.gatherings.list({ limit: 50 });
            if (e !== state.generation) return;
            var found = glist.items.find(function (r) { return r.slug === t.slug; });
            sourceId = found ? found.id : null;
            if (!visible) throw new Error('not_found');
          }
          if (isRoom || person.view === 'following') {
            var c = V.CardView.render($root, visible);
            c.setAttribute('data-person-card', 'true');
            if (isRoom) {
              c.setAttribute('data-room-card', 'true');
              var otherNote = doc.createElement('p');
              otherNote.className = 'muted';
              otherNote.textContent = '다른 참석자의 모임 명함 색은 그 사람만 바꿀 수 있습니다. 모임 명함 색은 각자 자신의 모임 명함에서만 바꿉니다.';
              $root.appendChild(otherNote);
            }
            V.Relationship.mount(c, person, host, { sourceGatheringId: sourceId });
          } else {
            var heading = doc.createElement('h1');
            heading.textContent = (person.displayName && (person.displayName.ko || person.displayName.en)) || person.handle;
            $root.appendChild(heading);
            var idp = doc.createElement('p');
            idp.textContent = '@' + person.handle;
            $root.appendChild(idp);
            var info = doc.createElement('p');
            info.textContent = '기본 취향 명함은 승인 후 열람할 수 있습니다.';
            V.Relationship.mount($root, person, host, {});
            $root.appendChild(info);
          }
        } catch (err) {
          if (e === state.generation) {
            var msgP = doc.createElement('p');
            msgP.textContent = '열람할 수 없습니다.';
            $root.appendChild(msgP);
          }
        }
        return;
      }

      var mod = ['card', 'theme', 'share', 'view'].indexOf(mode) >= 0 ? V.NavigationShell
        : ['settings', 'gatherings', 'records', 'account'].indexOf(mode) >= 0 ? V.IntegrationSettings
        : ['archive', 'blocks'].indexOf(mode) >= 0 ? V.ArchiveDirectory
        : ['following', 'followers'].indexOf(mode) >= 0 ? V.FollowingDirectory
        : mode === 'search' ? V.DiscoverySearch
        : mode === 'permissions' ? V.ViewerPermissions
        : V.RequestFlow;

      mounted = mod.mount($root, {
        adapter: adapter, host: host, viewer: viewer, target: target,
        source: params.target && params.target.sourceGatheringId ? { gatheringId: params.target.sourceGatheringId } : null,
        mode: mode, slug: params.slug
      });
    }

    /* ---------- 초기 가상 관계 (검수용 시드) ---------- */
    async function seedRelationships() {
      try {
        var r1 = await db.adapter('b').requests.send({ targetUserId: 'a', intro: { greeting: '가상 인사' }, requestDisclosure: { contact: false, allergy: false } });
        await db.adapter('a').requests.respond(r1.id, 'accept', { permissions: { contact: false, allergy: true } });
        var r2 = await db.adapter('a').requests.send({ targetUserId: 'b', intro: { greeting: '가상 인사' }, requestDisclosure: { contact: false, allergy: false } });
        await db.adapter('b').requests.respond(r2.id, 'accept', { permissions: { contact: false, allergy: false } });
        var r3 = await db.adapter('c').requests.send({ targetUserId: 'a', intro: { greeting: '가상 인사' }, requestDisclosure: { contact: false, allergy: false } });
        await db.adapter('a').requests.respond(r3.id, 'accept', { permissions: { contact: false, allergy: true } });
        var gw = await db.adapter('a').groups.create('와인');
        await db.adapter('a').groups.create('회사');
        await db.adapter('a').saveNoteWithGroups('b', '다음 모임에는 내가 와인을 준비하기.', [gw.id]);
      } catch (e) { /* ignore */ }
    }

    /* ---------- 시작 ---------- */
    if ($actor && !serverFactory) {
      $actor.replaceChildren();
      seed.forEach(function (u) {
        var opt = doc.createElement('option');
        opt.value = u.userId;
        opt.textContent = u.card.nameKo + ' (가상)';
        $actor.appendChild(opt);
      });
      var savedActor = null;
      try { savedActor = global.localStorage && global.localStorage.getItem(ACTOR_KEY); } catch (e) { /* ignore */ }
      $actor.value = seed.some(function (u) { return u.userId === savedActor; }) ? savedActor : (options.actor || seed[0].userId);
      $actor.onchange = async function () {
        try { if (global.localStorage) global.localStorage.setItem(ACTOR_KEY, $actor.value); } catch (e) { /* ignore */ }
        await hydrate($actor.value);
        await show('card', {});
        toast('사용자 전환 완료', 'ok');
      };
    }

    doc.onvisibilitychange = function () {
      if (doc.hidden) return;
      if (onServerResumeCheck()) return;
      // Stage 5.4 — 실시간 대신 재조회: 탭으로 돌아오면 배지와 현재 화면을 서버에서 다시 읽습니다.
      // Stage 5.5 — 서버 모드에서는 먼저 세션을 다시 확인하고, 없으면 보호 DOM 을 지웁니다.
      refreshCurrent();
    };

    if (serverMode) {
      // BFCache(뒤로 가기로 되살아난 페이지 · persisted) — 세션을 다시 확인하고 보호 화면을 재검증/제거한다.
      global.addEventListener('pageshow', function (ev) {
        var persisted = !!(ev && ev.persisted);
        if (onServerResumeCheck()) return;
        if (persisted) refreshCurrent();
      });
      // 네트워크 재연결 — 세션을 다시 확인하고 현재 화면을 서버 기준으로 다시 읽는다.
      global.addEventListener('online', function () {
        if (onServerResumeCheck()) return;
        refreshCurrent();
      });
    }

    function applyServerConn(conn) {
      // Stage 5.3 — 실제 서버 연결: 세션·프로필에서 화면용 사용자 한 명을 만듭니다.
      seed = [{
        userId: conn.viewer.userId, handle: conn.viewer.handle || null, isPermanent: conn.viewer.isPermanent === true,
        card: conn.viewer.card || {}, displayName: conn.viewer.displayName || { ko: '', en: '' }
      }];
      db = { adapter: function () { return conn.adapter; } };
      isMock = false;
      adapterCache = {};
      var bar = doc.querySelector('.demo-bar');
      if (bar) bar.style.display = 'none';
      var note = doc.querySelector('.demo-note');
      if (note) note.textContent = '실제 서버 연결 · 테스트 데이터 전용';
      host.auth = conn.auth || null;
      // QA round 1 — 로그아웃 뒤 host.session() 이 실제 세션을 따르도록(서버 모드: conn.session).
      // 세션이 비면 Menu Guide 등이 세션 없음으로 보고 보호 데이터를 즉시 제거한다.
      if (conn && (typeof conn.session === 'function' || (conn.session && typeof conn.session === 'object'))) {
        host.session = function () {
          var s = null;
          try { s = typeof conn.session === 'function' ? conn.session() : conn.session; } catch (eS) { s = null; }
          if (s && s.userId) return { userId: s.userId, isPermanent: s.isPermanent === true, handle: s.handle || null };
          return { userId: null, isPermanent: false, handle: null };
        };
      }
      host.flags.cardColorSource = 'server';
      host.flags.auth = conn.auth ? { methods: ['email_otp'], logoutScope: 'local', logoutAllScope: 'global' } : null;
      host.version = '5.3';
      // Stage 5.5 — 인증 상태 변경 구독: SIGNED_OUT(이 탭/다른 탭/전체 로그아웃) → 보호 DOM 즉시 제거.
      if (authUnsubscribe) { try { authUnsubscribe(); } catch (eA0) { /* ignore */ } authUnsubscribe = null; }
      if (conn && conn.auth && typeof conn.auth.onChange === 'function') {
        try {
          authUnsubscribe = conn.auth.onChange(function (evt) {
            if (evt === 'SIGNED_OUT') {
              showLoggedOut('signed_out');
            } else if ((evt === 'SIGNED_IN' || evt === 'USER_UPDATED') && state.mode === 'loggedOut' && sessionValid()) {
              hydrate(seed[0] && seed[0].userId).then(function () { if (sessionValid()) show('card', {}); });
            }
          });
        } catch (eA1) { authUnsubscribe = null; }
      }
    }

    var ready = (async function () {
      if (serverFactory) {
        applyServerConn(await serverFactory.connect());
      } else if (!options.skipSeedRelationships) {
        await seedRelationships();
      }
      await hydrate(seed[0].userId);
      await show('card', {});
    })();

    return ready.then(function () {
      return { db: db, host: host, state: state, show: show, getAdapter: getAdapter, seed: seed, gatherings: gatherings, hydrate: hydrate,
               resumeAfterLogout: resumeAfterLogout, sessionValid: sessionValid };
    });
  }

  return { boot: boot, SEED: SEED, GATHERINGS: GATHERINGS };
});
