// Get the check page's Python ready once, instead of in every visitor's
// browser: Python's library as Pyodide has it, and socc, are source files, and
// most of them the page cannot reach.
//   node pycompile.mjs PYODIDE_DIR WHEEL LIBRARY_OUT WHEEL_OUT PAGE_FILE...
// Pyodide itself does it, as a .pyc is good for one version of Python only.
import { readdir, readFile, writeFile } from 'node:fs/promises';
import { pathToFileURL } from 'node:url';
import { join, resolve } from 'node:path';

const [dir, wheel, library, out, ...page] = process.argv.slice(2);
const at = resolve(dir) + '/';
const { loadPyodide } = await import(pathToFileURL(join(at, 'pyodide.mjs')));
// the same input makes the same bytes: sets are in the same order
const python = await loadPyodide({ indexURL: at, env: { PYTHONHASHSEED: '0', HOME: '/home/pyodide' } });
const make = python.runPython(`
import ast, importlib._bootstrap_external as pyc, io, zipfile

# Loaded by name, not by an import statement
KEEP = (*(f"encodings/{n}.py" for n in ("__init__", "aliases", "ascii", "charmap", "cp437", "idna", "latin_1", "punycode",
                                       "raw_unicode_escape", "unicode_escape", "utf_16", "utf_32", "utf_8", "utf_8_sig")), "pyodide/", "_pyodide/", "socc/rules/", "_sysconfigdata", "site.py", "socc/__init__.py")

# Debuggers, test tools, servers and other processes: Python's own files name
# them for what no page does, so only an import in socc or the page counts
NOT_HERE = {"_pyrepl", "bdb", "cmd", "code", "doctest", "ftplib", "getpass", "multiprocessing", "netrc", "pdb", "plistlib", "pydoc",
            "rlcompleter", "runpy", "socketserver", "sysconfig", "tomllib", "unittest", "webbrowser", "xml", "xmlrpc"}

def files(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        return {i.filename: z.read(i) for i in sorted(z.infolist(), key=lambda i: i.filename) if not i.is_dir()}

def imported(name, raw):
    """Every module an import statement names, wherever it stands."""
    here = name.removesuffix(".py").split("/")[:-1]
    for node in ast.walk(ast.parse(raw)):
        if isinstance(node, ast.Import):
            yield from (a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = here[:len(here) - node.level + 1] if node.level else []
            base = ".".join(base + ([node.module] if node.module else []))
            yield base
            yield from (base + "." + a.name for a in node.names)

def reached(have, roots):
    """The files that roots import, and those that these import, and so on."""
    seen, todo = set(), list(roots.items())
    while todo:
        name, raw = todo.pop()
        ours = name.startswith("socc/") or name in roots and "/" not in name
        for module in imported(name, raw):
            parts = module.split(".")
            if parts[0] in NOT_HERE and not ours:
                continue
            for n in range(1, len(parts) + 1):
                for file in ("/".join(parts[:n]) + ".py", "/".join(parts[:n]) + "/__init__.py"):
                    if file in have and file not in seen:
                        seen.add(file)
                        todo.append((file, have[file]))
    return seen

def pack(found, optimize):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, raw in found:
            if name.endswith(".py"):
                code = compile(raw, name, "exec", dont_inherit=True, optimize=optimize)
                name, raw = name + "c", pyc._code_to_hash_pyc(code, bytes(8), False)
            z.writestr(zipfile.ZipInfo(name), raw, zipfile.ZIP_DEFLATED, 9)
    return out.getvalue()

def make(library, wheel, others, page):
    library, wheel, page = files(library.to_py().tobytes()), files(wheel.to_py().tobytes()), dict(page)
    everything = library | wheel
    for raw in others:
        everything |= files(raw.tobytes())
    kept = {n: r for n, r in everything.items() if n.startswith(KEEP)}
    use = reached(everything, page | {n: r for n, r in kept.items() if n.endswith(".py")}) | kept.keys()
    # without docstrings, but for socc, which may show its own
    return (pack([(n, r) for n, r in library.items() if n in use or not n.endswith(".py")], 2),
            pack([(n, r) for n, r in wheel.items() if n in use or not n.endswith(".py") and ".dist-info/" not in n], 0))
make
`);
const read = async (p) => new Uint8Array(await readFile(p));
const others = await Promise.all((await readdir(at)).filter((n) => n.endsWith('.whl')).sort().map((n) => read(join(at, n))));
const texts = Object.fromEntries(await Promise.all(page.map(async (p, i) => ['page' + i + '.py', await readFile(p, 'utf8')])));
const made = make(await read(join(at, 'python_stdlib.zip')), await read(wheel), python.toPy(others), python.toPy(texts)).toJs();
await writeFile(library, made[0]);
await writeFile(out, made[1]);
process.exit(0);
