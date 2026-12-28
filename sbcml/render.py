"""Render the static site from data/boards.json.

    python -m sbcml render            # -> site/

English at /, Chinese at /zh/, same pages. Every link is relative, so the
site works from any base path (GitHub Pages project sites live under
/<repo>/). Pages are complete HTML: search and filters only hide rows that
are already there, so nothing needs JavaScript to be read.

Everything written into HTML goes through e(): board and maintainer names
come from other people's repositories.
"""

from __future__ import annotations

import base64
import gzip
import hashlib
import html
import json
import urllib.parse
import re
import shutil

from .zhterms import hand as zh_hand, merged
from pathlib import Path

from . import pagedates, socc, soccmore, webcheck
from .judge import describe
from .patches import norm_subject as _norm_subject

LANGS = ("en", "zh")

T = {
    "en": {
        "site": "SBC Mainline", "lang_name": "English", "other_lang": "中文",
        "boards": "Boards", "socs": "SoCs", "about": "Method",
        "nav_site": "Pages", "nav_socs": "SoCs", "overview": "Overview", "compare_socs": "Compare SoCs",
        "compare_note": "Each feature across every {vendor} SoC: the release whose SoC device tree first has its node, Not yet if the SoC has the hardware but mainline has no node, blank if the feature does not apply.",
        "vendor_sub": "{n} SoCs, {b} boards, mainline {tag}",
        "vendor_note": "Every {vendor} SoC with boards in mainline Linux. Open one for the support table and every board against every feature.",
        "col_boards_n": "Boards in mainline", "col_armbian_n": "Supported by Armbian", "col_first": "First board in mainline", "nav_elsewhere": "Elsewhere", "author": "Author", "meta_board": "{model} ({soc}): {n} of {total} features described in mainline {tag}, in mainline since {since}.",
        "meta_armbian": " Armbian: {branches}.",
        "meta_soc": "{name}: {n} boards in mainline {tag}. Which features each one describes and since which release, beside what Armbian's kernels ship.",
        "meta_vendor": "{name}: {n} SoCs and {b} boards in mainline {tag}, compared feature by feature.",
        "meta_releases": "What each mainline kernel release from v6.1 to {tag} added for these boards: new boards, and features newly described.",
        "meta_finder": "Find a single-board computer by the features mainline Linux describes for it.",
        "meta_about": "How SBC Mainline judges a feature: the board's device tree compiled as the kernel builds it, and an in-tree driver for every node.",
        "search_site": "Search boards, SoCs and pages", "search_close": "Close search", "search_results": "Search results", "search_none": "No match for", "search_more": "{n} more: type more to narrow", "search_soc": "SoC", "search_page": "Page", "search_armbian_only": "Armbian only", "search_feature": "Described in mainline on {n} boards", "lang_dialog": "Display language", "search_web": "Search the web", "select": "Select", "cancel": "Cancel", "close": "Close", "github_repo": "Source on GitHub", "contact": "Contact", "source": "Source",
        "foot_pages": "Pages", "foot_data": "Data", "foot_about": "Which features the mainline kernel describes, board by board, generated from the kernel source and armbian/build.",
        "foot_write": "Write about any of it, including to say that something here is wrong.",
        "copyright": "Copyright", "view_source": "View page source", "about_site": "About this site",
        "changelog": "changelog.json", "back_to_top": "Back to top", "close_about": "Close About this site",
        "ab_design": "Design system", "ab_analytics": "Analytics", "ab_analytics_v": "None in the pages. The site is served through Cloudflare, which sees each request as any host does.",
        "ab_elsewhere": "Loaded from elsewhere", "ab_elsewhere_v": "Board photos, from Armbian's image cache, on the boards that have one. Fonts, styles and scripts are served from this domain.",
        "photo_credit": "Photo: Armbian",
        "ab_device": "Kept on your device", "ab_device_v": "Your light or dark choice. Nothing else.",
        "ab_search": "Search", "ab_search_v": "Runs in your browser. What you type is not sent anywhere.", "ab_search_zh": "Chinese names are read as English: makers's own Chinese names (瑞芯微, 香橙派) from {names}, each with the maker's page it came from, and other words through the {cedict} dictionary (CC BY-SA 4.0).",
        "ab_made": "Made by", "ab_source": "Source", "ab_licence": "Licence",
        "ab_strapline": "Rebuilt twice a day by the workflow that publishes it: new kernel releases are scanned once, Armbian is read again, and the pages are regenerated from the result.",
        "nav": "Site", "skip": "Skip to content", "theme": "Toggle light and dark theme", "menu": "Site navigation",
        "home_sub": "{n} boards, mainline {tag}, updated {date}",
        "about_page": "Start here",
        "start_body": "Every arm64 board with a device tree in mainline Linux, from {vendors}: which features {tag} describes, since which release, and what Armbian ships. Described means the device tree enables the nodes and an in-tree driver claims them; it does not mean they work.",
        "start_links": [["finder/", "Find a board", "a few questions, then the boards that have what you need"],
                        ["compare/", "Compare boards", "two or three side by side"],
                        ["check/", "Check a device tree", "find mistakes in a .dts or .dtb of your own, in the browser"],
                        ["#boards", "All boards", "the table below, with search and filters"],
                        ["about/", "How it is decided", "what each result means, and where it comes from"]],
        "start_socs": "By SoC",
        "json_button": "Download boards.json",
        "filter_soc": "SoC", "filter_vendor": "Vendor", "filter_armbian": "Armbian support", "filter_search": "Search",
        "filter_openwrt": "OpenWrt", "openwrt_yes": "Built by OpenWrt", "openwrt_no": "Not built by OpenWrt",
        "filter_cover": "Mainline covers Armbian", "cover_opts": {"covers": "Covers", "missing": "Missing features", "unknown": "Nothing to compare", "none": "Not in Armbian"},
        "cov_term": "Mainline covers Armbian",
        "ow": "OpenWrt", "ow_note": "OpenWrt devices (its main branch, the snapshot builds) that build this board's mainline tree, as OpenWrt's image definitions name it.",
        "ow_cols": ["Device", "Target", "Kernel", "Device tree"], "ow_own": "OpenWrt's own copy", "ow_mainline": "mainline",
        "ow_kernel": "Linux {v}", "ow_link": "Firmware selector",
        "opt": "OpenWrt's device tree patches", "opt_cols": ["Patch", "OpenWrt", "Where it stands"],
        "opt_note": "Patches OpenWrt's targets apply to the device tree files this board uses (openwrt {rev}, target/linux/<target>/patches-<kernel>), and where each stands, as each source states it, in the same way as Armbian's above.",
        "pt": "Armbian's device tree patches",
        "dpt": "Armbian's driver patches",
        "dpt_note": "Patches Armbian's mainline-based kernels for this board apply to the source of drivers this board's mainline tree uses (armbian/build {rev}), grouped by the driver's directory, and where each stands as each source states it: in a mainline release, in linux-next, on the lists MAINTAINERS names for its files (patchwork), or in Armbian only.",
        "dpt_count": {"release": "{n} in mainline", "next": "{n} in linux-next", "list": "{n} on the lists", "unasked": "{n} not asked yet", "none": "{n} in Armbian only"},
        "pt_unasked": "Not looked up on the lists yet; a later update will",
        "pt_note": "Patches Armbian's mainline-based kernels apply to the device tree files this board uses (armbian/build {rev}), and where each stands, as each source states it: in a mainline release when its change is already in that release's files, in linux-next likewise, on a mailing list when patchwork.kernel.org has the same patch (same content, else same subject), shown at the series' newest version, and merged when the list's version is in mainline or linux-next; otherwise only in Armbian. Nothing here says whether a patch will be merged.",
        "pt_cols": ["Patch", "Armbian", "Where it stands"],
        "pt_release": "Merged in mainline {tag}", "pt_release_list": "Merged in mainline {tag} (as posted in v{v})",
        "pt_since": "since {tag}", "pt_since_earlier": "{tag} or earlier", "pt_next_list": "Merged in linux-next ({tag}, as posted in v{v})", "pt_release_file": "Mainline {tag} has a file it adds, in another form",
        "pt_next": "Merged in linux-next ({tag})", "pt_next_file": "linux-next ({tag}) has a file it adds, in another form",
        "pt_list": "On the list: v{v}, patchwork state {state}, last activity {date}", "pt_none": "Only in Armbian", "opt_none": "Only in OpenWrt",
        "pt_reworded": "posted under the subject “{s}”", "pt_carried": "the copy carried here {mine}",
        "pt_files": "in v{v} the patch touching the same files is “{s}”; the copy carried here {mine}",
        "pt_gone": "the series is at v{v} ({date}) without this patch; the copy carried here {mine}",
        "pt_same": "is the same as {vs}", "pt_subject_only": "has the subject of {vs}, with other changes", "pt_and": " and ",
        "pt_branch": "{branches} ({kernel})", "pt_count": "{n} patches",
        "vendor_notes": {"broadcom": "Most Raspberry Pi users run the Raspberry Pi kernel (github.com/raspberrypi/linux), not mainline; so does Armbian's Raspberry Pi image. This page is about mainline: what runs without that kernel. In the Raspberry Pi kernel's own trees display and GPU are off until the firmware applies the overlays config.txt names; Armbian's branches are judged with the overlays Armbian's config.txt loads on every model (vc4-kms-v3d, in the variant the firmware's overlay map picks for the chip)."},
        "drv_line": "Drivers: {items}.", "drv_item": "{what} {driver}", "drv_mesa": "Mesa {v} on for {model}", "drv_mesa_first": "Mesa {v} or earlier for {model}",
        "drv_mesa_npu": "Mesa {v} on, through Teflon", "drv_video": "video is V4L2: players use it through GStreamer or FFmpeg, not Mesa",
        "drv_row": "Kernel drivers",
        "life": "Lifecycle",
        "life_note": "The longterm kernels kernel.org still maintains, and whether each carries this board. Each is judged by the device tree of its own release (6.12 LTS by v6.12): stable updates take fixes, not new board support.",
        "life_lts": "{branch} LTS", "life_no": "Not carried: the board arrived in {since}.",
        "life_same": "Carried (now {version}); the same features described as in {tag}.",
        "life_less": "Carried (now {version}); compared with {tag} it lacks: {items}.",
        "life_armbian": "Armbian support", "life_no_armbian": "Not built by Armbian",
        "use": "Data and badges", "use_sub": "Using these results somewhere else: a badge for a README, a feed per board, the data files.",
        "use_badge": "Badges",
        "use_badge_body": "Each board has a badge at {url}. It says whether mainline describes every feature Armbian describes for the board (covers Armbian), or how many it still lacks; where Armbian has no vendor kernel to compare with, the release the board arrived in. It updates with each release. Each board page has its own Markdown to copy.",
        "use_badge_ex": "Examples",
        "use_feed": "Feeds", "use_feed_body": "Each board has an RSS feed at {url}: one item per release that changed one of its features, and one when it arrived. A Chinese feed is under zh/feed/.",
        "use_files": "Data files",
        "use_files_rows": [["boards.json", "every board, feature, Armbian branch and source the site is built from (schema {s}), {size}"],
                           ["compare-en.json, compare-zh.json", "what the compare page shows, written out per language"],
                           ["board/<board>.json", "one board as boards.json has it, with its SoC's feature list; the compare page downloads the chosen boards together"],
                           ["changelog.json", "what changed between data updates"]],
        "use_files_note": "Regenerated twice a day from the kernel, armbian/build, Armbian's apt index and KernelCI; nothing in them is entered by hand. The code is GPL-2.0, in {repo}.",
        "use_report": "Reporting a problem",
        "use_report_body": "Two forms, each with a board page filled in when opened from that page:",
        "start_use": ["use/", "Data and badges", "a badge for a README, feeds, the data files"],
        "io": "Interfaces",
        "io_note": "Read from this board's device tree as mainline {tag} compiles it: only what the board enables. Ethernet speed is the PHY's max-speed, or else follows from the PHY mode (RGMII 1 Gbit/s, RMII 100 Mbit/s). A network card on PCIe (an RTL8125, say) is not in the device tree, so not here.",
        "io_rows": {"pcie": "PCIe", "ethernet": "Ethernet", "usb3": "USB 3 controllers", "usb2": "USB 2 controllers (EHCI)"},
        "io_none": "none enabled", "io_mbps": "{n} Mbit/s", "io_gbps": "{n} Gbit/s", "io_count": "{n} × {what}",
        "io_usb2speed": "held to USB 2 speed", "io_roles": {"host": "host", "otg": "OTG", "peripheral": "device only"},
        "prof": "Profile by category",
        "prof_note": "The same facts as the tables below, grouped. No score: each line says what mainline {tag} describes, since when, and where Armbian has more.",
        "prof_cats": {"display": "Display", "graphics": "Graphics and AI", "video": "Video and camera", "storage": "Storage",
                      "network": "Network", "io": "USB and PCIe", "board": "On the board", "validation": "Hardware validation"},
        "prof_described": "Described: {items}.", "prof_partial": "Partial: {items}.", "prof_off": "Not enabled: {items}.", "prof_none": "No node: {items}.",
        "prof_since": "{name} (since {tag}, {n} releases)", "prof_since_first": "{name} ({tag} or earlier)",
        "prof_armbian": "Armbian has, mainline not: {items}.", "prof_arm_item": "{name} ({branches})",
        "prof_no_kci": "No KernelCI lab runs this board.",
        "dt_files": "Device tree files",
        "dt_files_note": "The files this board's device tree is made of in mainline {tag}, as they #include each other. The number is how many boards on this site use the file; a change to it reaches all of them.",
        "dt_users": "{n} boards", "dt_shared": "Boards sharing a file", "dt_all_family": "every {soc} board here", "dt_all_family_more": "{n} boards, every {soc} board here among them",
        "compare": "Compare boards", "compare_sub": "Two or three boards side by side, from the same data as their pages.",
        "compare_pick": "Boards", "compare_slot": "Board {n}", "compare_none": "Choose a board",
        "compare_only_diff": "Only show rows that differ", "compare_json": "Download as JSON", "compare_empty": "Choose at least two boards to compare.",
        "compare_this": "Compare with other boards", "compare_sec": {"summary": "Summary", "chip": "SoC", "features": "Features in mainline {tag}", "armbian": "Armbian"},
        "cl_add": "Add to compare", "cl_added": "In the compare list", "cl_col": "Compare",
        "cl_tray": "{n} of 3 boards to compare: {names}", "cl_go": "Compare", "cl_clear": "Clear", "cl_full": "The compare list holds three boards.",
        "compare_since": "since {tag}", "compare_branches": "Branches", "compare_not_listed": "not listed for this SoC", "compare_no_controller": "no such controller in this SoC's device tree", "compare_no_branch": "Armbian {branch}: no device tree for this board", "compare_sec_branch": "Features on Armbian {branch}",
        "meta_compare": "Compare single-board computers side by side: SoC, mainline Linux support per feature, Armbian.",
        "spec": "SoC spec",
        "spec_note": "Read from the device trees in mainline {tag}: CPU and caches from the cpu nodes and their OPP tables (from {board} and the others of each SoC); the rest counts controllers that at least one board with that SoC enables. A dash means the trees have no such node: the chip may have it, the kernel does not describe it yet. Hover a value for the nodes it came from. Process, memory and power are not in the kernel, so not here.",
        "spec_rows": {"cpu": "CPU", "l1": "L1 cache (per core)", "l2": "L2 cache", "l3": "L3 cache", "gpu": "GPU", "npu": "NPU",
                      "vdec": "Video decoders", "venc": "Video encoders", "hdmi": "HDMI out", "hdmi_rx": "HDMI in", "dp": "DisplayPort / eDP",
                      "dsi": "MIPI DSI", "camera": "Camera interfaces", "ethernet": "Ethernet MACs", "pcie": "PCIe", "sata": "SATA",
                      "usb3": "USB 3", "usb2": "USB 2 (EHCI)", "usb_otg": "USB OTG", "mmc": "SD / eMMC / SDIO", "ufs": "UFS", "adc": "ADC"},
        "spec_cpu": "{n} × {core}", "spec_mhz": ", up to {ghz} GHz",
        "spec_freq_none": "; no frequency in the tree",
        "spec_freq_clocks": "; no frequency table in the tree, clock from {by}",
        "spec_freq_performance_domains": "; no frequency table in the tree, performance domain of {by}",
        "spec_freq_power_domains": "; no frequency table in the tree, power domain of {by}", "spec_l1": "{core}: {i} instruction + {d} data",
        "spec_cores": "{n} cores", "spec_boards": "{n} boards",
        "m_cover": "Mainline covers Armbian",
        "m_cover_body": ["A board gets this when every feature that any Armbian branch (edge, current, vendor) describes for it is also described in mainline at the latest release. Mainline describing more than Armbian is not a difference: the question is whether mainline alone gives everything Armbian does.",
                         "Two ways, and the page says which. Where Armbian builds a vendor kernel for the board whose tree describes at least {n} features, mainline is held against it and every branch: the vendor tree is what shows which hardware the board has. Without one (every Allwinner and Amlogic board), mainline is held against Armbian's mainline-based branches, current and edge, which are mainline plus Armbian's patches: the question is then whether mainline has what those patches add, not whether it has all the board's hardware. A board Armbian builds but ships no tree for reads “Nothing to compare”.",
                         "Where mainline lacks something, the page lists each feature and the branch it is in. Only device tree nodes and in-tree drivers are checked; Armbian's patches to the drivers' code are not seen."],
        "cov_yes": "Yes: every feature Armbian {branches} describes is also described in mainline {tag}.",
        "cov_no": "Not yet. Mainline {tag} still lacks: {items}.",
        "cov_item": "{feature} (only in {branches})",
        "cov_unknown": "Armbian builds this board but ships no device tree for it to read, so there is nothing to hold mainline against.",
        "cov_yes_p": "Yes: every feature Armbian {branches} describes (mainline plus Armbian's patches) is also described in mainline {tag}.",
        "cov_no_p": "Not yet. Mainline {tag} still lacks what Armbian's patches add: {items}.",
        "cov_basis_p": "Armbian has no vendor kernel for this board, so this holds mainline against Armbian's patches, not against all the board's hardware.",
        "cov_basis_p_thin": "Armbian's vendor kernel tree for this board describes too little to show its hardware, so this holds mainline against Armbian's patches, not against all the board's hardware.",
        "cov_basis_p_shared": "Armbian's vendor kernel gives this board a tree it shares with another board ({dtb}), which shows neither, so this holds mainline against Armbian's patches, not against all the board's hardware.",
        "cov_scope": "Checks device tree nodes and drivers only; Armbian's patches to driver code are not counted here.",
        "cov_scope_dp": "Checks device tree nodes and drivers only; Armbian's patches to driver code are not counted here but listed under Armbian's driver patches.",
        "clear_filters": "Clear all filters", "remove_filter": "Remove filter",
        "sort_label": "Sort",
        "sorts": [["name:asc", "Board, A to Z"], ["name:desc", "Board, Z to A"], ["soc:asc", "SoC"],
                  ["since:asc", "In mainline since, oldest first"], ["since:desc", "In mainline since, newest first"],
                  ["described:desc", "Share of features described, highest first"], ["described:asc", "Share of features described, lowest first"],
                  ["armbian:desc", "Armbian kernel, newest first"]],
        "of": "{a} of {b}",
        "board_sub": "{soc}, in mainline since {since}",
        "home_lead": "Mainline Linux support status for Arm boards: every feature, the release it arrived in, and where distribution kernels differ. Boards with {vendors} chips, generated from the kernel source and the distributions' own build trees.",
        "search": "Search boards",
        "armbian_yes": "Supported by Armbian", "armbian_no": "Not supported by Armbian",
        "count_all": "{n} boards", "count_some": "Showing {n} of {total} boards",
        "no_match": "No matching boards", "no_match_body": "Try a shorter search or clear a filter.",
        "col_board": "Board", "col_soc": "SoC", "col_vendor": "Vendor", "col_since": "In mainline since",
        "col_described": "Features described", "col_armbian": "Armbian", "col_openwrt": "OpenWrt", "not_in_openwrt": "Not in OpenWrt",
        "not_in_armbian": "Not in Armbian",
        "armbian_only": "Only in Armbian", "ao_sub": "{n} boards, mainline {tag}", "ao_about": "About these boards",
        "ao_intro": "Boards that Armbian supports and mainline has no device tree for. Each page lists the features that Armbian's kernels enable, and whether a mainline board with the same SoC uses them.",
        "ao_state": {"ready": "Only the device tree", "partly": "Some features too", "vendor": "Vendor kernel only", "nosoc": "The SoC too", "generic": "Not comparable", "nodata": "Device tree not read"},
        "ao_state_d": {"ready": "Armbian has a kernel close to mainline, and mainline boards with the same SoC use every feature it enables.",
                       "partly": "The same, but no mainline board with this SoC uses some of the features yet.",
                       "vendor": "Armbian has only the chip maker's kernel for it.",
                       "nosoc": "No board in mainline has this SoC.",
                       "generic": "Its device tree in Armbian names the SoC in another way than mainline does, so it cannot be compared.",
                       "nodata": "Its device tree was not found in Armbian's kernel packages."},
        "ao_sorts": [["name:asc", "Name"], ["state:asc", "Missing in mainline"], ["described:desc", "Features enabled"], ["armbian:desc", "Armbian kernel"], ["soc:asc", "SoC"]],
        "ao_missing": "Missing in mainline", "ao_features": "Features enabled", "ao_tree": "Device tree", "ao_next": "In linux-next",
        "ao_tree_v": {"own_tree": "Not in mainline. Armbian's is {t}", "uboot_missing": "Not in mainline. Its U-Boot boots {t}",
                      "uboot_tree": "None in mainline that is plainly this board's. Its U-Boot boots mainline's {t}", "none": "None in mainline, and Armbian does not name one."},
        "ao_soc_ok": "{soc} is supported, {n} boards in mainline", "ao_soc_no": "No board in mainline has {soc}.",
        "ao_feat_ok": "Armbian enables {n}. Mainline boards with the same SoC use all of them.",
        "ao_feat_lack": "Armbian enables {n}. Mainline boards with the same SoC use {m} of them. Not used yet: {l}.",
        "ao_next_v": "Its device tree is in {t}, but in no release yet.",
        "ao_caveat": "This compares device trees; nothing was tried on hardware. Chips on the board, such as Wi-Fi or Ethernet, may differ from those of the mainline boards.",
        "ao_board_sub": "{soc}, not in mainline {tag}", "ao_board_sub0": "Not in mainline {tag}",
        "ao_feat_note": "This board in Armbian's kernels, read from {dtb} in the kernel packages. The last column is the first release in which a mainline board with this SoC can have the feature; blank means none yet.",
        "ao_col_ml": "Mainline", "ao_col_ml_hint": "same SoC", "ao_no_feat": {"nodata": "The device tree of this board is not in the Armbian kernel packages that were read, so its features are not known.",
                       "nosoc": "This site lists features by SoC, from mainline's device trees, and mainline has none with this SoC.", "generic": "Armbian's device tree for this board names the SoC in another way than mainline does, so its features cannot be listed."},
        "ao_home": "Armbian supports {n} more boards that are not in mainline. {r} of them lack only a device tree.", "ao_home_link": "See these boards",
        "ao_meta": "Boards that Armbian supports and mainline Linux has no device tree for, and what each still lacks.",
        "ao_moved": "{name} is in mainline", "ao_feed_not": "Not in mainline {tag}", "ao_feed_next": "Its device tree is in linux-next", "ao_feed_in": "In mainline: {model}",
        "ao_feed_desc": "Armbian's kernels for this board, and its way into mainline Linux.", "ao_compare": "not in mainline", "ao_device": "Kind",
        "chassis": {"handset": "phone or handheld", "tablet": "tablet", "laptop": "laptop", "convertible": "convertible", "watch": "watch",
                    "battery": "battery-powered device (its tree describes the battery)", "keyboard": "laptop (its tree describes a built-in keyboard or its controller)", "input": "laptop or tablet (its tree describes a built-in keyboard, touchpad or touchscreen)", "gamepad": "handheld console (its tree describes a game controller)",
                    "screen": "device with its own screen (its tree describes a panel made for it)"},
        "col_support": "Support", "col_branches": "Branches",
        "summary": "Summary", "features": "Features", "notes": "Notes", "armbian": "Armbian",
        "soc": "SoC", "vendor": "Vendor", "dts": "Device tree", "since": "In mainline since",
        "compatible": "Compatible",
        "armbian_board": "Board", "arm_vendor": "maker in Armbian", "support": "Support", "maintainers": "Maintainers", "none": "None listed",
        "branches": "Branches", "page": "Armbian page",
        "kernel": "Linux {v}", "vendor_kernel": "vendor kernel, not comparable with mainline",
        "mainline_plus": "mainline {tag} with Armbian patches",
        "no_package": "no kernel package found",
        "no_armbian": "Armbian does not build this board.",
        "matrix_note": "Described means the board's device tree enables every node the feature needs and an in-tree driver claims each one. It does not mean the feature works. Changes lists each release where the state changed.",
        "col_feature": "Feature", "col_from": "Since", "col_history": "Changes", "no_node": "no node", "list_sep": ", ",
        "needs_firmware": "needs firmware", "needs_userspace": "needs userspace",
        "levels": {"described": "Described", "partial": "Partial", "disabled": "Not enabled", "absent": ""},
        "partial_notes": "What is missing in {tag} for features marked Partial.",
        "soc_sub": "{n} boards, mainline {tag}",
        "generic_note": "These boards use SoCs that have no feature map of their own yet, so each feature is judged by a generic rule: any enabled node of that kind, claimed by a driver. Partial is not reported for them.",
        "finder": "Find a board",
        "finder_sub": "Answer a few questions; the boards that fit are listed at the end.",
        "sc": "Kernel source check",
        "sc_errors": "{n} problems in the kernel source", "sc_error": "1 problem in the kernel source",
        "sc_none": "No contradiction found in the kernel source",
        "sc_none_meta": "socc {v} on Linux {tag}. It compares parts of the source with each other; whether the board works is another question.",
        "sc_errors_meta": "socc {v} on Linux {tag}. They are in the kernel's description of the board, not in your board.",
        "sc_not": "Not checked", "sc_not_soc": "socc {v} has no data of this SoC.", "sc_not_failed": "socc {v} did not finish on this board's tree.",
        "sc_not_new": "The last check, socc {v} on Linux {tag}, was before this board.",
        "sc_card": "Problems in the kernel source",
        "sc_card_note": "In Linux {tag}, parts of this board's device tree source contradict each other. These are mistakes in the kernel's description, not faults of your board. Found by {socc} by reading the source; nothing was tried on hardware.",
        "m_socc": "Kernel source check",
        "m_socc_body": ["{socc} {v} reads each board's device tree at {tag} and looks for parts that contradict each other: a pad that two enabled devices select, a node named for another address than its reg. The board pages list its errors; its warnings are left out. They also list devices that claim the same registers or the same interrupt of the SoC, but not several chips wired to one interrupt pin, nor what overlaps RAM: whether that is wrong depends on the board and on the boot loader.",
                        "It checks the source against itself and against the pin and address data of the SoC. A board without errors is not a board that works, and nothing is said for a SoC socc has no data of: those boards say Not checked. At {tag}: {checked} boards checked, {bad} of them with errors, {no} not checked."],
        "chk": "Check a device tree",
        "chk_sub": "Finds contradictions inside a device tree: two devices on one pad, a supply that is no regulator, addresses that overlap. For the .dts you are writing, or a compiled .dtb.",
        "chk_meta": "Check a .dts or .dtb for contradictions with socc, in the browser. The file is not uploaded.",
        "chk_file": "File", "chk_choose": "The board's .dts or .dtb, with any .dtsi of your own",
        "chk_choose_note": "The board does not have to be in mainline: a tree from Armbian, from a vendor or of your own works too. Files of mainline {tag} that it includes, such as {ex}, are found without you adding them; add those that only your kernel has. You can also drop files on this page. {max} MB at most.",
        "chk_paste_note": "Ctrl+Enter checks it.",
        "chk_example": "Or try an example:", "chk_example_clean": "without a mistake", "chk_example_conflict": "with two devices on one pad",
        "chk_paste": "Or paste the source", "chk_go": "Check", "chk_stop": "Stop", "chk_result": "Result",
        "chk_nojs": "This page needs JavaScript: the check runs in the browser.",
        "chk_private": "Where your file goes",
        "pads_card": "Pads in use", "pads_show": "Show the {n} pads", "pads_filter": "Filter pads", "pads_filter_hint": "For example gpio0, i2c or uart2", "pads_some": "{n} shown",
        "sc_same": "{n} of the {of} {soc} boards here have the same, so the mistake is probably in a .dtsi they share.",
        "chk_private_body": ["Nowhere. The check runs in this browser tab, in Python compiled to WebAssembly, and the page's security policy lets it connect to this site only. This site is a set of files with nothing to receive an upload.",
                             "What the host sees is that the page was opened and which chip maker's kernel files were fetched, for example rockchip. The checker, about {mb} MB, is downloaded when you turn to the form; the browser keeps it for the next time."],
        "chk_covers": "What it can tell",
        "chk_covers_body": ["The check compares parts of one device tree with each other and with the pin and address data of the SoC. A result without errors means that no contradiction was found. It does not mean that the board boots, that the hardware is described completely, or that the values fit the board.",
                            "socc has been tried on {n} mainline boards, with these SoCs. For a board with another one the page says so, and shows the findings only if you ask for them.",
                            "Conflicts of addresses and interrupts, the pads and the comparison with mainline follow the findings. A difference from mainline is not a mistake, and none of them says anything about voltages."],
        "chk_socs": "Show the SoCs",
        "filter_source": "Kernel source", "source_opts": {"bad": "Problems found", "ok": "None found", "no": "Not checked"},
        "m_socc_list": "Show the boards with problems",
        "chk_soft": "Software", "chk_soft_socc": "the check itself, MIT licence", "chk_soft_py": "Python in the browser, MPL 2.0", "chk_soft_wheels": "MIT and BSD licences",
        "chk_soft_kernel": "Linux {tag} device tree sources, under the licence each file names",
        "chk_card_own": "Check a tree of your own",
        "chk_js": {"loading": "Loading the checker. The first time takes a few seconds.", "includes": "Loading the {vendor} include files.", "checking": "Checking.",
                   "done": "Done. The result is below.", "done_first": "The findings are below. Conflicts, mainline and pads are next.", "stopped": "Stopped.", "choose": "Choose a file or paste a device tree first.",
                   "one_board": "Choose one .dts or .dtb. Files it includes should end in .dtsi or .h.",
                   "too_big": "That is {size} MB; at most {max} MB can be checked here.", "unreadable": "The file could not be read.",
                   "too_long": "The check took too long and was stopped.", "no_start": "The checker could not be started. It needs a current browser and the files of this site; try again.",
                   "failed": "The check stopped with an error: {message}",
                   "no_file": "Neither Linux {tag} nor the files you chose have {names}. If your kernel tree has it, choose it now; it is added to the files already chosen.",
                   "and_more": "and {n} more",
                   "no_macro": "No file it includes defines the macros {names}. The header that does is missing, too.",
                   "no_label": "No file it includes defines {names}. The files of mainline {tag} it uses do not have it, so the tree is probably written for a patched kernel (Armbian's or a vendor's). Choose the .dtsi of that kernel which defines it, too, usually the SoC's; yours is then used in place of mainline's file of the same name.",
                   "vendor_tree": "This tree is for a vendor's own kernel: it has parts that mainline does not know, such as {names}. What only makes sense against mainline was left out of the check.",
                   "vendor_compared": "Only the chips on the buses are held against {board} in mainline {tag} ({file}), because the rest of a vendor kernel's tree is written differently. What differs shows what mainline has or lacks; none of it is something to fix.",
                   "vendor_same": "Your file has the same chips on its buses as {board} in mainline {tag} ({file}). The rest of a vendor kernel's tree is written differently and was not compared.", "chips_same": "Same chips",
                   "partial": "Something the tree refers to was not found. The rest was checked, and what depends on it was not.",
                   "file": "File", "soc_unknown": "Not recognised", "board": "Mainline board", "result": "Findings", "counts": "Errors: {e}. Warnings: {w}. Notes: {i}.",
                   "untested": "socc has not been tried on mainline boards with this SoC. It knows little about this chip, and its findings may be wrong.",
                   "untested_none": "It found nothing, which says little here.", "show_anyway": "Show the findings anyway",
                   "untested_shown": "Not reliable: socc has not been tried on this SoC. Look each finding up in the source before you believe it.",
                   "incomplete": "The check is incomplete. These rules failed: {rules}.", "overlay": "This is an overlay: what it refers to in the base tree cannot be checked.",
                   "no_errors": "No contradiction found. That is not a sign that the board works.",
                   "has_errors": "Each error is a contradiction in the source. Read it against the schematic before changing anything.",
                   "severity": {"error": "Error", "warning": "Warning", "info": "Note"}, "group": {"error": "Errors", "warning": "Warnings", "info": "Notes", "mainline": "Also in mainline"},
                   "at": "At", "fix": "Possible fix:", "shared": "Mainline {tag} has the same on {n} of its {of} {soc} boards.",
                   "known": "Mainline {tag} has the same in its own file of this board.",
                   "only_mainline": "Nothing beyond what mainline {tag} has too: every finding is in its file of this board, or on most boards with this SoC.",
                   "working": "Checking", "none": "None found", "part_failed": "Could not be worked out for this file",
                   "parts": {"conflicts": "Address and interrupt conflicts", "mainline": "Compared with mainline", "pads": "Pads in use"},
                   "report": "Report", "copy": "Copy", "as_text": "Text", "copied": "The report was copied.", "not_copied": "The browser did not allow copying. Download the text instead.",
                   "no_errors_note": "The check compares parts of the source with each other. It does not tell whether the board works.",
                   "conflicts_none": "No two enabled devices claim the same addresses, or an interrupt line that they do not share by design.",
                   "conflicts_note": "Two enabled devices claim the same thing. The kernel gives it to one of them, or both answer to it.",
                   "conflict_one": "1 conflict", "conflict_n": "{n} conflicts", "in_dtsi": "So the mistake is probably in a .dtsi of the kernel, not in your file.",
                   "undecoded": "Not compared, as reg does not fit the cell sizes of the bus: {nodes}.",
                   "shared_lines": "Interrupt lines shared by design ({n})", "shared_label": "Interrupt lines shared by design", "shared_head": ["Line", "Devices", "Why they may share it"],
                   "pads_none": "No enabled device selects a pad.", "pads_n": "{n} pads",
                   "pads_note": "The pads that enabled devices select or name as GPIO, as the source has them. A drive strength given as a level is a step of the SoC's own scale, not milliamperes.",
                   "pads_head": ["Pad", "Function", "Pull", "Drive strength", "Used by"], "level": "level",
                   "direction": {"input": "input", "output": "output"}, "pull": {"none": "none", "up": "up", "down": "down", "default": "default", "bus-hold": "bus hold"},
                   "same": "{board} in mainline {tag} ({file}) describes exactly the same hardware.", "same_short": "No difference",
                   "compared": "Held against {board} in mainline {tag} ({file}). A difference is not a mistake; a file for another kernel version has many.",
                   "chips": "Chips on the buses", "chips_head": ["Difference", "Node", "Mainline", "Your file"],
                   "chip": {"missing": "Not in your file", "disabled": "Disabled in your file", "other": "Another chip", "extra": "Only in your file"},
                   "differ_chip": "1 chip differs", "differ_chips": "{n} chips differ", "differ_one": "1 difference", "differ_n": "{n} differences",
                   "tree_n": "Nodes and properties ({n})", "tree_note": "Lines with - are mainline's, lines with + are yours. Labels, comments and order do not count.", "tree_more": "{n} more are not shown."},
        "finder_nojs": "This page needs JavaScript. The board list on the Boards page works without it.",
        "f_step_kernel": "Kernel", "f_step_armbian": "Armbian", "f_step_needs": "Features", "f_step_soc": "SoC", "f_step_result": "Boards",
        "f_kernel_q": "Which kernel will the board run?",
        "f_kernel_mainline": "Mainline Linux", "f_kernel_mainline_d": "Only boards with a device tree in the mainline kernel.",
        "f_kernel_any": "Mainline, or a vendor kernel through Armbian", "f_kernel_any_d": "Also boards Armbian supports that mainline has no device tree for. Their features cannot be checked, so they drop out if you pick any feature.",
        "f_armbian_q": "Do you need an Armbian image?",
        "f_armbian_any": "Doesn't matter", "f_armbian_any_d": "Any board, whether Armbian builds for it or not.",
        "f_armbian_yes": "Yes, any Armbian kernel", "f_armbian_yes_d": "Armbian builds for the board, with any branch, vendor included.",
        "f_armbian_mainline": "Yes, with a mainline-based kernel", "f_armbian_mainline_d": "Armbian builds its current or edge branch for the board: mainline plus Armbian patches.",
        "f_needs_q": "Which features must the mainline device tree describe?",
        "f_needs_q_armbian": "Which features must the Armbian kernel's device tree describe?", "f_on": "on Armbian {b}:",
        "f_needs_d": "Leave all unticked for no requirement. Described means the board's device tree enables it and a driver claims it, not that it works.",
        "f_soc_q": "Which SoCs?", "f_soc_d": "Leave all unticked for any SoC.",
        "f_result_q": "{n} boards fit", "f_result_none": "No board fits all of that. Go back and drop a requirement.",
        "f_back": "Back", "f_next": "Next", "f_restart": "Start over", "f_share": "The address of this page keeps your answers, so you can share it.",
        "f_steps": "Steps",
        "vs_armbian": "Mainline and Armbian", "mainline_col": "Mainline {tag}",
        "vs_note": "Each feature judged the same way on mainline's device tree and on the device tree each Armbian branch ships for this board ({dtb}), with that kernel's own drivers. A marked cell differs from mainline. Edge and current are compared with mainline at the release their kernel is based on (current 6.18 with v6.18), so a mark there is Armbian's patches, not a later mainline change; on a vendor kernel it is often only that its tree is written another way, and where it has no node that mainline has the cell says not comparable.",
        "vs_only_diff": "Only show rows that differ from mainline", "vs_differs": "Differs from mainline",
        "vs_no_diff": "On this board every feature gets the same result on each distribution kernel as on mainline.",
        "vs_both": "Mainline, Armbian and OpenWrt", "vs_openwrt": "Mainline and OpenWrt",
        "vs_note_ow": "An OpenWrt column is the tree as that target builds it: mainline at the target's kernel release with the target's device tree patches and its own trees over it, judged the same way, a driver counted unless the target's kernel config turns it off. A marked cell differs from mainline at that release.",
        "vs_vendor_note": "approximate: a different device tree", "vs_overlays": "with overlay {o}", "vs_by_overlay": "with the board's overlay {o}", "vs_against": "against mainline {tag}", "badge": "Badge",
        "report_row": "Report", "report_row_title": "This row does not match the source: open a report with it filled in",
        "report_title": "Report a problem", "report_data": "The page does not match the source", "report_hw": "The board behaves differently",
        "report_note": "Results come only from the source; a report changes them once the source or a test on the board confirms it. The first needs a link to the source line; the second needs the board's logs.",
        "next_title": "linux-next preview", "next_rel_title": "Next release, preview ({tag})", "next_rel_rail": "Next (preview)",
        "next_note": "From linux-next {tag}, against {latest}: not released, and linux-next sometimes drops what it carries. It shows what the next release is likely to bring.",
        "kci": "KernelCI", "kci_v": "booted {n} times in its labs in the last {days} days, {fail} failed",
        "feed_title": "{model}: mainline Linux and Armbian", "feed_desc": "Changes to what mainline Linux describes for this board, release by release, and to Armbian's kernels for it.",
        "feed_level": "{feature}: {level}", "feed_kernel": "Armbian {branch}: Linux {kernel}", "feed_kernel_gone": "Armbian {branch}: no longer built", "feed_day": "Changes on {date}",
        "feed_release": "Linux {tag}", "feed_added": "In mainline from {tag}", "subscribe": "Follow (RSS)",
        "badge_says_covers": "Says: mainline {tag} covers Armbian (every feature Armbian describes for this board, mainline describes too).",
        "badge_says_missing": "Says: mainline {tag} lacks {n} that Armbian describes ({items}).",
        "badge_says_since": "Says: in mainline since {since} (nothing in Armbian to compare with).",
        "badge_says_since_none": "Says: in mainline since {since} (the board is not in Armbian).",
        "badge_note": "For the board's README or wiki: it says whether mainline describes everything Armbian does for this board (or what it lacks), and updates with each release. Where Armbian has no vendor kernel, it holds mainline against Armbian's patches; where there is nothing to compare, it says which release the board arrived in.",
        "badge_alt": "{model} in mainline Linux", "vs_no_tree": "Armbian {branches}: its kernel package has no device tree for this board, so there is nothing to compare.", "vs_na": "not comparable", "vs_na_title": "The vendor tree has no node where mainline has one: it is written another way, so this says nothing either way", "why_link": "Why: go to the reason",
        "vs_partial": "Why Partial or not comparable", "vs_partial_note": "For each Armbian cell marked Partial, the node the feature needs that this branch's device tree leaves out or disables, or that no driver in its kernel claims. On edge and current, mainline-based kernels, that is a real gap in the tree. On a vendor kernel it only says the mainline description does not fit: vendor trees are written another way, so the hardware may well work there. Not comparable: mainline has the feature's node and the vendor tree has nothing at that place; the reason names the node and where mainline has it, so it can be looked for.",
        "src_view": "Show", "src_mainline": "Mainline {tag}", "src_branch": "Armbian {branch}",
        "armbian_view_note": "What Armbian's {branch} kernel package ships for each board: its own device tree, judged by the same rules, with the drivers that package builds. Boards Armbian does not build on {branch} are left out.",
        "armbian_view_none": "No board with this SoC has an Armbian {branch} kernel to check.", "col_kernel": "Kernel",
        "legend": "Legend", "legend_release": "Release it was first described in", "legend_none": "No such node in that release", "legend_none_dt": "No such node in this device tree",
        "soc_support": "SoC support",
        "releases": "Kernel releases", "releases_sub": "{n} releases with changes, v6.1 to {tag}",
        "releases_note": "For each mainline release: boards whose device tree arrived, features that became described on boards already there, and any that stopped being described.",
        "rel_added": "New boards", "rel_gained": "Newly described", "rel_lost": "No longer described",
        "rel_none": "Nothing changed for these boards.",
        "peripherals": "Peripherals",
        "peripherals_note": "Chips on this board's buses as its device tree describes them in {tag}, and whether a mainline driver claims each one. A module the kernel finds by USB or PCIe enumeration, and so not written into the device tree, is not listed.",
        "col_chip": "Chip", "col_node": "Node", "col_enabled": "Enabled", "col_driver_status": "Driver",
        "yes": "Yes", "no": "No", "drv_since": "Since {tag}", "drv_id": "Matched by chip ID", "drv_none": "No driver in mainline", "drv_bus": "Bound by its bus ID (USB, PCI, SDIO)",
        "soc_support_note": "For each feature: the first release whose SoC device tree has its node, the first release in which a driver claims that node (counted from when the node exists), and how many boards describe it in {tag}.",
        "col_soc_dt": "In SoC device tree", "col_driver": "Driver matches", "col_boards_desc": "Boards describing it",
        "col_first_board": "First board", "not_yet": "Not yet", "or_earlier": "{tag} or earlier", "show_nodes": "Show the device tree node each value comes from", "see_method": "How since is read (Method)",
        "since_scan_note": "Features are followed release by release from {first}, the first release scanned, so “{first} or earlier” means the feature was already described then; it may go back further. The board's own tree is followed through every release, which is how it is known to be in mainline since {board}.", "board_level": "Board level",
        "matrix_cells_note": "A cell gives the release in which that board's feature was first described; Partial and Not enabled are as of {tag}.",
        "soc_note": "Every board with this SoC, at mainline {tag}. Described means the device tree enables the feature and a driver claims it, not that it works.",
        "on_this_page": "On this page", "toggle_jump": "On this page",
        "about_title": "Method",
        "m_since": "In mainline since", "m_since_body": [
            "A board is in mainline from the first release whose arch/arm64/boot/dts/<vendor> directory has its .dts file. Releases from v4.0 to the start of the feature scan are listed once each through the GitHub API and kept; the feature scan itself starts at {first}.",
            "It follows the file name. A board whose file was renamed (rk3399-rock-pi-4.dts became rk3399-rock-pi-4a.dts in v5.10) reads from the rename.",
            "A feature's since is the first scanned release from which it stays described. Since the scan starts at {first}, {first} there means {first} or earlier, and the pages say so.",
        ],
        "m_denom": "What the counts are out of", "m_denom_body": "Each SoC has its own feature list, so a board's count is out of its SoC's list, not one shared total: 12 of 12 on one SoC and 13 of 17 on another are not ranked by the bare numbers. The board list sorts by share. Board-level features (RTC, USB-C power delivery) count only where the board has the part.",
        "m_col_soc": "SoC", "m_col_feats": "Features judged", "m_col_board_level": "Of them board-level",
        "m_pair": "Pairing Armbian with mainline", "m_pair_body": [
            "Each Armbian board file is paired with mainline trees by the first of these that holds, all from Armbian's and U-Boot's own data:",
        ],
        "m_tiers": [
            ("1", "Armbian's BOOT_FDT_FILE is a mainline tree of the same name."),
            ("1s", "The same, after dropping a boot-media suffix (rock-4d-spi is rock-4d)."),
            ("1p", "The same board under another SoC name of its family (rk3588s-radxa-e52c is rk3582-radxa-e52c), when only one fits."),
            ("u", "The file names no tree, so U-Boot's default is the one it boots: its BOOTCONFIG defconfig in mainline U-Boot names it, and that tree is plainly this board (the same model codes; Armbian often borrows a sibling's U-Boot)."),
            ("ua", "The same, where the defconfig is Armbian's own: one of Armbian's U-Boot patches adds it and names the tree."),
            ("c", "The board's product names begin mainline models of the same maker and SoC: one Armbian file can cover several trees (Orange Pi 3B v1.1 and v2.1; NanoPi R6S and R6C). A model named exactly wins over its variants."),
            ("m", "One image for a maker's whole line: the file names no tree and its product name is the maker's compatible prefix (Raspberry Pi: raspberrypi), so every tree of that maker in its vendor directory; each is compared where the kernel package ships its dtb."),
            ("2", "Its name is plainly one tree's: same SoC, its model codes, and well ahead of the next."),
            ("override", "overrides.yaml, for what the data cannot say (a board sold under two names)."),
        ],
        "m_pair_counts": "Armbian boards paired, by rule: {counts}. Not paired: {n}, each on a page of its own under Only in Armbian, with its reason: Armbian's own tree that mainline does not carry, a mainline tree booted under another name (not paired on a guess), or no tree named. A board on a mainline page is never also there.",
        "m_terms": "Words in the Mainline and Armbian table", "m_terms_rows": [
            ("Partial", "The feature's own node is there and enabled, but a node it needs is disabled, missing or unclaimed. The reason is linked."),
            ("No node", "A mainline-based Armbian tree (edge, current) lacks a node mainline has at the release it is based on: a real gap. The reason names the node and where mainline has it."),
            ("Not comparable", "A vendor kernel's tree has nothing where mainline has the feature's node. Vendor trees are written another way, so this says nothing either way; the reason names the node to look for."),
            ("Marked cell", "Differs from mainline: edge and current against mainline at their base release, vendor against the latest."),
        ],
        "m_patches": "Where patch states come from", "m_patches_body": [
            "The patches are Armbian's (armbian/build, patch/kernel/archive/<family>-<version>) and OpenWrt's (target/linux/<target>/patches-<kernel>), as each source's commit read in that build has them; each patch links to its file at that commit. A device tree patch belongs to the boards whose tree files it changes; a driver patch to the boards whose mainline tree enables a node that driver claims, from their own Armbian family's kernels.",
            "Whether a change is in mainline or linux-next comes from kernel.org's git: the patch is applied in reverse to the files of the newest release and of the newest linux-next tag, and applies when its change is already there. Going back release by release, the oldest of the unbroken run it applies to is the release it arrived in. No history is needed, and nothing here guesses whether a patch will be merged.",
            "Whether it is on a mailing list comes from patchwork.kernel.org's REST API: first by patchwork's own hash of the diff (so a reworded subject still matches), else by subject; for a driver, in the projects of the lists the kernel's MAINTAINERS names for its files, the vendor's last. State, version and date are patchwork's; the series' newest version is found and shown first. The lore link is made from the Message-ID patchwork gives: lore's pages are not fetched, by the build or otherwise.",
            "The build runs twice a day. Patchwork's answers are kept a week before being asked again; the release a change arrived in is kept for good, as releases do not change."],
        "m_patch_states": [
            ["Merged in mainline since vX", "The change is in that release and every one after; linked to the file's history at that release."],
            ["Merged in linux-next (next-YYYYMMDD)", "In the newest linux-next tag, not in a release yet."],
            ["… has a file it adds, in another form", "A file the patch adds is in that tree, its content differs: merged another way or reworked."],
            ["On the list: vN, patchwork state, last activity", "On patchwork, in the series' newest version; the line below says how the copy carried here differs (the versions with the same content, or only the same subject). A list quiet for six months reads its month only."],
            ["Only in Armbian (or OpenWrt)", "None of the above found."]],
        "m_accuracy": "How it is checked", "m_accuracy_body": [
            "Unit tests cover the judging rules, the matching tiers (with the cases that went wrong before: sibling U-Boots, other makers' boards of the same name), the kernel image reader and the cache.",
            "Every cache file carries a fingerprint of the code that made it; other code re-extracts it. Once a week everything is extracted again from nothing and compared with the cache; a difference is a warning on the run.",
            "Where KernelCI boots a board in its labs (ROCK 5B, ROCK 4D, ROCK 3A, ROCK Pi 4B, Pine64+ and a few more), the board's summary gives its boots over the last 30 days: the one sign on this site that a board actually runs. It comes from KernelCI's dashboard, paired by the .dts name.",
            "There is no hand-checked accuracy figure. Each board page links the device tree it was judged on; a reader can check any cell against it, and the report link is for what is wrong.",
        ],
        "rules": "How a feature is judged", "sources": "Sources", "data": "Data",
        "rules_body": [
            "Each board's device tree is compiled the way the kernel builds it (cc -E and dtc), for every release tag, and read back from the DTB. A hand-written map lists, per SoC, which device tree nodes make up each feature.",
            "Described: the feature's own node is enabled, every node it needs is enabled, and an in-tree driver claims each one (a compatible string in an of_device_id table under drivers/ or sound/).",
            "For Armbian's kernels the same rules run on the device tree each kernel package ships, and a driver counts when that package builds it: its modules.alias or modules.builtin.modinfo lists the compatible, or the compatible string is in the kernel image, where a built-in driver keeps its match table. Older kernels such as vendor 6.1 list few built-in drivers, so the image is what sees them. Rarely, a string the kernel only uses to look a node up would count as well.",
            "Partial: the feature's own node is enabled, but a node it needs is disabled or has no driver.",
            "Not enabled: the SoC has the node, this board does not enable it. Blank: the node does not exist in that release.",
            "Needs firmware and needs userspace are hints only: those features also need files or libraries outside the kernel.",
            "Nothing here says a feature works. It says what mainline describes.",
        ],
        "src_kernel": "Mainline kernel", "src_kernel_v": "torvalds/linux release tags {first} to {last}",
        "src_armbian": "Armbian boards", "src_armbian_v": "armbian/build {v}, read with Armbian's board-inventory.py",
        "src_apt": "Armbian kernels", "src_apt_v": "{v}: the newest linux-image package per branch",
        "generated": "Generated", "json": "Machine-readable", "json_v": "boards.json (schema {s})",
        "report": "Report a wrong result",
    },
    "zh": {
        "site": "SBC Mainline", "lang_name": "中文", "other_lang": "English",
        "boards": "板子", "socs": "SoC", "about": "判定方法",
        "nav_site": "页面", "nav_socs": "SoC", "overview": "概览", "compare_socs": "SoC 对比",
        "compare_note": "每个功能在每款 {vendor} SoC 上的情况：SoC 设备树从哪个版本开始有它的节点；硬件有但主线还没有节点的写还没有；不适用的留空。",
        "vendor_sub": "{n} 款 SoC，{b} 块板子，主线 {tag}",
        "vendor_note": "主线 Linux 里有板子的每一款 {vendor} SoC。点开一款可以看到它的支持表，以及每块板子的每个功能。",
        "col_boards_n": "主线里的板子", "col_armbian_n": "Armbian 支持的", "col_first": "最早进入主线的板子", "nav_elsewhere": "其他", "author": "作者主页", "meta_board": "{model}（{soc}）：主线 {tag} 描述了 {total} 项功能里的 {n} 项，{since} 起进入主线。",
        "meta_armbian": "Armbian：{branches}。",
        "meta_soc": "{name}：主线 {tag} 里有 {n} 块板子。每块板子描述了哪些功能、从哪个版本开始，以及 Armbian 内核带的情况。",
        "meta_vendor": "{name}：主线 {tag} 里有 {n} 款 SoC、{b} 块板子，按功能逐项对比。",
        "meta_releases": "从 v6.1 到 {tag}，每个主线内核版本给这些板子带来了什么：新板子，以及新描述的功能。",
        "meta_finder": "按主线 Linux 描述的功能找单板电脑。",
        "meta_about": "SBC Mainline 怎么判断一个功能：像内核构建那样编译板子的设备树，并且每个节点都有内核里的驱动匹配。",
        "search_site": "搜索板子、SoC 和页面", "search_close": "关闭搜索", "search_results": "搜索结果", "search_none": "没有匹配", "search_more": "还有 {n} 个，多输入几个字来缩小范围", "search_soc": "SoC", "search_page": "页面", "search_armbian_only": "仅 Armbian", "search_feature": "主线在 {n} 块板子上已描述", "lang_dialog": "显示语言", "search_web": "在网上搜索", "select": "选择", "cancel": "取消", "close": "关闭", "github_repo": "GitHub 上的源代码", "contact": "联系", "source": "源代码",
        "foot_pages": "页面", "foot_data": "数据", "foot_about": "按板子列出主线内核描述了哪些功能，由内核源码和 armbian/build 自动生成。",
        "foot_write": "关于这里的任何内容都欢迎来信，包括指出哪里写错了。",
        "copyright": "版权所有", "view_source": "查看页面源代码", "about_site": "关于本站",
        "changelog": "changelog.json", "back_to_top": "回到顶部", "close_about": "关闭关于本站",
        "ab_design": "设计系统", "ab_analytics": "访问统计", "ab_analytics_v": "页面里没有。本站经由 Cloudflare 提供，它和任何主机一样能看到每次请求。",
        "ab_elsewhere": "外部加载", "ab_elsewhere_v": "有照片的板子会从 Armbian 的图片缓存加载板子照片。字体、样式和脚本都由本站提供。",
        "photo_credit": "照片：Armbian",
        "ab_device": "保存在你的设备上", "ab_device_v": "你选择的亮色或暗色，没有别的。",
        "ab_search": "搜索", "ab_search_v": "在你的浏览器里进行，输入的内容不会发送到任何地方。", "ab_search_zh": "中文会对应到英文名：厂商自己用的中文名（瑞芯微、香橙派）来自 {names}，每条都附有出处页面；其余的词通过 {cedict} 词典对应（CC BY-SA 4.0）。",
        "ab_made": "作者", "ab_source": "源代码", "ab_licence": "许可证",
        "ab_strapline": "发布它的工作流每天重建两次：新的内核版本只扫描一次，Armbian 每次重新读取，页面根据结果重新生成。",
        "nav": "站点", "skip": "跳到正文", "theme": "切换亮色和暗色", "menu": "站点导航",
        "home_sub": "{n} 块板子，主线 {tag}，{date} 更新",
        "about_page": "从这里开始",
        "start_body": "主线 Linux 里有设备树的每一块 arm64 板子，包括 {vendors}：{tag} 描述了哪些功能、从哪个版本开始，以及 Armbian 提供什么。“已描述”指设备树启用了节点、并且有内核驱动匹配，不代表功能能用。",
        "start_links": [["finder/", "找板子", "回答几个问题，列出有你要的功能的板子"],
                        ["compare/", "对比板子", "两三块板子并排看"],
                        ["check/", "检查设备树", "在浏览器里找出自己的 .dts 或 .dtb 里的错误"],
                        ["#boards", "全部板子", "下面的表格，可以搜索和筛选"],
                        ["about/", "判定方法", "每个结果是什么意思、从哪里来"]],
        "start_socs": "按芯片看",
        "json_button": "下载 boards.json",
        "filter_soc": "SoC", "filter_vendor": "厂商", "filter_armbian": "Armbian 支持", "filter_search": "搜索",
        "filter_openwrt": "OpenWrt", "openwrt_yes": "OpenWrt 支持", "openwrt_no": "OpenWrt 不支持",
        "filter_cover": "主线覆盖 Armbian", "cover_opts": {"covers": "已覆盖", "missing": "还差功能", "unknown": "无法对照", "none": "不在 Armbian 里"},
        "cov_term": "主线覆盖 Armbian",
        "ow": "OpenWrt", "ow_note": "OpenWrt（主分支，即快照版本）里编译这块板子主线设备树的设备，依据是 OpenWrt 的镜像定义写的设备树名。",
        "ow_cols": ["设备", "平台", "内核", "设备树"], "ow_own": "OpenWrt 自己的一份", "ow_mainline": "主线",
        "ow_kernel": "Linux {v}", "ow_link": "固件选择器",
        "opt": "OpenWrt 的设备树补丁", "opt_cols": ["补丁", "OpenWrt", "现在在哪里"],
        "opt_note": "OpenWrt 各平台给这块板子用到的设备树文件打的补丁（openwrt {rev}，target/linux/<平台>/patches-<内核版本>），以及每个补丁现在在哪里，判定方式和上面的 Armbian 一样，照各来源的说法。",
        "pt": "Armbian 的设备树补丁",
        "dpt": "Armbian 的驱动补丁",
        "dpt_note": "Armbian 给这块板子的主线内核打的、改动这块板子主线设备树用到的驱动源码的补丁（armbian/build {rev}），按驱动目录分组，以及每个补丁现在在哪里，照各来源的说法：已合入主线、在 linux-next、在 MAINTAINERS 为这些文件指定的邮件列表上（patchwork），或只在 Armbian 里。",
        "dpt_count": {"release": "{n} 个已合入主线", "next": "{n} 个在 linux-next", "list": "{n} 个在邮件列表上", "unasked": "{n} 个还没查", "none": "{n} 个只在 Armbian 里"},
        "pt_unasked": "还没去邮件列表查，之后的更新会查",
        "pt_note": "Armbian 基于主线的内核给这块板子用到的设备树文件打的补丁（armbian/build {rev}），以及每个补丁现在在哪里，照各来源的说法：改动已经在某个正式版的文件里，就写在主线那个版本；在 linux-next 里同理；patchwork.kernel.org 上有这个补丁（先按内容，再按标题），就写在邮件列表上，显示系列最新一版；列表上的版本已经进了主线或 linux-next，就写已合入；都没有就是只在 Armbian 里。这里不判断补丁会不会被合并。",
        "pt_cols": ["补丁", "Armbian", "现在在哪里"],
        "pt_release": "已合入主线 {tag}", "pt_release_list": "已合入主线 {tag}（列表上 v{v} 的版本）",
        "pt_since": "{tag} 起", "pt_since_earlier": "{tag} 或更早", "pt_next_list": "已合入 linux-next（{tag}，列表上 v{v} 的版本）", "pt_release_file": "主线 {tag} 有它新加的文件，内容不同",
        "pt_next": "已合入 linux-next（{tag}）", "pt_next_file": "linux-next（{tag}）有它新加的文件，内容不同",
        "pt_list": "在邮件列表上：v{v}，patchwork 状态 {state}，最后活动 {date}", "pt_none": "只在 Armbian 里", "opt_none": "只在 OpenWrt 里",
        "pt_reworded": "列表上的标题是“{s}”", "pt_carried": "这里带的{mine}",
        "pt_files": "v{v} 里改动同样文件的是“{s}”；这里带的{mine}",
        "pt_gone": "系列已到 v{v}（{date}），其中没有这个补丁；这里带的{mine}",
        "pt_same": "与 {vs} 内容相同", "pt_subject_only": "标题与 {vs} 相同，内容不同", "pt_and": "、",
        "pt_branch": "{branches}（{kernel}）", "pt_count": "{n} 个补丁",
        "vendor_notes": {"broadcom": "大多数树莓派用户用的是树莓派自己的内核（github.com/raspberrypi/linux），不是主线；Armbian 的树莓派镜像也用它。本页只看主线：不用那个内核时能用什么。树莓派内核自己的设备树里，显示和 GPU 默认是关的，要等固件叠加 config.txt 里写的 overlay 才打开；Armbian 各分支是叠上 Armbian 的 config.txt 对所有型号默认加载的 overlay 之后判定的（vc4-kms-v3d，按固件的 overlay 映射表选该芯片用的版本）。"},
        "drv_line": "驱动：{items}。", "drv_item": "{what} {driver}", "drv_mesa": "Mesa {v} 起支持 {model}", "drv_mesa_first": "Mesa {v} 或更早就支持 {model}",
        "drv_mesa_npu": "Mesa {v} 起，经由 Teflon", "drv_video": "视频走 V4L2，播放器经由 GStreamer 或 FFmpeg 使用，和 Mesa 无关",
        "drv_row": "内核驱动",
        "life": "生命周期",
        "life_note": "kernel.org 还在维护的长期支持（LTS）内核，以及每个是否包含这块板子。每个都按它自己那个正式版的设备树判定（6.12 LTS 按 v6.12）：stable 更新只收修复，不加新的板子支持。",
        "life_lts": "{branch} LTS", "life_no": "不包含：这块板子 {since} 才进入主线。",
        "life_same": "包含（目前 {version}）；已描述的功能和 {tag} 相同。",
        "life_less": "包含（目前 {version}）；和 {tag} 比少：{items}。",
        "life_armbian": "Armbian 支持等级", "life_no_armbian": "Armbian 不构建",
        "use": "数据和徽章", "use_sub": "在别处用这些结果：README 里的徽章、每块板子的订阅、数据文件。",
        "use_badge": "徽章",
        "use_badge_body": "每块板子都有一个徽章，地址是 {url}。它显示主线是否描述了 Armbian 为这块板描述的全部功能（covers Armbian），或者还差几项；Armbian 没有 vendor 内核可以对照时，显示板子从哪个版本进入主线。随每个版本自动更新。每块板子的页面上都有它自己的 Markdown 代码可以复制。",
        "use_badge_ex": "例子",
        "use_feed": "订阅", "use_feed_body": "每块板子都有一个 RSS 订阅，地址是 {url}：每当一个版本改变了它的某个功能就有一条，进入主线时也有一条。中文订阅在 zh/feed/ 下。",
        "use_files": "数据文件",
        "use_files_rows": [["boards.json", "网站用到的每块板子、每个功能、每个 Armbian 分支和数据来源（格式版本 {s}），{size}"],
                           ["compare-en.json、compare-zh.json", "对比页显示的内容，按语言写好"],
                           ["board/<板子>.json", "单独一块板子，内容和 boards.json 里的一样，附带它那颗芯片的功能列表；对比页可以把选中的几块一起下载"],
                           ["changelog.json", "每次数据更新改了什么"]],
        "use_files_note": "每天两次从内核、armbian/build、Armbian 的 apt 索引和 KernelCI 重新生成，里面没有手工填写的内容。代码以 GPL-2.0 发布，在 {repo}。",
        "use_report": "报告问题",
        "use_report_body": "两种表单；从板子页面打开时会自动填好那块板子的链接：",
        "start_use": ["use/", "数据和徽章", "README 徽章、订阅、数据文件"],
        "io": "接口",
        "io_note": "从主线 {tag} 编译出的这块板子的设备树读出，只算板子启用了的。以太网速率取 PHY 的 max-speed，没有就按 PHY 模式推算（RGMII 1 Gbit/s，RMII 100 Mbit/s）。接在 PCIe 上的网卡（比如 RTL8125）不在设备树里，所以这里没有。",
        "io_rows": {"pcie": "PCIe", "ethernet": "以太网", "usb3": "USB 3 控制器", "usb2": "USB 2 控制器（EHCI）"},
        "io_none": "没有启用", "io_mbps": "{n} Mbit/s", "io_gbps": "{n} Gbit/s", "io_count": "{n} × {what}",
        "io_usb2speed": "限 USB 2 速度", "io_roles": {"host": "主机", "otg": "OTG", "peripheral": "仅设备模式"},
        "prof": "按类别概况",
        "prof_note": "和下面几张表是同样的事实，只是按类别归在一起。不打分：每一行说明主线 {tag} 描述了什么、从哪个版本起，以及哪些是 Armbian 有而主线没有的。",
        "prof_cats": {"display": "显示", "graphics": "图形和 AI", "video": "视频和摄像头", "storage": "存储",
                      "network": "网络", "io": "USB 和 PCIe", "board": "板载其他", "validation": "硬件验证"},
        "prof_described": "已描述：{items}。", "prof_partial": "部分：{items}。", "prof_off": "未启用：{items}。", "prof_none": "没有节点：{items}。",
        "prof_since": "{name}（{tag} 起，{n} 个版本）", "prof_since_first": "{name}（{tag} 或更早）",
        "prof_armbian": "Armbian 有、主线没有：{items}。", "prof_arm_item": "{name}（{branches}）",
        "prof_no_kci": "KernelCI 没有实验室在跑这块板子。",
        "dt_files": "设备树文件",
        "dt_files_note": "主线 {tag} 里这块板子的设备树由下面这些文件组成，按 #include 的层次排列。数字是本站有多少块板子用了这个文件；改这个文件，这些板子都会受影响。",
        "dt_users": "{n} 块板子", "dt_shared": "共用文件的板子", "dt_all_family": "本站所有 {soc} 板子", "dt_all_family_more": "{n} 块板子，包括本站所有 {soc} 板子",
        "compare": "对比板子", "compare_sub": "两三块板子并排看，数据和各板子页面相同。",
        "compare_pick": "板子", "compare_slot": "板子 {n}", "compare_none": "选择板子",
        "compare_only_diff": "只显示不一样的行", "compare_json": "下载 JSON", "compare_empty": "至少选两块板子才能对比。",
        "compare_this": "和其他板子对比", "compare_sec": {"summary": "概要", "chip": "芯片", "features": "主线 {tag} 的功能", "armbian": "Armbian"},
        "cl_add": "加入对比", "cl_added": "已在对比清单", "cl_col": "对比",
        "cl_tray": "对比清单 {n}/3：{names}", "cl_go": "对比", "cl_clear": "清空", "cl_full": "对比清单最多放三块板子。",
        "compare_since": "{tag} 起", "compare_branches": "分支", "compare_not_listed": "这颗芯片的功能表里没有这项", "compare_no_controller": "这颗芯片的设备树里没有这种控制器", "compare_no_branch": "Armbian {branch} 没有这块板子的设备树", "compare_sec_branch": "Armbian {branch} 的功能",
        "meta_compare": "把单板电脑并排对比：芯片、每个功能的主线 Linux 支持、Armbian。",
        "spec": "芯片规格",
        "spec_note": "从主线 {tag} 的设备树读出：CPU 和缓存来自 cpu 节点和它们的 OPP 表（每颗芯片取 {board} 等板子的设备树），其余是至少一块用这颗芯片的板子启用了的控制器个数。“—”表示设备树里没有这样的节点：芯片可能有，只是内核还没描述。鼠标停在数值上可以看到它来自哪些节点。制程、内存、功耗不在内核里，所以这里没有。",
        "spec_rows": {"cpu": "CPU", "l1": "一级缓存（每核）", "l2": "二级缓存", "l3": "三级缓存", "gpu": "GPU", "npu": "NPU",
                      "vdec": "视频解码器", "venc": "视频编码器", "hdmi": "HDMI 输出", "hdmi_rx": "HDMI 输入", "dp": "DisplayPort / eDP",
                      "dsi": "MIPI DSI", "camera": "摄像头接口", "ethernet": "以太网 MAC", "pcie": "PCIe", "sata": "SATA",
                      "usb3": "USB 3", "usb2": "USB 2（EHCI）", "usb_otg": "USB OTG", "mmc": "SD / eMMC / SDIO", "ufs": "UFS", "adc": "ADC"},
        "spec_cpu": "{n} × {core}", "spec_mhz": "，最高 {ghz} GHz",
        "spec_freq_none": "；树里没有频率",
        "spec_freq_clocks": "；树里没有频率表，时钟来自 {by}",
        "spec_freq_performance_domains": "；树里没有频率表，性能域属于 {by}",
        "spec_freq_power_domains": "；树里没有频率表，电源域属于 {by}", "spec_l1": "{core}：指令 {i} + 数据 {d}",
        "spec_cores": "{n} 核", "spec_boards": "{n} 块板子",
        "m_cover": "主线覆盖 Armbian",
        "m_cover_body": ["Armbian 任一分支（edge、current、vendor）为这块板判为“已描述”的每个功能，在最新主线里也是“已描述”，就算主线覆盖 Armbian。主线比 Armbian 多出来的功能不算不一致：要回答的是只用主线能不能得到 Armbian 给的全部。",
                         "有两种比法，页面上会写明是哪一种。Armbian 为这块板打包了 vendor 内核、且 vendor 设备树至少描述了 {n} 个功能的，拿主线和它以及所有分支比：vendor 设备树说明板子实际有哪些硬件。没有的（全志、Amlogic 的板子都是），拿主线和 Armbian 基于主线的分支（current、edge）比，这些分支就是主线加 Armbian 的补丁：这时问的是 Armbian 补丁加上的功能主线有没有，不是板子的全部硬件主线有没有。Armbian 有这块板子、但没有能读的设备树的，写“无法对照”。",
                         "主线还差的时候，页面逐项列出缺的功能和它在哪个分支里有。只检查设备树节点和内核自带的驱动，看不到 Armbian 对驱动代码本身打的补丁。"],
        "cov_yes": "是：Armbian {branches} 里已描述的功能，主线 {tag} 全都已描述。",
        "cov_no": "还没有。主线 {tag} 还差：{items}。",
        "cov_item": "{feature}（只在 {branches} 里有）",
        "cov_unknown": "Armbian 有这块板子，但它的内核包里没有能读的设备树，没有可以和主线对照的。",
        "cov_yes_p": "是：Armbian {branches}（主线加 Armbian 的补丁）里已描述的功能，主线 {tag} 全都已描述。",
        "cov_no_p": "还没有。主线 {tag} 还差 Armbian 补丁加上的：{items}。",
        "cov_basis_p": "Armbian 没有这块板的 vendor 内核，所以这里比的是 Armbian 的补丁，不是板子的全部硬件。",
        "cov_basis_p_thin": "Armbian 这块板的 vendor 内核设备树描述的东西太少，看不出板子的硬件，所以这里比的是 Armbian 的补丁，不是板子的全部硬件。",
        "cov_basis_p_shared": "Armbian 的 vendor 内核给这块板用的是和别的板子共用的设备树（{dtb}），看不出是哪块板的硬件，所以这里比的是 Armbian 的补丁，不是板子的全部硬件。",
        "cov_scope": "只检查设备树节点和驱动在不在，Armbian 对驱动代码本身打的补丁不算在内。",
        "cov_scope_dp": "只检查设备树节点和驱动在不在，Armbian 对驱动代码本身打的补丁不算在内，列在「Armbian 的驱动补丁」里。",
        "clear_filters": "清除全部筛选", "remove_filter": "移除筛选",
        "sort_label": "排序",
        "sorts": [["name:asc", "板子名，A 到 Z"], ["name:desc", "板子名，Z 到 A"], ["soc:asc", "SoC"],
                  ["since:asc", "进入主线，最早的在前"], ["since:desc", "进入主线，最新的在前"],
                  ["described:desc", "已描述功能的比例，高的在前"], ["described:asc", "已描述功能的比例，低的在前"],
                  ["armbian:desc", "Armbian 内核，最新的在前"]],
        "of": "{a} / {b}",
        "board_sub": "{soc}，{since} 起进入主线",
        "home_lead": "Arm 板子在主线 Linux 上的支持情况：每个功能、从哪个版本开始，以及发行版内核哪里不同。覆盖 {vendors} 芯片的板子，由内核源码和各发行版的构建配置自动生成。",
        "search": "搜索板子",
        "armbian_yes": "Armbian 支持的", "armbian_no": "Armbian 不支持的",
        "count_all": "{n} 块板子", "count_some": "显示 {total} 块中的 {n} 块",
        "no_match": "没有匹配的板子", "no_match_body": "试试更短的关键词，或清除一个筛选条件。",
        "col_board": "板子", "col_soc": "SoC", "col_vendor": "厂商", "col_since": "进入主线",
        "col_described": "已描述的功能", "col_armbian": "Armbian", "col_openwrt": "OpenWrt", "not_in_openwrt": "OpenWrt 不支持",
        "not_in_armbian": "Armbian 不支持",
        "armbian_only": "只在 Armbian", "ao_sub": "{n} 块板子，主线 {tag}", "ao_about": "关于这些板子",
        "ao_intro": "Armbian 能装，主线里没有对应设备树的板子。每块板子的页面写着 Armbian 的内核启用了哪些功能，以及这些功能在主线里有没有同芯片的板子在用。",
        "ao_state": {"ready": "只缺设备树", "partly": "还缺部分功能", "vendor": "只有厂商内核", "nosoc": "芯片也没有", "generic": "无法对比", "nodata": "读不到设备树"},
        "ao_state_d": {"ready": "Armbian 用接近主线的内核，它启用的功能，主线里都有同芯片的板子在用。",
                       "partly": "同上，但有的功能主线里还没有同芯片的板子用过。",
                       "vendor": "Armbian 只有芯片厂商的内核，没有接近主线的。",
                       "nosoc": "主线里还没有用这颗芯片的板子。",
                       "generic": "Armbian 的设备树里芯片的写法和主线不同，没法对比。",
                       "nodata": "Armbian 的内核包里没读到它的设备树。"},
        "ao_sorts": [["name:asc", "名称"], ["state:asc", "离主线还差什么"], ["described:desc", "启用的功能"], ["armbian:desc", "Armbian 内核"], ["soc:asc", "SoC"]],
        "ao_missing": "离主线还差什么", "ao_features": "启用的功能", "ao_tree": "设备树", "ao_next": "linux-next",
        "ao_tree_v": {"own_tree": "主线没有。Armbian 的是 {t}", "uboot_missing": "主线没有。它的 U-Boot 启动 {t}",
                      "uboot_tree": "主线里没有明确属于这块板子的。它的 U-Boot 启动主线的 {t}", "none": "主线没有，Armbian 也没写明用哪个设备树。"},
        "ao_soc_ok": "主线支持 {soc}，有 {n} 块板子在用", "ao_soc_no": "主线里还没有用 {soc} 的板子。",
        "ao_feat_ok": "Armbian 启用了 {n} 项，主线里都有同芯片的板子在用。",
        "ao_feat_lack": "Armbian 启用了 {n} 项，其中 {m} 项主线里有同芯片的板子在用。没有的：{l}。",
        "ao_next_v": "它的设备树已进 {t}，还没随正式版本发布。",
        "ao_caveat": "这里只比对设备树，没有在硬件上试过。Wi-Fi、网卡之类外接芯片的型号可能和主线板子不同。",
        "ao_board_sub": "{soc}，主线 {tag} 里没有", "ao_board_sub0": "主线 {tag} 里没有",
        "ao_feat_note": "这块板子在 Armbian 内核里的状态，读自内核包里的 {dtb}。最后一列是主线里同芯片的板子从哪一版起有这个功能，空白是还没有。",
        "ao_col_ml": "主线", "ao_col_ml_hint": "同芯片的板子", "ao_no_feat": {"nodata": "这块板子的设备树不在已读到的 Armbian 内核包里，所以列不出功能。",
                       "nosoc": "本站的功能表按芯片从主线设备树得来，主线里还没有这颗芯片。", "generic": "Armbian 给这块板子的设备树里，芯片的写法和主线不同，所以列不出功能。"},
        "ao_home": "Armbian 还支持 {n} 块主线里没有的板子，其中 {r} 块只缺设备树。", "ao_home_link": "查看这些板子",
        "ao_meta": "Armbian 支持、主线 Linux 里没有设备树的板子，以及每块还差什么。",
        "ao_moved": "{name} 已进入主线", "ao_feed_not": "主线 {tag} 里没有", "ao_feed_next": "设备树已进 linux-next", "ao_feed_in": "已进入主线：{model}",
        "ao_feed_desc": "Armbian 为这块板子提供的内核，以及它进入主线 Linux 的进展。", "ao_compare": "不在主线", "ao_device": "类型",
        "chassis": {"handset": "手机或掌机", "tablet": "平板", "laptop": "笔记本", "convertible": "二合一", "watch": "手表",
                    "battery": "带电池的整机（设备树描述了电池）", "keyboard": "笔记本（设备树描述了内置键盘或它的控制器）", "input": "笔记本或平板（设备树描述了内置键盘、触摸板或触摸屏）", "gamepad": "游戏掌机（设备树描述了摇杆）",
                    "screen": "自带屏幕的整机（设备树描述了专为它做的屏）"},
        "col_support": "支持等级", "col_branches": "分支",
        "summary": "概要", "features": "功能", "notes": "备注", "armbian": "Armbian",
        "soc": "SoC", "vendor": "厂商", "dts": "设备树", "since": "进入主线",
        "compatible": "Compatible",
        "armbian_board": "板子", "arm_vendor": "Armbian 里的厂商", "support": "支持等级", "maintainers": "维护者", "none": "未列出",
        "branches": "分支", "page": "Armbian 页面",
        "kernel": "Linux {v}", "vendor_kernel": "厂商内核，不能和主线对照",
        "mainline_plus": "主线 {tag} 加 Armbian 补丁",
        "no_package": "没有找到内核包",
        "no_armbian": "Armbian 不构建这块板子。",
        "matrix_note": "已描述指板子的设备树启用了这个功能需要的所有节点，并且每个节点都有内核里的驱动匹配。不代表功能能用。变化一列列出状态改变的每个版本。",
        "col_feature": "功能", "col_from": "自", "col_history": "变化", "no_node": "无节点", "list_sep": "，",
        "needs_firmware": "需要固件", "needs_userspace": "需要用户态",
        "levels": {"described": "已描述", "partial": "部分", "disabled": "未启用", "absent": ""},
        "partial_notes": "{tag} 里标为部分的功能缺了什么。",
        "soc_sub": "{n} 块板子，主线 {tag}",
        "generic_note": "这些板子用的 SoC 还没有专门的功能映射，所以每个功能按通用规则判定：只要有这类节点启用并且有驱动匹配就算。它们不会出现部分这一状态。",
        "finder": "找板子",
        "finder_sub": "回答几个问题，最后列出符合条件的板子。",
        "sc": "内核源码检查",
        "sc_errors": "内核源码里有 {n} 处问题", "sc_error": "内核源码里有 1 处问题",
        "sc_none": "没在内核源码里找到矛盾",
        "sc_none_meta": "socc {v}，Linux {tag}。它只把源码的各部分互相对照，板子能不能用是另一回事。",
        "sc_errors_meta": "socc {v}，Linux {tag}。问题在内核对这块板子的描述里，不在你的板子上。",
        "sc_not": "未检查", "sc_not_soc": "socc {v} 没有这颗 SoC 的数据。", "sc_not_failed": "socc {v} 没能检查完这块板子的设备树。",
        "sc_not_new": "最近一次检查（socc {v}，Linux {tag}）时还没有这块板子。",
        "sc_card": "内核源码里的问题",
        "sc_card_note": "在 Linux {tag} 里，这块板子的设备树源码有自相矛盾的地方。这是内核描述里的错误，不是你的板子有故障。由 {socc} 读源码找出，没有在硬件上试过。具体说明为英文。",
        "m_socc": "内核源码检查",
        "m_socc_body": ["{socc} {v} 读每块板子在 {tag} 的设备树，找互相矛盾的地方：两个启用的设备选了同一个引脚，节点名里的地址和 reg 不一样。板子页面列出它报的错误，警告不列。占用同一段寄存器或同一条 SoC 中断的设备也会列出；几个芯片接在同一个中断脚上，或者和内存重叠的，不列，因为那算不算错要看板子和引导程序。",
                        "它把源码和自身对照，再和这颗 SoC 的引脚、地址数据对照。没有错误不等于板子能用。socc 没有数据的 SoC 不作判断，那些板子写“未检查”。{tag} 的情况：检查了 {checked} 块板子，其中 {bad} 块有错误，{no} 块未检查。"],
        "chk": "检查设备树",
        "chk_sub": "找出一份设备树里自相矛盾的地方：两个设备用同一个引脚、供电指向的不是稳压器、地址重叠。可以检查正在写的 .dts，也可以检查编译好的 .dtb。",
        "chk_meta": "在浏览器里用 socc 检查 .dts 或 .dtb 里的矛盾，文件不会上传。",
        "chk_file": "文件", "chk_choose": "板子的 .dts 或 .dtb，有自己的 .dtsi 就一起选上",
        "chk_choose_note": "板子不在主线里也能查：Armbian 的、厂商的、自己写的都行。用到的主线 {tag} 文件（比如 {ex}）会自动找到，不用添加；只有你那套内核才有的文件要一起选上。也可以把文件直接拖到页面上。总共不超过 {max} MB。",
        "chk_paste_note": "按 Ctrl+Enter 开始检查。",
        "chk_example": "或者先看个例子：", "chk_example_clean": "没有错误的", "chk_example_conflict": "两个设备抢一个引脚的",
        "chk_paste": "或者粘贴源码", "chk_go": "检查", "chk_stop": "停止", "chk_result": "结果",
        "chk_nojs": "这个页面需要 JavaScript：检查在浏览器里进行。",
        "chk_private": "你的文件去了哪里",
        "pads_card": "用到的引脚", "pads_show": "显示 {n} 个引脚", "pads_filter": "筛选引脚", "pads_filter_hint": "例如 gpio0、i2c、uart2", "pads_some": "显示 {n} 个",
        "sc_same": "这里的 {of} 块 {soc} 板子有 {n} 块也这样，所以错误多半在它们共用的 .dtsi 里。",
        "chk_private_body": ["哪里也没去。检查在这个浏览器标签页里进行，用的是编译成 WebAssembly 的 Python。页面的安全策略只允许它连接本站，而本站只是一组静态文件，没有接收上传的东西。",
                             "主机能看到的只有：这个页面被打开过，以及取了哪家芯片厂商的内核文件，例如 rockchip。检查程序约 {mb} MB，用到上面的表单时才下载，之后浏览器会留着。"],
        "chk_covers": "能查出什么",
        "chk_covers_body": ["检查是把一份设备树的各部分互相对照，再和这颗 SoC 的引脚和地址数据对照。没有错误，意思是没找到矛盾，不等于板子能启动，不等于硬件描述完整，也不等于数值适合这块板子。",
                            "socc 在主线的 {n} 块板子上试过，用的是下面这些 SoC。其他 SoC 页面会先说明，你要看才显示结果。",
                            "列完问题之后，还会给出地址和中断冲突、用到的引脚，以及和主线的对比。和主线不同不等于有错，这些内容也都不涉及电压是否合适。"],
        "chk_socs": "显示这些 SoC",
        "filter_source": "内核源码", "source_opts": {"bad": "有问题", "ok": "没找到问题", "no": "未检查"},
        "m_socc_list": "列出有问题的板子",
        "chk_soft": "软件", "chk_soft_socc": "检查本身，MIT 许可证", "chk_soft_py": "浏览器里的 Python，MPL 2.0", "chk_soft_wheels": "MIT 和 BSD 许可证",
        "chk_soft_kernel": "Linux {tag} 的设备树源码，许可证以各文件写明的为准",
        "chk_card_own": "检查自己的设备树",
        "chk_js": {"loading": "正在加载检查程序，第一次需要几秒。", "includes": "正在加载 {vendor} 的包含文件。", "checking": "正在检查。",
                   "done": "完成，结果在下面。", "done_first": "检查结果在下面，接着查冲突，和主线对比，再列引脚。", "stopped": "已停止。", "choose": "先选一个文件，或者粘贴设备树。",
                   "one_board": "只选一个 .dts 或 .dtb，它包含的文件应以 .dtsi 或 .h 结尾。",
                   "too_big": "一共 {size} MB，这里最多检查 {max} MB。", "unreadable": "读不了这个文件。",
                   "too_long": "检查用时太长，已停止。", "no_start": "检查程序没能启动。它需要较新的浏览器和本站的文件，请再试一次。",
                   "failed": "检查出错停止：{message}",
                   "no_file": "Linux {tag} 和你选的文件里都没有 {names}。如果你的内核源码里有，现在选上它就行，会加到已选的文件里。",
                   "and_more": "等，还有 {n} 个",
                   "no_macro": "它包含的文件都没有定义宏 {names}，定义它们的头文件也要一起选上。",
                   "no_label": "它包含的文件都没有定义 {names}。它用到的主线 {tag} 文件里没有，所以这份设备树多半是给打过补丁的内核（Armbian 或厂商的）写的。请把那套内核里定义它的 .dtsi 也选上，一般就是 SoC 的那个，同名时会用你的，不用主线的。",
                   "vendor_tree": "这是给厂商内核写的设备树，里面有主线没有的东西，比如 {names}。只有对照主线才有意义的检查没有做。",
                   "vendor_compared": "只把总线上的芯片和主线 {tag} 里的 {board}（{file}）对照，因为厂商内核的设备树其余部分写法不一样。不同之处说明主线多了什么、少了什么，不是要你去改。",
                   "vendor_same": "总线上的芯片和主线 {tag} 里的 {board}（{file}）一样。厂商内核的设备树其余部分写法不一样，没有对照。", "chips_same": "芯片相同",
                   "partial": "设备树引用的有些东西没找到。其余部分照常检查了，和它们有关的没有查。",
                   "file": "文件", "soc_unknown": "没认出来", "board": "主线里的板子", "result": "发现", "counts": "错误 {e}，警告 {w}，提示 {i}",
                   "untested": "socc 还没有在主线里用这颗 SoC 的板子上试过，对这颗芯片了解很少，报出来的问题可能是错的。",
                   "untested_none": "它什么都没报，但在这里说明不了什么。", "show_anyway": "仍然显示结果",
                   "untested_shown": "结果不可靠：socc 没有在这颗 SoC 上试过。每一条都要先对照源码再决定信不信。",
                   "incomplete": "检查不完整，这些规则出错了：{rules}。", "overlay": "这是一个 overlay，它在基础设备树里引用的内容没法检查。",
                   "no_errors": "没找到矛盾。这不说明板子能用。",
                   "has_errors": "每个错误都是源码里的矛盾。改之前先对照原理图。具体说明为英文。",
                   "severity": {"error": "错误", "warning": "警告", "info": "提示"}, "group": {"error": "错误", "warning": "警告", "info": "提示", "mainline": "主线里也有"},
                   "at": "位置", "fix": "可能的改法：", "shared": "主线 {tag} 的 {of} 块 {soc} 板子里，有 {n} 块也这样。",
                   "known": "主线 {tag} 里这块板子的文件也这样。",
                   "only_mainline": "没有主线之外的新问题：下面每一条，主线 {tag} 里这块板子的文件或者多数同 SoC 的板子也有。",
                   "working": "正在查", "none": "没有发现", "part_failed": "这个文件算不出来",
                   "parts": {"conflicts": "地址和中断冲突", "mainline": "和主线对比", "pads": "用到的引脚"},
                   "report": "报告", "copy": "复制", "as_text": "文本", "copied": "报告已复制。", "not_copied": "浏览器不允许复制，请下载文本。",
                   "no_errors_note": "检查只是把源码的各部分互相对照，不说明板子能不能用。",
                   "conflicts_none": "没有两个启用的设备占用同一段地址，也没有不该共用的中断线被共用。",
                   "conflicts_note": "两个启用的设备占了同一样东西。内核只会给其中一个，或者两个都会响应。具体说明为英文。",
                   "conflict_one": "1 处冲突", "conflict_n": "{n} 处冲突", "in_dtsi": "所以错误多半在内核的某个 .dtsi 里，不在你的文件里。",
                   "undecoded": "reg 和总线的单元数对不上，没有参加比较：{nodes}。",
                   "shared_lines": "本来就共用的中断线（{n}）", "shared_label": "本来就共用的中断线", "shared_head": ["中断线", "设备", "为什么可以共用"],
                   "pads_none": "没有启用的设备选用引脚。", "pads_n": "{n} 个引脚",
                   "pads_note": "启用的设备选用的引脚，和它们当 GPIO 用的引脚，都照源码所写。写成 level 的驱动强度是这颗 SoC 自己的档位，不是毫安数。",
                   "pads_head": ["引脚", "功能", "上下拉", "驱动强度", "使用者"], "level": "level",
                   "direction": {"input": "输入", "output": "输出"}, "pull": {"none": "无", "up": "上拉", "down": "下拉", "default": "默认", "bus-hold": "保持"},
                   "same": "和主线 {tag} 里的 {board}（{file}）描述的硬件完全一样。", "same_short": "没有不同",
                   "compared": "和主线 {tag} 里的 {board}（{file}）对照。不同不等于有错，给别的内核版本写的文件本来就会有很多不同。",
                   "chips": "总线上的芯片", "chips_head": ["不同", "节点", "主线", "你的文件"],
                   "chip": {"missing": "你的文件里没有", "disabled": "在你的文件里被禁用", "other": "芯片不同", "extra": "只有你的文件里有"},
                   "differ_chip": "1 个芯片不同", "differ_chips": "{n} 个芯片不同", "differ_one": "1 处不同", "differ_n": "{n} 处不同",
                   "tree_n": "节点和属性（{n}）", "tree_note": "开头是 - 的是主线的，开头是 + 的是你的。标签、注释和先后顺序不算。", "tree_more": "还有 {n} 处没有列出。"},
        "finder_nojs": "这个页面需要 JavaScript。板子页的列表不用 JavaScript 也能用。",
        "f_step_kernel": "内核", "f_step_armbian": "Armbian", "f_step_needs": "功能", "f_step_soc": "SoC", "f_step_result": "结果",
        "f_kernel_q": "板子要跑哪种内核？",
        "f_kernel_mainline": "主线 Linux", "f_kernel_mainline_d": "只要主线内核里有设备树的板子。",
        "f_kernel_any": "主线，或经由 Armbian 的厂商内核", "f_kernel_any_d": "也包括 Armbian 支持、但主线没有设备树的板子。它们的功能没法检查，所以只要选了任何功能就会被筛掉。",
        "f_armbian_q": "需要 Armbian 镜像吗？",
        "f_armbian_any": "无所谓", "f_armbian_any_d": "任何板子，不管 Armbian 有没有构建。",
        "f_armbian_yes": "需要，内核不限", "f_armbian_yes_d": "Armbian 为这块板子构建镜像，任何分支都行，包括厂商内核。",
        "f_armbian_mainline": "需要，而且要基于主线的内核", "f_armbian_mainline_d": "Armbian 为这块板子构建 current 或 edge 分支：主线加 Armbian 补丁。",
        "f_needs_q": "主线设备树必须描述了哪些功能？",
        "f_needs_q_armbian": "Armbian 内核的设备树必须描述了哪些功能？", "f_on": "在 Armbian {b} 上",
        "f_needs_d": "都不勾表示没有要求。已描述指板子的设备树启用了它并且有驱动匹配，不代表能用。",
        "f_soc_q": "哪些 SoC？", "f_soc_d": "都不勾表示不限 SoC。",
        "f_result_q": "{n} 块板子符合条件", "f_result_none": "没有板子同时满足这些条件。返回去去掉一个要求试试。",
        "f_back": "上一步", "f_next": "下一步", "f_restart": "重新开始", "f_share": "这个页面的网址会记下你的选择，可以直接分享。",
        "f_steps": "步骤",
        "vs_armbian": "主线与 Armbian", "mainline_col": "主线 {tag}",
        "vs_note": "每个功能用同样的方法分别判定：主线的设备树，以及 Armbian 每个分支为这块板子打包的设备树（{dtb}），驱动按那个内核实际编译的算。标记的格子和主线不同。edge 和 current 是和它们内核所基于的主线版本比的（current 6.18 对照 v6.18），所以那里的标记是 Armbian 的补丁，不是主线后来的改动；vendor 内核上往往只是设备树写法不同，主线有、vendor 设备树里没有的节点，格子里写“无法对比”。",
        "vs_only_diff": "只显示和主线不一样的行", "vs_differs": "和主线不同",
        "vs_no_diff": "这块板上每个功能在各发行版内核上的判定都和主线相同。",
        "vs_both": "主线、Armbian 与 OpenWrt", "vs_openwrt": "主线与 OpenWrt",
        "vs_note_ow": "OpenWrt 一列是那个 target 编出来的设备树：target 内核版本的主线源码，打上它的设备树补丁、换上它自带的设备树，再用同样的方法判定；驱动只要那个 target 的内核配置没有关掉就算。标记的格子和那个版本的主线不同。",
        "vs_vendor_note": "近似：设备树是另一套", "vs_overlays": "叠加了 overlay：{o}", "vs_by_overlay": "加载板子自己的 overlay {o} 后", "vs_against": "对照主线 {tag}", "badge": "徽章",
        "report_row": "报告", "report_row_title": "这一行和源码对不上：打开一份已填好的报告",
        "report_title": "报告问题", "report_data": "页面和源码对不上", "report_hw": "板子实际表现不一样",
        "report_note": "结果只从源码生成；报告要在源码或实机测试确认后才会改变结果。前一种只需要源码行的链接，后一种需要板子的日志。",
        "next_title": "linux-next 预告", "next_rel_title": "下个版本预告（{tag}）", "next_rel_rail": "下个版本（预告）",
        "next_note": "来自 linux-next {tag}，和 {latest} 对比：还没发布，linux-next 里的东西有时会被撤掉。这里只是下个版本可能带来的变化。",
        "kci": "KernelCI", "kci_v": "最近 {days} 天在 KernelCI 实验室启动 {n} 次，失败 {fail} 次",
        "feed_title": "{model}：主线 Linux 和 Armbian", "feed_desc": "主线 Linux 对这块板子的描述按版本的变化，以及 Armbian 内核的变化。",
        "feed_level": "{feature}：{level}", "feed_kernel": "Armbian {branch}：Linux {kernel}", "feed_kernel_gone": "Armbian {branch}：不再构建", "feed_day": "{date} 的变化",
        "feed_release": "Linux {tag}", "feed_added": "{tag} 起进入主线", "subscribe": "订阅更新 (RSS)",
        "badge_says_covers": "显示的是：主线 {tag} 覆盖 Armbian（Armbian 为这块板描述的功能，主线全都描述了）。",
        "badge_says_missing": "显示的是：主线 {tag} 比 Armbian 少 {n} 项（{items}）。",
        "badge_says_since": "显示的是：{since} 起在主线里（Armbian 里没有可对照的）。",
        "badge_says_since_none": "显示的是：{since} 起在主线里（这块板子不在 Armbian 里）。",
        "badge_note": "可以贴到板子的 README 或 wiki 里：显示主线是否覆盖了 Armbian 为这块板描述的功能（或还差几项），随每个版本自动更新。Armbian 没有 vendor 内核时比的是 Armbian 的补丁；没有可对照的，显示板子从哪个版本进入主线。",
        "badge_alt": "{model} 的主线 Linux 支持", "vs_no_tree": "Armbian {branches}：内核包里没有这块板子的设备树，所以没有可对比的。", "vs_na": "无法对比", "vs_na_title": "主线有这个节点，vendor 设备树里没有：它的写法不同，所以说明不了有没有这个功能", "why_link": "原因：跳到下面的说明",
        "vs_partial": "为什么是部分或无法对比", "vs_partial_note": "Armbian 每个标为部分的格子：这个功能需要的节点，在这个分支的设备树里没有或没启用，或者它的内核里没有驱动匹配。edge 和 current 是基于主线的内核，这是设备树里真实的缺口；vendor 内核只说明主线的描述方式对不上，vendor 设备树的写法不同，硬件在那边很可能是能用的。无法对比：主线有这个功能的节点，vendor 设备树在对应位置什么也没有；原因里写出缺的节点和它在主线里的路径，可以自己去找。",
        "src_view": "查看", "src_mainline": "主线 {tag}", "src_branch": "Armbian {branch}",
        "armbian_view_note": "Armbian {branch} 内核包给每块板子带的东西：它自己的设备树，用同样的规则判断，驱动看这个包实际编进去的。Armbian 没有 {branch} 内核的板子不列出。",
        "armbian_view_none": "这个 SoC 的板子都没有可以检查的 Armbian {branch} 内核。", "col_kernel": "内核",
        "legend": "图例", "legend_release": "从哪个版本开始已描述", "legend_none": "那个版本里没有这个节点", "legend_none_dt": "这个设备树里没有这个节点",
        "soc_support": "SoC 支持",
        "releases": "内核版本", "releases_sub": "v6.1 到 {tag} 有变化的 {n} 个版本",
        "releases_note": "每个主线版本：新进主线的板子、已有的板子里从这个版本开始变成已描述的功能，以及不再是已描述的功能。",
        "rel_added": "新板子", "rel_gained": "新描述的功能", "rel_lost": "不再描述的功能",
        "rel_none": "这些板子没有变化。",
        "peripherals": "外设",
        "peripherals_note": "{tag} 里这块板子的设备树描述的总线上的芯片，以及主线里有没有驱动匹配。内核靠 USB 或 PCIe 枚举找到、没有写进设备树的模块不会列在这里。",
        "col_chip": "芯片", "col_node": "节点", "col_enabled": "已启用", "col_driver_status": "驱动",
        "yes": "是", "no": "否", "drv_since": "{tag} 起", "drv_id": "按芯片 ID 匹配", "drv_none": "主线里没有驱动", "drv_bus": "靠总线 ID 匹配（USB、PCI、SDIO）",
        "soc_support_note": "每个功能：SoC 设备树从哪个版本开始有它的节点，驱动从哪个版本开始匹配这个节点（从节点出现时算起），以及 {tag} 里有多少块板子描述了它。",
        "col_soc_dt": "进入 SoC 设备树", "col_driver": "驱动匹配", "col_boards_desc": "描述了它的板子",
        "col_first_board": "最早的板子", "not_yet": "还没有", "or_earlier": "{tag} 或更早", "show_nodes": "显示每个值来自哪个设备树节点", "see_method": "“自”怎么判定（方法说明）",
        "since_scan_note": "功能是从 {first} 开始逐个版本扫描的（之前的版本没扫），所以“{first} 或更早”是说那时已经描述了，实际可能更早。板子本身的设备树文件查了所有版本的历史，所以知道它从 {board} 起就在主线里。", "board_level": "板级",
        "matrix_cells_note": "格子里是这块板子的这个功能从哪个版本开始已描述；部分和未启用指 {tag} 的状态。",
        "soc_note": "这个 SoC 的所有板子在主线 {tag} 的状态。已描述指设备树启用了这个功能且有驱动匹配，不代表能用。",
        "on_this_page": "本页内容", "toggle_jump": "本页内容",
        "about_title": "判定方法",
        "m_since": "进入主线的版本", "m_since_body": [
            "板子从第一个在 arch/arm64/boot/dts/<厂商> 目录里有它的 .dts 文件的版本开始算进入主线。v4.0 到功能扫描起点之间的每个版本，通过 GitHub API 各列一次并存下来；功能扫描本身从 {first} 开始。",
            "按文件名算。文件改过名的板子从改名那个版本算起（rk3399-rock-pi-4.dts 在 v5.10 改名为 rk3399-rock-pi-4a.dts）。",
            "功能的“从哪个版本开始”是它一直保持已描述的第一个扫描版本。扫描从 {first} 开始，所以那里的 {first} 意思是 {first} 或更早，页面上就是这样写的。",
        ],
        "m_denom": "数字的分母", "m_denom_body": "每个 SoC 有自己的功能表，所以板子的已描述数是相对它那个 SoC 的功能数，不是统一的总数：一个 SoC 上的 12/12 和另一个上的 13/17 不能按数字直接比。板子列表按比例排序。板级功能（RTC、USB-C 供电协商）只在板子有那个部件时才计入。",
        "m_col_soc": "SoC", "m_col_feats": "判定的功能数", "m_col_board_level": "其中板级",
        "m_pair": "Armbian 怎么和主线配对", "m_pair_body": [
            "每个 Armbian 板子文件按下面第一条成立的规则配上主线设备树，全部来自 Armbian 和 U-Boot 自己的数据：",
        ],
        "m_tiers": [
            ("1", "Armbian 的 BOOT_FDT_FILE 就是同名的主线设备树。"),
            ("1s", "同上，去掉启动介质后缀之后（rock-4d-spi 就是 rock-4d）。"),
            ("1p", "同一块板子在同系列另一个 SoC 名下（rk3588s-radxa-e52c 就是 rk3582-radxa-e52c），只有一个对得上时。"),
            ("u", "板子文件没指定设备树，所以启动用的是 U-Boot 默认的那个：它的 BOOTCONFIG 在主线 U-Boot 里指定了这个设备树，并且明显就是这块板子（型号代码相同；Armbian 常借用相近板子的 U-Boot）。"),
            ("ua", "同上，但这个 defconfig 是 Armbian 自己的：由 Armbian 的某个 U-Boot 补丁加入，补丁里写明了设备树。"),
            ("c", "板子的产品名是同一厂商、同一 SoC 的主线型号的开头：一个 Armbian 文件可以对应几个设备树（Orange Pi 3B 的 v1.1 和 v2.1；NanoPi R6S 和 R6C）。有完全同名的就只取那个。"),
            ("m", "一个镜像对应一家厂商的整条产品线：板子文件没指定设备树，产品名本身就是厂商的 compatible 前缀（Raspberry Pi：raspberrypi），于是对应这家厂商在该目录下的所有设备树；内核包里带了同名 dtb 的才做对比。"),
            ("2", "名字明显就是某一个设备树：SoC 相同、型号代码相同、并且远高于第二名。"),
            ("override", "overrides.yaml，用于数据说明不了的事实（同一块板子用两个名字卖）。"),
        ],
        "m_pair_counts": "按规则配上的 Armbian 板子：{counts}。没配上的 {n} 块在“只在 Armbian”里各有一页，写了原因：Armbian 用自己的设备树、主线里没有；启动用的是主线某个设备树但名字不同（不靠猜来配对）；或者没有指定设备树。出现在主线板子页上的板子，不会同时出现在那里。",
        "m_terms": "主线与 Armbian 表里的词", "m_terms_rows": [
            ("部分", "功能自己的节点在并且启用了，但它需要的某个节点没启用、没有或没有驱动。原因可以点开。"),
            ("无节点", "基于主线的 Armbian 设备树（edge、current）缺少主线在它所基于的版本里有的节点：真实的缺口。原因写出缺的节点和它在主线里的路径。"),
            ("无法对比", "vendor 内核的设备树在主线放这个功能节点的地方什么也没有。vendor 设备树写法不同，所以说明不了有没有；原因写出该去找的节点。"),
            ("标记的格子", "和主线不同：edge 和 current 对照它们所基于的主线版本，vendor 对照最新主线。"),
        ],
        "m_patches": "补丁状态从哪来", "m_patches_body": [
            "补丁来自 Armbian（armbian/build 的 patch/kernel/archive/<系列>-<版本>）和 OpenWrt（target/linux/<目标>/patches-<内核版本>），读的是那次构建时各自仓库的提交，每个补丁都链接到那个提交里的文件。设备树补丁归到改了其设备树文件的板子；驱动补丁归到主线设备树里启用了这个驱动所匹配节点的板子，而且只算这块板子所属 Armbian 系列的内核。",
            "在不在主线、在不在 linux-next，看 kernel.org 的 git：把补丁反向套用到最新发布版和最新 linux-next 标签的文件上，能套上说明改动已经在了。再逐个版本往回套，连续能套上的最老那个版本，就是它合入的版本。不需要历史记录，这里也不判断补丁会不会被合并。",
            "在不在邮件列表上，看 patchwork.kernel.org 的 REST API：先按 patchwork 自己对改动内容算的哈希找（标题改了也认得出），找不到再按标题；驱动补丁在内核 MAINTAINERS 为这些文件指定的邮件列表对应的项目里找，厂商的项目放最后。状态、版本、日期都是 patchwork 给的；会找到这个系列的最新版本，先显示它。lore 链接是用 patchwork 给的 Message-ID 拼出来的：构建不抓取 lore 的页面。",
            "构建每天跑两次。patchwork 的回答保存一周再重新查；合入版本永久保存，因为发布版不会再变。"],
        "m_patch_states": [
            ["已合入主线 vX 起", "改动在这个版本以及之后的每个版本里；链接到那个版本时这个文件的提交历史。"],
            ["已合入 linux-next（next-YYYYMMDD）", "在最新的 linux-next 标签里，还没进发布版。"],
            ["……有它新加的文件，内容不同", "补丁新加的文件在那棵树里有了，但内容不同：换了个方式合入，或者改写过。"],
            ["在邮件列表上：vN，patchwork 状态，最后活动", "在 patchwork 上，显示这个系列的最新版本；下面一行说明这里带的这份和它有什么不同（哪些版本内容相同，或者只是标题相同）。半年没动静的只写到月份。"],
            ["只在 Armbian 里（或 OpenWrt 里）", "上面几种都没找到。"]],
        "m_accuracy": "怎么检查", "m_accuracy_body": [
            "单元测试覆盖判定规则、配对规则（包括以前出过错的情况：借用相近板子的 U-Boot、不同厂商的同名板子）、内核镜像的读取和缓存。",
            "每份缓存都记录生成它的代码的指纹，代码一变就重新提取。每周一次从零重新提取全部数据并和缓存对比，有差异就在运行记录里报警告。",
            "KernelCI 在实验室里实际启动的板子（ROCK 5B、ROCK 4D、ROCK 3A、ROCK Pi 4B、Pine64+ 等几块），概要里会写最近 30 天的启动次数：这是本站唯一能说明板子真能跑起来的数据。来自 KernelCI 的 dashboard，按 .dts 文件名配对。",
            "没有人工抽检得出的准确率数字。每个板子页都链接了判定所依据的设备树，任何一个格子都可以对照它检查；发现错误请用报告链接。",
        ],
        "rules": "判定规则", "sources": "数据来源", "data": "数据",
        "rules_body": [
            "每块板子的设备树按内核的方式编译（cc -E 和 dtc），每个正式版本都编译一次，再从 DTB 读回。一份手写的映射表按 SoC 列出每个功能由哪些设备树节点组成。",
            "已描述：功能自己的节点已启用，它需要的每个节点都已启用，并且每个节点都有内核里的驱动匹配（drivers/ 或 sound/ 下 of_device_id 表里的 compatible 字符串）。",
            "Armbian 的内核用同样的规则，判断的是每个内核包自带的设备树；驱动要这个包真的编了才算：它的 modules.alias 或 modules.builtin.modinfo 里列了这个 compatible，或者内核镜像里有这个 compatible 字符串（编进内核的驱动，匹配表就在镜像里）。vendor 6.1 这类老内核很少把编进内核的驱动列出来，所以要靠查镜像。极少数情况下，内核只是用这个字符串去查找节点，也会被算进去。",
            "部分：功能自己的节点已启用，但它需要的某个节点没启用或没有驱动。",
            "未启用：SoC 有这个节点，但这块板子没启用。空白：那个版本里没有这个节点。",
            "需要固件和需要用户态只是提示：这些功能还需要内核以外的文件或库。",
            "这里不说功能能不能用，只说主线描述了什么。",
        ],
        "src_kernel": "主线内核", "src_kernel_v": "torvalds/linux 正式版本 {first} 到 {last}",
        "src_armbian": "Armbian 板子", "src_armbian_v": "armbian/build {v}，用 Armbian 自己的 board-inventory.py 读取",
        "src_apt": "Armbian 内核", "src_apt_v": "{v}：每个分支最新的 linux-image 包",
        "generated": "生成时间", "json": "机器可读", "json_v": "boards.json（格式版本 {s}）",
        "report": "报告错误结果",
    },
}

SOC_NAMES = {"rk3576": "RK3576", "rk3588": "RK3588 / RK3588S / RK3582"}

# Who made it and where else they are, as on gahingwoo.com.
OWNER = {
    "name": "Ga Hing Woo (Jiaxing Hu)",
    "email": "gahing@gahingwoo.com",
    "home": "https://gahingwoo.com",
    "elsewhere": [
        ("Blog", "https://blog.gahingwoo.com"),
        ("UEFI firmware", "https://uefi.gahingwoo.com"),
        ("GitHub", "https://github.com/gahingwoo"),
        ("LinkedIn", "https://www.linkedin.com/in/ga-hing-woo-906aa7423/"),
        ("ORCID", "https://orcid.org/0009-0002-0840-8951"),
    ],
}
REPO = "https://github.com/gahingwoo/sbc-mainline-status"
SOCC_REPO = "https://github.com/gahingwoo/SoC-Consistency"

ICON_MOON = '<svg class="pf-v6-svg icon-moon" viewBox="0 0 20 20" fill="currentColor" aria-hidden="true" role="img" width="1em" height="1em"><path d="M10.6 2a8 8 0 1 0 7.4 11 6.6 6.6 0 0 1-7.4-11Z"/></svg>'
ICON_SUN = '<svg class="pf-v6-svg icon-sun" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true" role="img" width="1em" height="1em"><circle cx="10" cy="10" r="3.6"/><path d="M10 1.5v2.2M10 16.3v2.2M1.5 10h2.2M16.3 10h2.2M4 4l1.6 1.6M14.4 14.4 16 16M4 16l1.6-1.6M14.4 5.6 16 4"/></svg>'
# Font Awesome's rss (the glyph PatternFly's react-icons ships as RssIcon)
ICON_RSS = ('<svg class="pf-v6-svg" fill="currentColor" viewBox="0 0 448 512" aria-hidden="true" role="img" width="1em" height="1em">'
            '<path d="M128.081 415.959c0 35.369-28.672 64.041-64.041 64.041S0 451.328 0 415.959s28.672-64.041 64.041-64.041 64.04 28.673 64.04 64.041zm175.66 47.25c-8.354-154.6-132.185-278.587-286.95-286.95C7.656 175.765 0 183.105 0 192.253v48.069c0 8.415 6.49 15.472 14.887 16.018 111.832 7.284 201.473 96.702 208.772 208.772.547 8.397 7.604 14.887 16.018 14.887h48.069c9.149.001 16.489-7.655 15.995-16.79zm144.249.288C439.596 229.677 251.465 40.445 16.503 32.01 7.473 31.686 0 38.981 0 48.016v48.068c0 8.625 6.835 15.645 15.453 15.999 191.179 7.839 344.627 161.316 352.465 352.465.353 8.618 7.373 15.453 15.999 15.453h48.068c9.034-.001 16.329-7.474 16.005-16.504z"/></svg>')
ICON_SEARCH = '<svg class="pf-v6-svg" fill="currentColor" viewBox="0 0 512 512" aria-hidden="true" role="img" width="1em" height="1em"><path d="M505 442.7L405.3 343c-4.5-4.5-10.6-7-17-7H372c27.6-35.3 44-79.7 44-128C416 93.1 322.9 0 208 0S0 93.1 0 208s93.1 208 208 208c48.3 0 92.7-16.4 128-44v16.3c0 6.4 2.5 12.5 7 17l99.7 99.7c9.4 9.4 24.6 9.4 33.9 0l28.3-28.3c9.4-9.4 9.4-24.6.1-34zM208 336c-70.7 0-128-57.2-128-128 0-70.7 57.2-128 128-128 70.7 0 128 57.2 128 128 0 70.7-57.2 128-128 128z"/></svg>'
ICON_HAMBURGER = '<svg viewBox="0 0 10 10" class="pf-v6-c-button--hamburger-icon pf-v6-svg" width="1em" height="1em"><path class="pf-v6-c-button--hamburger-icon--top" d="M1,1 L9,1"/><path class="pf-v6-c-button--hamburger-icon--middle" d="M1,5 L9,5"/><path class="pf-v6-c-button--hamburger-icon--arrow" d="M1,5 L1,5 L1,5"/><path class="pf-v6-c-button--hamburger-icon--bottom" d="M9,9 L1,9"/></svg>'
ICON_ANGLE = '<svg class="pf-v6-svg" viewBox="0 0 320 512" fill="currentColor" aria-hidden="true" role="img" width="1em" height="1em"><path d="M143 352.3L7 216.3c-9.4-9.4-9.4-24.6 0-33.9l22.6-22.6c9.4-9.4 24.6-9.4 33.9 0l96.4 96.4 96.4-96.4c9.4-9.4 24.6-9.4 33.9 0l22.6 22.6c9.4 9.4 9.4 24.6 0 33.9l-136 136c-9.2 9.4-24.4 9.4-33.8 0z"/></svg>'


ICON_CLOSE = '<svg class="pf-v6-svg" viewBox="0 0 352 512" fill="currentColor" aria-hidden="true" role="img" width="1em" height="1em"><path d="M242.72 256l100.07-100.07c12.28-12.28 12.28-32.19 0-44.48l-22.24-22.24c-12.28-12.28-32.19-12.28-44.48 0L176 189.28 75.93 89.21c-12.28-12.28-32.19-12.28-44.48 0L9.21 111.45c-12.28 12.28-12.28 32.19 0 44.48L109.28 256 9.21 356.07c-12.28 12.28-12.28 32.19 0 44.48l22.24 22.24c12.28 12.28 32.2 12.28 44.48 0L176 322.72l100.07 100.07c12.28 12.28 32.2 12.28 44.48 0l22.24-22.24c12.28-12.28 12.28-32.19 0-44.48L242.72 256z"/></svg>'
ICON_UP = '<svg class="pf-v6-svg" viewBox="0 0 20 20" fill="currentColor" aria-hidden="true" role="img" width="1em" height="1em"><path d="M1.29 14.71a.996.996 0 0 0 1.41 0L10 7.42l7.3 7.29a.987.987 0 0 0 1.41.02.987.987 0 0 0 .02-1.41l-.02-.02-7.65-7.65A1.49 1.49 0 0 0 10 5.21c-.38 0-.77.15-1.06.44L1.29 13.3a.996.996 0 0 0 0 1.41Z"/></svg>'
# The credit wordmark from gahingwoo.com's About dialog.
CREDIT_BADGE = ('<svg class="credit-badge" viewBox="14 0 346 110" role="img" aria-label="Engineered by gahingwoo">'
                '<g class="credit-badge__mark" transform="translate(14,19) scale(0.257143)">'
                '<rect x="0" y="0" width="350" height="70"/><rect x="70" y="70" width="70" height="70"/>'
                '<rect x="210" y="70" width="70" height="70"/><rect x="0" y="210" width="350" height="70"/></g>'
                '<text class="credit-badge__label" x="124" y="48">Engineered by</text>'
                '<text class="credit-badge__name" x="123" y="88">gahingwoo</text></svg>')


MAILTO_RE = re.compile(r'(<a\b[^>]*\bhref="mailto:[^"]*"[^>]*>.*?</a>)', re.S)


def email_off(page: str) -> str:
    """The site is served through Cloudflare, whose Email Obfuscation rewrites
    every mailto: link to /cdn-cgi/l/email-protection and injects a decoding
    script: the address then reads "[email protected]" until script runs, the
    link breaks without it, and the envelope glyph (matched on href^=mailto:)
    is lost. Cloudflare leaves anything between these comments alone, and
    injects nothing when a page has nothing left to rewrite."""
    return MAILTO_RE.sub(r"<!--email_off-->\1<!--/email_off-->", page)


INLINE_SCRIPT = re.compile(r"<script>(.*?)</script>", re.S)


def content_policy(page: str) -> str:
    """Give a page a Content-Security-Policy that keeps it, and the worker it
    starts, to this site: what a reader opens there cannot leave. GitHub Pages
    sends no headers of ours, so it is a meta element, before anything it
    governs; the page's inline scripts are let through by their hashes."""
    hashes = " ".join("'sha256-" + base64.b64encode(hashlib.sha256(x.encode()).digest()).decode() + "'"
                      for x in INLINE_SCRIPT.findall(page))
    policy = (f"default-src 'none'; script-src 'self' 'wasm-unsafe-eval' {hashes}; worker-src blob:; connect-src 'self'; "
              "style-src 'self'; img-src 'self' data:; font-src 'self'; form-action 'none'; base-uri 'none'")
    return page.replace('<meta charset="utf-8">\n',
                        f'<meta charset="utf-8">\n<meta http-equiv="Content-Security-Policy" content="{policy}">\n', 1)


# Icons from @patternfly/react-icons 6 (sbcml/icons.json). The three sort
# indicators (arrows-alt-v, long-arrow-alt-up, long-arrow-alt-down) all sit in
# each sortable header; CSS shows the one that matches its aria-sort.
_SORT = json.loads((Path(__file__).parent / "icons.json").read_text())
ICON_GITHUB = _SORT["github"]
ICON_GLOBE = _SORT["globe"]
ICON_CHECK = _SORT["check"]
# Each language named in itself, as Cockpit's display language dialog does.
LANG_NAMES = {"en": "English", "zh": "简体中文"}
# Where the site is published: link previews, canonical links and the sitemap
# need absolute addresses.
SITE_URL = "https://sbc-mainline.gahingwoo.com/"
OG_CARD = ("assets/og-card.png", 1200, 630)
# PatternFly 6 expandable nav: a down chevron, turned -180deg when open.
ICON_NAV_TOGGLE = _SORT["angle-down"]
def split_words(name: str) -> str:
    """LubanCat as "Luban Cat", TaishanPi as "Taishan Pi", so a search for
    cat or pi finds them at the start of a word."""
    return re.sub(r"([a-z])([A-Z])", r"\1 \2", name)


VENDOR_NAMES = {"rockchip": "Rockchip", "allwinner": "Allwinner", "amlogic": "Amlogic", "broadcom": "Broadcom", "mediatek": "MediaTek", "ti": "Texas Instruments", "freescale": "NXP", "cix": "CIX", "qcom": "Qualcomm", "nvidia": "NVIDIA"}


# SoCs that people know by another name than the source's
KNOWN_AS = {
    "imx8mm": "i.MX 8M Mini", "imx8mn": "i.MX 8M Nano", "imx8mp": "i.MX 8M Plus", "imx8mq": "i.MX 8M Quad",
    "imx8ulp": "i.MX 8ULP", "imx8dxl": "i.MX 8DXL", "imx8dx": "i.MX 8DX", "imx8dxp": "i.MX 8DXP", "imx8qxp": "i.MX 8QXP", "imx8qm": "i.MX 8QM",
    "imx8qp": "i.MX 8QP", "imx91": "i.MX 91", "imx93": "i.MX 93", "imx94": "i.MX 94", "imx95": "i.MX 95", "imx952": "i.MX 952",
    "bcm2837": "BCM2837 (Raspberry Pi 3)", "bcm2711": "BCM2711 (Raspberry Pi 4)", "bcm2712": "BCM2712 (Raspberry Pi 5)",
    "tegra210": "Tegra210 (Jetson Nano, TX1)", "tegra186": "Tegra186 (Jetson TX2)", "tegra194": "Tegra194 (Jetson Xavier)",
    "tegra234": "Tegra234 (Jetson Orin)", "tegra264": "Tegra264 (Jetson Thor)",
    "mt7981b": "MT7981B (Filogic 820)", "mt7986a": "MT7986A (Filogic 830)", "mt7986b": "MT7986B (Filogic 830)", "mt7988a": "MT7988A (Filogic 880)",
    "mt8365": "MT8365 (Genio 350)", "mt8188": "MT8188 (Genio 510, 700)", "mt8195": "MT8195 (Genio 1200)",
    "gxbb": "S905 (GXBB)", "g12a": "S905X2 (G12A)", "sm1": "S905X3 (SM1)", "j721e": "TDA4VM (J721E)", "j721s2": "AM68 (J721S2)", "j722s": "AM67 (J722S)",
    "j784s4": "AM69 (J784S4)", "sky1": "Sky1"}


# What a reader asks for, mapped to the feature ids of every SoC map. A board
# matches a need when any of the ids is described on it.
FINDER_NEEDS = [
    ("display", "Display output", "显示输出", ["hdmi", "hdmi1", "dp", "edp", "dsi"]),
    ("hdmi_audio", "HDMI audio", "HDMI 音频", ["hdmi_audio"]),
    ("gpu", "GPU", "GPU", ["gpu"]),
    ("vdec", "Video decode", "视频解码", ["vdec"]),
    ("venc", "Video encode", "视频编码", ["venc"]),
    ("npu", "NPU", "NPU", ["npu"]),
    ("camera", "Camera (MIPI CSI)", "摄像头 (MIPI CSI)", ["camera"]),
    ("ethernet", "Ethernet (SoC GMAC)", "以太网 (SoC GMAC)", ["ethernet"]),
    ("pcie", "PCIe", "PCIe", ["pcie", "pcie2", "pcie3"]),
    ("sata", "SATA", "SATA", ["sata"]),
    ("usb3", "USB 3", "USB 3", ["usb3"]),
    ("emmc", "eMMC", "eMMC", ["emmc"]),
    ("sd", "SD card", "SD 卡", ["sd", "sd_sdio", "sd_emmc", "mmc"]),
    # by bus, not by what is on it: Wi-Fi may sit on USB or PCIe instead
    ("wifi", "SDIO", "SDIO", ["sdio_wifi"]),
    ("spi_flash", "SPI flash", "SPI Flash", ["spi_flash"]),
    ("usbc_pd", "USB-C power delivery", "USB-C 供电协商", ["usbc_pd"]),
    ("rtc", "RTC", "RTC", ["rtc"]),
]


# Armbian's photo cache has gone down whole (502 on every path, 2026-12-03):
# the same photo from the repository it is made from, full size, and if that
# fails too the photo is left out rather than shown broken
MAINLINE_GIT = "https://git.kernel.org/pub/scm/linux/kernel/git/torvalds/linux.git"
NEXT_GIT = "https://git.kernel.org/pub/scm/linux/kernel/git/next/linux-next.git"
ARMBIAN_BLOB = "https://github.com/armbian/build/blob/{rev}/patch/kernel/{path}"
OPENWRT_BLOB = "https://github.com/openwrt/openwrt/blob/{rev}/target/linux/{path}"
PHOTO_SOURCE = "https://raw.githubusercontent.com/armbian/armbian.github.io/main/board-images/{name}"
PHOTO_ONERROR = ("if(this.dataset.alt){this.src=this.dataset.alt;this.dataset.alt=''}"
                 "else{this.closest('figure').remove()}")


def photo_alt(url: str) -> str:
    return PHOTO_SOURCE.format(name=url.rsplit("/", 1)[-1])


# Allwinner's and Amlogic's names do not sort by age: newest first by year.
AW_YEAR = {"a523": 2023, "h616": 2020, "a100": 2020, "h6": 2017, "h5": 2016, "a64": 2015,
           "a9": 2025, "s7d": 2025, "s7": 2025, "s6": 2025, "a5": 2024, "a4": 2024, "c3": 2023, "t7": 2022, "s4": 2022,
           "a1": 2020, "sm1": 2019, "g12b": 2019, "g12a": 2018, "axg": 2017, "gxm": 2016, "gxlx": 2016, "gxl": 2016, "gxbb": 2015,
           "bcm2712": 2023, "bcm2711": 2019, "bcm2837": 2016,
           # MediaTek: for order only, newest first (not shown)
           "mt7988a": 2023, "mt8390": 2023, "mt8370": 2023, "mt8395": 2022, "mt7981b": 2022, "mt8188": 2022,
           "mt7986a": 2021, "mt7986b": 2021, "mt8195": 2021, "mt8186": 2021, "mt8192": 2020, "mt8365": 2020,
           "mt6779": 2019, "mt8183": 2018, "mt8516": 2018, "mt8167": 2018, "mt7622": 2017, "mt6797": 2016,
           "mt6795": 2015, "mt8173": 2015,
           # TI K3: for order only (not shown)
           "am62l3": 2025, "am62d2": 2025, "am67a": 2024, "j722s": 2024, "j742s2": 2024, "am62p5": 2023, "am62a7": 2023,
           "am69": 2023, "j784s4": 2023, "am68": 2022, "j721s2": 2022, "am625": 2022, "am62": 2022, "am6254atl": 2022,
           "am642": 2021, "j7200": 2020, "j721e": 2020, "am654": 2018, "am6548": 2018, "am6528": 2018,
           # NXP: for order only (not shown)
           "imx952": 2025, "imx94": 2025, "imx95": 2023, "imx91": 2023, "imx93": 2022, "imx8ulp": 2021, "s32n79": 2025,
           "s32g3": 2022, "s32g2": 2020, "imx8mp": 2020, "imx8dxl": 2020, "imx8mn": 2019, "imx8mm": 2019, "ls1028a": 2019,
           "lx2160a": 2019, "imx8qxp": 2018, "imx8dxp": 2018, "imx8dx": 2018, "imx8qm": 2017, "imx8qp": 2017, "imx8mq": 2017,
           "ls1088a": 2017, "ls2088a": 2016, "ls2081a": 2016, "ls1046a": 2016, "ls1012a": 2016, "ls1043a": 2015, "ls2080a": 2015, "sky1": 2024,
           "tegra264": 2025, "tegra234": 2022, "tegra194": 2018, "tegra186": 2017, "tegra210": 2015, "tegra132": 2014}


def _text_w(text: str) -> int:
    """Width of text in 11px Verdana, near enough for a badge (shields.io's
    widths, rounded): narrow letters, wide ones, the rest."""
    narrow, wide = set("fijlrtI.,:;!|()[]/ 1"), set("mwMW@%")
    return int(sum(4 if c in narrow else 10 if c in wide else 7 for c in text)) + 10


# controller kinds spec.py tells apart (derive.classify); a feature of another
# kind (rtc, thermal) is never said to be missing from a tree
KIND_NAMES = {"hdmi", "hdmi_rx", "dp", "dsi", "gpu", "npu", "vdec", "venc", "camera", "ethernet", "pcie", "sata",
              "usb3", "usb2", "usb_otg", "mmc", "ufs", "adc", "rng", "thermal"}


def badge_svg(label: str, value: str, title: str) -> str:
    """A flat badge, two halves: grey label, brand-blue value."""
    lw, vw = _text_w(label), _text_w(value)
    w = lw + vw
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="20" role="img" aria-label="{e(title)}">'
            f'<title>{e(title)}</title>'
            f'<clipPath id="r"><rect width="{w}" height="20" rx="3" fill="#fff"/></clipPath><g clip-path="url(#r)">'
            f'<rect width="{lw}" height="20" fill="#555"/><rect x="{lw}" width="{vw}" height="20" fill="#0066cc"/></g>'
            f'<g fill="#fff" text-anchor="middle" font-family="Verdana,DejaVu Sans,sans-serif" font-size="11">'
            f'<text x="{lw / 2:.1f}" y="14">{e(label)}</text><text x="{lw + vw / 2:.1f}" y="14">{e(value)}</text></g></svg>')


def soc_order(soc: str) -> tuple:
    """Newest first within a vendor: RK3588, RK3576, ... PX30; A523, H616, ... A64."""
    if soc in AW_YEAR:
        return (-AW_YEAR[soc], soc)
    n = int(re.sub(r"\D", "", soc) or 0)
    if soc.startswith("px"):
        n = 3326  # PX30 / RK3326 generation
    return (-n, soc)
# Status icons beside the words on a board page (never colour alone).
LEVEL_ICON = {"described": _SORT["check-circle"], "partial": _SORT["exclamation-triangle"],
              "disabled": _SORT["minus-circle"]}
SORT_INDICATOR = (
    _SORT["arrows-alt-v"].replace('class="pf-v6-svg"', 'class="pf-v6-svg sort-none"', 1)
    + _SORT["long-arrow-alt-up"].replace('class="pf-v6-svg"', 'class="pf-v6-svg sort-asc"', 1)
    + _SORT["long-arrow-alt-down"].replace('class="pf-v6-svg"', 'class="pf-v6-svg sort-desc"', 1))


def node_src(nodes) -> str:
    """The device tree nodes a value comes from, shown when the card's
    switch is on (nodes_switch)."""
    nodes = [n for n in nodes if n]
    return f'<span class="node-src">{"<br>".join(e(n) for n in nodes)}</span>' if nodes else ""


def _feature_rank(fid: str) -> int:
    """Where a feature row goes: the derived maps' order (HDMI, DisplayPort,
    ... RNG), a split row (hdmi1, pcie3) beside its kind."""
    from .derive import ORDER, _kind_of
    k = fid if fid in ORDER else (_kind_of(fid) or fid)
    return ORDER.index(k) if k in ORDER else len(ORDER)


def _vkey(v: str | None) -> int:
    """v6.13 / 7.3.6 / 6.18-rc6 -> a sortable integer; None -> -1."""
    if not v:
        return -1
    nums = [int(x) for x in re.findall(r"\d+", v.lstrip("v").split("-")[0])][:3] + [0, 0, 0]
    return nums[0] * 1_000_000 + nums[1] * 1_000 + nums[2]


def e(s) -> str:
    """Escape for text and attribute values, quotes included."""
    return html.escape("" if s is None else str(s), quote=True)


BRANCH_ORDER = ["edge", "current", "vendor", "vendor-edge", "vendor-rt", "legacy"]


def branch_key(b: str) -> tuple:
    return (BRANCH_ORDER.index(b) if b in BRANCH_ORDER else len(BRANCH_ORDER), b)


def branch_list(branches: dict[str, str]) -> str:
    """'edge 7.3, current 6.18, vendor 6.1' in a fixed order."""
    return ", ".join(f"{b} {v}".strip() for b, v in sorted(branches.items(), key=lambda kv: branch_key(kv[0])))


SUPPORT_ZH = {"standard": "标准", "community": "社区", "work in progress": "开发中",
              "end of support": "停止支持", "tv box": "电视盒", "unknown": "未知"}


def support(level: str, lang: str) -> str:
    return SUPPORT_ZH.get(level, level) if lang == "zh" else level


def fname(f: dict, lang: str) -> str:
    return f.get("name_zh", f["name"]) if lang == "zh" else f["name"]


class Site:
    def __init__(self, data: dict, out: Path, web: Path, report_url: str | None = None):
        self.d, self.out, self.web = data, out, web
        self.root_data = web.parent / "data"
        # makers' own Chinese names, each from their own page (zh-names.yaml)
        self.zh_names = zh_hand(web.parent / "zh-names.yaml")
        self.zh_vendor = {x["vendor"]: x["zh"] for x in self.zh_names if x.get("vendor")}
        self.report_url = report_url
        self.tag = data["sources"]["latest_tag"]
        self.assets = {}
        # Armbian's driver patches per board, kept apart from boards.json
        try:
            self.dp = json.loads((self.root_data / "driver-patches.json").read_text())
        except (OSError, ValueError):
            self.dp = {}
        # what socc finds in mainline's trees (socc.py); None: not run yet
        self.socc = socc.load(web.parent)
        # conflicts and pads (soccmore.py), of the same socc and release only
        m = soccmore.load(web.parent) if self.socc else None
        self.more = m if m and (m["tag"], m["socc"]) == (self.socc["tag"], self.socc["socc"]) else None
        # whether there is a check page (webcheck.py)
        self.work = web.parent / "work"
        self.chk = self.socc is not None and webcheck.load(web.parent, self.work, self.socc)

    def soc_vendor(self, soc: str) -> str:
        for b in self.d["boards"]:
            if b["soc_family"] == soc:
                maker = next((c.split(",")[0] for c in reversed(b["compatible"]) if "," in c), "other")
                return {"brcm": "broadcom", "fsl": "freescale", "nxp": "freescale"}.get(maker, maker)
        return "other"

    def socs(self) -> list[str]:
        """SoCs with at least one board: one with none (the generic map when
        every board has its own SoC's) gets no page and no link."""
        have = {b["soc_family"] for b in self.d["boards"]}
        return [s for s in self.d["features"] if s in have]

    def vendors(self) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {}
        for soc in self.socs():
            out.setdefault(self.soc_vendor(soc), []).append(soc)
        return {v: sorted(socs, key=soc_order) for v, socs in sorted(out.items())}

    def home_lead(self, lang: str) -> str:
        """The site's description, naming every chip maker it has boards of."""
        names = sorted(VENDOR_NAMES.get(v, v.title()) for v in self.vendors())
        joined = "、".join(names) if lang == "zh" else ", ".join(names[:-1]) + " and " + names[-1]
        return T[lang]["home_lead"].format(vendors=joined)

    def soc_name(self, soc: str) -> str:
        return self.d.get("socs", {}).get(soc) or SOC_NAMES.get(soc, soc.upper())

    def chip(self, soc: str) -> str:
        """One chip's name as its family's title writes it (imx8mp -> i.MX8MP),
        else in capitals."""
        if not hasattr(self, "_chips"):
            self._chips = {re.sub(r"[^a-z0-9]", "", p.lower()): p.strip()
                           for title in self.d.get("socs", {}).values() for p in title.split("/")}
        return self._chips.get(re.sub(r"[^a-z0-9]", "", soc.lower()), soc.upper())

    def date(self, lang: str) -> str:
        y, m, d = (int(x) for x in self.d["generated"][:10].split("-"))
        if lang == "zh":
            return f"{y} 年 {m} 月 {d} 日"
        months = ["January", "February", "March", "April", "May", "June", "July", "August",
                  "September", "October", "November", "December"]
        return f"{d} {months[m - 1]} {y}"

    # ---- paths -------------------------------------------------------------
    @staticmethod
    def page_path(lang: str, rel: str) -> str:
        """rel like '' / 'board/x/' / 'about/' -> output path relative to site root."""
        return ("zh/" if lang == "zh" else "") + rel

    def up(self, lang: str, rel: str) -> str:
        """Relative prefix from a page back to the site root."""
        depth = self.page_path(lang, rel).count("/")
        return "../" * depth if depth else "./"

    def href(self, lang: str, frm: str, to: str) -> str:
        return self.up(lang, frm) + self.page_path(lang, to)

    def asset(self, lang: str, rel: str, name: str) -> str:
        return f"{self.up(lang, rel)}assets/{name}?v={self.assets[name]}"

    # ---- assets ------------------------------------------------------------
    def copy_assets(self) -> None:
        dst = self.out / "assets"
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(self.web, dst, ignore=shutil.ignore_patterns("VERSION"))
        for name in ("site.css", "site.js", "patternfly/patternfly-site.css", "avatar.png", "apple-touch-icon.png"):
            self.assets[name] = hashlib.sha256((dst / name).read_bytes()).hexdigest()[:10]
        if self.chk:
            self.assets["check/page.js"] = hashlib.sha256((dst / "check/page.js").read_bytes()).hexdigest()[:10]
            both = b"".join((dst / "check" / f).read_bytes() for f in ("worker.mjs", "check.py", "more.py"))
            self.assets["check/worker.mjs"] = hashlib.sha256(both).hexdigest()[:10]
            for f in soccmore.EXAMPLES:
                self.assets[f"check/{f}"] = hashlib.sha256((dst / "check" / f).read_bytes()).hexdigest()[:10]
            more = soccmore.publish(self.work, self.more, self.socc, self.d["boards"], dst / "check")
            self.chk_index = webcheck.publish(self.work, self.socc, self.d["boards"], dst / "check", more)
        else:
            shutil.rmtree(dst / "check")
        (self.out / "data").mkdir(parents=True, exist_ok=True)

    # ---- shell -------------------------------------------------------------
    def nav(self, lang: str, rel: str) -> str:
        t = T[lang]

        def link(href, label, cur=False):
            attrs = ' pf-m-current" aria-current="page' if cur else ""
            return (f'<li class="pf-v6-c-nav__item"><a class="pf-v6-c-nav__link{attrs}" href="{e(href)}">'
                    f'<span class="pf-v6-c-nav__link-text">{e(label)}</span></a></li>')

        def section(sid, title, items):
            return (f'<section class="pf-v6-c-nav__section" aria-labelledby="nav-{sid}">'
                    f'<h2 class="pf-v6-c-nav__section-title" id="nav-{sid}">{e(title)}</h2>'
                    f'<ul class="pf-v6-c-nav__list" role="list">{"".join(items)}</ul></section>')

        site = [link(self.href(lang, rel, ""), t["boards"], rel == "" or rel.startswith("board/")),
                link(self.href(lang, rel, "armbian/"), t["armbian_only"], rel.startswith("armbian/")),
                link(self.href(lang, rel, "finder/"), t["finder"], rel == "finder/"),
                link(self.href(lang, rel, "compare/"), t["compare"], rel == "compare/"),
                *([link(self.href(lang, rel, "check/"), t["chk"], rel == "check/")] if self.chk else []),
                link(self.href(lang, rel, "releases/"), t["releases"], rel == "releases/"),
                link(self.href(lang, rel, "about/"), t["about"], rel == "about/")]
        vendors = self.vendors()
        socs = []
        for v, vsocs in vendors.items():
            vname = VENDOR_NAMES.get(v, v.title())
            items = [link(self.href(lang, rel, f"vendor/{v}/"), t["overview"], rel == f"vendor/{v}/"),
                     link(self.href(lang, rel, f"vendor/{v}/") + "#compare", t["compare_socs"])]
            items += [link(self.href(lang, rel, f"soc/{s}/"), self.soc_name(s), rel == f"soc/{s}/") for s in vsocs]
            here = rel == f"vendor/{v}/" or any(rel == f"soc/{s}/" for s in vsocs)
            # the group holding this page is open; with one vendor, it always is
            open_ = here or len(vendors) == 1
            gid = f"nav-vendor-{v}"
            socs.append(
                f'<li class="pf-v6-c-nav__item pf-m-expandable{" pf-m-expanded" if open_ else ""}">'
                f'<button class="pf-v6-c-nav__link" type="button" id="{gid}" aria-expanded="{"true" if open_ else "false"}">'
                f'<span class="pf-v6-c-nav__link-text">{e(vname)}</span>'
                f'<span class="pf-v6-c-nav__toggle"><span class="pf-v6-c-nav__toggle-icon">{ICON_NAV_TOGGLE}</span></span></button>'
                f'<section class="pf-v6-c-nav__subnav" aria-labelledby="{gid}"{"" if open_ else " hidden"}>'
                f'<ul class="pf-v6-c-nav__list" role="list">{"".join(items)}</ul></section></li>')
        elsewhere = ([link(OWNER["home"], t["author"]), link(f"mailto:{OWNER['email']}", t["contact"])]
                     + [link(u, n) for n, u in OWNER["elsewhere"]] + [link(REPO, t["source"])])
        return section("site", t["nav_site"], site) + section("socs", t["nav_socs"], socs) + section("elsewhere", t["nav_elsewhere"], elsewhere)

    def footer(self, lang: str, rel: str) -> str:
        t = T[lang]
        up = self.up(lang, rel)
        # a few links a column, as gahingwoo.com has it: the chip makers are in
        # the side navigation and on the home page, not here
        pages = [(self.href(lang, rel, r), t[k]) for k, r in
                 [("boards", ""), ("armbian_only", "armbian/"), ("finder", "finder/"), ("compare", "compare/")] + ([("chk", "check/")] if self.chk else []) + [("releases", "releases/"), ("about", "about/")]]
        data_page = (self.href(lang, rel, "use/"), t["use"])
        data = [data_page, (f"{up}data/boards.json", "boards.json"), (f"{up}data/changelog.json", t["changelog"]), (REPO, t["source"])]
        if self.report_url:
            data.append((self.report_url, t["report"]))

        def col(title, links):
            a = "".join(f'<a href="{e(h)}">{e(n)}</a>' for h, n in links)
            return (f'<div class="pf-v6-l-grid__item pf-m-6-col-on-sm pf-m-3-col-on-lg"><p class="foot-title">{e(title)}</p>'
                    f'<nav aria-label="{e(title)}">{a}</nav></div>')

        year = self.d["generated"][:4]
        page_src = f"{REPO}/blob/main/sbcml/render.py"
        return f"""      <footer class="pf-v6-c-page__main-section pf-m-limit-width site-footer">
        <div class="pf-v6-c-page__main-body">
          <div class="pf-v6-l-grid pf-m-gutter">
            {col(t['foot_pages'], pages)}
            {col(t['foot_data'], data)}
            {col(t['nav_elsewhere'], [(OWNER['home'], t['author'])] + [(u, n) for n, u in OWNER['elsewhere']])}
            <div class="pf-v6-l-grid__item pf-m-12-col-on-sm pf-m-3-col-on-lg">
              <a class="foot-brand" href="{e(OWNER['home'])}"><img class="foot-mark" src="{e(self.asset(lang, rel, 'avatar.png'))}" width="420" height="420" alt="" loading="lazy"><span class="foot-name">{e(OWNER['name'])}</span></a>
              <p class="foot-about">{e(t['foot_about'])}</p>
              <address><a href="mailto:{e(OWNER['email'])}">{e(OWNER['email'])}</a><br>{e(t['foot_write'])}</address>
            </div>
          </div>
        </div>
      </footer>
      <section class="pf-v6-c-page__main-section pf-m-limit-width pf-m-no-fill foot-legal" aria-label="{e(t['about_site'])}">
        <div class="pf-v6-c-page__main-body">
          <span>{e(t['copyright'])} &copy; {e(year)} {e(OWNER['name'])}</span>
          <span><a href="{e(page_src)}">{e(t['view_source'])}</a></span>
          <span><button class="link-button" type="button" id="about-page-open">{e(t['about_site'])}</button></span>
          <span><a href="mailto:{e(OWNER['email'])}">{e(t['contact'])}</a></span>
        </div>
      </section>
"""

    def search_box(self, lang: str, rel: str) -> str:
        """patternfly.org's masthead search, as gahingwoo.com has it: an icon
        that expands into an input, results in a menu below. The index
        (data/search-<lang>.json) is fetched the first time it is used."""
        t = T[lang]
        index = f"{self.up(lang, rel)}data/search-{lang}.json?v={self.search_ver}"
        return f"""<div class="search-slot">
      <div class="pf-v6-c-input-group pf-m-search-expandable pf-m-plain site-search" id="site-search">
        <div class="pf-v6-c-input-group__item pf-m-search-input">
          <div class="pf-v6-c-text-input-group">
            <div class="pf-v6-c-text-input-group__main pf-m-icon">
              <span class="pf-v6-c-text-input-group__text">
                <span class="pf-v6-c-text-input-group__icon">{ICON_SEARCH}</span>
                <input class="pf-v6-c-text-input-group__text-input" type="text" id="search-input" placeholder="{e(t['search_site'])}" autocomplete="off" spellcheck="false" aria-label="{e(t['search_site'])}" role="combobox" aria-expanded="false" aria-controls="search-results" aria-autocomplete="list" data-index="{e(index)}" data-terms="{e(self.up(lang, rel))}data/zh-terms.json?v={self.search_ver}" data-none="{e(t['search_none'])}" data-more="{e(t['search_more'])}">
              </span>
            </div>
          </div>
        </div>
        <div class="pf-v6-c-input-group__item pf-m-search-expand pf-m-plain">
          <button class="pf-v6-c-button pf-m-plain" type="button" id="search-open" aria-label="{e(t['search_site'])}" aria-expanded="false"><span class="pf-v6-c-button__icon">{ICON_SEARCH}</span></button>
        </div>
        <div class="pf-v6-c-input-group__item pf-m-search-action pf-m-plain">
          <button class="pf-v6-c-button pf-m-plain" type="button" id="search-close" aria-label="{e(t['search_close'])}"><span class="pf-v6-c-button__icon">{ICON_CLOSE}</span></button>
        </div>
      </div>
      <div class="pf-v6-c-menu search-results" id="search-results" hidden>
        <div class="pf-v6-c-menu__content">
          <ul class="pf-v6-c-menu__list" role="listbox" aria-label="{e(t['search_results'])}" id="search-list"></ul>
        </div>
      </div>
      </div>"""

    def search_index(self, lang: str) -> list[dict]:
        """One record per thing worth finding: t title, u link (from the site
        root), p where it is, s a line shown under it, x more words that match
        but are not shown (ids, vendor, compatible strings)."""
        t, d = T[lang], self.d
        url = lambda rel: "/" + self.page_path(lang, rel)
        out = [{"t": t[k], "u": url(r), "p": t["search_page"], "x": "socc dts dtb dtsi device tree 设备树 检查" if k == "chk" else ""} for k, r in
               [("boards", ""), ("armbian_only", "armbian/"), ("finder", "finder/"), ("compare", "compare/")] + ([("chk", "check/")] if self.chk else []) + [("releases", "releases/"), ("about_title", "about/")]]
        for vendor, socs in self.vendors().items():
            out.append({"t": VENDOR_NAMES.get(vendor, vendor.title()), "u": url(f"vendor/{vendor}/"),
                        "p": t["search_page"], "x": " ".join(socs)})
        for soc in self.socs():
            n = sum(1 for b in d["boards"] if b["soc_family"] == soc)
            out.append({"t": self.soc_name(soc), "u": url(f"soc/{soc}/"), "p": t["search_soc"], "x": f"{soc} {n}"})
        # each need of the finder: its answer page, the need ticked
        for k, en, zh, ids in FINDER_NEEDS:
            n = sum(1 for b in d["boards"] if any((b["features"].get(i) or {}).get("level") == "described" for i in ids))
            out.append({"t": zh if lang == "zh" else en, "u": url("finder/") + f"#kernel=mainline&armbian=any&step=result&need={k}",
                        "p": t["finder"], "s": t["search_feature"].format(n=n),
                        "x": f"{k.replace('_', ' ')} {en if lang == 'zh' else zh} {' '.join(i.replace('_', ' ') for i in ids)}"})
        for r in d.get("releases", []):
            out.append({"t": r["tag"], "u": url("releases/") + "#r-" + r["tag"].replace(".", "-"), "p": t["releases"], "x": ""})
        for b in d["boards"]:
            arm = [a.get("name") or a["id"] for a in b.get("armbian") or []]
            out.append({"t": b["model"] or b["id"], "u": url(f"board/{b['id']}/"), "p": f"{t['col_board']} · {self.chip(b['soc'])}",
                        "s": ("Armbian: " + ", ".join(arm)) if arm else "",
                        "x": f"{split_words(b['model'] or '')} {b['id']} {VENDOR_NAMES.get(self.soc_vendor(b['soc_family']), '')} {b.get('vendor') or ''} {' '.join(b['compatible'])} {' '.join(a['id'] + ' ' + (a.get('vendor') or '') for a in b.get('armbian') or [])}"})
        for a in d.get("armbian_only", []):
            chip = self.ao_chip(a)
            out.append({"t": self.ao_label(a), "u": url(f"armbian/{a['id']}/"), "p": t["search_armbian_only"] + (f" · {chip}" if chip else ""),
                        "x": f"{split_words(a.get('name') or '')} {a['id']} {a.get('vendor') or ''} {' '.join(a.get('compatible') or [])}", "o": 1})
        return [r for r in out if r["u"]]

    def lang_dialog(self, lang: str, rel: str) -> str:
        """Cockpit's display language dialog: a menu of languages, each in its
        own name, the current one ticked; Select goes to this page in it."""
        t = T[lang]
        items = "".join(
            f'<li class="pf-v6-c-menu__list-item" role="none"><button class="pf-v6-c-menu__item{" pf-m-selected" if code == lang else ""}" type="button" role="option"'
            f' aria-selected="{"true" if code == lang else "false"}"{" data-current" if code == lang else ""} data-href="{e(self.up(lang, rel) + self.page_path(code, rel))}" lang="{"zh-Hans" if code == "zh" else "en"}">'
            f'<span class="pf-v6-c-menu__item-main"><span class="pf-v6-c-menu__item-text">{e(name)}</span>'
            f'<span class="pf-v6-c-menu__item-select-icon">{ICON_CHECK}</span></span></button></li>'
            for code, name in LANG_NAMES.items())
        return f"""<div class="pf-v6-c-backdrop site-dialog" id="lang-dialog" hidden>
  <div class="pf-v6-l-bullseye">
  <div class="pf-v6-c-modal-box pf-m-sm" role="dialog" aria-modal="true" aria-labelledby="lang-dialog-title">
    <div class="pf-v6-c-modal-box__close"><button class="pf-v6-c-button pf-m-plain" type="button" data-dialog-close aria-label="{e(t['close'])}"><span class="pf-v6-c-button__icon">{ICON_CLOSE}</span></button></div>
    <header class="pf-v6-c-modal-box__header"><h1 class="pf-v6-c-modal-box__title" id="lang-dialog-title"><span class="pf-v6-c-modal-box__title-text">{e(t['lang_dialog'])}</span></h1></header>
    <div class="pf-v6-c-modal-box__body">
      <div class="pf-v6-c-menu pf-m-plain"><div class="pf-v6-c-menu__content"><ul class="pf-v6-c-menu__list" role="listbox" aria-labelledby="lang-dialog-title">{items}</ul></div></div>
    </div>
    <footer class="pf-v6-c-modal-box__footer">
      <button class="pf-v6-c-button pf-m-primary" type="button" id="lang-select"><span class="pf-v6-c-button__text">{e(t['select'])}</span></button>
      <button class="pf-v6-c-button pf-m-link" type="button" data-dialog-close><span class="pf-v6-c-button__text">{e(t['cancel'])}</span></button>
    </footer>
  </div>
  </div>
</div>
"""

    def about_dialog(self, lang: str, rel: str = "") -> str:
        t = T[lang]
        pf_version = (self.web / "patternfly/VERSION").read_text().split()[1]
        rows = [(t["ab_design"], e(f"PatternFly {pf_version}")), (t["ab_analytics"], e(t["ab_analytics_v"])),
                (t["ab_elsewhere"], e(t["ab_elsewhere_v"])), (t["ab_device"], e(t["ab_device_v"])),
                (t["ab_search"], e(t["ab_search_v"]) + " " + e(t["ab_search_zh"]).replace("{cedict}", '<a href="https://www.mdbg.net/chinese/dictionary?page=cc-cedict">CC-CEDICT</a>').replace("{names}", f'<a href="{e(REPO)}/blob/main/zh-names.yaml">zh-names.yaml</a>')),
                (t["ab_licence"], f'<a href="{e(REPO)}/blob/main/LICENSE">GPL-2.0</a>'),
                (t["ab_made"], f'<a href="{e(OWNER["home"])}">{e(OWNER["name"])}</a>'),
                (t["ab_source"], f'<a href="{e(REPO)}">{e(REPO.removeprefix("https://"))}</a>')]
        dl = "".join(f'<div class="pf-v6-c-description-list__group"><dt class="pf-v6-c-description-list__term"><span class="pf-v6-c-description-list__text">{e(k)}</span></dt>'
                     f'<dd class="pf-v6-c-description-list__description"><div class="pf-v6-c-description-list__text">{v}</div></dd></div>' for k, v in rows)
        return f"""<div class="pf-v6-c-backdrop about-backdrop" id="about-page" hidden>
  <div class="pf-v6-l-bullseye">
  <div class="pf-v6-c-about-modal-box" role="dialog" aria-modal="true" aria-labelledby="about-page-title">
    <div class="pf-v6-c-about-modal-box__brand">{CREDIT_BADGE}</div>
    <div class="pf-v6-c-about-modal-box__close">
      <button class="pf-v6-c-button pf-m-plain" type="button" data-dialog-close aria-label="{e(t['close_about'])}"><span class="pf-v6-c-button__icon">{ICON_CLOSE}</span></button>
    </div>
    <div class="pf-v6-c-about-modal-box__header"><h1 class="pf-v6-c-title pf-m-4xl" id="about-page-title">{e(t['about_site'])}</h1></div>
    <div class="pf-v6-c-about-modal-box__content">
      <dl class="pf-v6-c-description-list pf-m-horizontal">{dl}</dl>
      <p class="pf-v6-c-about-modal-box__strapline">{e(t['ab_strapline'])}</p>
    </div>
  </div>
  </div>
</div>
<div class="compare-tray" id="compare-tray" hidden data-href="{e(self.up(lang, rel) + self.page_path(lang, 'compare/'))}" data-text="{e(t['cl_tray'])}" data-full="{e(t['cl_full'])}" data-sep="{e(t['list_sep'])}" role="region" aria-label="{e(t['compare'])}">
  <span class="compare-tray__text" aria-live="polite"></span>
  <a class="pf-v6-c-button pf-m-primary pf-m-small" href="#"><span class="pf-v6-c-button__text">{e(t['cl_go'])}</span></a>
  <button class="pf-v6-c-button pf-m-link pf-m-small" type="button" data-compare-clear><span class="pf-v6-c-button__text">{e(t['cl_clear'])}</span></button>
</div>
<div class="pf-v6-c-back-to-top pf-m-hidden" id="back-to-top">
  <a class="pf-v6-c-button pf-m-primary" href="#main-content"><span class="pf-v6-c-button__text">{e(t['back_to_top'])}</span><span class="pf-v6-c-button__icon pf-m-end">{ICON_UP}</span></a>
</div>
"""

    def meta(self, lang: str, rel: str, title: str, description: str, image: tuple | None) -> str:
        """Search engines and link previews (Discord, Telegram, X, Slack...):
        absolute addresses, this page in each language, and a card image."""
        url = SITE_URL + self.page_path(lang, rel)
        alts = "".join(f'<link rel="alternate" hreflang="{"zh-Hans" if l == "zh" else "en"}" href="{e(SITE_URL + self.page_path(l, rel))}">\n'
                       for l in LANGS)
        alts += f'<link rel="alternate" hreflang="x-default" href="{e(SITE_URL + self.page_path("en", rel))}">\n'
        if image is None:  # the site's own card, wide
            image = (SITE_URL + OG_CARD[0], OG_CARD[1], OG_CARD[2], T[lang]["site"])
        src, w, h, alt = image
        card = "summary_large_image" if w >= 600 else "summary"
        loc = {"en": "en_US", "zh": "zh_CN"}
        return (f'<meta name="description" content="{e(description)}">\n'
                f'<link rel="canonical" href="{e(url)}">\n{alts}'
                f'<meta property="og:type" content="website">\n'
                f'<meta property="og:site_name" content="{e(T[lang]["site"])}">\n'
                f'<meta property="og:title" content="{e(title)}">\n'
                f'<meta property="og:description" content="{e(description)}">\n'
                f'<meta property="og:url" content="{e(url)}">\n'
                f'<meta property="og:locale" content="{loc[lang]}">\n'
                f'<meta property="og:locale:alternate" content="{loc["zh" if lang == "en" else "en"]}">\n'
                f'<meta property="og:image" content="{e(src)}">\n'
                f'<meta property="og:image:width" content="{w}">\n<meta property="og:image:height" content="{h}">\n'
                f'<meta property="og:image:alt" content="{e(alt)}">\n'
                f'<meta name="twitter:card" content="{card}">\n'
                f'<meta name="theme-color" content="#0066cc">')

    feed_link: tuple | None = None

    def feed_head(self) -> str:
        """A board page names its feed, so a reader finds it from the page."""
        link, self.feed_link = self.feed_link, None
        return f'\n<link rel="alternate" type="application/rss+xml" href="{e(link[0])}" title="{e(link[1])}">' if link else ""

    def shell(self, lang: str, rel: str, title: str, body: str, rail: str = "", doc: bool = True, description: str = "",
              image: tuple | None = None, script: str = "", policy: bool = False) -> str:
        """script: one more of the site's scripts, by its asset name. policy:
        let the page load from this site alone (content_policy)."""
        t = T[lang]
        other = "zh" if lang == "en" else "en"
        other_href = self.up(lang, rel) + self.page_path(other, rel)
        cls = " doc-page" if doc else ""
        cls += " with-rail" if rail else ""
        full_title = f"{title} · {t['site']}" if title != t["site"] else t["site"]
        page = f"""<!doctype html>
<html lang="{'zh-Hans' if lang == 'zh' else 'en'}" class="no-js">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(full_title)}</title>
{self.meta(lang, rel, title, description or self.home_lead(lang), image)}{self.feed_head()}
<link rel="icon" href="{e(self.asset(lang, rel, 'avatar.png'))}" type="image/png">
<link rel="apple-touch-icon" href="{e(self.asset(lang, rel, 'apple-touch-icon.png'))}">
<script>
  (function () {{
    var r = document.documentElement, saved = null;
    r.classList.remove('no-js');
    try {{ saved = localStorage.getItem('theme'); }} catch (e) {{}}
    if (saved === 'dark' || (!saved && window.matchMedia('(prefers-color-scheme: dark)').matches)) r.classList.add('pf-v6-theme-dark');
  }})();
  // Arriving from another of this site's pages, the sidebar's current-item
  // bar grows in as PatternFly's does when an item is clicked, rather than
  // fading with the rest of the page (site.css has the animation; as on
  // gahingwoo.com).
  addEventListener('pagereveal', function (e) {{
    if (!e.viewTransition) return;
    var root = document.documentElement;
    root.classList.add('nav-accent-enter');
    setTimeout(function () {{ root.classList.remove('nav-accent-enter'); }}, 1000);
  }});
</script>
<link rel="stylesheet" href="{e(self.asset(lang, rel, 'patternfly/patternfly-site.css'))}">
<link rel="stylesheet" href="{e(self.asset(lang, rel, 'site.css'))}">
</head>
<body>
<div class="pf-v6-c-page">
  <div class="pf-v6-c-skip-to-content">
    <a class="pf-v6-c-button pf-m-primary" href="#main-content"><span class="pf-v6-c-button__text">{e(t['skip'])}</span></a>
  </div>
  <header class="pf-v6-c-masthead pf-m-display-inline">
    <div class="pf-v6-c-masthead__main">
      <span class="pf-v6-c-masthead__toggle">
        <button class="pf-v6-c-button pf-m-hamburger pf-m-plain" type="button" aria-label="{e(t['menu'])}" aria-expanded="false" aria-controls="site-sidebar" id="nav-toggle">
          <span class="pf-v6-c-button__icon">{ICON_HAMBURGER}</span>
        </button>
      </span>
      <div class="pf-v6-c-masthead__brand">
        <a class="pf-v6-c-masthead__logo brand" href="{e(self.href(lang, rel, ''))}"><span class="brand-name">{e(t['site'])}</span><span class="brand-sub">gahingwoo.com</span></a>
      </div>
    </div>
    <div class="pf-v6-c-masthead__content">
      {self.search_box(lang, rel)}
      <a class="pf-v6-c-button pf-m-plain lang-button" id="lang-open" href="{e(other_href)}" aria-haspopup="dialog" aria-label="{e(t['lang_dialog'])}: {e(LANG_NAMES[lang])}"><span class="pf-v6-c-button__icon pf-m-start">{ICON_GLOBE}</span><span class="pf-v6-c-button__text">{e(LANG_NAMES[lang])}</span></a>
      <a class="pf-v6-c-button pf-m-plain" href="{e(REPO)}" aria-label="{e(t['github_repo'])}" title="{e(t['github_repo'])}"><span class="pf-v6-c-button__icon">{ICON_GITHUB}</span></a>
      <button class="pf-v6-c-button pf-m-plain theme-toggle" id="theme-toggle" type="button" aria-label="{e(t['theme'])}">
        <span class="pf-v6-c-button__icon">{ICON_MOON}{ICON_SUN}</span>
      </button>
    </div>
  </header>
  <div class="pf-v6-c-backdrop site-backdrop" id="site-backdrop" hidden></div>
  <aside class="pf-v6-c-page__sidebar" id="site-sidebar">
    <div class="pf-v6-c-page__sidebar-main">
      <div class="pf-v6-c-page__sidebar-body pf-m-page-insets">
        <nav class="pf-v6-c-nav" aria-label="{e(t['nav'])}">
{self.nav(lang, rel)}
        </nav>
      </div>
    </div>
  </aside>
  <div class="pf-v6-c-page__main-container" tabindex="-1">
    <main class="pf-v6-c-page__main{cls}" tabindex="-1" id="main-content">
      <section class="pf-v6-c-page__main-section pf-m-limit-width page-section" aria-label="{e(title)}">
        <div class="pf-v6-c-page__main-body">
{rail}          <div class="page-content">
{body}
          </div>
        </div>
      </section>
{self.footer(lang, rel)}    </main>
  </div>
</div>
{self.about_dialog(lang, rel)}{self.lang_dialog(lang, rel)}<script src="{e(self.asset(lang, rel, 'site.js'))}"></script>
{f"""<script src="{e(self.asset(lang, rel, script))}"></script>""" if script else ""}</body>
</html>
"""
        return content_policy(page) if policy else page

    def write(self, lang: str, rel: str, page: str) -> None:
        p = self.out / self.page_path(lang, rel) / "index.html"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(email_off(page))

    # ---- pieces ------------------------------------------------------------
    @staticmethod
    def head(title: str, subtitle: str = "", lead: str = "", action: str = "") -> str:
        sub = f'<span class="subtitle">{e(subtitle)}</span>' if subtitle else ""
        lead_html = f'<p class="page-lead">{e(lead)}</p>' if lead else ""
        act = f'<div class="page-action">{action}</div>' if action else ""
        return f'<div class="page-head"><h1 class="page-title">{e(title)}{sub}</h1>{lead_html}{act}</div>'

    @staticmethod
    def card(cid: str, title: str, body: str, count: str = "") -> str:
        c = f'<span class="pf-v6-c-badge pf-m-read count">{e(count)}</span>' if count else ""
        return (f'<section class="section" id="{e(cid)}" aria-labelledby="{e(cid)}-title"><div class="pf-v6-c-card">'
                f'<div class="pf-v6-c-card__title"><h2 class="pf-v6-c-card__title-text" id="{e(cid)}-title">{e(title)}{c}</h2></div>'
                f'<div class="pf-v6-c-card__body">{body}</div></div></section>')

    def cov_line(self, lang: str, b: dict) -> str:
        """Mainline covers Armbian: yes, or what it still lacks, or why it cannot be said."""
        t, c = T[lang], b.get("coverage") or {"state": "unknown"}
        names = {f["id"]: fname(f, lang) for f in self.d["features"][b["soc_family"]]}
        branches = lambda bs: t["list_sep"].join(sorted(bs, key=branch_key))
        p = "_p" if c.get("basis") == "patches" else ""  # held against Armbian's patches, not a vendor tree
        if c["state"] == "covers":
            text = f'<span class="level-text"><span class="status-icon cov-yes">{LEVEL_ICON["described"]}</span>{e(t["cov_yes" + p].format(branches=branches(c["branches"]), tag=self.tag))}</span>'
        elif c["state"] == "missing":
            items = t["list_sep"].join(t["cov_item"].format(feature=names.get(m["feature"], m["feature"]), branches=branches(m["branches"])) for m in c["missing"])
            text = e(t["cov_no" + p].format(tag=self.tag, items=items, branches=branches({x for m in c["missing"] for x in m["branches"]})))
        else:
            return e(t["cov_unknown"])
        basis = f'<span class="meta">{e(self.basis_note(t, b))}</span>' if p else ""
        scope = t["cov_scope_dp"] if self.dp.get("boards", {}).get(b["id"]) else t["cov_scope"]
        return text + basis + f'<span class="meta">{e(scope)}</span>'

    def issue_url(self, b: dict, template: str, kind: str, feature: str = "", release: str = "") -> str:
        """An issue form opened with what the page knows filled in: the board's
        page, and for one feature its name and the release."""
        page = SITE_URL + self.page_path("en", f"board/{b['id']}/")
        fields = {"template": template, "board": page,
                  "title": f"[{kind}] {b['id']}: " + (f"{feature} at {release}" if feature else "")}
        if feature:
            fields["feature"] = feature
        if release:
            fields["release"] = release
        return f"{REPO}/issues/new?{urllib.parse.urlencode(fields)}"

    def source_errors(self, b: dict) -> list[dict] | None:
        """socc's errors on a board and its conflicts; None: not checked."""
        found = socc.errors(self.socc, b["dts"])
        return found if found is None else found + soccmore.source_errors(self.more, b["dts"])

    def source_state(self, b: dict) -> str:
        found = self.source_errors(b) if self.socc else None
        return "no" if found is None else "bad" if found else "ok"

    def socc_line(self, lang: str, b: dict) -> str:
        """The summary's row: how many errors, none, or not checked and why.
        No icon and no "passed": none found is not a sign that a board works."""
        t, d = T[lang], self.socc
        found = self.source_errors(b)
        if found is None:
            r = d["boards"].get(b["dts"])
            why = "sc_not_new" if r is None else "sc_not_soc" if r.get("why") == "soc" else "sc_not_failed"
            text, meta = e(t["sc_not"]), t[why]
        elif found:
            text = f'<a href="#source-check">{e(t["sc_error"] if len(found) == 1 else t["sc_errors"].format(n=len(found)))}</a>'
            meta = t["sc_errors_meta"]
        else:
            text, meta = e(t["sc_none"]), t["sc_none_meta"]
        return text + f'<span class="meta">{e(meta.format(v=d["socc"], tag=d["tag"]))}</span>'

    def socc_card(self, lang: str, b: dict) -> str:
        """socc's errors, for a board that has any."""
        t, found = T[lang], self.source_errors(b) if self.socc else None
        if not found:
            return ""
        def item(f: dict) -> str:
            at = f.get("location") or ", ".join(n[0] for n in f["nodes"])
            n, of = (self.conflict_count(f, b) if "key" in f else (0, 0))
            also = f'<span class="meta" lang="{"zh-Hans" if lang == "zh" else "en"}">{e(t["sc_same"].format(n=n, of=of, soc=self.chip(b["soc"])))}</span>' if n > 1 else ""
            return f'<li lang="en">{e(f["message"])}<span class="meta">{e(f["code"])} · <code>{e(at)}</code></span>{also}</li>'
        items = "".join(item(f) for f in found)
        note = e(t["sc_card_note"].format(tag=self.socc["tag"], socc="{socc}")).replace(
            "{socc}", f'<a href="{SOCC_REPO}">socc</a> {e(self.socc["socc"])}')
        own = (f'<p class="card-note check-own"><a href="{e(self.href(lang, f"board/{b["id"]}/", "check/"))}">{e(t["chk_card_own"])}</a></p>'
               if self.chk else "")
        return f'<p class="card-note">{note}</p><ul class="plain-list source-errors">{items}</ul>{own}'

    def conflict_count(self, f: dict, b: dict) -> tuple[int, int]:
        """On how many boards with this board's SoC a conflict is, and of how many."""
        if not hasattr(self, "_conflicts"):
            self._conflicts = soccmore.counts(self.more)
        soc = self.more["boards"][b["dts"]]["soc"]
        return self._conflicts[f["key"]].get(soc, 0), sum(r["soc"] == soc for r in self.more["boards"].values())

    def pads_filter(self, lang: str, table: str) -> str:
        """A search field that hides the rows of a table (site.js)."""
        t = T[lang]
        return (f'<div class="pads-filter"><div class="pf-v6-c-text-input-group"><div class="pf-v6-c-text-input-group__main pf-m-icon"><span class="pf-v6-c-text-input-group__text">'
                f'<span class="pf-v6-c-text-input-group__icon">{ICON_SEARCH}</span><input class="pf-v6-c-text-input-group__text-input" type="search" data-filter-rows="{table}"'
                f' placeholder="{e(t["pads_filter_hint"])}" aria-label="{e(t["pads_filter"])}" aria-describedby="{table}-count" autocomplete="off" spellcheck="false"></span></div></div>'
                f'<span class="meta" id="{table}-count" role="status" data-text="{e(t["pads_some"])}"></span></div>')

    def pads_card(self, lang: str, b: dict) -> tuple[str, int]:
        """The pads a Rockchip board uses, and how many."""
        t, js = T[lang], T[lang]["chk_js"]
        pads = ((self.more or {}).get("boards", {}).get(b["dts"]) or {}).get("pads")
        if not pads:
            return "", 0
        def user(path: str) -> str:
            p = [x for x in path.split("/") if x]
            return "/".join(p[-2:] if len(p) > 1 and re.match("i2c|spi|mdio|pmic|usb|pcie", p[-2]) else p[-1:])
        rows = "".join('<tr class="pf-v6-c-table__tr">' + "".join(
            f'<td class="pf-v6-c-table__td{"" if v else " none"}" data-label="{e(h)}">{e(v or "-").replace("/", "/<wbr>")}</td>' for h, v in zip(js["pads_head"], (
                name, function + (f', {js["direction"].get(way, way)}' if way else ""), js["pull"].get(pull, pull), drive,
                ", ".join(user(u) for u in by.split("; "))))) + "</tr>" for name, function, way, pull, drive, by in pads)
        head = "".join(f'<th class="pf-v6-c-table__th pf-m-wrap" scope="col">{e(h)}</th>' for h in js["pads_head"])
        return (f'<p class="card-note">{e(js["pads_note"])}</p><details class="dt-more"><summary>{e(t["pads_show"].format(n=len(pads)))}</summary>'
                f'{self.pads_filter(lang, "pads-table")}<table class="pf-v6-c-table pf-m-compact pf-m-grid-md pads-table" id="pads-table" aria-label="{e(t["pads_card"])}">'
                f'<thead class="pf-v6-c-table__thead"><tr class="pf-v6-c-table__tr">{head}</tr></thead><tbody class="pf-v6-c-table__tbody">{rows}</tbody></table></details>'), len(pads)

    def kci_line(self, lang: str, k: dict) -> str:
        """Boots in KernelCI's labs: the one sign here that a board runs."""
        t, boot = T[lang], k["boot"]
        n = boot["PASS"] + boot["FAIL"] + boot["INCONCLUSIVE"]
        text = t["kci_v"].format(days=k["days"], n=n, fail=boot["FAIL"])
        return f'<a href="{e(k["url"])}">{e(text)}</a>'

    @staticmethod
    def kv_targets(rows: list[tuple[str, str, str]]) -> str:
        """rows of (id, term text, description text): a description list whose
        groups are link targets; the one reached is highlighted (site.css)."""
        g = "".join(f'<div class="pf-v6-c-description-list__group" id="{e(i)}"><dt class="pf-v6-c-description-list__term">'
                    f'<span class="pf-v6-c-description-list__text">{e(k)}</span></dt>'
                    f'<dd class="pf-v6-c-description-list__description"><div class="pf-v6-c-description-list__text">{e(v)}</div></dd></div>'
                    for i, k, v in rows)
        return f'<dl class="pf-v6-c-description-list pf-m-horizontal kv why-list">{g}</dl>'

    @staticmethod
    def kv(rows: list[tuple[str, str]]) -> str:
        """rows of (term text, description HTML — already escaped)."""
        g = "".join(f'<div class="pf-v6-c-description-list__group"><dt class="pf-v6-c-description-list__term">'
                    f'<span class="pf-v6-c-description-list__text">{e(k)}</span></dt>'
                    f'<dd class="pf-v6-c-description-list__description"><div class="pf-v6-c-description-list__text">{v}</div></dd></div>'
                    for k, v in rows)
        return f'<dl class="pf-v6-c-description-list pf-m-horizontal kv">{g}</dl>'

    @staticmethod
    def rail(lang: str, items: list[tuple[str, str]]) -> str:
        t = T[lang]
        # PatternFly 6's jump link is a link button inside the link span, as
        # gahingwoo.com writes it; the button gives each item its height
        li = "".join(f'<li class="pf-v6-c-jump-links__item"><span class="pf-v6-c-jump-links__link"><a class="pf-v6-c-button pf-m-link" href="#{e(i)}">'
                     f'<span class="pf-v6-c-button__text"><span class="pf-v6-c-jump-links__link-text">{e(label)}</span></span></a></span></li>'
                     for i, label in items)
        return f"""          <div class="page-rail">
            <nav class="pf-v6-c-jump-links pf-m-vertical pf-m-expandable pf-m-non-expandable-on-xl" id="jump-nav" aria-labelledby="jump-label" data-scrollable=".pf-v6-c-page__main">
              <div class="pf-v6-c-jump-links__main">
                <div class="pf-v6-c-jump-links__header">
                  <div class="pf-v6-c-jump-links__toggle">
                    <button class="pf-v6-c-button pf-m-plain" type="button" id="jump-toggle" aria-expanded="false">
                      <span class="pf-v6-c-button__icon pf-m-start"><span class="pf-v6-c-jump-links__toggle-icon">{ICON_ANGLE}</span></span>
                      <span class="pf-v6-c-button__text">{e(t['toggle_jump'])}</span>
                    </button>
                  </div>
                  <div class="pf-v6-c-jump-links__label" id="jump-label">{e(t['on_this_page'])}</div>
                </div>
                <ul class="pf-v6-c-jump-links__list" role="list" id="jump-list">{li}</ul>
              </div>
            </nav>
          </div>
"""

    def armbian_summary(self, lang: str, arm: list[dict]) -> str:
        if not arm:
            return f'<span class="pf-v6-u-text-color-subtle">{e(T[lang]["not_in_armbian"])}</span>'
        merged: dict[str, str] = {}
        for a in arm:
            for b, v in a["branches"].items():
                merged.setdefault(b, v["kernel_major_minor"] or "")
        return e(branch_list(merged))

    def openwrt_summary(self, lang: str, ow: list[dict] | None) -> str:
        """Each OpenWrt target that builds the board, with its kernel."""
        if not ow:
            return f'<span class="pf-v6-u-text-color-subtle">{e(T[lang]["not_in_openwrt"])}</span>'
        seen = sorted({(o["target"], o.get("kernel") or "") for o in ow})
        return "<br>".join(f'<span class="nowrap">{e(tg)} {e(k)}</span>' for tg, k in seen)

    # ---- pages -------------------------------------------------------------
    @staticmethod
    def filter_select(key, label, groups):
        """A checkbox menu (PatternFly menu toggle + menu): several values
        of one filter may be chosen, a board passes if it has any of them;
        each chosen value also shows as a removable label (site.js).
        groups: [(title or None, [(value, text, count), ...]), ...]"""
        body = ""
        for title, opts in groups:
            items = "".join(
                f'<li class="pf-v6-c-menu__list-item" role="none"><label class="pf-v6-c-menu__item" role="menuitemcheckbox">'
                f'<span class="pf-v6-c-menu__item-main"><span class="pf-v6-c-menu__item-check"><span class="pf-v6-c-check pf-m-standalone">'
                f'<input class="pf-v6-c-check__input" type="checkbox" value="{e(v)}" data-text="{e(text)}"></span></span>'
                f'<span class="pf-v6-c-menu__item-text">{e(text)}</span><span class="filter-n">{n}</span></span></label></li>'
                for v, text, n in opts)
            head = f'<h3 class="pf-v6-c-menu__group-title">{e(title)}</h3>' if title else ""
            body += f'<section class="pf-v6-c-menu__group">{head}<ul class="pf-v6-c-menu__list" role="menu">{items}</ul></section>'
        return (f'<div class="pf-v6-c-toolbar__item filter-select" data-filter="{key}" data-category="{e(label)}">'
                f'<button class="pf-v6-c-menu-toggle" type="button" aria-expanded="false" aria-haspopup="true">'
                f'<span class="pf-v6-c-menu-toggle__text">{e(label)}</span>'
                f'<span class="pf-v6-c-menu-toggle__count" hidden><span class="pf-v6-c-badge pf-m-read"></span></span>'
                f'<span class="pf-v6-c-menu-toggle__controls"><span class="pf-v6-c-menu-toggle__toggle-icon">{ICON_ANGLE}</span></span></button>'
                f'<div class="pf-v6-c-menu filter-menu" hidden><div class="pf-v6-c-menu__content">{body}</div></div></div>')

    def table_toolbar(self, lang: str, rel: str, n: int, filters: str, sorts: list) -> str:
        """The search field, filters and Sort select over a board table (site.js)."""
        t = T[lang]
        return f"""<div class="pf-v6-c-toolbar card-toolbar" id="board-toolbar"><div class="pf-v6-c-toolbar__content"><div class="pf-v6-c-toolbar__content-section">
<div class="pf-v6-c-toolbar__item search-item"><div class="pf-v6-c-text-input-group"><div class="pf-v6-c-text-input-group__main pf-m-icon">
<span class="pf-v6-c-text-input-group__text"><span class="pf-v6-c-text-input-group__icon">{ICON_SEARCH}</span>
<input class="pf-v6-c-text-input-group__text-input" type="search" id="board-search" placeholder="{e(t['search'])}" data-terms="{e(self.up(lang, rel))}data/zh-terms.json?v={self.search_ver}" aria-label="{e(t['search'])}" autocomplete="off" spellcheck="false" data-category="{e(t['filter_search'])}"></span></div></div></div>
{filters}
<div class="pf-v6-c-toolbar__item sort-item"><span class="pf-v6-c-form-control">
<select aria-label="{e(t['sort_label'])}" id="board-sort">{''.join(f'<option value="{e(v)}">{e(t["sort_label"])}: {e(n)}</option>' for v, n in sorts)}</select>
<span class="pf-v6-c-form-control__utilities"><span class="pf-v6-c-form-control__toggle-icon">{ICON_ANGLE}</span></span></span></div>
<div class="pf-v6-c-toolbar__item result-count" id="result-count" aria-live="polite" data-all="{e(t['count_all'])}" data-some="{e(t['count_some'])}">{e(t['count_all'].format(n=n))}</div>
</div></div>
<div class="pf-v6-c-toolbar__content active-filters" id="active-filters" hidden>
<div class="pf-v6-c-toolbar__group pf-m-label-group" id="filter-labels" data-remove="{e(t['remove_filter'])}"></div>
<div class="pf-v6-c-toolbar__item"><button class="pf-v6-c-button pf-m-link pf-m-inline" type="button" id="clear-filters"><span class="pf-v6-c-button__text">{e(t['clear_filters'])}</span></button></div>
</div></div>"""

    @staticmethod
    def sort_head(label: str, key: str, first: bool = False) -> str:
        sel = " pf-m-selected" if first else ""
        return (f'<th class="pf-v6-c-table__th pf-v6-c-table__sort pf-m-wrap{sel}" scope="col" data-sort="{key}" aria-sort="{"ascending" if first else "none"}">'
                f'<button class="pf-v6-c-table__button" type="button"><div class="pf-v6-c-table__button-content">'
                f'<span class="pf-v6-c-table__text">{e(label)}</span>'
                f'<span class="pf-v6-c-table__sort-indicator">{SORT_INDICATOR}</span></div></button></th>')

    @staticmethod
    def table_empty(t: dict) -> str:
        return f"""<div class="pf-v6-c-empty-state" id="board-empty" hidden><div class="pf-v6-c-empty-state__content"><div class="pf-v6-c-empty-state__header">
<div class="pf-v6-c-empty-state__title"><h2 class="pf-v6-c-empty-state__title-text">{e(t['no_match'])}</h2></div></div>
<div class="pf-v6-c-empty-state__body">{e(t['no_match_body'])}</div></div></div>"""

    def home(self, lang: str) -> None:
        t, d, rel = T[lang], self.d, ""
        boards = d["boards"]
        socs = sorted({b["soc"] for b in boards})
        vendors = sorted({b["vendor"] for b in boards if b["vendor"]})

        def counted(values, key, show):
            n = {v: sum(1 for b in boards if b[key] == v) for v in values}
            return [(v, show(v), n[v]) for v in values]

        # SoCs under their chip maker, makers and SoCs newest first as elsewhere
        soc_maker = {b["soc"]: self.soc_vendor(b["soc_family"]) for b in boards}
        soc_fam = {b["soc"]: b["soc_family"] for b in boards}
        soc_groups = [(VENDOR_NAMES.get(m, m.title()), counted(sorted((x for x in socs if soc_maker[x] == m), key=lambda x: (soc_order(soc_fam[x]), x)), "soc", self.chip))
                      for m in self.vendors() if any(soc_maker[x] == m for x in socs)]
        n_arm = sum(1 for b in boards if b["armbian"])
        n_ow = sum(1 for b in boards if b.get("openwrt"))
        toolbar = self.table_toolbar(lang, rel, len(boards), f"""{self.filter_select('soc', t['filter_soc'], soc_groups)}
{self.filter_select('vendor', t['filter_vendor'], [(None, counted(vendors, 'vendor', str))])}
{self.filter_select('armbian', t['filter_armbian'], [(None, [("yes", t["armbian_yes"], n_arm), ("no", t["armbian_no"], len(boards) - n_arm)])])}
{self.filter_select('openwrt', t['filter_openwrt'], [(None, [("yes", t["openwrt_yes"], n_ow), ("no", t["openwrt_no"], len(boards) - n_ow)])])}
{self.filter_select('cover', t['filter_cover'], [(None, [(k, v, n) for k, v in t["cover_opts"].items() if (n := sum(1 for b in boards if (b.get("coverage") or {}).get("state", "unknown") == k))])])}
{self.filter_select('source', t['filter_source'], [(None, [(k, v, n) for k, v in t["source_opts"].items() if (n := sum(1 for b in boards if self.source_state(b) == k))])]) if self.socc else ""}""", t["sorts"])

        rows = []
        for b in sorted(boards, key=lambda b: (b["model"] or b["id"]).lower()):
            fs = b["features"].values()
            described = sum(1 for f in fs if f["level"] == "described")
            relevant = sum(1 for f in fs if f["level"] != "absent")
            arm_names = " ".join((a["name"] or "") + " " + a["id"] for a in b["armbian"])
            chip_maker = VENDOR_NAMES.get(self.soc_vendor(b["soc_family"]), "")
            search = " ".join([b["model"] or "", b["id"], b["soc"], chip_maker, b["vendor"] or "", arm_names]).lower()
            link = self.href(lang, rel, f"board/{b['id']}/")
            rows.append(
                f'<tr class="pf-v6-c-table__tr" data-search="{e(search)}" data-soc="{e(b["soc"])}" data-vendor="{e(b["vendor"])}" data-armbian="{"yes" if b["armbian"] else "no"}" data-openwrt="{"yes" if b.get("openwrt") else "no"}" data-cover="{e((b.get("coverage") or {}).get("state", "unknown"))}" data-source="{self.source_state(b)}"'
                f' data-k-name="{e((b["model"] or b["id"]).lower())}" data-k-soc="{e(b["soc"])}" data-k-since="{_vkey(b["first_tag"])}"'
                f' data-k-described="{described / relevant if relevant else 0:.4f}"'
                f' data-k-armbian="{max([_vkey(v.get("kernel")) for a in b["armbian"] for v in a["branches"].values()] or [-1])}"'
                f' data-k-openwrt="{max([_vkey(o.get("kernel")) for o in b.get("openwrt") or []] or [-1])}">'
                f'<td class="pf-v6-c-table__td" data-label="{e(t["col_board"])}"><a href="{e(link)}">{e(b["model"] or b["id"])}</a>'
                + (f'<span class="hint">{e(b["id"])}</span>' if self.shared_name(b) else "")
                + (f'<span class="hint">{e(self.kind(lang, b))}</span>' if b.get("device") else "") + '</td>'
                f'<td class="pf-v6-c-table__td nowrap-md" data-label="{e(t["col_soc"])}">{e(self.chip(b["soc"]))}</td>'
                f'<td class="pf-v6-c-table__td" data-label="{e(t["col_since"])}">{e(self.since(lang, b["first_tag"], b.get("first_tag_exact")))}</td>'
                f'<td class="pf-v6-c-table__td nowrap-md" data-label="{e(t["col_described"])}">{e(t["of"].format(a=described, b=relevant))}</td>'
                f'<td class="pf-v6-c-table__td" data-label="{e(t["col_armbian"])}">{self.armbian_summary(lang, b["armbian"])}</td>'
                f'<td class="pf-v6-c-table__td" data-label="{e(t["col_openwrt"])}">{self.openwrt_summary(lang, b.get("openwrt"))}</td>'
                f'<td class="pf-v6-c-table__td pf-m-fit-content compare-cell" data-label="{e(t["cl_col"])}"><span class="pf-v6-c-check pf-m-standalone">'
                f'<input class="pf-v6-c-check__input" type="checkbox" data-compare-add="{e(b["id"])}" data-name="{e(b["model"] or b["id"])}" aria-label="{e(t["cl_add"])}: {e(b["model"] or b["id"])}" title="{e(t["cl_add"])}"></span></td></tr>')
        th = (self.sort_head(t["col_board"], "name", True) + self.sort_head(t["col_soc"], "soc") + self.sort_head(t["col_since"], "since")
              + self.sort_head(t["col_described"], "described") + self.sort_head(t["col_armbian"], "armbian") + self.sort_head(t["col_openwrt"], "openwrt")
              + f'<th class="pf-v6-c-table__th pf-m-fit-content" scope="col">{e(t["cl_col"])}</th>')
        empty = self.table_empty(t)
        table = (f'<div class="table-scroll"><table class="pf-v6-c-table pf-m-compact pf-m-grid-md board-table" id="board-table" aria-label="{e(t["boards"])}">'
                 f'<thead class="pf-v6-c-table__thead"><tr class="pf-v6-c-table__tr">{th}</tr></thead>'
                 f'<tbody class="pf-v6-c-table__tbody">{"".join(rows)}</tbody></table></div>{empty}')

        alone = d["armbian_only"]
        only = (f'<p>{e(t["ao_home"].format(n=len(alone), r=sum(1 for a in alone if a["mainline"]["state"] == "ready")))} '
                f'<a href="{e(self.href(lang, rel, "armbian/"))}">{e(t["ao_home_link"])}</a></p>')

        vendors = t["list_sep"].join(VENDOR_NAMES.get(v, v.title()) for v in self.vendors())
        # where to go from here: a sentence on what the site is, then the ways in
        rows = [(f'<a href="{e(u if u.startswith("#") else self.href(lang, rel, u))}">{e(name)}</a>', e(desc)) for u, name, desc in t["start_links"] + [t["start_use"]] if u != "check/" or self.chk]
        rows.insert(-2, (e(t["start_socs"]), t["list_sep"].join(f'<a href="{e(self.href(lang, rel, f"vendor/{v}/"))}">{e(VENDOR_NAMES.get(v, v.title()))}</a>'
                                                               for v in self.vendors())))
        # terms are links here, so not self.kv (which escapes its terms)
        about = (f'<p>{e(t["start_body"].format(vendors=vendors, tag=self.tag))}</p><dl class="pf-v6-c-description-list pf-m-horizontal kv">'
                 + "".join(f'<div class="pf-v6-c-description-list__group"><dt class="pf-v6-c-description-list__term"><span class="pf-v6-c-description-list__text">{k}</span></dt>'
                           f'<dd class="pf-v6-c-description-list__description"><div class="pf-v6-c-description-list__text">{v}</div></dd></div>' for k, v in rows) + "</dl>")
        action = f'<a class="pf-v6-c-button pf-m-secondary" href="{e(self.up(lang, rel))}data/boards.json"><span class="pf-v6-c-button__text">{e(t["json_button"])}</span></a>'
        body = (self.head(t["boards"], t["home_sub"].format(n=len(boards), tag=self.tag, date=self.date(lang)), action=action)
                + self.card("intro", t["about_page"], about)
                + self.card("boards", t["boards"], toolbar + table, str(len(boards)))
                + self.card("armbian-only", t["armbian_only"], only))
        rail = self.rail(lang, [("intro", t["about_page"]), ("boards", t["boards"]), ("armbian-only", t["armbian_only"])])
        self.write(lang, rel, self.shell(lang, rel, t["site"], body, rail=rail))

    def legend(self, lang: str, release: bool = True) -> str:
        """A key above a coloured grid: each colour beside its word."""
        t = T[lang]
        items = [("described", t["legend_release"] if release else t["levels"]["described"]),
                 ("partial", t["levels"]["partial"]), ("disabled", t["levels"]["disabled"]), ("absent", t["legend_none"] if release else t["legend_none_dt"])]
        li = "".join(f'<li><span class="swatch cell-{k}" aria-hidden="true"></span>{e(v)}</li>' for k, v in items)
        return f'<ul class="legend" aria-label="{e(t["legend"])}">{li}</ul>'

    def since(self, lang: str, tag: str | None, exact: bool | None = None, short: bool = False) -> str:
        """A release as a "since": the scan starts at the first tag, so that
        tag means "this or earlier" unless something older says it exactly
        (a board's first tree, from history.py)."""
        if not tag:
            return ""
        first = self.d["sources"]["kernel_tags"][0]
        if tag == first and not exact:
            return ("≤ " + tag) if short else T[lang]["or_earlier"].format(tag=tag)
        return tag

    def level_cell(self, lang: str, level: str | None, since_tag: str | None = None) -> str:
        """Matrix cell: the release it was first described in (green), Partial
        (orange), Not enabled (grey words), or blank. The words or the release
        are always there; the colour only helps a reader scan."""
        if level is None or level == "absent":
            return '<td class="pf-v6-c-table__td"></td>'
        text = self.since(lang, since_tag, short=True) if level == "described" and since_tag else T[lang]["levels"][level]
        title = f' title="{e(T[lang]["levels"][level])}"' if level == "described" else ""
        return f'<td class="pf-v6-c-table__td cell-{e(level)}"{title}>{e(text)}</td>'

    def kind(self, lang: str, b: dict) -> str:
        """What a device that is no bare board is, by its tree (build.device_kind)."""
        return T[lang]["chassis"].get(b["device"], b["device"])

    def board_buttons(self, lang: str, rel: str, bid: str, name: str, chip: str) -> str:
        """Add to compare, search the web, follow: the top of every board page."""
        t = T[lang]
        # the name and SoC, as anyone would type them into Google
        query = urllib.parse.quote_plus(f"{name} {chip}".strip())
        return (f'<button class="pf-v6-c-button pf-m-secondary" type="button" data-compare-add="{e(bid)}" data-name="{e(name)}"'
                f' data-on="{e(t["cl_added"])}" data-off="{e(t["cl_add"])}" aria-pressed="false">'
                f'<span class="pf-v6-c-button__text">{e(t["cl_add"])}</span></button>'
                f'<a class="pf-v6-c-button pf-m-secondary" href="https://www.google.com/search?q={query}" rel="noopener" target="_blank">'
                f'<span class="pf-v6-c-button__icon pf-m-start">{ICON_SEARCH}</span><span class="pf-v6-c-button__text">{e(t["search_web"])}</span></a>'
                f'<a class="pf-v6-c-button pf-m-secondary" href="{e(self.up(lang, rel))}{self.page_path(lang, "feed/")}{e(bid)}.xml">'
                f'<span class="pf-v6-c-button__icon pf-m-start">{ICON_RSS}</span><span class="pf-v6-c-button__text">{e(t["subscribe"])}</span></a>')

    @staticmethod
    def branch_lines(t: dict, branches: dict) -> str:
        """An Armbian board's kernels, a line per branch."""
        lines = []
        for name, v in sorted(branches.items(), key=lambda kv: branch_key(kv[0])):
            if v.get("kernel"):
                detail = t["vendor_kernel"] if v["vendor_kernel"] else (t["mainline_plus"].format(tag=v["mainline_tag"]) if v.get("mainline_tag") else "")
                line = f"{e(name)}: {e(t['kernel'].format(v=v['kernel']))}"
                if detail:
                    line += f'<span class="meta">{e(detail)}</span>'
            else:
                line = f"{e(name)}: <span class=\"pf-v6-u-text-color-subtle\">{e(t['no_package'])}</span>"
            lines.append(f"<li>{line}</li>")
        return f'<ul class="plain-list">{"".join(lines)}</ul>'

    @staticmethod
    def with_photo(t: dict, summary: str, photo: str | None, name: str) -> str:
        if not photo:
            return summary
        return (f'<div class="summary-with-photo">{summary}<figure class="board-photo">'
                f'<img src="{e(photo)}" data-alt="{e(photo_alt(photo))}" alt="{e(name)}" width="272" height="153" decoding="async" '
                f'onerror="{e(PHOTO_ONERROR)}">'
                f'<figcaption>{e(t["photo_credit"])}</figcaption></figure></div>')

    # ---- boards only Armbian has -------------------------------------------
    AO_STATES = ("ready", "partly", "vendor", "nosoc", "generic", "nodata")

    @staticmethod
    def ao_id(a: dict) -> str:
        """Its id where mainline's boards are listed too: the compare page, feeds
        and data files. A dts may have the name of an Armbian board."""
        return "armbian-" + a["id"]

    def ao_label(self, a: dict) -> str:
        """The maker with the name ("Edge 2" alone reads as Khadas Edge2), in
        the maker's own spelling (ArmSoM, not Armsom), from mainline's models."""
        if not hasattr(self, "_makers"):
            self._makers: dict[str, str] = {}
            for b in self.d["boards"]:
                m, v = b.get("model") or "", (b.get("vendor") or "").lower()
                if v and m.lower().startswith(v):
                    self._makers.setdefault(v, m[:len(v)])
        maker = self._makers.get(a.get("vendor") or "", (a.get("vendor") or "").replace("-", " ").title())
        name = a.get("name") or a["id"]
        return name if not maker or maker == "Generic" or name.lower().startswith(maker.lower().split()[0]) else f"{maker} {name}"

    def ao_chip(self, a: dict) -> str:
        chip = a.get("soc") or a.get("chip")
        return self.chip(chip) if chip else ""

    def armbian_list(self, lang: str) -> None:
        """/armbian/: the boards Armbian supports and mainline has no tree for."""
        from collections import Counter
        t, rel, boards = T[lang], "armbian/", self.d["armbian_only"]
        n = Counter(a["mainline"]["state"] for a in boards)
        states = [s for s in self.AO_STATES if n[s]]
        about = f'<p>{e(t["ao_intro"])}</p>' + self.kv([(f'{t["ao_state"][s]} ({n[s]})', e(t["ao_state_d"][s])) for s in states])
        chips = Counter(c for a in boards if (c := self.ao_chip(a)))
        toolbar = self.table_toolbar(lang, rel, len(boards),
                                     self.filter_select("soc", t["filter_soc"], [(None, [(c, c, k) for c, k in sorted(chips.items())])])
                                     + self.filter_select("state", t["ao_missing"], [(None, [(s, t["ao_state"][s], n[s]) for s in states])]), t["ao_sorts"])
        rows = []
        for a in sorted(boards, key=lambda a: self.ao_label(a).lower()):
            m, name, chip = a["mainline"], self.ao_label(a), self.ao_chip(a)
            lacks = e(t["ao_state"][m["state"]])
            if m["state"] == "partly":
                names = {f["id"]: fname(f, lang) for f in self.d["features"][a["soc_family"]]}
                lacks += f'<span class="meta">{e(t["list_sep"].join(names[f] for f in m["lack"]))}</span>'
            if m.get("next"):
                lacks += f'<span class="meta">{e(t["ao_feed_next"])}</span>'
            on = len(m["on"]) if "on" in m else ""
            newest = max([_vkey(v.get("kernel")) for v in a["branches"].values()] or [-1])
            rows.append(
                f'<tr class="pf-v6-c-table__tr" data-search="{e(" ".join([name, a["id"], chip, a.get("vendor") or ""]).lower())}" data-soc="{e(chip)}" data-state="{m["state"]}"'
                f' data-k-name="{e(name.lower())}" data-k-soc="{e(chip.lower())}" data-k-state="{self.AO_STATES.index(m["state"])}" data-k-described="{on or 0}" data-k-armbian="{newest}">'
                f'<td class="pf-v6-c-table__td" data-label="{e(t["col_board"])}"><a href="{e(self.href(lang, rel, f"armbian/{a["id"]}/"))}">{e(name)}</a></td>'
                f'<td class="pf-v6-c-table__td nowrap-md" data-label="{e(t["col_soc"])}">{e(chip)}</td>'
                f'<td class="pf-v6-c-table__td" data-label="{e(t["ao_missing"])}">{lacks}</td>'
                f'<td class="pf-v6-c-table__td nowrap-md" data-label="{e(t["ao_features"])}">{on}</td>'
                f'<td class="pf-v6-c-table__td" data-label="{e(t["col_armbian"])}">{self.armbian_summary(lang, [a])}</td>'
                f'<td class="pf-v6-c-table__td pf-m-fit-content compare-cell" data-label="{e(t["cl_col"])}"><span class="pf-v6-c-check pf-m-standalone">'
                f'<input class="pf-v6-c-check__input" type="checkbox" data-compare-add="{e(self.ao_id(a))}" data-name="{e(name)}" aria-label="{e(t["cl_add"])}: {e(name)}" title="{e(t["cl_add"])}"></span></td></tr>')
        th = (self.sort_head(t["col_board"], "name", True) + self.sort_head(t["col_soc"], "soc") + self.sort_head(t["ao_missing"], "state")
              + self.sort_head(t["ao_features"], "described") + self.sort_head(t["col_armbian"], "armbian")
              + f'<th class="pf-v6-c-table__th pf-m-fit-content" scope="col">{e(t["cl_col"])}</th>')
        table = (f'<div class="table-scroll"><table class="pf-v6-c-table pf-m-compact pf-m-grid-md board-table" id="board-table" aria-label="{e(t["armbian_only"])}">'
                 f'<thead class="pf-v6-c-table__thead"><tr class="pf-v6-c-table__tr">{th}</tr></thead>'
                 f'<tbody class="pf-v6-c-table__tbody">{"".join(rows)}</tbody></table></div>{self.table_empty(t)}')
        body = (self.head(t["armbian_only"], t["ao_sub"].format(n=len(boards), tag=self.tag)) + self.card("intro", t["ao_about"], about)
                + self.card("boards", t["boards"], toolbar + table, str(len(boards))))
        self.write(lang, rel, self.shell(lang, rel, t["armbian_only"], body, description=t["ao_meta"],
                                         rail=self.rail(lang, [("intro", t["ao_about"]), ("boards", t["boards"])])))

    def armbian_board(self, lang: str, a: dict) -> None:
        """/armbian/<id>/: one of them, and what mainline lacks for it."""
        t, rel, m = T[lang], f"armbian/{a['id']}/", a["mainline"]
        name, chip, soc = self.ao_label(a), self.ao_chip(a), a.get("soc_family")
        chip_html = f'<a href="{e(self.href(lang, rel, f"soc/{soc}/"))}">{e(chip)}</a>' if soc else e(chip)
        summary = self.with_photo(t, self.kv(
            ([(t["soc"], chip_html)] if chip else []) + ([(t["vendor"], e(a["vendor"]))] if a.get("vendor") else [])
            + ([(t["compatible"], "<br>".join(f"<code>{e(c)}</code>" for c in a["compatible"]))] if a.get("compatible") else [])
            + [(t["armbian_board"], f'<a href="{e(a["page"])}">{e(a.get("name") or a["id"])}</a><span class="meta"><code>{e(a["id"])}</code></span>'),
               (t["support"], e(support(a["support"], lang))), (t["maintainers"], e(", ".join(a["maintainers"]) or t["none"])),
               (t["branches"], self.branch_lines(t, a["branches"]))]), a.get("image"), name)
        why = (a.get("link") or {}).get("why") or {"kind": "none"}
        tree = e(t["ao_tree_v"].get(why["kind"], t["ao_tree_v"]["none"])).replace("{t}", f'<code>{e(why.get("tree") or "")}</code>')
        lacks = [(t["ao_tree"], tree)]
        if m.get("next"):
            lacks.append((t["ao_next"], e(t["ao_next_v"].format(t=m["next"]))))
        if soc:
            lacks.append((t["soc"], e(t["ao_soc_ok"].format(soc=self.soc_name(soc), n=sum(1 for b in self.d["boards"] if b["soc_family"] == soc)))))
        elif m["state"] == "nosoc":
            lacks.append((t["soc"], e(t["ao_soc_no"].format(soc=chip))))
        judged = sorted(((br, v) for br, v in a["branches"].items() if v.get("features")), key=lambda kv: branch_key(kv[0]))
        if judged:
            feats = self.d["features"][soc]
            names = {f["id"]: fname(f, lang) for f in feats}
            if m["on"]:
                lacks.append((t["features"], e(t["ao_feat_lack"].format(n=len(m["on"]), m=len(m["on"]) - len(m["lack"]), l=t["list_sep"].join(names[f] for f in m["lack"]))
                                               if m["lack"] else t["ao_feat_ok"].format(n=len(m["on"])))))
            rows = []
            for f in feats:
                levels = [v["features"].get(f["id"], "absent") for _, v in judged]
                if set(levels) == {"absent"}:
                    continue
                cells = "".join(f'<td class="pf-v6-c-table__td level-{e(l)}">'
                                + (f'<span class="status-icon">{LEVEL_ICON[l]}</span>' if l in LEVEL_ICON else "") + f'{e(t["levels"][l])}</td>' for l in levels)
                rows.append(f'<tr class="pf-v6-c-table__tr"><th class="pf-v6-c-table__th pf-v6-c-table__sticky-cell pf-m-border-right" scope="row">{e(names[f["id"]])}</th>'
                            f'{cells}<td class="pf-v6-c-table__td">{e(self.since(lang, m["ready"].get(f["id"]), short=True))}</td></tr>')
            head = (f'<th class="pf-v6-c-table__th pf-v6-c-table__sticky-cell pf-m-border-right" scope="col">{e(t["col_feature"])}</th>'
                    + "".join(f'<th class="pf-v6-c-table__th pf-m-wrap" scope="col">Armbian {e(br)}<span class="hint">{e(t["kernel"].format(v=v.get("kernel") or ""))}</span>'
                              + (f'<span class="hint">{e(t["vs_vendor_note"])}</span>' if v.get("vendor_kernel") else "") + '</th>' for br, v in judged)
                    + f'<th class="pf-v6-c-table__th pf-m-wrap" scope="col">{e(t["ao_col_ml"])}<span class="hint">{e(t["ao_col_ml_hint"])}</span></th>')
            nodt = sorted((br for br, v in a["branches"].items() if v.get("kernel") and not v.get("dtb")), key=branch_key)
            features = (f'<p class="card-note">{e(t["ao_feat_note"].format(dtb=judged[0][1]["dtb"]))}</p>'
                        f'<div class="pf-v6-c-scroll-outer-wrapper matrix-wrap"><div class="pf-v6-c-scroll-inner-wrapper">'
                        f'<table class="pf-v6-c-table pf-m-compact matrix vs-table" aria-label="{e(t["features"])}"><thead class="pf-v6-c-table__thead"><tr class="pf-v6-c-table__tr">{head}</tr></thead>'
                        f'<tbody class="pf-v6-c-table__tbody">{"".join(rows)}</tbody></table></div></div>'
                        + (f'<p class="card-note">{e(t["vs_no_tree"].format(branches=t["list_sep"].join(nodt)))}</p>' if nodt else ""))
        else:
            features = f'<p>{e(t["ao_no_feat"].get(m["state"], t["ao_no_feat"]["nodata"]))}</p>'
        missing = self.kv(lacks) + (f'<p class="card-note after">{e(t["ao_caveat"])}</p>' if judged and m["on"] else "")
        self.feed_link = (f'{self.up(lang, rel)}{self.page_path(lang, "feed/")}{self.ao_id(a)}.xml', t["feed_title"].format(model=name))
        sub = t["ao_board_sub"].format(soc=chip, tag=self.tag) if chip else t["ao_board_sub0"].format(tag=self.tag)
        cards = [("summary", t["summary"], summary), ("missing", t["ao_missing"], missing), ("features", t["features"], features)]
        body = self.head(name, sub, action=self.board_buttons(lang, rel, self.ao_id(a), name, chip)) + "".join(self.card(*c) for c in cards)
        self.write(lang, rel, self.shell(lang, rel, name, body, description=f"{name}: {sub}", rail=self.rail(lang, [c[:2] for c in cards])))

    def paired_since(self) -> dict[str, dict]:
        """Armbian boards that had a page here and are now on a mainline board's:
        their Armbian id -> that board (changelog.json's armbian_paired)."""
        if not hasattr(self, "_paired"):
            try:
                log = json.loads((self.root_data / "changelog.json").read_text())
            except (OSError, ValueError):
                log = []
            alone = {a["id"] for a in self.d["armbian_only"]}
            now = {a["id"]: b for b in reversed(self.d["boards"]) for a in b.get("armbian") or []}
            self._paired = {}
            for entry in log:
                for p in entry.get("armbian_paired", []):
                    if p["board"] in now and p["board"] not in alone:
                        self._paired.setdefault(p["board"], {"board": now[p["board"]], "date": entry["date"]})
        return self._paired

    def armbian_moved(self, lang: str) -> None:
        """The old page of each board that is in mainline now leads to its new one."""
        t = T[lang]
        for aid, p in self.paired_since().items():
            rel, b = f"armbian/{aid}/", p["board"]
            to = self.href(lang, rel, f"board/{b['id']}/")
            name = t["ao_moved"].format(name=b["model"] or b["id"])
            self.write(lang, rel, f'<!doctype html>\n<html lang="{"zh-Hans" if lang == "zh" else "en"}"><head><meta charset="utf-8"><title>{e(name)}</title>'
                                  f'<meta name="robots" content="noindex"><link rel="canonical" href="{e(SITE_URL + self.page_path(lang, f"board/{b["id"]}/"))}">'
                                  f'<meta http-equiv="refresh" content="0; url={e(to)}"></head><body><p><a href="{e(to)}">{e(name)}</a></p></body></html>\n')

    def board(self, lang: str, b: dict) -> None:
        t, rel = T[lang], f"board/{b['id']}/"
        feats = self.d["features"][b["soc_family"]]
        rows = []
        notes = []
        for f in feats:
            st = b["features"][f["id"]]
            hint = [t[fl] for fl in f.get("flags", []) if fl in t]
            hint_html = f'<span class="hint">{e(", ".join(hint))}</span>' if hint else ""
            # history: each change after the board appeared, leading "no node" dropped
            changes = list(st["changes"])
            while changes and changes[0][1] == "absent":
                changes.pop(0)
            # one change is already said by the status and Since columns
            history = t["list_sep"].join(f"{tag} {t['levels'][lvl] or t['no_node']}" for tag, lvl in changes) if len(changes) > 1 else ""
            lvl = st["level"]
            rows.append(
                f'<tr class="pf-v6-c-table__tr">'
                f'<th class="pf-v6-c-table__th feature-name" scope="row">{e(fname(f, lang))}{hint_html}</th>'
                f'<td class="pf-v6-c-table__td nowrap-md level-{e(lvl)}" data-label="{e(self.tag)}">'
                # icon and word in one box: a stacked (phone) table cell lays
                # out each child separately and split them apart
                f'<span class="level-text">{f"""<span class="status-icon">{LEVEL_ICON[lvl]}</span>""" if lvl in LEVEL_ICON else ""}{e(t["levels"][lvl])}</span></td>'
                f'<td class="pf-v6-c-table__td nowrap-md" data-label="{e(t["col_from"])}">{e(self.since(lang, st["since"]))}</td>'
                f'<td class="pf-v6-c-table__td history" data-label="{e(t["col_history"])}">{e(history)}</td>'
                f'<td class="pf-v6-c-table__td pf-m-fit-content row-report" data-label="{e(t["report_row"])}">'
                f'<a class="no-ext" href="{e(self.issue_url(b, "wrong-data.yml", "data", f["name"], self.tag))}" title="{e(t["report_row_title"])}">{e(t["report_row"])}</a></td></tr>')
            if lvl == "partial":
                notes.append((f'why-mainline-{f["id"]}', fname(f, lang),
                              t["list_sep"].join(describe(p, lang) for p in st["problems"])))
        th = (f'<th class="pf-v6-c-table__th" scope="col">{e(t["col_feature"])}</th>'
              f'<th class="pf-v6-c-table__th pf-m-fit-content nowrap-md" scope="col">{e(self.tag)}</th>'
              f'<th class="pf-v6-c-table__th pf-m-fit-content nowrap-md" scope="col">{e(t["col_from"])}</th>'
              f'<th class="pf-v6-c-table__th" scope="col">{e(t["col_history"])}</th>'
              f'<th class="pf-v6-c-table__th pf-m-fit-content" scope="col"><span class="pf-v6-screen-reader">{e(t["report_row"])}</span></th>')
        # a feature "v6.1 or earlier" on a board in mainline since v4.19 is
        # not a contradiction: features are followed from the first scanned
        # release, the board's own tree back through the release history
        first = self.d["sources"]["kernel_tags"][0]
        early = b.get("first_tag_exact") and b.get("first_tag") and b["first_tag"] != first \
            and any(st.get("since") == first for st in b["features"].values())
        since_note = (f'<p class="card-note">{e(t["since_scan_note"].format(first=first, board=b["first_tag"]))} '
                      f'<a href="{e(self.href(lang, rel, "about/"))}#since">{e(t["see_method"])}</a></p>') if early else ""
        matrix = (f'<p class="card-note">{e(t["matrix_note"])}</p>{since_note}'
                  f'<table class="pf-v6-c-table pf-m-compact pf-m-grid-md feature-table" aria-label="{e(t["features"])}">'
                  f'<thead class="pf-v6-c-table__thead"><tr class="pf-v6-c-table__tr">{th}</tr></thead>'
                  f'<tbody class="pf-v6-c-table__tbody">{"".join(rows)}</tbody></table>')

        photo = next((a["image"] for a in b["armbian"] if a.get("image")), None)
        summary = self.kv([
            (t["soc"], e(self.chip(b["soc"]))),
            (t["vendor"], e(b["vendor"])),
        ] + ([(t["ao_device"], e(self.kind(lang, b)))] if b.get("device") else []) + [
            (t["dts"], f'<a href="{e(b["dts_url"])}"><code>{e(b["dts"])}</code></a>'),
            (t["since"], e(self.since(lang, b["first_tag"], b.get("first_tag_exact")))),
        ] + ([(t["cov_term"], self.cov_line(lang, b))] if b["armbian"] else [])
          + ([(t["kci"], self.kci_line(lang, b["kernelci"]))] if b.get("kernelci") else [])
          + ([(t["sc"], self.socc_line(lang, b))] if self.socc else []) + [
            (t["compatible"], "<br>".join(f"<code>{e(c)}</code>" for c in b["compatible"])),
        ])

        if b["armbian"]:
            blocks = []
            for a in b["armbian"]:
                maint = ", ".join(a["maintainers"]) or t["none"]
                blocks.append(self.kv([
                    (t["armbian_board"], f'<a href="{e(a["page"])}">{e(a["name"] or a["id"])}</a><span class="meta"><code>{e(a["id"])}</code>'
                     + (f' · {e(t["arm_vendor"])} <code>{e(a["vendor"])}</code>' if a.get("vendor") and a["vendor"] != b.get("vendor") else "") + '</span>'),
                    (t["support"], e(support(a["support"], lang))),
                    (t["maintainers"], e(maint)),
                    (t["branches"], self.branch_lines(t, a["branches"])),
                ]))
            armbian = "".join(blocks)
        else:
            armbian = f'<p>{e(t["no_armbian"])}</p>'

        summary = self.with_photo(t, summary, photo, b["model"] or b["id"])
        feats_all = self.d["features"][b["soc_family"]]
        title = b["model"] or b["id"]
        # a model name several trees share (Google Scarlet x3) takes its tree's name
        if sum(1 for x in self.d["boards"] if (x["model"] or x["id"]) == title) > 1:
            title = f'{title} ({b["id"]})'
        buttons = self.board_buttons(lang, rel, b["id"], b["model"] or b["id"], self.chip(b["soc"]))
        self.feed_link = (f'{self.up(lang, rel)}{self.page_path(lang, "feed/")}{b["id"]}.xml', t["feed_title"].format(model=b["model"] or b["id"]))
        body = self.head(title, t["board_sub"].format(soc=self.chip(b["soc"]), since=self.since(lang, b["first_tag"], b.get("first_tag_exact"))), action=buttons) + self.card("summary", t["summary"], summary) \
            + self.card("profile", t["prof"], self.profile(lang, b)) \
            + (self.card("io", t["io"], self.interfaces(lang, b)) if b.get("io") else "") \
            + self.card("life", t["life"], self.lifecycle(lang, b)) \
            + self.card("armbian", t["armbian"], armbian) \
            + (self.card("openwrt", t["ow"], self.openwrt_card(lang, b)) if b.get("openwrt") else "") \
            + self.card("features", t["features"], matrix)
        # Mainline and Armbian, side by side
        arm = max(b["armbian"], key=lambda a: sum(1 for v in a["branches"].values() if v.get("features")), default=None)
        # every Armbian board on this tree gets its columns, the one judged on
        # most branches first; another board's branch is shown only when it
        # ships a different tree (BPI-M7's own dtb on the Sige7 page)
        cols, shown = [], set()
        for rec in sorted(b["armbian"], key=lambda a: a is not arm):
            for br, v in sorted(rec.get("branches", {}).items(), key=lambda kv: branch_key(kv[0])):
                if not v.get("features") or (br, v.get("dtb")) in shown:
                    continue
                shown.add((br, v.get("dtb")))
                extra = rec is not arm
                cols.append((f"{br}-{rec['id']}" if extra else br,
                             {**v, "_label": f"Armbian {br}" + (f" · {rec.get('name') or rec['id']}" if extra else "")}))
        # each OpenWrt target that builds this tree, judged the same way
        # (openwrt.judge): mainline at the target's kernel, its patches and
        # own trees over it, drivers its kernel config does not turn off
        ow_cols = [(f"openwrt-{tg.replace('/', '-')}",
                    {"features": r["features"], "mainline_tag": r["base"], "kernel": r["base"].removeprefix("v"),
                     "_label": f"OpenWrt {tg}", "_openwrt": True})
                   for tg, r in sorted((b.get("openwrt_judged") or {}).items())]
        has_arm = bool(cols)
        cols += ow_cols
        vs_title = t["vs_both"] if has_arm and ow_cols else t["vs_openwrt"] if ow_cols else t["vs_armbian"]
        vs = ""
        if cols:
            def vcell(lvl, differs, why=None, na=False, gap=False, overlay=None):
                if lvl is None or lvl == "absent":
                    # a vendor tree that lacks the node mainline has is written
                    # another way, not known to lack the feature; a mainline-
                    # based tree that lacks it really has no node (gap)
                    if na or gap:
                        text = e(t["vs_na"] if na else t["no_node"])
                        if why:  # links to which node it lacks, as Partial links to its reason
                            text = f'<a class="why-link" href="#{e(why)}" title="{e(t["why_link"])}">{text}</a>'
                        title = f' title="{e(t["vs_na_title"])}"' if na else ""
                        return f'<td class="pf-v6-c-table__td level-na{" differs" if gap else ""}"{title}>{text}</td>'
                    return '<td class="pf-v6-c-table__td"></td>'
                icon = f'<span class="status-icon">{LEVEL_ICON[lvl]}</span>' if lvl in LEVEL_ICON else ""
                mark = f' title="{e(t["vs_differs"])}"' if differs else ""
                text = e(t["levels"][lvl])
                if lvl == "partial" and why:  # a click goes to the reason, which lights up
                    text = f'<a class="why-link" href="#{e(why)}" title="{e(t["why_link"])}">{text}</a>'
                # described once one of the board's own overlays is loaded (a screen)
                if overlay:
                    text += f'<span class="meta">{e(t["vs_by_overlay"].format(o=overlay))}</span>'
                return f'<td class="pf-v6-c-table__td level-{e(lvl)}{" differs" if differs else ""}"{mark}>{icon}{text}</td>'
            tags = self.d["sources"]["kernel_tags"]

            def level_at(feat: dict, tag: str | None) -> str:
                """Mainline's level for this board at a release, from its changes."""
                if tag not in tags:
                    return feat["level"]
                lvl = "absent"
                for t_, l_ in feat.get("changes", []):
                    if tags.index(t_) <= tags.index(tag):
                        lvl = l_
                return lvl

            def ref_tag(v: dict) -> str | None:
                # a board newer than the branch's base (Armbian carries its
                # tree back) is held against mainline as the board arrived
                base = v.get("mainline_tag")
                if base in tags and b["first_tag"] in tags and tags.index(b["first_tag"]) > tags.index(base):
                    return b["first_tag"]
                return base

            vrows = []
            for f in feats:
                ml = b["features"][f["id"]]["level"]
                cells, any_diff = "", False
                for br, v in cols:
                    lv = v["features"].get(f["id"])
                    # edge and current are held against mainline at their own
                    # base release; a vendor kernel against the latest
                    ref = ml if v.get("vendor_kernel") else level_at(b["features"][f["id"]], ref_tag(v))
                    na = bool(v.get("vendor_kernel")) and (lv or "absent") == "absent" and ref != "absent"
                    d = (lv or "absent") != ref and not na
                    any_diff |= d
                    has_why = f["id"] in v.get("problems", {})
                    gap = not na and has_why and (lv or "absent") == "absent" and ref != "absent"
                    cells += vcell(lv, d, f'why-{br}-{f["id"]}' if has_why else None, na, gap, (v.get("by_overlay") or {}).get(f["id"]))
                ml_cell = vcell(ml, False, "why-mainline-" + f["id"])
                vrows.append(f'<tr class="pf-v6-c-table__tr"{" data-differs" if any_diff else ""}><th class="pf-v6-c-table__th pf-v6-c-table__sticky-cell pf-m-border-right" scope="row">{e(fname(f, lang))}</th>'
                             f'{ml_cell}{cells}</tr>')
            def branch_head(br: str, v: dict) -> str:
                # one line each: the kernel, then for vendor kernels the note;
                # pf-m-wrap lets them wrap instead of being cut short
                hints = [t["kernel"].format(v=v.get("kernel") or "")] + ([t["vs_vendor_note"]] if v.get("vendor_kernel") else
                                                                          [t["vs_against"].format(tag=v["mainline_tag"])] if v.get("mainline_tag") else [])
                if v.get("overlays"):
                    hints.append(t["vs_overlays"].format(o=", ".join(v["overlays"])))
                return (f'<th class="pf-v6-c-table__th pf-m-wrap" scope="col">{e(v["_label"])}'
                        + "".join(f'<span class="hint">{e(h)}</span>' for h in hints) + '</th>')
            vhead = (f'<th class="pf-v6-c-table__th pf-m-wrap" scope="col">{e(t["mainline_col"].format(tag=self.tag))}</th>'
                     + "".join(branch_head(br, v) for br, v in cols))
            dtb = ", ".join(sorted({v["dtb"] for _, v in cols if v.get("dtb")}))
            vs = ((f'<p class="card-note">{e(t["vs_note"].format(dtb=dtb))}</p>' if has_arm else "")
                  + (f'<p class="card-note">{e(t["vs_note_ow"])}</p>' if ow_cols else "")
                  + (f'<div class="pf-v6-c-check vs-filter"><input class="pf-v6-c-check__input" type="checkbox" id="vs-only-diff">'
                     f'<label class="pf-v6-c-check__label" for="vs-only-diff">{e(t["vs_only_diff"])}</label></div>'
                     if any(" data-differs" in r for r in vrows) else f'<p class="card-note">{e(t["vs_no_diff"])}</p>')
                  + f'<div class="pf-v6-c-scroll-outer-wrapper matrix-wrap"><div class="pf-v6-c-scroll-inner-wrapper">'
                  f'<table class="pf-v6-c-table pf-m-compact matrix vs-table" id="vs-table" aria-label="{e(vs_title)}">'
                  f'<thead class="pf-v6-c-table__thead"><tr class="pf-v6-c-table__tr"><th class="pf-v6-c-table__th pf-v6-c-table__sticky-cell pf-m-border-right" scope="col">{e(t["col_feature"])}</th>{vhead}</tr></thead>'
                  f'<tbody class="pf-v6-c-table__tbody">{"".join(vrows)}</tbody></table></div></div>')
            # the reason behind each Armbian Partial, in a card of its own as
            # Notes is for mainline; vendor kernels get the wording that says
            # their tree is written another way (judge.PROBLEM_TEXT_VENDOR)
            why = [(f'why-{br}-{f["id"]}', f'{v["_label"]} · {fname(f, lang)}',
                    t["list_sep"].join(describe(p, lang, vendor=bool(v.get("vendor_kernel"))) for p in v["problems"][f["id"]]))
                   for br, v in cols for f in feats if f["id"] in v.get("problems", {})]
            # a branch Armbian builds that ships no tree for this board is said,
            # not silently left out
            nodt = sorted({br for rec in b["armbian"] for br, v in rec.get("branches", {}).items()
                           if v.get("package") and not v.get("features")} - {br for br, _ in cols}, key=branch_key)
            if nodt:
                vs += f'<p class="card-note">{e(t["vs_no_tree"].format(branches=t["list_sep"].join(nodt)))}</p>'
            body += self.card("vs-armbian", vs_title, vs)
            if why:
                body += self.card("vs-why", t["vs_partial"], f'<p class="card-note">{e(t["vs_partial_note"])}</p>{self.kv_targets(why)}')

        prow = []
        for p in b.get("peripherals", []):
            if p["match"] == "driver":
                drv = f'<span class="status-icon ok">{LEVEL_ICON["described"]}</span>{e(t["drv_since"].format(tag=p["driver_since"]))}'
            elif p["match"] == "id":
                drv = f'<span class="status-icon ok">{LEVEL_ICON["described"]}</span>{e(t["drv_id"])}'
            elif p["match"] == "bus":
                drv = f'<span class="status-icon ok">{LEVEL_ICON["described"]}</span>{e(t["drv_bus"])}'
            else:
                drv = f'<span class="status-icon warn">{LEVEL_ICON["partial"]}</span>{e(t["drv_none"])}'
            prow.append(f'<tr class="pf-v6-c-table__tr"><td class="pf-v6-c-table__td" data-label="{e(t["col_chip"])}"><code>{e(p["compatible"])}</code></td>'
                        f'<td class="pf-v6-c-table__td" data-label="{e(t["col_node"])}">{e(p["name"])}<span class="meta">{e(p["path"].rsplit("/", 2)[-2] if p["path"].count("/") >= 2 else p["bus"])}</span></td>'
                        f'<td class="pf-v6-c-table__td nowrap-md" data-label="{e(t["col_enabled"])}">{e(t["yes"] if p["enabled"] else t["no"])}</td>'
                        f'<td class="pf-v6-c-table__td nowrap-md" data-label="{e(t["col_driver_status"])}">{drv}</td></tr>')
        pth = "".join(f'<th class="pf-v6-c-table__th" scope="col">{e(t[c])}</th>' for c in ["col_chip", "col_node", "col_enabled", "col_driver_status"])
        periph = (f'<p class="card-note">{e(t["peripherals_note"].format(tag=self.tag))}</p>'
                  f'<table class="pf-v6-c-table pf-m-compact pf-m-grid-md feature-table" aria-label="{e(t["peripherals"])}">'
                  f'<thead class="pf-v6-c-table__thead"><tr class="pf-v6-c-table__tr">{pth}</tr></thead>'
                  f'<tbody class="pf-v6-c-table__tbody">{"".join(prow)}</tbody></table>') if prow else ""
        if periph:
            body += self.card("peripherals", t["peripherals"], periph, str(len(prow)))
        rail_items = [("summary", t["summary"]), ("profile", t["prof"])] + ([("io", t["io"])] if b.get("io") else []) + [("life", t["life"]), ("armbian", t["armbian"])] + ([("openwrt", t["ow"])] if b.get("openwrt") else []) + [ ("features", t["features"])]
        if vs:
            rail_items.append(("vs-armbian", vs_title))
            if 'id="vs-why"' in body:
                rail_items.append(("vs-why", t["vs_partial"]))
        if periph:
            rail_items.append(("peripherals", t["peripherals"]))
        pads, n_pads = self.pads_card(lang, b)
        if pads:
            body += self.card("pads", t["pads_card"], pads, str(n_pads))
            rail_items.append(("pads", t["pads_card"]))
        # a badge for the board's README, linking back here
        page_url = SITE_URL + self.page_path("en", f"board/{b['id']}/")
        badge_url = f"{SITE_URL}badge/{b['id']}.svg"
        md = f"[![{t['badge_alt'].format(model=b['model'] or b['id'])}]({badge_url})]({page_url})"
        badge = (f'<p class="card-note">{e(t["badge_note"])}</p>'
                 f'<p class="badge-row"><img src="{e(self.up(lang, rel))}badge/{e(b["id"])}.svg" alt="{e(self.badge_result(lang, b))}">'
                 f'<span>{e(self.badge_result(lang, b))}</span></p>'
                 f'<pre class="badge-code"><code>{e(md)}</code></pre>')
        if notes:
            body += self.card("notes", t["notes"], f'<p class="card-note">{e(t["partial_notes"].format(tag=self.tag))}</p>{self.kv_targets(notes)}')
            rail_items.append(("notes", t["notes"]))
        # what linux-next changes for this board: a preview, marked as one
        nx = (self.d.get("next") or {})
        nxc = nx.get("boards", {}).get(b["id"])
        if nxc:
            fmap = {f["id"]: f for f in feats_all}
            rows = [(fname(fmap[c["feature"]], lang) if c["feature"] in fmap else c["feature"],
                     f'{t["levels"][c["from"]] or t["no_node"]} → {t["levels"][c["to"]] or t["no_node"]}') for c in nxc]
            body += self.card("next", t["next_title"], f'<p class="card-note">{e(t["next_note"].format(tag=nx["tag"], latest=self.tag))}</p>'
                              + self.kv([(k, e(v)) for k, v in rows]))
            rail_items.append(("next", t["next_title"]))
        dtf = self.dt_files(lang, rel, b)
        if dtf:
            body += self.card("dt-files", t["dt_files"], dtf)
            rail_items.append(("dt-files", t["dt_files"]))
        pc = self.patch_card(lang, b)
        if pc:
            body += self.card("patches", t["pt"], pc, str(len(b["patches"])))
            rail_items.append(("patches", t["pt"]))
        dpc = self.patch_card(lang, b, "driver_patches")
        if dpc:
            body += self.card("driver-patches", t["dpt"], dpc, str(len(self.dp["boards"][b["id"]])))
            rail_items.append(("driver-patches", t["dpt"]))
        opc = self.patch_card(lang, b, "openwrt_patches")
        if opc:
            body += self.card("openwrt-patches", t["opt"], opc, str(len(b["openwrt_patches"])))
            rail_items.append(("openwrt-patches", t["opt"]))
        sc = self.socc_card(lang, b)
        if sc:
            body += self.card("source-check", t["sc_card"], sc, str(len(self.source_errors(b))))
            rail_items.append(("source-check", t["sc_card"]))
        body += self.card("badge", t["badge"], badge)
        # report a problem with this board: each issue form, its board filled in
        def issue(template: str, kind: str) -> str:
            return self.issue_url(b, template, kind)
        report = (f'<p class="card-note">{e(t["report_note"])}</p><div class="report-actions">'
                  f'<a class="pf-v6-c-button pf-m-secondary" href="{e(issue("wrong-data.yml", "data"))}"><span class="pf-v6-c-button__text">{e(t["report_data"])}</span></a>'
                  f'<a class="pf-v6-c-button pf-m-secondary" href="{e(issue("hardware-report.yml", "hardware"))}"><span class="pf-v6-c-button__text">{e(t["report_hw"])}</span></a></div>')
        body += self.card("report", t["report_title"], report)
        rail_items.append(("report", t["report_title"]))
        rail_items.append(("badge", t["badge"]))
        feats = b["features"]
        desc = t["meta_board"].format(model=title, soc=self.chip(b["soc"]), tag=self.tag, since=self.since(lang, b["first_tag"], b.get("first_tag_exact")),
                                      n=sum(1 for v in feats.values() if v["level"] == "described"), total=len(feats))
        branches = {br: (v.get("kernel") or "") for r in b.get("armbian") or [] for br, v in r.get("branches", {}).items()}
        if branches:
            bl = branch_list(branches)
            desc += t["meta_armbian"].format(branches=bl.replace(", ", "，") if lang == "zh" else bl)
        # Armbian's photo of the board makes the card when there is one.
        image = (photo, 272, 153, title) if photo else None
        self.write(lang, rel, self.shell(lang, rel, title, body, rail=self.rail(lang, rail_items),
                                         description=desc, image=image))

    def armbian_matrix(self, lang: str, rel: str, branch: str, boards: list, feats: list, head_cells: str) -> str:
        """The SoC matrix again, from one Armbian branch's own kernel package."""
        t = T[lang]
        rows = []
        for b in boards:
            v = next((r["branches"][branch] for r in b.get("armbian") or []
                      if branch in r.get("branches", {}) and r["branches"][branch].get("features")), None)
            if v is None:
                continue
            link = self.href(lang, rel, f"board/{b['id']}/")
            cells = "".join(self.level_cell(lang, v["features"].get(f["id"])) for f in feats)
            rows.append(f'<tr class="pf-v6-c-table__tr"><th class="pf-v6-c-table__th pf-v6-c-table__sticky-cell pf-m-border-right" scope="row">'
                        f'<a href="{e(link)}">{e(b["model"] or b["id"])}</a><span class="hint">{e(self.name_hint(b))}</span></th>'
                        f'<td class="pf-v6-c-table__td">{e(v.get("kernel") or "")}</td>{cells}</tr>')
        if not rows:
            return f'<p class="card-note">{e(t["armbian_view_none"].format(branch=branch))}</p>'
        return (f'<p class="card-note">{e(t["armbian_view_note"].format(branch=branch))}</p>{self.legend(lang, release=False)}'
                f'<div class="pf-v6-c-scroll-outer-wrapper matrix-wrap"><div class="pf-v6-c-scroll-inner-wrapper">'
                f'<table class="pf-v6-c-table pf-m-compact matrix" aria-label="{e(t["src_branch"].format(branch=branch))}">'
                f'<thead class="pf-v6-c-table__thead"><tr class="pf-v6-c-table__tr"><th class="pf-v6-c-table__th pf-v6-c-table__sticky-cell pf-m-border-right" scope="col">{e(t["col_board"])}</th>'
                f'<th class="pf-v6-c-table__th" scope="col">{e(t["col_kernel"])}</th>{head_cells}</tr></thead>'
                f'<tbody class="pf-v6-c-table__tbody">{"".join(rows)}</tbody></table></div></div>')

    def view_switch(self, lang: str, key: str, views: list[tuple[str, str, str]]) -> str:
        """A PatternFly toggle group over panels; without script only the first shows."""
        t = T[lang]
        btns = "".join(
            f'<div class="pf-v6-c-toggle-group__item"><button class="pf-v6-c-toggle-group__button{" pf-m-selected" if i == 0 else ""}" type="button"'
            f' aria-pressed="{"true" if i == 0 else "false"}" data-view="{e(k)}"><span class="pf-v6-c-toggle-group__text">{e(label)}</span></button></div>'
            for i, (k, label, _) in enumerate(views))
        panels = "".join(f'<div class="view-panel" data-panel="{e(k)}"{"" if i == 0 else " hidden"}>{html}</div>'
                         for i, (k, _, html) in enumerate(views))
        return (f'<div class="view-switch" data-views="{e(key)}"><div class="pf-v6-c-toggle-group pf-m-compact" role="group" aria-label="{e(t["src_view"])}">{btns}</div>'
                f'{panels}</div>')

    def dt_files(self, lang: str, rel: str, b: dict) -> str:
        """The #include tree (includes.py) and the boards each .dtsi is shared with."""
        t, users = T[lang], self.d.get("dtsi_users") or {}
        tree = b.get("includes")
        if not tree:
            return ""
        base = b["dts_url"].replace(b["dts"].removeprefix("arch/arm64/boot/dts/"), "{}")
        names = {x["id"]: x["model"] or x["id"] for x in self.d["boards"]}
        family = {x["id"] for x in self.d["boards"] if x["soc_family"] == b["soc_family"]}

        def item(node, top=False):
            f, kids = node
            n = len(users.get(f, []))
            hint = "" if top else f'<span class="meta">{e(t["dt_users"].format(n=n))}</span>'
            sub = f'<ul class="dt-tree">{"".join(item(k) for k in kids)}</ul>' if kids else ""
            return f'<li><a href="{e(base.format(f))}"><code>{e(f.rsplit("/", 1)[-1])}</code></a>{hint}{sub}</li>'

        out = (f'<p class="card-note">{e(t["dt_files_note"].format(tag=self.tag))}</p>'
               f'<ul class="dt-tree dt-root">{item(tree, True)}</ul>')
        # the boards behind each shared file: those that are not simply every
        # board of the SoC family (that is what the SoC's own .dtsi is)
        rows = []
        seen = set()

        def walk(node):
            for k in node[1]:
                f = k[0]
                u = users.get(f, [])
                if f not in seen and len(u) > 1:
                    seen.add(f)
                    if set(u) == family:
                        v = e(t["dt_all_family"].format(soc=self.soc_name(b["soc_family"])))
                    elif set(u) > family:
                        v = e(t["dt_all_family_more"].format(n=len(u), soc=self.soc_name(b["soc_family"])))
                    else:
                        others = [x for x in u if x != b["id"]]
                        v = t["list_sep"].join(f'<a href="{e(self.href(lang, rel, f"board/{x}/"))}">{e(names.get(x, x))}</a>' for x in others)
                        if len(others) > 8:  # a long list stays folded until asked for
                            v = f'<details class="dt-more"><summary>{e(t["dt_users"].format(n=len(others)))}</summary>{v}</details>'
                    rows.append((f.rsplit("/", 1)[-1], v))
                walk(k)
        walk(tree)
        if rows:
            out += f'<h3 class="dt-shared">{e(t["dt_shared"])}</h3>' + self.kv(rows)
        return out

    PROFILE = {"display": ["hdmi", "hdmi1", "hdmi_audio", "dp", "edp", "dsi", "hdmi_rx"], "graphics": ["gpu", "npu"],
               "video": ["vdec", "venc", "camera"], "storage": ["emmc", "sd", "sd_sdio", "sd_emmc", "mmc", "ufs", "sata", "spi_flash"],
               "network": ["ethernet", "sdio_wifi"], "io": ["usb3", "usb2", "usb_otg", "usbc_pd", "pcie", "pcie2", "pcie3"],
               "board": ["rtc", "thermal", "adc", "rng", "audio_codec"]}

    def mesa_text(self, lang: str, soc: str, fid: str, driver: str, model: str | None) -> str:
        """When Mesa took this GPU or NPU, from mesa.py's reading of its releases."""
        t, m = T[lang], self.d.get("mesa") or {}
        first = min(m.values(), key=lambda v: tuple(int(x) for x in v[5:].split(".")), default=None)
        short = lambda tag: tag.removeprefix("mesa-").removesuffix(".0")
        if fid == "gpu":
            # the kernel driver -> Mesa's: Adreno on msm is freedreno
            key = model if driver in ("panfrost", "panthor") else {"msm": "freedreno"}.get(driver, driver) \
                if driver in ("lima", "etnaviv", "msm", "v3d", "vc4") else None
            if key and key in m:
                name = model or {"msm": "Adreno", "v3d": "V3D", "vc4": "VideoCore IV"}.get(driver, driver)
                return (t["drv_mesa_first"] if m[key] == first else t["drv_mesa"]).format(v=short(m[key]), model=name)
        if fid == "npu":
            key, via = ("rocket", "rocket") if driver == "rocket" else ("teflon", "Teflon") if driver == "etnaviv" else (None, None)
            if key and key in m:
                return t["drv_mesa_npu"].format(v=short(m[key]), via=via)
        return ""

    def drivers_text(self, lang: str, soc: str, fids: tuple, model: str | None = None) -> str:
        t = T[lang]
        items = self.driver_items(lang, soc, fids, model)
        if not items:
            return ""
        text = t["drv_line"].format(items=t["list_sep"].join(items))
        if any(f in fids for f in ("vdec", "venc")):
            text = text.removesuffix("。").removesuffix(".") + ("；" if lang == "zh" else "; ") + t["drv_video"] + ("。" if lang == "zh" else ".")
        return text

    def driver_items(self, lang: str, soc: str, fids: tuple, model: str | None = None) -> list[str]:
        t = T[lang]
        acc = (self.d.get("accel") or {}).get(soc, {})
        what = {"gpu": "GPU", "npu": "NPU", "vdec": t["spec_rows"]["vdec"].removesuffix("器").removesuffix("s"), "venc": t["spec_rows"]["venc"].removesuffix("器").removesuffix("s")}
        items = []
        for fid in fids:
            names = list(dict.fromkeys(x["driver"] for x in acc.get(fid, [])))
            if not names:
                continue
            item = t["drv_item"].format(what=what[fid], driver="、".join(names) if lang == "zh" else ", ".join(names))
            mt = self.mesa_text(lang, soc, fid, names[0], model)
            items.append(item + (f"（{mt}）" if lang == "zh" else f" ({mt})") if mt else item)
        return items

    def gpu_model(self, b: dict) -> str | None:
        spec = self.board_spec(b)
        m = (spec.get("gpu") or {}).get("model") or ""
        return m if re.fullmatch(r"Mali-[TG]\d+", m) else None

    def profile(self, lang: str, b: dict) -> str:
        """Each category's facts in words, from the board's own data; no score."""
        t, tags = T[lang], self.d["sources"]["kernel_tags"]
        names = {f["id"]: fname(f, lang) for f in self.d["features"][b["soc_family"]]}
        missing = {m["feature"]: m["branches"] for m in (b.get("coverage") or {}).get("missing", [])}
        sep = t["list_sep"]
        rows = []
        for cat, ids in self.PROFILE.items():
            ids = [i for i in ids if i in b["features"]]
            if not ids:
                continue
            by = {"described": [], "partial": [], "disabled": [], "absent": []}
            for i in ids:
                st = b["features"][i]
                if st["level"] == "described" and st.get("since"):
                    if st["since"] == tags[0]:
                        by["described"].append(t["prof_since_first"].format(name=names[i], tag=st["since"]))
                    else:
                        by["described"].append(t["prof_since"].format(name=names[i], tag=st["since"], n=len(tags) - tags.index(st["since"])))
                else:
                    by.setdefault(st["level"], []).append(names[i])
            lines = [t[k].format(items=sep.join(by[lv])) for lv, k in (("described", "prof_described"), ("partial", "prof_partial"),
                                                                     ("disabled", "prof_off"), ("absent", "prof_none")) if by.get(lv)]
            arm = [t["prof_arm_item"].format(name=names[i], branches=sep.join(sorted(missing[i], key=branch_key))) for i in ids if i in missing]
            drv = {"graphics": ("gpu", "npu"), "video": ("vdec", "venc")}.get(cat)
            if drv:
                dt = self.drivers_text(lang, b["soc_family"], drv, self.gpu_model(b))
                if dt:
                    lines.append(dt)
            if arm:
                lines.append(t["prof_armbian"].format(items=sep.join(arm)))
            rows.append((t["prof_cats"][cat], "<br>".join(e(l) for l in lines)))
        rows.append((t["prof_cats"]["validation"], self.kci_line(lang, b["kernelci"]) if b.get("kernelci") else e(t["prof_no_kci"])))
        return f'<p class="card-note">{e(t["prof_note"].format(tag=self.tag))}</p>' + self.kv(rows)

    def interfaces(self, lang: str, b: dict) -> str:
        """PCIe lanes and generation, Ethernet mode and speed, USB controllers (spec.board_io)."""
        t, io = T[lang], b.get("io")
        if not io:
            return ""

        def counted(items):
            c: dict[str, int] = {}
            for x in items:
                c[x] = c.get(x, 0) + 1
            return t["list_sep"].join(t["io_count"].format(n=n, what=x) if n > 1 else x for x, n in c.items())

        def pcie(p):
            return " ".join(x for x in [f'x{p["lanes"]}' if p["lanes"] else "", f'Gen {p["gen"]}' if p["gen"] else ""] if x) or "PCIe"

        def eth(x):
            speed = (t["io_gbps"].format(n=f'{x["mbps"] / 1000:g}') if x["mbps"] >= 1000 else t["io_mbps"].format(n=x["mbps"])) if x["mbps"] else ""
            return " ".join(v for v in [(x["mode"] or "").upper(), speed] if v)

        def usb(u):
            bits = [t["io_roles"].get(u["role"], u["role"]) if u["role"] else ""] + ([t["io_usb2speed"]] if u["speed"] == "high-speed" else [])
            return " ".join(x for x in bits if x) or "USB"

        rows = []
        for k, fmt in (("pcie", pcie), ("ethernet", eth), ("usb3", usb), ("usb2", None)):
            items = io.get(k, [])
            if not items:
                v = e(t["io_none"])
            elif fmt is None:
                v = e(str(len(items)))
            else:
                v = e(counted(fmt(x) for x in items))
            nodes = "\n".join(x["node"] for x in items)
            rows.append((t["io_rows"][k], f'<span title="{e(nodes)}">{v}</span>{node_src(nodes.split(chr(10)))}' if nodes else v))
        return f'<p class="card-note">{e(t["io_note"].format(tag=self.tag))}</p>{self.nodes_switch(lang, "io")}' + self.kv(rows)

    def nodes_switch(self, lang: str, key: str) -> str:
        """A switch that writes each value's device tree nodes under it: the
        hover title says them too, but a phone has no hover."""
        t = T[lang]
        return (f'<div class="pf-v6-c-check nodes-switch"><input class="pf-v6-c-check__input" type="checkbox" id="nodes-{key}" data-show-nodes>'
                f'<label class="pf-v6-c-check__label" for="nodes-{key}">{e(t["show_nodes"])}</label></div>')

    def activity(self, lang: str, date: str | None) -> str:
        """A list's last activity: the day, or only the month once it has
        been quiet for six months (a day says less than how long ago)."""
        if not date:
            return ""
        import datetime as _dt
        try:
            d = _dt.date.fromisoformat(date[:10])
            now = _dt.date.fromisoformat(self.d["generated"][:10])
        except ValueError:
            return date
        if (now - d).days < 183:
            return date
        return f"{d.year} 年 {d.month} 月" if lang == "zh" else d.strftime("%B %Y")

    @staticmethod
    def basis_note(t: dict, b: dict) -> str:
        """Why mainline is held against Armbian's patches here."""
        why = (b.get("coverage") or {}).get("no_vendor")
        if why == "shared":
            dtb = next((v["dtb"] for a in b.get("armbian") or [] for v in a.get("branches", {}).values()
                        if v.get("vendor_kernel") and v.get("dtb")), "")
            return t["cov_basis_p_shared"].format(dtb=dtb)
        return t["cov_basis_p_thin"] if why == "thin" else t["cov_basis_p"]

    def badge_result(self, lang: str, b: dict) -> str:
        """What the badge says, written out for the page beside it."""
        t, c = T[lang], b.get("coverage") or {}
        basis = (" " + self.basis_note(t, b)) if c.get("basis") == "patches" else ""
        if c.get("state") == "covers":
            return t["badge_says_covers"].format(tag=self.tag) + basis
        if c.get("state") == "missing":
            names = {f["id"]: fname(f, lang) for f in self.d["features"][b["soc_family"]]}
            return t["badge_says_missing"].format(tag=self.tag, n=len(c["missing"]),
                                                 items=t["list_sep"].join(names.get(m["feature"], m["feature"]) for m in c["missing"])) + basis
        key = "badge_says_since_none" if c.get("state") == "none" or not b.get("armbian") else "badge_says_since"
        return t[key].format(tag=self.tag, since=self.since(lang, b["first_tag"], b.get("first_tag_exact")))

    def badge_md(self, lang: str, b: dict) -> str:
        """The Markdown a README pastes: the badge, linking to the board's page."""
        alt = T[lang]["badge_alt"].format(model=b["model"] or b["id"])
        return f"[![{alt}]({SITE_URL}badge/{b['id']}.svg)]({SITE_URL}{self.page_path(lang, 'board/' + b['id'] + '/')})"

    def use(self, lang: str) -> None:
        """Data and badges: the badge, the feeds, the data files, the forms."""
        t, rel, root = T[lang], "use/", self.up(lang, "use/")
        boards = self.d["boards"]
        pick = [next((b for b in boards if (b.get("coverage") or {}).get("state") == st), None) for st in ("covers", "missing", "unknown")]
        ex = "".join(
            f'<div class="pf-v6-c-description-list__group"><dt class="pf-v6-c-description-list__term"><span class="pf-v6-c-description-list__text">'
            f'<a href="{e(self.href(lang, rel, f"board/{b["id"]}/"))}">{e(b["model"] or b["id"])}</a></span></dt>'
            f'<dd class="pf-v6-c-description-list__description"><div class="pf-v6-c-description-list__text">'
            f'<img src="{e(root)}badge/{e(b["id"])}.svg" alt="{e(t["badge_alt"].format(model=b["model"] or b["id"]))}">'
            f'<pre class="badge-code"><code>{e(self.badge_md(lang, b))}</code></pre>'
            f'</div></dd></div>' for b in pick if b)
        badge = (f'<p>{e(t["use_badge_body"].format(url=SITE_URL + "badge/<board>.svg"))}</p>'
                 f'<h3 class="dt-shared">{e(t["use_badge_ex"])}</h3><dl class="pf-v6-c-description-list pf-m-horizontal kv">{ex}</dl>')
        feed_ex = next((b for b in boards if b["id"] == "rk3588-rock-5b"), boards[0])
        feed = (f'<p>{e(t["use_feed_body"].format(url=SITE_URL + "feed/<board>.xml"))}</p>'
                f'<p><a href="{e(root)}{self.page_path(lang, "feed/")}{e(feed_ex["id"])}.xml">{e(t["feed_title"].format(model=feed_ex["model"] or feed_ex["id"]))}</a></p>')
        size = (self.out / "data/boards.json").stat().st_size if (self.out / "data/boards.json").exists() else 0
        files = {"boards.json": "data/boards.json", "compare-en.json, compare-zh.json": f"data/compare-{lang}.json",
                 "compare-en.json、compare-zh.json": f"data/compare-{lang}.json", "changelog.json": "data/changelog.json",
                 "board/<board>.json": "data/board/rk3588-rock-5b.json", "board/<板子>.json": "data/board/rk3588-rock-5b.json"}
        frows = [(f'<a href="{e(root)}{files[n]}"><code>{e(n)}</code></a>', e(d.format(s=self.d["schema"], size=f"{size / 1048576:.1f} MB")))
                 for n, d in t["use_files_rows"]]
        dl = lambda rows: ('<dl class="pf-v6-c-description-list pf-m-horizontal kv">' + "".join(
            f'<div class="pf-v6-c-description-list__group"><dt class="pf-v6-c-description-list__term"><span class="pf-v6-c-description-list__text">{k}</span></dt>'
            f'<dd class="pf-v6-c-description-list__description"><div class="pf-v6-c-description-list__text">{v}</div></dd></div>' for k, v in rows) + "</dl>")
        data = dl(frows) + f'<p class="card-note">{e(t["use_files_note"]).replace("{repo}", f"""<a href="{e(REPO)}">{e(REPO.removeprefix("https://"))}</a>""")}</p>'
        report = (f'<p>{e(t["use_report_body"])}</p><div class="report-actions">'
                  f'<a class="pf-v6-c-button pf-m-secondary" href="{e(REPO)}/issues/new?template=wrong-data.yml"><span class="pf-v6-c-button__text">{e(t["report_data"])}</span></a>'
                  f'<a class="pf-v6-c-button pf-m-secondary" href="{e(REPO)}/issues/new?template=hardware-report.yml"><span class="pf-v6-c-button__text">{e(t["report_hw"])}</span></a></div>'
                  f'<p class="card-note">{e(t["report_note"])}</p>')
        cards = [("badges", t["use_badge"], badge), ("feeds", t["use_feed"], feed), ("files", t["use_files"], data), ("report", t["use_report"], report)]
        body = self.head(t["use"], "", t["use_sub"]) + "".join(self.card(i, n, c) for i, n, c in cards)
        self.write(lang, rel, self.shell(lang, rel, t["use"], body, rail=self.rail(lang, [(i, n) for i, n, _ in cards]), description=t["use_sub"]))

    def level_at(self, feat: dict, tag: str) -> str:
        """A feature's level for a board at a release, from its changes."""
        tags = self.d["sources"]["kernel_tags"]
        if tag not in tags:
            return feat["level"]
        lvl = "absent"
        for t_, l_ in feat.get("changes", []):
            if tags.index(t_) <= tags.index(tag):
                lvl = l_
        return lvl

    def lifecycle(self, lang: str, b: dict) -> str:
        """Which maintained LTS kernels carry the board, and Armbian's support level."""
        t, tags = T[lang], self.d["sources"]["kernel_tags"]
        lts = self.d.get("lts") or []
        names = {f["id"]: fname(f, lang) for f in self.d["features"][b["soc_family"]]}
        rows = []
        for x in sorted(lts, key=lambda x: [int(p) for p in x["branch"].split(".")], reverse=True):
            tag = "v" + x["branch"]
            if tag not in tags:
                continue  # older than the scan: not judged
            if b["first_tag"] in tags and tags.index(b["first_tag"]) > tags.index(tag):
                v = t["life_no"].format(since=b["first_tag"])
            else:
                less = [names.get(fid, fid) for fid, st in b["features"].items()
                        if st["level"] == "described" and self.level_at(st, tag) != "described"]
                v = (t["life_less"].format(version=x["version"], tag=self.tag, items=t["list_sep"].join(less)) if less
                     else t["life_same"].format(version=x["version"], tag=self.tag))
            rows.append((t["life_lts"].format(branch=x["branch"]), e(v)))
        rows.append((t["life_armbian"], e(t["list_sep"].join(f'{a["name"] or a["id"]}: {support(a["support"], lang)}' for a in b["armbian"]))
                     if b["armbian"] else e(t["life_no_armbian"])))
        return f'<p class="card-note">{e(t["life_note"])}</p>' + self.kv(rows)

    def shared_name(self, b: dict) -> bool:
        """Several trees with this model name (Raspberry Pi 5 and its D0 tree)."""
        if not hasattr(self, "_names"):
            from collections import Counter
            self._names = Counter(x["model"] or x["id"] for x in self.d["boards"])
        return self._names[b["model"] or b["id"]] > 1

    def name_hint(self, b: dict) -> str:
        """The line under a board's name: its tree where the name is shared, else its SoC."""
        return b["id"] if self.shared_name(b) else self.chip(b["soc"])

    def openwrt_card(self, lang: str, b: dict) -> str:
        t, ds = T[lang], b.get("openwrt") or []
        if not ds:
            return ""
        rows = "".join(
            f'<tr class="pf-v6-c-table__tr"><td class="pf-v6-c-table__td" data-label="{e(t["ow_cols"][0])}">'
            f'<a href="{e(d["url"])}">{e((d["vendor"] + " " + d["model"]).strip() or d["id"])}</a><span class="hint ow-id"><code>{e(d["id"])}</code></span></td>'
            f'<td class="pf-v6-c-table__td" data-label="{e(t["ow_cols"][1])}"><code class="nowrap">{e(d["target"])}</code></td>'
            f'<td class="pf-v6-c-table__td nowrap-md" data-label="{e(t["ow_cols"][2])}">{e(t["ow_kernel"].format(v=d["kernel"] or ""))}</td>'
            f'<td class="pf-v6-c-table__td" data-label="{e(t["ow_cols"][3])}">{e(t["ow_own"] if d["own_tree"] else t["ow_mainline"])}</td></tr>'
            for d in ds)
        th = "".join(f'<th class="pf-v6-c-table__th" scope="col">{e(c)}</th>' for c in t["ow_cols"])
        return (f'<p class="card-note">{e(t["ow_note"])}</p><table class="pf-v6-c-table pf-m-compact pf-m-grid-md" aria-label="OpenWrt">'
                f'<thead class="pf-v6-c-table__thead"><tr class="pf-v6-c-table__tr">{th}</tr></thead><tbody class="pf-v6-c-table__tbody">{rows}</tbody></table>')

    def patch_card(self, lang: str, b: dict, key: str = "patches") -> str:
        """A distribution's device tree patches for this board's files and
        where each stands (patches.py): Armbian's (key "patches") or
        OpenWrt's ("openwrt_patches")."""
        t = T[lang]
        drv = key == "driver_patches"
        ps = (self.dp.get("boards", {}).get(b["id"]) if drv else b.get(key)) or []
        ow = key == "openwrt_patches"
        if not ps:
            return ""
        order = {"release": 0, "next": 1, "list": 2, "unasked": 3, "none": 4}

        def status(st, p_subject, p_files=(), p_new=()):
            # a driver patch names whole paths; a device tree one, paths under arch/arm64/boot/dts
            full = (lambda f: f) if drv else (lambda f: f"arch/arm64/boot/dts/{f}")
            w = st.get("where")

            def link(text, url):
                return f'<a href="{e(url)}">{e(text)}</a>' if url else e(text)
            if w in ("release", "next"):
                if st.get("since"):  # the release it arrived in, not just the newest one it is in
                    st = {**st, "tag": t["pt_since_earlier" if st.get("since_or_earlier") else "pt_since"].format(tag=st["since"]),
                          "_ref": st["since"]}
                if st.get("how") == "list":  # the list's version is in, Armbian's copy no longer applies as is
                    return link(t["pt_" + w + "_list"].format(tag=st["tag"], v=st.get("version") or 1), st.get("url"))
                repo = NEXT_GIT if w == "next" else MAINLINE_GIT
                ref = st.get("_ref") or st["tag"]
                if st.get("how") == "file":  # a file the patch adds, as that tree has it
                    added = list(p_new) or list(p_files)
                    url = f'{repo}/tree/{full(added[0])}?h={ref}' if added else None
                    return link(t[f"pt_{w}_file"].format(tag=st["tag"]), url)
                # the commits to the patch's file up to that tag, this one near
                # the top (a search of the whole log by title takes git.kernel.org
                # most of a minute: browsers give up)
                url = f'{repo}/log/{full(p_files[0])}?h={ref}' if p_files else None
                return link(t[f"pt_{w}"].format(tag=st["tag"]), url)
            if w == "list":
                # first line: where the patch stands now, in the series' newest
                # version when it is there; second: how that differs from the
                # copy carried here, as facts
                now, mine_v = st.get("now"), st.get("version") or 1
                vs = st.get("versions") or [mine_v]
                # the versions whose content this copy has, or the one its subject matched
                mine = t["pt_same" if st.get("match") == "content" else "pt_subject_only"].format(
                    vs=t["pt_and"].join(f"v{v}" for v in vs))
                cur = now or st
                out = link(t["pt_list"].format(v=cur.get("version") or 1, state=cur.get("state") or "", date=self.activity(lang, cur.get("date"))), cur.get("url"))
                note, url = "", None
                if now is None and (st.get("latest") or {}).get("version"):
                    lt = st["latest"]
                    note, url = t["pt_gone"].format(v=lt["version"], date=lt.get("date") or "", mine=mine), lt.get("url")
                elif now and now.get("match") == "files":
                    note = t["pt_files"].format(v=now["version"], s=now.get("name") or "", mine=mine)
                elif now and _norm_subject(now.get("name") or "") != _norm_subject(p_subject):
                    note = t["pt_reworded"].format(s=now.get("name") or "")
                elif now and (now.get("version") not in vs or st.get("match") != "content"):
                    note = t["pt_carried"].format(mine=mine)
                if note and url is None and now and st.get("url") and now.get("version") not in vs:
                    url = st["url"]  # the copy carried here, on the list
                return out + (f'<span class="meta">{link(note, url)}</span>' if note else "")
            if w == "unasked":
                return e(t["pt_unasked"])
            return e(t["opt_none" if ow else "pt_none"])

        meta = (self.dp.get("meta") if drv else self.d.get("openwrt_patches_meta" if ow else "patches_meta")) or {}
        rev = meta.get("openwrt" if ow else "armbian") or ""

        def name(p):
            # the patch file at the commit read, so which patch it is can be
            # looked up; a file of a whole series names the patch's place in it
            text = e(p["subject"]) if p["subject"] else f'<code>{e(p.get("file") or "")}</code>'
            f = re.sub(r" \(\d+/\d+\)$", "", p.get("file") or "")
            if not (rev and f and p.get("dir")):
                return text
            url = (OPENWRT_BLOB if ow else ARMBIAN_BLOB).format(rev=rev, path=f'{p["dir"]}/{f}')
            return f'<a href="{e(url)}">{text}</a>'
        def rows(ps):
            return "".join(
                f'<tr class="pf-v6-c-table__tr"><td class="pf-v6-c-table__td" data-label="{e(t["pt_cols"][0])}">{name(p)}</td>'
                f'<td class="pf-v6-c-table__td nowrap-md" data-label="{e(t["pt_cols"][1])}">{"<br>".join(f'<span class="nowrap">{e(x)}</span>' for x in p["branches"])}</td>'
                f'<td class="pf-v6-c-table__td" data-label="{e(t["pt_cols"][2])}">{status(p["status"], p["subject"], p.get("files") or (), p.get("new") or ())}</td></tr>'
                for p in sorted(ps, key=lambda p: (order.get(p["status"].get("where"), 9), (p["subject"] or p.get("file") or "").lower())))
        cols = t["opt_cols"] if ow else t["pt_cols"]
        th = "".join(f'<th class="pf-v6-c-table__th" scope="col">{e(c)}</th>' for c in cols)

        def table(ps, label):
            return (f'<table class="pf-v6-c-table pf-m-compact pf-m-grid-md" aria-label="{e(label)}">'
                    f'<thead class="pf-v6-c-table__thead"><tr class="pf-v6-c-table__tr">{th}</tr></thead>'
                    f'<tbody class="pf-v6-c-table__tbody">{rows(ps)}</tbody></table>')
        if not drv:
            return f'<p class="card-note">{e(t["opt_note" if ow else "pt_note"].format(rev=rev))}</p>' + table(ps, t["opt" if ow else "pt"])
        # driver patches: one fold per driver directory, its counts on the fold
        groups: dict[str, list] = {}
        for p in ps:
            groups.setdefault(p.get("group") or "", []).append(p)
        out = f'<p class="card-note">{e(t["dpt_note"].format(rev=rev))}</p>'
        for g, gp in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0])):
            n = {w: sum(1 for p in gp if p["status"].get("where") == w) for w in order}
            counts = t["list_sep"].join(t["dpt_count"][w].format(n=n[w]) for w in order if n[w])
            out += (f'<details class="dp-group"><summary><code>{e(g)}</code><span class="meta">{e(counts)}</span></summary>'
                    + table(gp, g) + '</details>')
        return out

    def board_spec(self, b: dict) -> dict:
        return ((self.d.get("soc_spec") or {}).get("socs", {}).get(b["soc_family"]) or {}).get(b["soc"]) or {}

    @staticmethod
    def cpu_line(t: dict, c: dict) -> str:
        """Cores and top frequency; with no frequency table in the tree, what
        the tree points the CPU to instead (a clock, a performance domain)."""
        if c["max_mhz"]:
            f = t["spec_mhz"].format(ghz=f'{c["max_mhz"] / 1000:.2f}'.rstrip("0").rstrip("."))
        elif c.get("freq_by"):
            f = t["spec_freq_" + c["freq_by"]["prop"].replace("qcom,freq-domain", "performance-domains").replace("-", "_")].format(by=c["freq_by"]["by"])
        else:
            f = t["spec_freq_none"]
        return t["spec_cpu"].format(n=c["count"], core=c["core"]) + f

    @classmethod
    def cpu_lines(cls, lang: str, spec: dict) -> list[str]:
        return [cls.cpu_line(T[lang], c) for c in spec.get("cpu", [])]

    def compare_data(self, lang: str) -> dict:
        """data/compare-<lang>.json: each board's rows already written, so the
        page (site.js) only lays them out."""
        t, boards = T[lang], self.d["boards"]
        fnames: dict[str, str] = {}
        # one row for what maps split differently: RK3588's map has PCIe 3.0
        # and 2.0 apart, RK3576's one PCIe; side by side they are one row,
        # the best level among a board's parts (each board page has them apart)
        merge = {"pcie3": "pcie", "pcie2": "pcie"}
        rank = {"described": 3, "partial": 2, "disabled": 1, "absent": 0}

        def merged(levels: dict, since: dict | None = None) -> dict:
            out = {k: v for k, v in levels.items() if k not in merge}
            parts = [k for k in levels if k in merge or k == "pcie"]
            if parts:
                best = max(parts, key=lambda k: rank.get(levels[k], 0))
                out["pcie"] = levels[best]
                if since is not None:
                    since["pcie"] = min((since.get(k) or "" for k in parts if levels[k] == "described" and since.get(k)),
                                        key=lambda v: _vkey(v), default=since.get(best, ""))
            return out
        for soc in sorted(self.d["features"], key=soc_order):
            for f in self.d["features"][soc]:
                if f["id"] in merge:
                    fnames.setdefault("pcie", "PCIe")
                    continue
                # one name per row, whichever SoC comes first: the derived maps'
                # name for the id ("USB 2 host", not one map's "USB 2"); the
                # generic part of a GPU's ("GPU (Mali-G610)" -> "GPU")
                from .derive import NAMES
                if f["id"] in NAMES:
                    fnames.setdefault(f["id"], NAMES[f["id"]][1 if lang == "zh" else 0])
                else:
                    fnames.setdefault(f["id"], re.sub(r"\s*[（(][^)）]*[)）]$", "", fname(f, lang)) if f["id"] == "gpu" else fname(f, lang))
        rows = {"summary": [("soc", t["soc"]), ("vendor", t["vendor"]), ("since", t["since"]), ("cover", t["cov_term"]), ("kci", t["kci"])] + ([("sc", t["sc"])] if self.socc else []),
                "chip": [("cpu", t["spec_rows"]["cpu"]), ("gpu", t["spec_rows"]["gpu"]), ("npu", t["spec_rows"]["npu"])],
                "features": [("f:" + k, v) for k, v in sorted(fnames.items(), key=lambda kv: _feature_rank(kv[0]))],
                "armbian": [("arm_board", t["armbian_board"]), ("arm_support", t["support"]), ("arm_branches", t["compare_branches"])]}
        out = {}
        for b in boards:
            spec = self.board_spec(b)
            cov = b.get("coverage") or {}
            cells = {
                "soc": e(self.chip(b["soc"])), "vendor": e(b["vendor"] or ""),
                "since": e(self.since(lang, b["first_tag"], b.get("first_tag_exact"))),
                "cover": e({"covers": t["cover_opts"]["covers"], "missing": t["cover_opts"]["missing"] + (
                    "：" if lang == "zh" else ": ") + t["list_sep"].join(fnames.get(m["feature"], m["feature"]) for m in cov.get("missing", []))}
                    .get(cov.get("state"), t["cover_opts"]["unknown"])) if b["armbian"] else "",
                "kci": self.kci_line(lang, b["kernelci"]) if b.get("kernelci") else "",
                "sc": e(t["source_opts"][self.source_state(b)]) if self.socc else "",
                "cpu": "<br>".join(e(l) for l in self.cpu_lines(lang, spec)),
                "gpu": e(spec["gpu"]["model"]) if spec.get("gpu") else "",
                "npu": e(t["spec_cores"].format(n=spec["npu"]["cores"])) if spec.get("npu") else "",
                "arm_board": "<br>".join(f'<a href="{e(a["page"])}">{e(a["name"] or a["id"])}</a>' for a in b["armbian"]),
                "arm_support": e(t["list_sep"].join(support(a["support"], lang) for a in b["armbian"])),
            }
            cells["arm_branches"] = self.armbian_summary(lang, b["armbian"]) if b["armbian"] else ""
            # features: [level, since]; site.js writes the word and icon
            since = {fid: st.get("since") for fid, st in b["features"].items() if st["level"] == "described"}
            lv = merged({fid: st["level"] for fid, st in b["features"].items()}, since)
            levels = {"f:" + fid: [l, self.since(lang, since[fid]) if l == "described" and since.get(fid) else ""] for fid, l in lv.items()}
            # each Armbian branch's levels, from the record that ships the most trees
            rec = max(b["armbian"], key=lambda a: sum(1 for v in a["branches"].values() if v.get("features")), default=None)
            arm = {br: {"f:" + k: v for k, v in merged(bv["features"]).items()} for br, bv in (rec or {}).get("branches", {}).items() if bv.get("features")}
            armv = {br: bool(bv.get("vendor_kernel")) for br, bv in (rec or {}).get("branches", {}).items() if bv.get("features")}
            # features this SoC's map lacks because its tree has no such controller
            present = set(self.board_spec(b).get("present") or [])
            kind_of = {"emmc": "mmc", "sd": "mmc", "sd_sdio": "mmc", "sd_emmc": "mmc", "sdio_wifi": "mmc", "edp": "dp", "hdmi1": "hdmi",
                       "pcie2": "pcie", "pcie3": "pcie"}
            nc = sorted("f:" + k for k in fnames if k not in lv and present and kind_of.get(k, k) not in present
                        and kind_of.get(k, k) in KIND_NAMES)
            out[b["id"]] = {"nc": nc, "arm": arm, "armv": armv, "name": b["model"] or b["id"], "soc": self.name_hint(b) if self.shared_name(b) else self.chip(b["soc"]), "maker": VENDOR_NAMES.get(self.soc_vendor(b["soc_family"]), ""),
                            "url": self.page_path(lang, f"board/{b['id']}/"), "cells": cells, "levels": levels}
        # Armbian's boards without a mainline tree: no level in mainline, the
        # page shows what each Armbian branch enables
        for a in self.d["armbian_only"]:
            fam, judged = a.get("soc_family"), {br: v for br, v in a["branches"].items() if v.get("features")}
            spec = self.board_spec({"soc_family": fam, "soc": a["soc"]}) if fam else {}
            cells = {"soc": e(self.ao_chip(a)), "vendor": e(a.get("vendor") or ""), "since": e(t["ao_compare"]),
                     "cpu": "<br>".join(e(l) for l in self.cpu_lines(lang, spec)),
                     "gpu": e(spec["gpu"]["model"]) if spec.get("gpu") else "",
                     "npu": e(t["spec_cores"].format(n=spec["npu"]["cores"])) if spec.get("npu") else "",
                     "arm_board": f'<a href="{e(a["page"])}">{e(a.get("name") or a["id"])}</a>', "arm_support": e(support(a["support"], lang)),
                     "arm_branches": self.armbian_summary(lang, [a])}
            listed = merged({f["id"]: "absent" for f in self.d["features"].get(fam, [])}) if fam else {}
            out[self.ao_id(a)] = {"only": 1, "nc": [], "arm": {br: {"f:" + k: l for k, l in merged(v["features"]).items()} for br, v in judged.items()},
                                  "armv": {br: bool(v.get("vendor_kernel")) for br, v in judged.items()}, "name": self.ao_label(a), "soc": self.ao_chip(a),
                                  "maker": VENDOR_NAMES.get(self.soc_vendor(fam), "") if fam else "", "url": self.page_path(lang, f"armbian/{a['id']}/"),
                                  "cells": cells, "levels": {"f:" + k: ["", ""] for k in listed}}
        secs = [{"key": k, "title": t["compare_sec"][k].format(tag=self.tag), "rows": [[rk, rl] for rk, rl in v]} for k, v in rows.items()]
        return {"sections": secs, "boards": out, "icons": LEVEL_ICON,
                "levels": {k: v or t["no_node"] for k, v in t["levels"].items()}, "since": t["compare_since"],
                "not_listed": t["compare_not_listed"], "no_controller": t["compare_no_controller"], "no_branch": t["compare_no_branch"], "only": t["ao_compare"], "na": t["vs_na"],
                "sec_branch": t["compare_sec_branch"]}

    def compare(self, lang: str) -> None:
        t, rel = T[lang], "compare/"
        boards = sorted(self.d["boards"], key=lambda b: (self.soc_vendor(b["soc_family"]), soc_order(b["soc_family"]), b["soc"], (b["model"] or b["id"]).lower()))
        groups: dict[str, list] = {}
        for b in boards:
            groups.setdefault(f'{VENDOR_NAMES.get(self.soc_vendor(b["soc_family"]), "")} {self.chip(b["soc"])}', []).append(b)
        opts = "".join(f'<optgroup label="{e(g)}">' + "".join(f'<option value="{e(b["id"])}">{e(b["model"] or b["id"])}{" (" + e(b["id"]) + ")" if self.shared_name(b) else ""}</option>' for b in bs) + "</optgroup>"
                       for g, bs in groups.items())
        opts += f'<optgroup label="{e(t["armbian_only"])}">' + "".join(
            f'<option value="{e(self.ao_id(a))}">{e(self.ao_label(a))}</option>' for a in sorted(self.d["armbian_only"], key=lambda a: self.ao_label(a).lower())) + "</optgroup>"
        slots = "".join(
            f'<div class="pf-v6-c-toolbar__item compare-slot"><span class="pf-v6-c-form-control">'
            f'<select aria-label="{e(t["compare_slot"].format(n=i))}" data-slot="{i}"><option value="">{e(t["compare_slot"].format(n=i))}: {e(t["compare_none"])}</option>{opts}</select>'
            f'<span class="pf-v6-c-form-control__utilities"><span class="pf-v6-c-form-control__toggle-icon">{ICON_ANGLE}</span></span></span></div>'
            for i in (1, 2, 3))
        body = (self.head(t["compare"], "", t["compare_sub"])
                + f'<section class="section"><div class="pf-v6-c-card"><div class="pf-v6-c-card__body">'
                f'<div class="compare" id="compare" data-root="{e(self.up(lang, rel))}" data-src="{e(self.up(lang, rel))}data/compare-{lang}.json">'
                f'<div class="pf-v6-c-toolbar"><div class="pf-v6-c-toolbar__content"><div class="pf-v6-c-toolbar__content-section">{slots}</div></div></div>'
                + '<div class="pf-v6-c-toggle-group pf-m-compact compare-source" role="group" aria-label="' + e(t["src_view"]) + '">'
                + "".join(f'<div class="pf-v6-c-toggle-group__item"><button class="pf-v6-c-toggle-group__button{" pf-m-selected" if i == 0 else ""}" type="button"'
                          f' aria-pressed="{"true" if i == 0 else "false"}" data-source="{k}"><span class="pf-v6-c-toggle-group__text">{e(n)}</span></button></div>'
                          for i, (k, n) in enumerate([("mainline", t["src_mainline"].format(tag=self.tag))] + [(br, t["src_branch"].format(branch=br)) for br in BRANCH_ORDER[:3]]))
                + '</div>'
                f'<div class="pf-v6-c-check vs-filter"><input class="pf-v6-c-check__input" type="checkbox" id="compare-only-diff">'
                f'<label class="pf-v6-c-check__label" for="compare-only-diff">{e(t["compare_only_diff"])}</label></div>'
                f'<button class="pf-v6-c-button pf-m-secondary pf-m-small" type="button" id="compare-json" hidden><span class="pf-v6-c-button__text">{e(t["compare_json"])}</span></button>'
                f'<p class="card-note" id="compare-empty">{e(t["compare_empty"])}</p>'
                f'<div class="pf-v6-c-scroll-outer-wrapper matrix-wrap" id="compare-wrap" hidden><div class="pf-v6-c-scroll-inner-wrapper">'
                f'<table class="pf-v6-c-table pf-m-compact matrix compare-table" id="compare-table" aria-label="{e(t["compare"])}"></table></div></div>'
                f'</div></div></div></section>')
        self.write(lang, rel, self.shell(lang, rel, t["compare"], body, description=t["meta_compare"]))

    def spec_card(self, lang: str, soc: str) -> str:
        """The family's SoCs side by side, from cache/soc-spec.json (spec.py)."""
        t = T[lang]
        specs = (self.d.get("soc_spec") or {}).get("socs", {}).get(soc) or {}
        if not specs:
            return ""
        names = sorted(specs, key=lambda x: (-sum(c["count"] for c in specs[x]["cpu"]), x))

        def size(n):
            return f"{n // 1048576} MB" if n >= 1048576 and n % 1048576 == 0 else f"{n // 1024} KB"

        def cell(text, nodes=()):
            title = f' title="{e(chr(10).join(nodes))}"' if nodes else ""
            return f'<td class="pf-v6-c-table__td"{title}>{text or "—"}{node_src(nodes)}</td>'

        def row(key, cells):
            return (f'<tr class="pf-v6-c-table__tr"><th class="pf-v6-c-table__th pf-v6-c-table__sticky-cell pf-m-border-right" scope="row">'
                    f'{e(t["spec_rows"][key])}</th>{"".join(cells)}</tr>')

        rows = []
        cpu = []
        for x in names:
            lines = [self.cpu_line(t, c) for c in specs[x]["cpu"]]
            cpu.append(cell("<br>".join(e(l) for l in lines), [c["node"] for c in specs[x]["cpu"]]))
        rows.append(row("cpu", cpu))
        for lvl in ("l1", "l2", "l3"):
            cells = []
            for x in names:
                cs = [c for c in specs[x]["cache"] if c["level"].lower().startswith(lvl)]
                if lvl == "l1":
                    cores = [k for k in dict.fromkeys(c["core"] for c in specs[x]["cpu"]) if any(c["core"] == k for c in cs)]
                    text = "<br>".join(e(t["spec_l1"].format(core=k, i=size(next((c["size"] for c in cs if c["core"] == k and c["level"] == "L1i"), 0)),
                                                             d=size(next((c["size"] for c in cs if c["core"] == k and c["level"] == "L1d"), 0))))
                                       for k in cores)
                else:
                    text = e(t["list_sep"].join((f'{c["count"]} × ' if c["count"] > 1 else "") + size(c["size"]) for c in cs))
                cells.append(cell(text, [c["node"] for c in cs]))
            if any(">—<" not in c for c in cells):
                rows.append(row(lvl, cells))
        # the model where the map names one; else the GPU node's compatible,
        # as the tree has it (derived maps call it just "GPU")
        gpu_compat = next((d["compatible"] for d in ((self.d.get("accel") or {}).get(soc, {}).get("gpu") or [])), None)

        def gpu_cell(x):
            g = specs[x].get("gpu") or {}
            if g.get("model") and g["model"] != "GPU":
                return cell(e(g["model"]), [g["node"]] if g.get("node") else [])
            return cell(f"<code>{e(gpu_compat)}</code>" if gpu_compat else "", [g["node"]] if g.get("node") else [])
        rows.append(row("gpu", [gpu_cell(x) for x in names]))
        rows.append(row("npu", [cell(e(t["spec_cores"].format(n=specs[x]["npu"]["cores"])) if specs[x].get("npu") else "", [specs[x]["npu"]["node"]] if specs[x].get("npu") else []) for x in names]))
        acc = (self.d.get("accel") or {}).get(soc, {})
        if acc:
            dl = []
            for x in names:
                model = (specs[x].get("gpu") or {}).get("model")
                model = model if model and re.fullmatch(r"Mali-[TG]\d+", model) else None
                dl.append(cell("<br>".join(e(i) for i in self.driver_items(lang, soc, ("gpu", "npu", "vdec", "venc"), model)),
                               [f for v in acc.values() for d in v for f in d["files"]]))
            rows.append(f'<tr class="pf-v6-c-table__tr"><th class="pf-v6-c-table__th pf-v6-c-table__sticky-cell pf-m-border-right" scope="row">{e(t["drv_row"])}</th>{"".join(dl)}</tr>')
        for k in ("vdec", "venc", "hdmi", "hdmi_rx", "dp", "dsi", "camera", "ethernet", "pcie", "sata", "usb3", "usb2", "usb_otg", "mmc", "ufs", "adc"):
            cells = []
            for x in names:
                if k == "pcie":
                    ps = specs[x]["pcie"]
                    groups: dict[str, int] = {}
                    for p in ps:
                        label = (f'x{p["lanes"]}' if p["lanes"] else "") + (f' Gen {p["gen"]}' if p["gen"] else "")
                        groups[label.strip()] = groups.get(label.strip(), 0) + 1
                    text = t["list_sep"].join((f"{n} × " if n > 1 else "") + (lab or "1") if lab else str(n) for lab, n in groups.items())
                    cells.append(cell(e(text), [p["node"] for p in ps]))
                else:
                    c = specs[x]["count"].get(k)
                    cells.append(cell(str(c["count"]) if c else "", c["nodes"] if c else []))
            if any(">—<" not in c for c in cells):
                rows.append(row(k, cells))
        head = "".join(f'<th class="pf-v6-c-table__th" scope="col">{e(self.chip(x))}<span class="hint">{e(t["spec_boards"].format(n=specs[x]["boards"]))}</span></th>' for x in names)
        first = specs[names[0]]["board"].rsplit("/", 1)[-1].removesuffix(".dts")
        tag = (self.d.get("soc_spec") or {}).get("tag", self.tag)
        return (f'<p class="card-note">{e(t["spec_note"].format(tag=tag, board=first))}</p>{self.nodes_switch(lang, "spec")}'
                f'<div class="pf-v6-c-scroll-outer-wrapper matrix-wrap"><div class="pf-v6-c-scroll-inner-wrapper">'
                f'<table class="pf-v6-c-table pf-m-compact matrix spec-table" aria-label="{e(t["spec"])}">'
                f'<thead class="pf-v6-c-table__thead"><tr class="pf-v6-c-table__tr"><th class="pf-v6-c-table__th pf-v6-c-table__sticky-cell pf-m-border-right" scope="col"></th>{head}</tr></thead>'
                f'<tbody class="pf-v6-c-table__tbody">{"".join(rows)}</tbody></table></div></div>')

    def soc(self, lang: str, soc: str) -> None:
        t, rel = T[lang], f"soc/{soc}/"
        feats = self.d["features"][soc]
        boards = sorted((b for b in self.d["boards"] if b["soc_family"] == soc), key=lambda b: (b["model"] or b["id"]).lower())
        head_cells = "".join(f'<th class="pf-v6-c-table__th col-feature" scope="col">{e(fname(f, lang))}</th>' for f in feats)
        rows = []
        for b in boards:
            link = self.href(lang, rel, f"board/{b['id']}/")
            cells = "".join(self.level_cell(lang, b["features"][f["id"]]["level"], b["features"][f["id"]]["since"]) for f in feats)
            rows.append(f'<tr class="pf-v6-c-table__tr"><th class="pf-v6-c-table__th pf-v6-c-table__sticky-cell pf-m-border-right" scope="row">'
                        f'<a href="{e(link)}">{e(b["model"] or b["id"])}</a><span class="hint">{e(self.name_hint(b))}</span></th>{cells}</tr>')
        mainline = (f'<p class="card-note">{e(t["soc_note"].format(tag=self.tag))} {e(t["matrix_cells_note"].format(tag=self.tag))}</p>{self.legend(lang)}'
                    f'<div class="pf-v6-c-scroll-outer-wrapper matrix-wrap"><div class="pf-v6-c-scroll-inner-wrapper">'
                    f'<table class="pf-v6-c-table pf-m-compact matrix" aria-label="{e(self.soc_name(soc))}">'
                    f'<thead class="pf-v6-c-table__thead"><tr class="pf-v6-c-table__tr"><th class="pf-v6-c-table__th pf-v6-c-table__sticky-cell pf-m-border-right" scope="col">{e(t["col_board"])}</th>{head_cells}</tr></thead>'
                    f'<tbody class="pf-v6-c-table__tbody">{"".join(rows)}</tbody></table></div></div>')
        views = [("mainline", t["src_mainline"].format(tag=self.tag), mainline)]
        for br in BRANCH_ORDER[:3]:
            views.append((br, t["src_branch"].format(branch=br), self.armbian_matrix(lang, rel, br, boards, feats, head_cells)))
        table = self.view_switch(lang, "soc-view", views)
        sup = self.d.get("soc_support", {}).get(soc, {})

        def ver(v, board_level=False):
            if board_level:
                return f'<td class="pf-v6-c-table__td cell-na">{e(t["board_level"])}</td>'
            if not v:
                return f'<td class="pf-v6-c-table__td cell-disabled">{e(t["not_yet"])}</td>'
            return f'<td class="pf-v6-c-table__td cell-described">{e(self.since(lang, v))}</td>'
        srows = []
        for f in feats:
            r = sup.get(f["id"], {})
            board_level = f.get("scope") == "board"
            srows.append(f'<tr class="pf-v6-c-table__tr"><th class="pf-v6-c-table__th pf-v6-c-table__sticky-cell pf-m-border-right" scope="row">{e(fname(f, lang))}</th>'
                         f'{ver(r.get("soc_dt"), board_level)}{ver(r.get("driver"), board_level)}'
                         f'<td class="pf-v6-c-table__td">{e(t["of"].format(a=r.get("described", 0), b=r.get("boards", 0)))}</td>'
                         f'<td class="pf-v6-c-table__td">{e(r.get("first_board") or "")}</td></tr>')
        sth = "".join(f'<th class="pf-v6-c-table__th" scope="col">{e(t[c])}</th>' for c in ["col_soc_dt", "col_driver", "col_boards_desc", "col_first_board"])
        support = (f'<p class="card-note">{e(t["soc_support_note"].format(tag=self.tag))}</p>'
                   f'<div class="pf-v6-c-scroll-outer-wrapper matrix-wrap"><div class="pf-v6-c-scroll-inner-wrapper">'
                   f'<table class="pf-v6-c-table pf-m-compact matrix support-table" aria-label="{e(t["soc_support"])}">'
                   f'<thead class="pf-v6-c-table__thead"><tr class="pf-v6-c-table__tr"><th class="pf-v6-c-table__th pf-v6-c-table__sticky-cell pf-m-border-right" scope="col">{e(t["col_feature"])}</th>{sth}</tr></thead>'
                   f'<tbody class="pf-v6-c-table__tbody">{"".join(srows)}</tbody></table></div></div>')
        name = self.soc_name(soc)
        if soc == "other":  # generic map: no SoC nodes to trace, say how it was judged
            body = (self.head(name, t["soc_sub"].format(n=len(boards), tag=self.tag), t["generic_note"])
                    + self.card("boards", t["boards"], table, str(len(boards))))
        else:
            spec = self.spec_card(lang, soc)
            body = (self.head(name, t["soc_sub"].format(n=len(boards), tag=self.tag))
                    + (self.card("spec", t["spec"], spec) if spec else "")
                    + self.card("soc-support", t["soc_support"], support)
                    + self.card("boards", t["boards"], table, str(len(boards))))
        items = ([] if soc == "other" else ([("spec", t["spec"])] if (self.d.get("soc_spec") or {}).get("socs", {}).get(soc) else []) + [("soc-support", t["soc_support"])]) + [("boards", t["boards"])]
        self.write(lang, rel, self.shell(lang, rel, name, body, rail=self.rail(lang, items),
                                         description=t["meta_soc"].format(name=name, n=len(boards), tag=self.tag)))

    def finder(self, lang: str) -> None:
        """A PatternFly wizard that narrows the board list. Everything is
        decided in the browser from data/boards.json; no answers leave it."""
        t, rel = T[lang], "finder/"
        steps = [("kernel", t["f_step_kernel"]), ("armbian", t["f_step_armbian"]), ("needs", t["f_step_needs"]),
                 ("soc", t["f_step_soc"]), ("result", t["f_step_result"])]
        nav = "".join(
            f'<li class="pf-v6-c-wizard__nav-item"><button class="pf-v6-c-wizard__nav-link{" pf-m-current" if i == 0 else ""}" type="button" data-step="{k}"'
            f'{" aria-current=\"step\"" if i == 0 else ""}><span class="pf-v6-c-wizard__nav-link-main"><span class="pf-v6-c-wizard__nav-link-text">{e(n)}</span></span></button></li>'
            for i, (k, n) in enumerate(steps))

        def radios(name, opts, checked):
            return "".join(
                f'<div class="pf-v6-c-radio"><input class="pf-v6-c-radio__input" type="radio" id="f-{name}-{v}" name="{name}" value="{v}"{" checked" if v == checked else ""}>'
                f'<label class="pf-v6-c-radio__label" for="f-{name}-{v}">{e(t[lk])}</label>'
                f'<span class="pf-v6-c-radio__description">{e(t[dk])}</span></div>' for v, lk, dk in opts)

        def checks(name, opts):
            return "".join(
                f'<div class="pf-v6-c-check"><input class="pf-v6-c-check__input" type="checkbox" id="f-{name}-{e(v)}" name="{name}" value="{e(v)}">'
                f'<label class="pf-v6-c-check__label" for="f-{name}-{e(v)}">{e(label)}</label></div>' for v, label in opts)

        needs = [(k, zh if lang == "zh" else en) for k, en, zh, _ in FINDER_NEEDS]
        need_map = {k: ids for k, _, _, ids in FINDER_NEEDS}
        # by maker, each its own heading (NXP's three lines apart: i.MX,
        # Layerscape and S32 share nothing but the name)
        groups: dict[str, list] = {}
        for v, ss in self.vendors().items():
            for soc in ss:
                name = VENDOR_NAMES.get(v, v)
                if v == "freescale":
                    name += " " + ("i.MX" if soc.startswith("imx") else "S32" if soc.startswith("s32") else "Layerscape")
                groups.setdefault(name, []).append((soc, self.soc_name(soc)))
        soc_groups = "".join(
            # the maker's own box ticks all its SoCs (no name: not an answer)
            f'<fieldset class="finder-group"><legend class="finder-vendor"><span class="pf-v6-c-check">'
            f'<input class="pf-v6-c-check__input finder-all" type="checkbox" id="f-all-{i}">'
            f'<label class="pf-v6-c-check__label" for="f-all-{i}">{e(n)}</label></span></legend>'
            f'<div class="finder-grid">{checks("soc", opts)}</div></fieldset>'
            for i, (n, opts) in enumerate(sorted(groups.items(), key=lambda g: g[0].replace("i.MX", "a").lower())))
        bodies = {
            "kernel": f'<p class="finder-q">{e(t["f_kernel_q"])}</p>' + radios("kernel", [("mainline", "f_kernel_mainline", "f_kernel_mainline_d"), ("any", "f_kernel_any", "f_kernel_any_d")], "mainline"),
            "armbian": f'<p class="finder-q">{e(t["f_armbian_q"])}</p>' + radios("armbian", [("any", "f_armbian_any", "f_armbian_any_d"), ("yes", "f_armbian_yes", "f_armbian_yes_d"), ("mainline", "f_armbian_mainline", "f_armbian_mainline_d")], "any"),
            # the question follows the Armbian answer (site.js): with an Armbian
            # kernel asked for, that kernel's own tree and drivers are checked
            "needs": f'<p class="finder-q" id="finder-needs-q" data-mainline="{e(t["f_needs_q"])}" data-armbian="{e(t["f_needs_q_armbian"])}">{e(t["f_needs_q"])}</p><p class="finder-d">{e(t["f_needs_d"])}</p><div class="finder-grid">{checks("need", needs)}</div>',
            "soc": f'<p class="finder-q">{e(t["f_soc_q"])}</p><p class="finder-d">{e(t["f_soc_d"])}</p>{soc_groups}',
            "result": f'<p class="finder-q" id="finder-count" data-some="{e(t["f_result_q"])}" data-none="{e(t["f_result_none"])}"></p><ul class="finder-results" id="finder-results"></ul><p class="finder-d">{e(t["f_share"])}</p>',
        }
        main = "".join(f'<div class="pf-v6-c-wizard__main-body finder-step" data-step="{k}"{"" if i == 0 else " hidden"}>{bodies[k]}</div>'
                       for i, (k, _) in enumerate(steps))
        wizard = f"""<div class="pf-v6-c-wizard finder" id="finder" data-src="{e(self.up(lang, rel))}data/boards.json" data-boards="{e(self.href(lang, rel, "board/"))}" data-alone="{e(self.href(lang, rel, "armbian/"))}" data-needs="{e(json.dumps(need_map))}" data-t="{e(json.dumps({"desc": t["of"] + " " + t["levels"]["described"].lower() if lang == "en" else "已描述 " + t["of"], "arm": "Armbian: {b}", "noarm": t["not_in_armbian"], "armonly": t["f_kernel_any"], "on": t["f_on"]}))}">
  <div class="pf-v6-c-wizard__outer-wrap">
    <button class="pf-v6-c-wizard__toggle" type="button" id="finder-toggle" aria-expanded="false" aria-controls="finder-nav">
      <span class="pf-v6-c-wizard__toggle-list"><span class="pf-v6-c-wizard__toggle-list-item">
        <span class="pf-v6-c-wizard__toggle-num" id="finder-toggle-num">1</span>
        <span id="finder-toggle-title">{e(steps[0][1])}</span></span></span>
      <span class="pf-v6-c-wizard__toggle-icon">{ICON_ANGLE}</span>
    </button>
    <div class="pf-v6-c-wizard__inner-wrap">
      <nav class="pf-v6-c-wizard__nav" id="finder-nav" aria-label="{e(t['f_steps'])}"><ol class="pf-v6-c-wizard__nav-list">{nav}</ol></nav>
      <div class="pf-v6-c-wizard__main"><form onsubmit="return false;">{main}</form></div>
    </div>
    <footer class="pf-v6-c-wizard__footer">
      <div class="pf-v6-c-action-list"><div class="pf-v6-c-action-list__group">
        <div class="pf-v6-c-action-list__item"><button class="pf-v6-c-button pf-m-secondary" type="button" id="finder-back" disabled><span class="pf-v6-c-button__text">{e(t['f_back'])}</span></button></div>
        <div class="pf-v6-c-action-list__item"><button class="pf-v6-c-button pf-m-primary" type="button" id="finder-next"><span class="pf-v6-c-button__text">{e(t['f_next'])}</span></button></div>
        <div class="pf-v6-c-action-list__item"><button class="pf-v6-c-button pf-m-link" type="button" id="finder-restart"><span class="pf-v6-c-button__text">{e(t['f_restart'])}</span></button></div>
      </div></div>
    </footer>
  </div>
</div>
<noscript><p>{e(t['finder_nojs'])}</p></noscript>"""
        body = self.head(t["finder"], "", t["finder_sub"]) + f'<section class="section"><div class="pf-v6-c-card finder-card">{wizard}</div></section>'
        self.write(lang, rel, self.shell(lang, rel, t["finder"], body, description=t["meta_finder"]))

    # what the check page takes: most mainline trees preprocess to less than a
    # tenth of this, and a phone still gets through it in the time allowed
    CHECK_MAX = 2 * 1048576
    CHECK_SECONDS = 90

    def check(self, lang: str) -> None:
        """socc in the reader's browser (web/check/)."""
        t, rel, tag = T[lang], "check/", self.socc["tag"]
        up = self.up(lang, rel)
        assets = self.out / "assets/check"
        # as sent: the host compresses what is not compressed already; and one
        # chip maker's include files
        index = json.loads((assets / self.chk_index).read_text())
        of = index["pyodide"] + "/"
        # what the worker starts from, so that it can ask for all at once
        first = [self.chk_index, index["python"], index["wheel"], "check.py",
                 *(of + p.name for p in (assets / index["pyodide"]).iterdir() if p.name not in ("python_stdlib.zip", "pyodide.mjs", "pyodide.asm.mjs"))]
        files = {f + (f"?v={self.assets['check/worker.mjs']}" if f == "check.py" else ""): (assets / f).stat().st_size for f in sorted(first)}
        size = sum(len(gzip.compress((assets / f).read_bytes(), 6)) for f in [*first, of + "pyodide.asm.mjs"]) \
            + max((assets / p["file"]).stat().st_size for p in index["packs"].values()) // 2
        examples = [f'{self.up(lang, rel)}assets/check/{f}?v={self.assets[f"check/{f}"]}' for f in soccmore.EXAMPLES]
        example = (f"""<p class="card-note socc-examples">{e(t["chk_example"])}
      <button class="pf-v6-c-button pf-m-link pf-m-inline" type="button" data-example="{e(examples[0])}"><span class="pf-v6-c-button__text">{e(t["chk_example_clean"])}</span></button>
      <button class="pf-v6-c-button pf-m-link pf-m-inline" type="button" data-example="{e(" ".join(examples))}"><span class="pf-v6-c-button__text">{e(t["chk_example_conflict"])}</span></button></p>"""
                   if self.more and self.more["examples"] else "")
        max_mb = self.CHECK_MAX // 1048576
        form = f"""<div id="socc" data-index="{e(up)}assets/check/{e(self.chk_index)}" data-worker="{e(self.asset(lang, rel, "check/worker.mjs"))}" data-boards="{e(self.href(lang, rel, "board/"))}" data-max="{self.CHECK_MAX}" data-seconds="{self.CHECK_SECONDS}" data-files="{e(json.dumps(files))}" data-pads="{e(t["pads_show"])}" data-t="{e(json.dumps(t["chk_js"], ensure_ascii=False))}">
<form class="pf-v6-c-form" id="socc-form" autocomplete="off" hidden>
  <div class="pf-v6-c-form__group">
    <div class="pf-v6-c-form__group-label"><label class="pf-v6-c-form__label" for="socc-file"><span class="pf-v6-c-form__label-text">{e(t["chk_choose"])}</span></label></div>
    <div class="pf-v6-c-form__group-control">
      <input class="socc-file" type="file" id="socc-file" multiple accept=".dts,.dtsi,.dtb,.dtso,.dtbo,.h,text/plain" aria-describedby="socc-chosen socc-file-note">
      <p class="meta" id="socc-chosen" hidden></p>
      <p class="card-note" id="socc-file-note">{e(t["chk_choose_note"].format(tag=tag, ex="rk3588.dtsi", max=max_mb))}</p>
    </div>
  </div>
  <div class="pf-v6-c-form__group">
    <div class="pf-v6-c-form__group-label"><label class="pf-v6-c-form__label" for="socc-text"><span class="pf-v6-c-form__label-text">{e(t["chk_paste"])}</span></label></div>
    <div class="pf-v6-c-form__group-control"><span class="pf-v6-c-form-control pf-m-textarea pf-m-resize-vertical"><textarea id="socc-text" rows="6" spellcheck="false" autocomplete="off" autocapitalize="off" aria-describedby="socc-text-note"></textarea></span>
      <p class="card-note" id="socc-text-note">{e(t["chk_paste_note"])}</p></div>
  </div>
  <div class="report-actions">
    <button class="pf-v6-c-button pf-m-primary" type="submit" id="socc-go"><span class="pf-v6-c-button__text">{e(t["chk_go"])}</span></button>
    <button class="pf-v6-c-button pf-m-link" type="button" id="socc-stop" hidden><span class="pf-v6-c-button__text">{e(t["chk_stop"])}</span></button>
  </div>
  {example}
  <p class="socc-status" id="socc-status" role="status"></p>
</form>
</div>
<template id="socc-pads-filter">{self.pads_filter(lang, "socc-pads-table")}</template>
<noscript><p>{e(t["chk_nojs"])}</p></noscript>"""
        paras = lambda ps, **kw: "".join(f"<p>{e(p.format(**kw))}</p>" for p in ps)  # noqa: E731
        # the SoCs by maker, as boards name them, each once and linked to its page
        makers: dict[str, dict[str, str]] = {}
        for b in self.d["boards"]:
            if "soc" in self.socc["boards"].get(b["dts"], {}):
                name = KNOWN_AS.get(b["soc"]) or self.chip(b["soc"])
                makers.setdefault(self.soc_vendor(b["soc_family"]), {})[name] = b["soc_family"]
        order = lambda name: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", name)]  # noqa: E731
        n_socs = sum(map(len, makers.values()))
        covers = paras(t["chk_covers_body"], n=sum("soc" in r for r in self.socc["boards"].values())) + f'<details class="dt-more"><summary>{e(t["chk_socs"])} ({n_socs})</summary>' + self.kv([
            (VENDOR_NAMES.get(v, v.title()), t["list_sep"].join(
                f'<a{"" if "(" in n else ' class="nowrap"'} href="{e(self.href(lang, rel, f"soc/{socs[n]}/"))}">{e(n)}</a>' for n in sorted(socs, key=order)))
            for v, socs in sorted(makers.items(), key=lambda x: VENDOR_NAMES.get(x[0], x[0]))]) + "</details>"
        soft = self.kv([(f'socc {self.socc["socc"]}', f'<a href="{SOCC_REPO}">github.com/gahingwoo/SoC-Consistency</a><span class="meta">{e(t["chk_soft_socc"])}</span>'),
                        (f"Pyodide {webcheck.PYODIDE}", f'<a href="https://github.com/pyodide/pyodide">github.com/pyodide/pyodide</a><span class="meta">{e(t["chk_soft_py"])}</span>'),
                        ("PyYAML, Click", e(t["chk_soft_wheels"])),
                        (f'Linux {tag}', f'<a href="{MAINLINE_GIT}/tree/arch/arm64/boot/dts?h={e(tag)}">git.kernel.org</a><span class="meta">{e(t["chk_soft_kernel"].format(tag=tag))}</span>')])
        cards = [("file", t["chk_file"], form),
                 ("private", t["chk_private"], paras(t["chk_private_body"], mb=round(size / 1048576))),
                 ("covers", t["chk_covers"], covers), ("software", t["chk_soft"], soft)]
        parts = [self.card(i, n, body) for i, n, body in cards]
        hidden = lambda i, n, inner: self.card(i, n, f'<div id="{inner}"></div>').replace('<section class="section"', '<section class="section" hidden', 1)  # noqa: E731
        result = hidden("result", t["chk_result"], "socc-result") + "".join(hidden(i, n, f"socc-{i}") for i, n in t["chk_js"]["parts"].items())
        body = self.head(t["chk"], "", t["chk_sub"]) + parts[0] + result + "".join(parts[1:])
        self.write(lang, rel, self.shell(lang, rel, t["chk"], body, rail=self.rail(lang, [(i, n) for i, n, _ in cards]),
                                         description=t["chk_meta"], script="check/page.js", policy=True))

    def releases(self, lang: str) -> None:
        t, rel = T[lang], "releases/"
        by_id = {b["id"]: b for b in self.d["boards"]}
        names = {soc: {f["id"]: fname(f, lang) for f in fs} for soc, fs in self.d["features"].items()}

        def blink(bid):
            b = by_id.get(bid)
            label = (b["model"] or bid) if b else bid
            return f'<a href="{e(self.href(lang, rel, f"board/{bid}/"))}">{e(label)}</a>'

        def grouped(items):
            per: dict[str, list[str]] = {}
            for it in items:
                b = by_id.get(it["board"])
                fam = b["soc_family"] if b else None
                per.setdefault(it["board"], []).append(names.get(fam, {}).get(it["feature"], it["feature"]))
            return "".join(f"<li>{blink(bid)}: {e(t['list_sep'].join(fs))}</li>" for bid, fs in sorted(per.items(), key=lambda kv: (by_id.get(kv[0], {}).get('model') or kv[0]).lower()))

        cards, rail = [], []
        for r in self.d.get("releases", []):
            parts = []
            if r["boards_added"]:
                lis = "".join(f"<li>{blink(bid)}</li>" for bid in sorted(r["boards_added"], key=lambda x: (by_id.get(x, {}).get('model') or x).lower()))
                parts.append(f'<h3 class="rel-head">{e(t["rel_added"])} <span class="count">{len(r["boards_added"])}</span></h3><ul class="rel-list">{lis}</ul>')
            if r["described"]:
                parts.append(f'<h3 class="rel-head">{e(t["rel_gained"])} <span class="count">{len(r["described"])}</span></h3><ul class="rel-list">{grouped(r["described"])}</ul>')
            if r["no_longer_described"]:
                parts.append(f'<h3 class="rel-head">{e(t["rel_lost"])} <span class="count">{len(r["no_longer_described"])}</span></h3><ul class="rel-list">{grouped(r["no_longer_described"])}</ul>')
            cid = "r-" + r["tag"].replace(".", "-")
            cards.append(self.card(cid, r["tag"], "".join(parts) or f'<p>{e(t["rel_none"])}</p>'))
            rail.append((cid, r["tag"]))
        n_releases = len(cards)  # the preview is not a release
        nx = self.d.get("next")
        if nx and (nx.get("boards") or nx.get("new_boards")):
            parts = []
            if nx.get("new_boards"):
                parts.append(f'<h3 class="rel-head">{e(t["rel_added"])} <span class="count">{len(nx["new_boards"])}</span></h3><ul class="rel-list">'
                             + "".join(f'<li>{e(n["model"] or n["id"])} <span class="hint">{e(n["id"])}</span></li>' for n in nx["new_boards"]) + "</ul>")
            gained = [{"board": bid, "feature": c["feature"]} for bid, cs in nx.get("boards", {}).items() for c in cs if c["to"] == "described"]
            if gained:
                parts.append(f'<h3 class="rel-head">{e(t["rel_gained"])} <span class="count">{len(gained)}</span></h3><ul class="rel-list">{grouped(gained)}</ul>')
            cards.insert(0, self.card("next", t["next_rel_title"].format(tag=nx["tag"]),
                                      f'<p class="card-note">{e(t["next_note"].format(tag=nx["tag"], latest=self.tag))}</p>' + "".join(parts)))
            rail.insert(0, ("next", t["next_rel_rail"]))
        body = (self.head(t["releases"], t["releases_sub"].format(n=n_releases, tag=self.tag), t["releases_note"])
                + "".join(cards))
        self.write(lang, rel, self.shell(lang, rel, t["releases"], body, rail=self.rail(lang, rail),
                                         description=t["meta_releases"].format(tag=self.tag)))

    def vendor(self, lang: str, vendor: str, socs: list[str]) -> None:
        t, rel = T[lang], f"vendor/{vendor}/"
        vname = VENDOR_NAMES.get(vendor, vendor.title())
        if lang == "zh" and vendor in self.zh_vendor:
            vname = f"{self.zh_vendor[vendor]} {vname}"
        tags = self.d["sources"]["kernel_tags"]
        rows, total = [], 0
        for soc in socs:
            bs = [b for b in self.d["boards"] if b["soc_family"] == soc]
            total += len(bs)
            arm = sum(1 for b in bs if b["armbian"])
            fb = min(bs, key=lambda b: _vkey(b["first_tag"])) if bs else None
            first = self.since(lang, fb["first_tag"], fb.get("first_tag_exact")) if fb else ""
            link = self.href(lang, rel, f"soc/{soc}/")
            rows.append(f'<tr class="pf-v6-c-table__tr"><td class="pf-v6-c-table__td" data-label="{e(t["col_soc"])}"><a href="{e(link)}">{e(self.soc_name(soc))}</a></td>'
                        f'<td class="pf-v6-c-table__td" data-label="{e(t["col_boards_n"])}">{len(bs)}</td>'
                        f'<td class="pf-v6-c-table__td" data-label="{e(t["col_armbian_n"])}">{arm}</td>'
                        f'<td class="pf-v6-c-table__td" data-label="{e(t["col_first"])}">{e(first)}</td></tr>')
        th = "".join(f'<th class="pf-v6-c-table__th" scope="col">{e(t[c])}</th>' for c in ["col_soc", "col_boards_n", "col_armbian_n", "col_first"])
        extra = t["vendor_notes"].get(vendor)
        table = (f'<p class="card-note">{e(t["vendor_note"].format(vendor=vname))}</p>'
                 + (f'<p class="card-note">{e(extra)}</p>' if extra else "")
                 + f'<table class="pf-v6-c-table pf-m-compact pf-m-grid-md" aria-label="{e(vname)}">'
                 f'<thead class="pf-v6-c-table__thead"><tr class="pf-v6-c-table__tr">{th}</tr></thead>'
                 f'<tbody class="pf-v6-c-table__tbody">{"".join(rows)}</tbody></table>')
        # Compare SoCs: features as rows (in the order the maps give them,
        # newest SoC's first), SoCs as columns.
        order, seen = [], set()
        for soc in socs:
            for f in self.d["features"][soc]:
                if f.get("scope", "soc") == "soc" and f["id"] not in seen:
                    seen.add(f["id"])
                    order.append(f)
        sup = self.d.get("soc_support", {})
        head_cells = "".join(f'<th class="pf-v6-c-table__th col-feature" scope="col"><a href="{e(self.href(lang, rel, f"soc/{soc}/"))}">{e(self.soc_name(soc))}</a></th>' for soc in socs)
        crow = []
        for f in order:
            cells = []
            for soc in socs:
                has = any(x["id"] == f["id"] for x in self.d["features"][soc])
                if not has:
                    cells.append('<td class="pf-v6-c-table__td"></td>')
                    continue
                v = sup.get(soc, {}).get(f["id"], {}).get("soc_dt")
                cells.append(f'<td class="pf-v6-c-table__td cell-described">{e(v)}</td>' if v
                             else f'<td class="pf-v6-c-table__td cell-disabled">{e(t["not_yet"])}</td>')
            crow.append(f'<tr class="pf-v6-c-table__tr"><th class="pf-v6-c-table__th pf-v6-c-table__sticky-cell pf-m-border-right" scope="row">{e(fname(f, lang))}</th>{"".join(cells)}</tr>')
        compare = (f'<p class="card-note">{e(t["compare_note"].format(vendor=vname))}</p>{self.legend(lang)}'
                   f'<div class="pf-v6-c-scroll-outer-wrapper matrix-wrap"><div class="pf-v6-c-scroll-inner-wrapper">'
                   f'<table class="pf-v6-c-table pf-m-compact matrix" aria-label="{e(t["compare_socs"])}">'
                   f'<thead class="pf-v6-c-table__thead"><tr class="pf-v6-c-table__tr"><th class="pf-v6-c-table__th pf-v6-c-table__sticky-cell pf-m-border-right" scope="col">{e(t["col_feature"])}</th>{head_cells}</tr></thead>'
                   f'<tbody class="pf-v6-c-table__tbody">{"".join(crow)}</tbody></table></div></div>')
        body = (self.head(vname, t["vendor_sub"].format(n=len(socs), b=total, tag=self.tag))
                + self.card("socs", t["nav_socs"], table, str(len(socs)))
                + self.card("compare", t["compare_socs"], compare))
        self.write(lang, rel, self.shell(lang, rel, vname, body,
                                         rail=self.rail(lang, [("socs", t["nav_socs"]), ("compare", t["compare_socs"])]),
                                         description=t["meta_vendor"].format(name=vname, n=len(socs), b=total, tag=self.tag)))

    def about(self, lang: str) -> None:
        t, rel, d = T[lang], "about/", self.d
        tags = d["sources"]["kernel_tags"]
        rules = "".join(f"<p>{e(p)}</p>" for p in t["rules_body"])
        rules += "<dl class=\"pf-v6-c-description-list pf-m-horizontal kv\">" + "".join(
            f'<div class="pf-v6-c-description-list__group"><dt class="pf-v6-c-description-list__term"><span class="pf-v6-c-description-list__text">{e(t["levels"][k] or "—")}</span></dt>'
            f'<dd class="pf-v6-c-description-list__description"><div class="pf-v6-c-description-list__text"><code>{e(k)}</code></div></dd></div>'
            for k in d["levels"]) + "</dl>"
        sources = self.kv([
            (t["src_kernel"], e(t["src_kernel_v"].format(first=tags[0], last=tags[-1]))),
            (t["src_armbian"], e(t["src_armbian_v"].format(v=d["sources"]["armbian_build"]))),
            (t["src_apt"], e(t["src_apt_v"].format(v=d["sources"]["armbian_apt"]))),
        ])
        data_rows = [
            (t["generated"], e(d["generated"])),
            (t["json"], f'<a href="{e(self.up(lang, rel))}data/boards.json">{e(t["json_v"].format(s=d["schema"]))}</a>'),
        ]
        if self.report_url:
            data_rows.append((t["report"], f'<a href="{e(self.report_url)}">{e(self.report_url)}</a>'))
        first = tags[0]
        since = "".join(f"<p>{e(p.format(first=first))}</p>" for p in t["m_since_body"])
        drows = "".join(
            f'<tr class="pf-v6-c-table__tr"><td class="pf-v6-c-table__td" data-label="{e(t["m_col_soc"])}">{e(self.soc_name(soc))}</td>'
            f'<td class="pf-v6-c-table__td" data-label="{e(t["m_col_feats"])}">{len(fs)}</td>'
            f'<td class="pf-v6-c-table__td" data-label="{e(t["m_col_board_level"])}">{sum(1 for f in fs if f.get("scope") == "board")}</td></tr>'
            for soc, fs in sorted(d["features"].items(), key=lambda kv: soc_order(kv[0])) if any(b["soc_family"] == soc for b in d["boards"]))
        denom = (f'<p>{e(t["m_denom_body"])}</p><table class="pf-v6-c-table pf-m-compact pf-m-grid-md" aria-label="{e(t["m_denom"])}">'
                 f'<thead class="pf-v6-c-table__thead"><tr class="pf-v6-c-table__tr">' + "".join(
                     # the count columns fit their headers, so a header is never cut to an ellipsis
                     f'<th class="pf-v6-c-table__th{"" if c == "m_col_soc" else " pf-m-fit-content"}" scope="col">{e(t[c])}</th>'
                     for c in ["m_col_soc", "m_col_feats", "m_col_board_level"])
                 + f'</tr></thead><tbody class="pf-v6-c-table__tbody">{drows}</tbody></table>')
        # how many boards each rule paired, from the data itself
        from collections import Counter
        tiers = Counter((a.get("link") or {}).get("tier") for b in d["boards"] for a in b.get("armbian") or [])
        counts = t["list_sep"].join(f"{k} {tiers[k]}" for k, _ in t["m_tiers"] if tiers.get(k))
        pair = ("".join(f"<p>{e(p)}</p>" for p in t["m_pair_body"]) + self.kv([(k, e(v)) for k, v in t["m_tiers"]])
                + f'<p>{e(t["m_pair_counts"].format(counts=counts, n=len(d["armbian_only"])))}</p>')
        terms = self.kv([(k, e(v)) for k, v in t["m_terms_rows"]])
        accuracy = "".join(f"<p>{e(p)}</p>" for p in t["m_accuracy_body"])
        from .build import COVER_MIN
        cover = "".join(f"<p>{e(p.format(n=COVER_MIN))}</p>" for p in t["m_cover_body"])
        patches = "".join(f"<p>{e(p)}</p>" for p in t["m_patches_body"]) + self.kv([(k, e(v)) for k, v in t["m_patch_states"]])
        sc = ""
        if self.socc:
            found = [self.source_errors(b) for b in d["boards"]]
            sc = "".join("<p>" + e(p.format(v=self.socc["socc"], tag=self.socc["tag"], checked=sum(f is not None for f in found),
                                             bad=sum(bool(f) for f in found), no=sum(f is None for f in found), socc="{socc}"))
                         .replace("{socc}", f'<a href="{SOCC_REPO}">socc</a>') + "</p>" for p in t["m_socc_body"])
            sc += f'<p><a href="{e(self.href(lang, rel, ""))}#source=bad">{e(t["m_socc_list"])}</a></p>' if any(found) else ""
        body = (self.head(t["about_title"]) + self.card("rules", t["rules"], rules) + self.card("terms", t["m_terms"], terms)
                + self.card("since", t["m_since"], since) + self.card("denominators", t["m_denom"], denom)
                + self.card("pairing", t["m_pair"], pair) + self.card("cover", t["m_cover"], cover) + self.card("patches", t["m_patches"], patches)
                + (self.card("source-check", t["m_socc"], sc) if sc else "")
                + self.card("accuracy", t["m_accuracy"], accuracy)
                + self.card("sources", t["sources"], sources) + self.card("data", t["data"], self.kv(data_rows)))
        self.write(lang, rel, self.shell(lang, rel, t["about_title"], body,
                                         rail=self.rail(lang, [("rules", t["rules"]), ("terms", t["m_terms"]), ("since", t["m_since"]),
                                                               ("denominators", t["m_denom"]), ("pairing", t["m_pair"]), ("cover", t["m_cover"]), ("patches", t["m_patches"]),
                                                               *([("source-check", t["m_socc"])] if sc else []),
                                                               ("accuracy", t["m_accuracy"]), ("sources", t["sources"]), ("data", t["data"])]),
                                         description=t["meta_about"]))

    def build(self) -> int:
        if self.out.exists():
            shutil.rmtree(self.out)
        self.out.mkdir(parents=True)
        self.copy_assets()
        (self.out / "data/boards.json").write_text(json.dumps(self.d, ensure_ascii=False))
        # each board on its own, as boards.json has it, with its SoC's feature
        # list: a program comparing a few boards fetches only those
        (self.out / "data/board").mkdir(parents=True, exist_ok=True)
        for b in self.d["boards"]:
            one = {"schema": self.d["schema"], "generated": self.d["generated"], "sources": self.d["sources"],
                   "levels": self.d["levels"], "features": self.d["features"].get(b["soc_family"], []), "board": b}
            (self.out / f"data/board/{b['id']}.json").write_text(json.dumps(one, ensure_ascii=False))
        for a in self.d["armbian_only"]:
            one = {"schema": self.d["schema"], "generated": self.d["generated"], "sources": self.d["sources"],
                   "levels": self.d["levels"], "features": self.d["features"].get(a.get("soc_family"), []), "board": a}
            (self.out / f"data/board/{self.ao_id(a)}.json").write_text(json.dumps(one, ensure_ascii=False))
        log = self.root_data / "changelog.json"
        (self.out / "data/changelog.json").write_text(log.read_text() if log.exists() else "[]\n")
        # search indexes first: every page's masthead names their version
        idx = {lang: json.dumps(self.search_index(lang), ensure_ascii=False, separators=(",", ":")) for lang in LANGS}
        # Chinese words for the English words of board names (zhterms.py),
        # fetched by the searches only when a query has Chinese in it
        tpath = self.root_data.parent / "cache/zh-terms.json"
        machine = json.loads(tpath.read_text()) if tpath.exists() else {}
        terms = json.dumps(merged(machine, self.zh_names), ensure_ascii=False, separators=(",", ":")) + "\n"
        self.search_ver = hashlib.sha256(("".join(idx.values()) + terms).encode()).hexdigest()[:10]
        for lang, text in idx.items():
            (self.out / f"data/search-{lang}.json").write_text(text)
        (self.out / "data/zh-terms.json").write_text(terms)
        n = 0
        for lang in LANGS:
            self.home(lang)
            self.about(lang)
            for soc in self.socs():
                self.soc(lang, soc)
            for vendor, socs in self.vendors().items():
                self.vendor(lang, vendor, socs)
            self.releases(lang)
            self.finder(lang)
            self.compare(lang)
            self.use(lang)
            if self.chk:
                self.check(lang)
            (self.out / f"data/compare-{lang}.json").write_text(json.dumps(self.compare_data(lang), ensure_ascii=False, separators=(",", ":")))
            for b in self.d["boards"]:
                self.board(lang, b)
            self.armbian_list(lang)
            for a in self.d["armbian_only"]:
                self.armbian_board(lang, a)
            self.armbian_moved(lang)
            n += 7 + len(self.d["armbian_only"]) + bool(self.chk) + len(self.socs()) + len(self.d["boards"]) + len(self.vendors())
        self.badges()
        self.feeds()
        self.sitemap()
        (self.out / ".nojekyll").write_text("")
        return n

    def badge_counts(self, b: dict) -> tuple[int, int]:
        levels = [f["level"] for f in b["features"].values()]
        return sum(1 for l in levels if l == "described"), sum(1 for l in levels if l != "absent")

    def feeds(self) -> None:
        """feed/<board>.xml (and zh/feed/...) for every board: RSS 2.0, one
        item per kernel release that changed a feature, from the board's own
        history, and one per dated change since (changelog.json): a level that
        moved, an Armbian kernel that moved."""
        import email.utils, datetime as _dt
        log_path = self.root_data / "changelog.json"
        log = json.loads(log_path.read_text()) if log_path.exists() else []
        arm_of = {a["id"]: b["id"] for b in self.d["boards"] for a in b.get("armbian") or []}
        try:
            dates = json.loads((self.root_data.parent / "cache/release-dates.json").read_text())
        except (OSError, ValueError):
            dates = {}

        def date_of(tag: str) -> str | None:
            d = dates.get(tag)
            return email.utils.format_datetime(_dt.datetime.fromisoformat(d.replace("Z", "+00:00"))) if d else None

        def day(date: str) -> str:
            return email.utils.format_datetime(_dt.datetime.fromisoformat(date).replace(tzinfo=_dt.timezone.utc))

        def save(out: Path, lang: str, name: str, model: str, page: str, desc: str, items: list) -> None:
            xi = "".join(f"<item><title>{e(ti)}</title><link>{e(page)}</link><guid isPermaLink=\"false\">{e(g)}</guid>"
                         + (f"<description>{e(de)}</description>" if de else "") + (f"<pubDate>{pd}</pubDate>" if pd else "") + "</item>"
                         for g, ti, de, pd in items)
            (out / f"{name}.xml").write_text(
                '<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0"><channel>'
                f"<title>{e(T[lang]['feed_title'].format(model=model))}</title><link>{e(page)}</link><description>{e(desc)}</description>"
                f"<language>{'zh-cn' if lang == 'zh' else 'en'}</language>{xi}</channel></rss>\n")
        for lang in LANGS:
            t = T[lang]
            out = self.out / self.page_path(lang, "feed/")
            out.mkdir(parents=True, exist_ok=True)
            for b in self.d["boards"]:
                feats = {f["id"]: f for f in self.d["features"][b["soc_family"]]}
                page = SITE_URL + self.page_path(lang, f"board/{b['id']}/")
                items = []
                # dated changes, newest first
                for entry in log:
                    lines = [t["feed_level"].format(feature=fname(feats[c["feature"]], lang) if c["feature"] in feats else c["feature"],
                                                    level=t["levels"][c["to"]] or t["no_node"])
                             for c in entry.get("features", []) if c["board"] == b["id"]]
                    lines += [t["feed_kernel"].format(branch=c["branch"], kernel=c["to"]) if c["to"] else t["feed_kernel_gone"].format(branch=c["branch"])
                              for c in entry.get("armbian_kernels", []) if arm_of.get(c["board"]) == b["id"]]
                    if lines:
                        items.append((f"{b['id']}/{entry['date']}/{len(items)}", t["feed_day"].format(date=entry["date"]), "; ".join(lines),
                                      day(entry["date"])))
                # each release that changed something, newest first
                by_tag: dict[str, list[str]] = {}
                for fid, f in b["features"].items():
                    for tag, lvl in f.get("changes", [])[1:] if f.get("changes") and f["changes"][0][0] == b.get("first_tag") else f.get("changes", []):
                        by_tag.setdefault(tag, []).append(t["feed_level"].format(
                            feature=fname(feats[fid], lang) if fid in feats else fid, level=t["levels"][lvl] or t["no_node"]))
                tags = self.d["sources"]["kernel_tags"]
                for tag in sorted(by_tag, key=lambda x: tags.index(x) if x in tags else -1, reverse=True):
                    items.append((f"{b['id']}/{tag}", t["feed_release"].format(tag=tag), "; ".join(by_tag[tag]), date_of(tag)))
                items.append((f"{b['id']}/{b['first_tag']}-added", t["feed_added"].format(tag=b["first_tag"]), "", date_of(b["first_tag"])))
                save(out, lang, b["id"], b["model"] or b["id"], page, t["feed_desc"], items)
            # the boards only Armbian has: its kernels, linux-next, mainline
            def kernels(aid: str) -> list:
                rows = []
                for entry in log:
                    lines = [t["feed_kernel"].format(branch=c["branch"], kernel=c["to"]) if c["to"] else t["feed_kernel_gone"].format(branch=c["branch"])
                             for c in entry.get("armbian_kernels", []) if c["board"] == aid]
                    if lines:
                        rows.append((f"armbian-{aid}/{entry['date']}/{len(rows)}", t["feed_day"].format(date=entry["date"]), "; ".join(lines), day(entry["date"])))
                return rows
            tag = self.tag
            for a in self.d["armbian_only"]:
                nxt = a["mainline"].get("next")
                self_id, page = self.ao_id(a), SITE_URL + self.page_path(lang, f"armbian/{a['id']}/")
                items = ([(f"{self_id}/next", t["ao_feed_next"], t["ao_next_v"].format(t=nxt), None)] if nxt else []) + kernels(a["id"])
                items.append((f"{self_id}/{tag}", t["ao_feed_not"].format(tag=tag), "", date_of(tag)))
                save(out, lang, self_id, self.ao_label(a), page, t["ao_feed_desc"], items)
            # and the ones that made it: whoever follows them hears of it
            for aid, p in self.paired_since().items():
                b = p["board"]
                name = b["model"] or b["id"]
                save(out, lang, f"armbian-{aid}", name, SITE_URL + self.page_path(lang, f"board/{b['id']}/"), t["ao_feed_desc"],
                     [(f"armbian-{aid}/mainline", t["ao_feed_in"].format(model=name), "", day(p["date"]))])

    def badges(self) -> None:
        """badge/<board>.svg for every board: what mainline describes, at the
        latest release, for a README to show and link back to the board."""
        out = self.out / "badge"
        out.mkdir(exist_ok=True)
        for b in self.d["boards"]:
            # the coverage result where it can be said; otherwise the release
            # the board arrived in. A count of features is not shown: its
            # denominator differs from SoC to SoC
            c, t, model = b.get("coverage") or {}, T["en"], b["model"] or b["id"]
            what = "Armbian's patches describe" if c.get("basis") == "patches" else "Armbian describes"
            if c.get("state") == "covers":
                value, title = "covers Armbian", f"{model}: every feature {what} is also described in mainline {self.tag} (device tree and drivers)"
            elif c.get("state") == "missing":
                value = f"{len(c['missing'])} missing vs Armbian"
                names = {f["id"]: f["name"] for f in self.d["features"][b["soc_family"]]}
                title = f"{model}: mainline {self.tag} lacks " + ", ".join(names.get(m["feature"], m["feature"]) for m in c["missing"]) + f" that {what}"
            else:
                value = f"since {b['first_tag']}" + ("" if b.get("first_tag_exact") else " or earlier")
                title = f"{model}: in mainline Linux since {b['first_tag']}"
            (out / f"{b['id']}.svg").write_text(badge_svg(f"mainline {self.tag}", value, title))

    def sitemap(self) -> None:
        """sitemap.xml lists every page with its other-language twin and the day its
        content last changed (pagedates.py); robots.txt points to it."""
        dates = pagedates.load(self.root_data)
        rels = [p.parent.relative_to(self.out).as_posix() for p in sorted(self.out.glob("**/index.html"))]
        rels = sorted({r[3:] if r.startswith("zh/") else ("" if r in (".", "zh") else r) for r in rels})
        moved = {f"armbian/{aid}" for aid in self.paired_since()}  # those lead to a board's page
        urls = []
        for r in rels:
            if r in moved:
                continue
            rel = r + "/" if r else ""
            alts = "".join(f'<xhtml:link rel="alternate" hreflang="{"zh-Hans" if l == "zh" else "en"}" href="{e(SITE_URL + self.page_path(l, rel))}"/>'
                           for l in LANGS) + f'<xhtml:link rel="alternate" hreflang="x-default" href="{e(SITE_URL + self.page_path("en", rel))}"/>'
            for l in LANGS:
                path = self.page_path(l, rel)
                day = dates.get(path.rstrip("/") or ".")
                lastmod = f"<lastmod>{day[0]}</lastmod>" if day else ""
                urls.append(f"<url><loc>{e(SITE_URL + path)}</loc>{lastmod}{alts}</url>")
        (self.out / "sitemap.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
            'xmlns:xhtml="http://www.w3.org/1999/xhtml">\n' + "\n".join(urls) + "\n</urlset>\n")
        (self.out / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {SITE_URL}sitemap.xml\n")
        self.llms_txt()

    def llms_txt(self) -> None:
        """llms.txt (llmstxt.org): what the site is and where its data is, for a
        language model reading it on someone's behalf. Robots.txt already lets
        every crawler in."""
        d, src = self.d, self.d["sources"]
        vendors = sorted(VENDOR_NAMES.get(v, v.title()) for v in self.vendors())
        lines = [
            "# SBC Mainline", "",
            f"> For each arm64 board with a device tree in mainline Linux ({len(d['boards'])} boards, "
            f"{', '.join(vendors)}), which features the device tree describes in each release, "
            f"from which release, and how the Armbian and OpenWrt kernels differ. Generated from source "
            f"twice a day; mainline {src['latest_tag']}, updated {d['generated'][:10]}.", "",
            "Each feature of a board has one level: " + "; ".join(f"{k}: {v}" for k, v in d["levels"].items()) + ". "
            "These read the device tree and the kernel source; they are not hardware test results. "
            f"How each is decided: {SITE_URL}about/", "",
            "## Data", "",
            f"- [boards.json]({SITE_URL}data/boards.json): every board, every feature with its level, "
            "the release it arrived in and its history; Armbian and OpenWrt builds of the board",
            f"- [One board]({SITE_URL}data/board/rk3588-rock-5b.json): data/board/<id>.json, the board with its "
            "SoC's feature list; <id> is the device tree's file name without .dts",
            f"- [Changelog]({SITE_URL}data/changelog.json): what changed between runs",
            f"- [Data and badges]({SITE_URL}use/): the files, feeds and badges, and what each field means", "",
            "## Pages", "",
            f"- [All boards]({SITE_URL}): the table, with search and filters",
            f"- [A board]({SITE_URL}board/rk3588-rock-5b/): board/<id>/, its features by release",
            f"- [Only in Armbian]({SITE_URL}armbian/): {len(d['armbian_only'])} boards Armbian supports and mainline has no device tree for, "
            "armbian/<id>/ each, with what mainline still lacks",
            f"- [Releases]({SITE_URL}releases/): what each mainline release added",
            f"- [Find a board]({SITE_URL}finder/) and [Compare boards]({SITE_URL}compare/)",
            *([f"- [Check a device tree]({SITE_URL}check/): socc in the browser, for a .dts or .dtb"] if self.chk else []),
            f"- Chinese: the same pages under {SITE_URL}zh/", "",
            "## Optional", "",
            f"- [Source]({REPO}): the generator, GPL-2.0",
            f"- [Sitemap]({SITE_URL}sitemap.xml)", "",
        ]
        (self.out / "llms.txt").write_text("\n".join(lines))


def render(root: Path, out: Path, report_url: str | None = None) -> int:
    data = json.loads((root / "data/boards.json").read_text())
    return Site(data, out, root / "web", report_url).build()
