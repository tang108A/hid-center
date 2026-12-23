# -*- coding: utf-8 -*-
"""AI 发布包：标题、正文、话题、首评与小红书逐图标记。

只写独立 content_pack_ext.db；不自动保存主草稿、不推手机、不发布。
AI 调用沿用文案模型槽位；小红书 @账号和地点只允许人工填写。
"""
from __future__ import annotations

import base64
import json
import os
import re
import sqlite3
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request
from pydantic import BaseModel, Field

import ops_api
import production_api

HOME = Path(__file__).resolve().parents[2]
DATA = HOME / "data"
APP_DB = Path(os.environ.get("HID_APP_DB", str(DATA / "app.db")))
EXT_DB = Path(os.environ.get("HID_CONTENT_PACK_DB", str(DATA / "content_pack_ext.db")))
MEDIA_DIR = Path(os.environ.get("HID_MEDIA_DIR", str(DATA / "materials"))).resolve()

app = FastAPI(title="HID AI publish packages", docs_url=None, redoc_url=None, openapi_url=None)
executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="hid-content-pack")


class UnknownGeneration(RuntimeError):
    """请求可能已经到达模型，禁止自动重试。"""


class GenerateIn(BaseModel):
    platform: str
    topic: str = Field(min_length=1, max_length=1000)
    material_ids: list[int] = Field(default_factory=list, max_length=9)
    style: str = Field(default="真实、自然、不夸张", max_length=200)
    client_token: str = Field(min_length=8, max_length=80)


class TagIn(BaseModel):
    material_id: int = Field(gt=0)
    text: str = Field(min_length=1, max_length=40)
    x: float = Field(ge=0.03, le=0.97)
    y: float = Field(ge=0.03, le=0.97)
    kind: str = "text"
    target: str = Field(default="", max_length=120)


class PackageIn(BaseModel):
    platform: str
    topic: str = Field(default="", max_length=1000)
    material_ids: list[int] = Field(default_factory=list, max_length=9)
    title: str = Field(default="", max_length=160)
    body: str = Field(default="", max_length=5000)
    hashtags: list[str] = Field(default_factory=list, max_length=12)
    comment: str = Field(default="", max_length=500)
    image_tags: list[TagIn] = Field(default_factory=list, max_length=36)
    confirmed: bool = False


def iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def db() -> sqlite3.Connection:
    conn = sqlite3.connect(str(EXT_DB), timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("pragma busy_timeout=15000")
    return conn


def app_ro() -> sqlite3.Connection:
    conn = sqlite3.connect(APP_DB.as_uri() + "?mode=ro", uri=True, timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def init_storage() -> None:
    EXT_DB.parent.mkdir(parents=True, exist_ok=True)
    with db() as conn:
        conn.executescript(
            """
            create table if not exists publish_packages(
              package_id text primary key,
              client_token text not null unique,
              platform text not null,
              topic text not null default '',
              style text not null default '真实、自然、不夸张',
              material_ids_json text not null default '[]',
              title text not null default '',
              body text not null default '',
              hashtags_json text not null default '[]',
              comment text not null default '',
              image_tags_json text not null default '[]',
              generation_status text not null,
              generation_error text not null default '',
              model text not null default '',
              confirmed integer not null default 0,
              created_at text not null,
              updated_at text not null
            );
            create index if not exists ix_pack_updated on publish_packages(updated_at desc);
            create table if not exists publish_package_events(
              id integer primary key autoincrement,
              package_id text not null,
              action text not null,
              detail text not null default '',
              created_at text not null
            );
            """
        )
        # 重启不能证明模型是否已完成；留草稿并转人工核对，不自动重新扣费。
        conn.execute(
            """update publish_packages set generation_status='unknown',
               generation_error='扩展重启时 AI 结果未回传；请保留本发布包并人工核对，不要重复生成',updated_at=?
               where generation_status in ('queued','running')""",
            (iso(),),
        )


def event(conn: sqlite3.Connection, package_id: str, action: str, detail: str = "") -> None:
    conn.execute(
        "insert into publish_package_events(package_id,action,detail,created_at) values(?,?,?,?)",
        (package_id, action, detail[:1000], iso()),
    )


def public_package(row: sqlite3.Row | dict) -> dict:
    item = dict(row)
    item.pop("client_token", None)
    from studio_v9 import TEST
    item["qa_only"]=item.get("package_id")==TEST["package"]
    for source, target in (
        ("material_ids_json", "material_ids"), ("hashtags_json", "hashtags"),
        ("image_tags_json", "image_tags"),
    ):
        try:
            item[target] = json.loads(item.pop(source) or "[]")
        except (TypeError, ValueError):
            item[target] = []
    item["confirmed"] = bool(item.get("confirmed"))
    eligible = item.get("platform") in ("douyin","xhs") and len(item.get("material_ids") or []) == 1 and len(item.get("image_tags") or []) <= int(item.get("platform")=="xhs") and not str(item.get("comment") or "").strip()
    item["can_publish"] = bool(item["confirmed"] and eligible)
    item["publish_note"] = (
        "单图或抖音 MP4 可做私密验收，须确认账号、设备及范围。"
        if item["can_publish"] else
        "限单图或抖音 MP4，首评留空。小红书可附两个普通文字标记。"
    )
    return item


def get_row(package_id: str) -> sqlite3.Row:
    with db() as conn:
        row = conn.execute("select * from publish_packages where package_id=?", (package_id,)).fetchone()
    if not row:
        raise HTTPException(404, "发布包不存在")
    return row


def clean_ids(values: list[int]) -> list[int]:
    try:
        ids = [int(x) for x in values]
    except (TypeError, ValueError) as exc:
        raise HTTPException(400, "素材编号不正确") from exc
    if len(ids) > 9 or len(set(ids)) != len(ids) or any(x <= 0 for x in ids):
        raise HTTPException(400, "请选择 1～9 个不同素材；也可以暂不选择")
    return ids


def material_rows(ids: list[int]) -> list[dict]:
    if not ids:
        return []
    with app_ro() as conn:
        rows = [dict(r) for r in conn.execute(
            "select id,title,kind,content,path,mime from materials where id in (%s)" % ",".join("?" * len(ids)), ids
        )]
    by_id = {int(row["id"]): row for row in rows}
    missing = [x for x in ids if x not in by_id]
    if missing:
        raise HTTPException(400, "素材不存在：" + ",".join(str(x) for x in missing))
    return [by_id[x] for x in ids]


def clean_hashtags(values) -> list[str]:
    if isinstance(values, str):
        values = re.split(r"[,，\n]+", values)
    if not isinstance(values, list):
        values = []
    result = []
    for raw in values:
        value = re.sub(r"\s+", "", str(raw or "").strip().lstrip("#"))[:40]
        if value and value not in result:
            result.append(value)
    return result[:12]


def clean_tags(values, ids: list[int], platform: str, ai_only: bool = False) -> list[dict]:
    if platform != "xhs" or not isinstance(values, list):
        return []
    images = {row["id"] for row in material_rows(ids) if row["kind"] == "image"}
    result = []
    counts = {}
    for raw in values:
        if not isinstance(raw, dict):
            continue
        try:
            mid = int(raw.get("material_id") or 0)
            x, y = float(raw.get("x")), float(raw.get("y"))
        except (TypeError, ValueError):
            continue
        text = str(raw.get("text") or "").strip()[:40]
        if mid not in images or not text or not (0.03 <= x <= 0.97 and 0.03 <= y <= 0.97):
            continue
        if counts.get(mid, 0) >= 4:
            continue
        kind = "text" if ai_only else str(raw.get("kind") or "text")
        if kind not in ("text", "account", "location"):
            kind = "text"
        target = "" if ai_only or kind == "text" else str(raw.get("target") or "").strip()[:120]
        result.append({"material_id": mid, "text": text, "x": round(x, 4), "y": round(y, 4), "kind": kind, "target": target})
        counts[mid] = counts.get(mid, 0) + 1
        if len(result) >= 36:
            break
    return result


def text_config() -> dict:
    with app_ro() as conn:
        settings = {row["key"]: row["value"] for row in conn.execute(
            "select key,value from settings where key in ('ai','ai_multimodal')"
        )}
    try:
        ai = json.loads(settings.get("ai") or "{}")
        mm = json.loads(settings.get("ai_multimodal") or "{}")
    except ValueError:
        return {"ready": False}
    copy = mm.get("copywriter") or {}
    reuse = bool(copy.get("reuse_kimi", True))
    base = str(copy.get("base_url") or (ai.get("base_url") if reuse else "") or "").rstrip("/")
    model = str(copy.get("model") or (ai.get("model") if reuse else "") or "").strip()
    stored_key = str(copy.get("api_key") or (ai.get("api_key") if reuse else "") or "")
    key = production_api.decrypt_secret(stored_key)
    temperature = copy.get("temperature", 1)
    if "moonshot.cn" in base:
        temperature = 1
    return {
        "ready": bool(base and model and key), "base_url": base, "model": model,
        "api_key": key, "temperature": temperature,
        "timeout_sec": min(240, max(20, int(ai.get("timeout_sec") or 120))),
    }


def material_prompts(ids: list[int]) -> tuple[str, list[dict]]:
    text_rows, image_content = [], []
    for row in material_rows(ids):
        snippet = re.sub(r"\s+", " ", str(row.get("content") or "")).strip()[:500]
        text_rows.append({"material_id": row["id"], "title": row["title"], "kind": row["kind"], "description": snippet})
        if row["kind"] == "image" and len(image_content) < 3 and row.get("path"):
            try:
                path = Path(row["path"]).resolve()
                if path.parent == MEDIA_DIR and path.is_file() and path.stat().st_size < 12 * 1024 * 1024:
                    mime = str(row.get("mime") or "image/jpeg")
                    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
                    image_content.append({"type": "image_url", "image_url": {"url": "data:%s;base64,%s" % (mime, encoded)}})
            except OSError:
                pass
    return json.dumps(text_rows, ensure_ascii=False), image_content


def build_prompt(platform: str, topic: str, style: str, ids: list[int]) -> tuple[str, list[dict]]:
    materials, images = material_prompts(ids)
    platform_name = "小红书" if platform == "xhs" else "抖音"
    tag_rule = (
        'image_tags 按图片给出 0～2 个简短文字标记建议；只能使用给出的素材编号，只给 type=text 的普通文字，'
        '不得编造 @账号、地点、品牌或人物身份；坐标 x/y 为 0.03～0.97 的图片相对位置，避开人脸和主体。'
        if platform == "xhs" else "image_tags 必须返回空数组。"
    )
    prompt = (
        "请为%s制作一套发布包。创作主题：%s\n风格要求：%s\n已选素材：%s\n"
        "只输出一个合法 JSON 对象，不要 Markdown，字段固定为："
        '{"title":"标题","body":"正文，不要重复堆叠话题","hashtags":["话题1","话题2"],'
        '"comment":"适合作为首评的自然互动评论","image_tags":[{"material_id":1,"text":"短文字","x":0.5,"y":0.2,"kind":"text","target":""}]}\n'
        "标题和正文必须符合平台语气，不编造主题中没有的事实、承诺、地址或身份；hashtags 不含 # 也可以；%s"
    ) % (platform_name, topic, style, materials, tag_rule)
    if platform=="douyin":
        prompt=prompt.replace("适合作为首评的自然互动评论","")+"\n抖音不写首评、联系方式或评论引导。comment 必须为空字符串。不得虚构薪酬、待遇、人数、门店或亲历。"
    return prompt, images


def parse_json_text(raw: str) -> dict:
    text = (raw or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.I)
    try:
        value = json.loads(text)
    except ValueError:
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            raise RuntimeError("AI 返回中没有可识别的发布包 JSON；原发布包草稿已保留")
        try:
            value = json.loads(text[start:end + 1])
        except ValueError as exc:
            raise RuntimeError("AI 发布包 JSON 格式不完整；原发布包草稿已保留") from exc
    if not isinstance(value, dict):
        raise RuntimeError("AI 发布包不是 JSON 对象")
    return value


def remote_chat(config: dict, prompt: str, images: list[dict]) -> dict:
    system = (
        "你是中文短视频与图文平台的文案编辑。你只生成草稿，不执行发布。"
        "输出必须是可以直接 json.loads 的 JSON 对象，不要代码块。"
    )
    content = [{"type": "text", "text": prompt}] + images
    payload = {
        "model": config["model"], "temperature": config["temperature"],
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": content}],
    }
    req = urllib.request.Request(
        config["base_url"] + "/chat/completions", data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        method="POST", headers={"Content-Type": "application/json", "Authorization": "Bearer " + config["api_key"]},
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=config["timeout_sec"]) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read(1600).decode("utf-8", errors="replace")
        raise RuntimeError("文案模型 HTTP %s：%s" % (exc.code, detail[:900])) from exc
    except Exception as exc:
        raise UnknownGeneration("AI 请求连接中断，结果与费用不明；发布包已保留，请人工核对后再决定是否重新生成") from exc
    try:
        raw = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise UnknownGeneration("AI 已响应但没有返回文案内容；请人工核对，系统不会自动重试") from exc
    if not isinstance(raw, str):
        raise RuntimeError("AI 返回的文案不是文本")
    return parse_json_text(raw)


def update_package(package_id: str, **fields) -> None:
    if not fields:
        return
    names = sorted(fields)
    with db() as conn:
        conn.execute(
            "update publish_packages set %s,updated_at=? where package_id=?" % ",".join(n + "=?" for n in names),
            [fields[n] for n in names] + [iso(), package_id],
        )


def run_generation(package_id: str) -> None:
    row = get_row(package_id)
    ids = json.loads(row["material_ids_json"])
    update_package(package_id, generation_status="running", generation_error="")
    try:
        config = text_config()
        if not config.get("ready"):
            raise RuntimeError("文案模型尚未配置完整；发布包草稿已保留，未调用远程接口")
        prompt, images = build_prompt(row["platform"], row["topic"], row["style"], ids)
        value = remote_chat(config, prompt, images)
        title = str(value.get("title") or "").strip()[:160]
        body = str(value.get("body") or "").strip()[:5000]
        from studio_v9 import validate_copy
        validate_copy(row["platform"],title,body,value.get("hashtags") or [])
        if not title or not body:
            raise RuntimeError("AI 返回缺少标题或正文；请在本发布包内手工补齐")
        update_package(
            package_id, title=title, body=body,
            hashtags_json=json.dumps(clean_hashtags(value.get("hashtags") or value.get("keywords")), ensure_ascii=False),
            comment="" if row["platform"]=="douyin" else str(value.get("comment") or "").strip()[:500],
            image_tags_json=json.dumps(clean_tags(value.get("image_tags"), ids, row["platform"], ai_only=True), ensure_ascii=False),
            generation_status="done", generation_error="", model=config["model"],
        )
    except UnknownGeneration as exc:
        update_package(package_id, generation_status="unknown", generation_error=str(exc)[:1200])
    except Exception as exc:
        update_package(package_id, generation_status="failed", generation_error=str(exc)[:1200])


@app.get("/capabilities")
def capabilities():
    cfg = text_config()
    return {"ok": True, "ai_copy_ready": bool(cfg.get("ready")), "model": cfg.get("model") or "", "real_publish": False}


@app.post("/packages/generate", status_code=202)
def generate(body: GenerateIn, request: Request):
    if "hid_session=" not in request.headers.get("cookie", ""):
        raise HTTPException(401, "请先登录中控")
    ops_api.require_auto()
    platform = str(body.platform or "").strip()
    if platform not in ("douyin", "xhs"):
        raise HTTPException(400, "平台只能是抖音或小红书")
    ids = clean_ids(body.material_ids)
    material_rows(ids)
    with db() as conn:
        old = conn.execute("select * from publish_packages where client_token=?", (body.client_token,)).fetchone()
        if old:
            return {"ok": True, "duplicate": True, "package": public_package(old)}
        package_id = uuid.uuid4().hex
        stamp = iso()
        conn.execute(
            """insert into publish_packages(package_id,client_token,platform,topic,style,material_ids_json,generation_status,created_at,updated_at)
               values(?,?,?,?,?,?,'queued',?,?)""",
            (package_id, body.client_token, platform, body.topic.strip(), body.style.strip(), json.dumps(ids), stamp, stamp),
        )
        event(conn, package_id, "generate", json.dumps({"style": body.style, "material_ids": ids}, ensure_ascii=False))
    executor.submit(run_generation, package_id)
    return {"ok": True, "duplicate": False, "package": public_package(get_row(package_id))}


@app.get("/packages")
def list_packages(limit: int = Query(default=20, ge=1, le=100)):
    with db() as conn:
        from cleanup_api import visible
        rows = visible(conn.execute("select * from publish_packages order by updated_at desc"),"pack","package_id",limit)
    from studio_v9 import TEST
    return {"ok": True, "items": [public_package(row) for row in rows if row["package_id"]!=TEST["package"]]}


@app.get("/packages/{package_id}")
def package_detail(package_id: str):
    return {"ok": True, "package": public_package(get_row(package_id))}


@app.put("/packages/{package_id}")
def save_package(package_id: str, body: PackageIn):
    row = get_row(package_id)
    from studio_v9 import TEST
    if package_id==TEST["package"]:raise HTTPException(409,"A级留样已隔离，请复制为新稿后再编辑")
    from studio_v9 import validate_copy
    validate_copy(body.platform,body.title,body.body,body.hashtags)
    if body.platform=="douyin" and body.comment.strip():
        raise HTTPException(409,"抖音不支持首评，请清空后保存")
    if body.platform not in ("douyin", "xhs"):
        raise HTTPException(400, "平台不正确")
    ids = clean_ids(body.material_ids)
    material_rows(ids)
    if body.confirmed and not (body.title.strip() and body.body.strip()):
        raise HTTPException(400, "标题和正文补齐后才能标记为已人工确认")
    raw_tags = [x.model_dump() if hasattr(x, "model_dump") else x.dict() for x in body.image_tags]
    tags = clean_tags(raw_tags, ids, body.platform)
    with db() as conn:
        conn.execute(
            """update publish_packages set platform=?,topic=?,material_ids_json=?,title=?,body=?,hashtags_json=?,
               comment=?,image_tags_json=?,confirmed=?,updated_at=? where package_id=?""",
            (body.platform, body.topic.strip(), json.dumps(ids), body.title.strip(), body.body.strip(),
             json.dumps(clean_hashtags(body.hashtags), ensure_ascii=False), body.comment.strip(),
             json.dumps(tags, ensure_ascii=False), int(body.confirmed), iso(), package_id),
        )
        event(conn, package_id, "confirm" if body.confirmed else "save", "人工编辑发布包；未发布")
    return {"ok": True, "package": public_package(get_row(package_id))}


init_storage()
