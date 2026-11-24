"""Day 3: the lab z/OS Connect server (ZCSRV1).

What real z/OS Connect does, and this server copies:
  1. Reads server.xml: ports, TLS, security, back-end connections.
  2. Loads *services* (one per IMS transaction / CICS program, built from copybooks)
     and *APIs* (OpenAPI documents whose operations point at services).
  3. For every HTTP call: authenticate (RACF password), authorize (EJBROLE + group),
     map JSON -> copybook record, call IMS or CICS, map the record -> JSON,
     turn the program's return code into an HTTP status.
  4. Logs (messages.log, http_access.log) and metrics (/metrics, Prometheus text).
The product's own behaviour comes from what SMP/E installed in SBAQLIB (Day 4):
the health endpoint, the error-mapping fix and the payload limit appear only once
the PTF that delivers them is APPLYed and the server restarted.

  python -m zlab zcee start|stop|status|run|call|apireq
"""
import base64
import json
import os
import re
import signal
import socket
import ssl
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import cics, ims, racf, state
from . import copybook as cb

try:                       # SMP/E arrives on Day 4: before that the server runs its base behaviour
    from . import smpe
except ImportError:        # pragma: no cover
    smpe = None
try:                       # Day 6: performance model, SMF 123 records, APF check
    from . import perf
except ImportError:        # pragma: no cover
    perf = None


def _admit(kind, name, cls=1):
    """Day 6: wait for a back-end slot and spend the modelled service time (no-op before Day 6)."""
    if perf is None:
        import contextlib
        return contextlib.nullcontext()
    return perf.admit(kind, name, cls)

ZDIR = state.REPO / "zosconnect"
CPY = state.REPO / "cobol" / "copybooks"
LOCK = cics.LOCK          # one lock for IMS and CICS state, so a transfer and an inquiry never race
PROFILE = "BBGZDFLT.zos.connect.access.roles.zosConnectAccess"


def zdir():
    return state.sub("zcee")


def log(msg):
    line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
    with open(state.sub("zcee", "logs") / "messages.log", "a", encoding="utf-8") as fh:
        fh.write(line + "\n")
    return line


# ------------------------------------------------------------------ config
def ddir():
    """The DEPLOYED server directory (like /var/zosconnect/servers/ZCSRV1 on z/OS).
    The repo's zosconnect/ folder is the source; 'python -m zlab deploy' copies it here (Day 4)."""
    d = state.home() / "zcee" / "deploy"
    return d if (d / "server.xml").exists() else ZDIR


def load_config():
    path = ddir() / "server.xml"
    root = ET.parse(path).getroot()
    ep = root.find("httpEndpoint")
    mgr = root.find("zosconnect_zosConnectManager")
    ks = root.find("keyStore")
    saf = root.find("safAuthorization")
    areq = {e.get("id"): e.attrib for e in root.findall("zosconnect_apiRequester")}
    cfg = {
        "path": str(path),
        "host": ep.get("host", "127.0.0.1"),
        "http": int(ep.get("httpPort", "9080")),
        "https": int(ep.get("httpsPort", "0") or 0),
        "requireAuth": mgr.get("requireAuth", "true") == "true",
        "requireSecure": mgr.get("requireSecure", "false") == "true",
        "adminGroup": mgr.get("globalAdminGroup", "ZCADMIN"),
        "invokeGroup": mgr.get("globalInvokeGroup", "ZCINVOKE"),
        "profilePrefix": saf.get("profilePrefix", "BBGZDFLT") if saf is not None else "BBGZDFLT",
        "cert": ks.get("certFile") if ks is not None else None,
        "key": ks.get("keyFile") if ks is not None else None,
        "apiRequesters": areq,
        "features": [f.text for f in root.iter("feature")],
    }
    base = os.environ.get("ZLAB_PORT_BASE")      # tests and evidence runs use other ports, so they never
    if base:                                     # collide with a lab server you have running
        b = int(base)
        cfg["http"], cfg["https"] = b + 80, (b + 443 if cfg["https"] else 0)
        for a in cfg["apiRequesters"].values():
            a["url"] = re.sub(r":\d+(/|$)", f":{b + 180}\\1", a["url"], count=1)
    return cfg


def load_services():
    out = {}
    for f in sorted((ddir() / "services").glob("*.json")):
        s = json.loads(f.read_text(encoding="utf-8"))
        out[s["name"]] = s
    return out


