"""Day 5 (asset: Parallel Sysplex): two z/OS images working as one.

A Parallel Sysplex is several z/OS systems (LPARs) sharing data through a
Coupling Facility (CF). Banks run this way so one LPAR can fail, or be IPLed
for maintenance, while the others keep serving customers.
  XCF           cross-system coupling: heartbeats, group membership
  CF structures LOCK (IRLM locks for IMS data sharing), LIST (IMS shared message
                queues), CACHE (DB2 group buffer pools)
  Sysplex Distributor   one virtual IP; TCP/IP spreads connections over the
                z/OS Connect servers on every healthy LPAR (WLM weights)
Lab: SYSA and SYSB, CF01 and CF02. Operator commands (python -m zlab sysplex "<cmd>"):
  D XCF,SYSPLEX       D XCF,STR      D WLM
  V XCF,SYSB,OFFLINE  (remove a system: what happens when an LPAR dies)
  IPL SYSB            (lab shortcut: bring it back)
  SETXCF START,REBUILD,STRNAME=name,LOCATION=OTHER   (move a structure to the other CF)
  CF CF01,FAIL / CF CF01,RESTORE   (lab fault injection)
"""
import itertools
import re

from . import state

F = "sysplex.json"
_rr = itertools.count()


def install():
    state.save(F, {
        "name": "ZLABPLEX",
        "systems": {"SYSA": {"status": "ACTIVE", "weight": 50, "zcee": True},
                    "SYSB": {"status": "ACTIVE", "weight": 50, "zcee": True}},
        "cfs": {"CF01": "ACTIVE", "CF02": "ACTIVE"},
        "structures": {"IRLMLOCK1": {"type": "LOCK", "cf": "CF01", "pref": ["CF01", "CF02"], "used_by": "IMS/IRLM data sharing"},
                       "IMSMSGQ01": {"type": "LIST", "cf": "CF02", "pref": ["CF02", "CF01"], "used_by": "IMS shared queues"},
                       "DSNDB0G_GBP0": {"type": "CACHE", "cf": "CF01", "pref": ["CF01", "CF02"], "used_by": "DB2 group buffer pool"}},
    })


def plex():
    p = state.load(F, None)
    if p is None:
        install()
        p = state.load(F, None)
    return p


