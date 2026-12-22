// The check page's worker: Python (Pyodide) with socc in it, away from the
// page so that it stays usable and a check can be stopped.
//
// page.js starts it from a blob: address. A worker started that way has the
// page's Content-Security-Policy, whose connect-src lets it reach this site
// only; one started from its own address would have none, as GitHub Pages
// cannot send the header.
//
// A check is answered first with socc's findings. Conflicts, pads and the
// comparison with mainline are asked for after that, one at a time, so that a
// new check never waits for more than one of them.

const INCLUDE = /^[ \t]*(?:#[ \t]*include|\/include\/)[ \t]*[<"]([^>"\n]+)[>"]/gm;
let base, index, python, glue, more, last;
const packs = {}, boards = {};

// The files that Python starts from, all asked for at once: one after the
// other, as each names the next, they take as many round trips. Whoever wants
// one of them, Pyodide too, gets the answer that is on its way.
const early = {};
const real = globalThis.fetch;
globalThis.fetch = (url, ...rest) => {
  const answer = early[url];
  delete early[url];
  return answer || real.call(globalThis, url, ...rest);
};
let total = 0, had = 0, told = 0;
function counted(r) {
  const seen = new TransformStream({
    transform(part, out) {
      had += part.byteLength;
      const percent = Math.min(99, Math.floor(100 * had / total));
      if (percent >= told + 5) { told = percent; postMessage({ type: 'loaded', percent }); }
      out.enqueue(part);
    },
  });
  return new Response(r.body.pipeThrough(seen), r);
}
function hurry(files) {
  for (const [url, size] of Object.entries(files)) {
    if (url.endsWith('.whl')) {  // Pyodide asks for these with their hash: from the browser's store then
      real.call(globalThis, url).then((r) => r.arrayBuffer()).catch(() => {});
      continue;
    }
    total += size;
    early[url] = real.call(globalThis, url).then((r) => (r.ok && r.body ? counted(r) : r));
    early[url].catch(() => {});  // reported to whoever wants it
  }
}

const get = async (url) => {
  const r = await fetch(url);
  if (!r.ok) throw new Error(url + ': ' + r.status);
  return r;
};
const bytes = async (url) => python.toPy(new Uint8Array(await (await get(url)).arrayBuffer()));
const own = (o, k) => (o && Object.prototype.hasOwnProperty.call(o, k) ? o[k] : undefined);

async function module(file, name) {
  const url = new URL(file + new URL(import.meta.url).search, import.meta.url);
  python.FS.writeFile('/home/pyodide/' + name + '.py', await (await get(url)).text());
  return python.pyimport(name);
}

async function start(indexUrl, files) {
  base = indexUrl.replace(/[^/]*$/, '');
  if (files) hurry(files);
  index = await (await get(indexUrl)).json();
  const at = base + index.pyodide + '/';
  if (files) import(at + 'pyodide.asm.mjs').catch(() => {});
  const { loadPyodide } = await import(at + 'pyodide.mjs');
  python = await loadPyodide({ indexURL: at, stdLibURL: base + index.python, lockFileURL: at + 'pyodide-lock.json', packageBaseUrl: at });
  await python.loadPackage(['pyyaml', 'click'], { messageCallback() {} });
  python.unpackArchive(await (await get(base + index.wheel)).arrayBuffer(), 'zip');
  glue = await module('check.py', 'site_check');
}

// the chip maker whose directory has most of the files these include
function vendorOf(files) {
  const names = new Set();
  for (const f of files) {
    for (const m of new TextDecoder().decode(f.data).matchAll(INCLUDE)) names.add(m[1]);
  }
  if (!names.size) return null;
  let best = '', most = 0;
  for (const [vendor, pack] of Object.entries(index.packs)) {
    const have = new Set(pack.names);
    let n = 0;
    for (const name of names) if (have.has(name) || name.startsWith('arm64/' + vendor + '/')) n++;
    if (n > most) { most = n; best = vendor; }
  }
  // headers alone (dt-bindings) are the same in every pack
  return best || Object.keys(index.packs).find((v) => [...names].some((n) => n.includes('/' + v + '/') || n.includes('/' + v + ','))) || 'rockchip';
}

async function load(vendor) {
  if (!vendor || packs[vendor]) return;
  postMessage({ type: 'stage', stage: 'includes', vendor });
  glue.add_pack(await bytes(base + index.packs[vendor].file));
  packs[vendor] = true;
}

async function check({ file, others }) {
  const isDtb = new DataView(file.data).byteLength > 3 && new DataView(file.data).getUint32(0) === 0xd00dfeed;
  const vendor = isDtb ? null : vendorOf([file, ...others]);
  last = null;
  await load(vendor);
  postMessage({ type: 'stage', stage: 'checking' });
  const job = [file.name, python.toPy(new Uint8Array(file.data)), python.toPy(others.map((o) => [o.name, new Uint8Array(o.data)])), vendor || ''];
  const out = JSON.parse(glue.check(...job));
  if (out.error) return { type: 'refused', message: out.error, missing: out.missing, tag: index.tag };
  const r = out.result, soc = own(index.socs, r.soc);
  const compatible = r.compatible.find((c) => own(index.boards, c));
  const known = new Set(own(index.known, compatible) || []);
  for (const f of r.findings) {
    const key = f.code + ' ' + f.location;
    f.known = known.has(key);
    f.shared = own(soc && soc.findings, key) || 0;
    f.of = soc ? soc.boards : 0;
    f.soc = r.soc;
  }
  last = { job, compatible, known, soc: r.soc, bsp: !!r.vendor_tree && r.tested, started: false };
  // an overlay has no board of its own, and a tree with parts missing would
  // only be reported to differ
  const whole = index.more && !r.overlay && !r.missing;
  const steps = whole ? [...(r.tested ? ['conflicts'] : []), ...(compatible && vendorOfBoard(compatible) ? ['mainline'] : []), 'pads'] : [];
  return { type: 'result', result: r, board: compatible && index.boards[compatible], steps, tag: index.tag };
}

const vendorOfBoard = (c) => Object.keys(index.more.packs).find((v) => index.more.packs[v].boards.includes(c) && index.packs[v]);

async function part(step) {
  if (!more) more = await module('more.py', 'site_more');
  if (!last.started) { more.start(...last.job); last.started = true; }
  if (step !== 'mainline') {
    const got = JSON.parse(more.part(step));
    for (const f of (step === 'conflicts' && got && got.findings) || []) {
      // on how many of mainline's boards of this SoC it is, or of another
      // whose trees have the same nodes
      const n = own(index.more.conflicts, f.key) || {};
      f.soc = own(n, last.soc) ? last.soc : Object.keys(n).sort((a, b) => n[b] - n[a])[0];
      f.shared = f.soc ? n[f.soc] : 0;
      f.of = f.soc && index.socs[f.soc] ? index.socs[f.soc].boards : 0;
      f.known = last.known.has(f.key);
    }
    return got;
  }
  const vendor = vendorOfBoard(last.compatible);
  await load(vendor);
  if (!boards[vendor]) {
    const { file, info } = index.more.packs[vendor];
    const [dts, about] = await Promise.all([bytes(base + file), get(base + info).then((r) => r.text())]);
    more.add_boards(vendor, dts, about);
    boards[vendor] = true;
  }
  return JSON.parse(more.part('mainline', last.compatible, vendor, last.bsp));
}

onmessage = async (e) => {
  const { type, step } = e.data;
  try {
    if (type === 'start') {
      await start(e.data.index, e.data.files);
      postMessage({ type: 'ready' });
    } else if (type === 'more') {
      postMessage({ type: 'more', step, data: await part(step) });
    } else {
      postMessage(await check(e.data));
    }
  } catch (err) {
    console.error(err);
    // of a Python traceback, its last line; Pyodide adds a hint after it
    const lines = String(err && err.message || err).split('\n').filter((l) => l.trim() && !l.includes('setDebug'));
    // a part that raised is left out; if Python itself is lost, so is the worker
    if (type === 'more' && err instanceof python.ffi.PythonError) postMessage({ type: 'more', step, data: null, failed: true });
    else postMessage({ type: 'failed', starting: type === 'start', step, message: lines.pop() });
  }
};
postMessage({ type: 'listening' });
