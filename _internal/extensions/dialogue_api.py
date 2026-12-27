# -*- coding: utf-8 -*-
"""只读对话接口（8789）

为什么有这个文件：
    12-12 21:26 那个包把后端 `GET /api/admin/dialogue` 丢了（实测 404），
    私信页「看对话」没接口可用。主程序是 exe，热改不了，所以外挂一个只读小服务：
      · 只读打开 data/app.db（mode=ro），不写一个字节
      · 独立端口 8789，不碰 8787 主程序和 wechat_addons 的 8788
      · 前端 hid-restore.js 的抽屉调这里

接口：
    GET /health
    GET /dialogue?account_key=&contact=&anchor=&limit=120&hours=6
        contact 有值 → 按联系人取（dialogue.contact 只有 268 条有值）
        contact 为空 → 按账号 + 锚点时间窗取（新写入的 contact 都是空串）
        返回按时间升序
"""
import os
import sqlite3
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware

HOME = Path(__file__).resolve().parents[2]          # ...\HID中控
DB = HOME / "data" / "app.db"
PORT = int(os.environ.get("HID_DIALOGUE_PORT", "8789"))

app = FastAPI(title="HID dialogue (read-only)", docs_url=None, redoc_url=None)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET"],
    allow_headers=["*"],
)


def ro():
    return sqlite3.connect("file:%s?mode=ro" % DB.as_posix(), uri=True, timeout=5)


def _rows(sql, args, limit):
    conn = ro()
    conn.row_factory = sqlite3.Row
    try:
        rows = [dict(r) for r in conn.execute(sql, args).fetchmany(limit)]
    finally:
        conn.close()
    rows.reverse()
    return rows


@app.get("/health")
def health():
    try:
        conn = ro()
        try:
            n = conn.execute("select count(*) from dialogue").fetchone()[0]
        finally:
            conn.close()
        return {"ok": True, "db": str(DB), "dialogue": n, "readonly": True, "port": PORT}
    except Exception as exc:                                  # noqa: BLE001
        return {"ok": False, "error": str(exc), "db": str(DB), "port": PORT}


@app.get("/inbox")
def inbox(limit: int = Query(400, ge=1, le=2000), status: str = Query("")):
    """现网 /api/admin/inbox 不返回 created_at，这里补上（只读）。"""
    base = ("select id,device_id,account_key,contact,text,kind,priority,status,created_at "
            "from inbox_items")
    if status:
        sql = base + " where status=? order by id desc limit ?"
        return {"ok": True, "items": _rows(sql, (status, limit), limit)}
    sql = base + " order by id desc limit ?"
    return {"ok": True, "items": _rows(sql, (limit,), limit)}


@app.get("/dialogue")
def dialogue(
    account_key: str = Query(""),
    contact: str = Query(""),
    anchor: str = Query(""),
    limit: int = Query(120, ge=1, le=500),
    hours: int = Query(6, ge=1, le=72),
):
    base = "select id,account_key,contact,role,text,source,created_at from dialogue"
    note = ""

    # 先按「这条来信发生时的时间窗」取上下文（dialogue.contact 大多为空，按名字找会跳到几天前）
    if anchor:
        try:
            anchor_dt = sql_ts(anchor.strip())
            start = shift(anchor_dt, -hours)
            end = shift(anchor_dt, hours)
            sql = base + " where account_key=? and created_at between ? and ? order by id desc limit ?"
            rows = _rows(sql, (account_key, start, end, limit), limit)
            if rows:
                return {"ok": True, "mode": "window", "items": rows, "note": note}
            note = "这条来信前后没有对话记录"
        except Exception as exc:                              # noqa: BLE001
            note = "时间锚点解析失败：" + str(exc)

    if contact:
        sql = base + " where contact=? order by id desc limit ?"
        rows = _rows(sql, (contact, limit), limit)
        if rows:
            return {"ok": True, "mode": "contact", "items": rows, "note": note}
        note = (note + " / 该联系人暂无带名字的对话记录").strip(" /")

    if account_key:
        sql = base + " where account_key=? order by id desc limit ?"
        rows = _rows(sql, (account_key, limit), limit)
        return {"ok": True, "mode": "account", "items": rows, "note": note}

    sql = base + " order by id desc limit ?"
    return {"ok": True, "mode": "all", "items": _rows(sql, (limit,), limit), "note": note}


def shift(ts: str, hours: int) -> str:
    import datetime

    dt = datetime.datetime.strptime(ts[:19], "%Y-%m-%d %H:%M:%S")
    return (dt + datetime.timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M:%S")


def sql_ts(ts: str) -> str:
    if len(ts) < 19:
        raise ValueError(ts)
    return ts[:19]


if __name__ == "__main__":
    try:
        uvicorn.run(app, host="0.0.0.0", port=PORT, log_level="warning", access_log=False, log_config=None)
    except Exception:
        import traceback

        (HOME / "data" / "dialogue_api_startup.log").write_text(traceback.format_exc(), encoding="utf-8")
        raise
