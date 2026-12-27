# -*- coding: utf-8 -*-
"""HID 手机 1-10 多人设配置。

沿用运行版主程序既有约定：devices.profile_id -> settings.ai_profile_<id>。
A 线为 settings.ai（profile_id=0）；B 线为 settings.ai_profile_2。
B 线资料未填完整时使用 mock 保护性静默，绝不回退到 A 线冒充回复。
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

HOME = Path(__file__).resolve().parents[2]
DATA = HOME / "data"
APP_DB = DATA / "app.db"
EXT_DB = DATA / "profile_ext.db"
PROFILE_ID = 2
WRITE_LOCK = threading.Lock()

app = FastAPI(title="HID profile extension", docs_url=None, redoc_url=None, openapi_url=None)


def now_text() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def app_db(write: bool = False) -> sqlite3.Connection:
    if write:
        conn = sqlite3.connect(str(APP_DB), timeout=15)
    else:
        conn = sqlite3.connect(APP_DB.as_uri() + "?mode=ro", uri=True, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("pragma busy_timeout=15000")
    return conn


def ext_db() -> sqlite3.Connection:
    conn = sqlite3.connect(str(EXT_DB), timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("pragma busy_timeout=15000")
    return conn


def default_bindings() -> dict[int, int]:
    return {device_id: (PROFILE_ID if device_id in (8, 9, 10) else 0) for device_id in range(1, 11)}


def init_storage() -> None:
    with ext_db() as conn:
        conn.executescript(
            """
            create table if not exists meta(key text primary key,value text not null);
            create table if not exists profile_audit(
              id integer primary key autoincrement,
              action text not null,
              detail_json text not null,
              created_at text not null
            );
            """
        )
        if not conn.execute("select 1 from meta where key='bindings'").fetchone():
            conn.execute(
                "insert into meta(key,value) values('bindings',?)",
                (json.dumps(default_bindings()),),
            )


def setting(conn: sqlite3.Connection, key: str) -> dict:
    row = conn.execute("select value from settings where key=?", (key,)).fetchone()
    if not row:
        return {}
    try:
        value = json.loads(row[0])
        return value if isinstance(value, dict) else {}
    except (TypeError, ValueError):
        return {}


def profile_ready(value: dict) -> bool:
    return (
        len(str(value.get("persona") or "").strip()) >= 20
        and bool(str(value.get("script") or "").strip())
        and bool(str(value.get("knowledge") or "").strip())
    )


def ensure_initialized() -> None:
    """只在首次建立 B 线空档案时写一次；连接密钥保持主程序原有加密形式。"""
    init_storage()
    with WRITE_LOCK, app_db(write=True) as conn:
        columns = [row[1] for row in conn.execute("pragma table_info(devices)")]
        if "profile_id" not in columns:
            conn.execute("alter table devices add column profile_id integer default 0")
        if conn.execute("select 1 from settings where key='ai_profile_2'").fetchone():
            return
        base = setting(conn, "ai")
        if not base:
            raise RuntimeError("主程序尚未配置 AI，不能建立第二套人设")
        blank = dict(base)
        blank.update({
            "provider": "mock",
            "profile_id": PROFILE_ID,
            "name": "第二套人设（待填写）",
            "persona": "",
            "script": "",
            "knowledge": "",
            "enabled": False,
            "updated_at": now_text(),
        })
        conn.execute(
            "insert into settings(key,value) values('ai_profile_2',?)",
            (json.dumps(blank, ensure_ascii=False),),
        )
        audit("init_profile", {"profile_id": PROFILE_ID, "provider": "mock", "bindings": default_bindings()})


def audit(action: str, detail: dict) -> None:
    with ext_db() as conn:
        conn.execute(
            "insert into profile_audit(action,detail_json,created_at) values(?,?,?)",
            (action, json.dumps(detail, ensure_ascii=False), now_text()),
        )


def desired_bindings() -> dict[int, int]:
    init_storage()
    with ext_db() as conn:
        row = conn.execute("select value from meta where key='bindings'").fetchone()
    try:
        raw = json.loads(row[0]) if row else {}
    except (TypeError, ValueError):
        raw = {}
    result = default_bindings()
    for key, value in raw.items():
        try:
            device_id, profile_id = int(key), int(value)
        except (TypeError, ValueError):
            continue
        if 1 <= device_id <= 10 and profile_id in (0, PROFILE_ID):
            result[device_id] = profile_id
    return result


def sync_existing() -> dict[int, int]:
    """只给主库中已经存在的手机写绑定；5-10 的空位只在扩展库预留。"""
    desired = desired_bindings()
    with WRITE_LOCK, app_db(write=True) as conn:
        rows = list(conn.execute("select id,profile_id from devices where id between 1 and 10"))
        changed = []
        for row in rows:
            wanted = desired.get(int(row["id"]), 0)
            if int(row["profile_id"] or 0) != wanted:
                conn.execute("update devices set profile_id=? where id=?", (wanted, row["id"]))
                changed.append(row["id"])
    if changed:
        audit("sync_devices", {"device_ids": changed, "bindings": {str(x): desired[x] for x in changed}})
    return desired


class ProfileIn(BaseModel):
    name: str = Field(default="第二套人设", max_length=80)
    persona: str = Field(default="", max_length=20000)
    script: str = Field(default="", max_length=30000)
    knowledge: str = Field(default="", max_length=50000)


class BindingsIn(BaseModel):
    bindings: dict[str, int]


def public_state() -> dict:
    ensure_initialized()
    desired = sync_existing()
    with app_db() as conn:
        base = setting(conn, "ai")
        second = setting(conn, "ai_profile_2")
        actual = {
            int(row["id"]): {
                "id": int(row["id"]),
                "name": row["name"],
                "registered": True,
                "enabled": bool(row["enabled"]),
                "control_mode": row["control_mode"],
                "phone_online": bool(row["phone_online"]),
                "actual_profile_id": int(row["profile_id"] or 0),
            }
            for row in conn.execute(
                """select id,name,enabled,control_mode,profile_id,
                   case when phone_last_seen is not null and
                     julianday('now')-julianday(phone_last_seen)<45.0/86400
                   then 1 else 0 end phone_online from devices where id between 1 and 10"""
            )
        }
    ready = profile_ready(second)
    devices = []
    for device_id in range(1, 11):
        item = actual.get(device_id) or {
            "id": device_id,
            "name": "手机%d" % device_id,
            "registered": False,
            "enabled": False,
            "control_mode": "",
            "phone_online": False,
            "actual_profile_id": None,
        }
        item["profile_id"] = desired[device_id]
        item["reserved"] = not item["registered"]
        devices.append(item)
    return {
        "ok": True,
        "profiles": [
            {
                "profile_id": 0,
                "name": "默认人设 A（现有霖哥）",
                "ready": True,
                "persona_length": len(str(base.get("persona") or "")),
                "script_length": len(str(base.get("script") or "")),
                "knowledge_length": len(str(base.get("knowledge") or "")),
                "persona_md5": hashlib.md5(str(base.get("persona") or "").encode()).hexdigest()[:8],
                "script_md5": hashlib.md5(str(base.get("script") or "").encode()).hexdigest()[:8],
                "provider": base.get("provider") or "",
            },
            {
                "profile_id": PROFILE_ID,
                "name": str(second.get("name") or "第二套人设"),
                "ready": ready,
                "provider": second.get("provider") or "mock",
                "persona": str(second.get("persona") or ""),
                "script": str(second.get("script") or ""),
                "knowledge": str(second.get("knowledge") or ""),
                "persona_length": len(str(second.get("persona") or "")),
                "script_length": len(str(second.get("script") or "")),
                "knowledge_length": len(str(second.get("knowledge") or "")),
                "protection": "ready" if ready else "mock_silent",
            },
        ],
        "devices": devices,
        "note": "B 资料未完整时使用 mock 保护性静默，不调用 AI、不回复，也不回退到 A。",
    }


@app.get("/state")
def state(request: Request):
    return public_state()


@app.put("/profiles/2")
def save_profile(body: ProfileIn, request: Request):
    ensure_initialized()
    name = body.name.strip() or "第二套人设"
    candidate = {
        "persona": body.persona.strip(),
        "script": body.script.strip(),
        "knowledge": body.knowledge.strip(),
    }
    ready = profile_ready(candidate)
    with WRITE_LOCK, app_db(write=True) as conn:
        base = setting(conn, "ai")
        if not base:
            raise HTTPException(409, "默认 AI 配置不存在")
        value = dict(base)
        value.update(candidate)
        value.update({
            "profile_id": PROFILE_ID,
            "name": name,
            "enabled": ready,
            "updated_at": now_text(),
        })
        if not ready:
            value["provider"] = "mock"
        conn.execute(
            "update settings set value=? where key='ai_profile_2'",
            (json.dumps(value, ensure_ascii=False),),
        )
    audit("save_profile", {
        "profile_id": PROFILE_ID,
        "name": name,
        "ready": ready,
        "lengths": {key: len(text) for key, text in candidate.items()},
        "md5": {key: hashlib.md5(text.encode()).hexdigest()[:8] for key, text in candidate.items()},
    })
    return public_state()


@app.put("/bindings")
def save_bindings(body: BindingsIn, request: Request):
    desired = desired_bindings()
    changed = {}
    for raw_device, raw_profile in body.bindings.items():
        try:
            device_id, profile_id = int(raw_device), int(raw_profile)
        except (TypeError, ValueError):
            raise HTTPException(400, "手机编号或人设编号无效")
        if not 1 <= device_id <= 10 or profile_id not in (0, PROFILE_ID):
            raise HTTPException(400, "只支持手机 1～10，以及默认 A / 第二套 B")
        desired[device_id] = profile_id
        changed[str(device_id)] = profile_id
    with ext_db() as conn:
        conn.execute(
            "insert into meta(key,value) values('bindings',?) on conflict(key) do update set value=excluded.value",
            (json.dumps(desired),),
        )
    audit("save_bindings", {"changed": changed})
    return public_state()


@app.get("/audit")
def history(request: Request):
    with ext_db() as conn:
        rows = [dict(row) for row in conn.execute(
            "select id,action,detail_json,created_at from profile_audit order by id desc limit 30"
        )]
    for row in rows:
        try:
            row["detail"] = json.loads(row.pop("detail_json"))
        except (TypeError, ValueError):
            row["detail"] = {}
    return {"ok": True, "items": rows}


init_storage()
