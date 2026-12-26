"""F12 controlled content agents. Advisory-only JSON; no task writes or publishing."""
import re

SCHEMA = "hid.content-agent.v1"
VERSION = "20261220-F26"
BOARDS = ("BGO", "商务KTV")
PLATFORMS = ("dy", "xhs")
EMOTIONS = ("笑-憋笑-吃瓜", "哭-委屈-难受", "无语-呆滞-破防", "手舞足蹈")
AUX = ("绿幕",)
LIMITS = {"title": 32, "body": 480, "mood": 12, "action": 14, "pace": 22, "meme": 20, "reaction_type": 12,
          "dialogue": 12, "partner_action": 14, "partner_mood": 12}
FORBIDDEN = re.compile(r"(?:稳赚|承诺收益|全网第一|必火|包过|百分百|绝对有效|[。？！、，]{3,}|加我|联系方式|评论.{0,4}联系|https?://)")


def problem(code, node, message, severity="block"):
    return {"code": code, "node": node, "severity": severity, "message": message}


def envelope(agent, issues, **payload):
    return {"schema": SCHEMA, "version": VERSION, "agent": agent, "mode": "shadow",
            "approved": not any(x["severity"] == "block" for x in issues),
            "issues": issues, "advisory_only": True, "can_publish": False, **payload}


def _text(value, field, issues, limit=None):
    value = value.strip() if isinstance(value, str) else ""
    if not value or len(value) > (limit or LIMITS[field]) or any(ord(x) < 32 for x in value):
        issues.append(problem("COPY_FIELD", "文案", field + " 为空、超长或含控制字符"))
    return value


def _copy(board, platform, candidate):
    issues = []
    if board not in BOARDS or platform not in PLATFORMS:
        issues.append(problem("SCOPE_INVALID", "文案", "业务板块或平台无效"))
    if not isinstance(candidate, dict):
        return {}, issues + [problem("COPY_TYPE", "文案", "文案候选必须是 JSON 对象")]
    dual = candidate.get("dialogue") == "双人补刀"
    z = {k: _text(candidate.get(k), k, issues) for k in LIMITS if k not in ("dialogue", "partner_action", "partner_mood")}
    z["dialogue"] = candidate.get("dialogue") or "单人兼容"
    if z["dialogue"] not in ("双人补刀", "单人兼容"):
        issues.append(problem("DIALOGUE_INVALID", "文案", "对话结构仅支持双人补刀或旧稿单人兼容"))
        dual = False
    if dual:
        z["partner_action"] = _text(candidate.get("partner_action"), "partner_action", issues)
        z["partner_mood"] = _text(candidate.get("partner_mood"), "partner_mood", issues)
    else:
        z["partner_action"] = ""
        z["partner_mood"] = ""
    parts = candidate.get("parts")
    if not isinstance(parts, list) or len(parts) != 2:
        issues.append(problem("COPY_PARTS", "文案", "分镜文案必须恰好两段"))
        parts = []
    else:
        clean = []
        for value in parts:
            value = value.strip() if isinstance(value, str) else ""
            if not value or len(value) > (7 if dual else 16) or "\n" in value:
                issues.append(problem("COPY_PARTS", "文案", "双角色台词每句须为1至7字；旧稿每段至多16字"))
            clean.append(value)
        parts = clean
        if dual and len(set(parts)) != 2:
            issues.append(problem("COPY_NOT_PROGRESSIVE", "文案", "我和姐妹的台词不能重复，第二句必须补刀递进"))
    if z.get("reaction_type") != "通用绿幕" or z.get("action") not in EMOTIONS or dual and z.get("partner_action") not in EMOTIONS:
        issues.append(problem("REACTION_INVALID", "文案", "反应类型须为通用绿幕，双方 action 须为四类情绪之一"))
    if platform == "xhs":
        if z["dialogue"] != "单人兼容":
            issues.append(problem("XHS_ROUTE", "文案", "小红书仅支持独立图文，禁止使用抖音双角色结构"))
        if re.search(r"(?:夜场|BGO|商务\s*KTV|包房|绿幕|姐妹|领队|候场|排练|话筒|点歌屏|自带音效|配音|BGM)", " ".join([z.get("title", ""), z.get("body", ""), *parts]), re.I):
            issues.append(problem("XHS_INDEPENDENT", "文案", "小红书文案不得串用抖音业务、双角色或绿幕音频内容"))
    if FORBIDDEN.search(" ".join([z.get("title", ""), z.get("body", ""), *parts])):
        issues.append(problem("COPY_UNSAFE", "文案", "文案含联系方式、过度承诺或异常标点"))
    z["parts"] = parts
    source = candidate.get("source", "")
    z["source"] = source[:160] if isinstance(source, str) else ""
    if platform=='dy' and "direction" in candidate and not issues:
        from line_script26 import direct
        direct(z,candidate.get('direction'))
    if "story30" in candidate:
        if board!='BGO' or platform!='dy':
            issues.append(problem("STORY_SCOPE", "文案", "BGO 剧本信息不能用于其他路线"))
        elif not issues:
            import line_bgo30
            story,missing=line_bgo30.contract(z,candidate.get('story30'),candidate.get('direction'))
            if missing:issues.append(problem("STORY_CONTRACT", "文案", '；'.join(missing)))
            else:z['story30']=story
    return z, issues


