"""F19 independent sound-effect library.

Original media stays under the D-drive library. Only structured indexes are stored in
this application's database. Text-model semantic tags never claim to have heard audio;
local FFmpeg decode and PCM measurements remain the deterministic quality floor.
"""
from pathlib import Path
from array import array
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import zipfile

import line_assets as b
import story_api as a

SOURCE = Path(r"D:\霖哥内容工厂素材库\配音音效")
EXTENSIONS = {".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg"}
ARCHIVES = {".zip", ".rar", ".7z"}
EMOTIONS = ("笑-憋笑-吃瓜", "哭-委屈-难受", "无语-呆滞-破防", "手舞足蹈")
TYPES = ("动物叫声", "人声梗", "反应音效", "转场声", "环境音", "其他")
CONFIDENCE_FLOOR = .80
MAX_FILES = 10000
PILOT = SOURCE.parent / "09_流水线输出" / "F24音效_20261220"
BATCH = "F24-20261220-DY-01"

def pilot_item(item):
    """Separate the measured event score from the creative mood mapping."""
    pred=item['pred']
    views=[pred]+([item['replay']] if item.get('replay') else [])
    tags=[x['top'][0] for x in views]
    best=max([t for t in tags if t['id']!=494] or tags,key=lambda x:x['score'])
    voice=max(p['voice'] for p in views)>=.15 or any(t['id'] in (*range(46),*range(61,67)) for t in tags)
    music=max(p['music'] for p in views)>=.15 or any(132<=t['id']<=276 for t in tags)
    name=best['label'].lower().split(',')[0]
    mood,kind=infer_name(item['name'])
    allowed=True
    if name in ('plop','boing','squeak','whistle','ding','frog','cat','bird','turkey'):
        mood=EMOTIONS[0]
    elif name in ('drip','splash','crack','breaking','shatter','thunderstorm','rub'):
        mood=EMOTIONS[1]
    elif name in ('whack','slap','knock','ringtone','telephone','clock','telephone bell ringing','tap','beep','mosquito','fly'):
        mood=EMOTIONS[2]
    elif name in ('fireworks','chink','vehicle horn','air horn','clang','cowbell','camera','whoosh','clapping'):
        mood=EMOTIONS[3]
    else:allowed=False
    if 67<=best['id']<132:kind=TYPES[0]
    elif voice:kind=TYPES[1]
    elif allowed:kind=TYPES[2]
    if re.search(r'voice|vocal|speech|dialog|laugh|scream|speak|burp|fart|gunshot|gunfire|人声|尖叫|说话|脏话|放屁',item['name']+' '+Path(item['archive']).stem,re.I):
        allowed=False
    notes=[]
    if item.get('failure'):notes.append(item['failure'])
    if not item['full_decode'] or not .10<=item['duration']<=30:notes.append('不符合短音效时长或解码要求')
    if item['rms_db']< -45 or item['clipping']:notes.append('电平过低或满幅削波')
    item.update(local_pass=not notes,rights='已核对',batch=BATCH,usage='抖音',
        proof='2026-12-20 用户在本次会话确认首批音频具有抖音商用授权，按本批 SHA-256 清单限定',
        ai_mode='local_waveform',ai_status='ready',ai_model='YAMNet',event=best['label'],
        confidence=best['score'],has_voice=voice,has_music=music,emotion=mood,sound_type=kind or '其他',
        trim_start=0,trim_seconds=item['duration'],notes=notes,
        suitable=allowed and item['duration']<=3.2,emotion_source='声音事件与文件名规则映射')
    if voice or music:notes.append('疑似人声或音乐，排除自动替换')
    if not item['suitable']:notes.append('超出角色时长或事件未列入自动匹配范围')
    if best['score']<CONFIDENCE_FLOOR:notes.append('声音事件分数不足 0.80')
    item['pool_status']=formal_status(item)
    return item

