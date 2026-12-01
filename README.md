# SBC Mainline

**https://blog.gahingwoo.com/sbc-mainline-status/**

For each single-board computer, which features the mainline Linux kernel
describes, from which kernel release, and what Armbian ships for it. Every
page is generated from the kernel source tree and armbian/build; nothing on it
is maintained by hand except the list of which device tree nodes make up each
feature.

Boards covered: Rockchip RK3576, RK3588, RK3588S and RK3582.

## What "described" means

A feature is **described** on a board when the board's final device tree, as
the kernel builds it, enables every node the feature needs, and an in-tree
driver claims each of those nodes. **Partial** means the feature's own node is
enabled but something it depends on is disabled or has no driver. **Not
enabled** means the SoC has the node and this board leaves it off.

Described is not the same as works. Firmware, userspace libraries and bugs are
outside what the source can show, and the site says so wherever it matters.

## What each page shows

- **Boards**: every board with a mainline device tree, the release it arrived
  in, how many of its features are described, and its Armbian branches.
  Search and filter by SoC, vendor and Armbian support.
- **A board**: its device tree and compatible strings; each Armbian branch
  with the kernel version Armbian currently ships and whether that is mainline
  plus patches or a vendor kernel; and every feature with its state in the
  latest release, the release it was first described in, and each change.
- **A SoC**: all its boards against all its features in the latest release.
- **Method**: the rules above and where the data comes from.

The site is in English and Chinese.

## Data

`data/boards.json` is what the pages are built from, and it is meant to be
used by others: one record per board with its features per release and its
Armbian branches, plus the Armbian boards that have no mainline device tree.
It carries a `schema` number that changes on any incompatible change.
`data/changelog.json` lists what changed each time the data moved: a new
kernel release, boards added or removed, feature states, Armbian kernel
versions.

Both are published with the site under `/data/`.

## Where the data comes from

| Source | What is read |
|---|---|
| torvalds/linux release tags | Each board `.dts` compiled with `cc -E` and `dtc` as `make dtbs` does; every `compatible` claimed by a driver under `drivers/` and `sound/` |
| armbian/build | Boards, branches and maintainers through Armbian's own `board-inventory.py`; which kernel package each branch uses from the family files |
| apt.armbian.com | The kernel version each branch ships today |
| `features/<soc>.yaml` | Which device tree nodes make up each feature (the hand-written part) |
| `overrides.yaml` | Armbian boards that cannot be linked to their mainline device tree by name |

## Running it

Needs Python 3, `git`, a C compiler (for `cc -E`) and `dtc`.

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m sbcml scan --since v6.1          # kernel releases -> cache/
.venv/bin/python -m sbcml build --armbian PATH       # armbian/build checkout -> data/boards.json
.venv/bin/python -m sbcml render                     # -> site/
```

Other commands: `judge` prints one board's feature table in the terminal,
`match` shows how Armbian boards were linked, `lint` checks the feature maps
against renamed device tree labels, and `kcheck` checks the result against an
unpacked distribution kernel package (which drivers are really built, and how
its device trees differ from mainline).

## How it stays current

`.github/workflows/update.yml` runs every day. It scans any kernel release not
yet in `cache/` (released tags never change, so each is scanned once), reads
armbian/build and the Armbian apt index again, rebuilds `boards.json`,
commits what changed and publishes the site to GitHub Pages. If any step
fails, for example because Armbian changed its configuration format, nothing
is committed or published and the site keeps its last good data.

## Layout

| Path | |
|---|---|
| `sbcml/` | The generator: kernel fetch, device tree compile and read, driver index, judging, Armbian, `boards.json`, pages |
| `features/` | Feature maps, one per SoC |
| `cache/` | One file per kernel release, scanned once |
| `data/` | `boards.json` and `changelog.json` |
| `web/` | Stylesheet, script and the PatternFly CSS the pages use (`tools/patternfly/build.sh` rebuilds it) |
| `tests/` | Unit tests |

## Licence

GPL-2.0. See [LICENSE](LICENSE).

## Wrong result?

Open an issue on this repository with the board and the feature, or write to
gahing@gahingwoo.com.
