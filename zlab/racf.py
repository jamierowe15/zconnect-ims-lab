"""Day 1: RACF, the z/OS security manager.

RACF answers one question: may this user do this to this resource?
  * USERS and GROUPS          ADDUSER, ADDGROUP, CONNECT, ALTUSER
  * DATASET profiles          ADDSD 'BANK.**' UACC(NONE)      (generic: * one qualifier, ** any)
  * general resource CLASSES  RDEFINE EJBROLE ... / FACILITY / STARTED / SERVER
  * PERMIT                    grants an access level: NONE < READ < UPDATE < CONTROL < ALTER
  * SETROPTS RACLIST(cls) REFRESH   general resource classes are cached in memory;
                              a PERMIT does nothing until the cache is refreshed.
                              (Forgetting this is a classic on-call "but I already fixed it!")

z/OS Connect asks RACF (through SAF) two things for every API call:
authenticate (is the password right?) and authorize (does the user have READ on the
EJBROLE profile for the role, e.g. <prefix>.zos.connect.access.roles.zosConnectAccess?).
"""
import fnmatch
import hashlib
import re
import secrets
from . import state

LEVELS = ["NONE", "EXECUTE", "READ", "UPDATE", "CONTROL", "ALTER"]
DB = "racf.json"


class RacfError(Exception):
    pass


def _db():
    return state.load(DB, {"users": {}, "groups": {"SYS1": {"members": []}},
                           "dataset": {}, "general": {}, "raclist": {}, "raclisted_classes": []})


def _save(db):
    state.save(DB, db)


def _hash(pw, salt):
    return hashlib.sha256((salt + pw.upper()).encode()).hexdigest()


def parse(cmd: str):
    """Split a RACF command into verb, positional operands and KEYWORD(value) pairs."""
    cmd = cmd.strip()
    verb, _, rest = cmd.partition(" ")
    kw, pos = {}, []
    pattern = re.compile(r"([A-Z]+)\(((?:[^()]|\([^()]*\))*)\)|'([^']*)'|(\S+)", re.I)
    for m in pattern.finditer(rest):
        if m.group(1):
            kw[m.group(1).upper()] = m.group(2).strip().strip("'")
        elif m.group(3) is not None:
            pos.append(m.group(3))
        else:
            pos.append(m.group(4))
    return verb.upper(), pos, kw


def _match_profile(profiles: dict, resource: str):
    """Most specific generic profile wins (fewest wildcards, then longest)."""
    best = None
    for name in profiles:
        pat = name.replace("**", "\0").replace("*", "[!.]*").replace("\0", "*")
        if name == resource or fnmatch.fnmatchcase(resource, pat):
            score = (name.count("*") == 0, -name.count("*"), len(name))
            if best is None or score > best[0]:
                best = (score, name)
    return best[1] if best else None


def _effective(db, cls, name):
    """General resources are checked against the RACLISTed (cached) copy."""
    if cls == "DATASET":
        return db["dataset"].get(name)
    if cls in db["raclisted_classes"]:
        return db["raclist"].get(cls, {}).get(name)
    return db["general"].get(cls, {}).get(name)


