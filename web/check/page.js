// The check page: hands the chosen files to the worker and writes what comes
// back. Everything taken from a device tree goes in as text, never as HTML,
// and nothing is stored: a reload forgets the file.
(function () {
  var root = document.getElementById('socc');
  if (!root) return;
  var t = JSON.parse(root.dataset.t);
  var $ = function (id) { return document.getElementById(id); };
  var form = $('socc-form'), input = $('socc-file'), text = $('socc-text'), chosen = $('socc-chosen');
  var go = $('socc-go'), stop = $('socc-stop'), status = $('socc-status');
  var section = $('result'), out = $('socc-result');
  var worker = null, ready = false, waiting = null, timer = null;
  var percent = 0, steps = [], step = null, current = null, wants = false;

  function fill(s, values) { return s.replace(/\{(\w+)\}/g, function (_, k) { return values[k]; }); }
  function el(tag, cls, content) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (content != null) n.textContent = content;
    return n;
  }
  function add(parent) {
    for (var i = 1; i < arguments.length; i++) if (arguments[i]) parent.appendChild(arguments[i]);
    return parent;
  }
  // a sentence with {names} of which some are elements
  function sentence(node, s, values) {
    s.split(/(\{\w+\})/).forEach(function (part) {
      var v = /^\{\w+\}$/.test(part) ? values[part.slice(1, -1)] : part;
      node.appendChild(typeof v === 'object' ? v : document.createTextNode(v));
    });
    return node;
  }
  function base(path) { return path.split('/').pop(); }
  function say(s, bad) { status.textContent = s; status.classList.toggle('socc-bad', !!bad); }
  function busy(on) {
    // a disabled button loses the focus; it gets it back when it is usable again
    var had = document.activeElement === document.body || document.activeElement === stop;
    go.disabled = on; stop.hidden = !on; root.setAttribute('aria-busy', on ? 'true' : 'false');
    if (!on && had) go.focus({ preventScroll: true });
  }

  // ---- the worker ------------------------------------------------------------

  function drop() {
    if (worker) worker.terminate();
    worker = null; ready = false; waiting = null;
    clearTimeout(timer);
    lose();
    busy(false);
  }
  function limit() {
    clearTimeout(timer);
    timer = setTimeout(function () {
      var late = step;
      drop();
      if (late) say(t.done); else say(t.too_long, true);
    }, root.dataset.seconds * 1000);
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
    // a part of the last result may still be on its way: it is dropped, and
    // the worker takes this next
    if (ready) { send(); return; }
    loading();
    warm();
  }
  // How far the download is, for the eyes only: read aloud, each number would
  // interrupt the last
  function loading() {
    say(t.loading);
    var n = el('span', 'socc-percent', percent ? percent + '%' : '');
    n.setAttribute('aria-hidden', 'true');
    status.appendChild(document.createTextNode(' '));
    status.appendChild(n);
  }
  // Start Python. Also when somebody turns to the form: by the time a file is
  // chosen it is there.
  function warm() {
    if (!worker) {
      percent = 0;
      // import(), not import: under the page's policy the plain statement
      // would need this site named as a source of workers
      var code = 'import(' + JSON.stringify(new URL(root.dataset.worker, location.href).href) + ').catch(function (e) {'
        + ' postMessage({ type: "failed", starting: true, message: String(e) }); });';
      var url = URL.createObjectURL(new Blob([code], { type: 'text/javascript' }));
      worker = new Worker(url, { type: 'module' });
      worker.onmessage = function (e) { heard(e.data); };
      worker.onerror = function (e) { e.preventDefault(); console.warn('socc: ' + e.message); fell(t.no_start); };
    }
  }
  // the worker is lost; nobody is told who did not ask for anything yet
  function fell(why) {
    var asked = waiting || go.disabled;
    drop();
    if (asked) say(why, true);
  }
  function next() {
    step = steps.shift() || null;
    clearTimeout(timer);
    if (!step) { if (current) say(t.done); return; }
    limit();
    worker.postMessage({ type: 'more', step: step });
  }
  // what of the last result is not there will not come
  function lose() {
    [step].concat(steps).forEach(function (s) { if (s) part(s, null, true); });
    steps = []; step = null;
  }
  function start() {
    var files = {}, sizes = JSON.parse(root.dataset.files), index = new URL(root.dataset.index, location.href).href;
    Object.keys(sizes).forEach(function (f) { files[new URL(f, index).href] = sizes[f]; });
    worker.postMessage({ type: 'start', index: index, files: files });
  }
  function heard(m) {
    if (m.type === 'listening') { start(); return; }
    if (m.type === 'loaded') { percent = m.percent; if (waiting) loading(); return; }
    if (m.type === 'ready') { ready = true; if (waiting) send(); return; }
    if (m.type === 'stage') {
      if (!step) say(m.stage === 'includes' ? fill(t.includes, { vendor: m.vendor }) : t.checking);
      return;
    }
    if (m.type === 'more') {
      if (m.step !== step) return;  // of an earlier file
      part(step, m.data, m.failed);
      next();
      return;
    }
    if (m.type === 'failed') {
      // out of memory, or a stack too deep for the browser: this Python is lost
      console.warn('socc: ' + m.message);
      var extra = m.step && step;
      fell(m.starting ? t.no_start : fill(t.failed, { message: m.message }));
      if (extra) say(t.done);
      return;
    }
    clearTimeout(timer);
    busy(false);
    if (m.type === 'refused') {
      wants = !!m.missing;
      say(m.message, true);
      if (wants) lacking(status, m.missing, m.tag);
      return;
    }
    wants = !!m.result.missing;
    steps = m.steps.slice();
    say(steps.length ? t.done_first : t.done);
    show(m);
    next();
  }

  // why a file or a label is not there, and what to do about it
  function lacking(where, missing, tag) {
    var why = function (text, names) {
      var some = names.slice(0, 8).join(', ') + (names.length > 8 ? ' ' + fill(t.and_more, { n: names.length - 8 }) : '');
      if (names.length) where.appendChild(el('span', 'socc-why', fill(text, { tag: tag, names: some })));
    };
    why(t.no_file, missing.includes.map(base));
    // a macro is missing because a header is; that one says enough
    if (!missing.includes.length) why(t.no_macro, missing.macros);
    why(t.no_label, missing.labels.map(function (l) { return '&' + l.replace(/^&/, ''); }));
  }

  // ---- the result --------------------------------------------------------------

  function row(list, term, value, id) {
    var g = el('div', 'pf-v6-c-description-list__group'), dt = el('dt', 'pf-v6-c-description-list__term'), dd = el('dd', 'pf-v6-c-description-list__description');
    var box = el('div', 'pf-v6-c-description-list__text');
    if (id) box.id = id;
    dt.appendChild(el('span', 'pf-v6-c-description-list__text', term));
    if (typeof value === 'string') box.textContent = value; else box.appendChild(value);
    dd.appendChild(box); add(list, add(g, dt, dd));
  }
  function button(label, act) {
    var b = el('button', 'pf-v6-c-button pf-m-link pf-m-inline');
    b.type = 'button';
    b.appendChild(el('span', 'pf-v6-c-button__text', label));
    b.addEventListener('click', act);
    return b;
  }
  function fold(cls, title, content) {
    var d = el('details', cls);
    return add(d, el('summary', '', title), content);
  }
  function source(f) {
    if (!f.source) return null;
    var pre = el('pre', 'badge-code'), lines = f.context || [[f.line, f.source]];
    var width = String(lines[lines.length - 1][0]).length;
    var code = el('code');
    lines.forEach(function (l, i) {
      var s = el('span', l[0] === f.line ? 'socc-line' : '', (l[0] === f.line ? '> ' : '  ') + String(l[0]).padStart(width) + '  ' + l[1]);
      add(code, i ? document.createTextNode('\n') : null, s);
    });
    return add(pre, code);
  }
  function place(f) { return f.file ? base(f.file) + ':' + f.line : t.at + ' ' + f.location; }
  function inMainline(f, tag) {
    return f.known ? fill(t.known, { tag: tag }) : f.shared ? fill(t.shared, { n: f.shared, of: f.of, soc: f.soc, tag: tag }) : '';
  }
  // most boards of the SoC, or mainline's own file of this board
  function common(f) { return f.known || (f.shared > 1 && f.shared * 2 > f.of); }

  function finding(f, tag) {
    var li = el('li', 'socc-finding');
    li.appendChild(el('h4', 'socc-finding__title', f.message));
    li.appendChild(el('p', 'meta', t.severity[f.severity] + ' ' + f.code + (f.rule ? ': ' + f.rule : '')));
    li.appendChild(el('p', 'socc-place', place(f)));
    add(li, source(f));
    advice(li, [f]);
    var also = inMainline(f, tag);
    if (also) li.appendChild(el('p', 'socc-shared', also));
    return li;
  }
  // what one rule says of each of its findings alike
  function advice(li, list) {
    var same = function (k) { return list.every(function (f) { return f[k] && f[k] === list[0][k]; }) && list[0][k]; };
    var impact = same('impact'), fix = same('suggestion');
    // on a SoC socc was not tried on, its advice is worth less still
    if (!current.result.tested) return;
    // a note that mainline's own boards get is no reason to change anything
    if (list[0].severity === 'info' && list.some(common)) return;
    if (impact) li.appendChild(el('p', '', impact));
    if (fix) li.appendChild(el('p', '', t.fix + ' ' + fix));
  }
  function together(list, tag) {
    var f = list[0], li = el('li', 'socc-finding'), ul = el('ul', 'socc-places');
    ul.setAttribute('role', 'list');
    li.appendChild(el('h4', 'socc-finding__title', (f.rule || f.code) + ' (' + list.length + ')'));
    li.appendChild(el('p', 'meta', t.severity[f.severity] + ' ' + f.code));
    advice(li, list);
    var all = inMainline(f, tag);
    if (!list.every(function (x) { return inMainline(x, tag) === all; })) all = '';
    if (all) li.appendChild(el('p', 'socc-shared', all));
    list.forEach(function (x) {
      var item = el('li', '', x.message), code = source(x), also = inMainline(x, tag);
      if (code) {
        code = fold('dt-more', place(x), code);
        code.open = x.severity === 'error' && !common(x) && list.length < 4;
        item.appendChild(code);
      } else item.appendChild(el('span', 'meta', place(x)));
      if (also && !all) item.appendChild(el('span', 'meta', also));
      ul.appendChild(item);
    });
    return add(li, ul);
  }
  // one entry for each rule, whatever the number of its findings
  function entries(list, tag) {
    var ul = el('ul', 'socc-findings'), by = {}, order = [];
    ul.setAttribute('role', 'list');
    list.forEach(function (f) {
      var k = f.severity + ' ' + f.code;
      if (!Object.prototype.hasOwnProperty.call(by, k)) { by[k] = []; order.push(k); }
      by[k].push(f);
    });
    order.forEach(function (k) { ul.appendChild(by[k].length > 1 ? together(by[k], tag) : finding(by[k][0], tag)); });
    return ul;
  }
  function group(where, name, list, tag, open) {
    if (!list.length) return;
    name += ' (' + list.length + ')';
    if (open) add(where, el('h3', 'dt-shared', name), entries(list, tag));
    else where.appendChild(fold('dt-more socc-more', name, entries(list, tag)));
  }
  var RANK = { error: 0, warning: 1, info: 2 };
  function findings(where, r, tag) {
    var theirs = r.findings.filter(common), own = r.findings.filter(function (f) { return !common(f); });
    var of = function (s) { return own.filter(function (f) { return f.severity === s; }); };
    theirs.sort(function (a, b) { return RANK[a.severity] - RANK[b.severity]; });
    if (r.tested) {
      where.appendChild(el('p', 'card-note', of('error').length ? t.has_errors : r.findings.length && !own.length ? fill(t.only_mainline, { tag: tag }) : t.no_errors));
    }
    group(where, t.group.error, of('error'), tag, true);
    group(where, t.group.warning, of('warning'), tag, true);
    group(where, t.group.info, of('info'), tag, false);
    group(where, t.group.mainline, theirs, tag, false);
  }
  function show(m) {
    var r = m.result, dl = el('dl', 'pf-v6-c-description-list pf-m-horizontal kv');
    current = { socc: r.socc, linux: m.tag, result: r, conflicts: null, pads: null, mainline: null, board: m.board || null };
    out.textContent = '';
    ['conflicts', 'pads', 'mainline'].forEach(function (s) { $(s).hidden = true; $('socc-' + s).textContent = ''; });
    row(dl, t.file, r.file);
    row(dl, 'SoC', r.soc === 'unknown' ? t.soc_unknown : r.soc);
    if (m.board) row(dl, t.board, boardLink(m.board[0], m.board[1]));
    var count = function (s) { return r.findings.filter(function (f) { return f.severity === s; }).length; };
    if (r.tested) {
      row(dl, t.result, fill(t.counts, { e: count('error'), w: count('warning'), i: count('info') }));
      steps.forEach(function (s) { row(dl, t.parts[s], t.working, 'socc-row-' + s); });
      var tools = el('span', 'socc-tools');
      add(tools, button(t.copy, copy), button(t.as_text, function () { save('txt', 'text/plain', report()); }),
        button('JSON', function () { save('json', 'application/json', JSON.stringify(current, null, 1)); }),
        button('SARIF', function () { save('sarif', 'application/json', JSON.stringify(sarif(), null, 1)); }));
      row(dl, t.report, tools);
    } else steps.forEach(function (s) { row(dl, t.parts[s], t.working, 'socc-row-' + s); });
    out.appendChild(dl);
    if (r.missing) {
      var lack = el('div', 'socc-lack');
      lack.appendChild(el('p', '', t.partial));
      lacking(lack, r.missing, m.tag);
      out.appendChild(lack);
    }
    if (r.tested && r.vendor_tree) out.appendChild(el('p', 'card-note', fill(t.vendor_tree, { names: (r.vendor_blocks || []).slice(0, 3).join(', ') })));
    if (r.failed_rules.length) out.appendChild(el('p', 'socc-bad', fill(t.incomplete, { rules: r.failed_rules.join(', ') })));
    if (r.overlay) out.appendChild(el('p', 'card-note', t.overlay));
    if (r.tested) findings(out, r, m.tag);
    else untested(r, m.tag);
    section.hidden = false;
    var h = section.querySelector('h2');
    h.tabIndex = -1;
    h.focus({ preventScroll: true });
    section.scrollIntoView({ block: 'start' });
  }
  function untested(r, tag) {
    var box = el('div');
    out.appendChild(el('p', 'card-note', t.untested));
    if (!r.findings.length) { out.appendChild(el('p', 'card-note', t.untested_none)); return; }
    var b = el('button', 'pf-v6-c-button pf-m-secondary');
    b.type = 'button';
    b.appendChild(el('span', 'pf-v6-c-button__text', t.show_anyway));
    b.addEventListener('click', function () {
      var note = el('p', 'socc-bad', t.untested_shown);
      note.tabIndex = -1;
      box.appendChild(note);
      findings(box, r, tag);
      b.remove();
      note.focus();
    });
    add(out, b, box);
  }

  // ---- conflicts, pads and mainline's tree ----------------------------------------

  function boardLink(id, model) {
    var a = el('a', '', model);
    a.href = root.dataset.boards + encodeURIComponent(id) + '/';
    return a;
  }
  // bus and node; the whole path is longer than a phone is wide
  function short(path) {
    var p = path.split('/').filter(Boolean);
    return /^(i2c|spi|mdio|pmic|usb|pcie)/.test(p[p.length - 2] || '') ? p.slice(-2).join('/') : p[p.length - 1] || '/';
  }
  function part(name, data, failed) {
    var cell = $('socc-row-' + name), card = $(name), body = $('socc-' + name);
    if (!cell) return;
    if (failed) { cell.textContent = t.part_failed; return; }
    if (!data) { cell.closest('.pf-v6-c-description-list__group').remove(); return; }
    current[name] = data;
    var says = { conflicts: conflicts, pads: pads, mainline: mainline }[name](body, data);
    card.hidden = false;
    var a = el('a', '', says);
    a.href = '#' + name;
    cell.textContent = '';
    cell.appendChild(a);
  }
  function conflicts(body, data) {
    var n = data.findings.length;
    if (!n) body.appendChild(el('p', 'card-note', t.conflicts_none));
    else {
      body.appendChild(el('p', 'card-note', t.conflicts_note));
      var ul = el('ul', 'socc-findings');
      ul.setAttribute('role', 'list');
      data.findings.forEach(function (f) {
        var li = el('li', 'socc-finding'), nodes = el('ul', 'socc-places');
        nodes.setAttribute('role', 'list');
        li.appendChild(el('h4', 'socc-finding__title', f.message));
        li.appendChild(el('p', 'meta', t.severity[f.severity] + ' ' + f.code));
        f.nodes.forEach(function (x) {
          var item = el('li');
          item.appendChild(el('code', '', x[0]));
          if (x[1]) item.appendChild(el('span', 'meta', base(x[1]) + ':' + x[2]));
          nodes.appendChild(item);
        });
        li.appendChild(nodes);
        // on more boards than this one: not this board's file, but one they share
        var also = f.shared > 1 ? fill(t.shared, { n: f.shared, of: f.of, soc: f.soc, tag: current.linux }) + ' ' + t.in_dtsi : inMainline(f, current.linux);
        if (also) li.appendChild(el('p', '', also));
        li.appendChild(el('p', '', t.fix + ' ' + f.suggestion));
        ul.appendChild(li);
      });
      body.appendChild(ul);
    }
    if (data.undecoded.length) body.appendChild(el('p', 'card-note', fill(t.undecoded, { nodes: data.undecoded.join(', ') })));
    if (data.shared.length) {
      var rows = data.shared.map(function (s) { return [s.line, s.nodes.map(short).join(', '), s.reason]; });
      body.appendChild(fold('dt-more socc-more', fill(t.shared_lines, { n: rows.length }), table(t.shared_head, rows, t.shared_label)));
    }
    return n ? fill(n === 1 ? t.conflict_one : t.conflict_n, { n: n }) : t.none;
  }
  function table(head, rows, label, id) {
    var tb = el('table', 'pf-v6-c-table pf-m-compact pf-m-grid-md socc-table'), tr = el('tr', 'pf-v6-c-table__tr');
    tb.setAttribute('aria-label', label);
    if (id) tb.id = id;
    head.forEach(function (h) { var th = el('th', 'pf-v6-c-table__th pf-m-wrap', h); th.scope = 'col'; tr.appendChild(th); });
    add(tb, add(el('thead', 'pf-v6-c-table__thead'), tr));
    var body = el('tbody', 'pf-v6-c-table__tbody');
    rows.forEach(function (r) {
      var line = el('tr', 'pf-v6-c-table__tr');
      r.forEach(function (v, i) {
        var td = el('td', 'pf-v6-c-table__td' + (v ? '' : ' none'));
        // a path may go on in the next line behind a slash
        (v || '-').split(/(?<=\/)/).forEach(function (x, k) { add(td, k ? el('wbr') : null, document.createTextNode(x)); });
        td.dataset.label = head[i];
        line.appendChild(td);
      });
      body.appendChild(line);
    });
    return add(tb, body);
  }
  function pads(body, data) {
    if (!data.length) { body.appendChild(el('p', 'card-note', t.pads_none)); return t.none; }
    var rows = data.map(function (p) {
      return [p[0], p[1] + (p[2] ? ', ' + (t.direction[p[2]] || p[2]) : ''), t.pull[p[3]] || p[3], p[4].replace(/^level /, t.level + ' '),
        p[5].split('; ').map(short).join(', ')];
    });
    var filter = $('socc-pads-filter').content.cloneNode(true);
    var list = fold('dt-more', fill(root.dataset.pads, { n: data.length }), filter);
    list.appendChild(table(t.pads_head, rows, t.parts.pads, 'socc-pads-table'));
    add(body, el('p', 'card-note', t.pads_note), list);
    return fill(t.pads_n, { n: data.length });
  }
  function mainline(body, data) {
    var link = boardLink(data.id, data.model), code = el('code', '', base(data.dts)), tree = data.tree;
    var same = tree ? !tree.total : !data.chips.length;
    var says = data.vendor ? (same ? t.vendor_same : t.vendor_compared) : same ? t.same : t.compared;
    body.appendChild(sentence(el('p', 'card-note'), says, { board: link, file: code, tag: current.linux }));
    if (same) return tree ? t.same_short : t.chips_same;
    if (data.chips.length) {
      body.appendChild(el('h3', 'dt-shared', t.chips));
      body.appendChild(table(t.chips_head, data.chips.map(function (c) { return [t.chip[c[0]] || c[0], short(c[1]), c[2], c[3]]; }), t.chips));
    }
    if (!tree) return fill(data.chips.length === 1 ? t.differ_chip : t.differ_chips, { n: data.chips.length });
    var pre = el('pre', 'badge-code socc-diff'), lines = el('code'), at = null;
    var line = function (cls, s) { lines.appendChild(el('span', cls, s + '\n')); };
    var prop = function (p, v) { return '    ' + p + (v ? ' = ' + v : '') + ';'; };
    tree.entries.forEach(function (d) {
      if (d[2] === '') { line(d[0] === 'added' ? 'diff-yours' : 'diff-theirs', (d[0] === 'added' ? '+ ' : '- ') + d[1] + ' { ... };'); at = null; return; }
      if (d[1] !== at) line('', '  ' + d[1]);
      at = d[1];
      if (d[0] !== 'added') line('diff-theirs', '-' + prop(d[2], d[3]));
      if (d[0] !== 'removed') line('diff-yours', '+' + prop(d[2], d[4]));
    });
    pre.appendChild(lines);
    var d = fold('dt-more socc-more', fill(t.tree_n, { n: tree.total }), el('p', 'card-note', t.tree_note));
    d.appendChild(pre);
    if (tree.total > tree.entries.length) d.appendChild(el('p', 'card-note', fill(t.tree_more, { n: tree.total - tree.entries.length })));
    d.open = tree.total <= 20;
    body.appendChild(d);
    return fill(tree.total === 1 ? t.differ_one : t.differ_n, { n: tree.total });
  }

  // ---- the report -----------------------------------------------------------------

  function report() {
    var r = current.result, c = current.conflicts, lines = [
      'socc ' + r.socc + ', Linux ' + current.linux, t.file + ': ' + r.file, 'SoC: ' + r.soc];
    if (current.board) lines.push(t.board + ': ' + current.board[1]);
    ['error', 'warning', 'info'].forEach(function (s) {
      var list = r.findings.filter(function (f) { return f.severity === s; });
      lines.push('', t.group[s] + ' (' + list.length + ')');
      list.forEach(function (f) {
        lines.push('- ' + f.message, '  ' + f.code + ', ' + place(f) + (common(f) ? ' (' + t.group.mainline + ')' : ''));
      });
    });
    if (c) {
      lines.push('', t.parts.conflicts + ' (' + c.findings.length + ')');
      c.findings.forEach(function (f) { lines.push('- ' + f.message, '  ' + f.code + ', ' + f.nodes.map(function (n) { return n[0]; }).join(', ') + (common(f) ? ' (' + t.group.mainline + ')' : '')); });
    }
    lines.push('', t.no_errors_note);
    return lines.join('\n') + '\n';
  }
  function sarif() {
    var r = current.result, level = { error: 'error', warning: 'warning', info: 'note' }, rules = {};
    var results = r.findings.concat((current.conflicts || { findings: [] }).findings).map(function (f) {
      rules[f.code] = f.rule || f.code;
      var where = { logicalLocations: (f.nodes ? f.nodes.map(function (n) { return n[0]; }) : [f.location || '/']).map(function (n) { return { fullyQualifiedName: n }; }) };
      var file = f.nodes ? f.nodes[0][1] : f.file, line = f.nodes ? f.nodes[0][2] : f.line;
      if (file) where.physicalLocation = { artifactLocation: { uri: encodeURI(file) }, region: { startLine: line } };
      return { ruleId: f.code, level: level[f.severity], message: { text: f.message }, locations: [where] };
    });
    return {
      $schema: 'https://json.schemastore.org/sarif-2.1.0.json', version: '2.1.0',
      runs: [{ tool: { driver: { name: 'socc', version: r.socc, informationUri: 'https://github.com/gahingwoo/SoC-Consistency',
        rules: Object.keys(rules).sort().map(function (id) { return { id: id, shortDescription: { text: rules[id] } }; }) } }, results: results }]
    };
  }
  function save(ext, type, content) {
    var a = el('a'), url = URL.createObjectURL(new Blob([content], { type: type }));
    a.href = url;
    a.download = 'socc-' + current.result.file.replace(/\.[^.]*$/, '').replace(/[^\w.+-]+/g, '_') + '.' + ext;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(function () { URL.revokeObjectURL(url); }, 10000);
  }
  function copy() {
    var done = function () { say(t.copied); }, no = function () { say(t.not_copied, true); };
    if (navigator.clipboard) navigator.clipboard.writeText(report()).then(done, no); else no();
  }

  // ---- the file -------------------------------------------------------------------

  function setFiles(files) {
    var d = new DataTransfer();
    files.forEach(function (f) { d.items.add(f); });
    input.files = d.files;
    picked();
  }
  // files chosen because one was missing go to those already there
  var before = [];
  function merge(files) {
    var names = files.map(function (f) { return f.name; });
    return before.filter(function (f) { return names.indexOf(f.name) < 0; }).concat(files);
  }
  function list() { return Array.prototype.slice.call(input.files); }
  var example = '';
  function picked() {
    if (input.files.length && text.value === example) text.value = '';  // it is not what is checked
    before = list();
    chosen.textContent = before.length > 1 ? before.map(function (f) { return f.name; }).join(', ') : '';
    chosen.hidden = before.length < 2;
    say('');
  }
  input.addEventListener('change', function () {
    if (wants && before.length && input.files.length) { wants = false; setFiles(merge(list())); } else picked();
  });
  // a file may be dropped anywhere; without this the browser would open it
  // in place of the page
  var carries = function (e) { return e.dataTransfer && Array.prototype.indexOf.call(e.dataTransfer.types, 'Files') >= 0; };
  document.addEventListener('dragover', function (e) {
    if (carries(e)) { e.preventDefault(); e.dataTransfer.dropEffect = 'copy'; root.classList.add('socc-over'); }
  });
  document.addEventListener('dragleave', function (e) { if (!e.relatedTarget) root.classList.remove('socc-over'); });
  document.addEventListener('drop', function (e) {
    root.classList.remove('socc-over');
    if (!carries(e)) return;
    e.preventDefault();
    var files = Array.prototype.slice.call(e.dataTransfer.files);
    if (files.length) { setFiles(merge(files)); input.scrollIntoView({ block: 'center' }); input.focus({ preventScroll: true }); }
  });

  form.addEventListener('submit', function (e) {
    e.preventDefault();
    if (go.disabled) return;
    var files = list(), max = +root.dataset.max;
    if (!files.length && text.value.trim()) files = [new File([text.value], 'board.dts')];
    lose();
    current = null;
    section.hidden = true;
    ['conflicts', 'pads', 'mainline'].forEach(function (s) { $(s).hidden = true; });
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
  text.addEventListener('keydown', function (e) {
    if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); form.requestSubmit(); }
  });
  Array.prototype.forEach.call(document.querySelectorAll('[data-example]'), function (b) {
    b.addEventListener('click', function () {
      if (go.disabled) return;
      Promise.all(b.dataset.example.split(' ').map(function (u) {
        return fetch(u).then(function (r) { if (!r.ok) throw new Error(u); return r.text(); });
      })).then(function (parts) {
        input.value = '';
        picked();
        text.value = example = parts.join('');
        form.requestSubmit();
      }).catch(function () { say(t.no_start, true); });
    });
  });
  stop.addEventListener('click', function () { drop(); say(t.stopped); go.focus(); });
  form.hidden = false;
  // on a metered line only for a check
  if (!(navigator.connection && navigator.connection.saveData)) {
    var early = false;
    ['pointerover', 'focusin', 'click'].forEach(function (type) {
      form.addEventListener(type, function (e) {
        // a finger over the form may only be scrolling
        if (early || (type === 'pointerover' && e.pointerType !== 'mouse')) return;
        early = true;
        warm();
      });
    });
    document.addEventListener('dragenter', function (e) { if (carries(e)) warm(); });
  }
})();
