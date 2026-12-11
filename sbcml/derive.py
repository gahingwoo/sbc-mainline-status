"""Derive a SoC's feature map from the kernel itself, and compare it with the
hand-written one in features/<soc>.yaml.

A hand map says two things: which SoC nodes make a feature, and which other
nodes that feature needs. Both are in the kernel:

  * what a node is: its compatible's binding lives under a directory of
    Documentation/devicetree/bindings that says (display/, gpu/, net/,
    mmc/, usb/, pci/, media/, iio/adc/, thermal/, sound/, ...);
  * what it needs: its own links, phys = <&phy> and the OF graph's
    remote-endpoint (HDMI -> the display controller driving it).

This module only measures how close that gets to the hand maps (`python -m
sbcml derive`); nothing on the site uses it yet.
"""

from __future__ import annotations

import re
import struct
import subprocess
from pathlib import Path

import yaml

from . import kernel as K
from .dts import CARD

BINDINGS = "Documentation/devicetree/bindings"


# ---------------------------------------------------------------- bindings --

def bindings_checkout(repo: Path, tag: str) -> Path:
    """A sparse, blobless checkout of the bindings at a release (its own
    repository: the scan's checkout and its fingerprint stay as they are)."""
    if not (repo / ".git").exists():
        repo.mkdir(parents=True, exist_ok=True)
        K.git(repo, "init", "-q")
        K.git(repo, "remote", "add", "origin", K.REMOTE)
        K.git(repo, "config", "extensions.partialClone", "origin")
        K.git(repo, "config", "remote.origin.promisor", "true")
        K.git(repo, "config", "remote.origin.partialclonefilter", "blob:none")
    K.git(repo, "sparse-checkout", "set", "--no-cone", f"/{BINDINGS}/")
    have = subprocess.run(["git", "-C", str(repo), "rev-parse", "-q", "--verify", f"refs/tags/{tag}^{{commit}}"],
                          capture_output=True).returncode == 0
    if not have:
        K.git(repo, "fetch", "-q", "--depth=1", "--filter=blob:none", "--no-tags", "origin", f"refs/tags/{tag}:refs/tags/{tag}")
    # the checkout fetches every binding's blob in one request, which has
    # stalled with no traffic: give it a time limit and try again
    for n in range(3):
        try:
            subprocess.run(["git", "-C", str(repo), "checkout", "-q", "-f", tag], check=True, timeout=240)
            break
        except subprocess.TimeoutExpired:
            (repo / ".git/index.lock").unlink(missing_ok=True)  # left by the killed git
            if n == 2:
                raise
    return repo / BINDINGS


def _compatibles(schema) -> set[str]:
    """Every vendor,name string under a binding's properties: compatible."""
    out: set[str] = set()
    comp = ((schema or {}).get("properties") or {}).get("compatible")

    def walk(x):
        if isinstance(x, str):
            if re.fullmatch(r"[a-z0-9-]+,[a-z0-9.+_-]+|generic-[a-z0-9-]+|simple-audio-card", x):
                out.add(x)
        elif isinstance(x, dict):
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(comp)
    return out


def bindings_index(root: Path) -> dict[str, str]:
    """compatible -> its binding's path under the bindings directory."""
    idx: dict[str, str] = {}
    sub: list[tuple[str, str]] = []
    for f in sorted(root.rglob("*.yaml")):
        try:
            schema = yaml.safe_load(f.read_text(errors="replace"))
        except yaml.YAMLError:
            continue
        for c in _compatibles(schema):
            idx.setdefault(c, str(f.relative_to(root)))
        # a child node the binding describes with its own compatible (the
        # Amphion VPU's decoder and encoder cores), after every top-level one
        for key in ("properties", "patternProperties"):
            for v in ((schema or {}).get(key) or {}).values() if isinstance(schema, dict) else ():
                if isinstance(v, dict):
                    sub += [(c, str(f.relative_to(root))) for c in sorted(_compatibles(v))]
    for c, f in sub:
        idx.setdefault(c, f)
    # a binding not yet converted to YAML (Tegra186's EQOS and PCIe): the
    # quoted compatibles of its text, after every YAML one
    for f in sorted(root.rglob("*.txt")):
        for c in re.findall(r'"([a-z0-9][a-z0-9-]*,[a-z0-9][a-z0-9.,_+-]*)"', f.read_text(errors="replace")):
            idx.setdefault(c, str(f.relative_to(root)))
    return idx


# ------------------------------------------------------------------- links --

# properties the SoC spec reads (spec.py): raw bytes, decoded there
SPEC_PROPS = {"device_type", "operating-points-v2", "opp-hz", "cache-size", "cache-level", "next-level-cache",
              "d-cache-size", "i-cache-size", "num-lanes", "max-link-speed", "phy-mode", "max-speed", "phandle", "phy-handle", "maximum-speed", "dr_mode"}
# where a CPU's frequency is set when the tree has no OPP table: a v1 table, a
# clock or performance domain served by firmware or a hardware block
CPU_FREQ_PROPS = {"operating-points", "clocks", "performance-domains", "qcom,freq-domain", "power-domains"}
# what an MMC controller is used for, as the boards' trees say (mmc-controller-common.yaml)
MMC_PROPS = {"non-removable", "no-sd", "no-sdio", "no-mmc", "cd-gpios", "broken-cd", "cap-sdio-irq", "mmc-pwrseq",
             "keep-power-in-suspend", "cap-mmc-highspeed", "cap-sd-highspeed", "mmc-hs200-1_8v", "mmc-hs400-1_8v",
             "mmc-ddr-1_8v", "sd-uhs-sdr50", "sd-uhs-sdr104", "bus-width"}
# a device's link to a part it cannot work without, given as a plain phandle
# list by its vendor's binding: i.MX ChipIdea's USB PHY,
# MediaTek's codec firmware processor, a Tegra SOR's DP AUX channel,
# MediaTek's sound card's audio front end (mtk-soundcard-driver.c), the
# i.MX HDMI sound card's CPU DAI (imx-hdmi.c)
PHANDLE_DEPS = {"fsl,usbphy", "mediatek,scp", "mediatek,vpu", "nvidia,dpaux", "mediatek,platform", "audio-cpu"}
# what a Tegra SOR drives, as the boards' trees wire it: an HDMI connector's
# DDC bus and supply, or a DisplayPort AUX channel
SOR_PROPS = {"nvidia,ddc-i2c-bus", "hdmi-supply", "nvidia,dpaux"}


