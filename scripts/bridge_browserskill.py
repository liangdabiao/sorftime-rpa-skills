"""Transport adapter: replace the old kimi-webbridge (a local HTTP daemon on
127.0.0.1:10086) with BrowserSkill (bsk).

bsk drives the user's real, already-logged-in browser through a browser
extension, so login state (cookies + origin) is reused for free — no injected
cookies, no daemon process, no port permissions needed.

This module is imported by each sorftime skill's ``common.py`` as::

    from bridge_browserskill import call, evaluate, session_stop

The ``call`` / ``evaluate`` signatures and return shapes are kept
byte-compatible with the old bridge so the per-skill scraping logic does not
need to change:

* ``call(action, args, session)`` -> ``{"ok": bool, "data": ...}``
* legacy ``evaluate`` returned ``{"type": "string", "value": "<json>"}`` inside
  ``data``; this adapter reproduces that exact shape so the existing
  ``common.evaluate`` wrapper keeps working unchanged.
"""

import atexit
import json
import os
import subprocess

BSK = os.environ.get("BSK_BIN", "bsk")
_SESSIONS = {}  # session name -> bsk session id (lazy-started)


def _bsk(args, timeout=60):
    cmd = [BSK] + list(args)
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError as e:
        raise RuntimeError(
            "bsk CLI not found. Install it (https://github.com/Tencent/BrowserSkill) "
            "and put it on PATH, or set the BSK_BIN env var. Original error: %s" % e
        )


def _start(name):
    p = _bsk(["session", "start", "--json"], timeout=60)
    try:
        sid = json.loads(p.stdout)["session_id"]
    except Exception:
        raise RuntimeError(
            "bsk session start failed:\n" + (p.stderr or p.stdout or "(no output)")
        )
    _SESSIONS[name] = sid
    return sid


def _sid(session):
    return _SESSIONS.get(session) or _start(session)


def _timeout_from(args, default):
    raw = args.get("timeout")
    if isinstance(raw, (int, float)):
        return int(raw)
    return default


def call(action, args, session):
    """Mirror the old bridge's ``call`` contract.

    Returns ``{"ok": bool, "data": ...}``. For ``evaluate``, ``data`` is
    ``{"type": "string", "value": <json text>}`` so legacy callers work.
    """
    sid = _sid(session)
    if action == "navigate":
        url = args.get("url", "")
        p = _bsk(
            ["navigate", url, "--session", sid,
             "--wait-until", "load", "--timeout", "30s"],
            timeout=_timeout_from(args, 30),
        )
        return {"ok": p.returncode == 0}
    if action == "evaluate":
        code = args.get("code", "")
        p = _bsk(
            ["evaluate", code, "--session", sid, "--timeout", "30s"],
            timeout=_timeout_from(args, 120),
        )
        out = (p.stdout or "").strip()
        if p.returncode != 0:
            return {"ok": False, "error": {"message": (p.stderr or out)}}
        return {"ok": True, "data": {"type": "string", "value": out}}
    if action == "screenshot":
        path = args.get("path", "")
        p = _bsk(["screenshot", "--session", sid, "--out", path], timeout=60)
        return {"ok": p.returncode == 0}
    if action in ("close_session", "session_stop"):
        return session_stop(session)
    return {"ok": False, "error": {"message": "unknown action: %s" % action}}


def evaluate(code, session):
    """Convenience wrapper identical to the legacy ``common.evaluate`` shape."""
    res = call("evaluate", {"code": code}, session)
    if not res.get("ok"):
        return {"_error": res.get("error", {}).get("message", "unknown")}
    data = res["data"]
    if isinstance(data, dict) and data.get("type") == "string":
        try:
            return json.loads(data["value"])
        except Exception:
            return {"raw": data.get("value")}
    return data


def session_stop(name=None):
    """Stop a named session, or all sessions if ``name`` is None."""
    if name is None:
        for sid in set(_SESSIONS.values()):
            _bsk(["session", "stop", sid], timeout=30)
        _SESSIONS.clear()
        return {"ok": True}
    sid = _SESSIONS.pop(name, None)
    if sid:
        _bsk(["session", "stop", sid], timeout=30)
    return {"ok": True}


atexit.register(session_stop)
