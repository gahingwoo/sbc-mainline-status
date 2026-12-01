# SBC Mainline

**https://sbc-mainline.gahingwoo.com/**

For each single-board computer, which features the mainline Linux kernel
describes, from which kernel release, and what Armbian ships for it. Every
page is generated from the kernel source tree and armbian/build; nothing on it
is maintained by hand except the list of which device tree nodes make up each
feature.

Boards covered: every arm64 Rockchip board in mainline (PX30, RK3308, RK3326,
RK3328, RK3368, RK3399, RK3528, RK3562, RK3566, RK3568, RK3576, RK3588 and
their variants).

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
  Search, filter by SoC, vendor and Armbian support, sort by any column.
- **A board**: its device tree, photo (from Armbian) and Armbian branches;
  every feature with its state in the latest release, the release it was
  first described in, and each change; **mainline beside Armbian**: the same
  judgement on the device tree each Armbian branch (edge, current, vendor)
  ships, marking where Armbian differs; and the chips on its buses with their
  driver status.
- **A SoC**: when each feature's node entered the SoC device tree and when a
  driver first claimed it, then all its boards against all its features.
- **A vendor (Rockchip)**: its SoCs, and a comparison of every feature across
  them.
- **Find a board**: a few questions (kernel, Armbian, features, SoC), then the
  boards that fit. The answers stay in the page address, so a result can be
  shared.
- **Kernel releases**: per release, the boards that arrived and the features
  that became described.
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
| apt.armbian.com | The kernel version each branch ships today, and that kernel's own packages: its device trees and the drivers it builds |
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

`.github/workflows/update.yml` runs twice a day and needs nobody. It scans any
kernel release not yet in `cache/` (released tags never change, so each is
scanned once), reads armbian/build and the Armbian apt index again, rebuilds
`boards.json`, commits what changed and publishes the site to GitHub Pages.

The conclusions (described, partial, since which release) are judged afresh
on every run. What is cached is the raw material: each release's compiled
device trees and driver list, and each Armbian kernel package's. Every cache
file records a fingerprint of the code that extracted it
(`sbcml/fingerprint.py`); when that code changes, the next run extracts
everything again. Once a week (Sunday 01:47 UTC), and whenever the workflow
is started by hand with **full rescan** ticked, everything is extracted again
from nothing and compared with the cache; a difference shows as a warning and
the fresh result replaces it.

What would otherwise need a person is handled in code:

- a kernel tag that cannot be fetched today stays uncached and is retried the
  next day;
- a device tree label renamed upstream is resolved by its node path;
- a SoC without a feature map of its own (one new to mainline) is judged by
  `features/_generic.yaml`, and its page says so;
- if armbian/build or the apt index cannot be read, the previous Armbian data
  is kept and dated while the kernel side keeps updating.

Problems appear as warnings in the run log. Only a failing unit test, a bug in
this code, stops a run before it commits or publishes.

## Layout

| Path | |
|---|---|
| `sbcml/` | The generator: kernel fetch, device tree compile and read, driver index, judging, Armbian, `boards.json`, pages |
| `features/` | Feature maps, one per SoC |
| `cache/` | One file per kernel release, scanned once; `cache/armbian/` one per Armbian kernel package version |
| `data/` | `boards.json` and `changelog.json` |
| `web/` | Stylesheet, script and the PatternFly CSS the pages use (`tools/patternfly/build.sh` rebuilds it) |
| `tests/` | Unit tests |

## Licence

GPL-2.0. See [LICENSE](LICENSE).

## Wrong result?

Open an issue on this repository with the board and the feature, or write to
gahing@gahingwoo.com.