def load_apis():
    apis = {}
    for d in sorted((ddir() / "apis").iterdir()):
        spec_f = d / "openapi.json"
        if not spec_f.exists():
            continue
        spec = json.loads(spec_f.read_text(encoding="utf-8"))
        base = "/" + d.name.replace("-v", "/v")       # banking-v1 -> /banking/v1
        ops = []
        for path, methods in spec["paths"].items():
            rx = "^" + re.sub(r"\{(\w+)\}", r"(?P<\1>[^/]+)", base + path) + "$"
            for m, op in methods.items():
                ops.append({"method": m.upper(), "regex": re.compile(rx), "path": base + path, "op": op})
        apis[d.name] = {"name": d.name, "base": base, "spec": spec, "ops": ops, "status": "Started"}
    return apis


# ------------------------------------------------------------------ providers
def _resolve(expr, path_params, query, body):
    if not isinstance(expr, str) or not expr.startswith("$"):
        return expr
    src, _, key = expr[1:].partition(".")
    return {"path": path_params, "query": query, "body": body or {}}[src].get(key)


class ApiError(Exception):
    def __init__(self, status, msg):
        super().__init__(msg)
        self.status = status


def invoke_service(svc, fields, product, user):
    """Call the back end. Returns (http_status, json_body)."""
    if svc.get("provider") == "IMS":
        if "requestTemplate" in svc:
            msg = svc["requestTemplate"].format(**{k: (v or "") for k, v in fields.items()})
        else:
            req_root = cb.load(CPY / f"{svc['requestCopybook']}.cpy")
            try:
                msg = cb.to_record(req_root, {**svc.get("requestDefaults", {}), **fields})
            except cb.CopybookError as e:
                raise ApiError(400, f"BAQR0429E request field does not fit the copybook: {e}")
        try:
            cls = ims.sysstate()["transactions"].get(svc["transaction"], {}).get("class", 1)
        except ims.ImsError:
            cls = 1
        try:
            with _admit("IMS", svc["transaction"], cls):
                with LOCK:
                    status, out = ims.submit(svc["transaction"], msg)
        except ims.ImsError as e:
            raise ApiError(503, f"BAQR0601E IMS connection {svc['connection']} error: {e}")
        except TimeoutError as e:
            raise ApiError(504, f"BAQR0602E no IMS region available: {e}")
        if status in ("DOWN", "INVALID"):
            raise ApiError(503, f"BAQR0601E IMS connection {svc['connection']}: {out}")
        if status == "QUEUED":
            raise ApiError(504, f"BAQR0602E no response from IMS within timeout: {out}")
        if status == "ABEND":
            raise ApiError(500, f"BAQR0603E IMS transaction {svc['transaction']} abended: {out}")
        if svc.get("responseFormat") == "json":
            data = json.loads(out)
        else:
            data = cb.from_record(cb.load(CPY / f"{svc['responseCopybook']}.cpy"), out, strict=False)
    elif svc.get("provider") == "CICS":
        req_root = cb.load(CPY / f"{svc['requestCopybook']}.cpy")
        vals = {**svc.get("requestDefaults", {}), **{k: v for k, v in fields.items() if v is not None}}
        bad_amount = False
        try:
            float(vals.get("xfAmount", 0))
        except (TypeError, ValueError):
            bad_amount, vals["xfAmount"] = True, 0
        try:
            rec = cb.to_record(req_root, vals)
        except cb.CopybookError as e:
            raise ApiError(400, f"BAQR0429E request field does not fit the copybook: {e}")
        if bad_amount:
            rec = rec[:20] + "+ABCDEFGHIJK" + rec[32:]
        try:
            with _admit("CICS", svc["program"]):
                out = cics.link(svc["program"], rec, user=user)
        except TimeoutError as e:
            raise ApiError(504, f"BAQR0702E no CICS task available: {e}")
        except cics.CicsError as e:
            code = 503 if e.abcode in ("AEI0", "AEY9", "DFHAC2001") else 500
            raise ApiError(code, f"BAQR0701E CICS {svc['connection']} LINK to {svc['program']} failed: {e}")
        data = cb.from_record(cb.load(CPY / f"{svc['responseCopybook']}.cpy"), out, strict=False)
    else:
        raise ApiError(500, f"BAQR0100E unknown provider {svc.get('provider')}")
    rc = int(data.get(svc.get("returnCodeField", ""), 0) or 0)
    if "responseFields" in svc:
        body = {k: data.get(v) for k, v in svc["responseFields"].items()}
    else:
        body = data
    if product.get("error_mapping_fix"):
        http = svc.get("errorMapping", {}).get(str(rc), 500 if rc else 200)
    else:
        http = 200          # APAR PH90002: before PTF UI90002, business errors came back as 200
    if rc and http >= 400:
        body = {"errorMessage": f"BAQR0800W {svc['name']} returned code {rc:02d}: {data.get(svc.get('messageField'), '')}",
                "returnCode": rc}
    return http, body


