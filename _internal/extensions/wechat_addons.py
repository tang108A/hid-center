# -*- coding: utf-8 -*-
"""HID 当前运行版的独立扩展：进群 + 定时群发。

只新增这两项，不替换中控主程序，不修改主库结构。
浏览器使用现有 hid_session 鉴权；后台执行通过现有 admin API 下发。
"""
from __future__ import annotations

import json
import logging
import os
import random
import sqlite3
import sys
import threading
import traceback
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Optional


def _startup_excepthook(exc_type, exc_value, exc_traceback):
    try:
        target = Path(__file__).resolve().parents[2] / "data" / "wechat_addons_startup.log"
        target.write_text("".join(traceback.format_exception(exc_type, exc_value, exc_traceback)), encoding="utf-8")
    except Exception:
        pass


sys.excepthook = _startup_excepthook

RUNTIME_DEPS = Path(__file__).resolve().parents[2] / "python_deps"
if RUNTIME_DEPS.is_dir():
    sys.path.insert(0, str(RUNTIME_DEPS))

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

HOME = Path(__file__).resolve().parents[2]
APP_DB = HOME / "data" / "app.db"
ADDON_DB = HOME / "data" / "wechat_addons.db"
LOG_FILE = HOME / "data" / "wechat_addons.log"
MAIN = os.environ.get("HID_MAIN_URL", "http://127.0.0.1:8787").rstrip("/")
PORT = int(os.environ.get("HID_ADDON_PORT", "8788"))

logging.basicConfig(
    filename=str(LOG_FILE), level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s", encoding="utf-8",
)
log = logging.getLogger("wechat-addons")

SCHED_DEFAULT = {
    "enabled": False, "dry_run": True, "mode": "daily",
    "start_time": "21:00", "interval_min": 120, "duration_hours": 6,
    "repeat_daily": True, "payload": {}, "next_run": "", "window_end": "",
    "last_run": "", "last_result": "",
}
GROUP_DEFAULT = {
    "enabled": False, "listen_codes": False, "codes": ["8877进群"],
    "first_delay_minutes": 30, "batch_size": 5, "batch_gap_minutes": 180,
    "daily_cap": 10, "card_timeout_sec": 90,
    "join_gap_sec_min": 20, "join_gap_sec_max": 60,
    "after_join": {"mute": True, "collapse": False, "save_contacts": True},
    "devices": [],
}


def iso(dt: datetime) -> str:
    return dt.replace(microsecond=0).isoformat()


def parse_dt(value: Any) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(str(value or "").replace("Z", "+00:00")).replace(tzinfo=None)
    except Exception:
        return None


def addon_db() -> sqlite3.Connection:
    db = sqlite3.connect(ADDON_DB, timeout=15)
    db.row_factory = sqlite3.Row
    return db


def app_db() -> sqlite3.Connection:
    db = sqlite3.connect(APP_DB.as_uri() + "?mode=ro", uri=True, timeout=10)
    db.row_factory = sqlite3.Row
    return db


