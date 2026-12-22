// The check page's worker: Python (Pyodide) with socc in it, away from the
// page so that it stays usable and a check can be stopped.
//
// page.js starts it from a blob: address. A worker started that way has the
// page's Content-Security-Policy, whose connect-src lets it reach this site
// only; one started from its own address would have none, as GitHub Pages
// cannot send the header.

const INCLUDE = /^[ \t]*(?:#[ \t]*include|\/include\/)[ \t]*[<"]([^>"\n]+)[>"]/gm;
let base, index, python, glue;
const packs = {};

const get = async (url) => {
  const r = await fetch(url);
  if (!r.ok) throw new Error(url + ': ' + r.status);
  return r;
};

async function start(indexUrl) {
  base = indexUrl.replace(/[^/]*$/, '');
  index = await (await get(indexUrl)).json();
  const at = base + index.pyodide + '/';
  const { loadPyodide } = await import(at + 'pyodide.mjs');
  python = await loadPyodide({ indexURL: at, lockFileURL: at + 'pyodide-lock.json', packageBaseUrl: at });
  await python.loadPackage(['pyyaml', 'click'], { messageCallback() {} });
  python.unpackArchive(await (await get(base + index.wheel)).arrayBuffer(), 'whl');
  python.FS.writeFile('/home/pyodide/site_check.py', await (await get(new URL('check.py' + new URL(import.meta.url).search, import.meta.url))).text());
  glue = python.pyimport('site_check');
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

async function check({ file, others }) {
  const isDtb = new DataView(file.data).byteLength > 3 && new DataView(file.data).getUint32(0) === 0xd00dfeed;
  const vendor = isDtb ? null : vendorOf([file, ...others]);
  if (vendor && !packs[vendor]) {
    postMessage({ type: 'stage', stage: 'includes', vendor });
    glue.add_pack(python.toPy(new Uint8Array(await (await get(base + index.packs[vendor].file)).arrayBuffer())));
    packs[vendor] = true;
  }
  postMessage({ type: 'stage', stage: 'checking' });
  const own = python.toPy(others.map((o) => [o.name, new Uint8Array(o.data)]));
  const out = JSON.parse(glue.check(file.name, python.toPy(new Uint8Array(file.data)), own, vendor || ''));
  if (out.error) return { type: 'refused', message: out.error, tag: index.tag };
  const r = out.result, soc = index.socs[r.soc];
  const board = r.compatible.map((c) => index.boards[c]).find(Boolean);
  for (const f of r.findings) f.shared = (soc && soc.findings[f.code + ' ' + f.location]) || 0;
  return { type: 'result', result: r, boards: soc ? soc.boards : 0, board, tag: index.tag };
}

onmessage = async (e) => {
  try {
    if (e.data.type === 'start') {
      await start(e.data.index);
      postMessage({ type: 'ready' });
    } else {
      postMessage(await check(e.data));
    }
  } catch (err) {
    console.error(err);
    // of a Python traceback, its last line; Pyodide adds a hint after it
    const lines = String(err && err.message || err).split('\n').filter((l) => l.trim() && !l.includes('setDebug'));
    postMessage({ type: 'failed', starting: e.data.type === 'start', message: lines.pop() });
  }
};
postMessage({ type: 'listening' });
