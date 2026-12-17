"""Authenticated last-tab lifecycle: closing the final console page stops local services."""
from __future__ import annotations

import hmac
import json
import logging
import os
import secrets
import socket
import subprocess
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs

from fastapi import HTTPException, Request

log = logging.getLogger("wechat-addons.lifecycle")


def port_active(port: int) -> bool:
    with socket.socket() as sock:
        sock.settimeout(.5)
        return sock.connect_ex(("127.0.0.1", int(port))) == 0


def verified_main_pid(home: Path, port: int):
    """Return only the PID whose executable is exactly this installation's main EXE."""
    if os.name != "nt":
        raise RuntimeError("整套后台联动退出目前仅支持 Windows 本机中控")
    if not port_active(port):
        return None
    expected = (home / "HID中控.exe").resolve()
    script = (
        f"$c=Get-NetTCPConnection -LocalPort {int(port)} -State Listen -ErrorAction Stop | Select-Object -First 1;"
        "$p=Get-Process -Id $c.OwningProcess -ErrorAction Stop;"
        "if($p.Path -ine $env:HID_EXPECTED_MAIN_EXE){exit 3};"
        "[PSCustomObject]@{PID=[int]$c.OwningProcess}|ConvertTo-Json -Compress"
    )
    env = dict(os.environ)
    env["HID_EXPECTED_MAIN_EXE"] = str(expected)
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
        capture_output=True, text=True, encoding="utf8", errors="replace", timeout=12, env=env,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if result.returncode:
        raise RuntimeError("主程序进程路径校验失败，未执行退出")
    data = json.loads(result.stdout.strip() or "{}")
    pid = int(data.get("PID", 0))
    if pid <= 0:
        raise RuntimeError("未找到经路径校验的主程序进程")
    return pid


def stop_main_process(home: Path, main_url: str) -> None:
    port = int(main_url.rsplit(":", 1)[-1])
    pid = verified_main_pid(home, port)
    if pid is None:
        return
    result = subprocess.run(
        ["taskkill.exe", "/PID", str(pid), "/T", "/F"],
        capture_output=True, text=True, encoding="utf8", errors="replace", timeout=12,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if result.returncode:
        raise RuntimeError("主程序退出失败：" + (result.stderr or result.stdout).strip()[:160])
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if not port_active(port):
            log.info("verified HID main process stopped: pid=%s", pid)
            return
        time.sleep(.15)
    raise RuntimeError("主程序仍在监听，未确认退出")


async def body_credentials(request: Request):
    raw = await request.body()
    if len(raw) > 4096:
        raise HTTPException(400, "页面登记内容过长")
    values = parse_qs(raw.decode("utf8"), keep_blank_values=True)
    return values.get("tab_id", [""])[0], values.get("token", [""])[0]


class LifecycleManager:
    def __init__(self, home: Path, main_url: str, close_grace=6.0, stale_after=180.0, stop_main=None):
        self.home = Path(home)
        self.main_url = main_url
        self.close_grace = float(close_grace)
        self.stale_after = float(stale_after)
        self.stop_main = stop_main or (lambda: stop_main_process(self.home, self.main_url))
        self.tabs = {}
        self.lock = threading.RLock()
        self.server = None
        self.stopping = False
        self.last_error = ""

    def bind_server(self, server) -> None:
        self.server = server

    def _prune(self, now):
        for key in [k for k, v in self.tabs.items() if now - v["last"] > self.stale_after]:
            self.tabs.pop(key, None)

    def _active_locked(self, now):
        self._prune(now)
        return [k for k, v in self.tabs.items() if not v["closing"]]

    def register_tab(self):
        with self.lock:
            now = time.monotonic()
            self._prune(now)
            tab_id = secrets.token_urlsafe(18)
            token = secrets.token_urlsafe(32)
            self.tabs[tab_id] = {"token": token, "last": now, "closing": False}
            self.last_error = ""
            return {"ok": True, "tab_id": tab_id, "token": token,
                    "heartbeat_seconds": 15, "close_grace_seconds": self.close_grace,
                    "active_tabs": len(self._active_locked(now))}

    def _lookup_locked(self, tab_id, token):
        item = self.tabs.get(tab_id)
        if not item or not hmac.compare_digest(str(item["token"]), str(token)):
            raise HTTPException(403, "页面登记无效，请刷新中控")
        return item

    def heartbeat(self, tab_id, token):
        with self.lock:
            item = self._lookup_locked(tab_id, token)
            item["last"] = time.monotonic()
            item["closing"] = False
            return {"ok": True, "active_tabs": len(self._active_locked(item["last"])),
                    "shutdown_pending": self.stopping}

    def close_tab(self, tab_id, token):
        with self.lock:
            item = self._lookup_locked(tab_id, token)
            item["last"] = time.monotonic()
            item["closing"] = True
            timer = threading.Timer(self.close_grace, self._shutdown_if_orphaned)
            timer.daemon = True
            timer.start()
            return {"ok": True, "pending": True, "close_grace_seconds": self.close_grace}

    def status(self):
        with self.lock:
            return {"ok": True, "active_tabs": len(self._active_locked(time.monotonic())),
                    "registered_tabs": len(self.tabs), "stopping": self.stopping,
                    "last_error": self.last_error, "mode": "last_tab_close"}

    def _shutdown_if_orphaned(self):
        with self.lock:
            if self.stopping or not self.tabs or self._active_locked(time.monotonic()):
                return
            self.stopping = True
        threading.Thread(target=self._stop_all, name="hid-last-tab-shutdown", daemon=True).start()

    def _stop_all(self):
        try:
            # Stop the verified main process first, then gracefully stop this Uvicorn server.
            self.stop_main()
            if self.server is not None:
                self.server.should_exit = True
            log.info("last console tab closed; verified backend shutdown completed")
        except Exception as exc:
            with self.lock:
                self.last_error = str(exc)[:180]
                self.stopping = False
            log.exception("last-tab shutdown aborted")

    def install(self, app, require_admin):
        @app.post("/api/lifecycle/register")
        def register(request: Request):
            require_admin(request)
            return self.register_tab()

        @app.post("/api/lifecycle/heartbeat")
        async def heartbeat(request: Request):
            tab_id, token = await body_credentials(request)
            return self.heartbeat(tab_id, token)

        @app.post("/api/lifecycle/closing")
        async def closing(request: Request):
            tab_id, token = await body_credentials(request)
            return self.close_tab(tab_id, token)

        @app.get("/api/lifecycle/status")
        def status(request: Request):
            require_admin(request)
            return self.status()
