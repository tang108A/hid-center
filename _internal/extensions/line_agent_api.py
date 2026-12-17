"""Read-only F11 shadow endpoints. Agents advise; the fixed matcher previews separately."""
import json
import sqlite3
from contextlib import closing
from fastapi import APIRouter
import line_assets as b
import line_maker as m
import line_api as fixed
import line_agents as agents
import line_review as review
from story_api import fail

router = APIRouter(prefix="/factory-v6/agents")


def readonly():
    path = b.STORE / "desk.db"
    if not path.is_file():
        fail("素材索引尚未建立，请先运行固定扫描程序")
    return sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)


def records(rows):
    return [json.loads(x[0]) for x in rows]


def legacy_candidate(candidate, enabled=False):
    """Fill only missing pre-F11 fields on an in-memory copy; never write the task."""
    if not enabled or not isinstance(candidate, dict):
        return candidate, []
    z = dict(candidate)
    defaults = {"meme": "情景反差", "pace": "短停再接",
                "reaction_type": "宠物动态" if z.get("action") in ("跳舞", "等待", "看手机", "松口气", "点头", "静态") else "魔改搞笑"}
    filled = []
    for key, value in defaults.items():
        if not isinstance(z.get(key), str) or not z[key].strip():
            z[key] = value
            filled.append(key)
    return m.enrich(z), filled


def scope_input(v):
    board, platform = v.get("board"), v.get("platform")
    if board not in agents.BOARDS or platform not in agents.PLATFORMS:
        fail("业务板块或平台无效")
    return board, platform


def preview_context(v, candidate):
    board, platform = scope_input(v)
    length, split = v.get("length", 5.5), v.get("split", 2.3)
    with closing(readonly()) as c:
        bases, layers = fixed_preview(c, board, platform, candidate, float(length), float(split), str(v.get("base_sha", "")))
        flags = review.flag_map(records(c.execute("select info from assets")))
    labels = v.get("tags") if isinstance(v.get("tags"), list) else ["身高 165 测试", "爱好 徒步"]
    task = {"board": board, "platform": platform, "copy": candidate, "layers": layers,
            "tags": labels if platform == "xhs" else [], "visual_flags": flags}
    return board, platform, bases, layers, flags, task


def brief(x):
    x = review.enrich(x)
    return {"id": x["id"], "sha": x["sha"], "name": x["name"], "role": x["role"],
            "scope": x.get("scope", ""), "kind": x["kind"], "duration": x.get("duration", 0),
            "audio": x.get("audio", False), "tags": x.get("tags", ""),
            "quality": x["quality"], "quality_label": x["quality_label"], "quality_source": x["quality_source"],
            "visual_review": [x["review"]] if x["quality"] in ("review", "blocked") else []}


def fixed_preview(c, board, platform, copy, length, split, base_sha=""):
    scope = board + "/" + b.PLAT[platform]
    rows = records(c.execute("select info from assets where role='底图' and scope=? order by path", (scope,)))
    root = b.folder(board, platform)
    bases = []
    for x in rows:
        if review.effective(x)["quality"] == "blocked":
            continue
        try:
            from pathlib import Path
            if not Path(x.get("ref", x["path"])).is_relative_to(root):
                continue
        except (KeyError, ValueError):
            continue
        if platform == "xhs" and x["kind"] != "图片":
            continue
        if platform == "dy" and (x["kind"] not in ("视频", "动图", "图片") or x["kind"] != "图片" and x.get("duration", 0) < length):
            continue
        bases.append(x)
    if base_sha:
        bases.sort(key=lambda x: x["sha"] != base_sha)
    layers = []
    if bases:
        base = fixed.putlayer(bases[0], "底图", 0, length, 540, "中央", 0)
        base.update(scope=bases[0]["scope"], kind=bases[0]["kind"], quality=review.effective(bases[0])["quality"])
        layers.append(base)
    if platform == "dy":
        for role in (copy["reaction_type"], "宠物动态" if copy["reaction_type"] == "魔改搞笑" else "魔改搞笑"):
            options = fixed.candidates(c, role, copy["action"], copy["mood"])
            if options:
                x = options[0]
                layer = fixed.putlayer(x, role, split, min(x.get("duration") or 1.6, length - split, 3), 220, "右", 0)
                layer.update(kind=x["kind"], checked=x.get("checked", False), quality=review.effective(x)["quality"])
                layers.append(layer)
                break
        voice = next((x for x in fixed.candidates(c, "配音", "", copy["mood"]) if x.get("audio")), None)
        if voice:
            layers.append(fixed.putlayer(voice, "配音", split, min(voice.get("duration") or 1.6, length - split, 3), 194, "右", 72))
        # Deliberately do not call popular_bgm: it records history and is not shadow-safe.
        bgm = next((x for x in fixed.candidates(c, "背景音乐") if x.get("audio")), None)
        if bgm:
            layers.append(fixed.putlayer(bgm, "背景音乐", 0, length, 194, "右", 16))
    return bases, layers


