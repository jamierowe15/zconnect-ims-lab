"""Day 3 (asset: CICS): CICS region CICSA.

CICS is IBM's online transaction server. Programs are defined in the CSD (CICS
system definition) and called with EXEC CICS LINK PROGRAM(x) COMMAREA(area).
z/OS Connect reaches CICS over an IPIC connection and LINKs to the program,
passing the COMMAREA built from the JSON request.

Operators control it with CEMT:
  CEMT I PROG(ACCTUPD)            inquire: ENABLED/DISABLED, use count
  CEMT S PROG(ACCTUPD) DISABLED   stop new LINKs (they fail with PGMIDERR, abend AEI0)
  CEMT S PROG(ACCTUPD) NEWCOPY    load the freshly compiled version
  CEMT I CONN(IMSA)               the DBCTL connection to IMS
  CEMT S CONN(IMSA) RELEASED|ACQUIRED
In this lab the region applies ACCTUPD's decision to IMS (REPL both ACCOUNT
segments + ISRT two TXN segments) and DB2 (audit row) as ONE unit of work,
then publishes an event to MQ. If any part fails, everything is backed out.
"""
import json
import threading
import time
import uuid

from . import db2, ims, mq, programs, state
from . import copybook as cb

CSD = state.REPO / "cics" / "csd.json"
LOCK = threading.Lock()


class CicsError(Exception):
    def __init__(self, abcode, text):
        super().__init__(f"{abcode} {text}")
        self.abcode = abcode


def region():
    r = state.load("cics/CICSA.json", None)
    if r is None:
        raise CicsError("DFHAC2001", "CICS region CICSA not installed: run 'python -m zlab init'")
    return r


def save(r):
    state.save("cics/CICSA.json", r)


def install():
    csd = json.loads(CSD.read_text(encoding="utf-8"))
    r = {"applid": csd["applid"], "status": "ACTIVE",
         "programs": {p: {**v, "status": "ENABLED", "usecount": 0} for p, v in csd["programs"].items()},
         "transactions": csd["transactions"],
         "connections": {c: {**v, "status": "ACQUIRED"} for c, v in csd["connections"].items()}}
    save(r)
    state.syslog("DFHSI1517", f"{r['applid']} CONTROL IS BEING GIVEN TO CICS")


def cemt(cmd):
    r = region()
    c = cmd.upper().split()
    if c[0] != "CEMT" or len(c) < 3:
        raise CicsError("DFHAC2206", "usage: CEMT I|S PROG(name)|CONN(name) [ENABLED|DISABLED|NEWCOPY]")
    action, res = c[1][0], c[2]
    kind, _, name = res.partition("(")
    name = name.rstrip(")")
    out = []
    if kind.startswith("PROG"):
        names = list(r["programs"]) if name in ("", "*") else [name]
        for n in names:
            p = r["programs"].get(n)
            if p is None:
                out.append(f"Prog({n}) NOT FOUND")
                continue
            if action == "S":
                for opt in c[3:]:
                    if opt.startswith("ENA"):
                        p["status"] = "ENABLED"
                    elif opt.startswith("DIS"):
                        p["status"] = "DISABLED"
                    elif opt.startswith("NEW") or opt.startswith("PH"):
                        p["loaded"] = time.strftime("%H:%M:%S")
                        if not programs.is_linked(n):
                            out.append(f"DFHAM4803 NEWCOPY FAILED: {n} NOT IN DFHRPL (compile it)")
            out.append(f"Prog({n:<8}) Len({p.get('length', 0):06d}) {p['language']:<6} Pro Ena "
                       f"Pri {p['status']:<8} Use({p['usecount']:08d})")
    elif kind.startswith("CONN"):
        names = list(r["connections"]) if name in ("", "*") else [name]
        for n in names:
            cn = r["connections"][n]
            if action == "S":
                for opt in c[3:]:
                    if opt.startswith("ACQ"):
                        cn["status"] = "ACQUIRED"
                    elif opt.startswith("REL"):
                        cn["status"] = "RELEASED"
            out.append(f"Conn({n}) Type({cn['type']}) {cn['status']}")
    elif kind.startswith("TRAN"):
        for t, v in r["transactions"].items():
            out.append(f"Tra({t}) Pro({v['program']}) Ena")
    else:
        raise CicsError("DFHAC2206", f"CEMT resource {kind} not supported in the lab")
    save(r)
    state.syslog("DFHAC2500", f"{r['applid']} {cmd.upper()}")
    return "\n".join(out)


def link(program, commarea, user="ZLABUSR"):
    """EXEC CICS LINK PROGRAM(program) COMMAREA(commarea). Returns the COMMAREA back."""
    with LOCK:
        r = region()
        if r["status"] != "ACTIVE":
            raise CicsError("DFHAC2001", f"CICS {r['applid']} IS NOT AVAILABLE")
        p = r["programs"].get(program)
        if p is None or p["status"] != "ENABLED":
            state.syslog("DFHAC2206", f"{r['applid']} TRANSACTION XFER FAILED WITH ABEND AEI0 (PGMIDERR {program})")
            raise CicsError("AEI0", f"PGMIDERR: program {program} is {'not defined' if p is None else p['status']}")
        if not programs.is_linked(program):
            raise CicsError("AEI0", f"PGMIDERR: program {program} not in DFHRPL (not compiled)")
        p["usecount"] += 1
        save(r)
        if program == "ACCTUPD":
            return _transfer(r, commarea, user)
        out = programs.call(program, [commarea])
        if out and out[0].startswith("ABEND="):
            raise CicsError(out[0].split("=")[1], " ".join(out[1:]))
        return out[0]