def route():
    """Sysplex Distributor: pick the LPAR that serves this connection (weighted round robin)."""
    p = plex()
    units = {n: max(1, s["weight"] // 10) for n, s in sorted(p["systems"].items())
             if s["status"] == "ACTIVE" and s.get("zcee")}
    pool = [n for i in range(max(units.values(), default=0)) for n, u in units.items() if u > i]   # interleaved
    if not pool:
        return None
    return pool[next(_rr) % len(pool)]


def command(cmd):
    p = plex()
    c = " ".join(cmd.upper().split())
    out = []
    if c in ("D XCF,SYSPLEX", "D XCF,S", "D XCF"):
        out.append(f"IXC334I  DISPLAY XCF  SYSPLEX {p['name']}:")
        for n, s in sorted(p["systems"].items()):
            out.append(f"  {n:<8} {s['status']:<9} Z/OS CONNECT {'UP' if s.get('zcee') and s['status'] == 'ACTIVE' else 'DOWN'}")
    elif c in ("D XCF,STR", "D XCF,STRUCTURE"):
        out.append("IXC359I  STRUCTURE  TYPE   CF      STATUS")
        for n, st in sorted(p["structures"].items()):
            stat = "ALLOCATED" if st["cf"] else "NOT ALLOCATED - LOST CONNECTIVITY"
            out.append(f"  {n:<14} {st['type']:<6} {st['cf'] or '-':<7} {stat}   ({st['used_by']})")
        out.append("  COUPLING FACILITIES: " + "  ".join(f"{k}={v}" for k, v in sorted(p["cfs"].items())))
    elif c == "D WLM":
        out.append("IWM025I  WLM ROUTING WEIGHTS")
        for n, s in sorted(p["systems"].items()):
            out.append(f"  {n}  WEIGHT {s['weight'] if s['status'] == 'ACTIVE' else 0}")
    elif re.match(r"^V XCF,(\w+),OFFLINE", c):
        sysn = re.match(r"^V XCF,(\w+),OFFLINE", c).group(1)
        if sysn not in p["systems"]:
            return f"IXC302I SYSTEM {sysn} NOT IN SYSPLEX"
        if sum(1 for s in p["systems"].values() if s["status"] == "ACTIVE") == 1 and p["systems"][sysn]["status"] == "ACTIVE":
            return f"IXC370I V XCF,{sysn},OFFLINE REJECTED: LAST ACTIVE SYSTEM"
        p["systems"][sysn]["status"] = "INACTIVE"
        out.append(f"IXC371D CONFIRM REQUEST TO VARY SYSTEM {sysn} OFFLINE. REPLY SYSNAME={sysn} TO CONFIRM (auto-confirmed)")
        out.append(f"IXC105I SYSPLEX PARTITIONING HAS COMPLETED FOR {sysn}")
        out.append("EZD1205I SYSPLEX DISTRIBUTOR: CONNECTIONS NOW ROUTED ONLY TO ACTIVE SYSTEMS")
        state.syslog("IXC105I", f"SYSPLEX PARTITIONING HAS COMPLETED FOR {sysn}")
    elif re.match(r"^IPL (\w+)", c):
        sysn = re.match(r"^IPL (\w+)", c).group(1)
        p["systems"][sysn]["status"] = "ACTIVE"
        out.append(f"IEA371I {sysn} IPL COMPLETE; IXC418I SYSTEM {sysn} IS NOW ACTIVE IN SYSPLEX {p['name']}")
        state.syslog("IXC418I", f"SYSTEM {sysn} IS NOW ACTIVE IN SYSPLEX", sysn)
    elif re.match(r"^CF (\w+),FAIL", c):
        cf = re.match(r"^CF (\w+),FAIL", c).group(1)
        p["cfs"][cf] = "FAILED"
        for n, st in p["structures"].items():
            if st["cf"] == cf:
                st["cf"] = None
                out.append(f"IXC518I SYSTEM SYSA NOT USING COUPLING FACILITY {cf}: STRUCTURE {n} LOST")
        state.syslog("IXC518I", f"COUPLING FACILITY {cf} FAILED")
    elif re.match(r"^CF (\w+),RESTORE", c):
        cf = re.match(r"^CF (\w+),RESTORE", c).group(1)
        p["cfs"][cf] = "ACTIVE"
        out.append(f"IXL158I PATH TO COUPLING FACILITY {cf} IS NOW OPERATIONAL")
    elif c.startswith("SETXCF START,REBUILD"):
        m = re.search(r"STRNAME=([\w*]+)", c)
        names = list(p["structures"]) if not m or m.group(1) == "*" else [m.group(1)]
        for n in names:
            st = p["structures"].get(n)
            if not st:
                out.append(f"IXC367I STRUCTURE {n} NOT FOUND")
                continue
            target = next((cf for cf in st["pref"] if p["cfs"][cf] == "ACTIVE" and cf != st["cf"]), None)
            if target is None and st["cf"] and p["cfs"][st["cf"]] == "ACTIVE":
                out.append(f"IXC367I REBUILD OF {n}: NO OTHER CF AVAILABLE, STAYS IN {st['cf']}")
                continue
            if target is None:
                out.append(f"IXC522I REBUILD FOR STRUCTURE {n} FAILED: NO ACTIVE CF")
                continue
            st["cf"] = target
            out.append(f"IXC367I THE SETXCF START REBUILD REQUEST FOR STRUCTURE {n} WAS ACCEPTED")
            out.append(f"IXC521I REBUILD FOR STRUCTURE {n} HAS BEEN COMPLETED, NOW IN {target}")
    else:
        return f"IEE305I {cmd} COMMAND INVALID IN THE LAB"
    state.save(F, p)
    return "\n".join(out)


def healthy():
    p = plex()
    act = [n for n, s in p["systems"].items() if s["status"] == "ACTIVE"]
    lost = [n for n, st in p["structures"].items() if st["cf"] is None]
    return {"active_systems": act, "lost_structures": lost}
