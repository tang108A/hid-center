# -*- coding: utf-8 -*-
"""HID 内容制作任务与媒体导出扩展。

只读 app.db；制作历史写入独立 production_ext.db。
AI/本地动图仍调用主程序原有接口，不复制生成算法、不直接写主素材库。
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import shutil
import sqlite3
import struct
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

HOME = Path(__file__).resolve().parents[2]
DATA = HOME / "data"
APP_DB = Path(os.environ.get("HID_APP_DB", str(DATA / "app.db")))
EXT_DB = Path(os.environ.get("HID_PRODUCTION_DB", str(DATA / "production_ext.db")))
MEDIA_DIR = Path(os.environ.get("HID_MEDIA_DIR", str(DATA / "materials"))).resolve()
EXPORT_DIR = Path(os.environ.get("HID_EXPORT_DIR", str(DATA / "exports"))).resolve()
MAIN = os.environ.get("HID_MAIN_URL", "http://127.0.0.1:8787").rstrip("/")
FFMPEG = os.environ.get("HID_FFMPEG_BIN", str(HOME / "ffmpeg.exe"))

app = FastAPI(title="HID production extension", docs_url=None, redoc_url=None, openapi_url=None)
executor = ThreadPoolExecutor(max_workers=3, thread_name_prefix="hid-production")

ROUTES = {
    "copy": "/api/admin/multimodal/generate-copy",
    "image": "/api/admin/multimodal/generate-image",
    "motion": "/api/admin/multimodal/make-motion",
}
KINDS = set(ROUTES) | {"motion_photo", "ai_video", "image_edit", "text_motion"}
ARK_HOST = "ark.cn-beijing.volces.com"
ARK_DEFAULT_BASE = "https://ark.cn-beijing.volces.com/api/v3"


class VideoConfigIn(BaseModel):
    remote_base_url: str = Field(default=ARK_DEFAULT_BASE, max_length=300)
    remote_model: str = Field(default="", max_length=120)
    remote_api_key: str = Field(default="", max_length=500)
    enabled: bool = False


class ImageEditConfigIn(BaseModel):
    remote_base_url: str = Field(default=ARK_DEFAULT_BASE, max_length=300)
    remote_model: str = Field(default="", max_length=120)
    remote_api_key: str = Field(default="", max_length=500)
    enabled: bool = False


class UnknownJobError(RuntimeError):
    """远端可能已经建单或已经生成，禁止自动重试。"""


def encrypt_secret(value: str) -> str:
    if not value or value.startswith("enc:"):
        return value
    key = (DATA / "secret.key").read_bytes()
    nonce = os.urandom(16)
    raw = value.encode("utf-8")
    stream = b""
    counter = 0
    while len(stream) < len(raw):
        stream += hmac.new(key, nonce + counter.to_bytes(4, "big"), hashlib.sha256).digest()
        counter += 1
    cipher = bytes(a ^ b for a, b in zip(raw, stream))
    return "enc:" + base64.b64encode(nonce + cipher).decode("ascii")


def decrypt_secret(stored: str) -> str:
    if not stored or not stored.startswith("enc:"):
        return stored or ""
    blob = base64.b64decode(stored[4:])
    nonce, cipher = blob[:16], blob[16:]
    key = (DATA / "secret.key").read_bytes()
    stream = b""
    counter = 0
    while len(stream) < len(cipher):
        stream += hmac.new(key, nonce + counter.to_bytes(4, "big"), hashlib.sha256).digest()
        counter += 1
    return bytes(a ^ b for a, b in zip(cipher, stream)).decode()


def multimodal_settings() -> dict:
    with app_ro() as conn:
        row = conn.execute("select value from settings where key='ai_multimodal'").fetchone()
    try:
        value = json.loads(row[0]) if row else {}
        return value if isinstance(value, dict) else {}
    except (TypeError, ValueError):
        return {}


def video_config() -> dict:
    cfg = multimodal_settings().get("motion_gen") or {}
    key = decrypt_secret(str(cfg.get("remote_api_key") or ""))
    base = str(cfg.get("remote_base_url") or "").rstrip("/")
    model = str(cfg.get("remote_model") or "").strip()
    return {
        "adapter": "ark_seedance",
        "remote_base_url": base,
        "remote_model": model,
        "remote_api_key": key,
        "has_key": bool(key),
        "enabled": cfg.get("mode") == "remote_ark" and bool(base and model and key),
    }


def public_video_config() -> dict:
    cfg = video_config()
    cfg.pop("remote_api_key", None)
    cfg["remote_base_url"] = cfg["remote_base_url"] or ARK_DEFAULT_BASE
    cfg["paid"] = True
    cfg["note"] = "使用火山方舟官方异步图生视频协议；生成可能扣费，下载后自动入抖红素材库。"
    return cfg


def validate_ark_base(value: str) -> str:
    base = (value or ARK_DEFAULT_BASE).strip().rstrip("/")
    parsed = urllib.parse.urlsplit(base)
    if parsed.scheme != "https" or parsed.hostname != ARK_HOST or parsed.query or parsed.fragment:
        raise HTTPException(400, "Ark 地址必须使用官方 HTTPS 域名")
    if not parsed.path.startswith("/api/") or not parsed.path.endswith("/v3"):
        raise HTTPException(400, "Ark 地址应为 https://ark.cn-beijing.volces.com/api/v3")
    return base


def save_video_config(body: VideoConfigIn, request: Request) -> dict:
    base = validate_ark_base(body.remote_base_url)
    model = body.remote_model.strip()
    current = video_config()
    key = body.remote_api_key.strip() or current["remote_api_key"]
    if body.enabled and not (model and key):
        raise HTTPException(400, "启用付费生成前必须填写视频模型和 API Key")
    patch = {
        "motion_gen": {
            "mode": "remote_ark" if body.enabled else "local_pillow",
            "remote_base_url": base,
            "remote_model": model,
        }
    }
    if body.remote_api_key.strip():
        patch["motion_gen"]["remote_api_key"] = body.remote_api_key.strip()
    req = urllib.request.Request(
        MAIN + "/api/admin/multimodal/config",
        data=json.dumps(patch, ensure_ascii=False).encode("utf-8"), method="PUT",
        headers={"Content-Type": "application/json", "Cookie": request.headers.get("cookie", "")},
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=15):
            pass
    except urllib.error.HTTPError as exc:
        raise HTTPException(502, main_error(exc)) from exc
    return public_video_config()


def image_edit_config() -> dict:
    value = {}
    with db() as conn:
        row = conn.execute("select value_json from production_configs where config_key='image_edit'").fetchone()
    if row:
        try:
            value = json.loads(row[0]) if isinstance(row[0], str) else json.loads(row["value_json"])
        except (TypeError, ValueError):
            value = {}
    key = decrypt_secret(str(value.get("remote_api_key") or ""))
    base = str(value.get("remote_base_url") or ARK_DEFAULT_BASE).rstrip("/")
    model = str(value.get("remote_model") or "").strip()
    return {
        "adapter": "ark_seedream_edit", "remote_base_url": base, "remote_model": model,
        "remote_api_key": key, "has_key": bool(key),
        "enabled": bool(value.get("enabled")) and bool(base and model and key),
    }


def public_image_edit_config() -> dict:
    cfg = image_edit_config()
    cfg.pop("remote_api_key", None)
    cfg["paid"] = True
    cfg["separate_key"] = True
    cfg["note"] = "资料库图片二创使用独立模型与 Key；需使用支持参考图输入的 Seedream 模型，不覆盖文生图或图生视频配置。"
    return cfg


def save_image_edit_config(body: ImageEditConfigIn) -> dict:
    base = validate_ark_base(body.remote_base_url)
    model = body.remote_model.strip()
    current = image_edit_config()
    key = body.remote_api_key.strip() or current["remote_api_key"]
    if body.enabled and not (model and key):
        raise HTTPException(400, "启用图片二创前必须填写独立模型 ID 和独立 API Key")
    stored = {
        "remote_base_url": base, "remote_model": model,
        "remote_api_key": encrypt_secret(key) if key else "", "enabled": bool(body.enabled),
    }
    with db() as conn:
        conn.execute(
            """insert into production_configs(config_key,value_json,updated_at) values('image_edit',?,?)
               on conflict(config_key) do update set value_json=excluded.value_json,updated_at=excluded.updated_at""",
            (json.dumps(stored, ensure_ascii=False), now_text()),
        )
    return public_image_edit_config()


class JobIn(BaseModel):
    kind: str
    payload: dict = Field(default_factory=dict)
    client_token: str = Field(min_length=8, max_length=80)


def now_text() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def db() -> sqlite3.Connection:
    conn = sqlite3.connect(str(EXT_DB), timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("pragma journal_mode=WAL")
    return conn


def app_ro() -> sqlite3.Connection:
    return sqlite3.connect("file:%s?mode=ro" % APP_DB.as_posix(), uri=True, timeout=10)


def init_storage() -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    with db() as conn:
        conn.execute(
            """create table if not exists production_jobs(
                job_id text primary key,
                client_token text not null,
                kind text not null,
                status text not null,
                stage text not null,
                payload_json text not null,
                result_json text not null default '{}',
                error text not null default '',
                output_path text not null default '',
                created_at text not null,
                started_at text,
                finished_at text,
                duration_ms integer,
                unique(kind,client_token)
            )"""
        )
        columns = [row[1] for row in conn.execute("pragma table_info(production_jobs)")]
        if "remote_task_id" not in columns:
            conn.execute("alter table production_jobs add column remote_task_id text not null default ''")
        if "provider_status" not in columns:
            conn.execute("alter table production_jobs add column provider_status text not null default ''")
        conn.execute("create index if not exists ix_production_created on production_jobs(created_at desc)")
        conn.execute(
            """create table if not exists production_configs(
                config_key text primary key,
                value_json text not null,
                updated_at text not null
            )"""
        )
        # 服务重启不能证明主程序是否已经完成。标为结果不明，绝不自动重试。
        conn.execute(
            """update production_jobs set status='unknown',stage='interrupted',
               error='扩展服务重启，结果未回传；请先核对素材库，避免重复生成',
               finished_at=? where status in ('queued','running')""",
            (now_text(),),
        )


def public_job(row: sqlite3.Row) -> dict:
    item = dict(row)
    item.pop("client_token", None)
    output_path = item.pop("output_path", "")
    for key in ("payload_json", "result_json"):
        try:
            item[key[:-5]] = json.loads(item.pop(key) or "{}")
        except (TypeError, ValueError):
            item[key[:-5]] = {}
    if item.get("duration_ms") is None and item.get("started_at"):
        try:
            started = datetime.fromisoformat(item["started_at"])
            item["duration_ms"] = max(0, int((datetime.now().astimezone() - started).total_seconds() * 1000))
        except ValueError:
            pass
    if output_path and item.get("status") == "done":
        item["download_url"] = "/production-ext/jobs/%s/download" % item["job_id"]
    return item


def get_row(job_id: str) -> sqlite3.Row:
    with db() as conn:
        row = conn.execute("select * from production_jobs where job_id=?", (job_id,)).fetchone()
    if not row:
        raise HTTPException(404, "制作记录不存在")
    return row


def clean_payload(kind: str, raw: dict) -> dict:
    if kind not in KINDS:
        raise HTTPException(400, "不支持的制作类型")
    if not isinstance(raw, dict):
        raise HTTPException(400, "制作参数不正确")
    if kind == "copy":
        platform = str(raw.get("platform") or "douyin")
        topic = str(raw.get("topic") or "").strip()
        if platform not in ("douyin", "xhs") or not topic or len(topic) > 500:
            raise HTTPException(400, "请填写 500 字以内的创作主题")
        return {"platform": platform, "topic": topic}
    if kind == "image":
        prompt = str(raw.get("prompt") or "").strip()
        if not prompt or len(prompt) > 1000:
            raise HTTPException(400, "请填写 1000 字以内的画面描述")
        return {"prompt": prompt, "title": str(raw.get("title") or prompt[:24]).strip()[:120]}
    if kind == "motion":
        try:
            ids = [int(x) for x in raw.get("material_ids") or []]
            duration = float(raw.get("duration_sec") or 3)
        except (TypeError, ValueError):
            raise HTTPException(400, "动图参数不正确")
        effect = str(raw.get("effect") or "zoom_in")
        output_format = str(raw.get("output_format") or "gif")
        if not 1 <= len(ids) <= 4 or len(set(ids)) != len(ids) or any(x <= 0 for x in ids):
            raise HTTPException(400, "请选择 1～4 张不同的静态图")
        if effect not in ("zoom_in", "pan", "slideshow") or output_format not in ("gif", "mp4"):
            raise HTTPException(400, "动效或输出格式不支持")
        if not 1.5 <= duration <= 8:
            raise HTTPException(400, "时长需在 1.5～8 秒之间")
        return {"material_ids": ids, "effect": effect, "duration_sec": duration, "output_format": output_format}
    if kind == "image_edit":
        try:
            material_id = int(raw.get("material_id") or 0)
        except (TypeError, ValueError):
            raise HTTPException(400, "图片二创素材编号不正确")
        prompt = str(raw.get("prompt") or "").strip()
        size = str(raw.get("size") or "1024x1536")
        if material_id <= 0 or not prompt or len(prompt) > 1000:
            raise HTTPException(400, "请选择资料库图片，并填写 1000 字以内的二创要求")
        if size not in ("1024x1024", "1024x1536", "1536x1024"):
            raise HTTPException(400, "图片二创尺寸不支持")
        return {"material_id": material_id, "prompt": prompt, "size": size, "watermark": bool(raw.get("watermark", False))}
    if kind == "text_motion":
        prompt = str(raw.get("prompt") or "").strip()
        effect = str(raw.get("effect") or "zoom_in")
        output_format = str(raw.get("output_format") or "gif")
        try:
            duration = float(raw.get("duration_sec") or 3)
        except (TypeError, ValueError):
            raise HTTPException(400, "动态时长不正确")
        if not prompt or len(prompt) > 1000:
            raise HTTPException(400, "请填写 1000 字以内的画面描述")
        if effect not in ("zoom_in", "pan", "slideshow") or output_format not in ("gif", "mp4"):
            raise HTTPException(400, "动效或输出格式不支持")
        if not 1.5 <= duration <= 8:
            raise HTTPException(400, "时长需在 1.5～8 秒之间")
        return {
            "prompt": prompt, "title": str(raw.get("title") or prompt[:24]).strip()[:120],
            "effect": effect, "output_format": output_format, "duration_sec": duration,
        }
    if kind == "ai_video":
        try:
            material_id = int(raw.get("material_id") or 0)
            duration = int(raw.get("duration") or 5)
        except (TypeError, ValueError):
            raise HTTPException(400, "图生视频参数不正确")
        prompt = str(raw.get("prompt") or "").strip()
        ratio = str(raw.get("ratio") or "adaptive")
        if material_id <= 0 or not prompt or len(prompt) > 1000:
            raise HTTPException(400, "请选择首帧图片，并填写 1000 字以内的运动描述")
        if not 2 <= duration <= 15 or ratio not in ("adaptive", "9:16", "16:9", "1:1"):
            raise HTTPException(400, "时长需为 2～15 秒，画面比例不支持")
        return {
            "material_id": material_id, "prompt": prompt, "duration": duration,
            "ratio": ratio, "watermark": bool(raw.get("watermark", True)),
            "generate_audio": bool(raw.get("generate_audio", False)),
        }
    try:
        cover_id, motion_id = int(raw.get("cover_material_id")), int(raw.get("motion_material_id"))
    except (TypeError, ValueError):
        raise HTTPException(400, "请选择实况封面和动态来源")
    if cover_id <= 0 or motion_id <= 0 or cover_id == motion_id:
        raise HTTPException(400, "封面和动态来源不能相同")
    return {"cover_material_id": cover_id, "motion_material_id": motion_id}


def update_job(job_id: str, **fields) -> None:
    if not fields:
        return
    names = sorted(fields)
    with db() as conn:
        conn.execute(
            "update production_jobs set %s where job_id=?" % ",".join("%s=?" % name for name in names),
            [fields[name] for name in names] + [job_id],
        )


def material_file(material_id: int):
    with app_ro() as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "select id,title,kind,path,mime from materials where id=?", (material_id,)
        ).fetchone()
    if not row or not row["path"]:
        raise RuntimeError("素材 #%s 没有可用文件" % material_id)
    path = Path(row["path"]).resolve()
    if path.parent != MEDIA_DIR or not path.is_file():
        raise RuntimeError("素材 #%s 文件不在媒体目录" % material_id)
    return dict(row), path


def ffmpeg_exe() -> str:
    candidate = Path(FFMPEG)
    if candidate.is_file():
        return str(candidate)
    found = shutil.which("ffmpeg")
    if found:
        return found
    raise RuntimeError("未找到 FFmpeg，暂时不能把 GIF 转成 MP4")


def make_motion_photo(job_id: str, payload: dict) -> tuple[dict, str]:
    cover, cover_path = material_file(payload["cover_material_id"])
    motion, motion_path = material_file(payload["motion_material_id"])
    if cover["kind"] != "image" or cover["mime"] not in ("image/jpeg", "image/jpg"):
        raise RuntimeError("实况封面必须是 JPG 静态图")
    if motion["kind"] not in ("gif", "video") or motion["mime"] not in ("image/gif", "video/mp4"):
        raise RuntimeError("动态来源必须是 GIF 或 MP4")
    image = cover_path.read_bytes()
    if not image.startswith(b"\xff\xd8"):
        raise RuntimeError("封面文件不是有效 JPG")
    if b"GCamera:MotionPhoto" in image[:65536]:
        raise RuntimeError("封面已经包含实况信息，请换一张普通 JPG，避免重复封装")

    temp_video = EXPORT_DIR / (job_id + ".motion.mp4")
    if motion["kind"] == "gif":
        proc = subprocess.run([
            ffmpeg_exe(), "-y", "-i", str(motion_path),
            "-movflags", "+faststart", "-pix_fmt", "yuv420p",
            "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2",
            "-c:v", "libx264", "-an", str(temp_video),
        ], capture_output=True, timeout=180)
        if proc.returncode != 0 or not temp_video.is_file():
            detail = proc.stderr.decode("utf-8", errors="replace")[-800:]
            raise RuntimeError("GIF 转 MP4 失败：" + detail)
    else:
        shutil.copyfile(str(motion_path), str(temp_video))
    video = temp_video.read_bytes()
    if len(video) < 12 or video[4:8] != b"ftyp":
        raise RuntimeError("动态来源不是有效 MP4")

    xmp = ("<x:xmpmeta xmlns:x=\"adobe:ns:meta/\"><rdf:RDF xmlns:rdf=\"http://www.w3.org/1999/02/22-rdf-syntax-ns#\">"
           "<rdf:Description rdf:about=\"\" xmlns:GCamera=\"http://ns.google.com/photos/1.0/camera/\" "
           "xmlns:Container=\"http://ns.google.com/photos/1.0/container/\" "
           "xmlns:Item=\"http://ns.google.com/photos/1.0/container/item/\" "
           "GCamera:MotionPhoto=\"1\" GCamera:MotionPhotoVersion=\"1\" GCamera:MotionPhotoPresentationTimestampUs=\"0\">"
           "<Container:Directory><rdf:Seq><rdf:li rdf:parseType=\"Resource\"><Item:Semantic>Primary</Item:Semantic>"
           "<Item:Mime>image/jpeg</Item:Mime><Item:Length>0</Item:Length><Item:Padding>0</Item:Padding></rdf:li>"
           "<rdf:li rdf:parseType=\"Resource\"><Item:Semantic>MotionPhoto</Item:Semantic><Item:Mime>video/mp4</Item:Mime>"
           "<Item:Length>%d</Item:Length></rdf:li></rdf:Seq></Container:Directory></rdf:Description></rdf:RDF></x:xmpmeta>" % len(video)).encode("utf-8")
    payload_xmp = b"http://ns.adobe.com/xap/1.0/\x00" + xmp
    if len(payload_xmp) + 2 > 65535:
        raise RuntimeError("实况描述信息过长")
    app1 = b"\xff\xe1" + struct.pack(">H", len(payload_xmp) + 2) + payload_xmp
    final_path = EXPORT_DIR / ("HID_小红书实况_" + job_id[:8] + ".jpg")
    temp_final = EXPORT_DIR / (job_id + ".tmp")
    temp_final.write_bytes(image[:2] + app1 + image[2:] + video)
    os.replace(str(temp_final), str(final_path))
    temp_video.unlink(missing_ok=True)
    result = {
        "cover_material_id": cover["id"], "motion_material_id": motion["id"],
        "jpg_bytes": len(image), "mp4_bytes": len(video), "total_bytes": final_path.stat().st_size,
        "filename": final_path.name,
        "note": "仅导出实况文件，未入库、未推手机、未发布",
    }
    return result, str(final_path)


def remote_json(method: str, url: str, key: str, payload: dict | None = None, timeout: int = 60) -> dict:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Content-Type": "application/json", "Authorization": "Bearer " + key,
    })
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, timeout=timeout) as response:
        value = json.loads(response.read().decode("utf-8"))
    if not isinstance(value, dict):
        raise RuntimeError("视频接口返回格式不正确")
    return value


def download_video_material(job_id: str, source_url: str, prompt: str, source_material_id: int) -> tuple[int, str]:
    parsed = urllib.parse.urlsplit(source_url)
    if parsed.scheme not in ("https", "http") or not parsed.hostname:
        raise UnknownJobError("远端已生成，但视频地址无效；请用远程任务号人工下载，不要重新生成")
    final_path = MEDIA_DIR / ("ai_video_" + job_id + ".mp4")
    temp_path = MEDIA_DIR / (job_id + ".download")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request(source_url, headers={"User-Agent": "HID-Production/1.0"})
    try:
        with opener.open(req, timeout=120) as response, temp_path.open("wb") as target:
            length = int(response.headers.get("Content-Length") or 0)
            if length > 300 * 1024 * 1024:
                raise UnknownJobError("远端视频超过 300MB，已停止下载；请人工转存")
            total = 0
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > 300 * 1024 * 1024:
                    raise UnknownJobError("远端视频超过 300MB，已停止下载；请人工转存")
                target.write(chunk)
        raw = temp_path.read_bytes()
        if len(raw) < 12 or raw[4:8] != b"ftyp":
            raise UnknownJobError("远端已返回结果，但下载内容不是 MP4；请人工核对，不要重新生成")
        proc = subprocess.run([
            ffmpeg_exe(), "-v", "error", "-i", str(temp_path), "-f", "null", "-",
        ], capture_output=True, timeout=180)
        if proc.returncode != 0:
            raise UnknownJobError("远端视频已下载但完整解码失败，请人工转存核对：" + proc.stderr.decode("utf-8", errors="replace")[-500:])
        os.replace(str(temp_path), str(final_path))
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise UnknownJobError("远端视频已生成，但下载或入库中断；请凭远程任务号人工核对，不要重新生成") from exc
    created = datetime.utcnow().isoformat(timespec="milliseconds")
    conn = sqlite3.connect(str(APP_DB), timeout=15)
    try:
        conn.execute("pragma busy_timeout=15000")
        with conn:
            cur = conn.execute(
                "insert into materials(title,kind,content,path,mime,created_at) values(?,?,?,?,?,?)",
                ("AI图生视频·" + prompt[:36], "video", prompt, str(final_path), "video/mp4", created),
            )
            material_id = int(cur.lastrowid)
    finally:
        conn.close()
    try:
        import materials_api
        with materials_api.ext_db() as material_conn:
            materials_api.set_group(material_conn, material_id, "social")
    except Exception as exc:
        return material_id, "视频已入库，但归入抖红素材库失败：" + str(exc)[:300]
    return material_id, ""


def run_ai_video(job_id: str, payload: dict, config_override: dict | None = None) -> dict:
    cfg = config_override or video_config()
    if not cfg.get("enabled"):
        raise RuntimeError("AI 图生视频尚未配置并启用，未调用远程接口")
    source, source_path = material_file(payload["material_id"])
    if source["kind"] != "image" or source["mime"] not in ("image/jpeg", "image/jpg", "image/png", "image/webp"):
        raise RuntimeError("首帧素材必须是 JPG、PNG 或 WEBP 静态图")
    image = source_path.read_bytes()
    if len(image) >= 30 * 1024 * 1024:
        raise RuntimeError("首帧图片必须小于 30MB")
    image_url = "data:%s;base64,%s" % (source["mime"], base64.b64encode(image).decode("ascii"))
    body = {
        "model": cfg["remote_model"],
        "content": [
            {"type": "text", "text": payload["prompt"]},
            {"type": "image_url", "image_url": {"url": image_url}},
        ],
        "ratio": payload["ratio"], "duration": payload["duration"],
        "watermark": payload["watermark"], "generate_audio": payload["generate_audio"],
    }
    create_url = cfg["remote_base_url"].rstrip("/") + "/contents/generations/tasks"
    update_job(job_id, stage="submitting_remote")
    try:
        created = remote_json("POST", create_url, cfg["remote_api_key"], body, 90)
    except urllib.error.HTTPError as exc:
        try:
            detail = exc.read(2000).decode("utf-8", errors="replace")
        except Exception:
            detail = ""
        raise RuntimeError("视频创建请求被接口拒绝 HTTP %s：%s" % (exc.code, detail[:800])) from exc
    except Exception as exc:
        raise UnknownJobError("创建请求连接中断，是否已建单或扣费不明；请到 Ark 控制台核对，系统不会自动重试") from exc
    task_id = str(created.get("id") or "").strip()
    if not task_id:
        raise UnknownJobError("创建接口未返回任务 ID，结果不明；请到 Ark 控制台核对，不要重复提交")
    update_job(job_id, remote_task_id=task_id, provider_status="queued", stage="waiting_remote", result_json=json.dumps({"remote_task_id": task_id}))
    query_url = create_url + "/" + urllib.parse.quote(task_id, safe="")
    deadline = time.monotonic() + float(cfg.get("timeout_sec") or 1800)
    interval = float(cfg.get("poll_interval_sec") or 10)
    last_network_error = ""
    while time.monotonic() < deadline:
        try:
            remote = remote_json("GET", query_url, cfg["remote_api_key"], timeout=60)
        except Exception as exc:
            last_network_error = str(exc)[:300]
            time.sleep(interval)
            continue
        status = str(remote.get("status") or "").lower()
        update_job(job_id, provider_status=status, stage="waiting_remote")
        if status in ("failed", "expired", "cancelled"):
            raise RuntimeError("远程视频任务 %s：%s" % (status, json.dumps(remote.get("error") or {}, ensure_ascii=False)[:800]))
        if status == "succeeded":
            video_url = str((remote.get("content") or {}).get("video_url") or "").strip()
            update_job(job_id, stage="downloading", result_json=json.dumps({
                "remote_task_id": task_id, "remote_video_url": video_url,
                "usage": remote.get("usage") or {},
            }, ensure_ascii=False))
            if not video_url:
                raise UnknownJobError("远程任务已成功但未返回 video_url；请凭任务号人工核对")
            material_id, warning = download_video_material(job_id, video_url, payload["prompt"], source["id"])
            result = {
                "material_id": material_id, "remote_task_id": task_id,
                "duration": payload["duration"], "ratio": payload["ratio"],
                "note": "AI 视频已下载入库，未推手机、未发布",
            }
            if warning:
                result["group_warning"] = warning
            return result
        time.sleep(interval)
    raise UnknownJobError("等待远程视频超时%s；任务可能仍在生成，请凭任务号核对，系统不会自动重试" % ("，最近查询错误：" + last_network_error if last_network_error else ""))


def sniff_image(data: bytes) -> str:
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return ""


def set_social_group(material_id: int) -> str:
    try:
        import materials_api
        with materials_api.ext_db() as material_conn:
            materials_api.set_group(material_conn, material_id, "social")
        return ""
    except Exception as exc:
        return str(exc)[:500]


def save_generated_image(job_id: str, data: bytes, prompt: str, source_material_id: int) -> tuple[int, str]:
    if not data or len(data) > 30 * 1024 * 1024:
        raise UnknownJobError("远端已响应，但图片为空或超过 30MB；请人工核对，不要自动重试")
    mime = sniff_image(data)
    if not mime:
        raise UnknownJobError("远端已响应，但结果不是 JPG、PNG 或 WEBP 图片；请人工核对")
    suffix = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}[mime]
    final_path = MEDIA_DIR / ("ai_edit_" + job_id + suffix)
    temp_path = MEDIA_DIR / (job_id + ".image-download")
    try:
        temp_path.write_bytes(data)
        os.replace(str(temp_path), str(final_path))
    except OSError as exc:
        raise UnknownJobError("AI 图片已返回，但写入素材目录中断；请人工核对，不要重新生成") from exc
    created = datetime.utcnow().isoformat(timespec="milliseconds")
    content = "AI图片二创自素材 #%s\n%s" % (source_material_id, prompt)
    conn = sqlite3.connect(str(APP_DB), timeout=15)
    try:
        conn.execute("pragma busy_timeout=15000")
        with conn:
            cur = conn.execute(
                "insert into materials(title,kind,content,path,mime,created_at) values(?,?,?,?,?,?)",
                ("AI图片二创·" + prompt[:30], "image", content, str(final_path), mime, created),
            )
            material_id = int(cur.lastrowid)
    except Exception as exc:
        raise UnknownJobError("AI 图片已下载到 %s，但入库失败；请人工补录，不要重新生成" % final_path) from exc
    finally:
        conn.close()
    return material_id, set_social_group(material_id)


def run_image_edit(job_id: str, payload: dict, config_override: dict | None = None) -> dict:
    cfg = config_override or image_edit_config()
    if not cfg.get("enabled"):
        raise RuntimeError("资料库图片二创尚未配置独立模型与 Key，未调用远程接口")
    source, source_path = material_file(payload["material_id"])
    if source["kind"] != "image" or source["mime"] not in ("image/jpeg", "image/jpg", "image/png", "image/webp"):
        raise RuntimeError("二创来源必须是 JPG、PNG 或 WEBP 静态图")
    image = source_path.read_bytes()
    if len(image) >= 30 * 1024 * 1024:
        raise RuntimeError("参考图必须小于 30MB")
    mime = "image/jpeg" if source["mime"] == "image/jpg" else source["mime"]
    image_url = "data:%s;base64,%s" % (mime, base64.b64encode(image).decode("ascii"))
    body = {
        "model": cfg["remote_model"], "prompt": payload["prompt"], "image": image_url,
        "size": payload["size"], "response_format": "b64_json", "watermark": payload["watermark"],
    }
    url = cfg["remote_base_url"].rstrip("/") + "/images/generations"
    update_job(job_id, stage="submitting_remote")
    try:
        remote = remote_json("POST", url, cfg["remote_api_key"], body, timeout=240)
    except urllib.error.HTTPError as exc:
        detail = exc.read(1800).decode("utf-8", errors="replace")
        raise RuntimeError("图片二创接口拒绝 HTTP %s：%s" % (exc.code, detail[:900])) from exc
    except Exception as exc:
        raise UnknownJobError("图片二创请求连接中断，是否已生成或扣费不明；请到模型平台核对，系统不会自动重试") from exc
    update_job(job_id, stage="downloading")
    try:
        item = remote["data"][0]
    except (KeyError, IndexError, TypeError) as exc:
        raise UnknownJobError("图片接口已响应但没有图片数据；请人工核对，不要自动重试") from exc
    try:
        if item.get("b64_json"):
            data = base64.b64decode(item["b64_json"], validate=True)
        elif item.get("url"):
            parsed = urllib.parse.urlsplit(str(item["url"]))
            if parsed.scheme not in ("https", "http") or not parsed.hostname:
                raise UnknownJobError("远端返回的图片地址无效；请人工核对")
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(str(item["url"]), timeout=120) as response:
                data = response.read(30 * 1024 * 1024 + 1)
        else:
            raise UnknownJobError("图片接口没有返回 b64_json 或 url；请人工核对")
    except UnknownJobError:
        raise
    except Exception as exc:
        raise UnknownJobError("远端图片已生成，但下载或解码中断；请人工核对，系统不会自动重试") from exc
    material_id, warning = save_generated_image(job_id, data, payload["prompt"], source["id"])
    result = {
        "material_id": material_id, "source_material_id": source["id"],
        "note": "AI 二创新图已入库，原素材未覆盖；未推手机、未发布",
    }
    if warning:
        result["group_warning"] = warning
    return result


def call_main_json(path: str, payload: dict, cookie: str) -> dict:
    req = urllib.request.Request(
        MAIN + path, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"), method="POST",
        headers={"Content-Type": "application/json", "Cookie": cookie},
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=360) as response:
            value = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise RuntimeError(main_error(exc)) from exc
    except Exception as exc:
        raise UnknownJobError("主程序制作请求连接中断，结果不明；请先核对素材库，系统不会自动重试") from exc
    if not isinstance(value, dict):
        raise RuntimeError("主程序返回格式不正确")
    return value


def run_text_motion(job_id: str, payload: dict, cookie: str) -> dict:
    update_job(job_id, stage="generating_image")
    image = call_main_json(ROUTES["image"], {"prompt": payload["prompt"], "title": payload["title"]}, cookie)
    image_id = int(image.get("material_id") or 0)
    if image_id <= 0:
        raise UnknownJobError("文生图请求已结束但未返回素材编号；请先核对素材库，不要自动重试")
    warning = set_social_group(image_id)
    update_job(job_id, stage="composing_motion", result_json=json.dumps({
        "image_material_id": image_id, "source_image_group_warning": warning,
    }, ensure_ascii=False))
    motion = call_main_json(ROUTES["motion"], {
        "material_ids": [image_id], "effect": payload["effect"],
        "duration_sec": payload["duration_sec"], "output_format": payload["output_format"],
    }, cookie)
    motion_id = int(motion.get("material_id") or 0)
    if motion_id <= 0:
        raise UnknownJobError("静态图已保留为素材 #%s，但动态合成结果不明；请核对素材库，不要重新生成图片" % image_id)
    motion_warning = set_social_group(motion_id)
    result = {
        "image_material_id": image_id, "material_id": motion_id,
        "note": "文字 → AI 图片 → 本地动态已完成并入库；未推手机、未发布",
    }
    if warning or motion_warning:
        result["group_warning"] = "；".join(x for x in (warning, motion_warning) if x)
    return result


def main_error(exc: urllib.error.HTTPError) -> str:
    try:
        text = exc.read(4000).decode("utf-8", errors="replace")
        data = json.loads(text)
        detail = data.get("detail", text)
        if not isinstance(detail, str):
            detail = json.dumps(detail, ensure_ascii=False)
        return "主程序 HTTP %s：%s" % (exc.code, detail[:1000])
    except Exception:
        return "主程序 HTTP %s" % exc.code


def run_job(job_id: str, kind: str, payload: dict, cookie: str) -> None:
    started = datetime.now().astimezone()
    stage = "composing" if kind == "motion_photo" else "waiting_main"
    update_job(job_id, status="running", stage=stage, started_at=started.isoformat(timespec="seconds"))
    output_path = ""
    try:
        if kind == "ai_video":
            result = run_ai_video(job_id, payload)
        elif kind == "image_edit":
            result = run_image_edit(job_id, payload)
        elif kind == "text_motion":
            result = run_text_motion(job_id, payload, cookie)
        elif kind == "motion_photo":
            result, output_path = make_motion_photo(job_id, payload)
        else:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            req = urllib.request.Request(
                MAIN + ROUTES[kind], data=body, method="POST",
                headers={"Content-Type": "application/json", "Cookie": cookie},
            )
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            try:
                with opener.open(req, timeout=360) as response:
                    result = json.loads(response.read().decode("utf-8"))
            except urllib.error.HTTPError as exc:
                raise RuntimeError(main_error(exc))
            if not isinstance(result, dict):
                raise RuntimeError("主程序返回格式不正确")
            if kind in ("image", "motion") and not result.get("material_id"):
                raise RuntimeError("主程序未返回素材编号，请核对素材库")
            if kind in ("image", "motion"):
                try:
                    import materials_api
                    with materials_api.ext_db() as material_conn:
                        materials_api.set_group(material_conn, int(result["material_id"]), "social")
                except Exception as group_exc:
                    # 素材已经生成，分组失败不能伪报成生成失败。
                    result["group_warning"] = str(group_exc)[:500]
        finished = datetime.now().astimezone()
        update_job(
            job_id, status="done", stage="done", result_json=json.dumps(result, ensure_ascii=False),
            output_path=output_path, finished_at=finished.isoformat(timespec="seconds"),
            duration_ms=max(0, int((finished - started).total_seconds() * 1000)), error="",
        )
    except UnknownJobError as exc:
        finished = datetime.now().astimezone()
        update_job(
            job_id, status="unknown", stage="unknown", error=str(exc)[:1600], output_path="",
            finished_at=finished.isoformat(timespec="seconds"),
            duration_ms=max(0, int((finished - started).total_seconds() * 1000)),
        )
    except Exception as exc:
        finished = datetime.now().astimezone()
        update_job(
            job_id, status="failed", stage="failed", error=str(exc)[:1600], output_path="",
            finished_at=finished.isoformat(timespec="seconds"),
            duration_ms=max(0, int((finished - started).total_seconds() * 1000)),
        )


@app.get("/capabilities")
def capabilities():
    return {
        "ok": True,
        "ffmpeg_available": Path(FFMPEG).is_file() or bool(shutil.which("ffmpeg")),
        "motion_photo_export": True,
        "remote_ai_video": video_config()["enabled"],
        "remote_ai_video_adapter": "ark_seedance",
        "remote_image_edit": image_edit_config()["enabled"],
        "remote_image_edit_adapter": "ark_seedream_edit",
        "text_to_local_motion": True,
        "app_db_readonly": False,
    }


@app.get("/video-config")
def get_video_config():
    return {"ok": True, "config": public_video_config()}


@app.put("/video-config")
def put_video_config(body: VideoConfigIn, request: Request):
    return {"ok": True, "config": save_video_config(body, request)}


@app.get("/image-edit-config")
def get_image_edit_config():
    return {"ok": True, "config": public_image_edit_config()}


@app.put("/image-edit-config")
def put_image_edit_config(body: ImageEditConfigIn):
    return {"ok": True, "config": save_image_edit_config(body)}


@app.post("/jobs", status_code=202)
def submit_job(body: JobIn, request: Request):
    payload = clean_payload(body.kind, body.payload)
    cookie = request.headers.get("cookie", "")
    if "hid_session=" not in cookie:
        raise HTTPException(401, "请先登录中控")
    if body.kind == "ai_video":
        if not video_config()["enabled"]:
            raise HTTPException(409, "AI 图生视频未配置并启用，未创建任务、未调用接口")
        if body.payload.get("confirm_paid") != "确认付费生成":
            raise HTTPException(400, "每次真实图生视频都需要确认可能产生费用")
    if body.kind == "image_edit":
        if not image_edit_config()["enabled"]:
            raise HTTPException(409, "资料库图片二创未配置独立模型与 Key，未创建任务、未调用接口")
        if body.payload.get("confirm_paid") != "确认付费生成":
            raise HTTPException(400, "每次 AI 图片二创都需要确认可能产生费用")
    if body.kind == "text_motion" and body.payload.get("confirm_paid") != "确认付费生成":
        raise HTTPException(400, "文生图步骤可能产生费用，每次任务都需要确认")
    with db() as conn:
        old = conn.execute(
            "select * from production_jobs where kind=? and client_token=?", (body.kind, body.client_token)
        ).fetchone()
        if old:
            return {"ok": True, "duplicate": True, "job": public_job(old)}
        job_id = uuid.uuid4().hex
        conn.execute(
            """insert into production_jobs(job_id,client_token,kind,status,stage,payload_json,created_at)
               values(?,?,?,'queued','queued',?,?)""",
            (job_id, body.client_token, body.kind, json.dumps(payload, ensure_ascii=False), now_text()),
        )
    executor.submit(run_job, job_id, body.kind, payload, cookie)
    return {"ok": True, "duplicate": False, "job": public_job(get_row(job_id))}


@app.get("/jobs")
def list_jobs(limit: int = Query(default=20, ge=1, le=100), kind: str = Query(default="")):
    sql = "select * from production_jobs"
    args = []
    if kind:
        if kind not in KINDS:
            raise HTTPException(400, "制作类型不正确")
        sql += " where kind=?"
        args.append(kind)
    sql += " order by created_at desc"
    with db() as conn:
        from cleanup_api import visible
        rows = visible(conn.execute(sql, args),"job","job_id",limit)
        active = conn.execute("select count(*) from production_jobs where status in ('queued','running')").fetchone()[0]
    return {"ok": True, "items": [public_job(row) for row in rows], "active": active}


@app.get("/jobs/{job_id}")
def job_detail(job_id: str):
    return {"ok": True, "job": public_job(get_row(job_id))}


@app.get("/jobs/{job_id}/download")
def download(job_id: str):
    row = get_row(job_id)
    if row["kind"] != "motion_photo" or row["status"] != "done" or not row["output_path"]:
        raise HTTPException(404, "没有可下载的实况文件")
    path = Path(row["output_path"]).resolve()
    if path.parent != EXPORT_DIR or not path.is_file():
        raise HTTPException(404, "导出文件不存在")
    return FileResponse(str(path), media_type="image/jpeg", filename=path.name, content_disposition_type="attachment")


init_storage()
