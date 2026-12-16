"""Read-only F11 shadow endpoints. Agents advise; the fixed matcher previews separately."""
import json
import sqlite3
from contextlib import closing
from fastapi import APIRouter
import line_assets as b
import line_maker as m
import line_api as fixed
import line_agents as agents
from story_api import fail

router = APIRouter(prefix="/factory-v6/agents")

# Curated from the F10.1 contact-sheet review. Advisory only; originals are untouched.
VISUAL_FLAGS = {
    "b6327b14cd8db656fadefc37bf105671b3e70087601d151cbb0aec40c7f99974": ["画面为手机屏摄，自动发布前需替换或复核"],
    "e6a945cd6cfec19fd9d76bffe3634800dc13f1272c4e56127900b2a642d3f264": ["近距离正脸，需核对肖像与使用场景"],
    "1eab5ffc50853b18cf85165d963c1055f2090fd1f325b40912b5b252efce8aec": ["画面含明显招牌或屏幕文字，需复核"],
    "035e7aea289e89c1f58b00aadb1187996e289537b14e12d637581978cabc61e0": ["画面含手机屏摄和近景人物，需复核"],
    "d4d46a7f851996dc80c5de07bf8f8356035bfd165ec6633e77cdad4764113248": ["画面含明显招牌，需核对场景和标识"],
    "4b8c32e1511a74e9c8b881f4efd1b12c31e580630948efe59446320069d67dfa": ["画面偏暗且主体难辨认，需替换或复核"],
}


def readonly():
    path = b.STORE / "desk.db"
    if not path.is_file():
        fail("素材索引尚未建立，请先运行固定扫描程序")
    return sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)


def records(rows):
    return [json.loads(x[0]) for x in rows]


def brief(x):
    return {"id": x["id"], "sha": x["sha"], "name": x["name"], "role": x["role"],
            "scope": x.get("scope", ""), "kind": x["kind"], "duration": x.get("duration", 0),
            "audio": x.get("audio", False), "tags": x.get("tags", ""),
            "visual_review": VISUAL_FLAGS.get(x["sha"], [])}


def fixed_preview(c, board, platform, copy, length, split, base_sha=""):
    scope = board + "/" + b.PLAT[platform]
    rows = records(c.execute("select info from assets where role='底图' and scope=? order by path", (scope,)))
    root = b.folder(board, platform)
    bases = []
    for x in rows:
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
        base.update(scope=bases[0]["scope"], kind=bases[0]["kind"])
        layers.append(base)
    if platform == "dy":
        for role in (copy["reaction_type"], "宠物动态" if copy["reaction_type"] == "魔改搞笑" else "魔改搞笑"):
            options = fixed.candidates(c, role, copy["action"], copy["mood"])
            if options:
                x = options[0]
                layer = fixed.putlayer(x, role, split, min(x.get("duration") or 1.6, length - split, 3), 220, "右", 0)
                layer.update(kind=x["kind"], checked=x.get("checked", False))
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
    task = {"board": board, "platform": platform, "copy": copy_result["copy"], "layers": layers,
            "tags": ["身高 165 测试", "爱好 徒步"] if platform == "xhs" else [],
            "visual_flags": VISUAL_FLAGS}
    quality = agents.quality_agent(task, bool(v.get("require_bgm", False)))
    return {"schema": agents.SCHEMA, "version": agents.VERSION, "copy": copy_result,
            "storyboard": storyboard, "fixed_preview": [brief(x) for x in bases[:5]], "quality": quality,
            "boundaries": {"agent_selected_asset": False, "fixed_matcher_preview_only": True,
                           "visual_flags_are_advisory": True, "production_task_id": None},
            "writes": {"tasks": 0, "events": 0, "bgm_history": 0}, "published": False}
