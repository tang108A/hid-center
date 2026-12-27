"""Scene-locked story rules for offline Douyin drafts.

The base video selects the business identity. Reaction assets are selected before
captions and act as characters; they are never decorative stickers. This module
has no model, publishing, account or phone access.
"""
import json
import random

BUSINESS = {
    "BGO": {
        "identity": "BGO领队/经纪人",
        "scenes": {"舞台灯光", "现场全景", "开场前", "交接班", "下班路上", "静物细节"},
        "roles": {"我（领队）", "女孩", "老大", "客人", "同事"},
        "tokens": ("女孩", "老大", "领队", "客人", "同事", "排班", "上台", "新人", "群公告"),
    },
    "商K": {
        "identity": "商务KTV队长/领队",
        "scenes": {"现场全景", "开场前", "交接班", "下班路上", "静物细节"},
        "roles": {"我（队长）", "女孩", "客人", "同事", "领导"},
        "tokens": ("女孩", "队长", "客人", "同事", "领导", "包房", "包厢", "话筒", "果盘", "服务员", "收工"),
    },
}

ACTIONS = ("看手机", "偷听", "探头", "张望", "等待", "跳舞", "鼓掌", "点头", "惊讶", "捂脸", "摊手", "忙碌", "装忙", "寻找", "松口气")


def seed(story_id, topic, setup, turn, title, roles, actions, partners=(), partner_actions=(), recipe="反转", mood="无奈", rhythm="铺垫后反转"):
    return {
        "story_id": story_id,
        "topic": topic,
        "setup": setup,
        "turn": turn,
        "title": title,
        "roles": set(roles),
        "actions": set(actions),
        "partners": set(partners),
        "partner_actions": set(partner_actions),
        "recipe": recipe,
        "mood": mood,
        "rhythm": rhythm,
    }