def api_requester(cfg, name, path):
    """Outbound call (mainframe program -> outside API), the API requester direction."""
    a = cfg["apiRequesters"].get(name)
    if not a:
        raise ApiError(500, f"BAQR1001E apiRequester {name} not defined in server.xml")
    url = a["url"].rstrip("/") + "/" + path.lstrip("/")
    try:
        with urllib.request.urlopen(url, timeout=int(a.get("timeoutMs", 3000)) / 1000) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, {"errorMessage": e.read().decode()}
    except OSError as e:
        raise ApiError(504, f"BAQR1004E apiRequester {name}: endpoint {url} not reachable ({e})")


# ------------------------------------------------------------------ metrics
class Metrics:
    def __init__(self):
        self.lock = threading.Lock()
        self.data = {"requests": 0, "errors_4xx": 0, "errors_5xx": 0, "latency_ms_total": 0.0,
                     "latency_ms_max": 0.0, "by_op": {}, "by_system": {}, "started": time.time(), "recent": []}

    def record(self, op, status, ms, system):
        with self.lock:
            d = self.data
            d["requests"] += 1
            if 400 <= status < 500:
                d["errors_4xx"] += 1
            if status >= 500:
                d["errors_5xx"] += 1
            d["latency_ms_total"] += ms
            d["latency_ms_max"] = max(d["latency_ms_max"], ms)
            o = d["by_op"].setdefault(op, {"count": 0, "errors": 0, "ms": 0.0})
            o["count"] += 1
            o["errors"] += status >= 500
            o["ms"] += ms
            if system:
                d["by_system"][system] = d["by_system"].get(system, 0) + 1
            d["recent"] = (d["recent"] + [[time.time(), status, round(ms, 1)]])[-50:]
            state.save("zcee/metrics.json", d)

    def prometheus(self):
        d = self.data
        lines = ["# HELP zcon_requests_total Requests handled", "# TYPE zcon_requests_total counter",
                 f"zcon_requests_total {d['requests']}",
                 f"zcon_errors_total{{class=\"4xx\"}} {d['errors_4xx']}",
                 f"zcon_errors_total{{class=\"5xx\"}} {d['errors_5xx']}",
                 f"zcon_latency_ms_sum {d['latency_ms_total']:.1f}",
                 f"zcon_latency_ms_max {d['latency_ms_max']:.1f}"]
        for op, o in d["by_op"].items():
            lines.append(f"zcon_operation_requests_total{{operation=\"{op}\"}} {o['count']}")
        for s, n in d["by_system"].items():
            lines.append(f"zcon_requests_by_system_total{{system=\"{s}\"}} {n}")
        return "\n".join(lines) + "\n"


# ------------------------------------------------------------------ HTTP
class Server:
    def __init__(self):
        self.cfg = load_config()
        self.services = load_services()
        self.apis = load_apis()
        self.product = smpe.product_config() if smpe else {}
        self.version = smpe.product_version() if smpe else {"version": "3.0.0", "level": "not SMP/E managed yet (Day 4)"}
        self.metrics = Metrics()
        self.started = time.strftime("%Y-%m-%d %H:%M:%S")
        self.saf_ok = True
        try:                                   # Day 6: the angel only serves code from APF-authorized libraries
            from . import zos
            self.saf_ok = zos.apf_ok("ZLAB.SBAQLIB")
        except ImportError:
            pass
        api_state = state.load("zcee/api_status.json", {})
        for n, st in api_state.items():
            if n in self.apis:
                self.apis[n]["status"] = st