@router.get("/contracts")
def contracts():
    return agents.contracts()


@router.get("/material-reviews")
def material_reviews():
    with closing(readonly()) as c:
        rows = records(c.execute("select info from assets"))
    result = review.catalog(rows)
    result.update(mode="readonly_catalog", writes={"tasks": 0, "events": 0, "assets": 0},
                  rules={"approved": "人工实看画面可用；授权仍按原字段单独核对",
                         "review": "灰名单，保留内部试样并在质检中提示，不直接发布",
                         "blocked": "黑名单，固定匹配排除；原文件仍保留",
                         "unrated": "未分级不等于可用，也不等于禁用"})
    return result


@router.post("/shadow")
def shadow(v: dict):
    board, platform = scope_input(v)
    length, split = v.get("length", 5.5), v.get("split", 2.3)
    candidate = v.get("candidate")
    if candidate is None:
        options = m.scripts(board, platform, {})
        key = str(v.get("key", ""))
        candidate = next((x for x in options if key and str(x.get("key")) == key), options[0] if options else None)
    candidate, filled = legacy_candidate(candidate, bool(v.get("legacy_compat", False)))
    copy_result = agents.copy_agent(board, platform, candidate)
    storyboard = agents.storyboard_agent(board, platform, candidate, length, split)
    compatibility = {"legacy_defaults": filled, "task_writes": 0}
    if not copy_result["approved"] or not storyboard["approved"]:
        return {"copy": copy_result, "storyboard": storyboard, "fixed_preview": [],
                "quality": agents.quality_agent({"board": board, "platform": platform, "copy": copy_result["copy"]}),
                "compatibility": compatibility,
                "writes": {"tasks": 0, "events": 0, "bgm_history": 0}, "published": False}
    board, platform, bases, layers, flags, task = preview_context(v, copy_result["copy"])
    quality = agents.quality_agent(task, bool(v.get("require_bgm", False)))
    return {"schema": agents.SCHEMA, "version": agents.VERSION, "copy": copy_result,
            "storyboard": storyboard, "fixed_preview": [brief(x) for x in bases[:5]], "quality": quality,
            "material_review": {"flagged_unique": len(flags), "base_quality": review.effective(bases[0])["quality_label"] if bases else "无底图"},
            "compatibility": compatibility,
            "boundaries": {"agent_selected_asset": False, "fixed_matcher_preview_only": True,
                           "visual_flags_are_advisory": True, "production_task_id": None},
            "writes": {"tasks": 0, "events": 0, "bgm_history": 0}, "published": False}


@router.post("/model-shadow")
def model_shadow(v: dict):
    """Validate three external-model products and a separately resolved fixed preview."""
    board, platform = scope_input(v)
    candidate = v.get("candidate")
    length, split = v.get("length", 5.5), v.get("split", 2.3)
    copy_result = agents.copy_agent(board, platform, candidate)
    copy_result["mode"], copy_result["external_model"] = "model_shadow", True
    storyboard = agents.model_storyboard_agent(board, platform, candidate, v.get("storyboard"), length, split)
    if not copy_result["approved"]:
        return {"schema": agents.SCHEMA, "version": agents.VERSION, "copy": copy_result,
                "storyboard": storyboard, "fixed_preview": [],
                "quality": agents.model_quality_agent({"board": board, "platform": platform, "copy": copy_result["copy"]}, v.get("quality")),
                "boundaries": {"agent_selected_asset": False, "production_task_id": None},
                "writes": {"tasks": 0, "events": 0, "bgm_history": 0}, "published": False}
    board, platform, bases, layers, flags, task = preview_context(v, copy_result["copy"])
    quality = agents.model_quality_agent(task, v.get("quality"), bool(v.get("require_bgm", False)))
    return {"schema": agents.SCHEMA, "version": agents.VERSION, "copy": copy_result,
            "storyboard": storyboard, "fixed_preview": [brief(x) for x in bases[:5]], "quality": quality,
            "material_review": {"flagged_unique": len(flags), "base_quality": review.effective(bases[0])["quality_label"] if bases else "无底图"},
            "model": {"enabled": True, "validated_by_fixed_program": True, "raw_output_executed": False},
            "boundaries": {"agent_selected_asset": False, "fixed_matcher_preview_only": True,
                           "visual_flags_are_advisory": True, "production_task_id": None},
            "writes": {"tasks": 0, "events": 0, "bgm_history": 0}, "published": False}