STORIES = {
    "BGO": [
        seed("BGO-01", "老大关心", "女孩说今天只是有点累", "实际上的{actor}：", "女孩说累，领队脚步却很诚实", ["我（领队）"], ["偷听", "探头", "张望", "等待"], ["女孩"], ["看手机", "点头", "等待"], "前后反转", "关心"),
        seed("BGO-02", "搞笑客人", "客人说只坐十分钟", "结果他开始讲人生", "客人的十分钟，从来不止十分钟", ["我（领队）", "女孩"], ["惊讶", "捂脸", "摊手", "偷听", "等待"], ["客人"], ["看手机", "点头", "惊讶"], "轻吐槽", "无奈"),
        seed("BGO-03", "排班共鸣", "说好八点到的女孩终于上台", "台下的{actor}：", "看到女孩准时上台，领队终于松口气", ["我（领队）"], ["跳舞", "鼓掌", "点头", "松口气"], ["女孩"], ["点头", "跳舞"], "松口气收尾", "欣慰"),
        seed("BGO-04", "带人日常", "教女孩十遍动作终于跟上", "台下的{actor}：", "教了十遍以后，领队比台上还投入", ["我（领队）"], ["跳舞", "鼓掌", "点头", "松口气"], ["女孩", "同事"], ["跳舞", "点头"], "前后反转", "欣慰"),
        seed("BGO-05", "老大关心", "老大说只问两句工作", "实际上的{actor}：", "老大说只问两句，女孩不敢先走", ["女孩"], ["惊讶", "点头", "看手机", "等待"], ["老大", "我（领队）"], ["偷听", "探头", "点头"], "误会视角", "紧张"),
        seed("BGO-06", "排班共鸣", "同事说今晚一定提前到", "实际上的{actor}：", "提前到这句话，领队听了太多次", ["我（领队）", "同事"], ["看手机", "捂脸", "摊手", "偷听"], ["同事", "我（领队）"], ["看手机", "装忙"], "轻吐槽", "无奈"),
        seed("BGO-07", "搞笑客人", "客人说给女孩看个搞笑视频", "我假装在忙，实际上的{actor}：", "客人分享视频，领队假装没有偷看", ["我（领队）"], ["偷听", "探头", "看手机"], ["女孩", "客人"], ["看手机", "点头"], "误会视角", "好奇"),
        seed("BGO-08", "带人日常", "新人说想先看一遍再上台", "实际上的{actor}：", "新人先看一遍，领队先看她十遍", ["我（领队）", "女孩"], ["点头", "惊讶", "等待", "摊手"], ["女孩", "我（领队）"], ["点头", "等待"], "悬念等待", "期待"),
        seed("BGO-09", "排班共鸣", "群公告发三遍还有人问集合", "实际上的{actor}：", "群公告发了三遍，领队还在回答集合地点", ["我（领队）"], ["看手机", "捂脸", "摊手"], ["同事", "女孩"], ["看手机", "惊讶"], "轻吐槽", "无奈"),
        seed("BGO-10", "带人日常", "你夸女孩一句她能记一个月", "那你说她一句呢", "领队的一句话，女孩有两种记法", ["我（领队）", "女孩"], ["点头", "跳舞", "鼓掌"], ["女孩"], ["点头", "跳舞"], "节奏对照", "自嘲"),
        seed("BGO-11", "收工共鸣", "领队说今晚一定早点睡", "实际上的{actor}：", "领队的早睡，从再看一眼手机开始", ["我（领队）"], ["看手机", "捂脸", "等待"], ["女孩", "同事"], ["看手机"], "前后反转", "自嘲"),
        seed("BGO-12", "老大关心", "老大说只是路过看看女孩", "实际上的{actor}：", "老大说只是路过，领队决定再看看", ["我（领队）", "老大"], ["偷听", "探头", "装忙"], ["女孩"], ["看手机", "点头"], "误会视角", "好奇"),
    ],
    "商K": [
        seed("SK-01", "队伍边界", "其他队长给我的女孩打电话", "我假装不在，实际上的{actor}：", "嘴上说不在，队长已经靠近偷听", ["我（队长）"], ["偷听", "探头"], ["女孩"], ["看手机"], "前后反转", "警觉"),
        seed("SK-02", "包房客人", "客人说这是最后一首", "实际上的{actor}：", "最后一首之后，队长还在门口等", ["我（队长）", "客人"], ["等待", "捂脸", "摊手", "看手机", "跳舞"], ["客人", "我（队长）"], ["看手机", "点头", "等待", "跳舞"], "轻吐槽", "无奈"),
        seed("SK-03", "包房日常", "果盘刚摆好客人又要一份", "实际上的{actor}：", "果盘刚落桌，队长又转身了", ["我（队长）", "女孩"], ["惊讶", "摊手", "点头", "忙碌"], ["客人"], ["点头", "看手机"], "轻吐槽", "忙碌"),
        seed("SK-04", "包房救火", "包房空调来回调了六次", "实际上的{actor}：", "队长今晚最熟的路，是包房到空调", ["我（队长）", "同事"], ["忙碌", "装忙", "摊手"], ["客人"], ["等待", "点头"], "节奏对照", "忙碌"),
        seed("SK-05", "包房救火", "话筒没电全场安静十秒", "实际上的{actor}：", "话筒没电的十秒，队长先醒了", ["我（队长）", "客人"], ["惊讶", "等待", "偷听"], ["同事", "客人"], ["惊讶", "等待"], "悬念等待", "紧张"),
        seed("SK-06", "陪笑共鸣", "客人唱歌，好听难听都鼓掌", "实际上的{actor}：", "包房里的掌声，队长从不缺席", ["我（队长）", "女孩", "同事"], ["鼓掌", "点头", "装忙"], ["客人"], ["点头", "跳舞"], "群像反差", "自嘲"),
        seed("SK-07", "陪笑共鸣", "客人讲的笑话并不好笑", "实际上的{actor}：", "客人讲完笑话，队长先笑了", ["我（队长）", "女孩"], ["鼓掌", "点头", "偷听"], ["客人"], ["点头", "跳舞"], "轻吐槽", "自嘲"),
        seed("SK-08", "包房救火", "客人一晚换了三次包房", "实际上的{actor}：", "换到第三间，队长已经不想坐下了", ["我（队长）", "同事"], ["忙碌", "捂脸", "摊手"], ["客人"], ["等待", "点头"], "轻吐槽", "无奈"),
        seed("SK-09", "同事共鸣", "领导巡场正好看到我们最闲", "实际上的{actor}：", "同事最默契的时刻，是一起装忙", ["同事", "我（队长）"], ["装忙", "偷听", "跳舞"], ["同事", "我（队长）"], ["装忙", "偷听"], "群像反差", "尴尬"),
        seed("SK-10", "包房救火", "客人说东西不见了", "实际上的{actor}：", "一句话以后，全包房开始找东西", ["我（队长）", "同事"], ["寻找", "忙碌", "摊手"], ["客人"], ["等待", "看手机"], "结果前置", "忙碌"),
        seed("SK-11", "收工共鸣", "凌晨收工我说一定睡到中午", "实际上的{actor}：", "队长的闹钟，常常比收工更早醒", ["我（队长）"], ["看手机", "惊讶", "捂脸"], ["同事", "领导"], ["看手机"], "前后反转", "自嘲"),
        seed("SK-12", "接待日常", "说好八点到客人七点半就到了", "实际上的{actor}：", "客人提前半小时，队长提前进入救火", ["我（队长）", "同事"], ["惊讶", "忙碌", "看手机"], ["客人"], ["等待", "点头"], "结果前置", "忙碌"),
    ],
}


