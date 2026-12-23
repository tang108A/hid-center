"""F20 content-factory AI routing configuration and idempotent run ledger.

The browser owns the WorkBuddy Cloud session. This module never receives provider
credentials and never publishes content; it stores routing policy, JSON results and
execution evidence in the existing local content-factory database.
"""
import json
import re
import sqlite3
import time
import uuid
from fastapi import APIRouter
import line_assets as assets
from story_api import fail, now, pack

router = APIRouter(prefix="/factory-v6/line/ai")
VERSION = "20261220-F26"
ROUTES = {
    "copy": {"model": "hy4flash-free", "fallback_model": "auto", "timeout_ms": 35000, "max_retries": 1, "temperature": .2, "prompt_version": "copy.f31.v1"},
    "storyboard": {"model": "hy4flash-free", "fallback_model": "auto", "timeout_ms": 35000, "max_retries": 1, "temperature": .2, "prompt_version": "storyboard.f26.v1"},
    "quality": {"model": "hy4flash-free", "fallback_model": "auto", "timeout_ms": 25000, "max_retries": 1, "temperature": .1, "prompt_version": "quality.f26.v1"},
    "audio_tag": {"model": "auto", "fallback_model": "", "timeout_ms": 30000, "max_retries": 0, "temperature": .1, "prompt_version": "audio_tag.f20.v1"},
}
MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:/-]{0,99}")
KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:@/-]{0,239}")
SCHEMA = """
CREATE TABLE IF NOT EXISTS ai_configs(route text primary key,info text,updated_at text);
CREATE TABLE IF NOT EXISTS ai_runs(
 run_id text primary key,idempotency_key text unique,task_id text,route text,status text,
 requested_model text,actual_model text,prompt_version text,attempt integer,
 started_at text,finished_at text,duration_ms integer,lease_until real,
 usage text,result text,error text,trace text,cache_hits integer default 0,last_used_at text
);
CREATE INDEX IF NOT EXISTS by_ai_task on ai_runs(task_id,route,started_at);
CREATE INDEX IF NOT EXISTS by_ai_status on ai_runs(status,started_at);
"""


def init(c):
    # Do not commit an existing content transaction or write on status queries.
    ready=c.execute("select count(*) from sqlite_master where type='table' and name in ('ai_runs','ai_configs')").fetchone()[0]==2
    if ready and {'cache_hits','last_used_at'} <= {row[1] for row in c.execute('pragma table_info(ai_runs)')}:
        return
    for stmt in SCHEMA.split(';'):
        if stmt.strip():c.execute(stmt)
    columns={row[1] for row in c.execute("pragma table_info(ai_runs)")}
    if "cache_hits" not in columns:
        c.execute("alter table ai_runs add column cache_hits integer default 0")
    if "last_used_at" not in columns:
        c.execute("alter table ai_runs add column last_used_at text")
    for route, default in ROUTES.items():
        c.execute("insert or ignore into ai_configs values(?,?,?)", (route, pack(default), now()))


def clean_model(value, empty=False):
    value = str(value or "").strip()
    if empty and not value:
        return ""
    if not MODEL.fullmatch(value):
        raise ValueError("模型名称无效；只允许模型 ID，不能填写 URL 或密钥")
    return value


def clean_config(route, value):
    if route not in ROUTES or not isinstance(value, dict):
        raise ValueError("AI 节点或配置格式无效")
    default = ROUTES[route]
    try:
        timeout = int(value.get("timeout_ms", default["timeout_ms"]))
        retries = int(value.get("max_retries", default["max_retries"]))
        temperature = float(value.get("temperature", default["temperature"]))
    except (TypeError, ValueError, OverflowError):
        raise ValueError("AI 超时、重试或温度参数无效")
    if not 5000 <= timeout <= 90000 or not 0 <= retries <= 2 or not 0 <= temperature <= .7:
        raise ValueError("AI 超时须为 5–90 秒，重试 0–2 次，温度 0–0.7")
    primary = clean_model(value.get("model", default["model"]))
    fallback = clean_model(value.get("fallback_model", default["fallback_model"]), True)
    if fallback == primary:
        fallback = ""
    return {"model": primary, "fallback_model": fallback, "timeout_ms": timeout,
            "max_retries": retries, "temperature": temperature,
            "prompt_version": default["prompt_version"]}


