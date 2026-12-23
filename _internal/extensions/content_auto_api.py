# -*- coding: utf-8 -*-
"""内容发布模式 A：确认版本、内容组、每日计划与试运行。

只写独立 content_auto_ext.db；确认稿不可变，定时阶段不调用 AI。
定时只允许 dry_run；真实通道只开放单机单素材私密验收，真实循环仍封锁。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import threading
import time
import uuid
from datetime import date, datetime, time as day_time, timedelta
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request
from pydantic import BaseModel, Field

import ops_api
import publish_api
import factory_link

HOME = Path(__file__).resolve().parents[2]
DATA = HOME / "data"
EXT_DB = Path(os.environ.get("HID_CONTENT_AUTO_DB", str(DATA / "content_auto_ext.db")))
PACK_DB = Path(os.environ.get("HID_CONTENT_PACK_DB", str(DATA / "content_pack_ext.db")))
MISS_GRACE = timedelta(minutes=2)
TERMINAL = {"simulated", "verified", "failed", "unknown", "review", "cancelled", "skipped","prepared"}

app = FastAPI(title="HID content automation", docs_url=None, redoc_url=None, openapi_url=None)
WORKER_LOCK = threading.Lock()
worker_started = False


def now() -> datetime:
    return datetime.now().astimezone()


def iso(value: datetime | None = None) -> str:
    return (value or now()).isoformat(timespec="seconds")


def dt(value: str) -> datetime:
    parsed = datetime.fromisoformat(str(value or ""))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=now().tzinfo)


def db() -> sqlite3.Connection:
    conn = sqlite3.connect(str(EXT_DB), timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("pragma busy_timeout=15000")
    return conn


def pack_db() -> sqlite3.Connection:
    conn = sqlite3.connect(PACK_DB.as_uri() + "?mode=ro", uri=True, timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def init_storage() -> None:
    EXT_DB.parent.mkdir(parents=True, exist_ok=True)
    with db() as conn:
        conn.executescript(
            """
            create table if not exists package_versions(
              version_id text primary key,
              package_id text not null,
              version_no integer not null,
              platform text not null,
              title text not null,
              snapshot_json text not null,
              content_hash text not null,
              confirmed_at text not null,
              created_at text not null,
              unique(package_id,version_no),
              unique(package_id,content_hash)
            );
            create table if not exists content_groups(
              group_id text primary key,
              name text not null,
              platform text not null,
              created_at text not null,
              updated_at text not null
            );
            create table if not exists content_group_items(
              group_id text not null,
              position integer not null,
              version_id text not null,
              created_at text not null,
              primary key(group_id,version_id),
              unique(group_id,position)
            );
            create table if not exists content_schedules(
              schedule_id text primary key,
              name text not null,
              group_id text not null,
              platform text not null,
              device_ids_json text not null,
              mode text not null,
              fixed_times_json text not null default '[]',
              window_start text not null default '09:00',
              window_end text not null default '21:00',
              times_per_day integer not null default 1,
              stagger_min real not null default 5,
              start_date text not null default '',
              end_date text not null default '',
              enabled integer not null default 0,
              dry_run integer not null default 1,
              cursor integer not null default 0,
              next_run_at text not null default '',
              last_run_at text not null default '',
              last_result text not null default '',
              created_at text not null,
              updated_at text not null
            );
            create table if not exists content_runs(
              run_id text primary key,
              schedule_id text not null default '',
              slot_at text not null,
              run_at text not null,
              claimed_at text not null default '',
              version_id text not null,
              platform text not null,
              device_id integer not null,
              mode text not null,
              request_key text not null default '',
              author text not null default '',
              visibility text not null default '',
              state text not null,
              job_id text not null default '',
              error text not null default '',
              created_at text not null,
              updated_at text not null,
              unique(schedule_id,slot_at,device_id)
            );
            create index if not exists ix_content_runs_due on content_runs(state,mode,run_at);
            create index if not exists ix_content_schedules_due on content_schedules(enabled,next_run_at);
            create table if not exists content_events(
              id integer primary key autoincrement,
              entity_type text not null,
              entity_id text not null,
              action text not null,
              detail text not null default '',
              created_at text not null
            );
            """
        )
        columns = {row["name"] for row in conn.execute("pragma table_info(content_runs)")}
        if "prepare_only" not in columns:
            conn.execute("alter table content_runs add column prepare_only integer not null default 1")
        for name in ("request_key", "author", "visibility"):
            if name not in columns:
                conn.execute("alter table content_runs add column %s text not null default ''" % name)
        conn.execute("create unique index if not exists ux_content_live_request on content_runs(request_key) where request_key<>''")


def event(conn: sqlite3.Connection, kind: str, entity_id: str, action: str, detail: str = "") -> None:
    conn.execute(
        "insert into content_events(entity_type,entity_id,action,detail,created_at) values(?,?,?,?,?)",
        (kind, entity_id, action, detail[:1200], iso()),
    )


def require_login(request: Request) -> None:
    if "hid_session=" not in request.headers.get("cookie", ""):
        raise HTTPException(401, "请先登录中控")


def loads(value, fallback):
    try:
        return json.loads(value or "")
    except (TypeError, ValueError):
        return fallback


def public_version(row: sqlite3.Row | dict) -> dict:
    item = dict(row)
    item["snapshot"] = loads(item.pop("snapshot_json", "{}"), {})
    item.pop("content_hash", None)
    return item


def public_group(conn: sqlite3.Connection, row: sqlite3.Row | dict) -> dict:
    item = dict(row)
    versions = list(conn.execute(
        """select v.* from content_group_items i join package_versions v on v.version_id=i.version_id
           where i.group_id=? order by i.position""", (item["group_id"],),
    ))
    item["items"] = [public_version(value) for value in versions]
    item["item_count"] = len(versions)
    return item


def public_schedule(row: sqlite3.Row | dict) -> dict:
    item = dict(row)
    item["device_ids"] = loads(item.pop("device_ids_json", "[]"), [])
    item["fixed_times"] = loads(item.pop("fixed_times_json", "[]"), [])
    item["enabled"] = bool(item["enabled"])
    item["dry_run"] = bool(item["dry_run"])
    item["preview_slots"] = [iso(value) for value in upcoming_slots(item, now(), 6)]
    return item


def public_run(row: sqlite3.Row | dict) -> dict:
    item = dict(row)
    item["dry_run"] = item["mode"] == "dry_run"
    if item.get('state')=='verified':
        from line_delivery26 import receipt
        try:valid=receipt(item,publish_api.get_job(item['job_id']),DATA)
        except Exception:valid=False
        if not valid:
            item.update(state='unknown',note='发布凭证不完整，禁止自动重试',error='缺少发布核验凭证')
            return item
    item["note"] = "试运行，不操作手机"  if item["dry_run"] else "真实发布按执行回执核验"
    if item['state']=='unknown' and not item['dry_run']:
        from line_delivery26 import supplementary
        supplement=supplementary(item,DATA)
        if supplement:item.update(supplement=supplement,note=supplement['note'])
    return item


def get_version(version_id: str) -> sqlite3.Row:
    with db() as conn:
        row = conn.execute("select * from package_versions where version_id=?", (version_id,)).fetchone()
    if not row:
        raise HTTPException(404, "确认版本不存在")
    return row


def get_group(group_id: str) -> dict:
    with db() as conn:
        row = conn.execute("select * from content_groups where group_id=?", (group_id,)).fetchone()
        if not row:
            raise HTTPException(404, "内容组不存在")
        return public_group(conn, row)


def get_schedule(schedule_id: str) -> sqlite3.Row:
    with db() as conn:
        row = conn.execute("select * from content_schedules where schedule_id=?", (schedule_id,)).fetchone()
    if not row:
        raise HTTPException(404, "定时计划不存在")
    return row


def clock(value: str, field: str = "时间") -> day_time:
    try:
        return datetime.strptime(str(value or ""), "%H:%M").time()
    except ValueError as exc:
        raise HTTPException(400, field + "格式应为 HH:MM") from exc


def calendar_date(value: str, field: str) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise HTTPException(400, field + "格式应为 YYYY-MM-DD") from exc


def slot_times(schedule: dict, day: date) -> list[datetime]:
    start = calendar_date(schedule.get("start_date", ""), "开始日期")
    end = calendar_date(schedule.get("end_date", ""), "结束日期")
    if start and day < start or end and day > end:
        return []
    zone = now().tzinfo
    if schedule["mode"] == "fixed":
        values = sorted({clock(value) for value in schedule.get("fixed_times", [])})
    else:
        first, last = clock(schedule["window_start"], "窗口开始"), clock(schedule["window_end"], "窗口结束")
        count = int(schedule.get("times_per_day") or 1)
        start_dt = datetime.combine(day, first, zone)
        end_dt = datetime.combine(day, last, zone)
        if end_dt <= start_dt:
            return []
        if count == 1:
            return [start_dt]
        step = (end_dt - start_dt) / (count - 1)
        return [start_dt + step * index for index in range(count)]
    return [datetime.combine(day, value, zone) for value in values]


def upcoming_slots(schedule: dict, after: datetime, limit: int = 1) -> list[datetime]:
    result = []
    for offset in range(0, 45):
        for value in slot_times(schedule, after.date() + timedelta(days=offset)):
            if value > after:
                result.append(value)
                if len(result) >= limit:
                    return result
    return result


def clean_devices(values: list[int]) -> list[int]:
    result = []
    for value in values:
        number = int(value)
        if not 1 <= number <= 10:
            raise HTTPException(400, "手机编号只能是 1～10")
        if number not in result:
            result.append(number)
    if not result:
        raise HTTPException(400, "请至少选择一台手机")
    factory_link.check_devices(result)
    return result


def validate_schedule(body: "ScheduleIn") -> dict:
    if body.mode not in ("fixed", "window"):
        raise HTTPException(400, "重复方式只支持固定时刻或窗口次数")
    if not body.dry_run:
        raise HTTPException(409, "第一阶段只开放定时试运行，真实循环尚未开放")
    group = get_group(body.group_id)
    devices = clean_devices(body.device_ids)
    fixed = sorted({value.strftime("%H:%M") for value in [clock(x) for x in body.fixed_times]})
    start = calendar_date(body.start_date, "开始日期")
    end = calendar_date(body.end_date, "结束日期")
    if start and end and end < start:
        raise HTTPException(400, "结束日期不能早于开始日期")
    if body.mode == "fixed" and not fixed:
        raise HTTPException(400, "固定时刻模式至少填写一个时间")
    if body.mode == "window":
        first, last = clock(body.window_start, "窗口开始"), clock(body.window_end, "窗口结束")
        if datetime.combine(date.today(), last) <= datetime.combine(date.today(), first):
            raise HTTPException(400, "窗口结束必须晚于窗口开始")
    candidate = {
        "mode": body.mode, "fixed_times": fixed, "window_start": body.window_start,
        "window_end": body.window_end, "times_per_day": body.times_per_day,
        "start_date": body.start_date, "end_date": body.end_date,
    }
    if not slot_times(candidate, now().date()) and not upcoming_slots(candidate, now(), 1):
        raise HTTPException(400, "日期范围内没有可执行时间")
    return {"group": group, "devices": devices, "fixed_times": fixed}


class ConfirmIn(BaseModel):
    package_id: str = Field(min_length=8, max_length=80)


class GroupIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    platform: str
    version_ids: list[str] = Field(default_factory=list, max_length=200)


class ScheduleIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    group_id: str
    device_ids: list[int] = Field(min_length=1, max_length=10)
    mode: str = "fixed"
    fixed_times: list[str] = Field(default_factory=list, max_length=12)
    window_start: str = "09:00"
    window_end: str = "21:00"
    times_per_day: int = Field(default=1, ge=1, le=12)
    stagger_min: float = Field(default=5, ge=0, le=1440)
    start_date: str = ""
    end_date: str = ""
    dry_run: bool = True


class ImmediateIn(BaseModel):
    version_id: str
    device_ids: list[int] = Field(min_length=1, max_length=10)
    stagger_min: float = Field(default=0, ge=0, le=1440)
    dry_run: bool = True
    author: str = Field(default="", max_length=40)
    visibility: str = "private"
    prepare_only: bool = True
    test_ack: str = Field(default="", max_length=40)
    request_key: str = Field(default="", max_length=80)


@app.get("/capabilities")
def capabilities():
    return {
        "ok": True, "mode": "A", "real_schedule": False, "dry_run": True,
        "real_one_click": "private_single_media", "live_formats":{"douyin":["image","mp4"],"xhs":["image"]}, "native_tags_max":2, "ai_at_runtime": False,
    }


@app.post("/versions/confirm")
def confirm_version(body: ConfirmIn, request: Request):
    require_login(request)
    with pack_db() as conn:
        package = conn.execute("select * from publish_packages where package_id=?", (body.package_id,)).fetchone()
    if not package:
        raise HTTPException(404, "发布包不存在")
    package = dict(package)
    import line_dispatch29
    automatic=line_dispatch29.package_ok(package)
    if not package.get("confirmed") and not automatic:
        raise HTTPException(409, "请先在发布包中保存并勾选已人工核对")
    snapshot = {
        "package_id": body.package_id, "platform": package["platform"], "topic": package["topic"],
        "material_ids": loads(package["material_ids_json"], []), "title": package["title"].strip(),
        "body": package["body"].strip(), "hashtags": loads(package["hashtags_json"], []),
        "comment": package["comment"], "image_tags": loads(package["image_tags_json"], []),
    }
    if not snapshot["title"] or not snapshot["body"]:
        raise HTTPException(400, "标题和正文齐全后才能确认备稿")
    if snapshot["platform"] not in ("xhs", "douyin"):
        raise HTTPException(400, "发布包平台不正确")
    snapshot["final_text"] = snapshot["body"] + ("\n" + " ".join("#" + str(x).lstrip("#") for x in snapshot["hashtags"]) if snapshot["hashtags"] else "")
    if len(snapshot["material_ids"]) == 1:
        with sqlite3.connect(publish_api.APP_DB.as_uri()+"?mode=ro",uri=True) as src:
            row=src.execute("select path,kind from materials where id=?",(snapshot["material_ids"][0],)).fetchone()
        if row and (row[1]=="image" or (row[1]=="video" and snapshot["platform"]=="douyin")):
            f=Path(row[0] or "")
            import line_bridge
            if (f.parent!=(DATA/"materials").resolve() and not line_bridge.check(snapshot['material_ids'][0],f)):
                raise HTTPException(409,"素材路径、大小异常或文件缺失")
            import line_delivery26 as gate
            snapshot.update(gate.fingerprint(f,row[1],snapshot['platform']))
    factory_link.validate(snapshot)
    digest = hashlib.sha256(json.dumps(snapshot, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
    with db() as conn:
        old = conn.execute("select * from package_versions where package_id=? and content_hash=?", (body.package_id, digest)).fetchone()
        if old:
            return {"ok": True, "duplicate": True, "version": public_version(old)}
        number = conn.execute("select coalesce(max(version_no),0)+1 from package_versions where package_id=?", (body.package_id,)).fetchone()[0]
        version_id = uuid.uuid4().hex
        stamp = iso()
        conn.execute(
            """insert into package_versions(version_id,package_id,version_no,platform,title,snapshot_json,content_hash,confirmed_at,created_at)
               values(?,?,?,?,?,?,?,?,?)""",
            (version_id, body.package_id, number, snapshot["platform"], snapshot["title"],
             json.dumps(snapshot, ensure_ascii=False), digest, stamp, stamp),
        )
        event(conn, "version", version_id, "confirmed", ("F29 单次授权，程序核对并冻结第 %d 版" if automatic else "人工确认并冻结发布包第 %d 版") % number)
        row = conn.execute("select * from package_versions where version_id=?", (version_id,)).fetchone()
    return {"ok": True, "duplicate": False, "version": public_version(row)}


@app.get("/versions")
def versions(platform: str = Query(default=""), limit: int = Query(default=100, ge=1, le=200)):
    sql, args = "select * from package_versions", []
    if platform:
        sql += " where platform=?"
        args.append(platform)
    sql += " order by created_at desc limit ?"
    args.append(limit)
    with db() as conn:
        rows = list(conn.execute(sql, args))
    return {"ok": True, "items": [public_version(row) for row in rows]}


@app.get("/versions/{version_id}")
def version_detail(version_id: str):
    return {"ok": True, "version": public_version(get_version(version_id))}


@app.post("/groups")
def create_group(body: GroupIn, request: Request):
    require_login(request)
    if body.platform not in ("xhs", "douyin"):
        raise HTTPException(400, "平台不正确")
    group_id = uuid.uuid4().hex
    with db() as conn:
        stamp = iso()
        conn.execute("insert into content_groups(group_id,name,platform,created_at,updated_at) values(?,?,?,?,?)", (group_id, body.name.strip(), body.platform, stamp, stamp))
        event(conn, "group", group_id, "created", body.name.strip())
    replace_group_items(group_id, body.version_ids, body.platform)
    return {"ok": True, "group": get_group(group_id)}


@app.get("/groups")
def groups(platform: str = Query(default="")):
    sql, args = "select * from content_groups", []
    if platform:
        sql += " where platform=?"
        args.append(platform)
    sql += " order by updated_at desc"
    with db() as conn:
        items = [public_group(conn, row) for row in conn.execute(sql, args)]
    return {"ok": True, "items": items}


def replace_group_items(group_id: str, version_ids: list[str], platform: str) -> None:
    unique = list(dict.fromkeys(version_ids))
    with db() as conn:
        enabled = conn.execute("select count(*) from content_schedules where group_id=? and enabled=1", (group_id,)).fetchone()[0]
        if enabled:
            raise HTTPException(409, "内容组已被启用中的计划使用，请先停用计划再改顺序")
        for version_id in unique:
            row = conn.execute("select platform from package_versions where version_id=?", (version_id,)).fetchone()
            if not row or row["platform"] != platform:
                raise HTTPException(400, "内容组只能加入同平台的已确认版本")
        conn.execute("delete from content_group_items where group_id=?", (group_id,))
        for position, version_id in enumerate(unique):
            conn.execute("insert into content_group_items(group_id,position,version_id,created_at) values(?,?,?,?)", (group_id, position, version_id, iso()))
        conn.execute("update content_groups set updated_at=? where group_id=?", (iso(), group_id))
        event(conn, "group", group_id, "items_updated", "共 %d 篇，按顺序取稿" % len(unique))


@app.put("/groups/{group_id}")
def update_group(group_id: str, body: GroupIn, request: Request):
    require_login(request)
    group = get_group(group_id)
    if body.platform != group["platform"]:
        raise HTTPException(400, "内容组平台不能变更")
    with db() as conn:
        conn.execute("update content_groups set name=?,updated_at=? where group_id=?", (body.name.strip(), iso(), group_id))
    replace_group_items(group_id, body.version_ids, body.platform)
    return {"ok": True, "group": get_group(group_id)}


@app.post("/schedules")
def create_schedule(body: ScheduleIn, request: Request):
    require_login(request)
    checked = validate_schedule(body)
    schedule_id = uuid.uuid4().hex
    stamp = iso()
    with db() as conn:
        conn.execute(
            """insert into content_schedules(schedule_id,name,group_id,platform,device_ids_json,mode,fixed_times_json,
               window_start,window_end,times_per_day,stagger_min,start_date,end_date,enabled,dry_run,created_at,updated_at)
               values(?,?,?,?,?,?,?,?,?,?,?,?,?,0,1,?,?)""",
            (schedule_id, body.name.strip(), body.group_id, checked["group"]["platform"], json.dumps(checked["devices"]),
             body.mode, json.dumps(checked["fixed_times"]), body.window_start, body.window_end, body.times_per_day,
             body.stagger_min, body.start_date, body.end_date, stamp, stamp),
        )
        event(conn, "schedule", schedule_id, "created", "仅保存，未启用；试运行")
    return {"ok": True, "schedule": public_schedule(get_schedule(schedule_id))}


@app.get("/schedules")
def schedules():
    with db() as conn:
        rows = list(conn.execute("select * from content_schedules order by updated_at desc"))
    return {"ok": True, "items": [public_schedule(row) for row in rows]}


@app.put("/schedules/{schedule_id}")
def update_schedule(schedule_id: str, body: ScheduleIn, request: Request):
    require_login(request)
    old = get_schedule(schedule_id)
    if old["enabled"]:
        raise HTTPException(409, "请先停用计划再修改")
    checked = validate_schedule(body)
    with db() as conn:
        conn.execute(
            """update content_schedules set name=?,group_id=?,platform=?,device_ids_json=?,mode=?,fixed_times_json=?,
               window_start=?,window_end=?,times_per_day=?,stagger_min=?,start_date=?,end_date=?,cursor=0,next_run_at='',updated_at=?
               where schedule_id=?""",
            (body.name.strip(), body.group_id, checked["group"]["platform"], json.dumps(checked["devices"]), body.mode,
             json.dumps(checked["fixed_times"]), body.window_start, body.window_end, body.times_per_day, body.stagger_min,
             body.start_date, body.end_date, iso(), schedule_id),
        )
        event(conn, "schedule", schedule_id, "updated", "修改后仍为停用状态")
    return {"ok": True, "schedule": public_schedule(get_schedule(schedule_id))}


@app.post("/schedules/{schedule_id}/enable")
def enable_schedule(schedule_id: str, request: Request):
    require_login(request)
    ops_api.require_auto()
    row = get_schedule(schedule_id)
    clean_devices(loads(row["device_ids_json"], []))
    if not row["dry_run"]:
        raise HTTPException(409, "真实循环尚未开放")
    group = get_group(row["group_id"])
    if not group["items"]:
        raise HTTPException(400, "内容组没有已确认稿件，不能启用")
    schedule = public_schedule(row)
    slots = upcoming_slots(schedule, now(), 1)
    if not slots:
        raise HTTPException(400, "日期范围内没有下一次执行时间")
    with db() as conn:
        conn.execute("update content_schedules set enabled=1,next_run_at=?,last_result='',updated_at=? where schedule_id=?", (iso(slots[0]), iso(), schedule_id))
        event(conn, "schedule", schedule_id, "enabled", "启用试运行；下次 " + iso(slots[0]))
    return {"ok": True, "schedule": public_schedule(get_schedule(schedule_id))}


@app.post("/schedules/{schedule_id}/disable")
def disable_schedule(schedule_id: str, request: Request):
    require_login(request)
    with db() as conn:
        conn.execute("update content_schedules set enabled=0,next_run_at='',updated_at=? where schedule_id=?", (iso(), schedule_id))
        conn.execute("update content_runs set state='cancelled',error='计划停用，尚未提交执行',updated_at=? where schedule_id=? and state='queued' and job_id=''", (iso(), schedule_id))
        event(conn, "schedule", schedule_id, "disabled", "停止新排程；已提交状态机的任务保持原回执")
    return {"ok": True, "schedule": public_schedule(get_schedule(schedule_id))}


def insert_run(
    conn: sqlite3.Connection, schedule_id: str, slot: datetime, run_at: datetime,
    version_id: str, platform: str, device_id: int, mode: str = "dry_run",
    author: str = "", visibility: str = "", request_key: str = "",
) -> str:
    ops_api.require_auto()
    run_id = uuid.uuid4().hex
    stamp = iso()
    conn.execute(
        """insert into content_runs(run_id,schedule_id,slot_at,run_at,version_id,platform,device_id,mode,request_key,author,visibility,state,created_at,updated_at)
           values(?,?,?,?,?,?,?,?,?,?,?,'queued',?,?)""",
        (run_id, schedule_id, iso(slot), iso(run_at), version_id, platform, device_id, mode,
         request_key, author, visibility, stamp, stamp),
    )
    event(conn, "run", run_id, "queued", "已绑定确认版本；不会到点调用 AI")
    return run_id


def checked_version(version_id,platform,live=False):
    version=public_version(get_version(version_id))
    snap=version["snapshot"]
    if (version["platform"]!=platform or snap.get("platform")!=platform or
        not snap.get("title","").strip() or not snap.get("body","").strip()):
        raise HTTPException(409,"确认稿不完整或平台不一致")
    factory_link.validate(snap,live)
    return snap


def materialize_due() -> None:
    rows = []
    with db() as conn:
        rows = list(conn.execute("select * from content_schedules where enabled=1 and dry_run=1 and next_run_at<>'' and next_run_at<=?", (iso(),)))
    for old in rows:
        slot = dt(old["next_run_at"])
        with db() as conn:
            conn.execute("begin immediate")
            current = conn.execute("select * from content_schedules where schedule_id=? and enabled=1 and next_run_at=?", (old["schedule_id"], old["next_run_at"])).fetchone()
            if not current:
                continue
            following = upcoming_slots(public_schedule(current), slot, 1)
            next_value = iso(following[0]) if following else ""
            if ops_api.is_manual():
                conn.execute("update content_schedules set next_run_at=?,enabled=?,last_result='转人工，已跳过本时段',updated_at=? where schedule_id=?", (next_value,int(bool(following)),iso(),old["schedule_id"]))
                event(conn,"schedule",old["schedule_id"],"paused_skip","暂停时不生成任务、不移动取稿顺序")
                continue
            if now() - slot > MISS_GRACE:
                conn.execute("update content_schedules set next_run_at=?,enabled=?,last_result='错过执行时间，已跳过',updated_at=? where schedule_id=?", (next_value, int(bool(following)), iso(), old["schedule_id"]))
                event(conn, "schedule", old["schedule_id"], "slot_skipped", "超过2分钟未执行，不补跑")
                continue
            items = list(conn.execute("select version_id from content_group_items where group_id=? order by position", (old["group_id"],)))
            if not items:
                conn.execute("update content_schedules set next_run_at=?,enabled=?,last_result='备稿不足，已跳过',updated_at=? where schedule_id=?", (next_value, int(bool(following)), iso(), old["schedule_id"]))
                event(conn, "schedule", old["schedule_id"], "no_content", "缺稿跳过，不调用AI、不复用旧稿")
                continue
            version = items[current["cursor"] % len(items)]["version_id"]
            try:
                devices = clean_devices(loads(current["device_ids_json"], []))
                checked_version(version,current["platform"])
            except HTTPException as error:
                conn.execute("update content_schedules set next_run_at=?,enabled=?,last_result=?,updated_at=? where schedule_id=?",(next_value,int(bool(following)),"已跳过，"+str(error.detail),iso(),old["schedule_id"]))
                event(conn,"schedule",old["schedule_id"],"invalid_skip",str(error.detail))
                continue
            for index, device_id in enumerate(devices):
                insert_run(conn, current["schedule_id"], slot, slot + timedelta(minutes=current["stagger_min"] * index), version, current["platform"], device_id)
            conn.execute("update content_schedules set cursor=cursor+1,next_run_at=?,last_run_at=?,last_result='已生成试运行队列',updated_at=? where schedule_id=?", (next_value, iso(), iso(), old["schedule_id"]))


def submit_due_runs() -> None:
    claimed = []
    with db() as conn:
        rows = list(conn.execute("select * from content_runs where state='queued' and claimed_at='' and run_at<=? order by run_at limit 8", (iso(),)))
        for row in rows:
            cursor = conn.execute("update content_runs set claimed_at=? where run_id=? and state='queued' and claimed_at=''", (iso(), row["run_id"]))
            if cursor.rowcount == 1:
                claimed.append(dict(row))
    for run in claimed:
        try:
            if ops_api.is_manual():
                raise RuntimeError("全局转人工，未提交执行")
            snap = checked_version(run["version_id"],run["platform"],run["mode"]=="live")
            confirmed = snap if run["mode"]=="live" else None
            if confirmed is not None:
                if (now()-dt(run["run_at"])).total_seconds()>90:raise RuntimeError("真实验收请求已过期，请重新确认")
                confirmed["prepare_only"]=bool(run["prepare_only"])
            job, _ = publish_api.insert_job(
                publish_api.JobIn(platform=run["platform"], device_id=run["device_id"], draft_id=0, mode=run["mode"], client_token="content-auto-" + run["run_id"]),
                run_at=dt(run["run_at"]), confirmed_snapshot=confirmed,
                version_id=run["version_id"], author=run["author"], visibility=run["visibility"],
            )
            with db() as conn:
                conn.execute("update content_runs set state='submitted',job_id=?,updated_at=? where run_id=?", (job["job_id"], iso(), run["run_id"]))
                event(conn, "run", run["run_id"], "submitted", "已进入现有发布状态机：" + job["job_id"])
        except Exception as exc:
            with db() as conn:
                conn.execute("update content_runs set state='review',error=?,updated_at=? where run_id=?", (str(exc)[:600], iso(), run["run_id"]))
                event(conn, "run", run["run_id"], "review", str(exc))


def sync_runs() -> None:
    with db() as conn:
        rows = list(conn.execute("select * from content_runs where state='submitted' and job_id<>'' limit 30"))
    for row in rows:
        try:
            job = publish_api.get_job(row["job_id"])
            if job["state"] not in TERMINAL:
                continue
            target = job["state"] if job["state"] in TERMINAL else "review"
            from line_delivery26 import receipt
            error=job["error"]
            if target=='verified' and not receipt(row,job,DATA):
                target,error='unknown','未找到与本次执行匹配的私密作品凭证，禁止重发'
            with db() as conn:
                conn.execute("update content_runs set state=?,error=?,updated_at=? where run_id=? and state='submitted'", (target, error, iso(), row["run_id"]))
                event(conn, "run", row["run_id"], target, error or "发布状态机已结束")
        except Exception as exc:
            with db() as conn:
                event(conn, "run", row["run_id"], "sync_deferred", str(exc))


def worker() -> None:
    while True:
        try:
            materialize_due()
            submit_due_runs()
            sync_runs()
        except Exception:
            pass
        time.sleep(0.5)


def start_worker() -> None:
    global worker_started
    with WORKER_LOCK:
        if worker_started:
            return
        worker_started = True
    publish_api.start_worker()
    threading.Thread(target=worker, name="hid-content-auto-scheduler", daemon=True).start()


@app.post("/runs/one-click", status_code=202)
def one_click(body: ImmediateIn, request: Request):
    require_login(request)
    ops_api.require_auto()
    version = get_version(body.version_id)
    if not body.dry_run:
        import line_accept27
        line_accept27.guard_submission(body,version)
        import line_dispatch29
        line_dispatch29.guard(body,version)
    devices = clean_devices(body.device_ids)
    live = not body.dry_run
    checked_version(body.version_id,version["platform"],live)
    if live:
        ops_api.require_auto()
        if len(devices)!=1 or devices[0] not in (1,2) or version["platform"] not in ("xhs","douyin"):
            raise HTTPException(409, "仅支持 1 或 2 号机单独验收")
        expected = "确认仅准备" if body.prepare_only else "确认仅自己可见发布"
        if body.test_ack != expected or body.visibility!="private" or body.stagger_min:
            raise HTTPException(409,"仅允许即刻私密验收，请核对确认语、范围和时间")
        snapshot=public_version(version)["snapshot"]
        if not snapshot.get("media_sha256") or len(snapshot.get("material_ids") or [])!=1 or snapshot.get("comment","").strip():
            raise HTTPException(409,"需重新确认单图或抖音视频稿，且首评需留空")
        if len(body.author.strip()) < 2:
            raise HTTPException(400, "请填写平台本人主页显示名")
        if len(body.request_key) < 8:
            raise HTTPException(400, "缺少本次真实发布请求编号")
        with db() as conn:
            old = conn.execute("select run_id from content_runs where request_key=?", (body.request_key,)).fetchone()
            if old:
                return {"ok": True, "duplicate": True, "run_ids": [old["run_id"]], "note": "同一次点击已登记，不会重复发布"}
            verified = conn.execute(
                "select 1 from content_runs where version_id=? and device_id=? and mode='live' and state in ('verified','unknown')",
                (body.version_id,devices[0]),
            ).fetchone()
            if verified:
                raise HTTPException(409, "已有核验成功或结果不明的发布，禁止重发")
        import line_bridge
        import line_delivery26 as gate
        gate.tags(snapshot)
        key26=gate.key(snapshot.get('title'))
        if not 6<=len(key26)<=48 or len(set(key26))<4:raise HTTPException(409,'核验标题需要 6–48 个有效字符，至少四个不同字符')
        line_bridge.check_request(snapshot,devices,body.prepare_only)
        factory_link.ready_for_phone(devices[0],version["platform"])
        if not body.prepare_only:
            from factory_api import inspect as check_copy, Inspection
            if check_copy(Inspection(version_id=body.version_id,device_id=devices[0]))["blocked"]:
                raise HTTPException(409,"已有相同图文的发布或待核记录，请核对回执")
        if publish_api.has_live_inflight(devices[0]):
            raise HTTPException(409, "已有真实发布在执行或等待回执，不能并发创建")

    slot = now()
    run_ids = []
    batch_id = "manual-" + uuid.uuid4().hex
    with db() as conn:
        if not live and body.request_key:
            conn.execute("begin immediate")
            batch_id="dry-"+hashlib.sha256(body.request_key.encode()).hexdigest()
            seen=list(conn.execute("select run_id,version_id,device_id from content_runs where schedule_id=? order by rowid",(batch_id,)))
            if seen:
                if [(r["version_id"],r["device_id"]) for r in seen]!=[(body.version_id,n) for n in devices]:
                    raise HTTPException(409,"试运行请求已使用，请刷新后核对")
                return {"ok":True,"duplicate":True,"run_ids":[r["run_id"] for r in seen],"note":"已登记本次试运行"}
        if live:
            conn.execute("begin immediate")
            old = conn.execute("select run_id from content_runs where request_key=?", (body.request_key,)).fetchone()
            if old:
                return {"ok": True, "duplicate": True, "run_ids": [old["run_id"]], "note": "同一次点击已登记，不会重复发布"}
            busy = conn.execute(
                "select 1 from content_runs where mode='live' and (state in ('queued','submitted') or (version_id=? and device_id=? and state in ('verified','unknown'))) limit 1",(body.version_id,devices[0])
            ).fetchone()
            if busy:
                raise HTTPException(409, "已有真实执行记录，等待当前回执后再操作")
            publish_api.authorize_live(request)
        for index, device_id in enumerate(devices):
            run_ids.append(insert_run(
                conn, batch_id, slot, slot + timedelta(minutes=body.stagger_min * index),
                body.version_id, version["platform"], device_id, "live" if live else "dry_run",
                body.author.strip() if live else "", body.visibility if live else "",
                body.request_key if live else "",
            ))
            if live:
                conn.execute("update content_runs set prepare_only=? where run_id=?",(int(body.prepare_only),run_ids[-1]))
    return {
        "ok": True, "duplicate": False, "run_ids": run_ids,
        "note": "单次验收已排队，仅准备任务不会提交作品" if live else "只创建确认稿试运行，不调用AI、不操作手机",
    }


@app.post("/schedules/{schedule_id}/run-now", status_code=202)
def run_schedule_now(schedule_id: str, request: Request):
    require_login(request)
    ops_api.require_auto()
    row = get_schedule(schedule_id)
    clean_devices(loads(row["device_ids_json"], []))
    if not row["dry_run"]:
        raise HTTPException(409, "真实循环尚未开放")
    slot = now()
    run_ids = []
    batch_id = "manual-" + uuid.uuid4().hex
    with db() as conn:
        conn.execute("begin immediate")
        items = list(conn.execute("select version_id from content_group_items where group_id=? order by position", (row["group_id"],)))
        if not items:
            raise HTTPException(400, "备稿不足，未执行")
        version_id = items[row["cursor"] % len(items)]["version_id"]
        checked_version(version_id,row["platform"])
        for index, device_id in enumerate(clean_devices(loads(row["device_ids_json"], []))):
            run_ids.append(insert_run(conn, batch_id, slot, slot + timedelta(minutes=row["stagger_min"] * index), version_id, row["platform"], device_id))
        conn.execute("update content_schedules set cursor=cursor+1,last_run_at=?,last_result='人工立即试运行',updated_at=? where schedule_id=?", (iso(), iso(), schedule_id))
        event(conn, "schedule", schedule_id, "run_now", "取下一篇确认稿，不改变原每日下次时刻")
    return {"ok": True, "run_ids": run_ids}


@app.get("/runs")
def runs(state: str = Query(default=""), limit: int = Query(default=100, ge=1, le=200)):
    sql, args = "select r.*,v.title from content_runs r join package_versions v on v.version_id=r.version_id", []
    if state == "attention":
        sql += " where r.state in ('failed','unknown','review')"
    elif state:
        sql += " where r.state=?"
        args.append(state)
    sql += " order by r.created_at desc limit ?"
    args.append(limit)
    with db() as conn:
        items = [public_run(row) for row in conn.execute(sql, args)]
    return {"ok": True, "items": items}


@app.get("/runs/{run_id}")
def run_detail(run_id: str):
    with db() as conn:
        row = conn.execute("select * from content_runs where run_id=?", (run_id,)).fetchone()
        if not row:
            raise HTTPException(404, "执行记录不存在")
        events = [dict(value) for value in conn.execute("select action,detail,created_at from content_events where entity_type='run' and entity_id=? order by id", (run_id,))]
    result = {"ok": True, "run": public_run(row), "version": public_version(get_version(row["version_id"])), "events": events}
    if row["job_id"]:
        result["publish_job"] = publish_api.detail(row["job_id"], None)
    return result


init_storage()
