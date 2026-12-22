// The check page: hands the chosen files to the worker and writes what comes
// back. Everything taken from a device tree goes in as text, never as HTML.
(function () {
  var root = document.getElementById('socc');
  if (!root) return;
  var t = JSON.parse(root.dataset.t);
  var form = document.getElementById('socc-form'), input = document.getElementById('socc-file'), text = document.getElementById('socc-text');
  var go = document.getElementById('socc-go'), stop = document.getElementById('socc-stop'), status = document.getElementById('socc-status');
  var section = document.getElementById('result'), out = document.getElementById('socc-result');
  var worker = null, ready = false, waiting = null, timer = null;

  function fill(s, values) { return s.replace(/\{(\w+)\}/g, function (_, k) { return values[k]; }); }
  function el(tag, cls, content) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (content != null) n.textContent = content;
    return n;
  }
  function say(s, bad) { status.textContent = s; status.classList.toggle('socc-bad', !!bad); }
  function busy(on) {
    // a disabled button loses the focus; it gets it back when it is usable again
    var had = document.activeElement === document.body || document.activeElement === stop;
    go.disabled = on; stop.hidden = !on; root.setAttribute('aria-busy', on ? 'true' : 'false');
    if (!on && had) go.focus({ preventScroll: true });
  }

  function drop() {
    if (worker) worker.terminate();
    worker = null; ready = false; waiting = null;
    clearTimeout(timer);
    busy(false);
  }
  function limit() {
    clearTimeout(timer);
    timer = setTimeout(function () { drop(); say(t.too_long, true); }, root.dataset.seconds * 1000);
  }
  function send() {
    var job = waiting;
    waiting = null;
    limit();
    worker.postMessage(job, [job.file.data].concat(job.others.map(function (o) { return o.data; })));
  }
  function begin(job) {
    waiting = job;
    busy(true);
    if (ready) { send(); return; }
    say(t.loading);
    if (!worker) {
      // import(), not import: under the page's policy the plain statement
      // would need this site named as a source of workers
      var code = 'import(' + JSON.stringify(new URL(root.dataset.worker, location.href).href) + ').catch(function (e) {'
        + ' postMessage({ type: "failed", starting: true, message: String(e) }); });';
      var url = URL.createObjectURL(new Blob([code], { type: 'text/javascript' }));
      worker = new Worker(url, { type: 'module' });
      worker.onmessage = function (e) { heard(e.data); };
      worker.onerror = function (e) { e.preventDefault(); console.warn('socc: ' + e.message); drop(); say(t.no_start, true); };
    }
  }
  function heard(m) {
    if (m.type === 'listening') { worker.postMessage({ type: 'start', index: new URL(root.dataset.index, location.href).href }); return; }
    if (m.type === 'ready') { ready = true; if (waiting) send(); return; }
    if (m.type === 'stage') { say(m.stage === 'includes' ? fill(t.includes, { vendor: m.vendor }) : t.checking); return; }
    if (m.type === 'failed') {
      // out of memory, or a stack too deep for the browser: this Python is lost
      console.warn('socc: ' + m.message);
      drop();
      say(m.starting ? t.no_start : fill(t.failed, { message: m.message }), true);
      return;
    }
    clearTimeout(timer);
    busy(false);
    if (m.type === 'refused') {
      say(m.message + (/no such file$/.test(m.message) ? '\n' + fill(t.add_file, { tag: m.tag }) : ''), true);
      return;
    }
    say(t.done);
    show(m);
  }

  function row(list, term, value) {
    var g = el('div', 'pf-v6-c-description-list__group'), dt = el('dt', 'pf-v6-c-description-list__term'), dd = el('dd', 'pf-v6-c-description-list__description');
    var box = el('div', 'pf-v6-c-description-list__text');
    dt.appendChild(el('span', 'pf-v6-c-description-list__text', term));
    if (typeof value === 'string') box.textContent = value; else box.appendChild(value);
    dd.appendChild(box); g.appendChild(dt); g.appendChild(dd); list.appendChild(g);
  }
  function finding(f, m) {
    var li = el('li', 'socc-finding');
    li.appendChild(el('h4', 'socc-finding__title', f.message));
    li.appendChild(el('p', 'meta', t.severity[f.severity] + ' ' + f.code + (f.rule ? ': ' + f.rule : '')));
    if (f.source) {
      var pre = el('pre', 'badge-code');
      pre.appendChild(el('code', '', f.file + ':' + f.line + '\n' + f.source));
      li.appendChild(pre);
    } else if (f.location) li.appendChild(el('p', '', t.at + ' ' + f.location));
    if (f.impact) li.appendChild(el('p', '', f.impact));
    if (f.suggestion) li.appendChild(el('p', '', t.fix + ' ' + f.suggestion));
    if (f.shared) li.appendChild(el('p', 'socc-shared', fill(t.shared, { n: f.shared, of: m.boards, soc: m.result.soc, tag: m.tag })));
    return li;
  }
  function group(name, list, m, open) {
    if (!list.length) return;
    var ul = el('ul', 'socc-findings');
    ul.setAttribute('role', 'list');
    list.forEach(function (f) { ul.appendChild(finding(f, m)); });
    if (open) {
      out.appendChild(el('h3', 'dt-shared', name + ' (' + list.length + ')'));
      out.appendChild(ul);
    } else {
      var d = el('details', 'socc-more');
      d.appendChild(el('summary', '', name + ' (' + list.length + ')'));
      d.appendChild(ul);
      out.appendChild(d);
    }
  }
  function show(m) {
    var r = m.result, dl = el('dl', 'pf-v6-c-description-list pf-m-horizontal kv');
    out.textContent = '';
    row(dl, t.file, r.file);
    row(dl, 'SoC', r.soc === 'unknown' ? t.soc_unknown : r.soc);
    if (m.board) {
      var a = el('a', '', m.board[1]);
      a.href = root.dataset.boards + encodeURIComponent(m.board[0]) + '/';
      row(dl, t.board, a);
    }
    var count = function (s) { return r.findings.filter(function (f) { return f.severity === s; }); };
    var parts = [['error', count('error')], ['warning', count('warning')], ['info', count('info')]];
    if (r.tested) row(dl, t.result, fill(t.counts, { e: parts[0][1].length, w: parts[1][1].length, i: parts[2][1].length }));
    out.appendChild(dl);
    if (!r.tested) out.appendChild(el('p', 'card-note', t.untested));
    else {
      if (r.failed_rules.length) out.appendChild(el('p', 'socc-bad', fill(t.incomplete, { rules: r.failed_rules.join(', ') })));
      if (r.overlay) out.appendChild(el('p', 'card-note', t.overlay));
      out.appendChild(el('p', 'card-note', parts[0][1].length ? t.has_errors : t.no_errors));
      group(t.group.error, parts[0][1], m, true);
      group(t.group.warning, parts[1][1], m, true);
      group(t.group.info, parts[2][1], m, false);
    }
    section.hidden = false;
    var h = section.querySelector('h2');
    h.tabIndex = -1;
    h.focus({ preventScroll: true });
    section.scrollIntoView({ block: 'start' });
  }

  form.addEventListener('submit', function (e) {
    e.preventDefault();
    var files = Array.prototype.slice.call(input.files), max = +root.dataset.max;
    if (!files.length && text.value.trim()) files = [new File([text.value], 'board.dts')];
    section.hidden = true;
    if (!files.length) { say(t.choose, true); return; }
    var main = files.length === 1 ? files : files.filter(function (f) { return /\.(dts|dtb|dtso|dtbo)$/i.test(f.name); });
    if (main.length !== 1) { say(t.one_board, true); return; }
    var size = files.reduce(function (n, f) { return n + f.size; }, 0);
    if (size > max) { say(fill(t.too_big, { size: (size / 1048576).toFixed(1), max: max / 1048576 }), true); return; }
    busy(true);
    Promise.all(files.map(function (f) { return f.arrayBuffer(); })).then(function (raw) {
      var all = files.map(function (f, i) { return { name: f.name, data: raw[i], main: f === main[0] }; });
      begin({ type: 'check', file: all.filter(function (f) { return f.main; })[0], others: all.filter(function (f) { return !f.main; }) });
    }, function () { busy(false); say(t.unreadable, true); });
  });
  stop.addEventListener('click', function () { drop(); say(t.stopped); go.focus(); });
  input.addEventListener('change', function () { say(''); });
  form.hidden = false;
})();
