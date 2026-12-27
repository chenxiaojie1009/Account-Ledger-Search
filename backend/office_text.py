"""旧版 Office 文本抽取（纯标准库，无外部依赖）

用途：`.doc`（Word 97-2003 二进制）浏览器无法直接渲染，这里从 OLE 复合文档里
提取正文文字，供后台“文件管理”和三维前端的“在线预览”展示。
同时提供 `sniff`：识别「扩展名是 .doc、实际是 .docx/ZIP」的常见错标文件。

实现依据：
  · MS-CFB：复合文件二进制格式（FAT / MiniFAT / 目录项）
  · MS-DOC：FIB、分片表（CLX / PlcPcd）

限制（会在接口里如实返回 note）：
  · 只提取文字，不含排版、表格线、图片；
  · 文本框、页眉页脚、脚注不在主文档流里，可能缺失；
  · 加密文档无法解析。
"""
import html as _html
import io
import posixpath
import re
import struct
import zipfile

CFB_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
ZIP_MAGIC = b"PK\x03\x04"

MAX_TEXT_CHARS = 300000

# Word 控制字符 → 可读文本
# 0x0D 段落结束、0x07 单元格结束、0x0B 手动换行、0x0C 分页；0x13/0x14/0x15 域
_CTRL_MAP = {
    0x0D: "\n",
    0x0A: "\n",
    0x0B: "\n",
    0x0C: "\n",
    0x07: "\t",
    0x09: "\t",
    0x1E: "-",   # 不间断连字符
    0x1F: "",    # 可选连字符
    0x01: "",    # 图片
    0x08: "",    # 绘图对象
    0x02: "",    # 脚注引用
    0x05: "",    # 批注引用
    0x13: "",    # 域开始
    0x14: "",    # 域分隔
    0x15: "",    # 域结束
}