def tree_links(blob: bytes) -> dict:
    """From a DTB: {"nodes": {path: {"compatible", "status", "phys",
    "endpoints"}}, "labels"}, with phys and each OF-graph endpoint's
    remote-endpoint as node paths (via phandle)."""
    (magic, _t, off_struct, off_strings, _r, _v, _l, _c, size_strings, size_struct) = struct.unpack_from(">10I", blob, 0)
    strings = blob[off_strings:off_strings + size_strings]
    nodes, labels, by_phandle, raw_links, ncells = {}, {}, {}, [], {}
    stack, off, end = [], off_struct, off_struct + size_struct

    def cstr(buf, o):
        e = buf.index(b"\0", o)
        return buf[o:e].decode("ascii", "replace"), e + 1
    while off < end:
        (tok,) = struct.unpack_from(">I", blob, off)
        off += 4
        if tok == 1:
            name, off = cstr(blob, off)
            off = (off + 3) & ~3
            path = "/" if not stack else stack[-1].rstrip("/") + "/" + name
            stack.append(path)
            nodes[path] = {"compatible": [], "status": "okay", "phys": [], "deps": [], "remote": [], "props": {}}
        elif tok == 2:
            stack.pop()
        elif tok == 3:
            length, nameoff = struct.unpack_from(">II", blob, off)
            off += 8
            raw = blob[off:off + length]
            off = (off + length + 3) & ~3
            pname, _ = cstr(strings, nameoff)
            cur = stack[-1]
            if cur == "/__symbols__":
                labels[pname] = raw.rstrip(b"\0").decode("ascii", "replace")
            elif pname == "compatible":
                nodes[cur]["compatible"] = [s.decode("ascii", "replace") for s in raw.rstrip(b"\0").split(b"\0")]
            elif pname == "status":
                st = raw.rstrip(b"\0").decode("ascii", "replace")
                nodes[cur]["status"] = "okay" if st == "ok" else st
            elif pname == "phandle" and length == 4:
                by_phandle[struct.unpack(">I", raw)[0]] = cur
            elif (pname in ("phys", "remote-endpoint", "iommus", "sound-dai", "mboxes") or pname in PHANDLE_DEPS) and length >= 4:
                raw_links.append((cur, pname, raw))
            elif pname in ("#phy-cells", "#iommu-cells", "#sound-dai-cells", "#mbox-cells") and length == 4:
                ncells[(cur, pname)] = struct.unpack(">I", raw)[0]
            if pname in SPEC_PROPS or pname in MMC_PROPS or pname in SOR_PROPS or pname in CPU_FREQ_PROPS:
                nodes[cur]["props"][pname] = raw
        elif tok == 9:
            break
    for path, pname, raw in raw_links:
        cells = struct.unpack(f">{len(raw) // 4}I", raw)
        if pname == "remote-endpoint":
            if cells[0] in by_phandle:
                nodes[path]["remote"].append(by_phandle[cells[0]])
        elif pname in PHANDLE_DEPS:
            # phandles only, no arguments
            nodes[path]["deps"] += [by_phandle[c] for c in cells if c in by_phandle]
        else:
            # phys/iommus = <&node args...>, each phandle followed by as many
            # arguments as its node's #phy-cells/#iommu-cells: an argument is
            # not a phandle, though its number may be one (Tegra194 sdmmc4's
            # stream ID is dpaux3's phandle). A sound card's DAIs and a
            # device's mailboxes are needs too, kept apart from its PHYs.
            key = {"phys": "#phy-cells", "iommus": "#iommu-cells", "sound-dai": "#sound-dai-cells", "mboxes": "#mbox-cells"}[pname]
            into, i = ("phys" if pname in ("phys", "iommus") else "deps"), 0
            while i < len(cells):
                target = by_phandle.get(cells[i])
                if target is None or (target, key) not in ncells:
                    break  # not a provider: the rest cannot be read
                nodes[path][into].append(target)
                i += 1 + ncells[(target, key)]
    return {"nodes": nodes, "labels": labels}


def device_of(path: str, nodes: dict) -> str:
    """The device an OF-graph endpoint belongs to: up past endpoint/port/ports."""
    while path != "/" and not nodes.get(path, {}).get("compatible"):
        path = path.rsplit("/", 1)[0] or "/"
    return path


def links_of(path: str, nodes: dict) -> set[str]:
    """The devices a node needs: its phys and mailboxes, the devices at the
    far end of its OF-graph endpoints (an HDMI encoder's display controller),
    and a sound card's DAIs (given in its link subnodes)."""
    # a phy given as a port child (usb2phy@8000/host-port) is its device's
    out = {device_of(p, nodes) for p in nodes[path]["phys"] + nodes[path]["deps"]}
    for p, n in nodes.items():
        if p.startswith(path + "/"):
            out |= {device_of(r, nodes) for r in n["remote"]}
            if not n["compatible"]:
                # simple-audio-card,cpu: the card's own; a PCIe root port's
                # PHY (pcie@0 under Qualcomm's controller): the controller's
                out |= {device_of(r, nodes) for r in n["deps"] + n["phys"]}
    out.discard(path)
    return out


# ---------------------------------------------------------------- classify --

def classify(compatibles: list[str], idx: dict[str, str], path: str = "") -> str | None:
    """What a node is, from its binding's directory and its compatible: a
    feature (hdmi, gpu, ethernet, mmc, ...), a support node a feature needs
    ("display", "phy", "i2s"), or None. A syscon is a block of registers
    others use, never a feature itself (RK3576's npu_grf is not the NPU)."""
    kind = _classify(compatibles, idx, path)
    return None if "syscon" in compatibles and kind not in SUPPORT else kind