def copy_agent(board, platform, candidate):
    z, issues = _copy(board, platform, candidate)
    return envelope("copy", issues, board=board, platform=platform, copy=z)


def storyboard_agent(board, platform, candidate, length=5.5, split=2.3):
    z, issues = _copy(board, platform, candidate)
    try:
        length, split = float(length), float(split)
        if not 3.8 <= length <= 16 or not .9 <= split <= length - .9:
            raise ValueError()
    except (TypeError, ValueError, OverflowError):
        issues.append(problem("TIMELINE_INVALID", "渲染", "片长或分段点无效"))
        length, split = 5.5, 2.3
    shots = []
    if z and len(z.get("parts", [])) == 2:
        dual = z.get("dialogue") == "双人补刀"
        shots = [
            {"seq": 1, "at": 0, "seconds": round(split - .18, 2),
             "text": ("我：" if dual else "") + z["parts"][0], "mood": z["mood"] if dual else "铺垫",
             "action": z["action"], "reaction_type": z["reaction_type"],
            "visual_need": "小红书独立单图／生活画面" if platform == "xhs" else board + "底图" + ("＋通用绿幕／我／" + z["action"] if dual else ""),
            "audio_need": "独立图文不使用绿幕、配音或BGM" if platform == "xhs" else "底图静音" + ("，我使用匹配短音效或绿幕原声" if dual else "")},
            {"seq": 2, "at": split, "seconds": round(length - split, 2),
             "text": ("姐妹：" if dual else "") + z["parts"][1],
             "mood": z["partner_mood"] if dual else z["mood"],
             "action": z["partner_action"] if dual else z["action"], "reaction_type": z["reaction_type"],
             "visual_need": "小红书独立单图／文字标记" if platform == "xhs" else "通用绿幕／" + ("姐妹／" + z["partner_action"] if dual else z["action"] + "／" + z["mood"]),
             "audio_need": "独立图文无音轨" if platform == "xhs" else "底图静音，仅保留" + ("“姐妹”短音效或绿幕原声，与前段分时播放" if dual else "绿幕自带音效")}
        ]
    if z.get('direction') and len(shots)==2:
        p=z['direction']
        for i,shot in enumerate(shots):
            shot.update(text=z['parts'][i],visual_need=p['entry']+' '+p['actors'][min(i,p['count']-1)]+' '+p['actions'][i],
                        audio_need=p['speech']+'，只用一条主体音效，绿幕静音')
    result = envelope("storyboard", issues, board=board, platform=platform, shots=shots,
                      fixed_matcher={"scope": board + "/" + ("抖音" if platform == "dy" else "小红书"),
                                     "index_only": True, "allow_cross_board": False,
                                     "allowed_emotions": list(EMOTIONS)})
    validation = validate_storyboard_plan(result)
    result["issues"].extend(validation["issues"])
    result["approved"] = not any(x["severity"] == "block" for x in result["issues"])
    return result


