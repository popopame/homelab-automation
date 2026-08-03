#!/usr/bin/env python3
"""Focus — a tiny self-hosted website blocker backed by Pi-hole v6.

Serves ONE page: curate a list of distraction domains, pick a duration, hit
Start. For the length of the session those domains are blocked via the Pi-hole
FTL REST API — scoped to YOUR device(s) only, through a dedicated Pi-hole group,
so the rest of the LAN is never affected.

Mechanism (Pi-hole v6 / FTL API)
--------------------------------
  * A permanent Pi-hole GROUP (``FOCUS_GROUP_NAME``) holds the blocks; your
    device(s) (``FOCUS_CLIENTS``) are made members of it. Deny entries we add are
    assigned to THAT group only — so only your device resolves them to 0.0.0.0.
    A domain assigned to a group with no member clients blocks nobody, which is
    exactly the safe default when ``FOCUS_CLIENTS`` is empty.
  * Start: every curated domain that isn't ALREADY denied is added as an
    exact-deny entry in the focus group; we remember precisely which ones WE
    added.
  * End (timer elapses, or Stop): only the entries we added are removed. A
    pre-existing manual block is never touched.

The timer is SERVER-SIDE (``threading.Timer``) and the session end-time is
persisted to disk, so closing the browser tab — or restarting the container —
can't end a session early: on boot we reschedule the remaining time, or unblock
immediately if it already elapsed. Escaping a focus block shouldn't be a tab
close away.

Stdlib only (``http.server`` + ``urllib``): no pip deps, no build step. Config
comes entirely from the environment (see the focus.env rendered by the role).
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# --- Configuration (from the environment) ---------------------------------
LISTEN_PORT = int(os.environ.get("FOCUS_LISTEN_PORT", "8088"))
PIHOLE_BASE_URL = os.environ.get("PIHOLE_BASE_URL", "http://192.0.2.10:8080").rstrip("/")
PIHOLE_PASSWORD = os.environ.get("PIHOLE_PASSWORD", "")
GROUP_NAME = os.environ.get("FOCUS_GROUP_NAME", "focus")
# Comma-separated device identifiers (IP or MAC) that the block applies to.
CLIENTS = [c.strip() for c in os.environ.get("FOCUS_CLIENTS", "").split(",") if c.strip()]
DATA_DIR = os.environ.get("FOCUS_DATA_DIR", "/data")
SEED_DOMAINS = [d.strip() for d in os.environ.get("FOCUS_SEED_DOMAINS", "").split(",") if d.strip()]
MAX_MINUTES = int(os.environ.get("FOCUS_MAX_MINUTES", "240"))
# When false, an active session cannot be ended early from the UI (hardcore mode).
ALLOW_EARLY_STOP = os.environ.get("FOCUS_ALLOW_EARLY_STOP", "true").lower() == "true"

STATE_PATH = os.path.join(DATA_DIR, "state.json")

# A tolerant domain matcher (labels + dots, optional leading wildcard stripped).
_DOMAIN_RE = re.compile(r"^(?=.{1,253}$)([a-z0-9](-?[a-z0-9])*\.)+[a-z]{2,}$")

_lock = threading.RLock()
_timer: threading.Timer | None = None


# --- State store (single JSON file, atomic writes) ------------------------
def _default_state() -> dict:
    return {
        # Curated distraction list (persists across sessions).
        "domains": sorted(set(SEED_DOMAINS)),
        # None when idle; otherwise the live session.
        "session": None,
    }


def load_state() -> dict:
    try:
        with open(STATE_PATH, "r", encoding="utf-8") as fh:
            state = json.load(fh)
    except (FileNotFoundError, json.JSONDecodeError):
        return _default_state()
    state.setdefault("domains", sorted(set(SEED_DOMAINS)))
    state.setdefault("session", None)
    return state


def save_state(state: dict) -> None:
    os.makedirs(DATA_DIR, exist_ok=True)
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=2, sort_keys=True)
    os.replace(tmp, STATE_PATH)  # atomic


def normalize_domain(raw: str) -> str | None:
    """Lower-case, strip scheme/path/leading '*.'/'www.'. Return None if invalid."""
    d = raw.strip().lower()
    if not d:
        return None
    if "://" in d:
        d = urllib.parse.urlparse(d).netloc or d
    d = d.split("/")[0].strip()
    for prefix in ("*.", "www."):
        if d.startswith(prefix):
            d = d[len(prefix):]
    return d if _DOMAIN_RE.match(d) else None


# --- Pi-hole v6 FTL API client --------------------------------------------
class PiholeError(RuntimeError):
    pass


class Pihole:
    """Minimal FTL REST client: session auth + the few endpoints we need."""

    def __init__(self, base_url: str, password: str) -> None:
        self.base = base_url
        self.password = password
        self._sid: str | None = None
        self._csrf: str | None = None
        self._group_id: int | None = None

    # -- transport ---------------------------------------------------------
    def _raw(self, method: str, path: str, body: dict | None, auth: bool) -> tuple[int, dict]:
        url = f"{self.base}{path}"
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header("Content-Type", "application/json")
        if auth and self._sid:
            req.add_header("X-FTL-SID", self._sid)
            if self._csrf:
                req.add_header("X-FTL-CSRF", self._csrf)
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                payload = resp.read().decode() or "{}"
                return resp.status, json.loads(payload)
        except urllib.error.HTTPError as exc:
            payload = exc.read().decode() or "{}"
            try:
                return exc.code, json.loads(payload)
            except json.JSONDecodeError:
                return exc.code, {"error": payload}

    def _auth(self) -> None:
        status, data = self._raw("POST", "/api/auth", {"password": self.password}, auth=False)
        session = (data or {}).get("session") or {}
        if status != 200 or not session.get("sid"):
            raise PiholeError(f"Pi-hole auth failed (HTTP {status}): {data}")
        self._sid = session["sid"]
        self._csrf = session.get("csrf")

    def api(self, method: str, path: str, body: dict | None = None) -> dict:
        """Authenticated call; re-auths once on a 401."""
        if not self._sid:
            self._auth()
        status, data = self._raw(method, path, body, auth=True)
        if status == 401:
            self._auth()
            status, data = self._raw(method, path, body, auth=True)
        if status >= 400:
            raise PiholeError(f"{method} {path} -> HTTP {status}: {data}")
        return data

    # -- domain objects ----------------------------------------------------
    def ensure_group(self) -> int:
        if self._group_id is not None:
            return self._group_id
        groups = self.api("GET", "/api/groups").get("groups", [])
        for g in groups:
            if g.get("name") == GROUP_NAME:
                self._group_id = int(g["id"])
                return self._group_id
        # Create it (enabled — scoping is done via group membership, not toggling).
        self.api("POST", "/api/groups",
                 {"name": GROUP_NAME, "comment": "managed by focus app", "enabled": True})
        for g in self.api("GET", "/api/groups").get("groups", []):
            if g.get("name") == GROUP_NAME:
                self._group_id = int(g["id"])
                return self._group_id
        raise PiholeError(f"could not create/find group {GROUP_NAME!r}")

    def ensure_clients(self, group_id: int) -> None:
        """Make each configured device a member of the focus group (plus Default)."""
        existing = {c.get("client"): c for c in self.api("GET", "/api/clients").get("clients", [])}
        for client in CLIENTS:
            cur = existing.get(client)
            if cur is None:
                self.api("POST", "/api/clients",
                         {"client": client, "comment": "focus", "groups": [0, group_id]})
                continue
            groups = set(int(g) for g in cur.get("groups", [0]))
            if group_id not in groups:
                groups.add(group_id)
                enc = urllib.parse.quote(client, safe="")
                self.api("PUT", f"/api/clients/{enc}",
                         {"comment": cur.get("comment") or "focus", "groups": sorted(groups)})

    def existing_deny_domains(self) -> set[str]:
        data = self.api("GET", "/api/domains/deny/exact")
        return {d.get("domain") for d in data.get("domains", [])}

    def add_deny(self, domain: str, group_id: int) -> None:
        self.api("POST", "/api/domains/deny/exact",
                 {"domain": [domain], "comment": "focus", "groups": [group_id], "enabled": True})

    def remove_deny(self, domain: str) -> None:
        enc = urllib.parse.quote(domain, safe="")
        self.api("DELETE", f"/api/domains/deny/exact/{enc}")


PIHOLE = Pihole(PIHOLE_BASE_URL, PIHOLE_PASSWORD)


# --- Blocking primitives (hold _lock when calling) ------------------------
def _block(domains: list[str]) -> list[str]:
    """Add deny entries for `domains` not already present. Returns what WE added."""
    group_id = PIHOLE.ensure_group()
    PIHOLE.ensure_clients(group_id)
    already = PIHOLE.existing_deny_domains()
    added: list[str] = []
    for d in domains:
        if d in already:
            continue  # never touch a pre-existing (manual) block
        PIHOLE.add_deny(d, group_id)
        added.append(d)
    return added


def _unblock(domains: list[str]) -> None:
    for d in domains:
        try:
            PIHOLE.remove_deny(d)
        except PiholeError:
            pass  # already gone; keep unblocking the rest


def _schedule(remaining: float) -> None:
    global _timer
    if _timer is not None:
        _timer.cancel()
    _timer = threading.Timer(max(0.0, remaining), _elapse)
    _timer.daemon = True
    _timer.start()


def _elapse() -> None:
    """Timer fired: lift the session's blocks and go idle."""
    with _lock:
        state = load_state()
        session = state.get("session")
        if not session:
            return
        _unblock(session.get("blocked", []))
        state["session"] = None
        save_state(state)


