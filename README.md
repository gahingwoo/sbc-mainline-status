# SBC Mainline

**https://sbc-mainline.gahingwoo.com/**

For each single-board computer, which features the mainline Linux kernel
describes, from which kernel release, and what Armbian ships for it. Every
page is generated from the kernel source tree, armbian/build and a few public
services; nothing on it is maintained by hand except the list of which device
tree nodes make up each feature (`features/`).

Boards covered: every arm64 board in mainline's `rockchip/`, `allwinner/`,
`amlogic/`, `broadcom/`, `mediatek/`, `ti/`, `freescale/`, `cix/`, `qcom/` and `nvidia/` device tree directories (Rockchip PX30, RK3308,
RK3326, RK3328, RK3368, RK3399, RK3528, RK3562, RK3566, RK3568, RK3576,
RK3588; Allwinner A64, H5, H6, H616/H618/H700, A100/A133,
A523/A527/T527/H728; Amlogic, 18 SoC families; Broadcom BCM2837, BCM2711,
BCM2712, the Raspberry Pi 3, 4 and 5; MediaTek router boards such as the
Banana Pi R3 and R4 and OpenWrt One, Genio boards, evaluation boards; TI K3:
BeagleBoard's BeaglePlay, BeagleY-AI and BeagleBone AI-64, TI's SK and EVM
boards, and the SoMs on their carriers; NXP i.MX 8, i.MX 9, Layerscape and
S32 boards, most of them SoMs on carriers; CIX Sky1: Radxa Orion O6 and
Orange Pi 6 Plus; Qualcomm: Dragonboards, RB robotics kits, Radxa Dragon Q6A,
RUBIK Pi 3, Arduino UNO Q, IoT EVKs, IPQ router reference boards; NVIDIA: Jetson developer kits from TX1 and Nano to
Orin and Thor). Phones,
tablets, laptops and handheld consoles are left out: by their own
`chassis-type`, or, in trees that do not set it, because the tree describes a
battery (plain or smart), a Chromebook's keyboard, a game controller or a
screen made for the device, a built-in keyboard, touchpad or touchscreen
(hid-over-i2c), a screen the bootloader lights, or a panel backlight. One that
Armbian builds for (Pinebook Pro, a few handhelds) has a page all the same.
Retail routers stay: people run their own kernels on them too.

Boards that Armbian supports and mainline has no device tree for are under
`/armbian/`, each with what mainline still lacks: the device tree alone, some
features, or the SoC. They are judged on the trees in Armbian's kernel
packages. When one reaches mainline, its page and its feed lead to the new one.

## What "described" means

A feature is **described** on a board when the board's final device tree, as
the kernel builds it, enables every node the feature needs, and an in-tree
driver claims each of those nodes. **Partial** means the feature's own node is
enabled but something it depends on is disabled or has no driver. **Not
enabled** means the SoC has the node and this board leaves it off.

Described is not the same as works. Firmware, userspace libraries and bugs are
outside what the source can show, and the site says so wherever it matters.
For the boards KernelCI boots in its labs, the board page gives their boots
over the last 30 days: the one sign on the site that a board runs.

## What each page shows

- **Boards**: every board with a mainline device tree, the release it arrived
  in, the share of its SoC's features it describes, and its Armbian branches.
  Search, filter by SoC, vendor, Armbian support and what the kernel source
  check found, sort by any column. Below
  it, the Armbian boards that could not be paired with a mainline tree, each
  with the reason.
- **A board**: its device tree, photo (from Armbian), Armbian branches and,
  where there are any, KernelCI boots; every feature with its state in the
  latest release, the release it was first described in, and each change;
  **mainline beside Armbian**: the same judgement on the device tree each
  Armbian branch (edge, current, vendor) ships, edge and current held against
  mainline at the release their kernel is based on, every Partial, no-node or
  not-comparable cell linked to its reason; the chips on its buses with their
  driver status; a **linux-next preview** when the next release is likely to
  change something; a **badge** for the board's README; an **RSS feed**.