def make_handler(srv, secure):
    class Handler(BaseHTTPRequestHandler):
        server_version = "zOSConnect-lab"
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):
            with open(state.sub("zcee", "logs") / "http_access.log", "a", encoding="utf-8") as fh:
                fh.write(f"{self.client_address[0]} - [{time.strftime('%d/%b/%Y:%H:%M:%S')}] "
                         f"\"{self.command} {self.path}\" {args[1] if len(args) > 1 else ''}\n")

        def send_json(self, status, body, extra=None):
            raw = (body if isinstance(body, str) else json.dumps(body, indent=2)).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json" if not isinstance(body, str) else "text/plain")
            self.send_header("Content-Length", str(len(raw)))
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(raw)

        def user(self):
            h = self.headers.get("Authorization", "")
            if not h.startswith("Basic "):
                return None, None
            try:
                u, _, p = base64.b64decode(h[6:]).decode().partition(":")
            except Exception:
                return None, None
            return u.upper(), p

        def authorize(self, admin=False):
            if not srv.cfg["requireAuth"]:
                return "UNAUTH"
            if not srv.saf_ok:
                raise ApiError(500, "BAQR0410E SAF authentication is unavailable: the server has no authorized services "
                                    "(its authorized code library is not APF authorized; see messages.log)")
            u, p = self.user()
            if not u:
                raise ApiError(401, "BAQR0401E authentication required (HTTP Basic)")
            if not racf.authenticate(u, p):
                raise ApiError(401, f"BAQR0402E user {u} failed RACF authentication")
            if not racf.check_access(u, "EJBROLE", f"{srv.cfg['profilePrefix']}.zos.connect.access.roles.zosConnectAccess", "READ"):
                raise ApiError(403, f"BAQR0403E user {u} has no READ access to EJBROLE "
                                    f"{srv.cfg['profilePrefix']}.zos.connect.access.roles.zosConnectAccess")
            groups = racf._db()["users"][u]["groups"]
            need = srv.cfg["adminGroup"] if admin else None
            if admin and need not in groups:
                raise ApiError(403, f"BAQR0404E user {u} is not in admin group {need}")
            if not admin and srv.cfg["invokeGroup"] not in groups and srv.cfg["adminGroup"] not in groups:
                raise ApiError(403, f"BAQR0405E user {u} is not in invoke group {srv.cfg['invokeGroup']}")
            return u

        def do_GET(self):
            self.route("GET")

        def do_POST(self):
            self.route("POST")

        def do_PUT(self):
            self.route("PUT")

        def do_DELETE(self):
            self.route("DELETE")

        def route(self, method):
            t0 = time.time()
            status, opname, system, user = 500, "unknown", None, None
            path, _, qs = self.path.partition("?")
            query = dict(p.split("=", 1) for p in qs.split("&") if "=" in p)
            try:
                length = int(self.headers.get("Content-Length", 0) or 0)
                limit = int(srv.product.get("max_payload_kb", 64)) * 1024
                if length > limit:
                    self.rfile.read(length)
                    raise ApiError(413, f"BAQR0413E request payload {length} bytes exceeds limit {limit} "
                                        f"(installed level allows {srv.product.get('max_payload_kb', 64)} KB)")
                raw = self.rfile.read(length) if length else b""
                if path == "/metrics":
                    opname = "metrics"
                    status = 200
                    return self.send_json(200, srv.metrics.prometheus())
                if path == "/zosConnect/health":
                    opname = "health"
                    if not srv.product.get("health_endpoint"):
                        raise ApiError(404, "BAQR0404E /zosConnect/health not available at this service level "
                                            "(delivered by PTF UI90001)")
                    status = 200
                    return self.send_json(200, health())
                if path.startswith("/zosConnect"):
                    opname = "admin"
                    status, body = self.admin(method, path, query)
                    return self.send_json(status, body)
                if path.startswith("/openapi/"):
                    opname = "openapi"
                    name = path.split("/")[2]
                    if name not in srv.apis:
                        raise ApiError(404, f"BAQR0404E API {name} not found")
                    status = 200
                    return self.send_json(200, srv.apis[name]["spec"])
                if srv.cfg["requireSecure"] and not secure:
                    raise ApiError(403, "BAQR0406E HTTPS is required (requireSecure=true)")
                user = self.authorize()
                try:
                    from . import sysplex
                    system = sysplex.route()
                except ImportError:          # Parallel Sysplex arrives on Day 5
                    system = "SYSA"
                if system is None:
                    raise ApiError(503, "BAQR0901E no z/OS Connect instance available in the sysplex")
                for api in srv.apis.values():
                    for op in api["ops"]:
                        m = op["regex"].match(path)
                        if not m or op["method"] != method:
                            continue
                        opname = op["op"].get("operationId", op["path"])
                        if api["status"] != "Started":
                            raise ApiError(503, f"BAQR0503E API {api['name']} is {api['status'].upper()}")
                        body = None
                        if raw:
                            try:
                                body = json.loads(raw)
                            except json.JSONDecodeError:
                                raise ApiError(400, "BAQR0430E request body is not valid JSON")
                        svc = srv.services[op["op"]["x-zcon-service"]]
                        fields = {k: _resolve(v, m.groupdict(), query, body) for k, v in op["op"]["x-zcon-request"].items()}
                        for k, v in fields.items():
                            if v is None:
                                raise ApiError(400, f"BAQR0431E missing required value for {k}")
                        if srv.product.get("added_latency_ms"):
                            time.sleep(srv.product["added_latency_ms"] / 1000)
                        status, out = invoke_service(svc, fields, srv.product, user)
                        return self.send_json(status, out, {"X-ZCON-System": system})
                raise ApiError(404, f"BAQR0404E no API operation matches {method} {path}")
            except ApiError as e:
                status = e.status
                log(f"{e} (HTTP {e.status})")
                return self.send_json(e.status, {"errorMessage": str(e)})
            except Exception as e:  # keep the server alive, like Liberty does
                status = 500
                log(f"BAQR0500E internal error: {type(e).__name__}: {e}")
                return self.send_json(500, {"errorMessage": f"BAQR0500E internal error: {e}"})
            finally:
                if opname not in ("metrics",):
                    ms = (time.time() - t0) * 1000
                    srv.metrics.record(opname, status, ms, system)
                    if perf is not None:
                        perf.record_request(opname, status, ms, system, user)

        def admin(self, method, path, query):
            parts = [p for p in path.split("/") if p]
            if parts == ["zosConnect", "info"]:
                self.authorize()
                installed = smpe.product_version() if smpe else srv.version
                return 200, {"server": "ZCSRV1", "started": srv.started, "runningLevel": srv.version,
                             "installedLevel": installed, "restartNeeded": installed != srv.version,
                             "safAvailable": srv.saf_ok,
                             "config": srv.cfg["path"], "features": srv.cfg["features"]}
            if parts == ["zosConnect", "services"]:
                self.authorize()
                return 200, {"zosConnectServices": [{"name": n, "provider": s["provider"]} for n, s in srv.services.items()]}
            if parts == ["zosConnect", "apis"]:
                self.authorize()
                return 200, {"apis": [{"name": n, "basePath": a["base"], "status": a["status"]} for n, a in srv.apis.items()]}
            if len(parts) == 3 and parts[1] == "apis":
                name = parts[2]
                if name not in srv.apis:
                    raise ApiError(404, f"BAQR0404E API {name} not found")
                if method in ("PUT", "POST") and "status" in query:
                    self.authorize(admin=True)
                    new = {"started": "Started", "stopped": "Stopped"}.get(query["status"].lower())
                    if not new:
                        raise ApiError(400, "BAQR0432E status must be started or stopped")
                    srv.apis[name]["status"] = new
                    st = state.load("zcee/api_status.json", {})
                    st[name] = new
                    state.save("zcee/api_status.json", st)
                    log(f"BAQR7001I API {name} is now {new.upper()}")
                    return 200, {"name": name, "status": new}
                self.authorize()
                a = srv.apis[name]
                return 200, {"name": name, "basePath": a["base"], "status": a["status"],
                             "operations": [f"{o['method']} {o['path']}" for o in a["ops"]]}
            raise ApiError(404, f"BAQR0404E unknown admin path {path}")
    return Handler