def init_db() -> None:
    with addon_db() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS group_tasks (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          device_id INTEGER NOT NULL,
          contact TEXT NOT NULL,
          source_inbox_id INTEGER,
          status TEXT NOT NULL DEFAULT 'paused',
          next_run_at TEXT,
          day TEXT NOT NULL DEFAULT '',
          day_count INTEGER NOT NULL DEFAULT 0,
          batch_done INTEGER NOT NULL DEFAULT 0,
          joined INTEGER NOT NULL DEFAULT 0,
          already INTEGER NOT NULL DEFAULT 0,
          failed INTEGER NOT NULL DEFAULT 0,
          error_streak INTEGER NOT NULL DEFAULT 0,
          command_id INTEGER,
          started_at TEXT,
          last_error TEXT NOT NULL DEFAULT '',
          created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL
        );
        CREATE UNIQUE INDEX IF NOT EXISTS ux_group_inbox
          ON group_tasks(device_id, source_inbox_id) WHERE source_inbox_id IS NOT NULL;
        CREATE INDEX IF NOT EXISTS ix_group_due ON group_tasks(status, next_run_at);
        """)
        row = db.execute("SELECT value FROM meta WHERE key='last_inbox_id'").fetchone()
        if row is None:
            with app_db() as main_db:
                last = main_db.execute("SELECT COALESCE(MAX(id),0) FROM inbox_items").fetchone()[0]
            db.execute("INSERT INTO meta(key,value) VALUES('last_inbox_id',?)", (str(last),))


def old_setting(key: str) -> dict:
    try:
        with app_db() as db:
            row = db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        value = json.loads(row[0]) if row else {}
        return value if isinstance(value, dict) else {}
    except Exception:
        return {}


def get_cfg(key: str, default: dict) -> dict:
    with addon_db() as db:
        row = db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        if row:
            try:
                saved = json.loads(row[0])
                if isinstance(saved, dict):
                    return {**default, **saved}
            except Exception:
                pass
        cfg = json.loads(json.dumps(default))
        old = old_setting(key)
        if old:
            cfg.update(old)
        # 旧配置只继承内容和节奏，绝不能继承“自动执行/真实发送”。
        cfg["enabled"] = False
        cfg["next_run"] = "" if key == "campaign_schedule" else cfg.get("next_run", "")
        if key == "campaign_schedule":
            cfg["dry_run"] = True
            cfg["window_end"] = ""
        if key == "group_join":
            cfg["listen_codes"] = False
            cfg.setdefault("after_join", {})["collapse"] = False
        put_cfg(key, cfg)
        return cfg


def put_cfg(key: str, cfg: dict) -> None:
    raw = json.dumps(cfg, ensure_ascii=False)
    with addon_db() as db:
        db.execute("INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, raw))


def schedule_cfg() -> dict:
    return get_cfg("campaign_schedule", SCHED_DEFAULT)


def group_cfg() -> dict:
    cfg = get_cfg("group_join", GROUP_DEFAULT)
    cfg["after_join"] = dict(mute=True,collapse=True,save_contacts=True)
    return cfg


def require_browser_admin(request: Request) -> None:
    cookie = request.headers.get("Cookie", "")
    if "hid_session=" not in cookie:
        raise HTTPException(401, "未登录")
    req = urllib.request.Request(MAIN + "/api/auth/me", headers={"Cookie": cookie})
    try:
        # 主程序只监听本机回环地址；系统代理可能让 pythonw 的鉴权请求无法到达 8787。
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=5) as res:
            if res.status != 200:
                raise HTTPException(401, "未登录")
    except urllib.error.HTTPError as exc:
        raise HTTPException(401, "登录已过期") from exc
    except Exception as exc:
        log.exception("main auth connection failed")
        raise HTTPException(503, "中控主程序连接失败") from exc


# 本文件在构建时合入微信扩展
from starlette.concurrency import run_in_threadpool
from fastapi.middleware.trustedhost import TrustedHostMiddleware

def wechat_active():
    if ops_api.is_manual():
        return False
    with app_db() as db:
        row=db.execute("select value from settings where key='platform_gate'").fetchone()
    try:
        return bool(row and json.loads(row[0]).get("active_platform")=="wechat")
    except (ValueError,AttributeError):
        return False

class MainClient:
    """只在用户明确启用任务时保留其内存会话，不保存密码、不自动登录。"""
    def __init__(self):
        self.sessions={}
        self.lock=threading.Lock()

    def authorize(self, kind, request):
        with self.lock:
            self.sessions[kind]=request.cookies["hid_session"]

    def call(self,path,method="GET",payload=None):
        kind="schedule" if path.endswith("/campaigns") else "group"
        with self.lock:
            sid=self.sessions.get(kind)
            if not sid:
                raise RuntimeError("请在中控重新启用任务以授权当前会话")
            if ops_api.is_manual():
                raise RuntimeError("全局转人工中，禁止下发任何手机动作")
            if not wechat_active():
                raise RuntimeError("当前总闸未切到微信")
            ids=payload["device_ids"] if kind=="schedule" else [int(path.split("/")[-2])]
            if not ids or not all(device_ready(i)[0] for i in ids):
                raise RuntimeError("设备已切换或暂不可用")
            data=json.dumps(payload,ensure_ascii=False).encode()
            req=urllib.request.Request(MAIN+path,data=data,method=method,
                headers={"Cookie":"hid_session="+sid,"Content-Type":"application/json"})
            try:
                with urllib.request.urlopen(req,timeout=20) as res:
                    return json.loads(res.read() or b"{}")
            except urllib.error.HTTPError as exc:
                if exc.code in (401,403):
                    self.sessions.pop(kind,None)
                    raise RuntimeError("会话失效，请重新登录并启用任务") from exc
                raise RuntimeError("中控 HTTP %s，请核对执行记录"%exc.code) from exc


MAIN_CLIENT = MainClient()


def _window(cfg: dict, day: datetime) -> tuple[datetime, datetime]:
    try:
        hh, mm = [int(x) for x in str(cfg.get("start_time", "21:00")).split(":")[:2]]
        if not (0 <= hh <= 23 and 0 <= mm <= 59):
            raise ValueError
    except Exception:
        hh, mm = 21, 0
    start = day.replace(hour=hh, minute=mm, second=0, microsecond=0)
    return start, start + timedelta(hours=float(cfg.get("duration_hours", 6)))


def schedule_first(cfg: dict, now: datetime) -> Optional[datetime]:
    step = timedelta(minutes=max(1, int(cfg.get("interval_min", 120))))
    if cfg.get("mode") == "interval":
        first = now + step
        end = now + timedelta(hours=float(cfg.get("duration_hours", 6)))
        cfg["window_end"] = iso(end)
        return first if first <= end else None
    start, end = _window(cfg, now)
    if now < start:
        yesterday=start-timedelta(days=1)
        if now>end-timedelta(days=1):return start
        start,end=yesterday,end-timedelta(days=1)
    if now <= end:
        slots = int((now - start).total_seconds() // step.total_seconds()) + 1
        nxt = start + slots * step
        if nxt <= end:
            return nxt
    if cfg.get("repeat_daily", True):
        return start + timedelta(days=1)
    return None


def schedule_advance(cfg: dict, fired: datetime) -> Optional[datetime]:
    step = timedelta(minutes=max(1, int(cfg.get("interval_min", 120))))
    nxt = fired + step
    if cfg.get("mode") == "interval":
        end = parse_dt(cfg.get("window_end"))
        return nxt if end and nxt <= end else None
    start, end = _window(cfg, fired)
    if fired<start:start,end=start-timedelta(days=1),end-timedelta(days=1)
    if nxt <= end:
        return nxt
    if cfg.get("repeat_daily", True):
        return start + timedelta(days=1)
    return None


def selected_alive_devices(payload: dict) -> list[int]:
    ids = []
    for item in payload.get("device_ids") or []:
        try:
            ids.append(int(item))
        except Exception:
            pass
    if not ids:
        return []
    return [i for i in dict.fromkeys(ids) if device_ready(i)[0]]


def fire_schedule(cfg: dict) -> str:
    payload = cfg.get("payload") or {}
    if ops_api.is_manual():
        return "manual"
    if not wechat_active():
        return "gate"
    alive = selected_alive_devices(payload)
    if not (payload.get("device_ids") or []):
        return "no-device"
    if not alive or set(alive)!=set(map(int,payload["device_ids"])):
        return "unavailable"
    with app_db() as db:
        if db.execute("SELECT COUNT(*) FROM campaigns WHERE status='active'").fetchone()[0]:
            return "busy"
    if cfg.get("dry_run", True):
        return "dry"
    allowed = {
        "title", "content", "names", "device_ids", "material_id", "send_mode",
        "search_x", "search_y", "result_x", "result_y", "send_x", "send_y",
    }
    body = {k: v for k, v in payload.items() if k in allowed}
    body["device_ids"] = alive
    body["title"] = str(body.get("title") or "定时群发")
    try:
        res = MAIN_CLIENT.call("/api/admin/campaigns", "POST", body)
        return "ok:%s" % res["id"] if res.get("id") else "error:没有收到批次编号"
    except Exception as exc:
        log.exception("campaign fire failed")
        return "error:%s" % str(exc)[:180]


def save_schedule(body: dict) -> dict:
    cfg = schedule_cfg()
    for key in ("mode", "start_time", "interval_min", "duration_hours", "repeat_daily", "dry_run"):
        if key in body:
            cfg[key] = body[key]
    if isinstance(body.get("payload"), dict):
        cfg["payload"] = body["payload"]
    cfg["mode"] = "interval" if cfg.get("mode") == "interval" else "daily"
    cfg["interval_min"] = max(1, min(10080, int(cfg.get("interval_min") or 120)))
    cfg["duration_hours"] = max(0.5, min(168, float(cfg.get("duration_hours") or 6)))
    cfg["dry_run"] = bool(cfg.get("dry_run", True))
    want = body.get("enabled")
    if want is not None:cfg.pop("slot35",None)
    if cfg.get("enabled") and want is None and not cfg["dry_run"]:
        raise HTTPException(409,"请先停用，或点击启用并确认真实群发")
    if want is True:
        ops_api.require_auto()
        if not cfg["dry_run"] and body.get("confirm_real") != "确认真实群发":
            raise HTTPException(400, "真实群发需要二次确认")
        upcoming = schedule_first(cfg, datetime.now().replace(second=0, microsecond=0))
        if upcoming is None:
            cfg["enabled"] = False
            cfg["next_run"] = ""
            put_cfg("campaign_schedule", cfg)
            raise HTTPException(400, "这个时间窗没有可执行时间，请调整开始时间或重复方式")
        cfg["enabled"] = True
        cfg["next_run"] = iso(upcoming)
    elif want is False:
        cfg["enabled"] = False
        cfg["next_run"] = ""
        cfg["window_end"] = ""
    put_cfg("campaign_schedule", cfg)
    return cfg


def group_task_dict(row: sqlite3.Row) -> dict:
    return {k: row[k] for k in row.keys()}


def list_group_tasks() -> list[dict]:
    with addon_db() as db:
        rows = db.execute("SELECT * FROM group_tasks ORDER BY id DESC LIMIT 100").fetchall()
    return [group_task_dict(r) for r in rows]


def create_group_task(device_id: int, contact: str, source_inbox_id: Optional[int], paused: bool = True) -> int:
    now = datetime.now()
    delay = int(group_cfg().get("first_delay_minutes",30))
    status = "paused" if paused else "waiting"
    with addon_db() as db:
        cur = db.execute(
            """INSERT OR IGNORE INTO group_tasks
               (device_id,contact,source_inbox_id,status,next_run_at,day,created_at,updated_at)
               VALUES(?,?,?,?,?,?,?,?)""",
            (device_id, contact.strip(), source_inbox_id, status,
             iso(now + timedelta(minutes=delay)), now.date().isoformat(), iso(now), iso(now)),
        )
        if cur.lastrowid:
            return int(cur.lastrowid)
        row = db.execute(
            "SELECT id FROM group_tasks WHERE device_id=? AND source_inbox_id=?",
            (device_id, source_inbox_id),
        ).fetchone()
        return int(row[0]) if row else 0


def save_group_config(body: dict) -> dict:
    cfg = group_cfg()
    simple = (
        "listen_codes", "codes", "first_delay_minutes", "batch_size", "batch_gap_minutes",
        "daily_cap", "card_timeout_sec", "join_gap_sec_min", "join_gap_sec_max", "devices",
    )
    for key in simple:
        if key in body:
            cfg[key] = body[key]
    if isinstance(body.get("after_join"), dict):
        cfg["after_join"] = {
            "mute": bool(body["after_join"].get("mute", True)),
            "collapse": bool(body["after_join"].get("collapse", False)),
            "save_contacts": bool(body["after_join"].get("save_contacts", True)),
        }
    cfg["listen_codes"] = bool(cfg.get("listen_codes", False))
    cfg["codes"] = [str(x).strip() for x in (cfg.get("codes") or []) if str(x).strip()][:20] or ["8877进群"]
    limits = {
        "first_delay_minutes": (0, 1440, 30), "batch_size": (1, 50, 5),
        "batch_gap_minutes": (1, 10080, 180), "daily_cap": (1, 100, 10),
        "card_timeout_sec": (30, 600, 90),
        "join_gap_sec_min": (1, 3600, 20), "join_gap_sec_max": (1, 3600, 60),
    }
    for key, (low, high, fallback) in limits.items():
        cfg[key] = max(low, min(high, int(cfg.get(key) if cfg.get(key) is not None else fallback)))
    if cfg["join_gap_sec_max"] < cfg["join_gap_sec_min"]:
        cfg["join_gap_sec_min"], cfg["join_gap_sec_max"] = cfg["join_gap_sec_max"], cfg["join_gap_sec_min"]
    cfg["devices"] = sorted({int(x) for x in (cfg.get("devices") or []) if str(x).isdigit()})
    if body.get("enabled") is True:
        ops_api.require_auto()
        if body.get("confirm_execute") != "确认进群":
            raise HTTPException(400, "启用进群需要二次确认")
        cfg["enabled"] = True
    elif body.get("enabled") is False:
        cfg["enabled"] = False
    cfg["codes"]=["8877进群"]
    cfg["after_join"]=dict(mute=True,collapse=True,save_contacts=True)
    put_cfg("group_join", cfg)
    w30.configure(APP_DB,cfg)
    return cfg


def device_ready(device_id: int) -> tuple[bool, str]:
    if not wechat_active():
        return False, "微信总闸未开启"
    with app_db() as db:
        row = db.execute(
            "SELECT enabled,control_mode,esp_last_seen,phone_last_seen FROM devices WHERE id=?", (device_id,),
        ).fetchone()
        if not row or not row["enabled"]:
            return False, "设备停用或不存在"
        if row["control_mode"] != "auto":
            return False, "人工接管中"
        cutoff = datetime.utcnow() - timedelta(seconds=45)
        seen = [parse_dt(row[k]) for k in ("esp_last_seen", "phone_last_seen")]
        if not all(x and x >= cutoff for x in seen):
            return False, "手机或板子离线"
        busy_campaign = db.execute(
            """SELECT COUNT(*) FROM chat_groups g JOIN campaigns c ON c.id=g.campaign_id
               WHERE g.device_id=? AND c.status='active' AND g.status IN ('pending','running')""",
            (device_id,),
        ).fetchone()[0]
        if busy_campaign:
            return False, "群发进行中"
        busy_assignment = db.execute(
            "SELECT COUNT(*) FROM assignments WHERE device_id=? AND status IN ('pending','running')",
            (device_id,),
        ).fetchone()[0]
        if busy_assignment:
            return False, "其他任务进行中"
        queued = db.execute(
            "SELECT COUNT(*) FROM commands WHERE device_id=? AND status IN ('queued','delivered','w36_hold','w30_hold','w31_hold')",
            (device_id,),
        ).fetchone()[0]
        if queued:
            return False, "已有手机指令排队"
    return True, ""


def dispatch_group_task(task: sqlite3.Row, cfg: dict) -> None:
    ready, reason = device_ready(task["device_id"])
    if not ready:
        with addon_db() as db:
            db.execute(
                "UPDATE group_tasks SET next_run_at=?,last_error=?,updated_at=? WHERE id=?",
                (iso(datetime.now() + timedelta(minutes=1)), reason, iso(datetime.now()), task["id"]),
            )
        return
    if not w35.ready_page(APP_DB,task["device_id"]):return
    if not w30.group_ready(APP_DB,cfg,task,True):
        with addon_db() as db:
            db.execute("UPDATE group_tasks SET status='cancelled',last_error='无有效暗号、已处理、已静默或账号变化',updated_at=? WHERE id=?", (iso(datetime.now()),task["id"]))
        return
    after = cfg.get("after_join") or {}
    payload = {
        "op": "wechat", "operation": "join_group_card", "contact": task["contact"],
        "mute": bool(after.get("mute", True)), "collapse": bool(after.get("collapse", False)),
        "save_contacts": bool(after.get("save_contacts", True)),
        "timeout_ms": int(cfg.get("card_timeout_sec") or 90) * 1000,
        "workflow_id": int(task["id"]),
    }
    try:
        res = MAIN_CLIENT.call(
            "/api/admin/devices/%d/phone-command" % task["device_id"], "POST",
            {"action": "wechat", "payload": payload},
        )
        command_id = int(res.get("command_id") or res.get("id") or 0)
        if not command_id:
            raise RuntimeError("中控未返回指令编号")
        now = datetime.now()
        with addon_db() as db:
            db.execute(
                "UPDATE group_tasks SET status='running',command_id=?,started_at=?,last_error='',updated_at=? WHERE id=?",
                (command_id, iso(now), iso(now), task["id"]),
            )
        log.info("group task %s dispatched command %s", task["id"], command_id)
    except Exception as exc:
        with addon_db() as db:
            db.execute(
                "UPDATE group_tasks SET status='failed',next_run_at=?,last_error=?,updated_at=? WHERE id=?",
                (iso(datetime.now() + timedelta(minutes=5)), str(exc)[:300], iso(datetime.now()), task["id"]),
            )


def group_next_time(task: sqlite3.Row, cfg: dict, terminal: bool = True) -> tuple[datetime, int, int]:
    """返回下次时间、本批已处理数、错误连续数。terminal 表示一张卡已终结。"""
    batch_done = int(task["batch_done"] or 0) + (1 if terminal else 0)
    streak = int(task["error_streak"] or 0)
    now = datetime.now()
    if int(task["day_count"] or 0) >= int(cfg.get("daily_cap") or 10):
        return now.replace(hour=0, minute=5, second=0) + timedelta(days=1), 0, streak
    if batch_done >= int(cfg.get("batch_size") or 5):
        return now + timedelta(minutes=int(cfg.get("batch_gap_minutes") or 180)), 0, streak
    gap = random.randint(int(cfg.get("join_gap_sec_min") or 20), int(cfg.get("join_gap_sec_max") or 60))
    return now + timedelta(seconds=gap), batch_done, streak


def poll_group_commands(cfg: dict) -> None:
    with addon_db() as db:
        tasks = db.execute("SELECT * FROM group_tasks WHERE status='running' AND command_id IS NOT NULL").fetchall()
    for task in tasks:
        with app_db() as main_db:
            cmd = main_db.execute(
                "SELECT status,detail FROM commands WHERE id=? AND device_id=?",
                (task["command_id"], task["device_id"]),
            ).fetchone()
        if not cmd:
            continue
        status = cmd["status"]
        detail = str(cmd["detail"] or "")
        if status not in ("done", "failed", "cancelled"):
            started = parse_dt(task["started_at"]) or datetime.now()
            overtime = int(cfg.get("card_timeout_sec") or 90) + 60
            if (datetime.now() - started).total_seconds() > overtime:
                with addon_db() as db:
                    db.execute(
                        "UPDATE group_tasks SET status='failed',last_error=?,updated_at=? WHERE id=?",
                        ("指令超时未回执，已锁定，禁止重复点击", iso(datetime.now()), task["id"]),
                    )
            continue
        joined = int(task["joined"] or 0)
        already = int(task["already"] or 0)
        failed = int(task["failed"] or 0)
        streak = int(task["error_streak"] or 0)
        task_status = "done"
        last_error = ""
        if status == "done":
            streak = 0
            if detail.startswith("joined:"):
                joined += 1
            elif detail.startswith("already:"):
                already += 1
            elif detail.startswith("no_more_cards"):
                task_status = "done"
            else:
                task_status = "failed"
                last_error = "未确认进群，禁止再次点击 "+detail[:200]
        else:
            failed += 1
            streak += 1
            last_error = (detail or status)[:300]
            task_status = "failed"
        today = datetime.now().date().isoformat()
        previous_day_count = int(task["day_count"] or 0) if task["day"] == today else 0
        day_count = previous_day_count + (1 if status == "done" and detail.startswith("joined:") else 0)
        virtual = dict(task)
        virtual.update({
            "joined": joined, "day_count": day_count,
            "batch_done": task["batch_done"], "error_streak": streak,
        })
        nxt, batch_done, _ = group_next_time(virtual, cfg, terminal=True)
        with addon_db() as db:
            db.execute(
                """UPDATE group_tasks SET status=?,next_run_at=?,day=?,day_count=?,batch_done=?,
                   joined=?,already=?,failed=?,error_streak=?,command_id=NULL,started_at=NULL,
                   last_error=?,updated_at=? WHERE id=?""",
                (task_status, iso(nxt) if task_status == "waiting" else "", today, day_count,
                 batch_done, joined, already, failed, streak, last_error, iso(datetime.now()), task["id"]),
            )


def dispatch_due_group_tasks(cfg: dict) -> None:
    now = datetime.now()
    today = now.date().isoformat()
    with addon_db() as db:
        rows = db.execute(
            "SELECT * FROM group_tasks WHERE status='waiting' AND next_run_at<>'' ORDER BY id"
        ).fetchall()
    busy_devices = set()
    for task in rows:
        if task["device_id"] in busy_devices:
            continue
        due = parse_dt(task["next_run_at"])
        if not due or due > now:
            continue
        day_count = int(task["day_count"] or 0) if task["day"] == today else 0
        if task["day"] != today:
            with addon_db() as db:
                db.execute("UPDATE group_tasks SET day=?,day_count=0 WHERE id=?", (today, task["id"]))
        with app_db() as db:
            day_count=db.execute("SELECT count(*) FROM w30_groups WHERE device=? AND date(updated,'localtime')=? AND state='joined'",(task["device_id"],today)).fetchone()[0]
        if day_count >= int(cfg.get("daily_cap") or 10):
            nxt = now.replace(hour=0, minute=5, second=0) + timedelta(days=1)
            with addon_db() as db:
                db.execute("UPDATE group_tasks SET next_run_at=? WHERE id=?", (iso(nxt), task["id"]))
            continue
        dispatch_group_task(task, cfg)
        busy_devices.add(task["device_id"])


def monitor_inbox(cfg: dict) -> None:
    active=wechat_active()
    w35.check_home(APP_DB,active)
    w31.tick(APP_DB,active)
    w35.release(APP_DB,active)
    try:
        w36.tick(APP_DB,active,device_ready)
    except Exception:
        log.exception("W36 接待处理异常，停止释放待发指令")
    w30.group_events(APP_DB,cfg,create_group_task,active)
    with app_db() as main:
        muted=[(r[0],) for r in main.execute("SELECT task FROM w30_groups WHERE state='muted' AND task IS NOT NULL")]
    if muted:
        with addon_db() as db:
            db.executemany("UPDATE group_tasks SET status='cancelled',last_error='联系人已静默',next_run_at='' WHERE id=? AND status IN ('waiting','paused')",muted)
    w30.schedule(APP_DB,device_ready,active,lambda dev:w31.home(APP_DB,dev) and w35.ready_page(APP_DB,dev))
    observer.tick(active)
    w35.follow(APP_DB,active,device_ready)


def scheduled35(cfg, now, nxt):
    """Reserve the slot before POST. An uncertain result is never sent a second time."""
    if not wechat_active():return
    ids=list(dict.fromkeys(int(x) for x in cfg.get("payload",{}).get("device_ids",[]) if str(x).isdigit()))
    key=iso(nxt)
    old=cfg.get("slot35") or {}
    prior=json.dumps(old,sort_keys=True)
    slot=old if old.get("time")==key else dict(time=key,left=ids,done=[],manual=[],posting=[])
    if slot["posting"]:
        for dev in slot["posting"]:
            w35.stop_device(APP_DB,dev,"上次批次创建结果未知，核对后再恢复")
            slot["manual"].append(dev)
        slot["posting"]=[]
    if not cfg.get('dry_run',True) and slot['left']:
        w35.priority(APP_DB,slot['left'])
    ready=[]
    waiting=[]
    for dev in slot["left"]:
        ok,why=device_ready(dev)
        if ok:ready.append(dev)
        elif why in ("群发进行中","其他任务进行中","已有手机指令排队"):
            waiting.append(dev)
        elif why=="微信总闸未开启":return
        else:
            slot["manual"].append(dev)
            if not cfg.get("dry_run",True):
                w35.stop_device(APP_DB,dev,why+"，本机该轮未发，请人工核对")
    with app_db() as db:
        busy=db.execute("select 1 from campaigns where status='active'").fetchone()
    if busy:
        waiting+=ready
        ready=[]
    slot["left"]=waiting
    cfg["slot35"]=slot
    result="busy" if waiting else "unavailable"
    if ready:
        slot["posting"]=ready
        cfg["last_result"]="posting"
        put_cfg("campaign_schedule",cfg)
        result=fire_schedule(dict(cfg,payload=dict(cfg["payload"],device_ids=ready)))
        if result.startswith("ok:") or result=="dry":
            slot["done"].extend(ready)
            slot.setdefault("batches",[]).append(result)
        elif result in ("busy","gate","manual","unavailable"):
            slot["left"]+=ready
        else:
            for dev in ready:
                slot["manual"].append(dev)
                if not cfg.get("dry_run",True):
                    w35.stop_device(APP_DB,dev,"创建批次结果不明，不自动补发")
        slot["posting"]=[]
    if slot["left"]:
        result="waiting"
    else:
        future=schedule_advance(cfg,nxt)
        if future and future<=now:
            future=schedule_first(cfg,now) if cfg["mode"]!="interval" else next_interval35(cfg,future,now)
        cfg["next_run"]=iso(future) if future else ""
        cfg["enabled"]=bool(future)
        if slot["manual"]:result="partial" if slot["done"] else "unavailable"
        elif slot.get("batches"):result=slot["batches"][-1]
    if result=="waiting" and cfg.get("last_result")==result and prior==json.dumps(slot,sort_keys=True):return
    cfg["last_result"]=result
    cfg["last_run"]=iso(datetime.now())
    put_cfg("campaign_schedule",cfg)
    if not cfg.get('dry_run',True):
        with sqlite3.connect(APP_DB,timeout=5) as db:
            db.executemany("delete from w35_due where device=?",[(i,) for i in ids if i not in slot["left"]])

def next_interval35(cfg,future,now):
    while future and future<=now:future=schedule_advance(cfg,future)
    return future

def tick() -> None:
    manual = ops_api.is_manual()
    if not manual and wechat_active():w35.monitor_batches(APP_DB)
    cfg = schedule_cfg()
    if cfg.get("enabled"):
        nxt=parse_dt(cfg.get("next_run"))
        now=datetime.now().replace(second=0,microsecond=0)
        if nxt and now>=nxt:
            if manual or not wechat_active():
                # A deliberate pause cannot be undone by restarting a worker.
                if not (cfg.get('slot35') or {}).get('posting'):
                    future=schedule_advance(cfg,nxt)
                    if future and future<=now:
                        future=schedule_first(cfg,now) if cfg["mode"]!="interval" else next_interval35(cfg,future,now)
                    cfg.update(last_result="manual" if manual else "gate",last_run=iso(datetime.now()),enabled=bool(future),next_run=iso(future) if future else "")
                    put_cfg("campaign_schedule",cfg)
            elif not cfg.get("dry_run",True) and "schedule" not in MAIN_CLIENT.sessions:
                if cfg.get("last_result")!="login":
                    cfg["last_result"]="login"
                    put_cfg("campaign_schedule",cfg)
            else:
                scheduled35(cfg,now,nxt)
    gcfg = group_cfg()
    poll_group_commands(gcfg)
    monitor_inbox(gcfg)
    if not manual and gcfg.get("enabled") and "group" in MAIN_CLIENT.sessions:
        dispatch_due_group_tasks(gcfg)

TICK_LOCK = threading.Lock()


def worker() -> None:
    while True:
        if TICK_LOCK.acquire(blocking=False):
            try:
                tick()
            except Exception:
                log.exception("tick failed")
            finally:
                TICK_LOCK.release()
        time.sleep(2)


app = FastAPI(title="HID 微信两项扩展", docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:8787", "http://localhost:8787",
    ],
    allow_credentials=True, allow_methods=["GET", "PUT", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type"],
)


sys.path.insert(0,str(Path(__file__).resolve().parent))
import cleanup_api
import factory_api
import story_api
import factory_link
import studio_v9
import line_api
import line_agent_api
import line_ai
import materials_api
import production_api
import content_pack_api
import profiles_api
import publish_api
import ops_api
import content_auto_api
import u2_verify,u2_review,wechat_mute,wechat_flow30 as w30,wechat_w31 as w31,wechat_w35 as w35,wechat_w36 as w36
observer=w30.Observer(APP_DB)
u2_verify.install(app,require_browser_admin,APP_DB)
u2_review.install(app,require_browser_admin,APP_DB)
wechat_mute.install(app,require_browser_admin,APP_DB)
w31.routes(app,require_browser_admin,APP_DB)
w36.routes(app,require_browser_admin,APP_DB)
import lifecycle
LIFECYCLE = lifecycle.LifecycleManager(HOME, MAIN)
LIFECYCLE.install(app, require_browser_admin)

@app.middleware("http")
async def local_guard(request, call_next):
    origin=request.headers.get("origin")
    if origin and origin not in ("http://localhost:8787","http://127.0.0.1:8787"):
        return JSONResponse({"detail":"请从本机中控操作"},status_code=403)
    if request.method not in ("GET","HEAD","OPTIONS") and not origin:
        return JSONResponse({"detail":"请从中控页面操作"},status_code=403)
    if request.method!="OPTIONS" and request.url.path.startswith(("/factory-v6","/factory-v4","/factory-cleanup","/media-ext","/production-ext","/pack-ext","/profile-ext","/publish-ext","/ops-ext","/content-auto")):
        try:
            await run_in_threadpool(require_browser_admin,request)
        except HTTPException as exc:
            return JSONResponse({"detail":exc.detail},status_code=exc.status_code)
    return await call_next(request)

app.add_middleware(TrustedHostMiddleware,allowed_hosts=["127.0.0.1","localhost"])
app.include_router(factory_api.router)
app.include_router(story_api.router)
app.include_router(factory_link.router)
app.include_router(studio_v9.router)
app.include_router(line_api.router)
app.include_router(line_agent_api.router)
app.include_router(line_ai.router)
app.get("/factory-cleanup")(cleanup_api.inventory)
app.post("/factory-cleanup")(cleanup_api.change)
app.mount("/media-ext",materials_api.app)
app.mount("/production-ext",production_api.app)
app.mount("/pack-ext",content_pack_api.app)
app.mount("/profile-ext",profiles_api.app)
app.mount("/publish-ext",publish_api.app)
app.mount("/ops-ext",ops_api.app)
app.mount("/content-auto",content_auto_api.app)

@app.get("/api/admin/unified-status")
def unified_status(request:Request):
    require_browser_admin(request)
    with app_db() as db:
        counts=dict(db.execute("select status,count(*) from inbox_items group by status").fetchall())
        suspect=[x[0] for x in db.execute("select aid from hid_u2_empty")]
        skipped=db.execute("select count(*) from hid_u2_no_friend").fetchone()[0]
        reviewed=db.execute("select count(*) from hid_u2_review where decision<>''").fetchone()[0]
        open_reviews=db.execute("select count(*) from inbox_items i left join hid_u2_review r on i.id=r.inbox_id where i.status in ('manual','failed') and coalesce(r.decision,'')='' and not exists(select 1 from hid_u3_repeats p where p.inbox_id=i.id)").fetchone()[0]
        closed=db.execute("select count(*) from contact_states where closed_for_manual=1").fetchone()[0]
        saved=db.execute("select count(*) from content_drafts where status='album_saved'").fetchone()[0]
        mode=db.execute("select count(*) from devices where control_mode='manual'").fetchone()[0]
        campaigns=[dict(x) for x in db.execute("""select c.id,count(*) pending from campaigns c join chat_groups g on g.campaign_id=c.id where c.status='active' and g.status in ('pending','running') group by c.id""")]
        queued,late=db.execute("""select count(*),coalesce(sum(julianday('now')-julianday(created_at)>2.0/1440),0) from commands where status in ('queued','delivered')""").fetchone()
        drafts={k:dict(db.execute("""select count(*) total,coalesce(sum(status='album_saved'),0) saved,coalesce(sum(status in ('failed','media_failed')),0) failed from content_drafts where platform=?""",(k,)).fetchone()) for k in ("douyin","xhs")}
    return dict(version="20261219-U3.9-F22.2",inbox=counts,closed=closed,saved=saved,manual=mode,
                campaigns=campaigns,queued=queued,late=late,drafts=drafts,
                skipped=skipped,reviewed=reviewed,open_reviews=open_reviews,no_friend=suspect,session=list(MAIN_CLIENT.sessions))


@app.exception_handler(HTTPException)
async def http_error(_: Request, exc: HTTPException):
    return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)


@app.get("/api/health")
def health():
    return {"ok": True, "version":"20261219-U3.9-F22.2","wechat_revision":w30.VERSION,"reception_patch":"20261227-W33","wechat_delivery":w36.VERSION,"features":["wechat_conversation_w36","group_join","campaign_schedule","materials","production_jobs","media_export","live_guard","device_profiles","publish_guard","ops_manual_gate","ai_publish_pack","image_edit","content_auto_dry_run","content_auto_live_xhs_single","factory_cleanup_f2","factory_drafts_f4","factory_stories_f6","factory_unified_f7","studio_f8","profiles_f9","copy_first_17","content_agents_shadow_f11","material_review_f11_1","content_agents_ui_f11_1","real_model_agents_f12","three_route_auto_pipeline_f13","last_tab_close_shutdown_f14","direct_d_emotion_green_f15","dual_role_green_f16","inbox_manual_delete_f17","contact_mute_guard_f18","automatic_machine_pipeline_f18","independent_audio_library_f19","single_chain_drawers_f19","ai_router_f20","ai_idempotent_ledger_f20","energized_pipeline_f21","branch_converge_pipeline_f22"],"story_version":story_api.VER,"story_rules":"W2"}


@app.get("/api/admin/campaign-schedule")
def get_schedule(request: Request):
    require_browser_admin(request)
    return {"cfg": schedule_cfg(), "now": iso(datetime.now())}


@app.post("/api/admin/campaign-schedule")
def post_schedule(body: dict, request: Request):
    require_browser_admin(request)
    with TICK_LOCK:
        cfg=save_schedule(body)
        if body.get("enabled") is True and not cfg["dry_run"]:
            MAIN_CLIENT.authorize("schedule",request)
        return {"ok":True,"cfg":cfg}


@app.post("/api/admin/campaign-schedule/run-now")
def run_schedule_now(body: dict, request: Request):
    require_browser_admin(request)
    with TICK_LOCK:
        return run_confirmed(body,request)


def run_confirmed(body,request):
    ops_api.require_auto()
    cfg = schedule_cfg()
    if not cfg.get("dry_run", True) and body.get("confirm_real") != "确认真实群发":
        raise HTTPException(400, "真实群发需要二次确认")
    if not cfg["dry_run"]:
        MAIN_CLIENT.authorize("schedule",request)
    payload=cfg.get("payload") or {}
    ids=list(dict.fromkeys(int(i) for i in payload.get("device_ids",[])))
    available,stopped=[],[]
    if not cfg.get("dry_run",True) and wechat_active():
        for dev in ids:
            ok,reason=device_ready(dev)
            if ok:available.append(dev)
            elif reason in ("手机或板子离线","设备停用或不存在","人工接管中"):
                stopped.append(dev)
                if reason!="设备停用或不存在":
                    w35.stop_device(APP_DB,dev,reason+"，本机本次未发")
            else:
                return {"ok":False,"result":"busy","cfg":cfg}
    if available:
        result=fire_schedule(dict(cfg,payload=dict(payload,device_ids=available)))
        if result.startswith('error:'):
            for dev in available:w35.stop_device(APP_DB,dev,'创建批次结果不明，请核对进度')
    else:
        result='unavailable' if stopped else fire_schedule(cfg)
    if stopped and result.startswith('ok:'):result='partial'
    cfg["last_run"] = iso(datetime.now())
    cfg["last_result"] = result
    put_cfg("campaign_schedule", cfg)
    return {"ok": True, "result": result, "cfg": cfg}


@app.get("/api/admin/group-join")
def get_group(request: Request):
    require_browser_admin(request)
    return {"cfg": group_cfg(), "tasks": list_group_tasks(), "now": iso(datetime.now())}


@app.post("/api/admin/group-join")
def post_group(body: dict, request: Request):
    require_browser_admin(request)
    with TICK_LOCK:
        cfg=save_group_config(body)
        if body.get("enabled") is True:
            MAIN_CLIENT.authorize("group",request)
        return {"ok":True,"cfg":cfg}


@app.post("/api/admin/group-join/tasks")
def add_group_task(body: dict, request: Request):
    require_browser_admin(request)
    raise HTTPException(409,"只接收联系人本人新发的 8877进群，不再手工添加")


@app.post("/api/admin/w30/gate")
def w30_gate(request:Request):
    require_browser_admin(request)
    active=wechat_active()
    if active and group_cfg().get("enabled"):
        MAIN_CLIENT.authorize("group",request)
    return {"version":w30.VERSION,"active":active}


def task_action(task_id: int, action: str) -> dict:
    with addon_db() as db:
        row = db.execute("SELECT * FROM group_tasks WHERE id=?", (task_id,)).fetchone()
        if not row:
            raise HTTPException(404, "进群任务不存在")
        if action == "delete":
            if row["command_id"]:
                raise HTTPException(400, "指令执行中，不能删除")
            if row["status"] not in ("done","cancelled","failed"):
                raise HTTPException(409,"请先取消待执行任务")
            db.execute("DELETE FROM group_tasks WHERE id=?", (task_id,))
        else:
            values = {"status": action, "updated_at": iso(datetime.now())}
            if action == "waiting":
                ops_api.require_auto()
                if row["status"]!="paused" or not w30.group_ready(APP_DB,group_cfg(),row):
                    raise HTTPException(409,"已处理或状态不明，禁止重复点击")
                values.update({"next_run_at": iso(datetime.now() + timedelta(seconds=5)), "error_streak": 0, "last_error": ""})
                if row["command_id"]:
                    raise HTTPException(400, "指令已下发，请等手机回执，不要重复启动")
            elif action == "paused":
                if row["command_id"]:
                    raise HTTPException(400, "指令已下发，等回执后再暂停")
                values["next_run_at"] = ""
            elif action == "cancelled":
                if row["command_id"]:
                    raise HTTPException(400, "指令已下发，不能当作已取消")
                values["next_run_at"] = ""
            sets = ",".join(k + "=?" for k in values)
            db.execute("UPDATE group_tasks SET " + sets + " WHERE id=?", (*values.values(), task_id))
    return {"ok": True, "tasks": list_group_tasks()}


@app.post("/api/admin/group-join/tasks/{task_id}/pause")
def pause_group_task(task_id: int, request: Request):
    require_browser_admin(request)
    return task_action(task_id, "paused")


@app.post("/api/admin/group-join/tasks/{task_id}/resume")
def resume_group_task(task_id: int, request: Request):
    require_browser_admin(request)
    if not group_cfg().get("enabled"):
        raise HTTPException(400, "请先在上方启用进群，再恢复任务")
    return task_action(task_id, "waiting")


@app.post("/api/admin/group-join/tasks/{task_id}/cancel")
def cancel_group_task(task_id: int, request: Request):
    require_browser_admin(request)
    return task_action(task_id, "cancelled")


@app.delete("/api/admin/group-join/tasks/{task_id}")
def delete_group_task(task_id: int, request: Request):
    require_browser_admin(request)
    return task_action(task_id, "delete")


@app.on_event("startup")
def startup() -> None:
    init_db()
    schedule_cfg()
    w30.install(APP_DB,group_cfg())
    w31.install(APP_DB)
    import wechat_w33
    wechat_w33.deploy(APP_DB)
    w35.deploy(APP_DB)
    w36.deploy(APP_DB)
    publish_api.start_worker()
    content_auto_api.start_worker()
    resumed=line_api.resume_autos()
    log.info("F22 branch-converge pipeline and F20 AI checkpoints resumed: %s",resumed)
    threading.Thread(target=worker, name="wechat-addons-worker", daemon=True).start()
    log.info("wechat addons started on port %s", PORT)


if __name__ == "__main__":
    try:
        import socket
        with socket.socket() as bound:
            bound.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
            bound.bind(("127.0.0.1",PORT))
            server=uvicorn.Server(uvicorn.Config(app,host="127.0.0.1",port=PORT,log_level="warning",access_log=False,log_config=None))
            LIFECYCLE.bind_server(server)
            server.run(sockets=[bound])
    except Exception:
        target = HOME / "data" / "wechat_addons_startup.log"
        target.write_text(traceback.format_exc(), encoding="utf-8")
        raise
