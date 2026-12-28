// Shared behaviour: theme toggle, sidebar, the section-in-view marker on the
// rail (adapted from mabc-ws / gahingwoo.com, which run the same shell), and
// the board list's search and filters. Pages are complete without it.

// Chinese in a search, read as the English words of board names: 香橙派5 is
// "orange pi 5", 泰山派 "taishan pi". The table (data/zh-terms.json, from the
// CC-CEDICT dictionary) is fetched the first time a query has Chinese in it.
// zhGroups gives one list of alternatives per word, or null when the query
// has no Chinese or a Chinese part the table does not cover; the searches
// then match the query as typed, as well.
var zhTerms = (function () {
  var terms = null, loading = null, longest = 1;
  var HAN = /[㐀-鿿]/;
  function load(url) {
    if (terms) return Promise.resolve(terms);
    if (!loading) {
      loading = fetch(url).then(function (r) { return r.ok ? r.json() : {}; })
        .catch(function () { return {}; })
        .then(function (t) {
          terms = t;
          Object.keys(t).forEach(function (k) { if (k.length > longest) longest = k.length; });
          return t;
        });
    }
    return loading;
  }
  function groups(q) {
    if (!terms || !HAN.test(q)) return null;
    var out = [], rest = '', i = 0;
    q = q.toLowerCase();
    function flush() { rest.split(/\s+/).filter(Boolean).forEach(function (w) { out.push([w]); }); rest = ''; }
    while (i < q.length) {
      if (!HAN.test(q[i])) { rest += q[i]; i++; continue; }
      flush();
      var hit = null;
      for (var n = Math.min(longest, q.length - i); n > 0 && !hit; n--) {
        if (terms.hasOwnProperty(q.substr(i, n))) hit = q.substr(i, n);
      }
      if (!hit) return null;
      out.push(terms[hit]);
      i += hit.length;
    }
    flush();
    return out.length ? out : null;
  }
  return { load: load, groups: groups, han: function (q) { return HAN.test(q); } };
})();

