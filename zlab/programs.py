"""Runs the lab's COBOL programs, or their Python twins when GnuCOBOL is missing.

On your Windows PC you may not have GnuCOBOL (cobc). So that the lab still runs
end to end, each COBOL program has a Python *twin* here with the same logic and
the same copybook layouts. CI on GitHub compiles and runs the real COBOL and
checks that both give identical output (tests/test_day2.py), so the twins can't
quietly drift from the COBOL.
"""
import os
import subprocess
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from . import copybook as cb
from . import state

CPY = state.REPO / "cobol" / "copybooks"


def _cpy(name):
    return cb.load(CPY / f"{name}.cpy")


def _num_ok(f_root, rec, field):
    try:
        return cb.from_record(f_root, rec).get(field) is not None
    except Exception:
        return False


def twin_acctinq(lines):
    status = (lines[0] if lines else "").ljust(2)[:2]
    req = cb.from_record(_cpy("INQREQ"), lines[1] if len(lines) > 1 else "", strict=False)
    seg_root = _cpy("ACCTSEG")
    rsp_root = _cpy("INQRSP")
    segrec = (lines[2] if len(lines) > 2 else "").ljust(40)
    rsp = {"rspAcctNo": req["inqAcctNo"], "rspBalance": 0, "rspMessage": "", "rspAcctType": "", "rspStatus": ""}
    if status == "GE":
        rsp.update(rspReturnCode=4, rspMessage="ACCOUNT NOT FOUND")
    elif status.strip():
        rsp.update(rspReturnCode=12, rspMessage=f"IMS STATUS CODE {status}")
    else:
        seg = cb.from_record(seg_root, segrec, strict=False)
        if seg["acctBalance"] is None:
            return ["ABEND=S0C7", f"ACCTINQ BALANCE NOT NUMERIC FOR {seg['acctNo']}"]
        rsp.update(rspAcctType=seg["acctType"], rspBalance=seg["acctBalance"], rspStatus=seg["acctStatus"])
        if seg["acctStatus"] == "C":
            rsp.update(rspReturnCode=8, rspMessage="ACCOUNT IS CLOSED")
        else:
            rsp.update(rspReturnCode=0, rspMessage="OK")
    return [cb.to_record(rsp_root, rsp)]


def twin_acctupd(lines):
    root = _cpy("XFERCA")
    rec = (lines[0] if lines else "").ljust(root.size)
    ca = cb.from_record(root, rec, strict=False)
    ca.update(xfMessage="", xfNewFromBal=0, xfNewToBal=0)
    amt, fb, tb = ca["xfAmount"], ca["xfFromBal"], ca["xfToBal"]
    if amt is None:
        ca.update(xfReturnCode=12, xfMessage="INVALID AMOUNT", xfAmount=0)
    elif amt <= 0:
        ca.update(xfReturnCode=12, xfMessage="AMOUNT MUST BE POSITIVE")
    elif ca["xfFromAcct"] == ca["xfToAcct"]:
        ca.update(xfReturnCode=12, xfMessage="FROM AND TO ACCOUNTS ARE THE SAME")
    elif ca["xfFromStatus"] != "A" or ca["xfToStatus"] != "A":
        ca.update(xfReturnCode=8, xfMessage="ACCOUNT NOT ACTIVE")
    elif fb is None or tb is None:
        return ["ABEND=ASRA", "ACCTUPD BALANCE NOT NUMERIC"]
    elif fb < amt:
        ca.update(xfReturnCode=8, xfMessage="INSUFFICIENT FUNDS")
    else:
        d = lambda v: Decimal(str(v))
        ca.update(xfReturnCode=0, xfMessage="TRANSFER COMPLETE",
                  xfNewFromBal=float(d(fb) - d(amt)), xfNewToBal=float(d(tb) + d(amt)))
    if ca["xfAmount"] is None:
        ca["xfAmount"] = 0
    for k in ("xfFromBal", "xfToBal"):
        if ca[k] is None:
            ca[k] = 0
    return [cb.to_record(root, ca)]


def twin_intcalc(env, parm):
    seg_root, out_root = _cpy("ACCTSEG"), _cpy("INTOUT")
    rate = int(parm[:4]) if parm[:4].isdigit() else 150
    inp = env.get("DD_INFILE")
    outp = env.get("DD_OUTFILE")
    if not inp or not Path(inp).exists():
        return ["INTCALC OPEN INFILE FAILED FS=35"], 12
    read = paid = skipped = 0
    total = Decimal(0)
    outs = []
    for line in Path(inp).read_text(encoding="utf-8").splitlines():
        read += 1
        seg = cb.from_record(seg_root, line.ljust(40), strict=False)
        if seg["acctBalance"] is None:
            Path(outp).write_text("".join(o + "\n" for o in outs), encoding="utf-8")
            return ["ABEND=S0C7", f"INTCALC BAD BALANCE IN RECORD {read:07d} ACCT {seg['acctNo']}"], 0
        bal = Decimal(str(seg["acctBalance"]))
        if seg["acctType"] == "SAV" and seg["acctStatus"] == "A" and bal > 0:
            intr = (bal * rate / 10000 / 12).quantize(Decimal("0.000001"), ROUND_HALF_UP).quantize(Decimal("0.01"), ROUND_HALF_UP)
            outs.append(cb.to_record(out_root, {"intAcctNo": seg["acctNo"], "intOldBal": bal,
                                                "intInterest": intr, "intNewBal": bal + intr}))
            total += intr
            paid += 1
        else:
            skipped += 1
    Path(outp).write_text("".join(o + "\n" for o in outs), encoding="utf-8")
    tot = f"{total:.2f}".rjust(14)
    lines = [f"INTCALC RATE (BASIS PTS) : {rate:04d}", f"INTCALC RECORDS READ     : {read:07d}",
             f"INTCALC ACCOUNTS PAID    : {paid:07d}", f"INTCALC ACCOUNTS SKIPPED : {skipped:07d}",
             f"INTCALC TOTAL INTEREST   : {tot}"]
    return lines, (4 if paid == 0 else 0)


TWINS = {"ACCTINQ": twin_acctinq, "ACCTUPD": twin_acctupd, "INTCALC": twin_intcalc}


def run_twin_batch(pgm, env, parm):
    if pgm == "INTCALC":
        return twin_intcalc(env, parm)
    raise RuntimeError(f"{pgm} has no batch twin")


def exe_path(pgm):
    lib = state.sub("loadlib")
    return lib / (pgm + (".exe" if os.name == "nt" else ""))


def is_linked(pgm):
    return exe_path(pgm).exists() or (state.sub("loadlib") / f"{pgm}.twin").exists()


def call(pgm, stdin_lines):
    """Run an online program (IMS MPP or CICS) with stdin records; return stdout records."""
    exe = exe_path(pgm)
    if exe.exists():
        p = subprocess.run([str(exe)], input="\n".join(stdin_lines) + "\n", capture_output=True, text=True, timeout=30)
        return [l for l in p.stdout.splitlines()]
    if (state.sub("loadlib") / f"{pgm}.twin").exists():
        return TWINS[pgm](stdin_lines)
    return ["ABEND=S806", f"{pgm} NOT FOUND IN LOAD LIBRARY"]