def check_access(user, cls, resource, level="READ", log=True) -> bool:
    db = _db()
    user, cls, level = user.upper(), cls.upper(), level.upper()
    u = db["users"].get(user)
    if not u or u.get("revoked"):
        if log:
            state.syslog("ICH408I", f"USER({user}) LOGON/JOB INITIATION - REVOKED OR UNDEFINED")
        return False
    if cls == "DATASET":
        resource = resource.upper()
        profiles = db["dataset"]
    else:
        profiles = (db["raclist"].get(cls, {}) if cls in db["raclisted_classes"] else db["general"].get(cls, {}))
    pname = _match_profile(profiles, resource)
    if pname is None:
        if log:
            state.syslog("ICH408I", f"USER({user}) {cls} {resource} NO PROFILE PROTECTING RESOURCE - ACCESS DENIED")
        return False
    prof = profiles[pname]
    want = LEVELS.index(level)
    acl = prof.get("acl", {})
    # RACF order: a user's own entry wins; else the highest of the user's groups; else UACC.
    if user in acl:
        have = LEVELS.index(acl[user])
    else:
        grp = [LEVELS.index(acl[g]) for g in u.get("groups", []) if g in acl]
        have = max(grp) if grp else LEVELS.index(prof.get("uacc", "NONE"))
    if have >= want:
        return True
    if log:
        state.syslog("ICH408I", f"USER({user}) INSUFFICIENT ACCESS AUTHORITY {resource} CL({cls}) "
                                f"FROM {pname} ACCESS INTENT({level}) ACCESS ALLOWED({LEVELS[have]})")
    return False


def authenticate(user, password) -> bool:
    u = _db()["users"].get(user.upper())
    if not u or u.get("revoked"):
        return False
    ok = u["pw"] == _hash(password, u["salt"])
    if not ok:
        state.syslog("ICH408I", f"USER({user.upper()}) LOGON - INVALID PASSWORD ENTERED")
    return ok


