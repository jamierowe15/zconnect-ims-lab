"""Day 5 (asset: MQ): IBM MQ queue manager QM01.

MQ moves messages between programs reliably: a message PUT under syncpoint is
not visible until COMMIT; a GET under syncpoint that is BACKED OUT goes back on
the queue with its backout count + 1. When the count passes BOTHRESH the
message is moved to the backout queue (BOQNAME) so one "poison" message cannot
block the queue forever. Messages that cannot be delivered go to the dead
letter queue (DLQ).

MQSC commands supported (python -m zlab mq "<command>"):
  DEFINE QLOCAL(name) MAXDEPTH(n) BOQNAME(q) BOTHRESH(n) [REPLACE]
  ALTER QLOCAL(name) PUT(ENABLED|DISABLED) GET(ENABLED|DISABLED) MAXDEPTH(n)
  DISPLAY QLOCAL(name|*) [CURDEPTH]      DISPLAY QMGR
  CLEAR QLOCAL(name)                     DELETE QLOCAL(name)
Reason codes: 2053 MQRC_Q_FULL  2051 MQRC_PUT_INHIBITED  2016 MQRC_GET_INHIBITED
              2033 MQRC_NO_MSG_AVAILABLE  2085 MQRC_UNKNOWN_OBJECT_NAME
"""
import re
import time
import uuid

from . import state

QM = "mq/QM01.json"


class MQError(Exception):
    def __init__(self, reason, text):
        super().__init__(f"MQRC {reason} {text}")
        self.reason = reason


def _qm():
    return state.load(QM, None) or {"name": "QM01", "status": "RUNNING", "dlq": "SYSTEM.DEAD.LETTER.QUEUE",
                                    "queues": {}, "uncommitted": []}


def _save(q):
    state.save(QM, q)


def _q(qm, name):
    q = qm["queues"].get(name.upper())
    if q is None:
        raise MQError(2085, f"MQRC_UNKNOWN_OBJECT_NAME {name}")
    return q


def define(name, maxdepth=5000, boqname="", bothresh=0, replace=False):
    qm = _qm()
    name = name.upper()
    if name in qm["queues"] and not replace:
        raise MQError(4001, f"AMQ8150E IBM MQ object {name} already exists")
    old = qm["queues"].get(name, {}).get("msgs", [])
    qm["queues"][name] = {"maxdepth": int(maxdepth), "boqname": boqname.upper(), "bothresh": int(bothresh),
                          "put": "ENABLED", "get": "ENABLED", "msgs": old, "enq": 0, "deq": 0}
    _save(qm)


def install():
    qm = {"name": "QM01", "status": "RUNNING", "dlq": "SYSTEM.DEAD.LETTER.QUEUE", "queues": {}, "uncommitted": []}
    _save(qm)
    define("SYSTEM.DEAD.LETTER.QUEUE", 10000)
    define("BANK.TRANSFER.EVENTS.BOQ", 1000)
    define("BANK.TRANSFER.EVENTS", 50, "BANK.TRANSFER.EVENTS.BOQ", 3)
    state.syslog("CSQY022I", "QM01 QUEUE MANAGER INITIALIZATION COMPLETE")


def put(name, body, syncpoint=False):
    qm = _qm()
    if qm["status"] != "RUNNING":
        raise MQError(2059, "MQRC_Q_MGR_NOT_AVAILABLE")
    q = _q(qm, name)
    if q["put"] != "ENABLED":
        raise MQError(2051, f"MQRC_PUT_INHIBITED {name}")
    if len(q["msgs"]) >= q["maxdepth"]:
        state.syslog("CSQX548E", f"QM01 MESSAGE FOR {name} NOT DELIVERED: MQRC_Q_FULL (2053)")
        raise MQError(2053, f"MQRC_Q_FULL {name} depth {len(q['msgs'])}")
    msg = {"id": uuid.uuid4().hex[:24], "body": body, "backout": 0, "ts": time.time(), "committed": not syncpoint}
    q["msgs"].append(msg)
    q["enq"] += 1
    if syncpoint:
        qm["uncommitted"].append(["PUT", name.upper(), msg["id"]])
    _save(qm)
    return msg["id"]


def get(name, syncpoint=False):
    qm = _qm()
    q = _q(qm, name)
    if q["get"] != "ENABLED":
        raise MQError(2016, f"MQRC_GET_INHIBITED {name}")
    for i, m in enumerate(q["msgs"]):
        if m["committed"] and not m.get("locked"):
            if syncpoint:
                m["locked"] = True
                qm["uncommitted"].append(["GET", name.upper(), m["id"]])
            else:
                q["msgs"].pop(i)
                q["deq"] += 1
            _save(qm)
            return m
    raise MQError(2033, "MQRC_NO_MSG_AVAILABLE")


