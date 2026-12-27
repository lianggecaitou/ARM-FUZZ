#!/usr/bin/env python3
"""ISA_A64_xml_A_profile 只读访问库（没有 main，供 probe_xml_mapping.py 和 build_v1_templates.py 按路径加载）。

标签与属性全部来自对 2026-09 发行包的实际探查（见 logs/probe_xml_mapping.log 开头的结构清单）：

    <instructionsection id type="instruction|alias|pseudocode">
      <docvars><docvar key value/></docvars>      mnemonic / alias_mnemonic / instr-class / isa ...
      <desc> brief、authored 说明、<is_load>/<is_store>/<predicated>/<sm_policy> ... 等标记
      <alias_list>                                 本指令被哪些别名使用（aliasref + aliaspref）
      <classes>
        <iclass id name> <arch_variants><arch_variant feature/>
          <regdiagram psname="A64.grp.sub.leaf[.ALIAS]">   每个 iclass 恰好一个
            <box hibit width name usename settings psbits constraint> <c colspan> 文本 </c> </box>
          <encoding name bitdiffs label>            一个 iclass 可有多个编码，靠编码级 <box> 区分
            <asmtemplate>
            （别名页）<equivalent_to><asmtemplate/><aliascond/>
          <ps_section><ps secttype="noheading"><pstext section="Decode|Postdecode">
      <explanations scope="all"><explanation enclist symboldefcount>
            <symbol link> 符号 </symbol>
            <account encodedin> 或 <definition encodedin>  + <intro>/<para>/<table>
      <ps_section><ps secttype="Operation"><pstext section="Execute">
    <ps_section><ps secttype="Shared Decode"><pstext section="Postdecode">   页级共享变量（datasize 等）

<c> 文本语义：''（带 colspan）变量域；'0'/'1' 强固定位；'(0)'/'(1)' “应为”位（JSON 的软固定位）；
'x' 命名域内的变量位；'N'/'Z' 无 usename 的变量位；'!= 11111' 之类是带约束的变量域。
"""
import os
import re
import xml.etree.ElementTree as ET
from collections import defaultdict

WIDTH = 32
STRONG = {"0", "1"}
SOFT = {"(0)": "0", "(1)": "1"}
VARIABLE = {"", "x", "N", "Z"}


COMMENT = "\x01"                 # 注释两侧的哨兵：压成单行后仍能整段识别 / 去掉注释


def strip_comments(text):
    """去掉 norm_text 包起来的注释（// … 到行尾）。做结构分析（case / if 的配对）时用。"""
    return re.sub("\x01[^\x02]*\x02", " ", text)


def norm_text(el):
    """元素内全部文本压成单行（保留语句间的空格），用于文本扫描。

    注释（// … 到行尾）在压行之前先用 \x01 … \x02 包起来：文本扫描仍然能看到注释里的说明（规范常在注释里写
    "CONSTRAINED UNPREDICTABLE" 之类），结构分析时可以用 strip_comments() 整段去掉。
    """
    text = "".join(el.itertext())
    text = re.sub(r"//[^\n]*", lambda m: COMMENT + " ".join(m.group(0).split()) + "\x02", text)
    return re.sub(r"\s+", " ", text).strip()


def cell_state(text):
    t = (text or "").strip()
    if t in STRONG:
        return t
    if t in SOFT:
        return "s" + SOFT[t]
    return "x"                                  # '' / x / N / Z / 约束文本：不是固定位


def diagram_cells(regdiagram, enc_boxes=()):
    """把 regdiagram（可叠加编码级 box 覆盖）变成 32 位状态串，下标 = 位号。

    每位取值：'0'/'1' 强固定；'s0'/'s1' 软固定；'x' 变量（含图上没画到的位）。
    编码级 box 只覆盖写明了具体取值的位，空/x 单元格不改变 iclass 图上的状态。
    """
    cells = ["x"] * WIDTH

    def apply(box, override):
        hibit = int(box.get("hibit"))
        offset = 0
        for c in box.findall("c"):
            n = int(c.get("colspan", 1))
            st = cell_state(c.text)
            for i in range(n):
                pos = hibit - offset - i
                if 0 <= pos < WIDTH:
                    if not override or st in STRONG or st.startswith("s"):
                        cells[pos] = st
                offset += 1

    for box in regdiagram.findall("box"):
        apply(box, False)
    for box in enc_boxes:
        apply(box, True)
    return cells


def cells_to_masks(cells):
    """状态串 -> (mask, fixed, soft_mask, soft_value, variable_mask)。"""
    mask = fixed = smask = sval = var = 0
    for pos, st in enumerate(cells):
        if st in STRONG:
            mask |= 1 << pos
            fixed |= int(st) << pos
        elif st in ("s0", "s1"):
            smask |= 1 << pos
            sval |= int(st[1]) << pos
        else:
            var |= 1 << pos
    return mask, fixed, smask, sval, var


