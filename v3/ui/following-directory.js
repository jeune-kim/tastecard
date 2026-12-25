/* ============================================================
   TasteCard v3 — 명함첩/팔로워 (v3/ui/following-directory.js)
   ------------------------------------------------------------
   Stage 4A.7 FollowingDirectory 의 기능(그룹·검색·정렬·개인 메모·차단·언팔로우·
   팔로워 프로필/공개 관리/제거)을 그대로 유지하고 Stage 4B.3 디자인을 적용.
   · 목록에도 상대의 저장 명함 색을 작은 견본(mini-card)으로 보여 줍니다(내 앱 테마와 독립).
   · 검색 입력 중에는 목록만 다시 그려 포커스가 유지됩니다.
   ============================================================ */
(function (global, factory) {
  var api = factory(global);
  if (typeof module === 'object' && module.exports) module.exports = api;
  else {
    global.TasteCardV3 = global.TasteCardV3 || {};
    global.TasteCardV3.FollowingDirectory = api;
  }
})(typeof window !== 'undefined' ? window : globalThis, function (global) {
  'use strict';

  function mount(root, o) {
    var doc = global.document;
    var dead = false, epoch = 0;
    var tab = o.mode === 'followers' ? 'followers' : 'following';
    var query = '', sort = 'name', filters = [];
    var a = o.adapter;
    root.classList.add('tc3-network');

    var add = function (p, t, s) { var n = doc.createElement(t); if (s != null) n.textContent = s; p.appendChild(n); return n; };
    var btn = function (p, s, f) { return global.TasteCardV3.RequestFlow.button(p, s, f); };
    var name = function (x) { return (x.displayName && (x.displayName.ko || x.displayName.en)) || x.handle; };

    async function all(fn, q) {
      var cursor = null, items = [];
      do {
        var r = await fn(Object.assign({}, q || {}, { cursor: cursor, limit: 20 }));
        items.push.apply(items, r.items);
        cursor = r.nextCursor;
      } while (cursor);
      return items;
    }

    async function refresh() {
      var e = ++epoch;
      root.replaceChildren();
      var live = function () { return !dead && e === epoch; };
      try {
        var pair = await Promise.all([
          all(tab === 'followers' ? a.followers.list : a.following.list),
          a.groups.list()
        ]);
        var entries = pair[0], groups = pair[1];
        if (!live()) return;

        add(root, 'h1', tab === 'following' ? '저장한 명함' : '팔로워');
        var tabs = add(root, 'div');
        tabs.className = 'tabs';
        ['following', 'followers'].forEach(function (t) {
          var b = btn(tabs, t === 'following' ? '팔로잉' : '팔로워', function () {
            tab = t; filters = []; query = ''; refresh();
          });
          b.setAttribute('aria-pressed', String(tab === t));
          b.className = 'chip-btn';
        });

        var controls = add(root, 'section', null);
        controls.className = 'tc3-panel';
        var label = add(controls, 'label', '명함 검색');
        var input = add(label, 'input');
        input.value = query;
        input.setAttribute('aria-label', '명함 검색');
        input.setAttribute('placeholder', '이름 또는 ID');
        var sl = add(controls, 'label', '정렬');
        var select = add(sl, 'select');
        select.setAttribute('aria-label', '정렬');
        [['name', '이름순'], ['added', '최근 추가'], ['recent', '최근 업데이트']].forEach(function (pair) {
          var opt = add(select, 'option', pair[1]);
          opt.value = pair[0];
        });
        select.value = sort;

        var list = add(root, 'section', null);

        var action = async function (b, fn) {
          if (!live() || b.disabled) return;
          b.disabled = true;
          try {
            await fn();
            if (live()) {
              if (tab === 'followers' && b.textContent === '팔로워 제거') o.host.toast('팔로워 제거 완료', 'ok');
              else if (tab === 'following' && b.textContent === '언팔로우') o.host.toast('언팔로우 완료', 'ok');
              else if (b.textContent === '차단') o.host.toast('차단 완료', 'ok');
              else o.host.toast('처리 완료', 'ok');
              await refresh();
            }
          } catch (err) {
            if (live()) { o.host.toast('처리하지 못했습니다.', 'error'); b.disabled = false; }
          }
        };

        if (tab === 'following') {
          var gl = add(controls, 'label', '새 그룹 이름');
          var gi = add(gl, 'input');
          gi.maxLength = 40;
          gi.setAttribute('aria-label', '새 그룹 이름');
          btn(controls, '그룹 만들기', function (ev) { action(ev.currentTarget, function () { return a.groups.create(gi.value); }); });
          groups.forEach(function (group) {
            var wrapper = add(controls, 'div');
            wrapper.className = 'group-row';
            wrapper.setAttribute('data-group', group.name);
            var l = add(wrapper, 'label', null);
            l.className = 'inline';
            var c = add(l, 'input');
            c.type = 'checkbox';
            c.checked = filters.indexOf(group.id) >= 0;
            c.setAttribute('aria-label', group.name + ' 그룹 필터');
            l.appendChild(doc.createTextNode(' ' + group.name));
            c.onchange = function () {
              filters = c.checked ? filters.concat([group.id]) : filters.filter(function (x) { return x !== group.id; });
              draw();
            };
            var rename = add(wrapper, 'input');
            rename.value = group.name;
            rename.setAttribute('aria-label', group.name + ' 그룹 이름');
            btn(wrapper, '이름 변경', function (ev) { action(ev.currentTarget, function () { return a.groups.rename(group.id, rename.value); }); });
            btn(wrapper, '그룹 삭제', function (ev) {
              action(ev.currentTarget, async function () {
                if (await o.host.confirm({ title: '그룹 삭제', text: group.name }) && live()) {
                  await a.groups.remove(group.id);
                  filters = filters.filter(function (x) { return x !== group.id; });
                }
              });
            });
          });
        }

        function draw() {
          list.replaceChildren();
          var rows = global.TasteCardV3.SearchFilter.filter(entries, { query: query, sort: sort, groupIds: tab === 'following' ? filters : [] });
          var count = add(list, 'p', rows.length + '명');
          count.className = 'muted';
          if (!rows.length) {
            add(list, 'p', tab === 'following' ? '아직 등록된 명함이 없습니다.' : '아직 팔로워가 없습니다.');
            if (tab === 'following') btn(list, '사람 검색하기', function () { o.host.navigate('search'); });
          }
          rows.forEach(function (x) {
            var p = add(list, 'article', null);
            p.className = 'tc3-panel';
            p.setAttribute('data-user-id', x.userId);
            add(p, 'h2', name(x));
            add(p, 'p', '@' + x.handle);
            if (tab === 'followers') {
              btn(p, '프로필 보기', function () { o.host.navigate('person', { target: x }); });
              btn(p, '공개 관리', function () { o.host.navigate('permissions', { target: x }); });
              btn(p, '팔로워 제거', function (ev) {
                action(ev.currentTarget, async function () {
                  if (await o.host.confirm({ title: '팔로워 제거', text: name(x) + '님의 명함 접근 권한을 회수합니다.' }) && live()) await a.followers.remove(x.userId);
                });
              });
            } else {
              // 목록에서도 상대의 저장 명함 색을 보여 줍니다(색은 상대 설정값 · 내 앱 테마와 독립).
              var color = global.TasteCardV3.CardView.colorOf(x);
              var mini = add(p, 'span', (x.card && x.card.likes || []).slice(0, 3).join(' · ') || name(x));
              mini.className = 'mini-card';
              mini.setAttribute('data-card-color', color.value);
              mini.style.setProperty('--cb', color.bg);
              mini.style.setProperty('--ci', color.ink);
              btn(p, '명함 보기', function () { o.host.navigate('view', { target: x }); });

              var record = add(p, 'section', null);
              record.className = 'personal-record';
              add(record, 'h3', '나만 보는 개인 기록');
              var l = add(record, 'label', '개인 메모');
              var m = add(l, 'textarea');
              m.value = x.note || '';
              m.maxLength = 500;
              m.setAttribute('aria-label', '개인 메모');
              var choices = groups.map(function (group) {
                var ll = add(record, 'label', null);
                ll.className = 'inline';
                var c = add(ll, 'input');
                c.type = 'checkbox';
                c.checked = x.groups.some(function (y) { return y.id === group.id; });
                c.setAttribute('aria-label', group.name + ' 그룹');
                ll.appendChild(doc.createTextNode(' ' + group.name));
                return [group.id, c];
              });
              var feedback = add(record, 'p', '');
              feedback.setAttribute('role', 'status');
              btn(record, '메모·그룹 저장', async function (ev) {
                var b = ev.currentTarget;
                b.disabled = true;
                feedback.textContent = '저장 중…';
                try {
                  await a.saveNoteWithGroups(x.userId, m.value, choices.filter(function (y) { return y[1].checked; }).map(function (y) { return y[0]; }));
                  x.note = m.value;
                  x.groups = groups.filter(function (g) { return choices.some(function (y) { return y[0] === g.id && y[1].checked; }); });
                  if (live()) feedback.textContent = '개인 메모·그룹 저장 완료';
                } catch (err) {
                  if (live()) feedback.textContent = '저장 실패. 다시 시도해 주세요.';
                } finally { b.disabled = false; }
              });
              btn(p, '차단', function (ev) {
                action(ev.currentTarget, async function () {
                  if (await o.host.confirm({ title: '차단', text: '양방향 명함 및 Archive를 삭제합니다.' }) && live()) await a.blocks.add(x.userId);
                });
              });
              btn(p, '언팔로우', function (ev) {
                action(ev.currentTarget, async function () {
                  if (await o.host.confirm({ title: '언팔로우', text: name(x) + '님의 실시간 업데이트를 중단합니다. 동의된 기본 명함은 Archive에 남습니다.' }) && live()) await a.following.remove(x.userId);
                });
              });
            }
          });
        }

        input.oninput = function () { query = input.value; draw(); };
        select.onchange = function () { sort = select.value; draw(); };
        draw();
      } catch (err) {
        if (live()) add(root, 'p', '목록을 불러오지 못했습니다.');
      }
    }

    refresh();
    return {
      refresh: refresh,
      destroy: function () { dead = true; epoch++; root.replaceChildren(); },
      setViewer: function () { dead = true; epoch++; root.replaceChildren(); }
    };
  }

  return { mount: mount };
});
