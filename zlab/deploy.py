"""Day 4: deploy z/OS Connect configuration through DEV -> QAT -> PROD with change control.

At a bank nothing reaches production without a *change record*: what, why,
risk, when (the change window), who implements and who approved, how it was
tested, and how to back it out. This module enforces the same gates:

  DEV   any time, after the bundle passes validation (JSON, copybooks, OpenAPI -> services)
  QAT   only a bundle that is already in DEV (same hash)
  PROD  only the exact bundle tested in QAT, with an APPROVED change record
        whose backout plan is filled in

  python -m zlab change validate change/CHG0001-zcee-ptf-ui90003.md
  python -m zlab deploy DEV|QAT|PROD [--change change/CHGxxxx.md]
  python -m zlab deploy status
DEV is the environment the running lab server uses (.zos/zcee/deploy).
"""
import hashlib
import json
import re
import shutil

from . import copybook as cb
from . import state

SRC = state.REPO / "zosconnect"
ENVS = ["DEV", "QAT", "PROD"]
REQUIRED = ["id", "title", "risk", "environment", "window", "implementer", "approver", "status",
            "test_evidence", "backout_plan", "validation"]


def env_dir(env):
    if env == "DEV":
        return state.home() / "zcee" / "deploy"
    return state.home() / "env" / env


def bundle_files(root):
    files = [root / "server.xml"] + sorted((root / "services").glob("*.json")) + sorted((root / "apis").rglob("*.json"))
    return [f for f in files if f.exists()]


def bundle_hash(root):
    h = hashlib.sha256()
    for f in bundle_files(root):
        h.update(f.relative_to(root).as_posix().encode())
        h.update(f.read_bytes())
    return h.hexdigest()[:12]