def run(cmd: str) -> str:
    """Execute one RACF command and return its output text."""
    verb, pos, kw = parse(cmd)
    db = _db()
    out = ""
    if verb in ("ADDUSER", "AU"):
        uid = pos[0].upper()
        if uid in db["users"]:
            raise RacfError(f"IRR52130I USER {uid} ALREADY DEFINED")
        salt = secrets.token_hex(4)
        grp = kw.get("DFLTGRP", "SYS1").upper()
        db["users"][uid] = {"name": kw.get("NAME", uid), "groups": [grp], "dflt": grp,
                            "salt": salt, "pw": _hash(kw.get("PASSWORD", "CHANGEME"), salt),
                            "revoked": False, "special": "SPECIAL" in [p.upper() for p in pos[1:]]}
        db["groups"].setdefault(grp, {"members": []})["members"].append(uid)
        out = f"USER {uid} DEFINED"
    elif verb in ("ALTUSER", "ALU"):
        uid = pos[0].upper()
        u = db["users"][uid]
        flags = [p.upper() for p in pos[1:]]
        if "PASSWORD" in kw:
            u["pw"] = _hash(kw["PASSWORD"], u["salt"])
        if "REVOKE" in flags:
            u["revoked"] = True
        if "RESUME" in flags:
            u["revoked"] = False
        out = f"USER {uid} ALTERED"
    elif verb in ("DELUSER", "DU"):
        db["users"].pop(pos[0].upper(), None)
        out = f"USER {pos[0].upper()} DELETED"
    elif verb in ("ADDGROUP", "AG"):
        db["groups"].setdefault(pos[0].upper(), {"members": []})
        out = f"GROUP {pos[0].upper()} DEFINED"
    elif verb in ("CONNECT", "CO"):
        uid, grp = pos[0].upper(), kw["GROUP"].upper()
        db["groups"].setdefault(grp, {"members": []})
        if uid not in db["groups"][grp]["members"]:
            db["groups"][grp]["members"].append(uid)
        if grp not in db["users"][uid]["groups"]:
            db["users"][uid]["groups"].append(grp)
        out = f"USER {uid} CONNECTED TO GROUP {grp}"
    elif verb in ("ADDSD", "AD"):
        name = pos[0].upper()
        db["dataset"][name] = {"uacc": kw.get("UACC", "NONE").upper(), "acl": {}}
        out = f"DATASET PROFILE {name} DEFINED"
    elif verb in ("RDEFINE", "RDEF"):
        cls, name = pos[0].upper(), pos[1]          # RDEFINE class profile-name UACC(...)
        db["general"].setdefault(cls, {})[name] = {"uacc": kw.get("UACC", "NONE").upper(), "acl": {}}
        out = f"{cls} PROFILE {name} DEFINED"
    elif verb in ("PERMIT", "PE"):
        name = pos[0]
        cls = kw.get("CLASS", "DATASET").upper()
        ids = kw["ID"].upper().split()
        level = kw.get("ACCESS", "READ").upper()
        store = db["dataset"] if cls == "DATASET" else db["general"].get(cls, {})
        key = name.upper() if cls == "DATASET" else name
        if key not in store:
            raise RacfError(f"ICH06004I {name} NOT DEFINED TO RACF")
        for i in ids:
            if "DELETE" in [p.upper() for p in pos[1:]]:
                store[key]["acl"].pop(i, None)
            else:
                store[key]["acl"][i] = level
        out = f"PERMIT {name} CLASS({cls}) ID({' '.join(ids)}) ACCESS({level}) COMPLETE"
        if cls != "DATASET" and cls in db["raclisted_classes"]:
            out += f"\nICH14063I SETROPTS RACLIST({cls}) REFRESH needed before this takes effect"
    elif verb == "RDELETE" or verb == "RDEL":
        cls, name = pos[0].upper(), pos[1]
        db["general"].get(cls, {}).pop(name, None)
        out = f"{cls} PROFILE {name} DELETED"
    elif verb == "SETROPTS" or verb == "SETR":
        cls_list = kw.get("RACLIST", "").upper().split()
        for cls in cls_list:
            if cls not in db["raclisted_classes"]:
                db["raclisted_classes"].append(cls)
            db["raclist"][cls] = _copy(db["general"].get(cls, {}))
        out = f"SETROPTS RACLIST({' '.join(cls_list)}) {'REFRESH ' if 'REFRESH' in [p.upper() for p in pos] else ''}COMPLETE"
    elif verb in ("LISTUSER", "LU"):
        uid = pos[0].upper()
        u = db["users"].get(uid)
        if not u:
            raise RacfError(f"ICH30001I UNABLE TO LOCATE USER ENTRY {uid}")
        out = (f"USER={uid}  NAME={u['name']}  DEFAULT-GROUP={u['dflt']}\n"
               f"ATTRIBUTES={'SPECIAL' if u['special'] else 'NONE'}  REVOKED={'YES' if u['revoked'] else 'NO'}\n"
               f"GROUPS={' '.join(u['groups'])}")
    elif verb in ("RLIST", "RL", "LISTDSD", "LD"):
        if verb in ("LISTDSD", "LD"):
            cls, name = "DATASET", (kw.get("DATASET") or pos[0]).upper()
            prof = db["dataset"].get(name)
        else:
            cls, name = pos[0].upper(), pos[1]
            prof = _effective(db, cls, name) if cls != "DATASET" else None
            if prof is None:
                prof = db["general"].get(cls, {}).get(name)
        if not prof:
            raise RacfError(f"ICH13003I {name} NOT FOUND")
        acl = "\n".join(f"  {i:<8} {a}" for i, a in sorted(prof["acl"].items())) or "  (none)"
        out = f"CLASS {cls}  NAME {name}\nUNIVERSAL ACCESS {prof['uacc']}\nUSER/GROUP  ACCESS\n{acl}"
    elif verb == "SEARCH" or verb == "SR":
        cls = kw.get("CLASS", "DATASET").upper()
        names = db["dataset"] if cls == "DATASET" else db["general"].get(cls, {})
        mask = kw.get("MASK", "")
        out = "\n".join(n for n in sorted(names) if n.startswith(mask)) or "ICH31005I NO ENTRIES MEET SEARCH CRITERIA"
    else:
        raise RacfError(f"IKJ56500I COMMAND {verb} NOT FOUND")
    _save(db)
    state.syslog("IRR010I", f"RACF: {cmd[:90]}")
    return out


def _copy(d):
    import copy
    return copy.deepcopy(d)
