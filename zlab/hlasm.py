"""Day 1 (asset: Assembler): a tiny HLASM assembler + S/390 instruction interpreter.

Systems programmers read Assembler far more than they write it: product exits,
dumps, and the instruction at the failing PSW address are all Assembler. This
interpreter runs a teaching subset so you can step through real-looking code:

  RR  LR AR SR CR LTR BCR BALR (+ BR BER BNER ...)
  RX  L ST A S C LA LH STH AH SH CH IC STC BC BAL CVB CVD BCT (+ B BE BNE BH BL BZ BNZ BM BP ...)
  RS  STM LM SLA SRA SLL SRL
  SI  MVI CLI
  SS  MVC CLC PACK UNPK AP SP ZAP CP
  DC/DS  F H C CLn P PLn X XLn  (and literals =F'1' =P'0' =C'x')
  Macros: SAVE / RETURN (simplified), WTO 'text', WTO label (prints that field), YREGS

Addressing is simplified: labels are absolute addresses (an implicit USING).
D(X,B) forms work with real register contents. Bad packed data raises S0C7,
just like the hardware. Not a real assembler: no object code, no relocation.
"""
import re

MASK32 = 0xFFFFFFFF
EXT = {"B": 15, "BR": 15, "NOP": 0, "NOPR": 0, "BE": 8, "BZ": 8, "BNE": 7, "BNZ": 7, "BH": 2, "BP": 2,
       "BL": 4, "BM": 4, "BNH": 13, "BNP": 13, "BNL": 11, "BNM": 11, "BO": 1, "BNO": 14,
       "BER": 8, "BNER": 7, "BHR": 2, "BLR": 4, "BZR": 8, "BNZR": 7}
RR = {"LR", "AR", "SR", "CR", "LTR", "BCR", "BALR"}
RX = {"L", "ST", "A", "S", "C", "LA", "LH", "STH", "AH", "SH", "CH", "IC", "STC", "BC", "BAL", "CVB", "CVD", "BCT"}
RS = {"STM", "LM", "SLA", "SRA", "SLL", "SRL"}
SI = {"MVI", "CLI"}
SS = {"MVC", "CLC", "PACK", "UNPK", "AP", "SP", "ZAP", "CP"}
EXT_RR = {"BR", "NOPR", "BER", "BNER", "BHR", "BLR", "BZR", "BNZR"}
SIZES = {**{k: 2 for k in RR | EXT_RR}, **{k: 4 for k in RX | RS | SI | (set(EXT) - EXT_RR)}, **{k: 6 for k in SS},
         "WTO": 4, "RETURN": 4}


class Abend(Exception):
    def __init__(self, code, detail=""):
        super().__init__(f"{code} {detail}".strip())
        self.code = code


def split_operands(s):
    out, cur, depth, q = [], "", 0, False
    for ch in s:
        if ch == "'" :
            q = not q
        if not q and ch == "(":
            depth += 1
        if not q and ch == ")":
            depth -= 1
        if ch == "," and depth == 0 and not q:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    if cur:
        out.append(cur)
    return [o.strip() for o in out]


def parse_line(line):
    if not line.strip() or line.startswith("*") or line.startswith(".*"):
        return None
    line = line.rstrip("\n")[:71]
    label = None
    if line[0] != " ":
        label, _, line = line.partition(" ")
    parts = line.strip().split(None, 1)
    if not parts:
        return (label, None, "")
    op = parts[0].upper()
    rest = parts[1] if len(parts) > 1 else ""
    # operands end at the first blank outside quotes
    ops, q = "", False
    for ch in rest:
        if ch == "'":
            q = not q
        if ch == " " and not q:
            break
        ops += ch
    return (label.upper() if label else None, op, ops)


