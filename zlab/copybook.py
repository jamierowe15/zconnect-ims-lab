"""Day 3: COBOL copybooks and data transformation, the core of what z/OS Connect does.

A mainframe program does not speak JSON. It expects a fixed-layout record
described by a COBOL *copybook*:

      01 ACCT-REQUEST.
         05 REQ-ACCT-NO     PIC X(10).
         05 REQ-AMOUNT      PIC S9(9)V99 SIGN LEADING SEPARATE.

z/OS Connect reads that layout (at build time it becomes a service archive,
.sar) and converts JSON <-> bytes on every call. This module does the same.

Supported: levels 01-49, PIC X(n), 9(n), S9(n)V9(m) [DISPLAY, SIGN LEADING/TRAILING
SEPARATE], COMP-3 (packed decimal, bytes only), FILLER, OCCURS n, VALUE (ignored).
"""
import re
from decimal import Decimal

from .hlasm import Abend, pack_int, unpack_packed


class CopybookError(Exception):
    pass


def _pic_len(pic):
    """Expand PIC like S9(7)V99 into (kind, digits_int, digits_frac, signed)."""
    p = pic.upper()
    signed = p.startswith("S")
    p = p.lstrip("S")
    exp = re.sub(r"([X9A])\((\d+)\)", lambda m: m.group(1) * int(m.group(2)), p)
    if set(exp) <= set("XA"):
        return "X", len(exp), 0, False
    if "V" in exp:
        i, f = exp.split("V")
    else:
        i, f = exp, ""
    if set(i + f) - set("9"):
        raise CopybookError(f"unsupported PIC {pic}")
    return "9", len(i), len(f), signed


class Field:
    def __init__(self, name, level, pic=None, usage="DISPLAY", sign_sep=None, occurs=1):
        self.name, self.level, self.pic, self.usage = name, level, pic, usage
        self.sign_sep, self.occurs, self.children = sign_sep, occurs, []
        self.offset = 0
        if pic:
            self.kind, self.int_d, self.frac_d, self.signed = _pic_len(pic)
        else:
            self.kind = "GROUP"

    @property
    def size(self):
        if self.kind == "GROUP":
            return sum(c.size * c.occurs for c in self.children)
        if self.kind == "X":
            return self.int_d
        digits = self.int_d + self.frac_d
        if self.usage == "COMP-3":
            return digits // 2 + 1
        return digits + (1 if self.signed and self.sign_sep else 0)

    def json_name(self):
        """REQ-ACCT-NO -> reqAcctNo (the camelCase names z/OS Connect generates)."""
        parts = self.name.lower().split("-")
        return parts[0] + "".join(p.capitalize() for p in parts[1:])


def parse(text):
    """Parse copybook source text into a root Field (the 01 level)."""
    body = []
    for line in text.splitlines():
        if len(line) > 6 and line[6] in "*/":
            continue                                   # comment line (indicator in column 7)
        if len(line) >= 7 and (line[:6].strip() == "" or line[:6].isdigit()):
            body.append(line[7:72])                    # fixed format: code lives in columns 8-72
        else:
            body.append(line)
    src = " ".join(body)
    stmts = [s.strip() for s in re.split(r"\.(?=\s|$)", src) if s.strip()]
    root, stack = None, []
    for s in stmts:
        toks = s.split()
        if not toks[0].isdigit():
            continue
        level = int(toks[0])
        name = toks[1].upper() if len(toks) > 1 else "FILLER"
        up = " ".join(toks[2:]).upper()
        pic = None
        m = re.search(r"PIC(?:TURE)?\s+(?:IS\s+)?(\S+)", up)
        if m:
            pic = m.group(1)
        usage = "COMP-3" if re.search(r"COMP-3|PACKED-DECIMAL", up) else "DISPLAY"
        sep = None
        if "SIGN LEADING SEPARATE" in up or "LEADING SEPARATE" in up:
            sep = "LEADING"
        elif "SIGN TRAILING SEPARATE" in up or "TRAILING SEPARATE" in up:
            sep = "TRAILING"
        occ = re.search(r"OCCURS\s+(\d+)", up)
        f = Field(name, level, pic, usage, sep, int(occ.group(1)) if occ else 1)
        if f.kind == "9" and f.signed and usage == "DISPLAY" and not sep:
            raise CopybookError(f"{name}: signed DISPLAY fields must say SIGN LEADING SEPARATE in this lab "
                                "(overpunched signs differ between EBCDIC and ASCII)")
        if root is None:
            root = f
            stack = [f]
            continue
        while stack and stack[-1].level >= level:
            stack.pop()
        if not stack:
            raise CopybookError(f"level {level} {name} has no parent")
        stack[-1].children.append(f)
        stack.append(f)
    if root is None:
        raise CopybookError("no 01 level found")
    _offsets(root, 0)
    return root