# --- Session operations ---------------------------------------------------
def start_session(minutes: int, domains: list[str] | None) -> dict:
    with _lock:
        state = load_state()
        if state.get("session"):
            raise ValueError("a focus session is already active")
        minutes = max(1, min(minutes, MAX_MINUTES))
        targets = domains if domains else list(state["domains"])
        targets = [d for d in (normalize_domain(t) for t in targets) if d]
        if not targets:
            raise ValueError("no valid domains to block")
        blocked = _block(targets)
        now = time.time()
        state["session"] = {
            "started_ts": now,
            "end_ts": now + minutes * 60,
            "minutes": minutes,
            "blocked": blocked,
            "targets": targets,
        }
        save_state(state)
        _schedule(state["session"]["end_ts"] - now)
        return state


def stop_session() -> dict:
    with _lock:
        if not ALLOW_EARLY_STOP:
            raise PermissionError("early stop is disabled")
        state = load_state()
        session = state.get("session")
        if not session:
            raise ValueError("no active session")
        _unblock(session.get("blocked", []))
        state["session"] = None
        save_state(state)
        if _timer is not None:
            _timer.cancel()
        return state


def add_domain(raw: str) -> dict:
    d = normalize_domain(raw)
    if not d:
        raise ValueError(f"not a valid domain: {raw!r}")
    with _lock:
        state = load_state()
        if d not in state["domains"]:
            state["domains"] = sorted(set(state["domains"]) | {d})
        session = state.get("session")
        if session and d not in session.get("blocked", []) and d not in PIHOLE.existing_deny_domains():
            # live-block it for the remainder of the running session
            PIHOLE.add_deny(d, PIHOLE.ensure_group())
            session.setdefault("blocked", []).append(d)
        save_state(state)
        return state