(function () {
  var root = document.documentElement;
  // The page is PatternFly's app shell, so the thing that scrolls is the main
  // container, not the window. Everything below watches and drives that.
  // What scrolls depends on the width: the shell's main area on a large
  // screen, the document itself below xl, where the browser's own gestures
  // need it. Everything below asks rather than assumes.
  var pageMain = document.querySelector('.pf-v6-c-page__main');
  var appShell = window.matchMedia('(min-width: 75rem)');
  function scroller() { return (appShell.matches && pageMain) ? pageMain : document.scrollingElement; }
  function scrollTop() { return scroller().scrollTop; }
  function viewportTop() { return (appShell.matches && pageMain) ? pageMain.getBoundingClientRect().top : 0; }
  // Scroll does not bubble, so this listens in the capture phase and catches
  // it from whichever element is doing the scrolling.
  function onScroll(fn) { document.addEventListener('scroll', fn, { passive: true, capture: true }); }

  // The same browser feature that carries one page into the next also covers
  // state changes within a page: it snapshots before and after and morphs
  // between them, which is how the sidebar and the theme change without a
  // jump. Where it is missing, or the reader asks for less motion, the change
  // just happens.
  var lessMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
  function withTransition(fn) {
    if (document.startViewTransition && !lessMotion.matches) document.startViewTransition(fn);
    else fn();
  }

  // Where an external link opens. In the content these are citations: the
  // reader's task stays on this page and they come back for the next one, so
  // those open in a new tab. In the sidebar they are navigation, where
  // leaving is the intent, so those are left alone. Either way the glyph
  // added in site.css says the link goes elsewhere.
  Array.prototype.forEach.call(
    document.querySelectorAll('.pf-v6-c-page__main a[href^="http"]'),
    function (a) {
      if (a.host === location.host) return;
      a.target = '_blank';
      a.rel = a.rel ? a.rel + ' noopener' : 'noopener';
    }
  );

  // Theme. PatternFly 6 switches to dark with a class on <html>; the inline
  // script in each page's <head> applies the saved choice before first paint.
  var toggle = document.getElementById('theme-toggle');
  if (toggle) {
    toggle.addEventListener('click', function () {
      withTransition(function () {
        var dark = root.classList.toggle('pf-v6-theme-dark');
        try { localStorage.setItem('theme', dark ? 'dark' : 'light'); } catch (e) {}
      });
    });
  }

  // Print (and the CV PDF, which is printed by headless Chrome) is always the
  // light theme: drop the dark class while printing and put it back after.
  var wasDark = false;
  window.addEventListener('beforeprint', function () {
    wasDark = root.classList.contains('pf-v6-theme-dark');
    root.classList.remove('pf-v6-theme-dark');
  });
  window.addEventListener('afterprint', function () {
    if (wasDark) root.classList.add('pf-v6-theme-dark');
  });

  // Sidebar. PatternFly shows it from xl and hides it below; the hamburger
  // slides it in and out. A choice inside it closes it on small screens.
  var sidebar = document.getElementById('site-sidebar');
  var navToggle = document.getElementById('nav-toggle');
  var wide = window.matchMedia('(min-width: 75rem)');
  var backdrop = document.getElementById('site-backdrop');
  var masthead = document.querySelector('.pf-v6-c-masthead');
  // Below xl the panel is pinned under the masthead, whose height the CSS
  // cannot know on its own.
  function syncMastheadHeight() {
    if (masthead) document.documentElement.style.setProperty('--masthead-h', masthead.offsetHeight + 'px');
  }
  syncMastheadHeight();
  window.addEventListener('resize', syncMastheadHeight, { passive: true });

  function setSidebar(open) {
    sidebar.classList.toggle('pf-m-expanded', open);
    // pf-m-collapsed takes the sidebar's width to zero, which is how the wide
    // layout gives the space back to the content. Below xl the panel lies
    // over the content and hides itself by sliding out, so applying it there
    // would cut that slide short.
    sidebar.classList.toggle('pf-m-collapsed', !open && wide.matches);
    navToggle.setAttribute('aria-expanded', open ? 'true' : 'false');
    if (backdrop) {
      if (open && !wide.matches) { backdrop.hidden = false; requestAnimationFrame(function () { backdrop.classList.add('is-on'); }); }
      else {
        backdrop.classList.remove('is-on');
        if (backdrop.hidden === false) window.setTimeout(function () { if (!backdrop.classList.contains('is-on')) backdrop.hidden = true; }, 250);
      }
    }
  }
  if (sidebar && navToggle) {
    setSidebar(wide.matches);
    wide.addEventListener('change', function (e) { setSidebar(e.matches); });
    navToggle.addEventListener('click', function () {
      // From xl the sidebar is a column of the page grid, so collapsing it
      // resizes the content beside it; below xl PatternFly slides it in over
      // the content itself and needs no help.
      var open = !sidebar.classList.contains('pf-m-expanded');
      if (wide.matches) withTransition(function () { setSidebar(open); });
      else setSidebar(open);
    });
    sidebar.addEventListener('click', function (e) { if (e.target.closest('a') && !wide.matches) setSidebar(false); });
    document.addEventListener('keydown', function (e) { if (e.key === 'Escape' && !wide.matches) setSidebar(false); });
    // A tap beside the panel closes it. The backdrop catches most of these;
    // this also covers anything it does not, and makes the tap dismiss only,
    // rather than also following a link it landed on.
    // Opening the panel pushes a history entry, so the system back gesture
    // closes it instead of leaving the page. Closing it any other way pops
    // that entry again.
    var pushed = false;
    var baseSetSidebar = setSidebar;
    setSidebar = function (open, fromHistory) {
      baseSetSidebar(open);
      if (wide.matches) return;
      if (open && !pushed) { pushed = true; try { history.pushState({ sidebar: true }, ''); } catch (e) { pushed = false; } }
      else if (!open && pushed && !fromHistory) { pushed = false; try { history.back(); } catch (e) {} }
      else if (!open) { pushed = false; }
    };
    window.addEventListener('popstate', function () {
      if (!wide.matches && sidebar.classList.contains('pf-m-expanded')) { pushed = false; setSidebar(false, true); }
    });

    document.addEventListener('click', function (e) {
      if (wide.matches || !sidebar.classList.contains('pf-m-expanded')) return;
      if (sidebar.contains(e.target) || e.target.closest('.pf-v6-c-masthead__toggle')) return;
      e.preventDefault();
      e.stopPropagation();
      setSidebar(false);
    }, true);
  }

  // Expandable nav groups (one per SoC vendor): PatternFly's markup, toggled
  // here. Without script the group holding the page is rendered open.
  Array.prototype.forEach.call(document.querySelectorAll('.pf-v6-c-nav__item.pf-m-expandable > .pf-v6-c-nav__link'), function (btn) {
    btn.addEventListener('click', function () {
      var item = btn.parentElement, sub = item.querySelector('.pf-v6-c-nav__subnav');
      var open = !item.classList.contains('pf-m-expanded');
      item.classList.toggle('pf-m-expanded', open);
      btn.setAttribute('aria-expanded', open ? 'true' : 'false');
      if (sub) sub.hidden = !open;
    });
  });

  // On this page: the toggle below xl, and the section in view lit on the rail.
  var jumpNav = document.getElementById('jump-nav');
  var jumpToggle = document.getElementById('jump-toggle');
  if (jumpNav && jumpToggle) {
    jumpToggle.addEventListener('click', function () {
      var open = jumpNav.classList.toggle('pf-m-expanded');
      jumpToggle.setAttribute('aria-expanded', open ? 'true' : 'false');
    });
    jumpNav.addEventListener('click', function (e) {
      if (e.target.closest('a') && !wide.matches) {
        jumpNav.classList.remove('pf-m-expanded');
        jumpToggle.setAttribute('aria-expanded', 'false');
      }
    });
  }

  // PatternFly's jump links spy on a scroll container only when one is named:
  // "Not passing a scrollableRef or scrollableSelector disables spying." The
  // stacked pages name one; the overview lays its cards out in a grid, where
  // two sections sit side by side and there is no one section the reader is
  // in, so it names none and the list is links alone.
  var jumpList = document.getElementById('jump-list');
  var spyTarget = jumpNav && jumpNav.dataset.scrollable ? document.querySelector(jumpNav.dataset.scrollable) : null;
  if (jumpList && spyTarget) {
    var items = Array.prototype.slice.call(jumpList.querySelectorAll('.pf-v6-c-jump-links__item'));
    var targets = items.map(function (li) { return document.getElementById(li.querySelector('a').getAttribute('href').slice(1)); });

    // One marker that slides, in place of the border the component draws on
    // each item; see .rail-marker in site.css.
    var marker = document.createElement('span');
    marker.className = 'rail-marker';
    marker.setAttribute('aria-hidden', 'true');
    jumpList.appendChild(marker);
    jumpNav.classList.add('has-rail-marker');
    function placeMarker(li) {
      if (!li) { marker.classList.remove('is-on'); return; }
      var link = li.querySelector('.pf-v6-c-jump-links__link');
      marker.style.height = link.offsetHeight + 'px';
      marker.style.transform = 'translateY(' + link.offsetTop + 'px)';
      marker.classList.add('is-on');
    }
    var spyTicking = false;
    // a click lights its item at once and holds it while the page scrolls
    // there, instead of the spy walking through every section on the way
    var pinned = -1, pinnedUntil = 0;
    jumpList.addEventListener('click', function (ev) {
      var li = ev.target.closest('.pf-v6-c-jump-links__item');
      if (!li) return;
      pinned = items.indexOf(li); pinnedUntil = Date.now() + 1200;
      spy();
    });
    function spy() {
      spyTicking = false;
      if (pinned >= 0 && Date.now() < pinnedUntil) {
        items.forEach(function (li, i) {
          li.classList.toggle('pf-m-current', i === pinned);
          if (i === pinned) li.setAttribute('aria-current', 'location'); else li.removeAttribute('aria-current');
        });
        placeMarker(items[pinned]);
        keepInView(items[pinned]);
        return;
      }
      var mark = viewportTop() + 96, current = -1;
      for (var i = 0; i < targets.length; i++) {
        if (targets[i] && targets[i].getBoundingClientRect().top <= mark) current = i;
      }
      var sc = scroller();
      if (sc.scrollTop + sc.clientHeight >= sc.scrollHeight - 4) current = targets.length - 1;
      if (current < 0) current = 0;
      items.forEach(function (li, i) {
        li.classList.toggle('pf-m-current', i === current);
        if (i === current) li.setAttribute('aria-current', 'location'); else li.removeAttribute('aria-current');
      });
      placeMarker(items[current]);
      keepInView(items[current]);
    }
    // A rail longer than the screen (Kernel releases lists every version)
    // scrolls itself so the current item stays in sight. Only the rail
    // moves: scrollIntoView would scroll the page as well.
    var rail = jumpList.closest('.page-rail');
    var lastKept = null;
    function keepInView(li) {
      if (!rail || !li || li === lastKept || rail.scrollHeight <= rail.clientHeight) return;
      lastKept = li;
      var top = li.getBoundingClientRect().top - rail.getBoundingClientRect().top + rail.scrollTop, pad = 32;
      var y = top < rail.scrollTop + pad ? top - pad
            : top + li.offsetHeight > rail.scrollTop + rail.clientHeight - pad ? top + li.offsetHeight - rail.clientHeight + pad
            : null;
      var still = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      if (y !== null) rail.scrollTo({ top: Math.max(0, y), behavior: still ? 'auto' : 'smooth' });
    }
    onScroll(function () {
      if (!spyTicking) { spyTicking = true; window.requestAnimationFrame(spy); }
    });
    window.addEventListener('resize', spy, { passive: true });
    spy();
  }

  // Board list: search and filters work on the rows already in the page, so
  // the table is complete without script and this only hides rows. What is
  // applied is written out under the toolbar as PatternFly filter labels, one
  // group per category, each removable, with "Clear all filters" after them.
  var table = document.getElementById('board-table');
  if (table) {
    var rows = Array.prototype.slice.call(table.tBodies[0].rows);
    var q = document.getElementById('board-search');
    var selects = Array.prototype.slice.call(document.querySelectorAll('.filter-select[data-filter]'));
    var count = document.getElementById('result-count');
    var empty = document.getElementById('board-empty');
    var active = document.getElementById('active-filters');
    var labels = document.getElementById('filter-labels');
    var clearAll = document.getElementById('clear-filters');
    var total = rows.length;
    var closeIcon = '<svg class="pf-v6-svg" viewBox="0 0 352 512" fill="currentColor" aria-hidden="true" role="img" width="1em" height="1em"><path d="M242.72 256l100.07-100.07c12.28-12.28 12.28-32.19 0-44.48l-22.24-22.24c-12.28-12.28-32.19-12.28-44.48 0L176 189.28 75.93 89.21c-12.28-12.28-32.19-12.28-44.48 0L9.21 111.45c-12.28 12.28-12.28 32.19 0 44.48L109.28 256 9.21 356.07c-12.28 12.28-12.28 32.19 0 44.48l22.24 22.24c12.28 12.28 32.2 12.28 44.48 0L176 322.72l100.07 100.07c12.28 12.28 32.2 12.28 44.48 0l22.24-22.24c12.28-12.28 12.28-32.19 0-44.48L242.72 256z"/></svg>';

    function el(tag, cls, text) {
      var n = document.createElement(tag);
      if (cls) n.className = cls;
      if (text != null) n.textContent = text;
      return n;
    }
    // One category group: <category name> [value x] [value x] ...
    function group(category, values) {
      var g = el('div', 'pf-v6-c-label-group pf-m-category');
      var main = el('div', 'pf-v6-c-label-group__main');
      var id = 'lg-' + Math.random().toString(36).slice(2, 8);
      var name = el('span', 'pf-v6-c-label-group__label', category);
      name.id = id;
      name.setAttribute('aria-hidden', 'true');
      var list = el('ul', 'pf-v6-c-label-group__list');
      list.setAttribute('role', 'list');
      list.setAttribute('aria-labelledby', id);
      values.forEach(function (v) {
        var item = el('li', 'pf-v6-c-label-group__list-item');
        var label = el('span', 'pf-v6-c-label');
        var content = el('span', 'pf-v6-c-label__content');
        content.appendChild(el('span', 'pf-v6-c-label__text', v.text));
        var actions = el('span', 'pf-v6-c-label__actions');
        var btn = el('button', 'pf-v6-c-button pf-m-plain pf-m-no-padding');
        btn.type = 'button';
        btn.setAttribute('aria-label', labels.dataset.remove + ': ' + category + ' ' + v.text);
        var icon = el('span', 'pf-v6-c-button__icon');
        icon.innerHTML = closeIcon;   // a constant, not page data
        btn.appendChild(icon);
        btn.addEventListener('click', v.remove);
        actions.appendChild(btn);
        label.appendChild(content);
        label.appendChild(actions);
        item.appendChild(label);
        list.appendChild(item);
      });
      main.appendChild(name);
      main.appendChild(list);
      g.appendChild(main);
      return g;
    }
    function checked(f) {
      return Array.prototype.filter.call(f.querySelectorAll('input[type=checkbox]'), function (c) { return c.checked; });
    }

    // a link may bring a choice along: #source=bad (the Method page's does)
    location.hash.slice(1).split('&').forEach(function (kv) {
      var p = kv.split('=');
      selects.forEach(function (f) {
        if (p[1] && f.dataset.filter === p[0]) f.querySelectorAll('input[type=checkbox]').forEach(function (c) { if (c.value === p[1]) c.checked = true; });
      });
    });

    var applied = false;   // applied once more when the Chinese table arrives
    function apply() {
      var words = (q.value || '').toLowerCase().split(/\s+/).filter(Boolean);
      var shown = 0;
      var sel = selects.map(function (f) {
        var boxes = checked(f);
        var n = f.querySelector('.pf-v6-c-menu-toggle__count');
        n.hidden = !boxes.length;
        n.firstChild.textContent = boxes.length;
        return { key: f.dataset.filter, boxes: boxes, values: boxes.map(function (c) { return c.value; }) };
      });
      if (zhTerms.han(q.value)) zhTerms.load(q.dataset.terms).then(function () { if (!applied) { applied = true; apply(); } });
      var zh = zhTerms.groups(q.value);
      rows.forEach(function (tr) {
        var hay = tr.dataset.search;
        var ok = words.every(function (w) { return hay.indexOf(w) !== -1; }) ||
          (zh !== null && zh.every(function (alts) { return alts.some(function (w) { return hay.indexOf(w) !== -1; }); }));
        // any of the chosen values within a filter, every filter across
        sel.forEach(function (f) { if (ok && f.values.length && f.values.indexOf(tr.dataset[f.key]) === -1) ok = false; });
        tr.hidden = !ok;
        if (ok) shown++;
      });
      count.textContent = shown === total ? count.dataset.all.replace('{n}', total)
                                          : count.dataset.some.replace('{n}', shown).replace('{total}', total);
      empty.hidden = shown !== 0;
      table.hidden = shown === 0;

      labels.textContent = '';
      var any = false;
      if (q.value.trim()) {
        any = true;
        labels.appendChild(group(q.dataset.category, [{ text: q.value.trim(), remove: function () { q.value = ''; apply(); q.focus(); } }]));
      }
      selects.forEach(function (f, i) {
        if (!sel[i].boxes.length) return;
        any = true;
        labels.appendChild(group(f.dataset.category, sel[i].boxes.map(function (c) {
          return { text: c.dataset.text, remove: function () { c.checked = false; apply(); f.querySelector('.pf-v6-c-menu-toggle').focus(); } };
        })));
      });
      active.hidden = !any;
    }
    // Sorting: PatternFly's sortable headers, and the Sort select that stands
    // in for them on a phone. Ties fall back to the board name.
    var heads = Array.prototype.slice.call(table.querySelectorAll('th[data-sort]'));
    var sortSelect = document.getElementById('board-sort');
    var numeric = { state: 1, since: 1, described: 1, armbian: 1, openwrt: 1 };
    var sortKey = 'name', sortDir = 'asc';
    function sortRows(key, dir) {
      sortKey = key; sortDir = dir;
      var sign = dir === 'desc' ? -1 : 1;
      rows.sort(function (a, b) {
        var x = a.dataset['k' + key[0].toUpperCase() + key.slice(1)];
        var y = b.dataset['k' + key[0].toUpperCase() + key.slice(1)];
        var c = numeric[key] ? (parseFloat(x) - parseFloat(y)) : x.localeCompare(y);
        if (c === 0) return a.dataset.kName.localeCompare(b.dataset.kName);
        return sign * c;
      });
      var body = table.tBodies[0];
      rows.forEach(function (tr) { body.appendChild(tr); });
      heads.forEach(function (th) {
        var on = th.dataset.sort === key;
        th.classList.toggle('pf-m-selected', on);
        th.setAttribute('aria-sort', on ? (dir === 'desc' ? 'descending' : 'ascending') : 'none');
      });
      if (sortSelect) {
        var v = key + ':' + dir;
        if (Array.prototype.some.call(sortSelect.options, function (o) { return o.value === v; })) sortSelect.value = v;
      }
    }
    heads.forEach(function (th) {
      th.querySelector('button').addEventListener('click', function () {
        var key = th.dataset.sort;
        sortRows(key, key === sortKey && sortDir === 'asc' ? 'desc' : 'asc');
      });
    });
    if (sortSelect) sortSelect.addEventListener('change', function () {
      var p = sortSelect.value.split(':');
      sortRows(p[0], p[1]);
    });

    q.addEventListener('input', apply);
    // each filter's menu: opens under its toggle, stays open while boxes are
    // ticked, closes on a click elsewhere, Escape, or Tab out of it
    function close(f, focus) {
      var b = f.querySelector('.pf-v6-c-menu-toggle');
      if (b.getAttribute('aria-expanded') !== 'true') return;
      b.setAttribute('aria-expanded', 'false');
      b.classList.remove('pf-m-expanded');
      f.querySelector('.filter-menu').hidden = true;
      if (focus) b.focus();
    }
    selects.forEach(function (f) {
      var b = f.querySelector('.pf-v6-c-menu-toggle'), m = f.querySelector('.filter-menu');
      b.addEventListener('click', function () {
        var open = b.getAttribute('aria-expanded') !== 'true';
        selects.forEach(function (o) { if (o !== f) close(o); });
        b.setAttribute('aria-expanded', open ? 'true' : 'false');
        b.classList.toggle('pf-m-expanded', open);
        m.hidden = !open;
        if (open) {
          // a menu that would run past the card's right edge (the card scrolls,
          // so it would be cut off) opens leftward from the toggle's right edge
          m.classList.remove('pf-m-align-right');
          var card = f.closest('.pf-v6-c-card');
          if (card && m.getBoundingClientRect().right > card.getBoundingClientRect().right) m.classList.add('pf-m-align-right');
          var c = m.querySelector('input'); if (c) c.focus({ preventScroll: true });
        }
      });
      m.addEventListener('change', apply);
      f.addEventListener('keydown', function (ev) {
        if (ev.key === 'Escape') close(f, true);
        if (ev.key === 'ArrowDown' || ev.key === 'ArrowUp') {
          var boxes = Array.prototype.slice.call(m.querySelectorAll('input')), i = boxes.indexOf(document.activeElement);
          if (i !== -1) { ev.preventDefault(); boxes[Math.max(0, Math.min(boxes.length - 1, i + (ev.key === 'ArrowDown' ? 1 : -1)))].focus(); }
        }
      });
      // Tab out of the menu closes it. A click on an item's text moves focus to
      // the page's scroll container (an ancestor), which is not leaving: the
      // label's click still has to land on the item
      f.addEventListener('focusout', function (ev) {
        var to = ev.relatedTarget;
        if (to && !f.contains(to) && !to.contains(f)) close(f);
      });
      m.addEventListener('mousedown', function (ev) { if (ev.target.tagName !== 'INPUT') ev.preventDefault(); });
    });
    document.addEventListener('click', function (ev) {
      selects.forEach(function (f) { if (!f.contains(ev.target)) close(f); });
    });
    clearAll.addEventListener('click', function () {
      q.value = '';
      selects.forEach(function (f) { checked(f).forEach(function (c) { c.checked = false; }); });
      apply();
      q.focus();
    });
    apply();
  }

  // About this site and back to top: ported from gahingwoo.com.
  // About this site, opened from the footer. The accessibility guidance for a
  // modal dialog asks for four things beyond showing the box: focus moves
  // inside, Tab stays inside, Escape closes, and whatever opened it gets focus
  // back. Everything that is not the dialog is switched off with inert while it
  // is open, so a screen reader cannot wander into the page behind it; where
  // inert is missing, aria-hidden still hides the background and the Tab
  // handler keeps the keyboard in.
  var about = document.getElementById('about-page');
  var aboutOpen = document.getElementById('about-page-open');
  if (about && aboutOpen) {
    var opener = null;
    var siblings = Array.prototype.filter.call(document.body.children, function (el) {
      return el !== about && el.tagName !== 'SCRIPT';
    });
    var background = function (off) {
      siblings.forEach(function (el) {
        if ('inert' in HTMLElement.prototype) el.inert = off;
        if (off) el.setAttribute('aria-hidden', 'true');
        else el.removeAttribute('aria-hidden');
      });
    };
    var focusable = function () {
      return Array.prototype.filter.call(
        about.querySelectorAll('a[href], button:not([disabled])'),
        function (el) { return el.offsetParent !== null; });
    };
    // It fades, as the drawer's backdrop does. [hidden] comes off and the
    // dialog is laid out at no opacity before the class that fades it in goes
    // on; going, the class comes off first and [hidden] goes back only once
    // the fade has run. Toggling [hidden] alone snapped it open and shut.
    var closeAbout = function () {
      if (!about.classList.contains('is-open')) return;
      about.classList.remove('is-open');
      window.setTimeout(function () {
        if (!about.classList.contains('is-open')) about.hidden = true;
      }, 250);
      background(false);
      if (opener && opener.focus) opener.focus();
      opener = null;
    };
    aboutOpen.addEventListener('click', function () {
      opener = aboutOpen;
      about.hidden = false;
      void about.offsetHeight;
      about.classList.add('is-open');
      background(true);
      var first = focusable()[0];
      if (first) first.focus();
    });
    // A click on the backdrop itself, not on the box sitting on top of it.
    about.addEventListener('click', function (e) { if (e.target === about) closeAbout(); });
    Array.prototype.forEach.call(about.querySelectorAll('[data-dialog-close]'), function (b) {
      b.addEventListener('click', closeAbout);
    });
    document.addEventListener('keydown', function (e) {
      if (!about.classList.contains('is-open')) return;
      if (e.key === 'Escape') { closeAbout(); return; }
      if (e.key !== 'Tab') return;
      var items = focusable();
      if (!items.length) return;
      var first = items[0], last = items[items.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    });
  }

  // Back to top.
  var totop = document.getElementById('back-to-top');
  if (totop) {
    var ticking = false;
    // Shown once the reader is well down a page that is long enough for the
    // trip back to be worth a button: two screens or more.
    function sync() {
      ticking = false;
      var sc = scroller();
      var longEnough = sc.scrollHeight > sc.clientHeight * 2;
      totop.classList.toggle('pf-m-hidden', !longEnough || sc.scrollTop < 600);
    }
    onScroll(function () {
      if (!ticking) { ticking = true; window.requestAnimationFrame(sync); }
    });
    sync();
    totop.querySelector('a').addEventListener('click', function (e) {
      e.preventDefault();
      var reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      scroller().scrollTo({ top: 0, behavior: reduce ? 'auto' : 'smooth' });
    });
  }
})();

// Find a board: a PatternFly wizard over data/boards.json. The answers live in
// the address (#kernel=..&armbian=..&need=..&soc=..&step=..) so a result can
// be shared; nothing is sent anywhere.
(function () {
  var root = document.getElementById('finder');
  if (!root) return;
  var steps = Array.prototype.map.call(root.querySelectorAll('.finder-step'), function (el) { return el.dataset.step; });
  var navs = Array.prototype.slice.call(root.querySelectorAll('.pf-v6-c-wizard__nav-link'));
  var next = document.getElementById('finder-next'), back = document.getElementById('finder-back');
  var needMap = JSON.parse(root.dataset.needs), tx = JSON.parse(root.dataset.t);
  var data = null, current = 0;
  var toggle = document.getElementById('finder-toggle'), navEl = document.getElementById('finder-nav');
  var ORDER = ['edge', 'current', 'vendor', 'legacy'];
  function byBranch(a, b) { var x = ORDER.indexOf(a), y = ORDER.indexOf(b); return (x < 0 ? 9 : x) - (y < 0 ? 9 : y) || a.localeCompare(b); }
  // Below md PatternFly folds the step list into a toggle naming the step.
  toggle.addEventListener('click', function () {
    var open = !navEl.classList.contains('pf-m-expanded');
    navEl.classList.toggle('pf-m-expanded', open);
    toggle.setAttribute('aria-expanded', open ? 'true' : 'false');
  });

  function vals(name) {
    return Array.prototype.filter.call(root.querySelectorAll('input[name="' + name + '"]'), function (i) { return i.checked; })
      .map(function (i) { return i.value; });
  }
  function state() {
    return { kernel: vals('kernel')[0] || 'mainline', armbian: vals('armbian')[0] || 'any', need: vals('need'), soc: vals('soc') };
  }
  function save() {
    var s = state(), parts = ['kernel=' + s.kernel, 'armbian=' + s.armbian, 'step=' + steps[current]];
    if (s.need.length) parts.push('need=' + s.need.join(','));
    if (s.soc.length) parts.push('soc=' + s.soc.join(','));
    try { history.replaceState(null, '', '#' + parts.join('&')); } catch (e) {}
  }
  function load() {
    var h = {};
    location.hash.slice(1).split('&').forEach(function (kv) { var p = kv.split('='); if (p[0]) h[p[0]] = decodeURIComponent(p[1] || ''); });
    ['kernel', 'armbian'].forEach(function (n) {
      if (h[n]) Array.prototype.forEach.call(root.querySelectorAll('input[name="' + n + '"]'), function (i) { i.checked = i.value === h[n]; });
    });
    ['need', 'soc'].forEach(function (n) {
      var want = (h[n] || '').split(',');
      Array.prototype.forEach.call(root.querySelectorAll('input[name="' + n + '"]'), function (i) { i.checked = want.indexOf(i.value) !== -1; });
    });
    var i = steps.indexOf(h.step);
    return i < 0 ? 0 : i;
  }

  function levels(features) {
    var o = {}; Object.keys(features).forEach(function (k) { o[k] = features[k].level; }); return o;
  }

  function matches() {
    var s = state(), out = [];
    data.boards.forEach(function (b) {
      if (s.soc.length && s.soc.indexOf(b.soc_family) === -1) return;
      var branches = {};
      b.armbian.forEach(function (a) { Object.keys(a.branches).forEach(function (k) { branches[k] = 1; }); });
      if (s.armbian === 'yes' && !b.armbian.length) return;
      if (s.armbian === 'mainline' && !(branches.current || branches.edge)) return;
      // The trees the features are checked on: mainline's, or, once an
      // Armbian kernel is asked for, each allowed Armbian branch's own (its
      // device tree, judged with the drivers that kernel builds).
      var trees = [];
      if (s.armbian === 'any') trees.push({ name: '', feats: levels(b.features) });
      else b.armbian.forEach(function (a) {
        Object.keys(a.branches).forEach(function (br) {
          var v = a.branches[br];
          if (!v.features || (s.armbian === 'mainline' && br !== 'edge' && br !== 'current')) return;
          trees.push({ name: br, feats: v.features });
        });
      });
      var fit = trees.filter(function (tr) {
        return s.need.every(function (n) { return (needMap[n] || []).some(function (id) { return tr.feats[id] === 'described'; }); });
      });
      if (!fit.length && (s.need.length || s.armbian === 'any')) return;
      var best = null;
      fit.forEach(function (tr) {
        var fs = Object.keys(tr.feats).map(function (k) { return tr.feats[k]; });
        var d = fs.filter(function (l) { return l === 'described'; }).length;
        if (!best || d > best.described) best = { name: tr.name, described: d, relevant: fs.filter(function (l) { return l && l !== 'absent'; }).length };
      });
      if (!best) {  // an Armbian branch exists but ships no tree to check, and nothing was asked of it
        var fs0 = levels(b.features);
        best = { name: '', described: Object.keys(fs0).filter(function (k) { return fs0[k] === 'described'; }).length,
                 relevant: Object.keys(fs0).filter(function (k) { return fs0[k] !== 'absent'; }).length };
      }
      out.push({ b: b, described: best.described, relevant: best.relevant, on: best.name,
                 fitting: fit.map(function (tr) { return tr.name; }).filter(Boolean), branches: Object.keys(branches).sort(byBranch) });
    });
    if (s.kernel === 'any' && !s.need.length && !s.soc.length && s.armbian !== 'mainline') {
      data.armbian_only.forEach(function (a) { out.push({ only: a, described: -1, branches: Object.keys(a.branches).sort(byBranch) }); });
    }
    out.sort(function (x, y) {
      return (y.described - x.described) || ((x.b ? x.b.model : x.only.name) || '').localeCompare((y.b ? y.b.model : y.only.name) || '');
    });
    return out;
  }

  function showResults() {
    var list = document.getElementById('finder-results'), count = document.getElementById('finder-count');
    list.textContent = '';
    var rows = matches();
    count.textContent = rows.length ? count.dataset.some.replace('{n}', rows.length) : count.dataset.none;
    rows.forEach(function (r) {
      var li = document.createElement('li'), a = document.createElement('a'), meta = document.createElement('span');
      meta.className = 'meta';
      if (r.b) {
        a.href = root.dataset.boards + encodeURIComponent(r.b.id) + '/';
        a.textContent = r.b.model || r.b.id;
        // which tree the count is from: mainline, or the Armbian branch that fits
        var on = r.on ? tx.on.replace('{b}', r.on) + ' ' : '';
        meta.textContent = r.b.soc + ', ' + on + tx.desc.replace('{a}', r.described).replace('{b}', r.relevant)
          + ', ' + (r.branches.length ? tx.arm.replace('{b}', r.branches.join(', ')) : tx.noarm);
      } else {
        a.href = root.dataset.alone + encodeURIComponent(r.only.id) + '/';
        a.textContent = r.only.name || r.only.id;
        meta.textContent = tx.armonly + ', ' + tx.arm.replace('{b}', r.branches.join(', '));
      }
      li.appendChild(a); li.appendChild(meta); list.appendChild(li);
    });
  }

  function go(i, user) {
    var was = current;
    current = Math.max(0, Math.min(steps.length - 1, i));
    var q = document.getElementById('finder-needs-q');
    if (q) q.textContent = state().armbian === 'any' ? q.dataset.mainline : q.dataset.armbian;
    Array.prototype.forEach.call(root.querySelectorAll('.finder-step'), function (el, j) { el.hidden = j !== current; });
    navs.forEach(function (n, j) {
      n.classList.toggle('pf-m-current', j === current);
      if (j === current) n.setAttribute('aria-current', 'step'); else n.removeAttribute('aria-current');
    });
    back.disabled = current === 0;
    document.getElementById('finder-toggle-num').textContent = String(current + 1);
    document.getElementById('finder-toggle-title').textContent = navs[current].textContent.trim();
    navEl.classList.remove('pf-m-expanded');
    toggle.setAttribute('aria-expanded', 'false');
    next.hidden = current === steps.length - 1;
    if (steps[current] === 'result') {
      if (data) showResults();
      else fetch(root.dataset.src).then(function (r) { return r.json(); }).then(function (d) { data = d; showResults(); });
    }
    save();
    // From the bottom of a long step (the SoC list) the next one would open
    // with its top out of sight: bring the wizard's top back into view.
    if (user && current !== was && root.getBoundingClientRect().top < 0) {
      root.scrollIntoView({ block: 'start', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
    }
  }

  navs.forEach(function (n, j) { n.addEventListener('click', function () { go(j, true); }); });
  next.addEventListener('click', function () { go(current + 1, true); });
  back.addEventListener('click', function () { go(current - 1, true); });
  document.getElementById('finder-restart').addEventListener('click', function () {
    Array.prototype.forEach.call(root.querySelectorAll('input[type=checkbox]'), function (i) { i.checked = false; });
    root.querySelector('input[name=kernel][value=mainline]').checked = true;
    root.querySelector('input[name=armbian][value=any]').checked = true;
    syncMakers();
    go(0);
  });
  // A maker's box ticks or clears all its SoCs; it shows whether all, some
  // or none of them are ticked (before save, so the link has the SoCs)
  function syncMakers() {
    Array.prototype.forEach.call(root.querySelectorAll('.finder-group'), function (g) {
      var boxes = g.querySelectorAll('input[name="soc"]'), all = g.querySelector('.finder-all');
      var n = Array.prototype.filter.call(boxes, function (b) { return b.checked; }).length;
      all.checked = n === boxes.length;
      all.indeterminate = n > 0 && n < boxes.length;
    });
  }
  root.addEventListener('change', function (e) {
    if (e.target.classList.contains('finder-all')) {
      Array.prototype.forEach.call(e.target.closest('.finder-group').querySelectorAll('input[name="soc"]'),
        function (b) { b.checked = e.target.checked; });
    }
    syncMakers();
  });
  root.addEventListener('change', save);
  go(load());
  syncMakers();
  // a search result for a need, followed from this page, changes only the hash
  window.addEventListener('hashchange', function () { go(load()); syncMakers(); });
})();

// Mainline and Armbian: show only the rows where a branch differs.
(function () {
  var box = document.getElementById('vs-only-diff'), table = document.getElementById('vs-table');
  if (!box || !table) return;
  function apply() { table.classList.toggle('only-diff', box.checked); }
  box.addEventListener('change', apply);
  apply();  // a checked box the browser restored on reload
})();

/* ---- source switch (mainline / Armbian branches) on SoC pages ------------------ */
(function () {
  document.querySelectorAll('.view-switch').forEach(function (box) {
    var key = 'view:' + box.getAttribute('data-views');
    function show(v) {
      var btn = box.querySelector('[data-view="' + v + '"]');
      if (!btn) return;
      box.querySelectorAll('[data-view]').forEach(function (b) {
        var on = b === btn; b.classList.toggle('pf-m-selected', on); b.setAttribute('aria-pressed', on ? 'true' : 'false');
      });
      box.querySelectorAll('.view-panel').forEach(function (p) { p.hidden = p.getAttribute('data-panel') !== v; });
    }
    box.addEventListener('click', function (ev) {
      var b = ev.target.closest('[data-view]'); if (!b) return;
      show(b.getAttribute('data-view'));
      try { localStorage.setItem(key, b.getAttribute('data-view')); } catch (e) {}
    });
    try { var saved = localStorage.getItem(key); if (saved) show(saved); } catch (e) {}
  });
})();

/* ---- display language dialog ---------------------------------------------------- */
// The masthead button is a link to this page in the other language, so it
// works without script; with script it opens Cockpit's display language
// dialog: pick a language from the menu, then Select.
(function () {
  var dlg = document.getElementById('lang-dialog');
  var open = document.getElementById('lang-open');
  if (!dlg || !open) return;
  var items = Array.prototype.slice.call(dlg.querySelectorAll('.pf-v6-c-menu__item'));
  var chosen = null, opener = null;
  var siblings = Array.prototype.filter.call(document.body.children, function (el) {
    return el !== dlg && el.tagName !== 'SCRIPT';
  });
  function background(off) {
    siblings.forEach(function (el) {
      if ('inert' in HTMLElement.prototype) el.inert = off;
      if (off) el.setAttribute('aria-hidden', 'true'); else el.removeAttribute('aria-hidden');
    });
  }
  function pick(item) {
    chosen = item;
    items.forEach(function (b) {
      var on = b === item;
      b.classList.toggle('pf-m-selected', on);
      b.setAttribute('aria-selected', on ? 'true' : 'false');
    });
  }
  function focusable() {
    return Array.prototype.filter.call(dlg.querySelectorAll('button:not([disabled])'),
      function (el) { return el.offsetParent !== null; });
  }
  function close() {
    if (!dlg.classList.contains('is-open')) return;
    dlg.classList.remove('is-open');
    window.setTimeout(function () { if (!dlg.classList.contains('is-open')) dlg.hidden = true; }, 250);
    background(false);
    if (opener && opener.focus) opener.focus();
  }
  open.addEventListener('click', function (ev) {
    ev.preventDefault();
    opener = open;
    pick(dlg.querySelector('.pf-v6-c-menu__item[aria-selected="true"]') || items[0]);
    dlg.hidden = false;
    void dlg.offsetHeight;
    dlg.classList.add('is-open');
    background(true);
    if (chosen) chosen.focus();
  });
  // The other language's page has the same sections: go to the one being
  // read, and as far into it, with the same query (the compare page's boards)
  function go(href) {
    var main = document.querySelector('.pf-v6-c-page__main');
    var top = main && main.scrollHeight > main.clientHeight + 1 ? main.getBoundingClientRect().top : 0;
    var here = null;
    Array.prototype.forEach.call(document.querySelectorAll('section.section[id]'), function (sec) {
      if (sec.getBoundingClientRect().top - top <= 80) here = sec;
    });
    var url = href.split('#')[0] + location.search;
    if (here) {
      try {
        sessionStorage.setItem('lang-pos', JSON.stringify({ to: new URL(url, location.href).pathname, id: here.id,
          off: top - here.getBoundingClientRect().top }));
      } catch (e) {
        url += '#' + here.id;  // no storage: the anchor alone still lands on the section
      }
    }
    window.location.href = url;
  }
  items.forEach(function (b) {
    b.addEventListener('click', function () { pick(b); });
    b.addEventListener('dblclick', function () { go(b.getAttribute('data-href')); });
  });
  document.getElementById('lang-select').addEventListener('click', function () {
    if (!chosen || chosen.hasAttribute('data-current')) { close(); return; }
    go(chosen.getAttribute('data-href'));
  });
  dlg.addEventListener('click', function (e) {
    if (e.target === dlg || e.target.classList.contains('pf-v6-l-bullseye')) close();
  });
  Array.prototype.forEach.call(dlg.querySelectorAll('[data-dialog-close]'), function (b) {
    b.addEventListener('click', close);
  });
  document.addEventListener('keydown', function (e) {
    if (!dlg.classList.contains('is-open')) return;
    if (e.key === 'Escape') { close(); return; }
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      var i = items.indexOf(document.activeElement);
      if (i >= 0) { e.preventDefault(); var n = items[(i + (e.key === 'ArrowDown' ? 1 : items.length - 1)) % items.length]; pick(n); n.focus(); }
      return;
    }
    if (e.key !== 'Tab') return;
    var f = focusable(); if (!f.length) return;
    if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f[f.length - 1].focus(); }
    else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
  });
})();

/* ---- site search (from gahingwoo.com) ----------------------------------------- */
(function () {
  // Search. The index is generated from the pages and fetched the first time
  // the box is used, so it costs nothing to a reader who never searches.
  var searchInput = document.getElementById('search-input');
  if (searchInput) {
    var panel = document.getElementById('search-results');
    var list = document.getElementById('search-list');
    var group = document.getElementById('site-search');
    var openBtn = document.getElementById('search-open');
    var closeBtn = document.getElementById('search-close');
    var index = null, loading = null, active = -1, results = [];

    function load() {
      if (index) return Promise.resolve(index);
      if (!loading) {
        loading = fetch(searchInput.dataset.index)
          .then(function (r) { return r.ok ? r.json() : []; })
          .then(function (data) { index = data; return index; })
          .catch(function () { index = []; return index; });
      }
      return loading;
    }

    function escapeHtml(s) {
      return s.replace(/[&<>"']/g, function (c) {
        return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
      });
    }

    // Wrap each occurrence of a token in <mark>, on already-escaped text.
    function esc(tok) { return tok.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'); }
    // A token matches at the start of a word: "5" finds ROCK 5B, not PX5.
    function starts(hay, tok) { return new RegExp('(^|[^a-z0-9])' + esc(tok), 'i').test(hay); }
    function highlight(text, tokens) {
      var out = escapeHtml(text);
      tokens.filter(function (tok) { return tok.length > 1; }).forEach(function (tok) {
        var re = new RegExp('(^|[^a-z0-9])(' + esc(tok) + ')', 'gi');
        out = out.replace(re, '$1<mark>$2</mark>');
      });
      return out;
    }

    function rank(rec, tokens, q) {
      var title = rec.t.toLowerCase(), body = ((rec.s || '') + ' ' + (rec.x || '')).toLowerCase(), page = rec.p.toLowerCase();
      for (var i = 0; i < tokens.length; i++) {
        if (!starts(title, tokens[i]) && !starts(body, tokens[i]) && !starts(page, tokens[i])) return null;
      }
      var score = 0;
      // the query at the start of any word of the title, so "orange pi" ranks
      // Xunlong Orange Pi 5 as high as a title that begins with it
      if (starts(title, q)) score += 100;
      else if (title.indexOf(q) >= 0) score += 60;
      tokens.forEach(function (t) { if (starts(title, t)) score += 10; });
      // a board with a mainline page before one only Armbian builds
      if (rec.o) score -= 15;
      return score;
    }

    // The query in Chinese as board-name words: each word one of its
    // alternatives, the best scoring one counted.
    function rankZh(rec, groups) {
      var title = rec.t.toLowerCase(), body = ((rec.s || '') + ' ' + (rec.x || '')).toLowerCase(), page = rec.p.toLowerCase();
      var score = 0;
      for (var i = 0; i < groups.length; i++) {
        var best = -1;
        groups[i].forEach(function (w) {
          if (starts(title, w)) best = Math.max(best, 10);
          else if (starts(body, w) || starts(page, w)) best = Math.max(best, 0);
        });
        if (best < 0) return null;
        score += best;
      }
      if (score === groups.length * 10) score += 60;
      if (rec.o) score -= 15;
      return score;
    }

    function render(q) {
      var tokens = q.toLowerCase().split(/\s+/).filter(Boolean);
      var zh = zhTerms.groups(q);
      if (zh) tokens = tokens.concat([].concat.apply([], zh));
      var all = (index || []).map(function (rec) {
        var score = rank(rec, q.toLowerCase().split(/\s+/).filter(Boolean), q.toLowerCase());
        if (zh) {
          var z = rankZh(rec, zh);
          if (z !== null && (score === null || z > score)) score = z;
        }
        return { rec: rec, score: score };
      })
        .filter(function (r) { return r.score !== null; })
        .sort(function (a, b) { return b.score - a.score; });
      results = all.slice(0, 12).map(function (r) { return r.rec; });
      var more = all.length - results.length;
      active = -1;
      list.innerHTML = '';
      if (!results.length) {
        list.innerHTML = '<li class="search-empty" role="presentation">' + escapeHtml(searchInput.dataset.none || 'No match for') + ' &ldquo;' + escapeHtml(q) + '&rdquo;</li>';
      } else {
        results.forEach(function (rec, i) {
          var li = document.createElement('li');
          li.className = 'pf-v6-c-menu__list-item';
          li.setAttribute('role', 'none');
          li.innerHTML = '<a class="pf-v6-c-menu__item" href="' + rec.u + '" role="option" id="search-opt-' + i + '">' +
            '<span class="pf-v6-c-menu__item-main"><span class="pf-v6-c-menu__item-text">' +
            highlight(rec.t, tokens) +
            '<span class="search-result-page">' + escapeHtml(rec.p) + '</span>' +
            (rec.s ? '<span class="search-result-snippet">' + highlight(rec.s, tokens) + '</span>' : '') +
            '</span></span></a>';
          list.appendChild(li);
        });
        if (more > 0) {  // say there is more, rather than cut silently
          var m = document.createElement('li');
          m.className = 'search-empty'; m.setAttribute('role', 'presentation');
          m.textContent = (searchInput.dataset.more || '{n} more: type more to narrow').replace('{n}', more);
          list.appendChild(m);
        }
      }
      open(true);
    }

    function open(show) {
      panel.hidden = !show;
      searchInput.setAttribute('aria-expanded', show ? 'true' : 'false');
      if (!show) { active = -1; searchInput.removeAttribute('aria-activedescendant'); }
    }

    function setActive(i) {
      var opts = list.querySelectorAll('.pf-v6-c-menu__item');
      if (!opts.length) return;
      active = (i + opts.length) % opts.length;
      Array.prototype.forEach.call(opts, function (a, n) {
        a.classList.toggle('pf-m-focus', n === active);
        if (n === active) { a.scrollIntoView({ block: 'nearest' }); searchInput.setAttribute('aria-activedescendant', a.id); }
      });
    }

    function expand(show) {
      group.classList.toggle('pf-m-expanded', show);
      openBtn.setAttribute('aria-expanded', show ? 'true' : 'false');
      if (show) searchInput.focus();
      else { searchInput.value = ''; open(false); }
    }

    function run() {
      var q = searchInput.value.trim();
      if (q.length < 2) { open(false); return; }
      var ready = zhTerms.han(q) ? Promise.all([load(), zhTerms.load(searchInput.dataset.terms)]) : load();
      ready.then(function () { if (searchInput.value.trim() === q) render(q); });
    }

    searchInput.addEventListener('input', run);
    searchInput.addEventListener('focus', function () { if (searchInput.value.trim().length >= 2) run(); });
    searchInput.addEventListener('keydown', function (e) {
      if (e.key === 'ArrowDown') { e.preventDefault(); if (panel.hidden) run(); else setActive(active + 1); }
      else if (e.key === 'ArrowUp') { e.preventDefault(); setActive(active - 1); }
      else if (e.key === 'Enter') {
        var opts = list.querySelectorAll('.pf-v6-c-menu__item');
        if (opts.length) { e.preventDefault(); (opts[active >= 0 ? active : 0]).click(); }
      } else if (e.key === 'Escape') { if (!panel.hidden) open(false); else { expand(false); openBtn.focus(); } }
    });
    openBtn.addEventListener('click', function () { expand(true); });
    closeBtn.addEventListener('click', function () { expand(false); openBtn.focus(); });
    document.addEventListener('click', function (e) {
      if (!e.target.closest('.site-search') && !e.target.closest('.search-results')) {
        open(false);
        if (!searchInput.value.trim()) expand(false);
      }
    });
    list.addEventListener('click', function () { open(false); expand(false); });
  }

  // On this page: the toggle below xl, and the section in view lit on the rail.
})();

/* ---- compare boards: two or three side by side, ?b=a,b,c ----------------------- */
(function () {
  var root = document.getElementById('compare');
  if (!root) return;
  var slots = Array.prototype.slice.call(root.querySelectorAll('select[data-slot]'));
  var table = document.getElementById('compare-table'), wrap = document.getElementById('compare-wrap');
  var empty = document.getElementById('compare-empty'), only = document.getElementById('compare-only-diff');
  var data = null;
  var params = new URLSearchParams(location.search);
  var start = (params.get('b') || '').split(',').filter(Boolean);
  if (!start.length && window.compareList) start = window.compareList.load().map(function (x) { return x.id; });
  start.slice(0, 3).forEach(function (id, i) { slots[i].value = id; });

  // which kernel the feature rows show: mainline, or an Armbian branch. Until
  // one is chosen, the first that has the most of the boards: mainline, unless
  // one of them is only in Armbian
  var source = 'mainline', chosen = false;
  var srcBtns = Array.prototype.slice.call(root.querySelectorAll('[data-source]'));
  srcBtns.forEach(function (btn) {
    btn.addEventListener('click', function () { chosen = true; setSource(btn.dataset.source); draw(); });
  });
  function setSource(name) {
    source = name;
    srcBtns.forEach(function (o) { var on = o.dataset.source === name; o.classList.toggle('pf-m-selected', on); o.setAttribute('aria-pressed', on ? 'true' : 'false'); });
  }
  function bestSource(bs) {
    var best = 'mainline', most = -1;
    srcBtns.forEach(function (o) {
      var k = o.dataset.source, n = bs.filter(function (b) { return k === 'mainline' ? !b.only : !!b.arm[k]; }).length;
      if (n > most) { best = k; most = n; }
    });
    return best;
  }
  function level(b, key) {
    if (source === 'mainline') return b.levels[key] ? b.levels[key][0] : '';
    var br = b.arm[source];
    return br ? (br[key] || 'absent') : null;
  }
  function has(b, key) { return key.indexOf('f:') === 0 ? !!b.levels[key] : !!b.cells[key]; }
  // a feature cell: the level's icon and word (constants from render.py), and since when
  function cell(b, key) {
    if (key.indexOf('f:') !== 0) return b.cells[key];
    var v = b.levels[key];
    if (!v) return '<span class="hint">' + ((b.nc || []).indexOf(key) !== -1 ? data.no_controller : data.not_listed) + '</span>';
    if (source === 'mainline' && b.only) return '<span class="hint">' + data.only + '</span>';
    if (source !== 'mainline') {
      var l = level(b, key);
      if (l === null) return '<span class="hint">' + data.no_branch.replace('{branch}', source) + '</span>';
      // a vendor tree with no node where mainline has one is written another way
      if (l === 'absent' && b.armv[source] && v[0] !== 'absent' && !b.only) return '<span class="hint">' + data.na + '</span>';
      v = [l, ''];
    }
    var lvl = v[0], icon = data.icons[lvl] ? '<span class="status-icon">' + data.icons[lvl] + '</span>' : '';
    var since = v[1] ? '<span class="hint">' + data.since.replace('{tag}', v[1]) + '</span>' : '';
    return '<span class="level-text level-' + lvl + '">' + icon + data.levels[lvl] + '</span>' + since;
  }
  function draw() {
    if (!data) return;
    var ids = slots.map(function (s) { return s.value; }).filter(function (v) { return v && data.boards[v]; });
    ids = ids.filter(function (v, i) { return ids.indexOf(v) === i; });
    if (window.compareList) window.compareList.save(ids.map(function (id) { return { id: id, name: data.boards[id].name }; }));
    var q = ids.length ? '?b=' + ids.join(',') : location.pathname;
    history.replaceState(null, '', ids.length ? q : location.pathname);
    var show = ids.length >= 2;
    wrap.hidden = !show; empty.hidden = show;
    if (jsonBtn) jsonBtn.hidden = !show;
    current = ids;
    table.textContent = '';
    if (!show) return;
    var bs = ids.map(function (id) { return data.boards[id]; });
    if (!chosen) setSource(bestSource(bs));
    // the html in cells is written by render.py from the data, escaped there
    var head = '<thead class="pf-v6-c-table__thead"><tr class="pf-v6-c-table__tr"><th class="pf-v6-c-table__th pf-v6-c-table__sticky-cell pf-m-border-right" scope="col"></th>' +
      bs.map(function (b) {
        return '<th class="pf-v6-c-table__th pf-m-wrap" scope="col"><a href="' + root.dataset.root + b.url + '"></a><span class="hint"></span></th>';
      }).join('') + '</tr></thead>';
    var body = '';
    data.sections.forEach(function (sec) {
      var rows = sec.rows.filter(function (r) { return bs.some(function (b) { return has(b, r[0]); }); });
      if (!rows.length) return;
      body += '<tbody class="pf-v6-c-table__tbody"><tr class="pf-v6-c-table__tr compare-sec"><th class="pf-v6-c-table__th" scope="colgroup" colspan="' + (bs.length + 1) + '"></th></tr>';
      rows.forEach(function (r) {
        var vals = bs.map(function (b) { return r[0].indexOf('f:') === 0 ? (b.levels[r[0]] ? level(b, r[0]) : '') : (b.cells[r[0]] || ''); });
        var differs = vals.some(function (v) { return v !== vals[0]; });
        body += '<tr class="pf-v6-c-table__tr"' + (differs ? ' data-differs' : '') + '><th class="pf-v6-c-table__th pf-v6-c-table__sticky-cell pf-m-border-right" scope="row"></th>' +
          bs.map(function (b) { return '<td class="pf-v6-c-table__td">' + (cell(b, r[0]) || '—') + '</td>'; }).join('') + '</tr>';
      });
      body += '</tbody>';
    });
    table.innerHTML = head + body;
    // names and labels are page data: set as text, not html
    var hs = table.querySelectorAll('thead th a');
    bs.forEach(function (b, i) { hs[i].textContent = b.name; hs[i].nextSibling.textContent = b.maker + ' ' + b.soc; });
    var secHeads = table.querySelectorAll('.compare-sec th'), k = 0, rowHeads = table.querySelectorAll('tbody tr:not(.compare-sec) th'), j = 0;
    data.sections.forEach(function (sec) {
      var rows = sec.rows.filter(function (r) { return bs.some(function (b) { return has(b, r[0]); }); });
      if (!rows.length) return;
      secHeads[k++].textContent = sec.key === 'features' && source !== 'mainline' ? data.sec_branch.replace('{branch}', source) : sec.title;
      rows.forEach(function (r) { rowHeads[j++].textContent = r[1]; });
    });
    table.classList.toggle('only-diff', only.checked);
  }
  // the chosen boards as data: each board's own file (data/board/<id>.json),
  // put together in one document as boards.json shapes them
  var jsonBtn = document.getElementById('compare-json'), current = [];
  if (jsonBtn) jsonBtn.addEventListener('click', function () {
    Promise.all(current.map(function (id) {
      return fetch(root.dataset.root + 'data/board/' + encodeURIComponent(id) + '.json').then(function (r) { return r.json(); });
    })).then(function (all) {
      var out = { schema: all[0].schema, generated: all[0].generated, sources: all[0].sources, levels: all[0].levels,
                  features: {}, boards: all.map(function (x) { return x.board; }) };
      all.forEach(function (x) { out.features[x.board.soc_family] = x.features; });
      var a = document.createElement('a');
      a.href = URL.createObjectURL(new Blob([JSON.stringify(out, null, 1)], { type: 'application/json' }));
      a.download = 'compare-' + current.join('-') + '.json';
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(function () { URL.revokeObjectURL(a.href); }, 1000);
    });
  });
  slots.forEach(function (s) { s.addEventListener('change', draw); });
  only.addEventListener('change', function () { table.classList.toggle('only-diff', only.checked); });
  fetch(root.dataset.src).then(function (r) { return r.json(); }).then(function (d) { data = d; draw(); });
})();

/* ---- after a language switch: back to the same place in the section --------- */
(function () {
  var pos = null;
  try { pos = JSON.parse(sessionStorage.getItem('lang-pos') || 'null'); sessionStorage.removeItem('lang-pos'); } catch (e) { return; }
  if (!pos) return;
  var strip = function (p) { return p.replace(/index\.html$/, ''); };
  if (strip(pos.to) !== strip(location.pathname)) return;
  var sec = document.getElementById(pos.id);
  if (!sec) return;
  // the page's main area scrolls on wide screens, the window on narrow ones
  window.requestAnimationFrame(function () {
    var main = document.querySelector('.pf-v6-c-page__main');
    var box = main && main.scrollHeight > main.clientHeight + 1 ? main : document.scrollingElement;
    var top = box === main ? main.getBoundingClientRect().top : 0;
    box.scrollTop += sec.getBoundingClientRect().top - top + pos.off;
  });
})();

/* ---- compare list: boards picked on their pages or in the table ----------------- */
// Kept in this browser only (localStorage); without it the buttons still work
// for the page being looked at.
(function () {
  var tray = document.getElementById('compare-tray');
  if (!tray) return;
  var MAX = 3, mem = [];
  function load() { try { return JSON.parse(localStorage.getItem('compare') || '[]').slice(0, MAX); } catch (e) { return mem; } }
  function save(list) { mem = list; try { localStorage.setItem('compare', JSON.stringify(list)); } catch (e) { /* memory only */ } }
  var adders = Array.prototype.slice.call(document.querySelectorAll('[data-compare-add]'));
  var text = tray.querySelector('.compare-tray__text'), go = tray.querySelector('a');
  var onCompare = !!document.getElementById('compare');
  function sync() {
    var list = load(), ids = list.map(function (x) { return x.id; }), full = list.length >= MAX;
    adders.forEach(function (el) {
      var on = ids.indexOf(el.dataset.compareAdd) !== -1;
      if (el.type === 'checkbox') {
        el.checked = on;
        el.disabled = full && !on;
      } else {
        el.setAttribute('aria-pressed', on ? 'true' : 'false');
        el.querySelector('.pf-v6-c-button__text').textContent = on ? el.dataset.on : el.dataset.off;
        el.disabled = full && !on;
        el.title = full && !on ? tray.dataset.full : '';
      }
    });
    tray.hidden = onCompare || !list.length;
    text.textContent = tray.dataset.text.replace('{n}', list.length)
      .replace('{names}', list.map(function (x) { return x.name; }).join(tray.dataset.sep));
    go.href = tray.dataset.href + (ids.length ? '?b=' + ids.join(',') : '');
    document.body.classList.toggle('has-compare-tray', !tray.hidden);
  }
  adders.forEach(function (el) {
    el.addEventListener(el.type === 'checkbox' ? 'change' : 'click', function () {
      var list = load(), i = list.map(function (x) { return x.id; }).indexOf(el.dataset.compareAdd);
      if (i !== -1) list.splice(i, 1);
      else if (list.length < MAX) list.push({ id: el.dataset.compareAdd, name: el.dataset.name });
      save(list);
      sync();
    });
  });
  tray.querySelector('[data-compare-clear]').addEventListener('click', function () { save([]); sync(); });
  window.addEventListener('storage', sync);  // another tab changed it
  window.compareList = { load: load, save: save };
  sync();
})();

// A card's switch writes each value's device tree nodes under it (phones have no hover)
document.addEventListener('change', function (ev) {
  var t = ev.target;
  if (t && t.hasAttribute && t.hasAttribute('data-show-nodes')) {
    var card = t.closest('.pf-v6-c-card');
    if (card) card.classList.toggle('show-nodes', t.checked);
  }
});

// A field that hides the rows of one table without the words typed: the pads
// of a board, here and on the check page
document.addEventListener('input', function (ev) {
  var t = ev.target, table = t && t.dataset && t.dataset.filterRows && document.getElementById(t.dataset.filterRows);
  if (!table) return;
  var words = t.value.toLowerCase().split(/\s+/).filter(Boolean), n = 0;
  Array.prototype.forEach.call(table.tBodies[0].rows, function (tr) {
    var text = tr.textContent.toLowerCase();
    tr.hidden = !words.every(function (w) { return text.indexOf(w) >= 0; });
    if (!tr.hidden) n++;
  });
  var count = document.getElementById(t.getAttribute('aria-describedby'));
  if (count) count.textContent = words.length ? count.dataset.text.replace('{n}', n) : '';
});
