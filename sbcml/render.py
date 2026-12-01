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

import hashlib
import html
import json
import re
import shutil
from pathlib import Path

from .judge import describe

LANGS = ("en", "zh")

T = {
    "en": {
        "site": "SBC Mainline", "lang_name": "English", "other_lang": "中文",
        "boards": "Boards", "socs": "SoCs", "about": "Method",
        "nav_site": "Site", "nav_socs": "SoCs", "nav_elsewhere": "Elsewhere", "contact": "Contact", "source": "Source",
        "foot_pages": "Pages", "foot_data": "Data", "foot_about": "Which features the mainline kernel describes, board by board, generated from the kernel source and armbian/build.",
        "foot_write": "Write about any of it, including to say that something here is wrong.",
        "copyright": "Copyright", "view_source": "View page source", "about_site": "About this site",
        "changelog": "changelog.json", "back_to_top": "Back to top", "close_about": "Close About this site",
        "ab_design": "Design system", "ab_analytics": "Analytics", "ab_analytics_v": "None in the pages. The site is served through Cloudflare, which sees each request as any host does.",
        "ab_elsewhere": "Loaded from elsewhere", "ab_elsewhere_v": "Nothing. Fonts, styles and scripts are served from this domain.",
        "ab_device": "Kept on your device", "ab_device_v": "Your light or dark choice. Nothing else.",
        "ab_search": "Search", "ab_search_v": "Runs in your browser. What you type is not sent anywhere.",
        "ab_made": "Made by", "ab_source": "Source", "ab_licence": "Licence",
        "ab_strapline": "Rebuilt every day by the workflow that publishes it: new kernel releases are scanned once, Armbian is read again, and the pages are regenerated from the result.",
        "nav": "Site", "skip": "Skip to content", "theme": "Toggle light and dark theme", "menu": "Site navigation",
        "home_sub": "{n} boards, mainline {tag}",
        "home_lead": "For each board: which features the mainline kernel describes, from which release, and what Armbian ships. Generated from the kernel source and armbian/build.",
        "search": "Search boards", "all_socs": "All SoCs", "all_vendors": "All vendors",
        "armbian_any": "Armbian: any", "armbian_yes": "In Armbian", "armbian_no": "Not in Armbian",
        "count_all": "{n} boards", "count_some": "{n} of {total} boards",
        "no_match": "No matching boards", "no_match_body": "Try a shorter search or clear a filter.",
        "col_board": "Board", "col_soc": "SoC", "col_vendor": "Vendor", "col_since": "In mainline since",
        "col_described": "Described", "col_armbian": "Armbian",
        "not_in_armbian": "Not in Armbian",
        "armbian_only": "In Armbian, not in mainline",
        "armbian_only_note": "Armbian builds these, but the mainline kernel has no device tree for them.",
        "col_support": "Support", "col_branches": "Branches",
        "summary": "Summary", "features": "Features", "notes": "Notes", "armbian": "Armbian",
        "soc": "SoC", "vendor": "Vendor", "dts": "Device tree", "since": "In mainline since",
        "compatible": "Compatible",
        "armbian_board": "Board", "support": "Support", "maintainers": "Maintainers", "none": "None listed",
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
        "soc_note": "Every board with this SoC, at mainline {tag}. Described means the device tree enables the feature and a driver claims it, not that it works.",
        "on_this_page": "On this page", "toggle_jump": "On this page",
        "about_title": "Method",
        "rules": "How a feature is judged", "sources": "Sources", "data": "Data",
        "rules_body": [
            "Each board's device tree is compiled the way the kernel builds it (cc -E and dtc), for every release tag, and read back from the DTB. A hand-written map lists, per SoC, which device tree nodes make up each feature.",
            "Described: the feature's own node is enabled, every node it needs is enabled, and an in-tree driver claims each one (a compatible string in an of_device_id table under drivers/ or sound/).",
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
        "nav_site": "站点", "nav_socs": "SoC", "nav_elsewhere": "其他", "contact": "联系", "source": "源代码",
        "foot_pages": "页面", "foot_data": "数据", "foot_about": "按板子列出主线内核描述了哪些功能，由内核源码和 armbian/build 自动生成。",
        "foot_write": "关于这里的任何内容都欢迎来信，包括指出哪里写错了。",
        "copyright": "版权所有", "view_source": "查看页面源代码", "about_site": "关于本站",
        "changelog": "changelog.json", "back_to_top": "回到顶部", "close_about": "关闭关于本站",
        "ab_design": "设计系统", "ab_analytics": "访问统计", "ab_analytics_v": "页面里没有。本站经由 Cloudflare 提供，它和任何主机一样能看到每次请求。",
        "ab_elsewhere": "外部加载", "ab_elsewhere_v": "无。字体、样式和脚本都由本站提供。",
        "ab_device": "保存在你的设备上", "ab_device_v": "你选择的亮色或暗色，没有别的。",
        "ab_search": "搜索", "ab_search_v": "在你的浏览器里进行，输入的内容不会发送到任何地方。",
        "ab_made": "作者", "ab_source": "源代码", "ab_licence": "许可证",
        "ab_strapline": "发布它的工作流每天重建一次：新的内核版本只扫描一次，Armbian 每次重新读取，页面根据结果重新生成。",
        "nav": "站点", "skip": "跳到正文", "theme": "切换亮色和暗色", "menu": "站点导航",
        "home_sub": "{n} 块板子，主线 {tag}",
        "home_lead": "每块板子：主线内核描述了哪些功能、从哪个版本开始，以及 Armbian 提供什么。由内核源码和 armbian/build 自动生成。",
        "search": "搜索板子", "all_socs": "全部 SoC", "all_vendors": "全部厂商",
        "armbian_any": "Armbian：不限", "armbian_yes": "Armbian 支持", "armbian_no": "Armbian 不支持",
        "count_all": "{n} 块板子", "count_some": "{total} 块中的 {n} 块",
        "no_match": "没有匹配的板子", "no_match_body": "试试更短的关键词，或清除一个筛选条件。",
        "col_board": "板子", "col_soc": "SoC", "col_vendor": "厂商", "col_since": "进入主线",
        "col_described": "已描述", "col_armbian": "Armbian",
        "not_in_armbian": "Armbian 不支持",
        "armbian_only": "Armbian 支持但主线没有",
        "armbian_only_note": "Armbian 为这些板子构建镜像，但主线内核里没有它们的设备树。",
        "col_support": "支持等级", "col_branches": "分支",
        "summary": "概要", "features": "功能", "notes": "备注", "armbian": "Armbian",
        "soc": "SoC", "vendor": "厂商", "dts": "设备树", "since": "进入主线",
        "compatible": "Compatible",
        "armbian_board": "板子", "support": "支持等级", "maintainers": "维护者", "none": "未列出",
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
        "soc_note": "这个 SoC 的所有板子在主线 {tag} 的状态。已描述指设备树启用了这个功能且有驱动匹配，不代表能用。",
        "on_this_page": "本页内容", "toggle_jump": "本页内容",
        "about_title": "判定方法",
        "rules": "判定规则", "sources": "数据来源", "data": "数据",
        "rules_body": [
            "每块板子的设备树按内核的方式编译（cc -E 和 dtc），每个正式版本都编译一次，再从 DTB 读回。一份手写的映射表按 SoC 列出每个功能由哪些设备树节点组成。",
            "已描述：功能自己的节点已启用，它需要的每个节点都已启用，并且每个节点都有内核里的驱动匹配（drivers/ 或 sound/ 下 of_device_id 表里的 compatible 字符串）。",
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
        ("GitHub", "https://github.com/gahingwoo"),
        ("LinkedIn", "https://www.linkedin.com/in/ga-hing-woo-906aa7423/"),
        ("ORCID", "https://orcid.org/0009-0002-0840-8951"),
    ],
}
REPO = "https://github.com/gahingwoo/sbc-mainline-status"

ICON_MOON = '<svg class="pf-v6-svg icon-moon" viewBox="0 0 20 20" fill="currentColor" aria-hidden="true" role="img" width="1em" height="1em"><path d="M10.6 2a8 8 0 1 0 7.4 11 6.6 6.6 0 0 1-7.4-11Z"/></svg>'
ICON_SUN = '<svg class="pf-v6-svg icon-sun" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true" role="img" width="1em" height="1em"><circle cx="10" cy="10" r="3.6"/><path d="M10 1.5v2.2M10 16.3v2.2M1.5 10h2.2M16.3 10h2.2M4 4l1.6 1.6M14.4 14.4 16 16M4 16l1.6-1.6M14.4 5.6 16 4"/></svg>'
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


def e(s) -> str:
    """Escape for text and attribute values, quotes included."""
    return html.escape("" if s is None else str(s), quote=True)


BRANCH_ORDER = ["current", "edge", "vendor", "legacy"]


def branch_key(b: str) -> tuple:
    return (BRANCH_ORDER.index(b) if b in BRANCH_ORDER else len(BRANCH_ORDER), b)


def branch_list(branches: dict[str, str]) -> str:
    """'current 6.18, edge 7.3, vendor 6.1' in a fixed order."""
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
        self.report_url = report_url
        self.tag = data["sources"]["latest_tag"]
        self.assets = {}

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
        for name in ("site.css", "site.js", "patternfly/patternfly-site.css", "avatar.png"):
            self.assets[name] = hashlib.sha256((dst / name).read_bytes()).hexdigest()[:10]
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
                link(self.href(lang, rel, "about/"), t["about"], rel == "about/")]
        socs = [link(self.href(lang, rel, f"soc/{s}/"), SOC_NAMES.get(s, s.upper()), rel == f"soc/{s}/") for s in self.d["features"]]
        elsewhere = [link(f"mailto:{OWNER['email']}", t["contact"])] + [link(u, n) for n, u in OWNER["elsewhere"]] + [link(REPO, t["source"])]
        return section("site", t["nav_site"], site) + section("socs", t["nav_socs"], socs) + section("elsewhere", t["nav_elsewhere"], elsewhere)

    def footer(self, lang: str, rel: str) -> str:
        t = T[lang]
        up = self.up(lang, rel)
        pages = [(self.href(lang, rel, ""), t["boards"])] + [(self.href(lang, rel, f"soc/{s}/"), SOC_NAMES.get(s, s.upper())) for s in self.d["features"]] + [(self.href(lang, rel, "about/"), t["about"])]
        data = [(f"{up}data/boards.json", "boards.json"), (f"{up}data/changelog.json", t["changelog"]), (REPO, t["source"])]
        if self.report_url:
            data.append((self.report_url, t["report"]))

        def col(title, links):
            a = "".join(f'<a href="{e(h)}">{e(n)}</a>' for h, n in links)
            return (f'<div class="pf-v6-l-grid__item pf-m-6-col-on-sm pf-m-3-col-on-lg"><p class="foot-title">{e(title)}</p>'
                    f'<nav aria-label="{e(title)}">{a}</nav></div>')

        year = self.d["generated"][:4]
        page_src = f"{REPO}/blob/main/sbcml/render.py"
        return f"""      <footer class="pf-v6-c-page__main-section site-footer">
        <div class="pf-v6-c-page__main-body">
          <div class="pf-v6-l-grid pf-m-gutter">
            {col(t['foot_pages'], pages)}
            {col(t['foot_data'], data)}
            {col(t['nav_elsewhere'], [(u, n) for n, u in OWNER['elsewhere']])}
            <div class="pf-v6-l-grid__item pf-m-12-col-on-sm pf-m-3-col-on-lg">
              <a class="foot-brand" href="{e(OWNER['home'])}"><img class="foot-mark" src="{e(self.asset(lang, rel, 'avatar.png'))}" width="420" height="420" alt="" loading="lazy"><span class="foot-name">{e(OWNER['name'])}</span></a>
              <p class="foot-about">{e(t['foot_about'])}</p>
              <address><a href="mailto:{e(OWNER['email'])}">{e(OWNER['email'])}</a><br>{e(t['foot_write'])}</address>
            </div>
          </div>
        </div>
      </footer>
      <section class="pf-v6-c-page__main-section pf-m-no-fill foot-legal" aria-label="{e(t['about_site'])}">
        <div class="pf-v6-c-page__main-body">
          <span>{e(t['copyright'])} &copy; {e(year)} {e(OWNER['name'])}</span>
          <span><a href="{e(page_src)}">{e(t['view_source'])}</a></span>
          <span><button class="link-button" type="button" id="about-page-open">{e(t['about_site'])}</button></span>
          <span><a href="mailto:{e(OWNER['email'])}">{e(t['contact'])}</a></span>
        </div>
      </section>
"""

    def about_dialog(self, lang: str) -> str:
        t = T[lang]
        pf_version = (self.web / "patternfly/VERSION").read_text().split()[1]
        rows = [(t["ab_design"], e(f"PatternFly {pf_version}")), (t["ab_analytics"], e(t["ab_analytics_v"])),
                (t["ab_elsewhere"], e(t["ab_elsewhere_v"])), (t["ab_device"], e(t["ab_device_v"])),
                (t["ab_search"], e(t["ab_search_v"])),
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
<div class="pf-v6-c-back-to-top pf-m-hidden" id="back-to-top">
  <a class="pf-v6-c-button pf-m-primary" href="#main-content"><span class="pf-v6-c-button__text">{e(t['back_to_top'])}</span><span class="pf-v6-c-button__icon pf-m-end">{ICON_UP}</span></a>
</div>
"""

    def shell(self, lang: str, rel: str, title: str, body: str, rail: str = "", doc: bool = True, description: str = "") -> str:
        t = T[lang]
        other = "zh" if lang == "en" else "en"
        other_href = self.up(lang, rel) + self.page_path(other, rel)
        cls = " doc-page" if doc else ""
        cls += " with-rail" if rail else ""
        full_title = f"{title} · {t['site']}" if title != t["site"] else t["site"]
        return f"""<!doctype html>
<html lang="{'zh-Hans' if lang == 'zh' else 'en'}" class="no-js">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(full_title)}</title>
<meta name="description" content="{e(description or t['home_lead'])}">
<link rel="alternate" hreflang="{other}" href="{e(other_href)}">
<script>
  (function () {{
    var r = document.documentElement, saved = null;
    r.classList.remove('no-js');
    try {{ saved = localStorage.getItem('theme'); }} catch (e) {{}}
    if (saved === 'dark' || (!saved && window.matchMedia('(prefers-color-scheme: dark)').matches)) r.classList.add('pf-v6-theme-dark');
  }})();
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
        <a class="pf-v6-c-masthead__logo brand" href="{e(self.href(lang, rel, ''))}"><span class="brand-name">{e(t['site'])}</span></a>
      </div>
    </div>
    <div class="pf-v6-c-masthead__content">
      <a class="pf-v6-c-button pf-m-plain" href="{e(other_href)}" hreflang="{other}" lang="{'zh-Hans' if other == 'zh' else 'en'}"><span class="pf-v6-c-button__text">{e(t['other_lang'])}</span></a>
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
      <section class="pf-v6-c-page__main-section pf-m-limit-width" aria-label="{e(title)}">
        <div class="pf-v6-c-page__main-body">
{rail}          <div class="page-content">
{body}
          </div>
        </div>
      </section>
{self.footer(lang, rel)}    </main>
  </div>
</div>
{self.about_dialog(lang)}<script src="{e(self.asset(lang, rel, 'site.js'))}"></script>
</body>
</html>
"""

    def write(self, lang: str, rel: str, page: str) -> None:
        p = self.out / self.page_path(lang, rel) / "index.html"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(email_off(page))

    # ---- pieces ------------------------------------------------------------
    @staticmethod
    def head(title: str, subtitle: str = "", lead: str = "") -> str:
        sub = f'<span class="subtitle">{e(subtitle)}</span>' if subtitle else ""
        lead_html = f'<p class="page-lead">{e(lead)}</p>' if lead else ""
        return f'<div class="page-head"><h1 class="page-title">{e(title)}{sub}</h1>{lead_html}</div>'

    @staticmethod
    def card(cid: str, title: str, body: str, count: str = "") -> str:
        c = f'<span class="count">{e(count)}</span>' if count else ""
        return (f'<section class="section" id="{e(cid)}" aria-labelledby="{e(cid)}-title"><div class="pf-v6-c-card">'
                f'<div class="pf-v6-c-card__title"><h2 class="pf-v6-c-card__title-text" id="{e(cid)}-title">{e(title)}{c}</h2></div>'
                f'<div class="pf-v6-c-card__body">{body}</div></div></section>')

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
        li = "".join(f'<li class="pf-v6-c-jump-links__item"><a class="pf-v6-c-jump-links__link" href="#{e(i)}">'
                     f'<span class="pf-v6-c-jump-links__link-text">{e(label)}</span></a></li>' for i, label in items)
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

    # ---- pages -------------------------------------------------------------
    def home(self, lang: str) -> None:
        t, d, rel = T[lang], self.d, ""
        boards = d["boards"]
        socs = sorted({b["soc"] for b in boards})
        vendors = sorted({b["vendor"] for b in boards if b["vendor"]})

        def opts(values, all_label):
            return f'<option value="">{e(all_label)}</option>' + "".join(f'<option value="{e(v)}">{e(v.upper() if v.startswith("rk") else v)}</option>' for v in values)

        def select(key, label, options):
            return (f'<div class="pf-v6-c-toolbar__item"><span class="pf-v6-c-form-control">'
                    f'<select aria-label="{e(label)}" data-filter="{key}">{options}</select>'
                    f'<span class="pf-v6-c-form-control__utilities"><span class="pf-v6-c-form-control__toggle-icon">{ICON_ANGLE}</span></span></span></div>')

        toolbar = f"""<div class="pf-v6-c-toolbar card-toolbar"><div class="pf-v6-c-toolbar__content"><div class="pf-v6-c-toolbar__content-section">
<div class="pf-v6-c-toolbar__item search-item"><div class="pf-v6-c-text-input-group"><div class="pf-v6-c-text-input-group__main pf-m-icon">
<span class="pf-v6-c-text-input-group__text"><span class="pf-v6-c-text-input-group__icon">{ICON_SEARCH}</span>
<input class="pf-v6-c-text-input-group__text-input" type="search" id="board-search" placeholder="{e(t['search'])}" aria-label="{e(t['search'])}" autocomplete="off" spellcheck="false"></span></div></div></div>
{select('soc', t['all_socs'], opts(socs, t['all_socs']))}
{select('vendor', t['all_vendors'], opts(vendors, t['all_vendors']))}
{select('armbian', t['armbian_any'], f'<option value="">{e(t["armbian_any"])}</option><option value="yes">{e(t["armbian_yes"])}</option><option value="no">{e(t["armbian_no"])}</option>')}
<div class="pf-v6-c-toolbar__item result-count" id="result-count" aria-live="polite" data-all="{e(t['count_all'])}" data-some="{e(t['count_some'])}">{e(t['count_all'].format(n=len(boards)))}</div>
</div></div></div>"""

        rows = []
        for b in sorted(boards, key=lambda b: (b["model"] or b["id"]).lower()):
            fs = b["features"].values()
            described = sum(1 for f in fs if f["level"] == "described")
            relevant = sum(1 for f in fs if f["level"] != "absent")
            arm_names = " ".join((a["name"] or "") + " " + a["id"] for a in b["armbian"])
            search = " ".join([b["model"] or "", b["id"], b["soc"], b["vendor"] or "", arm_names]).lower()
            link = self.href(lang, rel, f"board/{b['id']}/")
            rows.append(
                f'<tr class="pf-v6-c-table__tr" data-search="{e(search)}" data-soc="{e(b["soc"])}" data-vendor="{e(b["vendor"])}" data-armbian="{"yes" if b["armbian"] else "no"}">'
                f'<td class="pf-v6-c-table__td" data-label="{e(t["col_board"])}"><a href="{e(link)}">{e(b["model"] or b["id"])}</a></td>'
                f'<td class="pf-v6-c-table__td nowrap-md" data-label="{e(t["col_soc"])}">{e(b["soc"].upper())}</td>'
                f'<td class="pf-v6-c-table__td nowrap-md" data-label="{e(t["col_vendor"])}">{e(b["vendor"])}</td>'
                f'<td class="pf-v6-c-table__td nowrap-md" data-label="{e(t["col_since"])}">{e(b["first_tag"])}</td>'
                f'<td class="pf-v6-c-table__td nowrap-md" data-label="{e(t["col_described"])}">{described} / {relevant}</td>'
                f'<td class="pf-v6-c-table__td nowrap-md" data-label="{e(t["col_armbian"])}">{self.armbian_summary(lang, b["armbian"])}</td></tr>')
        th = "".join(f'<th class="pf-v6-c-table__th{" pf-m-fit-content nowrap-md" if i else ""}" scope="col">{e(t[c])}</th>' for i, c in
                     enumerate(["col_board", "col_soc", "col_vendor", "col_since", "col_described", "col_armbian"]))
        empty = f"""<div class="pf-v6-c-empty-state" id="board-empty" hidden><div class="pf-v6-c-empty-state__content"><div class="pf-v6-c-empty-state__header">
<div class="pf-v6-c-empty-state__title"><h2 class="pf-v6-c-empty-state__title-text">{e(t['no_match'])}</h2></div></div>
<div class="pf-v6-c-empty-state__body">{e(t['no_match_body'])}</div></div></div>"""
        table = (f'<table class="pf-v6-c-table pf-m-compact pf-m-grid-md board-table" id="board-table" aria-label="{e(t["boards"])}">'
                 f'<thead class="pf-v6-c-table__thead"><tr class="pf-v6-c-table__tr">{th}</tr></thead>'
                 f'<tbody class="pf-v6-c-table__tbody">{"".join(rows)}</tbody></table>{empty}')

        only_rows = []
        for a in d["armbian_only"]:
            brs = branch_list({b: v["kernel_major_minor"] or "" for b, v in a["branches"].items()})
            only_rows.append(
                f'<tr class="pf-v6-c-table__tr"><td class="pf-v6-c-table__td" data-label="{e(t["col_board"])}"><a href="{e(a["page"])}">{e(a["name"] or a["id"])}</a></td>'
                f'<td class="pf-v6-c-table__td nowrap-md" data-label="{e(t["col_support"])}">{e(support(a["support"], lang))}</td>'
                f'<td class="pf-v6-c-table__td" data-label="{e(t["col_branches"])}">{e(brs)}</td></tr>')
        only_th = "".join(f'<th class="pf-v6-c-table__th" scope="col">{e(t[c])}</th>' for c in ["col_board", "col_support", "col_branches"])
        only = (f'<p class="card-note">{e(t["armbian_only_note"])}</p>'
                f'<table class="pf-v6-c-table pf-m-compact pf-m-grid-md board-table" aria-label="{e(t["armbian_only"])}">'
                f'<thead class="pf-v6-c-table__thead"><tr class="pf-v6-c-table__tr">{only_th}</tr></thead>'
                f'<tbody class="pf-v6-c-table__tbody">{"".join(only_rows)}</tbody></table>')

        body = (self.head(t["boards"], t["home_sub"].format(n=len(boards), tag=self.tag), t["home_lead"])
                + self.card("boards", t["boards"], toolbar + table)
                + self.card("armbian-only", t["armbian_only"], only, str(len(d["armbian_only"]))))
        self.write(lang, rel, self.shell(lang, rel, t["site"], body, doc=False))

    def level_cell(self, lang: str, level: str | None) -> str:
        if level is None:
            return '<td class="pf-v6-c-table__td"></td>'
        return f'<td class="pf-v6-c-table__td level-{e(level)}">{e(T[lang]["levels"][level])}</td>'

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
                f'<td class="pf-v6-c-table__td nowrap-md level-{e(lvl)}" data-label="{e(self.tag)}">{e(t["levels"][lvl])}</td>'
                f'<td class="pf-v6-c-table__td nowrap-md" data-label="{e(t["col_from"])}">{e(st["since"] or "")}</td>'
                f'<td class="pf-v6-c-table__td history" data-label="{e(t["col_history"])}">{e(history)}</td></tr>')
            if lvl == "partial":
                notes.append(f"<li><strong>{e(fname(f, lang))}</strong>: {e('; '.join(describe(p, lang) for p in st['problems']))}</li>")
        th = (f'<th class="pf-v6-c-table__th" scope="col">{e(t["col_feature"])}</th>'
              f'<th class="pf-v6-c-table__th pf-m-fit-content nowrap-md" scope="col">{e(self.tag)}</th>'
              f'<th class="pf-v6-c-table__th pf-m-fit-content nowrap-md" scope="col">{e(t["col_from"])}</th>'
              f'<th class="pf-v6-c-table__th" scope="col">{e(t["col_history"])}</th>')
        matrix = (f'<p class="card-note">{e(t["matrix_note"])}</p>'
                  f'<table class="pf-v6-c-table pf-m-compact pf-m-grid-md feature-table" aria-label="{e(t["features"])}">'
                  f'<thead class="pf-v6-c-table__thead"><tr class="pf-v6-c-table__tr">{th}</tr></thead>'
                  f'<tbody class="pf-v6-c-table__tbody">{"".join(rows)}</tbody></table>')

        summary = self.kv([
            (t["soc"], e(b["soc"].upper())),
            (t["vendor"], e(b["vendor"])),
            (t["dts"], f'<a href="{e(b["dts_url"])}"><code>{e(b["dts"])}</code></a>'),
            (t["since"], e(b["first_tag"])),
            (t["compatible"], "<br>".join(f"<code>{e(c)}</code>" for c in b["compatible"])),
        ])

        if b["armbian"]:
            blocks = []
            for a in b["armbian"]:
                br_lines = []
                for name, v in sorted(a["branches"].items(), key=lambda kv: branch_key(kv[0])):
                    if v.get("kernel"):
                        detail = t["vendor_kernel"] if v["vendor_kernel"] else (t["mainline_plus"].format(tag=v["mainline_tag"]) if v.get("mainline_tag") else "")
                        line = f"{e(name)}: {e(t['kernel'].format(v=v['kernel']))}"
                        if detail:
                            line += f'<span class="meta">{e(detail)}</span>'
                    else:
                        line = f"{e(name)}: <span class=\"pf-v6-u-text-color-subtle\">{e(t['no_package'])}</span>"
                    br_lines.append(f"<li>{line}</li>")
                maint = ", ".join(a["maintainers"]) or t["none"]
                blocks.append(self.kv([
                    (t["armbian_board"], f'<a href="{e(a["page"])}">{e(a["name"] or a["id"])}</a><span class="meta"><code>{e(a["id"])}</code></span>'),
                    (t["support"], e(support(a["support"], lang))),
                    (t["maintainers"], e(maint)),
                    (t["branches"], f'<ul class="plain-list">{"".join(br_lines)}</ul>'),
                ]))
            armbian = "".join(blocks)
        else:
            armbian = f'<p>{e(t["no_armbian"])}</p>'

        title = b["model"] or b["id"]
        body = self.head(title, b["soc"].upper()) + self.card("summary", t["summary"], summary) \
            + self.card("armbian", t["armbian"], armbian) + self.card("features", t["features"], matrix)
        rail_items = [("summary", t["summary"]), ("armbian", t["armbian"]), ("features", t["features"])]
        if notes:
            body += self.card("notes", t["notes"], f'<p class="card-note">{e(t["partial_notes"].format(tag=self.tag))}</p><ul>{"".join(notes)}</ul>')
            rail_items.append(("notes", t["notes"]))
        self.write(lang, rel, self.shell(lang, rel, title, body, rail=self.rail(lang, rail_items),
                                         description=f"{title}: mainline Linux and Armbian feature status"))

    def soc(self, lang: str, soc: str) -> None:
        t, rel = T[lang], f"soc/{soc}/"
        feats = self.d["features"][soc]
        boards = sorted((b for b in self.d["boards"] if b["soc_family"] == soc), key=lambda b: (b["model"] or b["id"]).lower())
        head_cells = "".join(f'<th class="pf-v6-c-table__th col-feature" scope="col">{e(fname(f, lang))}</th>' for f in feats)
        rows = []
        for b in boards:
            link = self.href(lang, rel, f"board/{b['id']}/")
            cells = "".join(self.level_cell(lang, b["features"][f["id"]]["level"]) for f in feats)
            rows.append(f'<tr class="pf-v6-c-table__tr"><th class="pf-v6-c-table__th pf-v6-c-table__sticky-cell pf-m-border-right" scope="row">'
                        f'<a href="{e(link)}">{e(b["model"] or b["id"])}</a><span class="hint">{e(b["soc"].upper())}</span></th>{cells}</tr>')
        table = (f'<p class="card-note">{e(t["soc_note"].format(tag=self.tag))}</p>'
                 f'<div class="pf-v6-c-scroll-outer-wrapper matrix-wrap"><div class="pf-v6-c-scroll-inner-wrapper">'
                 f'<table class="pf-v6-c-table pf-m-compact matrix" aria-label="{e(SOC_NAMES.get(soc, soc))}">'
                 f'<thead class="pf-v6-c-table__thead"><tr class="pf-v6-c-table__tr"><th class="pf-v6-c-table__th pf-v6-c-table__sticky-cell pf-m-border-right" scope="col">{e(t["col_board"])}</th>{head_cells}</tr></thead>'
                 f'<tbody class="pf-v6-c-table__tbody">{"".join(rows)}</tbody></table></div></div>')
        name = SOC_NAMES.get(soc, soc.upper())
        body = self.head(name, t["soc_sub"].format(n=len(boards), tag=self.tag)) + self.card("boards", t["boards"], table, str(len(boards)))
        self.write(lang, rel, self.shell(lang, rel, name, body, doc=False))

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
        body = self.head(t["about_title"]) + self.card("rules", t["rules"], rules) \
            + self.card("sources", t["sources"], sources) + self.card("data", t["data"], self.kv(data_rows))
        self.write(lang, rel, self.shell(lang, rel, t["about_title"], body,
                                         rail=self.rail(lang, [("rules", t["rules"]), ("sources", t["sources"]), ("data", t["data"])])))

    def build(self) -> int:
        if self.out.exists():
            shutil.rmtree(self.out)
        self.out.mkdir(parents=True)
        self.copy_assets()
        (self.out / "data/boards.json").write_text(json.dumps(self.d, ensure_ascii=False))
        log = self.root_data / "changelog.json"
        (self.out / "data/changelog.json").write_text(log.read_text() if log.exists() else "[]\n")
        n = 0
        for lang in LANGS:
            self.home(lang)
            self.about(lang)
            for soc in self.d["features"]:
                self.soc(lang, soc)
            for b in self.d["boards"]:
                self.board(lang, b)
            n += 2 + len(self.d["features"]) + len(self.d["boards"])
        (self.out / ".nojekyll").write_text("")
        return n


def render(root: Path, out: Path, report_url: str | None = None) -> int:
    data = json.loads((root / "data/boards.json").read_text())
    return Site(data, out, root / "web", report_url).build()