def _classify(compatibles: list[str], idx: dict[str, str], path: str = "") -> str | None:
    binding = next((idx[c] for c in compatibles if c in idx), None)
    if binding is None:
        return None
    b, c = binding.lower(), " ".join(compatibles).lower()
    name = path.rsplit("/", 1)[-1].split("@")[0].lower()
    top = b.split("/")[0]
    if top == "iommu":
        return "iommu"
    if top == "mailbox":
        return "mbox"  # a mailbox a device talks to its firmware through (i.MX8 VPU's MU)
    if top == "interconnect":
        return None  # a bus, whatever it serves (Qualcomm's npu-noc is not the NPU)
    if top == "remoteproc" or top == "media" and "mediatek" in c and re.search(r"-vpu\b", c):
        return "fw"  # a processor a device's firmware runs on (MediaTek's SCP and MT8173 VPU for the codecs)
    if "phy" in c.replace("phy-", "") and top in ("display", "phy") or name.endswith("phy"):
        return "phy"  # an HDMI or DSI PHY is what HDMI needs, not HDMI
    if name.startswith("npu") or "npu" in c:
        return "npu"  # Vivante cores bind under gpu/
    if top == "sound" and "hdmi" in name:
        return "hdmi_audio"  # the HDMI sound card (simple-audio-card)
    if top == "rng":
        return "rng"
    if top == "ufs":
        return "ufs"
    if top == "spi" and any(k in c for k in ("sfc", "qspi", "fspi")):
        return "spi_flash"
    if "v3d" in b.rsplit("/", 1)[-1] or "adreno" in c and "gmu" not in c:
        return "gpu"  # Broadcom's V3D (Pi 3) and Qualcomm's Adreno: bindings under display/
    if top == "media" and any(k in c for k in ("venus", "iris")):
        return "vdec"  # Qualcomm's video codec block, decode and encode
    if top == "display":
        if re.search(r"-hdmi-pai\b", c):
            return "i2s"  # i.MX8MP's HDMI audio interface: what HDMI audio needs, not HDMI
        if re.search(r"-hdmi-pvi\b", c):
            return "display"  # i.MX8MP's HDMI video interface: the display path into the HDMI TX
        if "padctl" in c:
            return "phy"  # Tegra186's DSI pad control: pads, not a DSI host
        if "hdmi" in b or "hdmi" in c:
            return "hdmi_rx" if ("receiver" in c or "hdmirx" in c or "hdmi-rx" in c or "/media/" in b) else "hdmi"
        if "dsi" in b or "dsi" in c:
            return "dsi"
        if re.search(r"-dp-intf\b", c):
            return "display"  # MediaTek's DP interface: the display path that feeds a DP or eDP transmitter
        if re.search(r"(^|[-/,])e?dp([-.]|$)", b) or re.search(r"[-,]e?dp\b", c) or "mhdp" in c:
            return "dp"  # Cadence MHDP8546 is a DisplayPort transmitter
        return "display"
    if top == "gpu":
        if "/host1x/" in b:
            # Tegra's host1x engines are not the GPU: NVDEC decodes, NVENC
            # encodes video; VIC, NVJPG and host1x itself are neither
            return "vdec" if "nvdec" in c else "venc" if "nvenc" in c else None
        return "gpu"
    if top == "npu" or "rknn" in c or "npu" in b.split("/")[-1]:
        return "npu"
    if top == "accel":
        return "npu"
    if top == "net" and not any(k in b for k in ("wireless", "can", "bluetooth", "dsa", "mdio", "phy")):
        # not a MAC: TI's CPTS and ICSS IEP (PTP clocks), Qualcomm's IPA and
        # BAM-DMUX (the modem's data path), NXP's ENETC IERB and NETC block
        # control (registers that set up the ports), an SFP cage (the board's)
        return None if re.search(r"-cpts\b|-iep\b|-ipa\b|bam-dmux|-ierb\b|netc-blk-ctrl|^sff,|\bsff,", c) else "ethernet"
    if top == "mmc":
        return "mmc"
    if top == "usb":
        if any(k in c for k in ("dwc3", "xhci", "cdns,usb3")) or "xusb" in c and "padctl" not in c and "-dev" not in c:
            return "usb3"  # NVIDIA's XUSB host is an xHCI; Cadence USB3 (TI J7, AM64, i.MX8QM)
        if any(k in c for k in ("ehci", "ohci")):
            return "usb2"
        # DWC2 and ChipIdea by their bindings too: Pi 3's brcm,bcm2835-usb and
        # i.MX's fsl,imx8mm-usb say nothing themselves
        return "usb_otg" if any(k in c for k in ("musb", "dwc2", "otg")) or any(k in b for k in ("dwc2", "ci-hdrc", "chipidea")) else None
    if top == "pci":
        return None if c.endswith("-ep") or "-ep " in c or name.endswith("-ep") else "pcie"
    if top == "ata":
        return "sata"
    if top == "media":
        if any(k in c for k in ("hdmirx", "hdmi-rx")):
            return "hdmi_rx"
        if "jpeg" in c or "jpeg" in b.rsplit("/", 1)[-1]:
            return None  # a JPEG codec is not video (TI's E5010)
        if "wave5" in c or "cnm," in c:
            return "vdec"  # Chips&Media Wave5 (TI's wave521c): decode and encode, as Venus
        if "pispbe" in c:
            return None  # Pi 5's ISP back end works from memory: no sensor input
        if any(k in c for k in ("vepu", "encoder", "-enc")):
            return "venc"
        if any(k in c for k in ("vdec", "decoder", "video-engine", "vdpu", "-vpu", "av1", "vcodec-dec")) or (
                "decoder" in b.rsplit("/", 1)[-1] and "jpeg" not in b):
            return "vdec"  # MediaTek: mediatek,mt8195-vcodec-dec, its binding a decoder's
        if re.search(r"[-,]isi\b", c):
            return "capture"  # NXP's ISI: the DMA a CSI-2 receiver feeds, which makes the video node
        if any(k in c for k in ("csi", "isp", "vicap", "cif", "-cfe")):
            return "camera"  # Pi 5's RP1 CFE: its CSI-2 receiver
        return None
    if top == "iio" and "/adc/" in b:
        return "adc"
    if top == "thermal":
        # Qualcomm's LMh limits current and temperature: not a sensor
        return None if re.search(r"-lmh\b", c) else "thermal"
    if top == "sound":
        if re.search(r"-hda\b", c):
            return "hdmi_audio"  # Tegra's HDA: the SOR writes its ELD in (drm/tegra/sor.c)
        if CARD.search(c):
            return "card"  # a vendor sound card: read by its links (derive_soc), never a feature itself
        if re.search(r"\baiu\b|aiu-|tohdmitx|toacodec|aud2htx|-tdm(in|out)\b|tdm-iface|-(fr|to)ddr\b|-pdm\b"
                     r"|(^| )mediatek,mt\d+-(audio|afe)|lpass-cpu", c):
            return "i2s"  # the DAIs and glue a card links: Amlogic's AIU and TDM, MediaTek's AFE, ...
        if "t9015" in c:
            return "audio_codec"  # Amlogic's internal DAC (toacodec is the mux in front of it)
        if "analog" in c or "dai" in c or any(k in c for k in ("i2s", "spdif", "sai")):
            return "i2s"  # parts a codec needs
        return "audio_codec" if "codec" in c and "hdmi" not in c else None
    if top == "phy":
        return "phy"
    return None


SUPPORT = {"display", "phy", "i2s", "iommu", "mbox", "capture", "fw", "card"}
# the hand maps' ids that a derived kind stands for
KIND_OF = {"hdmi": "hdmi", "hdmi_rx": "hdmi_rx", "dp": "dp", "edp": "edp", "dsi": "dsi", "gpu": "gpu", "vdec": "vdec",
           "venc": "venc", "npu": "npu", "ethernet": "ethernet", "pcie": "pcie", "pcie2": "pcie", "pcie3": "pcie",
           "sata": "sata", "usb3": "usb3", "usb2": "usb2", "emmc": "mmc", "sd": "mmc", "sdio_wifi": "mmc",
           "thermal": "thermal", "adc": "adc", "audio_codec": "audio_codec", "camera": "camera",
           "hdmi_audio": "hdmi_audio", "spi_flash": "spi_flash", "rng": "rng", "ufs": "ufs"}


# ------------------------------------------------------------------ derive --

def compile_blob(kernel: Path, dts: Path) -> bytes:
    """The DTB of a board, compiled as `make dtbs` would (as dts.compile_dts)."""
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        pp, dtb = Path(td) / "b.pp", Path(td) / "b.dtb"
        subprocess.run(["cc", "-E", "-nostdinc", "-undef", "-D__DTS__", "-x", "assembler-with-cpp",
                        "-I", str(kernel / "scripts/dtc/include-prefixes"), "-I", str(dts.parent), str(dts), "-o", str(pp)],
                       check=True, capture_output=True)
        subprocess.run(["dtc", "-q", "-@", "-I", "dts", "-O", "dtb", "-o", str(dtb), str(pp)], check=True, capture_output=True)
        return dtb.read_bytes()


# a device on a bus the board wires: its chip, not the SoC's
ON_BUS = re.compile(r"/(i2c|rsb|spi|dsi)(@[^/]*)?/")


CODEC_BOTH = re.compile(r"wave5|\bcnm,|venus|iris")


