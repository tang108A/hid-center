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
    board, platform = v.get("board"), v.get("platform")
    if board not in agents.BOARDS or platform not in agents.PLATFORMS:
        fail("业务板块或平台无效")
    length, split = v.get("length", 5.5), v.get("split", 2.3)
    candidate = v.get("candidate")
    if candidate is None:
        options = m.scripts(board, platform, {})
        key = str(v.get("key", ""))
        candidate = next((x for x in options if key and str(x.get("key")) == key), options[0] if options else None)
    copy_result = agents.copy_agent(board, platform, candidate)
    storyboard = agents.storyboard_agent(board, platform, candidate, length, split)
    if not copy_result["approved"] or not storyboard["approved"]:
        return {"copy": copy_result, "storyboard": storyboard, "fixed_preview": [],
                "quality": agents.quality_agent({"board": board, "platform": platform, "copy": copy_result["copy"]}),
                "writes": {"tasks": 0, "events": 0, "bgm_history": 0}, "published": False}
    with closing(readonly()) as c:
        bases, layers = fixed_preview(c, board, platform, copy_result["copy"], float(length), float(split), str(v.get("base_sha", "")))
        flags = review.flag_map(records(c.execute("select info from assets")))
    labels = v.get("tags") if isinstance(v.get("tags"), list) else ["身高 165 测试", "爱好 徒步"]
    task = {"board": board, "platform": platform, "copy": copy_result["copy"], "layers": layers,
            "tags": labels if platform == "xhs" else [], "visual_flags": flags}
    quality = agents.quality_agent(task, bool(v.get("require_bgm", False)))
    return {"schema": agents.SCHEMA, "version": agents.VERSION, "copy": copy_result,
            "storyboard": storyboard, "fixed_preview": [brief(x) for x in bases[:5]], "quality": quality,
            "material_review": {"flagged_unique": len(flags), "base_quality": review.effective(bases[0])["quality_label"] if bases else "无底图"},
            "boundaries": {"agent_selected_asset": False, "fixed_matcher_preview_only": True,
                           "visual_flags_are_advisory": True, "production_task_id": None},
            "writes": {"tasks": 0, "events": 0, "bgm_history": 0}, "published": False}
