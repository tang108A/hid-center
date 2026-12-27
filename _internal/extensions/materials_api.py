# -*- coding: utf-8 -*-
"""HID 媒体素材扩展（8790）。

边界：
- app.db 永远只读；新增素材仍由浏览器调用主程序 /api/admin/materials。
- 本服务只维护 data/materials_ext.db（用途分组、导入哈希），并读取两个桌面文件夹。
- 不自动监控、不移动、不删除桌面原文件；只在用户点击后读取选中的文件。
"""
import base64
import hashlib
import os
import sqlite3
from datetime import datetime
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

HOME = Path(__file__).resolve().parents[2]
DATA = HOME / "data"
APP_DB = DATA / "app.db"
EXT_DB = DATA / "materials_ext.db"
MEDIA_DIR = (DATA / "materials").resolve()
DESKTOP = Path(os.environ.get("HID_MATERIALS_DESKTOP", str(Path.home() / "Desktop")))
GROUP_DIRS = {
    "wechat": DESKTOP / "HID素材_微信",
    "social": DESKTOP / "HID素材_抖音小红书",
}
PORT = int(os.environ.get("HID_ADDON_PORT", "8788"))
MAX_FILE = 8 * 1024 * 1024
ALLOWED = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
GROUPS = {"wechat", "social", "pending"}

app = FastAPI(title="HID materials extension", docs_url=None, redoc_url=None, openapi_url=None)


class DesktopReadIn(BaseModel):
    group: str
    name: str = Field(min_length=1, max_length=255)


class GroupIn(BaseModel):
    group: str


class ImportIn(BaseModel):
    material_id: int = Field(gt=0)
    group: str
    sha256: str = Field(min_length=64, max_length=64)
    source_name: str = Field(default="", max_length=255)


def now_text():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def app_ro():
    return sqlite3.connect("file:%s?mode=ro" % APP_DB.as_posix(), uri=True, timeout=5)