def commit():
    qm = _qm()
    for op, name, mid in qm["uncommitted"]:
        q = qm["queues"][name]
        for m in list(q["msgs"]):
            if m["id"] == mid:
                if op == "PUT":
                    m["committed"] = True
                else:
                    q["msgs"].remove(m)
                    q["deq"] += 1
    qm["uncommitted"] = []
    _save(qm)


def backout():
    """Undo the unit of work. GETs go back with backout count +1; poison messages move to the BOQ."""
    qm = _qm()
    for op, name, mid in qm["uncommitted"]:
        q = qm["queues"][name]
        for m in list(q["msgs"]):
            if m["id"] != mid:
                continue
            if op == "PUT":
                q["msgs"].remove(m)
                q["enq"] -= 1
            else:
                m.pop("locked", None)
                m["backout"] += 1
                if q["bothresh"] and m["backout"] >= q["bothresh"]:
                    q["msgs"].remove(m)
                    target = q["boqname"] or qm["dlq"]
                    qm["queues"][target]["msgs"].append(m)
                    state.syslog("CSQM999W", f"QM01 MESSAGE {mid} MOVED FROM {name} TO {target} (BACKOUT COUNT {m['backout']})")
    qm["uncommitted"] = []
    _save(qm)


def depth(name):
    return len(_q(_qm(), name)["msgs"])


def mqsc(cmd):
    c = cmd.strip().upper()
    kw = dict(re.findall(r"([A-Z]+)\(([^)]*)\)", c))
    qm = _qm()
    if c.startswith("DEFINE QLOCAL") or c.startswith("DEF QL"):
        define(kw.get("QLOCAL", kw.get("QL")), kw.get("MAXDEPTH", 5000), kw.get("BOQNAME", ""), kw.get("BOTHRESH", 0),
               replace="REPLACE" in c)
        return f"AMQ8006I IBM MQ queue created: {kw.get('QLOCAL', kw.get('QL'))}"
    if c.startswith("ALTER QLOCAL") or c.startswith("ALTER QL"):
        name = kw.get("QLOCAL", kw.get("QL"))
        q = _q(qm, name)
        for k in ("PUT", "GET"):
            if k in kw:
                q[k.lower()] = kw[k]
        if "MAXDEPTH" in kw:
            q["maxdepth"] = int(kw["MAXDEPTH"])
        _save(qm)
        return f"AMQ8008I IBM MQ queue changed: {name}"
    if c.startswith("CLEAR QLOCAL") or c.startswith("CLEAR QL"):
        name = kw.get("QLOCAL", kw.get("QL"))
        q = _q(qm, name)
        n = len(q["msgs"])
        q["msgs"] = []
        _save(qm)
        return f"AMQ8022I IBM MQ queue cleared: {name} ({n} messages)"
    if c.startswith("DELETE QLOCAL"):
        qm["queues"].pop(kw["QLOCAL"], None)
        _save(qm)
        return f"AMQ8007I IBM MQ queue deleted: {kw['QLOCAL']}"
    if c.startswith("DISPLAY QMGR") or c.startswith("DIS QMGR"):
        return f"QMNAME({qm['name']}) STATUS({qm['status']}) DEADQ({qm['dlq']})"
    if c.startswith("DISPLAY QLOCAL") or c.startswith("DIS QL"):
        pat = kw.get("QLOCAL", kw.get("QL", "*"))
        out = []
        for n, q in sorted(qm["queues"].items()):
            if pat == "*" or n == pat or (pat.endswith("*") and n.startswith(pat[:-1])):
                out.append(f"QUEUE({n}) CURDEPTH({len(q['msgs'])}) MAXDEPTH({q['maxdepth']}) PUT({q['put']}) "
                           f"GET({q['get']}) BOQNAME({q['boqname']}) BOTHRESH({q['bothresh']})")
        return "\n".join(out) or f"AMQ8147E IBM MQ object {pat} not found"
    if c.startswith("STOP QMGR"):
        qm["status"] = "STOPPED"
        _save(qm)
        return "AMQ8146I IBM MQ queue manager stopping"
    if c.startswith("START QMGR"):
        qm["status"] = "RUNNING"
        _save(qm)
        return "AMQ8024I IBM MQ queue manager started"
    raise MQError(3008, f"AMQ8405E Syntax error detected at or near end of command: {cmd}")


def consume(name="BANK.TRANSFER.EVENTS", max_msgs=100, fail_on=""):
    """A sample consumer: GET under syncpoint, 'process', COMMIT. A body containing fail_on is backed out."""
    done = 0
    log = []
    while done < max_msgs:
        try:
            m = get(name, syncpoint=True)
        except MQError as e:
            if e.reason == 2033:
                break
            raise
        if fail_on and fail_on in m["body"]:
            backout()
            log.append(f"BACKED OUT {m['id']} (backout count now {m['backout'] + 1})")
            continue
        commit()
        done += 1
        log.append(f"PROCESSED {m['id']} {m['body'][:60]}")
    return log
