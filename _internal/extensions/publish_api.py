# -*- coding: utf-8 -*-
"""抖红发布安全状态机与多机排程。

dry_run 终态只能是 simulated。真实通道只开放单机单素材私密验收；
verified 只能由真实 U2 作品详情核验产生，真实每日循环仍硬封锁。
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request
from pydantic import BaseModel, Field

import ops_api
import xhs_executor

HOME = Path(__file__).resolve().parents[2]
DATA = HOME / "data"
APP_DB = Path(os.environ.get("HID_APP_DB", str(DATA / "app.db")))
EXT_DB = Path(os.environ.get("HID_PUBLISH_DB", str(DATA / "publish_ext.db")))
MAIN_URL = os.environ.get("HID_MAIN_URL", "http://127.0.0.1:8787")
LIVE_SESSION = xhs_executor.BrowserSession(MAIN_URL)
ACTIVE_STATES = ("preparing", "ready_to_publish", "publishing", "verifying")
TERMINAL_STATES = ("simulated", "verified", "failed", "unknown", "review", "cancelled", "prepared")

app = FastAPI(title="HID publish guard", docs_url=None, redoc_url=None, openapi_url=None)
executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="hid-publish-dry-run")
WORKER_LOCK = threading.Lock()
worker_started = False


def now() -> datetime:
    return datetime.now().astimezone()


def iso(value: datetime | None = None) -> str:
    return (value or now()).isoformat(timespec="seconds")


def db() -> sqlite3.Connection:
    conn = sqlite3.connect(str(EXT_DB), timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("pragma busy_timeout=15000")
    return conn


def init_storage() -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    EXT_DB.parent.mkdir(parents=True, exist_ok=True)
    with db() as conn:
        conn.executescript(
            """
            create table if not exists publish_jobs(
              job_id text primary key,
              client_token text not null unique,
              batch_id text not null default '',
              platform text not null,
              device_id integer not null,
              draft_id integer not null default 0,
              version_id text not null default '',
              snapshot_json text not null default '',
              author text not null default '',
              visibility text not null default '',
              mode text not null,
              state text not null,
              run_at text not null,
              claimed_at text not null default '',
              publish_attempted integer not null default 0,
              verification_id integer,
              error text not null default '',
              created_at text not null,
              started_at text,
              finished_at text,
              updated_at text not null
            );
            create index if not exists ix_publish_due on publish_jobs(state,run_at);
            create index if not exists ix_publish_device on publish_jobs(device_id,state);
            create table if not exists publish_events(
              id integer primary key autoincrement,
              job_id text not null,
              from_state text not null,
              to_state text not null,
              detail text not null default '',
              created_at text not null
            );
            create table if not exists publish_attempts(
              job_id text primary key,
              attempted_at text not null,
              executor_ref text not null default '',
              detail text not null default ''
            );
            create table if not exists device_locks(
              device_id integer primary key,
              job_id text not null unique,
              created_at text not null
            );
            """
        )
        columns = {row["name"] for row in conn.execute("pragma table_info(publish_jobs)")}
        additions = {
            "claimed_at": "text not null default ''",
            "version_id": "text not null default ''",
            "snapshot_json": "text not null default ''",
            "author": "text not null default ''",
            "visibility": "text not null default ''",
        }
        for name, definition in additions.items():
            if name not in columns:
                conn.execute("alter table publish_jobs add column %s %s" % (name, definition))
        # 重启后绝不自动重放可能已点击发布的任务。
        rows = list(conn.execute(
            "select job_id,state,publish_attempted from publish_jobs where state in ('preparing','ready_to_publish','publishing','verifying')"
        ))
        for row in rows:
            target = "unknown" if row["publish_attempted"] or row["state"] in ("publishing", "verifying") else "review"
            reason = "服务重启，发布结果可能已产生，禁止自动重试" if target == "unknown" else "服务重启，执行前状态需人工复核"
            stamp = iso()
            conn.execute(
                "update publish_jobs set state=?,error=?,finished_at=?,updated_at=? where job_id=?",
                (target, reason, stamp, stamp, row["job_id"]),
            )
            conn.execute(
                "insert into publish_events(job_id,from_state,to_state,detail,created_at) values(?,?,?,?,?)",
                (row["job_id"], row["state"], target, reason, stamp),
            )
        conn.execute("update publish_jobs set claimed_at='' where state='queued'")
        conn.execute("delete from device_locks")


def public_job(row: sqlite3.Row) -> dict:
    item = dict(row)
    item.pop("snapshot_json", None)
    item["simulated_only"] = item["mode"] == "dry_run"
    item["note"] = "离线演练，未推手机、未点击发布" if item["mode"] == "dry_run" else "真实结果须由 U2 作品详情核验"
    return item


def get_job(job_id: str) -> sqlite3.Row:
    with db() as conn:
        row = conn.execute("select * from publish_jobs where job_id=?", (job_id,)).fetchone()
    if not row:
        raise HTTPException(404, "发布状态记录不存在")
    return row


def event(conn: sqlite3.Connection, job_id: str, old: str, new: str, detail: str = "") -> None:
    conn.execute(
        "insert into publish_events(job_id,from_state,to_state,detail,created_at) values(?,?,?,?,?)",
        (job_id, old, new, detail, iso()),
    )


def transition(job_id: str, expected: tuple[str, ...], new: str, detail: str = "") -> None:
    with db() as conn:
        conn.execute("begin immediate")
        row = conn.execute("select state from publish_jobs where job_id=?", (job_id,)).fetchone()
        if not row or row["state"] not in expected:
            raise RuntimeError("状态已变化，禁止继续：" + (row["state"] if row else "missing"))
        old = row["state"]
        finished = iso() if new in TERMINAL_STATES else None
        conn.execute(
            "update publish_jobs set state=?,error=?,finished_at=coalesce(?,finished_at),updated_at=? where job_id=?",
            (new, detail if new in ("failed", "unknown", "review") else "", finished, iso(), job_id),
        )
        event(conn, job_id, old, new, detail)


def acquire_lock(job_id: str, device_id: int) -> None:
    ops_api.require_auto()
    with db() as conn:
        conn.execute("begin immediate")
        other = conn.execute("select job_id from device_locks where device_id=?", (device_id,)).fetchone()
        if other and other["job_id"] != job_id:
            raise RuntimeError("手机 %d 正被任务 %s 锁定" % (device_id, other["job_id"][:8]))
        conn.execute(
            "insert into device_locks(device_id,job_id,created_at) values(?,?,?) on conflict(device_id) do update set job_id=excluded.job_id",
            (device_id, job_id, iso()),
        )
        row = conn.execute("select state from publish_jobs where job_id=?", (job_id,)).fetchone()
        if not row or row["state"] != "queued":
            raise RuntimeError("只有排队任务可以获取设备锁")
        conn.execute("update publish_jobs set state='preparing',started_at=?,updated_at=? where job_id=?", (iso(), iso(), job_id))
        event(conn, job_id, "queued", "preparing", "已获取单机锁")


def release_lock(job_id: str) -> None:
    with db() as conn:
        conn.execute("delete from device_locks where job_id=?", (job_id,))


def attempt_once(job_id: str, executor_callback) -> bool:
    """发布动作最多一次；回调异常一律结果不明，绝不自动重试。"""
    ops_api.require_auto()
    with db() as conn:
        conn.execute("begin immediate")
        row = conn.execute("select state,publish_attempted from publish_jobs where job_id=?", (job_id,)).fetchone()
        if not row:
            raise RuntimeError("任务不存在")
        old = row["state"]
        previous = conn.execute("select attempted_at from publish_attempts where job_id=?", (job_id,)).fetchone()
        if row["publish_attempted"] or previous:
            if old in TERMINAL_STATES:
                return False
            stamp = iso()
            reason = "检测到已有发布尝试，结果不明，禁止第二次发布"
            conn.execute("update publish_jobs set state='unknown',publish_attempted=1,error=?,finished_at=?,updated_at=? where job_id=?", (reason, stamp, stamp, job_id))
            event(conn, job_id, old, "unknown", reason)
            return False
        if old != "ready_to_publish":
            raise RuntimeError("只有完成预检的待发布任务可以登记发布尝试")
        conn.execute("insert into publish_attempts(job_id,attempted_at) values(?,?)", (job_id, iso()))
        conn.execute("update publish_jobs set state='publishing',publish_attempted=1,updated_at=? where job_id=?", (iso(), job_id))
        event(conn, job_id, old, "publishing", "发布动作登记为最多一次")
    try:
        reference = str(executor_callback() or "")
    except Exception as exc:
        stamp = iso()
        reason = "发布动作回执中断，结果不明，禁止自动重试：" + str(exc)[:300]
        with db() as conn:
            conn.execute("update publish_jobs set state='unknown',error=?,finished_at=?,updated_at=? where job_id=?", (reason, stamp, stamp, job_id))
            conn.execute("update publish_attempts set detail=? where job_id=?", (reason, job_id))
            event(conn, job_id, "publishing", "unknown", reason)
        return False
    with db() as conn:
        conn.execute("update publish_attempts set executor_ref=?,detail='执行器已返回' where job_id=?", (reference[:200], job_id))
    return True


def run_dry_job(job_id: str) -> None:
    row = get_job(job_id)
    try:
        acquire_lock(job_id, row["device_id"])
        transition(job_id, ("preparing",), "ready_to_publish", "离线预检完成，未读取为真实发布就绪")
        # 唯一发布尝试也只调用模拟执行器，不触达主中控或手机。
        if not attempt_once(job_id, lambda: "dry-run-no-phone"):
            return
        transition(job_id, ("publishing",), "verifying", "模拟进入核验阶段")
        transition(job_id, ("verifying",), "simulated", "离线演练完成；不是 verified，不代表真实发布")
    except Exception as exc:
        try:
            current = get_job(job_id)["state"]
            if current not in TERMINAL_STATES:
                transition(job_id, (current,), "review", str(exc)[:500])
        except Exception:
            pass
    finally:
        release_lock(job_id)


def run_real_job(job_id: str) -> None:
    """私密单素材单次验收；任何已尝试但未核验的结果都不重发。"""
    row = get_job(job_id)
    runner = xhs_executor.XhsExecutor(dict(row), LIVE_SESSION, APP_DB, DATA)
    try:
        if row["platform"] not in ("xhs","douyin") or row["device_id"] not in (1,2) or row["mode"] != "live" or row["visibility"]!="private":
            raise RuntimeError("仅支持单机单素材私密验收")
        acquire_lock(job_id, row["device_id"])
        if (now()-datetime.fromisoformat(row["run_at"])).total_seconds()>90:
            raise RuntimeError("排队过久，请重新核对并确认")
        from factory_link import validate
        validate(runner.snapshot,True)
        runner.prepare()
        if runner.snapshot.get("prepare_only",True):
            transition(job_id,("preparing",),"prepared","已到私密发布前，未点击发布")
            return
        with db() as conn:
            conn.execute("update publish_jobs set verification_id=?,updated_at=? where job_id=?", (runner.verify_id,iso(),job_id))
        transition(job_id, ("preparing",), "ready_to_publish", "冻结稿、设备、素材、文字与作品核验预检完成")
        validate(runner.snapshot,True)
        runner.ready_to_click()
        if not attempt_once(job_id, runner.publish_once):
            return
        transition(job_id, ("publishing",), "verifying", "已回执，正在核验。若未自动打开，请在本机进入刚发布的作品详情")
        try:
            runner.open_latest()
        except Exception as exc:
            with db() as conn:
                event(conn,job_id,"verifying","verifying","自动打开详情未成功，继续等候作品详情，禁止重发")
        result = runner.verification()
        with db() as conn:
            conn.execute("update publish_jobs set verification_id=?,updated_at=? where job_id=?", (runner.verify_id, iso(), job_id))
        from line_delivery26 import proof
        if proof(get_job(job_id),DATA) and result.get("state") == "verified" and result.get("actual")=="private" and result.get("digest"):
            transition(job_id, ("verifying",), "verified", "U2 两次新画面核对作者、冻结稿、近期时间与私密范围通过")
        else:
            reason = "已有点击发布回执，但作品详情未核验通过：%s；禁止重发" % str(result.get("reason") or result.get("state") or "未知")[:300]
            transition(job_id, ("verifying",), "unknown", reason)
    except Exception as exc:
        try:
            current = get_job(job_id)
            if current["state"] not in TERMINAL_STATES:
                target = "unknown" if current["publish_attempted"] or current["state"] in ("publishing", "verifying") else "failed"
                detail = str(exc)[:500]
                if target == "unknown":
                    detail = "发布结果不明，禁止自动重试：" + detail
                transition(job_id, (current["state"],), target, detail)
        except Exception:
            pass
    finally:
        try:
            errors = runner.cleanup()
            if errors:
                with db() as conn:
                    current = get_job(job_id)
                    event(conn, job_id, current["state"], current["state"], "收尾需复核：" + "；".join(errors))
        except Exception:
            pass
        release_lock(job_id)


def worker_tick() -> None:
    if ops_api.is_manual():
        return
    claimed = []
    with db() as conn:
        rows = list(conn.execute(
            "select job_id,mode from publish_jobs where state='queued' and mode in ('dry_run','live') and claimed_at='' and run_at<=? order by run_at limit 8",
            (iso(),),
        ))
        for row in rows:
            cursor = conn.execute(
                "update publish_jobs set claimed_at=? where job_id=? and state='queued' and claimed_at=''",
                (iso(), row["job_id"]),
            )
            if cursor.rowcount == 1:
                claimed.append((row["job_id"], row["mode"]))
    for job_id, mode in claimed:
        executor.submit(run_real_job if mode == "live" else run_dry_job, job_id)


def worker() -> None:
    while True:
        try:
            worker_tick()
        except Exception:
            pass
        time.sleep(0.5)


def start_worker() -> None:
    global worker_started
    with WORKER_LOCK:
        if worker_started:
            return
        worker_started = True
    threading.Thread(target=worker, name="hid-publish-scheduler", daemon=True).start()


class JobIn(BaseModel):
    platform: str
    device_id: int = Field(ge=1, le=10)
    draft_id: int = Field(default=0, ge=0)
    mode: str = "dry_run"
    client_token: str = Field(min_length=8, max_length=80)
    delay_min: float = Field(default=0, ge=0, le=10080)


class BatchItem(BaseModel):
    device_id: int = Field(ge=1, le=10)
    draft_id: int = Field(default=0, ge=0)


class BatchIn(BaseModel):
    platform: str
    items: list[BatchItem] = Field(min_length=1, max_length=10)
    stagger_min: float = Field(default=5, ge=0, le=1440)
    mode: str = "dry_run"
    client_token: str = Field(min_length=8, max_length=70)


def validate_mode(platform: str, mode: str, internal_live: bool = False) -> None:
    if platform not in ("douyin", "xhs"):
        raise HTTPException(400, "平台只支持抖音或小红书")
    if mode == "dry_run":
        return
    if mode != "live" or not internal_live:
        raise HTTPException(409, "真实发布只能从内容发布的单次私密验收入口发起")


def authorize_live(request: Request) -> None:
    LIVE_SESSION.authorize(request)


def has_live_inflight(device_id: int) -> bool:
    with db() as conn:
        row = conn.execute(
            """select 1 from publish_jobs where device_id=? and mode='live'
               and state in ('queued','preparing','ready_to_publish','publishing','verifying') limit 1""",
            (device_id,),
        ).fetchone()
    return bool(row)


def insert_job(
    body: JobIn,
    batch_id: str = "",
    run_at: datetime | None = None,
    confirmed_snapshot: dict | None = None,
    version_id: str = "",
    author: str = "",
    visibility: str = "",
) -> tuple[dict, bool]:
    ops_api.require_auto()
    import factory_link
    factory_link.check_devices([body.device_id])
    internal_live = confirmed_snapshot is not None
    validate_mode(body.platform, body.mode, internal_live)
    if internal_live:
        if body.mode != "live" or body.platform not in ("xhs","douyin") or body.device_id not in (1,2) or visibility!="private":
            raise HTTPException(409, "仅支持单机单素材私密验收")
        factory_link.validate(confirmed_snapshot,True)
        if confirmed_snapshot.get("platform") != body.platform or not version_id:
            raise HTTPException(400, "真实任务必须绑定同平台确认版本")
    with db() as conn:
        conn.execute("begin immediate")
        old = conn.execute("select * from publish_jobs where client_token=?", (body.client_token,)).fetchone()
        if old:
            return public_job(old), True
        if internal_live and not confirmed_snapshot.get("prepare_only"):
            from factory_api import guard
            guard(conn,confirmed_snapshot,body.device_id)
        if internal_live and conn.execute("""select 1 from publish_jobs where device_id=? and mode='live'
             and (state in ('queued','preparing','ready_to_publish','publishing','verifying')
             or (version_id=? and (publish_attempted=1 or state in ('unknown','verified'))))""",(body.device_id,version_id)).fetchone():
            raise HTTPException(409,"当前设备有在途任务或此前已经提交过该稿，禁止重发")
        job_id = uuid.uuid4().hex
        stamp = iso()
        snapshot_json = json.dumps(confirmed_snapshot, ensure_ascii=False) if internal_live else ""
        conn.execute(
            """insert into publish_jobs(job_id,client_token,batch_id,platform,device_id,draft_id,version_id,snapshot_json,author,visibility,mode,state,run_at,created_at,updated_at)
               values(?,?,?,?,?,?,?,?,?,?,?,'queued',?,?,?)""",
            (job_id, body.client_token, batch_id, body.platform, body.device_id, body.draft_id,
             version_id if internal_live else "", snapshot_json, author.strip() if internal_live else "",
             visibility if internal_live else "", body.mode,
             iso(run_at or now() + timedelta(minutes=body.delay_min)), stamp, stamp),
        )
        event(conn, job_id, "", "queued", "真实任务已绑定不可变确认稿" if internal_live else "仅创建离线演练任务")
    return public_job(get_job(job_id)), False


@app.get("/config")
def config(request: Request):
    return {
        "ok": True, "live_enabled": True, "live_scope": "1 或 2 号机 · 抖音或小红书 · 单图或抖音视频私密确认", "real_schedule": False, "dry_run": True,
        "platforms": ["xhs", "douyin"], "devices": list(range(1, 11)),
        "states": ["queued", "preparing", "ready_to_publish", "publishing", "verifying", "simulated", "verified", "failed", "unknown", "review", "cancelled", "prepared"],
        "note": "只开放单机单素材私密验收；simulated 不等于 verified；真实每日循环保持封锁。",
    }


@app.post("/jobs", status_code=202)
def submit(body: JobIn, request: Request):
    job, duplicate = insert_job(body)
    return {"ok": True, "duplicate": duplicate, "job": job}


@app.post("/batches", status_code=202)
def batch(body: BatchIn, request: Request):
    validate_mode(body.platform, body.mode)
    ops_api.require_auto()
    device_ids = [item.device_id for item in body.items]
    from factory_link import check_devices
    check_devices(device_ids)
    if len(set(device_ids)) != len(device_ids):
        raise HTTPException(400, "同一批次不能重复选择同一手机")
    tokens = [body.client_token + "-" + str(index + 1) for index in range(len(body.items))]
    with db() as conn:
        placeholders = ",".join("?" for _ in tokens)
        existing = list(conn.execute(
            "select * from publish_jobs where client_token in (%s)" % placeholders, tokens,
        ))
    batch_id = existing[0]["batch_id"] if existing else uuid.uuid4().hex
    jobs = []
    start = now()
    for index, item in enumerate(body.items):
        single = JobIn(
            platform=body.platform, device_id=item.device_id, draft_id=item.draft_id,
            mode=body.mode, client_token=tokens[index],
        )
        job, _ = insert_job(single, batch_id, start + timedelta(minutes=body.stagger_min * index))
        jobs.append(job)
    return {"ok": True, "batch_id": batch_id, "duplicate": len(existing) == len(tokens), "jobs": jobs, "note": "仅离线多机排程"}


@app.get("/jobs")
def listing(request: Request, platform: str = Query(default=""), limit: int = Query(default=30, ge=1, le=100)):
    sql, args = "select * from publish_jobs", []
    if platform:
        if platform not in ("douyin", "xhs"):
            raise HTTPException(400, "平台不正确")
        sql += " where platform=?"
        args.append(platform)
    sql += " order by created_at desc"
    with db() as conn:
        from cleanup_api import visible
        rows = visible(conn.execute(sql, args),"sim","job_id",limit)
    return {"ok": True, "items": [public_job(row) for row in rows]}


@app.get("/jobs/{job_id}")
def detail(job_id: str, request: Request):
    with db() as conn:
        events = [dict(row) for row in conn.execute(
            "select from_state,to_state,detail,created_at from publish_events where job_id=? order by id", (job_id,)
        )]
        attempt = conn.execute("select attempted_at,executor_ref,detail from publish_attempts where job_id=?", (job_id,)).fetchone()
    return {"ok": True, "job": public_job(get_job(job_id)), "events": events, "attempt": dict(attempt) if attempt else None}


@app.post("/jobs/{job_id}/cancel")
def cancel(job_id: str, request: Request):
    row = get_job(job_id)
    if row["state"] in TERMINAL_STATES:
        return {"ok": True, "job": public_job(row), "note": "任务已结束，状态保持不变"}
    if row["state"] in ("publishing", "verifying") or row["publish_attempted"]:
        transition(job_id, (row["state"],), "unknown", "已存在发布尝试，不能当作取消成功，请人工核对")
    else:
        transition(job_id, (row["state"],), "cancelled", "执行前取消，未发布")
        release_lock(job_id)
    return {"ok": True, "job": public_job(get_job(job_id))}


init_storage()