def model_storyboard_agent(board, platform, candidate, plan, length=5.5, split=2.3):
    """Validate an external model plan without trusting its approval or asset references."""
    z, issues = _copy(board, platform, candidate)
    raw = plan.get("shots") if isinstance(plan, dict) else plan
    if not isinstance(raw, list):
        issues.append(problem("MODEL_SHOTS_TYPE", "渲染", "模型分镜必须包含 shots 数组"))
        raw = []
    shots = []
    for i, shot in enumerate(raw[:2], 1):
        if not isinstance(shot, dict):
            issues.append(problem("MODEL_SHOT_TYPE", "渲染", "模型分镜条目必须是 JSON 对象"))
            continue
        item = {}
        for key, limit in (("text", 16), ("mood", 12), ("action", 14),
                           ("visual_need", 100), ("audio_need", 100)):
            value = shot.get(key)
            value = value.strip() if isinstance(value, str) else ""
            if not value or len(value) > limit or any(ord(x) < 32 for x in value):
                issues.append(problem("MODEL_SHOT_FIELD", "渲染", "模型分镜字段为空、超长或含控制字符：" + key))
            item[key] = value
        item["seq"] = i
        try:
            item["at"] = float(shot["at"])
            item["seconds"] = float(shot["seconds"])
        except (KeyError, TypeError, ValueError, OverflowError):
            item["at"], item["seconds"] = -1, -1
            issues.append(problem("MODEL_SHOT_TIME", "渲染", "模型分镜缺少有效时间"))
        parts = z.get("parts", [])
        if z.get("dialogue")=="双人补刀" and i in (1,2):
            prefix=re.escape((z.get('direction',{}).get('actors') or ['我','姐妹'])[i-1])
            item["text"]=re.sub("^"+prefix+r"\s*[:：]\s*", "",item["text"])
        if i <= len(parts) and parts[i - 1] != item["text"]:
            issues.append(problem("MODEL_SHOT_COPY", "文案", "每段分镜必须对应当前路线的原台词，不得串用其他业务内容"))
        if i == 2:
            reaction = shot.get("reaction_type")
            item["reaction_type"] = reaction
            if reaction != z.get("reaction_type"):
                issues.append(problem("MODEL_REACTION_MISMATCH", "素材", "模型分镜反应分支必须与文案一致"))
        shots.append(item)
    if len(raw) != 2 or len(shots) != 2:
        issues.append(problem("SHOT_COUNT", "渲染", "真实模型分镜必须恰好两段"))
    result = envelope("storyboard", issues, board=board, platform=platform, shots=shots,
                      fixed_matcher={"scope": board + "/" + ("抖音" if platform == "dy" else "小红书"),
                                     "index_only": True, "allow_cross_board": False,
                                     "allowed_emotions": list(EMOTIONS)})
    result["mode"], result["external_model"] = "model_shadow", True
    raw_validation = validate_storyboard_plan({"shots": raw})
    result["issues"].extend(x for x in raw_validation["issues"] if x["code"] == "AGENT_ASSET_IDENTITY")
    result["issues"].extend(validate_storyboard_plan(result)["issues"])
    try:
        if len(shots) == 2:
            if z.get("dialogue") == "双人补刀" and (shots[0].get("action") != z.get("action") or shots[1].get("action") != z.get("partner_action")):
                result["issues"].append(problem("MODEL_ROLE_EMOTION", "素材", "模型分镜须使用两位角色各自的情绪"))
            if any(not (0<=x["at"]<=float(length) and 0<x["seconds"]<=float(length)) for x in shots) or abs(shots[0]["at"])>.001 or abs(shots[0]["seconds"]-(float(split)-.18))>.03 or abs(shots[1]["seconds"]-(float(length)-float(split)))>.03:
                result["issues"].append(problem("MODEL_TIMING","渲染","两段起点和长度须逐项符合分镜"))
            if abs(shots[1]["at"] - float(split)) > .03:
                result["issues"].append(problem("MODEL_SPLIT", "渲染", "第二段入点必须等于固定时间线的分段点"))
            if abs(shots[0]["seconds"] + shots[1]["seconds"] + .18 - float(length)) > .04:
                result["issues"].append(problem("MODEL_LENGTH", "渲染", "模型分镜总时长与固定片长不一致"))
    except (TypeError, ValueError, OverflowError):
        result["issues"].append(problem("MODEL_LENGTH", "渲染", "固定片长或分段点无效"))
    result["approved"] = not any(x["severity"] == "block" for x in result["issues"])
    return result