def configs(c):
    init(c)
    result = {}
    for route, default in ROUTES.items():
        row = c.execute("select info from ai_configs where route=?", (route,)).fetchone()
        try:
            result[route] = clean_config(route, {**default, **(json.loads(row[0]) if row else {})})
        except (ValueError, TypeError, json.JSONDecodeError):
            result[route] = dict(default)
    return result


def save_configs(c, values):
    if not isinstance(values, dict) or set(values) != set(ROUTES):
        raise ValueError("必须同时提交文案、分镜、质检和音效四类完整配置")
    clean = {route: clean_config(route, value) for route, value in values.items()}
    init(c)
    for route, value in clean.items():
        c.execute("insert or replace into ai_configs values(?,?,?)", (route, pack(value), now()))
    return clean


def brief_run(row):
    if row is None:
        return None
    keys = row.keys() if isinstance(row, sqlite3.Row) else row.keys()
    result = {key: row[key] for key in keys if key not in ("result", "usage", "trace")}
    for key in ("usage", "trace"):
        if key in keys:
            try:
                result[key] = json.loads(row[key] or ("[]" if key == "trace" else "null"))
            except (TypeError, json.JSONDecodeError):
                result[key] = [] if key == "trace" else None
    result["cached"] = False
    return result


def begin(c, value):
    init(c)
    route = str(value.get("route", ""))
    task_id = str(value.get("task_id", "")).strip()[:100]
    key = str(value.get("idempotency_key", ""))
    requested = clean_model(value.get("requested_model"))
    prompt_version = str(value.get("prompt_version", ""))
    if route not in ROUTES or not task_id or not KEY.fullmatch(key):
        raise ValueError("AI 幂等请求标识无效")
    if prompt_version != ROUTES[route]["prompt_version"]:
        raise ValueError("提示词版本已变化，请刷新页面后重试")
    row = c.execute("select * from ai_runs where idempotency_key=?", (key,)).fetchone()
    if row and row["status"] == "succeeded":
        c.execute("update ai_runs set cache_hits=coalesce(cache_hits,0)+1,last_used_at=? where run_id=?", (now(), row["run_id"]))
        row = c.execute("select * from ai_runs where run_id=?", (row["run_id"],)).fetchone()
        cached = brief_run(row)
        cached.update(cached=True, result=json.loads(row["result"] or "null"))
        return cached
    if row and row["status"] == "running" and float(row["lease_until"] or 0) > time.time():
        raise RuntimeError("相同 AI 请求正在执行，请勿重复提交")
    run_id = row["run_id"] if row else uuid.uuid4().hex
    attempt = int(row["attempt"] or 0) + 1 if row else 1
    started = now()
    lease = time.time() + 120
    if row:
        c.execute("""update ai_runs set status='running',requested_model=?,actual_model='',attempt=?,
                     started_at=?,finished_at='',duration_ms=0,lease_until=?,usage=null,result=null,error='',trace='[]'
                     where run_id=?""", (requested, attempt, started, lease, run_id))
    else:
        c.execute("""insert into ai_runs(run_id,idempotency_key,task_id,route,status,requested_model,
                     actual_model,prompt_version,attempt,started_at,finished_at,duration_ms,lease_until,
                     usage,result,error,trace,cache_hits,last_used_at)
                     values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0,?)""",
                  (run_id, key, task_id, route, "running", requested, "", prompt_version,
                   attempt, started, "", 0, lease, None, None, "", "[]", started))
    return brief_run(c.execute("select * from ai_runs where run_id=?", (run_id,)).fetchone())