def derive_soc(soc_paths: set[str], trees: list[dict], idx: dict[str, str]) -> list[dict]:
    """Every feature node of the SoC (paths every board of it has), with
    the nodes it needs: its links on any of the SoC's boards (a board wires
    HDMI to the display controller in its own tree), followed through
    display nodes (Allwinner's HDMI reaches the mixer through the TCON)."""
    # a node's compatible from any board that gives one: i.MX8QXP's vpu has
    # none in its dtsi, each board that uses it sets it
    comp = {}
    for t in trees:
        for p in soc_paths:
            if p not in comp and p in t["nodes"] and t["nodes"][p]["compatible"]:
                comp[p] = t["nodes"][p]["compatible"]
    nodes = {p: {**trees[0]["nodes"].get(p, {"status": "okay", "phys": [], "deps": [], "remote": [], "props": {}}),
                 "compatible": c} for p, c in comp.items()}
    out = []
    raw = {p: classify(nodes[p]["compatible"], idx, p) for p in nodes}

    def inner(p):
        # the device inside a glue or wrapper node of its own kind (a DWC3
        # core in its Qualcomm glue, Cadence CSI-2 in TI's shim, MediaTek's
        # HDMI DDC): one function with it, so its needs are the outer's
        return sorted(q for q, k in raw.items() if q.startswith(p + "/") and k == raw[p])
    for p in sorted(soc_paths):
        if p not in nodes or not nodes[p]["compatible"]:
            continue
        if ON_BUS.search(p):
            continue  # a chip on a bus (the AXP PMIC's ADC): the board's, not the SoC's
        if raw[p] and raw[p] not in SUPPORT and any(p.startswith(a + "/") and k == raw[p] for a, k in raw.items()):
            continue  # an inner device: its outer node is the feature
        kind = classify(nodes[p]["compatible"], idx, p)
        if kind == "display" and any(re.search(r"-sor\d*$", c) for c in nodes[p]["compatible"]):
            kind = sor_role(p, trees)  # Tegra's SOR: HDMI or DisplayPort, by its board's wiring
        if not kind or kind in SUPPORT:
            continue
        # what a feature needs is support: display controllers, PHYs,
        # mailboxes, an HDMI card's DAIs (not an IOMMU: see needs_of).
        # an inner device that has a status of its own must be on too; where
        # there are several (FMan's MACs, a NETC's ports), any one will do
        ins = inner(p)
        own = {q for q in ins if any(q in t["nodes"] and t["nodes"][q]["status"] != "okay" for t in trees)}
        # a USB host core's PHYs may be its glue parent's (Amlogic's dwc3 in its
        # usb-ctrl, MediaTek's xHCI in its MTU3): followed as the core's own
        parent = p.rsplit("/", 1)[0]
        glue = [parent] if kind in ("usb3", "usb2") and parent in nodes and raw.get(parent) is None \
            and any(parent in t["nodes"] and t["nodes"][parent]["phys"] for t in trees) else []
        node = p
        if len(ins) == 1 and any(p in t["nodes"] and not t["nodes"][p]["compatible"] for t in trees):
            # the outer node has no compatible on some boards (i.MX8's vpu):
            # the scan does not keep it there, so its inner device decides
            node, own = ins[0], set()
        if len(ins) < 2:
            alts = [needs_of(p, [p] + ins + glue, kind, soc_paths, trees, idx) | own]
        else:
            alts, top = [], needs_of(p, [p] + glue, kind, soc_paths, trees, idx)
            for q in ins:
                a = top | needs_of(p, [q], kind, soc_paths, trees, idx) | ({q} & own)
                if a not in alts:
                    alts.append(a)
        if kind == "dp" and (re.search(r"[-,]edp\b", " ".join(nodes[p]["compatible"])) or p.rsplit("/", 1)[-1].startswith("edp")):
            kind = "edp"  # a panel's eDP is its own row, as the hand maps have it (RK3588)
        if kind == "usb3" and usb2_only(p, trees, inner(p)):
            kind = "usb2"  # a DWC3 wired to USB 2 PHYs only (S905X, S912)
        if kind == "usb_otg" and host_only(p, trees):
            kind = "usb2"  # a DWC2 or ChipIdea fixed to host (GXBB, S32G): a USB 2 host, not OTG
        # one block that decodes and encodes gives both rows: Wave5
        # (wave5-vpu.c: WAVE5_IS_ENC | WAVE5_IS_DEC), Venus (venc.c), Iris
        # (inst_fw_caps_enc in both HFI generations)
        kinds = [kind, "venc"] if kind == "vdec" and CODEC_BOTH.search(" ".join(nodes[p]["compatible"])) else [kind]
        for kind, need in ((k, n) for k in kinds for n in alts):
            d = {"kind": kind, "node": node, "needs": sorted(need)}
            if kind == "mmc" and (role := mmc_role(p, trees)):
                d["role"] = role
            d["enabled"] = any(t["nodes"].get(node, {}).get("status") == "okay" for t in trees)
            out.append(d)
    out += card_audio(raw, soc_paths, trees, idx)
    # Tegra's HDA has no link to the SOR it plays through: the SOR writes
    # the ELD into it at run time (drm/tegra/sor.c), so it is HDMI audio with
    # each of the SoC's HDMI outputs, and none where the map has no HDMI
    hdmi = [d for d in out if d["kind"] == "hdmi"]
    for d in [d for d in out if d["kind"] == "hdmi_audio" and not any(raw.get(n) == "hdmi" for n in d["needs"])
              and raw.get(d["node"]) == "hdmi_audio" and re.search(r"-hda\b", " ".join(nodes[d["node"]]["compatible"]))]:
        out.remove(d)
        out += [{**d, "needs": sorted(set(d["needs"]) | {h["node"]} | set(h["needs"]))} for h in hdmi]
    return out


def card_audio(raw: dict, soc_paths: set[str], trees: list[dict], idx: dict[str, str]) -> list[dict]:
    """HDMI audio from a vendor sound card the SoC's boards share (Amlogic's,
    Qualcomm's, MediaTek's): the card with, from each of its links whose
    codec is the SoC's HDMI encoder, that encoder and the link's CPU-side
    DAIs (G12's tohdmitx, GX's AIU, MediaTek's AFE, Qualcomm's q6afe). A
    link is a card's child without a compatible; its codec is in a child
    named codec*, its CPU DAI in the link itself or a cpu/platform child,
    MediaTek's AFE on the card (mediatek,platform)."""
    out = []
    for p in sorted(q for q, k in raw.items() if k == "card"):
        need = set()
        for t in trees:
            ns = t["nodes"]
            if p not in ns:
                continue
            kids = lambda q: [c for c in ns if c.startswith(q + "/") and "/" not in c[len(q) + 1:]]
            for link in kids(p):
                if ns[link]["compatible"]:
                    continue
                cpu = {device_of(d, ns) for d in ns[link]["deps"] + ns[p]["deps"]}
                codec = set()
                for c in kids(link):
                    (codec if c.rsplit("/", 1)[-1].startswith("codec") else cpu).update(device_of(d, ns) for d in ns[c]["deps"])
                hd = {d for d in codec if d in soc_paths and not ON_BUS.search(d) and ns[d]["compatible"]
                      and classify(ns[d]["compatible"], idx, d) == "hdmi"}
                if hd:
                    need |= hd | {d for d in cpu if d in soc_paths and not ON_BUS.search(d) and ns[d]["compatible"]
                                  and classify(ns[d]["compatible"], idx, d) == "i2s"}
        if need:
            out.append({"kind": "hdmi_audio", "node": p, "needs": sorted(need),
                        "enabled": any(t["nodes"].get(p, {}).get("status") == "okay" for t in trees)})
    return out


def needs_of(p: str, start: list[str], kind: str, soc_paths: set[str], trees: list[dict], idx: dict[str, str]) -> set[str]:
    """The support nodes feature node p needs: the links of the nodes in
    start (p and its inner devices) on every board, followed through display
    controllers (Allwinner's HDMI reaches the mixer through the TCON); not
    the other encoders a display controller drives (HDMI and DSI on one VPU)."""
    need, todo = set(), list(start)
    while todo:
        q = todo.pop()
        for t in trees:
            if q in t["nodes"]:
                for d in links_of(q, t["nodes"]) & soc_paths:
                    k = classify(t["nodes"][d]["compatible"], idx, d) if t["nodes"][d]["compatible"] else None
                    if d == p or d in need:
                        continue
                    if k not in SUPPORT and not (kind == "hdmi_audio" and k):
                        continue  # an HDMI sound card needs its codec DAI, the HDMI encoder
                    if k == "i2s" and kind not in ("hdmi_audio", "audio_codec"):
                        continue  # audio parts are no video output's (i.MX8MP's HDMI PAI on the HDMI TX's port 2)
                    if ON_BUS.search(d):
                        # a chip on a bus is the board's (RB5's LT9611
                        # HDMI bridge, a DSI panel): not a SoC need
                        continue
                    if k == "iommu":
                        # an IOMMU that is off is no IOMMU: of_iommu_xlate
                        # returns -ENODEV and the device probes without
                        # translation (i.MX95's smmu, off on its boards)
                        continue
                    need.add(d)
                    if k == "display":
                        todo.append(d)
    return need


def sor_role(path: str, trees: list[dict]) -> str | None:
    """A Tegra SOR is HDMI where the boards that enable it give it a DDC bus
    or an HDMI supply, DisplayPort where they give it a DP AUX channel only;
    the role a quarter of those boards give, else none."""
    from collections import Counter
    votes = Counter()
    for t in trees:
        n = t["nodes"].get(path)
        if not n or n["status"] != "okay":
            continue
        pr = n["props"]
        if "nvidia,ddc-i2c-bus" in pr or "hdmi-supply" in pr:
            votes["hdmi"] += 1
        elif "nvidia,dpaux" in pr:
            votes["dp"] += 1
    roles = [r for r, n in votes.most_common() if n * 4 >= sum(votes.values())]
    return roles[0] if roles else None