def remove_domain(raw: str) -> dict:
    d = (normalize_domain(raw) or raw).strip().lower()
    with _lock:
        state = load_state()
        state["domains"] = [x for x in state["domains"] if x != d]
        session = state.get("session")
        if session and d in session.get("blocked", []):
            _unblock([d])
            session["blocked"] = [x for x in session["blocked"] if x != d]
        save_state(state)
        return state


def public_state() -> dict:
    """The shape the UI consumes."""
    state = load_state()
    session = state.get("session")
    view = {
        "domains": state["domains"],
        "clients_configured": bool(CLIENTS),
        "clients": CLIENTS,
        "allow_early_stop": ALLOW_EARLY_STOP,
        "max_minutes": MAX_MINUTES,
        "active": bool(session),
    }
    if session:
        view["session"] = {
            "minutes": session["minutes"],
            "end_ts": session["end_ts"],
            "remaining": max(0, int(session["end_ts"] - time.time())),
            "blocked": session.get("blocked", []),
        }
    return view


# --- Boot recovery: resume or lift a session that outlived a restart -------
def recover() -> None:
    with _lock:
        state = load_state()
        session = state.get("session")
        if not session:
            return
        remaining = session["end_ts"] - time.time()
        if remaining <= 0:
            _elapse()
        else:
            # Re-assert the blocks (Pi-hole may have been rebuilt) then reschedule.
            try:
                _block(session.get("targets", session.get("blocked", [])))
            except PiholeError:
                pass
            _schedule(remaining)