def health():
    comp = {}
    try:
        s = ims.sysstate()
        comp["IMSA"] = "UP" if s["status"] == "ACTIVE" else "DOWN"
    except Exception:
        comp["IMSA"] = "DOWN"
    try:
        comp["CICSA"] = "UP" if cics.region()["status"] == "ACTIVE" else "DOWN"
    except Exception:
        comp["CICSA"] = "DOWN"
    return {"status": "UP" if all(v == "UP" for v in comp.values()) else "DEGRADED", "components": comp}


# ------------------------------------------------------------------ mock outside API (for the API requester)
def fx_server(port=9180):
    rates = {"USD": 0.7125, "EUR": 0.6541, "GBP": 0.5612, "JMD": 112.40}

    class FX(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            cur = self.path.rstrip("/").split("/")[-1].upper()
            if cur in rates:
                body, code = json.dumps({"base": "CAD", "currency": cur, "rate": rates[cur]}), 200
            else:
                body, code = json.dumps({"error": f"unknown currency {cur}"}), 404
            raw = body.encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
    httpd = ThreadingHTTPServer(("127.0.0.1", port), FX)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


# ------------------------------------------------------------------ lifecycle
def run_foreground():
    srv = Server()
    cfg = srv.cfg
    log(f"CWWKE0001I: The server ZCSRV1 has been launched. Config {cfg['path']}")
    log(f"BAQR0000I: z/OS Connect level {srv.version.get('version', 'NOT INSTALLED')} "
        f"({srv.version.get('level', '-')}); behaviour {srv.product}")
    if not srv.version:
        log("BAQR0001E: product not installed - run the SMP/E install (Day 4) or 'python -m zlab init'")
    if srv.saf_ok:
        log("CWWKB0103I: Authorized service group SAFCRED is available (angel BBGZANGL, ZLAB.SBAQLIB APF authorized).")
    else:
        log("CWWKB0104I: Authorized service group SAFCRED is not available: ZLAB.SBAQLIB is not APF authorized. "
            "SAF (RACF) authentication will fail.")
        state.syslog("BBGZ0104I", "ZCSRV1 SAF AUTHORIZED SERVICES NOT AVAILABLE - ZLAB.SBAQLIB NOT APF AUTHORIZED")
    servers = []
    try:
        httpd = ThreadingHTTPServer((cfg["host"], cfg["http"]), make_handler(srv, secure=False))
    except OSError:
        log(f"CWWKO0221E: TCP Channel defaultHttpEndpoint initialization did not succeed. The socket bind did "
            f"not succeed for host {cfg['host']} and port {cfg['http']}. The port might already be in use.")
        sys.exit(8)
    servers.append(httpd)
    if cfg["https"] and cfg["cert"]:
        cert = ddir() / cfg["cert"]
        key = ddir() / cfg["key"]
        if cert.exists() and key.exists():
            try:
                ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                ctx.minimum_version = ssl.TLSVersion.TLSv1_2
                ctx.load_cert_chain(str(cert), str(key))
                s2 = ThreadingHTTPServer((cfg["host"], cfg["https"]), make_handler(srv, secure=True))
                s2.socket = ctx.wrap_socket(s2.socket, server_side=True)
                servers.append(s2)
                log(f"CWWKO0219I: TCP Channel defaultHttpEndpoint-ssl has been started and is now listening for "
                    f"requests on host {cfg['host']} port {cfg['https']}.")
            except (ssl.SSLError, OSError) as e:
                log(f"CWPKI0033E: The keystore could not be loaded or port in use: {e}")
        else:
            log("CWPKI0809W: no TLS certificate (run 'python -m zlab tls gen'); HTTPS port not started")
    fx_url = cfg["apiRequesters"].get("fxrates", {}).get("url", "http://127.0.0.1:9180/rates")
    fx_port = int(re.search(r":(\d+)", fx_url.split("//", 1)[1]).group(1))
    try:
        fx_server(fx_port)
    except OSError:
        log(f"BAQR1005W: FX mock (API requester target) port {fx_port} busy; apireq calls will fail")
    log(f"CWWKO0219I: TCP Channel defaultHttpEndpoint has been started and is now listening for requests on "
        f"host {cfg['host']} port {cfg['http']}.")
    log("CWWKF0011I: The server ZCSRV1 is ready to run a smarter planet.")
    state.syslog("BAQR0002I", f"Z/OS CONNECT ZCSRV1 READY ON PORT {cfg['http']}")
    for s in servers[1:]:
        threading.Thread(target=s.serve_forever, daemon=True).start()

    def stop(*_):
        log("CWWKE0036I: The server ZCSRV1 stopped.")
        state.syslog("BAQR0003I", "Z/OS CONNECT ZCSRV1 STOPPED")
        threading.Thread(target=httpd.shutdown, daemon=True).start()
    signal.signal(signal.SIGTERM, stop)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        stop()


_CHILDREN = []


def pidfile():
    return zdir() / "zcsrv1.pid"


def is_running():
    p = pidfile()
    if not p.exists():
        return False
    try:
        pid = int(p.read_text())
    except ValueError:
        return False
    return _pid_alive(pid)


def _pid_alive(pid):
    if os.name == "nt":
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True).stdout
        return str(pid) in out
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def port_open(port, host="127.0.0.1"):
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex((host, port)) == 0