def mmc_role(path: str, trees: list[dict]) -> str | None:
    """eMMC, SD card or SDIO: what the boards that enable this controller
    use it for, by the properties their trees give it (no-sd and no-sdio is
    eMMC; a card-detect GPIO is an SD slot; an SDIO IRQ or a power sequence
    is a Wi-Fi module). Boards that use it differently, a quarter of them or
    more each (Pi 4B's SD slot is CM4's eMMC), give both roles: "sd_emmc", "sd_sdio", or "mmc" for all
    three. None if no board says."""
    from collections import Counter
    votes, weak = Counter(), Counter()
    for t in trees:
        n = t["nodes"].get(path)
        if not n or n["status"] != "okay":
            continue
        pr = n["props"]
        # mmc-pwrseq is a Wi-Fi module's power (mmc-pwrseq-simple) or an
        # eMMC's reset line (mmc-pwrseq-emmc): the node it points to says
        seq = ""
        if len(pr.get("mmc-pwrseq", b"")) >= 4:
            ph = pr["mmc-pwrseq"][:4]
            seq = " ".join(next((m["compatible"] for m in t["nodes"].values() if m["props"].get("phandle") == ph), []))
        sd_props = "cd-gpios" in pr or "sd-uhs-sdr104" in pr or "sd-uhs-sdr50" in pr
        if "mmc-pwrseq-emmc" in seq:
            votes["emmc"] += 1
        elif "no-sd" in pr and "no-sdio" in pr or "mmc-hs200-1_8v" in pr or "mmc-hs400-1_8v" in pr or "mmc-ddr-1_8v" in pr:
            votes["emmc"] += 1
            if sd_props and "no-sd" not in pr:
                votes["sd"] += 1  # eMMC speeds and an SD slot's both (LS1046A RDB): either fits
        elif "no-sd" in pr and "no-mmc" in pr or "mmc-pwrseq-simple" in seq or "cap-sdio-irq" in pr and "non-removable" in pr:
            votes["sdio_wifi"] += 1  # cap-sdio-irq alone is a dtsi default on SD slots (Allwinner's mmc0)
        elif "no-mmc" in pr and "no-sdio" in pr or "cd-gpios" in pr or "broken-cd" in pr and "non-removable" not in pr or "sd-uhs-sdr104" in pr or "sd-uhs-sdr50" in pr \
                or "cap-sd-highspeed" in pr and "non-removable" not in pr:
            votes["sd"] += 1
        elif "non-removable" in pr and pr.get("bus-width", b"")[-1:] == b"\x08" and not seq:
            weak["emmc"] += 1  # eight data lines soldered down: an eMMC (Apalis, RB2), when nothing else says
    votes = votes or weak
    # a role a quarter of the boards give counts; one odd board does not
    roles = {r for r, n in votes.items() if n * 4 >= sum(votes.values())}
    if len(roles) <= 1:
        return next(iter(roles), None)
    return {frozenset({"sd", "emmc"}): "sd_emmc", frozenset({"sd", "sdio_wifi"}): "sd_sdio"}.get(frozenset(roles), "mmc")


def usb2_only(path: str, trees: list[dict], inner: list[str] = ()) -> bool:
    """A USB controller (or its glue parent, or the core inside its glue)
    whose phys are all USB 2 ones."""
    parent = path.rsplit("/", 1)[0]
    # every board that has it caps it at high speed (AM62's DWC3s, with no
    # PHY node: the PHY is inside)
    speeds = [t["nodes"][x]["props"].get("maximum-speed", b"") for t in trees for x in (path, *inner) if x in t["nodes"]
              and t["nodes"][x]["status"] == "okay"]
    if speeds and all(s.rstrip(b"\0") in (b"high-speed", b"full-speed", b"low-speed") for s in speeds):
        return True
    phys = {q for t in trees for x in (path, parent, *inner) if x in t["nodes"] for q in t["nodes"][x]["phys"]}
    # a phy's node name (u2phy, otg-port), its labels (usb2_phy0, Qualcomm's
    # QUSB2 qusb_phy_1 and HS PHY usb_2_hsphy, MediaTek's u2port0) or its
    # compatible (qcom,ipq5018-usb-hsphy, ti,am654-usb2) say USB 2
    names = {q: [q.rsplit("/", 1)[-1]] + [l for t in trees for l, lp in t["labels"].items() if lp == q]
             + [c for t in trees if q in t["nodes"] for c in t["nodes"][q]["compatible"]] for q in phys}
    return bool(phys) and all(any(re.search(r"usb2|u2phy|u2port|otg|qusb|hsphy|hs-phy|hsusb|eusb2", n) for n in names[q])
                              for q in phys)


def host_only(path: str, trees: list[dict]) -> bool:
    """A USB controller every board that enables it runs as host only."""
    modes = [t["nodes"][path]["props"].get("dr_mode", b"").rstrip(b"\0") for t in trees
             if path in t["nodes"] and t["nodes"][path]["status"] == "okay"]
    return bool(modes) and all(m == b"host" for m in modes)


# ----------------------------------------------------------------- compare --

def _kind_of(fid: str) -> str | None:
    if fid in KIND_OF:
        return KIND_OF[fid]
    for k in ("hdmi_in", "hdmirx"):
        if fid.startswith(k):
            return "hdmi_rx"
    for k, v in (("hdmi_audio", "hdmi_audio"), ("hdmi", "hdmi"), ("pcie", "pcie"), ("dp", "dp"), ("usb3", "usb3"), ("usb2", "usb2")):
        if fid.startswith(k):
            return v
    return None


def compare(fm: dict, derived: list[dict], labels: dict[str, str], soc_paths: set[str]) -> dict:
    """The hand map's SoC-level features against the derived ones, by the
    feature's own node: found or not, same kind or not, and how many of the
    nodes it needs the links found."""
    def path(label):
        return next((labels[n] for n in label.split("|") if n in labels), None)
    by_node = {d["node"]: d for d in derived}
    rows, used = [], set()
    for f in fm["features"]:
        if "board_node" in f:
            rows.append({"feature": f["id"], "status": "rule"})
            continue
        sets = [f["requires"]] if "requires" in f else f.get("any_of", [])
        for s in sets:
            primary, deps = path(s[0]), {path(l) for l in s[1:]} - {None}
            want = _kind_of(f["id"])
            row = {"feature": f["id"], "label": s[0], "node": primary}
            if primary is None or primary not in soc_paths:
                row["status"] = "board"  # its own node is a board-level one (hdmi_sound, a sound card)
            elif primary not in by_node:
                row["status"] = "missed"
            else:
                d = by_node[primary]
                used.add(primary)
                row["status"] = "kind" if want and d["kind"] != want else "found"
                row["derived_kind"] = d["kind"]
                need = set(d["needs"])
                row["deps_hand"], row["deps_found"] = len(deps), len(deps & need)
                row["deps_missed"] = sorted(deps - need)
                row["deps_extra"] = sorted(need - deps)
            rows.append(row)
    extra = [d for d in derived if d["node"] not in used]
    return {"rows": rows, "extra": extra}