# --- HTTP server ----------------------------------------------------------
class Handler(BaseHTTPRequestHandler):
    server_version = "focus/1.0"

    def _send(self, status: int, body: bytes, ctype: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, obj: dict) -> None:
        self._send(status, json.dumps(obj).encode(), "application/json")

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if not length:
            return {}
        try:
            return json.loads(self.rfile.read(length).decode() or "{}")
        except json.JSONDecodeError:
            return {}

    def log_message(self, *args) -> None:  # quieter default logging
        return

    def do_GET(self) -> None:
        path = urllib.parse.urlparse(self.path).path
        if path == "/" or path == "/index.html":
            self._send(200, INDEX_HTML.encode(), "text/html; charset=utf-8")
        elif path == "/api/state":
            self._json(200, public_state())
        elif path == "/healthz":
            self._json(200, {"ok": True})
        else:
            self._json(404, {"error": "not found"})

    def do_POST(self) -> None:
        path = urllib.parse.urlparse(self.path).path
        body = self._read_json()
        try:
            if path == "/api/start":
                minutes = int(body.get("minutes", 25))
                domains = body.get("domains")
                return self._json(200, start_session(minutes, domains))
            if path == "/api/stop":
                return self._json(200, stop_session())
            if path == "/api/domains":
                return self._json(200, add_domain(str(body.get("domain", ""))))
            if path == "/api/domains/remove":
                return self._json(200, remove_domain(str(body.get("domain", ""))))
            self._json(404, {"error": "not found"})
        except (ValueError, PermissionError) as exc:
            self._json(400, {"error": str(exc)})
        except PiholeError as exc:
            self._json(502, {"error": f"pihole: {exc}"})