def validate_bundle(root=SRC):
    """Catch config mistakes before they reach a server: the cheapest place to find them."""
    import xml.etree.ElementTree as ET
    problems = []
    try:
        ET.parse(root / "server.xml")
    except ET.ParseError as e:
        problems.append(f"server.xml is not valid XML: {e}")
    services = {}
    for f in sorted((root / "services").glob("*.json")):
        try:
            s = json.loads(f.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            problems.append(f"{f.name}: invalid JSON: {e}")
            continue
        services[s.get("name")] = s
        for k in ("requestCopybook", "responseCopybook"):
            if k in s:
                p = state.REPO / "cobol" / "copybooks" / f"{s[k]}.cpy"
                if not p.exists():
                    problems.append(f"{f.name}: copybook {s[k]} not found")
                    continue
                root_f = cb.load(p)
                names = {x.json_name() for x in cb.leaves(root_f)}
                fields = list(s.get("requestDefaults", {})) if k == "requestCopybook" else list(s.get("responseFields", {}).values())
                for fld in fields:
                    if fld not in names:
                        problems.append(f"{f.name}: field {fld} is not in copybook {s[k]}")
    for spec_f in sorted((root / "apis").rglob("openapi.json")):
        try:
            spec = json.loads(spec_f.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            problems.append(f"{spec_f}: invalid JSON: {e}")
            continue
        for path, methods in spec.get("paths", {}).items():
            for m, op in methods.items():
                svc = op.get("x-zcon-service")
                if svc not in services:
                    problems.append(f"{spec_f.parent.name} {m.upper()} {path}: service {svc} not deployed")
                    continue
                s = services[svc]
                if "requestCopybook" in s:
                    names = {x.json_name() for x in cb.leaves(cb.load(state.REPO / "cobol/copybooks" / f"{s['requestCopybook']}.cpy"))}
                    for fld in op.get("x-zcon-request", {}):
                        if fld not in names:
                            problems.append(f"{m.upper()} {path}: x-zcon-request field {fld} not in {s['requestCopybook']}")
    return problems


def parse_change(path):
    from pathlib import Path
    text = Path(path).read_text(encoding="utf-8")
    fields = {}
    for line in text.splitlines():
        m = re.match(r"^\s*([a-z_]+)\s*:\s*(.*)$", line)
        if m and m.group(1) in REQUIRED + ["sysmods", "cab_approved", "change_type"]:
            fields[m.group(1)] = m.group(2).strip()
    return fields


def validate_change(path):
    f = parse_change(path)
    def unfilled(v):
        return not v or v.upper() in ("TBD", "TODO") or v.startswith("<") or " | " in v
    problems = [f"missing or not filled in: {k}" for k in REQUIRED if unfilled(f.get(k, ""))]
    if f.get("risk", "").upper() not in ("LOW", "MEDIUM", "HIGH"):
        problems.append("risk must be LOW, MEDIUM or HIGH")
    if f.get("risk", "").upper() == "HIGH" and f.get("cab_approved", "").lower() != "yes":
        problems.append("HIGH risk changes need cab_approved: yes (Change Advisory Board)")
    if f.get("implementer") and f.get("implementer") == f.get("approver"):
        problems.append("implementer and approver must be different people (segregation of duties)")
    return f, problems


def deploy(env, change=None):
    env = env.upper()
    if env not in ENVS:
        return 12, [f"unknown environment {env} (DEV, QAT, PROD)"]
    out = []
    src = SRC
    if env == "DEV":
        problems = validate_bundle(src)
        if problems:
            return 8, ["DEPLOY TO DEV REFUSED - bundle validation failed:"] + [f"  - {p}" for p in problems]
    else:
        prev = ENVS[ENVS.index(env) - 1]
        src = env_dir(prev)
        if not (src / "server.xml").exists():
            return 8, [f"DEPLOY TO {env} REFUSED - nothing deployed in {prev} yet"]
        if env == "QAT" and bundle_hash(env_dir("DEV")) != bundle_hash(SRC):
            out.append("note: repo has changes not yet in DEV; QAT gets the DEV bundle, not the repo")
        if env == "PROD":
            if not change:
                return 8, ["DEPLOY TO PROD REFUSED - a change record is required (--change change/CHGxxxx.md)"]
            f, problems = validate_change(change)
            if problems:
                return 8, [f"DEPLOY TO PROD REFUSED - change record {change} is not valid:"] + [f"  - {p}" for p in problems]
            if f.get("status", "").upper() != "APPROVED":
                return 8, [f"DEPLOY TO PROD REFUSED - change {f.get('id')} status is {f.get('status')}, not APPROVED"]
            if "PROD" not in f.get("environment", "").upper():
                return 8, [f"DEPLOY TO PROD REFUSED - change {f.get('id')} does not cover PROD"]
            out.append(f"change {f['id']} ({f['risk']} risk) approved by {f['approver']}, window {f['window']}")
    dst = env_dir(env)
    tls = dst / "tls"
    keep = None
    if tls.exists():
        keep = state.sub("tmp") / "tls-keep"
        shutil.rmtree(keep, ignore_errors=True)
        shutil.copytree(tls, keep)
    shutil.rmtree(dst, ignore_errors=True)
    dst.mkdir(parents=True)
    shutil.copy2(src / "server.xml", dst / "server.xml")
    shutil.copytree(src / "services", dst / "services")
    shutil.copytree(src / "apis", dst / "apis")
    if keep:
        shutil.copytree(keep, tls)
    elif (src / "tls").exists():
        shutil.copytree(src / "tls", tls)
    h = bundle_hash(dst)
    rec = state.load("deploy/history.json", [])
    rec.append({"env": env, "hash": h, "change": change, "when": __import__("time").strftime("%Y-%m-%d %H:%M:%S")})
    state.save("deploy/history.json", rec)
    state.syslog("ZLDEP01I", f"Z/OS CONNECT BUNDLE {h} DEPLOYED TO {env}")
    out.append(f"DEPLOYED bundle {h} to {env}" + (" (restart ZCSRV1 to pick it up: python -m zlab zcee stop / start)" if env == "DEV" else ""))
    return 0, out


def status():
    rows = [f"{'ENV':<5} {'BUNDLE':<13} LAST DEPLOY"]
    hist = state.load("deploy/history.json", [])
    for e in ENVS:
        d = env_dir(e)
        h = bundle_hash(d) if (d / "server.xml").exists() else "-"
        last = next((x for x in reversed(hist) if x["env"] == e), None)
        rows.append(f"{e:<5} {h:<13} {last['when'] + ('  ' + last['change'] if last['change'] else '') if last else '-'}")
    rows.append(f"repo  {bundle_hash(SRC):<13} (source in zosconnect/)")
    return "\n".join(rows)