def short_role(role):
    return "我" if role.startswith("我（") else role


def validate_plan(line, scene, reaction, role, action, reaction2="", role2="", action2=""):
    if line not in BUSINESS:
        return
    rule = BUSINESS[line]
    if scene not in rule["scenes"]:
        raise ValueError("底图场景与业务线不符：商K须用包房/工作现场，BGO才能使用舞台灯光")
    if not reaction:
        raise ValueError("请先选择反应素材，再生成情景代入句")
    if role not in rule["roles"]:
        raise ValueError("反应素材扮演的角色不符合当前业务身份")
    if action not in ACTIONS:
        raise ValueError("请选择反应素材的实际动作")
    if reaction2:
        if reaction2 == reaction:
            raise ValueError("第二个反应素材不能与第一个相同")
        if role2 not in rule["roles"] or action2 not in ACTIONS:
            raise ValueError("请补齐第二个反应素材的角色和动作")


def matched_stories(line, role, action, role2="", action2="", recipe="", catalog=None):
    validate_plan(line, next(iter(BUSINESS[line]["scenes"])), "selected", role, action, "second" if role2 else "", role2, action2)
    result = []
    for item in (STORIES[line] if catalog is None else catalog):
        if role not in item["roles"] or action not in item["actions"]:
            continue
        if role2 and (role2 not in item["partners"] or action2 not in item["partner_actions"]):
            continue
        if recipe and item["recipe"] != recipe:
            continue
        result.append(item)
    return result


def make_choices(line, scene, role, action, role2="", action2="", recipe="", count=10, seen=(), seed_value="", catalog=None):
    items = matched_stories(line, role, action, role2, action2, recipe, catalog)
    if not items:
        raise ValueError("当前角色和动作没有成立的工作故事，请更换反应素材或重新标注，不要硬套文案")
    random.Random(seed_value).shuffle(items)
    used = set(seen)
    items.sort(key=lambda x:(x["story_id"] in used,scene not in x.get("best_scenes",[])))
    choices = []
    for item in items[:count]:
        actor = short_role(role)
        turn = item["turn"].format(actor=actor)
        captions = []
        for candidate in (
            item["setup"] + "\n" + turn,
            item["setup"] + "\n实际上的" + actor + "：",
            item["title"][:16] + "\n" + turn,
            item["setup"] + "\n" + actor + "的反应没藏住",
        ):
            if candidate not in captions and any(t in candidate for t in BUSINESS[line]["tokens"]) and all(0 < len(line) <= 16 for line in candidate.splitlines()):
                captions.append(candidate)
            if len(captions) == 3:
                break
        if len(captions) < 3:
            for tail in ("这时的"+actor+"：","再看看"+actor+"：","轮到"+actor+"出场"):
                candidate=item["setup"]+"\n"+tail
                if len(captions)<3 and candidate not in captions and any(t in candidate for t in BUSINESS[line]["tokens"]):captions.append(candidate)
            if len(captions)<3:continue
        reaction_map = [{"role": role, "action": action}]
        if role2:
            reaction_map.append({"role": role2, "action": action2})
        body = item["setup"] + "。" + turn + " 以" + BUSINESS[line]["identity"] + "视角记录这一工作反应。虚构演绎，仅供娱乐。"
        choices.append({
            "key": item["story_id"],
            "recent": item["story_id"] in used,
            "title": item["title"],
            "body": body,
            "hashtags": [scene, item["topic"], "虚构演绎"],
            "captions": captions,
            "variables": {
                "场景": scene,
                "事件": item["setup"],
                "关系": "＋".join([role] + ([role2] if role2 else [])),
                "冲突": item["topic"],
                "情绪": item["mood"],
                "反应": json.dumps(reaction_map, ensure_ascii=False),
                "配方": item["recipe"],
                "节奏": item["rhythm"],
                "身份": BUSINESS[line]["identity"],
                "结构":item.get("structure",""),
                "话题": item["topic"],
            },
        })
    if not choices:raise ValueError("当前条件下无有效字幕，请检查故事或调整角色")
    return choices


def validate_edit(line, title, body, caption):
    if line not in BUSINESS:
        return
    text = title + body + caption
    if not any(token in caption for token in BUSINESS[line]["tokens"]):
        raise ValueError("情景代入句缺少当前业务的人物或工作事件，不能只写灯光、镜头和画面")
    generic_only = ("舞台在跳", "手机也在忙", "灯一亮就对齐", "角落刚找到", "灯光也到了", "全景刚铺好")
    if any(phrase in text for phrase in generic_only):
        raise ValueError("上一版泛画面文案已停用，请改为具体人物关系和工作梗")