def ingest(c,records):
    init(c)
    if len(records)!=2984 or len({r['sha'] for r in records})!=2984:raise ValueError('首批清单数量不符')
    stamp=a.now()
    c.execute('begin immediate')
    if b.meta(c,'f24_scope') or c.execute('select 1 from audio_assets limit 1').fetchone():
        raise ValueError('音效库已有数据，停止批量导入以避免覆盖')
    for record in records:
        item=pilot_item(record)
        p=Path(item['path'])
        if not safe_file(p) or file_stat(p)!=item['stat'] or digest(p)!=item['sha']:raise ValueError('清单文件发生变化')
        c.execute('insert into audio_assets values(?,?,?,?)',(item['sha'],item['path'],item['stat'],a.pack(item)))
        c.execute('insert into audio_events values(?,?,?,?)',(item['sha'],stamp,BATCH,item['proof']))
    b.setmeta(c,'f24_scope',dict(batch=BATCH,at=stamp,count=len(records),platform='dy',
        inventory_sha=hashlib.sha256(''.join(sorted(r['sha'] for r in records)).encode()).hexdigest()))

def intact(item):
    p=Path(item['path'])
    return safe_file(p) and file_stat(p)==item['stat'] and digest(p)==item['sha']



def digest(path):
    return a.digest(path)


def file_stat(path):
    st = path.stat()
    return str(st.st_size) + "/" + str(st.st_mtime_ns)


def safe_file(path):
    try:
        path = Path(path)
        return (path.is_file() and path.suffix.lower() in EXTENSIONS and
                (path.is_relative_to(SOURCE) or (path.parent==PILOT and re.fullmatch(r"[0-9a-f]{64}",path.stem) is not None)) and path.resolve() == path and
                not path.is_symlink() and not path.is_junction())
    except (OSError, ValueError):
        return False


def init(c):
    if c.execute("select count(*) from sqlite_master where type='table' and name in ('audio_events','audio_assets')").fetchone()[0]==2:return
    c.executescript("""CREATE TABLE IF NOT EXISTS audio_assets(
        sha TEXT PRIMARY KEY,path TEXT UNIQUE,stat TEXT,info TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS audio_pool ON audio_assets(sha);
        CREATE TABLE IF NOT EXISTS audio_events(
        sha TEXT,ts TEXT,action TEXT,info TEXT);""")


def pcm_metrics(raw, sample_rate=8000):
    samples = array("h")
    samples.frombytes(raw[:len(raw) - len(raw) % 2])
    if sys.byteorder != "little":
        samples.byteswap()
    if not samples:
        return dict(samples=0, decoded_seconds=0, rms_db=-100, peak_db=-100,
                    active_ratio=0, silence_ratio=1, clipping=False)
    peak = max(abs(x) for x in samples)
    mean_square = sum(x * x for x in samples) / len(samples)
    active = sum(abs(x) >= 316 for x in samples)  # about -40 dBFS
    silence = sum(abs(x) < 32 for x in samples)   # about -60 dBFS
    db = lambda value: round(20 * math.log10(max(value, 1) / 32768), 2)
    return dict(samples=len(samples), decoded_seconds=round(len(samples) / sample_rate, 3),
                rms_db=db(math.sqrt(mean_square)), peak_db=db(peak),
                active_ratio=round(active / len(samples), 4),
                silence_ratio=round(silence / len(samples), 4), clipping=peak >= 32767)


def decode_pcm(path, timeout=40):
    run = subprocess.run([str(a.FF), "-nostdin", "-hide_banner", "-loglevel", "error",
                          "-i", str(path), "-vn", "-ac", "1", "-ar", "8000",
                          "-f", "s16le", "-"], capture_output=True, timeout=timeout,
                         creationflags=subprocess.CREATE_NO_WINDOW)
    metrics = pcm_metrics(run.stdout)
    metrics.update(full_decode=run.returncode == 0, decode_error=run.stderr.decode("utf8", "replace")[-240:])
    return metrics


def infer_name(name):
    text = name.lower()
    emotion = ""
    for key, value in (("笑", "笑-憋笑-吃瓜"), ("哭", "哭-委屈-难受"),
                       ("委屈", "哭-委屈-难受"), ("无语", "无语-呆滞-破防"),
                       ("尴尬", "无语-呆滞-破防"), ("惊讶", "无语-呆滞-破防"),
                       ("舞", "手舞足蹈"), ("欢呼", "手舞足蹈")):
        if key in text:
            emotion = value
            break
    kind = "其他"
    for keys, value in ((("狗", "猫", "动物"), "动物叫声"),
                        (("笑", "人声", "神回复"), "人声梗"),
                        (("转场", "whoosh", "嗖"), "转场声"),
                        (("哇", "哦", "鼓掌", "反应"), "反应音效"),
                        (("环境", "雨", "风声"), "环境音")):
        if any(key in text for key in keys):
            kind = value
            break
    return emotion, kind


