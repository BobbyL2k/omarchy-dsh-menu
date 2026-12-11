#!/usr/bin/python3
"""Bridge between the dsh-menu.panel Omarchy shell plugin and dsh-menu."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

# Import shared target schema from the installed dsh-menu scripts.
LOCAL_BIN = Path.home() / ".local/bin"
if str(LOCAL_BIN) not in sys.path:
    sys.path.insert(0, str(LOCAL_BIN))

try:
    from dsh_config import load_runtime, targets
except Exception as exc:
    load_runtime = None
    targets = None
    IMPORT_ERROR = str(exc)
else:
    IMPORT_ERROR = ""


def _emit(payload, code=0):
    sys.stdout.write(json.dumps(payload, separators=(",", ":")) + "\n")
    sys.stdout.flush()
    sys.exit(code)


def _systemd_state(unit):
    active_res = subprocess.run(
        ["systemctl", "--user", "is-active", unit],
        capture_output=True, text=True, check=False,
    )
    active_state = (active_res.stdout or "").strip() or "inactive"
    enabled_res = subprocess.run(
        ["systemctl", "--user", "is-enabled", unit],
        capture_output=True, text=True, check=False,
    )
    enabled_state = (enabled_res.stdout or "").strip()
    return active_state, enabled_state == "enabled"


def _probe_port(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.25):
            listening = True
    except OSError:
        return False, "down"

    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=0.6) as resp:
            if resp.status == 200:
                return listening, "ready"
            return listening, "starting"
    except urllib.error.HTTPError as exc:
        if exc.code == 401:
            return listening, "ready"
        return listening, "starting"
    except (OSError, urllib.error.URLError):
        return listening, "starting"


def _installed_version():
    root = Path.home() / ".npm/_npx"
    if not root.is_dir():
        return ""
    versions = set()
    for manifest in root.glob("*/node_modules/@deepseek-ai/dsh/package.json"):
        try:
            version = json.loads(manifest.read_text()).get("version")
        except (ValueError, OSError):
            continue
        if isinstance(version, str) and version:
            versions.add(version)
    return versions.pop() if len(versions) == 1 else ""


def _inspect_target(target_id, cfg):
    unit = cfg["unit"]
    port = cfg["port"]
    active_state, enabled = _systemd_state(unit)
    is_active = active_state == "active"
    is_failed = active_state == "failed"

    listening = False
    http_state = "down"
    if is_active:
        listening, http_state = _probe_port(port)
        state = http_state if http_state in ("ready", "auth") else "starting"
    elif is_failed:
        state = "failed"
    else:
        # Check if something is still listening on the port externally.
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.15):
                listening = True
        except OSError:
            listening = False
        state = "stopped"

    return {
        "id": target_id,
        "label": cfg["label"],
        "detail": cfg["detail"],
        "kind": cfg["kind"],
        "port": port,
        "unit": unit,
        "color": cfg["color"],
        "sshHost": cfg.get("ssh_host", ""),
        "managedService": cfg.get("service") is not None,
        "active": is_active,
        "enabled": enabled,
        "listening": listening,
        "state": state,
    }


def cmd_status():
    if load_runtime is None or targets is None:
        _emit({"ok": False, "configured": False, "error": f"dsh_config unavailable: {IMPORT_ERROR}", "targets": []})
    try:
        runtime = load_runtime()
        configured = targets(runtime)
    except Exception as exc:
        _emit({"ok": False, "configured": False, "error": str(exc), "targets": []})

    ordered_ids = list(configured.keys())
    with ThreadPoolExecutor(max_workers=max(1, len(ordered_ids))) as pool:
        futures = {tid: pool.submit(_inspect_target, tid, configured[tid]) for tid in ordered_ids}
        items = [futures[tid].result() for tid in ordered_ids]

    _emit({
        "ok": True,
        "configured": True,
        "version": _installed_version(),
        "targets": items,
    })


def _reduced_token(value):
    if not value or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in value):
        return None
    if value.startswith("//") or "://" in value or urllib.parse.urlsplit(value).scheme:
        parsed = urllib.parse.urlsplit(value)
        if parsed.scheme != "http" or parsed.username or parsed.password:
            return None
        if parsed.hostname not in ("localhost", "127.0.0.1"):
            return None
        tokens = urllib.parse.parse_qs(parsed.query).get("token")
        if not tokens or not tokens[0]:
            return None
        value = tokens[0]
    if not value or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in value):
        return None
    return value


def _token_accepted(port, token):
    url = f"http://127.0.0.1:{port}/?" + urllib.parse.urlencode({"token": token})
    request = urllib.request.Request(url, method="GET")

    class _NoRedirects(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None

    opener = urllib.request.build_opener(_NoRedirects)
    try:
        with opener.open(request, timeout=5) as response:
            return response.status
    except urllib.error.HTTPError as exc:
        return exc.code


def cmd_login(target_id):
    if load_runtime is None or targets is None:
        _emit({"ok": False, "message": "DSH Menu is not installed."}, 1)
    try:
        configured = targets(load_runtime())
    except Exception as exc:
        _emit({"ok": False, "message": str(exc)}, 1)

    if target_id not in configured or target_id == "local":
        _emit({"ok": False, "message": "Token login is only available for remote targets."}, 1)

    entered = sys.stdin.read().strip()
    if not entered:
        _emit({"ok": False, "message": "Enter a login token or localhost login URL."}, 1)

    token = _reduced_token(entered)
    if token is None:
        _emit({"ok": False, "message": "That does not look like a DSH login token."}, 1)

    cfg = configured[target_id]
    label, port = cfg["label"], cfg["port"]

    # Ensure tunnel/service is started first via dsh-control.
    control = str(LOCAL_BIN / "dsh-control")
    started = subprocess.run([control, target_id, "start"], capture_output=True, text=True, check=False)
    if started.returncode != 0:
        msg = (started.stderr or "").strip() or f"Could not start {label}."
        _emit({"ok": False, "message": msg}, 1)

    try:
        status = _token_accepted(port, token)
    except (urllib.error.URLError, OSError):
        _emit({"ok": False, "message": f"Could not reach DSH on {label} (port {port}). Check Logs."}, 1)

    if status // 100 == 3:
        subprocess.Popen(
            [str(LOCAL_BIN / "dsh-webapp"), target_id, token],
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        _emit({"ok": True, "message": f"{label} login opened."})
    if status == 401:
        _emit({"ok": False, "message": f"{label}: token rejected. Copy a fresh token and try again."}, 1)
    _emit({"ok": False, "message": f"Could not reach DSH on {label} (port {port}). Check Logs."}, 1)


def cmd_action(target_id, action):
    allowed = {"start", "stop", "open", "logs", "enable", "disable", "update", "stop-service", "service-logs"}
    if action not in allowed:
        _emit({"ok": False, "message": f"Unsupported action: {action}"}, 1)

    control = str(LOCAL_BIN / "dsh-control")
    if action in ("logs", "service-logs"):
        # Detach terminal launch so the bridge returns immediately.
        subprocess.Popen(
            [control, target_id, action],
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        _emit({"ok": True, "message": f"Opened logs for {target_id}."})

    res = subprocess.run([control, target_id, action], capture_output=True, text=True, check=False)
    if res.returncode != 0:
        msg = (res.stderr or res.stdout or "").strip() or f"Action '{action}' failed for {target_id}."
        _emit({"ok": False, "message": msg}, 1)
    _emit({"ok": True, "message": (res.stdout or "").strip()})


def main():
    if len(sys.argv) < 2:
        _emit({"ok": False, "message": "Usage: dsh_bridge.py status | action TARGET ACTION | login TARGET"}, 1)
    cmd = sys.argv[1]
    if cmd == "status":
        cmd_status()
    elif cmd == "login" and len(sys.argv) == 3:
        cmd_login(sys.argv[2])
    elif cmd == "action" and len(sys.argv) == 4:
        cmd_action(sys.argv[2], sys.argv[3])
    else:
        _emit({"ok": False, "message": "Invalid arguments"}, 1)


if __name__ == "__main__":
    main()