def model_quality_agent(task, report):
    """Model findings are additive; deterministic safety findings can never be removed."""
    baseline = quality_agent(task)
    issues = list(baseline["issues"])
    raw = report.get("issues") if isinstance(report, dict) else None
    if not isinstance(raw, list) or len(raw) > 20:
        issues.append(problem("MODEL_QUALITY_TYPE", "渲染", "模型质检必须包含不超过 20 条的 issues 数组"))
        raw = []
    accepted = 0
    for item in raw:
        if not isinstance(item, dict):
            issues.append(problem("MODEL_QUALITY_ITEM", "渲染", "模型质检条目必须是 JSON 对象"))
            continue
        code = item.get("code", "")
        node = item.get("node", "")
        severity = item.get("severity", "")
        message = item.get("message", "")
        valid = (isinstance(code, str) and bool(re.fullmatch(r"[A-Z][A-Z0-9_]{2,39}", code))
                 and node in ("文案", "素材", "渲染") and severity in ("block", "warning", "manual")
                 and isinstance(message, str) and bool(message.strip()) and len(message.strip()) <= 160
                 and not any(ord(x) < 32 for x in message))
        if not valid:
            issues.append(problem("MODEL_QUALITY_ITEM", "渲染", "模型质检问题字段无效"))
            continue
        issues.append({"code": code, "node": node, "severity": severity,
                       "message": message.strip(), "source": "model"})
        accepted += 1
    result = envelope("quality", issues, task_id_present=bool(task.get("id")),
                      decision="advisory_only", mutations=[], publish_action=False,
                      model_issues_accepted=accepted)
    result["mode"], result["external_model"] = "model_shadow", True
    return result


def validate_storyboard_plan(plan):
    """Reject asset identity from an agent plan; only the fixed matcher may resolve it."""
    issues = []
    forbidden = {"path", "ref", "sha", "asset_id", "url"}

    def walk(value):
        if isinstance(value, dict):
            for key, child in value.items():
                if key.lower() in forbidden:
                    issues.append(problem("AGENT_ASSET_IDENTITY", "素材", "分镜 Agent 不得指定素材路径或身份"))
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)
    walk(plan.get("shots", []))
    shots = plan.get("shots", [])
    if not isinstance(shots, list) or len(shots) != 2:
        issues.append(problem("SHOT_COUNT", "渲染", "影子分镜必须包含两段"))
        return {"issues": issues}
    for i, shot in enumerate(shots, 1):
        try:
            at, seconds = float(shot["at"]), float(shot["seconds"])
            if at < 0 or seconds <= 0 or (i == 1 and abs(at) > .001):
                raise ValueError()
            if i > 1:
                previous = shots[i - 2]
                if abs(at - float(previous["at"]) - float(previous["seconds"]) - .18) > .03:
                    issues.append(problem("SHOT_GAP", "渲染", "分镜入点与规定停顿不一致"))
        except (KeyError, TypeError, ValueError, OverflowError):
            issues.append(problem("SHOT_TIME", "渲染", "分镜时间无效"))
    return {"issues": issues}