def _transfer(r, commarea, user):
    if r["connections"]["IMSA"]["status"] != "ACQUIRED":
        raise CicsError("AEY9", "DBCTL connection to IMSA is RELEASED (CEMT S CONN(IMSA) ACQUIRED)")
    imsys = ims.sysstate()
    if imsys["status"] != "ACTIVE" or imsys["databases"]["CUSTDB"]["status"] != "STARTED":
        raise CicsError("AEY9", "IMS database CUSTDB not available")
    xroot = cb.load(state.REPO / "cobol/copybooks/XFERCA.cpy")
    seg = cb.load(state.REPO / "cobol/copybooks/ACCTSEG.cpy")
    ca = cb.from_record(xroot, commarea, strict=False)
    pcb = ims.PCB("ACCTPSB")
    found = {}
    for k in ("xfFromAcct", "xfToAcct"):
        data = pcb.call("GU", f"ACCOUNT(ACCTNO={ca[k]})")
        if pcb.status != "  ":
            ca.update(xfReturnCode=4, xfMessage=f"ACCOUNT {ca[k]} NOT FOUND", xfNewFromBal=0, xfNewToBal=0,
                      xfFromBal=0, xfToBal=0)
            ca["xfAmount"] = ca["xfAmount"] or 0
            _audit(ca, user)
            return cb.to_record(xroot, ca)
        found[k] = cb.from_record(seg, data, strict=False)
    raw = cb.from_record(xroot, commarea, strict=False)
    ca_in = {**raw, "xfFromBal": found["xfFromAcct"]["acctBalance"], "xfFromStatus": found["xfFromAcct"]["acctStatus"],
             "xfToBal": found["xfToAcct"]["acctBalance"], "xfToStatus": found["xfToAcct"]["acctStatus"],
             "xfReturnCode": 0, "xfMessage": "", "xfNewFromBal": 0, "xfNewToBal": 0}
    rec = cb.to_record(xroot, {**ca_in, "xfAmount": ca_in["xfAmount"] if ca_in["xfAmount"] is not None else 0,
                               "xfFromBal": ca_in["xfFromBal"] if ca_in["xfFromBal"] is not None else 0,
                               "xfToBal": ca_in["xfToBal"] if ca_in["xfToBal"] is not None else 0})
    if raw["xfAmount"] is None:   # keep the caller's bad amount so the program sees it, as real CICS would
        rec = rec[:20] + commarea[20:32] + rec[32:]
    out = programs.call("ACCTUPD", [rec])
    if out and out[0].startswith("ABEND="):
        raise CicsError(out[0].split("=")[1], " ".join(out[1:]))
    res = cb.from_record(xroot, out[0], strict=False)
    if res["xfReturnCode"] == 0:
        try:
            for k, nb in (("xfFromAcct", res["xfNewFromBal"]), ("xfToAcct", res["xfNewToBal"])):
                pcb.call("GHU", f"ACCOUNT(ACCTNO={res[k]})")
                a = dict(found[k], acctBalance=nb)
                pcb.call("REPL", data=cb.to_record(seg, a))
                if pcb.status != "  ":
                    raise CicsError("ASRA", f"IMS REPL status {pcb.status}")
            ims.add_txn(pcb, res["xfFromAcct"], -res["xfAmount"], f"XFER TO {res['xfToAcct']}")
            ims.add_txn(pcb, res["xfToAcct"], res["xfAmount"], f"XFER FROM {res['xfFromAcct']}")
            tid = _audit(res, user)
            res["transferId"] = tid
            pcb.commit()      # syncpoint: IMS + DB2 committed together
        except Exception:
            pcb.rollback()
            state.syslog("DFHAC2236", f"{r['applid']} TRANSFER BACKED OUT")
            raise
        try:
            mq.put("BANK.TRANSFER.EVENTS", json.dumps({"event": "TRANSFER", "id": tid, "from": res["xfFromAcct"],
                                                        "to": res["xfToAcct"], "amount": res["xfAmount"]}))
        except mq.MQError as e:
            state.syslog("DFHMQ0001", f"{r['applid']} EVENT NOT PUBLISHED: {e}")
    else:
        _audit(res, user)
    return out[0]


def _audit(ca, user):
    tid = time.strftime("%y%m%d%H%M%S") + uuid.uuid4().hex[:8].upper()
    try:
        db2.execute("INSERT INTO BANK.TRANSFER_AUDIT (TRANSFER_ID, FROM_ACCT, TO_ACCT, AMOUNT, RETURN_CODE, MESSAGE, API_USER) "
                    "VALUES (?,?,?,?,?,?,?)", (tid, ca["xfFromAcct"], ca["xfToAcct"], ca["xfAmount"] or 0,
                                               ca["xfReturnCode"], ca["xfMessage"], user[:8]))
    except db2.SqlError as e:
        raise CicsError("AD2Z", f"DB2 error {e.sqlcode}")
    return tid
