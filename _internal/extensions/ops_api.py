# -*- coding: utf-8 -*-
"""HID 全局人工总闸与今日运行中心。

只写独立 ops_ext.db；主程序配置只能通过用户当前会话调用官方 API 修改。
转人工后不改变设备 control_mode，不伪造取消结果，不自动恢复旧任务。
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel

HOME = Path(__file__).resolve().parents[2]
DATA = HOME / "data"
APP_DB = Path(os.environ.get("HID_APP_DB", str(DATA / "app.db")))
OPS_DB = Path(os.environ.get("HID_OPS_DB", str(DATA / "ops_ext.db")))
PUBLISH_DB = Path(os.environ.get("HID_PUBLISH_DB", str(DATA / "publish_ext.db")))
ADDON_DB = Path(os.environ.get("HID_ADDON_DB", str(DATA / "wechat_addons.db")))
MAIN = os.environ.get("HID_MAIN_URL", "http://127.0.0.1:8787").rstrip("/")

app = FastAPI(title="HID operations guard", docs_url=None, redoc_url=None, openapi_url=None)
STATE_LOCK = threading.RLock()


def iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def db() -> sqlite3.Connection:
    conn = sqlite3.connect(str(OPS_DB), timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("pragma busy_timeout=15000")
    return conn


def readonly(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=8)
    conn.row_factory = sqlite3.Row
    return conn


def init_storage() -> None:
    OPS_DB.parent.mkdir(parents=True, exist_ok=True)
    with db() as conn:
        conn.executescript(
            """
            create table if not exists ops_state(
              id integer primary key check(id=1),
              mode text not null check(mode in ('auto','manual')),
              revision integer not null default 0,
              main_sync text not null default 'not_run',
              detail text not null default '',
              updated_at text not null
            );
            create table if not exists ops_events(
              id integer primary key autoincrement,
              action text not null,
              from_mode text not null,
              to_mode text not null,
              detail text not null default '',
              created_at text not null
            );
            """
        )
        conn.execute(
            "insert or ignore into ops_state(id,mode,revision,main_sync,detail,updated_at) values(1,'auto',0,'not_run','',?)",
            (iso(),),
        )


def raw_state() -> dict:
    with db() as conn:
        row = conn.execute("select * from ops_state where id=1").fetchone()
    return dict(row)


def public_state() -> dict:
    row = raw_state()
    row["manual"] = row["mode"] == "manual"
    row["schedule"] = {
        "enabled": False,
        "status": "draft_pending",
        "note": "定时自动化待后续制定；当前不会按时间触发任何任务。",
    }
    row["read_only_monitoring"] = True
    row["phone_actions_allowed"] = not row["manual"]
    return row


def is_manual() -> bool:
    """后台写通道 fail-closed：状态不可读时按人工暂停处理。"""
    try:
        return raw_state()["mode"] == "manual"
    except Exception:
        return True


def require_auto() -> None:
    if is_manual():
        raise HTTPException(409, "当前为全局转人工，所有自动执行和手机写动作均暂停")


def write_state(mode: str, main_sync: str, detail: str) -> None:
    with db() as conn:
        conn.execute(
            "update ops_state set mode=?,main_sync=?,detail=?,revision=revision+1,updated_at=? where id=1",
            (mode, main_sync, detail, iso()),
        )


def event(action: str, old: str, new: str, detail: str) -> None:
    with db() as conn:
        conn.execute(
            "insert into ops_events(action,from_mode,to_mode,detail,created_at) values(?,?,?,?,?)",
            (action, old, new, detail[:1000], iso()),
        )


def main_call(path: str, cookie: str, method: str = "GET", payload: dict | None = None) -> dict:
    data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        MAIN + path,
        data=data,
        method=method,
        headers={"Cookie": cookie, "Content-Type": "application/json"},
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=15) as res:
            raw = res.read() or b"{}"
        value = json.loads(raw)
        return value if isinstance(value, dict) else {"result": value}
    except urllib.error.HTTPError as exc:
        try:
            detail = json.loads(exc.read() or b"{}").get("detail", str(exc))
        except Exception:
            detail = str(exc)
        raise RuntimeError("主程序 %s：%s" % (exc.code, detail)) from exc
    except Exception as exc:
        raise RuntimeError("主程序连接失败：%s" % exc) from exc


def pause_main_automation(cookie: str) -> list[str]:
    """逐项同步主程序；任何失败都保留人工状态并明确报告。"""
    errors = []
    steps = [
        ("平台总闸", "/api/admin/platform-gate", "PUT", {"active_platform": "paused", "strict_mutex": True}),
        ("主程序任务", "/api/admin/pause-all", "POST", {}),
    ]
    for name, path, method, payload in steps:
        try:
            main_call(path, cookie, method, payload)
        except Exception as exc:
            errors.append(name + "：" + str(exc))
    try:
        recruiting = main_call("/api/admin/recruiting", cookie)
        recruiting["enabled"] = False
        main_call("/api/admin/recruiting", cookie, "PUT", recruiting)
    except Exception as exc:
        errors.append("AI 自动接待：" + str(exc))
    return errors


def pause_extension_jobs() -> list[str]:
    """把未开始的扩展任务落到持久化暂停态，防止结束后自动补跑。"""
    errors = []
    if PUBLISH_DB.exists():
        try:
            conn = sqlite3.connect(str(PUBLISH_DB), timeout=15)
            conn.row_factory = sqlite3.Row
            with conn:
                rows = list(conn.execute("select job_id from publish_jobs where state='queued'"))
                stamp = iso()
                for row in rows:
                    reason = "全局转人工，执行前暂停；不会自动补跑，请人工复核"
                    conn.execute(
                        """update publish_jobs set state='review',claimed_at='',error=?,finished_at=?,updated_at=?
                           where job_id=? and state='queued'""",
                        (reason, stamp, stamp, row["job_id"]),
                    )
                    conn.execute(
                        "insert into publish_events(job_id,from_state,to_state,detail,created_at) values(?,?,?,?,?)",
                        (row["job_id"], "queued", "review", reason, stamp),
                    )
            conn.close()
        except Exception as exc:
            errors.append("抖红排程暂停：" + str(exc))
    if ADDON_DB.exists():
        try:
            conn = sqlite3.connect(str(ADDON_DB), timeout=15)
            conn.row_factory = sqlite3.Row
            with conn:
                conn.execute(
                    """update group_tasks set status='paused',next_run_at='',last_error=?,updated_at=?
                       where status='waiting' and command_id is null""",
                    ("全局转人工，需人工核对后恢复", iso()),
                )
                for key in ("campaign_schedule", "group_join"):
                    row = conn.execute("select value from meta where key=?", (key,)).fetchone()
                    if not row:
                        continue
                    try:
                        cfg = json.loads(row["value"])
                    except Exception:
                        continue
                    if isinstance(cfg, dict):
                        cfg["enabled"] = False
                        if key == "campaign_schedule":
                            cfg["next_run"] = ""
                            cfg["window_end"] = ""
                        conn.execute(
                            "insert into meta(key,value) values(?,?) on conflict(key) do update set value=excluded.value",
                            (key, json.dumps(cfg, ensure_ascii=False)),
                        )
            conn.close()
        except Exception as exc:
            errors.append("微信扩展暂停：" + str(exc))
    return errors


class ConfirmIn(BaseModel):
    confirm: str


@app.get("/state")
def get_state(request: Request):
    return {"ok": True, **public_state()}


@app.post("/manual")
def enter_manual(body: ConfirmIn, request: Request):
    if body.confirm != "确认转人工":
        raise HTTPException(400, "请输入确认转人工")
    with STATE_LOCK:
        old = raw_state()["mode"]
        write_state("manual", "syncing", "本地扩展已立即停止领取新任务")
        if old != "manual":
            event("enter_manual", old, "manual", "全局转人工；保留只读监控")
        cookie = request.headers.get("Cookie", "")
        errors = pause_extension_jobs()
        errors.extend(pause_main_automation(cookie))
        detail = "；".join(errors) if errors else "主程序任务、平台闸、AI 接待及未开始扩展任务已同步暂停"
        write_state("manual", "partial" if errors else "ok", detail)
        event("manual_sync", "manual", "manual", detail)
    return {
        "ok": not errors,
        **public_state(),
        "errors": errors,
        "note": "转人工已生效；主程序同步失败项必须人工核查，不能视为全部暂停成功。",
    }


@app.post("/resume")
def leave_manual(body: ConfirmIn, request: Request):
    if body.confirm != "确认结束转人工":
        raise HTTPException(400, "请输入确认结束转人工")
    with STATE_LOCK:
        old = raw_state()["mode"]
        detail = "仅结束全局人工锁；主平台闸保持暂停、AI 接待保持关闭，请逐项核对后人工恢复"
        write_state("auto", "held", detail)
        if old != "auto":
            event("leave_manual", old, "auto", detail)
    return {"ok": True, **public_state(), "note": detail}


def scalar(conn: sqlite3.Connection, sql: str, default: Any = 0) -> Any:
    try:
        row = conn.execute(sql).fetchone()
        return row[0] if row is not None else default
    except Exception:
        return default


def setting(conn: sqlite3.Connection, key: str) -> dict:
    try:
        row = conn.execute("select value from settings where key=?", (key,)).fetchone()
        value = json.loads(row[0]) if row else {}
        return value if isinstance(value, dict) else {}
    except Exception:
        return {}


@app.get("/overview")
def overview(request: Request):
    with readonly(APP_DB) as conn:
        devices = [dict(row) for row in conn.execute(
            """select id,name,enabled,control_mode,profile_id,account_key,
                      phone_last_seen,esp_last_seen from devices order by id"""
        )]
        gate = setting(conn, "platform_gate")
        recruiting = setting(conn, "recruiting")
        counts = {
            "devices": scalar(conn, "select count(*) from devices"),
            "manual_devices": scalar(conn, "select count(*) from devices where control_mode='manual'"),
            "inbox_queued": scalar(conn, "select count(*) from inbox_items where status='queued'"),
            "inbox_manual": scalar(conn, "select count(*) from inbox_items where status in ('manual','failed')"),
            "open_reviews": scalar(conn, """select count(*) from inbox_items i left join hid_u2_review r on i.id=r.inbox_id
                where i.status in ('manual','failed') and coalesce(r.decision,'')=''"""),
            "commands_waiting": scalar(conn, "select count(*) from commands where status in ('queued','delivered')"),
            "assignments_running": scalar(conn, "select count(*) from assignments where status in ('pending','running')"),
            "campaigns_active": scalar(conn, "select count(*) from campaigns where status='active'"),
            "drafts_review": scalar(conn, "select count(*) from content_drafts where status in ('draft','media_ready','review')"),
        }
    publish = {"unknown": 0, "active": 0, "queued": 0, "simulated": 0, "verified": 0}
    if PUBLISH_DB.exists():
        with readonly(PUBLISH_DB) as conn:
            for key, states in {
                "unknown": ("unknown", "review"),
                "active": ("preparing", "ready_to_publish", "publishing", "verifying"),
                "queued": ("queued",),
                "simulated": ("simulated",),
                "verified": ("verified",),
            }.items():
                marks = ",".join("?" for _ in states)
                try:
                    publish[key] = conn.execute(
                        "select count(*) from publish_jobs where state in (%s)" % marks, states
                    ).fetchone()[0]
                except Exception:
                    pass
    group = {"waiting": 0, "running": 0, "paused": 0}
    if ADDON_DB.exists():
        with readonly(ADDON_DB) as conn:
            try:
                rows = conn.execute("select status,count(*) n from group_tasks group by status").fetchall()
                for row in rows:
                    if row["status"] in group:
                        group[row["status"]] = row["n"]
            except Exception:
                pass
    return {
        "ok": True,
        "ops": public_state(),
        "platform_gate": gate.get("active_platform", "unknown"),
        "recruiting_enabled": bool(recruiting.get("enabled", False)),
        "devices": devices,
        "counts": counts,
        "publish": publish,
        "group": group,
        "schedule": {"enabled": False, "status": "draft_pending", "items": []},
        "server_time": iso(),
    }


@app.get("/events")
def events(request: Request, limit: int = 30):
    limit = max(1, min(100, int(limit)))
    with db() as conn:
        rows = [dict(row) for row in conn.execute(
            "select * from ops_events order by id desc limit ?", (limit,)
        )]
    return {"ok": True, "items": rows}


init_storage()
