# SBC Mainline

For each single-board computer: which features the **mainline kernel
describes**, from which release, and what Armbian ships. Generated from the
kernel source tree and armbian/build, not maintained by hand.

"Described" means the board's final device tree enables every node the
feature needs and an in-tree driver claims each one. It does **not** mean the
feature works.

## Status: M0 (RK3576, RK3588 / RK3588S / RK3582)

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m sbcml scan --since v6.1       # release tags -> cache/<tag>.json.gz
.venv/bin/python -m sbcml judge --board rockchip/rk3576-rock-4d.dts
.venv/bin/python -m sbcml match --armbian ~/build # Armbian board -> mainline dts
.venv/bin/python -m sbcml calibrate               # accuracy vs calibration/rk3576.yaml
.venv/bin/python -m sbcml lint                    # renamed / unknown labels in features/*.yaml
.venv/bin/python -m sbcml kcheck --image DIR --tag v7.3 --dtb DIR   # vs an unpacked distro kernel
```

Needs `git`, `cc` (gcc or clang, for `-E`), and `dtc`.

## How it works

| Step | Module | What it does |
|---|---|---|
| Kernel trees | `sbcml/kernel.py` | One partial clone in `work/linux`; each release tag is shallow-fetched with `--filter=blob:none` and sparse-checked-out (`arch/arm64/boot/dts`, `include/dt-bindings`, `drivers/**/*.c`, `sound/**/*.c`). ~20 s and ~150 MB for the first tag, less for each later one. |
| Board trees | `sbcml/dts.py`, `sbcml/fdt.py` | `cc -E` + `dtc -@` exactly like `make dtbs`, so `&label` overrides, `/delete-node/` and includes are resolved by dtc. A small DTB reader pulls out node paths, `compatible`, `status` and the label table. |
| Drivers | `sbcml/drivers.py` | Every `.compatible = "..."` and `*_DECLARE(name, "...")` string in `drivers/` and `sound/`. |
| Cache | `sbcml/scan.py` | `cache/<tag>.json.gz` per release tag (v6.1–v7.3: 5 MB total). Tags never change, so each is scanned once and committed. |
| Features | `features/<soc>.yaml` | The only hand-written part: feature → dtsi labels. First label is the feature's own node; the rest (VOP, PHYs) may be shared. `new\|old` = label renamed between releases; `sbcml lint` finds those. |
| Judging | `sbcml/judge.py` | 已描述 / 部分 / 未启用 / blank per board × feature × tag. |
| Armbian | `sbcml/armbian.py`, `sbcml/match.py` | Runs Armbian's own `lib/tools/info/board-inventory.py`, then links boards: tier 1 (`BOOT_FDT_FILE`), tier 1s (minus `-spi`/`-sd`/… suffix), tier 1p (other SoC prefix in the same family, e.g. rk3588s→rk3582), tier 2 fuzzy (only when `BOOT_FDT_FILE` is empty), `overrides.yaml`. |
| Built kernel | `sbcml/kbuild.py`, `sbcml/kcheck.py` | Against an unpacked `linux-image`/`linux-dtb` .deb: which compatibles the build really supports (`modules.alias`, `modules.builtin.modinfo`, then Makefile → Kconfig symbol → `boot/config-*` for drivers without a device table), and how the distro's dtbs differ from mainline per feature. |
| Calibration | `sbcml/calibrate.py` | Scores judgements against `calibration/<soc>.yaml` (hand-tested) and matching against `calibration/armbian-match.yaml`. |

## M0 gates (suggested values, adopted 2026-12-01)

| Gate | Value |
|---|---|
| Feature judgement accuracy vs CM5-IO and ROCK 4D hand tests | ≥ 90% |
| Auto-link coverage (tier 1/1s/2), over boards that have a mainline dts | ≥ 80% |
| M1 done | 2 weekends after M0 |
| M2: stars 4 weeks after launch | 128 |
| M2: unrelated people asking for this | ≥ 2 |

## Updates (CI)

`.github/workflows/update.yml` runs daily, by hand, and on pushes that change
code, feature maps or styles:

1. tests; a shallow sparse clone of armbian/build (`config/`, `lib/tools/`);
2. `scan`: only release tags not yet in `cache/` are fetched and scanned
   (about a minute and 150 MB each); cached tags are skipped;
3. `lint`: fails on a dtsi label renamed upstream and not yet aliased;
4. `build --refresh`: re-reads Armbian and its apt index. `boards.json` is
   left untouched when only its timestamp would change; otherwise the
   differences are appended to `data/changelog.json`;
5. changes to `cache/` and `data/` are committed back to `main`;
6. `render`, then publish `site/` to GitHub Pages (on a scheduled run, only
   when the data changed).

Any failing step stops the run before the commit and the publish, so the
site keeps the last good data and the failed run is the alarm. Pages must be
set to deploy from GitHub Actions (Settings → Pages → Source).