def analyze(path):
    item = dict(sha=digest(path), path=str(path), name=path.name, stat=file_stat(path),
                duration=0, full_decode=False, rights="待核对", pool_status="review",
                ai_status="pending", ai_mode="semantic_only", confidence=0,
                emotion="", sound_type="其他", has_voice=None, has_music=None,
                trim_start=0, trim_seconds=0, notes=[])
    try:
        item.update(a.probe(path))
        item.update(decode_pcm(path))
    except Exception as ex:
        item["notes"] = ["音频探测或解码失败：" + str(ex)[:160]]
        item["pool_status"] = "blocked"
        return item
    item["emotion"], item["sound_type"] = infer_name(path.name)
    if not item.get("audio") or not item.get("duration"):
        item["notes"].append("没有检测到有效音轨")
    if not item.get("full_decode"):
        item["notes"].append("音频未能完整解码")
    if item.get("rms_db", -100) < -45:
        item["notes"].append("有效音量过低")
    if item.get("clipping"):
        item["notes"].append("检测到满幅削波")
    if not 0 < float(item.get("duration") or 0) <= 30:
        item["notes"].append("自动音效仅接受 0–30 秒源文件")
    item["local_pass"] = not item["notes"]
    item["pool_status"] = "review" if item["local_pass"] else "blocked"
    if item["local_pass"]:
        item["notes"].append("本地声学检查通过；AI 内容标签与授权未齐，暂不进入正式池")
    return item


def formal_status(item):
    if item.get("stale"):return "blocked"
    if not item.get("local_pass") or not item.get("full_decode"):
        return "blocked"
    if item.get("rights") not in ("仅内部", "已核对"):
        return "review"
    if item.get("ai_status") != "ready" or float(item.get("confidence") or 0) < CONFIDENCE_FLOOR:
        return "review"
    if item.get("has_voice") is not False or item.get("has_music") is not False:
        return "blocked" if item.get("has_voice") or item.get("has_music") else "review"
    if item.get('batch') and (not item.get('suitable') or item.get('usage')!='抖音' or not item.get('proof') or item.get('ai_mode')!='local_waveform'):
        return "review"
    if item.get("emotion") not in EMOTIONS or item.get("sound_type") not in TYPES:
        return "review"
    return "approved"


def normalize_ai(report):
    if not isinstance(report, dict):
        raise ValueError("AI 音效标签必须是 JSON 对象")
    confidence = float(report.get("confidence", 0))
    if not 0 <= confidence <= 1:
        raise ValueError("AI 置信度无效")
    emotion = str(report.get("emotion", ""))
    sound_type = str(report.get("sound_type", ""))
    if emotion not in EMOTIONS or sound_type not in TYPES:
        raise ValueError("AI 情绪或声音类型不在白名单")
    if any(not isinstance(report.get(key), bool) and report.get(key) is not None for key in ("has_voice", "has_music")):
        raise ValueError("AI 人声和音乐残留只能返回布尔值或 null（不确定）")
    start = float(report.get("trim_start", 0))
    seconds = float(report.get("trim_seconds", 0))
    if not 0 <= start < 86400 or not 0 < seconds <= 30:
        raise ValueError("AI 建议截取区间无效")
    return dict(emotion=emotion, sound_type=sound_type, confidence=round(confidence, 3),
                has_voice=report["has_voice"], has_music=report["has_music"],
                trim_start=round(start, 3), trim_seconds=round(seconds, 3),
                ai_note=str(report.get("note", ""))[:200])