def run_derive(root: Path, cache: Path) -> int:
    """`python -m sbcml derive`: derive every SoC with a hand map at the
    latest release and say how close the derived maps come."""
    import json
    from .judge import covers, load_cache, specific_roots
    from .build import is_sbc, soc_of
    tags, data = load_cache(cache)
    tag = tags[-1]
    latest = data[tag]
    idx = bindings_index(bindings_checkout(root / "work/bindings", tag))
    K.checkout(root / "work/linux", tag)
    claimed = specific_roots(root / "features")
    report, totals = {}, {"found": 0, "kind": 0, "missed": 0, "deps_hand": 0, "deps_found": 0, "extra": 0}
    for fpath in sorted((root / "features").glob("*.yaml")):
        fm = yaml.safe_load(fpath.read_text())
        if fm["soc"] == "other" or fm.get("derived") or fm.get("base"):
            continue  # only hand maps are the measure
        roots = fm["root_compatible"] if isinstance(fm["root_compatible"], list) else [fm["root_compatible"]]
        boards = {k: b for k, b in latest["boards"].items() if covers(roots, b, claimed) and is_sbc(b)}
        if not boards:
            continue
        soc_paths = soc_nodes([b["nodes"] for b in boards.values()])
        ref = sorted(boards)[0]
        trees = []
        for dts in sorted(boards):
            try:
                trees.append(tree_links(compile_blob(root / "work/linux", root / "work/linux/arch/arm64/boot/dts" / dts)))
            except subprocess.CalledProcessError:
                continue
        derived = derive_soc(soc_paths, trees, idx)
        r = compare(fm, derived, trees[0]["labels"], soc_paths)
        report[fm["soc"]] = {"reference": ref, **r}
        for row in r["rows"]:
            if row["status"] in ("found", "kind", "missed"):
                totals[row["status"]] += 1
            totals["deps_hand"] += row.get("deps_hand", 0)
            totals["deps_found"] += row.get("deps_found", 0)
        totals["extra"] += len(r["extra"])
        st = {s: sum(1 for x in r["rows"] if x["status"] == s) for s in ("found", "kind", "missed", "board", "rule")}
        print(f"{fm['soc']:7} found {st['found']:2}  other kind {st['kind']}  missed {st['missed']}  "
              f"(board-level {st['board']}, rules {st['rule']})  derived but not in the hand map: {len(r['extra'])}")
        for x in r["rows"]:
            if x["status"] in ("kind", "missed") or x.get("deps_missed"):
                print(f"         {x['feature']:12} {x['status']:6} {x.get('label')} -> {x.get('node')}"
                      f"{'  derived ' + x['derived_kind'] if x.get('derived_kind') else ''}"
                      f"{'  needs not found: ' + ', '.join(x['deps_missed']) if x.get('deps_missed') else ''}")
        for d in r["extra"]:
            print(f"         + {d['kind']:12} {d['node']}")
    soc_feats = totals["found"] + totals["kind"] + totals["missed"]
    print(f"\nSoC-level features in the hand maps: {soc_feats}; derived with the same node: "
          f"{totals['found'] + totals['kind']} ({(totals['found'] + totals['kind']) / max(soc_feats, 1):.0%}), "
          f"same kind too: {totals['found']} ({totals['found'] / max(soc_feats, 1):.0%}); "
          f"needed nodes found by links: {totals['deps_found']}/{totals['deps_hand']} "
          f"({totals['deps_found'] / max(totals['deps_hand'], 1):.0%}); derived features the hand maps lack: {totals['extra']}")
    (root / "work/derive-report.json").write_text(json.dumps(report, indent=1))
    return 0


# -------------------------------------------------------------------- emit --

# Display names, as the hand maps write them
NAMES = {
    "hdmi": ("HDMI output", "HDMI 显示"), "hdmi_audio": ("HDMI audio", "HDMI 音频"), "hdmi_rx": ("HDMI input", "HDMI 输入"),
    "dp": ("DisplayPort", "DisplayPort"), "edp": ("eDP", "eDP"), "dsi": ("MIPI DSI", "MIPI DSI"), "vdec": ("Video decode", "视频解码"),
    "venc": ("Video encode", "视频编码"), "npu": ("NPU", "NPU"), "ethernet": ("Ethernet (SoC MAC)", "以太网 (SoC MAC)"),
    "pcie": ("PCIe", "PCIe"), "sata": ("SATA", "SATA"), "usb3": ("USB 3", "USB 3"), "usb2": ("USB 2 host", "USB 2 主机"),
    "usb_otg": ("USB OTG", "USB OTG"), "emmc": ("eMMC", "eMMC"), "sd": ("SD card", "SD 卡"), "sdio_wifi": ("SDIO", "SDIO"),
    "sd_emmc": ("SD or eMMC", "SD 或 eMMC"), "sd_sdio": ("SD or SDIO", "SD 或 SDIO"), "mmc": ("SD, eMMC or SDIO", "SD、eMMC 或 SDIO"),
    "ufs": ("UFS", "UFS"), "spi_flash": ("SPI flash", "SPI Flash"), "thermal": ("Thermal sensor", "温度传感"),
    "adc": ("ADC", "ADC"), "audio_codec": ("Audio codec (SoC)", "音频编解码 (SoC)"), "camera": ("Camera", "摄像头"),
    "rng": ("Hardware RNG", "硬件随机数"), "usbc_pd": ("USB-C power delivery", "USB-C 供电协商"), "rtc": ("RTC", "RTC"),
}
ORDER = ["hdmi", "hdmi_audio", "hdmi_rx", "dp", "edp", "dsi", "gpu", "vdec", "venc", "npu", "camera", "ethernet", "pcie", "sata",
         "usb3", "usb2", "usb_otg", "emmc", "sd", "sd_emmc", "sd_sdio", "mmc", "sdio_wifi", "ufs", "spi_flash", "usbc_pd", "rtc", "thermal", "adc",
         "audio_codec", "rng"]
FLAGS = {"vdec": ["needs_userspace"], "venc": ["needs_userspace"], "npu": ["needs_userspace"], "sdio_wifi": ["needs_firmware"]}
# Which MMC controller is SD, eMMC or SDIO cannot be told from the SoC; each
# vendor's trees keep one convention, written in their dtsi (Amlogic:
# sd_emmc_a SDIO, sd_emmc_b SD card, sd_emmc_c eMMC).
MMC_ROLE = {"sd_emmc_a": "sdio_wifi", "sd_emmc_b": "sd", "sd_emmc_c": "emmc"}
BOARD_RULES = {
    "spi_flash": {"board_node": {"compatible_re": "^jedec,spi-nor$"}},
    "usbc_pd": {"board_node": {"name_re": "^(usb-typec|typec|tcpc)@"}},
    "rtc": {"board_node": {"name_re": "^rtc@", "match": "any", "compatible_re":
            r"^(rockchip,rk8(05|08|09|17|18)|haoyu,hym8563|isil,isl12\d+|nxp,pcf8\w+|microcrystal,rv\w+|dallas,ds1\w+|maxim,ds3231|epson,rx\w+|ti,bq32000|st,m41t\w+)$"}},
}


def clockless_rtcs(repo: Path, tag: str) -> list[str]:
    """Compatibles of RTC drivers that keep no time of their own: the
    driver's read_time callback returns the system clock (ktime_get_real*),
    so the node is a wake alarm, not a clock (amlogic,meson-vrtc, the
    Layerscape FlexTimer alarm). Read from drivers/rtc at tag."""
    git = lambda *a: subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True).stdout
    out: set[str] = set()
    files = git("ls-tree", "--name-only", tag, "drivers/rtc/").split()
    if not files:  # nothing read: an empty list would let every alarm count
        raise RuntimeError(f"drivers/rtc at {tag} not readable")
    for f in files:
        if not f.endswith(".c"):
            continue
        text = git("show", f"{tag}:{f}")
        for fn in set(re.findall(r"\.read_time\s*=\s*(\w+)", text)):
            body = re.search(r"\n(?:static\s+)?int\s+" + fn + r"\s*\([^)]*\)\s*\{(.*?)\n\}", text, re.S)
            if body and re.search(r"\bktime_get_real\w*\(", body.group(1)):
                out |= set(re.findall(r'\.compatible\s*=\s*"([^"]+)"', text))
    return sorted(out)


