"""Day 6: SMF, the System Management Facilities record of everything that ran.

Every performance answer starts with SMF data:
  type 30   job and step accounting (elapsed, CPU, return code)   - written by the lab's JES
  type 123  z/OS Connect request records (response time, back end, user)
  70-79     RMF (CPU, workload activity)    110 CICS    116 MQ    120 Liberty
Only the types listed in SMFPRMxx SYS(TYPE(...)) are written. Lose 123 from that
list and you have no API performance data at all.
Here each type is a JSON-lines file in .zos/smf/.
  python -m zlab smf list         python -m zlab smf dump 123 [-n 5]
"""
import json
import threading
import time

from . import state

_LOCK = threading.Lock()


def recording(rtype):
    try:
        from . import zos
        types = zos.smf_types()
    except ImportError:
        types = None
    return types is None or rtype in types


def write(rtype, rec):
    if not recording(rtype):
        return False
    rec = {"type": rtype, "ts": time.time(), **rec}
    with _LOCK:
        with open(state.sub("smf") / f"SMF{rtype:03d}.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec) + "\n")
    return True


def read(rtype, since=0.0):
    f = state.sub("smf") / f"SMF{rtype:03d}.jsonl"
    if not f.exists():
        return []
    out = []
    for line in f.read_text(encoding="utf-8").splitlines():
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue
        if r["ts"] >= since:
            out.append(r)
    return out


def summary():
    rows = [f"{'TYPE':<6}{'RECORDS':>9}  LAST"]
    for f in sorted(state.sub("smf").glob("SMF*.jsonl")):
        recs = f.read_text(encoding="utf-8").splitlines()
        last = json.loads(recs[-1])["ts"] if recs else 0
        rows.append(f"{f.stem[3:]:<6}{len(recs):>9}  {time.strftime('%H:%M:%S', time.localtime(last)) if last else '-'}")
    return "\n".join(rows) if len(rows) > 1 else "no SMF records yet"