def start(wait=15):
    if is_running():
        return True, "BAQR0004I ZCSRV1 is already running"
    cfg = load_config()
    logf = open(state.sub("zcee", "logs") / "console.log", "a", encoding="utf-8")
    kw = {"stdout": logf, "stderr": subprocess.STDOUT, "cwd": str(state.REPO)}
    if os.name == "nt":
        kw["creationflags"] = 0x00000008 | 0x00000200     # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    else:
        kw["start_new_session"] = True
    mark = (state.sub("zcee", "logs") / "messages.log")
    before = mark.stat().st_size if mark.exists() else 0
    proc = subprocess.Popen([sys.executable, "-m", "zlab", "zcee", "run"], **kw)
    logf.close()                      # the server process keeps its own handle
    _CHILDREN.append(proc)
    pidfile().write_text(str(proc.pid))
    t0 = time.time()
    while time.time() - t0 < wait:
        time.sleep(0.3)
        new = mark.read_text(encoding="utf-8")[before:] if mark.exists() else ""
        if "CWWKO0221E" in new or proc.poll() is not None:
            pidfile().unlink(missing_ok=True)
            return False, (new.strip().splitlines() or ["server ended at startup; see .zos/zcee/logs/console.log"])[-1]
        if "CWWKF0011I" in new and port_open(cfg["http"]):
            return True, f"CWWKF0011I ZCSRV1 ready on http://{cfg['host']}:{cfg['http']} (pid {proc.pid})"
    return False, "ZCSRV1 did not become ready in time; see .zos/zcee/logs/messages.log"