def apply_ai(c, sha, report, model=""):
    init(c)
    row = c.execute("select info from audio_assets where sha=?", (sha,)).fetchone()
    if not row:
        raise ValueError("音效索引不存在，请重新扫描")
    item = json.loads(row[0])
    if item.get('batch'):raise ValueError('文字标签不能覆盖实听结论')
    clean = normalize_ai(report)
    if clean["trim_start"] + clean["trim_seconds"] > float(item.get("duration") or 0) + .02:
        raise ValueError("AI 建议截取区间超过原音频")
    item.update(clean, ai_status="ready", ai_model=str(model or "")[:100],
                ai_reviewed_at=a.now(), ai_mode="semantic_only_not_audio_listening")
    item["pool_status"] = formal_status(item)
    item["notes"] = [x for x in item.get("notes", []) if "AI 内容标签与授权未齐" not in x]
    if item["pool_status"] == "review":
        item["notes"].append("低置信度、内容不确定或授权不清，保留待复核")
    elif item["pool_status"] == "blocked":
        item["notes"].append("检测到人声/音乐残留或本地硬伤，禁止进入正式池")
    else:
        item["notes"].append("本地声学规则、AI 结构化标签和内部授权均通过")
    c.execute("update audio_assets set info=? where sha=?", (json.dumps(item, ensure_ascii=False), sha))
    c.execute("insert into audio_events values(?,?,?,?)", (sha, a.now(), "AI音效标签复核", item["pool_status"]))
    return item


def set_rights(c, sha, rights):
    if rights not in ("待核对", "仅内部", "已核对"):
        raise ValueError("授权状态无效")
    init(c)
    row = c.execute("select info from audio_assets where sha=?", (sha,)).fetchone()
    if not row:
        raise ValueError("音效索引不存在，请重新扫描")
    item = json.loads(row[0])
    item["rights"] = rights
    item["pool_status"] = formal_status(item)
    c.execute("update audio_assets set info=? where sha=?", (json.dumps(item, ensure_ascii=False), sha))
    c.execute("insert into audio_events values(?,?,?,?)", (sha, a.now(), "音效授权状态", rights + "/" + item["pool_status"]))
    return item


def archive_inventory():
    result = []
    if not SOURCE.is_dir():
        return result
    for path in sorted(SOURCE.rglob("*")):
        if path.suffix.lower() not in ARCHIVES or not path.is_file() or path.resolve()!=path:
            continue
        item = dict(name=path.name, size=path.stat().st_size, kind=path.suffix.lower()[1:],
                    readable=False, entries=0, audio_entries=0, note="仅登记，不自动解压")
        if path.suffix.lower() == ".zip":
            try:
                with zipfile.ZipFile(path) as archive:
                    names = [x.filename for x in archive.infolist() if not x.is_dir()]
                item.update(readable=True, entries=len(names),
                            audio_entries=sum(Path(x).suffix.lower() in EXTENSIONS for x in names))
                if not item["audio_entries"]:
                    item["note"] = "压缩包内没有可直接入库的音频文件"
            except (OSError, zipfile.BadZipFile) as ex:
                item["note"] = "压缩包无法读取：" + str(ex)[:120]
        elif path.suffix.lower() == ".rar":
            item["note"] = "RAR 分卷仅登记；当前无可信解压器，不将视频或其他文件误作音效"
        result.append(item)
    return result


def scan(c):
    init(c)
    if b.meta(c,'f24_scope'):
        for sha,raw in c.execute("select sha,info from audio_assets").fetchall():
            item=json.loads(raw)
            item['stale']=not intact(item)
            item['pool_status']=formal_status(item)
            c.execute("update audio_assets set info=? where sha=?",(a.pack(item),sha))
        b.setmeta(c,'f19_audio_scan',dict(at=a.now(),files=b.meta(c,'f24_scope')['count']))
        return summary(c,compact=True)
    old = {path: (stat, json.loads(info)) for path, stat, info in
           c.execute("select path,stat,info from audio_assets")}
    paths = []
    if SOURCE.is_dir():
        for root, dirs, files in os.walk(SOURCE):
            dirs[:] = [x for x in dirs if not x.startswith(".") and
                       not (Path(root) / x).is_symlink() and not (Path(root) / x).is_junction()]
            for name in files:
                path = Path(root) / name
                if path.suffix.lower() in EXTENSIONS and safe_file(path):
                    paths.append(path)
                    if len(paths) >= MAX_FILES:
                        break
            if len(paths) >= MAX_FILES:
                break
    current = set()
    for path in paths:
        current.add(str(path))
        cached = old.get(str(path))
        if cached and cached[0] == file_stat(path):
            item = cached[1]
            item["pool_status"] = formal_status(item)
        else:
            item = analyze(path)
        c.execute("insert or replace into audio_assets values(?,?,?,?)",
                  (item["sha"], str(path), item["stat"], json.dumps(item, ensure_ascii=False)))
    for path in set(old) - current:
        c.execute("delete from audio_assets where path=?", (path,))
    c.execute("insert or replace into meta values(?,?)", ("f19_audio_scan", json.dumps(
        dict(at=a.now(), files=len(paths)), ensure_ascii=False)))
    return summary(c)