def finish(c, value):
    init(c)
    run_id = str(value.get("run_id", ""))
    status = str(value.get("status", ""))
    if status not in ("succeeded", "failed"):
        raise ValueError("AI 运行结束状态无效")
    row = c.execute("select * from ai_runs where run_id=?", (run_id,)).fetchone()
    if not row:
        raise ValueError("AI 运行记录不存在或已清理")
    if row["status"] == "succeeded" and status == "succeeded":
        cached = brief_run(row);cached.update(cached=True, result=json.loads(row["result"] or "null"))
        return cached
    result = value.get("result") if status == "succeeded" else None
    if status == "succeeded" and not isinstance(result, dict):
        raise ValueError("成功的 AI 运行必须保存 JSON 对象结果")
    encoded = pack(result) if result is not None else None
    if encoded and len(encoded) > 50000:
        raise ValueError("AI 结果超过本地台账容量")
    usage = value.get("usage") if isinstance(value.get("usage"), dict) else None
    trace = value.get("trace") if isinstance(value.get("trace"), list) else []
    if len(pack(trace)) > 16000:
        raise ValueError("AI 重试明细超过本地台账容量")
    try:
        duration = max(0, min(3600000, int(value.get("duration_ms", 0))))
    except (TypeError, ValueError, OverflowError):
        duration = 0
    actual = clean_model(value.get("actual_model") or row["requested_model"])
    error = str(value.get("error", "")).strip()[:600]
    if status == "failed" and not error:
        raise ValueError("失败的 AI 运行必须记录具体原因")
    c.execute("""update ai_runs set status=?,actual_model=?,finished_at=?,duration_ms=?,lease_until=0,
                 usage=?,result=?,error=?,trace=? where run_id=?""",
              (status, actual, now(), duration, pack(usage) if usage else None,
               encoded, error, pack(trace), run_id))
    saved = brief_run(c.execute("select * from ai_runs where run_id=?", (run_id,)).fetchone())
    saved["result"] = result
    return saved


def rebind(c, values, task_id):
    """Attach pre-creation browser runs to the persisted production task."""
    if not isinstance(values, dict) or not isinstance(task_id, str) or not task_id:
        return 0
    changed = 0
    init(c)
    for route, run_id in values.items():
        if route not in ROUTES or not isinstance(run_id, str) or not re.fullmatch(r"[a-f0-9]{32}", run_id):
            continue
        changed += c.execute("update ai_runs set task_id=? where run_id=? and route=?",
                             (task_id[:100], run_id, route)).rowcount
    return changed


def runs(c, task_id="", limit=40):
    init(c)
    limit = max(1, min(100, int(limit)))
    if task_id:
        rows = c.execute("select * from ai_runs where task_id=? order by rowid desc limit ?", (task_id[:100], limit))
    else:
        rows = c.execute("select * from ai_runs order by rowid desc limit ?", (limit,))
    items = [brief_run(row) for row in rows]
    counts = {key: c.execute("select count(*) from ai_runs where status=?", (key,)).fetchone()[0]
              for key in ("succeeded", "failed", "running")}
    return {"items": items, "counts": counts, "total": sum(counts.values()), "publish_action": False}


@router.get("/config")
def get_config():
    with assets.db() as c:
        return {"version": VERSION, "routes": configs(c), "provider": "workbuddy_cloud",
                "credentials_stored": False, "can_publish": False}


@router.post("/config")
def post_config(value: dict):
    try:
        with assets.db() as c:
            return {"version": VERSION, "routes": save_configs(c, value.get("routes")), "saved": True}
    except (ValueError, TypeError, sqlite3.Error) as ex:
        fail("AI 配置未保存：" + str(ex)[:220])


@router.post("/run/begin")
def post_begin(value: dict):
    try:
        with assets.db() as c:
            return begin(c, value)
    except RuntimeError as ex:
        fail(str(ex))
    except (ValueError, TypeError, sqlite3.Error) as ex:
        fail("AI 运行未登记：" + str(ex)[:220])


@router.post("/run/finish")
def post_finish(value: dict):
    try:
        with assets.db() as c:
            return finish(c, value)
    except (ValueError, TypeError, sqlite3.Error, json.JSONDecodeError) as ex:
        fail("AI 运行结果未保存：" + str(ex)[:220])


@router.get("/runs")
def get_runs(task_id: str = "", limit: int = 40):
    try:
        with assets.db() as c:
            return runs(c, task_id, limit)
    except (ValueError, TypeError, sqlite3.Error) as ex:
        fail("AI 台账读取失败：" + str(ex)[:220])
