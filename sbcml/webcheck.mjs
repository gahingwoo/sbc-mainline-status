// Runs the check page's worker under node (webcheck.trial):
//   node webcheck.mjs INDEX TREE...
// and prints its answer for each tree, as a list in one line of JSON.
// The worker is the published one; only what a browser gives it is made here,
// and addresses are paths, as Pyodide takes them under node.
import { readFile } from 'node:fs/promises';
import { basename, dirname, join } from 'node:path';
import { pathToFileURL } from 'node:url';

const [index, ...trees] = process.argv.slice(2);
const waiting = [], answers = [];
const next = () => new Promise((resolve) => (answers.length ? resolve(answers.shift()) : waiting.push(resolve)));
globalThis.onmessage = null;
globalThis.postMessage = (m) => { if (m.type !== 'stage') (waiting.shift() || ((x) => answers.push(x)))(m); };
globalThis.fetch = async (url) => new Response(await readFile(String(url).startsWith('file:') ? new URL(url) : url));

await import(pathToFileURL(join(dirname(index), 'worker.mjs')));
await next(); // listening
const ask = (m) => { const answer = next(); globalThis.onmessage({ data: m }); return answer; };
const out = [await ask({ type: 'start', index })];
if (out[0].type === 'ready') {
  out.pop();
  for (const t of trees) {
    const raw = await readFile(t);
    out.push(await ask({ type: 'check', file: { name: basename(t), data: raw.buffer.slice(raw.byteOffset, raw.byteOffset + raw.byteLength) }, others: [] }));
  }
}
await new Promise((resolve) => process.stdout.write('\n' + JSON.stringify(out) + '\n', resolve));
process.exit(0);