def quality_agent(task):
    task = task if isinstance(task, dict) else {}
    board, platform = task.get("board"), task.get("platform")
    z, issues = _copy(board, platform, task.get("copy"))
    layers = task.get("layers")
    if not isinstance(layers, list) or not layers:
        issues.append(problem("BASE_MISSING", "素材", "缺少底图"))
        layers = []
    expected_scope = str(board) + "/" + ("抖音" if platform == "dy" else "小红书")
    seen = set();dual = z.get("dialogue") == "双人补刀";green_index = -1
    for i, layer in enumerate(layers):
        if not isinstance(layer, dict):
            issues.append(problem("LAYER_TYPE", "素材", "图层必须是 JSON 对象"))
            continue
        if i == 0:
            if layer.get("role") != "底图" or layer.get("scope") != expected_scope:
                issues.append(problem("BASE_SCOPE", "素材", "底图角色或板块不匹配"))
            if layer.get("volume") != 0:
                issues.append(problem("BASE_AUDIO", "渲染", "底图原声必须为 0"))
            expected = ("视频", "动图", "图片") if platform == "dy" else ("图片",)
            if layer.get("kind") not in expected:
                issues.append(problem("BASE_KIND", "素材", "底图类型不适用于当前平台"))
        elif layer.get("role") not in AUX:
            issues.append(problem("AUX_ROLE", "素材", "辅助素材角色无效"))
        sha = layer.get("sha")
        if i and sha in seen:
            issues.append(problem("DUPLICATE_MEDIA", "素材", "同一文件不能重复叠加"))
        if sha:
            seen.add(sha)
        if layer.get("role") == "绿幕":
            green_index += 1
            expected = z.get("partner_action") if dual and green_index == 1 else z.get("action")
            if layer.get("scope") != expected:
                issues.append(problem("REACTION_ACTION", "素材", "绿幕情绪分类与对应角色标签不一致"))
            roles=z.get('direction',{}).get('actors') or ['我','姐妹']
            if dual and (layer.get("label") != roles[min(green_index,1)] or
                         layer.get("side") != ("左" if green_index == 0 else "右")):
                issues.append(problem("GREEN_ROLE_POSITION", "素材", "双角色顺序与左右位置须对应剧本"))
            try:volume = float(layer.get("volume", 0))
            except (TypeError, ValueError, OverflowError):volume = 0
            has_effect = any(fx.get("label") == layer.get("label") and float(fx.get("seconds", 0) or 0) > 0
                             for fx in task.get("sound_effects", []) if isinstance(fx, dict))
            silent_visual = bool(task.get("copy",{}).get("story30") and z.get('direction') and volume==0 and task.get("sound_effects"))
            if layer.get("kind") != "视频" or (not layer.get("audio") and not silent_visual) or volume <= 0 and not has_effect and not z.get('direction'):
                issues.append(problem("GREEN_AUDIO", "渲染", "绿幕原声或同角色独立音效必须保留一路"))
        try:
            at, seconds = float(layer.get("at", 0)), float(layer.get("seconds", 0))
            if at < 0 or seconds <= 0:
                raise ValueError()
        except (TypeError, ValueError, OverflowError):
            issues.append(problem("LAYER_TIME", "渲染", "图层时间无效"))
    if platform == "xhs":
        labels = task.get("tags", [])
        import line_xhs27
        valid = line_xhs27.valid(labels)
        if not valid:
            issues.append(problem("XHS_LABEL", "文案", "小红书测试标记格式不正确"))
    roles = {x.get("role") for x in layers if isinstance(x, dict)}
    if platform == "dy" and "绿幕" not in roles:
        issues.append(problem("GREEN_MISSING", "素材", "缺少对应情绪且带音效的通用绿幕"))
    green_layers = [x for x in layers if isinstance(x, dict) and x.get("role") == "绿幕"]
    if platform == "dy" and len(green_layers) != (2 if dual else 1):
        issues.append(problem("GREEN_ROLE_MISSING", "素材", "双角色稿必须分别匹配我和姐妹两条不同绿幕" if dual else "旧稿必须保留一条绿幕"))
    try:
        import line_audio as audio_rules
        audio_segments = audio_rules.audio_segments(task)
        if any(audio_segments[i][0] < audio_segments[i-1][1] - .02 for i in range(1, len(audio_segments))):
            issues.append(problem("GREEN_AUDIO_OVERLAP", "渲染", "所有前景音效必须分时播放，不能相互叠加"))
        if platform == "xhs" and task.get("sound_effects"):
            issues.append(problem("XHS_AUDIO_FORBIDDEN", "渲染", "小红书独立图文禁止音效轨"))
        for effect in task.get("sound_effects", []):
            if float(effect.get("confidence", 0)) < .80 or effect.get("rights") not in ("仅内部", "已核对"):
                issues.append(problem("AUDIO_CONFIDENCE", "素材", "独立音效置信度或授权未达正式池要求"))
    except (TypeError, ValueError, OverflowError):
        issues.append(problem("GREEN_AUDIO_TIME", "渲染", "前景音效时间无效"))
    visual_flags = task.get("visual_flags", {})
    if isinstance(visual_flags, dict):
        for layer in layers:
            if not isinstance(layer, dict):
                continue
            flags = visual_flags.get(layer.get("sha"), [])
            if isinstance(flags, str):
                flags = [flags]
            for message in flags:
                issues.append(problem("VISUAL_FLAG", "素材", str(message)[:160]))
    issues.append(problem("VISUAL_REVIEW_REQUIRED", "素材", "屏摄、正脸、招牌、水印和画面语义仍需人工实看", "manual"))
    return envelope("quality", issues, task_id_present=bool(task.get("id")),
                    decision="advisory_only", mutations=[], publish_action=False)


def contracts():
    return {"schema": SCHEMA, "version": VERSION, "mode": "shadow_and_model_shadow",
            "agents": {"copy": sorted(LIMITS) + ["parts", "source", "direction"],
                       "storyboard": ["seq", "at", "seconds", "text", "mood", "action", "reaction_type", "visual_need", "audio_need"],
                       "quality": ["code", "node", "severity", "message"]},
            "fixed_program": ["素材索引", "最终素材匹配", "渲染执行", "任务队列", "状态回写", "失败重试", "人工接管", "暂停", "作废", "发布调度"],
            "model_interface": {"sdk": "WorkBuddyCloud", "stream_only": True, "access_mode": "authenticated",
                                "json_only": True, "manual_regenerate": True, "timeout_seconds": 60},
            "guards": {"external_model": True, "task_writes": False, "asset_identity_from_agent": False,
                       "cross_board": False, "automatic_publish": False, "wechat_reception_changed": False,
                       "model_can_override_fixed_quality": False}}
