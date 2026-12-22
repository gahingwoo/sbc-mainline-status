"""SBC Mainline command line.

    python -m sbcml scan     [--since v6.13] [--tag vX.Y ...]
    python -m sbcml judge    --soc rk3576 [--board rockchip/rk3576-rock-4d.dts]
    python -m sbcml match
    python -m sbcml calibrate --soc rk3576
    python -m sbcml lint     [--soc rk3588]
    python -m sbcml kcheck   --image DIR --tag v7.3 [--dtb DIR]
    python -m sbcml build    --armbian ~/build      # -> data/boards.json
    python -m sbcml render                          # -> site/
    python -m sbcml cachediff                       # after a full rescan
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .log import warn

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "work"
CACHE = ROOT / "cache"

# What is scanned: every board .dts under these vendor directories.
# The kernel's arch/arm64/boot/dts directories this site covers, every board
# in each (phones, laptops and tablets are left out by their chassis-type).
VENDORS = ["rockchip", "allwinner", "amlogic", "broadcom", "mediatek", "ti", "freescale", "cix", "qcom", "nvidia"]
SCOPES = [(v, ["*"]) for v in VENDORS]


def cmd_scan(a: argparse.Namespace) -> int:
    from . import kernel as K
    from .scan import scan_tag

    if not a.tag:
        # older releases: only which .dts files each has, for "in mainline since"
        from .history import update
        try:
            older = [t for t in K.remote_release_tags("v4.0") if K.tag_key(t) < K.tag_key(a.since)]
            for vendor in VENDORS:  # one listing per vendor directory
                update(CACHE / f"dts-history-{vendor}.json", older, vendor)
        except Exception as ex:  # noqa: BLE001 - boards read "or earlier" meanwhile
            warn(f"dts history not updated ({type(ex).__name__}: {ex})")
    tags = a.tag or K.remote_release_tags(a.since)
    # each release's date, for the boards' feeds: from the tag's commit,
    # once per tag, kept in cache/release-dates.json (not part of the scan)
    try:
        from .history import release_dates
        release_dates(CACHE / "release-dates.json", tags)
    except Exception as ex:  # noqa: BLE001 - feeds carry no date for it meanwhile
        warn(f"release dates not updated ({type(ex).__name__}: {ex})")
    for tag in tags:
        for vendor, socs in SCOPES:
            try:
                scan_tag(WORK / "linux", tag, vendor, socs, CACHE, force=a.force)
            except Exception as ex:  # noqa: BLE001 - a tag that cannot be fetched today is tried again tomorrow
                warn(f"{tag} not scanned ({type(ex).__name__}: {ex}); it is retried next run")
    if not a.tag:
        scan_next()
        # a feature map for each SoC no map in features/ covers yet
        try:
            from .derive import update as derive_update
            derive_update(ROOT, CACHE)
        except Exception as ex:  # noqa: BLE001 - the generic map judges those boards meanwhile
            warn(f"derived feature maps not updated ({type(ex).__name__}: {ex})")
        # each SoC's spec at the newest release, kept apart from the scan
        try:
            from .spec import update as spec_update
            spec_update(ROOT, CACHE)
        except Exception as ex:  # noqa: BLE001 - SoC pages keep the previous spec meanwhile
            warn(f"SoC spec not updated ({type(ex).__name__}: {ex})")
        # each board's #include tree at the newest release, also apart
        try:
            from .includes import update as includes_update
            includes_update(ROOT, CACHE)
        except Exception as ex:  # noqa: BLE001 - board pages keep the previous tree meanwhile
            warn(f"device tree includes not updated ({type(ex).__name__}: {ex})")
    return 0


def scan_next() -> None:
    """linux-next's newest tag, scanned the same way into work/next (not
    committed: it changes every day). Build compares it with the latest
    release for the next-release preview."""
    from . import kernel as K
    from .scan import scan_tag
    out = WORK / "next"
    try:
        tag = K.latest_next_tag()
        K.checkout(WORK / "linux", tag, remote="next")
        for old in out.glob("next-*.json.gz"):
            if old.name != f"{tag}.json.gz":
                old.unlink()
        for vendor, socs in SCOPES:
            scan_tag(WORK / "linux", tag, vendor, socs, out)
    except Exception as ex:  # noqa: BLE001 - the preview is left out this run
        warn(f"linux-next not scanned ({type(ex).__name__}: {ex}); no preview this run")


def cmd_judge(a: argparse.Namespace) -> int:
    from .judge import judge_soc, map_path, print_matrix

    res = judge_soc(CACHE, map_path(ROOT, a.soc))
    for board, matrix in res["boards"].items():
        if a.board and board != a.board:
            continue
        print_matrix(board, matrix, res["features"], res["tags"], changes_only=not a.all_tags)
    return 0


def cmd_match(a: argparse.Namespace) -> int:
    from .match import run_match

    return run_match(ROOT, CACHE, Path(a.armbian) if a.armbian else WORK / "armbian-build")


def cmd_calibrate(a: argparse.Namespace) -> int:
    from .calibrate import run_calibrate

    return run_calibrate(ROOT, CACHE, a.soc)


def cmd_lint(a: argparse.Namespace) -> int:
    from .judge import map_files
    from .lint import run_lint

    socs = [a.soc] if a.soc else sorted(p.stem for p in map_files(ROOT))
    return max(run_lint(ROOT, CACHE, s) for s in socs)


def cmd_kcheck(a: argparse.Namespace) -> int:
    from .kcheck import run_kcheck

    return run_kcheck(ROOT, CACHE, WORK, Path(a.image), a.tag, Path(a.dtb) if a.dtb else None)


def cmd_build(a: argparse.Namespace) -> int:
    from .armbian import fetch_apt_index
    from .build import build_boards, write_boards

    apt = Path(a.apt_index) if a.apt_index else WORK / f"apt-{a.dist}-Packages.gz"
    if not a.apt_index and (a.refresh or not apt.exists()):
        WORK.mkdir(exist_ok=True)
        try:
            fetch_apt_index(apt, a.dist)
        except Exception as ex:  # noqa: BLE001 - build keeps the previous kernel versions
            warn(f"could not fetch the Armbian apt index ({ex}); kernel versions are kept from the last run")
    socs = [s for _, ss in SCOPES for s in ss]
    data = build_boards(ROOT, CACHE, Path(a.armbian) if a.armbian else WORK / "armbian-build", apt, socs,
                        force_armbian=a.force_armbian)
    out = ROOT / "data/boards.json"
    dp = data.pop("driver_patches", None)
    if dp is not None:
        (ROOT / "data/driver-patches.json").write_text(json.dumps(dp, indent=1, sort_keys=True) + "\n")
    prev = write_boards(out, data)
    from .zhterms import update as zh_update
    zh_update(CACHE, [b["model"] or "" for b in data["boards"]] + [x.get("name") or "" for x in data["armbian_only"]]
              + [b.get("vendor") or "" for b in data["boards"]])
    if prev is None:
        print("boards.json unchanged")
    elif prev:  # not the first build: log what moved
        from .changes import append, diff, is_empty

        entry = diff(prev, data)
        if not is_empty(entry):
            append(ROOT / "data/changelog.json", entry, data["generated"][:10])
            print(f"changelog: {sum(len(entry.get(k, [])) for k in ('boards_added', 'boards_removed', 'features', 'armbian_kernels'))} changes")
    n_arm = sum(1 for b in data["boards"] if b["armbian"])
    print(f"{out.name}: {len(data['boards'])} mainline boards ({n_arm} with Armbian), "
          f"{len(data['armbian_only'])} Armbian-only, latest {data['sources']['latest_tag']}")
    return 0


def cmd_socc(a: argparse.Namespace) -> int:
    """Keep socc and its results current (socc.py), and have ready what the
    check page needs. It never fails the run: whatever goes wrong is a
    warning, and what is online stays."""
    from . import kernel as K
    from . import socc, soccmore, webcheck

    def checkout(tag: str) -> Path:
        if a.linux:
            return Path(a.linux)
        K.checkout(WORK / "linux", tag)
        return WORK / "linux"

    try:
        data = json.loads((ROOT / "data/boards.json").read_text())
        done = socc.update(ROOT, WORK, checkout, data["sources"]["latest_tag"], [b["dts"] for b in data["boards"]])
        print("cache/socc written" if done else "cache/socc unchanged")
    except Exception as ex:  # noqa: BLE001 - see above
        warn(f"socc was not run, its last results are kept: {type(ex).__name__}: {ex}")
    try:
        online = socc.load(ROOT)
        if online and "packs" in online:
            webcheck.prepare(ROOT, WORK, online, checkout)
    except Exception as ex:  # noqa: BLE001 - see above
        warn(f"the check page is not updated: {type(ex).__name__}: {ex}")
        return 0
    try:
        if online and "packs" in online:
            print("conflicts and pads " + ("written" if soccmore.update(ROOT, WORK, checkout, online) else "unchanged"))
    except Exception as ex:  # noqa: BLE001 - see above
        warn(f"no new conflicts and pads: {type(ex).__name__}: {ex}")
    return 0


def cmd_pagedates(a: argparse.Namespace) -> int:
    """Render to a scratch directory and note which pages changed (sbcml/pagedates.py)."""
    import tempfile
    from . import pagedates
    from .render import render

    day = json.loads((ROOT / "data/boards.json").read_text())["generated"][:10]
    with tempfile.TemporaryDirectory() as tmp:
        render(ROOT, Path(tmp) / "site")
        old = pagedates.load(ROOT / "data")
        new = pagedates.update(old, Path(tmp) / "site", day)
    pagedates.save(ROOT / "data", new)
    print(f"{sum(old.get(rel) != row for rel, row in new.items())} of {len(new)} pages changed")
    return 0


def cmd_render(a: argparse.Namespace) -> int:
    from .render import render

    out = Path(a.out) if a.out else ROOT / "site"
    n = render(ROOT, out, a.report_url)
    print(f"wrote {n} pages to {out}")
    return 0


def main(argv: list[str] | None = None) -> int:
    # The kernel, armbian/build and OpenWrt checkouts are blobless: git show
    # and git archive fetch a missing file on demand, with no timeout of
    # ours. One such fetch stalled for two hours (run 47650804510) until the
    # job timed out. Git aborts an HTTP transfer slower than this for this
    # long, so a stall fails the call instead of the run.
    os.environ.setdefault("GIT_HTTP_LOW_SPEED_LIMIT", "1000")  # bytes/s
    os.environ.setdefault("GIT_HTTP_LOW_SPEED_TIME", "120")  # seconds
    p = argparse.ArgumentParser(prog="sbcml")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("scan", help="scan kernel release tags into cache/")
    s.add_argument("--since", default="v6.13")
    s.add_argument("--tag", action="append")
    s.add_argument("--force", action="store_true", help="scan every tag again, ignoring cache/")
    s.set_defaults(fn=cmd_scan)

    j = sub.add_parser("judge", help="print feature x kernel-version matrix")
    j.add_argument("--soc", default="rk3576")
    j.add_argument("--board")
    j.add_argument("--all-tags", action="store_true", help="show every tag, not just ones where something changed")
    j.set_defaults(fn=cmd_judge)

    m = sub.add_parser("match", help="link Armbian boards to mainline dts")
    m.add_argument("--armbian", help="path to an armbian/build checkout")
    m.set_defaults(fn=cmd_match)

    c = sub.add_parser("calibrate", help="compare judgements with hand-tested results")
    c.add_argument("--soc", default="rk3576")
    c.set_defaults(fn=cmd_calibrate)

    li = sub.add_parser("lint", help="find renamed or unknown labels in feature maps")
    li.add_argument("--soc")
    li.set_defaults(fn=cmd_lint)

    k = sub.add_parser("kcheck", help="check described features against a built kernel package")
    k.add_argument("--image", required=True, help="unpacked linux-image .deb (dir containing lib/modules and boot/)")
    k.add_argument("--tag", required=True, help="mainline release the kernel is based on, e.g. v7.3")
    k.add_argument("--dtb", help="dir of the distro's compiled rockchip/*.dtb, to diff against mainline")
    k.set_defaults(fn=cmd_kcheck)

    b = sub.add_parser("build", help="generate data/boards.json")
    b.add_argument("--armbian", help="path to an armbian/build checkout")
    b.add_argument("--apt-index", help="Armbian Packages.gz to use instead of fetching")
    b.add_argument("--force-armbian", action="store_true",
                   help="fetch and reduce every Armbian kernel package again, ignoring cache/armbian")
    b.add_argument("--dist", default="noble", help="Armbian apt dist whose index to fetch")
    b.add_argument("--refresh", action="store_true", help="re-fetch the apt index")
    b.set_defaults(fn=cmd_build)

    dv = sub.add_parser("derive", help="derive feature maps from the kernel and compare with features/*.yaml")
    dv.add_argument("--emit", metavar="VENDOR", help="write derived maps for a vendor directory's SoC families to features/")
    dv.set_defaults(fn=lambda a: (__import__("sbcml.derive", fromlist=["run_emit"]).run_emit(ROOT, CACHE, a.emit) if a.emit
                                  else __import__("sbcml.derive", fromlist=["run_derive"]).run_derive(ROOT, CACHE)))
    cd = sub.add_parser("cachediff", help="after a full rescan: cache files whose content differs from HEAD")
    cd.add_argument("--exclude", action="append", default=[], help="a cache path to leave out (news, not a rescan)")
    cd.set_defaults(fn=lambda a: __import__("sbcml.cachediff", fromlist=["run"]).run(ROOT, a.exclude))
    so = sub.add_parser("socc", help="look for contradictions in mainline's boards with the newest socc")
    so.add_argument("--linux", help="a kernel tree at the newest release (default: work/linux)")
    so.set_defaults(fn=cmd_socc)
    pd = sub.add_parser("pagedates", help="note in data/page-dates.json which pages changed, for the sitemap")
    pd.set_defaults(fn=cmd_pagedates)
    r = sub.add_parser("render", help="render the static site from data/boards.json")
    r.add_argument("--out", help="output directory (default: site/)")
    r.add_argument("--report-url", help="where readers report a wrong result (e.g. the repo's new-issue URL)")
    r.set_defaults(fn=cmd_render)

    a = p.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