class _Cfb:
    """最小 OLE 复合文档读取器：按名字取根目录下的流。"""

    def __init__(self, data):
        if len(data) < 512 or data[:8] != CFB_MAGIC:
            raise ValueError("不是 OLE 复合文档")
        self.data = data
        sector_shift = struct.unpack_from("<H", data, 0x1E)[0]
        mini_shift = struct.unpack_from("<H", data, 0x20)[0]
        if sector_shift not in (9, 12) or mini_shift != 6:
            raise ValueError("复合文档扇区参数异常")
        self.ss = 1 << sector_shift
        self.mss = 1 << mini_shift
        self.num_fat = struct.unpack_from("<I", data, 0x2C)[0]
        self.dir_start = struct.unpack_from("<i", data, 0x30)[0]
        self.cutoff = struct.unpack_from("<I", data, 0x38)[0]
        self.minifat_start = struct.unpack_from("<i", data, 0x3C)[0]
        self.num_minifat = struct.unpack_from("<I", data, 0x40)[0]
        difat_start = struct.unpack_from("<i", data, 0x44)[0]
        num_difat = struct.unpack_from("<I", data, 0x48)[0]

        difat = list(struct.unpack_from("<109i", data, 0x4C))
        sid = difat_start
        guard = 0
        while sid >= 0 and guard < 65536:
            guard += 1
            sec = self._sector(sid)
            if len(sec) < self.ss:
                break
            vals = list(struct.unpack_from("<%di" % (self.ss // 4), sec, 0))
            difat.extend(vals[:-1])
            sid = vals[-1]
        self.fat = []
        for fs in difat[: max(0, self.num_fat)]:
            if fs < 0:
                continue
            sec = self._sector(fs)
            if len(sec) < self.ss:
                continue
            self.fat.extend(struct.unpack_from("<%di" % (self.ss // 4), sec, 0))

        self.dirs = []   # (name, type, start, size)
        sid = self.dir_start
        guard = 0
        while sid >= 0 and guard < 65536:
            guard += 1
            sec = self._sector(sid)
            if len(sec) < self.ss:
                break
            for off in range(0, self.ss, 128):
                ent = sec[off:off + 128]
                if len(ent) < 128:
                    break
                name_len = struct.unpack_from("<H", ent, 0x40)[0]
                typ = ent[0x42]
                if typ not in (1, 2, 5) or name_len < 2 or name_len > 64:
                    continue
                try:
                    name = ent[: name_len - 2].decode("utf-16-le", "ignore")
                except Exception:
                    continue
                start = struct.unpack_from("<i", ent, 0x74)[0]
                size = struct.unpack_from("<Q", ent, 0x78)[0]
                self.dirs.append((name, typ, start, size))
            sid = self._next(sid)

        root = next((d for d in self.dirs if d[1] == 5), None)
        self.ministream = b""
        if root and root[2] >= 0 and root[3] > 0:
            self.ministream = self._read_chain(root[2], root[3])
        self.minifat = []
        sid = self.minifat_start
        guard = 0
        while sid >= 0 and guard < 65536:
            guard += 1
            sec = self._sector(sid)
            if len(sec) < self.ss:
                break
            self.minifat.extend(struct.unpack_from("<%di" % (self.ss // 4), sec, 0))
            sid = self._next(sid)

    def _sector(self, sid):
        off = (sid + 1) * self.ss
        return self.data[off: off + self.ss]

    def _next(self, sid):
        if 0 <= sid < len(self.fat):
            return self.fat[sid]
        return -1

    def _read_chain(self, start, size):
        out = bytearray()
        sid = start
        guard = 0
        while sid >= 0 and len(out) < size and guard < 65536:
            guard += 1
            out.extend(self._sector(sid))
            sid = self._next(sid)
        return bytes(out[:size])

    def _read_mini_chain(self, start, size):
        out = bytearray()
        sid = start
        guard = 0
        while sid >= 0 and len(out) < size and guard < 65536:
            guard += 1
            off = sid * self.mss
            out.extend(self.ministream[off: off + self.mss])
            if 0 <= sid < len(self.minifat):
                sid = self.minifat[sid]
            else:
                break
        return bytes(out[:size])

    def stream(self, name):
        for (n, typ, start, size) in self.dirs:
            if typ == 2 and n == name and size > 0:
                if size < self.cutoff:
                    return self._read_mini_chain(start, size)
                return self._read_chain(start, size)
        return b""


def sniff(data):
    """按文件头与 ZIP/OLE 内部结构识别真实格式。

    返回：'docx' / 'xlsx' / 'pptx'（OOXML）、'doc' / 'xls' / 'ppt'（旧版 OLE）、
    'zip'（其它 ZIP）、'pdf'、'other'。不能只凭 PK 文件头就认定是 docx，
    否则 .xlsx/.pptx 会被错送到 Word 解析器并报“缺少 word/document.xml”。
    """
    if not data:
        return "empty"
    if data[:4] == ZIP_MAGIC:
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                names = {n.replace("\\", "/").lower() for n in z.namelist()}
            if "word/document.xml" in names:
                return "docx"
            if "xl/workbook.xml" in names:
                return "xlsx"
            if "ppt/presentation.xml" in names:
                return "pptx"
        except Exception:
            pass
        return "zip"
    if data[:8] == CFB_MAGIC:
        try:
            cfb = _Cfb(data)
            if cfb.stream("WordDocument"):
                return "doc"
            if cfb.stream("Workbook") or cfb.stream("Book"):
                return "xls"
            if cfb.stream("PowerPoint Document"):
                return "ppt"
        except Exception:
            pass
        return "ole"
    if data[:5] == b"%PDF-":
        return "pdf"
    return "other"


# ---------------- OOXML（xlsx / pptx）文字抽取 ----------------
_ZIP_MEMBER_LIMIT = 32 * 1024 * 1024


def _read_member(z, name, limit=_ZIP_MEMBER_LIMIT):
    info = z.getinfo(name)
    if info.file_size > limit:
        raise ValueError("文档内容过大")
    return z.read(info)


def _attr(tag_text, name):
    m = re.search(r'\b' + re.escape(name) + r'\s*=\s*"([^"]*)"', tag_text)
    return _html.unescape(m.group(1)) if m else ""


def _xml_texts(xml, tag):
    """取 XML 中某个简单标签（可带命名空间前缀）的全部文本并反转义。"""
    out = []
    for m in re.finditer(r'<(?:[A-Za-z0-9_]+:)?' + tag + r'\b[^>]*>(.*?)</(?:[A-Za-z0-9_]+:)?' + tag + r'>', xml, re.S):
        out.append(_html.unescape(re.sub(r"<[^>]+>", "", m.group(1))))
    return out


def extract_xlsx_text(data, max_chars=MAX_TEXT_CHARS, max_sheets=5, max_rows=500):
    """从 .xlsx/.xlsm（OOXML）抽取前 N 张工作表、每表前 M 行文字（制表符分隔）。"""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = set(z.namelist())
        shared = []
        if "xl/sharedStrings.xml" in names:
            try:
                sx = _read_member(z, "xl/sharedStrings.xml").decode("utf-8", "ignore")
                for si in re.findall(r"<si\b[^>]*>(.*?)</si>", sx, re.S):
                    parts = re.findall(r"<t\b[^>]*>(.*?)</t>", si, re.S)
                    shared.append(_html.unescape("".join(parts)))
            except Exception:
                shared = []
        sheets = []  # [(name, zip_path)]
        rels = {}
        if "xl/_rels/workbook.xml.rels" in names:
            try:
                rx = _read_member(z, "xl/_rels/workbook.xml.rels").decode("utf-8", "ignore")
                for m in re.finditer(r"<Relationship\b[^>]*/?>", rx):
                    rid = _attr(m.group(0), "Id")
                    target = _attr(m.group(0), "Target")
                    if rid and target:
                        rels[rid] = target
            except Exception:
                rels = {}
        if "xl/workbook.xml" in names:
            try:
                wx = _read_member(z, "xl/workbook.xml").decode("utf-8", "ignore")
                for m in re.finditer(r"<sheet\b[^>]*/?>", wx):
                    tag = m.group(0)
                    title = _attr(tag, "name") or ("工作表%d" % (len(sheets) + 1))
                    rid = ""
                    rm = re.search(r'\br:id\s*=\s*"([^"]*)"', tag)
                    if rm:
                        rid = _html.unescape(rm.group(1))
                    target = rels.get(rid, "")
                    if target:
                        if target.startswith("/"):
                            path = target.lstrip("/")
                        else:
                            path = posixpath.normpath(posixpath.join("xl", target))
                    else:
                        path = ""
                    if path in names:
                        sheets.append((title, path))
            except Exception:
                sheets = []
        if not sheets:
            # 兜底：按文件名收集 sheetN.xml
            cand = []
            for n in names:
                m = re.match(r"xl/worksheets/sheet(\d+)\.xml$", n)
                if m:
                    cand.append((int(m.group(1)), n))
            for i, (_, n) in enumerate(sorted(cand), 1):
                sheets.append(("工作表%d" % i, n))
        if not sheets:
            raise ValueError("不是有效的 Excel 工作簿（缺少工作表）")
        lines = []
        total = 0
        for idx, (title, path) in enumerate(sheets[:max_sheets]):
            try:
                xml = _read_member(z, path).decode("utf-8", "ignore")
            except Exception:
                continue
            lines.append("工作表%d：%s" % (idx + 1, title))
            rows_done = 0
            for rm in re.finditer(r"<row\b[^>]*>(.*?)</row>", xml, re.S):
                if rows_done >= max_rows:
                    break
                cells = []
                for cm in re.finditer(r"<c\b([^>]*?)(?:/>|>(.*?)</c>)", rm.group(1), re.S):
                    attrs = cm.group(1) or ""
                    inner = cm.group(2) or ""
                    ctype = _attr("<c " + attrs + ">", "t")
                    val = ""
                    if ctype == "inlineStr":
                        val = _html.unescape("".join(re.findall(r"<t\b[^>]*>(.*?)</t>", inner, re.S)))
                    else:
                        vm = re.search(r"<v\b[^>]*>(.*?)</v>", inner, re.S)
                        raw = _html.unescape(vm.group(1)) if vm else ""
                        if ctype == "s":
                            try:
                                val = shared[int(raw)]
                            except Exception:
                                val = ""
                        elif ctype == "b":
                            val = "TRUE" if raw == "1" else ("FALSE" if raw else "")
                        else:
                            val = raw
                    cells.append(val.replace("\t", " ").replace("\r", " ").replace("\n", " "))
                if cells:
                    line = "\t".join(cells).rstrip()
                    if line.strip():
                        lines.append(line)
                        total += len(line) + 1
                        rows_done += 1
                if total > max_chars:
                    break
            if len(sheets) > max_sheets:
                continue
            lines.append("")
            if total > max_chars:
                break
        text = "\n".join(lines).strip()
        if not text:
            raise ValueError("Excel 工作表中没有可显示的文字")
        if len(sheets) > max_sheets:
            text += "\n（仅显示前 %d 张工作表）" % max_sheets
        return text[:max_chars]


def extract_pptx_text(data, max_chars=MAX_TEXT_CHARS, max_slides=100):
    """从 .pptx/.pptm（OOXML）按页抽取文字（仅文字内容，不含版式与图片）。"""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = set(z.namelist())
        slides = []
        # 优先按 presentation.xml 的页序与关系文件解析；失败则按 slideN 数字排序
        if "ppt/presentation.xml" in names and "ppt/_rels/presentation.xml.rels" in names:
            try:
                px = _read_member(z, "ppt/presentation.xml").decode("utf-8", "ignore")
                rx = _read_member(z, "ppt/_rels/presentation.xml.rels").decode("utf-8", "ignore")
                rels = {}
                for m in re.finditer(r"<Relationship\b[^>]*/?>", rx):
                    rid = _attr(m.group(0), "Id")
                    target = _attr(m.group(0), "Target")
                    if rid and target:
                        rels[rid] = target
                for m in re.finditer(r"<p:sldId\b[^>]*/?>", px):
                    rm = re.search(r'\br:id\s*=\s*"([^"]*)"', m.group(0))
                    if not rm:
                        continue
                    target = rels.get(rm.group(1), "")
                    if not target:
                        continue
                    path = target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join("ppt", target))
                    if path in names:
                        slides.append(path)
            except Exception:
                slides = []
        if not slides:
            cand = []
            for n in names:
                m = re.match(r"ppt/slides/slide(\d+)\.xml$", n)
                if m:
                    cand.append((int(m.group(1)), n))
            slides = [n for _, n in sorted(cand)]
        if not slides:
            raise ValueError("不是有效的 PowerPoint 文稿（缺少幻灯片）")
        lines = []
        total = 0
        for idx, path in enumerate(slides[:max_slides], 1):
            try:
                xml = _read_member(z, path, 16 * 1024 * 1024).decode("utf-8", "ignore")
            except Exception:
                continue
            texts = [t.strip() for t in _xml_texts(xml, "t") if t.strip()]
            lines.append("第 %d 页" % idx)
            lines.append(" ".join(texts) if texts else "（本页无文字）")
            lines.append("")
            total += sum(len(t) for t in texts) + 16
            if total > max_chars:
                break
        if len(lines) <= 1:
            raise ValueError("PPT 中没有可显示的文字")
        text = "\n".join(lines).strip()
        if len(slides) > max_slides:
            text += "\n（仅显示前 %d 页）" % max_slides
        return text[:max_chars]


def _decode_ansi(raw):
    """8 位分片：中文文档多为 GBK；先试严格 UTF-8，再 GBK，最后 cp1252。"""
    if all(b < 0x80 for b in raw):
        return raw.decode("ascii", "ignore")
    for enc in ("utf-8", "gbk", "cp1252"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", "replace")


def _parse_clx(clx):
    """解析 CLX（分片表），返回 [(cp_start, cp_end, fc, compressed)]。"""
    i = 0
    n = len(clx)
    while i < n:
        tag = clx[i]
        if tag == 0x01:  # Prc：跳过
            if i + 3 > n:
                break
            cb = struct.unpack_from("<h", clx, i + 1)[0]
            i += 3 + max(0, cb)
        elif tag == 0x02:  # Pcdt
            if i + 5 > n:
                break
            lcb = struct.unpack_from("<I", clx, i + 1)[0]
            return _parse_plcpcd(clx[i + 5: i + 5 + lcb])
        else:
            break
    return []


def _parse_plcpcd(plc):
    if len(plc) < 16:
        return []
    count = (len(plc) - 4) // 12
    if count <= 0:
        return []
    try:
        cps = list(struct.unpack_from("<%di" % (count + 1), plc, 0))
    except struct.error:
        return []
    off = 4 * (count + 1)
    pieces = []
    for idx in range(count):
        try:
            fc_raw = struct.unpack_from("<I", plc, off + idx * 8 + 2)[0]
        except struct.error:
            break
        compressed = bool(fc_raw & 0x40000000)
        fc = fc_raw & 0x3FFFFFFF
        pieces.append((cps[idx], cps[idx + 1], fc, compressed))
    return pieces


def _clean_text(text):
    out = []
    in_field_instr = False
    for ch in text:
        code = ord(ch)
        if code == 0x13:
            in_field_instr = True
            continue
        if code == 0x14:
            in_field_instr = False
            continue
        if code == 0x15:
            continue
        if in_field_instr:
            continue
        if code in _CTRL_MAP:
            out.append(_CTRL_MAP[code])
        elif code < 32:
            out.append(" ")
        else:
            out.append(ch)
    text = "".join(out)
    # 折叠空行、去掉行尾空白
    lines = [ln.rstrip() for ln in text.replace("\r", "\n").split("\n")]
    result = []
    blank = 0
    for ln in lines:
        if ln.strip():
            blank = 0
            result.append(ln)
        else:
            blank += 1
            if blank <= 1:
                result.append("")
    return "\n".join(result).strip()


def extract_doc_text(data, max_chars=MAX_TEXT_CHARS):
    """从 Word 97-2003 (.doc) 字节流提取纯文本；失败抛 ValueError。"""
    cfb = _Cfb(data)
    wd = cfb.stream("WordDocument")
    if not wd or len(wd) < 0x20:
        raise ValueError("缺少 WordDocument 数据流")
    n_fib = struct.unpack_from("<H", wd, 2)[0]
    flags = struct.unpack_from("<H", wd, 0x0A)[0]
    f_which_tbl = bool(flags & 0x0200)
    ccp_text = struct.unpack_from("<i", wd, 0x004C)[0] if len(wd) >= 0x50 else 0
    table = cfb.stream("1Table" if f_which_tbl else "0Table")
    if not table:
        table = cfb.stream("0Table") or cfb.stream("1Table")

    pieces = []
    if table and len(wd) >= 0x01AA and n_fib >= 0x00C1:
        fc_clx = struct.unpack_from("<I", wd, 0x01A2)[0]
        lcb_clx = struct.unpack_from("<I", wd, 0x01A6)[0]
        if 0 <= fc_clx < len(table) and lcb_clx > 0:
            pieces = _parse_clx(table[fc_clx: fc_clx + lcb_clx])

    raw_text = ""
    if pieces:
        # Word 97+ 一律以分片表为准（fast-save 文档的 fcMin..fcMac 区间里混着
        # 格式/旧内容，连续读会混入二进制垃圾）。分片 CP 连续编码
        # 「正文 → 脚注 → 页眉 → …」，只取正文段（ccpText）。
        last_cp = pieces[-1][1]
        limit = ccp_text if 0 < ccp_text <= last_cp else last_cp
        chunks = []
        for (cp_start, cp_end, fc, compressed) in pieces:
            if cp_start >= limit:
                break
            cp_end = min(cp_end, limit)
            n_chars = cp_end - cp_start
            if n_chars <= 0:
                continue
            if compressed:
                start = fc // 2
                raw = wd[start: start + n_chars]
                chunks.append(_decode_ansi(raw))
            else:
                start = fc
                raw = wd[start: start + n_chars * 2]
                chunks.append(raw.decode("utf-16-le", "ignore"))
        raw_text = "".join(chunks)
    if not raw_text:
        # 兜底：Word 6/95 或分片表缺失时，正文在 fcMin..fcMac
        fc_min = struct.unpack_from("<i", wd, 0x18)[0]
        fc_mac = struct.unpack_from("<i", wd, 0x1C)[0]
        if 0 <= fc_min < fc_mac <= len(wd):
            raw = wd[fc_min:fc_mac]
            if raw.count(b"\x00") > len(raw) // 4:
                raw_text = raw.decode("utf-16-le", "ignore")
            else:
                raw_text = _decode_ansi(raw)
    if not raw_text:
        raise ValueError("未能定位正文（可能是加密或非 Word 97+ 文档）")
    text = _clean_text(raw_text)
    if not text:
        raise ValueError("文档正文为空")
    return text[:max_chars]