def diagram_fields(regdiagram, enc_boxes=()):
    """regdiagram 上的命名域：name -> {start, width, hibit, usename, constraint, fixed}。

    同名域可能不止一个（如 PRFM 的两个 option），所以这里返回列表并保留 (start, width)。
    """
    out = []
    for box in regdiagram.findall("box"):
        if not box.get("name"):
            continue
        hibit = int(box.get("hibit"))
        width = int(box.get("width", 1))
        out.append({"name": box.get("name"), "hibit": hibit, "start": hibit - width + 1, "width": width,
                    "usename": box.get("usename"), "constraint": box.get("constraint")})
    for box in enc_boxes:
        if box.get("name") and not any(f["name"] == box.get("name") and f["hibit"] == int(box.get("hibit"))
                                       for f in out):
            hibit = int(box.get("hibit"))
            width = int(box.get("width", 1))
            out.append({"name": box.get("name"), "hibit": hibit, "start": hibit - width + 1, "width": width,
                        "usename": box.get("usename"), "constraint": box.get("constraint"), "encoding_level": True})
    return out


class Encoding:
    """一个 <encoding>：定位信息 + 位状态 + 页内各类文本。"""

    def __init__(self, page, iclass, el, iclass_index):
        self.page = page
        self.iclass = iclass
        self.iclass_index = iclass_index
        self.el = el
        self.name = el.get("name")
        self.bitdiffs = el.get("bitdiffs")
        self.label = el.get("label")
        rd = iclass.find("regdiagram")
        self.psname = rd.get("psname")
        self.enc_boxes = el.findall("box")
        self.cells = diagram_cells(rd, self.enc_boxes)
        (self.mask, self.fixed, self.soft_mask, self.soft_value, self.variable_mask) = cells_to_masks(self.cells)
        self.fields = diagram_fields(rd, self.enc_boxes)
        asm = el.find("asmtemplate")
        self.asm_template = " ".join((norm_text(asm) if asm is not None else "").split())
        # Decode / Postdecode：iclass 级，一个 iclass 内的编码共享
        self.decode_text, self.postdecode_text = [], []
        self.decode_callees, self.postdecode_callees = [], []
        for ps in iclass.findall("ps_section/ps"):
            pst = ps.find("pstext")
            body = norm_text(pst)
            callees = callee_links(pst)
            if pst.get("section") == "Decode":
                self.decode_text.append(body)
                self.decode_callees.append(callees)
            elif pst.get("section") == "Postdecode":
                self.postdecode_text.append(body)
                self.postdecode_callees.append(callees)
        self.decode_ps_names = [ps.get("name") for ps in iclass.findall("ps_section/ps")]
        # 别名页：<equivalent_to> 给出等价的基本汇编形式与别名条件；<aliasto> 指回父指令页
        eq = el.find("equivalent_to")
        self.equivalent_to = norm_text(eq.find("asmtemplate")) if eq is not None and eq.find("asmtemplate") is not None else None
        self.aliascond = norm_text(eq.find("aliascond")) if eq is not None and eq.find("aliascond") is not None else None
        self.explanations = [x for x in page.explanations if x["enclist"] is None or self.name in x["enclist"]]
        self.docvars = {d.get("key"): d.get("value") for d in el.findall("docvars/docvar")}
        self.features = page.iclass_features[iclass_index]

    def keys(self):
        return {"xml_file": self.page.file, "section_id": self.page.section_id, "section_type": self.page.section_type,
                "iclass_id": self.iclass.get("id"), "iclass_name": self.iclass.get("name"), "iclass_index": self.iclass_index,
                "encoding_name": self.name, "psname": self.psname}

    def __repr__(self):
        return "<Encoding %s %s>" % (self.page.file, self.name)