def dc_value(spec):
    """Return (bytes, alignment) for a DC/DS operand like F'10', CL8'ABC', P'-125', XL2'00FF', 3F."""
    m = re.match(r"^(\d*)([FHCPX])(?:L(\d+))?(?:'(.*)')?$", spec, re.S)
    if not m:
        raise ValueError(f"unsupported DC operand {spec}")
    dup = int(m.group(1) or 1)
    t, ln, val = m.group(2), m.group(3), m.group(4)
    ln = int(ln) if ln else None
    if t == "F":
        b = (int(val or 0) & MASK32).to_bytes(4, "big")
        align = 4
    elif t == "H":
        b = (int(val or 0) & 0xFFFF).to_bytes(2, "big")
        align = 2
    elif t == "C":
        text = (val or "").replace("''", "'")
        n = ln or max(len(text), 1)
        b = text.ljust(n)[:n].encode("ascii")
        align = 1
    elif t == "X":
        hx = val or ""
        n = ln or max((len(hx) + 1) // 2, 1)
        b = bytes.fromhex(hx.rjust(n * 2, "0")) if hx else bytes(n)
        align = 1
    else:  # P
        if val is None:
            b = bytes(ln or 1)
        else:
            b = pack_int(int(val), ln)
        align = 1
    return b * dup, align


def pack_int(v, length=None):
    digits = str(abs(v))
    sign = "D" if v < 0 else "C"
    nib = digits + sign
    if len(nib) % 2:
        nib = "0" + nib
    raw = bytes.fromhex(nib)
    if length:
        if len(raw) > length:
            raise Abend("S0CA", "decimal overflow")
        raw = bytes(length - len(raw)) + raw
    return raw


def unpack_packed(b):
    hx = b.hex().upper()
    digits, sign = hx[:-1], hx[-1]
    if not digits.isdigit() or sign not in "ABCDEF":
        raise Abend("S0C7", f"data exception: X'{hx}' is not valid packed decimal")
    v = int(digits or "0")
    return -v if sign in "BD" else v


class Program:
    def __init__(self, source: str):
        self.source = source.splitlines()
        self.symbols = {f"R{i}": i for i in range(16)}
        self.lengths = {}
        self.instr = {}
        self.listing = []
        self.literals = {}
        self.output = []
        self.mem = bytearray(64 * 1024)
        self.entry = 0
        self.assemble()

    # ---------------------------------------------------------- pass 1 + 2
    def assemble(self):
        loc = 0
        stmts = []
        for n, raw in enumerate(self.source, 1):
            p = parse_line(raw)
            if not p:
                continue
            label, op, ops = p
            if op is None:
                continue
            if op == "EQU":
                self.symbols[label] = self.eval(ops, allow_fwd=False)
                continue
            if op in ("CSECT", "START", "USING", "DROP", "LTORG", "PRINT", "TITLE", "EJECT", "SPACE", "AMODE", "RMODE", "YREGS", "SAVE"):
                if label and op in ("CSECT", "START"):
                    self.symbols[label] = loc
                if op == "YREGS":
                    pass
                stmts.append((n, loc, label, op, ops, raw))
                continue
            if op == "END":
                break
            if op in ("DC", "DS"):
                first = split_operands(ops)[0]
                spec = first if op == "DC" else re.sub(r"'.*'", "", first)
                dup = int(re.match(r"^(\d*)", spec).group(1) or 1)
                one, align = dc_value(re.sub(r"^\d+", "", spec))
                data = one * dup
                loc = (loc + align - 1) // align * align
                if label:
                    self.symbols[label] = loc
                    self.lengths[label] = len(one)
                if op == "DC":
                    self.mem[loc:loc + len(data)] = data
                stmts.append((n, loc, label, op, ops, raw))
                loc += len(data)
                continue
            size = SIZES.get(op, 4)
            loc = (loc + 1) // 2 * 2
            if label:
                self.symbols[label] = loc
                self.lengths[label] = size
            stmts.append((n, loc, label, op, ops, raw))
            self.instr[loc] = (op, ops, n)
            loc += size
        # literal pool
        loc = (loc + 7) // 8 * 8
        for _, _, _, op, ops, _ in stmts:
            for lit in re.findall(r"=([0-9]*[FHCPX](?:L\d+)?'[^']*')", ops):
                if lit not in self.literals:
                    data, _ = dc_value(lit)
                    self.mem[loc:loc + len(data)] = data
                    self.literals[lit] = (loc, len(data))
                    loc += len(data)
        self.savearea = (loc + 7) // 8 * 8
        self.end = self.savearea + 72
        for n, l, label, op, ops, raw in stmts:
            self.listing.append(f"{l:06X}  {raw.rstrip()}")
        starts = [a for a in sorted(self.instr)]
        self.entry = starts[0] if starts else 0

    def eval(self, expr, allow_fwd=True):
        expr = expr.strip().upper()
        if expr.startswith("="):
            lit = expr[1:]
            for k, (a, _) in self.literals.items():
                if k.upper() == lit:
                    return a
            raise Abend("S0C4", f"literal {expr} not in pool")
        if expr == "*":
            return 0
        total, sign = 0, 1
        for tok in re.findall(r"[+-]|[A-Z#$@][A-Z0-9#$@_]*|\d+|X'[0-9A-F]+'|C'.'", expr):
            if tok == "+":
                sign = 1
                continue
            if tok == "-":
                sign = -1
                continue
            if tok.isdigit():
                v = int(tok)
            elif tok.startswith("X'"):
                v = int(tok[2:-1], 16)
            elif tok.startswith("C'"):
                v = ord(tok[2])
            elif tok in self.symbols:
                v = self.symbols[tok]
            else:
                raise Abend("ASMA044E", f"undefined symbol {tok}")
            total += sign * v
            sign = 1
        return total

    # ------------------------------------------------------------- runtime
    def reg(self, s):
        return self.eval(s) & 15

    def addr(self, s):
        """Effective address of D(X,B), D(B), D(,B) or a label expression."""
        s = s.strip()
        m = re.match(r"^(.*?)\(([^()]*)\)$", s)
        if m and not s.startswith("="):
            disp = self.eval(m.group(1)) if m.group(1) else 0
            parts = [p.strip() for p in m.group(2).split(",")]
            x = self.eval(parts[0]) if len(parts) == 2 and parts[0] else 0
            b = self.eval(parts[-1]) if parts[-1] else 0
            if len(parts) == 1:
                x, b = 0, self.eval(parts[0])
            return (disp + (self.r[x] if x else 0) + (self.r[b] if b else 0)) & 0xFFFFFF
        return self.eval(s)

    def ss_operand(self, s, default_len_from=None):
        """SS operand: label, label(len), D(L,B). Returns (address, length or None)."""
        s = s.strip()
        if s.startswith("="):
            lit = s[1:].upper()
            for k, (a, ln) in self.literals.items():
                if k.upper() == lit:
                    return a, ln
        m = re.match(r"^([^()]*)\(([^()]*)\)$", s)
        if m:
            inner = [p.strip() for p in m.group(2).split(",")]
            base = m.group(1)
            if len(inner) == 2:   # D(L,B)
                ln = self.eval(inner[0]) if inner[0] else None
                b = self.eval(inner[1])
                return ((self.eval(base) if base else 0) + self.r[b]) & 0xFFFFFF, ln
            if base and re.match(r"^[A-Z#$@]", base.upper()) and base.upper().split("+")[0] in self.symbols and not base.upper() in ("R0",):
                # label(len)
                return self.eval(base), self.eval(inner[0])
            return ((self.eval(base) if base else 0) + self.r[self.eval(inner[0])]) & 0xFFFFFF, None
        name = re.split(r"[+-]", s.upper())[0]
        return self.eval(s), self.lengths.get(name)

    def word(self, a):
        return int.from_bytes(self.mem[a:a + 4], "big")

    def setw(self, a, v):
        self.mem[a:a + 4] = (v & MASK32).to_bytes(4, "big")

    @staticmethod
    def signed(v):
        v &= MASK32
        return v - (1 << 32) if v & 0x80000000 else v

    def arith_cc(self, res):
        if res > 0x7FFFFFFF or res < -0x80000000:
            self.cc = 3
        else:
            self.cc = 0 if res == 0 else (1 if res < 0 else 2)
        return res & MASK32

    def comp_cc(self, a, b):
        self.cc = 0 if a == b else (1 if a < b else 2)

    def run(self, max_steps=200000, parm=""):
        self.r = [0] * 16
        self.r[13] = self.savearea
        self.r[14] = 0xFFFFF0
        self.r[15] = self.entry
        self.r[1] = 0
        self.cc = 0
        pc, steps = self.entry, 0
        while True:
            if pc == 0xFFFFF0:
                break
            if pc not in self.instr:
                raise Abend("S0C1", f"operation exception at {pc:06X}")
            steps += 1
            if steps > max_steps:
                raise Abend("S322", "CPU time exceeded (loop?)")
            op, ops, line = self.instr[pc]
            nxt = pc + SIZES.get(op, 4)
            o = split_operands(ops)
            try:
                pc = self.step(op, o, pc, nxt)
            except Abend as e:
                e.args = (f"{e.args[0]} at offset {pc:06X} (source line {line}: {op} {ops})",)
                raise
        return self.signed(self.r[15])

    def branch(self, mask, target, nxt):
        return target if mask & (8 >> self.cc) else nxt

    def step(self, op, o, pc, nxt):
        r = self.r
        if op in EXT:
            mask = EXT[op]
            if op in EXT_RR:
                tgt = r[self.reg(o[0])]
            else:
                tgt = self.addr(o[0])
            return self.branch(mask, tgt, nxt)
        if op == "BCR":
            return self.branch(self.eval(o[0]), r[self.reg(o[1])], nxt) if self.reg(o[1]) else nxt
        if op == "BC":
            return self.branch(self.eval(o[0]), self.addr(o[1]), nxt)
        if op == "BALR":
            r[self.reg(o[0])] = nxt
            return r[self.reg(o[1])] if self.reg(o[1]) else nxt
        if op == "BAL":
            r[self.reg(o[0])] = nxt
            return self.addr(o[1])
        if op == "BCT":
            i = self.reg(o[0])
            r[i] = (r[i] - 1) & MASK32
            return self.addr(o[1]) if r[i] else nxt
        if op == "WTO":
            arg = ",".join(o)
            if arg.startswith("'"):
                text = arg.strip("'").replace("''", "'")
            else:
                a, ln = self.ss_operand(arg)
                text = self.mem[a:a + (ln or 1)].decode("ascii", "replace")
            self.output.append(text)
            return nxt
        if op == "RETURN":
            m = re.search(r"RC=\(?(\w+)\)?", ",".join(o))
            if m:
                rc = m.group(1)
                r[15] = r[self.reg(rc)] if rc.upper().startswith("R") and rc[1:].isdigit() else int(rc)
            return 0xFFFFF0
        if op in RR:
            a, b = self.reg(o[0]), self.reg(o[1])
            if op == "LR":
                r[a] = r[b]
            elif op == "AR":
                r[a] = self.arith_cc(self.signed(r[a]) + self.signed(r[b]))
            elif op == "SR":
                r[a] = self.arith_cc(self.signed(r[a]) - self.signed(r[b]))
            elif op == "CR":
                self.comp_cc(self.signed(r[a]), self.signed(r[b]))
            elif op == "LTR":
                r[a] = r[b]
                self.arith_cc(self.signed(r[a]))
            return nxt
        if op in RX:
            a = self.reg(o[0])
            ea = self.addr(o[1])
            if op == "LA":
                r[a] = ea & 0xFFFFFF
            elif op == "L":
                self._align(ea, 4)
                r[a] = self.word(ea)
            elif op == "ST":
                self._align(ea, 4)
                self.setw(ea, r[a])
            elif op in ("A", "S", "C"):
                v = self.signed(self.word(ea))
                if op == "A":
                    r[a] = self.arith_cc(self.signed(r[a]) + v)
                elif op == "S":
                    r[a] = self.arith_cc(self.signed(r[a]) - v)
                else:
                    self.comp_cc(self.signed(r[a]), v)
            elif op in ("LH", "AH", "SH", "CH"):
                h = int.from_bytes(self.mem[ea:ea + 2], "big", signed=True)
                if op == "LH":
                    r[a] = h & MASK32
                elif op == "AH":
                    r[a] = self.arith_cc(self.signed(r[a]) + h)
                elif op == "SH":
                    r[a] = self.arith_cc(self.signed(r[a]) - h)
                else:
                    self.comp_cc(self.signed(r[a]), h)
            elif op == "STH":
                self.mem[ea:ea + 2] = (r[a] & 0xFFFF).to_bytes(2, "big")
            elif op == "IC":
                r[a] = (r[a] & 0xFFFFFF00) | self.mem[ea]
            elif op == "STC":
                self.mem[ea] = r[a] & 0xFF
            elif op == "CVB":
                v = unpack_packed(bytes(self.mem[ea:ea + 8]))
                r[a] = v & MASK32
            elif op == "CVD":
                self.mem[ea:ea + 8] = pack_int(self.signed(r[a]), 8)
            return nxt
        if op in RS:
            a = self.reg(o[0])
            if op in ("STM", "LM"):
                b = self.reg(o[1])
                ea = self.addr(o[2])
                i, k = a, 0
                while True:
                    if op == "STM":
                        self.setw(ea + 4 * k, r[i])
                    else:
                        r[i] = self.word(ea + 4 * k)
                    if i == b:
                        break
                    i, k = (i + 1) % 16, k + 1
            else:
                n = self.addr(o[1]) & 63
                v = r[a]
                if op == "SLL":
                    r[a] = (v << n) & MASK32
                elif op == "SRL":
                    r[a] = v >> n
                elif op == "SLA":
                    r[a] = self.arith_cc(self.signed(v) << n)
                else:
                    r[a] = self.arith_cc(self.signed(v) >> n)
            return nxt
        if op in SI:
            ea = self.addr(o[0])
            imm = self.eval(o[1])
            if op == "MVI":
                self.mem[ea] = imm & 0xFF
            else:
                self.comp_cc(self.mem[ea], imm & 0xFF)
            return nxt
        if op in SS:
            a1, l1 = self.ss_operand(o[0])
            a2, l2 = self.ss_operand(o[1])
            if op in ("MVC", "CLC"):
                n = l1 or 1
                if op == "MVC":
                    for i in range(n):     # byte by byte, left to right, like the hardware
                        self.mem[a1 + i] = self.mem[a2 + i]
                else:
                    x, y = bytes(self.mem[a1:a1 + n]), bytes(self.mem[a2:a2 + n])
                    self.comp_cc(x, y)
                return nxt
            l1, l2 = l1 or 1, l2 or 1
            if op == "PACK":
                zoned = bytes(self.mem[a2:a2 + l2])
                digits = "".join(f"{b & 0x0F:X}" for b in zoned)
                sign = f"{zoned[-1] >> 4:X}"
                nib = (digits + sign).rjust(l1 * 2, "0")[-l1 * 2:]
                self.mem[a1:a1 + l1] = bytes.fromhex(nib)
                return nxt
            if op == "UNPK":
                v = unpack_packed(bytes(self.mem[a2:a2 + l2]))
                s = str(abs(v)).rjust(l1, "0")[-l1:]
                out = bytearray(s.encode("ascii"))
                self.mem[a1:a1 + l1] = out
                return nxt
            v2 = unpack_packed(bytes(self.mem[a2:a2 + l2]))
            if op == "ZAP":
                res = v2
            else:
                v1 = unpack_packed(bytes(self.mem[a1:a1 + l1]))
                if op == "CP":
                    self.comp_cc(v1, v2)
                    return nxt
                res = v1 + v2 if op == "AP" else v1 - v2
            try:
                self.mem[a1:a1 + l1] = pack_int(res, l1)
            except Abend:
                self.cc = 3
                return nxt
            self.cc = 0 if res == 0 else (1 if res < 0 else 2)
            return nxt
        raise Abend("S0C1", f"instruction {op} not supported by this lab interpreter")

    def _align(self, ea, n):
        if ea % n:
            # Real hardware since ESA allows unaligned L/ST; we warn instead of abending.
            pass

    def regs_dump(self):
        rows = []
        for i in range(0, 16, 4):
            rows.append("  ".join(f"R{j:<2}={self.r[j]:08X}" for j in range(i, i + 4)))
        return "\n".join(rows)


def run_source(source: str):
    """Assemble and run. Returns (rc, output_lines, program)."""
    prog = Program(source)
    rc = prog.run()
    return rc, prog.output, prog