def ext_db():
    conn = sqlite3.connect(str(EXT_DB), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("pragma journal_mode=WAL")
    return conn


def init_storage():
    DATA.mkdir(parents=True, exist_ok=True)
    for folder in GROUP_DIRS.values():
        folder.mkdir(parents=True, exist_ok=True)
    with ext_db() as conn:
        conn.execute(
            """create table if not exists material_groups(
                material_id integer primary key,
                group_name text not null,
                updated_at text not null
            )"""
        )
        conn.execute(
            """create table if not exists import_hashes(
                sha256 text primary key,
                material_id integer not null,
                group_name text not null,
                source_name text not null default '',
                created_at text not null
            )"""
        )


def sniff(data):
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return ""


def safe_desktop_file(group, name):
    if group not in GROUP_DIRS:
        raise HTTPException(400, "用途分组不正确")
    if not name or name in (".", "..") or Path(name).name != name:
        raise HTTPException(400, "文件名不正确")
    path = (GROUP_DIRS[group] / name).resolve()
    root = GROUP_DIRS[group].resolve()
    if path.parent != root:
        raise HTTPException(400, "只允许读取指定素材文件夹")
    suffix = path.suffix.lower()
    if suffix not in ALLOWED:
        raise HTTPException(400, "只支持 JPG、PNG、WebP 图片")
    if not path.is_file():
        raise HTTPException(404, "文件不存在")
    if path.stat().st_size > MAX_FILE:
        raise HTTPException(400, "图片超过 8MB")
    return path


def set_group(conn, material_id, group):
    if group not in GROUPS:
        raise HTTPException(400, "分组只能是 wechat、social 或 pending")
    conn.execute(
        """insert into material_groups(material_id,group_name,updated_at) values(?,?,?)
           on conflict(material_id) do update set group_name=excluded.group_name,updated_at=excluded.updated_at""",
        (material_id, group, now_text()),
    )


def existing_hash_map():
    """新导入记录 + 主库已有文件的内容指纹；只读，用于阻止重复上传。"""
    result = {}
    with ext_db() as conn:
        for row in conn.execute("select sha256,material_id from import_hashes"):
            result[row[0]] = row[1]
    with app_ro() as conn:
        paths = list(conn.execute("select id,path from materials where path is not null and path<>''"))
    for material_id, raw_path in paths:
        try:
            path = Path(raw_path).resolve()
            if path.parent == MEDIA_DIR and path.is_file() and path.stat().st_size <= 64 * 1024 * 1024:
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                result.setdefault(digest, material_id)
        except OSError:
            continue
    return result


def read_materials():
    with app_ro() as conn:
        conn.row_factory = sqlite3.Row
        rows = [dict(r) for r in conn.execute(
            "select id,title,kind,content,path,mime,created_at from materials order by id desc"
        )]
        social_refs = {r[0] for r in conn.execute(
            "select distinct material_id from content_drafts where material_id is not null"
        )}
        wechat_refs = {r[0] for r in conn.execute(
            "select distinct material_id from campaigns where material_id is not null"
        )}
    with ext_db() as conn:
        manual = {r[0]: r[1] for r in conn.execute("select material_id,group_name from material_groups")}
    for row in rows:
        mid = row["id"]
        if mid in manual:
            group, source = manual[mid], "manual"
        elif mid in social_refs and mid not in wechat_refs:
            group, source = "social", "reference"
        elif mid in wechat_refs and mid not in social_refs:
            group, source = "wechat", "reference"
        elif row["kind"] in ("note", "text"):
            group, source = "wechat", "kind"
        elif str(row.get("content") or "").startswith("effect="):
            group, source = "social", "generated"
        else:
            group, source = "pending", "unclassified"
        row["group"] = group
        row["group_source"] = source
        row["preview_url"] = "/media/%d" % mid if row.get("path") else ""
        row["download_url"] = "/media/%d/export" % mid if row.get("path") else ""
        row.pop("path", None)
    return rows


@app.get("/health")
def health():
    init_storage()
    with app_ro() as conn:
        count = conn.execute("select count(*) from materials").fetchone()[0]
    return {
        "ok": True,
        "port": PORT,
        "app_db_readonly": True,
        "materials": count,
        "folders": {key: str(value) for key, value in GROUP_DIRS.items()},
    }


@app.get("/materials")
def materials():
    init_storage()
    from cleanup_api import visible
    from factory_link import describe
    return {"ok": True, "items": describe(visible(read_materials(),"media","id")), "folders": {k: str(v) for k, v in GROUP_DIRS.items()}}


@app.put("/groups/{material_id}")
def change_group(material_id: int, body: GroupIn):
    init_storage()
    with app_ro() as conn:
        exists = conn.execute("select 1 from materials where id=?", (material_id,)).fetchone()
    if not exists:
        raise HTTPException(404, "素材不存在")
    with ext_db() as conn:
        set_group(conn, material_id, body.group)
    return {"ok": True, "material_id": material_id, "group": body.group}


@app.get("/desktop")
def desktop(group: str = Query(...)):
    init_storage()
    if group not in GROUP_DIRS:
        raise HTTPException(400, "桌面导入请先选择微信或抖音/小红书板块")
    items = []
    known_hashes = existing_hash_map()
    for path in GROUP_DIRS[group].iterdir():
        if not path.is_file() or path.suffix.lower() not in ALLOWED:
            continue
        stat = path.stat()
        item = {
            "name": path.name,
            "size": stat.st_size,
            "modified_at": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
            "valid": stat.st_size <= MAX_FILE,
            "reason": "" if stat.st_size <= MAX_FILE else "超过 8MB",
            "sha256": "",
            "imported_material_id": None,
        }
        if item["valid"]:
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            item["sha256"] = digest
            if digest in known_hashes:
                item["imported_material_id"] = known_hashes[digest]
        items.append(item)
    items.sort(key=lambda x: x["modified_at"], reverse=True)
    return {"ok": True, "group": group, "folder": str(GROUP_DIRS[group]), "items": items[:300]}


@app.post("/desktop/read")
def desktop_read(body: DesktopReadIn):
    init_storage()
    path = safe_desktop_file(body.group, body.name.strip())
    data = path.read_bytes()
    mime = sniff(data)
    if not mime or mime != ALLOWED[path.suffix.lower()]:
        raise HTTPException(400, "文件内容与图片格式不一致")
    return {
        "ok": True,
        "name": path.name,
        "mime": mime,
        "sha256": hashlib.sha256(data).hexdigest(),
        "base64": base64.b64encode(data).decode("ascii"),
    }


@app.get("/desktop/preview")
def desktop_preview(group: str = Query(...), name: str = Query(..., min_length=1, max_length=255)):
    init_storage()
    path = safe_desktop_file(group, name.strip())
    return FileResponse(
        str(path), media_type=ALLOWED[path.suffix.lower()], content_disposition_type="inline"
    )


@app.get("/imports/check")
def import_check(sha256: str = Query(..., min_length=64, max_length=64)):
    init_storage()
    digest = sha256.lower()
    with ext_db() as conn:
        row = conn.execute(
            "select material_id,group_name,source_name,created_at from import_hashes where sha256=?", (digest,)
        ).fetchone()
    if row:
        return {"ok": True, "duplicate": True, "item": dict(row)}
    material_id = existing_hash_map().get(digest)
    return {"ok": True, "duplicate": bool(material_id), "item": {"material_id": material_id} if material_id else None}


@app.post("/imports/complete")
def import_complete(body: ImportIn):
    init_storage()
    if body.group not in GROUP_DIRS:
        raise HTTPException(400, "导入分组不正确")
    with app_ro() as conn:
        exists = conn.execute("select 1 from materials where id=?", (body.material_id,)).fetchone()
    if not exists:
        raise HTTPException(404, "主素材库没有这条编号")
    with ext_db() as conn:
        old = conn.execute("select material_id from import_hashes where sha256=?", (body.sha256.lower(),)).fetchone()
        if old and old[0] != body.material_id:
            return {"ok": True, "duplicate": True, "material_id": old[0]}
        conn.execute(
            "insert or replace into import_hashes(sha256,material_id,group_name,source_name,created_at) values(?,?,?,?,?)",
            (body.sha256.lower(), body.material_id, body.group, body.source_name, now_text()),
        )
        set_group(conn, body.material_id, body.group)
    return {"ok": True, "duplicate": False, "material_id": body.material_id, "group": body.group}


def material_file(material_id: int):
    with app_ro() as conn:
        row = conn.execute("select title,path,mime from materials where id=?", (material_id,)).fetchone()
    if not row or not row[1]:
        raise HTTPException(404, "素材文件不存在")
    path = Path(row[1]).resolve()
    import line_bridge
    if not path.is_file() or (path.parent != MEDIA_DIR and not line_bridge.check(material_id,path)):
        raise HTTPException(404, "素材文件不在媒体目录")
    return row, path


@app.get("/media/{material_id}")
def media(material_id: int):
    row, path = material_file(material_id)
    return FileResponse(str(path), media_type=row[2] or "application/octet-stream", content_disposition_type="inline")


@app.get("/media/{material_id}/export")
def export_media(material_id: int):
    row, path = material_file(material_id)
    title = "".join(ch if ch not in '\\/:*?"<>|' else "_" for ch in (row[0] or "素材")).strip()[:60]
    filename = "%d_%s%s" % (material_id, title or "素材", path.suffix.lower())
    return FileResponse(
        str(path), media_type=row[2] or "application/octet-stream", filename=filename,
        content_disposition_type="attachment",
    )


init_storage()