class Page:
    def __init__(self, path, file):
        self.file = file
        self.root = ET.parse(path).getroot()
        r = self.root
        self.section_id = r.get("id")
        self.section_type = r.get("type")
        self.heading = norm_text(r.find("heading")) if r.find("heading") is not None else None
        self.docvars = {d.get("key"): d.get("value") for d in r.findall("docvars/docvar")}
        self.mnemonic = self.docvars.get("mnemonic")
        self.alias_mnemonic = self.docvars.get("alias_mnemonic")
        self.aliasto = [(a.get("refiform"), a.get("iformid")) for a in r.iter("aliasto")]
        # <desc>：简述、正文、结构化标记
        self.brief = None
        self.desc_text = ""
        self.desc_flags = {}
        d = r.find("desc")
        if d is not None:
            b = d.find("brief")
            self.brief = norm_text(b) if b is not None else None
            for c in d:
                if c.tag in ("brief", "authored"):
                    continue
                self.desc_flags[c.tag] = norm_text(c) or (c.get("output") or c.get("condition") or "True")
            self.desc_text = norm_text(d)
        self.encodingnotes = ""
        for tag in ("encodingnotes", "syntaxnotes"):
            for e in d.iter(tag) if d is not None else ():
                self.encodingnotes += " " + norm_text(e)
        self.operational_notes = ""
        on = r.find("operationalnotes")
        if on is not None:
            self.operational_notes = norm_text(on)
        self.alias_refs = []                     # 本指令被哪些别名使用
        for a in r.findall("alias_list/aliasref"):
            self.alias_refs.append({"alias_page_id": a.get("aliaspageid"), "alias_file": a.get("aliasfile"),
                                    "text": norm_text(a.find("text")) if a.find("text") is not None else "",
                                    "aliaspref": norm_text(a.find("aliaspref")) if a.find("aliaspref") is not None else None})
        # <explanations>
        self.explanations = []
        ex = r.find("explanations")
        if ex is not None:
            for e in ex.findall("explanation"):
                sym = e.find("symbol")
                enclist = [s.strip() for s in (e.get("enclist") or "").split(",") if s.strip()] or None
                item = {"symbol": norm_text(sym) if sym is not None else None, "link": sym.get("link") if sym is not None else None,
                        "enclist": enclist, "symboldefcount": e.get("symboldefcount")}
                for kind in ("account", "definition"):
                    k = e.find(kind)
                    if k is not None:
                        item["kind"] = kind
                        item["encodedin"] = k.get("encodedin")
                        intro = k.find("intro")
                        item["intro"] = norm_text(intro) if intro is not None else ""
                        item["text"] = norm_text(k)
                        item["value_table"] = []
                        for row in k.findall(".//tbody/tr"):
                            cells = [norm_text(c) for c in row.findall("entry")]
                            if len(cells) >= 2:
                                item["value_table"].append(cells[:2])
                item.setdefault("kind", None)
                self.explanations.append(item)
        # 页级伪代码：Execute 页内所有编码共享；"Shared Decode"（pstext section="Postdecode"）定义 datasize、
        # regsize 这类共享变量，Decode 段里直接引用它们（见 ldr_imm_gen.xml）。
        self.execute_text, self.execute_callees = [], []
        self.shared_decode_text = []
        for ps in r.findall("ps_section/ps"):
            pst = ps.find("pstext")
            if pst is None:
                continue
            if pst.get("section") == "Execute":
                self.execute_text.append(norm_text(ps))
                self.execute_callees.append(callee_links(pst))
            elif pst.get("section") in ("Decode", "Postdecode"):
                self.shared_decode_text.append(norm_text(pst))
        # iclass 级特性（arch_variant@feature）
        self.iclass_features = []
        for ic in r.findall("classes/iclass"):
            av = ic.find("arch_variants")
            self.iclass_features.append([a.get("feature") for a in av.findall("arch_variant")] if av is not None else [])
        # 所有编码
        self.encodings = []
        for i, ic in enumerate(r.findall("classes/iclass")):
            for el in ic.findall("encoding"):
                self.encodings.append(Encoding(self, ic, el, i))


def callee_links(pstext):
    """一段伪代码里引用到的共享函数 link id（去重，保持出现顺序）。"""
    out = []
    for a in pstext.iter("a"):
        link = a.get("link") or ""
        if a.get("file") == "shared_pseudocode.xml" and link.startswith("func_") and link not in out:
            out.append(link)
    return out


class Release:
    """整个发行包的索引：按文件、页 id、psname、编码名查找。"""

    def __init__(self, xml_dir):
        self.xml_dir = xml_dir
        self.pages = {}
        self.shared_functions = {}               # link id -> (name, text)
        self.files_scanned = []
        for fn in sorted(os.listdir(xml_dir)):
            if not fn.endswith(".xml"):
                continue
            path = os.path.join(xml_dir, fn)
            self.files_scanned.append(fn)
            if fn == "shared_pseudocode.xml":
                self._load_shared(path)
                continue
            p = Page(path, fn)
            self.pages[fn] = p
        self.by_psname = defaultdict(list)
        self.by_encoding_name = defaultdict(list)
        self.by_section_id = defaultdict(list)
        self.encodings = []
        for p in self.pages.values():
            if p.section_type not in ("instruction", "alias"):
                continue
            self.by_section_id[p.section_id].append(p)
            for e in p.encodings:
                self.encodings.append(e)
                self.by_psname[e.psname].append(e)
                self.by_encoding_name[e.name].append(e)

    def _load_shared(self, path):
        """共享函数用 pstext 里的 <anchor link="func_..."> 作为被引用的 id（一个函数可有多个重载锚点）。"""
        root = ET.parse(path).getroot()
        for ps in root.iter("ps"):
            pst = ps.find("pstext")
            for a in pst.iter("anchor"):
                self.shared_functions[a.get("link")] = (ps.get("name"), norm_text(ps), callee_links(pst))

    def shared_text(self, link_id):
        entry = self.shared_functions.get(link_id)
        return entry[1] if entry else None