def stop():
    p = pidfile()
    if not p.exists():
        return "BAQR0005I ZCSRV1 is not running"
    pid = int(p.read_text())
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True)
        else:
            os.kill(pid, signal.SIGTERM)
            for _ in range(30):
                if not _pid_alive(pid):
                    break
                time.sleep(0.1)
    except OSError:
        pass
    p.unlink(missing_ok=True)
    return f"CWWKE0036I ZCSRV1 (pid {pid}) stopped"


def call(method, path, body=None, user="APIUSER", password="LAB2026", https=False, timeout=15):
    """Small HTTP client used by the CLI, tests, drills and Omegamon."""
    cfg = load_config()
    scheme, port = ("https", cfg["https"]) if https else ("http", cfg["http"])
    url = f"{scheme}://{cfg['host']}:{port}{path}"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    if data:
        req.add_header("Content-Type", "application/json")
    if user:
        req.add_header("Authorization", "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode())
    ctx = None
    if https:
        ctx = ssl.create_default_context(cafile=str(ddir() / cfg["cert"]))
        ctx.check_hostname = False
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
            txt = r.read().decode()
            return r.status, _maybe_json(txt), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, _maybe_json(e.read().decode()), dict(e.headers)


def _maybe_json(txt):
    try:
        return json.loads(txt)
    except json.JSONDecodeError:
        return txt


def tls_gen():
    """Create a self-signed certificate for 127.0.0.1 with openssl."""
    import shutil as sh
    tls = ddir() / "tls"
    tls.mkdir(parents=True, exist_ok=True)
    openssl = sh.which("openssl")
    if not openssl:
        return False, "openssl not found (it comes with Git for Windows: C:\\Program Files\\Git\\usr\\bin\\openssl.exe)"
    cmd = [openssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "365",
           "-keyout", str(tls / "server.key"), "-out", str(tls / "server.crt"),
           "-subj", "/CN=127.0.0.1/O=ZLAB/OU=ZCSRV1", "-addext", "subjectAltName=IP:127.0.0.1,DNS:localhost"]
    env = dict(os.environ, MSYS_NO_PATHCONV="1")
    p = subprocess.run(cmd, capture_output=True, text=True, env=env)
    if p.returncode:
        return False, p.stderr.strip()
    return True, f"created {tls / 'server.crt'} (valid 365 days) and server.key"