def summary(c,compact=False,page=0,pool="",q="",sha=""):
    init(c)
    scope=b.meta(c,"f24_scope",{})
    counts=dict(approved=0,review=0,blocked=0)
    counts.update(c.execute("select json_extract(info,'$.pool_status'),count(*) from audio_assets group by 1").fetchall())
    total=sum(counts.values())
    data=dict(source=str(SOURCE),files=total,counts=counts,items=[],archives=[],scope=scope,
              ai_capability="YAMNet" if scope else "semantic_review_only",audio_multimodal_connected=bool(scope),
              rule="抖音专用 · 解码、电平、事件分数 ≥ 0.80、分时长度、无人声音乐及授权共同筛选。情绪按规则匹配。")
    if compact:return data
    terms=[];args=[]
    if sha:terms.append("sha=?");args.append(sha)
    if pool:terms.append("json_extract(info,'$.pool_status')=?");args.append(pool)
    if q:
        terms.append("instr(lower(json_extract(info,'$.name')||' '||coalesce(json_extract(info,'$.event'),'')||' '||coalesce(json_extract(info,'$.emotion'),'')),lower(?))>0")
        args.append(q.strip()[:80])
    sql=" from audio_assets"+(" where "+" and ".join(terms) if terms else "")
    n=c.execute("select count(*)"+sql,args).fetchone()[0]
    page=min(max(int(page),0),max(0,(n-1)//24))
    rows=c.execute("select info"+sql+" order by json_extract(info,'$.pool_status'),path limit 24 offset ?",args+[page*24])
    data.update(items=[json.loads(r[0]) for r in rows],filtered=n,page=page,archives=[] if sha or page else archive_inventory())
    return data


def approved(c, emotion="", excluded=()):
    init(c)
    blocked = set(excluded)
    result = []
    for raw, in c.execute("select info from audio_assets where json_extract(info,'$.pool_status')='approved' order by path"):
        item = json.loads(raw)
        if formal_status(item) != "approved" or item.get("sha") in blocked:
            continue
        if emotion and item.get("emotion") != emotion:
            continue
        if not safe_file(Path(item["path"])) or file_stat(Path(item["path"])) != item.get("stat"):
            continue
        result.append(item)
    return result


def choose(c, options, bucket):
    if not options:
        return None
    registry = b.meta(c, "f19_audio_rotation", {})
    cursor = int(registry.get(bucket, 0) or 0)
    chosen = options[cursor % len(options)]
    registry[bucket] = cursor + 1
    b.setmeta(c, "f19_audio_rotation", registry)
    return chosen


def match(c, t, layers):
    t["sound_effects"] = []
    if t.get("platform") != "dy":
        return []
    excluded = set(t.get("auto", {}).get("excluded", []))
    effects = []
    for layer in layers:
        if layer.get("role") != "绿幕":
            continue
        label = layer.get("label", "")
        emotion = t["copy"].get("partner_action" if label == "姐妹" else "action")
        seconds = float(layer.get("audio_seconds", layer["seconds"]))
        options = [x for x in approved(c, emotion, excluded) if
                   0 < float(x.get("trim_seconds") or 0) <= seconds + .02]
        item = choose(c, options, "effect:" + emotion)
        if not item:
            t["match_notes"].append((label or "绿幕") + "：独立音效池无合格匹配，保留该角色绿幕分时自带音效")
            continue
        effect = dict(id="fx-" + item["sha"][:16], sha=item["sha"], path=item["path"], name=item["name"],
                      role="独立音效", label=label, at=float(layer["at"]), start=float(item["trim_start"]),
                      seconds=round(min(seconds, float(item["trim_seconds"])), 3), volume=85, emotion=emotion, sound_type=item["sound_type"],
                      confidence=item["confidence"], rights=item["rights"], ai_mode=item.get("ai_mode", ""))
        effects.append(effect)
        excluded.add(item["sha"])
        for shot in t.get("timeline",[]):
            if shot.get("role")==label:shot["audio_need"]="独立音效 "+item["name"]+"，替换该角色原声"
        # One foreground voice per role: the selected effect replaces, never overlaps, green audio.
        layer["volume"] = 0
        layer["audio_replaced_by"] = item["sha"]
        t["match_notes"].append((label or "绿幕") + "：按情绪匹配独立音效「" + item["name"] +
                                "」，对齐角色起点并替换该角色绿幕原声，不叠加")
    t["sound_effects"] = effects
    return effects


def audio_segments(t):
    result = []
    for layer in t.get("layers", []):
        if layer.get("role") == "绿幕" and float(layer.get("volume", 0)) > 0:
            result.append((float(layer.get("at", 0)), float(layer.get("at", 0)) +
                           float(layer.get("audio_seconds", layer.get("seconds", 0))),
                           layer.get("label", "绿幕"), "green"))
    for effect in t.get("sound_effects", []):
        result.append((float(effect.get("at", 0)), float(effect.get("at", 0)) +
                       float(effect.get("seconds", 0)), effect.get("label", "独立音效"), "effect"))
    return sorted(result)


def validate_task(c, t, live=False):
    if t.get("platform") == "xhs" and t.get("sound_effects"):
        raise ValueError("小红书独立图文禁止使用音效轨")
    for effect in t.get("sound_effects", []):
        rows = approved(c, effect.get("emotion", ""))
        item = next((x for x in rows if x["sha"] == effect.get("sha")), None)
        if not item:
            raise ValueError("独立音效未通过正式池复核或文件已变化")
        if not intact(item):raise ValueError("独立音效文件指纹已变化")
        if live and (item.get("rights")!="已核对" or item.get("usage")!="抖音" or not item.get("proof")):
            raise ValueError("缺少独立音效抖音授权凭证")
        if float(effect.get("start",-1))<0 or float(effect.get("seconds",0))<=0:raise ValueError("音效区间无效")
        if (Path(item["path"]) != Path(effect["path"]) or
                float(effect.get("start", 0)) + float(effect.get("seconds", 0)) > float(item.get("duration", 0)) + .02):
            raise ValueError("独立音效路径或截取区间无效")
        if float(effect.get("at", -1)) < 0 or float(effect.get("at", 0)) + float(effect.get("seconds", 0)) > float(t["length"]) + .01:
            raise ValueError("独立音效时间超过成片")
        for layer in t.get("layers", []):
            if layer.get("role") == "绿幕" and layer.get("label") == effect.get("label") and float(layer.get("volume", 0)) > 0:
                raise ValueError(effect.get("label", "角色") + "的独立音效与绿幕原声不能叠加")
    segments = audio_segments(t)
    if any(segments[i][0] < segments[i - 1][1] - .02 for i in range(1, len(segments))):
        raise ValueError("前景音效必须按角色分时播放，不能相互叠加")


def verify_mix(t, path):
    hard, warnings, codes = [], [], []
    try:
        metrics = decode_pcm(path, timeout=45)
    except Exception as ex:
        return dict(hard_faults=["成片音频解码超时或失败"], warnings=[], codes=["AUDIO_DECODE"],
                    error=str(ex)[:160])
    if not metrics["full_decode"]:
        hard.append("成片音轨未能完整解码"); codes.append("AUDIO_DECODE")
    if not metrics["samples"]:
        hard.append("成片没有有效音频采样"); codes.append("AUDIO_EMPTY")
    elif metrics["rms_db"] < -45:
        hard.append("成片有效音量低于机器下限"); codes.append("AUDIO_TOO_LOW")
    if metrics["clipping"]:
        hard.append("成片检测到满幅削波"); codes.append("AUDIO_CLIPPING")
    segments = audio_segments(t)
    if any(segments[i][0] < segments[i - 1][1] - .02 for i in range(1, len(segments))):
        hard.append("成片前景音效时间重叠"); codes.append("AUDIO_OVERLAP")
    if t.get("sound_effects"):
        for effect in t["sound_effects"]:
            if effect.get("confidence", 0) < CONFIDENCE_FLOOR:
                hard.append(effect.get("label", "角色") + "独立音效置信度不足"); codes.append("AUDIO_CONFIDENCE")
    else:
        warnings.append("本稿使用绿幕自带音效；未伪造独立音效AI识别结果")
    return dict(hard_faults=hard, warnings=warnings, codes=sorted(set(codes)), metrics=metrics,
                segments=[dict(label=x[2], source=x[3], **{"from": x[0], "to": round(x[1], 3)}) for x in segments],
                ai_audio_listening=False)