# --- The one page ---------------------------------------------------------
INDEX_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Focus</title>
<style>
  :root { color-scheme: dark; }
  * { box-sizing: border-box; }
  body { margin: 0; font: 16px/1.5 system-ui, sans-serif; background: #12151c; color: #e6e9ef;
         display: flex; justify-content: center; }
  main { width: 100%; max-width: 560px; padding: 28px 20px 60px; }
  h1 { font-size: 1.4rem; margin: 0 0 4px; }
  .sub { color: #8b93a7; margin: 0 0 22px; font-size: .9rem; }
  .card { background: #1b1f2a; border: 1px solid #2a3040; border-radius: 12px; padding: 18px; margin-bottom: 18px; }
  .warn { background: #3a2a12; border-color: #7a5a1e; color: #f4d59a; font-size: .88rem; }
  .timer { text-align: center; }
  .clock { font-size: 3.2rem; font-weight: 700; font-variant-numeric: tabular-nums; letter-spacing: 1px; }
  .durations { display: flex; flex-wrap: wrap; gap: 8px; margin: 14px 0; }
  button { font: inherit; cursor: pointer; border-radius: 8px; border: 1px solid #33405c;
           background: #222a3a; color: #e6e9ef; padding: 9px 14px; }
  button:hover { background: #2b3550; }
  button.primary { background: #3b6ef0; border-color: #3b6ef0; color: #fff; font-weight: 600; width: 100%; padding: 12px; }
  button.primary:hover { background: #315fd6; }
  button.danger { background: #43222a; border-color: #7a2e3c; }
  button.dur.sel { background: #3b6ef0; border-color: #3b6ef0; color: #fff; }
  .row { display: flex; gap: 8px; }
  input[type=text], input[type=number] { flex: 1; font: inherit; padding: 10px; border-radius: 8px;
           border: 1px solid #33405c; background: #12151c; color: #e6e9ef; }
  ul { list-style: none; margin: 0; padding: 0; }
  li { display: flex; justify-content: space-between; align-items: center; padding: 8px 2px;
       border-bottom: 1px solid #242a38; }
  li:last-child { border-bottom: 0; }
  li.blocked span::after { content: " • blocked"; color: #f0708a; font-size: .78rem; }
  .x { border: 0; background: transparent; color: #8b93a7; font-size: 1.1rem; padding: 2px 8px; }
  .x:hover { color: #f0708a; }
  .muted { color: #8b93a7; font-size: .85rem; }
  .err { color: #f0708a; min-height: 1.2em; font-size: .85rem; margin-top: 8px; }
  h2 { font-size: .95rem; text-transform: uppercase; letter-spacing: .05em; color: #8b93a7; margin: 0 0 10px; }
</style>
</head>
<body>
<main>
  <h1>Focus</h1>
  <p class="sub">Block distractions on your device for a set time.</p>

  <div id="warn" class="card warn" hidden>
    No focus device configured (<code>FOCUS_CLIENTS</code>). Blocks will apply to
    nobody until you set your device IP/MAC in the role and redeploy.
  </div>

  <div id="idle" class="card" hidden>
    <div class="durations" id="durations"></div>
    <button class="primary" id="start">Start focus</button>
    <div class="err" id="idleErr"></div>
  </div>

  <div id="running" class="card timer" hidden>
    <div class="clock" id="clock">--:--</div>
    <p class="muted" id="runningInfo"></p>
    <button class="danger" id="stop" hidden>End early</button>
    <div class="err" id="runErr"></div>
  </div>

  <div class="card">
    <h2>Distraction list</h2>
    <ul id="list"></ul>
    <div class="row" style="margin-top:12px">
      <input type="text" id="newDomain" placeholder="reddit.com" autocomplete="off">
      <button id="add">Add</button>
    </div>
    <div class="err" id="addErr"></div>
  </div>
</main>
<script>
const DURATIONS = [15, 25, 45, 60, 90];
let picked = 25, ticker = null;

async function api(path, method = "GET", body) {
  const opt = { method, headers: { "Content-Type": "application/json" } };
  if (body) opt.body = JSON.stringify(body);
  const r = await fetch(path, opt);
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error || ("HTTP " + r.status));
  return data;
}
const $ = (id) => document.getElementById(id);
function fmt(s) { const m = Math.floor(s / 60), ss = s % 60; return String(m).padStart(2,"0")+":"+String(ss).padStart(2,"0"); }

function renderDurations() {
  const box = $("durations"); box.innerHTML = "";
  DURATIONS.forEach(m => {
    const b = document.createElement("button");
    b.className = "dur" + (m === picked ? " sel" : "");
    b.textContent = m + "m";
    b.onclick = () => { picked = m; renderDurations(); };
    box.appendChild(b);
  });
}

function render(state) {
  $("warn").hidden = state.clients_configured;

  // list
  const ul = $("list"); ul.innerHTML = "";
  const blocked = new Set(state.session ? state.session.blocked : []);
  if (!state.domains.length) {
    const li = document.createElement("li");
    li.innerHTML = '<span class="muted">No domains yet — add some below.</span>';
    ul.appendChild(li);
  }
  state.domains.forEach(d => {
    const li = document.createElement("li");
    if (blocked.has(d)) li.className = "blocked";
    const span = document.createElement("span"); span.textContent = d; li.appendChild(span);
    const x = document.createElement("button"); x.className = "x"; x.textContent = "×";
    x.title = "remove"; x.onclick = () => remove(d); li.appendChild(x);
    ul.appendChild(li);
  });

  // idle vs running
  if (ticker) { clearInterval(ticker); ticker = null; }
  if (state.active) {
    $("idle").hidden = true; $("running").hidden = false;
    $("stop").hidden = !state.allow_early_stop;
    $("runningInfo").textContent = state.session.blocked.length + " site(s) blocked";
    let remaining = state.session.remaining;
    const paint = () => { $("clock").textContent = fmt(Math.max(0, remaining));
      if (remaining <= 0) { clearInterval(ticker); refresh(); } remaining--; };
    paint(); ticker = setInterval(paint, 1000);
  } else {
    $("running").hidden = true; $("idle").hidden = false;
    renderDurations();
  }
}

async function refresh() { try { render(await api("/api/state")); } catch (e) {} }
async function remove(d) { try { render(await api("/api/domains/remove","POST",{domain:d})); } catch(e){ $("addErr").textContent = e.message; } }

$("start").onclick = async () => {
  $("idleErr").textContent = "";
  try { render(await api("/api/start","POST",{minutes:picked})); }
  catch (e) { $("idleErr").textContent = e.message; }
};
$("stop").onclick = async () => {
  $("runErr").textContent = "";
  try { render(await api("/api/stop","POST")); }
  catch (e) { $("runErr").textContent = e.message; }
};
$("add").onclick = async () => {
  const v = $("newDomain").value.trim(); if (!v) return;
  $("addErr").textContent = "";
  try { render(await api("/api/domains","POST",{domain:v})); $("newDomain").value = ""; }
  catch (e) { $("addErr").textContent = e.message; }
};
$("newDomain").addEventListener("keydown", e => { if (e.key === "Enter") $("add").click(); });

refresh();
// re-sync with the server every 15s (authoritative clock, cross-tab consistency)
setInterval(refresh, 15000);
</script>
</body>
</html>
"""


def main() -> None:
    recover()
    server = ThreadingHTTPServer(("0.0.0.0", LISTEN_PORT), Handler)
    print(f"focus listening on :{LISTEN_PORT}, pihole={PIHOLE_BASE_URL}, "
          f"group={GROUP_NAME}, clients={CLIENTS or '(none)'}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