- **Kernel source check** (on each board page): the errors
  [socc](https://github.com/gahingwoo/SoC-Consistency) finds in the board's
  mainline tree, and devices that claim the same registers or the same
  interrupt of the SoC, as problems of the kernel source; a SoC socc has no
  data of is "not checked", and a board without errors is not said to work.
- **Pads in use** (Rockchip boards): each pad an enabled device selects or
  names as GPIO, with its function, pull, drive strength and user.
- **A SoC**: when each feature's node entered the SoC device tree and when a
  driver first claimed it, then all its boards against all its features, on
  mainline or on any Armbian branch.
- **A vendor** (Rockchip, Allwinner, Amlogic, Broadcom, MediaTek, Texas Instruments, NXP, CIX, Qualcomm, NVIDIA): its SoCs, and every
  feature compared across them. Most Raspberry Pi users run the Raspberry Pi
  kernel; the Broadcom page says so, and covers mainline only.
- **Compare boards**: two or three side by side, on mainline or an Armbian
  branch, from a compare list kept in the browser.
- **Data and badges**: the README badge, feeds and data files, among them one
  JSON file per board (data/board/<board>.json); the compare page downloads
  the chosen boards together.
- **OpenWrt** (on each board page, and a home filter): the OpenWrt devices
  (its main branch) that build the board's mainline tree, their target and
  kernel, and whether OpenWrt carries its own copy of the tree; and the
  device tree patches its targets apply, followed as Armbian's are.
- **Armbian's patches** (on each board page): the device tree patches
  Armbian's mainline-based kernels apply to the board's files, and where each
  stands: already in mainline, in linux-next, on a mailing list (patchwork's
  state, with the lore link), or only in Armbian.
- **Find a board**: a few questions (kernel, Armbian, features, SoC), then the
  boards that fit. With an Armbian kernel asked for, features are checked on
  that kernel's own tree. The answers stay in the page address.
- **Kernel releases**: per release, the boards that arrived and the features
  that became described; first, a preview of the next release from
  linux-next, marked unreleased.
- **Check a device tree** (`check/`): socc on the reader's own .dts or .dtb, in
  the browser (Pyodide in a worker; the file is not uploaded, and a
  Content-Security-Policy keeps the page to this site). The board need not be
  in mainline. What mainline has too, in its own file of the board or on most
  boards of the SoC, is folded away. Below the findings: address and
  interrupt conflicts, what differs from mainline's tree of the board, and the
  pads. On a SoC socc was not tried on, findings are shown only on request and
  with a warning; of a vendor kernel's tree only the chips are compared. The
  report can be copied, or saved as text, JSON or SARIF.
- **Method**: the rules, how "in mainline since" is reckoned, what the counts
  are out of, how Armbian boards are paired, and what is checked.
- **Search** (masthead): boards (also by their Armbian names), SoCs, releases
  and pages.

The site is in English and Chinese.

## Data

`data/boards.json` is what the pages are built from, and it is meant to be
used by others: one record per board with its features per release, its
Armbian branches (each judged on its own tree, with the reasons), its KernelCI
boots, plus the unpaired Armbian boards and the linux-next preview. It carries
a `schema` number that changes on any incompatible change.
`data/changelog.json` lists what changed each time the data moved.

Also published: `data/search-<lang>.json` (the search index),
`badge/<board>.svg` (a README badge, e.g. `mainline v7.3 | 19/26 described`),
`feed/<board>.xml` and `zh/feed/<board>.xml` (RSS per board),
`sitemap.xml` (each page with the day its content last changed, kept in
`data/page-dates.json`).

## Where the data comes from

| Source | What is read |
|---|---|
| torvalds/linux release tags | Each board `.dts` compiled with `cc -E` and `dtc` as `make dtbs` does; every `compatible` claimed by a driver under `drivers/` and `sound/` (`.c` and `.h`) |
| GitHub API (torvalds/linux) | Which `.dts` files releases v4.0 to v6.0 have, for "in mainline since"; each release's date, for the feeds. Listed once per release |
| linux-next | The newest `next-YYYYMMDD` tag, scanned the same way each run, for the preview (not committed) |
| armbian/build | Boards, branches and maintainers through Armbian's own `board-inventory.py`; which kernel package each branch uses from the family files |
| apt.armbian.com | The kernel version each branch ships today, and that kernel's own packages: its device trees and the drivers it builds (from its module lists and its kernel image) |
| U-Boot (u-boot/u-boot) | `CONFIG_DEFAULT_DEVICE_TREE` of an Armbian board's `BOOTCONFIG`, to pair boards whose file names no tree |
| KernelCI dashboard | Boots and tests per hardware platform over 30 days |
| `features/<soc>.yaml` | Which device tree nodes make up each feature (the hand-written part) |
| Pyodide, at a fixed version (`sbcml/webcheck.py`) | Python for the check page, served from the site itself |
| PyPI | The newest release of socc: contradictions inside each board's tree at the newest kernel release |
| `overrides.yaml` | The few pairings Armbian's and U-Boot's data cannot give (a board sold under two names) |

## Running it

Needs Python 3, `git`, a C compiler (for `cc -E`) and `dtc`.

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m sbcml scan --since v6.1          # kernel releases (and linux-next) -> cache/, work/next
.venv/bin/python -m sbcml build --armbian PATH       # armbian/build checkout -> data/boards.json
.venv/bin/python -m sbcml socc                       # -> cache/socc/ (optional)
.venv/bin/python -m sbcml render                     # -> site/
```

Other commands: `judge` prints one board's feature table in the terminal,
`match` shows how Armbian boards were paired, `lint` checks the feature maps
against renamed device tree labels, `kcheck` checks the result against an
unpacked distribution kernel package, and `derive` derives feature maps from
the kernel's bindings and device tree links and compares them with
`features/`.

## How it stays current

`.github/workflows/update.yml` runs twice a day (04:17 and 16:17 UTC) and
needs nobody. It scans any kernel release not yet in `cache/` (released tags
never change, so each is scanned once) and linux-next's newest tag, reads
armbian/build, the Armbian apt index, U-Boot and KernelCI again, rebuilds
`boards.json`, commits what changed and publishes the site to GitHub Pages.

The conclusions (described, partial, since which release) are judged afresh
on every run. What is cached is the raw material: each release's compiled
device trees and driver list, and each Armbian kernel package's. Every cache
file records a fingerprint of the code that extracted it
(`sbcml/fingerprint.py`); when that code changes, the next run extracts
everything again. Once a week (Sunday 01:47 UTC), and whenever the workflow
is started by hand with **full rescan** ticked, everything is extracted again
from nothing and compared with the cache; an existing file that comes out
different is a warning, and the fresh result replaces it.

What would otherwise need a person is handled in code:

- a kernel tag that cannot be fetched today stays uncached and is retried the
  next day; a board that fails to compile in one release keeps the previous
  release's tree there;
- a device tree label renamed upstream is resolved by its node path, in
  mainline and in Armbian's trees;
- Armbian boards are paired with mainline trees from Armbian's and U-Boot's
  own data, by rules listed on the Method page; one that cannot be paired is
  listed with its reason, never as a bare "not in mainline";
- a SoC without a feature map of its own is judged by
  `features/_generic.yaml`, and its page says so;
- a new socc on PyPI, or a new kernel release, is tried on every board and goes
  online by itself; one that fails on many boards, checks fewer, or suddenly
  finds errors on many is not used, and the last results stay with their own
  version and release (`sbcml/socc.py`: the limits, and how to hold a version);
- conflicts and pads follow the socc and the release that are online
  (`sbcml/soccmore.py`); conflicts that turn up on many boards at once are left
  off the board pages, with a warning, and an example of the check page that no
  longer shows what it should is not offered;
- the check page starts from compiled files, without what it cannot reach
  (`sbcml/pycompile.mjs`), made for each new socc and tried with it; if they
  are of no use, from the makers' own files;
- the check page's files come from two CDNs or PyPI, else from the published
  site itself, so an outage does not take the page away;
- if armbian/build, the apt index, a kernel package, U-Boot, KernelCI or a
  photo cannot be read, the last good data is kept while the rest updates.

Problems appear as warnings on the run's page. Only a failing unit test, a bug
in this code, stops a run before it commits or publishes.

## Layout

| Path | |
|---|---|
| `sbcml/` | The generator: kernel fetch, device tree compile and read, driver index, judging, Armbian, U-Boot, KernelCI, linux-next, `boards.json`, pages |
| `features/` | Feature maps, one per SoC family |
| `cache/` | One file per kernel release, scanned once; `cache/armbian/` one per Armbian kernel package; release history, release dates and U-Boot answers |
| `data/` | `boards.json` and `changelog.json` |
| `web/` | Stylesheet, script and the PatternFly CSS the pages use (`tools/patternfly/build.sh` rebuilds it) |
| `tools/og-card/` | Source of the link preview card |
| `tests/` | Unit tests |

## Licence

GPL-2.0. See [LICENSE](LICENSE).

## Wrong result?

Open an issue on this repository with the board and the feature, or write to
gahing@gahingwoo.com.