def _offsets(f, off):
    f.offset = off
    if f.kind == "GROUP":
        for c in f.children:
            _offsets(c, off)
            off += c.size * c.occurs
    return off


def leaves(f, prefix=""):
    if f.kind != "GROUP":
        yield f
    for c in f.children:
        yield from leaves(c)


def _enc_display(f, v):
    if f.kind == "X":
        s = "" if v is None else str(v)
        if len(s) > f.size:
            raise CopybookError(f"{f.name}: value '{s}' longer than PIC X({f.size})")
        return s.ljust(f.size)
    d = Decimal(str(v if v not in (None, "") else 0))
    scaled = int((d * (10 ** f.frac_d)).to_integral_value())
    if scaled < 0 and not f.signed:
        raise CopybookError(f"{f.name}: negative value for unsigned field")
    digits = str(abs(scaled)).rjust(f.int_d + f.frac_d, "0")
    if len(digits) > f.int_d + f.frac_d:
        raise CopybookError(f"{f.name}: {v} does not fit PIC {f.pic}")
    if f.signed:
        sign = "-" if scaled < 0 else "+"
        return sign + digits if f.sign_sep == "LEADING" else digits + sign
    return digits


def _dec_display(f, s, strict=True):
    if f.kind == "X":
        return s.rstrip()
    raw = s
    sign = 1
    if f.signed:
        sch = raw[0] if f.sign_sep == "LEADING" else raw[-1]
        raw = raw[1:] if f.sign_sep == "LEADING" else raw[:-1]
        if sch == "-":
            sign = -1
        elif sch != "+" and strict:
            raise Abend("S0C7", f"{f.name}: invalid sign '{sch}'")
    if not raw.isdigit():
        if strict:
            raise Abend("S0C7", f"{f.name}: '{s}' is not numeric")
        return None
    val = Decimal(int(raw)) / (10 ** f.frac_d) * sign
    return int(val) if f.frac_d == 0 else float(val)


def to_record(root, data: dict) -> str:
    """JSON-style dict (camelCase keys) -> fixed-width record text."""
    buf = [" "] * root.size
    for f in leaves(root):
        if f.name == "FILLER":
            continue
        if f.usage == "COMP-3":
            raise CopybookError(f"{f.name}: COMP-3 fields are binary; use to_bytes() for those")
        v = data.get(f.json_name(), data.get(f.name))
        enc = _enc_display(f, v)
        buf[f.offset:f.offset + len(enc)] = list(enc)
    return "".join(buf)


def from_record(root, rec: str, strict=True) -> dict:
    rec = rec.ljust(root.size)
    out = {}
    for f in leaves(root):
        if f.name == "FILLER":
            continue
        out[f.json_name()] = _dec_display(f, rec[f.offset:f.offset + f.size], strict)
    return out


def to_bytes(root, data: dict) -> bytes:
    """Same as to_record but packs COMP-3 fields, showing how money is really stored."""
    buf = bytearray(b" " * root.size)
    for f in leaves(root):
        if f.name == "FILLER":
            continue
        v = data.get(f.json_name(), 0 if f.kind == "9" else "")
        if f.usage == "COMP-3":
            scaled = int((Decimal(str(v)) * (10 ** f.frac_d)).to_integral_value())
            b = pack_int(scaled, f.size)
        else:
            b = _enc_display(f, v).encode("ascii")
        buf[f.offset:f.offset + len(b)] = b
    return bytes(buf)


def from_bytes(root, raw: bytes) -> dict:
    out = {}
    for f in leaves(root):
        if f.name == "FILLER":
            continue
        chunk = raw[f.offset:f.offset + f.size]
        if f.usage == "COMP-3":
            v = unpack_packed(chunk)
            out[f.json_name()] = v if f.frac_d == 0 else float(Decimal(v) / (10 ** f.frac_d))
        else:
            out[f.json_name()] = _dec_display(f, chunk.decode("ascii"))
    return out


def layout(root):
    """Text table of a copybook: name, offset, length, picture. Useful when reading dumps."""
    rows = [f"{'FIELD':<22}{'OFFSET':>7}{'LEN':>5}  PIC / USAGE"]
    def walk(f, depth):
        pic = f"{f.pic or 'GROUP'} {'' if f.usage == 'DISPLAY' else f.usage}".strip()
        rows.append(f"{'  ' * depth + f.name:<22}{f.offset:>7}{f.size * f.occurs:>5}  {pic}")
        for c in f.children:
            walk(c, depth + 1)
    walk(root, 0)
    return "\n".join(rows)


def load(path):
    with open(path, encoding="utf-8") as fh:
        return parse(fh.read())