def emit_map(soc: str, title: str, roots: list[str], derived: list[dict], tree: dict, tag: str,
             clockless: list[str] | None = None) -> str:
    """A feature map in the hand maps' form, from derived features: one
    feature per kind, its instances as alternatives (any one described is
    enough), each instance its own node first and the nodes it needs after."""
    inv = {}
    for label, path in tree["labels"].items():
        inv.setdefault(path, label)
    name_of = lambda p: inv.get(p, p)
    groups: dict[str, list[list[str]]] = {}
    gpu = None
    for d in derived:
        kind = d["kind"]
        if kind == "mmc":
            # one no board's tree says the use of is still a controller,
            # when some board enables it (Pi 4's sdhost none does)
            kind = d.get("role") or MMC_ROLE.get(inv.get(d["node"], "")) or ("mmc" if d.get("enabled") else None)
            if not kind:
                continue
        if kind == "gpu":
            c = tree["nodes"][d["node"]]["compatible"]
            m = next((re.match(r"arm,mali-(\w+)", x) for x in c if x.startswith("arm,mali-") and x not in
                      ("arm,mali-bifrost", "arm,mali-midgard", "arm,mali-utgard", "arm,mali-valhall-csf")), None)
            arch = next((x.split("-", 1)[1].split("-")[0].title() for x in c if x in ("arm,mali-bifrost", "arm,mali-midgard",
                                                                                      "arm,mali-utgard", "arm,mali-valhall-csf")), None)
            gpu = f"Mali-{m.group(1).upper()}" if m else (f"Mali ({arch})" if arch else None)
        groups.setdefault(kind, []).append([name_of(d["node"])] + [name_of(n) for n in d["needs"]])
    feats = []
    for kind in ORDER:
        if kind in BOARD_RULES:
            name, name_zh = NAMES[kind]
            rule = dict(BOARD_RULES[kind])
            if kind == "rtc" and clockless:  # a wake alarm is not a clock
                rule = {"board_node": {**rule["board_node"], "not_compatible": clockless}}
            feats.append({"id": kind, "name": name, "name_zh": name_zh, **rule})
            continue
        if kind not in groups:
            continue
        name, name_zh = (f"GPU ({gpu})", f"GPU ({gpu})") if kind == "gpu" and gpu else NAMES.get(kind, ("GPU", "GPU"))
        sets = groups[kind]
        f = {"id": kind, "name": name, "name_zh": name_zh}
        f.update({"requires": sets[0]} if len(sets) == 1 else {"any_of": sets})
        if kind in FLAGS:
            f["flags"] = FLAGS[kind]
        feats.append(f)
    head = (f"# {title} feature map, derived from the kernel at {tag} in CI (sbcml/derive.py):\n"
            f"# each SoC node's kind from its binding, the nodes it needs from its phys,\n"
            f"# iommus and OF-graph links on every board of the SoC. Regenerate, do not edit.\n\n")
    return head + yaml.safe_dump({"soc": soc, "title": title, "root_compatible": roots, "derived": True, "features": feats},
                                 sort_keys=False, allow_unicode=True, width=200)


def soc_nodes(boards: list[dict]) -> set[str]:
    """The SoC's own nodes: those most of its boards have. Not all: a board
    may delete one it lacks (a headless box drops the GPU)."""
    from collections import Counter
    n = Counter(p for b in boards for p in b)
    return {p for p, c in n.items() if c * 2 > len(boards)}


FAMILY_RE = re.compile(r"^(?:(?:meson|amlogic)-([a-z0-9]+)|(bcm\d{4})|(mt\d{4}[a-z]?)|k3-([a-z]+\d+[a-z0-9]*)|(imx\d+[a-z0-9]*)|fsl-(l[sx]\d+[a-z]?)|(s32[a-z]\d+[a-z0-9]*)|(sky\d+)|((?:apq|msm|mdm|sdm|sda|sm|sc|sa|sar|qcs|qcm|qdu|qru|qrb|ipq|sdx|x1e|x1p)\d+[a-z0-9]*)|(tegra\d+))-")
# vendors whose tree names do not say the chip plainly: group by SoC compatible
BY_SOC_COMPAT = {"ti", "freescale", "qcom"}
# a vendor directory's compatible prefix where it differs from the directory
COMPAT_PREFIX = {"broadcom": ("brcm",), "freescale": ("fsl", "nxp")}


def families(latest: dict, vendor: str, skip: set[str]) -> list[dict]:
    """One derived map per SoC family of a vendor directory (the family is
    the dts name's prefix, meson-g12b-*; TI, NXP and Qualcomm by SoC
    compatible), over its boards not in skip. A family's map applies to the
    root compatibles only its boards carry."""
    from .build import is_sbc, soc_of
    fams: dict[str, list[str]] = {}
    alias: dict[str, set] = {}  # the other names a family's trees use (AM68 for J721S2)
    for dts, b in latest["boards"].items():
        m = FAMILY_RE.match(Path(dts).stem)
        if not dts.startswith(vendor + "/") or not is_sbc(b) or dts in skip:
            continue
        if vendor in BY_SOC_COMPAT:
            # TI names one chip several ways (k3-am62-, k3-am625-,
            # k3-am6254atl- are all ti,am625), Qualcomm by codename (hamoa is
            # x1e80100): the SoC compatible groups; a chip known only by its
            # codename (qcom,shikra) is its own name
            plain = [c.split(",", 1)[1] for c in b["root_compatible"] if re.fullmatch(r"[a-z]+,[a-z0-9]+", c)]
            fam = soc_of(b["root_compatible"], "", base=True) or (plain[-1] if plain else "")
            if not fam:
                continue
        elif m:
            fam = next(g for g in m.groups() if g)
        else:
            continue
        fams.setdefault(fam, []).append(dts)
        if m:
            alias.setdefault(fam, set()).add(next(g for g in m.groups() if g))
    prefixes = tuple(p + "," for p in COMPAT_PREFIX.get(vendor, (vendor,)))
    vend = {f: {c for d in ds for c in latest["boards"][d]["root_compatible"] if c.startswith(prefixes)} for f, ds in fams.items()}
    out = []
    for fam, dtss in sorted(fams.items()):
        others = set().union(*(v for f, v in vend.items() if f != fam))
        roots = sorted(vend[fam] - others)
        chips = sorted({c.split(",", 1)[1].upper() for c in roots if re.fullmatch(rf"{vendor},[sat]\d{{3,4}}[a-z]*\d*", c)})
        title = " / ".join([fam.upper()] + chips + sorted(a.upper() for a in alias.get(fam, set()) - {fam}))
        out.append({"fam": fam, "title": title, "roots": roots, "boards": sorted(dtss)})
    return out


def chip_spellings(bindings: Path) -> dict[str, str]:
    """How a chip maker writes its chips' names, from the board bindings'
    own descriptions (arm/fsl.yaml: "i.MX8MP based Boards"): a name with a
    dot in it, by its letters and digits (imx8mp -> i.MX8MP). Names written
    as plain capitals (RK3588, SM8650, AM625) need nothing."""
    from collections import Counter, defaultdict
    seen: dict[str, Counter] = defaultdict(Counter)
    for f in (bindings / "arm").rglob("*.yaml"):
        for m in re.finditer(r"(?m)^\s*-?\s*description:\s*(.+)$", f.read_text(errors="replace")):
            for tok in re.findall(r"[A-Za-z][A-Za-z0-9]*\.[A-Za-z0-9.]*\d[A-Za-z0-9]*", m.group(1)):
                seen[re.sub(r"[^a-z0-9]", "", tok.lower())][tok] += 1
    return {k: c.most_common(1)[0][0] for k, c in seen.items()}


def spell(title: str, names: dict[str, str]) -> str:
    """A derived title with each chip as its maker writes it. A chip the
    bindings never write (imx8dxp) takes the prefix written for every other
    chip whose letters start the same way (i.MX8MP, i.MX93: imx -> i.MX)."""
    prefixes: dict[str, set[str]] = {}
    for k, v in names.items():
        m = re.match(r"([^0-9]+)\d", v)
        if m:
            prefixes.setdefault(re.sub(r"[^a-z]", "", m.group(1).lower()), set()).add(m.group(1))

    def one(p: str) -> str:
        key = re.sub(r"[^a-z0-9]", "", p.lower())
        if key in names:
            return names[key]
        m = re.match(r"([a-z]+)(\d.*)", key)
        pre = m and prefixes.get(m.group(1))
        return pre.copy().pop() + p.strip()[len(m.group(1)):] if pre and len(pre) == 1 else p.strip()
    return " / ".join(one(p) for p in title.split("/"))


RULES = ("requires", "any_of", "board_node")


def _sets(f: dict) -> list[list[str]]:
    return [f["requires"]] if "requires" in f else f.get("any_of", [])


def merge_map(derived: dict, override: dict, labels: dict[str, str]) -> dict:
    """A map in features/ written as overrides (base: derived) on the map
    derived for its SoC:
      * a feature of the same id is the derived one with the override's keys
        on top (a name alone renames; a rule replaces the derived rule);
      * a feature the override gives a rule takes its nodes: a derived
        feature drops the alternatives on those nodes, and goes when none is
        left (the derived "pcie" where the override has pcie3 and pcie2);
      * other override features are added, drop: [ids] removes derived ones.
    Features come in the derived maps' order (ORDER), so every SoC's page
    lists them alike."""
    def path(entry: str) -> str | None:
        return next((n if n.startswith("/") else labels[n] for n in entry.split("|")
                     if n.startswith("/") or n in labels), None)
    over = {f["id"]: f for f in override.get("features", [])}
    taken = {path(s[0]) for f in over.values() if any(k in f for k in RULES) for s in _sets(f)} - {None}
    out = []
    for f in derived["features"]:
        if f["id"] in override.get("drop", []):
            continue
        if f["id"] in over:
            o = over[f["id"]]
            out.append({k: v for k, v in f.items() if not (k in RULES and any(r in o for r in RULES))} | o)
            continue
        if "board_node" in f:
            out.append(f)
            continue
        keep = [s for s in _sets(f) if path(s[0]) not in taken]
        if not keep:
            continue
        g = {k: v for k, v in f.items() if k not in RULES}
        g.update({"requires": keep[0]} if len(keep) == 1 else {"any_of": keep})
        out.append(g)
    have = {f["id"] for f in out}
    out += [f for f in override.get("features", []) if f["id"] not in have]

    def rank(f):
        k = f["id"] if f["id"] in ORDER else (_kind_of(f["id"]) or f["id"])
        return ORDER.index(k) if k in ORDER else len(ORDER)
    out.sort(key=rank)  # stable: an override's own order kept within a kind
    keys = {k: v for k, v in override.items() if k not in ("features", "drop", "base")}
    return {**keys, "derived": True, "features": out}


def run_emit(root: Path, cache: Path, vendor: str) -> int:
    """`python -m sbcml derive --emit`: derive the maps now, as CI does."""
    update(root, cache, force=True)
    return 0


# ---------------------------------------------------------------- in CI --

def _group(rc: list[str]) -> tuple[str, str] | None:
    """A board's SoC as a map groups it: (family name, SoC compatible). The
    chip a known vendor pattern names; else the last vendor,chip compatible
    (they go board -> chip), so a SoC no pattern knows yet still groups."""
    from .build import SOC_COMPAT
    for c in reversed(rc):
        if (m := SOC_COMPAT.fullmatch(c)):
            return next(g for g in m.groups() if g), c
    plain = [c for c in rc if re.fullmatch(r"[a-z0-9-]+,[a-z0-9-]+", c)]
    if len(plain) < 2:
        return None  # only the board's own name: nothing says the SoC
    return re.sub(r"[^a-z0-9]+", "-", plain[-1].split(",", 1)[1]), plain[-1]


def update(root: Path, cache: Path, force: bool = False) -> None:
    """cache/derived-maps/: a map derived from the kernel at the newest
    release for every SoC that no map in features/ covers, unless they are
    current. A map written into features/ takes its SoC over (its boards are
    then covered) and the derived one goes."""
    import hashlib
    import json
    from .build import is_sbc
    from .cli import VENDORS
    from .judge import DERIVED_MAPS, load_cache
    out = root / DERIVED_MAPS
    tags, data = load_cache(cache)
    tag = tags[-1]
    latest = data[tag]
    claimed: set[str] = set()
    hand = set()
    based = []  # maps in features/ written as overrides on the derived one
    h = hashlib.sha256(Path(__file__).read_bytes())
    for f in sorted((root / "features").glob("*.yaml")):
        fm = yaml.safe_load(f.read_text())
        if fm.get("derived"):
            continue  # an old derived map left in features/: derived here now
        hand.add(fm["soc"])
        r = fm["root_compatible"]
        r = [r] if isinstance(r, str) else r
        claimed |= set(r) - {"*"}
        h.update(f.name.encode() + f.read_bytes())
        if fm.get("base") == "derived":
            based.append({"soc": fm["soc"], "title": fm.get("title", fm["soc"].upper()), "roots": r, "override": fm,
                          "boards": sorted(d for d, b in latest["boards"].items()
                                           if is_sbc(b) and any(c in r for c in b["root_compatible"]))})
    skip = {d for d, b in latest["boards"].items() if any(c in claimed for c in b["root_compatible"])}
    groups = [g for v in VENDORS for g in families(latest, v, skip)]
    # a SoC no vendor's naming knows yet: by its SoC compatible
    left: dict[str, dict] = {}
    done = skip | {d for g in groups for d in g["boards"]}
    for dts, b in sorted(latest["boards"].items()):
        if is_sbc(b) and dts not in done and (g := _group(b["root_compatible"])):
            e = left.setdefault(g[0], {"fam": g[0], "title": g[0].upper(), "roots": set(), "boards": []})
            e["roots"].add(g[1])
            e["boards"].append(dts)
    groups += [{**g, "roots": sorted(g["roots"])} for g in left.values()]
    for g in groups:
        g["soc"] = g["fam"] if g["fam"] not in hand else f"{g['fam']}-derived"
    groups += based
    key = {"tag": tag, "code": h.hexdigest()[:12], "maps": {g["soc"]: g["boards"] for g in sorted(groups, key=lambda g: g["soc"])}}
    index = out / "index.json"
    try:
        if not force and json.loads(index.read_text()) == key:
            return
    except (OSError, ValueError):
        pass
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.yaml"):
        old.unlink()
    clockless: list[str] = []
    if groups:
        K.checkout(root / "work/linux", tag)
        bdir = bindings_checkout(root / "work/bindings", tag)
        idx = bindings_index(bdir)
        names = chip_spellings(bdir)
        clockless = clockless_rtcs(root / "work/linux", tag)
        for g in groups:
            if not g.get("override"):  # a map in features/ keeps its own title
                g["title"] = spell(g["title"], names)
    for g in sorted(groups, key=lambda g: g["soc"]):
        trees = []
        for dts in g["boards"]:
            try:
                trees.append(tree_links(compile_blob(root / "work/linux", root / "work/linux/arch/arm64/boot/dts" / dts)))
            except subprocess.CalledProcessError:
                continue
        if not trees:
            continue  # the generic map judges these boards meanwhile
        derived = derive_soc(soc_nodes([latest["boards"][d]["nodes"] for d in g["boards"]]), trees, idx)
        text = emit_map(g["soc"], g["title"], g["roots"], derived, trees[0], tag, clockless)
        if g.get("override"):
            labels = {}
            for t in trees:
                for k, p in t["labels"].items():
                    labels.setdefault(k, p)
            merged = merge_map(yaml.safe_load(text), g["override"], labels)
            text = (f"# {g['title']} feature map: derived from the kernel at {tag} in CI, with the\n"
                    f"# overrides in features/{g['soc']}.yaml on top (derive.merge_map). Do not edit.\n\n"
                    + yaml.safe_dump(merged, sort_keys=False, allow_unicode=True, width=200))
        (out / f"{g['soc']}.yaml").write_text(text)
    index.write_text(json.dumps(key, indent=1, sort_keys=True) + "\n")
